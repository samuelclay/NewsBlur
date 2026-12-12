"""Fetch individual X user timelines via X API v2 pay-per-use usage billing.

Replaces the legacy per-user API v1.1 (tweepy) fetcher with NewsBlur's shared app-only
X API v2 Bearer token (utils/x_api.py), available on any plan (including Free) when
usage billing is turned on (apps/analyzer/ai_credits.py):

  * Only individual X user profile feeds (x.com/<username> and legacy twitter.com/<username>)
    are supported. Lists and search feeds are refused without hitting ScrapingBee.
  * User profiles (id, name, username, avatar, bio, protected) are cached in Redis for
    30 days so routine polls skip X's $0.010 User read and omit expansions=author_id.
  * Timeline polls pass since_id (stored in Redis with an MStory tweet:<id> fallback),
    so empty polls return 0 posts ($0) and record HTTP 304 (FEED_SAME).
  * Each active usage-billed subscriber (plus any requesting caller on add/refresh) is
    charged for the posts delivered after stories are persisted and the cursor commits:
    1 credit (1 cent) a post, 2 for a post with its own photos or video, and 1 more for
    each quoted post expanded into one (apps/analyzer/ai_credits.py). Profile lookups and
    checks that find nothing new cost readers nothing.
  * Replies and retweets are excluded by default (settings.X_API_EXCLUDE_REPLIES_RETWEETS),
    and each feed is capped at FEED_MAX_POSTS_PER_DAY posts per UTC day.
  * Dormant legacy feeds stay paused in the background until a reader with usage billing
    subscribes to or manually refreshes them (or settings.X_API_FETCH_LEGACY_FEEDS is on).

See utils/twitter_fetcher.py.
"""

import datetime
import html
import json
import re
import urllib.parse
import uuid

import dateutil.parser
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Q
from django.utils import feedgenerator
from django.utils.dateformat import DateFormat
from django.utils.html import linebreaks
from django.utils.translation import gettext

from utils import log as logging
from utils.x_api import (
    MAX_TIMELINE_RESULTS,
    MAX_USERS_LOOKUP,
    MIN_TIMELINE_RESULTS,
    NUMERIC_ID_RE,
    ONE_OFF,
    SCHEDULED,
    XApiClient,
    utcnow,
)

X_HOSTS = frozenset(
    {
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "x.com",
        "www.x.com",
        "mobile.x.com",
    }
)
X_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{1,15}$")
X_RESERVED_PATHS = frozenset(
    {
        "about",
        "account",
        "articles",
        "bookmarks",
        "communities",
        "compose",
        "download",
        "explore",
        "favicon.ico",
        "grok",
        "hashtag",
        "help",
        "home",
        "i",
        "intent",
        "jobs",
        "lists",
        "login",
        "logout",
        "messages",
        "notifications",
        "oauth",
        "oauth2",
        "premium",
        "privacy",
        "robots.txt",
        "search",
        "sessions",
        "settings",
        "share",
        "signup",
        "spaces",
        "tos",
        "who_to_follow",
        "widgets",
    }
)
TWEET_GUID_RE = re.compile(r"^tweet:([0-9]{1,19})$")
X_STATUS_URL_RE = re.compile(
    r"^https?://(?:(?:www|mobile)\.)?(?:x|twitter)\.com/(?:i/web|([A-Za-z0-9_]{1,15}))/status/([0-9]{1,19})(?:[/?#].*)?$",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_]{1,15})\b")
INVALID_XML_CHARS = re.compile(r"[\x00-\x08\x0B-\x0C\x0E-\x1F\x7F-\x84\x86-\x9F\uFDD0-\uFDEF\uFFFE\uFFFF]")

# Redis keys (settings.REDIS_FEED_UPDATE_POOL).
USER_CACHE_KEY = "xapi:user:%s"  # lowercase username -> JSON profile dict
USER_ID_CACHE_KEY = "xapi:user_id:%s"  # numeric user id -> JSON profile dict
USER_CACHE_TTL = 60 * 60 * 24 * 30  # 30 days
FEED_STATE_KEY = "xapi:feed:%s"  # feed pk -> JSON {since_id, quiet, enabled, pending_*, skip_story_since_id}
FEED_STATE_TTL = 60 * 60 * 24 * 90  # 90 days
FEED_DAY_POSTS_KEY = "xapi:feed_day:%s:%s"  # (feed_id, YYYYMMDD) -> hash {posts: int}
FEED_DAY_POSTS_TTL = 60 * 60 * 48  # 48 hours
FEED_LOCK_KEY = "xapi:feed_lock:%s"  # feed pk -> lock token while fetching
FEED_LOCK_TTL = 60  # seconds

RELEASE_LOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

COMMIT_STATE_CAS_LUA = """
local current = redis.call('GET', KEYS[1])
if current ~= ARGV[1] and not (current == false and ARGV[1] == '') then
    return 0
end
redis.call('SET', KEYS[1], ARGV[2], 'EX', tonumber(ARGV[3]))
return 1
"""

# Per-feed fetch bounds and scheduling backoff (minutes).
FIRST_FETCH_LIMIT = 10  # $0.05 on initial subscribe (X minimum is 5)
MAX_RESULTS_PER_FETCH = 20  # page size for incremental polls
MAX_PAGES_PER_FETCH = 5  # upper bound on pages drained within one poll (still capped by daily limit)
FEED_MAX_POSTS_PER_DAY = 50  # $0.25/day ceiling per hyperactive account
MIN_FETCH_MINUTES = 120  # 2 hours for active feeds
MAX_FETCH_MINUTES = 60 * 24  # 24 hours for quiet or dormant legacy feeds
MAX_TITLE_LENGTH = 280
# Bound MStory since_id recovery so dormant legacy Twitter feeds start fresh instead of backfilling
# years of old tweets when Redis state is absent or expired (utils/twitter_fetcher.py).
MSTORY_SINCE_ID_MAX_AGE_DAYS = 30


def _scrub_xml(value):
    if isinstance(value, str):
        return INVALID_XML_CHARS.sub("", value)
    if isinstance(value, list):
        return [_scrub_xml(item) for item in value]
    return value


def _safe_http_url(url):
    if not isinstance(url, str):
        return ""
    candidate = url.strip()
    if not candidate:
        return ""
    try:
        parsed = urllib.parse.urlsplit(candidate)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return candidate


def _split_x_url(address):
    """Return urlsplit result when address targets an X/Twitter host over HTTP(S), else None."""
    if not isinstance(address, str):
        return None
    candidate = address.strip()
    if not candidate:
        return None
    if "://" not in candidate:
        lower = candidate.lower()
        if not any(lower == host or lower.startswith(host + "/") for host in X_HOSTS):
            return None
        candidate = "https://" + candidate
    try:
        parsed = urllib.parse.urlsplit(candidate)
        port = parsed.port
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if parsed.username or parsed.password or port not in (None, 80, 443):
        return None
    hostname = (parsed.hostname or "").lower()
    if hostname not in X_HOSTS:
        return None
    return parsed


def is_x_host(address):
    """True when address is an HTTP(S) URL on x.com or twitter.com (excluding webfeed:)."""
    return _split_x_url(address) is not None


def extract_x_username(address):
    """Return the X username for a profile URL (x.com/<user> or twitter.com/<user>), else None."""
    parsed = _split_x_url(address)
    if not parsed:
        return None
    path = parsed.path.strip("/")
    if not path or "/" in path:
        return None
    if path.lower() in X_RESERVED_PATHS:
        return None
    if not X_USERNAME_RE.match(path):
        return None
    return path


def is_x_user_address(address):
    return extract_x_username(address) is not None


def canonical_x_user_url(username):
    return "https://x.com/%s" % username.strip().lower()


def legacy_x_user_urls(username):
    """Exact candidate addresses for reusing an existing Feed row before creating a new one."""
    raw = username.strip()
    lower = raw.lower()
    candidates = [
        "https://x.com/%s" % lower,
        "https://twitter.com/%s" % lower,
        "http://twitter.com/%s" % lower,
        "https://www.twitter.com/%s" % lower,
        "https://www.x.com/%s" % lower,
    ]
    if raw != lower:
        candidates.extend(
            [
                "https://x.com/%s" % raw,
                "https://twitter.com/%s" % raw,
                "http://twitter.com/%s" % raw,
            ]
        )
    return list(dict.fromkeys(candidates))


def _format_cents(credits):
    """A price in credits as cents for a sentence every client shows, such as 1 or 1.5; old app
    builds count 1,000 credits to the cent, so these sentences never quote credits."""
    from apps.analyzer import ai_credits

    return "%g" % round(credits * ai_credits.CREDIT_USD * 100, 4)


def _quoted_post_id(tweet):
    """The id of the post a tweet quotes, or None."""
    referenced = tweet.get("referenced_tweets") or tweet.get("referenced_posts") or []
    for ref in referenced:
        if isinstance(ref, dict) and ref.get("type") == "quoted" and ref.get("id"):
            return str(ref["id"])
    return None


def billable_post_counts(tweets, media_by_key, quoted_tweets_by_id):
    """(media_posts, quoted_posts) among the posts a fetch delivers, for the prices in
    apps/analyzer/ai_credits.py spend_x.

    twitter_fetcher.py: A media post has its own photo, video or GIF among the media X returned.
    A quoted post counts once for each delivered post it's expanded into (tweet_story embeds it),
    whatever media it has; a quote of a post X didn't return isn't expanded and costs nothing.
    """
    media_posts = 0
    quoted_posts = 0
    for tweet in tweets:
        if not isinstance(tweet, dict):
            continue
        media_keys = (tweet.get("attachments") or {}).get("media_keys") or []
        if any(key in media_by_key for key in media_keys):
            media_posts += 1
        quoted_id = _quoted_post_id(tweet)
        if quoted_id and isinstance(quoted_tweets_by_id.get(quoted_id), dict):
            quoted_posts += 1
    return media_posts, quoted_posts


def user_can_use_x(user, refresh_profile=False):
    """Whether this user can subscribe to, activate, or fetch X feeds right now."""
    if not user or not getattr(user, "is_authenticated", False):
        return False
    profile = getattr(user, "profile", None)
    if not profile:
        return False
    if refresh_profile:
        try:
            profile.refresh_from_db(fields=["is_usage_billing", "stripe_id", "usage_billing_limit"])
        except Exception:
            pass
    from apps.analyzer import ai_credits

    return ai_credits.can_run_x(profile)


def user_active_x_subscriptions(user):
    """Return (active_x_feed_count, lowercase_usernames_set) for one user."""
    from apps.reader.models import UserSubscription

    addresses = (
        UserSubscription.objects.filter(user=user, active=True)
        .filter(Q(feed__feed_address__icontains="twitter.com/") | Q(feed__feed_address__icontains="x.com/"))
        .values_list("feed__feed_address", flat=True)
    )
    count = 0
    usernames = set()
    for addr in addresses:
        username = extract_x_username(addr)
        if username:
            count += 1
            usernames.add(username.lower())
    return count, usernames


def x_access_denial_reason(user, refresh_profile=False):
    """Machine-readable reason user cannot add/refresh X feeds, or None when allowed."""
    if not getattr(settings, "X_API_BEARER_TOKEN", None):
        return "unavailable"
    if not user or not getattr(user, "is_authenticated", False):
        return "billing_off"
    profile = getattr(user, "profile", None)
    if not profile:
        return "billing_off"
    if refresh_profile:
        try:
            profile.refresh_from_db(fields=["is_usage_billing", "stripe_id", "usage_billing_limit"])
        except Exception:
            pass
    from apps.analyzer import ai_credits

    return ai_credits.x_pause_reason(profile)


def x_url_denial_reason(user, url, refresh_profile=False):
    """Machine-readable X denial reason for url, or None for non-X URLs / allowed access."""
    if not is_x_host(url):
        return None
    if not extract_x_username(url):
        return "unsupported"
    return x_access_denial_reason(user, refresh_profile=refresh_profile)


def x_access_error(user, target_username=None, refresh_profile=False, for_refresh=False):
    """Return a user-facing denial message when user cannot add/refresh an X feed, else None."""
    reason = x_access_denial_reason(user, refresh_profile=refresh_profile)
    return x_denial_message(reason, user, for_refresh=for_refresh)


def x_denial_message(reason, user, for_refresh=False):
    """The message x_access_error tells user for an x_access_denial_reason, or None for None. twitter_fetcher.py: a
    teammate's reasons (apps/analyzer/ai_credits.py x_pause_reason) are told in the team's words
    (apps/team/x_feeds.py team_x_message)."""
    from apps.analyzer import ai_credits
    from apps.team.x_feeds import TEAM_REASONS, team_x_message

    if reason is None:
        return None
    if reason in TEAM_REASONS:
        return team_x_message(reason, user, for_refresh=for_refresh)
    if reason == "unavailable":
        return gettext("X feeds are not currently available.")
    if reason == "billing_unavailable":
        return gettext("Usage billing isn't currently available for X feeds.")
    if reason == "limit":
        limit = getattr(getattr(user, "profile", None), "usage_billing_limit", None)
        if limit:
            return gettext(
                "Your usage credits reached your $%(limit)s monthly limit. Raise or remove it in Usage credits to keep X feeds updating."
            ) % {"limit": ("%.2f" % float(limit))}
        return gettext("Your usage credits reached your monthly limit. Raise or remove it in Usage credits.")
    params = {
        "post_cents": _format_cents(ai_credits.X_POST_CREDITS),
        "media_post_cents": _format_cents(ai_credits.X_MEDIA_POST_CREDITS),
    }
    if for_refresh:
        return (
            gettext(
                "Turn on usage billing in Account > Usage credits to refresh X feeds. X posts cost %(post_cents)s¢ each, or %(media_post_cents)s¢ with photos or video."
            )
            % params
        )
    return (
        gettext(
            "Turn on usage billing in Account > Usage credits to follow X accounts. X posts cost %(post_cents)s¢ each, or %(media_post_cents)s¢ with photos or video."
        )
        % params
    )


def x_url_access_error(user, url, refresh_profile=False):
    """Validate an arbitrary URL against X subscription rules. Returns None for non-X URLs."""
    if not is_x_host(url):
        return None
    username = extract_x_username(url)
    if not username:
        return gettext("Only individual X user profiles (x.com/username) are supported.")
    return x_access_error(user, target_username=username, refresh_profile=refresh_profile)


def eligible_x_subscriber_ids(feed_id):
    """User IDs with an active subscription to feed_id that can currently run and pay for X feeds."""
    return list(eligible_x_payers(feed_id))


def eligible_x_payers(feed_id):
    """{user id: the Profile whose usage billing pays for their X feeds} for eligible_x_subscriber_ids.

    twitter_fetcher.py: the account's own, or on an active team its owner's, whatever usage billing a teammate has of
    their own (apps/team/x_feeds.py x_payers). So the followers read are those with usage billing and those with
    Premium Pro, which everyone on an active team holds, and whether the payer can pay is asked once for each payer.
    """
    if not feed_id:
        return {}
    from apps.analyzer import ai_credits
    from apps.reader.models import UserSubscription
    from apps.team.x_feeds import x_payers

    if ai_credits.is_unlimited() or not ai_credits.is_billing_available():
        return {}
    billed = (
        Q(user__profile__is_usage_billing=True)
        & ~Q(user__profile__stripe_id=None)
        & ~Q(user__profile__stripe_id="")
    )
    subs = (
        UserSubscription.objects.select_related("user__profile")
        .filter(feed_id=feed_id, active=True)
        .filter(billed | Q(user__profile__is_pro=True))
    )
    payers = x_payers([sub.user.profile for sub in subs])
    can_pay = {}
    for payer in payers.values():
        if payer.user_id not in can_pay:
            can_pay[payer.user_id] = ai_credits.can_run_x(payer)
    return {user_id: payer for user_id, payer in payers.items() if can_pay[payer.user_id]}


def charge_x_feed_subscribers(
    feed_id, posts=0, media_posts=0, quoted_posts=0, requesting_user_id=None, charge_id=None
):
    """Bill the posts delivered to each active eligible subscriber (and any requesting caller) at
    the prices in apps/analyzer/ai_credits.py spend_x.

    Called after stories persist and the cursor commits. Uses charge_id idempotency in
    ai_credits.spend_x so retries never double-charge. See utils/twitter_fetcher.py.

    twitter_fetcher.py: a team is charged once for all of its people the fetch is for, on its owner's account, and
    retries are told apart there. Returns {charged user id: microdollars} (apps/team/x_feeds.py x_charges).
    """
    posts = max(0, int(posts or 0))
    if not posts:
        return {}
    from apps.analyzer import ai_credits
    from apps.profile.models import Profile
    from apps.team.x_feeds import x_charges

    if ai_credits.is_unlimited() or not ai_credits.is_billing_available():
        return {}

    payers = eligible_x_payers(feed_id)
    if requesting_user_id and requesting_user_id not in payers:
        try:
            req_profile = Profile.objects.get(user_id=requesting_user_id)
        except Profile.DoesNotExist:
            req_profile = None
        if req_profile and ai_credits.can_run_x(req_profile):
            payers[int(requesting_user_id)] = req_profile.credits_profile

    charged = {}
    for uid, listed_feed_id, shared_by in x_charges(feed_id, payers):
        micro = ai_credits.spend_x(
            uid,
            listed_feed_id,
            posts=posts,
            media_posts=media_posts,
            quoted_posts=quoted_posts,
            charge_id=charge_id,
            shared_by=shared_by,
        )
        if micro:
            charged[uid] = micro
    return charged


def preload_x_fetch_options(feed, options):
    """Preload X authorization state on the caller's thread before @timelimit spawns a worker thread.

    Avoids opening a dangling Postgres connection inside FetchFeed.fetch()'s daemon thread
    and keeps Django TestCase transactions visible. See utils/feed_fetcher.py.
    """
    from apps.analyzer import ai_credits

    opts = dict(options or {})
    user_id = opts.get("requesting_user_id")
    if user_id is not None:
        if user_id:
            try:
                opts["_x_requesting_user"] = User.objects.select_related("profile").get(pk=user_id)
            except User.DoesNotExist:
                opts["_x_requesting_user"] = None
        else:
            opts["_x_requesting_user"] = None
    elif not ai_credits.is_unlimited():
        opts["_x_eligible_ids"] = eligible_x_subscriber_ids(getattr(feed, "pk", None))
    return opts


def charge_x_feed_commit(feed_id, pending_commit):
    """Bill subscribers for a committed pending_state_commit produced by TwitterFetcher.

    twitter_fetcher.py: A billing dict from before media and quoted posts were priced apart
    has neither count, and its posts are billed at the plain post price. Its lookups are free.
    """
    if not pending_commit or not isinstance(pending_commit, dict):
        return {}
    billing = pending_commit.get("billing")
    if not isinstance(billing, dict):
        return {}
    return charge_x_feed_subscribers(
        feed_id,
        posts=billing.get("posts", 0),
        media_posts=billing.get("media_posts", 0),
        quoted_posts=billing.get("quoted_posts", 0),
        requesting_user_id=billing.get("requesting_user_id"),
        charge_id=billing.get("charge_id"),
    )


def authenticated_x_user(request):
    """Return the genuinely authenticated User for request (session or secret_token), never
    the HOMEPAGE_USERNAME account that get_user(request) substitutes for anonymous visitors.
    See utils/twitter_fetcher.py.
    """
    user = getattr(request, "user", None)
    if user is not None and getattr(user, "is_authenticated", False):
        return user
    if hasattr(request, "POST"):
        secret_token = request.POST.get("secret_token") or request.GET.get("secret_token")
        if secret_token:
            try:
                resolved = User.objects.select_related("profile").get(profile__secret_token=secret_token)
                request.user = resolved
                return resolved
            except User.DoesNotExist:
                pass
    return None


def x_refresh_caller_check(request, feed, r=None):
    """Return (error_message, requesting_user_id) for a manual X feed refresh request.

    Callers invoke this before Feed.update() so ineligible or anonymous readers cannot
    trigger paid X API calls or increment errors on the shared feed.
    """
    user = authenticated_x_user(request)
    if not user:
        return x_access_error(None, for_refresh=True), 0
    if not getattr(settings, "X_API_BEARER_TOKEN", None):
        return gettext("X feeds are not currently available."), user.pk
    username = extract_x_username(feed.feed_address)
    if not username:
        return gettext("Only individual X user profiles (x.com/username) are supported."), user.pk
    err = x_access_error(user, target_username=username, for_refresh=True)
    if err:
        return err, user.pk
    return None, user.pk


def _load_feed_state(r, feed_id):
    if not feed_id:
        return {}
    raw = r.get(FEED_STATE_KEY % feed_id)
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _save_feed_state(r, feed_id, state):
    if not feed_id:
        return
    r.set(FEED_STATE_KEY % feed_id, json.dumps(state), ex=FEED_STATE_TTL)


def _reserve_daily_posts(r, feed_id, today, requested):
    """Atomically claim up to requested posts from a feed's UTC daily post cap.

    Returns the number of posts reserved (>= MIN_TIMELINE_RESULTS), or 0 when the daily
    cap cannot fit a minimum X API v2 page. See utils/twitter_fetcher.py.
    """
    if not feed_id:
        return max(MIN_TIMELINE_RESULTS, min(MAX_TIMELINE_RESULTS, int(requested)))
    key = FEED_DAY_POSTS_KEY % (feed_id, today)
    current = int((r.hgetall(key) or {}).get("posts") or 0)
    remaining = FEED_MAX_POSTS_PER_DAY - current
    if remaining < MIN_TIMELINE_RESULTS:
        return 0
    claim = max(MIN_TIMELINE_RESULTS, min(int(requested), remaining))
    pipe = r.pipeline(transaction=True)
    pipe.hincrby(key, "posts", claim)
    pipe.expire(key, FEED_DAY_POSTS_TTL)
    new_total = int(pipe.execute()[0])
    if new_total <= FEED_MAX_POSTS_PER_DAY:
        return claim
    # Another worker claimed concurrently: trim down to what still fits, or roll back all.
    overshoot = new_total - FEED_MAX_POSTS_PER_DAY
    kept = claim - overshoot
    if kept >= MIN_TIMELINE_RESULTS:
        r.hincrby(key, "posts", -overshoot)
        return kept
    r.hincrby(key, "posts", -claim)
    return 0


def _settle_daily_posts(r, feed_id, today, reserved, actual):
    """Adjust a daily post reservation after X replies with actual count."""
    if not feed_id:
        return
    delta = int(actual) - int(reserved)
    if delta:
        key = FEED_DAY_POSTS_KEY % (feed_id, today)
        pipe = r.pipeline(transaction=True)
        pipe.hincrby(key, "posts", delta)
        pipe.expire(key, FEED_DAY_POSTS_TTL)
        pipe.execute()


def _apply_state_commit(state, pending_commit):
    """Return updated state dict or None if expected starting cursor/token changed."""
    if "expected_since_id" in pending_commit:
        if (state.get("since_id") or None) != (pending_commit.get("expected_since_id") or None):
            return None
    if "expected_next_token" in pending_commit:
        if (state.get("pending_next_token") or None) != (pending_commit.get("expected_next_token") or None):
            return None

    updated = dict(state)
    if pending_commit.get("enabled"):
        updated["enabled"] = True
    if "quiet" in pending_commit:
        updated["quiet"] = int(pending_commit["quiet"])

    new_since = pending_commit.get("since_id")
    if new_since and NUMERIC_ID_RE.match(str(new_since)):
        existing = updated.get("since_id")
        existing_int = int(existing) if (existing and NUMERIC_ID_RE.match(str(existing))) else 0
        if int(new_since) >= existing_int:
            updated["since_id"] = str(new_since)
        updated.pop("skip_story_since_id", None)

    if pending_commit.get("clear_pending"):
        updated.pop("pending_next_token", None)
        updated.pop("pending_since_id", None)
    elif pending_commit.get("pending_next_token"):
        updated["pending_next_token"] = str(pending_commit["pending_next_token"])
        pending_since = pending_commit.get("pending_since_id")
        if pending_since and NUMERIC_ID_RE.match(str(pending_since)):
            existing_pending = updated.get("pending_since_id")
            existing_p_int = (
                int(existing_pending)
                if (existing_pending and NUMERIC_ID_RE.match(str(existing_pending)))
                else 0
            )
            updated["pending_since_id"] = str(max(existing_p_int, int(pending_since)))
    return updated


def commit_x_feed_state(feed_id, pending_commit, r=None):
    """Atomically commit an X feed's cursor/pagination token after stories are persisted.

    Checks that starting since_id and pending_next_token still match via a Redis CAS Lua
    script (falling back to direct check on FakeRedis) so overlapping workers cannot
    overwrite newer pagination progress or move since_id backward. Returns True if written.
    Called from utils/feed_fetcher.py only once ProcessFeed.process() returns FEED_OK with
    no entry errors and no lease loss. See utils/twitter_fetcher.py.
    """
    if not feed_id or not pending_commit:
        return False
    conn = r or redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    key = FEED_STATE_KEY % feed_id
    for _ in range(3):
        raw = conn.get(key)
        try:
            state = json.loads(raw) if raw else {}
            if not isinstance(state, dict):
                state = {}
        except ValueError:
            state = {}
        updated = _apply_state_commit(state, pending_commit)
        if updated is None:
            return False
        serialized = json.dumps(updated)
        if hasattr(conn, "eval"):
            expected_raw = raw if raw is not None else ""
            if conn.eval(COMMIT_STATE_CAS_LUA, 1, key, expected_raw, serialized, str(FEED_STATE_TTL)):
                return True
            continue
        conn.set(key, serialized, ex=FEED_STATE_TTL)
        return True
    return False


def mark_x_feed_enabled(feed_id, r=None):
    """Mark an X feed active for scheduled polling after a usage-billed reader subscribes."""
    if not feed_id:
        return
    conn = r or redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    state = _load_feed_state(conn, feed_id)
    if not state.get("enabled"):
        state["enabled"] = True
        _save_feed_state(conn, feed_id, state)


def twitter_fetch_floor_minutes(address, feed_id=None, r=None):
    """Minimum scheduling interval in minutes for an X/Twitter feed, or None for other hosts.

    Active feeds fetch at most every 2 hours and back off exponentially while quiet up to
    24 hours. Dormant legacy feeds and unsupported list/search URLs wait 24 hours.
    See utils/twitter_fetcher.py.
    """
    if not is_x_host(address):
        return None
    if not is_x_user_address(address):
        return MAX_FETCH_MINUTES
    if not feed_id:
        return MIN_FETCH_MINUTES
    conn = r or redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    state = _load_feed_state(conn, feed_id)
    if not state.get("enabled") and not getattr(settings, "X_API_FETCH_LEGACY_FEEDS", False):
        return MAX_FETCH_MINUTES
    quiet = max(0, int(state.get("quiet") or 0))
    return min(MIN_FETCH_MINUTES * (2 ** min(quiet, 6)), MAX_FETCH_MINUTES)


def _extract_status_url(url):
    """Return (username_or_none, tweet_id) for an x.com or twitter.com status URL (utils/twitter_fetcher.py)."""
    if not isinstance(url, str):
        return None, None
    match = X_STATUS_URL_RE.match(url.strip())
    if not match:
        return None, None
    handle, tweet_id = match.group(1), match.group(2)
    if handle and handle.lower() == "i":
        handle = None
    return handle, tweet_id


def _truncate_title(text):
    collapsed = " ".join(text.split())
    if len(collapsed) <= MAX_TITLE_LENGTH:
        return collapsed
    truncated = collapsed[:MAX_TITLE_LENGTH].rsplit(" ", 1)[0]
    if not truncated:
        truncated = collapsed[:MAX_TITLE_LENGTH]
    return truncated + "\u2026"


def _select_video_variant(variants):
    best_mp4 = None
    best_mp4_bitrate = -1
    fallback = None
    for variant in variants or []:
        if not isinstance(variant, dict):
            continue
        url = _safe_http_url(variant.get("url"))
        if not url:
            continue
        if not fallback:
            fallback = url
        if variant.get("content_type") == "video/mp4":
            bitrate = int(variant.get("bit_rate") or variant.get("bitrate") or 0)
            if bitrate >= best_mp4_bitrate:
                best_mp4_bitrate = bitrate
                best_mp4 = url
    return best_mp4 or fallback


def _map_api_error_status(result):
    if result.status and result.status != 200:
        return result.status
    combined = ("%s %s" % (result.error_title, result.error_message)).lower()
    if "not found" in combined or "could not find" in combined:
        return 404
    if "suspended" in combined:
        return 410
    if "not authorized" in combined or "authorization" in combined or "forbidden" in combined:
        return 403
    return 502


class TwitterFetcher:
    def __init__(self, feed, options=None, client=None, r=None):
        self.feed = feed
        self.options = options or {}
        self.address = self.feed.feed_address
        self.r = r or redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.client = client or XApiClient()
        self.rate_limited = False
        self.not_modified = False
        self.caller_denied = False
        self.fetch_skipped = False
        self.http_error_status = None
        self.error_message = None
        self.retry_after = None
        self.pending_state_commit = None

    def commit_state(self):
        """Commit pending_state_commit for this feed once stories are persisted."""
        if self.pending_state_commit:
            commit_x_feed_state(getattr(self.feed, "pk", None), self.pending_state_commit, r=self.r)
            self.pending_state_commit = None

    def extract_username(self):
        return extract_x_username(self.address)

    def _record_event(self, event):
        """Record a fetch-level event into XApiBudget for /monitor/x-api (utils/twitter_fetcher.py)."""
        budget = getattr(self.client, "budget", None)
        if budget is not None:
            budget.record_event(event)

    def _fail(self, status, message, rate_limited=False, retry_after=None, caller_denied=False):
        self.http_error_status = status
        self.error_message = message
        self.rate_limited = rate_limited
        self.retry_after = retry_after
        self.caller_denied = caller_denied
        return None

    def _acquire_feed_lock(self, feed_id):
        if not feed_id:
            return None
        token = uuid.uuid4().hex
        if self.r.set(FEED_LOCK_KEY % feed_id, token, ex=FEED_LOCK_TTL, nx=True):
            return token
        return False

    def _release_feed_lock(self, feed_id, token):
        if not feed_id or not token:
            return
        key = FEED_LOCK_KEY % feed_id
        if hasattr(self.r, "eval"):
            self.r.eval(RELEASE_LOCK_LUA, 1, key, token)
        elif self.r.get(key) == token:
            self.r.delete(key)

    def _resolve_requesting_user(self):
        if "_x_requesting_user" in self.options:
            return self.options["_x_requesting_user"], True
        user_id = self.options.get("requesting_user_id")
        if user_id is None:
            return None, False
        if not user_id:
            return None, True
        try:
            return User.objects.select_related("profile").get(pk=user_id), True
        except User.DoesNotExist:
            return None, True

    def _authorize_fetch(self, username, state, reader_requested):
        """Return (error_message, is_caller_denial)."""
        from apps.analyzer import ai_credits

        requesting_user, has_caller = self._resolve_requesting_user()
        if has_caller:
            err = x_access_error(requesting_user, target_username=username, for_refresh=True)
            return (err, True) if err else (None, False)

        if (
            not reader_requested
            and not state.get("enabled")
            and bool(getattr(self.feed, "fetched_once", False))
            and not getattr(settings, "X_API_FETCH_LEGACY_FEEDS", False)
        ):
            return "Legacy X feed paused until refreshed with usage billing", False

        if ai_credits.is_unlimited():
            if (getattr(self.feed, "active_subscribers", 0) or 0) <= 0:
                return "X feed has no active subscribers", False
            return None, False

        if "_x_eligible_ids" in self.options:
            eligible_ids = self.options["_x_eligible_ids"]
        else:
            eligible_ids = eligible_x_subscriber_ids(getattr(self.feed, "pk", None))
        if not eligible_ids:
            return "X feeds require active usage billing", False
        return None, False

    def _get_cached_profile(self, username):
        raw = self.r.get(USER_CACHE_KEY % username.lower())
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) and data.get("id") else None
        except ValueError:
            return None

    def _get_cached_profile_by_id(self, user_id):
        uid = str(user_id or "").strip()
        if not uid:
            return None
        raw = self.r.get(USER_ID_CACHE_KEY % uid)
        if not raw:
            return None
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) and data.get("id") else None
        except ValueError:
            return None

    def _save_cached_profile(self, username, profile):
        handle = (profile.get("username") or username or "").strip()
        entry = {
            "id": str(profile["id"]),
            "username": handle,
            "name": profile.get("name") or handle,
            "profile_image_url": profile.get("profile_image_url") or "",
            "description": profile.get("description") or "",
            "protected": bool(profile.get("protected", False)),
        }
        serialized = json.dumps(entry)
        if username:
            self.r.set(USER_CACHE_KEY % username.lower(), serialized, ex=USER_CACHE_TTL)
        if handle:
            canonical_lower = handle.lower()
            if not username or canonical_lower != username.lower():
                self.r.set(USER_CACHE_KEY % canonical_lower, serialized, ex=USER_CACHE_TTL)
        self.r.set(USER_ID_CACHE_KEY % entry["id"], serialized, ex=USER_CACHE_TTL)
        return entry

    def _invalidate_cached_profile(self, username):
        cached = self._get_cached_profile(username)
        self.r.delete(USER_CACHE_KEY % username.lower())
        if cached and cached.get("id"):
            self.r.delete(USER_ID_CACHE_KEY % str(cached["id"]))

    def _resolve_quoted_authors(self, tweets, quoted_tweets_by_id, users_by_id, kind):
        """Populate users_by_id for quoted tweets via 30-day cache + batch /2/users lookup.

        Network or throttle failures fall back to URL-parsed @handles so already-fetched tweets
        still deliver. Readers aren't charged for these lookups. See utils/twitter_fetcher.py.
        """
        if not quoted_tweets_by_id:
            return

        needed_ids = []
        seen_needed = set()
        handle_hints = {}
        for tweet in tweets:
            if not isinstance(tweet, dict):
                continue
            referenced = tweet.get("referenced_tweets") or tweet.get("referenced_posts") or []
            quoted_id = None
            for ref in referenced:
                if isinstance(ref, dict) and ref.get("type") == "quoted" and ref.get("id"):
                    quoted_id = str(ref["id"])
                    break
            if not quoted_id:
                continue
            quoted_tweet = quoted_tweets_by_id.get(quoted_id)
            if not isinstance(quoted_tweet, dict):
                continue
            author_id = str(quoted_tweet.get("author_id") or "").strip()
            if not author_id or author_id in users_by_id or not NUMERIC_ID_RE.match(author_id):
                continue
            if author_id not in handle_hints:
                note = tweet.get("note_tweet") or tweet.get("note_post") or {}
                note_urls = (note.get("entities") or {}).get("urls") or [] if isinstance(note, dict) else []
                tweet_urls = (tweet.get("entities") or {}).get("urls") or []
                for url_entity in list(note_urls) + list(tweet_urls):
                    if not isinstance(url_entity, dict):
                        continue
                    for candidate in (url_entity.get("unwound_url"), url_entity.get("expanded_url")):
                        url_handle, url_status_id = _extract_status_url(candidate)
                        if url_status_id == quoted_id and url_handle:
                            handle_hints[author_id] = url_handle
                            break
                    if author_id in handle_hints:
                        break
            if author_id not in seen_needed:
                seen_needed.add(author_id)
                needed_ids.append(author_id)

        missing_ids = []
        for author_id in needed_ids:
            cached = self._get_cached_profile_by_id(author_id)
            if cached:
                users_by_id[author_id] = cached
                continue
            hint_handle = handle_hints.get(author_id)
            if hint_handle:
                by_name = self._get_cached_profile(hint_handle)
                if by_name and str(by_name.get("id")) == author_id:
                    self.r.set(USER_ID_CACHE_KEY % author_id, json.dumps(by_name), ex=USER_CACHE_TTL)
                    users_by_id[author_id] = by_name
                    continue
            missing_ids.append(author_id)

        if not missing_ids:
            return

        for offset in range(0, len(missing_ids), MAX_USERS_LOOKUP):
            chunk = missing_ids[offset : offset + MAX_USERS_LOOKUP]
            user_result = self.client.get_users_by_ids(chunk, kind=kind)
            if not user_result.ok or not isinstance(user_result.payload, dict):
                logging.debug(
                    "   ---> X quoted author lookup skipped (%s): %s"
                    % (user_result.status or user_result.denied, user_result.error_message)
                )
                break
            for inc_user in user_result.payload.get("data") or []:
                if isinstance(inc_user, dict) and inc_user.get("id"):
                    saved = self._save_cached_profile(inc_user.get("username") or "", inc_user)
                    users_by_id[str(saved["id"])] = saved

    def _resolve_since_id(self, state):
        stored = state.get("since_id")
        if stored and NUMERIC_ID_RE.match(str(stored)):
            return str(stored)
        if state.get("skip_story_since_id"):
            return None
        feed_id = getattr(self.feed, "pk", None)
        if not feed_id:
            return None
        from apps.rss_feeds.models import MStory

        # Only recover since_id from recent tweets so legacy Twitter feeds do not trigger
        # multi-year pagination backfills when Redis state is missing (utils/twitter_fetcher.py).
        cutoff = utcnow() - datetime.timedelta(days=MSTORY_SINCE_ID_MAX_AGE_DAYS)
        try:
            latest = (
                MStory.objects(story_feed_id=feed_id, story_date__gte=cutoff)
                .order_by("-story_date")
                .only("story_guid")
                .limit(10)
            )
            best_id = None
            for story in latest:
                match = TWEET_GUID_RE.match(story.story_guid or "")
                if match:
                    candidate = int(match.group(1))
                    if best_id is None or candidate > best_id:
                        best_id = candidate
            return str(best_id) if best_id is not None else None
        except Exception as e:
            logging.debug("   ---> X since_id Mongo fallback skipped for feed %s: %s" % (feed_id, e))
            return None

    def fetch(self, address=None):
        """Return an Atom 1.0 XML string for an individual X user feed, or None.

        When tweets are returned, the new since_id / pagination cursor is staged in
        self.pending_state_commit instead of being written to Redis immediately so the
        caller can commit it only after ProcessFeed stores the stories.
        """
        self.rate_limited = False
        self.not_modified = False
        self.caller_denied = False
        self.fetch_skipped = False
        self.http_error_status = None
        self.error_message = None
        self.retry_after = None
        self.pending_state_commit = None

        if address:
            self.address = address
        else:
            self.address = self.feed.feed_address

        if not self.client.bearer_token():
            return self._fail(503, "X API is not configured")

        username = self.extract_username()
        if not username:
            return self._fail(410, "Only individual X user feeds are supported")

        feed_id = getattr(self.feed, "pk", None)
        reader_requested = bool(self.options.get("reader_requested") or self.options.get("force"))
        state = _load_feed_state(self.r, feed_id)

        auth_error, is_caller_denial = self._authorize_fetch(username, state, reader_requested)
        if auth_error:
            return self._fail(403, auth_error, caller_denied=is_caller_denial)

        lock_token = self._acquire_feed_lock(feed_id)
        if lock_token is False:
            self.fetch_skipped = True
            self._record_event("fetch_lock_skipped")
            return None

        try:
            return self._fetch_locked(feed_id, username, reader_requested)
        finally:
            self._release_feed_lock(feed_id, lock_token)

    def _fetch_locked(self, feed_id, username, reader_requested):
        state = _load_feed_state(self.r, feed_id)
        today = utcnow().strftime("%Y%m%d")
        kind = ONE_OFF if reader_requested else SCHEDULED

        since_id = self._resolve_since_id(state)
        base_limit = MAX_RESULTS_PER_FETCH if since_id else FIRST_FETCH_LIMIT
        first_claim = _reserve_daily_posts(self.r, feed_id, today, base_limit)
        if not first_claim:
            self._record_event("daily_feed_cap_429")
            return self._fail(429, "X feed daily post cap reached", rate_limited=True)

        profile = self._get_cached_profile(username)
        if profile:
            self._record_event("profile_cache_hit")
        else:
            self._record_event("profile_cache_miss")
            user_result = self.client.get_user_by_username(username, kind=kind)
            if user_result.throttled:
                _settle_daily_posts(self.r, feed_id, today, first_claim, 0)
                return self._fail(
                    user_result.status or 429,
                    user_result.error_message or "X API rate limit reached",
                    rate_limited=True,
                    retry_after=user_result.retry_after,
                )
            if not user_result.ok or not isinstance(user_result.payload.get("data"), dict):
                _settle_daily_posts(self.r, feed_id, today, first_claim, 0)
                status = _map_api_error_status(user_result)
                return self._fail(status, user_result.error_message or "X user lookup failed")
            profile = self._save_cached_profile(username, user_result.payload["data"])

        if profile.get("protected"):
            _settle_daily_posts(self.r, feed_id, today, first_claim, 0)
            return self._fail(403, "X account is protected")

        exclude_replies_retweets = bool(getattr(settings, "X_API_EXCLUDE_REPLIES_RETWEETS", True))
        all_tweets = []
        seen_tweet_ids = set()
        media_by_key = {}
        quoted_tweets_by_id = {}
        users_by_id = {str(profile["id"]): profile}

        starting_state_since = state.get("since_id") or None
        starting_state_token = state.get("pending_next_token") or None
        next_token = starting_state_token if since_id else None
        pending_since_raw = state.get("pending_since_id") if next_token else None
        interval_high_water = (
            int(pending_since_raw)
            if (pending_since_raw and NUMERIC_ID_RE.match(str(pending_since_raw)))
            else (int(since_id) if since_id else 0)
        )
        max_pages = MAX_PAGES_PER_FETCH if since_id else 1
        page_claim = first_claim
        stopped_with_token = None

        for page_index in range(max_pages):
            if page_index > 0:
                page_claim = _reserve_daily_posts(self.r, feed_id, today, MAX_RESULTS_PER_FETCH)
                if not page_claim:
                    self._record_event("daily_feed_cap_429")
                    stopped_with_token = next_token
                    break

            timeline_result = self.client.get_user_tweets(
                profile["id"],
                since_id=since_id,
                pagination_token=next_token,
                max_results=page_claim,
                exclude_replies_retweets=exclude_replies_retweets,
                kind=kind,
            )
            if timeline_result.ok and isinstance(timeline_result.payload, dict):
                payload = timeline_result.payload
                if "data" not in payload and payload.get("errors"):
                    _settle_daily_posts(self.r, feed_id, today, page_claim, 0)
                    if all_tweets:
                        stopped_with_token = next_token
                        break
                    status = _map_api_error_status(timeline_result)
                    if status in (403, 404, 410):
                        self._invalidate_cached_profile(username)
                    return self._fail(status, timeline_result.error_message or "X timeline unavailable")

                page_tweets = payload.get("data") or []
                page_posts_billed = timeline_result.posts or len(page_tweets)
                _settle_daily_posts(self.r, feed_id, today, page_claim, page_posts_billed)
                for tweet in page_tweets:
                    tweet_id = str(tweet.get("id") or "")
                    if tweet_id and tweet_id in seen_tweet_ids:
                        continue
                    if tweet_id:
                        seen_tweet_ids.add(tweet_id)
                        if NUMERIC_ID_RE.match(tweet_id):
                            interval_high_water = max(interval_high_water, int(tweet_id))
                    all_tweets.append(tweet)

                includes = payload.get("includes") or {}
                for media in includes.get("media") or []:
                    if isinstance(media, dict) and media.get("media_key"):
                        media_by_key[media["media_key"]] = media
                for inc_tweet in includes.get("tweets") or includes.get("posts") or []:
                    if isinstance(inc_tweet, dict) and inc_tweet.get("id"):
                        quoted_tweets_by_id[str(inc_tweet["id"])] = inc_tweet
                for inc_user in includes.get("users") or []:
                    if isinstance(inc_user, dict) and inc_user.get("id"):
                        inc_user_id = str(inc_user["id"])
                        users_by_id[inc_user_id] = inc_user
                        if (
                            inc_user.get("username")
                            and inc_user_id != str(profile["id"])
                            and "protected" in inc_user
                        ):
                            self._save_cached_profile(inc_user["username"], inc_user)

                page_next = (payload.get("meta") or {}).get("next_token")
                if since_id and page_next and page_tweets:
                    next_token = page_next
                    if page_index + 1 >= max_pages:
                        stopped_with_token = next_token
                else:
                    next_token = None
                    break
            else:
                if not timeline_result.ambiguous_billing:
                    _settle_daily_posts(self.r, feed_id, today, page_claim, 0)
                if all_tweets:
                    stopped_with_token = next_token
                    break
                if timeline_result.throttled:
                    return self._fail(
                        timeline_result.status or 429,
                        timeline_result.error_message or "X API rate limit reached",
                        rate_limited=True,
                        retry_after=timeline_result.retry_after,
                    )
                err_lower = timeline_result.error_message.lower()
                if timeline_result.status == 400 and next_token and "pagination_token" in err_lower:
                    state.pop("pending_next_token", None)
                    state.pop("pending_since_id", None)
                    _save_feed_state(self.r, feed_id, state)
                    return self._fail(400, timeline_result.error_message)
                if timeline_result.status == 400 and since_id and "since_id" in err_lower:
                    state.pop("since_id", None)
                    state.pop("pending_next_token", None)
                    state.pop("pending_since_id", None)
                    state["skip_story_since_id"] = True
                    _save_feed_state(self.r, feed_id, state)
                    return self._fail(400, timeline_result.error_message)
                if timeline_result.status in (403, 404):
                    self._invalidate_cached_profile(username)
                return self._fail(
                    _map_api_error_status(timeline_result),
                    timeline_result.error_message or "X timeline fetch failed",
                )

        req_user_id = self.options.get("requesting_user_id")
        try:
            req_user_id = int(req_user_id) if req_user_id else None
        except (TypeError, ValueError):
            req_user_id = None

        if not all_tweets:
            commit_payload = {
                "enabled": True,
                "quiet": int(state.get("quiet") or 0) + 1,
                "clear_pending": True,
                "expected_since_id": starting_state_since,
                "expected_next_token": starting_state_token,
            }
            if interval_high_water:
                commit_payload["since_id"] = str(interval_high_water)
            # A check that finds nothing new, and the profile lookup a new feed needs, cost
            # readers nothing (apps/analyzer/ai_credits.py).
            commit_x_feed_state(feed_id, commit_payload, r=self.r)
            if since_id:
                self._record_event("fetch_not_modified_304")
                self.not_modified = True
                return None
            self._record_event("fetch_ok_empty")
            return self._build_atom_feed(profile, [], {})

        self._resolve_quoted_authors(all_tweets, quoted_tweets_by_id, users_by_id, kind)

        # Mark enabled now since an authorized fetch completed, but defer advancing
        # since_id / pending_next_token and charging subscribers until ProcessFeed stores them.
        if not state.get("enabled"):
            state["enabled"] = True
            _save_feed_state(self.r, feed_id, state)

        media_posts, quoted_posts = billable_post_counts(all_tweets, media_by_key, quoted_tweets_by_id)
        billing_payload = {
            "posts": len(all_tweets),
            "media_posts": media_posts,
            "quoted_posts": quoted_posts,
            "requesting_user_id": req_user_id,
            "charge_id": uuid.uuid4().hex,
        }
        if stopped_with_token:
            self.pending_state_commit = {
                "enabled": True,
                "quiet": 0,
                "since_id": since_id,
                "pending_next_token": stopped_with_token,
                "pending_since_id": str(interval_high_water) if interval_high_water else None,
                "expected_since_id": starting_state_since,
                "expected_next_token": starting_state_token,
                "billing": billing_payload,
            }
        else:
            self.pending_state_commit = {
                "enabled": True,
                "quiet": 0,
                "since_id": str(interval_high_water) if interval_high_water else None,
                "clear_pending": True,
                "expected_since_id": starting_state_since,
                "expected_next_token": starting_state_token,
                "billing": billing_payload,
            }

        self._record_event("fetch_ok_posts")
        return self._build_atom_feed(
            profile,
            all_tweets,
            media_by_key,
            quoted_tweets_by_id=quoted_tweets_by_id,
            users_by_id=users_by_id,
        )

    def _build_atom_feed(self, profile, tweets, media_by_key, quoted_tweets_by_id=None, users_by_id=None):
        handle = profile["username"]
        display_name = profile.get("name") or handle
        title = (
            "%s (@%s) on X" % (display_name, handle)
            if display_name.lower() != handle.lower()
            else "@%s on X" % handle
        )
        description = profile.get("description") or ("Posts by @%s on X" % handle)
        data = {
            "title": _scrub_xml(title),
            "link": "https://x.com/%s" % handle,
            "description": _scrub_xml(description),
            "lastBuildDate": utcnow(),
            "generator": "NewsBlur X API v2 Fetcher - %s" % settings.NEWSBLUR_URL,
            "docs": None,
            "feed_url": self.address,
        }
        rss = feedgenerator.Atom1Feed(**data)
        for tweet in tweets:
            rss.add_item(
                **self.tweet_story(
                    tweet,
                    profile,
                    media_by_key=media_by_key,
                    quoted_tweets_by_id=quoted_tweets_by_id,
                    users_by_id=users_by_id,
                )
            )
        return rss.writeString("utf-8")

    def tweet_story(
        self, tweet, profile, media_by_key=None, quoted_tweets_by_id=None, users_by_id=None, depth=0
    ):
        """Convert one X API v2 Post dict into feedgenerator.Atom1Feed.add_item kwargs."""
        media_by_key = media_by_key or {}
        quoted_tweets_by_id = quoted_tweets_by_id or {}
        users_by_id = users_by_id or {}
        note = tweet.get("note_tweet") or tweet.get("note_post") or {}
        raw_text = (
            note.get("text") if isinstance(note, dict) and note.get("text") else (tweet.get("text") or "")
        )
        entities = (
            note.get("entities")
            if isinstance(note, dict) and isinstance(note.get("entities"), dict)
            else (tweet.get("entities") or {})
        )
        metrics = tweet.get("public_metrics") or {}
        like_count = int(metrics.get("like_count") or 0)
        retweet_count = int(metrics.get("retweet_count") or 0)
        referenced = tweet.get("referenced_tweets") or tweet.get("referenced_posts") or []
        ref_types = {ref.get("type") for ref in referenced if isinstance(ref, dict)}

        handle = (profile.get("username") or "").strip()
        display_name = (profile.get("name") or handle).strip()
        tweet_id = str(tweet.get("id") or "")
        if handle:
            author_fullname = (
                "%s (@%s)" % (display_name, handle)
                if display_name.lower() != handle.lower()
                else "@%s" % handle
            )
            tweet_link = "https://x.com/%s/status/%s" % (handle, tweet_id)
        else:
            author_fullname = display_name or "X user"
            tweet_link = "https://x.com/i/web/status/%s" % tweet_id
        avatar_url = _safe_http_url(profile.get("profile_image_url"))

        # Resolve one level of quoted tweet from includes.tweets and includes.users (utils/twitter_fetcher.py).
        quoted_story = None
        embedded_quoted_id = None
        quoted_handle_for_title = None
        if depth == 0:
            quoted_id = None
            for ref in referenced:
                if isinstance(ref, dict) and ref.get("type") == "quoted" and ref.get("id"):
                    quoted_id = str(ref["id"])
                    break
            quoted_tweet = quoted_tweets_by_id.get(quoted_id) if quoted_id else None
            if isinstance(quoted_tweet, dict):
                quoted_author_id = str(quoted_tweet.get("author_id") or "")
                quoted_profile = users_by_id.get(quoted_author_id) if quoted_author_id else None
                if not isinstance(quoted_profile, dict):
                    fallback_handle = None
                    all_url_entities = list(entities.get("urls") or [])
                    tweet_urls = (tweet.get("entities") or {}).get("urls") or []
                    if tweet_urls is not entities.get("urls"):
                        all_url_entities.extend(tweet_urls)
                    for url_entity in all_url_entities:
                        if not isinstance(url_entity, dict):
                            continue
                        for candidate in (url_entity.get("unwound_url"), url_entity.get("expanded_url")):
                            url_handle, url_status_id = _extract_status_url(candidate)
                            if url_status_id == quoted_id and url_handle:
                                fallback_handle = url_handle
                                break
                        if fallback_handle:
                            break
                    quoted_profile = {
                        "id": quoted_author_id,
                        "username": fallback_handle or "",
                        "name": fallback_handle or "",
                    }
                quoted_story = self.tweet_story(
                    quoted_tweet,
                    quoted_profile,
                    media_by_key=media_by_key,
                    depth=depth + 1,
                )
                embedded_quoted_id = quoted_id
                quoted_handle_for_title = (quoted_profile.get("username") or "").strip() or None

        categories = set()
        if "retweeted" in ref_types or raw_text.startswith("RT @"):
            categories.add("retweet")
        elif "replied_to" in ref_types or tweet.get("in_reply_to_user_id") or raw_text.startswith("@"):
            categories.add("reply")
        else:
            categories.add("tweet")
        if "quoted" in ref_types:
            categories.add("quote")
        if tweet.get("in_reply_to_user_id") and str(tweet["in_reply_to_user_id"]) == str(profile.get("id")):
            categories.add("reply-to-self")
        if like_count:
            categories.add("liked")
        if retweet_count:
            categories.add("retweeted")

        # Build attached media markup first so we can strip redundant trailing media t.co URLs.
        attached_keys = (tweet.get("attachments") or {}).get("media_keys") or []
        rendered_media_keys = set()
        media_parts = []
        for media_key in attached_keys:
            media = media_by_key.get(media_key)
            if not media:
                continue
            media_type = media.get("type")
            alt = html.escape(media.get("alt_text") or "", quote=True)
            if media_type == "photo":
                src = _safe_http_url(media.get("url"))
                if src:
                    alt_attr = ' alt="%s"' % alt if alt else ""
                    media_parts.append('<img src="%s"%s />' % (html.escape(src, quote=True), alt_attr))
                    rendered_media_keys.add(media_key)
                    categories.add("photo")
            elif media_type in ("video", "animated_gif"):
                video_url = _select_video_variant(media.get("variants"))
                poster = _safe_http_url(media.get("preview_image_url"))
                if video_url:
                    poster_attr = ' poster="%s"' % html.escape(poster, quote=True) if poster else ""
                    loop_attrs = " autoplay loop muted" if media_type == "animated_gif" else ""
                    media_parts.append(
                        '<video src="%s"%s%s playsinline controls></video>'
                        % (html.escape(video_url, quote=True), poster_attr, loop_attrs)
                    )
                    rendered_media_keys.add(media_key)
                    categories.add(media_type)
                elif poster:
                    alt_attr = ' alt="%s"' % alt if alt else ""
                    media_parts.append('<img src="%s"%s />' % (html.escape(poster, quote=True), alt_attr))
                    rendered_media_keys.add(media_key)
                    categories.add(media_type)

        unescaped = html.unescape(raw_text)
        title_text = unescaped
        working = unescaped
        placeholders = []

        def hold(markup):
            idx = len(placeholders)
            placeholders.append(markup)
            return "\x00XLINK%d\x00" % idx

        seen_short_urls = set()
        for url_entity in entities.get("urls") or []:
            if not isinstance(url_entity, dict):
                continue
            short_url = url_entity.get("url") or ""
            if not short_url or short_url in seen_short_urls or short_url not in working:
                continue
            seen_short_urls.add(short_url)
            media_key = url_entity.get("media_key")
            if media_key and media_key in rendered_media_keys:
                working = working.replace(short_url, "")
                title_text = title_text.replace(short_url, "")
                continue
            if embedded_quoted_id:
                _, unwound_status_id = _extract_status_url(url_entity.get("unwound_url"))
                _, expanded_status_id = _extract_status_url(url_entity.get("expanded_url"))
                if embedded_quoted_id in (unwound_status_id, expanded_status_id):
                    working = working.replace(short_url, "")
                    title_text = title_text.replace(short_url, "")
                    continue
            expanded = _safe_http_url(
                url_entity.get("unwound_url") or url_entity.get("expanded_url") or short_url
            )
            display = url_entity.get("display_url") or expanded or short_url
            if expanded:
                categories.add("link")
                markup = '<a href="%s">%s</a>' % (
                    html.escape(expanded, quote=True),
                    html.escape(display, quote=True),
                )
                working = working.replace(short_url, hold(markup))
                title_text = title_text.replace(short_url, display)

        escaped_body = html.escape(working.strip(), quote=True)
        escaped_body = MENTION_RE.sub(
            lambda m: hold('<a href="https://x.com/%s">@%s</a>' % (m.group(1), m.group(1))),
            escaped_body,
        )
        body_html = linebreaks(escaped_body)
        body_html = re.sub(r"\x00XLINK(\d+)\x00", lambda m: placeholders[int(m.group(1))], body_html)

        created_raw = tweet.get("created_at")
        if isinstance(created_raw, datetime.datetime):
            created_date = created_raw
        elif isinstance(created_raw, str) and created_raw:
            created_date = dateutil.parser.parse(created_raw)
        else:
            created_date = utcnow()
        pubdate = (
            created_date.astimezone(datetime.timezone.utc).replace(tzinfo=None)
            if created_date.tzinfo
            else created_date
        )

        formatted_date = DateFormat(pubdate).format("l, F jS, Y g:ia").replace(".", "")
        escaped_handle = html.escape(handle, quote=True)
        escaped_author = html.escape(author_fullname, quote=True)
        escaped_link = html.escape(tweet_link, quote=True)
        avatar_html = (
            '<a href="https://x.com/%s"><img src="%s" style="height: 32px" /></a> '
            % (escaped_handle, html.escape(avatar_url, quote=True))
            if (avatar_url and handle)
            else ""
        )
        if handle:
            author_html = 'Posted by %s<a href="https://x.com/%s">%s</a> on <a href="%s">%s</a>' % (
                avatar_html,
                escaped_handle,
                escaped_author,
                escaped_link,
                formatted_date,
            )
        else:
            author_html = 'Posted on <a href="%s">%s</a>' % (escaped_link, formatted_date)
        entities_html = "<hr />".join(media_parts)
        stats_parts = []
        if like_count:
            stats_parts.append("<b>%s</b> %s" % (like_count, "like" if like_count == 1 else "likes"))
        if retweet_count:
            stats_parts.append(
                "<b>%s</b> %s" % (retweet_count, "repost" if retweet_count == 1 else "reposts")
            )
        stats_html = ("<br /><br />" + ", ".join(stats_parts)) if stats_parts else ""

        body_div_html = '<div class="NB-twitter-rss-tweet">%s</div>' % body_html if body_html else ""
        entities_div_html = (
            '<div class="NB-twitter-rss-entities">%s</div>' % entities_html if entities_html else ""
        )
        quote_div_html = (
            '<div class="NB-twitter-rss-quote-tweet"><blockquote>%s</blockquote></div>'
            % quoted_story["description"]
            if quoted_story
            else ""
        )
        content = (
            '<div class="NB-twitter-rss">'
            "%s%s%s"
            "<hr />"
            '<div class="NB-twitter-rss-author">%s</div>'
            '<div class="NB-twitter-rss-stats">%s</div>'
            "</div>"
        ) % (
            body_div_html,
            entities_div_html,
            quote_div_html,
            author_html,
            stats_html,
        )

        fallback_title = ("Post by @%s" % handle) if handle else "Post on X"
        if not title_text.strip() and quoted_story:
            quoted_title = quoted_story["title"]
            fallback_title = (
                _truncate_title("QT @%s: %s" % (quoted_handle_for_title, quoted_title))
                if quoted_handle_for_title
                else _truncate_title("QT: %s" % quoted_title)
            )
        final_title = _truncate_title(title_text.strip()) or fallback_title
        return {
            "title": _scrub_xml(final_title),
            "link": tweet_link,
            "description": _scrub_xml(content),
            "author_name": _scrub_xml(author_fullname),
            "categories": sorted(categories),
            "unique_id": "tweet:%s" % tweet_id,
            "pubdate": pubdate,
        }
