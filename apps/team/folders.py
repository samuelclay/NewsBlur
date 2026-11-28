"""The team folders one member sees, merged into their feed list at read time (apps/reader/folders.py
resolve_folders), and the title of the team's top level folder for each member.

What a member may see is cached per member under the team's folders_version, which every change to the team's
folders or members raises (Team.bump_folders_version), so a change is never served from an older copy. The parts
that follow a member's own seat, their role and the top level folder's title, are read with the membership on every
request and are never cached."""

from collections import defaultdict

from django.core.cache import cache
from django.utils.translation import gettext

from apps.reader.folders import tree_feed_ids
from apps.reader.models import UserSubscriptionFolders
from apps.team.models import (
    Team,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    profile_photos,
)
from utils import json_functions as json
from utils.languages import account_translation

OVERLAY_CACHE_SECONDS = 60 * 60 * 24
# folders.py: the modes that make a site a team site, in team_sites.
TEAM_SITE_MODES = (TeamFolder.MODE_RECEIPTS, TeamFolder.MODE_SHARED)


def overlay_cache_key(team_id, folders_version, user_id):
    return "team:overlay:%s:%s:%s" % (team_id, folders_version or 0, user_id)


class TeamOverlay:
    """One member's view of their team's folders. tree is the content of the team's top level folder, titled
    root_title in their feed list, holding the folders they may see with their feed ids. folders maps each flat
    path, as UserSubscriptionFolders.flatten_folders names it, to the folder's id, path, read mode, audience,
    assignees and whether this member can edit it. The audience is "everyone" or the user ids it narrows to, its
    parents' narrowing included and the team's owner always among them. The top level folder's entry also names the
    team, this member's role and the
    members. site_modes
    maps each site to the most shared mode, "receipts" or "shared", among the folders this member sees that hold it.
    icons maps flat paths to folder icons."""

    def __init__(self, member, root_title, data):
        team = member.team
        self.team_id = team.pk
        self.team_name = team.name
        self.role = member.role
        self.root_title = root_title
        self.can_edit = member.is_manager
        self.tree = data["tree"]
        self.site_modes = data["site_modes"]
        self.members = data["members"]
        self.feed_ids = set(tree_feed_ids(self.tree))
        self.folders = {}
        self.icons = {}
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
            if not entry["path"]:
                info.update(
                    root=True,
                    team_id=self.team_id,
                    team_name=self.team_name,
                    role=self.role,
                    members=self.members,
                )
            self.folders[flat_path] = info
            if entry["icon"]:
                self.icons[flat_path] = entry["icon"]


def team_overlay(user, personal_tree, profile=None):
    """The TeamOverlay of a User or a user id, or None when they hold no seat on an active team. Everyone on an
    active team carries the Pro flags (apps/team/grants.py), so a User without them, or a user id given with a
    profile without them, costs nothing; otherwise this is one indexed query, then one cache read for a teammate.
    """
    if isinstance(user, int):
        user_id = user
    else:
        user_id, profile = user.pk, user.profile
    if profile is not None and not profile.is_pro:
        return None
    member, data = _seat_and_overlay_data(user_id)
    if not member:
        return None
    return TeamOverlay(member, settled_root_title(member, personal_tree, profile), data)


def visible_team_site_ids(user):
    """The sites in the team folders this User sees, every team site for the team's owner, or an empty set when they
    hold no seat on an active team. Costs what team_overlay costs without reading the person's own folders."""
    if not user.profile.is_pro:
        return set()
    member, data = _seat_and_overlay_data(user.pk)
    if not member:
        return set()
    return set(tree_feed_ids(data["tree"]))


def team_folders_stamp(user):
    """The team whose folders this User sees and the version they are at, or "" on no active team: a part for the
    key of anything cached from a person's folders, so a copy made while they could see a team folder is not served
    once they can't or the folders change. Nothing for an account without Pro, one indexed query otherwise."""
    if not user.profile.is_pro:
        return ""
    member = _seat(user.pk)
    if not member:
        return ""
    return "%s:%s" % (member.team_id, member.team.folders_version or 0)


def _seat(user_id):
    """This account's seat on an active team, with the team, or None: one indexed query."""
    return (
        TeamMember.objects.select_related("team")
        .filter(
            user_id=user_id,
            status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
        )
        .first()
    )


def _seat_and_overlay_data(user_id):
    """This account's seat on an active team and the overlay_data cached for it, or (None, None): one indexed query,
    then one cache read."""
    member = _seat(user_id)
    if not member:
        return None, None
    team = member.team
    key = overlay_cache_key(team.pk, team.folders_version, user_id)
    data = cache.get(key)
    if data is None:
        data = overlay_data(team.pk, team.owner_id, user_id)
        cache.set(key, data, OVERLAY_CACHE_SECONDS)
    return member, data


def overlay_data(team_id, owner_id, user_id):
    """What team_overlay caches for one member, with paths below the team's top level folder: four queries for the
    folders, their sites, their people and the members, and one for the members' photos. A folder shared with
    chosen teammates is always shared with the team's owner too, whose account holds every team site."""
    members = list(
        TeamMember.objects.filter(team_id=team_id, status=TeamMember.STATUS_ACTIVE)
        .order_by("joined_date")
        .values_list("user_id", "user__username")
    )
    member_ids = [member_id for member_id, _ in members]
    photos = profile_photos(member_ids)
    folders = list(
        TeamFolder.objects.filter(team_id=team_id).values(
            "id", "parent_id", "title", "read_mode", "audience", *TeamFolder.ICON_FIELDS
        )
    )
    feeds_of = defaultdict(list)
    for folder_id, feed_id in (
        TeamFeed.objects.filter(team_id=team_id).order_by("pk").values_list("team_folder_id", "feed_id")
    ):
        # folders.py: a folder holds a site once (TeamFeed's unique_together).
        feeds_of[folder_id].append(feed_id)
    # folders.py: people who have left keep their rows for a rejoin, and are never in an audience or assigned.
    people_of = {
        TeamFolderMember.KIND_AUDIENCE: defaultdict(set),
        TeamFolderMember.KIND_ASSIGNED: defaultdict(set),
    }
    for folder_id, person_id, kind in TeamFolderMember.objects.filter(
        team_folder__team_id=team_id, user_id__in=member_ids
    ).values_list("team_folder_id", "user_id", "kind"):
        if kind in people_of:
            people_of[kind][folder_id].add(person_id)

    root = next((folder for folder in folders if folder["parent_id"] is None), None)
    children_of = defaultdict(list)
    for folder in folders:
        if folder["parent_id"] is not None:
            children_of[folder["parent_id"]].append(folder)
    for children in children_of.values():
        children.sort(key=lambda folder: (folder["title"].lower(), folder["id"]))

    entries = []
    site_modes = {}

    def visible_tree(folder, path, inherited_audience):
        """The folder's tree for this member, or None when they can't see it. An audience is None for everyone."""
        if folder is root or folder["audience"] == TeamFolder.AUDIENCE_EVERYONE:
            audience = inherited_audience
        else:
            own_audience = people_of[TeamFolderMember.KIND_AUDIENCE][folder["id"]] | {owner_id}
            audience = own_audience if inherited_audience is None else inherited_audience & own_audience
        if audience is not None and user_id not in audience:
            return None
        entries.append(
            {
                "id": folder["id"],
                "path": path,
                "read_mode": folder["read_mode"],
                "audience": TeamFolder.AUDIENCE_EVERYONE if audience is None else sorted(audience),
                "assignees": sorted(people_of[TeamFolderMember.KIND_ASSIGNED][folder["id"]]),
                "icon": TeamFolder.icon_json(*(folder[field] for field in TeamFolder.ICON_FIELDS)),
            }
        )
        tree = list(feeds_of[folder["id"]])
        if folder["read_mode"] in TEAM_SITE_MODES:
            for feed_id in tree:
                site_modes[feed_id] = more_shared(site_modes.get(feed_id), folder["read_mode"])
        for child in children_of[folder["id"]]:
            child_tree = visible_tree(child, path + [child["title"]], audience)
            if child_tree is not None:
                tree.append({child["title"]: child_tree})
        return tree

    if root:
        tree = visible_tree(root, [], None)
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
    return {
        "tree": tree,
        "folders": entries,
        "site_modes": site_modes,
        "members": [
            {"user_id": member_id, "username": username, "photo_url": photos.get(member_id)}
            for member_id, username in members
        ],
    }


def folder_viewers(team, team_folder_id):
    """(path, viewers) of one of the team's folders: its titles below the team's top level folder, and
    {user_id: username} of everyone holding a seat who sees it in their feed list. That is overlay_data's rule
    asked for every member at once: a folder shared with chosen teammates is seen by them and the team's owner, and
    only by those who also see every folder above it. Two or three queries."""
    folders = {
        folder["id"]: folder
        for folder in TeamFolder.objects.filter(team_id=team.pk).values(
            "id", "parent_id", "title", "audience"
        )
    }
    chain = []
    folder = folders.get(team_folder_id)
    while folder is not None:
        chain.insert(0, folder)
        folder = folders.get(folder["parent_id"])
    path = [folder["title"] for folder in chain if folder["parent_id"] is not None]
    viewers = dict(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .order_by("joined_date")
        .values_list("user_id", "user__username")
    )
    chosen_ids = [
        folder["id"]
        for folder in chain
        if folder["parent_id"] is not None and folder["audience"] == TeamFolder.AUDIENCE_CHOSEN
    ]
    if chosen_ids:
        audiences = defaultdict(set)
        for folder_id, user_id in TeamFolderMember.objects.filter(
            team_folder_id__in=chosen_ids, kind=TeamFolderMember.KIND_AUDIENCE
        ).values_list("team_folder_id", "user_id"):
            audiences[folder_id].add(user_id)
        for folder_id in chosen_ids:
            audience = audiences[folder_id] | {team.owner_id}
            viewers = {user_id: username for user_id, username in viewers.items() if user_id in audience}
    return path, viewers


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
