"""Signing in through a team's identity provider, at /sso/ (apps/team/sso_urls.py). So far the one purpose is test: the
team's owner, signed in, opens /sso/start/<public_id>?purpose=test from the Security tab in a new window, signs in at
their provider, and sees what NewsBlur received. A test signs nobody in, makes no account, links nothing and gives no
seat: it only records its outcome on the connection (apps/team/sso_connection.py record_test).

The flow is OpenID Connect's authorization code flow with PKCE (apps/team/sso_oidc.py), carried as
apps/profile/web_social_auth.py carries Apple and Google: start keeps the state (with the nonce, the PKCE verifier and
the challenge of a verifier kept in the browser's session) for ten minutes, one use, through apps/api/social_auth.py
remember and consume; the provider's callback takes the state once and answers 303 to finish, a same site GET that
has the session; finish checks the browser's verifier and that the same owner is still signed in before the code is
exchanged and the id token checked. Every step is rate limited as social_auth is, and every refusal shows its
sentence with its reason word."""

import hashlib
import secrets
from urllib.parse import urlencode

from django.http import HttpResponseRedirect
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from apps.api import social_auth
from apps.team import channel_secrets, sso_connection, sso_oidc
from apps.team.models import TeamMember, TeamSSOConnection
from apps.team.sso_policy import ENTERPRISE_ONLY, enterprise_refusal
from apps.team.views import FAILURE_MESSAGES
from utils import log as logging

PURPOSE_TEST = "test"
VERIFIER_SESSION_KEY = "sso_verifier"
STATE_KIND = "sso-state"
RETURN_KIND = "sso-return"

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
}

REFUSAL_STATUS = {
    "rate_limited": 429,
    "signed_out": 401,
    "connection_not_found": 404,
    "not_found": 404,
    "not_allowed": 403,
    ENTERPRISE_ONLY: 403,
    "account_changed": 403,
}


@never_cache
@require_GET
def start(request, public_id):
    """sso_signin.py: /sso/start/<public_id>?purpose=test, for the signed in owner of that team: keep the state and
    send the browser to the provider."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited")
    if request.GET.get("purpose") != PURPOSE_TEST:
        return _refusal(request, "unknown_purpose")
    if not social_auth.has_account_session(request):
        return _refusal(request, "signed_out")
    connection = TeamSSOConnection.objects.select_related("team").filter(public_id=public_id).first()
    if connection is None:
        return _refusal(request, "connection_not_found")
    reason = _owner_refusal(request, connection)
    if reason:
        return _refusal(request, reason, connection=connection)
    if not _ready(connection):
        return _refusal(request, "not_set_up")
    if channel_secrets.open_sealed(connection.oidc_client_secret) is None:
        return _refusal(request, "secrets_unavailable")
    verifier = secrets.token_urlsafe(32)
    request.session[VERIFIER_SESSION_KEY] = verifier
    code_verifier, code_challenge = sso_oidc.pkce_pair()
    nonce = secrets.token_urlsafe(32)
    state = social_auth.remember(
        STATE_KIND,
        {
            "protocol": TeamSSOConnection.PROTOCOL_OIDC,
            "purpose": PURPOSE_TEST,
            "connection_id": connection.pk,
            "public_id": connection.public_id,
            "team_id": connection.team_id,
            "issuer": connection.oidc_issuer,
            "client_id": connection.oidc_client_id,
            "user_id": request.user.pk,
            "session_key": request.session.session_key,
            "nonce": nonce,
            "code_verifier": code_verifier,
            "challenge": _challenge_of(verifier),
        },
    )
    address = sso_oidc.authorize_address(
        connection.oidc_discovery,
        connection.oidc_client_id,
        sso_connection.callback_url(),
        state,
        nonce,
        code_challenge,
    )
    response = HttpResponseRedirect(address)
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
    if context.get("purpose") != PURPOSE_TEST:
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
    the connection. Nobody is signed in and the session's account never changes."""
    if social_auth.rate_limited(request):
        return _refusal(request, "rate_limited")
    context = social_auth.consume(RETURN_KIND, request.GET.get("result", ""))
    verifier = request.session.get(VERIFIER_SESSION_KEY, "")
    if (
        not context
        or not verifier
        or not secrets.compare_digest(context.get("challenge", ""), _challenge_of(verifier))
    ):
        return _refusal(request, "other_browser")
    request.session.pop(VERIFIER_SESSION_KEY, None)
    if context.get("purpose") != PURPOSE_TEST:
        return _refusal(request, "unknown_purpose")
    if not social_auth.matches_account_session(request, context):
        return _refusal(request, "account_changed")
    connection = (
        TeamSSOConnection.objects.select_related("team")
        .filter(pk=context["connection_id"], public_id=context["public_id"])
        .first()
    )
    if connection is None:
        return _refusal(request, "connection_not_found")
    reason = _owner_refusal(request, connection)
    if reason:
        return _refusal(request, reason, connection=connection)
    if (
        not _ready(connection)
        or connection.oidc_issuer != context["issuer"]
        or connection.oidc_client_id != context["client_id"]
    ):
        return _refusal(request, "provider_changed")
    person, reason = _signed_in_person(connection, context)
    sso_connection.record_test(
        connection.pk,
        context["issuer"],
        context["client_id"],
        request.user,
        person and person["email"],
        reason,
    )
    logging.user(
        request, "~FCSingle sign-on test for team %s: %s" % (connection.team_id, reason or "it worked")
    )
    if reason:
        return _page(request, reason=reason, message=sso_connection.test_message(reason), tried=True)
    return _page(
        request,
        worked=True,
        tried=True,
        subject=person["subject"],
        email=person["email"],
        name=person["name"],
    )


def _signed_in_person(connection, context):
    """(who the provider says signed in, None) or (None, reason): the provider's refusal, then the code exchanged for
    an id token and that token's checks (apps/team/sso_oidc.py)."""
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
    return bool(
        connection.protocol == TeamSSOConnection.PROTOCOL_OIDC
        and connection.oidc_issuer
        and connection.oidc_client_id
        and connection.oidc_client_secret
        and connection.oidc_discovery
    )


def _challenge_of(verifier):
    return hashlib.sha256(verifier.encode("utf-8")).hexdigest()


def _refusal(request, reason, connection=None):
    if reason == ENTERPRISE_ONLY:
        message = enterprise_refusal(connection.team)["message"]
    elif reason in PAGE_MESSAGES:
        message = PAGE_MESSAGES[reason]
    elif reason in sso_connection.TEST_MESSAGES:
        message = sso_connection.TEST_MESSAGES[reason]
    else:
        message = FAILURE_MESSAGES[reason]
    return _page(request, status=REFUSAL_STATUS.get(reason, 400), reason=reason, message=str(message))


def _page(request, status=200, **context):
    response = render(request, "team/sso_result.html", context, status=status)
    response["Referrer-Policy"] = "no-referrer"
    return response
