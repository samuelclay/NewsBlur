"""Finding the team a person signs in with by their work email: the page /sso (newsblur_web/urls.py), its POST
/sso/find (apps/team/sso_urls.py), and the apps' POST /api/sso/start (apps/api/sso.py), which all ask connection_for.

The email's domain, cleaned as apps/team/sso_domains.py cleans one, is looked up among the domains that count for
single sign-on now (sso_domains.counting_domains), on a team that may use single sign-on (apps/team/sso_policy.py
is_enterprise) with its provider saved. Found, the browser goes to that team's sign in (apps/team/sso_signin.py start)
with nothing but the token of a record kept once, for ten minutes (apps/team/sso_signin.py FIND_KIND), which holds the
email as the provider's login hint and next when it is a page of this site: the work email is kept out of this site's
own addresses, and reaches only the provider's. Not found, the answer is one
sentence, the same in every way whatever the reason (a domain nobody added, one added and not verified, one verified
by a Premium Team, by a team whose plan ended, or by a team with no provider saved): the same status, no redirect, one
query in every case, and it names only the domain the person typed."""

import time
from urllib.parse import urlencode

from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.translation import gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from apps.api import social_auth
from apps.team import sso_domains, sso_people, sso_signin
from apps.team.models import TeamSSOConnection
from apps.team.sso_policy import is_enterprise

NO_TEAM = "no_team"
BAD_EMAIL = "bad_email"

# sso_find.py: what the page, and the apps (apps/api/sso.py), say when no team is found. %(domain)s is the domain the
# person typed, as they typed it.
FIND_MESSAGES = {
    NO_TEAM: gettext_lazy(
        "No team signs in with single sign-on at %(domain)s. Sign in with your password, or with Apple or Google, "
        "instead."
    ),
    BAD_EMAIL: gettext_lazy("That isn't an email address. Type the email you use at work."),
    "rate_limited": sso_signin.PAGE_MESSAGES["rate_limited"],
}
FIND_STATUS = {BAD_EMAIL: 400, "rate_limited": 429}


@never_cache
@require_GET
def find_page(request):
    """sso_find.py: /sso, the page that asks for a work email, with Continue posting to find. It keeps next only when
    it is a page of this site."""
    return _find_page(request, _kept_next(request, request.GET.get("next")))


@never_cache
@require_POST
def find(request):
    """sso_find.py: /sso/find, the work email posted from /sso. Found, the browser goes on to that team's sign in,
    the email and next kept for it under a token; else the page again, with the one sentence for no team or the one for
    an email that isn't one."""
    next_url = _kept_next(request, request.POST.get("next"))
    if social_auth.rate_limited(request):
        return _find_page(request, next_url, reason="rate_limited")
    email = request.POST.get("email", "")
    connection, domain, reason = connection_for(email)
    if reason:
        return _find_page(request, next_url, reason=reason, domain=domain)
    found = social_auth.remember(
        sso_signin.FIND_KIND,
        {
            "public_id": connection.public_id,
            "login_hint": sso_signin.clean_hint(email),
            "next": next_url,
            "made": time.time(),
        },
    )
    query = {"purpose": sso_signin.PURPOSE_SIGNIN, "find": found}
    address = reverse("sso-start", kwargs={"public_id": connection.public_id}) + "?" + urlencode(query)
    response = HttpResponseRedirect(address)
    response["Referrer-Policy"] = "no-referrer"
    return response


def connection_for(email):
    """(connection, domain, None) for the connection of the team that signs in at email's domain; (None, domain,
    no_team) when none does, for whatever reason; (None, None, bad_email) for something that isn't an email address.
    domain is the part after the @ as the person typed it, spaces around the email aside: the only thing an answer
    may name. One query, whichever the answer, once the email is one."""
    text = (email or "").strip()
    local, at, host = text.rpartition("@")
    if (
        not at
        or not local
        or len(text) > sso_people.MAX_EMAIL_LENGTH
        or any(character.isspace() for character in text)
    ):
        return None, None, BAD_EMAIL
    domain = sso_domains.encoded_domain(host)
    if domain is None:
        return None, None, BAD_EMAIL
    connection = (
        TeamSSOConnection.objects.select_related("team")
        .filter(team_id__in=sso_domains.counting_domains().filter(domain=domain).values("team_id"))
        .first()
    )
    if connection is None or not is_enterprise(connection.team) or not sso_signin._ready(connection):
        return None, host, NO_TEAM
    return connection, host, None


def find_message(reason, domain=None):
    """The sentence for a reason connection_for answered, or for rate_limited, naming domain where it says one."""
    return str(FIND_MESSAGES[reason]) % {"domain": domain or ""}


def _find_page(request, next_url, reason=None, domain=None):
    return sso_signin._render(
        request,
        "team/sso_find.html",
        status=FIND_STATUS.get(reason, 200),
        reason=reason,
        message=find_message(reason, domain) if reason else None,
        next_url=next_url,
    )


def _kept_next(request, value):
    """value when it is a page of this site (apps/team/sso_signin.py _safe_next), else None."""
    value = (value or "").strip()
    if value and sso_signin._safe_next(request, value) == value:
        return value
    return None
