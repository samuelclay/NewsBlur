"""Apply a reviewed reorganization of a user's sites and folders to their stored folder tree.

The stored tree is the JSON list kept in UserSubscriptionFolders.folders (apps/reader/models.py):
ints are feed ids and {"Folder name": [children]} dicts are folders. A proposal names existing
folders by the path they had when it was made ("e0", "e1", ... in FolderTree.folder_keys() order)
and new folders by name and parent ("n0", "n1", ...). Every item in a proposal is approved unless
the user's decisions say otherwise. Anything that no longer fits the tree is skipped and reported,
and everything else still applies.

A proposal's sections are "ops" (folder changes), "moves" (sites changing folders), "dead" (sites to
mute or unsubscribe from), "adds" (sites the user does not follow yet, each suggested for one
folder) and "icons" (a preset icon for a folder that has none, apps/reorganize/icons.py).

This module imports only the standard library. Callers save the new tree, mute or unsubscribe the
feeds it reports, subscribe the user to the feeds it adds and give the folders it names their icons.
"""

import re
from dataclasses import dataclass, field

ROOT_KEY = "root"
OP_TYPES = ("create", "rename", "nest", "merge", "remove")
DEAD_ACTIONS = ("keep", "mute", "unsubscribe")
SECTIONS = ("ops", "moves", "dead", "adds", "icons")
# The icon sets an icon entry can name, and how its name and color are written, as save_folder_icon in
# apps/reader/views.py checks them. apps/reorganize/icons.py holds the names and colors allowed.
ICON_SETS = ("lucide", "heroicons-solid")
ICON_NAME_PATTERN = re.compile(r"^[a-z0-9-]+$")
ICON_COLOR_PATTERN = re.compile(r"^#[0-9a-f]{6}$")

# Ids the clients give built-in rivers and sidebar sections (media/js/newsblur/reader/reader.js,
# media/js/newsblur/views/sidebar.js, clients/ios/Classes/FeedChooserViewController.m). Settings
# are saved under a folder's name beside these, so a proposal never names a folder one of them and
# apps/reorganize/state.py never carries one.
RESERVED_FOLDER_NAMES = frozenset(
    [
        "global",
        "infrequent",
        "blurblogs",
        "read",
        "all",
        "everything",
        "starred",
        "searches",
        "river_blurblog",
    ]
)

# Reasons reported in ApplyResult.skipped, one per item that could not be applied.
INVALID = "invalid"  # malformed: unknown key, bad name, duplicate entry, a move onto its own folder
FOLDER_CHANGED = "folder_changed"  # the folder's recorded path no longer resolves
FEED_NOT_IN_FOLDER = "feed_not_in_folder"  # the site is no longer where the item expects it
LOCKED = "locked"  # a keep or skip lock forbids the change
NAME_TAKEN = "name_taken"  # a sibling folder already has that name, ignoring case
WOULD_CYCLE = "would_cycle"  # the folder would end up inside itself
NOT_EMPTY = "not_empty"  # the folder to remove or merge away still holds a site or folder
FOLDER_REJECTED = "folder_rejected"  # the change needs a new folder whose create the user rejected
ALREADY_SUBSCRIBED = "already_subscribed"  # the site to add is one the user follows already
# Reasons the caller finds for an add, which apply_plan() reports as it is given them
# (apps/reorganize/apply.py).
SITE_LIMIT = "site_limit"  # the user's plan has no room for another active site
UNAVAILABLE = "unavailable"  # the site can no longer be subscribed to


class PlanError(Exception):
    """The new tree breaks an invariant of this module, so the caller must not save it."""


@dataclass
class ApplyResult:
    """The new stored list and what changed on the way to it.

    `moved` and `copied` hold (feed_id, from_path, to_path) with each folder's final path, and
    to_path None for a move that removed an extra copy, which adds its site nowhere. Neither holds
    a site the apply unsubscribes as dead. `redirected` counts those of them made into a folder the
    reader chose instead of the proposal's.
    `path_changes` lists {"old", "new"} for every existing folder whose path ended up different,
    `merged` lists {"old", "into", "into_key"} and `removed` lists old paths, each in the order the
    plan made them, which is not one a folder inside another comes first in. A merge's "into" is the
    path of the folder it went into, as the new tree has it or as that folder was when it left in
    turn, and "into_key" names that folder whatever became of it, keyed as `final_paths` keys it,
    or "root". `added` holds (add id, feed_id,
    to_path) for each site added, in proposal order. `skipped` lists {"id", "reason"}.
    `final_paths` maps the key of every folder the new tree has to its path there: "eN" as
    FolderTree.folder_keys() names the folder in the tree before, "nN" for a folder the proposal
    created. `icons` holds (icon id, path) for each approved icon whose folder the new tree has,
    open, with its path there.
    `team_sites` holds the team sites the plan leaves alone (team_sites()), which the caller leaves
    alone too when it reaches one of them through another id, such as a merged duplicate's.
    """

    folders: list
    moved: list = field(default_factory=list)
    copied: list = field(default_factory=list)
    created: list = field(default_factory=list)
    path_changes: list = field(default_factory=list)
    merged: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    mute_feed_ids: list = field(default_factory=list)
    unsubscribe_feed_ids: list = field(default_factory=list)
    added: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    redirected: int = 0
    final_paths: dict = field(default_factory=dict)
    icons: list = field(default_factory=list)
    team_sites: frozenset = frozenset()


class _Folder:
    """One folder of a FolderTree. `items` holds feed ids and child folders in stored order."""

    def __init__(self, name):
        self.name = name
        self.parent = None
        self.items = []
        self.dropped_path = None

    def feeds(self):
        return [item for item in self.items if not isinstance(item, _Folder)]

    def subfolders(self):
        return [item for item in self.items if isinstance(item, _Folder)]

    def path(self):
        names = []
        folder = self
        while folder.parent is not None:
            names.append(folder.name)
            folder = folder.parent
        return names[::-1]

    def top(self):
        folder = self
        while folder.parent is not None:
            folder = folder.parent
        return folder

    def is_within(self, other):
        """True when this folder is `other` or sits somewhere inside it."""
        folder = self
        while folder is not None:
            if folder is other:
                return True
            folder = folder.parent
        return False

    def walk(self):
        yield self
        for subfolder in self.subfolders():
            yield from subfolder.walk()

    def subfolder_named(self, name, ignore_case=False, excluding=None):
        for subfolder in self.subfolders():
            if subfolder is excluding:
                continue
            if subfolder.name == name or (ignore_case and subfolder.name.lower() == name.lower()):
                return subfolder
        return None

    def append(self, item):
        if isinstance(item, _Folder):
            item.parent = self
        self.items.append(item)

    def detach(self):
        self.parent.items.remove(self)
        self.parent = None

    def to_list(self):
        return [{item.name: item.to_list()} if isinstance(item, _Folder) else item for item in self.items]


class FolderTree:
    """A user's folders and feeds, loaded from the stored JSON list."""

    def __init__(self):
        self.root = _Folder(None)

    @classmethod
    def from_list(cls, folders):
        tree = cls()
        _load_items(tree.root, folders if isinstance(folders, list) else [])
        return tree

    def to_list(self):
        return self.root.to_list()

    def folder_keys(self):
        """{"e0": path, ...} for every folder, in depth-first document order."""
        return {"e%d" % index: folder.path() for index, folder in enumerate(self._folders())}

    def feed_ids(self):
        return {feed_id for folder in self.root.walk() for feed_id in folder.feeds()}

    def feed_folder_paths(self):
        """{feed id: the paths, as tuples, of the folders it sits in}, () for the top level.

        The paths come in depth-first document order with the top level first, the order
        UserSubscriptionFolders.flatten_folders() in apps/reader/models.py lists folders in, so the
        order UserSubscription.get_effective_auto_mark_read_days tries a site's folders in.
        """
        paths = {}
        for folder in self.root.walk():
            for feed_id in folder.feeds():
                paths.setdefault(feed_id, []).append(tuple(folder.path()))
        return paths

    def feeds_in(self, path):
        """Feed ids directly in the folder at `path`, in stored order. KeyError if there is none."""
        folder = self._find(path)
        if folder is None:
            raise KeyError(path)
        return folder.feeds()

    def _folders(self):
        return list(self.root.walk())[1:]

    def _find(self, path):
        if not isinstance(path, (list, tuple)):
            return None
        folder = self.root
        for name in path:
            folder = folder.subfolder_named(name) if isinstance(name, str) else None
            if folder is None:
                return None
        return folder


def _load_items(folder, items):
    # Same-named sibling folders merge into the first one, as UserSubscriptionFolders.compact() in
    # apps/reader/models.py also merges them, so every folder path is unique. The subfolders of
    # both are kept and merged by the same rule. A site listed twice in one folder is kept once, which
    # a set of the folder's sites checks at the same cost however big the folder is.
    loaded = set(folder.feeds())
    for item in items:
        if is_feed_id(item):
            if item not in loaded:
                folder.append(item)
                loaded.add(item)
        elif isinstance(item, dict):
            for name, children in item.items():
                subfolder = folder.subfolder_named(name)
                if subfolder is None:
                    subfolder = _Folder(name)
                    folder.append(subfolder)
                _load_items(subfolder, children if isinstance(children, list) else [])


def lock_for(path, locks):
    """The lock on the folder at `path`: "skip", "keep" or None. A lock covers every folder inside it."""
    path = list(path or [])
    if not path:
        return None
    for mode in ("skip", "keep"):
        for locked_path in _lock_paths(locks, mode):
            if path[: len(locked_path)] == locked_path:
                return mode
    return None


def _lock_paths(locks, mode):
    paths = _as_dict(locks).get(mode)
    if not isinstance(paths, (list, tuple)):
        return []
    return [list(path) for path in paths if _valid_path(path)]


def team_sites(locks):
    """The team sites `locks` leaves alone (apps/reorganize/teams.py with_team), which no proposal
    moves, mutes, unsubscribes from or adds: an empty set for an account on no team."""
    sites = _as_dict(_as_dict(locks).get("team")).get("sites")
    return (
        frozenset(site for site in sites if is_feed_id(site))
        if isinstance(sites, (list, tuple))
        else frozenset()
    )


def team_names(locks):
    """The own names of the team folders the person sees (apps/reorganize/teams.py with_team), which
    apps/reorganize/state.py carries no folder setting from or to and apps/reorganize/icons.py gives
    no icon under: an empty set for an account on no team."""
    names = _as_dict(_as_dict(locks).get("team")).get("names")
    return (
        frozenset(name for name in names if isinstance(name, str))
        if isinstance(names, (list, tuple))
        else frozenset()
    )


def team_root(locks):
    """The title of the team's top level folder in the person's feed list, which none of their own
    top level folders may take (apps/reorganize/teams.py with_team), or None on no team."""
    root = _as_dict(_as_dict(locks).get("team")).get("root")
    return root if isinstance(root, str) and root.strip() else None


def team_title_limit(locks):
    """The most characters a folder's name may have in the tree `locks` go with, for a team's own
    folders (apps/reorganize/team_scope.py TeamRunScope.locks), whose names are also one line, or
    None for a person's own folders, whose names have no such limit (clean_folder_name)."""
    limit = _as_dict(_as_dict(locks).get("team")).get("title_limit")
    return limit if isinstance(limit, int) and not isinstance(limit, bool) and limit > 0 else None


def resolve_decisions(proposal, decisions, folders, locks):
    """What the user's decisions mean for each item, before checking it against the tree.

    Moves resolve to "move", "both" (copy), "ask" (nothing until the user accepts a copy) or "stay".
    Ops resolve to True unless rejected. Dead sites resolve to "keep", "mute", "unsubscribe" or None.
    Adds resolve as _add_outcome() says: True, False when rejected, or None when they cannot happen.
    Icons resolve to True unless rejected. A move of one of the team sites `locks` names (team_sites())
    stays, and a dead site or an add of one resolves to None, as one in a locked folder does.
    """
    proposal = _as_dict(proposal)
    decisions = _as_dict(decisions)
    op_decisions = _as_dict(decisions.get("ops"))
    move_decisions = _as_dict(decisions.get("moves"))
    dead_decisions = _as_dict(decisions.get("dead"))
    add_decisions = _as_dict(decisions.get("adds"))
    icon_decisions = _as_dict(decisions.get("icons"))
    folder_entries = _as_dict(proposal.get("folders"))

    ops = _approved_ops(proposal, op_decisions)
    rejected_folders = _rejected_new_folders(proposal, ops)
    taken_away = _taken_away_folders(proposal, ops)
    pinned = team_sites(locks)
    moves = {}
    for entry in _entries(proposal, "moves", unique=True):
        if entry.get("feed_id") in pinned:
            moves[entry["id"]] = "stay"
            continue
        decision = _as_dict(move_decisions.get(entry["id"]))
        chosen = chosen_folder(entry, decision)
        if chosen is not None:
            if _chosen_folder_refused(entry, chosen, rejected_folders, taken_away, folder_entries, locks):
                moves[entry["id"]] = "stay"
                continue
        # A removal of an extra copy adds its site nowhere, so its "to" folder decides nothing.
        elif entry.get("to") in rejected_folders and not removes_copy(entry):
            moves[entry["id"]] = "stay"
            continue
        source_lock = lock_for(_recorded_path(folder_entries, entry.get("from")), locks)
        moves[entry["id"]] = _move_outcome(decision.get("arrive"), decision.get("leave"), source_lock)

    locked_feeds = _feeds_in_locked_folders(FolderTree.from_list(folders), locks)
    dead = {}
    for entry in _entries(proposal, "dead", unique=True):
        if entry.get("feed_id") in locked_feeds or entry.get("feed_id") in pinned:
            dead[entry["id"]] = None
        else:
            dead[entry["id"]] = _dead_action(entry, dead_decisions.get(entry["id"]))

    adds = {
        entry["id"]: (
            None
            if entry.get("feed_id") in pinned
            else _add_outcome(entry, add_decisions.get(entry["id"]), rejected_folders, folder_entries, locks)
        )
        for entry in _entries(proposal, "adds", unique=True)
    }
    icons = {
        entry["id"]: icon_decisions.get(entry["id"]) is not False
        for entry in _entries(proposal, "icons", unique=True)
    }
    return {"moves": moves, "ops": ops, "dead": dead, "adds": adds, "icons": icons}


def _approved_ops(proposal, op_decisions):
    """{op id: whether it is approved}: every op is, unless the user rejected it."""
    return {
        entry["id"]: op_decisions.get(entry["id"]) is not False
        for entry in _entries(proposal, "ops", unique=True)
    }


def _taken_away_folders(proposal, ops_approved):
    """Folder keys an approved remove or merge takes away, which a reader's choice of folder cannot
    send a site to."""
    return {
        entry.get("folder")
        for entry in _entries(proposal, "ops", unique=True)
        if entry.get("type") in ("remove", "merge") and ops_approved[entry["id"]]
    }


def _chosen_folder_refused(entry, key, rejected_folders, taken_away, folder_entries, locks):
    """Whether a move whose reader chose the folder `key` stays where it is: the folder is the move's
    own source, a new folder whose create was turned down, one an approved remove or merge takes
    away, or a locked one, or a new one that would be made inside a locked one."""
    return (
        key == entry.get("from")
        or key in rejected_folders
        or key in taken_away
        or lock_for(_made_in(folder_entries, key), locks) is not None
    )


def folder_choices(proposal, decisions, locks):
    """A test of whether a reader can choose the folder `key` for a move `entry` with the decisions as
    they stand: `key` names the top level or a folder of the proposal's folder map, the move does not
    only remove an extra copy, and resolve_decisions() would not make the move stay for it
    (_chosen_folder_refused()). The review's folder chooser in apps/reorganize/review.py offers these."""
    proposal = _as_dict(proposal)
    ops = _approved_ops(proposal, _as_dict(_as_dict(decisions).get("ops")))
    rejected_folders = _rejected_new_folders(proposal, ops)
    taken_away = _taken_away_folders(proposal, ops)
    folder_entries = _as_dict(proposal.get("folders"))

    def can_choose(entry, key):
        if not isinstance(key, str) or removes_copy(entry):
            return False
        if key != ROOT_KEY and key not in folder_entries:
            return False
        return not _chosen_folder_refused(entry, key, rejected_folders, taken_away, folder_entries, locks)

    return can_choose


def _add_outcome(entry, decision, rejected_folders, folder_entries, locks):
    """False when the user rejected the add. None when it cannot happen: its folder is a new one
    whose create, or the create of a new folder around it, is rejected or missing, or its folder is
    locked, or is a new one that would be made inside a locked folder. True otherwise."""
    if decision is False:
        return False
    key = entry.get("to")
    if key in rejected_folders:
        return None
    if lock_for(_made_in(folder_entries, key), locks) is not None:
        return None
    return True


def _made_in(folder_entries, key):
    """The recorded path of the existing folder `key` names, or for a new folder the existing folder
    it would be made in, through any new folders around it. [] for the top level or an unknown key."""
    seen = set()
    while _is_new_key(key) and key not in seen:
        seen.add(key)
        key = _as_dict(folder_entries.get(key)).get("parent")
    return _recorded_path(folder_entries, key)


def is_icon(entry):
    """Whether an icon entry names a folder and is written as save_folder_icon in apps/reader/views.py
    takes an icon: a set of ICON_SETS, a name of lowercase letters, digits and hyphens and a color
    of six lowercase hex digits. Which names and colors it may use is apps/reorganize/icons.py's."""
    return (
        isinstance(entry.get("folder"), str)
        and entry.get("set") in ICON_SETS
        and isinstance(entry.get("icon"), str)
        and ICON_NAME_PATTERN.match(entry["icon"]) is not None
        and isinstance(entry.get("color"), str)
        and ICON_COLOR_PATTERN.match(entry["color"]) is not None
    )


def removes_copy(entry):
    """Whether a move only removes an extra copy of its site (_Applier._apply_moves)."""
    return entry.get("removes_copy") is True


def chosen_folder(entry, decision):
    """The key of the folder the reader chose for a move instead of the proposal's (its decision's
    "to"), or None to go where the proposal says. A removal of an extra copy adds its site nowhere,
    so a choice there means nothing and is ignored."""
    key = _as_dict(decision).get("to")
    return key if isinstance(key, str) and not removes_copy(entry) else None


def _move_outcome(arrive, leave, source_lock):
    if arrive is False or source_lock == "skip":
        return "stay"
    if leave is False or source_lock == "keep":
        # A copy only ever happens on an explicit accept.
        return "both" if arrive is True else "ask"
    return "move"


def _dead_action(entry, decision):
    """The user's choice for a dead site, else its suggestion, so a suggested unsubscribe applies
    unless the user keeps or mutes the site. An entry suggesting neither has no action."""
    if decision in DEAD_ACTIONS:
        return decision
    suggest = entry.get("suggest")
    return suggest if suggest in ("mute", "unsubscribe") else None


def _rejected_new_folders(proposal, ops_approved):
    """New folder keys whose create, or the create of a new folder around them, is rejected or missing."""
    create_ids = {}
    for entry in _entries(proposal, "ops", unique=True):
        if entry.get("type") == "create":
            create_ids.setdefault(entry.get("folder"), entry["id"])
    new_entries = {key: entry for key, entry in _as_dict(proposal.get("folders")).items() if _is_new_key(key)}

    rejected = set()
    for key in new_entries:
        current, seen = key, set()
        while _is_new_key(current) and current not in seen:
            seen.add(current)
            op_id = create_ids.get(current)
            if op_id is None or not ops_approved.get(op_id, True):
                rejected.add(key)
                break
            current = _as_dict(new_entries.get(current)).get("parent")
    return rejected


def _feeds_in_locked_folders(tree, locks):
    return {
        feed_id
        for folder in tree._folders()
        if lock_for(folder.path(), locks) is not None
        for feed_id in folder.feeds()
    }


def apply_plan(folders, proposal, decisions, locks, refused=None):
    """Apply the approved parts of `proposal` to the stored `folders` list and return an ApplyResult.

    `refused` is {add id: reason} for adds the caller has found it cannot make, such as a site that
    can no longer be subscribed to. Each is skipped with its reason and adds nothing.
    """
    applier = _Applier(folders, proposal, decisions, locks, refused)
    applier.run()
    return applier.result()


def restore_folders(snapshot_folders, current_folders, subscribed_feed_ids):
    """The stored list an undo saves: `snapshot_folders`, the tree before a reorganization, kept
    up to date with the sites the user has subscribed to or left since.

    Sites missing from `subscribed_feed_ids` are dropped. A site in `current_folders` that the
    snapshot lacks goes to each folder it is in now whose path the snapshot also has, after what
    the snapshot keeps there, and to the top level when it is in none of them.
    """
    subscribed = set(subscribed_feed_ids)
    tree = FolderTree.from_list(snapshot_folders)
    snapshot_feeds = tree.feed_ids()
    for folder in tree.root.walk():
        folder.items = [item for item in folder.items if isinstance(item, _Folder) or item in subscribed]

    unplaced = []
    for folder in FolderTree.from_list(current_folders).root.walk():
        destination = tree._find(folder.path())
        for feed_id in folder.feeds():
            if feed_id in snapshot_feeds or feed_id not in subscribed:
                continue
            if destination is None:
                unplaced.append(feed_id)
            elif feed_id not in destination.items:
                destination.append(feed_id)

    placed = tree.feed_ids()
    for feed_id in unplaced:
        if feed_id not in placed:
            tree.root.append(feed_id)
            placed.add(feed_id)
    return tree.to_list()


def sanitize_proposal(proposal, folders, locks):
    """A copy of `proposal` without anything that cannot apply to `folders` under `locks`.

    The checks are apply_plan's own, run with every item approved, every move accepted as at least a
    copy and every dead site muted. Whatever apply_plan skips in that run, and
    any new folder that would end up empty, is removed until a run skips nothing. So an add survives
    only into a folder the run keeps, of a site the user does not follow, once per site, and an icon
    only for an open folder the run keeps, once per folder.
    """
    tree = FolderTree.from_list(folders)
    clean = _normalized_proposal(proposal, team_title_limit(locks))
    _point_matching_creates_at_existing_folders(clean, tree)

    while True:
        decisions = {
            "moves": {entry["id"]: {"arrive": True} for entry in clean["moves"]},
            # Muting leaves the tree alone, so no folder op passes only because a suggested
            # unsubscribe, which the reader can still turn into a keep, would have emptied its folder.
            "dead": {entry["id"]: "mute" for entry in clean["dead"]},
        }
        applier = _Applier(folders, clean, decisions, locks)
        applier.run()

        empty_keys = {key for key, folder in applier.created_folders if not applier.attached(folder)}
        if empty_keys:
            clean["ops"] = [
                entry
                for entry in clean["ops"]
                if not (entry["type"] == "create" and entry.get("folder") in empty_keys)
            ]
            continue

        dropped = {(section, entry_id) for section, entry_id, _ in applier.skipped} | applier.no_ops
        if not dropped:
            break
        for section in SECTIONS:
            clean[section] = [entry for entry in clean[section] if (section, entry["id"]) not in dropped]

    clean["folders"] = _kept_folders(clean, tree, locks)
    return clean


def _normalized_proposal(proposal, title_limit=None):
    """Well-formed entries only: string ids unique within a section, int feed ids, folder names
    clean_folder_name() lets through with `title_limit` (team_title_limit())."""
    proposal = _as_dict(proposal)

    folders = {}
    for key, entry in _as_dict(proposal.get("folders")).items():
        entry = _as_dict(entry)
        if _is_existing_key(key) and _valid_path(entry.get("path")):
            folders[key] = dict(entry, path=list(entry["path"]))
        elif _is_new_key(key):
            name = clean_folder_name(entry.get("name"), title_limit)
            if name is not None and isinstance(entry.get("parent"), str):
                folders[key] = dict(entry, name=name)

    ops = []
    for entry in _entries(proposal, "ops", unique=True):
        if entry.get("type") not in OP_TYPES:
            continue
        entry = dict(entry)
        if entry["type"] == "rename":
            entry["name"] = clean_folder_name(entry.get("name"), title_limit)
            if entry["name"] is None:
                continue
        ops.append(entry)

    moves = [
        dict(entry) for entry in _entries(proposal, "moves", unique=True) if is_feed_id(entry.get("feed_id"))
    ]

    dead = []
    for entry in _entries(proposal, "dead", unique=True):
        if is_feed_id(entry.get("feed_id")):
            suggest = "unsubscribe" if entry.get("suggest") == "unsubscribe" else "mute"
            dead.append(dict(entry, suggest=suggest))

    adds = [
        dict(entry)
        for entry in _entries(proposal, "adds", unique=True)
        if is_feed_id(entry.get("feed_id")) and isinstance(entry.get("to"), str)
    ]

    icons = [dict(entry) for entry in _entries(proposal, "icons", unique=True) if is_icon(entry)]

    return {"folders": folders, "ops": ops, "moves": moves, "dead": dead, "adds": adds, "icons": icons}


def _point_matching_creates_at_existing_folders(proposal, tree):
    """Replace each new folder that matches a sibling by name, ignoring case, with that sibling's key."""
    folders = proposal["folders"]
    bound = {key: tree._find(entry["path"]) for key, entry in folders.items() if _is_existing_key(key)}
    key_for_folder = {}
    for key, folder in bound.items():
        if folder is not None:
            key_for_folder.setdefault(folder, key)
    canonical_keys = {tuple(path): key for key, path in tree.folder_keys().items()}

    def key_for(folder):
        if folder not in key_for_folder:
            key = canonical_keys[tuple(folder.path())]
            index = len(canonical_keys)
            while key in folders:
                key = "e%d" % index
                index += 1
            folders[key] = {"path": folder.path()}
            bound[key] = folder
            key_for_folder[folder] = key
        return key_for_folder[folder]

    created_keys = []
    for entry in proposal["ops"]:
        key = entry.get("folder")
        if entry["type"] == "create" and key in folders and _is_new_key(key) and key not in created_keys:
            created_keys.append(key)

    rewrites = {}
    claimed = {}
    for key in _parents_first(created_keys, folders):
        entry = folders[key]
        entry["parent"] = rewrites.get(entry["parent"], entry["parent"])
        parent = tree.root if entry["parent"] == ROOT_KEY else bound.get(entry["parent"])
        sibling = parent.subfolder_named(entry["name"], ignore_case=True) if parent is not None else None
        claim = (entry["parent"], entry["name"].lower())
        if sibling is not None:
            rewrites[key] = key_for(sibling)
        elif claim in claimed:
            rewrites[key] = claimed[claim]
        else:
            claimed[claim] = key
    if not rewrites:
        return

    proposal["ops"] = [
        entry
        for entry in proposal["ops"]
        if not (entry["type"] == "create" and entry.get("folder") in rewrites)
    ]
    for entry in proposal["ops"]:
        for field_name in ("folder", "parent", "into"):
            if entry.get(field_name) in rewrites:
                entry[field_name] = rewrites[entry[field_name]]
    for entry in proposal["moves"] + proposal["adds"]:
        for field_name in ("from", "to"):
            if entry.get(field_name) in rewrites:
                entry[field_name] = rewrites[entry[field_name]]
    for entry in proposal["icons"]:
        if entry["folder"] in rewrites:
            entry["folder"] = rewrites[entry["folder"]]
    for key in rewrites:
        del folders[key]
    for entry in folders.values():
        if entry.get("parent") in rewrites:
            entry["parent"] = rewrites[entry["parent"]]


def _parents_first(keys, folders):
    """New folder keys ordered so each comes after its new parent. Keys in a parent cycle are left out."""
    ordered = []
    remaining = list(keys)
    while remaining:
        ready = [key for key in remaining if folders[key]["parent"] not in remaining]
        if not ready:
            break
        ordered.extend(ready)
        remaining = [key for key in remaining if key not in ready]
    return ordered


def _kept_folders(proposal, tree, locks):
    """The proposal's folder entries worth keeping: every one an item names, with the new folders
    around them, and every open existing folder the tree has, which a reader can choose as a move's
    folder (its decision's "to") though the proposal leaves it alone."""
    referenced = _referenced_folders(proposal)
    return {
        key: entry
        for key, entry in proposal["folders"].items()
        if key in referenced
        or (
            _is_existing_key(key)
            and lock_for(entry.get("path"), locks) is None
            and tree._find(entry.get("path")) is not None
        )
    }


def _referenced_folders(proposal):
    """The folder keys an item of `proposal` names, with the new folders around them."""
    referenced = set()
    for entry in proposal["ops"]:
        referenced.update(entry.get(field_name) for field_name in ("folder", "parent", "into"))
    for entry in proposal["moves"]:
        referenced.update((entry.get("from"), entry.get("to")))
    for entry in proposal["adds"]:
        referenced.add(entry.get("to"))
    for entry in proposal["icons"]:
        referenced.add(entry.get("folder"))

    pending = [key for key in referenced if _is_new_key(key)]
    while pending:
        parent = _as_dict(proposal["folders"].get(pending.pop())).get("parent")
        if parent not in referenced:
            referenced.add(parent)
            if _is_new_key(parent):
                pending.append(parent)
    return referenced


class _FeedSets:
    """The feed ids directly in each folder, as a set made the first time a folder is asked about.
    A set stays right only while its folder's sites change through it."""

    def __init__(self):
        self.sets = {}

    def of(self, folder):
        if folder not in self.sets:
            self.sets[folder] = set(folder.feeds())
        return self.sets[folder]


class _Applier:
    """One application of a proposal to a tree, in the order run() lists."""

    def __init__(self, folders, proposal, decisions, locks, refused=None):
        self.tree = FolderTree.from_list(folders)
        self.proposal = _as_dict(proposal)
        self.folder_entries = _as_dict(self.proposal.get("folders"))
        self.resolved = resolve_decisions(proposal, decisions, folders, locks)
        self.refused = _as_dict(refused)
        decisions = _as_dict(decisions)
        self.move_decisions = _as_dict(decisions.get("moves"))
        self.dead_decisions = _as_dict(decisions.get("dead"))

        self.feeds_before = self.tree.feed_ids()
        # The team sites this apply leaves where they are, and the title of the team's top level folder,
        # which no top level folder of the person's own may take (apps/reorganize/teams.py).
        self.team_sites = team_sites(locks)
        self.team_root = team_root(locks)
        # plan.py: the longest name a team's own folder may have, or None for a person's own folders.
        self.title_limit = team_title_limit(locks)
        self.original_paths = {folder: folder.path() for folder in self.tree._folders()}
        self.locked = {}  # locked folder -> (lock mode, original path, original contents)
        for folder, path in self.original_paths.items():
            mode = lock_for(path, locks)
            if mode is not None:
                self.locked[folder] = (mode, path, folder.to_list())

        self.existing = {}  # existing folder key -> (folder, reason it could not be bound)
        self.new_folders = {}  # new folder key -> (folder, reason it could not be created)
        self.create_ops = {}  # new folder key -> its create op
        self.created_folders = []  # (new folder key, folder) for folders this plan added to the tree
        self.entries = {}
        self.skipped = []  # (section, id, reason)
        self.no_ops = set()  # (section, id) of approved ops that would change nothing
        self.moved, self.copied = [], []  # (feed id, source folder, destination folder)
        self.redirected = []  # the site of each move or copy made into a folder the reader chose
        self.merged, self.removed = [], []
        self.mute, self.unsubscribe = [], []
        self.added = []  # (add id, feed id, destination folder)
        self.icons = []  # (icon id, folder)

        # What the review in apps/reorganize/review.py reads of a run besides result(). None of it
        # changes what the run does. `loaded_feeds` holds every folder's sites as loaded, the top
        # level's too; `reasons` the reason each item was last skipped for by _skip(), which leaves
        # out the duplicates and malformed entries _validated() drops; `happened` the (section, id)
        # of each op and move that changed the tree; `arrivals` the sites a move or copy put in each
        # folder, in the order they arrived; `merged_folders` and `removed_folders` the folders a
        # merge or a remove took out of the tree.
        self.loaded_feeds = {folder: folder.feeds() for folder in self.tree.root.walk()}
        self.reasons = {section: {} for section in SECTIONS}
        self.happened = set()
        self.arrivals = {}
        self.merged_folders, self.removed_folders = set(), set()

    def run(self):
        for section in SECTIONS:
            self.entries[section] = self._validated(section)
        self._bind_existing()
        self._apply_creates()
        self._apply_moves()
        self._apply_dead_sites()
        self._apply_renames()
        self._apply_nests()
        self._apply_merges()
        # After merges, so an add never keeps a folder from merging away, and before the empty new
        # folders go, so a new folder the user kept for its suggested sites alone keeps them.
        self._apply_adds()
        # Pruned before removes too, so an empty new folder does not keep its parent from being removed.
        self._prune_empty_new_folders()
        self._apply_removes()
        self._prune_empty_new_folders()
        # Last, so an icon goes only to a folder the new tree has.
        self._apply_icons()
        self._check_invariants()

    def result(self):
        unsubscribed = set(self.unsubscribe)
        keys = self._keys()
        return ApplyResult(
            folders=self.tree.to_list(),
            moved=[
                (
                    feed_id,
                    self._final_path(source),
                    self._final_path(destination) if destination is not None else None,
                )
                for feed_id, source, destination in self.moved
                if feed_id not in unsubscribed
            ],
            copied=[
                (feed_id, self._final_path(source), self._final_path(destination))
                for feed_id, source, destination in self.copied
                if feed_id not in unsubscribed
            ],
            redirected=sum(1 for feed_id in self.redirected if feed_id not in unsubscribed),
            created=[folder.path() for _, folder in self.created_folders if self.attached(folder)],
            path_changes=[
                {"old": old_path, "new": folder.path()}
                for folder, old_path in self.original_paths.items()
                if self.attached(folder) and folder.path() != old_path
            ],
            merged=[
                {"old": old_path, "into": self._final_path(into), "into_key": keys[into]}
                for old_path, into in self.merged
            ],
            removed=list(self.removed),
            mute_feed_ids=list(self.mute),
            unsubscribe_feed_ids=list(self.unsubscribe),
            added=[
                (entry_id, feed_id, self._final_path(destination))
                for entry_id, feed_id, destination in self.added
            ],
            skipped=[{"id": entry_id, "reason": reason} for _, entry_id, reason in self.skipped],
            final_paths=self._final_paths(),
            icons=[(entry_id, folder.path()) for entry_id, folder in self.icons],
            team_sites=self.team_sites,
        )

    def attached(self, folder):
        return folder.top() is self.tree.root

    def _keys(self):
        """{folder: its key} for every folder this plan has had, the top level, each in the tree before and each
        the proposal created, whether the new tree has it or not, keyed as ApplyResult.final_paths keys them.
        """
        keys = {self.tree.root: ROOT_KEY}
        # plan.py: original_paths follows the tree's document order, which FolderTree.folder_keys() numbers.
        keys.update({folder: "e%d" % index for index, folder in enumerate(self.original_paths)})
        keys.update({folder: key for key, folder in self.created_folders})
        return keys

    def _final_paths(self):
        """{folder key: path} for every folder left in the tree, keyed as ApplyResult describes."""
        paths = {}
        # original_paths follows the tree's document order, which FolderTree.folder_keys() numbers.
        for index, folder in enumerate(self.original_paths):
            if self.attached(folder):
                paths["e%d" % index] = folder.path()
        for key, folder in self.created_folders:
            if self.attached(folder):
                paths[key] = folder.path()
        return paths

    # Entries and keys

    def _validated(self, section):
        entries, seen = [], set()
        raw = self.proposal.get(section)
        for entry in raw if isinstance(raw, list) else []:
            entry_id = entry.get("id") if isinstance(entry, dict) else None
            if not isinstance(entry_id, str):
                self.skipped.append((section, None, INVALID))
            elif entry_id in seen or (section == "ops" and entry.get("type") not in OP_TYPES):
                self.skipped.append((section, entry_id, INVALID))
            else:
                seen.add(entry_id)
                entries.append(entry)
        return entries

    def _ops(self, op_type, approved_only=True):
        return [
            entry
            for entry in self.entries["ops"]
            if entry["type"] == op_type and (not approved_only or self.resolved["ops"].get(entry["id"], True))
        ]

    def _skip(self, section, entry, reason):
        self.skipped.append((section, entry["id"], reason))
        self.reasons[section][entry["id"]] = reason

    def _bind_existing(self):
        for key, entry in self.folder_entries.items():
            if not _is_existing_key(key):
                continue
            path = _as_dict(entry).get("path")
            if not _valid_path(path):
                self.existing[key] = (None, INVALID)
                continue
            folder = self.tree._find(path)
            self.existing[key] = (folder, None) if folder is not None else (None, FOLDER_CHANGED)

    def _node(self, key):
        """(folder, None) for a key that names a folder in the tree, else (None, reason)."""
        if key == ROOT_KEY:
            return self.tree.root, None
        if _is_existing_key(key) and key in self.existing:
            folder, reason = self.existing[key]
        elif _is_new_key(key) and key in self.new_folders:
            folder, reason = self.new_folders[key]
        else:
            return None, INVALID
        if folder is not None and not self.attached(folder):
            return None, FOLDER_CHANGED
        return folder, reason

    def _existing_node(self, key):
        if not _is_existing_key(key):
            return None, INVALID
        return self._node(key)

    def _is_locked(self, folder):
        return folder in self.locked

    def _lock_mode(self, folder):
        return self.locked[folder][0] if folder in self.locked else None

    def _holds_lock(self, folder):
        """Locked itself, or changing it would change the path of a locked folder inside it."""
        return any(locked.is_within(folder) for locked in self.locked)

    def _takes_team_root(self, parent, name):
        """Whether a folder called `name` in `parent` would be a top level folder titled as the team's,
        compared as apps/reader/folders.py own_top_level_title compares them."""
        return (
            self.team_root is not None
            and parent is self.tree.root
            and name.strip().lower() == self.team_root.strip().lower()
        )

    def _final_path(self, folder):
        return folder.path() if self.attached(folder) else folder.dropped_path

    def _drop(self, folder):
        folder.dropped_path = folder.path()
        folder.detach()

    # Steps, in run() order

    def _apply_creates(self):
        for entry in self._ops("create", approved_only=False):
            key = entry.get("folder")
            if (
                not _is_new_key(key)
                or key in self.create_ops
                or not isinstance(self.folder_entries.get(key), dict)
            ):
                self._skip("ops", entry, INVALID)
            else:
                self.create_ops[key] = entry
        for key in self.create_ops:
            self._create(key, set())

    def _create(self, key, visiting):
        if key in self.new_folders:
            return self.new_folders[key]
        entry = self.create_ops.get(key)
        if entry is None:
            outcome = (None, INVALID)
        elif not self.resolved["ops"].get(entry["id"], True):
            outcome = (None, FOLDER_REJECTED)
        else:
            outcome = self._place_new_folder(key, visiting | {key})
            if outcome[0] is None:
                self._skip("ops", entry, outcome[1])
        self.new_folders[key] = outcome
        return outcome

    def _place_new_folder(self, key, visiting):
        entry = self.folder_entries[key]
        name = clean_folder_name(entry.get("name"), self.title_limit)
        if name is None:
            return None, INVALID
        parent_key = entry.get("parent")
        if _is_new_key(parent_key) and parent_key in visiting:
            return None, WOULD_CYCLE
        if _is_new_key(parent_key):
            parent, reason = self._create(parent_key, visiting)
        else:
            parent, reason = self._node(parent_key)
        if parent is None:
            return None, reason
        if self._is_locked(parent):
            return None, LOCKED
        if self._takes_team_root(parent, name):
            return None, NAME_TAKEN
        sibling = parent.subfolder_named(name, ignore_case=True)
        if sibling is not None:
            # The folder exists already, so arrivals go there, as add_object_to_folder in
            # utils/feed_functions.py does for a folder name that is already taken.
            return sibling, None
        folder = _Folder(name)
        parent.append(folder)
        self.created_folders.append((key, folder))
        return folder, None

    def _apply_moves(self):
        """Every move, with every placement leaving before any arrives.

        A move marked "removes_copy" (removes_copy) takes its site out of its source and adds it to
        no folder. Its "to" names the folder the site is expected to end up in, for the dialog to
        show, and is never looked up, so nothing that becomes of that folder changes the removal.
        Resolved as "move" it removes the copy, and any other outcome leaves the copy as it is. It is
        skipped as any move is when its source is unknown, gone or locked or no longer holds the
        site, and with FEED_NOT_IN_FOLDER when, once every other move has left and arrived, the site
        would be in no folder.

        Any other move goes to the folder the reader chose for it (chosen_folder()), when they chose
        one, instead of its "to". resolve_decisions() makes it stay when that folder is its own
        source, a new folder whose create the reader turned down, one an approved remove or merge
        takes away, or a locked one. A chosen folder the apply cannot find, or that is locked by
        then, also leaves the site where it is, and none of these is reported as skipped, as a move
        into a turned-down new folder is not. The top level can be chosen. A site already in the
        chosen folder leaves its source and is not added twice, and a move out of a "keep" folder
        copies the site into the chosen folder when the reader accepts the copy.
        """
        planned, placements = [], set()
        # Each folder's sites as a set, so checking a move costs the same however big its folder is.
        held_before = _FeedSets()
        for entry in self.entries["moves"]:
            feed_id, source_key = entry.get("feed_id"), entry.get("from")
            removes = removes_copy(entry)
            chosen = chosen_folder(entry, self.move_decisions.get(entry["id"]))
            source, source_reason = self._node(source_key)
            if not is_feed_id(feed_id) or _is_new_key(source_key) or source_reason == INVALID:
                self._skip("moves", entry, INVALID)
                continue
            if feed_id in self.team_sites:
                # plan.py: a team site stays wherever the person files it, as a site in a locked folder does.
                self._skip("moves", entry, LOCKED)
                continue
            if removes:
                destination, destination_reason = None, None
            else:
                destination, destination_reason = self._node(entry.get("to") if chosen is None else chosen)
            outcome = self.resolved["moves"].get(entry["id"])
            if (
                chosen is not None
                and outcome in ("move", "both")
                and (destination is None or self._is_locked(destination))
            ):
                # A folder the reader chose that the apply cannot use leaves the site where it is, as
                # a move into a new folder the reader turned down does.
                continue
            if destination_reason == INVALID and chosen is None:
                self._skip("moves", entry, INVALID)
                continue

            if outcome not in ("move", "both"):
                decision = _as_dict(self.move_decisions.get(entry["id"]))
                wanted = _move_outcome(decision.get("arrive"), decision.get("leave"), None)
                dropped_by_skip_lock = source is not None and self._lock_mode(source) == "skip"
                if (
                    dropped_by_skip_lock
                    and wanted in ("move", "both")
                    and destination_reason != FOLDER_REJECTED
                ):
                    self._skip("moves", entry, LOCKED)
                continue

            if source is None or (destination is None and not removes):
                self._skip("moves", entry, source_reason or destination_reason)
            elif source is destination or (feed_id, source) in placements:
                self._skip("moves", entry, INVALID)
            elif feed_id not in held_before.of(source):
                self._skip("moves", entry, FEED_NOT_IN_FOLDER)
            elif (destination is not None and self._is_locked(destination)) or (
                outcome == "move" and self._is_locked(source)
            ):
                self._skip("moves", entry, LOCKED)
            else:
                placements.add((feed_id, source))
                planned.append((entry, feed_id, source, destination, outcome))

        planned = self._without_removals_leaving_sites_nowhere(planned)

        # Every placement leaves before any arrives, so the result does not depend on move order. Each
        # folder's leaving sites go in one pass that keeps the rest in their order.
        leaving = {}
        for entry, feed_id, source, destination, outcome in planned:
            if outcome == "move":
                leaving.setdefault(source, set()).add(feed_id)
        for source, feed_ids in leaving.items():
            source.items[:] = [
                item for item in source.items if isinstance(item, _Folder) or item not in feed_ids
            ]
        held_after = _FeedSets()
        for entry, feed_id, source, destination, outcome in planned:
            if removes_copy(entry):
                if outcome == "move":
                    self.moved.append((feed_id, source, None))
                    self.happened.add(("moves", entry["id"]))
                continue
            already_there = feed_id in held_after.of(destination)
            if not already_there:
                destination.append(feed_id)
                held_after.of(destination).add(feed_id)
                self.arrivals.setdefault(destination, []).append(feed_id)
            if outcome == "move" or not already_there:
                (self.moved if outcome == "move" else self.copied).append((feed_id, source, destination))
                self.happened.add(("moves", entry["id"]))
                if chosen_folder(entry, self.move_decisions.get(entry["id"])) is not None:
                    self.redirected.append(feed_id)

    def _without_removals_leaving_sites_nowhere(self, planned):
        """`planned` without each removal that would leave its site in no folder once every move in
        `planned` has left and arrived, each skipped with FEED_NOT_IN_FOLDER.

        The removals are checked in proposal order, and one that is dropped no longer leaves its
        source for the next removal of the same site. The folders holding each such site, and each
        one's planned leaves and arrivals, are gathered once."""
        removals = [item for item in planned if removes_copy(item[0]) and item[4] == "move"]
        if not removals:
            return planned
        holders = {feed_id: set() for _, feed_id, _, _, _ in removals}
        for folder in self.tree.root.walk():
            for feed_id in folder.feeds():
                if feed_id in holders:
                    holders[feed_id].add(folder)
        leaves = {feed_id: set() for feed_id in holders}
        arrivals = {feed_id: set() for feed_id in holders}
        for entry, feed_id, source, destination, outcome in planned:
            if feed_id not in holders:
                continue
            if outcome == "move":
                leaves[feed_id].add(source)
            if not removes_copy(entry) and outcome in ("move", "both"):
                arrivals[feed_id].add(destination)

        dropped = set()
        for item in removals:
            entry, feed_id, source = item[0], item[1], item[2]
            if not (holders[feed_id] - leaves[feed_id]) | arrivals[feed_id]:
                leaves[feed_id].discard(source)
                dropped.add(id(item))
                self._skip("moves", entry, FEED_NOT_IN_FOLDER)
        return [item for item in planned if id(item) not in dropped]

    def _apply_dead_sites(self):
        seen_feeds = set()
        for entry in self.entries["dead"]:
            feed_id = entry.get("feed_id")
            if not is_feed_id(feed_id) or feed_id in seen_feeds:
                self._skip("dead", entry, INVALID)
                continue
            seen_feeds.add(feed_id)
            action = self.resolved["dead"].get(entry["id"])
            wanted = _dead_action(entry, self.dead_decisions.get(entry["id"]))
            if wanted in ("mute", "unsubscribe") and feed_id not in self.feeds_before:
                self._skip("dead", entry, FEED_NOT_IN_FOLDER)
            elif wanted in ("mute", "unsubscribe") and action is None:
                self._skip("dead", entry, LOCKED)
            elif action == "mute":
                self.mute.append(feed_id)
            elif action == "unsubscribe":
                self.unsubscribe.append(feed_id)
        # Each unsubscribed site leaves every folder that holds it, all found in one walk of the tree.
        leaving = set(self.unsubscribe)
        if leaving:
            for folder in self.tree.root.walk():
                for feed_id in leaving.intersection(folder.items):
                    folder.items.remove(feed_id)

    def _apply_renames(self):
        for entry in self._ops("rename"):
            folder, reason = self._existing_node(entry.get("folder"))
            name = clean_folder_name(entry.get("name"), self.title_limit)
            if folder is None:
                self._skip("ops", entry, reason)
            elif name is None:
                self._skip("ops", entry, INVALID)
            elif self._holds_lock(folder):
                self._skip("ops", entry, LOCKED)
            elif name == folder.name:
                self.no_ops.add(("ops", entry["id"]))
            elif folder.parent.subfolder_named(
                name, ignore_case=True, excluding=folder
            ) is not None or self._takes_team_root(folder.parent, name):
                self._skip("ops", entry, NAME_TAKEN)
            else:
                folder.name = name
                self.happened.add(("ops", entry["id"]))

    def _apply_nests(self):
        for entry in self._ops("nest"):
            folder, reason = self._existing_node(entry.get("folder"))
            parent, parent_reason = self._node(entry.get("parent"))
            if folder is None or parent is None:
                self._skip("ops", entry, reason or parent_reason)
            elif self._holds_lock(folder) or self._is_locked(parent):
                self._skip("ops", entry, LOCKED)
            elif parent.is_within(folder):
                self._skip("ops", entry, WOULD_CYCLE)
            elif parent is folder.parent:
                self.no_ops.add(("ops", entry["id"]))
            elif parent.subfolder_named(folder.name, ignore_case=True) is not None or self._takes_team_root(
                parent, folder.name
            ):
                self._skip("ops", entry, NAME_TAKEN)
            else:
                folder.detach()
                parent.append(folder)
                self.happened.add(("ops", entry["id"]))

    def _apply_merges(self):
        # The sites in a merged folder leave through their own entries in "moves", which ran already.
        # A merge is all or nothing: a folder that keeps a site, or whose subfolders cannot all move,
        # stays exactly as it is.
        for entry in self._ops("merge"):
            folder, reason = self._existing_node(entry.get("folder"))
            into, into_reason = self._node(entry.get("into"))
            if folder is None or into is None:
                self._skip("ops", entry, reason or into_reason)
            elif into is folder:
                self._skip("ops", entry, INVALID)
            elif self._holds_lock(folder) or self._is_locked(into):
                self._skip("ops", entry, LOCKED)
            elif into.is_within(folder):
                self._skip("ops", entry, WOULD_CYCLE)
            elif folder.feeds():
                self._skip("ops", entry, NOT_EMPTY)
            elif self._subfolders_clash(folder, into):
                self._skip("ops", entry, NAME_TAKEN)
            else:
                for subfolder in folder.subfolders():
                    subfolder.detach()
                    into.append(subfolder)
                self.merged.append((self.original_paths[folder], into))
                self.merged_folders.add(folder)
                self.happened.add(("ops", entry["id"]))
                self._drop(folder)

    def _subfolders_clash(self, folder, into):
        """True if moving every subfolder of `folder` into `into` would repeat a name, ignoring case."""
        names = [subfolder.name.lower() for subfolder in folder.subfolders()]
        if len(names) != len(set(names)):
            return True
        return any(
            into.subfolder_named(name, ignore_case=True, excluding=folder) is not None
            or self._takes_team_root(into, name)
            for name in names
        )

    def _apply_removes(self):
        candidates = []
        for entry in self._ops("remove"):
            folder, reason = self._existing_node(entry.get("folder"))
            if folder is None:
                self._skip("ops", entry, reason)
            else:
                candidates.append((entry, folder))
        # Deepest first, so a folder whose only contents are folders being removed empties in time.
        candidates.sort(key=lambda candidate: -len(candidate[1].path()))
        for entry, folder in candidates:
            if not self.attached(folder):
                self._skip("ops", entry, FOLDER_CHANGED)
            elif self._holds_lock(folder):
                self._skip("ops", entry, LOCKED)
            elif folder.items:
                self._skip("ops", entry, NOT_EMPTY)
            else:
                self.removed.append(self.original_paths[folder])
                self.removed_folders.add(folder)
                self.happened.add(("ops", entry["id"]))
                self._drop(folder)

    def _apply_adds(self):
        seen_feeds = set()
        for entry in self.entries["adds"]:
            feed_id, key = entry.get("feed_id"), entry.get("to")
            destination, reason = self._node(key)
            if not is_feed_id(feed_id) or feed_id in seen_feeds or key == ROOT_KEY or reason == INVALID:
                self._skip("adds", entry, INVALID)
                continue
            seen_feeds.add(feed_id)
            outcome = self.resolved["adds"].get(entry["id"])
            if outcome is False or (outcome is None and reason == FOLDER_REJECTED):
                # The user turned it down, or turned down the new folder it was for.
                continue
            if outcome is None or (destination is not None and self._is_locked(destination)):
                self._skip("adds", entry, LOCKED)
            elif destination is None:
                self._skip("adds", entry, reason)
            elif feed_id in self.feeds_before:
                self._skip("adds", entry, ALREADY_SUBSCRIBED)
            elif entry["id"] in self.refused:
                self._skip("adds", entry, self.refused[entry["id"]])
            else:
                destination.append(feed_id)
                self.added.append((entry["id"], feed_id, destination))

    def _apply_icons(self):
        """Each approved icon whose folder the new tree has, open, for the caller to save.

        An icon whose folder is not there, as a new folder whose create was turned down or that
        ended up empty, or a folder merged or removed away, changes nothing, and neither does one
        whose folder is locked or already has an icon from an earlier entry, through another key
        that names the same folder. None of those is reported: they are no_ops, which
        sanitize_proposal() drops. One the reader turned down is left out too. An entry that names
        the top level, a key the proposal has no folder for, or a folder an earlier entry named is
        skipped as INVALID, as is one whose icon, set or color is not written the way is_icon()
        takes.
        """
        seen_keys, iconed = set(), set()
        for entry in self.entries["icons"]:
            key = entry.get("folder")
            folder, reason = self._node(key)
            if not is_icon(entry) or key == ROOT_KEY or key in seen_keys or reason == INVALID:
                self._skip("icons", entry, INVALID)
                continue
            seen_keys.add(key)
            if not self.resolved["icons"].get(entry["id"], True):
                continue
            if folder is None or self._is_locked(folder) or folder in iconed:
                self.no_ops.add(("icons", entry["id"]))
                continue
            iconed.add(folder)
            self.icons.append((entry["id"], folder))

    def _prune_empty_new_folders(self):
        # Deepest first, so a new folder holding only an empty new folder goes too.
        for _, folder in sorted(self.created_folders, key=lambda created: -len(created[1].path())):
            if self.attached(folder) and not folder.items:
                self._drop(folder)

    def offers(self):
        """{section: {id: offered}} for every item of the proposal with an id, after run(): whether the
        review offers it, which it does while the locks and the folders as they were loaded let it
        happen, whatever the decisions say. The review in apps/reorganize/review.py shows nothing it
        does not offer.

        A move is offered out of a folder that held its site and is not skip-locked, into a folder
        that can take it other than its source. One that removes an extra copy never looks at its
        "to", and is offered while another folder also held the site, since without one the run skips
        it rather than leave the site in no folder. A create is offered when its folder could be made,
        under existing folders that are not locked, and any other folder change on an existing folder
        that holds no lock, toward a folder that can take it. A dead site is offered while the user
        follows it outside the locked folders, an add unless the run found it invalid, and an icon
        unless the run found it invalid while its folder could take one.
        """

        def start_node(key):
            if key == ROOT_KEY:
                return self.tree.root
            if _is_existing_key(key) and key in self.existing:
                return self.existing[key][0]
            return None

        def placeable(key, visiting=frozenset()):
            if not _is_new_key(key):
                folder = start_node(key)
                return folder is not None and not self._is_locked(folder)
            entry = self.folder_entries.get(key)
            if not isinstance(entry, dict) or key in visiting or clean_folder_name(entry.get("name")) is None:
                return False
            return placeable(entry.get("parent"), visiting | {key})

        # Each folder's sites as loaded, as a set made the first time a move asks about the folder, and
        # how many folders held each site, counted only when a move removes an extra copy.
        loaded_sets = {}
        holder_counts = {}
        if any(removes_copy(entry) for entry in self.entries["moves"]):
            for feeds in self.loaded_feeds.values():
                for feed_id in feeds:
                    holder_counts[feed_id] = holder_counts.get(feed_id, 0) + 1

        def held_loaded(folder, feed_id):
            if folder not in self.loaded_feeds:
                return False
            if folder not in loaded_sets:
                loaded_sets[folder] = set(self.loaded_feeds[folder])
            return feed_id in loaded_sets[folder]

        moves = {}
        for entry in _entries(self.proposal, "moves", unique=True):
            feed_id = entry.get("feed_id")
            source = start_node(entry.get("from"))
            if removes_copy(entry):
                goes_somewhere = holder_counts.get(feed_id, 0) > 1
            else:
                goes_somewhere = placeable(entry.get("to")) and start_node(entry.get("to")) is not source
            moves[entry["id"]] = (
                is_feed_id(feed_id)
                and source is not None
                and self._lock_mode(source) != "skip"
                and held_loaded(source, feed_id)
                and goes_somewhere
            )

        offered_ops = {}
        for entry in self.entries["ops"]:
            key = entry.get("folder")
            folder = start_node(key)
            if entry["type"] == "create":
                offered = isinstance(key, str) and self.create_ops.get(key) is entry and placeable(key)
            else:
                offered = folder is not None and folder is not self.tree.root and not self._holds_lock(folder)
                if entry["type"] == "nest":
                    offered = offered and placeable(entry.get("parent"))
                elif entry["type"] == "merge":
                    offered = offered and placeable(entry.get("into"))
            offered_ops[entry["id"]] = offered
        ops = {
            entry["id"]: offered_ops.get(entry["id"], False)
            for entry in _entries(self.proposal, "ops", unique=True)
        }

        locked_feeds = {feed_id for folder in self.locked for feed_id in self.loaded_feeds.get(folder, ())}
        dead = {
            entry["id"]: is_feed_id(entry.get("feed_id"))
            and entry["feed_id"] in self.feeds_before
            and entry["feed_id"] not in locked_feeds
            for entry in _entries(self.proposal, "dead", unique=True)
        }
        adds = {
            entry["id"]: self.reasons["adds"].get(entry["id"]) != INVALID
            for entry in _entries(self.proposal, "adds", unique=True)
        }
        icons = {
            entry["id"]: self.reasons["icons"].get(entry["id"]) != INVALID and placeable(entry.get("folder"))
            for entry in _entries(self.proposal, "icons", unique=True)
        }
        return {"moves": moves, "ops": ops, "dead": dead, "adds": adds, "icons": icons}

    def _check_invariants(self):
        expected_feeds = (self.feeds_before - set(self.unsubscribe)) | {
            feed_id for _, feed_id, _ in self.added
        }
        if self.tree.feed_ids() != expected_feeds:
            raise PlanError(
                "Feed set changed: lost %s, gained %s"
                % (
                    sorted(expected_feeds - self.tree.feed_ids()),
                    sorted(self.tree.feed_ids() - expected_feeds),
                )
            )
        for folder, (_, path, contents) in self.locked.items():
            if not self.attached(folder) or folder.path() != path or folder.to_list() != contents:
                raise PlanError("Locked folder %s changed" % (path,))


def _entries(proposal, section, unique=False):
    """Dict entries of a proposal section that carry a string id, optionally first occurrence only."""
    raw = _as_dict(proposal).get(section)
    entries, seen = [], set()
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if unique and entry["id"] in seen:
            continue
        seen.add(entry["id"])
        entries.append(entry)
    return entries


def _recorded_path(folder_entries, key):
    if _is_existing_key(key):
        path = _as_dict(folder_entries.get(key)).get("path")
        if _valid_path(path):
            return list(path)
    return []


def clean_folder_name(name, title_limit=None):
    """The name with surrounding spaces removed, or None if it breaks the folder name limits.

    apps/reader/views.py add_folder and rename_folder refuse an empty name, and add_folder strips
    "river:" out of names, so a name holding it could not be made through them either. A proposed
    name also never holds " - ", which joins folder names into the paths that folder classifiers
    in apps/analyzer/models.py are stored under, is never "Top Level", the name the folder
    pickers give the top of the tree, and is never one of RESERVED_FOLDER_NAMES.

    With `title_limit`, for a team's own folders (team_title_limit()), the name is also one line of
    at most that many characters, as clean_folder_title in apps/team/folder_edits.py takes a team
    folder's title.
    """
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or "river:" in name or " - " in name or name.lower() == "top level":
        return None
    if name in RESERVED_FOLDER_NAMES:
        return None
    if title_limit is not None and (len(name) > title_limit or len(name.splitlines()) > 1):
        return None
    return name


def is_feed_id(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _is_existing_key(key):
    return isinstance(key, str) and key[:1] == "e" and key[1:].isdigit()


def _is_new_key(key):
    return isinstance(key, str) and key[:1] == "n" and key[1:].isdigit()


def _valid_path(path):
    return isinstance(path, (list, tuple)) and len(path) > 0 and all(isinstance(name, str) for name in path)


def _as_dict(value):
    return value if isinstance(value, dict) else {}
