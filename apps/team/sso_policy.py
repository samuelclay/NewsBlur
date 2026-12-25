"""Single sign-on and everything on the team's Security tab belong to Premium Team Enterprise. Every single sign-on
endpoint asks enterprise_refusal first and answers its refusal as it is (apps/team/sso_views.py), and every change
asks it again under the team row lock (apps/team/sso_domains.py), so a team that is not an active Premium Team
Enterprise team changes nothing here, whatever its client shows.

Require single sign-on (apps/team/sso_require.py turns it on and off) is read here, at sign in only: sign_in_refusal
is the one rule for every door that makes a session. It covers every teammate with an active seat on an active Premium
Team Enterprise team whose connection requires it, except the team's owner and staff, and lets them in only through
their own team's provider (and staff signing in as them). Each door asks it where its own sentence belongs, after a
password is checked, and apps/profile/session_index.py sign_in asks it again before any session is made, so a door
that forgot to ask still makes none. An account that is not Premium Pro (every teammate is) is never covered and
costs nothing here; one that is costs one indexed query, asked once for each account object a request loads."""

from django.core.exceptions import ObjectDoesNotExist
from django.utils.translation import gettext_lazy

from apps.team.models import Team, TeamMember

ENTERPRISE_ONLY = "enterprise_only"

# sso_policy.py: one reason for every team that can't use single sign-on, with the sentence that fits why: its plan is
# Premium Team, or its plan has ended.
NOT_ENTERPRISE_MESSAGE = gettext_lazy("Single sign-on is part of Premium Team Enterprise.")
ENDED_MESSAGE = gettext_lazy("This team's plan has ended, so its single sign-on can't be changed right now.")

# sso_policy.py: how a session is made, as apps/profile/session_index.py sign_in names it. A covered teammate gets one
# only from single sign-on through their own team, or from staff signing in as them.
SSO_METHOD = "sso"
STAFF_METHOD = "staff"

SSO_REQUIRED = "sso_required"
# sso_policy.py: what a covered teammate reads at a door that isn't single sign-on, naming the team. Only someone who
# gave the account's right password, or an Apple or Google sign in already connected to it, ever reads it.
SSO_REQUIRED_MESSAGE = gettext_lazy(
    '%(team)s signs in with single sign-on. Use "Sign in with single sign-on" and your work email.'
)
# sso_policy.py: added for the apps, whichever version asks, so a version without the button says what to do.
SSO_REQUIRED_APP_MESSAGE = gettext_lazy(
    "You'll find \"Sign in with single sign-on\" on the login screen. If it isn't there, update the NewsBlur app."
)

# sso_policy.py: the answer requiring_team keeps on the account object it read, so the door's own question and
# sign_in's question cost one query between them.
_REQUIRING_TEAM = "_nb_requiring_team"
_NOT_READ = object()


class SignInRefusal:
    """Why a door may not sign in a covered teammate: reason sso_required, and the team that requires it."""

    reason = SSO_REQUIRED

    def __init__(self, team):
        self.team = team

    def message(self, app=False):
        """The sentence, in the reader's language, with the apps' sentence after it for a sign in from an app."""
        sentence = str(SSO_REQUIRED_MESSAGE) % {"team": self.team.name}
        if app:
            sentence = "%s %s" % (sentence, SSO_REQUIRED_APP_MESSAGE)
        return sentence


def is_enterprise(team):
    """Whether the team may use single sign-on: an active Premium Team Enterprise team with an owner."""
    return (
        team.plan == Team.PLAN_TEAM_ENTERPRISE and team.status == Team.STATUS_ACTIVE and bool(team.owner_id)
    )


def enterprise_refusal(team):
    """None for an active Premium Team Enterprise team, else the refusal to answer:
    {"code": -1, "reason": "enterprise_only", "message": <one sentence in the reader's language>}."""
    if is_enterprise(team):
        return None
    ended = team.plan == Team.PLAN_TEAM_ENTERPRISE
    return {
        "code": -1,
        "reason": ENTERPRISE_ONLY,
        "message": str(ENDED_MESSAGE if ended else NOT_ENTERPRISE_MESSAGE),
    }


def requiring_team(user, any_plan=False):
    """The team whose Require single sign-on covers user, or None. Covered: an active seat on a team that may use
    single sign-on (is_enterprise, so a team whose plan ended or became Premium Team covers nobody until it is an
    active Premium Team Enterprise team again, its switch kept as it was), whose connection has require_sso_date, and
    the account is neither that team's owner (by the team or by the seat's role) nor staff.

    Staff and anyone who isn't Premium Pro are answered from what is already loaded: is_staff, and the profile, which
    every door loads anyway for its log line (utils/log.py user). Anyone else costs one query, on the index of active
    seats by account, and the answer is kept on this user object for the rest of the request.

    any_plan: ask the seat whatever the account's plan, for a door that never loads the profile, where reading it would
    be a query of its own (apps/oauth/validators.py, the password grant): one query for every account there.
    """
    # sso_policy.py: an account with no id has never been saved, so it holds no seat.
    if user is None or getattr(user, "pk", None) is None or getattr(user, "is_staff", False):
        return None
    kept = getattr(user, _REQUIRING_TEAM, _NOT_READ)
    if kept is not _NOT_READ:
        return kept
    if any_plan:
        is_pro = True
    else:
        try:
            is_pro = bool(user.profile.is_pro)
        except ObjectDoesNotExist:
            is_pro = False
    team = None
    if is_pro:
        seat = (
            TeamMember.objects.select_related("team")
            .filter(
                user_id=user.pk,
                status=TeamMember.STATUS_ACTIVE,
                team__sso_connection__require_sso_date__isnull=False,
            )
            .first()
        )
        if (
            seat is not None
            and is_enterprise(seat.team)
            and seat.role != TeamMember.ROLE_OWNER
            and seat.team.owner_id != user.pk
        ):
            team = seat.team
    setattr(user, _REQUIRING_TEAM, team)
    return team


def requiring_team_now(user):
    """requiring_team asked again for an account whose seat just changed (apps/team/sso_require.py, once a join has
    committed): whatever was kept on this account object, and whatever its loaded profile says of the Premium Pro the
    seat grants, the active seat is read again. One query (none for staff), and the new answer is kept on the object.
    """
    if user is not None and hasattr(user, _REQUIRING_TEAM):
        delattr(user, _REQUIRING_TEAM)
    return requiring_team(user, any_plan=True)


def sign_in_refusal(user, method, team_id=None):
    """None when a door may sign user in by method (apps/profile/session_index.py names them), else a SignInRefusal.
    A covered teammate (requiring_team) is signed in only by single sign-on through the team that covers them
    (method sso with that team's id) or by staff (method staff); every other door is refused. Anyone else is never
    refused here."""
    if method == STAFF_METHOD:
        return None
    team = requiring_team(user)
    if team is None:
        return None
    if method == SSO_METHOD and team_id == team.pk:
        return None
    return SignInRefusal(team)
