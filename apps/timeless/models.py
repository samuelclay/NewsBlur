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
MAX_SEARCH_QUERY_LENGTH = 300
MAX_RECENT_SEARCHES = 8


def clean_search_query(raw):
    """Collapse whitespace and bound a Timeless Reads search query."""
    if not raw:
        return ""
    return re.sub(r"\s+", " ", str(raw)).strip()[:MAX_SEARCH_QUERY_LENGTH]


_UNSAFE_IMAGE_URL_RE = re.compile(r"[\s\"'<>()\\`^|{}\x00-\x1f\x7f]")
_RESERVED_PATH_ESCAPE_RE = re.compile(r"(%2[Ff]|%3[Ff]|%23|%25)")
_HTML_TAG_RE = re.compile(r"</?[A-Za-z][^>]*>|<!--.*?-->|<![A-Za-z][^>]*>|<\?[^>]*>", re.DOTALL)
_SAFE_SCOPED_ANCHOR_RE = re.compile(r"^tl-[0-9a-f]{8}-[A-Za-z0-9_-]{1,64}$")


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
    if attr == "id":
        return bool(_SAFE_SCOPED_ANCHOR_RE.match(str(value or "")))
    if attr in ("dir", "lang", "title", "class"):
        return True
    if tag == "a":
        if attr == "name":
            return bool(_SAFE_SCOPED_ANCHOR_RE.match(str(value or "")))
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
    root = body if body else soup

    # apps/timeless/models.py: Preserve in-essay footnote and TOC anchor targets using a
    # deterministic per-article tl-<hash>-<slug> prefix so reader fragment navigation works
    # without colliding with NewsBlur DOM IDs or sibling essays rendered in the same river.
    allowed_tag_set = set(_ALLOWED_ARTICLE_TAGS)
    raw_source = body.decode_contents() if body else str(soup)
    doc_scope = hashlib.sha1(raw_source.encode("utf-8")).hexdigest()[:8]
    anchor_map = {}
    used_scoped_ids = set()

    def _scope_anchor_id(raw_id):
        cleaned = str(raw_id or "").strip()
        if not cleaned:
            return None
        if cleaned in anchor_map:
            return anchor_map[cleaned]
        if _SAFE_SCOPED_ANCHOR_RE.match(cleaned):
            anchor_map[cleaned] = cleaned
            used_scoped_ids.add(cleaned)
            return cleaned
        slug = re.sub(r"[^A-Za-z0-9_-]+", "-", cleaned).strip("-")[:56] or "ref"
        candidate = f"tl-{doc_scope}-{slug}"
        suffix = 2
        while candidate in used_scoped_ids:
            candidate = f"tl-{doc_scope}-{slug[:48]}-{suffix}"
            suffix += 1
        anchor_map[cleaned] = candidate
        used_scoped_ids.add(candidate)
        return candidate

    for el in root.find_all(True):
        if el.name not in allowed_tag_set:
            continue
        raw_id = el.get("id")
        if raw_id:
            scoped_id = _scope_anchor_id(raw_id)
            if scoped_id:
                el["id"] = scoped_id
            else:
                el.attrs.pop("id", None)
        if el.name == "a" and el.get("name"):
            raw_name = el.get("name")
            scoped_name = _scope_anchor_id(raw_name)
            if scoped_name:
                el["name"] = scoped_name
                if not el.get("id"):
                    el["id"] = scoped_name
            else:
                el.attrs.pop("name", None)

    if anchor_map:
        for link in root.find_all("a", href=True):
            href = str(link.get("href") or "").strip()
            if not href.startswith("#") or len(href) <= 1:
                continue
            frag = href[1:]
            scoped_target = anchor_map.get(frag) or anchor_map.get(unquote(frag))
            if scoped_target:
                link["href"] = f"#{scoped_target}"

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
TIMELESS_READ_USERS_KEY = "TL:read_users:v1"
TIMELESS_FEED_IDS_CACHE_KEY = "TL:feed_ids:v1"
TIMELESS_FEED_IDS_LOCK_KEY = "TL:feed_ids:lock:v1"
TIMELESS_FEED_IDS_CACHE_TTL = 86400
TIMELESS_FEED_IDS_LOCK_TTL = 30
TIMELESS_FEED_IDS_WARM_SENTINEL = "__warm__"


def persist_timeless_read_hashes(user_id, story_hashes, r=None):
    """Record durable `TLRS:<user_id>` read flags so Timeless read state survives RS TTL/trims."""
    if not user_id or not story_hashes:
        return
    r_story = r or redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    hash_list = list(story_hashes)
    tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{user_id}"
    pipe = r_story.pipeline()
    pipe.sadd(TIMELESS_READ_USERS_KEY, str(int(user_id)))
    for start in range(0, len(hash_list), 500):
        pipe.sadd(tlrs_key, *hash_list[start : start + 500])
    pipe.execute()


def backfill_timeless_read_users(r=None, batch_size=500):
    """One-time Redis scan populating TL:read_users:v1 from pre-existing TLRS:<user_id> keys."""
    r_story = r or redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    prefix = TIMELESS_READ_KEY_PREFIX
    added = 0
    batch = []
    for raw_key in r_story.scan_iter(match=f"{prefix}*", count=batch_size):
        key_str = raw_key.decode("utf-8", errors="ignore") if isinstance(raw_key, bytes) else str(raw_key)
        if not key_str.startswith(prefix):
            continue
        uid_str = key_str[len(prefix) :]
        if uid_str.isdigit():
            batch.append(uid_str)
            if len(batch) >= batch_size:
                r_story.sadd(TIMELESS_READ_USERS_KEY, *batch)
                added += len(batch)
                batch = []
    if batch:
        r_story.sadd(TIMELESS_READ_USERS_KEY, *batch)
        added += len(batch)
    return added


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
    pending_es_delete_hashes = mongo.ListField(mongo.StringField(max_length=64))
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
            {"fields": ["pending_es_delete_hashes"], "sparse": True},
            "site_domain",
            ("fetch_status", "-saves_count", "-inbound_links"),
            ("fetch_status", "tagged_at", "-saves_count"),
            ("fetch_status", "embedded_at", "-saves_count"),
            "tagged_at",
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

    RANKER_PROJECTION = {
        "_id": 0,
        "story_hash": 1,
        "story_title": 1,
        "site_domain": 1,
        "theme": 1,
        "subtopics": 1,
        "style_tags": 1,
        "reading_minutes": 1,
        "opening_chars": 1,
        "saves_count": 1,
        "topic_id": 1,
        "region_id": 1,
        "cluster_id": 1,
        "taste_z": 1,
        "junk_score": 1,
        "evergreen_score": 1,
        "prior_score": 1,
        "shown_count": 1,
        "liked_count": 1,
        "dwell_n": 1,
        "dwell_sum": 1,
    }

    @classmethod
    def ranker_dict_from_raw(cls, doc):
        """Build a ranker metadata dict directly from a projected MongoDB document."""
        topic_id = int(doc.get("topic_id") or 0)
        return {
            "id": doc["story_hash"],
            "story_hash": doc["story_hash"],
            "title": doc.get("story_title") or "",
            "site": doc.get("site_domain") or "",
            "theme": doc.get("theme") or "society",
            "subtopics": list(doc.get("subtopics") or []),
            "style_tags": list(doc.get("style_tags") or []),
            "minutes": int(doc.get("reading_minutes") or 1),
            "chars": int(doc.get("opening_chars") or 600),
            "saves": int(doc.get("saves_count") or 0),
            "topic": topic_id,
            "region": int(doc.get("region_id") or 0),
            "cluster": int(doc.get("cluster_id") or topic_id or 0),
            "z": doc.get("taste_z") or "",
            "junk": float(doc.get("junk_score") or 0.0),
            "evergreen": float(doc.get("evergreen_score") or 0.7),
            "prior": float(doc.get("prior_score") or 0.08),
            "shown": int(doc.get("shown_count") or 0),
            "liked": int(doc.get("liked_count") or 0),
            "dwell_n": int(doc.get("dwell_n") or 0),
            "dwell_sum": float(doc.get("dwell_sum") or 0.0),
        }

    @classmethod
    def fetch_ranker_dicts(cls, story_hashes):
        """Fetch only ranking metadata fields for active hashes (skips essay HTML and 256-d vectors)."""
        hashes = list(story_hashes or [])
        if not hashes:
            return {}
        cursor = cls._get_collection().find(
            {"story_hash": {"$in": hashes}, "is_active": True},
            cls.RANKER_PROJECTION,
        )
        return {doc["story_hash"]: cls.ranker_dict_from_raw(doc) for doc in cursor if doc.get("story_hash")}

    @classmethod
    def fetch_active_hashes(cls, story_hashes):
        """Return the subset of `story_hashes` currently active without loading document bodies."""
        hashes = list(story_hashes or [])
        if not hashes:
            return set()
        cursor = cls._get_collection().find(
            {"story_hash": {"$in": hashes}, "is_active": True},
            {"_id": 0, "story_hash": 1},
        )
        return {doc["story_hash"] for doc in cursor if doc.get("story_hash")}

    @classmethod
    def fetch_full_stories(cls, story_hashes):
        """Hydrate full MTimelessStory docs in input order, excluding unused 256-d ES vectors."""
        hashes = list(story_hashes or [])
        if not hashes:
            return []
        by_hash = {
            s.story_hash: s
            for s in cls.objects(story_hash__in=hashes, is_active=True).exclude("content_vector")
        }
        return [by_hash[h] for h in hashes if h in by_hash]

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

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """Migrate Timeless stories, ES docs, and user votes when duplicate_feed_id merges into original_feed_id."""
        from apps.rss_feeds.models import MStory, renew_merge_feeds_locks
        from apps.timeless.search import SearchTimelessStory

        stories = list(cls.objects(story_feed_id=duplicate_feed_id))
        if not stories:
            return 0

        logging.info(
            " ---> Switching %s timeless stories from feed %s to %s"
            % (len(stories), duplicate_feed_id, original_feed_id)
        )
        hash_map = {}
        moved = 0
        es_healthy = True

        def _merge_pending_deletes(*groups, active_hash=None):
            return list(dict.fromkeys(h for group in groups for h in (group or ()) if h and h != active_hash))

        for story in stories:
            renew_merge_feeds_locks()
            old_hash = story.story_hash
            if story.story_guid:
                new_hash = MStory.feed_guid_hash_unsaved(original_feed_id, story.story_guid)
            elif ":" in (old_hash or ""):
                new_hash = f"{int(original_feed_id)}:{old_hash.split(':', 1)[1]}"
            else:
                new_hash = compute_timeless_story_hash(original_feed_id, story.story_permalink)

            survivor = cls.objects(story_hash=new_hash).first() if new_hash != old_hash else None
            if survivor and survivor.pk != story.pk:
                same_story = canonicalize_url(survivor.story_permalink) == canonicalize_url(
                    story.story_permalink
                )
                if same_story:
                    survivor.flaneur_saves = max(
                        int(survivor.flaneur_saves or 0), int(story.flaneur_saves or 0)
                    )
                    survivor.newsblur_saves = max(
                        int(survivor.newsblur_saves or 0), int(story.newsblur_saves or 0)
                    )
                    survivor.liked_count = max(int(survivor.liked_count or 0), int(story.liked_count or 0))
                    survivor.disliked_count = max(
                        int(survivor.disliked_count or 0), int(story.disliked_count or 0)
                    )
                    survivor.dwell_n = max(int(survivor.dwell_n or 0), int(story.dwell_n or 0))
                    survivor.dwell_sum = round(
                        max(float(survivor.dwell_sum or 0.0), float(story.dwell_sum or 0.0)), 6
                    )
                    if not survivor.external_id and story.external_id:
                        survivor.external_id = story.external_id
                    survivor.sync_derived_fields()
                    if survivor.is_active:
                        survivor.indexed_at = None
                    # apps/timeless/models.py: Persist old_hash before deleting the duplicate doc so an
                    # ES outage or mid-merge crash still leaves a durable retry marker for cleanup.
                    survivor.pending_es_delete_hashes = _merge_pending_deletes(
                        survivor.pending_es_delete_hashes,
                        story.pending_es_delete_hashes,
                        [old_hash],
                        active_hash=survivor.story_hash,
                    )
                    survivor.save()
                    story.delete()
                    target = survivor
                else:
                    # apps/timeless/models.py: Different essays collided on the 6-hex suffix; keep
                    # both documents intact by assigning the incoming essay a salted hash on the survivor feed.
                    attempt = 0
                    candidate_hash = compute_timeless_story_hash(
                        original_feed_id, f"{story.story_permalink}#merged:{duplicate_feed_id}"
                    )
                    while cls.objects(story_hash=candidate_hash).first():
                        attempt += 1
                        candidate_hash = compute_timeless_story_hash(
                            original_feed_id,
                            f"{story.story_permalink}#merged:{duplicate_feed_id}:{attempt}",
                        )
                    new_hash = candidate_hash
                    story.story_feed_id = int(original_feed_id)
                    story.story_hash = new_hash
                    if story.is_active:
                        story.indexed_at = None
                    story.pending_es_delete_hashes = _merge_pending_deletes(
                        story.pending_es_delete_hashes, [old_hash], active_hash=new_hash
                    )
                    story.save()
                    target = story
            else:
                story.story_feed_id = int(original_feed_id)
                story.story_hash = new_hash
                if story.is_active:
                    story.indexed_at = None
                story.pending_es_delete_hashes = _merge_pending_deletes(
                    story.pending_es_delete_hashes, [old_hash], active_hash=new_hash
                )
                story.save()
                target = story

            if old_hash and old_hash != new_hash:
                hash_map[old_hash] = new_hash
                if es_healthy:
                    if SearchTimelessStory.delete_story(old_hash):
                        cls._get_collection().update_one(
                            {"_id": target.pk},
                            {"$pull": {"pending_es_delete_hashes": old_hash}},
                        )
                    else:
                        es_healthy = False
            if es_healthy and target.is_active:
                if SearchTimelessStory.index_story(target):
                    cls._get_collection().update_one(
                        {"_id": target.pk},
                        {"$set": {"indexed_at": datetime.datetime.utcnow()}},
                    )
                else:
                    es_healthy = False
            moved += 1

        if hash_map:
            # apps/timeless/models.py: Use atomic field-level updates so concurrent votes or
            # telemetry on unrelated essays are never clobbered by a snapshot rewrite.
            prof_coll = MTimelessUserProfile._get_collection()
            old_hashes = list(hash_map.keys())
            for prof in prof_coll.find(
                {"$or": [{"voted_hashes": {"$in": old_hashes}}, {"seen_hashes": {"$in": old_hashes}}]},
                {"_id": 1, "votes": 1, "seen_hashes": 1},
            ):
                renew_merge_feeds_locks()
                prof_id = prof["_id"]
                votes = prof.get("votes") or {}
                seen_set = set(prof.get("seen_hashes") or [])
                for old_h, new_h in hash_map.items():
                    if old_h in votes:
                        val = votes[old_h]
                        prof_coll.update_one(
                            {
                                "_id": prof_id,
                                f"votes.{old_h}": {"$exists": True},
                                f"votes.{new_h}": {"$exists": False},
                            },
                            {"$set": {f"votes.{new_h}": val}},
                        )
                        prof_coll.update_one(
                            {"_id": prof_id, f"votes.{old_h}": {"$exists": True}},
                            {"$unset": {f"votes.{old_h}": ""}},
                        )
                        prof_coll.update_one(
                            {"_id": prof_id, f"votes.{new_h}": {"$exists": True}},
                            {"$addToSet": {"voted_hashes": new_h}},
                        )
                        prof_coll.update_one(
                            {"_id": prof_id},
                            {"$pull": {"voted_hashes": old_h}},
                        )
                    if old_h in seen_set:
                        prof_coll.update_one(
                            {"_id": prof_id, "seen_hashes": old_h},
                            {"$addToSet": {"seen_hashes": new_h}},
                        )
                        prof_coll.update_one(
                            {"_id": prof_id, "seen_hashes": old_h},
                            {"$pull": {"seen_hashes": old_h}},
                        )

            try:
                r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
                # apps/timeless/models.py: Migrate durable TLRS:<user_id> and RS:<user_id> read flags
                # for affected Timeless readers so merged publisher feeds never resurface read essays.
                candidate_uids = set()
                for raw_uid in r.smembers(TIMELESS_READ_USERS_KEY) or ():
                    uid_str = (
                        raw_uid.decode("utf-8", errors="ignore")
                        if isinstance(raw_uid, bytes)
                        else str(raw_uid)
                    )
                    if uid_str.isdigit():
                        candidate_uids.add(int(uid_str))
                for uid in prof_coll.distinct("user_id"):
                    if uid:
                        candidate_uids.add(int(uid))

                uid_list = sorted(candidate_uids)
                hash_pairs = list(hash_map.items())
                old_hash_list = [old_h for old_h, _ in hash_pairs]
                # apps/timeless/models.py: Use EXISTS to skip missing TLRS: keys while still
                # checking RS: via SMISMEMBER (one command per key) for every candidate user.
                for start in range(0, len(uid_list), 200):
                    renew_merge_feeds_locks()
                    chunk_uids = uid_list[start : start + 200]
                    exists_pipe = r.pipeline()
                    for uid in chunk_uids:
                        exists_pipe.exists(f"{TIMELESS_READ_KEY_PREFIX}{uid}")
                    exists_flags = exists_pipe.execute()
                    tlrs_uids = {uid for uid, exists in zip(chunk_uids, exists_flags) if exists}

                    for h_start in range(0, len(old_hash_list), 500):
                        h_slice = old_hash_list[h_start : h_start + 500]
                        check_pipe = r.pipeline()
                        for uid in chunk_uids:
                            if uid in tlrs_uids:
                                check_pipe.smismember(f"{TIMELESS_READ_KEY_PREFIX}{uid}", h_slice)
                            check_pipe.smismember(f"RS:{uid}", h_slice)
                        results = check_pipe.execute()
                        write_pipe = r.pipeline()
                        has_writes = False
                        res_idx = 0
                        for uid in chunk_uids:
                            if uid in tlrs_uids:
                                tlrs_flags = results[res_idx]
                                res_idx += 1
                            else:
                                tlrs_flags = None
                            rs_flags = results[res_idx]
                            res_idx += 1
                            tlrs_add = []
                            tlrs_rem = []
                            rs_add = []
                            rs_rem = []
                            for idx_h, old_h in enumerate(h_slice):
                                new_h = hash_map[old_h]
                                if tlrs_flags is not None and tlrs_flags[idx_h]:
                                    tlrs_add.append(new_h)
                                    tlrs_rem.append(old_h)
                                if rs_flags[idx_h]:
                                    rs_add.append(new_h)
                                    rs_rem.append(old_h)
                            if tlrs_add:
                                tlrs_key = f"{TIMELESS_READ_KEY_PREFIX}{uid}"
                                write_pipe.sadd(tlrs_key, *tlrs_add)
                                write_pipe.srem(tlrs_key, *tlrs_rem)
                                has_writes = True
                            if rs_add:
                                rs_key = f"RS:{uid}"
                                write_pipe.sadd(rs_key, *rs_add)
                                write_pipe.srem(rs_key, *rs_rem)
                                has_writes = True
                        if has_writes:
                            write_pipe.execute()
                r.delete(TIMELESS_FEED_IDS_CACHE_KEY)
            except Exception:
                pass

        return moved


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
        "indexes": [
            "user_id",
            {"fields": ["voted_hashes"], "sparse": True},
            {"fields": ["seen_hashes"], "sparse": True},
        ],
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


class MTimelessSearch(mongo.Document):
    """Log of Timeless Reads searches (semantic and keyword) for corpus mining and user history."""

    user_id = mongo.IntField(null=True)
    query = mongo.StringField(required=True, max_length=MAX_SEARCH_QUERY_LENGTH)
    query_key = mongo.StringField(required=True, max_length=MAX_SEARCH_QUERY_LENGTH)
    semantic_active = mongo.BooleanField(default=False)
    theme = mongo.StringField(default="", max_length=64)
    format = mongo.StringField(default="", max_length=64)
    reading_time = mongo.StringField(default="all", max_length=16)
    result_count = mongo.IntField(default=0)
    top_story_hashes = mongo.ListField(mongo.StringField(max_length=64))
    hidden_by_user = mongo.BooleanField(default=False)
    created_at = mongo.DateTimeField(default=datetime.datetime.utcnow)

    meta = {
        "collection": "timeless_searches",
        "indexes": [
            ("user_id", "-created_at"),
            ("user_id", "query_key"),
            "-created_at",
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    @classmethod
    def record_search(
        cls,
        query,
        user_id=None,
        semantic_active=False,
        theme="",
        format_slug="",
        reading_time="all",
        result_count=0,
        top_story_hashes=None,
    ):
        cleaned = clean_search_query(query)
        if not cleaned:
            return None
        try:
            doc = cls(
                user_id=int(user_id) if user_id else None,
                query=cleaned,
                query_key=cleaned.lower(),
                semantic_active=bool(semantic_active),
                theme=(theme or "")[:64],
                format=(format_slug or "")[:64],
                reading_time=(reading_time or "all")[:16],
                result_count=max(0, int(result_count or 0)),
                top_story_hashes=[str(h)[:64] for h in (top_story_hashes or [])[:5] if h],
                hidden_by_user=False,
            )
            doc.save()
            return doc
        except Exception as exc:
            logging.debug(f" ***> Failed to record Timeless search: {exc}")
            return None

    @classmethod
    def recent_for_user(cls, user_id, limit=MAX_RECENT_SEARCHES):
        if not user_id:
            return []
        try:
            cap = max(1, int(limit or MAX_RECENT_SEARCHES))
            scan_limit = max(cap * 8, 64)
            cursor = (
                cls._get_collection()
                .find(
                    {"user_id": int(user_id), "hidden_by_user": {"$ne": True}},
                    {"query": 1, "query_key": 1, "semantic_active": 1, "result_count": 1},
                )
                .sort("created_at", -1)
                .limit(scan_limit)
            )
            results = []
            seen_keys = set()
            for row in cursor:
                raw_query = clean_search_query(row.get("query") or "")
                if not raw_query:
                    continue
                key = (row.get("query_key") or raw_query).lower()
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                results.append(
                    {
                        "query": raw_query,
                        "semantic_active": bool(row.get("semantic_active")),
                        "result_count": int(row.get("result_count") or 0),
                    }
                )
                if len(results) >= cap:
                    break
            return results
        except Exception as exc:
            logging.debug(f" ***> Failed to load recent Timeless searches: {exc}")
            return []

    @classmethod
    def hide_for_user(cls, user_id, query=None, clear_all=False):
        """Detach user_id and hide cleared entries from the user's dropdown while keeping anonymous rows for mining."""
        if not user_id:
            return 0
        filt = {"user_id": int(user_id), "hidden_by_user": {"$ne": True}}
        if not clear_all:
            cleaned = clean_search_query(query)
            if not cleaned:
                return 0
            filt["query_key"] = cleaned.lower()
        res = cls._get_collection().update_many(
            filt,
            {"$set": {"hidden_by_user": True}, "$unset": {"user_id": ""}},
        )
        return int(res.modified_count or 0)

    @classmethod
    def anonymize_user(cls, user_id):
        """Detach user_id from every search row for a deleted account while preserving anonymous queries."""
        if not user_id:
            return 0
        res = cls._get_collection().update_many(
            {"user_id": int(user_id)},
            {"$set": {"hidden_by_user": True}, "$unset": {"user_id": ""}},
        )
        return int(res.modified_count or 0)


def cleanup_timeless_user_data(user_id):
    """Anonymize Timeless search history and delete user-specific Timeless profile and durable read state."""
    if not user_id:
        return
    uid = int(user_id)
    MTimelessSearch.anonymize_user(uid)
    MTimelessUserProfile.objects(user_id=uid).delete()
    try:
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        pipe = r_story.pipeline()
        pipe.delete(f"{TIMELESS_READ_KEY_PREFIX}{uid}")
        pipe.srem(TIMELESS_READ_USERS_KEY, str(uid))
        pipe.execute()
    except Exception as exc:
        logging.debug(f" ***> Failed to clear Timeless Redis state for deleted user {uid}: {exc}")
