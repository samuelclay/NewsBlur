"""Coverage and schedules server tests — S1, S2, S4: timetables, dated override shifts (Q2), overnight wrap,
DST transitions, gap fallback (Q3), folder inheritance, rotations, early "Hand it on" override, assignee pruning,
reorganize carry/undo, and AUDIENCE_ON_DUTY notification rules & checkup."""

import datetime
import json
from unittest.mock import patch

import pytz
from django.core import mail
from django.test import TestCase

from apps.notifications.models import MUserFeedNotification
from apps.profile.models import Profile
from apps.team import notices, notify_send, schedules
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamNotificationRule,
    TeamSchedule,
    TeamShift,
)
from apps.team.notify_checkup import NOT_SCHEDULED, REACHED, team_checkup
from apps.team.notify_edits import save_rule
from apps.team.notify_estimate import rule_estimate
from apps.team.notify_feedlist import feed_notifications
from apps.team.notify_rules import sync_notification_markers
from apps.team.test_coverage import CoverageMixin


def _unix(year, month, day, hour=0, minute=0, tz_name="UTC"):
    tz = pytz.timezone(tz_name)
    return int(tz.localize(datetime.datetime(year, month, day, hour, minute)).timestamp())


class Test_TeamSchedules(CoverageMixin, TestCase):
    def setUp(self):
        super().setUp()
        # Reset shared Redis daily email counts for these fixed test user IDs so repeated runs stay isolated.
        import redis
        from django.conf import settings

        from apps.notifications.models import emails_sent_key

        r_stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        r_stats.hdel(emails_sent_key(), self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk)
        # Assign owner, marta, and rosa to City Hall so they can be scheduled on it.
        self.city_folder = TeamFolder.objects.get(team=self.team, title="City Hall")
        for u in (self.owner, self.marta, self.rosa):
            TeamFolderMember.objects.get_or_create(
                team_folder=self.city_folder, user=u, kind=TeamFolderMember.KIND_ASSIGNED
            )
        Team.bump_folders_version(self.team.pk)

    def test_timetable_overnight_wrap_dated_override_and_gap_fallback(self):
        # Mon (bit 0) 22:00..06:00 wraps into Tue 00:00..06:00; Tue (bit 1) 09:00..17:00 is marta.
        # Dated override on Tue 2026-12-22 puts rosa on 09:00..17:00 instead of marta (Q2).
        shifts = [
            {"user_id": self.owner.pk, "days": 1 << 0, "start_minute": 22 * 60, "end_minute": 6 * 60},
            {"user_id": self.marta.pk, "days": 1 << 1, "start_minute": 9 * 60, "end_minute": 17 * 60},
            {
                "user_id": self.rosa.pk,
                "date": "2026-12-22",
                "start_minute": 9 * 60,
                "end_minute": 17 * 60,
            },
        ]
        resp = self.post(
            self.owner,
            "schedules/save",
            team_id=self.team.pk,
            folder_id=self.city_folder.pk,
            kind="timetable",
            timezone="UTC",
            shifts=json.dumps(shifts),
        )
        self.assertEqual(resp["code"], 1, resp)
        plan = resp["schedule"]
        assignees = [self.owner.pk, self.marta.pk, self.rosa.pk]

        # Mon 2026-12-21 23:00 -> owner on overnight shift.
        d = schedules.evaluate_duty(plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 21, 23, 0))
        self.assertEqual(d["scheduled"], [self.owner.pk])
        self.assertFalse(d["fallback"])

        # Tue 2026-12-22 02:30 -> still owner from Monday's overnight wrap.
        d = schedules.evaluate_duty(plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 22, 2, 30))
        self.assertEqual(d["scheduled"], [self.owner.pk])
        self.assertEqual(d["next_change"], _unix(2026, 12, 22, 6, 0))

        # Tue 2026-12-22 07:00 -> uncovered gap -> scheduled empty, Q3 fallback to all assignees!
        d = schedules.evaluate_duty(plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 22, 7, 0))
        self.assertEqual(d["scheduled"], [])
        self.assertTrue(d["fallback"])
        self.assertEqual(set(d["on_duty"]), set(assignees))
        self.assertEqual(d["next_change"], _unix(2026, 12, 22, 9, 0))
        self.assertEqual(d["next_on_duty"], [self.rosa.pk])

        # Tue 2026-12-22 10:00 -> Q2 dated override replaces marta's weekly shift with rosa!
        d = schedules.evaluate_duty(plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 22, 10, 0))
        self.assertEqual(d["scheduled"], [self.rosa.pk])
        self.assertEqual(d["on_duty"], [self.rosa.pk])

        # Next Tuesday 2026-12-29 10:00 -> back to weekly shift (marta).
        d = schedules.evaluate_duty(plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 29, 10, 0))
        self.assertEqual(d["scheduled"], [self.marta.pk])

        # Weekly gap hours ignores dated override: 168 - (8h Mon + 8h Tue) = 152.0h.
        self.assertEqual(schedules.weekly_gaps_hours(plan, assignees), 152.0)

    def test_dst_transitions_and_half_hour_timezone(self):
        # US spring forward: 2026-03-08 02:00 America/New_York skips to 03:00.
        # Shift 09:00..17:00 every day in America/New_York.
        plan = {
            "kind": TeamSchedule.KIND_TIMETABLE,
            "timezone": "America/New_York",
            "shifts": [
                {
                    "user_id": self.owner.pk,
                    "days": 127,
                    "date": None,
                    "start_minute": 9 * 60,
                    "end_minute": 17 * 60,
                }
            ],
        }
        # Before spring forward (EST = UTC-5): 2026-03-07 14:00 UTC is 09:00 EST.
        d = schedules.evaluate_duty(
            plan, self.city_folder.pk, [self.owner.pk], at=_unix(2026, 3, 7, 14, 0, "UTC")
        )
        self.assertEqual(d["scheduled"], [self.owner.pk])
        # After spring forward (EDT = UTC-4): 2026-03-08 13:00 UTC is 09:00 EDT (not 10:00).
        d = schedules.evaluate_duty(
            plan, self.city_folder.pk, [self.owner.pk], at=_unix(2026, 3, 8, 13, 0, "UTC")
        )
        self.assertEqual(d["scheduled"], [self.owner.pk])
        # Fall back day 2026-11-01 (ambiguous 01:30): overnight shift ending 01:30 must localize cleanly.
        overnight = {
            "kind": TeamSchedule.KIND_TIMETABLE,
            "timezone": "America/New_York",
            "shifts": [
                {
                    "user_id": self.owner.pk,
                    "days": 127,
                    "date": None,
                    "start_minute": 22 * 60,
                    "end_minute": 90,
                }
            ],
        }
        d_fall = schedules.evaluate_duty(
            overnight, self.city_folder.pk, [self.owner.pk], at=_unix(2026, 11, 1, 4, 0, "UTC")
        )
        self.assertIsNotNone(d_fall["next_change"])
        # Non-existent spring forward boundary 02:30 must localize cleanly too.
        spring_shift = {
            "kind": TeamSchedule.KIND_TIMETABLE,
            "timezone": "America/New_York",
            "shifts": [
                {"user_id": self.owner.pk, "days": 127, "date": None, "start_minute": 150, "end_minute": 480}
            ],
        }
        d_spring = schedules.evaluate_duty(
            spring_shift, self.city_folder.pk, [self.owner.pk], at=_unix(2026, 3, 8, 5, 0, "UTC")
        )
        self.assertIsNotNone(d_spring["next_change"])

        # Half-hour timezone Asia/Kolkata (+05:30): 09:00 IST is 03:30 UTC.
        ist = {
            "kind": TeamSchedule.KIND_TIMETABLE,
            "timezone": "Asia/Kolkata",
            "shifts": [
                {
                    "user_id": self.owner.pk,
                    "days": 127,
                    "date": None,
                    "start_minute": 9 * 60,
                    "end_minute": 17 * 60,
                }
            ],
        }
        self.assertEqual(
            schedules.evaluate_duty(
                ist, self.city_folder.pk, [self.owner.pk], at=_unix(2026, 6, 1, 3, 29, "UTC")
            )["scheduled"],
            [],
        )
        self.assertEqual(
            schedules.evaluate_duty(
                ist, self.city_folder.pk, [self.owner.pk], at=_unix(2026, 6, 1, 3, 30, "UTC")
            )["scheduled"],
            [self.owner.pk],
        )

    def test_rotation_hand_it_on_override_preserves_regular_boundary(self):
        # Weekly rotation starting Mon 2026-12-14 09:00 UTC: owner -> marta -> rosa.
        anchor_ts = _unix(2026, 12, 15, 12, 0, "UTC")  # Tue of turn 0 (owner's turn)
        with patch.object(schedules, "now_unix", return_value=anchor_ts):
            resp = self.post(
                self.owner,
                "schedules/save",
                team_id=self.team.pk,
                folder_id=self.city_folder.pk,
                kind="rotation",
                timezone="UTC",
                turn_days=7,
                turn_minute=9 * 60,
                turn_anchor="2026-12-14",
                turn_order=json.dumps([self.owner.pk, self.marta.pk, self.rosa.pk]),
                per_turn=1,
            )
            self.assertEqual(resp["code"], 1, resp)

            # On Tue Dec 15, owner is on duty until Mon Dec 21 09:00 UTC.
            d0 = schedules.evaluate_duty(
                resp["schedule"],
                self.city_folder.pk,
                [self.owner.pk, self.marta.pk, self.rosa.pk],
                at=anchor_ts,
            )
            self.assertEqual(d0["scheduled"], [self.owner.pk])
            regular_boundary = _unix(2026, 12, 21, 9, 0, "UTC")
            self.assertEqual(d0["next_change"], regular_boundary)

            # Hand it on early to rosa (prototype override: one-off until Mon Dec 21 09:00 UTC!).
            with patch("apps.team.notices.queue_schedule_notice") as queued:
                turn_resp = self.post(
                    self.owner,
                    "schedules/turn",
                    team_id=self.team.pk,
                    folder_id=self.city_folder.pk,
                    to_user_id=self.rosa.pk,
                )
            self.assertEqual(turn_resp["code"], 1, turn_resp)
            self.assertEqual(queued.call_count, 1)
            self.assertEqual(queued.call_args[1]["recipient_id"], self.rosa.pk)
            self.assertEqual(queued.call_args[1]["kind"], notices.KIND_YOUR_TURN)

        plan = turn_resp["schedule"]
        assignees = [self.owner.pk, self.marta.pk, self.rosa.pk]
        # Before Mon Dec 21 09:00: rosa is on duty via override, ending at regular_boundary.
        d_override = schedules.evaluate_duty(
            plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 18, 12, 0)
        )
        self.assertEqual(d_override["scheduled"], [self.rosa.pk])
        self.assertTrue(d_override["override"])
        self.assertEqual(d_override["next_change"], regular_boundary)

        # At Mon Dec 21 09:00: regular rotation resumes with marta (turn 1) — anchor never shifted!
        d_after = schedules.evaluate_duty(plan, self.city_folder.pk, assignees, at=_unix(2026, 12, 21, 9, 0))
        self.assertEqual(d_after["scheduled"], [self.marta.pk])
        self.assertFalse(d_after["override"])
        self.assertEqual(d_after["next_change"], _unix(2026, 12, 28, 9, 0))

    def test_inheritance_and_assignee_removal_pruning_and_permissions(self):
        # Assign owner + rosa to Port (parent of Labor); put timetable on Port.
        TeamFolderMember.objects.get_or_create(
            team_folder=self.port_folder, user=self.owner, kind=TeamFolderMember.KIND_ASSIGNED
        )
        Team.bump_folders_version(self.team.pk)
        shifts = [
            {"user_id": self.owner.pk, "days": 127, "start_minute": 0, "end_minute": 12 * 60},
            {"user_id": self.rosa.pk, "days": 127, "start_minute": 12 * 60, "end_minute": 24 * 60},
        ]
        # Reject non-assignee (marta is not assigned to Port).
        bad = self.post(
            self.owner,
            "schedules/save",
            team_id=self.team.pk,
            folder_id=self.port_folder.pk,
            kind="timetable",
            timezone="UTC",
            shifts=json.dumps([{"user_id": self.marta.pk, "days": 127, "start_minute": 0, "end_minute": 60}]),
        )
        self.assertEqual(bad["code"], -1)
        self.assertEqual(bad["reason"], "schedule_not_assigned")

        ok = self.post(
            self.owner,
            "schedules/save",
            team_id=self.team.pk,
            folder_id=self.port_folder.pk,
            kind="timetable",
            timezone="UTC",
            shifts=json.dumps(shifts),
        )
        self.assertEqual(ok["code"], 1, ok)

        # Labor inherits Port's schedule in Coverage and feed list.
        cov = self.coverage(self.owner)
        by_title = {f["title"]: f for f in cov["folders"]}
        self.assertEqual(by_title["Port"]["schedule_folder_id"], self.port_folder.pk)
        self.assertEqual(by_title["Labor"]["schedule_folder_id"], self.port_folder.pk)
        self.assertIsNone(by_title["Labor"]["schedule"])
        self.assertIsNotNone(by_title["Labor"]["on_duty"])

        # Removing rosa from Port assignees drops rosa's shifts automatically.
        unassign = self.post(
            self.owner,
            "folders/assignees",
            team_id=self.team.pk,
            folder_id=self.port_folder.pk,
            user_ids=[self.owner.pk],
        )
        self.assertEqual(unassign["code"], 1, unassign)
        remaining_users = list(
            TeamShift.objects.filter(schedule__team_folder=self.port_folder).values_list("user_id", flat=True)
        )
        self.assertEqual(remaining_users, [self.owner.pk])

        # Outsiders and lapsed teams are refused; flat-team members delete schedules even if legacy
        # members_edit_folders is False.
        outsider = self.reader("outsider")
        outsider_refused = self.post(
            outsider, "schedules/delete", team_id=self.team.pk, folder_id=self.port_folder.pk
        )
        self.assertEqual(outsider_refused["code"], -1)
        self.assertEqual(outsider_refused["reason"], "not_found")

        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        lapsed = self.post(self.rosa, "schedules/delete", team_id=self.team.pk, folder_id=self.port_folder.pk)
        self.assertEqual(lapsed["code"], -1)
        self.assertEqual(lapsed["reason"], "team_inactive")
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE, members_edit_folders=False)

        # Active teammate deletes schedule cleanly under the flat-team principle.
        deleted = self.post(
            self.rosa, "schedules/delete", team_id=self.team.pk, folder_id=self.port_folder.pk
        )
        self.assertEqual(deleted["code"], 1)
        self.assertFalse(TeamSchedule.objects.filter(team_folder=self.port_folder).exists())
        self.assertTrue(TeamActivity.objects.filter(team=self.team, action="schedule_removed").exists())

    def test_on_duty_notification_rule_routes_only_to_on_duty_and_falls_back_in_gap(self):
        # Owner on 08:00..16:00 UTC, marta on 16:00..22:00 UTC, gap 22:00..08:00 UTC.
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
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        rule_id, reason = save_rule(
            owner_seat,
            self.city_folder.pk,
            None,
            {
                "trigger": TeamNotificationRule.TRIGGER_EVERY,
                "audience": TeamNotificationRule.AUDIENCE_ON_DUTY,
                "email": True,
                "frequency": TeamNotificationRule.FREQUENCY_IMMEDIATELY,
            },
        )
        self.assertIsNone(reason)
        sync_notification_markers(self.team.pk)

        # Feed notifications shows on_duty: True for teammates in the pool.
        self.owner.refresh_from_db()
        fn = feed_notifications(self.owner)
        self.assertTrue(fn[self.city.pk]["team_notifications"][0]["on_duty"])

        # Estimate includes on_duty: True when audience=on_duty.
        est, est_err = rule_estimate(
            owner_seat,
            self.city_folder.pk,
            None,
            TeamNotificationRule.TRIGGER_EVERY,
            TeamNotificationRule.FREQUENCY_IMMEDIATELY,
            audience=TeamNotificationRule.AUDIENCE_ON_DUTY,
        )
        self.assertIsNone(est_err)
        self.assertTrue(est["on_duty"])

        # Prepare profiles with emails & recent last_seen_on so email delivery runs.
        now_dt = datetime.datetime.now()
        for u in (self.owner, self.marta, self.rosa):
            u.email = "%s@example.com" % u.username
            u.save(update_fields=["email"])
            Profile.objects.filter(user=u).update(last_seen_on=now_dt)

        marker = MUserFeedNotification.objects(user_id=-self.team.pk, feed_id=self.city.pk).first()
        self.assertIsNotNone(marker)

        # At 10:00 UTC -> ONLY owner is on duty.
        story1 = self.story(self.city, "Morning dispatch")
        formatted1 = [
            {
                "story_hash": story1.story_hash,
                "story_feed_id": self.city.pk,
                "story_title": story1.story_title,
                "story_content": "Body",
                "story_permalink": "https://example.com/1",
                "story_authors": "",
                "story_tags": [],
                "story_date": now_dt + datetime.timedelta(minutes=1),
            }
        ]
        mail.outbox = []
        with patch.object(schedules, "now_unix", return_value=_unix(2026, 12, 15, 10, 0)):
            notify_send.send_team_rules(self.city, formatted1, [marker])
            checkup = team_checkup(Team.objects.get(pk=self.team.pk), owner_seat)
        sent_to = [msg.to[0] for msg in mail.outbox]
        self.assertEqual(len(sent_to), 1)
        self.assertIn("owner@example.com", sent_to[0])

        # Checkup at 10:00 UTC: owner=reached, marta=not_scheduled, rosa=not_scheduled.
        cells = {row["username"]: row["cells"][str(rule_id)]["cell"] for row in checkup["people"]}
        self.assertEqual(cells["owner"], REACHED)
        self.assertEqual(cells["marta"], NOT_SCHEDULED)
        self.assertEqual(cells["rosa"], NOT_SCHEDULED)

        # At 03:00 UTC (gap) -> Q3 fallback sends to all 3 assignees!
        story2 = self.story(self.city, "Overnight breaking")
        formatted2 = [
            {
                "story_hash": story2.story_hash,
                "story_feed_id": self.city.pk,
                "story_title": story2.story_title,
                "story_content": "Body",
                "story_permalink": "https://example.com/2",
                "story_authors": "",
                "story_tags": [],
                "story_date": now_dt + datetime.timedelta(minutes=2),
            }
        ]
        marker.reload()
        mail.outbox = []
        with patch.object(schedules, "now_unix", return_value=_unix(2026, 12, 15, 3, 0)):
            notify_send.send_team_rules(self.city, formatted2, [marker])
        sent_emails = {msg.to[0] for msg in mail.outbox}
        self.assertEqual(len(sent_emails), 3)

    def test_on_duty_plan_evaluates_duty_once_across_multiple_stories_and_skips_next_change(self):
        # test_team_schedules.py: TeamNotificationPlan caches on-duty recipients across all stories
        # in one fetch and passes include_next=False so timetable sending skips the 15-day next_change scan.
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
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        _, reason = save_rule(
            owner_seat,
            self.city_folder.pk,
            None,
            {
                "trigger": TeamNotificationRule.TRIGGER_EVERY,
                "audience": TeamNotificationRule.AUDIENCE_ON_DUTY,
                "email": True,
                "frequency": TeamNotificationRule.FREQUENCY_IMMEDIATELY,
            },
        )
        self.assertIsNone(reason)
        sync_notification_markers(self.team.pk)

        now_dt = datetime.datetime.now()
        for u in (self.owner, self.marta, self.rosa):
            u.email = "%s@example.com" % u.username
            u.save(update_fields=["email"])
            Profile.objects.filter(user=u).update(last_seen_on=now_dt)

        marker = MUserFeedNotification.objects(user_id=-self.team.pk, feed_id=self.city.pk).first()
        stories_batch = []
        for idx in range(3):
            st = self.story(self.city, "Batch story %d" % idx)
            stories_batch.append(
                {
                    "story_hash": st.story_hash,
                    "story_feed_id": self.city.pk,
                    "story_title": st.story_title,
                    "story_content": "Body %d" % idx,
                    "story_permalink": "https://example.com/batch-%d" % idx,
                    "story_authors": "",
                    "story_tags": [],
                    "story_date": now_dt + datetime.timedelta(minutes=idx + 1),
                }
            )

        mail.outbox = []
        with patch.object(schedules, "now_unix", return_value=_unix(2026, 12, 15, 10, 0)), patch.object(
            schedules, "evaluate_duty", wraps=schedules.evaluate_duty
        ) as eval_spy, patch.object(
            schedules, "_timetable_next_change", wraps=schedules._timetable_next_change
        ) as next_change_spy:
            notify_send.send_team_rules(self.city, stories_batch, [marker])

        self.assertEqual(eval_spy.call_count, 1)
        self.assertEqual(next_change_spy.call_count, 0)
        self.assertEqual(len(mail.outbox), 3)
        self.assertTrue(all("owner@example.com" in msg.to[0] for msg in mail.outbox))
