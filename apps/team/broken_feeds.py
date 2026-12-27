"""Broken feed alerts for teams (Step 19: Alerts and delivery).

Monitors every active team's feeds for two failure modes so a dead feed is never mistaken for a slow news week:
1. Exception outage: feed has has_feed_exception or has_page_exception and has failed for >= 24 hours.
2. Unexpected silence: feed normally publishes reliably (>= 4 stories/month) and has gone silent for at least
   max(7 days, 3 * normal_interval_days).

Alerts once per outage (tracked in TeamBrokenFeedAlert) to:
- folder assignees of the team folder(s) holding the feed,
- the team owner and managers who see the folder, and
- any optional TeamChannels saved in Team.broken_feed_channel_ids.

When a previously alerted feed recovers (no exceptions and healthy/recent activity), its open TeamBrokenFeedAlert
row is marked resolved_date = now so future outages alert again."""

import calendar
import datetime

import redis
from django.conf import settings
from django.db import transaction

from apps.rss_feeds.models import Feed, MFetchHistory
from apps.team.folders import TeamFolderTree, sees, team_seats
from apps.team.models import Team, TeamActivity, TeamBrokenFeedAlert, TeamChannel, TeamFeed, TeamMember

EXCEPTION_HOURS = 24
EXCEPTION_SINCE_TTL_SECONDS = 30 * 24 * 60 * 60
OK_FETCH_CODES = (200, 304)
MIN_SILENT_DAYS = 7
SILENT_INTERVAL_MULTIPLIER = 3.0
MIN_MONTHLY_STORIES_FOR_SILENCE = 4


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def _exception_since_key(feed_id):
    return "team:broken_feed_exc_since:%s" % feed_id


def _dt_unix(dt):
    if dt.tzinfo is not None:
        return int(dt.timestamp())
    return int(calendar.timegm(dt.timetuple()))


def _utc_naive(unix_ts):
    return datetime.datetime.utcfromtimestamp(int(unix_ts))


def _mfetch_consecutive_error_start(feed_id, check_feed=True, check_page=True):
    """Return (oldest_consecutive_error_dt, recovery_cutoff_dt) from MFetchHistory for feed_id.
    recovery_cutoff_dt is set only when every checked history has a successful (200/304) fetch before the current
    error streak, indicating any older Redis first-seen marker belongs to a previous outage."""
    try:
        doc = MFetchHistory.objects(feed_id=feed_id).first()
    except Exception:
        return None, None
    if doc is None:
        return None, None

    histories = []
    if check_feed:
        histories.append(getattr(doc, "feed_fetch_history", None) or [])
    if check_page:
        histories.append(getattr(doc, "page_fetch_history", None) or [])
    if not histories:
        return None, None

    oldest_err = None
    ok_dates = []
    all_have_ok = True
    for history in histories:
        streak_start = None
        streak_ok = None
        for entry in history:
            if not isinstance(entry, (list, tuple)) or len(entry) < 2:
                continue
            fetch_dt, status_code = entry[0], entry[1]
            if not isinstance(fetch_dt, datetime.datetime):
                continue
            if status_code in OK_FETCH_CODES:
                streak_ok = fetch_dt
                break
            streak_start = fetch_dt
        if streak_start is not None:
            if oldest_err is None or streak_start < oldest_err:
                oldest_err = streak_start
        if streak_ok is not None:
            ok_dates.append(streak_ok)
        else:
            all_have_ok = False
    recovery_cutoff = min(ok_dates) if (all_have_ok and ok_dates) else None
    return oldest_err, recovery_cutoff


def _exception_started_at(feed, now):
    """Measure when consecutive fetch exceptions started using MFetchHistory plus a Redis first-seen marker
    (team:broken_feed_exc_since:<feed_id>), never last_story_date."""
    feed_id = getattr(feed, "pk", None)
    has_feed_exc = bool(getattr(feed, "has_feed_exception", False))
    has_page_exc = bool(getattr(feed, "has_page_exception", False))
    if not feed_id:
        return now

    mfetch_start, recovery_cutoff = _mfetch_consecutive_error_start(
        feed_id, check_feed=has_feed_exc, check_page=has_page_exc
    )

    r = _redis()
    key = _exception_since_key(feed_id)
    first_seen = None
    try:
        raw = r.get(key)
        if raw is not None:
            first_seen = _utc_naive(int(raw))
    except Exception:
        first_seen = None

    # broken_feeds.py: discard stale Redis first-seen marker if MFetchHistory shows a 200/304 after it.
    if first_seen is not None and recovery_cutoff is not None and first_seen < recovery_cutoff:
        first_seen = None

    candidates = [dt for dt in (mfetch_start, first_seen) if dt is not None]
    started = min(candidates) if candidates else now
    if started > now:
        started = now

    try:
        started_ts = _dt_unix(started)
        if first_seen is None or started < first_seen:
            r.set(key, str(started_ts), ex=EXCEPTION_SINCE_TTL_SECONDS)
        else:
            r.expire(key, EXCEPTION_SINCE_TTL_SECONDS)
    except Exception:
        pass

    return started


def broken_feed_alerts_enabled(team):
    """Broken feed alerts are ON by default (None -> True) unless disabled."""
    return team is not None and team.broken_feed_alerts is not False


def diagnose_feed(feed, now=None):
    """Inspect a Feed object and return (reason, details) if broken or unusually silent, else (None, None)."""
    now = now or datetime.datetime.now()
    if feed is None:
        return None, None

    # broken_feeds.py: 1. Fetch/parse exceptions lasting >= 24 hours since consecutive exceptions began.
    if getattr(feed, "has_feed_exception", False) or getattr(feed, "has_page_exception", False):
        started = _exception_started_at(feed, now)
        age_hours = max(0.0, (now - started).total_seconds() / 3600.0)
        if age_hours >= EXCEPTION_HOURS:
            return (
                TeamBrokenFeedAlert.REASON_EXCEPTION,
                {
                    "exception_code": getattr(feed, "exception_code", 0) or 0,
                    "has_feed_exception": bool(getattr(feed, "has_feed_exception", False)),
                    "has_page_exception": bool(getattr(feed, "has_page_exception", False)),
                    "hours_failing": int(max(EXCEPTION_HOURS, round(age_hours))),
                },
            )
        return None, None

    # broken_feeds.py: clear any stored exception first-seen marker once the feed recovers.
    feed_id = getattr(feed, "pk", None)
    if feed_id:
        try:
            _redis().delete(_exception_since_key(feed_id))
        except Exception:
            pass

    # broken_feeds.py: 2. Unusual silence past 3x normal publishing interval and >= 7 days.
    monthly = getattr(feed, "average_stories_per_month", 0) or getattr(feed, "stories_last_month", 0) or 0
    last_story = getattr(feed, "last_story_date", None)
    if monthly >= MIN_MONTHLY_STORIES_FOR_SILENCE and last_story is not None:
        normal_interval_days = 30.0 / float(monthly)
        threshold_days = max(float(MIN_SILENT_DAYS), normal_interval_days * SILENT_INTERVAL_MULTIPLIER)
        silent_days = (now - last_story).total_seconds() / 86400.0
        if silent_days >= threshold_days:
            return (
                TeamBrokenFeedAlert.REASON_SILENT,
                {
                    "silent_days": int(round(silent_days)),
                    "expected_interval_days": round(normal_interval_days, 1),
                    "average_stories_per_month": int(monthly),
                },
            )
    return None, None


def _recipients_for_feed(team, tree, feed_id, feed_folders):
    """Folder assignees (plus team owner), or all active teammates who see the folder when unassigned."""
    seats = team_seats(team)
    owner_ids = {uid for uid, _, role in seats if role == TeamMember.ROLE_OWNER}
    seat_ids = {uid for uid, _, _ in seats}
    recipients = set()
    folder_names = []
    first_folder_id = None
    for fid in feed_folders.get(feed_id, ()):
        if fid not in tree.folders:
            continue
        if first_folder_id is None:
            first_folder_id = fid
        path = tree.path(fid)
        if path:
            folder_names.append(path[-1])
        aud = tree.effective_audience(fid)
        folder_assignees = {uid for uid in tree.assignees(fid) if uid in seat_ids and sees(aud, uid)}
        if folder_assignees:
            recipients.update(folder_assignees)
            recipients.update(uid for uid in owner_ids if sees(aud, uid))
        else:
            recipients.update(uid for uid in seat_ids if sees(aud, uid))
    return sorted(recipients), first_folder_id, folder_names


def check_team_broken_feeds(team, now=None):
    """Scan all active team feeds for team, alerting once per new outage and resolving recovered feeds.
    Returns {"alerted": int, "resolved": int}."""
    now = now or datetime.datetime.now()
    result = {"alerted": 0, "resolved": 0}
    if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return result
    if not broken_feed_alerts_enabled(team):
        return result

    team_feeds = list(TeamFeed.objects.filter(team_id=team.pk).values_list("feed_id", "team_folder_id"))
    if not team_feeds:
        return result

    feed_folders = {}
    for feed_id, folder_id in team_feeds:
        feed_folders.setdefault(feed_id, []).append(folder_id)

    feed_ids = sorted(feed_folders)
    feeds = {f.pk: f for f in Feed.objects.filter(pk__in=feed_ids)}
    open_alerts = {
        a.feed_id: a for a in TeamBrokenFeedAlert.objects.filter(team_id=team.pk, resolved_date__isnull=True)
    }

    tree = TeamFolderTree(team)
    from apps.team.notices import KIND_BROKEN_FEED, queue_schedule_notice

    for feed_id in feed_ids:
        feed = feeds.get(feed_id)
        reason, details = diagnose_feed(feed, now=now)
        existing = open_alerts.get(feed_id)

        if reason is None:
            if existing is not None:
                TeamBrokenFeedAlert.objects.filter(pk=existing.pk, resolved_date__isnull=True).update(
                    resolved_date=now
                )
                result["resolved"] += 1
            continue

        if existing is not None:
            continue

        recipients, folder_id, folder_names = _recipients_for_feed(team, tree, feed_id, feed_folders)
        feed_title = (feed.feed_title or feed.feed_address or "Feed #%s" % feed_id)[:200]
        details = dict(details or {}, feed_title=feed_title, folders=folder_names)
        alert = TeamBrokenFeedAlert.objects.create(
            team=team,
            feed_id=feed_id,
            reason=reason,
            alerted_date=now,
            details=details,
        )
        if reason == TeamBrokenFeedAlert.REASON_EXCEPTION:
            summary = "%s has been failing to fetch for %sh" % (feed_title, details.get("hours_failing", 24))
        else:
            summary = "%s has had no new stories for %d days" % (feed_title, details.get("silent_days", 7))

        for uid in recipients:
            queue_schedule_notice(
                team_id=team.pk,
                recipient_id=uid,
                kind=KIND_BROKEN_FEED,
                folder_id=folder_id,
                story_feed_id=feed_id,
                text=summary,
                extra={
                    "feed_id": feed_id,
                    "feed_title": feed_title,
                    "reason": reason,
                    "folder_title": folder_names[0] if folder_names else "",
                },
                dedup_key="broken_feed:%s:%s:%s" % (team.pk, alert.pk, uid),
            )

        # broken_feeds.py: also deliver to optional channels chosen in Team.broken_feed_channel_ids.
        channel_ids = [int(cid) for cid in (team.broken_feed_channel_ids or []) if str(cid).isdigit()]
        if channel_ids:
            from apps.team.channel_posts import queue_alert_post

            for cid in channel_ids:
                queue_alert_post(
                    channel_id=cid,
                    event="broken_feed",
                    title="Broken feed: %s" % feed_title,
                    body=summary,
                    url=feed.feed_link or "",
                    extra={"feed_id": feed_id, "reason": reason, "folders": folder_names},
                )

        TeamActivity.log(
            team,
            None,
            "broken_feed_alerted",
            feed_id=feed_id,
            feed_title=feed_title,
            reason=reason,
        )
        result["alerted"] += 1

    # Resolve open alerts for feeds that were removed from the team.
    removed_ids = [fid for fid in open_alerts if fid not in feed_folders]
    if removed_ids:
        TeamBrokenFeedAlert.objects.filter(
            team_id=team.pk, feed_id__in=removed_ids, resolved_date__isnull=True
        ).update(resolved_date=now)
        result["resolved"] += len(removed_ids)

    return result


def list_broken_feeds(member):
    """Return active unresolved broken feed alerts visible to member."""
    team = member.team
    tree = TeamFolderTree(team)
    visible_feeds = {
        fid
        for fid, fids in _feed_folders_map(team).items()
        if any(
            fid_folder in tree.folders and sees(tree.effective_audience(fid_folder), member.user_id)
            for fid_folder in fids
        )
    }
    rows = TeamBrokenFeedAlert.objects.filter(team_id=team.pk, resolved_date__isnull=True).order_by(
        "-alerted_date"
    )
    items = []
    for row in rows:
        if row.feed_id not in visible_feeds:
            continue
        items.append(
            {
                "id": row.pk,
                "feed_id": row.feed_id,
                "feed_title": (row.details or {}).get("feed_title", ""),
                "reason": row.reason,
                "details": row.details or {},
                "alerted_at": int(row.alerted_date.timestamp()) if row.alerted_date else None,
            }
        )
    return items


def _feed_folders_map(team):
    out = {}
    for feed_id, folder_id in TeamFeed.objects.filter(team_id=team.pk).values_list(
        "feed_id", "team_folder_id"
    ):
        out.setdefault(feed_id, []).append(folder_id)
    return out


def get_alert_settings(member):
    team = member.team
    return {
        "dedup_alerts": team.dedup_alerts is not False,
        "broken_feed_alerts": team.broken_feed_alerts is not False,
        "broken_feed_channel_ids": [int(x) for x in (team.broken_feed_channel_ids or []) if str(x).isdigit()],
        "can_edit": team.status == Team.STATUS_ACTIVE,
        "broken_feeds": list_broken_feeds(member),
    }


def save_alert_settings(member, dedup_alerts=None, broken_feed_alerts=None, broken_feed_channel_ids=None):
    """Any active teammate updates duplicate alert collapsing and broken feed alert preferences."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        updated = []
        if dedup_alerts is not None:
            team.dedup_alerts = bool(dedup_alerts)
            updated.append("dedup_alerts")
        if broken_feed_alerts is not None:
            team.broken_feed_alerts = bool(broken_feed_alerts)
            updated.append("broken_feed_alerts")
        if broken_feed_channel_ids is not None:
            valid_ids = list(
                TeamChannel.objects.filter(team_id=team.pk, pk__in=broken_feed_channel_ids).values_list(
                    "pk", flat=True
                )
            )
            team.broken_feed_channel_ids = sorted(valid_ids)
            updated.append("broken_feed_channel_ids")
        if updated:
            team.save(update_fields=updated)
            TeamActivity.log(
                team,
                member.user,
                "alert_settings_changed",
                dedup_alerts=team.dedup_alerts is not False,
                broken_feed_alerts=team.broken_feed_alerts is not False,
            )
    member.team = team
    return get_alert_settings(member), None
