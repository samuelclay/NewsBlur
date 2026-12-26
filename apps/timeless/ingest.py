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

import base64
import datetime
import hashlib
import json
import os
import re
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
from urllib.parse import unquote, urljoin, urlparse, urlunparse

import redis
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.utils.encoding import smart_str
from PIL import Image, ImageDraw, ImageFont

from apps.rss_feeds.models import Feed, MFeedIcon, MStarredStory, MStory
from apps.rss_feeds.text_importer import is_blocked_response, is_google_consent_text, is_google_consent_url
from apps.timeless.models import (
    PATH_HOSTED_PUBLISHER_DOMAINS,
    MTimelessStory,
    canonicalize_url,
    compute_timeless_story_hash,
    estimate_reading_minutes,
    extract_domain,
    is_public_adoptable_feed,
    resolve_feed_for_domain,
    sanitize_article_html,
    sanitize_image_url,
    sanitize_plain_text,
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


def _read_mstory_html(mstory):
    """Return decompressed HTML from an MStory (story_content_z is preferred over story_content)."""
    if not mstory:
        return ""
    if getattr(mstory, "story_content_z", None):
        try:
            return smart_str(zlib.decompress(mstory.story_content_z))
        except zlib.error:
            pass
    return getattr(mstory, "story_content", None) or ""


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


def _legacy_permalink_candidates(raw_url, canon_url):
    """Return canonical + legacy stored permalink variants so canonicalizer upgrades never duplicate rows."""
    candidates = [canon_url]
    if "%27" in canon_url:
        candidates.append(canon_url.replace("%27", "'"))
    try:
        cp = urlparse(canon_url)
        # Prior canonicalizer stored unencoded UTF-8 characters (e.g. /café) and raw %xx escapes.
        utf8_path = unquote(cp.path or "/")
        if utf8_path != (cp.path or "/"):
            candidates.append(urlunparse((cp.scheme, cp.netloc, utf8_path, "", cp.query, "")))
        rp = urlparse((raw_url or "").strip())
        raw_path = rp.path or "/"
        if raw_path != "/" and raw_path.endswith("/"):
            raw_path = raw_path.rstrip("/")
        raw_variant = urlunparse((cp.scheme, cp.netloc, raw_path, "", cp.query, ""))
        if raw_variant and raw_variant not in candidates:
            candidates.append(raw_variant)
    except ValueError:
        pass
    seen = []
    for item in candidates:
        if not item or item in seen:
            continue
        # apps/timeless/ingest.py: Never match a legacy variant that canonicalizes to a
        # different URL (e.g. unquoting %2F in /essays/a%2Fb into /essays/a/b).
        if item != canon_url and canonicalize_url(item) != canon_url:
            continue
        seen.append(item)
    return seen


MSTORY_CANON_SCAN_WINDOW = 500
MSTORY_LOOKUP_FIELDS = (
    "story_hash",
    "story_feed_id",
    "story_guid",
    "story_permalink",
    "story_author_name",
    "story_title",
    "story_date",
)


def _hydrate_matched_mstory(cand):
    """Reload only the single matched MStory with body/image fields via unique story_hash."""
    if not cand or not getattr(cand, "story_hash", None):
        return cand
    if getattr(cand, "story_content_z", None) or getattr(cand, "story_content", None):
        return cand
    return (
        MStory.objects(story_feed_id=cand.story_feed_id, story_hash=cand.story_hash)
        .only(*MSTORY_LOOKUP_FIELDS, "story_content_z", "story_content", "image_urls")
        .first()
        or cand
    )


def _find_matching_mstory(feed_id, raw_url, canon_url, story_date=None, domain_cache=None):
    """Find a live MStory in `feed_id` matching `canon_url` using only indexed MStory queries.

    MStory indexes `(story_feed_id, -story_date)` and unique `story_hash` (`story_permalink` is
    not indexed). We therefore resolve in three indexed tiers without ever running an unindexed
    full-history permalink scan:
      1. Unique `story_hash__in` lookup for URL-based RSS GUID variants (covers full history in O(1)).
      2. Bounded `(story_feed_id, -story_date)` date-window lookup when `story_date` is known
         (covers old essays with non-URL GUIDs in <=50 docs).
      3. Bounded newest-`MSTORY_CANON_SCAN_WINDOW` scan cached once per feed in `domain_cache`
         (covers recent essays with tracking-param URLs or non-URL GUIDs in O(1) after first miss).
    """
    if not feed_id or not canon_url:
        return None

    feed_maps = domain_cache.setdefault("__mstory_canon_map__", {}) if domain_cache is not None else None
    cached_feed_map = feed_maps.get(feed_id) if feed_maps is not None else None
    if cached_feed_map is not None:
        hit = cached_feed_map.get(canon_url)
        if hit is not None:
            return _hydrate_matched_mstory(hit)

    variants = list(_legacy_permalink_candidates(raw_url, canon_url))
    if raw_url and raw_url not in variants:
        variants.append(raw_url)

    expanded = []
    for v in variants:
        if v not in expanded:
            expanded.append(v)
        try:
            vp = urlparse(v)
            path = vp.path or "/"
            alt_paths = [path]
            if path != "/" and not path.endswith("/"):
                alt_paths.append(path + "/")
            elif path != "/" and path.endswith("/"):
                alt_paths.append(path.rstrip("/"))
            schemes = [vp.scheme, "http" if vp.scheme == "https" else "https"]
            host = vp.netloc
            hosts = [host]
            if host.startswith("www."):
                hosts.append(host[4:])
            else:
                hosts.append("www." + host)
            for sc in schemes:
                for h in hosts:
                    for p in alt_paths:
                        cand = urlunparse((sc, h, p, "", vp.query, ""))
                        if cand not in expanded and canonicalize_url(cand) == canon_url:
                            expanded.append(cand)
        except ValueError:
            continue

    # Tier 1: O(1) lookup on the unique `story_hash` index for URL-based RSS GUIDs across full history.
    candidate_hashes = list({MStory.feed_guid_hash_unsaved(feed_id, v) for v in expanded})
    if candidate_hashes:
        for cand in (
            MStory.objects(story_feed_id=feed_id, story_hash__in=candidate_hashes)
            .only(*MSTORY_LOOKUP_FIELDS)
            .order_by("-story_date")
        ):
            if (cand.story_permalink and canonicalize_url(cand.story_permalink) == canon_url) or (
                cand.story_guid and canonicalize_url(cand.story_guid) == canon_url
            ):
                return _hydrate_matched_mstory(cand)

    # Tier 2: Bounded `(story_feed_id, -story_date)` lookups centered on `story_date` (25 closest
    # at/after + 25 closest before within ±14 days) so busy feeds publishing >50 stories between
    # `story_date` and `story_date + 14d` never push the matching essay past the slice limit.
    if isinstance(story_date, datetime.datetime):
        date_start = story_date - datetime.timedelta(days=14)
        date_end = story_date + datetime.timedelta(days=14)
        for queryset in (
            MStory.objects(
                story_feed_id=feed_id,
                story_date__gte=story_date,
                story_date__lte=date_end,
            )
            .only(*MSTORY_LOOKUP_FIELDS)
            .order_by("story_date")[:25],
            MStory.objects(
                story_feed_id=feed_id,
                story_date__lt=story_date,
                story_date__gte=date_start,
            )
            .only(*MSTORY_LOOKUP_FIELDS)
            .order_by("-story_date")[:25],
        ):
            for cand in queryset:
                if cand.story_permalink and canonicalize_url(cand.story_permalink) == canon_url:
                    return _hydrate_matched_mstory(cand)

    # Tier 3: Bounded newest-500 window cached once per feed inside `domain_cache`.
    if cached_feed_map is not None:
        return _hydrate_matched_mstory(cached_feed_map.get(canon_url))

    if feed_maps is not None:
        feed_map = {}
        for cand in (
            MStory.objects(story_feed_id=feed_id)
            .only(*MSTORY_LOOKUP_FIELDS)
            .order_by("-story_date")[:MSTORY_CANON_SCAN_WINDOW]
        ):
            if cand.story_permalink:
                cand_canon = canonicalize_url(cand.story_permalink)
                if cand_canon and cand_canon not in feed_map:
                    feed_map[cand_canon] = cand
        feed_maps[feed_id] = feed_map
        return _hydrate_matched_mstory(feed_map.get(canon_url))

    for cand in (
        MStory.objects(story_feed_id=feed_id)
        .only(*MSTORY_LOOKUP_FIELDS)
        .order_by("-story_date")[:MSTORY_CANON_SCAN_WINDOW]
    ):
        if cand.story_permalink and canonicalize_url(cand.story_permalink) == canon_url:
            return _hydrate_matched_mstory(cand)
    return None


def _is_url_derived_identity_fields(story_feed_id, story_hash, story_guid, story_permalink):
    """Return True when a Timeless story still uses a URL-derived hash/GUID rather than a distinct RSS GUID."""
    if not story_permalink:
        return True
    if story_guid and story_guid == story_permalink:
        return True
    if story_feed_id and story_hash:
        try:
            if story_hash == compute_timeless_story_hash(int(story_feed_id), story_permalink):
                return True
        except (TypeError, ValueError):
            pass
    return False


def _resolve_supplied_rss_identity(existing_mstory, existing_identity, canon_url):
    """Validate a supplied MStory or saved-story RSS identity against public adoptability rules."""
    if existing_mstory is not None:
        cand_feed = (
            Feed.objects.filter(pk=int(existing_mstory.story_feed_id))
            .only("pk", "feed_title", "feed_address", "feed_link", "branch_from_feed_id", "num_subscribers")
            .first()
        )
        if is_public_adoptable_feed(cand_feed):
            return {
                "feed": cand_feed,
                "feed_id": int(existing_mstory.story_feed_id),
                "story_hash": str(existing_mstory.story_hash),
                "story_guid": existing_mstory.story_guid or canon_url,
                "author_name": existing_mstory.story_author_name or "",
                "mstory": existing_mstory,
            }

    if existing_identity and existing_identity.get("story_feed_id") and existing_identity.get("story_hash"):
        # apps/timeless/ingest.py: When an evergreen MStarredStory's MStory has aged out,
        # preserve its original public feed/hash/GUID identity so existing saves, highlights,
        # shares, and read state stay attached instead of minting a replacement URL hash.
        cand_feed = (
            Feed.objects.filter(pk=int(existing_identity["story_feed_id"]))
            .only("pk", "feed_title", "feed_address", "feed_link", "branch_from_feed_id", "num_subscribers")
            .first()
        )
        if is_public_adoptable_feed(cand_feed):
            ident_hash = str(existing_identity["story_hash"])
            if ident_hash.startswith(f"{cand_feed.pk}:"):
                return {
                    "feed": cand_feed,
                    "feed_id": int(cand_feed.pk),
                    "story_hash": ident_hash,
                    "story_guid": existing_identity.get("story_guid") or canon_url,
                    "author_name": existing_identity.get("story_author_name") or "",
                    "mstory": None,
                }

    return None


def _should_reconcile_existing_identity(existing, supplied, domain):
    """Return True when an existing Timeless doc should adopt a validated RSS identity."""
    if not supplied:
        return False
    target_feed = supplied["feed"]
    target_feed_id = supplied["feed_id"]
    target_hash = supplied["story_hash"]
    if existing.story_hash == target_hash and existing.story_feed_id == target_feed_id:
        return False

    url_derived = _is_url_derived_identity_fields(
        existing.story_feed_id,
        existing.story_hash,
        existing.story_guid,
        existing.story_permalink,
    )
    if existing.story_feed_id == target_feed_id:
        return url_derived

    existing_feed = (
        Feed.objects.filter(pk=int(existing.story_feed_id))
        .only("pk", "feed_address", "feed_link", "branch_from_feed_id", "num_subscribers")
        .first()
        if existing.story_feed_id
        else None
    )
    if not is_public_adoptable_feed(existing_feed):
        return True
    if not url_derived:
        return False

    # Avoid letting an unrelated aggregator feed hijack a URL-GUID essay already on its publisher's feed.
    target_domain = extract_domain(target_feed.feed_link or target_feed.feed_address or "")
    existing_domain = extract_domain(existing_feed.feed_link or existing_feed.feed_address or "")
    return target_domain == domain or existing_domain != domain


def _migrate_saved_and_shared_stories(old_feed_id, old_hash, target_feed_id, target_hash, target_guid):
    """Migrate MStarredStory and MSharedStory copies from a URL-derived identity to a reconciled RSS identity.

    Returns True when all candidate copies completed without transient errors (permanent unrelated
    story_guid collisions are logged and skipped cleanly), and False when any lookup or write failed
    so the caller retains its durable MTimelessIdentityMigration record for retry.
    """
    if not old_feed_id or not old_hash or not target_feed_id or not target_hash or not target_guid:
        return True
    import time

    import mongoengine as mongo

    from apps.rss_feeds.models import MStarredStoryCounts
    from apps.social.models import MActivity, MSharedStory

    target_feed_id = int(target_feed_id)
    old_feed_id = int(old_feed_id)
    target_hash_suffix = target_hash.split(":", 1)[1] if ":" in target_hash else ""
    recount_user_ids = set()
    all_ok = True

    def _is_same_story_doc(candidate_doc, source_doc):
        if candidate_doc.story_hash == target_hash:
            return True
        if candidate_doc.story_feed_id == target_feed_id:
            return True
        cand_canon = canonicalize_url(candidate_doc.story_permalink or "")
        src_canon = canonicalize_url(source_doc.story_permalink or "")
        return bool(cand_canon and src_canon and cand_canon == src_canon)

    def _sync_shared_target_hash_redis(shared_doc):
        """Ensure Redis share/blurblog keys also exist under target_hash when it differs from feed_guid_hash."""
        try:
            r_main = redis.Redis(connection_pool=settings.REDIS_POOL)
            if target_hash_suffix:
                r_main.sadd(f"S:{target_feed_id}:{target_hash_suffix}", shared_doc.user_id)
                if shared_doc.has_comments:
                    r_main.sadd(f"C:{target_feed_id}:{target_hash_suffix}", shared_doc.user_id)
                else:
                    r_main.srem(f"C:{target_feed_id}:{target_hash_suffix}", shared_doc.user_id)
        except Exception as exc:
            logging.debug(
                f" ***> Timeless target shared Redis S/C sync failed (user={shared_doc.user_id}): {exc}"
            )
        try:
            r_hash = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            r_hash.sadd(f"B:{shared_doc.user_id}", target_hash)
            shared_dt = shared_doc.shared_date or datetime.datetime.utcnow()
            r_hash.zadd(f"zB:{shared_doc.user_id}", {target_hash: time.mktime(shared_dt.timetuple())})
            ttl_seconds = settings.DAYS_OF_STORY_HASHES * 24 * 60 * 60
            r_hash.expire(f"B:{shared_doc.user_id}", ttl_seconds)
            r_hash.expire(f"zB:{shared_doc.user_id}", ttl_seconds)
        except Exception as exc:
            logging.debug(
                f" ***> Timeless target shared Redis B/zB sync failed (user={shared_doc.user_id}): {exc}"
            )

    def _cleanup_old_shared_side_effects(
        uid,
        old_fid,
        old_guid,
        old_guid_hash,
        old_h,
        old_fg_hash,
        new_fid,
        new_guid,
        new_guid_hash,
        new_h,
        new_fg_hash,
    ):
        try:
            if (old_fid, old_guid) != (new_fid, new_guid):
                MActivity.remove_shared_story(user_id=uid, story_feed_id=old_fid, story_id=old_guid)
        except Exception as exc:
            logging.debug(f" ***> Timeless old shared MActivity cleanup failed (user={uid}): {exc}")
        keep_sc_pairs = {(new_fid, new_guid_hash)}
        if target_hash_suffix:
            keep_sc_pairs.add((new_fid, target_hash_suffix))
        try:
            r_main = redis.Redis(connection_pool=settings.REDIS_POOL)
            old_sc_pairs = set()
            if old_guid_hash:
                old_sc_pairs.add((old_fid, old_guid_hash))
            old_h_suffix = old_h.split(":", 1)[1] if old_h and ":" in old_h else ""
            if old_h_suffix:
                old_sc_pairs.add((old_fid, old_h_suffix))
            for stale_fid, stale_suffix in old_sc_pairs - keep_sc_pairs:
                r_main.srem(f"S:{stale_fid}:{stale_suffix}", uid)
                r_main.srem(f"C:{stale_fid}:{stale_suffix}", uid)
        except Exception as exc:
            logging.debug(f" ***> Timeless old shared Redis S/C cleanup failed (user={uid}): {exc}")
        keep_hashes = {h for h in (new_h, new_fg_hash) if h}
        try:
            r_hash = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            for stale_h in {h for h in (old_h, old_fg_hash) if h} - keep_hashes:
                r_hash.srem(f"B:{uid}", stale_h)
                r_hash.zrem(f"zB:{uid}", stale_h)
        except Exception as exc:
            logging.debug(f" ***> Timeless old shared Redis B/zB cleanup failed (user={uid}): {exc}")

    def _merge_starred_into(target_doc, source_doc):
        merged_tags = list(dict.fromkeys(list(target_doc.user_tags or []) + list(source_doc.user_tags or [])))
        merged_highlights = list(
            dict.fromkeys(list(target_doc.highlights or []) + list(source_doc.highlights or []))
        )
        target_doc.user_tags = merged_tags
        target_doc.highlights = merged_highlights
        if source_doc.user_notes:
            src_notes = source_doc.user_notes.strip()
            if not target_doc.user_notes:
                target_doc.user_notes = source_doc.user_notes
            elif src_notes and src_notes not in target_doc.user_notes:
                target_doc.user_notes = f"{target_doc.user_notes}\n\n{source_doc.user_notes}"
        if source_doc.original_text_z and not target_doc.original_text_z:
            target_doc.original_text_z = source_doc.original_text_z
        if source_doc.starred_date and (
            not target_doc.starred_date or source_doc.starred_date < target_doc.starred_date
        ):
            target_doc.starred_date = source_doc.starred_date
        target_doc.story_feed_id = target_feed_id
        target_doc.save()
        if target_doc.story_hash != target_hash:
            MStarredStory._get_collection().update_one(
                {"_id": target_doc.pk}, {"$set": {"story_hash": target_hash}}
            )
        source_doc.delete()
        recount_user_ids.add(source_doc.user_id)

    try:
        # apps/timeless/ingest.py: Query by story_hash (indexed on MStarredStory) instead of
        # scanning every save on a popular publisher feed via story_feed_id.
        old_starred = list(MStarredStory.objects(story_hash=old_hash, user_id__gt=0))
    except Exception as exc:
        all_ok = False
        logging.info(
            f" ***> Timeless starred lookup failed on identity reconcile ({old_hash}->{target_hash}): {exc}"
        )
        old_starred = []

    for starred in old_starred:
        # apps/timeless/ingest.py: NewsBlur reassigns unsaved copies to user_id=0; never migrate them.
        if not starred.user_id or starred.user_id <= 0:
            continue
        try:
            by_hash = MStarredStory.objects(user_id=starred.user_id, story_hash=target_hash).first()
            if by_hash and by_hash.pk != starred.pk:
                _merge_starred_into(by_hash, starred)
                continue
            by_guid = MStarredStory.objects(user_id=starred.user_id, story_guid=target_guid).first()
            if by_guid and by_guid.pk != starred.pk:
                if _is_same_story_doc(by_guid, starred):
                    _merge_starred_into(by_guid, starred)
                else:
                    logging.warning(
                        f" ***> Timeless starred migration skipped due to unrelated story_guid collision "
                        f"(user={starred.user_id}, {old_hash}->{target_hash}, guid={target_guid})"
                    )
                continue
            starred_old_guid = starred.story_guid
            starred_old_hash = starred.story_hash
            starred.story_feed_id = target_feed_id
            starred.story_guid = target_guid
            starred.story_hash = target_hash
            try:
                starred.save()
                if starred.story_hash != target_hash:
                    MStarredStory._get_collection().update_one(
                        {"_id": starred.pk}, {"$set": {"story_hash": target_hash}}
                    )
            except mongo.NotUniqueError:
                starred.story_feed_id = old_feed_id
                starred.story_guid = starred_old_guid
                starred.story_hash = starred_old_hash
                by_guid = MStarredStory.objects(user_id=starred.user_id, story_guid=target_guid).first()
                if by_guid and by_guid.pk != starred.pk:
                    if _is_same_story_doc(by_guid, starred):
                        _merge_starred_into(by_guid, starred)
                    else:
                        logging.warning(
                            f" ***> Timeless starred migration skipped due to concurrent unrelated "
                            f"story_guid collision (user={starred.user_id}, {old_hash}->{target_hash})"
                        )
                        continue
                else:
                    raise
            if old_feed_id != target_feed_id:
                recount_user_ids.add(starred.user_id)
        except Exception as exc:
            all_ok = False
            logging.info(
                f" ***> Timeless starred migration failed (user={starred.user_id}, {old_hash}->{target_hash}): {exc}"
            )

    for uid in recount_user_ids:
        try:
            MStarredStoryCounts.count_for_user(uid)
        except Exception as exc:
            logging.debug(f" ***> Timeless starred count rebuild failed (user={uid}): {exc}")

    def _merge_shared_into(target_doc, source_doc):
        t_old_fid = target_doc.story_feed_id
        t_old_guid = target_doc.story_guid
        t_old_guid_hash = target_doc.guid_hash
        t_old_hash = target_doc.story_hash
        t_old_fg_hash = target_doc.feed_guid_hash
        if source_doc.comments:
            src_comments = source_doc.comments.strip()
            if not target_doc.comments:
                target_doc.comments = source_doc.comments
                target_doc.has_comments = True
            elif src_comments and src_comments not in target_doc.comments:
                target_doc.comments = f"{target_doc.comments}\n\n{source_doc.comments}"
                target_doc.has_comments = True
        if source_doc.quote and not target_doc.quote:
            target_doc.quote = source_doc.quote
        existing_reply_ids = {r.reply_id for r in (target_doc.replies or []) if getattr(r, "reply_id", None)}
        merged_replies = list(target_doc.replies or [])
        for reply in source_doc.replies or []:
            rid = getattr(reply, "reply_id", None)
            if rid is None or rid not in existing_reply_ids:
                merged_replies.append(reply)
                if rid is not None:
                    existing_reply_ids.add(rid)
        target_doc.replies = merged_replies
        target_doc.has_replies = bool(merged_replies)
        target_doc.liking_users = list(
            dict.fromkeys(list(target_doc.liking_users or []) + list(source_doc.liking_users or []))
        )
        target_doc.posted_to_services = list(
            dict.fromkeys(
                list(target_doc.posted_to_services or []) + list(source_doc.posted_to_services or [])
            )
        )
        if source_doc.shared_date and (
            not target_doc.shared_date or source_doc.shared_date < target_doc.shared_date
        ):
            target_doc.shared_date = source_doc.shared_date
        target_doc.story_feed_id = target_feed_id
        target_doc.save()
        if target_doc.story_hash != target_hash:
            MSharedStory._get_collection().update_one(
                {"_id": target_doc.pk}, {"$set": {"story_hash": target_hash}}
            )
            _sync_shared_target_hash_redis(target_doc)
        _cleanup_old_shared_side_effects(
            target_doc.user_id,
            t_old_fid,
            t_old_guid,
            t_old_guid_hash,
            t_old_hash,
            t_old_fg_hash,
            target_doc.story_feed_id,
            target_doc.story_guid,
            target_doc.guid_hash,
            target_hash,
            target_doc.feed_guid_hash,
        )
        s_old_fid = source_doc.story_feed_id
        s_old_guid = source_doc.story_guid
        s_old_guid_hash = source_doc.guid_hash
        s_old_hash = source_doc.story_hash
        s_old_fg_hash = source_doc.feed_guid_hash
        source_doc.delete()
        _cleanup_old_shared_side_effects(
            source_doc.user_id,
            s_old_fid,
            s_old_guid,
            s_old_guid_hash,
            s_old_hash,
            s_old_fg_hash,
            target_doc.story_feed_id,
            target_doc.story_guid,
            target_doc.guid_hash,
            target_hash,
            target_doc.feed_guid_hash,
        )

    try:
        old_shared = list(
            MSharedStory.objects(story_feed_id=old_feed_id, story_hash=old_hash).hint([("story_hash", 1)])
        )
    except Exception as exc:
        all_ok = False
        logging.info(
            f" ***> Timeless shared lookup failed on identity reconcile ({old_hash}->{target_hash}): {exc}"
        )
        old_shared = []

    for shared in old_shared:
        if not shared.user_id or shared.user_id <= 0:
            continue
        try:
            by_hash = (
                MSharedStory.objects(user_id=shared.user_id, story_hash=target_hash)
                .hint([("story_hash", 1)])
                .first()
            )
            if by_hash and by_hash.pk != shared.pk:
                _merge_shared_into(by_hash, shared)
                continue
            by_guid = MSharedStory.objects(user_id=shared.user_id, story_guid=target_guid).first()
            s_old_fid = shared.story_feed_id
            s_old_guid = shared.story_guid
            s_old_guid_hash = shared.guid_hash
            s_old_hash = shared.story_hash
            s_old_fg_hash = shared.feed_guid_hash
            if by_guid and by_guid.pk != shared.pk:
                if _is_same_story_doc(by_guid, shared):
                    _merge_shared_into(by_guid, shared)
                else:
                    logging.warning(
                        f" ***> Timeless shared migration skipped due to unrelated story_guid collision "
                        f"(user={shared.user_id}, {old_hash}->{target_hash}, guid={target_guid})"
                    )
                continue
            shared.story_feed_id = target_feed_id
            shared.story_guid = target_guid
            shared.story_hash = target_hash
            try:
                shared.save()
                if shared.story_hash != target_hash:
                    MSharedStory._get_collection().update_one(
                        {"_id": shared.pk}, {"$set": {"story_hash": target_hash}}
                    )
                    _sync_shared_target_hash_redis(shared)
                _cleanup_old_shared_side_effects(
                    shared.user_id,
                    s_old_fid,
                    s_old_guid,
                    s_old_guid_hash,
                    s_old_hash,
                    s_old_fg_hash,
                    shared.story_feed_id,
                    shared.story_guid,
                    shared.guid_hash,
                    target_hash,
                    shared.feed_guid_hash,
                )
            except mongo.NotUniqueError:
                shared.story_feed_id = s_old_fid
                shared.story_guid = s_old_guid
                shared.story_hash = s_old_hash
                by_guid = MSharedStory.objects(user_id=shared.user_id, story_guid=target_guid).first()
                if by_guid and by_guid.pk != shared.pk:
                    if _is_same_story_doc(by_guid, shared):
                        _merge_shared_into(by_guid, shared)
                    else:
                        logging.warning(
                            f" ***> Timeless shared migration skipped due to concurrent unrelated "
                            f"story_guid collision (user={shared.user_id}, {old_hash}->{target_hash})"
                        )
                        continue
                else:
                    raise
        except Exception as exc:
            all_ok = False
            logging.info(
                f" ***> Timeless shared migration failed (user={shared.user_id}, {old_hash}->{target_hash}): {exc}"
            )

    return all_ok


def _record_pending_identity_migration(
    old_feed_id, old_hash, target_feed_id, target_hash, target_guid, status="preparing"
):
    """Persist a durable migration record before rewriting a Timeless story's identity."""
    if not old_feed_id or not old_hash or not target_feed_id or not target_hash or not target_guid:
        return None
    from apps.timeless.models import MTimelessIdentityMigration

    now = datetime.datetime.utcnow()
    MTimelessIdentityMigration.objects(old_hash=old_hash, target_hash=target_hash).update_one(
        set__old_feed_id=int(old_feed_id),
        set__target_feed_id=int(target_feed_id),
        set__target_guid=target_guid,
        set__status=status,
        set__updated_at=now,
        set_on_insert__created_at=now,
        set_on_insert__attempts=0,
        set_on_insert__last_error="",
        upsert=True,
    )
    return MTimelessIdentityMigration.objects(old_hash=old_hash, target_hash=target_hash).first()


def _complete_or_retain_identity_migration(
    migration_rec, old_feed_id, old_hash, target_feed_id, target_hash, target_guid
):
    """Run saved/shared migration and delete the durable record only once every copy succeeds."""
    from apps.timeless.models import MAX_IDENTITY_MIGRATION_ATTEMPTS, MTimelessIdentityMigration

    migrated_ok = _migrate_saved_and_shared_stories(
        old_feed_id, old_hash, target_feed_id, target_hash, target_guid
    )
    if migrated_ok:
        try:
            if migration_rec is not None:
                migration_rec.delete()
            else:
                MTimelessIdentityMigration.objects(old_hash=old_hash, target_hash=target_hash).delete()
        except Exception as exc:
            logging.debug(
                f" ***> Timeless identity migration record cleanup failed ({old_hash}->{target_hash}): {exc}"
            )
        return True

    now = datetime.datetime.utcnow()
    prev_attempts = int(getattr(migration_rec, "attempts", 0) or 0)
    next_attempts = prev_attempts + 1
    next_status = "exhausted" if next_attempts >= MAX_IDENTITY_MIGRATION_ATTEMPTS else "pending"
    try:
        # apps/timeless/ingest.py: Always upsert the full record on failure so a missing record
        # can never drop a retry, and bump updated_at so failed records rotate behind newer ones.
        MTimelessIdentityMigration.objects(old_hash=old_hash, target_hash=target_hash).update_one(
            set__old_feed_id=int(old_feed_id),
            set__target_feed_id=int(target_feed_id),
            set__target_guid=target_guid,
            set__status=next_status,
            set__attempts=next_attempts,
            set__updated_at=now,
            set__last_error="Transient failure during saved/shared story migration",
            set_on_insert__created_at=now,
            upsert=True,
        )
        if next_status == "exhausted":
            logging.warning(
                f" ***> Timeless identity migration exhausted after {next_attempts} attempts "
                f"({old_hash}->{target_hash})"
            )
    except Exception as exc:
        logging.debug(
            f" ***> Timeless identity migration retry upsert failed ({old_hash}->{target_hash}): {exc}"
        )
    return False


def retry_pending_identity_migrations(limit=200, old_hashes=None):
    """Replay durable MTimelessIdentityMigration records whose saved/shared migration failed transiently."""
    from apps.timeless.models import (
        PREPARING_MIGRATION_STALE_SECONDS,
        MTimelessIdentityMigration,
        MTimelessUserProfile,
    )

    completed = 0
    remaining = 0
    now = datetime.datetime.utcnow()
    stale_cutoff = now - datetime.timedelta(seconds=PREPARING_MIGRATION_STALE_SECONDS)
    query = {"status__in": ["pending", "preparing"]}
    if old_hashes:
        query["old_hash__in"] = list(dict.fromkeys(h for h in old_hashes if h))
        if not query["old_hash__in"]:
            return {"completed": 0, "remaining": 0}

    # apps/timeless/ingest.py: Order by updated_at ascending (oldest attempt first) so failing
    # records rotate to the back and never starve newer migrations.
    for rec in MTimelessIdentityMigration.objects(**query).order_by("updated_at").limit(limit):
        rec_status = getattr(rec, "status", "pending") or "pending"
        old_story_live = (
            MTimelessStory.objects(story_hash=rec.old_hash).only("story_hash").first() is not None
        )
        if rec_status == "preparing":
            # Defer active reconciliations still in progress; only inspect old_hash once preparing
            # is older than the stale grace window (indicating an aborted/crashed worker).
            if not rec.updated_at or rec.updated_at >= stale_cutoff:
                remaining += 1
                continue
            if old_story_live:
                rec.delete()
                completed += 1
                continue
            # Crash happened after corpus rewrite committed and before status switched to pending.
            rec.status = "pending"

        t_feed_id = rec.target_feed_id
        t_hash = rec.target_hash
        t_guid = rec.target_guid
        terminal_hash = MTimelessUserProfile.resolve_terminal_hash_map({rec.old_hash: t_hash}).get(
            rec.old_hash, t_hash
        )
        if terminal_hash == rec.old_hash:
            rec.delete()
            completed += 1
            continue
        if old_story_live:
            # Defer without deleting while old_hash still exists; bump updated_at to rotate back.
            MTimelessIdentityMigration.objects(pk=rec.pk).update_one(set__updated_at=now)
            remaining += 1
            continue
        if terminal_hash != t_hash:
            terminal_story = (
                MTimelessStory.objects(story_hash=terminal_hash)
                .only("story_feed_id", "story_guid", "story_hash")
                .first()
            )
            if terminal_story is not None:
                t_feed_id = int(terminal_story.story_feed_id)
                t_hash = terminal_story.story_hash
                t_guid = terminal_story.story_guid or t_guid
        ok = _complete_or_retain_identity_migration(
            rec, rec.old_feed_id, rec.old_hash, t_feed_id, t_hash, t_guid
        )
        if ok:
            completed += 1
        else:
            remaining += 1
    return {"completed": completed, "remaining": remaining}


def _reconcile_existing_timeless_identity(
    existing,
    supplied,
    domain,
    site_name=None,
    flaneur_saves=None,
    newsblur_saves=None,
    external_id=None,
):
    """Reconcile an existing MTimelessStory's saves/metadata and migrate to a validated RSS identity."""
    import mongoengine as mongo

    from apps.timeless.models import MTimelessUserProfile
    from apps.timeless.search import SearchTimelessStory

    changed = False
    saves_changed = False
    if flaneur_saves is not None and int(flaneur_saves) > int(existing.flaneur_saves or 0):
        existing.flaneur_saves = int(flaneur_saves)
        changed = True
        saves_changed = True
    if newsblur_saves is not None and int(newsblur_saves) > int(existing.newsblur_saves or 0):
        existing.newsblur_saves = int(newsblur_saves)
        changed = True
        saves_changed = True
    if external_id and not existing.external_id:
        existing.external_id = external_id
        changed = True

    if (
        supplied
        and existing.story_hash == supplied["story_hash"]
        and existing.story_feed_id == supplied["feed_id"]
    ):
        if supplied["story_guid"] and existing.story_guid != supplied["story_guid"]:
            existing.story_guid = supplied["story_guid"]
            changed = True
        if supplied["author_name"] and not existing.story_author_name:
            existing.story_author_name = sanitize_plain_text(supplied["author_name"])
            changed = True
        if changed:
            existing.sync_derived_fields()
            if saves_changed:
                existing.indexed_at = None
            existing.save()
        return existing

    if not _should_reconcile_existing_identity(existing, supplied, domain):
        if changed:
            existing.sync_derived_fields()
            if saves_changed:
                # apps/timeless/ingest.py: Clear indexed_at when saves_count increases so
                # SyncTimelessCorpus updates Top Saved ordering in Elasticsearch.
                existing.indexed_at = None
            existing.save()
        return existing

    old_feed_id = int(existing.story_feed_id) if existing.story_feed_id else 0
    old_hash = existing.story_hash
    target_feed = supplied["feed"]
    target_feed_id = supplied["feed_id"]
    target_hash = supplied["story_hash"]
    target_guid = supplied["story_guid"]
    target_mstory = supplied["mstory"]
    was_indexed = bool(existing.indexed_at)
    was_active = bool(existing.is_active)

    # apps/timeless/ingest.py: Persist a retryable migration record BEFORE mutating or deleting
    # existing so a transient Mongo error during saved/shared migration can be replayed later.
    migration_rec = _record_pending_identity_migration(
        old_feed_id, old_hash, target_feed_id, target_hash, target_guid
    )

    def _merge_into_conflict(conflict):
        c_changed = False
        if int(existing.flaneur_saves or 0) > int(conflict.flaneur_saves or 0):
            conflict.flaneur_saves = int(existing.flaneur_saves or 0)
            c_changed = True
        if int(existing.newsblur_saves or 0) > int(conflict.newsblur_saves or 0):
            conflict.newsblur_saves = int(existing.newsblur_saves or 0)
            c_changed = True
        if existing.external_id and not conflict.external_id:
            conflict.external_id = existing.external_id
            c_changed = True
        if existing.story_content_z and not conflict.story_content_z:
            conflict.set_sanitized_content(
                existing.story_content, already_sanitized=bool(existing.content_sanitized)
            )
            conflict.fetch_status = existing.fetch_status
            conflict.word_count = existing.word_count
            conflict.opening_chars = existing.opening_chars
            c_changed = True
        if c_changed:
            conflict.sync_derived_fields()
            conflict.indexed_at = None
            conflict.save()
        existing.delete()
        try:
            migration_rec = _record_pending_identity_migration(
                old_feed_id, old_hash, target_feed_id, target_hash, target_guid, status="pending"
            )
        except Exception as exc:
            logging.debug(
                f" ***> Timeless identity merge pending-status update failed ({old_hash}->{target_hash}): {exc}"
            )
        if was_active:
            MTimelessStory.invalidate_theme_counts_cache()
        if was_indexed:
            try:
                SearchTimelessStory.delete_story(old_hash)
            except Exception as exc:
                logging.debug(f" ***> Timeless ES delete failed on identity merge ({old_hash}): {exc}")
        saved_shared_ok = _complete_or_retain_identity_migration(
            migration_rec, old_feed_id, old_hash, target_feed_id, target_hash, target_guid
        )
        sync_uids = set()
        remap_failed = False
        try:
            _, sync_uids = MTimelessUserProfile.remap_story_hashes(
                {old_hash: target_hash},
                original_feed_id=target_feed_id,
                queue_sweep=False,
                return_sync_user_ids=True,
                renew_locks=False,
            )
        except Exception as exc:
            remap_failed = True
            logging.info(
                f" ***> Timeless identity merge profile remap failed ({old_hash}->{target_hash}): {exc}"
            )
        MTimelessUserProfile.queue_redis_read_hash_sweep(
            {old_hash: target_hash},
            target_feed_id,
            sync_uids,
            include_all_profiles=remap_failed,
            remap_profiles=remap_failed,
            retry_saved_shared=not saved_shared_ok,
            dedupe_key=(
                f"TLsweep:guid:retry:{old_hash}:{target_hash}"
                if (remap_failed or not saved_shared_ok)
                else f"TLsweep:guid:{old_hash}:{target_hash}"
            ),
        )
        MTimelessStory.register_timeless_feed_id(target_feed_id)
        return conflict

    conflict = MTimelessStory.objects(story_hash=target_hash).first()
    if conflict and conflict.pk != existing.pk:
        return _merge_into_conflict(conflict)

    existing.story_feed_id = target_feed_id
    existing.story_hash = target_hash
    existing.story_guid = target_guid
    existing.tagging_batch_id = None
    existing.tagging_claimed_at = None
    if supplied["author_name"] and not existing.story_author_name:
        existing.story_author_name = sanitize_plain_text(supplied["author_name"])
    resolved_site = sanitize_plain_text(site_name or target_feed.feed_title or domain) or domain
    if resolved_site and (not existing.site_name or existing.site_name == domain):
        existing.site_name = resolved_site
    if existing.fetch_status != "fetched" and target_mstory is not None:
        mstory_html = _read_mstory_html(target_mstory)
        if mstory_html:
            existing.set_sanitized_content(mstory_html)
            plain = strip_html_text(existing.story_content)
            wc = len(plain.split())
            if wc >= 250:
                existing.word_count = wc
                existing.opening_chars = min(len(plain), 900)
                existing.image_urls = list(target_mstory.image_urls or [])[:10]
                existing.fetch_status = "fetched"
    existing.sync_derived_fields()
    existing.updated_at = datetime.datetime.utcnow()
    try:
        existing.save()
    except mongo.NotUniqueError:
        conflict = MTimelessStory.objects(story_hash=target_hash).first()
        if conflict and conflict.pk != existing.pk:
            return _merge_into_conflict(conflict)
        raise

    try:
        migration_rec = _record_pending_identity_migration(
            old_feed_id, old_hash, target_feed_id, target_hash, target_guid, status="pending"
        )
    except Exception as exc:
        logging.debug(
            f" ***> Timeless identity reconcile pending-status update failed ({old_hash}->{target_hash}): {exc}"
        )
    if was_indexed:
        try:
            SearchTimelessStory.delete_story(old_hash)
            if existing.is_active and SearchTimelessStory.index_story(existing):
                existing.indexed_at = datetime.datetime.utcnow()
            else:
                existing.indexed_at = None
            existing.save()
        except Exception as exc:
            logging.debug(
                f" ***> Timeless ES reindex failed on identity reconcile ({old_hash}->{target_hash}): {exc}"
            )
            existing.indexed_at = None
            existing.save()
    elif saves_changed:
        existing.indexed_at = None
        existing.save()

    saved_shared_ok = _complete_or_retain_identity_migration(
        migration_rec, old_feed_id, old_hash, target_feed_id, target_hash, target_guid
    )
    sync_uids = set()
    remap_failed = False
    try:
        _, sync_uids = MTimelessUserProfile.remap_story_hashes(
            {old_hash: target_hash},
            original_feed_id=target_feed_id,
            queue_sweep=False,
            return_sync_user_ids=True,
            renew_locks=False,
        )
    except Exception as exc:
        remap_failed = True
        logging.info(
            f" ***> Timeless identity reconcile profile remap failed ({old_hash}->{target_hash}): {exc}"
        )
    MTimelessUserProfile.queue_redis_read_hash_sweep(
        {old_hash: target_hash},
        target_feed_id,
        sync_uids,
        include_all_profiles=remap_failed,
        remap_profiles=remap_failed,
        retry_saved_shared=not saved_shared_ok,
        dedupe_key=(
            f"TLsweep:guid:retry:{old_hash}:{target_hash}"
            if (remap_failed or not saved_shared_ok)
            else f"TLsweep:guid:{old_hash}:{target_hash}"
        ),
    )
    MTimelessStory.register_timeless_feed_id(target_feed_id)
    return existing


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
    existing_identity=None,
    domain_cache=None,
):
    """Create or merge an MTimelessStory candidate deduplicated by canonical URL."""
    canon_url = canonicalize_url(url)
    if not canon_url:
        return None, False

    domain = extract_domain(canon_url)
    if not domain:
        return None, False

    supplied = _resolve_supplied_rss_identity(existing_mstory, existing_identity, canon_url)

    lookup_urls = _legacy_permalink_candidates(url, canon_url)
    existing = MTimelessStory.objects(story_permalink__in=lookup_urls).first()
    if not existing and supplied and supplied.get("story_hash"):
        existing = MTimelessStory.objects(story_hash=supplied["story_hash"]).first()
    if not existing and existing_identity and existing_identity.get("story_hash"):
        existing = MTimelessStory.objects(story_hash=str(existing_identity["story_hash"])).first()
    if existing:
        reconciled = _reconcile_existing_timeless_identity(
            existing,
            supplied=supplied,
            domain=domain,
            site_name=site_name,
            flaneur_saves=flaneur_saves,
            newsblur_saves=newsblur_saves,
            external_id=external_id,
        )
        return reconciled, False

    # Check if NewsBlur already has a public, non-branched MStory with this permalink.
    # Private feed branches, newsletters, and webfeeds may carry personal tokens or
    # subscriber-only content and must never be reused for the public Timeless corpus.
    # apps/timeless/ingest.py: Resolve the feed first so any MStory lookup is constrained
    # by the indexed story_feed_id key and never scans the global stories collection.
    mstory = supplied["mstory"] if supplied else None
    feed = supplied["feed"] if supplied else None
    adopted_identity = supplied if (supplied and not mstory) else None

    if not mstory and not adopted_identity:
        feed = resolve_feed_for_domain(
            domain, site_name=site_name, story_url=canon_url, domain_cache=domain_cache
        )
        if not feed:
            return None, False
        if is_public_adoptable_feed(feed):
            mstory = _find_matching_mstory(
                feed.pk,
                url,
                canon_url,
                story_date=story_date,
                domain_cache=domain_cache,
            )

    if mstory and feed:
        feed_id = int(mstory.story_feed_id)
        story_hash = mstory.story_hash
        story_guid = mstory.story_guid
        author_name = mstory.story_author_name or ""
        resolved_site_name = site_name or feed.feed_title or domain
    elif adopted_identity and feed:
        feed_id = int(feed.pk)
        story_hash = str(adopted_identity["story_hash"])
        if MTimelessStory.objects(story_hash=story_hash).first():
            return MTimelessStory.objects(story_hash=story_hash).first(), False
        story_guid = adopted_identity.get("story_guid") or canon_url
        author_name = adopted_identity.get("author_name") or ""
        resolved_site_name = site_name or feed.feed_title or domain
    else:
        feed_id = int(feed.pk)
        story_hash = compute_timeless_story_hash(feed_id, canon_url)
        # Guard against rare 6-hex collision on the same feed
        if MTimelessStory.objects(story_hash=story_hash).first():
            return MTimelessStory.objects(story_hash=story_hash).first(), False
        story_guid = canon_url
        author_name = ""
        resolved_site_name = site_name or feed.feed_title or domain

    theme_slug, subject_name = subject_to_theme_and_name(subject_id)
    clean_title = sanitize_plain_text(title or (mstory.story_title if mstory else domain)) or domain
    doc = MTimelessStory(
        story_hash=story_hash,
        story_feed_id=feed_id,
        story_guid=story_guid,
        story_permalink=canon_url,
        story_title=clean_title[:1024],
        story_author_name=sanitize_plain_text(author_name),
        story_date=story_date or (mstory.story_date if mstory else None) or datetime.datetime.utcnow(),
        source=source,
        external_id=external_id,
        site_domain=domain,
        site_name=sanitize_plain_text(resolved_site_name) or domain,
        flaneur_saves=int(flaneur_saves or 0),
        newsblur_saves=int(newsblur_saves or 0),
        word_count=int(words or 0),
        theme=theme_slug or "society",
        subtopics=[subject_name] if subject_name else [],
        topic_id=int(subject_id) if subject_id is not None else 0,
    )

    # Reuse already-fetched NewsBlur story content when substantial (sanitized once on write)
    mstory_html = _read_mstory_html(mstory)
    if mstory_html:
        doc.set_sanitized_content(mstory_html)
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
    domain_cache = {}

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
        # apps/timeless/ingest.py: Process the whole API page atomically before advancing
        # nextCursor so hitting `limit` mid-page never skips unprocessed items on the page.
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
                domain_cache=domain_cache,
            )
            if doc:
                if created:
                    created_count += 1
                else:
                    updated_count += 1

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
    domain_cache = {}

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
            # Count only newly created stories against `limit` so merging already-ingested
            # trending stories never starves discovery of new essays in stage 2.
            if created_count >= limit:
                break
            if not is_candidate_essay_url(mstory.story_permalink):
                continue
            plain = strip_html_text(_read_mstory_html(mstory))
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
                domain_cache=domain_cache,
            )
            if doc:
                if created:
                    created_count += 1
                else:
                    updated_count += 1

    # 2. Bounded, indexed saved-story sample across top public active feeds: query each feed
    #    individually on the single-field story_feed_id index with a small per-feed $limit so
    #    every feed in the top 200 is represented without any full-collection scan.
    remaining = limit - created_count
    if remaining > 0:
        top_feeds = list(
            Feed.objects.filter(branch_from_feed__isnull=True, active=True, num_subscribers__gt=1)
            .exclude(feed_address__startswith="daily-briefing:")
            .exclude(feed_address__startswith="timeless:")
            .exclude(feed_address__startswith="newsletter:")
            .order_by("-active_subscribers")
            .values_list("pk", "feed_link", "feed_address")[:200]
        )
        top_feed_ids = [pk for pk, _, _ in top_feeds]
        feed_domains = {pk: extract_domain(link or addr or "") for pk, link, addr in top_feeds}
        if top_feed_ids:
            per_feed_cap = 200
            per_feed_top = 5
            sampled_rows = []
            refresh_rows = []
            starred_coll = MStarredStory._get_collection()
            timeless_coll = MTimelessStory._get_collection()
            for feed_id in top_feed_ids:
                # apps/timeless/ingest.py: MStarredStory indexes only single-field story_feed_id
                # (no compound (story_feed_id, starred_date) index), so this scan is intentionally
                # bounded to the first per_feed_cap (200) starred docs per feed in index order.
                # Within that bounded window, already-ingested essays are excluded before applying
                # per_feed_top so repeated daily syncs advance through all qualifying essays.
                pipeline = [
                    {"$match": {"story_feed_id": feed_id}},
                    {"$limit": per_feed_cap},
                    {"$match": {"story_permalink": {"$exists": True, "$ne": ""}}},
                    {
                        "$group": {
                            "_id": "$story_hash",
                            "saves": {"$sum": 1},
                            "story_feed_id": {"$first": "$story_feed_id"},
                            "story_guid": {"$first": "$story_guid"},
                            "story_author_name": {"$first": "$story_author_name"},
                            "permalink": {"$first": "$story_permalink"},
                            "title": {"$first": "$story_title"},
                            "story_date": {"$first": "$story_date"},
                        }
                    },
                    {"$match": {"saves": {"$gte": min_saves}}},
                    {"$sort": {"saves": -1}},
                ]
                grouped_rows = []
                for row in starred_coll.aggregate(pipeline):
                    permalink = row.get("permalink")
                    if not is_candidate_essay_url(permalink):
                        continue
                    canon = canonicalize_url(permalink)
                    if not canon:
                        continue
                    row["_lookup_urls"] = _legacy_permalink_candidates(permalink, canon)
                    row["_domain"] = extract_domain(canon)
                    grouped_rows.append(row)
                if not grouped_rows:
                    continue

                # Both story_hash and story_permalink are indexed on MTimelessStory, so every
                # branch of this $or uses IXSCAN without scanning the full Timeless collection.
                cand_hashes = list(dict.fromkeys(r["_id"] for r in grouped_rows if r.get("_id")))
                cand_permalinks = list(dict.fromkeys(u for r in grouped_rows for u in r["_lookup_urls"]))
                existing_by_hash = {}
                existing_by_permalink = {}
                or_existing = []
                if cand_hashes:
                    or_existing.append({"story_hash": {"$in": cand_hashes}})
                if cand_permalinks:
                    or_existing.append({"story_permalink": {"$in": cand_permalinks}})
                if or_existing:
                    for doc in timeless_coll.find(
                        {"$or": or_existing},
                        {
                            "story_hash": 1,
                            "story_permalink": 1,
                            "story_feed_id": 1,
                            "story_guid": 1,
                            "newsblur_saves": 1,
                            "_id": 0,
                        },
                    ):
                        if doc.get("story_hash"):
                            existing_by_hash[doc["story_hash"]] = doc
                        if doc.get("story_permalink"):
                            existing_by_permalink[doc["story_permalink"]] = doc

                new_for_feed = []
                for row in grouped_rows:
                    existing = existing_by_hash.get(row["_id"])
                    if not existing:
                        for url_cand in row["_lookup_urls"]:
                            existing = existing_by_permalink.get(url_cand)
                            if existing:
                                break
                    if existing:
                        saves_val = int(row.get("saves") or 0)
                        prev_nb = int(existing.get("newsblur_saves") or 0)
                        same_feed_or_domain = (
                            existing.get("story_feed_id") == feed_id
                            or feed_domains.get(feed_id) == row["_domain"]
                        )
                        needs_identity_reconcile = (
                            same_feed_or_domain
                            and existing.get("story_hash") != row["_id"]
                            and _is_url_derived_identity_fields(
                                existing.get("story_feed_id"),
                                existing.get("story_hash"),
                                existing.get("story_guid"),
                                existing.get("story_permalink"),
                            )
                        )
                        if saves_val > prev_nb or needs_identity_reconcile:
                            # Refresh through upsert_timeless_candidate below so sync_derived_fields(),
                            # RSS identity reconciliation, and indexed_at=None stay on the single merge
                            # path without consuming one of this feed's per_feed_top discovery slots.
                            row["_prev_hash"] = existing.get("story_hash")
                            row["_prev_nb_saves"] = prev_nb
                            refresh_rows.append(row)
                        continue
                    new_for_feed.append(row)
                    if len(new_for_feed) >= per_feed_top:
                        break
                sampled_rows.extend(new_for_feed)

            for row in refresh_rows:
                doc, created = upsert_timeless_candidate(
                    url=row.get("permalink"),
                    title=row.get("title") or "",
                    source="newsblur",
                    newsblur_saves=int(row["saves"]),
                    story_date=row.get("story_date"),
                    existing_identity={
                        "story_feed_id": row.get("story_feed_id"),
                        "story_hash": row["_id"],
                        "story_guid": row.get("story_guid"),
                        "story_author_name": row.get("story_author_name"),
                    },
                    domain_cache=domain_cache,
                )
                if (
                    doc
                    and not created
                    and (
                        doc.story_hash != row.get("_prev_hash")
                        or int(doc.newsblur_saves or 0) > int(row.get("_prev_nb_saves") or 0)
                    )
                ):
                    updated_count += 1

            sampled_rows.sort(key=lambda r: int(r.get("saves") or 0), reverse=True)
            for row in sampled_rows:
                if created_count >= limit:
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
                    existing_identity={
                        "story_feed_id": row.get("story_feed_id"),
                        "story_hash": row["_id"],
                        "story_guid": row.get("story_guid"),
                        "story_author_name": row.get("story_author_name"),
                    },
                    domain_cache=domain_cache,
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
    domain_cache = {}
    for url, inbound_count in ranked:
        if created >= limit:
            break
        if MTimelessStory.objects(story_permalink__in=_legacy_permalink_candidates(url, url)).first():
            continue
        doc, was_created = upsert_timeless_candidate(
            url=url,
            title=link_titles.get(url, extract_domain(url)),
            source="backlink",
            domain_cache=domain_cache,
        )
        if doc and was_created:
            doc.inbound_links = inbound_count
            doc.save()
            created += 1

    logging.debug(
        f" ---> Timeless outbound crawl: {created} new backlink candidates from {len(ranked)} links"
    )
    return {"created": created, "candidates_found": len(ranked)}


_GENERIC_SITE_NAMES = frozenset(
    {
        "medium",
        "substack",
        "wordpress",
        "wordpress.com",
        "ghost",
        "blogspot",
        "blogger",
        "tumblr",
        "notion",
        "github",
        "github pages",
        "blog",
        "home",
        "homepage",
        "index",
        "rss",
        "feed",
        "atom",
        "rss feed",
        "atom feed",
        "posts",
        "articles",
        "essays",
    }
)

_MONOGRAM_PALETTE = (
    (74, 108, 146),  # slate blue
    (68, 122, 92),  # forest green
    (148, 88, 62),  # terracotta
    (106, 86, 144),  # muted violet
    (150, 114, 52),  # warm ochre
    (62, 122, 130),  # deep teal
    (138, 76, 102),  # plum rose
    (96, 114, 68),  # olive moss
)

_FONT_CANDIDATES = (
    "/srv/newsblur/media/fonts/Erbar LT Bold Condensed.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
)


def _clean_site_name(raw, domain=""):
    """Normalize an extracted site/publication name; return '' if unusable or bare generic."""
    if not raw or not isinstance(raw, str):
        return ""
    cleaned = sanitize_plain_text(raw)
    name = re.sub(r"\s+", " ", cleaned).strip(" \t\r\n-|—–·:»›/")
    if not name or len(name) < 2:
        return ""
    # Strip trailing feed markers from <link rel="alternate" title="...">
    name = re.sub(
        r"\s*(?:»|›|—|–|-|\|)?\s*(?:comments\s+)?(?:rss|atom|xml|json)?\s*feed\s*$",
        "",
        name,
        flags=re.IGNORECASE,
    ).strip(" \t\r\n-|—–·:»›/")
    if not name or len(name) < 2 or len(name) > 80:
        return ""
    low = name.lower()
    if low in _GENERIC_SITE_NAMES:
        return ""
    if domain and low == domain.lower():
        return ""
    if re.match(r"^https?://", low):
        return ""
    return name


def _fallback_site_title(domain, author=""):
    """Produce a readable site title when a page exposes no explicit site name or RSS feed."""
    clean_author = _clean_site_name(author, domain=domain)
    if clean_author and len(clean_author) <= 45 and "," not in clean_author:
        return clean_author
    host = (domain or "").strip().lower()
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return "Web Essay"
    parts = host.split(".")
    # Use subdomain for publishing hosts like foo.substack.com / blog.example.com
    if len(parts) >= 3 and parts[-2] in ("substack", "github", "wordpress", "blogspot", "medium", "beehiiv"):
        stem = parts[0]
    elif len(parts) >= 3 and parts[0] not in ("blog", "www", "m", "news", "web"):
        stem = parts[0]
    else:
        stem = parts[-2] if len(parts) >= 2 else parts[0]
    words = re.split(r"[-_]+", stem)
    pretty = " ".join(w.capitalize() for w in words if w)
    return pretty or host


def _extract_rss_url_and_title(soup, url):
    """Find the primary RSS/Atom <link rel="alternate"> URL (skipping comments feeds) and its title."""
    candidates = []
    for link in soup.find_all("link", rel=True, href=True):
        rel_vals = [r.lower() for r in (link.get("rel") or [])]
        link_type = (link.get("type") or "").lower()
        if "alternate" not in rel_vals:
            continue
        if not any(tok in link_type for tok in ("rss", "atom", "feed+json")):
            continue
        href = urljoin(url, link["href"].strip())
        if not href.startswith(("http://", "https://")):
            continue
        title = (link.get("title") or "").strip()
        lower_href = href.lower()
        lower_title = title.lower()
        is_comments = "comments" in lower_href or "comments" in lower_title
        priority = 2 if is_comments else (0 if ("rss" in link_type or "atom" in link_type) else 1)
        candidates.append((priority, href, title))
    if not candidates:
        return "", ""
    candidates.sort(key=lambda item: item[0])
    _, best_url, best_title = candidates[0]
    return best_url, best_title


def _extract_icon_urls(soup, url):
    """Collect favicon/touch-icon URLs from HTML ordered raster-first (PNG/ICO/JPG/WebP before SVG)."""
    ranked = []
    seen = set()
    for link in soup.find_all("link", rel=True, href=True):
        rel_str = " ".join(r.lower() for r in (link.get("rel") or []))
        if "icon" not in rel_str or "mask-icon" in rel_str:
            continue
        raw_href = (link.get("href") or "").strip()
        if not raw_href or raw_href.startswith("data:"):
            continue
        abs_url = urljoin(url, raw_href)
        if not abs_url.startswith(("http://", "https://")) or abs_url in seen:
            continue
        seen.add(abs_url)
        link_type = (link.get("type") or "").lower()
        path_low = urlparse(abs_url).path.lower()
        is_svg = "svg" in link_type or path_low.endswith(".svg")
        is_touch = "apple-touch-icon" in rel_str
        is_png = "png" in link_type or path_low.endswith(".png")
        is_ico = "icon" in link_type or path_low.endswith(".ico")
        if is_svg:
            prio = 5
        elif not is_touch and is_png:
            prio = 0
        elif not is_touch and is_ico:
            prio = 1
        elif is_touch:
            prio = 2
        else:
            prio = 3
        ranked.append((prio, abs_url))
    ranked.sort(key=lambda item: item[0])
    return [u for _, u in ranked[:8]]


def _extract_site_name(soup, url, domain="", article_title="", author="", rss_title="", is_homepage=False):
    """Extract a clean human-readable site/publication title even when no RSS feed exists."""
    # 1. og:site_name
    og_site = soup.find("meta", attrs={"property": "og:site_name"})
    if og_site and og_site.get("content"):
        cleaned = _clean_site_name(og_site["content"], domain=domain)
        if cleaned:
            return cleaned

    # 2. application-name / apple-mobile-web-app-title
    for attrs in ({"name": "application-name"}, {"name": "apple-mobile-web-app-title"}):
        tag = soup.find("meta", attrs=attrs)
        if tag and tag.get("content"):
            cleaned = _clean_site_name(tag["content"], domain=domain)
            if cleaned:
                return cleaned

    # 3. JSON-LD WebSite / publisher / isPartOf name
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            payload = json.loads(script.string or "")
        except ValueError:
            continue
        queue = payload if isinstance(payload, list) else [payload]
        while queue:
            obj = queue.pop(0)
            if not isinstance(obj, dict):
                continue
            if "@graph" in obj and isinstance(obj["@graph"], list):
                queue.extend(obj["@graph"])
            obj_type = obj.get("@type")
            types = obj_type if isinstance(obj_type, list) else [obj_type]
            if any(t in ("WebSite", "Blog", "Organization", "NewsMediaOrganization") for t in types):
                cleaned = _clean_site_name(obj.get("name"), domain=domain)
                if cleaned:
                    return cleaned
            for nested_key in ("publisher", "isPartOf"):
                nested = obj.get(nested_key)
                if isinstance(nested, dict):
                    cleaned = _clean_site_name(nested.get("name"), domain=domain)
                    if cleaned:
                        return cleaned

    # 4. RSS/Atom <link rel="alternate" title="...">
    if rss_title:
        cleaned = _clean_site_name(rss_title, domain=domain)
        if cleaned:
            return cleaned

    # 5. Title tag: homepage full title (trimmed of tagline) or article title suffix ("Post | Site")
    title_tag = soup.find("title")
    raw_title = title_tag.get_text(" ", strip=True) if title_tag else ""
    if raw_title:
        if is_homepage:
            parts = re.split(r"\s+(?:\||—|–|·|::)\s+|\s+-\s+", raw_title)
            for candidate in parts:
                cleaned = _clean_site_name(candidate, domain=domain)
                if cleaned and len(cleaned) <= 55:
                    return cleaned
            cleaned = _clean_site_name(raw_title[:55], domain=domain)
            if cleaned:
                return cleaned
        else:
            parts = re.split(r"\s+(?:\||—|–|·|::)\s+|\s+-\s+", raw_title)
            if len(parts) >= 2:
                suffix = parts[-1].strip()
                if suffix and (not article_title or suffix.lower() != article_title.strip().lower()):
                    cleaned = _clean_site_name(suffix, domain=domain)
                    if cleaned and len(cleaned) <= 45:
                        return cleaned

    # 6. Substack / personal publication header anchor
    for selector in ("a.navbar-title-link", ".publication-name", "header .site-title", ".site-title a"):
        el = soup.select_one(selector)
        if el:
            cleaned = _clean_site_name(el.get_text(" ", strip=True), domain=domain)
            if cleaned:
                return cleaned

    return ""


def _fetch_raster_image(icon_url, timeout=8):
    """Fetch a favicon URL and decode as a Pillow RGBA image (returns None for SVG/HTML/errors)."""
    if not icon_url:
        return None
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "image/png,image/x-icon,image/vnd.microsoft.icon,image/webp,image/*;q=0.8,*/*;q=0.5",
    }
    try:
        resp = safe_requests_get(icon_url, headers=headers, timeout=timeout, allow_redirects=True)
    except (UnsafeUrlError, requests.RequestException):
        return None
    if resp.status_code != 200 or not resp.content or len(resp.content) > 512_000:
        return None
    ctype = (resp.headers.get("Content-Type") or "").lower()
    if (
        "html" in ctype
        or "svg" in ctype
        or resp.content[:100].lstrip().startswith((b"<svg", b"<!DOCTYPE", b"<html"))
    ):
        return None
    try:
        img = Image.open(BytesIO(resp.content))
        img.load()
        if img.width < 4 or img.height < 4:
            return None
        img = img.convert("RGBA")
        if max(img.size) > 64:
            img = img.resize((64, 64), Image.LANCZOS)
        return img
    except Exception:
        return None


def _generate_monogram_icon(site_title, domain):
    """Generate a clean 32x32 rounded-square monogram PNG when a site exposes no raster favicon."""
    label = (site_title or domain or "W").strip()
    letter = next((ch.upper() for ch in label if ch.isalnum()), "W")
    digest = hashlib.md5((domain or label).lower().encode("utf-8")).digest()
    bg_rgb = _MONOGRAM_PALETTE[digest[0] % len(_MONOGRAM_PALETTE)]

    # Render at 2x (64x64) and downsample for crisp edges
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    radius = 14
    draw.rectangle([radius, 0, size - radius, size], fill=bg_rgb + (255,))
    draw.rectangle([0, radius, size, size - radius], fill=bg_rgb + (255,))
    draw.pieslice([0, 0, radius * 2, radius * 2], 180, 270, fill=bg_rgb + (255,))
    draw.pieslice([size - radius * 2, 0, size, radius * 2], 270, 360, fill=bg_rgb + (255,))
    draw.pieslice([0, size - radius * 2, radius * 2, size], 90, 180, fill=bg_rgb + (255,))
    draw.pieslice([size - radius * 2, size - radius * 2, size, size], 0, 90, fill=bg_rgb + (255,))

    font = None
    for font_path in _FONT_CANDIDATES:
        if os.path.exists(font_path):
            try:
                font = ImageFont.truetype(font_path, 38)
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()

    tw, th = draw.textsize(letter, font=font)
    tx = (size - tw) // 2
    ty = (size - th) // 2 - 2
    draw.text((tx, ty), letter, fill=(255, 255, 255, 255), font=font)
    return img.resize((32, 32), Image.LANCZOS), "{:02x}{:02x}{:02x}".format(*bg_rgb)


def _save_feed_icon(feed, image, icon_url="", fallback_color=None):
    """Persist a decoded Pillow favicon to MongoDB MFeedIcon and dominant color to Postgres Feed."""
    from apps.rss_feeds.icon_importer import IconImporter

    importer = IconImporter(feed)
    color = fallback_color
    try:
        measured = importer.determine_dominant_color_in_image(image)
        if measured and len(measured) == 6:
            color = measured
    except Exception:
        pass
    if not color:
        digest = hashlib.md5((feed.feed_title or feed.feed_link or str(feed.pk)).encode("utf-8")).digest()
        rgb = _MONOGRAM_PALETTE[digest[0] % len(_MONOGRAM_PALETTE)]
        color = "{:02x}{:02x}{:02x}".format(*rgb)

    buf = BytesIO()
    image.save(buf, "PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    feed_icon = MFeedIcon.get_feed(feed_id=feed.pk) or MFeedIcon(feed_id=feed.pk)
    feed_icon.data = b64
    feed_icon.icon_url = icon_url or feed_icon.icon_url or ""
    feed_icon.color = color
    feed_icon.not_found = False
    feed_icon.save()

    feed.favicon_color = color
    feed.favicon_not_found = False
    feed.save(update_fields=["favicon_color", "favicon_not_found"])
    return True


def _feed_needs_title(feed, domain):
    title = (feed.feed_title or "").strip()
    if not title:
        return True
    low = title.lower()
    bare = (domain or "").strip().lower()
    if bare.startswith("www."):
        bare = bare[4:]
    return low == bare or low == f"www.{bare}" or low.startswith("timeless:") or low in _GENERIC_SITE_NAMES


def hydrate_feed_metadata(
    feed,
    domain,
    page_html=None,
    site_name=None,
    author=None,
    discovered_feed_url=None,
    icon_urls=None,
    fetch_homepage=True,
    force=False,
    timeout=10,
):
    """Ensure a Timeless Reads Feed always has a real site title, favicon, brand color, and RSS URL if found.

    apps/timeless/ingest.py: Works even when a site has no RSS feed at all — fetches site metadata
    and favicon directly from the article/homepage HTML (with monogram fallback if no icon exists).
    """
    if not feed:
        return {"updated_title": False, "updated_icon": False, "promoted_rss": False}

    domain = (domain or extract_domain(feed.feed_link) or "").strip().lower()
    if domain.startswith("www."):
        domain = domain[4:]
    if (
        domain in PATH_HOSTED_PUBLISHER_DOMAINS
        and feed.feed_link
        and urlparse(feed.feed_link).path not in ("", "/")
    ):
        base_url = feed.feed_link
    else:
        base_url = f"https://{domain}/" if domain else (feed.feed_link or "")

    candidates_icons = list(icon_urls or [])
    best_site_name = _clean_site_name(site_name, domain=domain)
    best_rss_url = (discovered_feed_url or "").strip()

    existing_icon = MFeedIcon.get_feed(feed_id=feed.pk)
    has_icon = bool(
        existing_icon and existing_icon.data and not existing_icon.not_found and feed.favicon_color
    )
    needs_title = force or _feed_needs_title(feed, domain)
    needs_rss = bool(feed.feed_address and feed.feed_address.startswith("timeless:") and not best_rss_url)
    needs_icon = force or not has_icon

    # Parse provided article HTML if supplied
    if page_html and (needs_title or needs_rss or needs_icon):
        try:
            soup = BeautifulSoup(page_html, "lxml")
            rss_url, rss_title = _extract_rss_url_and_title(soup, base_url)
            if rss_url and not best_rss_url:
                best_rss_url = rss_url
            if not best_site_name:
                best_site_name = _extract_site_name(
                    soup, base_url, domain=domain, author=author or "", rss_title=rss_title
                )
            for u in _extract_icon_urls(soup, base_url):
                if u not in candidates_icons:
                    candidates_icons.append(u)
        except Exception:
            pass

    # Fetch site homepage if we still need a real site title, RSS link, or favicon candidates
    if (
        fetch_homepage
        and base_url
        and (needs_title and not best_site_name or needs_rss or (needs_icon and not candidates_icons))
    ):
        try:
            resp = safe_requests_get(
                base_url,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
                timeout=timeout,
                allow_redirects=True,
            )
            if (
                resp.status_code == 200
                and resp.content
                and "html" in (resp.headers.get("Content-Type") or "html").lower()
            ):
                home_html = _decode_html_bytes(
                    resp.content,
                    encoding=resp.encoding,
                    content_type=resp.headers.get("Content-Type") or "",
                )
                home_soup = BeautifulSoup(home_html, "lxml")
                final_base = resp.url or base_url
                rss_url, rss_title = _extract_rss_url_and_title(home_soup, final_base)
                if rss_url and not best_rss_url:
                    best_rss_url = rss_url
                if not best_site_name:
                    best_site_name = _extract_site_name(
                        home_soup,
                        final_base,
                        domain=domain,
                        author=author or "",
                        rss_title=rss_title,
                        is_homepage=True,
                    )
                for u in _extract_icon_urls(home_soup, final_base):
                    if u not in candidates_icons:
                        candidates_icons.append(u)
        except (UnsafeUrlError, requests.RequestException, Exception):
            pass

    updated_title = False
    promoted_rss = False
    updated_icon = False
    update_fields = []

    # 1. Promote or match discovered RSS feed URL if feed is still synthetic timeless:<domain>
    #    Never promote a bare shared synthetic feed (timeless:<domain> with no /<publisher>)
    #    on multi-publisher path-hosted platforms (e.g. medium.com/p/<id>), or one author's RSS
    #    link would hijack the shared feed for unrelated authors' essays.
    is_shared_path_host_feed = (
        domain in PATH_HOSTED_PUBLISHER_DOMAINS and feed.feed_address == f"timeless:{domain}"
    )
    if (
        best_rss_url
        and feed.feed_address
        and feed.feed_address.startswith("timeless:")
        and not is_shared_path_host_feed
    ):
        promoted_address = best_rss_url[:764]
        promoted_hash = Feed.generate_hash_address_and_link(promoted_address, feed.feed_link or "")
        existing_real = (
            Feed.objects.filter(feed_address=promoted_address, branch_from_feed__isnull=True)
            .exclude(pk=feed.pk)
            .first()
        )
        hash_taken = Feed.objects.filter(hash_address_and_link=promoted_hash).exclude(pk=feed.pk).exists()
        if existing_real:
            # Only copy metadata from public (>1 subscriber) feeds; if a 0/1-subscriber feed
            # already owns best_rss_url, leave this synthetic timeless: feed unpromoted so we
            # never create two Feed rows sharing the same feed_address.
            if is_public_adoptable_feed(existing_real):
                if not best_site_name and not _feed_needs_title(existing_real, domain):
                    best_site_name = existing_real.feed_title
                if needs_icon:
                    real_icon = MFeedIcon.get_feed(feed_id=existing_real.pk)
                    if real_icon and real_icon.data and not real_icon.not_found:
                        feed_icon = MFeedIcon.get_feed(feed_id=feed.pk) or MFeedIcon(feed_id=feed.pk)
                        feed_icon.data = real_icon.data
                        feed_icon.icon_url = real_icon.icon_url
                        feed_icon.color = real_icon.color or existing_real.favicon_color
                        feed_icon.not_found = False
                        feed_icon.save()
                        feed.favicon_color = feed_icon.color
                        feed.favicon_not_found = False
                        update_fields.extend(["favicon_color", "favicon_not_found"])
                        needs_icon = False
                        updated_icon = True
        elif not hash_taken:
            # No other Feed owns this RSS address or identity hash — promote this Feed directly
            # and persist hash_address_and_link alongside feed_address so a later synthetic feed
            # for the same domain cannot collide with the stale timeless:<domain> identity hash.
            feed.feed_address = promoted_address
            feed.hash_address_and_link = promoted_hash
            update_fields.extend(["feed_address", "hash_address_and_link"])
            promoted_rss = True

    # 2. Ensure a clean human-readable site title (even when no RSS feed exists)
    final_title = best_site_name or (feed.feed_title if not _feed_needs_title(feed, domain) else "")
    final_title = sanitize_plain_text(final_title)
    if not final_title:
        final_title = sanitize_plain_text(_fallback_site_title(domain, author=author or "")) or domain
    if final_title and final_title[:255] != feed.feed_title:
        feed.feed_title = final_title[:255]
        update_fields.append("feed_title")
        updated_title = True

    # Keep newly promoted RSS feeds marked unfetched so load_single_feed() reports
    # not_yet_fetched=True and triggers a real RSS fetch on first visit. Only synthetic
    # non-RSS timeless:<domain> feeds should be marked fetched_once=True here.
    if promoted_rss:
        if feed.fetched_once:
            feed.fetched_once = False
            update_fields.append("fetched_once")
    elif not feed.fetched_once and feed.feed_address and feed.feed_address.startswith("timeless:"):
        feed.fetched_once = True
        update_fields.append("fetched_once")

    if update_fields:
        feed.save(update_fields=list(dict.fromkeys(update_fields)))

    # Keep MTimelessStory.site_name synced with the hydrated Feed.feed_title
    if feed.feed_title:
        MTimelessStory.objects(story_feed_id=feed.pk).update(set__site_name=feed.feed_title)

    # 3. Ensure a real favicon + brand color (even when no RSS feed exists)
    if needs_icon:
        for fallback_path in ("/favicon.ico", "/favicon.png", "/apple-touch-icon.png"):
            if base_url:
                u = urljoin(base_url, fallback_path)
                if u not in candidates_icons:
                    candidates_icons.append(u)

        fetched_img = None
        fetched_url = ""
        for candidate in candidates_icons:
            img = _fetch_raster_image(candidate, timeout=min(timeout, 8))
            if img is not None:
                fetched_img = img
                fetched_url = candidate
                break

        if fetched_img is not None:
            _save_feed_icon(feed, fetched_img, icon_url=fetched_url)
            updated_icon = True
        else:
            mono_img, mono_color = _generate_monogram_icon(feed.feed_title, domain)
            _save_feed_icon(feed, mono_img, icon_url=f"monogram:{domain}", fallback_color=mono_color)
            updated_icon = True

    return {
        "updated_title": updated_title,
        "updated_icon": updated_icon,
        "promoted_rss": promoted_rss,
        "feed_title": feed.feed_title,
    }


def hydrate_feeds_for_timeless_stories(limit=1000, workers=16, force=False, timeout=10):
    """Hydrate site titles, RSS feed links, and favicons for all unique Feeds used by active essays."""
    by_feed = {}
    for story in (
        MTimelessStory.objects(is_active=True)
        .only("story_feed_id", "site_domain", "site_name", "story_author_name", "discovered_feed_url")
        .order_by("-saves_count")
    ):
        fid = int(story.story_feed_id)
        entry = by_feed.get(fid)
        if entry is None:
            by_feed[fid] = {
                "domain": story.site_domain,
                "site_name": story.site_name,
                "author": story.story_author_name,
                "discovered_feed_url": story.discovered_feed_url or "",
            }
        else:
            if not entry["discovered_feed_url"] and story.discovered_feed_url:
                entry["discovered_feed_url"] = story.discovered_feed_url
            if _clean_site_name(story.site_name, domain=entry["domain"]) and not _clean_site_name(
                entry["site_name"], domain=entry["domain"]
            ):
                entry["site_name"] = story.site_name
            if not entry["author"] and story.story_author_name:
                entry["author"] = story.story_author_name

    feed_ids = list(by_feed.keys())[:limit]
    feeds = list(Feed.objects.filter(pk__in=feed_ids))
    counts = Counter()

    def _work(feed):
        meta = by_feed.get(feed.pk, {})
        return hydrate_feed_metadata(
            feed,
            domain=meta.get("domain") or extract_domain(feed.feed_link),
            site_name=meta.get("site_name"),
            author=meta.get("author"),
            discovered_feed_url=meta.get("discovered_feed_url"),
            fetch_homepage=True,
            force=force,
            timeout=timeout,
        )

    max_workers = max(1, min(int(workers or 1), len(feeds) or 1, 24))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_work, f) for f in feeds]
        for fut in as_completed(futures):
            try:
                res = fut.result()
                counts["processed"] += 1
                if res.get("updated_title"):
                    counts["titles_updated"] += 1
                if res.get("updated_icon"):
                    counts["icons_saved"] += 1
                if res.get("promoted_rss"):
                    counts["rss_promoted"] += 1
            except Exception as exc:
                logging.debug(f" ---> Timeless feed hydrate error: {exc}")
                counts["errors"] += 1

    logging.debug(f" ---> Timeless feed hydration complete ({max_workers} workers): {dict(counts)}")
    return dict(counts)


def _decode_html_bytes(html_bytes, encoding=None, content_type=""):
    """Decode fetched HTML bytes without falling into requests' RFC-2616 ISO-8859-1 mojibake trap."""
    if isinstance(html_bytes, str):
        return html_bytes
    if not html_bytes:
        return ""

    ct_low = (content_type or "").lower()
    has_explicit_charset = "charset=" in ct_low
    enc = (encoding or "").strip()

    if not has_explicit_charset and (not enc or enc.lower() in ("iso-8859-1", "latin-1", "latin1")):
        head = html_bytes[:4096]
        meta_match = re.search(
            rb"<meta[^>]+charset\s*=\s*['\"]?\s*([a-zA-Z0-9._-]+)",
            head,
            flags=re.IGNORECASE,
        )
        if meta_match:
            meta_enc = meta_match.group(1).decode("ascii", errors="ignore").strip()
            if meta_enc:
                try:
                    return html_bytes.decode(meta_enc)
                except (LookupError, UnicodeDecodeError):
                    pass
        try:
            return html_bytes.decode("utf-8")
        except UnicodeDecodeError:
            pass

    return smart_str(html_bytes, encoding=enc or "utf-8", errors="replace")


def extract_readable_article(url, html_bytes, encoding=None, content_type=""):
    """Extract clean article HTML, title, author, site name, RSS link, favicons, and images."""
    decoded = _decode_html_bytes(html_bytes, encoding=encoding, content_type=content_type)
    soup = BeautifulSoup(decoded, "lxml")
    domain = extract_domain(url)

    discovered_feed_url, rss_title = _extract_rss_url_and_title(soup, url)
    icon_urls = _extract_icon_urls(soup, url)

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

    doc = readability.Document(decoded, url=url, positive_keywords="post,entry,article,essay,content")
    summary_html = sanitize_article_html(doc.summary(html_partial=True))
    og_title = soup.find("meta", attrs={"property": "og:title"})
    h1 = soup.find("h1")
    title = (
        (og_title.get("content") if og_title and og_title.get("content") else "")
        or (h1.get_text(" ", strip=True) if h1 else "")
        or (doc.title() or "")
    ).strip()

    from apps.timeless.dates import extract_published_date

    published_at, _, _ = extract_published_date(
        soup,
        url=url,
        article_html=summary_html,
        raw_html=decoded,
        title=title,
    )

    site_name = _extract_site_name(
        soup,
        url,
        domain=domain,
        article_title=title,
        author=author,
        rss_title=rss_title,
        is_homepage=False,
    )

    content_soup = BeautifulSoup(summary_html, "lxml")
    canon_page_url = canonicalize_url(url)
    image_urls = []
    for img in content_soup.find_all("img", src=True):
        raw_attr = (img.get("src") or "").strip()
        if not raw_attr or raw_attr.startswith("#"):
            continue
        raw_src = urljoin(url, raw_attr)
        if raw_src == url or (canon_page_url and canonicalize_url(raw_src) == canon_page_url):
            continue
        safe_src = sanitize_image_url(raw_src)
        if safe_src and safe_src not in image_urls:
            image_urls.append(safe_src)
        if len(image_urls) >= 6:
            break

    plain = strip_html_text(summary_html)
    word_count = len(plain.split())
    return {
        "title": sanitize_plain_text(title),
        "content": summary_html,
        "author": sanitize_plain_text(author),
        "site_name": sanitize_plain_text(site_name),
        "published_at": published_at,
        "discovered_feed_url": discovered_feed_url,
        "icon_urls": icon_urls,
        "image_urls": image_urls,
        "word_count": word_count,
        "opening_chars": min(len(plain), 900),
        "plain_text": plain,
    }


def _extract_published_date(soup, url="", article_html="", raw_html="", title=""):
    """Delegate to apps/timeless/dates.py multi-layer publication date extractor."""
    from apps.timeless.dates import extract_published_date

    dt, _, _ = extract_published_date(
        soup,
        url=url,
        article_html=article_html,
        raw_html=raw_html,
        title=title,
    )
    return dt


MAX_TRANSIENT_FETCH_ATTEMPTS = 3
_TRANSIENT_HTTP_STATUSES = frozenset({408, 429, 500, 502, 503, 504})
_TRANSIENT_BACKOFF_HOURS = (1, 6, 24)


def _record_transient_fetch_failure(story):
    """Keep transient publisher failures retryable with backoff up to MAX_TRANSIENT_FETCH_ATTEMPTS."""
    attempts = int(getattr(story, "fetch_attempts", 0) or 0) + 1
    story.fetch_attempts = attempts
    if attempts < MAX_TRANSIENT_FETCH_ATTEMPTS:
        backoff_hours = _TRANSIENT_BACKOFF_HOURS[min(attempts - 1, len(_TRANSIENT_BACKOFF_HOURS) - 1)]
        story.fetch_status = "pending"
        story.fetch_retry_after = datetime.datetime.utcnow() + datetime.timedelta(hours=backoff_hours)
        story.save()
        return "retry"
    story.fetch_status = "failed"
    story.fetch_retry_after = None
    story.is_active = False
    story.save()
    return "failed"


def fetch_story_content(story, timeout=15):
    """Fetch and extract readable HTML for one MTimelessStory directly from its publisher URL."""
    url = story.story_permalink
    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}
    try:
        resp = safe_requests_get(url, headers=headers, timeout=timeout, allow_redirects=True)
    except UnsafeUrlError:
        story.fetch_status = "blocked"
        story.fetch_retry_after = None
        story.is_active = False
        story.save()
        return "blocked"
    except requests.RequestException:
        return _record_transient_fetch_failure(story)

    if resp.status_code in _TRANSIENT_HTTP_STATUSES:
        return _record_transient_fetch_failure(story)

    if is_blocked_response(resp) or is_google_consent_url(resp.url):
        story.fetch_status = "blocked"
        story.fetch_retry_after = None
        story.is_active = False
        story.save()
        return "blocked"

    if resp.status_code != 200 or not resp.content:
        story.fetch_status = "failed"
        story.fetch_retry_after = None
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
        extracted = extract_readable_article(
            resp.url or url,
            resp.content,
            encoding=resp.encoding,
            content_type=resp.headers.get("Content-Type") or "",
        )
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

    clean_extracted_title = sanitize_plain_text(extracted["title"])
    if clean_extracted_title and (
        not story.story_title or story.story_title == story.site_domain or story.source == "backlink"
    ):
        story.story_title = clean_extracted_title[:1024]
    clean_extracted_author = sanitize_plain_text(extracted["author"])
    if clean_extracted_author and not story.story_author_name:
        story.story_author_name = clean_extracted_author
    clean_extracted_site = sanitize_plain_text(extracted["site_name"])
    if clean_extracted_site:
        story.site_name = clean_extracted_site
    if extracted["discovered_feed_url"]:
        story.discovered_feed_url = extracted["discovered_feed_url"]
    if extracted.get("published_at"):
        story.story_date = extracted["published_at"]

    story.set_sanitized_content(extracted["content"], already_sanitized=True)
    story.image_urls = extracted["image_urls"]
    story.word_count = extracted["word_count"]
    story.reading_minutes = estimate_reading_minutes(extracted["word_count"])
    story.opening_chars = extracted["opening_chars"]
    story.fetch_status = "fetched"
    story.fetch_retry_after = None
    story.sync_derived_fields()
    story.save()

    # Hydrate site title, RSS discovery, and favicon on the associated Feed (even when no RSS feed exists)
    try:
        feed = Feed.objects.filter(pk=story.story_feed_id).first()
        if feed and (_feed_needs_title(feed, story.site_domain) or not feed.favicon_color):
            page_html = _decode_html_bytes(
                resp.content,
                encoding=resp.encoding,
                content_type=resp.headers.get("Content-Type") or "",
            )
            hydrate_feed_metadata(
                feed,
                domain=story.site_domain,
                page_html=page_html,
                site_name=extracted.get("site_name") or story.site_name,
                author=story.story_author_name,
                discovered_feed_url=extracted.get("discovered_feed_url") or story.discovered_feed_url,
                icon_urls=extracted.get("icon_urls") or [],
                fetch_homepage=not bool(extracted.get("site_name")),
                timeout=min(timeout, 10),
            )
    except Exception as exc:
        logging.debug(f" ---> Timeless inline feed hydration skipped for {story.site_domain}: {exc}")

    return "fetched"


def fetch_pending_stories(limit=200, timeout=15, workers=10):
    """Fetch readable content for due pending MTimelessStory documents concurrently, highest saves first."""
    counts = Counter()
    now = datetime.datetime.utcnow()
    pending = list(
        MTimelessStory.objects(
            __raw__={
                "fetch_status": "pending",
                "$or": [
                    {"fetch_retry_after": None},
                    {"fetch_retry_after": {"$exists": False}},
                    {"fetch_retry_after": {"$lte": now}},
                ],
            }
        )
        .order_by("-saves_count", "-inbound_links")
        .limit(limit)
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


def resanitize_legacy_stories(limit=5000):
    """One-off backfill: sanitize legacy MTimelessStory rows once and set content_sanitized=True."""
    updated = 0
    for story in MTimelessStory.objects(content_sanitized__ne=True).limit(limit):
        if story.story_content_z:
            story.set_sanitized_content(story.story_content)
        else:
            story.content_sanitized = True
        story.save()
        updated += 1
    logging.debug(f" ---> Timeless resanitize complete: {updated} legacy stories updated")
    return {"updated": updated}
