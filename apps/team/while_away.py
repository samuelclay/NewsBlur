"""While you were out (Section 6 of Reading together, Q13): greets a teammate returning after a configurable absence
(default 8 hours, per-person TeamMember.away_hours) with a structured catch-up of what happened on the team sites
they see:
1. Must read stories not yet acknowledged by them
2. Stories sent or assigned to them (still open)
3. Mentions of them in team comments
4. Stories claimed, triaged, or commented on by teammates
5. Stories saved by the team
6. What the team read per folder (from hourly TRH:{team}:{hour} counters, shared and read-receipts folders only —
   never personal folders).

Absence detection rides on apps/profile/middleware.py LastSeenMiddleware -> apps/team/tasks.py TeamOwnerSeen, so
accounts on no team pay zero extra queries or Redis commands."""

import collections
import datetime
import time

import redis
from django.conf import settings

from apps.rss_feeds.models import Feed, MStarredStory
from apps.team.folders import TEAM_SITE_MODES, tree_feed_ids
from apps.team.models import TeamMember
from apps.team.reads import HOUR_SECONDS, hour_bucket, hourly_reads_key
from apps.team.saves import saved_stories
from apps.team.story_comments import MTeamComment
from apps.team.story_state import MTeamStory, _day, _unix, name_former_teammates

DEFAULT_AWAY_HOURS = 8
MIN_AWAY_HOURS = 0
MAX_AWAY_HOURS = 168
MAX_LOOKBACK_DAYS = 7
ACTIVITY_STORIES_LIMIT = 10
SAVED_STORIES_LIMIT = 5


def away_hours_for(seat):
    """Per-person absence threshold in hours (None defaults to DEFAULT_AWAY_HOURS; 0 disables the greeting)."""
    return seat.away_hours if seat.away_hours is not None else DEFAULT_AWAY_HOURS


def record_away_return(seat, away_seconds, now=None):
    """Record TeamMember.away_since and publish team:away:<unix> when a teammate returns after at least their
    away_hours threshold. Returns the stored away_since datetime or None."""
    if away_seconds is None:
        return None
    threshold = away_hours_for(seat)
    if threshold <= 0 or away_seconds < threshold * HOUR_SECONDS:
        return None
    current = now if now is not None else datetime.datetime.now()
    away_since = current - datetime.timedelta(seconds=int(away_seconds))
    TeamMember.objects.filter(pk=seat.pk).update(away_since=away_since)
    seat.away_since = away_since
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    ps.publish(seat.user.username, "team:away:%s" % _unix(away_since))
    return away_since


def dismiss_away(accounts):
    """Clear TeamMember.away_since and notify open clients on other devices with team:away:none."""
    TeamMember.objects.filter(pk=accounts.seat.pk).update(away_since=None)
    accounts.seat.away_since = None
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    ps.publish(accounts.user.username, "team:away:none")


def set_away_hours(accounts, hours):
    """Save the teammate's per-person absence threshold (0 to disable, or 1..168 hours)."""
    TeamMember.objects.filter(pk=accounts.seat.pk).update(away_hours=hours)
    accounts.seat.away_hours = hours
    return hours


def _folder_sites_for_reads(accounts):
    """Return [(folder_id, title, set(feed_ids))] for visible folders in shared or read-receipts mode (never personal).
    Direct feeds of each folder are mapped so reads are not double-counted across ancestor and child folders.
    """
    data = accounts.overlay_data
    by_path = {tuple(entry["path"]): entry for entry in data["folders"] if entry["id"] is not None}
    folders = []

    def walk(subtree, path):
        entry = by_path.get(tuple(path))
        direct_feeds = [item for item in subtree if isinstance(item, int)]
        if entry and entry["read_mode"] in TEAM_SITE_MODES and direct_feeds:
            title = path[-1] if path else accounts.team.name
            folders.append((entry["id"], title, set(direct_feeds)))
        for item in subtree:
            if isinstance(item, dict):
                for child_title, child_tree in item.items():
                    walk(child_tree, path + [child_title])

    walk(data["tree"], [])
    return folders


def _reads_since(accounts, since_dt, now_unix=None):
    """Sum TRH:{team}:{hour} hourly read counters from max(since_dt, now - 7d) through now in ONE Redis pipeline,
    mapped to visible shared/read-receipts folders (never personal folders). Returns (reads_list, reader_ids).
    """
    folders = _folder_sites_for_reads(accounts)
    if not folders:
        return [], set()

    end_unix = int(time.time() if now_unix is None else now_unix)
    min_unix = end_unix - MAX_LOOKBACK_DAYS * 24 * HOUR_SECONDS
    start_unix = max(_unix(since_dt), min_unix)
    first_hour = hour_bucket(start_unix)
    last_hour = hour_bucket(end_unix)

    hours = list(range(first_hour, last_hour + 1, HOUR_SECONDS))
    if not hours:
        return [], set()

    rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = rsh.pipeline(transaction=False)
    for hr in hours:
        pipeline.hgetall(hourly_reads_key(accounts.team_id, hr))
    raw_hours = pipeline.execute()

    by_feed_reader = collections.defaultdict(lambda: collections.Counter())
    for raw in raw_hours:
        for raw_field, raw_count in (raw or {}).items():
            field = raw_field.decode("utf-8") if isinstance(raw_field, bytes) else raw_field
            try:
                uid_str, feed_str = field.split(":", 1)
                uid, fid = int(uid_str), int(feed_str)
                count = int(raw_count)
            except (ValueError, TypeError):
                continue
            if uid == accounts.user_id or count <= 0:
                continue
            if fid not in accounts.recorded_feed_ids:
                continue
            by_feed_reader[fid][uid] += count

    reads = []
    people = set()
    for folder_id, title, feed_ids in folders:
        folder_counts = collections.Counter()
        for fid in feed_ids:
            folder_counts.update(by_feed_reader.get(fid, {}))
        if not folder_counts:
            continue
        readers = [
            {"user_id": uid, "count": count}
            for uid, count in sorted(folder_counts.items(), key=lambda item: (-item[1], item[0]))
        ]
        people.update(folder_counts.keys())
        reads.append(
            {
                "folder_id": folder_id,
                "folder": title,
                "total": sum(folder_counts.values()),
                "readers": readers,
            }
        )
    reads.sort(key=lambda item: (-item["total"], item["folder"].lower()))
    return reads, people


def while_away_summary(accounts, since=None, now_unix=None):
    """Compute the structured "While you were out" catch-up for accounts since `since` (or TeamMember.away_since).
    Returns zero-query empty summary when neither is set."""
    since_dt = since if since is not None else accounts.seat.away_since
    threshold = away_hours_for(accounts.seat)
    if since_dt is None:
        return {
            "since": None,
            "away_hours": threshold,
            "empty": True,
            "must_read": [],
            "assigned": [],
            "mentions": [],
            "activity": {"counts": [], "stories": []},
            "saved": {"count": 0, "stories": []},
            "reads": [],
        }

    visible = sorted(accounts.team_feed_ids)
    people = set()
    feed_ids_referenced = set()
    must_read_items = []
    assigned_items = []
    mention_items = []
    activity_counts = collections.Counter()
    activity_stories = []

    if accounts.team.story_state_since is not None:
        if visible:
            mr_docs = list(
                MTeamStory._get_collection()
                .find(
                    {
                        "team_id": accounts.team_id,
                        "must_read_date": {"$gte": since_dt},
                        "story_feed_id": {"$in": visible},
                    },
                    {
                        "story_hash": 1,
                        "story_feed_id": 1,
                        "story_title": 1,
                        "must_read_by": 1,
                        "must_read_date": 1,
                        "acks": 1,
                    },
                )
                .sort([("must_read_date", -1)])
                .limit(50)
            )
            user_key = str(accounts.user_id)
            for doc in mr_docs:
                if user_key in (doc.get("acks") or {}):
                    continue
                people.add(doc["must_read_by"])
                feed_ids_referenced.add(doc["story_feed_id"])
                must_read_items.append(
                    {
                        "story_hash": doc["story_hash"],
                        "story_feed_id": doc["story_feed_id"],
                        "story_title": doc.get("story_title") or "",
                        "by": doc["must_read_by"],
                        "at": _unix(doc["must_read_date"]),
                    }
                )

        assign_docs = list(
            MTeamStory._get_collection()
            .find(
                {
                    "team_id": accounts.team_id,
                    "assignee_id": accounts.user_id,
                    "assigned_date": {"$gte": since_dt},
                    "assign_done_date": {"$exists": False},
                },
                {
                    "story_hash": 1,
                    "story_feed_id": 1,
                    "story_title": 1,
                    "assigned_by": 1,
                    "assigned_date": 1,
                    "due_date": 1,
                    "assign_note": 1,
                    "assign_kind": 1,
                    "private_story": 1,
                },
            )
            .sort([("assigned_date", -1)])
            .limit(50)
        )
        for doc in assign_docs:
            if not doc.get("private_story") and doc["story_feed_id"] not in accounts.team_feed_ids:
                continue
            actor_id = doc.get("assigned_by")
            if actor_id:
                people.add(actor_id)
            feed_ids_referenced.add(doc["story_feed_id"])
            entry = {
                "story_hash": doc["story_hash"],
                "story_feed_id": doc["story_feed_id"],
                "story_title": doc.get("story_title") or "",
                "by": actor_id,
                "at": _unix(doc["assigned_date"]),
                "handed": doc.get("assign_kind") == "handed",
            }
            if doc.get("due_date"):
                entry["due"] = _day(doc["due_date"])
            if doc.get("assign_note"):
                entry["note"] = doc["assign_note"][:140]
            assigned_items.append(entry)

        if visible:
            mention_docs = list(
                MTeamComment._get_collection()
                .find(
                    {
                        "team_id": accounts.team_id,
                        "mentions": accounts.user_id,
                        "created_date": {"$gte": since_dt},
                        "removed": {"$ne": True},
                        "story_feed_id": {"$in": visible},
                    },
                    {
                        "story_hash": 1,
                        "story_feed_id": 1,
                        "user_id": 1,
                        "text": 1,
                        "created_date": 1,
                    },
                )
                .sort([("created_date", -1)])
                .limit(50)
            )
            missing_titles = [doc["story_hash"] for doc in mention_docs]
            titles = {}
            if missing_titles:
                titles = {
                    doc["story_hash"]: doc.get("story_title") or ""
                    for doc in MTeamStory._get_collection().find(
                        {
                            "team_id": accounts.team_id,
                            "story_hash": {"$in": list(dict.fromkeys(missing_titles))},
                        },
                        {"story_hash": 1, "story_title": 1},
                    )
                }
            for doc in mention_docs:
                people.add(doc["user_id"])
                feed_ids_referenced.add(doc["story_feed_id"])
                mention_items.append(
                    {
                        "comment_id": str(doc["_id"]),
                        "story_hash": doc["story_hash"],
                        "story_feed_id": doc["story_feed_id"],
                        "story_title": titles.get(doc["story_hash"], ""),
                        "by": doc["user_id"],
                        "text": (doc.get("text") or "")[:140],
                        "at": _unix(doc["created_date"]),
                    }
                )

            act_docs = list(
                MTeamStory._get_collection()
                .find(
                    {
                        "team_id": accounts.team_id,
                        "updated_date": {"$gte": since_dt},
                        "story_feed_id": {"$in": visible},
                    },
                    {
                        "story_hash": 1,
                        "story_feed_id": 1,
                        "story_title": 1,
                        "updated_date": 1,
                        "claimed_by": 1,
                        "claimed_date": 1,
                        "status": 1,
                        "status_by": 1,
                        "status_date": 1,
                        "last_comment_by": 1,
                        "last_comment_date": 1,
                        "comment_count": 1,
                    },
                )
                .sort([("updated_date", -1)])
                .limit(100)
            )
            for doc in act_docs:
                # while_away.py: attribute to the most recent teammate action since since_dt (excluding caller).
                candidates = []
                if doc.get("claimed_by") and doc.get("claimed_date") and doc["claimed_date"] >= since_dt:
                    candidates.append((doc["claimed_date"], doc["claimed_by"], "claimed"))
                if doc.get("status_by") and doc.get("status_date") and doc["status_date"] >= since_dt:
                    candidates.append((doc["status_date"], doc["status_by"], doc.get("status") or "status"))
                if (
                    doc.get("last_comment_by")
                    and doc.get("last_comment_date")
                    and doc["last_comment_date"] >= since_dt
                ):
                    candidates.append((doc["last_comment_date"], doc["last_comment_by"], "commented"))
                candidates = [c for c in candidates if c[1] != accounts.user_id]
                if not candidates:
                    continue
                moment, actor_id, kind = max(candidates, key=lambda item: item[0])
                activity_counts[actor_id] += 1
                people.add(actor_id)
                if len(activity_stories) < ACTIVITY_STORIES_LIMIT:
                    feed_ids_referenced.add(doc["story_feed_id"])
                    activity_stories.append(
                        {
                            "story_hash": doc["story_hash"],
                            "story_feed_id": doc["story_feed_id"],
                            "story_title": doc.get("story_title") or "",
                            "by": actor_id,
                            "kind": kind,
                            "at": _unix(moment),
                        }
                    )

    # while_away.py: team saves since since_dt (on visible sites or private board saves), saved by others.
    saves = saved_stories(accounts.user)
    saved_docs = list(
        saves.board_objects(starred_date__gte=since_dt)
        .only("story_hash", "story_feed_id", "story_title", "saved_by", "starred_date")
        .order_by("-starred_date")
    )
    saved_by_others = [doc for doc in saved_docs if doc.saved_by and doc.saved_by != accounts.user_id]
    saved_stories_list = []
    for doc in saved_by_others[:SAVED_STORIES_LIMIT]:
        people.add(doc.saved_by)
        feed_ids_referenced.add(doc.story_feed_id)
        saved_stories_list.append(
            {
                "story_hash": doc.story_hash,
                "story_feed_id": doc.story_feed_id,
                "story_title": doc.story_title or "",
                "by": doc.saved_by,
                "at": _unix(doc.starred_date),
            }
        )

    reads, read_people = _reads_since(accounts, since_dt, now_unix=now_unix)
    people.update(read_people)

    feed_titles = {}
    if feed_ids_referenced:
        feed_titles = dict(
            Feed.objects.filter(pk__in=sorted(feed_ids_referenced)).values_list("pk", "feed_title")
        )
    for group in (must_read_items, assigned_items, mention_items, activity_stories, saved_stories_list):
        for item in group:
            item["feed_title"] = feed_titles.get(item["story_feed_id"], "")

    counts_list = [
        {"user_id": uid, "count": count}
        for uid, count in sorted(activity_counts.items(), key=lambda item: (-item[1], item[0]))
    ]
    empty = not any(
        (must_read_items, assigned_items, mention_items, activity_stories, saved_by_others, reads)
    )
    response = {
        "since": _unix(since_dt),
        "away_hours": threshold,
        "empty": empty,
        "must_read": must_read_items,
        "assigned": assigned_items,
        "mentions": mention_items,
        "activity": {"counts": counts_list, "stories": activity_stories},
        "saved": {"count": len(saved_by_others), "stories": saved_stories_list},
        "reads": reads,
    }
    former_names = name_former_teammates(accounts, people, {})
    if former_names:
        response["team_former_readers"] = former_names
    return response
