"""The endpoints the web Organize sites dialog calls to make, review, revise, apply and undo a
reorganization of the user's sites and folders, and the one the growth prompt that invites readers
into it reports to (prompt_event).

Every response is JSON. Success is {"code": 1, ...}. A refusal is {"code": -1, "reason": a machine
code}, which the dialog turns into a sentence in the reader's language, so no response carries
English text. Proposals go out as summary(), which leaves out the model's raw answer and the undo
snapshot. An id that names no proposal of the signed-in user's, or no proposal at all, is refused
with apply.NOT_FOUND.
"""

import datetime
import functools
import json as standard_json

from bson import ObjectId
from django.http import HttpResponse
from django.views.decorators.http import require_http_methods
from kombu.exceptions import OperationalError
from pymongo import ReadPreference

from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.reorganize import apply, decisions, intents, review, rollout, sites, tasks, usage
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
)
from apps.reorganize.plan import FolderTree, is_feed_id
from apps.rss_feeds.models import FeedData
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
    reader's folders, and the current proposal.

    Opening the dialog makes the growth prompt that invites the reader into it moot, whichever client
    opened it, so this saves the prompt as seen (rollout.record_prompt_seen()). A "keep" lock saved by
    an earlier version of the dialog reads as locked in the setup and the review (review.read_locks()).
    The review carries the Final preview only when `preview` is 1 (_wants_preview())."""
    user = request.user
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
        "setup": review.setup(inputs.folders, inputs.locks),
        "proposal": summary(user, current, inputs, preview=_wants_preview(request)) if current else None,
    }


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
    """
    user = request.user
    keep = _lock_paths(request.POST.get("keep"))
    skip = _lock_paths(request.POST.get("skip"))
    if keep is None or skip is None:
        return {"code": -1, "reason": INVALID_LOCKS}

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
    proposal_doc = _users_proposal(request)
    return {
        "code": 1,
        "locks": locks,
        "setup": review.setup(inputs.folders, inputs.locks),
        "review": (
            inputs.review_json(proposal_doc, preview=_wants_preview(request))
            if proposal_doc and proposal_doc.status == READY
            else None
        ),
    }


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def propose(request):
    """Start a proposal at `level`, finding dead sites when `find_dead`, suggesting new sites when
    `find_sites`, `site_amount` of them a folder, splitting folders that would hold more than
    `max_folder_sites` sites (0 for no limit), with the user's `instructions`."""
    user = request.user
    try:
        started = tasks.start_proposal(
            user,
            request.POST.get("level"),
            is_true(request.POST.get("find_dead")),
            request.POST.get("instructions", ""),
            _interface_language(request),
            find_sites=is_true(request.POST.get("find_sites")),
            site_amount=request.POST.get("site_amount"),
            max_folder_sites=request.POST.get("max_folder_sites"),
        )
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
    the answer and show what is saved. Either review carries the Final preview when `preview` is 1."""
    proposal_doc = _users_proposal(request)
    if proposal_doc is None:
        return {"code": -1, "reason": apply.NOT_FOUND}
    if "actions" in request.POST:
        return _save_intents(request, proposal_doc)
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
    refusal = tasks.ready_refusal(proposal_doc)
    if refusal:
        return _decisions_refusal(request, proposal_doc, refusal)

    before = decisions.merge_decisions(proposal_doc.plain("decisions"), {}, proposal_doc.plain("proposal"))
    after = decisions.merge_decisions(
        proposal_doc.plain("decisions"), changes, proposal_doc.plain("proposal")
    )
    if not MReorganizeProposal.change_decisions(proposal_doc.id, before, after, site_amount):
        _reload_decisions(proposal_doc)
        return _decisions_refusal(request, proposal_doc, tasks.ready_refusal(proposal_doc) or apply.NOT_READY)
    _reload_decisions(proposal_doc)
    return {
        "code": 1,
        "decisions": _decisions(proposal_doc),
        "review": ReviewInputs(request.user).review_json(proposal_doc, preview=_wants_preview(request)),
    }


def _save_intents(request, proposal_doc):
    """save_decisions() for a request that sends `actions`."""
    user = request.user
    try:
        actions = intents.parse_actions(json.decode(request.POST.get("actions") or ""))
    except ValueError:
        actions = None
    if actions is None:
        return _decisions_refusal(request, proposal_doc, INVALID_DECISIONS)
    refusal = tasks.ready_refusal(proposal_doc)
    if refusal:
        return _decisions_refusal(request, proposal_doc, refusal)

    make_review = ReviewInputs(user).review_maker(proposal_doc)
    before = _decisions(proposal_doc)
    level = review.suggest_level(proposal_doc.site_amount)
    hand_kept = list(proposal_doc.hand_kept or [])
    state = intents.apply_intents(
        intents.State(make_review, proposal_doc.plain("proposal"), before, level, hand_kept), actions
    )
    saved = MReorganizeProposal.change_decisions(
        proposal_doc.id,
        before,
        state.decisions,
        site_amount=state.level if state.level != proposal_doc.site_amount else None,
        hand_kept=state.hand_kept if state.hand_kept != hand_kept else None,
    )
    _reload_decisions(proposal_doc)
    if not saved:
        return _decisions_refusal(request, proposal_doc, tasks.ready_refusal(proposal_doc) or apply.NOT_READY)
    logging.user(request, "~FBReorganize: decided ~SB%s~SN intents" % len(actions))
    # What was saved is what the intents worked out, and its review is made already, unless another
    # request saved a change of its own meanwhile.
    saved_state = (
        _decisions(proposal_doc),
        review.suggest_level(proposal_doc.site_amount),
        list(proposal_doc.hand_kept or []),
    )
    preview = _wants_preview(request)
    if saved_state == (state.decisions, state.level, state.hand_kept):
        review_json = state.review.to_json(preview=preview)
    else:
        review_json = make_review(*saved_state).to_json(preview=preview)
    return {"code": 1, "decisions": saved_state[0], "review": review_json}


def _reload_decisions(proposal_doc):
    """Read again what saving decisions (MReorganizeProposal.change_decisions()) or a concurrent
    apply or revision can have changed on a proposal. The rest, the proposal itself among it, stays
    as read, since reading it again costs more than working out its review."""
    proposal_doc.reload("status", "decisions", "site_amount", "hand_kept", "updated_date")


def _decisions_refusal(request, proposal_doc, reason):
    """A refusal to save decisions, with the review as it is saved while the proposal is ready."""
    refusal = {"code": -1, "reason": reason}
    if proposal_doc.status == READY:
        refusal["review"] = ReviewInputs(request.user).review_json(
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
    """Start a revision of a ready proposal as `request`, the user's own words, asks."""
    user = request.user
    proposal_doc = _users_proposal(request)
    if proposal_doc is None:
        return {"code": -1, "reason": apply.NOT_FOUND}
    try:
        started = tasks.start_revision(user, proposal_doc, request.POST.get("request", ""))
    except OperationalError:
        return {"code": -1, "reason": tasks.RUN_FAILED, "limits": _limits(user)}
    return _started_response(user, started)


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def apply_proposal(request):
    """Apply a ready proposal with its stored decisions, and answer with its summary, the folders,
    what the setup screen shows of them now (Start over leads there), and the limits."""
    user = request.user
    proposal_doc = _users_proposal(request)
    if proposal_doc is None:
        return {"code": -1, "reason": apply.NOT_FOUND}
    if proposal_doc.status == REPLACED:
        return {"code": -1, "reason": REPLACED}

    applied = apply.apply_proposal(user, proposal_doc)
    if applied["code"] != apply.APPLIED_CODE:
        return {"code": -1, "reason": applied["code"], "limits": _limits(user)}
    proposal_doc.reload()
    logging.user(request, "~FBReorganize: applied a ~SB%s~SN proposal" % proposal_doc.level)
    inputs = ReviewInputs(user)
    return {
        "code": 1,
        "proposal": summary(user, proposal_doc, inputs),
        "folders": applied["folders"],
        "setup": review.setup(inputs.folders, inputs.locks),
        "limits": _limits(user),
    }


@ajax_login_required
@require_http_methods(["POST"])
@plain_json_view
def undo_proposal(request):
    """Put back what an applied proposal changed, and answer with its summary, the folders, and what
    the setup screen, where the dialog goes next, shows of them now."""
    user = request.user
    proposal_doc = _users_proposal(request)
    if proposal_doc is None:
        return {"code": -1, "reason": apply.NOT_FOUND}

    undone = apply.undo_proposal(user, proposal_doc)
    if undone["code"] != apply.UNDONE_CODE:
        return {"code": -1, "reason": undone["code"]}
    proposal_doc.reload()
    logging.user(request, "~FBReorganize: undid a ~SB%s~SN proposal" % proposal_doc.level)
    inputs = ReviewInputs(user)
    return {
        "code": 1,
        "proposal": summary(user, proposal_doc, inputs),
        "folders": undone["folders"],
        "setup": review.setup(inputs.folders, inputs.locks),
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
    applied or undone. `inputs` is the ReviewInputs of the request, when it has them already. The
    review carries the Final preview only with `preview` (_wants_preview())."""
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
        inputs = inputs or ReviewInputs(user)
        data["progress_steps"] = review.progress_steps(
            data, review.setup(inputs.folders, inputs.locks)["sites_sent"]
        )
    if proposal_doc.status == READY:
        inputs = inputs or ReviewInputs(user)
        data["review"] = inputs.review_json(proposal_doc, described=data["suggested_feeds"], preview=preview)
    if proposal_doc.status in APPLIED_STATUSES:
        data["result"] = proposal_doc.result or None
        data["applied_date"] = _iso(proposal_doc.applied_date)
        if can_undo:
            data["undo_until"] = _iso(proposal_doc.applied_date + datetime.timedelta(days=apply.UNDO_DAYS))
        inputs = inputs or ReviewInputs(user)
        data["applied"] = review.applied(
            proposal_doc.plain("proposal"),
            data["decisions"],
            proposal_doc.result,
            inputs.sites,
            data["suggested_feeds"],
        )
    return data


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
            proposal_doc.hand_kept or [],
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


def _failed_revision(proposal_doc):
    """{"id", "error", "request", "finished_date"} for the newest revision of `proposal_doc` that
    failed, or None. A revision that succeeds replaces the proposal it revises, so the proposal the
    dialog shows is only ever named by revisions that failed or are still working."""
    failed = (
        MReorganizeProposal.objects(user_id=proposal_doc.user_id, revises=proposal_doc.id, status=FAILED)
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
    refusal, so the dialog keeps no copy of it, and None for any other refusal."""
    if started["code"] != tasks.STARTED:
        return {
            "code": -1,
            "reason": started["code"],
            "next_date": _iso(started.get("next_date")),
            "limit": started.get("limit"),
            "limits": _limits(user),
        }
    return {"code": 1, "proposal": summary(user, started["proposal"]), "limits": _limits(user)}


def _users_proposal(request):
    """The signed-in user's proposal named by `proposal_id`, or None."""
    proposal_id = request.POST.get("proposal_id") or ""
    if not ObjectId.is_valid(proposal_id):
        return None
    return (
        MReorganizeProposal.objects(id=proposal_id, user_id=request.user.pk)
        .read_preference(ReadPreference.PRIMARY)
        .first()
    )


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
