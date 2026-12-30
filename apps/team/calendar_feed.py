"""Step 25: Live subscribing iCalendar (`.ics` / `webcal://`) feed for team on-duty schedules (Section 19).

Projects up to 90 days of timetable shifts (weekly + dated overrides), rotation turns (with early "Hand it on"
overrides), and Time-off cover substitutions into an RFC 5545 VCALENDAR feed suitable for Google Calendar,
Apple Calendar, and Microsoft Outlook."""

import datetime
import secrets

import pytz
from django.contrib.sites.models import Site
from django.db import transaction
from django.urls import reverse

from apps.team import schedules
from apps.team.folders import TeamFolderTree
from apps.team.models import Team, TeamActivity, TeamMember, TeamSchedule

DEFAULT_CALENDAR_DAYS = 90
MAX_CALENDAR_DAYS = 180


def _domain():
    try:
        return Site.objects.get_current().domain
    except Exception:
        return "newsblur.com"


def ensure_calendar_token(team):
    if team.calendar_token:
        return team.calendar_token
    with transaction.atomic():
        locked = Team.objects.select_for_update().get(pk=team.pk)
        if not locked.calendar_token:
            locked.calendar_token = secrets.token_urlsafe(32)
            locked.save(update_fields=["calendar_token"])
        team.calendar_token = locked.calendar_token
    return team.calendar_token


def rotate_calendar_token(member):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        team.calendar_token = secrets.token_urlsafe(32)
        team.save(update_fields=["calendar_token"])
        TeamActivity.log(team, member.user, "calendar_token_rotated")
    member.team = team
    return get_calendar_feed_info(member), None


def get_calendar_feed_info(member):
    team = member.team
    token = ensure_calendar_token(team)
    path = reverse("team-calendar-ics", kwargs={"token": token})
    dom = _domain()
    https_url = "https://%s%s" % (dom, path)
    webcal_url = "webcal://%s%s" % (dom, path)
    tree = TeamFolderTree(team)
    scheduled_fids = set(
        TeamSchedule.objects.filter(team_id=team.pk).values_list("team_folder_id", flat=True)
    )
    folder_feeds = []
    for fid in sorted(scheduled_fids):
        if fid in tree.folders:
            fpath = tree.path(fid)
            title = fpath[-1] if fpath else team.name
            folder_feeds.append(
                {
                    "folder_id": fid,
                    "title": title,
                    "https_url": "%s?folder_id=%s" % (https_url, fid),
                    "webcal_url": "%s?folder_id=%s" % (webcal_url, fid),
                }
            )
    return {
        "https_url": https_url,
        "webcal_url": webcal_url,
        "folder_feeds": folder_feeds,
        "schedule_count": len(scheduled_fids),
    }


def _ics_escape(text):
    return (
        str(text or "")
        .replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _ics_fold(line):
    """RFC 5545 Section 3.1: fold lines longer than 75 octets using CRLF + single space."""
    encoded = line.encode("utf-8")
    if len(encoded) <= 75:
        return line
    chunks = []
    current = ""
    for ch in line:
        if len((current + ch).encode("utf-8")) > 73:
            chunks.append(current)
            current = " " + ch
        else:
            current += ch
    if current:
        chunks.append(current)
    return "\r\n".join(chunks)


def _fmt_utc(ts):
    dt = datetime.datetime.fromtimestamp(int(ts), tz=pytz.utc)
    return dt.strftime("%Y%m%dT%H%M%SZ")


def _time_off_for_date(open_time_offs, day_iso):
    out = {}
    for row in open_time_offs:
        starts = row.get("starts") or ""
        ends = row.get("ends") or "9999-12-31"
        if starts <= day_iso <= ends:
            out[int(row["user_id"])] = {
                str(k): (int(v) if v else None) for k, v in (row.get("covers") or {}).items()
            }
    return out


def render_team_schedule_ics(team, folder_id=None, days=DEFAULT_CALENDAR_DAYS, start_date=None):
    """Build RFC 5545 VCALENDAR text for `team` (optionally filtered to one `folder_id`)."""
    days_int = max(1, min(MAX_CALENDAR_DAYS, int(days or DEFAULT_CALENDAR_DAYS)))
    tree = TeamFolderTree(team)
    plans = schedules.load_team_schedules(team)
    open_time_offs = schedules.load_open_time_off(team)
    users_map = dict(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", "user__username"
        )
    )
    active_ids = set(users_map.keys())
    today = start_date or datetime.date.today()
    dtstamp = datetime.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")

    cal_name = "%s — On-Duty Schedule" % team.name
    if folder_id and folder_id in tree.folders:
        fpath = tree.path(folder_id)
        cal_name = "%s: %s — On-Duty" % (team.name, fpath[-1] if fpath else team.name)

    events = []
    target_plans = [
        (fid, plan)
        for fid, plan in plans.items()
        if (folder_id is None or fid == folder_id) and fid in tree.folders
    ]

    for fid, plan in sorted(target_plans, key=lambda pair: pair[0]):
        fpath = tree.path(fid)
        folder_title = fpath[-1] if fpath else team.name
        tz = schedules.parse_zone(plan.get("timezone"))
        kind = plan.get("kind")

        if kind == TeamSchedule.KIND_TIMETABLE:
            shifts = plan.get("shifts") or []
            for offset in range(days_int):
                day = today + datetime.timedelta(days=offset)
                day_iso = day.isoformat()
                day_shifts = schedules.timetable_shifts_for_date(shifts, day)
                to_map = _time_off_for_date(open_time_offs, day_iso)
                for idx, sh in enumerate(day_shifts):
                    start_m = int(sh.get("start_minute") or 0)
                    end_m = int(sh.get("end_minute") or 0)
                    start_ts = schedules.localize_minute(tz, day, start_m)
                    end_day = day if end_m > start_m else (day + datetime.timedelta(days=1))
                    end_ts = schedules.localize_minute(tz, end_day, end_m)
                    uids = schedules.apply_time_off([int(sh["user_id"])], fid, to_map, allowed_ids=active_ids)
                    if not uids:
                        continue
                    names = ", ".join(users_map.get(u, "Teammate #%s" % u) for u in uids)
                    uid_str = "nb-shift-%s-%s-%s-%s@newsblur.com" % (team.pk, fid, day_iso, idx)
                    events.append(
                        (
                            uid_str,
                            start_ts,
                            end_ts,
                            "%s: %s on duty" % (folder_title, names),
                            "NewsBlur Team: %s\\nFolder: %s\\nOn duty: %s\\nSchedule timezone: %s"
                            % (team.name, folder_title, names, plan.get("timezone") or "UTC"),
                        )
                    )
        elif kind == TeamSchedule.KIND_ROTATION:
            order = [u for u in (plan.get("turn_order") or []) if u in active_ids]
            if not order:
                continue
            turn_days = max(1, int(plan.get("turn_days") or 7))
            turn_minute = int(plan.get("turn_minute") or schedules.DEFAULT_TURN_MINUTE)
            per_turn = max(1, min(len(order), int(plan.get("per_turn") or 1)))
            anchor_str = plan.get("turn_anchor")
            try:
                anchor_day = datetime.date.fromisoformat(anchor_str) if anchor_str else today
            except ValueError:
                anchor_day = today
            override_uid = plan.get("turn_override_user_id")
            override_until = plan.get("turn_override_until")

            # Align first turn boundary on or before `today`.
            delta_days = (today - anchor_day).days
            first_turn_idx = delta_days // turn_days
            end_horizon = today + datetime.timedelta(days=days_int)
            turn_idx = first_turn_idx
            while True:
                t_start_day = anchor_day + datetime.timedelta(days=turn_idx * turn_days)
                if t_start_day >= end_horizon:
                    break
                t_end_day = t_start_day + datetime.timedelta(days=turn_days)
                start_ts = schedules.localize_minute(tz, t_start_day, turn_minute)
                end_ts = schedules.localize_minute(tz, t_end_day, turn_minute)
                base_pos = (turn_idx * per_turn) % len(order)
                turn_uids = [order[(base_pos + i) % len(order)] for i in range(per_turn)]
                if (
                    override_uid
                    and override_until
                    and start_ts < override_until <= end_ts
                    and override_uid in active_ids
                ):
                    turn_uids = [override_uid]
                to_map = _time_off_for_date(open_time_offs, t_start_day.isoformat())
                effective = (
                    schedules.apply_time_off(turn_uids, fid, to_map, allowed_ids=active_ids) or turn_uids
                )
                names = ", ".join(users_map.get(u, "Teammate #%s" % u) for u in effective)
                uid_str = "nb-rot-%s-%s-%s@newsblur.com" % (team.pk, fid, t_start_day.isoformat())
                events.append(
                    (
                        uid_str,
                        start_ts,
                        end_ts,
                        "%s: %s on duty (rotation)" % (folder_title, names),
                        "NewsBlur Team: %s\\nFolder: %s\\nRotation: %s\\nSchedule timezone: %s"
                        % (team.name, folder_title, names, plan.get("timezone") or "UTC"),
                    )
                )
                turn_idx += 1

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NewsBlur//Team On-Duty Schedule//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:%s" % _ics_escape(cal_name),
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
        "X-PUBLISHED-TTL:PT1H",
    ]
    for uid_str, start_ts, end_ts, summary, desc in events:
        lines.extend(
            [
                "BEGIN:VEVENT",
                "UID:%s" % uid_str,
                "DTSTAMP:%s" % dtstamp,
                "DTSTART:%s" % _fmt_utc(start_ts),
                "DTEND:%s" % _fmt_utc(end_ts),
                "SUMMARY:%s" % _ics_escape(summary),
                "DESCRIPTION:%s" % desc,
                "END:VEVENT",
            ]
        )
    lines.append("END:VCALENDAR")
    return "\r\n".join(_ics_fold(l) for l in lines) + "\r\n"
