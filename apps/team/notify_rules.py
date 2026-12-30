"""A team's notification rules as the send path reads them (apps/team/models.py TeamNotificationRule): the rule map,
cached under the team's two versions, the marker rows that tell the feed fetcher which team sites have rules, and the
owner's limits read with NewsBlur's defaults.

The rule map, {feed_id: [RuleEntry, ...]}, holds every site a rule covers now, with the rules that reach someone for it:
- a site's own rule replaces the rules of the folders that hold it, and Off on the site quiets them all;
- otherwise each folder that holds the site gives the nearest rule up its chain, its own or that of the nearest folder
  above it with one; Off as the nearest rule quiets its chain, and a site in two folders keeps the rule of each chain;
- a rule reaches only teammates holding a seat who see the folder it reached the site through (for a site's rule, any
  team folder that holds the site), and of them its audience: everyone, the folder's assignees, or its chosen people.
An Off rule gives no entry, nor does a rule that reaches nobody and posts to no team channel: a rule's channels are
posted whoever it reaches (apps/team/notify_send.py). Choices are given for optional rules alone.

Redis (REDIS_STORY_HASH_POOL), each with a time to live:
- team:nmap:v3:<team>:<folders_version>:<notifications_version>, a hash of each covered site's entries as JSON and
  _built, for MAP_CACHE_SECONDS. A change to the team's folders, to who is on it, to a rule or to a choice raises one
  of the versions in its transaction (apps/team/models.py Team.bump_folders_version, bump_notifications_version), so
  no request after its commit reads the old map;
- team:nsync:<team>, set while a sync of the team's markers is queued, for SYNC_PENDING_SECONDS, so a burst of changes
  queues one sync.

Markers: an MUserFeedNotification with the user id -<team id> and every channel off, one for each site the team's map
covers while the team is active. The fetcher already counts a site's notification settings to decide whether to send
(utils/feed_fetcher.py) and how often to fetch the site (apps/rss_feeds/models.py), so a team site a rule covers is
fetched and sent for like a site with a setting, with no query added there. The send loop passes over a marker, which
has no account (apps/notifications/models.py push_feed_notifications)."""

import collections
import datetime
import json
import time

import redis
from django.conf import settings
from django.db import transaction
from pymongo import UpdateOne
from pymongo.errors import BulkWriteError

from apps.notifications import budget
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.team import bells
from apps.team.folders import TeamFolderTree, team_seats
from apps.team.models import (
    Team,
    TeamFolder,
    TeamNotificationChoice,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamNotificationRulePerson,
)
from utils import log as logging

# notify_rules.py: how long a built rule map is kept. A change raises a version instead of waiting for this.
MAP_CACHE_SECONDS = 24 * 60 * 60
MAP_BUILT_FIELD = "_built"
# notify_rules.py: how long a queued marker sync keeps another from being queued, longer than a sync takes, so a task
# the broker lost holds back the next one no longer than this, and the hourly resync queues it again.
SYNC_PENDING_SECONDS = 10 * 60
# notify_rules.py: how many times a sync reads the team again when a change came while it ran.
SYNC_ATTEMPTS = 3
# notify_rules.py: the code MongoDB refuses a second marker of a site with (the user_id and feed_id unique index).
DUPLICATE_KEY = 11000

# notify_rules.py: one rule on one site, in the order design 2 gives (section 2): the rule, the place it sits on,
# ["folder", folder_id] or ["site", feed_id], its trigger, channels, whether it is required, its NotificationFrequency
# name, the teammates it reaches for the site, the team channels it posts to, and {user_id: [off, phone_off,
# browser_off, email_off]} of those teammates' choices on an optional rule. channel_ids are the channels it is linked
# to (TeamNotificationRuleChannel), of any status, by id: a paused one is refused by the post task
# (apps/team/channel_posts.py), since pausing changes no version of the map.
RuleEntry = collections.namedtuple(
    "RuleEntry",
    [
        "rule_id",
        "place",
        "trigger",
        "phone",
        "browser",
        "email",
        "required",
        "frequency",
        "recipient_ids",
        "channel_ids",
        "choices",
        "audience",
        "duty",
        "off_users",
        "escalate_minutes",
        "escalate_to",
        "personal_only",
        "active_schedule",
    ],
)

# notify_rules.py: each limit the owner may set on the team's row (apps/team/models.py Team), as NewsBlur's default,
# the least and the most it may be. An empty column is the default, so a team made before the columns, or whose owner
# never set one, gets the default.
Limit = collections.namedtuple("Limit", ["default", "least", "most"])
LIMITS = {
    "notify_hourly_limit": Limit(20, 5, 40),
    "notify_fetch_limit": Limit(3, 1, 6),
    "channel_hourly_limit": Limit(60, 10, 120),
    "channel_fetch_limit": Limit(10, 1, 20),
    "source_hourly_limit": Limit(budget.STORIES_PER_HOUR, 3, 24),
}


def team_limits(team):
    """{column: the limit in force}: the owner's number, or NewsBlur's default where none is set. Read from the team's
    row as the caller loaded it, with no query."""
    limits = {}
    for column, limit in LIMITS.items():
        value = getattr(team, column)
        limits[column] = limit.default if value is None else value
    return limits


def rule_map_key(team):
    return "team:nmap:v3:%s:%s:%s" % (team.pk, team.folders_version or 0, team.notifications_version or 0)


def sync_pending_key(team_id):
    return "team:nsync:%s" % team_id


def team_rule_map(team):
    """{feed_id: [RuleEntry]} of every site the team's rules cover, from the cache or built and cached. Never call it
    inside a transaction that changes a rule, a choice or the team's folders: a map built there would be cached under
    versions that a rollback gives back to the next change."""
    r = _redis()
    cached = r.hgetall(rule_map_key(team))
    if cached:
        return {
            int(field): _loaded_entries(value) for field, value in cached.items() if field != MAP_BUILT_FIELD
        }
    return _build_and_cache(team, r)


def rule_entries(team, feed_ids):
    """{feed_id: [RuleEntry]} of these sites, for those the team's rules cover: one Redis call while the team's map is
    cached, and built and cached otherwise (team_rule_map)."""
    feed_ids = list(feed_ids)
    r = _redis()
    values = r.hmget(rule_map_key(team), [MAP_BUILT_FIELD] + [str(feed_id) for feed_id in feed_ids])
    if values[0] is None:
        rule_map = _build_and_cache(team, r)
        return {feed_id: rule_map[feed_id] for feed_id in feed_ids if feed_id in rule_map}
    return {
        feed_id: _loaded_entries(value) for feed_id, value in zip(feed_ids, values[1:]) if value is not None
    }


def build_rule_map(team):
    """The team's rule map read from the database, in the same queries whatever the team's size: its rules, and for a
    team with any, its folders and their people (two, TeamFolderTree), their sites, its seats, the rules' chosen people,
    the choices on its optional rules and the rules' channels."""
    rules = list(
        TeamNotificationRule.objects.filter(team_id=team.pk).values(
            "id",
            "team_folder_id",
            "feed_id",
            "trigger",
            "audience",
            "phone",
            "browser",
            "email",
            "required",
            "frequency",
            "escalate_minutes",
            "escalate_to",
            "active_days",
            "active_start_minute",
            "active_end_minute",
            "active_timezone",
        )
    )
    if not rules:
        return {}
    tree = TeamFolderTree(team)
    feeds_of = tree.feeds_of()
    seat_ids = {user_id for user_id, _, _ in team_seats(team)}
    schedules = {}
    time_off_map = {}
    off_users = []
    if team.schedules_since is not None:
        from apps.team.schedules import (
            active_time_off_map,
            load_active_time_off,
            load_team_schedules,
            nearest_schedule,
        )

        schedules = load_team_schedules(team)
        time_off_map = active_time_off_map(load_active_time_off(team))
        off_users = sorted(time_off_map)
    else:
        nearest_schedule = None
    chosen = collections.defaultdict(set)
    for rule_id, user_id in TeamNotificationRulePerson.objects.filter(rule__team_id=team.pk).values_list(
        "rule_id", "user_id"
    ):
        chosen[rule_id].add(user_id)
    choices = collections.defaultdict(dict)
    for rule_id, user_id, off, phone_off, browser_off, email_off in TeamNotificationChoice.objects.filter(
        rule__team_id=team.pk, rule__required=False
    ).values_list("rule_id", "user_id", "off", "phone_off", "browser_off", "email_off"):
        choices[rule_id][user_id] = [off, phone_off, browser_off, email_off]
    channels_of = collections.defaultdict(list)
    for rule_id, channel_id in (
        TeamNotificationRuleChannel.objects.filter(rule__team_id=team.pk)
        .order_by("channel_id")
        .values_list("rule_id", "channel_id")
    ):
        channels_of[rule_id].append(channel_id)

    folder_rules = {rule["team_folder_id"]: rule for rule in rules if rule["team_folder_id"]}
    site_rules = {rule["feed_id"]: rule for rule in rules if rule["feed_id"]}
    viewers_of = {}

    def viewers(folder_id):
        """The seat holders who see the folder in their feed list."""
        if folder_id not in viewers_of:
            audience = tree.effective_audience(folder_id)
            viewers_of[folder_id] = set(seat_ids) if audience is None else audience & seat_ids
        return viewers_of[folder_id]

    def nearest_rule(folder_id):
        """The rule on the folder, or else on the nearest folder above it with one."""
        for chain_id in reversed(tree.chain(folder_id)):
            if chain_id in folder_rules:
                return folder_rules[chain_id]
        return None

    def _duty_specs(rule, folder_ids):
        """Compact on-duty evaluation specs for an AUDIENCE_ON_DUTY rule across the folders it covers a site through."""
        targets = [rule["team_folder_id"]] if rule["team_folder_id"] else folder_ids
        specs = []
        seen_keys = set()
        for folder_id in targets:
            seeing = viewers(folder_id)
            sched_fid, plan = (
                nearest_schedule(tree, schedules, folder_id) if nearest_schedule is not None else (None, None)
            )
            eff_fid = sched_fid or folder_id
            key = (folder_id, eff_fid)
            if key in seen_keys:
                continue
            seen_keys.add(key)
            raw_assignees = sorted(tree.assignees(eff_fid) & seat_ids)
            specs.append(
                {
                    "folder_id": eff_fid,
                    "plan": plan,
                    "assignees": raw_assignees,
                    "viewers": sorted(seeing),
                    "time_off": {str(uid): covers for uid, covers in time_off_map.items()},
                }
            )
        return specs

    def reached(rule, folder_ids):
        """Who the rule reaches for a site it covers through these folders: of those who see each folder, everyone,
        the effective assignees of the rule's folder (for a site's rule, of each folder), the on-duty candidate pool
        (assignees + shift/rotation users + active covers), or the rule's chosen people."""
        people = set()
        for folder_id in folder_ids:
            seeing = viewers(folder_id)
            if rule["audience"] == TeamNotificationRule.AUDIENCE_EVERYONE:
                people |= seeing
            elif rule["audience"] == TeamNotificationRule.AUDIENCE_ASSIGNED:
                target_fid = rule["team_folder_id"] or folder_id
                people |= tree.effective_assignees(target_fid, time_off_map, seat_ids=seat_ids) & seeing
            elif rule["audience"] == TeamNotificationRule.AUDIENCE_ON_DUTY:
                target_fid = rule["team_folder_id"] or folder_id
                sched_fid, plan = (
                    nearest_schedule(tree, schedules, target_fid)
                    if nearest_schedule is not None
                    else (None, None)
                )
                eff_fid = sched_fid or target_fid
                pool = tree.assignees(eff_fid) | tree.effective_assignees(
                    eff_fid, time_off_map, seat_ids=seat_ids
                )
                if plan:
                    for shift in plan.get("shifts") or ():
                        pool.add(shift["user_id"])
                    for uid in plan.get("turn_order") or ():
                        pool.add(int(uid))
                    if plan.get("turn_override_user_id"):
                        pool.add(int(plan["turn_override_user_id"]))
                # notify_rules.py: include active covers for anyone in the schedule pool too.
                for uid in list(pool):
                    if uid in time_off_map:
                        cover_id = time_off_map[uid].get(str(eff_fid))
                        if cover_id:
                            pool.add(cover_id)
                people |= pool & seeing
            else:
                people |= chosen[rule["id"]] & seeing
        return people

    folders_of = collections.defaultdict(list)
    for folder_id in tree.walk():
        for feed_id in feeds_of[folder_id]:
            folders_of[feed_id].append(folder_id)

    rule_map = {}
    for feed_id, folder_ids in folders_of.items():
        # notify_rules.py: {rule id: (rule, the folders it covers the site through)}.
        covering = {}
        site_rule = site_rules.get(feed_id)
        if site_rule:
            covering[site_rule["id"]] = (site_rule, folder_ids)
        else:
            for folder_id in folder_ids:
                rule = nearest_rule(folder_id)
                if rule:
                    covering.setdefault(rule["id"], (rule, []))[1].append(folder_id)
        entries = []
        for rule_id in sorted(covering):
            rule, through = covering[rule_id]
            if rule["trigger"] == TeamNotificationRule.TRIGGER_OFF:
                continue
            recipient_ids = sorted(reached(rule, through))
            if not recipient_ids and not channels_of[rule_id]:
                continue
            place = (
                ["folder", rule["team_folder_id"]] if rule["team_folder_id"] else ["site", rule["feed_id"]]
            )
            duty = (
                _duty_specs(rule, through)
                if rule["audience"] == TeamNotificationRule.AUDIENCE_ON_DUTY
                else None
            )
            personal_only = all(tree.folders[fid]["read_mode"] == TeamFolder.MODE_PERSONAL for fid in through)
            active_schedule = None
            if rule["active_start_minute"] is not None and rule["active_end_minute"] is not None:
                active_schedule = [
                    127 if rule["active_days"] is None else int(rule["active_days"]),
                    int(rule["active_start_minute"]),
                    int(rule["active_end_minute"]),
                    rule["active_timezone"] or "UTC",
                ]
            entries.append(
                RuleEntry(
                    rule_id,
                    place,
                    rule["trigger"],
                    rule["phone"],
                    rule["browser"],
                    rule["email"],
                    rule["required"],
                    rule["frequency"],
                    recipient_ids,
                    channels_of[rule_id],
                    {
                        user_id: choice
                        for user_id, choice in choices[rule_id].items()
                        if user_id in recipient_ids
                    },
                    rule["audience"],
                    duty,
                    off_users,
                    rule["escalate_minutes"],
                    rule["escalate_to"],
                    personal_only,
                    active_schedule,
                )
            )
        if entries:
            rule_map[feed_id] = entries
    return rule_map


def rules_changed(team_id):
    """Call in the transaction of every change to one of the team's rules or its chosen people, under the team row
    lock: the rule map is retired, and once the change commits the team's markers follow it."""
    Team.bump_notifications_version(team_id)
    sync_markers_on_commit(team_id)


def sync_markers_on_commit(team_id):
    """Once the transaction commits, queue the sync of the team's markers (queue_marker_sync)."""
    transaction.on_commit(lambda: queue_marker_sync(team_id))


def queue_marker_sync(team_id):
    """Queue the sync of the team's markers, unless one is queued and has not started."""
    # notify_rules.py: apps/team/tasks.py imports this module.
    from apps.team.tasks import SyncTeamNotificationMarkers

    if _redis().set(sync_pending_key(team_id), 1, nx=True, ex=SYNC_PENDING_SECONDS):
        SyncTeamNotificationMarkers.delay(team_id=team_id)


def sync_notification_markers(team_id):
    """Make the team's markers the sites its rule map covers: one for each while the team is active, and none once it
    lapses or is deleted. A change that commits while this runs reads the team again, up to SYNC_ATTEMPTS times, so a
    sync that started before it can't undo what a later one added. Returns (markers added, markers removed).

    The markers of the sites the team holds for its teammates' own bells are made the same way, alongside
    (apps/team/bells.py), and a team with someone holding a bell is marked as one that has had a rule, so every change
    to its folders or seats queues this sync from then on (Team.bump_folders_version)."""
    _redis().delete(sync_pending_key(team_id))
    added = removed = 0
    for _ in range(SYNC_ATTEMPTS):
        team = Team.objects.filter(pk=team_id).first()
        wanted = set()
        bell_sites, has_bell_holders = set(), False
        if team and team.status == Team.STATUS_ACTIVE:
            wanted = set(team_rule_map(team))
            if team.alerts_since is not None:
                from apps.team.keyword_alerts import keyword_alert_feeds

                wanted |= keyword_alert_feeds(team)
            bell_sites, has_bell_holders = bells.bell_sites(team)
        held = set(MUserFeedNotification.objects(user_id=-team_id).distinct("feed_id"))
        if held - wanted:
            MUserFeedNotification.objects(user_id=-team_id, feed_id__in=sorted(held - wanted)).delete()
            removed += len(held - wanted)
        if wanted - held:
            _add_markers(team_id, wanted - held)
            added += len(wanted - held)
        bells.sync_bell_markers(team_id, bell_sites)
        if has_bell_holders and team.notifications_version is None:
            if Team.objects.filter(pk=team_id, notifications_version__isnull=True).update(
                notifications_version=1
            ):
                team.notifications_version = 1
        if _team_stamp(team_id) == (team and (team.status, team.folders_version, team.notifications_version)):
            break
    if added or removed:
        logging.info(" ---> Team %s notification markers: %s added, %s removed" % (team_id, added, removed))
    return added, removed


def resync_notification_markers():
    """Queue the marker sync of every team that has had a rule and of every team id that still has markers, so markers
    a lost sync left out or left behind, a deleted team's among them, are put right within the hour. Returns how many
    were queued or already waiting. Teams with markers of their teammates' bells, or with someone holding a bell on a
    seat, are queued too (apps/team/bells.py)."""
    team_ids = set(Team.objects.filter(notifications_version__isnull=False).values_list("pk", flat=True))
    team_ids.update(-user_id for user_id in MUserFeedNotification.objects(user_id__lt=0).distinct("user_id"))
    team_ids.update(
        -user_id for user_id in MUserClassifierNotification.objects(user_id__lt=0).distinct("user_id")
    )
    team_ids.update(bells.teams_with_bell_holders())
    for team_id in sorted(team_ids):
        queue_marker_sync(team_id)
    return len(team_ids)


def _team_stamp(team_id):
    return (
        Team.objects.filter(pk=team_id)
        .values_list("status", "folders_version", "notifications_version")
        .first()
    )


def _add_markers(team_id, feed_ids):
    """A marker for each of these sites, each written once however many syncs write it at the same moment."""
    now = datetime.datetime.now()
    marker = {
        "is_email": False,
        "is_web": False,
        "is_ios": False,
        "is_android": False,
        "is_focus": False,
        "last_notification_date": now,
    }
    writes = [
        UpdateOne({"user_id": -team_id, "feed_id": feed_id}, {"$setOnInsert": marker}, upsert=True)
        for feed_id in sorted(feed_ids)
    ]
    try:
        MUserFeedNotification._get_collection().bulk_write(writes, ordered=False)
    except BulkWriteError as error:
        # notify_rules.py: two syncs upserting one marker at once can both try to insert it, and the unique index
        # refuses the second: the marker is there either way.
        if error.details.get("writeConcernErrors") or any(
            write_error.get("code") != DUPLICATE_KEY for write_error in error.details.get("writeErrors", [])
        ):
            raise


def _build_and_cache(team, r):
    rule_map = build_rule_map(team)
    fields = {MAP_BUILT_FIELD: int(time.time())}
    for feed_id, entries in rule_map.items():
        fields[str(feed_id)] = json.dumps([list(entry) for entry in entries])
    key = rule_map_key(team)
    pipe = r.pipeline()
    pipe.delete(key)
    pipe.hset(key, mapping=fields)
    pipe.expire(key, MAP_CACHE_SECONDS)
    pipe.execute()
    return rule_map


def _loaded_entries(value):
    """A site's entries as the cache keeps them, with the choices keyed by user id again (JSON keys them by text)."""
    return [
        RuleEntry(
            *entry[:10],
            {int(user_id): choice for user_id, choice in entry[10].items()},
            *entry[11:],
        )
        for entry in json.loads(value)
    ]


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
