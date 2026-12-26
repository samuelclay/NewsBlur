"""apps/timeless/models.py: MongoDB documents for Timeless Reads.

Stores the evergreen essay corpus (MTimelessStory), per-user adaptive taste
and session history (MTimelessUserProfile), Anthropic Batch API tracking
(MTimelessBatchJob), and the global online ridge value model (MTimelessValueModel).
"""

import datetime
import hashlib
import html
import json
import re
import uuid
import zlib
from urllib.parse import parse_qsl, quote, unquote, urlencode, urlparse, urlunparse

import bleach
import mongoengine as mongo
import redis
from django.conf import settings
from django.utils.encoding import smart_bytes, smart_str

from apps.timeless.taxonomy import (
    FORMAT_BY_SLUG,
    FORMAT_SHORTCUTS,
    THEME_BY_SLUG,
    THEMES,
    normalize_style_tags,
    normalize_theme,
    theme_region_id,
    topic_id_for_subtopics,
)
from utils import log as logging

TRACKING_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "ref",
        "source",
        "s",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
    }
)

WORDS_PER_MINUTE = 230
MIN_EVERGREEN_SCORE = 0.45
MAX_JUNK_SCORE = 0.65
MAX_TRACE_LENGTH = 60
MAX_SEEN_HASHES = 2000
MAX_LABELS_PER_KIND = 20
MAX_VOTES_STORED = 2000


_UNSAFE_IMAGE_URL_RE = re.compile(r"[\s\"'<>()\\`^|{}\x00-\x1f\x7f]")
_RESERVED_PATH_ESCAPE_RE = re.compile(r"(%2[Ff]|%3[Ff]|%23|%25)")
_HTML_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>|<!--.*?-->|<![A-Za-z][^>]*>|<\?[^>]*>", re.DOTALL)


_ALLOWED_IFRAME_HOSTS = frozenset(
    {
        "youtube.com",
        "www.youtube.com",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
        "player.vimeo.com",
        "vimeo.com",
    }
)

_ALLOWED_ARTICLE_TAGS = [
    "a",
    "abbr",
    "article",
    "aside",
    "audio",
    "b",
    "blockquote",
    "br",
    "caption",
    "cite",
    "code",
    "col",
    "colgroup",
    "dd",
    "del",
    "details",
    "dfn",
    "div",
    "dl",
    "dt",
    "em",
    "figcaption",
    "figure",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "i",
    "iframe",
    "img",
    "ins",
    "kbd",
    "li",
    "main",
    "mark",
    "ol",
    "p",
    "picture",
    "pre",
    "q",
    "rp",
    "rt",
    "ruby",
    "s",
    "samp",
    "section",
    "small",
    "source",
    "span",
    "strong",
    "sub",
    "summary",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "time",
    "tr",
    "u",
    "ul",
    "var",
    "video",
]


def _is_trusted_iframe_src(raw_src):
    if not raw_src:
        return False
    try:
        parsed = urlparse(str(raw_src).strip())
        _ = parsed.port
    except ValueError:
        return False
    if (parsed.scheme or "").lower() != "https":
        return False
    host = (parsed.hostname or "").lower()
    return host in _ALLOWED_IFRAME_HOSTS


def _allowed_article_attr(tag, name, value):
    attr = (name or "").lower()
    if attr in ("srcdoc", "style") or attr.startswith("on"):
        return False
    if attr in ("dir", "lang", "title", "class"):
        return True
    if tag == "a":
        return attr in ("href", "rel", "target")
    if tag == "img":
        return attr in ("src", "alt", "width", "height", "loading")
    if tag == "source":
        return attr in ("src", "type", "media")
    if tag in ("video", "audio"):
        return attr in ("src", "poster", "controls", "width", "height")
    if tag == "iframe":
        if attr == "src":
            return _is_trusted_iframe_src(value)
        return attr in ("width", "height", "frameborder", "allowfullscreen")
    if tag in ("th", "td"):
        return attr in ("colspan", "rowspan", "scope")
    if tag == "ol":
        return attr in ("start", "type")
    if tag == "time":
        return attr == "datetime"
    return False


def sanitize_article_html(html_content):
    """Sanitize extracted essay HTML with a strict tag/attribute allowlist (never srcdoc or scripts)."""
    if not html_content:
        return ""
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(str(html_content), "lxml")
    for bad_tag in soup.find_all(["script", "style", "noscript", "template", "object", "embed"]):
        bad_tag.decompose()
    for iframe in soup.find_all("iframe"):
        iframe.attrs.pop("srcdoc", None)
        if not _is_trusted_iframe_src(iframe.get("src")):
            iframe.decompose()
    body = soup.body
    cleaned_source = body.decode_contents() if body else str(soup)
    return bleach.clean(
        cleaned_source,
        tags=_ALLOWED_ARTICLE_TAGS,
        attributes=_allowed_article_attr,
        protocols=["http", "https", "mailto"],
        strip=True,
        strip_comments=True,
    )


def sanitize_plain_text(raw_text):
    """Strip HTML tags and decode entities into plain text for untrusted publisher metadata."""
    if not raw_text:
        return ""
    text = str(raw_text)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = _HTML_TAG_RE.sub(" ", text)
    text = html.unescape(text)
    # Strip any HTML tags revealed by decoding entity-encoded markup (e.g. &lt;img ...&gt;).
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = _HTML_TAG_RE.sub(" ", text)
    # Remove any unclosed tag-opening "<" (e.g. "<img src=x onerror=...") while keeping "2 < 3".
    text = re.sub(r"<(?=[A-Za-z/!?])", "", text)
    return re.sub(r"\s+", " ", text).strip()


def sanitize_image_url(raw_url):
    """Validate an HTTP(S) image URL and percent-encode characters unsafe in CSS url()/HTML."""
    if not raw_url:
        return ""
    raw_url = str(raw_url).strip()
    if not raw_url or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_url):
        return ""
    try:
        parsed = urlparse(raw_url)
        _ = parsed.port
    except ValueError:
        return ""
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https") or not parsed.hostname:
        return ""
    safe_path = _UNSAFE_IMAGE_URL_RE.sub(lambda m: quote(m.group(0), safe=""), parsed.path or "/")
    safe_query = _UNSAFE_IMAGE_URL_RE.sub(lambda m: quote(m.group(0), safe=""), parsed.query or "")
    return urlunparse((scheme, parsed.netloc, safe_path, "", safe_query, ""))


def canonicalize_url(raw_url):
    """Normalize an essay URL for deduplication (strip fragments & tracking params)."""
    if not raw_url:
        return ""
    raw_url = str(raw_url).strip()
    try:
        parsed = urlparse(raw_url)
        scheme = (parsed.scheme or "https").lower()
        if scheme not in ("http", "https"):
            return ""
        host = (parsed.hostname or "").lower()
        if not host:
            return ""
        port = parsed.port
    except ValueError:
        return ""
    netloc = host
    if port and not ((scheme == "http" and port == 80) or (scheme == "https" and port == 443)):
        netloc = f"{host}:{port}"
    path = parsed.path or "/"
    # apps/timeless/models.py: Keep reserved path escapes (%2F, %3F, %23, %25) encoded while
    # normalizing equivalent UTF-8 and percent-encoded forms (e.g. /café == /caf%C3%A9) and
    # percent-encoding quotes, angle brackets, and whitespace for safe HTML/WebView hrefs.
    parts = _RESERVED_PATH_ESCAPE_RE.split(path)
    normalized_parts = []
    for idx, part in enumerate(parts):
        if idx % 2 == 1:
            normalized_parts.append(part.upper())
        else:
            normalized_parts.append(quote(unquote(part), safe="/:@!$&()*+,;=-._~"))
    path = "".join(normalized_parts)
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_PARAMS
    ]
    query_pairs.sort()
    query = urlencode(query_pairs)
    return urlunparse((scheme, netloc, path, "", query, ""))


def extract_domain(url):
    """Return bare lowercase domain without leading www."""
    if not url:
        return ""
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def compute_timeless_story_hash(feed_id, canonical_url):
    """Build a valid MStory.RE_STORY_HASH (<feed_id>:<6-hex>) deterministically."""
    digest = hashlib.sha1(canonical_url.encode("utf-8")).hexdigest()[:6]
    return f"{int(feed_id)}:{digest}"


def estimate_reading_minutes(word_count):
    words = max(0, int(word_count or 0))
    if not words:
        return 1
    return max(1, int(round(words / float(WORDS_PER_MINUTE))))


def strip_html_text(html_content):
    if not html_content:
        return ""
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html_content, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


DOMAIN_FEED_CACHE_PREFIX = "tl:domain_feed:v1:"
DOMAIN_FEED_CACHE_TTL = 86400
THEME_COUNTS_CACHE_KEY = "tl:theme_counts:v1"
THEME_COUNTS_CACHE_TTL = 900
TIMELESS_READ_KEY_PREFIX = "TLRS:"
TIMELESS_READ_FEED_USERS_PREFIX = "TLRS:feed_users:"
TIMELESS_HASH_REDIRECT_PREFIX = "TLRS:remap:"
TIMELESS_HASH_REDIRECT_TTL = 30 * 24 * 60 * 60
TIMELESS_FEED_IDS_CACHE_KEY = "TL:feed_ids:v1"
TIMELESS_FEED_IDS_LOCK_KEY = "TL:feed_ids:lock:v1"
TIMELESS_FEED_IDS_CACHE_TTL = 86400
TIMELESS_FEED_IDS_LOCK_TTL = 30
TIMELESS_FEED_IDS_WARM_SENTINEL = "__warm__"


def persist_timeless_read_hashes(user_id, story_hashes, r=None):
    """Record durable `TLRS:<user_id>` read flags and register `user_id` per feed.

    Registering owners per feed in `TLRS:feed_users:<feed_id>` ensures post-merge sweeps reach
    profile-less readers while bounding Redis work to readers of the merged feed(s) rather than
    every Timeless reader globally.
    """
    if not user_id or not story_hashes:
        return
    from apps.rss_feeds.models import MStory

    feed_ids = set()
    for h in story_hashes:
        fid, _ = MStory.split_story_hash(h)
        if fid:
            feed_ids.add(fid)

    r_story = r or redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    hash_list = list(story_hashes)
    tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{user_id}"
    uid_str = str(user_id)
    pipe = r_story.pipeline()
    for start in range(0, len(hash_list), 500):
        pipe.sadd(tlrs_key, *hash_list[start : start + 500])
    for fid in feed_ids:
        pipe.sadd(f"{TIMELESS_READ_FEED_USERS_PREFIX}{fid}", uid_str)
    pipe.execute()


def get_read_timeless_story_hashes(user_id, story_hashes, r=None):
    """Return the set of `story_hashes` marked read in RS:{user_id} or durable TLRS:{user_id}."""
    if not user_id or not story_hashes:
        return set()
    r2 = r or redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipe = r2.pipeline()
    read_key = f"RS:{user_id}"
    durable_key = f"{TIMELESS_READ_KEY_PREFIX}{user_id}"
    for h in story_hashes:
        pipe.sismember(read_key, h)
        pipe.sismember(durable_key, h)
    flags = pipe.execute()
    read_set = set()
    for idx, h in enumerate(story_hashes):
        if flags[idx * 2] or flags[idx * 2 + 1]:
            read_set.add(h)
    return read_set


def persist_timeless_feed_cutoff_read(user_id, feed_ids, cutoff_date):
    """Persist Timeless story hashes covered by a publisher bulk mark-read cutoff into durable TLRS."""
    if not user_id or not feed_ids or not cutoff_date:
        return 0
    if getattr(cutoff_date, "tzinfo", None) is not None:
        cutoff_date = cutoff_date.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    # apps/timeless/models.py: Prefilter through the Redis Timeless feed-ID set so ordinary
    # feeds pay zero MongoDB queries on mark_feed_read / mark_all_as_read.
    probe_hashes = []
    for fid in set(feed_ids):
        try:
            fid_int = int(fid)
        except (TypeError, ValueError):
            continue
        if fid_int > 0:
            probe_hashes.append(f"{fid_int}:000000")
    timeless_probes = MTimelessStory.filter_hashes_in_timeless_feeds(probe_hashes)
    if not timeless_probes:
        return 0
    timeless_feed_ids = [int(h.split(":", 1)[0]) for h in timeless_probes]
    r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    coll = MTimelessStory._get_collection()
    persisted = 0
    try:
        # apps/timeless/models.py: Stream story_hash in bounded Mongo + Redis SADD batches
        # so multi-feed Mark All Read never materializes or transmits an unbounded hash list.
        for fid_start in range(0, len(timeless_feed_ids), 200):
            fid_chunk = timeless_feed_ids[fid_start : fid_start + 200]
            cursor = coll.find(
                {
                    "story_feed_id": {"$in": fid_chunk},
                    "story_date": {"$lte": cutoff_date},
                },
                {"story_hash": 1, "_id": 0},
            ).batch_size(500)
            batch = []
            for doc in cursor:
                h = doc.get("story_hash")
                if h:
                    batch.append(h)
                if len(batch) >= 500:
                    persist_timeless_read_hashes(user_id, batch, r=r_story)
                    persisted += len(batch)
                    batch = []
            if batch:
                persist_timeless_read_hashes(user_id, batch, r=r_story)
                persisted += len(batch)
    except Exception as exc:
        logging.debug(
            f" ***> Timeless bulk mark-read lookup failed (user={user_id}, feeds={timeless_feed_ids}): {exc}"
        )
    return persisted


def filter_unread_story_hashes(user_id, story_hashes):
    """Return the subset of `story_hashes` not marked read in RS:{user_id} or TLRS:{user_id}."""
    if not user_id or not story_hashes:
        return list(story_hashes or [])
    read_set = get_read_timeless_story_hashes(user_id, story_hashes)
    return [h for h in story_hashes if h not in read_set]


def is_public_adoptable_feed(feed_obj, allow_timeless=False):
    """Return True if a Feed is safe to reuse in public Timeless Reads.

    Excludes private branches, newsletters, webfeeds, daily briefings, and single-subscriber
    feeds (which NewsBlur treats as potentially private, e.g. tokenized RSS URLs).
    """
    if not feed_obj:
        return False
    if feed_obj.is_timeless:
        return bool(allow_timeless)
    if feed_obj.branch_from_feed_id is not None:
        return False
    if (
        getattr(feed_obj, "is_private_branch", False)
        or getattr(feed_obj, "is_newsletter", False)
        or getattr(feed_obj, "is_webfeed", False)
        or getattr(feed_obj, "is_daily_briefing", False)
    ):
        return False
    addr = feed_obj.feed_address or ""
    if addr.startswith(("newsletter:", "daily-briefing:", "timeless:")):
        return False
    return int(feed_obj.num_subscribers or 0) > 1


# Multi-publisher platforms where distinct authors/publications share a single hostname
# under top-level path segments (e.g. medium.com/@alice vs medium.com/@bob). Never share
# a bare domain feed cache or adopt an unrelated author's feed across these hosts.
PATH_HOSTED_PUBLISHER_DOMAINS = frozenset(
    {
        "medium.com",
        "substack.com",
        "buttondown.email",
        "buttondown.com",
        "dev.to",
        "write.as",
        "mirror.xyz",
        "paragraph.xyz",
        "revue.co",
        "getrevue.co",
    }
)

_NON_PUBLISHER_PATH_SEGMENTS = frozenset(
    {
        "p",
        "posts",
        "post",
        "tag",
        "tags",
        "topic",
        "topics",
        "feed",
        "feeds",
        "search",
        "explore",
        "home",
        "about",
        "archive",
    }
)


def _extract_path_hosted_publisher(domain, story_url):
    """Extract (publisher_key, publisher_title, candidate_feed_urls, candidate_link_urls) for
    path-hosted multi-publisher platforms like medium.com/@bob/... or buttondown.com/alice/..."""
    if not domain or domain not in PATH_HOSTED_PUBLISHER_DOMAINS:
        return None, None, [], []
    parsed = urlparse((story_url or "").strip())
    segments = [seg for seg in (parsed.path or "").split("/") if seg]
    if not segments:
        return None, None, [], []
    seg = segments[0]
    if seg.lower() in _NON_PUBLISHER_PATH_SEGMENTS:
        return None, None, [], []

    seg_lower = seg.lower()
    publisher_key = f"{domain}/{seg_lower}"
    publisher_title = seg.lstrip("@").replace("-", " ").replace("_", " ").title() or domain
    candidate_feeds = []
    if domain == "medium.com":
        candidate_feeds.extend(
            [
                f"https://medium.com/feed/{seg}",
                f"http://medium.com/feed/{seg}",
                f"https://medium.com/feed/{seg_lower}",
            ]
        )
    elif domain in ("buttondown.email", "buttondown.com"):
        candidate_feeds.extend(
            [
                f"https://{domain}/{seg}/rss",
                f"https://buttondown.com/{seg}/rss",
                f"https://buttondown.email/{seg}/rss",
            ]
        )
    elif domain == "dev.to":
        candidate_feeds.append(f"https://dev.to/feed/{seg}")
    elif domain == "write.as":
        candidate_feeds.append(f"https://write.as/{seg}/feed/")
    elif domain == "substack.com" and seg.startswith("@"):
        handle = seg.lstrip("@").lower()
        if handle:
            candidate_feeds.append(f"https://{handle}.substack.com/feed")
    elif domain in ("revue.co", "getrevue.co"):
        candidate_feeds.append(f"https://www.getrevue.co/profile/{seg}/feed")

    candidate_links = [
        f"https://{domain}/{seg}",
        f"https://{domain}/{seg}/",
        f"http://{domain}/{seg}",
        f"http://{domain}/{seg}/",
    ]
    return publisher_key, publisher_title, list(dict.fromkeys(candidate_feeds)), candidate_links


def resolve_feed_for_domain(
    domain, site_name=None, feed_url=None, story_url=None, create_fallback=True, domain_cache=None
):
    """Match an existing active NewsBlur Feed for `domain`, or get/create a non-polled timeless Feed.

    apps/timeless/models.py: Every timeless story needs a positive integer story_feed_id so its
    story_hash satisfies MStory.RE_STORY_HASH across web, iOS, Android, saving, and sharing.
    """
    from django.db.models import Q

    from apps.rss_feeds.models import Feed

    domain = (domain or "").strip().lower()
    if domain.startswith("www."):
        domain = domain[4:]
    if not domain:
        return None

    is_path_hosted = domain in PATH_HOSTED_PUBLISHER_DOMAINS
    pub_key, pub_title, pub_feed_urls, pub_link_urls = _extract_path_hosted_publisher(domain, story_url)
    cache_scope = pub_key if is_path_hosted else domain

    # 1. Exact indexed feed_address match if discovered_feed_url was supplied
    if feed_url:
        feed = Feed.objects.filter(
            feed_address=feed_url, branch_from_feed__isnull=True, num_subscribers__gt=1
        ).first()
        if feed and is_public_adoptable_feed(feed):
            if domain_cache is not None and cache_scope:
                domain_cache[cache_scope] = feed
            if cache_scope:
                try:
                    r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
                    r.setex(f"{DOMAIN_FEED_CACHE_PREFIX}{cache_scope}", DOMAIN_FEED_CACHE_TTL, str(feed.pk))
                except Exception:
                    pass
            return feed

    # 2. Check per-sync in-memory cache and Redis cache (keyed by publisher scope on path-hosted
    #    platforms so distinct authors on medium.com/buttondown/dev.to never collide).
    if domain_cache is not None and cache_scope and cache_scope in domain_cache:
        cached_feed = domain_cache[cache_scope]
        if cached_feed is None:
            if not create_fallback:
                return None
        elif is_public_adoptable_feed(cached_feed, allow_timeless=create_fallback):
            return cached_feed

    r_stats = None
    cache_key = f"{DOMAIN_FEED_CACHE_PREFIX}{cache_scope}" if cache_scope else None
    if cache_key:
        try:
            r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
            cached_id = r_stats.get(cache_key)
            if cached_id:
                cached_pk = int(cached_id.decode("utf-8") if isinstance(cached_id, bytes) else cached_id)
                feed = Feed.objects.filter(pk=cached_pk, branch_from_feed__isnull=True).first()
                if feed and is_public_adoptable_feed(feed, allow_timeless=create_fallback):
                    if domain_cache is not None:
                        domain_cache[cache_scope] = feed
                    return feed
        except Exception:
            pass

    # 2b. Path-hosted multi-publisher platforms (e.g. medium.com/@bob): ONLY adopt an existing
    #     public Feed matching that specific publisher's RSS address or profile link, never another
    #     author on the same hostname.
    if is_path_hosted:
        if pub_feed_urls:
            pub_feed = (
                Feed.objects.filter(
                    feed_address__in=pub_feed_urls, branch_from_feed__isnull=True, num_subscribers__gt=1
                )
                .order_by("-active_subscribers", "-num_subscribers")
                .first()
            )
            if pub_feed and is_public_adoptable_feed(pub_feed):
                if domain_cache is not None and cache_scope:
                    domain_cache[cache_scope] = pub_feed
                if r_stats and cache_key:
                    try:
                        r_stats.setex(cache_key, DOMAIN_FEED_CACHE_TTL, str(pub_feed.pk))
                    except Exception:
                        pass
                return pub_feed
        if pub_link_urls:
            pub_link_feed = (
                Feed.objects.filter(
                    feed_link__in=pub_link_urls, branch_from_feed__isnull=True, num_subscribers__gt=1
                )
                .exclude(feed_address__startswith="daily-briefing:")
                .exclude(feed_address__startswith="timeless:")
                .exclude(feed_address__startswith="newsletter:")
                .order_by("-active_subscribers", "-num_subscribers")
                .first()
            )
            if pub_link_feed and is_public_adoptable_feed(pub_link_feed):
                if domain_cache is not None and cache_scope:
                    domain_cache[cache_scope] = pub_link_feed
                if r_stats and cache_key:
                    try:
                        r_stats.setex(cache_key, DOMAIN_FEED_CACHE_TTL, str(pub_link_feed.pk))
                    except Exception:
                        pass
                return pub_link_feed

        if not create_fallback:
            if domain_cache is not None and cache_scope:
                domain_cache[cache_scope] = None
            return None

        timeless_scope = pub_key or domain
        timeless_address = f"timeless:{timeless_scope}"
        feed = Feed.objects.filter(feed_address=timeless_address).first()
        if not feed:
            feed = Feed.objects.create(
                feed_address=timeless_address,
                feed_link=f"https://{timeless_scope}",
                feed_title=(site_name or pub_title or domain)[:255],
                active=False,
                num_subscribers=0,
                active_subscribers=0,
            )
        if domain_cache is not None and cache_scope:
            domain_cache[cache_scope] = feed
        if r_stats and cache_key:
            try:
                r_stats.setex(cache_key, DOMAIN_FEED_CACHE_TTL, str(feed.pk))
            except Exception:
                pass
        return feed

    # 3. Match existing public NewsBlur Feed (>1 subscriber) using indexed feed_address prefix/exact
    #    lookups (uses feeds_feed_address_*_like varchar_pattern_ops index, never an unindexed scan).
    exact_roots = [
        f"https://{domain}",
        f"http://{domain}",
        f"https://www.{domain}",
        f"http://www.{domain}",
    ]
    candidates = (
        Feed.objects.filter(branch_from_feed__isnull=True, num_subscribers__gt=1)
        .filter(
            Q(feed_address__startswith=f"https://{domain}/")
            | Q(feed_address__startswith=f"http://{domain}/")
            | Q(feed_address__startswith=f"https://www.{domain}/")
            | Q(feed_address__startswith=f"http://www.{domain}/")
            | Q(feed_address__startswith=f"https://feeds.{domain}/")
            | Q(feed_address__startswith=f"http://feeds.{domain}/")
            | Q(feed_address__startswith=f"https://rss.{domain}/")
            | Q(feed_address__startswith=f"http://rss.{domain}/")
            | Q(feed_address__in=exact_roots)
        )
        .order_by("-active_subscribers", "-num_subscribers")[:10]
    )
    allowed_hosts = {domain, f"feeds.{domain}", f"rss.{domain}"}
    for cand in candidates:
        if not is_public_adoptable_feed(cand):
            continue
        if extract_domain(cand.feed_address) in allowed_hosts or extract_domain(cand.feed_link) == domain:
            if domain_cache is not None:
                domain_cache[domain] = cand
            if r_stats:
                try:
                    r_stats.setex(cache_key, DOMAIN_FEED_CACHE_TTL, str(cand.pk))
                except Exception:
                    pass
            return cand

    # 4. Indexed exact feed_link lookup (feeds_feed_link_idx) for off-host public feeds such as
    #    FeedBurner or custom-domain Substack feeds whose feed_address is on another host.
    exact_link_roots = exact_roots + [f"{root}/" for root in exact_roots]
    link_candidates = (
        Feed.objects.filter(
            branch_from_feed__isnull=True, num_subscribers__gt=1, feed_link__in=exact_link_roots
        )
        .exclude(feed_address__startswith="daily-briefing:")
        .exclude(feed_address__startswith="timeless:")
        .exclude(feed_address__startswith="newsletter:")
        .order_by("-active_subscribers", "-num_subscribers")[:10]
    )
    for cand in link_candidates:
        if not is_public_adoptable_feed(cand):
            continue
        if extract_domain(cand.feed_link) == domain:
            if domain_cache is not None:
                domain_cache[domain] = cand
            if r_stats:
                try:
                    r_stats.setex(cache_key, DOMAIN_FEED_CACHE_TTL, str(cand.pk))
                except Exception:
                    pass
            return cand

    if not create_fallback:
        if domain_cache is not None:
            domain_cache[domain] = None
        return None

    # 5. Lightweight non-polled timeless:<domain> Feed record (same pattern as daily-briefing:<uid>)
    timeless_address = f"timeless:{domain}"
    feed = Feed.objects.filter(feed_address=timeless_address).first()
    if not feed:
        feed = Feed.objects.create(
            feed_address=timeless_address,
            feed_link=f"https://{domain}",
            feed_title=(site_name or domain)[:255],
            active=False,
            num_subscribers=0,
            active_subscribers=0,
        )
    if domain_cache is not None:
        domain_cache[domain] = feed
    if r_stats:
        try:
            r_stats.setex(cache_key, DOMAIN_FEED_CACHE_TTL, str(feed.pk))
        except Exception:
            pass
    return feed


class MTimelessStory(mongo.Document):
    """Evergreen essay or blog post in the Timeless Reads corpus."""

    story_hash = mongo.StringField(unique=True, required=True)
    story_feed_id = mongo.IntField(required=True)
    story_guid = mongo.StringField()
    story_permalink = mongo.StringField(unique=True, required=True)
    story_title = mongo.StringField(max_length=1024, required=True)
    story_author_name = mongo.StringField(default="")
    story_date = mongo.DateTimeField()
    story_content_z = mongo.BinaryField()
    original_text_z = mongo.BinaryField()
    story_tags = mongo.ListField(mongo.StringField(max_length=250))
    image_urls = mongo.ListField(mongo.StringField(max_length=1024))

    # Sourcing & publisher metadata
    source = mongo.StringField(choices=["flaneur", "newsblur", "backlink"], default="flaneur")
    external_id = mongo.StringField()
    site_domain = mongo.StringField(default="")
    site_name = mongo.StringField(default="")
    discovered_feed_url = mongo.StringField()
    inbound_links = mongo.IntField(default=0)

    # Reading & LLM enrichment metadata (body text is never rewritten)
    word_count = mongo.IntField(default=0)
    reading_minutes = mongo.IntField(default=1)
    opening_chars = mongo.IntField(default=0)
    hook = mongo.StringField(default="")
    theme = mongo.StringField(default="society")
    subtopics = mongo.ListField(mongo.StringField(max_length=120))
    style_tags = mongo.ListField(mongo.StringField(max_length=64))
    evergreen_score = mongo.FloatField(default=0.7)
    junk_score = mongo.FloatField(default=0.0)

    # Popularity & ranking signals
    saves_count = mongo.IntField(default=0)
    flaneur_saves = mongo.IntField(default=0)
    newsblur_saves = mongo.IntField(default=0)
    topic_id = mongo.IntField(default=0)
    region_id = mongo.IntField(default=0)
    cluster_id = mongo.IntField(default=0)
    taste_z = mongo.StringField(default="")
    content_vector = mongo.ListField(mongo.FloatField())

    # Online engagement counters for Bayesian dwell quality & ridge V(x)
    shown_count = mongo.IntField(default=0)
    liked_count = mongo.IntField(default=0)
    disliked_count = mongo.IntField(default=0)
    dwell_n = mongo.IntField(default=0)
    dwell_sum = mongo.FloatField(default=0.0)
    prior_score = mongo.FloatField(default=0.08)

    # Pipeline lifecycle
    fetch_status = mongo.StringField(
        choices=["pending", "fetched", "failed", "blocked", "non_article"], default="pending"
    )
    fetch_attempts = mongo.IntField(default=0)
    fetch_retry_after = mongo.DateTimeField()
    content_sanitized = mongo.BooleanField(default=False)
    tagging_batch_id = mongo.StringField()
    tagging_claimed_at = mongo.DateTimeField()
    tagged_at = mongo.DateTimeField()
    embedded_at = mongo.DateTimeField()
    indexed_at = mongo.DateTimeField()
    is_active = mongo.BooleanField(default=True)
    created_at = mongo.DateTimeField(default=datetime.datetime.utcnow)
    updated_at = mongo.DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        "collection": "timeless_stories",
        "indexes": [
            "story_hash",
            "story_permalink",
            {"fields": ["external_id"], "sparse": True},
            ("is_active", "-saves_count", "-evergreen_score"),
            ("story_feed_id", "is_active", "-saves_count", "-story_date"),
            ("is_active", "theme", "-saves_count"),
            ("is_active", "style_tags", "-saves_count"),
            ("is_active", "reading_minutes", "-saves_count"),
            ("is_active", "indexed_at"),
            "site_domain",
            "fetch_status",
            "tagged_at",
            "embedded_at",
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    @property
    def story_content(self):
        if not self.story_content_z:
            return ""
        try:
            return smart_str(zlib.decompress(self.story_content_z))
        except zlib.error:
            return ""

    @story_content.setter
    def story_content(self, value):
        self.content_sanitized = False
        if value:
            self.story_content_z = zlib.compress(smart_bytes(value))
        else:
            self.story_content_z = None

    def set_sanitized_content(self, html, already_sanitized=False):
        """Store sanitized article HTML and mark it clean so read projections avoid re-parsing."""
        cleaned = html if already_sanitized else sanitize_article_html(html)
        if cleaned:
            self.story_content_z = zlib.compress(smart_bytes(cleaned))
        else:
            self.story_content_z = None
        self.content_sanitized = True

    def sync_derived_fields(self):
        """Recompute combined story_tags, saves_count, region_id, topic_id, and active flag."""
        norm_theme = normalize_theme(self.theme) or "society"
        self.theme = norm_theme
        self.region_id = theme_region_id(norm_theme)
        self.style_tags = normalize_style_tags(self.style_tags)
        self.subtopics = [str(s).strip() for s in (self.subtopics or []) if str(s).strip()][:5]
        self.topic_id = topic_id_for_subtopics(self.subtopics, norm_theme)
        self.saves_count = max(0, int(self.flaneur_saves or 0)) + max(0, int(self.newsblur_saves or 0))
        if self.word_count:
            self.reading_minutes = estimate_reading_minutes(self.word_count)
        theme_label = THEME_BY_SLUG[norm_theme]["name"]
        combined_tags = []
        seen = set()
        for tag in [theme_label] + list(self.subtopics) + list(self.style_tags):
            key = tag.lower()
            if key not in seen:
                seen.add(key)
                combined_tags.append(tag)
        self.story_tags = combined_tags[:10]
        self.is_active = bool(
            self.fetch_status == "fetched"
            and self.story_content_z
            and (self.evergreen_score is None or self.evergreen_score >= MIN_EVERGREEN_SCORE)
            and (self.junk_score is None or self.junk_score <= MAX_JUNK_SCORE)
        )
        self.updated_at = datetime.datetime.utcnow()

    def as_mstory(self):
        """Return an unsaved MStory projection so save/share/Ask AI/Briefing work unchanged."""
        from apps.rss_feeds.models import MStory

        story_guid = self.story_guid or self.story_permalink
        safe_images = [u for u in (sanitize_image_url(img) for img in (self.image_urls or [])) if u]
        if self.content_sanitized:
            safe_content_z = self.story_content_z
        else:
            safe_html = sanitize_article_html(self.story_content)
            safe_content_z = zlib.compress(smart_bytes(safe_html)) if safe_html else None
        story = MStory(
            story_feed_id=self.story_feed_id,
            story_date=self.story_date or self.created_at or datetime.datetime.utcnow(),
            story_title=sanitize_plain_text(self.story_title) or self.site_domain or "",
            story_content_z=safe_content_z,
            original_text_z=self.original_text_z,
            story_content_type="html",
            story_author_name=sanitize_plain_text(
                self.story_author_name or self.site_name or self.site_domain
            ),
            story_permalink=canonicalize_url(self.story_permalink) or self.story_permalink,
            story_guid=story_guid,
            story_hash=self.story_hash,
            story_tags=list(self.story_tags or []),
            image_urls=safe_images,
        )
        # apps/timeless/models.py: Mark synthetic projection so MStory.save() and fetch_original_text()
        # never persist it into the polled feed's Mongo stories collection.
        story._timeless_projection = True
        return story

    def to_ranker_dict(self):
        """Lightweight metadata dict consumed by apps/timeless/ranker.py and web pool reranking."""
        return {
            "id": self.story_hash,
            "story_hash": self.story_hash,
            "title": self.story_title,
            "site": self.site_domain,
            "theme": self.theme,
            "subtopics": list(self.subtopics or []),
            "style_tags": list(self.style_tags or []),
            "minutes": int(self.reading_minutes or 1),
            "chars": int(self.opening_chars or 600),
            "saves": int(self.saves_count or 0),
            "topic": int(self.topic_id or 0),
            "region": int(self.region_id or 0),
            "cluster": int(self.cluster_id or self.topic_id or 0),
            "z": self.taste_z or "",
            "junk": float(self.junk_score or 0.0),
            "evergreen": float(self.evergreen_score or 0.7),
            "prior": float(self.prior_score or 0.08),
            "shown": int(self.shown_count or 0),
            "liked": int(self.liked_count or 0),
            "dwell_n": int(self.dwell_n or 0),
            "dwell_sum": float(self.dwell_sum or 0.0),
        }

    def format_story_dict(self):
        """Format into NewsBlur's standard Feed.format_story dict plus `timeless` metadata."""
        from apps.rss_feeds.models import Feed

        story = Feed.format_story(self.as_mstory())
        theme_info = THEME_BY_SLUG.get(self.theme) or THEME_BY_SLUG["society"]
        story["timeless"] = {
            "theme": self.theme,
            "theme_name": theme_info["name"],
            "subtopics": list(self.subtopics or []),
            "style_tags": list(self.style_tags or []),
            "hook": self.hook or "",
            "reading_minutes": int(self.reading_minutes or 1),
            "word_count": int(self.word_count or 0),
            "opening_chars": int(self.opening_chars or 600),
            "saves_count": int(self.saves_count or 0),
            "site_domain": self.site_domain or "",
            "site_name": self.site_name or self.site_domain or "",
            "discovered_feed_url": self.discovered_feed_url or "",
            "evergreen_score": round(float(self.evergreen_score or 0.7), 3),
            "topic_id": int(self.topic_id or 0),
            "region_id": int(self.region_id or 0),
            "cluster_id": int(self.cluster_id or self.topic_id or 0),
            "taste_z": self.taste_z or "",
            "source": self.source or "flaneur",
        }
        return story

    def save(self, *args, **kwargs):
        result = super().save(*args, **kwargs)
        if self.story_feed_id:
            self.register_timeless_feed_id(self.story_feed_id)
        return result

    @classmethod
    def register_timeless_feed_id(cls, feed_id):
        """Unconditionally record `feed_id` in the Redis Timeless feed-ID set (without __warm__)."""
        if not feed_id:
            return
        try:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            # apps/timeless/models.py: Always SADD the feed ID without setting __warm__ so a
            # cold key is still rebuilt in full, and a concurrent save during rebuild is
            # preserved by Redis set union rather than lost until the next expiry.
            r.sadd(TIMELESS_FEED_IDS_CACHE_KEY, str(feed_id))
        except Exception as exc:
            logging.debug(f" ***> Timeless feed-ID cache update failed ({feed_id}): {exc}")

    @classmethod
    def filter_hashes_in_timeless_feeds(cls, story_hashes):
        """Return only hashes whose feed ID carries at least one Timeless story (Redis-cached)."""
        if not story_hashes:
            return []
        from apps.rss_feeds.models import MStory

        parsed = []
        distinct_fids = []
        seen_fids = set()
        for h in story_hashes:
            fid, _ = MStory.split_story_hash(h)
            if fid is None:
                continue
            fid_str = str(fid)
            parsed.append((h, fid_str))
            if fid_str not in seen_fids:
                seen_fids.add(fid_str)
                distinct_fids.append(fid_str)
        if not distinct_fids:
            return []

        try:
            r_read = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            pipe = r_read.pipeline()
            pipe.sismember(TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_FEED_IDS_WARM_SENTINEL)
            for fid_str in distinct_fids:
                pipe.sismember(TIMELESS_FEED_IDS_CACHE_KEY, fid_str)
            flags = pipe.execute()

            if flags[0]:
                matching_fids = {fid for fid, hit in zip(distinct_fids, flags[1:]) if hit}
                return [h for h, fid_str in parsed if fid_str in matching_fids]

            # apps/timeless/models.py: Single-flight lock prevents hourly/cold distinct() bursts
            # across concurrent web workers; non-winners fall back to the covered $in lookup.
            lock_token = uuid.uuid4().hex
            if not r_read.set(TIMELESS_FEED_IDS_LOCK_KEY, lock_token, nx=True, ex=TIMELESS_FEED_IDS_LOCK_TTL):
                return list(story_hashes)
            try:
                all_fids = [
                    str(fid) for fid in cls._get_collection().distinct("story_feed_id") if fid is not None
                ]
                warm_pipe = r_read.pipeline()
                warm_pipe.sadd(TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_FEED_IDS_WARM_SENTINEL)
                for start in range(0, len(all_fids), 500):
                    warm_pipe.sadd(TIMELESS_FEED_IDS_CACHE_KEY, *all_fids[start : start + 500])
                warm_pipe.expire(TIMELESS_FEED_IDS_CACHE_KEY, TIMELESS_FEED_IDS_CACHE_TTL)
                for fid_str in distinct_fids:
                    warm_pipe.sismember(TIMELESS_FEED_IDS_CACHE_KEY, fid_str)
                warm_results = warm_pipe.execute()
                hit_flags = warm_results[-len(distinct_fids) :]
                matching_fids = {fid for fid, hit in zip(distinct_fids, hit_flags) if hit}
                return [h for h, fid_str in parsed if fid_str in matching_fids]
            finally:
                try:
                    # Only release the lock if we still own it (token matches), never deleting
                    # a lock acquired by a later worker after TTL expiry.
                    r_read.eval(
                        "if redis.call('GET', KEYS[1]) == ARGV[1] then "
                        "return redis.call('DEL', KEYS[1]) else return 0 end",
                        1,
                        TIMELESS_FEED_IDS_LOCK_KEY,
                        lock_token,
                    )
                except Exception:
                    pass
        except Exception as exc:
            logging.debug(f" ***> Timeless feed-ID cache lookup failed: {exc}")
            return list(story_hashes)

    @classmethod
    def invalidate_theme_counts_cache(cls):
        """Clear cached sidebar theme & format counts after corpus ingestion or tagging."""
        try:
            r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
            r.delete(THEME_COUNTS_CACHE_KEY)
        except Exception:
            pass

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """Migrate Timeless stories, search docs, and profile hash references on feed merge."""
        from apps.rss_feeds.models import MStory, renew_merge_feeds_locks
        from apps.timeless.search import SearchTimelessStory

        dup_stories = list(cls.objects(story_feed_id=duplicate_feed_id))
        if not dup_stories:
            return 0

        logging.info(
            " ---> Switching %s Timeless stories from feed %s to %s"
            % (len(dup_stories), duplicate_feed_id, original_feed_id)
        )
        plan = []
        hash_map = {}
        domains = set()
        for story in dup_stories:
            old_hash = story.story_hash
            guid = story.story_guid or story.story_permalink
            new_hash = MStory.feed_guid_hash_unsaved(original_feed_id, guid)
            if story.site_domain:
                domains.add(story.site_domain)
            plan.append((story, old_hash, new_hash))
            if new_hash != old_hash:
                hash_map[old_hash] = new_hash

        # apps/timeless/models.py: Remap matching profiles and sync Redis read state BEFORE
        # moving any MTimelessStory off duplicate_feed_id, so a Mongo error or lost merge lease
        # leaves every row queryable on duplicate_feed_id for a clean retry of switch_feed().
        sync_uids = set()
        if hash_map:
            _, sync_uids = MTimelessUserProfile.remap_story_hashes(
                hash_map,
                original_feed_id=original_feed_id,
                queue_sweep=False,
                return_sync_user_ids=True,
                renew_locks=True,
            )
            renew_merge_feeds_locks()

        now = datetime.datetime.utcnow()
        moved_hash_map = {}
        sweep_queued = False
        try:
            for story, old_hash, new_hash in plan:
                renew_merge_feeds_locks()
                if new_hash == old_hash:
                    story.story_feed_id = original_feed_id
                    story.updated_at = now
                    story.save()
                    continue

                existing = cls.objects(story_hash=new_hash).first()
                was_indexed = bool(story.indexed_at)
                was_active = bool(story.is_active)
                if existing and existing.pk != story.pk:
                    # Survivor already holds an essay with this feed+guid identity; drop duplicate.
                    story.delete()
                    moved_hash_map[old_hash] = new_hash
                    if was_active:
                        cls.invalidate_theme_counts_cache()
                    if was_indexed:
                        try:
                            SearchTimelessStory.delete_story(old_hash)
                        except Exception as exc:
                            logging.debug(
                                f" ***> Timeless ES delete failed on feed merge ({old_hash}): {exc}"
                            )
                    continue

                story.story_feed_id = original_feed_id
                story.story_hash = new_hash
                story.tagging_batch_id = None
                story.tagging_claimed_at = None
                story.updated_at = now
                try:
                    story.save()
                except mongo.NotUniqueError:
                    story.delete()
                    moved_hash_map[old_hash] = new_hash
                    if was_active:
                        cls.invalidate_theme_counts_cache()
                    if was_indexed:
                        try:
                            SearchTimelessStory.delete_story(old_hash)
                        except Exception as exc:
                            logging.debug(
                                f" ***> Timeless ES delete failed on feed merge collision ({old_hash}): {exc}"
                            )
                    continue
                moved_hash_map[old_hash] = new_hash

                if was_indexed:
                    try:
                        SearchTimelessStory.delete_story(old_hash)
                        if story.is_active:
                            if SearchTimelessStory.index_story(story):
                                story.indexed_at = datetime.datetime.utcnow()
                                story.save()
                            else:
                                story.indexed_at = None
                                story.save()
                        else:
                            story.indexed_at = None
                            story.save()
                    except Exception as exc:
                        logging.debug(
                            f" ***> Timeless ES reindex failed on feed merge ({old_hash}->{new_hash}): {exc}"
                        )
                        story.indexed_at = None
                        story.save()

            if moved_hash_map:
                MTimelessUserProfile.queue_redis_read_hash_sweep(moved_hash_map, original_feed_id, sync_uids)
                sweep_queued = True
            cls.register_timeless_feed_id(original_feed_id)
        finally:
            if moved_hash_map and not sweep_queued:
                MTimelessUserProfile.queue_redis_read_hash_sweep(moved_hash_map, original_feed_id, sync_uids)
                cls.register_timeless_feed_id(original_feed_id)

        if domains:
            try:
                r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
                for domain in domains:
                    r_stats.delete(f"{DOMAIN_FEED_CACHE_PREFIX}{domain}")
            except Exception:
                pass

        return len(dup_stories)

    @classmethod
    def switch_story_guid(
        cls,
        feed_id,
        old_hash,
        new_hash,
        new_story_guid,
        story=None,
        remap_profiles=True,
        exclude_user_ids=None,
    ):
        """Remap an adopted Timeless story, its ES doc, and user read/profile state on RSS GUID change."""
        if not feed_id or not old_hash or not new_hash:
            return False

        from redis.exceptions import LockError

        from apps.rss_feeds.models import renew_merge_feeds_locks
        from apps.timeless.search import SearchTimelessStory

        if story is None:
            story = cls.objects(story_hash=old_hash).first()
        if not story:
            return False

        now = datetime.datetime.utcnow()
        if new_hash == old_hash:
            if new_story_guid and story.story_guid != new_story_guid:
                story.story_guid = new_story_guid
                story.updated_at = now
                story.save()
            return True

        sync_user_ids = set(exclude_user_ids or ())
        profiles_remap_failed = False
        if remap_profiles:
            try:
                _, remapped_uids = MTimelessUserProfile.remap_story_hashes(
                    {old_hash: new_hash},
                    original_feed_id=feed_id,
                    queue_sweep=False,
                    return_sync_user_ids=True,
                )
                sync_user_ids.update(remapped_uids)
            except LockError:
                raise
            except Exception as exc:
                profiles_remap_failed = True
                logging.info(
                    f" ***> Timeless GUID profile remap failed ({feed_id}, {old_hash}->{new_hash}): {exc}"
                )
            renew_merge_feeds_locks()

        guid_sweep_dedupe_key = (
            f"TLsweep:guid:retry:{old_hash}:{new_hash}"
            if profiles_remap_failed
            else f"TLsweep:guid:{old_hash}:{new_hash}"
        )
        was_indexed = bool(story.indexed_at)
        was_active = bool(story.is_active)
        existing = cls.objects(story_hash=new_hash).first()
        if existing and existing.pk != story.pk:
            story.delete()
            if was_active:
                cls.invalidate_theme_counts_cache()
            if was_indexed:
                try:
                    SearchTimelessStory.delete_story(old_hash)
                except Exception as exc:
                    logging.debug(f" ***> Timeless ES delete failed on GUID change ({old_hash}): {exc}")
            MTimelessUserProfile.queue_redis_read_hash_sweep(
                {old_hash: new_hash},
                feed_id,
                sync_user_ids,
                include_all_profiles=profiles_remap_failed,
                remap_profiles=profiles_remap_failed,
                dedupe_key=guid_sweep_dedupe_key,
            )
            return True

        story.story_guid = new_story_guid or story.story_guid
        story.story_hash = new_hash
        story.tagging_batch_id = None
        story.tagging_claimed_at = None
        story.updated_at = now
        try:
            story.save()
        except mongo.NotUniqueError:
            story.delete()
            if was_active:
                cls.invalidate_theme_counts_cache()
            if was_indexed:
                try:
                    SearchTimelessStory.delete_story(old_hash)
                except Exception as exc:
                    logging.debug(f" ***> Timeless ES delete failed on GUID collision ({old_hash}): {exc}")
            MTimelessUserProfile.queue_redis_read_hash_sweep(
                {old_hash: new_hash},
                feed_id,
                sync_user_ids,
                include_all_profiles=profiles_remap_failed,
                remap_profiles=profiles_remap_failed,
                dedupe_key=guid_sweep_dedupe_key,
            )
            return True

        if was_indexed:
            try:
                SearchTimelessStory.delete_story(old_hash)
                if story.is_active and SearchTimelessStory.index_story(story):
                    story.indexed_at = datetime.datetime.utcnow()
                else:
                    story.indexed_at = None
                story.save()
            except Exception as exc:
                logging.debug(
                    f" ***> Timeless ES reindex failed on GUID change ({old_hash}->{new_hash}): {exc}"
                )
                story.indexed_at = None
                story.save()

        MTimelessUserProfile.queue_redis_read_hash_sweep(
            {old_hash: new_hash},
            feed_id,
            sync_user_ids,
            include_all_profiles=profiles_remap_failed,
            remap_profiles=profiles_remap_failed,
            dedupe_key=guid_sweep_dedupe_key,
        )
        return True

    @classmethod
    def get_theme_counts(cls, force_refresh=False):
        """Return sidebar theme and format shortcut counts for active stories (cached in Redis)."""
        r = None
        if not force_refresh:
            try:
                r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
                cached = r.get(THEME_COUNTS_CACHE_KEY)
                if cached:
                    return json.loads(cached.decode("utf-8") if isinstance(cached, bytes) else cached)
            except Exception:
                r = None

        theme_counts = {}
        pipeline = [
            {"$match": {"is_active": True}},
            {"$group": {"_id": "$theme", "count": {"$sum": 1}}},
        ]
        for row in cls._get_collection().aggregate(pipeline):
            if row["_id"]:
                theme_counts[row["_id"]] = int(row["count"])

        total = sum(theme_counts.values())

        themes_out = []
        for t in THEMES:
            themes_out.append(
                {
                    "slug": t["slug"],
                    "name": t["name"],
                    "description": t["description"],
                    "count": theme_counts.get(t["slug"], 0),
                    "kind": "theme",
                }
            )

        formats_out = []
        for f in FORMAT_SHORTCUTS:
            query = cls.format_shortcut_mongo_filter(f["slug"])
            query["is_active"] = True
            count = cls._get_collection().count_documents(query)
            formats_out.append(
                {
                    "slug": f["slug"],
                    "name": f["name"],
                    "description": f["description"],
                    "count": int(count),
                    "kind": "format",
                }
            )

        payload = {"total": total, "themes": themes_out, "formats": formats_out}
        try:
            r = r or redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
            r.setex(THEME_COUNTS_CACHE_KEY, THEME_COUNTS_CACHE_TTL, json.dumps(payload))
        except Exception:
            pass
        return payload

    @classmethod
    def format_shortcut_mongo_filter(cls, slug):
        spec = FORMAT_BY_SLUG.get(slug)
        if not spec:
            return {}
        if slug == "deep-dives":
            return {
                "$or": [{"style_tags": {"$in": ["Deep Dive", "Research"]}}, {"reading_minutes": {"$gte": 12}}]
            }
        if slug == "personal-essays":
            return {"style_tags": {"$in": ["Personal Essay", "Firsthand"]}}
        if slug == "short-reads":
            return {"reading_minutes": {"$lte": 5}}
        return {}

    @classmethod
    def get_briefing_story_hashes(
        cls, offset=0, limit=12, order="newest", read_filter="unread", user_id=None
    ):
        """Fetcher matching RTrendingStory's signature for apps/briefing/scoring.py."""
        batch_size = max((offset + limit) * 4, 64)
        hashes = []
        skipped = 0
        cursor_skip = 0
        max_batches = 6

        for _ in range(max_batches):
            batch = [
                story.story_hash
                for story in cls.objects(is_active=True)
                .order_by("-saves_count", "-evergreen_score")
                .only("story_hash")
                .skip(cursor_skip)
                .limit(batch_size)
            ]
            if not batch:
                break
            cursor_skip += len(batch)
            filtered = (
                filter_unread_story_hashes(user_id, batch) if (read_filter == "unread" and user_id) else batch
            )
            for story_hash in filtered:
                if skipped < offset:
                    skipped += 1
                    continue
                hashes.append(story_hash)
                if len(hashes) >= limit:
                    return hashes
            if len(batch) < batch_size:
                break
        return hashes


class TimelessSweepRetryError(Exception):
    """Structured transient failure from sweep_redis_read_hashes_after_merge for targeted Celery retry."""

    def __init__(self, cause, retry_all_profiles=False, retry_remap=False):
        super().__init__(str(cause))
        self.cause = cause
        self.retry_all_profiles = bool(retry_all_profiles)
        self.retry_remap = bool(retry_remap)


class MTimelessUserProfile(mongo.Document):
    """Per-user adaptive taste vector, theme boosts/mutes, votes, and session trace."""

    user_id = mongo.IntField(unique=True, required=True)
    taste_z = mongo.StringField(default="")
    boosted_themes = mongo.ListField(mongo.StringField(max_length=80))
    muted_themes = mongo.ListField(mongo.StringField(max_length=80))
    custom_interests = mongo.ListField(mongo.StringField(max_length=80))
    interest_vectors = mongo.DictField()
    muted_vectors = mongo.DictField()
    recent_trace = mongo.ListField(mongo.DictField())
    votes = mongo.DictField()
    voted_hashes = mongo.ListField(mongo.StringField(max_length=64))
    seen_hashes = mongo.ListField(mongo.StringField(max_length=64))
    updated_at = mongo.DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        "collection": "timeless_user_profiles",
        "indexes": ["user_id", "seen_hashes", "voted_hashes", "recent_trace.story_hash"],
        "allow_inheritance": False,
        "strict": False,
    }

    @classmethod
    def get_or_create(cls, user_id):
        if not user_id:
            return None
        profile = cls.objects(user_id=user_id).first()
        if not profile:
            from pymongo.errors import DuplicateKeyError

            profile = cls(user_id=user_id)
            try:
                profile.save()
            except (mongo.errors.NotUniqueError, DuplicateKeyError):
                profile = cls.objects(user_id=user_id).first()
        return profile

    def record_trace_event(self, event):
        trace = list(self.recent_trace or [])
        trace.append(event)
        self.recent_trace = trace[-MAX_TRACE_LENGTH:]

    def mark_seen(self, story_hashes):
        seen = list(self.seen_hashes or [])
        seen_set = set(seen)
        for h in story_hashes:
            if h and h not in seen_set:
                seen.append(h)
                seen_set.add(h)
        self.seen_hashes = seen[-MAX_SEEN_HASHES:]

    @classmethod
    def _remap_profile_doc_atomic(cls, coll, profile_id, hash_map, max_retries=8):
        """Remap hash references on one profile using snapshot CAS so concurrent votes/telemetry survive."""
        projection = {"votes": 1, "voted_hashes": 1, "seen_hashes": 1, "recent_trace": 1}
        for _ in range(max_retries):
            doc = coll.find_one({"_id": profile_id}, projection)
            if not doc:
                return False

            set_fields = {}
            match_filter = {"_id": profile_id}

            orig_votes = doc.get("votes")
            votes_changed = False
            if orig_votes:
                new_votes = dict(orig_votes)
                for old_h, new_h in hash_map.items():
                    if old_h in new_votes:
                        val = new_votes.pop(old_h)
                        if new_h not in new_votes:
                            new_votes[new_h] = val
                        votes_changed = True
                if votes_changed:
                    match_filter["votes"] = orig_votes
                    set_fields["votes"] = new_votes
                    if "voted_hashes" in doc:
                        match_filter["voted_hashes"] = doc["voted_hashes"]
                    else:
                        match_filter["voted_hashes"] = {"$exists": False}
                    set_fields["voted_hashes"] = list(new_votes.keys())

            if not votes_changed and doc.get("voted_hashes"):
                orig_voted = doc["voted_hashes"]
                remapped_voted = list(dict.fromkeys(hash_map.get(h, h) for h in orig_voted))
                if remapped_voted != list(orig_voted):
                    match_filter["voted_hashes"] = orig_voted
                    set_fields["voted_hashes"] = remapped_voted

            orig_seen = doc.get("seen_hashes")
            if orig_seen:
                remapped_seen = []
                seen_set = set()
                seen_changed = False
                for h in orig_seen:
                    mapped = hash_map.get(h, h)
                    if mapped != h:
                        seen_changed = True
                    if mapped not in seen_set:
                        remapped_seen.append(mapped)
                        seen_set.add(mapped)
                if seen_changed:
                    match_filter["seen_hashes"] = orig_seen
                    set_fields["seen_hashes"] = remapped_seen[-MAX_SEEN_HASHES:]

            orig_trace = doc.get("recent_trace")
            if orig_trace:
                trace_changed = False
                new_trace = []
                for ev in orig_trace:
                    if isinstance(ev, dict):
                        ev_copy = None
                        if ev.get("story_hash") in hash_map:
                            ev_copy = dict(ev)
                            ev_copy["story_hash"] = hash_map[ev["story_hash"]]
                        if ev.get("id") in hash_map:
                            ev_copy = dict(ev_copy or ev)
                            ev_copy["id"] = hash_map[ev["id"]]
                        if ev_copy is not None:
                            ev = ev_copy
                            trace_changed = True
                    new_trace.append(ev)
                if trace_changed:
                    match_filter["recent_trace"] = orig_trace
                    set_fields["recent_trace"] = new_trace

            if not set_fields:
                return False

            set_fields["updated_at"] = datetime.datetime.utcnow()
            res = coll.update_one(match_filter, {"$set": set_fields})
            if res.matched_count:
                return True

        logging.debug(
            f" ***> Timeless remap_story_hashes CAS exhausted after {max_retries} attempts for profile {profile_id}"
        )
        return False

    @classmethod
    def record_hash_redirects(cls, hash_map, r=None):
        """Record old_hash -> new_hash redirects so out-of-order sweeps resolve chained migrations."""
        if not hash_map:
            return
        pairs = [(old_h, new_h) for old_h, new_h in hash_map.items() if old_h and new_h and old_h != new_h]
        if not pairs:
            return
        try:
            if r is None:
                r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            old_keys_set = {old_h for old_h, _ in pairs}
            # Only clear an existing redirect on new_h if it cycles back to old_h (e.g. A->B
            # followed by B->A); never wipe a forward chain (e.g. concurrent B->C) on new_h.
            targets_to_old = {}
            for old_h, new_h in pairs:
                if new_h not in old_keys_set:
                    targets_to_old.setdefault(new_h, set()).add(old_h)
            clear_targets = []
            if targets_to_old:
                existing_target_terminals = cls.resolve_terminal_hash_map({t: t for t in targets_to_old}, r=r)
                for target_h, sources in targets_to_old.items():
                    if existing_target_terminals.get(target_h) in sources:
                        clear_targets.append(target_h)
            for start in range(0, len(pairs), 500):
                chunk = pairs[start : start + 500]
                pipe = r.pipeline()
                for old_h, new_h in chunk:
                    pipe.set(f"{TIMELESS_HASH_REDIRECT_PREFIX}{old_h}", new_h, ex=TIMELESS_HASH_REDIRECT_TTL)
                pipe.execute()
            for start in range(0, len(clear_targets), 500):
                chunk = clear_targets[start : start + 500]
                r.delete(*[f"{TIMELESS_HASH_REDIRECT_PREFIX}{h}" for h in chunk])
        except Exception as exc:
            logging.debug(f" ***> Timeless hash redirect recording failed: {exc}")

    @classmethod
    def resolve_terminal_hash_map(cls, hash_map, r=None, max_hops=16):
        """Follow TLRS:remap:<hash> redirects so delayed sweeps never write obsolete intermediate hashes."""
        if not hash_map:
            return {}
        resolved = dict(hash_map)
        try:
            if r is None:
                r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            # Track visited destinations per source key (excluding the source key itself so a
            # flip-back chain A->B->A resolves back to A and is skipped as a no-op).
            visited = {old_h: {new_h} for old_h, new_h in resolved.items() if new_h}
            active_keys = [k for k, v in resolved.items() if v]
            for _ in range(max_hops):
                if not active_keys:
                    break
                unique_targets = list(dict.fromkeys(resolved[k] for k in active_keys if resolved.get(k)))
                if not unique_targets:
                    break
                next_by_target = {}
                for start in range(0, len(unique_targets), 500):
                    chunk = unique_targets[start : start + 500]
                    raw_vals = r.mget([f"{TIMELESS_HASH_REDIRECT_PREFIX}{h}" for h in chunk])
                    for src_h, raw_v in zip(chunk, raw_vals):
                        if raw_v:
                            nxt = raw_v.decode("utf-8") if isinstance(raw_v, bytes) else str(raw_v)
                            if nxt and nxt != src_h:
                                next_by_target[src_h] = nxt
                if not next_by_target:
                    break
                next_active = []
                for k in active_keys:
                    cur = resolved[k]
                    nxt = next_by_target.get(cur)
                    if nxt and nxt not in visited[k]:
                        visited[k].add(nxt)
                        resolved[k] = nxt
                        next_active.append(k)
                active_keys = next_active
        except Exception as exc:
            logging.debug(f" ***> Timeless hash redirect resolution failed: {exc}")
        return resolved

    @classmethod
    def queue_redis_read_hash_sweep(
        cls,
        hash_map,
        original_feed_id,
        exclude_user_ids=None,
        include_all_profiles=True,
        remap_profiles=False,
        retry_saved_shared=False,
        dedupe_key=None,
        dedupe_ttl=3600,
    ):
        """Dispatch the post-merge / post-GUID-change Celery sweep for residual Redis read keys."""
        if not hash_map or original_feed_id is None:
            return False
        from apps.timeless.tasks import MigrateTimelessMergeReadState

        # apps/timeless/models.py: Record redirects before dedupe or dispatch so any delayed
        # earlier sweep (A->B) running after a subsequent migration (B->C) resolves directly to C.
        cls.record_hash_redirects(hash_map)

        r_dedupe = None
        dedupe_claimed = False
        if dedupe_key:
            try:
                r_dedupe = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
                if not r_dedupe.set(dedupe_key, 1, nx=True, ex=dedupe_ttl):
                    return False
                dedupe_claimed = True
            except Exception as exc:
                logging.debug(f" ***> Timeless sweep dedupe check failed ({dedupe_key}): {exc}")

        try:
            task_kwargs = {
                "hash_map": hash_map,
                "original_feed_id": original_feed_id,
                "exclude_user_ids": sorted(exclude_user_ids or ()),
                "include_all_profiles": bool(include_all_profiles),
            }
            if remap_profiles:
                task_kwargs["remap_profiles"] = True
            if retry_saved_shared:
                task_kwargs["retry_saved_shared"] = True
            MigrateTimelessMergeReadState.apply_async(kwargs=task_kwargs)
            return True
        except Exception as exc:
            if dedupe_claimed and r_dedupe is not None:
                try:
                    r_dedupe.delete(dedupe_key)
                except Exception:
                    pass
            logging.info(
                f" ***> Timeless async Redis read-state sweep dispatch failed ({original_feed_id}): {exc}"
            )
            return False

    @classmethod
    def remap_story_hashes(
        cls,
        hash_map,
        original_feed_id=None,
        queue_sweep=True,
        return_sync_user_ids=False,
        renew_locks=True,
    ):
        """Rewrite matching profile hash references and Redis read history after a feed merge."""
        if not hash_map:
            return (0, set()) if return_sync_user_ids else 0
        from pymongo.errors import PyMongoError

        from apps.rss_feeds.models import MStarredStory, renew_merge_feeds_locks

        resolved_map = {
            old_h: new_h
            for old_h, new_h in cls.resolve_terminal_hash_map(hash_map).items()
            if old_h and new_h and old_h != new_h
        }
        if not resolved_map:
            return (0, set()) if return_sync_user_ids else 0
        hash_map = resolved_map

        old_hashes = list(hash_map.keys())
        updated_profiles = set()
        seen_profile_ids = set()
        sync_user_ids = set()
        chunk_size = 500
        coll = cls._get_collection()

        # Query only profiles referencing migrated hashes; every branch of $or is backed by a
        # multikey index (seen_hashes, voted_hashes, recent_trace.story_hash) so MongoDB uses
        # IXSCAN instead of a collection scan.
        for start in range(0, len(old_hashes), chunk_size):
            if renew_locks:
                renew_merge_feeds_locks()
            batch = old_hashes[start : start + chunk_size]
            or_clauses = [
                {"seen_hashes": {"$in": batch}},
                {"voted_hashes": {"$in": batch}},
                {"recent_trace.story_hash": {"$in": batch}},
            ]
            for idx, doc in enumerate(
                coll.find({"$or": or_clauses}, {"_id": 1, "user_id": 1}),
                1,
            ):
                if renew_locks and idx % 200 == 0:
                    renew_merge_feeds_locks()
                profile_id = doc["_id"]
                if profile_id in seen_profile_ids:
                    continue
                seen_profile_ids.add(profile_id)
                uid = doc.get("user_id")
                if uid:
                    sync_user_ids.add(uid)
                if cls._remap_profile_doc_atomic(coll, profile_id, hash_map):
                    updated_profiles.add(profile_id)

        if original_feed_id is not None:
            # Synchronously migrate Redis read state ONLY for merge-scoped users (matched profiles
            # + starred users) so merge_feeds_locked never sweeps all Timeless profiles under lock.
            new_hashes = list(set(hash_map.values()))
            try:
                starred_uids = MStarredStory.objects(story_hash__in=new_hashes).distinct("user_id")
                sync_user_ids.update(uid for uid in starred_uids if uid)
            except PyMongoError as exc:
                logging.debug(
                    f" ***> Timeless starred user lookup failed on feed merge ({original_feed_id}): {exc}"
                )
            if sync_user_ids:
                cls._migrate_redis_read_hashes(
                    sync_user_ids, hash_map, original_feed_id, renew_locks=renew_locks
                )

            # Queue a covered-index post-merge sweep outside the merge lock for any reader whose
            # old hash exists only in Redis RS:<uid> (list-view mark-read or aged-out seen_hashes).
            if queue_sweep:
                cls.queue_redis_read_hash_sweep(hash_map, original_feed_id, sync_user_ids)

        if return_sync_user_ids:
            return len(updated_profiles), sync_user_ids
        return len(updated_profiles)

    @classmethod
    def sweep_redis_read_hashes_after_merge(
        cls,
        hash_map,
        original_feed_id,
        exclude_user_ids=None,
        include_all_profiles=True,
        remap_profiles=False,
        raise_on_error=False,
    ):
        """Post-merge / post-GUID-change Celery sweep migrating residual Redis RS/TLRS/lRS keys."""
        if not hash_map or original_feed_id is None:
            return 0
        from mongoengine import OperationError
        from pymongo.errors import PyMongoError
        from redis.exceptions import LockError, RedisError

        from apps.rss_feeds.models import MStory

        resolved_hash_map = {
            old_h: new_h
            for old_h, new_h in cls.resolve_terminal_hash_map(hash_map).items()
            if old_h and new_h and old_h != new_h
        }
        swept_user_ids = set(exclude_user_ids or ())
        remap_error = None
        profile_sweep_error = None
        tlrs_sweep_error = None
        if remap_profiles and resolved_hash_map:
            try:
                _, remapped_uids = cls.remap_story_hashes(
                    resolved_hash_map,
                    original_feed_id=original_feed_id,
                    queue_sweep=False,
                    return_sync_user_ids=True,
                    renew_locks=False,
                )
                swept_user_ids.update(remapped_uids)
            except LockError:
                raise
            except Exception as exc:
                remap_error = exc
                logging.info(f" ***> Timeless async GUID profile remap failed ({original_feed_id}): {exc}")
        swept_users = 0
        chunk_limit = max(1, min(200, 2000 // max(1, len(resolved_hash_map or hash_map))))
        if include_all_profiles and resolved_hash_map:
            coll = cls._get_collection()
            batch = []
            try:
                # apps/timeless/models.py: Filter and hint on user_id with _id excluded so MongoDB
                # executes a covered IXSCAN (totalDocsExamined: 0) instead of a full COLLSCAN.
                cls.ensure_indexes()
                cursor = (
                    coll.find({"user_id": {"$gt": 0}}, {"user_id": 1, "_id": 0})
                    .hint([("user_id", 1)])
                    .batch_size(500)
                )
                for doc in cursor:
                    uid = doc.get("user_id")
                    if not uid or uid in swept_user_ids:
                        continue
                    swept_user_ids.add(uid)
                    batch.append(uid)
                    if len(batch) >= chunk_limit:
                        cls._migrate_redis_read_hashes(
                            batch, resolved_hash_map, original_feed_id, renew_locks=False
                        )
                        swept_users += len(batch)
                        batch = []
                if batch:
                    cls._migrate_redis_read_hashes(
                        batch, resolved_hash_map, original_feed_id, renew_locks=False
                    )
                    swept_users += len(batch)
            except (PyMongoError, OperationError, RedisError) as exc:
                profile_sweep_error = exc
                logging.info(f" ***> Timeless post-merge Redis sweep failed ({original_feed_id}): {exc}")

        # apps/timeless/models.py: Also sweep profile-less durable-read owners registered per
        # source feed (`TLRS:feed_users:<source_feed_id>`), keeping work bounded to readers of
        # the merged duplicate feed(s) rather than every Timeless reader globally.
        source_feed_ids = set()
        for old_h in hash_map.keys():
            fid, _ = MStory.split_story_hash(old_h)
            if fid:
                try:
                    source_feed_ids.add(int(fid))
                except (TypeError, ValueError):
                    continue
        terminal_feed_ids = {int(original_feed_id)}
        for new_h in resolved_hash_map.values():
            fid, _ = MStory.split_story_hash(new_h)
            if fid:
                try:
                    terminal_feed_ids.add(int(fid))
                except (TypeError, ValueError):
                    continue

        if source_feed_ids:
            try:
                r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
                for src_fid in sorted(source_feed_ids):
                    src_key = f"{TIMELESS_READ_FEED_USERS_PREFIX}{src_fid}"
                    if resolved_hash_map:
                        tlrs_batch = []
                        for raw_uid in r_story.sscan_iter(src_key, count=500):
                            uid_str = raw_uid.decode("utf-8") if isinstance(raw_uid, bytes) else str(raw_uid)
                            try:
                                uid = int(uid_str)
                            except (TypeError, ValueError):
                                continue
                            if uid <= 0 or uid in swept_user_ids:
                                continue
                            swept_user_ids.add(uid)
                            tlrs_batch.append(uid)
                            if len(tlrs_batch) >= chunk_limit:
                                cls._migrate_redis_read_hashes(
                                    tlrs_batch, resolved_hash_map, original_feed_id, renew_locks=False
                                )
                                swept_users += len(tlrs_batch)
                                tlrs_batch = []
                        if tlrs_batch:
                            cls._migrate_redis_read_hashes(
                                tlrs_batch, resolved_hash_map, original_feed_id, renew_locks=False
                            )
                            swept_users += len(tlrs_batch)
                    if src_fid not in terminal_feed_ids:
                        # Remove obsolete source-feed registry once no Timeless stories remain on it.
                        if MTimelessStory.objects(story_feed_id=src_fid).only("story_hash").first() is None:
                            r_story.delete(src_key)
            except Exception as exc:
                tlrs_sweep_error = exc
                logging.info(
                    f" ***> Timeless post-merge TLRS:feed_users sweep failed ({original_feed_id}): {exc}"
                )

        if raise_on_error:
            transient_types = (PyMongoError, OperationError, RedisError)
            errors = [e for e in (remap_error, profile_sweep_error, tlrs_sweep_error) if e is not None]
            transient = [e for e in errors if isinstance(e, transient_types)]
            first_error = (transient or errors or [None])[0]
            if first_error is not None:
                raise TimelessSweepRetryError(
                    cause=first_error,
                    retry_all_profiles=bool(
                        include_all_profiles and isinstance(profile_sweep_error, transient_types)
                    ),
                    retry_remap=bool(remap_profiles and isinstance(remap_error, transient_types)),
                )

        return swept_users

    @classmethod
    def _migrate_redis_read_hashes(
        cls, user_ids, hash_map, original_feed_id, renew_locks=True, _follow_depth=0
    ):
        """Migrate RS:<uid>, RS:<uid>:<feed>, TLRS:<uid>, and lRS:<uid> to terminal migrated hashes."""
        from apps.rss_feeds.models import Feed, MStory, renew_merge_feeds_locks

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        resolved_map = {
            old_h: new_h
            for old_h, new_h in cls.resolve_terminal_hash_map(hash_map, r=r).items()
            if old_h and new_h and old_h != new_h
        }
        if not resolved_map:
            return
        old_hashes = list(resolved_map.keys())
        target_feed_by_hash = {}
        expire_by_feed = {}
        for new_h in set(resolved_map.values()):
            parsed_fid, _ = MStory.split_story_hash(new_h)
            target_fid = int(parsed_fid) if parsed_fid else int(original_feed_id)
            target_feed_by_hash[new_h] = target_fid
            if target_fid not in expire_by_feed:
                expire_by_feed[target_fid] = Feed.days_of_story_hashes_for_feed(target_fid) * 24 * 60 * 60
        # Read lRS once with LRANGE (O(n)) instead of repeated LINDEX calls (O(n^2)), and LSET
        # only indexes whose hash migrated.
        lrs_replace_lua = """
        local key = KEYS[1]
        local mapping = {}
        for j = 1, #ARGV, 2 do
            mapping[ARGV[j]] = ARGV[j + 1]
        end
        local entries = redis.call('LRANGE', key, 0, -1)
        local changed = 0
        for i = 1, #entries do
            local replacement = mapping[entries[i]]
            if replacement then
                redis.call('LSET', key, i - 1, replacement)
                changed = changed + 1
            end
        end
        return changed
        """
        user_list = sorted(user_ids)
        batch_size = max(1, min(100, 2000 // max(1, len(old_hashes))))
        for start in range(0, len(user_list), batch_size):
            if renew_locks:
                renew_merge_feeds_locks()
            uid_batch = user_list[start : start + batch_size]
            check_pipe = r.pipeline()
            for uid in uid_batch:
                rs_key = f"RS:{uid}"
                tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{uid}"
                for old_h in old_hashes:
                    check_pipe.sismember(rs_key, old_h)
                    check_pipe.sismember(tlrs_key, old_h)
            results = check_pipe.execute()

            write_pipe = r.pipeline()
            has_writes = False
            lrs_updates = []
            written_uids = set()
            written_targets = set()
            stride = len(old_hashes) * 2
            for u_idx, uid in enumerate(uid_batch):
                slice_res = results[u_idx * stride : (u_idx + 1) * stride]
                matched_rs = []
                matched_tlrs = []
                for i, old_h in enumerate(old_hashes):
                    if slice_res[i * 2]:
                        matched_rs.append(old_h)
                    if slice_res[i * 2 + 1]:
                        matched_tlrs.append(old_h)
                if matched_rs:
                    has_writes = True
                    written_uids.add(uid)
                    read_user_key = f"RS:{uid}"
                    max_expire = 0
                    touched_feed_ids = set()
                    for old_h in matched_rs:
                        new_h = resolved_map[old_h]
                        target_fid = target_feed_by_hash[new_h]
                        written_targets.add(new_h)
                        touched_feed_ids.add(target_fid)
                        max_expire = max(max_expire, expire_by_feed[target_fid])
                        write_pipe.sadd(read_user_key, new_h)
                        write_pipe.sadd(f"RS:{uid}:{target_fid}", new_h)
                    write_pipe.expire(read_user_key, max_expire)
                    for target_fid in touched_feed_ids:
                        write_pipe.expire(f"RS:{uid}:{target_fid}", expire_by_feed[target_fid])
                if matched_tlrs:
                    has_writes = True
                    written_uids.add(uid)
                    tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{uid}"
                    touched_feed_ids = set()
                    for old_h in matched_tlrs:
                        new_h = resolved_map[old_h]
                        written_targets.add(new_h)
                        touched_feed_ids.add(target_feed_by_hash[new_h])
                        write_pipe.srem(tlrs_key, old_h)
                        write_pipe.sadd(tlrs_key, new_h)
                    for target_fid in touched_feed_ids:
                        write_pipe.sadd(f"{TIMELESS_READ_FEED_USERS_PREFIX}{target_fid}", str(uid))
                matched_all = list(dict.fromkeys(matched_rs + matched_tlrs))
                if matched_all:
                    lua_args = []
                    for old_h in matched_all:
                        lua_args.extend([old_h, resolved_map[old_h]])
                    lrs_updates.append((f"lRS:{uid}", lua_args))
            if has_writes:
                write_pipe.execute()
                for lrs_key, lua_args in lrs_updates:
                    r.eval(lrs_replace_lua, 1, lrs_key, *lua_args)
                # apps/timeless/models.py: Re-check redirects after writing so if a subsequent
                # migration (B->C) recorded its redirect concurrently while this batch was writing B,
                # these users immediately advance to C instead of stranding B.
                if written_targets and _follow_depth < 4:
                    post_map = cls.resolve_terminal_hash_map({t: t for t in written_targets}, r=r)
                    chained = {src: dst for src, dst in post_map.items() if dst and dst != src}
                    if chained:
                        cls._migrate_redis_read_hashes(
                            written_uids,
                            chained,
                            original_feed_id,
                            renew_locks=renew_locks,
                            _follow_depth=_follow_depth + 1,
                        )

    def set_vote(self, story_hash, value):
        votes = dict(self.votes or {})
        if value in (1, -1):
            votes[story_hash] = int(value)
            # Keep bounded if huge
            if len(votes) > MAX_VOTES_STORED:
                overflow = len(votes) - MAX_VOTES_STORED
                for old_key in list(votes.keys())[:overflow]:
                    votes.pop(old_key, None)
        else:
            votes.pop(story_hash, None)
        self.votes = votes
        self.voted_hashes = list(votes.keys())

    def to_client_dict(self):
        votes = self.votes or {}
        more_count = sum(1 for v in votes.values() if v == 1)
        less_count = sum(1 for v in votes.values() if v == -1)
        return {
            "taste_z": self.taste_z or "",
            "boosted_themes": list(self.boosted_themes or []),
            "muted_themes": list(self.muted_themes or []),
            "custom_interests": list(self.custom_interests or []),
            "votes_summary": {"more": more_count, "less": less_count},
            "trace_count": len(self.recent_trace or []),
        }


class MTimelessBatchJob(mongo.Document):
    """Resumable tracker for Anthropic Message Batches API enrichment runs."""

    batch_id = mongo.StringField(unique=True, required=True)
    model = mongo.StringField(required=True)
    story_hashes = mongo.ListField(mongo.StringField())
    status = mongo.StringField(
        choices=["submitted", "in_progress", "ended", "failed", "canceled"], default="submitted"
    )
    processed_count = mongo.IntField(default=0)
    failed_count = mongo.IntField(default=0)
    input_tokens = mongo.IntField(default=0)
    output_tokens = mongo.IntField(default=0)
    submitted_at = mongo.DateTimeField(default=datetime.datetime.utcnow)
    completed_at = mongo.DateTimeField()
    error_message = mongo.StringField(default="")

    meta = {
        "collection": "timeless_batch_jobs",
        "indexes": ["batch_id", "status", "-submitted_at"],
        "allow_inheritance": False,
        "strict": False,
    }


class MTimelessValueModel(mongo.Document):
    """Global online ridge value model V(x) fitted from continuous reader dwell credit."""

    version = mongo.StringField(default="flow-v1", unique=True)
    n = mongo.IntField(default=0)
    w = mongo.ListField(mongo.FloatField())
    se = mongo.ListField(mongo.FloatField())
    updated_at = mongo.DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        "collection": "timeless_value_models",
        "indexes": ["version"],
        "allow_inheritance": False,
        "strict": False,
    }

    def to_dict(self):
        return {
            "version": self.version,
            "n": int(self.n or 0),
            "w": list(self.w or []),
            "se": list(self.se or []),
        }


MAX_IDENTITY_MIGRATION_ATTEMPTS = 10
PREPARING_MIGRATION_STALE_SECONDS = 600


class MTimelessIdentityMigration(mongo.Document):
    """Durable retry log for saved/shared story migrations during Timeless RSS identity reconciliation."""

    old_feed_id = mongo.IntField(required=True)
    old_hash = mongo.StringField(required=True)
    target_feed_id = mongo.IntField(required=True)
    target_hash = mongo.StringField(required=True)
    target_guid = mongo.StringField(required=True)
    status = mongo.StringField(choices=["preparing", "pending", "exhausted"], default="preparing")
    attempts = mongo.IntField(default=0)
    last_error = mongo.StringField(default="")
    created_at = mongo.DateTimeField(default=datetime.datetime.utcnow)
    updated_at = mongo.DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        "collection": "timeless_identity_migrations",
        "indexes": [
            {"fields": ("old_hash", "target_hash"), "unique": True},
            ("status", "updated_at"),
        ],
        "allow_inheritance": False,
        "strict": False,
    }
