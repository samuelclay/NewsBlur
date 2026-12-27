"""Coverage and schedules server tests — S3, S4, S6: Time off permissions (Q9), covers, pausing ALL team
rules & notices including required rules (Q8), timezone-aware 5-minute beat activation/expiry & rotation turns,
departure cleanup, and separate Q14 schedule notice choices."""

import datetime
import json
from unittest.mock import patch

import pytz
from django.core import mail
from django.db import connection
from django.test import TestCase

from apps.notifications.models import MUserFeedNotification
from apps.profile.models import Profile
from apps.team import notices, notify_send, schedules, time_off
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamNotificationRule,
    TeamTimeOff,
)
from apps.team.notify_checkup import REACHED, TIME_OFF, team_checkup
from apps.team.notify_edits import save_rule
from apps.team.notify_rules import sync_notification_markers
from apps.team.test_coverage import CoverageMixin


def _unix(year, month, day, hour=0, minute=0, tz_name="UTC"):
    tz = pytz.timezone(tz_name)
    return int(tz.localize(datetime.datetime(year, month, day, hour, minute)).timestamp())


class Test_TeamTimeOffAndNoticeChoices(CoverageMixin, TestCase):
    def setUp(self):
        super().setUp()
        # Reset shared Redis daily email counts for these fixed test user IDs so repeated runs stay isolated.
        import redis
        from django.conf import settings

        from apps.notifications.models import emails_sent_key

        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        r_stats.hdel(emails_sent_key(), self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk)
        self.city_folder = TeamFolder.objects.get(team=self.team, title="City Hall")
        for u in (self.owner, self.marta, self.rosa):
            TeamFolderMember.objects.get_or_create(
                team_folder=self.city_folder, user=u, kind=TeamFolderMember.KIND_ASSIGNED
            )
            u.email = "%s@example.com" % u.username
            u.save(update_fields=["email"])
            Profile.objects.filter(user=u).update(last_seen_on=datetime.datetime.now(), timezone="UTC")
        Team.bump_folders_version(self.team.pk)

    def test_permissions_q9_and_validation_and_cover_notices(self):
        # Boundary checks: outsiders, non-teammate targets, and lapsed teams are refused.
        outsider = self.reader("outsider")
        outsider_refused = self.post(
            outsider,
            "time_off/save",
            team_id=self.team.pk,
            user_id=self.marta.pk,
            starts="2026-12-20",
            ends="2026-12-22",
        )
        self.assertEqual(outsider_refused["code"], -1)
        self.assertEqual(outsider_refused["reason"], "not_found")

        not_teammate = self.post(
            self.rosa,
            "time_off/save",
            team_id=self.team.pk,
            user_id=outsider.pk,
            starts="2026-12-20",
            ends="2026-12-22",
        )
        self.assertEqual(not_teammate["code"], -1)
        self.assertEqual(not_teammate["reason"], "not_teammate")

        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        lapsed = self.post(
            self.rosa,
            "time_off/save",
            team_id=self.team.pk,
            starts="2026-12-20",
            ends="2026-12-22",
        )
        self.assertEqual(lapsed["code"], -1)
        self.assertEqual(lapsed["reason"], "team_inactive")
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE, members_edit_folders=False)

        # Rosa can set her own Time off (and later marta's) even with legacy members_edit_folders=False.
        own_ok = self.post(
            self.rosa,
            "time_off/save",
            team_id=self.team.pk,
            starts="2026-12-20",
            ends="2026-12-22",
        )
        self.assertEqual(own_ok["code"], 1, own_ok)

        # Overlap rejected for rosa.
        overlap = self.post(
            self.rosa,
            "time_off/save",
            team_id=self.team.pk,
            starts="2026-12-21",
            ends="2026-12-25",
        )
        self.assertEqual(overlap["code"], -1)
        self.assertEqual(overlap["reason"], "time_off_overlap")

        # Cover who cannot see Competitors (rosa can't see Competitors) is rejected.
        bad_cover = self.post(
            self.marta,
            "time_off/save",
            team_id=self.team.pk,
            starts="2026-12-20",
            ends="2026-12-22",
            covers=json.dumps({str(self.competitors.pk): self.rosa.pk}),
        )
        self.assertEqual(bad_cover["code"], -1)
        self.assertEqual(bad_cover["reason"], "cover_cannot_see")

        # Cover who is also off on overlapping dates (rosa is off Dec 20..22) is rejected.
        also_off = self.post(
            self.marta,
            "time_off/save",
            team_id=self.team.pk,
            starts="2026-12-21",
            ends="2026-12-23",
            covers=json.dumps({str(self.city_folder.pk): self.rosa.pk}),
        )
        self.assertEqual(also_off["code"], -1)
        self.assertEqual(also_off["reason"], "cover_also_off")

        # Flat-team principle: rosa CAN set and end Time off for marta with tomas covering City Hall even
        # when legacy members_edit_folders=False.
        with patch("apps.team.notices.queue_schedule_notice") as queued:
            today_str = datetime.datetime.utcnow().date().isoformat()
            ok_other = self.post(
                self.rosa,
                "time_off/save",
                team_id=self.team.pk,
                user_id=self.marta.pk,
                starts=today_str,
                covers=json.dumps({str(self.city_folder.pk): self.tomas.pk}),
            )
        self.assertEqual(ok_other["code"], 1, ok_other)
        self.assertTrue(ok_other["time_off"]["active"])
        self.assertEqual(queued.call_count, 1)
        self.assertEqual(queued.call_args[1]["kind"], notices.KIND_COVER_STARTED)
        self.assertEqual(queued.call_args[1]["recipient_id"], self.tomas.pk)

        # Coverage shows tomas in effective_assignees for City Hall while marta is off.
        cov = self.coverage(self.owner)
        city_cov = next(f for f in cov["folders"] if f["id"] == self.city_folder.pk)
        self.assertIn(self.tomas.pk, city_cov["effective_assignees"])
        self.assertNotIn(self.marta.pk, city_cov["effective_assignees"])

        # Ending marta's Time off notifies tomas (cover_ended).
        with patch("apps.team.notices.queue_schedule_notice") as ended_q:
            end_resp = self.post(
                self.rosa,
                "time_off/end",
                team_id=self.team.pk,
                time_off_id=ok_other["time_off"]["id"],
            )
        self.assertEqual(end_resp["code"], 1, end_resp)
        self.assertEqual(ended_q.call_count, 1)
        self.assertEqual(ended_q.call_args[1]["kind"], notices.KIND_COVER_ENDED)
        self.assertEqual(ended_q.call_args[1]["recipient_id"], self.tomas.pk)

    def test_editing_active_time_off_to_future_date_ends_active_state_and_notifies_covers(self):
        # test_team_time_off.py: moving an already-active Time off to a future start date must clear
        # started_date, log time_off_ended, queue cover_ended notices, and reload readers' lists.
        today = datetime.datetime.utcnow().date()
        future_start = (today + datetime.timedelta(days=7)).isoformat()
        future_end = (today + datetime.timedelta(days=10)).isoformat()

        with patch("apps.team.notices.queue_schedule_notice") as q_start:
            created = self.post(
                self.marta,
                "time_off/save",
                team_id=self.team.pk,
                starts=today.isoformat(),
                covers=json.dumps({str(self.city_folder.pk): self.tomas.pk}),
            )
        self.assertEqual(created["code"], 1, created)
        self.assertTrue(created["time_off"]["active"])
        self.assertEqual(q_start.call_count, 1)
        self.assertTrue(time_off.is_user_on_time_off(self.team.pk, self.marta.pk))
        tid = created["time_off"]["id"]

        with patch("apps.team.notices.queue_schedule_notice") as q_end, patch(
            "apps.team.time_off.reload_on_commit"
        ) as reload_mock:
            moved = self.post(
                self.marta,
                "time_off/save",
                team_id=self.team.pk,
                time_off_id=tid,
                starts=future_start,
                ends=future_end,
                covers=json.dumps({str(self.city_folder.pk): self.tomas.pk}),
            )
        self.assertEqual(moved["code"], 1, moved)
        self.assertFalse(moved["time_off"]["active"])
        self.assertEqual(moved["time_off"]["starts"], future_start)
        row = TeamTimeOff.objects.get(pk=tid)
        self.assertIsNone(row.started_date)
        self.assertIsNone(row.ended_date)
        self.assertFalse(time_off.is_user_on_time_off(self.team.pk, self.marta.pk))
        self.assertTrue(TeamActivity.objects.filter(team=self.team, action="time_off_ended").exists())
        self.assertEqual(reload_mock.call_count, 1)
        self.assertEqual(q_end.call_count, 1)
        self.assertEqual(q_end.call_args[1]["kind"], notices.KIND_COVER_ENDED)
        self.assertEqual(q_end.call_args[1]["recipient_id"], self.tomas.pk)

        # Coverage restores marta as effective assignee and notices are no longer paused.
        cov = self.coverage(self.owner)
        city_cov = next(f for f in cov["folders"] if f["id"] == self.city_folder.pk)
        self.assertIn(self.marta.pk, city_cov["effective_assignees"])
        self.assertNotIn(self.tomas.pk, city_cov["effective_assignees"])
        story = self.story(self.city, "Back from rescheduled time off")
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.marta.pk,
            actor_id=self.owner.pk,
            kind=notices.KIND_ASSIGNED,
            story_hash=story.story_hash,
            story_feed_id=self.city.pk,
        )
        self.assertTrue(res["live"])

    def test_q8_time_off_pauses_required_rules_and_all_team_notices(self):
        # Required EVERYONE rule on City Hall.
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        rule_id, err = save_rule(
            owner_seat,
            self.city_folder.pk,
            None,
            {
                "trigger": TeamNotificationRule.TRIGGER_EVERY,
                "audience": TeamNotificationRule.AUDIENCE_EVERYONE,
                "email": True,
                "required": True,
                "frequency": TeamNotificationRule.FREQUENCY_IMMEDIATELY,
            },
        )
        self.assertIsNone(err)
        sync_notification_markers(self.team.pk)

        # Put marta on Time off starting today.
        today_str = datetime.datetime.utcnow().date().isoformat()
        with patch("apps.team.notices.queue_schedule_notice"):
            self.post(self.marta, "time_off/save", team_id=self.team.pk, starts=today_str)

        # Checkup shows TIME_OFF for marta even though rule is required!
        checkup = team_checkup(Team.objects.get(pk=self.team.pk), owner_seat)
        cells = {row["username"]: row["cells"][str(rule_id)]["cell"] for row in checkup["people"]}
        self.assertEqual(cells["marta"], TIME_OFF)
        self.assertEqual(cells["owner"], REACHED)

        # Sending a story skips marta even on the required rule!
        marker = MUserFeedNotification.objects(user_id=-self.team.pk, feed_id=self.city.pk).first()
        story = self.story(self.city, "Required alert story")
        formatted = [
            {
                "story_hash": story.story_hash,
                "story_feed_id": self.city.pk,
                "story_title": story.story_title,
                "story_content": "Body",
                "story_permalink": "https://example.com/req",
                "story_authors": "",
                "story_tags": [],
                "story_date": datetime.datetime.now() + datetime.timedelta(minutes=1),
            }
        ]
        mail.outbox = []
        notify_send.send_team_rules(self.city, formatted, [marker])
        sent_to = [msg.to[0] for msg in mail.outbox]
        self.assertFalse(any("marta@" in addr for addr in sent_to), sent_to)
        self.assertTrue(any("owner@" in addr for addr in sent_to), sent_to)

        # Q8: team notices (mention / schedule) are also paused for marta while on Time off!
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.marta.pk,
            actor_id=self.owner.pk,
            kind=notices.KIND_ASSIGNED,
            story_hash=story.story_hash,
            story_feed_id=self.city.pk,
        )
        self.assertEqual(res, {"live": False, "phone": False, "browser": False, "email": False})

    def test_beat_sweep_activates_expires_time_off_in_local_tz_and_announces_rotation_turn(self):
        # Set marta's timezone to America/Los_Angeles (UTC-8 in Dec).
        Profile.objects.filter(user=self.marta).update(timezone="America/Los_Angeles")
        # Planned Time off: Dec 20..Dec 21 in LA time.
        at_dec19 = _unix(2026, 12, 19, 12, 0, "UTC")
        with patch.object(time_off, "now_unix", return_value=at_dec19), patch.object(
            schedules, "now_unix", return_value=at_dec19
        ):
            resp = self.post(
                self.marta,
                "time_off/save",
                team_id=self.team.pk,
                starts="2026-12-20",
                ends="2026-12-21",
                covers=json.dumps({str(self.city_folder.pk): self.tomas.pk}),
            )
            self.assertEqual(resp["code"], 1)
            self.assertFalse(resp["time_off"]["active"])

            # Also create a daily rotation on City Hall starting Dec 19 09:00 UTC.
            self.post(
                self.owner,
                "schedules/save",
                team_id=self.team.pk,
                folder_id=self.city_folder.pk,
                kind="rotation",
                timezone="UTC",
                turn_days=1,
                turn_minute=9 * 60,
                turn_anchor="2026-12-19",
                turn_order=json.dumps([self.owner.pk, self.rosa.pk]),
                per_turn=1,
            )

        def sweep(at_ts):
            queued = len(connection.run_on_commit)
            res = time_off.run_team_schedules(at=at_ts)
            callbacks = connection.run_on_commit[queued:]
            del connection.run_on_commit[queued:]
            for _, callback in callbacks:
                callback()
            return res

        # At 2026-12-20 07:00 UTC = 2026-12-19 23:00 LA -> NOT yet Dec 20 for marta!
        with patch("apps.team.notices.queue_schedule_notice") as q:
            counts = sweep(_unix(2026, 12, 20, 7, 0, "UTC"))
        self.assertEqual(counts["started"], 0)
        self.assertEqual(counts["turns"], 0)
        self.assertEqual(q.call_count, 0)

        # At 2026-12-20 09:05 UTC = 2026-12-20 01:05 LA -> marta's Time off starts AND rotation turns to rosa!
        with patch("apps.team.notices.queue_schedule_notice") as q:
            counts = sweep(_unix(2026, 12, 20, 9, 5, "UTC"))
        self.assertEqual(counts["started"], 1)
        self.assertEqual(counts["turns"], 1)
        kinds = {call[1]["kind"] for call in q.call_args_list}
        self.assertEqual(kinds, {notices.KIND_COVER_STARTED, notices.KIND_YOUR_TURN})

        # Running again 5 minutes later does NOT double-announce!
        with patch("apps.team.notices.queue_schedule_notice") as q2:
            counts2 = sweep(_unix(2026, 12, 20, 9, 10, "UTC"))
        self.assertEqual(counts2, {"started": 0, "ended": 0, "turns": 0})
        self.assertEqual(q2.call_count, 0)

        # At 2026-12-22 08:05 UTC = 2026-12-22 00:05 LA -> marta's Time off (ended Dec 21) expires!
        with patch("apps.team.notices.queue_schedule_notice") as q3:
            counts3 = sweep(_unix(2026, 12, 22, 8, 5, "UTC"))
        self.assertEqual(counts3["ended"], 1)
        self.assertTrue(any(call[1]["kind"] == notices.KIND_COVER_ENDED for call in q3.call_args_list))

    def test_q14_separate_schedule_notice_choices_all_on_by_default(self):
        # Defaults: all ON for both mentions and schedules.
        get_resp = self.get(self.owner, "notices/choices")
        self.assertEqual(get_resp["code"], 1)
        self.assertEqual(get_resp["choices"], {"phone": True, "browser": True, "email": True})
        self.assertEqual(get_resp["schedule_choices"], {"phone": True, "browser": True, "email": True})

        # Turning off schedule email does NOT turn off mention/assignment email.
        set_resp = self.post(self.owner, "notices/schedule_choices", email="0")
        self.assertEqual(set_resp["code"], 1)
        self.assertEqual(set_resp["schedule_choices"], {"phone": True, "browser": True, "email": False})
        self.assertEqual(notices.choices_for(self.team.pk, self.owner.pk)["email"], True)

        # Schedule notice respects schedule_choices (email=False -> no email sent, live=True).
        mail.outbox = []
        res = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.owner.pk,
            actor_id=None,
            kind=notices.KIND_YOUR_TURN,
            folder_id=self.city_folder.pk,
            extra={"folder_title": "City Hall"},
        )
        self.assertTrue(res["live"])
        self.assertFalse(res["email"])
        self.assertEqual(len(mail.outbox), 0)

        # Re-enabling schedule email sends the email.
        self.post(self.owner, "notices/schedule_choices", email="1")
        res2 = notices.send_team_notice(
            team_id=self.team.pk,
            recipient_id=self.owner.pk,
            actor_id=None,
            kind=notices.KIND_YOUR_TURN,
            folder_id=self.city_folder.pk,
            extra={"folder_title": "City Hall"},
        )
        self.assertTrue(res2["email"])
        self.assertEqual(len(mail.outbox), 1)
