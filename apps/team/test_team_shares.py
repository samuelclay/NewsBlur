"""Team blurblog ("Shared by the team", Q11 A; apps/team/story_state.py, apps/social/views.py, apps/team/story_views.py):
sharing a story on a visible team site records the share on MTeamStory and lists it at GET /team/shares for teammates
who see the site. Private site shares and hidden team folder shares never appear; a sharer with a private blurblog
shows without their comment; re-sharing doesn't double; unsharing removes it cleanly; non-team accounts get not_found
and pay nothing."""

from unittest.mock import patch

from django.test import TestCase

from apps.reader.models import UserSubscription
from apps.social.models import MSharedStory, MSocialProfile
from apps.social.tasks import UpdateRecalcForSubscription
from apps.team.story_state import MTeamStory
from apps.team.test_story_state import StoryStateMixin
from utils import json_functions as json

SHARE_IDS = (("auth_user", 983000), ("feeds", 994033000), ("team_team", 983400))


class Test_TeamShares(StoryStateMixin, TestCase):
    first_ids = SHARE_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup_shares)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        self.patch(UpdateRecalcForSubscription, "delay")
        self.pier = self.site("rosa-private")
        UserSubscription.objects.create(user=self.rosa, feed=self.pier, active=True)
        self.pier_story = self.story(self.pier, "Private blog story", days_ago=1)

    def _cleanup_shares(self):
        user_ids = [self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk, self.solo.pk]
        MSharedStory.objects(user_id__in=user_ids).delete()
        MSocialProfile.objects(user_id__in=user_ids).delete()

    def share(self, user, story, comments=""):
        response = self.client_for(user).post(
            "/social/share_story",
            {"story_id": story.story_guid, "feed_id": story.story_feed_id, "comments": comments},
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def unshare(self, user, story):
        response = self.client_for(user).post(
            "/social/unshare_story",
            {"story_id": story.story_guid, "feed_id": story.story_feed_id},
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def team_shares(self, user, **data):
        return self.get(user, "shares", **data)

    def test_team_shares_records_visible_shares_hides_private_blurblog_comments_and_handles_unshare(self):
        # Set tomas's blurblog to private; rosa's stays public.
        tomas_profile = MSocialProfile.get_user(self.tomas.pk)
        tomas_profile.private = True
        tomas_profile.save()

        # Rosa shares fair (public comment) and pier_story (private site -> must NOT enter team shares).
        # Tomas shares fair (private blurblog -> appears as sharer WITHOUT his comment).
        # Marta shares scoop (Competitors -> hidden from rosa/tomas).
        self.share(self.rosa, self.fair, comments="Big harbor update!")
        # Re-sharing fair updates without doubling.
        self.share(self.rosa, self.fair, comments="Big harbor update, edited!")
        self.share(self.rosa, self.pier_story, comments="My private site post")
        self.share(self.tomas, self.fair, comments="Secret blurblog note")
        self.share(self.marta, self.scoop, comments="Rival analysis")

        # Rosa sees ONLY fair (not pier_story, not hidden scoop), once, with rosa's comment and NOT tomas's.
        rosa_list = self.team_shares(self.rosa)
        self.assertEqual(rosa_list["code"], 1)
        self.assertEqual([s["story_hash"] for s in rosa_list["stories"]], [self.fair.story_hash])
        self.assertEqual(rosa_list["total_count"], 1)
        shares_by_uid = {entry["user_id"]: entry for entry in rosa_list["stories"][0]["team_shares"]}
        self.assertEqual(set(shares_by_uid), {self.rosa.pk, self.tomas.pk})
        self.assertEqual(shares_by_uid[self.rosa.pk]["comments"], "Big harbor update, edited!")
        self.assertNotIn("comments", shares_by_uid[self.tomas.pk])
        self.assertNotIn("blurblog_url", shares_by_uid[self.tomas.pk])

        # Marta sees both scoop and fair.
        marta_list = self.team_shares(self.marta)
        self.assertEqual(
            {s["story_hash"] for s in marta_list["stories"]},
            {self.fair.story_hash, self.scoop.story_hash},
        )

        # Unsharing by rosa keeps fair (tomas still has it); unsharing by tomas removes it completely.
        self.unshare(self.rosa, self.fair)
        after_one = self.team_shares(self.rosa)
        self.assertEqual([s["story_hash"] for s in after_one["stories"]], [self.fair.story_hash])
        self.assertEqual(
            [entry["user_id"] for entry in after_one["stories"][0]["team_shares"]],
            [self.tomas.pk],
        )

        self.unshare(self.tomas, self.fair)
        after_both = self.team_shares(self.rosa)
        self.assertEqual(after_both["stories"], [])
        doc = MTeamStory._get_collection().find_one(
            {"team_id": self.team.pk, "story_hash": self.fair.story_hash}
        )
        self.assertNotIn("last_shared_date", doc or {})
        self.assertNotIn("shares", doc or {})

        # Non-team account gets not_found on /team/shares and writes no MTeamStory on share.
        self.assertEqual(self.team_shares(self.solo)["reason"], "not_found")
        solo_site = self.site("solo-news")
        UserSubscription.objects.create(user=self.solo, feed=solo_site, active=True)
        solo_story = self.story(solo_site, "Solo story", days_ago=1)
        with patch("apps.team.story_state._upsert_story") as upsert_mock:
            self.share(self.solo, solo_story, comments="Solo share")
        upsert_mock.assert_not_called()
