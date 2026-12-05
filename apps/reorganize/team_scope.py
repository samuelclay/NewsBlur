"""What a reorganization of a team's folders covers, and who may run one (apps/team).

A team run changes the team's folders for everyone at once, so it covers only the folders everyone on the team sees
and reads as one: a folder is covered when it and every folder above it are shared with the whole team
(TeamFolder.AUDIENCE_EVERYONE) and in shared read status (TeamFolder.MODE_SHARED). A run then never changes who sees a
site or how anyone reads it.

TeamRunScope gives the reorganization engine what a person's stored tree gives it for a personal run, so
apps/reorganize/plan.py, apps/reorganize/derive.py and the web's mirror of plan.py need no rule of their own for a
team:
- folders: the content of the team's top level folder in the stored tree's shape (UserSubscriptionFolders.folders),
  its sites as feed ids in the order the team added them and its folders as {title: [...]} in title order, nested as
  they are (apps/team/folders.py TeamFolderTree, as each member's feed list shows them). Paths start below the team's
  top level folder, whose title never appears, so no plan renames, moves or removes it.
- locks(): the team's own keep and skip locks (MReorganizeTeamLocks in apps/reorganize/models.py), and every folder
  that is not covered under skip with every folder inside it, so the model is shown neither it nor its sites and no
  plan changes it, while its title still counts against a new or renamed sibling. Each site such a folder holds is
  pinned wherever else it sits, in the "team" entry plan.team_sites() reads, so no plan moves, mutes, unsubscribes
  from or adds it.
- folder_ids: the TeamFolder id of each path, built from the rows by id, through which a team apply and its undo
  change the team's folders. A team's run stores the id of each folder key its proposal and its answer hold
  (key_ids), and a later revision or apply takes a key for the folder it names only while that same TeamFolder is at
  the key's path (same_folder_keys), never whichever folder sits there now.
- feed_ids, every site in any of the team's folders, covered or not, which no site suggested for a team folder is
  (apps/reorganize/suggest.py), and icon_paths, the folders that show an icon of their own (apps/reorganize/icons.py
  bare_team_folders).

A team that has no folder yet, or whose top level folder is not covered, has nothing to organize
(nothing_to_organize).

Every TeamRunScope is read by read_team(), with the team's row and the asker's seat, at one moment: under the team's
row lock, in one short transaction that ends before read_team() returns.
"""

from collections import namedtuple

from django.db import connection, transaction

from apps.reorganize.plan import FolderTree
from apps.team.folders import TeamFolderTree, seat_of
from apps.team.models import Team, TeamFolder, TeamMember
from apps.team.sites import team_moving

# The `scope` a request names for the team's folders rather than the person's own.
TEAM_SCOPE = "team"
# The refusal of a team request by someone who is not the owner or a manager of an active team.
NOT_ALLOWED = "not_allowed"
# Why no run of a team's folders may start or begin its work, besides NOT_ALLOWED: the team has lapsed or has no
# owner, or a hand over is moving the team's sites to the new owner's account (apps/team/sites.py team_moving).
TEAM_INACTIVE = "team_inactive"
TEAM_MOVING = "team_moving"
# Why a folder is not covered, the reason of the top most folder that is not, which every folder inside it shares: it
# or a folder above it is shared with chosen teammates, or else it or a folder above it is read with read receipts or
# personally.
LEFT_OUT_AUDIENCE = "audience"
LEFT_OUT_READ_MODE = "read_mode"


class TeamRunScope:
    """What a run on one team's folders covers, read from the team's folders (TeamFolderTree): three queries, all made
    here. Only read_team() makes one, under the team's row lock.

    `covered` lists the ids of the covered folders, the team's top level folder first and each folder before the
    folders inside it. `left_out` is {folder id: LEFT_OUT_AUDIENCE or LEFT_OUT_READ_MODE} for every folder that is not
    covered. `paths` is {folder id: its titles below the team's top level folder} and `folder_ids` the reverse, keyed
    by tuple. `pinned` holds the sites in a folder that is not covered, and `feed_ids` every site in any of the team's
    folders. `holder_id` is the account that holds the team's sites (Team.state_holder_id), whose subscriptions
    describe them. `icon_paths` holds the path of each folder whose TeamFolder row has an icon (TeamFolder.icon_json).
    """

    def __init__(self, team):
        tree = TeamFolderTree(team)
        feeds_of = tree.feeds_of()
        self.team_id = team.pk
        self.holder_id = team.state_holder_id
        self.root_id = tree.root_id
        self.paths = {}
        self.covered = []
        self.left_out = {}
        self._left_out_paths = []
        pinned = set()

        def content(folder_id, path, reason_above):
            reason = reason_above or _own_reason(tree, folder_id)
            self.paths[folder_id] = path
            if reason:
                self.left_out[folder_id] = reason
                pinned.update(feeds_of[folder_id])
                # team_scope.py: a skip lock covers every folder inside the one it names (apps/reorganize/plan.py
                # lock_for), so only the top most folders left out are named: those whose parent is covered, and each
                # folder directly in the team's top level folder when that one is left out, since no lock names it.
                if path and (reason_above is None or len(path) == 1):
                    self._left_out_paths.append(path)
            else:
                self.covered.append(folder_id)
            items = list(feeds_of[folder_id])
            for child_id in tree.children[folder_id]:
                title = tree.folders[child_id]["title"]
                items.append({title: content(child_id, path + [title], reason)})
            return items

        self.folders = content(tree.root_id, [], None) if tree.root_id is not None else []
        self.pinned = frozenset(pinned)
        self.folder_ids = {tuple(path): folder_id for folder_id, path in self.paths.items()}
        self.feed_ids = frozenset(feed_id for feed_ids in feeds_of.values() for feed_id in feed_ids)
        self.icon_paths = frozenset(
            tuple(path)
            for folder_id, path in self.paths.items()
            if TeamFolder.icon_json(*(tree.folders[folder_id][field] for field in TeamFolder.ICON_FIELDS))
        )

    @property
    def nothing_to_organize(self):
        """Whether the team has no folder yet or its top level folder is not covered, so a run, a revision and an
        apply have nothing to work on (apps/reorganize/generate.py NOTHING_TO_ORGANIZE)."""
        return self.root_id is None or self.root_id in self.left_out

    def covered_paths(self):
        """The path of every covered folder below the team's top level folder, the only paths a team lock names."""
        return [self.paths[folder_id] for folder_id in self.covered if folder_id != self.root_id]

    def locks(self, team_locks=None):
        """The locks a run on this scope works with, as apps/reorganize/plan.py takes them: `team_locks`, the team's
        own as MReorganizeTeamLocks.for_team() gives them, every folder that is not covered under skip, and the
        sites they hold pinned. The "team" entry also holds the longest title a team folder may have
        (plan.team_title_limit), so no plan names a folder one apps/team/folder_edits.py clean_folder_title
        refuses."""
        team_locks = team_locks or {}
        skip = [list(path) for path in team_locks.get("skip") or []]
        skip += [path for path in self._left_out_paths if path not in skip]
        return {
            "keep": [list(path) for path in team_locks.get("keep") or []],
            "skip": skip,
            "team": {
                "sites": sorted(self.pinned),
                "names": [],
                "root": None,
                "title_limit": TeamFolder.TITLE_MAX_LENGTH,
            },
        }

    def key_ids(self):
        """{folder key: TeamFolder id} for every folder below the team's top level folder, keyed as a run on this scope
        keys them in its proposal and its answer ("e0", "e1", ... in tree order, apps/reorganize/plan.py
        FolderTree.folder_keys()). A team's run stores it in its answer as "folder_ids" (apps/reorganize/generate.py).
        """
        return {
            key: self.folder_ids[tuple(path)]
            for key, path in FolderTree.from_list(self.folders).folder_keys().items()
        }

    def same_folder_keys(self, paths, ids):
        """The keys of `paths`, {folder key: path} as an earlier run of this team recorded them, whose folder is still
        the TeamFolder that run made the key from, by `ids`, {folder key: TeamFolder id} as that run stored them
        (key_ids), and still at that path now. A key `ids` holds no id for, as in a run stored before the ids were,
        is none of them. Whether the folder is still covered is the locks' to say (locks), as for any folder.
        """
        ids = ids if isinstance(ids, dict) else {}
        return {
            key
            for key, path in paths.items()
            if isinstance(path, list)
            and all(isinstance(title, str) for title in path)
            and ids.get(key) is not None
            and self.folder_ids.get(tuple(path)) == ids[key]
        }


def _own_reason(tree, folder_id):
    """Why this folder is not covered for a setting of its own, or None. The team's top level folder is everyone's."""
    if tree.own_audience(folder_id) is not None:
        return LEFT_OUT_AUDIENCE
    if tree.folders[folder_id]["read_mode"] != TeamFolder.MODE_SHARED:
        return LEFT_OUT_READ_MODE
    return None


class TeamMoment(namedtuple("TeamMoment", ("team", "team_refusal", "seat", "scope"))):
    """A team as read_team() read it at one moment: its row (None when it is gone); team_refusal, TEAM_INACTIVE or
    TEAM_MOVING while no run of its folders may start or begin its work, as apps/team/sites.py lock_folder_change
    refuses a change to them, else None; the asker's seat on it as its owner or a manager, or None; and its
    TeamRunScope, None when it is gone."""

    @property
    def refusal(self):
        """Why no run of the team's folders may start or begin its work for the asker: team_refusal, else
        NOT_ALLOWED without an owner's or manager's seat, else None."""
        return self.team_refusal or (NOT_ALLOWED if self.seat is None else None)


def read_team(team_id, user):
    """The team's row, `user`'s seat on it and its TeamRunScope, read at one moment (TeamMoment). It is how every
    TeamRunScope is read: by a run when its task begins (apps/reorganize/tasks.py), by a start
    (apps/reorganize/team_proposals.py), and by the status and the locks saved (apps/reorganize/views.py).

    team_scope.py: the reads are made in one transaction under the team's row lock, taken in share mode. Every change
    to the team's folders, their audiences, read modes and sites, and to its seats takes that row FOR UPDATE first
    (apps/team/sites.py lock_folder_change), so none can commit between these reads: the team, its folders with their
    audiences and read modes, the sites in them and the seat are as they all were at one moment. A share lock waits
    only behind a team change already holding the row, and holds one back only for these few queries, while two reads
    never wait on each other. The transaction ends before this returns, so whatever the caller does next, a model
    call, a Mongo write or a publish, is done with the lock released. `user` may be None, for no seat. The seat is read
    here, not from what the User kept for its request (team_seat)."""
    with transaction.atomic():
        team = _locked_team(team_id)
        if team is None:
            return TeamMoment(None, TEAM_INACTIVE, None, None)
        if team.status != Team.STATUS_ACTIVE or not team.owner_id:
            team_refusal = TEAM_INACTIVE
        elif team_moving(team):
            team_refusal = TEAM_MOVING
        else:
            team_refusal = None
        seat = _manager_seat(team, user)
        scope = TeamRunScope(team)
    return TeamMoment(team, team_refusal, seat, scope)


def _manager_seat(team, user):
    """`user`'s active seat on the team as its owner or a manager, read now, or None."""
    if user is None:
        return None
    seat = TeamMember.objects.filter(
        team_id=team.pk, user_id=user.pk, status=TeamMember.STATUS_ACTIVE
    ).first()
    if seat is None or not seat.is_manager:
        return None
    seat.team = team
    return seat


def _locked_team(team_id):
    """The team's row, read FOR SHARE, which holds back every change that takes it FOR UPDATE until the transaction
    ends, or None."""
    query = "SELECT * FROM %s WHERE %s = %%s FOR SHARE" % (
        connection.ops.quote_name(Team._meta.db_table),
        connection.ops.quote_name(Team._meta.pk.column),
    )
    return next(iter(Team.objects.raw(query, [team_id])), None)


def team_seat(user):
    """The User's seat on an active team, or None. Nothing for an account without Premium Pro, which everyone on an
    active team holds (apps/team/grants.py), and otherwise one indexed query, which the User keeps for the rest of its
    request (apps/team/folders.py seat_of), so the limits of one request, their sites_left and team_name, share it
    with a personal run's reading of the team (apps/reorganize/teams.py with_team). The seat holds its team.
    """
    if not user.profile.is_pro:
        return None
    return seat_of(user)


def team_run_seat(user):
    """The User's seat on an active team when they may reorganize the team's folders, as its owner or a manager, or
    None. Read on every request. Whether the team lets its members change its folders plays no part
    (Team.members_edit_folders): a member never runs, decides on, applies or undoes a team run."""
    seat = team_seat(user)
    return seat if seat is not None and seat.is_manager else None


def manager_usernames(team_id):
    """The usernames of everyone holding the team's owner or manager seat now, whose channels hear about the team's
    proposal (apps/reorganize/team_proposals.py), in one query. A member's never do."""
    return list(
        TeamMember.objects.filter(
            team_id=team_id,
            status=TeamMember.STATUS_ACTIVE,
            role__in=(TeamMember.ROLE_OWNER, TeamMember.ROLE_MANAGER),
        )
        .order_by("user_id")
        .values_list("user__username", flat=True)
    )
