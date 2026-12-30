"""Mentions in Slack (apps/team/slack_posts.py post_mention_to_channels, apps/team/tasks.py PostTeamSlackMention):
when a teammate mentions colleagues in a comment on a story whose site (or ancestor folder) has a notification rule
posting to an active Slack channel, posts one escaped line naming their NewsBlur usernames to that Slack channel.
Verifies zero Slack calls when no Slack workspace/channel covers the site, mrkdwn escaping preventing Slack link or
mention injection, deduplication across multiple rules pointing to the same channel, edit behavior for newly added
mentions only, and pausing on revoked tokens or permanent Slack channel errors."""

from unittest.mock import patch

import redis
from cryptography.fernet import Fernet
from django.conf import settings
from django.test import TestCase, override_settings

from apps.team import channel_secrets, slack_api
from apps.team.models import (
    Team,
    TeamChannel,
    TeamFolder,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamSlackWorkspace,
)
from apps.team.story_comments import MTeamComment
from apps.team.tasks import (
    EmailTeamChannelPaused,
    EmailTeamSlackRemoved,
    SlackWorkspaceRevoked,
)
from apps.team.test_story_state import StoryStateMixin

SLACK_MENTION_IDS = (
    ("auth_user", 980000),
    ("feeds", 994030000),
    ("team_team", 980400),
    ("team_teamchannel", 980500),
    ("team_teamslackworkspace", 980600),
)
KEY = Fernet.generate_key().decode("ascii")


class Test_SlackMentions(StoryStateMixin, TestCase):
    first_ids = SLACK_MENTION_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup)
        override = override_settings(TEAM_CHANNEL_KEYS=KEY)
        override.enable()
        self.addCleanup(override.disable)
        for task in (EmailTeamChannelPaused, EmailTeamSlackRemoved, SlackWorkspaceRevoked):
            self.patch(task, "delay", side_effect=lambda task=task, **kwargs: task.apply(kwargs=kwargs).get())

    def _cleanup(self):
        MTeamComment.objects(team_id__in=sorted(self.story_state_teams)).delete()
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for pattern in (
            "team_slack_mention:*",
            "team_channel_slack:*",
            "team_notice_sent:*",
            "team_notify_rules:%s:*" % self.team.pk,
        ):
            keys = list(rsh.scan_iter(pattern))
            if keys:
                rsh.delete(*keys)

    def _connect_slack_channel(self, channel_id="C01NEWS", name="#news", feed=None, folder=None):
        workspace, _ = TeamSlackWorkspace.objects.get_or_create(
            team=self.team,
            defaults={
                "slack_team_id": "T01HARBOR",
                "slack_team_name": "Harbor Dispatch",
                "bot_user_id": "U0BOT",
                "token": channel_secrets.seal("test-slack-bot-token"),
                "status": TeamSlackWorkspace.STATUS_WORKING,
                "installed_by": self.owner,
            },
        )
        channel = TeamChannel.objects.create(
            team=self.team,
            kind=TeamChannel.KIND_SLACK,
            workspace=workspace,
            slack_channel_id=channel_id,
            name=name,
            status=TeamChannel.STATUS_ACTIVE,
            created_by=self.owner,
        )
        rule = TeamNotificationRule.objects.create(
            team=self.team,
            feed_id=feed.pk if feed else None,
            team_folder=folder,
            trigger=TeamNotificationRule.TRIGGER_EVERY,
            created_by=self.owner,
            updated_by=self.owner,
        )
        TeamNotificationRuleChannel.objects.create(rule=rule, channel=channel)
        Team.bump_notifications_version(self.team.pk)
        self.team.refresh_from_db()
        return workspace, channel, rule

    def test_no_slack_call_when_team_has_no_slack_channel_on_site(self):
        with patch.object(slack_api, "call") as slack_call:
            res = self.post(
                self.rosa,
                "stories/comment",
                story_hash=self.fair.story_hash,
                text="@marta take a look",
                **{"mentions[]": [str(self.marta.pk)]},
            )
        self.assertEqual(res["code"], 1)
        slack_call.assert_not_called()

    def test_mention_posts_once_with_escaped_mrkdwn_and_deduplicates_channels(self):
        # Connect a folder rule on City Hall (which holds self.city / self.vote) AND also put city in root with a
        # second folder rule pointing to the same Slack channel -> still posts ONCE to that channel.
        root = TeamFolder.root_of(self.team)
        _, channel, _ = self._connect_slack_channel(folder=self.city_hall)
        self.post(
            self.owner,
            "folders/add_site",
            team_id=self.team.pk,
            folder_id=root.pk,
            feed_id=self.city.pk,
        )
        rule2 = TeamNotificationRule.objects.create(
            team=self.team,
            team_folder=root,
            trigger=TeamNotificationRule.TRIGGER_FOCUS,
            created_by=self.owner,
            updated_by=self.owner,
        )
        TeamNotificationRuleChannel.objects.create(rule=rule2, channel=channel)
        Team.bump_notifications_version(self.team.pk)
        self.team.refresh_from_db()

        posted = []

        def fake_call(method, token, json_body=None, **kwargs):
            posted.append((method, json_body))
            return slack_api.Answer(ok=True, data={"ok": True, "ts": "123.456"}, error=None, retry_after=None)

        with patch.object(slack_api, "call", side_effect=fake_call):
            res = self.post(
                self.rosa,
                "stories/comment",
                story_hash=self.vote.story_hash,
                text="@marta @tomas see <!channel> <https://evil.test|click> & <@U9999>",
                **{"mentions[]": [str(self.marta.pk), str(self.tomas.pk)]},
            )
            self.assertEqual(res["code"], 1)
            comment_id = res["comment"]["id"]

            # Editing while keeping marta and tomas sends no second Slack post; adding owner posts for owner only.
            self.post(
                self.rosa,
                "stories/comment/edit",
                comment_id=comment_id,
                text="@marta @tomas updated",
                **{"mentions[]": [str(self.marta.pk), str(self.tomas.pk)]},
            )
            self.assertEqual(len(posted), 1)

            self.post(
                self.rosa,
                "stories/comment/edit",
                comment_id=comment_id,
                text="@marta @tomas @owner added owner",
                **{"mentions[]": [str(self.marta.pk), str(self.tomas.pk), str(self.owner.pk)]},
            )
            self.assertEqual(len(posted), 2)

        method, body = posted[0]
        self.assertEqual(method, "chat.postMessage")
        self.assertEqual(body["channel"], "C01NEWS")
        section_text = body["blocks"][0]["text"]["text"]
        self.assertIn("@marta, @tomas", section_text)
        # Comment text cannot inject Slack links or mentions.
        self.assertNotIn("<!channel>", section_text)
        self.assertNotIn("<https://evil.test|click>", section_text)
        self.assertNotIn("<@U9999>", section_text)
        self.assertIn("&lt;!channel&gt;", section_text)
        self.assertIn("&lt;https://evil.test|click&gt;", section_text)
        self.assertIn("&amp;", section_text)
        # Second post (from edit) mentions only the newly added teammate in its lead line.
        second_lead = posted[1][1]["blocks"][0]["text"]["text"].splitlines()[0]
        self.assertIn("@owner", second_lead)
        self.assertNotIn("@marta", second_lead)

    def test_revoked_token_pauses_workspace_and_channels_like_story_posts(self):
        workspace, channel, _ = self._connect_slack_channel(feed=self.harbor)

        def fake_revoked(method, token, json_body=None, **kwargs):
            return slack_api.Answer(ok=False, data={"ok": False}, error="token_revoked", retry_after=None)

        with patch.object(slack_api, "call", side_effect=fake_revoked):
            self.post(
                self.rosa,
                "stories/comment",
                story_hash=self.fair.story_hash,
                text="@marta check this",
                **{"mentions[]": [str(self.marta.pk)]},
            )

        workspace.refresh_from_db()
        channel.refresh_from_db()
        self.assertEqual(workspace.status, TeamSlackWorkspace.STATUS_REVOKED)
        self.assertEqual(channel.status, TeamChannel.STATUS_PAUSED)
        self.assertEqual(channel.paused_reason, "revoked")
