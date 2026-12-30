"""The review of a ready reorganization proposal, worked out on the server for every client.

The web Organize sites dialog, iOS and Android all show the same review, so it is worked out here
once, from apps/reorganize/plan.py's own run of the proposal, and sent as data: what each item does
with the decisions as they stand, the folder cards it sits on, the counts, the Final preview, the
folder chooser and what each filter shows. A client turns the codes here into sentences in the
reader's language and sends what the reader taps as intents (apps/reorganize/intents.py).

work_out() runs the proposal with plan.py's _Applier and reads what the run did to each item and
folder. Review builds everything the screen shows from that, and to_json() is what
apps/reorganize/views.py sends as a summary's "review".

Folders are named by id: the JSON text of an existing folder's path as it was loaded ("[]" for the
top level, '["Tech","Apple"]'), or a new folder's key ("n3"). Items keep the proposal's own ids.
"""

import html
import json
import re

from django.utils.html import strip_tags

from apps.reorganize.collation import letter_order
from apps.reorganize.models import DEFAULT_SITE_AMOUNT, SITE_AMOUNTS, SITES_PER_FOLDER
from apps.reorganize.plan import (
    DEAD_ACTIONS,
    FOLDER_REJECTED,
    ROOT_KEY,
    PlanError,
    _Applier,
    _entries,
    _is_new_key,
    chosen_folder,
    clean_folder_name,
    folder_choices,
    is_feed_id,
    lock_for,
)
from utils import log as logging

TOP_ID = "[]"
# The review's filters, which every row, card and dead row lists those of it shows under.
FILTERS = ("all", "open", "no", "both", "suggested")
DEAD_GROUPS = ("failing", "quiet")
# A new folder that would end up with nothing in it, so it is never made: a create's reason beside
# plan.py's skip reasons.
EMPTY = "empty"
# A dead site's `since`, the month of its latest story (apps/reorganize/sites.py).
MONTH_PATTERN = re.compile(r"^\d{4}-\d{2}$")
# How the folder chooser writes a folder's path when the folders around it are not offered.
PATH_JOINER = " › "


def folder_id_for_path(path):
    """The id of the existing folder at `path`: its path as JSON text, written the way the web
    client's JSON.stringify writes it, so ids match across clients."""
    return json.dumps(list(path), ensure_ascii=False, separators=(",", ":"))


def read_locks(locks):
    """The locks as the dialog holds them: a folder is locked or not, and locked is "skip", so a
    "keep" lock saved by an earlier version of the dialog reads as "skip" too."""
    locks = locks if isinstance(locks, dict) else {}
    skip = []
    for path in list(locks.get("skip") or []) + list(locks.get("keep") or []):
        if isinstance(path, (list, tuple)) and list(path) not in skip:
            skip.append(list(path))
    return {"keep": [], "skip": skip}


def own_lock(path, locks):
    """Whether the folder at `path` is locked itself, rather than inside a locked folder."""
    return bool(path) and list(path) in [list(locked) for locked in locks.get("skip") or []]


def review_data(proposal, described, level=None):
    """The proposal as the review works it out. A suggested site `described` (suggested_feeds() in
    apps/reorganize/views.py) no longer describes is left out: that drops one that was deleted or
    that subscribing would now refuse, which an apply skips as unavailable, so counting it would
    show a folder with more sites than its rows.

    With a `level` (one of SITE_AMOUNTS), only the suggestions in play at it, as adds_in_play() in
    apps/reorganize/models.py keeps them: each folder's best SITES_PER_FOLDER[level] by rank, and none
    at "none". A suggestion's rank is its own "rank", 1 for its folder's best, or, in a proposal
    stored before ranks, its place among that folder's suggestions, counted before anything is left
    out."""
    proposal = proposal if isinstance(proposal, dict) else {}
    adds = proposal.get("adds")
    if not isinstance(adds, list):
        return proposal
    keep = SITES_PER_FOLDER.get(level, 0) if level is not None else None
    places = {}
    kept = []
    for entry in adds:
        if not isinstance(entry, dict):
            continue
        place = _hashable(entry.get("to"))
        places[place] = places.get(place, 0) + 1
        rank = entry.get("rank") if _is_number(entry.get("rank")) else places[place]
        if keep is not None and rank > keep:
            continue
        if isinstance(described.get(str(entry.get("feed_id"))), dict):
            kept.append(entry)
    return dict(proposal, adds=kept)


def suggest_level(site_amount):
    """The Suggested sites level the review is worked out at: the proposal's own, which starts at
    what setup chose, or DEFAULT_SITE_AMOUNT for one stored before levels, as summary() in
    apps/reorganize/views.py reports it."""
    return site_amount if site_amount in SITE_AMOUNTS else DEFAULT_SITE_AMOUNT


def site_title(raw):
    """A site's title as text: site titles can carry markup and entities, so the tags go and the
    entities are read, and a title that is nothing but markup stays as it was."""
    raw = raw or ""
    return html.unescape(strip_tags(raw)) or raw


class Plan:
    """What applying a proposal with decisions under locks does to a tree of folders, read from
    plan.py's _Applier after its run, item by item and folder by folder (work_out()).

    `resolved` is resolve_decisions()'s answer. `moves` is {id: {outcome, offered, happens}}, `ops`
    {id: {approved, offered, happens, reason}}, `dead` {id: {action, offered}}, `adds` {id: {approved,
    offered, happens, reason}} with `approved` true, false, or None when the site can't be added and
    `reason` why one that isn't turned down isn't added, and `icons` {id: {approved, offered,
    happens}}, for every item with an id. `offered` is false for an item the locks or the folders as
    they are now rule out (_Applier.offers()), which the review leaves off the screen.

    `folders` lists the top level, every folder and every new folder of the proposal as
    {id, key, is_new, name_before, name_after, place, before, after, arrivals, exists, fate, lock,
    feeds, arrived, added}: `place` is the folder's path after the changes, or where it was when it
    went, `fate` None, "merged", "removed", "rejected" or "unplaced" (a new folder never made, as one
    left with nothing in it), `feeds` the sites in it after the changes in stored order, `arrived`
    those of them a move or copy put there and `added` the suggested sites added to it. `folder_ids`
    maps every proposal folder key the tree has to its folder's id; a new folder whose name a folder
    beside it already has is that folder.
    """

    def __init__(self, applier):
        self.resolved = applier.resolved
        offers = applier.offers()
        proposal = applier.proposal

        happened = applier.happened
        op_reasons = dict(applier.reasons["ops"])
        for key, folder in applier.created_folders:
            entry = applier.create_ops[key]
            if applier.attached(folder):
                happened = happened | {("ops", entry["id"])}
            elif entry["id"] not in op_reasons:
                op_reasons[entry["id"]] = EMPTY
        added_ids = {entry_id for entry_id, _, _ in applier.added}
        icon_ids = {entry_id for entry_id, _ in applier.icons}

        self.moves = {
            entry["id"]: {
                "outcome": self.resolved["moves"].get(entry["id"]),
                "offered": bool(offers["moves"].get(entry["id"])),
                "happens": ("moves", entry["id"]) in happened,
            }
            for entry in _entries(proposal, "moves", unique=True)
        }
        self.ops = {
            entry["id"]: {
                "approved": self.resolved["ops"].get(entry["id"]),
                "offered": bool(offers["ops"].get(entry["id"])),
                "happens": ("ops", entry["id"]) in happened,
                "reason": op_reasons.get(entry["id"]),
            }
            for entry in _entries(proposal, "ops", unique=True)
        }
        self.dead = {
            entry["id"]: {
                "action": self.resolved["dead"].get(entry["id"]),
                "offered": bool(offers["dead"].get(entry["id"])),
            }
            for entry in _entries(proposal, "dead", unique=True)
        }
        self.adds = {
            entry["id"]: {
                "approved": self.resolved["adds"].get(entry["id"]),
                "offered": bool(offers["adds"].get(entry["id"])),
                "happens": entry["id"] in added_ids,
                "reason": applier.reasons["adds"].get(entry["id"]),
            }
            for entry in _entries(proposal, "adds", unique=True)
        }
        self.icons = {
            entry["id"]: {
                "approved": self.resolved["icons"].get(entry["id"]),
                "offered": bool(offers["icons"].get(entry["id"])),
                "happens": entry["id"] in icon_ids,
            }
            for entry in _entries(proposal, "icons", unique=True)
        }
        self._describe_folders(applier)

    def _describe_folders(self, applier):
        root = applier.tree.root
        ids = {root: TOP_ID}
        for folder, path in applier.original_paths.items():
            ids[folder] = folder_id_for_path(path)
        for key, folder in applier.created_folders:
            ids[folder] = key

        unsubscribed = set(applier.unsubscribe)
        added = {}
        for _, feed_id, destination in applier.added:
            added.setdefault(destination, []).append(feed_id)

        def describe(folder, folder_id, key):
            is_original = folder in applier.loaded_feeds
            attached = applier.attached(folder)
            arrived = [feed_id for feed_id in applier.arrivals.get(folder, []) if feed_id not in unsubscribed]
            fate = None
            if not attached:
                if folder in applier.merged_folders:
                    fate = "merged"
                elif folder in applier.removed_folders:
                    fate = "removed"
                else:
                    fate = "unplaced"
            original_path = applier.original_paths.get(folder, []) if is_original else []
            if attached:
                place = folder.path()
            else:
                place = folder.dropped_path if folder.dropped_path is not None else folder.path()
            return {
                "id": folder_id,
                "key": key,
                "is_new": not is_original,
                "name_before": (original_path[-1] or None) if original_path else None,
                "name_after": folder.name,
                "place": list(place),
                "before": len(applier.loaded_feeds[folder]) if is_original else 0,
                "after": len(folder.feeds()) if attached else 0,
                "arrivals": len(arrived),
                "exists": attached,
                "fate": fate,
                "lock": applier.locked[folder][0] if folder in applier.locked else None,
                "feeds": folder.feeds() if attached else [],
                "arrived": arrived if attached else [],
                "added": list(added.get(folder, [])) if attached else [],
            }

        self.folder_ids = {}
        key_for_original = {}
        for key, (folder, _) in applier.existing.items():
            if folder is not None:
                self.folder_ids[key] = ids[folder]
                key_for_original.setdefault(folder, key)
        self.folder_ids[ROOT_KEY] = TOP_ID

        self.folders = [describe(root, TOP_ID, ROOT_KEY)]
        for folder in applier.original_paths:
            self.folders.append(describe(folder, ids[folder], key_for_original.get(folder)))
        for key, entry in applier.folder_entries.items():
            if not _is_new_key(key):
                continue
            found = applier.new_folders.get(key)
            if found and found[0] is not None and ids.get(found[0]) != key:
                # A new folder whose name an existing folder beside it already has is that folder.
                self.folder_ids[key] = ids[found[0]]
                continue
            self.folder_ids[key] = key
            if found and found[0] is not None:
                self.folders.append(describe(found[0], key, key))
                continue
            entry = entry if isinstance(entry, dict) else {}
            name = clean_folder_name(entry.get("name")) or ""
            parent_id = self.folder_ids.get(_hashable(entry.get("parent")))
            parent_place = next((folder["place"] for folder in self.folders if folder["id"] == parent_id), [])
            self.folders.append(
                {
                    "id": key,
                    "key": key,
                    "is_new": True,
                    "name_before": None,
                    "name_after": name,
                    "place": parent_place + [name],
                    "before": 0,
                    "after": 0,
                    "arrivals": 0,
                    "exists": False,
                    "fate": "rejected" if found and found[1] == FOLDER_REJECTED else "unplaced",
                    "lock": None,
                    "feeds": [],
                    "arrived": [],
                    "added": [],
                }
            )
        self.folders_by_id = {}
        for folder in self.folders:
            self.folders_by_id.setdefault(folder["id"], folder)

    def to_dict(self):
        """The plan as the web client's Rules.plan() gave it, for comparing the two."""
        return {
            "moves": self.moves,
            "ops": self.ops,
            "dead": self.dead,
            "adds": self.adds,
            "icons": self.icons,
            "folders": self.folders,
            "folder_ids": self.folder_ids,
        }


def work_out(proposal, decisions, folders, locks):
    """What applying `proposal` with `decisions` under `locks` does to the stored `folders`, as a Plan,
    by plan.py's own run of it. A run that breaks an invariant would never be saved by an apply, but
    the review still shows what it worked out, so the reader can turn down what breaks it."""
    applier = _Applier(folders, proposal, decisions, locks)
    try:
        applier.run()
    except PlanError as error:
        logging.error(" ---> Reorganize review: the plan broke an invariant: %s" % error)
    return Plan(applier)


class _Move:
    """A move the review shows: its site is one the reader follows, and its folders are known."""

    def __init__(self, entry, title, source_id, destination_id):
        self.id = entry["id"]
        self.entry = entry
        self.feed_id = entry["feed_id"]
        self.title = title
        self.source_id = source_id
        self.destination_id = destination_id
        self.removes_copy = entry.get("removes_copy") is True


class _Card:
    """The card of one folder on By folder, made the first time a row needs it (Review._card_for)."""

    def __init__(self, folder_id, index, icon):
        self.folder_id = folder_id
        self.index = index
        self.icon = icon
        self.ops = []
        self.arriving = []
        self.suggested = []
        self.leaving = []


class Review:
    """Everything the review screen shows of a ready proposal with the reader's decisions.

    `proposal` is the stored proposal with every suggestion, `decisions` its decisions merged
    (decisions.merge_decisions()), `level` the Suggested sites level, `hand_kept` the dead ids the
    reader kept with a control of their own (MReorganizeProposal.hand_kept), `folders` the stored
    tree with only the sites the reader follows, `locks` the locks as the dialog reads them
    (read_locks()), `sites` {feed id: {"title", "active"}} for every subscription, `described` what
    suggested_feeds() in apps/reorganize/views.py says of the suggested sites, and `limits` what
    apps/reorganize/usage.py limits() answers.
    """

    def __init__(self, proposal, decisions, level, hand_kept, folders, locks, sites, described, limits):
        self.proposal = proposal if isinstance(proposal, dict) else {}
        self.decisions = decisions
        self.level = level
        self.hand_kept = set(hand_kept or [])
        self.locks = locks
        self.sites = sites
        self.described = described or {}
        self.limits = limits or {}
        self.all_data = review_data(self.proposal, self.described)
        self.data = review_data(self.proposal, self.described, level)
        self.plan = work_out(self.data, decisions, folders, locks)
        self.folder_ids = self.plan.folder_ids
        self._titles = {}
        # What the review works out once and asks again for every card and filter: each title's sort
        # key, each move's folder and filters, and the sites in each folder.
        self._sort_keys, self._destinations, self._move_filters, self._feed_sets = {}, {}, {}, {}
        # Titles and folders sort in the order of the reader's interface language.
        self._letters = letter_order()
        self._collect_items()
        self._make_cards()

    # Sites and folders

    def title(self, feed_id):
        if feed_id not in self._titles:
            site = self.sites.get(feed_id)
            if site is not None:
                raw = site["title"]
            else:
                raw = (self.described.get(str(feed_id)) or {}).get("feed_title")
            self._titles[feed_id] = site_title(raw)
        return self._titles[feed_id]

    def sort_key(self, text):
        """The sort key of a title or folder name (apps/reorganize/collation.py), worked out once a
        review, since the same titles sort in the lists, the cards and the Final preview."""
        keys = self._sort_keys
        if text not in keys:
            keys[text] = self._letters.key(text)
        return keys[text]

    def place_key(self, place):
        """A sort key for folder paths in reading order: name by name, a folder before those inside it."""
        return tuple(self.sort_key(name) for name in place)

    def knows(self, feed_id):
        """A site the review shows: one the reader follows, or a suggested one."""
        return feed_id in self.sites or isinstance(self.described.get(str(feed_id)), dict)

    def folder(self, folder_id):
        return self.plan.folders_by_id.get(folder_id)

    def folder_name(self, folder):
        """A folder's name after the changes, or None for the top level, which clients name."""
        if folder is None or folder["id"] == TOP_ID:
            return None
        return folder["name_after"]

    def path_of(self, folder_id):
        """The original path a folder id holds for every folder that exists now, or None."""
        if isinstance(folder_id, str) and folder_id.startswith("["):
            path = json.loads(folder_id)
            return path if isinstance(path, list) else None
        return None

    # The items

    def _collect_items(self):
        """The moves, folder changes, dead sites, suggested sites and icons the screen can show. A site
        the reader doesn't follow is left out, except suggested sites the proposal describes."""
        data, plan = self.data, self.plan
        by_title = lambda item: self.sort_key(item.title)

        self.moves, self.moves_by_id = [], {}
        for entry in _dicts(data.get("moves")):
            entry_id = entry.get("id")
            if not isinstance(entry_id, str) or entry_id in self.moves_by_id or entry_id not in plan.moves:
                continue
            feed_id = entry.get("feed_id")
            source_id = self.folder_ids.get(_hashable(entry.get("from")))
            destination_id = self.folder_ids.get(_hashable(entry.get("to")))
            # A move that only takes away a site's extra copy names where the site stays in its "to",
            # so it counts even when that folder is unknown (apps/reorganize/derive.py).
            removes = entry.get("removes_copy") is True
            if feed_id not in self.sites or not source_id or (not destination_id and not removes):
                continue
            move = _Move(entry, self.title(feed_id), source_id, destination_id)
            self.moves.append(move)
            self.moves_by_id[entry_id] = move
        self.moves.sort(key=by_title)

        self.ops, self.ops_by_id = [], {}
        for entry in _dicts(data.get("ops")):
            folder_id = self.folder_ids.get(_hashable(entry.get("folder")))
            entry_id = entry.get("id")
            if folder_id and entry_id in plan.ops and entry_id not in self.ops_by_id:
                op = {"id": entry_id, "entry": entry, "folder_id": folder_id}
                self.ops.append(op)
                self.ops_by_id[entry_id] = op

        self.dead, self.dead_by_id = [], {}
        for entry in _dicts(data.get("dead")):
            entry_id = entry.get("id")
            if (
                entry.get("feed_id") in self.sites
                and entry_id in plan.dead
                and entry_id not in self.dead_by_id
            ):
                dead = {
                    "id": entry_id,
                    "entry": entry,
                    "feed_id": entry["feed_id"],
                    "title": self.title(entry["feed_id"]),
                    "group": "failing" if entry.get("cause") == "failing" else "quiet",
                }
                self.dead.append(dead)
                self.dead_by_id[entry_id] = dead
        self.dead.sort(key=lambda dead: self.sort_key(dead["title"]))
        self.dead_by_feed = {dead["feed_id"]: dead for dead in self.dead}

        # Every suggestion gets its rows whatever the level, and those past it have no state in the
        # plan, so they hide. The folders they name are found the same at every level, since every
        # folder is made before any site is added.
        self.adds, self.adds_by_id = [], {}
        for entry in _dicts(self.all_data.get("adds")):
            entry_id = entry.get("id")
            destination_id = self.folder_ids.get(_hashable(entry.get("to")))
            if not isinstance(entry_id, str) or not destination_id or entry_id in self.adds_by_id:
                continue
            add = {
                "id": entry_id,
                "entry": entry,
                "feed_id": entry.get("feed_id"),
                # Sorted by what the proposal says of the site, as its row shows it.
                "title": site_title((self.described.get(str(entry.get("feed_id"))) or {}).get("feed_title")),
                "destination_id": destination_id,
            }
            self.adds.append(add)
            self.adds_by_id[entry_id] = add
        self.adds.sort(key=lambda add: self.sort_key(add["title"]))

        # A suggestion's rank, its own or its place among its folder's suggestions, counted over every
        # suggestion the proposal holds.
        self.ranks, places = {}, {}
        for entry in _dicts(self.proposal.get("adds")):
            place = _hashable(entry.get("to"))
            places[place] = places.get(place, 0) + 1
            if entry.get("id") not in self.ranks:
                self.ranks[entry.get("id")] = (
                    entry["rank"] if _is_number(entry.get("rank")) else places[place]
                )

        # The icons the proposal gives folders that have none, at most one a folder.
        self.icons, self.icons_by_id, self.icons_by_folder = [], {}, {}
        for entry in _dicts(data.get("icons")):
            folder_id = self.folder_ids.get(_hashable(entry.get("folder")))
            entry_id = entry.get("id")
            if (
                not folder_id
                or entry_id not in plan.icons
                or entry_id in self.icons_by_id
                or folder_id in self.icons_by_folder
            ):
                continue
            icon = {"id": entry_id, "entry": entry, "folder_id": folder_id}
            self.icons.append(icon)
            self.icons_by_id[entry_id] = icon
            self.icons_by_folder[folder_id] = icon

    def _make_cards(self):
        """A card for every folder an item touches, in the order the items first need them: icons,
        folder changes, then each move's arriving row in the folder its site goes to and its leaving
        row in its source, then suggested sites best first. A removal of an extra copy only leaves."""
        self.cards, self.cards_by_folder = [], {}
        for icon in self.icons:
            self._card_for(icon["folder_id"])
        for op in self.ops:
            self._card_for(op["folder_id"]).ops.append(op)
        for move in self.moves:
            if not move.removes_copy:
                self._card_for(self.move_destination_id(move)).arriving.append(move)
            self._card_for(move.source_id).leaving.append(move)
        for add in sorted(self.adds, key=lambda add: _rank_key(self.ranks.get(add["id"]))):
            self._card_for(add["destination_id"]).suggested.append(add)

    def _card_for(self, folder_id):
        if folder_id not in self.cards_by_folder:
            card = _Card(folder_id, len(self.cards), self.icons_by_folder.get(folder_id))
            self.cards.append(card)
            self.cards_by_folder[folder_id] = card
        return self.cards_by_folder[folder_id]

    # A move's state

    def move_decision(self, move):
        return self.decisions["moves"].get(move.id) or {}

    def move_state(self, move):
        return self.plan.moves[move.id]

    def move_destination_id(self, move):
        """The folder id a move's site goes to: the folder the reader chose for it (its decision's
        "to", chosen_folder() in plan.py), or else the one the proposal names. A review's decisions
        never change, so each move's is worked out once."""
        destinations = self._destinations
        if move.id not in destinations:
            chosen = chosen_folder(move.entry, self.move_decision(move))
            folder_id = self.folder_ids.get(chosen) if chosen is not None else None
            destinations[move.id] = folder_id if folder_id and self.folder(folder_id) else move.destination_id
        return destinations[move.id]

    def move_redirected(self, move):
        """Whether the reader chose the folder a move's site goes to, rather than the proposal's."""
        return self.move_destination_id(move) != move.destination_id

    def move_turned_down(self, move):
        """Whether a move is turned down: its site stays where it is, because the reader turned it
        down, its new folder was turned down, or it was left "to decide" with a copy on offer, which
        an earlier version of the web dialog made and which applying leaves where it is. A copy the
        reader made with All moves' Both is not turned down: the site arrives."""
        return self.move_state(move)["outcome"] in ("stay", "ask")

    def move_back_route(self, move):
        """How a turned-down move comes back: as a copy when it was a copy that was turned down, or
        when its source is locked with "keep", from which nothing leaves, so a copy is all it can give
        (_move_outcome() in plan.py makes anything else "ask", which changes nothing); otherwise as
        the move proposed. A stored proposal keeps the "keep" locks it was made with, though the
        dialog no longer offers them."""
        decision = self.move_decision(move)
        keep_locked = (self.folder(move.source_id) or {}).get("lock") == "keep"
        both = keep_locked or (decision.get("arrive") is False and decision.get("leave") is False)
        return "both" if both else "move"

    def move_visible(self, move, filter_name):
        """Whether a move's rows show under a filter (move_filters())."""
        return filter_name in self.move_filters(move)

    def move_filters(self, move):
        """The filters a move's rows show under, in FILTERS order: those its outcome matches, when it
        is offered. Worked out once a move, since every card and filter asks."""
        filters = self._move_filters
        if move.id not in filters:
            source = self.folder(move.source_id)
            destination = self.folder(self.move_destination_id(move))
            state = self.move_state(move)
            # A folder deleted by hand since the proposal was made takes its rows with it.
            shown = source is not None and (destination is not None or move.removes_copy) and state["offered"]
            filters[move.id] = (
                tuple(name for name in FILTERS if _filter_matches(state["outcome"], name)) if shown else ()
            )
        return filters[move.id]

    def merge_governs(self, move):
        """Whether a leaving row goes where its folder's merge row sends every site of the folder, so
        a bulk choice leaves it to that row. Only a merge that is offered counts, since only that row
        shows, and a site the reader sent elsewhere isn't governed by it."""
        if "_merge_destinations" not in self.__dict__:
            # {merging folder id: the ids of the folders its offered merges send its sites to}
            self._merge_destinations = {}
            for op in self.ops:
                if op["entry"].get("type") == "merge" and self.plan.ops[op["id"]]["offered"]:
                    into = self.folder_ids.get(_hashable(op["entry"].get("into")))
                    self._merge_destinations.setdefault(op["folder_id"], set()).add(into)
        return self.move_destination_id(move) in self._merge_destinations.get(move.source_id, ())

    def copy_kept_in(self, move):
        """Where a site whose extra copy is taken away has its other copy with the decisions as they
        stand: the folder the move names when the site is there, which is where it ends up with
        everything approved (apps/reorganize/derive.py), or else the first folder the plan leaves it
        in, as when the move that would have filed its folder copy is turned down, or the folder the
        move names when no folder holds it, as when the site is unsubscribed."""
        named = self.folder(move.destination_id)

        def holds(folder):
            return (
                folder is not None
                and folder["exists"]
                and folder["id"] != move.source_id
                and move.feed_id in self._feed_set(folder)
            )

        if holds(named):
            return named
        return next((folder for folder in self.plan.folders if holds(folder)), named)

    def _feed_set(self, folder):
        sets = self._feed_sets
        if folder["id"] not in sets:
            sets[folder["id"]] = set(folder["feeds"])
        return sets[folder["id"]]

    def move_reason(self, move):
        """(the model's reason, the merging folder's id): the model's reason for the move, or for a
        move a merge made, which comes without one, the folder it merges with. Neither for a move
        the reader sent elsewhere, since the reason argues for the proposal's own folder."""
        if self.move_redirected(move):
            return None, None
        reason = move.entry.get("reason")
        if isinstance(reason, str) and reason:
            return reason, None
        for op in self.ops:
            if op["entry"].get("type") == "merge" and op["entry"].get("folder") == move.entry.get("from"):
                return None, move.source_id
        return None, None

    # Dead sites, suggestions and icons

    def dead_fate(self, feed_id):
        """What applying does to a dead site: "mute" or "unsubscribe", or None when it is kept, isn't
        on offer, or isn't a dead site."""
        dead = self.dead_by_feed.get(feed_id)
        state = dead and self.plan.dead[dead["id"]]
        if not state or not state["offered"]:
            return None
        return state["action"] if state["action"] in ("mute", "unsubscribe") else None

    def dead_kept_by_hand(self, dead):
        """Whether a dead site set to keep was kept on its own rather than with its group's Keep:
        kept with a control of its own (hand_kept), or kept while another site of its group isn't.
        Decisions can't tell a group set to Keep site by site from one set with the switch, so a group
        all set to keep reads as the switch's, unless a site of it was kept on its own."""
        if self.plan.dead[dead["id"]]["action"] != "keep":
            return False
        if dead["id"] in self.hand_kept:
            return True
        return dead["group"] in self._groups_not_all_kept()

    def _groups_not_all_kept(self):
        if "_not_all_kept" not in self.__dict__:
            self._not_all_kept = {
                dead["group"]
                for dead in self.dead
                if self.plan.dead[dead["id"]]["offered"] and self.plan.dead[dead["id"]]["action"] != "keep"
            }
        return self._not_all_kept

    def dead_restore_action(self, dead):
        """What a dead site kept by hand goes back to: the choice every other site of its group has,
        when they agree on one that isn't Keep, or else its own suggestion."""
        others = set()
        for other in self.dead:
            state = self.plan.dead[other["id"]]
            if other is not dead and other["group"] == dead["group"] and state["offered"] and state["action"]:
                others.add(state["action"])
        if len(others) == 1 and "keep" not in others:
            return others.pop()
        return dead["entry"].get("suggest")

    def add_flags(self, add):
        """(rejected, blocked, state) of a suggestion: turned down, or one that can't be added, whose
        state the plan has only while it is in play at the level."""
        state = self.plan.adds.get(add["id"])
        if state is None:
            return False, False, None
        rejected = state["approved"] is False
        blocked = not rejected and (state["approved"] is None or bool(state["reason"]))
        return rejected, blocked, state

    def add_visible(self, add, filter_name):
        rejected, _, state = self.add_flags(add)
        if state is None or self.folder(add["destination_id"]) is None or not state["offered"]:
            return False
        return filter_name in ("all", "suggested") or (filter_name == "no" and rejected)

    def icon_state(self, folder_id):
        """What becomes of the new icon the proposal gives a folder: "new" when applying gives it,
        "skipped" when the reader turned it down while the folder is there to take it, or None when
        the folder has none on offer, or won't be there or open to take one."""
        icon = self.icons_by_folder.get(folder_id)
        state = icon and self.plan.icons.get(icon["id"])
        if not state or not state["offered"]:
            return None
        if state["happens"]:
            return "new"
        folder = self.folder(folder_id)
        if state["approved"] is False and folder and folder["exists"] and not folder["lock"]:
            return "skipped"
        return None

    # Cards and bulk choices

    def card_counts(self, card, filter_name):
        """How many rows of each section of a card show under a filter, and the op lines."""
        return {
            "arriving": sum(1 for move in card.arriving if self.move_visible(move, filter_name)),
            "leaving": sum(1 for move in card.leaving if self.move_visible(move, filter_name)),
            "suggested": sum(1 for add in card.suggested if self.add_visible(add, filter_name)),
            "ops": sum(1 for op in card.ops if self.plan.ops[op["id"]]["offered"]),
            "rejected_ops": sum(
                1
                for op in card.ops
                if self.plan.ops[op["id"]]["offered"] and not self.plan.ops[op["id"]]["approved"]
            ),
        }

    def card_visible(self, card, filter_name, counts=None):
        """Whether a card shows: under Everything when it has rows, folder changes, a lock or a new
        icon, and under another filter when it has rows the filter shows, or under Rejected a folder
        change or icon turned down."""
        folder = self.folder(card.folder_id)
        if folder is None:
            return False
        counts = counts or self.card_counts(card, filter_name)
        has_rows = counts["arriving"] or counts["leaving"] or counts["suggested"]
        icon = self.icon_state(card.folder_id) if card.icon else None
        if filter_name == "all":
            return bool(has_rows or counts["ops"] or folder["lock"] or icon)
        return bool(has_rows or (filter_name == "no" and (counts["rejected_ops"] or icon == "skipped")))

    def bulk_rows(self, card, section, filter_name):
        """The rows of a card's section a bulk choice covers: those the filter shows, leaving out
        suggestions that can't be decided and leaving rows the folder's own merge row governs
        (merge_governs()), since rejecting the merge keeps them."""
        if section == "suggested":
            rows = []
            for add in card.suggested:
                rejected, blocked, _ = self.add_flags(add)
                if self.add_visible(add, filter_name) and (rejected or not blocked):
                    rows.append(add)
            return rows
        if section == "arriving":
            return [move for move in card.arriving if self.move_visible(move, filter_name)]
        return [
            move
            for move in card.leaving
            if self.move_visible(move, filter_name) and not self.merge_governs(move)
        ]

    def section_bulk(self, card, section, filter_name):
        """(codes, count): the bulk choices for a card's section that would change something, and how
        many rows they cover. Bringing back changes only a turned-down row, turning down any other, so
        a section shows one choice until the reader turns something down, and none with one row."""
        rows = self.bulk_rows(card, section, filter_name)
        if len(rows) < 2:
            return [], len(rows)
        if section == "suggested":
            flags = [self.add_flags(add) for add in rows]
            codes = []
            if any(rejected for rejected, _, _ in flags):
                codes.append("add_all")
            if any(not rejected and not blocked for rejected, blocked, _ in flags):
                codes.append("skip_all")
            return codes, len(rows)
        if section == "leaving" and (self.folder(card.folder_id) or {}).get("lock") == "keep":
            # A folder locked to keep its sites offers them elsewhere as copies.
            declinable = any(self.move_decision(move).get("arrive") is not False for move in rows)
            return (["decline"] if declinable else []), len(rows)
        turned_down = [self.move_turned_down(move) for move in rows]
        approve, reject = ("accept", "reject") if section == "arriving" else ("let_go", "keep")
        codes = []
        if any(turned_down):
            codes.append(approve)
        if not all(turned_down):
            codes.append(reject)
        return codes, len(rows)

    # Counts

    def tally(self):
        """What the decisions add up to, counting only what will happen: approved, rejected, and still
        to decide, which is copies on offer, with each kind of change counted. A dead site always
        starts with its suggestion and a suggested site approved, so neither is ever to decide."""
        if "_tally" in self.__dict__:
            return self._tally
        plan = self.plan
        tally = dict.fromkeys(
            (
                "approved",
                "rejected",
                "open",
                "two_folders",
                "moved",
                "copied",
                "folders",
                "muted",
                "unsubscribed",
                "added",
                "suggested",
                "icons",
                "created",
                "renamed",
                "nested",
                "merged",
                "removed",
            ),
            0,
        )
        for move in self.moves:
            state = plan.moves[move.id]
            if not state["offered"]:
                continue
            if state["outcome"] == "move" and state["happens"]:
                tally["approved"] += 1
                tally["moved"] += 1
            elif state["outcome"] == "both":
                tally["two_folders"] += 1
                if state["happens"]:
                    tally["approved"] += 1
                    tally["copied"] += 1
            elif state["outcome"] == "ask":
                tally["open"] += 1
                tally["two_folders"] += 1
            elif state["outcome"] == "stay":
                tally["rejected"] += 1
        kinds = {
            "create": "created",
            "rename": "renamed",
            "nest": "nested",
            "merge": "merged",
            "remove": "removed",
        }
        for op in self.ops:
            state = plan.ops[op["id"]]
            if not state["offered"]:
                continue
            if not state["approved"]:
                tally["rejected"] += 1
            elif state["happens"]:
                tally["approved"] += 1
                tally["folders"] += 1
                if op["entry"].get("type") in kinds:
                    tally[kinds[op["entry"]["type"]]] += 1
        for dead in self.dead:
            state = plan.dead[dead["id"]]
            if not state["offered"]:
                continue
            if state["action"] == "keep":
                tally["rejected"] += 1
            elif state["action"] == "mute":
                tally["approved"] += 1
                tally["muted"] += 1
            elif state["action"] == "unsubscribe":
                tally["approved"] += 1
                tally["unsubscribed"] += 1
        # A suggested site counts as approved once it will be added, and as rejected when turned
        # down; one that can't be added is neither. `suggested` is every one on offer.
        for add in self.adds:
            state = plan.adds.get(add["id"])
            if not state or not state["offered"]:
                continue
            tally["suggested"] += 1
            if state["approved"] is False:
                tally["rejected"] += 1
            elif state["happens"]:
                tally["approved"] += 1
                tally["added"] += 1
        # A new icon counts as approved once applying gives it, and as rejected when turned down while
        # its folder is there to take it (icon_state()).
        for icon in self.icons:
            state = self.icon_state(icon["folder_id"])
            if state == "new":
                tally["approved"] += 1
                tally["icons"] += 1
            elif state == "skipped":
                tally["rejected"] += 1
        self._tally = tally
        return tally

    def suggest_room(self):
        """How many more sites the reader's plan has room for once this apply has run, or None for no
        limit: the room there is now (sites_left in apps/reorganize/usage.py), and one more for each
        site that is still active and that the apply mutes or unsubscribes from, which is how
        apps/reorganize/apply.py counts it. None too for a reader who can't apply: the plan that lets
        them apply has a limit of its own, so their current one is beside the point."""
        room = self.limits.get("sites_left") if self.limits.get("can_apply") else None
        if not _is_number(room):
            return None
        for dead in self.dead:
            state = self.plan.dead[dead["id"]]
            site = self.sites.get(dead["feed_id"]) or {}
            if (
                state["offered"]
                and state["action"] in ("mute", "unsubscribe")
                and site.get("active") is not False
            ):
                room += 1
        return room

    # Choosing a folder

    def can_choose(self):
        """folder_choices() in plan.py for the decisions as they stand: whether a move can be sent to
        a folder key."""
        if "_can_choose" not in self.__dict__:
            self._can_choose = folder_choices(self.data, self.decisions, self.locks)
        return self._can_choose

    def folder_chooser_options(self, move):
        """The folders a move's site can be sent to, as the reader will have them once the proposal
        is applied: the top level, every existing and new folder in the proposal's folder map that
        the plan would accept (folder_choices() in plan.py), plus the folder the site is in now, where
        choosing it keeps the site. A folder that won't be there after the apply isn't offered, except
        a new folder left out only for being empty, which the site would fill. Each is {key,
        folder_id, here}, in place order."""
        can_choose = self.can_choose()
        options, seen = [], set()
        for key in [ROOT_KEY] + list(_as_dict(self.data.get("folders"))):
            folder = self.folder(self.folder_ids.get(key))
            if folder is None or folder["id"] in seen:
                continue
            here = folder["id"] == move.source_id
            if not here and not can_choose(move.entry, key):
                continue
            if (
                not here
                and not folder["exists"]
                and not (folder["is_new"] and self.new_folder_empty_only(key))
            ):
                continue
            seen.add(folder["id"])
            options.append({"key": key, "folder_id": folder["id"], "here": here, "place": folder["place"]})
        options.sort(key=lambda option: self.place_key(option["place"]))
        return options

    def new_folder_empty_only(self, key):
        """Whether a new folder is left out only because nothing would be in it (its create's reason)."""
        for op in self.ops:
            if op["entry"].get("type") == "create" and op["entry"].get("folder") == key:
                state = self.plan.ops[op["id"]]
                return bool(state["approved"] and state["reason"] == EMPTY)
        return False

    def chooser(self):
        """The folder chooser's options for every move at once, in place order: each folder some move
        can be sent to ("choosable"), and each folder some move's site is in now that isn't one, which
        that move's chooser shows to keep the site where it is. A client shows a move the options that
        are choosable or are its source. `depth` and `name` place an option under the nearest
        choosable folder around it, named by the rest of its path when the folders between aren't
        offered, so no row seems to be inside a folder it isn't in."""
        any_move = {"from": None}
        can_choose = self.can_choose()
        sources = {
            move.source_id
            for move in self.moves
            if not move.removes_copy and self.move_state(move)["offered"]
        }
        options, by_folder = [], {}
        for key in [ROOT_KEY] + list(_as_dict(self.data.get("folders"))):
            folder = self.folder(self.folder_ids.get(key))
            if folder is None:
                continue
            choosable = can_choose(any_move, key) and (
                folder["exists"] or (folder["is_new"] and self.new_folder_empty_only(key))
            )
            option = by_folder.get(folder["id"])
            if option is not None:
                # A later key that names the same folder and can be chosen is the one choosing sends.
                if choosable and not option["choosable"]:
                    option.update(key=key, choosable=True)
                continue
            if not choosable and folder["id"] not in sources:
                continue
            option = {
                "key": key,
                "folder_id": folder["id"],
                "is_new": folder["is_new"],
                "choosable": choosable,
            }
            option["place"] = folder["place"]
            options.append(option)
            by_folder[folder["id"]] = option
        options.sort(key=lambda option: self.place_key(option["place"]))

        offered = {}
        for option in options:
            place = option.pop("place")
            around = None
            for length in range(len(place) - 1, 0, -1):
                around = offered.get(tuple(place[:length]))
                if around is not None:
                    break
            start = len(around["place"]) if around else 0
            option["depth"] = around["depth"] + 1 if around else 0
            if not place:
                option["name"] = ""
            elif len(place) - start > 1:
                option["name"] = PATH_JOINER.join(place[start:])
            else:
                option["name"] = place[-1]
            if option["choosable"]:
                offered[tuple(place)] = {"place": place, "depth": option["depth"]}
        return options

    # The review as data

    def to_json(self, preview=False):
        """The review as apps/reorganize/views.py sends it, the "review" of a ready proposal's summary.
        The Final preview, which names every site the reader follows, is worked out and sent only
        with `preview`, which a client asks for while it shows that view."""
        self.feed_ids_named = set()
        moves = [self._move_json(move) for move in self.moves]
        ops = [self._op_json(op) for op in self.ops]
        dead = [self._dead_json(dead) for dead in self.dead]
        adds = [self._add_json(add) for add in self.adds]
        cards = [self._card_json(card) for card in sorted(self.cards, key=self._card_place)]
        final_preview = self._preview_json() if preview else None
        tally = self.tally()
        data = {
            "level": self.level,
            "titles": {str(feed_id): self.title(feed_id) for feed_id in sorted(self.feed_ids_named)},
            "folders": {folder["id"]: self._folder_json(folder) for folder in self.plan.folders},
            "moves": moves,
            "ops": ops,
            "dead": dead,
            "adds": adds,
            "cards": cards,
            "unchanged": self._unchanged(),
            "tally": tally,
            "dead_groups": self._dead_groups(),
            "suggest": self._suggest_json(tally),
            "outline": self._outline(),
            "chooser": self.chooser(),
            "can_apply": bool(self.limits.get("can_apply")),
        }
        if preview:
            data["preview"] = final_preview
        return data

    def _card_place(self, card):
        folder = self.folder(card.folder_id)
        return self.place_key(folder["place"] if folder else [])

    def _folder_json(self, folder):
        path = self.path_of(folder["id"])
        icon = self.icons_by_folder.get(folder["id"])
        place = folder["place"]
        return {
            "id": folder["id"],
            "key": folder["key"],
            "is_new": folder["is_new"],
            "name": "" if folder["id"] == TOP_ID else folder["name_after"],
            "name_before": folder["name_before"],
            "parent_name": place[-2] if len(place) > 1 else "",
            "place": place,
            "before": folder["before"],
            "after": folder["after"],
            "arrivals": folder["arrivals"],
            "added": len(folder["added"]),
            "departures": folder["before"] + folder["arrivals"] + len(folder["added"]) - folder["after"],
            "exists": folder["exists"],
            "fate": folder["fate"],
            "lock": folder["lock"],
            "own_lock": own_lock(path, self.locks) if path else False,
            "icon": (
                {
                    "id": icon["id"],
                    "set": icon["entry"].get("set"),
                    "icon": icon["entry"].get("icon"),
                    "color": icon["entry"].get("color"),
                    "state": self.icon_state(folder["id"]),
                }
                if icon
                else None
            ),
        }

    def _move_json(self, move):
        self.feed_ids_named.add(move.feed_id)
        state = self.move_state(move)
        decision = self.move_decision(move)
        source = self.folder(move.source_id) or {}
        destination_id = self.move_destination_id(move)
        destination = self.folder(destination_id)
        redirected = self.move_redirected(move)
        turned_down = self.move_turned_down(move)
        locked_source = source.get("lock") == "keep"
        outcome = state["outcome"]
        chosen_pill = {"code": "chosen"} if redirected else None
        reason, merge_from = self.move_reason(move)
        kept_in = self.copy_kept_in(move) if move.removes_copy else None
        dead = self.dead_by_feed.get(move.feed_id)

        in_side = None
        if not move.removes_copy:
            in_side = {
                "label": "copy_from" if locked_source or decision.get("leave") is False else "from",
                "folder_id": move.source_id,
                "jump": True,
                "folder_locked": bool(source.get("lock")),
                "chooser": False,
                "pill": {"code": "both"} if outcome == "both" else chosen_pill,
                "choices": True,
                "pressed": turned_down,
                "declined": turned_down,
            }
        # Every leaving row names where its site goes, and opens the folder chooser, unless it only
        # removes an extra copy: nothing arrives, so its pill says where the site stays.
        choices = True
        if move.removes_copy:
            pill = {"code": "also_in", "folder_id": kept_in["id"]} if kept_in else None
        elif locked_source:
            choices = False
            if outcome == "both":
                pill = {"code": "also_in", "folder_id": destination_id}
            elif outcome == "ask":
                pill = {"code": "copy_undecided"}
            else:
                pill = {"code": "no_copy"}
        else:
            pill = {"code": "both"} if outcome == "both" else None
        out_side = {
            "label": "copy_offered_to" if locked_source else "to",
            "folder_id": destination_id,
            "jump": not move.removes_copy,
            "folder_locked": bool(destination and destination["lock"]),
            "chooser": not move.removes_copy,
            "pill": pill or chosen_pill,
            "choices": choices,
            "pressed": turned_down,
            "declined": turned_down and choices,
        }
        stale = None
        if dead is not None:
            since = dead["entry"].get("since")
            stale = {"since": since if isinstance(since, str) and MONTH_PATTERN.match(since) else None}
        return {
            "id": move.id,
            "feed_id": move.feed_id,
            "source_id": move.source_id,
            "proposed_id": move.destination_id,
            "destination_id": destination_id,
            "redirected": redirected,
            "removes_copy": move.removes_copy,
            "outcome": outcome,
            "offered": state["offered"],
            "happens": state["happens"],
            "turned_down": turned_down,
            "filters": list(self.move_filters(move)),
            "reason": reason,
            "merge_from": merge_from,
            "kept_in": kept_in["id"] if kept_in else None,
            "merge_governs": self.merge_governs(move),
            "fate": self.dead_fate(move.feed_id),
            "stale": stale,
            "in": in_side,
            "out": out_side,
            "route": {
                "buttons": ["move", "stay"] if move.removes_copy else ["move", "both", "stay"],
                "pressed": outcome,
                "move_disabled": locked_source,
            },
        }

    def _op_json(self, op):
        entry = op["entry"]
        state = self.plan.ops[op["id"]]
        folder = self.folder(op["folder_id"])
        reason = entry.get("reason")
        return {
            "id": op["id"],
            "type": entry.get("type"),
            "folder_id": op["folder_id"],
            "approved": state["approved"],
            "offered": state["offered"],
            "happens": state["happens"],
            # An op line shows whenever its card does.
            "filters": list(FILTERS) if state["offered"] else [],
            "reason": reason if isinstance(reason, str) and reason else None,
            "detail": self._op_detail(entry, folder),
            "blocked": self._op_blocked(state, folder)
            if state["approved"] and not state["happens"]
            else None,
        }

    def _op_detail(self, entry, folder):
        """What an op line says besides its kind: where a new folder is made, a rename's names, where
        a folder is nested or merged."""
        op_type = entry.get("type")
        if op_type == "create":
            new_folder = _as_dict(_as_dict(self.data.get("folders")).get(_hashable(entry.get("folder"))))
            parent = new_folder.get("parent")
            if parent and parent != ROOT_KEY:
                return {"code": "inside", "folder_id": self.folder_ids.get(_hashable(parent))}
            return None
        if op_type == "rename":
            name = entry.get("name")
            return {
                "code": "rename",
                "old": (folder or {}).get("name_before") or "",
                "new": name if isinstance(name, str) else "",
            }
        if op_type == "nest":
            return {"code": "nest", "folder_id": self.folder_ids.get(_hashable(entry.get("parent")))}
        if op_type == "merge":
            return {"code": "merge", "folder_id": self.folder_ids.get(_hashable(entry.get("into")))}
        return None

    def _op_blocked(self, state, folder):
        """Why an approved folder change will not happen with the reader's other choices. A folder
        that stays with no sites of its own stays for a folder inside it (count 0)."""
        reason = state["reason"]
        if reason == "not_empty":
            return {"code": "not_empty", "count": folder["after"] if folder else 0}
        if reason in (EMPTY, "name_taken", "folder_rejected"):
            return {"code": reason}
        if not reason:
            return None
        return {"code": "other"}

    def _dead_json(self, dead):
        self.feed_ids_named.add(dead["feed_id"])
        state = self.plan.dead[dead["id"]]
        since = dead["entry"].get("since")
        filters = [
            name
            for name in FILTERS
            if state["offered"] and (name == "all" or (name == "no" and state["action"] == "keep"))
        ]
        return {
            "id": dead["id"],
            "feed_id": dead["feed_id"],
            "group": dead["group"],
            "suggest": dead["entry"].get("suggest"),
            "action": state["action"],
            "offered": state["offered"],
            "since": since if isinstance(since, str) and MONTH_PATTERN.match(since) else None,
            "filters": filters,
            "suggested_choice": state["action"] == dead["entry"].get("suggest"),
            "kept_by_hand": self.dead_kept_by_hand(dead),
        }

    def _add_json(self, add):
        self.feed_ids_named.add(add["feed_id"])
        rejected, blocked, state = self.add_flags(add)
        reason = add["entry"].get("reason")
        block = None
        if state is not None and blocked:
            # A suggestion with no reason of its own can't be added because its new folder was
            # turned down.
            block = {"code": state["reason"] or FOLDER_REJECTED}
        return {
            "id": add["id"],
            "feed_id": add["feed_id"],
            "destination_id": add["destination_id"],
            "rank": self.ranks.get(add["id"]),
            "in_play": state is not None,
            "approved": state["approved"] if state else None,
            "offered": bool(state and state["offered"]),
            "happens": bool(state and state["happens"]),
            "filters": [name for name in FILTERS if self.add_visible(add, name)],
            "reason": reason if isinstance(reason, str) and reason else None,
            "rejected": rejected,
            "blocked": block,
            "can_approve": rejected,
            "can_reject": state is not None and not rejected and not blocked,
        }

    def _card_json(self, card):
        folder = self.folder(card.folder_id) or {}
        counts_by_filter = {name: self.card_counts(card, name) for name in FILTERS}
        everything = counts_by_filter["all"]
        has_rows = everything["arriving"] or everything["leaving"] or everything["suggested"]
        leaving_feeds = {move.feed_id for move in card.leaving if self.move_state(move)["offered"]}
        other_sites = folder.get("before", 0) - len(leaving_feeds)
        note = None
        if folder.get("lock") == "skip":
            note = {"code": "skip_locked"}
        elif folder.get("lock") == "keep":
            note = {"code": "keep_locked"}
        elif other_sites > 0:
            note = {"code": "others" if has_rows else "none_changed", "count": other_sites}

        bulk_by_filter = {}
        for name in FILTERS:
            bulk, bulk_counts = {}, {}
            for section in ("arriving", "suggested", "leaving"):
                bulk[section], bulk_counts[section] = self.section_bulk(card, section, name)
            bulk_by_filter[name] = {"bulk": bulk, "bulk_counts": bulk_counts}

        path = self.path_of(card.folder_id)
        lock_tool, locked = None, False
        if path:
            if lock_for(path[:-1], self.locks):
                lock_tool = "with_parent"
            else:
                lock_tool = "toggle"
                locked = own_lock(path, self.locks)
        return {
            "folder_id": card.folder_id,
            "filters": [name for name in FILTERS if self.card_visible(card, name, counts_by_filter[name])],
            "count": {"before": folder.get("before", 0), "after": folder.get("after", 0)},
            "gone": bool(folder.get("fate")) and folder.get("fate") != "unplaced",
            "note": note,
            "ops": [op["id"] for op in card.ops],
            "arriving": [move.id for move in card.arriving],
            "suggested": [add["id"] for add in card.suggested],
            "leaving": [move.id for move in card.leaving],
            "leaving_mode": "copies" if folder.get("lock") == "keep" else "leaving",
            "bulk_by_filter": bulk_by_filter,
            "lock_tool": lock_tool,
            "locked": locked,
        }

    def _unchanged(self):
        """The folders no card shows under Everything, which By folder lists once at the end."""
        shown = {card.folder_id for card in self.cards if self.card_visible(card, "all")}
        folders = [
            folder
            for folder in self.plan.folders
            if not folder["is_new"]
            and folder["exists"]
            and folder["id"] not in shown
            and (folder["id"] != TOP_ID or folder["before"])
        ]
        folders.sort(key=lambda folder: self.place_key(folder["place"]))
        return [folder["id"] for folder in folders]

    def _dead_groups(self):
        """Each group of dead sites the review offers, whatever the filter: how many there are, how
        they split, and the action they all have, if they agree. A group with no sites is left out."""
        groups = []
        for group in DEAD_GROUPS:
            counts = dict.fromkeys(DEAD_ACTIONS, 0)
            total = 0
            for dead in self.dead:
                state = self.plan.dead[dead["id"]]
                if dead["group"] != group or not state["offered"]:
                    continue
                total += 1
                if state["action"] in counts:
                    counts[state["action"]] += 1
            if not total:
                continue
            used = [action for action in DEAD_ACTIONS if counts[action]]
            pressed = used[0] if len(used) == 1 and counts[used[0]] == total else None
            groups.append({"group": group, "total": total, "counts": counts, "pressed": pressed})
        return groups

    def _suggest_json(self, tally):
        """The Suggested sites module, from the suggestions in play at the level, whatever the filter:
        how many are set to be added and skipped, the level, and, when the reader's plan can't take
        every site set to be added, how many it has room for. A suggestion that can't be added counts
        only once the reader has turned it down."""
        counts = {"add": 0, "skip": 0}
        for add in self.adds:
            state = self.plan.adds.get(add["id"])
            decidable = (
                state
                and state["offered"]
                and (state["approved"] is False or (state["approved"] is True and not state["reason"]))
            )
            if decidable:
                counts["skip" if state["approved"] is False else "add"] += 1
        suggest = {
            "shown": bool(self.adds),
            "total": counts["add"] + counts["skip"],
            "counts": counts,
            "level": self.level,
            "room": self.suggest_room(),
            "adding": tally["added"],
        }
        if self.limits.get("team_name") and suggest["room"] is not None:
            # review.py: on a team the room is the team's, one number about the whole team that the
            # limits already carry as sites_left, and which every site a teammate follows on their own
            # changes. So the review sends only what this apply frees of it, and the client adds the two
            # (team_room in media/js/newsblur/reader/reader_organizer_ai.js), which keeps the review the
            # same whatever teammates follow.
            suggest["frees"] = suggest["room"] - self.limits["sites_left"]
            suggest["room"] = None
        return suggest

    def _outline(self):
        """The folders as they will be, in reading order, with what arrives in and leaves each one. A
        suggested site added to a folder arrives in it like a moved one, and a folder that goes is
        listed where it was."""
        folders = [
            folder
            for folder in self.plan.folders
            if folder["exists"] or folder["fate"] in ("merged", "removed")
        ]
        folders.sort(key=lambda folder: self.place_key(folder["place"]))
        rows = []
        for folder in folders:
            arrivals = folder["arrivals"] + len(folder["added"])
            rows.append(
                {
                    "folder_id": folder["id"],
                    "depth": max(0, len(folder["place"]) - 1),
                    "arrivals": arrivals,
                    "departures": folder["before"] + arrivals - folder["after"],
                    "after": folder["after"],
                    "gone": not folder["exists"],
                    "locked": bool(folder["lock"]),
                }
            )
        return rows

    def _preview_json(self):
        """The Final preview: every folder and site as applying would leave them, nested as they will
        be, each site with where it arrived from and what marks it, and the counts of what leaves the
        tree. The top level's own sites come first, under a node of their own.

        A site that is part of a change carries `change`, {kind, id}, the change its ✗ turns down
        (the intent "preview_change"); a copy kept for a site leaving more than one place carries kind
        "moves" with every removal's id, comma separated. One whose change the reader turned down
        shows where it stays, the way Apply leaves it, with `declined` saying what was turned down, so
        its pressed ✗ brings the change back: a move's site in the folder it stays in, a suggested
        site in the folder it would have joined, a muted site unmuted, and an extra copy still in the
        folder it was to leave."""
        plan = self.plan
        # Where a site that arrives in a folder comes from, by the moves that happen; where one whose
        # move was turned down stays; and which folder keeps a site whose extra copy goes.
        sources, declined_moves, removals = {}, {}, {}
        for move in self.moves:
            state = plan.moves[move.id]
            if not state["offered"]:
                continue
            stay_key = (move.source_id, move.feed_id)
            turned_down = (
                not state["happens"] and self.move_turned_down(move) and stay_key not in declined_moves
            )
            if move.removes_copy:
                # A site can leave more than one place for the same folder, as the top level and a
                # folder the design drops, so each copy it keeps gathers every removal that names it.
                kept_in = self.copy_kept_in(move) if state["happens"] else None
                if kept_in:
                    removals.setdefault((kept_in["id"], move.feed_id), []).append(
                        {"change": move.id, "folder": self.folder_name(self.folder(move.source_id))}
                    )
                elif turned_down:
                    declined_moves[stay_key] = {"kind": "move", "id": move.id}
                continue
            key = (self.move_destination_id(move), move.feed_id)
            if state["happens"] and state["outcome"] in ("move", "both"):
                sources.setdefault(
                    key, {"from": move.source_id, "copy": state["outcome"] == "both", "change": move.id}
                )
                continue
            if turned_down:
                declined_moves[stay_key] = {"kind": "move", "id": move.id}
        # Muted sites, and the dead sites the reader kept one by one (dead_kept_by_hand()). A site kept
        # with its group's Keep reads as the ordinary site it stays.
        muted, kept_by_hand = {}, {}
        for dead in self.dead:
            state = plan.dead[dead["id"]]
            if not state["offered"]:
                continue
            if state["action"] == "mute":
                muted[dead["feed_id"]] = dead["id"]
            if self.dead_kept_by_hand(dead):
                kept_by_hand[dead["feed_id"]] = dead["id"]
        # Suggested sites added to each folder, and those turned down, by the folder they would join.
        added_ids, declined_adds = {}, {}
        for add in self.adds:
            state = plan.adds.get(add["id"])
            if not state or not state["offered"]:
                continue
            if state["happens"]:
                added_ids[(add["destination_id"], add["feed_id"])] = add["id"]
            elif state["approved"] is False:
                declined_adds.setdefault(add["destination_id"], []).append(add)

        folders = [folder for folder in plan.folders if folder["exists"]]
        folders.sort(key=lambda folder: self.place_key(folder["place"]))
        roots, by_place = [], {}
        for folder in folders:
            arrived = set(folder["arrived"])
            added = set(folder["added"])
            sites = []
            for feed_id in folder["feeds"]:
                if not self.knows(feed_id):
                    continue
                key = (folder["id"], feed_id)
                source = sources.get(key) if feed_id in arrived else None
                site = {
                    "feed_id": feed_id,
                    "from": source["from"] if source else None,
                    "copy": bool(source and source["copy"]),
                    "muted": feed_id in muted,
                    "suggested": feed_id in added,
                    "off": None,
                    "declined": None,
                    "change": None,
                }
                # The change a site's ✗ turns down: the one that brings it here, or else the one
                # that marks it. A site with nothing that happens to it may show one turned down.
                if source:
                    site["change"] = {"kind": "move", "id": source["change"]}
                elif feed_id in added and key in added_ids:
                    site["change"] = {"kind": "add", "id": added_ids[key]}
                elif site["muted"]:
                    site["change"] = {"kind": "dead", "id": muted[feed_id]}
                elif key in removals:
                    # Every place the site leaves, under one ✗ that turns them all down; each then
                    # stays, pressed, where it is.
                    leaving = removals[key]
                    if len(leaving) == 1:
                        site["change"] = {"kind": "move", "id": leaving[0]["change"]}
                    else:
                        site["change"] = {"kind": "moves", "id": ",".join(item["change"] for item in leaving)}
                    site["off"] = [item["folder"] for item in leaving]
                elif (folder["id"], feed_id) in declined_moves:
                    site["change"] = declined_moves[(folder["id"], feed_id)]
                    site["declined"] = "move"
                elif feed_id in kept_by_hand:
                    site["change"] = {"kind": "dead", "id": kept_by_hand[feed_id]}
                    site["declined"] = "dead"
                sites.append(site)
            in_folder = self._feed_set(folder)
            for add in declined_adds.get(folder["id"], []):
                if add["feed_id"] in in_folder:
                    continue
                sites.append(
                    {
                        "feed_id": add["feed_id"],
                        "from": None,
                        "copy": False,
                        "muted": False,
                        "suggested": False,
                        "off": None,
                        "declined": "add",
                        "change": {"kind": "add", "id": add["id"]},
                    }
                )
            sites.sort(key=lambda site: self.sort_key(self.title(site["feed_id"])))
            self.feed_ids_named.update(site["feed_id"] for site in sites)
            path = self.path_of(folder["id"])
            icon = self.icon_state(folder["id"])
            lock = None
            if folder["lock"]:
                lock = "own" if path and own_lock(path, self.locks) else "inherited"
            renamed_from = None
            if (
                not folder["is_new"]
                and folder["name_before"]
                and folder["name_before"] != folder["name_after"]
            ):
                renamed_from = folder["name_before"]
            node = {
                "id": folder["id"],
                "name": "" if folder["id"] == TOP_ID else folder["name_after"],
                "is_new": folder["is_new"],
                "icon": icon,
                "icon_id": self.icons_by_folder[folder["id"]]["id"] if icon else None,
                "renamed_from": renamed_from,
                "lock": lock,
                "count": folder["after"],
                "sites": sites,
                "children": [],
            }
            place = folder["place"]
            if not place:
                if sites:
                    roots.append(node)
                continue
            by_place[tuple(place)] = node
            parent = by_place.get(tuple(place[:-1]))
            (parent["children"] if parent else roots).append(node)

        tally = self.tally()
        return {
            "folders": roots,
            "foot": {
                "unsubscribed": tally["unsubscribed"],
                "merged": tally["merged"],
                "removed": tally["removed"],
            },
        }


def _filter_matches(outcome, filter_name):
    """Whether a move with `outcome` shows under a filter: To decide shows copies still on offer,
    Rejected moves turned down, In two folders copies made or on offer, and Suggested no move."""
    if filter_name == "open":
        return outcome == "ask"
    if filter_name == "no":
        return outcome == "stay"
    if filter_name == "both":
        return outcome in ("both", "ask")
    if filter_name == "suggested":
        return False
    return True


def _rank_key(rank):
    return rank if _is_number(rank) else float("inf")


def _dicts(value):
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _hashable(value):
    """`value` when it can key a dict, as a folder key from a proposal always can, else None."""
    return value if isinstance(value, (str, int)) and not isinstance(value, bool) else None


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _as_dict(value):
    return value if isinstance(value, dict) else {}


# The setup screen


def setup(folders, locks):
    """What the setup screen shows of the reader's folders before a proposal is made: every folder,
    alphabetical, each followed by the folders inside it, as {path, name, depth, sites (the sites
    directly in it), lock ("own" for a folder locked itself, "inherited" for one inside a locked
    folder, else None)}; `sites_sent`, the sites the AI is sent, which apps/reorganize/derive.py counts
    as every site with a place outside the locked folders; and `total_sites`, every site with a place.
    `folders` is the stored tree with only the sites the reader follows, and `locks` the locks as the
    dialog reads them (read_locks())."""
    rows = []
    sent, every = set(), set()
    letters = letter_order()

    def walk(items, path):
        subfolders = []
        for item in items:
            if is_feed_id(item):
                every.add(item)
                if lock_for(path, locks) != "skip":
                    sent.add(item)
            elif isinstance(item, dict):
                subfolders.extend(item.items())
        # A stable sort, so two folders whose names read the same keep the order they are stored in.
        subfolders.sort(key=lambda named: letters.key(named[0]))
        for name, children in subfolders:
            children = children if isinstance(children, list) else []
            folder_path = path + [name]
            lock = None
            if own_lock(folder_path, locks):
                lock = "own"
            elif lock_for(folder_path, locks):
                lock = "inherited"
            rows.append(
                {
                    "path": folder_path,
                    "name": name,
                    "depth": len(path),
                    "sites": sum(1 for child in children if is_feed_id(child)),
                    "lock": lock,
                }
            )
            walk(children, folder_path)

    walk(folders if isinstance(folders, list) else [], [])
    return {"folders": rows, "sites_sent": len(sent), "total_sites": len(every)}


# The progress screen

# SUGGEST_CALLS in apps/reorganize/generate.py: how many progress reports a run makes while it picks
# new sites, which the progress screen needs to know where that step ends.
SUGGEST_CALLS = 4
# The reports every revision makes in apps/reorganize/generate.py: "sites", "revise", "icons" and
# "proposal". One that can look for new sites makes more (revision_steps()).
REVISION_STEPS = 4


def revision_steps(find_sites):
    """How many reports a revision makes (revise_proposal in apps/reorganize/generate.py): "sites",
    "revise", "icons" and "proposal", and when the proposal it revises looked for new sites,
    "find_sites" once and "suggest" SUGGEST_CALLS times before the icons, whether or not the revision
    creates a folder to look for."""
    return REVISION_STEPS + (1 + SUGGEST_CALLS if find_sites else 0)


def progress_steps(proposal, site_count):
    """The steps of a working run as the progress screen lists them, [{step, count, state}], with
    `state` "done", "current" (the first not done) or "pending", from the summary `proposal`'s
    progress. `site_count` is the number of sites it reads when the summary doesn't say ("sites").

    Each report a run makes in apps/reorganize/generate.py says work has finished and raises `done`,
    by one or, for a report that covers several, by more, so each step ends a known count before the
    total. The folder sketch is skipped at Tidy, and sorting counts once per batch of sites. When new
    sites are asked for, finding them counts once and picking them SUGGEST_CALLS times after
    sorting. Choosing folder icons counts once, alongside picking sites when there are any, and
    putting the proposal together once at the end. A revision's total is known before its first
    report (revision_steps()), so its short list shows from the first frame."""
    progress = proposal.get("progress") or {}
    done = progress.get("done") or 0
    revises = proposal.get("revises")
    find_sites = proposal.get("find_sites")
    total = progress.get("total") or (revision_steps(find_sites) if revises else 0)
    infinity = float("inf")

    def finished_at(reports_after):
        return total - reports_after if total else infinity

    steps = [("reading", proposal.get("sites") or site_count, 1)]
    if revises:
        # A revision is one change to the proposal it revises, reported as "sites", "revise", "icons"
        # and "proposal", one report each, with the two steps of looking for new sites before the
        # icons when that proposal looked for them. It looks only for the folders it creates, so with
        # none to look for those two steps finish in one report.
        revision_total = total or revision_steps(find_sites)
        steps.append(("making_change", None, 2))
        if find_sites:
            steps.append(("finding_sites", None, revision_total - SUGGEST_CALLS - 2))
            steps.append(("choosing_sites", None, revision_total - 2))
        steps.append(("icons", None, revision_total - 1))
        steps.append(("assembling", None, revision_total))
    else:
        if proposal.get("level") != "tidy":
            steps.append(("sketching", None, 2))
        # The dead site check runs after the last assign batch and before the next report, "icons"
        # or, looking for new sites, "find_sites", so it shares that report: it shows as the current
        # step through that stretch and both finish together.
        if not find_sites:
            steps.append(("sorting", None, finished_at(2)))
            if proposal.get("find_dead"):
                steps.append(("dead", None, finished_at(1)))
        else:
            # The icon call goes out with the calls that pick new sites, so its report comes among
            # theirs, and the two steps finish together.
            steps.append(("sorting", None, finished_at(SUGGEST_CALLS + 3)))
            if proposal.get("find_dead"):
                steps.append(("dead", None, finished_at(SUGGEST_CALLS + 2)))
            steps.append(("finding_sites", None, finished_at(SUGGEST_CALLS + 2)))
            steps.append(("choosing_sites", None, finished_at(1)))
        steps.append(("icons", None, finished_at(1)))
        steps.append(("assembling", None, total or infinity))

    listed, current_found = [], False
    for step, count, ends_at in steps:
        state = "pending"
        if done >= ends_at:
            state = "done"
        elif not current_found:
            state = "current"
            current_found = True
        listed.append({"step": step, "count": count, "state": state})
    return listed


# The applied screen

# The result's counts the applied screen lists, each a line of its own (result_lines in the web's
# reader_organizer_ai.js): every count apps/reorganize/apply.py keeps in a proposal's `result`.
RESULT_LINES = (
    "moved",
    "copied",
    "folders_created",
    "folders_changed",
    "folders_merged",
    "folders_removed",
    "muted",
    "unsubscribed",
    "added",
    "icons",
)
# The skip reasons of apps/reorganize/plan.py and apply.py that the applied screen counts in a line of
# its own for suggested sites. A suggested site skipped for any other reason is listed with the other
# changes that couldn't be made.
COUNTED_ADD_SKIPS = ("site_limit", "already_subscribed", "unavailable", "locked", "folder_changed")


def applied(proposal, decisions, result, sites, described):
    """What the applied screen shows of an apply: `lines`, the result's counts; `skipped_adds`, how
    many suggested sites were skipped for each reason in COUNTED_ADD_SKIPS; and `skipped`, every other
    item the apply left out, in its order, as {id, what, names, reason}.

    `what` and `names` say what the item was: "move" {site, folder}, "create" {folder}, "rename"
    {old, new}, "nest" {folder, parent}, "merge" {folder, into}, "remove" {folder}, "unsubscribe"
    {site}, "mute" {site}, "add" {site, folder}, or "other" {} for an item the proposal no longer
    describes, a dead site that was kept, or a suggested site nothing describes now. A folder is named
    as the proposal knew it (proposal_folder_name()), and a site by its title, or None for one the
    reader no longer follows. `sites` is {feed id: {"title", ...}} for the reader's subscriptions and
    `described` what suggested_feeds() in apps/reorganize/views.py says of the suggested sites."""
    proposal = proposal if isinstance(proposal, dict) else {}
    result = result if isinstance(result, dict) else {}
    decisions = decisions if isinstance(decisions, dict) else {}
    lines = {name: result.get(name) if _is_number(result.get(name)) else 0 for name in RESULT_LINES}

    # review.py finds each skipped item by its id in these, read once, since an apply can skip
    # thousands of moves.
    entries = {section: _entries_by_id(proposal.get(section)) for section in ("moves", "ops", "dead", "adds")}
    skipped_adds = dict.fromkeys(COUNTED_ADD_SKIPS, 0)
    others = []
    for item in result.get("skipped") or []:
        item = item if isinstance(item, dict) else {}
        if item.get("id") in entries["adds"] and item.get("reason") in COUNTED_ADD_SKIPS:
            skipped_adds[item["reason"]] += 1
            continue
        what, names = _skipped_title(proposal, entries, decisions, item.get("id"), sites, described)
        others.append({"id": item.get("id"), "what": what, "names": names, "reason": item.get("reason")})
    return {"lines": lines, "skipped_adds": skipped_adds, "skipped": others}


def _entries_by_id(entries):
    """{id: entry} for a proposal section's entries, the first of any id given twice."""
    found = {}
    for entry in _dicts(entries):
        if isinstance(entry.get("id"), str):
            found.setdefault(entry["id"], entry)
    return found


def _skipped_title(proposal, entries, decisions, entry_id, sites, described):
    """(what, names) of a skipped item, found by its id in `entries`, the proposal's sections as
    {section: {id: entry}} (applied())."""

    def find(section):
        if not isinstance(entry_id, str):
            return None
        return entries[section].get(entry_id)

    def folder(key):
        return proposal_folder_name(proposal, key)

    def site(feed_id):
        known = sites.get(feed_id)
        return site_title(known["title"]) if known is not None else None

    move = find("moves")
    if move:
        # The folder the apply tried: the reader's choice when they made one (chosen_folder()).
        chosen = chosen_folder(move, _as_dict(_as_dict(decisions.get("moves")).get(move["id"])))
        return "move", {
            "site": site(move.get("feed_id")),
            "folder": folder(move.get("to") if chosen is None else chosen),
        }
    op = find("ops")
    if op:
        op_type = op.get("type")
        if op_type == "create":
            return "create", {"folder": folder(op.get("folder"))}
        if op_type == "rename":
            name = op.get("name")
            return "rename", {"old": folder(op.get("folder")), "new": name if isinstance(name, str) else ""}
        if op_type == "nest":
            return "nest", {"folder": folder(op.get("folder")), "parent": folder(op.get("parent"))}
        if op_type == "merge":
            return "merge", {"folder": folder(op.get("folder")), "into": folder(op.get("into"))}
        if op_type == "remove":
            return "remove", {"folder": folder(op.get("folder"))}
    dead = find("dead")
    if dead:
        action = _as_dict(decisions.get("dead")).get(dead["id"]) or dead.get("suggest")
        if action in ("unsubscribe", "mute"):
            return action, {"site": site(dead.get("feed_id"))}
    # A suggested site the reader doesn't follow is named from what the proposal says of it, when it
    # still says anything.
    add = find("adds")
    found = add and (described or {}).get(str(add.get("feed_id")))
    if isinstance(found, dict):
        return "add", {"site": site_title(found.get("feed_title")), "folder": folder(add.get("to"))}
    return "other", {}


def proposal_folder_name(proposal, key):
    """A proposal's folder key as a name: None for the top level, an existing folder by the name it
    had when the proposal was made, a new folder by its proposed name, or "" for a key the proposal
    doesn't know, which a client calls "a folder"."""
    if key == ROOT_KEY:
        return None
    entry = _as_dict(proposal.get("folders")).get(key) if isinstance(key, str) else None
    entry = _as_dict(entry)
    path = entry.get("path")
    if isinstance(path, list) and path:
        return str(path[-1])
    if isinstance(entry.get("name"), str):
        return entry["name"]
    return ""
