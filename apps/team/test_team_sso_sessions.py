"""How long a teammate stays signed in (apps/team/sso_sessions.py): a removal by someone else on an active Premium Team
Enterprise team with a provider saved signs the person out on every device and disconnects their apps, and the owner's
session length limit is enforced by a sweep every ten minutes. Every request goes through its real view and the real
middleware; the provider is the one apps/team/test_team_sso_oidc.py stands in for, and no test reaches the network,
sends real mail or queues a real task (a task's body runs in place).

Ways this can fail, listed before the code (the brief's list, the worst first):
- after a manager removes a teammate through the endpoint, the teammate's browser or app (signed in by /api/login) is
  still signed in, a connected app's bearer token still answers, its refresh token still refreshes, or a code given
  before still exchanges;
- it ends anything of the remover, the owner, another teammate or someone on another team;
- it runs where the rule doesn't name: a Premium Team, an Enterprise team with no provider, a team no longer active or
  no longer Enterprise, someone leaving, a removal refused or rolled back, the whole team ending;
- the account's secret token changes, or its feed addresses stop answering;
- the session server failing makes the removal fail, leaves the connected apps alone, retries nothing, or the retry,
  run after the person signed in again, ends that new session; an app that refreshed meanwhile stays connected;
- a single sign on begun before the removal finishes into a seat or a session afterwards;
- the sweep leaves a session older than the limit (the owner's, an app's, one whose time can't be read), ends a younger
  one, an OAuth grant, or anything of a seat that ended, a team with no limit, a Premium Team keeping a number from
  when it was Enterprise, a team no longer active, or someone on no team;
- a manager, a member or a Premium Team's owner sets the limit; 0, 366, a negative number, a fraction or a word is
  saved, or refused without naming the range; or setting it ends a session in the request;
- the sweep makes a round trip per teammate, or reads anything when no team set a limit; a signed in request makes an
  added query or Redis command;
- the team payload tells a manager a removal signs out where it doesn't, or not where it does."""

import datetime
import math
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import DatabaseError, transaction
from django.test import TestCase
from oauth2_provider.models import AccessToken, Application, RefreshToken

from apps.profile import session_index, test_session_index
from apps.profile.models import Profile
from apps.profile.session_index import (
    end_sessions,
    list_key,
    listed_sessions,
    session_server,
)
from apps.profile.tasks import EmailStaffNotification
from apps.team import sso_sessions
from apps.team.billing import end_comp
from apps.team.models import (
    Team,
    TeamActivity,
    TeamIdentity,
    TeamMember,
    TeamSSOConnection,
)
from apps.team.tasks import EndLongTeamSessions, SignOutRemovedTeammate
from apps.team.test_team_sso_oidc import ISSUER
from apps.team.test_team_sso_require import RequireMixin, require_settings

# apps/team/test_team_sso_sessions.py: the block of ids these tests give accounts, teams, connections, domains and
# identities, which nobody else's tests use.
SESSIONS_TEST_IDS = (
    ("auth_user", 971000),
    ("team_team", 971000),
    ("team_teamssoconnection", 971000),
    ("team_teamdomain", 971000),
    ("team_teamidentity", 971000),
)
FIRST_ID = 971000
LAST_ID = 971499
DAY = 24 * 60 * 60
REDIRECT_URI = "https://reader.example/callback"
WEB_APP_SECRET = "reader-on-the-web-secret"


class SessionsMixin(RequireMixin):
    """apps/team/test_team_sso_sessions.py: Harbor Dispatch (Premium Team Enterprise, provider saved) with its owner,
    manager and member; Bayport Courier, Enterprise with no provider; Tidewater on Premium Team. A connected app of the
    password grant and one of the authorization code grant, both owned by an account on Premium Pro."""

    test_ids = SESSIONS_TEST_IDS

    def setUp(self):
        super().setUp()
        self.retries = self.patch(SignOutRemovedTeammate, "delay")
        self.application = self.password_application()
        self.web_application = Application.objects.create(
            user=self.application.user,
            name="Reader on the web",
            client_type=Application.CLIENT_CONFIDENTIAL,
            authorization_grant_type=Application.GRANT_AUTHORIZATION_CODE,
            redirect_uris=REDIRECT_URI,
            client_secret=WEB_APP_SECRET,
        )

    def end_block_sessions(self):
        for user_id in User.objects.filter(pk__gte=FIRST_ID, pk__lte=LAST_ID).values_list("pk", flat=True):
            end_sessions(user_id)
            session_server().delete(list_key(user_id))

    def remove_teammate(self, remover, user, team=None):
        return self.post(remover, "remove_member", team_id=(team or self.team).pk, user_id=user.pk)

    def browser_of(self, user):
        browser = self.client_for(None)
        self.web_login(browser, user)
        self.assertEqual(self.signed_in_as(browser), user.pk)
        return browser

    def app_of(self, user):
        app = self.client_for(None, app=True)
        self.app_login(app, user)
        self.assertEqual(self.signed_in_as(app), user.pk)
        return app

    def signed_in_ago(self, client, user, seconds):
        """The client's session listed as signed in that long ago, its method and team kept."""
        session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
        method, _, team_id = session_server().hget(list_key(user.pk), session_key).split("|")
        signed_in = int(time.time() - seconds)
        session_server().hset(list_key(user.pk), session_key, "%s|%s|%s" % (method, signed_in, team_id))

    def grants(self, user):
        """A connected app's access and refresh tokens for user, by the password grant through /oauth/token/."""
        answer = self.password_grant(self.application, user)
        self.assertEqual(answer.status_code, 200, answer.content)
        return answer.json()

    def app_reaches(self, tokens):
        """Whether the app's bearer token still answers as the account, through the real middleware."""
        bearer = "Bearer " + tokens["access_token"]
        return (
            self.client_for(None, app=True).get("/oauth/user/info/", HTTP_AUTHORIZATION=bearer).status_code
            == 200
        )

    def refresh(self, tokens):
        return self.client_for(None, app=True).post(
            "/oauth/token/",
            {
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": self.application.client_id,
            },
        )

    def code_from(self, browser):
        """A code the account in browser gave the web app at /oauth/authorize/, not yet exchanged."""
        given = browser.post(
            "/oauth/authorize/",
            {
                "client_id": self.web_application.client_id,
                "response_type": "code",
                "redirect_uri": REDIRECT_URI,
                "scope": "read",
                "state": "reader-state",
                "allow": "true",
            },
        )
        self.assertEqual(given.status_code, 302, given.content[:400])
        return parse_qs(urlsplit(given.url).query)["code"][0]

    def exchange(self, code):
        return self.client_for(None, app=True).post(
            "/oauth/token/",
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": REDIRECT_URI,
                "client_id": self.web_application.client_id,
                "client_secret": WEB_APP_SECRET,
            },
        )

    def made_ago(self, user, seconds):
        """The account's tokens and codes as if granted that long ago."""
        made = datetime.datetime.now() - datetime.timedelta(seconds=seconds)
        AccessToken.objects.filter(user=user).update(created=made)
        RefreshToken.objects.filter(user=user).update(created=made)

    def set_days(self, user, days, team=None):
        return self.post(user, "sso/session_days", team_id=(team or self.team).pk, days=days)

    def session_server_down(self):
        down = redis.Redis(host="127.0.0.1", port=1, socket_connect_timeout=1)
        return patch.object(session_index, "session_server", return_value=down)


@require_settings()
class Test_RemovalSignsOut(SessionsMixin, TestCase):
    def test_a_manager_removing_a_teammate_signs_them_out_everywhere_and_disconnects_their_apps(self):
        browser, app = self.browser_of(self.member), self.app_of(self.member)
        tokens = self.grants(self.member)
        code = self.code_from(browser)
        self.assertTrue(self.app_reaches(tokens))

        answer = self.remove_teammate(self.manager, self.member)
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual((self.signed_in_as(browser), self.signed_in_as(app)), (None, None))
        self.assertEqual(listed_sessions(self.member.pk), {})
        self.assertFalse(self.app_reaches(tokens))
        self.assertEqual(self.refresh(tokens).status_code, 400)
        self.assertEqual(self.exchange(code).status_code, 400)
        self.retries.assert_not_called()

        # The account is still theirs: a sign in after the removal keeps its session, and a sweep leaves it.
        again = self.browser_of(self.member)
        EndLongTeamSessions()
        self.assertEqual(self.signed_in_as(again), self.member.pk)

    def test_the_remover_the_owner_other_teammates_and_other_teams_keep_their_sessions_and_apps(self):
        keepers = [
            self.manager,
            self.owner,
            self.teammate("harborkeeper"),
            self.other_owner,
            self.teammate("bayportkeeper", team=self.other_team),
        ]
        held = {user.pk: (self.browser_of(user), self.app_of(user), self.grants(user)) for user in keepers}
        self.browser_of(self.member)

        self.assertEqual(self.remove_teammate(self.manager, self.member)["code"], 1)
        for user in keepers:
            browser, app, tokens = held[user.pk]
            self.assertEqual(
                (self.signed_in_as(browser), self.signed_in_as(app)), (user.pk, user.pk), user.username
            )
            self.assertTrue(self.app_reaches(tokens), user.username)

    def test_nothing_ends_where_the_rule_does_not_name_it(self):
        plain_member = self.teammate("tidewatermember", team=self.plain_team)
        bayport_member = self.teammate("bayportmember", team=self.other_team)
        leaver = self.teammate("harborleaver")
        kept = self.teammate("harborkept")

        def rolled_back():
            manager_seat = TeamMember.objects.get(team=self.team, user=self.manager)
            seat = TeamMember.objects.get(team=self.team, user=kept)
            with self.assertRaises(DatabaseError):
                with transaction.atomic():
                    self.assertIsNone(self.team.remove_member(manager_seat, seat))
                    raise DatabaseError("a later write in the same transaction failed")
            return {"code": 1}

        for case, user, act, reason in (
            (
                "Premium Team",
                plain_member,
                lambda: self.remove_teammate(self.plain_owner, plain_member, self.plain_team),
                None,
            ),
            (
                "Enterprise with no provider",
                bayport_member,
                lambda: self.remove_teammate(self.other_owner, bayport_member, self.other_team),
                None,
            ),
            ("leaving", leaver, lambda: self.post(leaver, "leave", team_id=self.team.pk), None),
            ("refused", self.owner, lambda: self.remove_teammate(self.manager, self.owner), "not_allowed"),
            ("rolled back", kept, lambda: self.committed(rolled_back), None),
        ):
            with self.subTest(case):
                browser, app, tokens = self.browser_of(user), self.app_of(user), self.grants(user)
                code = self.code_from(browser)
                answer = act()
                self.assertEqual(answer.get("reason"), reason, answer)
                self.assertEqual((self.signed_in_as(browser), self.signed_in_as(app)), (user.pk, user.pk))
                self.assertTrue(self.app_reaches(tokens))
                self.assertEqual(self.exchange(code).status_code, 200)
        self.assertEqual(TeamMember.objects.get(team=self.team, user=kept).status, TeamMember.STATUS_ACTIVE)

    def test_a_team_that_ends_or_stops_being_enterprise_signs_nobody_out_then_or_at_a_removal(self):
        staff = self.person("harborstaff")
        User.objects.filter(pk=staff.pk).update(is_staff=True)
        held = {user.pk: (self.browser_of(user), self.grants(user)) for user in (self.manager, self.member)}
        self.assertIsNone(end_comp(self.team, staff))
        self.assertEqual(self.remove_teammate(self.manager, self.member)["code"], 1)
        for user in (self.manager, self.member):
            browser, tokens = held[user.pk]
            self.assertEqual(self.signed_in_as(browser), user.pk, user.username)
            self.assertTrue(self.app_reaches(tokens), user.username)

        # Harbor active again, but on Premium Team, its provider still saved.
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE, plan=Team.PLAN_TEAM)
        switched = self.teammate("harborswitched")
        browser, tokens = self.browser_of(switched), self.grants(switched)
        self.assertEqual(self.remove_teammate(self.manager, switched)["code"], 1)
        self.assertEqual(self.signed_in_as(browser), switched.pk)
        self.assertTrue(self.app_reaches(tokens))

    def test_the_accounts_secret_token_and_its_feed_addresses_stay(self):
        secret_token = Profile.objects.get(user=self.member).secret_token
        self.assertEqual(self.remove_teammate(self.manager, self.member)["code"], 1)
        self.assertEqual(Profile.objects.get(user=self.member).secret_token, secret_token)
        feed = self.client_for(None).get("/reader/starred_rss/%s/%s/" % (self.member.pk, secret_token))
        self.assertEqual(feed.status_code, 200)

    def test_the_team_payload_tells_the_owner_and_managers_where_a_removal_signs_out(self):
        for user in (self.owner, self.manager):
            self.assertTrue(self.get(user, "")["team"]["removal_signs_out"], user.username)
        self.assertNotIn("removal_signs_out", self.get(self.member, "")["team"])
        for user in (self.plain_owner, self.other_owner):
            self.assertIsNone(self.get(user, "")["team"]["removal_signs_out"], user.username)

    def test_a_single_sign_on_begun_before_the_removal_finishes_into_no_seat_and_no_session(self):
        user = self.teammate("harborinflight", email="inflight@harbor.example")
        TeamIdentity.objects.create(
            team=self.team, issuer=ISSUER, subject="subject-inflight", user=user, email=user.email
        )
        browser = self.client_for(None)
        started = browser.get("/sso/start/%s" % self.connection.public_id, {"purpose": "signin"})
        sent = parse_qs(urlsplit(started["Location"]).query)
        self.provider.token = self.token(sent["nonce"][0], sub="subject-inflight", email=user.email)

        self.assertEqual(self.remove_teammate(self.manager, user)["code"], 1)
        returned = browser.get("/sso/oidc/callback", {"state": sent["state"][0], "code": "harbor-code"})
        page = self.committed(lambda: browser.get(returned["Location"]))
        self.assertEqual(self.page_reason(page), "removed_by_team")
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(listed_sessions(user.pk), {})
        self.assertEqual(self.seat(user).status, TeamMember.STATUS_REMOVED)


@require_settings()
class Test_RemovalSignOutFailures(SessionsMixin, TestCase):
    def test_a_session_server_failure_keeps_the_removal_disconnects_apps_and_the_retry_spares_a_new_sign_in(
        self,
    ):
        browser = self.browser_of(self.member)
        self.signed_in_ago(browser, self.member, 60)
        tokens = self.grants(self.member)
        self.made_ago(self.member, 60)
        session_key = browser.cookies[settings.SESSION_COOKIE_NAME].value
        removed_at = time.time() - 30

        with self.session_server_down(), patch.object(
            sso_sessions, "time", SimpleNamespace(time=lambda: removed_at)
        ), self.assertLogs("newsblur", level="INFO") as logged:
            answer = self.remove_teammate(self.manager, self.member)
        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(self.seat(self.member).status, TeamMember.STATUS_REMOVED)
        self.assertFalse(self.app_reaches(tokens))
        self.assertEqual(self.signed_in_as(browser), self.member.pk)
        for line in logged.output:
            for private in (session_key, self.member.email, tokens["access_token"], tokens["refresh_token"]):
                self.assertNotIn(private, line)

        # They sign in again after the removal; the retry then ends only what was signed in before it.
        again = self.browser_of(self.member)
        (retry,) = self.retries.call_args_list
        SignOutRemovedTeammate.apply(kwargs=retry.kwargs).get()
        self.assertIsNone(self.signed_in_as(browser))
        self.assertEqual(self.signed_in_as(again), self.member.pk)

    def test_a_database_failure_still_signs_out_and_the_retry_disconnects_an_app_that_refreshed_meanwhile(
        self,
    ):
        browser = self.browser_of(self.member)
        tokens = self.grants(self.member)
        failing = Mock(side_effect=DatabaseError("the database went away"))
        with patch.dict(sso_sessions.REMOVAL_STEPS, {"connected_apps": failing}):
            self.assertEqual(self.remove_teammate(self.manager, self.member)["code"], 1)
        self.assertIsNone(self.signed_in_as(browser))
        self.assertTrue(self.app_reaches(tokens))

        refreshed = self.refresh(tokens).json()
        granted_after = self.grants(self.member)
        (retry,) = self.retries.call_args_list
        SignOutRemovedTeammate.apply(kwargs=retry.kwargs).get()
        self.assertFalse(self.app_reaches(refreshed))
        self.assertEqual(self.refresh(refreshed).status_code, 400)
        self.assertTrue(self.app_reaches(granted_after))

    def test_a_sign_out_the_session_server_never_finishes_is_told_to_staff_by_the_accounts_id(self):
        self.browser_of(self.member)
        with self.session_server_down():
            self.assertEqual(self.remove_teammate(self.manager, self.member)["code"], 1)
            (retry,) = self.retries.call_args_list
            SignOutRemovedTeammate.apply(kwargs=retry.kwargs)
        (told,) = EmailStaffNotification.delay.call_args_list
        self.assertIn(str(self.member.pk), told.kwargs["subject"])
        self.assertNotIn(self.member.email, told.kwargs["subject"] + told.kwargs["body"])


@require_settings()
class Test_SessionLength(SessionsMixin, TestCase):
    def test_the_sweep_ends_every_seats_sessions_older_than_the_limit_and_keeps_younger_ones(self):
        self.assertEqual(self.set_days(self.owner, "7")["code"], 1)
        member_old, member_app_old, member_young = (
            self.browser_of(self.member),
            self.app_of(self.member),
            self.browser_of(self.member),
        )
        owner_old, manager_unreadable = self.browser_of(self.owner), self.browser_of(self.manager)
        self.signed_in_ago(member_old, self.member, 8 * DAY)
        self.signed_in_ago(member_app_old, self.member, 8 * DAY)
        self.signed_in_ago(member_young, self.member, 6 * DAY)
        self.signed_in_ago(owner_old, self.owner, 7 * DAY + 60)
        unreadable_key = manager_unreadable.cookies[settings.SESSION_COOKIE_NAME].value
        session_server().hset(list_key(self.manager.pk), unreadable_key, "password||")
        tokens = self.grants(self.member)
        self.made_ago(self.member, 30 * DAY)

        EndLongTeamSessions()
        for ended in (member_old, member_app_old, owner_old, manager_unreadable):
            self.assertIsNone(self.signed_in_as(ended))
        self.assertEqual(self.signed_in_as(member_young), self.member.pk)
        self.assertTrue(self.app_reaches(tokens))

    def test_the_sweep_ends_nothing_for_anyone_the_limit_does_not_cover(self):
        self.assertEqual(self.set_days(self.owner, "1")["code"], 1)
        leaver = self.teammate("harborleft")
        self.assertEqual(self.post(leaver, "leave", team_id=self.team.pk)["code"], 1)
        nobody = self.person("onnoteam")
        # Bayport: Enterprise, a connection with no limit.
        self.assertEqual(self.choose(self.other_owner, team=self.other_team)["code"], 1)
        bayport_member = self.teammate("bayportnolimit", team=self.other_team)
        # Tidewater: Premium Team, keeping a number from when it was Enterprise.
        TeamSSOConnection.objects.create(
            team=self.plain_team, public_id=TeamSSOConnection.new_public_id(), protocol="oidc", session_days=1
        )
        plain_member = self.teammate("tidewaterleftover", team=self.plain_team)
        # Saltmarsh: Enterprise with a limit, no longer active.
        lapsed_owner = self.person("saltmarshowner")
        lapsed_team = self.enterprise_team(lapsed_owner, "Saltmarsh")
        TeamSSOConnection.objects.create(
            team=lapsed_team, public_id=TeamSSOConnection.new_public_id(), protocol="oidc", session_days=1
        )
        Team.objects.filter(pk=lapsed_team.pk).update(status=Team.STATUS_INACTIVE)

        uncovered = [
            leaver,
            nobody,
            self.other_owner,
            bayport_member,
            self.plain_owner,
            plain_member,
            lapsed_owner,
        ]
        browsers = {user.pk: self.browser_of(user) for user in uncovered}
        for user in uncovered:
            self.signed_in_ago(browsers[user.pk], user, 400 * DAY)
        EndLongTeamSessions()
        for user in uncovered:
            self.assertEqual(self.signed_in_as(browsers[user.pk]), user.pk, user.username)

    def test_setting_a_limit_ends_nothing_until_the_sweep(self):
        old = self.browser_of(self.member)
        self.signed_in_ago(old, self.member, 3 * DAY)
        self.assertEqual(self.set_days(self.owner, "1")["code"], 1)
        self.assertEqual(self.signed_in_as(old), self.member.pk)
        EndLongTeamSessions()
        self.assertIsNone(self.signed_in_as(old))

    def test_only_the_owner_of_an_enterprise_team_with_a_connection_sets_it_to_a_whole_number_in_its_range(
        self,
    ):
        for user, team, reason in (
            (self.manager, self.team, "not_allowed"),
            (self.member, self.team, "not_allowed"),
            (self.plain_owner, self.plain_team, "enterprise_only"),
            (self.other_owner, self.other_team, "no_connection"),
        ):
            with self.subTest(user.username):
                self.assert_refused(self.set_days(user, "7", team), reason)

        # The range the owner reads is the one the endpoint keeps to: 0, one past the largest, a negative number, a
        # fraction, a word, a digit that isn't a whole number, or nothing at all is refused with a sentence naming it.
        read = self.read(self.owner)["session_length"]
        self.assertTrue(read["can_change"])
        smallest, largest = read["min_days"], read["max_days"]
        for days in (str(smallest - 1), str(largest + 1), "-1", "7.5", "seven", "²"):
            with self.subTest(days):
                answer = self.set_days(self.owner, days)
                self.assert_refused(answer, "invalid_session_days")
                self.assertIn(str(largest), answer["message"])
        self.assert_refused(
            self.post(self.owner, "sso/session_days", team_id=self.team.pk), "invalid_session_days"
        )
        self.assertIsNone(TeamSSOConnection.objects.get(team=self.team).session_days)
        self.assertFalse(TeamActivity.objects.filter(action=sso_sessions.SESSION_DAYS_CHANGED).exists())

        # The smallest, the largest, any whole number between and no limit are taken, and each change is written to
        # Activity once.
        expected = []
        before = None
        for days in (smallest, largest, largest, 45, None):
            answer = self.set_days(self.owner, "" if days is None else " %s " % days)
            self.assertEqual(answer["session_length"]["days"], days, answer)
            if days != before:
                expected.append({"old_days": before, "days": days})
            before = days
        logged = TeamActivity.objects.filter(team=self.team, action=sso_sessions.SESSION_DAYS_CHANGED)
        self.assertEqual([entry.details for entry in logged.order_by("pk")], expected)

    def test_the_owner_reads_what_they_can_change_and_a_manager_reads_only_the_limit(self):
        self.assertEqual(self.set_days(self.owner, "30")["code"], 1)
        owner_read = self.read(self.owner)["session_length"]
        self.assertEqual((owner_read["days"], owner_read["can_change"]), (30, True))
        self.assertLessEqual(owner_read["min_days"], 30)
        self.assertGreaterEqual(owner_read["max_days"], 30)
        self.assertTrue(owner_read["hint"])
        manager_read = self.read(self.manager)["session_length"]
        self.assertEqual(
            (
                manager_read["days"],
                manager_read["min_days"],
                manager_read["max_days"],
                manager_read["can_change"],
                manager_read["hint"],
            ),
            (30, None, None, False, None),
        )
        # An Enterprise owner with no connection yet is told what it needs.
        unconnected = self.read(self.other_owner, team=self.other_team)["session_length"]
        self.assertFalse(unconnected["can_change"])
        self.assertEqual(unconnected["refusal"]["reason"], "no_connection")


@require_settings()
class Test_SessionLengthCost(SessionsMixin, TestCase):
    def record(self, run):
        """apps/profile/test_session_index.py Test_SessionListCost.record: (SQL, Redis commands, round trips)."""
        return test_session_index.Test_SessionListCost.record(self, run)

    def session_round_trips(self, round_trips):
        return round_trips.count(settings.SESSION_REDIS["db"])

    def test_with_no_team_limit_the_sweep_makes_one_query_and_reads_no_session(self):
        for user in (self.owner, self.manager, self.member, self.other_owner, self.plain_owner):
            self.signed_in_ago(self.browser_of(user), user, 400 * DAY)
        sql, commands, round_trips = self.record(EndLongTeamSessions)
        self.assertEqual((len(sql), commands, round_trips), (1, [], []))

    def test_the_sweep_reads_teammates_lists_a_batch_to_a_round_trip_and_ends_only_where_needed(self):
        self.assertEqual(self.set_days(self.owner, "7")["code"], 1)
        seats = [self.owner, self.manager, self.member] + [
            self.teammate("harborcost%s" % n) for n in range(2)
        ]
        for user in seats:
            self.signed_in_ago(self.browser_of(user), user, DAY)

        for batch_size in (sso_sessions.SWEEP_BATCH_SIZE, 2):
            with self.subTest(batch_size=batch_size), patch.object(
                sso_sessions, "SWEEP_BATCH_SIZE", batch_size
            ):
                sql, commands, round_trips = self.record(EndLongTeamSessions)
                self.assertEqual(len(sql), 1)
                self.assertEqual(self.session_round_trips(round_trips), math.ceil(len(seats) / batch_size))
                self.assertEqual({command[1] for command in commands}, {"HGETALL"})

        old = self.browser_of(self.member)
        self.signed_in_ago(old, self.member, 8 * DAY)
        sql, commands, round_trips = self.record(EndLongTeamSessions)
        self.assertIsNone(self.signed_in_as(old))
        written = [command for command in commands if command[1] not in ("HGETALL", "EXISTS")]
        self.assertTrue(written)
        member_keys = set(listed_sessions(self.member.pk)) | {list_key(self.member.pk)}
        session_key = old.cookies[settings.SESSION_COOKIE_NAME].value
        for command in written:
            self.assertTrue(any(key in command[2] for key in member_keys | {session_key}), command)

    def test_a_signed_in_teammates_requests_cost_the_same_with_a_limit_set(self):
        browser, app = self.browser_of(self.member), self.app_of(self.member)
        paths = ((browser, "/reader/feeds"), (app, "/reader/refresh_feeds"))
        before = {}
        for client, path in paths:
            client.get(path)
            before[path] = self.record(lambda: client.get(path))
        self.assertEqual(self.set_days(self.owner, "1")["code"], 1)
        for client, path in paths:
            with self.subTest(path):
                sql_before, commands_before, _ = before[path]
                sql, commands, _ = self.record(lambda: client.get(path))
                self.assertEqual(len(sql), len(sql_before))
                self.assertEqual(len(commands), len(commands_before))
                self.assertFalse([query for query in sql if "team_teamssoconnection" in query])
                self.assertFalse(
                    [command for command in commands if "usersessions:" in " ".join(command[1:])]
                )
