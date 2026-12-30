import datetime
import re
import time
import zlib
from collections import defaultdict

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.utils.encoding import smart_str

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierTitle,
    ScopedClassifiers,
    compute_story_score,
)
from apps.briefing.models import (
    DEFAULT_SECTION_ORDER,
    DEFAULT_SECTIONS,
    GLOBAL_SECTION_KEYS,
)
from apps.reader.folders import resolve_folders
from apps.rss_feeds.models import MStory
from apps.team.accounts import site_accounts
from utils import log as logging

CLASSIFIER_WEIGHTS = {
    "title": 0.10,  # Title keyword matches — highest value
    "author": 0.08,  # Author matches
    "tag": 0.06,  # Tag/category matches
    "feed": 0.03,  # Site/publisher matches — lowest value
}


def select_briefing_stories(
    user_id,
    period_start,
    period_end,
    max_stories=20,
    story_sources="all",
    read_filter="unread",
    include_read=False,
    custom_section_prompts=None,
    active_sections=None,
    exclude_hashes=None,
    section_order=None,
    user=None,
):
    """
    Select the most important stories for a user's briefing and categorize them
    by reader value (why the user should read them).

    Scoring factors (weighted):
    1. Global trending read time + reader count (40%)
    2. Feed engagement via trending feed data (20%)
    3. User affinity via UserSubscription.feed_opens (20%)
    4. Story recency within the period (10%)
    5. Intelligence classifier scores (10%)

    Each story is categorized (priority order):
    - widely_covered: Story appears in 2+ feeds
    - follow_up: Unread story from a feed the user recently read
    - classifier_match: Matches user's positive intelligence classifiers
    - long_read: Has significant word count
    - top_stories: Fallback for remaining stories

    Args:
        story_sources: "all" (all feeds) or "folder:FolderName" (specific folder's feeds)
        read_filter: "unread" (all unread) or "focus" (trained-positive feeds only)
        include_read: If False, filter to unread stories only (with fallback)

    Team sites (scoring.py): the team sites the person sees are candidates like their own, read on the team owner's
    account (apps/team/accounts.py site_accounts), so a story the team has read is read, each site is titled with
    the team's name for it, and its stories are scored with the team's training, never anyone's global training.
    user is the User of user_id, as the briefing task has it; without it the account is read here.

    Returns list of dicts with keys:
        story_hash, score, is_read, category, content_word_count, classifier_matches
    """
    if user is None:
        user = User.objects.get(pk=user_id)
    accounts = site_accounts(user)
    user_subs = accounts.subscriptions(active=True, select_feed=True)
    if not user_subs:
        return []

    feed_ids = [sub.feed_id for sub in user_subs]
    feed_opens_map = {sub.feed_id: sub.feed_opens or 0 for sub in user_subs}
    feed_frequency_map = {
        sub.feed_id: sub.feed.average_stories_per_month or 0 for sub in user_subs if sub.feed
    }

    if story_sources and story_sources.startswith("folder:"):
        folder_name = story_sources[len("folder:") :]
        # scoring.py: the person's folders and the team's they see, the team looked up once with their sites.
        resolved_folders = resolve_folders(user)
        if resolved_folders.personal or resolved_folders.team:
            flat_folders = resolved_folders.flatten_folders()
            # scoring.py: Collect feeds from the folder AND all subfolders.
            # flatten_folders() keys use "Parent - Child" format for nested folders.
            # The frontend sends only the leaf folder name (e.g. "Child"), so we
            # must also match keys that end with " - folder_name" for nested folders.
            # Two-pass: first find matching keys, then include their subfolders.
            matching_keys = set()
            for key in flat_folders:
                if key == folder_name or key.endswith(" - " + folder_name):
                    matching_keys.add(key)
            folder_feed_ids = set()
            for key, fids in flat_folders.items():
                for match_key in matching_keys:
                    if key == match_key or key.startswith(match_key + " - "):
                        folder_feed_ids.update(fids)
                        break
            feed_ids = [fid for fid in feed_ids if fid in folder_feed_ids]
            logging.debug(
                " ---> Briefing scoring: folder '%s' mode, %s feeds (from %s total)"
                % (folder_name, len(feed_ids), len(user_subs))
            )
        else:
            logging.debug(
                " ---> Briefing scoring: no UserSubscriptionFolders for user %s, using all feeds" % user_id
            )

    if not feed_ids:
        return []

    if read_filter == "focus":
        positive_feed_ids = set(
            cf.feed_id for cf in MClassifierFeed.objects(user_id=user_id) if cf.feed_id and cf.score > 0
        )
        if accounts.through_owner:
            # scoring.py: the team's liking of a team site is the team owner's, and the person's own of it rests.
            positive_feed_ids = {
                feed_id for feed_id in positive_feed_ids if not accounts.is_team_site(feed_id)
            }
            positive_feed_ids.update(
                cf.feed_id
                for cf in MClassifierFeed.objects(
                    user_id=accounts.owner_id, feed_id__in=sorted(accounts.team_feed_ids)
                )
                if cf.score > 0
            )
        # scoring.py: Only narrow Focus when a liked site is active in the selected source.
        focused_feed_ids = [fid for fid in feed_ids if fid in positive_feed_ids]
        if focused_feed_ids:
            feed_ids = focused_feed_ids
            logging.debug(
                " ---> Briefing scoring: focus mode, %s feeds with positive classifiers" % len(feed_ids)
            )

    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    period_start_ts = time.mktime(period_start.timetuple())
    period_end_ts = time.mktime(period_end.timetuple())

    candidate_hashes = []
    pipe = r.pipeline()
    for feed_id in feed_ids:
        pipe.zrangebyscore("zF:%s" % feed_id, period_start_ts, period_end_ts)
    results = pipe.execute()

    feed_id_for_hash = {}
    for feed_id, hashes in zip(feed_ids, results):
        for h in hashes:
            story_hash = h.decode() if isinstance(h, bytes) else h
            candidate_hashes.append(story_hash)
            feed_id_for_hash[story_hash] = feed_id

    # scoring.py: Exclude stories that appeared in a previous briefing (e.g. earlier
    # same-day briefing for twice_daily users) so the user never sees the same story twice.
    if exclude_hashes:
        before = len(candidate_hashes)
        candidate_hashes = [h for h in candidate_hashes if h not in exclude_hashes]
        feed_id_for_hash = {h: fid for h, fid in feed_id_for_hash.items() if h not in exclude_hashes}
        if before != len(candidate_hashes):
            logging.debug(
                " ---> Briefing scoring: excluded %s stories from previous briefings"
                % (before - len(candidate_hashes))
            )

    if not candidate_hashes:
        return []

    logging.debug(
        " ---> Briefing scoring: %s candidate stories from %s feeds for user %s"
        % (len(candidate_hashes), len(feed_ids), user_id)
    )

    pipe_read = r.pipeline()
    for h in candidate_hashes:
        # scoring.py: a team site's story with the team's read state (apps/team/accounts.py read_user_id).
        pipe_read.sismember("RS:%s" % accounts.read_user_id(h), h)
    read_results = pipe_read.execute()
    read_status_map = {h: bool(is_read) for h, is_read in zip(candidate_hashes, read_results)}

    trending_time_map = _get_trending_scores(candidate_hashes, "sRTi")
    trending_count_map = _get_trending_scores(candidate_hashes, "sRTc")

    unique_feed_ids = list(set(feed_ids))
    feed_trending_map = _get_feed_trending_times(unique_feed_ids)

    max_trending_time = max(trending_time_map.values()) if trending_time_map else 1
    max_trending_count = max(trending_count_map.values()) if trending_count_map else 1
    # scoring.py: a team site's opens are every teammate's, counted on the team owner's subscription, so a team site is
    # weighed against the team's other sites and a site of the person's own against their own sites.
    max_feed_opens = {}
    for feed_id, opens in feed_opens_map.items():
        on_team = accounts.is_team_site(feed_id)
        max_feed_opens[on_team] = max(max_feed_opens.get(on_team, 0), opens)

    # scoring.py: Bucket classifiers by (scope, feed_id) once so the per-story
    # scoring loop only walks classifiers that apply to that story's feed.
    # Heavy users can have 100k+ classifiers and the naive per-story loop was
    # eating the entire 110s soft_time_limit (Sentry TASK-317).
    # classifier_feeds is matched by feed_id directly in apply_classifier_feeds,
    # so it doesn't go through the ScopedClassifiers path.
    classifier_feeds = list(MClassifierFeed.objects(user_id=user_id))
    classifier_authors = ScopedClassifiers(list(MClassifierAuthor.objects(user_id=user_id)))
    classifier_tags = ScopedClassifiers(list(MClassifierTag.objects(user_id=user_id)))
    classifier_titles = ScopedClassifiers(list(MClassifierTitle.objects(user_id=user_id)))
    team_classifiers = _team_classifiers(accounts, user_subs, set(feed_id_for_hash.values()))

    feed_title_map = {}
    for sub in user_subs:
        if sub.feed:
            feed_title_map[sub.feed_id] = sub.user_title or sub.feed.feed_title

    stories_by_hash = {}
    for batch_start in range(0, len(candidate_hashes), 100):
        batch = candidate_hashes[batch_start : batch_start + 100]
        for story in MStory.objects(story_hash__in=batch).order_by():
            stories_by_hash[story.story_hash] = story

    scored = []
    for story_hash in candidate_hashes:
        feed_id = feed_id_for_hash.get(story_hash, 0)

        # Trending score (40%): combine read time and reader count
        trending_time = trending_time_map.get(story_hash, 0)
        trending_count = trending_count_map.get(story_hash, 0)
        trending_norm = 0.0
        if max_trending_time > 0:
            trending_norm += 0.7 * (trending_time / max_trending_time)
        if max_trending_count > 0:
            trending_norm += 0.3 * (trending_count / max_trending_count)
        trending_score = trending_norm * 0.4

        # Feed engagement score (20%)
        feed_engagement_score = 0.0
        if feed_id:
            feed_trending = feed_trending_map.get(feed_id, 0)
            if feed_trending > 0 and max_trending_time > 0:
                feed_engagement_score = min(feed_trending / max_trending_time, 1.0) * 0.2

        # User affinity score (20%): based on feed_opens
        user_affinity = 0.0
        opens = feed_opens_map.get(feed_id, 0)
        most_opens = max_feed_opens.get(accounts.is_team_site(feed_id), 0)
        if most_opens > 0:
            user_affinity = (opens / most_opens) * 0.2

        # Recency score (10%): newer stories score higher
        recency_score = 0.0
        story = stories_by_hash.get(story_hash)
        if story and story.story_date:
            story_ts = time.mktime(story.story_date.timetuple())
            period_range = max(period_end_ts - period_start_ts, 1)
            recency_score = ((story_ts - period_start_ts) / period_range) * 0.1

        # Intelligence score (10%): user's trained classifiers, weighted by match type
        intelligence_score = 0.0
        classifier_matches = []
        raw_score = 0
        if story:
            story_dict = {
                "story_feed_id": story.story_feed_id,
                "story_authors": story.story_author_name or "",
                "story_tags": story.story_tags or [],
                "story_title": story.story_title or "",
            }
            # scoring.py: a team site's story is scored with the team's training alone.
            if team_classifiers and accounts.is_team_site(story.story_feed_id):
                scoring_titles, scoring_authors, scoring_tags, scoring_feeds = team_classifiers
            else:
                scoring_titles, scoring_authors, scoring_tags, scoring_feeds = (
                    classifier_titles,
                    classifier_authors,
                    classifier_tags,
                    classifier_feeds,
                )
            raw_score = compute_story_score(
                story_dict,
                scoring_titles,
                scoring_authors,
                scoring_tags,
                scoring_feeds,
            )
            if raw_score > 0:
                classifier_matches = _get_classifier_matches(
                    story,
                    scoring_feeds,
                    scoring_authors,
                    scoring_tags,
                    scoring_titles,
                    feed_title_map,
                )
                if classifier_matches:
                    intelligence_score = max(
                        CLASSIFIER_WEIGHTS.get(m.split(":")[0], 0.03) for m in classifier_matches
                    )
                else:
                    intelligence_score = 0.03
            elif raw_score < 0:
                intelligence_score = -0.1

        total_score = (
            trending_score + feed_engagement_score + user_affinity + recency_score + intelligence_score
        )

        # Infrequent feed boost: stories from feeds publishing ≤30/month get up to 2x score.
        # Smooth linear scale: 2x at 0 stories/month, decaying to 1x at 30/month.
        avg_stories = feed_frequency_map.get(feed_id, 0)
        if avg_stories <= 30:
            infrequent_boost = 2.0 - (avg_stories / 30.0)
        else:
            infrequent_boost = 1.0
        total_score *= infrequent_boost

        scored.append(
            {
                "story_hash": story_hash,
                "score": total_score,
                "is_read": read_status_map.get(story_hash, False),
                "trending_norm": trending_norm,
                "infrequent_boost": infrequent_boost,
                "classifier_matches": classifier_matches,
                "raw_classifier_score": raw_score,
                "feed_id": feed_id,
            }
        )

    scored.sort(key=lambda x: x["score"], reverse=True)

    # scoring.py: Hard-exclude super-disliked stories (raw classifier score <= -2)
    # regardless of trending or affinity signals — matches river/feed behavior where
    # a super-downvote hides the story. Regular dislikes (-1) only soft-penalize via
    # intelligence_score so a strongly-trending story can still surface.
    scored = [s for s in scored if s["raw_classifier_score"] > -2 and s["score"] >= 0]

    unread_scored = [s for s in scored if not s["is_read"]]
    if not include_read and len(unread_scored) >= 3:
        scored = unread_scored
    elif not include_read:
        # Fallback: not enough unread stories, include read stories too
        logging.debug(
            " ---> Briefing scoring: only %s unread stories for user %s, including read stories"
            % (len(unread_scored), user_id)
        )

    max_per_feed = 3
    feed_counts = {}
    diverse_scored = []
    for s in scored:
        fid = s["feed_id"]
        if feed_counts.get(fid, 0) >= max_per_feed:
            continue
        feed_counts[fid] = feed_counts.get(fid, 0) + 1
        diverse_scored.append(s)
    scored = diverse_scored

    top_candidates = scored[: max_stories * 3]

    read_feeds_with_dates = {}
    for s in scored:
        if s["is_read"]:
            story = stories_by_hash.get(s["story_hash"])
            if story and story.story_date:
                read_feeds_with_dates.setdefault(s["feed_id"], []).append(story.story_date)

    # scoring.py: Detect clustered stories across feeds by normalized title
    user_feed_id_set = set(feed_ids)
    clustered = _find_clustered_stories(top_candidates, stories_by_hash, user_feed_id_set)

    enriched = []
    for s in top_candidates:
        story = stories_by_hash.get(s["story_hash"])
        word_count = _estimate_word_count(story) if story else 0

        # Categorize by priority: widely_covered > infrequent > follow_up > classifier_match > long_read > top_stories
        category = "top_stories"

        cluster_category = clustered.get(s["story_hash"])
        if cluster_category:
            category = cluster_category
        elif feed_frequency_map.get(s["feed_id"], 999) <= 30:
            category = "infrequent"
        elif not s["is_read"] and s["feed_id"] in read_feeds_with_dates:
            read_dates = read_feeds_with_dates[s["feed_id"]]
            if story and story.story_date and any(story.story_date > rd for rd in read_dates if rd):
                category = "follow_up"

        if category == "top_stories" and s["classifier_matches"]:
            category = "classifier_match"

        if category == "top_stories" and word_count >= 800:
            category = "long_read"

        enriched.append(
            {
                "story_hash": s["story_hash"],
                "score": s["score"],
                "is_read": s["is_read"],
                "category": category,
                "content_word_count": word_count,
                "classifier_matches": s["classifier_matches"],
            }
        )

    # scoring.py: Weighted section-priority allocation — higher-ranked sections
    # get proportionally more stories instead of a flat global top-N cutoff.
    by_section = defaultdict(list)
    for s in enriched:
        by_section[s["category"]].append(s)

    order = section_order or DEFAULT_SECTION_ORDER
    effective_sections = active_sections or DEFAULT_SECTIONS
    active = [s for s in order if by_section.get(s) and effective_sections.get(s, True)]

    n = len(active)
    if n == 0:
        result = []
    else:
        weights = [n - i for i in range(n)]  # [n, n-1, ..., 1]
        total_weight = sum(weights)
        result = []
        budget_left = max_stories
        for i, section in enumerate(active):
            if budget_left <= 0:
                break
            if i == n - 1:
                alloc = budget_left  # Last section gets remainder
            else:
                alloc = max(1, round(max_stories * weights[i] / total_weight))
            alloc = min(alloc, budget_left, len(by_section[section]))
            result.extend(by_section[section][:alloc])
            budget_left -= alloc

    # scoring.py: Reserve slots for stories matching custom section prompts.
    # Use Elasticsearch exact phrase search across title AND content, falling
    # back to substring matching on titles if ES is unavailable or user is not indexed.
    if custom_section_prompts and active_sections:
        selected_hashes = {s["story_hash"] for s in result}
        all_enriched_by_hash = {s["story_hash"]: s for s in enriched}

        es_available = False
        try:
            from apps.search.models import MUserSearch

            user_search = MUserSearch.get_user(user_id, create=False)
            es_available = user_search and user_search.subscriptions_indexed
        except Exception:
            pass

        for i, prompt in enumerate(custom_section_prompts):
            custom_key = "custom_%d" % (i + 1)
            if not active_sections.get(custom_key, False) or not prompt:
                continue

            matched_hashes = []

            if es_available:
                try:
                    from apps.search.models import SearchStory

                    es_hashes = SearchStory.query_briefing_custom(
                        feed_ids, prompt, period_start, period_end, limit=10
                    )
                    matched_hashes = [h for h in es_hashes if h in all_enriched_by_hash]
                    logging.debug(
                        " ---> Briefing scoring: %s ES phrase search '%s' found %s matches (%s in candidates)"
                        % (custom_key, prompt, len(es_hashes), len(matched_hashes))
                    )
                except Exception as e:
                    logging.debug(
                        " ---> Briefing scoring: %s ES search failed, falling back to keyword: %s"
                        % (custom_key, e)
                    )
                    matched_hashes = []

            # Fallback: substring matching on titles if ES unavailable or returned nothing
            if not matched_hashes:
                keywords = [w.lower() for w in prompt.split() if len(w) >= 3]
                if keywords:
                    for s in enriched:
                        story = stories_by_hash.get(s["story_hash"])
                        if not story or not story.story_title:
                            continue
                        title_lower = story.story_title.lower()
                        if all(kw in title_lower for kw in keywords):
                            matched_hashes.append(s["story_hash"])
                    logging.debug(
                        " ---> Briefing scoring: %s keyword fallback '%s' found %s matches"
                        % (custom_key, prompt, len(matched_hashes))
                    )

            reserved = 0
            for story_hash in matched_hashes:
                if reserved >= 2:
                    break
                if story_hash in selected_hashes:
                    for s in result:
                        if s["story_hash"] == story_hash:
                            s["category"] = custom_key
                            reserved += 1
                            break
                else:
                    s = all_enriched_by_hash[story_hash]
                    s["category"] = custom_key
                    result.append(s)
                    selected_hashes.add(story_hash)
                    reserved += 1

            if reserved > 0:
                logging.debug(
                    " ---> Briefing scoring: reserved %s stories for %s (%s)" % (reserved, custom_key, prompt)
                )
            else:
                logging.debug(" ---> Briefing scoring: no stories matched %s (%s)" % (custom_key, prompt))

    return result


def fetch_stories_by_hash(story_hashes):
    """Batch-fetch MStory documents by hash, falling back to MTimelessStory projections.

    apps/briefing/scoring.py: Shared by global selection, summary generation, icon embedding,
    and briefing views so Timeless-only essays are resolved consistently across the pipeline.
    """
    if not story_hashes:
        return {}
    stories_by_hash = {
        story.story_hash: story for story in MStory.objects(story_hash__in=story_hashes).order_by()
    }
    missing_hashes = [h for h in story_hashes if h not in stories_by_hash]
    if missing_hashes:
        from apps.timeless.models import MTimelessStory

        for ts in MTimelessStory.objects(story_hash__in=missing_hashes, is_active=True):
            stories_by_hash[ts.story_hash] = ts.as_mstory()
    return stories_by_hash


def select_global_section_stories(
    user_id,
    active_sections=None,
    exclude_hashes=None,
    stories_per_section=3,
    section_order=None,
    user=None,
):
    """
    Select stories for the global briefing sections — the site-wide curated rivers
    (Widely Read, Long Reads, Good Reads, Global Shared Stories) — as opposed to
    the personal sections scored from the user's own subscriptions.

    These stories are additive: they do not count against the user's story_count
    budget. Each enabled global section contributes up to stories_per_section
    unread stories, deduped against exclude_hashes (previous briefings and this
    briefing's personal picks) and against the other global sections, with
    dedupe priority following the user's section order.

    A story of a team site the person sees is read as the team has read it (apps/team/accounts.py read_user_id);
    user is the User of user_id, as the briefing task has it, and without it every story is read with the person's
    own read state.

    Returns a list of dicts shaped like select_briefing_stories results:
        story_hash, score, is_read, category, content_word_count, classifier_matches
    """
    # scoring.py: Import here — rtrending imports this module's _estimate_word_count
    # inside a method, so a top-level import would be a circular-import hazard.
    from apps.social.rglobal import RGlobalSharedStory
    from apps.statistics.rtrending import RTrendingStory
    from apps.timeless.models import MTimelessStory

    fetchers = {
        "widely_read": RTrendingStory.get_well_read_story_hashes,
        "long_reads": RTrendingStory.get_long_read_story_hashes,
        "good_reads": RTrendingStory.get_good_read_story_hashes,
        "timeless_reads": MTimelessStory.get_briefing_story_hashes,
        "global_shared": RGlobalSharedStory.get_story_hashes,
    }

    effective_sections = active_sections or DEFAULT_SECTIONS
    order = section_order or DEFAULT_SECTION_ORDER
    ordered_keys = [k for k in order if k in GLOBAL_SECTION_KEYS]
    ordered_keys += [k for k in GLOBAL_SECTION_KEYS if k not in ordered_keys]

    read_user_id = site_accounts(user).read_user_id if user is not None else None
    seen_hashes = set(exclude_hashes or [])
    selected = []
    for section_key in ordered_keys:
        if not effective_sections.get(section_key, True):
            continue
        fetcher = fetchers.get(section_key)
        if not fetcher:
            continue

        # scoring.py: Overfetch so dedupe against previous briefings and the other
        # global sections still leaves enough stories to fill the section.
        try:
            story_hashes = fetcher(
                offset=0,
                limit=stories_per_section * 4,
                order="newest",
                read_filter="unread",
                user_id=user_id,
                read_user_id=read_user_id,
            )
        except redis.RedisError as e:
            logging.debug(" ---> Briefing scoring: global section %s fetch failed: %s" % (section_key, e))
            continue

        picked = 0
        for story_hash in story_hashes:
            if picked >= stories_per_section:
                break
            if story_hash in seen_hashes:
                continue
            seen_hashes.add(story_hash)
            selected.append({"story_hash": story_hash, "category": section_key})
            picked += 1

    if not selected:
        return []

    # scoring.py: Batch-fetch the selected stories once for word counts, and drop
    # any hash whose story has been purged from Mongo since the Redis list was built.
    selected_hashes = [s["story_hash"] for s in selected]
    stories_by_hash = fetch_stories_by_hash(selected_hashes)

    results = []
    for s in selected:
        story = stories_by_hash.get(s["story_hash"])
        if not story:
            continue
        results.append(
            {
                "story_hash": s["story_hash"],
                "score": 0.0,
                "is_read": False,
                "category": s["category"],
                "content_word_count": _estimate_word_count(story),
                "classifier_matches": [],
            }
        )

    logging.debug(
        " ---> Briefing scoring: %s global section stories for user %s (%s)"
        % (
            len(results),
            user_id,
            ", ".join(sorted({s["category"] for s in results})) or "none",
        )
    )

    return results


def _team_classifiers(accounts, user_subs, candidate_feed_ids):
    """(titles, authors, tags, feeds) of the team's training, for scoring the stories of the team sites among the
    candidates: the training on the team owner's account of those sites and of the team folders that hold them, never
    the owner's global training or own folders (apps/analyzer/models.py ClassifierContext). None when no candidate is
    on a team site, which is always so for an account on no team."""
    team_sites = [feed_id for feed_id in candidate_feed_ids if accounts.is_team_site(feed_id)]
    if not team_sites:
        return None
    trained = [sub.feed_id for sub in user_subs if sub.is_trained and accounts.is_team_site(sub.feed_id)]
    team = accounts.classifier_contexts(trained, team_sites).team
    return (
        ScopedClassifiers(team.titles, folder_feed_ids=team.folder_feed_ids),
        ScopedClassifiers(team.authors, folder_feed_ids=team.folder_feed_ids),
        ScopedClassifiers(team.tags, folder_feed_ids=team.folder_feed_ids),
        team.feeds,
    )


def _find_clustered_stories(candidates, stories_by_hash, user_feed_ids=None):
    """Find stories in pre-computed clusters and categorize as widely_covered.

    Checks pre-computed clusters in Redis. A story qualifies as widely_covered
    if its cluster has 2+ unique feeds that the user subscribes to. Only uses
    pre-computed Redis clusters — no title-based fallback, which would create
    a mismatch with inject_widely_covered_clusters.
    """
    from apps.clustering.models import get_cluster_for_story, get_cluster_members

    categorized = {}
    # Convert to strings for comparison with feed IDs extracted from story hashes
    user_feed_id_strs = {str(fid) for fid in user_feed_ids} if user_feed_ids else set()

    # Check pre-computed clusters — count user-subscribed feeds in each cluster
    candidate_hashes = {s["story_hash"] for s in candidates}
    checked_clusters = set()
    for s in candidates:
        cluster_id = get_cluster_for_story(s["story_hash"])
        if not cluster_id or cluster_id in checked_clusters:
            continue
        checked_clusters.add(cluster_id)

        all_members = get_cluster_members(cluster_id)
        if len(all_members) < 2:
            continue

        # scoring.py: Count unique feed IDs from cluster members that the user
        # subscribes to. Only mark as widely_covered if 2+ user feeds cover it.
        user_cluster_feed_ids = set()
        for member_hash in all_members:
            feed_id_str = member_hash.split(":")[0] if ":" in member_hash else None
            if feed_id_str and (not user_feed_id_strs or feed_id_str in user_feed_id_strs):
                user_cluster_feed_ids.add(feed_id_str)

        if len(user_cluster_feed_ids) >= 2:
            # scoring.py: Only mark ONE candidate per cluster as widely_covered.
            # candidates is score-ordered, so the current candidate (s) is the
            # highest-scored one in this cluster. checked_clusters prevents
            # re-processing, so other candidates in the same cluster fall through
            # to their normal category (infrequent, top_stories, etc.).
            categorized[s["story_hash"]] = "widely_covered"

    return categorized


def _get_classifier_matches(
    story, classifier_feeds, classifier_authors, classifier_tags, classifier_titles, feed_title_map
):
    """Identify which classifiers matched positively for a story."""
    matches = []
    for cf in classifier_feeds:
        if cf.feed_id == story.story_feed_id and cf.score > 0:
            feed_title = feed_title_map.get(cf.feed_id, "")
            if feed_title:
                matches.append("feed:%s" % feed_title)
    # scoring.py: Use the per-feed bucket so this loop matches the O(k) shape
    # of the score computation above. Classifier lists are ScopedClassifiers
    # constructed in select_briefing_stories.
    for ca in classifier_authors.for_feed(story.story_feed_id):
        if ca.author and ca.score > 0 and story.story_author_name and ca.author in story.story_author_name:
            matches.append("author:%s" % ca.author)
    for ct in classifier_tags.for_feed(story.story_feed_id):
        if ct.tag and ct.score > 0 and ct.tag in (story.story_tags or []):
            matches.append("tag:%s" % ct.tag)
    for cti in classifier_titles.for_feed(story.story_feed_id):
        if cti.title and cti.score > 0 and cti.title.lower() in (story.story_title or "").lower():
            matches.append("title:%s" % cti.title)
    return matches


def _estimate_word_count(story):
    """Estimate word count from story content for long-read detection."""
    content = story.story_content
    if not content and story.story_content_z:
        try:
            content = smart_str(zlib.decompress(story.story_content_z))
        except Exception:
            return 0
    if not content:
        return 0
    text = re.sub(r"<[^>]+>", " ", content)
    return len(text.split())


def _get_trending_scores(keys, key_prefix):
    """Batch-fetch trending scores from a Redis sorted set by key prefix."""
    r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    today = datetime.date.today().strftime("%Y-%m-%d")
    key = "%s:%s" % (key_prefix, today)

    pipe = r.pipeline()
    for h in keys:
        pipe.zscore(key, h)
    values = pipe.execute()

    result = {}
    for h, val in zip(keys, values):
        if val:
            try:
                result[h] = int(val)
            except (ValueError, TypeError):
                pass
    return result


def _get_feed_trending_times(feed_ids):
    """Batch-fetch trending read times for a list of feed IDs."""
    r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    today = datetime.date.today().strftime("%Y-%m-%d")
    key = "fRT:%s" % today

    pipe = r.pipeline()
    for fid in feed_ids:
        pipe.zscore(key, str(fid))
    values = pipe.execute()

    result = {}
    for fid, val in zip(feed_ids, values):
        if val:
            try:
                result[fid] = int(val)
            except (ValueError, TypeError):
                pass
    return result
