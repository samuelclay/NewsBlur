"""A team's Slack workspaces and Slack channels: "Add to Slack" and its callback, the list, the picker, picking,
posting, Slack's answers, disconnecting, and Slack's events and interactivity requests (apps/team/slack_edits.py,
apps/team/slack_posts.py, apps/team/slack_api.py, apps/team/views.py). Slack is stood in for at the transport
apps/team/slack_api.py hands utils/url_safety.py public_session (FakeSlack), answering as Slack's documentation shapes
its answers, and every other connection is refused, so no test reaches Slack or the network.

Ways this can fail, listed before the code (design 2's 12b "Fails if", the reconcile's C3 row and the brief):
- someone with no seat on the team connects, someone on another team connects into this one, or a lapsed team
  connects, picks or posts;
- a state from another session, person or team is accepted, a callback is replayed, a callback completes for someone
  who lost their seat after starting, or a state is accepted after ten minutes;
- an org wide install is kept, an install missing any of the four scopes is kept, or a refused install leaves its
  token unrevoked;
- the connector isn't recorded as installed_by and in the Activity entry, member or not;
- a reconnect makes a second workspace row, drops the channels, or leaves them paused;
- the token is sealed with anything but TEAM_CHANNEL_KEYS, or shows in an answer, a log line, an Activity entry or
  an error report;
- Slack is offered, or an endpoint works, with one of its settings or the channel key empty;
- the picker makes more than 10 calls for one reading, or calls Slack again within 60 seconds without refresh;
- a public channel needs an invite, a private channel Slack doesn't list is picked, a channel is picked twice for a
  team or past the team's 20, or a channel of another team's workspace is picked;
- a post's text is over 200 characters, or a title holding <, > or & breaks the post or makes a link;
- not_in_channel or channel_not_found doesn't break a private channel, restricted_action (or a narrower variant)
  doesn't break the channel, or invalid_blocks breaks it;
- a 429 counts against the channel or is tried again before its Retry-After, or two posts to one channel go out at
  once;
- a token Slack says is gone leaves a channel working, or sends an email per channel, misses an active
  teammate, or sends twice for a repeated event;
- an unsigned or old event is acted on, the challenge is answered to an unsigned request, an event for another app's
  id is acted on, or the interact endpoint acts on anything;
- disconnecting leaves a channel or a channel only rule behind, deletes a rule that still sends to people, or ends
  another team's workspace on the same Slack;
- a team with no Slack workspace pays a query more for its channel list."""

import datetime
import hashlib
import hmac
import json as stdlib_json
import time
import urllib.parse
import zlib
from types import SimpleNamespace

import requests
import urllib3
from cryptography.fernet import Fernet
from django.contrib.auth.models import User
from django.core import mail, signing
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.notifications.tasks import PostToTeamChannel
from apps.profile.models import MSentEmail
from apps.rss_feeds.models import Feed, MStory
from apps.team import channel_posts, slack_api, slack_edits, slack_posts
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamFolder,
    TeamMember,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamSlackWorkspace,
)
from apps.team.tasks import EmailTeamChannelPaused, EmailTeamSlackRemoved, SlackWorkspaceRevoked
from apps.team.tests import TeamClientMixin
from utils import log as logging

# apps/team/test_team_slack.py: the block of ids these tests give accounts, teams, channels, workspaces and sites,
# which nobody else's tests use, so the Redis keys of a channel or a workspace are these tests' own.
SLACK_TEST_IDS = (
    ("auth_user", 956000),
    ("feeds", 994016000),
    ("team_team", 956000),
    ("team_teamchannel", 956000),
    ("team_teamslackworkspace", 956000),
)
KEY = Fernet.generate_key().decode("ascii")
# test_team_slack.py: stand-ins for a bot token, made up and deliberately not in the shape Slack gives its tokens.
TOKEN = "stand-in-bot-token-of-the-first-install"
OTHER_TOKEN = "stand-in-bot-token-of-the-second-install"
APP_ID = "A0NEWSBLUR"
SIGNING_SECRET = "8f742231b10e8888abcd99yyyzzz85a5"
SLACK_SETTINGS = {
    "SLACK_APP_ID": APP_ID,
    "SLACK_CLIENT_ID": "1111.2222",
    "SLACK_CLIENT_SECRET": "client-secret-3333",
    "SLACK_SIGNING_SECRET": SIGNING_SECRET,
    "TEAM_CHANNEL_KEYS": [KEY],
}
SCOPE = "chat:write,chat:write.public,channels:read,groups:read"


def installed(token=TOKEN, scope=SCOPE, slack_team=("T0HARBOR", "Harbor Dispatch"), **extra):
    """oauth.v2.access's answer for a bot install, as Slack's documentation gives its fields."""
    answer = {
        "ok": True,
        "access_token": token,
        "token_type": "bot",
        "scope": scope,
        "bot_user_id": "U0BOT1234",
        "app_id": APP_ID,
        "team": {"id": slack_team[0], "name": slack_team[1]} if slack_team else None,
        "enterprise": None,
        "is_enterprise_install": False,
        "authed_user": {"id": "U0PRIYA"},
    }
    answer.update(extra)
    return answer


def channel_page(*channels, next_cursor=""):
    return {"ok": True, "channels": list(channels), "response_metadata": {"next_cursor": next_cursor}}


COURTS = {"id": "C0COURTS", "name": "courts-alerts", "is_private": False, "num_members": 12}
TRANSIT = {"id": "C0TRANSIT", "name": "transit-desk", "is_private": False, "num_members": 4}
LEGAL = {"id": "G0LEGAL", "name": "legal-desk", "is_private": True, "num_members": 3}


class FakeSlack(requests.adapters.BaseAdapter):
    """apps/team/test_team_slack.py: Slack's Web API. It keeps each request as (method, request) and answers each
    method with the next of its answers: a dict (200 with that JSON), (status, dict, headers), or an exception to
    raise; then with its default. during_send runs inside the next send, as another post at that moment would.
    """

    def __init__(self):
        super().__init__()
        self.sent = []
        self.answers = {}
        self.during_send = None
        self.defaults = {
            "oauth.v2.access": installed(),
            "auth.revoke": {"ok": True, "revoked": True},
            "conversations.list": channel_page(COURTS, TRANSIT, LEGAL),
            "chat.postMessage": {"ok": True, "channel": "C0COURTS", "ts": "1765112400.000100"},
        }

    def send(self, request, **kwargs):
        method = urllib.parse.urlsplit(request.url).path.rsplit("/", 1)[-1]
        self.sent.append((method, request))
        if self.during_send:
            during, self.during_send = self.during_send, None
            during()
        queued = self.answers.get(method) or []
        answer = queued.pop(0) if queued else self.defaults[method]
        if isinstance(answer, Exception):
            raise answer
        status, body, headers = answer if isinstance(answer, tuple) else (200, answer, {})
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers)
        response.headers["Content-Type"] = "application/json; charset=utf-8"
        response._content = stdlib_json.dumps(body).encode("utf-8")
        response.request = request
        response.url = request.url
        return response

    def close(self):
        pass

    def calls(self, method):
        return [request for name, request in self.sent if name == method]

    def bearer(self, request):
        return request.headers.get("Authorization")


def text(value):
    """A Redis value as text, whichever way the pool answers."""
    return value.decode("utf-8") if isinstance(value, bytes) else (value or "")


def address(message):
    """The address an email went to, without the name before it."""
    return message.to[0].split("<")[-1].rstrip(">")


def no_network(*args, **kwargs):
    raise AssertionError("apps/team/test_team_slack.py: a test tried to open a connection")


def signed(body, timestamp=None, secret=SIGNING_SECRET):
    """The headers Slack signs a request with: v0= and the hex HMAC SHA256 of v0:<timestamp>:<raw body>."""
    timestamp = str(int(time.time()) if timestamp is None else timestamp)
    digest = hmac.new(secret.encode(), b"v0:" + timestamp.encode() + b":" + body, hashlib.sha256).hexdigest()
    return {"HTTP_X_SLACK_REQUEST_TIMESTAMP": timestamp, "HTTP_X_SLACK_SIGNATURE": "v0=" + digest}


class SlackMixin(TeamClientMixin):
    """apps/team/test_team_slack.py: Harbor Dispatch with its owner, a manager and a member, someone on no team, and
    Bayport Courier, with the NewsBlur Slack app's four values and a channel key set."""

    def setUp(self):
        with connection.cursor() as cursor:
            for table, first_id in SLACK_TEST_IDS:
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
        self.addCleanup(self.delete_slack_keys)
        self.retries = self.patch(PostToTeamChannel, "apply_async")
        for task in (PostToTeamChannel, EmailTeamChannelPaused, EmailTeamSlackRemoved, SlackWorkspaceRevoked):
            self.patch(task, "delay", side_effect=lambda task=task, **kwargs: task.apply(kwargs=kwargs).get())
        self.owner = self.person("slackowner")
        self.team = self.create_team(self.owner, "Harbor Dispatch")
        self.manager = self.person("slackmanager")
        self.add_member(self.team, self.manager, TeamMember.ROLE_MANAGER)
        self.member = self.person("slackmember")
        self.add_member(self.team, self.member)
        self.outsider = self.person("slackoutsider")
        self.other_owner = self.person("slackother")
        self.other_team = self.create_team(self.other_owner, "Bayport Courier")
        user_ids = [self.owner.pk, self.manager.pk, self.member.pk, self.other_owner.pk]
        self.addCleanup(MSentEmail._get_collection().delete_many, {"receiver_user_id": {"$in": user_ids}})

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def delete_slack_keys(self):
        r = slack_edits._redis()
        prefixes = (
            "team_channel_post:956",
            "team_channel_test:956",
            "team_channel_slack:956",
            "team_slack_channels:956",
        )
        to_delete = []
        for key in r.scan_iter(count=5000):
            s = text(key)
            if s.startswith(prefixes):
                to_delete.append(key)
            elif s.startswith("slackoauth:") and text(r.get(key)).startswith("956"):
                to_delete.append(key)
        if to_delete:
            r.delete(*to_delete)

    def person(self, username):
        return User.objects.create_user(
            username=username, password="password", email="%s@example.com" % username
        )

    def start(self, client, team=None):
        """apps/team/test_team_slack.py: "Add to Slack" in client's browser: where it is sent and the state."""
        response = client.get("/team/channels/slack/start", {"team_id": (team or self.team).pk})
        self.assertEqual(response.status_code, 302)
        location = response["Location"]
        query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(location).query))
        return location, query.get("state")

    def callback(self, client, state, **params):
        """apps/team/test_team_slack.py: Slack sending the browser back. The query the browser lands on."""
        params.setdefault("code", "1234.5678.abcd")
        response = client.get("/team/channels/slack/callback", dict(params, state=state))
        self.assertEqual(response.status_code, 302)
        landing = urllib.parse.urlsplit(response["Location"])
        self.assertEqual(landing.path, "/")
        return dict(urllib.parse.parse_qsl(landing.query))

    def install(self, user, team=None, answer=None):
        client = self.client_for(user)
        location, state = self.start(client, team)
        if state is None:
            # apps/team/test_team_slack.py: the start sent the browser straight back, refused.
            return dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(location).query))
        if answer:
            self.slack.answers["oauth.v2.access"] = [answer]
        return self.callback(client, state)

    def connected(self, user=None, team=None, answer=None):
        landing = self.install(user or self.member, team, answer)
        self.assertNotEqual(landing.get("slack"), "failed", landing)
        return TeamSlackWorkspace.objects.get(pk=int(landing["slack"]))

    def pick(self, user, workspace, slack_channel_id, team=None):
        return self.post(
            user,
            "channels/slack/pick",
            team_id=(team or self.team).pk,
            workspace_id=workspace.pk,
            slack_channel_id=slack_channel_id,
        )

    def picker(self, user, workspace, team=None, **extra):
        return self.get(
            user,
            "channels/slack/channels",
            team_id=(team or self.team).pk,
            workspace_id=workspace.pk,
            **extra,
        )

    def listing(self, user, team=None):
        return self.get(user, "channels", team_id=(team or self.team).pk)

    def run_committed(self, work):
        """work, with what it queued for after its commit run then, as a worker's commit would."""
        queued = len(connection.run_on_commit)
        result = work()
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        return result

    def entries(self, action, team=None):
        return list(TeamActivity.objects.filter(team=team or self.team, action=action).order_by("pk"))


class SlackPostsMixin(SlackMixin):
    """apps/team/test_team_slack.py: Harbor Dispatch's member connected its Slack and picked #courts-alerts, which
    the rule of its folder Courts posts to, and the site Bayport Ledger has a story."""

    def setUp(self):
        super().setUp()
        self.workspace = self.connected()
        self.channel_id = self.pick(self.member, self.workspace, "C0COURTS")["channel_id"]
        root = TeamFolder.root_of(self.team)
        self.courts = TeamFolder.objects.create(
            team=self.team, parent=root, title="Courts", audience=TeamFolder.AUDIENCE_EVERYONE
        )
        Team.bump_folders_version(self.team.pk)
        self.rule = TeamNotificationRule.objects.create(
            team=self.team, team_folder=self.courts, trigger="every", phone=True
        )
        TeamNotificationRuleChannel.objects.create(rule=self.rule, channel_id=self.channel_id)
        self.feed = Feed.objects.create(
            feed_address="https://ledger.example.com/feed.xml",
            feed_link="https://ledger.example.com/",
            feed_title="Bayport Ledger",
        )
        self.addCleanup(MStory._get_collection().delete_many, {"story_feed_id": self.feed.pk})
        self.story_hash = self.story("a1b2c3", "Port expansion approved")
        self.slack.sent.clear()

    def story(self, guid, title, content="<p>The harbor <b>board</b> voted 5 to 2 on Tuesday.</p>"):
        story_hash = "%s:%s" % (self.feed.pk, guid)
        MStory._get_collection().insert_one(
            {
                "story_feed_id": self.feed.pk,
                "story_hash": story_hash,
                "story_guid": guid,
                "story_title": title,
                "story_permalink": "https://ledger.example.com/%s" % guid,
                "story_author_name": "Ana Ruiz",
                "story_date": datetime.datetime(2026, 12, 1, 9, 0),
                "story_content_z": zlib.compress(content.encode("utf-8")),
                "image_urls": ["https://ledger.example.com/%s.jpg" % guid],
            }
        )
        return story_hash

    def deliver(self, story_hash=None, channel_id=None, **kwargs):
        kwargs.setdefault("rule_id", self.rule.pk)
        return self.run_committed(
            lambda: channel_posts.deliver(
                channel_id or self.channel_id, "story", story_hash=story_hash or self.story_hash, **kwargs
            )
        )

    def channel(self, channel_id=None):
        return TeamChannel.objects.get(pk=channel_id or self.channel_id)

    def posted(self):
        return [stdlib_json.loads(request.body) for request in self.slack.calls("chat.postMessage")]


class Test_ConnectingSlack(SlackMixin, TestCase):
    def test_anyone_holding_a_seat_connects_a_workspace_recorded_as_them_with_its_token_sealed(self):
        client = self.client_for(self.member)
        location, state = self.start(client)
        authorize = urllib.parse.urlsplit(location)
        asked = dict(urllib.parse.parse_qsl(authorize.query))
        self.assertEqual("%s://%s%s" % authorize[:3], "https://slack.com/oauth/v2/authorize")
        self.assertEqual(asked["scope"], SCOPE)
        self.assertEqual(asked["client_id"], "1111.2222")
        self.assertTrue(asked["redirect_uri"].startswith("https://"))
        self.assertTrue(asked["redirect_uri"].endswith("/team/channels/slack/callback"))

        landing = self.callback(client, state)
        workspace = TeamSlackWorkspace.objects.get(team=self.team)
        self.assertEqual(landing, {"next": "team", "team_tab": "notifications", "slack": str(workspace.pk)})
        [exchange] = self.slack.calls("oauth.v2.access")
        sent = dict(urllib.parse.parse_qsl(exchange.body))
        self.assertEqual([sent["code"], sent["redirect_uri"]], ["1234.5678.abcd", asked["redirect_uri"]])
        self.assertEqual(
            [
                workspace.slack_team_id,
                workspace.slack_team_name,
                workspace.bot_user_id,
                workspace.installed_by,
            ],
            ["T0HARBOR", "Harbor Dispatch", "U0BOT1234", self.member],
        )
        # apps/team/test_team_slack.py: sealed with the channel key alone, and never kept in the clear.
        self.assertNotIn(TOKEN, workspace.token)
        self.assertEqual(Fernet(KEY.encode()).decrypt(workspace.token.encode()).decode(), TOKEN)
        [entry] = self.entries("slack_connected")
        self.assertEqual(
            [entry.actor, entry.details],
            [self.member, {"workspace_id": workspace.pk, "name": "Harbor Dispatch"}],
        )
        listed = self.listing(self.member)
        self.assertTrue(listed["slack_available"])
        self.assertEqual(
            listed["workspaces"],
            [
                {
                    "workspace_id": workspace.pk,
                    "name": "Harbor Dispatch",
                    "status": "working",
                    "connected_by": {"user_id": self.member.pk, "username": "slackmember"},
                    "connected_date": workspace.installed_date.strftime("%Y-%m-%dT%H:%M:%SZ"),
                    "revoked_date": None,
                    "channel_ids": [],
                }
            ],
        )

    def test_a_state_from_another_session_or_team_used_twice_taken_already_or_too_old_is_refused(self):
        client = self.client_for(self.member)
        _, state = self.start(client)
        # apps/team/test_team_slack.py: the same person in a browser that didn't start it.
        self.assertEqual(self.callback(self.client_for(self.member), state)["reason"], "invalid_state")
        # A state made for this team, its signature broken by naming another.
        forged = signing.dumps(
            dict(signing.loads(state, salt="team-slack-oauth"), team=self.other_team.pk), salt="other"
        )
        self.assertEqual(self.callback(client, forged)["reason"], "invalid_state")

        # A callback whose nonce another callback took first, as two at once would.
        _, state = self.start(client)
        slack_edits._redis().delete("slackoauth:%s" % signing.loads(state, salt="team-slack-oauth")["nonce"])
        self.assertEqual(self.callback(client, state)["reason"], "invalid_state")

        # Ten minutes on, a state has expired.
        _, state = self.start(client)
        later = SimpleNamespace(time=lambda: time.time() + 11 * 60)
        self.patch(signing, "time", new=later)
        self.assertEqual(self.callback(client, state)["reason"], "expired")
        self.patch(signing, "time", new=time)

        # Once completed, the same callback again connects nothing more.
        _, state = self.start(client)
        self.assertIn("slack", self.callback(client, state))
        self.assertEqual(self.callback(client, state)["reason"], "invalid_state")
        self.assertEqual(len(self.slack.calls("oauth.v2.access")), 1)
        self.assertEqual(TeamSlackWorkspace.objects.count(), 1)

    def test_no_seat_a_seat_lost_after_starting_or_a_lapsed_team_connects_nothing(self):
        self.assertEqual(self.install(self.outsider)["reason"], "not_found")
        self.assertEqual(self.install(self.other_owner, team=self.team)["reason"], "not_found")
        anonymous = self.client_for(None)
        response = anonymous.get("/team/channels/slack/start", {"team_id": self.team.pk})
        self.assertIn("reason=not_found", response["Location"])

        client = self.client_for(self.member)
        _, state = self.start(client)
        TeamMember.objects.filter(team=self.team, user=self.member).update(status=TeamMember.STATUS_REMOVED)
        self.assertEqual(self.callback(client, state)["reason"], "not_found")

        manager = self.client_for(self.manager)
        _, state = self.start(manager)
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(self.callback(manager, state)["reason"], "notifications_inactive")
        self.assertEqual(self.install(self.manager)["reason"], "notifications_inactive")
        self.assertEqual(self.slack.sent, [])
        self.assertFalse(TeamSlackWorkspace.objects.exists())

    def test_an_org_wide_install_or_one_missing_a_scope_is_refused_and_its_token_revoked(self):
        org_wide = installed(
            slack_team=None, is_enterprise_install=True, enterprise={"id": "E0GRID", "name": "Grid"}
        )
        self.assertEqual(self.install(self.member, answer=org_wide)["reason"], "enterprise_install")
        narrow = installed(scope="chat:write,chat:write.public,channels:read")
        self.assertEqual(self.install(self.member, answer=narrow)["reason"], "missing_scope")
        self.assertEqual(
            self.install(self.member, answer={"ok": False, "error": "invalid_code"})["reason"], "slack_error"
        )

        revoked = self.slack.calls("auth.revoke")
        self.assertEqual([self.slack.bearer(request) for request in revoked], ["Bearer %s" % TOKEN] * 2)
        self.assertFalse(TeamSlackWorkspace.objects.exists())
        self.assertEqual(self.entries("slack_connected"), [])

    def test_reconnecting_keeps_the_row_and_its_channels_and_puts_them_back_to_work(self):
        workspace = self.connected(self.member)
        channel_id = self.pick(self.member, workspace, "C0COURTS")["channel_id"]
        self.run_committed(lambda: slack_edits.revoke_workspace(workspace.pk))
        self.assertEqual(TeamChannel.objects.get(pk=channel_id).paused_reason, "revoked")

        again = self.connected(self.manager, answer=installed(token=OTHER_TOKEN))
        self.assertEqual(again.pk, workspace.pk)
        self.assertEqual(TeamSlackWorkspace.objects.filter(team=self.team).count(), 1)
        self.assertEqual(
            [again.status, again.installed_by, again.revoked_date], ["working", self.manager, None]
        )
        self.assertEqual(Fernet(KEY.encode()).decrypt(again.token.encode()).decode(), OTHER_TOKEN)
        channel = TeamChannel.objects.get(pk=channel_id)
        self.assertEqual(
            [channel.status, channel.paused_reason, channel.workspace_id], ["active", "", workspace.pk]
        )
        [entry] = self.entries("slack_reconnected")
        self.assertEqual(entry.actor, self.manager)

    def test_slack_is_not_offered_and_every_slack_address_refuses_while_a_value_or_the_key_is_missing(self):
        workspace = self.connected()
        self.slack.sent.clear()
        for name in list(SLACK_SETTINGS):
            with self.subTest(missing=name), override_settings(
                **{name: "" if name != "TEAM_CHANNEL_KEYS" else []}
            ):
                expected = "channels_unavailable" if name == "TEAM_CHANNEL_KEYS" else "slack_unavailable"
                if name != "TEAM_CHANNEL_KEYS":
                    self.assertFalse(self.listing(self.member)["slack_available"])
                self.assertIn(
                    "reason=slack_unavailable",
                    self.client_for(self.member).get("/team/channels/slack/start", {"team_id": self.team.pk})[
                        "Location"
                    ],
                )
                self.assertEqual(self.picker(self.member, workspace).get("reason"), expected)
                self.assertEqual(self.pick(self.member, workspace, "C0COURTS").get("reason"), expected)
                answer = self.post(
                    self.member, "channels/slack/disconnect", team_id=self.team.pk, workspace_id=workspace.pk
                )
                self.assertEqual(answer.get("reason"), expected)
                for address in ("events", "interact"):
                    body = b'{"type": "url_verification", "challenge": "abc"}'
                    response = self.client_for(None).post(
                        "/team/channels/slack/%s" % address,
                        body,
                        content_type="application/json",
                        **signed(body),
                    )
                    self.assertEqual(response.status_code, 404)
        self.assertEqual(self.slack.sent, [])
        self.assertTrue(TeamSlackWorkspace.objects.filter(pk=workspace.pk).exists())

    def test_a_team_that_never_connected_slack_lists_its_channels_without_reading_workspaces(self):
        def workspace_reads(user, team):
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.listing(user, team)["code"], 1)
            # apps/team/test_team_slack.py: the team's own query asks whether it has one (has_slack); any other
            # naming the table reads workspaces.
            return [
                query["sql"]
                for query in queries
                if '"team_teamslackworkspace"' in query["sql"] and '"has_slack"' not in query["sql"]
            ]

        self.connected(self.other_owner, team=self.other_team)
        self.assertEqual(workspace_reads(self.member, self.team), [])
        self.assertEqual(len(workspace_reads(self.other_owner, self.other_team)), 1)


class Test_PickingASlackChannel(SlackMixin, TestCase):
    def test_the_picker_reads_at_most_ten_pages_and_keeps_a_reading_a_minute_unless_refreshed(self):
        workspace = self.connected()
        pages = [
            channel_page(
                {"id": "C%03d" % page, "name": "desk-%03d" % page}, next_cursor="page%s" % (page + 1)
            )
            for page in range(11)
        ]
        self.slack.answers["conversations.list"] = list(pages)
        listed = self.picker(self.member, workspace)
        self.assertEqual(len(listed["channels"]), 10)
        self.assertTrue(listed["more"])
        calls = self.slack.calls("conversations.list")
        self.assertEqual(len(calls), 10)
        first = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(calls[0].url).query))
        self.assertEqual(
            first, {"types": "public_channel,private_channel", "exclude_archived": "true", "limit": "200"}
        )
        self.assertEqual(self.slack.bearer(calls[0]), "Bearer %s" % TOKEN)

        self.assertEqual(self.picker(self.member, workspace)["channels"], listed["channels"])
        self.assertEqual(len(self.slack.calls("conversations.list")), 10)
        self.slack.answers["conversations.list"] = [channel_page(COURTS)]
        refreshed = self.picker(self.member, workspace, refresh="true")
        self.assertEqual([channel["name"] for channel in refreshed["channels"]], ["#courts-alerts"])
        self.assertFalse(refreshed["more"])
        self.assertEqual(len(self.slack.calls("conversations.list")), 11)

    def test_a_public_channel_is_picked_at_once_and_a_private_one_only_once_slack_lists_it(self):
        workspace = self.connected()
        self.slack.answers["conversations.list"] = [channel_page(COURTS, TRANSIT)]
        picked = self.pick(self.member, workspace, "C0COURTS")
        channel = TeamChannel.objects.get(pk=picked["channel_id"])
        self.assertEqual(
            [channel.kind, channel.name, channel.slack_channel_id, channel.is_private, channel.created_by],
            ["slack", "#courts-alerts", "C0COURTS", False, self.member],
        )
        [entry] = self.entries("channel_added")
        self.assertEqual(entry.details["kind"], "slack")
        [line] = self.slack.calls("chat.postMessage")
        posted = stdlib_json.loads(line.body)
        self.assertEqual(posted["channel"], "C0COURTS")
        self.assertIn("NewsBlur is connected.", posted["text"])
        self.assertEqual(self.slack.bearer(line), "Bearer %s" % TOKEN)
        [listed] = [entry for entry in picked["channels"] if entry["channel_id"] == channel.pk]
        self.assertEqual([listed["workspace_id"], listed["is_private"]], [workspace.pk, False])

        self.assertEqual(self.pick(self.member, workspace, "G0LEGAL")["reason"], "slack_channel_not_found")
        self.assertEqual(self.pick(self.manager, workspace, "C0COURTS")["reason"], "slack_channel_picked")
        # apps/team/test_team_slack.py: someone invited @NewsBlur to #legal-desk in Slack, then refreshed the list.
        self.slack.answers["conversations.list"] = [channel_page(COURTS, TRANSIT, LEGAL)]
        self.assertEqual(len(self.picker(self.member, workspace, refresh="true")["channels"]), 3)
        private = self.pick(self.member, workspace, "G0LEGAL")
        self.assertEqual(private["code"], 1, private)
        self.assertTrue(TeamChannel.objects.get(pk=private["channel_id"]).is_private)
        self.assertEqual(TeamChannel.objects.filter(team=self.team).count(), 2)

    def test_a_channel_of_another_teams_workspace_past_twenty_or_on_a_lapsed_team_is_never_picked(self):
        theirs = self.connected(self.other_owner, team=self.other_team)
        self.assertEqual(self.pick(self.member, theirs, "C0COURTS")["reason"], "workspace_not_found")
        self.assertEqual(self.picker(self.member, theirs)["reason"], "workspace_not_found")
        workspace = self.connected()
        for number in range(20):
            TeamChannel.objects.create(team=self.team, kind=TeamChannel.KIND_WEBHOOK, name="Wall %s" % number)
        self.assertEqual(self.pick(self.member, workspace, "C0COURTS")["reason"], "too_many_channels")
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(self.pick(self.member, workspace, "C0COURTS")["reason"], "notifications_inactive")
        self.assertEqual(self.picker(self.member, workspace)["reason"], "notifications_inactive")
        self.assertFalse(TeamChannel.objects.filter(kind=TeamChannel.KIND_SLACK).exists())


class Test_DisconnectingSlack(SlackMixin, TestCase):
    def test_disconnecting_takes_every_channel_and_a_rule_that_only_posted_there_and_keeps_the_rest(self):
        workspace = self.connected()
        courts_id = self.pick(self.member, workspace, "C0COURTS")["channel_id"]
        transit_id = self.pick(self.member, workspace, "C0TRANSIT")["channel_id"]
        root = TeamFolder.root_of(self.team)
        folders = [
            TeamFolder.objects.create(
                team=self.team, parent=root, title=title, audience=TeamFolder.AUDIENCE_EVERYONE
            )
            for title in ("Courts", "Transit")
        ]
        Team.bump_folders_version(self.team.pk)
        sends = TeamNotificationRule.objects.create(
            team=self.team, team_folder=folders[0], trigger="every", phone=True
        )
        posts_only = TeamNotificationRule.objects.create(
            team=self.team, team_folder=folders[1], trigger="every"
        )
        for rule, channel_id in ((sends, courts_id), (posts_only, courts_id), (posts_only, transit_id)):
            TeamNotificationRuleChannel.objects.create(rule=rule, channel_id=channel_id)

        answer = self.post(
            self.member, "channels/slack/disconnect", team_id=self.team.pk, workspace_id=workspace.pk
        )
        self.assertEqual([answer["code"], answer["channels"], answer["workspaces"]], [1, [], []])
        self.assertFalse(TeamChannel.objects.filter(team=self.team).exists())
        self.assertEqual(list(TeamNotificationRule.objects.filter(team=self.team)), [sends])
        [entry] = self.entries("slack_disconnected")
        self.assertEqual(entry.actor, self.member)
        self.assertEqual(entry.details["channels"], ["#courts-alerts", "#transit-desk"])
        self.assertEqual(
            sorted((place["folder_path"], place["rule_deleted"]) for place in entry.details["places"]),
            [(["Courts"], False), (["Transit"], True)],
        )
        [revoke] = self.slack.calls("auth.revoke")
        self.assertEqual(self.slack.bearer(revoke), "Bearer %s" % TOKEN)
        self.assertEqual(
            self.post(
                self.member, "channels/slack/disconnect", team_id=self.team.pk, workspace_id=workspace.pk
            )["reason"],
            "workspace_not_found",
        )

    def test_two_teams_on_one_slack_keep_each_others_workspace_when_one_disconnects(self):
        ours = self.connected()
        theirs = self.connected(self.other_owner, team=self.other_team)
        their_channel = self.pick(self.other_owner, theirs, "C0COURTS", team=self.other_team)["channel_id"]
        self.post(self.manager, "channels/slack/disconnect", team_id=self.team.pk, workspace_id=ours.pk)
        self.assertEqual(self.slack.calls("auth.revoke"), [])
        self.assertEqual(TeamSlackWorkspace.objects.get(pk=theirs.pk).status, "working")
        self.assertEqual(TeamChannel.objects.get(pk=their_channel).status, "active")
        # apps/team/test_team_slack.py: a member of the other team can't disconnect it either.
        refused = self.post(
            self.member, "channels/slack/disconnect", team_id=self.other_team.pk, workspace_id=theirs.pk
        )
        self.assertEqual(refused["reason"], "not_found")
        self.post(
            self.other_owner, "channels/slack/disconnect", team_id=self.other_team.pk, workspace_id=theirs.pk
        )
        self.assertEqual(len(self.slack.calls("auth.revoke")), 1)


class Test_PostingToSlack(SlackPostsMixin, TestCase):
    def test_a_story_post_escapes_every_string_cuts_the_text_to_200_and_names_the_story_on_its_button(self):
        title = "<!channel> Port & <https://elsewhere.example|win> vote"
        long_text = "<p>%s</p>" % ("Harbor & <b>board</b> " * 40)
        story_hash = self.story("d4e5f6", title, content=long_text)
        self.assertEqual(self.deliver(story_hash), "accepted")
        [post] = self.posted()
        self.assertEqual(
            [post["channel"], post["unfurl_links"], post["unfurl_media"]], ["C0COURTS", False, False]
        )
        section, context, actions = post["blocks"]
        heading, excerpt = section["text"]["text"].split("\n")
        self.assertEqual(
            heading,
            "*<https://ledger.example.com/d4e5f6|&lt;!channel&gt; Port &amp; &lt;https://elsewhere.example|win&gt; vote>*",
        )
        shown = excerpt.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
        self.assertEqual(len(shown), 200)
        self.assertNotIn("<", excerpt)
        self.assertEqual(post["text"].count("<"), 0)
        self.assertEqual(section["accessory"]["image_url"], "https://ledger.example.com/d4e5f6.jpg")
        self.assertEqual(context["elements"][-1]["text"], "Bayport Ledger · Ana Ruiz · Courts")
        self.assertEqual(actions["block_id"], "nb:story:%s" % story_hash)
        self.assertEqual(
            [el["action_id"] for el in actions["elements"]],
            ["nb_mark_read", "nb_claim", "nb_save", "nb_open"],
        )
        button = actions["elements"][-1]
        self.assertTrue(
            button["url"].endswith("/site/%s/bayport-ledger?story=%s" % (self.feed.pk, story_hash))
        )
        self.assertEqual(
            text(channel_posts._redis().get("team_channel_post:%s:%s" % (self.channel_id, story_hash))),
            "1765112400.000100",
        )
        # apps/team/test_team_slack.py: C4 words why a Focus rule's story is in Focus, and the line ends with it.
        story = MStory.objects.get(story_hash=story_hash)
        focused = slack_posts.story_message(
            self.team, self.rule.pk, story, focus_reason='liked the title "port <x>"'
        )
        self.assertTrue(
            focused["blocks"][1]["elements"][-1]["text"].endswith(
                'In Focus for the team: liked the title "port &lt;x&gt;"'
            )
        )

    def test_slacks_refusals_pause_the_channel_with_their_reason_and_refused_blocks_skip_only_the_story(self):
        cases = [
            ("not_in_channel", True, "not_in_channel"),
            ("channel_not_found", True, "missing"),
            ("is_archived", False, "archived"),
            ("restricted_action_read_only_channel", False, "restricted"),
            ("ekm_access_denied", False, "restricted"),
            ("not_in_channel", False, "missing_scope"),
            ("missing_scope", False, "missing_scope"),
        ]
        for number, (error, private, reason) in enumerate(cases):
            with self.subTest(error=error, private=private):
                TeamChannel.objects.filter(pk=self.channel_id).update(is_private=private)
                self.slack.answers["chat.postMessage"] = [{"ok": False, "error": error}]
                story_hash = self.story("p%s" % number, "Story %s" % number)
                self.assertEqual(self.deliver(story_hash), reason)
                channel = self.channel()
                self.assertEqual([channel.status, channel.paused_reason], ["paused", reason])
                self.assertEqual(self.entries("channel_broken")[-1].details["reason"], reason)
                self.assertEqual(
                    self.post(
                        self.member, "channels/try_again", team_id=self.team.pk, channel_id=self.channel_id
                    )["code"],
                    1,
                )
        self.assertEqual(len(self.entries("channel_broken")), len(cases))
        self.assertEqual(
            sorted({address(message) for message in mail.outbox}),
            ["slackmanager@example.com", "slackmember@example.com", "slackowner@example.com"],
        )
        self.assertIn("Invite @NewsBlur back in Slack", mail.outbox[0].body)

        self.slack.answers["chat.postMessage"] = [
            {"ok": False, "error": "invalid_blocks"},
            {"ok": False, "error": "fatal_error"},
        ]
        self.assertEqual(self.deliver(self.story("q1", "Refused blocks")), "rejected")
        self.assertEqual([self.channel().status, self.channel().failures], ["active", 0])
        self.assertEqual(self.retries.call_count, 0)
        self.assertEqual(self.deliver(self.story("q2", "Slack trouble")), "slack_error")
        self.assertEqual([self.channel().status, self.channel().failures], ["active", 1])
        self.assertEqual(self.retries.call_args.kwargs["countdown"], 60)

    def test_a_429_holds_every_post_to_the_channel_for_its_retry_after_and_counts_nothing(self):
        self.slack.answers["chat.postMessage"] = [
            (429, {"ok": False, "error": "ratelimited"}, {"Retry-After": "7"})
        ]
        self.assertEqual(self.deliver(), "rate_limited")
        self.assertEqual([self.channel().status, self.channel().failures], ["active", 0])
        retry = self.retries.call_args.kwargs
        self.assertEqual([retry["countdown"], retry["kwargs"]["attempt"]], [7, 1])
        # apps/team/test_team_slack.py: another story waits out the same seconds without being posted.
        self.assertEqual(self.deliver(self.story("b2", "Ferry schedule")), "not_posted:waiting")
        self.assertEqual(len(self.slack.calls("chat.postMessage")), 1)
        waited = self.retries.call_args.kwargs
        self.assertTrue(1 <= waited["countdown"] <= 7)
        self.assertEqual(waited["kwargs"]["attempt"], 0)
        self.assertIsNotNone(waited["kwargs"]["delivery_id"])
        # Its try once the wait is over posts it, holding the claim its first try took.
        slack_posts._redis().delete("team_channel_slack:%s" % self.channel_id)
        self.assertEqual(self.run_committed(lambda: channel_posts.deliver(**waited["kwargs"])), "accepted")

    def test_two_posts_to_one_channel_never_go_out_at_once(self):
        second = self.story("c3", "Bridge closure")
        outcomes = []
        self.slack.during_send = lambda: outcomes.append(self.deliver(second))
        self.assertEqual(self.deliver(), "accepted")
        self.assertEqual(outcomes, ["not_posted:waiting"])
        self.assertEqual(len(self.slack.calls("chat.postMessage")), 1)
        waited = self.retries.call_args.kwargs
        self.assertEqual(self.run_committed(lambda: channel_posts.deliver(**waited["kwargs"])), "accepted")
        self.assertEqual(len(self.slack.calls("chat.postMessage")), 2)

    def test_a_token_slack_says_is_gone_revokes_the_workspace_once_with_one_email_to_every_active_teammate(
        self,
    ):
        transit_id = self.pick(self.member, self.workspace, "C0TRANSIT")["channel_id"]
        TeamNotificationRuleChannel.objects.create(rule=self.rule, channel_id=transit_id)
        self.slack.answers["chat.postMessage"] = [{"ok": False, "error": "token_revoked"}]
        self.assertEqual(self.deliver(), "revoked")
        workspace = TeamSlackWorkspace.objects.get(pk=self.workspace.pk)
        self.assertEqual([workspace.status, workspace.token], ["revoked", ""])
        for channel_id in (self.channel_id, transit_id):
            self.assertEqual(
                [self.channel(channel_id).status, self.channel(channel_id).paused_reason],
                ["paused", "revoked"],
            )
        self.assertEqual(self.deliver(channel_id=transit_id), "not_posted:slack_revoked")
        self.run_committed(lambda: slack_edits.revoke_from_event("T0HARBOR"))
        [entry] = self.entries("slack_removed")
        self.assertEqual(
            [entry.actor, entry.details["channels"]], [None, ["#courts-alerts", "#transit-desk"]]
        )
        self.assertEqual(
            sorted(address(message) for message in mail.outbox),
            ["slackmanager@example.com", "slackmember@example.com", "slackowner@example.com"],
        )
        self.assertIn("Harbor Dispatch Slack", mail.outbox[0].subject)
        self.assertEqual(self.entries("channel_broken"), [])
        refused = self.post(self.member, "channels/test", team_id=self.team.pk, channel_id=self.channel_id)
        self.assertEqual(refused["reason"], "slack_revoked")


class Test_SlackEvents(SlackMixin, TestCase):
    def event(self, payload, headers=None, address="events", content_type="application/json"):
        body = payload if isinstance(payload, bytes) else stdlib_json.dumps(payload).encode()
        return self.client_for(None).post(
            "/team/channels/slack/%s" % address,
            body,
            content_type=content_type,
            **(signed(body) if headers is None else headers),
        )

    def test_events_are_acted_on_only_when_signed_by_slack_for_this_app_and_once(self):
        workspace = self.connected()
        self.pick(self.member, workspace, "C0COURTS")
        challenge = {
            "token": "unused",
            "challenge": "3eZbrw1aBm2rZgRNFdxV2595E9CY3gmdALWMmHkvFXO7tYXAYM8P",
            "type": "url_verification",
        }
        answered = self.event(challenge)
        self.assertEqual([answered.status_code, answered.content], [200, challenge["challenge"].encode()])
        body = stdlib_json.dumps(challenge).encode()
        for headers in (
            {},
            signed(body, secret="another-secret"),
            signed(body, timestamp=int(time.time()) - 6 * 60),
            dict(signed(body), HTTP_X_SLACK_SIGNATURE="v0=" + "0" * 64),
        ):
            refused = self.event(body, headers=headers)
            self.assertEqual([refused.status_code, refused.content], [401, b""])

        uninstalled = {
            "type": "event_callback",
            "api_app_id": APP_ID,
            "team_id": "T0HARBOR",
            "event": {"type": "app_uninstalled"},
        }
        unsigned = stdlib_json.dumps(uninstalled).encode()
        self.assertEqual(
            self.event(
                unsigned, headers={"HTTP_X_SLACK_REQUEST_TIMESTAMP": str(int(time.time()))}
            ).status_code,
            401,
        )
        self.assertEqual(self.event(dict(uninstalled, api_app_id="A0SOMEONE")).status_code, 200)
        revoked_others = {
            "type": "event_callback",
            "api_app_id": APP_ID,
            "team_id": "T0HARBOR",
            "event": {"type": "tokens_revoked", "tokens": {"bot": ["U0OTHERBOT"]}},
        }
        self.assertEqual(self.event(revoked_others).status_code, 200)
        self.assertEqual(TeamSlackWorkspace.objects.get(pk=workspace.pk).status, "working")

        for _ in range(2):
            self.assertEqual(self.run_committed(lambda: self.event(uninstalled)).status_code, 200)
        workspace.refresh_from_db()
        self.assertEqual([workspace.status, workspace.token], ["revoked", ""])
        self.assertEqual(TeamChannel.objects.get(workspace=workspace).paused_reason, "revoked")
        self.assertEqual(len(self.entries("slack_removed")), 1)
        self.assertEqual(len(mail.outbox), 3)

    def test_the_interact_address_answers_a_signed_press_with_an_empty_200_and_does_nothing(self):
        workspace = self.connected()
        payload = {"type": "block_actions", "actions": [{"action_id": "nb_open", "block_id": "nb:story:1:a"}]}
        body = urllib.parse.urlencode({"payload": stdlib_json.dumps(payload)}).encode()
        before = TeamActivity.objects.count()
        pressed = self.event(body, address="interact", content_type="application/x-www-form-urlencoded")
        self.assertEqual([pressed.status_code, pressed.content], [200, b""])
        unsigned = self.event(
            body, headers={}, address="interact", content_type="application/x-www-form-urlencoded"
        )
        self.assertEqual(unsigned.status_code, 401)
        self.assertEqual(TeamActivity.objects.count(), before)
        self.assertEqual(TeamSlackWorkspace.objects.get(pk=workspace.pk).status, "working")


class Test_SlackTokenKeptSecret(SlackPostsMixin, TestCase):
    def test_no_token_reaches_a_log_line_an_activity_entry_an_answer_or_an_error_report(self):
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
        answers = [self.listing(self.owner), self.picker(self.member, self.workspace, refresh="true")]
        answers.append(self.pick(self.member, self.workspace, "C0TRANSIT"))
        self.slack.answers["chat.postMessage"] = [
            RuntimeError("could not post with %s" % TOKEN),
            requests.ConnectionError("Bearer %s" % TOKEN),
            {"ok": False, "error": "fatal_error"},
            {"ok": False, "error": "account_inactive"},
        ]
        for guid in ("e1", "e2", "e3", "e4"):
            self.deliver(self.story(guid, "Story %s" % guid))
        answers.append(
            self.post(self.member, "channels/test", team_id=self.team.pk, channel_id=self.channel_id)
        )
        answers.append(self.listing(self.member))
        landing = self.install(self.manager, answer=installed(token=OTHER_TOKEN, scope="chat:write"))
        answers.append(landing)

        self.assertEqual(
            reports,
            ["Slack chat.postMessage failed: RuntimeError", "Slack chat.postMessage answered fatal_error"],
        )
        self.assertTrue(any("fatal_error" in line for line in lines))
        details = [entry.details for entry in TeamActivity.objects.filter(team=self.team)]
        everything = stdlib_json.dumps(
            [lines, reports, details, answers, [message.body for message in mail.outbox]]
        )
        for kept in (TOKEN, OTHER_TOKEN, "SecretBotToken", "AnotherToken"):
            self.assertNotIn(kept, everything)
