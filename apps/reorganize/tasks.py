"""Make a reorganization proposal in the background, with live progress.

start_proposal() checks the limits in apps/reorganize/usage.py, saves a working MReorganizeProposal
holding the user's locks as they are then, and queues GenerateReorganizeProposal. The task runs
generate_proposal() from apps/reorganize/generate.py with those saved locks and stores the outcome
on the proposal.

start_revision() queues the same task to make the one change the user asks for to a ready proposal,
which revise_proposal() in apps/reorganize/generate.py does with a single model call, and suggest
calls for the folders it creates when the proposal looked for new sites. Once the
revision is ready it holds the decisions apps/reorganize/decisions.py carries over, and the proposal
it revises is replaced. A revision that fails leaves that proposal as it was.

Progress is saved on the proposal for clients that poll, and each event is published on the user's
channel as "reorganize:" + JSON, which node/reorganize.coffee relays to the web client. The events
are start, progress (step, done, total), ready and error (code), and each carries the run's
request_id and proposal_id. The ready event leaves the proposal out, since it can be large; the
client fetches it. A team's run (apps/reorganize/team_proposals.py) publishes each event on the
channel of everyone holding the team's owner or manager seat when it is sent, and on no member's.

A team's run is queued with the team's id as well as the proposal's, an argument only a task that
knows teams takes, and reorganizes the team's folders as they are when its task begins: the task reads the
team, the asker's seat and the team's folders at one moment (apps/reorganize/team_scope.py
read_team, under the team's row lock, released before any model call) and fails the run before any model call, counted
against nothing (usage.UNCOUNTED_ERRORS), with TEAM_INACTIVE when it has lapsed, TEAM_MOVING while a
hand over moves its sites, NOT_ALLOWED when its asker is no longer its owner or a manager, or
NOTHING_TO_ORGANIZE when no folder of it is covered any more. Otherwise generate_proposal() or
revise_proposal() works on its TeamRunScope with the team's own locks saved on the proposal. None of
this is asked again once the first model call is made: the run then finishes, as its calls are paid
for and it changes nothing. Only an apply changes the team's folders (apps/team/reorganize.py),
which asks all of it again under the team row lock.

RecountSubscribers recounts the subscribers of the sites an apply or undo unsubscribed a user from,
outside the request that made the change.
"""

import json
import time
import uuid

import redis
from django.conf import settings
from django.contrib.auth.models import User
from kombu.exceptions import OperationalError
from mongoengine.errors import NotUniqueError
from pymongo import ReadPreference, ReturnDocument

from apps.reorganize import usage
from apps.reorganize.apply import ALREADY_APPLIED, NOT_FOUND, NOT_READY
from apps.reorganize.decisions import carry_decisions
from apps.reorganize.generate import INSTRUCTIONS_LIMIT, NOTHING_TO_ORGANIZE
from apps.reorganize.generate import READY as GENERATED
from apps.reorganize.generate import (
    generate_proposal,
    revise_proposal,
    same_team_folders,
    same_team_keys,
)
from apps.reorganize.models import (
    DEFAULT_FOLDER_SIZE,
    DEFAULT_SITE_AMOUNT,
    FAILED,
    FOLDER_SIZES,
    LEVELS,
    READY,
    REPLACED,
    SITE_AMOUNTS,
    WORKING,
    MReorganizeLocks,
    MReorganizeProposal,
)
from apps.reorganize.team_scope import manager_usernames, read_team, team_run_seat
from apps.rss_feeds.models import Feed
from newsblur_web.celeryapp import app
from utils import log as logging

STARTED = "started"
UNKNOWN_LEVEL = "unknown_level"  # the level is not one of LEVELS in apps/reorganize/models.py
UNKNOWN_SITE_AMOUNT = "unknown_site_amount"  # the amount is not one of SITE_AMOUNTS there
UNKNOWN_FOLDER_SIZE = "unknown_folder_size"  # the folder size is not one of FOLDER_SIZES there
EMPTY_REQUEST = "empty_request"  # a revision was asked for without saying what to change
# The error stored on a run that raised. One that could not be queued gets usage.NOT_QUEUED.
RUN_FAILED = "run_failed"

# usage.STALE_AFTER sits well above this, so a run past it is known to have stopped.
TIME_LIMIT = 15 * 60
SOFT_TIME_LIMIT = TIME_LIMIT - 30
# Every model call of a run must be back this long before SOFT_TIME_LIMIT, which leaves the time to
# find dead sites, build the proposal from the answers and save it. generate_proposal() in
# apps/reorganize/generate.py fits each call's timeout and retries to the time left before then,
# and stops waiting for any call still out when it comes.
ANSWER_MARGIN = 60
ANSWER_BUDGET = SOFT_TIME_LIMIT - ANSWER_MARGIN

EVENT_PREFIX = "reorganize:"


def start_proposal(
    user, level, find_dead, instructions, language, find_sites=False, site_amount=None, max_folder_sites=None
):
    """Start making a proposal for `user` in the background.

    `site_amount` is one of SITE_AMOUNTS, or None or "" for DEFAULT_SITE_AMOUNT, which is what a
    client too old to send one gets. It is only the level the review starts at: a proposal with
    `find_sites` always fetches SITES_FETCHED_PER_FOLDER for each folder, so the review can offer
    more or fewer with no new run. `max_folder_sites` is one of FOLDER_SIZES, as a number or the
    text of one, or None or "" for DEFAULT_FOLDER_SIZE, likewise. Returns {"code": STARTED,
    "proposal": the new working MReorganizeProposal}, or a refusal that starts nothing: {"code":
    UNKNOWN_LEVEL, UNKNOWN_SITE_AMOUNT or UNKNOWN_FOLDER_SIZE}, or {"code": a refusal from
    usage.can_start(), "next_date"}. A run that cannot be queued is failed with usage.NOT_QUEUED, and
    the error raised.
    """
    fields, refusal = run_settings(
        level, find_dead, instructions, language, find_sites, site_amount, max_folder_sites
    )
    if refusal:
        return {"code": refusal}
    verdict = usage.can_start(user)
    if not verdict["allowed"]:
        return {"code": verdict["code"], "next_date": verdict["next_date"]}
    return _start(user, **fields)


def run_settings(level, find_dead, instructions, language, find_sites, site_amount, max_folder_sites):
    """(the fields a first proposal's run is saved with, None), or (None, UNKNOWN_LEVEL,
    UNKNOWN_SITE_AMOUNT or UNKNOWN_FOLDER_SIZE) for settings the dialog does not offer, as
    start_proposal() takes them. A team's first run (apps/reorganize/team_proposals.py) is checked
    the same way."""
    if level not in LEVELS:
        return None, UNKNOWN_LEVEL
    site_amount = site_amount or DEFAULT_SITE_AMOUNT
    if site_amount not in SITE_AMOUNTS:
        return None, UNKNOWN_SITE_AMOUNT
    max_folder_sites = _folder_size(max_folder_sites)
    if max_folder_sites is None:
        return None, UNKNOWN_FOLDER_SIZE
    fields = {
        "level": level,
        "find_dead": bool(find_dead),
        "find_sites": bool(find_sites),
        "site_amount": site_amount,
        "max_folder_sites": max_folder_sites,
        "instructions": (instructions or "").strip()[:INSTRUCTIONS_LIMIT],
        "language": language or "en",
    }
    return fields, None


def start_revision(user, proposal_doc, request, locks=None):
    """Start revising `proposal_doc`, a ready proposal of `user`'s, as the user's `request` asks.

    The revision is a new working proposal with the same level, dead site search, new site search,
    instructions and language, and the user's locks as they are now. Revisions use up none of the
    user's runs, and their only limit is usage.DAILY_REVISIONS in any 24 hours, a ceiling against
    abuse (apps/reorganize/usage.py). Returns {"code": STARTED, "proposal": it}, or a refusal that
    starts nothing: {"code": NOT_FOUND, NOT_READY, ALREADY_APPLIED, REPLACED, EMPTY_REQUEST or
    usage.ALREADY_RUNNING, "next_date": None}, or {"code": usage.DAILY_REVISION_CAP, "next_date":
    when the oldest revision counted stops counting, "limit": usage.DAILY_REVISIONS}. A revision that
    cannot be queued is failed, and the error raised.

    A team's proposal may be revised by its owner or any manager, whoever started it
    (_revision_refusal), and its revision is the team's too: it keeps the proposal's team_id,
    started_by and the first proposal's date (made_date), holds `locks`, the team's as
    apps/reorganize/team_proposals.py reads them, and counts
    against `user`, who asked for it.
    """
    request = (request or "").strip()[:INSTRUCTIONS_LIMIT]
    refusal = _revision_refusal(user, proposal_doc, request)
    if refusal:
        return {"code": refusal, "next_date": None}
    verdict = usage.can_start(user, revision=True)
    if not verdict["allowed"]:
        return {key: value for key, value in verdict.items() if key != "allowed"}
    team = {}
    if proposal_doc.team_id is not None:
        team = {
            "team_id": proposal_doc.team_id,
            "started_by": proposal_doc.started_by,
            "started_date": proposal_doc.made_date(),
        }
    return _start(
        user,
        locks=locks,
        **team,
        level=proposal_doc.level,
        find_dead=proposal_doc.find_dead,
        find_sites=bool(proposal_doc.find_sites),
        site_amount=proposal_doc.site_amount or DEFAULT_SITE_AMOUNT,
        max_folder_sites=proposal_doc.folder_size(),
        instructions=proposal_doc.instructions,
        language=proposal_doc.language,
        revises=proposal_doc.id,
        revision_request=request,
        revisions=(proposal_doc.revisions or 0) + 1,
    )


def _folder_size(value):
    """The folder size `value` asks for as one of FOLDER_SIZES, DEFAULT_FOLDER_SIZE for None or "", or
    None when it asks for one the dialog does not offer."""
    if value is None or value == "":
        return DEFAULT_FOLDER_SIZE
    if isinstance(value, bool):
        return None
    try:
        size = int(value)
    except (TypeError, ValueError):
        return None
    return size if size in FOLDER_SIZES else None


def ready_refusal(proposal_doc):
    """Why `proposal_doc` cannot be decided on or revised now, or None while it is ready."""
    if proposal_doc.status == READY:
        return None
    if proposal_doc.status == REPLACED:
        return REPLACED
    if proposal_doc.status in (WORKING, FAILED):
        return NOT_READY
    return ALREADY_APPLIED


def _revision_refusal(user, proposal_doc, request):
    if proposal_doc.team_id is not None:
        # tasks.py: a team's proposal is found by the asker's seat, read on this request, never by who started it.
        seat = team_run_seat(user)
        if seat is None or seat.team_id != proposal_doc.team_id:
            return NOT_FOUND
    elif proposal_doc.user_id != user.pk:
        return NOT_FOUND
    refusal = ready_refusal(proposal_doc)
    if refusal:
        return refusal
    if not request:
        return EMPTY_REQUEST
    return None


def _start(user, locks=None, **fields):
    """Save a working proposal with `fields` and queue its run, unless another run is working. It
    holds `locks`, or else the user's own as they are now."""
    now = usage.clock()
    proposal_doc = MReorganizeProposal(
        user_id=user.pk,
        request_id=uuid.uuid4().hex,
        status=WORKING,
        locks=locks if locks is not None else MReorganizeLocks.for_user(user.pk),
        created_date=now,
        updated_date=now,
        **fields,
    )
    try:
        proposal_doc.save()
    except NotUniqueError:
        # The index of working proposals in apps/reorganize/models.py already holds one of this user's,
        # or for a team's run one of the team's.
        return {"code": usage.ALREADY_RUNNING, "next_date": None}

    queued = {"proposal_id": str(proposal_doc.id)}
    # tasks.py: a team's run also names its team, which only a task that knows teams takes
    # (GenerateReorganizeProposal).
    if proposal_doc.team_id is not None:
        queued["team_id"] = proposal_doc.team_id
    try:
        GenerateReorganizeProposal.apply_async(kwargs=queued, queue=settings.REORGANIZE_QUEUE)
    except OperationalError:
        _Run(user, proposal_doc).fail(usage.NOT_QUEUED)
        raise
    kind = "revision" if proposal_doc.revises else "proposal"
    logging.user(user, "~FBReorganize: started a ~SB%s~SN %s" % (proposal_doc.level, kind))
    return {"code": STARTED, "proposal": proposal_doc}


@app.task(name="generate-reorganize-proposal", time_limit=TIME_LIMIT, soft_time_limit=SOFT_TIME_LIMIT)
def GenerateReorganizeProposal(proposal_id, team_id=None):
    """Make the proposal for a working MReorganizeProposal and store the outcome on it.

    `team_id` is the team's id for a team's run and None for a person's own, as _start() queues
    them. A task that does not take it fails on the call itself, before it reads anything, so a
    team's run is only ever run by this one, which records on it that it began (_began) before
    anything else. A team's run no task began is failed once stale as NOT_STARTED, counted
    against nothing (usage.fail_stale_runs). A run whose document says otherwise than `team_id`
    is failed with NOT_FOUND before anything else is read, counted against nothing."""
    deadline = time.monotonic() + ANSWER_BUDGET
    proposal_doc = (
        MReorganizeProposal.objects(id=proposal_id, status=WORKING)
        .read_preference(ReadPreference.PRIMARY)
        .first()
    )
    if proposal_doc is None:
        # apps/reorganize/usage.py failed it as stale before the task reached it.
        return
    if proposal_doc.team_id is not None and not _began(proposal_doc):
        # tasks.py: apps/reorganize/usage.py failed it as stale since the read above.
        return

    if proposal_doc.team_id is None:
        user = User.objects.get(pk=proposal_doc.user_id)
    else:
        # tasks.py: an asker whose account is gone is no longer the team's owner or a manager (_team_scope).
        user = User.objects.filter(pk=proposal_doc.user_id).first()
    run = _Run(user, proposal_doc)
    if proposal_doc.team_id != team_id:
        run.fail(NOT_FOUND)
        return
    revised = _revised(proposal_doc)
    run.publish("start")
    if proposal_doc.revises and revised is None:
        run.fail(NOT_FOUND)
        return
    try:
        scope = None
        if proposal_doc.team_id is not None:
            scope, refusal = _team_scope(user, proposal_doc)
            if refusal:
                run.fail(refusal)
                return
        if revised is not None:
            outcome = revise_proposal(
                user,
                revised.level,
                revised.proposal,
                revised.answer,
                proposal_doc.revision_request,
                proposal_doc.locks,
                instructions=proposal_doc.instructions,
                language=proposal_doc.language or "en",
                max_folder_sites=proposal_doc.folder_size(),
                site_amount=revised.site_amount or DEFAULT_SITE_AMOUNT,
                progress=run.progress,
                deadline=deadline,
                # start_revision() copied it from the proposal revised, as the dialog reads it.
                find_sites=bool(proposal_doc.find_sites),
                scope=scope,
            )
        else:
            outcome = generate_proposal(
                user,
                proposal_doc.level,
                proposal_doc.find_dead,
                proposal_doc.instructions,
                proposal_doc.locks,
                language=proposal_doc.language or "en",
                progress=run.progress,
                deadline=deadline,
                find_sites=bool(proposal_doc.find_sites),
                max_folder_sites=proposal_doc.folder_size(),
                scope=scope,
            )
        if outcome["code"] == GENERATED:
            run.ready(outcome, revised, scope)
        else:
            run.fail(outcome["code"], outcome.get("stats"))
    except Exception:
        run.fail(RUN_FAILED)
        raise
    logging.user(user, "~FBReorganize: ~SB%s~SN proposal %s" % (proposal_doc.level, outcome["code"]))


@app.task(name="recount-reorganize-subscribers")
def RecountSubscribers(feed_ids):
    """Recount the subscribers of each of `feed_ids`, the sites an apply or undo in
    apps/reorganize/apply.py unsubscribed a user from. A feed deleted since is passed over."""
    for feed in Feed.objects.filter(pk__in=feed_ids):
        feed.count_subscribers()


def _began(proposal_doc):
    """Record on a team's run that its task began, the task's first write on it, saved only while the run is still
    working, and return whether it was. A stale team's run without it is one no task began, which
    usage.fail_stale_runs() fails as NOT_STARTED, counted against nothing, rather than STALLED. A person's own run
    records nothing, and is failed STALLED when stale whether or not a task began it."""
    return bool(
        MReorganizeProposal.objects(id=proposal_doc.id, status=WORKING).update_one(
            set__began_date=usage.clock()
        )
    )


def _team_scope(user, proposal_doc):
    """(the TeamRunScope a team's run works on, None), or (None, why the run ends before any model
    call): TEAM_INACTIVE or TEAM_MOVING, NOT_ALLOWED when `user`, who asked for the run, is no longer
    the team's owner or a manager or their account is gone, or NOTHING_TO_ORGANIZE when the team has
    no folder a run covers any more. The team, the seat and the scope are read at one moment, under
    the team's row lock, which is released before this returns (team_scope.read_team)."""
    moment = read_team(proposal_doc.team_id, user)
    if moment.refusal:
        return None, moment.refusal
    if moment.scope.nothing_to_organize:
        return None, NOTHING_TO_ORGANIZE
    return moment.scope, None


def _revised(proposal_doc):
    """The proposal `proposal_doc` revises, or None for a first proposal. A team's revision revises
    the team's proposal, whichever owner or manager started that one, and a person's revision only a
    proposal of their own, never a team's they started, whoever queued it: None otherwise, so the task
    fails it NOT_FOUND before any model call."""
    if not proposal_doc.revises:
        return None
    if proposal_doc.team_id is not None:
        owner = {"team_id": proposal_doc.team_id}
    else:
        owner = {"user_id": proposal_doc.user_id, "team_id": None}
    return (
        MReorganizeProposal.objects(id=proposal_doc.revises, **owner)
        .read_preference(ReadPreference.PRIMARY)
        .first()
    )


def publish(usernames, payload, user):
    """Publish one event, "reorganize:" + `payload` as JSON, on the channel of each of `usernames`. A
    publish that fails is logged under `user`, and the caller goes on."""
    message = EVENT_PREFIX + json.dumps(payload, ensure_ascii=False)
    try:
        connection = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        for username in usernames:
            connection.publish(username, message)
    except redis.RedisError as error:
        logging.user(
            user,
            "~FBReorganize: ~FRcould not publish ~SB%s~SN: %s" % (payload["type"], type(error).__name__),
        )


class _Run:
    """Saves one run's progress and outcome on its proposal and publishes them on the user's channel,
    or for a team's run on the channel of each owner and manager of the team as the seats are when
    the event is sent.

    Each save applies only while the proposal is still working, so a run that usage.py failed as
    stale stays failed and publishes nothing more.
    """

    def __init__(self, user, proposal_doc):
        self.user = user
        self.proposal_doc = proposal_doc

    def progress(self, step, done, total):
        self._save(set__progress={"step": step, "done": done, "total": total})
        self.publish("progress", step=step, done=done, total=total)

    def ready(self, outcome, revised=None, scope=None):
        """Store a finished proposal. For a revision, the proposal it revises is replaced first, and a
        revision whose proposal stopped being ready while it worked fails instead. A revision takes the
        decisions and the level of suggested sites that proposal held the moment it was replaced
        (_replace), so none the server accepted is lost. A team's revision also takes who saved a
        choice last, when, and the decisions_version, so whoever asked for it, any owner or manager,
        the team's proposal goes on saying who decided. Its decisions follow a folder only while it is
        still the same TeamFolder at the same path in `scope`, the TeamRunScope the revision worked on.

        Once the proposal is replaced, anything that keeps the revision from being stored, a save that
        finds the run no longer working or anything that raises, makes the proposal ready again
        (_restore) before the run ends. A raise goes on to the task, which fails the revision."""
        if revised is None:
            if self._save(**self._ready_fields(outcome)):
                self.publish("ready")
            return

        replaced = _replace(revised)
        if replaced is None:
            revised.reload()
            self.fail(ready_refusal(revised) or ALREADY_APPLIED, outcome["stats"])
            return
        try:
            earlier = replaced.get("proposal") or {}
            if scope is not None:
                # tasks.py: a team's decision follows only a folder that is still the same TeamFolder at the same
                # path (apps/reorganize/generate.py same_team_folders), never another folder at that path now.
                earlier = same_team_folders(earlier, same_team_keys(earlier, revised.answer, scope))
            decisions = carry_decisions(earlier, replaced.get("decisions") or {}, outcome["proposal"])
            levels = {"set__site_amount": replaced["site_amount"]} if replaced.get("site_amount") else {}
            decided = {}
            if self.proposal_doc.team_id is not None:
                decided = {
                    "set__decided_by": replaced.get("decided_by"),
                    "set__decided_date": replaced.get("decided_date"),
                    "set__decisions_version": replaced.get("decisions_version") or 0,
                }
            saved = self._save(**self._ready_fields(outcome, set__decisions=decisions, **levels, **decided))
        except Exception:
            _restore(revised)
            raise
        if saved:
            self.publish("ready")
        else:
            _restore(revised)

    def _ready_fields(self, outcome, **more):
        """The update that stores `outcome` as a ready proposal, with `more` fields."""
        return {
            "set__status": READY,
            "set__proposal": outcome["proposal"],
            "set__answer": outcome["answer"],
            "set__stats": outcome["stats"],
            "set__decisions": {},
            "set__finished_date": usage.clock(),
            **more,
        }

    def fail(self, code, stats=None):
        """Store a failed run, with `stats` for one whose model calls answered, such as a revision
        that changed nothing (UNCHANGED in apps/reorganize/generate.py)."""
        updates = {"set__status": FAILED, "set__error": code, "set__finished_date": usage.clock()}
        if stats:
            updates["set__stats"] = stats
        if self._save(**updates):
            self.publish("error", code=code)

    def publish(self, event_type, **fields):
        """Publish one event. A publish that fails is logged, and the run goes on. A team's run reads
        the team's owner and manager seats for each event, so a seat that ended or became a member's
        during the run is told nothing more."""
        payload = {
            "type": event_type,
            "request_id": self.proposal_doc.request_id,
            "proposal_id": str(self.proposal_doc.id),
            **fields,
        }
        if self.proposal_doc.team_id is None:
            usernames = [self.user.username]
        else:
            usernames = manager_usernames(self.proposal_doc.team_id)
        publish(usernames, payload, self.user)

    def _save(self, **updates):
        """Save `updates` on the proposal if it is still working. Returns whether it was."""
        saved = MReorganizeProposal.objects(id=self.proposal_doc.id, status=WORKING).update_one(
            set__updated_date=usage.clock(), **updates
        )
        return saved == 1


def _replace(proposal_doc):
    """Mark a ready proposal replaced by its revision, and return its stored proposal, decisions and
    level as they were the moment before, with who saved a choice on it last, when, and its
    decisions_version, or None if it is no longer ready.

    It is one atomic step, so the revision takes every decision and level the server accepted before
    it, and none can be saved to the proposal after it (MReorganizeProposal.change_decisions() in
    apps/reorganize/models.py saves only to a ready one)."""
    return MReorganizeProposal._get_collection().find_one_and_update(
        {"_id": proposal_doc.id, "status": READY},
        {"$set": {"status": REPLACED, "updated_date": usage.clock()}},
        projection={
            "proposal": True,
            "decisions": True,
            "site_amount": True,
            "decided_by": True,
            "decided_date": True,
            "decisions_version": True,
        },
        return_document=ReturnDocument.BEFORE,
    )


def _restore(proposal_doc):
    """Make a proposal ready again after the revision that replaced it could not be stored.

    Its decisions and level are the ones it held when it was replaced, since _replace() changed only
    its status and nothing is saved to a replaced proposal: change_decisions() and an apply both
    need it ready, and no other revision of it can start while this one's run is the user's one
    working run."""
    MReorganizeProposal.objects(id=proposal_doc.id, status=REPLACED).update_one(
        set__status=READY, set__updated_date=usage.clock()
    )
