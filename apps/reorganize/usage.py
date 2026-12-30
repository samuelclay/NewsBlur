"""How often an account may ask for a reorganization proposal, and whether it may apply one.

Anyone may ask for a proposal and review it. Applying one needs Premium Archive or Premium Pro,
which apps/reorganize/apply.py enforces. Every account has a cap of DAILY_RUNS runs in any 24
hours. An account without Premium Archive also gets only MONTHLY_RUNS runs per calendar month in its
own time zone, and Premium Archive and Pro have no monthly limit. A user has one run working at a
time.

Runs are counted from the MReorganizeProposal documents by created_date. Every run that asked the
model counts toward the DAILY_RUNS cap, failed or not, since its calls cost the same either way. A
run that failed before asking it anything (UNCOUNTED_ERRORS) counts toward nothing. The monthly
allowance is used only by a run that did not fail. Every date here is naive UTC, as the documents
store them.

A revision of a proposal costs one small model call, so it counts toward none of those limits,
whether it succeeds or fails. Besides the one run at a time, revisions have only a ceiling of
DAILY_REVISIONS in any 24 hours on every plan, against abuse, which no reader revising by hand
reaches. Revisions are counted in the rolling day as runs are: every one that asked the model,
failed or not, and none that failed before asking it anything. Each one is kept as an
MReorganizeProposal, which /monitor/reorganize (apps/monitor/views/newsblur_reorganize.py) reports
apart from first proposals.
"""

import datetime

import pytz
from django.db import models
from mongoengine.queryset.visitor import Q
from pymongo import ReadPreference

from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.reorganize.apply import NOT_FOUND, TEAM_PROPOSAL
from apps.reorganize.generate import NO_API_KEY, NOTHING_TO_ORGANIZE
from apps.reorganize.models import FAILED, WORKING, MReorganizeProposal
from apps.reorganize.team_scope import (
    NOT_ALLOWED,
    TEAM_INACTIVE,
    TEAM_MOVING,
    team_seat,
)
from apps.team.sites import TeamSites

MONTHLY_RUNS = 1
DAILY_RUNS = 10
DAILY_REVISIONS = 50
DAY = datetime.timedelta(hours=24)
# The task's time limit in apps/reorganize/tasks.py ends every run well before this, so a run still
# working after it was left behind by a worker that went away.
STALE_AFTER = datetime.timedelta(minutes=20)

# Readers by plan, as archive_readers() splits them: Premium Archive or Pro, and every other plan.
ARCHIVE_PLAN = "archive"
OTHER_PLAN = "other"
PLANS = (ARCHIVE_PLAN, OTHER_PLAN)

# Refusals from can_start().
ALREADY_RUNNING = "already_running"  # another run for this user is still working
MONTHLY_LIMIT = "monthly_limit"  # an account without Premium Archive has had this month's run
DAILY_CAP = "daily_cap"  # the account has made DAILY_RUNS runs in the last 24 hours
DAILY_REVISION_CAP = "daily_revisions"  # the account has made DAILY_REVISIONS revisions in the last 24 hours

# The error a stale run is failed with (fail_stale_runs).
STALLED = "stalled"
# usage.py: the error a stale team's run is failed with when no task began it (fail_stale_runs).
NOT_STARTED = "not_started"
# The error _start() in apps/reorganize/tasks.py fails a run with when the broker would not queue it.
NOT_QUEUED = "not_queued"

# The errors of runs that failed before anything asked the model: the ones generate_proposal() and
# revise_proposal() in apps/reorganize/generate.py fail with before their first call, a run never
# queued, a team's run no task began, a revision whose proposal was gone when its task began, and a
# team's run whose task found the team lapsed or being handed over, or its asker no longer the team's
# owner or a manager (apps/reorganize/tasks.py _team_scope). TEAM_PROPOSAL is what the task failed
# every team run with before it made team proposals, so such a run stays uncounted.
UNCOUNTED_ERRORS = (
    NO_API_KEY,
    NOTHING_TO_ORGANIZE,
    NOT_QUEUED,
    NOT_STARTED,
    NOT_FOUND,
    NOT_ALLOWED,
    TEAM_INACTIVE,
    TEAM_MOVING,
    TEAM_PROPOSAL,
)

# The windows limits() reports.
MONTH = "month"  # a calendar month in the user's time zone
ROLLING_DAY = "day"  # the 24 hours up to now


def clock():
    """Now, as naive UTC."""
    return datetime.datetime.utcnow()


def can_start(user, revision=False):
    """Whether `user` may start a run now, or a revision when `revision` is true.

    Returns {"allowed": True}, or {"allowed": False, "code": one of the refusals above,
    "next_date": when the limit next lets a run through, or None}. A run left working longer than
    STALE_AFTER is failed first, so it neither blocks a new run nor counts. A revision is refused
    only while another run works or at DAILY_REVISIONS in the last 24 hours, and that refusal also
    carries "limit", DAILY_REVISIONS, which the dialog's sentence names.
    """
    now = clock()
    fail_stale_runs(now, user, user_id=user.pk)
    if _is_running(user.pk):
        return {"allowed": False, "code": ALREADY_RUNNING, "next_date": None}
    if revision:
        day = _rolling_day(user.pk, now, DAILY_REVISIONS, revisions=True)
        if day["remaining"] == 0:
            return {
                "allowed": False,
                "code": DAILY_REVISION_CAP,
                "next_date": day["next_date"],
                "limit": DAILY_REVISIONS,
            }
        return {"allowed": True}
    window = _window(user, now)
    if window["remaining"] == 0:
        code = MONTHLY_LIMIT if window["period"] == MONTH else DAILY_CAP
        return {"allowed": False, "code": code, "next_date": window["next_date"]}
    return {"allowed": True}


def limits(user):
    """What the Organize sites dialog explains before the user starts a run.

    Returns {"can_apply": whether the user may apply a proposal, "period": MONTH or ROLLING_DAY,
    "limit": runs allowed in it, "remaining": runs left in it, "next_date", "running": whether a run
    is working, "sites_left": how many more active sites the user's plan, or on a team the team, has
    room for now, or None for no limit (sites_left), "team_name": the name of the user's active
    team, whatever their role, or None on no team}. The period is ROLLING_DAY with Premium Archive
    or Pro, and MONTH without unless the 24 hours are used up and the month is not. For MONTH,
    next_date is when the month resets. For ROLLING_DAY it is when the next run counted now stops
    counting, or None if no run counts.

    team_name and sites_left share one seat lookup, which already holds the team (team_seat), so
    team_name costs no query of its own, and the lookup costs nothing at all without Premium Pro.
    """
    now = clock()
    fail_stale_runs(now, user, user_id=user.pk)
    seat = team_seat(user)
    return {
        "can_apply": _has_archive(user),
        **_window(user, now),
        "running": _is_running(user.pk),
        "sites_left": sites_left(user),
        "team_name": seat.team.name if seat is not None else None,
    }


def sites_left(user):
    """How many more active sites `user` has room for now, or None when there is no limit. For
    someone on an active team, whatever their role and for a personal run or a team run, it is the
    room the team shares: the team's limit less the distinct active sites of everyone holding a seat
    (apps/team/sites.py TeamSites), never below 0. It is one number about the whole team, and no
    answer says which sites a teammate follows, so a review on a team can only estimate what an
    apply will add from it and the reader's own choices. The apply counts exactly, under the team's
    lock: a suggested site a teammate follows takes no room and a muted one a teammate still follows
    frees none (apps/reorganize/apply.py _refused_adds), and its result names each suggested site it
    left out. Otherwise it is the plan's limit, the one add_feed_ids() in
    apps/reader/subscription_batch.py enforces, less the person's active sites."""
    seat = team_seat(user)
    if seat is not None:
        return max(0, TeamSites(seat.team_id).room_for([]).room)
    limit = user.profile.add_feed_limit
    if not limit:
        return None
    return max(0, limit - UserSubscription.objects.filter(user=user, active=True).count())


def _window(user, now):
    """The window that limits a new run now. With both used up, the one that stays used up longer."""
    day = _day_window(user.pk, now)
    if _has_archive(user):
        return day
    month = _month_window(user, now)
    if day["remaining"] == 0 and (month["remaining"] > 0 or day["next_date"] > month["next_date"]):
        return day
    return month


def _day_window(user_id, now):
    return {
        "period": ROLLING_DAY,
        "limit": DAILY_RUNS,
        **_rolling_day(user_id, now, DAILY_RUNS, revisions=False),
    }


def _rolling_day(user_id, now, limit, revisions):
    """{"remaining", "next_date"} for `limit` first runs, or revisions when `revisions` is true, in
    the 24 hours up to `now`. One counts unless it failed before asking the model anything
    (UNCOUNTED_ERRORS). next_date is when the one counted now that must stop counting for another to
    start stops counting, or None if none counts."""
    dates = _run_dates(
        user_id,
        Q(status__ne=FAILED) | Q(error__nin=UNCOUNTED_ERRORS),
        revises__exists=revisions,
        created_date__gt=now - DAY,
    )
    return {
        "remaining": max(0, limit - len(dates)),
        "next_date": dates[max(0, len(dates) - limit)] + DAY if dates else None,
    }


def _month_window(user, now):
    start, end = _calendar_month(user, now)
    dates = _run_dates(
        user.pk, Q(status__ne=FAILED), revises__exists=False, created_date__gte=start, created_date__lt=end
    )
    return {
        "period": MONTH,
        "limit": MONTHLY_RUNS,
        "remaining": max(0, MONTHLY_RUNS - len(dates)),
        "next_date": end,
    }


def _has_archive(user):
    return bool(user.profile.is_archive or user.profile.is_pro)


def archive_readers(user_ids):
    """Those of `user_ids` with Premium Archive or Pro now, the plans _has_archive() lets apply a
    proposal. /monitor/reorganize (apps/monitor/views/newsblur_reorganize.py) and the growth prompt's
    counts (prompt_event in apps/reorganize/views.py) split readers by it into PLANS."""
    if not user_ids:
        return set()
    return set(
        Profile.objects.filter(
            models.Q(is_archive=True) | models.Q(is_pro=True), user_id__in=user_ids
        ).values_list("user_id", flat=True)
    )


def _run_dates(user_id, counted, **date_range):
    """The created dates of the user's runs in `date_range` that match `counted`, oldest first."""
    return list(
        MReorganizeProposal.objects(counted, user_id=user_id, **date_range)
        .read_preference(ReadPreference.PRIMARY)
        .order_by("created_date")
        .scalar("created_date")
    )


def _is_running(user_id):
    working = MReorganizeProposal.objects(user_id=user_id, status=WORKING)
    return working.read_preference(ReadPreference.PRIMARY).only("id").first() is not None


def fail_stale_runs(now, asker, **owner):
    """Fail the runs of `owner` left working past STALE_AFTER: user_id= for every run a person asked for, a team's
    included, as can_start() and limits() ask, or team_id= for a team's, as apps/reorganize/team_proposals.py
    settle() asks. Every stale run is failed here, whichever asks first, and nothing is returned: what a caller
    learns of a failed run it reads from the run, and the team is told from here.

    A team's run that no task began (MReorganizeProposal.began_date unset), such as one taken by a task that cannot
    run a team's, is failed with NOT_STARTED, which counts against nothing. Every other run is failed with STALLED,
    which counts: a team's run whose task began and then stopped, and a person's own run, begun or not. A run is
    failed only while it is still working, so one a task finishes meanwhile keeps its outcome, and a team's run is
    failed as never begun only while no task has begun it.

    The request whose update fails a team's run tells the team's other owners and managers of it, once,
    whichever request that is: one of the starter's own, reading their limits on their own folders or the
    team's or starting a run, as much as another manager's reading of the team's proposals. Each of them but
    `asker`, the User whose request it is, hears CHANGED naming nobody (apps/reorganize/team_proposals.py
    tell_others). A person's own run is told to nobody."""
    stale = MReorganizeProposal.objects(status=WORKING, created_date__lt=now - STALE_AFTER, **owner)
    for run in stale.read_preference(ReadPreference.PRIMARY).only("id", "team_id", "began_date"):
        if run.team_id is not None and run.began_date is None:
            error, still = NOT_STARTED, {"began_date": None}
        else:
            error, still = STALLED, {}
        failed = MReorganizeProposal.objects(id=run.id, status=WORKING, **still).update_one(
            set__status=FAILED, set__error=error, set__updated_date=now
        )
        if failed and run.team_id is not None:
            # usage.py: imported here, since apps/reorganize/team_proposals.py imports this module. Told only by the
            # request whose update failed the run, so a run is told once however many requests read it at once.
            from apps.reorganize.team_proposals import tell_others

            tell_others(run.team_id, run.id, asker, by=None)


def _calendar_month(user, now):
    """(start, end) of the calendar month `now` falls in, in the user's time zone."""
    zone = _time_zone(user)
    local = pytz.UTC.localize(now).astimezone(zone)
    first = datetime.datetime(local.year, local.month, 1)
    if local.month == 12:
        following = datetime.datetime(local.year + 1, 1, 1)
    else:
        following = datetime.datetime(local.year, local.month + 1, 1)
    return _naive_utc(zone.localize(first)), _naive_utc(zone.localize(following))


def _time_zone(user):
    """The user's time zone, read as apps/ask_ai/usage.py reads it, or UTC if it is unknown."""
    try:
        return pytz.timezone(str(user.profile.timezone or "UTC"))
    except pytz.UnknownTimeZoneError:
        return pytz.UTC


def _naive_utc(moment):
    return moment.astimezone(pytz.UTC).replace(tzinfo=None)
