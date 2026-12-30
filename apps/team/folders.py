"""The team folders one member sees, merged into their feed list at read time (apps/reader/folders.py
resolve_folders), and the title of the team's top level folder for each member.

What a member may see is cached per member under the team's folders_version, which every change to the team's
folders or members raises (Team.bump_folders_version), so a change is never served from an older copy. The parts
that follow a member's own seat, their role and the top level folder's title, are read with the membership on every
request and are never cached across requests. Within one request a User instance keeps its seat and its team
folders once read (seat_of), so resolving its folders and asking which account serves each site
(apps/team/accounts.py) look the seat up once."""

import datetime
import time
from collections import defaultdict, namedtuple
from contextlib import contextmanager

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection, transaction
from django.db.models import Q
from django.utils.translation import gettext

from apps.reader.folders import move_folder_path, tree_feed_ids
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed
from apps.team.models import (
    Team,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamPathMove,
    TeamSiteMute,
    TeamSiteTaught,
    profile_photos,
)
from utils import json_functions as json
from utils.languages import account_translation

OVERLAY_CACHE_SECONDS = 60 * 60 * 24
# folders.py: raised whenever what overlay_data or team_site_map caches changes shape or meaning, so no copy made by
# an older release is read. 2: the owner is in every chosen audience, and site_readers. 3: site_receivers, and the
# site map's receivers. 4: the site map's taught_since. 5: taught_since by read state and site (TeamSiteTaught). 6:
# taught_since's TAUGHT_WAITING. 7: optional schedules and active time_off when Team.schedules_since is set.
OVERLAY_FORMAT = 7
# folders.py: the moment taught_since gives a read state still marked as read only in personal folders whose site
# teaches now, a folder edit having made it so before the task stamped its moment (apps/team/read_rows.py
# _settle_taught): later than every story, so none of its reading is measured until the stamp, which raises the
# team's folders_version.
TAUGHT_WAITING = float("inf")
# folders.py: the modes that make a site a team site, in team_sites.
TEAM_SITE_MODES = (TeamFolder.MODE_RECEIPTS, TeamFolder.MODE_SHARED)
# folders.py: the owner's profile columns a seat leaves unread (active_seat). Reading team sites through the owner's
# account needs their plan and when they were last seen, never these long ones.
OWNER_PROFILE_DEFERRED = ("preferences", "view_settings", "collapsed_folders")
# folders.py: where a User instance keeps its seat and team folders for the rest of its request (seat_of).
SEAT_MEMO = "_team_seat"
OVERLAY_MEMO = "_team_overlay_data"
NOT_READ = object()
# folders.py: who one team site concerns (TeamFolderTree.site_people).
SitePeople = namedtuple("SitePeople", ["viewers", "readers", "receivers"])
# folders.py: a TeamPathMove still waiting this long after its commit lost its task, and FinishTeamPathMoves queues it.
PATH_MOVES_LEFT_AFTER = datetime.timedelta(minutes=10)
# folders.py: the first key of the advisory lock that holds a team's path move queue (path_move_queue), "TPMV", so it
# never meets another lock taken on a team's id.
PATH_MOVE_QUEUE_LOCK = 0x54504D56


def overlay_cache_key(team_id, folders_version, user_id):
    return "team:overlay:v%s:%s:%s:%s" % (OVERLAY_FORMAT, team_id, folders_version or 0, user_id)


def site_map_cache_key(team_id, folders_version):
    return "team:sites:v%s:%s:%s" % (OVERLAY_FORMAT, team_id, folders_version or 0)


class TeamOverlay:
    """One member's view of their team's folders. tree is the content of the team's top level folder, titled
    root_title in their feed list, holding the folders they may see with their feed ids. folders maps each flat
    path, as UserSubscriptionFolders.flatten_folders names it, to the folder's id, path, read mode, audience,
    assignees and whether this member can edit it. The audience is "everyone" or the user ids it narrows to, its
    parents' narrowing included and the team's owner always among them. The top level folder's entry also names the
    team, this member's role and the
    members. site_modes
    maps each site to the most shared mode, "receipts" or "shared", among the folders this member sees that hold it.
    site_readers maps each of those sites whose mode is shared to the user ids of everyone whose read state of it is
    the team's, through any folder, those this member can't see included. site_receivers maps each of those sites whose
    mode is receipts to the user ids of everyone whose reads of it the team records, those who see it in a shared or
    read receipts folder, through any folder: the people a story of it can be read by, for "3 of 5 read". icons maps
    flat paths to folder icons.
    """

    def __init__(self, member, root_title, data):
        team = member.team
        self.team_id = team.pk
        self.team_name = team.name
        self.role = member.role
        self.root_title = root_title
        # folders.py: asked on every request of the seat and the team it was read with, never cached, so a change of
        # role or of the team's setting is answered by the next request (TeamMember.can_edit_folders).
        self.can_edit = member.can_edit_folders()
        self.tree = data["tree"]
        self.site_modes = data["site_modes"]
        self.site_readers = data["site_readers"]
        self.site_receivers = data["site_receivers"]
        self.members = data["members"]
        self.feed_ids = set(tree_feed_ids(self.tree))
        self.time_off = data.get("time_off") or []
        self._overlay_data = data
        self._folders = None
        self.icons = {}
        for entry in data["folders"]:
            if entry["icon"]:
                flat_path = " - ".join([root_title] + entry["path"])
                self.icons[flat_path] = entry["icon"]

    @property
    def folders(self):
        """Folder metadata map (flat path -> dict), built lazily so callers that only read tree/feed_ids
        (such as ClassifierContext during notification sends) do not evaluate every team schedule."""
        if self._folders is not None:
            return self._folders
        data = self._overlay_data
        root_title = self.root_title
        folders = {}
        schedules = data.get("schedules")
        active_time_off = data.get("time_off")
        time_off_map = None
        eval_duty = None
        if schedules or active_time_off:
            from apps.team.schedules import active_time_off_map, apply_time_off, evaluate_duty, now_unix

            time_off_map = active_time_off_map(active_time_off)
            eval_duty = (evaluate_duty, apply_time_off, now_unix())
        seat_ids = {m["user_id"] for m in self.members}
        for entry in data["folders"]:
            path = [root_title] + entry["path"]
            flat_path = " - ".join(path)
            info = {
                "id": entry["id"],
                "path": path,
                "read_mode": entry["read_mode"],
                "audience": entry["audience"],
                "assignees": entry["assignees"],
                "can_edit": self.can_edit,
            }
            if eval_duty is not None and entry["id"] is not None:
                evaluate_fn, apply_fn, at = eval_duty
                viewers = (
                    seat_ids if entry["audience"] == TeamFolder.AUDIENCE_EVERYONE else set(entry["audience"])
                )
                sched_folder_id = entry.get("schedule_folder_id")
                plan = (schedules or {}).get(sched_folder_id) if sched_folder_id is not None else None
                eff_assignees = apply_fn(entry["assignees"], entry["id"], time_off_map, allowed_ids=viewers)
                info["effective_assignees"] = eff_assignees
                if plan is not None:
                    sched_assignees = entry.get("schedule_assignees")
                    if sched_assignees is None:
                        sched_assignees = entry["assignees"]
                    duty = evaluate_fn(
                        plan,
                        sched_folder_id,
                        sched_assignees,
                        at=at,
                        time_off_map=time_off_map,
                        viewers=viewers,
                    )
                    info["schedule_folder_id"] = sched_folder_id
                    info["schedule_kind"] = plan["kind"]
                    info["on_duty"] = duty["scheduled"]
                    info["schedule_fallback"] = duty["fallback"]
                    info["next_change"] = duty["next_change"]
                    info["next_on_duty"] = duty["next_on_duty"]
            if not entry["path"]:
                info.update(
                    root=True,
                    team_id=self.team_id,
                    team_name=self.team_name,
                    role=self.role,
                    members=self.members,
                )
            folders[flat_path] = info
        self._folders = folders
        return folders

    def every_site_mode(self):
        """{feed_id: "shared", "receipts" or "personal"} of every team site this member sees: the most shared mode of
        the folders holding it that they see, personal for a site only personal folders hold, which site_modes leaves
        out. Read from the overlay, asking nothing."""
        return {
            feed_id: self.site_modes.get(feed_id, TeamFolder.MODE_PERSONAL)
            for feed_id in sorted(self.feed_ids)
        }


def team_overlay(user, personal_tree, profile=None):
    """The TeamOverlay of a User or a user id, or None when they hold no seat on an active team. Everyone on an
    active team carries the Pro flags (apps/team/grants.py), so a User without them, or a user id given with a
    profile without them, costs nothing; otherwise this is one indexed query, then one cache read for a teammate,
    made once in a User's request (seat_of).
    """
    if not isinstance(user, int):
        profile = user.profile
    if profile is not None and not profile.is_pro:
        return None
    member, data = seat_and_overlay_data(user)
    if not member:
        return None
    return TeamOverlay(member, settled_root_title(member, personal_tree, profile), data)


def places_seen_by(seat):
    """(the ids of the team folders the seat's holder sees, the feed ids of the sites in them) as their own feed list
    has them (overlay_data, cached for them under the team's folders_version): one cache read once their feed list has
    been served, and overlay_data's five queries otherwise, whatever the team's size. A team without folders yet has
    none."""
    data = _cached_overlay_data(seat)
    folder_ids = {entry["id"] for entry in data["folders"] if entry["id"] is not None}
    return folder_ids, set(tree_feed_ids(data["tree"]))


def visible_team_site_ids(user):
    """The sites in the team folders this User sees, every team site for the team's owner, or an empty set when they
    hold no seat on an active team. Costs what team_overlay costs without reading the person's own folders."""
    if not user.profile.is_pro:
        return set()
    member, data = seat_and_overlay_data(user)
    if not member:
        return set()
    return set(tree_feed_ids(data["tree"]))


def team_folders_stamp(user):
    """The team whose folders this User sees and the version they are at, or "" on no active team: a part for the
    key of anything cached from a person's folders, so a copy made while they could see a team folder is not served
    once they can't or the folders change. Nothing for an account without Pro, one indexed query otherwise."""
    if not user.profile.is_pro:
        return ""
    member = seat_of(user)
    if not member:
        return ""
    return "%s:%s" % (member.team_id, member.team.folders_version or 0)


def active_seat(user_id):
    """This account's seat on an active team, with the team and the account of its owner, through whom team sites
    are read (apps/team/accounts.py), with the owner's profile but for its long columns, or None: one indexed
    query."""
    return (
        TeamMember.objects.select_related("team__owner__profile")
        .defer(*("team__owner__profile__%s" % field for field in OWNER_PROFILE_DEFERRED))
        .filter(
            user_id=user_id,
            status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        )
        .first()
    )


def seat_of(user):
    """The seat of a User or a user id on an active team (active_seat), or None. A User instance keeps it for the
    rest of its request, so every helper that asks in that request shares the one lookup; a user id is looked up
    each time. A request that changes the team and then reads it again drops what it kept first
    (apps/team/accounts.py forget_site_accounts)."""
    if isinstance(user, int):
        return active_seat(user)
    seat = getattr(user, SEAT_MEMO, NOT_READ)
    if seat is NOT_READ:
        seat = active_seat(user.pk)
        setattr(user, SEAT_MEMO, seat)
    return seat


def seat_and_overlay_data(user):
    """(seat, overlay_data) of a User or a user id, or (None, None) when they hold no seat on an active team: the
    seat lookup (seat_of), then one cache read, each kept by a User instance for the rest of its request."""
    seat = seat_of(user)
    if not seat:
        return None, None
    if isinstance(user, int):
        return seat, _cached_overlay_data(seat)
    data = getattr(user, OVERLAY_MEMO, None)
    if data is None:
        data = _cached_overlay_data(seat)
        setattr(user, OVERLAY_MEMO, data)
    return seat, data


def forget_seat(user):
    """Drop the seat and team folders a User instance kept for its request (seat_of)."""
    for name in (SEAT_MEMO, OVERLAY_MEMO):
        if hasattr(user, name):
            delattr(user, name)


def _cached_overlay_data(seat):
    team = seat.team
    key = overlay_cache_key(team.pk, team.folders_version, seat.user_id)
    data = cache.get(key)
    if data is None:
        data = overlay_data(team, seat.user_id)
        cache.set(key, data, OVERLAY_CACHE_SECONDS)
    return data


def overlay_data(team, user_id):
    """What team_overlay caches for one member, with paths below the team's top level folder: four queries for the
    members, the folders, their people and their sites, and one for the members' photos. Who sees a folder is
    TeamFolderTree's rule, the one every team change asks too. A folder shared with chosen teammates is always
    shared with the team's owner, whose account holds every team site."""
    members = list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .order_by("joined_date")
        .values_list("user_id", "user__username")
    )
    member_ids = [member_id for member_id, _ in members]
    # folders.py: people who have left keep their rows for a rejoin, and are never in an audience or assigned.
    seat_ids = set(member_ids) | {team.owner_id}
    photos = profile_photos(member_ids)
    folder_tree = TeamFolderTree(team)
    feeds_of = folder_tree.feeds_of()
    schedules = None
    active_time_off = None
    nearest_fn = None
    if team.schedules_since is not None:
        from apps.team.schedules import load_active_time_off, load_team_schedules, nearest_schedule

        schedules = load_team_schedules(team)
        active_time_off = load_active_time_off(team)
        nearest_fn = nearest_schedule

    entries = []
    site_modes = {}

    def visible_tree(folder_id, path):
        """The folder's tree for this member, or None when they can't see it."""
        audience = folder_tree.effective_audience(folder_id)
        if not sees(audience, user_id):
            return None
        folder = folder_tree.folders[folder_id]
        folder_entry = {
            "id": folder_id,
            "path": path,
            "read_mode": folder["read_mode"],
            "audience": TeamFolder.AUDIENCE_EVERYONE if audience is None else sorted(audience & seat_ids),
            "assignees": sorted(folder_tree.assignees(folder_id) & seat_ids),
            "icon": TeamFolder.icon_json(*(folder[field] for field in TeamFolder.ICON_FIELDS)),
        }
        if nearest_fn is not None and schedules:
            sched_fid, _ = nearest_fn(folder_tree, schedules, folder_id)
            if sched_fid is not None:
                folder_entry["schedule_folder_id"] = sched_fid
                if sched_fid != folder_id:
                    folder_entry["schedule_assignees"] = sorted(folder_tree.assignees(sched_fid) & seat_ids)
        entries.append(folder_entry)
        tree = list(feeds_of[folder_id])
        if folder["read_mode"] in TEAM_SITE_MODES:
            for feed_id in tree:
                site_modes[feed_id] = more_shared(site_modes.get(feed_id), folder["read_mode"])
        for child_id in folder_tree.children[folder_id]:
            title = folder_tree.folders[child_id]["title"]
            child_tree = visible_tree(child_id, path + [title])
            if child_tree is not None:
                tree.append({title: child_tree})
        return tree

    if folder_tree.root_id is not None:
        tree = visible_tree(folder_tree.root_id, [])
    else:
        # folders.py: a team that has no folder yet still shows its empty top level folder, where managers add
        # the first ones (TeamFolder.root_of).
        tree = []
        entries.append(
            {
                "id": None,
                "path": [],
                "read_mode": TeamFolder.MODE_SHARED,
                "audience": TeamFolder.AUDIENCE_EVERYONE,
                "assignees": [],
                "icon": None,
            }
        )
    site_people = folder_tree.site_people(seat_ids)
    result = {
        "tree": tree,
        "folders": entries,
        "site_modes": site_modes,
        "site_readers": {
            feed_id: sorted(site_people[feed_id].readers)
            for feed_id, mode in site_modes.items()
            if mode == TeamFolder.MODE_SHARED
        },
        "site_receivers": {
            feed_id: sorted(site_people[feed_id].receivers)
            for feed_id, mode in site_modes.items()
            if mode == TeamFolder.MODE_RECEIPTS
        },
        "members": [
            {"user_id": member_id, "username": username, "photo_url": photos.get(member_id)}
            for member_id, username in members
        ],
    }
    if schedules:
        result["schedules"] = schedules
    if active_time_off:
        result["time_off"] = active_time_off
    return result


def team_site_map(team):
    """Who each team site concerns, for the changes that tell teammates about a site (apps/team/accounts.py
    read_channels and state_channels): {"viewers": {feed_id: [user ids who see it in a team folder]}, "readers":
    {feed_id: [user ids whose read state of it is the team's]}, "receivers": {feed_id: [user ids whose reads of it the
    team records, who see it in a shared or read receipts folder]}, "taught_since": {(user_id, or None for the team's own
    read state, feed_id): the Unix time that read state began to teach the team's relevance after a time read only in
    personal folders (TeamSiteTaught), within the days the profile measures, or TAUGHT_WAITING while that moment waits
    to be stamped}, "usernames": {user_id: username}}, for everyone holding a seat. Cached under the team's
    folders_version like each member's overlay_data, which the task and a start's publish raise whenever such a moment
    is written (apps/team/read_rows.py), and three queries to build, and a fourth for a team that keeps any
    (Team.keeps_taught_since)."""
    key = site_map_cache_key(team.pk, team.folders_version)
    site_map = cache.get(key)
    if site_map is None:
        usernames = {user_id: username for user_id, username, _ in team_seats(team)}
        tree = TeamFolderTree(team)
        site_people = tree.site_people(set(usernames))
        site_map = {
            "viewers": {feed_id: sorted(people.viewers) for feed_id, people in site_people.items()},
            "readers": {
                feed_id: sorted(people.readers) for feed_id, people in site_people.items() if people.readers
            },
            "receivers": {
                feed_id: sorted(people.receivers)
                for feed_id, people in site_people.items()
                if people.receivers
            },
            "taught_since": taught_since(team, site_people),
            "usernames": usernames,
        }
        cache.set(key, site_map, OVERLAY_CACHE_SECONDS)
    return site_map


def taught_since(team, site_people):
    """{(user_id, or None for the team's own read state, feed_id): Unix time} of the team's TeamSiteTaught moments
    within the days the team's profile measures (TeamSiteTaught.KEPT), in the time the story indexes are scored in.
    A read state still marked as read only in personal folders whose site teaches now gets TAUGHT_WAITING until the
    task stamps its moment: a teammate's who sees the site in a shared or read receipts folder (site_people's
    receivers), and the team's own wherever anyone does. One query, and none asked of a team that keeps none.
    """
    if not team.keeps_taught_since:
        return {}
    cutoff = datetime.datetime.now() - TeamSiteTaught.KEPT
    since = {}
    for user_id, feed_id, moment in (
        TeamSiteTaught.objects.filter(team_id=team.pk)
        .filter(Q(taught_since__gte=cutoff) | Q(taught_since__isnull=True))
        .values_list("user_id", "feed_id", "taught_since")
    ):
        if moment is not None:
            since[(user_id, feed_id)] = int(time.mktime(moment.timetuple()))
            continue
        people = site_people.get(feed_id)
        if people and people.receivers and (user_id is None or user_id in people.receivers):
            since[(user_id, feed_id)] = TAUGHT_WAITING
    return since


class TeamFolderTree:
    """Every folder of one team with the people each is shared with and assigned to, read in two queries, for the
    team's folder changes (apps/team/folder_edits.py, apps/team/sites.py), the Folders tab's listing and what each
    member sees in their feed list (overlay_data).

    An audience is None for everyone, or the set of user ids that see a folder. A folder's own audience is everyone,
    or the teammates it is shared with and the team's owner, who sees every folder. Its effective audience is its own
    narrowed by every folder above it, so a child can narrow its parent's audience and never widen it. The team's top
    level folder is everyone's. People who have left keep their rows (TeamFolderMember), so callers that show people
    keep to the seats held now (seat_viewers).
    """

    def __init__(self, team):
        self.team_id = team.pk
        self.owner_id = team.owner_id
        self._feeds_of = None
        self.folders = {
            folder["id"]: folder
            for folder in TeamFolder.objects.filter(team_id=team.pk).values(
                "id",
                "parent_id",
                "title",
                "read_mode",
                "read_mode_since",
                "audience",
                "created_date",
                *TeamFolder.ICON_FIELDS,
            )
        }
        self.people = {
            TeamFolderMember.KIND_AUDIENCE: defaultdict(set),
            TeamFolderMember.KIND_ASSIGNED: defaultdict(set),
        }
        for folder_id, user_id, kind in TeamFolderMember.objects.filter(
            team_folder__team_id=team.pk
        ).values_list("team_folder_id", "user_id", "kind"):
            if kind in self.people:
                self.people[kind][folder_id].add(user_id)
        self.root_id = next(
            (folder_id for folder_id, folder in self.folders.items() if folder["parent_id"] is None), None
        )
        self.children = defaultdict(list)
        for folder_id, folder in self.folders.items():
            if folder["parent_id"] is not None:
                self.children[folder["parent_id"]].append(folder_id)
        # folders.py: the order every client sorts folders in (decision of 2026-11-28), as overlay_data does.
        for child_ids in self.children.values():
            child_ids.sort(key=lambda folder_id: (self.folders[folder_id]["title"].lower(), folder_id))

    def chain(self, folder_id):
        """The folder and every folder above it, the team's top level folder first. A folder is never moved into one
        inside it (apps/team/folder_edits.py), and the walk up stops at a repeat all the same."""
        chain = []
        while folder_id in self.folders and folder_id not in chain:
            chain.insert(0, folder_id)
            folder_id = self.folders[folder_id]["parent_id"]
        return chain

    def path(self, folder_id):
        """The folder's titles below the team's top level folder."""
        return [
            self.folders[chain_id]["title"] for chain_id in self.chain(folder_id) if chain_id != self.root_id
        ]

    def subtree(self, folder_id):
        """The folder and every folder inside it, each before the folders inside it."""
        folder_ids = [folder_id]
        for child_id in self.children[folder_id]:
            folder_ids.extend(self.subtree(child_id))
        return folder_ids

    def walk(self):
        """Every folder, the team's top level folder first and each folder before the folders inside it."""
        return self.subtree(self.root_id) if self.root_id is not None else []

    def folder_at(self, path):
        """The id of the folder at these titles below the team's top level folder, or None. Each title is matched as
        written, and failing that without regard to case."""
        folder_id = self.root_id
        for title in path:
            child_ids = self.children[folder_id]
            exact = [child_id for child_id in child_ids if self.folders[child_id]["title"] == title]
            folded = [
                child_id for child_id in child_ids if self.folders[child_id]["title"].lower() == title.lower()
            ]
            folder_id = (exact or folded or [None])[0]
            if folder_id is None:
                return None
        return folder_id

    def own_audience(self, folder_id):
        folder = self.folders[folder_id]
        if folder_id == self.root_id or folder["audience"] != TeamFolder.AUDIENCE_CHOSEN:
            return None
        return self.people[TeamFolderMember.KIND_AUDIENCE][folder_id] | {self.owner_id}

    def effective_audience(self, folder_id):
        audience = None
        for chain_id in self.chain(folder_id):
            audience = narrowed(audience, self.own_audience(chain_id))
        return audience

    def assignees(self, folder_id):
        return self.people[TeamFolderMember.KIND_ASSIGNED][folder_id]

    def effective_assignees(self, folder_id, time_off_map=None, seat_ids=None):
        """Folder assignees after applying active Time off covers (replacing off teammates with their active cover
        for this folder who sees it and isn't also off)."""
        raw = self.assignees(folder_id)
        if seat_ids is not None:
            raw = raw & seat_ids
        if not time_off_map:
            return set(raw)
        audience = self.effective_audience(folder_id)
        folder_key = str(folder_id)
        result = set()
        for uid in raw:
            if uid in time_off_map:
                cover_id = time_off_map[uid].get(folder_key)
                if (
                    cover_id
                    and cover_id not in time_off_map
                    and (seat_ids is None or cover_id in seat_ids)
                    and sees(audience, cover_id)
                ):
                    result.add(cover_id)
            else:
                result.add(uid)
        return result

    def feeds_of(self):
        """{folder_id: [the folder's sites in the order they were added]}: one query, made the first time it is
        asked. A folder holds a site once (TeamFeed's unique_together)."""
        if self._feeds_of is None:
            self._feeds_of = defaultdict(list)
            for folder_id, feed_id in (
                TeamFeed.objects.filter(team_id=self.team_id)
                .order_by("pk")
                .values_list("team_folder_id", "feed_id")
            ):
                self._feeds_of[folder_id].append(feed_id)
        return self._feeds_of

    def site_people(self, seat_ids):
        """{feed_id: SitePeople(viewers, readers, receivers)} for every team site, each a set of these seat holders'
        user ids: who sees the site in a team folder; who sees it in a shared folder, the most shared mode there is, so
        their read state of it is the team's (overlay_data's site_modes); and who sees it in a shared or read receipts
        folder, so the team records their reads of it (apps/team/reads.py)."""
        site_people = defaultdict(lambda: SitePeople(set(), set(), set()))
        for folder_id in self.walk():
            audience = self.effective_audience(folder_id)
            seeing = set(seat_ids) if audience is None else audience & set(seat_ids)
            mode = self.folders[folder_id]["read_mode"]
            for feed_id in self.feeds_of()[folder_id]:
                people = site_people[feed_id]
                people.viewers.update(seeing)
                if mode == TeamFolder.MODE_SHARED:
                    people.readers.update(seeing)
                if mode in TEAM_SITE_MODES:
                    people.receivers.update(seeing)
        return site_people

    def site_modes(self, seat_ids, feed_ids=None):
        """{(user_id, feed_id): the most shared read mode among the folders that hold the site and that the person
        sees}, for these seat holders and every team site, or only those among feed_ids. How a person reads each team
        site they see (apps/team/read_rows.py): with the team in a shared folder, on a read state of their own in a read
        receipts or personal one."""
        seat_ids = set(seat_ids)
        wanted = None if feed_ids is None else set(feed_ids)
        modes = {}
        for folder_id in self.walk():
            sites = self.feeds_of()[folder_id]
            if wanted is not None:
                sites = [feed_id for feed_id in sites if feed_id in wanted]
            if not sites:
                continue
            audience = self.effective_audience(folder_id)
            seeing = seat_ids if audience is None else audience & seat_ids
            mode = self.folders[folder_id]["read_mode"]
            for feed_id in sites:
                for user_id in seeing:
                    key = (user_id, feed_id)
                    modes[key] = more_shared(modes.get(key), mode)
        return modes

    def has_personal_folder(self):
        return any(folder["read_mode"] == TeamFolder.MODE_PERSONAL for folder in self.folders.values())

    def team_site_modes(self):
        """{feed_id: the most shared mode of every folder that holds it}: how the account holding the team's sites,
        which sees every folder, reads each one."""
        modes = {}
        for folder_id in self.walk():
            mode = self.folders[folder_id]["read_mode"]
            for feed_id in self.feeds_of()[folder_id]:
                modes[feed_id] = more_shared(modes.get(feed_id), mode)
        return modes


def narrowed(audience, own_audience):
    """An audience inherited from the folders above, narrowed by a folder's own. None is everyone."""
    if own_audience is None:
        return audience
    if audience is None:
        return own_audience
    return audience & own_audience


def sees(audience, user_id):
    return audience is None or user_id in audience


class FolderReach:
    """What a change to the team's folders by one seat may act on, asked under the team row lock once the seat may
    change the folders at all (apps/team/sites.py lock_folder_change). The owner and managers manage every folder, so
    their changes reach every one and read nothing for it. A member's changes reach only the folders they see in their
    feed list, read once from the team's folders (tree, a TeamFolderTree the change may use for the rest of its work): a
    folder they don't see is answered as one that isn't there, and anything a change would do to it is refused with
    managed_by_team, which names nothing of it."""

    def __init__(self, team, seat):
        self.seat = seat
        self.everything = seat.is_manager
        self.tree = None if self.everything else TeamFolderTree(team)

    def folder(self, folder_id):
        """Whether the change may act on this folder."""
        return self.everything or sees(self.tree.effective_audience(folder_id), self.seat.user_id)

    def whole(self, folder_id):
        """Whether it may also act on every folder inside this one, as a delete, a move or a change of who gets it
        does: a member's can't take, move or narrow a folder they don't see along with one they do."""
        return self.everything or all(self.folder(inner_id) for inner_id in self.tree.subtree(folder_id))

    def site(self, feed_id):
        """Whether a folder the change may act on holds this site."""
        if self.everything:
            return True
        feeds_of = self.tree.feeds_of()
        return any(
            feed_id in feeds_of[folder_id] and self.folder(folder_id) for folder_id in self.tree.folders
        )

    def title_refusal(self, team, parent_id, title, folder_id=None):
        """Why a folder titled title can't be in parent_id, folder_id being the folder that would take the title, or
        None. Another folder there with the title without regard to case, the way utils/feed_functions.py
        add_object_to_folder compares folder names, refuses it with folder_title_taken, or with managed_by_team for a
        member who doesn't see that folder. For the owner and managers it is read with one query, under the team row
        lock, so two of them giving one title at once can't both pass."""
        if self.everything:
            siblings = (
                TeamFolder.objects.filter(team_id=team.pk, parent_id=parent_id)
                .exclude(pk=folder_id)
                .values_list("pk", "title")
            )
        else:
            siblings = [
                (sibling_id, self.tree.folders[sibling_id]["title"])
                for sibling_id in self.tree.children[parent_id]
                if sibling_id != folder_id
            ]
        for sibling_id, sibling_title in siblings:
            if sibling_title.lower() == title.lower():
                return "folder_title_taken" if self.folder(sibling_id) else "managed_by_team"
        return None


def team_seats(team):
    """(user_id, username, role) of everyone holding a seat on the team, in the order they joined."""
    return list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .order_by("joined_date")
        .values_list("user_id", "user__username", "role")
    )


def seat_viewers(team, *audiences):
    """{user_id: username} of everyone holding a seat who is in any of these audiences: one query."""
    return {
        user_id: username
        for user_id, username, _ in team_seats(team)
        if any(sees(audience, user_id) for audience in audiences)
    }


def folder_viewers(team, team_folder_id):
    """(path, viewers) of one of the team's folders: its titles below the team's top level folder, and
    {user_id: username} of everyone holding a seat who sees it in their feed list (TeamFolderTree). Three
    queries."""
    tree = TeamFolderTree(team)
    return tree.path(team_folder_id), seat_viewers(team, tree.effective_audience(team_folder_id))


def team_folder_path_changed(team, old_path, new_path):
    """A team folder was renamed or moved. Call it in the change's transaction, under the team row lock, once the
    folder is at its new place: old_path and new_path are its titles below the team's top level folder before and
    after. It raises the team's folders_version, so nobody is served the folder at its old path, and once the change
    commits tells everyone who saw the folder at either path to reload their feed list, and moves what each of their
    accounts keeps under the folder's place (move_paths_on_commit): the owner's, where the team's training and folder
    settings are kept, and each teammate's own, each under the title their feed list gives the team's top level
    folder."""
    tree = TeamFolderTree(team)
    folder_id = tree.folder_at(new_path)
    old_parent_id = tree.folder_at(old_path[:-1])
    if folder_id is None or old_parent_id is None:
        audiences = [None]
    else:
        audiences = [
            narrowed(tree.effective_audience(old_parent_id), tree.own_audience(folder_id)),
            tree.effective_audience(folder_id),
        ]
    Team.bump_folders_version(team.pk)
    viewers = seat_viewers(team, *audiences)
    reload_on_commit(viewers.values())
    record_path_moves(team, viewers, [(old_path, new_path)])


def record_path_moves(team, user_ids, path_changes):
    """Move what each of these accounts, each holding a seat, keeps under a team folder's place along with the
    folder, for each of path_changes, a folder's (old_path, new_path) below the team's top level folder in the order
    the changes were made. Call it in the change's transaction, under the team row lock. Every move goes in one
    TeamPathMove, change by change, so each account's moves are applied in the order made (move_paths_on_commit); each
    path is under the title the account's feed list gives the team's top level folder. One query, besides the row.
    Raising folders_version and telling anyone to reload are the caller's."""
    root_titles = _root_titles(team, team.name)
    move_paths_on_commit(
        team,
        [
            (user_id, [root_titles[user_id]] + list(old_path), [root_titles[user_id]] + list(new_path))
            for old_path, new_path in path_changes
            for user_id in user_ids
        ],
    )


def team_renamed(team, old_name):
    """The team, under its row lock, was just renamed from old_name to team.name (Team.rename). Every member's title
    for the team's top level folder is settled for the new name (settle_root_titles), and once the rename commits
    everyone is told to reload their feed list, and what each account keeps under the old title moves to the new
    one (move_paths_on_commit)."""
    old_titles = _root_titles(team, old_name)
    settle_root_titles(team)
    new_titles = _root_titles(team, team.name)
    reload_on_commit(username for _, username, _ in team_seats(team))
    move_paths_on_commit(
        team,
        [
            (user_id, [old_titles[user_id]], [title])
            for user_id, title in new_titles.items()
            if user_id in old_titles
        ],
    )


def _root_titles(team, team_name):
    """{user_id: the title of the team's top level folder in their feed list} for everyone holding a seat, for a team
    called team_name (TeamMember.folder_title, settled_root_title)."""
    return {
        user_id: folder_title or team_name
        for user_id, folder_title in TeamMember.objects.filter(
            team_id=team.pk, status=TeamMember.STATUS_ACTIVE
        ).values_list("user_id", "folder_title")
    }


def move_paths_on_commit(team, moves):
    """Move what each account keeps under a folder's old place to its new one, each of moves an account's (user_id,
    old_path, new_path). Call it in the change's transaction, under the team row lock. The moves are kept in a
    TeamPathMove written in that transaction, so the team's rows are in the order its changes were made and none is
    lost to a crash after the commit, and once the change commits a task applies every move the team has waiting,
    oldest first (apps/team/tasks.py MoveTeamFolderPaths, apply_path_moves). A move takes the account's classifier
    lock, its auth_user row (apps/reader/folders.py move_folder_path), which is never taken under the team row lock
    this change holds."""
    # folders.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py, which imports
    # this module.
    from apps.team.tasks import MoveTeamFolderPaths

    moves = [
        [user_id, list(old_path), list(new_path)]
        for user_id, old_path, new_path in moves
        if old_path != new_path
    ]
    if moves:
        TeamPathMove.objects.create(team_id=team.pk, moves=moves)
        team_id = team.pk
        transaction.on_commit(lambda: MoveTeamFolderPaths.delay(team_id=team_id))


def apply_path_moves(team_id):
    """Apply the path moves a team has waiting (TeamPathMove), oldest first, until none is left. Call it outside any
    transaction, as its task does.

    The team's queue is held by a lock of its own, a PostgreSQL session lock on the team's id (path_move_queue), never
    an account's row, so a second run for the team, on another worker or a retry, waits for the run before it and then
    carries on with the next row: no move is applied before one made earlier. Within a row each account's move runs
    in a transaction of its own (apps/reader/folders.py move_folder_path) with the row's count of accounts done
    (moves_done), so the account's classifier lock, its auth_user row, is held from the start of its move until that
    count commits and let go before the next account's starts, and training saves and logins never wait on the rest
    of the team's. Each count writes one number, however many accounts the row lists. The row is deleted once every
    account is done.

    A move that fails leaves the row first in line, its count at the failed account, for the next run: its task's
    retry, the team's next path move or the hourly finish_left_path_moves. What the failed move changed in Postgres
    goes back with its count. What it moved in Mongo stays moved, and the next run's move of that account finds
    nothing left at the old place for it. An account deleted since has nothing to move. A row written before the count
    was kept has none, and its moves are the accounts it had still to do, so it starts from its first."""
    with path_move_queue(team_id):
        while True:
            path_move = TeamPathMove.objects.filter(team_id=team_id).order_by("pk").first()
            if not path_move:
                return
            moves = path_move.moves
            user_ids = [user_id for user_id, _, _ in moves]
            existing_ids = set(User.objects.filter(pk__in=user_ids).values_list("pk", flat=True))
            for done in range(path_move.moves_done or 0, len(moves)):
                user_id, old_path, new_path = moves[done]
                with transaction.atomic():
                    if user_id in existing_ids:
                        move_folder_path(user_id, old_path, new_path)
                    TeamPathMove.objects.filter(pk=path_move.pk).update(moves_done=done + 1)
            path_move.delete()


@contextmanager
def path_move_queue(team_id):
    """Hold the team's path move queue (apply_path_moves) until the block ends: a PostgreSQL session level advisory
    lock on the team's id, waited for while another run holds it. It is no row of any table, so holding it keeps
    nobody's training or login waiting, and it is let go when the block ends, or with the connection if the worker
    dies."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_lock(%s, %s)", [PATH_MOVE_QUEUE_LOCK, team_id])
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s, %s)", [PATH_MOVE_QUEUE_LOCK, team_id])


def finish_left_path_moves(now=None):
    """Queue the waiting path moves of every team with one still waiting PATH_MOVES_LEFT_AFTER its commit: its task
    was lost between the commit and the queue, or ran out of retries (apps/team/tasks.py FinishTeamPathMoves).
    """
    # folders.py: apps/team/tasks.py imports this module.
    from apps.team.tasks import MoveTeamFolderPaths

    cutoff = (now or datetime.datetime.now()) - PATH_MOVES_LEFT_AFTER
    team_ids = (
        TeamPathMove.objects.filter(created_date__lt=cutoff)
        .order_by("team_id")
        .values_list("team_id", flat=True)
        .distinct()
    )
    for team_id in list(team_ids):
        MoveTeamFolderPaths.delay(team_id=team_id)


def reload_on_commit(usernames):
    usernames = sorted(set(usernames))
    transaction.on_commit(lambda: publish_reload(usernames))


def publish_reload(usernames):
    """Tell each of these accounts' open clients to load their feed list again, as every client handles."""
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    for username in usernames:
        r.publish(username, "reload:feeds")


def team_folder_listing(team, member):
    """The team's folders for the Folders tab and the folder dialog (apps/team/views.py folders), as the seat member
    sees them. The owner and managers get every folder, those whose audience leaves them out included, since they
    manage them. A member gets the folders they see in their feed list. can_edit is whether they may change them
    (TeamMember.can_edit_folders, asked of the team row given): always for the owner and managers, and for a member
    while the team lets its members, who then change the folders listed to them.

    Each folder, the team's top level folder first and each before the folders inside it, has its id, its parent's
    (None for the top level folder, whose title is the team's name), its path below the top level folder, icon and
    read mode, its own audience ("everyone", or the user ids it is shared with, the owner always among them), its
    effective audience after the folders above narrow it, its assignees, and its sites. A site has its feed id, the
    title the team gives it, the favicon fields the web draws a site with, its average stories a month, the other
    listed folders that hold it, whether the team muted it, and who muted it for the team and when ({"user_id",
    "username", "date"}, or None when it is not muted or nobody on the team muted it). People who have left are in no
    audience or assignment. Six queries, one more when a listed site is muted, and one for the members' photos.
    """
    tree = TeamFolderTree(team)
    seats = team_seats(team)
    seat_ids = {user_id for user_id, _, _ in seats}
    photos = profile_photos(list(seat_ids))
    can_edit = member.can_edit_folders(team)

    def shown(audience):
        return "everyone" if audience is None else sorted(audience & seat_ids)

    folder_ids = [
        folder_id
        for folder_id in tree.walk()
        if member.is_manager or sees(tree.effective_audience(folder_id), member.user_id)
    ]
    placements = defaultdict(list)
    sites_of = defaultdict(list)
    for folder_id, feed_id in (
        TeamFeed.objects.filter(team_id=team.pk, team_folder_id__in=folder_ids)
        .order_by("pk")
        .values_list("team_folder_id", "feed_id")
    ):
        sites_of[folder_id].append(feed_id)
        placements[feed_id].append(folder_id)
    feeds = {feed.pk: feed for feed in Feed.objects.filter(pk__in=list(placements))}
    owner_rows = {
        feed_id: (active, user_title)
        for feed_id, active, user_title in UserSubscription.objects.filter(
            user_id=team.state_holder_id, feed_id__in=list(placements)
        ).values_list("feed_id", "active", "user_title")
    }
    muted_feed_ids = [feed_id for feed_id, (active, _) in owner_rows.items() if not active]
    muted_by = {}
    if muted_feed_ids:
        muted_by = {
            feed_id: {"user_id": user_id, "username": username, "date": muted_date}
            for feed_id, user_id, username, muted_date in TeamSiteMute.objects.filter(
                team_id=team.pk, feed_id__in=muted_feed_ids
            ).values_list("feed_id", "muted_by_id", "muted_by__username", "muted_date")
        }

    def site(folder_id, feed_id):
        feed = feeds[feed_id]
        active, user_title = owner_rows.get(feed_id, (True, None))
        return {
            "feed_id": feed_id,
            "feed_title": user_title or feed.feed_title,
            "favicon_url": feed.favicon_url,
            "favicon_color": feed.favicon_color,
            "favicon_fade": feed.favicon_fade(),
            "favicon_border": feed.favicon_border(),
            "favicon_text_color": feed.favicon_text_color(),
            "stories_per_month": feed.average_stories_per_month,
            "also_in": [other_id for other_id in placements[feed_id] if other_id != folder_id],
            "muted": not active,
            "muted_by": None if active else muted_by.get(feed_id),
        }

    schedules = {}
    open_time_off = []
    time_off_map = {}
    eval_fn = None
    nearest_fn = None
    gaps_fn = None
    now_ts = None
    if team.schedules_since is not None:
        from apps.team.schedules import (
            active_time_off_map,
            evaluate_duty,
            load_open_time_off,
            load_team_schedules,
            nearest_schedule,
            now_unix,
            weekly_gaps_hours,
        )

        schedules = load_team_schedules(team)
        open_time_off = load_open_time_off(team)
        time_off_map = active_time_off_map([row for row in open_time_off if row["active"]])
        eval_fn = evaluate_duty
        nearest_fn = nearest_schedule
        gaps_fn = weekly_gaps_hours
        now_ts = now_unix()

    folders = []
    if tree.root_id is None:
        # folders.py: a team with no folder yet lists its empty top level folder, where managers add the first
        # ones, as overlay_data shows it.
        folders.append(
            {
                "id": None,
                "parent_id": None,
                "title": team.name,
                "path": [],
                "icon": None,
                "read_mode": TeamFolder.MODE_SHARED,
                "audience": "everyone",
                "effective_audience": "everyone",
                "assignees": [],
                "sites": [],
            }
        )
    for folder_id in folder_ids:
        folder = tree.folders[folder_id]
        eff_aud = tree.effective_audience(folder_id)
        entry = {
            "id": folder_id,
            "parent_id": folder["parent_id"],
            "title": team.name if folder_id == tree.root_id else folder["title"],
            "path": tree.path(folder_id),
            "icon": TeamFolder.icon_json(*(folder[field] for field in TeamFolder.ICON_FIELDS)),
            "read_mode": folder["read_mode"],
            "audience": shown(tree.own_audience(folder_id)),
            "effective_audience": shown(eff_aud),
            "assignees": sorted(tree.assignees(folder_id) & seat_ids),
            "sites": [site(folder_id, feed_id) for feed_id in sites_of[folder_id]],
        }
        if team.schedules_since is not None:
            own_sched = schedules.get(folder_id)
            sched_fid, inherited_plan = nearest_fn(tree, schedules, folder_id)
            viewers = seat_ids if eff_aud is None else (eff_aud & seat_ids)
            entry["effective_assignees"] = sorted(
                tree.effective_assignees(folder_id, time_off_map, seat_ids=seat_ids)
            )
            entry["schedule"] = own_sched
            entry["schedule_folder_id"] = sched_fid
            if inherited_plan is not None:
                sched_assignees = sorted(tree.assignees(sched_fid) & seat_ids)
                duty = eval_fn(
                    inherited_plan,
                    sched_fid,
                    sched_assignees,
                    at=now_ts,
                    time_off_map=time_off_map,
                    viewers=viewers,
                )
                entry["on_duty"] = duty["scheduled"]
                entry["schedule_fallback"] = duty["fallback"]
                entry["next_change"] = duty["next_change"]
                entry["next_on_duty"] = duty["next_on_duty"]
                entry["gaps_hours"] = gaps_fn(inherited_plan, sched_assignees)
        folders.append(entry)
    listing = {
        "team_id": team.pk,
        "can_edit": can_edit,
        "members": [
            {"user_id": user_id, "username": username, "photo_url": photos.get(user_id), "role": role}
            for user_id, username, role in seats
        ],
        "folders": folders,
    }
    if team.schedules_since is not None:
        listing["time_off"] = open_time_off
    return listing


def more_shared(mode, other_mode):
    if mode is None:
        return other_mode
    return max(mode, other_mode, key=TeamFolder.MODE_ORDER.index)


def _top_level_titles(personal_tree):
    """The person's own top level folder titles, lowercased, as utils/feed_functions.py add_object_to_folder
    compares folder names."""
    return {title.lower() for item in personal_tree if isinstance(item, dict) for title in item}


def _personal_tree(user_id):
    folders = (
        UserSubscriptionFolders.objects.filter(user_id=user_id).values_list("folders", flat=True).first()
    )
    return json.decode(folders) if folders else []


def stored_root_title(user, team_name, personal_tree=None, profile=None):
    """What TeamMember.folder_title holds for this person on a team of this name: None when none of their own top
    level folders has the team's name, so the team's folder takes the name, and otherwise "<team> (Team)" in their
    language, numbered when they have that folder too. Their own folders are never renamed."""
    if personal_tree is None:
        personal_tree = _personal_tree(user.pk)
    taken = _top_level_titles(personal_tree)
    if team_name.lower() not in taken:
        return None
    with account_translation(profile or user.profile):
        alternate = gettext("%(team)s (Team)") % {"team": team_name}
    title = alternate
    number = 2
    while title.lower() in taken:
        title = "%s %s" % (alternate, number)
        number += 1
    return title


def settled_root_title(member, personal_tree, profile=None):
    """The title of the team's top level folder in this member's feed list. A stored title stays even once the
    folder it made way for is renamed. A private top level folder that took the title some other way since (one
    that was made before it could be refused) gets the title settled again and stored now, so the two never share
    a flat path and hide each other's sites (flatten_tree)."""
    team_name = member.team.name
    title = member.folder_title or team_name
    if title.lower() not in _top_level_titles(personal_tree):
        return title
    if profile is None:
        profile = member.user.profile
    folder_title = stored_root_title(member.user, team_name, personal_tree, profile)
    TeamMember.objects.filter(pk=member.pk).update(folder_title=folder_title)
    member.folder_title = folder_title
    return folder_title or team_name


def settle_root_titles(team):
    """Every active member's TeamMember.folder_title for the team's current name, after a rename (Team.rename)."""
    members = TeamMember.objects.filter(team=team, status=TeamMember.STATUS_ACTIVE).select_related(
        "user__profile"
    )
    for member in members:
        folder_title = stored_root_title(member.user, team.name, profile=member.user.profile)
        if folder_title != member.folder_title:
            TeamMember.objects.filter(pk=member.pk).update(folder_title=folder_title)
