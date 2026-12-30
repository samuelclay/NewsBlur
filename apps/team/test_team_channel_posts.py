"""Posting to a team's channels (apps/team/channel_posts.py, task PostToTeamChannel), with the address stood in for by a
transport that records each request and answers what the test says (FakeAddress), or by a connection whose far end is
private (as apps/rss_feeds/test_url_safety.py does), so nothing is posted to a real address and nothing leaves.

Ways this can fail, listed before the code (design 2's 12a "Fails if", the first document's 12a, the step 12 design's
sections 6, 7 and 11, the reconcile's C2 row and the brief):
- a signature doesn't verify the way the Standard Webhooks specification says;
- a retry carries a new id, or keeps its old timestamp and signature;
- a post is retried after a permanent refusal, after another refusal, or more than four times, or not at 1, 5, 15 and
  30 minutes;
- a channel is paused after one passing failure, or never after 3 days of them, or twice, with two Activity entries
  or two emails when two failing posts race;
- the pause email misses an active teammate, goes to a removed seat or someone off the team, or names the
  address;
- a post queued for a channel since removed, paused or unlinked, or for a lapsed team, or with no key, is sent, or one
  story is posted twice to one channel;
- a host public when saved and private when posted is posted to, or a redirect is followed;
- the test post passes one a minute, resumes a paused channel, or counts as a failure;
- a second key added first loses the channels sealed with the first;
- an address or a secret reaches a log line, an Activity entry, an answer or an error report."""

import base64
import datetime
import hashlib
import hmac
import json as stdlib_json
import zlib
from types import SimpleNamespace
from unittest.mock import patch

import requests
from django.core import mail
from django.db import connection
from django.test import TestCase, override_settings

from apps.notifications.tasks import PostToTeamChannel
from apps.profile.models import MSentEmail
from apps.rss_feeds.models import Feed, MStory
from apps.team import channel_posts, channel_secrets
from apps.team.models import (
    Team,
    TeamActivity,
    TeamChannel,
    TeamFolder,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
)
from apps.team.tasks import EmailTeamChannelPaused
from apps.team.test_team_channels import ADDRESS, KEY_A, KEY_B, ChannelsMixin
from utils import log as logging


class FakeAddress(requests.adapters.BaseAdapter):
    """apps/team/test_team_channel_posts.py: the address a channel posts to. It keeps each request it is sent and
    answers each with the next of answers, a status or an exception to raise, then 200. during_send runs inside the
    next send, as another post would that reads the channel at the same moment."""

    def __init__(self, answers=()):
        super().__init__()
        self.sent = []
        self.answers = list(answers)
        self.during_send = None

    def send(self, request, **kwargs):
        self.sent.append(request)
        if self.during_send:
            during, self.during_send = self.during_send, None
            during()
        answer = self.answers.pop(0) if self.answers else 200
        if isinstance(answer, Exception):
            raise answer
        response = requests.Response()
        response.status_code = answer
        if 300 <= answer < 400:
            response.headers["Location"] = "https://elsewhere.example/landing"
        response.request = request
        response.url = request.url
        response._content = b""
        response._content_consumed = True
        return response

    def close(self):
        pass


def standard_webhooks_verify(secret, headers, body):
    """The check a receiver makes, written from the Standard Webhooks specification: the signed content is
    "<webhook-id>.<webhook-timestamp>.<body>", the key is the base64 decoded secret after whsec_, and each
    space separated v1,<base64 HMAC SHA256> of webhook-signature is compared."""
    key = base64.b64decode(secret.split("_", 1)[1])
    signed = b"%s.%s.%s" % (headers["webhook-id"].encode(), headers["webhook-timestamp"].encode(), body)
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return any(part.split(",", 1) == ["v1", expected] for part in headers["webhook-signature"].split(" "))


class ChannelPostsMixin(ChannelsMixin):
    """apps/team/test_team_channel_posts.py: Harbor Dispatch's member connected the webhook Newsroom wall, which the
    rule of its folder Courts posts to, and the site Bayport Ledger has a story."""

    def setUp(self):
        super().setUp()
        connected = self.connect(self.member)
        self.channel_id, self.secret = connected["channel_id"], connected["secret"]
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
        user_ids = [self.owner.pk, self.manager.pk, self.member.pk]
        self.addCleanup(MSentEmail._get_collection().delete_many, {"receiver_user_id": {"$in": user_ids}})
        self.story_hash = self.story("a1b2c3", "Port expansion approved")
        self.address = FakeAddress()
        self.patch(channel_posts, "_adapter", side_effect=lambda: self.address)
        self.retries = self.patch(PostToTeamChannel, "apply_async")
        self.patch(
            PostToTeamChannel,
            "delay",
            side_effect=lambda **kwargs: PostToTeamChannel.apply(kwargs=kwargs).get(),
        )
        self.patch(
            EmailTeamChannelPaused,
            "delay",
            side_effect=lambda **kwargs: EmailTeamChannelPaused.apply(kwargs=kwargs).get(),
        )
        # apps/team/test_team_channel_posts.py: each try's clock a minute after the last, so a try again has a time of
        # its own whatever second the test runs in.
        self.clock = [1767225600]
        self.patch(channel_posts, "time", new=SimpleNamespace(time=self.tick))

    def tick(self):
        self.clock[0] += 60
        return self.clock[0]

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

    def deliver(self, story_hash=None, **kwargs):
        """One try of a story's post, as the task runs it, with what it queued for after its commit run then, as a
        worker's commit would. Django 3.1's TestCase never commits."""
        kwargs.setdefault("rule_id", self.rule.pk)
        queued = len(connection.run_on_commit)
        outcome = channel_posts.deliver(
            self.channel_id, "story", story_hash=story_hash or self.story_hash, **kwargs
        )
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        return outcome

    def channel(self):
        return TeamChannel.objects.get(pk=self.channel_id)

    def broken_entries(self):
        return list(TeamActivity.objects.filter(team=self.team, action="channel_broken").order_by("pk"))

    def body(self, request):
        return stdlib_json.loads(request.body)


class Test_PostingToAWebhook(ChannelPostsMixin, TestCase):
    def test_a_story_post_is_signed_as_standard_webhooks_verify_it_and_carries_the_story(self):
        self.assertEqual(self.deliver(score=1), "accepted")

        [request] = self.address.sent
        self.assertEqual(request.url, ADDRESS)
        headers = request.headers
        self.assertTrue(standard_webhooks_verify(self.secret, headers, request.body))
        self.assertEqual(
            [headers["User-Agent"], headers["X-NewsBlur-Event"], headers["Content-Type"]],
            ["NewsBlur-Team-Channels/1.0", "story", "application/json"],
        )
        body = self.body(request)
        self.assertEqual(body["delivery_id"], headers["webhook-id"])
        self.assertEqual([body["type"], body["team"]["name"]], ["story", "Harbor Dispatch"])
        self.assertEqual(
            body["rule"],
            {"id": self.rule.pk, "folder": {"id": self.courts.pk, "path": ["Courts"]}, "feed_id": None},
        )
        story = body["story"]
        self.assertEqual(
            [
                story["hash"],
                story["title"],
                story["url"],
                story["excerpt"],
                story["score"],
                story["image_url"],
            ],
            [
                self.story_hash,
                "Port expansion approved",
                "https://ledger.example.com/a1b2c3",
                "The harbor board voted 5 to 2 on Tuesday.",
                1,
                "https://ledger.example.com/a1b2c3.jpg",
            ],
        )
        self.assertTrue(
            story["newsblur_url"].endswith(
                "/site/%s/bayport-ledger?story=%s" % (self.feed.pk, self.story_hash)
            )
        )
        channel = self.channel()
        self.assertEqual([channel.last_post["outcome"], channel.failures], ["accepted", 0])
        self.assertIsNotNone(channel.last_accepted_date)

        # apps/team/test_team_channel_posts.py: the example the Standard Webhooks specification signs, so the scheme is
        # checked against its own authors and not only against this file's reading of it.
        self.assertEqual(
            channel_posts.signature(
                "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw",
                "msg_p5jXN8AQM9LWM0D4loKWxJek",
                "1614265330",
                b'{"test": 2432232314}',
            ),
            "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE=",
        )

    def test_a_passing_failure_is_tried_again_four_times_with_the_same_id_then_given_up(self):
        self.address.answers = [503, requests.Timeout("slow"), 429, requests.ConnectionError("refused"), 500]
        self.assertEqual(self.deliver(), "unreachable")
        countdowns = []
        while self.retries.call_args_list[len(countdowns) :]:
            call = self.retries.call_args_list[len(countdowns)]
            countdowns.append(call.kwargs["countdown"])
            self.assertEqual(channel_posts.deliver(**call.kwargs["kwargs"]), "unreachable")
        self.assertEqual(countdowns, [60, 300, 900, 1800])
        self.assertEqual(len(self.address.sent), 5)
        self.assertEqual(len({request.headers["webhook-id"] for request in self.address.sent}), 1)
        self.assertEqual(len({request.headers["webhook-timestamp"] for request in self.address.sent}), 5)
        self.assertEqual(len({request.headers["webhook-signature"] for request in self.address.sent}), 5)
        for request in self.address.sent:
            self.assertTrue(standard_webhooks_verify(self.secret, request.headers, request.body))
        channel = self.channel()
        self.assertEqual([channel.status, channel.failures], ["active", 5])
        # apps/team/test_team_channel_posts.py: the story given up is not claimed, so another rule may post it.
        self.assertFalse(
            channel_posts._redis().exists(channel_posts._claim_key(self.channel_id, self.story_hash))
        )

        self.address.answers = [404, 302]
        self.assertEqual(self.deliver(self.story("d4e5f6", "Ferry schedule")), "http_404")
        self.assertEqual(self.deliver(self.story("g7h8i9", "Bridge closure")), "redirect")
        self.assertEqual([len(self.address.sent), self.retries.call_count], [7, 4])

    def test_a_410_pauses_the_channel_once_logs_it_and_emails_every_active_teammate_once(self):
        second = self.story("d4e5f6", "Ferry schedule")
        self.address.answers = [410, 410]
        # apps/team/test_team_channel_posts.py: a second story's post reads the channel as active, while the first's
        # waits on the address, and is refused first.
        self.address.during_send = lambda: self.assertEqual(self.deliver(second), "gone")

        self.assertEqual(self.deliver(), "gone")

        channel = self.channel()
        self.assertEqual([channel.status, channel.paused_reason, channel.failures], ["paused", "gone", 2])
        self.assertEqual(self.retries.call_count, 0)
        [entry] = self.broken_entries()
        self.assertIsNone(entry.actor_id)
        self.assertEqual(
            entry.details,
            {
                "channel_id": self.channel_id,
                "name": "Newsroom wall",
                "kind": "webhook",
                "reason": "gone",
                "days": 3,
            },
        )
        self.assertEqual(
            sorted(message.to[0].split(" <")[1][:-1] for message in mail.outbox),
            sorted([self.owner.email, self.manager.email, self.member.email]),
        )
        message = mail.outbox[0]
        self.assertIn("NewsBlur stopped posting to Newsroom wall", message.subject)
        self.assertIn("Harbor Dispatch", message.body)
        self.assertIn("?next=team", message.body)
        for text in (message.subject, message.body, message.alternatives[0][0]):
            self.assertNotIn("hooks.example.com", text)

        self.assertEqual(self.deliver(self.story("g7h8i9", "Bridge closure")), "not_posted:paused")
        self.assertEqual([len(self.broken_entries()), len(mail.outbox), len(self.address.sent)], [1, 3, 2])

    def test_a_channel_is_paused_once_every_post_has_failed_for_three_days_and_never_after_one(self):
        self.address.answers = [500, 404]
        self.assertEqual(self.deliver(), "unreachable")
        self.assertEqual(self.deliver(self.story("d4e5f6", "Ferry schedule")), "http_404")
        channel = self.channel()
        self.assertEqual([channel.status, channel.failures], ["active", 2])
        self.assertIsNotNone(channel.failing_since)

        self.assertEqual(self.deliver(self.story("g7h8i9", "Bridge closure")), "accepted")
        self.assertEqual([self.channel().failures, self.channel().failing_since], [0, None])

        now = datetime.datetime.now()
        self.address.answers = [404, 404, 404]
        self.deliver(self.story("j1k2l3", "Council agenda"))
        TeamChannel.objects.filter(pk=self.channel_id).update(
            failing_since=now - datetime.timedelta(days=2, hours=23)
        )
        self.deliver(self.story("m4n5o6", "Harbor dredging"))
        self.assertEqual(self.channel().status, "active")
        TeamChannel.objects.filter(pk=self.channel_id).update(
            failing_since=now - datetime.timedelta(days=3, hours=1)
        )
        self.deliver(self.story("p7q8r9", "Port budget"))
        channel = self.channel()
        self.assertEqual([channel.status, channel.paused_reason, channel.failures], ["paused", "failing", 3])
        self.assertEqual([entry.details["reason"] for entry in self.broken_entries()], ["failing"])
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn("failed for 3 days", mail.outbox[0].body)

    def test_nothing_is_posted_for_a_channel_removed_paused_or_unlinked_a_lapsed_team_or_without_a_key(self):
        self.assertEqual(self.deliver(), "accepted")
        self.assertEqual(self.deliver(), "not_posted:claimed")
        self.assertEqual(len(self.address.sent), 1)

        stories = iter(self.story("x%s" % number, "Story %s" % number) for number in range(6))
        with override_settings(TEAM_CHANNEL_KEYS=None):
            self.assertEqual(self.deliver(next(stories)), "not_posted:channels_unavailable")
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(self.deliver(next(stories)), "not_posted:team_inactive")
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE)
        TeamChannel.objects.filter(pk=self.channel_id).update(status=TeamChannel.STATUS_PAUSED)
        self.assertEqual(self.deliver(next(stories)), "not_posted:paused")
        TeamChannel.objects.filter(pk=self.channel_id).update(status=TeamChannel.STATUS_ACTIVE)
        other_rule = TeamNotificationRule.objects.create(
            team=self.team, feed=self.feed, trigger="every", email=True
        )
        self.assertEqual(self.deliver(next(stories), rule_id=other_rule.pk), "not_posted:unlinked")
        queued = next(stories)
        self.assertEqual(self.change(self.member, "remove", self.channel_id)["code"], 1)
        self.assertEqual(self.deliver(queued), "not_posted:no_channel")
        self.assertEqual(len(self.address.sent), 1)

    def test_an_address_private_when_posted_or_answering_a_redirect_is_never_posted_to_or_followed(self):
        self.address.answers = [302]
        self.assertEqual(self.deliver(), "redirect")
        self.assertEqual([request.url for request in self.address.sent], [ADDRESS])

        # apps/team/test_team_channel_posts.py: the session's own transport, connected to a far end that is private now
        # though the name was public when the webhook was saved.
        self.patch(channel_posts, "_adapter", return_value=None)
        far_end = SimpleNamespace(sent=[], closed=[])
        far_end.getpeername = lambda: ("10.0.0.5", 443)
        far_end.sendall = far_end.sent.append
        far_end.send = far_end.sent.append
        far_end.close = lambda: far_end.closed.append(True)
        far_end.settimeout = lambda timeout: None
        far_end.setsockopt = lambda *args: None
        with patch("urllib3.util.connection.create_connection", return_value=far_end):
            self.assertEqual(self.deliver(self.story("d4e5f6", "Ferry schedule")), "unreachable")
        self.assertEqual(far_end.sent, [])
        self.assertTrue(far_end.closed)

    def test_the_test_post_goes_once_a_minute_to_a_paused_channel_too_and_changes_nothing_else(self):
        TeamChannel.objects.filter(pk=self.channel_id).update(
            status=TeamChannel.STATUS_PAUSED, paused_reason="failing", failures=4
        )
        answer = self.change(self.member, "test", self.channel_id)
        self.assertEqual(answer["code"], 1, answer)
        [request] = self.address.sent
        self.assertTrue(standard_webhooks_verify(self.secret, request.headers, request.body))
        body = self.body(request)
        self.assertEqual([body["type"], body["sent_by"]["username"]], ["test", "chanmember"])
        self.assertEqual(
            body["text"], "This is a test from NewsBlur, sent by chanmember for Harbor Dispatch."
        )
        channel = self.channel()
        self.assertEqual(
            [channel.status, channel.failures, channel.last_post["event"], channel.last_post["outcome"]],
            ["paused", 4, "test", "accepted"],
        )

        refused = self.change(self.manager, "test", self.channel_id)
        self.assertEqual(refused.get("reason"), "channel_test_too_soon")
        self.assertIn("retry_date", refused)
        self.assertEqual(len(self.address.sent), 1)
        self.assertEqual(TeamActivity.objects.filter(team=self.team, action="channel_test_sent").count(), 1)

        self.address.answers = [410]
        channel_posts._redis().delete("team_channel_test:%s" % self.channel_id)
        TeamChannel.objects.filter(pk=self.channel_id).update(status=TeamChannel.STATUS_ACTIVE)
        self.assertEqual(self.change(self.manager, "test", self.channel_id)["code"], 1)
        channel = self.channel()
        self.assertEqual(
            [channel.status, channel.failures, channel.last_post["outcome"]], ["active", 4, "gone"]
        )
        self.assertEqual(self.retries.call_count, 0)

    def test_a_second_key_added_first_keeps_every_channel_sealed_with_the_first(self):
        with override_settings(TEAM_CHANNEL_KEYS=[KEY_B, KEY_A]):
            self.assertEqual(self.deliver(), "accepted")
            moved = self.change(
                self.member, "reconnect", self.channel_id, address="https://other.example.com/new"
            )
            self.assertEqual(moved["code"], 1, moved)
        [request] = self.address.sent
        self.assertEqual(request.url, ADDRESS)
        self.assertTrue(standard_webhooks_verify(self.secret, request.headers, request.body))
        self.assertEqual(channel_secrets.open_sealed(self.channel().address), None)
        with override_settings(TEAM_CHANNEL_KEYS=[KEY_B]):
            self.assertEqual(
                channel_secrets.open_sealed(self.channel().address), "https://other.example.com/new"
            )

    def test_no_address_or_secret_reaches_a_log_line_an_activity_entry_an_answer_or_an_error_report(self):
        lines, reports = [], []
        for name in ("info", "error", "debug", "warning"):
            self.patch(logging, name, side_effect=lambda message, kept=lines: kept.append(str(message)))
        self.patch(
            logging, "user", side_effect=lambda user, message, *args, **kwargs: lines.append(str(message))
        )
        self.patch(
            channel_posts,
            "capture_message",
            side_effect=lambda message, *args, **kwargs: reports.append(message),
        )
        answers = [self.listing(self.owner), self.change(self.member, "rename", self.channel_id, name="Wall")]
        rolled = self.change(self.member, "roll_secret", self.channel_id)
        secrets = [self.secret, rolled.pop("secret")]
        answers.append(rolled)
        self.address.answers = [
            RuntimeError("could not post to %s" % ADDRESS),
            requests.ConnectionError(ADDRESS),
            500,
            410,
        ]
        self.deliver()
        self.deliver(self.story("d4e5f6", "Ferry schedule"))
        self.deliver(self.story("g7h8i9", "Bridge closure"))
        answers.append(self.change(self.manager, "test", self.channel_id))
        answers.append(self.listing(self.member))

        self.assertEqual(reports, ["Team channel post to hooks.example.com failed: RuntimeError"])
        self.assertTrue(any("hooks.example.com" in line for line in lines))
        details = [entry.details for entry in TeamActivity.objects.filter(team=self.team)]
        everything = stdlib_json.dumps(
            [lines, reports, details, answers, [message.body for message in mail.outbox]]
        )
        for kept in [ADDRESS, "/services/T024", "x7Fq9wPa"] + secrets + [secret[6:20] for secret in secrets]:
            self.assertNotIn(kept, everything)
