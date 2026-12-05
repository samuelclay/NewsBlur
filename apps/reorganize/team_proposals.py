"""A team's one reorganization proposal, which the team's owner and managers share: an MReorganizeProposal with a
team_id (apps/reorganize/models.py), made, revised and decided on through the same endpoints as a person's own
(apps/reorganize/views.py).

Who may: the owner or a manager holding a seat on the team, read on every request (apps/reorganize/team_scope.py
team_run_seat). A team's proposal named by its id is refused team_scope.NOT_ALLOWED to someone holding a member's seat
on that team, such as a manager made a member, and apply.NOT_FOUND to anyone else, as another person's proposal is.
Starting or revising one is also refused while the team is not active (TEAM_INACTIVE) or a hand over is moving its
sites to the new owner's account (TEAM_MOVING), read from the team's row again; choices can still be saved then.

One at a time: a team has one run working, whichever owner or manager started it (the one_working_run_per_team index
in apps/reorganize/models.py), and a person one run working, their own or a team's (one_working_run_per_user). A new
run sets aside a ready proposal only when the request names it (set_aside), so nobody sets aside a proposal they have
not seen, and only while it is still ready, so one being applied by then stays applied.

Runs count against whoever asks for each document, in the one pool of their own runs (apps/reorganize/usage.py): the
starter of a first proposal, the reviser of a revision. A team with no folder, or whose folders are none of them
covered (apps/reorganize/team_scope.py nothing_to_organize), is refused before any run is saved, so it uses none.

Expiry (settle): a ready proposal expires EXPIRES_AFTER after it was made or last revised (finished_date), failed with
EXPIRED by the next request that reads the team's proposals, and counted as it was. A first proposal or a revision,
it stays the team's current one (MReorganizeProposal.current_for_team), so the status says it expired, until a new run
starts, which needs no set_aside for it. A run left working past
usage.STALE_AFTER is failed as stalled whoever started it, so neither blocks the team.

Events: a run's own events go to every owner and manager seat (apps/reorganize/tasks.py _Run), and CHANGED,
{proposal_id, by}, to each of them but whoever's request it was, after a choice is saved, a revision starts, a ready
proposal is set aside or it expires. `by` is {user_id, username} of who acted, None for an expiry. A member's channel
hears none of it. Each publish names a proposal and a username and nothing of anyone's folders or sites.
"""

import datetime

from django.contrib.auth.models import User
from pymongo import ReadPreference

from apps.reorganize import tasks, usage
from apps.reorganize.apply import NOT_FOUND
from apps.reorganize.generate import NOTHING_TO_ORGANIZE
from apps.reorganize.models import (
    EXPIRED,
    FAILED,
    READY,
    REPLACED,
    WORKING,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.team_scope import (
    NOT_ALLOWED,
    TeamRunScope,
    manager_usernames,
    team_run_seat,
    team_seat,
)
from apps.team.models import Team
from apps.team.sites import team_moving

EXPIRES_AFTER = datetime.timedelta(days=7)

# Refusals of a team's run, besides those a person's own run gets.
TEAM_INACTIVE = "team_inactive"  # the team has lapsed or has no owner
TEAM_MOVING = (
    "team_moving"  # a hand over is moving the team's sites to the new owner's account (apps/team/sites.py)
)
PROPOSAL_WAITING = "proposal_waiting"  # a ready proposal waits, and the request did not name it in set_aside
# models.EXPIRED, imported above, is the error a ready proposal is failed with once it expires, and the
# refusal of a request that finds it so.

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
    """Fail the team's run left working past usage.STALE_AFTER, whoever started it, and expire each of its ready
    proposals made or last revised more than EXPIRES_AFTER ago, telling the team's other owners and managers of each
    one (CHANGED). `user` is whoever's request reads them, who learns of it from their own answer."""
    now = usage.clock()
    MReorganizeProposal.objects(
        team_id=team_id, status=WORKING, created_date__lt=now - usage.STALE_AFTER
    ).update(set__status=FAILED, set__error=usage.STALLED, set__updated_date=now)
    expiring = MReorganizeProposal.objects(
        team_id=team_id, status=READY, finished_date__lt=now - EXPIRES_AFTER
    ).read_preference(ReadPreference.PRIMARY)
    for proposal_id in expiring.scalar("id"):
        expired = MReorganizeProposal.objects(id=proposal_id, status=READY).update_one(
            set__status=FAILED, set__error=EXPIRED, set__updated_date=now
        )
        if expired:
            tell_others(team_id, proposal_id, user, by=None)


def settled_refusal(seat, proposal_doc, user):
    """settle() the team's proposals, read `proposal_doc` again, and return EXPIRED if it has expired, else None."""
    settle(seat.team_id, user)
    proposal_doc.reload()
    if proposal_doc.status == FAILED and proposal_doc.error == EXPIRED:
        return EXPIRED
    return None


def start_team_proposal(user, set_aside, **run):
    """Start a first proposal of the team's folders for `user`, its owner or a manager, with the settings `run` as
    tasks.run_settings() takes them, setting aside the team's ready proposal when `set_aside` is its id.

    Returns what tasks.start_proposal() returns, the proposal saved with the team's id, `user` as its starter and the
    locks of the team's scope (apps/reorganize/team_scope.py TeamRunScope.locks), or one of its refusals, or {"code":
    NOT_ALLOWED, TEAM_INACTIVE, TEAM_MOVING or NOTHING_TO_ORGANIZE}, {"code": usage.ALREADY_RUNNING, "running_by":
    {user_id, username} of whoever asked for the team's working run, or None when it is the asker's own run that
    works}, or {"code": PROPOSAL_WAITING, "waiting": the ready proposal}. None of them saves a run or counts one.
    """
    seat = team_run_seat(user)
    if seat is None:
        return {"code": NOT_ALLOWED}
    team, refusal = _team_now(seat)
    if refusal:
        return {"code": refusal}
    fields, refusal = tasks.run_settings(**run)
    if refusal:
        return {"code": refusal}
    settle(team.pk, user)
    current = MReorganizeProposal.current_for_team(team.pk)
    if current is not None and current.status == WORKING:
        return _running(team.pk)
    waiting = current if current is not None and current.status == READY else None
    if waiting is not None and set_aside != str(waiting.id):
        return {"code": PROPOSAL_WAITING, "waiting": waiting}
    scope = TeamRunScope(team)
    if scope.nothing_to_organize:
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
        locks=scope.locks(MReorganizeTeamLocks.for_team(team.pk)),
        team_id=team.pk,
        started_by=user.pk,
        **fields,
    )
    if started["code"] == usage.ALREADY_RUNNING:
        return _running(team.pk)
    if waiting is not None:
        _set_aside(team.pk, waiting.id, user)
    return started


def start_team_revision(user, seat, proposal_doc, request):
    """Start a revision of `proposal_doc`, the team's proposal, for `user`, holding `seat` as the team's owner or a
    manager, whoever started it. Returns what tasks.start_revision() returns, or {"code": TEAM_INACTIVE,
    TEAM_MOVING, EXPIRED or NOTHING_TO_ORGANIZE}, and usage.ALREADY_RUNNING carries "running_by" as
    start_team_proposal() gives it. Once it starts, the team's other owners and managers are told (CHANGED).
    """
    team, refusal = _team_now(seat)
    if refusal is None:
        refusal = settled_refusal(seat, proposal_doc, user)
    if refusal:
        return {"code": refusal, "next_date": None}
    scope = TeamRunScope(team)
    if scope.nothing_to_organize:
        return {"code": NOTHING_TO_ORGANIZE, "next_date": None}
    started = tasks.start_revision(
        user, proposal_doc, request, locks=scope.locks(MReorganizeTeamLocks.for_team(team.pk))
    )
    if started["code"] == usage.ALREADY_RUNNING:
        return _running(team.pk)
    if started["code"] == tasks.STARTED:
        tell_others(team.pk, started["proposal"].id, user, by=user)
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


def _team_now(seat):
    """(the team of `seat`, read from its row again, None), or (None, TEAM_INACTIVE or TEAM_MOVING) while it may not
    start a run, as apps/team/sites.py lock_folder_change refuses a change to its folders."""
    team = Team.objects.filter(pk=seat.team_id).first()
    if team is None or team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return None, TEAM_INACTIVE
    if team_moving(team):
        return None, TEAM_MOVING
    return team, None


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
