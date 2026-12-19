"""Team notices (apps/team/notices.py, apps/team/tasks.py SendTeamNotice): mentions in comments, stories sent or
assigned to a teammate, and must read flags. Tests verify deduplication on comments and edits, must read fan-out to
site viewers only, per-person delivery choices (all three channels on by default), hourly push and daily email limits
with slot return, delivery-time seat/visibility/removal re-checks, and the GET /team/notices list with seen state."""

import datetime
import json as stdlib_json
from unittest.mock import patch

import redis
from django.conf import settings
from django.core import mail
from django.test import TestCase

from apps.notifications import budget, web_push
from apps.notifications.models import (
    PUSH_ACCEPTED,
    MUserAndroidTokens,
    MUserFeedNotification,
    MUserNotificationTokens,
    emails_sent_key,
)
from apps.team import notices
from apps.team.models import Team, TeamMember, TeamNoticeChoice
from apps.team.story_comments import MTeamComment
from apps.team.test_story_state import StoryStateMixin

NOTICE_IDS = (("auth_user", 979000), ("feeds", 994029000), ("team_team", 979400))


class TeamNoticesMixin(StoryStateMixin):
    first_ids = NOTICE_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup_notices)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            user.email = "%s@harbor.test" % user.username
            user.save(update_fields=["email"])
        mail.outbox.clear()

    def _cleanup_notices(self):
        MTeamComment.objects(team_id__in=sorted(self.story_state_teams)).delete()
        MUserNotificationTokens.objects(
            user_id__in=[self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk]
        ).delete()
        MUserAndroidTokens.objects(
            user_id__in=[self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk]
        ).delete()
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for pattern in ("team_notice_sent:*", "notify_budget:team:%s:*" % self.team.pk):
            keys = list(rsh.scan_iter(pattern))
            if keys:
                rsh.delete(*keys)
        rstat = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        rstat.delete(emails_sent_key())

    def said(self, answer):
        return {
            key: value for key, value in answer.items() if key not in ("result", "authenticated", "user_id")
        }

    def live_notices(self):
        heard = {}
        for channel, message in self.messages:
            if message.startswith("team:notice:"):
                heard.setdefault(channel, []).append(stdlib_json.loads(message[len("team:notice:") :]))
        return heard


class Test_MentionAndMustReadNotices(TeamNoticesMixin, TestCase):
    def test_mention_notifies_once_and_edit_notifies_only_newly_added_mentions(self):
        self.messages.clear()
        mail.outbox.clear()

        res = self.said(
            self.post(
                self.rosa,
                "stories/comment",
                story_hash=self.fair.story_hash,
                text="@marta @marta check this",
                **{"mentions[]": [str(self.marta.pk), str(self.marta.pk), str(self.rosa.pk)]},
            )
        )
        self.assertEqual(res["code"], 1)
        comment_id = res["comment"]["id"]

        # Marta gets exactly one live notice and one email; rosa (author) gets none.
        live = self.live_notices()
        self.assertEqual(list(live.keys()), [self.marta.username])
        self.assertEqual(len(live[self.marta.username]), 1)
        self.assertEqual(live[self.marta.username][0]["kind"], notices.KIND_MENTION)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.marta.email, mail.outbox[0].to[0])

        # Editing the comment while keeping marta and adding tomas notifies ONLY tomas.
        self.messages.clear()
        mail.outbox.clear()
        edited = self.said(
            self.post(
                self.rosa,
                "stories/comment/edit",
                comment_id=comment_id,
                text="@marta @tomas check this",
                **{"mentions[]": [str(self.marta.pk), str(self.tomas.pk)]},
            )
        )
        self.assertEqual(edited["code"], 1)
        live = self.live_notices()
        self.assertEqual(list(live.keys()), [self.tomas.username])
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn(self.tomas.email, mail.outbox[0].to[0])

    def test_must_read_notifies_only_viewers_except_flagger_and_not_on_clear(self):
        self.messages.clear()
        mail.outbox.clear()

        # Scoop is in Competitors (visible only to owner and marta). Marta flags it -> only owner notified.
        res = self.said(self.post(self.marta, "stories/must_read", story_hash=self.scoop.story_hash, on=1))
        self.assertEqual(res["code"], 1)
        self.assertEqual(list(self.live_notices().keys()), [self.owner.username])
        self.assertEqual(len(mail.outbox), 1)

        # Re-flagging and clearing send no notices.
        self.messages.clear()
        mail.outbox.clear()
        self.post(self.owner, "stories/must_read", story_hash=self.scoop.story_hash, on=1)
        self.post(self.owner, "stories/must_read", story_hash=self.scoop.story_hash, on=0)
        self.assertEqual(self.live_notices(), {})
        self.assertEqual(len(mail.outbox), 0)

        # Fair is visible to all 4; marta flags it -> owner, rosa, tomas notified (not marta).
        self.messages.clear()
        mail.outbox.clear()
        self.post(self.marta, "stories/must_read", story_hash=self.fair.story_hash, on=1)
        self.assertEqual(
            set(self.live_notices().keys()),
            {self.owner.username, self.rosa.username, self.tomas.username},
        )


class Test_NoticeChoicesAndLimits(TeamNoticesMixin, TestCase):
    def test_defaults_all_on_choices_endpoint_and_channel_filtering(self):
        # Defaults are phone=True, browser=True, email=True with no row in Postgres yet.
        all_on = {"phone": True, "browser": True, "email": True}
        got = self.said(self.get(self.marta, "notices/choices"))
        self.assertEqual(
            got,
            {"code": 1, "choices": all_on, "schedule_choices": all_on, "coverage_report": True},
        )
        self.assertEqual(TeamNoticeChoice.objects.filter(team=self.team, user=self.marta).count(), 0)

        # Turn off email, keep phone and browser on.
        saved = self.said(self.post(self.marta, "notices/choices", email="0"))
        self.assertEqual(
            saved,
            {
                "code": 1,
                "choices": {"phone": True, "browser": True, "email": False},
                "schedule_choices": all_on,
                "coverage_report": True,
            },
        )

        # Give marta an iOS token and verify phone fires while email does not.
        MUserNotificationTokens.objects(user_id=self.marta.pk).update_one(
            set__ios_tokens=["apns-marta-1"], upsert=True
        )
        mail.outbox.clear()
        with patch.object(
            MUserFeedNotification, "push_apns", return_value={"apns-marta-1": PUSH_ACCEPTED}
        ) as apns_mock, patch.object(web_push, "subscribed_devices", return_value=[]):
            res = notices.send_team_notice(
                team_id=self.team.pk,
                recipient_id=self.marta.pk,
                actor_id=self.rosa.pk,
                kind=notices.KIND_HANDED,
                story_hash=self.fair.story_hash,
                story_feed_id=self.fair.story_feed_id,
                text="Worth a look",
                dedup_key="test:choices:1",
            )
        self.assertEqual(res, {"live": True, "phone": True, "browser": False, "email": False})
        self.assertEqual(apns_mock.call_count, 1)
        self.assertEqual(len(mail.outbox), 0)

        # Turn phone off and email back on; verify phone skips and email sends.
        self.post(self.marta, "notices/choices", phone="0", email="1")
        with patch.object(MUserFeedNotification, "push_apns") as apns_mock, patch.object(
            web_push, "subscribed_devices", return_value=[]
        ):
            res = notices.send_team_notice(
                team_id=self.team.pk,
                recipient_id=self.marta.pk,
                actor_id=self.rosa.pk,
                kind=notices.KIND_HANDED,
                story_hash=self.fair.story_hash,
                story_feed_id=self.fair.story_feed_id,
                text="Worth another look",
                dedup_key="test:choices:2",
            )
        self.assertEqual(res, {"live": True, "phone": False, "browser": False, "email": True})
        self.assertEqual(apns_mock.call_count, 0)
        self.assertEqual(len(mail.outbox), 1)

    def test_hourly_push_limit_and_daily_email_limit_and_unused_slot_return(self):
        MUserNotificationTokens.objects(user_id=self.marta.pk).update_one(
            set__ios_tokens=["apns-marta-limit"], upsert=True
        )
        # First exhaust marta's hourly push budget (set limit to 1 for test speed).
        source = budget.team_source(self.team.pk, "teammate", self.marta.pk)
        with patch("apps.team.notices.team_limits", return_value={"notify_hourly_limit": 1}):
            # If user has NO devices (neither push nor web sends), slot is given back!
            with patch.object(
                MUserNotificationTokens,
                "get_tokens_for_user",
                return_value=MUserNotificationTokens(user_id=self.marta.pk, ios_tokens=[]),
            ), patch.object(web_push, "subscribed_devices", return_value=[]):
                res0 = notices.send_team_notice(
                    team_id=self.team.pk,
                    recipient_id=self.marta.pk,
                    actor_id=self.rosa.pk,
                    kind=notices.KIND_HANDED,
                    story_hash=self.fair.story_hash,
                    story_feed_id=self.fair.story_feed_id,
                    dedup_key="test:slot-return",
                )
            self.assertFalse(res0["phone"])
            self.assertTrue(res0["email"])

            # Now with an iOS device, first push succeeds and consumes the 1 slot.
            with patch.object(
                MUserFeedNotification, "push_apns", return_value={"apns-marta-limit": PUSH_ACCEPTED}
            ), patch.object(web_push, "subscribed_devices", return_value=[]):
                res1 = notices.send_team_notice(
                    team_id=self.team.pk,
                    recipient_id=self.marta.pk,
                    actor_id=self.rosa.pk,
                    kind=notices.KIND_HANDED,
                    story_hash=self.fair.story_hash,
                    story_feed_id=self.fair.story_feed_id,
                    dedup_key="test:slot-1",
                )
                self.assertTrue(res1["phone"])
                self.assertTrue(res1["email"])

                # Second push in the same hour is skipped, while email and live still succeed.
                res2 = notices.send_team_notice(
                    team_id=self.team.pk,
                    recipient_id=self.marta.pk,
                    actor_id=self.rosa.pk,
                    kind=notices.KIND_HANDED,
                    story_hash=self.fair.story_hash,
                    story_feed_id=self.fair.story_feed_id,
                    dedup_key="test:slot-2",
                )
                self.assertFalse(res2["phone"])
                self.assertTrue(res2["live"])
                self.assertTrue(res2["email"])

        # Daily email limit caps email while phone/live still send.
        rstat = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        rstat.hset(emails_sent_key(), self.marta.pk, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER)
        budget.give_back_story_slot(source, budget.hour_start())
        mail.outbox.clear()
        with patch.object(
            MUserFeedNotification, "push_apns", return_value={"apns-marta-limit": PUSH_ACCEPTED}
        ), patch.object(web_push, "subscribed_devices", return_value=[]):
            res3 = notices.send_team_notice(
                team_id=self.team.pk,
                recipient_id=self.marta.pk,
                actor_id=self.rosa.pk,
                kind=notices.KIND_HANDED,
                story_hash=self.fair.story_hash,
                story_feed_id=self.fair.story_feed_id,
                dedup_key="test:email-cap",
            )
        self.assertTrue(res3["live"])
        self.assertTrue(res3["phone"])
        self.assertFalse(res3["email"])
        self.assertEqual(len(mail.outbox), 0)


class Test_NoticeGuardsAndListing(TeamNoticesMixin, TestCase):
    def test_removed_teammate_unseen_site_lapsed_team_and_deleted_comment_send_nothing(self):
        # Unseen site (rosa doesn't see Competitors / self.scoop).
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.rosa.pk,
            actor_id=self.marta.pk,
            kind=notices.KIND_MUST_READ,
            story_hash=self.scoop.story_hash,
            story_feed_id=self.scoop.story_feed_id,
            dedup_key="test:unseen",
        )
        self.assertEqual(res, {"live": False, "phone": False, "browser": False, "email": False})

        # Deleted comment before delivery sends nothing.
        comment = MTeamComment(
            team_id=self.team.pk,
            story_hash=self.fair.story_hash,
            story_feed_id=self.fair.story_feed_id,
            user_id=self.rosa.pk,
            text="",
            mentions=[],
            created_date=datetime.datetime.now(),
            removed=True,
        ).save()
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.marta.pk,
            actor_id=self.rosa.pk,
            kind=notices.KIND_MENTION,
            story_hash=self.fair.story_hash,
            story_feed_id=self.fair.story_feed_id,
            comment_id=str(comment.pk),
            dedup_key="test:deleted-comment",
        )
        self.assertEqual(res, {"live": False, "phone": False, "browser": False, "email": False})

        # Teammate who left gets nothing (and their TeamNoticeChoice is cleaned up).
        TeamNoticeChoice.objects.create(team=self.team, user=self.tomas, email=False)
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
        self.assertEqual(TeamNoticeChoice.objects.filter(team=self.team, user=self.tomas).count(), 0)
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.tomas.pk,
            actor_id=self.rosa.pk,
            kind=notices.KIND_HANDED,
            story_hash=self.fair.story_hash,
            story_feed_id=self.fair.story_feed_id,
            dedup_key="test:left",
        )
        self.assertEqual(res, {"live": False, "phone": False, "browser": False, "email": False})

        # Inactive team sends nothing.
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.marta.pk,
            actor_id=self.rosa.pk,
            kind=notices.KIND_HANDED,
            story_hash=self.fair.story_hash,
            story_feed_id=self.fair.story_feed_id,
            dedup_key="test:lapsed",
        )
        self.assertEqual(res, {"live": False, "phone": False, "browser": False, "email": False})

    def test_notices_list_filters_visibility_tracks_unread_and_marks_seen(self):
        # Solo account gets not_found.
        self.assertEqual(self.said(self.get(self.solo, "notices"))["reason"], "not_found")
        self.assertEqual(self.said(self.get(self.solo, "notices/choices"))["reason"], "not_found")

        # Marta flags fair (visible to rosa) and scoop (hidden from rosa); tomas mentions rosa on fair.
        self.post(self.marta, "stories/must_read", story_hash=self.fair.story_hash, on=1)
        self.post(self.marta, "stories/must_read", story_hash=self.scoop.story_hash, on=1)
        self.post(
            self.tomas,
            "stories/comment",
            story_hash=self.fair.story_hash,
            text="@rosa look at paragraph 2",
            **{"mentions[]": [str(self.rosa.pk)]},
        )

        listed = self.said(self.get(self.rosa, "notices"))
        self.assertEqual(listed["code"], 1)
        self.assertEqual(listed["unread_count"], 2)
        self.assertEqual(
            {n["kind"] for n in listed["notices"]}, {notices.KIND_MENTION, notices.KIND_MUST_READ}
        )
        self.assertTrue(all(n["story_hash"] == self.fair.story_hash for n in listed["notices"]))

        # Mark seen clears unread count and publishes team:notices_seen: to rosa.
        self.messages.clear()
        seen_res = self.said(self.post(self.rosa, "notices/seen"))
        self.assertEqual(seen_res["code"], 1)
        self.assertIsNotNone(seen_res["notices_seen_at"])
        self.assertTrue(
            any(
                ch == self.rosa.username and msg.startswith("team:notices_seen:") for ch, msg in self.messages
            )
        )
        after = self.said(self.get(self.rosa, "notices"))
        self.assertEqual(after["unread_count"], 0)
        self.assertTrue(all(not n["unread"] for n in after["notices"]))
