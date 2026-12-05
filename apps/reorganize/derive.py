"""Turn a model's answer about a user's sites and folders into a proposal for apps/reorganize/plan.py.

model_view() is what the model may see: the open folders by key, and where each site it may file
sits. The model answers with targets (the folders the result should have) and assignments (one
folder per site); dead sites come from the rule in apps/reorganize/sites.py. build_proposal()
resolves all of that against the stored folders into a proposal in plan.py's shape, and adds a move
marked "removes_copy" that takes each site at the top level and in an open folder off the top level,
and one that takes each site the answer files out of a folder the design drops while the site stays
in a folder it keeps. The answer may be malformed or name folders and sites that do not exist;
whatever cannot be used is dropped.

Suggested sites come after: final_folders() is what the folders will be once the proposal applies,
and with_adds() files the sites picked for them into the proposal.

This module imports only the standard library and apps/reorganize/plan.py.
"""

import re
from dataclasses import dataclass, field
from typing import Optional

from apps.reorganize.plan import (
    ROOT_KEY,
    FolderTree,
    apply_plan,
    clean_folder_name,
    is_feed_id,
    lock_for,
    sanitize_proposal,
    team_sites,
    team_title_limit,
)

REASON_LIMIT = 200

# Why a dead site looks dead, and the month of its latest story as "YYYY-MM". The interface writes
# its sentence from these, so a dead entry carries no prose of its own.
DEAD_CAUSES = ("failing", "quiet")
MONTH_PATTERN = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


def model_view(folders, locks):
    """The open folders and the sites the model may file, for a stored folder list and its locks.

    "folders" lists every unlocked folder as {"key", "path", "sites"} in document order, where
    "sites" counts the sites directly in it. "sites" maps each feed id with a placement outside the
    "skip" folders to {"folders": keys of its open placements, "copy_only": bool}. A site whose
    visible placements are all in "keep" folders is copy_only and shows no folders, so the model can
    offer it to an open folder as a copy without learning where it is locked. A team site the person
    files in a folder of their own (plan.team_sites()) is placed as one in a "skip" folder is, so the
    model never sees it, and no folder counts it.
    """
    tree = FolderTree.from_list(folders)
    pinned = team_sites(locks)
    open_folders = [
        {"key": key, "path": path, "sites": len([site for site in tree.feeds_in(path) if site not in pinned])}
        for key, path in tree.folder_keys().items()
        if lock_for(path, locks) is None
    ]
    return {"folders": open_folders, "sites": _visible_sites(_placements(tree, locks))}


def build_proposal(
    folders, locks, targets, assignments, dead, allow_folder_changes=True, kept_at_top_level=()
):
    """A proposal for `folders` from the model's targets, assignments and dead sites.

    The result has been through sanitize_proposal, and apply_plan with no decisions skips none of
    it. A target named like an open folder directly under its parent is that folder and keeps its
    name, unless it lists that folder first in its continues, which gives the folder the target's
    spelling of the name. With allow_folder_changes False the targets are ignored and no folder op
    is proposed, so sites are only filed into folders the user already has. A site at the top level
    and in an open folder is also taken off the top level (_copy_removals), unless its feed id is in
    `kept_at_top_level`, and a site the answer files that is in a folder the design drops and in one
    it keeps is taken out of the dropped one (_dropped_folder_removals), which a remove op then takes
    away once it is empty. An answer with nothing usable and no such site gives an empty proposal.
    """
    tree = FolderTree.from_list(folders)
    paths = tree.folder_keys()
    placements = _placements(tree, locks)
    sites = _visible_sites(placements)

    resolved = _resolve_targets(targets, paths, locks) if allow_folder_changes else []
    filed = _filed_sites(assignments, sites, _destinations(resolved, paths))
    dead_sites = _dead_sites(dead, sites)
    new_folders, ops = _folder_ops(resolved, paths)
    merges = [entry for entry in ops if entry["type"] == "merge"]
    dropped = _dropped_folders(resolved, paths, locks)
    moves = _site_moves(filed, placements, merges, tree, paths, dropped)
    folder_removals = _dropped_folder_removals(placements, moves, dropped, filed)
    removals = _copy_removals(placements, moves + folder_removals, set(kept_at_top_level))
    if not (resolved or filed or dead_sites or removals):
        return {"folders": {}, "ops": [], "moves": [], "dead": [], "adds": []}

    proposal = {
        "folders": {**{key: {"path": path} for key, path in paths.items()}, **new_folders},
        "ops": _numbered(ops, "op"),
        "moves": _numbered(moves + removals + folder_removals, "m"),
        "dead": _numbered(dead_sites, "d"),
    }
    proposal = sanitize_proposal(proposal, folders, locks)
    if allow_folder_changes:
        proposal = _with_removes(proposal, folders, locks, paths, next_op=len(ops) + 1)
    return proposal


def target_folders(folders, locks, targets):
    """What build_proposal() makes of `targets` for `folders`, as ({target id: its folder key},
    the proposal's "folders" map).

    A target's key is that of the existing folder it carries on, or the "nN" key of the new folder
    it creates, and a target build_proposal() could not use has none. The map holds every existing
    folder's path now and each new folder's name and parent, as build_proposal() writes them, so
    folder_identities() in apps/reorganize/decisions.py reads it as it reads a proposal's."""
    paths = FolderTree.from_list(folders).folder_keys()
    resolved = _resolve_targets(targets, paths, locks)
    new_folders, _ = _folder_ops(resolved, paths)
    keys = {target.id: target.key for target in resolved}
    return keys, {**{key: {"path": path} for key, path in paths.items()}, **new_folders}


def final_folders(folders, proposal, locks):
    """The open folders the user will have once `proposal` applies with every item as proposed.

    Returns {"folders": [{"key", "path", "feed_ids"}], "muted": feed ids the proposal mutes,
    "tree": the stored list then, "path_changes": ApplyResult.path_changes}, with the folders in the
    new tree's document order. "key" is what an add or an icon names the folder by, "path" its path
    then and "feed_ids" the sites directly in it then. A folder the proposal removes or merges away
    is not there, and a new one it creates is. The plan engine works out the new tree, so nothing
    here repeats its rules.
    """
    result = apply_plan(folders, proposal, {}, locks)
    after = FolderTree.from_list(result.folders)
    paths_before = FolderTree.from_list(folders).folder_keys()
    open_folders = []
    for key, path in result.final_paths.items():
        if lock_for(path, locks) is not None or lock_for(paths_before.get(key), locks) is not None:
            continue
        open_folders.append({"key": key, "path": path, "feed_ids": after.feeds_in(path)})
    order = {tuple(path): index for index, path in enumerate(after.folder_keys().values())}
    open_folders.sort(key=lambda folder: order[tuple(folder["path"])])
    return {
        "folders": open_folders,
        "muted": set(result.mute_feed_ids),
        "tree": result.folders,
        "path_changes": result.path_changes,
    }


def with_adds(proposal, folders, locks, picks):
    """`proposal` with an add for each of `picks`, a list of {"feed_id", "to": a key from
    final_folders(), "reason"} with each folder's best first, numbered in their order.

    A site picked twice keeps its first pick. sanitize_proposal in apps/reorganize/plan.py then drops
    any add the proposal cannot make, such as one of a site the user follows or into a folder that
    will not be there. Each add left gets its "rank" among its folder's: 1 for the best, counted over
    the adds the proposal keeps, which the reader's level offers by (adds_in_play() in
    apps/reorganize/models.py).
    """
    paths = FolderTree.from_list(folders).folder_keys()
    proposal = dict(proposal, folders=dict(proposal.get("folders") or {}))
    adds, seen = [], set()
    for entry in _dict_entries(picks):
        feed_id, key = entry.get("feed_id"), entry.get("to")
        if not is_feed_id(feed_id) or feed_id in seen or not isinstance(key, str):
            continue
        seen.add(feed_id)
        adds.append({"feed_id": feed_id, "to": key, "reason": _reason(entry.get("reason"))})
        # A proposal built from an answer with nothing usable has no folder entries, and an add names
        # its folder by one.
        if key in paths and key not in proposal["folders"]:
            proposal["folders"][key] = {"path": paths[key]}
    proposal["adds"] = _numbered(adds, "a")
    proposal = sanitize_proposal(proposal, folders, locks)
    ranks = {}
    for entry in proposal["adds"]:
        ranks[entry["to"]] = ranks.get(entry["to"], 0) + 1
        entry["rank"] = ranks[entry["to"]]
    return proposal


@dataclass
class _Target:
    """One folder of the model's answer, resolved against the stored tree."""

    id: str
    name: Optional[str]  # None when the answer gave no usable name
    parent: Optional[str]  # the parent target's id, or None for the top level
    continues: list  # the open existing folder keys the answer says it carries on, deduplicated
    reason: str
    claims: list = field(default_factory=list)  # the keys it carries on; the first is the folder itself
    keeps_name: bool = False  # claimed by its name without listing that folder first, so no rename
    key: str = ""
    parent_key: str = ROOT_KEY
    depth: int = 0


def _resolve_targets(targets, paths, locks):
    """The usable targets, in answer order, each with its claims, folder key, parent key and depth."""
    open_paths = {key: path for key, path in paths.items() if lock_for(path, locks) is None}
    resolved = _usable_targets(targets, open_paths, team_title_limit(locks))
    parents = _parents_without_cycles(resolved)
    _set_depths(resolved, parents)

    # A name claim can take a key that another target got through continues, and that target's key
    # decides what its own subfolders can claim by name. So claim again, holding back every key
    # claimed by name so far, until a pass claims nothing new by name.
    by_name = _open_folders_by_name(open_paths, paths)
    reserved = set()
    while True:
        named = _claim_keys(resolved, parents, by_name, reserved)
        if named <= reserved:
            break
        reserved |= named

    # A target left with no folder and no name to create one is dropped, and its subfolders go to
    # the top level, as _claim_keys already treated them.
    resolved = [target for target in resolved if target.claims or target.name is not None]
    kept_ids = {target.id for target in resolved}
    parents = {
        target.id: parents[target.id] if parents[target.id] in kept_ids else None for target in resolved
    }
    _set_depths(resolved, parents)

    new_index = 0
    for target in resolved:
        if target.claims:
            target.key = target.claims[0]
        else:
            target.key = "n%d" % new_index
            new_index += 1
    by_id = {target.id: target for target in resolved}
    for target in resolved:
        target.parent = parents[target.id]
        target.parent_key = by_id[target.parent].key if target.parent is not None else ROOT_KEY
    return resolved


def _usable_targets(targets, open_paths, title_limit=None):
    """Targets with a string id seen for the first time and a usable name, as clean_folder_name()
    takes it with `title_limit` (plan.team_title_limit()), or an open continues key."""
    usable, seen_ids = [], set()
    for entry in _dict_entries(targets):
        target_id = entry.get("id")
        if not isinstance(target_id, str) or target_id == ROOT_KEY or target_id in seen_ids:
            continue
        continues = []
        raw_continues = entry.get("continues")
        for key in raw_continues if isinstance(raw_continues, list) else []:
            if isinstance(key, str) and key in open_paths and key not in continues:
                continues.append(key)
        name = clean_folder_name(entry.get("name"), title_limit)
        if not continues and name is None:
            continue
        seen_ids.add(target_id)
        parent = entry.get("parent")
        usable.append(
            _Target(
                id=target_id,
                name=name,
                parent=parent if isinstance(parent, str) else None,
                continues=continues,
                reason=_reason(entry.get("reason")),
            )
        )
    return usable


def _claim_keys(resolved, parents, by_name, reserved):
    """Set each target's claims for one pass and return the keys claimed by name.

    Each continues key goes to the first target in answer order that lists it, unless it is
    reserved. Then, parents first, a target whose parent is an existing folder or the top level
    claims the open folder of its name directly under that parent, ahead of its continues keys,
    so the answer never renames a folder away from a name it also creates in the same place.
    """
    claimed = set(reserved)
    for target in resolved:
        target.claims = [key for key in target.continues if key not in claimed]
        target.keeps_name = False
        claimed.update(target.claims)

    by_id = {target.id: target for target in resolved}
    named = set()
    for target in sorted(resolved, key=lambda target: target.depth):
        parent = by_id.get(parents[target.id])
        if parent is None or (not parent.claims and parent.name is None):
            parent_key = ROOT_KEY
        else:
            # A parent that will be a new folder has no existing subfolders to claim.
            parent_key = parent.claims[0] if parent.claims else None
        key = by_name.get((parent_key, target.name.lower())) if target.name is not None else None
        if key is not None and key not in named:
            named.add(key)
            target.claims = [key] + [other for other in target.claims if other != key]
            # A target that lists the folder first in its continues means its own spelling of the
            # name, so a change of capitals alone is still a rename.
            target.keeps_name = target.continues[:1] != [key]
    return named


def _open_folders_by_name(open_paths, paths):
    """{(parent key, lower-cased name): key} for every open folder, the first in document order."""
    key_for_path = {tuple(path): key for key, path in paths.items()}
    by_name = {}
    for key, path in open_paths.items():
        parent_key = key_for_path[tuple(path[:-1])] if len(path) > 1 else ROOT_KEY
        by_name.setdefault((parent_key, path[-1].lower()), key)
    return by_name


def _set_depths(resolved, parents):
    for target in resolved:
        target.depth, ancestor = 0, parents[target.id]
        while ancestor is not None:
            target.depth += 1
            ancestor = parents[ancestor]


def _parents_without_cycles(resolved):
    """{target id: parent target id or None}. A parent that is unknown, or that would close a cycle
    with the targets listed before it, becomes None, the top level."""
    known_ids = {target.id for target in resolved}
    parents = {}
    for target in resolved:
        parent = target.parent if target.parent in known_ids else None
        ancestor = parent
        while ancestor is not None and ancestor != target.id:
            ancestor = parents.get(ancestor)
        parents[target.id] = None if ancestor == target.id else parent
    return parents


def _destinations(resolved, paths):
    """The folder key each usable assignment "folder" value files a site into."""
    destinations = {key: key for key in paths}
    # A folder a target merges away files into the folder it merges into, so the merge can still empty it.
    for target in resolved:
        for key in target.claims:
            destinations[key] = target.key
    destinations.update({target.id: target.key for target in resolved})
    destinations[ROOT_KEY] = ROOT_KEY
    return destinations


def _filed_sites(assignments, sites, destinations):
    """{feed id: (destination key, reason)} from the first usable assignment for each visible site."""
    filed = {}
    for entry in _dict_entries(assignments):
        feed_id, folder = entry.get("feed_id"), entry.get("folder")
        if not is_feed_id(feed_id) or feed_id not in sites or feed_id in filed:
            continue
        if isinstance(folder, str) and folder in destinations:
            filed[feed_id] = (destinations[folder], _reason(entry.get("reason")))
    return filed


def _dead_sites(dead, sites):
    entries, seen = [], set()
    for entry in _dict_entries(dead):
        feed_id = entry.get("feed_id")
        if not is_feed_id(feed_id) or feed_id not in sites or feed_id in seen:
            continue
        seen.add(feed_id)
        suggest = "unsubscribe" if entry.get("suggest") == "unsubscribe" else "mute"
        since = entry.get("since")
        entries.append(
            {
                "feed_id": feed_id,
                "reason": _reason(entry.get("reason")),
                "suggest": suggest,
                "cause": entry.get("cause") if entry.get("cause") in DEAD_CAUSES else None,
                "since": since if isinstance(since, str) and MONTH_PATTERN.fullmatch(since) else None,
            }
        )
    return entries


def _folder_ops(resolved, paths):
    """New folder entries and the create, rename, nest and merge ops the targets need, in that order."""
    key_for_path = {tuple(path): key for key, path in paths.items()}
    new_folders, creates, renames, nesting, merges = {}, [], [], [], []
    for target in resolved:
        if not target.claims:
            new_folders[target.key] = {"name": target.name, "parent": target.parent_key}
            creates.append({"type": "create", "folder": target.key, "reason": target.reason})
            continue
        path = paths[target.key]
        if not target.keeps_name and target.name is not None and target.name != path[-1]:
            renames.append(
                {"type": "rename", "folder": target.key, "name": target.name, "reason": target.reason}
            )
        current_parent = key_for_path[tuple(path[:-1])] if len(path) > 1 else ROOT_KEY
        if target.parent_key != current_parent:
            nesting.append(target)
        for key in target.claims[1:]:
            merges.append({"type": "merge", "folder": key, "into": target.key, "reason": target.reason})

    # Shallowest first, so a folder moving under its own former subfolder finds that subfolder
    # already moved out of it.
    nesting.sort(key=lambda target: target.depth)
    nests = [
        {"type": "nest", "folder": target.key, "parent": target.parent_key, "reason": target.reason}
        for target in nesting
    ]
    return new_folders, creates + renames + nests + merges


def _site_moves(filed, placements, merges, tree, paths, dropped):
    """A move for each filed site not yet in its destination, then the moves that empty merged folders.

    A filed site leaves its first open folder in `dropped`, the folders the design drops, or else its
    first open folder, and leaves the top level only when it is in no open folder. So a site in a
    folder the design drops and one it keeps moves its dropped copy and keeps the other, as a site in
    two kept folders keeps the copy that does not move, and a site in a folder and at the top level
    moves its folder copy and _copy_removals() takes the top-level one. Its copies in other dropped
    folders are _dropped_folder_removals()'s."""
    moves = []
    for feed_id, (destination, reason) in filed.items():
        homes = placements[feed_id]
        if any(key == destination for key, _ in homes):
            continue
        open_homes = [key for key, lock in homes if lock is None]
        open_folders = [key for key in open_homes if key != ROOT_KEY]
        # A site only in "keep" folders leaves its first one, which apply_plan offers as a copy.
        if open_homes:
            source = ([key for key in open_folders if key in dropped] or open_folders or open_homes)[0]
        else:
            source = next(key for key, lock in homes if lock == "keep")
        moves.append({"feed_id": feed_id, "from": source, "to": destination, "reason": reason})

    filed_moves = {(move["feed_id"], move["from"]) for move in moves}
    for merge in merges:
        for feed_id in tree.feeds_in(paths[merge["folder"]]):
            if (feed_id, merge["folder"]) not in filed_moves:
                moves.append({"feed_id": feed_id, "from": merge["folder"], "to": merge["into"], "reason": ""})
    return moves


def _copy_removals(placements, moves, kept_at_top_level):
    """A move off the top level, marked "removes_copy", for each site that is at the top level and
    in an open folder, unless its feed id is in `kept_at_top_level` or one of `moves` already takes
    it from or to the top level.

    apply_plan adds the site nowhere for such a move, and "to" only names the folder the dialog
    shows the site staying in: the one it is in once `moves` are made with everything approved, so
    the first open folder that holds it now and keeps it, or else where the move of its folder copy
    goes. `moves` holds the removals out of dropped folders too, so a folder the site leaves that
    way is never the one named. A site whose only folder copies are in locked folders keeps its
    top-level copy, since the reader fenced those folders off. A site in two folders, neither the
    top level, is _dropped_folder_removals()'s to look at.
    """
    moves_by_site = {}
    for move in moves:
        moves_by_site.setdefault(move["feed_id"], []).append(move)

    removals = []
    for feed_id, homes in placements.items():
        open_folders = [key for key, lock in homes if lock is None and key != ROOT_KEY]
        at_top_level = any(key == ROOT_KEY for key, _ in homes)
        if feed_id in kept_at_top_level or not at_top_level or not open_folders:
            continue
        own = moves_by_site.get(feed_id, [])
        if any(ROOT_KEY in (move["from"], move["to"]) for move in own):
            continue
        leaving = {move["from"] for move in own}
        staying = [key for key in open_folders if key not in leaving]
        if staying:
            destination = staying[0]
        else:
            destination = next(move["to"] for move in own if move["from"] in open_folders)
        removals.append(
            {"feed_id": feed_id, "from": ROOT_KEY, "to": destination, "reason": "", "removes_copy": True}
        )
    return removals


def _dropped_folders(resolved, paths, locks):
    """The keys of the open existing folders the design drops: no target of `resolved` carries one
    on or merges it away. None when no target is usable, since a design that keeps no folder at all
    is no design, and at the "tidy" level, which has no targets and changes no folder."""
    if not resolved:
        return set()
    claimed = {key for target in resolved for key in target.claims}
    return {key for key, path in paths.items() if key not in claimed and lock_for(path, locks) is None}


def _dropped_folder_removals(placements, moves, dropped, filed):
    """A move marked "removes_copy" out of each folder in `dropped` that holds a site the answer
    files, one in `filed`, and that `moves` leave there, when the site also stays in an open folder
    the design keeps or arrives in one.

    Only a site the answer files has its place decided: filed into a folder the design keeps that it
    is already in, it gets a removal out of the dropped folder, and filed into a third folder, its
    move leaves a dropped folder (_site_moves) and any other dropped folder holding it gets a
    removal. A site the answer does not file, a revision's "stays" included, is left in every folder
    it is in, as a site in one folder is, and so is a site's copy in the folder it is filed into.

    It works as _copy_removals() does for the top level: apply_plan adds the site nowhere, and "to"
    only names the folder the dialog shows the site staying in, the first open folder that holds it
    now and keeps it, or else where one of its moves takes it. A site whose other copies are all in
    locked folders, in folders the design drops too or at the top level keeps its copy, so no
    removal leaves a site in no folder, and none comes out of a locked folder or because of one. A
    site in two folders the design keeps stays in both, since being in two folders is often
    deliberate.
    """
    moves_by_site = {}
    for move in moves:
        moves_by_site.setdefault(move["feed_id"], []).append(move)

    removals = []
    for feed_id, homes in placements.items():
        held = [key for key, lock in homes if lock is None and key != ROOT_KEY]
        if feed_id not in filed or not any(key in dropped for key in held):
            continue
        destination = filed[feed_id][0]
        own = moves_by_site.get(feed_id, [])
        leaving = {move["from"] for move in own}
        staying = [key for key in held if key not in dropped and key not in leaving]
        staying += [move["to"] for move in own if move["to"] != ROOT_KEY and move["to"] not in dropped]
        if not staying:
            continue
        for key in held:
            if key in dropped and key not in leaving and key != destination:
                removals.append(
                    {"feed_id": feed_id, "from": key, "to": staying[0], "reason": "", "removes_copy": True}
                )
    return removals


def _with_removes(proposal, folders, locks, paths, next_op):
    """The proposal plus a remove op for every open folder it leaves with no sites and no folders."""
    proposed = set()
    while True:
        empty = [key for key in _empty_open_folders(proposal, folders, locks, paths) if key not in proposed]
        if not empty:
            return proposal
        for key in empty:
            proposal["folders"][key] = {"path": paths[key]}
            proposal["ops"].append({"id": "op%d" % next_op, "type": "remove", "folder": key, "reason": ""})
            next_op += 1
        proposed.update(empty)
        # A folder that held only the folders just removed is empty on the next pass.
        proposal = sanitize_proposal(proposal, folders, locks)


def _empty_open_folders(proposal, folders, locks, paths):
    """Keys of the open existing folders the proposal leaves empty, leaving out folders it merges away.

    Every move is accepted, as sanitize_proposal in apps/reorganize/plan.py accepts them, so a folder
    that gains a copy is not empty. Every dead site is kept, even one suggested for unsubscribing,
    since the user can still keep it, and sanitize_proposal would drop a remove that only an
    unsubscribe makes possible.
    """
    decisions = {
        "moves": {entry["id"]: {"arrive": True} for entry in proposal["moves"]},
        "dead": {entry["id"]: "keep" for entry in proposal["dead"]},
    }
    result = apply_plan(folders, proposal, decisions, locks)
    after = FolderTree.from_list(result.folders)
    after_paths = list(after.folder_keys().values())
    gone = result.removed + [merge["old"] for merge in result.merged]
    final_paths = {tuple(change["old"]): change["new"] for change in result.path_changes}

    empty = []
    for key, path in paths.items():
        if path in gone or lock_for(path, locks) is not None:
            continue
        final = final_paths.get(tuple(path), path)
        holds_folder = any(other[:-1] == final for other in after_paths)
        if final in after_paths and not holds_folder and not after.feeds_in(final):
            empty.append(key)
    return empty


def _placements(tree, locks):
    """{feed id: [(folder key, lock), ...]} in document order, with "root" for the top level. Every
    placement of a team site the person files in a folder of their own (plan.team_sites()) is "skip",
    so the model never sees the site and no proposal moves it."""
    keys = {tuple(path): key for key, path in tree.folder_keys().items()}
    pinned = team_sites(locks)
    placements = {}

    def visit(items, path):
        for item in items:
            if isinstance(item, dict):
                for name, children in item.items():
                    visit(children, path + [name])
            else:
                key = keys[tuple(path)] if path else ROOT_KEY
                placements.setdefault(item, []).append(
                    (key, "skip" if item in pinned else lock_for(path, locks))
                )

    visit(tree.to_list(), [])
    return placements


def _visible_sites(placements):
    sites = {}
    for feed_id, homes in placements.items():
        visible = [(key, lock) for key, lock in homes if lock != "skip"]
        if visible:
            open_keys = [key for key, lock in visible if lock is None]
            sites[feed_id] = {"folders": open_keys, "copy_only": not open_keys}
    return sites


def _numbered(entries, prefix):
    return [{"id": "%s%d" % (prefix, index), **entry} for index, entry in enumerate(entries, 1)]


def _dict_entries(value):
    return [entry for entry in value if isinstance(entry, dict)] if isinstance(value, list) else []


def _reason(value):
    return value.strip()[:REASON_LIMIT] if isinstance(value, str) else ""
