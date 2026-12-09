"""The endpoints the web Organize sites dialog calls to make, review, revise, apply and undo a
reorganization of the user's sites and folders, and the one the growth prompt that invites readers
into it reports to (prompt_event).

Every response is JSON. Success is {"code": 1, ...}. A refusal is {"code": -1, "reason": a machine
code}, which the dialog turns into a sentence in the reader's language, so no response carries
English text. Proposals go out as summary(), which leaves out the model's raw answer and the undo
snapshot. An id that names no proposal of the signed-in user's, or no proposal at all, is refused
with apply.NOT_FOUND.

A request with `scope` "team" acts on the team's folders and the team's one proposal, which its
owner and managers share (apps/reorganize/team_proposals.py), and anyone else is refused with
team_scope.NOT_ALLOWED. A team's proposal named by its id is found through the asker's seat, never
through who started it (_asked_proposal).
"""

import datetime
import functools
import json as standard_json

from bson import ObjectId
from django.contrib.auth.models import User
from django.http import HttpResponse
from django.views.decorators.http import require_http_methods
from kombu.exceptions import OperationalError
from pymongo import ReadPreference

from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.reorganize import (
    apply,
    decisions,
    intents,
    review,
    rollout,
    sites,
    tasks,
    team_proposals,
    team_scope,
    teams,
    usage,
)
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    DEFAULT_SITE_AMOUNT,
    FAILED,
    PROMPT_EVENTS,
    READY,
    REPLACED,
    SITE_AMOUNTS,
    UNDONE,
    WORKING,
    MReorganizeLocks,
    MReorganizePromptDay,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.plan import FolderTree, is_feed_id
from apps.rss_feeds.models import FeedData
from apps.team.models import TeamReorganization
from apps.team.reorganize import standing_undo
from apps.team.views import reorganization_undo_refused
from utils import json_functions as json
from utils import log as logging
from utils.languages import normalize_language
from utils.user_functions import ajax_login_required
from utils.view_functions import is_true

INVALID_LOCKS = "invalid_locks"  # a lock path is not a list of folder names
INVALID_DECISIONS = "invalid_decisions"  # the decisions are not a JSON object
INVALID_EVENT = "invalid_event"  # a growth prompt event that is not one of PROMPT_EVENTS

# Statuses whose summary carries the proposal and the decisions made on it.
REVIEWED_STATUSES = (READY, REPLACED, APPLYING, APPLIED, UNDONE)
APPLIED_STATUSES = (APPLYING, APPLIED, UNDONE)


def plain_json_view(view):
    """json_view (utils/json_functions.py) for this file's answers, which hold only dicts, lists,
    strings, numbers, booleans and None. json_view walks every value in Python to convert types
    these answers never hold before it encodes them, and for a review of a few thousand moves that
    walk costs more than working the review out. The standard library encodes them in C into the
    same JSON. An answer that holds anything else is encoded as json_view encodes it."""

    @functools.wraps(view)
    def wrap(request, *args, **kwargs):
        answer = view(request, *args, **kwargs)
        if not isinstance(answer, dict):
            return json.json_response(request, answer)
        answer = dict(answer)
        answer.setdefault("result", "ok")
        answer["authenticated"] = request.user.is_authenticated
        if request.user.is_authenticated:
            answer["user_id"] = request.user.pk
        try:
            content = standard_json.dumps(answer)
        except TypeError:
            content = json.json_encode(answer)
        return HttpResponse(content, content_type="application/json; charset=utf-8")

    return wrap


@ajax_login_required
@require_http_methods(["GET"])
@plain_json_view
def status(request):
    """Everything the dialog needs to open: the limits, the locks, what the setup screen shows of the
    reader's folders, and the current proposal, with "team_run", the team the user may reorganize as
    its owner or a manager, or None. With `scope` "team", the team's instead (_team_status).

    Opening the dialog makes the growth prompt that invites the reader into it moot, whichever client
    opened it, so this saves the prompt as seen (rollout.record_prompt_seen()). A "keep" lock saved by
    an earlier version of the dialog reads as locked in the setup and the review (review.read_locks()).
    The review carries the Final preview only when `preview` is 1 (_wants_preview())."""
    user = request.user
    if request.GET.get("scope") == team_scope.TEAM_SCOPE:
        return _team_status(user, preview=_wants_preview(request))
    rollout.record_prompt_seen(user)
    # Read first, since usage.limits() fails a run left working too long and current() should show it so.
    limits = _limits(user)
    current = MReorganizeProposal.current(user.pk)
    locks = MReorganizeLocks.for_user(user.pk)
    inputs = ReviewInputs(user, locks=locks, limits=limits)
    return {
        "code": 1,
        "limits": limits,
        "locks": locks,
        # views.py: with the team's band for someone on a team (ReviewInputs.setup).
        "setup": inputs.setup(),
        "proposal": summary(user, current, inputs, preview=_wants_preview(request)) if current else None,
        "team_run": team_proposals.team_run(user),
    }


def _team_status(user, preview=False):
    """What the dialog needs to open on the team's folders, for their owner or a manager: the user's
    limits; "tree", the team's folders as [{"path", "feed_ids", "left_out"}] in the order and shape
    the web's collect_tree() builds a person's (media/js/newsblur/reader/reader_organizer_ai.js), with
    left_out None for a folder a run covers, else why it does not (apps/reorganize/team_scope.py);
    "pinned_feed_ids", the sites in a folder a run does not cover, which no plan changes anywhere;
    "locks", the team's own; "setup", what the setup screen shows of the team's folders under them
    and the folders a run leaves out (TeamReviewInputs); "proposal", the team's one proposal, its
    review worked out on the team's folders; and "superseded_undo" (_superseded_undo). The team's
    folders and the user's seat are read at one moment (team_scope.read_team), and while a hand over
    moves the team's sites the status still shows them."""
    seat = team_scope.team_run_seat(user)
    if seat is None:
        return {"code": -1, "reason": team_scope.NOT_ALLOWED}
    limits = _limits(user)
    team_proposals.settle(seat.team_id, user)
    moment = team_scope.read_team(seat.team_id, user)
    if moment.seat is None:
        return {"code": -1, "reason": team_scope.NOT_ALLOWED}
    scope = moment.scope
    current = MReorganizeProposal.current_for_team(seat.team_id)
    locks = MReorganizeTeamLocks.for_team(seat.team_id)
    inputs = TeamReviewInputs(user, seat.team_id, scope=scope, team_locks=locks, limits=limits)
    return {
        "code": 1,
        "scope": team_scope.TEAM_SCOPE,
        "team_run": team_proposals.team_run(user),
        "limits": limits,
        "tree": _team_tree(scope),
        "pinned_feed_ids": sorted(scope.pinned),
        "locks": locks,
        "setup": review.setup(inputs.folders, inputs.setup_locks),
        "proposal": summary(user, current, inputs, preview=preview) if current else None,
        "superseded_undo": _superseded_undo(seat, current),
    }


def _superseded_undo(seat, current):
    """{"applied_by": {user_id, username} or None for an account deleted since, "date"} of the team's
    reorganization an apply of `current`, the team's ready proposal, would make impossible to undo,
    for the confirm screen to say so: the one an undo would take now (apps/team/reorganize.py
    standing_undo), which an apply leaves no longer the newest. None when there is none, and when
    `current` is not ready, since only a ready proposal is applied.

    views.py: one query, and only while the team's proposal is ready. The applied proposal's
    can_undo (_team_undo) needs the same query only while it is applied, so a status makes it once at
    most."""
    if current is None or current.status != READY:
        return None
    standing = standing_undo(seat.team)
    if standing is None:
        return None
    applied_by = (
        {"user_id": standing.actor_id, "username": standing.actor.username} if standing.actor else None
    )
    return {"applied_by": applied_by, "date": _iso(standing.created_date)}


def _team_tree(scope):
    """The team's folders in `scope` as [{"path", "feed_ids", "left_out"}], the top level folder
    first, each folder before the folders inside it."""
    tree = []

    def walk(items, path):
        folder_id = scope.folder_ids.get(tuple(path))
        row = {"path": path, "feed_ids": [], "left_out": scope.left_out.get(folder_id)}
        tree.append(row)
        for item in items:
            if isinstance(item, dict):
                for title, inner in item.items():
                    walk(inner, path + [title])
            else:
                row["feed_ids"].append(item)

    walk(scope.folders, [])
    return tree


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def save_locks(request):
    """Replace the user's locks with `keep` and `skip`, each a JSON list of folder paths, and answer
    with them, what the setup screen shows of the folders under them, and, when `proposal_id` names
    the user's ready proposal, its review worked out under them, with the Final preview when
    `preview` is 1.

    A path that names no folder the user has is dropped. Anything else that is not a list of
    folder names refuses the whole request.

    With `scope` "team" the locks are the team's (_save_team_locks), which only its owner and
    managers save, and anyone else is refused with team_scope.NOT_ALLOWED.
    """
    user = request.user
    seat = None
    if request.POST.get("scope") == team_scope.TEAM_SCOPE:
        seat = team_scope.team_run_seat(user)
        if seat is None:
            return {"code": -1, "reason": team_scope.NOT_ALLOWED}
    keep = _lock_paths(request.POST.get("keep"))
    skip = _lock_paths(request.POST.get("skip"))
    if keep is None or skip is None:
        return {"code": -1, "reason": INVALID_LOCKS}
    if seat is not None:
        return _save_team_locks(request, seat, keep, skip)

    paths = list(FolderTree.from_list(_stored_folders(user)).folder_keys().values())
    MReorganizeLocks.save_locks(
        user.pk,
        keep=[path for path in keep if path in paths],
        skip=[path for path in skip if path in paths],
    )
    locks = MReorganizeLocks.for_user(user.pk)
    logging.user(
        request,
        "~FBReorganize: locked ~SB%s~SN kept and ~SB%s~SN skipped folders"
        % (len(locks["keep"]), len(locks["skip"])),
    )
    inputs = ReviewInputs(user, locks=locks)
    # views.py: only the user's own proposal is worked out with the user's own locks; the team's
    # proposal takes the team's (_save_team_locks).
    proposal_doc, _seat, _refusal = _asked_proposal(request)
    return {
        "code": 1,
        "locks": locks,
        # views.py: no team band (ReviewInputs.setup) here, since a lock save reads no seat and a lock never
        # changes the team's folder: the web keeps the band it has (save_locks in reader_organizer_ai.js).
        "setup": review.setup(inputs.folders, inputs.locks),
        "review": (
            inputs.review_json(proposal_doc, preview=_wants_preview(request))
            if proposal_doc and proposal_doc.team_id is None and proposal_doc.status == READY
            else None
        ),
    }


def _save_team_locks(request, seat, keep, skip):
    """Replace the locks of the team `seat` holds a seat on as its owner or a manager, shared by all of them. A path
    that names no folder a team run covers (apps/reorganize/team_scope.py) is dropped, since every other folder is
    left alone by a run whatever its lock. The folders and the user's seat are read at one moment
    (team_scope.read_team). The answer carries what the setup screen shows of the team's folders under the new locks
    and, when `proposal_id` names the team's ready proposal, its review worked out under them, as save_locks() does
    for a person's own."""
    moment = team_scope.read_team(seat.team_id, request.user)
    if moment.seat is None:
        return {"code": -1, "reason": team_scope.NOT_ALLOWED}
    paths = moment.scope.covered_paths()
    MReorganizeTeamLocks.save_locks(
        seat.team_id,
        keep=[path for path in keep if path in paths],
        skip=[path for path in skip if path in paths],
    )
    locks = MReorganizeTeamLocks.for_team(seat.team_id)
    logging.user(
        request,
        "~FBReorganize: locked ~SB%s~SN kept and ~SB%s~SN skipped team folders"
        % (len(locks["keep"]), len(locks["skip"])),
    )
    inputs = TeamReviewInputs(request.user, seat.team_id, scope=moment.scope, team_locks=locks)
    proposal_doc = None
    if request.POST.get("proposal_id"):
        proposal_doc, _seat, _refusal = _asked_proposal(request)
    return {
        "code": 1,
        "locks": locks,
        "setup": review.setup(inputs.folders, inputs.setup_locks),
        "review": (
            inputs.review_json(proposal_doc, preview=_wants_preview(request))
            if proposal_doc and proposal_doc.team_id == seat.team_id and proposal_doc.status == READY
            else None
        ),
    }


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def propose(request):
    """Start a proposal at `level`, finding dead sites when `find_dead`, suggesting new sites when
    `find_sites`, `site_amount` of them a folder, splitting folders that would hold more than
    `max_folder_sites` sites (0 for no limit), with the user's `instructions`.

    With `scope` "team" it is a proposal of the team's folders, which sets aside the team's ready
    proposal only when `set_aside` is its id (apps/reorganize/team_proposals.py)."""
    user = request.user
    run = dict(
        level=request.POST.get("level"),
        find_dead=is_true(request.POST.get("find_dead")),
        instructions=request.POST.get("instructions", ""),
        language=_interface_language(request),
        find_sites=is_true(request.POST.get("find_sites")),
        site_amount=request.POST.get("site_amount"),
        max_folder_sites=request.POST.get("max_folder_sites"),
    )
    try:
        if request.POST.get("scope") == team_scope.TEAM_SCOPE:
            started = team_proposals.start_team_proposal(user, request.POST.get("set_aside"), **run)
        else:
            started = tasks.start_proposal(user, **run)
    except OperationalError:
        return {"code": -1, "reason": tasks.RUN_FAILED, "limits": _limits(user)}
    return _started_response(user, started)


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def save_decisions(request):
    """Apply `actions`, a JSON list of the reader's intents (apps/reorganize/intents.py), to a ready
    proposal's decisions, and answer with the decisions and the review they leave. Each intent
    applies against the review as the ones before it left it, and all of them are saved in one
    update.

    The form earlier web builds send is kept for browser tabs still running one: `decisions`, a JSON
    object of only what changed, merged into the proposal's decisions, and `site_amount`, the
    reader's level of suggested sites, saved when it is sent. A request with only the level may
    leave `decisions` out. The reader's choices about suggested sites are kept for every one,
    offered at that level or not, so one turned down stays turned down when the level drops and
    comes back up.

    A refusal of a ready proposal carries its review, so a client can drop what it showed ahead of
    the answer and show what is saved. Either review carries the Final preview when `preview` is 1.

    The answer carries "decisions_version", which every saved choice or level raises. On a team's
    proposal, whose review is worked out on the team's folders (TeamReviewInputs), it also records
    who saved, and the team's other owners and managers are told (apps/reorganize/team_proposals.py
    CHANGED). Choices on a team's proposal can be saved while a hand over moves the team, as they
    change nothing of it."""
    user = request.user
    proposal_doc, seat, refusal = _asked_proposal(request)
    if refusal:
        return {"code": -1, "reason": refusal}
    if "actions" in request.POST:
        return _save_intents(request, proposal_doc, seat)
    site_amount = request.POST.get("site_amount")
    if site_amount is not None and site_amount not in SITE_AMOUNTS:
        return {"code": -1, "reason": tasks.UNKNOWN_SITE_AMOUNT}
    raw = request.POST.get("decisions")
    try:
        changes = {} if site_amount is not None and not raw else json.decode(raw or "")
    except ValueError:
        changes = None
    if not isinstance(changes, dict):
        return _decisions_refusal(request, proposal_doc, INVALID_DECISIONS)
    refusal = team_proposals.settled_refusal(seat, proposal_doc, user) if seat is not None else None
    refusal = refusal or tasks.ready_refusal(proposal_doc)
    if refusal:
        return _decisions_refusal(request, proposal_doc, refusal)

    before = decisions.merge_decisions(proposal_doc.plain("decisions"), {}, proposal_doc.plain("proposal"))
    after = decisions.merge_decisions(
        proposal_doc.plain("decisions"), changes, proposal_doc.plain("proposal")
    )
    decided_by = user.pk if seat is not None else None
    if not MReorganizeProposal.change_decisions(proposal_doc.id, before, after, site_amount, decided_by):
        _reload_decisions(proposal_doc)
        return _decisions_refusal(request, proposal_doc, tasks.ready_refusal(proposal_doc) or apply.NOT_READY)
    _reload_decisions(proposal_doc)
    if seat is not None:
        team_proposals.tell_others(seat.team_id, proposal_doc.id, user, by=user)
    return {
        "code": 1,
        "decisions": _decisions(proposal_doc),
        "decisions_version": proposal_doc.decisions_version,
        "review": _review_inputs(user, proposal_doc).review_json(
            proposal_doc, preview=_wants_preview(request)
        ),
    }


def _save_intents(request, proposal_doc, seat):
    """save_decisions() for a request that sends `actions`. On a team's proposal, through `seat`, the
    intents work against the review of the team's folders, who saved is recorded and the team's other
    owners and managers are told, as for the form earlier web builds send."""
    user = request.user
    try:
        actions = intents.parse_actions(json.decode(request.POST.get("actions") or ""))
    except ValueError:
        actions = None
    if actions is None:
        return _decisions_refusal(request, proposal_doc, INVALID_DECISIONS)
    refusal = team_proposals.settled_refusal(seat, proposal_doc, user) if seat is not None else None
    refusal = refusal or tasks.ready_refusal(proposal_doc)
    if refusal:
        return _decisions_refusal(request, proposal_doc, refusal)

    make_review = _review_inputs(user, proposal_doc).review_maker(proposal_doc)
    before = _decisions(proposal_doc)
    level = review.suggest_level(proposal_doc.site_amount)
    hand_kept = proposal_doc.kept_by_hand()
    state = intents.apply_intents(
        intents.State(make_review, proposal_doc.plain("proposal"), before, level, hand_kept), actions
    )
    saved = MReorganizeProposal.change_decisions(
        proposal_doc.id,
        before,
        state.decisions,
        site_amount=state.level if state.level != proposal_doc.site_amount else None,
        decided_by=user.pk if seat is not None else None,
        kept_before=hand_kept,
        kept_after=state.hand_kept,
    )
    _reload_decisions(proposal_doc)
    if not saved:
        return _decisions_refusal(request, proposal_doc, tasks.ready_refusal(proposal_doc) or apply.NOT_READY)
    logging.user(request, "~FBReorganize: decided ~SB%s~SN intents" % len(actions))
    if seat is not None:
        team_proposals.tell_others(seat.team_id, proposal_doc.id, user, by=user)
    # What was saved is what the intents worked out, and its review is made already, unless another
    # request saved a change of its own meanwhile.
    saved_state = (
        _decisions(proposal_doc),
        review.suggest_level(proposal_doc.site_amount),
        proposal_doc.kept_by_hand(),
    )
    preview = _wants_preview(request)
    if saved_state == (state.decisions, state.level, sorted(state.hand_kept)):
        review_json = state.review.to_json(preview=preview)
    else:
        review_json = make_review(*saved_state).to_json(preview=preview)
    return {
        "code": 1,
        "decisions": saved_state[0],
        "decisions_version": proposal_doc.decisions_version,
        "review": review_json,
    }


def _reload_decisions(proposal_doc):
    """Read again what saving decisions (MReorganizeProposal.change_decisions()) or a concurrent
    apply or revision can have changed on a proposal: its choices with their version and who saved
    them last among it. The rest, the proposal itself among it, stays as read, since reading it
    again costs more than working out its review."""
    proposal_doc.reload(
        "status",
        "decisions",
        "site_amount",
        "hand_kept",
        "updated_date",
        "decisions_version",
        "decided_by",
        "decided_date",
    )


def _decisions_refusal(request, proposal_doc, reason):
    """A refusal to save decisions, with the review as it is saved while the proposal is ready."""
    refusal = {"code": -1, "reason": reason}
    if proposal_doc.status == READY:
        refusal["review"] = _review_inputs(request.user, proposal_doc).review_json(
            proposal_doc, preview=_wants_preview(request)
        )
    return refusal


def _wants_preview(request):
    """Whether a request asks for the review's Final preview, which names every site the reader
    follows and is the largest part of the review after the moves. A client sends `preview=1` while
    it shows that view (apps/reorganize/review.py Review.to_json())."""
    return (request.GET.get("preview") or request.POST.get("preview")) == "1"


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def revise(request):
    """Start a revision of a ready proposal as `request`, the user's own words, asks. Any owner or
    manager of a team may revise the team's proposal (apps/reorganize/team_proposals.py)."""
    user = request.user
    proposal_doc, seat, refusal = _asked_proposal(request)
    if refusal:
        return {"code": -1, "reason": refusal}
    try:
        if seat is not None:
            started = team_proposals.start_team_revision(
                user, seat, proposal_doc, request.POST.get("request", "")
            )
        else:
            started = tasks.start_revision(user, proposal_doc, request.POST.get("request", ""))
    except OperationalError:
        return {"code": -1, "reason": tasks.RUN_FAILED, "limits": _limits(user)}
    return _started_response(user, started)


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def apply_proposal(request):
    """Apply a ready proposal with its stored decisions, and answer with its summary, the folders,
    what the setup screen shows of them now (Start over leads there), and the limits. A team's
    proposal is applied to the team's folders by its owner or any manager (apps/team/reorganize.py),
    with `decisions_version`, the one the dialog shows: one the proposal's choices changed since is
    refused team_proposals.DECISIONS_CHANGED, with the proposal as it is now for the dialog to draw
    again. Its setup is the team's folders' (TeamReviewInputs)."""
    user = request.user
    proposal_doc, seat, refusal = _asked_proposal(request)
    if refusal:
        return {"code": -1, "reason": refusal}
    refusal = team_proposals.settled_refusal(seat, proposal_doc, user) if seat is not None else None
    if refusal:
        return {"code": -1, "reason": refusal, "limits": _limits(user)}
    if proposal_doc.status == REPLACED:
        return {"code": -1, "reason": REPLACED}

    applied = apply.apply_proposal(
        user, proposal_doc, seat=seat, decisions_version=request.POST.get("decisions_version")
    )
    if applied["code"] != apply.APPLIED_CODE:
        refused = {"code": -1, "reason": applied["code"], "limits": _limits(user)}
        if applied["code"] == team_proposals.DECISIONS_CHANGED:
            proposal_doc.reload()
            refused["proposal"] = summary(user, proposal_doc)
        return refused
    proposal_doc.reload()
    logging.user(request, "~FBReorganize: applied a ~SB%s~SN proposal" % proposal_doc.level)
    inputs = _review_inputs(user, proposal_doc)
    return {
        "code": 1,
        "proposal": summary(user, proposal_doc, inputs),
        "folders": applied["folders"],
        # views.py: with the team's band for someone on a team (ReviewInputs.setup).
        "setup": inputs.setup(),
        "limits": _limits(user),
    }


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def undo_proposal(request):
    """Put back what an applied proposal changed, and answer with its summary, the folders, and what
    the setup screen, where the dialog goes next, shows of them now. A team's proposal is undone by
    its owner or any manager through the team's undo of its record (apps/team/reorganize.py
    undo_team_proposal), which answers as POST /team/undo_reorganize does: a refusal with its message
    (apps/team/views.py reorganization_undo_refused), and once undone the counts it adds to the
    proposal and the folders (put_back, replaced, left, left_items, renamed), with the setup of the
    team's folders (TeamReviewInputs).
    """
    user = request.user
    proposal_doc, seat, refusal = _asked_proposal(request)
    if refusal:
        return {"code": -1, "reason": refusal}

    undone = apply.undo_proposal(user, proposal_doc, seat=seat)
    if undone["code"] != apply.UNDONE_CODE:
        if seat is not None:
            return reorganization_undo_refused(undone["code"])
        return {"code": -1, "reason": undone["code"]}
    proposal_doc.reload()
    logging.user(request, "~FBReorganize: undid a ~SB%s~SN proposal" % proposal_doc.level)
    inputs = _review_inputs(user, proposal_doc)
    return {
        "code": 1,
        "proposal": summary(user, proposal_doc, inputs),
        "folders": undone["folders"],
        # views.py: with the team's band for someone on a team (ReviewInputs.setup).
        "setup": inputs.setup(),
        **undone.get("outcome", {}),
    }


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def prompt_event(request):
    """Count what became of the growth prompt that invites the reader into Reorganize with AI
    (media/js/newsblur/reader/reader_growth_prompts.js): `event` is one of PROMPT_EVENTS, counted on
    today's MReorganizePromptDay under the reader's plan."""
    event = request.POST.get("event")
    if event not in PROMPT_EVENTS:
        return {"code": -1, "reason": INVALID_EVENT}
    plan = usage.ARCHIVE_PLAN if usage.archive_readers([request.user.pk]) else usage.OTHER_PLAN
    MReorganizePromptDay.count(rollout.today(), event, plan)
    if event == "shown":
        # The apps show the prompt and need no preference call of their own to keep it from showing
        # again, as the web's record_organize_seen makes.
        rollout.record_prompt_seen(request.user)
    return {"code": 1}


def summary(user, proposal_doc, inputs=None, preview=False):
    """What the dialog shows of one proposal. Site titles and icons are left out, since the web
    client already has every subscription by feed id, except for the suggested sites the reader
    does not follow yet, which "suggested_feeds" describes. "failed_revision" is the proposal's
    latest revision that failed (_failed_revision), so the dialog can say why however it learns of
    the failure.

    What every client shows is worked out here too (apps/reorganize/review.py): "review" for a
    ready proposal, "progress_steps" for one still working, and "applied" for one applied, being
    applied or undone. `inputs` is the ReviewInputs of the request, when it has them already, and a
    team's proposal's are the team's folders' (TeamReviewInputs). The review carries the Final
    preview only with `preview` (_wants_preview()).

    On a team the room for suggested sites is only the limits' sites_left, one number about the
    whole team (usage.sites_left), and nothing here counts it site by site. An applied proposal's
    result names each suggested site the apply left out for want of room. A team's proposal also
    says who made it, revised it, decided on it last and applied it (_team_fields), by username,
    whether they are still on the team or not."""
    can_undo = proposal_doc.status in (APPLYING, APPLIED) and apply.undo_refusal(user, proposal_doc) is None
    data = {
        "id": str(proposal_doc.id),
        "status": proposal_doc.status,
        "level": proposal_doc.level,
        "find_dead": bool(proposal_doc.find_dead),
        "find_sites": bool(proposal_doc.find_sites),
        "site_amount": proposal_doc.site_amount or DEFAULT_SITE_AMOUNT,
        "max_folder_sites": proposal_doc.folder_size(),
        "instructions": proposal_doc.instructions or "",
        "progress": proposal_doc.progress or None,
        "error": proposal_doc.error or None,
        "created_date": _iso(proposal_doc.created_date),
        "request_id": proposal_doc.request_id,
        "revises": str(proposal_doc.revises) if proposal_doc.revises else None,
        "revision_request": proposal_doc.revision_request or None,
        "sites": (proposal_doc.stats or {}).get("sites"),
        "can_undo": can_undo,
        "undo_until": None,
        "failed_revision": _failed_revision(proposal_doc),
    }
    if proposal_doc.status in REVIEWED_STATUSES:
        data["proposal"] = proposal_doc.plain("proposal")
        data["decisions"] = _decisions(proposal_doc)
        data["suggested_feeds"] = suggested_feeds(user, proposal_doc.plain("proposal"))
    if proposal_doc.status == WORKING:
        inputs = inputs or _review_inputs(user, proposal_doc)
        data["progress_steps"] = review.progress_steps(
            data, review.setup(inputs.folders, inputs.setup_locks)["sites_sent"]
        )
    if proposal_doc.status == READY:
        inputs = inputs or _review_inputs(user, proposal_doc)
        data["review"] = inputs.review_json(proposal_doc, described=data["suggested_feeds"], preview=preview)
    if proposal_doc.status in APPLIED_STATUSES:
        data["result"] = proposal_doc.result or None
        data["applied_date"] = _iso(proposal_doc.applied_date)
        if can_undo:
            data["undo_until"] = _iso(proposal_doc.applied_date + datetime.timedelta(days=apply.UNDO_DAYS))
        inputs = inputs or _review_inputs(user, proposal_doc)
        data["applied"] = review.applied(
            proposal_doc.plain("proposal"),
            data["decisions"],
            proposal_doc.result,
            inputs.sites,
            data["suggested_feeds"],
        )
    if proposal_doc.team_id is not None:
        data.update(_team_fields(user, proposal_doc))
    return data


def _team_fields(user, proposal_doc):
    """What a team's proposal adds to its summary: scope and team_id; made_by, {user_id, username}
    of its starter, and made_date, when the first proposal was made, both kept through every
    revision (MReorganizeProposal.made_date), made_date None for a revision stored before revisions
    kept it; revised_by and revised_date, who asked for a revision and when, None for a first
    proposal; decided_by, who saved a choice on it last; decisions_version; applied_by;
    reorganization_id; can_undo and undo_until (_team_undo); and undone_by, undone_date and
    undo_outcome (_team_undone). Each person is named in one query, or None for an account deleted
    since."""
    revised = proposal_doc.revises is not None
    user_ids = {
        proposal_doc.started_by,
        proposal_doc.user_id if revised else None,
        proposal_doc.decided_by,
        proposal_doc.applied_by,
    } - {None}
    names = dict(User.objects.filter(pk__in=user_ids).values_list("pk", "username")) if user_ids else {}

    def named(user_id):
        return {"user_id": user_id, "username": names[user_id]} if user_id in names else None

    undo_until = _team_undo(user, proposal_doc)
    return {
        "scope": team_scope.TEAM_SCOPE,
        "team_id": proposal_doc.team_id,
        "made_by": named(proposal_doc.started_by),
        "made_date": _iso(proposal_doc.made_date()),
        "revised_by": named(proposal_doc.user_id) if revised else None,
        "revised_date": _iso(proposal_doc.created_date) if revised else None,
        "decided_by": named(proposal_doc.decided_by),
        "decisions_version": proposal_doc.decisions_version or 0,
        "applied_by": named(proposal_doc.applied_by),
        "reorganization_id": proposal_doc.reorganization_id,
        "can_undo": undo_until is not None,
        "undo_until": _iso(undo_until),
        **_team_undone(proposal_doc),
    }


def _team_undone(proposal_doc):
    """{"undone_by", "undone_date", "undo_outcome"} of an undone team proposal, as the team's record
    of its apply keeps them (TeamReorganization in apps/team/models.py), so the undone screen reads
    the same however it is opened: who undid it, {user_id, username} or None for an account deleted
    since; when; and the outcome the undo answered with, {put_back, replaced, left, left_items,
    renamed}. All None for any other proposal, and once the record is gone.

    views.py: one query, only for an undone proposal with a record, which reads those columns and the
    undoer's username and never the record's before or changes."""
    nothing = {"undone_by": None, "undone_date": None, "undo_outcome": None}
    if proposal_doc.status != UNDONE or proposal_doc.reorganization_id is None:
        return nothing
    record = (
        TeamReorganization.objects.filter(
            pk=proposal_doc.reorganization_id, team_id=proposal_doc.team_id, undone_date__isnull=False
        )
        .values("undone_date", "undone_by_id", "undone_by__username", "outcome")
        .first()
    )
    if record is None:
        return nothing
    undone_by = None
    if record["undone_by_id"] is not None:
        undone_by = {"user_id": record["undone_by_id"], "username": record["undone_by__username"]}
    return {
        "undone_by": undone_by,
        "undone_date": _iso(record["undone_date"]),
        "undo_outcome": record["outcome"],
    }


def _team_undo(user, proposal_doc):
    """When the team's record of `proposal_doc`'s apply runs out (TeamReorganization.expire_date in
    apps/team/models.py) while `user` could undo it now, or None. That is while it is applied, `user`
    holds the owner's or a manager's seat on its team, and its record is the reorganization an undo of
    the team's folders would take (apps/team/reorganize.py standing_undo): kept, not undone, within its
    days, the team's newest not undone, and applied under the team's owner now. So once it is undone,
    out of days, superseded by a later apply, applied before a hand over or its record is deleted,
    can_undo is false and undo_until None, and a client never offers an Undo the undo would refuse or
    counts down to one. It is advice, read without the team row lock: the undo asks again under it.

    views.py: one query, and only for an applied proposal with a record. The seat is the one the
    request has read (team_scope.team_run_seat), which every request that shows a team's proposal
    reads first, and the team's owner comes with it."""
    if proposal_doc.reorganization_id is None or proposal_doc.status not in (APPLYING, APPLIED):
        return None
    seat = team_scope.team_run_seat(user)
    if seat is None or seat.team_id != proposal_doc.team_id:
        return None
    standing = standing_undo(seat.team)
    if standing is None or standing.pk != proposal_doc.reorganization_id:
        return None
    return standing.expire_date


class ReviewInputs:
    """What the review of a user's proposal is worked out from besides the proposal itself, read
    once a request as it is first needed: the stored folders with only the sites the user follows,
    as every client's folder list holds them; the locks as the dialog reads them
    (review.read_locks()); the subscriptions, {feed id: {"title", "active"}}; and the limits
    (usage.limits())."""

    def __init__(self, user, locks=None, limits=None):
        self.user = user
        self._locks = locks
        self._limits = limits

    @property
    def sites(self):
        if "_sites" not in self.__dict__:
            rows = UserSubscription.objects.filter(user=self.user).values_list(
                "feed_id", "user_title", "feed__feed_title", "active"
            )
            self._sites = {
                feed_id: {"title": user_title or feed_title or "", "active": active}
                for feed_id, user_title, feed_title, active in rows
            }
        return self._sites

    @property
    def folders(self):
        if "_folders" not in self.__dict__:
            self._folders = _followed_folders(_stored_folders(self.user), self.sites)
        return self._folders

    @property
    def locks(self):
        if self._locks is None:
            self._locks = MReorganizeLocks.for_user(self.user.pk)
        return review.read_locks(self._locks)

    @property
    def limits(self):
        if self._limits is None:
            self._limits = usage.limits(self.user)
        return self._limits

    @property
    def setup_locks(self):
        """The locks as the setup screen shows them (review.setup()): the reader's own are read so
        already (locks)."""
        return self.locks

    def setup(self):
        """What the setup screen shows of the reader's folders (review.setup()), with, for someone on a
        team, "team_folder", the team's top level folder as their feed list shows it
        (teams.setup_team_folder), which no row, count or lock of the setup holds. views.py: an account
        on no team gets review.setup() as it is, and the seat it reads is the one the request has read
        already."""
        shown = review.setup(self.folders, self.setup_locks)
        team_folder = teams.setup_team_folder(self.user, self.folders)
        if team_folder is not None:
            shown["team_folder"] = team_folder
        return shown

    def review_maker(self, proposal_doc, described=None):
        """A function of (decisions, level, hand_kept) that works out the review of `proposal_doc`
        with them."""
        if described is None:
            described = suggested_feeds(self.user, proposal_doc.plain("proposal"))

        def make_review(proposal_decisions, level, hand_kept):
            return review.Review(
                proposal_doc.plain("proposal"),
                proposal_decisions,
                level,
                hand_kept,
                self.folders,
                self.locks,
                self.sites,
                described,
                self.limits,
            )

        return make_review

    def review_json(self, proposal_doc, described=None, preview=False):
        """The review of a ready proposal with its saved decisions, as summary() sends it, with the
        Final preview when `preview`."""
        make_review = self.review_maker(proposal_doc, described)
        return make_review(
            _decisions(proposal_doc),
            review.suggest_level(proposal_doc.site_amount),
            proposal_doc.kept_by_hand(),
        ).to_json(preview=preview)


def _followed_folders(folders, sites):
    """The stored folders with only the sites in `sites`, the ones the user follows, which is what
    every client's folder list holds."""
    followed = []
    for item in folders if isinstance(folders, list) else []:
        if isinstance(item, dict):
            followed.append({name: _followed_folders(children, sites) for name, children in item.items()})
        elif is_feed_id(item) and item in sites:
            followed.append(item)
    return followed


class TeamReviewInputs(ReviewInputs):
    """ReviewInputs for a team's proposal, which a team's run made from the team's folders and which
    its apply runs on them, so its review is worked out on them too, by the same rules
    (apps/reorganize/review.py): the team's folders as a run reads them (team_scope.TeamRunScope,
    read at one moment by team_scope.read_team when first needed), with only the sites the account
    that holds them follows; the sites described from that account, as a run describes them; the
    locks the run works with (TeamRunScope.locks), the team's own keep and skip locks as they are
    saved, every folder a run leaves out under skip and the sites they hold pinned; and the asker's
    limits, whose sites_left is the team's room (usage.sites_left). A team that is gone has no
    folders and no sites."""

    def __init__(self, user, team_id, scope=None, team_locks=None, limits=None):
        super().__init__(user, limits=limits)
        self.team_id = team_id
        self._scope = scope
        self._team_locks = team_locks

    @property
    def scope(self):
        if self._scope is None:
            self._scope = team_scope.read_team(self.team_id, self.user).scope
        return self._scope

    @property
    def sites(self):
        if "_sites" not in self.__dict__:
            scope = self.scope
            rows = []
            if scope is not None and scope.feed_ids:
                rows = UserSubscription.objects.filter(
                    user_id=scope.holder_id, feed_id__in=scope.feed_ids
                ).values_list("feed_id", "user_title", "feed__feed_title", "active")
            self._sites = {
                feed_id: {"title": user_title or feed_title or "", "active": active}
                for feed_id, user_title, feed_title, active in rows
            }
        return self._sites

    @property
    def folders(self):
        if "_folders" not in self.__dict__:
            scope = self.scope
            self._folders = _followed_folders(scope.folders if scope is not None else [], self.sites)
        return self._folders

    @property
    def locks(self):
        if "_run_locks" not in self.__dict__:
            if self._team_locks is None:
                self._team_locks = MReorganizeTeamLocks.for_team(self.team_id)
            scope = self.scope
            # A team that is gone has no folders to lock.
            self._run_locks = scope.locks(self._team_locks) if scope is not None else {"keep": [], "skip": []}
        return self._run_locks

    @property
    def setup_locks(self):
        """The run's locks as the setup screen shows them: a team's "keep" lock is a folder locked of its
        own there, as every lock is (review.read_locks()), while the review keeps it a "keep" lock."""
        return review.read_locks(self.locks)

    def setup(self):
        """What the setup screen shows of the team's folders: they are the run's own, so no band."""
        return review.setup(self.folders, self.setup_locks)


def _review_inputs(user, proposal_doc):
    """The ReviewInputs `proposal_doc`'s review is worked out from: its team's folders for a team's
    proposal (TeamReviewInputs), else the user's own."""
    if proposal_doc is not None and proposal_doc.team_id is not None:
        return TeamReviewInputs(user, proposal_doc.team_id)
    return ReviewInputs(user)


def _failed_revision(proposal_doc):
    """{"id", "error", "request", "finished_date"} for the newest revision of `proposal_doc` that
    failed, or None. A revision that succeeds replaces the proposal it revises, so the proposal the
    dialog shows is only ever named by revisions that failed or are still working. A team's
    proposal may be revised by any of its owner and managers, so its revisions are the team's."""
    if proposal_doc.team_id is not None:
        owner = {"team_id": proposal_doc.team_id}
    else:
        owner = {"user_id": proposal_doc.user_id}
    failed = (
        MReorganizeProposal.objects(revises=proposal_doc.id, status=FAILED, **owner)
        .read_preference(ReadPreference.PRIMARY)
        .order_by("-created_date", "-id")
        .first()
    )
    if failed is None:
        return None
    return {
        "id": str(failed.id),
        "error": failed.error or None,
        "request": failed.revision_request or "",
        # A run failed as stale (apps/reorganize/usage.py) has no finished_date, since it never
        # finished its work, but updated_date is when it was failed, and a failed run is never
        # updated after.
        "finished_date": _iso(failed.finished_date or failed.updated_date),
    }


def suggested_feeds(user, proposal):
    """{feed id: what the dialog shows of a site} for every site the proposal's "adds" suggest.

    The keys are the names the web client's feed models use, so $.favicon in
    media/js/vendor/jquery.newsblur.js draws one's icon as it draws a subscription's. "address" is
    the hostname the model was shown (apps/reorganize/sites.py). A site that no longer exists is
    left out, and so is one that subscribing would now refuse, by the checks an apply makes of each
    site (available_feeds() in apps/reorganize/apply.py), so the dialog never shows a site an apply
    could not add. The plan's site limit and sites the user follows already are not checked here.
    """
    feed_ids = [
        entry.get("feed_id") for entry in (proposal or {}).get("adds") or [] if isinstance(entry, dict)
    ]
    feed_ids = [feed_id for feed_id in feed_ids if is_feed_id(feed_id)]
    if not feed_ids:
        return {}
    feeds = apply.available_feeds(user, feed_ids)
    taglines = dict(FeedData.objects.filter(feed_id__in=list(feeds)).values_list("feed_id", "feed_tagline"))
    described = {}
    for feed in feeds.values():
        described[str(feed.pk)] = {
            "id": feed.pk,
            "feed_title": feed.feed_title,
            "feed_link": feed.feed_link or "",
            "address": sites._address({"feed_link": feed.feed_link, "feed_address": feed.feed_address}),
            "tagline": sites._text(taglines.get(feed.pk), sites.TAGLINE_LIMIT),
            "num_subscribers": feed.num_subscribers,
            "average_stories_per_month": feed.average_stories_per_month,
            "favicon_url": feed.favicon_url,
            "favicon_color": feed.favicon_color,
        }
    return described


def _started_response(user, started):
    """The response to a start. A refusal carries next_date, when its limit next lets one start or
    None, since limits shows that date only for first proposals and a revision has its own ceiling
    (usage.DAILY_REVISIONS). It carries "limit" too, the size of that ceiling for a "daily_revisions"
    refusal, so the dialog keeps no copy of it, and None for any other refusal. A team's run refused
    while one works also carries "running_by", and one refused while a ready proposal waits carries
    that "proposal" (apps/reorganize/team_proposals.py), shown from the team's folders as the start read them.
    """
    scope = started.get("scope")
    inputs = TeamReviewInputs(user, scope.team_id, scope=scope) if scope is not None else None
    if started["code"] != tasks.STARTED:
        refusal = {
            "code": -1,
            "reason": started["code"],
            "next_date": _iso(started.get("next_date")),
            "limit": started.get("limit"),
            "limits": _limits(user),
        }
        if "running_by" in started:
            refusal["running_by"] = started["running_by"]
        if "waiting" in started:
            refusal["proposal"] = summary(user, started["waiting"], inputs)
        return refusal
    return {"code": 1, "proposal": summary(user, started["proposal"], inputs), "limits": _limits(user)}


def _asked_proposal(request):
    """(the proposal named by `proposal_id`, the seat through which the signed-in user may act on it,
    None) for a team's proposal, (the proposal, None, None) for the user's own, or (None, None, a
    refusal). A team's proposal is found through the user's seat, read on this request, whoever
    started it, and refused team_scope.NOT_ALLOWED to a member of its team and apply.NOT_FOUND to
    anyone else (apps/reorganize/team_proposals.py seat_for). Anyone else's own proposal, or none at
    all, is apply.NOT_FOUND."""
    proposal_id = request.POST.get("proposal_id") or ""
    if not ObjectId.is_valid(proposal_id):
        return None, None, apply.NOT_FOUND
    proposal_doc = MReorganizeProposal.objects(id=proposal_id).read_preference(ReadPreference.PRIMARY).first()
    if proposal_doc is None:
        return None, None, apply.NOT_FOUND
    if proposal_doc.team_id is None:
        if proposal_doc.user_id != request.user.pk:
            return None, None, apply.NOT_FOUND
        return proposal_doc, None, None
    seat, refusal = team_proposals.seat_for(request.user, proposal_doc)
    if refusal:
        return None, None, refusal
    return proposal_doc, seat, None


def _decisions(proposal_doc):
    """The stored decisions in all three sections, holding only choices about the proposal's items."""
    return decisions.merge_decisions(proposal_doc.plain("decisions"), {}, proposal_doc.plain("proposal"))


def _lock_paths(value):
    """The folder paths in a JSON list, or None unless every path is a list of non-empty names."""
    try:
        paths = json.decode(value or "[]")
    except ValueError:
        return None
    if not isinstance(paths, list):
        return None
    for path in paths:
        if not (isinstance(path, list) and path and all(isinstance(name, str) and name for name in path)):
            return None
    return paths


def _limits(user):
    limits = usage.limits(user)
    return dict(limits, next_date=_iso(limits["next_date"]))


def _interface_language(request):
    """The language the reader's interface is in, which apps/profile/language.py resolves on every
    request from their choice or their browser."""
    language = normalize_language(getattr(request, "LANGUAGE_CODE", None))
    return language if language and language != "auto" else "en"


def _stored_folders(user):
    folders = UserSubscriptionFolders.objects.filter(user=user).values_list("folders", flat=True).first()
    if not folders:
        return []
    return json.decode(folders)


def _iso(moment):
    """A naive UTC date as ISO 8601 with its time zone, which every browser parses the same way."""
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ") if moment else None
