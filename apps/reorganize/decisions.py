"""Merge a user's decisions on a reorganization proposal, and carry them into a revision of it.

Decisions take the shape apps/reorganize/plan.py reads: {"ops": {op id: False}, "moves": {move id:
{"arrive": bool, "leave": bool, "to": the key of a folder the reader chose instead}}, "dead": {dead id:
"keep" | "mute" | "unsubscribe"}, "adds": {add id: False}, "icons": {icon id: False}}. Every item
without a decision is approved, so stored decisions hold only the choices a user made, and both
functions here return every section.

When a proposal is revised its items get new ids and its folders new keys, so carry_decisions()
matches items by what they change. Folders are matched by identity: an existing folder by the path
the proposal recorded for it, a new folder by its name and its parent's identity.

This module imports only the standard library and apps/reorganize/plan.py.
"""

from apps.reorganize.plan import (
    DEAD_ACTIONS,
    ROOT_KEY,
    SECTIONS,
    is_feed_id,
    removes_copy,
)

MOVE_SIDES = ("arrive", "leave")
# Sections whose only decision is a rejection.
REJECTABLE_SECTIONS = ("ops", "adds", "icons")


def merge_decisions(stored, changes, proposal):
    """The stored decisions with `changes`, which holds only what the user just changed, merged in.

    A move change is {"arrive": ..., "leave": ..., "to": ...} with every key optional: arrive and
    leave each true, false, or null to clear that side, and "to" the key of the folder the reader
    chose for the site, one in the proposal's folder map or the top level's, or null to go back to
    the proposal's own. Naming the proposal's own folder goes back to it too, so a stored "to" always
    means another folder, whichever client saved it. A move that removes an extra copy takes no
    "to". An op, add or icon change is false to reject, or null or true to clear the rejection. A dead
    site change is one of DEAD_ACTIONS, or null to clear. Ids that are not in `proposal` and values
    of the wrong type are dropped, and an entry left with nothing set is removed.
    """
    ids = {section: _entry_ids(proposal, section) for section in SECTIONS}
    folders = _move_folders(proposal)
    merged = {section: {} for section in SECTIONS}
    stored = _as_dict(stored)
    for section in SECTIONS:
        for entry_id, value in _as_dict(stored.get(section)).items():
            if entry_id in ids[section]:
                _set_choice(merged[section], section, entry_id, value, folders.get(entry_id, NO_FOLDERS))

    changes = _as_dict(changes)
    for section in SECTIONS:
        for entry_id, change in _as_dict(changes.get(section)).items():
            if entry_id in ids[section]:
                _change_choice(merged[section], section, entry_id, change, folders.get(entry_id, NO_FOLDERS))
    return merged


# A move with no proposed folder and no keys to choose from: _move_folders().
NO_FOLDERS = (None, frozenset())


def _move_folders(proposal):
    """{move id: (proposed, keys)}: the key of the folder the proposal sends the move's site to, and
    every key in the proposal's folder map with the top level's, one set shared by all the moves. A
    reader can choose any of those keys but the proposed one. A move that removes an extra copy adds
    its site nowhere (chosen_folder() in apps/reorganize/plan.py), so it has neither."""
    keys = frozenset(_as_dict(_as_dict(proposal).get("folders"))) | {ROOT_KEY}
    folders = {}
    for entry in _entries(proposal, "moves"):
        proposed = entry.get("to") if isinstance(entry.get("to"), str) else None
        folders[entry["id"]] = NO_FOLDERS if removes_copy(entry) else (proposed, keys)
    return folders


def carry_decisions(old_proposal, old_decisions, new_proposal):
    """Decisions for `new_proposal`, a revision of `old_proposal`: each decision in `old_decisions`
    moves to the item of the new proposal that makes the same change, and the rest are dropped.

    Moves are the same with the same site, source folder and destination folder, and a move that
    removes an extra copy with the same site and source folder, whatever its "to". A folder the
    reader chose for a move is carried by its identity, and dropped when the revision has no folder
    with that identity. Ops are the same with the same type and folder, and for a rename the same
    new name, for a merge the same folder merged into, for a nest the same new parent. Dead sites
    are the same with the same site, adds with the same site and destination folder, and icons with
    the same folder, whichever icon the revision gives it.
    """
    old_decisions = merge_decisions(old_decisions, {}, old_proposal)
    old_change = _change_identities(old_proposal)
    decided = {}
    for section in SECTIONS:
        for entry_id, value in old_decisions[section].items():
            identity = old_change[section].get(entry_id)
            if identity is not None:
                decided.setdefault((section, identity), value)

    old_folder = folder_identities(old_proposal)
    new_folder = folder_identities(new_proposal)
    new_keys = {}
    for key in list(_as_dict(_as_dict(new_proposal).get("folders"))) + [ROOT_KEY]:
        if new_folder(key) is not None:
            new_keys.setdefault(new_folder(key), key)

    carried = {section: {} for section in SECTIONS}
    for section, identities in _change_identities(new_proposal).items():
        for entry_id, identity in identities.items():
            if (section, identity) not in decided:
                continue
            value = decided[(section, identity)]
            if section == "moves" and "to" in value:
                # The folder the reader chose follows its identity, and goes when the revision has no
                # such folder.
                value = {side: choice for side, choice in value.items() if side != "to"}
                chosen = new_keys.get(old_folder(decided[(section, identity)]["to"]))
                if chosen is not None:
                    value["to"] = chosen
            carried[section][entry_id] = value
    return merge_decisions({}, carried, new_proposal)


def _set_choice(entries, section, entry_id, value, folders):
    """Store an already merged choice, if it is one. `folders` is the move's pair from
    _move_folders(): its "to" may name any of the keys but the proposed one."""
    if section == "moves":
        value = _as_dict(value)
        proposed, keys = folders
        sides = {side: value[side] for side in MOVE_SIDES if _is_bool(value.get(side))}
        if isinstance(value.get("to"), str) and value["to"] in keys and value["to"] != proposed:
            sides["to"] = value["to"]
        if sides:
            entries[entry_id] = sides
    elif section in REJECTABLE_SECTIONS:
        if value is False:
            entries[entry_id] = False
    elif _is_dead_action(value):
        entries[entry_id] = value


def _change_choice(entries, section, entry_id, change, folders):
    if section == "moves":
        if not isinstance(change, dict):
            return
        sides = dict(entries.get(entry_id, {}))
        for side in MOVE_SIDES:
            if side not in change:
                continue
            if change[side] is None:
                sides.pop(side, None)
            elif _is_bool(change[side]):
                sides[side] = change[side]
        if "to" in change:
            proposed, keys = folders
            # The proposal's own folder is no choice at all, so naming it clears one as null does.
            if change["to"] is None or (proposed is not None and change["to"] == proposed):
                sides.pop("to", None)
            elif isinstance(change["to"], str) and change["to"] in keys:
                sides["to"] = change["to"]
        if sides:
            entries[entry_id] = sides
        else:
            entries.pop(entry_id, None)
    elif section in REJECTABLE_SECTIONS:
        if change is False:
            entries[entry_id] = False
        elif change is None or change is True:
            entries.pop(entry_id, None)
    elif change is None:
        entries.pop(entry_id, None)
    elif _is_dead_action(change):
        entries[entry_id] = change


def _change_identities(proposal):
    """{section: {entry id: what the entry changes}}, for comparing items across proposals.

    An entry whose folders cannot be identified gets no identity and never matches.
    """
    folder = folder_identities(proposal)
    identities = {section: {} for section in SECTIONS}

    for entry in _entries(proposal, "moves"):
        source, destination = folder(entry.get("from")), folder(entry.get("to"))
        if removes_copy(entry):
            # Its "to" decides nothing (plan.py), so a revision that files the site's folder copy
            # elsewhere still makes the same removal.
            if is_feed_id(entry.get("feed_id")) and source is not None:
                identities["moves"][entry["id"]] = ("removes_copy", entry["feed_id"], source)
        elif is_feed_id(entry.get("feed_id")) and source is not None and destination is not None:
            identities["moves"][entry["id"]] = (entry["feed_id"], source, destination)

    for entry in _entries(proposal, "ops"):
        op_type, target = entry.get("type"), folder(entry.get("folder"))
        if op_type == "rename":
            detail = entry.get("name") if isinstance(entry.get("name"), str) else None
        elif op_type == "merge":
            detail = folder(entry.get("into"))
        elif op_type == "nest":
            detail = folder(entry.get("parent"))
        else:
            detail = op_type
        if isinstance(op_type, str) and target is not None and detail is not None:
            identities["ops"][entry["id"]] = (op_type, target, detail)

    for entry in _entries(proposal, "dead"):
        if is_feed_id(entry.get("feed_id")):
            identities["dead"][entry["id"]] = entry["feed_id"]

    for entry in _entries(proposal, "adds"):
        destination = folder(entry.get("to"))
        if is_feed_id(entry.get("feed_id")) and destination is not None:
            identities["adds"][entry["id"]] = (entry["feed_id"], destination)

    for entry in _entries(proposal, "icons"):
        target = folder(entry.get("folder"))
        if target is not None:
            identities["icons"][entry["id"]] = target
    return identities


def folder_identities(proposal):
    """A function from a folder key of `proposal` to that folder's identity, or None if it has none.

    A revision in apps/reorganize/generate.py also carries suggested sites to their folders by it."""
    folders = _as_dict(_as_dict(proposal).get("folders"))

    def identity(key, visiting=frozenset()):
        if key == ROOT_KEY:
            return (ROOT_KEY,)
        entry = folders.get(key) if isinstance(key, str) else None
        if not isinstance(entry, dict) or key in visiting:
            return None
        if _is_existing_key(key):
            path = entry.get("path")
            if isinstance(path, list) and path and all(isinstance(name, str) for name in path):
                return ("existing", tuple(path))
            return None
        if _is_new_key(key) and isinstance(entry.get("name"), str):
            parent = identity(entry.get("parent"), visiting | {key})
            return ("new", entry["name"], parent) if parent is not None else None
        return None

    return identity


def _entry_ids(proposal, section):
    return {entry["id"] for entry in _entries(proposal, section)}


def _entries(proposal, section):
    raw = _as_dict(proposal).get(section)
    return [
        entry
        for entry in (raw if isinstance(raw, list) else [])
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    ]


def _is_bool(value):
    return isinstance(value, bool)


def _is_dead_action(value):
    return isinstance(value, str) and value in DEAD_ACTIONS


def _is_existing_key(key):
    return key[:1] == "e" and key[1:].isdigit()


def _is_new_key(key):
    return key[:1] == "n" and key[1:].isdigit()


def _as_dict(value):
    return value if isinstance(value, dict) else {}
