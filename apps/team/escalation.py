"""Unread story escalation (apps/team/models.py TeamNotificationRule.escalate_minutes).

When an immediately-sent team notification rule with escalate_minutes (5, 15, 30, or 60) sends a story on a
non-personal folder, the story is queued in Redis (team:esc:<team>:<rule>) for escalate_minutes later. Every minute,
the team-escalations beat task checks team:esc_due (one Redis call when nothing is due):
- Stories anyone on the team has already read (HLEN TR:<team>:<hash> > 0) are silently dropped (Q4).
- Remaining unread stories are deduplicated per (team, rule, story_hash) so each story escalates at most once,
  batched into one escalation notice per active owner/manager who sees the folder (Q5), and counted into
  team:esc_count:<team>:<day> for folder_days.py.
- Personal folders never escalate; if a folder turns personal before the timer fires, the queued stories are dropped."""

import datetime
import time

import redis
from django.conf import settings

from apps.rss_feeds.models import Feed, MStory
from apps.team.folder_days import owner_zone
from apps.team.folders import TeamFolderTree, sees, team_seats
from apps.team.models import Team, TeamFolder, TeamNotificationRule
from apps.team.reads import receipts_key
from apps.team.time_off import is_user_on_time_off

DUE_KEY = "team:esc_due"
QUEUE_TTL_SECONDS = 24 * 60 * 60
SENT_TTL_SECONDS = 7 * 24 * 60 * 60
COUNT_TTL_SECONDS = 10 * 24 * 60 * 60

# escalation.py: atomically queue a story hash and advance the rule's due timestamp in DUE_KEY if earlier.
SCHEDULE_ESCALATION_SCRIPT = """
redis.call('ZADD', KEYS[1], 'NX', ARGV[1], ARGV[2])
redis.call('EXPIRE', KEYS[1], ARGV[3])
local existing = redis.call('ZSCORE', KEYS[2], ARGV[4])
if not existing or tonumber(ARGV[1]) < tonumber(existing) then
    redis.call('ZADD', KEYS[2], ARGV[1], ARGV[4])
end
return 1
"""


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def rule_queue_key(team_id, rule_id):
    return "team:esc:%s:%s" % (team_id, rule_id)


def sent_dedup_key(team_id, rule_id, story_hash):
    return "team:esc_sent:%s:%s:%s" % (team_id, rule_id, story_hash)


def day_count_key(team_id, day):
    day_str = day.isoformat() if isinstance(day, datetime.date) else str(day)
    return "team:esc_count:%s:%s" % (team_id, day_str)


def read_day_counts(team_id, day):
    """{folder_id: escalation_count} for team_id on owner-local date day, read by folder_days.py."""
    raw = _redis().hgetall(day_count_key(team_id, day))
    out = {}
    for fid, count in raw.items():
        try:
            out[int(fid)] = int(count)
        except (TypeError, ValueError):
            continue
    return out


def schedule_escalation(team_id, rule_id, story_hash, escalate_minutes, now=None):
    """Queue story_hash to be checked for unread escalation after escalate_minutes."""
    if not escalate_minutes:
        return
    now = int(time.time()) if now is None else int(now)
    due = now + int(escalate_minutes) * 60
    r = _redis()
    qkey = rule_queue_key(team_id, rule_id)
    member = "%s:%s" % (team_id, rule_id)
    r.register_script(SCHEDULE_ESCALATION_SCRIPT)(
        keys=[qkey, DUE_KEY],
        args=[due, story_hash, QUEUE_TTL_SECONDS, member],
    )


def process_due_escalations(now=None):
    """Check all due escalation queues (called every minute by team-escalations). Returns total stories escalated."""
    now = int(time.time()) if now is None else int(now)
    r = _redis()
    due_members = r.zrangebyscore(DUE_KEY, "-inf", now)
    if not due_members:
        return 0
    total = 0
    for member in due_members:
        try:
            team_str, rule_str = str(member).split(":", 1)
            team_id, rule_id = int(team_str), int(rule_str)
        except ValueError:
            r.zrem(DUE_KEY, member)
            continue
        total += _process_rule(r, member, team_id, rule_id, now)
    return total


def _pop_due_and_reschedule(r, qkey, member, now):
    """Atomically pop due hashes from qkey and update or remove member in DUE_KEY via WATCH on qkey,
    so a story queued concurrently by schedule_escalation can never be orphaned with no timer."""
    while True:
        with r.pipeline() as pipe:
            try:
                pipe.watch(qkey)
                due_hashes = list(pipe.zrangebyscore(qkey, "-inf", now))
                remaining = pipe.zrange(qkey, len(due_hashes), len(due_hashes), withscores=True)
                pipe.multi()
                if due_hashes:
                    pipe.zremrangebyscore(qkey, "-inf", now)
                if remaining:
                    pipe.zadd(DUE_KEY, {member: remaining[0][1]})
                else:
                    pipe.zrem(DUE_KEY, member)
                pipe.execute()
                return due_hashes
            except redis.WatchError:
                continue


def _process_rule(r, member, team_id, rule_id, now):
    qkey = rule_queue_key(team_id, rule_id)
    due_hashes = _pop_due_and_reschedule(r, qkey, member, now)
    if not due_hashes:
        return 0

    rule = (
        TeamNotificationRule.objects.select_related("team__owner__profile")
        .filter(
            pk=rule_id,
            team_id=team_id,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
            escalate_minutes__isnull=False,
        )
        .first()
    )
    if (
        not rule
        or rule.trigger == TeamNotificationRule.TRIGGER_OFF
        or rule.frequency != TeamNotificationRule.FREQUENCY_IMMEDIATELY
    ):
        return 0

    team = rule.team
    tree = TeamFolderTree(team)
    seats = team_seats(team)
    # escalation.py: flat-team principle — escalate unread stories to all active teammates who see the folder.
    manager_ids = {uid for uid, _, _ in seats}

    if rule.team_folder_id:
        if rule.team_folder_id not in tree.folders:
            return 0
        folder = tree.folders[rule.team_folder_id]
        # escalation.py: Q4 - personal folders never escalate.
        if folder["read_mode"] == TeamFolder.MODE_PERSONAL:
            return 0
        affected_folder_ids = [rule.team_folder_id]
        audience = tree.effective_audience(rule.team_folder_id)
        recipients = [uid for uid in sorted(manager_ids) if sees(audience, uid)]
        primary_folder_id = rule.team_folder_id
        place_title = team.name if rule.team_folder_id == tree.root_id else folder["title"]
        place_path = tree.path(rule.team_folder_id)
    else:
        feeds_of = tree.feeds_of()
        holding = [
            fid
            for fid in tree.walk()
            if rule.feed_id in feeds_of[fid] and tree.folders[fid]["read_mode"] != TeamFolder.MODE_PERSONAL
        ]
        if not holding:
            return 0
        affected_folder_ids = holding
        audiences = [tree.effective_audience(fid) for fid in holding]
        recipients = [uid for uid in sorted(manager_ids) if any(sees(aud, uid) for aud in audiences)]
        primary_folder_id = holding[0]
        place_title = Feed.objects.filter(pk=rule.feed_id).values_list("feed_title", flat=True).first() or ""
        place_path = tree.path(primary_folder_id)

    # escalation.py: Q4 - drop any story someone on the team has already read (HLEN TR:<team>:<hash> > 0).
    pipe = r.pipeline(transaction=False)
    for story_hash in due_hashes:
        pipe.hlen(receipts_key(team_id, story_hash))
    read_counts = pipe.execute()
    unread_candidates = [h for h, count in zip(due_hashes, read_counts) if not count]
    if not unread_candidates:
        return 0

    # escalation.py: Q5 - at most one escalation per story per rule.
    dedup_pipe = r.pipeline(transaction=False)
    for story_hash in unread_candidates:
        dedup_pipe.set(sent_dedup_key(team_id, rule_id, story_hash), 1, nx=True, ex=SENT_TTL_SECONDS)
    claimed = dedup_pipe.execute()
    unread_hashes = [h for h, ok in zip(unread_candidates, claimed) if ok]
    if not unread_hashes:
        return 0

    # escalation.py: record escalation counts per folder for folder_days.py.
    zone = owner_zone(getattr(team.owner.profile, "timezone", None))
    owner_day = datetime.datetime.fromtimestamp(now, zone).date()
    ckey = day_count_key(team_id, owner_day)
    cpipe = r.pipeline(transaction=False)
    for fid in affected_folder_ids:
        cpipe.hincrby(ckey, str(fid), len(unread_hashes))
    cpipe.expire(ckey, COUNT_TTL_SECONDS)
    cpipe.execute()

    if not recipients:
        return len(unread_hashes)

    # escalation.py: Q8 - skip managers currently on Time off.
    if team.schedules_since is not None:
        recipients = [uid for uid in recipients if not is_user_on_time_off(team_id, uid)]
    if not recipients:
        return len(unread_hashes)

    story_docs = {
        doc.story_hash: doc
        for doc in MStory.objects(story_hash__in=unread_hashes[:10]).only(
            "story_hash", "story_title", "story_feed_id"
        )
    }
    first_hash = unread_hashes[0]
    first_doc = story_docs.get(first_hash)
    try:
        first_feed_id = first_doc.story_feed_id if first_doc else int(first_hash.split(":")[0])
    except (ValueError, IndexError):
        first_feed_id = rule.feed_id
    first_title = (first_doc.story_title if first_doc else "") or ""

    from apps.team.notices import KIND_ESCALATION, queue_schedule_notice

    batch_stamp = now // 60
    for uid in recipients:
        queue_schedule_notice(
            team_id=team_id,
            recipient_id=uid,
            kind=KIND_ESCALATION,
            actor_id=None,
            folder_id=primary_folder_id,
            story_hash=first_hash,
            story_feed_id=first_feed_id,
            extra={
                "rule_id": rule_id,
                "count": len(unread_hashes),
                "minutes": rule.escalate_minutes,
                "folder_title": place_title,
                "folder_path": place_path,
                "story_title": first_title[:200],
                "story_hashes": unread_hashes[:10],
            },
            dedup_key="esc:%s:%s:%s:%s" % (team_id, rule_id, batch_stamp, uid),
        )
    return len(unread_hashes)
