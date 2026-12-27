"""Team keyword and spike alerts (Step 19: Alerts and delivery).

Dedicated team-wide (or folder-scoped) keyword alert rules (TeamKeywordAlert):
- Matches phrase (case-insensitive substring) or regex across chosen story fields (title, text, tags, author).
- Optional spike detection: when spike_count >= 2, records matched stories in a sliding Redis sorted set of
  spike_window_minutes and fires ONE spike alert once the threshold is reached (respecting spike_cooldown_minutes).
- Normal keyword alerts respect Team.dedup_alerts (alert_dedup.py), active-hours schedules, and quiet hours (except
  critical channels like PagerDuty/Opsgenie, which bypass quiet hours).
- Teams with Team.alerts_since == None pay zero queries during feed fetches."""

import datetime
import html
import time

import redis
import regex
from bs4 import BeautifulSoup
from django.conf import settings
from django.db import transaction

from apps.team import alert_dedup, quiet_hours
from apps.team.folders import TeamFolderTree, sees, team_seats
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamKeywordAlert,
    TeamMember,
    TeamNotificationRule,
)
from apps.team.notify_rules import rules_changed
from utils import log as logging

MAX_ALERTS_PER_TEAM = 50
MAX_QUERY_LENGTH = 300
MAX_NAME_LENGTH = 120
MAX_HAYSTACK_CHARS = 20000
REGEX_TIMEOUT_SECONDS = 0.05
DEFAULT_MATCH_FIELDS = ("title", "text")
VALID_MATCH_FIELDS = set(TeamKeywordAlert.MATCH_FIELDS)


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def _spike_key(alert_id):
    return "team:kw_spike:%s" % alert_id


def _spike_cooldown_key(alert_id):
    return "team:kw_spike_cd:%s" % alert_id


def _story_field_text(story, field):
    if isinstance(story, dict):
        if field == "title":
            text = html.unescape(story.get("story_title") or "")
        elif field == "text":
            raw = (story.get("story_content") or "")[: MAX_HAYSTACK_CHARS * 4]
            text = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
        elif field == "tags":
            text = " ".join(str(t) for t in (story.get("story_tags") or ()))
        elif field == "author":
            text = story.get("story_authors") or story.get("story_author_name") or ""
        else:
            text = ""
    else:
        if field == "title":
            text = html.unescape(getattr(story, "story_title", "") or "")
        elif field == "text":
            raw = (getattr(story, "story_content", "") or "")[: MAX_HAYSTACK_CHARS * 4]
            text = BeautifulSoup(raw, "lxml").get_text(" ", strip=True) if "<" in raw else raw
        elif field == "tags":
            text = " ".join(str(t) for t in (getattr(story, "story_tags", None) or ()))
        elif field == "author":
            text = getattr(story, "story_author_name", "") or ""
        else:
            text = ""
    return text[:MAX_HAYSTACK_CHARS]


def compile_query(query, is_regex=False):
    """Validate and compile a keyword or regex query with the timeout-capable regex engine.
    Returns (compiled_regex, None) or (None, reason)."""
    clean = (query or "").strip()
    if not clean or len(clean) > MAX_QUERY_LENGTH:
        return None, "invalid_keyword_alert"
    if is_regex:
        try:
            return regex.compile(clean, regex.IGNORECASE), None
        except regex.error:
            return None, "invalid_regex"
    return regex.compile(regex.escape(clean), regex.IGNORECASE), None


def match_story(alert, story, compiled=None):
    """Return True if story matches alert's query in any of alert.match_fields, capping haystack length and
    regex execution time so pathological user patterns can never hang a notifications worker."""
    if compiled is None:
        compiled, err = compile_query(alert.query, alert.is_regex)
        if err or compiled is None:
            return False
    fields = [f for f in (alert.match_fields or DEFAULT_MATCH_FIELDS) if f in VALID_MATCH_FIELDS]
    if not fields:
        fields = list(DEFAULT_MATCH_FIELDS)
    for field in fields:
        haystack = _story_field_text(story, field)[:MAX_HAYSTACK_CHARS]
        if not haystack:
            continue
        try:
            if compiled.search(haystack, timeout=REGEX_TIMEOUT_SECONDS):
                return True
        except TimeoutError:
            # keyword_alerts.py: abort pathological backtracking so the notifications worker stays responsive.
            logging.info(
                " ---> ~FRTeam keyword alert ~SB%s~SN regex timed out on %s"
                % (getattr(alert, "pk", "?"), field)
            )
            return False
    return False


def _record_spike_match(alert, story_hash, now_ts=None):
    """Record a match in the alert's sliding window. Returns (triggered_count, sample_hashes) if spike threshold is
    met and cooldown is not active, else (0, [])."""
    ts = int(time.time()) if now_ts is None else int(now_ts)
    window_sec = max(5, int(alert.spike_window_minutes or 60)) * 60
    threshold = max(2, int(alert.spike_count or 2))
    cooldown_sec = max(5, int(alert.spike_cooldown_minutes or 60)) * 60
    r = _redis()
    skey = _spike_key(alert.pk)
    cdkey = _spike_cooldown_key(alert.pk)

    pipe = r.pipeline(transaction=False)
    pipe.zadd(skey, {story_hash: ts})
    pipe.zremrangebyscore(skey, "-inf", ts - window_sec)
    pipe.expire(skey, window_sec + 300)
    pipe.zcard(skey)
    results = pipe.execute()
    count = int(results[3] or 0)
    if count < threshold:
        return 0, []
    # Atomic cooldown check so concurrent fetches never double-fire a spike alert.
    if not r.set(cdkey, str(ts), ex=cooldown_sec, nx=True):
        return 0, []
    sample_raw = r.zrevrange(skey, 0, 4)
    samples = [s.decode("utf-8", errors="ignore") if isinstance(s, bytes) else str(s) for s in sample_raw]
    return count, samples


def _alert_recipients(team, tree, alert, feed_folders, at_unix):
    """Resolve active seat user_ids targeted by alert, honoring folder visibility, audience, on-duty, and Time off."""
    if alert.audience == TeamKeywordAlert.AUDIENCE_NONE:
        return []
    seats = team_seats(team)
    seat_ids = {uid for uid, _, _ in seats}

    # Determine which folders scope this alert.
    if alert.team_folder_id:
        scope_folders = [alert.team_folder_id] if alert.team_folder_id in tree.folders else []
    else:
        scope_folders = [fid for fid in feed_folders if fid in tree.folders]

    viewers = set()
    assignees = set()
    for fid in scope_folders:
        aud = tree.effective_audience(fid)
        for uid in seat_ids:
            if sees(aud, uid):
                viewers.add(uid)
        for uid in tree.assignees(fid):
            if uid in viewers:
                assignees.add(uid)
    if not viewers:
        return []

    if alert.audience == TeamNotificationRule.AUDIENCE_CHOSEN:
        targets = [uid for uid in (alert.user_ids or []) if uid in viewers]
    elif alert.audience == TeamNotificationRule.AUDIENCE_ASSIGNED:
        targets = sorted(assignees)
    elif alert.audience == TeamNotificationRule.AUDIENCE_ON_DUTY:
        from apps.team.schedules import (
            active_time_off_map,
            evaluate_duty,
            load_active_time_off,
            load_team_schedules,
            nearest_schedule,
        )

        schedules = load_team_schedules(team) if team.schedules_since is not None else {}
        tmap = active_time_off_map(load_active_time_off(team)) if team.schedules_since is not None else {}
        on_duty = set()
        for fid in scope_folders:
            sched_fid, plan = nearest_schedule(tree, schedules, fid)
            eff_fid = sched_fid or fid
            duty = evaluate_duty(
                plan,
                eff_fid,
                sorted(tree.assignees(eff_fid)),
                at=at_unix,
                time_off_map=tmap,
                viewers=viewers,
                include_next=False,
            )
            on_duty.update(duty["on_duty"])
        targets = sorted(uid for uid in on_duty if uid in viewers)
    else:
        targets = sorted(viewers)

    # Exclude teammates on Time off (Q8).
    if team.schedules_since is not None and targets:
        from apps.team.schedules import active_time_off_map, load_active_time_off

        off = set(active_time_off_map(load_active_time_off(team)))
        targets = [uid for uid in targets if uid not in off]
    return targets


def _folder_subtree_ids(tree, root_folder_id):
    if root_folder_id not in tree.folders:
        return set()
    out = {root_folder_id}
    stack = [root_folder_id]
    while stack:
        cur = stack.pop()
        for child_id in tree.children.get(cur, ()):
            if child_id not in out:
                out.add(child_id)
                stack.append(child_id)
    return out


def keyword_alert_feeds(team):
    """Feed ids on team watched by at least one enabled TeamKeywordAlert (for notification marker sync)."""
    if not team or team.status != Team.STATUS_ACTIVE or team.alerts_since is None:
        return set()
    alerts = list(
        TeamKeywordAlert.objects.filter(team_id=team.pk, enabled=True).values_list(
            "team_folder_id", flat=True
        )
    )
    if not alerts:
        return set()
    tree = TeamFolderTree(team)
    feeds_of = tree.feeds_of()
    watched = set()
    for folder_id in alerts:
        if folder_id is None:
            for fids in feeds_of.values():
                watched.update(fids)
            return watched
        for fid in _folder_subtree_ids(tree, folder_id):
            watched.update(feeds_of.get(fid, ()))
    return watched


def evaluate_keyword_alerts(team, feed, stories, now_ts=None):
    """Evaluate all enabled TeamKeywordAlert rules on team for a fetch's new stories.
    Returns count of alert deliveries queued (teammate notices + channel posts)."""
    if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return 0
    if team.alerts_since is None or not stories:
        return 0

    alerts = list(TeamKeywordAlert.objects.filter(team_id=team.pk, enabled=True).order_by("pk"))
    if not alerts:
        return 0

    ts = int(time.time()) if now_ts is None else int(now_ts)
    tree = TeamFolderTree(team)
    feeds_of = tree.feeds_of()
    feed_folders = [fid for fid, fids in feeds_of.items() if feed.pk in fids]
    if not feed_folders:
        return 0

    # Preload channels referenced by alerts so we can distinguish critical channels (PagerDuty/Opsgenie).
    all_channel_ids = {int(cid) for a in alerts for cid in (a.channel_ids or []) if str(cid).isdigit()}
    channels_by_id = (
        {c.pk: c for c in TeamChannel.objects.filter(team_id=team.pk, pk__in=all_channel_ids)}
        if all_channel_ids
        else {}
    )
    members_by_uid = {
        m.user_id: m for m in TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
    }

    from apps.team.channel_posts import queue_alert_post
    from apps.team.notices import KIND_KEYWORD_ALERT, KIND_SPIKE_ALERT, queue_schedule_notice

    use_dedup = alert_dedup.dedup_enabled(team)
    team_quiet = quiet_hours.team_quiet_until(team, ts)
    queued = 0

    for alert in alerts:
        # Check folder scope if restricted to a folder subtree.
        if alert.team_folder_id:
            allowed_folders = _folder_subtree_ids(tree, alert.team_folder_id)
            if not (allowed_folders & set(feed_folders)):
                continue

        # Check active-hours schedule on the alert (if outside active hours, non-critical delivery pauses).
        outside_active = (
            quiet_hours.active_hold_until_epoch(
                ts,
                alert.active_days,
                alert.active_start_minute,
                alert.active_end_minute,
                alert.active_timezone,
            )
            is not None
        )

        compiled, err = compile_query(alert.query, alert.is_regex)
        if err or compiled is None:
            continue

        matched_stories = [s for s in stories if match_story(alert, s, compiled=compiled)]
        if not matched_stories:
            continue

        recipients = _alert_recipients(team, tree, alert, feed_folders, ts)
        alert_channels = [
            channels_by_id[int(cid)]
            for cid in (alert.channel_ids or [])
            if str(cid).isdigit() and int(cid) in channels_by_id
        ]

        is_spike = bool(alert.spike_count and alert.spike_count >= 2)
        if is_spike:
            for story in matched_stories:
                story_hash = story.get("story_hash") if isinstance(story, dict) else story.story_hash
                count, samples = _record_spike_match(alert, story_hash, now_ts=ts)
                if not count:
                    continue
                story_title = (
                    story.get("story_title") if isinstance(story, dict) else story.story_title
                ) or ""
                story_url = (
                    story.get("story_permalink") if isinstance(story, dict) else story.story_permalink
                ) or ""
                headline = 'Spike alert "%s": %d stories in %d min' % (
                    alert.name,
                    count,
                    int(alert.spike_window_minutes or 60),
                )
                TeamKeywordAlert.objects.filter(pk=alert.pk).update(
                    last_triggered_date=datetime.datetime.now()
                )
                if not outside_active:
                    for uid in recipients:
                        member = members_by_uid.get(uid)
                        if quiet_hours.effective_quiet_until(team, member, ts):
                            continue
                        queue_schedule_notice(
                            team_id=team.pk,
                            recipient_id=uid,
                            kind=KIND_SPIKE_ALERT,
                            folder_id=alert.team_folder_id or feed_folders[0],
                            story_hash=story_hash,
                            story_feed_id=feed.pk,
                            text=headline,
                            extra={
                                "alert_id": alert.pk,
                                "alert_name": alert.name,
                                "query": alert.query,
                                "count": count,
                                "window_minutes": int(alert.spike_window_minutes or 60),
                                "story_title": story_title,
                            },
                            dedup_key="spike:%s:%s:%s" % (alert.pk, ts // 60, uid),
                        )
                        queued += 1
                for ch in alert_channels:
                    # Critical channels (PagerDuty, Opsgenie) bypass quiet hours (Q2).
                    if not quiet_hours.is_critical_channel(ch) and (outside_active or team_quiet):
                        continue
                    queue_alert_post(
                        channel_id=ch.pk,
                        event="spike",
                        title=headline,
                        body="%s (%s)" % (html.unescape(story_title), feed.feed_title or ""),
                        url=story_url,
                        story_hash=story_hash,
                        extra={
                            "alert_id": alert.pk,
                            "alert_name": alert.name,
                            "query": alert.query,
                            "count": count,
                            "sample_hashes": samples,
                        },
                    )
                    queued += 1
        else:
            for story in matched_stories:
                if use_dedup and not alert_dedup.claim_alert_dedup(team.pk, story, scope="kw:%s" % alert.pk):
                    continue
                story_hash = story.get("story_hash") if isinstance(story, dict) else story.story_hash
                story_title = (
                    story.get("story_title") if isinstance(story, dict) else story.story_title
                ) or ""
                story_url = (
                    story.get("story_permalink") if isinstance(story, dict) else story.story_permalink
                ) or ""
                headline = 'Keyword alert "%s": %s' % (alert.name, html.unescape(story_title))
                TeamKeywordAlert.objects.filter(pk=alert.pk).update(
                    last_triggered_date=datetime.datetime.now()
                )
                if not outside_active:
                    for uid in recipients:
                        member = members_by_uid.get(uid)
                        if quiet_hours.effective_quiet_until(team, member, ts):
                            continue
                        queue_schedule_notice(
                            team_id=team.pk,
                            recipient_id=uid,
                            kind=KIND_KEYWORD_ALERT,
                            folder_id=alert.team_folder_id or feed_folders[0],
                            story_hash=story_hash,
                            story_feed_id=feed.pk,
                            text=headline,
                            extra={
                                "alert_id": alert.pk,
                                "alert_name": alert.name,
                                "query": alert.query,
                                "story_title": story_title,
                            },
                            dedup_key="kw:%s:%s:%s" % (alert.pk, story_hash, uid),
                        )
                        queued += 1
                for ch in alert_channels:
                    if not quiet_hours.is_critical_channel(ch) and (outside_active or team_quiet):
                        continue
                    queue_alert_post(
                        channel_id=ch.pk,
                        event="keyword",
                        title=headline,
                        body=feed.feed_title or "",
                        url=story_url,
                        story_hash=story_hash,
                        extra={
                            "alert_id": alert.pk,
                            "alert_name": alert.name,
                            "query": alert.query,
                        },
                    )
                    queued += 1

    return queued


def serialize_keyword_alert(alert, tree=None):
    folder_title = None
    if alert.team_folder_id and tree and alert.team_folder_id in tree.folders:
        path = tree.path(alert.team_folder_id)
        folder_title = path[-1] if path else None
    return {
        "id": alert.pk,
        "name": alert.name,
        "query": alert.query,
        "is_regex": bool(alert.is_regex),
        "match_fields": list(alert.match_fields or DEFAULT_MATCH_FIELDS),
        "folder_id": alert.team_folder_id,
        "folder_title": folder_title,
        "enabled": bool(alert.enabled),
        "spike_count": alert.spike_count,
        "spike_window_minutes": alert.spike_window_minutes,
        "spike_cooldown_minutes": alert.spike_cooldown_minutes,
        "audience": alert.audience,
        "user_ids": [int(u) for u in (alert.user_ids or [])],
        "phone": bool(alert.phone),
        "browser": bool(alert.browser),
        "email": bool(alert.email),
        "channel_ids": [int(c) for c in (alert.channel_ids or [])],
        "active_schedule": quiet_hours.serialize_active_schedule(
            alert.active_days,
            alert.active_start_minute,
            alert.active_end_minute,
            alert.active_timezone,
        ),
        "last_triggered_at": (
            int(alert.last_triggered_date.timestamp()) if alert.last_triggered_date else None
        ),
    }


def list_keyword_alerts(member):
    """List keyword/spike alerts on member's team visible to member."""
    team = member.team
    tree = TeamFolderTree(team)
    rows = TeamKeywordAlert.objects.filter(team_id=team.pk).order_by("pk")
    out = []
    for alert in rows:
        if alert.team_folder_id and alert.team_folder_id in tree.folders:
            if not sees(tree.effective_audience(alert.team_folder_id), member.user_id):
                continue
        out.append(serialize_keyword_alert(alert, tree=tree))
    return out


def save_keyword_alert(member, payload, alert_id=None):
    """Create or update a TeamKeywordAlert. Any active seat holder who sees the target folder may manage alerts.
    Returns (serialized_alert, None) or (None, reason)."""
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    name = " ".join((payload.get("name") or "").split())
    query = (payload.get("query") or "").strip()
    is_regex = bool(payload.get("is_regex"))
    if not name or len(name) > MAX_NAME_LENGTH:
        return None, "invalid_keyword_alert"
    _, q_err = compile_query(query, is_regex=is_regex)
    if q_err:
        return None, q_err

    fields = [f for f in (payload.get("match_fields") or DEFAULT_MATCH_FIELDS) if f in VALID_MATCH_FIELDS]
    if not fields:
        fields = list(DEFAULT_MATCH_FIELDS)

    audience = payload.get("audience") or TeamNotificationRule.AUDIENCE_EVERYONE
    valid_audiences = {a for a, _ in TeamKeywordAlert.AUDIENCE_CHOICES}
    if audience not in valid_audiences:
        return None, "invalid_keyword_alert"

    spike_count = payload.get("spike_count")
    spike_window = payload.get("spike_window_minutes")
    spike_cooldown = payload.get("spike_cooldown_minutes") or 60
    if spike_count in ("", None, 0, "0"):
        spike_count = None
        spike_window = None
    else:
        try:
            spike_count = int(spike_count)
            spike_window = int(spike_window or 60)
            spike_cooldown = int(spike_cooldown)
        except (TypeError, ValueError):
            return None, "invalid_keyword_alert"
        if not (2 <= spike_count <= 500 and 5 <= spike_window <= 1440 and 5 <= spike_cooldown <= 1440):
            return None, "invalid_keyword_alert"

    active_days = payload.get("active_days")
    active_start = payload.get("active_start_minute")
    active_end = payload.get("active_end_minute")
    active_tz = payload.get("active_timezone")
    if active_start in ("", None) and active_end in ("", None):
        active_days = active_start = active_end = active_tz = None
    else:
        s_m, e_m, tz_name, qh_err = quiet_hours.parse_quiet_hours_input(active_start, active_end, active_tz)
        if qh_err:
            return None, qh_err
        active_start, active_end, active_tz = s_m, e_m, tz_name
        try:
            active_days = quiet_hours.ALL_DAYS_MASK if active_days in ("", None) else int(active_days)
        except (TypeError, ValueError):
            return None, "invalid_keyword_alert"
        if not (1 <= active_days <= 127):
            return None, "invalid_keyword_alert"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        tree = TeamFolderTree(team)
        folder_id = payload.get("folder_id")
        if folder_id in ("", None):
            folder_id = None
        else:
            try:
                folder_id = int(folder_id)
            except (TypeError, ValueError):
                return None, "not_found"
            if folder_id not in tree.folders or not sees(tree.effective_audience(folder_id), member.user_id):
                return None, "not_found"

        seat_ids = {uid for uid, _, _ in team_seats(team)}
        user_ids = sorted(
            {int(u) for u in (payload.get("user_ids") or []) if str(u).isdigit() and int(u) in seat_ids}
        )
        raw_channels = [int(c) for c in (payload.get("channel_ids") or []) if str(c).isdigit()]
        channel_ids = sorted(
            TeamChannel.objects.filter(team_id=team.pk, pk__in=raw_channels).values_list("pk", flat=True)
        )

        if alert_id:
            alert = TeamKeywordAlert.objects.filter(team_id=team.pk, pk=alert_id).first()
            if not alert:
                return None, "not_found"
            action = "keyword_alert_changed"
        else:
            if TeamKeywordAlert.objects.filter(team_id=team.pk).count() >= MAX_ALERTS_PER_TEAM:
                return None, "too_many_keyword_alerts"
            alert = TeamKeywordAlert(team=team, created_by=member.user)
            action = "keyword_alert_created"

        alert.name = name
        alert.query = query
        alert.is_regex = is_regex
        alert.match_fields = fields
        alert.team_folder_id = folder_id
        alert.enabled = bool(payload.get("enabled", True))
        alert.spike_count = spike_count
        alert.spike_window_minutes = spike_window
        alert.spike_cooldown_minutes = spike_cooldown
        alert.audience = audience
        alert.user_ids = user_ids
        alert.phone = bool(payload.get("phone", True))
        alert.browser = bool(payload.get("browser", True))
        alert.email = bool(payload.get("email", False))
        alert.channel_ids = channel_ids
        alert.active_days = active_days
        alert.active_start_minute = active_start
        alert.active_end_minute = active_end
        alert.active_timezone = active_tz
        alert.updated_by = member.user
        alert.save()

        Team.start_alerts(team.pk)
        rules_changed(team.pk)
        TeamActivity.log(
            team,
            member.user,
            action,
            alert_id=alert.pk,
            name=alert.name,
            is_spike=bool(spike_count),
        )

    return serialize_keyword_alert(alert, tree=tree), None


def delete_keyword_alert(member, alert_id):
    """Remove a TeamKeywordAlert. Returns failure reason or None."""
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        alert = TeamKeywordAlert.objects.filter(team_id=team.pk, pk=alert_id).first()
        if not alert:
            return "not_found"
        name = alert.name
        alert.delete()
        rules_changed(team.pk)
        TeamActivity.log(
            team,
            member.user,
            "keyword_alert_deleted",
            alert_id=alert_id,
            name=name,
        )
    return None
