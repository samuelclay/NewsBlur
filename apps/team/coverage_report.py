"""Weekly coverage report email (apps/team/models.py TeamMember.coverage_report).

Key rules:
- Q11: Sent to owner and managers by default (coverage_report=None); members can opt in, anyone can toggle off via
  POST /team/coverage/report or one-click RFC 8058 unsubscribe URL (/team/coverage/report/off/<token>).
- Q12: Sent Friday at 16:00 (4 PM) in each recipient's local timezone, covering the past 7 days.
- Q8: Teammates currently on Time off are skipped.
- Filters strictly to the folders the recipient sees; personal folders show only stories arrived, never reading.
- Deduplicated per (team, ISO year-week, user) via Redis SET NX so retries never double-send."""

import datetime
import time

import redis
from django.conf import settings
from django.contrib.sites.models import Site
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner
from django.db.models import Q
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext

from apps.team.coverage import READING_PRIVATE, team_coverage
from apps.team.folder_days import (
    COVERAGE_DAYS,
    add_figure,
    empty_figure,
    first_read_summary,
    owner_zone,
    recent_figures,
)
from apps.team.folders import TeamFolderTree, team_seats
from apps.team.grants import _send
from apps.team.models import Team, TeamMember
from apps.team.time_off import is_user_on_time_off
from utils.languages import account_translation

# coverage_report.py: Q12 - Friday (Monday=0 .. Friday=4) at 4 PM in each recipient's local timezone.
REPORT_WEEKDAY = 4
REPORT_HOUR = 16
DEDUP_TTL_SECONDS = 14 * 24 * 60 * 60
TOKEN_SALT = "team-coverage-report-off"
TOKEN_MAX_AGE = 90 * 24 * 60 * 60


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def make_report_off_token(team_id, user_id):
    return TimestampSigner(salt=TOKEN_SALT).sign("%s:%s" % (int(team_id), int(user_id)))


def turn_off_by_token(token):
    """Verify signed one-click token and turn off weekly coverage report for that seat. Returns (team_name, ok)."""
    try:
        raw = TimestampSigner(salt=TOKEN_SALT).unsign(token, max_age=TOKEN_MAX_AGE)
        team_str, user_str = raw.split(":", 1)
        team_id, user_id = int(team_str), int(user_str)
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return None, False
    seat = TeamMember.objects.select_related("team").filter(team_id=team_id, user_id=user_id).first()
    if not seat:
        return None, False
    TeamMember.objects.filter(pk=seat.pk).update(coverage_report=False)
    return seat.team.name, True


def set_coverage_report_pref(member, on):
    """Save the teammate's weekly coverage report preference. Returns the saved bool."""
    val = bool(on)
    TeamMember.objects.filter(pk=member.pk).update(coverage_report=val)
    member.coverage_report = val
    return val


def format_wait(seconds):
    """Short human-readable wait duration for email text/HTML (e.g. '14m', '2h 15m', '1d 4h')."""
    if seconds is None:
        return None
    seconds = max(0, int(seconds))
    if seconds < 60:
        return gettext("<1m")
    minutes = seconds // 60
    if minutes < 60:
        return gettext("%(m)sm") % {"m": minutes}
    hours, rem_m = divmod(minutes, 60)
    if hours < 24:
        return (
            gettext("%(h)sh %(m)sm") % {"h": hours, "m": rem_m} if rem_m else gettext("%(h)sh") % {"h": hours}
        )
    days, rem_h = divmod(hours, 24)
    return gettext("%(d)sd %(h)sh") % {"d": days, "h": rem_h} if rem_h else gettext("%(d)sd") % {"d": days}


def build_report_data(team, member, now=None):
    """Build the weekly coverage report context for one recipient, scoped to folders they see. Returns None when the
    team has no sites and no weekly activity worth reporting."""
    now = int(time.time()) if now is None else int(now)
    cov = team_coverage(team, member, now=now)
    folders = cov["folders"]
    if not any(entry["sites"] for entry in folders):
        return None

    tree = TeamFolderTree(team)
    visible_ids = [entry["id"] for entry in folders]
    shown = set(visible_ids)
    seats = team_seats(team)
    usernames = {uid: uname for uid, uname, _ in seats}

    figures = recent_figures(team, visible_ids)
    totals = empty_figure()
    reader_totals = {}
    first_totals = {}
    folder_rows = []
    attention = []

    for entry in folders:
        fid = entry["id"]
        reading = entry["reading"]
        is_private = reading == READING_PRIVATE
        arrived = read_count = escalations = handoffs = 0
        median_sec = None
        if figures is not None and fid in figures:
            own_fig, whole_fig = figures[fid]
            # coverage_report.py: sum only each folder's own sites into team totals so nested folders don't double-count.
            add_figure(totals, own_fig, reading=not is_private)
            if not is_private:
                for uid_str, cnt in (own_fig.get("reads") or {}).items():
                    reader_totals[int(uid_str)] = reader_totals.get(int(uid_str), 0) + cnt
                for uid_str, cnt in (own_fig.get("first") or {}).items():
                    first_totals[int(uid_str)] = first_totals.get(int(uid_str), 0) + cnt
            display_fig = whole_fig if all(inner in shown for inner in tree.subtree(fid)) else own_fig
            summary = first_read_summary(display_fig)
            arrived = summary["in"]
            read_count = None if is_private else summary["read"]
            median_sec = None if is_private else summary["median_seconds"]
            escalations = 0 if is_private else display_fig.get("escalations", 0)
            handoffs = 0 if is_private else display_fig.get("handoffs", 0)

        label = " / ".join(entry["path"]) if entry["path"] else entry["title"]
        is_slow = bool(entry.get("slow"))
        is_stale = bool(entry.get("stale")) or bool(entry.get("stale_assignees"))
        is_unassigned = bool(entry.get("unassigned"))
        if is_unassigned or is_stale or is_slow:
            attention.append(
                {
                    "title": label,
                    "unassigned": is_unassigned,
                    "stale": is_stale,
                    "slow": is_slow,
                    "median_text": format_wait(median_sec),
                }
            )
        if entry["own_sites"] or arrived:
            folder_rows.append(
                {
                    "title": label,
                    "reading": reading,
                    "in": arrived,
                    "read": read_count,
                    "median_text": format_wait(median_sec),
                    "escalations": escalations,
                    "handoffs": handoffs,
                    "stale": is_stale,
                    "slow": is_slow,
                    "unassigned": is_unassigned,
                }
            )

    summary_total = first_read_summary(totals)
    read_pct = int(round(100.0 * summary_total["read"] / summary_total["in"])) if summary_total["in"] else 0

    readers = [
        {
            "user_id": uid,
            "username": usernames.get(uid, ""),
            "read": cnt,
            "first": first_totals.get(uid, 0),
        }
        for uid, cnt in sorted(reader_totals.items(), key=lambda pair: (-pair[1], pair[0]))
        if uid in usernames
    ]

    through = team.folder_days_through
    if through is None:
        zone = owner_zone(getattr(team.owner.profile, "timezone", None))
        through = datetime.datetime.fromtimestamp(now, zone).date()
    period_start = through - datetime.timedelta(days=COVERAGE_DAYS - 1)

    domain = Site.objects.get_current().domain
    off_token = make_report_off_token(team.pk, member.user_id)
    turn_off_url = "https://%s%s" % (domain, reverse("team-coverage-report-off", args=[off_token]))
    coverage_url = "https://%s/?team_tab=coverage" % domain

    return {
        "team_name": team.name,
        "period_start": period_start,
        "period_end": through,
        "totals": {
            "in": summary_total["in"],
            "read": summary_total["read"],
            "read_pct": read_pct,
            "median_text": format_wait(summary_total["median_seconds"]),
            "escalations": totals.get("escalations", 0),
            "handoffs": totals.get("handoffs", 0),
        },
        "folders": folder_rows,
        "readers": readers[:10],
        "attention": attention[:10],
        "time_off": [item for item in cov.get("time_off", []) if item.get("active")],
        "stale_days": cov["stale_days"],
        "coverage_url": coverage_url,
        "turn_off_url": turn_off_url,
    }


def send_coverage_report_email(team, member, report_data):
    """Render and send one recipient's weekly coverage report with RFC 8058 one-click List-Unsubscribe."""
    user = member.user
    if not user.email:
        return False
    profile = user.profile
    with account_translation(profile):
        data = dict(report_data, user=user, profile=profile)
        text = render_to_string("mail/email_team_coverage_report.txt", data)
        html = render_to_string("mail/email_team_coverage_report.xhtml", data)
        subject = gettext("Weekly coverage report for %(team)s") % {"team": team.name}
    headers = {
        "List-Unsubscribe": "<%s>" % report_data["turn_off_url"],
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }
    _send(profile, subject, text, html, "team_coverage_report", extra_headers=headers)
    return True


def run_coverage_reports(now=None):
    """Hourly beat task: send Friday 4 PM local-time weekly coverage reports to eligible teammates not on Time off.
    Returns number of emails sent."""
    now = int(time.time()) if now is None else int(now)
    r = _redis()
    candidates = list(
        TeamMember.objects.filter(
            status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        )
        .filter(
            Q(coverage_report=True)
            | Q(coverage_report__isnull=True, role__in=(TeamMember.ROLE_OWNER, TeamMember.ROLE_MANAGER))
        )
        .exclude(user__email="")
        .select_related("team__owner__profile", "user__profile")
        .order_by("team_id", "user_id")
    )
    sent = 0
    for member in candidates:
        zone = owner_zone(getattr(member.user.profile, "timezone", None))
        local_now = datetime.datetime.fromtimestamp(now, zone)
        if local_now.weekday() != REPORT_WEEKDAY or local_now.hour != REPORT_HOUR:
            continue
        team = member.team
        if team.schedules_since is not None and is_user_on_time_off(team.pk, member.user_id):
            continue
        iso_year, iso_week, _ = local_now.isocalendar()
        dedup_key = "team:report:%s:%s-W%02d:%s" % (team.pk, iso_year, iso_week, member.user_id)
        if not r.set(dedup_key, 1, nx=True, ex=DEDUP_TTL_SECONDS):
            continue
        report_data = build_report_data(team, member, now=now)
        if not report_data:
            continue
        if send_coverage_report_email(team, member, report_data):
            sent += 1
    return sent
