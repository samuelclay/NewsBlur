"""Unified Team Archive Search, Shared Saved Searches, and Company/Person/Topic Entity Tracking
(Step 22: Search and AI, Section 16).

Decisions locked in with Sam:
- One search across everything the team has ever received (stories across all visible team folders + team
  transcripts), strictly respecting per-folder visibility and NEVER reading personal private subscriptions.
- Shared Saved Searches (`TeamSavedSearch`): any active teammate can create, pin, run, or remove saved searches.
- Dedicated Entity Tracker (`TeamEntityTracker`): follow companies, people, or topics with optional aliases
  (e.g., `["AAPL", "Apple Inc"]`) across all visible team feeds with live matches and counts."""

import datetime
import html as html_mod
import re

from bs4 import BeautifulSoup
from django.db import transaction

from apps.rss_feeds.models import Feed, MStory
from apps.search.models import SearchStory
from apps.team.folders import TeamFolderTree, sees, visible_team_site_ids
from apps.team.media_sources import search_team_transcripts
from apps.team.models import Team, TeamActivity, TeamEntityTracker, TeamFeed, TeamFolder, TeamSavedSearch

MAX_SAVED_SEARCHES = 100
MAX_ENTITY_TRACKERS = 100
MAX_ALIASES_PER_ENTITY = 20
MAX_SCAN_STORIES = 600
ES_FEED_BATCH_SIZE = 2000


def _folder_visible(tree, folder_id, user_id):
    if folder_id is None:
        return True
    return folder_id in tree.folders and sees(tree.effective_audience(folder_id), user_id)


def _plain_snippet(raw_html, terms=(), max_chars=240):
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "lxml").get_text(" ", strip=True) if "<" in raw_html else raw_html
    text = " ".join(text.split())
    if terms:
        low = text.lower()
        for t in terms:
            idx = low.find(t.lower())
            if idx >= 0:
                start = max(0, idx - 70)
                end = min(len(text), idx + len(t) + 150)
                prefix = "…" if start > 0 else ""
                suffix = "…" if end < len(text) else ""
                return prefix + text[start:end].strip() + suffix
    if len(text) > max_chars:
        return text[: max_chars - 1].rstrip() + "…"
    return text


def _scoped_feed_ids(member, folder_id=None):
    visible = set(visible_team_site_ids(member.user))
    if not visible:
        return set(), None
    if folder_id in (None, ""):
        return visible, None
    try:
        fid = int(folder_id)
    except (TypeError, ValueError):
        return None, "not_found"
    tree = TeamFolderTree(member.team)
    if fid not in tree.folders or not sees(tree.effective_audience(fid), member.user_id):
        return None, "not_found"
    subtree = set(tree.subtree(fid))
    folder_feeds = set(
        TeamFeed.objects.filter(team_id=member.team_id, team_folder_id__in=subtree).values_list(
            "feed_id", flat=True
        )
    )
    return visible & folder_feeds, None


def _format_story_hit(st, feeds, terms):
    title = html_mod.unescape(st.story_title or "").strip()
    author = (getattr(st, "story_author_name", "") or "").strip()
    raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
    body_plain = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
    feed = feeds.get(st.story_feed_id)
    return {
        "story_hash": st.story_hash,
        "feed_id": st.story_feed_id,
        "feed_title": (feed.feed_title if feed else "") or "Feed",
        "title": title or "Untitled story",
        "permalink": st.story_permalink or "",
        "author": author,
        "snippet": _plain_snippet(body_plain, terms=terms),
        "published_at": int(st.story_date.timestamp()) if st.story_date else None,
    }


def _search_es_story_hashes(feed_ids, query, limit):
    """Query Elasticsearch (`SearchStory`) filtered to `feed_ids`.
    Returns matching story_hash strings, or None when Elasticsearch is unavailable."""
    hashes = []
    seen = set()
    try:
        for start in range(0, len(feed_ids), ES_FEED_BATCH_SIZE):
            batch = feed_ids[start : start + ES_FEED_BATCH_SIZE]
            batch_hashes = SearchStory.query(
                feed_ids=batch,
                query=query,
                order="newest",
                offset=0,
                limit=limit,
            )
            for sh in batch_hashes or ():
                if sh not in seen:
                    seen.add(sh)
                    hashes.append(sh)
        if not hashes and not SearchStory.ES().ping():
            return None
    except Exception:
        return None
    return hashes


def _scan_recent_mongo_stories(feed_ids, terms, feeds, since=None, limit=40):
    """Bounded recent Mongo fallback used only for unindexed feeds or when Elasticsearch is unavailable."""
    qs = MStory.objects(story_feed_id__in=feed_ids)
    if since is not None:
        qs = qs.filter(story_date__gte=since)
    rows = list(qs.order_by("-story_date")[:MAX_SCAN_STORIES])
    out = []
    for st in rows:
        title = html_mod.unescape(st.story_title or "").strip()
        author = (getattr(st, "story_author_name", "") or "").strip()
        raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
        body_plain = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
        hay = ("%s %s %s" % (title, author, body_plain)).lower()
        if all(t in hay for t in terms):
            feed = feeds.get(st.story_feed_id)
            out.append(
                {
                    "story_hash": st.story_hash,
                    "feed_id": st.story_feed_id,
                    "feed_title": (feed.feed_title if feed else "") or "Feed",
                    "title": title or "Untitled story",
                    "permalink": st.story_permalink or "",
                    "author": author,
                    "snippet": _plain_snippet(body_plain, terms=terms),
                    "published_at": int(st.story_date.timestamp()) if st.story_date else None,
                }
            )
            if len(out) >= limit:
                break
    return out


def search_team_archive(member, query, folder_id=None, days=None, include_transcripts=True, limit=40):
    """Unified search across all stories the team has ever received in folders visible to `member`,
    plus optional team podcast/video transcripts. Queries Elasticsearch (`SearchStory`) for indexed
    team feeds and falls back to a bounded recent Mongo scan only when feeds are unindexed or ES
    is unavailable."""
    q_clean = " ".join((query or "").split())
    if not q_clean:
        return {
            "query": "",
            "stories": [],
            "transcripts": [],
            "total_stories": 0,
            "total_transcripts": 0,
            "partial_recent_only": False,
            "search_scope": "archive",
        }, None

    feed_ids, err = _scoped_feed_ids(member, folder_id=folder_id)
    if err:
        return None, err

    max_n = max(1, min(100, int(limit or 40)))
    since = None
    if days not in (None, ""):
        try:
            days_int = max(1, min(3650, int(days)))
            since = datetime.datetime.utcnow() - datetime.timedelta(days=days_int)
        except (TypeError, ValueError):
            since = None

    stories_out = []
    partial_recent_only = False
    search_scope = "archive"

    if feed_ids:
        terms = [t.lower() for t in re.findall(r'"([^"]+)"|(\S+)', q_clean) for t in t if t][:8]
        feeds = {
            f.pk: f
            for f in Feed.objects.filter(pk__in=list(feed_ids)).only("pk", "feed_title", "search_indexed")
        }
        indexed_feed_ids = sorted(fid for fid in feed_ids if feeds.get(fid) and feeds[fid].search_indexed)
        indexed_set = set(indexed_feed_ids)
        unindexed_feed_ids = sorted(fid for fid in feed_ids if fid not in indexed_set)

        stories_by_hash = {}
        mongo_fallback_feeds = list(unindexed_feed_ids)

        if indexed_feed_ids:
            es_limit = min(max_n * 2, 200)
            es_hashes = _search_es_story_hashes(indexed_feed_ids, q_clean, limit=es_limit)
            if es_hashes is None:
                mongo_fallback_feeds = sorted(feed_ids)
                partial_recent_only = True
                search_scope = "recent_only"
            else:
                if es_hashes:
                    es_qs = MStory.objects(story_hash__in=es_hashes, story_feed_id__in=indexed_feed_ids)
                    if since is not None:
                        es_qs = es_qs.filter(story_date__gte=since)
                    for st in es_qs.order_by("-story_date")[:max_n]:
                        stories_by_hash[st.story_hash] = _format_story_hit(st, feeds, terms)
                if unindexed_feed_ids:
                    partial_recent_only = True
                    search_scope = "recent_only"
        else:
            partial_recent_only = True
            search_scope = "recent_only"

        if mongo_fallback_feeds:
            for item in _scan_recent_mongo_stories(
                mongo_fallback_feeds, terms, feeds, since=since, limit=max_n
            ):
                stories_by_hash.setdefault(item["story_hash"], item)

        stories_out = sorted(
            stories_by_hash.values(),
            key=lambda s: s.get("published_at") or 0,
            reverse=True,
        )[:max_n]

    transcripts_out = (
        search_team_transcripts(member, query=q_clean, folder_id=folder_id, limit=min(20, max_n))
        if include_transcripts
        else []
    )

    return {
        "query": q_clean,
        "folder_id": int(folder_id) if str(folder_id or "").isdigit() else None,
        "stories": stories_out,
        "transcripts": transcripts_out,
        "total_stories": len(stories_out),
        "total_transcripts": len(transcripts_out),
        "partial_recent_only": partial_recent_only,
        "search_scope": search_scope,
    }, None


# ---------------------------------------------------------------------------
# Shared Saved Searches
# ---------------------------------------------------------------------------


def serialize_saved_search(row, tree=None):
    folder_title = None
    if row.team_folder_id and tree and row.team_folder_id in tree.folders:
        path = tree.path(row.team_folder_id)
        folder_title = path[-1] if path else None
    return {
        "id": row.pk,
        "name": row.name,
        "query": row.query,
        "folder_id": row.team_folder_id,
        "folder_title": folder_title,
        "include_transcripts": bool(row.include_transcripts),
        "pinned": bool(row.pinned),
        "created_by": row.created_by.username if row.created_by else None,
        "created_at": int(row.created_date.timestamp()) if row.created_date else None,
    }


def list_saved_searches(member):
    tree = TeamFolderTree(member.team)
    visible_fids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}
    rows = (
        TeamSavedSearch.objects.filter(team_id=member.team_id)
        .select_related("created_by")
        .order_by("-pinned", "name")
    )
    out = []
    for r in rows:
        if r.team_folder_id is not None and r.team_folder_id not in visible_fids:
            continue
        out.append(serialize_saved_search(r, tree=tree))
    return out


def save_saved_search(member, payload, search_id=None):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = " ".join((payload.get("name") or "").split())[:120]
    query = " ".join((payload.get("query") or "").split())[:300]
    if not name or not query:
        return None, "invalid_saved_search"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        raw_fid = payload.get("folder_id")
        team_folder = None
        if raw_fid not in (None, ""):
            try:
                fid = int(raw_fid)
            except (TypeError, ValueError):
                return None, "not_found"
            if fid not in tree.folders or not sees(tree.effective_audience(fid), member.user_id):
                return None, "not_found"
            team_folder = TeamFolder.objects.filter(team_id=team.pk, pk=fid).first()

        if search_id:
            row = TeamSavedSearch.objects.filter(team_id=team.pk, pk=search_id).first()
            if not row or not _folder_visible(tree, row.team_folder_id, member.user_id):
                return None, "not_found"
            action = "saved_search_changed"
        else:
            if TeamSavedSearch.objects.filter(team_id=team.pk).count() >= MAX_SAVED_SEARCHES:
                return None, "too_many_saved_searches"
            row = TeamSavedSearch(team=team, created_by=member.user)
            action = "saved_search_created"

        row.name = name
        row.query = query
        row.team_folder = team_folder
        row.include_transcripts = bool(payload.get("include_transcripts", True))
        row.pinned = bool(payload.get("pinned", False))
        row.updated_by = member.user
        row.save()

        TeamActivity.log(team, member.user, action, search_id=row.pk, name=row.name, query=row.query)
    return serialize_saved_search(row, tree=tree), None


def delete_saved_search(member, search_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        row = TeamSavedSearch.objects.filter(team_id=team.pk, pk=search_id).first()
        if not row:
            return "not_found"
        if row.team_folder_id is not None and not _folder_visible(
            TeamFolderTree(team), row.team_folder_id, member.user_id
        ):
            return "not_found"
        name = row.name
        row.delete()
        TeamActivity.log(team, member.user, "saved_search_deleted", search_id=search_id, name=name)
    return None


# ---------------------------------------------------------------------------
# Company, Person & Topic Entity Trackers
# ---------------------------------------------------------------------------


def _parse_aliases(raw_aliases):
    if isinstance(raw_aliases, str):
        parts = [p.strip() for p in re.split(r"[,;\n]+", raw_aliases) if p.strip()]
    else:
        parts = [str(p).strip() for p in (raw_aliases or ()) if str(p).strip()]
    out = []
    seen = set()
    for p in parts:
        clean = " ".join(p.split())[:80]
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
        if len(out) >= MAX_ALIASES_PER_ENTITY:
            break
    return out


def _compile_entity_regex(tracker):
    terms = [tracker.name] + list(tracker.aliases or [])
    patterns = []
    for t in terms:
        clean = (t or "").strip()
        if not clean:
            continue
        escaped = re.escape(clean)
        patterns.append(r"(?<!\w)%s(?!\w)" % escaped)
    if not patterns:
        return None
    return re.compile("|".join(patterns), re.IGNORECASE)


def serialize_entity_tracker(row, tree=None, match_count=None):
    folder_title = None
    if row.team_folder_id and tree and row.team_folder_id in tree.folders:
        path = tree.path(row.team_folder_id)
        folder_title = path[-1] if path else None
    data = {
        "id": row.pk,
        "name": row.name,
        "kind": row.kind,
        "aliases": list(row.aliases or []),
        "notes": row.notes or "",
        "folder_id": row.team_folder_id,
        "folder_title": folder_title,
        "enabled": bool(row.enabled),
        "created_by": row.created_by.username if row.created_by else None,
        "created_at": int(row.created_date.timestamp()) if row.created_date else None,
    }
    if match_count is not None:
        data["recent_matches"] = match_count
    return data


def list_entity_trackers(member, kind="", include_counts=True):
    tree = TeamFolderTree(member.team)
    visible_fids = {fid for fid in tree.folders if sees(tree.effective_audience(fid), member.user_id)}
    qs = (
        TeamEntityTracker.objects.filter(team_id=member.team_id).select_related("created_by").order_by("name")
    )
    if kind in dict(TeamEntityTracker.KIND_CHOICES):
        qs = qs.filter(kind=kind)
    trackers = [r for r in qs if r.team_folder_id is None or r.team_folder_id in visible_fids]

    counts = {}
    if include_counts and trackers:
        visible_feeds = set(visible_team_site_ids(member.user))
        if visible_feeds:
            since = datetime.datetime.utcnow() - datetime.timedelta(days=7)
            recent_stories = list(
                MStory.objects(story_feed_id__in=list(visible_feeds), story_date__gte=since)
                .only("story_feed_id", "story_title", "story_content", "story_content_z")
                .order_by("-story_date")[:300]
            )
            folder_feed_cache = {}
            for st in recent_stories:
                title = html_mod.unescape(st.story_title or "")
                raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
                text = "%s %s" % (
                    title,
                    BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw,
                )
                for tr in trackers:
                    if tr.team_folder_id:
                        fset = folder_feed_cache.get(tr.team_folder_id)
                        if fset is None:
                            sub = set(tree.subtree(tr.team_folder_id))
                            fset = set(
                                TeamFeed.objects.filter(
                                    team_id=member.team_id, team_folder_id__in=sub
                                ).values_list("feed_id", flat=True)
                            )
                            folder_feed_cache[tr.team_folder_id] = fset
                        if st.story_feed_id not in fset:
                            continue
                    rx = _compile_entity_regex(tr)
                    if rx and rx.search(text):
                        counts[tr.pk] = counts.get(tr.pk, 0) + 1

    return [serialize_entity_tracker(r, tree=tree, match_count=counts.get(r.pk, 0)) for r in trackers]


def save_entity_tracker(member, payload, tracker_id=None):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = " ".join((payload.get("name") or "").split())[:120]
    kind = (payload.get("kind") or TeamEntityTracker.KIND_COMPANY).strip().lower()
    if not name or kind not in dict(TeamEntityTracker.KIND_CHOICES):
        return None, "invalid_entity_tracker"
    aliases = _parse_aliases(payload.get("aliases"))
    notes = (payload.get("notes") or "").strip()[:1000]

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        raw_fid = payload.get("folder_id")
        team_folder = None
        if raw_fid not in (None, ""):
            try:
                fid = int(raw_fid)
            except (TypeError, ValueError):
                return None, "not_found"
            if fid not in tree.folders or not sees(tree.effective_audience(fid), member.user_id):
                return None, "not_found"
            team_folder = TeamFolder.objects.filter(team_id=team.pk, pk=fid).first()

        if tracker_id:
            row = TeamEntityTracker.objects.filter(team_id=team.pk, pk=tracker_id).first()
            if not row or not _folder_visible(tree, row.team_folder_id, member.user_id):
                return None, "not_found"
            action = "entity_tracker_changed"
        else:
            if TeamEntityTracker.objects.filter(team_id=team.pk).count() >= MAX_ENTITY_TRACKERS:
                return None, "too_many_entity_trackers"
            row = TeamEntityTracker(team=team, created_by=member.user)
            action = "entity_tracker_created"

        row.name = name
        row.kind = kind
        row.aliases = aliases
        row.notes = notes
        row.team_folder = team_folder
        row.enabled = bool(payload.get("enabled", True))
        row.updated_by = member.user
        row.save()

        TeamActivity.log(team, member.user, action, tracker_id=row.pk, name=row.name, kind=row.kind)
    return serialize_entity_tracker(row, tree=tree, match_count=0), None


def delete_entity_tracker(member, tracker_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        row = TeamEntityTracker.objects.filter(team_id=team.pk, pk=tracker_id).first()
        if not row:
            return "not_found"
        if row.team_folder_id is not None and not _folder_visible(
            TeamFolderTree(team), row.team_folder_id, member.user_id
        ):
            return "not_found"
        name = row.name
        row.delete()
        TeamActivity.log(team, member.user, "entity_tracker_deleted", tracker_id=tracker_id, name=name)
    return None


def entity_tracker_matches(member, tracker_id, days=30, limit=40):
    """Return stories matching a tracked company, person, or topic (including its aliases) across visible feeds."""
    row = TeamEntityTracker.objects.filter(team_id=member.team_id, pk=tracker_id).first()
    if not row:
        return None, "not_found"

    feed_ids, err = _scoped_feed_ids(member, folder_id=row.team_folder_id)
    if err:
        return None, err

    rx = _compile_entity_regex(row)
    matches = []
    if feed_ids and rx:
        since = datetime.datetime.utcnow() - datetime.timedelta(days=max(1, min(365, int(days or 30))))
        rows = list(
            MStory.objects(story_feed_id__in=list(feed_ids), story_date__gte=since).order_by("-story_date")[
                :MAX_SCAN_STORIES
            ]
        )
        feeds = {f.pk: f for f in Feed.objects.filter(pk__in={r.story_feed_id for r in rows})}
        max_n = max(1, min(100, int(limit or 40)))
        for st in rows:
            title = html_mod.unescape(st.story_title or "").strip()
            raw = getattr(st, "story_content_str", "") or getattr(st, "story_content", "") or ""
            body_plain = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
            m = rx.search("%s %s" % (title, body_plain))
            if m:
                feed = feeds.get(st.story_feed_id)
                matches.append(
                    {
                        "story_hash": st.story_hash,
                        "feed_id": st.story_feed_id,
                        "feed_title": (feed.feed_title if feed else "") or "Feed",
                        "title": title or "Untitled story",
                        "permalink": st.story_permalink or "",
                        "matched_term": m.group(0),
                        "snippet": _plain_snippet(body_plain, terms=[m.group(0)]),
                        "published_at": int(st.story_date.timestamp()) if st.story_date else None,
                    }
                )
                if len(matches) >= max_n:
                    break

    return {
        "tracker": serialize_entity_tracker(row, tree=TeamFolderTree(member.team), match_count=len(matches)),
        "days": max(1, min(365, int(days or 30))),
        "matches": matches,
        "match_count": len(matches),
    }, None
