"""apps/timeless/ingest.py: Dual sourcing and publisher extraction for Timeless Reads.

Sources essays from:
  1. flaneur.sdan.io's sanctioned public index API (/api/public/v1/links) — URLs
     and metadata only; full readable article text is always fetched directly
     from the original publisher URL via NewsBlur's own extractor.
  2. NewsBlur's own evergreen archive (high-save MStarredStory, commented
     MSharedStory, and Good Reads / Long Reads stories).
  3. 1–2 hop outbound essay links discovered inside already-ingested high-save
     essays.
"""

import datetime
import json
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, urlparse

import redis
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.utils.encoding import smart_str

from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.rss_feeds.text_importer import (
    is_blocked_response,
    is_google_consent_text,
    is_google_consent_url,
)
from apps.timeless.models import (
    MTimelessStory,
    canonicalize_url,
    compute_timeless_story_hash,
    estimate_reading_minutes,
    extract_domain,
    resolve_feed_for_domain,
    strip_html_text,
)
from apps.timeless.taxonomy import subject_to_theme_and_name
from utils import log as logging
from utils.url_safety import UnsafeUrlError, safe_requests_get
from vendor import readability
from vendor.readability.readability import Unparseable

FLANEUR_LINKS_URL = "https://flaneur.sdan.io/api/public/v1/links"
FLANEUR_CURSOR_REDIS_KEY = "timeless:flaneur_sync_cursor"

USER_AGENT = "NewsBlur Timeless Reads Fetcher (+https://newsblur.com)"

# Domains excluded when crawling outbound essay links (social, wikis, aggregators, login walls).
NON_ESSAY_DOMAINS = frozenset(
    {
        "twitter.com",
        "x.com",
        "facebook.com",
        "instagram.com",
        "linkedin.com",
        "youtube.com",
        "youtu.be",
        "tiktok.com",
        "reddit.com",
        "news.ycombinator.com",
        "github.com",
        "gitlab.com",
        "en.wikipedia.org",
        "wikipedia.org",
        "amazon.com",
        "amzn.to",
        "goodreads.com",
        "google.com",
        "docs.google.com",
        "drive.google.com",
        "apple.com",
        "apps.apple.com",
        "play.google.com",
        "spotify.com",
        "podcasts.apple.com",
        "arxiv.org",
        "doi.org",
        "mailto",
        "t.co",
        "bit.ly",
        "tinyurl.com",
        "web.archive.org",
        "flaneur.sdan.io",
        "readforever.sdan.io",
        "curius.app",
    }
)

NON_ARTICLE_EXTENSIONS = (
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".svg",
    ".mp3",
    ".mp4",
    ".mov",
    ".zip",
    ".gz",
    ".tar",
    ".xml",
    ".json",
    ".csv",
    ".css",
    ".js",
)


def is_candidate_essay_url(raw_url):
    """True if URL looks like a fetchable HTML essay rather than a binary, home page, or social link."""
    canon = canonicalize_url(raw_url)
    if not canon:
        return False
    parsed = urlparse(canon)
    domain = extract_domain(canon)
    if not domain or domain in NON_ESSAY_DOMAINS:
        return False
    if any(domain.endswith("." + blocked) for blocked in NON_ESSAY_DOMAINS):
        return False
    path = (parsed.path or "/").lower()
    if path in ("", "/", "/about", "/contact", "/archive", "/archives", "/login", "/signup", "/subscribe"):
        return False
    if any(path.endswith(ext) for ext in NON_ARTICLE_EXTENSIONS):
        return False
    return True


def upsert_timeless_candidate(
    url,
    title="",
    source="flaneur",
    external_id=None,
    flaneur_saves=None,
    newsblur_saves=None,
    words=None,
    subject_id=None,
    site_name=None,
    story_date=None,
    existing_mstory=None,
):
    """Create or merge an MTimelessStory candidate deduplicated by canonical URL."""
    canon_url = canonicalize_url(url)
    if not canon_url:
        return None, False

    domain = extract_domain(canon_url)
    if not domain:
        return None, False

    existing = MTimelessStory.objects(story_permalink=canon_url).first()
    if existing:
        changed = False
        if flaneur_saves is not None and int(flaneur_saves) > int(existing.flaneur_saves or 0):
            existing.flaneur_saves = int(flaneur_saves)
            changed = True
        if newsblur_saves is not None and int(newsblur_saves) > int(existing.newsblur_saves or 0):
            existing.newsblur_saves = int(newsblur_saves)
            changed = True
        if external_id and not existing.external_id:
            existing.external_id = external_id
            changed = True
        if changed:
            existing.sync_derived_fields()
            existing.save()
        return existing, False

    # Check if NewsBlur already has an MStory with this permalink
    mstory = existing_mstory
    if mstory is None:
        mstory = MStory.objects(story_permalink=canon_url).order_by().first()

    if mstory:
        feed_id = int(mstory.story_feed_id)
        story_hash = mstory.story_hash
        story_guid = mstory.story_guid
        feed = Feed.objects.filter(pk=feed_id).only("pk", "feed_title").first()
        resolved_site_name = site_name or (feed.feed_title if feed else domain)
    else:
        feed = resolve_feed_for_domain(domain, site_name=site_name)
        if not feed:
            return None, False
        feed_id = int(feed.pk)
        story_hash = compute_timeless_story_hash(feed_id, canon_url)
        # Guard against rare 6-hex collision on the same feed
        if MTimelessStory.objects(story_hash=story_hash).first():
            return MTimelessStory.objects(story_hash=story_hash).first(), False
        story_guid = canon_url
        resolved_site_name = site_name or feed.feed_title or domain

    theme_slug, subject_name = subject_to_theme_and_name(subject_id)
    doc = MTimelessStory(
        story_hash=story_hash,
        story_feed_id=feed_id,
        story_guid=story_guid,
        story_permalink=canon_url,
        story_title=(title or (mstory.story_title if mstory else domain))[:1024],
        story_author_name=(mstory.story_author_name if mstory else "") or "",
        story_date=story_date or (mstory.story_date if mstory else None) or datetime.datetime.utcnow(),
        source=source,
        external_id=external_id,
        site_domain=domain,
        site_name=resolved_site_name,
        flaneur_saves=int(flaneur_saves or 0),
        newsblur_saves=int(newsblur_saves or 0),
        word_count=int(words or 0),
        theme=theme_slug or "society",
        subtopics=[subject_name] if subject_name else [],
        topic_id=int(subject_id) if subject_id is not None else 0,
    )

    # Reuse already-fetched NewsBlur story content when substantial
    if mstory and mstory.story_content_z:
        doc.story_content_z = mstory.story_content_z
        plain = strip_html_text(doc.story_content)
        wc = len(plain.split())
        if wc >= 250:
            doc.word_count = wc
            doc.opening_chars = min(len(plain), 900)
            doc.image_urls = list(mstory.image_urls or [])[:10]
            doc.fetch_status = "fetched"

    doc.sync_derived_fields()
    doc.save()
    return doc, True


def sync_flaneur_index(limit=2000, min_words=350, min_saves=0, reset_cursor=False, session=None):
    """Pull URL + metadata candidates from flaneur.sdan.io/api/public/v1/links.

    Only uses the public index endpoint sanctioned by flaneur.sdan.io/terms;
    full article bodies are fetched later directly from each original publisher.
    """
    r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    cursor = None if reset_cursor else r.get(FLANEUR_CURSOR_REDIS_KEY)
    if isinstance(cursor, bytes):
        cursor = cursor.decode("utf-8")

    http = session or requests.Session()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    created_count = 0
    updated_count = 0
    scanned = 0
    pages = 0

    while created_count + updated_count < limit:
        params = {"limit": 100}
        if cursor:
            params["after"] = cursor
        resp = http.get(FLANEUR_LINKS_URL, params=params, headers=headers, timeout=20)
        resp.raise_for_status()
        payload = resp.json()
        items = payload.get("items") or []
        if not items:
            r.delete(FLANEUR_CURSOR_REDIS_KEY)
            break

        pages += 1
        for item in items:
            scanned += 1
            if item.get("category") not in ("clean_article", "short_page"):
                continue
            words = int(item.get("words") or 0)
            saves = int(item.get("saves") or 0)
            if words < min_words or saves < min_saves:
                continue
            url = item.get("url")
            if not is_candidate_essay_url(url):
                continue
            doc, created = upsert_timeless_candidate(
                url=url,
                title=item.get("title") or "",
                source="flaneur",
                external_id=item.get("id"),
                flaneur_saves=saves,
                words=words,
                subject_id=item.get("subject"),
            )
            if doc:
                if created:
                    created_count += 1
                else:
                    updated_count += 1
            if created_count + updated_count >= limit:
                break

        next_cursor = payload.get("nextCursor")
        if not next_cursor or next_cursor == cursor:
            r.delete(FLANEUR_CURSOR_REDIS_KEY)
            break
        cursor = next_cursor
        r.set(FLANEUR_CURSOR_REDIS_KEY, cursor)

    logging.debug(
        f" ---> Timeless Flaneur sync: {created_count} created, {updated_count} merged "
        f"({scanned} scanned across {pages} pages)"
    )
    return {"created": created_count, "updated": updated_count, "scanned": scanned, "cursor": cursor}


def sync_newsblur_evergreen(limit=500, min_saves=2, min_words=450):
    """Ingest high-save evergreen stories from NewsBlur's own MStarredStory and Good/Long Reads."""
    from apps.statistics.rtrending import RTrendingStory

    created_count = 0
    updated_count = 0

    # 1. Pull Good Reads and Long Reads hashes from Redis
    r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    trending_hashes = []
    for key in (RTrendingStory.GOOD_READS_KEY, RTrendingStory.LONG_READS_KEY):
        raw = r_stats.zrevrange(key, 0, min(limit, 500) - 1)
        for member in raw:
            h = member.decode("utf-8") if isinstance(member, bytes) else member
            if h not in trending_hashes:
                trending_hashes.append(h)

    if trending_hashes:
        mstories = MStory.objects(story_hash__in=trending_hashes).order_by()
        for mstory in mstories:
            if created_count + updated_count >= limit:
                break
            if not is_candidate_essay_url(mstory.story_permalink):
                continue
            plain = strip_html_text(mstory.story_content)
            wc = len(plain.split())
            if wc < min_words:
                continue
            doc, created = upsert_timeless_candidate(
                url=mstory.story_permalink,
                title=mstory.story_title,
                source="newsblur",
                newsblur_saves=max(min_saves, 3),
                words=wc,
                story_date=mstory.story_date,
                existing_mstory=mstory,
            )
            if doc:
                if created:
                    created_count += 1
                else:
                    updated_count += 1

    # 2. Aggregate most-starred stories across NewsBlur's MStarredStory archive
    remaining = limit - (created_count + updated_count)
    if remaining > 0:
        pipeline = [
            {"$match": {"story_permalink": {"$exists": True, "$ne": ""}}},
            {
                "$group": {
                    "_id": "$story_hash",
                    "saves": {"$sum": 1},
                    "permalink": {"$first": "$story_permalink"},
                    "title": {"$first": "$story_title"},
                    "story_date": {"$first": "$story_date"},
                }
            },
            {"$match": {"saves": {"$gte": min_saves}}},
            {"$sort": {"saves": -1}},
            {"$limit": remaining * 2},
        ]
        for row in MStarredStory._get_collection().aggregate(pipeline, allowDiskUse=True):
            if created_count + updated_count >= limit:
                break
            permalink = row.get("permalink")
            if not is_candidate_essay_url(permalink):
                continue
            mstory = MStory.objects(story_hash=row["_id"]).order_by().first()
            doc, created = upsert_timeless_candidate(
                url=permalink,
                title=row.get("title") or "",
                source="newsblur",
                newsblur_saves=int(row["saves"]),
                story_date=row.get("story_date"),
                existing_mstory=mstory,
            )
            if doc:
                if created:
                    created_count += 1
                else:
                    updated_count += 1

    logging.debug(f" ---> Timeless NewsBlur sync: {created_count} created, {updated_count} merged")
    return {"created": created_count, "updated": updated_count}


def crawl_outbound_links(limit=500, min_inbound=2, seed_limit=500):
    """Discover new essay candidates via 1-hop outbound links shared across top fetched essays."""
    seed_stories = (
        MTimelessStory.objects(fetch_status="fetched", is_active=True)
        .order_by("-saves_count")
        .only("story_permalink", "site_domain", "story_content_z")
        .limit(seed_limit)
    )

    inbound_sources = {}
    link_titles = {}
    for story in seed_stories:
        html = story.story_content
        if not html:
            continue
        soup = BeautifulSoup(html, "lxml")
        source_domain = story.site_domain
        for a in soup.find_all("a", href=True):
            href = urljoin(story.story_permalink, a["href"].strip())
            if not is_candidate_essay_url(href):
                continue
            canon = canonicalize_url(href)
            target_domain = extract_domain(canon)
            if not target_domain or target_domain == source_domain:
                continue
            inbound_sources.setdefault(canon, set()).add(source_domain)
            anchor_text = " ".join(a.get_text(" ", strip=True).split())
            if anchor_text and len(anchor_text) >= 12 and canon not in link_titles:
                link_titles[canon] = anchor_text[:200]

    ranked = sorted(
        [(url, len(domains)) for url, domains in inbound_sources.items() if len(domains) >= min_inbound],
        key=lambda item: item[1],
        reverse=True,
    )

    created = 0
    for url, inbound_count in ranked[:limit]:
        if MTimelessStory.objects(story_permalink=url).first():
            continue
        doc, was_created = upsert_timeless_candidate(
            url=url,
            title=link_titles.get(url, extract_domain(url)),
            source="backlink",
        )
        if doc and was_created:
            doc.inbound_links = inbound_count
            doc.save()
            created += 1

    logging.debug(
        f" ---> Timeless outbound crawl: {created} new backlink candidates from {len(ranked)} links"
    )
    return {"created": created, "candidates_found": len(ranked)}


def extract_readable_article(url, html_bytes, encoding=None):
    """Extract clean article HTML, title, author, RSS link, and images from raw publisher HTML."""
    decoded = smart_str(html_bytes, encoding=encoding or "utf-8", errors="replace")
    soup = BeautifulSoup(decoded, "lxml")

    discovered_feed_url = ""
    for link in soup.find_all("link", rel=True, href=True):
        rel_vals = [r.lower() for r in (link.get("rel") or [])]
        link_type = (link.get("type") or "").lower()
        if "alternate" in rel_vals and ("rss" in link_type or "atom" in link_type):
            discovered_feed_url = urljoin(url, link["href"].strip())
            break

    author = ""
    for meta_key in (
        {"name": "author"},
        {"property": "article:author"},
        {"name": "twitter:creator"},
    ):
        tag = soup.find("meta", attrs=meta_key)
        if tag and tag.get("content"):
            author = tag["content"].strip()[:200]
            break

    site_name = ""
    og_site = soup.find("meta", attrs={"property": "og:site_name"})
    if og_site and og_site.get("content"):
        site_name = og_site["content"].strip()[:200]

    published_at = _extract_published_date(soup)

    doc = readability.Document(decoded, url=url, positive_keywords="post,entry,article,essay,content")
    summary_html = doc.summary(html_partial=True)
    og_title = soup.find("meta", attrs={"property": "og:title"})
    h1 = soup.find("h1")
    title = (
        (og_title.get("content") if og_title and og_title.get("content") else "")
        or (h1.get_text(" ", strip=True) if h1 else "")
        or (doc.title() or "")
    ).strip()

    content_soup = BeautifulSoup(summary_html, "lxml")
    image_urls = []
    for img in content_soup.find_all("img", src=True):
        src = urljoin(url, img["src"].strip())
        if src.startswith(("http://", "https://")) and src not in image_urls:
            image_urls.append(src)
        if len(image_urls) >= 6:
            break

    plain = strip_html_text(summary_html)
    word_count = len(plain.split())
    return {
        "title": title,
        "content": summary_html,
        "author": author,
        "site_name": site_name,
        "published_at": published_at,
        "discovered_feed_url": discovered_feed_url,
        "image_urls": image_urls,
        "word_count": word_count,
        "opening_chars": min(len(plain), 900),
        "plain_text": plain,
    }


def _parse_iso_date(raw):
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", cleaned)
    if not m:
        return None
    try:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1990 <= year <= datetime.datetime.utcnow().year + 1:
            return datetime.datetime(year, month, day)
    except ValueError:
        return None
    return None


def _extract_published_date(soup):
    """Best-effort extraction of an essay's real publication date from meta/JSON-LD/<time>."""
    for attrs in (
        {"property": "article:published_time"},
        {"name": "article:published_time"},
        {"property": "og:published_time"},
        {"name": "date"},
        {"name": "pubdate"},
        {"name": "DC.date.issued"},
    ):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            dt = _parse_iso_date(tag["content"])
            if dt:
                return dt

    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            payload = json.loads(script.string or "")
        except ValueError:
            continue
        items = payload if isinstance(payload, list) else [payload]
        for obj in items:
            if isinstance(obj, dict):
                for key in ("datePublished", "dateCreated"):
                    dt = _parse_iso_date(obj.get(key))
                    if dt:
                        return dt

    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag:
        dt = _parse_iso_date(time_tag.get("datetime"))
        if dt:
            return dt
    return None


def fetch_story_content(story, timeout=15):
    """Fetch and extract readable HTML for one MTimelessStory directly from its publisher URL."""
    url = story.story_permalink
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    try:
        resp = safe_requests_get(url, headers=headers, timeout=timeout, allow_redirects=True)
    except UnsafeUrlError:
        story.fetch_status = "blocked"
        story.is_active = False
        story.save()
        return "blocked"
    except requests.RequestException:
        story.fetch_status = "failed"
        story.is_active = False
        story.save()
        return "failed"

    if is_blocked_response(resp) or is_google_consent_url(resp.url):
        story.fetch_status = "blocked"
        story.is_active = False
        story.save()
        return "blocked"

    if resp.status_code != 200 or not resp.content:
        story.fetch_status = "failed"
        story.is_active = False
        story.save()
        return "failed"

    content_type = (resp.headers.get("Content-Type") or "").lower()
    if (
        content_type
        and "html" not in content_type
        and "xml" not in content_type
        and "text/plain" not in content_type
    ):
        story.fetch_status = "non_article"
        story.is_active = False
        story.save()
        return "non_article"

    try:
        extracted = extract_readable_article(resp.url or url, resp.content, encoding=resp.encoding)
    except (Unparseable, ValueError, TypeError):
        story.fetch_status = "non_article"
        story.is_active = False
        story.save()
        return "non_article"

    if is_google_consent_text(extracted["plain_text"]):
        story.fetch_status = "blocked"
        story.is_active = False
        story.save()
        return "blocked"

    if extracted["word_count"] < 200:
        story.fetch_status = "non_article"
        story.is_active = False
        story.save()
        return "non_article"

    if extracted["title"] and (not story.story_title or story.story_title == story.site_domain):
        story.story_title = extracted["title"][:1024]
    if extracted["author"] and not story.story_author_name:
        story.story_author_name = extracted["author"]
    if extracted["site_name"]:
        story.site_name = extracted["site_name"]
    if extracted["discovered_feed_url"]:
        story.discovered_feed_url = extracted["discovered_feed_url"]
    if extracted.get("published_at"):
        story.story_date = extracted["published_at"]

    story.story_content = extracted["content"]
    story.image_urls = extracted["image_urls"]
    story.word_count = extracted["word_count"]
    story.reading_minutes = estimate_reading_minutes(extracted["word_count"])
    story.opening_chars = extracted["opening_chars"]
    story.fetch_status = "fetched"
    story.sync_derived_fields()
    story.save()
    return "fetched"


def fetch_pending_stories(limit=200, timeout=15, workers=10):
    """Fetch readable content for pending MTimelessStory documents concurrently, highest saves first."""
    counts = Counter()
    pending = list(
        MTimelessStory.objects(fetch_status="pending").order_by("-saves_count", "-inbound_links").limit(limit)
    )
    if not pending:
        return {}
    max_workers = max(1, min(int(workers or 1), len(pending), 32))
    if max_workers == 1:
        for story in pending:
            counts[fetch_story_content(story, timeout=timeout)] += 1
    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(fetch_story_content, story, timeout) for story in pending]
            for fut in as_completed(futures):
                try:
                    counts[fut.result()] += 1
                except Exception:
                    counts["failed"] += 1
    logging.debug(f" ---> Timeless fetch batch complete ({max_workers} workers): {dict(counts)}")
    return dict(counts)
