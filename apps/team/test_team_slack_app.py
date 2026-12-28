"""'Add to Slack' from the iOS and Android apps: the app's start, Slack sending the app's browser sheet back to the app's
own scheme with a handoff, and the app's finish, which connects the workspace (apps/team/slack_edits.py
start_app_install, land_app_install, finish_app_install; apps/team/views.py channel_slack_app_start,
channel_slack_callback, channel_slack_app_finish). Slack is stood in for as apps/team/test_team_slack.py does
(FakeSlack), and every other connection is refused, so no test reaches Slack or the network.

Ways this can fail, listed before the code (the C5 brief):
- someone with no seat, on another team, signed out, on a lapsed team, or while Slack isn't available starts;
- an unknown platform word or a challenge of the wrong shape is taken, or an unknown platform word raises;
- the web's install changes in any way, or a web state is taken as an app's or the reverse;
- the callback asks Slack anything or connects a workspace by itself;
- the handoff is the nonce or Slack's code, or finishes twice, or after the record ended;
- the browser is sent to a scheme or an address a request names, rather than the stored platform's;
- a cancel or an error in Slack, or a state too old, leaves a record a later callback or finish can use;
- a second callback of one state hands off again;
- a finish with a wrong secret connects, or leaves the record for another try;
- a finish by another person, for another team, or by the starter after losing their seat or their plan connects;
- an org wide install, one missing a scope or one without a bot token is kept, or its token isn't revoked;
- two starts by one person break each other, or a reconnect makes a second workspace row;
- Slack's code, the app's secret or a token shows in a log line, an answer, an Activity entry or an error report."""

import base64
import hashlib
import json as stdlib_json
import time
import urllib.parse
from types import SimpleNamespace
from unittest.mock import patch

import urllib3
from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core import signing
from django.db import connection
from django.test import TestCase, override_settings

from apps.api.social_auth import APP_SCHEMES
from apps.team import channel_posts, slack_api, slack_edits, slack_posts
from apps.team.models import Team, TeamActivity, TeamMember, TeamSlackWorkspace
from apps.team.test_team_slack import (
    KEY,
    OTHER_TOKEN,
    SLACK_SETTINGS,
    TOKEN,
    FakeSlack,
    installed,
    no_network,
    text,
)
from apps.team.tests import TeamClientMixin
from utils import log as logging

# apps/team/test_team_slack_app.py: the block of ids these tests give accounts, teams, channels and workspaces, which
# nobody else's tests use, so the Redis keys of their installs are these tests' own.
SLACK_APP_TEST_IDS = (
    ("auth_user", 960000),
    ("team_team", 960000),
    ("team_teamchannel", 960000),
    ("team_teamslackworkspace", 960000),
)
# test_team_slack_app.py: stand-ins for the app's secret and Slack's code, plain made up words.
VERIFIER = "the-secret-this-app-made-for-one-install-and-kept"
OTHER_VERIFIER = "a-secret-another-app-made-for-its-own-install"
CODE = "stand-in-code-slack-gave-the-browser-sheet"
CALLBACK = "/team/channels/slack/callback"
SCHEMES = (
    ("ios", "newsblur-auth"),
    ("android", "newsblur-auth-android"),
    ("android-alpha", "newsblur-auth-android-alpha"),
)


def challenge_of(verifier):
    """apps/team/test_team_slack_app.py: what an app sends as its challenge, the SHA-256 of its secret in base64url
    without padding."""
    return (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("utf-8")).digest())
        .decode("ascii")
        .rstrip("=")
    )


def state_of(address):
    return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(address).query)).get("state")


class SlackAppMixin(TeamClientMixin):
    """apps/team/test_team_slack_app.py: Harbor Dispatch with its owner, a manager and a member, someone on no team,
    and Bayport Courier, with the NewsBlur Slack app's four values and a channel key set."""

    def setUp(self):
        with connection.cursor() as cursor:
            for table, first_id in SLACK_APP_TEST_IDS:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        super().setUp()
        values = override_settings(**SLACK_SETTINGS)
        values.enable()
        self.addCleanup(values.disable)
        self.slack = FakeSlack()
        self.patch(slack_api, "_adapter", side_effect=lambda: self.slack)
        self.patch(urllib3.util.connection, "create_connection", side_effect=no_network)
        self.app_keys = []
        self.addCleanup(self.delete_install_keys)
        self.owner = self.person("slackappowner")
        self.team = self.create_team(self.owner, "Harbor Dispatch")
        self.manager = self.person("slackappmanager")
        self.add_member(self.team, self.manager, TeamMember.ROLE_MANAGER)
        self.member = self.person("slackappmember")
        self.add_member(self.team, self.member)
        self.outsider = self.person("slackappoutsider")
        self.other_owner = self.person("slackappother")
        self.other_team = self.create_team(self.other_owner, "Bayport Courier")

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def delete_install_keys(self):
        r = slack_edits._redis()
        # apps/team/test_team_slack_app.py: a handoff of these tests' accounts, or one whose record is gone, which
        # nothing can finish, including any a test made without reading it.
        to_delete = list(self.app_keys)
        for key in r.scan_iter(match="slack*", count=5000):
            s = text(key)
            if s.startswith("slackapphandoff:"):
                starter = text(r.hget("slackappoauth:%s" % text(r.get(key)), "user"))
                if not starter or starter.startswith("960"):
                    to_delete.append(key)
            elif s.startswith("slackappoauth:"):
                if text(r.hget(key, "user")).startswith("960"):
                    to_delete.append(key)
            elif s.startswith("slackoauth:"):
                if text(r.get(key)).startswith("960"):
                    to_delete.append(key)
        if to_delete:
            r.delete(*to_delete)

    def person(self, username):
        return User.objects.create_user(
            username=username, password="password", email="%s@example.com" % username
        )

    def app_start(self, user, platform="ios", verifier=VERIFIER, team=None, **extra):
        """apps/team/test_team_slack_app.py: the app's start, as the app signed in as user sends it."""
        data = {"team_id": (team or self.team).pk, "platform": platform, "challenge": challenge_of(verifier)}
        data.update(extra)
        answer = self.post(user, "channels/slack/app/start", **data)
        if answer.get("code") == 1:
            self.app_keys.append("slackappoauth:%s" % self.nonce_of(answer["url"]))
        return answer

    def nonce_of(self, address):
        return signing.loads(state_of(address), salt=slack_edits.APP_STATE_SALT)["nonce"]

    def sheet_back(self, address, **params):
        """apps/team/test_team_slack_app.py: Slack sending the app's browser sheet, which holds no NewsBlur session,
        back with the state of the authorize address and Slack's code, unless params says otherwise (None leaves a
        parameter out)."""
        query = {"code": CODE, "state": state_of(address)}
        query.update(params)
        return self.client_for(None).get(
            CALLBACK, {name: value for name, value in query.items() if value is not None}
        )

    def landing(self, response):
        """apps/team/test_team_slack_app.py: (scheme, host, query) of where the sheet was sent."""
        self.assertEqual(response.status_code, 302, response.content)
        where = urllib.parse.urlsplit(response["Location"])
        query = dict(urllib.parse.parse_qsl(where.query))
        if "handoff" in query:
            self.app_keys.append("slackapphandoff:%s" % query["handoff"])
        return where.scheme, where.netloc, query

    def handed_off(self, user=None, verifier=VERIFIER, platform="ios"):
        """apps/team/test_team_slack_app.py: an install started in user's app and approved in Slack: its handoff."""
        started = self.app_start(user or self.member, platform=platform, verifier=verifier)
        return self.landing(self.sheet_back(started["url"]))[2]["handoff"]

    def app_finish(self, user, handoff, verifier=VERIFIER, team=None):
        return self.post(
            user,
            "channels/slack/app/finish",
            team_id=(team or self.team).pk,
            handoff=handoff,
            verifier=verifier,
        )

    def assert_sent_nowhere(self, response):
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.has_header("Location"))
        self.assertTrue(response["Content-Type"].startswith("text/plain"))

    def entries(self, action):
        return list(TeamActivity.objects.filter(team=self.team, action=action).order_by("pk"))


class Test_AddToSlackFromTheApp(SlackAppMixin, TestCase):
    def test_the_app_connects_a_workspace_only_at_its_finish_for_whoever_started_it(self):
        web = self.client_for(self.member).get("/team/channels/slack/start", {"team_id": self.team.pk})
        web_asked = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(web["Location"]).query))
        started = self.app_start(self.member, platform="android")
        authorize = urllib.parse.urlsplit(started["url"])
        asked = dict(urllib.parse.parse_qsl(authorize.query))
        self.assertEqual("%s://%s%s" % authorize[:3], "https://slack.com/oauth/v2/authorize")
        # apps/team/test_team_slack_app.py: the web's client id, scopes and redirect address, with a state of its own.
        same = ("client_id", "scope", "redirect_uri")
        self.assertEqual([asked[name] for name in same], [web_asked[name] for name in same])
        self.assertNotEqual(asked["state"], web_asked["state"])
        nonce = self.nonce_of(started["url"])

        scheme, host, query = self.landing(self.sheet_back(started["url"]))
        self.assertEqual([scheme, host, list(query)], ["newsblur-auth-android", "team-slack", ["handoff"]])
        handoff = query["handoff"]
        self.assertNotIn(handoff, (nonce, CODE))
        # The callback asked Slack nothing and connected nothing. Slack's code waits in Redis, in the start's record,
        # which ends ten minutes after the start at the latest.
        self.assertEqual(self.slack.sent, [])
        self.assertFalse(TeamSlackWorkspace.objects.exists())
        r = slack_edits._redis()
        record = "slackappoauth:%s" % nonce
        self.assertEqual(text(r.hget(record, "code")), CODE)
        self.assertTrue(0 < r.pttl(record) <= 600 * 1000)
        self.assertTrue(0 < r.pttl("slackapphandoff:%s" % handoff) <= 600 * 1000)

        answer = self.app_finish(self.member, handoff)
        workspace = TeamSlackWorkspace.objects.get(team=self.team)
        self.assertEqual([answer["code"], answer["workspace_id"]], [1, workspace.pk])
        self.assertEqual([listed["workspace_id"] for listed in answer["workspaces"]], [workspace.pk])
        [exchange] = self.slack.calls("oauth.v2.access")
        sent = dict(urllib.parse.parse_qsl(exchange.body))
        self.assertEqual([sent["code"], sent["redirect_uri"]], [CODE, asked["redirect_uri"]])
        self.assertEqual([workspace.installed_by, workspace.slack_team_id], [self.member, "T0HARBOR"])
        self.assertEqual(Fernet(KEY.encode()).decrypt(workspace.token.encode()).decode(), TOKEN)
        [entry] = self.entries("slack_connected")
        self.assertEqual(
            [entry.actor, entry.details],
            [self.member, {"workspace_id": workspace.pk, "name": "Harbor Dispatch"}],
        )

        # The finish took the record: a second finish finds nothing, and nothing of the install is left.
        self.assertEqual(self.app_finish(self.member, handoff)["reason"], "invalid_handoff")
        self.assertEqual(len(self.slack.calls("oauth.v2.access")), 1)
        self.assertEqual(r.exists(record, "slackapphandoff:%s" % handoff), 0)

    def test_each_platform_lands_on_its_own_scheme_and_no_request_names_where_the_browser_goes(self):
        elsewhere = "https://elsewhere.example/"
        for platform, scheme in SCHEMES:
            with self.subTest(platform=platform):
                other = "android" if platform == "ios" else "ios"
                named = {"platform": other, "scheme": "https", "redirect_uri": elsewhere, "next": elsewhere}
                started = self.app_start(self.member, platform=platform)
                landed = self.landing(self.sheet_back(started["url"], **named))
                self.assertEqual([landed[0], landed[1], list(landed[2])], [scheme, "team-slack", ["handoff"]])
                started = self.app_start(self.member, platform=platform)
                cancelled = self.landing(
                    self.sheet_back(started["url"], code=None, error="access_denied", **named)
                )
                self.assertEqual(cancelled, (scheme, "team-slack", {"reason": "cancelled"}))

        # apps/team/test_team_slack_app.py: a platform word the server stops knowing while Slack has the sheet sends it
        # nowhere, and raises nothing.
        started = self.app_start(self.member, platform="android-alpha")
        with patch.dict(APP_SCHEMES):
            del APP_SCHEMES["android-alpha"]
            self.assert_sent_nowhere(self.sheet_back(started["url"]))

    def test_a_cancel_or_an_error_in_slack_goes_back_to_the_app_and_leaves_nothing_to_finish(self):
        r = slack_edits._redis()
        started = self.app_start(self.member)
        cancelled = self.landing(self.sheet_back(started["url"], code=None, error="access_denied"))
        self.assertEqual(cancelled, ("newsblur-auth", "team-slack", {"reason": "cancelled"}))
        self.assertFalse(r.exists("slackappoauth:%s" % self.nonce_of(started["url"])))
        # apps/team/test_team_slack_app.py: the same state come back with a code, as a later callback would.
        self.assert_sent_nowhere(self.sheet_back(started["url"]))

        for params in ({"code": None, "error": "invalid_team_for_non_distributed_app"}, {"code": None}):
            with self.subTest(**params):
                started = self.app_start(self.member)
                landed = self.landing(self.sheet_back(started["url"], **params))
                self.assertEqual(landed[2], {"reason": "slack_error"})
                self.assert_sent_nowhere(self.sheet_back(started["url"]))
        self.assertEqual(self.slack.sent, [])
        self.assertFalse(TeamSlackWorkspace.objects.exists())

    def test_a_finish_with_another_secret_connects_nothing_and_cannot_be_tried_again(self):
        handoff = self.handed_off()
        wrong = self.app_finish(self.member, handoff, verifier=OTHER_VERIFIER)
        self.assertEqual([wrong["code"], wrong["reason"]], [-1, "invalid_verifier"])
        self.assertTrue(wrong["message"])
        self.assertEqual(self.app_finish(self.member, handoff)["reason"], "invalid_handoff")
        # apps/team/test_team_slack_app.py: no secret at all, or the challenge sent back as if it were the secret.
        for verifier in ("", challenge_of(VERIFIER)):
            handoff = self.handed_off()
            self.assertEqual(
                self.app_finish(self.member, handoff, verifier=verifier)["reason"], "invalid_verifier"
            )
            self.assertEqual(self.app_finish(self.member, handoff)["reason"], "invalid_handoff")
        self.assertEqual(self.slack.sent, [])
        self.assertFalse(TeamSlackWorkspace.objects.exists())

    def test_only_whoever_started_it_on_that_team_still_holding_a_seat_on_an_active_team_finishes(self):
        # apps/team/test_team_slack_app.py: a teammate holding the handoff and the secret.
        handoff = self.handed_off()
        self.assertEqual(self.app_finish(self.manager, handoff)["reason"], "install_not_yours")
        self.assertEqual(self.app_finish(self.member, handoff)["reason"], "invalid_handoff")
        # Someone on another team.
        handoff = self.handed_off()
        refused = self.app_finish(self.other_owner, handoff, team=self.other_team)
        self.assertEqual(refused["reason"], "install_not_yours")
        # The starter, who lost their seat since.
        handoff = self.handed_off(self.manager)
        TeamMember.objects.filter(team=self.team, user=self.manager).update(status=TeamMember.STATUS_REMOVED)
        self.assertEqual(self.app_finish(self.manager, handoff)["reason"], "not_found")
        # The starter, now on another team.
        handoff = self.handed_off()
        TeamMember.objects.filter(team=self.team, user=self.member).update(status=TeamMember.STATUS_REMOVED)
        self.add_member(self.other_team, self.member)
        refused = self.app_finish(self.member, handoff, team=self.other_team)
        self.assertEqual(refused["reason"], "install_not_yours")
        # The starter, whose team's plan ended since.
        handoff = self.handed_off(self.owner)
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(self.app_finish(self.owner, handoff)["reason"], "notifications_inactive")
        self.assertEqual(self.slack.sent, [])
        self.assertFalse(TeamSlackWorkspace.objects.exists())

    def test_a_start_needs_a_seat_an_active_plan_a_known_platform_and_a_challenge_of_the_right_shape(self):
        self.assertEqual(self.app_start(self.outsider)["reason"], "not_found")
        self.assertEqual(self.app_start(self.other_owner)["reason"], "not_found")
        signed_out = self.client_for(None).post(
            "/team/channels/slack/app/start",
            {"team_id": self.team.pk, "platform": "ios", "challenge": challenge_of(VERIFIER)},
        )
        self.assertEqual(signed_out.status_code, 403)
        for word in ("", "web", "IOS", "newsblur-auth", "ios://complete", "https://elsewhere.example"):
            with self.subTest(platform=word):
                self.assertEqual(self.app_start(self.member, platform=word)["reason"], "invalid_platform")
        good = challenge_of(VERIFIER)
        for challenge in (
            "",
            hashlib.sha256(VERIFIER.encode()).hexdigest(),
            good[:-1],
            good + "A",
            good + "=",
            "+" + good[1:],
            "/" + good[1:],
            " " + good[1:],
        ):
            with self.subTest(challenge=challenge):
                self.assertEqual(
                    self.app_start(self.member, challenge=challenge)["reason"], "invalid_challenge"
                )
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(self.app_start(self.member)["reason"], "notifications_inactive")
        self.assertEqual(self.app_keys, [])

    def test_two_starts_by_one_person_each_finish_and_the_second_reconnects_the_same_workspace(self):
        first = self.app_start(self.member)
        second = self.app_start(self.member, verifier=OTHER_VERIFIER)
        second_handoff = self.landing(self.sheet_back(second["url"]))[2]["handoff"]
        first_handoff = self.landing(self.sheet_back(first["url"]))[2]["handoff"]
        connected = self.app_finish(self.member, first_handoff)
        self.slack.answers["oauth.v2.access"] = [installed(token=OTHER_TOKEN)]
        again = self.app_finish(self.member, second_handoff, verifier=OTHER_VERIFIER)
        workspace = TeamSlackWorkspace.objects.get(team=self.team)
        self.assertEqual([connected["workspace_id"], again["workspace_id"]], [workspace.pk, workspace.pk])
        self.assertEqual(Fernet(KEY.encode()).decrypt(workspace.token.encode()).decode(), OTHER_TOKEN)
        actions = TeamActivity.objects.filter(team=self.team, action__startswith="slack_").order_by("pk")
        self.assertEqual([entry.action for entry in actions], ["slack_connected", "slack_reconnected"])

    def test_a_web_state_goes_the_webs_way_and_an_apps_the_apps(self):
        browser = self.client_for(self.member)
        web_state = state_of(browser.get("/team/channels/slack/start", {"team_id": self.team.pk})["Location"])
        app_state = state_of(self.app_start(self.member)["url"])
        # apps/team/test_team_slack_app.py: an app's state, even in the browser that started the web's install,
        # lands in the app and connects nothing.
        landed = self.landing(browser.get(CALLBACK, {"code": CODE, "state": app_state}))
        self.assertEqual(landed[:2], ("newsblur-auth", "team-slack"))
        self.assertFalse(TeamSlackWorkspace.objects.exists())

        def web_landing(client, state):
            response = client.get(CALLBACK, {"code": CODE, "state": state})
            self.assertEqual(response.status_code, 302)
            where = urllib.parse.urlsplit(response["Location"])
            self.assertEqual([where.scheme, where.netloc, where.path], ["", "", "/"])
            return dict(urllib.parse.parse_qsl(where.query))

        # A web state with no session, or a state signed by neither, is the web's refusal, as it always was.
        self.assertEqual(web_landing(self.client_for(None), web_state)["reason"], "invalid_state")
        self.assertEqual(web_landing(self.client_for(None), "not-a-state")["reason"], "invalid_state")
        # The web's own state, in the browser that started it, connects on the web, after the app's callback.
        web_state = state_of(browser.get("/team/channels/slack/start", {"team_id": self.team.pk})["Location"])
        workspace_id = web_landing(browser, web_state)["slack"]
        self.assertEqual(TeamSlackWorkspace.objects.get(team=self.team).pk, int(workspace_id))
        self.assertEqual(len(self.slack.calls("oauth.v2.access")), 1)

    def test_an_install_too_old_ended_or_called_back_already_sends_the_browser_nowhere(self):
        r = slack_edits._redis()
        started = self.app_start(self.member)
        self.patch(signing, "time", new=SimpleNamespace(time=lambda: time.time() + 11 * 60))
        self.assert_sent_nowhere(self.sheet_back(started["url"]))
        self.patch(signing, "time", new=time)
        self.assertIsNone(r.hget("slackappoauth:%s" % self.nonce_of(started["url"]), "code"))

        started = self.app_start(self.member)
        r.delete("slackappoauth:%s" % self.nonce_of(started["url"]))
        self.assert_sent_nowhere(self.sheet_back(started["url"]))

        # apps/team/test_team_slack_app.py: one state called back twice hands off once, and that handoff finishes
        # with the first callback's code.
        started = self.app_start(self.member)
        handoff = self.landing(self.sheet_back(started["url"]))[2]["handoff"]
        self.assert_sent_nowhere(self.sheet_back(started["url"], code="stand-in-code-of-a-second-callback"))
        self.assertEqual(self.app_finish(self.member, handoff)["code"], 1)
        [exchange] = self.slack.calls("oauth.v2.access")
        self.assertEqual(dict(urllib.parse.parse_qsl(exchange.body))["code"], CODE)

    def test_an_org_wide_install_or_one_missing_a_scope_from_the_app_is_refused_and_its_token_revoked(self):
        org_wide = installed(
            slack_team=None, is_enterprise_install=True, enterprise={"id": "E0GRID", "name": "Grid"}
        )
        for answer, reason in (
            (org_wide, "enterprise_install"),
            (installed(scope="chat:write,chat:write.public,channels:read"), "missing_scope"),
            (installed(token_type="user"), "slack_error"),
        ):
            with self.subTest(reason=reason):
                handoff = self.handed_off()
                self.slack.answers["oauth.v2.access"] = [answer]
                refused = self.app_finish(self.member, handoff)
                self.assertEqual([refused["code"], refused["reason"]], [-1, reason])
                self.assertTrue(refused["message"])
        revoked = self.slack.calls("auth.revoke")
        self.assertEqual([self.slack.bearer(request) for request in revoked], ["Bearer %s" % TOKEN] * 3)
        self.assertFalse(TeamSlackWorkspace.objects.exists())
        self.assertEqual(self.entries("slack_connected"), [])

    def test_while_slack_or_the_channel_key_is_missing_the_app_cannot_start_or_finish(self):
        handoff = self.handed_off()
        waiting = self.app_start(self.member)
        with override_settings(SLACK_CLIENT_SECRET=""):
            self.assertEqual(self.app_start(self.member)["reason"], "slack_unavailable")
            self.assertEqual(self.app_finish(self.member, handoff)["reason"], "slack_unavailable")
            landed = self.landing(self.sheet_back(waiting["url"]))
            self.assertEqual(landed, ("newsblur-auth", "team-slack", {"reason": "slack_unavailable"}))
        with override_settings(TEAM_CHANNEL_KEYS=[]):
            self.assertEqual(self.app_start(self.member)["reason"], "channels_unavailable")
            self.assertEqual(self.app_finish(self.member, handoff)["reason"], "channels_unavailable")
        self.assertEqual(self.slack.sent, [])
        # apps/team/test_team_slack_app.py: a finish refused before the record was read leaves it to finish later.
        self.assertEqual(self.app_finish(self.member, handoff)["code"], 1)


class Test_SlackAppInstallKeptSecret(SlackAppMixin, TestCase):
    def test_slacks_code_the_apps_secret_and_the_token_reach_no_log_line_answer_activity_entry_or_report(
        self,
    ):
        lines, reports = [], []
        for name in ("info", "error", "debug", "warning"):
            self.patch(logging, name, side_effect=lambda message, kept=lines: kept.append(str(message)))
        self.patch(
            logging, "user", side_effect=lambda user, message, *args, **kwargs: lines.append(str(message))
        )
        for module in (slack_api, slack_posts, channel_posts):
            self.patch(
                module,
                "capture_message",
                side_effect=lambda message, *args, **kwargs: reports.append(message),
            )
        answers = []
        started = self.app_start(self.member)
        landed = self.sheet_back(started["url"])
        answers += [started, landed["Location"]]
        handoff = self.landing(landed)[2]["handoff"]
        answers.append(self.app_finish(self.member, handoff, verifier=OTHER_VERIFIER))
        for answer in ({"ok": False, "error": "invalid_code"}, installed(scope="chat:write")):
            handoff = self.handed_off()
            self.slack.answers["oauth.v2.access"] = [answer]
            answers.append(self.app_finish(self.member, handoff))
        answers.append(self.app_finish(self.member, self.handed_off()))
        answers.append(self.get(self.member, "channels", team_id=self.team.pk))
        started = self.app_start(self.member)
        answers.append(self.sheet_back(started["url"], code=None, error="access_denied")["Location"])
        answers.append(self.sheet_back(started["url"]).content.decode("utf-8"))

        self.assertTrue(any("invalid_code" in line for line in lines))
        details = [entry.details for entry in TeamActivity.objects.filter(team=self.team)]
        everything = stdlib_json.dumps([lines, reports, details, answers])
        for kept in (CODE, VERIFIER, OTHER_VERIFIER, TOKEN):
            self.assertNotIn(kept, everything)
