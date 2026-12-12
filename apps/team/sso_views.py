"""Single sign-on for a team as its Security tab reads and changes it, /team/sso (apps/team/sso_domains.py for its
domains; the client contract lists every answer). Every endpoint asks apps/team/sso_policy.py enterprise_refusal
first: a change on a team that is not an active Premium Team Enterprise team is refused with enterprise_only, and the
read answers that refusal as enterprise_refusal, so the tab can show why it is off. The owner changes, the owner and
managers read, and a member and anyone off the team do neither.

The refusals come in the order the checks run: not_found (no seat on the team), enterprise_only, not_allowed, then what
was sent (invalid_domain, domain_has_at, domain_has_path, public_domain, newsblur_domain), then under the team row
lock not_found, enterprise_only and not_allowed again, then domain_not_found, domain_listed, too_many_domains,
verify_too_soon, record_not_found, record_mismatch and domain_taken.

The team's identity provider (apps/team/sso_connection.py) is chosen, saved and removed the same way, its refusals
after not_found, enterprise_only and not_allowed being what was sent (invalid_protocol, invalid_issuer,
client_id_missing, invalid_client_id, invalid_client_secret, client_secret_missing, secrets_unavailable; for SAML
invalid_subject_source, saml_details_missing, invalid_metadata_url and what apps/team/sso_saml.py finds in the metadata
or the details typed by hand), what its discovery document or its metadata address says, then under the team row lock
the first three again, provider_saved for choosing the other protocol while a provider is saved, and no_provider.
Joining at first sign in is turned on and off the same way
(apps/team/sso_connection.py set_joining), refused with invalid_joining, then no_connection under the lock. So is
Require single sign-on (apps/team/sso_require.py set_required), refused with invalid_require, then under the lock with
the first of no_verified_domain, provider_not_saved, not_tested, test_email_not_counted and connection_failing; while
it is on, removing the provider is refused with require_sso_is_on and the last verified domain with
require_sso_last_domain. How long teammates stay signed in (apps/team/sso_sessions.py set_session_days) is refused
with invalid_session_days, then under the lock no_connection. SCIM's token (apps/team/scim.py) is made by the owner the
same way, refused under the lock with provider_not_saved before the provider is saved, answered once, and turned off;
its state is read by the owner alone."""

from django.http import JsonResponse
from django.shortcuts import render
from django.utils.translation import gettext_lazy
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from apps.api import social_auth
from apps.notifications.checkups import DATE_FORMAT
from apps.team import (
    scim,
    sso_connection,
    sso_domains,
    sso_recovery,
    sso_require,
    sso_saml,
    sso_sessions,
)
from apps.team.models import Team, TeamDomain, TeamMember
from apps.team.sso_policy import (
    ENTERPRISE_ONLY,
    NOT_ENTERPRISE_MESSAGE,
    enterprise_refusal,
)
from apps.team.views import FAILURE_MESSAGES
from utils import json_functions as json
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import required_params

# sso_views.py: what the owner changing the team's domains is told, besides not_found and not_allowed
# (apps/team/views.py FAILURE_MESSAGES) and enterprise_only (apps/team/sso_policy.py). %(domain)s is the name as a
# person reads it.
SSO_FAILURE_MESSAGES = {
    "invalid_domain": gettext_lazy("That isn't a domain name."),
    "domain_has_at": gettext_lazy("That's an email address. Type just its domain, %(domain)s."),
    "domain_has_path": gettext_lazy("That's a web address. Type just its domain, %(domain)s."),
    "public_domain": gettext_lazy("%(domain)s is a public email provider, so it can't belong to a team."),
    "newsblur_domain": gettext_lazy("%(domain)s belongs to NewsBlur, so it can't belong to a team."),
    "domain_listed": gettext_lazy("%(domain)s is already on your list."),
    "too_many_domains": gettext_lazy("A team can add up to %(limit)s domains. Remove one to add another."),
    "domain_not_found": gettext_lazy("That domain wasn't found."),
    "verify_too_soon": gettext_lazy("Wait a few seconds before checking again."),
    "record_not_found": gettext_lazy(
        "We didn't find the record yet. Check its name and value, then try again in a few minutes."
    ),
    "record_mismatch": gettext_lazy("The record's value doesn't match. Copy it again from here."),
    "domain_taken": gettext_lazy("Another team has verified %(domain)s."),
    # sso_views.py: choosing, saving and removing the team's identity provider (apps/team/sso_connection.py).
    # %(issuer)s is the issuer the provider's own settings name.
    "invalid_protocol": gettext_lazy("Choose SAML 2.0 or OpenID Connect."),
    sso_connection.PROVIDER_SAVED: gettext_lazy(
        "Remove your provider before choosing another protocol, or save the other protocol's provider to replace it."
    ),
    # sso_views.py: saving a SAML provider (apps/team/sso_saml.py). %(date)s is the day a certificate ended and
    # %(certificate_limit)s how many signing certificates a provider may list.
    sso_saml.SAML_DETAILS_MISSING: gettext_lazy(
        "Give your provider's metadata URL, its metadata file, or its entity ID, sign in URL and signing certificate."
    ),
    sso_saml.METADATA_TOO_LARGE: gettext_lazy("That metadata is larger than 1 MB."),
    sso_saml.METADATA_INVALID: gettext_lazy(
        "We couldn't read that metadata. Check that it's the provider's SAML metadata XML."
    ),
    sso_saml.NO_IDENTITY_PROVIDER: gettext_lazy(
        "That metadata doesn't describe a SAML identity provider. Check that it's your provider's metadata, not "
        "NewsBlur's."
    ),
    sso_saml.SEVERAL_IDENTITY_PROVIDERS: gettext_lazy(
        "That metadata describes more than one identity provider. Use the metadata of the app you made for NewsBlur."
    ),
    sso_saml.NO_SIGN_IN_ADDRESS: gettext_lazy("That metadata has no sign in URL NewsBlur can use."),
    sso_saml.SIGN_IN_NOT_HTTPS: gettext_lazy("The sign in URL must start with https://."),
    sso_saml.NO_SIGNING_CERTIFICATE: gettext_lazy("That metadata has no signing certificate."),
    sso_saml.CERTIFICATE_MISSING: gettext_lazy("Paste your provider's signing certificate."),
    sso_saml.CERTIFICATE_INVALID: gettext_lazy(
        "That signing certificate can't be read. Copy it again from your provider."
    ),
    sso_saml.CERTIFICATE_EXPIRED: gettext_lazy("That certificate expired on %(date)s."),
    sso_saml.TOO_MANY_CERTIFICATES: gettext_lazy(
        "That metadata lists more than %(certificate_limit)s signing certificates."
    ),
    sso_saml.ENTITY_ID_MISSING: gettext_lazy("Type your provider's entity ID."),
    sso_saml.INVALID_ENTITY_ID: gettext_lazy("That entity ID is too long or has spaces in it."),
    sso_saml.SIGN_IN_URL_MISSING: gettext_lazy("Type your provider's sign in URL."),
    sso_saml.INVALID_METADATA_URL: gettext_lazy("That isn't a metadata URL. It starts with https://."),
    sso_saml.INVALID_SUBJECT_SOURCE: gettext_lazy(
        "Type the name of the attribute that says who each person is."
    ),
    "invalid_issuer": gettext_lazy(
        "That isn't an issuer URL. It starts with https://, like https://acme.okta.com."
    ),
    "client_id_missing": gettext_lazy("Type the client ID your provider gave you."),
    "invalid_client_id": gettext_lazy("That client ID is too long."),
    "client_secret_missing": gettext_lazy("Type the client secret your provider gave you."),
    "invalid_client_secret": gettext_lazy("That client secret is too long."),
    "secrets_unavailable": gettext_lazy("Client secrets can't be saved yet. Try again later."),
    "unreachable": gettext_lazy("We couldn't reach that address."),
    "not_public": gettext_lazy("That address isn't public, so NewsBlur can't use it."),
    "discovery_invalid": gettext_lazy("We couldn't find OpenID Connect settings at that issuer."),
    "issuer_mismatch": gettext_lazy("The issuer in its settings is %(issuer)s, not the one you typed."),
    "endpoint_not_https": gettext_lazy(
        "Its settings name an address that doesn't use https, so NewsBlur can't use it."
    ),
    "endpoint_not_public": gettext_lazy(
        "Its settings name an address that isn't public, so NewsBlur can't use it."
    ),
    "endpoint_unreachable": gettext_lazy("Its settings name an address we couldn't reach."),
    "auth_method_unsupported": gettext_lazy(
        "That provider doesn't take a client secret for this app. Set the app up there to use one."
    ),
    "algorithm_unsupported": gettext_lazy("That provider signs its tokens in a way NewsBlur doesn't accept."),
    "no_provider": gettext_lazy("There's no provider to remove."),
    # sso_views.py: turning joining at first sign in on or off (apps/team/sso_connection.py set_joining).
    "invalid_joining": gettext_lazy("Choose whether people join at first sign in."),
    "no_connection": gettext_lazy("Choose your provider before changing who joins."),
    # sso_views.py: Require single sign-on (apps/team/sso_require.py): why it can't be turned on yet, and what can't be
    # removed while it is on.
    **sso_require.REASON_MESSAGES,
}

# sso_views.py: how join_on_sign_in is sent.
JOINING_VALUES = {"true": True, "1": True, "on": True, "false": False, "0": False, "off": False}
# sso_views.py: the sentences for an address pasted in that names no domain a team could add.
NO_DOMAIN_MESSAGES = {
    "domain_has_at": gettext_lazy("That's an email address. Type just the part after the @, like acme.com."),
    "domain_has_path": gettext_lazy("That's a web address. Type just its domain, like acme.com."),
}


def _failure(reason, team_id=None, domain=None, **extra):
    """The answer to a refusal: enterprise_only as apps/team/sso_policy.py words it for the team, the others with the
    domain they name, as a person reads it."""
    if reason == ENTERPRISE_ONLY:
        team = Team.objects.filter(pk=team_id).first()
        refusal = team and enterprise_refusal(team)
        return refusal or {"code": -1, "reason": reason, "message": str(NOT_ENTERPRISE_MESSAGE)}
    if reason in NO_DOMAIN_MESSAGES and not domain:
        message = NO_DOMAIN_MESSAGES[reason]
    else:
        message = SSO_FAILURE_MESSAGES.get(reason) or FAILURE_MESSAGES[reason]
    values = {
        "domain": sso_domains.display_name(domain or ""),
        "limit": TeamDomain.DOMAINS_PER_TEAM,
        "issuer": extra.get("other_issuer") or "",
        "date": extra.get("expired_date") or "",
        "certificate_limit": sso_saml.MAX_CERTIFICATES,
    }
    response = {"code": -1, "reason": reason, "message": str(message) % values}
    response.update(extra)
    return response


def _seat(request, params, change):
    """(seat, None) of a request about the team team_id, or (None, the refusal): not_found for no seat on it; for a
    change enterprise_only, then not_allowed for anyone but the owner; for a read not_allowed for a member."""
    seat = (
        TeamMember.objects.select_related("team")
        .filter(team_id=params["team_id"], user=get_user(request), status=TeamMember.STATUS_ACTIVE)
        .first()
    )
    if not seat:
        return None, _failure("not_found")
    if change:
        refusal = enterprise_refusal(seat.team)
        if refusal:
            return None, refusal
        if seat.role != TeamMember.ROLE_OWNER:
            return None, _failure("not_allowed")
    elif not seat.is_manager:
        return None, _failure("not_allowed")
    return seat, None


def _sso_response(seat, **extra):
    """The Security tab as the seat reads it: the team's plan gate, whether the reader may change anything, the
    team's domains and its identity provider. Later single sign-on pieces add their groups beside these."""
    team = Team.objects.get(pk=seat.team_id)
    refusal = enterprise_refusal(team)
    response = {
        "code": 1,
        "team_id": team.pk,
        "plan": team.plan,
        "enterprise_refusal": (
            {"reason": refusal["reason"], "message": refusal["message"]} if refusal else None
        ),
        "can_change": refusal is None and seat.role == TeamMember.ROLE_OWNER,
    }
    response.update(sso_domains.domains_listing(team, seat))
    response.update(sso_connection.provider_listing(team, seat))
    response.update(sso_require.require_listing(team, seat))
    response.update(sso_sessions.session_length_listing(team, seat))
    response.update(scim.scim_listing(team, seat))
    response.update(extra)
    return response


@required_params(team_id=int, method="GET")
@ajax_login_required
@json.json_view
def sso(request):
    """sso_views.py: the team's single sign-on as its owner or a manager reads it, on any plan."""
    seat, refusal = _seat(request, request.GET, change=False)
    if refusal:
        return refusal
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def domain_add(request):
    """sso_views.py: add a domain, waiting for its record. The answer carries its domain_id."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    domain, reason = sso_domains.clean_domain(request.POST.get("domain"))
    if reason:
        return _failure(reason, domain=domain)
    domain_id, reason = sso_domains.add_domain(seat, domain)
    if reason:
        return _failure(reason, team_id=seat.team_id, domain=domain)
    return _sso_response(seat, domain_id=domain_id)


@required_params(team_id=int, domain_id=int)
@ajax_login_required
@json.json_view
def domain_verify(request):
    """sso_views.py: look for a domain's record now and verify the domain when it matches. verify_too_soon carries
    retry_date, when the next look may be made."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    reason, row = sso_domains.verify_domain(seat, int(request.POST["domain_id"]))
    if reason == "verify_too_soon":
        retry = row.last_checked_date + sso_domains.VERIFY_EVERY
        return _failure(reason, retry_date=retry.strftime(DATE_FORMAT))
    if reason:
        return _failure(reason, team_id=seat.team_id, domain=row and row.domain)
    return _sso_response(seat)


@required_params(team_id=int, domain_id=int)
@ajax_login_required
@json.json_view
def domain_remove(request):
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    reason = sso_domains.remove_domain(seat, int(request.POST["domain_id"]))
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def provider_choose(request):
    """sso_views.py: choose the protocol of the team's identity provider (saml or oidc), which makes the team's
    connection, so NewsBlur's details for the provider show before anything is saved.
    """
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    reason = sso_connection.choose_protocol(seat, request.POST.get("protocol"))
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def oidc_save(request):
    """sso_views.py: save the team's OpenID Connect provider: issuer, client_id and client_secret, which may be left
    out to keep the one saved. issuer_mismatch carries other_issuer, the issuer the provider's settings name.
    """
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    reason, other_issuer = sso_connection.save_oidc(
        seat, request.POST.get("issuer"), request.POST.get("client_id"), request.POST.get("client_secret")
    )
    if reason == "issuer_mismatch":
        return _failure(reason, team_id=seat.team_id, other_issuer=other_issuer)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def saml_save(request):
    """sso_views.py: save the team's SAML provider from the first of what was sent: its metadata as a file
    (metadata_file) or pasted (metadata_xml), its metadata address (metadata_url), or entity_id, sign_in_url and
    certificate typed by hand; with subject_source, nameid (the default) or attribute:<name>. certificate_expired
    carries expired_date. The answer's provider carries certificate_warning while its certificates end within 30 days.
    """
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    upload = request.FILES.get("metadata_file")
    if upload is not None and upload.size > sso_saml.MAX_DOCUMENT:
        return _failure(sso_saml.METADATA_TOO_LARGE, team_id=seat.team_id)
    reason, extra = sso_connection.save_saml(
        seat,
        metadata_xml=upload.read() if upload is not None else request.POST.get("metadata_xml"),
        metadata_url=request.POST.get("metadata_url"),
        entity_id=request.POST.get("entity_id"),
        sign_in_url=request.POST.get("sign_in_url"),
        certificate=request.POST.get("certificate"),
        subject_source=request.POST.get("subject_source"),
    )
    if reason:
        return _failure(reason, team_id=seat.team_id, **(extra or {}))
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def joining_save(request):
    """sso_views.py: turn joining at first sign in on or off: join_on_sign_in is true or false."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    on = JOINING_VALUES.get((request.POST.get("join_on_sign_in") or "").strip().lower())
    if on is None:
        return _failure("invalid_joining")
    reason = sso_connection.set_joining(seat, on)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def require_save(request):
    """sso_views.py: turn Require single sign-on on or off (apps/team/sso_require.py set_required): on is true or
    false. Turning on is refused with the first reason it can't be yet; once on, the answer's require_sso group says
    how many teammates it covers."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    on = JOINING_VALUES.get((request.POST.get("on") or "").strip().lower())
    if on is None:
        return _failure("invalid_require")
    reason = sso_require.set_required(seat, on)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def session_days_save(request):
    """sso_views.py: set how long teammates stay signed in (apps/team/sso_sessions.py set_session_days): days is empty
    for no limit, or a whole number between the smallest and largest the read gives. Nothing ends now; the sweep ends
    what is older within ten minutes. Refused with invalid_session_days, then under the lock no_connection before a
    protocol is chosen."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    days, reason = sso_sessions.chosen_session_days(request.POST.get("days"))
    if not reason:
        reason = sso_sessions.set_session_days(seat, days)
    if reason in sso_sessions.MESSAGES:
        return sso_sessions.refusal(reason)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@never_cache
@required_params(team_id=int)
@ajax_login_required
@json.json_view
def scim_token(request):
    """sso_views.py: make the team's SCIM token, or a new one, which stops the old one at once (apps/team/scim.py
    make_token). The answer carries scim_token, the token itself, this once: no later answer holds it. Refused with
    the owner refusals, then provider_not_saved before the team's provider is saved."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    token, reason = scim.make_token(seat)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat, scim_token=token)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def scim_off(request):
    """sso_views.py: turn SCIM off (apps/team/scim.py turn_off): the token is cleared and the team's directory records
    stay. Turning off what is off answers the same."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    reason = scim.turn_off(seat)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


@required_params(team_id=int)
@ajax_login_required
@json.json_view
def provider_remove(request):
    """sso_views.py: remove the team's identity provider, its client secret and its last test sign in, which turns
    SCIM off."""
    seat, refusal = _seat(request, request.POST, change=True)
    if refusal:
        return refusal
    reason = sso_connection.remove_provider(seat)
    if reason:
        return _failure(reason, team_id=seat.team_id)
    return _sso_response(seat)


# sso_views.py: a teammate's personal email (apps/team/sso_recovery.py), the signed in account's own and nobody
# else's. Each answer carries personal_email as GET reads it; a refusal carries its reason and sentence.
def _personal_email_refusal(reason):
    return {"code": -1, "reason": reason, "message": sso_recovery.message(reason)}


@required_params(method="GET")
@ajax_login_required
@json.json_view
def personal_email(request):
    """sso_views.py: whether this account is asked for a personal email, the sentence asking it, the confirmed address
    and the address waiting for its link, for Account and the apps' Account."""
    return {"code": 1, "personal_email": sso_recovery.personal_email_state(get_user(request))}


@required_params("email")
@ajax_login_required
@json.json_view
def personal_email_add(request):
    """sso_views.py: add a personal email, or replace one, and mail its link; the same address again sends a new
    link. The confirmed address stands until the new one is confirmed from its link."""
    user = get_user(request)
    reason = sso_recovery.add_personal_email(user, request.POST["email"])
    if reason:
        return _personal_email_refusal(reason)
    address = sso_recovery.clean_address(request.POST["email"])
    return {
        "code": 1,
        "message": str(sso_recovery.LINK_SENT_MESSAGE) % {"email": address},
        "personal_email": sso_recovery.personal_email_state(user),
    }


@required_params()
@ajax_login_required
@json.json_view
def personal_email_remove(request):
    """sso_views.py: remove the personal email, confirmed and waiting, whatever team the account is on or not."""
    user = get_user(request)
    reason = sso_recovery.remove_personal_email(user)
    if reason:
        return _personal_email_refusal(reason)
    return {
        "code": 1,
        "message": str(sso_recovery.REMOVED_MESSAGE),
        "personal_email": sso_recovery.personal_email_state(user),
    }


@never_cache
@require_http_methods(["GET", "POST"])
def personal_email_confirm(request, token):
    """sso_views.py: the link the personal email's mail carries, signed in or out, in any browser. Opening it (GET)
    confirms nothing and uses nothing up, however often: a link still good shows its address waiting and the button
    "Confirm this address" (outcome waiting), any other the dead link page. The button posts here, and the POST
    confirms that row's address (apps/team/sso_recovery.py confirm_link) when it comes from this page; a POST from
    anywhere else reads the dead link page and leaves the link good. Neither signs anybody in or out."""
    address = None
    if request.method == "GET":
        address = sso_recovery.link_address(token)
        outcome = "waiting" if address else "dead"
    elif not social_auth.is_same_origin_completion(request):
        outcome = "dead"
    else:
        outcome, address = sso_recovery.confirm_link(token)
    if outcome == "waiting":
        text, status = str(sso_recovery.WAITING_MESSAGE) % {"email": address}, 200
    elif outcome == "confirmed":
        text, status = str(sso_recovery.CONFIRMED_MESSAGE) % {"email": address}, 200
    elif outcome == "taken":
        text, status = str(sso_recovery.LINK_TAKEN_MESSAGE), 400
    else:
        text, status = str(sso_recovery.LINK_DEAD_MESSAGE), 400
    response = render(
        request,
        "team/sso_personal_email.html",
        {"outcome": outcome, "message": text, "confirm_path": request.path},
        status=status,
    )
    # sso_views.py: same-origin tells no other site this page's address, which holds the link's token, and still lets
    # the button's POST carry this site's Origin, which is_same_origin_completion reads; under no-referrer a browser
    # posts a form's Origin as null.
    response["Referrer-Policy"] = "same-origin"
    return response


@never_cache
@require_POST
def closed_sites(request):
    """sso_views.py: "Email me my sites", signed out, with the one time key a door gave someone who just proved a
    closed account (apps/team/sso_recovery.py closed_sites_key): key, and page=1 from a page's button, which answers a
    page instead of JSON. The answer never says the address."""
    as_page = request.POST.get("page") == "1"
    if not social_auth.is_same_origin_completion(request):
        reason = sso_recovery.SITES_EXPIRED
    elif social_auth.rate_limited(request):
        reason = sso_recovery.SITES_TRY_LATER
    else:
        user = sso_recovery.closed_sites_user(request, request.POST.get("key"))
        reason = sso_recovery.ask_for_sites(user) if user else sso_recovery.SITES_EXPIRED
    if as_page:
        return sso_recovery.closed_sites_page(request, reason)
    return JsonResponse(
        sso_recovery.closed_sites_answer(reason), status=sso_recovery.closed_sites_status(reason)
    )
