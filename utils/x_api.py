"""X API v2 pay-per-use client and monthly USD budget for individual X user feeds.

X's hosted MCP server (https://api.x.com/mcp) wraps X API v2 on the same pay-per-use
credit balance ($0.005 per Post read, $0.010 per User read, about $0.005 per media item
returned, 0-result since_id polls free, 24h UTC deduplication soft guarantee, 3M Post
reads/month self-serve cap).
Calling https://api.x.com/2 directly lets NewsBlur control since_id, exclude
replies/retweets, omit author_id expansions (saving $0.010/feed/day via cached user
profiles), and read HTTP 402/429 and retry-after headers directly.

All costs are tracked in integer mills (1/1,000 USD = 1/10 cent) in Redis
(settings.REDIS_FEED_UPDATE_POOL) so web and Celery workers share one exact counter
without floating-point drift. Modeled on utils/redlisten.py:

  * Scheduled background fetches may spend X_API_BACKGROUND_SHARE of the monthly
    budget (SCHEDULED).
  * Reader-requested fetches (adding a feed, refresh, insta-fetch, retry) may spend
    the full monthly budget (ONE_OFF).
  * A request reserves its worst-case cost before it is sent, then settles against
    the resources actually returned.

Running out of budget, hitting the per-minute ceiling, or receiving HTTP 402/429 is
expected backpressure reported on XApiResult, never a raised exception.
See utils/x_api.py.
"""

import datetime
import json
import re
import time
import urllib.parse

import redis
import requests
from django.conf import settings

from utils import log as logging

BASE_URL = "https://api.x.com/2"
USER_AGENT = "NewsBlur/1.0 (+https://www.newsblur.com)"

# Integer cost units: 1 USD = 1,000 mills (10 mills = 1 cent).
MILLS_PER_CENT = 10
POST_READ_MILLS = 5  # $0.005 per Post returned
USER_READ_MILLS = 10  # $0.010 per User returned
# x_api.py: X's bill showed about half a cent for each media item a response returns under
# includes.media, the same as a Post.
MEDIA_READ_MILLS = 5
MAX_MONTHLY_POST_READS = 3_000_000  # X self-serve pay-per-use monthly ceiling

MIN_TIMELINE_RESULTS = 5  # X API v2 minimum max_results on /2/users/{id}/tweets
MAX_TIMELINE_RESULTS = 100  # X API v2 maximum max_results on /2/users/{id}/tweets
MAX_USERS_LOOKUP = 100  # X API v2 maximum IDs per GET /2/users?ids=... request

TWEET_FIELDS = "author_id,created_at,entities,attachments,public_metrics,note_tweet,referenced_tweets,in_reply_to_user_id"
MEDIA_FIELDS = "type,url,preview_image_url,alt_text,variants,width,height"
USER_FIELDS = "name,username,profile_image_url,description,protected"
# Omit author_id and referenced_tweets.id.author_id on user timelines: X API v2 returns the
# timeline owner in includes.users on every non-quote poll when either is requested, adding
# $0.010/poll. Quoted authors are batch-resolved via a 30-day cache in utils/twitter_fetcher.py.
TIMELINE_EXPANSIONS = (
    "attachments.media_keys,referenced_tweets.id,referenced_tweets.id.attachments.media_keys"
)

NUMERIC_ID_RE = re.compile(r"^[0-9]{1,19}$")

# Who is spending: scheduled feed updates or reader-initiated one-offs.
SCHEDULED = "scheduled"
ONE_OFF = "one_off"
SPEND_KINDS = (SCHEDULED, ONE_OFF)
# x_api.py: What XApiBudget.spend and last_day_spend count for each kind, in this order.
SPEND_UNITS = ("requests", "mills", "posts", "users", "media")

# Why a request was not sent. See XApiResult.denied.
DENIED_BUDGET = "budget"
DENIED_RATE_LIMIT = "rate_limit"
DENIED_NOT_CONFIGURED = "not_configured"
DENIED_CREDITS_EXHAUSTED = "credits_exhausted"

# Redis keys (settings.REDIS_FEED_UPDATE_POOL).
USAGE_KEY = "xapi:usage:%s"  # hash per UTC month (YYYYMM): mills, posts, users, media, requests
SPEND_KEY = "xapi:spend:%s"  # hash per UTC day (YYYYMMDD): <kind>_{mills,posts,users,media,requests}
EVENTS_KEY = "xapi:events:%s"  # hash per UTC day (YYYYMMDD): <event_name> counts for Grafana
RATE_LIMIT_KEY = "xapi:ratelimit"  # fixed one-minute window shared by every server
EXHAUSTED_KEY = "xapi:credits_exhausted"  # temporary cooldown after HTTP 402
EXHAUSTED_ALERT_KEY = "xapi:credits_exhausted_alert"  # once-per-hour admin email lock on HTTP 402
BUDGET_ALERT_KEY = "xapi:budget_alert:%s:%s"  # once-per-milestone admin email lock per (YYYYMM, step)
CREDITS_CACHE_KEY = "xapi:credits_snapshot"  # last /2/usage/credits response JSON

# Low-cardinality event names exported by apps/monitor/views/newsblur_x_api.py (utils/x_api.py).
EVENT_NAMES = (
    "upstream_429",
    "local_rpm_429",
    "daily_feed_cap_429",
    "budget_cap",
    "credits_exhausted_402",
    "error_4xx",
    "error_5xx",
    "timeout_network",
    "fetch_ok_posts",
    "fetch_not_modified_304",
    "fetch_ok_empty",
    "fetch_lock_skipped",
    "profile_cache_hit",
    "profile_cache_miss",
)

USAGE_TTL = 60 * 60 * 24 * 40
SPEND_TTL = 60 * 60 * 24 * 40
EXHAUSTED_COOLDOWN_SECONDS = 60 * 10
EXHAUSTED_ALERT_THROTTLE_SECONDS = 60 * 60
CREDITS_CACHE_TTL = 60 * 60 * 24


def utcnow():
    return datetime.datetime.utcnow()


def month_end(now):
    """First instant of the next UTC month, when the local monthly budget resets."""
    if now.month == 12:
        return datetime.datetime(now.year + 1, 1, 1)
    return datetime.datetime(now.year, now.month + 1, 1)


def int_header(headers, name):
    """Read a non-negative integer HTTP header, or None when absent or unparseable."""
    if not headers:
        return None
    for key, value in headers.items():
        if key.lower() == name.lower():
            try:
                parsed = int(float(value))
                return parsed if parsed >= 0 else None
            except (TypeError, ValueError):
                return None
    return None


def count_billable_resources(payload, resource_kind):
    """Count (posts, users, media) billed in a successful X API v2 JSON payload.

    resource_kind is "post" for timeline responses (data is a list of Post dicts) or
    "user" for single-user lookup responses (data is one User dict). Expanded users,
    referenced tweets and media items under includes are counted too so the tally matches
    X's bill and never drifts if expansions change. See utils/x_api.py.
    """
    if not isinstance(payload, dict):
        return 0, 0, 0
    posts = 0
    users = 0
    media = 0
    data = payload.get("data")
    if resource_kind == "post":
        if isinstance(data, list):
            posts += len(data)
        elif isinstance(data, dict):
            posts += 1
    elif resource_kind == "user":
        if isinstance(data, list):
            users += len(data)
        elif isinstance(data, dict):
            users += 1

    includes = payload.get("includes")
    if isinstance(includes, dict):
        inc_users = includes.get("users")
        if isinstance(inc_users, list):
            users += len(inc_users)
        for key in ("tweets", "posts"):
            inc_posts = includes.get(key)
            if isinstance(inc_posts, list):
                posts += len(inc_posts)
        inc_media = includes.get("media")
        if isinstance(inc_media, list):
            media += len(inc_media)

    return posts, users, media


def resources_cost_mills(posts, users, media=0):
    return posts * POST_READ_MILLS + users * USER_READ_MILLS + media * MEDIA_READ_MILLS


def extract_api_error(body, status_code=None):
    """Return a concise (title_or_type, detail) message from an X API v2 error payload."""
    if isinstance(body, dict):
        errors = body.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            first = errors[0]
            return (
                first.get("title") or first.get("type") or "",
                first.get("detail") or first.get("message") or "",
            )
        if body.get("detail") or body.get("title"):
            return body.get("title") or body.get("type") or "", body.get("detail") or body.get("title") or ""
    if status_code:
        return "", "X API HTTP %s" % status_code
    return "", "X API request failed"


class XApiResult:
    """Outcome of a single X API v2 call. denied is set when no HTTP call was sent."""

    def __init__(
        self,
        status=None,
        payload=None,
        posts=0,
        users=0,
        media=0,
        denied=None,
        error_title=None,
        error_message=None,
        retry_after=None,
        ambiguous_billing=False,
    ):
        self.status = status
        self.payload = payload
        self.posts = posts
        self.users = users
        self.media = media
        self.denied = denied
        self.error_title = error_title or ""
        self.error_message = error_message or ""
        self.retry_after = retry_after
        self.ambiguous_billing = ambiguous_billing

    @property
    def ok(self):
        return self.status == 200 and self.payload is not None

    @property
    def cost_mills(self):
        return resources_cost_mills(self.posts, self.users, self.media)

    @property
    def throttled(self):
        """True for local or upstream budget, credit, or rate-limit backpressure."""
        return self.denied in (DENIED_BUDGET, DENIED_RATE_LIMIT, DENIED_CREDITS_EXHAUSTED) or self.status in (
            402,
            429,
        )


class Reservation:
    """In-flight claim against a specific UTC month's and day's spend counters."""

    def __init__(self, month, day_key, mills, posts):
        self.month = month
        self.day_key = day_key
        self.mills = mills
        self.posts = posts


class XApiBudget:
    """Monthly USD (mills) and post-read accounting shared via Redis. See utils/x_api.py."""

    def __init__(self, r=None, now=None):
        self.r = r or redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.fixed_now = now

    def now(self):
        return self.fixed_now or utcnow()

    def month(self):
        return self.now().strftime("%Y%m")

    def usage_key(self, month=None):
        return USAGE_KEY % (month or self.month())

    def spend_key(self, day=None):
        return SPEND_KEY % (day or self.now()).strftime("%Y%m%d")

    def events_key(self, day=None):
        return EVENTS_KEY % (day or self.now()).strftime("%Y%m%d")

    def monthly_limit_mills(self):
        cents = int(getattr(settings, "X_API_MONTHLY_BUDGET_CENTS", 50000) or 0)
        return max(0, cents * MILLS_PER_CENT)

    def hard_budget_cap_enabled(self):
        return bool(getattr(settings, "X_API_HARD_BUDGET_CAP", False))

    def usage(self, month=None):
        data = self.r.hgetall(self.usage_key(month)) or {}
        return {
            "mills": int(data.get("mills") or 0),
            "posts": int(data.get("posts") or 0),
            "users": int(data.get("users") or 0),
            "media": int(data.get("media") or 0),
            "requests": int(data.get("requests") or 0),
            "limit_mills": self.monthly_limit_mills(),
            "post_limit": MAX_MONTHLY_POST_READS,
        }

    def caps(self, kind, usage=None):
        """(mills_cap, post_cap) this spend kind may reach in the current UTC month."""
        usage = usage or self.usage()
        share = 1.0 if kind == ONE_OFF else float(getattr(settings, "X_API_BACKGROUND_SHARE", 0.90))
        share = max(0.0, min(1.0, share))
        return int(usage["limit_mills"] * share), int(usage["post_limit"] * share)

    def background_allowed(self):
        """Keep scheduled X API spend off in local dev unless explicitly enabled.

        Production Celery flips settings.DEBUG on while profiling 1% of feed tasks
        (apps/profile/middleware.py), saving the server setting on ORIGINAL_DEBUG.
        See utils/x_api.py.
        """
        debug = getattr(settings, "ORIGINAL_DEBUG", settings.DEBUG)
        return not debug or bool(getattr(settings, "X_API_BACKGROUND_IN_DEBUG", False))

    def credits_exhausted(self):
        return bool(self.r.get(EXHAUSTED_KEY))

    def mark_credits_exhausted(self, cooldown_seconds=EXHAUSTED_COOLDOWN_SECONDS):
        self.r.set(EXHAUSTED_KEY, str(int(time.time())), ex=cooldown_seconds)
        self._maybe_notify_credits_exhausted()

    def _maybe_notify_credits_exhausted(self):
        """Email admins at most once per hour when X returns HTTP 402 CreditsDepleted (utils/x_api.py)."""
        try:
            if not self.r.set(EXHAUSTED_ALERT_KEY, "1", nx=True, ex=EXHAUSTED_ALERT_THROTTLE_SECONDS):
                return
            from django.core.mail import mail_admins

            usage = self.usage()
            spend_usd = usage["mills"] / float(MILLS_PER_CENT * 100)
            subject = "X API prepaid credits exhausted (HTTP 402)"
            message = (
                "X API v2 returned HTTP 402 (CreditsDepleted). X feed fetches are cooling down for "
                "%s minutes.\n\n"
                "Current month wholesale spend tracked by NewsBlur: $%.2f "
                "(%s posts, %s media, %s lookups, %s requests).\n"
                "Top up your prepaid balance or enable auto-recharge in the X Developer Console.\n\n"
                "This alert is throttled to once per hour."
                % (
                    EXHAUSTED_COOLDOWN_SECONDS // 60,
                    spend_usd,
                    usage["posts"],
                    usage["media"],
                    usage["users"],
                    usage["requests"],
                )
            )
            mail_admins(subject, message, fail_silently=True)
        except Exception as e:
            logging.debug(" ***> Couldn't send X API 402 admin alert email: %s" % e)

    def _maybe_notify_soft_budget(self, month, counters):
        """Email admins once per soft-budget milestone ($500, $1,000, ...) per UTC month (utils/x_api.py)."""
        soft_mills = self.monthly_limit_mills()
        if soft_mills <= 0:
            return
        mills_used = int((counters or {}).get("mills") or 0)
        if mills_used < soft_mills:
            return
        milestone = mills_used // soft_mills
        alert_key = BUDGET_ALERT_KEY % (month, milestone)
        try:
            if not self.r.set(alert_key, "1", nx=True, ex=USAGE_TTL):
                return
            from django.core.mail import mail_admins

            spend_usd = mills_used / float(MILLS_PER_CENT * 100)
            milestone_usd = (milestone * soft_mills) / float(MILLS_PER_CENT * 100)
            soft_usd = soft_mills / float(MILLS_PER_CENT * 100)
            posts_used = int((counters or {}).get("posts") or 0)
            media_used = int((counters or {}).get("media") or 0)
            users_used = int((counters or {}).get("users") or 0)
            requests_used = int((counters or {}).get("requests") or 0)
            projected_mills, _ = self.projected_month()
            projected_usd = projected_mills / float(MILLS_PER_CENT * 100)
            subject = "X API monthly spend crossed $%.0f ($%.2f so far in %s)" % (
                milestone_usd,
                spend_usd,
                month,
            )
            message = (
                "NewsBlur wholesale X API v2 spend crossed the $%.0f soft-budget milestone "
                "(step %d x $%.0f/month) in %s.\n\n"
                "Wholesale spend so far: $%.2f\n"
                "Projected month-end spend: $%.2f\n"
                "Billable reads so far: %s posts, %s media, %s lookups, %s requests\n"
                "Hard cap enforced: %s\n\n"
                "X feeds keep running because readers pay for the posts they receive through usage "
                "billing. Make sure your X Developer Console prepaid balance covers this pace, or set "
                "X_API_HARD_BUDGET_CAP = True in newsblur_web/settings.py to hard-stop."
                % (
                    milestone_usd,
                    milestone,
                    soft_usd,
                    month,
                    spend_usd,
                    projected_usd,
                    posts_used,
                    media_used,
                    users_used,
                    requests_used,
                    self.hard_budget_cap_enabled(),
                )
            )
            mail_admins(subject, message, fail_silently=True)
        except Exception as e:
            logging.debug(" ***> Couldn't send X API soft-budget admin alert email: %s" % e)

    def reserve_minute_slot(self):
        limit = int(getattr(settings, "X_API_REQUESTS_PER_MINUTE", 60) or 0)
        if limit <= 0:
            return False
        count = self.r.incr(RATE_LIMIT_KEY)
        if count == 1 or self.r.ttl(RATE_LIMIT_KEY) < 0:
            self.r.expire(RATE_LIMIT_KEY, 60)
        return count <= limit

    def reserve(self, kind, max_mills, max_posts=0):
        """Atomically claim one request plus up to max_mills and max_posts.

        Writes the claim before reading totals so concurrent workers never cross the cap
        together. If the claim exceeds the cap, rolls it back and returns None.
        """
        if kind == SCHEDULED and not self.background_allowed():
            return None
        now = self.now()
        month = now.strftime("%Y%m")
        day_key = self.spend_key(now)
        key = self.usage_key(month)

        pipe = self.r.pipeline(transaction=True)
        pipe.hincrby(key, "requests", 1)
        pipe.hincrby(key, "mills", max_mills)
        if max_posts:
            pipe.hincrby(key, "posts", max_posts)
        pipe.expire(key, USAGE_TTL)
        pipe.hgetall(key)
        results = pipe.execute()
        counters = results[-1] or {}

        mills_used = int(counters.get("mills") or 0)
        posts_used = int(counters.get("posts") or 0)
        mills_cap, post_cap = self.caps(kind)
        exceeded_hard_dollars = self.hard_budget_cap_enabled() and mills_used > mills_cap
        if exceeded_hard_dollars or posts_used > post_cap:
            rollback = self.r.pipeline(transaction=True)
            rollback.hincrby(key, "requests", -1)
            rollback.hincrby(key, "mills", -max_mills)
            if max_posts:
                rollback.hincrby(key, "posts", -max_posts)
            rollback.execute()
            return None

        self._record_spend(day_key, kind, requests_delta=1, mills_delta=max_mills, posts_delta=max_posts)
        return Reservation(month, day_key, max_mills, max_posts)

    def settle(self, kind, reservation, posts, users, media=0):
        """True up the reservation against the resources X actually returned."""
        actual_mills = resources_cost_mills(posts, users, media)
        mills_delta = actual_mills - reservation.mills
        posts_delta = posts - reservation.posts
        key = self.usage_key(reservation.month)

        pipe = self.r.pipeline(transaction=True)
        if mills_delta:
            pipe.hincrby(key, "mills", mills_delta)
        if posts_delta:
            pipe.hincrby(key, "posts", posts_delta)
        if users:
            pipe.hincrby(key, "users", users)
        if media:
            pipe.hincrby(key, "media", media)
        pipe.expire(key, USAGE_TTL)
        pipe.hgetall(key)
        results = pipe.execute()
        counters = results[-1] or {}

        self._record_spend(
            reservation.day_key,
            kind,
            mills_delta=mills_delta,
            posts_delta=posts_delta,
            users_delta=users,
            media_delta=media,
        )
        self._maybe_notify_soft_budget(reservation.month, counters)

    def _record_spend(
        self, day_key, kind, requests_delta=0, mills_delta=0, posts_delta=0, users_delta=0, media_delta=0
    ):
        pipe = self.r.pipeline(transaction=True)
        if requests_delta:
            pipe.hincrby(day_key, "%s_requests" % kind, requests_delta)
        if mills_delta:
            pipe.hincrby(day_key, "%s_mills" % kind, mills_delta)
        if posts_delta:
            pipe.hincrby(day_key, "%s_posts" % kind, posts_delta)
        if users_delta:
            pipe.hincrby(day_key, "%s_users" % kind, users_delta)
        if media_delta:
            pipe.hincrby(day_key, "%s_media" % kind, media_delta)
        pipe.expire(day_key, SPEND_TTL)
        pipe.execute()

    def spend(self, day=None):
        data = self.r.hgetall(self.spend_key(day)) or {}
        spent = {}
        for kind in SPEND_KINDS:
            for unit in SPEND_UNITS:
                field = "%s_%s" % (kind, unit)
                spent[field] = int(data.get(field) or 0)
        return spent

    def last_day_spend(self, kind):
        """(requests, mills, posts, users, media) spent by kind over roughly the last 24 hours."""
        now = self.now()
        today = self.spend(now)
        yesterday = self.spend(now - datetime.timedelta(days=1))
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_share = 1 - (now - midnight).total_seconds() / 86400
        return tuple(
            today["%s_%s" % (kind, unit)] + yesterday["%s_%s" % (kind, unit)] * yesterday_share
            for unit in SPEND_UNITS
        )

    def record_event(self, event, count=1, day=None):
        """Increment a daily X API throttle, error, fetch-outcome, or cache counter (utils/x_api.py)."""
        if event not in EVENT_NAMES or not count:
            return
        key = self.events_key(day)
        pipe = self.r.pipeline(transaction=True)
        pipe.hincrby(key, event, int(count))
        pipe.expire(key, SPEND_TTL)
        pipe.execute()

    def events(self, day=None):
        raw = self.r.hgetall(self.events_key(day)) or {}
        decoded = {(k.decode() if isinstance(k, bytes) else k): v for k, v in raw.items()}
        return {name: int(decoded.get(name) or 0) for name in EVENT_NAMES}

    def last_day_events(self):
        """Rolling 24-hour event counts blended across yesterday and today (utils/x_api.py)."""
        now = self.now()
        today = self.events(now)
        yesterday = self.events(now - datetime.timedelta(days=1))
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        yesterday_share = 1 - (now - midnight).total_seconds() / 86400
        return {name: today[name] + yesterday[name] * yesterday_share for name in EVENT_NAMES}

    def days_left(self):
        return max(0.0, (month_end(self.now()) - self.now()).total_seconds() / 86400)

    def projected_month(self):
        """(mills, posts) projected at month end at the last 24 hours' pace."""
        usage = self.usage()
        days_left = self.days_left()
        mills_per_day = posts_per_day = 0.0
        for kind in SPEND_KINDS:
            _, kind_mills, kind_posts, _, _ = self.last_day_spend(kind)
            mills_per_day += kind_mills
            posts_per_day += kind_posts
        return (
            usage["mills"] + mills_per_day * days_left,
            usage["posts"] + posts_per_day * days_left,
        )

    def cached_credits(self):
        raw = self.r.get(CREDITS_CACHE_KEY)
        if not raw:
            return None
        try:
            return json.loads(raw)
        except ValueError:
            return None

    def save_cached_credits(self, data):
        self.r.set(CREDITS_CACHE_KEY, json.dumps(data), ex=CREDITS_CACHE_TTL)


class XApiClient:
    """Thin read-only X API v2 client backed by XApiBudget. See utils/x_api.py."""

    def __init__(self, budget=None, bearer_token=None):
        self.budget = budget or XApiBudget()
        self._bearer_token = bearer_token

    def bearer_token(self):
        if self._bearer_token is not None:
            return self._bearer_token
        return getattr(settings, "X_API_BEARER_TOKEN", None)

    def _get(self, path, params, resource_kind, max_mills, max_posts=0, kind=SCHEDULED, timeout=15):
        token = self.bearer_token()
        if not token:
            return XApiResult(denied=DENIED_NOT_CONFIGURED, error_message="X API bearer token not configured")
        if self.budget.credits_exhausted():
            self.budget.record_event("credits_exhausted_402")
            return XApiResult(
                denied=DENIED_CREDITS_EXHAUSTED,
                error_message="X API credit balance exhausted (cooling down)",
            )
        if not self.budget.reserve_minute_slot():
            self.budget.record_event("local_rpm_429")
            return XApiResult(denied=DENIED_RATE_LIMIT, error_message="X API per-minute limit reached")
        reservation = self.budget.reserve(kind, max_mills=max_mills, max_posts=max_posts)
        if not reservation:
            self.budget.record_event("budget_cap")
            return XApiResult(denied=DENIED_BUDGET, error_message="X API monthly budget reached")

        headers = {
            "Authorization": "Bearer %s" % token,
            "User-Agent": USER_AGENT,
        }
        try:
            response = requests.get(BASE_URL + path, params=params, headers=headers, timeout=timeout)
        except requests.ConnectTimeout as e:
            # Connection never completed, so X could not have processed or billed the request.
            self.budget.settle(kind, reservation, posts=0, users=0)
            self.budget.record_event("timeout_network")
            logging.debug("   ***> ~FRX API connect timeout for %s: %s" % (path, type(e).__name__))
            return XApiResult(error_message="X API request failed: %s" % type(e).__name__)
        except requests.RequestException as e:
            # Read timeouts and mid-stream drops may happen after X processed and billed the
            # request; keep the worst-case reservation so monthly spend cannot exceed the cap.
            self.budget.record_event("timeout_network")
            logging.debug("   ***> ~FRX API request failed for %s: %s" % (path, type(e).__name__))
            return XApiResult(
                error_message="X API request failed: %s" % type(e).__name__,
                ambiguous_billing=True,
            )

        try:
            body = response.json()
        except ValueError:
            body = None

        retry_after = int_header(response.headers, "retry-after")
        if response.status_code == 200:
            if isinstance(body, dict):
                posts, users, media = count_billable_resources(body, resource_kind)
                self.budget.settle(kind, reservation, posts=posts, users=users, media=media)
                error_title, error_message = extract_api_error(body) if "data" not in body else ("", "")
                if "data" not in body and body.get("errors"):
                    self.budget.record_event("error_4xx")
                return XApiResult(
                    status=200,
                    payload=body,
                    posts=posts,
                    users=users,
                    media=media,
                    error_title=error_title,
                    error_message=error_message,
                )
            # HTTP 200 with unreadable JSON may still have been billed; keep worst-case reservation.
            self.budget.record_event("timeout_network")
            logging.debug("   ***> ~FRX API HTTP 200 with unreadable body for %s" % path)
            return XApiResult(
                status=200,
                error_message="X API returned unreadable response body",
                ambiguous_billing=True,
            )

        self.budget.settle(kind, reservation, posts=0, users=0)
        error_title, error_message = extract_api_error(body, response.status_code)
        if response.status_code == 429:
            self.budget.record_event("upstream_429")
        elif response.status_code == 402:
            self.budget.record_event("credits_exhausted_402")
            self.budget.mark_credits_exhausted()
        elif 400 <= response.status_code < 500:
            self.budget.record_event("error_4xx")
        elif response.status_code >= 500:
            self.budget.record_event("error_5xx")
        logging.debug("   ***> ~FRX API HTTP %s for %s: %s" % (response.status_code, path, error_message))
        return XApiResult(
            status=response.status_code,
            error_title=error_title,
            error_message=error_message,
            retry_after=retry_after,
        )

    def get_user_by_username(self, username, kind=SCHEDULED, timeout=15):
        safe_username = urllib.parse.quote(username.strip(), safe="")
        return self._get(
            "/users/by/username/%s" % safe_username,
            params={"user.fields": USER_FIELDS},
            resource_kind="user",
            max_mills=USER_READ_MILLS,
            kind=kind,
            timeout=timeout,
        )

    def get_users_by_ids(self, user_ids, kind=SCHEDULED, timeout=15):
        """Batch-fetch up to 100 X users by numeric ID via GET /2/users?ids=... (utils/x_api.py)."""
        clean_ids = []
        seen = set()
        for raw_id in user_ids or []:
            uid = str(raw_id or "").strip()
            if uid and uid not in seen and NUMERIC_ID_RE.match(uid):
                seen.add(uid)
                clean_ids.append(uid)
                if len(clean_ids) >= MAX_USERS_LOOKUP:
                    break
        if not clean_ids:
            return XApiResult(status=200, payload={"data": []})
        return self._get(
            "/users",
            params={"ids": ",".join(clean_ids), "user.fields": USER_FIELDS},
            resource_kind="user",
            max_mills=len(clean_ids) * USER_READ_MILLS,
            kind=kind,
            timeout=timeout,
        )

    def get_user_tweets(
        self,
        user_id,
        since_id=None,
        pagination_token=None,
        max_results=20,
        exclude_replies_retweets=True,
        kind=SCHEDULED,
        timeout=15,
    ):
        user_id_str = str(user_id or "").strip()
        if not NUMERIC_ID_RE.match(user_id_str):
            return XApiResult(status=400, error_message="Invalid X user ID")
        clamped = max(MIN_TIMELINE_RESULTS, min(MAX_TIMELINE_RESULTS, int(max_results)))
        params = {
            "max_results": clamped,
            "tweet.fields": TWEET_FIELDS,
            "expansions": TIMELINE_EXPANSIONS,
            "media.fields": MEDIA_FIELDS,
        }
        if exclude_replies_retweets:
            params["exclude"] = "replies,retweets"
        if since_id is not None:
            since_str = str(since_id).strip()
            if NUMERIC_ID_RE.match(since_str):
                params["since_id"] = since_str
        if pagination_token:
            params["pagination_token"] = str(pagination_token).strip()

        return self._get(
            "/users/%s/tweets" % user_id_str,
            params=params,
            resource_kind="post",
            max_mills=clamped * POST_READ_MILLS,
            max_posts=clamped,
            kind=kind,
            timeout=timeout,
        )

    def fetch_credit_balance(self, timeout=15):
        """Read GET /2/usage/credits and cache it in Redis for /monitor/x-api."""
        token = self.bearer_token()
        if not token:
            return None
        headers = {
            "Authorization": "Bearer %s" % token,
            "User-Agent": USER_AGENT,
        }
        try:
            response = requests.get(BASE_URL + "/usage/credits", headers=headers, timeout=timeout)
        except requests.RequestException:
            return None
        if response.status_code != 200:
            return None
        try:
            body = response.json()
        except ValueError:
            return None
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, dict):
            return None
        snapshot = dict(data)
        snapshot["fetched_at"] = int(time.time())
        self.budget.save_cached_credits(snapshot)
        return snapshot
