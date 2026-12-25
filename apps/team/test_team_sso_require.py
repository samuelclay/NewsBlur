"""Require single sign-on (apps/team/sso_require.py turns it on and off; apps/team/sso_policy.py sign_in_refusal is its
rule at every door; apps/profile/session_index.py sign_in is the backstop no door can miss). Every door is walked
through its real view: the password doors on the web and in the apps, the signup forms' existing username path, Apple
and Google in the apps and on the web, the autologin and unsubscribe links, forgot password, staff and the development
sign in, single sign-on through the team's own provider and through another team's, and the new proof by username and
password for a sign in whose provider email names no account. The provider is the one apps/team/test_team_sso_oidc.py
stands in for, Apple and Google are stood in for as apps/profile/test_session_index.py has them, and no test reaches the
network, sends real mail or queues a real task.

Ways this can fail, listed before the code (the brief's list, the worst first):
- a covered teammate gets a session by any door but single sign-on through their own team (each door, and sign_in
  called directly with every method);
- the team's owner, staff, or anyone not covered (no team, Premium Team, the switch off, a team no longer active) is
  refused anything, or the owner loses a session when it is turned on;
- a wrong password reads differently for a covered account, or the team's sentence shows before the password is right;
  a reset mail goes to a covered teammate; forgot password answers a covered email differently from another account's;
- it turns on with no verified domain, no provider, no test that worked in 30 days, a test whose email wouldn't count,
  or a failing provider; a manager, a member or a Premium Team turns it on or off;
- turning it on leaves a covered teammate's password, Apple or autologin session open on the web or in an app; ends a
  session single sign-on made, the owner's, an OAuth grant, or someone's on another team;
- the provider or the last verified domain is removed while it is on; a provider whose settings change turns it off;
- the username and password proof links for a wrong password, tells a real username from a made up one, works twice,
  from another browser or after ten minutes, isn't counted, gives or offers a seat, or signs in someone a manager
  removed;
- someone who joins a team that requires it keeps signing in with a password afterwards;
- someone who takes a seat on a team that requires it (by an invite on the web or in an app, or at single sign-on's join
  step in a browser or an app's sign in) keeps another session single sign-on didn't make, or loses the session they
  joined in or one single sign-on made; a join to a team that doesn't require it, the owner's, a staff account's, or one
  refused or rolled back signs anything out, or anything is signed out before the join commits;
- a join to a team that doesn't require it reads or writes anything more than before;
- a covered teammate gets a new grant from a connected app's password grant, or a grant made before stops working, or
  another grant type asks the rule;
- a staff account holding a seat on a team that requires it is refused anywhere, Django's admin login included;
- something in apps/ or utils/ besides sign_in calls Django's login, so a door could make a session past the backstop;
- a signed in request, or a sign in by an account that isn't Premium Pro, makes any added query or Redis command."""

import ast
import datetime
import hashlib
import html
import re
import time
from collections import Counter
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlparse

import redis
from django.conf import settings
from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.sessions.middleware import SessionMiddleware
from django.core import mail
from django.db import connection, transaction
from django.test import (
    Client,
    RequestFactory,
    SimpleTestCase,
    TestCase,
    override_settings,
)
from django.test.utils import CaptureQueriesContext
from django.utils.html import escape
from oauth2_provider.models import AccessToken, Application

from apps.api import social_auth
from apps.profile import web_social_auth
from apps.profile.models import Profile, SocialIdentity
from apps.profile.session_index import (
    SignInRefused,
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
    sign_in,
)
from apps.team import sso_policy, sso_require, sso_signin
from apps.team.models import (
    Team,
    TeamActivity,
    TeamDomain,
    TeamIdentity,
    TeamMember,
    TeamProGrant,
    TeamSSOConnection,
)
from apps.team.sso_policy import SignInRefusal
from apps.team.test_team_sso_oidc import ISSUER, SUBJECT, sso_settings
from apps.team.test_team_sso_people import SSOPeopleMixin

# apps/team/test_team_sso_require.py: the block of ids these tests give accounts, teams, connections, domains and
# identities, which nobody else's tests use.
REQUIRE_TEST_IDS = (
    ("auth_user", 964000),
    ("team_team", 964000),
    ("team_teamssoconnection", 964000),
    ("team_teamdomain", 964000),
    ("team_teamidentity", 964000),
)
FIRST_ID = 964000
LAST_ID = 964999
# apps/team/test_team_sso_oidc.py SSOOidcMixin.person gives every account this password.
PASSWORD = "password"
APP_USER_AGENT = "NewsBlur iPhone App v13.1"
CSRF_TOKEN = re.compile(r'name="csrfmiddlewaretoken" value="[^"]*"')
# templates/accounts/social_buttons.html: the "Sign in with single sign-on" row every login and signup form offers
# everyone, and the address it leads to.
SSO_ROW = re.compile(r'(?s)<a href="([^"]*)" class="NB-social-signin-button NB-social-signin-sso">.*?</a>')


def require_settings():
    """apps/team/test_team_sso_oidc.py sso_settings (the test's own cache and channel key), with signup's and Apple's
    and Google's settings as apps/profile/test_session_index.py has them."""
    return sso_settings(
        AUTO_ENABLE_NEW_USERS=True,
        AUTO_PREMIUM_NEW_USERS=False,
        ENFORCE_SIGNUP_CAPTCHA=False,
        SOCIAL_WEB_ENABLED=True,
        SOCIAL_GOOGLE_CLIENT_ID="google-client",
        SOCIAL_GOOGLE_CLIENT_SECRET="stand-in",
        SOCIAL_APPLE_WEB_CLIENT_ID="com.newsblur.web",
        SOCIAL_APPLE_TEAM_ID="team",
        SOCIAL_APPLE_KEY_ID="key",
        SOCIAL_APPLE_PRIVATE_KEY_PATH="/not-a-real-key",
    )


class RequireMixin(SSOPeopleMixin):
    """apps/team/test_team_sso_require.py: Harbor Dispatch (Premium Team Enterprise) with its provider saved, a test
    that worked yesterday and harbor.example verified; its owner, manager and member on Premium Pro, as every teammate
    is. Every browser and app these tests make leaves no session behind."""

    test_ids = REQUIRE_TEST_IDS

    def setUp(self):
        self.clients_made = []
        super().setUp()
        self.addCleanup(self.forget_client_sessions)
        # apps/team/test_team_sso_require.py: a feed load after an hour away queues tasks for the dev broker
        # (apps/profile/middleware.py LastSeenMiddleware), which no test may reach.
        for target in ("apps.profile.tasks.CleanupUser.delay", "apps.team.tasks.TeamOwnerSeen.delay"):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.pro(self.owner, self.manager, self.member)
        TeamSSOConnection.objects.filter(pk=self.connection.pk).update(
            tested_date=datetime.datetime.now() - datetime.timedelta(days=1),
            tested_by=self.owner,
            tested_email="maya@harbor.example",
        )

    def client_for(self, user, app=False):
        client = Client(HTTP_USER_AGENT=APP_USER_AGENT if app else "Mozilla/5.0")
        if user:
            client.force_login(user)
        self.clients_made.append(client)
        return client

    def forget_client_sessions(self):
        for client in self.clients_made:
            cookie = client.cookies.get(settings.SESSION_COOKIE_NAME)
            if cookie and cookie.value:
                session_server().delete(cookie.value)

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def pro(self, *users):
        Profile.objects.filter(user__in=users).update(is_pro=True)

    def require(self, team=None, on=True):
        TeamSSOConnection.objects.filter(team=team or self.team).update(
            require_sso_date=datetime.datetime.now() if on else None,
            require_sso_by=self.owner if on else None,
        )

    def teammate(self, username, team=None, email=None):
        user = self.person(username, email=email)
        self.add_member(team or self.team, user)
        self.pro(user)
        return user

    def signed_in_as(self, client):
        user_id = client.session.get(SESSION_KEY)
        return int(user_id) if user_id else None

    def listed(self, user):
        return sorted(made["method"] for made in listed_sessions(user.pk).values())

    def expected(self, team=None, app=False):
        return SignInRefusal(team or self.team).message(app=app)

    # The doors, each as a browser or an app reaches it.
    def web_login(self, client, user, password=PASSWORD):
        return client.post("/reader/login", {"login-username": user.username, "login-password": password})

    def old_app_login(self, client, user, password=PASSWORD):
        return client.post(
            "/reader/login", {"login-username": user.username, "login-password": password, "api": "1"}
        ).json()

    def app_login(self, client, user, password=PASSWORD):
        return client.post("/api/login", {"username": user.username, "password": password}).json()

    def account_login(self, client, user, password=PASSWORD):
        return client.post("/account/login", {"username": user.username, "password": password, "next": "/"})

    def signup_as(self, client, path, user, password=PASSWORD):
        prefix = "" if path.startswith("/api") else "signup-"
        email = "%s-again@outside.example" % user.username
        data = {prefix + "username": user.username, prefix + "password": password, prefix + "email": email}
        data["next"] = "/"
        return client.post(path, data)

    def autologin(self, client, user, next_path=None):
        secret = Profile.objects.get(user=user).secret_token
        query = "?" + urlencode({"next": next_path}) if next_path is not None else ""
        return client.get("/reader/autologin/%s/%s/%s" % (user.username, secret, query))

    def social_identity(self, user, provider):
        identity = dict(provider=provider, subject="%s-%s" % (provider, user.pk), email=user.email)
        SocialIdentity.objects.create(user=user, **identity)
        return identity

    def app_provider(self, client, identity, **post):
        """The apps' last step of Apple and Google (/api/social/complete), with the ticket an app's start leaves (its
        platform), as apps/api/test_social_auth.py stands in for the providers."""
        ticket = social_auth.remember(
            "ticket",
            dict(challenge=hashlib.sha256(b"app-verifier").hexdigest(), identity=identity, platform="ios"),
        )
        return client.post("/api/social/complete", dict(ticket=ticket, verifier="app-verifier", **post))

    def web_provider(self, client, identity):
        """Apple or Google on the web from start to /account/social/continue, the provider's token exchange and signed
        answers stood in for as apps/profile/test_session_index.py has them."""
        provider = identity["provider"]
        started = client.post("/account/social/start", {"provider": provider})
        state = parse_qs(urlparse(started.url).query)["state"][0]
        send = client.post if provider == "apple" else client.get
        callback = send("/account/social/%s/callback" % provider, {"state": state, "code": "stand-in"})
        token_response = Mock()
        token_response.json.return_value = {"id_token": "stand-in"}
        with patch.object(web_social_auth.requests, "post", return_value=token_response), patch.object(
            social_auth, "verified_claims", return_value=identity
        ), patch.object(social_auth, "apple_client_secret", return_value="stand-in"), patch.object(
            social_auth, "verify_apple_exchange_token", return_value=None
        ):
            finished = client.get(callback.url)
        self.assertEqual(finished.url, "/account/social/continue")
        return client.get(finished.url)

    def password_application(self):
        """A connected app of the password grant type, its owner on Premium Pro so the app may be used
        (apps/oauth/access.py application_is_active)."""
        owner = self.person("passwordappowner")
        Profile.objects.filter(user=owner).update(
            is_pro=True, is_premium=True, is_premium_trial=False, premium_expire=None
        )
        return Application.objects.create(
            user=owner,
            name="Reader that asks for a password",
            client_type=Application.CLIENT_PUBLIC,
            authorization_grant_type=Application.GRANT_PASSWORD,
        )

    def password_grant(self, application, user, password=PASSWORD):
        return self.client_for(None, app=True).post(
            "/oauth/token/",
            {
                "grant_type": "password",
                "username": user.username,
                "password": password,
                "client_id": application.client_id,
                "scope": "read",
            },
        )

    def app_sso_sign_in(self, **claims):
        """An app's sign in through Harbor's provider (apps/api/sso.py start, then the system browser), the provider
        saying claims. Returns the browser and what finish answered."""
        challenge = hashlib.sha256(b"app-verifier").hexdigest()
        started = self.client_for(None, app=True).post(
            "/api/sso/start", {"email": "maya@harbor.example", "platform": "ios", "challenge": challenge}
        )
        address = urlparse(started.json()["url"])
        browser = self.client_for(None)
        opened = browser.get(address.path + "?" + address.query)
        sent = parse_qs(urlparse(opened["Location"]).query)
        self.provider.token = self.token(sent["nonce"][0], **claims)
        returned = browser.get("/sso/oidc/callback", {"state": sent["state"][0], "code": "harbor-code"})
        return browser, self.committed(lambda: browser.get(returned["Location"]))


@require_settings()
class Test_RequireSSOPasswordDoors(RequireMixin, TestCase):
    def test_a_covered_teammates_right_password_signs_in_nowhere_and_names_the_team(self):
        self.require()
        # The owner chose the team's name, so every page shows it escaped.
        Team.objects.filter(pk=self.team.pk).update(name="Harbor <b>Dispatch</b>")
        self.team.refresh_from_db()
        member = self.member
        web = self.client_for(None)
        page = self.web_login(web, member)
        self.assertIn(escape(self.expected()), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(web))

        old_app = self.client_for(None, app=True)
        self.assertEqual(
            self.old_app_login(old_app, member), {"code": -1, "message": self.expected(app=True)}
        )
        self.assertIsNone(self.signed_in_as(old_app))

        app = self.client_for(None, app=True)
        answer = self.app_login(app, member)
        self.assertEqual((answer["code"], answer["errors"]), (-1, {"__all__": [self.expected(app=True)]}))
        self.assertIsNone(self.signed_in_as(app))

        connected_apps = self.client_for(None)
        page = self.account_login(connected_apps, member)
        self.assertEqual(page.status_code, 200)
        self.assertIn(escape(self.expected()), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(connected_apps))

        for path in ("/reader/signup", "/account/signup", "/api/signup"):
            with self.subTest(path=path):
                client = self.client_for(None, app=path.startswith("/api"))
                response = self.signup_as(client, path, member)
                if path.startswith("/api"):
                    answer = response.json()
                    self.assertEqual(answer["code"], -1)
                    self.assertEqual(answer["errors"], {"__all__": [self.expected(app=True)]})
                else:
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(escape(self.expected()), response.content.decode("utf-8"))
                self.assertIsNone(self.signed_in_as(client))
        self.assertEqual(self.listed(member), [])
        self.assertEqual(User.objects.filter(username__iexact=member.username).count(), 1)

    def test_a_wrong_password_reads_the_same_for_a_covered_teammate_as_for_anyone(self):
        self.require()
        nobody_on_a_team = self.person("doorstranger")
        answers = {}
        for user in (self.member, nobody_on_a_team):
            web_page = self.web_login(self.client_for(None), user, password="wrong").content.decode("utf-8")
            account_page = self.account_login(self.client_for(None), user, password="wrong").content.decode(
                "utf-8"
            )
            signup_page = self.signup_as(self.client_for(None), "/reader/signup", user, password="wrong")
            answers[user.pk] = (
                self.old_app_login(self.client_for(None, app=True), user, password="wrong"),
                self.app_login(self.client_for(None, app=True), user, password="wrong"),
                self.signup_as(self.client_for(None, app=True), "/api/signup", user, password="wrong").json(),
                CSRF_TOKEN.sub("", account_page).replace(user.username, "USERNAME"),
                CSRF_TOKEN.sub("", signup_page.content.decode("utf-8")).replace(user.username, "USERNAME"),
            )
            for content in (web_page, account_page, signup_page.content.decode("utf-8")):
                self.assertNotIn(escape(self.team.name), content)
                # apps/team/test_team_sso_require.py: the form's own row to single sign-on is there for everyone,
                # leading to /sso with nothing but the form's next; past it, nothing on the page mentions single
                # sign-on.
                rows = [urlparse(html.unescape(row)) for row in SSO_ROW.findall(content)]
                self.assertTrue(rows)
                for row in rows:
                    self.assertEqual(row.path, "/sso")
                    self.assertLessEqual(set(parse_qs(row.query)), {"next"})
                self.assertNotIn("single sign-on", SSO_ROW.sub("", content))
        self.assertEqual(answers[self.member.pk], answers[nobody_on_a_team.pk])
        self.assertEqual(answers[self.member.pk][1]["code"], -1)
        self.assertEqual(self.listed(self.member), [])

    def test_the_owner_staff_and_everyone_not_covered_sign_in_by_password_as_before(self):
        self.require()
        staff_teammate = self.teammate("doorstaffmate")
        User.objects.filter(pk=staff_teammate.pk).update(is_staff=True)
        nobody_on_a_team = self.person("doornoteam")
        self.pro(nobody_on_a_team)
        premium_team_member = self.teammate("doorplain", team=self.plain_team)
        other_enterprise_member = self.teammate("doorbayport", team=self.other_team)
        for user in (
            self.owner,
            staff_teammate,
            nobody_on_a_team,
            premium_team_member,
            other_enterprise_member,
        ):
            with self.subTest(user=user.username):
                web = self.client_for(None)
                self.assertEqual(self.web_login(web, user).status_code, 302)
                self.assertEqual(self.signed_in_as(web), user.pk)
                self.assertEqual(self.app_login(self.client_for(None, app=True), user)["code"], 1)
                self.assertEqual(self.account_login(self.client_for(None), user).status_code, 302)
        self.assertEqual(self.listed(self.owner).count("password"), 3)
        # A staff account holding a seat on a team that requires it is never covered, so Django's admin login, which
        # takes staff alone, can't lock staff out either.
        admin = self.client_for(None)
        signed_in = admin.post(
            "/admin/login/?next=/admin/",
            {"username": staff_teammate.username, "password": PASSWORD, "next": "/admin/"},
        )
        self.assertEqual((signed_in.status_code, self.signed_in_as(admin)), (302, staff_teammate.pk))

    def test_a_team_no_longer_active_or_on_premium_team_covers_nobody_until_it_is_again(self):
        self.require()
        for change in ({"status": Team.STATUS_INACTIVE}, {"plan": Team.PLAN_TEAM}):
            with self.subTest(change=change):
                Team.objects.filter(pk=self.team.pk).update(**change)
                app = self.client_for(None, app=True)
                self.assertEqual(self.app_login(app, self.member)["code"], 1)
                Team.objects.filter(pk=self.team.pk).update(
                    status=Team.STATUS_ACTIVE, plan=Team.PLAN_TEAM_ENTERPRISE
                )
                again = self.client_for(None, app=True)
                self.assertEqual(self.app_login(again, self.member)["code"], -1)
                self.assertIsNone(self.signed_in_as(again))
        # Off, passwords work again for everyone.
        self.require(on=False)
        self.assertEqual(self.app_login(self.client_for(None, app=True), self.member)["code"], 1)


@require_settings()
class Test_RequireSSOOtherDoors(RequireMixin, TestCase):
    def test_apple_and_google_sign_in_no_covered_teammate_in_the_apps_or_on_the_web(self):
        self.require()
        for provider in ("apple", "google"):
            with self.subTest(provider=provider):
                identity = self.social_identity(self.member, provider)
                app = self.client_for(None, app=True)
                refused = self.app_provider(app, identity)
                self.assertEqual(refused.status_code, 403)
                self.assertEqual(
                    refused.json(),
                    {"code": -1, "message": self.expected(app=True), "reason": "sso_required"},
                )
                self.assertIsNone(self.signed_in_as(app))

                web = self.client_for(None)
                page = self.web_provider(web, identity)
                self.assertEqual(page.status_code, 403)
                self.assertIn(escape(self.expected()), page.content.decode("utf-8"))
                self.assertIn('href="/sso"', page.content.decode("utf-8"))
                self.assertIsNone(self.signed_in_as(web))
        self.assertEqual(self.listed(self.member), [])

    def test_connecting_apple_by_password_in_a_sign_in_connects_nothing_but_connecting_in_account_does(self):
        self.require()
        identity = dict(provider="apple", subject="apple-unconnected", email=self.member.email)
        app = self.client_for(None, app=True)
        refused = self.app_provider(
            app, identity, action="link", username=self.member.username, password=PASSWORD
        )
        self.assertEqual(refused.json()["reason"], "sso_required")
        self.assertFalse(SocialIdentity.objects.filter(subject="apple-unconnected").exists())
        self.assertIsNone(self.signed_in_as(app))
        # A wrong password there reads as it always did, naming no team.
        wrong = self.app_provider(
            app, identity, action="link", username=self.member.username, password="wrong"
        )
        self.assertTrue(wrong.json()["link_required"])
        self.assertNotIn(self.team.name, wrong.content.decode("utf-8"))

        signed_in = self.client_for(self.member, app=True)
        ticket = social_auth.remember(
            "ticket",
            dict(
                challenge=hashlib.sha256(b"app-verifier").hexdigest(),
                identity=identity,
                platform="ios",
                purpose="connect_account",
                user_id=self.member.pk,
                session_key=signed_in.session.session_key,
            ),
        )
        connected = signed_in.post("/api/social/complete", {"ticket": ticket, "verifier": "app-verifier"})
        self.assertEqual(connected.json()["code"], 1, connected.content)
        self.assertEqual(SocialIdentity.objects.get(subject="apple-unconnected").user_id, self.member.pk)

    def test_an_autologin_link_signs_nobody_in_and_goes_to_single_sign_on_keeping_next(self):
        self.require()
        for next_path, location in (
            ("/reader/feeds", "/sso?next=%2Freader%2Ffeeds"),
            ("faq", "/sso?next=%2F%3Fnext%3Dfaq"),
            (None, "/sso"),
        ):
            with self.subTest(next=next_path):
                browser = self.client_for(None)
                response = self.autologin(browser, self.member, next_path)
                self.assertEqual((response.status_code, response["Location"]), (302, location))
                self.assertIsNone(self.signed_in_as(browser))
        # A browser already signed in to the account just goes on, and nothing new is signed in.
        browser = self.client_for(self.member)
        before = self.listed(self.member)
        response = self.autologin(browser, self.member, "/reader/feeds")
        self.assertEqual((response.status_code, response["Location"]), (302, "/reader/feeds"))
        self.assertEqual(self.listed(self.member), before)

    def test_the_unsubscribe_link_still_unsubscribes_and_signs_nobody_in(self):
        self.require()
        secret = Profile.objects.get(user=self.member).secret_token
        address = "/profile/email_optout/%s/%s/" % (self.member.username, secret)
        browser = self.client_for(None)
        self.assertEqual(browser.get(address).status_code, 200)
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(browser.post(address).status_code, 200)
        self.assertIsNone(self.signed_in_as(browser))
        self.assertFalse(Profile.objects.get(user=self.member).send_emails)
        self.assertEqual(self.listed(self.member), [])

    def test_forgot_password_sends_a_covered_teammate_nothing_and_answers_as_for_any_account(self):
        self.require()
        nobody_on_a_team = self.person("forgotnoteam")
        page = self.client_for(None).get("/profile/forgot_password")
        self.assertIn('href="/sso"', page.content.decode("utf-8"))
        answers = {}
        for user in (self.member, nobody_on_a_team):
            mail.outbox = []
            response = self.client_for(None).post("/profile/forgot_password", {"email": user.email})
            answers[user.pk] = (response.status_code, response["Location"])
            sent = [message.to for message in mail.outbox]
            self.assertEqual(sent, [] if user == self.member else [["%s <%s>" % (user, user.email)]])
        self.assertEqual(answers[self.member.pk], answers[nobody_on_a_team.pk])
        unknown = self.client_for(None).post("/profile/forgot_password", {"email": "nobody@harbor.example"})
        self.assertEqual(unknown.status_code, 200)
        self.assertNotIn(escape(self.team.name), unknown.content.decode("utf-8"))

    def test_staff_signing_in_as_a_covered_teammate_and_the_development_sign_in_are_unchanged(self):
        self.require()
        staffer = self.person("requirestaff")
        User.objects.filter(pk=staffer.pk).update(is_staff=True)
        browser = self.client_for(staffer)
        response = browser.get("/reader/login_as", {"user": self.member.username})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.signed_in_as(browser), self.member.pk)
        with override_settings(DEBUG=True, NEWSBLUR_URL="https://localhost"):
            developer = self.client_for(None)
            self.assertEqual(
                developer.get("/reader/dev/autologin/%s/" % self.member.username).status_code, 302
            )
        self.assertEqual(self.signed_in_as(developer), self.member.pk)
        self.assertEqual(self.listed(self.member), ["staff", "staff"])


@require_settings()
class Test_RequireSSOBackstop(RequireMixin, TestCase):
    def sign_in_directly(self, user, method, team_id=None):
        request = RequestFactory().get("/")
        SessionMiddleware(lambda request: None).process_request(request)
        request.user = AnonymousUser()
        sign_in(request, User.objects.get(pk=user.pk), method, team_id)
        return request

    def test_sign_in_itself_refuses_a_covered_teammate_every_way_but_its_own_teams_single_sign_on_and_staff(
        self,
    ):
        self.require()
        for method, team_id in (
            ("password", None),
            ("signup", None),
            ("apple", None),
            ("google", None),
            ("autologin", None),
            ("other", None),
            ("sso", None),
            ("sso", self.other_team.pk),
        ):
            with self.subTest(method=method, team_id=team_id):
                with self.assertRaises(SignInRefused) as refused:
                    self.sign_in_directly(self.member, method, team_id)
                self.assertEqual(refused.exception.refusal.team.pk, self.team.pk)
        self.assertEqual(self.listed(self.member), [])
        for method, team_id in (("sso", self.team.pk), ("staff", None)):
            request = self.sign_in_directly(self.member, method, team_id)
            self.assertEqual(int(request.session[SESSION_KEY]), self.member.pk)
        self.assertEqual(self.listed(self.member), ["sso", "staff"])

    def test_sign_in_refuses_nobody_else_any_way(self):
        self.require()
        nobody_on_a_team = self.person("backstopnoteam")
        self.pro(nobody_on_a_team)
        for user in (self.owner, nobody_on_a_team):
            for method in ("password", "apple", "autologin", "other"):
                request = self.sign_in_directly(user, method)
                self.assertEqual(int(request.session[SESSION_KEY]), user.pk)


@require_settings()
class Test_RequireSSOThroughAnotherTeamsProvider(RequireMixin, TestCase):
    def setUp(self):
        super().setUp()
        # apps/team/test_team_sso_require.py: Bayport Courier requires single sign-on through a provider of its own;
        # its teammate has an identity at Harbor's provider too.
        TeamSSOConnection.objects.create(
            team=self.other_team,
            public_id=TeamSSOConnection.new_public_id(),
            protocol=TeamSSOConnection.PROTOCOL_OIDC,
            require_sso_date=datetime.datetime.now(),
        )
        self.bayport = self.teammate("bayportmate", team=self.other_team, email="maya@harbor.example")

    def test_a_teammate_whose_team_requires_it_signs_in_through_no_other_teams_provider(self):
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject=SUBJECT, user=self.bayport)
        browser = self.client_for(None)
        page = self.sign_in_through(browser, next_path="/")
        self.assertEqual((page.status_code, self.page_reason(page)), (403, "sso_required"))
        self.assertIn(escape(self.other_team.name), page.content.decode("utf-8"))
        self.assertIsNone(self.signed_in_as(browser))
        # An app's handoff made before Bayport required it is refused when the app finishes it.
        handoff = social_auth.remember(
            sso_signin.HANDOFF_KIND,
            {
                "user_id": self.bayport.pk,
                "team_id": self.team.pk,
                "issuer": ISSUER,
                "subject": SUBJECT,
                "challenge": hashlib.sha256(b"app-verifier").hexdigest(),
                "created": False,
                "made": time.time(),
            },
        )
        app = self.client_for(None, app=True)
        finished = app.post("/api/sso/complete", {"handoff": handoff, "verifier": "app-verifier"})
        self.assertEqual((finished.status_code, finished.json()["reason"]), (403, "sso_required"))
        self.assertIsNone(self.signed_in_as(app))
        self.assertEqual(self.listed(self.bayport), [])

    def test_proving_the_account_in_another_teams_sign_in_links_nothing(self):
        browser = self.client_for(None)
        page = self.sign_in_through(browser, next_path="/")
        self.assert_template(page, "team/sso_prove.html")
        refused = self.prove(browser, page, PASSWORD)
        self.assertEqual(self.page_reason(refused), "sso_required")
        self.assertEqual(self.identities(), [])
        self.assertIsNone(self.signed_in_as(browser))

    def app_way_back(self, browser, page):
        """Where "Return to the app" on page leads, followed in browser (apps/team/sso_signin.py app_return)."""
        found = re.search(r'class="[^"]*NB-sso-app-return[^"]*" href="([^"]*)"', page.content.decode("utf-8"))
        self.assertIsNotNone(found)
        return browser.get(html.unescape(found.group(1)))["Location"]

    def test_an_apps_sign_in_through_another_teams_provider_hands_the_app_nothing(self):
        refused_landing = "newsblur-auth://sso?reason=refused"
        # By the identity Harbor's provider already knows.
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="bayport-at-harbor", user=self.bayport
        )
        browser, page = self.app_sso_sign_in(sub="bayport-at-harbor")
        self.assertEqual((page.status_code, self.page_reason(page)), (403, "sso_required"))
        self.assertEqual(self.app_way_back(browser, page), refused_landing)
        self.assertNotIn("handoff", page.content.decode("utf-8"))
        # By the account's password, proved inside Harbor's sign in.
        browser, page = self.app_sso_sign_in()
        self.assert_template(page, "team/sso_prove.html")
        refused = self.prove(browser, page, PASSWORD)
        self.assertEqual(self.page_reason(refused), "sso_required")
        self.assertEqual(self.app_way_back(browser, refused), refused_landing)
        self.assertNotIn("handoff", refused.content.decode("utf-8"))
        self.assertEqual(self.identities(), [(self.team.pk, "bayport-at-harbor", self.bayport.pk, False)])
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.listed(self.bayport), [])


@require_settings()
class Test_RequireSSOOAuthPasswordGrant(RequireMixin, TestCase):
    """A connected app of the password grant type, which asks for a NewsBlur username and password itself."""

    def test_a_covered_teammate_gets_no_new_grant_by_password_and_reads_as_a_wrong_password(self):
        self.require()
        application = self.password_application()
        refused = self.password_grant(application, self.member)
        wrong = self.password_grant(application, self.member, password="wrong")
        self.assertEqual(refused.status_code, 400)
        self.assertEqual((refused.status_code, refused.json()), (wrong.status_code, wrong.json()))
        self.assertFalse(AccessToken.objects.filter(user=self.member).exists())
        for user in (self.owner, self.person("passwordnoteam")):
            granted = self.password_grant(application, user)
            self.assertEqual(granted.status_code, 200, granted.content)
            self.assertTrue(
                AccessToken.objects.filter(user=user, token=granted.json()["access_token"]).exists()
            )

    def test_a_grant_made_before_keeps_working_and_no_other_grant_asks_the_rule(self):
        application = self.password_application()
        made_before = self.password_grant(application, self.member).json()
        self.require()
        with patch.object(sso_policy, "requiring_team", wraps=sso_policy.requiring_team) as asked:
            refreshed = self.client_for(None, app=True).post(
                "/oauth/token/",
                {
                    "grant_type": "refresh_token",
                    "refresh_token": made_before["refresh_token"],
                    "client_id": application.client_id,
                },
            )
            self.assertEqual(refreshed.status_code, 200, refreshed.content)
            bearer = {"HTTP_AUTHORIZATION": "Bearer " + refreshed.json()["access_token"]}
            self.assertEqual(
                self.client_for(None, app=True).get("/oauth/user/info/", **bearer).status_code, 200
            )
        self.assertEqual(asked.call_count, 0)


@require_settings()
class Test_RequireSSONamedAccount(RequireMixin, TestCase):
    """A sign in whose provider email names no account, nobody signed in in that browser, on a team that requires
    single sign-on: the person names their own account by username and password."""

    OUTSIDE = "kim@outside.example"

    def setUp(self):
        super().setUp()
        self.contractor = self.teammate("harborcontractor", email=self.OUTSIDE)

    def named_page(self, browser):
        page = self.sign_in_through(browser, next_path="/reader/feeds", email=self.OUTSIDE)
        self.assert_template(page, "team/sso_prove.html")
        return page

    def name(self, browser, page, username, password):
        return self.prove(browser, page, password, username=username)

    def test_it_is_offered_only_while_the_team_requires_single_sign_on(self):
        page = self.sign_in_through(self.client_for(None), email=self.OUTSIDE)
        self.assertEqual(self.page_reason(page), "ask_for_invite")
        self.require()
        page = self.named_page(self.client_for(None))
        content = page.content.decode("utf-8")
        self.assertIn('name="username"', content)
        self.assertNotIn(self.OUTSIDE, content)
        self.assertNotIn(self.contractor.username, content)

    def test_a_teammate_proves_their_account_once_and_is_signed_in_by_single_sign_on_without_a_new_seat(self):
        self.require()
        seat = self.seat(self.contractor)
        browser = self.client_for(None)
        page = self.named_page(browser)
        wrong_password = self.name(browser, page, self.contractor.username, "wrong")
        made_up = self.name(browser, page, "nobody-by-that-name", PASSWORD)
        for refused in (wrong_password, made_up):
            self.assertEqual((refused.status_code, self.page_reason(refused)), (400, "wrong_password"))
        self.assertEqual(
            CSRF_TOKEN.sub("", wrong_password.content.decode("utf-8")),
            CSRF_TOKEN.sub("", made_up.content.decode("utf-8")),
        )
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.identities(), [])

        done = self.name(browser, page, self.contractor.username, PASSWORD)
        self.assertEqual((done.status_code, done["Location"]), (302, "/reader/feeds"))
        self.assertEqual(self.signed_in_as(browser), self.contractor.pk)
        self.assertEqual(
            [(made["method"], made["team_id"]) for made in listed_sessions(self.contractor.pk).values()],
            [("sso", self.team.pk)],
        )
        self.assertEqual(self.identities(), [(self.team.pk, SUBJECT, self.contractor.pk, False)])
        self.assertEqual(TeamMember.objects.filter(user=self.contractor).count(), 1)
        self.assertEqual(self.seat(self.contractor).joined_date, seat.joined_date)
        self.assertEqual(self.actions("member_joined"), [])
        again = self.name(browser, page, self.contractor.username, PASSWORD)
        self.assertEqual(self.page_reason(again), "link_expired")

    def test_someone_with_no_seat_is_signed_in_and_told_to_ask_for_an_invite_with_no_join_offered(self):
        self.require()
        outsider = self.person("harboroutsider", email="lee@outside.example")
        browser = self.client_for(None)
        done = self.name(browser, self.named_page(browser), outsider.username, PASSWORD)
        self.assertEqual((done.status_code, self.page_reason(done)), (200, "ask_for_invite"))
        self.assertNotIn('name="join"', done.content.decode("utf-8"))
        self.assertEqual(self.signed_in_as(browser), outsider.pk)
        self.assertIsNone(self.seat(outsider))

    def test_someone_a_manager_removed_is_refused_and_nothing_is_linked(self):
        self.require()
        TeamMember.objects.filter(team=self.team, user=self.contractor).update(
            status=TeamMember.STATUS_REMOVED,
            departure=TeamMember.DEPARTURE_REMOVED,
            removed_by=self.manager,
            removed_date=datetime.datetime.now(),
        )
        browser = self.client_for(None)
        refused = self.name(browser, self.named_page(browser), self.contractor.username, PASSWORD)
        self.assertEqual(self.page_reason(refused), "removed_by_team")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.identities(), [])

    def test_the_proof_works_only_in_its_own_browser_within_ten_minutes_and_wrong_answers_end_it(self):
        self.require()
        page = self.named_page(self.client_for(None))
        stranger = self.client_for(None)
        self.assertEqual(
            self.page_reason(self.name(stranger, page, self.contractor.username, PASSWORD)), "link_expired"
        )
        self.assertIsNone(self.signed_in_as(stranger))

        browser = self.client_for(None)
        page = self.named_page(browser)
        with patch("time.time", return_value=time.time() + social_auth.TTL + 5):
            late = self.name(browser, page, self.contractor.username, PASSWORD)
        self.assertEqual(self.page_reason(late), "link_expired")

        browser = self.client_for(None)
        page = self.named_page(browser)
        for _ in range(sso_signin.WRONG_PER_LINK - 1):
            self.assertEqual(
                self.page_reason(self.name(browser, page, self.contractor.username, "wrong")),
                "wrong_password",
            )
        self.assertEqual(
            self.page_reason(self.name(browser, page, self.contractor.username, "wrong")), "too_many_tries"
        )
        self.assertEqual(
            self.page_reason(self.name(browser, page, self.contractor.username, PASSWORD)), "link_expired"
        )
        self.assertEqual(self.identities(), [])
        self.assertIsNone(self.signed_in_as(browser))


@require_settings()
class Test_RequireSSOSwitch(RequireMixin, TestCase):
    def switch(self, user, on, team=None):
        return self.post(user, "sso/require", team_id=(team or self.team).pk, on="true" if on else "false")

    def test_any_active_teammate_of_an_enterprise_team_turns_it_on_or_off(self):
        self.assert_refused(self.switch(self.other_owner, True), "not_found")
        self.assert_refused(self.switch(self.plain_owner, True, team=self.plain_team), "enterprise_only")
        self.assert_refused(
            self.post(self.owner, "sso/require", team_id=self.team.pk, on="maybe"), "invalid_require"
        )
        self.assertEqual(self.switch(self.member, True)["code"], 1)
        self.assertEqual(self.switch(self.manager, False)["code"], 1)
        self.assertEqual(self.switch(self.owner, True)["code"], 1)
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assert_refused(self.switch(self.owner, False), "enterprise_only")
        self.assertIsNotNone(TeamSSOConnection.objects.get(team=self.team).require_sso_date)

    def test_it_turns_on_only_with_a_verified_domain_a_provider_a_recent_test_whose_email_counts_and_no_failing_check(
        self,
    ):
        now = datetime.datetime.now()
        connection = TeamSSOConnection.objects.filter(pk=self.connection.pk)
        domain = TeamDomain.objects.filter(pk=self.domain.pk)
        refusals = (
            (lambda: domain.update(verified_date=None), "no_verified_domain"),
            (lambda: domain.update(failing_since=now - TeamDomain.LOSE_AFTER), "no_verified_domain"),
            (lambda: connection.update(tested_date=None), "not_tested"),
            (lambda: connection.update(tested_date=now - datetime.timedelta(days=31)), "not_tested"),
            (lambda: connection.update(last_test_error="provider_refused"), "not_tested"),
            (lambda: connection.update(tested_email_note="email_not_verified"), "test_email_not_counted"),
            (lambda: connection.update(failing_since=now), "connection_failing"),
            (lambda: connection.update(oidc_issuer=None), "provider_not_saved"),
        )
        good = dict(
            tested_date=now - datetime.timedelta(days=29),
            last_test_error=None,
            tested_email_note=None,
            failing_since=None,
            oidc_issuer=ISSUER,
        )
        for make, reason in refusals:
            with self.subTest(reason=reason):
                make()
                self.assert_refused(self.switch(self.owner, True), reason)
                read = self.read(self.owner)["require_sso"]
                self.assertIn(reason, [each["reason"] for each in read["reasons"]])
                self.assertFalse(read["can_turn_on"])
                self.assertIsNone(TeamSSOConnection.objects.get(pk=self.connection.pk).require_sso_date)
                connection.update(**good)
                domain.update(verified_date=now - datetime.timedelta(days=30), failing_since=None)
        self.assertEqual(self.read(self.owner)["require_sso"]["reasons"], [])
        self.assertEqual(self.switch(self.owner, True)["require_sso"]["on"], True)

    def test_turning_it_on_ends_every_covered_teammates_other_sessions_and_nothing_else(self):
        web = self.client_for(None)
        self.assertEqual(self.web_login(web, self.member).status_code, 302)
        app = self.client_for(None, app=True)
        self.assertEqual(self.app_login(app, self.member)["code"], 1)
        apple = self.client_for(None, app=True)
        self.assertEqual(
            self.app_provider(apple, self.social_identity(self.member, "apple")).json()["code"], 1
        )
        linked = self.client_for(None)
        self.assertEqual(self.autologin(linked, self.member).status_code, 302)
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="member-subject", user=self.member)
        single = self.client_for(None)
        self.assertEqual(self.sign_in_through(single, next_path="/", sub="member-subject").status_code, 302)
        manager = self.client_for(None, app=True)
        self.assertEqual(self.app_login(manager, self.manager)["code"], 1)
        owner = self.client_for(None)
        self.assertEqual(self.web_login(owner, self.owner).status_code, 302)
        bayport = self.teammate("switchbayport", team=self.other_team)
        elsewhere = self.client_for(None)
        self.assertEqual(self.web_login(elsewhere, bayport).status_code, 302)
        application = Application.objects.create(
            user=self.member,
            name="Reader for the switch test",
            client_type=Application.CLIENT_PUBLIC,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
        )
        token = AccessToken.objects.create(
            user=self.member,
            application=application,
            token="switch-test-token",
            expires=datetime.datetime.now() + datetime.timedelta(days=1),
            scope="read",
        )
        self.assertEqual(self.listed(self.member), ["apple", "autologin", "password", "password", "sso"])

        answer = self.switch(self.owner, True)
        for ended in (web, app, apple, linked, manager):
            self.assertIsNone(self.signed_in_as(ended))
        self.assertEqual(self.signed_in_as(single), self.member.pk)
        self.assertEqual(self.signed_in_as(owner), self.owner.pk)
        self.assertEqual(self.signed_in_as(elsewhere), bayport.pk)
        self.assertEqual((answer["code"], answer["require_sso"]["covered"]), (1, 2))
        self.assertEqual(self.listed(self.member), ["sso"])
        self.assertTrue(AccessToken.objects.filter(pk=token.pk).exists())
        self.assertEqual(self.actions("require_sso_on"), [(self.owner.pk, {"teammates": 2})])
        # Turning on what is on changes nothing and logs nothing.
        self.assertEqual(self.switch(self.owner, True)["code"], 1)
        self.assertEqual(len(self.actions("require_sso_on")), 1)

    def test_turning_it_off_ends_nothing_and_passwords_work_again(self):
        self.assertEqual(self.switch(self.owner, True)["code"], 1)
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="member-subject", user=self.member)
        single = self.client_for(None)
        self.sign_in_through(single, next_path="/", sub="member-subject")
        self.assertEqual(self.app_login(self.client_for(None, app=True), self.member)["code"], -1)
        answer = self.switch(self.owner, False)
        self.assertEqual((answer["code"], answer["require_sso"]["on"]), (1, False))
        self.assertEqual(self.signed_in_as(single), self.member.pk)
        self.assertEqual(self.app_login(self.client_for(None, app=True), self.member)["code"], 1)
        self.assertEqual(self.actions("require_sso_off"), [(self.owner.pk, {"teammates": 2})])
        self.switch(self.owner, False)
        self.assertEqual(len(self.actions("require_sso_off")), 1)

    def test_the_security_tab_reads_it_whole_for_the_owner_and_only_on_or_off_for_a_manager(self):
        read = self.read(self.owner)["require_sso"]
        self.assertEqual(
            (read["on"], read["covered"], read["unlinked"], read["can_turn_on"], read["reasons"]),
            (False, 2, 2, True, []),
        )
        self.assertIn("2", read["confirm_message"])
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="member-subject", user=self.member)
        TeamIdentity.objects.create(
            team=self.team, issuer="https://old.example", subject="x", user=self.manager
        )
        self.assertEqual(self.read(self.owner)["require_sso"]["unlinked"], 1)
        self.switch(self.owner, True)
        read = self.read(self.owner)["require_sso"]
        self.assertEqual(
            (read["on"], read["by"]["user_id"], read["can_turn_on"]), (True, self.owner.pk, False)
        )
        self.assertTrue(read["since"])
        for viewer in (self.manager, self.member):
            managed = self.read(viewer)["require_sso"]
            self.assertEqual(
                (managed["on"], managed["covered"], managed["unlinked"], managed["reasons"]),
                (True, 2, 1, []),
            )
            self.assertTrue(managed["since"])


@require_settings()
class Test_RequireSSOKeepsItsWayIn(RequireMixin, TestCase):
    def test_the_provider_and_the_last_verified_domain_stay_while_it_is_on(self):
        self.require()
        self.assert_refused(self.remove(), "require_sso_is_on")
        domain_remove = lambda row: self.post(  # noqa: E731
            self.owner, "sso/domains/remove", team_id=self.team.pk, domain_id=row.pk
        )
        self.assert_refused(domain_remove(self.domain), "require_sso_last_domain")
        waiting = TeamDomain.objects.create(team=self.team, domain="waiting.example", token="w" * 32)
        self.assertEqual(domain_remove(waiting)["code"], 1)
        second = self.verify(self.team, "harbor-two.example")
        self.assertEqual(domain_remove(self.domain)["code"], 1)
        self.assert_refused(domain_remove(second), "require_sso_last_domain")
        self.require(on=False)
        self.assertEqual(domain_remove(second)["code"], 1)
        self.assertEqual(self.remove()["code"], 1)

    def test_new_provider_settings_keep_it_on_and_ask_the_owner_for_a_new_test(self):
        self.require()
        self.assertFalse(self.read(self.owner)["require_sso"]["needs_test"])
        self.assertEqual(self.save(client_id="harbor-new-client")["code"], 1)
        read = self.read(self.owner)["require_sso"]
        self.assertEqual((read["on"], read["needs_test"]), (True, True))
        self.assertTrue(read["needs_test_message"])
        self.assertEqual(self.app_login(self.client_for(None, app=True), self.member)["code"], -1)
        self.assertEqual(self.app_login(self.client_for(None, app=True), self.owner)["code"], 1)

    def test_someone_who_joins_a_team_that_requires_it_keeps_their_session_and_then_signs_in_only_with_it(
        self,
    ):
        joiner = self.person("requirejoiner")
        browser = self.client_for(None)
        self.assertEqual(self.web_login(browser, joiner).status_code, 302)
        self.require()
        token = self.join_link_token(self.team, self.manager)
        joined = browser.post("/team/accept_invite", {"token": token}).json()
        self.assertEqual(joined["code"], 1, joined)
        self.assertIn(self.team.name, joined["sso_message"])
        self.assertEqual(self.signed_in_as(browser), joiner.pk)
        self.assertEqual(self.app_login(self.client_for(None, app=True), joiner)["code"], -1)
        # On a team that doesn't require it, the join says nothing of single sign-on.
        other = self.person("requireotherjoiner")
        other_browser = self.client_for(other)
        self.require(on=False)
        token = self.join_link_token(self.team, self.manager)
        self.assertIsNone(other_browser.post("/team/accept_invite", {"token": token}).json()["sso_message"])


class JoinRolledBack(Exception):
    """apps/team/test_team_sso_require.py: raised to roll a join back after its seat was given."""


@require_settings()
class Test_RequireSSOJoinEndsOtherSessions(RequireMixin, TestCase):
    """Someone who takes a seat on a team that requires single sign-on is signed out everywhere a session single
    sign-on didn't make is listed, once the join commits, except in the session they joined in."""

    def browsers_signed_in(self, user):
        """Two browsers signed in to user by password: the one the join is made in, and another."""
        joining, other = self.client_for(None), self.client_for(None)
        for browser in (joining, other):
            self.assertEqual(self.web_login(browser, user).status_code, 302)
        return joining, other

    def accept(self, client, team=None, manager=None):
        """POST /team/accept_invite with the team's join link, from client, then what it queued on commit."""
        token = self.join_link_token(team or self.team, manager or self.manager)
        return self.committed(lambda: client.post("/team/accept_invite", {"token": token})).json()

    def assert_other_browser_signed_out_at_join(self, username):
        joiner = self.person(username)
        joining, other = self.browsers_signed_in(joiner)
        self.assertEqual(self.accept(joining)["code"], 1)
        self.assertEqual((self.signed_in_as(joining), self.signed_in_as(other)), (joiner.pk, None))

    def test_accepting_an_invite_signs_the_joiner_out_elsewhere_and_keeps_where_it_was_accepted(self):
        joiner = self.person("joinerweb")
        joining, other = self.browsers_signed_in(joiner)
        app = self.client_for(None, app=True)
        self.assertEqual(self.app_login(app, joiner)["code"], 1)
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="joinerweb-subject", user=joiner)
        single = self.client_for(None)
        self.assert_template(
            self.sign_in_through(single, next_path="/", sub="joinerweb-subject"), "team/sso_join.html"
        )
        self.assertEqual(self.listed(joiner), ["password", "password", "password", "sso"])
        self.require()

        joined = self.accept(joining)
        self.assertEqual(joined["code"], 1, joined)
        self.assertIn(self.team.name, joined["sso_message"])
        self.assertEqual(self.signed_in_as(joining), joiner.pk)
        self.assertEqual(self.signed_in_as(single), joiner.pk)
        for ended in (other, app):
            self.assertIsNone(self.signed_in_as(ended))
        self.assertEqual(self.listed(joiner), ["password", "sso"])
        self.assertEqual(joining.get("/reader/feeds").status_code, 200)
        self.assertEqual(self.signed_in_as(joining), joiner.pk)

    def test_an_app_that_accepts_an_invite_stays_signed_in_and_the_joiners_browser_is_signed_out(self):
        joiner = self.person("joinerapp")
        browser = self.client_for(None)
        self.assertEqual(self.web_login(browser, joiner).status_code, 302)
        app = self.client_for(None, app=True)
        self.assertEqual(self.app_login(app, joiner)["code"], 1)
        self.require()
        self.assertEqual(self.accept(app)["code"], 1)
        self.assertEqual((self.signed_in_as(app), self.signed_in_as(browser)), (joiner.pk, None))
        self.assertEqual(self.listed(joiner), ["password"])

    def test_a_join_to_a_team_that_does_not_require_it_signs_nothing_out(self):
        joining_ways = (
            ("Harbor with the switch off", self.team, self.manager, False, Team.PLAN_TEAM_ENTERPRISE),
            (
                "Harbor with the switch on and its plan Premium Team",
                self.team,
                self.manager,
                True,
                Team.PLAN_TEAM,
            ),
            (
                "Tidewater, a Premium Team",
                self.plain_team,
                self.plain_owner,
                False,
                Team.PLAN_TEAM_ENTERPRISE,
            ),
        )
        for index, (way, team, manager, on, harbor_plan) in enumerate(joining_ways):
            with self.subTest(way=way):
                self.require(on=on)
                Team.objects.filter(pk=self.team.pk).update(plan=harbor_plan)
                joiner = self.person("joinernot%s" % index)
                joining, other = self.browsers_signed_in(joiner)
                joined = self.accept(joining, team=team, manager=manager)
                self.assertEqual((joined["code"], joined["sso_message"]), (1, None))
                self.assertEqual(
                    (self.signed_in_as(joining), self.signed_in_as(other)), (joiner.pk, joiner.pk)
                )
                self.assertEqual(self.listed(joiner), ["password", "password"])
        # The same join to Harbor, an Enterprise team again, once it requires single sign-on signs the other browser
        # out.
        self.require()
        self.assert_other_browser_signed_out_at_join("joinerrequired")

    def test_the_owner_and_a_staff_account_lose_no_session_when_they_take_a_seat(self):
        self.require()
        # A team's owner never takes a seat by a join (theirs comes with the team, and an owner can't leave), so
        # Harbor's owner's seat row and grant are ended here by hand, as a departure ends them; they take a seat again
        # by Harbor's join link and are still its owner.
        TeamMember.objects.filter(team=self.team, user=self.owner).update(
            status=TeamMember.STATUS_REMOVED,
            departure=TeamMember.DEPARTURE_LEFT,
            removed_date=datetime.datetime.now(),
        )
        TeamProGrant.objects.filter(user=self.owner).delete()
        staffer = self.person("joinerstaff")
        User.objects.filter(pk=staffer.pk).update(is_staff=True)
        for user in (self.owner, staffer):
            with self.subTest(user=user.username):
                joining, other = self.browsers_signed_in(user)
                self.assertEqual(self.accept(joining)["code"], 1)
                self.assertEqual(self.seat(user).status, TeamMember.STATUS_ACTIVE)
                self.assertEqual((self.signed_in_as(joining), self.signed_in_as(other)), (user.pk, user.pk))
        # Anyone else joining the same way is signed out of the other browser.
        self.assert_other_browser_signed_out_at_join("joinermember")

    def test_joining_at_single_sign_ons_join_step_signs_the_persons_password_sessions_out(self):
        self.require()
        joiner = self.person("joinerstep")
        web = self.client_for(None)
        self.assertEqual(self.web_login(web, joiner).status_code, 302)
        app = self.client_for(None, app=True)
        self.assertEqual(self.app_login(app, joiner)["code"], 1)
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="joinerstep-subject", user=joiner)
        browser = self.client_for(None)
        page = self.sign_in_through(browser, next_path="/reader/feeds", sub="joinerstep-subject")
        self.assert_template(page, "team/sso_join.html")
        joined = self.press_join(browser, page)
        self.assertEqual((joined.status_code, joined["Location"]), (302, "/reader/feeds"))
        self.assertEqual(self.seat(joiner).status, TeamMember.STATUS_ACTIVE)
        self.assertEqual(self.signed_in_as(browser), joiner.pk)
        for ended in (web, app):
            self.assertIsNone(self.signed_in_as(ended))
        self.assertEqual(self.listed(joiner), ["sso"])

    def test_an_apps_join_step_signs_the_persons_password_sessions_out_and_the_app_then_signs_in(self):
        self.require()
        joiner = self.person("joinerappstep")
        web = self.client_for(None)
        self.assertEqual(self.web_login(web, joiner).status_code, 302)
        app_by_password = self.client_for(None, app=True)
        self.assertEqual(self.app_login(app_by_password, joiner)["code"], 1)
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="joinerappstep-subject", user=joiner
        )
        browser, page = self.app_sso_sign_in(sub="joinerappstep-subject")
        self.assert_template(page, "team/sso_join.html")
        landed = self.press_join(browser, page)
        handoff = parse_qs(urlparse(landed["Location"]).query)["handoff"][0]
        self.assertEqual(self.seat(joiner).status, TeamMember.STATUS_ACTIVE)
        for ended in (web, app_by_password):
            self.assertIsNone(self.signed_in_as(ended))
        # The browser the app opened was never signed in, and isn't now.
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.listed(joiner), [])
        app = self.client_for(None, app=True)
        finished = self.committed(
            lambda: app.post("/api/sso/complete", {"handoff": handoff, "verifier": "app-verifier"})
        )
        self.assertEqual(finished.json()["code"], 1, finished.content)
        self.assertEqual(self.signed_in_as(app), joiner.pk)
        self.assertEqual(self.listed(joiner), ["sso"])

    def test_nothing_is_signed_out_before_the_join_commits_nor_when_it_is_refused_or_rolled_back(self):
        self.require()
        joiner = self.person("joinerwaits")
        joining, other = self.browsers_signed_in(joiner)
        # Refused: Harbor is full.
        Team.objects.filter(pk=self.team.pk).update(seat_limit=3)
        self.assertEqual(self.accept(joining)["reason"], "seat_limit")
        self.assertEqual(self.signed_in_as(other), joiner.pk)
        Team.objects.filter(pk=self.team.pk).update(seat_limit=Team.DEFAULT_SEAT_LIMIT)
        # Rolled back after the seat was given.
        self.join_link_token(self.team, self.manager)
        invite = self.team.live_join_link()
        queued = len(connection.run_on_commit)
        with self.assertRaises(JoinRolledBack):
            with transaction.atomic():
                self.assertIsNone(invite.accept(joiner))
                raise JoinRolledBack()
        for _, callback in connection.run_on_commit[queued:]:
            callback()
        self.assertIsNone(self.seat(joiner))
        self.assertEqual((self.signed_in_as(joining), self.signed_in_as(other)), (joiner.pk, joiner.pk))
        # Given and not yet committed: nothing yet. Once it commits, the other browser is signed out.
        token = self.join_link_token(self.team, self.manager)
        queued = len(connection.run_on_commit)
        self.assertEqual(joining.post("/team/accept_invite", {"token": token}).json()["code"], 1)
        self.assertEqual(self.signed_in_as(other), joiner.pk)
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        self.assertEqual((self.signed_in_as(joining), self.signed_in_as(other)), (joiner.pk, None))


@require_settings()
class Test_RequireSSOCost(RequireMixin, TestCase):
    """What it costs, counted in SQL and in Redis commands (leaving out what every request writes about itself, as
    apps/profile/test_session_index.py Test_SessionListCost does): with the rule's question answered for free
    (requiring_team stood in for) and for real."""

    def record(self, run):
        commands = []
        incidental = ("DB:", "ipr:", ":1:rl-")

        def command(original):
            def call(client, *args, **options):
                if not (len(args) > 1 and str(args[1]).startswith(incidental)):
                    commands.append(tuple(str(arg) for arg in args))
                return original(client, *args, **options)

            return call

        def queued(original):
            def call(pipeline, *args, **options):
                if not (len(args) > 1 and str(args[1]).startswith(incidental)):
                    commands.append(tuple(str(arg) for arg in args))
                return original(pipeline, *args, **options)

            return call

        with patch.object(redis.Redis, "execute_command", command(redis.Redis.execute_command)), patch.object(
            redis.client.Pipeline, "execute_command", queued(redis.client.Pipeline.execute_command)
        ), CaptureQueriesContext(connection) as queries:
            run()
        return [query["sql"] for query in queries.captured_queries], commands

    def doors(self, user, application):
        identity = self.social_identity(user, "apple")
        secret = Profile.objects.get(user=user).secret_token
        return (
            ("web password", lambda: self.web_login(self.client_for(None), user)),
            ("app password", lambda: self.app_login(self.client_for(None, app=True), user)),
            ("apple in the app", lambda: self.app_provider(self.client_for(None, app=True), identity)),
            ("autologin", lambda: self.autologin(self.client_for(None), user)),
            (
                "unsubscribe link",
                lambda: self.client_for(None).get("/profile/email_optout/%s/%s/" % (user.username, secret)),
            ),
            ("oauth password grant", lambda: self.password_grant(application, user)),
        )

    def test_a_sign_in_costs_nothing_new_unless_the_account_is_pro_and_then_one_indexed_query(self):
        self.require()
        free = self.person("costfree")
        pro = self.person("costpro")
        self.pro(pro)
        application = self.password_application()
        for user, pro_added in ((free, 0), (pro, 1)):
            for door, run in self.doors(user, application):
                # apps/oauth/validators.py: the password grant's request loads no profile, so it asks the seat for
                # every account, one query whatever the plan.
                added = 1 if door == "oauth password grant" else pro_added
                with self.subTest(user=user.username, door=door):
                    with patch.object(sso_policy, "requiring_team", return_value=None):
                        sql_before, commands_before = self.record(run)
                    sql, commands = self.record(run)
                    self.assertEqual(len(sql) - len(sql_before), added, door)
                    self.assertEqual(len(commands), len(commands_before), door)
                    seat_queries = [query for query in sql if "require_sso_date" in query]
                    self.assertEqual(len(seat_queries), added, seat_queries)
                    if added:
                        self.assertIn('"team_teammember"."user_id" = %s' % user.pk, seat_queries[0])

    def test_a_sign_up_that_makes_an_account_costs_nothing_new(self):
        self.require()

        def web_signup(username):
            return lambda: self.client_for(None).post(
                "/reader/signup",
                {
                    "signup-username": username,
                    "signup-password": PASSWORD,
                    "signup-email": "%s@outside.example" % username,
                },
            )

        def apple_signup(username):
            identity = dict(
                provider="apple", subject="apple-%s" % username, email="%s@outside.example" % username
            )
            return lambda: self.app_provider(self.client_for(None, app=True), identity, username=username)

        for door, make in (("web signup", web_signup), ("apple sign up in the app", apple_signup)):
            with self.subTest(door=door):
                with patch.object(sso_policy, "requiring_team", return_value=None):
                    sql_before, commands_before = self.record(make("%sbefore" % door.split()[0]))
                sql, commands = self.record(make("%safter" % door.split()[0]))
                self.assertEqual(len(sql), len(sql_before), door)
                self.assertEqual(len(commands), len(commands_before), door)
                self.assertTrue(User.objects.filter(username="%safter" % door.split()[0]).exists())

    def test_a_signed_in_request_asks_nothing_of_it(self):
        self.require()
        TeamIdentity.objects.create(team=self.team, issuer=ISSUER, subject="member-subject", user=self.member)
        browser = self.client_for(None)
        self.sign_in_through(browser, next_path="/", sub="member-subject")
        app = self.client_for(self.member, app=True)
        with patch.object(sso_policy, "requiring_team", wraps=sso_policy.requiring_team) as asked:
            self.assertEqual(browser.get("/reader/feeds").status_code, 200)
            self.assertEqual(app.get("/reader/refresh_feeds").status_code, 200)
            sql_on, _ = self.record(lambda: browser.get("/reader/feeds"))
        self.assertEqual(asked.call_count, 0)
        self.require(on=False)
        sql_off, _ = self.record(lambda: browser.get("/reader/feeds"))
        self.assertEqual(len(sql_on), len(sql_off))

    def test_a_join_costs_nothing_new_unless_its_team_requires_single_sign_on(self):
        """An invite's join, committed, with what a join to a team that requires it does stood in for and for real.
        Each join is the team's third of the subtest, so nothing a team's first join does once is counted."""
        Team.objects.filter(pk__in=(self.team.pk, self.plain_team.pk)).update(seat_limit=50)

        def join(team, manager, username):
            joiner = self.person(username)
            joining, other = self.client_for(None), self.client_for(None)
            for browser in (joining, other):
                self.assertEqual(self.web_login(browser, joiner).status_code, 302)
            token = self.join_link_token(team, manager)
            return joiner, lambda: self.committed(
                lambda: joining.post("/team/accept_invite", {"token": token})
            )

        for index, (way, team, manager, on) in enumerate(
            (
                ("a Premium Team", self.plain_team, self.plain_owner, False),
                ("an Enterprise team that doesn't require it", self.team, self.manager, False),
                ("an Enterprise team that requires it", self.team, self.manager, True),
            )
        ):
            with self.subTest(way=way):
                self.require(on=on)
                join(team, manager, "joincost%sfirst" % index)[1]()
                _, before = join(team, manager, "joincost%sbefore" % index)
                with patch.object(sso_require, "end_other_sessions_at_join"):
                    sql_before, commands_before = self.record(before)
                joiner, after = join(team, manager, "joincost%safter" % index)
                sql, commands = self.record(after)
                added = Counter(command[0] for command in commands)
                added.subtract(Counter(command[0] for command in commands_before))
                added = {name: count for name, count in added.items() if count}
                seat_queries = [
                    query for query in sql if "require_sso_date" in query and "FOR UPDATE" not in query
                ]
                if not on:
                    self.assertEqual(len(sql), len(sql_before))
                    self.assertEqual(added, {})
                    continue
                # A join to a team that requires it: the active seat asked again, one indexed query, then the
                # joiner's session list read, and in one pipeline the other browser's session ended and the
                # joining one's asked after.
                self.assertEqual(len(sql) - len(sql_before), 1)
                self.assertEqual(
                    len(
                        [
                            query
                            for query in seat_queries
                            if '"team_teammember"."user_id" = %s' % joiner.pk in query
                        ]
                    ),
                    1,
                    seat_queries,
                )
                self.assertEqual(added, {"HGETALL": 1, "DEL": 1, "HDEL": 1, "EXISTS": 1})


def _dotted(node):
    """The name a call is made through, as written (login, auth.login, django.contrib.auth.login), or None."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        owner = _dotted(node.value)
        return owner and "%s.%s" % (owner, node.attr)
    return None


class Test_RequireSSOEveryDoorSignsInThroughSignIn(SimpleTestCase):
    """The backstop stands in apps/profile/session_index.py sign_in, so it holds only while every door of ours signs
    in through it: nothing else in apps/ or utils/ calls Django's login, by its own name, an alias (login_user) or
    through the auth module. Django's admin login is Django's own code, outside these folders, and takes staff alone,
    whom the rule never covers."""

    # apps/team/test_team_sso_require.py: the one place Django's login is called, behind the backstop.
    ALLOWED = {"apps/profile/session_index.py"}

    def test_nothing_but_sign_in_calls_djangos_login(self):
        root = Path(__file__).resolve().parents[2]
        calls = []
        for folder in ("apps", "utils"):
            for source in sorted((root / folder).rglob("*.py")):
                relative = source.relative_to(root).as_posix()
                parts = relative.split("/")
                if (
                    relative in self.ALLOWED
                    or "migrations" in parts
                    or "tests" in parts
                    or source.name == "tests.py"
                    or source.name.startswith("test_")
                ):
                    continue
                tree = ast.parse(source.read_text(encoding="utf-8"), filename=relative)
                names, modules = {"django.contrib.auth.login"}, {"django.contrib.auth"}
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module == "django.contrib.auth":
                        names.update(
                            alias.asname or alias.name for alias in node.names if alias.name == "login"
                        )
                    elif isinstance(node, ast.ImportFrom) and node.module == "django.contrib":
                        modules.update(
                            alias.asname or alias.name for alias in node.names if alias.name == "auth"
                        )
                    elif isinstance(node, ast.Import):
                        modules.update(
                            alias.asname or alias.name
                            for alias in node.names
                            if alias.name == "django.contrib.auth"
                        )
                for node in ast.walk(tree):
                    if not isinstance(node, ast.Call):
                        continue
                    called = _dotted(node.func)
                    if called in names or (called and called.endswith(".login") and called[:-6] in modules):
                        calls.append("%s:%s %s" % (relative, node.lineno, called))
        self.assertEqual(calls, [], "Django's login is called outside apps/profile/session_index.py sign_in")
