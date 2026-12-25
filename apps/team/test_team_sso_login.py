"""How people get to a team's single sign-on: the page that finds a team by work email (/sso, /sso/find in
apps/team/sso_find.py), the provider's login hint, a sign in started at the provider's own app launcher
(/sso/start/<public_id> with no purpose, /sso/switch in apps/team/sso_signin.py), and the iOS and Android apps' sign in
through the system browser (/api/sso/start and /api/sso/complete in apps/api/sso.py, the app landing in
apps/team/sso_signin.py _hand_to_app). Whole sign ins run through the provider apps/team/test_team_sso_oidc.py stands
in for, as apps/team/test_team_sso_people.py drives them, so no test reaches the network, sends real mail or queues a
real task. The rate limit is stood in for (always under it) except in the test of the rate limit itself.

Ways this can fail, listed before the code:
- the answer for a domain no team signs in at differs (status, body, headers, a redirect, the queries it runs) between a
  domain nobody added, one added and not verified, one verified by a Premium Team, by a team whose plan ended, or by a
  team with no provider saved; or it names a team, or echoes anything but the domain typed;
- a domain two teams added, one of them verified, sends the person to the other team's connection;
- an email no team signs in at, longer than a username, is cut short on its way back to the password form, or the
  form won't hold it or sign its account in with it;
- the login hint changes who signs in or is taken as their email, or reaches the provider unbounded or with a line
  break in it;
- find's redirect carries the work email, a part of it, or either percent encoded, in an address of this site; the
  record that carries the hint and next to start works twice, after ten minutes, or at another team's address; a made
  up or used one fails the sign in instead of starting it without a hint; a login_hint in start's own address is read;
- a handoff finishes twice, without the verifier, with a wrong one, with another start's, or after ten minutes; a
  wrong verifier leaves the handoff usable (it is used up, as social_auth's ticket is);
- the landing's scheme comes from anything a later request says instead of the platform kept at the start; an unknown
  platform is accepted; the landing carries the provider's code, its token, the state or a session key;
- the browser the app opened is left signed in; a browser sign in turns into an app landing by a later parameter;
- an app sign in that needed the password, a mailed link, the browser's own session or the join step ends in the
  browser, or loses its challenge on the way; an app's join step works in another browser;
- the browser keeps an app's mark once that app's sign in has handed off, so a later web sign in's refusal offers a way
  back to the app; a web sign in's own steps offer it while an app's sign in is under way in the same browser; an app's
  sign in under way stops offering it on its own refusals; a browser's start that is rate limited offers the way back
  to an app whose sign in ended without a handoff, or an app's own start stops offering it;
- an app's join step or notice, still open, loses its way back to the app when its Join is refused before its record is
  read (rate limited, or the record gone); a way out of an app's page ("Not now", "Continue", "Cancel", "Return to the
  app") goes to the app's scheme without passing through this site, or leaves the mark behind; Join's landing leaves
  it; the way out reaches a scheme from anything the request says, or does anything in a browser with no mark;
- complete signs in an account its team removed, one turned off, or one whose team lost single sign-on since landing;
- a sign in started at the provider switches the browser's account without asking; the question's button works in
  another session or twice; staying changes anything; the same account is asked at all;
- next leads off site from /sso, from find, from a sign in started at the provider, or is carried through an app sign
  in;
- the rate limit doesn't cover find, /api/sso/start or /api/sso/complete;
- an ordinary signed in request runs any of this."""

import hashlib
import html
import re
import secrets
import time
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext

from apps.api import social_auth
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)
from apps.team.models import (
    Team,
    TeamDomain,
    TeamIdentity,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.test_team_sso_oidc import ISSUER, SUBJECT
from apps.team.test_team_sso_people import (
    DOMAIN,
    OTHER_DOMAIN,
    PASSWORD,
    SSOPeopleMixin,
    people_settings,
)

# apps/team/test_team_sso_login.py: the block of ids these tests give accounts, teams, connections, domains and
# identities, which nobody else's tests use.
SSO_LOGIN_TEST_IDS = (
    ("auth_user", 963000),
    ("team_team", 963000),
    ("team_teamssoconnection", 963000),
    ("team_teamdomain", 963000),
    ("team_teamidentity", 963000),
)
FIRST_ID = 963000
LAST_ID = 963999
APP_EMAIL = "maya@%s" % DOMAIN
CSRF_FIELD = re.compile(r'name="csrfmiddlewaretoken" value="[^"]*"')
# apps/team/test_team_sso_login.py: social_auth's own rate limit, for the one test that runs it.
RATE_LIMITED = social_auth.rate_limited


class SSOLoginMixin(SSOPeopleMixin):
    """apps/team/test_team_sso_login.py: S5a's Harbor Dispatch and Bayport Courier with this module's ids, and app
    clients that post as the apps do (no Origin, Referer or Sec-Fetch-Site)."""

    test_ids = SSO_LOGIN_TEST_IDS

    def setUp(self):
        super().setUp()
        self.rate_limit = self.patch(social_auth, "rate_limited", return_value=False)

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def member_identity(self, username="harborholder", subject=SUBJECT):
        """An account seated on Harbor whose identity is linked, so a sign in by subject lands straight away."""
        holder = self.holder(username, email="%s@%s" % (username, DOMAIN))
        self.add_member(self.team, holder)
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject=subject, user=holder)
        return holder

    def app_client(self):
        return Client(HTTP_USER_AGENT="NewsBlur iOS App")

    def verifier_pair(self):
        verifier = secrets.token_urlsafe(32)
        return verifier, hashlib.sha256(verifier.encode("utf-8")).hexdigest()

    def app_start(self, email=APP_EMAIL, platform="ios", challenge=None):
        data = {"email": email, "platform": platform, "challenge": challenge or self.verifier_pair()[1]}
        response = self.app_client().post("/api/sso/start", data)
        return response.status_code, response.json()

    def through_provider(self, browser, address, finish_extra="", finish_headers=None, drop=(), **claims):
        """address opened in browser, then the provider's round trip saying claims; returns what finish answered."""
        started = browser.get(address)
        self.assertEqual(started.status_code, 302, started.content[:400])
        self.authorize_query = parse_qs(urlsplit(started["Location"]).query)
        sent = self.authorize_query
        self.provider.token = self.token(sent["nonce"][0], drop=drop, **claims)
        returned = browser.get("/sso/oidc/callback", {"state": sent["state"][0], "code": "harbor-code"})
        self.assertEqual(returned.status_code, 303, returned.content[:400])
        location = returned["Location"] + finish_extra
        return self.committed(lambda: browser.get(location, **(finish_headers or {})))

    def app_sign_in(self, browser=None, app_email=APP_EMAIL, platform="ios", url_extra="", **claims):
        """An app's sign in: /api/sso/start with app_email, its address opened in browser, the provider's round trip
        saying claims. Returns the browser, the verifier the app kept, and what finish answered."""
        browser = browser or self.client_for(None)
        verifier, challenge = self.verifier_pair()
        status, answer = self.app_start(app_email, platform, challenge)
        self.assertEqual(answer["code"], 1, answer)
        url = urlsplit(answer["url"])
        landed = self.through_provider(browser, url.path + "?" + url.query + url_extra, **claims)
        return browser, verifier, landed

    def landing(self, location, scheme="newsblur-auth"):
        """The query of an app landing, which must be <scheme>://sso."""
        parts = urlsplit(location)
        self.assertEqual((parts.scheme, parts.netloc, parts.path), (scheme, "sso", ""), location)
        return parse_qs(parts.query)

    def handoff_of(self, location, scheme="newsblur-auth"):
        query = self.landing(location, scheme)
        self.assertEqual(sorted(query), ["handoff"], location)
        return query["handoff"][0]

    def link_href(self, page, css_class):
        """Where a page's link leads: its href, or, for a way out of an app's page (apps/team/sso_signin.py
        app_return), the app's landing it leads to, followed in the page's own browser."""
        href = self.raw_href(page, css_class)
        if href.startswith("/sso/return?"):
            return page.client.get(href)["Location"]
        return href

    def raw_href(self, page, css_class):
        """The href of a page's link, as the page has it."""
        content = page.content.decode("utf-8")
        found = re.search(r'class="[^"]*%s[^"]*" href="([^"]*)"' % css_class, content)
        self.assertIsNotNone(found, css_class)
        return html.unescape(found.group(1))

    def complete(self, handoff, verifier, client=None):
        client = client or self.app_client()
        response = self.committed(
            lambda: client.post("/api/sso/complete", {"handoff": handoff, "verifier": verifier})
        )
        return client, response.status_code, response.json()

    def listed(self, user):
        return [(made["method"], made["team_id"]) for made in listed_sessions(user.pk).values()]


@people_settings()
class Test_TeamSSOFindByEmail(SSOLoginMixin, TestCase):
    def no_team_domains(self):
        """One domain for each reason no team signs in at it, each with a provider saved where a team could have one."""
        TeamDomain.objects.create(team=self.team, domain="waiting.example", token="w" * 32)
        harbor = TeamSSOConnection.objects.get(team=self.team)
        TeamSSOConnection.objects.create(
            team=self.plain_team,
            public_id="tidewater0000001",
            protocol=TeamSSOConnection.PROTOCOL_OIDC,
            oidc_issuer=harbor.oidc_issuer,
            oidc_client_id=harbor.oidc_client_id,
            oidc_client_secret=harbor.oidc_client_secret,
            oidc_discovery=harbor.oidc_discovery,
        )
        self.verify(self.plain_team, "tidewater.example")
        self.saved(team=self.other_team)
        Team.objects.filter(pk=self.other_team.pk).update(status=Team.STATUS_INACTIVE)
        cove = self.enterprise_team(self.person("coveowner"), "Cove Freight")
        self.choose(cove.owner, team=cove)
        self.verify(cove, "cove.example")
        inlet = self.enterprise_team(self.person("inletowner"), "Inlet Lines")
        self.verify(inlet, "inlet.example")
        return {
            "Nowhere.Example": "nobody added it",
            "Waiting.Example": "added, not verified",
            "Tidewater.Example": "verified by a Premium Team",
            "Bayport.Example": "verified by a team whose plan ended",
            "Cove.Example": "verified by a team that chose a provider and saved none",
            "Inlet.Example": "verified by a team with no provider",
        }

    def test_no_team_answers_the_same_whatever_the_reason_and_names_only_the_domain_typed(self):
        domains = self.no_team_domains()
        team_names = ["Harbor Dispatch", "Tidewater", "Bayport Courier", "Cove Freight", "Inlet Lines"]
        pages, answers = set(), set()
        for domain, why in domains.items():
            email = "zq7reader@%s" % domain
            with CaptureQueriesContext(connection) as captured:
                page = self.client_for(None).post("/sso/find", {"email": email})
            body = CSRF_FIELD.sub("", page.content.decode("utf-8"))
            # The way back to the password form carries the address typed after the #, which a browser keeps to
            # itself (apps/team/sso_find.py login_address), the same for every reason; the page names nothing else
            # of it.
            handed = "#email=%s" % quote(email, safe="")
            self.assertEqual(body.count(handed), 1, why)
            body = body.replace(handed, "")
            self.assertIn("at %s." % domain, body, why)
            body = body.replace(domain, "DOMAIN")
            for name in team_names + ["zq7reader", domain.lower()]:
                self.assertNotIn(name, body, why)
            pages.add(
                (
                    page.status_code,
                    page.has_header("Location"),
                    page["Content-Type"],
                    self.page_reason(page),
                    len(captured.captured_queries),
                    body,
                )
            )
            status, answer = self.app_start(email=email)
            answers.add(
                (status, answer["code"], answer["reason"], answer["message"].replace(domain, "DOMAIN"))
            )
        self.assertEqual(len(pages), 1, [page[:5] for page in pages])
        self.assertEqual(next(iter(pages))[:4], (200, False, "text/html; charset=utf-8", "no_team"))
        self.assertEqual(len(answers), 1, answers)
        self.assertEqual(next(iter(answers))[:3], (400, -1, "no_team"))

    def test_a_domain_goes_to_the_one_team_that_verified_it_with_the_hint_and_next_kept_on_this_site(self):
        TeamDomain.objects.create(team=self.team, domain="shared.example", token="s" * 32)
        bayport = self.saved(team=self.other_team)
        self.verify(self.other_team, "shared.example")
        for next_path, kept in (
            ("/?next=team", "/?next=team"),
            ("//evil.example/", None),
            ("https://evil.example/", None),
        ):
            asked = self.client_for(None).get("/sso", {"next": next_path})
            self.assertEqual(asked.status_code, 200)
            form = asked.content.decode("utf-8").split('action="/sso/find"', 1)[1].split("</form>", 1)[0]
            kept_field = re.search(r'name="next" value="([^"]*)"', form)
            self.assertEqual(kept_field and html.unescape(kept_field.group(1)), kept, next_path)
            browser = self.client_for(None)
            found = browser.post("/sso/find", {"email": " Reader@Shared.Example ", "next": next_path})
            self.assertEqual(found.status_code, 302, next_path)
            address = urlsplit(found["Location"])
            self.assertEqual(address.path, "/sso/start/%s" % bayport.public_id)
            query = parse_qs(address.query)
            self.assertEqual(query["purpose"], ["signin"])
            # The hint and next ride in find's record (apps/team/sso_signin.py FIND_KIND): Bayport's provider is sent
            # the hint, and the sign in lands on next.
            landed = self.through_provider(
                browser, found["Location"], sub="subject-shared", email="reader@shared.example"
            )
            self.assertEqual(self.authorize_query["login_hint"], ["Reader@Shared.Example"])
            self.assertEqual((landed.status_code, landed["Location"]), (302, kept or "/"), next_path)
        status, answer = self.app_start(email="reader@shared.example")
        self.assertEqual(urlsplit(answer["url"]).path, "/sso/start/%s" % bayport.public_id)

    def test_something_that_isnt_an_email_gets_its_own_sentence(self):
        for typed in (
            "zq7reader",
            "zq7reader@",
            "@harbor.example",
            "zq7reader@localhost",
            "zq7 reader@harbor.example",
            "",
        ):
            page = self.client_for(None).post("/sso/find", {"email": typed})
            self.assertEqual((page.status_code, self.page_reason(page)), (400, "bad_email"), typed)
            self.assertFalse(page.has_header("Location"))
            status, answer = self.app_start(email=typed)
            self.assertEqual((status, answer["reason"]), (400, "bad_email"), typed)

    def test_an_email_no_team_signs_in_at_reaches_the_password_form_whole_and_signs_in_there(self):
        # apps/team/test_team_sso_login.py: longer than a username can be (apps/reader/forms.py SignupForm), on a
        # domain nobody added.
        email = "marguerite.featherstonehaugh@nowhere-dispatch.example"
        holder = self.holder("harborlongemail", email=email)
        browser = self.client_for(None)
        found = browser.post("/sso/find", {"email": email})
        self.assertEqual((found.status_code, self.page_reason(found)), (200, "no_team"))
        way_back = urlsplit(self.raw_href(found, "NB-sso-find-login"))
        self.assertEqual(unquote(way_back.fragment), "email=%s" % email)
        # The password form's field holds all of it (templates/accounts/login.html takes it from the address), and
        # posting it with the account's password signs the account in.
        form = browser.get(way_back.path).content.decode("utf-8")
        field = re.search(r'<input[^>]*name="username"[^>]*>', form).group(0)
        held = re.search(r'maxlength="(\d+)"', field)
        self.assertTrue(held is None or int(held.group(1)) >= len(email), field)
        signed_in = browser.post(way_back.path, {"username": email, "password": PASSWORD, "next": ""})
        self.assertEqual(signed_in.status_code, 302, signed_in.content[:400])
        self.assertEqual(self.signed_in_as(browser), holder.pk)


@people_settings()
class Test_TeamSSOLoginHint(SSOLoginMixin, TestCase):
    def authorize_hint(self, query):
        started = self.client_for(None).get("/sso/start/%s" % self.connection.public_id, query)
        self.assertEqual(started.status_code, 302, started.content[:400])
        return parse_qs(urlsplit(started["Location"]).query).get("login_hint")

    def provider_hint(self, browser, address):
        started = browser.get(address)
        self.assertEqual(started.status_code, 302, started.content[:400])
        return parse_qs(urlsplit(started["Location"]).query).get("login_hint")

    def hint_by_each_way(self, email):
        """The login_hint the provider is sent when email is typed on the web (/sso/find) and when an app posts it
        (/api/sso/start), in that order; None for a way that sends none, whatever stopped it."""
        browser = self.client_for(None)
        found = browser.post("/sso/find", {"email": email})
        by_web = self.provider_hint(browser, found["Location"]) if found.status_code == 302 else None
        status, answer = self.app_start(email=email)
        by_app = None
        if answer["code"] == 1:
            url = urlsplit(answer["url"])
            by_app = self.provider_hint(self.client_for(None), url.path + "?" + url.query)
        return [by_web, by_app]

    def test_the_hint_reaches_the_provider_bounded_and_never_says_who_signs_in(self):
        self.assertEqual(self.hint_by_each_way(" kim@harbor.example "), [["kim@harbor.example"]] * 2)
        # A line break, a carriage return, more than 254 characters or an unprintable character never reach the
        # provider by either way in, whichever check stops them first.
        for email in (
            "kim@harbor.example\nX-Other: 1",
            "kim@\rharbor.example",
            "k" * 250 + "@harbor.example",
            "k\x7fim@harbor.example",
        ):
            self.assertEqual(self.hint_by_each_way(email), [None, None], repr(email[:30]))
        # start reads no login_hint from its own address.
        for hint in ("kim@harbor.example", "kim@harbor.example\nX-Other: 1"):
            self.assertIsNone(self.authorize_hint({"purpose": "signin", "login_hint": hint}), repr(hint[:30]))
        browser = self.client_for(None)
        address = browser.post("/sso/find", {"email": "kim@harbor.example"})["Location"]
        landed = self.through_provider(browser, address, email="newcomer@harbor.example")
        self.assertEqual(self.authorize_query["login_hint"], ["kim@harbor.example"])
        self.assertEqual(landed.status_code, 302)
        made = User.objects.get(pk=self.signed_in_as(browser))
        self.assertEqual((made.username, made.email), ("newcomer", "newcomer@harbor.example"))
        self.assertFalse(User.objects.filter(email__iexact="kim@harbor.example").exists())
        # The app's hint is the email it posted, and nothing it opens later can change it.
        self.app_sign_in(app_email="Kim@Harbor.Example", url_extra="&login_hint=lee%40harbor.example")
        self.assertEqual(self.authorize_query["login_hint"], ["Kim@Harbor.Example"])

    def test_the_owners_test_sign_in_sends_no_hint(self):
        started = self.owner_browser.get(
            "/sso/start/%s" % self.connection.public_id,
            {"purpose": "test", "login_hint": "kim@harbor.example"},
        )
        self.assertNotIn("login_hint", parse_qs(urlsplit(started["Location"]).query))


@people_settings()
class Test_TeamSSOAppHandoff(SSOLoginMixin, TestCase):
    def test_an_app_sign_in_lands_on_the_apps_scheme_and_only_the_app_is_signed_in(self):
        holder = self.member_identity()
        browser, verifier, landed = self.app_sign_in()
        self.assertEqual(landed.status_code, 302)
        handoff = self.handoff_of(landed["Location"])
        for secret in (
            "harbor-code",
            self.authorize_query["state"][0],
            self.authorize_query["nonce"][0],
            browser.session.session_key,
            self.provider.token,
        ):
            self.assertNotIn(secret, landed["Location"])
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(listed_sessions(holder.pk), {})
        app, status, answer = self.complete(handoff, verifier)
        self.assertEqual((status, answer), (200, {"code": 1, "username": holder.username, "created": False}))
        self.assertEqual(self.signed_in_as(app), holder.pk)
        self.assertEqual(self.listed(holder), [("sso", self.team.pk)])
        self.assertIsNone(self.signed_in_as(browser))
        # Taken once.
        again, status, answer = self.complete(handoff, verifier)
        self.assertEqual((status, answer.get("reason")), (400, "expired"))
        self.assertIsNone(self.signed_in_as(again))

    def test_a_new_account_an_app_sign_in_makes_is_said_to_be_new(self):
        browser, verifier, landed = self.app_sign_in(email="newcomer@harbor.example")
        app, status, answer = self.complete(self.handoff_of(landed["Location"]), verifier)
        self.assertEqual(answer, {"code": 1, "username": "newcomer", "created": True})
        made = User.objects.get(username="newcomer")
        self.assertEqual(self.seat(made).status, TeamMember.STATUS_ACTIVE)
        self.assertIsNone(self.signed_in_as(browser))

    def test_a_handoff_finishes_once_only_with_its_own_starts_verifier_within_ten_minutes(self):
        self.member_identity()
        # No verifier, and a wrong one, each use the handoff up: the right one can't follow.
        for wrong in ("", "not-the-verifier"):
            _, verifier, landed = self.app_sign_in()
            handoff = self.handoff_of(landed["Location"])
            app, status, answer = self.complete(handoff, wrong)
            self.assertEqual((status, answer.get("reason")), (400, "bad_verifier"), wrong)
            self.assertIsNone(self.signed_in_as(app))
            app, status, answer = self.complete(handoff, verifier)
            self.assertEqual(answer.get("reason"), "expired", wrong)
            self.assertIsNone(self.signed_in_as(app))
        # Another start's verifier.
        _, first_verifier, first = self.app_sign_in()
        _, second_verifier, second = self.app_sign_in()
        app, status, answer = self.complete(self.handoff_of(first["Location"]), second_verifier)
        self.assertEqual(answer.get("reason"), "bad_verifier")
        self.assertIsNone(self.signed_in_as(app))
        # Ten minutes after landing.
        for later, done in ((social_auth.TTL + 5, "expired"), (social_auth.TTL - 60, None)):
            _, verifier, landed = self.app_sign_in()
            # apps/team/test_team_sso_login.py: the clock complete reads, alone, so the cache keeps its own time.
            with patch("apps.api.sso.time") as clock:
                clock.time.return_value = time.time() + later
                app, status, answer = self.complete(self.handoff_of(landed["Location"]), verifier)
            self.assertEqual(answer.get("reason"), done, later)
            self.assertEqual(self.signed_in_as(app) is None, done is not None, later)

    def test_the_landing_scheme_is_the_platform_the_app_started_with_whatever_comes_later(self):
        self.member_identity()
        for platform, scheme in (
            ("ios", "newsblur-auth"),
            ("android", "newsblur-auth-android"),
            ("android-alpha", "newsblur-auth-android-alpha"),
        ):
            other = "ios" if platform != "ios" else "android"
            browser = self.client_for(None)
            verifier, challenge = self.verifier_pair()
            status, answer = self.app_start(platform=platform, challenge=challenge)
            url = urlsplit(answer["url"])
            landed = self.through_provider(
                browser,
                url.path + "?" + url.query + "&platform=%s&purpose=test&next=https://evil.example/" % other,
                finish_extra="&platform=%s&app=%s" % (other, other),
                finish_headers={"HTTP_USER_AGENT": "NewsBlur %s App" % other, "HTTP_X_PLATFORM": other},
            )
            app, status, done = self.complete(self.handoff_of(landed["Location"], scheme), verifier)
            self.assertEqual(done["code"], 1, platform)

    def test_an_app_start_refuses_an_unknown_platform_or_a_challenge_that_isnt_one(self):
        for platform in ("windows", "", "IOS", "newsblur-auth"):
            status, answer = self.app_start(platform=platform)
            self.assertEqual(
                (status, answer["code"], answer.get("reason")), (400, -1, "bad_platform"), platform
            )
        for challenge in ("a" * 63, "A" * 64, "g" * 64, "a" * 65):
            status, answer = self.app_start(challenge=challenge)
            self.assertEqual((status, answer["reason"]), (400, "bad_challenge"), challenge)

    def test_a_browser_sign_in_never_becomes_an_app_landing_by_a_later_parameter(self):
        holder = self.member_identity()
        status, started = self.app_start()
        app_token = parse_qs(urlsplit(started["url"]).query)["app"][0]
        browser = self.client_for(None)
        address = "/sso/start/%s?%s" % (
            self.connection.public_id,
            urlencode({"purpose": "signin", "platform": "ios", "challenge": "a" * 64}),
        )
        landed = self.through_provider(browser, address, finish_extra="&" + urlencode({"app": app_token}))
        self.assertEqual((landed.status_code, landed["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)

    def test_complete_signs_in_nobody_removed_turned_off_or_whose_team_lost_single_sign_on_since_landing(
        self,
    ):
        handoffs = {}
        for name in ("harborremoved", "harboroff", "harborgate"):
            self.member_identity(name, subject="subject-%s" % name)
            handoffs[name] = self.app_sign_in(sub="subject-%s" % name)[1:]
        TeamMember.objects.filter(team=self.team, user__username="harborremoved").update(
            status=TeamMember.STATUS_REMOVED, departure=TeamMember.DEPARTURE_REMOVED
        )
        User.objects.filter(username="harboroff").update(is_active=False)
        for name in ("harborremoved", "harboroff", "harborgate"):
            if name == "harborgate":
                Team.objects.filter(pk=self.team.pk).update(plan=Team.PLAN_TEAM)
            verifier, landed = handoffs[name]
            app, status, answer = self.complete(self.handoff_of(landed["Location"]), verifier)
            self.assertEqual((status, answer.get("reason")), (403, "not_allowed"), name)
            self.assertIsNone(self.signed_in_as(app), name)
            self.assertEqual(listed_sessions(User.objects.get(username=name).pk), {}, name)


@people_settings()
class Test_TeamSSOAppSecondSteps(SSOLoginMixin, TestCase):
    def test_an_app_sign_in_proven_by_password_and_joined_ends_on_the_apps_scheme(self):
        holder = self.holder()
        browser, verifier, page = self.app_sign_in()
        self.assert_template(page, "team/sso_prove.html")
        self.assertEqual(self.landing(self.link_href(page, "NB-sso-app-cancel")), {"reason": ["cancelled"]})
        asked = self.prove(browser, page, PASSWORD)
        self.assert_template(asked, "team/sso_join.html")
        self.assertIsNone(self.signed_in_as(browser))
        not_now = self.link_href(asked, "NB-static-card-altlink")
        joined = self.press_join(browser, asked)
        self.assertEqual(joined.status_code, 302)
        self.assertEqual(joined["Location"], not_now)
        self.assertEqual(self.seat(holder).status, TeamMember.STATUS_ACTIVE)
        app, status, answer = self.complete(self.handoff_of(joined["Location"]), verifier)
        self.assertEqual(answer, {"code": 1, "username": holder.username, "created": False})
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.listed(holder), [("sso", self.team.pk)])

    def test_an_app_sign_in_proven_by_a_mailed_link_ends_on_the_apps_scheme(self):
        holder = self.holder()
        browser, verifier, page = self.app_sign_in(platform="android")
        sent = browser.post("/sso/link/mail", {"link": self.form_value(page, "link")})
        self.assertEqual(self.page_reason(sent), "mail_sent")
        path = re.search(r"/sso/link/mail/[A-Za-z0-9_-]+", mail.outbox[-1].body).group(0)
        asked = self.committed(lambda: browser.get(path))
        self.assert_template(asked, "team/sso_join.html")
        not_now = self.link_href(asked, "NB-static-card-altlink")
        app, status, answer = self.complete(self.handoff_of(not_now, "newsblur-auth-android"), verifier)
        self.assertEqual(answer["username"], holder.username)
        self.assertIsNone(self.seat(holder))
        self.assertIsNone(self.signed_in_as(browser))

    def test_an_app_sign_in_linked_by_the_browsers_own_session_ends_on_the_apps_scheme(self):
        kim = self.person("harborkim", email="kim@outside.example")
        browser = self.client_for(kim)
        browser.get("/sso")
        session_key = browser.session.session_key
        _, verifier, page = self.app_sign_in(browser=browser, email="kim@outside.example")
        self.assert_template(page, "team/sso_link_session.html")
        self.assertEqual(
            self.landing(self.link_href(page, "NB-static-card-altlink")), {"reason": ["cancelled"]}
        )
        linked = self.committed(
            lambda: browser.post("/sso/link/session", {"link": self.form_value(page, "link")})
        )
        self.assertEqual(self.page_reason(linked), "ask_for_invite")
        handoff = self.handoff_of(self.link_href(linked, "NB-sso-continue"))
        app, status, answer = self.complete(handoff, verifier)
        self.assertEqual(answer["username"], "harborkim")
        self.assertEqual(self.signed_in_as(app), kim.pk)
        # The browser is still signed in as it was, in the same session.
        self.assertEqual((self.signed_in_as(browser), browser.session.session_key), (kim.pk, session_key))

    def test_an_apps_join_step_works_only_in_the_browser_that_showed_it(self):
        holder = self.holder()
        browser, verifier, page = self.app_sign_in()
        asked = self.prove(browser, page, PASSWORD)
        elsewhere = self.client_for(holder)
        refused = self.committed(
            lambda: elsewhere.post("/sso/join", {"join": self.form_value(asked, "join")})
        )
        self.assertEqual(self.page_reason(refused), "other_browser")
        self.assertEqual(self.landing(self.link_href(refused, "NB-sso-app-return")), {"reason": ["expired"]})
        self.assertIsNone(self.seat(holder))


@people_settings()
class Test_TeamSSOStartedAtProvider(SSOLoginMixin, TestCase):
    def launcher(self, next_path=None):
        address = "/sso/start/%s" % self.connection.public_id
        return address + ("?" + urlencode({"next": next_path}) if next_path is not None else "")

    def test_a_sign_in_started_at_the_provider_signs_in_and_goes_to_next_on_this_site(self):
        holder = self.member_identity()
        for next_path, landed in (
            ("/?next=team", "/?next=team"),
            (None, "/"),
            ("https://evil.example/", "/"),
        ):
            browser = self.client_for(None)
            done = self.through_provider(browser, self.launcher(next_path))
            self.assertEqual((done.status_code, done["Location"]), (302, landed), next_path)
            self.assertEqual(self.signed_in_as(browser), holder.pk)
        # The account already signed in here simply lands.
        same = self.client_for(holder)
        self.assertEqual(self.through_provider(same, self.launcher()).status_code, 302)

    def test_it_asks_before_changing_the_account_signed_in_and_staying_changes_nothing(self):
        holder = self.member_identity()
        bob = self.person("harborbob")
        browser = self.client_for(bob)
        first = self.through_provider(browser, self.launcher("/?next=team"))
        self.assert_template(first, "team/sso_switch.html")
        self.assertIn(bob.username, first.content.decode("utf-8"))
        self.assertIn(holder.username, first.content.decode("utf-8"))
        # Its button in another session of the same account does nothing.
        other = self.client_for(bob)
        refused = other.post("/sso/switch", {"switch": self.form_value(first, "switch")})
        self.assertEqual(self.page_reason(refused), "account_changed")
        self.assertEqual(self.signed_in_as(other), bob.pk)
        second = self.through_provider(browser, self.launcher("/?next=team"))
        # Staying is a plain link to next: asking changed nothing, and there is nothing to undo.
        self.assertEqual(self.link_href(second, "NB-sso-stay"), "/?next=team")
        self.assertEqual(self.signed_in_as(browser), bob.pk)
        self.assertEqual(listed_sessions(holder.pk), {})
        switched = self.committed(
            lambda: browser.post("/sso/switch", {"switch": self.form_value(second, "switch")})
        )
        self.assertEqual((switched.status_code, switched["Location"]), (302, "/?next=team"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        self.assertEqual(self.listed(holder), [("sso", self.team.pk)])
        for used in (second, first):
            again = browser.post("/sso/switch", {"switch": self.form_value(used, "switch")})
            self.assertEqual(self.page_reason(again), "link_expired")
            self.assertEqual(self.signed_in_as(browser), holder.pk)

    def test_a_sign_in_started_on_newsblur_asks_the_same_before_changing_the_account_signed_in(self):
        holder = self.member_identity()
        bob = self.person("harborbob")
        address = "/sso/start/%s?%s" % (
            self.connection.public_id,
            urlencode({"purpose": "signin", "next": "/?next=team"}),
        )
        browser = self.client_for(bob)
        asked = self.through_provider(browser, address)
        self.assert_template(asked, "team/sso_switch.html")
        self.assertEqual(self.signed_in_as(browser), bob.pk)
        self.assertEqual(listed_sessions(holder.pk), {})
        switched = self.committed(
            lambda: browser.post("/sso/switch", {"switch": self.form_value(asked, "switch")})
        )
        self.assertEqual((switched.status_code, switched["Location"]), (302, "/?next=team"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        # Signed out, or signed in as that account already: no question.
        for browser in (self.client_for(None), self.client_for(holder)):
            landed = self.through_provider(browser, address)
            self.assertEqual((landed.status_code, landed["Location"]), (302, "/?next=team"))
            self.assertEqual(self.signed_in_as(browser), holder.pk)


@people_settings()
class Test_TeamSSOFindKeepsTheEmailOutOfAddresses(SSOLoginMixin, TestCase):
    def find(self, email, next_path=None, browser=None):
        """The address /sso/find sends the browser on to for email."""
        data = {"email": email}
        if next_path is not None:
            data["next"] = next_path
        found = (browser or self.client_for(None)).post("/sso/find", data)
        self.assertEqual(found.status_code, 302, found.content[:400])
        return found["Location"]

    def started_hint(self, address, later=0):
        """address opened in a new browser, later seconds from now by start's clock alone: a sign in must start at the
        provider. Returns the login_hint the provider was sent, or None."""
        with patch("apps.team.sso_signin.time") as clock:
            clock.time.return_value = time.time() + later
            started = self.client_for(None).get(address)
        self.assertEqual(started.status_code, 302, started.content[:400])
        sent = urlsplit(started["Location"])
        self.assertEqual("%s://%s" % (sent.scheme, sent.netloc), ISSUER)
        return parse_qs(sent.query).get("login_hint")

    def test_the_work_email_is_kept_out_of_the_sites_own_addresses_and_still_reaches_the_provider(self):
        holder = self.member_identity()
        browser = self.client_for(None)
        location = self.find(" Zq7.Reader+news@Harbor.Example ", "/?next=team", browser=browser)
        address = urlsplit(location)
        self.assertEqual(address.path, "/sso/start/%s" % self.connection.public_id)
        self.assertEqual(sorted(parse_qs(address.query)), ["find", "purpose"])
        written = location.lower()
        for part in (
            "zq7.reader+news@harbor.example",
            "zq7.reader+news",
            "zq7.reader",
            "harbor.example",
            "@",
        ):
            for form in (part, quote(part, safe=""), quote(quote(part, safe=""), safe="")):
                self.assertNotIn(form.lower(), written, form)
        # The provider is sent the hint, trimmed, and the sign in lands on next.
        landed = self.through_provider(browser, location)
        self.assertEqual(self.authorize_query["login_hint"], ["Zq7.Reader+news@Harbor.Example"])
        self.assertEqual((landed.status_code, landed["Location"]), (302, "/?next=team"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)

    def test_finds_record_works_once_for_ten_minutes_at_its_own_team_and_else_the_sign_in_starts_without_a_hint(
        self,
    ):
        holder = self.member_identity()
        self.saved(team=self.other_team)
        email = "zq7reader@%s" % DOMAIN
        location = self.find(email, "/?next=team")
        self.assertEqual(self.started_hint(location, later=social_auth.TTL - 60), [email])
        # Used: the sign in still starts and finishes, with no hint and without the record's next.
        self.assertIsNone(self.started_hint(location))
        browser = self.client_for(None)
        landed = self.through_provider(browser, location)
        self.assertNotIn("login_hint", self.authorize_query)
        self.assertEqual((landed.status_code, landed["Location"]), (302, "/"))
        self.assertEqual(self.signed_in_as(browser), holder.pk)
        # Ten minutes on.
        self.assertIsNone(self.started_hint(self.find(email), later=social_auth.TTL + 5))
        # Made up.
        made_up = {"purpose": "signin", "find": secrets.token_urlsafe(32)}
        self.assertIsNone(
            self.started_hint("/sso/start/%s?%s" % (self.connection.public_id, urlencode(made_up)))
        )
        # Found for Bayport, opened at Harbor's address.
        bayport = urlsplit(self.find("zq7reader@%s" % OTHER_DOMAIN))
        self.assertIsNone(self.started_hint("/sso/start/%s?%s" % (self.connection.public_id, bayport.query)))


@people_settings()
class Test_TeamSSOAppMarkEndsWithItsSignIn(SSOLoginMixin, TestCase):
    def offers_the_app(self, page):
        """Whether a refusal page offers "Return to the app"."""
        return "NB-sso-app-return" in page.content.decode("utf-8")

    def test_once_an_app_sign_in_hands_off_this_browsers_web_refusals_offer_no_way_back_to_the_app(self):
        self.member_identity()
        browser, _, landed = self.app_sign_in()
        self.handoff_of(landed["Location"])
        self.rate_limit.return_value = True
        limited = browser.get("/sso/start/%s" % self.connection.public_id, {"purpose": "signin"})
        self.rate_limit.return_value = False
        refusals = [("rate_limited", limited)]
        # A join step, a question before switching and a session link, each expired: their records are gone.
        for path, field in (("/sso/join", "join"), ("/sso/switch", "switch"), ("/sso/link/session", "link")):
            refusals.append(("link_expired", browser.post(path, {field: secrets.token_urlsafe(32)})))
        for reason, page in refusals:
            self.assertEqual(self.page_reason(page), reason)
            self.assertFalse(self.offers_the_app(page), page.request["PATH_INFO"])

    def test_an_app_sign_in_under_way_offers_the_way_back_and_this_browsers_own_sign_in_steps_never_do(self):
        self.member_identity()
        prover = self.holder("harborprover", email="harborprover@%s" % DOMAIN)
        self.holder("harborappprover", email="harborappprover@%s" % DOMAIN)
        browser = self.client_for(None)
        # This browser's own sign ins: one proven by password that reaches its join step, then one that asks before
        # switching accounts.
        proving = self.sign_in_through(browser, sub="subject-prover", email=prover.email)
        joining = self.prove(browser, proving, PASSWORD)
        self.assert_template(joining, "team/sso_join.html")
        switching = self.sign_in_through(browser)
        self.assert_template(switching, "team/sso_switch.html")
        # Another account signs in here, then an app's sign in starts in this browser and waits for a password.
        browser.force_login(self.person("harborbob"))
        _, _, asked = self.app_sign_in(
            browser=browser, sub="subject-appprover", email="harborappprover@%s" % DOMAIN
        )
        self.assert_template(asked, "team/sso_prove.html")
        self.rate_limit.return_value = True
        limited = browser.post("/sso/link", {"link": self.form_value(asked, "link"), "password": PASSWORD})
        self.rate_limit.return_value = False
        self.assertEqual(self.page_reason(limited), "rate_limited")
        self.assertEqual(self.landing(self.link_href(limited, "NB-sso-app-return")), {"reason": ["refused"]})
        for path, field, page in (("/sso/join", "join", joining), ("/sso/switch", "switch", switching)):
            refused = browser.post(path, {field: self.form_value(page, field)})
            self.assertEqual(self.page_reason(refused), "account_changed", path)
            self.assertFalse(self.offers_the_app(refused), path)

    def refused_without_a_record(self, browser):
        """A step refused before it reads a record of its own (Join on a join step whose record is gone), in browser."""
        page = browser.post("/sso/join", {"join": secrets.token_urlsafe(32)})
        self.assertEqual(self.page_reason(page), "link_expired")
        return page

    def way_out(self, browser, page, css_class):
        """The way out of page to the app, which must lead through this site, followed in browser: where it lands."""
        href = self.raw_href(page, css_class)
        self.assertTrue(href.startswith("/sso/return?"), href)
        landed = browser.get(href)
        self.assertEqual(landed.status_code, 302, landed.content[:400])
        return landed["Location"]

    def test_a_browsers_rate_limited_start_offers_no_app_whose_sign_in_ended_without_a_handoff(self):
        # An app's sign in that asks for a password, which the person leaves by closing the app's sheet: nothing the
        # server sees, so nothing ended its mark in this browser.
        self.holder()
        browser, _, asked = self.app_sign_in()
        self.assert_template(asked, "team/sso_prove.html")
        _, answer = self.app_start()
        self.assertEqual(answer["code"], 1, answer)
        address = urlsplit(answer["url"])
        self.rate_limit.return_value = True
        app_start = browser.get(address.path + "?" + address.query)
        browser_start = browser.get("/sso/start/%s" % self.connection.public_id, {"purpose": "signin"})
        self.rate_limit.return_value = False
        # An app's own start, rate limited, still offers the way back to the app.
        self.assertEqual(self.page_reason(app_start), "rate_limited")
        self.assertEqual(
            self.landing(self.way_out(browser, app_start, "NB-sso-app-return")), {"reason": ["refused"]}
        )
        # A browser's own start offers none.
        self.assertEqual(self.page_reason(browser_start), "rate_limited")
        self.assertFalse(self.offers_the_app(browser_start))

    def test_an_apps_join_step_refused_before_its_record_is_read_still_offers_the_way_back(self):
        self.holder()
        browser, _, page = self.app_sign_in()
        asked = self.prove(browser, page, PASSWORD)
        self.assert_template(asked, "team/sso_join.html")
        self.rate_limit.return_value = True
        limited = browser.post("/sso/join", {"join": self.form_value(asked, "join")})
        self.rate_limit.return_value = False
        # The join step's record gone, as ten minutes on or once used: one nobody kept reads the same.
        expired = self.refused_without_a_record(browser)
        self.assertEqual(self.page_reason(limited), "rate_limited")
        for page, word in ((limited, "refused"), (expired, "expired")):
            self.assertTrue(self.offers_the_app(page), word)
            self.assertEqual(
                self.landing(self.way_out(browser, page, "NB-sso-app-return")), {"reason": [word]}
            )

    def test_every_way_out_of_an_apps_page_passes_through_this_site_and_ends_the_mark(self):
        holder = self.holder()

        def join_step():
            browser, verifier, page = self.app_sign_in()
            return browser, verifier, self.prove(browser, page, PASSWORD)

        def join_refused():
            browser, verifier, page = self.app_sign_in()
            self.assert_template(page, "team/sso_join.html")
            full = self.team.members.filter(status=TeamMember.STATUS_ACTIVE).count()
            Team.objects.filter(pk=self.team.pk).update(seat_limit=full)
            refused = self.press_join(browser, page)
            Team.objects.filter(pk=self.team.pk).update(seat_limit=Team.DEFAULT_SEAT_LIMIT)
            self.assertEqual(self.page_reason(refused), "seat_limit")
            return browser, verifier, refused

        def notice():
            bayport = self.person("harborbayport", email="harborbayport@%s" % OTHER_DOMAIN)
            self.add_member(self.other_team, bayport)
            TeamIdentity.objects.create(
                team=self.team, issuer=ISSUER, subject="subject-bayport", user=bayport
            )
            return self.app_sign_in(sub="subject-bayport")

        def refusal():
            gone = self.member_identity("harborgone", subject="subject-gone")
            TeamMember.objects.filter(team=self.team, user=gone).update(
                status=TeamMember.STATUS_REMOVED, departure=TeamMember.DEPARTURE_REMOVED
            )
            return self.app_sign_in(sub="subject-gone")

        def proof():
            self.holder("harborcancel", email="harborcancel@%s" % DOMAIN)
            return self.app_sign_in(sub="subject-cancel", email="harborcancel@%s" % DOMAIN)

        def session_link():
            browser = self.client_for(self.person("harborkim", email="kim@outside.example"))
            browser.get("/sso")
            return self.app_sign_in(browser=browser, sub="subject-kim", email="kim@outside.example")

        for way, page_of, template, css_class, landing in (
            (
                '"Not now" on the join step',
                join_step,
                "team/sso_join.html",
                "NB-static-card-altlink",
                "handoff",
            ),
            (
                '"Continue" once Join is refused',
                join_refused,
                "team/sso_signin.html",
                "NB-sso-continue",
                "handoff",
            ),
            ('"Continue" on the notice', notice, "team/sso_signin.html", "NB-sso-continue", "handoff"),
            (
                '"Return to the app" on a refusal',
                refusal,
                "team/sso_signin.html",
                "NB-sso-app-return",
                "refused",
            ),
            ('"Cancel" on the proof', proof, "team/sso_prove.html", "NB-sso-app-cancel", "cancelled"),
            (
                '"Not now" on the session link',
                session_link,
                "team/sso_link_session.html",
                "NB-static-card-altlink",
                "cancelled",
            ),
        ):
            with self.subTest(way=way):
                browser, verifier, page = page_of()
                self.assert_template(page, template)
                # While the page is open, the mark is there.
                self.assertTrue(self.offers_the_app(self.refused_without_a_record(browser)))
                landed = self.landing(self.way_out(browser, page, css_class))
                if landing == "handoff":
                    self.assertEqual(sorted(landed), ["handoff"])
                    _, status, answer = self.complete(landed["handoff"][0], verifier)
                    self.assertEqual(answer["code"], 1, answer)
                else:
                    self.assertEqual(landed, {"reason": [landing]})
                self.assertFalse(self.offers_the_app(self.refused_without_a_record(browser)))
        # Join, the join step's other way on, lands on the app and ends the mark too.
        browser, verifier, page = self.app_sign_in()
        self.assert_template(page, "team/sso_join.html")
        self.assertTrue(self.offers_the_app(self.refused_without_a_record(browser)))
        joined = self.press_join(browser, page)
        _, status, answer = self.complete(self.handoff_of(joined["Location"]), verifier)
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(self.seat(holder).status, TeamMember.STATUS_ACTIVE)
        self.assertFalse(self.offers_the_app(self.refused_without_a_record(browser)))

    def test_the_way_out_goes_only_to_a_scheme_kept_here_and_changes_nothing_without_a_mark(self):
        gone = self.member_identity("harborgone", subject="subject-gone")
        TeamMember.objects.filter(team=self.team, user=gone).update(
            status=TeamMember.STATUS_REMOVED, departure=TeamMember.DEPARTURE_REMOVED
        )
        browser, _, refused = self.app_sign_in(sub="subject-gone")
        href = self.raw_href(refused, "NB-sso-app-return")
        self.assertTrue(href.startswith("/sso/return?"), href)
        asked_for = {"platform": "android", "scheme": "https", "reason": "cancelled", "handoff": "made-up"}
        landed = browser.get(href + "&" + urlencode(asked_for))
        self.assertEqual(self.landing(landed["Location"]), {"reason": ["refused"]})
        # A key nobody kept, in a browser an android app's sign in marked: that app's scheme, the sign in expired.
        self.holder()
        android, _, asked = self.app_sign_in(platform="android")
        self.assert_template(asked, "team/sso_prove.html")
        made_up = "/sso/return?" + urlencode({"landing": secrets.token_urlsafe(32), "platform": "ios"})
        landed = android.get(made_up)
        self.assertEqual(self.landing(landed["Location"], "newsblur-auth-android"), {"reason": ["expired"]})
        self.assertFalse(self.offers_the_app(self.refused_without_a_record(android)))
        # A browser with no mark: no landing, and no session written.
        stranger = self.client_for(None)
        page = stranger.get(made_up)
        self.assertEqual((page.status_code, self.page_reason(page)), (400, "link_expired"))
        self.assertFalse(page.has_header("Location"))
        self.assertFalse(self.offers_the_app(page))
        self.assertNotIn(settings.SESSION_COOKIE_NAME, page.cookies)
        # Two apps' sign ins in one browser: the way out of the first, an android app's, keeps the mark of the second,
        # an iOS app's started since.
        both = self.client_for(None)
        _, _, first = self.app_sign_in(browser=both, platform="android")
        _, _, second = self.app_sign_in(browser=both)
        for page in (first, second):
            self.assert_template(page, "team/sso_prove.html")
        landed = self.way_out(both, first, "NB-sso-app-cancel")
        self.assertEqual(self.landing(landed, "newsblur-auth-android"), {"reason": ["cancelled"]})
        refused = self.refused_without_a_record(both)
        self.assertEqual(
            self.landing(self.way_out(both, refused, "NB-sso-app-return")), {"reason": ["expired"]}
        )


@people_settings()
class Test_TeamSSOLoginRateLimit(SSOLoginMixin, TestCase):
    def test_find_and_both_app_steps_are_rate_limited_by_address(self):
        self.rate_limit.side_effect = RATE_LIMITED
        for _ in range(30):
            self.assertEqual(
                self.client_for(None).post("/sso/find", {"email": "a@nowhere.example"}).status_code, 200
            )
        page = self.client_for(None).post("/sso/find", {"email": "a@nowhere.example"})
        self.assertEqual((page.status_code, self.page_reason(page)), (429, "rate_limited"))
        status, answer = self.app_start()
        self.assertEqual((status, answer.get("reason")), (429, "rate_limited"))
        _, status, answer = self.complete("anything", "anything")
        self.assertEqual((status, answer.get("reason")), (429, "rate_limited"))


@people_settings()
class Test_TeamSSOLoginCost(SSOLoginMixin, TestCase):
    def test_an_ordinary_signed_in_request_runs_none_of_this(self):
        reader = self.person("harbornoteam")
        browser = self.client_for(reader)
        self.rate_limit.reset_mock()
        with CaptureQueriesContext(connection) as captured:
            self.assertEqual(browser.get("/reader/feeds").status_code, 200)
        touched = [
            query["sql"]
            for query in captured.captured_queries
            if any(
                table in query["sql"]
                for table in ("team_teamssoconnection", "team_teamdomain", "team_teamidentity")
            )
        ]
        self.assertEqual(touched, [])
        self.assertEqual(self.rate_limit.call_count, 0)
