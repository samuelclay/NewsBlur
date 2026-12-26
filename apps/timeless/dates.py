"""apps/timeless/dates.py: Multi-layer publication date extraction for Timeless Reads.

Resolves real essay publication dates instead of falling back to crawl/fetch timestamps,
using a layered cascade in descending confidence order:
  1. Structured HTML metadata (recursive JSON-LD / @graph, <meta>, itemprop,
     inline app state like Substack/LessWrong/Next.js, <time>, semantic date containers)
  2. URL date patterns (/YYYY/MM/DD/, /YYYY/MM/, /YYYY/, YYYY-MM-DD slugs)
  3. Article opening & labelled dateline regexes (e.g. Paul Graham's "May 2008",
     "November 2009, rev. April 2010", "Published June 14, 2019", "2021 May 23")
  4. RSS / Atom feed entry pubDate/published matching (via feedparser)
  5. Claude Haiku fallback on URL + title + author + head/opening/closing excerpts
  6. Wayback Machine CDX API earliest-archived snapshot fallback
"""

import calendar
import datetime
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import anthropic
import feedparser
import requests
from bs4 import BeautifulSoup
from django.conf import settings

from apps.rss_feeds.models import Feed
from apps.timeless.models import MTimelessStory, canonicalize_url, strip_html_text
from utils import log as logging
from utils.llm_costs import LLMCostTracker
from utils.llm_models import ANTHROPIC_MODEL
from utils.url_safety import UnsafeUrlError, safe_requests_get

USER_AGENT = "NewsBlur/1.0 (+https://newsblur.com; Timeless Reads)"
FEATURE_DATE_EXTRACTION = "timeless_date_extraction"

MIN_VALID_YEAR = 1970
MIN_HISTORICAL_YEAR = 1800

_MONTH_MAP = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}

_MONTH_PATTERN = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
_YEAR_PATTERN = r"(?:18\d\d|19\d\d|20[0-2]\d)"
_MODERN_YEAR_PATTERN = r"(?:19[7-9]\d|20[0-2]\d)"

# Precompiled date patterns (every pattern requires an explicit 4-digit year so no current-year invention)
_ISO_FULL_RE = re.compile(
    rf"\b(?P<y>{_YEAR_PATTERN})[-/.](?P<m>0?[1-9]|1[0-2])[-/.](?P<d>0?[1-9]|[12]\d|3[01])"
    r"(?:[T\s](?P<H>\d{2}):(?P<M>\d{2})(?::(?P<S>\d{2}))?(?:\.\d+)?(?P<tz>Z|[+-]\d{2}:?\d{2})?)?\b"
)
_ISO_MONTH_RE = re.compile(rf"^(?P<y>{_YEAR_PATTERN})[-/](?P<m>0?[1-9]|1[0-2])$")
_MDY_TEXT_RE = re.compile(
    rf"\b(?P<mon>{_MONTH_PATTERN})\.?\s+(?P<d>[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?,?\s+(?P<y>{_YEAR_PATTERN})\b",
    re.IGNORECASE,
)
_DMY_TEXT_RE = re.compile(
    rf"\b(?P<d>[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<mon>{_MONTH_PATTERN})\.?,?\s+(?P<y>{_YEAR_PATTERN})\b",
    re.IGNORECASE,
)
_YMD_TEXT_RE = re.compile(
    rf"\b(?P<y>{_YEAR_PATTERN})\s+(?P<mon>{_MONTH_PATTERN})\.?\s+(?P<d>[1-9]|[12]\d|3[01])(?:st|nd|rd|th)?\b",
    re.IGNORECASE,
)
_MY_TEXT_RE = re.compile(
    rf"\b(?P<mon>{_MONTH_PATTERN})\.?,?\s+(?P<y>{_YEAR_PATTERN})\b",
    re.IGNORECASE,
)
_YM_TEXT_RE = re.compile(
    rf"\b(?P<y>{_YEAR_PATTERN})\s+(?P<mon>{_MONTH_PATTERN})\.?\b",
    re.IGNORECASE,
)
_US_SLASH_RE = re.compile(rf"\b(?P<m>0?[1-9]|1[0-2])/(?P<d>0?[1-9]|[12]\d|3[01])/(?P<y>{_YEAR_PATTERN})\b")
_YEAR_ONLY_RE = re.compile(rf"^(?P<y>{_YEAR_PATTERN})$")

# Standalone opening line patterns (e.g. Paul Graham "May 2008", "November 2009, rev. April 2010")
_STANDALONE_MONTH_YEAR_RE = re.compile(
    rf"^(?:(?:published|posted|written|dated|date|created|first\s+published)\s*[:\-–—]?\s*)?"
    rf"(?P<mon>{_MONTH_PATTERN})\.?,?\s+(?P<y>{_YEAR_PATTERN})"
    rf"(?:\s*(?:,|;|\(|/|—|–|-)\s*(?:rev(?:ised)?\.?|updated|edited|original|from\b).*)?$",
    re.IGNORECASE,
)
_STANDALONE_FULL_DATE_RE = re.compile(
    rf"^(?:(?:published|posted|written|dated|date|created|first\s+published)\s*(?:on|in)?\s*[:\-–—]?\s*)?"
    rf"(?P<date>(?:{_MONTH_PATTERN}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+{_YEAR_PATTERN}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH_PATTERN}\.?,?\s+{_YEAR_PATTERN}"
    rf"|{_YEAR_PATTERN}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf"|{_YEAR_PATTERN}\s+{_MONTH_PATTERN}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?))"
    rf"(?:\s*(?:·|\||,|—|–|-|\().*)?$",
    re.IGNORECASE,
)

# Explicit labelled datelines inside opening/closing prose
_LABELLED_DATE_RE = re.compile(
    r"\b(?:originally\s+|first\s+)?(?:published|posted|written|authored|created|dated)"
    r"(?:\s+(?:on|in))?\s*[:\-–—]?\s*"
    rf"(?P<date>(?:{_MONTH_PATTERN}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+{_YEAR_PATTERN}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH_PATTERN}\.?,?\s+{_YEAR_PATTERN}"
    rf"|{_YEAR_PATTERN}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf"|{_YEAR_PATTERN}\s+{_MONTH_PATTERN}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?"
    rf"|{_MONTH_PATTERN}\.?,?\s+{_YEAR_PATTERN}))",
    re.IGNORECASE,
)
_DATE_COLON_RE = re.compile(
    r"(?:^|\n)\s*date\s*:\s*"
    rf"(?P<date>(?:{_MONTH_PATTERN}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+{_YEAR_PATTERN}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_MONTH_PATTERN}\.?,?\s+{_YEAR_PATTERN}"
    rf"|{_YEAR_PATTERN}[-/.]\d{{1,2}}[-/.]\d{{1,2}}"
    rf"|{_YEAR_PATTERN}\s+{_MONTH_PATTERN}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?"
    rf"|{_MONTH_PATTERN}\.?,?\s+{_YEAR_PATTERN}))",
    re.IGNORECASE,
)

# URL date patterns (strictly 1970+ to avoid matching historical years or numeric IDs)
_URL_YMD_RE = re.compile(
    rf"(?:/|^|[-_])(?P<y>{_MODERN_YEAR_PATTERN})[-/](?P<m>0[1-9]|1[0-2])[-/](?P<d>0[1-9]|[12]\d|3[01])(?:/|[-_.]|$)"
)
_URL_YM_RE = re.compile(rf"(?:/|^|[-_])(?P<y>{_MODERN_YEAR_PATTERN})[-/](?P<m>0[1-9]|1[0-2])(?:/|[-_.]|$)")
_URL_Y_RE = re.compile(rf"/(?P<y>{_MODERN_YEAR_PATTERN})/(?!\d{{2,4}}/)")

# Inline script JSON patterns (Substack, LessWrong, Alignment Forum, Next.js, Medium, Ghost)
_SCRIPT_DATE_PATTERNS = (
    ("script_state", re.compile(r'"post_date"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"postedAt"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"datePublished"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"publishedAt"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"published_at"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"publication_date"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"pubDate"\s*:\s*"([^"]{8,40})"')),
    ("script_state", re.compile(r'"firstPublishedAt"\s*:\s*(\d{12,14})\b')),
    ("script_state", re.compile(r'"dateCreated"\s*:\s*"([^"]{8,40})"')),
)

_META_DATE_KEYS = (
    ("property", "article:published_time"),
    ("name", "article:published_time"),
    ("property", "og:published_time"),
    ("name", "og:published_time"),
    ("name", "publish_date"),
    ("name", "publish-date"),
    ("property", "publish_date"),
    ("name", "pubdate"),
    ("name", "publication_date"),
    ("name", "citation_publication_date"),
    ("name", "citation_date"),
    ("name", "citation_online_date"),
    ("name", "dc.date.issued"),
    ("name", "dc.date.created"),
    ("name", "dcterms.issued"),
    ("name", "dcterms.created"),
    ("name", "dc.date"),
    ("name", "sailthru.date"),
    ("name", "parsely-pub-date"),
    ("name", "cxenseparse:recs:publishtime"),
    ("name", "datepublished"),
    ("name", "date"),
    ("name", "created"),
)

_ARTICLE_LD_TYPES = frozenset(
    {
        "article",
        "blogposting",
        "newsarticle",
        "scholarlyarticle",
        "techarticle",
        "essay",
        "report",
        "socialmediaposting",
        "creativework",
        "webpage",
        "liveblogposting",
    }
)

_DATE_ATTR_POSITIVE_RE = re.compile(
    r"(?:^|[-_\s])(?:date|pubdate|published|post-date|entry-date|article-date|page-creation-date|"
    r"creation-date|page-date|dateline|byline|post-meta|entry-meta|article-meta|timestamp|post-time)(?:$|[-_\s])",
    re.IGNORECASE,
)
_DATE_ATTR_NEGATIVE_RE = re.compile(
    r"(?:comment|sidebar|related|recent|popular|footer|nav|menu|copyright|archive-list|modal|cookie|updated-list)",
    re.IGNORECASE,
)

PRECISION_RANK = {"day": 3, "month": 2, "year": 1}


def _valid_datetime(dt, max_dt=None, min_year=MIN_VALID_YEAR):
    """Validate candidate publication datetime is within [min_year, today + 1 day]."""
    if not isinstance(dt, datetime.datetime):
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    upper = max_dt or (datetime.datetime.utcnow() + datetime.timedelta(days=1))
    if dt.year < min_year or dt > upper:
        return None
    return dt


def _make_utc_date(year, month=1, day=1, hour=12, minute=0, second=0, max_dt=None, min_year=MIN_VALID_YEAR):
    """Construct a naive UTC datetime, defaulting date-only values to 12:00 UTC so US/EU timezones
    never shift a publication day backward into the prior month/day."""
    try:
        max_day = calendar.monthrange(year, month)[1]
        day = min(max(1, day), max_day)
        dt = datetime.datetime(year, month, day, hour, minute, second)
    except ValueError:
        return None
    return _valid_datetime(dt, max_dt=max_dt, min_year=min_year)


def parse_date_string(raw, allow_year_only=False, max_dt=None, min_year=MIN_VALID_YEAR):
    """Parse a date string (ISO, Month DD YYYY, DD Month YYYY, Month YYYY, RFC-2822, epoch) into
    (naive_utc_datetime, precision) where precision is 'day', 'month', or 'year'."""
    if raw is None:
        return None, None
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val > 1e12:
            val /= 1000.0
        if 0 < val < 4e9:
            try:
                dt = datetime.datetime.utcfromtimestamp(val)
                valid = _valid_datetime(dt, max_dt=max_dt, min_year=MIN_VALID_YEAR)
                if valid:
                    return valid, "day"
            except (OverflowError, OSError, ValueError):
                return None, None
        return None, None

    if not isinstance(raw, str):
        return None, None

    cleaned = " ".join(raw.replace("\u00a0", " ").strip().split())
    if not cleaned or len(cleaned) > 120:
        return None, None

    # Pure numeric epoch string
    if re.fullmatch(r"\d{10,13}", cleaned):
        return parse_date_string(
            int(cleaned), allow_year_only=allow_year_only, max_dt=max_dt, min_year=min_year
        )

    # 1. ISO full date / timestamp: YYYY-MM-DD[T...]
    m = _ISO_FULL_RE.search(cleaned)
    if m:
        y, mo, d = int(m.group("y")), int(m.group("m")), int(m.group("d"))
        if m.group("H") is not None:
            dt = _make_utc_date(
                y,
                mo,
                d,
                int(m.group("H")),
                int(m.group("M")),
                int(m.group("S") or 0),
                max_dt=max_dt,
                min_year=min_year,
            )
            tz = m.group("tz")
            if dt and tz and tz != "Z":
                tz_clean = tz.replace(":", "")
                if len(tz_clean) == 5:
                    sign = 1 if tz_clean[0] == "+" else -1
                    offset = datetime.timedelta(hours=int(tz_clean[1:3]), minutes=int(tz_clean[3:5]))
                    dt = _valid_datetime(dt - sign * offset, max_dt=max_dt, min_year=min_year)
            if dt:
                return dt, "day"
        else:
            dt = _make_utc_date(y, mo, d, max_dt=max_dt, min_year=min_year)
            if dt:
                return dt, "day"

    # 2. Text full dates: "May 14, 2019", "14 May 2019", "2019 May 14"
    for regex in (_MDY_TEXT_RE, _DMY_TEXT_RE, _YMD_TEXT_RE):
        m = regex.search(cleaned)
        if m:
            mon = _MONTH_MAP.get(m.group("mon").lower()[:3])
            if mon:
                dt = _make_utc_date(
                    int(m.group("y")), mon, int(m.group("d")), max_dt=max_dt, min_year=min_year
                )
                if dt:
                    return dt, "day"

    # 3. RFC-2822 / HTTP dates (e.g. "Tue, 14 May 2019 12:00:00 GMT")
    if "," in cleaned and re.search(_YEAR_PATTERN, cleaned):
        try:
            parsed = parsedate_to_datetime(cleaned)
            valid = _valid_datetime(parsed, max_dt=max_dt, min_year=min_year)
            if valid:
                return valid, "day"
        except (TypeError, ValueError, IndexError):
            pass

    # 4. US slash date MM/DD/YYYY
    m = _US_SLASH_RE.search(cleaned)
    if m:
        dt = _make_utc_date(
            int(m.group("y")), int(m.group("m")), int(m.group("d")), max_dt=max_dt, min_year=min_year
        )
        if dt:
            return dt, "day"

    # 5. ISO YYYY-MM
    m = _ISO_MONTH_RE.match(cleaned)
    if m:
        dt = _make_utc_date(int(m.group("y")), int(m.group("m")), 1, max_dt=max_dt, min_year=min_year)
        if dt:
            return dt, "month"

    # 6. Month + Year: "May 2008", "2008 May"
    for regex in (_MY_TEXT_RE, _YM_TEXT_RE):
        m = regex.search(cleaned)
        if m:
            mon = _MONTH_MAP.get(m.group("mon").lower()[:3])
            if mon:
                dt = _make_utc_date(int(m.group("y")), mon, 1, max_dt=max_dt, min_year=min_year)
                if dt:
                    return dt, "month"

    # 7. Year-only (only when explicitly opted in, e.g. URL or Haiku year-only)
    if allow_year_only:
        m = _YEAR_ONLY_RE.match(cleaned)
        if m:
            dt = _make_utc_date(int(m.group("y")), 1, 1, max_dt=max_dt, min_year=min_year)
            if dt:
                return dt, "year"

    return None, None


def extract_date_from_url(url, max_dt=None):
    """Extract publication date from URL path segments (/YYYY/MM/DD/, /YYYY/MM/, /YYYY/)."""
    if not url or not isinstance(url, str):
        return None, None, None
    path = urlparse(url).path or ""
    if not path:
        return None, None, None

    m = _URL_YMD_RE.search(path)
    if m:
        dt = _make_utc_date(int(m.group("y")), int(m.group("m")), int(m.group("d")), max_dt=max_dt)
        if dt:
            return dt, "day", "url"

    m = _URL_YM_RE.search(path)
    if m:
        dt = _make_utc_date(int(m.group("y")), int(m.group("m")), 1, max_dt=max_dt)
        if dt:
            return dt, "month", "url"

    m = _URL_Y_RE.search(path)
    if m:
        dt = _make_utc_date(int(m.group("y")), 1, 1, max_dt=max_dt)
        if dt:
            return dt, "year", "url"

    return None, None, None


def _walk_json_ld(node, article_dates, fallback_dates, modified_dates, in_article=False):
    """Recursively collect publication dates from JSON-LD objects (including @graph arrays)."""
    if isinstance(node, list):
        for item in node:
            _walk_json_ld(item, article_dates, fallback_dates, modified_dates, in_article=in_article)
        return
    if not isinstance(node, dict):
        return

    raw_type = node.get("@type")
    if isinstance(raw_type, list):
        type_names = {str(t).lower().rsplit("/", 1)[-1] for t in raw_type}
    elif isinstance(raw_type, str):
        type_names = {raw_type.lower().rsplit("/", 1)[-1]}
    else:
        type_names = set()

    node_is_article = in_article or bool(type_names & _ARTICLE_LD_TYPES)

    for key in ("datePublished", "dateCreated", "publishDate", "uploadDate"):
        val = node.get(key)
        if isinstance(val, (str, int, float)):
            if node_is_article:
                article_dates.append(val)
            else:
                fallback_dates.append(val)

    mod = node.get("dateModified")
    if isinstance(mod, (str, int, float)) and node_is_article:
        modified_dates.append(mod)

    for k, v in node.items():
        if k in ("@graph", "mainEntity", "mainEntityOfPage", "article", "blogPost", "hasPart", "item"):
            _walk_json_ld(v, article_dates, fallback_dates, modified_dates, in_article=node_is_article)
        elif isinstance(v, (dict, list)) and k not in ("author", "publisher", "image", "breadcrumb"):
            _walk_json_ld(v, article_dates, fallback_dates, modified_dates, in_article=in_article)


def _is_excluded_ancestor(tag):
    """Return True if tag lives inside footer/nav/aside/comment chrome where dates are noisy."""
    for parent in [tag] + list(tag.parents)[:6]:
        name = getattr(parent, "name", "")
        if name in ("footer", "nav", "aside"):
            return True
        if name in ("html", "body", "[document]"):
            break
        attrs_str = " ".join(
            [str(parent.get("id") or "")]
            + [str(c) for c in (parent.get("class") or [])]
            + [str(parent.get("role") or "")]
        )
        if attrs_str and _DATE_ATTR_NEGATIVE_RE.search(attrs_str):
            return True
    return False


def _extract_from_json_ld(soup, max_dt=None):
    article_dates, fallback_dates, modified_dates = [], [], []
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            payload = json.loads(raw)
        except ValueError:
            continue
        _walk_json_ld(payload, article_dates, fallback_dates, modified_dates)

    for bucket in (article_dates, fallback_dates):
        for raw in bucket:
            dt, prec = parse_date_string(raw, max_dt=max_dt)
            if dt:
                return dt, prec, "json_ld"
    return None, None, None


def _extract_from_meta(soup, max_dt=None):
    # Index meta tags once (case-insensitive)
    by_prop = {}
    by_name = {}
    by_itemprop = {}
    for meta in soup.find_all("meta"):
        content = (meta.get("content") or "").strip()
        if not content:
            continue
        prop = (meta.get("property") or "").strip().lower()
        name = (meta.get("name") or "").strip().lower()
        itemprop = (meta.get("itemprop") or "").strip().lower()
        if prop and prop not in by_prop:
            by_prop[prop] = content
        if name and name not in by_name:
            by_name[name] = content
        if itemprop and itemprop not in by_itemprop:
            by_itemprop[itemprop] = content

    for attr, key in _META_DATE_KEYS:
        val = by_prop.get(key) if attr == "property" else by_name.get(key)
        if val:
            dt, prec = parse_date_string(val, max_dt=max_dt)
            if dt:
                return dt, prec, "html_meta"

    for key in ("datepublished", "datecreated", "publishdate"):
        val = by_itemprop.get(key)
        if val:
            dt, prec = parse_date_string(val, max_dt=max_dt)
            if dt:
                return dt, prec, "html_meta"

    # Also check non-meta itemprop="datePublished" / "dateCreated" elements
    for el in soup.find_all(attrs={"itemprop": re.compile(r"^date(?:Published|Created)$", re.I)}):
        raw = el.get("datetime") or el.get("content") or el.get_text(" ", strip=True)
        dt, prec = parse_date_string(raw, max_dt=max_dt)
        if dt:
            return dt, prec, "html_meta"

    return None, None, None


def _extract_from_script_state(soup, raw_html="", max_dt=None):
    """Scan inline JSON hydration scripts (Substack _preloads, LessWrong Apollo, Next.js, Medium)."""
    chunks = []
    for script in soup.find_all("script"):
        stype = (script.get("type") or "").lower()
        if "ld+json" in stype:
            continue
        txt = script.string or ""
        if txt and len(txt) < 800_000:
            chunks.append(txt)
    if not chunks and raw_html:
        chunks.append(raw_html[:300_000])

    for chunk in chunks:
        for source_name, pat in _SCRIPT_DATE_PATTERNS:
            m = pat.search(chunk)
            if m:
                raw_val = m.group(1)
                # Unescape JSON slashes like 2021\/05\/12
                if isinstance(raw_val, str):
                    raw_val = raw_val.replace("\\/", "/")
                dt, prec = parse_date_string(raw_val, max_dt=max_dt)
                if dt:
                    return dt, prec, source_name
    return None, None, None


def _extract_from_time_tags(soup, max_dt=None):
    candidates = []
    for tag in soup.find_all("time"):
        if _is_excluded_ancestor(tag):
            continue
        cls_id = " ".join([str(tag.get("id") or "")] + [str(c) for c in (tag.get("class") or [])]).lower()
        is_updated = any(w in cls_id for w in ("updated", "modified"))
        raw = (tag.get("datetime") or "").strip() or tag.get_text(" ", strip=True)
        dt, prec = parse_date_string(raw, max_dt=max_dt)
        if dt:
            candidates.append((1 if is_updated else 0, -PRECISION_RANK.get(prec, 0), dt, prec))
    if candidates:
        candidates.sort(key=lambda row: (row[0], row[1]))
        _, _, dt, prec = candidates[0]
        return dt, prec, "time_tag"
    return None, None, None


def _extract_from_semantic_containers(soup, max_dt=None):
    """Inspect elements whose class/id signals an article publication date (e.g. gwern, blogs)."""
    candidates = []
    for el in soup.find_all(["span", "div", "p", "a", "dd", "li", "small", "header"], limit=600):
        attrs_str = " ".join([str(el.get("id") or "")] + [str(c) for c in (el.get("class") or [])])
        if not attrs_str or not _DATE_ATTR_POSITIVE_RE.search(attrs_str):
            continue
        if _is_excluded_ancestor(el):
            continue
        txt = " ".join(el.get_text(" ", strip=True).split())
        if not txt or len(txt) > 140:
            continue
        if "©" in txt or "copyright" in txt.lower():
            continue
        # Gwern / academic date ranges like "2018-04-12–2024-06-01": take the first (creation) date
        first_part = re.split(r"\s*[–—]\s*|\s+to\s+|\s+updated\b", txt, maxsplit=1, flags=re.I)[0].strip()
        dt, prec = parse_date_string(first_part, max_dt=max_dt)
        if dt:
            is_updated = any(w in attrs_str.lower() for w in ("updated", "modified"))
            candidates.append((1 if is_updated else 0, -PRECISION_RANK.get(prec, 0), dt, prec))
            if len(candidates) >= 6:
                break
    if candidates:
        candidates.sort(key=lambda row: (row[0], row[1]))
        _, _, dt, prec = candidates[0]
        return dt, prec, "css_date"
    return None, None, None


def _html_to_clean_lines(html_or_text):
    """Split HTML or plain text into clean visible lines, breaking on <br>, <p>, <div>, headings, table cells."""
    if not html_or_text:
        return []
    text = re.sub(
        r"<(?:br|/?p|/?div|/?h[1-6]|/?li|/?tr|/?td|/?th|/?header|/?section|/?article|/?blockquote)\b[^>]*>",
        "\n",
        html_or_text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    lines = []
    for raw_line in text.splitlines():
        line = " ".join(raw_line.replace("\u00a0", " ").split()).strip()
        if line:
            lines.append(line)
    return lines


def extract_date_from_article_text(html_or_text, title="", max_dt=None):
    """Extract publication date from opening datelines (e.g. Paul Graham's 'May 2008') or
    explicit labelled datelines ('Published June 14, 2019', 'Written in March 2017')."""
    if not html_or_text:
        return None, None, None

    lines = _html_to_clean_lines(html_or_text)
    if not lines:
        return None, None, None

    title_norm = " ".join((title or "").lower().split())

    # 1. Check top ~20 short lines for standalone full date or standalone Month Year (Paul Graham style)
    checked = 0
    for line in lines[:35]:
        if "©" in line or "copyright" in line.lower():
            continue
        low = line.lower()
        if title_norm and low == title_norm:
            continue
        # Skip long paragraphs — datelines are short standalone headers
        if len(line) > 100:
            checked += 1
            if checked >= 6:
                break
            continue

        m_full = _STANDALONE_FULL_DATE_RE.match(line)
        if m_full:
            dt, prec = parse_date_string(m_full.group("date"), max_dt=max_dt)
            if dt:
                return dt, prec, "body_dateline"

        m_my = _STANDALONE_MONTH_YEAR_RE.match(line)
        if m_my:
            mon = _MONTH_MAP.get(m_my.group("mon").lower()[:3])
            if mon:
                dt = _make_utc_date(int(m_my.group("y")), mon, 1, max_dt=max_dt)
                if dt:
                    return dt, "month", "body_dateline"

        # Short line starting with "May 2008" followed immediately by opening text (rare single-line layout)
        checked += 1
        if checked >= 20:
            break

    # 2. Check explicit labelled datelines in opening ~2000 chars and closing ~700 chars
    joined = "\n".join(lines)
    window = joined[:2000] + ("\n" + joined[-700:] if len(joined) > 2500 else "")
    for pat in (_DATE_COLON_RE, _LABELLED_DATE_RE):
        for m in pat.finditer(window):
            # Ignore copyright notices
            ctx_start = max(0, m.start() - 30)
            ctx = window[ctx_start : m.end()].lower()
            if "copyright" in ctx or "©" in ctx:
                continue
            dt, prec = parse_date_string(m.group("date"), max_dt=max_dt)
            if dt:
                return dt, prec, "body_dateline"

    return None, None, None


def extract_published_date(soup, url="", article_html="", raw_html="", title="", max_dt=None):
    """Run deterministic Layers 1-3 and return (datetime, precision, source).

    Combines HTML metadata, URL patterns, and article datelines so high-precision dates
    (e.g. exact day/month from HTML or dateline) win over year-only URL hints.
    """
    # Layer 1: Structured HTML metadata (highest confidence)
    if soup is not None:
        for extractor in (
            lambda: _extract_from_json_ld(soup, max_dt=max_dt),
            lambda: _extract_from_meta(soup, max_dt=max_dt),
            lambda: _extract_from_script_state(soup, raw_html=raw_html, max_dt=max_dt),
            lambda: _extract_from_time_tags(soup, max_dt=max_dt),
            lambda: _extract_from_semantic_containers(soup, max_dt=max_dt),
        ):
            dt, prec, src = extractor()
            if dt:
                return dt, prec, src

    # Layer 2: URL date pattern
    url_dt, url_prec, url_src = extract_date_from_url(url, max_dt=max_dt)
    if url_dt and url_prec in ("day", "month"):
        return url_dt, url_prec, url_src

    # Layer 3: Article opening & labelled dateline regexes
    body_dt, body_prec, body_src = extract_date_from_article_text(
        article_html or raw_html, title=title, max_dt=max_dt
    )
    if body_dt:
        # If URL gave a specific year and body found a more precise date in the same year, use body!
        if url_dt is None or body_dt.year == url_dt.year or PRECISION_RANK.get(body_prec, 0) > 1:
            return body_dt, body_prec, body_src

    if url_dt:
        return url_dt, url_prec, url_src

    return None, None, None


def _normalize_title_key(title):
    return re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def fetch_rss_feed_dates(feed_urls, workers=12, timeout=10, max_dt=None):
    """Fetch a set of RSS/Atom feed URLs in parallel and index entry publication dates by
    canonical URL and (feed_url, normalized_title) so title fallbacks never cross publishers."""
    unique_urls = [u for u in dict.fromkeys(feed_urls) if u and u.startswith(("http://", "https://"))]
    if not unique_urls:
        return {}, {}

    by_url = {}
    by_feed_title = {}

    def _fetch_one(feed_url):
        entries = []
        try:
            resp = safe_requests_get(
                feed_url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/rss+xml,application/atom+xml,text/xml,*/*",
                },
                timeout=timeout,
                allow_redirects=True,
            )
            if resp.status_code != 200 or not resp.content:
                return feed_url, entries
            parsed = feedparser.parse(resp.content)
            for entry in parsed.entries or []:
                struct = (
                    entry.get("published_parsed")
                    or entry.get("created_parsed")
                    or entry.get("updated_parsed")
                )
                dt = None
                if struct:
                    try:
                        dt = _valid_datetime(datetime.datetime(*struct[:6]), max_dt=max_dt)
                    except (TypeError, ValueError):
                        dt = None
                if dt is None:
                    raw_d = entry.get("published") or entry.get("updated")
                    dt, _ = parse_date_string(raw_d, max_dt=max_dt)
                if dt is None:
                    continue
                link = canonicalize_url(entry.get("link") or "")
                tkey = _normalize_title_key(entry.get("title") or "")
                entries.append((link, tkey, dt))
        except (UnsafeUrlError, requests.RequestException, Exception):
            pass
        return feed_url, entries

    max_workers = max(1, min(int(workers or 1), len(unique_urls), 16))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_fetch_one, u) for u in unique_urls]
        for fut in as_completed(futures):
            feed_url, entries = fut.result()
            for link, tkey, dt in entries:
                if link and link not in by_url:
                    by_url[link] = dt
                if tkey and len(tkey) >= 10:
                    scoped_key = (feed_url, tkey)
                    if scoped_key not in by_feed_title:
                        by_feed_title[scoped_key] = dt

    return by_url, by_feed_title


def fetch_sitemap_dates(target_urls, workers=8, timeout=10, max_dt=None):
    """Fetch /sitemap.xml (and one level of sitemapindex children) for unresolved domains and map
    canonical URL -> <lastmod> datetime."""
    by_domain = {}
    for u in target_urls:
        parsed = urlparse(u)
        if parsed.scheme in ("http", "https") and parsed.netloc:
            base = f"{parsed.scheme}://{parsed.netloc}"
            by_domain.setdefault(base, set()).add(canonicalize_url(u))
    if not by_domain:
        return {}

    found = {}

    def _check_domain(base, wanted):
        hits = {}
        queue = [f"{base}/sitemap.xml", f"{base}/sitemap_index.xml"]
        seen = set()
        fetched_count = 0
        while queue and fetched_count < 6 and len(hits) < len(wanted):
            sm_url = queue.pop(0)
            if sm_url in seen:
                continue
            seen.add(sm_url)
            fetched_count += 1
            try:
                resp = safe_requests_get(
                    sm_url,
                    headers={"User-Agent": USER_AGENT, "Accept": "application/xml,text/xml,*/*"},
                    timeout=timeout,
                    allow_redirects=True,
                )
                if resp.status_code != 200 or not resp.content or b"<" not in resp.content[:200]:
                    continue
                xml_text = resp.content[:4_000_000].decode("utf-8", errors="ignore")
                # Sitemap index -> queue child sitemaps matching posts/articles/blog/pages
                if "<sitemapindex" in xml_text[:1000]:
                    for loc in re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", xml_text)[:12]:
                        if loc not in seen and any(
                            k in loc.lower()
                            for k in ("post", "blog", "article", "guide", "research", "page", "sitemap")
                        ):
                            queue.append(loc)
                    continue
                for block in re.findall(r"<url\b[^>]*>(.*?)</url>", xml_text, flags=re.S | re.I):
                    loc_m = re.search(r"<loc>\s*([^<\s]+)\s*</loc>", block, flags=re.I)
                    mod_m = re.search(r"<lastmod>\s*([^<\s]+)\s*</lastmod>", block, flags=re.I)
                    if not loc_m or not mod_m:
                        continue
                    canon = canonicalize_url(loc_m.group(1))
                    if canon in wanted:
                        dt, _ = parse_date_string(mod_m.group(1), max_dt=max_dt)
                        if dt:
                            hits[canon] = dt
            except (UnsafeUrlError, requests.RequestException, Exception):
                continue
        return hits

    max_w = max(1, min(int(workers or 1), len(by_domain), 8))
    with ThreadPoolExecutor(max_workers=max_w) as executor:
        futures = [executor.submit(_check_domain, base, wanted) for base, wanted in by_domain.items()]
        for fut in as_completed(futures):
            found.update(fut.result())
    return found


HAIKU_DATE_SYSTEM_PROMPT = (
    "You determine the original publication date of essays and blog posts for NewsBlur's Timeless Reads archive.\n"
    "Return ONLY valid JSON with these exact keys:\n"
    '  "published_date": "YYYY-MM-DD" or "YYYY-MM" or "YYYY" or null\n'
    '  "confidence": "high" | "medium" | "low"\n'
    '  "evidence": short string (<= 80 chars) citing the clue or essay publication history\n'
    "Rules:\n"
    "- Prefer dates explicitly shown in the URL, HTML head, dateline, footnotes, or essay text.\n"
    "- For well-known classic essays whose publication date you know reliably (e.g. Paul Graham, "
    "Gwern, Bret Victor, LessWrong, Wait But Why, famous blog posts), provide the known original publication "
    "date/month/year.\n"
    "- NEVER return a site footer copyright year or a December 2026 crawl date unless the essay was genuinely "
    "written in December 2026.\n"
    '- If genuinely uncertain, return published_date: null and confidence: "low".\n'
    "Output raw JSON only, no markdown fences."
)


def _extract_head_snippet(raw_html):
    """Extract compact non-script header/meta clues from raw HTML for Haiku date analysis."""
    if not raw_html:
        return ""
    try:
        soup = BeautifulSoup(raw_html[:120_000], "lxml")
    except Exception:
        return ""
    parts = []
    if soup.title and soup.title.string:
        parts.append(f"HTML <title>: {soup.title.string.strip()[:160]}")
    for meta in soup.find_all("meta"):
        k = meta.get("property") or meta.get("name") or meta.get("itemprop") or ""
        v = meta.get("content") or ""
        if (
            k
            and v
            and any(tok in k.lower() for tok in ("date", "time", "publish", "created", "author", "site"))
        ):
            parts.append(f"meta[{k}]={v[:100]}")
    header = soup.find("header") or soup.find("article")
    if header:
        hdr_txt = " ".join(header.get_text(" ", strip=True).split())[:350]
        if hdr_txt:
            parts.append(f"Header text: {hdr_txt}")
    return "\n".join(parts[:15])


def _parse_haiku_json(raw_text):
    if not raw_text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw_text.strip())
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        obj = json.loads(cleaned)
        return obj if isinstance(obj, dict) else None
    except ValueError:
        s, e = cleaned.find("{"), cleaned.rfind("}")
        if s != -1 and e > s:
            try:
                obj = json.loads(cleaned[s : e + 1])
                return obj if isinstance(obj, dict) else None
            except ValueError:
                return None
    return None


def extract_dates_with_haiku(items, workers=6, max_dt=None):
    """Use Claude Haiku to infer publication dates for essays where deterministic extractors found none.

    items: list of dicts with keys: story_hash, url, title, author, site_name, plain_text, raw_html
    Returns dict[story_hash -> (datetime, precision, evidence)].
    """
    api_key = getattr(settings, "ANTHROPIC_API_KEY", None)
    if not api_key or not items:
        return {}

    client = anthropic.Anthropic(api_key=api_key)
    results = {}

    def _ask_one(item):
        plain = item.get("plain_text") or ""
        excerpt = plain[:1200].strip()
        if len(plain) > 1800:
            excerpt += "\n[...]\n" + plain[-450:].strip()
        head_snippet = _extract_head_snippet(item.get("raw_html") or "")
        lines = [
            f"URL: {item['url']}",
            f"Title: {item['title']}",
            f"Site: {item.get('site_name') or ''}",
            f"Author: {item.get('author') or 'Unknown'}",
        ]
        if head_snippet:
            lines.append("")
            lines.append("Page metadata:")
            lines.append(head_snippet)
        lines.append("")
        lines.append("Essay excerpt:")
        lines.append(excerpt)
        user_prompt = "\n".join(lines)

        try:
            resp = client.messages.create(
                model=ANTHROPIC_MODEL,
                max_tokens=600,
                system=HAIKU_DATE_SYSTEM_PROMPT,
                messages=[{"role": "user", "content": user_prompt}],
            )
            LLMCostTracker.record_usage(
                provider="anthropic",
                model=ANTHROPIC_MODEL,
                feature=FEATURE_DATE_EXTRACTION,
                input_tokens=resp.usage.input_tokens,
                output_tokens=resp.usage.output_tokens,
                metadata={"story_hash": item["story_hash"]},
            )
            text = "".join(block.text for block in resp.content if getattr(block, "type", None) == "text")
            parsed = _parse_haiku_json(text)
            if not parsed:
                return item["story_hash"], None
            conf = str(parsed.get("confidence") or "").lower()
            raw_date = parsed.get("published_date")
            if conf not in ("high", "medium") or not raw_date:
                return item["story_hash"], None
            dt, prec = parse_date_string(
                str(raw_date), allow_year_only=True, max_dt=max_dt, min_year=MIN_HISTORICAL_YEAR
            )
            if not dt:
                return item["story_hash"], None
            evidence = str(parsed.get("evidence") or "")[:120]
            return item["story_hash"], (dt, prec, evidence)
        except Exception as exc:
            logging.debug(f" ---> Timeless Haiku date extraction failed for {item['url']}: {exc}")
            return item["story_hash"], None

    max_workers = max(1, min(int(workers or 1), len(items), 8))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_ask_one, it) for it in items]
        for fut in as_completed(futures):
            sh, res = fut.result()
            if res is not None:
                results[sh] = res
    return results


def extract_date_from_wayback(url, timeout=20, max_dt=None):
    """Query Wayback Machine CDX API for the earliest archived snapshot timestamp of a URL."""
    if not url or not url.startswith(("http://", "https://")):
        return None, None, None

    # Canonicalized URLs often omit trailing slashes, while Wayback CDX exact match sees
    # /slug as a 301 redirect and /slug/ as the 200 OK page (e.g. danluu.com, meltingasphalt.com).
    parsed = urlparse(url)
    candidates = [url]
    if parsed.path and not parsed.path.endswith("/") and "." not in parsed.path.rsplit("/", 1)[-1]:
        candidates.append(url + "/")

    earliest = None
    for cand in candidates:
        for attempt in range(2):
            try:
                resp = requests.get(
                    "https://web.archive.org/cdx/search/cdx",
                    params={
                        "url": cand,
                        "output": "json",
                        "fl": "timestamp,statuscode",
                        "filter": "statuscode:200",
                        "collapse": "timestamp:4",
                        "limit": 1,
                    },
                    headers={"User-Agent": USER_AGENT},
                    timeout=timeout,
                )
                if resp.status_code == 429 and attempt == 0:
                    import time

                    time.sleep(1.5)
                    continue
                if resp.status_code != 200:
                    break
                rows = resp.json()
                if isinstance(rows, list) and len(rows) >= 2:
                    ts = str(rows[1][0]).strip()
                    if len(ts) >= 8 and ts[:8].isdigit():
                        y, mo, d = int(ts[0:4]), int(ts[4:6]), int(ts[6:8])
                        dt = _make_utc_date(y, mo, d, max_dt=max_dt)
                        if dt and (earliest is None or dt < earliest):
                            earliest = dt
                break
            except (requests.RequestException, ValueError, KeyError, IndexError):
                if attempt == 0:
                    continue

    if earliest is not None:
        return earliest, "day", "wayback"
    return None, None, None


def _is_plausible_backfill_date(dt, source, cutoff):
    """Guard against accepting a fake fetch-day date from weak heuristics during backfill."""
    if dt is None:
        return False
    if cutoff and dt >= cutoff:
        # Only trust a date on/after the crawl cutoff if it came from explicit structured metadata or RSS
        return source in ("json_ld", "html_meta", "script_state", "rss")
    return True


def backfill_timeless_dates(
    since=None,
    limit=500,
    workers=12,
    use_haiku=True,
    use_wayback=True,
    dry_run=False,
    timeout=12,
):
    """Re-apply multi-layer date extraction to active MTimelessStory entries stuck on fetch dates.

    Only re-checks stories whose `story_date >= since` (default: 2026-12-20, i.e., stories stamped
    during recent ingestion), leaving earlier real MStory dates untouched.
    """
    from collections import Counter

    from apps.timeless.ingest import _decode_html_bytes

    cutoff = since or datetime.datetime(2026, 12, 20)
    targets = list(
        MTimelessStory.objects(is_active=True, story_date__gte=cutoff).order_by("-saves_count").limit(limit)
    )
    if not targets:
        return {"targeted": 0, "updated": 0, "sources": {}}

    stats = Counter()
    resolved = {}  # story_hash -> (dt, prec, source)
    raw_html_cache = {}  # story_hash -> raw decoded html

    # Step A: Fetch live HTML in parallel so Layer 1 structured metadata (JSON-LD @graph, <meta>,
    # Substack/LessWrong scripts, <time>, semantic containers) always gets priority over heuristics,
    # falling back cleanly to URL + stored story_content when a site has no structured date or blocks fetch.
    still_unresolved = []
    year_fallbacks = {}
    last_modified_fallbacks = {}

    from apps.timeless.ingest import (
        MAX_ARTICLE_HTML_BYTES,
        read_bounded_response_bytes,
        strip_oversized_data_uris,
    )

    def _resolve_deterministic(story):
        raw_html = ""
        last_mod_dt = None
        url_dt, url_prec, url_src = extract_date_from_url(story.story_permalink)
        try:
            resp = safe_requests_get(
                story.story_permalink,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
                timeout=timeout,
                allow_redirects=True,
                stream=True,
            )
            raw_bytes, too_large = (
                read_bounded_response_bytes(resp, MAX_ARTICLE_HTML_BYTES)
                if resp.status_code == 200
                else (b"", False)
            )
            if resp.status_code != 200:
                try:
                    resp.close()
                except Exception:
                    pass
            if resp.status_code == 200 and raw_bytes and not too_large:
                lm_header = resp.headers.get("Last-Modified") or ""
                if lm_header:
                    lm_parsed, _ = parse_date_string(lm_header)
                    if lm_parsed and (cutoff is None or lm_parsed < cutoff - datetime.timedelta(days=3)):
                        last_mod_dt = lm_parsed
                raw_html = strip_oversized_data_uris(
                    _decode_html_bytes(
                        raw_bytes,
                        encoding=resp.encoding,
                        content_type=resp.headers.get("Content-Type") or "",
                    )
                )
                soup = BeautifulSoup(raw_html, "lxml")
                dt, prec, src = extract_published_date(
                    soup,
                    url=resp.url or story.story_permalink,
                    article_html=story.story_content or "",
                    raw_html=raw_html,
                    title=story.story_title or "",
                )
                if dt and _is_plausible_backfill_date(dt, src, cutoff):
                    if src == "url" and prec == "year":
                        return story, raw_html, None, (dt, prec, src), last_mod_dt
                    return story, raw_html, (dt, prec, src), None, last_mod_dt
        except (UnsafeUrlError, requests.RequestException, Exception):
            pass

        # Live fetch failed or found nothing: try URL (day/month) and stored story_content dateline
        if url_dt and url_prec in ("day", "month") and _is_plausible_backfill_date(url_dt, url_src, cutoff):
            return story, raw_html, (url_dt, url_prec, url_src), None, last_mod_dt

        body_dt, body_prec, body_src = extract_date_from_article_text(
            story.story_content or "", title=story.story_title or ""
        )
        if body_dt and _is_plausible_backfill_date(body_dt, body_src, cutoff):
            return story, raw_html, (body_dt, body_prec, body_src), None, last_mod_dt

        year_fb = (url_dt, url_prec, url_src) if url_dt else None
        return story, raw_html, None, year_fb, last_mod_dt

    max_w = max(1, min(int(workers or 1), len(targets), 16))
    with ThreadPoolExecutor(max_workers=max_w) as executor:
        futures = [executor.submit(_resolve_deterministic, s) for s in targets]
        for fut in as_completed(futures):
            story, raw_html, found, y_fb, lm_dt = fut.result()
            if raw_html:
                raw_html_cache[story.story_hash] = raw_html
            if lm_dt is not None:
                last_modified_fallbacks[story.story_hash] = lm_dt
            if found:
                resolved[story.story_hash] = found
            else:
                still_unresolved.append(story)
                if y_fb:
                    year_fallbacks[story.story_hash] = y_fb

    # Step C: RSS / Atom feed matching (including common feed paths like /atom.xml) + XML sitemaps
    if still_unresolved:
        feed_ids = list({int(s.story_feed_id) for s in still_unresolved if s.story_feed_id})
        feed_addr_by_id = {
            f.pk: f.feed_address
            for f in Feed.objects.filter(pk__in=feed_ids).only("pk", "feed_address")
            if f.feed_address and f.feed_address.startswith(("http://", "https://"))
        }
        rss_urls = []
        story_rss_urls = {}
        probed_origins = set()
        for s in still_unresolved:
            u = feed_addr_by_id.get(int(s.story_feed_id)) or s.discovered_feed_url or ""
            if u.startswith(("http://", "https://")):
                rss_urls.append(u)
                story_rss_urls[s.story_hash] = [u]
            else:
                parsed = urlparse(s.story_permalink)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    origin = f"{parsed.scheme}://{parsed.netloc}"
                    origin_feeds = [
                        origin + path
                        for path in ("/atom.xml", "/feed.xml", "/rss.xml", "/feed/", "/index.xml")
                    ]
                    story_rss_urls[s.story_hash] = origin_feeds
                    if origin not in probed_origins:
                        probed_origins.add(origin)
                        rss_urls.extend(origin_feeds)
        by_url, by_feed_title = fetch_rss_feed_dates(rss_urls, workers=min(workers, 10), timeout=timeout)
        next_unresolved = []
        for s in still_unresolved:
            canon = canonicalize_url(s.story_permalink)
            tkey = _normalize_title_key(s.story_title)
            dt = by_url.get(canon)
            if dt is None and tkey:
                for feed_url in story_rss_urls.get(s.story_hash, ()):
                    dt = by_feed_title.get((feed_url, tkey))
                    if dt is not None:
                        break
            if dt and _is_plausible_backfill_date(dt, "rss", cutoff):
                resolved[s.story_hash] = (dt, "day", "rss")
            else:
                next_unresolved.append(s)
        still_unresolved = next_unresolved

    if still_unresolved:
        sm_dates = fetch_sitemap_dates(
            [s.story_permalink for s in still_unresolved], workers=min(workers, 8), timeout=timeout
        )
        next_unresolved = []
        for s in still_unresolved:
            dt = sm_dates.get(canonicalize_url(s.story_permalink))
            if dt and _is_plausible_backfill_date(dt, "sitemap", cutoff):
                resolved[s.story_hash] = (dt, "day", "sitemap")
            else:
                next_unresolved.append(s)
        still_unresolved = next_unresolved

    # Step D: Claude Haiku intelligence fallback for remaining stories
    if still_unresolved and use_haiku:
        haiku_items = [
            {
                "story_hash": s.story_hash,
                "url": s.story_permalink,
                "title": s.story_title or "",
                "author": s.story_author_name or "",
                "site_name": s.site_name or s.site_domain or "",
                "plain_text": strip_html_text(s.story_content or ""),
                "raw_html": raw_html_cache.get(s.story_hash, ""),
            }
            for s in still_unresolved
        ]
        haiku_found = extract_dates_with_haiku(haiku_items, workers=min(workers, 6))
        next_unresolved = []
        for s in still_unresolved:
            hit = haiku_found.get(s.story_hash)
            if hit:
                dt, prec, _ev = hit
                if _is_plausible_backfill_date(dt, "haiku", cutoff):
                    resolved[s.story_hash] = (dt, prec, "haiku")
                    continue
            next_unresolved.append(s)
        still_unresolved = next_unresolved

    # Step E: Apply any year-only URL fallback we saved earlier before Wayback
    next_unresolved = []
    for s in still_unresolved:
        y_fb = year_fallbacks.get(s.story_hash)
        if y_fb and _is_plausible_backfill_date(y_fb[0], y_fb[2], cutoff):
            resolved[s.story_hash] = y_fb
        else:
            next_unresolved.append(s)
    still_unresolved = next_unresolved

    # Step F: Wayback Machine CDX first-seen snapshot fallback (serial + polite pacing to avoid 429/refusal)
    if still_unresolved and use_wayback:
        import time

        next_unresolved = []
        for idx, s in enumerate(still_unresolved):
            if idx > 0:
                time.sleep(0.8)
            dt, prec, src = extract_date_from_wayback(s.story_permalink, timeout=max(timeout, 20))
            if dt and _is_plausible_backfill_date(dt, src, cutoff):
                resolved[s.story_hash] = (dt, prec, src)
            else:
                next_unresolved.append(s)
        still_unresolved = next_unresolved

    # Step G: Older HTTP Last-Modified header fallback (only when clearly predating crawl cutoff)
    if still_unresolved:
        next_unresolved = []
        for s in still_unresolved:
            lm_dt = last_modified_fallbacks.get(s.story_hash)
            if lm_dt and _is_plausible_backfill_date(lm_dt, "http_last_modified", cutoff):
                resolved[s.story_hash] = (lm_dt, "day", "http_last_modified")
            else:
                next_unresolved.append(s)
        still_unresolved = next_unresolved

    # Persist resolved dates
    updated = 0
    for story in targets:
        hit = resolved.get(story.story_hash)
        if not hit:
            stats["unresolved"] += 1
            continue
        dt, prec, src = hit
        stats[src] += 1
        if not dry_run:
            story.story_date = dt
            story.updated_at = datetime.datetime.utcnow()
            story.save()
            updated += 1
        else:
            updated += 1

    logging.debug(
        f" ---> Timeless date backfill complete: targeted={len(targets)} updated={updated} "
        f"sources={dict(stats)}"
    )
    return {
        "targeted": len(targets),
        "updated": updated,
        "unresolved": stats.get("unresolved", 0),
        "sources": dict(stats),
    }
