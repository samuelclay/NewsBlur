"""While you were out (apps/team/while_away.py, apps/profile/middleware.py, apps/team/tasks.py TeamOwnerSeen,
apps/team/reads.py hourly read counters, apps/team/story_views.py):
- Returning after >= per-person away_hours (default 8h, configurable per Q13) records TeamMember.away_since (for both
  teammates and the owner) and broadcasts team:away:<unix>. Shorter gaps or threshold=0 do nothing.
- GET /team/while_away returns all six groups (must_read, assigned, mentions, activity, saved, reads) strictly
  filtered to visible sites, never including hidden folders or reading in personal-mode folders.
- Re-sending already-read stories does NOT double-count hourly TRH read counters.
- Dismiss clears away_since and broadcasts team:away:none to other open clients.
- Accounts on no team get not_found and pay zero extra cost."""

import datetime

import redis
from django.conf import settings
from django.test import TestCase

from apps.profile.models import Profile
from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.team.models import TeamFolder, TeamMember
from apps.team.story_comments import MTeamComment
from apps.team.tasks import TeamOwnerSeen
from apps.team.test_story_state import StoryStateMixin

AWAY_IDS = (("auth_user", 985000), ("feeds", 994035000), ("team_team", 985400))


class Test_WhileYouWereOut(StoryStateMixin, TestCase):
    first_ids = AWAY_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup_away)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))

    def _cleanup_away(self):
        MTeamComment.objects(team_id__in=sorted(self.story_state_teams)).delete()
        user_ids = [self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk, self.solo.pk, 0]
        MStarredStory.objects(user_id__in=user_ids).delete()
        MStarredStoryCounts.objects(user_id__in=user_ids).delete()
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        keys = list(rsh.scan_iter("TRH:%s:*" % self.team.pk))
        if keys:
            rsh.delete(*keys)

    def test_absence_detection_per_person_threshold_and_dismiss(self):
        # Gap shorter than default 8h does NOT set away_since.
        TeamOwnerSeen(user_id=self.rosa.pk, away_seconds=7 * 3600)
        self.assertIsNone(TeamMember.objects.get(team=self.team, user=self.rosa).away_since)
        self.assertIsNone(self.reader_get(self.rosa, "feeds")["team_away_since"])

        # Gap >= 8h sets away_since and publishes team:away:<unix> (works for owner too!).
        self.messages.clear()
        TeamOwnerSeen(user_id=self.rosa.pk, away_seconds=9 * 3600)
        TeamOwnerSeen(user_id=self.owner.pk, away_seconds=10 * 3600)
        self.assertIsNotNone(TeamMember.objects.get(team=self.team, user=self.rosa).away_since)
        self.assertIsNotNone(TeamMember.objects.get(team=self.team, user=self.owner).away_since)
        self.assertTrue(
            any(ch == self.rosa.username and m.startswith("team:away:") for ch, m in self.messages)
        )
        self.assertIsNotNone(self.reader_get(self.rosa, "feeds")["team_away_since"])

        # Dismiss clears away_since and publishes team:away:none.
        self.messages.clear()
        dismissed = self.post(self.rosa, "while_away/dismiss")
        self.assertEqual(dismissed["code"], 1)
        self.assertIsNone(TeamMember.objects.get(team=self.team, user=self.rosa).away_since)
        self.assertIn((self.rosa.username, "team:away:none"), self.messages)

        # Per-person threshold (Q13): rosa lowers her threshold to 4h -> a 5h absence now triggers!
        bad = self.post(self.rosa, "while_away/settings", away_hours=999)
        self.assertEqual(bad["code"], -1)
        self.assertEqual(bad["reason"], "bad_away_hours")

        set_4h = self.post(self.rosa, "while_away/settings", away_hours=4)
        self.assertEqual(set_4h["code"], 1)
        self.assertEqual(set_4h["away_hours"], 4)
        self.assertEqual(self.reader_get(self.rosa, "feeds")["team_away_hours"], 4)
        self.assertEqual(self.get(self.rosa, "")["team"]["away_hours"], 4)

        TeamOwnerSeen(user_id=self.rosa.pk, away_seconds=5 * 3600)
        self.assertIsNotNone(TeamMember.objects.get(team=self.team, user=self.rosa).away_since)

        # Middleware queues TeamOwnerSeen with away_seconds when profile.last_seen_on > 1h ago.
        self.owner_seen.reset_mock()
        ten_hours_ago = datetime.datetime.utcnow() - datetime.timedelta(hours=10)
        Profile.objects.filter(user=self.tomas).update(last_seen_on=ten_hours_ago)
        self.reader_get(self.tomas, "feeds")
        self.assertEqual(self.owner_seen.call_count, 1)
        self.assertEqual(self.owner_seen.call_args.kwargs["user_id"], self.tomas.pk)
        self.assertGreaterEqual(self.owner_seen.call_args.kwargs["away_seconds"], 9 * 3600)

        # Solo user gets not_found on while_away endpoints and no team_away_since on feeds.
        self.assertNotIn("team_away_since", self.reader_get(self.solo, "feeds"))
        self.assertEqual(self.get(self.solo, "while_away")["reason"], "not_found")
        self.assertEqual(self.post(self.solo, "while_away/dismiss")["reason"], "not_found")

    def test_summary_groups_visibility_idempotent_read_counts_and_personal_folder_exclusion(self):
        # Put rosa away 10 hours ago.
        TeamOwnerSeen(user_id=self.rosa.pk, away_seconds=10 * 3600)

        # Switch City Hall (self.city / self.vote) to personal mode so reads there MUST be excluded!
        self.post(
            self.owner,
            "folders/read_mode",
            team_id=self.team.pk,
            folder_id=self.city_hall.pk,
            read_mode=TeamFolder.MODE_PERSONAL,
        )

        # 1. Must read on visible fair (and hidden scoop which rosa MUST NOT see).
        self.post(self.marta, "stories/must_read", story_hash=self.fair.story_hash, on=1)
        self.post(self.marta, "stories/must_read", story_hash=self.scoop.story_hash, on=1)
        # 2. Assigned ferry to rosa.
        self.post(self.tomas, "stories/assign", story_hash=self.ferry.story_hash, user_id=self.rosa.pk)
        # 3. Mention of rosa on fair (and hidden comment on scoop).
        self.post(
            self.tomas,
            "stories/comment",
            story_hash=self.fair.story_hash,
            text="@rosa look here",
            **{"mentions[]": [str(self.rosa.pk)]},
        )
        self.post(self.marta, "stories/comment", story_hash=self.scoop.story_hash, text="Hidden note")
        # 4. Claim by marta on ferry.
        self.post(self.marta, "stories/claim", story_hash=self.ferry.story_hash)
        # 5. Team save by tomas on fair (and hidden save by marta on scoop).
        self.reader_post(self.tomas, "mark_story_hash_as_starred", story_hash=self.fair.story_hash)
        self.reader_post(self.marta, "mark_story_hash_as_starred", story_hash=self.scoop.story_hash)
        # 6. Reads: tomas reads fair TWICE (re-sent sync -> must count ONCE!) and reads vote (personal -> excluded!).
        self.reader_post(self.tomas, "mark_story_hashes_as_read", story_hash=self.fair.story_hash)
        self.reader_post(self.tomas, "mark_story_hashes_as_read", story_hash=self.fair.story_hash)
        self.reader_post(self.tomas, "mark_story_hashes_as_read", story_hash=self.vote.story_hash)

        summary = self.get(self.rosa, "while_away")
        self.assertEqual(summary["code"], 1)
        self.assertFalse(summary["empty"])

        # Visible items only — scoop NEVER appears anywhere.
        self.assertEqual([i["story_hash"] for i in summary["must_read"]], [self.fair.story_hash])
        self.assertEqual([i["story_hash"] for i in summary["assigned"]], [self.ferry.story_hash])
        self.assertEqual([i["story_hash"] for i in summary["mentions"]], [self.fair.story_hash])
        self.assertEqual(summary["saved"]["count"], 1)
        self.assertEqual([i["story_hash"] for i in summary["saved"]["stories"]], [self.fair.story_hash])
        self.assertNotIn(
            self.scoop.story_hash,
            [i["story_hash"] for i in summary["activity"]["stories"]],
        )

        # Reads: harbor (shared root) counts tomas = 1 (NOT 2), and personal City Hall is completely absent!
        self.assertEqual(len(summary["reads"]), 1)
        self.assertEqual(summary["reads"][0]["total"], 1)
        self.assertEqual(summary["reads"][0]["readers"], [{"user_id": self.tomas.pk, "count": 1}])
