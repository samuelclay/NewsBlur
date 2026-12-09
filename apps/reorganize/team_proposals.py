"""A team's one reorganization proposal, which the team's owner and managers share: an MReorganizeProposal with a
team_id (apps/reorganize/models.py), made, revised and decided on through the same endpoints as a person's own
(apps/reorganize/views.py).

Who may: the owner or a manager holding a seat on the team, read on every request (apps/reorganize/team_scope.py
team_run_seat). A team's proposal named by its id is refused team_scope.NOT_ALLOWED to someone holding a member's seat
on that team, such as a manager made a member, and apply.NOT_FOUND to anyone else, as another person's proposal is.
Starting or revising one is also refused while the team is not active (TEAM_INACTIVE) or a hand over is moving its
sites to the new owner's account (TEAM_MOVING), read from the team's row again with the asker's seat and the team's
folders at one moment (apps/reorganize/team_scope.py read_team); choices can still be saved then. The run asks again
when its task begins, and so does whether its asker is still the team's owner or a manager (apps/reorganize/tasks.py).

One at a time: a team has one run working, whichever owner or manager started it (the one_working_run_per_team index
in apps/reorganize/models.py), and a person one run working, their own or a team's (one_working_run_per_user). A new
run sets aside a ready proposal only when the request names it (set_aside), so nobody sets aside a proposal they have
not seen, and only while it is still ready, so one being applied by then stays applied.

Runs count against whoever asks for each document, in the one pool of their own runs (apps/reorganize/usage.py): the
starter of a first proposal, the reviser of a revision. A team with no folder, or whose folders are none of them
covered (apps/reorganize/team_scope.py nothing_to_organize), is refused before any run is saved, so it uses none.

Expiry (settle): a ready proposal expires EXPIRES_AFTER after it was made or last revised (finished_date), failed with
PROPOSAL_EXPIRED by the next request that reads the team's proposals, and counted as it was. A first proposal or a
revision, it stays the team's current one (MReorganizeProposal.current_for_team), so the status says it expired, until a
new run starts, which needs no set_aside for it. A run left working past usage.STALE_AFTER is failed whoever started
it, so neither blocks the team: as not_started, counted against nothing, when no task began it, such as one taken by a
task that cannot run a team's, and as stalled, counted, when its task began and stopped (usage.fail_stale_runs).

Applying: the owner or any manager applies the team's proposal to the team's folders (apps/team/reorganize.py), with
the decisions_version their screen shows (DECISIONS_CHANGED). One an apply left applying, its process ended or its
work after the commit failed, is applied or made ready again by the next request that reads the team's proposals,
by whether the team keeps a record of it (settle). The owner or any manager undoes it from the team's record of it
(apps/team/reorganize.py undo_team_reorganization), and an applied proposal whose record was undone moves to undone,
by the undo or, when its process ended first, by the next request that reads the team's proposals.

Events: a run's own events go to every owner and manager seat (apps/reorganize/tasks.py _Run), and CHANGED,
{proposal_id, by}, to each of them but whoever's request it was, after a choice is saved, a revision starts, a ready
proposal is set aside or it expires, or any request fails the team's run as stale, the starter's own reads of their
limits included (usage.fail_stale_runs). `by` is {user_id, username} of who acted, None for an expiry or a stale
run. A member's channel hears none of it. Each publish names a proposal and a username and nothing of anyone's
folders or sites.
"""

import datetime

from django.contrib.auth.models import User
from django.db import transaction
from mongoengine.queryset.visitor import Q
from pymongo import ReadPreference

from apps.reorganize import tasks, usage
from apps.reorganize.apply import NOT_FOUND
from apps.reorganize.generate import NOTHING_TO_ORGANIZE
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    FAILED,
    PROPOSAL_EXPIRED,
    READY,
    REPLACED,
    UNDONE,
    WORKING,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.team_scope import (
    NOT_ALLOWED,
    manager_usernames,
    read_team,
    team_run_seat,
    team_seat,
)
from apps.team.models import Team, TeamReorganization

EXPIRES_AFTER = datetime.timedelta(days=7)

# Refusals of a team's run, besides those a person's own run gets and apps/reorganize/team_scope.py's TEAM_INACTIVE
# and TEAM_MOVING (read_team).
PROPOSAL_WAITING = "proposal_waiting"  # a ready proposal waits, and the request did not name it in set_aside
# models.PROPOSAL_EXPIRED, imported above, is the error a ready proposal is failed with once it expires, and the
# refusal of a request that finds it so. It is a code of its own, apart from apply.EXPIRED, an undo asked for too late.
# team_proposals.py: the refusals of a team's apply (apps/team/reorganize.py), besides those above. An apply sends the
# decisions_version its screen shows, and one the proposal's choices changed since is refused DECISIONS_CHANGED, with
# the proposal as it is now, for the dialog to draw again. A proposal kept without the ids of its folders
# (apps/reorganize/generate.py _folder_ids), made before they were kept, is refused PROPOSAL_OUTDATED, since no apply
# can tell which of the team's folders it means: a new run makes one that can be applied.
DECISIONS_CHANGED = "decisions_changed"
PROPOSAL_OUTDATED = "proposal_outdated"

# The event that tells the team's other owners and managers to load the team's proposal again.
CHANGED = "changed"


def team_run(user):
    """{"team_id", "team_name"} of the active team `user` may reorganize as its owner or a manager, or None. It shares
    the seat lookup of the request's limits (apps/reorganize/usage.py limits), so it costs no query of its own.
    """
    seat = team_run_seat(user)
    if seat is None:
        return None
    return {"team_id": seat.team_id, "team_name": seat.team.name}


def seat_for(user, proposal_doc):
    """(the seat through which `user` may act on `proposal_doc`, a team's proposal, None), or (None, NOT_ALLOWED) for
    a member of its team, or (None, NOT_FOUND) for anyone else."""
    seat = team_seat(user)
    if seat is None or seat.team_id != proposal_doc.team_id:
        return None, NOT_FOUND
    if not seat.is_manager:
        return None, NOT_ALLOWED
    return seat, None


def settle(team_id, user):
    """Fail the team's run left working past usage.STALE_AFTER, whoever started it, as usage.fail_stale_runs() fails
    every stale run (NOT_STARTED when no task began it, STALLED when one did), and expire each of its ready proposals
    made or last revised more than EXPIRES_AFTER ago. The team's other owners and managers hear of each (CHANGED):
    of an expiry from here, and of a stale run from fail_stale_runs(), which tells them whichever request fails it.
    `user` is whoever's request reads them, who learns of it from their own answer.

    A proposal an apply left applying is settled too (_settle_applying)."""
    now = usage.clock()
    usage.fail_stale_runs(now, user, team_id=team_id)
    expiring = MReorganizeProposal.objects(
        team_id=team_id, status=READY, finished_date__lt=now - EXPIRES_AFTER
    ).read_preference(ReadPreference.PRIMARY)
    for proposal_id in expiring.scalar("id"):
        expired = MReorganizeProposal.objects(id=proposal_id, status=READY).update_one(
            set__status=FAILED, set__error=PROPOSAL_EXPIRED, set__updated_date=now
        )
        if expired:
            tell_others(team_id, proposal_id, user, by=None)
    _settle_applying(team_id, user)


def _settle_applying(team_id, user):
    """Settle each of the team's proposals left applying by an apply that did not finish: one whose process ended
    after claiming it (apps/team/reorganize.py), or whose work after the commit raised. An apply holds the team row
    lock from before its claim to its commit, so the lock is taken here first, which waits for an apply under way to
    commit or roll back. Then the team's record of the apply says which it did: with one (TeamReorganization), the
    proposal is applied, its result and record id kept on it before the commit; without one, the changes rolled back
    and the proposal is ready again with its choices. The team's other owners and managers are told either way
    (CHANGED).

    An applied proposal whose record an undo marked undone (apps/team/reorganize.py undo_team_reorganization), whose
    process ended before it moved the proposal on, is moved to undone the same way, and so is one left applying whose
    record was undone since. Only proposals applied within the days a record is kept are asked about. One query of the
    proposals, and one of the records only in the days after an apply."""
    cutoff = datetime.datetime.now() - datetime.timedelta(days=TeamReorganization.KEEP_DAYS + 1)
    unsettled = MReorganizeProposal.objects(
        Q(status=APPLYING) | Q(status=APPLIED, applied_date__gte=cutoff), team_id=team_id
    ).read_preference(ReadPreference.PRIMARY)
    applied = {}
    fields = ("id", "status", "reorganization_id", "apply_claim")
    for proposal_id, status, reorganization_id, claim in unsettled.scalar(*fields):
        if status == APPLIED:
            if reorganization_id is not None:
                applied[reorganization_id] = proposal_id
            continue
        if _settle_claim(team_id, proposal_id, claim):
            tell_others(team_id, proposal_id, user, by=None)
    if not applied:
        return
    for reorganization_id, undone_date in TeamReorganization.objects.filter(
        team_id=team_id, pk__in=list(applied), undone_date__isnull=False
    ).values_list("pk", "undone_date"):
        # team_proposals.py: by the record the undo marked, which only that apply's proposal names.
        if MReorganizeProposal.objects(
            id=applied[reorganization_id], status=APPLIED, reorganization_id=reorganization_id
        ).update_one(
            set__status=UNDONE, set__undone_date=undone_date, set__updated_date=datetime.datetime.now()
        ):
            tell_others(team_id, applied[reorganization_id], user, by=None)


def _settle_claim(team_id, proposal_id, claim):
    """Settle one apply's claim of the team's proposal, `claim` as this reader found it applying
    (MReorganizeProposal.apply_claim), under the team row lock from the record's lookup to the proposal's change: the
    lock waits for an apply under way to commit or roll back, and no new claim can be made while it is held. The
    change names `claim`, so a claim made after this reader looked, by a manager applying again once another reader
    settled this one, is never touched. Returns whether it changed the proposal."""
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=team_id).first()
        record = (
            TeamReorganization.objects.filter(team_id=team_id, proposal_id=str(proposal_id))
            .values_list("pk", "undone_date")
            .first()
        )
        if record is None:
            return bool(release_team_apply(proposal_id, claim))
        moved = {"set__status": UNDONE if record[1] else APPLIED, "set__reorganization_id": record[0]}
        if record[1]:
            # team_proposals.py: undone at the record's date, as _settle_applying moves an applied proposal, so
            # /monitor/reorganize counts the undo.
            moved["set__undone_date"] = record[1]
        return bool(
            MReorganizeProposal.objects(id=proposal_id, status=APPLYING, apply_claim=claim).update_one(
                set__updated_date=datetime.datetime.now(), **moved
            )
        )


def release_team_apply(proposal_id, claim):
    """Make a team's proposal that the apply marked `claim` claimed (apps/team/reorganize.py) ready again, with its
    choices, as it was before the claim. A proposal another apply has claimed since is left alone. Returns whether it
    was still applying under that claim. A claim made before claims were marked has no mark, which None names.
    """
    return MReorganizeProposal.objects(id=proposal_id, status=APPLYING, apply_claim=claim).update_one(
        set__status=READY,
        set__updated_date=datetime.datetime.now(),
        unset__applied_by=True,
        unset__applied_date=True,
        unset__result=True,
        unset__reorganization_id=True,
        unset__apply_claim=True,
    )


def settled_refusal(seat, proposal_doc, user):
    """settle() the team's proposals, read `proposal_doc` again, and return PROPOSAL_EXPIRED if it has expired, else
    None."""
    settle(seat.team_id, user)
    proposal_doc.reload()
    if proposal_doc.status == FAILED and proposal_doc.error == PROPOSAL_EXPIRED:
        return PROPOSAL_EXPIRED
    return None


def start_team_proposal(user, set_aside, **run):
    """Start a first proposal of the team's folders for `user`, its owner or a manager, with the settings `run` as
    tasks.run_settings() takes them, setting aside the team's ready proposal when `set_aside` is its id.

    Returns what tasks.start_proposal() returns, the proposal saved with the team's id, `user` as its starter and the
    team's own locks as they are now (MReorganizeTeamLocks), or one of its refusals, or {"code": NOT_ALLOWED,
    TEAM_INACTIVE, TEAM_MOVING or NOTHING_TO_ORGANIZE}, {"code": usage.ALREADY_RUNNING, "running_by": {user_id,
    username} of whoever asked for the team's working run, or None when it is the asker's own run that works}, or
    {"code": PROPOSAL_WAITING, "waiting": the ready proposal}. None of them saves a run or counts one. The run reads
    the rest of its scope, the team's folders, what they leave out and the account holding the team's sites, when its
    task begins (apps/reorganize/tasks.py), and asks all of these again then. A run started and a waiting proposal
    also carry "scope", the TeamRunScope read here, from which the answer works out what it shows of them
    (apps/reorganize/views.py TeamReviewInputs) without reading the team's folders again.
    """
    seat = team_run_seat(user)
    if seat is None:
        return {"code": NOT_ALLOWED}
    moment = read_team(seat.team_id, user)
    if moment.refusal:
        return {"code": moment.refusal}
    team = moment.team
    fields, refusal = tasks.run_settings(**run)
    if refusal:
        return {"code": refusal}
    settle(team.pk, user)
    current = MReorganizeProposal.current_for_team(team.pk)
    if current is not None and current.status == WORKING:
        return _running(team.pk)
    waiting = current if current is not None and current.status == READY else None
    if waiting is not None and set_aside != str(waiting.id):
        return {"code": PROPOSAL_WAITING, "waiting": waiting, "scope": moment.scope}
    if moment.scope.nothing_to_organize:
        return {"code": NOTHING_TO_ORGANIZE}
    verdict = usage.can_start(user)
    if not verdict["allowed"]:
        if verdict["code"] == usage.ALREADY_RUNNING:
            return _running(team.pk)
        return {"code": verdict["code"], "next_date": verdict["next_date"]}

    # team_proposals.py: the new run is saved first, so of two starts at once the team's index refuses the second
    # before it sets anything aside.
    started = tasks._start(
        user,
        locks=MReorganizeTeamLocks.for_team(team.pk),
        team_id=team.pk,
        started_by=user.pk,
        **fields,
    )
    if started["code"] == usage.ALREADY_RUNNING:
        return _running(team.pk)
    if waiting is not None:
        _set_aside(team.pk, waiting.id, user)
    if started["code"] == tasks.STARTED:
        started["scope"] = moment.scope
    return started


def start_team_revision(user, seat, proposal_doc, request):
    """Start a revision of `proposal_doc`, the team's proposal, for `user`, holding `seat` as the team's owner or a
    manager, whoever started it. Returns what tasks.start_revision() returns, or {"code": TEAM_INACTIVE,
    TEAM_MOVING, NOT_ALLOWED, PROPOSAL_EXPIRED or NOTHING_TO_ORGANIZE}, and usage.ALREADY_RUNNING carries "running_by" as
    start_team_proposal() gives it. Once it starts, the team's other owners and managers are told (CHANGED). Like a
    first proposal, the revision holds the team's own locks as they are now and reads the rest of its scope when its
    task begins, and once started carries "scope" as a first proposal does.
    """
    moment = read_team(seat.team_id, user)
    team = moment.team
    refusal = moment.refusal or settled_refusal(seat, proposal_doc, user)
    if refusal:
        return {"code": refusal, "next_date": None}
    if moment.scope.nothing_to_organize:
        return {"code": NOTHING_TO_ORGANIZE, "next_date": None}
    started = tasks.start_revision(user, proposal_doc, request, locks=MReorganizeTeamLocks.for_team(team.pk))
    if started["code"] == usage.ALREADY_RUNNING:
        return _running(team.pk)
    if started["code"] == tasks.STARTED:
        tell_others(team.pk, started["proposal"].id, user, by=user)
        started["scope"] = moment.scope
    return started


def tell_others(team_id, proposal_id, actor, by):
    """Publish CHANGED about `proposal_id` to each of the team's owners and managers but `actor`, naming `by`, a User
    or None."""
    usernames = [username for username in manager_usernames(team_id) if username != actor.username]
    if not usernames:
        return
    payload = {"type": CHANGED, "proposal_id": str(proposal_id), "by": person(by)}
    tasks.publish(usernames, payload, actor)


def person(user):
    """{"user_id", "username"} of a User, or None."""
    return {"user_id": user.pk, "username": user.username} if user is not None else None


def _running(team_id):
    """The refusal of a run while one works: the team's, whose asker running_by names, or the asker's own."""
    current = MReorganizeProposal.current_for_team(team_id)
    running_by = None
    if current is not None and current.status == WORKING:
        running_by = person(User.objects.filter(pk=current.user_id).first())
    return {"code": usage.ALREADY_RUNNING, "next_date": None, "running_by": running_by}


def _set_aside(team_id, proposal_id, user):
    """Set aside the team's ready proposal `proposal_id` for the run `user` just started, in one update that needs it
    still ready, and tell the team's other owners and managers."""
    set_aside = MReorganizeProposal.objects(id=proposal_id, team_id=team_id, status=READY).update_one(
        set__status=REPLACED, set__set_aside_by=user.pk, set__updated_date=usage.clock()
    )
    if set_aside:
        tell_others(team_id, proposal_id, user, by=user)
