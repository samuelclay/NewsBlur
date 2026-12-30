"""Teammate Time off (apps/team/models.py TeamTimeOff) and the 5-minute schedule beat sweep (run_team_schedules).

Key rules:
- Named "Time off" everywhere (Q7).
- While a teammate's Time off is active, ALL team notification rules (required included) and ALL team notices pause
  for them; personal bells and settings keep working (Q8).
- Anyone can set or end their own Time off; anyone who can edit team folders (TeamMember.can_edit_folders) can set
  or end Time off for any active teammate (Q9).
- Covers stand in on their covered folders across Coverage, feed list, Assigned rules, and On-duty schedules.
- The 5-minute beat task (run_team_schedules) activates and ends Time off in each person's local timezone and
  announces regular rotation turn changes. Teams with schedules_since=None are skipped completely."""

import datetime

from django.contrib.auth.models import User
from django.db import transaction

from apps.team.folders import TeamFolderTree, reload_on_commit, seat_viewers, sees, team_seats
from apps.team.models import Team, TeamActivity, TeamMember, TeamSchedule, TeamTimeOff
from apps.team.schedules import (
    active_time_off_map,
    apply_time_off,
    load_active_time_off,
    now_unix,
    parse_zone,
    rotation_turn_info,
    schedule_dict,
)


def is_user_on_time_off(team_id, user_id):
    """Whether user_id currently has an active (started and not ended) Time off row on team_id."""
    return TeamTimeOff.objects.filter(
        team_id=team_id,
        user_id=user_id,
        started_date__isnull=False,
        ended_date__isnull=True,
    ).exists()


def _dates_overlap(start_a, end_a, start_b, end_b):
    """Whether inclusive date ranges [start_a, end_a] and [start_b, end_b] overlap (None end = open-ended)."""
    if end_a is not None and start_b > end_a:
        return False
    if end_b is not None and start_a > end_b:
        return False
    return True


def _local_today(user, at):
    tz_name = getattr(getattr(user, "profile", None), "timezone", None)
    return datetime.datetime.fromtimestamp(at, parse_zone(tz_name)).date()


def _serialize_time_off(row, usernames=None):
    covers = {str(fid): (int(cid) if cid else None) for fid, cid in (row.covers or {}).items()}
    data = {
        "id": row.pk,
        "user_id": row.user_id,
        "starts": row.starts.isoformat(),
        "ends": row.ends.isoformat() if row.ends else None,
        "covers": covers,
        "active": row.started_date is not None and row.ended_date is None,
        "created_by_id": row.created_by_id,
    }
    if usernames is not None:
        data["username"] = usernames.get(row.user_id)
    return data


def _queue_cover_notices(team_id, off_user_id, off_username, covers, tree, kind, starts, ends, dedup_tag):
    """Queue one cover_started or cover_ended notice per distinct covering teammate."""
    from apps.team.notices import queue_schedule_notice

    folders_by_cover = {}
    for folder_key, cover_id in (covers or {}).items():
        if not cover_id:
            continue
        try:
            fid = int(folder_key)
            cid = int(cover_id)
        except (TypeError, ValueError):
            continue
        if fid in tree.folders:
            title = tree.folders[fid]["title"] or ""
            folders_by_cover.setdefault(cid, []).append(
                {"folder_id": fid, "title": title, "path": tree.path(fid)}
            )
    for cover_id, covered in folders_by_cover.items():
        if cover_id == off_user_id:
            continue
        first_folder = covered[0]["folder_id"]
        queue_schedule_notice(
            team_id=team_id,
            recipient_id=cover_id,
            kind=kind,
            actor_id=off_user_id,
            folder_id=first_folder,
            extra={
                "off_user_id": off_user_id,
                "off_username": off_username,
                "folders": covered,
                "starts": starts.isoformat() if isinstance(starts, datetime.date) else starts,
                "ends": ends.isoformat() if isinstance(ends, datetime.date) else ends,
            },
            dedup_key="%s:%s:%s:%s" % (kind, dedup_tag, off_user_id, cover_id),
        )


def save_time_off(member, user_id, starts_raw, ends_raw=None, covers=None, time_off_id=None, at=None):
    """Create or update a teammate's Time off. Q9: own Time off or anyone with can_edit_folders.
    Returns (time_off_dict, None) or (None, reason)."""
    at = now_unix() if at is None else int(at)
    try:
        starts = datetime.date.fromisoformat(str(starts_raw or "").strip())
    except ValueError:
        return None, "invalid_time_off_dates"
    if ends_raw in (None, ""):
        ends = None
    else:
        try:
            ends = datetime.date.fromisoformat(str(ends_raw).strip())
        except ValueError:
            return None, "invalid_time_off_dates"
        if ends < starts:
            return None, "invalid_time_off_dates"

    raw_covers = covers if isinstance(covers, dict) else {}

    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, "team_inactive"
        seat = (
            TeamMember.objects.select_related("user")
            .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
            .first()
        )
        if not seat:
            return None, "not_found"
        if user_id != seat.user_id and not seat.can_edit_folders(team):
            return None, "not_allowed"

        seats = team_seats(team)
        usernames = {uid: uname for uid, uname, _ in seats}
        if user_id not in usernames:
            return None, "not_teammate"
        target_user = User.objects.select_related("profile").get(pk=user_id)

        existing = None
        if time_off_id is not None:
            existing = TeamTimeOff.objects.filter(
                pk=time_off_id, team_id=team.pk, user_id=user_id, ended_date__isnull=True
            ).first()
            if not existing:
                return None, "not_found"

        # time_off.py: forbid overlapping open Time off entries for the same teammate.
        others = TeamTimeOff.objects.filter(team_id=team.pk, user_id=user_id, ended_date__isnull=True)
        if existing is not None:
            others = others.exclude(pk=existing.pk)
        for other in others:
            if _dates_overlap(starts, ends, other.starts, other.ends):
                return None, "time_off_overlap"

        tree = TeamFolderTree(team)
        # time_off.py: check covers are active teammates who see the folder and aren't also off during [starts, ends].
        other_people_off = list(
            TeamTimeOff.objects.filter(team_id=team.pk, ended_date__isnull=True).exclude(user_id=user_id)
        )
        cleaned_covers = {}
        for folder_key, cover_val in raw_covers.items():
            try:
                fid = int(folder_key)
            except (TypeError, ValueError):
                return None, "invalid_time_off_cover"
            if fid not in tree.folders:
                return None, "not_found"
            if cover_val in (None, "", 0, "0"):
                cleaned_covers[str(fid)] = None
                continue
            try:
                cid = int(cover_val)
            except (TypeError, ValueError):
                return None, "invalid_time_off_cover"
            if cid == user_id or cid not in usernames:
                return None, "invalid_time_off_cover"
            if not sees(tree.effective_audience(fid), cid):
                return None, "cover_cannot_see"
            if any(
                row.user_id == cid and _dates_overlap(starts, ends, row.starts, row.ends)
                for row in other_people_off
            ):
                return None, "cover_also_off"
            cleaned_covers[str(fid)] = cid

        today = _local_today(target_user, at)
        should_be_active = starts <= today and (ends is None or today <= ends)
        now_dt = datetime.datetime.utcfromtimestamp(at)

        was_active = bool(existing and existing.started_date is not None)
        old_covers = dict(existing.covers or {}) if existing else {}
        old_starts = existing.starts if existing else starts
        old_ends = existing.ends if existing else ends

        if existing is None:
            row = TeamTimeOff.objects.create(
                team=team,
                user=target_user,
                starts=starts,
                ends=ends,
                covers=cleaned_covers,
                created_by=seat.user,
                started_date=now_dt if should_be_active else None,
            )
        else:
            existing.starts = starts
            existing.ends = ends
            existing.covers = cleaned_covers
            if should_be_active and existing.started_date is None:
                existing.started_date = now_dt
            elif not should_be_active and existing.started_date is not None:
                existing.started_date = None
            existing.save(update_fields=["starts", "ends", "covers", "started_date", "updated_date"])
            row = existing

        Team.start_schedules(team.pk)
        Team.bump_folders_version(team.pk)
        Team.bump_notifications_version(team.pk)

        if should_be_active and not was_active:
            TeamActivity.log(
                team,
                seat.user,
                "time_off_started",
                user_id=user_id,
                username=usernames[user_id],
                starts=starts.isoformat(),
                ends=ends.isoformat() if ends else None,
                covers=cleaned_covers,
            )
            reload_on_commit(usernames.values())
            team_id = team.pk
            off_username = usernames[user_id]
            row_id = row.pk
            transaction.on_commit(
                lambda: _queue_cover_notices(
                    team_id,
                    user_id,
                    off_username,
                    cleaned_covers,
                    tree,
                    "cover_started",
                    starts,
                    ends,
                    "start:%s:%s" % (row_id, at),
                )
            )
        elif was_active and not should_be_active:
            # time_off.py: moving an already-active Time off out of today ends the active cover immediately.
            TeamActivity.log(
                team,
                seat.user,
                "time_off_ended",
                user_id=user_id,
                username=usernames[user_id],
                early=True,
            )
            reload_on_commit(usernames.values())
            team_id = team.pk
            off_username = usernames[user_id]
            row_id = row.pk
            transaction.on_commit(
                lambda: _queue_cover_notices(
                    team_id,
                    user_id,
                    off_username,
                    old_covers,
                    tree,
                    "cover_ended",
                    old_starts,
                    old_ends,
                    "end:%s:%s" % (row_id, at),
                )
            )
        elif should_be_active and was_active:
            reload_on_commit(usernames.values())
            added_covers = {
                fid: cid for fid, cid in cleaned_covers.items() if cid and old_covers.get(fid) != cid
            }
            if added_covers:
                team_id = team.pk
                off_username = usernames[user_id]
                row_id = row.pk
                transaction.on_commit(
                    lambda: _queue_cover_notices(
                        team_id,
                        user_id,
                        off_username,
                        added_covers,
                        tree,
                        "cover_started",
                        starts,
                        ends,
                        "update:%s:%s" % (row_id, at),
                    )
                )
        data = _serialize_time_off(row, usernames)
    return data, None


def end_time_off(member, time_off_id=None, user_id=None, at=None):
    """End an active Time off early or cancel a planned one. Q9: own or anyone with can_edit_folders.
    Returns failure reason or None."""
    at = now_unix() if at is None else int(at)
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return "team_inactive"
        seat = (
            TeamMember.objects.select_related("user")
            .filter(pk=member.pk, status=TeamMember.STATUS_ACTIVE)
            .first()
        )
        if not seat:
            return "not_found"
        qs = TeamTimeOff.objects.filter(team_id=team.pk, ended_date__isnull=True)
        if time_off_id is not None:
            row = qs.filter(pk=time_off_id).first()
        elif user_id is not None:
            row = qs.filter(user_id=user_id).order_by("started_date", "starts").first()
        else:
            row = qs.filter(user_id=seat.user_id).order_by("started_date", "starts").first()
        if not row:
            return "not_found"
        if row.user_id != seat.user_id and not seat.can_edit_folders(team):
            return "not_allowed"

        was_active = row.started_date is not None
        now_dt = datetime.datetime.utcfromtimestamp(at)
        row.ended_date = now_dt
        row.save(update_fields=["ended_date", "updated_date"])

        Team.bump_folders_version(team.pk)
        Team.bump_notifications_version(team.pk)

        if was_active:
            seats = team_seats(team)
            usernames = {uid: uname for uid, uname, _ in seats}
            off_username = (
                usernames.get(row.user_id)
                or User.objects.filter(pk=row.user_id).values_list("username", flat=True).first()
            )
            TeamActivity.log(
                team,
                seat.user,
                "time_off_ended",
                user_id=row.user_id,
                username=off_username,
                early=True,
            )
            reload_on_commit(usernames.values())
            tree = TeamFolderTree(team)
            team_id = team.pk
            off_uid = row.user_id
            covers = dict(row.covers or {})
            starts, ends, row_id = row.starts, row.ends, row.pk
            transaction.on_commit(
                lambda: _queue_cover_notices(
                    team_id,
                    off_uid,
                    off_username,
                    covers,
                    tree,
                    "cover_ended",
                    starts,
                    ends,
                    "end:%s" % row_id,
                )
            )
    return None


def cleanup_departed_member_time_off(team_id, user_id):
    """End a departed teammate's Time off and clear them as cover on anyone else's open Time off. Call under team
    lock."""
    if not Team.objects.filter(pk=team_id, schedules_since__isnull=False).exists():
        return
    now_dt = datetime.datetime.now()
    TeamTimeOff.objects.filter(team_id=team_id, user_id=user_id, ended_date__isnull=True).update(
        ended_date=now_dt, updated_date=now_dt
    )
    for row in TeamTimeOff.objects.filter(team_id=team_id, ended_date__isnull=True):
        covers = row.covers or {}
        if any(cid == user_id for cid in covers.values()):
            updated = {fid: (None if cid == user_id else cid) for fid, cid in covers.items()}
            row.covers = updated
            row.save(update_fields=["covers", "updated_date"])


def run_team_schedules(at=None):
    """5-minute beat sweep across active teams that have ever used schedules (schedules_since is not None):
    1) start planned Time off whose starts date arrived in the person's timezone;
    2) end active Time off whose ends date passed in the person's timezone;
    3) announce regular rotation turns when a rotation crosses a turn boundary."""
    at = now_unix() if at is None else int(at)
    now_dt = datetime.datetime.utcfromtimestamp(at)
    team_ids = list(
        Team.objects.filter(
            status=Team.STATUS_ACTIVE,
            owner__isnull=False,
            schedules_since__isnull=False,
        ).values_list("pk", flat=True)
    )
    counts = {"started": 0, "ended": 0, "turns": 0}
    for team_id in team_ids:
        started, ended, turns = _sweep_team(team_id, at, now_dt)
        counts["started"] += started
        counts["ended"] += ended
        counts["turns"] += turns
    return counts


def _sweep_team(team_id, at, now_dt):
    started = ended = turns = 0
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return 0, 0, 0
        seats = team_seats(team)
        usernames = {uid: uname for uid, uname, _ in seats}
        seat_ids = set(usernames)
        tree = None
        changed = False
        reloaded = set()

        open_rows = list(
            TeamTimeOff.objects.filter(team_id=team.pk, ended_date__isnull=True)
            .select_related("user__profile")
            .order_by("pk")
        )
        for row in open_rows:
            if row.user_id not in seat_ids:
                row.ended_date = now_dt
                row.save(update_fields=["ended_date", "updated_date"])
                changed = True
                continue
            today = _local_today(row.user, at)
            if row.started_date is None:
                if row.ends is not None and row.ends < today:
                    row.started_date = now_dt
                    row.ended_date = now_dt
                    row.save(update_fields=["started_date", "ended_date", "updated_date"])
                    changed = True
                elif row.starts <= today:
                    row.started_date = now_dt
                    row.save(update_fields=["started_date", "updated_date"])
                    started += 1
                    changed = True
                    reloaded.update(usernames.values())
                    TeamActivity.log(
                        team,
                        None,
                        "time_off_started",
                        user_id=row.user_id,
                        username=usernames[row.user_id],
                        starts=row.starts.isoformat(),
                        ends=row.ends.isoformat() if row.ends else None,
                        covers=row.covers or {},
                    )
                    if tree is None:
                        tree = TeamFolderTree(team)
                    covers = dict(row.covers or {})
                    off_uid = row.user_id
                    off_name = usernames[row.user_id]
                    starts_d, ends_d, row_id = row.starts, row.ends, row.pk
                    t = tree
                    transaction.on_commit(
                        lambda tid=team.pk, uid=off_uid, uname=off_name, c=covers, tr=t, sd=starts_d, ed=ends_d, rid=row_id: _queue_cover_notices(
                            tid, uid, uname, c, tr, "cover_started", sd, ed, "start:%s" % rid
                        )
                    )
            else:
                if row.ends is not None and row.ends < today:
                    row.ended_date = now_dt
                    row.save(update_fields=["ended_date", "updated_date"])
                    ended += 1
                    changed = True
                    reloaded.update(usernames.values())
                    TeamActivity.log(
                        team,
                        None,
                        "time_off_ended",
                        user_id=row.user_id,
                        username=usernames[row.user_id],
                        early=False,
                    )
                    if tree is None:
                        tree = TeamFolderTree(team)
                    covers = dict(row.covers or {})
                    off_uid = row.user_id
                    off_name = usernames[row.user_id]
                    starts_d, ends_d, row_id = row.starts, row.ends, row.pk
                    t = tree
                    transaction.on_commit(
                        lambda tid=team.pk, uid=off_uid, uname=off_name, c=covers, tr=t, sd=starts_d, ed=ends_d, rid=row_id: _queue_cover_notices(
                            tid, uid, uname, c, tr, "cover_ended", sd, ed, "end:%s" % rid
                        )
                    )

        rotations = list(
            TeamSchedule.objects.filter(team_id=team.pk, kind=TeamSchedule.KIND_ROTATION).order_by("pk")
        )
        if rotations:
            if tree is None:
                tree = TeamFolderTree(team)
            time_off_map = active_time_off_map(load_active_time_off(team))
            for sched in rotations:
                if sched.team_folder_id not in tree.folders:
                    continue
                assignees_list = sorted(tree.assignees(sched.team_folder_id) & seat_ids)
                plan = schedule_dict(sched, [])
                turn_index, regular, _, _, order = rotation_turn_info(plan, at, assignees_list)
                if not order:
                    continue
                # time_off.py: clear expired early-handoff overrides once their regular boundary passes.
                if sched.turn_override_until and sched.turn_override_until <= now_dt:
                    sched.turn_override_user = None
                    sched.turn_override_until = None
                    sched.save(update_fields=["turn_override_user", "turn_override_until", "updated_date"])
                    changed = True
                if sched.turn_announced is None:
                    sched.turn_announced = turn_index
                    sched.save(update_fields=["turn_announced", "updated_date"])
                    continue
                if turn_index <= sched.turn_announced:
                    continue
                sched.turn_announced = turn_index
                sched.turn_override_user = None
                sched.turn_override_until = None
                sched.save(
                    update_fields=[
                        "turn_announced",
                        "turn_override_user",
                        "turn_override_until",
                        "updated_date",
                    ]
                )
                turns += 1
                changed = True
                viewers = (
                    seat_ids
                    if tree.effective_audience(sched.team_folder_id) is None
                    else (tree.effective_audience(sched.team_folder_id) & seat_ids)
                )
                incoming = apply_time_off(regular, sched.team_folder_id, time_off_map, allowed_ids=viewers)
                folder_path = tree.path(sched.team_folder_id)
                folder_title = (
                    team.name
                    if sched.team_folder_id == tree.root_id
                    else tree.folders[sched.team_folder_id]["title"]
                )
                TeamActivity.log(
                    team,
                    None,
                    "rotation_turned",
                    folder_id=sched.team_folder_id,
                    folder_path=folder_path,
                    to_user_ids=incoming,
                    early=False,
                )
                reloaded.update(seat_viewers(team, tree.effective_audience(sched.team_folder_id)).values())
                from apps.team.notices import KIND_YOUR_TURN, queue_schedule_notice

                for uid in incoming:
                    transaction.on_commit(
                        lambda tid=team.pk, rid=uid, fid=sched.team_folder_id, ftitle=folder_title, fpath=folder_path, ti=turn_index: queue_schedule_notice(
                            team_id=tid,
                            recipient_id=rid,
                            kind=KIND_YOUR_TURN,
                            actor_id=None,
                            folder_id=fid,
                            extra={
                                "folder_title": ftitle,
                                "folder_path": fpath,
                                "early": False,
                            },
                            dedup_key="your_turn:%s:%s:%s" % (fid, ti, rid),
                        )
                    )

        if changed:
            Team.bump_folders_version(team.pk)
            Team.bump_notifications_version(team.pk)
        if reloaded:
            reload_on_commit(reloaded)
    return started, ended, turns
