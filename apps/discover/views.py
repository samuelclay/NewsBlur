"""
Discovery and search endpoints for finding and adding feeds.
Includes trending sites, YouTube/Reddit/Podcast search, newsletter conversion, etc.
"""
import datetime
import hashlib
import json as stdlib_json
import random
import re
from collections import defaultdict
from urllib.parse import quote_plus, urlparse

import requests
from django.conf import settings
from django.db.models import Count, Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.utils.translation import gettext
from django.views.decorators.http import require_POST

from apps.discover.models import PopularFeed
from apps.reader import feed_auth
from apps.reader.models import FeedCredential, UserSubscription
from apps.rss_feeds.models import Feed, MFeedIcon, MStory
from apps.search.models import MUserSearch, SearchFeed
from apps.statistics.rdiscover_usage import RDiscoverUsage
from apps.statistics.rtrending import RTrendingStory
from apps.statistics.rtrending_subscriptions import RTrendingSubscription
from utils import json_functions as json
from utils import log as logging
from utils.user_functions import ajax_login_required


def _get_daily_seed():
    """Return a deterministic seed that changes daily, for stable pagination of shuffled feeds."""
    return int(hashlib.md5(datetime.date.today().isoformat().encode()).hexdigest()[:8], 16)


def _compute_trending_scores(popular_feeds_list):
    """
    Compute composite trending scores for PopularFeed entries on-the-fly.

    Combines three signals (normalized to 0.0-1.0):
    - Subscription velocity (40%) from RTrendingSubscription
    - Read engagement (30%) from RTrendingStory
    - External subscriber_count (30%) from PopularFeed

    Returns (scores, has_signal) dicts keyed by PopularFeed.pk.
    """
    # Build mapping from feed_id -> PopularFeed pks, and collect subscriber counts
    pf_feed_id_map = {}  # feed_id -> list of PopularFeed.pk
    pf_subscriber_counts = {}  # PopularFeed.pk -> subscriber_count
    for pf in popular_feeds_list:
        pf_subscriber_counts[pf.pk] = pf.subscriber_count or 0
        if pf.feed_id:
            pf_feed_id_map.setdefault(pf.feed_id, []).append(pf.pk)

    # Fetch trending signals (both use 60-second Redis caches)
    min_subs = 1 if settings.DEBUG else RTrendingSubscription.MIN_SUBSCRIBERS_THRESHOLD
    sub_trending = RTrendingSubscription.get_trending_feeds(days=7, limit=500, min_subscribers=min_subs)
    read_trending = RTrendingStory.get_trending_feeds(days=7, limit=500)

    sub_scores = {feed_id: score for feed_id, score in sub_trending}
    read_scores = {feed_id: score for feed_id, score in read_trending}

    max_sub = max(sub_scores.values()) if sub_scores else 1.0
    max_read = max(read_scores.values()) if read_scores else 1.0
    max_external = max(pf_subscriber_counts.values()) if pf_subscriber_counts else 1.0
    max_sub = max(max_sub, 1.0)
    max_read = max(max_read, 1.0)
    max_external = max(max_external, 1.0)

    scores = {}
    has_signal = {}

    for pf in popular_feeds_list:
        norm_external = (pf.subscriber_count or 0) / max_external
        norm_sub = 0.0
        norm_read = 0.0
        feed_has_signal = False

        if pf.feed_id:
            if pf.feed_id in sub_scores:
                norm_sub = sub_scores[pf.feed_id] / max_sub
                feed_has_signal = True
            if pf.feed_id in read_scores:
                norm_read = read_scores[pf.feed_id] / max_read
                feed_has_signal = True

        scores[pf.pk] = (0.4 * norm_sub) + (0.3 * norm_read) + (0.3 * norm_external)
        has_signal[pf.pk] = feed_has_signal

    return scores, has_signal


# Staleness windows for the Add Site / Discover "Updated" filter.
# Keys match the add_site_staleness preference values set in
# media/js/newsblur/views/add_site_style_popover.js.
STALENESS_DAYS = {
    "month": 31,
    "year": 365,
    "5years": 1825,
}


def _staleness_cutoff(request):
    """Return a datetime cutoff for the requested 'staleness' window, or None for 'any time'."""
    staleness = (request.GET.get("staleness") or request.POST.get("staleness") or "").strip()
    days = STALENESS_DAYS.get(staleness)
    if not days:
        return None
    return datetime.datetime.now() - datetime.timedelta(days=days)


def _subscribed_feed_ids(request):
    """
    Return the set of feed_ids the user already subscribes to when the
    'exclude_subscribed' flag is set, or None when the filter is off.
    Used to hide already-subscribed feeds from the Add Site / Discover results.
    """
    flag = (
        (request.GET.get("exclude_subscribed") or request.POST.get("exclude_subscribed") or "")
        .strip()
        .lower()
    )
    if flag not in ("true", "1", "yes"):
        return None
    if not request.user.is_authenticated:
        return None
    return set(UserSubscription.objects.filter(user=request.user).values_list("feed_id", flat=True))


IGNORE_AUTOCOMPLETE = [
    "facebook.com/feeds/notifications.php",
    "inbox",
    "secret",
    "password",
    "latitude",
]


@ajax_login_required
@json.json_view
def search_feed(request):
    """Search for a single feed by URL/address."""
    address = request.GET.get("address")
    offset = int(request.GET.get("offset", 0))
    if not address:
        return dict(code=-1, message=gettext("Please provide a URL/address."))

    logging.user(request.user, "~FBFinding feed (search_feed): %s" % address)
    ip = request.META.get("HTTP_X_FORWARDED_FOR", None) or request.META["REMOTE_ADDR"]
    logging.user(request.user, "~FBIP: %s" % ip)
    aggressive = request.user.is_authenticated
    feed = Feed.get_feed_from_url(address, create=False, aggressive=aggressive, offset=offset)
    if feed:
        return feed.canonical()
    else:
        return dict(code=-1, message=gettext("No feed found matching that XML or website address."))


FEED_URL_HOST = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$", re.IGNORECASE)


def _parse_feed_url_term(term):
    """Return (hostname, rest) when the term looks like a feed URL, else None.

    The rest is everything after the hostname (port, path and query) without a trailing slash,
    so the caller can rebuild the address under any scheme or host. Accepts http(s):// in any
    case, feed://, feed:https://, scheme-relative //host/path and a bare host/path. A bare term
    needs a path, so a name like "node.js" stays a name search.
    """
    term = re.sub(r"^feed:(?=//|https?:)", "", term.strip(), flags=re.IGNORECASE)
    if re.search(r"\s", term):
        return None
    explicit = re.match(r"(?:https?:)?//", term, re.IGNORECASE)
    if explicit:
        rest = term[explicit.end() :]
    elif "://" in term or "/" not in term:
        return None
    else:
        rest = term
    try:
        parts = urlparse("//" + rest)
        hostname, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not hostname or not (explicit or FEED_URL_HOST.match(hostname)):
        return None
    rest = (f":{port}" if port else "") + parts.path + (f"?{parts.query}" if parts.query else "")
    return hostname, rest.rstrip("/")


def _strip_www(hostname):
    return hostname[4:] if hostname.startswith("www.") else hostname


def _site_host(url):
    """Return the hostname of a URL without a leading www., or "" when it has none."""
    try:
        return _strip_www(urlparse(url).hostname or "")
    except ValueError:
        return ""


def _on_site(url, site_host):
    """True when the URL's host is site_host or one of its subdomains, ignoring a leading www."""
    hostname = _site_host(url)
    return hostname == site_host or hostname.endswith("." + site_host)


def _feed_ids_for_url_term(hostname, rest, limit=20):
    """Return (exact_feed_ids, feed_ids) for a feed URL term.

    The feeds at that address come first, matched under either scheme, with or without www. and
    a trailing slash. Then come the feeds on the same site: text search hits for the host whose
    address or link is on that host or one of its subdomains, so a site's home page URL still
    finds a feed served from feeds.example.com or FeedBurner.
    """
    site_host = _strip_www(hostname)
    if not site_host:
        return [], []
    hosts = {hostname, site_host, f"www.{site_host}"}
    addresses = [
        f"{scheme}://{host}{rest}{slash}"
        for scheme in ("https", "http")
        for host in hosts
        for slash in ("", "/")
    ]
    exact_feed_ids = list(
        Feed.objects.filter(feed_address__in=addresses)
        .order_by("-num_subscribers")
        .values_list("pk", flat=True)[:limit]
    )
    # Only the text half of the search can match a hostname, so skip the semantic embedding.
    search_ids = Feed.autocomplete(site_host, limit=limit, semantic=False)
    urls_by_pk = {
        pk: [url for url in (feed_address, feed_link) if url]
        for pk, feed_address, feed_link in Feed.objects.filter(pk__in=search_ids).values_list(
            "pk", "feed_address", "feed_link"
        )
    }
    site_feed_ids = [
        pk
        for pk in search_ids
        if pk not in exact_feed_ids and any(_on_site(url, site_host) for url in urls_by_pk.get(pk, []))
    ]
    return exact_feed_ids, (exact_feed_ids + site_feed_ids)[:limit]


def _can_suggest_feed(feed):
    # Recheck the production rules in apps/rss_feeds/models.py on the current feed.
    # Search hits can be stale, and URL matches and database fallback bypass the index.
    if (
        feed.num_subscribers <= 1
        or feed.is_authenticated_feed
        or feed.is_private_branch
        or feed.is_newsletter
        or feed.is_webfeed
        or any(fragment in feed.feed_address for fragment in IGNORE_AUTOCOMPLETE)
    ):
        return False
    try:
        return all(
            feed_auth.split_url(url).username is None for url in (feed.feed_address, feed.feed_link) if url
        )
    except ValueError:
        return False


@json.json_view
def feed_autocomplete(request):
    """Autocomplete search for feeds by name or URL."""
    query = request.GET.get("term") or request.GET.get("query")
    version = int(request.GET.get("v", 1))
    autocomplete_format = request.GET.get("format", "autocomplete")
    include_stories = request.GET.get("include_stories", "false").lower() == "true"

    if not query:
        return dict(code=-1, message=gettext("Specify a search 'term'."), feeds=[], term=query)

    # A feed URL is answered by address, then by site, before any word matching.
    url_term = _parse_feed_url_term(query)
    exact_feed_ids = []
    feed_ids = []
    if url_term:
        exact_feed_ids, feed_ids = _feed_ids_for_url_term(*url_term)
        if not feed_ids:
            # Nothing matches the address or its site: search the URL's words like any other term.
            url_term = None

    if "." in query and not url_term:
        try:
            parts = urlparse(query)
            if not parts.hostname and not query.startswith("http"):
                parts = urlparse("http://%s" % query)
            if parts.hostname:
                query = [parts.hostname]
                query.extend([p for p in parts.path.split("/") if p])
                query = " ".join(query)
        except Exception:
            logging.user(request, "~FGAdd search, could not parse url in ~FR%s" % query)

    query_params = [] if url_term else query.split(" ")
    tries_left = 5
    while len(query_params) and tries_left:
        tries_left -= 1
        # Use higher limit (20) to include semantic matches alongside exact matches
        feed_ids = Feed.autocomplete(" ".join(query_params), limit=20)
        if feed_ids:
            break
        else:
            query_params = query_params[:-1]

    # Fallback to database search if Elasticsearch returns no results
    if not feed_ids and not url_term:
        search_query = query.split()[0] if query.split() else query
        db_feeds = Feed.objects.filter(
            Q(feed_title__icontains=search_query) | Q(feed_address__icontains=search_query),
            num_subscribers__gt=1,
        ).order_by("-num_subscribers")[:20]
        feed_ids = [f.pk for f in db_feeds]

    feeds = list(set([Feed.get_by_id(feed_id) for feed_id in feed_ids]))
    feeds = [feed for feed in feeds if feed and _can_suggest_feed(feed)]

    # Add Site / Discover filters: drop stale and already-subscribed feeds when requested.
    staleness_cutoff = _staleness_cutoff(request)
    if staleness_cutoff:
        feeds = [f for f in feeds if f.last_story_date and f.last_story_date >= staleness_cutoff]
    subscribed_ids = _subscribed_feed_ids(request)
    if subscribed_ids:
        feeds = [f for f in feeds if f.pk not in subscribed_ids]

    if autocomplete_format == "autocomplete":
        feeds = [
            {
                "id": feed.pk,
                "value": feed.feed_address,
                "label": feed.feed_title,
                "tagline": feed.data and feed.data.feed_tagline,
                "num_subscribers": feed.num_subscribers,
                "last_story_date": feed.last_story_date.isoformat() if feed.last_story_date else None,
            }
            for feed in feeds
        ]
    else:
        feeds = [feed.canonical(full=True) for feed in feeds]
    feeds = sorted(feeds, key=lambda f: (f["id"] not in exact_feed_ids, -1 * f["num_subscribers"]))

    feed_ids = [f["id"] for f in feeds]
    feed_icons = dict((icon.feed_id, icon) for icon in MFeedIcon.objects.filter(feed_id__in=feed_ids))

    for feed in feeds:
        if feed["id"] in feed_icons:
            feed_icon = feed_icons[feed["id"]]
            if feed_icon.data:
                feed["favicon_color"] = feed_icon.color
                feed["favicon"] = feed_icon.data

    # Include stories for each feed if requested (for list view)
    if include_stories:
        feed_objects = {f.pk: f for f in [Feed.get_by_id(fid) for fid in feed_ids] if f}
        for feed_data in feeds:
            feed_obj = feed_objects.get(feed_data["id"])
            if feed_obj:
                feed_data["stories"] = feed_obj.get_stories(limit=5)
            else:
                feed_data["stories"] = []

    logging.user(
        request,
        "~FGAdd Search: ~SB%s ~SN(%s matches%s)"
        % (
            query,
            len(feeds),
            ", by url" if url_term else "",
        ),
    )

    if version > 1:
        return {
            "feeds": feeds,
            "term": query,
        }
    else:
        return feeds


@ajax_login_required
@json.json_view
def discover_feeds(request, feed_id=None):
    """Find similar feeds based on content vectors."""
    page = int(request.GET.get("page") or request.POST.get("page") or 1)
    limit = 5
    offset = (page - 1) * limit

    if request.method == "GET" and feed_id:
        similar_feed_ids = list(
            Feed.get_by_id(feed_id)
            .count_similar_feeds(force=True, offset=offset, limit=limit)
            .values_list("pk", flat=True)
        )
    elif request.method == "POST":
        feed_ids = request.POST.getlist("feed_ids")
        similar_feeds = Feed.find_similar_feeds(feed_ids=feed_ids, offset=offset, limit=limit)
        similar_feed_ids = [result["_source"]["feed_id"] for result in similar_feeds]
    else:
        return {"code": -1, "message": gettext("Missing feed_ids."), "discover_feeds": None, "failed": True}

    feeds = Feed.objects.filter(pk__in=similar_feed_ids).exclude(feed_address__startswith=feed_auth.PREFIX)
    discover_feeds = defaultdict(dict)
    for feed in feeds:
        discover_feeds[feed.pk]["feed"] = feed.canonical(include_favicon=False, full=True)
        discover_feeds[feed.pk]["stories"] = feed.get_stories(limit=5)

    logging.user(request, "~FCDiscovering similar feeds, page %s: ~SB%s" % (page, similar_feed_ids))
    RDiscoverUsage.record("feeds", request.user.pk)
    return {"discover_feeds": discover_feeds}


@ajax_login_required
@json.json_view
def discover_stories(request, story_hash):
    """Find similar stories across feeds."""
    page = int(request.GET.get("page") or request.POST.get("page") or 1)
    feed_ids = request.GET.getlist("feed_ids") or request.POST.getlist("feed_ids")
    limit = 5
    offset = (page - 1) * limit
    story, _ = MStory.find_story(story_hash=story_hash)
    if not FeedCredential.can_read_story(story, request.user):
        return {"code": -1, "message": gettext("Story not found."), "discover_stories": None, "failed": True}

    user_search = MUserSearch.get_user(request.user.pk)
    user_search.touch_discover_date()
    RDiscoverUsage.record("stories", request.user.pk)

    similar_stories = story.fetch_similar_stories(feed_ids=feed_ids, offset=offset, limit=limit)
    similar_story_hashes = [result["_id"] for result in similar_stories]
    stories = FeedCredential.visible_stories(
        MStory.objects.filter(story_hash__in=similar_story_hashes), request.user
    )
    stories = Feed.format_stories(stories)

    # Find unsubscribed feeds
    subscribed_feed_ids = UserSubscription.objects.filter(
        user=request.user, feed_id__in=set(story["story_feed_id"] for story in stories)
    ).values_list("feed_id", flat=True)
    feeds = Feed.objects.filter(
        pk__in=set(story["story_feed_id"] for story in stories) - set(subscribed_feed_ids)
    )
    feeds = {feed.pk: feed.canonical(include_favicon=False) for feed in feeds}

    return {"discover_stories": stories, "feeds": feeds}


@ajax_login_required
@require_POST
@json.json_view
def discover_index(request):
    if not request.user.profile.is_archive:
        return HttpResponseForbidden()

    subscriptions = UserSubscription.objects.filter(user=request.user, active=True)
    scoped = "feed_ids" in request.POST or "feed_ids[]" in request.POST
    if scoped:
        try:
            feed_ids = {
                int(value)
                for value in request.POST.getlist("feed_ids") + request.POST.getlist("feed_ids[]")
                if value
            }
        except ValueError:
            return HttpResponseBadRequest()
        subscriptions = subscriptions.filter(feed_id__in=feed_ids)

    pending = list(subscriptions.exclude(feed__discover_indexed=True).values_list("feed_id", flat=True))
    if request.POST.get("status_only") != "1":
        user_search = MUserSearch.get_user(request.user.pk)
        user_search.update(set__last_discover_date=datetime.datetime.now())
        user_search.schedule_remaining_discover_feeds(pending, notify_done=not scoped)

    # The worker saves the feed before releasing its claim. Reading claims first
    # keeps the last feed from briefly appearing unfinished and idle.
    claimed = MUserSearch.claimed_discover_feeds(pending)
    indexed, remaining = [], []
    for feed_id, is_indexed in subscriptions.values_list("feed_id", "feed__discover_indexed"):
        (indexed if is_indexed else remaining).append(feed_id)
    return {
        "code": 1,
        "indexing": bool(claimed.intersection(remaining)),
        "indexed_feed_ids": indexed,
        "pending_feed_ids": remaining,
    }


def _get_trending_popular(days, limit, offset, one_year_ago):
    """Popular: high absolute subscription velocity (mass appeal feeds)."""
    min_subs = 1 if settings.DEBUG else 3
    trending_data = RTrendingSubscription.get_trending_feeds(
        days=days,
        limit=limit + offset + 10,
        min_subscribers=min_subs,
    )
    trending_feed_ids = [int(feed_id) for feed_id, score in trending_data[offset : offset + limit]]
    score_map = {int(fid): s for fid, s in trending_data}

    # Fallback to popular feeds by subscriber count
    use_fallback = False
    if not trending_feed_ids:
        use_fallback = True
        popular_feeds = Feed.objects.filter(
            num_subscribers__gte=10,
            is_push=False,
            last_story_date__gte=one_year_ago,
            branch_from_feed__isnull=True,
        ).order_by("-num_subscribers")[offset : offset + limit + 1]
        trending_feed_ids = [f.pk for f in popular_feeds[:limit]]
        score_map = {fid: 1 for fid in trending_feed_ids}

    has_more = len(trending_data) > offset + limit if not use_fallback else len(trending_feed_ids) > limit
    return trending_feed_ids, score_map, has_more, use_fallback


def _get_trending_rising(days, limit, offset, one_year_ago):
    """Rising: high subscription growth rate relative to existing subscriber base."""
    min_subs = 1 if settings.DEBUG else 2
    trending_data = RTrendingSubscription.get_trending_feeds(
        days=days,
        limit=500,
        min_subscribers=min_subs,
    )
    if not trending_data:
        return [], {}, False, False

    feed_ids = [int(fid) for fid, _ in trending_data]
    feeds = Feed.objects.filter(
        pk__in=feed_ids,
        num_subscribers__gte=5,
        last_story_date__gte=one_year_ago,
        branch_from_feed__isnull=True,
    ).values("pk", "num_subscribers")
    sub_map = {f["pk"]: max(f["num_subscribers"], 1) for f in feeds}

    # Normalize: growth_rate = weighted_score / num_subscribers
    scored = []
    for feed_id, score in trending_data:
        feed_id = int(feed_id)
        if feed_id in sub_map:
            growth_rate = score / sub_map[feed_id]
            scored.append((feed_id, growth_rate))

    scored.sort(key=lambda x: x[1], reverse=True)
    page_slice = scored[offset : offset + limit]
    trending_feed_ids = [fid for fid, _ in page_slice]
    score_map = {fid: s for fid, s in page_slice}
    has_more = len(scored) > offset + limit

    return trending_feed_ids, score_map, has_more, False


def _get_trending_hidden_gems(days, limit, offset, one_year_ago):
    """Hidden Gems: high read engagement per subscriber, small-to-mid-size feeds."""
    normalized = RTrendingStory.get_trending_feeds_normalized(
        days=days,
        limit=500,
        min_subscribers=2,
        max_subscribers=5000,
    )
    if not normalized:
        return [], {}, False, False

    # Filter out stale and branched feeds
    feed_ids = [r["feed_id"] for r in normalized]
    fresh_ids = set(
        Feed.objects.filter(
            pk__in=feed_ids,
            last_story_date__gte=one_year_ago,
            branch_from_feed__isnull=True,
        ).values_list("pk", flat=True)
    )
    filtered = [r for r in normalized if r["feed_id"] in fresh_ids]

    page_slice = filtered[offset : offset + limit]
    trending_feed_ids = [r["feed_id"] for r in page_slice]
    score_map = {r["feed_id"]: r["seconds_per_subscriber"] for r in page_slice}
    has_more = len(filtered) > offset + limit

    return trending_feed_ids, score_map, has_more, False


def _get_trending_new_arrivals(days, limit, offset, one_year_ago):
    """New Arrivals: recently created feeds that are gaining subscribers."""
    min_subs = 1 if settings.DEBUG else 2
    trending_data = RTrendingSubscription.get_trending_feeds(
        days=days,
        limit=500,
        min_subscribers=min_subs,
    )
    if not trending_data:
        return [], {}, False, False

    feed_ids = [int(fid) for fid, _ in trending_data]

    # Get feeds with actual read activity — ensures someone is reading, not just subscribing
    read_activity_feeds = set(fid for fid, _ in RTrendingStory.get_trending_feeds(days=days, limit=500))

    # Filter to feeds created within the last year with actual story activity,
    # multiple subscribers, not stale, and not branched
    recent_feeds = dict(
        Feed.objects.filter(
            pk__in=feed_ids,
            creation__gte=one_year_ago.date(),
            last_story_date__gte=one_year_ago,
            branch_from_feed__isnull=True,
            average_stories_per_month__gt=0,
            num_subscribers__gte=2,
        ).values_list("pk", "feed_address")
    )

    # Apply per-domain cap to prevent any single domain from flooding results
    max_per_domain = 2
    domain_counts = defaultdict(int)
    filtered = []
    for fid, s in trending_data:
        fid = int(fid)
        if fid not in recent_feeds:
            continue
        # Require read activity — can't fake people actually reading stories
        if fid not in read_activity_feeds:
            continue
        feed_address = recent_feeds[fid] or ""
        # Skip newsletter feeds
        if feed_address.startswith("newsletter:"):
            continue
        domain = urlparse(feed_address).netloc
        domain_counts[domain] += 1
        if domain_counts[domain] <= max_per_domain:
            filtered.append((fid, s))

    page_slice = filtered[offset : offset + limit]
    trending_feed_ids = [fid for fid, _ in page_slice]
    score_map = {fid: s for fid, s in page_slice}
    has_more = len(filtered) > offset + limit

    return trending_feed_ids, score_map, has_more, False


TRENDING_CATEGORIES = {
    "popular": _get_trending_popular,
    "rising": _get_trending_rising,
    "hidden_gems": _get_trending_hidden_gems,
    "new_arrivals": _get_trending_new_arrivals,
}


@json.json_view
def trending_sites(request):
    """
    Returns trending feeds with their recent stories for the Trending Sites feature.
    Supports four categories:
    - popular: high absolute subscription velocity (default)
    - rising: high growth rate relative to subscriber base
    - hidden_gems: high read engagement per subscriber
    - new_arrivals: recently created feeds gaining subscribers
    """
    page = int(request.GET.get("page", 1))
    days = int(request.GET.get("days", 7))
    category = request.GET.get("category", "popular")
    limit = 20
    offset = (page - 1) * limit

    if days not in [1, 7, 30]:
        days = 7
    if category not in TRENDING_CATEGORIES:
        category = "popular"

    one_year_ago = datetime.datetime.now() - datetime.timedelta(days=365)

    # Add Site / Discover filters. Trending is inherently capped at one year of
    # freshness, so a tighter "Updated" window narrows it further while a looser
    # one has no extra effect.
    staleness_cutoff = _staleness_cutoff(request)
    effective_cutoff = one_year_ago
    if staleness_cutoff and staleness_cutoff > one_year_ago:
        effective_cutoff = staleness_cutoff
    subscribed_ids = _subscribed_feed_ids(request)

    get_trending = TRENDING_CATEGORIES[category]
    trending_feed_ids, score_map, has_more, use_fallback = get_trending(days, limit, offset, effective_cutoff)

    if not trending_feed_ids:
        return {"trending_feeds": {}, "has_more": False}

    # Build response with feed details and stories, excluding stale and branched feeds
    feeds = Feed.objects.filter(
        pk__in=trending_feed_ids, last_story_date__gte=effective_cutoff, branch_from_feed__isnull=True
    )
    if subscribed_ids:
        feeds = feeds.exclude(pk__in=subscribed_ids)
    feeds_dict = {feed.pk: feed for feed in feeds}

    trending_feeds = {}
    for feed_id in trending_feed_ids:
        if feed_id in feeds_dict:
            feed = feeds_dict[feed_id]
            score = feed.num_subscribers if use_fallback else score_map.get(feed_id, 0)
            trending_feeds[feed_id] = {
                "feed": feed.canonical(include_favicon=False, full=True),
                "stories": feed.get_stories(limit=5),
                "trending_score": score,
            }

    logging.user(
        request,
        "~FCTrending sites/%s (page %s, %sd): ~SB%s feeds%s"
        % (category, page, days, len(trending_feeds), " (fallback)" if use_fallback else ""),
    )
    return {"trending_feeds": trending_feeds, "has_more": has_more}


@json.json_view
def youtube_search(request):
    """
    Search YouTube channels by scraping YouTube's search results page.
    No API key or quota required. Returns results with constructed RSS feed URLs.
    """
    query = request.GET.get("query", "").strip()
    max_results = min(int(request.GET.get("limit", 10)), 25)

    if not query:
        return {"code": -1, "message": gettext("Please provide a search query."), "results": []}

    # sp=EgIQAg%3D%3D filters to channel results only
    search_url = f"https://www.youtube.com/results?search_query={quote_plus(query)}&sp=EgIQAg%3D%3D"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/147.0.0.0 Safari/537.36",
        "Accept-Language": "en-US,en;q=0.9",
    }

    try:
        response = requests.get(search_url, headers=headers, timeout=10)
        response.raise_for_status()
        html = response.text
    except requests.exceptions.RequestException as e:
        logging.user(request, "~FRYouTube search error: %s" % str(e))
        return {"code": -1, "message": gettext("YouTube search request failed."), "results": []}

    # Extract ytInitialData JSON from the page
    match = re.search(r"var ytInitialData = ({.*?});", html)
    if not match:
        logging.user(request, "~FRYouTube search: could not parse results page")
        return {"code": -1, "message": gettext("Could not parse YouTube results."), "results": []}

    try:
        data = stdlib_json.loads(match.group(1))
    except (stdlib_json.JSONDecodeError, ValueError):
        logging.user(request, "~FRYouTube search: invalid JSON in results page")
        return {"code": -1, "message": gettext("Could not parse YouTube results."), "results": []}

    # Navigate to the search result items
    contents = (
        data.get("contents", {})
        .get("twoColumnSearchResultsRenderer", {})
        .get("primaryContents", {})
        .get("sectionListRenderer", {})
        .get("contents", [])
    )

    results = []
    for section in contents:
        items = section.get("itemSectionRenderer", {}).get("contents", [])
        for item in items:
            channel = item.get("channelRenderer")
            if not channel:
                continue

            channel_id = channel.get("channelId", "")
            if not channel_id:
                continue

            title = channel.get("title", {}).get("simpleText", "")
            desc_runs = channel.get("descriptionSnippet", {}).get("runs", [])
            description = "".join(r.get("text", "") for r in desc_runs)
            # YouTube swaps these fields: subscriberCountText often has the handle,
            # while videoCountText has the actual subscriber count
            sub_text = channel.get("videoCountText", {}).get("simpleText", "")
            if "subscriber" not in sub_text:
                sub_text = channel.get("subscriberCountText", {}).get("simpleText", "")
            subscribers = sub_text if "subscriber" in sub_text else ""

            thumbnails = channel.get("thumbnail", {}).get("thumbnails", [])
            thumbnail_url = thumbnails[-1].get("url", "") if thumbnails else ""
            # YouTube returns protocol-relative URLs for thumbnails
            if thumbnail_url.startswith("//"):
                thumbnail_url = "https:" + thumbnail_url

            feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
            channel_url = f"https://www.youtube.com/channel/{channel_id}"

            results.append(
                {
                    "id": channel_id,
                    "type": "channel",
                    "title": title,
                    "description": description,
                    "thumbnail": thumbnail_url,
                    "feed_url": feed_url,
                    "link": channel_url,
                    "subscriber_count": subscribers,
                }
            )

            if len(results) >= max_results:
                break
        if len(results) >= max_results:
            break

    logging.user(request, "~FBYouTube search for '%s': ~SB%s results" % (query, len(results)))
    return {"code": 1, "results": results}


@json.json_view
def reddit_search(request):
    """
    Search Reddit subreddits using the public Reddit JSON API.
    Returns results with constructed RSS feed URLs.
    """
    query = request.GET.get("query", "").strip()
    limit = min(int(request.GET.get("limit", 15)), 25)

    if not query:
        return {"code": -1, "message": gettext("Please provide a search query."), "results": []}

    # Reddit's public JSON API for subreddit search
    api_url = "https://www.reddit.com/subreddits/search.json"
    params = {
        "q": query,
        "limit": limit,
        "include_over_18": "false",
    }
    headers = {
        "User-Agent": "NewsBlur/1.0 (RSS Reader; https://newsblur.com)",
    }

    try:
        response = requests.get(api_url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.RequestException as e:
        logging.user(request, "~FRReddit search error: %s" % str(e))
        return {"code": -1, "message": gettext("Reddit API request failed."), "results": []}

    results = []
    for child in data.get("data", {}).get("children", []):
        subreddit = child.get("data", {})
        name = subreddit.get("display_name", "")
        if name:
            feed_url = f"https://www.reddit.com/r/{name}/.rss"
            subreddit_url = f"https://www.reddit.com/r/{name}"

            # Get icon - try community_icon first, then icon_img
            icon_url = subreddit.get("community_icon", "")
            if icon_url:
                # Remove query params that may cause issues
                icon_url = icon_url.split("?")[0]
            if not icon_url:
                icon_url = subreddit.get("icon_img", "")

            results.append(
                {
                    "id": subreddit.get("id", ""),
                    "name": name,
                    "title": subreddit.get("title", name),
                    "description": subreddit.get("public_description", "")[:200],
                    "subscribers": subreddit.get("subscribers", 0),
                    "icon": icon_url,
                    "feed_url": feed_url,
                    "link": subreddit_url,
                    "over18": subreddit.get("over18", False),
                }
            )

    logging.user(request, "~FBReddit search for '%s': ~SB%s results" % (query, len(results)))
    return {"code": 1, "results": results}


@json.json_view
def reddit_popular(request):
    """
    Get popular Reddit subreddits.
    Returns results with constructed RSS feed URLs.
    """
    limit = min(int(request.GET.get("limit", 20)), 50)

    # Reddit's public JSON API for popular subreddits
    api_url = "https://www.reddit.com/subreddits/popular.json"
    params = {
        "limit": limit,
    }
    headers = {
        "User-Agent": "NewsBlur/1.0 (RSS Reader; https://newsblur.com)",
    }

    try:
        response = requests.get(api_url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.RequestException as e:
        logging.user(request, "~FRReddit popular error: %s" % str(e))
        return {"code": -1, "message": gettext("Reddit API request failed."), "results": []}

    results = []
    for child in data.get("data", {}).get("children", []):
        subreddit = child.get("data", {})
        name = subreddit.get("display_name", "")
        if name and not subreddit.get("over18", False):
            feed_url = f"https://www.reddit.com/r/{name}/.rss"
            subreddit_url = f"https://www.reddit.com/r/{name}"

            # Get icon - try community_icon first, then icon_img
            icon_url = subreddit.get("community_icon", "")
            if icon_url:
                icon_url = icon_url.split("?")[0]
            if not icon_url:
                icon_url = subreddit.get("icon_img", "")

            results.append(
                {
                    "id": subreddit.get("id", ""),
                    "name": name,
                    "title": subreddit.get("title", name),
                    "description": subreddit.get("public_description", "")[:200],
                    "subscribers": subreddit.get("subscribers", 0),
                    "icon": icon_url,
                    "feed_url": feed_url,
                    "link": subreddit_url,
                }
            )

    logging.user(request, "~FBReddit popular: ~SB%s results" % len(results))
    return {"code": 1, "results": results}


@json.json_view
def newsletter_convert(request):
    """
    Convert a newsletter URL to its RSS feed URL.
    Supports Substack, Medium, Ghost, and other common platforms.
    """
    url = request.GET.get("url", "").strip()

    if not url:
        return {"code": -1, "message": gettext("Please provide a newsletter URL."), "feed_url": None}

    # Normalize URL
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    # Remove trailing slash
    url = url.rstrip("/")

    feed_url = None
    platform = None
    title = None

    # Parse the URL
    parsed = urlparse(url)
    hostname = parsed.netloc.lower()
    path = parsed.path

    # Substack detection
    if "substack.com" in hostname or hostname.endswith(".substack.com"):
        # Extract subdomain for substack
        if hostname.endswith(".substack.com"):
            subdomain = hostname.replace(".substack.com", "")
            feed_url = f"https://{subdomain}.substack.com/feed"
            title = subdomain.replace("-", " ").title()
        else:
            # Could be a custom domain pointing to substack
            feed_url = f"{url}/feed"
        platform = "substack"

    # Medium detection
    elif "medium.com" in hostname:
        if path.startswith("/@"):
            # User profile: medium.com/@username
            username = path.split("/")[1]
            feed_url = f"https://medium.com/feed/{username}"
            title = username.lstrip("@")
        elif path.startswith("/"):
            # Publication: medium.com/publication-name
            publication = path.split("/")[1] if len(path.split("/")) > 1 else ""
            if publication and publication != "":
                feed_url = f"https://medium.com/feed/{publication}"
                title = publication.replace("-", " ").title()
        platform = "medium"

    # Ghost blogs (common pattern)
    elif any(ghost_indicator in url.lower() for ghost_indicator in [".ghost.io", "/ghost/"]):
        feed_url = f"{url}/rss/"
        platform = "ghost"

    # Buttondown detection
    elif "buttondown.email" in hostname:
        # buttondown.email/username
        username = path.lstrip("/").split("/")[0] if path else ""
        if username:
            feed_url = f"https://buttondown.email/{username}/rss"
            title = username.replace("-", " ").title()
        platform = "buttondown"

    # Beehiiv detection
    elif ".beehiiv.com" in hostname:
        feed_url = f"{url}/feed"
        platform = "beehiiv"

    # ConvertKit detection
    elif "convertkit.com" in hostname or ".ck.page" in hostname:
        # ConvertKit doesn't have standard RSS - try /rss
        feed_url = f"{url}/rss"
        platform = "convertkit"

    # Revue (Twitter newsletters - now defunct but some archives exist)
    elif "revue.co" in hostname or "getrevue.co" in hostname:
        username = path.lstrip("/").split("/")[0] if path else ""
        if username:
            feed_url = f"https://www.getrevue.co/profile/{username}/feed"
            title = username.replace("-", " ").title()
        platform = "revue"

    # Generic fallback - try common RSS patterns
    else:
        # Try to detect if it's already a feed URL
        if any(ext in url.lower() for ext in ["/feed", "/rss", ".xml", "/atom"]):
            feed_url = url
            platform = "direct"
        else:
            # Try adding /feed (most common pattern)
            feed_url = f"{url}/feed"
            platform = "generic"

    if not feed_url:
        return {"code": -1, "message": gettext("Could not determine RSS feed URL."), "feed_url": None}

    logging.user(request, "~FBNewsletter convert: %s -> %s (%s)" % (url, feed_url, platform))
    return {
        "code": 1,
        "feed_url": feed_url,
        "platform": platform,
        "title": title,
        "original_url": url,
    }


@json.json_view
def podcast_search(request):
    """
    Search for podcasts using iTunes Search API.
    Returns podcasts with their RSS feed URLs.
    """
    query = request.GET.get("query", "").strip()
    limit = min(int(request.GET.get("limit", 20)), 50)

    if not query:
        return {"code": -1, "message": gettext("Query is required"), "results": []}

    # iTunes Search API (free, no auth required)
    api_url = "https://itunes.apple.com/search"
    params = {
        "term": query,
        "media": "podcast",
        "limit": limit,
        "entity": "podcast",
    }

    try:
        headers = {"User-Agent": "NewsBlur/1.0 (RSS Reader; https://newsblur.com)"}
        response = requests.get(api_url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()

        results = []
        for podcast in data.get("results", []):
            # Only include podcasts that have a feed URL
            feed_url = podcast.get("feedUrl")
            if not feed_url:
                continue

            results.append(
                {
                    "name": podcast.get("collectionName", ""),
                    "artist": podcast.get("artistName", ""),
                    "artwork": podcast.get("artworkUrl100", ""),
                    "feed_url": feed_url,
                    "genre": podcast.get("primaryGenreName", ""),
                    "track_count": podcast.get("trackCount", 0),
                    "itunes_url": podcast.get("collectionViewUrl", ""),
                }
            )

        logging.user(request, "~FBPodcast search for '%s': %s results" % (query, len(results)))
        return {"code": 1, "results": results, "query": query}

    except requests.exceptions.RequestException as e:
        logging.user(request, "~FRPodcast search error: %s" % str(e))
        return {"code": -1, "message": gettext("Failed to search podcasts"), "results": []}


@json.json_view
def google_news_categories(request):
    """Return Google News categories, subcategories, and topics for the discovery UI."""
    from apps.discover.constants import GOOGLE_NEWS_CATEGORIES, GOOGLE_NEWS_TOPICS

    return {
        "code": 1,
        "categories": GOOGLE_NEWS_CATEGORIES,
        "topics": GOOGLE_NEWS_TOPICS,
    }


@json.json_view
def google_news_feed(request):
    """
    Build a Google News RSS feed URL from search parameters.
    Returns the constructed RSS URL for subscribing.
    Supports both custom search queries and predefined topic feeds.
    """
    query = request.GET.get("query", "").strip()
    topic = request.GET.get("topic", "").strip().upper()
    language = request.GET.get("language", "en")
    region = request.GET.get("region", "US")

    # Topic map for predefined Google News topics
    topic_map = {
        "WORLD": "CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx1YlY4U0FtVnVHZ0pWVXlnQVAB",
        "NATION": "CAAqIggKIhxDQkFTRHdvSkwyMHZNRFY2TVdZeUVnSmxiaWdBUAE",
        "BUSINESS": "CAAqJggKIiBDQkFTRWdvSUwyMHZNRGx6TVdZU0FtVnVHZ0pWVXlnQVAB",
        "TECHNOLOGY": "CAAqJggKIiBDQkFTRWdvSUwyMHZNRGRqTVhZU0FtVnVHZ0pWVXlnQVAB",
        "ENTERTAINMENT": "CAAqJggKIiBDQkFTRWdvSUwyMHZNREpxYW5RU0FtVnVHZ0pWVXlnQVAB",
        "SPORTS": "CAAqJggKIiBDQkFTRWdvSUwyMHZNRFp1ZEdvU0FtVnVHZ0pWVXlnQVAB",
        "SCIENCE": "CAAqJggKIiBDQkFTRWdvSUwyMHZNRFp0Y1RjU0FtVnVHZ0pWVXlnQVAB",
        "HEALTH": "CAAqIQgKIhtDQkFTRGdvSUwyMHZNR3QwTlRFU0FtVnVLQUFQAQ",
    }

    # Build feed URL based on topic or custom query
    if topic and topic in topic_map:
        # Topic-based feed
        feed_url = f"https://news.google.com/rss/topics/{topic_map[topic]}?hl={language}&gl={region}&ceid={region}:{language}"
        title = f"Google News - {topic.title()}"
    elif query:
        # Custom search query feed
        encoded_query = quote_plus(query)
        feed_url = f"https://news.google.com/rss/search?q={encoded_query}&hl={language}&gl={region}&ceid={region}:{language}"
        title = f"Google News - {query}"
    else:
        return {"code": -1, "message": gettext("Search query or topic is required"), "feed_url": None}

    logging.user(request, "~FBGoogle News feed built: %s" % feed_url)
    return {
        "code": 1,
        "feed_url": feed_url,
        "title": title,
        "query": query,
        "topic": topic,
        "language": language,
        "region": region,
    }


@json.json_view
def popular_channels(request):
    """
    Returns pre-seeded popular channels (YouTube, Newsletters, Podcasts) with stories.
    Used by Add Site view in list mode to show recent stories for each feed.
    Feeds must be pre-created using the bootstrap_popular_channels management command.
    """
    channel_type = request.GET.get("type", "all")  # youtube, newsletters, podcasts, all
    limit = min(int(request.GET.get("limit", 20)), 50)

    # URLs mirroring add_site_view.js - must match bootstrap_popular_channels.py
    POPULAR_YOUTUBE_URLS = [
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCBcRF18a7Qf58cCRy5xuWwQ",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCXuqSBlHAE6Xw-yeJA0Tunw",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UC6nSFpj9HTCZ5t-N3Rm3-HA",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCsXVk37bltHxD1rDPwtNM8Q",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCHnyfMqiRRG1u-2MsSQLbXA",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCWX3bGDLdJ8y_E7n2ghDbTQ",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UC9-y-6csu5WGm29I7JiwpnA",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCy0tKL1T7wFoYcxCe0xjN6Q",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCVHFbqXqoYvEWM1Ddxl0QKg",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCeY0bbntWzzVIaj2z3QigXg",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCupvZG-5ko_eiXAupbDfxWw",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCYfdidRxbB8Qhf0Nx7ioOYw",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCddiUEpeqJcYeBxX1IVBKvQ",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCBJycsmduvYEL83R_U4JriQ",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCVls1GmFKf6WlTraIb_IaJg",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCX6OQ3DkcsbYNE6H8uQQuVA",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UC-lHJZR3Gqxm24_Vd_AJ5Yw",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCq-Fj5jknLsUf-MWSy4_brA",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UCYO_jab_esuFRV4b17AJtAw",
        "https://www.youtube.com/feeds/videos.xml?channel_id=UC2C_jShtL725hvbm1arSV9w",
    ]

    POPULAR_NEWSLETTER_URLS = [
        "https://thehustle.co/feed/",
        "https://www.lennysnewsletter.com/feed",
        "https://stratechery.com/feed/",
        "https://newsletter.pragmaticengineer.com/feed",
        "https://www.platformer.news/feed",
        "https://www.bloomberg.com/opinion/authors/ARbTQlRLRjE/matthew-s-levine.rss",
        "https://towardsdatascience.com/feed",
        "https://betterprogramming.pub/feed",
        "https://onezero.medium.com/feed",
        "https://css-tricks.com/feed/",
        "https://www.smashingmagazine.com/feed/",
        "https://www.morningbrew.com/daily/rss",
        "https://www.theverge.com/rss/index.xml",
        "https://feeds.arstechnica.com/arstechnica/index",
        "https://news.ycombinator.com/rss",
    ]

    POPULAR_PODCAST_URLS = [
        "https://feeds.simplecast.com/54nAGcIl",
        "https://feeds.simplecast.com/xl36XBC2",
        "https://www.thisamericanlife.org/podcast/rss.xml",
        "https://feeds.simplecast.com/EmVW7VGp",
        "https://feeds.npr.org/510289/podcast.xml",
        "https://feeds.npr.org/510313/podcast.xml",
        "https://feeds.simplecast.com/Y8lFbOT4",
        "https://feeds.simplecast.com/JBiZ0WnY",
        "https://lexfridman.com/feed/podcast/",
        "https://feeds.simplecast.com/4MVDEgRM",
        "https://feeds.megaphone.fm/vergecast",
        "https://feeds.simplecast.com/dHoohVNH",
        "https://feeds.simplecast.com/xs0YcAjq",
        "https://feeds.megaphone.fm/stuffyoushouldknow",
        "https://feeds.npr.org/510308/podcast.xml",
        "https://feeds.simplecast.com/qm_9xx0g",
        "https://feeds.simplecast.com/GLTi1Mcb",
        "https://feeds.npr.org/510298/podcast.xml",
        "https://feeds.megaphone.fm/GLT1412515089",
        "https://feeds.feedburner.com/dancarlin/history",
    ]

    # Collect URLs based on requested type
    urls = []
    if channel_type in ("youtube", "all"):
        urls.extend(POPULAR_YOUTUBE_URLS)
    if channel_type in ("newsletters", "all"):
        urls.extend(POPULAR_NEWSLETTER_URLS)
    if channel_type in ("podcasts", "all"):
        urls.extend(POPULAR_PODCAST_URLS)

    # Fetch feeds that exist in database, honoring the Add Site / Discover filters
    feeds_qs = Feed.objects.filter(feed_address__in=urls)
    staleness_cutoff = _staleness_cutoff(request)
    if staleness_cutoff:
        feeds_qs = feeds_qs.filter(last_story_date__gte=staleness_cutoff)
    subscribed_ids = _subscribed_feed_ids(request)
    if subscribed_ids:
        feeds_qs = feeds_qs.exclude(pk__in=subscribed_ids)
    feeds = feeds_qs[:limit]

    # Build response with feed details and stories
    channels = {}
    for feed in feeds:
        channels[feed.pk] = {
            "feed": feed.canonical(include_favicon=False, full=True),
            "stories": feed.get_stories(limit=5),
        }

    logging.user(request, "~FCPopular channels (%s): ~SB%s feeds" % (channel_type, len(channels)))
    return {"channels": channels, "type": channel_type}


@json.json_view
def popular_feeds(request):
    """
    Returns curated popular feeds from the PopularFeed model.
    Supports filtering by type and category, with pagination.
    Used by Add Site modal tabs (YouTube, Reddit, Newsletters, Podcasts)
    and the Search tab empty state (type=all for a mix of all types).
    """
    feed_type = request.GET.get("type", "").strip()
    category = request.GET.get("category", "").strip()
    subcategory = request.GET.get("subcategory", "").strip()
    platform = request.GET.get("platform", "").strip()
    limit = min(int(request.GET.get("limit", 50)), 200)
    offset = int(request.GET.get("offset", 0))
    include_stories = request.GET.get("include_stories", "false").lower() == "true"

    if not feed_type:
        return {"code": -1, "message": gettext("Feed type is required"), "feeds": []}

    # Add Site / Discover filters: staleness ("Updated" control) and exclude_subscribed
    # ("Show" control). Applied to every PopularFeed queryset below so result rows and
    # category/platform counts stay consistent.
    staleness_cutoff = _staleness_cutoff(request)
    subscribed_ids = _subscribed_feed_ids(request)

    def _apply_discover_filters(pf_qs):
        if staleness_cutoff:
            pf_qs = pf_qs.filter(feed__last_story_date__gte=staleness_cutoff)
        if subscribed_ids:
            pf_qs = pf_qs.exclude(feed_id__in=subscribed_ids)
        return pf_qs

    # Query PopularFeed records — type=all returns a mix of all feed types
    base_filter = dict(is_active=True)
    if feed_type != "all":
        base_filter["feed_type"] = feed_type
    qs = _apply_discover_filters(PopularFeed.objects.filter(**base_filter))

    if category and category != "all":
        # Try exact match first, then fall back to normalized match
        # (strips non-alphanumeric chars for URL slug compatibility, e.g. "food cooking" matches "food & cooking")
        exact = qs.filter(category=category)
        if exact.exists():
            qs = exact
        else:
            normalized = (
                re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", "", category.replace("-", " "))).strip().lower()
            )
            matching_cats = [
                cat_name
                for cat_name in qs.values_list("category", flat=True).distinct()
                if re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", "", cat_name.replace("-", " ")))
                .strip()
                .lower()
                == normalized
            ]
            if matching_cats:
                qs = qs.filter(category=matching_cats[0])
            else:
                qs = qs.filter(category=category)

    if subcategory and subcategory != "all":
        exact_sub = qs.filter(subcategory=subcategory)
        if exact_sub.exists():
            qs = exact_sub
        else:
            # Convert hyphens to spaces before stripping special chars so
            # "School-Age Kids" normalizes to "school age kids" (not "schoolage kids")
            normalized_sub = (
                re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", "", subcategory.replace("-", " ")))
                .strip()
                .lower()
            )
            matching_subs = [
                sub_name
                for sub_name in qs.values_list("subcategory", flat=True).distinct()
                if re.sub(r"\s+", " ", re.sub(r"[^a-zA-Z0-9\s]", "", sub_name.replace("-", " ")))
                .strip()
                .lower()
                == normalized_sub
            ]
            if matching_subs:
                qs = qs.filter(subcategory=matching_subs[0])
            else:
                qs = qs.filter(subcategory=subcategory)

    if platform and platform != "all":
        qs = qs.filter(platform=platform)

    query = request.GET.get("query", "").strip()
    extra_semantic_feeds = []  # Feed objects found via embeddings but not in PopularFeed table
    if query:
        # Text search across title, description, and feed_url
        qs = qs.filter(
            Q(title__icontains=query) | Q(description__icontains=query) | Q(feed_url__icontains=query)
        )

        # Semantic search via embeddings to find related feeds
        if len(query) >= 3:
            try:
                text_pf_ids = set(qs.values_list("id", flat=True))
                semantic_results = SearchFeed.hybrid_query(query, max_results=50)
                semantic_feed_ids = [int(r["feed_id"]) for r in semantic_results]

                if semantic_feed_ids:
                    # Find PopularFeed entries linked to semantically matching feeds,
                    # respecting the same category/subcategory filters as the text search
                    linked_qs = _apply_discover_filters(
                        PopularFeed.objects.filter(is_active=True, feed_id__in=semantic_feed_ids)
                    )
                    if feed_type != "all":
                        linked_qs = linked_qs.filter(feed_type=feed_type)
                    if category and category != "all":
                        linked_qs = linked_qs.filter(category=category)
                    if subcategory and subcategory != "all":
                        linked_qs = linked_qs.filter(subcategory=subcategory)
                    semantic_pf_ids = set(linked_qs.values_list("id", flat=True)) - text_pf_ids

                    if semantic_pf_ids:
                        qs = PopularFeed.objects.filter(id__in=text_pf_ids | semantic_pf_ids)

                    # Find Feed objects matching URL pattern that aren't in PopularFeed
                    # (skip when filtering by category/subcategory since these feeds lack category metadata)
                    url_patterns = {"reddit": "reddit.com", "youtube": "youtube.com"}
                    if feed_type in url_patterns and (not category or category == "all"):
                        linked_feed_ids = set(
                            PopularFeed.objects.filter(
                                is_active=True, feed_id__in=semantic_feed_ids
                            ).values_list("feed_id", flat=True)
                        )
                        unlinked_ids = [fid for fid in semantic_feed_ids if fid not in linked_feed_ids]
                        if unlinked_ids:
                            extra_feeds_qs = Feed.objects.filter(
                                pk__in=unlinked_ids,
                                feed_address__icontains=url_patterns[feed_type],
                            )
                            if staleness_cutoff:
                                extra_feeds_qs = extra_feeds_qs.filter(last_story_date__gte=staleness_cutoff)
                            if subscribed_ids:
                                extra_feeds_qs = extra_feeds_qs.exclude(pk__in=subscribed_ids)
                            extra_semantic_feeds = list(extra_feeds_qs)
            except Exception as e:
                logging.debug(f" ***> ~FRSemantic search failed for popular_feeds: {e}")

    # Build grouped category structure with feed counts:
    # [{name, feed_count, subcategories: [{name, feed_count}, ...]}, ...]
    cat_qs = _apply_discover_filters(PopularFeed.objects.filter(**base_filter))
    if platform and platform != "all":
        cat_qs = cat_qs.filter(platform=platform)

    # Clear default ordering to avoid GROUP BY interference, then count feeds
    unordered_qs = cat_qs.order_by()
    cat_feed_counts = dict(
        unordered_qs.values("category").annotate(count=Count("id")).values_list("category", "count")
    )
    subcat_feed_counts = {}
    for row in unordered_qs.values("category", "subcategory").annotate(count=Count("id")):
        subcat_feed_counts[(row["category"], row["subcategory"])] = row["count"]

    cat_subcats = list(
        cat_qs.values("category", "subcategory").distinct().order_by("category", "subcategory")
    )
    # Group subcategories under parent categories
    grouped_categories = []
    current_cat = None
    current_entry = None
    for row in cat_subcats:
        cat_name = row["category"]
        subcat_name = row["subcategory"]
        if cat_name != current_cat:
            if current_entry:
                grouped_categories.append(current_entry)
            current_cat = cat_name
            current_entry = {
                "name": cat_name,
                "feed_count": cat_feed_counts.get(cat_name, 0),
                "subcategories": [],
            }
        if subcat_name:
            current_entry["subcategories"].append(
                {
                    "name": subcat_name,
                    "feed_count": subcat_feed_counts.get((cat_name, subcat_name), 0),
                }
            )
    if current_entry:
        grouped_categories.append(current_entry)

    # Flat categories list for backwards compatibility
    categories = list(cat_qs.values_list("category", flat=True).distinct().order_by("category"))

    # Platform counts (unfiltered by platform so pills always show totals)
    platform_base_qs = _apply_discover_filters(PopularFeed.objects.filter(**base_filter)).order_by()
    platform_counts = dict(
        platform_base_qs.values("platform").annotate(count=Count("id")).values_list("platform", "count")
    )

    # When showing the default "all categories" view (no category filter, no search query),
    # compute trending scores on-the-fly and sort by a hybrid of subscription velocity,
    # read engagement, and external subscriber count. Feeds with no trending signal get
    # mixed in randomly for discovery (deterministic daily shuffle for stable pagination).
    is_default_view = (not category or category == "all") and not query

    if is_default_view:
        all_popular = list(qs)
        if all_popular:
            scores, has_signal = _compute_trending_scores(all_popular)
            daily_seed = _get_daily_seed()

            with_signal = [(pf, scores.get(pf.pk, 0)) for pf in all_popular if has_signal.get(pf.pk)]
            without_signal = [pf for pf in all_popular if not has_signal.get(pf.pk)]

            with_signal.sort(key=lambda x: x[1], reverse=True)

            rng = random.Random(daily_seed)
            rng.shuffle(without_signal)

            # Interleave: 3 trending feeds, then 1 discovery feed
            merged = []
            si, ni = 0, 0
            while si < len(with_signal) or ni < len(without_signal):
                for _ in range(3):
                    if si < len(with_signal):
                        merged.append(with_signal[si][0])
                        si += 1
                if ni < len(without_signal):
                    merged.append(without_signal[ni])
                    ni += 1

            total = len(merged) + len(extra_semantic_feeds)
            popular_feeds_list = merged[offset : offset + limit + 1]
        else:
            total = len(extra_semantic_feeds)
            popular_feeds_list = []
    else:
        if feed_type == "all":
            qs = qs.order_by("-subscriber_count")
        total = qs.count() + len(extra_semantic_feeds)
        popular_feeds_list = list(qs[offset : offset + limit + 1])

    # Append semantic Feed objects if PopularFeed results don't fill the page
    remaining_slots = limit + 1 - len(popular_feeds_list)
    semantic_feeds_page = []
    if remaining_slots > 0 and extra_semantic_feeds:
        pf_count = total - len(extra_semantic_feeds)
        semantic_offset = max(0, offset - pf_count)
        semantic_feeds_page = extra_semantic_feeds[semantic_offset : semantic_offset + remaining_slots]
        popular_feeds_list.extend(semantic_feeds_page)

    has_more = len(popular_feeds_list) > limit
    popular_feeds_list = popular_feeds_list[:limit]

    # Batch-load linked Feed objects and their icons
    feed_ids = [pf.feed_id for pf in popular_feeds_list if isinstance(pf, PopularFeed) and pf.feed_id]
    feed_ids.extend([f.pk for f in semantic_feeds_page if isinstance(f, Feed)])
    feeds_by_id = {}
    feed_icons = {}
    if feed_ids:
        feeds_by_id = {f.pk: f for f in Feed.objects.filter(pk__in=feed_ids)}
        feed_icons = {icon.feed_id: icon for icon in MFeedIcon.objects.filter(feed_id__in=feed_ids)}

    results = []
    for pf in popular_feeds_list:
        if isinstance(pf, Feed):
            # Semantic match from Feed table, not in PopularFeed
            feed_obj = pf
            entry = {
                "id": None,
                "feed_id": feed_obj.pk,
                "feed_type": feed_type,
                "category": "",
                "subcategory": "",
                "title": feed_obj.feed_title,
                "description": feed_obj.data.feed_tagline if feed_obj.data else "",
                "feed_url": feed_obj.feed_address,
                "thumbnail_url": "",
                "platform": "",
                "subscriber_count": feed_obj.num_subscribers,
                "feed": feed_obj.canonical(include_favicon=False, full=True),
            }
            if feed_obj.pk in feed_icons:
                icon = feed_icons[feed_obj.pk]
                if icon.data:
                    entry["feed"]["favicon_color"] = icon.color
                    entry["feed"]["favicon"] = icon.data
            if include_stories:
                entry["stories"] = feed_obj.get_stories(limit=5)
            results.append(entry)
            continue

        entry = {
            "id": pf.pk,
            "feed_id": pf.feed_id,
            "feed_type": pf.feed_type,
            "category": pf.category,
            "subcategory": pf.subcategory,
            "title": pf.title,
            "description": pf.description,
            "feed_url": pf.feed_url,
            "thumbnail_url": pf.thumbnail_url,
            "platform": pf.platform,
            "subscriber_count": pf.subscriber_count,
        }

        # Include linked Feed canonical data if available
        if pf.feed_id and pf.feed_id in feeds_by_id:
            feed_obj = feeds_by_id[pf.feed_id]
            entry["feed"] = feed_obj.canonical(include_favicon=False, full=True)

            # Override with PopularFeed data when Feed hasn't been fetched yet
            if feed_obj.feed_title in ("", "[Untitled]") and pf.title:
                entry["feed"]["feed_title"] = pf.title
            if feed_obj.num_subscribers < 0 and pf.subscriber_count > 0:
                entry["feed"]["num_subscribers"] = pf.subscriber_count

            # Include favicon
            if pf.feed_id in feed_icons:
                icon = feed_icons[pf.feed_id]
                if icon.data:
                    entry["feed"]["favicon_color"] = icon.color
                    entry["feed"]["favicon"] = icon.data

            # Include stories if requested (for list view mode)
            if include_stories:
                entry["stories"] = feed_obj.get_stories(limit=5)
        else:
            entry["feed"] = None
            if include_stories:
                entry["stories"] = []

        results.append(entry)

    logging.user(
        request,
        "~FCPopular feeds (%s/%s/%s): ~SB%s feeds (offset=%s)"
        % (feed_type, category or "all", subcategory or "all", len(results), offset),
    )
    return {
        "feeds": results,
        "categories": categories,
        "grouped_categories": grouped_categories,
        "platform_counts": platform_counts,
        "total": total,
        "has_more": has_more,
    }


@json.json_view
def link_popular_feed(request):
    """
    Creates a Feed record for a PopularFeed that hasn't been linked yet.
    Uses direct Feed.objects.create instead of get_feed_from_url to avoid
    slow HTTP feed discovery. Returns the feed_id for use by Try/Stats buttons.
    Also accepts a feed_url parameter as fallback for feeds not backed by
    PopularFeed records (e.g. Reddit search results from the Reddit API).
    """
    popular_feed_id = request.GET.get("id") or request.POST.get("id")
    feed_url = request.GET.get("feed_url") or request.POST.get("feed_url")

    if not popular_feed_id and not feed_url:
        return {"code": -1, "message": gettext("Missing popular feed id or feed url")}

    # Try PopularFeed lookup first
    pf = None
    if popular_feed_id:
        try:
            pf = PopularFeed.objects.get(pk=popular_feed_id, is_active=True)
        except (PopularFeed.DoesNotExist, ValueError):
            pf = None

    if pf:
        if pf.feed_id:
            return {"code": 1, "feed_id": pf.feed_id}

        # Check if a Feed with this address already exists
        existing = Feed.objects.filter(feed_address=pf.feed_url, branch_from_feed__isnull=True).first()
        if existing:
            if pf.title and (not existing.feed_title or existing.feed_title == "[Untitled]"):
                existing.feed_title = pf.title
                existing.save(update_fields=["feed_title"])
            pf.feed_id = existing.pk
            pf.save(update_fields=["feed"])
            return {"code": 1, "feed_id": existing.pk}

        # Create a bare Feed record directly — no feed discovery, no HTTP requests
        feed = Feed.objects.create(feed_address=pf.feed_url, feed_title=pf.title or "")
        pf.feed_id = feed.pk
        pf.save(update_fields=["feed"])

        logging.user(request, "~FCLinked popular feed ~SB%s~SN to feed ~SB%s" % (pf.title, feed.pk))
        return {"code": 1, "feed_id": feed.pk}

    # Fallback: create/find Feed directly from feed_url
    if feed_url:
        existing = Feed.objects.filter(feed_address=feed_url, branch_from_feed__isnull=True).first()
        if existing:
            return {"code": 1, "feed_id": existing.pk}

        feed = Feed.objects.create(feed_address=feed_url, feed_title="")
        logging.user(request, "~FCCreated feed from URL ~SB%s~SN → feed ~SB%s" % (feed_url, feed.pk))
        return {"code": 1, "feed_id": feed.pk}

    return {"code": -1, "message": gettext("Popular feed not found")}
