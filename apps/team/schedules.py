"""Folder schedules (apps/team/models.py TeamSchedule, TeamShift): weekly/dated timetables and rotations among a
folder's assigned teammates, inheritance down the folder tree, time-off substitution, gap calculation, and early
rotation handoff ("Hand it on").

Key rules:
- One timezone per schedule (Q1); clients show local times alongside when they differ.
- Timetables support weekly repeating shifts (days bitmask, bit 0 = Mon .. bit 6 = Sun) PLUS date-specific override
  shifts (date set, days = 0): when any shift exists for a calendar date in the schedule's timezone, those dated
  shifts replace that date's weekly shifts (Q2).
- Overnight shifts (end_minute <= start_minute) wrap past midnight into the next calendar day.
- When nobody is on duty (a timetable gap, or the scheduled person is on Time off with no cover), notifications fall
  back to the folder's effective assignees (Q3), while the UI still sees fallback=True and scheduled=[].
- Early rotation handoff ("Hand it on") is a one-off override (turn_override_user / turn_override_until) until the
  next regular rotation boundary so the regular change day and time never shift.
- Teams with Team.schedules_since == None pay zero queries anywhere."""

import calendar
import datetime
import time

import pytz
from django.db import transaction

from apps.team.folders import FolderReach, TeamFolderTree, reload_on_commit, seat_viewers, sees, team_seats
from apps.team.models import Team, TeamActivity, TeamFolder, TeamSchedule, TeamShift, TeamTimeOff
from apps.team.sites import lock_folder_change

MINUTES_PER_DAY = 24 * 60
MINUTES_PER_WEEK = 7 * MINUTES_PER_DAY
DEFAULT_TURN_MINUTE = 9 * 60
MAX_SCAN_DAYS = 14
SCHEDULE_FOLDER_ACTIONS = (
    "schedule_changed",
    "schedule_removed",
    "rotation_turned",
    "folder_unread_alerted",
)
TIME_OFF_ACTIONS = (
    "time_off_started",
    "time_off_ended",
)


def now_unix():
    return int(time.time())


def parse_zone(name):
    """A pytz timezone for name, falling back to UTC for empty or unknown values."""
    try:
        return pytz.timezone(str(name or "UTC"))
    except pytz.UnknownTimeZoneError:
        return pytz.utc


def valid_zone(name):
    """Canonical timezone name if pytz recognizes it, else None."""
    name = (name or "").strip()
    if name in pytz.all_timezones_set:
        return name
    return None


def _dt_unix(dt):
    """Convert a naive UTC datetime (as Django stores with TIME_ZONE='GMT') to Unix seconds."""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return int(dt.timestamp())
    return int(calendar.timegm(dt.timetuple()))


def _utc_naive(unix_ts):
    if unix_ts is None:
        return None
    return datetime.datetime.utcfromtimestamp(int(unix_ts))


def localize_minute(tz, day, minute):
    """Convert (local calendar date, minute in 0..1440) in tz to Unix seconds, safely handling DST gaps and folds."""
    if minute >= MINUTES_PER_DAY:
        day = day + datetime.timedelta(days=minute // MINUTES_PER_DAY)
        minute = minute % MINUTES_PER_DAY
    naive = datetime.datetime(day.year, day.month, day.day, minute // 60, minute % 60)
    try:
        localized = tz.localize(naive, is_dst=None)
    except pytz.AmbiguousTimeError:
        # schedules.py: fall-back repeated hour; pick standard time (second occurrence) for predictable transitions.
        localized = tz.localize(naive, is_dst=False)
    except pytz.NonExistentTimeError:
        # schedules.py: spring-forward skipped hour; advance by 1 hour to the first valid wall-clock instant.
        localized = tz.localize(naive + datetime.timedelta(hours=1), is_dst=True)
    return int(localized.timestamp())


def active_time_off_map(time_off_rows):
    """Build {off_user_id: {str(folder_id): cover_user_id_or_None}} from active TeamTimeOff rows or dicts."""
    result = {}
    for row in time_off_rows or ():
        if isinstance(row, dict):
            user_id = row["user_id"]
            covers = row.get("covers") or {}
        else:
            user_id = row.user_id
            covers = row.covers or {}
        result[int(user_id)] = {str(fid): (int(cid) if cid else None) for fid, cid in covers.items()}
    return result


def apply_time_off(user_ids, folder_id, time_off_map, allowed_ids=None):
    """Replace any user currently on Time off with their cover for folder_id (if active, allowed, and not off)."""
    if not time_off_map:
        if allowed_ids is None:
            return list(dict.fromkeys(user_ids))
        return [uid for uid in dict.fromkeys(user_ids) if uid in allowed_ids]
    folder_key = str(folder_id) if folder_id is not None else ""
    out = []
    seen = set()
    for uid in user_ids:
        if uid in time_off_map:
            cover_id = time_off_map[uid].get(folder_key)
            if (
                cover_id
                and cover_id not in time_off_map
                and (allowed_ids is None or cover_id in allowed_ids)
                and cover_id not in seen
            ):
                seen.add(cover_id)
                out.append(cover_id)
        else:
            if (allowed_ids is None or uid in allowed_ids) and uid not in seen:
                seen.add(uid)
                out.append(uid)
    return out


def schedule_dict(schedule, shifts=None):
    """Serialize a TeamSchedule (and its shifts) into a compact JSON-safe dict for caching and API payloads."""
    if shifts is None:
        shifts = list(schedule.shifts.all())
    return {
        "id": schedule.pk,
        "folder_id": schedule.team_folder_id,
        "kind": schedule.kind,
        "timezone": schedule.timezone,
        "shifts": [
            {
                "user_id": s.user_id,
                "days": s.days,
                "date": s.date.isoformat() if s.date else None,
                "start_minute": s.start_minute,
                "end_minute": s.end_minute,
            }
            for s in shifts
        ],
        "turn_days": schedule.turn_days,
        "turn_minute": schedule.turn_minute,
        "turn_anchor": schedule.turn_anchor.isoformat() if schedule.turn_anchor else None,
        "turn_order": [int(uid) for uid in (schedule.turn_order or [])],
        "per_turn": schedule.per_turn or 1,
        "turn_override_user_id": schedule.turn_override_user_id,
        "turn_override_until": _dt_unix(schedule.turn_override_until),
    }


def load_team_schedules(team):
    """{folder_id: schedule_dict} for team in 2 queries, or {} with zero queries if team.schedules_since is None."""
    if team.schedules_since is None:
        return {}
    schedules = list(TeamSchedule.objects.filter(team_id=team.pk).order_by("pk"))
    if not schedules:
        return {}
    shifts_by_schedule = {s.pk: [] for s in schedules}
    for shift in TeamShift.objects.filter(schedule_id__in=list(shifts_by_schedule)).order_by(
        "date", "start_minute", "pk"
    ):
        shifts_by_schedule[shift.schedule_id].append(shift)
    return {s.team_folder_id: schedule_dict(s, shifts_by_schedule[s.pk]) for s in schedules}


def load_active_time_off(team):
    """List of active TeamTimeOff dicts (started and not ended), or [] with zero queries when schedules_since is None."""
    if team.schedules_since is None:
        return []
    return [
        {
            "id": row["id"],
            "user_id": row["user_id"],
            "starts": row["starts"].isoformat(),
            "ends": row["ends"].isoformat() if row["ends"] else None,
            "covers": row["covers"] or {},
            "active": True,
        }
        for row in TeamTimeOff.objects.filter(
            team_id=team.pk, started_date__isnull=False, ended_date__isnull=True
        )
        .order_by("starts", "pk")
        .values("id", "user_id", "starts", "ends", "covers")
    ]


def load_open_time_off(team):
    """List of active + upcoming TeamTimeOff dicts (ended_date is None), or [] when schedules_since is None."""
    if team.schedules_since is None:
        return []
    return [
        {
            "id": row["id"],
            "user_id": row["user_id"],
            "starts": row["starts"].isoformat(),
            "ends": row["ends"].isoformat() if row["ends"] else None,
            "covers": row["covers"] or {},
            "active": row["started_date"] is not None,
            "created_by_id": row["created_by_id"],
        }
        for row in TeamTimeOff.objects.filter(team_id=team.pk, ended_date__isnull=True)
        .order_by("starts", "pk")
        .values("id", "user_id", "starts", "ends", "covers", "started_date", "created_by_id")
    ]


def nearest_schedule(tree, plans_by_folder, folder_id):
    """(schedule_folder_id, plan) for the folder's own schedule or nearest ancestor's, else (None, None)."""
    if not plans_by_folder or folder_id is None:
        return None, None
    for chain_id in reversed(tree.chain(folder_id)):
        if chain_id in plans_by_folder:
            return chain_id, plans_by_folder[chain_id]
    return None, None


def timetable_shifts_for_date(shifts, day):
    """Effective shifts for local calendar date day (Q2: any dated shifts on day replace that day's weekly shifts)."""
    day_iso = day.isoformat()
    dated = [s for s in shifts if s.get("date") == day_iso]
    if dated:
        return dated
    bit = 1 << day.weekday()
    return [s for s in shifts if not s.get("date") and (s.get("days", 0) & bit)]


def _timetable_raw_on_duty(plan, assignees_set, at):
    """Raw scheduled user_ids (before time-off substitution) for a timetable at Unix time at."""
    tz = parse_zone(plan.get("timezone"))
    local_dt = datetime.datetime.fromtimestamp(at, tz)
    today = local_dt.date()
    yesterday = today - datetime.timedelta(days=1)
    minute = local_dt.hour * 60 + local_dt.minute
    shifts = plan.get("shifts") or []

    matched = []
    seen = set()
    # schedules.py: overnight wrap from yesterday covers [0, end_minute) today.
    for shift in timetable_shifts_for_date(shifts, yesterday):
        start, end = shift["start_minute"], shift["end_minute"]
        uid = shift["user_id"]
        if end <= start and minute < end and uid in assignees_set and uid not in seen:
            seen.add(uid)
            matched.append(uid)
    # schedules.py: today's shifts cover [start, end) or [start, 1440) when wrapping past midnight.
    for shift in timetable_shifts_for_date(shifts, today):
        start, end = shift["start_minute"], shift["end_minute"]
        uid = shift["user_id"]
        in_shift = (start <= minute < end) if end > start else (minute >= start)
        if in_shift and uid in assignees_set and uid not in seen:
            seen.add(uid)
            matched.append(uid)
    return matched


def _timetable_next_change(plan, assignees_set, at, current_raw):
    """Next Unix timestamp > at when a timetable's raw scheduled user set changes, scanning up to MAX_SCAN_DAYS."""
    tz = parse_zone(plan.get("timezone"))
    local_dt = datetime.datetime.fromtimestamp(at, tz)
    base_day = local_dt.date()
    shifts = plan.get("shifts") or []
    if not shifts or not assignees_set:
        return None
    current_set = set(current_raw)
    candidates = set()
    for offset in range(0, MAX_SCAN_DAYS + 1):
        day = base_day + datetime.timedelta(days=offset)
        prev_day = day - datetime.timedelta(days=1)
        for shift in timetable_shifts_for_date(shifts, prev_day):
            if shift["user_id"] in assignees_set and shift["end_minute"] <= shift["start_minute"]:
                ts = localize_minute(tz, day, shift["end_minute"])
                if ts > at:
                    candidates.add(ts)
        for shift in timetable_shifts_for_date(shifts, day):
            if shift["user_id"] not in assignees_set:
                continue
            start_ts = localize_minute(tz, day, shift["start_minute"])
            if start_ts > at:
                candidates.add(start_ts)
            if shift["end_minute"] > shift["start_minute"]:
                end_ts = localize_minute(tz, day, shift["end_minute"])
                if end_ts > at:
                    candidates.add(end_ts)
            else:
                next_end_ts = localize_minute(tz, day + datetime.timedelta(days=1), shift["end_minute"])
                if next_end_ts > at:
                    candidates.add(next_end_ts)
    for ts in sorted(candidates):
        if set(_timetable_raw_on_duty(plan, assignees_set, ts)) != current_set:
            return ts
    return None


def rotation_turn_info(plan, at, assignees=None):
    """(turn_index, regular_user_ids, boundary_start_unix, boundary_end_unix, active_order) for a rotation at `at`."""
    tz = parse_zone(plan.get("timezone"))
    turn_days = max(1, int(plan.get("turn_days") or TeamSchedule.TURN_DAYS_DEFAULT))
    turn_minute = int(plan.get("turn_minute") if plan.get("turn_minute") is not None else DEFAULT_TURN_MINUTE)
    anchor_str = plan.get("turn_anchor")
    if anchor_str:
        anchor = datetime.date.fromisoformat(anchor_str)
    else:
        anchor = datetime.datetime.fromtimestamp(at, tz).date()

    order = [int(uid) for uid in (plan.get("turn_order") or [])]
    if assignees is not None:
        assignees_set = set(assignees)
        order = [uid for uid in order if uid in assignees_set]
    per_turn = max(1, min(int(plan.get("per_turn") or 1), len(order) or 1))

    local_dt = datetime.datetime.fromtimestamp(at, tz)
    local_date = local_dt.date()
    local_minute = local_dt.hour * 60 + local_dt.minute
    delta_days = (local_date - anchor).days
    effective_days = delta_days - 1 if local_minute < turn_minute else delta_days
    turn_index = effective_days // turn_days

    start_day = anchor + datetime.timedelta(days=turn_index * turn_days)
    end_day = anchor + datetime.timedelta(days=(turn_index + 1) * turn_days)
    boundary_start = localize_minute(tz, start_day, turn_minute)
    boundary_end = localize_minute(tz, end_day, turn_minute)

    if not order:
        return turn_index, [], boundary_start, boundary_end, []
    n = len(order)
    start_pos = (turn_index * per_turn) % n
    regular = [order[(start_pos + i) % n] for i in range(min(per_turn, n))]
    return turn_index, regular, boundary_start, boundary_end, order


def evaluate_duty(plan, folder_id, assignees, at=None, time_off_map=None, viewers=None, include_next=True):
    """Compute who is on duty for folder_id at Unix time `at`, applying active time-off covers and Q3 fallback.

    Pass include_next=False on hot send paths that only need on_duty to skip the up-to-15-day next_change scan.

    Returns dict:
    - scheduled: user_ids actively on shift/turn (after time-off covers)
    - on_duty: effective recipients right now (scheduled if non-empty, else effective_assignees per Q3)
    - fallback: True when scheduled is empty and notifications fall back to effective_assignees
    - next_change: Unix timestamp of next shift/turn boundary, or None
    - next_on_duty: user_ids scheduled immediately after next_change (for handoff notes & Next up)
    - override: True when a rotation's early handoff override is currently active
    - override_until: Unix timestamp when the override expires, or None
    """
    at = now_unix() if at is None else int(at)
    assignees_list = list(dict.fromkeys(assignees))
    assignees_set = set(assignees_list)
    effective_assignees = apply_time_off(assignees_list, folder_id, time_off_map, allowed_ids=viewers)

    if not plan:
        return {
            "scheduled": [],
            "on_duty": effective_assignees,
            "fallback": False,
            "next_change": None,
            "next_on_duty": [],
            "override": False,
            "override_until": None,
        }

    if plan.get("kind") == TeamSchedule.KIND_ROTATION:
        turn_index, regular, _, boundary_end, order = rotation_turn_info(plan, at, assignees_list)
        override_uid = plan.get("turn_override_user_id")
        override_until = plan.get("turn_override_until")
        override_active = bool(
            override_uid
            and override_until
            and at < override_until
            and override_uid in assignees_set
            and (viewers is None or override_uid in viewers)
        )
        if override_active:
            raw_now = [override_uid]
            next_change = override_until
        else:
            raw_now = regular
            next_change = boundary_end if order else None

        scheduled = apply_time_off(raw_now, folder_id, time_off_map, allowed_ids=viewers)
        next_on_duty = []
        if include_next and next_change is not None and order:
            _, next_regular, _, _, _ = rotation_turn_info(plan, next_change + 1, assignees_list)
            next_on_duty = apply_time_off(next_regular, folder_id, time_off_map, allowed_ids=viewers)

        fallback = not scheduled
        return {
            "scheduled": scheduled,
            "on_duty": scheduled if scheduled else effective_assignees,
            "fallback": fallback,
            "next_change": next_change if include_next else None,
            "next_on_duty": next_on_duty,
            "override": override_active,
            "override_until": override_until if override_active else None,
        }

    # schedules.py: timetable
    raw_now = _timetable_raw_on_duty(plan, assignees_set, at)
    scheduled = apply_time_off(raw_now, folder_id, time_off_map, allowed_ids=viewers)
    next_change = None
    next_on_duty = []
    if include_next:
        next_change = _timetable_next_change(plan, assignees_set, at, raw_now)
        if next_change is not None:
            raw_next = _timetable_raw_on_duty(plan, assignees_set, next_change)
            next_on_duty = apply_time_off(raw_next, folder_id, time_off_map, allowed_ids=viewers)
    fallback = not scheduled
    return {
        "scheduled": scheduled,
        "on_duty": scheduled if scheduled else effective_assignees,
        "fallback": fallback,
        "next_change": next_change,
        "next_on_duty": next_on_duty,
        "override": False,
        "override_until": None,
    }


def weekly_gaps_hours(plan, assignees=None):
    """Uncovered hours in a 168-hour repeating week (ignores dated one-off overrides)."""
    if not plan:
        return None
    assignees_set = set(assignees) if assignees is not None else None
    if plan.get("kind") == TeamSchedule.KIND_ROTATION:
        order = plan.get("turn_order") or []
        if assignees_set is not None:
            order = [uid for uid in order if uid in assignees_set]
        return 0.0 if order else 168.0

    intervals = []
    for shift in plan.get("shifts") or []:
        if shift.get("date"):
            continue
        if assignees_set is not None and shift["user_id"] not in assignees_set:
            continue
        days = shift.get("days", 0)
        start, end = shift["start_minute"], shift["end_minute"]
        for day_idx in range(7):
            if not (days & (1 << day_idx)):
                continue
            base = day_idx * MINUTES_PER_DAY
            if end > start:
                intervals.append((base + start, base + end))
            else:
                intervals.append((base + start, base + MINUTES_PER_DAY))
                wrap_base = ((day_idx + 1) % 7) * MINUTES_PER_DAY
                if end > 0:
                    intervals.append((wrap_base, wrap_base + end))
    if not intervals:
        return 168.0
    intervals.sort()
    covered = 0
    cur_start, cur_end = intervals[0]
    for start, end in intervals[1:]:
        if start <= cur_end:
            cur_end = max(cur_end, end)
        else:
            covered += cur_end - cur_start
            cur_start, cur_end = start, end
    covered += cur_end - cur_start
    gap_minutes = max(0, MINUTES_PER_WEEK - covered)
    return round(gap_minutes / 60.0, 1)


def _clean_shifts(raw_shifts, assignees_set):
    """Validate timetable shifts. Returns (cleaned_list, None) or (None, reason)."""
    if not isinstance(raw_shifts, list) or len(raw_shifts) > TeamSchedule.MAX_SHIFTS:
        return None, "invalid_schedule"
    cleaned = []
    for item in raw_shifts:
        if not isinstance(item, dict):
            return None, "invalid_schedule"
        try:
            user_id = int(item["user_id"])
            start_minute = int(item["start_minute"])
            end_minute = int(item["end_minute"])
        except (KeyError, TypeError, ValueError):
            return None, "invalid_schedule"
        if user_id not in assignees_set:
            return None, "schedule_not_assigned"
        if not (0 <= start_minute < MINUTES_PER_DAY) or not (1 <= end_minute <= MINUTES_PER_DAY):
            return None, "invalid_schedule"
        if start_minute == end_minute and not (start_minute == 0 and end_minute == MINUTES_PER_DAY):
            return None, "invalid_schedule"
        date_raw = item.get("date")
        if date_raw:
            try:
                date_val = datetime.date.fromisoformat(str(date_raw).strip())
            except ValueError:
                return None, "invalid_schedule"
            days_val = 0
        else:
            date_val = None
            try:
                days_val = int(item.get("days", 0))
            except (TypeError, ValueError):
                return None, "invalid_schedule"
            if not (1 <= days_val <= 127):
                return None, "invalid_schedule"
        cleaned.append(
            {
                "user_id": user_id,
                "days": days_val,
                "date": date_val,
                "start_minute": start_minute,
                "end_minute": end_minute,
            }
        )
    if not cleaned:
        return None, "invalid_schedule"
    return cleaned, None


def save_schedule(member, folder_id, payload):
    """Create or update a folder's timetable or rotation schedule. Returns (schedule_dict, None) or (None, reason)."""
    kind = (payload.get("kind") or "").strip()
    if kind not in (TeamSchedule.KIND_TIMETABLE, TeamSchedule.KIND_ROTATION):
        return None, "invalid_schedule"
    tz_name = payload.get("timezone")
    if tz_name:
        tz_name = valid_zone(tz_name)
        if not tz_name:
            return None, "invalid_timezone"
    else:
        tz_name = valid_zone(getattr(member.user.profile, "timezone", None)) or "UTC"

    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return None, reason
        reach = FolderReach(team, seat)
        if folder_id is None:
            folder = TeamFolder.root_of(team)
        else:
            folder = TeamFolder.objects.filter(pk=folder_id, team_id=team.pk).first()
            if not folder or not reach.folder(folder.pk):
                return None, "not_found"
        tree = reach.tree or TeamFolderTree(team)
        seat_ids = {user_id for user_id, _, _ in team_seats(team)}
        assignees_set = tree.assignees(folder.pk) & seat_ids

        shifts_cleaned = []
        turn_days = None
        turn_minute = None
        turn_anchor = None
        turn_order = []
        per_turn = 1
        turn_announced = None

        if kind == TeamSchedule.KIND_TIMETABLE:
            shifts_cleaned, err = _clean_shifts(payload.get("shifts"), assignees_set)
            if err:
                return None, err
        else:
            try:
                turn_days = int(payload.get("turn_days", TeamSchedule.TURN_DAYS_DEFAULT))
                turn_minute = int(payload.get("turn_minute", DEFAULT_TURN_MINUTE))
                per_turn = int(payload.get("per_turn", 1))
            except (TypeError, ValueError):
                return None, "invalid_schedule"
            if not (TeamSchedule.TURN_DAYS_MIN <= turn_days <= TeamSchedule.TURN_DAYS_MAX):
                return None, "invalid_schedule"
            if not (0 <= turn_minute < MINUTES_PER_DAY):
                return None, "invalid_schedule"
            if not (TeamSchedule.PER_TURN_MIN <= per_turn <= TeamSchedule.PER_TURN_MAX):
                return None, "invalid_schedule"
            anchor_raw = payload.get("turn_anchor")
            if anchor_raw:
                try:
                    turn_anchor = datetime.date.fromisoformat(str(anchor_raw).strip())
                except ValueError:
                    return None, "invalid_schedule"
            else:
                tz = parse_zone(tz_name)
                turn_anchor = datetime.datetime.fromtimestamp(now_unix(), tz).date()
            raw_order = payload.get("turn_order")
            if not isinstance(raw_order, list) or not raw_order:
                return None, "invalid_schedule"
            try:
                turn_order = list(dict.fromkeys(int(uid) for uid in raw_order))
            except (TypeError, ValueError):
                return None, "invalid_schedule"
            if not set(turn_order) <= assignees_set:
                return None, "schedule_not_assigned"
            per_turn = min(per_turn, len(turn_order))
            # schedules.py: initialize turn_announced to the current turn index so saving doesn't immediately spam a
            # rotation_turned notice; the beat task announces when the next turn starts.
            preview_plan = {
                "kind": kind,
                "timezone": tz_name,
                "turn_days": turn_days,
                "turn_minute": turn_minute,
                "turn_anchor": turn_anchor.isoformat(),
                "turn_order": turn_order,
                "per_turn": per_turn,
            }
            turn_announced, _, _, _, _ = rotation_turn_info(preview_plan, now_unix(), turn_order)

        schedule = TeamSchedule.objects.filter(team_folder_id=folder.pk).first()
        if schedule is None:
            schedule = TeamSchedule(
                team=team,
                team_folder=folder,
                created_by=seat.user,
            )
        schedule.kind = kind
        schedule.timezone = tz_name
        schedule.turn_days = turn_days
        schedule.turn_minute = turn_minute
        schedule.turn_anchor = turn_anchor
        schedule.turn_order = turn_order
        schedule.per_turn = per_turn
        schedule.turn_announced = turn_announced
        schedule.turn_override_user = None
        schedule.turn_override_until = None
        schedule.updated_by = seat.user
        schedule.save()

        TeamShift.objects.filter(schedule=schedule).delete()
        shift_objs = []
        if shifts_cleaned:
            shift_objs = TeamShift.objects.bulk_create(
                [
                    TeamShift(
                        schedule=schedule,
                        user_id=item["user_id"],
                        days=item["days"],
                        date=item["date"],
                        start_minute=item["start_minute"],
                        end_minute=item["end_minute"],
                    )
                    for item in shifts_cleaned
                ]
            )

        Team.start_schedules(team.pk)
        Team.bump_folders_version(team.pk)
        Team.bump_notifications_version(team.pk)
        TeamActivity.log(
            team,
            seat.user,
            "schedule_changed",
            folder_id=folder.pk,
            folder_path=tree.path(folder.pk),
            kind=kind,
            timezone=tz_name,
        )
        reload_on_commit(seat_viewers(team, tree.effective_audience(folder.pk)).values())
        data = schedule_dict(schedule, shift_objs)
    return data, None


def delete_schedule(member, folder_id):
    """Delete a folder's schedule. Returns a failure reason or None."""
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return reason
        reach = FolderReach(team, seat)
        if folder_id is None:
            folder = TeamFolder.objects.filter(team_id=team.pk, parent__isnull=True).first()
        else:
            folder = TeamFolder.objects.filter(pk=folder_id, team_id=team.pk).first()
        if not folder or not reach.folder(folder.pk):
            return "not_found"
        schedule = TeamSchedule.objects.filter(team_folder_id=folder.pk).first()
        if not schedule:
            return None
        kind = schedule.kind
        schedule.delete()
        tree = reach.tree or TeamFolderTree(team)
        Team.bump_folders_version(team.pk)
        Team.bump_notifications_version(team.pk)
        TeamActivity.log(
            team,
            seat.user,
            "schedule_removed",
            folder_id=folder.pk,
            folder_path=tree.path(folder.pk),
            kind=kind,
        )
        reload_on_commit(seat_viewers(team, tree.effective_audience(folder.pk)).values())
    return None


def hand_on_rotation(member, folder_id, to_user_id=None, at=None):
    """Hand a folder's rotation turn on early ("Hand it on") as a one-off override until the next regular rotation
    change, so the regular change day and time never shift. Allowed for whoever is currently on duty or anyone who
    can edit folders. Returns (schedule_dict, None) or (None, reason)."""
    at = now_unix() if at is None else int(at)
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=member.team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, "team_inactive"
        seat = team.members.select_related("user").filter(pk=member.pk, status="active").first()
        if not seat:
            return None, "not_found"
        tree = TeamFolderTree(team)
        if folder_id not in tree.folders or not sees(tree.effective_audience(folder_id), seat.user_id):
            return None, "not_found"
        plans = load_team_schedules(team)
        sched_folder_id, plan = nearest_schedule(tree, plans, folder_id)
        if not plan or plan["kind"] != TeamSchedule.KIND_ROTATION:
            return None, "schedule_not_rotation"

        seat_ids = {user_id for user_id, _, _ in team_seats(team)}
        assignees_list = sorted(tree.assignees(sched_folder_id) & seat_ids)
        viewers = (
            seat_ids
            if tree.effective_audience(sched_folder_id) is None
            else (tree.effective_audience(sched_folder_id) & seat_ids)
        )
        time_off_map = active_time_off_map(load_active_time_off(team))
        duty = evaluate_duty(
            plan, sched_folder_id, assignees_list, at=at, time_off_map=time_off_map, viewers=viewers
        )

        if not seat.can_edit_folders(team) and seat.user_id not in duty["on_duty"]:
            return None, "not_allowed"

        _, _, _, boundary_end, order = rotation_turn_info(plan, at, assignees_list)
        if len(order) < 2:
            return None, "schedule_no_next_person"

        if to_user_id is not None:
            if to_user_id not in order:
                return None, "schedule_not_assigned"
            target_id = to_user_id
        else:
            current_first = duty["scheduled"][0] if duty["scheduled"] else order[0]
            if current_first in order:
                idx = order.index(current_first)
                target_id = order[(idx + 1) % len(order)]
            else:
                target_id = order[0]
        if duty["scheduled"] == [target_id]:
            return None, "schedule_already_on_duty"

        schedule = TeamSchedule.objects.get(pk=plan["id"])
        schedule.turn_override_user_id = target_id
        schedule.turn_override_until = _utc_naive(boundary_end)
        schedule.updated_by = seat.user
        schedule.save(
            update_fields=["turn_override_user", "turn_override_until", "updated_by", "updated_date"]
        )

        Team.bump_folders_version(team.pk)
        Team.bump_notifications_version(team.pk)
        folder_path = tree.path(sched_folder_id)
        TeamActivity.log(
            team,
            seat.user,
            "rotation_turned",
            folder_id=sched_folder_id,
            folder_path=folder_path,
            from_user_ids=duty["scheduled"],
            to_user_ids=[target_id],
            early=True,
            until=boundary_end,
        )
        reload_on_commit(seat_viewers(team, tree.effective_audience(sched_folder_id)).values())

        if target_id != seat.user_id:
            from apps.team.notices import KIND_YOUR_TURN, queue_schedule_notice

            team_id = team.pk
            actor_id = seat.user_id
            folder_title = (
                team.name if sched_folder_id == tree.root_id else tree.folders[sched_folder_id]["title"]
            )
            transaction.on_commit(
                lambda: queue_schedule_notice(
                    team_id=team_id,
                    recipient_id=target_id,
                    kind=KIND_YOUR_TURN,
                    actor_id=actor_id,
                    folder_id=sched_folder_id,
                    extra={
                        "folder_title": folder_title,
                        "folder_path": folder_path,
                        "early": True,
                        "until": boundary_end,
                    },
                    dedup_key="your_turn_early:%s:%s:%s" % (sched_folder_id, target_id, at),
                )
            )
        data = schedule_dict(schedule, [])
    return data, None


def prune_removed_assignees(team, folder_id, kept_user_ids):
    """Drop shifts and rotation entries for teammates removed from folder_id's assignees. Zero queries when
    team.schedules_since is None."""
    if team.schedules_since is None:
        return
    schedule = TeamSchedule.objects.filter(team_id=team.pk, team_folder_id=folder_id).first()
    if not schedule:
        return
    kept = set(kept_user_ids)
    changed = False
    if schedule.kind == TeamSchedule.KIND_TIMETABLE:
        deleted, _ = TeamShift.objects.filter(schedule=schedule).exclude(user_id__in=kept).delete()
        changed = bool(deleted)
    else:
        new_order = [int(uid) for uid in (schedule.turn_order or []) if int(uid) in kept]
        update_fields = []
        if new_order != (schedule.turn_order or []):
            schedule.turn_order = new_order
            schedule.per_turn = max(1, min(schedule.per_turn or 1, len(new_order) or 1))
            update_fields.extend(["turn_order", "per_turn"])
        if schedule.turn_override_user_id and schedule.turn_override_user_id not in kept:
            schedule.turn_override_user_id = None
            schedule.turn_override_until = None
            update_fields.extend(["turn_override_user", "turn_override_until"])
        if update_fields:
            schedule.save(update_fields=update_fields + ["updated_date"])
            changed = True
    if changed:
        Team.bump_notifications_version(team.pk)


def cleanup_departed_member_schedules(team_id, user_id):
    """Remove a departed teammate from every shift, rotation, and unread alert on the team. Call under team lock."""
    from apps.team.models import TeamFolderAlert

    TeamFolderAlert.objects.filter(team_folder__team_id=team_id, user_id=user_id).delete()
    if not Team.objects.filter(pk=team_id, schedules_since__isnull=False).exists():
        return
    TeamShift.objects.filter(schedule__team_id=team_id, user_id=user_id).delete()
    for schedule in TeamSchedule.objects.filter(team_id=team_id, kind=TeamSchedule.KIND_ROTATION):
        new_order = [int(uid) for uid in (schedule.turn_order or []) if int(uid) != user_id]
        update_fields = []
        if new_order != (schedule.turn_order or []):
            schedule.turn_order = new_order
            schedule.per_turn = max(1, min(schedule.per_turn or 1, len(new_order) or 1))
            update_fields.extend(["turn_order", "per_turn"])
        if schedule.turn_override_user_id == user_id:
            schedule.turn_override_user_id = None
            schedule.turn_override_until = None
            update_fields.extend(["turn_override_user", "turn_override_until"])
        if update_fields:
            schedule.save(update_fields=update_fields + ["updated_date"])
    Team.bump_notifications_version(team_id)


def schedule_records(queryset):
    """Snapshot TeamSchedule rows (with shifts) for Reorganize with AI undo (apps/team/reorganize.py)."""
    schedules = list(queryset)
    if not schedules:
        return []
    shifts_by_id = {s.pk: [] for s in schedules}
    for shift in TeamShift.objects.filter(schedule_id__in=list(shifts_by_id)).order_by("pk"):
        shifts_by_id[shift.schedule_id].append(
            {
                "user_id": shift.user_id,
                "days": shift.days,
                "date": shift.date.isoformat() if shift.date else None,
                "start_minute": shift.start_minute,
                "end_minute": shift.end_minute,
            }
        )
    return [
        {
            "id": s.pk,
            "team_folder_id": s.team_folder_id,
            "kind": s.kind,
            "timezone": s.timezone,
            "turn_days": s.turn_days,
            "turn_minute": s.turn_minute,
            "turn_anchor": s.turn_anchor.isoformat() if s.turn_anchor else None,
            "turn_order": list(s.turn_order or []),
            "per_turn": s.per_turn,
            "turn_announced": s.turn_announced,
            "shifts": shifts_by_id[s.pk],
        }
        for s in schedules
    ]


def remake_schedule(team_id, record, existing_users):
    """Recreate a TeamSchedule from schedule_records during Reorganize with AI undo."""
    if TeamSchedule.objects.filter(team_folder_id=record["team_folder_id"]).exists():
        return
    schedule = TeamSchedule.objects.create(
        team_id=team_id,
        team_folder_id=record["team_folder_id"],
        kind=record["kind"],
        timezone=record["timezone"],
        turn_days=record["turn_days"],
        turn_minute=record["turn_minute"],
        turn_anchor=datetime.date.fromisoformat(record["turn_anchor"]) if record["turn_anchor"] else None,
        turn_order=[uid for uid in record["turn_order"] if uid in existing_users],
        per_turn=record["per_turn"] or 1,
        turn_announced=record["turn_announced"],
    )
    shifts = [
        TeamShift(
            schedule=schedule,
            user_id=s["user_id"],
            days=s["days"],
            date=datetime.date.fromisoformat(s["date"]) if s["date"] else None,
            start_minute=s["start_minute"],
            end_minute=s["end_minute"],
        )
        for s in record["shifts"]
        if s["user_id"] in existing_users
    ]
    if shifts:
        TeamShift.objects.bulk_create(shifts)
