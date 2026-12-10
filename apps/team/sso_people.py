"""Who a person the team's identity provider signed in is on NewsBlur (resolve), the one answer for every door single
sign-on has: OpenID Connect now and SAML later, the web now and the apps later. apps/team/sso_signin.py acts on what it
answers: it signs the account in, asks the person to prove an account is theirs, asks them to join, or shows why not.

resolve runs only after every check of the provider's answer passed (apps/team/sso_oidc.py), and goes in order:
1. A live identity (apps/team/models.py TeamIdentity) for the team, the issuer and the subject: that account, signed in,
   whatever the provider says of the email. Someone a manager removed from the team is refused. Someone who left is
   signed in and not joined, and asked to join again when this sign in may give a seat (below). Someone who never held
   a seat here is signed in, and when this sign in may give a seat, joins if single sign-on made their account, or is
   asked to join if it existed before.
2. No identity, and the provider vouches for its email (vouched_email: it didn't say the address is unverified, and
   any organization it names for the account is the email's own domain, which Google's issuer must name), which is on
   one of the team's verified domains (apps/team/sso_domains.py verified_domain_of):
   - no account uses the email: a new account is made, with a username from the email (username_from_email), an
     unusable password and the provider's email, the identity is stored as having made it, and it takes its seat. With
     the team full or joining off, no account is made.
   - one account uses it: nothing is linked on the email. Its owner proves the account is theirs with its password
     (apps/team/sso_signin.py link_account) or a link mailed to the account's own address (mail_link), and only then
     is the identity linked (link) and the person asked to join (join).
   - several accounts use it: the person names theirs by its username and proves it with its password, and nothing
     says which usernames those are.
3. Anything else (no email, one the provider doesn't vouch for, an email on no verified domain): nothing is made or
   linked by itself. Someone signed in to NewsBlur in that browser may link this sign in to that account, the session
   being the proof (apps/team/sso_signin.py link_session), and is then signed in: with the seat an invite gave them,
   or told to ask the team's owner for an invite, since this sign in gives none. Anyone else is told to sign in first,
   or, on a team that requires single sign-on, where a teammate's password signs nothing in, names their account by its
   username and proves it with its password in this sign in; that links and signs in as the session link does.

A sign in gives a seat (a new account's, Join, or Join again) only when its email counts (vouched_email) and is on one
of the team's verified domains, and the person may join now (on no other team, joining on, room left): _join_refusal
decides it for every one of them, with the team row locked as the seat is given. Everyone else joins by invite
(apps/team/models.py TeamInvite.accept).

While the team's SCIM is on (apps/team/scim.py), its directory's record for the email this sign in vouches for
(_directory_record) is tied to the account the sign in resolved (_tie_directory_record), and it changes three things:
an active record lets the person join with joining at first sign in off; an inactive one refuses the seat
(DIRECTORY_INACTIVE), whatever joining says, though an invite still works; and someone a removal ended comes back, as
someone who left does, once their record became active after their seat ended (TeamDirectoryUser.brings_back). The
domain rule, the other team rule and the seat limit still stand. A team with SCIM off reads no record.

Every change takes an advisory lock on the team, the issuer and the subject first, then the team row lock (then the
Profile and grant rows, through Team.add_seat), so two first sign ins of one subject make one account and one identity.
A seat comes from Team.add_seat, the same join an invite makes, with via "sso". Activity names a person by their
account and an email by its domain alone; no log line carries an email, a password or a token."""

import datetime
import hashlib
import re
import secrets

from django import forms
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import IntegrityError
from django.db import connection as database
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When

from apps.reader.forms import SignupForm
from apps.team import sso_domains
from apps.team.models import (
    Team,
    TeamAccountLock,
    TeamActivity,
    TeamDirectoryUser,
    TeamIdentity,
    TeamInvite,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.sso_accounts import ACCOUNT_CLOSED
from apps.team.sso_policy import is_enterprise
from utils import log as logging

VIA_SSO = "sso"

SSO_LINKED = "sso_linked"
SSO_JOIN_REFUSED = "sso_join_refused"

# sso_people.py: why a sign in signs nobody in, each with its sentence in apps/team/sso_signin.py SIGN_IN_MESSAGES.
NOT_AVAILABLE = "not_available"
ACCOUNT_INACTIVE = "account_inactive"
REMOVED_BY_TEAM = "removed_by_team"
SEAT_LIMIT = "seat_limit"
JOINING_OFF = "joining_off"
ASK_FOR_INVITE = "ask_for_invite"
TRY_AGAIN = "try_again"
NO_SUBJECT = "no_subject"
# sso_people.py: the team's directory (apps/team/scim.py) lists the email this sign in vouches for as inactive, so the
# sign in gives no seat, whatever joining at first sign in says (_join_refusal).
DIRECTORY_INACTIVE = "directory_inactive"
# sso_people.py: why someone signed in wasn't joined, besides SEAT_LIMIT and JOINING_OFF.
ALREADY_ON_TEAM = "already_on_team"
OWNS_TEAM = "owns_team"
# sso_people.py: what TeamInvite.accept and Team.add_seat answer when the invite a closed account's Join carries no
# longer takes its person back (revoked, used, expired, the team no longer active, or older than the removal); the
# account stays closed and its person reads that (_join_by_invite).
INVITE_NO_LONGER_COUNTS = (
    "invite_revoked",
    "invite_used",
    "invite_expired",
    "team_inactive",
    REMOVED_BY_TEAM,
)

# sso_people.py: a username is at most SignupForm's 30 characters (apps/reader/forms.py), made of letters, digits and
# underscores.
MAX_USERNAME_LENGTH = 30
MAX_SUBJECT_LENGTH = 255
MAX_EMAIL_LENGTH = 254
NOT_A_USERNAME_CHARACTER = re.compile(r"[^a-z0-9_]")
FALLBACK_USERNAME = "reader"
# sso_people.py: a refused join is logged once a day for one person at most.
JOIN_REFUSED_EVERY = 24 * 60 * 60
# sso_people.py: the attribute _directory_record leaves on the connection it read under the locks, so one sign in reads
# the team's directory once.
KEPT_DIRECTORY_RECORD = "_nb_directory_record"

# sso_people.py: Google's issuer signs in any Google account, a personal one included, and a personal account can carry
# an address on a team's domain. Google names the organization an account belongs to with the hd claim (its hosted
# domain), which a personal account doesn't have, so on this issuer an email counts only for an account with one.
GOOGLE_ISSUER = "https://accounts.google.com"

# sso_people.py: why the provider's email doesn't count for a sign in (vouched_email), each with the sentence the
# owner's test sign in shows in apps/team/sso_signin.py TEST_EMAIL_NOTES.
EMAIL_NOT_VERIFIED = "email_not_verified"
NO_ORGANIZATION = "no_organization"
OTHER_ORGANIZATION = "other_organization"


class Outcome:
    """What a sign in comes to. user: the account to sign in, with notice, why they weren't joined, or offer_join, to
    ask them to join now (again, for someone who left the team on their own). prove_user: the account that uses the
    provider's email, which its owner must prove is theirs before anything is linked; email is that address.
    choose_account: several accounts use that email, and the person names theirs by its username and proves it with
    its password. session_user: the account signed in in this browser, offered to be linked when the provider's email
    can't name one. name_account: the provider's email can't name an account and nobody is signed in in this browser,
    on a team that requires single sign-on, so the person names their account by its username and proves it with its
    password. reason: a refusal, and nobody is signed in. created: this sign in made user's account, which the apps are
    told when they finish it (apps/api/sso.py complete). closed: the lock of an account a team's single sign-on closed
    (apps/team/sso_accounts.py), with reason ACCOUNT_CLOSED, or with offer_join for one that may take its seat again,
    which is offered before anything signs it in. invite: with closed and offer_join, the email invite that takes back
    someone whose seat ended (returning_invite), which their Join accepts."""

    def __init__(
        self,
        user=None,
        reason=None,
        prove_user=None,
        notice=None,
        offer_join=False,
        email=None,
        choose_account=False,
        session_user=None,
        again=False,
        created=False,
        name_account=False,
        closed=None,
        invite=None,
    ):
        self.user = user
        self.reason = reason
        self.prove_user = prove_user
        self.notice = notice
        self.offer_join = offer_join
        self.email = email
        self.choose_account = choose_account
        self.session_user = session_user
        self.again = again
        self.created = created
        self.name_account = name_account
        self.closed = closed
        self.invite = invite

    @property
    def kind(self):
        """How a log line names the outcome, without the person."""
        if self.reason:
            return "refused %s" % self.reason
        if self.closed is not None:
            return "closed, asked to join again"
        if self.prove_user:
            return "to prove an account"
        if self.choose_account:
            return "to choose an account"
        if self.name_account:
            return "to name an account"
        if self.session_user:
            return "to link the account signed in"
        if self.offer_join:
            return "signed in, asked to join"
        if self.notice:
            return "signed in, not joined: %s" % self.notice
        return "signed in"


def issuer_of(connection):
    """The issuer a connection's identities are keyed by: the OpenID Connect issuer, or the SAML entity ID."""
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return connection.idp_entity_id
    return connection.oidc_issuer


def clean_email(value):
    """The provider's email without the spaces around it, or None for none or one too long to keep."""
    email = (value or "").strip()
    if not email or len(email) > MAX_EMAIL_LENGTH or "@" not in email:
        return None
    return email


def vouched_email(issuer, person):
    """(the email that counts, None) when the provider signing person in through issuer vouches for its email;
    (None, why not) when it doesn't: email_not_verified, no_organization or other_organization; (None, None) with no
    email. The one place that knows the rule. The provider's email makes an account, names an account to prove, or
    becomes an account's email only when:
    - email_verified, when the provider sent it, says true (_said_true). Absent is accepted, since Microsoft Entra ID
      never sends it;
    - hd, when the provider sent it, is the email's own domain in any case;
    - on Google's issuer (GOOGLE_ISSUER), there is an hd.
    A SAML provider's email is vouched for as it is: it was read from the signed assertion of the team's own provider,
    which signs in only its own people (apps/team/sso_saml.py check_response), and SAML has no claims like these.
    person is what apps/team/sso_oidc.py check_id_token or apps/team/sso_saml.py check_response answered."""
    email = clean_email(person.get("email"))
    if email is None:
        return None, None
    if person.get("protocol") == TeamSSOConnection.PROTOCOL_SAML:
        return email, None
    if "email_verified" in person and not _said_true(person["email_verified"]):
        return None, EMAIL_NOT_VERIFIED
    organization = person.get("hd")
    if organization is not None:
        domain = sso_domains.encoded_domain(email.rpartition("@")[2])
        if domain is None or sso_domains.encoded_domain(organization) != domain:
            return None, OTHER_ORGANIZATION
    elif (issuer or "").rstrip("/") == GOOGLE_ISSUER:
        return None, NO_ORGANIZATION
    return email, None


def resolve(connection, person, request=None):
    """Who the person the provider signed in through connection is (see the module's docstring). person is what
    apps/team/sso_oidc.py check_id_token answered: {"subject", "email", "name", "hd"}, and "email_verified" when the
    provider sent it. Only the email the provider vouches for (vouched_email) is used: an identity found by its subject
    signs in whatever the email says, but follows only that email. request, when given, records the language a new
    account signed up in, as every signup does. Returns an Outcome."""
    subject = person.get("subject") or ""
    if not subject or len(subject) > MAX_SUBJECT_LENGTH:
        return Outcome(reason=NO_SUBJECT)
    issuer = issuer_of(connection)
    email, _ = vouched_email(issuer, person)
    if _live_identity(connection.team_id, issuer, subject) is not None:
        return _signed_in_by_identity(connection, issuer, subject, email)
    if email is None or sso_domains.verified_domain_of(connection.team_id, email) is None:
        return _outside(connection, email, request)
    owners = _accounts_using(email)
    if len(owners) > 1:
        return Outcome(choose_account=True, email=email)
    if owners:
        return Outcome(prove_user=owners[0], email=email)
    return _new_account(connection, issuer, subject, email, request)


def is_linked(team_id, issuer, subject):
    """Whether a live identity on the team holds this issuer and subject, for any account."""
    return _live_identity(team_id, issuer, subject) is not None


def finish_refusal(team_id, issuer, subject, user_id):
    """None when a sign in that already said who the person is may still sign them in, a while after it did: an app
    finishing its handoff (apps/api/sso.py complete) or someone choosing to switch accounts
    (apps/team/sso_signin.py switch_account). Their team may still use single sign-on with the provider that signed
    them in, the identity is still live and still user_id's, the account is active, and no removal has ended their seat
    on the team since, unless their directory record became active after it (TeamDirectoryUser.brings_back), as the sign
    in that offered them Join again read it. Else not_available, try_again, account_closed for an account a team's
    single sign-on closed (apps/team/sso_accounts.py), whose person has just proved it at the provider, account_inactive
    or removed_by_team. It reads only: nothing here gives, offers or changes a seat."""
    team = Team.objects.filter(pk=team_id).first()
    if team is None or not is_enterprise(team):
        return NOT_AVAILABLE
    current = TeamSSOConnection.objects.filter(team_id=team_id).first()
    if current is None or issuer_of(current) != issuer:
        return NOT_AVAILABLE
    identity = _live_identity(team_id, issuer, subject)
    if identity is None or identity.user_id != user_id:
        return TRY_AGAIN
    if not identity.user.is_active:
        return ACCOUNT_CLOSED if TeamAccountLock.closed_lock(identity.user) else ACCOUNT_INACTIVE
    seat = TeamMember.objects.filter(team_id=team_id, user_id=user_id).first()
    # sso_people.py: read only for someone a removal ended.
    if _removed_by_team(seat) and not _brought_back(_tied_record(current, user_id), seat):
        return REMOVED_BY_TEAM
    return None


def link(connection, issuer, subject, email, user):
    """Link the identity to user, an account its owner just proved is theirs (apps/team/sso_signin.py: its password in
    link_account, the link mailed to it in open_mailed_link, the session it is signed in with in link_session, or the
    owner's own test sign in in link_owner), not as one that made the account. email is what vouched_email answered
    for the sign in being linked, or None. Then the person is signed in, and asked to join when this sign in may give
    a seat (offer_join, again for someone who left or whom their directory record brings back; _join_refusal), or told
    why not (notice). Someone a removal ended, or an account turned off, links nothing and is refused; so does an
    identity another account holds. Returns an Outcome."""
    with transaction.atomic():
        team, current, reason = _locked(connection, issuer, subject)
        if reason:
            return Outcome(reason=reason)
        if not user.is_active:
            return Outcome(reason=ACCOUNT_INACTIVE)
        seat = TeamMember.objects.filter(team=team, user=user).first()
        identity = _live_identity(team.pk, issuer, subject)
        held_elsewhere = identity is not None and identity.user_id != user.pk
        # sso_people.py: the sign in resolved to user only when no other account holds its identity.
        record = None if held_elsewhere else _tie_directory_record(team, current, user, email)
        if _removed_by_team(seat) and not _brought_back(record, seat):
            return Outcome(reason=REMOVED_BY_TEAM)
        if held_elsewhere:
            return Outcome(reason=TRY_AGAIN)
        if identity is None:
            TeamIdentity.objects.create(
                team=team,
                issuer=issuer,
                subject=subject,
                user=user,
                email=email,
                made_account=False,
                last_sign_in_date=datetime.datetime.now(),
            )
            TeamActivity.log(team, user, SSO_LINKED, **_domain_details(email))
        else:
            _follow_provider(team, identity, email)
        if seat and seat.status == TeamMember.STATUS_ACTIVE:
            return Outcome(user=user)
        notice = _join_refusal(team, current, user, issuer, subject, email)
        offer = notice is None
        return Outcome(
            user=user, notice=notice, offer_join=offer, email=email, again=offer and seat is not None
        )


def join(connection, user, issuer, subject, email, invite_id=None):
    """Give user, signed in and linked on the team by the identity for issuer and subject, a seat, after they chose
    Join (apps/team/sso_signin.py join_team). email is the one the join step's record carries: what vouched_email
    answered for the sign in that showed the step, or None, held to the rule again here (_join_refusal). invite_id is
    the record's email invite for a closed account whose seat here ended (returning_invite), accepted instead
    (_join_by_invite). Returns None, or why not: not_available, try_again (no such live identity), ask_for_invite,
    joining_off, removed_by_team, already_on_team, owns_team, seat_limit or account_closed."""
    with transaction.atomic():
        team, current, reason = _locked(connection, issuer, subject)
        if reason:
            return reason
        identity = _live_identity(team.pk, issuer, subject)
        if identity is None or identity.user_id != user.pk:
            return TRY_AGAIN
        if invite_id is not None:
            reason = _join_by_invite(team, user, invite_id, email)
            if reason == SEAT_LIMIT:
                _log_join_refused(team, user, SEAT_LIMIT, issuer, subject, email)
            if reason == "already_member":
                return None
            return _other_team_reason(user) if reason == ALREADY_ON_TEAM else reason
        refusal = _join_refusal(team, current, user, issuer, subject, email)
        if refusal:
            return refusal
        # sso_people.py: the directory's record read under this lock is what brings back someone a removal ended
        # (Team.add_seat).
        record = _tie_directory_record(team, current, user, email)
        # sso_people.py: no session is named to keep. A browser's Join is pressed in the session this sign in made with
        # single sign-on, which stays as every such session does; an app's, in a browser not signed in to the
        # account, and the app's own session is made by single sign-on when it finishes (apps/api/sso.py complete).
        reason = team.add_seat(user, TeamMember.ROLE_MEMBER, VIA_SSO, directory_record=record)
        if reason == SEAT_LIMIT:
            _log_join_refused(team, user, SEAT_LIMIT, issuer, subject, email)
        if reason == "already_member":
            return None
        return _other_team_reason(user) if reason == ALREADY_ON_TEAM else reason


def username_from_email(email):
    """The username the owner chose for an account single sign-on makes: the email's part before the @, lowercase, cut
    to letters, digits and underscores and to MAX_USERNAME_LENGTH, so maya@acme.com is maya and maya.ruiz@acme.com is
    mayaruiz. When nothing is left, the domain's first label, and failing that FALLBACK_USERNAME."""
    local, _, host = email.strip().rpartition("@")
    base = NOT_A_USERNAME_CHARACTER.sub("", local.lower())
    if not base:
        base = NOT_A_USERNAME_CHARACTER.sub("", host.split(".")[0].lower())
    return (base or FALLBACK_USERNAME)[:MAX_USERNAME_LENGTH]


def available_username(email):
    """username_from_email, or with digits added when an account already has it in any case: maya, maya2 to maya9,
    then maya and six random digits, always within MAX_USERNAME_LENGTH. None when every one tried is taken."""
    base = username_from_email(email)
    suffixes = [""] + [str(number) for number in range(2, 10)]
    suffixes += [str(100000 + secrets.randbelow(900000)) for _ in range(5)]
    for suffix in suffixes:
        candidate = base[: MAX_USERNAME_LENGTH - len(suffix)] + suffix
        if not User.objects.filter(username__iexact=candidate).exists():
            return candidate
    return None


def _outside(connection, email, request):
    """Case 3, the provider's email missing, not vouched for (vouched_email) or on none of the team's verified domains:
    nothing is made or linked by itself. Someone signed in to NewsBlur in this browser is offered to link this sign in
    to that account, the session being the proof (apps/team/sso_signin.py link_session), unless a manager removed
    them from the team; anyone else is told to sign in to their account first (ask_for_invite). On a team that requires
    single sign-on, where a teammate's password signs nothing in, someone not signed in names their account by its
    username and proves it with its password instead (name_account, apps/team/sso_signin.py link_account). Linking gives
    no seat: such a sign in never may (_join_refusal), so only an invite's seat is theirs."""
    user = _signed_in_account(request)
    if user is None and connection.require_sso_date is not None:
        return Outcome(name_account=True, email=email)
    if user is None:
        return Outcome(reason=ASK_FOR_INVITE)
    if _removed_by_team(TeamMember.objects.filter(team_id=connection.team_id, user=user).first()):
        return Outcome(reason=REMOVED_BY_TEAM)
    return Outcome(session_user=user, email=email)


def _signed_in_account(request):
    """The active account signed in in request's browser, or None."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated or not user.is_active or not request.session.session_key:
        return None
    return user


def _signed_in_by_identity(connection, issuer, subject, email):
    with transaction.atomic():
        team, current, reason = _locked(connection, issuer, subject)
        if reason:
            return Outcome(reason=reason)
        identity = _live_identity(team.pk, issuer, subject)
        if identity is None:
            return Outcome(reason=TRY_AGAIN)
        return _by_identity(team, current, identity, issuer, subject, email)


def _by_identity(team, current, identity, issuer, subject, email):
    """Case 1, with the locks held: the identity's account signed in, unless a removal ended its seat on the team and
    its directory record hasn't brought it back since (_brought_back). When it holds no seat here and this sign in may
    give one (_join_refusal, on this sign in's email), an account single sign-on made joins; one that existed before,
    or someone who left or whom the directory brings back, is asked first (offer_join), so its person reads what
    joining does to the plan they pay for before anything changes.
    """
    user = identity.user
    if not user.is_active:
        lock = TeamAccountLock.closed_lock(user)
        if lock is None:
            return Outcome(reason=ACCOUNT_INACTIVE)
        return _closed_by_identity(team, current, identity, lock, issuer, subject, email)
    seat = TeamMember.objects.filter(team=team, user=user).first()
    record = _tie_directory_record(team, current, user, email)
    if _removed_by_team(seat) and not _brought_back(record, seat):
        return Outcome(reason=REMOVED_BY_TEAM)
    _follow_provider(team, identity, email)
    if seat is not None and seat.status == TeamMember.STATUS_ACTIVE:
        return Outcome(user=user)
    if seat is not None:
        # sso_people.py: left the team on their own, which signing in never undoes, or brought back by the team's
        # directory: they are asked to join again (join, after Join), or told why they can't now.
        notice = _join_refusal(team, current, user, issuer, subject, email)
        return Outcome(user=user, notice=notice, offer_join=notice is None, email=email, again=notice is None)
    notice = _join_refusal(team, current, user, issuer, subject, email)
    if notice is None and not identity.made_account:
        return Outcome(user=user, offer_join=True, email=email)
    if notice is None:
        # sso_people.py: given before this sign in signs anything in, so there is no session to keep yet; the one it
        # makes next is single sign-on's (apps/team/sso_signin.py _act_on, or apps/api/sso.py complete for an app).
        reason = team.add_seat(user, TeamMember.ROLE_MEMBER, VIA_SSO)
        if reason == SEAT_LIMIT:
            _log_join_refused(team, user, SEAT_LIMIT, issuer, subject, email)
        notice = _other_team_reason(user) if reason == ALREADY_ON_TEAM else reason
    return Outcome(user=user, notice=notice)


def _closed_by_identity(team, current, identity, lock, issuer, subject, email):
    """Case 1 for an account a team's single sign-on closed (apps/team/sso_accounts.py), with the locks held: nothing
    signs it in. Someone whose seat on the team that closed it ended, by leaving or by a manager's removal, is asked
    to join again first (offer_join with closed): Join gives the seat, which opens the account (Team.add_seat), and
    only then is a browser or an app signed in (apps/team/sso_signin.py _closed_join_page). An email invite of the
    team's to the address this sign in vouches for, sent since their seat ended (returning_invite), is looked for
    first: with one, they are asked, and their Join accepts it; no other seat rule applies, the invite being the
    team's own act, so nothing is logged as a refused join. Without one, someone who left, or someone a removal ended
    whose directory record became active since (_brought_back), is asked when this sign in may give them a seat again
    (_join_refusal), and anyone else a removal ended is not. Anyone not asked, and anyone signing in through another
    team's provider, is told the account is closed (ACCOUNT_CLOSED): they have just proved it here."""
    user = identity.user
    seat = TeamMember.objects.filter(team=team, user=user).first()
    record = _tie_directory_record(team, current, user, email)
    ended_here = (
        lock.team_id == team.pk
        and seat is not None
        and seat.status == TeamMember.STATUS_REMOVED
        and seat.departure in (TeamMember.DEPARTURE_LEFT, TeamMember.DEPARTURE_REMOVED)
    )
    invite = returning_invite(team, seat, email) if ended_here else None
    if invite is not None:
        returns = True
    elif ended_here and (seat.departure == TeamMember.DEPARTURE_LEFT or _brought_back(record, seat)):
        returns = _join_refusal(team, current, user, issuer, subject, email) is None
    else:
        returns = False
    if not returns:
        return Outcome(reason=ACCOUNT_CLOSED, closed=lock)
    _follow_provider(team, identity, email)
    return Outcome(user=user, offer_join=True, email=email, again=True, closed=lock, invite=invite)


def _join_by_invite(team, user, invite_id, email):
    """Join pressed by someone whose seat ended, whose closed account's join step carries invite_id (returning_invite),
    with the team row locked (join): the invite is still an email invite of this team addressed to email, what this
    sign in vouched for, and TeamInvite.accept, which every invite takes, checks again that it is still live, then
    gives the seat in its role (Team.add_seat, which checks it was sent after a removal, opens the account and marks
    the invite accepted). An invite that no longer counts leaves the account closed, as the person is told
    (ACCOUNT_CLOSED); add_seat's other refusals are answered as they are."""
    invite = TeamInvite.objects.filter(pk=invite_id, team_id=team.pk, kind=TeamInvite.KIND_EMAIL).first()
    if invite is None or not email or invite.email.strip().lower() != email.strip().lower():
        return ACCOUNT_CLOSED
    reason = invite.accept(user)
    if reason in INVITE_NO_LONGER_COUNTS:
        return ACCOUNT_CLOSED
    return reason


def returning_invite(team, seat, email):
    """The email invite that takes back someone whose seat on team (seat) ended, by leaving or by a manager's removal,
    when they sign in through its provider with their account closed, or None: an email invite (never a join link) on
    this team, still live (TeamInvite.refusal_reason), for someone a manager removed sent after the removal
    (TeamInvite.returns_removed_member, which any live invite meets for someone who left), and addressed, case
    ignored, to email, what vouched_email answered for this sign in. The account's own email was never proven to be
    the person's, so it claims nothing, and with no vouched email no invite counts. The newest of several. One query.
    """
    if not email:
        return None
    invites = TeamInvite.objects.select_related("team").filter(
        team_id=team.pk,
        kind=TeamInvite.KIND_EMAIL,
        email__iexact=email,
        accepted_date__isnull=True,
        revoked_date__isnull=True,
    )
    for invite in invites.order_by("-created_date", "-pk"):
        if invite.refusal_reason() is None and invite.returns_removed_member(seat):
            return invite
    return None


def _new_account(connection, issuer, subject, email, request):
    """Case 2 for an email no account uses: the account made, with its identity and its seat, in one transaction, or
    nothing at all. email is the one the provider vouched for (vouched_email), and the same one is used under the lock.
    The username is chosen and SignupForm checked (its MX lookup included) before any lock is taken.
    """
    if not connection.join_on_sign_in:
        # sso_people.py: with joining off, only an active record of the team's directory for this email lets someone
        # in (_join_refusal reads it again under the lock); without one nothing is made or checked.
        record = _directory_record(connection.team_id, connection, email)
        if record is not None and not record.active:
            return Outcome(reason=DIRECTORY_INACTIVE)
        if record is None:
            _log_join_refused(connection.team, None, JOINING_OFF, issuer, subject, email)
            return Outcome(reason=JOINING_OFF)
    username = available_username(email)
    if username is None:
        return Outcome(reason=TRY_AGAIN)
    form = SignupForm(data=dict(username=username, email=email, password=secrets.token_urlsafe(48)))
    if not form.is_valid():
        return Outcome(reason=ASK_FOR_INVITE)
    try:
        with transaction.atomic():
            team, current, reason = _locked(connection, issuer, subject)
            if reason:
                return Outcome(reason=reason)
            identity = _live_identity(team.pk, issuer, subject)
            if identity is not None:
                # sso_people.py: another sign in of this subject made the account while this one waited.
                return _by_identity(team, current, identity, issuer, subject, email)
            owners = _accounts_using(email)
            if owners:
                return (
                    Outcome(prove_user=owners[0], email=email)
                    if len(owners) == 1
                    else Outcome(choose_account=True, email=email)
                )
            # sso_people.py: _join_refusal answers ask_for_invite first when the domain lost its verification while
            # this sign in waited for the lock, so no account is made.
            refusal = _join_refusal(team, current, None, issuer, subject, email)
            if refusal:
                return Outcome(reason=refusal)
            user = form.save(request=request)
            user.set_unusable_password()
            user.save(update_fields=["password"])
            TeamIdentity.objects.create(
                team=team,
                issuer=issuer,
                subject=subject,
                user=user,
                email=email,
                made_account=True,
                last_sign_in_date=datetime.datetime.now(),
            )
            # sso_people.py: an account made just now has no session to keep.
            reason = team.add_seat(user, TeamMember.ROLE_MEMBER, VIA_SSO)
            if reason:
                # sso_people.py: an account with no seat on the team would have no use, so none is kept.
                transaction.set_rollback(True)
                return Outcome(reason=reason)
            _tie_directory_record(team, current, user, email)
            logging.user(user, "~FC~SBSingle sign-on made this account on team %s" % team.pk)
            return Outcome(user=user, created=True)
    except (IntegrityError, forms.ValidationError):
        # sso_people.py: the username or the email was taken at the same moment, so nothing was made.
        return Outcome(reason=TRY_AGAIN)


def _locked(connection, issuer, subject):
    """(team, connection, None) with the advisory lock on the team, the issuer and the subject taken, then the team row
    locked, the team still one that may use single sign-on and its connection still naming this issuer; or
    (None, None, not_available)."""
    _lock_subject(connection.team_id, issuer, subject)
    team = Team.objects.select_for_update().filter(pk=connection.team_id).first()
    if team is None or not is_enterprise(team):
        return None, None, NOT_AVAILABLE
    current = TeamSSOConnection.objects.filter(pk=connection.pk, team_id=team.pk).first()
    if current is None or issuer_of(current) != issuer:
        return None, None, NOT_AVAILABLE
    return team, current, None


def _lock_subject(team_id, issuer, subject):
    """An advisory lock held until the transaction ends, one for each team, issuer and subject, as
    apps/api/social_auth.py takes one for each provider and subject."""
    name = "team-sso:%s:%s:%s" % (team_id, issuer, subject)
    key = int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:8], "big", signed=True)
    with database.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [key])


def _live_identity(team_id, issuer, subject):
    return (
        TeamIdentity.objects.select_related("user")
        .filter(team_id=team_id, issuer=issuer, subject=subject, ended_date__isnull=True)
        .first()
    )


def _accounts_using(email):
    """At most two accounts whose email is this one in any case, enough to tell one from several."""
    return list(User.objects.filter(email__iexact=email).order_by("pk")[:2])


def _removed_by_team(seat):
    return (
        seat is not None
        and seat.status == TeamMember.STATUS_REMOVED
        and seat.departure == TeamMember.DEPARTURE_REMOVED
    )


def _join_refusal(team, current, user, issuer, subject, email):
    """Why this sign in can't give the person a seat now, or None, with the team row locked. The one rule for every
    seat a sign in gives or offers (a new account in _new_account, the join step from link and _by_identity, Join
    again, and join when Join is pressed), so it is checked again at the moment the seat is given. email is what
    vouched_email answered for this sign in, or None. In order: ask_for_invite when that email doesn't count or is on
    none of the team's verified domains (apps/team/sso_domains.py verified_domain_of), since anyone else joins only by
    invite; owns_team or already_on_team for an account on another team; directory_inactive when the team's directory
    lists that email as inactive (_directory_record); joining_off, unless the directory lists it as active; seat_limit
    for a full team. A refused join is logged (_log_join_refused) for the last two."""
    if sso_domains.verified_domain_of(team.pk, email) is None:
        return ASK_FOR_INVITE
    if user is not None:
        seat = TeamMember.active_membership(user)
        if seat is not None and seat.team_id != team.pk:
            return _other_team_reason(user)
    record = _directory_record(team.pk, current, email)
    if record is not None and not record.active:
        return DIRECTORY_INACTIVE
    if not current.join_on_sign_in and record is None:
        _log_join_refused(team, user, JOINING_OFF, issuer, subject, email)
        return JOINING_OFF
    if team.members.filter(status=TeamMember.STATUS_ACTIVE).count() >= team.seat_limit:
        _log_join_refused(team, user, SEAT_LIMIT, issuer, subject, email)
        return SEAT_LIMIT
    return None


def _directory_record(team_id, current, email):
    """The team's directory record (apps/team/models.py TeamDirectoryUser) for the email this sign in vouches for, or
    None: the record whose userName, or else whose primary email, is that email, case ignored. Read only while the
    team's SCIM is on (current, its connection, has a token), so a team without it pays nothing and the records kept
    after SCIM is turned off change nothing. One query, kept on current for the rest of the sign in."""
    if not email or not current.scim_token_hash:
        return None
    key = email.strip().lower()
    kept = getattr(current, KEPT_DIRECTORY_RECORD, None)
    if kept is not None and kept[0] == key:
        return kept[1]
    by_user_name_first = Case(
        When(user_name_key=key, then=Value(0)), default=Value(1), output_field=IntegerField()
    )
    record = (
        TeamDirectoryUser.objects.filter(team_id=team_id, deleted_date__isnull=True)
        .filter(Q(user_name_key=key) | Q(primary_email_key=key))
        .order_by(by_user_name_first, "pk")
        .first()
    )
    setattr(current, KEPT_DIRECTORY_RECORD, (key, record))
    return record


def _tie_directory_record(team, current, user, email):
    """The record for this sign in's email (_directory_record), tied to user, the account the sign in resolved: the
    team's provider vouching for the address is the proof. A record tied to another account stays as it is, and so does
    an account another of the team's records holds, so a tie never moves. Writes only the first time."""
    record = _directory_record(team.pk, current, email)
    if record is None or record.user_id is not None:
        return record
    if TeamDirectoryUser.objects.filter(team_id=team.pk, user=user).exists():
        return record
    TeamDirectoryUser.objects.filter(pk=record.pk, user__isnull=True).update(user=user)
    record.user = user
    return record


def _tied_record(current, user_id):
    """The team's directory record tied to user_id while SCIM is on, for a sign in finishing a while after it read the
    record by its email (finish_refusal)."""
    if not current.scim_token_hash:
        return None
    return TeamDirectoryUser.objects.filter(
        team_id=current.team_id, user_id=user_id, deleted_date__isnull=True
    ).first()


def _brought_back(record, seat):
    return record is not None and record.brings_back(seat)


def _other_team_reason(user):
    seat = TeamMember.active_membership(user)
    if seat is not None and seat.role == TeamMember.ROLE_OWNER:
        return OWNS_TEAM
    return ALREADY_ON_TEAM


def _log_join_refused(team, user, reason, issuer, subject, email):
    """sso_join_refused in Activity, at most once every JOIN_REFUSED_EVERY for one person (their team, issuer and
    subject), so a teammate who keeps trying fills no log. The person is the actor when they have an account.
    """
    person = hashlib.sha256(("%s\n%s" % (issuer, subject)).encode("utf-8")).hexdigest()
    if not cache.add("sso:join-refused:%s:%s" % (team.pk, person), 1, JOIN_REFUSED_EVERY):
        return
    TeamActivity.log(team, user, SSO_JOIN_REFUSED, reason=reason, **_domain_details(email))


def _said_true(value):
    """Whether a provider's email_verified says true: JSON true, or the string "true" in any case, as some providers
    send it. false, "false", 0, null and anything else say it isn't."""
    return value is True or (isinstance(value, str) and value.lower() == "true")


def _domain_details(email):
    """How Activity names the email of a sign in: its domain encoded and as a person reads it, never the address."""
    host = (email or "").rpartition("@")[2]
    domain = sso_domains.encoded_domain(host) if host else None
    if domain is None:
        return {"domain": None, "name": None}
    return {"domain": domain, "name": sso_domains.display_name(domain)}


def _follow_provider(team, identity, email):
    """What follows the provider at each sign in: the identity's email and when it last signed in. email is the one the
    provider vouched for (vouched_email), or None, which changes no email. The account's own email follows only for an
    account single sign-on made, when the new address is on one of the team's verified domains and no other account
    uses it; an account that existed before keeps the email its person chose."""
    identity.last_sign_in_date = datetime.datetime.now()
    fields = ["last_sign_in_date"]
    if email and email != identity.email:
        identity.email = email
        fields.append("email")
    identity.save(update_fields=fields)
    user = identity.user
    if (
        not identity.made_account
        or not email
        or email.lower() == (user.email or "").strip().lower()
        or sso_domains.verified_domain_of(team.pk, email) is None
        or User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
    ):
        return
    user.email = email
    user.save(update_fields=["email"])
