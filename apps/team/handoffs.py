"""Folder handoff notes (apps/team/models.py TeamHandoffNote): short notes left at the end of a shift or rotation
turn for the incoming teammate(s).

Key rules (Q10):
- Anyone holding a seat who sees the folder can leave a handoff note (1..2000 chars).
- Notifies the next person(s) on duty immediately via a team notice (KIND_HANDOFF).
- Stays pinned at the top of the folder until the incoming person's shift ends (for_date), and visible in the
  folder banner for everyone who sees the folder for 24 hours.
- Latest note per folder is cached in Redis hash team:handoffs:<team_id> so the feed list reads every visible
  folder's latest note in 1 Redis call (and ZERO calls when team.schedules_since is None).
- Published live on REDIS_PUBSUB_POOL as team:handoff:<folder_id>:<json> to everyone who sees the folder."""

import calendar
import datetime
import json as stdlib_json

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction

from apps.team.folders import TeamFolderTree, seat_viewers, sees, team_seats
from apps.team.models import Team, TeamHandoffNote, profile_photos
from apps.team.schedules import (
    active_time_off_map,
    evaluate_duty,
    load_active_time_off,
    load_team_schedules,
    nearest_schedule,
    now_unix,
)

HANDOFF_VISIBLE_SECONDS = 24 * 60 * 60
HANDOFF_PAGE_SIZE = 25


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def handoffs_key(team_id):
    return "team:handoffs:%s" % team_id


def _dt_unix(dt):
    if dt is None:
        return None
    return int(calendar.timegm(dt.timetuple()))


def clean_text(raw):
    text = (raw or "").strip()
    if not text or len(text) > TeamHandoffNote.MAX_LENGTH:
        return None, "invalid_handoff_note"
    return text, None


def serialize_handoff(note, usernames, photos=None, viewer_id=None, is_manager=False):
    created_at = _dt_unix(note.created_date)
    for_until = _dt_unix(note.for_date)
    for_ids = [int(uid) for uid in (note.for_user_ids or [])]
    data = {
        "id": note.pk,
        "folder_id": note.team_folder_id,
        "author_id": note.author_id,
        "author": usernames.get(note.author_id) if note.author_id else None,
        "author_photo_url": (photos or {}).get(note.author_id) if note.author_id else None,
        "text": note.text,
        "for_user_ids": for_ids,
        "for_users": [
            {"user_id": uid, "username": usernames.get(uid)} for uid in for_ids if uid in usernames
        ],
        "for_until": for_until,
        "created_at": created_at,
    }
    if viewer_id is not None:
        data["can_delete"] = bool(is_manager or note.author_id == viewer_id)
    return data


def _is_banner_visible(payload, now=None):
    """Visible for 24h after creation OR until the incoming shift ends (for_until), whichever is later (Q10)."""
    now = now_unix() if now is None else int(now)
    created_at = payload.get("created_at") or 0
    for_until = payload.get("for_until") or 0
    return (now - created_at) <= HANDOFF_VISIBLE_SECONDS or (for_until > now)


def _compute_targets_and_pin_end(team, tree, folder_id, seat_ids, at):
    """Determine (for_user_ids, pin_until_utc_naive) for a new handoff note on folder_id."""
    plans = load_team_schedules(team)
    sched_folder_id, plan = nearest_schedule(tree, plans, folder_id)
    target_folder_id = sched_folder_id or folder_id
    assignees_list = sorted(tree.assignees(target_folder_id) & seat_ids)
    audience = tree.effective_audience(target_folder_id)
    viewers = seat_ids if audience is None else (audience & seat_ids)
    time_off_map = active_time_off_map(load_active_time_off(team))

    duty = evaluate_duty(
        plan, target_folder_id, assignees_list, at=at, time_off_map=time_off_map, viewers=viewers
    )
    for_user_ids = duty["next_on_duty"] or duty["on_duty"]

    # handoffs.py: pin until the incoming shift ends when a schedule defines it, else for 24h (Q10).
    pin_until_unix = at + HANDOFF_VISIBLE_SECONDS
    if plan and duty["next_change"] is not None:
        after_duty = evaluate_duty(
            plan,
            target_folder_id,
            assignees_list,
            at=duty["next_change"] + 1,
            time_off_map=time_off_map,
            viewers=viewers,
        )
        if after_duty["next_change"] is not None:
            pin_until_unix = max(pin_until_unix, after_duty["next_change"])
        else:
            pin_until_unix = max(pin_until_unix, duty["next_change"])
    return for_user_ids, datetime.datetime.utcfromtimestamp(pin_until_unix)


def add_handoff(member, folder_id, raw_text, at=None):
    """Post a handoff note on folder_id. Returns (note_dict, None) or (None, reason)."""
    text, err = clean_text(raw_text)
    if err:
        return None, err
    at = now_unix() if at is None else int(at)
    now_dt = datetime.datetime.utcfromtimestamp(at)

    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, "team_inactive"
        seat = team.members.select_related("user").filter(pk=member.pk, status="active").first()
        if not seat:
            return None, "not_found"
        tree = TeamFolderTree(team)
        if folder_id is None:
            folder_id = tree.root_id
        if folder_id is None or folder_id not in tree.folders:
            return None, "not_found"
        audience = tree.effective_audience(folder_id)
        if not sees(audience, seat.user_id):
            return None, "not_found"

        seats = team_seats(team)
        usernames = {uid: uname for uid, uname, _ in seats}
        seat_ids = set(usernames)
        for_user_ids, for_date = _compute_targets_and_pin_end(team, tree, folder_id, seat_ids, at)
        # handoffs.py: do not address the note to the author alone when others are next/on duty.
        recipients = [uid for uid in for_user_ids if uid != seat.user_id]

        note = TeamHandoffNote.objects.create(
            team=team,
            team_folder_id=folder_id,
            author=seat.user,
            text=text,
            for_user_ids=recipients,
            for_date=for_date,
            created_date=now_dt,
        )
        Team.start_schedules(team.pk)

        photos = profile_photos([seat.user_id])
        payload = serialize_handoff(
            note, usernames, photos=photos, viewer_id=seat.user_id, is_manager=seat.is_manager
        )
        cached_payload = dict(payload)
        cached_payload.pop("can_delete", None)

        viewers = seat_viewers(team, audience)
        folder_title = team.name if folder_id == tree.root_id else tree.folders[folder_id]["title"]
        folder_path = tree.path(folder_id)
        team_id = team.pk
        author_id = seat.user_id
        note_id = note.pk

        def after_commit():
            _write_latest_cache(team_id, folder_id, cached_payload)
            _publish_handoff(viewers.values(), folder_id, cached_payload)
            from apps.team.notices import KIND_HANDOFF, queue_schedule_notice

            for recipient_id in recipients:
                queue_schedule_notice(
                    team_id=team_id,
                    recipient_id=recipient_id,
                    kind=KIND_HANDOFF,
                    actor_id=author_id,
                    folder_id=folder_id,
                    text=text[:500],
                    extra={
                        "note_id": note_id,
                        "folder_title": folder_title,
                        "folder_path": folder_path,
                    },
                    dedup_key="handoff:%s:%s" % (note_id, recipient_id),
                )

        transaction.on_commit(after_commit)
    return payload, None


def list_handoffs(member, folder_id, page=1, limit=HANDOFF_PAGE_SIZE):
    """Paginated handoff note history for folder_id (newest first). Returns (data_dict, None) or (None, reason)."""
    team = member.team
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return None, "team_inactive"
    tree = TeamFolderTree(team)
    if folder_id is None:
        folder_id = tree.root_id
    if (
        folder_id is None
        or folder_id not in tree.folders
        or not sees(tree.effective_audience(folder_id), member.user_id)
    ):
        return None, "not_found"

    page = max(int(page or 1), 1)
    offset = (page - 1) * limit
    rows = list(
        TeamHandoffNote.objects.filter(team_id=team.pk, team_folder_id=folder_id).order_by(
            "-created_date", "-pk"
        )[offset : offset + limit + 1]
    )
    has_more = len(rows) > limit
    rows = rows[:limit]

    seats = team_seats(team)
    usernames = {uid: uname for uid, uname, _ in seats}
    all_uids = set()
    for note in rows:
        if note.author_id:
            all_uids.add(note.author_id)
        for uid in note.for_user_ids or ():
            all_uids.add(int(uid))
    missing = all_uids - set(usernames)
    if missing:
        usernames.update(dict(User.objects.filter(pk__in=sorted(missing)).values_list("pk", "username")))
    photos = profile_photos([note.author_id for note in rows if note.author_id])

    return (
        {
            "folder_id": folder_id,
            "notes": [
                serialize_handoff(
                    note, usernames, photos=photos, viewer_id=member.user_id, is_manager=member.is_manager
                )
                for note in rows
            ],
            "has_more": has_more,
        },
        None,
    )


def delete_handoff(member, note_id):
    """Delete a handoff note (author, owner, or manager). Returns (latest_or_None, folder_id, None) or (None, None, reason)."""
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, None, "team_inactive"
        seat = team.members.select_related("user").filter(pk=member.pk, status="active").first()
        if not seat:
            return None, None, "not_found"
        note = TeamHandoffNote.objects.filter(pk=note_id, team_id=team.pk).first()
        if not note:
            return None, None, "not_found"
        tree = TeamFolderTree(team)
        if note.team_folder_id not in tree.folders or not sees(
            tree.effective_audience(note.team_folder_id), seat.user_id
        ):
            return None, None, "not_found"
        if note.author_id != seat.user_id and not seat.is_manager:
            return None, None, "not_allowed"

        folder_id = note.team_folder_id
        deleted_id = note.pk
        note.delete()

        # handoffs.py: refresh latest cached note for the folder.
        next_latest = (
            TeamHandoffNote.objects.filter(team_id=team.pk, team_folder_id=folder_id)
            .order_by("-created_date", "-pk")
            .first()
        )
        latest_payload = None
        if next_latest is not None:
            seats = team_seats(team)
            usernames = {uid: uname for uid, uname, _ in seats}
            if next_latest.author_id and next_latest.author_id not in usernames:
                usernames.update(
                    dict(User.objects.filter(pk=next_latest.author_id).values_list("pk", "username"))
                )
            photos = profile_photos([next_latest.author_id]) if next_latest.author_id else {}
            candidate = serialize_handoff(next_latest, usernames, photos=photos)
            if _is_banner_visible(candidate):
                latest_payload = candidate

        viewers = seat_viewers(team, tree.effective_audience(folder_id))
        team_id = team.pk

        def after_commit():
            if latest_payload:
                _write_latest_cache(team_id, folder_id, latest_payload)
            else:
                _redis().hdel(handoffs_key(team_id), str(folder_id))
            _publish_handoff(
                viewers.values(),
                folder_id,
                {"deleted": True, "note_id": deleted_id, "latest": latest_payload},
            )

        transaction.on_commit(after_commit)
    return latest_payload, folder_id, None


def active_handoffs_for_viewer(team, visible_folder_ids, now=None):
    """{str(folder_id): note_dict} of currently visible banner handoff notes for feed list (1 Redis call when
    team.schedules_since is set, ZERO when None)."""
    if team.schedules_since is None or not visible_folder_ids:
        return {}
    raw = _redis().hgetall(handoffs_key(team.pk))
    if not raw:
        return {}
    now = now_unix() if now is None else int(now)
    allowed = {str(fid) for fid in visible_folder_ids if fid is not None}
    result = {}
    for fid_str, blob in raw.items():
        if fid_str not in allowed:
            continue
        try:
            payload = stdlib_json.loads(blob)
        except ValueError:
            continue
        if _is_banner_visible(payload, now=now):
            result[fid_str] = payload
    return result


def prune_old_handoffs(team_id, now_dt=None):
    """Prune handoff notes older than KEEP_DAYS or beyond KEEP_PER_FOLDER per folder (called by folder_days.py)."""
    now_dt = now_dt or datetime.datetime.now()
    cutoff = now_dt - datetime.timedelta(days=TeamHandoffNote.KEEP_DAYS)
    TeamHandoffNote.objects.filter(team_id=team_id, created_date__lt=cutoff).delete()
    folder_ids = list(
        TeamHandoffNote.objects.filter(team_id=team_id).values_list("team_folder_id", flat=True).distinct()
    )
    for fid in folder_ids:
        extra_ids = list(
            TeamHandoffNote.objects.filter(team_id=team_id, team_folder_id=fid)
            .order_by("-created_date", "-pk")
            .values_list("pk", flat=True)[TeamHandoffNote.KEEP_PER_FOLDER :]
        )
        if extra_ids:
            TeamHandoffNote.objects.filter(pk__in=extra_ids).delete()


def _write_latest_cache(team_id, folder_id, payload):
    r = _redis()
    key = handoffs_key(team_id)
    r.hset(key, str(folder_id), stdlib_json.dumps(payload, separators=(",", ":")))
    r.expire(key, 7 * 24 * 60 * 60)


def _publish_handoff(usernames, folder_id, payload):
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    message = "team:handoff:%s:%s" % (folder_id, stdlib_json.dumps(payload, separators=(",", ":")))
    for username in sorted(set(usernames)):
        ps.publish(username, message)
