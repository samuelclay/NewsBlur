"""Signing in through a team's identity provider, at /sso/ (apps/team/sso_urls.py), for one of two purposes:
- test: the team's owner, signed in, opens /sso/start/<public_id>?purpose=test from the Security tab in a new window,
  signs in at their provider, and sees what NewsBlur received. A test signs nobody in, makes no account, links nothing
  and gives no seat: it only records its outcome on the connection (apps/team/sso_connection.py record_test).
- signin: anyone, signed in or not, opens /sso/start/<public_id>?purpose=signin&next=<path>. Once the provider's answer
  passes every check, apps/team/sso_people.py resolve says who the person is, and this module acts on it: it signs the
  account in (apps/profile/session_index.py sign_in, as "sso" with the team's id) and goes on to next, or asks the
  person to prove an account that uses their email is theirs with its password (link_account) or a link mailed to the
  account (mail_link, open_mailed_link), or, when several accounts use it, to name theirs and give its password, or
  offers someone signed in to link the account they are signed in to (link_session), or asks them to join (join_team),
  or shows why not. next is kept only when it is a path on this site.
A test that worked offers its owner "Use this sign in for my account" (link_owner), which links the identity it signed
in to the owner's own account, the session being the proof.

Whatever its purpose and wherever it started, a browser's sign in never changes the account this browser is already
signed in to without asking: when it ends with another account, the person is asked first (_switch_page,
switch_account); signed out, or signed in to that same account, they simply land.

A sign in also starts two other ways. With no purpose, /sso/start/<public_id> is the team's sign on address, which a
provider's app launcher opens: it signs in as purpose=signin does. With app=<token>, it is the address apps/api/sso.py start gave the iOS or
Android app, opened in the system browser the app opened: everything happens on these same pages, and where a browser
sign in would sign this browser in (_act_on), an app sign in leaves the browser as it was and lands on the app's own
scheme with a handoff (_hand_to_app) that only the app that started it can finish (apps/api/sso.py complete). Every way
from an app's page to the app passes through this server (Join, or app_return), which ends that sign in here. The app's
platform and challenge are kept at the start and carried in every record a second step reads (the pending link, the
session link, the join step), never read from a request; next is never carried through an app sign in.

The flow is OpenID Connect's authorization code flow with PKCE (apps/team/sso_oidc.py), carried as
apps/profile/web_social_auth.py carries Apple and Google: start keeps the state (with the nonce, the PKCE verifier and
the challenge of a verifier kept in the browser's session) for ten minutes, one use, through apps/api/social_auth.py
remember and consume; the provider's callback takes the state once and answers 303 to finish, a same site GET that
has the session; finish checks the browser's verifier, and for a test that the same owner is still signed in, before
the code is exchanged and the id token checked. A pending link to prove lives ten minutes too (thirty from the newest
link mailed for it), in the browser that made it, and is taken once. Every step is rate limited as social_auth is, and every refusal shows its sentence with
its reason word.

A SAML connection (apps/team/sso_saml.py) is carried the same way: start keeps the same state, with the AuthnRequest's
ID in place of the nonce and the code verifier, under the RelayState, and sends the request by HTTP-Redirect (or by a
form post, for a provider that takes only that); the provider posts its response to the team's ACS (saml_acs), a
cross site POST without the session cookie, which checks it, keeps the person it names (or why not) once and answers
303 to finish, which acts exactly as after the OpenID Connect callback. Every sign in finishes only in the browser
holding its verifier. A post to the ACS that answers no sign in kept for it (the provider's app launcher, which posts
without being asked) is not read at all: the ACS answers 303 to this connection's start, marked as the launcher's
(LAUNCHER_MARK), and the provider, which just signed the person in, answers that sign in at once in this browser.
start lets only LAUNCHER_STARTS marked starts through in one browser session before a sign in there finishes, so a
provider that never hands the RelayState back stops after that many laps and the browser lands on a page that says
to sign in from NewsBlur."""

import hashlib
import secrets
import time
from urllib.parse import urlencode

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from apps.api import social_auth
from apps.profile.models import Profile
from apps.profile.session_index import sign_in
from apps.team import (
    channel_secrets,
    grants,
    sso_accounts,
    sso_connection,
    sso_oidc,
    sso_people,
    sso_recovery,
    sso_saml,
)
from apps.team.grants import own_plan_on_join
from apps.team.models import TeamMember, TeamSSOConnection
from apps.team.sso_policy import (
    ENTERPRISE_ONLY,
    SSO_REQUIRED,
    enterprise_refusal,
    is_enterprise,
    sign_in_refusal,
)
from apps.team.views import FAILURE_MESSAGES
from utils import log as logging
from utils.languages import account_translation

PURPOSE_TEST = "test"
PURPOSE_SIGNIN = "signin"
PURPOSES = (PURPOSE_TEST, PURPOSE_SIGNIN)
SIGN_IN_METHOD = "sso"
VERIFIER_SESSION_KEY = "sso_verifier"
# sso_signin.py: the purpose of the sign in this browser started last, which chooses only the words a refusal is shown
# in when its own record is gone, never what is allowed.
PURPOSE_SESSION_KEY = "sso_purpose"
LINK_VERIFIER_SESSION_KEY = "sso_link_verifier"
STATE_KIND = "sso-state"
RETURN_KIND = "sso-return"
LINK_KIND = "sso-link"
JOIN_KIND = "sso-join"
SESSION_LINK_KIND = "sso-link-session"
OWNER_LINK_KIND = "sso-link-owner"
# sso_signin.py: an app's sign in, kept by apps/api/sso.py start until the browser the app opened takes it at start;
# the handoff its landing carries, which apps/api/sso.py complete takes; and the question asked before a sign in
# changes the account this browser is signed in to.
APP_START_KIND = "sso-app-start"
HANDOFF_KIND = "sso-handoff"
SWITCH_KIND = "sso-switch"
# sso_signin.py: the work email and next a person gave /sso (apps/team/sso_find.py find), kept for the sign in it
# found for them, so that neither is part of an address on this site; start takes it once, within ten minutes.
FIND_KIND = "sso-find"
# sso_signin.py: the platform of the app sign in under way in this browser: kept at its start, and kept as long as that
# sign in can still show a page here (its join step and its notice included), so every refusal of a step with no record
# of its own still offers the way back. It is dropped when this browser is sent to the app's scheme, which the server
# always sees: straight from _hand_to_app, by Join (join_team), or by a page's way out (app_return); and when a
# browser's own sign in starts. It chooses only whether a refusal page with no record of its own offers a way back to
# the app (_refusal), and, once a way out's record is gone, which app's scheme that way out reaches (app_return).
APP_SESSION_KEY = "sso_app"
# sso_signin.py: a way out of an app's sign in page to the app ("Not now", "Continue", "Cancel", "Return to the app"),
# kept for social_auth.TTL with the platform start kept and the handoff or reason word its landing carries, so the
# page's link names only a key to it (_way_out, app_return).
WAY_OUT_KIND = "sso-way-out"
# sso_signin.py: _refusal's app when the refused step has no record of its own to say whose sign in it is (refused
# before reading one, or the record is gone): the app whose sign in is under way in this browser, if any. A step that
# read its record passes the record's app, which is None for a browser's sign in.
APP_FROM_SESSION = object()
LANDING_HOST = "sso"
LANDING_REFUSED = "refused"
LANDING_EXPIRED = "expired"
LANDING_CANCELLED = "cancelled"
EXPIRED_REASONS = ("no_state", "sign_in_expired", "other_browser", "link_expired")
MAX_NEXT_LENGTH = 2048
MAX_TOKEN_LENGTH = 128
# sso_signin.py: wrong passwords on a pending link end it after WRONG_PER_LINK, and one account takes at most
# WRONG_PER_ACCOUNT through single sign-on in WRONG_ACCOUNT_WINDOW seconds, besides social_auth's limit per address.
WRONG_PER_LINK = 5
WRONG_PER_ACCOUNT = 10
WRONG_ACCOUNT_WINDOW = 60 * 60
WRONG_PASSWORD = "wrong_password"
# sso_signin.py: a link mailed to prove an account (mail_link) works once, for MAIL_LINK_TTL seconds, in the browser
# whose pending link it was made for, and keeps that pending link alive as long. At most MAILS_PER_LINK go out for
# one pending link, and MAILS_PER_ACCOUNT in MAILS_ACCOUNT_WINDOW seconds for one account.
MAIL_LINK_TTL = 30 * 60
MAILS_PER_LINK = 3
MAILS_PER_ACCOUNT = 5
MAILS_ACCOUNT_WINDOW = 60 * 60
# sso_signin.py: the longest a pending link can live (its ten minutes, then thirty more from each mail), which what is
# kept for it outlives.
PENDING_LONGEST = social_auth.TTL + MAILS_PER_LINK * MAIL_LINK_TTL
MAIL_SENT = "mail_sent"
TOO_MANY_MAILS = "too_many_mails"
OTHER_DEVICE = "other_device"
PROVE_STATUS = {WRONG_PASSWORD: 400, TOO_MANY_MAILS: 429}
RESPONSE_TOO_LARGE = "response_too_large"
# sso_signin.py: a post to a SAML connection's ACS that answers no sign in kept for it (the provider's app launcher)
# starts a sign in here (saml_acs), its start marked with LAUNCHER_MARK. start lets LAUNCHER_STARTS marked starts
# through in one browser session within LAUNCHER_WINDOW seconds of the first, until a sign in there finishes (finish
# drops the count); one more is refused with START_FROM_NEWSBLUR. So a launcher tile pressed in two tabs, or pressed
# again after the person gave up at the provider, still starts a sign in, a tile pressed after its sign in finished
# starts afresh, and a provider that never hands the RelayState back stops after LAUNCHER_STARTS laps. A start without
# the mark is never counted.
LAUNCHER_MARK = "launcher"
LAUNCHER_STARTS = 3
LAUNCHER_WINDOW = 5 * 60
LAUNCHER_SESSION_KEY = "sso_launcher_starts"
START_FROM_NEWSBLUR = "start_from_newsblur"
# sso_signin.py: the content type NewsBlur's SAML metadata is served as (saml_metadata).
SAML_METADATA_TYPE = "application/samlmetadata+xml"

# sso_signin.py: what someone sees when a step of the sign in refuses, besides not_found and not_allowed
# (apps/team/views.py FAILURE_MESSAGES), enterprise_only (apps/team/sso_policy.py) and the test's outcomes
# (apps/team/sso_connection.py TEST_MESSAGES).
PAGE_MESSAGES = {
    "rate_limited": gettext_lazy("Please wait a minute before trying again."),
    "signed_out": gettext_lazy("Sign in to NewsBlur as the team's owner, then try again."),
    "connection_not_found": gettext_lazy("That single sign-on address wasn't found."),
    "not_allowed": gettext_lazy("Only the team's owner can try its sign in."),
    "unknown_purpose": gettext_lazy("That sign in can't be finished here."),
    "not_set_up": gettext_lazy("Save your provider's settings before trying them."),
    "no_state": gettext_lazy(
        "Your provider sent you back without this sign in's details. Try it again from your team's settings."
    ),
    "sign_in_expired": gettext_lazy(
        "This sign in expired or was already used. Try it again from your team's settings."
    ),
    "other_browser": gettext_lazy(
        "This sign in was started in another browser, or it expired. Try it again from your team's settings."
    ),
    "account_changed": gettext_lazy(
        "You're signed in to a different account now. Try it again from your team's settings."
    ),
    "provider_changed": gettext_lazy("Your provider's settings changed during this sign in. Try it again."),
    # sso_signin.py: "Use this sign in for my account" (link_owner), once its record is gone or the identity changed.
    "link_expired": gettext_lazy(
        "This button expired or was already used. Try signing in again from your team's settings."
    ),
    sso_people.TRY_AGAIN: gettext_lazy(
        "Another NewsBlur account uses this sign in, or something changed. Try it again from your team's settings."
    ),
    # sso_signin.py: a SAML provider's post to the ACS (saml_acs) longer than apps/team/sso_saml.py MAX_DOCUMENT.
    RESPONSE_TOO_LARGE: gettext_lazy("Your provider's response was too large to read."),
}

REFUSAL_STATUS = {
    RESPONSE_TOO_LARGE: 413,
    "rate_limited": 429,
    "signed_out": 401,
    "connection_not_found": 404,
    "not_found": 404,
    "not_allowed": 403,
    ENTERPRISE_ONLY: 403,
    "account_changed": 403,
    "too_many_tries": 429,
    sso_people.REMOVED_BY_TEAM: 403,
    sso_people.DIRECTORY_INACTIVE: 403,
    sso_people.ACCOUNT_INACTIVE: 403,
    sso_accounts.ACCOUNT_CLOSED: 403,
    OTHER_DEVICE: 403,
    SSO_REQUIRED: 403,
}

# sso_signin.py: what a teammate signing in sees when a step refuses, or once signed in, why they weren't joined.
# %(team)s is the team's name, %(owner)s its owner's username and %(other_team)s the team the person is already on.
SIGN_IN_MESSAGES = {
    "rate_limited": PAGE_MESSAGES["rate_limited"],
    "connection_not_found": PAGE_MESSAGES["connection_not_found"],
    "unknown_purpose": PAGE_MESSAGES["unknown_purpose"],
    "not_available": gettext_lazy("This team's single sign-on isn't available right now. Try again later."),
    "no_state": gettext_lazy(
        "Your provider sent you back without this sign in's details. Try signing in again."
    ),
    "sign_in_expired": gettext_lazy("This sign in expired or was already used. Try signing in again."),
    "other_browser": gettext_lazy(
        "This sign in was started in another browser, or it expired. Try signing in again."
    ),
    "account_changed": gettext_lazy("You're signed in to a different account now. Try signing in again."),
    "provider_changed": gettext_lazy(
        "Your team's single sign-on settings changed during this sign in. Try signing in again."
    ),
    "provider_refused": gettext_lazy("Your provider didn't sign you in."),
    "check_failed": gettext_lazy(
        "Your provider's answer couldn't be checked, so you weren't signed in. Try again, or ask your team's "
        "owner to check its single sign-on settings."
    ),
    sso_people.NO_SUBJECT: gettext_lazy("Your provider didn't say who you are, so you weren't signed in."),
    "link_expired": gettext_lazy("This step expired or was already used. Sign in with single sign-on again."),
    "too_many_tries": gettext_lazy(
        "That was too many wrong passwords. Wait a while, then sign in with single sign-on again."
    ),
    sso_people.TRY_AGAIN: gettext_lazy("Something changed while you were signing in. Try signing in again."),
    sso_people.ACCOUNT_INACTIVE: gettext_lazy(
        "This NewsBlur account is turned off. Write to NewsBlur support."
    ),
    # sso_signin.py: an account a team's single sign-on closed, read by its person who just proved it at the provider.
    # %(team)s is the team signed in through; _refusal names the team that closed it when the sign in knows it.
    sso_accounts.ACCOUNT_CLOSED: sso_accounts.CLOSED_MESSAGE,
    sso_people.REMOVED_BY_TEAM: gettext_lazy(
        "You were removed from %(team)s. Ask its owner to invite you again."
    ),
    # sso_signin.py: the team's directory (apps/team/scim.py) lists the person's work email as inactive, so the sign in
    # gives no seat (apps/team/sso_people.py _join_refusal).
    sso_people.DIRECTORY_INACTIVE: gettext_lazy(
        "Your team's directory doesn't list you as active. Ask your administrator."
    ),
    sso_people.SEAT_LIMIT: gettext_lazy("%(team)s's team is full. Ask %(owner)s, its owner, to make room."),
    sso_people.JOINING_OFF: gettext_lazy(
        "%(team)s doesn't add people when they sign in. Ask %(owner)s, its owner, for an invite."
    ),
    sso_people.ASK_FOR_INVITE: gettext_lazy(
        "If you have a NewsBlur account, sign in to it first, then try %(team)s's single sign-on again. If you don't, "
        "ask %(owner)s, %(team)s's owner, for an invite."
    ),
    OTHER_DEVICE: gettext_lazy(
        "Open this link on the device and in the browser where you started signing in with single sign-on. It "
        "doesn't work anywhere else."
    ),
    # sso_signin.py: a browser whose provider's app launcher started more sign ins than start lets through
    # (LAUNCHER_STARTS).
    START_FROM_NEWSBLUR: gettext_lazy(
        "This sign in couldn't finish from your provider's page. Open NewsBlur and choose \"Sign in with single "
        'sign-on" instead.'
    ),
    sso_people.ALREADY_ON_TEAM: gettext_lazy("You're on %(other_team)s's team. Leave it to join %(team)s."),
    sso_people.OWNS_TEAM: gettext_lazy("You own %(other_team)s's team, so you can't join another."),
    # sso_signin.py: an account whose own team requires single sign-on, signing in through another team's provider
    # (apps/team/sso_policy.py sign_in_refusal). %(team)s is the team that requires it.
    SSO_REQUIRED: gettext_lazy(
        '%(team)s requires you to sign in through its own provider. Use "Sign in with single sign-on" with your '
        "%(team)s work email."
    ),
}
# sso_signin.py: the sentence someone signed in reads (_notice_page) where SIGN_IN_MESSAGES's is written for someone who
# isn't: a sign in that can't give a seat (apps/team/sso_people.py _join_refusal) leaves them only an invite.
SIGNED_IN_MESSAGES = {
    sso_people.ASK_FOR_INVITE: gettext_lazy("To join %(team)s, ask %(owner)s, its owner, for an invite."),
}


@never_cache
@require_GET
def start(request, public_id):
    """sso_signin.py: /sso/start/<public_id>?purpose=test, for the signed in owner of that team, or
    ?purpose=signin&next=<path>, for anyone; with no purpose, the sign on address a provider's app launcher opens, the
    same sign in; or ?purpose=signin&find=<token>, where /sso/find (apps/team/sso_find.py find) sends someone it found
    this team for, whose hint and next come from that token's record alone (_found); or ?app=<token>, an app's sign in
    (apps/api/sso.py start), taken once, whose platform, challenge and hint come from what the app sent there and
    nothing else. No login_hint is read from this address. Keep the state and send the browser to the provider. A start
    carrying LAUNCHER_MARK, where a SAML ACS sends a post that answered no sign in kept for it (saml_acs), is counted
    in this browser's session and refused past LAUNCHER_STARTS (_launcher_start).
    """
    purpose = request.GET.get("purpose")
    if "app" not in request.GET:
        # sso_signin.py: a browser's own sign in starts here, so an app's sign in left in a way the server never sees
        # (its sheet closed by the person) is over, and even this start's rate limited refusal offers no way back to it
        # (_refusal). Every way out of an app's page drops the mark first (app_return); this is the last guard. Popping a
        # mark that isn't there writes no session.
        request.session.pop(APP_SESSION_KEY, None)
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=purpose)
    app, hint, next_url = None, None, request.GET.get("next")
    if "app" in request.GET:
        started = social_auth.consume(APP_START_KIND, request.GET.get("app", ""))
        if not started:
            return _refusal(request, "sign_in_expired", purpose=PURPOSE_SIGNIN)
        app = {"platform": started["platform"], "challenge": started["challenge"]}
        if started["public_id"] != public_id:
            return _refusal(request, "sign_in_expired", purpose=PURPOSE_SIGNIN, app=app)
        purpose, hint = PURPOSE_SIGNIN, started.get("login_hint")
    else:
        purpose = purpose or PURPOSE_SIGNIN
        if LAUNCHER_MARK in request.GET:
            # sso_signin.py: a marked start is only ever a plain sign in, with no next and no hint, whatever else
            # the address carries.
            if not _launcher_start(request):
                return _refusal(request, START_FROM_NEWSBLUR, purpose=PURPOSE_SIGNIN)
            purpose, next_url = PURPOSE_SIGNIN, None
        elif purpose == PURPOSE_SIGNIN and "find" in request.GET:
            hint, next_url = _found(request.GET.get("find", ""), public_id)
    if purpose not in PURPOSES:
        return _refusal(request, "unknown_purpose")
    if purpose == PURPOSE_TEST and not social_auth.has_account_session(request):
        return _refusal(request, "signed_out", purpose=purpose)
    connection = TeamSSOConnection.objects.select_related("team").filter(public_id=public_id).first()
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=purpose, app=app)
    if purpose == PURPOSE_TEST:
        reason = _owner_refusal(request, connection)
        if reason:
            return _refusal(request, reason, connection=connection, purpose=purpose)
        if not _ready(connection):
            return _refusal(request, "not_set_up", purpose=purpose)
        if (
            connection.protocol == TeamSSOConnection.PROTOCOL_OIDC
            and channel_secrets.open_sealed(connection.oidc_client_secret) is None
        ):
            return _refusal(request, "secrets_unavailable", purpose=purpose)
    elif not _available(connection):
        return _refusal(request, "not_available", purpose=purpose, app=app)
    verifier = secrets.token_urlsafe(32)
    request.session[VERIFIER_SESSION_KEY] = verifier
    request.session[PURPOSE_SESSION_KEY] = purpose
    if app:
        request.session[APP_SESSION_KEY] = app["platform"]
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return _start_saml(
            request, connection, purpose, None if app else _safe_next(request, next_url), app, verifier
        )
    code_verifier, code_challenge = sso_oidc.pkce_pair()
    nonce = secrets.token_urlsafe(32)
    state = social_auth.remember(
        STATE_KIND,
        {
            "protocol": TeamSSOConnection.PROTOCOL_OIDC,
            "purpose": purpose,
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "team_id": connection.team_id,
            "issuer": connection.oidc_issuer,
            "client_id": connection.oidc_client_id,
            "user_id": request.user.pk,
            "session_key": request.session.session_key,
            "next": None if app else _safe_next(request, next_url),
            "nonce": nonce,
            "code_verifier": code_verifier,
            "challenge": _challenge_of(verifier),
            "app": app,
        },
    )
    address = sso_oidc.authorize_address(
        connection.oidc_discovery,
        connection.oidc_client_id,
        sso_connection.callback_url(),
        state,
        nonce,
        code_challenge,
        login_hint=hint,
    )
    response = HttpResponseRedirect(address)
    response["Referrer-Policy"] = "no-referrer"
    return response


def _launcher_start(request):
    """Whether a start marked as the provider's app launcher's (LAUNCHER_MARK) may go on, counting it in this browser's
    session: LAUNCHER_STARTS of them within LAUNCHER_WINDOW seconds of the first, until a sign in here finishes.
    """
    now = time.time()
    count, since = request.session.get(LAUNCHER_SESSION_KEY) or (0, now)
    if now - since > LAUNCHER_WINDOW:
        count, since = 0, now
    if count >= LAUNCHER_STARTS:
        return False
    request.session[LAUNCHER_SESSION_KEY] = [count + 1, since]
    return True


def _launcher_address(connection):
    """This connection's own start for a sign in, marked as the provider's app launcher's (start)."""
    path = reverse("sso-start", kwargs={"public_id": connection.public_id})
    return path + "?" + urlencode({"purpose": PURPOSE_SIGNIN, LAUNCHER_MARK: "1"})


def _start_saml(request, connection, purpose, next_url, app, verifier):
    """A SAML connection's start: the AuthnRequest's ID kept with what an OpenID Connect sign in keeps, under the
    RelayState, for ten minutes, one use (apps/api/social_auth.py remember); then the request sent to the provider,
    by HTTP-Redirect, or by a form this page posts for a provider that takes only HTTP-POST."""
    request_id = sso_saml.new_request_id()
    relay_state = social_auth.remember(
        STATE_KIND,
        {
            "protocol": TeamSSOConnection.PROTOCOL_SAML,
            "purpose": purpose,
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "team_id": connection.team_id,
            "issuer": connection.idp_entity_id,
            "client_id": None,
            "user_id": request.user.pk,
            "session_key": request.session.session_key,
            "next": next_url,
            "request_id": request_id,
            "challenge": _challenge_of(verifier),
            "app": app,
        },
    )
    request_xml = sso_saml.authn_request(connection, request_id)
    if sso_saml.posts_sign_in(connection):
        return _render(
            request,
            "team/sso_saml_post.html",
            address=connection.idp_sso_url,
            saml_request=sso_saml.posted_request(request_xml),
            relay_state=relay_state,
        )
    response = HttpResponseRedirect(sso_saml.redirect_address(connection, request_xml, relay_state))
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_GET
def saml_metadata(request, public_id):
    """sso_signin.py: /sso/saml/<public_id>/metadata, NewsBlur's SAML metadata for one team's connection, which is
    also its entity ID (apps/team/sso_saml.py sp_metadata). Answered for a SAML connection of a team that may use
    single sign-on, before its provider is saved too, since the provider's app is often made from it."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited")
    connection = (
        TeamSSOConnection.objects.select_related("team")
        .filter(public_id=public_id, protocol=TeamSSOConnection.PROTOCOL_SAML)
        .first()
    )
    if connection is None or not is_enterprise(connection.team):
        return _refusal(request, "connection_not_found")
    return HttpResponse(sso_saml.sp_metadata(public_id), content_type=SAML_METADATA_TYPE)


@csrf_exempt
@never_cache
@require_POST
def saml_acs(request, public_id):
    """sso_signin.py: /sso/saml/<public_id>/acs, where a team's SAML provider posts its response. The post comes from
    the provider's site, so it carries neither the session cookie nor a CSRF token, and the response itself is what is
    checked. This signs nobody in and touches no session. It takes the sign in kept under the RelayState once (one
    started here, for this connection), checks the response against the request that sign in sent
    (apps/team/sso_saml.py check_response), keeps the person it names, or why not, once, and answers 303 to finish,
    which only the browser holding that sign in's verifier can use. A post whose RelayState is missing or names
    nothing kept (the provider's app launcher, or a sign in used or expired) answers no sign in: nothing in it is read,
    checked, kept or logged, and the answer is 303 to this connection's start, marked as the launcher's, which begins
    a sign in of this browser's own."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > sso_saml.MAX_DOCUMENT:
        return _refusal(request, RESPONSE_TOO_LARGE)
    connection = (
        TeamSSOConnection.objects.select_related("team")
        .filter(public_id=public_id, protocol=TeamSSOConnection.PROTOCOL_SAML)
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found")
    relay_state = request.POST.get("RelayState", "")
    # sso_signin.py: held first, so a RelayState that names nothing kept is not even marked used.
    context = (
        social_auth.consume(STATE_KIND, relay_state) if social_auth.held(STATE_KIND, relay_state) else None
    )
    if context is None:
        response = HttpResponseRedirect(_launcher_address(connection))
        response.status_code = 303
        response["Referrer-Policy"] = "no-referrer"
        return response
    if (
        context.get("protocol") != TeamSSOConnection.PROTOCOL_SAML
        or context.get("connection_id") != connection.pk
        or context.get("purpose") not in PURPOSES
    ):
        return _refusal(request, "sign_in_expired")
    purpose = context["purpose"]
    if purpose == PURPOSE_TEST and enterprise_refusal(connection.team):
        return _refusal(request, ENTERPRISE_ONLY, connection=connection, purpose=purpose)
    if purpose == PURPOSE_SIGNIN and not _available(connection):
        return _refusal(request, "not_available", purpose=purpose, app=context.get("app"))
    if not _ready(connection) or not _same_provider(connection, context):
        return _refusal(request, "provider_changed", purpose=purpose, app=context.get("app"))
    person, reason = sso_saml.check_response(
        connection, request.POST.get("SAMLResponse", ""), context.get("request_id")
    )
    result = social_auth.remember(RETURN_KIND, dict(context, person=person, reason=reason))
    response = HttpResponseRedirect(reverse("sso-finish") + "?" + urlencode({"result": result}))
    response.status_code = 303
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_GET
def oidc_callback(request):
    """sso_signin.py: /sso/oidc/callback, where the provider sends the browser back: the state is taken once and the
    code (or the provider's refusal) kept once for finish, which this answers 303 to."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited")
    token = request.GET.get("state", "")
    if not token:
        return _refusal(request, "no_state")
    context = social_auth.consume(STATE_KIND, token)
    if not context or context.get("protocol") != TeamSSOConnection.PROTOCOL_OIDC:
        return _refusal(request, "sign_in_expired")
    if context.get("purpose") not in PURPOSES:
        return _refusal(request, "unknown_purpose")
    result = social_auth.remember(
        RETURN_KIND,
        dict(
            context,
            code=request.GET.get("code", "")[:4096],
            provider_refused=bool(request.GET.get("error")),
        ),
    )
    response = HttpResponseRedirect(reverse("sso-finish") + "?" + urlencode({"result": result}))
    response.status_code = 303
    response["Referrer-Policy"] = "no-referrer"
    return response


@never_cache
@require_GET
def finish(request):
    """sso_signin.py: /sso/finish, in the browser that started the sign in: for a test, the outcome as a page, kept on
    the connection, and nobody is signed in or the session's account changed; for a sign in, what
    apps/team/sso_people.py resolve said, acted on (_finish_sign_in)."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited")
    context = social_auth.consume(RETURN_KIND, request.GET.get("result", ""))
    verifier = request.session.get(VERIFIER_SESSION_KEY, "")
    if (
        not context
        or not verifier
        or not secrets.compare_digest(context.get("challenge") or "", _challenge_of(verifier))
    ):
        return _refusal(request, "other_browser")
    request.session.pop(VERIFIER_SESSION_KEY, None)
    # sso_signin.py: a sign in came back to this browser, so its provider hands the RelayState back, and its app
    # launcher's next starts are counted afresh (_launcher_start).
    request.session.pop(LAUNCHER_SESSION_KEY, None)
    if context.get("purpose") == PURPOSE_SIGNIN:
        return _finish_sign_in(request, context)
    if context.get("purpose") != PURPOSE_TEST:
        return _refusal(request, "unknown_purpose")
    if not social_auth.matches_account_session(request, context):
        return _refusal(request, "account_changed", purpose=PURPOSE_TEST)
    connection = (
        TeamSSOConnection.objects.select_related("team")
        .filter(pk=context["connection_id"], public_id=context["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=PURPOSE_TEST)
    reason = _owner_refusal(request, connection)
    if reason:
        return _refusal(request, reason, connection=connection, purpose=PURPOSE_TEST)
    if not _ready(connection) or not _same_provider(connection, context):
        return _refusal(request, "provider_changed", purpose=PURPOSE_TEST)
    person, reason = _signed_in_person(connection, context)
    # sso_signin.py: the test still worked when the provider doesn't vouch for the email; the page and the Security
    # tab say why people couldn't join with it.
    email, email_note = (None, None)
    if person:
        email, email_note = sso_people.vouched_email(sso_people.issuer_of(connection), person)
    kept = sso_connection.record_test(
        connection.pk,
        context["issuer"],
        context["client_id"],
        request.user,
        person and person["email"],
        reason,
        email_note=email_note,
        protocol=connection.protocol,
    )
    logging.user(
        request, "~FCSingle sign-on test for team %s: %s" % (connection.team_id, reason or "it worked")
    )
    if reason:
        message = sso_connection.test_message(reason, connection.protocol)
        return _page(request, reason=reason, message=message, tried=True)
    return _page(
        request,
        worked=True,
        tried=True,
        subject=person["subject"],
        email=person["email"],
        name=person["name"],
        email_note=email_note,
        email_note_message=sso_connection.TEST_EMAIL_NOTES.get(email_note),
        owner_link=_owner_link(request, connection, context, person, email) if kept else None,
    )


def _finish_sign_in(request, context):
    """A sign in whose provider answered in this browser: once the answer passes every check, who the person is
    (apps/team/sso_people.py resolve), acted on (_act_on). The connection must still be its team's, on a team that
    may use single sign-on, with the provider the sign in started with. An app's sign in carries what start kept for
    it on to _act_on."""
    app = context.get("app")
    connection = (
        TeamSSOConnection.objects.select_related("team", "team__owner")
        .filter(pk=context["connection_id"], public_id=context["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=PURPOSE_SIGNIN, app=app)
    if not is_enterprise(connection.team) or not _ready(connection):
        return _refusal(request, "not_available", purpose=PURPOSE_SIGNIN, app=app)
    if not _same_provider(connection, context):
        return _refusal(request, "provider_changed", purpose=PURPOSE_SIGNIN, app=app)
    person, reason = _signed_in_person(connection, context)
    if reason:
        logging.user(request, "~FCSingle sign-on for team %s: %s" % (connection.team_id, reason))
        return _refusal(request, reason, purpose=PURPOSE_SIGNIN, app=app)
    outcome = sso_people.resolve(connection, person, request)
    logging.user(request, "~FCSingle sign-on for team %s: %s" % (connection.team_id, outcome.kind))
    issuer = sso_people.issuer_of(connection)
    return _act_on(request, connection, outcome, issuer, person["subject"], context.get("next"), app=app)


@never_cache
@require_POST
def link_account(request):
    """sso_signin.py: /sso/link, the password that proves the account a pending link names is this person's. The
    pending link is the one this browser was given (its verifier is in this session), at most ten minutes old (or
    thirty from its newest mailed link), for the account it was made for and no other, and taken once, when the
    password is right. A wrong password links nothing and shows the page again; WRONG_PER_LINK of them end the pending
    link. On the page for an email several accounts use, the username typed names the account (_link_chosen).
    """
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_SIGNIN)
    token = request.POST.get("link", "")
    pending = _pending_link(request, token)
    if pending is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    if pending.get("choose"):
        return _link_chosen(request, token, pending)
    user = User.objects.filter(pk=pending["user_id"]).first()
    if user is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    if _too_many_wrong(token, user.pk):
        cache.delete(_link_key(token))
        return _refusal(request, "too_many_tries", purpose=PURPOSE_SIGNIN)
    if not _password_proves(user, request.POST.get("password", "")):
        _count_wrong(token, user.pk)
        logging.user(request, "~FRSingle sign-on for team %s: wrong password" % pending["team_id"])
        if _too_many_wrong(token, user.pk):
            cache.delete(_link_key(token))
            return _refusal(request, "too_many_tries", purpose=PURPOSE_SIGNIN)
        return _prove_page(request, token, user, pending, reason=WRONG_PASSWORD)
    if social_auth.consume(LINK_KIND, token) is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    request.session.pop(LINK_VERIFIER_SESSION_KEY, None)
    return _link_proven(request, pending, user)


def _link_chosen(request, token, pending):
    """link_account on the page for an email several accounts use: the username typed, in any case, names one of the
    accounts using that email, and its password proves it. A wrong answer reads the same whatever was typed, so
    nothing tells a username that is one of them from one that isn't before the password is right: a username of
    another account, with that account's own right password, is wrong, and so is the right password of an account
    that took WRONG_PER_ACCOUNT wrong ones this hour. Wrong answers count on the pending link and, when the username
    is one of the accounts, on that account, as for one account.

    On the page for a sign in whose email names no account, on a team that requires single sign-on (name_account), the
    username names any account, and everything else is the same: nothing tells a username that exists from one that
    doesn't before the password is right."""
    if _too_many_wrong(token, None):
        cache.delete(_link_key(token))
        return _refusal(request, "too_many_tries", purpose=PURPOSE_SIGNIN)
    email = None if pending.get("name_account") else pending["email"]
    account = _account_using(email, request.POST.get("username", ""))
    proven = _password_proves(account, request.POST.get("password", ""))
    if not proven or _too_many_wrong(token, account.pk):
        _count_wrong(token, account.pk if account else None)
        logging.user(
            request, "~FRSingle sign-on for team %s: wrong username or password" % pending["team_id"]
        )
        if _too_many_wrong(token, None):
            cache.delete(_link_key(token))
            return _refusal(request, "too_many_tries", purpose=PURPOSE_SIGNIN)
        return _prove_page(request, token, None, pending, reason=WRONG_PASSWORD)
    if social_auth.consume(LINK_KIND, token) is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    request.session.pop(LINK_VERIFIER_SESSION_KEY, None)
    return _link_proven(request, pending, account)


@never_cache
@require_POST
def mail_link(request):
    """sso_signin.py: /sso/link/mail, "Email me a link" on the page that asks for an account's password, and the one
    way in for an account with no password. The link goes to the address on the account the pending link names, never
    to one the provider gave or someone typed, and only while that address is still the one the pending link was made
    for. It proves the account once, for MAIL_LINK_TTL, for this pending link alone, and only opened in this browser
    (open_mailed_link); the pending link lives as long. At most MAILS_PER_LINK for one pending link and
    MAILS_PER_ACCOUNT in MAILS_ACCOUNT_WINDOW for one account; past them the page says so and sends nothing.
    """
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_SIGNIN)
    token = request.POST.get("link", "")
    pending = _pending_link(request, token)
    if pending is None or pending.get("choose"):
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    user = User.objects.filter(pk=pending["user_id"]).first()
    if user is None or (user.email or "").strip().lower() != pending["email"].lower():
        return _refusal(request, sso_people.TRY_AGAIN, purpose=PURPOSE_SIGNIN)
    if _too_many_mails(token, user.pk):
        return _prove_page(request, token, user, pending, reason=TOO_MANY_MAILS)
    _count_mail(token, user.pk)
    mailed = secrets.token_urlsafe(32)
    now = time.time()
    cache.set(_mail_key(mailed), {"link": token, "user_id": user.pk, "made": now}, MAIL_LINK_TTL)
    cache.set(_until_key(token), now + MAIL_LINK_TTL, PENDING_LONGEST)
    _send_link_mail(user, pending["team_name"], mailed)
    logging.user(
        request, "~FCSingle sign-on for team %s: mailed a link to prove an account" % pending["team_id"]
    )
    return _prove_page(request, token, user, pending, reason=MAIL_SENT)


@never_cache
@require_GET
def open_mailed_link(request, token):
    """sso_signin.py: /sso/link/mail/<token>, the link mail_link sent, opened. In the browser whose pending link it was
    made for (that pending link's verifier is in this session), within MAIL_LINK_TTL and while that pending link is
    unused, it proves the account, once: the identity is linked and the account signed in there, as a right password
    does. Opened in any other browser it links nothing, signs nobody in and isn't used up, and the page says to open
    it where the sign in started."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_SIGNIN)
    mailed = cache.get(_mail_key(token)) if 0 < len(token) <= MAX_TOKEN_LENGTH else None
    if not mailed or time.time() - mailed.get("made", 0) > MAIL_LINK_TTL:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    link = mailed["link"]
    stored = cache.get(_link_key(link))
    if not stored:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    if not _held_here(request, stored):
        logging.user(
            request, "~FRSingle sign-on for team %s: a mailed link opened elsewhere" % stored["team_id"]
        )
        return _refusal(request, OTHER_DEVICE, purpose=PURPOSE_SIGNIN)
    pending = _pending_link(request, link)
    if pending is None or pending.get("user_id") != mailed["user_id"]:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    if not cache.add(_mail_key(token) + ":used", True, MAIL_LINK_TTL):
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    cache.delete(_mail_key(token))
    if social_auth.consume(LINK_KIND, link) is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    request.session.pop(LINK_VERIFIER_SESSION_KEY, None)
    user = User.objects.filter(pk=pending["user_id"]).first()
    if user is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    return _link_proven(request, pending, user)


@never_cache
@require_POST
def link_session(request):
    """sso_signin.py: /sso/link/session, "Link to your account" for someone signed in to NewsBlur whose provider's email
    can't name an account (apps/team/sso_people.py resolve, case 3): the session is the proof. Its record is taken
    once, in the session it was made for and for the account signed in there; the identity is then linked and the
    person signed in (_link_proven), with the seat an invite gave them or told to ask for one: a sign in whose email
    doesn't count on a verified domain gives no seat (apps/team/sso_people.py _join_refusal)."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_SIGNIN)
    context = social_auth.consume(SESSION_LINK_KIND, request.POST.get("link", ""))
    if not context:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    if not social_auth.matches_account_session(request, context):
        return _refusal(request, "account_changed", purpose=PURPOSE_SIGNIN)
    return _link_proven(request, context, request.user)


@never_cache
@require_POST
def link_owner(request):
    """sso_signin.py: /sso/link/owner, "Use this sign in for my account" on the result of the owner's test that worked:
    the identity the test signed in is linked to the owner's own account, the session being the proof. Its record
    (_owner_link) is taken once, in the session that ran the test, by the owner who ran it, while that test is still
    the connection's last that worked with the same provider (a later test, another provider or its removal ends it).
    It makes no seat, since the owner has one, and signs nobody in."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_TEST)
    context = social_auth.consume(OWNER_LINK_KIND, request.POST.get("link", ""))
    if not context:
        return _refusal(request, "link_expired", purpose=PURPOSE_TEST)
    if not social_auth.matches_account_session(request, context):
        return _refusal(request, "account_changed", purpose=PURPOSE_TEST)
    connection = (
        TeamSSOConnection.objects.select_related("team")
        .filter(pk=context["connection_id"], public_id=context["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=PURPOSE_TEST)
    reason = _owner_refusal(request, connection)
    if reason:
        return _refusal(request, reason, connection=connection, purpose=PURPOSE_TEST)
    if not _ready(connection) or not _same_provider(connection, context):
        return _refusal(request, "provider_changed", purpose=PURPOSE_TEST)
    if _stamp(connection.tested_date) != context["tested"]:
        # sso_signin.py: a later test ran since, so this button is no longer its last test's.
        return _refusal(request, "link_expired", purpose=PURPOSE_TEST)
    outcome = sso_people.link(
        connection, context["issuer"], context["subject"], context["email"], request.user
    )
    logging.user(request, "~FCSingle sign-on test for team %s: %s" % (connection.team_id, outcome.kind))
    if outcome.reason == sso_people.NOT_AVAILABLE:
        return _refusal(request, "provider_changed", purpose=PURPOSE_TEST)
    if outcome.reason:
        return _refusal(request, outcome.reason, connection=connection, purpose=PURPOSE_TEST)
    return _page(request, linked=True, username=request.user.username)


@never_cache
@require_POST
def join_team(request):
    """sso_signin.py: /sso/join, Join on the join step, for the account a sign in just signed in, in the same session.
    The join step's record is taken once. Joined, the browser goes on to next; refused, the person, still signed in,
    is told why. An app's join step is for the account its handoff names, pressed in the browser that showed it (this
    browser isn't signed in to that account), and goes on to the app's landing (_hand_to_app) either way: joined,
    straight there, which ends the app's sign in in this browser; refused, by the notice's Continue (app_return). Until
    the record is read, the app whose sign in is under way here (its mark, still kept while its join step is open) is
    offered the way back; once it is read, its app alone says so: a browser's join step never does.
    """
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_SIGNIN)
    context = social_auth.consume(JOIN_KIND, request.POST.get("join", ""))
    if not context:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN)
    app = context.get("app")
    # sso_signin.py: a closed account's browser join step, like an app's, is for an account this browser isn't signed
    # in to, so it is taken in the same browser session the step was shown in (_closed_join_page).
    closed = bool(context.get("closed")) and not app
    if app or closed:
        if not _same_browser(request, context):
            return _refusal(request, "other_browser", purpose=PURPOSE_SIGNIN, app=app)
        user = User.objects.filter(pk=context["user_id"]).first()
        if user is None:
            return _refusal(request, sso_people.TRY_AGAIN, purpose=PURPOSE_SIGNIN, app=app)
    elif not social_auth.matches_account_session(request, context):
        return _refusal(request, "account_changed", purpose=PURPOSE_SIGNIN, app=None)
    else:
        user = request.user
    connection = (
        TeamSSOConnection.objects.select_related("team", "team__owner")
        .filter(pk=context["connection_id"], public_id=context["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=PURPOSE_SIGNIN, app=app)
    reason = sso_people.join(
        connection,
        user,
        context["issuer"],
        context["subject"],
        context["email"],
        invite_id=context.get("invite_id"),
    )
    logging.user(request, "~FCSingle sign-on join for team %s: %s" % (connection.team_id, reason or "joined"))
    if closed:
        return _after_closed_join(request, connection, user, reason, context)
    if not app:
        if reason:
            return _notice_page(request, connection.team, user, reason, context["next"])
        return HttpResponseRedirect(context["next"])
    if reason:
        return _notice_page(request, connection.team, user, reason, _way_out(app, handoff=context["handoff"]))
    # sso_signin.py: joined, the browser goes to the app's scheme, which ends this app's sign in here.
    request.session.pop(APP_SESSION_KEY, None)
    return _app_redirect(_landing(app, handoff=context["handoff"]))


def _after_closed_join(request, connection, user, reason, context):
    """A closed account's Join in a browser (join_team). Refused, the account stays closed, this browser stays as it
    was, and the person reads why. Joined, the seat opened the account (apps/team/sso_accounts.py open_at_seat), so
    only now is it signed in here, asking first when this browser is signed in to another account (_switch_page), and
    the browser goes on to next."""
    if reason:
        return _refusal(request, reason, purpose=PURPOSE_SIGNIN, team=connection.team, app=None)
    # sso_signin.py: read again, since the join opened it after it was loaded.
    user = User.objects.get(pk=user.pk)
    if social_auth.has_account_session(request) and request.user.pk != user.pk:
        return _switch_page(
            request,
            connection,
            sso_people.Outcome(user=user),
            context["issuer"],
            context["subject"],
            context["next"],
        )
    sign_in(request, user, SIGN_IN_METHOD, team_id=connection.team_id)
    return HttpResponseRedirect(context["next"])


@never_cache
@require_POST
def switch_account(request):
    """sso_signin.py: /sso/switch, "Sign in as <account>" on the page that asks before a sign in changes the account
    this browser is signed in to (_switch_page). Its record is taken once, in the session it was made for, while the
    account it names is still the one signed in there. The account the sign in ended with is then signed in here if
    it still may be (apps/team/sso_people.py finish_refusal), and the sign in goes on as any other (_after_sign_in).
    Only a browser's sign in asks this (an app's never signs this browser in), so no refusal here offers a way back to
    an app, whatever app's sign in is under way in this browser.
    """
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited", purpose=PURPOSE_SIGNIN, app=None)
    context = social_auth.consume(SWITCH_KIND, request.POST.get("switch", ""))
    if not context:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN, app=None)
    if not social_auth.matches_account_session(request, context):
        return _refusal(request, "account_changed", purpose=PURPOSE_SIGNIN, app=None)
    connection = (
        TeamSSOConnection.objects.select_related("team", "team__owner")
        .filter(pk=context["connection_id"], public_id=context["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=PURPOSE_SIGNIN, app=None)
    reason = sso_people.finish_refusal(
        connection.team_id, context["issuer"], context["subject"], context["target_id"]
    )
    if reason:
        return _refusal(request, reason, purpose=PURPOSE_SIGNIN, team=connection.team, app=None)
    user = User.objects.get(pk=context["target_id"])
    refusal = sign_in_refusal(user, SIGN_IN_METHOD, team_id=connection.team_id)
    if refusal is not None:
        return _refusal(request, SSO_REQUIRED, purpose=PURPOSE_SIGNIN, team=refusal.team, app=None)
    outcome = sso_people.Outcome(
        user=user,
        notice=context["notice"],
        offer_join=context["offer_join"],
        email=context["email"],
        again=context["again"],
    )
    logging.user(request, "~FCSingle sign-on for team %s: switched accounts" % connection.team_id)
    sign_in(request, user, SIGN_IN_METHOD, team_id=connection.team_id)
    return _after_sign_in(
        request, connection, outcome, context["issuer"], context["subject"], context["next"]
    )


@never_cache
@require_GET
def app_return(request):
    """sso_signin.py: /sso/return?landing=<key>, every way out of an app's sign in page to the app that isn't Join:
    "Not now" on the join step and on "Use single sign-on with your account", Continue on the notice, Cancel on the
    proof, and "Return to the app" on a refusal (_way_out). The app's sign in ends here: this browser's mark for that app
    is dropped, and the browser goes to the app's scheme with the handoff or reason word the page's way out carried. The
    scheme comes from the platform start kept, read from the way out's record, or once that is gone (ten minutes on, or
    a key nobody kept) from this browser's mark, with reason expired; with neither, nothing changes and the page says
    the step expired. Nothing else in the request is read. It isn't rate limited: it only ends what this browser keeps
    and goes to a scheme kept here, and a refusal here would offer this same way out."""
    token = request.GET.get("landing", "")
    kept = cache.get(_way_out_key(token)) if 0 < len(token) <= MAX_TOKEN_LENGTH else None
    marked = _session_app(request)
    if kept:
        landing = _landing(kept, handoff=kept.get("handoff"), reason=kept.get("reason"))
    else:
        landing = _landing(marked, reason=LANDING_EXPIRED)
    if landing is None:
        return _refusal(request, "link_expired", purpose=PURPOSE_SIGNIN, app=None)
    # sso_signin.py: the mark goes with the app's sign in this ends; another app's, started in this browser since, keeps
    # its own.
    if marked and marked["platform"] == (kept or marked)["platform"]:
        request.session.pop(APP_SESSION_KEY, None)
    return _app_redirect(landing)


def _act_on(request, connection, outcome, issuer, subject, next_url, app=None):
    """What a sign in comes to (apps/team/sso_people.py Outcome), as the browser sees it: a refusal page with nobody
    signed in; the page that asks for proof of the account using the person's email (or, when several do, for the
    username and password of one); the offer to link the account signed in in this browser; or the account signed
    in, then the join step, why they weren't joined, or next. This is the one place a sign in signs this browser in,
    and it never changes the account already signed in here without asking (_switch_page), whatever the sign in's
    purpose or where it started. An app's sign in (app, its platform and challenge as start kept them) never signs
    this browser in: it ends on the app's landing (_hand_to_app), and app is carried in the records of the steps
    between (the pending link, the session link)."""
    next_url = next_url or reverse("index")
    carried = {"app": app}
    if outcome.reason:
        return _refusal(
            request,
            outcome.reason,
            purpose=PURPOSE_SIGNIN,
            team=connection.team,
            app=app,
            closed=outcome.closed,
        )
    if outcome.closed is not None:
        # sso_signin.py: an account a team's single sign-on closed, whose person may take their seat again: the join
        # step comes before anything signs in, a browser or an app, and its Join opens the account with the seat
        # (join_team). "Not now" leaves it closed and signed in to nothing (apps/team/sso_accounts.py).
        return _closed_join_page(request, connection, outcome, issuer, subject, next_url, app)
    if outcome.prove_user is not None or outcome.choose_account or outcome.name_account:
        verifier = secrets.token_urlsafe(32)
        request.session[LINK_VERIFIER_SESSION_KEY] = verifier
        pending = {
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "team_id": connection.team_id,
            "team_name": connection.team.name,
            "issuer": issuer,
            "subject": subject,
            "email": outcome.email,
            "user_id": outcome.prove_user.pk if outcome.prove_user else None,
            # sso_signin.py: the person types a username and its password (_link_chosen), among the accounts using
            # the email (choose), or among every account when the email names none (name_account).
            "choose": outcome.choose_account or outcome.name_account,
            "name_account": outcome.name_account,
            "owner_name": connection.team.owner.username if connection.team.owner_id else "",
            "next": next_url,
            "challenge": _challenge_of(verifier),
            "made": time.time(),
            **carried,
        }
        # sso_signin.py: kept as apps/api/social_auth.py remember keeps it, for as long as mailed links could keep it
        # alive; _pending_link holds it to its own lifetime.
        token = secrets.token_urlsafe(32)
        cache.set(_link_key(token), pending, PENDING_LONGEST)
        return _prove_page(request, token, outcome.prove_user, pending)
    if outcome.session_user is not None:
        if not request.session.session_key:
            request.session.save()
        link = social_auth.remember(
            SESSION_LINK_KIND,
            {
                "connection_id": connection.pk,
                "public_id": connection.public_id,
                "issuer": issuer,
                "subject": subject,
                "email": outcome.email,
                "user_id": outcome.session_user.pk,
                "session_key": request.session.session_key,
                "next": next_url,
                **carried,
            },
        )
        return _render(
            request,
            "team/sso_link_session.html",
            team=connection.team.name,
            username=outcome.session_user.username,
            link=link,
            continue_url=_way_out(app, reason=LANDING_CANCELLED) if app else next_url,
        )
    # sso_signin.py: an account whose own team requires single sign-on signs in only through that team's provider
    # (apps/team/sso_policy.py), so a sign in through this one ends here, before the browser or an app is signed in.
    refusal = sign_in_refusal(outcome.user, SIGN_IN_METHOD, team_id=connection.team_id)
    if refusal is not None:
        return _refusal(request, SSO_REQUIRED, purpose=PURPOSE_SIGNIN, team=refusal.team, app=app)
    if app:
        return _hand_to_app(request, connection, outcome, issuer, subject, app)
    if social_auth.has_account_session(request) and request.user.pk != outcome.user.pk:
        return _switch_page(request, connection, outcome, issuer, subject, next_url)
    sign_in(request, outcome.user, SIGN_IN_METHOD, team_id=connection.team_id)
    return _after_sign_in(request, connection, outcome, issuer, subject, next_url)


def _after_sign_in(request, connection, outcome, issuer, subject, next_url):
    """A browser just signed in to outcome.user by a sign in: the join step, why they weren't joined, or next."""
    if outcome.offer_join:
        return _join_page(request, connection, outcome, issuer, subject, next_url)
    if outcome.notice:
        return _notice_page(request, connection.team, outcome.user, outcome.notice, next_url)
    return HttpResponseRedirect(next_url)


def _closed_join_page(request, connection, outcome, issuer, subject, next_url, app):
    """The join step of an account a team's single sign-on closed (apps/team/sso_people.py Outcome.closed), before
    anything signs it in. An app's is its usual one (_hand_to_app): its Join opens the account with the seat and its
    handoff signs the app in, while "Not now" hands the app a handoff apps/api/sso.py complete refuses as
    account_closed. A browser's names the account in its record, taken in this same browser session (join_team), with
    the closed sentence above Join; Join opens the account with the seat and only then signs this browser in, and
    "Not now" goes on to next with this browser as it was, the account closed and signed in to nothing."""
    if app:
        return _hand_to_app(request, connection, outcome, issuer, subject, app)
    return _join_page(request, connection, outcome, issuer, subject, next_url, closed=outcome.closed)


def _join_page(
    request, connection, outcome, issuer, subject, continue_url, app=None, handoff=None, closed=None
):
    """The join step for outcome.user, its Join taken once (join_team) in this browser's session; "Not now" goes to
    continue_url. An app's join step carries the app and its handoff, so Join ends on the app's landing too. A closed
    account's (closed, its lock; _closed_join_page) is marked so in the record, which join_team takes in this browser
    session without the account signed in here, and shows the closed sentence.
    """
    if not request.session.session_key:
        request.session.save()
    join = social_auth.remember(
        JOIN_KIND,
        {
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "issuer": issuer,
            "subject": subject,
            # sso_signin.py: the email this sign in's provider vouched for, or None, which
            # apps/team/sso_people.py join holds to the seat rule again when Join is pressed.
            "email": outcome.email,
            "user_id": outcome.user.pk,
            "session_key": request.session.session_key,
            "next": None if app else continue_url,
            "app": app,
            "handoff": handoff,
            "closed": closed is not None,
            # sso_signin.py: the email invite that takes back a closed account whose seat ended, which Join accepts
            # (apps/team/sso_people.py returning_invite), or None. Only its id: Join reads it again.
            "invite_id": outcome.invite.pk if outcome.invite is not None else None,
        },
    )
    return _render(
        request,
        "team/sso_join.html",
        team=connection.team.name,
        username=outcome.user.username,
        own_plan_message=own_plan_on_join(outcome.user)["message"],
        join=join,
        again=outcome.again,
        continue_url=continue_url,
        requires_sso=connection.require_sso_date is not None,
        closed_message=sso_accounts.closed_message(outcome.closed) if outcome.closed is not None else None,
        # sso_signin.py: and joining again, its leaving would close it again (apps/team/sso_accounts.py).
        leaving_message=(
            sso_accounts.LEAVING_CLOSES_MESSAGE % {"team": connection.team.name}
            if outcome.closed is not None
            else None
        ),
        # sso_signin.py: a browser's closed account, whose person just proved it, may ask for its sites instead of
        # joining, its key bound to this browser (apps/team/sso_recovery.py).
        closed_sites_key=(
            sso_recovery.closed_sites_key(request, outcome.user.pk) if closed is not None else None
        ),
    )


def _hand_to_app(request, connection, outcome, issuer, subject, app):
    """An app's sign in, where a browser sign in would sign this browser in: this browser is left as it was, and the
    sign in lands on the app's own scheme with a handoff (_landing), fresh random text that is nothing but a key to
    its record, which apps/api/sso.py complete takes once, within ten minutes, with the verifier whose challenge the
    app gave at the start. The join step or the notice come first, as in a browser sign in; their ways on (Join,
    "Not now", Continue) all lead to that one landing, through this server (join_team, app_return), and the mark stays
    until then."""
    handoff = social_auth.remember(
        HANDOFF_KIND,
        {
            "user_id": outcome.user.pk,
            "team_id": connection.team_id,
            "issuer": issuer,
            "subject": subject,
            "challenge": app["challenge"],
            "created": outcome.created,
            "made": time.time(),
        },
    )
    if outcome.offer_join:
        return _join_page(
            request,
            connection,
            outcome,
            issuer,
            subject,
            _way_out(app, handoff=handoff),
            app=app,
            handoff=handoff,
        )
    if outcome.notice:
        return _notice_page(
            request, connection.team, outcome.user, outcome.notice, _way_out(app, handoff=handoff)
        )
    # sso_signin.py: straight to the app's scheme, which ends this sign in here, so a later refusal in this browser
    # with no record of its own no longer offers a way back to the app (_refusal).
    request.session.pop(APP_SESSION_KEY, None)
    return _app_redirect(_landing(app, handoff=handoff))


def _switch_page(request, connection, outcome, issuer, subject, next_url):
    """A browser's sign in, of any purpose, started anywhere, that would sign this browser in to another account than
    the one signed in here: the person is asked first, with both named. Going on is a POST (switch_account) whose record is taken once,
    in this session, while this account is still signed in here; staying is a link to next and changes nothing.
    """
    switch = social_auth.remember(
        SWITCH_KIND,
        {
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "issuer": issuer,
            "subject": subject,
            "user_id": request.user.pk,
            "session_key": request.session.session_key,
            "target_id": outcome.user.pk,
            "notice": outcome.notice,
            "offer_join": outcome.offer_join,
            "email": outcome.email,
            "again": outcome.again,
            "next": next_url,
        },
    )
    return _render(
        request,
        "team/sso_switch.html",
        team=connection.team.name,
        current=request.user.username,
        username=outcome.user.username,
        switch=switch,
        continue_url=next_url,
    )


def _landing(app, handoff=None, reason=None):
    """Where an app's sign in ends: <scheme>://sso, the scheme the platform kept at its start names
    (apps/api/social_auth.py APP_SCHEMES), with the handoff the app finishes, or the reason it ended without one
    (refused, expired, cancelled). None for a browser's sign in."""
    scheme = social_auth.APP_SCHEMES.get((app or {}).get("platform"))
    if scheme is None:
        return None
    query = {"handoff": handoff} if handoff else {"reason": reason}
    return "%s://%s?%s" % (scheme, LANDING_HOST, urlencode(query))


def _way_out(app, handoff=None, reason=None):
    """The address of a way out of an app's sign in page to the app, which ends that sign in in this browser on its way
    (app_return): a key to the landing kept here (WAY_OUT_KIND), with the platform start kept for the app and the
    handoff or reason word, for social_auth.TTL. None for a browser's sign in."""
    if _landing(app, handoff=handoff, reason=reason) is None:
        return None
    token = secrets.token_urlsafe(32)
    cache.set(
        _way_out_key(token),
        {"platform": app["platform"], "handoff": handoff, "reason": reason},
        social_auth.TTL,
    )
    return "%s?%s" % (reverse("sso-app-return"), urlencode({"landing": token}))


def _way_out_key(token):
    """Where a way out's landing is kept, by a digest of its key, as a mailed link's record is (_mail_key)."""
    return "social:%s:%s" % (WAY_OUT_KIND, _digest(token))


def _app_redirect(landing):
    response = social_auth.AppRedirect(landing)
    response["Referrer-Policy"] = "no-referrer"
    return response


def _same_browser(request, context):
    """Whether this is the browser session a record was made in, signed in or not."""
    key = request.session.session_key or ""
    return bool(key) and secrets.compare_digest(context.get("session_key") or "", key)


def _session_app(request):
    """The app whose sign in is under way in this browser (APP_SESSION_KEY), or None: only for a refusal page with no
    record of its own, to offer the way back to that app, and for a way out whose record is gone (app_return).
    """
    platform = request.session.get(APP_SESSION_KEY)
    return {"platform": platform} if platform in social_auth.APP_SCHEMES else None


def _found(token, public_id):
    """(hint, next) from the record /sso/find kept for a sign in at this team (apps/team/sso_find.py find), taken once
    and at most ten minutes old; (None, None) for a token made up, used, older, or kept for another team's sign in, so
    the sign in still starts, without a hint, and goes to the reader."""
    found = social_auth.consume(FIND_KIND, token)
    if (
        not found
        or found.get("public_id") != public_id
        or time.time() - found.get("made", 0) > social_auth.TTL
    ):
        return None, None
    return found.get("login_hint"), found.get("next")


def clean_hint(value):
    """The email a person typed, as the login hint their provider may fill in (apps/team/sso_oidc.py
    authorize_address): without the spaces around it, at most sso_people.MAX_EMAIL_LENGTH characters, with no space,
    line break or other unprintable character inside; else None. A convenience only: nothing reads it back, and who
    signs in comes from the provider's checked answer alone."""
    text = (value or "").strip()
    if (
        not text
        or len(text) > sso_people.MAX_EMAIL_LENGTH
        or not text.isprintable()
        or any(character.isspace() for character in text)
    ):
        return None
    return text


def _prove_page(request, token, user, pending, reason=None):
    """The page that asks for proof that user, the account a pending link names, is this person's: its password, or a
    link mailed to it (mail_link), the one way in for an account with no password. With no user (an email several
    accounts use), it asks for a username and its password and names no account. The email shown is the person's own,
    which their provider just vouched for. For name_account (an email that names no account, on a team that requires
    single sign-on) it asks the same and shows no email."""
    return _render(
        request,
        "team/sso_prove.html",
        status=PROVE_STATUS.get(reason, 200),
        reason=reason,
        link=token,
        choose=user is None,
        name_account=bool(pending.get("name_account")),
        owner=pending.get("owner_name") or pending["team_name"],
        username=user.username if user else "",
        email=pending["email"],
        team=pending["team_name"],
        has_password=user is not None and user.has_usable_password(),
        minutes=MAIL_LINK_TTL // 60,
        cancel_url=_way_out(pending.get("app"), reason=LANDING_CANCELLED),
    )


def _link_proven(request, pending, user):
    """The identity a pending link (or a session link's record) names, linked to user, an account just proven to be
    this person's (apps/team/sso_people.py link), and acted on as a sign in, carrying on the app the record kept from
    the sign in's start."""
    app = pending.get("app")
    connection = (
        TeamSSOConnection.objects.select_related("team", "team__owner")
        .filter(pk=pending["connection_id"], public_id=pending["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found", purpose=PURPOSE_SIGNIN, app=app)
    # sso_signin.py: asked once the account is proven, before anything is linked: an account whose own team requires
    # single sign-on links nothing here and signs in only through that team's provider (apps/team/sso_policy.py).
    refusal = sign_in_refusal(user, SIGN_IN_METHOD, team_id=connection.team_id)
    if refusal is not None:
        return _refusal(request, SSO_REQUIRED, purpose=PURPOSE_SIGNIN, team=refusal.team, app=app)
    outcome = sso_people.link(connection, pending["issuer"], pending["subject"], pending["email"], user)
    logging.user(request, "~FCSingle sign-on for team %s: %s" % (connection.team_id, outcome.kind))
    return _act_on(
        request, connection, outcome, pending["issuer"], pending["subject"], pending["next"], app=app
    )


def _owner_link(request, connection, context, person, email):
    """The record behind "Use this sign in for my account" on the result of the owner's test that worked (link_owner),
    or None when the provider's id for this person is already linked. It names the test (the connection's
    tested_date, which a later test, another provider or its removal changes), the owner who ran it and their
    session."""
    if sso_people.is_linked(connection.team_id, context["issuer"], person["subject"]):
        return None
    tested = TeamSSOConnection.objects.filter(pk=connection.pk).values_list("tested_date", flat=True).first()
    if tested is None:
        return None
    return social_auth.remember(
        OWNER_LINK_KIND,
        {
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "protocol": connection.protocol,
            "issuer": context["issuer"],
            "client_id": context["client_id"],
            "subject": person["subject"],
            "email": email,
            "user_id": request.user.pk,
            "session_key": request.session.session_key,
            "tested": _stamp(tested),
        },
    )


def _stamp(value):
    return value.isoformat() if value else None


def _account_using(email, username):
    """The account named username in any case (the one named exactly so first) that uses email in any case, or None.
    With no email, the account named username, whatever its email."""
    username = (username or "").strip()
    if not username or len(username) > User._meta.get_field("username").max_length:
        return None
    named = User.objects.filter(username__iexact=username)
    if email is not None:
        named = named.filter(email__iexact=email)
    accounts = list(named.order_by("pk")[:10])
    exact = [account for account in accounts if account.username == username]
    return (exact or accounts or [None])[0]


def _password_proves(user, password):
    """Whether password is user's, checked as signing in checks it. With no account a password is still hashed once,
    as Django's ModelBackend does for a username it doesn't know, so both answers take as long."""
    if user is None:
        User().set_password(password)
        return False
    if not password:
        return False
    proven = authenticate(username=user.username, password=password)
    return proven is not None and proven.pk == user.pk


def _send_link_mail(user, team_name, token):
    """The mail with the link that proves user's account, to the address on the account (apps/team/grants.py _send
    sends to user.email), in the account's language. The link is in this mail and nowhere else: not in its subject,
    a page or a log line."""
    profile = Profile.objects.get(user=user)
    address = "https://%s%s" % (
        Site.objects.get_current().domain,
        reverse("sso-link-mail-open", kwargs={"token": token}),
    )
    data = {"user": user, "team_name": team_name, "link": address, "minutes": MAIL_LINK_TTL // 60}
    with account_translation(profile):
        text = render_to_string("mail/email_team_sso_link.txt", data)
        html = render_to_string("mail/email_team_sso_link.xhtml", data)
        subject = gettext("Use your NewsBlur account with %(team)s's single sign-on") % {"team": team_name}
    grants._send(profile, subject, text, html, "team_sso_link")


def _notice_page(request, team, user, reason, next_url):
    """Someone signed in who wasn't joined to the team, told why, with Continue to next."""
    return _render(
        request,
        "team/sso_signin.html",
        signed_in=True,
        reason=reason,
        message=_sign_in_message(reason, team, user, signed_in=True),
        continue_url=next_url,
    )


def _pending_link(request, token):
    """The pending link token names, when this browser was given it and it is at most ten minutes old, or thirty
    minutes from the newest link mailed for it (mail_link), else None. It is read here and taken only once the proof
    is right (link_account, open_mailed_link)."""
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    pending = cache.get(_link_key(token))
    if not pending or not _held_here(request, pending):
        return None
    until = max(pending.get("made", 0) + social_auth.TTL, cache.get(_until_key(token)) or 0)
    if time.time() > until:
        return None
    return pending


def _held_here(request, pending):
    """Whether this browser holds the pending link's verifier: it is the browser that started that sign in."""
    verifier = request.session.get(LINK_VERIFIER_SESSION_KEY, "")
    return bool(verifier) and secrets.compare_digest(pending.get("challenge", ""), _challenge_of(verifier))


def _link_key(token):
    """Where a pending link is kept, as apps/api/social_auth.py remember keeps its records, so consume takes it."""
    return "social:%s:%s" % (LINK_KIND, token)


def _until_key(token):
    """Until when the links mailed for a pending link keep it alive (mail_link)."""
    return "social:sso-link-until:%s" % _digest(token)


def _mail_key(token):
    """Where a mailed link's record is kept, by a digest of its token, so the cache holds no usable link."""
    return "social:sso-link-mail:%s" % _digest(token)


def _digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _wrong_keys(token, user_id):
    """The counts of wrong answers on a pending link and, when there is an account, on that account."""
    keys = [("social:sso-link-wrong:%s" % _digest(token), PENDING_LONGEST, WRONG_PER_LINK)]
    if user_id is not None:
        keys.append(("social:sso-link-wrong-account:%s" % user_id, WRONG_ACCOUNT_WINDOW, WRONG_PER_ACCOUNT))
    return keys


def _mail_keys(token, user_id):
    """The counts of links mailed for a pending link and for an account."""
    return [
        ("social:sso-link-mails:%s" % _digest(token), PENDING_LONGEST, MAILS_PER_LINK),
        ("social:sso-link-mails-account:%s" % user_id, MAILS_ACCOUNT_WINDOW, MAILS_PER_ACCOUNT),
    ]


def _count(keys):
    for key, window, _ in keys:
        if cache.add(key, 1, window):
            continue
        try:
            cache.incr(key)
        except ValueError:
            # sso_signin.py: the window ended between add and incr.
            cache.add(key, 1, window)


def _reached(keys):
    return any((cache.get(key) or 0) >= limit for key, _, limit in keys)


def _count_wrong(token, user_id):
    _count(_wrong_keys(token, user_id))


def _too_many_wrong(token, user_id):
    return _reached(_wrong_keys(token, user_id))


def _count_mail(token, user_id):
    _count(_mail_keys(token, user_id))


def _too_many_mails(token, user_id):
    return _reached(_mail_keys(token, user_id))


def _safe_next(request, value):
    """Where a sign in goes once it is done: next when it is a path on this site, else the reader."""
    value = (value or "").strip()
    if (
        value.startswith("/")
        and len(value) <= MAX_NEXT_LENGTH
        and url_has_allowed_host_and_scheme(
            value, allowed_hosts={request.get_host()}, require_https=request.is_secure()
        )
    ):
        return value
    return reverse("index")


def _available(connection):
    """Whether teammates can sign in through the connection now: a team that may use single sign-on, a provider
    saved, and for OpenID Connect its client secret one this server can open."""
    if not is_enterprise(connection.team) or not _ready(connection):
        return False
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return True
    return channel_secrets.open_sealed(connection.oidc_client_secret) is not None


def _sign_in_message(reason, team=None, user=None, signed_in=False):
    """The sentence a teammate signing in reads for reason, with the team, its owner and the team user is on named;
    SIGNED_IN_MESSAGES's when they are signed in and it has one."""
    message = SIGNED_IN_MESSAGES.get(reason) if signed_in else None
    if message is None:
        message = SIGN_IN_MESSAGES.get(reason)
    if message is None and reason in sso_connection.TEST_MESSAGES:
        message = SIGN_IN_MESSAGES["check_failed"]
    if message is None:
        message = (
            PAGE_MESSAGES.get(reason)
            or FAILURE_MESSAGES.get(reason)
            or SIGN_IN_MESSAGES[sso_people.TRY_AGAIN]
        )
    other = TeamMember.active_membership(user) if user is not None and user.is_authenticated else None
    owner = team.owner.username if team is not None and team.owner_id else ""
    values = {
        "team": team.name if team is not None else "",
        "owner": owner or (team.name if team is not None else ""),
        "other_team": other.team.name if other is not None else "",
    }
    return str(message) % values


def _signed_in_person(connection, context):
    """(who the provider says signed in, None) or (None, reason): for SAML, what the ACS (saml_acs) found when it
    checked the response; for OpenID Connect, the provider's refusal, then the code exchanged for an id token and that
    token's checks (apps/team/sso_oidc.py)."""
    if context.get("protocol") == TeamSSOConnection.PROTOCOL_SAML:
        if context.get("person"):
            return context["person"], None
        return None, context.get("reason") or sso_saml.BAD_SIGNATURE
    if context.get("provider_refused") or not context.get("code"):
        return None, "provider_refused"
    client_secret = channel_secrets.open_sealed(connection.oidc_client_secret)
    if client_secret is None:
        return None, "secrets_unavailable"
    discovery = connection.oidc_discovery
    token, reason = sso_oidc.exchange_code(
        discovery,
        connection.oidc_client_id,
        client_secret,
        context["code"],
        sso_connection.callback_url(),
        context["code_verifier"],
    )
    if reason:
        return None, reason
    return sso_oidc.check_id_token(
        connection.pk, discovery, connection.oidc_client_id, token, context["nonce"]
    )


def _owner_refusal(request, connection):
    """None for the signed in owner of the connection's team, while the team may use single sign-on, else the reason:
    not_found for no seat on the team, enterprise_only, then not_allowed for anyone but its owner."""
    seat = TeamMember.objects.filter(
        team_id=connection.team_id, user=request.user, status=TeamMember.STATUS_ACTIVE
    ).first()
    if seat is None:
        return "not_found"
    if enterprise_refusal(connection.team):
        return ENTERPRISE_ONLY
    if seat.role != TeamMember.ROLE_OWNER:
        return "not_allowed"
    return None


def _ready(connection):
    """Whether the connection has everything a sign in through its protocol needs saved."""
    if connection.protocol == TeamSSOConnection.PROTOCOL_SAML:
        return bool(connection.idp_entity_id and connection.idp_sso_url and connection.idp_certificates)
    return bool(
        connection.protocol == TeamSSOConnection.PROTOCOL_OIDC
        and connection.oidc_issuer
        and connection.oidc_client_id
        and connection.oidc_client_secret
        and connection.oidc_discovery
    )


def _same_provider(connection, context):
    """Whether the connection's provider is still the one a sign in, a test or its "Use this sign in for my account"
    started with: for SAML its entity ID, for OpenID Connect its issuer and client id."""
    if context.get("protocol") == TeamSSOConnection.PROTOCOL_SAML:
        return (
            connection.protocol == TeamSSOConnection.PROTOCOL_SAML
            and connection.idp_entity_id == context.get("issuer")
        )
    return connection.oidc_issuer == context["issuer"] and connection.oidc_client_id == context["client_id"]


def _challenge_of(verifier):
    return hashlib.sha256(verifier.encode("utf-8")).hexdigest()


def _refusal(request, reason, connection=None, purpose=None, team=None, app=APP_FROM_SESSION, closed=None):
    """The page for a refused step, in the words of its purpose: a sign in's (sso_signin.html) or a test's
    (sso_result.html). When the step's own record is gone, the purpose this browser started last chooses the words.
    A refused app sign in also offers the way back to the app, through this server (_way_out, app_return), to a landing
    that carries only the reason word: expired for a step that expired or was used, else refused. Whose sign in it is
    comes from app, the step's own record's (None for a browser's), or, for a step with no record to read (app not
    given), the app whose sign in is under way in this browser (_session_app). closed is the lock of a closed account
    (apps/team/sso_people.py Outcome.closed), whose sentence names the team that closed it.
    """
    if purpose not in PURPOSES:
        purpose = request.session.get(PURPOSE_SESSION_KEY)
    status = REFUSAL_STATUS.get(reason, 400)
    if purpose == PURPOSE_SIGNIN:
        closed_sites_key = None
        if closed is not None:
            message = sso_accounts.closed_message(closed)
            # sso_signin.py: its person just proved it at the provider, so the page offers "Email me my sites",
            # its key bound to this browser (apps/team/sso_recovery.py).
            closed_sites_key = sso_recovery.closed_sites_key(request, closed.user_id)
        else:
            message = _sign_in_message(reason, team)
        if app is APP_FROM_SESSION:
            app = _session_app(request)
        app_landing = _way_out(
            app,
            reason=LANDING_EXPIRED if reason in EXPIRED_REASONS else LANDING_REFUSED,
        )
        return _render(
            request,
            "team/sso_signin.html",
            status=status,
            reason=reason,
            message=message,
            app_landing=app_landing,
            closed_sites_key=closed_sites_key,
        )
    if reason == ENTERPRISE_ONLY:
        message = enterprise_refusal(connection.team)["message"]
    elif reason in PAGE_MESSAGES:
        message = PAGE_MESSAGES[reason]
    elif reason in sso_connection.TEST_MESSAGES:
        message = sso_connection.TEST_MESSAGES[reason]
    else:
        message = FAILURE_MESSAGES.get(reason) or PAGE_MESSAGES[sso_people.TRY_AGAIN]
    return _page(request, status=status, reason=reason, message=str(message))


def _page(request, status=200, **context):
    return _render(request, "team/sso_result.html", status=status, **context)


def _render(request, template, status=200, **context):
    response = render(request, template, context, status=status)
    # sso_signin.py: a page carrying "Email me my sites" (templates/team/sso_closed_sites_button.html) is served
    # same-origin, which tells no other site its address and still lets the button's POST carry this site's Origin,
    # which apps/team/sso_views.py closed_sites reads; under no-referrer a browser posts a form's Origin as null. Every
    # other page here is served no-referrer.
    response["Referrer-Policy"] = "same-origin" if context.get("closed_sites_key") else "no-referrer"
    return response
