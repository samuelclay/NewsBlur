"""Step 19: Alerts and delivery tests (apps/team/quiet_hours.py, alert_dedup.py, keyword_alerts.py,
broken_feeds.py, channel_providers.py, slack_interact.py, notify_send.py, notices.py, views.py).

Ways Step 19 can fail, each exercised at the highest level (views / send_team_rules / tasks):
- 15-minute batching (min_15): rule rejected on save, or second story within 15 min isn't held and flushed as summary.
- Quiet hours (team & personal, overnight wrap): non-manager edits team quiet hours, invalid times/tz accepted,
  stories (even on required rules) send immediately instead of holding until quiet hours end, or non-escalation
  notices push during quiet hours while escalations fail to bypass quiet hours.
- Rule active-hours schedule: stories arriving outside Mon-Fri 09:00-17:00 send immediately, or held Redis keys expire
  before Monday 09:00.
- Duplicate story clustering: duplicate stories sharing a NewsBlur sCL cluster, canonical URL (with UTM params), or
  normalized title alert twice when dedup is on, or stay suppressed when dedup is toggled off.
- Keyword & spike alerts: invalid regex accepted, folder-scoped alert leaks across folders, feeds watched only by
  keyword alerts miss notification markers, or spike alert fires before threshold / double-fires during cooldown.
- Broken feed alerts: <24h exception false-alarms, >=24h exception fails to alert assignees/managers/channels once,
  low-volume feed false-alarms as silent, high-volume silent feed misses alert, or recovery doesn't resolve outage.
- New channel providers (Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list): secrets leaked, email list
  delivers before verification, RFC 8058 unsubscribe doesn't pause, PagerDuty/Opsgenie blocked by team quiet hours,
  delivery log fails 50-row cap / 14-day prune, or Replay doesn't resend with fresh delivery_id.
- Slack interactive buttons: unmatched Slack email acts instead of returning ephemeral prompt, matched email fails to
  mark read / claim / save or fails to update message in place via chat.update."""

import datetime
import fnmatch
import hashlib
import hmac
import json as stdlib_json
import time
from unittest.mock import patch
from urllib.parse import urlencode

import pytz
import redis
from django.conf import settings
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.notifications import frequency
from apps.notifications.models import MUserFeedNotification
from apps.notifications.tasks import PostToTeamChannel
from apps.rss_feeds.models import Feed, MFetchHistory
from apps.team import (
    alert_dedup,
    broken_feeds,
    channel_posts,
    channel_providers,
    channel_secrets,
    keyword_alerts,
    notices,
    notify_rules,
    quiet_hours,
    slack_api,
    slack_posts,
)
from apps.team.models import (
    Team,
    TeamBrokenFeedAlert,
    TeamChannel,
    TeamChannelDelivery,
    TeamNotificationRule,
    TeamNotificationRuleChannel,
    TeamSlackWorkspace,
)
from apps.team.story_state import MTeamStory
from apps.team.test_team_channel_posts import FakeAddress
from apps.team.test_team_channels import KEY_A
from apps.team.test_team_notify_send import NotifySendMixin

ALERTS_IDS = (("auth_user", 987000), ("feeds", 994037000), ("team_team", 987000))
FIRST_ALERT_TEAM_ID = 987000
LAST_ALERT_TEAM_ID = 987999


class AlertsDeliveryMixin(NotifySendMixin):
    first_ids = ALERTS_IDS

    def setUp(self):
        super().setUp()
        self.add_sites(self.city_hall, self.harbor)
        self.owner.email = "owner@harbor.example.com"
        self.owner.save(update_fields=["email"])
        self.marta.email = "marta@harbor.example.com"
        self.marta.save(update_fields=["email"])
        self.rosa.email = "rosa@harbor.example.com"
        self.rosa.save(update_fields=["email"])
        self.addCleanup(self._clean_alerts_redis)

    def age_markers(self):
        MUserFeedNotification.objects(
            user_id__lte=-FIRST_ALERT_TEAM_ID, user_id__gte=-LAST_ALERT_TEAM_ID
        ).update(set__last_notification_date=datetime.datetime.now() - datetime.timedelta(days=14))

    def _clean_alerts_redis(self):
        MUserFeedNotification.objects(
            user_id__lte=-FIRST_ALERT_TEAM_ID, user_id__gte=-LAST_ALERT_TEAM_ID
        ).delete()
        MTeamStory._get_collection().delete_many(
            {"team_id": {"$gte": FIRST_ALERT_TEAM_ID, "$lte": LAST_ALERT_TEAM_ID}}
        )
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        alert_patterns = (
            "team:nmap:v*:987[0-9][0-9][0-9]:*",
            "team:nsync:987[0-9][0-9][0-9]",
            "notify_budget:team:987[0-9][0-9][0-9]:*",
            "team:alert_dedup:987[0-9][0-9][0-9]:*",
            "team:kw_spike:*",
            "team:kw_spike_cd:*",
            "team:slack_email:T_ALERTS:*",
            "team_notice_sent:*",
            "team:broken_feed_exc_since:*",
            "team_channel_replay:*",
            "sCL:994037*",
            "team_channel_post:*",
            "notify_window:987*",
            "notify_held*:987*",
            "notify_taking*:987*",
            "notify_lease:987*",
            "notify_flush_done:987*",
            "story_notified:*:994037*",
        )
        matched = [
            key
            for key in r.scan_iter(count=2000)
            if any(
                fnmatch.fnmatchcase(
                    key.decode("utf-8", errors="ignore") if isinstance(key, bytes) else key, p
                )
                for p in alert_patterns
            )
        ]
        if matched:
            r.delete(*matched)
        for member in r.zrange(frequency.FLUSH_KEY, 0, -1):
            text_m = member.decode("utf-8", errors="ignore") if isinstance(member, bytes) else str(member)
            if ":994037" in text_m:
                r.zrem(frequency.FLUSH_KEY, member)

    def client_for(self, user):
        c = Client()
        c.force_login(user)
        return c


class Test_Min15AndSchedules(AlertsDeliveryMixin, TestCase):
    def test_min_15_frequency_batches_and_flushes(self):
        c = self.client_for(self.owner)
        resp = c.post(
            reverse("team-notifications-rule"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "trigger": "every",
                "audience": "everyone",
                "phone": "1",
                "frequency": "min_15",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["code"], 1)
        rule = TeamNotificationRule.objects.get(team=self.team, team_folder=self.city_hall)
        self.assertEqual(rule.frequency, "min_15")
        notify_rules.sync_notification_markers(self.team.pk)
        self.age_markers()

        first = self.arrive(self.harbor, "Opening harbor ferry schedule")
        self.assertIn("marta", first)
        # Second story 2 minutes later is held in the 15-minute window.
        self.clock += 120
        second = self.arrive(self.harbor, "Second harbor ferry bulletin")
        self.assertNotIn("marta", second)

        # Advancing 15 minutes flushes the held summary.
        flushed = self.flush(15)
        self.assertIn("marta", flushed)

    def test_quiet_hours_endpoints_and_required_rule_hold(self):
        # Any active teammate (member or owner) can update team quiet hours (flat-team principle).
        rc = self.client_for(self.rosa)
        r_member_ok = rc.post(
            reverse("team-quiet-hours-team"),
            {"team_id": self.team.pk, "start_minute": 1320, "end_minute": 420, "timezone": "UTC"},
        ).json()
        self.assertEqual(r_member_ok["code"], 1)
        self.assertEqual(r_member_ok["team"]["start_minute"], 1320)

        # Invalid times and invalid timezone are rejected.
        oc = self.client_for(self.owner)
        self.assertEqual(
            oc.post(
                reverse("team-quiet-hours-team"),
                {"team_id": self.team.pk, "start_minute": 600, "end_minute": 600, "timezone": "UTC"},
            ).json()["reason"],
            "invalid_quiet_hours",
        )
        self.assertEqual(
            oc.post(
                reverse("team-quiet-hours-team"),
                {
                    "team_id": self.team.pk,
                    "start_minute": 1320,
                    "end_minute": 420,
                    "timezone": "Mars/Olympus",
                },
            ).json()["reason"],
            "invalid_timezone",
        )

        # Required immediate rule still waits during quiet hours and flushes as summary at 07:00 UTC!
        self.rule(self.city_hall, trigger="every", phone=True, required=True)
        notify_rules.sync_notification_markers(self.team.pk)
        self.age_markers()
        # 2026-06-10 23:30 UTC -> inside 22:00..07:00 quiet hours; ends 2026-06-11 07:00 UTC.
        night_ts = int(datetime.datetime(2026, 6, 10, 23, 30, tzinfo=pytz.UTC).timestamp())
        morning_ts = int(datetime.datetime(2026, 6, 11, 7, 1, tzinfo=pytz.UTC).timestamp())
        self.clock = night_ts
        with patch.object(quiet_hours, "now_unix", return_value=night_ts):
            sent_night = self.arrive(self.harbor, "Late night port maintenance notice")
        self.assertEqual(sent_night, {})

        # Still not flushed at 06:30 UTC.
        self.clock = int(datetime.datetime(2026, 6, 11, 6, 30, tzinfo=pytz.UTC).timestamp())
        self.assertEqual(self.flush(0), {})

        # Flushes at 07:01 UTC once quiet hours end.
        self.clock = morning_ts
        flushed = self.flush(0)
        self.assertIn("marta", flushed)

    def test_personal_quiet_hours_and_escalation_bypass_on_notices(self):
        # Marta sets personal quiet hours 12:00..14:00 UTC; Rosa has none.
        mc = self.client_for(self.marta)
        r_personal = mc.post(
            reverse("team-quiet-hours-personal"),
            {"team_id": self.team.pk, "start_minute": 720, "end_minute": 840, "timezone": "UTC"},
        ).json()
        self.assertEqual(r_personal["code"], 1)
        self.assertEqual(r_personal["personal"]["start_minute"], 720)

        self.rule(self.city_hall, trigger="every", phone=True)
        self.age_markers()
        noon_ts = int(datetime.datetime(2026, 6, 10, 12, 30, tzinfo=pytz.UTC).timestamp())
        self.clock = noon_ts
        with patch.object(quiet_hours, "now_unix", return_value=noon_ts):
            sent = self.arrive(self.harbor, "Midday harbor dredging announcement")
        self.assertNotIn("marta", sent)
        self.assertIn("rosa", sent)

        # In SendTeamNotice: KIND_MENTION sends live toast only during quiet hours, whereas KIND_ESCALATION bypasses!
        story = self.story(self.harbor, "Urgent channel closure advisory")
        with patch.object(quiet_hours, "now_unix", return_value=noon_ts), patch.object(
            notices, "_send_phone", return_value=True
        ) as mock_phone, patch.object(notices, "_send_email", return_value=True) as mock_email:
            res_mention = notices.send_team_notice(
                team_id=self.team.pk,
                recipient_id=self.marta.pk,
                actor_id=self.owner.pk,
                kind=notices.KIND_MENTION,
                story_hash=story.story_hash,
                story_feed_id=self.harbor.pk,
                text="please check this",
            )
            self.assertTrue(res_mention["live"])
            self.assertFalse(res_mention["phone"])
            self.assertFalse(res_mention["email"])
            self.assertEqual(mock_phone.call_count, 0)
            self.assertEqual(mock_email.call_count, 0)

            res_esc = notices.send_team_notice(
                team_id=self.team.pk,
                recipient_id=self.marta.pk,
                actor_id=None,
                kind=notices.KIND_ESCALATION,
                folder_id=self.city_hall.pk,
                story_hash=story.story_hash,
                story_feed_id=self.harbor.pk,
                extra={"folder_title": "City Hall", "minutes": 15, "count": 1},
            )
            self.assertTrue(res_esc["live"])
            self.assertTrue(res_esc["phone"])
            self.assertTrue(res_esc["email"])

    def test_rule_active_hours_weekend_hold_preserves_ttl_until_monday(self):
        oc = self.client_for(self.owner)
        # Mon-Fri (1+2+4+8+16 = 31), 09:00..17:00 UTC (540..1020).
        resp = oc.post(
            reverse("team-notifications-rule"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "trigger": "every",
                "audience": "everyone",
                "phone": "1",
                "frequency": "immediately",
                "active_days": "31",
                "active_start_minute": "540",
                "active_end_minute": "1020",
                "active_timezone": "UTC",
            },
        ).json()
        self.assertEqual(resp["code"], 1)
        notify_rules.sync_notification_markers(self.team.pk)
        self.age_markers()

        # Friday 18:00 UTC (2026-06-12 is Friday) -> next active window is Monday 2026-06-15 09:00 UTC (63h later).
        fri_ts = int(datetime.datetime(2026, 6, 12, 18, 0, tzinfo=pytz.UTC).timestamp())
        mon_ts = int(datetime.datetime(2026, 6, 15, 9, 1, tzinfo=pytz.UTC).timestamp())
        self.clock = fri_ts
        with patch.object(quiet_hours, "now_unix", return_value=fri_ts):
            sent_fri = self.arrive(self.harbor, "Friday evening zoning filing")
        self.assertEqual(sent_fri, {})

        # Verify TTL on held Redis key exceeds 63 hours so it will NOT expire over the weekend!
        rule = TeamNotificationRule.objects.get(team=self.team, team_folder=self.city_hall)
        pair = frequency.pair_name(self.marta.pk, self.harbor.pk, frequency.rule_source(rule.pk))
        ttl = self.r.ttl(frequency.held_key(pair))
        self.assertGreater(ttl, 63 * 3600)

        # Flushes Monday morning at 09:01 UTC.
        self.clock = mon_ts
        flushed = self.flush(0)
        self.assertIn("marta", flushed)


class Test_DuplicateClusteringAndKeywordAlerts(AlertsDeliveryMixin, TestCase):
    def test_duplicate_story_dedup_by_cluster_url_and_title_and_toggle(self):
        # Add a second feed in the same folder to simulate syndicated duplicates.
        wire = Feed.objects.create(
            feed_address="https://wire.example.com/feed.xml",
            feed_link="https://wire.example.com/",
            feed_title="Harbor Wire",
        )
        self.add_sites(self.city_hall, wire)
        self.rule(self.city_hall, trigger="every", phone=True)
        self.age_markers()

        # 1. Canonical URL match (differing only by utm_source).
        s1 = {
            "story_hash": "%s:dedup-url-1" % self.harbor.pk,
            "story_title": "Dock strike talks resume",
            "story_permalink": "https://news.example.com/dock-talks?utm_source=rss",
        }
        s2 = {
            "story_hash": "%s:dedup-url-2" % wire.pk,
            "story_title": "Different headline for same link",
            "story_permalink": "https://www.news.example.com/dock-talks?fbclid=xyz",
        }
        self.assertTrue(alert_dedup.claim_alert_dedup(self.team.pk, s1, scope="rule"))
        self.assertFalse(alert_dedup.claim_alert_dedup(self.team.pk, s2, scope="rule"))

        # 2. NewsBlur sCL:<story_hash> cluster match.
        c1 = {
            "story_hash": "%s:dedup-cl-1" % self.harbor.pk,
            "story_title": "Alpha short",
            "story_permalink": "https://a.example.com/1",
        }
        c2 = {
            "story_hash": "%s:dedup-cl-2" % wire.pk,
            "story_title": "Beta short",
            "story_permalink": "https://b.example.com/2",
        }
        self.r.set("sCL:%s" % c1["story_hash"], "cluster_99")
        self.r.set("sCL:%s" % c2["story_hash"], "cluster_99")
        self.assertTrue(alert_dedup.claim_alert_dedup(self.team.pk, c1, scope="rule"))
        self.assertFalse(alert_dedup.claim_alert_dedup(self.team.pk, c2, scope="rule"))

        # 3. End-to-end normalized title dedup in send_team_rules, then toggled OFF via /team/alerts/settings by member.
        first = self.arrive(self.harbor, "Port Authority approves new pier expansion")
        self.assertIn("marta", first)
        dup = self.arrive(wire, "Port Authority approves new pier expansion!")
        self.assertEqual(dup, {})

        rc = self.client_for(self.rosa)
        res = rc.post(
            reverse("team-alerts-settings"),
            {"team_id": self.team.pk, "dedup_alerts": "0"},
        ).json()
        self.assertEqual(res["code"], 1)
        self.assertFalse(res["dedup_alerts"])

        # Now duplicate title alerts again when toggle is OFF.
        not_deduped = self.arrive(wire, "Port Authority approves new pier expansion?")
        self.assertIn("marta", not_deduped)

    def test_duplicate_dedup_scoped_per_recipient_and_channel_and_skips_generic_short_titles(self):
        # test_team_alerts_delivery.py: a duplicate seen in folder A (owner + marta + channel A)
        # must NOT suppress folder B's distinct audience (rosa) or folder B's channel (channel B), and generic
        # short titles like "Weekly Roundup" / "Morning Briefing" must not collapse across unrelated feeds.
        feed_a = self.site("alpha_wire")
        feed_b = self.site("beta_wire")
        folder_a = self.team_folder("Alpha Desk", audience=[self.marta], feeds=[feed_a])
        folder_b = self.team_folder("Beta Desk", audience=[self.rosa], feeds=[feed_b])
        rule_a = self.rule(folder_a, trigger="every", phone=True)
        rule_b = self.rule(folder_b, trigger="every", phone=True)

        ch_a = TeamChannel.objects.create(
            team=self.team,
            kind=TeamChannel.KIND_WEBHOOK,
            name="Alpha Hook",
            address="sealed-a",
            address_hint="alpha.example",
            secret="sec-a",
            created_by=self.owner,
            updated_by=self.owner,
        )
        ch_b = TeamChannel.objects.create(
            team=self.team,
            kind=TeamChannel.KIND_WEBHOOK,
            name="Beta Hook",
            address="sealed-b",
            address_hint="beta.example",
            secret="sec-b",
            created_by=self.owner,
            updated_by=self.owner,
        )
        TeamNotificationRuleChannel.objects.create(rule=rule_a, channel=ch_a)
        TeamNotificationRuleChannel.objects.create(rule=rule_b, channel=ch_b)
        notify_rules.rules_changed(self.team.pk)
        notify_rules.sync_notification_markers(self.team.pk)
        self.age_markers()

        queued_channels = []
        with patch.object(
            channel_posts, "queue_story_post", side_effect=lambda cid, *a, **kw: queued_channels.append(cid)
        ):
            sent_a = self.arrive(feed_a, "Port Authority approves new pier expansion")
            self.assertEqual(sorted(sent_a), ["marta", "owner"])
            self.assertEqual(queued_channels, [ch_a.pk])

            queued_channels.clear()
            sent_b = self.arrive(feed_b, "Port Authority approves new pier expansion!")
            # owner already got the duplicate from Alpha Desk -> suppressed; rosa & ch_b were never notified -> sent!
            self.assertEqual(sorted(sent_b), ["rosa"])
            self.assertEqual(queued_channels, [ch_b.pk])

        # Generic short titles on unrelated feeds in the same folder do NOT collapse without URL/cluster match.
        shared_wire = self.site("gamma_wire")
        self.add_sites(self.city_hall, shared_wire)
        self.rule(self.city_hall, trigger="every", phone=True)
        self.age_markers()

        r1 = self.arrive(self.harbor, "Weekly Roundup")
        self.assertIn("marta", r1)
        r2 = self.arrive(shared_wire, "Weekly Roundup")
        self.assertIn("marta", r2)

        m1 = self.arrive(self.harbor, "Morning Briefing")
        self.assertIn("marta", m1)
        m2 = self.arrive(shared_wire, "Morning Briefing")
        self.assertIn("marta", m2)

    def test_keyword_alert_catastrophic_regex_times_out_quickly_and_caps_haystack(self):
        # test_team_alerts_delivery.py: catastrophic backtracking regex patterns must be bounded by
        # timeout and haystack size so they can never hang a notifications worker.
        oc = self.client_for(self.owner)
        for name, pattern in (("Evil1", "(a+)+$"), ("Evil2", "(a|aa)+$")):
            res = oc.post(
                reverse("team-keyword-alerts-save"),
                {
                    "team_id": self.team.pk,
                    "name": name,
                    "query": pattern,
                    "is_regex": "1",
                    "match_fields[]": ["title", "text"],
                    "audience": "everyone",
                },
            ).json()
            self.assertEqual(res["code"], 1, res)

        needle_res = oc.post(
            reverse("team-keyword-alerts-save"),
            {
                "team_id": self.team.pk,
                "name": "Haystack cap",
                "query": "deepneedle",
                "is_regex": "0",
                "match_fields[]": ["text"],
                "audience": "everyone",
            },
        ).json()
        self.assertEqual(needle_res["code"], 1, needle_res)
        self.team.refresh_from_db()

        evil_story = {
            "story_hash": "%s:redos1" % self.harbor.pk,
            "story_title": "a" * 35 + "!",
            "story_content": "a" * 35 + "!",
            "story_permalink": "https://harbor.example.com/redos1",
        }
        started = time.monotonic()
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            queued = keyword_alerts.evaluate_keyword_alerts(self.team, self.harbor, [evil_story])
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.5)
        self.assertEqual(queued, 0)
        self.assertEqual(mock_notice.call_count, 0)

        # Text past MAX_HAYSTACK_CHARS (20,000) is truncated and does not match; text within cap matches.
        far_story = {
            "story_hash": "%s:far1" % self.harbor.pk,
            "story_title": "Long report",
            "story_content": ("x" * (keyword_alerts.MAX_HAYSTACK_CHARS + 500)) + " deepneedle",
            "story_permalink": "https://harbor.example.com/far1",
        }
        near_story = {
            "story_hash": "%s:near1" % self.harbor.pk,
            "story_title": "Short report",
            "story_content": "intro deepneedle outro",
            "story_permalink": "https://harbor.example.com/near1",
        }
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            self.assertEqual(keyword_alerts.evaluate_keyword_alerts(self.team, self.harbor, [far_story]), 0)
            self.assertGreater(
                keyword_alerts.evaluate_keyword_alerts(self.team, self.harbor, [near_story]), 0
            )
            self.assertGreater(mock_notice.call_count, 0)

    def test_keyword_alert_matching_markers_and_spike_cooldown(self):
        oc = self.client_for(self.owner)
        # Invalid regex rejected.
        bad = oc.post(
            reverse("team-keyword-alerts-save"),
            {"team_id": self.team.pk, "name": "Bad", "query": "[unclosed", "is_regex": "1"},
        ).json()
        self.assertEqual(bad["reason"], "invalid_regex")

        # Valid regex keyword alert on City Hall folder (no TeamNotificationRule at all!).
        created = oc.post(
            reverse("team-keyword-alerts-save"),
            {
                "team_id": self.team.pk,
                "name": "Ferry outages",
                "query": r"ferry\s+(delay|outage)",
                "is_regex": "1",
                "match_fields[]": ["title", "text"],
                "folder_id": str(self.city_hall.pk),
                "audience": "everyone",
            },
        ).json()
        self.assertEqual(created["code"], 1)
        self.team.refresh_from_db()
        self.assertIsNotNone(self.team.alerts_since)

        # Marker sync picks up harbor feed even with zero TeamNotificationRules!
        notify_rules.sync_notification_markers(self.team.pk)
        self.assertTrue(
            MUserFeedNotification.objects(user_id=-self.team.pk, feed_id=self.harbor.pk).first() is not None
        )

        # Matching story queues keyword notices; non-matching story queues nothing.
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            stories = [
                {
                    "story_hash": "%s:kw1" % self.harbor.pk,
                    "story_title": "Morning ferry delay at Pier 4",
                    "story_content": "Boats slowed by fog",
                    "story_permalink": "https://harbor.example.com/kw1",
                },
                {
                    "story_hash": "%s:kw2" % self.harbor.pk,
                    "story_title": "Sunny weekend forecast",
                    "story_content": "Clear skies",
                    "story_permalink": "https://harbor.example.com/kw2",
                },
            ]
            queued = keyword_alerts.evaluate_keyword_alerts(self.team, self.harbor, stories)
            self.assertGreater(queued, 0)
            self.assertTrue(
                all(call.kwargs["kind"] == notices.KIND_KEYWORD_ALERT for call in mock_notice.call_args_list)
            )
            self.assertTrue(
                all(
                    call.kwargs["story_hash"] == "%s:kw1" % self.harbor.pk
                    for call in mock_notice.call_args_list
                )
            )

        # Delete keyword alert, then create a Spike alert (3 matches in 30 min, 60 min cooldown).
        oc.post(
            reverse("team-keyword-alerts-delete"),
            {"team_id": self.team.pk, "alert_id": created["alert"]["id"]},
        )
        spike = oc.post(
            reverse("team-keyword-alerts-save"),
            {
                "team_id": self.team.pk,
                "name": "Bridge spike",
                "query": "bridge",
                "spike_count": "3",
                "spike_window_minutes": "30",
                "spike_cooldown_minutes": "60",
                "audience": "everyone",
            },
        ).json()
        self.assertEqual(spike["code"], 1)

        base_ts = int(time.time())
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            # First 2 matching stories do NOT fire.
            for idx in (1, 2):
                keyword_alerts.evaluate_keyword_alerts(
                    self.team,
                    self.harbor,
                    [
                        {
                            "story_hash": "%s:sp%d" % (self.harbor.pk, idx),
                            "story_title": "Bridge %d" % idx,
                            "story_content": "",
                        }
                    ],
                    now_ts=base_ts + idx * 10,
                )
            self.assertEqual(mock_notice.call_count, 0)

            # 3rd matching story triggers ONE spike alert!
            keyword_alerts.evaluate_keyword_alerts(
                self.team,
                self.harbor,
                [{"story_hash": "%s:sp3" % self.harbor.pk, "story_title": "Bridge 3", "story_content": ""}],
                now_ts=base_ts + 30,
            )
            fired_count = mock_notice.call_count
            self.assertGreater(fired_count, 0)
            self.assertEqual(mock_notice.call_args_list[0].kwargs["kind"], notices.KIND_SPIKE_ALERT)

            # 4th matching story inside 60 min cooldown does NOT re-fire!
            keyword_alerts.evaluate_keyword_alerts(
                self.team,
                self.harbor,
                [{"story_hash": "%s:sp4" % self.harbor.pk, "story_title": "Bridge 4", "story_content": ""}],
                now_ts=base_ts + 60,
            )
            self.assertEqual(mock_notice.call_count, fired_count)


class Test_BrokenFeedsChannelsAndSlackInteract(AlertsDeliveryMixin, TestCase):
    def test_broken_feed_exception_silence_once_per_outage_and_recovery(self):
        now = datetime.datetime(2026, 6, 15, 12, 0, 0)
        self.addCleanup(lambda: MFetchHistory.objects(feed_id=self.harbor.pk).delete())
        # 1. Failing < 24h (consecutive errors started 10h ago) does NOT alert.
        Feed.objects.filter(pk=self.harbor.pk).update(
            has_feed_exception=True,
            exception_code=500,
            last_story_date=now - datetime.timedelta(hours=10),
        )
        MFetchHistory.objects(feed_id=self.harbor.pk).update_one(
            set__feed_fetch_history=[
                [now - datetime.timedelta(hours=1), 500, "Server error"],
                [now - datetime.timedelta(hours=10), 500, "Server error"],
                [now - datetime.timedelta(hours=12), 200, "OK"],
            ],
            upsert=True,
        )
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            res = broken_feeds.check_team_broken_feeds(self.team, now=now)
            self.assertEqual(res, {"alerted": 0, "resolved": 0})
            self.assertEqual(mock_notice.call_count, 0)

        # 2. Failing >= 24h (consecutive errors started 30h ago) alerts ONCE and does not double-alert.
        MFetchHistory.objects(feed_id=self.harbor.pk).update_one(
            set__feed_fetch_history=[
                [now - datetime.timedelta(hours=1), 500, "Server error"],
                [now - datetime.timedelta(hours=15), 500, "Server error"],
                [now - datetime.timedelta(hours=30), 500, "Server error"],
                [now - datetime.timedelta(hours=32), 200, "OK"],
            ],
            upsert=True,
        )
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            res = broken_feeds.check_team_broken_feeds(self.team, now=now)
            self.assertEqual(res["alerted"], 1)
            self.assertGreater(mock_notice.call_count, 0)
            self.assertEqual(mock_notice.call_args_list[0].kwargs["kind"], notices.KIND_BROKEN_FEED)

            # Second run during same outage alerts 0.
            res2 = broken_feeds.check_team_broken_feeds(self.team, now=now + datetime.timedelta(hours=6))
            self.assertEqual(res2["alerted"], 0)

        oc = self.client_for(self.owner)
        listing = oc.get(reverse("team-alerts-settings"), {"team_id": self.team.pk}).json()
        self.assertEqual(len(listing["broken_feeds"]), 1)
        self.assertEqual(listing["broken_feeds"][0]["reason"], TeamBrokenFeedAlert.REASON_EXCEPTION)

        # 3. Feed recovers -> open alert resolved.
        Feed.objects.filter(pk=self.harbor.pk).update(
            has_feed_exception=False,
            exception_code=0,
            last_story_date=now + datetime.timedelta(hours=7),
        )
        res3 = broken_feeds.check_team_broken_feeds(self.team, now=now + datetime.timedelta(hours=8))
        self.assertEqual(res3["resolved"], 1)
        self.assertEqual(
            TeamBrokenFeedAlert.objects.filter(team=self.team, resolved_date__isnull=True).count(), 0
        )

        # 4. Unusual silence: low-volume feed (2/mo) silent 10d -> NO alert; active feed (30/mo) silent 8d -> ALERTS.
        Feed.objects.filter(pk=self.harbor.pk).update(
            average_stories_per_month=2,
            stories_last_month=2,
            last_story_date=now - datetime.timedelta(days=10),
        )
        self.assertEqual(broken_feeds.check_team_broken_feeds(self.team, now=now)["alerted"], 0)

        Feed.objects.filter(pk=self.harbor.pk).update(
            average_stories_per_month=30,
            stories_last_month=30,
            last_story_date=now - datetime.timedelta(days=8),
        )
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            res4 = broken_feeds.check_team_broken_feeds(self.team, now=now)
            self.assertEqual(res4["alerted"], 1)
            self.assertEqual(
                TeamBrokenFeedAlert.objects.filter(
                    team=self.team, feed_id=self.harbor.pk, resolved_date__isnull=True
                )
                .first()
                .reason,
                TeamBrokenFeedAlert.REASON_SILENT,
            )

    def test_broken_feed_exception_ignores_old_last_story_date_when_error_is_recent(self):
        # test_team_alerts_delivery.py: a feed whose last story was 48h ago but whose exception
        # started 1h ago must NOT alert yet (duration is measured from consecutive exceptions, not last_story_date).
        now = datetime.datetime(2026, 6, 15, 12, 0, 0)
        self.addCleanup(lambda: MFetchHistory.objects(feed_id=self.harbor.pk).delete())
        Feed.objects.filter(pk=self.harbor.pk).update(
            has_feed_exception=True,
            exception_code=502,
            last_story_date=now - datetime.timedelta(hours=48),
        )
        MFetchHistory.objects(feed_id=self.harbor.pk).update_one(
            set__feed_fetch_history=[
                [now - datetime.timedelta(hours=1), 502, "Bad Gateway"],
                [now - datetime.timedelta(hours=2), 200, "OK"],
            ],
            upsert=True,
        )
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            res = broken_feeds.check_team_broken_feeds(self.team, now=now)
            self.assertEqual(res, {"alerted": 0, "resolved": 0})
            self.assertEqual(mock_notice.call_count, 0)

        # Even without MFetchHistory, a feed with 48h-old last_story_date stamps first-seen in Redis and waits 24h.
        fallback_feed = self.site("slow_feed")
        self.add_sites(self.city_hall, fallback_feed)
        self.addCleanup(lambda: MFetchHistory.objects(feed_id=fallback_feed.pk).delete())
        Feed.objects.filter(pk=fallback_feed.pk).update(
            has_feed_exception=True,
            exception_code=500,
            last_story_date=now - datetime.timedelta(hours=48),
        )
        with patch("apps.team.notices.queue_schedule_notice") as mock_notice:
            self.assertEqual(broken_feeds.check_team_broken_feeds(self.team, now=now)["alerted"], 0)
            self.assertEqual(
                broken_feeds.check_team_broken_feeds(self.team, now=now + datetime.timedelta(hours=12))[
                    "alerted"
                ],
                0,
            )
            self.assertEqual(mock_notice.call_count, 0)
            self.assertEqual(
                broken_feeds.check_team_broken_feeds(self.team, now=now + datetime.timedelta(hours=25))[
                    "alerted"
                ],
                2,
            )
            self.assertGreater(mock_notice.call_count, 0)

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_new_providers_email_verify_unsub_pagerduty_bypass_and_delivery_log_replay(self):
        oc = self.client_for(self.owner)
        # Connect Discord, Telegram, Google Chat, PagerDuty, Opsgenie, Email list.
        providers = [
            (
                "discord",
                "Newsroom Discord",
                {"address": "https://discord.com/api/webhooks/12345/secret-token-abc"},
            ),
            ("telegram", "Desk Telegram", {"bot_token": "123456:ABC-DEF1234ghIkl-zyx", "chat_id": "-100999"}),
            (
                "google_chat",
                "Editorial Space",
                {"address": "https://chat.googleapis.com/v1/spaces/AAA/messages?key=k&token=t"},
            ),
            ("pagerduty", "On-call PD", {"routing_key": "r" * 32, "severity": "critical"}),
            ("opsgenie", "On-call OG", {"api_key": "g" * 32, "region": "eu", "priority": "P1"}),
            ("email_list", "Editors Distro", {"email": "editors@harbor.example.com"}),
        ]
        created_ids = {}
        mail.outbox = []
        with patch("apps.team.channel_edits.validate_public_url", return_value=None):
            for kind, name, extra in providers:
                body = {"team_id": self.team.pk, "kind": kind, "name": name}
                body.update(extra)
                res = oc.post(reverse("team-channels-provider"), body).json()
                self.assertEqual(res["code"], 1, (kind, res))
                created_ids[kind] = res["channel_id"]
                # Verify raw secret/token/email never leaks in response JSON.
                raw_json = stdlib_json.dumps(res)
                self.assertNotIn("secret-token-abc", raw_json)
                self.assertNotIn("ABC-DEF1234ghIkl", raw_json)
                self.assertNotIn("r" * 32, raw_json)
                self.assertNotIn("g" * 32, raw_json)
                self.assertNotIn("editors@harbor.example.com", raw_json)

        # Email list: verification email sent; unverified delivery refused; verify link enables delivery;
        # delivery includes RFC 8058 List-Unsubscribe-Post header; unsubscribe pauses channel.
        email_cid = created_ids["email_list"]
        # Trigger verification send directly (in Django TestCase transactions don't fire on_commit).
        self.assertTrue(channel_providers.send_email_list_verification(email_cid))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["editors@harbor.example.com"])

        outcome_before = channel_posts.deliver(
            channel_id=email_cid,
            event=channel_posts.EVENT_KEYWORD,
            alert_title="Test alert",
            alert_body="Should not send yet",
        )
        self.assertEqual(outcome_before, "unverified")

        verify_token = channel_providers.email_verify_token(email_cid)
        v_get = oc.get(reverse("team-channels-email-verify", kwargs={"token": verify_token}))
        self.assertEqual(v_get.status_code, 200)
        self.assertIsNone(TeamChannel.objects.get(pk=email_cid).verified_date)
        v_resp = oc.post(reverse("team-channels-email-verify", kwargs={"token": verify_token}))
        self.assertEqual(v_resp.status_code, 200)

        mail.outbox = []
        outcome_after = channel_posts.deliver(
            channel_id=email_cid,
            event=channel_posts.EVENT_KEYWORD,
            alert_title="Verified alert",
            alert_body="Hello editors",
            alert_url="https://harbor.example.com/1",
        )
        self.assertEqual(outcome_after, channel_posts.ACCEPTED)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].extra_headers.get("List-Unsubscribe-Post"), "List-Unsubscribe=One-Click"
        )

        unsub_token = channel_providers.email_unsub_token(email_cid)
        u_resp = Client().post(reverse("team-channels-email-unsubscribe", kwargs={"token": unsub_token}))
        self.assertEqual(u_resp.status_code, 200)
        email_ch = TeamChannel.objects.get(pk=email_cid)
        self.assertEqual(email_ch.status, TeamChannel.STATUS_PAUSED)
        self.assertEqual(email_ch.paused_reason, "unsubscribed")

        # PagerDuty bypasses team quiet hours while Discord holds until quiet hours end!
        pd_cid = created_ids["pagerduty"]
        dc_cid = created_ids["discord"]
        rule = self.rule(self.city_hall, trigger="every", phone=False)
        TeamNotificationRuleChannel.objects.create(rule=rule, channel_id=pd_cid)
        TeamNotificationRuleChannel.objects.create(rule=rule, channel_id=dc_cid)
        Team.objects.filter(pk=self.team.pk).update(
            quiet_hours_start=1320, quiet_hours_end=420, quiet_hours_timezone="UTC"
        )
        Team.start_alerts(self.team.pk)
        notify_rules.rules_changed(self.team.pk)
        notify_rules.sync_notification_markers(self.team.pk)
        self.age_markers()

        night_ts = int(datetime.datetime(2026, 6, 10, 23, 30, tzinfo=pytz.UTC).timestamp())
        self.clock = night_ts
        queued_channels = []
        with patch.object(quiet_hours, "now_unix", return_value=night_ts), patch.object(
            channel_posts, "queue_story_post", side_effect=lambda cid, *a, **kw: queued_channels.append(cid)
        ):
            self.arrive(self.harbor, "Critical pier outage alert")
        self.assertIn(pd_cid, queued_channels)
        self.assertNotIn(dc_cid, queued_channels)

        # Delivery log: deliver to Discord & PagerDuty, verify 50-row cap, 14-day prune, and manual Replay!
        fake = FakeAddress([202, 200, 200])
        with patch.object(channel_posts, "_adapter", return_value=fake), patch.object(
            channel_providers, "public_session", side_effect=lambda adapter=None: _session_with(fake)
        ):
            out = channel_posts.deliver(
                channel_id=pd_cid,
                event=channel_posts.EVENT_KEYWORD,
                alert_title="Pier down",
                alert_body="Immediate response",
                alert_url="https://harbor.example.com/pier",
            )
            self.assertEqual(out, channel_posts.ACCEPTED)
            self.assertEqual(len(fake.sent), 1)
            self.assertIn("events.pagerduty.com", fake.sent[0].url)

            # List deliveries via API & trigger Replay!
            d_list = oc.get(
                reverse("team-channels-deliveries"), {"team_id": self.team.pk, "channel_id": pd_cid}
            ).json()
            self.assertEqual(d_list["code"], 1)
            self.assertEqual(len(d_list["deliveries"]), 1)
            orig = d_list["deliveries"][0]
            self.assertTrue(orig["can_replay"])

            replayed = oc.post(
                reverse("team-channels-deliveries-replay"),
                {"team_id": self.team.pk, "channel_id": pd_cid, "delivery_id": orig["id"]},
            ).json()
            self.assertEqual(replayed["code"], 1)
            self.assertNotEqual(replayed["delivery"]["delivery_id"], orig["delivery_id"])
            self.assertEqual(replayed["delivery"]["event"], "replay")
            self.assertEqual(len(fake.sent), 2)

        # 50-row cap + 14-day retention pruning.
        pd_ch = TeamChannel.objects.get(pk=pd_cid)
        for idx in range(55):
            channel_providers.record_delivery(
                channel=pd_ch,
                delivery_id="msg_cap_%d" % idx,
                event="story",
                outcome="accepted",
                http_status=200,
                summary="Story %d" % idx,
            )
        self.assertEqual(TeamChannelDelivery.objects.filter(channel=pd_ch).count(), 50)
        old_time = datetime.datetime.now() - datetime.timedelta(days=20)
        first_pk = TeamChannelDelivery.objects.filter(channel=pd_ch).order_by("pk").first().pk
        TeamChannelDelivery.objects.filter(pk=first_pk).update(created_date=old_time)
        pruned = channel_providers.prune_old_deliveries()
        self.assertEqual(pruned, 1)
        self.assertEqual(TeamChannelDelivery.objects.filter(channel=pd_ch).count(), 49)

    @override_settings(
        TEAM_CHANNEL_KEYS=[KEY_A],
        SLACK_CLIENT_ID="cid",
        SLACK_CLIENT_SECRET="csec",
        SLACK_SIGNING_SECRET="signing-secret-test",
        SLACK_APP_ID="A_TEST",
    )
    def test_slack_interactive_buttons_match_email_claim_mark_read_and_ephemeral(self):
        workspace = TeamSlackWorkspace.objects.create(
            team=self.team,
            slack_team_id="T_ALERTS",
            slack_team_name="Harbor Slack",
            bot_user_id="U_BOT",
            app_id="A_TEST",
            scopes="chat:write,users:read.email",
            token=channel_secrets.seal("xoxb-test-token"),
            status=TeamSlackWorkspace.STATUS_WORKING,
            installed_by=self.owner,
        )
        story = self.story(self.harbor, "Harbor council approves budget")

        def signed_post(payload_dict):
            raw_body = urlencode({"payload": stdlib_json.dumps(payload_dict)}).encode("utf-8")
            ts = str(int(time.time()))
            sig = (
                "v0="
                + hmac.new(
                    b"signing-secret-test",
                    b"v0:" + ts.encode("ascii") + b":" + raw_body,
                    hashlib.sha256,
                ).hexdigest()
            )
            return Client().post(
                reverse("team-channels-slack-interact"),
                data=raw_body,
                content_type="application/x-www-form-urlencoded",
                HTTP_X_SLACK_REQUEST_TIMESTAMP=ts,
                HTTP_X_SLACK_SIGNATURE=sig,
            )

        # 1. Unmatched Slack email returns ephemeral explanation.
        unmatched_payload = {
            "type": "block_actions",
            "team": {"id": workspace.slack_team_id},
            "user": {"id": "U_STRANGER"},
            "channel": {"id": "C123"},
            "message": {"ts": "1700000000.000100", "text": "Story", "blocks": []},
            "actions": [{"action_id": "nb_claim", "value": story.story_hash}],
        }
        with patch.object(
            slack_api,
            "call",
            return_value=slack_api.Answer(
                True, {"ok": True, "user": {"profile": {"email": "nobody@elsewhere.com"}}}, None, None
            ),
        ):
            resp = signed_post(unmatched_payload)
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["response_type"], "ephemeral")
            self.assertIn("match your Slack email", body["text"])

        # 2. Matched Slack email claims the story and updates the Slack message via chat.update.
        matched_payload = {
            "type": "block_actions",
            "team": {"id": workspace.slack_team_id},
            "user": {"id": "U_MARTA"},
            "channel": {"id": "C123"},
            "message": {"ts": "1700000000.000200", "text": "Story", "blocks": []},
            "actions": [{"action_id": "nb_claim", "value": story.story_hash}],
        }
        slack_calls = []

        def fake_slack_call(method, sealed_token=None, params=None, form=None, json_body=None):
            slack_calls.append((method, params, json_body))
            if method == "users.info":
                return slack_api.Answer(
                    True, {"ok": True, "user": {"profile": {"email": "marta@harbor.example.com"}}}, None, None
                )
            return slack_api.Answer(True, {"ok": True}, None, None)

        with patch.object(slack_api, "call", side_effect=fake_slack_call):
            resp = signed_post(matched_payload)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.content, b"")

        doc = MTeamStory._get_collection().find_one({"team_id": self.team.pk, "story_hash": story.story_hash})
        self.assertIsNotNone(doc)
        self.assertEqual(doc.get("claimed_by"), self.marta.pk)
        update_calls = [c for c in slack_calls if c[0] == "chat.update"]
        self.assertEqual(len(update_calls), 1)
        self.assertIn("Claimed by marta", stdlib_json.dumps(update_calls[0][2]["blocks"]))

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_replay_rate_limit_and_refuses_paused_channel(self):
        # test_team_alerts_delivery.py: Replay enforces a 1-minute per-channel rate limit and refuses
        # paused channels without consuming the rate-limit slot.
        oc = self.client_for(self.owner)
        res = oc.post(
            reverse("team-channels-provider"),
            {
                "team_id": self.team.pk,
                "kind": "pagerduty",
                "name": "On-call PD",
                "routing_key": "p" * 32,
                "severity": "critical",
            },
        ).json()
        self.assertEqual(res["code"], 1, res)
        pd_cid = res["channel_id"]

        fake = FakeAddress([202, 202, 202])
        with patch.object(channel_posts, "_adapter", return_value=fake), patch.object(
            channel_providers, "public_session", side_effect=lambda adapter=None: _session_with(fake)
        ):
            outcome = channel_posts.deliver(
                channel_id=pd_cid,
                event=channel_posts.EVENT_KEYWORD,
                alert_title="Pier alarm",
                alert_body="Check pier 9",
                alert_url="https://harbor.example.com/pier9",
            )
            self.assertEqual(outcome, channel_posts.ACCEPTED)
            orig_id = TeamChannelDelivery.objects.filter(channel_id=pd_cid).order_by("-pk").first().pk

            # Paused channel is refused before consuming rate-limit slot.
            TeamChannel.objects.filter(pk=pd_cid).update(
                status=TeamChannel.STATUS_PAUSED, paused_reason="failing"
            )
            paused_resp = oc.post(
                reverse("team-channels-deliveries-replay"),
                {"team_id": self.team.pk, "channel_id": pd_cid, "delivery_id": orig_id},
            ).json()
            self.assertEqual(paused_resp["code"], -1)
            self.assertEqual(paused_resp["reason"], "replay_unsupported")
            self.assertEqual(len(fake.sent), 1)
            self.assertFalse(channel_posts._redis().exists("team_channel_replay:%s" % pd_cid))

            # Reactivating lets the first Replay succeed, then a second within 1 minute is rate-limited.
            TeamChannel.objects.filter(pk=pd_cid).update(status=TeamChannel.STATUS_ACTIVE, paused_reason="")
            first_replay = oc.post(
                reverse("team-channels-deliveries-replay"),
                {"team_id": self.team.pk, "channel_id": pd_cid, "delivery_id": orig_id},
            ).json()
            self.assertEqual(first_replay["code"], 1, first_replay)
            self.assertEqual(len(fake.sent), 2)

            second_replay = oc.post(
                reverse("team-channels-deliveries-replay"),
                {"team_id": self.team.pk, "channel_id": pd_cid, "delivery_id": orig_id},
            ).json()
            self.assertEqual(second_replay["code"], -1)
            self.assertEqual(second_replay["reason"], "channel_test_too_soon")
            self.assertEqual(len(fake.sent), 2)

    @override_settings(TEAM_CHANNEL_KEYS=[KEY_A])
    def test_slack_alert_busy_retry_preserves_alert_fields(self):
        # test_team_alerts_delivery.py: when a Slack alert hits BUSY, the queued retry must carry
        # alert_title, alert_body, alert_url, and alert_extra so the retry does not post an empty alert.
        workspace = TeamSlackWorkspace.objects.create(
            team=self.team,
            slack_team_id="T_BUSY_TEST",
            slack_team_name="Harbor Slack",
            bot_user_id="U_BOT",
            app_id="A_BUSY",
            scopes="chat:write",
            token=channel_secrets.seal("xoxb-busy-token"),
            status=TeamSlackWorkspace.STATUS_WORKING,
            installed_by=self.owner,
        )
        slack_ch = TeamChannel.objects.create(
            team=self.team,
            kind=TeamChannel.KIND_SLACK,
            name="#alerts",
            workspace=workspace,
            address="C_ALERTS",
            address_hint="#alerts",
            created_by=self.owner,
            updated_by=self.owner,
        )
        posted_messages = []

        def fake_slack_post(channel, message):
            if not posted_messages:
                posted_messages.append(("busy", message))
                return slack_posts.BUSY, None, 2
            posted_messages.append(("sent", message))
            return channel_posts.ACCEPTED, "1700000001.000100", None

        with patch.object(slack_posts, "post", side_effect=fake_slack_post), patch.object(
            PostToTeamChannel, "apply_async"
        ) as retry_mock:
            first_out = channel_posts.deliver(
                channel_id=slack_ch.pk,
                event=channel_posts.EVENT_SPIKE,
                story_hash="%s:sp99" % self.harbor.pk,
                alert_title="Bridge spike: 5 stories in 30 min",
                alert_body="Pier bridge closed (Harbor News)",
                alert_url="https://harbor.example.com/bridge",
                alert_extra={"alert_id": 7, "count": 5},
            )
            self.assertEqual(first_out, "not_posted:waiting")
            self.assertEqual(retry_mock.call_count, 1)
            retry_kwargs = retry_mock.call_args.kwargs["kwargs"]
            self.assertEqual(retry_kwargs["alert_title"], "Bridge spike: 5 stories in 30 min")
            self.assertEqual(retry_kwargs["alert_body"], "Pier bridge closed (Harbor News)")
            self.assertEqual(retry_kwargs["alert_url"], "https://harbor.example.com/bridge")
            self.assertEqual(retry_kwargs["alert_extra"], {"alert_id": 7, "count": 5})

            retry_out = channel_posts.deliver(**retry_kwargs)
            self.assertEqual(retry_out, channel_posts.ACCEPTED)

        self.assertEqual(len(posted_messages), 2)
        sent_text = posted_messages[1][1]["text"]
        self.assertIn("Bridge spike: 5 stories in 30 min", sent_text)
        self.assertIn("Pier bridge closed (Harbor News)", sent_text)
        self.assertIn("https://harbor.example.com/bridge", sent_text)


def _session_with(adapter):
    import requests

    s = requests.Session()
    s.mount("https://", adapter)
    s.mount("http://", adapter)
    return s
