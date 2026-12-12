"""Two rules about how long a teammate of a Premium Team Enterprise team stays signed in, both built on the list of each
account's sessions (apps/profile/session_index.py).

The session length limit. The team's owner chooses how long a session may last (TeamSSOConnection.session_days): no
limit, or a whole number of days from MIN_SESSION_DAYS to MAX_SESSION_DAYS (set_session_days, POST
/team/sso/session_days in apps/team/sso_views.py).
It covers every listed session of everyone with an active seat on an active Premium Team Enterprise team, the owner
included, on the web and in the apps, whatever made it, counted from when it signed in. Nothing reads it while a
request is signed in: every ten minutes a task (apps/team/tasks.py EndLongTeamSessions) ends the sessions older than
their team's limit (end_long_sessions), so a session lasts at most the limit and one sweep more. Setting it ends
nothing by itself; the next sweep does. OAuth grants are not sessions and are not limited.

Signing out at a removal. When someone else removes a teammate (apps/team/models.py Team.remove_member) from a team that
is at that moment an active Premium Team Enterprise team with a provider saved, once the removal has committed the
person's listed sessions end on every device and the connected apps acting as them are disconnected (REMOVAL_STEPS).
Leaving on one's own ends nothing. The account's secret token stays as it is: it is also their newsletter address and
their feed addresses, which are theirs to keep, and with the seat ended it reaches nothing of the team. Sessions made
before the list existed aren't in it and stay.

Both are bounded by a moment: the sweep by each team's limit back from now, a removal by when it committed. A step the
session server or the database fails is logged with the account's and team's ids alone and retried by a task with
backoff (apps/team/tasks.py SignOutRemovedTeammate), and a retry, however late, ends only the sessions signed in and the
grants made before that moment, so a person who signs in again afterwards keeps that session."""

import datetime
import time

import redis
from django.db import DatabaseError, transaction
from django.db.models import Q
from django.utils.translation import gettext_lazy
from oauth2_provider.models import (
    get_access_token_model,
    get_grant_model,
    get_id_token_model,
    get_refresh_token_model,
)

from apps.profile.session_index import (
    end_sessions,
    list_key,
    read_listing,
    session_server,
)
from apps.team import sso_connection
from apps.team.models import Team, TeamActivity, TeamMember, TeamSSOConnection
from apps.team.sso_policy import is_enterprise
from utils import log as logging

SESSION_DAYS_CHANGED = "session_days_changed"

# sso_sessions.py: the session lengths an owner may set, a whole number of days from the first to the second. No limit
# is None, sent as an empty days.
MIN_SESSION_DAYS = 1
MAX_SESSION_DAYS = 365
SECONDS_A_DAY = 24 * 60 * 60
# sso_sessions.py: how many teammates' lists the sweep reads from the session server in one round trip.
SWEEP_BATCH_SIZE = 200
# sso_sessions.py: the attribute signs_out_at_removal leaves the connection it read on the team object, so the team
# payload's personal email key (apps/team/sso_recovery.py personal_email_payload) reads require_sso_date from it at no
# cost. signs_out_at_removal itself always reads it again.
KEPT_CONNECTION = "_nb_sso_connection"

INVALID_SESSION_DAYS = "invalid_session_days"
NO_CONNECTION = "no_connection"
# sso_sessions.py: the session length's own sentences for its refusals (refusal), %(min)s and %(max)s being the
# smallest and largest number of days. no_connection is the reason word joining at first sign in uses too, worded here
# for this setting.
MESSAGES = {
    INVALID_SESSION_DAYS: gettext_lazy(
        "Type a whole number of days from %(min)s to %(max)s, or leave it empty for no limit."
    ),
    NO_CONNECTION: gettext_lazy("Choose your provider before setting how long teammates stay signed in."),
}
SESSION_LENGTH_HINT = gettext_lazy(
    "Teammates sign in again after this long, on the web and in the apps. This includes you."
)
# sso_sessions.py: what each client adds to its Remove confirmation on a team where a removal signs the person out
# (removal_sign_out_message). Sessions made before the list existed aren't found, so it promises no more than the
# devices signed in on since.
REMOVAL_MESSAGE = gettext_lazy(
    "Removing them also signs them out of NewsBlur on every device they signed in on since NewsBlur added single "
    "sign-on, and disconnects the apps they connected to their account."
)


def chosen_session_days(value):
    """(days, None) for the days a client sent: empty is no limit (None), else a whole number from MIN_SESSION_DAYS
    to MAX_SESSION_DAYS. Anything else (0, a number past the largest, a negative number, a fraction, a word, a missing
    value) is (None, INVALID_SESSION_DAYS)."""
    if value is None:
        return None, INVALID_SESSION_DAYS
    text = value.strip()
    if not text:
        return None, None
    if text.isdecimal() and MIN_SESSION_DAYS <= int(text) <= MAX_SESSION_DAYS:
        return int(text), None
    return None, INVALID_SESSION_DAYS


def refusal(reason):
    """The answer to one of the session length's own refusals, its sentence naming the range."""
    message = str(MESSAGES[reason]) % {"min": MIN_SESSION_DAYS, "max": MAX_SESSION_DAYS}
    return {"code": -1, "reason": reason, "message": message}


def set_session_days(member, days):
    """The team's owner sets its session length limit (days, or None for no limit), under the team row lock, written
    to Activity with the old and new values when it changes. Nothing ends here: the next sweep does (end_long_sessions).
    None, or a reason: the owner refusals (apps/team/sso_connection.py _locked_owner), then no_connection before the
    owner has chosen a protocol, since the limit is kept on the team's connection."""
    with transaction.atomic():
        team, seat, reason = sso_connection._locked_owner(member)
        if reason:
            return reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        if connection is None:
            return NO_CONNECTION
        if connection.session_days != days:
            old_days = connection.session_days
            connection.session_days = days
            connection.save(update_fields=["session_days"])
            TeamActivity.log(team, seat.user, SESSION_DAYS_CHANGED, old_days=old_days, days=days)
    return None


def session_length_listing(team, seat):
    """The session length group of the Security tab as the seat reads it (apps/team/sso_views.py _sso_response): the
    limit for the owner and managers; for the owner alone the smallest and largest number of days it takes, whether
    they can change it now, the hint, and why not when the team has no connection yet. One query, for the
    connection."""
    connection = TeamSSOConnection.objects.filter(team_id=team.pk).first()
    answer = {
        "days": connection.session_days if connection else None,
        "min_days": None,
        "max_days": None,
        "can_change": False,
        "hint": None,
        "refusal": None,
    }
    if seat.role == TeamMember.ROLE_OWNER:
        enterprise = is_enterprise(team)
        no_connection = refusal(NO_CONNECTION)
        answer.update(
            min_days=MIN_SESSION_DAYS,
            max_days=MAX_SESSION_DAYS,
            can_change=enterprise and connection is not None,
            hint=str(SESSION_LENGTH_HINT),
            refusal=(
                {"reason": no_connection["reason"], "message": no_connection["message"]}
                if enterprise and connection is None
                else None
            ),
        )
    return {"session_length": answer}


def end_long_sessions(now=None):
    """The sweep (apps/team/tasks.py EndLongTeamSessions): for each active Premium Team Enterprise team whose limit is
    set, every listed session of each active seat, the owner's included, that signed in longer ago than the limit ends,
    on every device. A session whose time can't be read counts as older than any limit. Everyone else (no limit, a
    Premium Team that still carries a number from when it was Enterprise, a team no longer active, a seat that ended,
    anyone on no team) is not read at all.

    What it costs grows with the teams that set a limit and their seats, never with the accounts on the site: one query
    for those seats, the session server's lists read SWEEP_BATCH_SIZE teammates to a round trip, then end_sessions only
    for an account that has a session to end. A batch or an account the session server fails is logged and left to the
    next sweep. Returns how many sessions ended."""
    now = time.time() if now is None else now
    seats = list(
        TeamMember.objects.filter(
            status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__plan=Team.PLAN_TEAM_ENTERPRISE,
            team__owner__isnull=False,
            team__sso_connection__session_days__gt=0,
        )
        .order_by("user_id")
        .values_list("user_id", "team_id", "team__sso_connection__session_days")
    )
    if not seats:
        return 0
    server = session_server()
    ended = 0
    for start in range(0, len(seats), SWEEP_BATCH_SIZE):
        batch = seats[start : start + SWEEP_BATCH_SIZE]
        try:
            pipeline = server.pipeline(transaction=False)
            for user_id, _, _ in batch:
                pipeline.hgetall(list_key(user_id))
            listings = pipeline.execute()
        except redis.RedisError as error:
            logging.info(
                " ***> ~FRSession length limit: %s teammates' sessions not read: %s"
                % (len(batch), error.__class__.__name__)
            )
            continue
        for (user_id, team_id, days), fields in zip(batch, listings):
            signed_in_before = now - days * SECONDS_A_DAY
            if not any(
                made["signed_in"] is None or made["signed_in"] < signed_in_before
                for made in read_listing(fields).values()
            ):
                continue
            try:
                ended += end_sessions(user_id, signed_in_before=signed_in_before)
            except redis.RedisError as error:
                logging.info(
                    " ***> ~FRSession length limit: sessions of user %s on team %s not ended: %s"
                    % (user_id, team_id, error.__class__.__name__)
                )
    logging.info(" ---> ~FMSession length limit: %s sessions ended among %s teammates" % (ended, len(seats)))
    return ended


def signs_out_at_removal(team):
    """Whether a teammate someone removes from team now is signed out: the team is an active Premium Team Enterprise
    team (apps/team/sso_policy.py is_enterprise) with a provider saved. One query reads the connection, and none for
    any other team."""
    if not is_enterprise(team):
        return False
    connection = TeamSSOConnection.objects.filter(team_id=team.pk).first()
    setattr(team, KEPT_CONNECTION, connection)
    return connection is not None and sso_connection._has_provider(connection)


def removal_sign_out_message(team):
    """The sentence each client adds to its Remove confirmation on a team where a removal signs the person out, or None
    (apps/team/models.py Team.canonical, for the owner and managers)."""
    return str(REMOVAL_MESSAGE) if signs_out_at_removal(team) else None


def sign_out_removed_on_commit(team_id, user_id):
    """The one place a removal signs its teammate out: call it in the transaction that ends the seat of user_id, under
    the team row lock, once nothing can refuse the end (apps/team/models.py Team.remove_member does; so will SCIM's
    deactivation). The team and its connection are read here, as the lock holds them, so the rule answers for the team
    as it is at the removal (signs_out_at_removal). Nothing happens before the removal commits, nor for one refused or
    rolled back, and the removal never fails because of it. Returns whether it will sign the person out."""
    team = Team.objects.filter(pk=team_id).first()
    if team is None or not signs_out_at_removal(team):
        return False
    transaction.on_commit(lambda: _sign_out_once_committed(user_id, team_id))
    return True


def sign_out_removed(user_id, team_id, ended_at, steps=None):
    """What a removal ends for user_id, removed from team_id at ended_at (a Unix time, when the removal committed): each
    step of REMOVAL_STEPS named in steps (all of them by default), in order, each whatever happened to the one before.
    Every step ends only what was signed in or granted before ended_at, so it may run again, however late. Returns the
    names of the steps the session server or the database failed, for the caller to retry; each failure is logged with
    the account's and team's ids and the error's class, never an email, token or session key."""
    failed = []
    # sso_sessions.py: a step a retry names that this release no longer has is skipped.
    for step in [step for step in steps or REMOVAL_STEPS if step in REMOVAL_STEPS]:
        try:
            ended = REMOVAL_STEPS[step](user_id, ended_at)
        except (redis.RedisError, DatabaseError) as error:
            logging.info(
                " ***> ~FRSigning out user %s removed from team %s: %s not finished: %s"
                % (user_id, team_id, step, error.__class__.__name__)
            )
            failed.append(step)
        else:
            logging.info(
                " ---> ~FMSigning out user %s removed from team %s: %s, %s ended"
                % (user_id, team_id, step, ended)
            )
    return failed


def _sign_out_once_committed(user_id, team_id):
    """Run once the removal has committed, in the removal's own request: every step now, bounded by this moment, and
    what is left handed to the retry task. The removal has already committed, so nothing raised here may fail its
    answer."""
    ended_at = time.time()
    try:
        failed = sign_out_removed(user_id, team_id, ended_at)
    except Exception as error:
        # sso_sessions.py: anything but the session server's and the database's errors, which sign_out_removed
        # catches itself, is logged and left to the retry whole, so the removal's answer stands.
        logging.info(
            " ***> ~FRSigning out user %s removed from team %s failed: %s"
            % (user_id, team_id, error.__class__.__name__)
        )
        failed = list(REMOVAL_STEPS)
    if failed:
        _retry_later(user_id, team_id, ended_at, failed)


def _retry_later(user_id, team_id, ended_at, steps):
    # sso_sessions.py: apps/team/tasks.py imports this module.
    from apps.team.tasks import SignOutRemovedTeammate

    try:
        SignOutRemovedTeammate.delay(user_id=user_id, team_id=team_id, ended_at=ended_at, steps=steps)
    except Exception as error:
        # sso_sessions.py: a broker that can't take the task mustn't fail the removal's answer either.
        logging.info(
            " ***> ~FRSigning out user %s removed from team %s: retry of %s not queued: %s"
            % (user_id, team_id, ", ".join(steps), error.__class__.__name__)
        )


def _end_listed_sessions(user_id, ended_at):
    """Every session listed for the account and signed in before ended_at, on every device."""
    return end_sessions(user_id, signed_in_before=ended_at)


def _disconnect_apps(user_id, ended_at):
    """Deletes what lets a connected app act as the account, granted before ended_at: the codes given and not yet
    exchanged, the access and refresh tokens and their ID tokens, and every access and refresh token refreshed from
    those since, however many times, so an app that refreshed while this step waited for a retry is disconnected too.
    A grant the person makes after ended_at, from a sign in of their own, stays. A row whose time can't be read counts
    as made before. One transaction; returns how many tokens and codes went."""
    AccessToken = get_access_token_model()
    RefreshToken = get_refresh_token_model()
    Grant = get_grant_model()
    IDToken = get_id_token_model()
    before = Q(created__lt=datetime.datetime.fromtimestamp(ended_at)) | Q(created__isnull=True)
    with transaction.atomic():
        codes, _ = Grant.objects.filter(before, user_id=user_id).delete()
        access_ids = set(AccessToken.objects.filter(before, user_id=user_id).values_list("pk", flat=True))
        refresh_ids = set(RefreshToken.objects.filter(before, user_id=user_id).values_list("pk", flat=True))
        while True:
            refreshed = set(
                AccessToken.objects.filter(user_id=user_id, source_refresh_token_id__in=refresh_ids)
                .exclude(pk__in=access_ids)
                .values_list("pk", flat=True)
            )
            renewed = set(
                RefreshToken.objects.filter(user_id=user_id, access_token_id__in=access_ids | refreshed)
                .exclude(pk__in=refresh_ids)
                .values_list("pk", flat=True)
            )
            if not refreshed and not renewed:
                break
            access_ids |= refreshed
            refresh_ids |= renewed
        id_token_ids = set(IDToken.objects.filter(before, user_id=user_id).values_list("pk", flat=True))
        id_token_ids |= set(
            AccessToken.objects.filter(pk__in=access_ids, id_token__isnull=False).values_list(
                "id_token_id", flat=True
            )
        )
        RefreshToken.objects.filter(pk__in=refresh_ids).delete()
        AccessToken.objects.filter(pk__in=access_ids).delete()
        IDToken.objects.filter(pk__in=id_token_ids).delete()
    return codes + len(access_ids) + len(refresh_ids) + len(id_token_ids)


# sso_sessions.py: what a removal ends, in the order it is ended. The account's secret token is not among them (the
# owner's decision, in the module's docstring).
REMOVAL_STEPS = {
    "sessions": _end_listed_sessions,
    "connected_apps": _disconnect_apps,
}
