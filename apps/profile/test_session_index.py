"""The list of each account's sessions (apps/profile/session_index.py): every door lists the session its cookie
carries, with how it was made; signing out takes it off; end_sessions signs every listed browser and app out; and a
request that is already signed in pays nothing for any of it."""

import hashlib
from contextlib import contextmanager
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.core.cache import cache
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.api import social_auth
from apps.profile import session_index, web_social_auth
from apps.profile.models import MDeletedUser, Profile, SocialIdentity
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)

# apps/profile/test_session_index.py: the first account id these tests get, a block of their own, so the lists they
# write on the shared session server never name an account of the dev server or of another test's run.
FIRST_USER_ID = 968000
LAST_USER_ID = 968499
PASSWORD = "reading glasses"
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
APP_USER_AGENT = "NewsBlur iPhone App v13.1"
WEB_USER_AGENT = "Mozilla/5.0"


def email_of_length(length):
    """apps/profile/test_session_index.py: an email of exactly length characters, all in lower case."""
    domain = "@example.com"
    return "reader" + "x" * (length - len("reader") - len(domain)) + domain


class SessionListMixin:
    """apps/profile/test_session_index.py: accounts in this file's block of ids, browsers and apps that sign in through
    the real doors, and the removal of every session and list they leave on the session server."""

    def setUp(self):
        super().setUp()
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_get_serial_sequence('auth_user', 'id')")
            sequence = cursor.fetchone()[0]
            cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
            self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
            self.set_sequence(sequence, FIRST_USER_ID, False)
        self.server = session_server()
        self.clients_made = []
        self.addCleanup(self.forget_sessions)
        # apps/profile/test_session_index.py: a feed load after an hour away queues tasks for the dev broker
        # (apps/profile/middleware.py LastSeenMiddleware), which no test may reach.
        for target in ("apps.profile.tasks.CleanupUser.delay", "apps.team.tasks.TeamOwnerSeen.delay"):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def forget_sessions(self):
        user_ids = list(
            User.objects.filter(pk__gte=FIRST_USER_ID, pk__lte=LAST_USER_ID).values_list("pk", flat=True)
        )
        for user_id in user_ids:
            listed = self.server.hkeys(list_key(user_id))
            if listed:
                self.server.delete(*listed)
            self.server.delete(list_key(user_id))
        for client in self.clients_made:
            session_key = self.cookie_key(client)
            if session_key:
                self.server.delete(session_key)
        MDeletedUser.objects(user_id__gte=FIRST_USER_ID, user_id__lte=LAST_USER_ID).delete()

    def person(self, username, **extra):
        return User.objects.create_user(username, "%s@example.com" % username, PASSWORD, **extra)

    def browser(self):
        client = Client(HTTP_USER_AGENT=WEB_USER_AGENT)
        self.clients_made.append(client)
        return client

    def app(self):
        client = Client(HTTP_USER_AGENT=APP_USER_AGENT)
        self.clients_made.append(client)
        return client

    def cookie_key(self, client):
        cookie = client.cookies.get(settings.SESSION_COOKIE_NAME)
        return cookie.value if cookie and cookie.value else None

    def listed(self, user):
        return {session_key: made["method"] for session_key, made in listed_sessions(user.pk).items()}

    def signed_in(self, client):
        """Whether the client's next request is signed in: the apps' feed list answers 403 to a signed out app."""
        status = client.get("/reader/feeds", {"flat": "true"}).status_code
        self.assertIn(status, (200, 403))
        return status == 200

    def web_login(self, client, user):
        response = client.post("/reader/login", {"login-username": user.username, "login-password": PASSWORD})
        self.assertEqual(response.status_code, 302, response.content)
        return response

    def app_login(self, client, user):
        response = client.post("/api/login", {"username": user.username, "password": PASSWORD})
        self.assertEqual(response.json()["code"], 1, response.content)
        return response

    def autologin(self, client, user):
        secret = Profile.objects.get(user=user).secret_token
        response = client.get("/reader/autologin/%s/%s/" % (user.username, secret))
        self.assertEqual(response.status_code, 302)
        return response

    def social_identity(self, user, provider):
        identity = dict(provider=provider, subject="%s-%s" % (provider, user.pk), email=user.email)
        SocialIdentity.objects.create(user=user, **identity)
        return identity

    def app_provider_sign_in(self, client, identity):
        """The apps' last step (/api/social/complete), with the ticket the provider's callback leaves, as
        apps/api/test_social_auth.py stands in for Apple and Google."""
        ticket = social_auth.remember(
            "ticket", dict(challenge=hashlib.sha256(b"app-verifier").hexdigest(), identity=identity)
        )
        response = client.post("/api/social/complete", {"ticket": ticket, "verifier": "app-verifier"})
        self.assertEqual(response.json()["code"], 1, response.content)
        return response

    @contextmanager
    def receivers_off(self):
        """Signing in and out as before the list existed."""
        user_logged_in.disconnect(dispatch_uid="session_index_sign_in")
        user_logged_out.disconnect(dispatch_uid="session_index_sign_out")
        try:
            yield
        finally:
            user_logged_in.connect(session_index.list_signed_in_session, dispatch_uid="session_index_sign_in")
            user_logged_out.connect(
                session_index.unlist_signed_out_session, dispatch_uid="session_index_sign_out"
            )


@override_settings(
    CACHES=LOCAL_CACHE,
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
class Test_SessionListDoors(SessionListMixin, TestCase):
    """Each door lists the session under the key its client's cookie carries, with how it was made."""

    def setUp(self):
        super().setUp()
        cache.clear()
        # apps/profile/test_session_index.py: a signup checks its email's domain in DNS and starts a free plan, as in
        # apps/profile/test_language_analytics.py.
        for target in ("apps.reader.forms.query", "apps.profile.models.Profile.activate_free"):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.reader = self.person("doorreader")

    def test_the_web_login_lists_its_session_as_password(self):
        client = self.browser()
        self.web_login(client, self.reader)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "password"})

    def test_the_apps_login_lists_their_session_as_password(self):
        api = self.app()
        self.app_login(api, self.reader)
        reader_login = self.app()
        response = reader_login.post(
            "/reader/login", {"login-username": "doorreader", "login-password": PASSWORD, "api": "1"}
        )
        self.assertEqual(response.json()["code"], 1)
        self.assertEqual(
            self.listed(self.reader),
            {self.cookie_key(api): "password", self.cookie_key(reader_login): "password"},
        )

    def test_the_login_page_for_connected_apps_lists_its_session_as_password(self):
        client = self.browser()
        response = client.post(
            "/account/login", {"username": "doorreader", "password": PASSWORD, "next": "/"}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "password"})

    def test_the_web_logins_take_an_email_as_long_as_an_account_can_hold(self):
        # apps/profile/test_session_index.py: one field takes a username or an email (apps/reader/forms.py
        # LoginForm), so an email longer than a username signs in, typed in any case, up to User.email's length.
        longest = User._meta.get_field("email").max_length
        long_email = "Marguerite.Featherstonehaugh@harbor-dispatch.example"
        full_email = email_of_length(longest)
        for user, typed in (
            (User.objects.create_user("lettercarrier", long_email, PASSWORD), long_email.upper()),
            (User.objects.create_user("fullletter", full_email, PASSWORD), full_email),
        ):
            with self.subTest(length=len(typed)):
                client = self.browser()
                response = client.post("/reader/login", {"login-username": typed, "login-password": PASSWORD})
                self.assertEqual(
                    response.status_code, 302, response.context and response.context["login_form"].errors
                )
                self.assertEqual(self.listed(user), {self.cookie_key(client): "password"})
        # Past what an email can hold, the password form comes back with the refusal, as for any account it can't
        # find.
        page = self.browser().post(
            "/account/login", {"username": email_of_length(longest + 1), "password": PASSWORD, "next": "/"}
        )
        self.assertEqual(page.status_code, 200)
        self.assertIn("username", page.context["form"].errors)

    def test_the_apps_login_takes_an_email_as_long_as_an_account_can_hold(self):
        longest = User._meta.get_field("email").max_length
        full_email = email_of_length(longest)
        user = User.objects.create_user("fullletter", full_email, PASSWORD)
        api = self.app()
        answer = api.post("/api/login", {"username": full_email, "password": PASSWORD}).json()
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(self.listed(user), {self.cookie_key(api): "password"})
        # A username longer than a username can be finds no account, not even the one whose whole username it begins
        # with; an email longer than an email can be is refused. Neither is an error.
        thirty = User.objects.create_user("t" * 30, "thirty@example.com", PASSWORD)
        for typed in ("t" * 31, email_of_length(longest + 1)):
            with self.subTest(length=len(typed)):
                response = self.app().post("/api/login", {"username": typed, "password": PASSWORD})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["code"], -1, response.json())
        self.assertEqual(self.listed(thirty), {})

    def test_the_signup_forms_username_stays_within_thirty_characters(self):
        # apps/profile/test_session_index.py: the login field takes an email's length, but a new account's username
        # is at most thirty characters (apps/reader/forms.py SignupForm), as single sign-on's made ones are
        # (apps/team/sso_people.py MAX_USERNAME_LENGTH).
        answer = (
            self.app()
            .post(
                "/api/signup", {"username": "s" * 31, "password": PASSWORD, "email": "longname@example.com"}
            )
            .json()
        )
        self.assertEqual(answer["code"], -1, answer)
        self.assertIn("username", answer["errors"])
        self.assertFalse(User.objects.filter(username="s" * 31).exists())

    def test_each_signup_that_makes_an_account_lists_it_as_signup(self):
        for index, (path, prefix) in enumerate(
            (("/reader/signup", "signup-"), ("/account/signup", "signup-"), ("/api/signup", ""))
        ):
            with self.subTest(path=path):
                username = "signup%d" % index
                client = self.app() if path.startswith("/api") else self.browser()
                response = client.post(
                    path,
                    {
                        prefix + "username": username,
                        prefix + "password": PASSWORD,
                        prefix + "email": "%s@example.com" % username,
                        "next": "/",
                    },
                )
                self.assertIn(response.status_code, (200, 302), response.content)
                user = User.objects.get(username=username)
                self.assertGreaterEqual(user.pk, FIRST_USER_ID)
                self.assertEqual(self.listed(user), {self.cookie_key(client): "signup"})

    def test_the_signup_forms_existing_username_path_lists_it_as_password(self):
        client = self.browser()
        response = client.post(
            "/reader/signup",
            {
                "signup-username": "doorreader",
                "signup-password": PASSWORD,
                "signup-email": "else@example.com",
            },
        )
        self.assertEqual(response.status_code, 302, response.content)
        self.assertEqual(User.objects.filter(username__startswith="doorreader").count(), 1)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "password"})

    def test_apple_and_google_in_the_apps_list_their_provider(self):
        expected = {}
        for provider in ("apple", "google"):
            client = self.app()
            self.app_provider_sign_in(client, self.social_identity(self.reader, provider))
            expected[self.cookie_key(client)] = provider
        self.assertEqual(self.listed(self.reader), expected)

    def test_apple_and_google_on_the_web_list_their_provider(self):
        expected = {}
        for provider in ("apple", "google"):
            identity = self.social_identity(self.reader, provider)
            client = self.browser()
            started = client.post("/account/social/start", {"provider": provider})
            state = parse_qs(urlparse(started.url).query)["state"][0]
            send = client.post if provider == "apple" else client.get
            callback = send("/account/social/%s/callback" % provider, {"state": state, "code": "stand-in"})
            # apps/profile/test_session_index.py: the provider's token exchange and its signed answers stand in, as
            # apps/profile/test_web_social_auth.py has them.
            token_response = Mock()
            token_response.json.return_value = {"id_token": "stand-in"}
            with patch.object(web_social_auth.requests, "post", return_value=token_response), patch.object(
                social_auth, "verified_claims", return_value=identity
            ), patch.object(social_auth, "apple_client_secret", return_value="stand-in"), patch.object(
                social_auth, "verify_apple_exchange_token", return_value=None
            ):
                finished = client.get(callback.url)
            self.assertEqual(finished.url, "/account/social/continue")
            signed_in = client.get(finished.url)
            self.assertEqual(signed_in.status_code, 302, signed_in.content)
            expected[self.cookie_key(client)] = provider
        self.assertEqual(self.listed(self.reader), expected)

    def test_an_autologin_link_lists_autologin(self):
        client = self.browser()
        self.autologin(client, self.reader)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "autologin"})

    def test_the_unsubscribe_link_lists_autologin(self):
        client = self.browser()
        secret = Profile.objects.get(user=self.reader).secret_token
        response = client.get("/profile/email_optout/doorreader/%s/" % secret)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "autologin"})

    def test_staff_signing_in_as_someone_lists_staff(self):
        staffer = self.person("doorstaff", is_staff=True)
        client = self.browser()
        self.web_login(client, staffer)
        response = client.get("/reader/login_as", {"user": "doorreader"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "staff"})
        self.assertEqual(self.listed(staffer), {})

    @override_settings(DEBUG=True, NEWSBLUR_URL="https://localhost")
    def test_the_development_sign_in_lists_staff(self):
        client = self.browser()
        response = client.get("/reader/dev/autologin/doorreader/")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "staff"})

    def test_a_sign_in_that_names_no_method_is_listed_as_other(self):
        client = self.browser()
        client.force_login(self.reader, backend="django.contrib.auth.backends.ModelBackend")
        self.assertEqual(self.listed(self.reader), {self.cookie_key(client): "other"})


@override_settings(CACHES=LOCAL_CACHE)
class Test_SessionListSignOut(SessionListMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.reader = self.person("outreader")

    def test_signing_out_takes_the_session_off_the_list(self):
        for path, client in (
            ("/reader/logout", self.browser()),
            ("/api/logout", self.app()),
            ("/account/logout", self.browser()),
        ):
            with self.subTest(path=path):
                self.web_login(client, self.reader)
                self.assertIn(self.cookie_key(client), self.listed(self.reader))
                client.get(path)
                self.assertFalse(self.signed_in(client))
                self.assertEqual(self.listed(self.reader), {})

    def test_signing_in_as_another_account_in_the_same_browser_moves_the_session_to_its_list(self):
        other = self.person("outother")
        client = self.browser()
        self.web_login(client, self.reader)
        first_key = self.cookie_key(client)
        self.web_login(client, other)
        second_key = self.cookie_key(client)
        self.assertNotEqual(first_key, second_key)
        self.assertEqual(self.listed(self.reader), {})
        self.assertEqual(self.listed(other), {second_key: "password"})
        self.assertTrue(self.signed_in(client))


@override_settings(CACHES=LOCAL_CACHE)
class Test_EndSessions(SessionListMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.reader = self.person("endreader")

    def test_every_session_of_the_account_ends_in_the_browser_and_the_app_and_no_one_elses(self):
        web, app = self.browser(), self.app()
        self.web_login(web, self.reader)
        self.app_login(app, self.reader)
        other = self.person("endother")
        others_app = self.app()
        self.app_login(others_app, other)
        self.assertTrue(self.signed_in(web) and self.signed_in(app))

        self.assertEqual(end_sessions(self.reader.pk), 2)

        self.assertFalse(self.signed_in(web))
        self.assertFalse(self.signed_in(app))
        self.assertEqual(self.listed(self.reader), {})
        self.assertFalse(self.server.exists(list_key(self.reader.pk)))
        self.assertTrue(self.signed_in(others_app))
        self.assertEqual(self.listed(other), {self.cookie_key(others_app): "password"})

    def test_keep_leaves_the_session_it_names_signed_in(self):
        web, app = self.browser(), self.app()
        self.web_login(web, self.reader)
        self.app_login(app, self.reader)

        self.assertEqual(end_sessions(self.reader.pk, keep=self.cookie_key(web)), 1)

        self.assertTrue(self.signed_in(web))
        self.assertFalse(self.signed_in(app))
        self.assertEqual(self.listed(self.reader), {self.cookie_key(web): "password"})

    def test_methods_end_only_the_sessions_made_that_way_and_except_methods_spare_them(self):
        web, linked, app = self.browser(), self.browser(), self.app()
        self.web_login(web, self.reader)
        self.autologin(linked, self.reader)
        self.app_provider_sign_in(app, self.social_identity(self.reader, "apple"))

        self.assertEqual(end_sessions(self.reader.pk, methods=("autologin",)), 1)
        self.assertEqual(
            [self.signed_in(web), self.signed_in(linked), self.signed_in(app)], [True, False, True]
        )

        self.assertEqual(end_sessions(self.reader.pk, except_methods=("apple",)), 1)
        self.assertEqual([self.signed_in(web), self.signed_in(app)], [False, True])
        self.assertEqual(self.listed(self.reader), {self.cookie_key(app): "apple"})

    def test_a_listed_session_that_is_already_gone_is_dropped_without_stopping_the_rest(self):
        web, app, kept = self.browser(), self.app(), self.app()
        self.web_login(web, self.reader)
        self.app_login(app, self.reader)
        self.app_login(kept, self.reader)
        # apps/profile/test_session_index.py: two sessions end on their own, as an expired one does.
        self.server.delete(self.cookie_key(app), self.cookie_key(kept))

        self.assertEqual(end_sessions(self.reader.pk, keep=self.cookie_key(kept)), 1)

        self.assertFalse(self.signed_in(web))
        self.assertEqual(self.listed(self.reader), {})

    def test_deleting_the_account_ends_its_sessions_and_removes_its_list(self):
        web = self.browser()
        self.web_login(web, self.reader)
        session_key = self.cookie_key(web)
        reader_id = self.reader.pk

        Profile.objects.get(user=self.reader).delete_user(confirm=True, fast=True)

        self.assertFalse(User.objects.filter(pk=reader_id).exists())
        self.assertFalse(self.server.exists(list_key(reader_id)))
        self.assertFalse(self.server.exists(session_key))

    def test_deleting_the_account_when_the_session_server_cannot_be_reached_still_deletes_it_and_logs_no_email_or_key(
        self,
    ):
        web = self.browser()
        self.web_login(web, self.reader)
        session_key = self.cookie_key(web)
        reader_id, reader_email = self.reader.pk, self.reader.email
        # apps/profile/test_session_index.py: the list the deletion could not reach outlives the account, and
        # forget_sessions finds lists only by the accounts still there.
        self.addCleanup(self.server.delete, list_key(reader_id))
        unreachable = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=1)

        with patch.object(session_index, "session_server", return_value=unreachable), self.assertLogs(
            "newsblur", level="INFO"
        ) as logs:
            Profile.objects.get(user=self.reader).delete_user(confirm=True, fast=True)

        self.assertFalse(User.objects.filter(pk=reader_id).exists())
        not_ended = [line for line in logs.output if "Sessions not ended" in line]
        self.assertEqual(len(not_ended), 1, logs.output)
        self.assertIn("for user %s:" % reader_id, not_ended[0])
        self.assertNotIn(reader_email, not_ended[0])
        self.assertNotIn(session_key, not_ended[0])


@override_settings(CACHES=LOCAL_CACHE)
class Test_SessionListNeverStopsSigningIn(SessionListMixin, TestCase):
    def test_a_session_server_that_cannot_be_written_leaves_the_person_signed_in_and_logs_no_email_or_key(
        self,
    ):
        reader = self.person("downreader")
        client = self.browser()
        unreachable = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=1)
        with patch.object(session_index, "session_server", return_value=unreachable), self.assertLogs(
            "newsblur", level="INFO"
        ) as logs:
            self.web_login(client, reader)
        session_key = self.cookie_key(client)
        self.assertTrue(self.signed_in(client))
        self.assertEqual(self.listed(reader), {})
        written = "\n".join(logs.output)
        self.assertIn("Session not listed at sign in for user %s" % reader.pk, written)
        self.assertNotIn(reader.email, written)
        self.assertNotIn(session_key, written)

        with patch.object(session_index, "session_server", return_value=unreachable):
            response = client.get("/reader/logout")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(self.signed_in(client))


class Test_SessionListCost(SessionListMixin, TestCase):
    """What the list costs, counted on the session server (its own database, SESSION_REDIS in
    newsblur_web/settings.py) and in SQL: nothing for a request already signed in, one round trip to sign in and one
    to sign out, and a fixed number to end sessions whatever their number."""

    def record(self, run):
        """(SQL queries, Redis commands as (db, name, key...), the database of each round trip) of run(). Leaves
        out what every request writes about itself (apps/profile/middleware.py DBProfilerMiddleware's `DB:` keys and
        utils/ip_rate_tracker.py's `ipr:` keys) and the rate limit's buckets, which turn over each minute
        (utils/ratelimit.py), as apps/team/test_team_extras_cost.py does."""
        commands = []
        round_trips = []
        incidental = ("DB:", "ipr:", ":1:rl-")

        def recorded(arguments):
            return not (len(arguments) > 1 and str(arguments[1]).startswith(incidental))

        def command(original):
            def call(client, *args, **options):
                db = client.connection_pool.connection_kwargs.get("db")
                if recorded(args):
                    commands.append((db,) + tuple(str(arg) for arg in args))
                    round_trips.append(db)
                return original(client, *args, **options)

            return call

        def queued(original):
            def call(pipeline, *args, **options):
                if recorded(args):
                    commands.append(
                        (pipeline.connection_pool.connection_kwargs.get("db"),) + tuple(map(str, args))
                    )
                return original(pipeline, *args, **options)

            return call

        def sent(original):
            def call(pipeline, *args, **options):
                if pipeline.command_stack:
                    round_trips.append(pipeline.connection_pool.connection_kwargs.get("db"))
                return original(pipeline, *args, **options)

            return call

        with patch.object(redis.Redis, "execute_command", command(redis.Redis.execute_command)), patch.object(
            redis.client.Pipeline, "execute_command", queued(redis.client.Pipeline.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute", sent(redis.client.Pipeline.execute)
        ), CaptureQueriesContext(
            connection
        ) as queries:
            run()
        return [query["sql"] for query in queries.captured_queries], commands, round_trips

    def session_round_trips(self, run):
        return self.record(run)[2].count(settings.SESSION_REDIS["db"])

    def test_a_signed_in_feed_load_and_app_call_cost_nothing_more_and_never_read_the_list(self):
        reader = self.person("costreader")
        with self.receivers_off():
            web_before, app_before = self.browser(), self.app()
            self.web_login(web_before, reader)
            self.app_login(app_before, reader)
        web, app = self.browser(), self.app()
        self.web_login(web, reader)
        self.app_login(app, reader)
        self.assertEqual(len(self.listed(reader)), 2)

        for before, after, path in (
            (web_before, web, "/reader/feeds"),
            (app_before, app, "/reader/refresh_feeds"),
        ):
            with self.subTest(path=path):
                before.get(path)
                sql_before, commands_before, _ = self.record(lambda: before.get(path))
                sql, commands, _ = self.record(lambda: after.get(path))
                on_session_server = [
                    command[1:] for command in commands if command[0] == settings.SESSION_REDIS["db"]
                ]
                self.assertEqual(on_session_server, [("GET", self.cookie_key(after))])
                self.assertFalse(
                    [command for command in commands if "usersessions:" in " ".join(command[1:])]
                )
                self.assertEqual(len(sql), len(sql_before))
                self.assertEqual(len(commands), len(commands_before))

    def test_signing_in_and_signing_out_each_add_one_round_trip_to_the_session_server(self):
        reader = self.person("costtrips")
        before, after = self.browser(), self.browser()
        with self.receivers_off():
            in_before = self.session_round_trips(lambda: self.web_login(before, reader))
        in_after = self.session_round_trips(lambda: self.web_login(after, reader))
        self.assertEqual(in_after - in_before, 1)

        with self.receivers_off():
            out_before = self.session_round_trips(lambda: before.get("/reader/logout"))
        out_after = self.session_round_trips(lambda: after.get("/reader/logout"))
        self.assertEqual(out_after - out_before, 1)

    def test_ending_five_sessions_takes_the_round_trips_of_ending_one(self):
        one, five = self.person("costone"), self.person("costfive")
        self.web_login(self.browser(), one)
        for _ in range(5):
            self.app_login(self.app(), five)
        self.assertEqual(len(self.listed(five)), 5)

        ending_one = self.session_round_trips(lambda: end_sessions(one.pk))
        ending_five = self.session_round_trips(lambda: end_sessions(five.pk))
        self.assertEqual(ending_one, ending_five)
        self.assertEqual(self.listed(five), {})
