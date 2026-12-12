"""An account single sign-on made is closed when its seat ends, and opens again only with a seat on the same team
(apps/team/models.py TeamAccountLock).

Where. Exactly where a removal signs its teammate out (apps/team/sso_sessions.py signs_out_at_removal): a team that is,
at that moment, an active Premium Team Enterprise team with a provider saved. Only an account this team's single
sign-on made (TeamIdentity.made_account) is closed; an account that existed before its person joined stays theirs, and
a removal only signs it out. On a Premium Team, on an Enterprise team with no provider, and when a whole team ends,
lapses or changes plan, nobody's account is closed: none of those ends a seat through Team.remove_member or
TeamMember.leave, the two places that call close_account.

Closing (close_account), in the transaction that ends the seat, under the team row lock: the account is made inactive,
its lock row written (one row for an account, used again if it is closed a second time), and its secret token moved
onto that row while the profile gets a fresh random one nobody is told, so every address made with the old one (its
feed addresses, its newsletter address, the share extension's, autologin and unsubscribe links) finds no account.
Once it commits, the sign out of apps/team/sso_sessions.py runs for it. Inactive, the account gets no session: Django's
ModelBackend refuses it at every password door and on every request of a session signed in through
apps/profile/session_index.py sign_in, Apple and Google refuse it (apps/api/social_auth.py), single sign-on answers
ACCOUNT_CLOSED (apps/team/sso_people.py), and its connected apps are refused (apps/oauth/validators.py).

Opening (open_at_seat), only in the transaction that gives the account a seat on the team that closed it
(Team.add_seat): the lock ends, the kept token goes back on the profile and the account is active, with the seat or not
at all. Nothing else opens it: a payment, a trial, a renewal or a staff upgrade leaves it closed (apps/profile/models.py
Profile.make_user_active), and so does a team's grant (apps/team/grants.py grant_team_pro); a seat on another team is
refused (open_at_seat).

Its own sentence (closed_message) is read only by someone who just proved the account: through the team's provider as
its identity (apps/team/sso_signin.py, apps/api/sso.py), or with its right password (apps/reader/forms.py LoginForm).
Anyone else reads what they read for any account."""

import datetime
import secrets

from django.contrib.auth.models import User
from django.utils.translation import gettext_lazy

from apps.profile.models import Profile
from apps.team.models import TeamAccountLock, TeamIdentity, TeamMember
from apps.team.sso_sessions import sign_out_removed_on_commit, signs_out_at_removal
from utils import log as logging

# sso_accounts.py: the reason word every door answers for a closed account, to someone who just proved it.
ACCOUNT_CLOSED = "account_closed"
# sso_accounts.py: the detail a removal's or a leave's Activity entry carries when it closed the account
# (apps/team/models.py TeamActivity, media/js/newsblur/reader/reader_team.js activity_message).
ACCOUNT_CLOSED_DETAIL = "account_closed"

CLOSED_MESSAGE = gettext_lazy(
    "This account was made by %(team)s's single sign-on and closed when you left the team. "
    "Your sites and folders are kept."
)
# sso_accounts.py: the same, once the team that closed the account is gone and its name with it.
CLOSED_BY_ENDED_TEAM_MESSAGE = gettext_lazy(
    "This account was made by a team's single sign-on and closed when you left the team. "
    "Your sites and folders are kept."
)
REMOVAL_CLOSES_MESSAGE = gettext_lazy(
    "Their account was made by your single sign-on, so removing them also closes it. "
    "Their sites and folders are kept."
)
LEAVING_CLOSES_MESSAGE = gettext_lazy(
    "This account was made by %(team)s's single sign-on, so leaving closes it. Your sites and folders are kept."
)

# sso_accounts.py: as long as Profile.secret_token, in the letters its addresses take (\w in their patterns).
SECRET_TOKEN_BYTES = 6


def closes_account(team, user_id):
    """Whether user_id's seat on team ending now closes their account: the rule names the team as it is now
    (signs_out_at_removal) and this team's single sign-on made the account. One query reads the connection on an
    active Premium Team Enterprise team and one more the identity once the rule names the team; none on any other.
    """
    return signs_out_at_removal(team) and made_by_team(team, user_id)


def made_by_team(team, user_id):
    """Whether team's single sign-on made user_id's account. One query."""
    return TeamIdentity.objects.filter(team_id=team.pk, user_id=user_id, made_account=True).exists()


def close_account(team, member, sign_out=False):
    """Close member's account as their seat on team ends, when closes_account says so; nothing otherwise. Call it in
    the transaction that ends the seat, under the team row lock, once nothing can refuse the end (apps/team/models.py
    Team.remove_member and TeamMember.leave), so the seat's end and the closing commit together or not at all. With
    sign_out, the sign out of apps/team/sso_sessions.py is asked for once this commits, as a leave needs; a removal
    asks for it itself. Returns the detail the seat's Activity entry carries: {"account_closed": True} when this closed
    the account, else {}."""
    if not closes_account(team, member.user_id):
        return {}
    user = member.user
    # sso_accounts.py: the profile row is locked after the team row, as every seat change locks them.
    profile = Profile.objects.select_for_update().get(user_id=user.pk)
    lock = TeamAccountLock.objects.select_for_update().filter(user_id=user.pk).first() or TeamAccountLock(
        user=user
    )
    if lock.pk is None or lock.unlocked_date is not None:
        # sso_accounts.py: a lock still in force already holds the account's own token, which stays.
        lock.kept_secret_token = profile.secret_token
        _set_secret_token(user, secrets.token_hex(SECRET_TOKEN_BYTES))
    lock.team = team
    lock.locked_date = datetime.datetime.now()
    lock.unlocked_date = None
    # sso_accounts.py: what the person asked to be sent belongs to the closing before, so a new closing starts clear.
    lock.export_requested_date = None
    lock.export_sent_date = None
    lock.save()
    User.objects.filter(pk=user.pk).update(is_active=False)
    user.is_active = False
    if sign_out:
        sign_out_removed_on_commit(team.pk, user.pk)
    logging.user(user, "~FC~SBAccount single sign-on made closed with its seat on team %s" % team.pk)
    return {ACCOUNT_CLOSED_DETAIL: True}


def open_at_seat(team, user):
    """Called by Team.add_seat in the transaction that gives user a seat on team, under the team row lock, before the
    seat is written. An open account pays nothing (TeamAccountLock.closed_lock). A closed one opens here and nowhere
    else, for a seat on the team that closed it: the lock ends, the kept token goes back on the profile and the account
    is active, all with the seat or not at all. A seat on any other team can't open it and is refused. Returns None,
    or ACCOUNT_CLOSED for that refusal. The account loaded as user keeps what it read; a caller signing it in reads it
    again (apps/team/sso_signin.py join_team)."""
    lock = TeamAccountLock.closed_lock(user)
    if lock is None:
        return None
    # sso_accounts.py: read again under the profile and lock row locks, taken in the order close_account takes them.
    Profile.objects.select_for_update().get(user_id=user.pk)
    lock = TeamAccountLock.objects.select_for_update().get(pk=lock.pk)
    if lock.unlocked_date is not None:
        return None
    if lock.team_id != team.pk:
        return ACCOUNT_CLOSED
    if lock.kept_secret_token:
        _set_secret_token(user, lock.kept_secret_token)
    lock.unlocked_date = datetime.datetime.now()
    lock.kept_secret_token = None
    lock.save(update_fields=["unlocked_date", "kept_secret_token"])
    User.objects.filter(pk=user.pk).update(is_active=True)
    logging.user(user, "~FC~SBAccount single sign-on made opened again with a seat on team %s" % team.pk)
    return None


def closed_message(lock):
    """The closed account's own sentence, naming the team that closed it, for someone who just proved the account."""
    if lock.team is None:
        return str(CLOSED_BY_ENDED_TEAM_MESSAGE)
    return CLOSED_MESSAGE % {"team": lock.team.name}


def closed_message_for(user):
    """closed_message for user's account when it is closed, else None. One query, only for an inactive account."""
    lock = TeamAccountLock.closed_lock(user)
    return closed_message(lock) if lock is not None else None


def removal_closes_account(team, member_ids, signs_out):
    """For the owner's and managers' Remove confirmation (apps/team/models.py Team.canonical): {"user_ids": the
    teammates among member_ids whose account this team's single sign-on made, so removing them also closes it,
    "message": the sentence a client adds when removing one of them}, or None on a team where the rule doesn't apply.
    signs_out is signs_out_at_removal's answer, which the payload has already read. One query for the whole member
    list, and none where the rule doesn't apply."""
    if not signs_out:
        return None
    made = set(
        TeamIdentity.objects.filter(team_id=team.pk, made_account=True).values_list("user_id", flat=True)
    )
    return {
        "user_ids": [user_id for user_id in member_ids if user_id in made],
        "message": str(REMOVAL_CLOSES_MESSAGE),
    }


def leaving_closes_account(team, membership, made_user_ids=None):
    """For the viewer's own Leave confirmation (apps/team/models.py Team.canonical): the sentence saying leaving closes
    their account, or None. The owner can't leave, so theirs is None and costs nothing. made_user_ids is
    removal_closes_account's list when the payload has it (a manager's), so nothing more is read; else the rule is read
    here, one query on an active Premium Team Enterprise team and none on any other, and the identity one more where
    the rule applies."""
    if membership.role == TeamMember.ROLE_OWNER:
        return None
    if made_user_ids is not None:
        closes = membership.user_id in made_user_ids
    else:
        closes = closes_account(team, membership.user_id)
    return LEAVING_CLOSES_MESSAGE % {"team": team.name} if closes else None


def _set_secret_token(user, token):
    """Put token on user's profile, and on the profile already loaded with user, so a save of that one writes it
    too. A fresh token is random, 48 bits, so it names no other profile."""
    Profile.objects.filter(user_id=user.pk).update(secret_token=token)
    if User.profile.is_cached(user):
        user.profile.secret_token = token
