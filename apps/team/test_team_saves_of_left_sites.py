"""A team's save of a site that leaves the team stays the team's (apps/team/saves.py): it stays on the account that holds
the team's sites, which lists, counts and can unsave it, nobody else sees it, a bulk delete of that account's own saves
leaves it, and it is the team's for everyone again if the site comes back. A hand over carries it with the team's other
saves to the new owner's account (apps/team/state_move.py), so the previous owner's account keeps none.

Ways this can fail, listed before the code:
- a teammate still sees a save of a site they no longer see in a team folder;
- the owner loses it from their list or counts, or can't unsave it;
- the owner's bulk delete of their own saves takes it, so it isn't there when the site comes back;
- the site comes back and its saves are no longer the team's;
- after a hand over the previous owner's account keeps it marked as the team's, where no teammate ever sees it again;
- a hand over loses one the new owner can't take beside a save of their own."""

from unittest.mock import PropertyMock, patch

from django.test import TestCase

from apps.rss_feeds.models import MStarredStory
from apps.team import state_move
from apps.team.models import TeamStateMove
from apps.team.state_move import run_state_move
from apps.team.tasks import MoveTeamState
from apps.team.test_team_saves import TeamSavesMixin
from utils import json_functions as json


class LeftSitesMixin(TeamSavesMixin):
    """apps/team/test_team_saves_of_left_sites.py: Harbor Dispatch as TeamSavesMixin has it, in this file's block of ids,
    with a hand over's move run in place with what each of its steps queues for after its commit."""

    first_ids = (("auth_user", 931800), ("feeds", 993001800), ("team_team", 931800))

    def setUp(self):
        super().setUp()
        self.patch(
            MoveTeamState, "delay", side_effect=lambda team_id: self.committed(run_state_move, team_id)
        )

    def site_leaves(self, by, feed):
        left = self.post(by, "folders/remove_site", team_id=self.team.pk, feed_id=feed.pk)
        self.assertEqual(left["code"], 1, left)

    def site_comes_back(self, by, feed):
        """The site goes into the team's top level folder again, the one way a site enters a team folder."""
        self.add_sites(self.root, feed, by=by)

    def listed(self, user):
        return sorted(
            (story["story_title"], (story.get("team_saved_by") or {}).get("username"))
            for story in self.reader_get(user, "starred_stories")["stories"]
        )

    def held_by(self, user):
        """(title, team, saved by) of each save kept on an account."""
        return sorted(
            (save.story_title, save.team_id, save.saved_by) for save in MStarredStory.objects(user_id=user.pk)
        )


class Test_TeamSavesOfSitesThatLeft(LeftSitesMixin, TestCase):
    def test_a_team_save_of_a_site_that_leaves_stays_the_teams_with_the_owner_and_is_back_when_the_site_is(
        self,
    ):
        fair, tour = self.story(self.harbor, "Harbor fair"), self.story(
            self.harbor, "Harbor tour", days_ago=2
        )
        self.save_story(self.tomas, fair, user_tags=["port"])
        self.save_story(self.rosa, tour)

        self.site_leaves(self.owner, self.harbor)

        self.assertEqual(self.listed(self.owner), [("Harbor fair", None), ("Harbor tour", None)])
        self.assertEqual(self.counts(self.owner)[:3], (2, {"port": 1}, {self.harbor.pk: 2}))
        for user in (self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual((self.listed(user), self.counts(user)[0]), ([], 0))

        # apps/team/test_team_saves_of_left_sites.py: the owner's bulk delete takes their own saves, and these are the
        # team's; the owner's unsave of one takes it.
        deleted = self.client_for(self.owner).post("/profile/delete_starred_stories")
        self.assertEqual(json.decode(deleted.content)["code"], 1)
        self.unsave_story(self.owner, tour)
        self.assertEqual(self.listed(self.owner), [("Harbor fair", None)])

        self.site_comes_back(self.owner, self.harbor)

        for user in (self.owner, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.listed(user), [("Harbor fair", "tomas")])
                self.assertEqual(self.counts(user)[:3], (1, {"port": 1}, {self.harbor.pk: 1}))


class Test_TeamSavesOfSitesThatLeftHandedOver(LeftSitesMixin, TestCase):
    first_ids = (("auth_user", 931900), ("feeds", 993001900), ("team_team", 931900))

    def test_a_hand_over_carries_the_teams_saves_of_sites_that_left_to_the_new_owner(self):
        fair, tour = self.story(self.harbor, "Harbor fair"), self.story(
            self.harbor, "Harbor tour", days_ago=2
        )
        self.save_story(self.tomas, fair, user_tags=["port"])
        self.save_story(self.rosa, tour)
        # apps/team/test_team_saves_of_left_sites.py: marta, who takes the team over, saved the tour on her own.
        self.own_save(self.marta, tour)
        self.site_leaves(self.owner, self.harbor)

        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)

        self.assertEqual((asked["code"], accepted["code"]), (1, 1))
        self.assertEqual(self.held_by(self.owner), [])
        self.assertEqual(
            self.held_by(self.marta),
            [("Harbor fair", self.team.pk, self.tomas.pk), ("Harbor tour", None, None)],
        )
        self.assertEqual(self.held_by(self.rosa), [("Harbor tour", None, self.rosa.pk)])
        self.assertEqual(self.listed(self.owner), [])

        self.site_comes_back(self.marta, self.harbor)

        for user in (self.owner, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertIn(("Harbor fair", "tomas"), self.listed(user))

    def test_a_hand_over_carries_every_save_of_a_site_that_left_when_two_share_a_story_hash(self):
        # apps/team/test_team_saves_of_left_sites.py: a story hash keeps six hex digits of the guid's digest, so two
        # stories of one site can share one. The move reads a save at a time.
        self.patch(state_move, "SAVES_PAGE_SIZE", new=1)
        fair, tour = self.story(self.harbor, "Harbor fair"), self.story(
            self.harbor, "Harbor tour", days_ago=2
        )
        with patch.object(MStarredStory, "guid_hash", new_callable=PropertyMock, return_value="c0ffee"):
            self.save_story(self.tomas, fair)
            self.save_story(self.rosa, tour)
        self.assertEqual(
            {save.story_hash for save in MStarredStory.objects(user_id=self.owner.pk, team_id=self.team.pk)},
            {"%s:c0ffee" % self.harbor.pk},
        )
        self.site_leaves(self.owner, self.harbor)

        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)

        self.assertEqual((asked["code"], accepted["code"]), (1, 1))
        self.assertEqual(self.held_by(self.owner), [])
        self.assertEqual(
            self.held_by(self.marta),
            [("Harbor fair", self.team.pk, self.tomas.pk), ("Harbor tour", self.team.pk, self.rosa.pk)],
        )

    def test_a_hand_over_reads_each_save_of_a_site_that_left_once_even_one_it_cannot_move(self):
        # apps/team/test_team_saves_of_left_sites.py: two saves sharing a story hash, read a save at a time, and each
        # stays where it is when the move handles it, as no save does today.
        self.patch(state_move, "SAVES_PAGE_SIZE", new=1)
        fair, tour = self.story(self.harbor, "Harbor fair"), self.story(
            self.harbor, "Harbor tour", days_ago=2
        )
        with patch.object(MStarredStory, "guid_hash", new_callable=PropertyMock, return_value="c0ffee"):
            self.save_story(self.tomas, fair)
            self.save_story(self.rosa, tour)
        self.site_leaves(self.owner, self.harbor)
        handled = []

        def staying(move, save):
            handled.append(save.story_guid)
            self.assertLess(len(handled), 10, "the move read the same saves again and again")

        self.patch(state_move, "_move_save", side_effect=staying)

        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)

        self.assertEqual((asked["code"], accepted["code"]), (1, 1))
        self.assertEqual(sorted(handled), sorted([fair.story_guid, tour.story_guid]))
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
