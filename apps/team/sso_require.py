"""Require single sign-on, the switch a Premium Team Enterprise team's owner turns on so its teammates sign in only
through the team's provider (POST /team/sso/require in apps/team/sso_views.py, and the require_sso group of the
Security tab's read). What it does at each door is apps/team/sso_policy.py sign_in_refusal's; this module turns it on
and off, says why it can't be turned on yet, and reads it.

It covers every teammate with an active seat on the team except its owner and staff, whatever their email. The owner
keeps signing in with a password, so a provider that breaks never locks anyone out of turning it off.

Turning it on needs the team's single sign-on to work for its teammates now: a domain that counts for single sign-on
(apps/team/sso_domains.py counting_domains), a provider saved, a test sign in by the owner that worked in the last
TEST_WITHIN with an email that would count for a teammate (the connection's tested_email_note is empty), and no failing
daily check of the provider's settings. It keeps when and who, and once that has committed it ends every covered
teammate's listed session that single sign-on didn't make (apps/profile/session_index.py end_sessions), on every
device: sessions made before that list existed aren't in it and stay. OAuth grants are not sessions and keep working.
Turning it off ends nothing. Both are written to Activity. Someone who takes a seat while it is on has the same done
once their join commits, except in the session they joined in (end_other_sessions_at_join).

While it is on, the provider can't be removed (apps/team/sso_connection.py remove_provider), nor the team's last
domain that counts (apps/team/sso_domains.py remove_domain). Saving the provider's settings again keeps it on: a new
issuer, client id or secret clears the last test, and the tab tells the owner a new test is needed (needs_test). A team
that stops being an active Premium Team Enterprise team keeps its switch as it was; sign_in_refusal reads the team's
plan at each sign in, so the switch covers nobody until the team is one again."""

import datetime

import redis
from django.db import transaction
from django.utils.translation import gettext, gettext_lazy, ngettext

from apps.notifications.checkups import DATE_FORMAT
from apps.profile.session_index import end_sessions
from apps.team import sso_connection, sso_domains
from apps.team.models import TeamActivity, TeamIdentity, TeamMember, TeamSSOConnection
from apps.team.notify_feedlist import person
from apps.team.sso_policy import SSO_METHOD, is_enterprise, requiring_team_now
from utils import log as logging

REQUIRE_SSO_ON = "require_sso_on"
REQUIRE_SSO_OFF = "require_sso_off"

# sso_require.py: how recent the owner's test sign in that worked must be to turn the switch on.
TEST_WITHIN = datetime.timedelta(days=30)

# sso_require.py: why the switch can't be turned on now, in the order the Security tab lists them.
NO_VERIFIED_DOMAIN = "no_verified_domain"
PROVIDER_NOT_SAVED = "provider_not_saved"
NOT_TESTED = "not_tested"
TEST_EMAIL_NOT_COUNTED = "test_email_not_counted"
CONNECTION_FAILING = "connection_failing"

REASON_MESSAGES = {
    NO_VERIFIED_DOMAIN: gettext_lazy("Verify a domain first."),
    PROVIDER_NOT_SAVED: gettext_lazy("Save your provider's settings first."),
    NOT_TESTED: gettext_lazy("Try signing in first. A test that worked in the last 30 days is needed."),
    TEST_EMAIL_NOT_COUNTED: gettext_lazy(
        "Your last test's email wouldn't let a teammate join. Fix that at your provider, then try signing in again."
    ),
    CONNECTION_FAILING: gettext_lazy("Your provider's settings couldn't be checked today. Fix that first."),
    # sso_require.py: what can't be undone while it is on (apps/team/sso_connection.py remove_provider,
    # apps/team/sso_domains.py remove_domain).
    sso_connection.REQUIRE_SSO_IS_ON: gettext_lazy("Turn off Require single sign-on first."),
    sso_domains.LAST_DOMAIN: gettext_lazy(
        "Turn off Require single sign-on before removing your last verified domain."
    ),
    "invalid_require": gettext_lazy("Choose whether to require single sign-on."),
}

NEEDS_TEST_MESSAGE = gettext_lazy(
    "Teammates sign in only through your provider, and it hasn't had a test that worked in the last 30 days. Try "
    "signing in to check it."
)
OFF_CONFIRM_MESSAGE = gettext_lazy(
    "Stop requiring single sign-on? Teammates can sign in with their passwords again."
)
# sso_require.py: what someone who just took a seat on a team that requires it reads (apps/team/views.py
# accept_invite): the session they joined in stays, their others not made with single sign-on end
# (end_other_sessions_at_join), and their next sign in is through the team's provider.
JOINED_MESSAGE = gettext_lazy(
    '%(team)s requires single sign-on, so from now on you sign in with "Sign in with single sign-on" and your work '
    "email."
)


def blocking_reasons(team, connection):
    """Why the switch can't be turned on now, as reason words in REASON_MESSAGES's order, or [] when it can. Two
    queries at most: the team's domains that count, and nothing more once the connection is read."""
    reasons = []
    if not sso_domains.counting_domains().filter(team_id=team.pk).exists():
        reasons.append(NO_VERIFIED_DOMAIN)
    if connection is None or not sso_connection.provider_issuer(connection):
        reasons.append(PROVIDER_NOT_SAVED)
        return reasons
    if not _tested_lately(connection):
        reasons.append(NOT_TESTED)
    elif connection.tested_email_note:
        reasons.append(TEST_EMAIL_NOT_COUNTED)
    if connection.failing_since is not None:
        reasons.append(CONNECTION_FAILING)
    return reasons


def covered_user_ids(team):
    """The accounts the switch covers on team: every active seat but the owner's, staff's left out as sign in leaves
    them out (apps/team/sso_policy.py requiring_team)."""
    return list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE)
        .exclude(role=TeamMember.ROLE_OWNER)
        .exclude(user_id=team.owner_id)
        .exclude(user__is_staff=True)
        .order_by("user_id")
        .values_list("user_id", flat=True)
    )


def set_required(member, on):
    """Turn Require single sign-on on or off for the seat member's team, its owner's, under the team row lock. None, or
    a reason: the owner refusals (apps/team/sso_connection.py _locked_owner), then for turning on the first of
    blocking_reasons. Turning on what is on, or off what is off, changes nothing and logs nothing."""
    with transaction.atomic():
        team, seat, reason = sso_connection._locked_owner(member)
        if reason:
            return reason
        connection = TeamSSOConnection.objects.filter(team=team).first()
        is_on = connection is not None and connection.require_sso_date is not None
        if on == is_on:
            return None
        covered = covered_user_ids(team)
        if on:
            reasons = blocking_reasons(team, connection)
            if reasons:
                return reasons[0]
            connection.require_sso_date = datetime.datetime.now()
            connection.require_sso_by = seat.user
            connection.save(update_fields=["require_sso_date", "require_sso_by"])
            TeamActivity.log(team, seat.user, REQUIRE_SSO_ON, teammates=len(covered))
            _end_other_sessions_on_commit(team.pk, covered)
        else:
            connection.require_sso_date = None
            connection.require_sso_by = None
            connection.save(update_fields=["require_sso_date", "require_sso_by"])
            TeamActivity.log(team, seat.user, REQUIRE_SSO_OFF, teammates=len(covered))
    return None


def require_listing(team, seat):
    """The Require single sign-on group of the Security tab (apps/team/sso_views.py _sso_response): whether it is on,
    for the owner and managers; for the owner alone, since when and by whom, how many teammates it covers and how many
    of them have no identity linked with the team's provider yet, why it can't be turned on now (reasons, as words
    with their sentences), whether a new test is needed while it is on, and the two confirmations' sentences.
    """
    connection = TeamSSOConnection.objects.filter(team_id=team.pk).select_related("require_sso_by").first()
    on = connection is not None and connection.require_sso_date is not None
    answer = {
        "on": on,
        "since": None,
        "by": None,
        "covered": None,
        "unlinked": None,
        "can_turn_on": False,
        "reasons": [],
        "needs_test": False,
        "needs_test_message": None,
        "confirm_message": None,
        "off_confirm_message": None,
    }
    if seat.role != TeamMember.ROLE_OWNER:
        return {"require_sso": answer}
    covered = covered_user_ids(team)
    reasons = blocking_reasons(team, connection) if is_enterprise(team) else []
    needs_test = on and NOT_TESTED in reasons
    answer.update(
        since=connection.require_sso_date.strftime(DATE_FORMAT) if on else None,
        by=person(
            connection.require_sso_by_id, connection.require_sso_by and connection.require_sso_by.username
        )
        if on
        else None,
        covered=len(covered),
        unlinked=len(covered) - _linked_count(team, connection, covered),
        can_turn_on=not on and is_enterprise(team) and not reasons,
        reasons=[{"reason": reason, "message": str(REASON_MESSAGES[reason])} for reason in reasons],
        needs_test=needs_test,
        needs_test_message=str(NEEDS_TEST_MESSAGE) if needs_test else None,
        confirm_message=ngettext(
            "Require single sign-on for %(count)s teammate? From now on they sign in only through your provider. "
            "Sessions they started another way end now, on every device they signed in on since NewsBlur added "
            "single sign-on. A device that has stayed signed in since before then stays signed in until they sign "
            "out there.",
            "Require single sign-on for %(count)s teammates? From now on they sign in only through your provider. "
            "Sessions they started another way end now, on every device they signed in on since NewsBlur added "
            "single sign-on. A device that has stayed signed in since before then stays signed in until they sign "
            "out there.",
            len(covered),
        )
        % {"count": len(covered)},
        off_confirm_message=str(OFF_CONFIRM_MESSAGE),
    )
    return {"require_sso": answer}


def joined_message(team, user):
    """The sentence for user, who just took a seat on team, when the team requires single sign-on and so covers them
    from now on (apps/team/sso_policy.py requiring_team), else None. The session they joined in stays: they are in the
    middle of joining (end_other_sessions_at_join ends their others). One query."""
    if user.is_staff or team.owner_id == user.pk or not is_enterprise(team):
        return None
    if not TeamSSOConnection.objects.filter(team_id=team.pk, require_sso_date__isnull=False).exists():
        return None
    return gettext(JOINED_MESSAGE) % {"team": team.name}


def end_other_sessions_at_join(team, user, session_key):
    """Called by apps/team/models.py Team.add_seat, the one place every join gives a seat, in the join's transaction,
    with the team as it locked it, its connection loaded with it. On a team whose switch is on, once the join has
    committed and the rule (apps/team/sso_policy.py requiring_team_now) says the joiner is covered now, every listed
    session of theirs that single sign-on didn't make ends, on every device, except session_key: the session the join
    is made in, so the person can finish what they are doing there (None when there is none, as when a sign in gives
    the seat before it signs anything in). Nothing is ended for a join refused or rolled back, nor for a joiner the rule
    leaves out (the team's owner, staff).

    A join to a team whose switch is off reads and writes nothing more. One to a team whose switch is on asks the rule
    once (one query, none for staff), and for a covered joiner end_sessions' round trips (three at most)."""
    connection = getattr(team, "sso_connection", None)
    if connection is None or connection.require_sso_date is None:
        return
    team_id = team.pk

    def end():
        if requiring_team_now(user) is None:
            return
        try:
            end_sessions(user.pk, keep=session_key, except_methods=(SSO_METHOD,))
        except redis.RedisError as error:
            logging.info(
                " ***> ~FRSessions of user %s not ended at a join to team %s: %s"
                % (user.pk, team_id, error.__class__.__name__)
            )

    transaction.on_commit(end)


def _tested_lately(connection):
    """Whether the owner's last test sign in worked, within TEST_WITHIN. A test that failed after one that worked
    counts as none."""
    return (
        connection.tested_date is not None
        and not connection.last_test_error
        and datetime.datetime.now() - connection.tested_date <= TEST_WITHIN
    )


def _linked_count(team, connection, user_ids):
    """How many of user_ids have a live identity on the team, with the provider saved now when there is one."""
    if not user_ids:
        return 0
    identities = TeamIdentity.objects.filter(team_id=team.pk, ended_date__isnull=True, user_id__in=user_ids)
    issuer = sso_connection.provider_issuer(connection)
    if issuer:
        identities = identities.filter(issuer=issuer)
    return identities.values("user_id").distinct().count()


def _end_other_sessions_on_commit(team_id, user_ids):
    """Once turning it on has committed, every listed session of user_ids that single sign-on didn't make ends, on
    every device. A session server that fails for one account leaves the others to be ended, and is logged."""

    def end():
        ended = 0
        for user_id in user_ids:
            try:
                ended += end_sessions(user_id, except_methods=(SSO_METHOD,))
            except redis.RedisError as error:
                logging.info(
                    " ***> ~FRSessions of user %s not ended for team %s: %s"
                    % (user_id, team_id, error.__class__.__name__)
                )
        logging.info(
            " ---> ~FMRequire single sign-on on team %s: %s sessions of %s teammates ended"
            % (team_id, ended, len(user_ids))
        )

    transaction.on_commit(end)
