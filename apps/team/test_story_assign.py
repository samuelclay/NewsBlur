"""Assigning a story with a due date and handing one from the share menu (apps/team/story_state.py,
apps/team/story_views.py): anyone on the team may assign or hand a story of a team site they see (Q1) or of one of
their own private sites (Q10), never bypassing a hidden team folder's visibility or exposing other stories of a
private site. Replaces any prior assignment, sends a team notice to the assignee, marks done / reopens / unassigns,
and clears on teammate departure."""

import json as stdlib_json

import redis
from django.conf import settings
from django.core import mail
from django.test import TestCase

from apps.reader.models import UserSubscription
from apps.team.story_state import MTeamStory
from apps.team.test_story_state import StoryStateMixin

ASSIGN_IDS = (("auth_user", 981000), ("feeds", 994031000), ("team_team", 981400))


class Test_StoryAssignAndHand(StoryStateMixin, TestCase):
    first_ids = ASSIGN_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            user.email = "%s@harbor.test" % user.username
            user.save(update_fields=["email"])
        mail.outbox.clear()

    def _cleanup(self):
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        keys = list(rsh.scan_iter("team_notice_sent:*"))
        if keys:
            rsh.delete(*keys)

    def said(self, answer):
        return {
            key: value for key, value in answer.items() if key not in ("result", "authenticated", "user_id")
        }

    def assign(self, user, story, target, **data):
        return self.said(
            self.post(user, "stories/assign", story_hash=story.story_hash, user_id=target.pk, **data)
        )

    def unassign(self, user, story):
        return self.said(self.post(user, "stories/unassign", story_hash=story.story_hash))

    def mark_done(self, user, story, **data):
        return self.said(self.post(user, "stories/assignment_done", story_hash=story.story_hash, **data))

    def assigned_list(self, user, **data):
        return self.said(self.get(user, "stories/assigned", **data))

    def live_notices(self):
        heard = {}
        for channel, msg in self.messages:
            if msg.startswith("team:notice:"):
                heard.setdefault(channel, []).append(stdlib_json.loads(msg[len("team:notice:") :]))
        return heard

    def test_member_assigns_hands_replaces_completes_and_unassigns_team_story(self):
        # Bad due date and too-long note are refused.
        bad_due = self.assign(self.rosa, self.fair, self.tomas, due="tomorrow")
        self.assertEqual(bad_due["code"], -1)
        self.assertEqual(bad_due["reason"], "bad_due")

        long_note = self.assign(self.rosa, self.fair, self.tomas, note="x" * 501)
        self.assertEqual(long_note["code"], -1)
        self.assertEqual(long_note["reason"], "note_too_long")

        # Cannot assign a story to someone who doesn't see its folder (rosa doesn't see Competitors / scoop).
        unseen_target = self.assign(self.marta, self.scoop, self.rosa)
        self.assertEqual(unseen_target["code"], -1)
        self.assertEqual(unseen_target["reason"], "not_viewer")

        # Cannot assign to someone outside the team.
        outsider = self.assign(self.rosa, self.fair, self.solo)
        self.assertEqual(outsider["code"], -1)
        self.assertEqual(outsider["reason"], "not_viewer")

        # Member assigns fair to tomas with due date and note -> tomas receives a team notice.
        self.messages.clear()
        mail.outbox.clear()
        assigned = self.assign(
            self.rosa,
            self.fair,
            self.tomas,
            due="2026-12-20",
            note="Please verify the harbor numbers.",
        )
        self.assertEqual(assigned["code"], 1)
        ts = assigned["team_story"]
        self.assertEqual(ts["assignee"], self.tomas.pk)
        self.assertEqual(ts["assigned_by"], self.rosa.pk)
        self.assertEqual(ts["due"], "2026-12-20")
        self.assertEqual(ts["note"], "Please verify the harbor numbers.")
        self.assertFalse(ts["handed"])
        self.assertEqual(list(self.live_notices().keys()), [self.tomas.username])
        self.assertEqual(self.live_notices()[self.tomas.username][0]["kind"], "assigned")
        self.assertEqual(len(mail.outbox), 1)

        # Tomas sees it in GET /team/stories/assigned.
        listed = self.assigned_list(self.tomas)
        self.assertEqual(listed["code"], 1)
        self.assertEqual([s["story_hash"] for s in listed["stories"]], [self.fair.story_hash])
        self.assertEqual(listed["total_count"], 1)

        # Marking it done hides it from open assigned list unless include_done=1.
        done = self.mark_done(self.tomas, self.fair)
        self.assertEqual(done["code"], 1)
        self.assertIn("assign_done_at", done["team_story"])
        self.assertEqual(self.assigned_list(self.tomas)["stories"], [])
        self.assertEqual(
            [s["story_hash"] for s in self.assigned_list(self.tomas, include_done=1)["stories"]],
            [self.fair.story_hash],
        )

        # Handing the same story to marta replaces tomas cleanly (clears done_at and due) and leaves one assignee.
        self.messages.clear()
        handed = self.assign(self.rosa, self.fair, self.marta, handed=1, note="FYI from share menu")
        self.assertEqual(handed["code"], 1)
        ts2 = handed["team_story"]
        self.assertEqual(ts2["assignee"], self.marta.pk)
        self.assertTrue(ts2["handed"])
        self.assertNotIn("due", ts2)
        self.assertNotIn("assign_done_at", ts2)
        self.assertEqual(self.live_notices()[self.marta.username][0]["kind"], "handed")
        self.assertEqual(self.assigned_list(self.tomas, include_done=1)["stories"], [])
        self.assertEqual(
            [s["story_hash"] for s in self.assigned_list(self.marta)["stories"]], [self.fair.story_hash]
        )

        # Unassigning clears it; unassigning again returns not_assigned.
        cleared = self.unassign(self.marta, self.fair)
        self.assertEqual(cleared, {"code": 1, "team_story": {}})
        again = self.unassign(self.marta, self.fair)
        self.assertEqual(again["code"], -1)
        self.assertEqual(again["reason"], "not_assigned")
        done_missing = self.mark_done(self.marta, self.fair)
        self.assertEqual(done_missing["code"], -1)
        self.assertEqual(done_missing["reason"], "not_assigned")

    def test_private_site_story_can_be_sent_to_teammate_without_exposing_other_stories_or_hidden_folders(
        self,
    ):
        # Rosa subscribes to a personal private site (not in any team folder) with two stories.
        private_feed = self.site("rosa-private-blog")
        UserSubscription.objects.create(user=self.rosa, feed=private_feed, active=True)
        sent_story = self.story(private_feed, "Private scoop to share", days_ago=1)
        secret_story = self.story(private_feed, "Private draft not shared", days_ago=1)

        # Rosa sends sent_story to tomas from the share menu.
        self.messages.clear()
        mail.outbox.clear()
        res = self.assign(self.rosa, sent_story, self.tomas, handed=1, note="Thought you should see this")
        self.assertEqual(res["code"], 1, res)
        self.assertEqual(res["team_story"]["assignee"], self.tomas.pk)
        self.assertTrue(res["team_story"]["private_story"])
        self.assertEqual(list(self.live_notices().keys()), [self.tomas.username])
        self.assertEqual(len(mail.outbox), 1)

        # Tomas sees sent_story in GET /team/stories/assigned with its canonical feed metadata and in GET /team/notices.
        assigned = self.assigned_list(self.tomas)
        self.assertEqual([s["story_hash"] for s in assigned["stories"]], [sent_story.story_hash])
        self.assertIn(str(private_feed.pk), assigned["feeds"])
        self.assertTrue(assigned["stories"][0]["team_story"]["private_story"])

        notice_list = self.said(self.get(self.tomas, "notices"))
        self.assertEqual([n["story_hash"] for n in notice_list["notices"]], [sent_story.story_hash])

        # Tomas can mark the private story done, and CANNOT send or interact with rosa's OTHER private story.
        done = self.mark_done(self.tomas, sent_story)
        self.assertEqual(done["code"], 1)
        other = self.assign(self.tomas, secret_story, self.marta)
        self.assertEqual(other["code"], -1)
        self.assertEqual(other["reason"], "not_found")

        # Even if rosa holds an old personal subscription to a hidden team site (self.rival in Competitors),
        # she STILL cannot bypass folder visibility via Q10.
        UserSubscription.objects.get_or_create(user=self.rosa, feed=self.rival, defaults={"active": True})
        hidden = self.assign(self.rosa, self.scoop, self.tomas, handed=1)
        self.assertEqual(hidden["code"], -1)
        self.assertEqual(hidden["reason"], "not_found")

        # Solo user always gets not_found.
        self.assertEqual(self.assign(self.solo, self.fair, self.tomas)["reason"], "not_found")
        self.assertEqual(self.assigned_list(self.solo)["reason"], "not_found")

    def test_leaving_teammate_has_assignments_cleared(self):
        self.assign(self.rosa, self.fair, self.tomas, due="2026-12-22")
        self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
        doc = MTeamStory.objects.get(team_id=self.team.pk, story_hash=self.fair.story_hash)
        self.assertIsNone(doc.assignee_id)
