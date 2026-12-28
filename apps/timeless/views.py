"""apps/timeless/views.py: REST API endpoints for Timeless Reads.

Endpoints:
  GET  /timeless/stories    - Load ranked, filtered, or searched Timeless Reads stories
  GET  /timeless/themes     - Sidebar broad themes + format shortcuts with live counts
  POST /timeless/feedback   - Explicit More like this (+1) / Less like this (-1) / Clear (0)
  POST /timeless/telemetry             - Dwell, scroll depth, bounce, reread, save/share session signals
  POST /timeless/interests             - Boost/mute theme pills or add/remove custom interests
  POST /timeless/search_history/delete - Hide one or all searches from a user's recent dropdown
"""

import datetime
import hashlib
import math
import random

import redis
from django.conf import settings
from django.utils.translation import gettext
from pymongo import ReturnDocument

from apps.analyzer.hidden_text import HiddenTextFilters
from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    apply_classifier_author_regex,
    apply_classifier_authors,
    apply_classifier_feeds,
    apply_classifier_tags,
    apply_classifier_text_regex,
    apply_classifier_texts,
    apply_classifier_title_regex,
    apply_classifier_titles,
    apply_classifier_url_regex,
    apply_classifier_urls,
    load_scoped_classifiers,
    sort_classifiers_by_feed,
)
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed, MStarredStory
from apps.social.models import MSharedStory
from apps.timeless.enrich import embed_label_to_z, embed_query_text
from apps.timeless.models import (
    MAX_LABELS_PER_KIND,
    MAX_SEEN_HASHES,
    MAX_TRACE_LENGTH,
    MAX_VOTES_STORED,
    MTimelessSearch,
    MTimelessStory,
    MTimelessUserProfile,
    MTimelessValueModel,
    clean_search_query,
    filter_unread_story_hashes,
    get_read_timeless_story_hashes,
    sanitize_plain_text,
    strip_html_text,
)
from apps.timeless.ranker import (
    FLOW_VERSION,
    continuous_signals,
    dwell_credit,
    rank_slates,
    read_outcome,
    update_taste_z,
)
from apps.timeless.search import SEARCH_EXCLUDE_CAP, SearchTimelessStory
from apps.timeless.taxonomy import (
    FORMAT_BY_SLUG,
    READING_TIME_BUCKETS,
    STARTER_PILLS,
    normalize_theme,
)
from utils import json_functions as json
from utils import log as logging
from utils.story_functions import (
    format_story_link_date__long,
    format_story_link_date__short,
    strip_tags_preserve_blockquote,
)
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import is_true
from vendor.timezones.utilities import localtime_for_timezone

VALID_SORTS = ("for_you", "top", "shuffle", "unread")
STATELESS_RANK_POOL = 240
SHUFFLE_CHUNK_SIZE = 96
FOR_YOU_CHUNK_SIZE = 96
UNREAD_SCAN_MAX_BATCHES = 40
UNREAD_SCAN_MIN_BATCH_SIZE = 120


def _clean_label(raw):
    cleaned = " ".join(str(raw or "").split()).strip()
    return cleaned[:48]


def _parse_theme_or_format(raw):
    """Interpret a sidebar selection slug as (theme_slug, format_slug)."""
    if not raw:
        return None, None
    slug = str(raw).strip().lower()
    if slug.startswith("timeless:"):
        slug = slug[len("timeless:") :]
    if slug in ("", "all"):
        return None, None
    if slug in FORMAT_BY_SLUG:
        return None, slug
    norm = normalize_theme(slug)
    return norm, None


def _enrich_stories_for_user(stories_objs, request, user, user_votes=None, widget=False):
    """Apply NewsBlur read state, starred/shared state, feeds, and classifiers to MTimelessStory list.

    apps/timeless/views.py: `user` comes from get_user(request) and provides display defaults
    (such as timezone for signed-out readers). Always gate private profile/read/classifier state
    on `request.user.is_authenticated` so anonymous callers never inherit HOMEPAGE_USERNAME.
    """
    is_authenticated = bool(getattr(request, "user", None) and request.user.is_authenticated)
    auth_user = request.user if is_authenticated else None
    user_votes = user_votes if (is_authenticated and user_votes) else {}
    now = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone)
    stories = [s.format_story_dict() for s in stories_objs]

    # Attach per-user More/Less vote
    for story in stories:
        vote = int(user_votes.get(story["story_hash"], 0))
        story["timeless"]["vote"] = vote
        story["recommendation_feedback"] = vote

    # Read state from Redis (checking both RS:<uid> and durable TLRS:<uid>)
    r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    read_hashes = (
        get_read_timeless_story_hashes(auth_user.pk, [s["story_hash"] for s in stories], r=r2)
        if (is_authenticated and stories)
        else set()
    )

    stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(
        stories, auth_user.pk if is_authenticated else 0, check_all=True
    )

    # Feed metadata (sync hydrated Feed.feed_title onto story["timeless"]["site_name"] too)
    story_feed_ids = list({s["story_feed_id"] for s in stories})
    all_feeds_by_id = {f.pk: f for f in Feed.objects.filter(pk__in=story_feed_ids)}
    for story in stories:
        f = all_feeds_by_id.get(story["story_feed_id"])
        if f and f.feed_title:
            clean_title = sanitize_plain_text(f.feed_title) or f.feed_link or ""
            story["timeless"]["site_name"] = clean_title
            story["timeless"]["has_rss_feed"] = not f.is_timeless
    usersubs = (
        UserSubscription.subs_for_feeds(auth_user.pk, feed_ids=story_feed_ids) if is_authenticated else []
    )
    usersub_ids = [sub.feed_id for sub in usersubs]
    unsub_feed_ids = list(set(story_feed_ids).difference(set(usersub_ids)))
    unsub_feeds = []
    for fid in unsub_feed_ids:
        if fid in all_feeds_by_id:
            # apps/timeless/views.py: Skip per-feed similar_feeds M2M queries; Timeless story lists never show them.
            canon = all_feeds_by_id[fid].canonical(include_favicon=False, include_similar=False)
            if canon.get("feed_title"):
                canon["feed_title"] = sanitize_plain_text(canon["feed_title"])
            unsub_feeds.append(canon)

    # Classifiers (identical to load_trending_stories in apps/reader/views.py)
    has_scoped = (
        is_authenticated and auth_user.profile.is_archive and auth_user.profile.has_scoped_classifiers
    )
    folder_feed_ids = None
    if is_authenticated and (story_feed_ids or has_scoped):
        if story_feed_ids:
            classifier_feeds = list(
                MClassifierFeed.objects(user_id=auth_user.pk, feed_id__in=story_feed_ids, social_user_id=0)
            )
            classifier_authors = list(
                MClassifierAuthor.objects(user_id=auth_user.pk, feed_id__in=story_feed_ids)
            )
            classifier_titles = list(
                MClassifierTitle.objects(user_id=auth_user.pk, feed_id__in=story_feed_ids)
            )
            classifier_tags = list(MClassifierTag.objects(user_id=auth_user.pk, feed_id__in=story_feed_ids))
            classifier_texts = list(MClassifierText.objects(user_id=auth_user.pk, feed_id__in=story_feed_ids))
            classifier_urls = list(MClassifierUrl.objects(user_id=auth_user.pk, feed_id__in=story_feed_ids))
        else:
            classifier_feeds = []
            classifier_authors = []
            classifier_titles = []
            classifier_tags = []
            classifier_texts = []
            classifier_urls = []

        if has_scoped:
            scoped = load_scoped_classifiers(auth_user.pk)
            classifier_titles.extend(scoped["titles"])
            classifier_texts.extend(scoped["texts"])
            classifier_urls.extend(scoped["urls"])
            classifier_authors.extend(scoped["authors"])
            classifier_tags.extend(scoped["tags"])
            try:
                usf = UserSubscriptionFolders.objects.get(user=auth_user)
                flat_folders = usf.flatten_folders()
                folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}
            except UserSubscriptionFolders.DoesNotExist:
                folder_feed_ids = {}
    else:
        classifier_feeds = []
        classifier_authors = []
        classifier_titles = []
        classifier_tags = []
        classifier_texts = []
        classifier_urls = []

    hidden_text_filters = HiddenTextFilters.for_user(auth_user) if is_authenticated else HiddenTextFilters()
    classifiers = (
        sort_classifiers_by_feed(
            user=auth_user,
            feed_ids=story_feed_ids,
            classifier_feeds=classifier_feeds,
            classifier_authors=classifier_authors,
            classifier_titles=classifier_titles,
            classifier_tags=classifier_tags,
            classifier_texts=classifier_texts,
            classifier_urls=classifier_urls,
            folder_feed_ids=folder_feed_ids,
            hidden_text_filters=hidden_text_filters,
        )
        if is_authenticated
        else {}
    )

    from apps.reader.views import get_prompt_scores_or_queue

    user_is_pro = is_authenticated and auth_user.profile.is_pro
    prompt_data = (
        get_prompt_scores_or_queue(
            auth_user, stories, feed_ids=story_feed_ids, folder_feed_ids=folder_feed_ids
        )
        if is_authenticated
        else {"scores": {}, "details": {}}
    )

    story_hash_list = [s["story_hash"] for s in stories]
    starred_stories = {}
    shared_stories = {}
    if is_authenticated and story_hash_list:
        starred_stories = {
            s.story_hash: s
            for s in MStarredStory.objects(user_id=auth_user.pk, story_hash__in=story_hash_list).hint(
                [("user_id", 1), ("story_hash", 1)]
            )
        }
        shared_stories = {
            s.story_hash: {"shared_date": s.shared_date, "comments": s.comments}
            for s in MSharedStory.objects(user_id=auth_user.pk, story_hash__in=story_hash_list)
            .hint([("story_hash", 1)])
            .only("story_hash", "shared_date", "comments")
        }

    for story in stories:
        story["read_status"] = 1 if story["story_hash"] in read_hashes else 0
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, now)
        story["long_parsed_date"] = format_story_link_date__long(story_date, now)
        if story["story_hash"] in starred_stories:
            story["starred"] = True
            starred_story = Feed.format_story(starred_stories[story["story_hash"]])
            starred_date = localtime_for_timezone(starred_story["starred_date"], user.profile.timezone)
            story["starred_date"] = format_story_link_date__long(starred_date, now)
            story["starred_timestamp"] = int(starred_date.timestamp())
            story["user_tags"] = starred_story["user_tags"]
            story["user_notes"] = starred_story["user_notes"]
            story["highlights"] = starred_story["highlights"]
        if story["story_hash"] in shared_stories:
            story["shared"] = True
            story["shared_comments"] = strip_tags_preserve_blockquote(
                shared_stories[story["story_hash"]]["comments"]
            )
            share_user_ids = list(story.get("share_user_ids") or [])
            if auth_user.pk not in share_user_ids:
                share_user_ids.append(auth_user.pk)
            story["share_user_ids"] = share_user_ids
        story["intelligence"] = {
            "feed": apply_classifier_feeds(classifier_feeds, story["story_feed_id"]),
            "author": apply_classifier_authors(classifier_authors, story, folder_feed_ids=folder_feed_ids),
            "author_regex": (
                apply_classifier_author_regex(classifier_authors, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "tags": apply_classifier_tags(classifier_tags, story, folder_feed_ids=folder_feed_ids),
            "title": apply_classifier_titles(classifier_titles, story, folder_feed_ids=folder_feed_ids),
            "title_regex": (
                apply_classifier_title_regex(classifier_titles, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "text": (
                apply_classifier_texts(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if is_authenticated and auth_user.profile.premium_available_text_classifiers
                else 0
            ),
            "text_regex": (
                apply_classifier_text_regex(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro and auth_user.profile.premium_available_text_classifiers
                else 0
            ),
            "url": apply_classifier_urls(
                classifier_urls,
                story,
                user_is_premium=is_authenticated and auth_user.profile.is_premium,
                folder_feed_ids=folder_feed_ids,
            ),
            "url_regex": (
                apply_classifier_url_regex(classifier_urls, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "prompt": prompt_data["scores"].get(story["story_hash"], 0),
        }
        story["prompt_classifiers"] = prompt_data["details"].get(story["story_hash"], [])
        story["score"] = UserSubscription.score_story(story["intelligence"])

    hidden_text_filters.apply_to_stories(stories)
    return stories, unsub_feeds, classifiers, user_profiles


def load_timeless_stories_payload(request, default_sort=None):
    """Core loader shared by GET/POST /timeless/stories and /reader/trending_stories?trending_type=timeless_reads."""
    user = get_user(request)
    is_authenticated = bool(getattr(request, "user", None) and request.user.is_authenticated)
    auth_user = request.user if is_authenticated else None
    is_archive = bool(is_authenticated and auth_user.profile.is_archive)
    # apps/timeless/views.py: assetmodel.js switches GET -> POST once query params exceed 2000 bytes
    # (e.g. paginating with exclude_hashes[]), so read from POST when present and fall back to GET.
    params = request.POST if request.method == "POST" and request.POST else request.GET

    raw_theme = params.get("theme") or ""
    raw_format = params.get("format") or ""
    theme_slug, format_slug = _parse_theme_or_format(raw_theme)
    if raw_format and raw_format in FORMAT_BY_SLUG:
        format_slug = raw_format

    reading_time = (params.get("reading_time") or "all").lower()
    if reading_time not in READING_TIME_BUCKETS:
        reading_time = "all"

    query_text = clean_search_query(params.get("query") or "")
    tags = [t.strip() for t in (params.getlist("tag") or params.getlist("tags[]")) if t.strip()]
    exclude_hashes = [
        h.strip() for h in (params.getlist("exclude_hash") or params.getlist("exclude_hashes[]")) if h.strip()
    ]

    requested_sort = (params.get("sort") or default_sort or ("for_you" if is_archive else "top")).lower()
    if requested_sort not in VALID_SORTS:
        requested_sort = "for_you" if is_archive else "top"

    read_filter = (params.get("read_filter") or "all").lower()
    if requested_sort == "unread":
        read_filter = "unread"

    try:
        page = max(int(params.get("page", 1)), 1)
    except (TypeError, ValueError):
        page = 1
    try:
        limit = min(max(int(params.get("limit", 12)), 1), 60)
    except (TypeError, ValueError):
        limit = 12
    widget = is_true(params.get("widget", False))
    if widget:
        limit = min(limit, 6)
    offset = (page - 1) * limit

    # Tier gating: Free/Premium browse themes & top/shuffle/keyword; Premium Archive unlocks
    # semantic vector search and flow-v1 adaptive personalized ranking.
    archive_required = False
    archive_feature = None
    effective_sort = requested_sort
    use_semantic = False

    if requested_sort == "for_you" and not is_archive:
        archive_required = True
        archive_feature = "timeless_personalized"
        effective_sort = "top"

    if query_text:
        if is_archive:
            use_semantic = True
        else:
            archive_required = True
            archive_feature = "timeless_semantic_search"

    profile = MTimelessUserProfile.get_or_create(auth_user.pk) if is_authenticated else None
    muted_themes = list(profile.muted_themes or []) if (profile and is_archive) else []
    boosted_themes = list(profile.boosted_themes or []) if (profile and is_archive) else []
    custom_interests = list(profile.custom_interests or []) if (profile and is_archive) else []

    # Retrieve candidate hashes via Elasticsearch (with MongoDB fallback).
    # For read_filter=unread, fetch candidate batches first and filter with targeted Redis
    # sismember pipeline checks instead of pulling the user's entire RS:{user_id} set.
    query_vector = None
    if use_semantic and query_text:
        query_vector, _ = embed_query_text(query_text)

    effective_exclude = set(exclude_hashes)
    filter_unread = bool(read_filter == "unread" and is_authenticated)
    raw_scan_param = (params.get("scan_offset") or "").strip()
    has_scan_cursor = bool(raw_scan_param)
    try:
        scan_offset = max(0, int(raw_scan_param or 0))
    except (TypeError, ValueError):
        scan_offset = 0
        has_scan_cursor = False
    # apps/timeless/views.py: For deterministic sorts, subtract the client-supplied
    # exclude count from offset instead of zeroing it so both full exclusion lists (web)
    # and bounded trailing windows (iOS/Android) land on the right page without repeats.
    # For unread paging, treat scan_offset as a stable raw-corpus cursor (skip nothing
    # when provided and filter exclude_hashes in Python so offsets do not shift).
    # For stateless ranked paging (no exclude_hashes), cap at a fixed pool size
    # across every page so the seeded ranker/shuffler never reshuffles on deep pages.
    effective_for_you = effective_sort == "for_you" and is_archive and not query_text
    ranked_sort = effective_for_you or effective_sort == "shuffle"
    stateless_ranked = ranked_sort and not effective_exclude
    stateless_ranked_offset = offset if stateless_ranked else 0
    # apps/timeless/views.py: For Archive For You page > 1 with client exclusions, also exclude
    # the user's recent seen_hashes during candidate retrieval so previously seen top essays never
    # exhaust the 96-story pool before ranking. Keep client exclude_hashes first in priority order.
    if effective_for_you and profile and page > 1 and not stateless_ranked:
        retrieval_exclude = list(
            dict.fromkeys(list(exclude_hashes) + list((profile.seen_hashes or [])[-500:]))
        )
    else:
        retrieval_exclude = list(dict.fromkeys(exclude_hashes))
    # Track exclusions beyond SEARCH_EXCLUDE_CAP so long sessions (>2,000 excluded hashes)
    # scan past dropped exclusions in Python and emit next_scan_offset instead of stalling.
    overflow_exclude = (
        set(retrieval_exclude[SEARCH_EXCLUDE_CAP:]) if len(retrieval_exclude) > SEARCH_EXCLUDE_CAP else set()
    )
    chunked_shuffle = effective_sort == "shuffle" and not filter_unread
    chunked_for_you = effective_for_you and not filter_unread
    chunked_mode = chunked_shuffle or chunked_for_you
    base_chunk_size = FOR_YOU_CHUNK_SIZE if chunked_for_you else SHUFFLE_CHUNK_SIZE
    # Keep chunk size an exact multiple of limit (<= 96, strictly inside iOS's 120-hash and
    # Android's 200-hash trailing exclude_hashes windows) so stateless page=N boundaries never
    # straddle chunks and native clients advance cleanly across the full corpus without repeats.
    effective_chunk_size = max(limit, (base_chunk_size // limit) * limit) if chunked_mode else base_chunk_size
    shuffle_chunk_idx = offset // effective_chunk_size if chunked_mode else 0
    shuffle_chunk_offset = offset % effective_chunk_size if chunked_mode else 0
    unread_ranked = ranked_sort and filter_unread
    unread_ranked_stateless = unread_ranked and not effective_exclude
    unread_ranked_cursor = unread_ranked and bool(effective_exclude)
    base_unread_window = FOR_YOU_CHUNK_SIZE if effective_for_you else SHUFFLE_CHUNK_SIZE
    unread_ranked_window = max(limit, (min(base_unread_window, STATELESS_RANK_POOL) // limit) * limit)
    max_stateless_unread_offset = max(
        unread_ranked_window, (STATELESS_RANK_POOL // unread_ranked_window) * unread_ranked_window
    )
    unread_window_idx = offset // unread_ranked_window if unread_ranked_stateless else 0
    unread_window_offset = offset % unread_ranked_window if unread_ranked_stateless else 0
    if chunked_mode:
        target_count = effective_chunk_size + 1
    elif unread_ranked:
        # Keep Unread For You and Unread Shuffle on limit-aligned <=96-story unread windows so
        # stateless page=N callers advance cleanly across windows and bounded native exclusions
        # (iOS 120 / Android 200) advance across the full unread corpus via next_scan_offset.
        target_count = unread_ranked_window
    elif stateless_ranked:
        target_count = STATELESS_RANK_POOL
    elif ranked_sort:
        target_count = max(limit * 6, 96)
    else:
        target_count = limit + 1
    if unread_ranked_stateless:
        skip_unread = 0 if has_scan_cursor else (unread_window_idx * unread_ranked_window)
    elif ranked_sort or has_scan_cursor:
        skip_unread = 0
    else:
        skip_unread = max(offset - len(effective_exclude), 0)
    exhausted_corpus = True
    next_scan_offset = None
    raw_pos_after = {}
    scanned_raw_end = scan_offset
    window_start_raw_offset = scan_offset

    use_mongo_fallback = False

    def _fetch_candidate_batch(batch_offset, batch_limit, apply_exclude=True):
        nonlocal use_mongo_fallback
        batch_exclude = retrieval_exclude if apply_exclude else None
        hashes = None
        if not use_mongo_fallback:
            hashes = SearchTimelessStory.query_hashes(
                query_text=query_text or None,
                query_vector=query_vector,
                theme=theme_slug,
                format_shortcut=format_slug,
                tags=tags,
                reading_time=reading_time,
                muted_themes=muted_themes,
                exclude_hashes=batch_exclude,
                offset=batch_offset,
                limit=batch_limit,
            )
        if use_mongo_fallback or hashes is None or (batch_offset == 0 and not hashes):
            fallback_hashes = SearchTimelessStory.mongo_fallback_query(
                query_text=query_text or None,
                theme=theme_slug,
                format_shortcut=format_slug,
                tags=tags,
                reading_time=reading_time,
                muted_themes=muted_themes,
                exclude_hashes=batch_exclude,
                offset=batch_offset,
                limit=batch_limit,
            )
            if hashes is None or fallback_hashes:
                use_mongo_fallback = True
            return fallback_hashes or []
        return hashes or []

    if chunked_mode:
        # Chunked Shuffle and Chunked For You load fixed corpus chunks inside their selection
        # blocks below so bounded native exclusion windows (iOS 120 / Android 200) and long web
        # sessions advance across the entire corpus via scan_offset without repeating or stalling.
        candidate_hashes = []
    elif stateless_ranked and (
        (not unread_ranked_stateless and stateless_ranked_offset >= target_count)
        or (unread_ranked_stateless and not has_scan_cursor and offset >= max_stateless_unread_offset)
    ):
        # Cap un-cursored stateless ranked paging at whole windows within STATELESS_RANK_POOL so
        # deep page=N requests never trigger up to UNREAD_SCAN_MAX_BATCHES search/Redis round trips;
        # cursor callers passing scan_offset continue past this cap in O(1) batches.
        candidate_hashes = []
    elif not filter_unread and not overflow_exclude:
        candidate_hashes = _fetch_candidate_batch(skip_unread, target_count)
    elif not filter_unread:
        batch_size = max(target_count, limit * 6, UNREAD_SCAN_MIN_BATCH_SIZE)
        candidate_hashes = []
        raw_offset = scan_offset if has_scan_cursor else skip_unread
        exhausted_corpus = False
        for _ in range(UNREAD_SCAN_MAX_BATCHES):
            batch_start = raw_offset
            batch = _fetch_candidate_batch(batch_start, batch_size)
            if not batch:
                exhausted_corpus = True
                break
            batch_pos = {h: batch_start + idx + 1 for idx, h in enumerate(batch)}
            filled_early = False
            has_remaining_in_batch = False
            for idx, h in enumerate(batch):
                if h in overflow_exclude:
                    continue
                candidate_hashes.append(h)
                raw_pos_after[h] = batch_pos[h]
                if len(candidate_hashes) >= target_count:
                    filled_early = True
                    has_remaining_in_batch = any(rem not in overflow_exclude for rem in batch[idx + 1 :])
                    raw_offset = batch_pos[h]
                    break
            if filled_early:
                if len(batch) < batch_size and not has_remaining_in_batch:
                    exhausted_corpus = True
                break
            raw_offset += len(batch)
            if len(batch) < batch_size:
                exhausted_corpus = True
                break
        scanned_raw_end = raw_offset
    else:
        batch_size = max(target_count, limit * 6, UNREAD_SCAN_MIN_BATCH_SIZE)
        candidate_hashes = []
        skipped = 0
        raw_offset = scan_offset
        exhausted_corpus = False
        window_start_recorded = has_scan_cursor
        # Keep raw corpus positions stable across unread cursor pages by filtering exclude_hashes
        # after batch retrieval instead of shrinking earlier offsets inside ES/Mongo.
        use_cursor_scan = not ranked_sort
        for _ in range(UNREAD_SCAN_MAX_BATCHES):
            batch_start = raw_offset
            batch = _fetch_candidate_batch(
                batch_start,
                batch_size,
                apply_exclude=not (use_cursor_scan or unread_ranked_cursor),
            )
            if not batch:
                exhausted_corpus = True
                break
            batch_pos = {h: batch_start + idx + 1 for idx, h in enumerate(batch)}
            unread_batch = filter_unread_story_hashes(auth_user.pk, batch)
            filled_early = False
            has_remaining_in_batch = False
            for u_idx, h in enumerate(unread_batch):
                if use_cursor_scan and h in effective_exclude:
                    continue
                if not (use_cursor_scan or unread_ranked_cursor) and h in overflow_exclude:
                    continue
                if skipped < skip_unread:
                    skipped += 1
                    continue
                if not window_start_recorded:
                    window_start_raw_offset = batch_pos[h] - 1
                    window_start_recorded = True
                candidate_hashes.append(h)
                raw_pos_after[h] = batch_pos[h]
                if len(candidate_hashes) >= target_count:
                    filled_early = True
                    if use_cursor_scan:
                        has_remaining_in_batch = any(
                            rem not in effective_exclude for rem in unread_batch[u_idx + 1 :]
                        )
                    elif unread_ranked_cursor:
                        has_remaining_in_batch = (u_idx + 1) < len(unread_batch)
                    else:
                        has_remaining_in_batch = any(
                            rem not in overflow_exclude for rem in unread_batch[u_idx + 1 :]
                        )
                    raw_offset = batch_pos[h]
                    break
            if filled_early:
                if len(batch) < batch_size and not has_remaining_in_batch:
                    exhausted_corpus = True
                break
            raw_offset += len(batch)
            if len(batch) < batch_size:
                exhausted_corpus = True
                break
        scanned_raw_end = raw_offset

    # apps/timeless/views.py: Two-phase candidate loading avoids pulling megabytes of compressed
    # essay HTML and 256-d ES vectors for all ~96 candidates when only <=12 stories are returned.
    ordered_candidate_count = 0
    selected_hashes = None
    selected_objs = []
    pool_payload = []
    if effective_for_you:
        value_model_doc = MTimelessValueModel.objects(version=FLOW_VERSION).first()
        value_model = value_model_doc.to_dict() if value_model_doc else None
        interest_vecs = list((profile.interest_vectors or {}).values()) if profile else []
        mute_vecs = list((profile.muted_vectors or {}).values()) if profile else []
        seen_for_rank = set(retrieval_exclude)

        def _rank_candidates(ranker_dicts, count, seen_ids, rng=None):
            if not ranker_dicts or count <= 0:
                return []
            by_hash = {d["story_hash"]: d for d in ranker_dicts}
            ranked_items = rank_slates(
                ranker_dicts,
                count=count,
                trace=(profile.recent_trace or []) if profile else [],
                value_model=value_model,
                interest_vecs=interest_vecs,
                mute_vecs=mute_vecs,
                boosted_labels=boosted_themes + custom_interests,
                muted_labels=muted_themes,
                taste_z=profile.taste_z if profile else "",
                seen_ids=seen_ids,
                serendipity=True,
                rng=rng,
            )
            return [by_hash[item["id"]] for item in ranked_items if item["id"] in by_hash]

        if chunked_for_you:
            # apps/timeless/views.py: Partition Archive For You into deterministic <=96-story chunks
            # (smaller than iOS's 120-hash and Android's 200-hash exclusion windows) so native clients
            # advance across the corpus via next_scan_offset without repeating earlier pools, and long
            # web sessions never stall on SEARCH_EXCLUDE_CAP.
            day_key = datetime.datetime.utcnow().strftime("%Y-%m-%d")

            def _load_for_you_chunk(c_idx):
                raw_chunk = _fetch_candidate_batch(
                    c_idx * effective_chunk_size,
                    effective_chunk_size + 1,
                    apply_exclude=False,
                )
                has_next = len(raw_chunk) > effective_chunk_size
                chunk_hashes = raw_chunk[:effective_chunk_size]
                if not chunk_hashes:
                    return [], has_next
                dicts_by_hash = MTimelessStory.fetch_ranker_dicts(chunk_hashes)
                docs = [dicts_by_hash[h] for h in chunk_hashes if h in dicts_by_hash]
                return docs, has_next

            selected_dicts = []
            pool_docs = []
            has_more = False
            if effective_exclude:
                c_idx = (scan_offset // effective_chunk_size) if has_scan_cursor else shuffle_chunk_idx
                excluded_now = set(seen_for_rank)
                max_for_you_hops = 8
                for _ in range(max_for_you_hops):
                    chunk_docs, chunk_has_next = _load_for_you_chunk(c_idx)
                    eligible = [d for d in chunk_docs if d["story_hash"] not in excluded_now]
                    if eligible:
                        if not pool_docs:
                            pool_docs = eligible
                        needed = limit - len(selected_dicts)
                        take = _rank_candidates(eligible, count=needed, seen_ids=excluded_now)
                        selected_dicts.extend(take)
                        excluded_now.update(d["story_hash"] for d in take)
                        leftover_in_chunk = len(eligible) > len(take)
                        if len(selected_dicts) >= limit:
                            has_more = leftover_in_chunk or chunk_has_next
                            if has_more:
                                next_scan_offset = (
                                    c_idx * effective_chunk_size
                                    if leftover_in_chunk
                                    else (c_idx + 1) * effective_chunk_size
                                )
                            break
                    if not chunk_has_next:
                        has_more = False
                        break
                    c_idx += 1
                    has_more = True
                    next_scan_offset = c_idx * effective_chunk_size
            else:
                c_idx = (scan_offset // effective_chunk_size) if has_scan_cursor else shuffle_chunk_idx
                c_offset = (scan_offset % effective_chunk_size) if has_scan_cursor else shuffle_chunk_offset
                max_for_you_hops = 4
                for _ in range(max_for_you_hops):
                    chunk_docs, chunk_has_next = _load_for_you_chunk(c_idx)
                    seed = (
                        f"{auth_user.pk if is_authenticated else 'anon'}:{day_key}:"
                        f"{theme_slug}:{format_slug}:{reading_time}:c{c_idx}"
                    )
                    ranked_chunk = _rank_candidates(
                        chunk_docs,
                        count=len(chunk_docs),
                        seen_ids=seen_for_rank,
                        rng=random.Random(seed),
                    )
                    if not pool_docs and ranked_chunk:
                        pool_docs = ranked_chunk
                    if c_offset < len(ranked_chunk):
                        needed = limit - len(selected_dicts)
                        take = ranked_chunk[c_offset : c_offset + needed]
                        selected_dicts.extend(take)
                        c_offset += len(take)
                        if len(selected_dicts) >= limit or not has_scan_cursor:
                            has_more = (c_offset < len(ranked_chunk)) or chunk_has_next
                            if has_more:
                                next_scan_offset = (
                                    c_idx * effective_chunk_size + c_offset
                                    if c_offset < len(ranked_chunk)
                                    else (c_idx + 1) * effective_chunk_size
                                )
                            break
                    elif not has_scan_cursor and page > 1:
                        has_more = chunk_has_next
                        if has_more:
                            next_scan_offset = (c_idx + 1) * effective_chunk_size
                        break
                    if not chunk_has_next:
                        has_more = False
                        break
                    c_idx += 1
                    c_offset = 0
                    has_more = True
                    next_scan_offset = c_idx * effective_chunk_size
            selected_hashes = [d["story_hash"] for d in selected_dicts]
            pool_payload = pool_docs[:40]
        elif filter_unread and effective_exclude:
            # Unread stateful For You: rank eligible unseen essays inside the current unread window
            # [scan_offset .. scanned_raw_end), advancing next_scan_offset to scanned_raw_end once
            # the window is drained so bounded native exclusions never revisit earlier unread pools.
            dicts_by_hash = MTimelessStory.fetch_ranker_dicts(candidate_hashes)
            ordered_ranker_dicts = [dicts_by_hash[h] for h in candidate_hashes if h in dicts_by_hash]
            ordered_candidate_count = len(ordered_ranker_dicts)
            eligible = [d for d in ordered_ranker_dicts if d["story_hash"] not in seen_for_rank]
            selected_dicts = _rank_candidates(eligible, count=limit, seen_ids=seen_for_rank)
            selected_hashes = [d["story_hash"] for d in selected_dicts]
            leftover = len(eligible) > len(selected_dicts)
            has_more = leftover or not exhausted_corpus
            if has_more:
                next_scan_offset = window_start_raw_offset if leftover else scanned_raw_end
            pool_payload = eligible[:40]
        else:
            # Stateless Unread + For You (including Page 1 before clients accumulate exclude_hashes):
            # rank the current <=96-story unread window with a deterministic daily per-window seed,
            # advance across windows on deep stateless pages, and emit next_scan_offset so both
            # stateful clients (page 2+ with exclude_hashes) and cursor callers stay aligned.
            dicts_by_hash = MTimelessStory.fetch_ranker_dicts(candidate_hashes)
            ordered_ranker_dicts = [dicts_by_hash[h] for h in candidate_hashes if h in dicts_by_hash]
            ordered_candidate_count = len(ordered_ranker_dicts)
            day_key = datetime.datetime.utcnow().strftime("%Y-%m-%d")
            seed = (
                f"{auth_user.pk if is_authenticated else 'anon'}:{day_key}:"
                f"{theme_slug}:{format_slug}:{reading_time}:u{unread_window_idx}"
            )
            ranked_dicts = _rank_candidates(
                ordered_ranker_dicts,
                count=len(ordered_ranker_dicts),
                seen_ids=seen_for_rank,
                rng=random.Random(seed),
            )
            selected_dicts = ranked_dicts[unread_window_offset : unread_window_offset + limit]
            selected_hashes = [d["story_hash"] for d in selected_dicts]
            window_remaining = len(ranked_dicts) > (unread_window_offset + len(selected_dicts))
            if not has_scan_cursor and (offset + limit) >= max_stateless_unread_offset:
                has_more = False
            else:
                has_more = window_remaining or not exhausted_corpus
            if has_more:
                next_scan_offset = window_start_raw_offset if window_remaining else scanned_raw_end
            pool_payload = ordered_ranker_dicts[:40]
    elif effective_sort == "shuffle":
        if chunked_shuffle:
            # apps/timeless/views.py: Partition Shuffle into deterministic limit-aligned chunks
            # and hop across up to 4 consecutive chunks when stale/excluded hashes leave a chunk
            # short, always returning next_scan_offset whenever has_more is True.
            day_key = datetime.datetime.utcnow().strftime("%Y-%m-%d")
            shuffle_seed = (params.get("shuffle_seed") or "").strip() or day_key

            def _load_shuffled_chunk(c_idx):
                raw_chunk = _fetch_candidate_batch(
                    c_idx * effective_chunk_size,
                    effective_chunk_size + 1,
                    apply_exclude=False,
                )
                has_next = len(raw_chunk) > effective_chunk_size
                chunk_hashes = raw_chunk[:effective_chunk_size]
                if not chunk_hashes:
                    return [], has_next
                active_set = MTimelessStory.fetch_active_hashes(chunk_hashes)
                active_hashes = [h for h in chunk_hashes if h in active_set]
                seed = (
                    f"{auth_user.pk if is_authenticated else 'anon'}:{shuffle_seed}:"
                    f"{theme_slug}:{format_slug}:{reading_time}:c{c_idx}"
                )
                random.Random(seed).shuffle(active_hashes)
                return active_hashes, has_next

            selected_hashes = []
            has_more = False
            max_chunk_hops = 4
            if effective_exclude:
                c_idx = (scan_offset // effective_chunk_size) if has_scan_cursor else shuffle_chunk_idx
                seen_this_page = set(effective_exclude)
                for _ in range(max_chunk_hops):
                    chunk_hashes_shuffled, chunk_has_next = _load_shuffled_chunk(c_idx)
                    remaining = [h for h in chunk_hashes_shuffled if h not in seen_this_page]
                    needed = limit - len(selected_hashes)
                    take = remaining[:needed]
                    selected_hashes.extend(take)
                    seen_this_page.update(take)
                    leftover_in_chunk = len(remaining) > len(take)
                    if len(selected_hashes) >= limit:
                        has_more = leftover_in_chunk or chunk_has_next
                        if has_more:
                            next_scan_offset = (
                                c_idx * effective_chunk_size
                                if leftover_in_chunk
                                else (c_idx + 1) * effective_chunk_size
                            )
                        break
                    if not chunk_has_next:
                        has_more = False
                        break
                    c_idx += 1
                    has_more = True
                    next_scan_offset = c_idx * effective_chunk_size
            else:
                c_idx = (scan_offset // effective_chunk_size) if has_scan_cursor else shuffle_chunk_idx
                c_offset = (scan_offset % effective_chunk_size) if has_scan_cursor else shuffle_chunk_offset
                for _ in range(max_chunk_hops):
                    chunk_hashes_shuffled, chunk_has_next = _load_shuffled_chunk(c_idx)
                    if c_offset < len(chunk_hashes_shuffled):
                        needed = limit - len(selected_hashes)
                        take = chunk_hashes_shuffled[c_offset : c_offset + needed]
                        selected_hashes.extend(take)
                        c_offset += len(take)
                        if len(selected_hashes) >= limit or not has_scan_cursor:
                            # Without scan_offset, stop after a partial chunk instead of spilling into
                            # c_idx + 1 so stateless page=N+1 callers do not repeat spilled items;
                            # cursor callers (web/iOS/Android) pass scan_offset and backfill smoothly.
                            has_more = (c_offset < len(chunk_hashes_shuffled)) or chunk_has_next
                            if has_more:
                                next_scan_offset = (
                                    c_idx * effective_chunk_size + c_offset
                                    if c_offset < len(chunk_hashes_shuffled)
                                    else (c_idx + 1) * effective_chunk_size
                                )
                            break
                    elif not has_scan_cursor and page > 1:
                        # Stateless page > 1 landed past the end of a short chunk; do not hop into
                        # c_idx + 1 or stateless page=N+1 (which maps to c_idx+1 offset 0) would
                        # repeat those essays. Emit next_scan_offset so cursor clients can continue.
                        # For page == 1 (including widgets), allow hopping so a stale chunk 0 never
                        # renders a blank first page.
                        has_more = chunk_has_next
                        if has_more:
                            next_scan_offset = (c_idx + 1) * effective_chunk_size
                        break
                    if not chunk_has_next:
                        has_more = False
                        break
                    c_idx += 1
                    c_offset = 0
                    has_more = True
                    next_scan_offset = c_idx * effective_chunk_size
        elif not effective_exclude:
            # Stateless Unread + Shuffle (including Page 1 before clients accumulate exclude_hashes):
            # shuffle the current <=96-story unread window with a deterministic seed, advance across
            # windows on deep pages, and emit next_scan_offset so cursor/native clients stay aligned.
            active_set = MTimelessStory.fetch_active_hashes(candidate_hashes)
            ordered_active_hashes = [h for h in candidate_hashes if h in active_set]
            ordered_candidate_count = len(ordered_active_hashes)
            shuffled = list(ordered_active_hashes)
            day_key = datetime.datetime.utcnow().strftime("%Y-%m-%d")
            shuffle_seed = (params.get("shuffle_seed") or "").strip() or day_key
            seed = (
                f"{auth_user.pk if is_authenticated else 'anon'}:{shuffle_seed}:"
                f"{theme_slug}:{format_slug}:{reading_time}:u{unread_window_idx}"
            )
            random.Random(seed).shuffle(shuffled)
            selected_hashes = shuffled[unread_window_offset : unread_window_offset + limit]
            window_remaining = len(shuffled) > (unread_window_offset + len(selected_hashes))
            if not has_scan_cursor and (offset + limit) >= max_stateless_unread_offset:
                has_more = False
            else:
                has_more = window_remaining or not exhausted_corpus
            if has_more:
                next_scan_offset = window_start_raw_offset if window_remaining else scanned_raw_end
        else:
            # Stateful Unread + Shuffle: shuffle eligible unseen essays inside the current unread
            # window [scan_offset .. scanned_raw_end), advancing next_scan_offset to scanned_raw_end
            # once the window is drained so bounded native exclusions (120/200) advance through
            # the full unread corpus without repeating earlier windows.
            active_set = MTimelessStory.fetch_active_hashes(candidate_hashes)
            ordered_active_hashes = [h for h in candidate_hashes if h in active_set]
            ordered_candidate_count = len(ordered_active_hashes)
            eligible = [h for h in ordered_active_hashes if h not in effective_exclude]
            shuffled = list(eligible)
            day_key = datetime.datetime.utcnow().strftime("%Y-%m-%d")
            shuffle_seed = (params.get("shuffle_seed") or "").strip() or day_key
            seed = (
                f"{auth_user.pk if is_authenticated else 'anon'}:{shuffle_seed}:"
                f"{theme_slug}:{format_slug}:{reading_time}:s{scan_offset}"
            )
            random.Random(seed).shuffle(shuffled)
            selected_hashes = shuffled[:limit]
            leftover = len(eligible) > len(selected_hashes)
            has_more = leftover or not exhausted_corpus
            if has_more:
                next_scan_offset = window_start_raw_offset if leftover else scanned_raw_end
    else:
        ordered_candidates = MTimelessStory.fetch_full_stories(candidate_hashes)
        ordered_candidate_count = len(ordered_candidates)
        selected_objs = ordered_candidates[:limit]
        has_more = len(ordered_candidates) > limit or (
            (filter_unread or bool(overflow_exclude)) and not exhausted_corpus
        )
        if (filter_unread or overflow_exclude) and has_more:
            if selected_objs:
                next_scan_offset = raw_pos_after.get(selected_objs[-1].story_hash, scanned_raw_end)
            else:
                next_scan_offset = scanned_raw_end

    if selected_hashes is not None:
        selected_objs = MTimelessStory.fetch_full_stories(selected_hashes)

    if (
        (filter_unread or overflow_exclude)
        and ranked_sort
        and next_scan_offset is None
        and not exhausted_corpus
        and len(candidate_hashes) < target_count
        and (stateless_ranked_offset + len(selected_objs)) >= ordered_candidate_count
    ):
        has_more = True
        next_scan_offset = scanned_raw_end

    stories, unsub_feeds, classifiers, user_profiles = _enrich_stories_for_user(
        selected_objs,
        request,
        user,
        user_votes=(profile.votes or {}) if profile else {},
        widget=widget,
    )

    if widget:
        from apps.reader.views import add_widget_thumbnails

        visible = [story for story in stories if story["score"] >= 0]
        add_widget_thumbnails(request, visible)
        return {
            "stories": visible,
            "feeds": unsub_feeds,
            "hidden_stories_removed": len(stories) - len(visible),
        }

    semantic_active = bool(use_semantic and query_vector)
    # apps/timeless/views.py: Log initial page-1 searches (semantic and keyword) for corpus mining
    # and user recent-search dropdowns; skip pagination and unread-scan continuations.
    if query_text and page == 1 and not exclude_hashes and not has_scan_cursor:
        MTimelessSearch.record_search(
            query=query_text,
            user_id=auth_user.pk if is_authenticated else None,
            semantic_active=semantic_active,
            theme=theme_slug or "",
            format_slug=format_slug or "",
            reading_time=reading_time,
            result_count=len(stories),
            top_story_hashes=[s["story_hash"] for s in stories[:5]],
        )

    recent_searches = MTimelessSearch.recent_for_user(auth_user.pk) if is_authenticated else []

    logging.user(
        request,
        "~FCLoading ~SB%s~SN timeless reads (theme=%s, sort=%s, p. %s)"
        % (len(stories), theme_slug or format_slug or "all", effective_sort, page),
    )

    return {
        "stories": stories,
        "user_profiles": user_profiles,
        "feeds": unsub_feeds,
        "classifiers": classifiers,
        "pool": pool_payload,
        "profile": profile.to_client_dict() if profile else None,
        "recent_searches": recent_searches,
        "themes": MTimelessStory.get_theme_counts(),
        "starter_pills": STARTER_PILLS,
        "mode": effective_sort,
        "requested_mode": requested_sort,
        "semantic_active": semantic_active,
        "is_archive": is_archive,
        "archive_required": archive_required,
        "archive_feature": archive_feature,
        "has_more": has_more,
        "next_scan_offset": next_scan_offset,
        "page": page,
    }


@json.json_view
def load_timeless_stories(request):
    return load_timeless_stories_payload(request)


def load_timeless_single_feed_payload(
    request,
    feed,
    offset=0,
    limit=12,
    classifier_filter_type=None,
    classifier_filter_value=None,
):
    """Serve Timeless Reads essays when a user opens a non-RSS timeless:<domain> Feed directly."""
    user = get_user(request)
    is_authenticated = bool(getattr(request, "user", None) and request.user.is_authenticated)
    auth_user = request.user if is_authenticated else None
    params = request.POST if request.method == "POST" else request.GET
    query_text = clean_search_query(params.get("query") or "")
    read_filter = (params.get("read_filter") or "all").lower()
    filter_unread = bool(read_filter == "unread" and is_authenticated)
    filter_starred = bool(read_filter == "starred")
    profile = MTimelessUserProfile.get_or_create(auth_user.pk) if is_authenticated else None
    if filter_starred:
        if not is_authenticated:
            objs = []
        else:
            starred_hashes = [
                s.story_hash
                for s in MStarredStory.objects(user_id=auth_user.pk, story_feed_id=feed.pk)
                .only("story_hash")
                .order_by("-starred_date")
            ]
            if not starred_hashes:
                objs = []
            else:
                starred_docs = {
                    s.story_hash: s
                    for s in MTimelessStory.objects(story_feed_id=feed.pk, story_hash__in=starred_hashes)
                }
                ordered_starred = [starred_docs[h] for h in starred_hashes if h in starred_docs]
                if query_text:
                    needle = query_text.lower()
                    ordered_starred = [
                        c
                        for c in ordered_starred
                        if needle
                        in " ".join(
                            [
                                c.story_title or "",
                                c.story_author_name or "",
                                c.hook or "",
                                c.site_name or "",
                                " ".join(c.subtopics or []),
                                " ".join(c.style_tags or []),
                                strip_html_text(c.story_content or ""),
                            ]
                        ).lower()
                    ]
                objs = ordered_starred[offset : offset + limit + 1]
    else:
        qs = (
            MTimelessStory.objects(story_feed_id=feed.pk, is_active=True)
            .exclude("content_vector")
            .order_by("-saves_count", "-story_date")
        )
        if query_text or filter_unread:
            needle = query_text.lower()
            matched = []
            batch_size = max((offset + limit + 1) * 2, 64)
            batch_start = 0
            # Keep keyword body decompression tightly bounded per web request while allowing
            # pure unread hash-set scans to skip further into a feed's read history.
            max_scan = 250 if query_text else 2000
            while batch_start < max_scan and len(matched) < offset + limit + 1:
                batch = list(qs[batch_start : batch_start + batch_size])
                if not batch:
                    break
                batch_start += len(batch)
                if filter_unread:
                    unread_set = set(filter_unread_story_hashes(auth_user.pk, [c.story_hash for c in batch]))
                    batch = [c for c in batch if c.story_hash in unread_set]
                for candidate in batch:
                    if needle:
                        haystack_parts = [
                            candidate.story_title or "",
                            candidate.story_author_name or "",
                            candidate.hook or "",
                            candidate.site_name or "",
                            " ".join(candidate.subtopics or []),
                            " ".join(candidate.style_tags or []),
                            strip_html_text(candidate.story_content or ""),
                        ]
                        if needle not in " ".join(haystack_parts).lower():
                            continue
                    matched.append(candidate)
                    if len(matched) >= offset + limit + 1:
                        break
                if batch_start >= max_scan:
                    break
            objs = matched[offset : offset + limit + 1]
        else:
            objs = list(qs[offset : offset + limit + 1])
    has_more = len(objs) > limit
    objs = objs[:limit]

    stories, unsub_feeds, classifiers, user_profiles = _enrich_stories_for_user(
        objs,
        request,
        user,
        user_votes=(profile.votes or {}) if profile else {},
        widget=False,
    )
    if classifier_filter_type and classifier_filter_value:
        from apps.reader.views import filter_stories_by_classifier

        # apps/timeless/views.py: Apply classifier filter after computing has_more so filtered
        # pagination across inflated scan windows matches load_single_feed().
        stories = filter_stories_by_classifier(stories, classifier_filter_type, classifier_filter_value)
    return {
        "stories": stories,
        "feeds": unsub_feeds,
        "feed_id": feed.pk,
        "feed_title": sanitize_plain_text(feed.feed_title),
        "feed_address": feed.feed_address,
        "feed_link": feed.feed_link,
        "fetched_once": True,
        "not_yet_fetched": False,
        "classifiers": classifiers.get(feed.pk, {}),
        "user_profiles": user_profiles,
        "has_more": has_more,
    }


@json.json_view
def load_timeless_themes(request):
    """Return broad themes + format shortcuts with active counts for the sidebar."""
    is_authenticated = bool(getattr(request, "user", None) and request.user.is_authenticated)
    auth_user = request.user if is_authenticated else None
    profile = MTimelessUserProfile.get_or_create(auth_user.pk) if is_authenticated else None
    counts = MTimelessStory.get_theme_counts()
    return {
        "code": 1,
        "total": counts["total"],
        "themes": counts["themes"],
        "formats": counts["formats"],
        "starter_pills": STARTER_PILLS,
        "is_archive": bool(is_authenticated and auth_user.profile.is_archive),
        "profile": profile.to_client_dict() if profile else None,
        "recent_searches": MTimelessSearch.recent_for_user(auth_user.pk) if is_authenticated else [],
    }


def _telemetry_taste_weight(y_last):
    """Return adaptive taste vector weight for a continuous telemetry engagement signal."""
    if abs(y_last) < 0.25:
        return 0.0
    return 0.45 * y_last if y_last > 0 else 0.25 * y_last


def _atomic_update_taste_z(coll, user_id, story_taste_z, weight, now, max_retries=5):
    """Compare-and-swap taste_z update so overlapping feedback/telemetry requests compose cleanly."""
    if not story_taste_z or not weight:
        return
    for _ in range(max_retries):
        snap = coll.find_one({"user_id": user_id}, {"taste_z": 1}) or {}
        expected_z = snap.get("taste_z") or ""
        next_z = update_taste_z(expected_z, story_taste_z, weight)
        if next_z == expected_z:
            return
        if expected_z == "":
            filt = {
                "user_id": user_id,
                "$or": [{"taste_z": ""}, {"taste_z": None}, {"taste_z": {"$exists": False}}],
            }
        else:
            filt = {"user_id": user_id, "taste_z": expected_z}
        res = coll.update_one(filt, {"$set": {"taste_z": next_z, "updated_at": now}})
        if res.modified_count:
            return


@ajax_login_required
@json.json_view
def save_timeless_feedback(request):
    """Record explicit More like this (+1), Less like this (-1), or Clear (0) on an essay."""
    user = request.user
    story_hash = (request.POST.get("story_hash") or "").strip()
    try:
        value = int(request.POST.get("value", 0))
    except (TypeError, ValueError):
        value = 0
    if value not in (-1, 0, 1):
        return {"code": -1, "message": gettext("Invalid feedback value.")}
    if not story_hash:
        return {"code": -1, "message": gettext("story_hash is required.")}

    story = MTimelessStory.objects(story_hash=story_hash).first()
    if not story:
        return {"code": -1, "message": gettext("Timeless story not found.")}

    MTimelessUserProfile.get_or_create(user.pk)
    now = datetime.datetime.utcnow()
    coll = MTimelessUserProfile._get_collection()
    # apps/timeless/views.py: Atomically transition votes.<story_hash> and read the prior
    # value in one document-level find_one_and_update so concurrent POSTs cannot both
    # observe the same prev_vote and double-increment global ranking counters.
    vote_field = f"votes.{story_hash}"
    if value in (1, -1):
        vote_update = {
            "$set": {vote_field: int(value), "updated_at": now},
            "$addToSet": {"voted_hashes": story_hash},
        }
    else:
        vote_update = {
            "$unset": {vote_field: ""},
            "$pull": {"voted_hashes": story_hash},
            "$set": {"updated_at": now},
        }
    before_doc = coll.find_one_and_update(
        {"user_id": user.pk},
        vote_update,
        return_document=ReturnDocument.BEFORE,
    )
    prev_votes = (before_doc or {}).get("votes") or {}
    prev_vote = int(prev_votes.get(story_hash, 0))

    # Update global story counters with exact prev_vote -> value deltas so toggling or
    # clearing a vote cannot pump dwell_n / dwell_sum for global value model training.
    inc_liked = (1 if value == 1 else 0) - (1 if prev_vote == 1 else 0)
    inc_disliked = (1 if value == -1 else 0) - (1 if prev_vote == -1 else 0)
    prev_credit = dwell_credit(1.2 if prev_vote == 1 else -1.2) if prev_vote != 0 else 0.0
    new_credit = dwell_credit(1.2 if value == 1 else -1.2) if value != 0 else 0.0
    inc_dwell_n = (1 if value != 0 else 0) - (1 if prev_vote != 0 else 0)
    inc_dwell_sum = round(new_credit - prev_credit, 6)
    update_doc = {}
    if inc_liked:
        update_doc["inc__liked_count"] = inc_liked
    if inc_disliked:
        update_doc["inc__disliked_count"] = inc_disliked
    if inc_dwell_n:
        update_doc["inc__dwell_n"] = inc_dwell_n
    if inc_dwell_sum:
        update_doc["inc__dwell_sum"] = inc_dwell_sum
    if update_doc:
        MTimelessStory.objects(story_hash=story_hash).update_one(**update_doc)

    # Update per-user adaptive trace & overflow trim atomically without overwriting votes.
    follow_update = {}
    if value != 0 and value != prev_vote:
        follow_update["$set"] = {"updated_at": now}
        follow_update["$push"] = {
            "recent_trace": {
                "$each": [
                    {
                        "story_hash": story_hash,
                        "vote": value,
                        "topic_id": story.topic_id,
                        "region_id": story.region_id,
                        "cluster_id": story.cluster_id,
                        "minutes": story.reading_minutes,
                        "site": story.site_domain,
                        "taste_z": story.taste_z,
                        "ts": int(now.timestamp()),
                    }
                ],
                "$slice": -MAX_TRACE_LENGTH,
            }
        }
    if value in (1, -1) and len(prev_votes) >= MAX_VOTES_STORED and story_hash not in prev_votes:
        overflow = len(prev_votes) + 1 - MAX_VOTES_STORED
        trim_keys = [k for k in list(prev_votes.keys())[:overflow] if k != story_hash]
        if trim_keys:
            follow_update["$unset"] = {f"votes.{k}": "" for k in trim_keys}
            follow_update["$pull"] = {"voted_hashes": {"$in": trim_keys}}
    if follow_update:
        coll.update_one({"user_id": user.pk}, follow_update)
    if value != 0 and value != prev_vote:
        _atomic_update_taste_z(coll, user.pk, story.taste_z, 0.8 if value == 1 else -0.65, now)

    profile = MTimelessUserProfile.objects(user_id=user.pk).first() or MTimelessUserProfile.get_or_create(
        user.pk
    )

    return {
        "code": 1,
        "story_hash": story_hash,
        "value": value,
        "profile": profile.to_client_dict(),
    }


@ajax_login_required
@json.json_view
def record_timeless_telemetry(request):
    """Record passive session signals (dwell, read depth, bounce, reread, save/share)."""
    user = request.user
    story_hash = (request.POST.get("story_hash") or "").strip()
    if not story_hash:
        return {"code": -1, "message": gettext("story_hash is required.")}

    story = MTimelessStory.objects(story_hash=story_hash).first()
    if not story:
        return {"code": -1, "message": gettext("Timeless story not found.")}

    def _int(name, default=0):
        try:
            return max(0, int(float(request.POST.get(name, default))))
        except (TypeError, ValueError, OverflowError):
            return default

    def _float(name, default=0.0):
        try:
            val = float(request.POST.get(name, default))
            return val if math.isfinite(val) else default
        except (TypeError, ValueError, OverflowError):
            return default

    dwell_ms = _int("dwell_ms", 0)
    read_ms = _int("read_ms", 0)
    depth = max(0.0, min(1.0, _float("depth", 0.0)))
    rereads = _int("rereads", 0)
    opened = is_true(request.POST.get("opened", False))
    saved = is_true(request.POST.get("saved", False))
    shared = is_true(request.POST.get("shared", False))
    followup = is_true(request.POST.get("followup", False))

    MTimelessUserProfile.get_or_create(user.pk)
    now = datetime.datetime.utcnow()
    now_ts = int(now.timestamp())
    coll = MTimelessUserProfile._get_collection()
    projection = {"votes": 1, "recent_trace": 1} if followup else {"votes": 1}
    snap = coll.find_one({"user_id": user.pk}, projection) or {}
    vote = int((snap.get("votes") or {}).get(story_hash, 0))

    # apps/timeless/views.py: When a native client sends a follow-up save/share confirmation
    # right after an already-flushed read, patch that recent trace event in place with $elemMatch
    # + positional `$` (immune to concurrent array index shifts) and apply only the signal delta.
    if followup and (saved or shared):
        trace = list(snap.get("recent_trace") or [])
        match_idx = None
        for idx in range(len(trace) - 1, -1, -1):
            entry = trace[idx]
            if entry.get("story_hash") == story_hash and (now_ts - int(entry.get("ts") or 0)) <= 120:
                match_idx = idx
                break
        if match_idx is not None:
            existing = trace[match_idx]
            existing_ts = existing.get("ts")

            set_fields = {"updated_at": now}
            changed = False
            if saved and not existing.get("saved"):
                set_fields["recent_trace.$.saved"] = True
                changed = True
            if shared and not existing.get("shared"):
                set_fields["recent_trace.$.shared"] = True
                changed = True

            if changed:
                before_doc = coll.find_one_and_update(
                    {
                        "user_id": user.pk,
                        "recent_trace": {
                            "$elemMatch": {
                                "story_hash": story_hash,
                                "ts": existing_ts,
                            }
                        },
                    },
                    {"$set": set_fields},
                    return_document=ReturnDocument.BEFORE,
                )
                if before_doc is None:
                    # Entry was concurrently evicted from the bounded recent_trace window; return
                    # a no-op instead of appending a duplicate read.
                    sig_fallback = continuous_signals(trace)
                    y_fallback = sig_fallback["y"][match_idx] if match_idx < len(sig_fallback["y"]) else 0.0
                    profile = MTimelessUserProfile.objects(
                        user_id=user.pk
                    ).first() or MTimelessUserProfile.get_or_create(user.pk)
                    return {
                        "code": 1,
                        "story_hash": story_hash,
                        "signal": round(y_fallback, 4),
                        "dwell_credit": dwell_credit(y_fallback),
                        "bounced": bool(existing.get("bounced")),
                        "profile": profile.to_client_dict(),
                    }
                before_trace = list(before_doc.get("recent_trace") or [])
                updated_idx = None
                for idx in range(len(before_trace) - 1, -1, -1):
                    if (
                        before_trace[idx].get("story_hash") == story_hash
                        and before_trace[idx].get("ts") == existing_ts
                    ):
                        updated_idx = idx
                        break
                if updated_idx is None:
                    updated_idx = match_idx
                    before_trace = trace
                sig_before = continuous_signals(before_trace)
                y_before = sig_before["y"][updated_idx] if updated_idx < len(sig_before["y"]) else 0.0
                credit_before = dwell_credit(y_before)

                after_trace = [dict(e) for e in before_trace]
                if saved:
                    after_trace[updated_idx]["saved"] = True
                if shared:
                    after_trace[updated_idx]["shared"] = True
                sig_after = continuous_signals(after_trace)
                y_after = sig_after["y"][updated_idx] if updated_idx < len(sig_after["y"]) else y_before
                credit_after = dwell_credit(y_after)

                delta_weight = _telemetry_taste_weight(y_after) - _telemetry_taste_weight(y_before)
                if delta_weight:
                    _atomic_update_taste_z(coll, user.pk, story.taste_z, delta_weight, now)
                credit_delta = round(credit_after - credit_before, 4)
                if credit_delta:
                    try:
                        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
                        dedupe_key = f"tl:telem:{user.pk}:{story_hash}"
                        raw_ts = r_stats.get(dedupe_key)
                        if isinstance(raw_ts, bytes):
                            raw_ts = raw_ts.decode("utf-8", errors="ignore")
                        if raw_ts == str(existing_ts):
                            MTimelessStory.objects(story_hash=story_hash).update_one(
                                inc__dwell_sum=credit_delta
                            )
                    except Exception:
                        pass
            else:
                sig_cur = continuous_signals(trace)
                y_after = sig_cur["y"][match_idx] if match_idx < len(sig_cur["y"]) else 0.0
                credit_after = dwell_credit(y_after)

            profile = MTimelessUserProfile.objects(
                user_id=user.pk
            ).first() or MTimelessUserProfile.get_or_create(user.pk)
            return {
                "code": 1,
                "story_hash": story_hash,
                "signal": round(y_after, 4),
                "dwell_credit": credit_after,
                "bounced": bool(existing.get("bounced")),
                "profile": profile.to_client_dict(),
            }

    outcome = (
        read_outcome(read_ms=read_ms or dwell_ms, depth=depth, words=story.word_count, vote=vote)
        if opened
        else {"bounced": False, "engaged": False, "reaction": None}
    )

    event = {
        "story_hash": story_hash,
        "dwell_ms": dwell_ms,
        "read_ms": read_ms,
        "depth": round(depth, 3),
        "rereads": rereads,
        "opened": opened,
        "bounced": bool(outcome.get("bounced")),
        "saved": saved,
        "shared": shared,
        "vote": vote,
        "topic_id": story.topic_id,
        "region_id": story.region_id,
        "cluster_id": story.cluster_id,
        "minutes": story.reading_minutes,
        "site": story.site_domain,
        "taste_z": story.taste_z,
        "ts": now_ts,
    }
    # apps/timeless/views.py: Update recent_trace and seen_hashes atomically (no full-document
    # save) so overlapping telemetry or feedback POSTs never clobber each other's writes.
    coll.update_one({"user_id": user.pk}, {"$pull": {"seen_hashes": story_hash}})
    updated_doc = coll.find_one_and_update(
        {"user_id": user.pk},
        {
            "$push": {
                "recent_trace": {"$each": [event], "$slice": -MAX_TRACE_LENGTH},
                "seen_hashes": {"$each": [story_hash], "$slice": -MAX_SEEN_HASHES},
            },
            "$set": {"updated_at": now},
        },
        return_document=ReturnDocument.AFTER,
    )

    sig = continuous_signals((updated_doc or {}).get("recent_trace") or [])
    y_last = sig["y"][-1] if sig["y"] else 0.0
    credit = dwell_credit(y_last)

    taste_weight = _telemetry_taste_weight(y_last)
    if taste_weight:
        _atomic_update_taste_z(coll, user.pk, story.taste_z, taste_weight, now)

    profile = MTimelessUserProfile.objects(user_id=user.pk).first() or MTimelessUserProfile.get_or_create(
        user.pk
    )

    # Count at most one global ranking observation per user per story per 24h so repeated
    # telemetry POSTs cannot skew FitTimelessValueModel for other readers.
    should_count_global = True
    try:
        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        dedupe_key = f"tl:telem:{user.pk}:{story_hash}"
        should_count_global = bool(r_stats.set(dedupe_key, str(now_ts), nx=True, ex=86400))
    except Exception:
        should_count_global = False

    if should_count_global:
        MTimelessStory.objects(story_hash=story_hash).update_one(
            inc__shown_count=1,
            inc__dwell_n=1,
            inc__dwell_sum=credit,
        )

    return {
        "code": 1,
        "story_hash": story_hash,
        "signal": round(y_last, 4),
        "dwell_credit": credit,
        "bounced": bool(outcome.get("bounced")),
        "profile": profile.to_client_dict(),
    }


@ajax_login_required
@json.json_view
def update_timeless_interests(request):
    """Toggle a boosted or muted topic/tag pill, add a custom interest, or clear all."""
    user = request.user
    if not user.profile.is_archive:
        return {
            "code": -1,
            "archive_required": True,
            "archive_feature": "timeless_personalized",
            "message": gettext("Topic steering and custom interests require Premium Archive."),
        }

    action = (request.POST.get("action") or "toggle").strip().lower()
    mode = (request.POST.get("mode") or "boost").strip().lower()
    label = _clean_label(request.POST.get("label") or "")

    MTimelessUserProfile.get_or_create(user.pk)
    now = datetime.datetime.utcnow()
    coll = MTimelessUserProfile._get_collection()

    if action == "clear":
        coll.update_one(
            {"user_id": user.pk},
            {
                "$set": {
                    "boosted_themes": [],
                    "muted_themes": [],
                    "custom_interests": [],
                    "interest_vectors": {},
                    "muted_vectors": {},
                    "updated_at": now,
                }
            },
        )
        profile = MTimelessUserProfile.objects(user_id=user.pk).first() or MTimelessUserProfile.get_or_create(
            user.pk
        )
        return {"code": 1, "profile": profile.to_client_dict()}

    if not label:
        return {"code": -1, "message": gettext("Label is required.")}

    key = label.lower()
    # apps/timeless/views.py: Hash dict keys before saving into MongoEngine DictField so
    # custom labels beginning with "$" (e.g. "$TSLA") or containing "." never fail validation.
    vec_key = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]

    def _remove_ci(items, target_lower):
        return [item for item in items if item.lower() != target_lower]

    def _pop_vec(vec_dict):
        vec_dict.pop(vec_key, None)
        vec_dict.pop(key, None)

    def _cas_match(doc, field_name):
        if field_name not in doc:
            return {"$exists": False}
        return doc[field_name]

    cached_embed = {"computed": False, "z": None}

    def _get_label_z():
        if not cached_embed["computed"]:
            cached_embed["z"] = embed_label_to_z(label)
            cached_embed["computed"] = True
        return cached_embed["z"]

    # apps/timeless/views.py: Use compare-and-swap retries on the interest lists so rapid
    # back-to-back pill toggles compose cleanly instead of overwriting each other.
    for _ in range(5):
        snap = (
            coll.find_one(
                {"user_id": user.pk},
                {
                    "boosted_themes": 1,
                    "muted_themes": 1,
                    "custom_interests": 1,
                    "interest_vectors": 1,
                    "muted_vectors": 1,
                },
            )
            or {}
        )
        boosted = list(snap.get("boosted_themes") or [])
        muted = list(snap.get("muted_themes") or [])
        custom = list(snap.get("custom_interests") or [])
        interest_vecs = dict(snap.get("interest_vectors") or {})
        muted_vecs = dict(snap.get("muted_vectors") or {})

        if mode == "mute":
            already_muted = any(item.lower() == key for item in muted)
            if action == "remove" or (action == "toggle" and already_muted):
                muted = _remove_ci(muted, key)
                _pop_vec(muted_vecs)
            else:
                boosted = _remove_ci(boosted, key)
                custom = _remove_ci(custom, key)
                _pop_vec(interest_vecs)
                if not already_muted and len(muted) < MAX_LABELS_PER_KIND:
                    muted.append(label)
                    z = _get_label_z()
                    if z:
                        muted_vecs[vec_key] = z
        elif mode == "custom":
            already_custom = any(item.lower() == key for item in custom)
            if action == "remove" or (action == "toggle" and already_custom):
                custom = _remove_ci(custom, key)
                _pop_vec(interest_vecs)
            else:
                muted = _remove_ci(muted, key)
                _pop_vec(muted_vecs)
                if not already_custom and len(custom) < MAX_LABELS_PER_KIND:
                    custom.append(label)
                    z = _get_label_z()
                    if z:
                        interest_vecs[vec_key] = z
        else:
            already_boosted = any(item.lower() == key for item in boosted)
            if action == "remove" or (action == "toggle" and already_boosted):
                boosted = _remove_ci(boosted, key)
                _pop_vec(interest_vecs)
            else:
                muted = _remove_ci(muted, key)
                _pop_vec(muted_vecs)
                if not already_boosted and len(boosted) < MAX_LABELS_PER_KIND:
                    boosted.append(label)
                    z = _get_label_z()
                    if z:
                        interest_vecs[vec_key] = z

        cas_filter = {
            "user_id": user.pk,
            "boosted_themes": _cas_match(snap, "boosted_themes"),
            "muted_themes": _cas_match(snap, "muted_themes"),
            "custom_interests": _cas_match(snap, "custom_interests"),
        }
        res = coll.update_one(
            cas_filter,
            {
                "$set": {
                    "boosted_themes": boosted,
                    "muted_themes": muted,
                    "custom_interests": custom,
                    "interest_vectors": interest_vecs,
                    "muted_vectors": muted_vecs,
                    "updated_at": now,
                }
            },
        )
        if res.matched_count:
            break
    else:
        logging.debug(
            f" ***> Timeless interest CAS exhausted after 5 retries for user={user.pk} label={label!r}"
        )
        profile = MTimelessUserProfile.objects(user_id=user.pk).first() or MTimelessUserProfile.get_or_create(
            user.pk
        )
        return {
            "code": -1,
            "profile": profile.to_client_dict(),
        }

    profile = MTimelessUserProfile.objects(user_id=user.pk).first() or MTimelessUserProfile.get_or_create(
        user.pk
    )

    return {"code": 1, "profile": profile.to_client_dict()}


@ajax_login_required
@json.json_view
def delete_timeless_search_history(request):
    """Soft-hide one search query or all recent searches from the signed-in user's dropdown."""
    if request.method != "POST":
        return {"code": -1, "message": gettext("POST required.")}

    user = request.user
    clear_all = is_true(request.POST.get("clear_all", False))
    query = clean_search_query(request.POST.get("query") or "")
    if not clear_all and not query:
        return {"code": -1, "message": gettext("Query or clear_all is required.")}

    MTimelessSearch.hide_for_user(user.pk, query=query, clear_all=clear_all)
    return {
        "code": 1,
        "recent_searches": MTimelessSearch.recent_for_user(user.pk),
    }
