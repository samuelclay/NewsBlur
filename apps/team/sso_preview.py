"""The page of single sign-on pages, for local development only (apps/team/sso_urls.py): /sso/dev/pages lists every
screen a sign in through a team's provider can show, in each of its states, grouped by page, and
/sso/dev/pages/<name> shows one. Anywhere but local development both answer exactly as /reader/dev/autologin does
(apps/reader/views.py dev_only_refusal), before anything else runs.

Each state renders the real template (templates/team/) with a context named as its real view names it, and its
sentences come from the real tables and functions by reason word, never typed again here. Where the real page builder
reads and writes nothing (apps/team/sso_signin.py _refusal for a browser, _notice_page, _page,
apps/team/sso_recovery.py closed_sites_page), the state calls it; the rest are rendered here, since their builders
keep a key or a ticket first. Every state is about the same made-up people: the team Harbor Dispatch, its owner maya,
and priya@harbor.example signing in. Nothing is read or written (no account, team, cache, session or mail), and every
key, ticket and token on a page is a made-up word no endpoint takes, so pressing a button there is refused.

?lang=<code> shows a state in that language, as an account's language preference would (apps/profile/language.py);
the list carries it on every link to a state."""

import datetime
from collections import namedtuple
from types import SimpleNamespace
from urllib.parse import urlencode

from django.http import Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.cache import add_never_cache_headers

from apps.reader.views import dev_only_refusal
from apps.team import (
    sso_accounts,
    sso_connection,
    sso_find,
    sso_oidc,
    sso_people,
    sso_recovery,
    sso_saml,
    sso_signin,
)
from apps.team.grants import own_plan_message
from apps.team.models import Team, TeamSSOConnection
from apps.team.sso_policy import ENTERPRISE_ONLY, SSO_REQUIRED
from utils.languages import LANGUAGES, normalize_language

# sso_preview.py: the made-up people every state is about. None is an account, a team or an address anyone uses, and
# nothing is looked up by them.
TEAM_NAME = "Harbor Dispatch"
OWNER = "maya"
USERNAME = "priya"
EMAIL = "priya@harbor.example"
DOMAIN = "harbor.example"
OTHER_TEAM_NAME = "Bayport Courier"
PERSONAL_EMAIL = "priya@home.example"
SUBJECT = "made-up-subject-priya"
NAME = "Priya Raman"
PAID_THROUGH = datetime.date(2027, 3, 14)
IDP_ADDRESS = "https://idp.harbor.example/saml/sso"
NEXT = "/"

# sso_preview.py: every key, ticket and token a state's page carries. The real ones are random and looked up by
# their digest (apps/api/social_auth.py remember), and a form's word for this browser is checked against its cookie,
# so each of these is refused wherever it is posted.
FORM_WORD = "made-up-form-word"
JOIN_WORD = "made-up-join-word"
LINK_WORD = "made-up-link-word"
SWITCH_WORD = "made-up-switch-word"
OWNER_LINK_WORD = "made-up-owner-link-word"
SITES_WORD = "made-up-sites-word"
WAY_OUT_WORD = "made-up-way-out-word"
CONFIRM_WORD = "made-up-confirm-word"
SAML_REQUEST_WORD = "made-up-saml-request"
RELAY_STATE_WORD = "made-up-relay-state"

# sso_preview.py: the reason words of a test sign in that failed, as each protocol's checks give them
# (apps/team/sso_oidc.py, apps/team/sso_saml.py, apps/team/sso_signin.py _signed_in_person), each worded by
# apps/team/sso_connection.py test_message.
OIDC_TEST_REASONS = (
    ("provider_refused", "The provider said no"),
    (sso_oidc.TOKEN_FAILED, "No token from the provider"),
    (sso_oidc.UNREACHABLE, "Couldn't reach the provider"),
    (sso_oidc.NOT_PUBLIC, "The provider's address isn't public"),
    (sso_oidc.KEYS_UNAVAILABLE, "Couldn't read the provider's signing keys"),
    (sso_oidc.BAD_TOKEN, "Signed with a key nobody knows"),
    (sso_oidc.WRONG_ISSUER, "Came from another provider"),
    (sso_oidc.WRONG_AUDIENCE, "Was for another client ID"),
    (sso_oidc.EXPIRED, "Too old"),
    (sso_oidc.NONCE_MISMATCH, "Was for another sign in"),
    (sso_oidc.NO_SUBJECT, "Didn't say who signed in"),
    ("secrets_unavailable", "Client secrets can't be opened"),
)
SAML_TEST_REASONS = (
    (sso_saml.PROVIDER_REFUSED, "The provider said no"),
    (sso_saml.BAD_SIGNATURE, "The signature didn't match"),
    (sso_saml.WRONG_ISSUER, "Came from another provider"),
    (sso_saml.WRONG_AUDIENCE, "Was for another app"),
    (sso_saml.EXPIRED, "Too old"),
    (sso_saml.WRONG_REQUEST, "Was for another sign in"),
    (sso_saml.REPLAYED, "Already used once"),
    (sso_saml.ENCRYPTED_ASSERTION, "Encrypted in a way NewsBlur can't open"),
    (sso_saml.NO_SUBJECT, "Didn't say who signed in"),
    (sso_saml.RESPONSE_UNREADABLE, "Couldn't be read"),
)

# sso_preview.py: a sign in refused before anyone is signed in (apps/team/sso_signin.py _refusal), by reason word.
# check_failed is the sentence for any answer whose checks failed, so it shows for bad_token; account_closed has
# its own states below, and already_on_team and owns_team are only ever told to someone signed in.
SIGN_IN_REFUSALS = (
    ("rate_limited", "Too many tries from here"),
    ("connection_not_found", "The sign in address wasn't found"),
    ("unknown_purpose", "A sign in this page can't finish"),
    (sso_people.NOT_AVAILABLE, "The team's single sign-on isn't available now"),
    ("no_state", "The provider came back without the sign in's details"),
    ("sign_in_expired", "The sign in expired or was used"),
    ("other_browser", "Started in another browser"),
    ("account_changed", "Another account was signed in meanwhile"),
    ("provider_changed", "The provider's settings changed meanwhile"),
    ("provider_refused", "The provider said no"),
    (sso_oidc.BAD_TOKEN, "The provider's answer couldn't be checked"),
    (sso_people.NO_SUBJECT, "The provider didn't say who signed in"),
    ("link_expired", "A step expired or was used"),
    ("too_many_tries", "Too many wrong passwords"),
    (sso_people.TRY_AGAIN, "Something changed while signing in"),
    (sso_people.ACCOUNT_INACTIVE, "The account is turned off"),
    (sso_people.REMOVED_BY_TEAM, "Removed from the team"),
    (sso_people.DIRECTORY_INACTIVE, "The team's directory lists them as inactive"),
    (sso_people.SEAT_LIMIT, "The team is full"),
    (sso_people.JOINING_OFF, "The team adds nobody at sign in"),
    (sso_people.ASK_FOR_INVITE, "No account signed in, and no seat to give"),
    (sso_signin.OTHER_DEVICE, "A mailed link opened on another device"),
    (SSO_REQUIRED, "Their own team requires its own provider"),
    (sso_signin.RESPONSE_TOO_LARGE, "The SAML provider's response was too large"),
    (sso_signin.START_FROM_NEWSBLUR, "The SAML provider's app launcher started too many sign ins"),
)
# sso_preview.py: why someone signed in wasn't joined (apps/team/sso_signin.py _notice_page), by reason word.
NOTICES = (
    (sso_people.ASK_FOR_INVITE, "Asked to get an invite"),
    (sso_people.ALREADY_ON_TEAM, "Already on another team"),
    (sso_people.OWNS_TEAM, "Owns another team"),
    (sso_people.DIRECTORY_INACTIVE, "The team's directory lists them as inactive"),
    (sso_people.JOINING_OFF, "The team adds nobody at sign in"),
    (sso_people.SEAT_LIMIT, "The team is full"),
)
# sso_preview.py: a step of the owner's test refused (apps/team/sso_signin.py _refusal for the test), by reason word.
TEST_REFUSALS = (
    ("rate_limited", "Too many tries from here"),
    ("signed_out", "Signed out"),
    ("connection_not_found", "The sign in address wasn't found"),
    ("not_found", "Not on the team"),
    ("not_allowed", "On the team, but not its owner"),
    ("not_set_up", "No provider saved"),
    ("secrets_unavailable", "Client secrets can't be opened"),
    ("unknown_purpose", "A sign in this page can't finish"),
    ("no_state", "The provider came back without the sign in's details"),
    ("sign_in_expired", "The sign in expired or was used"),
    ("other_browser", "Started in another browser"),
    ("account_changed", "Another account was signed in meanwhile"),
    ("provider_changed", "The provider's settings changed meanwhile"),
    ("link_expired", "Use this sign in for my account, pressed again"),
    (sso_people.TRY_AGAIN, "Another account uses this sign in"),
    (sso_signin.RESPONSE_TOO_LARGE, "The SAML provider's response was too large"),
)
# sso_preview.py: what "Email me my sites" answers (apps/team/sso_views.py closed_sites).
SITES_ANSWERS = (
    (sso_recovery.SITES_SENT, "Email me my sites: sent"),
    (sso_recovery.SITES_SENT_TODAY, "Email me my sites: already sent today"),
    (sso_recovery.SITES_NO_PERSONAL_EMAIL, "Email me my sites: no personal email to send them to"),
    (sso_recovery.SITES_EXPIRED, "Email me my sites: pressed too late"),
    (sso_recovery.SITES_TRY_LATER, "Email me my sites: too many tries from here"),
)
TEST_EMAIL_NOTE_LABELS = {
    sso_people.EMAIL_NOT_VERIFIED: "Worked, but the provider didn't verify the email",
    sso_people.NO_ORGANIZATION: "Worked, but the account belongs to no organization",
    sso_people.OTHER_ORGANIZATION: "Worked, but the account's organization is on another domain",
}

# sso_preview.py: what the list says can't be shown here, and why.
NOT_SHOWN = (
    "The end of an app's sign in: the browser goes to the app's own address (newsblur-auth://sso), a redirect and "
    "not a page.",
    "The email with a link that proves an account (templates/mail/email_team_sso_link.*), and the one that confirms "
    "a personal email: they are mail, not pages.",
)

State = namedtuple("State", "name group label template show")


def pages(request):
    """sso_preview.py: /sso/dev/pages, the list of every state, grouped by page, each link carrying ?lang= when the
    list was given one. Developer English, rendered without this browser's account or session."""
    refusal = dev_only_refusal()
    if refusal is not None:
        return refusal
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    language = _language(request)
    query = "?" + urlencode({"lang": language}) if language else ""
    groups = []
    for state in STATES:
        if not groups or groups[-1]["name"] != state.group:
            groups.append({"name": state.group, "states": []})
        groups[-1]["states"].append(
            {
                "href": reverse("sso-dev-page", kwargs={"name": state.name}) + query,
                "label": state.label,
                "template": state.template,
            }
        )
    listed = reverse("sso-dev-pages")
    languages = [
        {"href": "%s?%s" % (listed, urlencode({"lang": code})), "name": name, "current": code == language}
        for code, name in LANGUAGES.items()
    ]
    html = render_to_string(
        "team/dev/sso_pages.html",
        {
            "groups": groups,
            "languages": languages,
            "listed": listed,
            "team": TEAM_NAME,
            "owner": OWNER,
            "email": EMAIL,
            "not_shown": NOT_SHOWN,
        },
    )
    return _private(HttpResponse(html))


def page(request, name):
    """sso_preview.py: /sso/dev/pages/<name>, one state, in the language ?lang= names (else the one this browser
    reads in). Always 200, whatever status the real page answers with."""
    refusal = dev_only_refusal()
    if refusal is not None:
        return refusal
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    state = STATES_BY_NAME.get(name)
    if state is None:
        raise Http404
    language = _language(request)
    if language:
        # sso_preview.py: as apps/profile/language.py NewsBlurLocaleMiddleware does for an account's language, for the
        # sentences built here and the template's, and for the page's direction (language_context).
        request.LANGUAGE_CODE = language
        with translation.override(language.lower()):
            response = state.show(request)
    else:
        response = state.show(request)
    response.status_code = 200
    return _private(response)


def _language(request):
    """The language ?lang= names, as a code apps/profile/language.py knows, or None."""
    language = normalize_language(request.GET.get("lang"))
    return None if language in (None, "auto") else language


def _private(response):
    add_never_cache_headers(response)
    response["Referrer-Policy"] = "no-referrer"
    return response


def _render(request, template, **context):
    """template rendered as its real view renders it, with context, and a made-up word where {% csrf_token %} would
    put this browser's own, so a state neither makes nor shows one."""
    return render(request, template, dict(context, csrf_token=FORM_WORD))


def _team(plan=Team.PLAN_TEAM_ENTERPRISE, status=Team.STATUS_ACTIVE):
    """The made-up team, answering what the sentences read of a team (apps/team/sso_signin.py _sign_in_message,
    apps/team/sso_policy.py enterprise_refusal): its name, its owner, its plan and its status."""
    return SimpleNamespace(
        name=TEAM_NAME, owner=SimpleNamespace(username=OWNER), owner_id=-1, plan=plan, status=status
    )


def _closed_lock(team):
    """A made-up lock of an account closed by team's single sign-on (apps/team/sso_accounts.py closed_message), or by
    a team that is gone (team None)."""
    return SimpleNamespace(team=team)


def _app_way_out():
    """A way out of an app's sign in page (apps/team/sso_signin.py _way_out), with a made-up key: the real
    /sso/return, which finds nothing kept for it and shows the step expired (the state app-return)."""
    return "%s?%s" % (reverse("sso-app-return"), urlencode({"landing": WAY_OUT_WORD}))


def _sign_in_sentence(reason, signed_in=False):
    """The sentence apps/team/sso_signin.py _sign_in_message gives for reason about the made-up team. It names the
    team the person is on from their seat, which nobody here has, so for those reasons the made-up other team is
    named the same way."""
    if reason in (sso_people.ALREADY_ON_TEAM, sso_people.OWNS_TEAM):
        values = {"team": TEAM_NAME, "owner": OWNER, "other_team": OTHER_TEAM_NAME}
        return str(sso_signin.SIGN_IN_MESSAGES[reason]) % values
    return sso_signin._sign_in_message(reason, _team(), signed_in=signed_in)


def _find_state(reason=None, email=None):
    """/sso (apps/team/sso_find.py _find_page), first asked or answering reason; email is the address typed when no
    team signs in at its domain."""

    def show(request):
        return _render(
            request,
            "team/sso_find.html",
            reason=reason,
            message=sso_find.find_message(reason, DOMAIN) if reason else None,
            next_url=None,
            login_url=sso_find.login_address(None, email),
        )

    return show


def _refused_state(reason):
    def show(request):
        return sso_signin._refusal(request, reason, purpose=sso_signin.PURPOSE_SIGNIN, team=_team(), app=None)

    return show


def _refused_in_app_state(reason):
    """A refusal of an app's sign in (apps/team/sso_signin.py _refusal), with "Return to the app"."""

    def show(request):
        return _render(
            request,
            "team/sso_signin.html",
            reason=reason,
            message=_sign_in_sentence(reason),
            app_landing=_app_way_out(),
            closed_sites_key=None,
        )

    return show


def _closed_refusal_state(team, app=False):
    """A sign in by someone whose account a team's single sign-on closed and who can't join again
    (apps/team/sso_signin.py _refusal with closed): the closed sentence and "Email me my sites"."""

    def show(request):
        return _render(
            request,
            "team/sso_signin.html",
            reason=sso_accounts.ACCOUNT_CLOSED,
            message=sso_accounts.closed_message(_closed_lock(team)),
            app_landing=_app_way_out() if app else None,
            closed_sites_key=SITES_WORD,
        )

    return show


def _notice_state(reason, app=False):
    """Someone signed in who wasn't joined (apps/team/sso_signin.py _notice_page), Continue going on to next, or back
    to the app."""

    def show(request):
        return _render(
            request,
            "team/sso_signin.html",
            signed_in=True,
            reason=reason,
            message=_sign_in_sentence(reason, signed_in=True),
            continue_url=_app_way_out() if app else NEXT,
        )

    return show


def _join_state(
    again=False, subscription=None, paid_through=None, requires_sso=False, closed=False, app=False
):
    """The join step (apps/team/sso_signin.py _join_page): subscription and paid_through are the plan the person pays
    for (apps/team/grants.py own_plan_message); closed is an account the team's single sign-on closed when they left,
    which a browser's step offers "Email me my sites" for and an app's doesn't."""

    def show(request):
        team = _team()
        return _render(
            request,
            "team/sso_join.html",
            team=TEAM_NAME,
            username=USERNAME,
            own_plan_message=own_plan_message(subscription, paid_through),
            join=JOIN_WORD,
            again=again,
            continue_url=_app_way_out() if app else NEXT,
            requires_sso=requires_sso,
            closed_message=sso_accounts.closed_message(_closed_lock(team)) if closed else None,
            leaving_message=sso_accounts.LEAVING_CLOSES_MESSAGE % {"team": TEAM_NAME} if closed else None,
            closed_sites_key=SITES_WORD if closed and not app else None,
        )

    return show


def _prove_state(reason=None, has_password=True, choose=False, name_account=False, app=False):
    """The page asking for proof of the account the email names (apps/team/sso_signin.py _prove_page): its password,
    a mailed link for one with no password, or a username and password when several accounts use the email (choose)
    or none does (name_account)."""

    def show(request):
        return _render(
            request,
            "team/sso_prove.html",
            reason=reason,
            link=LINK_WORD,
            choose=choose,
            name_account=name_account,
            owner=OWNER,
            username="" if choose else USERNAME,
            email=EMAIL,
            team=TEAM_NAME,
            has_password=has_password and not choose,
            minutes=sso_signin.MAIL_LINK_TTL // 60,
            cancel_url=_app_way_out() if app else None,
        )

    return show


def _link_session_state(app=False):
    def show(request):
        return _render(
            request,
            "team/sso_link_session.html",
            team=TEAM_NAME,
            username=USERNAME,
            link=LINK_WORD,
            continue_url=_app_way_out() if app else NEXT,
        )

    return show


def _switch_state():
    def show(request):
        return _render(
            request,
            "team/sso_switch.html",
            team=TEAM_NAME,
            current=OWNER,
            username=USERNAME,
            switch=SWITCH_WORD,
            continue_url=NEXT,
        )

    return show


def _worked_state(email=EMAIL, name=NAME, email_note=None, owner_link=OWNER_LINK_WORD):
    """The owner's test that worked (apps/team/sso_signin.py finish), with "Use this sign in for my account" unless the
    provider's id is linked already (owner_link None)."""

    def show(request):
        return _render(
            request,
            "team/sso_result.html",
            worked=True,
            tried=True,
            subject=SUBJECT,
            email=email,
            name=name,
            email_note=email_note,
            email_note_message=sso_connection.TEST_EMAIL_NOTES.get(email_note),
            owner_link=owner_link,
        )

    return show


def _linked_state():
    def show(request):
        return sso_signin._page(request, linked=True, username=OWNER)

    return show


def _failed_state(reason, protocol):
    """The owner's test whose provider's answer failed reason (apps/team/sso_signin.py finish)."""

    def show(request):
        message = sso_connection.test_message(reason, protocol)
        return sso_signin._page(request, reason=reason, message=message, tried=True)

    return show


def _test_refused_state(reason, team=None):
    """A step of the owner's test refused (apps/team/sso_signin.py _refusal); team is the made-up team whose plan
    enterprise_only reads."""

    def show(request):
        connection = SimpleNamespace(team=team or _team())
        return sso_signin._refusal(request, reason, connection=connection, purpose=sso_signin.PURPOSE_TEST)

    return show


def _saml_post_state():
    """The page a SAML provider that takes the request only by POST gets it from (apps/team/sso_signin.py
    _start_saml), with preview set: its form has no address and its button and script post nothing."""

    def show(request):
        return _render(
            request,
            "team/sso_saml_post.html",
            address=IDP_ADDRESS,
            saml_request=SAML_REQUEST_WORD,
            relay_state=RELAY_STATE_WORD,
            preview=True,
        )

    return show


def _closed_state(team):
    """A password door's page for someone who just proved a closed account (apps/team/sso_recovery.py closed_page)."""

    def show(request):
        return _render(
            request,
            "team/sso_closed.html",
            message=sso_accounts.closed_message(_closed_lock(team)),
            closed_sites_key=SITES_WORD,
        )

    return show


def _sites_answer_state(reason):
    def show(request):
        return sso_recovery.closed_sites_page(request, reason)

    return show


def _personal_email_state(outcome):
    """The page a personal email's link opens (apps/team/sso_views.py personal_email_confirm), for outcome."""
    messages = {
        "waiting": lambda: str(sso_recovery.WAITING_MESSAGE) % {"email": PERSONAL_EMAIL},
        "confirmed": lambda: str(sso_recovery.CONFIRMED_MESSAGE) % {"email": PERSONAL_EMAIL},
        "taken": lambda: str(sso_recovery.LINK_TAKEN_MESSAGE),
        "dead": lambda: str(sso_recovery.LINK_DEAD_MESSAGE),
    }

    def show(request):
        return _render(
            request,
            "team/sso_personal_email.html",
            outcome=outcome,
            message=messages[outcome](),
            confirm_path=reverse("team-sso-personal-email-confirm", kwargs={"token": CONFIRM_WORD}),
        )

    return show


def _states():
    """Every state, in the order the list shows them, grouped by page."""
    find = "Work email page (/sso)"
    refused = "Sign in refused"
    notice = "Signed in, not joined"
    join = "Join"
    prove = "Prove the account is yours"
    link = "Link to the account signed in here"
    switch = "Switch accounts"
    worked = "Owner's test sign in: worked"
    failed_oidc = "Owner's test sign in: failed, OpenID Connect"
    failed_saml = "Owner's test sign in: failed, SAML"
    test_refused = "Owner's test sign in: a step refused"
    saml_post = "SAML provider that takes the request by POST"
    closed = "Closed account at a password door"
    personal = "Personal email link"
    app_return = "Back to the app (/sso/return)"
    oidc, saml = TeamSSOConnection.PROTOCOL_OIDC, TeamSSOConnection.PROTOCOL_SAML

    states = [
        State("find", find, "Asks for a work email", "team/sso_find.html", _find_state()),
        State(
            "find-no-team",
            find,
            "No team at that domain; Back to login carries the address typed",
            "team/sso_find.html",
            _find_state(sso_find.NO_TEAM, EMAIL),
        ),
        State(
            "find-bad-email",
            find,
            "Not an email address",
            "team/sso_find.html",
            _find_state(sso_find.BAD_EMAIL),
        ),
        State(
            "find-rate-limited",
            find,
            "Too many tries from here",
            "team/sso_find.html",
            _find_state("rate_limited"),
        ),
    ]
    for reason, label in SIGN_IN_REFUSALS:
        states.append(
            State(
                "refused-" + _slug(reason),
                refused,
                "Refused: " + label,
                "team/sso_signin.html",
                _refused_state(reason),
            )
        )
    states += [
        State(
            "refused-closed",
            refused,
            "Refused: the account is closed, with Email me my sites",
            "team/sso_signin.html",
            _closed_refusal_state(_team()),
        ),
        State(
            "refused-closed-ended-team",
            refused,
            "Refused: the account is closed by a team that is gone",
            "team/sso_signin.html",
            _closed_refusal_state(None),
        ),
        State(
            "refused-closed-app",
            refused,
            "Refused in the app: the account is closed, with Return to the app",
            "team/sso_signin.html",
            _closed_refusal_state(_team(), app=True),
        ),
        State(
            "refused-app",
            refused,
            "Refused in the app: the provider said no, with Return to the app",
            "team/sso_signin.html",
            _refused_in_app_state("provider_refused"),
        ),
    ]
    for reason, label in NOTICES:
        states.append(
            State(
                "notice-" + _slug(reason),
                notice,
                "Not joined: " + label,
                "team/sso_signin.html",
                _notice_state(reason),
            )
        )
    states += [
        State(
            "notice-app",
            notice,
            "Not joined in the app: the team is full; Continue goes back to the app",
            "team/sso_signin.html",
            _notice_state(sso_people.SEAT_LIMIT, app=True),
        ),
        State("join", join, "Join, first time", "team/sso_join.html", _join_state()),
        State("join-again", join, "Join again after leaving", "team/sso_join.html", _join_state(again=True)),
        State(
            "join-own-plan-renewal",
            join,
            "Join, turning off renewal of a plan they pay for",
            "team/sso_join.html",
            _join_state(subscription="stripe", paid_through=PAID_THROUGH),
        ),
        State(
            "join-own-plan-renewal-no-date",
            join,
            "Join, turning off renewal of a plan they pay for, with no paid through day",
            "team/sso_join.html",
            _join_state(subscription="stripe"),
        ),
        State(
            "join-own-plan-app-store",
            join,
            "Join, with an App Store subscription to cancel",
            "team/sso_join.html",
            _join_state(subscription="app_store"),
        ),
        State(
            "join-own-plan-play",
            join,
            "Join, with a Google Play subscription to cancel",
            "team/sso_join.html",
            _join_state(subscription="play"),
        ),
        State(
            "join-requires-sso",
            join,
            "Join a team that requires single sign-on",
            "team/sso_join.html",
            _join_state(requires_sso=True),
        ),
        State(
            "join-closed",
            join,
            "Join again, the account closed when they left, with Email me my sites",
            "team/sso_join.html",
            _join_state(again=True, closed=True),
        ),
        State(
            "join-closed-app",
            join,
            "Join again in the app, the account closed when they left",
            "team/sso_join.html",
            _join_state(again=True, closed=True, app=True),
        ),
        State(
            "join-app",
            join,
            "Join in the app; Not now goes back to the app",
            "team/sso_join.html",
            _join_state(app=True),
        ),
        State("prove", prove, "Their password", "team/sso_prove.html", _prove_state()),
        State(
            "prove-wrong-password",
            prove,
            "Their password, typed wrong",
            "team/sso_prove.html",
            _prove_state(sso_signin.WRONG_PASSWORD),
        ),
        State(
            "prove-mail-sent",
            prove,
            "Their password, after we sent a link",
            "team/sso_prove.html",
            _prove_state(sso_signin.MAIL_SENT),
        ),
        State(
            "prove-too-many-mails",
            prove,
            "Their password, after too many links",
            "team/sso_prove.html",
            _prove_state(sso_signin.TOO_MANY_MAILS),
        ),
        State(
            "prove-no-password",
            prove,
            "No password on the account: email a link",
            "team/sso_prove.html",
            _prove_state(has_password=False),
        ),
        State(
            "prove-no-password-mail-sent",
            prove,
            "No password on the account, after we sent a link",
            "team/sso_prove.html",
            _prove_state(sso_signin.MAIL_SENT, has_password=False),
        ),
        State(
            "prove-no-password-too-many-mails",
            prove,
            "No password on the account, after too many links",
            "team/sso_prove.html",
            _prove_state(sso_signin.TOO_MANY_MAILS, has_password=False),
        ),
        State(
            "prove-choose",
            prove,
            "Several accounts use the email: which one",
            "team/sso_prove.html",
            _prove_state(choose=True),
        ),
        State(
            "prove-choose-wrong-password",
            prove,
            "Several accounts use the email, typed wrong",
            "team/sso_prove.html",
            _prove_state(sso_signin.WRONG_PASSWORD, choose=True),
        ),
        State(
            "prove-name-account",
            prove,
            "No account uses the email, on a team that requires single sign-on",
            "team/sso_prove.html",
            _prove_state(choose=True, name_account=True),
        ),
        State(
            "prove-name-account-wrong-password",
            prove,
            "No account uses the email, typed wrong",
            "team/sso_prove.html",
            _prove_state(sso_signin.WRONG_PASSWORD, choose=True, name_account=True),
        ),
        State(
            "prove-app",
            prove,
            "Their password in the app, with Cancel",
            "team/sso_prove.html",
            _prove_state(app=True),
        ),
        State(
            "link-session",
            link,
            "Link this sign in to the account signed in",
            "team/sso_link_session.html",
            _link_session_state(),
        ),
        State(
            "link-session-app",
            link,
            "Link this sign in in the app; Not now goes back to the app",
            "team/sso_link_session.html",
            _link_session_state(app=True),
        ),
        State(
            "switch",
            switch,
            "Another account is signed in here",
            "team/sso_switch.html",
            _switch_state(),
        ),
        State(
            "test-worked",
            worked,
            "Worked, with Use this sign in for my account",
            "team/sso_result.html",
            _worked_state(),
        ),
        State(
            "test-worked-linked-already",
            worked,
            "Worked, the provider's id linked already",
            "team/sso_result.html",
            _worked_state(owner_link=None),
        ),
    ]
    for note, label in TEST_EMAIL_NOTE_LABELS.items():
        states.append(
            State(
                "test-worked-" + _slug(note),
                worked,
                label,
                "team/sso_result.html",
                _worked_state(email_note=note),
            )
        )
    states += [
        State(
            "test-worked-no-email",
            worked,
            "Worked, with no email and no name from the provider",
            "team/sso_result.html",
            _worked_state(email=None, name=None),
        ),
        State(
            "test-linked",
            worked,
            "Use this sign in for my account, done",
            "team/sso_result.html",
            _linked_state(),
        ),
    ]
    for reason, label in OIDC_TEST_REASONS:
        states.append(
            State(
                "test-failed-oidc-" + _slug(reason),
                failed_oidc,
                "Failed: " + label,
                "team/sso_result.html",
                _failed_state(reason, oidc),
            )
        )
    for reason, label in SAML_TEST_REASONS:
        states.append(
            State(
                "test-failed-saml-" + _slug(reason),
                failed_saml,
                "Failed: " + label,
                "team/sso_result.html",
                _failed_state(reason, saml),
            )
        )
    for reason, label in TEST_REFUSALS:
        states.append(
            State(
                "test-refused-" + _slug(reason),
                test_refused,
                "Refused: " + label,
                "team/sso_result.html",
                _test_refused_state(reason),
            )
        )
    states += [
        State(
            "test-refused-premium-team",
            test_refused,
            "Refused: the team is on Premium Team",
            "team/sso_result.html",
            _test_refused_state(ENTERPRISE_ONLY, _team(plan=Team.PLAN_TEAM)),
        ),
        State(
            "test-refused-plan-ended",
            test_refused,
            "Refused: the team's Premium Team Enterprise plan ended",
            "team/sso_result.html",
            _test_refused_state(ENTERPRISE_ONLY, _team(status=Team.STATUS_INACTIVE)),
        ),
        State(
            "saml-post",
            saml_post,
            "Taking you to the provider (posts nowhere here)",
            "team/sso_saml_post.html",
            _saml_post_state(),
        ),
        State(
            "closed",
            closed,
            "The account is closed, with Email me my sites",
            "team/sso_closed.html",
            _closed_state(_team()),
        ),
        State(
            "closed-ended-team",
            closed,
            "The account is closed by a team that is gone",
            "team/sso_closed.html",
            _closed_state(None),
        ),
    ]
    for reason, label in SITES_ANSWERS:
        states.append(
            State(
                "closed-" + _slug(reason), closed, label, "team/sso_closed.html", _sites_answer_state(reason)
            )
        )
    for outcome, label in (
        ("waiting", "Waiting to be confirmed"),
        ("confirmed", "Confirmed"),
        ("taken", "Another account uses it now"),
        ("dead", "The link expired or was used"),
    ):
        states.append(
            State(
                "personal-email-" + outcome,
                personal,
                label,
                "team/sso_personal_email.html",
                _personal_email_state(outcome),
            )
        )
    states.append(
        State(
            "app-return",
            app_return,
            "A way back to the app once nothing is kept for it",
            "team/sso_signin.html",
            _refused_state("link_expired"),
        )
    )
    return states


def _slug(reason):
    return reason.replace("_", "-")


STATES = _states()
STATES_BY_NAME = {state.name: state for state in STATES}
