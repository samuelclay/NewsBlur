"""Single sign-on for the iOS and Android apps, beside apps/api/social_auth.py's Apple and Google and built the same way,
with its remember, consume, APP_SCHEMES, AppRedirect, rate limit and same origin check:

1. start (POST /api/sso/start, signed out): the app sends the work email, its platform and the hex SHA-256 challenge of
   a verifier it keeps in memory. The team is found as /sso finds it (apps/team/sso_find.py connection_for), and the
   answer is the address to open in the system browser: the team's sign in (apps/team/sso_signin.py start) with a
   token that keeps the platform, the challenge and the email as the provider's login hint, taken once.
2. Everything then happens in that browser, on the same pages a browser sign in uses: the provider, proving an account,
   the join step. Where a browser sign in would sign the browser in, an app's lands instead on the scheme of the
   platform kept at the start, <scheme>://sso?handoff=<handoff> (apps/team/sso_signin.py _hand_to_app), and the
   browser stays as it was; or on <scheme>://sso?reason=<word> from a button on a page that ended it.
3. complete (POST /api/sso/complete): the handoff is taken once, whatever comes next, so a wrong verifier ends the sign
   in rather than letting guesses go on (as social_auth's ticket is taken before its verifier is checked). Then the
   verifier's hex SHA-256 must equal the challenge kept at the start, within ten minutes of the landing, and the
   account must still be allowed in (apps/team/sso_people.py finish_refusal); then the app's session is signed in.

Nothing here gives, offers or decides a seat: a sign in ends through the same apps/team/sso_people.py outcomes a
browser's does. No log line carries an email, a verifier, a handoff or an address."""

import hashlib
import secrets
import time
from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.http import JsonResponse
from django.urls import reverse
from django.utils.translation import gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from apps.api import social_auth
from apps.profile.session_index import sign_in
from apps.team import (
    sso_accounts,
    sso_find,
    sso_people,
    sso_policy,
    sso_recovery,
    sso_signin,
)
from utils import log as logging

CHALLENGE_LENGTH = 64
HEX_DIGITS = frozenset("0123456789abcdef")

# sso.py: what the apps show when a step refuses, besides sso_find's no_team and bad_email.
MESSAGES = {
    "rate_limited": sso_signin.PAGE_MESSAGES["rate_limited"],
    "bad_platform": gettext_lazy("Single sign-on can't start from this app."),
    "bad_challenge": gettext_lazy("Single sign-on couldn't start. Try again."),
    "expired": sso_signin.SIGN_IN_MESSAGES["sign_in_expired"],
    "bad_verifier": gettext_lazy("This sign in couldn't be finished in this app. Try signing in again."),
    "not_allowed": gettext_lazy(
        "Single sign-on can't sign you in to this account now. Ask your team's owner."
    ),
    "wrong_origin": gettext_lazy("Sign in from the NewsBlur app."),
}
STATUS = {
    "rate_limited": 429,
    "not_allowed": 403,
    "wrong_origin": 403,
    sso_policy.SSO_REQUIRED: 403,
    sso_accounts.ACCOUNT_CLOSED: 403,
}


@never_cache
@require_POST
def start(request):
    """sso.py: /api/sso/start with email, platform and challenge: {"code": 1, "url"} to open in the system browser, or
    a refusal: rate_limited, bad_platform, bad_challenge, bad_email or no_team (the one answer /sso gives)."""
    if social_auth.rate_limited(request):
        return _refused("rate_limited")
    platform = request.POST.get("platform", "")
    if platform not in social_auth.APP_SCHEMES:
        return _refused("bad_platform")
    challenge = request.POST.get("challenge", "")
    if len(challenge) != CHALLENGE_LENGTH or not set(challenge) <= HEX_DIGITS:
        return _refused("bad_challenge")
    email = request.POST.get("email", "")
    connection, domain, reason = sso_find.connection_for(email)
    if reason:
        return _refused(reason, domain=domain)
    token = social_auth.remember(
        sso_signin.APP_START_KIND,
        {
            "platform": platform,
            "challenge": challenge,
            "public_id": connection.public_id,
            "login_hint": sso_signin.clean_hint(email),
        },
    )
    path = reverse("sso-start", kwargs={"public_id": connection.public_id}) + "?" + urlencode({"app": token})
    return JsonResponse({"code": 1, "url": "https://%s%s" % (Site.objects.get_current().domain, path)})


@never_cache
@require_POST
def complete(request):
    """sso.py: /api/sso/complete with handoff and verifier: {"code": 1, "username", "created"}, the app's session now
    signed in as the account its sign in named, or a refusal: expired, bad_verifier, not_allowed, rate_limited (and
    wrong_origin for a browser page posting from another site)."""
    if not social_auth.is_same_origin_completion(request):
        return _refused("wrong_origin")
    if social_auth.rate_limited(request):
        return _refused("rate_limited")
    handoff = social_auth.consume(sso_signin.HANDOFF_KIND, request.POST.get("handoff", ""))
    if not handoff or time.time() - handoff.get("made", 0) > social_auth.TTL:
        return _refused("expired")
    verifier = request.POST.get("verifier", "")
    if not verifier or not secrets.compare_digest(
        handoff["challenge"], hashlib.sha256(verifier.encode("utf-8")).hexdigest()
    ):
        return _refused("bad_verifier")
    reason = sso_people.finish_refusal(
        handoff["team_id"], handoff["issuer"], handoff["subject"], handoff["user_id"]
    )
    if reason:
        logging.user(
            request,
            "~FRSingle sign-on for team %s: an app's handoff refused, %s" % (handoff["team_id"], reason),
        )
        # sso.py: an account a team's single sign-on closed is told so, since its person just proved it at the
        # provider (apps/team/sso_accounts.py); every other refusal reads as before.
        closed_user = User.objects.filter(pk=handoff["user_id"]).first()
        closed = (
            sso_accounts.closed_message_for(closed_user) if reason == sso_accounts.ACCOUNT_CLOSED else None
        )
        if closed is not None:
            # sso.py: with the way to ask for its sites, which the app that proved it holds
            # (apps/team/sso_recovery.py closed_sites_key).
            key = sso_recovery.closed_sites_key(request, closed_user.pk, bound=False)
            return _refused(sso_accounts.ACCOUNT_CLOSED, message=closed, closed_sites_key=key)
        return _refused("not_allowed")
    user = User.objects.get(pk=handoff["user_id"])
    # sso.py: an account whose own team requires single sign-on signs in only through that team's provider
    # (apps/team/sso_policy.py), whatever changed since the landing.
    refusal = sso_policy.sign_in_refusal(user, sso_signin.SIGN_IN_METHOD, team_id=handoff["team_id"])
    if refusal is not None:
        return _refused(
            sso_policy.SSO_REQUIRED,
            message=sso_signin.SIGN_IN_MESSAGES[sso_policy.SSO_REQUIRED] % {"team": refusal.team.name},
        )
    sign_in(request, user, sso_signin.SIGN_IN_METHOD, team_id=handoff["team_id"])
    logging.user(request, "~FCSingle sign-on for team %s: an app finished its sign in" % handoff["team_id"])
    return JsonResponse({"code": 1, "username": user.username, "created": bool(handoff.get("created"))})


def _refused(reason, domain=None, message=None, **extra):
    if message is not None:
        message = str(message)
    elif reason in sso_find.FIND_MESSAGES and reason != "rate_limited":
        message = sso_find.find_message(reason, domain)
    else:
        message = str(MESSAGES[reason])
    answer = {"code": -1, "reason": reason, "message": message}
    answer.update(extra)
    return JsonResponse(answer, status=STATUS.get(reason, 400))
