"""Coverage and schedules server tests — S7, S8, S9, S10: unread story escalation (Q4/Q5/Q6), handoff notes &
banner feed list / live pubsub / pruning (Q10), unread folder alerts (Q13), and Friday afternoon weekly coverage
report email with dark mode and RFC 8058 one-click unsubscribe (Q11/Q12)."""

import datetime
import json
from unittest.mock import patch

import pytz
import redis
from django.core import mail
from django.test import TestCase

from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.team import coverage_report, escalation, folder_days, handoffs, notices, unread_alerts
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamFolderAlert,
    TeamFolderDay,
    TeamFolderMember,
    TeamHandoffNote,
    TeamMember,
    TeamNotificationRule,
)
from apps.team.notify_edits import save_rule
from apps.team.test_coverage import CoverageMixin
from apps.team.test_folders import PERSONAL, RECEIPTS


def _unix(year, month, day, hour=0, minute=0, tz_name="UTC"):
    tz = pytz.timezone(tz_name)
    return int(tz.localize(datetime.datetime(year, month, day, hour, minute)).timestamp())


class Test_EscalationHandoffsAlertsAndReports(CoverageMixin, TestCase):
    def setUp(self):
        super().setUp()
        # Reset shared Redis daily email counts for these fixed test user IDs so repeated runs stay isolated.
        import redis
        from django.conf import settings

        from apps.notifications.models import emails_sent_key

        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        r_stats.hdel(emails_sent_key(), self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk)
        self.city_folder = TeamFolder.objects.get(team=self.team, title="City Hall")
        for u in (self.owner, self.marta, self.rosa, self.tomas):
            u.email = "%s@example.com" % u.username
            u.save(update_fields=["email"])
            Profile.objects.filter(user=u).update(last_seen_on=datetime.datetime.now(), timezone="UTC")

    def test_s7_escalation_personal_refused_read_dropped_unread_batched_once_to_teammates(self):
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        # Q4: personal folder refuses escalation.
        personal_folder = self.team_folder("Private Reading", read_mode=PERSONAL)
        _, err = save_rule(
            owner_seat,
            personal_folder.pk,
            None,
            {
                "trigger": TeamNotificationRule.TRIGGER_EVERY,
                "email": True,
                "escalate_minutes": 15,
            },
        )
        self.assertEqual(err, "escalation_personal_folder")

        # Shared folder rule with 15-minute escalation (Q6).
        rule_id, err = save_rule(
            owner_seat,
            self.city_folder.pk,
            None,
            {
                "trigger": TeamNotificationRule.TRIGGER_EVERY,
                "email": True,
                "escalate_minutes": 15,
            },
        )
        self.assertIsNone(err)

        s_read = self.story(self.city, "Already read by rosa")
        s_unread_1 = self.story(self.city, "Still unread 1")
        s_unread_2 = self.story(self.city, "Still unread 2")

        t0 = _unix(2026, 12, 15, 10, 0)
        for s in (s_read, s_unread_1, s_unread_2):
            escalation.schedule_escalation(self.team.pk, rule_id, s.story_hash, 15, now=t0)

        # Before 15 minutes pass, nothing fires.
        with patch("apps.team.notices.queue_schedule_notice") as q_early:
            self.assertEqual(escalation.process_due_escalations(now=t0 + 10 * 60), 0)
        self.assertEqual(q_early.call_count, 0)

        # Rosa reads s_read before the 15-minute timer fires -> Q4 drops it silently.
        self.mark_read(self.rosa, s_read)

        # At t0 + 16m -> batches s_unread_1 & s_unread_2 into ONE notice per active teammate who sees City Hall.
        with patch("apps.team.notices.queue_schedule_notice") as q_due:
            escalated = escalation.process_due_escalations(now=t0 + 16 * 60)
        self.assertEqual(escalated, 2)
        recipients = {call[1]["recipient_id"] for call in q_due.call_args_list}
        self.assertEqual(recipients, {self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk})
        for call in q_due.call_args_list:
            self.assertEqual(call[1]["kind"], notices.KIND_ESCALATION)
            self.assertEqual(call[1]["extra"]["count"], 2)
            self.assertEqual(call[1]["extra"]["minutes"], 15)

        # Escalation count recorded in Redis for folder_days.py.
        day_counts = escalation.read_day_counts(self.team.pk, datetime.date(2026, 12, 15))
        self.assertEqual(day_counts.get(self.city_folder.pk), 2)

        # Q5: re-queuing the same story_hash never escalates a second time.
        escalation.schedule_escalation(self.team.pk, rule_id, s_unread_1.story_hash, 15, now=t0 + 20 * 60)
        with patch("apps.team.notices.queue_schedule_notice") as q_dup:
            self.assertEqual(escalation.process_due_escalations(now=t0 + 40 * 60), 0)
        self.assertEqual(q_dup.call_count, 0)

    def test_s7_escalation_concurrent_schedule_interleaving_not_orphaned(self):
        # test_team_escalation_handoffs_reports.py: if schedule_escalation adds a new story while
        # _process_rule is popping the last due story, WATCH retries so the newly queued story keeps its timer.
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        rule_id, err = save_rule(
            owner_seat,
            self.city_folder.pk,
            None,
            {
                "trigger": TeamNotificationRule.TRIGGER_EVERY,
                "email": True,
                "escalate_minutes": 15,
            },
        )
        self.assertIsNone(err)

        s1 = self.story(self.city, "First unread escalation story")
        s2 = self.story(self.city, "Concurrent unread escalation story")
        t0 = _unix(2026, 12, 15, 11, 0)
        qkey = escalation.rule_queue_key(self.team.pk, rule_id)
        member = "%s:%s" % (self.team.pk, rule_id)

        def cleanup_esc():
            r = escalation._redis()
            r.zrem(escalation.DUE_KEY, member)
            r.delete(
                qkey,
                escalation.sent_dedup_key(self.team.pk, rule_id, s1.story_hash),
                escalation.sent_dedup_key(self.team.pk, rule_id, s2.story_hash),
                escalation.day_count_key(self.team.pk, datetime.date(2026, 12, 15)),
            )

        self.addCleanup(cleanup_esc)

        escalation.schedule_escalation(self.team.pk, rule_id, s1.story_hash, 15, now=t0)

        interleaved = []
        orig_zrange = redis.client.Pipeline.zrange

        def interleaving_zrange(pipe_self, name, start, end, *args, **kwargs):
            res = orig_zrange(pipe_self, name, start, end, *args, **kwargs)
            if name == qkey and not interleaved:
                interleaved.append(True)
                # Simulate a concurrent fetch queuing s2 right after reading an empty remaining slice.
                escalation.schedule_escalation(self.team.pk, rule_id, s2.story_hash, 15, now=t0 + 16 * 60)
            return res

        with patch.object(redis.client.Pipeline, "zrange", interleaving_zrange), patch(
            "apps.team.notices.queue_schedule_notice"
        ) as q_first:
            escalated_1 = escalation.process_due_escalations(now=t0 + 16 * 60)
        self.assertEqual(interleaved, [True])
        self.assertEqual(escalated_1, 1)
        self.assertTrue(any(call[1]["story_hash"] == s1.story_hash for call in q_first.call_args_list))

        # The due timer for s2 must still be present in DUE_KEY and fire 15 minutes later.
        self.assertEqual(escalation._redis().zscore(escalation.DUE_KEY, member), float(t0 + 31 * 60))
        with patch("apps.team.notices.queue_schedule_notice") as q_second:
            escalated_2 = escalation.process_due_escalations(now=t0 + 32 * 60)
        self.assertEqual(escalated_2, 1)
        self.assertTrue(any(call[1]["story_hash"] == s2.story_hash for call in q_second.call_args_list))

    def test_s8_handoff_notes_add_feed_list_notify_list_delete_and_prune(self):
        TeamFolderMember.objects.get_or_create(
            team_folder=self.city_folder, user=self.owner, kind=TeamFolderMember.KIND_ASSIGNED
        )
        TeamFolderMember.objects.get_or_create(
            team_folder=self.city_folder, user=self.marta, kind=TeamFolderMember.KIND_ASSIGNED
        )
        Team.bump_folders_version(self.team.pk)
        shifts = [
            {"user_id": self.owner.pk, "days": 127, "start_minute": 8 * 60, "end_minute": 16 * 60},
            {"user_id": self.marta.pk, "days": 127, "start_minute": 16 * 60, "end_minute": 22 * 60},
        ]
        self.post(
            self.owner,
            "schedules/save",
            team_id=self.team.pk,
            folder_id=self.city_folder.pk,
            kind="timetable",
            timezone="UTC",
            shifts=json.dumps(shifts),
        )

        # Owner posts a handoff note at 15:50 UTC -> targets marta (next shift 16:00..22:00).
        at_1550 = _unix(2026, 12, 15, 15, 50, "UTC")
        with patch("apps.team.handoffs.now_unix", return_value=at_1550):
            with patch("apps.team.notices.queue_schedule_notice") as q, patch(
                "apps.team.handoffs._publish_handoff"
            ) as pub:
                add_resp = self.post(
                    self.owner,
                    "handoffs/add",
                    team_id=self.team.pk,
                    folder_id=self.city_folder.pk,
                    text="Watch the budget vote story at 5pm.",
                )
            self.assertEqual(add_resp["code"], 1, add_resp)
            note = add_resp["note"]
            self.assertEqual(note["text"], "Watch the budget vote story at 5pm.")
            self.assertEqual(pub.call_count, 1)
            self.assertEqual(q.call_count, 1)
            self.assertEqual(q.call_args[1]["kind"], notices.KIND_HANDOFF)
            self.assertEqual(q.call_args[1]["recipient_id"], self.marta.pk)

            # Feed list includes team_handoffs for teammates who see City Hall.
            feeds = self.feed_list(self.marta)
            self.assertIn("team_handoffs", feeds)
            self.assertEqual(feeds["team_handoffs"][str(self.city_folder.pk)]["id"], note["id"])

            # History endpoint lists the note; every active teammate who sees the folder can delete it, while
            # an outsider is refused.
            hist = self.get(self.rosa, "handoffs", team_id=self.team.pk, folder_id=self.city_folder.pk)
            self.assertEqual(hist["code"], 1)
            self.assertEqual(len(hist["notes"]), 1)
            self.assertTrue(hist["notes"][0]["can_delete"])

            outsider = self.reader("outsider")
            refused = self.post(outsider, "handoffs/delete", team_id=self.team.pk, note_id=note["id"])
            self.assertEqual(refused["code"], -1)
            self.assertEqual(refused["reason"], "not_found")

            deleted = self.post(self.rosa, "handoffs/delete", team_id=self.team.pk, note_id=note["id"])
            self.assertEqual(deleted["code"], 1)
            self.assertIsNone(deleted["latest"])
            self.assertNotIn(str(self.city_folder.pk), self.feed_list(self.marta).get("team_handoffs", {}))

        # Prune drops notes older than 90 days.
        old_note = TeamHandoffNote.objects.create(
            team=self.team,
            team_folder=self.city_folder,
            author=self.owner,
            text="Very old handoff",
            created_date=datetime.datetime.now() - datetime.timedelta(days=100),
        )
        handoffs.prune_old_handoffs(self.team.pk)
        self.assertFalse(TeamHandoffNote.objects.filter(pk=old_note.pk).exists())

    def test_s9_unread_folder_alert_once_per_episode_and_clears_after_read(self):
        # City Hall is shared, 30 days old, has unread stories (1 ps, 2 nt), nobody has read it -> stale!
        # Assign rosa to City Hall; make Competitors personal so it never alerts.
        TeamFolderMember.objects.get_or_create(
            team_folder=self.city_folder, user=self.rosa, kind=TeamFolderMember.KIND_ASSIGNED
        )
        TeamFolder.objects.filter(pk=self.competitors.pk).update(read_mode=PERSONAL)
        Team.bump_folders_version(self.team.pk)

        nine_am_utc = _unix(2026, 12, 15, 9, 10, "UTC")
        with patch("apps.team.notices.queue_schedule_notice") as q1:
            count1 = unread_alerts.run_unread_folder_alerts(now=nine_am_utc)
        self.assertGreaterEqual(count1, 1)
        # City Hall alert exists; Competitors (personal) does NOT!
        self.assertTrue(
            TeamFolderAlert.objects.filter(team_folder=self.city_folder, user__isnull=True).exists()
        )
        self.assertFalse(TeamFolderAlert.objects.filter(team_folder=self.competitors).exists())

        # Recipients for assigned City Hall include only its assignee (rosa) + owner, NOT unassigned viewers.
        alerted_for_city = {
            call[1]["recipient_id"]
            for call in q1.call_args_list
            if any(f["folder_id"] == self.city_folder.pk for f in call[1]["extra"]["folders"])
        }
        self.assertEqual(alerted_for_city, {self.owner.pk, self.rosa.pk})
        self.assertNotIn(self.marta.pk, alerted_for_city)
        self.assertNotIn(self.tomas.pk, alerted_for_city)
        self.assertTrue(TeamActivity.objects.filter(team=self.team, action="folder_unread_alerted").exists())

        # Next day at 9 AM: still unread -> same episode, NO duplicate alert!
        next_day_9am = _unix(2026, 12, 16, 9, 10, "UTC")
        with patch("apps.team.notices.queue_schedule_notice") as q2:
            count2 = unread_alerts.run_unread_folder_alerts(now=next_day_9am)
        self.assertEqual(count2, 0)
        self.assertEqual(q2.call_count, 0)

        # Clear unread counts on City Hall -> next day clears the TeamFolderAlert row!
        UserSubscription.objects.filter(user=self.owner, feed=self.city).update(
            unread_count_positive=0, unread_count_neutral=0
        )
        day3_9am = _unix(2026, 12, 17, 9, 10, "UTC")
        with patch("apps.team.notices.queue_schedule_notice"):
            unread_alerts.run_unread_folder_alerts(now=day3_9am)
        self.assertFalse(
            TeamFolderAlert.objects.filter(team_folder=self.city_folder, user__isnull=True).exists()
        )

    def test_s9_unread_folder_alert_assigned_vs_unassigned_recipients(self):
        # test_team_escalation_handoffs_reports.py: assigned folders alert assignees + owner only;
        # unassigned shared folders fall back to all active viewers.
        TeamFolderMember.objects.get_or_create(
            team_folder=self.city_folder, user=self.rosa, kind=TeamFolderMember.KIND_ASSIGNED
        )
        unassigned_feed = self.site("wire_unassigned")
        unassigned_folder = self.team_folder("Unassigned Desk", feeds=[unassigned_feed])
        receipts_feed = self.site("wire_receipts")
        receipts_folder = self.team_folder(
            "Receipts Desk", read_mode=RECEIPTS, feeds=[receipts_feed], assigned=[self.rosa]
        )
        TeamFolder.objects.filter(pk__in=[unassigned_folder.pk, receipts_folder.pk]).update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=30)
        )
        for feed in (unassigned_feed, receipts_feed):
            UserSubscription.objects.filter(user=self.owner, feed=feed).update(
                unread_count_positive=1, unread_count_neutral=2, unread_count_negative=0
            )
        Team.bump_folders_version(self.team.pk)

        with patch("apps.team.notices.queue_schedule_notice") as q_alerts:
            unread_alerts.check_team_unread_alerts(self.team, now=_unix(2026, 12, 15, 9, 15, "UTC"))

        def recipients_for(folder_id):
            return {
                call[1]["recipient_id"]
                for call in q_alerts.call_args_list
                if any(f["folder_id"] == folder_id for f in call[1]["extra"]["folders"])
            }

        # Assigned shared folder: owner + rosa ONLY (third/fourth unassigned teammates marta & tomas NOT alerted).
        self.assertEqual(recipients_for(self.city_folder.pk), {self.owner.pk, self.rosa.pk})
        # Unassigned shared folder: falls back to all four viewers.
        self.assertEqual(
            recipients_for(unassigned_folder.pk),
            {self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk},
        )
        # Read-receipts assigned folder: stale assignee (rosa) + owner ONLY, not unassigned teammates.
        self.assertEqual(recipients_for(receipts_folder.pk), {self.owner.pk, self.rosa.pk})

    def test_s10_weekly_coverage_report_friday_4pm_q11_q12_and_one_click_off(self):
        # Record a counted day so the report has real figures.
        day = datetime.date(2026, 12, 16)
        Team.objects.filter(pk=self.team.pk).update(folder_days_through=day)
        fig = folder_days.empty_figure()
        fig["in"] = 12
        fig["read"] = 10
        fig["within"][0] = 6
        fig["within"][1] = 4
        fig["seconds"] = 3000
        fig["reads"] = {str(self.owner.pk): 6, str(self.rosa.pk): 4}
        fig["first"] = {str(self.owner.pk): 6, str(self.rosa.pk): 4}
        TeamFolderDay.objects.create(team=self.team, team_folder=self.city_folder, day=day, own=fig, tree=fig)

        # Flat-team principle: every active teammate is ON by default.
        # Put owner/rosa/tomas in UTC and marta in America/New_York (UTC-5 in Dec).
        Profile.objects.filter(user=self.owner).update(timezone="UTC")
        Profile.objects.filter(user=self.marta).update(timezone="America/New_York")

        # Thursday 16:00 UTC -> nobody gets a report.
        mail.outbox = []
        self.assertEqual(coverage_report.run_coverage_reports(now=_unix(2026, 12, 17, 16, 5, "UTC")), 0)

        # Friday 2026-12-18 16:05 UTC -> owner, rosa, and tomas get reports; marta is 11:05 EST (not 16:00 yet).
        mail.outbox = []
        sent = coverage_report.run_coverage_reports(now=_unix(2026, 12, 18, 16, 5, "UTC"))
        self.assertEqual(sent, 3)
        self.assertEqual(len(mail.outbox), 3)
        recipients = {m.to[0] for m in mail.outbox}
        self.assertTrue(any("owner@example.com" in r for r in recipients))
        self.assertTrue(any("rosa@example.com" in r for r in recipients))
        self.assertTrue(any("tomas@example.com" in r for r in recipients))
        msg = next(m for m in mail.outbox if "owner@example.com" in m.to[0])
        self.assertIn("List-Unsubscribe", msg.extra_headers)
        self.assertEqual(msg.extra_headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        html_alt = msg.alternatives[0][0]
        self.assertIn("prefers-color-scheme: dark", html_alt)
        self.assertIn("/team/coverage/report/off/", html_alt)

        # Running again same week does NOT double-send.
        self.assertEqual(coverage_report.run_coverage_reports(now=_unix(2026, 12, 18, 16, 30, "UTC")), 0)

        # Marta opts out via POST /team/coverage/report -> skipped at Friday 16:05 EST (21:05 UTC).
        pref_off = self.post(self.marta, "coverage/report", team_id=self.team.pk, on="0")
        self.assertEqual(pref_off["code"], 1)
        self.assertFalse(pref_off["coverage_report"])
        mail.outbox = []
        self.assertEqual(coverage_report.run_coverage_reports(now=_unix(2026, 12, 18, 21, 5, "UTC")), 0)

        # Marta opts back in via POST /team/coverage/report -> gets report at Friday 16:40 EST (21:40 UTC)!
        pref = self.post(self.marta, "coverage/report", team_id=self.team.pk, on="1")
        self.assertEqual(pref["code"], 1)
        self.assertTrue(pref["coverage_report"])
        mail.outbox = []
        sent_marta = coverage_report.run_coverage_reports(now=_unix(2026, 12, 18, 21, 40, "UTC"))
        self.assertEqual(sent_marta, 1)
        self.assertIn("marta@example.com", mail.outbox[0].to[0])

        # RFC 8058 one-click unsubscribe works WITHOUT login (POST) and turns coverage_report=False!
        token = coverage_report.make_report_off_token(self.team.pk, self.rosa.pk)
        unsub_resp = self.client.post("/team/coverage/report/off/%s" % token)
        self.assertEqual(unsub_resp.status_code, 200)
        rosa_seat = TeamMember.objects.get(team=self.team, user=self.rosa)
        self.assertFalse(rosa_seat.wants_coverage_report)

        # Bad token returns 404.
        self.assertEqual(self.client.get("/team/coverage/report/off/not-a-valid-token").status_code, 404)
