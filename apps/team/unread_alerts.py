"""Unread folder alert (apps/team/models.py TeamFolderAlert): hourly beat sweep that checks each active team at
9 AM in its owner's local timezone and alerts once per unread episode when a shared or read-receipts folder goes
unread for Team.coverage_stale_days (default 7).

Key rules (Q13):
- Uses team_coverage() so stale criteria match Coverage exactly.
- Personal folders never alert.
- Recipients: effective assignees (after active Time off covers) + active owner when the folder has assignees,
  falling back to all active teammates who see the folder only when unassigned, skipping anyone currently on
  Time off (Q8).
- Alerted at most once per episode (TeamFolderAlert row); cleared once the folder/assignee is no longer stale so a
  future unread episode alerts again.
- Batched into one KIND_UNREAD_FOLDER notice per recipient."""

import datetime
import time

import redis
from django.conf import settings
from django.db import IntegrityError

from apps.team.coverage import READING_EACH, READING_PRIVATE, READING_TEAM, team_coverage
from apps.team.folder_days import owner_zone
from apps.team.folders import TeamFolderTree, team_seats
from apps.team.models import Team, TeamActivity, TeamFolderAlert, TeamMember
from apps.team.schedules import active_time_off_map, apply_time_off, load_active_time_off

ALERT_HOUR = 9
DAY_DEDUP_TTL_SECONDS = 36 * 60 * 60


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def run_unread_folder_alerts(now=None):
    """Hourly beat task: for each active team whose owner's local clock is in the 9 AM hour, check stale folders
    once that day and send batched unread_folder notices. Returns total newly alerted episodes."""
    now = int(time.time()) if now is None else int(now)
    r = _redis()
    teams = list(
        Team.objects.filter(status=Team.STATUS_ACTIVE, owner__isnull=False)
        .select_related("owner__profile")
        .order_by("pk")
    )
    total = 0
    for team in teams:
        zone = owner_zone(getattr(team.owner.profile, "timezone", None))
        local_now = datetime.datetime.fromtimestamp(now, zone)
        if local_now.hour != ALERT_HOUR:
            continue
        day_key = "team:unread_alert_day:%s:%s" % (team.pk, local_now.date().isoformat())
        if not r.set(day_key, 1, nx=True, ex=DAY_DEDUP_TTL_SECONDS):
            continue
        total += check_team_unread_alerts(team, now=now)
    return total


def check_team_unread_alerts(team, now=None):
    """Check one team's stale folders against TeamFolderAlert, clear recovered episodes, record new ones, and queue
    batched unread_folder notices. Returns count of newly alerted episodes."""
    now = int(time.time()) if now is None else int(now)
    owner_seat = (
        TeamMember.objects.select_related("team", "user")
        .filter(team_id=team.pk, user_id=team.owner_id, status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not owner_seat:
        return 0

    cov = team_coverage(team, owner_seat, now=now)
    stale_days = cov["stale_days"]
    tree = TeamFolderTree(team)
    seats = team_seats(team)
    usernames = {uid: uname for uid, uname, _ in seats}
    seat_ids = set(usernames)
    # unread_alerts.py: match broken_feeds._recipients_for_feed — assignees + owner when assigned, all viewers
    # only when unassigned.
    owner_ids = {uid for uid, _, role in seats if role == TeamMember.ROLE_OWNER}
    time_off_map = active_time_off_map(load_active_time_off(team))

    existing = {
        (row["team_folder_id"], row["user_id"]): row["id"]
        for row in TeamFolderAlert.objects.filter(team_folder__team_id=team.pk).values(
            "id", "team_folder_id", "user_id"
        )
    }

    alerts_by_recipient = {}
    new_episodes = 0

    def add_alert(recipient_id, item):
        if recipient_id in time_off_map:
            return
        bucket = alerts_by_recipient.setdefault(recipient_id, [])
        if not any(
            existing_item["folder_id"] == item["folder_id"]
            and existing_item.get("stale_user_id") == item.get("stale_user_id")
            for existing_item in bucket
        ):
            bucket.append(item)

    for entry in cov["folders"]:
        folder_id = entry["id"]
        if folder_id not in tree.folders:
            continue
        reading = entry["reading"]
        if reading == READING_PRIVATE:
            continue

        audience = tree.effective_audience(folder_id)
        viewers = seat_ids if audience is None else (audience & seat_ids)
        seeing_owners = [uid for uid in sorted(owner_ids) if uid in viewers]

        if reading == READING_TEAM:
            key = (folder_id, None)
            if entry["stale"]:
                if key not in existing:
                    try:
                        TeamFolderAlert.objects.create(team_folder_id=folder_id, user=None)
                    except IntegrityError:
                        continue
                    new_episodes += 1
                    eff_assignees = apply_time_off(
                        entry["assignees"], folder_id, time_off_map, allowed_ids=viewers
                    )
                    if eff_assignees:
                        recipients = sorted(set(eff_assignees) | set(seeing_owners))
                    else:
                        recipients = sorted(viewers)
                    recipients = [uid for uid in recipients if uid not in time_off_map]
                    item = {
                        "folder_id": folder_id,
                        "title": entry["title"],
                        "path": entry["path"],
                        "reading": reading,
                    }
                    for uid in recipients:
                        add_alert(uid, item)
                    TeamActivity.log(
                        team,
                        None,
                        "folder_unread_alerted",
                        folder_id=folder_id,
                        folder_path=entry["path"],
                        days=stale_days,
                        user_ids=recipients,
                    )
            else:
                if key in existing:
                    TeamFolderAlert.objects.filter(pk=existing[key]).delete()

        elif reading == READING_EACH:
            stale_set = set(entry["stale_assignees"] or [])
            # unread_alerts.py: clear recovered assignees' alert rows so a future episode alerts again.
            recovered_pks = [
                pk
                for (fid, uid), pk in existing.items()
                if fid == folder_id and uid is not None and uid not in stale_set
            ]
            if recovered_pks:
                TeamFolderAlert.objects.filter(pk__in=recovered_pks).delete()

            newly_alerted = []
            for uid in sorted(stale_set):
                if uid in time_off_map:
                    continue
                key = (folder_id, uid)
                if key in existing:
                    continue
                try:
                    TeamFolderAlert.objects.create(team_folder_id=folder_id, user_id=uid)
                except IntegrityError:
                    continue
                new_episodes += 1
                newly_alerted.append(uid)
                item = {
                    "folder_id": folder_id,
                    "title": entry["title"],
                    "path": entry["path"],
                    "reading": reading,
                    "stale_user_id": uid,
                    "stale_username": usernames.get(uid),
                }
                for recipient_id in sorted({uid} | set(seeing_owners)):
                    add_alert(recipient_id, item)
            if newly_alerted:
                TeamActivity.log(
                    team,
                    None,
                    "folder_unread_alerted",
                    folder_id=folder_id,
                    folder_path=entry["path"],
                    days=stale_days,
                    user_ids=newly_alerted,
                )

    from apps.team.notices import KIND_UNREAD_FOLDER, queue_schedule_notice

    day_stamp = datetime.datetime.utcfromtimestamp(now).strftime("%Y-%m-%d")
    for recipient_id, items in alerts_by_recipient.items():
        if not items:
            continue
        queue_schedule_notice(
            team_id=team.pk,
            recipient_id=recipient_id,
            kind=KIND_UNREAD_FOLDER,
            actor_id=None,
            folder_id=items[0]["folder_id"],
            extra={
                "days": stale_days,
                "folders": items,
                "folder_title": items[0]["title"],
                "folder_path": items[0]["path"],
            },
            dedup_key="unread_folder:%s:%s:%s" % (team.pk, day_stamp, recipient_id),
        )
    return new_episodes
