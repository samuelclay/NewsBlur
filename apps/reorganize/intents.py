"""The reader's taps on the review of a reorganization proposal, sent as intents and turned into
decisions here, the way the web Organize sites dialog's decide_* functions turned them before every
client sent intents.

An intent says what the reader did ("turn this move down", "reject every site arriving in this
folder") rather than which decisions change, so each client stays a renderer: apply_intents()
works out the changes with the review (apps/reorganize/review.py) as it stands before each intent,
merges them (merge_decisions() in apps/reorganize/decisions.py), and moves on to the next.
apps/reorganize/views.py save_decisions() saves the outcome in one update.

The intents, each a JSON object, are listed in INTENT_FIELDS. An intent naming an item, card or
folder the review doesn't have is ignored, since the review may have changed since the reader
tapped. A list that isn't one of these shapes is refused (parse_actions()).
"""

from apps.reorganize.decisions import merge_decisions
from apps.reorganize.models import SITE_AMOUNTS
from apps.reorganize.plan import DEAD_ACTIONS, _is_new_key, chosen_folder
from apps.reorganize.review import DEAD_GROUPS, FILTERS

ROUTES = ("move", "both", "stay")
SECTIONS = ("arriving", "suggested", "leaving")
# The bulk choices of a card's sections (Review.section_bulk()), with the section each covers.
BULK_SECTIONS = {
    "add_all": "suggested",
    "skip_all": "suggested",
    "accept": "arriving",
    "reject": "arriving",
    "let_go": "leaving",
    "keep": "leaving",
    "decline": "leaving",
}
# What a Final preview site's ✗ changes (PreviewSite's `change` in Review._preview_json(), and a
# folder's new icon).
PREVIEW_KINDS = ("move", "moves", "add", "dead", "icon")

# Each intent's fields besides "do", with the values each may take: str for any string, or a tuple
# of the values allowed. A field marked optional may be left out.
INTENT_FIELDS = {
    "toggle_move": {"id": str},
    "route": {"id": str, "value": ROUTES},
    "choose_folder": {"id": str, "key": str},
    "toggle_op": {"id": str},
    "dead": {"id": str, "value": DEAD_ACTIONS},
    "toggle_dead": {"id": str},
    "dead_group": {"group": DEAD_GROUPS, "value": DEAD_ACTIONS},
    "toggle_add": {"id": str},
    "toggle_icon": {"id": str},
    "bulk": {"folder_id": str, "choice": tuple(BULK_SECTIONS), "filter": FILTERS, "section": SECTIONS},
    "preview_change": {"kind": PREVIEW_KINDS, "id": str},
    "level": {"value": SITE_AMOUNTS},
}
OPTIONAL_FIELDS = {"bulk": ("filter", "section")}

# The most intents one request may carry. A client sends only the taps queued while its previous save
# was answering (pending_actions in reader_organizer_ai.js, ReorganizeViewModel.swift and
# ReorganizeViewModel.kt), a handful at most, and an intent that changes a choice can work out the
# whole review again, so a longer list is refused rather than holding a web worker.
MAX_ACTIONS = 200


def parse_actions(actions):
    """The intents in `actions`, a decoded JSON list, or None when it isn't a list of at most
    MAX_ACTIONS intents each with the fields INTENT_FIELDS gives it."""
    if not isinstance(actions, list) or len(actions) > MAX_ACTIONS:
        return None
    for action in actions:
        if not isinstance(action, dict) or not isinstance(action.get("do"), str):
            return None
        if action["do"] not in INTENT_FIELDS:
            return None
        optional = OPTIONAL_FIELDS.get(action["do"], ())
        for field, allowed in INTENT_FIELDS[action["do"]].items():
            if field not in action and field in optional:
                continue
            value = action.get(field)
            if allowed is str:
                if not isinstance(value, str):
                    return None
            elif value not in allowed:
                return None
    return actions


class State:
    """The reader's choices while intents apply: the decisions, merged (merge_decisions()), the
    Suggested sites level, and the dead ids kept by hand (MReorganizeProposal.hand_kept), with the
    review worked out from them, made again only once they change."""

    def __init__(self, make_review, proposal, decisions, level, hand_kept):
        self.make_review = make_review
        self.proposal = proposal
        self.decisions = decisions
        self.level = level
        self.hand_kept = list(hand_kept or [])
        self._review = None

    @property
    def review(self):
        if self._review is None:
            self._review = self.make_review(self.decisions, self.level, self.hand_kept)
        return self._review

    def change(self, changes):
        """Merge `changes`, which holds only what the intent changes, into the decisions."""
        merged = merge_decisions(self.decisions, changes, self.proposal)
        if merged != self.decisions:
            self.decisions = merged
            self._review = None

    def set_level(self, level):
        if level != self.level:
            self.level = level
            self._review = None

    def note_hand_kept(self, dead_id, value):
        """Record a dead site's own decision for Review.dead_kept_by_hand(): `value` is what was saved
        for it, None for its suggestion, which is never Keep."""
        kept = value == "keep"
        if kept and dead_id not in self.hand_kept:
            self.hand_kept.append(dead_id)
        elif not kept and dead_id in self.hand_kept:
            self.hand_kept.remove(dead_id)
        else:
            return
        self._review = None


def apply_intents(state, actions):
    """Apply each intent in `actions` (parse_actions()) in order to `state`, each against the review
    as the ones before it left it."""
    for action in actions:
        INTENTS[action["do"]](state, action)
    return state


# Moves


def toggle_move(state, action):
    """A move row's ✗, on either side, and a Final preview site's for a move: it turns the move down,
    so the site stays where it is, or, pressed, brings it back (Review.move_back_route()), with its
    new folder if that was turned down too (route(), _reopen_folder())."""
    review = state.review
    move = review.moves_by_id.get(action["id"])
    if move is None:
        return
    route_to = review.move_back_route(move) if review.move_turned_down(move) else "stay"
    route(state, {"id": move.id, "value": route_to})


def route(state, action):
    """All moves' Move, Both and Stay: Move clears both sides, so the site moves as proposed, Both
    makes a copy, and Stay turns the move down. A move brought back comes back to a folder that can
    take it (_release_refused_choice()) and reopens a new folder it needs (_reopen_folder())."""
    review = state.review
    move = review.moves_by_id.get(action["id"])
    if move is None:
        return
    changes = {"moves": {}}
    if action["value"] == "move":
        changes["moves"][move.id] = {"arrive": None, "leave": None}
    elif action["value"] == "both":
        changes["moves"][move.id] = {"arrive": True, "leave": False}
    else:
        changes["moves"][move.id] = {"arrive": False}
    if action["value"] != "stay":
        _release_refused_choice(state, move, changes["moves"][move.id])
        _reopen_folder(state, move, changes)
    state.change(changes)


def choose_folder(state, action):
    """The reader's choice of folder for a move, from its folder chooser
    (Review.folder_chooser_options()). The folder the site is in now keeps it there, the same as the
    move's ✗; the proposal's folder clears the choice; any other is saved as the decision's "to". A
    move that was turned down comes back, as a copy where it was one or its folder is locked to keep
    its sites (Review.move_back_route()). A folder the chooser doesn't offer the move changes
    nothing."""
    review = state.review
    move = review.moves_by_id.get(action["id"])
    if move is None:
        return
    folder_id = review.folder_ids.get(action["key"])
    option = next(
        (
            option
            for option in review.folder_chooser_options(move)
            if option["key"] == action["key"] or (folder_id is not None and option["folder_id"] == folder_id)
        ),
        None,
    )
    if option is None:
        return
    changes = {"moves": {}}
    if option["here"]:
        changes["moves"][move.id] = {"arrive": False, "to": None}
    else:
        sides = {}
        if review.move_turned_down(move):
            if review.move_back_route(move) == "both":
                sides = {"arrive": True, "leave": False}
            else:
                sides = {"arrive": None, "leave": None}
        # Any "to" the server keeps counts as the reader's own choice, so the proposal's folder is
        # always saved as no choice at all (apps/reorganize/decisions.py).
        proposed = option["folder_id"] == move.destination_id
        sides["to"] = None if proposed or option["key"] == move.entry.get("to") else option["key"]
        changes["moves"][move.id] = sides
        _reopen_folder(state, move, changes)
    state.change(changes)


def _release_refused_choice(state, move, sides):
    """A move brought back whose reader-chosen folder can no longer take it (a new folder since turned
    down, one now merged or removed away, or now locked: folder_choices() in plan.py) comes back to
    the proposal's folder instead, so bringing it back always does something."""
    review = state.review
    chosen = chosen_folder(move.entry, review.move_decision(move))
    if chosen is not None:
        can_choose = review.can_choose()
        if not can_choose(move.entry, chosen):
            sides["to"] = None
    return sides


def _reopen_folder(state, move, changes):
    """Accepting a site into a new folder that was rejected brings the folder back with just that
    site: the folder's create, and the creates of new folders around it, are approved again, and the
    other sites offered to those folders that had no answer are turned down. The folder is the one
    the site goes to with `changes`: the reader's choice when they keep one, else the proposal's."""
    review = state.review
    folders = review.data.get("folders") if isinstance(review.data.get("folders"), dict) else {}
    decision = dict(review.move_decision(move), **changes["moves"].get(move.id, {}))
    chosen = chosen_folder(move.entry, decision)
    key = move.entry.get("to") if chosen is None else chosen
    reopened, seen = set(), set()
    while _is_new_key(key) and key not in seen:
        seen.add(key)
        create = next(
            (
                op
                for op in review.ops
                if op["entry"].get("type") == "create" and op["entry"].get("folder") == key
            ),
            None,
        )
        if create is not None and state.decisions["ops"].get(create["id"]) is False:
            changes.setdefault("ops", {})[create["id"]] = None
            reopened.add(key)
        parent = folders.get(key)
        key = parent.get("parent") if isinstance(parent, dict) else None
    if not reopened:
        return
    # A site the reader sent to a folder of their own choosing isn't one of those offered here.
    for other in review.moves:
        other_decision = review.move_decision(other)
        if (
            other is move
            or other.entry.get("to") not in reopened
            or "arrive" in other_decision
            or other.id in changes["moves"]
            or chosen_folder(other.entry, other_decision) is not None
        ):
            continue
        changes["moves"][other.id] = {"arrive": False}


# Folder changes


def toggle_op(state, action):
    """A folder change's ✗ turns it down, or, pressed, approves it again. Rejecting a merge keeps its
    sites where they are, and approving it again lets them go, since a folder only merges once it is
    empty."""
    review = state.review
    op = review.ops_by_id.get(action["id"])
    if op is None:
        return
    reject = state.decisions["ops"].get(op["id"]) is not False
    changes = {"ops": {op["id"]: False if reject else None}, "moves": {}}
    entry = op["entry"]
    if entry.get("type") == "merge":
        for move in review.moves:
            if move.entry.get("from") != entry.get("folder") or move.entry.get("to") != entry.get("into"):
                continue
            decision = review.move_decision(move)
            # A site the reader sent to another folder no longer goes with the merge.
            chosen = chosen_folder(move.entry, decision)
            if chosen is not None and chosen != entry.get("into"):
                continue
            if reject and "arrive" not in decision:
                changes["moves"][move.id] = {"arrive": False}
            elif not reject and (decision.get("arrive") is False or decision.get("leave") is False):
                changes["moves"][move.id] = {"arrive": None, "leave": None}
    state.change(changes)


# Dead sites


def dead(state, action):
    """A dead site's choice. Pressing its suggested choice, or the choice it already has, clears its
    decision, so it goes back to the suggestion."""
    item = state.review.dead_by_id.get(action["id"])
    if item is None:
        return
    value = action["value"]
    back_to_suggestion = (
        value == item["entry"].get("suggest") or state.decisions["dead"].get(item["id"]) == value
    )
    decision = None if back_to_suggestion else value
    state.note_hand_kept(item["id"], decision)
    state.change({"dead": {item["id"]: decision}})


def toggle_dead(state, action):
    """A Final preview dead site's ✗: a muted site is kept by hand; a site kept by hand goes back to
    what the rest of its group is set to, or to its suggestion when they differ
    (Review.dead_restore_action())."""
    review = state.review
    item = review.dead_by_id.get(action["id"])
    if item is None:
        return
    if review.plan.dead[item["id"]]["action"] == "keep":
        value = review.dead_restore_action(item)
    else:
        value = "keep"
    decision = None if value == item["entry"].get("suggest") else value
    state.note_hand_kept(item["id"], decision)
    state.change({"dead": {item["id"]: decision}})


def dead_group(state, action):
    """A Dead sites segment sets every site of its group the review offers to the action. A site whose
    suggestion that is goes back to its suggestion, and a site that already has it is left alone. Its
    sites are then the switch's, not kept one by one."""
    review = state.review
    changes = {"dead": {}}
    for item in review.dead:
        dead_state = review.plan.dead[item["id"]]
        if item["group"] != action["group"] or not dead_state["offered"]:
            continue
        state.note_hand_kept(item["id"], None)
        if dead_state["action"] == action["value"]:
            continue
        changes["dead"][item["id"]] = (
            None if action["value"] == item["entry"].get("suggest") else action["value"]
        )
    state.change(changes)


# Suggested sites and icons


def toggle_add(state, action):
    """A suggested site's ✗ turns it down, and pressing the ✗ of one already turned down approves it
    again, which is where every suggestion starts."""
    if action["id"] not in state.review.adds_by_id:
        return
    rejected = state.decisions["adds"].get(action["id"]) is False
    state.change({"adds": {action["id"]: None if rejected else False}})


def toggle_icon(state, action):
    """A new icon's ✗ toggles it, as a suggested site's does (toggle_add()). Turned down, its folder
    keeps no icon."""
    if action["id"] not in state.review.icons_by_id:
        return
    rejected = state.decisions["icons"].get(action["id"]) is False
    state.change({"icons": {action["id"]: None if rejected else False}})


def level(state, action):
    """The Suggested sites switch: the level the review is worked out at, saved with the decisions.
    Sites past it leave every view and count, and their own decisions are kept for when they come
    back."""
    state.set_level(action["value"])


# Bulk choices


def bulk(state, action):
    """A card's bulk choice covers the rows of its section the filter shows (Review.bulk_rows()), in
    one change. The section is the choice's own. Each move row goes as its own ✗ would have it
    (toggle_move()): "reject" and "keep" turn down every move not yet turned down, "accept" and
    "let_go" bring back every one that is, and "decline" turns down the copies on offer."""
    review = state.review
    card = review.cards_by_folder.get(action["folder_id"])
    if card is None:
        return
    choice = action["choice"]
    filter_name = action.get("filter") or "all"
    section = BULK_SECTIONS[choice]
    if section == "suggested":
        changes = {"adds": {}}
        for add in review.bulk_rows(card, "suggested", filter_name):
            changes["adds"][add["id"]] = False if choice == "skip_all" else None
        state.change(changes)
        return
    bring_back = choice in ("accept", "let_go")
    changes = {"moves": {}}
    for move in review.bulk_rows(card, section, filter_name):
        if choice != "decline" and review.move_turned_down(move) != bring_back:
            continue
        if not bring_back:
            changes["moves"][move.id] = {"arrive": False}
            continue
        if review.move_back_route(move) == "both":
            sides = {"arrive": True, "leave": False}
        else:
            sides = {"arrive": None, "leave": None}
        changes["moves"][move.id] = _release_refused_choice(state, move, sides)
        _reopen_folder(state, move, changes)
    state.change(changes)


# The Final preview


def preview_change(state, action):
    """A Final preview site's ✗ (PreviewSite's `change`): pressed, it brings the change back;
    otherwise it turns the change down, the same decisions By folder's controls make. A site leaving
    more than one place ("moves", its removals' ids comma separated) has every removal turned down at
    once."""
    kind, item_id = action["kind"], action["id"]
    if kind == "move":
        toggle_move(state, {"id": item_id})
    elif kind == "moves":
        ids = [move_id for move_id in item_id.split(",") if move_id in state.review.moves_by_id]
        if ids:
            state.change({"moves": {move_id: {"arrive": False} for move_id in ids}})
    elif kind == "add":
        toggle_add(state, {"id": item_id})
    elif kind == "dead":
        toggle_dead(state, {"id": item_id})
    elif kind == "icon":
        toggle_icon(state, {"id": item_id})


INTENTS = {
    "toggle_move": toggle_move,
    "route": route,
    "choose_folder": choose_folder,
    "toggle_op": toggle_op,
    "dead": dead,
    "toggle_dead": toggle_dead,
    "dead_group": dead_group,
    "toggle_add": toggle_add,
    "toggle_icon": toggle_icon,
    "bulk": bulk,
    "preview_change": preview_change,
    "level": level,
}
