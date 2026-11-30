"""Move to team: the team's owner or a manager, or a member while the team lets its members change its folders
(apps/team/models.py TeamMember.can_edit_folders), gives the team one of their own folders, or one of their own sites
(apps/team/views.py move_to_team_preview and move_to_team). A member's move goes only into team folders they see, and
what is said of a manager's sites below is true of a member's. A folder leaves their own folders and becomes a team
folder with the same sites, each folder inside it a team folder inside that one, or joins a team folder they pick. A
site leaves every one of their own folders for a team folder. Newsletters, briefings and private branches stay in their
own folders (apps/team/sites.py personal_site_reason), and so does each folder of theirs that holds one, holding those.

A team site is the owner's subscription (apps/team/sites.py), so what moves depends on who follows it:
- The owner's own sites are the team's as they stand. Their folder's training, auto mark read and other settings kept
  under its place follow it to the team folder's place (apps/reader/folders.py move_folder_path), and its icon becomes
  the team folder's.
- A manager's site the owner doesn't follow becomes the owner's subscription with what the manager kept for it: its
  title, mute and auto mark read with the row, then its read state, manual unreads, training, AI prompts, notification
  settings and icon. Read state is a union: a story either account has read is read.
- A manager's site the owner already follows keeps the owner's state, the team's. The manager's subscription goes, and
  their training on it is added only where the owner has no rule for the same thing.
A manager's saved stories stay theirs. A manager's moved site leaves every one of their own folders, since their
subscription is the team's now; the owner's stays in any other folder of theirs that files it.

The tables change in one transaction under the team row lock: the team's folders and sites, the subscriptions and the
mover's own folders. What Redis and Mongo keep moves after the commit, from a TeamMove row written in that transaction
(finish_team_move): in the request for a few sites, in a task for more, and from the hourly FinishTeamMoves for one a
crash left behind. Every step of it finds what has already moved gone from where it was, so it can run again, and a site
is either still the mover's own as it was or the team's."""

import datetime
from collections import defaultdict
from contextlib import contextmanager

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from mongoengine.errors import NotUniqueError
from pymongo import ReadPreference

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    move_classifier,
)
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.reader.folders import move_folder_path
from apps.reader.models import (
    MCustomFeedIcon,
    MFolderIcon,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.rss_feeds.models import Feed
from apps.team.folder_edits import FAILURE_MESSAGES, clean_folder_title, folder_failure
from apps.team.folders import (
    FolderReach,
    TeamFolderTree,
    publish_reload,
    seat_viewers,
    sees,
)
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamMove,
)
from apps.team.read_rows import settle_read_rows_on_commit
from apps.team.search_indexing import index_search_on_commit
from apps.team.sites import (
    RECOUNT_BATCH_SIZE,
    lock_folder_change,
    personal_site_reason,
    team_moving,
)
from utils import json_functions as json
from utils import log as logging
from utils.folder_paths import InvalidFolderPath, resolve_folder_path

# move_to_team.py: a move handing over at most this many sites' read state and training finishes in the request, and
# a bigger one in a task (FinishTeamMove), so the request stays quick.
INLINE_HANDOVER_SITES = 5
# move_to_team.py: a TeamMove still here this long after its commit lost its task, and FinishTeamMoves finishes it.
LEFT_BEHIND_AFTER = datetime.timedelta(minutes=10)
# move_to_team.py: how many sites one transaction of finish_team_move hands over under the team row lock, so the
# team's changes wait on a finish for a short while at a time however many sites it has.
FINISH_BATCH_SIZE = 50
# move_to_team.py: how many times a site's read state handover starts again because a story of the site was marked
# read or unread while it worked out what to copy (_hand_over_read_state), before it leaves the rest for a later
# finish, so a busy site never holds the team row lock for long.
HANDOVER_ATTEMPTS = 3
# move_to_team.py: the training a site has on its own, scope "feed" with the site's id (apps/analyzer/models.py).
SITE_TRAINING_CLASSES = (
    MClassifierTitle,
    MClassifierAuthor,
    MClassifierTag,
    MClassifierText,
    MClassifierUrl,
    MClassifierFeed,
)

MOVES = "moves"
ALREADY_IN_FOLDER = "already_in_folder"
STAYS_PRIVATE = "stays_private"

# move_to_team.py: whose state a moved site keeps (SitePlan.handover). None is the owner's own site.
TAKEN = "taken"
MERGED = "merged"


class MoveRequest:
    """What a Move to team names: one of the mover's own folders by its titles from their top level down
    (folder_path), or one of their own sites (feed_id), and where it goes: a team folder there already is
    (to_folder_id), or a new one titled title inside the team folder parent_id, the team's top level folder when that
    is None. A folder named with neither goes into a new team folder with its own title, and a site with neither into
    the team's top level folder."""

    def __init__(self, folder_path=None, feed_id=None, to_folder_id=None, title=None, parent_id=None):
        self.folder_path = folder_path
        self.feed_id = feed_id
        self.to_folder_id = to_folder_id
        self.title = title
        self.parent_id = parent_id


class SitePlan:
    """What happens to one of the mover's sites: it moves, or it is already in each team folder it would go into, or it
    stays in their own folders for reason."""

    def __init__(self, feed, title, reason):
        self.feed = feed
        self.title = title
        self.reason = reason
        self.own_paths = []
        self.targets = []
        self.team_folder_ids = []
        self.also_leaves = []
        self.handover = None

    @property
    def moves(self):
        return self.reason is None


class FolderPlan:
    """A folder the move takes to the team, or a folder of the mover's inside it: what it holds, which team folder it
    becomes or joins, and whether it stays in their own folders holding sites that stay there. A folder whose sites all
    stay stays whole and becomes no team folder."""

    def __init__(self, own_path, title, parent=None):
        self.own_path = own_path
        self.title = title
        self.parent = parent
        self.children = []
        self.feed_ids = []
        self.moving = 0
        self.private = 0
        self.team_folder_id = None
        self.team_path = None
        self.creates = False
        self.made_titles = set()

    @property
    def goes(self):
        """Whether it becomes or joins a team folder: it holds a site that moves, or holds no site at all, inside a
        folder that goes too."""
        if self.parent is not None and not self.parent.goes:
            return False
        return self.moving > 0 or self.private == 0

    @property
    def stays(self):
        return self.private > 0

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


def _refusal(reason, **extra):
    refusal = folder_failure(reason)
    refusal.update(extra)
    return refusal


def _placements(tree, path=()):
    """(own path, feed id) of every site filed in a folder tree, at the top level with the path []."""
    for item in tree:
        if isinstance(item, int):
            yield list(path), item
        elif isinstance(item, dict):
            for title, children in item.items():
                yield from _placements(children, (*path, title))


def _without(tree, feed_ids):
    """A folder tree with these sites taken out of every folder. The folders stay, empty or not, as a site's delete
    leaves them."""
    kept = []
    for item in tree:
        if isinstance(item, int):
            if item not in feed_ids:
                kept.append(item)
        elif isinstance(item, dict):
            kept.append({title: _without(children, feed_ids) for title, children in item.items()})
    return kept


class MovePlan:
    """A Move to team worked out against the team's folders (a TeamFolderTree) and the mover's own folders as they
    stand: refusal is the refusal of the whole move, or None. The preview shows it, and move_to_team makes it, read
    again under the team row lock."""

    def __init__(self, team, mover, reach, personal_tree, move_request):
        self.team = team
        self.mover = mover
        self.owner_id = team.owner_id
        # move_to_team.py: the team folders the move may act on (apps/team/folders.py FolderReach): every one for the
        # owner and managers, and those they see for a member, who is told of no other.
        self.reach = reach
        self.tree = reach.tree or TeamFolderTree(team)
        self.personal_tree = personal_tree
        self.request = move_request
        self.sites = {}
        self.top = None
        self.destination = None
        # move_to_team.py: whether the sites were worked out, so a refusal can still be shown with them.
        self.planned = False
        self.refusal = self._plan()

    def _plan(self):
        request, tree = self.request, self.tree
        if (request.folder_path is None) == (request.feed_id is None):
            return _refusal("missing_move")
        for folder_id in (request.to_folder_id, request.parent_id):
            if folder_id is not None and (folder_id not in tree.folders or not self.reach.folder(folder_id)):
                return _refusal("not_found")

        if request.folder_path is not None:
            try:
                children = resolve_folder_path(self.personal_tree, request.folder_path)
            except InvalidFolderPath:
                return _refusal("folder_changed")
            path = list(request.folder_path)
            self.top = FolderPlan(path, path[-1])
            self._read_folder(self.top, children)
            feed_ids = list(dict.fromkeys(feed_id for node in self.top.walk() for feed_id in node.feed_ids))
            self._plan_sites(feed_ids)
            for node in self.top.walk():
                for feed_id in node.feed_ids:
                    if feed_id in self.sites:
                        self.sites[feed_id].own_paths.append(node.own_path)
            self._count(self.top)
            self.destination = self.top
        else:
            own_paths = [
                path for path, feed_id in _placements(self.personal_tree) if feed_id == request.feed_id
            ]
            self._plan_sites([request.feed_id] if own_paths else [])
            site = self.sites.get(request.feed_id)
            if not site:
                return _refusal("not_found")
            site.own_paths = own_paths
            self.destination = FolderPlan(None, None)
            if request.to_folder_id is None and request.title is None:
                self.destination.team_folder_id = tree.root_id
                self.destination.team_path = []
        self.planned = True

        if self.top and not self.top.goes:
            return _refusal("nothing_to_move")
        refusal = self._map_destination()
        if refusal:
            return refusal
        if self.top:
            for child in self.top.children:
                refusal = self._map(child, self.top)
                if refusal:
                    return refusal
        # move_to_team.py: the folders each site goes into, from one walk of the moved folder, each in the order the
        # walk meets it, so a folder of thousands of sites costs one pass rather than a pass per site.
        targets = defaultdict(list)
        if self.top:
            for node in self.top.walk():
                if node.goes:
                    for feed_id in node.feed_ids:
                        targets[feed_id].append(node)
        for site in self.sites.values():
            if not site.moves:
                continue
            site.targets = targets[site.feed.pk] if self.top else [self.destination]
        if self.top is None:
            site = self.sites[request.feed_id]
            if not site.moves:
                return _refusal(site.reason)
        return None

    def _read_folder(self, node, children):
        """The folders and sites inside one of the mover's own folders, in the order their folders keep them."""
        # move_to_team.py: the sites already listed for this folder, so a folder of thousands isn't searched for each.
        listed = set()
        for item in children:
            if isinstance(item, int):
                if item not in listed:
                    listed.add(item)
                    node.feed_ids.append(item)
            elif isinstance(item, dict):
                for title, grandchildren in item.items():
                    child = FolderPlan(node.own_path + [title], title, parent=node)
                    node.children.append(child)
                    self._read_folder(child, grandchildren)

    def _plan_sites(self, feed_ids):
        """What happens to each of these sites, leaving out any the mover holds no subscription to: those stay filed
        where they are, as if they were staying private, and are not shown."""
        feeds = Feed.objects.in_bulk(feed_ids)
        mover_titles = dict(
            UserSubscription.objects.filter(user_id=self.mover.pk, feed_id__in=feed_ids).values_list(
                "feed_id", "user_title"
            )
        )
        if self.mover.pk == self.owner_id:
            owner_follows = set(mover_titles)
        else:
            owner_follows = set(
                UserSubscription.objects.filter(user_id=self.owner_id, feed_id__in=feed_ids).values_list(
                    "feed_id", flat=True
                )
            )
        team_folder_ids = defaultdict(list)
        for feed_id, folder_id in TeamFeed.objects.filter(
            team_id=self.team.pk, feed_id__in=feed_ids
        ).values_list("feed_id", "team_folder_id"):
            team_folder_ids[feed_id].append(folder_id)
        moved_path = self.request.folder_path
        own_paths = defaultdict(list)
        if moved_path is not None and self.mover.pk != self.owner_id:
            for path, feed_id in _placements(self.personal_tree):
                if path[: len(moved_path)] != list(moved_path):
                    own_paths[feed_id].append(path)
        for feed_id in feed_ids:
            feed = feeds.get(feed_id)
            if not feed or feed_id not in mover_titles:
                continue
            site = SitePlan(feed, mover_titles[feed_id] or feed.feed_title, personal_site_reason(feed))
            site.team_folder_ids = team_folder_ids[feed_id]
            if site.moves and self.mover.pk != self.owner_id:
                site.handover = MERGED if feed_id in owner_follows else TAKEN
                site.also_leaves = own_paths[feed_id]
            self.sites[feed_id] = site

    def _moves(self, feed_id):
        site = self.sites.get(feed_id)
        return bool(site and site.moves)

    def _count(self, node):
        """How many of the sites filed in a folder and the folders inside it move, and how many stay."""
        node.moving = sum(1 for feed_id in node.feed_ids if self._moves(feed_id))
        node.private = len(node.feed_ids) - node.moving
        for child in node.children:
            self._count(child)
            node.moving += child.moving
            node.private += child.private

    def _child_titled(self, folder_id, title):
        """The team folder inside folder_id with this title, without regard to case, as team titles are compared."""
        for child_id in self.tree.children[folder_id]:
            if self.tree.folders[child_id]["title"].lower() == title.lower():
                return child_id
        return None

    def _unreached_refusal(self, folder_id, **extra):
        """The refusal of a move into a team folder the mover doesn't see, one they named or one with the title of a
        folder of theirs: folder_not_shared for the owner and managers, who manage every folder and are told what it
        would do, and managed_by_team for a member, which names nothing of the folder or its place. None when they
        see it."""
        if sees(self.tree.effective_audience(folder_id), self.mover.pk):
            return None
        if self.reach.folder(folder_id):
            return _refusal("folder_not_shared", **extra)
        return _refusal("managed_by_team")

    def _map_destination(self):
        """Which team folder the moved folder or site goes into: one there already is, or a new one, whose title no
        folder beside it may have. It has to be one the mover sees in their feed list, or a new one inside a folder
        they see: what they move stops being theirs, and they'd read it only through a folder they can't open. The
        owner sees every folder."""
        destination, request, tree = self.destination, self.request, self.tree
        if request.to_folder_id is not None:
            refusal = self._unreached_refusal(request.to_folder_id)
            if refusal:
                return refusal
            destination.team_folder_id = request.to_folder_id
            destination.team_path = tree.path(request.to_folder_id)
            return None
        if destination.team_path is not None:
            return None
        title, reason = clean_folder_title(request.title if request.title is not None else destination.title)
        if reason:
            return _refusal(reason)
        parent_id = request.parent_id if request.parent_id is not None else tree.root_id
        refusal = parent_id is not None and self._unreached_refusal(parent_id)
        if refusal:
            return refusal
        taken_id = parent_id is not None and self._child_titled(parent_id, title)
        if taken_id:
            return _refusal("folder_title_taken" if self.reach.folder(taken_id) else "managed_by_team")
        destination.title = title
        destination.creates = True
        destination.team_path = (tree.path(parent_id) if parent_id is not None else []) + [title]
        return None

    def _map(self, node, parent):
        """The team folder one of the mover's folders inside the moved one becomes: inside a team folder there already
        is, the one with its title if there is one, and otherwise a new one with its title. A folder with its title
        that isn't shared with the mover refuses the whole move, as a destination that isn't does (_map_destination):
        its sites would leave the mover's feed list."""
        if not node.goes:
            return None
        existing = None if parent.creates else self._child_titled(parent.team_folder_id, node.title)
        refusal = existing and self._unreached_refusal(existing, folder_path=node.own_path)
        if refusal:
            return refusal
        if existing:
            node.team_folder_id = existing
            node.team_path = self.tree.path(existing)
        else:
            title, reason = clean_folder_title(node.title)
            if reason:
                return _refusal(reason, folder_path=node.own_path)
            if title.lower() in parent.made_titles:
                return _refusal("folder_title_taken", folder_path=node.own_path)
            parent.made_titles.add(title.lower())
            node.title = title
            node.creates = True
            node.team_path = parent.team_path + [title]
        for child in node.children:
            refusal = self._map(child, node)
            if refusal:
                return refusal
        return None

    def action(self, site):
        if not site.moves:
            return STAYS_PRIVATE
        if site.targets and all(
            target.team_folder_id is not None and target.team_folder_id in site.team_folder_ids
            for target in site.targets
        ):
            return ALREADY_IN_FOLDER
        return MOVES

    def moving_sites(self):
        return [site for site in self.sites.values() if site.moves]

    def new_personal_tree(self):
        """The mover's own folders after the move: the moved folder, or the site, out of them. The moved folder stays
        holding what stays private, in the folders that hold it. A manager's moved sites also leave the other folders
        that file them, since their subscription is the team's now."""
        moving_ids = {site.feed.pk for site in self.moving_sites()}
        tree = json.decode(json.encode(self.personal_tree))
        if self.top is None:
            return _without(tree, moving_ids)
        path = self.top.own_path
        parent = resolve_folder_path(tree, path[:-1]) if len(path) > 1 else tree
        for item in parent:
            if isinstance(item, dict) and path[-1] in item:
                if self.top.stays:
                    item[path[-1]] = self._remaining(item[path[-1]], self.top)
                else:
                    del item[path[-1]]
        parent[:] = [item for item in parent if not isinstance(item, dict) or item]
        if self.mover.pk != self.owner_id:
            tree = _without(tree, moving_ids)
        return tree

    def _remaining(self, children, node):
        """What of a moved folder of the mover's stays in their own folders: its sites that stay private, the folders
        inside it that hold nothing else, as they are, and the folders that also hold some, with what they hold.
        """
        kept = []
        plans = iter(node.children)
        for item in children:
            if isinstance(item, int):
                if not self._moves(item):
                    kept.append(item)
            elif isinstance(item, dict):
                folder = {}
                for title, grandchildren in item.items():
                    child = next(plans)
                    if not child.goes:
                        folder[title] = grandchildren
                    elif child.stays:
                        folder[title] = self._remaining(grandchildren, child)
                if folder:
                    kept.append(folder)
        return kept

    def mapped_folders(self):
        """Every team folder plan the sites go into or the move makes, each before the folders inside it."""
        if self.top is None:
            return [self.destination]
        return [node for node in self.top.walk() if node.goes]

    def settings_moves(self):
        """[own path, team path] of each folder that leaves the mover's own folders for a team folder made for it,
        each taking the folders inside it along (move_folder_path). A folder that joins a team folder there already
        is leaves its settings behind, so the team folder keeps its own, and one that stays holding private sites
        keeps its settings for them."""
        moves = []

        def walk(node):
            if node.creates and not node.stays:
                moves.append([node.own_path, node.team_path])
                return
            for child in node.children:
                if child.goes:
                    walk(child)

        if self.top:
            walk(self.top)
        return moves

    def preview(self):
        """What the Move to team sheet shows before anything moves (apps/team/views.py move_to_team_preview)."""
        tree = self.tree
        problem = None
        if self.refusal:
            problem = {key: value for key, value in self.refusal.items() if key != "code"}
        sites = []
        for site in self.sites.values():
            keeps = None
            if site.moves:
                keeps = "teams" if site.handover == MERGED else "yours"
            sites.append(
                {
                    "feed_id": site.feed.pk,
                    "feed_title": site.title,
                    "action": self.action(site),
                    "reason": site.reason,
                    "message": str(FAILURE_MESSAGES[site.reason]) if site.reason else None,
                    "in_team_folders": [
                        tree.path(folder_id)
                        for folder_id in site.team_folder_ids
                        if self.reach.folder(folder_id)
                    ],
                    "also_leaves": site.also_leaves,
                    "keeps": keeps,
                }
            )
        folders = []
        if self.top:
            for node in self.top.walk():
                if node.parent and not node.parent.goes:
                    continue
                folders.append(
                    {
                        "path": node.own_path,
                        "team_path": node.team_path if node.goes else None,
                        "joins": node.goes and node.team_path is not None and not node.creates,
                        "stays": node.stays,
                    }
                )
        destination = self.destination
        return {
            "code": 1,
            "kind": "folder" if self.top else "site",
            "title": self.top.own_path[-1] if self.top else self.sites[self.request.feed_id].title,
            "destination": {
                "folder_id": None if destination.creates else destination.team_folder_id,
                "path": destination.team_path,
                "new": destination.creates,
            },
            "sites": sites,
            "folders": folders,
            "problem": problem,
        }

    def carry_out(self, usf):
        """Make the move, in the caller's transaction under the team row lock: the team folders and their sites, the
        subscriptions, the mover's own folders, the folders_version, the activity entry and the TeamMove of what is
        left to move once it commits. Returns what the response says of it."""
        team, mover = self.team, self.mover
        icons = {}
        if self.top:
            icons = {
                icon.folder_title: icon
                for icon in MFolderIcon.objects(user_id=mover.pk)
                if icon.icon_type and icon.icon_type != "none"
            }
        for node in self.mapped_folders():
            if node.creates:
                if node.parent:
                    parent_id = node.parent.team_folder_id
                elif self.request.parent_id is not None:
                    parent_id = self.request.parent_id
                else:
                    parent_id = TeamFolder.root_of(team).pk
                folder = TeamFolder.objects.create(
                    team=team,
                    parent_id=parent_id,
                    title=node.title,
                    created_by=mover,
                    **self._icon(node, icons)
                )
                node.team_folder_id = folder.pk
            elif node is self.destination and node.team_folder_id is None:
                # move_to_team.py: a site going into the team's top level folder makes it the first time.
                node.team_folder_id = TeamFolder.root_of(team).pk

        moving = self.moving_sites()
        placements = list(
            dict.fromkeys((target.team_folder_id, site.feed.pk) for site in moving for target in site.targets)
        )
        existing = set(
            TeamFeed.objects.filter(
                team_folder_id__in={folder_id for folder_id, _ in placements},
                feed_id__in={feed_id for _, feed_id in placements},
            ).values_list("team_folder_id", "feed_id")
        )
        TeamFeed.objects.bulk_create(
            [
                TeamFeed(team=team, team_folder_id=folder_id, feed_id=feed_id, added_by=mover)
                for folder_id, feed_id in placements
                if (folder_id, feed_id) not in existing
            ]
        )

        taken = [site.feed.pk for site in moving if site.handover == TAKEN]
        merged = [site.feed.pk for site in moving if site.handover == MERGED]
        if taken:
            # move_to_team.py: the owner holds no subscription to these, and an owner's own add waits on the team row
            # lock this holds (UserSubscription.add_subscription), so the row can become theirs as it is.
            UserSubscription.objects.filter(user_id=mover.pk, feed_id__in=taken).update(
                user_id=self.owner_id, needs_unread_recalc=True
            )
        if merged:
            UserSubscription.objects.filter(user_id=mover.pk, feed_id__in=merged).delete()
        if usf:
            usf.folders = json.encode(self.new_personal_tree())
            usf.save()
        Team.bump_folders_version(team.pk)

        tree = TeamFolderTree(team)
        mapped_ids = [node.team_folder_id for node in self.mapped_folders()]
        viewers = seat_viewers(team, *(tree.effective_audience(folder_id) for folder_id in mapped_ids))
        usernames = sorted(set(viewers.values()) | {mover.username})
        destination = self.destination
        details = dict(
            kind="folder" if self.top else "site",
            folder_id=destination.team_folder_id,
            folder_path=tree.path(destination.team_folder_id),
            joined=not destination.creates,
            site_count=len(moving),
        )
        if self.top is None:
            details.update(feed_id=moving[0].feed.pk, feed_title=moving[0].feed.feed_title)
        TeamActivity.log(team, mover, "moved_to_team", **details)

        folder_moves = self.settings_moves()
        move_id = None
        if taken or merged or folder_moves:
            move_id = TeamMove.objects.create(
                team=team,
                mover=mover,
                owner_id=self.owner_id,
                taken_feed_ids=taken,
                merged_feed_ids=merged,
                folder_moves=folder_moves,
                usernames=usernames,
            ).pk
        inline = len(taken) + len(merged) <= INLINE_HANDOVER_SITES
        transaction.on_commit(lambda: _moved(move_id, taken, merged, usernames, inline))
        index_search_on_commit(team.pk)
        # move_to_team.py: a folder that reads its sites in read receipts or personal mode gives each teammate their
        # own read state of the sites moved into it (apps/team/read_rows.py).
        settle_read_rows_on_commit(team)
        return {
            "folder_id": destination.team_folder_id,
            "moved_feed_ids": [site.feed.pk for site in moving],
            "kept_feed_ids": [site.feed.pk for site in self.sites.values() if not site.moves],
            "finishing": move_id is not None and not inline,
        }

    def _icon(self, node, icons):
        """The icon a team folder made for one of the mover's folders starts with: the one they gave that folder, kept
        under its flat path or its title (apps/reader/folders.py move_folder_path), so everyone sees it."""
        if not node.own_path:
            return {}
        icon = icons.get(" - ".join(node.own_path)) or icons.get(node.own_path[-1])
        if not icon:
            return {}
        return {field: getattr(icon, field) for field in TeamFolder.ICON_FIELDS}


def preview_move(member, move_request):
    """What a Move to team would do, as the preview answers it, with nothing changed, for the seat member of someone
    who may change the team's folders (apps/team/views.py answers anyone else, TeamMember.can_edit_folders). A refusal
    that leaves nothing to show is answered on its own."""
    team = Team.objects.get(pk=member.team_id)
    if team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return folder_failure("team_inactive")
    if team_moving(team):
        return folder_failure("team_moving")
    usf = UserSubscriptionFolders.objects.filter(user_id=member.user_id).first()
    personal_tree = json.decode(usf.folders) if usf else []
    plan = MovePlan(team, member.user, FolderReach(team, member), personal_tree, move_request)
    if plan.refusal and not plan.planned:
        return plan.refusal
    return plan.preview()


def move_to_team(member, move_request):
    """Make a Move to team as the seat member, someone who may change the team's folders. Returns (what moved, None) or
    (None, the refusal). The plan is made again under the team row lock and the mover's own folders locked after it,
    the order a teammate's own adds take them in (apps/reader/subscription_batch.py), so it can't act on a list the
    preview read before another change."""
    with transaction.atomic():
        team, seat, reason = lock_folder_change(member)
        if reason:
            return None, folder_failure(reason)
        usf = UserSubscriptionFolders.objects.select_for_update().filter(user_id=seat.user_id).first()
        personal_tree = json.decode(usf.folders) if usf else []
        plan = MovePlan(team, seat.user, FolderReach(team, seat), personal_tree, move_request)
        if plan.refusal:
            return None, plan.refusal
        return plan.carry_out(usf), None


def _moved(move_id, taken, merged, usernames, inline):
    """After a Move to team commits: what is left to move moves, here for a few sites and in a task for more,
    everyone whose feed list changed is told to reload, and the sites the mover no longer follows are recounted off
    the web worker. The moved sites are indexed for the searches of the teammates who see them as the team's other
    sites are (apps/team/search_indexing.py)."""
    # move_to_team.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py.
    from apps.team.tasks import FinishTeamMove, RecountTeamSites

    if move_id is not None and inline:
        finished = False
        try:
            finished = finish_team_move(move_id, reload=False)
        except Exception as e:
            # move_to_team.py: the sites are the team's whatever went wrong here, so the move is answered as made and
            # its TeamMove, still there, is finished by the task with its retries.
            logging.error(
                " ***> Couldn't finish Move to team %s in the request, queued it: %r" % (move_id, e)
            )
        if not finished:
            # move_to_team.py: also when a site's read state kept changing while it was handed over, so the task
            # hands the rest over once this request has let go of the team row.
            FinishTeamMove.delay(move_id=move_id)
    publish_reload(usernames)
    if move_id is not None and not inline:
        FinishTeamMove.delay(move_id=move_id)
    for start in range(0, len(merged), RECOUNT_BATCH_SIZE):
        RecountTeamSites.delay(feed_ids=merged[start : start + RECOUNT_BATCH_SIZE])


def finish_team_move(move_id, reload=True):
    """Move what Redis and Mongo keep for a Move to team's sites and folders (TeamMove), then delete the TeamMove
    and, with reload, tell everyone whose feed list it changed to reload. Every step finds what has already moved
    gone from where it was, so it can run again after a failure. Returns whether the move is finished: a site whose
    read state kept changing while it was handed over (_hand_over_read_state) has the rest of it handed over by a
    later finish, which the TeamMove is kept for, holding only those sites.

    The sites are handed over FINISH_BATCH_SIZE at a time, each batch in a transaction under the team row lock, the
    lock a change of owner and a site leaving the team's folders take, and then the two accounts' classifier locks
    (_classifier_locks). A site is handed over only while the team still has the owner the move recorded and still
    holds the site, the owner still follows it and the mover doesn't follow it again on their own (_still_the_teams),
    so a finish that runs late, as a retry or from the hourly FinishTeamMoves, never hands a site's state to an
    account that no longer holds it for the team. For a site that fails the check nothing moves: the mover's read
    state, manual unreads, training, prompts, notification settings and icon stay on the mover's account, where
    they were before the move, and the TeamMove is still deleted once the rest is done."""
    move = TeamMove.objects.select_related("team").filter(pk=move_id).first()
    if not move:
        return
    mover_id, owner_id = move.mover_id, move.owner_id
    taken_ids = set(move.taken_feed_ids)
    feed_ids = move.taken_feed_ids + move.merged_feed_ids

    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    handed_over = []
    # move_to_team.py: the sites whose read state kept changing while it was handed over (_hand_over_read_state).
    waiting = []
    for start in range(0, len(feed_ids), FINISH_BATCH_SIZE):
        with transaction.atomic():
            batch = _still_the_teams(move, feed_ids[start : start + FINISH_BATCH_SIZE])
            taken = [feed_id for feed_id in batch if feed_id in taken_ids]
            merged = [feed_id for feed_id in batch if feed_id not in taken_ids]
            for feed_id in taken:
                if not _hand_over_read_state(r, mover_id, owner_id, feed_id):
                    waiting.append(feed_id)
            _hand_over_training(mover_id, owner_id, batch)
            _hand_over_site_settings(mover_id, owner_id, taken, merged)
        handed_over.extend(batch)
    pipeline = r.pipeline()
    for user_id in (mover_id, owner_id):
        for feed_id in feed_ids:
            pipeline.delete("zU:%s:%s" % (user_id, feed_id), "zUP:%s:%s" % (user_id, feed_id))
    pipeline.execute()
    if handed_over:
        UserSubscription.objects.filter(user_id=owner_id, feed_id__in=handed_over).update(
            needs_unread_recalc=True
        )
        # move_to_team.py: read from what the owner's account holds once the training has moved, so a retry after a
        # run that moved it and then failed still marks the sites trained, and their recounts score with it.
        trained = _trained_sites(owner_id, handed_over)
        if trained:
            UserSubscription.objects.filter(user_id=owner_id, feed_id__in=trained).update(is_trained=True)
        _forget_moved_training_scores(mover_id, owner_id, handed_over)

    if move.folder_moves:
        seat = TeamMember.objects.filter(team_id=move.team_id, user_id=mover_id).order_by("-pk").first()
        root_title = (seat and seat.folder_title) or move.team.name
        for own_path, team_path in move.folder_moves:
            move_folder_path(mover_id, own_path, [root_title] + team_path)

    usernames = move.usernames
    if waiting:
        # move_to_team.py: the TeamMove now holds only what is left, the read state of those sites, for the task that
        # retries it (FinishTeamMove, queued by _moved) or the hourly FinishTeamMoves. What else they had has moved,
        # and moving it again finds nothing left on the mover's account.
        TeamMove.objects.filter(pk=move.pk).update(
            taken_feed_ids=waiting, merged_feed_ids=[], folder_moves=[]
        )
    else:
        move.delete()
    if reload:
        publish_reload(usernames)
    return not waiting


def finish_left_moves(now=None):
    """Queue a finish for every Move to team still unfinished LEFT_BEHIND_AFTER its commit: its task was lost between
    the commit and the queue, ran out of retries, or left a site whose read state kept changing while it was handed
    over (finish_team_move). Each runs on its own with its retries (FinishTeamMove).
    """
    from apps.team.tasks import FinishTeamMove

    cutoff = (now or datetime.datetime.now()) - LEFT_BEHIND_AFTER
    for move_id in (
        TeamMove.objects.filter(created_date__lt=cutoff).order_by("pk").values_list("pk", flat=True)
    ):
        FinishTeamMove.delay(move_id=move_id)


def _still_the_teams(move, feed_ids):
    """Of these sites of a Move to team, the ones whose state still goes to the owner it recorded, in the order given:
    the team still has that owner and holds the site in one of its folders, the owner still follows it, and the mover
    doesn't follow it again on their own. Takes the team row lock, which a change of owner (apps/team/billing.py
    _hand_over) and every change that takes a site out of the team's folders (apps/team/sites.py) take, so call it
    in the transaction that hands the sites over and neither can come between the check and the handover."""
    team = Team.objects.select_for_update().filter(pk=move.team_id).first()
    if not team or team.state_holder_id != move.owner_id:
        return []
    held = set(
        TeamFeed.objects.filter(team_id=team.pk, feed_id__in=feed_ids).values_list("feed_id", flat=True)
    )
    owner_holds = set(
        UserSubscription.objects.filter(user_id=move.owner_id, feed_id__in=feed_ids).values_list(
            "feed_id", flat=True
        )
    )
    mover_holds = set(
        UserSubscription.objects.filter(user_id=move.mover_id, feed_id__in=feed_ids).values_list(
            "feed_id", flat=True
        )
    )
    return [
        feed_id
        for feed_id in feed_ids
        if feed_id in held and feed_id in owner_holds and feed_id not in mover_holds
    ]


def _decoded(values):
    return [value.decode() if isinstance(value, bytes) else value for value in values]


def _hand_over_read_state(r, mover_id, owner_id, feed_id):
    """The mover's read state for a site that became the owner's, added to the owner's: the site's read stories and
    the account's, and the manual unreads an archive account keeps for stories older than its unread window
    (apps/reader/models.py RUserUnreadStory). A story either account has read stays read, so a manual unread of a
    story read on the other side is dropped. Then the mover's are deleted. Returns whether it was all handed over.

    The four keys of the site are watched from the reads to the writes, which go in one MULTI/EXEC, so a story marked
    read or unread on either account while this works out what to copy makes it start again from the new state,
    rather than being deleted with the mover's keys without being copied. After HANDOVER_ATTEMPTS starts that each
    met such a mark, the mover's read stories are added to the owner's without watching, which loses nothing since
    nothing is deleted, so no story the mover read shows unread to the team, and the rest waits for a later finish:
    the mover's keys stay whole, and their manual unreads stay theirs until then. Handing over again adds nothing
    the owner already has."""
    read_key, owner_read_key = "RS:%s:%s" % (mover_id, feed_id), "RS:%s:%s" % (owner_id, feed_id)
    manual_key, owner_manual_key = "uU:%s:%s" % (mover_id, feed_id), "uU:%s:%s" % (owner_id, feed_id)

    def add_reads(pipeline, read, expire):
        for key in (owner_read_key, "RS:%s" % owner_id):
            pipeline.sadd(key, *read)
            pipeline.expire(key, expire)

    def hand_over(pipeline):
        read = set(_decoded(pipeline.smembers(read_key)))
        owner_read = set(_decoded(pipeline.smembers(owner_read_key)))
        manual = {
            (story_hash.decode() if isinstance(story_hash, bytes) else story_hash): score
            for story_hash, score in pipeline.zrange(manual_key, 0, -1, withscores=True)
        }
        owner_manual = set(_decoded(pipeline.zrange(owner_manual_key, 0, -1)))
        kept_manual = {
            story_hash: score for story_hash, score in manual.items() if story_hash not in owner_read
        }
        read_by_mover = [story_hash for story_hash in owner_manual if story_hash in read]
        expire = Feed.days_of_story_hashes_for_feed(feed_id) * 24 * 60 * 60

        pipeline.multi()
        if read:
            add_reads(pipeline, read, expire)
            pipeline.srem("RS:%s" % mover_id, *read)
        if kept_manual:
            pipeline.zadd(owner_manual_key, kept_manual)
            pipeline.zadd("uU:%s" % owner_id, kept_manual)
        if read_by_mover:
            pipeline.zrem(owner_manual_key, *read_by_mover)
            pipeline.zrem("uU:%s" % owner_id, *read_by_mover)
        if manual:
            pipeline.zrem("uU:%s" % mover_id, *manual)
        pipeline.delete(read_key, manual_key)

    # move_to_team.py: what redis-py's transaction() does, with a bound: hand_over runs again, from new reads, when
    # a watched key changed before EXEC, at most HANDOVER_ATTEMPTS times.
    for _ in range(HANDOVER_ATTEMPTS):
        with r.pipeline() as pipeline:
            try:
                pipeline.watch(read_key, owner_read_key, manual_key, owner_manual_key)
                hand_over(pipeline)
                pipeline.execute()
                return True
            except redis.WatchError:
                continue
    read = _decoded(r.smembers(read_key))
    if read:
        pipeline = r.pipeline()
        add_reads(pipeline, read, Feed.days_of_story_hashes_for_feed(feed_id) * 24 * 60 * 60)
        pipeline.execute()
    return False


@contextmanager
def _classifier_locks(*user_ids):
    """Both accounts' classifier locks (apps/analyzer/models.py classifier_write_lock), taken in id order, so training
    moves between them while neither changes it."""
    with transaction.atomic():
        list(
            User.objects.select_for_update()
            .filter(pk__in=user_ids)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        yield


def _hand_over_training(mover_id, owner_id, feed_ids):
    """The mover's training on these sites, the AI prompts on them and the notifications of that training, moved to
    the owner's account, each kept on the owner's side where the owner has one for the same thing
    (apps/analyzer/models.py move_classifier). A prompt's cached scores move with it, so its stories aren't
    classified again."""
    if not feed_ids:
        return
    r = redis.Redis(connection_pool=settings.REDIS_POOL)
    with _classifier_locks(mover_id, owner_id):
        for model in SITE_TRAINING_CLASSES:
            rules = model.objects(
                user_id=mover_id, feed_id__in=feed_ids, social_user_id__in=[0, None]
            ).read_preference(ReadPreference.PRIMARY)
            for rule in list(rules):
                move_classifier(rule, "user_id", owner_id)
        prompts = MClassifierPrompt.objects(user_id=mover_id, feed_id__in=feed_ids).read_preference(
            ReadPreference.PRIMARY
        )
        for prompt in list(prompts):
            cached_key = MClassifierPrompt._cache_key(mover_id, str(prompt.pk), prompt.feed_id)
            move_classifier(prompt, "user_id", owner_id)
            moved = MClassifierPrompt.objects(pk=prompt.pk, user_id=owner_id).read_preference(
                ReadPreference.PRIMARY
            )
            if moved.first() and r.exists(cached_key):
                r.rename(cached_key, MClassifierPrompt._cache_key(owner_id, str(prompt.pk), prompt.feed_id))
    notifications = MUserClassifierNotification.objects(
        user_id=mover_id, scope__in=["feed", None], feed_id__in=feed_ids
    ).read_preference(ReadPreference.PRIMARY)
    for notification in list(notifications):
        notification.user_id = owner_id
        try:
            notification.save()
        except NotUniqueError:
            MUserClassifierNotification.objects(pk=notification.pk).delete()


def _forget_moved_training_scores(mover_id, owner_id, feed_ids):
    """The mover's training on these sites is the team's now, kept on the owner's account, so the relevance scores
    kept from training on them are forgotten (apps/relevance/forgetting.py): the team's, which a site the team already
    held may have kept with the team's training before the mover's joined it, and the mover's own, which no longer
    ranks them."""
    # move_to_team.py: apps/relevance imports apps/team, so it is imported here.
    from apps.profile.models import Profile
    from apps.relevance.forgetting import forget_trained_scores

    profiles = {
        profile.user_id: profile
        for profile in Profile.objects.select_related("user").filter(user_id__in=[mover_id, owner_id])
    }
    if owner_id in profiles:
        forget_trained_scores(profiles[owner_id], sites=feed_ids)
    if mover_id in profiles:
        forget_trained_scores(profiles[mover_id], own=feed_ids)


def _trained_sites(user_id, feed_ids):
    """The sites among feed_ids this account has site training or an AI prompt on, read as _hand_over_training reads
    them, from the primary."""
    trained = set()
    for model in SITE_TRAINING_CLASSES:
        rules = model.objects(user_id=user_id, feed_id__in=feed_ids, social_user_id__in=[0, None])
        trained.update(rules.read_preference(ReadPreference.PRIMARY).distinct("feed_id"))
    prompts = MClassifierPrompt.objects(user_id=user_id, feed_id__in=feed_ids)
    trained.update(prompts.read_preference(ReadPreference.PRIMARY).distinct("feed_id"))
    return trained


def _hand_over_site_settings(mover_id, owner_id, taken, merged):
    """A site's notification setting and custom icon, the owner's from the mover's for a site that became theirs
    unless the owner has their own. For a site the owner already followed the owner's setting stays and the mover's
    goes."""
    for notification in MUserFeedNotification.objects(user_id=mover_id, feed_id__in=taken + merged):
        if (
            notification.feed_id in merged
            or MUserFeedNotification.objects(user_id=owner_id, feed_id=notification.feed_id).first()
        ):
            notification.delete()
        else:
            notification.user_id = owner_id
            notification.save()
    for icon in MCustomFeedIcon.objects(user_id=mover_id, feed_id__in=taken):
        if not MCustomFeedIcon.objects(user_id=owner_id, feed_id=icon.feed_id).first():
            icon.user_id = owner_id
            icon.save()
