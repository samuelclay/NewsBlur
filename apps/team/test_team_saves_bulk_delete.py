"""Deleting one's saved stories in bulk (apps/profile/views.py delete_starred_stories) takes the person's own saves
and never the team's: a team's saves are kept on the account that holds its sites (apps/team/saves.py own_saves),
and only unsaving the team's save takes one away. Every saved count is right afterwards, and an account on no team
deletes and counts with exactly the commands it ran before."""

import datetime
import json as stdlib_json
import os
import time

from django.test import TestCase

from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.team.models import Team, TeamStateMove
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_team_extras_cost import ExtrasRecordingMixin
from apps.team.test_team_saves import TeamSavesMixin
from utils import json_functions as json

# apps/team/test_team_saves_bulk_delete.py: what counting and deleting saved stories in bulk ran, command by command,
# for an account on no team, on the commit before a team's saves were kept out of them
# (Test_SavesBulkDeleteCostOnNoTeam). Written by running that test with RECORD_SAVES_BULK_DELETE_COMMANDS=1, then the
# count and the delete of the person's saves each given, in place, the one condition that leaves out every save made for
# a team ("team_id": null).
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_team_saves_bulk_delete_commands.json")

# apps/team/test_team_saves_bulk_delete.py: the first account, site and team ids these tests get, a block of their
# own so a run of another part's tests at the same moment never shares one with them.
BULK_DELETE_FIRST_IDS = (("auth_user", 922000), ("feeds", 992002000), ("team_team", 922000))


def timestamp_of(days_ago):
    """A Unix time days_ago days back, as the web sends it to the bulk delete."""
    return int(time.mktime((datetime.datetime.now() - datetime.timedelta(days=days_ago)).timetuple()))


class SavesBulkDeleteMixin(TeamSavesMixin):
    """apps/team/test_team_saves_bulk_delete.py: Harbor Dispatch as TeamSavesMixin has it, in this file's block of ids.
    rosa files a site of her own, column."""

    first_ids = BULK_DELETE_FIRST_IDS

    def setUp(self):
        super().setUp()
        self.column = self.site("column")
        self.own_folders(self.rosa, [self.column.pk])

    def bulk(self, user, path, **data):
        response = self.client_for(user).post("/profile/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def date_saves(self, story, days_ago):
        """Every save of a story made days_ago days back."""
        MStarredStory.objects(story_guid=story.story_guid).update(
            starred_date=datetime.datetime.now() - datetime.timedelta(days=days_ago)
        )

    def answer_counts(self, answer):
        """(total, {tag: count}) of the saved counts a bulk delete answers with."""
        return (
            answer["starred_count"],
            {count["tag"]: count["count"] for count in answer["starred_counts"] if count["tag"]},
        )

    def listed(self, user):
        return sorted(self.titles(self.reader_get(user, "starred_stories")["stories"]))


class Test_TeamSavesBulkDelete(SavesBulkDeleteMixin, TestCase):
    def test_an_owner_deleting_their_saves_takes_their_own_and_leaves_the_teams_for_everyone(self):
        fair, scoop = self.story(self.harbor, "Harbor fair"), self.story(self.rival, "Rival scoop")
        forecast, outlook = self.story(self.weather, "Forecast"), self.story(self.weather, "Outlook")
        notice = self.story(self.harbor, "Harbor notice")
        self.save_story(self.rosa, fair, user_tags=["port"])
        self.save_story(self.marta, scoop, user_tags=["rivals"])
        self.save_story(self.owner, forecast, user_tags=["private"])
        self.save_story(self.owner, outlook)
        # apps/team/test_team_saves_bulk_delete.py: a save the owner made on harbor before it joined the team is the
        # owner's own.
        self.own_save(self.owner, notice, days_ago=6)
        for story in (fair, scoop, forecast):
            self.date_saves(story, 5)

        self.assertEqual(
            self.bulk(self.owner, "count_starred_stories", timestamp=timestamp_of(3))["count"], 2
        )
        dated = self.bulk(self.owner, "delete_starred_stories", timestamp=timestamp_of(3))

        self.assertEqual(dated["stories_deleted"], 2)
        self.assertEqual(self.listed(self.owner), ["Harbor fair", "Outlook", "Rival scoop"])

        self.assertEqual(self.bulk(self.owner, "count_starred_stories")["count"], 1)
        deleted = self.bulk(self.owner, "delete_starred_stories")

        self.assertEqual(deleted["stories_deleted"], 1)
        self.assertEqual(self.saves_held(fair), [(self.owner.pk, self.team.pk, self.rosa.pk, ["port"])])
        self.assertEqual(self.saves_held(scoop), [(self.owner.pk, self.team.pk, self.marta.pk, ["rivals"])])
        self.assertEqual(self.saves_held(forecast) + self.saves_held(outlook) + self.saves_held(notice), [])
        self.assertEqual(self.answer_counts(deleted), (2, {"port": 1, "rivals": 1}))
        self.assertEqual(
            self.counts(self.owner), (2, {"port": 1, "rivals": 1}, {self.harbor.pk: 1, self.rival.pk: 1}, 0)
        )
        self.assertEqual(self.listed(self.owner), ["Harbor fair", "Rival scoop"])
        for user, titles, counts in (
            (self.marta, ["Harbor fair", "Rival scoop"], (2, {"port": 1, "rivals": 1})),
            (self.rosa, ["Harbor fair"], (1, {"port": 1})),
            (self.tomas, ["Harbor fair"], (1, {"port": 1})),
        ):
            with self.subTest(user=user.username):
                self.assertEqual((self.listed(user), self.counts(user)[:2]), (titles, counts))

    def test_a_teammate_deleting_their_saves_leaves_the_teams_and_is_answered_with_the_counts_they_see(self):
        fair, column_story = self.story(self.harbor, "Harbor fair"), self.story(self.column, "Column")
        self.save_story(self.rosa, fair, user_tags=["port"])
        self.save_story(self.rosa, column_story, user_tags=["mine"])

        self.assertEqual(self.bulk(self.rosa, "count_starred_stories")["count"], 1)
        deleted = self.bulk(self.rosa, "delete_starred_stories")

        self.assertEqual(deleted["stories_deleted"], 1)
        self.assertEqual(self.answer_counts(deleted), (1, {"port": 1}))
        self.assertEqual(self.saves_held(fair), [(self.owner.pk, self.team.pk, self.rosa.pk, ["port"])])
        self.assertEqual(self.saves_held(column_story), [])
        self.assertEqual(
            (self.listed(self.rosa), self.listed(self.tomas)), (["Harbor fair"], ["Harbor fair"])
        )

    def test_the_account_a_hand_over_moves_the_team_from_keeps_its_saves_out_of_a_bulk_delete(self):
        fair, forecast = self.story(self.harbor, "Harbor fair"), self.story(self.weather, "Forecast")
        self.save_story(self.rosa, fair, user_tags=["port"])

        # apps/team/test_team_saves_bulk_delete.py: handed to marta, the team's state still held on the owner's
        # account (Team.state_user) until the move switches it over (apps/team/state_move.py).
        Team.objects.filter(pk=self.team.pk).update(owner=self.marta, state_user=self.owner)
        Team.bump_folders_version(self.team.pk)
        self.save_story(self.owner, forecast)
        self.assertEqual(self.bulk(self.owner, "delete_starred_stories")["stories_deleted"], 1)
        self.assertEqual(len(self.saves_held(fair)), 1)

        # apps/team/test_team_saves_bulk_delete.py: switched over, with the saves still to be carried.
        Team.objects.filter(pk=self.team.pk).update(state_user=None)
        Team.bump_folders_version(self.team.pk)
        move = TeamStateMove.objects.create(
            team=self.team, from_user=self.owner, to_user=self.marta, phase=TeamStateMove.PHASE_SETTLE
        )
        self.assertEqual(self.bulk(self.owner, "delete_starred_stories")["stories_deleted"], 0)
        self.assertEqual(len(self.saves_held(fair)), 1)

        # apps/team/test_team_saves_bulk_delete.py: with the move gone, a save still made for the team stays out of
        # the bulk delete as every team save does, whatever seat the person holds; their own saves still go.
        move.delete()
        self.save_story(self.owner, forecast)
        self.assertEqual(self.bulk(self.owner, "delete_starred_stories")["stories_deleted"], 1)
        self.assertEqual(len(self.saves_held(fair)), 1)
        self.assertEqual(self.saves_held(forecast), [])
