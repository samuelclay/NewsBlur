"""A personal email a teammate keeps once they are off the team (apps/team/models.py TeamRecoveryEmail), and the sites
of an account a team's single sign-on closed (apps/team/sso_accounts.py), sent to it.

Who is asked. Someone holding an active seat on a team that requires single sign-on now (an active Premium Team
Enterprise team whose connection has require_sso_date), not its owner (by the seat's role or by Team.owner) and not
staff, the same people apps/team/sso_require.py covered_user_ids names, when that team's single sign-on made their
account or their account's email is on one of the team's domains that count now (apps/team/sso_domains.py
verified_domain_of). Nobody else adds one. Whoever has a row may always read it and remove it.

Adding. The address is held to the rule Account holds a changed email to (apps/profile/forms.py AccountSettingsForm):
not the account's own and not another account's, and here also not another account's confirmed personal email, so an
address typed on the forgot password page finds one account. It waits as pending_email, counting for nothing
anywhere, until it is confirmed from its link. The link carries a random token kept only as its SHA-256, works once and for
TeamRecoveryEmail.LINK_DAYS, and at most LINKS_PER_DAY links are sent a day for an account. Opening it confirms
nothing and uses nothing up (link_address), however often, so a mail service that opens every link in a message
before its reader does confirms nothing; the button on the page it opens confirms (confirm_link), signed in or out,
that row's address and nothing else, and signs nobody in or out. A replacement waits the same way while the confirmed
address stands, and adding another address, or the same one again, ends the link sent before.

What a confirmed address does. A password reset of an account that is neither closed nor covered by Require single
sign-on goes to it instead of the account's email, whichever of the two was typed (apps/profile/views.py
forgot_password). Setting a password on the reset's page with no active seat on any team makes it the account's email
(take_personal_email). A closed account's sites are sent to it, once a day at most, when its person asks from a door
where they just proved the account (closed_sites_key, ask_for_sites, send_closed_sites).

No email to the account's own address holds the personal email, no answer about a closed account's sites says where
they went, and no log line holds an address or a token."""

import datetime
import hashlib
import secrets

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import transaction
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.translation import gettext_lazy

from apps.api import social_auth
from apps.feed_import.models import OPMLExporter
from apps.profile.models import Profile
from apps.team import sso_domains
from apps.team.models import (
    Team,
    TeamAccountLock,
    TeamActivity,
    TeamMember,
    TeamRecoveryEmail,
    TeamSSOConnection,
)
from apps.team.sso_accounts import made_by_team
from apps.team.sso_policy import is_enterprise
from apps.team.sso_sessions import KEPT_CONNECTION
from utils import log as logging
from utils.languages import account_translation

# sso_recovery.py: where someone with no personal email writes for help, as templates/static/contact.xhtml gives it.
HELP_EMAIL = "samuel@newsblur.com"
# sso_recovery.py: the one time record behind "Email me my sites" (apps/api/social_auth.py remember and consume).
CLOSED_SITES_KIND = "team_closed_sites"
# sso_recovery.py: a closed account's sites are sent to its personal email once in this long at most.
EXPORT_EVERY = datetime.timedelta(days=1)
# sso_recovery.py: how long the address staff typed waits in the cache for the task that sends to it, so the address
# never rides in the task's arguments.
STAFF_ADDRESS_SECONDS = 60 * 60 * 24
STAFF_ADDRESS_KEY = "team:closed_sites_staff:%s"
LONGEST_ADDRESS = 254
_NOT_READ = object()

# sso_recovery.py: the reasons the personal email endpoints answer (apps/team/sso_views.py), and the closed sites
# answers.
NOT_ASKED = "not_asked"
INVALID_EMAIL = "invalid_email"
OWN_EMAIL = "own_email"
EMAIL_TAKEN = "email_taken"
ALREADY_CONFIRMED = "already_confirmed"
TOO_MANY_LINKS = "too_many_links"
NO_PERSONAL_EMAIL = "no_personal_email"
SITES_SENT = "sites_sent"
SITES_SENT_TODAY = "sites_sent_today"
SITES_NO_PERSONAL_EMAIL = "sites_no_personal_email"
SITES_EXPIRED = "sites_expired"
SITES_TRY_LATER = "sites_try_later"
NOT_CLOSED = "not_closed"

ASK_EXISTING_MESSAGE = gettext_lazy(
    "Add a personal email so you can get back into this account if you leave %(team)s."
)
ASK_MADE_MESSAGE = gettext_lazy("Add a personal email so we can send you your sites if you leave %(team)s.")
LINK_SENT_MESSAGE = gettext_lazy("We sent a link to %(email)s. Open it within 7 days to confirm the address.")
REMOVED_MESSAGE = gettext_lazy("Your personal email is removed.")

MESSAGES = {
    NOT_ASKED: gettext_lazy("A personal email is for teammates on a team that requires single sign-on."),
    INVALID_EMAIL: gettext_lazy("That isn't an email address."),
    OWN_EMAIL: gettext_lazy("That's this account's own email. Add one you'll keep if you leave the team."),
    EMAIL_TAKEN: gettext_lazy("Another account uses that email. Try a different one."),
    ALREADY_CONFIRMED: gettext_lazy("That address is already your confirmed personal email."),
    TOO_MANY_LINKS: gettext_lazy("You can send up to %(limit)s links a day. Try again tomorrow."),
    NO_PERSONAL_EMAIL: gettext_lazy("There's no personal email to remove."),
    SITES_SENT: gettext_lazy("We sent your sites to the personal email you added."),
    SITES_SENT_TODAY: gettext_lazy(
        "We sent your sites to the personal email you added in the last day. You can ask again tomorrow."
    ),
    SITES_NO_PERSONAL_EMAIL: gettext_lazy(
        "There's no personal email on this account to send your sites to. Write to %(address)s and we'll help."
    ),
    SITES_EXPIRED: gettext_lazy("That took too long. Sign in again to ask for your sites."),
    SITES_TRY_LATER: gettext_lazy("Too many tries from here. Wait a minute and try again."),
    NOT_CLOSED: gettext_lazy("That account isn't closed."),
}

# sso_recovery.py: the page the link opens (templates/team/sso_personal_email.html), first with the address waiting
# and the button that confirms it, then what the button did.
WAITING_MESSAGE = gettext_lazy("%(email)s is waiting to be confirmed as your personal email.")
CONFIRMED_MESSAGE = gettext_lazy("%(email)s is confirmed as your personal email. You can close this page.")
LINK_DEAD_MESSAGE = gettext_lazy(
    "This link has expired or was already used. Add the address again from your account to get a new one."
)
LINK_TAKEN_MESSAGE = gettext_lazy(
    "Another account uses this address now, so it wasn't confirmed. Add a different one from your account."
)
# sso_recovery.py: what the reset's page tells someone whose personal email another account took meanwhile
# (take_personal_email).
SWITCH_TAKEN_MESSAGE = gettext_lazy(
    "Your password is set. Another account uses the personal email you added now, so your account keeps its email. "
    "You can change it in Account."
)
# sso_recovery.py: what staff read once a closed account's sites are on their way, or once it is open.
STAFF_SITES_MESSAGE = gettext_lazy("Their sites are on their way to %(email)s.")
STAFF_OPENED_MESSAGE = gettext_lazy("The account is open. It holds no seat.")


def _hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def message(reason, **values):
    values.setdefault("limit", TeamRecoveryEmail.LINKS_PER_DAY)
    values.setdefault("address", HELP_EMAIL)
    return str(MESSAGES[reason]) % values


def _requires_sso_now(team, connection):
    return is_enterprise(team) and connection is not None and connection.require_sso_date is not None


def _asks(team, membership, user, made):
    """Whether team asks user, who holds membership on it, for a personal email: the team requires single sign-on now
    (the caller has checked), user is neither its owner nor staff, and made (its single sign-on made the account) or
    the account's email is on one of its domains. The domain costs one query, only when made is False."""
    if membership.role == TeamMember.ROLE_OWNER or user.pk == team.owner_id or user.is_staff:
        return False
    return made or sso_domains.verified_domain_of(team.pk, user.email) is not None


def asking_team(user):
    """(team, made) for the team that asks user for a personal email now, made being whether its single sign-on made
    the account; (None, False) for anyone it doesn't ask. One query for someone on no team, three or four on a team
    that requires single sign-on."""
    membership = TeamMember.active_membership(user)
    if membership is None or not is_enterprise(membership.team):
        return None, False
    team = membership.team
    connection = TeamSSOConnection.objects.filter(team_id=team.pk).first()
    if not _requires_sso_now(team, connection):
        return None, False
    made = made_by_team(team, user.pk)
    return (team, made) if _asks(team, membership, user, made) else (None, False)


def _row_canonical(row):
    return {
        "email": row.confirmed_email if row else None,
        "confirmed": bool(row and row.confirmed_email),
        "pending_email": row.pending_email if row else None,
    }


def personal_email_payload(team, membership, user, made=None):
    """The team payload's personal_email key for its viewer (apps/team/models.py Team.canonical): None, reading
    nothing, unless team requires single sign-on now; else whether the viewer is asked, the sentence asking them, their
    confirmed address, whether it is confirmed and the address waiting for its link. The connection is the one
    apps/team/sso_sessions.py signs_out_at_removal already read for this payload, kept on the team object. made is True
    when the payload already knows the team's single sign-on made the account (its leaving closes it), else it is read.
    """
    if not is_enterprise(team):
        return None
    connection = getattr(team, KEPT_CONNECTION, _NOT_READ)
    if connection is _NOT_READ:
        connection = TeamSSOConnection.objects.filter(team_id=team.pk).first()
    if not _requires_sso_now(team, connection):
        return None
    row = TeamRecoveryEmail.objects.filter(user_id=user.pk).first()
    is_owner = membership.role == TeamMember.ROLE_OWNER or user.pk == team.owner_id
    if not made and not is_owner and not user.is_staff:
        made = made_by_team(team, user.pk)
    asked = _asks(team, membership, user, bool(made))
    payload = {"asked": asked, "message": None}
    if asked:
        payload["message"] = (ASK_MADE_MESSAGE if made else ASK_EXISTING_MESSAGE) % {"team": team.name}
    payload.update(_row_canonical(row))
    return payload


def personal_email_state(user):
    """What Account shows of user's personal email (GET /team/sso/personal_email): the same keys as the payload's,
    for anyone signed in, asked or not."""
    team, made = asking_team(user)
    row = TeamRecoveryEmail.objects.filter(user_id=user.pk).first()
    state = {"asked": team is not None, "message": None}
    if team is not None:
        state["message"] = (ASK_MADE_MESSAGE if made else ASK_EXISTING_MESSAGE) % {"team": team.name}
    state.update(_row_canonical(row))
    return state


def clean_address(address):
    return (address or "").strip()


def address_refusal(user, address):
    """None when address may be user's personal email, else the reason: INVALID_EMAIL, OWN_EMAIL, or EMAIL_TAKEN for
    another account's email or another account's confirmed personal email. Asked at adding, at confirming and when it
    becomes the account's email."""
    if not address or len(address) > LONGEST_ADDRESS:
        return INVALID_EMAIL
    try:
        validate_email(address)
    except ValidationError:
        return INVALID_EMAIL
    if (user.email or "").strip().lower() == address.lower():
        return OWN_EMAIL
    if User.objects.filter(email__iexact=address).exclude(pk=user.pk).exists():
        return EMAIL_TAKEN
    if (
        TeamRecoveryEmail.objects.filter(email__iexact=address, confirmed_date__isnull=False)
        .exclude(user_id=user.pk)
        .exists()
    ):
        return EMAIL_TAKEN
    return None


def add_personal_email(user, address):
    """Add address as user's personal email, waiting for its link, and mail the link to it once this commits. Returns
    None or the reason it wasn't: NOT_ASKED, the address_refusal reasons, ALREADY_CONFIRMED, TOO_MANY_LINKS. Adding
    the address waiting already sends its link again, as a new one."""
    address = clean_address(address)
    team, _ = asking_team(user)
    if team is None:
        return NOT_ASKED
    reason = address_refusal(user, address)
    if reason:
        return reason
    now = datetime.datetime.now()
    token = secrets.token_urlsafe(32)
    with transaction.atomic():
        # sso_recovery.py: the row is made outside the lock once, so two adds at once both lock the one row.
        TeamRecoveryEmail.objects.get_or_create(user_id=user.pk)
        row = TeamRecoveryEmail.objects.select_for_update().get(user_id=user.pk)
        if row.confirmed_email and row.confirmed_email.lower() == address.lower():
            return ALREADY_CONFIRMED
        if row.link_sends_since is None or now - row.link_sends_since >= datetime.timedelta(days=1):
            row.link_sends = 0
            row.link_sends_since = now
        if row.link_sends >= TeamRecoveryEmail.LINKS_PER_DAY:
            return TOO_MANY_LINKS
        row.pending_email = address
        row.token_hash = _hash(token)
        row.link_sent_date = now
        row.link_sends += 1
        row.save()
        logging.user(user, "~FC~SBPersonal email added, its link sent (%s today)" % row.link_sends)
    _send_link(user, address, token)
    return None


def remove_personal_email(user):
    """Remove user's personal email, confirmed and waiting. Returns None or NO_PERSONAL_EMAIL."""
    deleted, _ = TeamRecoveryEmail.objects.filter(user_id=user.pk).delete()
    if not deleted:
        return NO_PERSONAL_EMAIL
    logging.user(user, "~FC~SBPersonal email removed")
    return None


def _good_link_row(token, lock=False):
    """The row token's link was sent for while that link is still good: its address waiting, sent within LINK_DAYS.
    None for a link unknown, used, replaced or older. lock takes the row lock, inside the caller's transaction.
    """
    if not token or len(token) > 128:
        return None
    rows = TeamRecoveryEmail.objects.filter(token_hash=_hash(token))
    if lock:
        rows = rows.select_for_update()
    row = rows.first()
    if (
        row is None
        or not row.pending_email
        or row.link_sent_date is None
        or datetime.datetime.now() - row.link_sent_date > datetime.timedelta(days=TeamRecoveryEmail.LINK_DAYS)
    ):
        return None
    return row


def link_address(token):
    """The address token's link waits to confirm while the link is still good, else None. It only reads: opening the
    link (apps/team/sso_views.py personal_email_confirm, GET) shows this address and the button that confirms it.
    """
    row = _good_link_row(token)
    return row.pending_email if row else None


def confirm_link(token):
    """The link's button: (CONFIRMED_MESSAGE's outcome "confirmed", the address) when its row's waiting address is
    now the confirmed one, else ("dead", None) for a link unknown, used, replaced or older than LINK_DAYS, or
    ("taken", None) when another account took the address meanwhile, which ends the link. Signs nobody in."""
    now = datetime.datetime.now()
    with transaction.atomic():
        row = _good_link_row(token, lock=True)
        if row is None:
            return "dead", None
        user = User.objects.get(pk=row.user_id)
        address = row.pending_email
        row.pending_email = None
        row.token_hash = None
        if address_refusal(user, address):
            row.save(update_fields=["pending_email", "token_hash"])
            logging.user(user, "~FC~SBPersonal email not confirmed: another account uses it now")
            return "taken", None
        row.email = address
        row.confirmed_date = now
        row.save(update_fields=["email", "confirmed_date", "pending_email", "token_hash"])
        logging.user(user, "~FC~SBPersonal email confirmed")
    return "confirmed", address


def _site_url(path):
    return "https://%s%s" % (Site.objects.get_current().domain, path)


def _mail(user, address, subject, template, context, attachment=None):
    """Mail user's own words to address, in the account's language, with no link that carries its secret token and
    no unsubscribe header, since address is not the account's own."""
    profile = Profile.objects.get(user_id=user.pk)
    with account_translation(profile):
        context = dict(context, username=user.username)
        text = render_to_string("mail/%s.txt" % template, context)
        html = render_to_string("mail/%s.xhtml" % template, context)
        subject = str(subject)
    email = EmailMultiAlternatives(
        subject, text, from_email="NewsBlur <%s>" % settings.HELLO_EMAIL, to=[address]
    )
    email.attach_alternative(html, "text/html")
    if attachment:
        email.attach(*attachment)
    email.send()


def _send_link(user, address, token):
    link = _site_url(reverse("team-sso-personal-email-confirm", kwargs={"token": token}))
    _mail(
        user,
        address,
        gettext_lazy("Confirm your personal email for NewsBlur"),
        "email_team_personal_email_link",
        {"link": link, "days": TeamRecoveryEmail.LINK_DAYS},
    )


def account_for_address(address):
    """The account a forgot password request typed as address is for: the account whose own email it is, found first
    as the forgot password page always found it, else the account whose confirmed personal email it is, else None.
    """
    address = clean_address(address)
    if not address:
        return None
    try:
        return User.objects.get(email__iexact=address)
    except User.MultipleObjectsReturned:
        return User.objects.filter(email__iexact=address)[0]
    except User.DoesNotExist:
        pass
    row = (
        TeamRecoveryEmail.objects.select_related("user")
        .filter(email__iexact=address, confirmed_date__isnull=False)
        .first()
    )
    return row.user if row else None


def reset_address(user):
    """Where user's password reset goes: their confirmed personal email, or None for the account's own email. The
    caller has already refused a closed account and one Require single sign-on covers."""
    row = TeamRecoveryEmail.objects.filter(user_id=user.pk, confirmed_date__isnull=False).first()
    return row.email if row else None


def take_personal_email(user):
    """Called in the transaction that sets user's password on the reset's page (apps/profile/views.py
    forgot_password_return). With no active seat on any team, a confirmed personal email becomes the account's email
    and its row is gone, with the password or not at all; its social profile and payment customer follow once that
    commits. Returns None, or SWITCH_TAKEN_MESSAGE when another account uses the address now, which changes nothing.
    An account holding a seat keeps its work email."""
    row = (
        TeamRecoveryEmail.objects.select_for_update()
        .filter(user_id=user.pk, confirmed_date__isnull=False)
        .first()
    )
    if row is None:
        return None
    if TeamMember.objects.filter(user_id=user.pk, status=TeamMember.STATUS_ACTIVE).exists():
        return None
    address = row.email
    if User.objects.filter(email__iexact=address).exclude(pk=user.pk).exists():
        logging.user(user, "~FC~SBPersonal email kept out: another account uses it now")
        return str(SWITCH_TAKEN_MESSAGE)
    user.email = address
    user.save(update_fields=["email"])
    row.delete()
    transaction.on_commit(lambda: _email_moved(user.pk, address))
    logging.user(user, "~FC~SBPersonal email is now the account's email")
    return None


def _email_moved(user_id, address):
    """The rest of what apps/profile/models.py Profile.update_email changes with an account's email, once the
    account's own change has committed."""
    # sso_recovery.py: apps/social/models.py imports apps.profile, which imports this module's imports.
    import stripe

    from apps.social.models import MSocialProfile

    social_profile = MSocialProfile.get_user(user_id)
    social_profile.email = address
    social_profile.save()
    profile = Profile.objects.get(user_id=user_id)
    if profile.stripe_id:
        try:
            customer = profile.stripe_customer()
            customer.update({"email": address})
            customer.save()
        except stripe.error.StripeError as error:
            logging.info(
                " ***> ~FRPersonal email: payment customer of user %s not updated: %s"
                % (user_id, error.__class__.__name__)
            )


def closed_sites_key(request, user_id, bound=True):
    """The one time key behind "Email me my sites", for a door where the closed account user_id was just proved: taken
    once, within social_auth.TTL, and, when bound, only from this browser's session (a page's button). An app's JSON
    answer is unbound: the app that proved the account holds it."""
    context = {"user_id": user_id, "session_key": None}
    if bound:
        if not request.session.session_key:
            request.session.save()
        context["session_key"] = request.session.session_key
    return social_auth.remember(CLOSED_SITES_KIND, context)


def closed_sites_user(request, key):
    """The closed account a key names, taken once, or None: a key made up, used, older than social_auth.TTL, made in
    another browser, or for an account no longer closed."""
    context = social_auth.consume(CLOSED_SITES_KIND, key or "")
    if not context:
        return None
    if context.get("session_key"):
        session_key = request.session.session_key or ""
        if not session_key or not secrets.compare_digest(context["session_key"], session_key):
            return None
    user = User.objects.filter(pk=context.get("user_id")).first()
    if user is None or TeamAccountLock.closed_lock(user) is None:
        return None
    return user


def ask_for_sites(user):
    """A closed account's person asks for its sites: SITES_SENT once the task is queued to send them to the confirmed
    personal email, SITES_SENT_TODAY when it was asked within EXPORT_EVERY, SITES_NO_PERSONAL_EMAIL with none, or
    SITES_EXPIRED for an account no longer closed."""
    # sso_recovery.py: apps/team/tasks.py imports modules that import this one.
    from apps.team.tasks import ExportClosedAccount

    now = datetime.datetime.now()
    with transaction.atomic():
        lock = (
            TeamAccountLock.objects.select_for_update()
            .filter(user_id=user.pk, unlocked_date__isnull=True)
            .first()
        )
        if lock is None:
            return SITES_EXPIRED
        if reset_address(user) is None:
            logging.user(user, "~FC~SBClosed account's sites asked for, no personal email to send them to")
            return SITES_NO_PERSONAL_EMAIL
        if lock.export_requested_date and now - lock.export_requested_date < EXPORT_EVERY:
            return SITES_SENT_TODAY
        lock.export_requested_date = now
        lock.save(update_fields=["export_requested_date"])
        user_id = user.pk
        transaction.on_commit(lambda: ExportClosedAccount.delay(user_id))
        logging.user(user, "~FC~SBClosed account's sites asked for")
    return SITES_SENT


def send_closed_sites(user_id, staff_key=None):
    """The task's body (apps/team/tasks.py ExportClosedAccount): mail a closed account's own sites and folders as an
    OPML file to its confirmed personal email, read now, once for each ask (ask_for_sites allows one ask in
    EXPORT_EVERY) and never to the account's own address; or, with staff_key, to the address staff typed
    (staff_send_closed_sites), whatever it is. Nothing is sent for an account no longer closed. Returns whether it
    sent."""
    user = User.objects.filter(pk=user_id).first()
    lock = TeamAccountLock.objects.filter(user_id=user_id, unlocked_date__isnull=True).first()
    if staff_key:
        # sso_recovery.py: kept until the mail is sent, so a retry of a send that failed still finds it.
        held = cache.get(STAFF_ADDRESS_KEY % staff_key)
        address = held["address"] if held and held.get("user_id") == user_id else None
    else:
        address = reset_address(user) if user else None
    if user is None or lock is None or not address:
        logging.info(
            " ---> ~FMClosed account sites for user %s not sent: nothing to send or nowhere to" % user_id
        )
        return False
    now = datetime.datetime.now()
    if not staff_key:
        if (user.email or "").strip().lower() == address.lower():
            return False
        # sso_recovery.py: ask_for_sites alone keeps asks to one in EXPORT_EVERY; this only keeps an ask that was
        # already sent (a task delivered twice) from being sent again.
        asked = lock.export_requested_date
        if asked is None or (lock.export_sent_date and lock.export_sent_date >= asked):
            logging.user(user, "~FMClosed account's sites not sent: no ask waiting")
            return False
    exporter = OPMLExporter(user)
    opml = exporter.process()
    filename = "NewsBlur Subscriptions - %s.xml" % now.strftime("%Y-%m-%d")
    _mail(
        user,
        address,
        gettext_lazy("Your NewsBlur sites"),
        "email_team_closed_sites",
        {"feed_count": exporter.feed_count},
        attachment=(filename, opml, "text/xml"),
    )
    TeamAccountLock.objects.filter(pk=lock.pk).update(export_sent_date=now)
    if staff_key:
        cache.delete(STAFF_ADDRESS_KEY % staff_key)
    logging.user(
        user,
        "~FC~SBClosed account's sites sent (%s sites) to %s"
        % (exporter.feed_count, "the address staff typed" if staff_key else "its personal email"),
    )
    return True


def staff_send_closed_sites(staff, user, address):
    """Staff send a closed account's sites to address, written to the closing team's Activity as staff's, without the
    address. Returns None or the reason: NOT_CLOSED, INVALID_EMAIL."""
    from apps.team.tasks import ExportClosedAccount

    address = clean_address(address)
    try:
        validate_email(address)
    except ValidationError:
        return INVALID_EMAIL
    lock = TeamAccountLock.closed_lock(user)
    if lock is None:
        return NOT_CLOSED
    key = secrets.token_urlsafe(16)
    cache.set(STAFF_ADDRESS_KEY % key, {"user_id": user.pk, "address": address}, STAFF_ADDRESS_SECONDS)
    with transaction.atomic():
        if lock.team is not None:
            TeamActivity.log(
                lock.team, staff, "staff_sent_closed_sites", user_id=user.pk, username=user.username
            )
        user_id = user.pk
        transaction.on_commit(lambda: ExportClosedAccount.delay(user_id, staff_key=key))
    logging.user(staff, "~FC~SBStaff sending closed account %s its sites" % user.pk)
    return None


def staff_open_closed_account(staff, user):
    """Staff open a closed account without a seat: the lock ends, the account's own token goes back on its profile and
    it is active, written to the closing team's Activity as staff's. Returns None or NOT_CLOSED. This function, its
    view (apps/team/views.py staff_open_closed_account) and its route (team-staff-open-closed-account) come out
    together."""
    # sso_recovery.py: apps/team/sso_accounts.py imports nothing of this module.
    from apps.team.sso_accounts import _set_secret_token

    lock = TeamAccountLock.closed_lock(user)
    if lock is None:
        return NOT_CLOSED
    with transaction.atomic():
        # sso_recovery.py: the team row, then the profile row, then the lock row, as apps/team/sso_accounts.py
        # open_at_seat takes them under Team.add_seat.
        team = Team.objects.select_for_update().filter(pk=lock.team_id).first() if lock.team_id else None
        Profile.objects.select_for_update().get(user_id=user.pk)
        lock = TeamAccountLock.objects.select_for_update().get(pk=lock.pk)
        if lock.unlocked_date is not None:
            return NOT_CLOSED
        if lock.kept_secret_token:
            _set_secret_token(user, lock.kept_secret_token)
        lock.unlocked_date = datetime.datetime.now()
        lock.kept_secret_token = None
        lock.save(update_fields=["unlocked_date", "kept_secret_token"])
        User.objects.filter(pk=user.pk).update(is_active=True)
        user.is_active = True
        if team is not None:
            TeamActivity.log(
                team, staff, "staff_opened_closed_account", user_id=user.pk, username=user.username
            )
    logging.user(staff, "~FC~SBStaff opened closed account %s without a seat" % user.pk)
    return None


def closed_accounts_listing(team):
    """For staff (apps/team/models.py Team.staff_canonical): the accounts team's single sign-on closed and that are
    still closed, in one query."""
    locks = (
        TeamAccountLock.objects.filter(team_id=team.pk, unlocked_date__isnull=True)
        .select_related("user", "user__team_recovery_email")
        .order_by("locked_date")
    )
    listing = []
    for lock in locks:
        try:
            row = lock.user.team_recovery_email
        except TeamRecoveryEmail.DoesNotExist:
            row = None
        listing.append(
            {
                "user_id": lock.user_id,
                "username": lock.user.username,
                "closed_date": lock.locked_date,
                "personal_email_confirmed": bool(row and row.confirmed_email),
                "export_requested_date": lock.export_requested_date,
                "export_sent_date": lock.export_sent_date,
            }
        )
    return listing


def closed_account_canonical(user):
    """For staff's view of one account (apps/team/views.py _staff_response): its closing, or None for an account that
    isn't closed, which costs nothing for an active one."""
    lock = TeamAccountLock.closed_lock(user)
    if lock is None:
        return None
    row = TeamRecoveryEmail.objects.filter(user_id=user.pk).first()
    return {
        "team_id": lock.team_id,
        "team_name": lock.team.name if lock.team else None,
        "closed_date": lock.locked_date,
        "personal_email_confirmed": bool(row and row.confirmed_email),
        "export_requested_date": lock.export_requested_date,
        "export_sent_date": lock.export_sent_date,
    }


def seat_ended_line(user, team):
    """Which line the seat ended email adds for an account that wasn't closed and whose email is on one of team's
    domains (apps/team/grants.py send_seat_ended_email): "reset" with a confirmed personal email, "help" with none, or
    None. Never the address."""
    if sso_domains.verified_domain_of(team.pk, user.email) is None:
        return None
    return "reset" if reset_address(user) else "help"


def closed_page(request, user, closed_message):
    """The page a password door shows someone who just proved user's closed account with its right password
    (apps/reader/views.py login, apps/profile/views.py login): the closed sentence and the "Email me my sites" button,
    its key bound to this browser. Nothing is signed in."""
    response = render(
        request,
        "team/sso_closed.html",
        {"message": closed_message, "closed_sites_key": closed_sites_key(request, user.pk)},
        status=403,
    )
    # sso_recovery.py: same-origin tells no other site this page's address and still lets the button's POST carry
    # this site's Origin, which apps/team/sso_views.py closed_sites reads; under no-referrer a browser posts a form's
    # Origin as null.
    response["Referrer-Policy"] = "same-origin"
    return response


def closed_sites_page(request, reason):
    """The page POST /team/sso/closed_sites answers its pages' button with: what happened, and no button."""
    response = render(
        request,
        "team/sso_closed.html",
        {"message": message(reason), "reason": reason},
        status=closed_sites_status(reason),
    )
    response["Referrer-Policy"] = "no-referrer"
    return response


def closed_sites_status(reason):
    """400 for a key that can't be used now, 200 for every answer about the account's sites."""
    return 400 if reason in (SITES_EXPIRED, SITES_TRY_LATER) else 200


def closed_sites_answer(reason):
    """The JSON answer of POST /team/sso/closed_sites, which never says the address: code 1 only once the sites are
    on their way."""
    return {"code": 1 if reason == SITES_SENT else -1, "reason": reason, "message": message(reason)}
