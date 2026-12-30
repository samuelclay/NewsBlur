"""Quiet hours (per-teammate and team-wide) and rule active-hours schedules (Step 19: Alerts and delivery).

Rules locked in for Step 19:
- Quiet hours can be set for the whole team (owner/managers) and per teammate (each teammate sets their own).
- Notification rules and keyword alerts can also carry an active-hours schedule (days bitmask Mon=1..Sun=64,
  start_minute..end_minute, timezone), e.g., Mon-Fri 09:00-17:00.
- Stories arriving during quiet hours or outside a rule's active hours are held via apps/notifications/frequency.py
  hold_until and delivered as a summary once the window opens.
- Only unread-story escalations and critical incident channels (PagerDuty, Opsgenie) bypass quiet hours; normal and
  required story alerts wait."""

import calendar
import datetime
import time

import pytz
from django.db import transaction

from apps.team.models import Team, TeamActivity, TeamChannel, TeamMember

MINUTES_PER_DAY = 24 * 60
ALL_DAYS_MASK = 127  # Mon=1 .. Sun=64


def now_unix():
    return int(time.time())


def parse_timezone(tz_name):
    """Return a pytz timezone object for tz_name, or None if invalid."""
    raw = (tz_name or "").strip()
    if not raw:
        return None
    try:
        return pytz.timezone(raw)
    except pytz.UnknownTimeZoneError:
        return None


def _local_dt(at_unix, tz_name):
    tz = parse_timezone(tz_name) or pytz.UTC
    utc_dt = datetime.datetime.utcfromtimestamp(at_unix).replace(tzinfo=pytz.UTC)
    return utc_dt.astimezone(tz), tz


def _to_unix(aware_dt):
    return int(calendar.timegm(aware_dt.astimezone(pytz.UTC).timetuple()))


def _local_minute_dt(tz, local_date, minute):
    """Return timezone-aware datetime for local_date at minute (0..1440), safely handling DST gaps/folds."""
    days_add, rem = divmod(int(minute), MINUTES_PER_DAY)
    target_date = local_date + datetime.timedelta(days=days_add)
    hour, mins = divmod(rem, 60)
    naive = datetime.datetime(target_date.year, target_date.month, target_date.day, hour, mins, 0)
    try:
        return tz.localize(naive, is_dst=None)
    except pytz.NonExistentTimeError:
        return tz.localize(naive + datetime.timedelta(hours=1), is_dst=True)
    except pytz.AmbiguousTimeError:
        return tz.localize(naive, is_dst=False)


def is_in_window(at_unix, start_minute, end_minute, tz_name, days_mask=None):
    """Whether at_unix falls inside [start_minute, end_minute) in tz_name, optionally restricted by days_mask
    (bit 0 = Mon .. bit 6 = Sun). Handles overnight windows where end_minute <= start_minute."""
    if start_minute is None or end_minute is None or start_minute == end_minute:
        return False
    local_dt, _ = _local_dt(at_unix, tz_name)
    cur_min = local_dt.hour * 60 + local_dt.minute
    weekday = local_dt.weekday()  # Mon=0..Sun=6
    mask = ALL_DAYS_MASK if days_mask is None else int(days_mask)
    if mask == 0:
        return False

    if end_minute > start_minute:
        return bool(mask & (1 << weekday)) and start_minute <= cur_min < end_minute

    # quiet_hours.py: overnight window (e.g. 22:00..07:00): evening half belongs to today's bit,
    # morning spillover belongs to yesterday's bit.
    if cur_min >= start_minute and (mask & (1 << weekday)):
        return True
    prev_day = (weekday - 1) % 7
    if cur_min < end_minute and (mask & (1 << prev_day)):
        return True
    return False


def quiet_until_epoch(at_unix, start_minute, end_minute, tz_name):
    """If at_unix is currently inside quiet hours [start_minute, end_minute) in tz_name, return the Unix timestamp
    when quiet hours end; otherwise return None."""
    if start_minute is None or end_minute is None or start_minute == end_minute:
        return None
    if not is_in_window(at_unix, start_minute, end_minute, tz_name):
        return None
    local_dt, tz = _local_dt(at_unix, tz_name)
    cur_min = local_dt.hour * 60 + local_dt.minute
    if end_minute > start_minute:
        end_dt = _local_minute_dt(tz, local_dt.date(), end_minute)
    elif cur_min >= start_minute:
        # Evening portion: ends tomorrow at end_minute.
        end_dt = _local_minute_dt(tz, local_dt.date() + datetime.timedelta(days=1), end_minute)
    else:
        # Morning portion after midnight: ends today at end_minute.
        end_dt = _local_minute_dt(tz, local_dt.date(), end_minute)
    until = _to_unix(end_dt)
    return until if until > at_unix else at_unix + 60


def active_hold_until_epoch(at_unix, active_days, active_start_minute, active_end_minute, active_timezone):
    """For a rule/alert with an active-hours schedule (e.g. Mon-Fri 09:00-17:00): return None if at_unix is currently
    inside active hours (or if no active schedule is set), or the Unix timestamp when the next active window opens.
    """
    if active_start_minute is None or active_end_minute is None or active_start_minute == active_end_minute:
        return None
    mask = ALL_DAYS_MASK if active_days is None else int(active_days)
    if mask == 0:
        return None
    if is_in_window(at_unix, active_start_minute, active_end_minute, active_timezone, days_mask=mask):
        return None
    local_dt, tz = _local_dt(at_unix, active_timezone)
    today = local_dt.date()
    for offset in range(0, 8):
        cand_date = today + datetime.timedelta(days=offset)
        weekday = cand_date.weekday()
        if not (mask & (1 << weekday)):
            continue
        start_dt = _local_minute_dt(tz, cand_date, active_start_minute)
        ts = _to_unix(start_dt)
        if ts > at_unix:
            return ts
    return None


def team_quiet_until(team, at_unix=None):
    """Unix timestamp when team-wide quiet hours end if currently active, else None."""
    if not team or team.quiet_hours_start is None or team.quiet_hours_end is None:
        return None
    ts = now_unix() if at_unix is None else at_unix
    return quiet_until_epoch(
        ts, team.quiet_hours_start, team.quiet_hours_end, team.quiet_hours_timezone or "UTC"
    )


def member_quiet_until(member, at_unix=None):
    """Unix timestamp when a teammate's personal quiet hours end if currently active, else None."""
    if not member or member.quiet_hours_start is None or member.quiet_hours_end is None:
        return None
    ts = now_unix() if at_unix is None else at_unix
    return quiet_until_epoch(
        ts, member.quiet_hours_start, member.quiet_hours_end, member.quiet_hours_timezone or "UTC"
    )


def effective_quiet_until(team, member=None, at_unix=None):
    """Later end timestamp if either team-wide or personal quiet hours are active right now, else None."""
    ts = now_unix() if at_unix is None else at_unix
    t_until = team_quiet_until(team, ts)
    m_until = member_quiet_until(member, ts) if member is not None else None
    if t_until and m_until:
        return max(t_until, m_until)
    return t_until or m_until


def is_critical_channel(channel):
    """PagerDuty and Opsgenie bypass quiet hours per Step 19 design decision."""
    return bool(channel and channel.kind in TeamChannel.CRITICAL_KINDS)


def serialize_window(start_minute, end_minute, timezone):
    if start_minute is None or end_minute is None:
        return None
    return {
        "start_minute": int(start_minute),
        "end_minute": int(end_minute),
        "timezone": timezone or "UTC",
    }


def serialize_active_schedule(days, start_minute, end_minute, timezone):
    if start_minute is None or end_minute is None:
        return None
    return {
        "days": ALL_DAYS_MASK if days is None else int(days),
        "start_minute": int(start_minute),
        "end_minute": int(end_minute),
        "timezone": timezone or "UTC",
    }


def parse_quiet_hours_input(start_raw, end_raw, tz_raw):
    """Validate quiet hours input. Empty start/end clears quiet hours (returns (None, None, None, None))."""
    s_raw = "" if start_raw is None else str(start_raw).strip()
    e_raw = "" if end_raw is None else str(end_raw).strip()
    if s_raw == "" and e_raw == "":
        return None, None, None, None
    try:
        start_m = int(s_raw)
        end_m = int(e_raw)
    except ValueError:
        return None, None, None, "invalid_quiet_hours"
    if not (0 <= start_m < MINUTES_PER_DAY and 0 <= end_m < MINUTES_PER_DAY) or start_m == end_m:
        return None, None, None, "invalid_quiet_hours"
    tz_name = (tz_raw or "UTC").strip()
    if parse_timezone(tz_name) is None:
        return None, None, None, "invalid_timezone"
    return start_m, end_m, tz_name, None


def get_quiet_hours_payload(member):
    team = member.team
    return {
        "team": serialize_window(team.quiet_hours_start, team.quiet_hours_end, team.quiet_hours_timezone),
        "personal": serialize_window(
            member.quiet_hours_start, member.quiet_hours_end, member.quiet_hours_timezone
        ),
        "can_edit_team": team.status == Team.STATUS_ACTIVE,
    }


def save_team_quiet_hours(member, start_raw, end_raw, tz_raw):
    """Any active teammate updates team-wide quiet hours. Returns (payload, None) or (None, reason)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    start_m, end_m, tz_name, err = parse_quiet_hours_input(start_raw, end_raw, tz_raw)
    if err:
        return None, err
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        team.quiet_hours_start = start_m
        team.quiet_hours_end = end_m
        team.quiet_hours_timezone = tz_name
        team.save(update_fields=["quiet_hours_start", "quiet_hours_end", "quiet_hours_timezone"])
        if start_m is not None:
            Team.start_alerts(team.pk)
        TeamActivity.log(
            team,
            member.user,
            "quiet_hours_changed",
            enabled=start_m is not None,
            start_minute=start_m,
            end_minute=end_m,
            timezone=tz_name,
        )
    member.team = team
    return get_quiet_hours_payload(member), None


def save_member_quiet_hours(member, start_raw, end_raw, tz_raw):
    """Any active seat holder updates their own personal quiet hours. Returns (payload, None) or (None, reason)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    start_m, end_m, tz_name, err = parse_quiet_hours_input(start_raw, end_raw, tz_raw)
    if err:
        return None, err
    TeamMember.objects.filter(pk=member.pk).update(
        quiet_hours_start=start_m,
        quiet_hours_end=end_m,
        quiet_hours_timezone=tz_name,
    )
    if start_m is not None:
        Team.start_alerts(member.team_id)
    member.quiet_hours_start = start_m
    member.quiet_hours_end = end_m
    member.quiet_hours_timezone = tz_name
    return get_quiet_hours_payload(member), None
