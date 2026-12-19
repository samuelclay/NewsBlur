"""A story's team state (apps/team/story_state.py MTeamStory) as it reaches the story lists: one document per team and
story, read with a page of stories through SiteAccounts.attach_team_stories (apps/team/accounts.py), shown only on
stories of team sites the person sees, and cleaned up when a teammate leaves, the team ends or a site is merged. An
account on no team, and a teammate whose team never kept any, read with exactly the commands they read with before.
"""

import datetime
import json as stdlib_json
import os
import time

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import MFetchHistory, MStory, merge_feeds
from apps.team.folders import seat_of
from apps.team.models import Team, TeamFolder
from apps.team.sites import remove_team_site
from apps.team.state_move import run_state_move
from apps.team.story_state import MTeamStory, start_story_state
from apps.team.tasks import MoveTeamState
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_marking import MarkingMixin
from apps.team.test_team_extras_cost import ExtrasRecordingMixin, in_any_order

# apps/team/test_story_state.py: what each story list ran, command by command, for an account on no team and for a
# teammate whose team keeps no story state, on the commit before story state was read with a page
# (Test_StoryStateCostBeforeUse). Written by running that test with RECORD_STORY_STATE_COMMANDS=1 on that commit.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_story_state_commands.json")

# apps/team/test_story_state.py: the first ids these tests give accounts, sites and teams, blocks no other test uses.
# Teams start apart from accounts, so a team's id is never its owner's.
STORY_STATE_IDS = (("auth_user", 976000), ("feeds", 994026000), ("team_team", 976400))
STORY_STATE_COST_IDS = (("auth_user", 976500), ("feeds", 994026500), ("team_team", 976900))

# apps/team/test_story_state.py: moments a test stores in a story's team state, and the Unix times a story list gives
# them back as. Each is a fixed moment, so no test depends on the time of day.
CLAIMED_AT, ASSIGNED_AT, STATUS_AT, MUST_READ_AT = 1765400000, 1765400100, 1765400200, 1765400300
ROSA_ACKED_AT, TOMAS_ACKED_AT = 1765400400, 1765400500


def moment(unix_time):
    """apps/team/test_story_state.py: a Unix time as the server's clock writes a moment (datetime.datetime.now())."""
    return datetime.datetime.fromtimestamp(unix_time)


class TeamStoryStateMixin:
    """apps/team/test_story_state.py: a story's team state written as the team's story writes leave it (team_story),
    for any test mixin built on TeamClientMixin (apps/team/tests.py). The documents of every team it wrote for are
    removed after each test."""

    def setUp(self):
        super().setUp()
        self.story_state_teams = set()
        self.addCleanup(self.delete_team_stories)

    def team_story(self, story, team=None, **fields):
        """The team's state of an MStory: its document made if the team has none for the story, with the story's site,
        date and title, these fields set, and the team marked as keeping story state, as a write marks it
        (apps/team/story_state.py start_story_state). Returns the document."""
        team = team or self.team
        self.story_state_teams.add(team.pk)
        MTeamStory.objects(team_id=team.pk, story_hash=story.story_hash).update_one(
            upsert=True,
            set__story_feed_id=story.story_feed_id,
            set__story_date=story.story_date,
            set__story_title=story.story_title,
            set__updated_date=datetime.datetime.now(),
            **{"set__%s" % field: value for field, value in fields.items()}
        )
        start_story_state(Team.objects.get(pk=team.pk))
        return MTeamStory.objects.get(team_id=team.pk, story_hash=story.story_hash)

    def delete_team_stories(self):
        MTeamStory.objects(team_id__in=sorted(self.story_state_teams)).delete()


class StoryStateMixin(TeamStoryStateMixin, MarkingMixin):
    """apps/team/test_story_state.py: Harbor Dispatch as MarkingMixin has it: City Hall (city) and harbor that everyone
    sees, rival in Competitors, which only marta, a manager, and the owner see, and the owner's own Desk (weather).
    rosa and tomas are members. harbor has Harbor fair and Ferry delays, city Council vote, rival Rival scoop.
    """

    first_ids = STORY_STATE_IDS

    def setUp(self):
        super().setUp()
        self.fair = self.story(self.harbor, "Harbor fair", days_ago=1)
        self.ferry = self.story(self.harbor, "Ferry delays", days_ago=2)
        self.vote = self.story(self.city, "Council vote", days_ago=1.5)
        self.scoop = self.story(self.rival, "Rival scoop", days_ago=1)

    def shown(self, user, path, **data):
        """({story title: the story's team_story, or None}, the whole answer) of a story list."""
        response = self.reader_get(user, path, **data)
        return {story["story_title"]: story.get("team_story") for story in response["stories"]}, response

    def by_hash(self, user, *stories):
        """The team_story of each of these stories as the apps' sync by hash reads them."""
        return self.shown(user, "river_stories", h=[story.story_hash for story in stories])[0]

    def documents(self, team=None):
        """{story hash: the document's fields but its id} of the team's story state."""
        return {
            document["story_hash"]: {key: value for key, value in document.items() if key != "_id"}
            for document in MTeamStory.objects(team_id=(team or self.team).pk).as_pymongo()
        }


class Test_StoryStateOnStoryLists(StoryStateMixin, TestCase):
    def test_a_team_story_carries_the_teams_state_in_every_list_a_teammate_reads_it_in(self):
        self.team_story(
            self.fair,
            claimed_by=self.marta.pk,
            claimed_date=moment(CLAIMED_AT),
            assignee_id=self.rosa.pk,
            assigned_by=self.marta.pk,
            assigned_date=moment(ASSIGNED_AT),
            due_date=datetime.datetime(2026, 12, 14),
            assign_note="Can you check the figures?",
            assign_kind="assigned",
            status="in_review",
            status_by=self.marta.pk,
            status_date=moment(STATUS_AT),
            reactions={"thumbs_up": [self.marta.pk, self.rosa.pk], "eyes": []},
            comment_count=3,
        )
        self.team_story(
            self.vote,
            must_read_by=self.marta.pk,
            must_read_date=moment(MUST_READ_AT),
            acks={str(self.tomas.pk): TOMAS_ACKED_AT, str(self.rosa.pk): ROSA_ACKED_AT},
        )
        # apps/team/test_story_state.py: a must read cleared after tomas acknowledged it keeps his acknowledgment,
        # which shows nothing on its own.
        self.team_story(self.ferry, acks={str(self.tomas.pk): TOMAS_ACKED_AT})
        self.save(self.rosa, self.fair)
        self.save(self.rosa, self.vote)
        fair = {
            "claimed_by": self.marta.pk,
            "claimed_at": CLAIMED_AT,
            "assignee": self.rosa.pk,
            "assigned_by": self.marta.pk,
            "assigned_at": ASSIGNED_AT,
            "due": "2026-12-14",
            "note": "Can you check the figures?",
            "handed": False,
            "status": "in_review",
            "status_by": self.marta.pk,
            "status_at": STATUS_AT,
            "reactions": {"thumbs_up": [self.marta.pk, self.rosa.pk]},
            "comments": 3,
        }
        # apps/team/test_story_state.py: everyone on the team sees city, so the must read's audience is all four.
        vote = {
            "must_read": {
                "by": self.marta.pk,
                "at": MUST_READ_AT,
                "acks": [[self.rosa.pk, ROSA_ACKED_AT], [self.tomas.pk, TOMAS_ACKED_AT]],
                "audience": 4,
            }
        }
        expected = {"Harbor fair": fair, "Ferry delays": None, "Council vote": vote}

        for name, path, data in (
            ("harbor", "feed/%s" % self.harbor.pk, {"read_filter": "all"}),
            ("city", "feed/%s" % self.city.pk, {"read_filter": "all"}),
            ("river", "river_stories", {"feeds": [self.harbor.pk, self.city.pk], "read_filter": "all"}),
            (
                "sync by hash",
                "river_stories",
                {"h": [s.story_hash for s in (self.fair, self.ferry, self.vote)]},
            ),
            ("saved stories", "starred_stories", {}),
        ):
            with self.subTest(story_list=name):
                shown, response = self.shown(self.rosa, path, **data)
                self.assertEqual(shown, {title: expected[title] for title in shown})
                self.assertNotIn("team_former_readers", response)
        self.assertEqual(len(self.shown(self.rosa, "starred_stories")[0]), 2)

    def test_a_story_of_a_site_in_a_folder_a_teammate_does_not_see_carries_nothing_in_any_list(self):
        self.team_story(self.scoop, status="done", status_by=self.marta.pk, status_date=moment(STATUS_AT))
        self.team_story(self.fair, status="done", status_by=self.marta.pk, status_date=moment(STATUS_AT))
        done = {"status": "done", "status_by": self.marta.pk, "status_at": STATUS_AT}
        # apps/team/test_story_state.py: rosa saved the rival story on her own account, where it stays hers to read.
        self.save(self.rosa, self.scoop)

        self.assertEqual(
            self.by_hash(self.rosa, self.scoop, self.fair), {"Rival scoop": None, "Harbor fair": done}
        )
        self.assertEqual(self.shown(self.rosa, "starred_stories")[0], {"Rival scoop": None})
        river = self.shown(
            self.rosa, "river_stories", feeds=[self.rival.pk, self.harbor.pk], read_filter="all"
        )[0]
        self.assertNotIn("Rival scoop", river)
        self.assertEqual(
            self.by_hash(self.marta, self.scoop, self.fair), {"Rival scoop": done, "Harbor fair": done}
        )

    def test_a_former_teammate_in_a_storys_state_is_named_through_team_former_readers(self):
        gone = self.reader("gone")
        self.team_story(
            self.fair,
            status="done",
            status_by=self.tomas.pk,
            status_date=moment(STATUS_AT),
            reactions={"heart": [self.tomas.pk, gone.pk]},
            must_read_by=self.marta.pk,
            must_read_date=moment(MUST_READ_AT),
            acks={str(self.tomas.pk): TOMAS_ACKED_AT},
        )
        self.save(self.rosa, self.fair)
        # apps/team/test_story_state.py: an account since deleted has no name to give.
        User.objects.filter(pk=gone.pk).delete()
        lists = (
            ("feed/%s" % self.harbor.pk, {"read_filter": "all"}),
            ("river_stories", {"h": [self.fair.story_hash]}),
            ("starred_stories", {}),
        )
        for path, data in lists:
            self.assertNotIn("team_former_readers", self.shown(self.rosa, path, **data)[1])

        self.leave(self.tomas)

        for path, data in lists:
            with self.subTest(story_list=path):
                shown, response = self.shown(self.rosa, path, **data)
                self.assertEqual(response["team_former_readers"], {str(self.tomas.pk): "tomas"})
                self.assertEqual(shown["Harbor fair"]["reactions"], {"heart": [self.tomas.pk, gone.pk]})

    def test_a_teammate_sees_the_teams_state_in_shared_read_receipts_and_personal_folders(self):
        courts, schools = self.site("courts"), self.site("schools")
        self.team_folder("Courts", read_mode=TeamFolder.MODE_RECEIPTS, feeds=[courts])
        self.team_folder("Schools", read_mode=TeamFolder.MODE_PERSONAL, feeds=[schools])
        stories = {"Harbor fair": self.fair}
        stories["Court ruling"] = self.story(courts, "Court ruling")
        stories["School board"] = self.story(schools, "School board")
        for story in stories.values():
            self.team_story(story, claimed_by=self.marta.pk, claimed_date=moment(CLAIMED_AT))
        claimed = {"claimed_by": self.marta.pk, "claimed_at": CLAIMED_AT}

        self.assertEqual(self.by_hash(self.rosa, *stories.values()), {title: claimed for title in stories})
        for title, story in stories.items():
            with self.subTest(story=title):
                shown = self.shown(self.rosa, "feed/%s" % story.story_feed_id, read_filter="all")[0]
                self.assertEqual(shown[title], claimed)

    def test_a_site_that_leaves_the_team_shows_nothing_and_shows_its_state_again_when_it_comes_back(self):
        self.team_story(self.fair, status="in_review", status_by=self.rosa.pk, status_date=moment(STATUS_AT))
        in_review = {"status": "in_review", "status_by": self.rosa.pk, "status_at": STATUS_AT}
        self.assertEqual(self.by_hash(self.tomas, self.fair), {"Harbor fair": in_review})

        self.assertIsNone(remove_team_site(seat_of(self.owner), None, self.harbor))
        self.assertEqual(self.by_hash(self.tomas, self.fair), {"Harbor fair": None})
        self.assertEqual(list(self.documents()), [self.fair.story_hash])

        self.add_sites(self.root, self.harbor)
        self.assertEqual(self.by_hash(self.tomas, self.fair), {"Harbor fair": in_review})


class Test_StoryStateHandOver(StoryStateMixin, TestCase):
    def test_a_hand_over_moves_nothing_and_every_teammate_sees_the_same_state_after_it(self):
        # apps/team/test_story_state.py: the move of the team's state runs in place, with what each of its steps
        # queues for after its own commit (apps/team/test_state_move.py TransferMixin).
        self.patch(
            MoveTeamState, "delay", side_effect=lambda team_id: self.committed(run_state_move, team_id)
        )
        self.team_story(self.fair, claimed_by=self.rosa.pk, claimed_date=moment(CLAIMED_AT))
        self.team_story(self.scoop, status="ignored", status_by=self.marta.pk, status_date=moment(STATUS_AT))
        stories = (self.fair, self.scoop, self.vote)
        before = {user.username: self.by_hash(user, *stories) for user in (self.rosa, self.tomas, self.marta)}
        self.assertEqual(
            before["rosa"]["Harbor fair"], {"claimed_by": self.rosa.pk, "claimed_at": CLAIMED_AT}
        )
        documents = self.documents()

        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        self.assertEqual(asked["code"], 1, asked)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)
        self.assertEqual(accepted["code"], 1, accepted)

        team = Team.objects.get(pk=self.team.pk)
        self.assertEqual((team.owner_id, team.state_user_id), (self.marta.pk, None))
        self.assertEqual(self.documents(), documents)
        self.assertEqual(
            {user.username: self.by_hash(user, *stories) for user in (self.rosa, self.tomas, self.marta)},
            before,
        )


class Test_StoryStateLeavers(StoryStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.notes = self.story(self.harbor, "Harbor notes", days_ago=3)
        self.tides = self.story(self.harbor, "Tide tables", days_ago=4)

    def test_a_teammate_who_leaves_has_their_claims_and_assignments_cleared_and_keeps_their_reactions(self):
        self.team_story(self.fair, claimed_by=self.tomas.pk, claimed_date=moment(CLAIMED_AT))
        self.team_story(
            self.ferry,
            assignee_id=self.tomas.pk,
            assigned_by=self.marta.pk,
            assigned_date=moment(ASSIGNED_AT),
            due_date=datetime.datetime(2026, 12, 14),
            assign_note="Yours",
            assign_kind="handed",
            assign_done_date=moment(STATUS_AT),
        )
        self.team_story(
            self.vote,
            claimed_by=self.rosa.pk,
            claimed_date=moment(CLAIMED_AT),
            reactions={"heart": [self.tomas.pk, self.rosa.pk]},
        )
        self.team_story(
            self.notes,
            must_read_by=self.marta.pk,
            must_read_date=moment(MUST_READ_AT),
            acks={str(self.tomas.pk): TOMAS_ACKED_AT},
        )
        self.team_story(
            self.tides,
            assignee_id=self.rosa.pk,
            assigned_by=self.tomas.pk,
            assigned_date=moment(ASSIGNED_AT),
            assign_kind="assigned",
        )
        stories = (self.fair, self.ferry, self.vote, self.notes, self.tides)

        self.leave(self.tomas)

        self.assertEqual(
            self.by_hash(self.rosa, *stories),
            {
                "Harbor fair": None,
                "Ferry delays": None,
                "Council vote": {
                    "claimed_by": self.rosa.pk,
                    "claimed_at": CLAIMED_AT,
                    "reactions": {"heart": [self.tomas.pk, self.rosa.pk]},
                },
                "Harbor notes": {
                    "must_read": {
                        "by": self.marta.pk,
                        "at": MUST_READ_AT,
                        "acks": [[self.tomas.pk, TOMAS_ACKED_AT]],
                        "audience": 3,
                    }
                },
                "Tide tables": {
                    "assignee": self.rosa.pk,
                    "assigned_by": self.tomas.pk,
                    "assigned_at": ASSIGNED_AT,
                    "handed": False,
                },
            },
        )
        # apps/team/test_story_state.py: the stories keep their documents, with what they say of the story.
        self.assertEqual(
            {self.documents()[story.story_hash]["story_title"] for story in stories},
            {story.story_title for story in stories},
        )

    def test_a_teammate_removed_or_whose_account_is_deleted_has_their_claims_and_assignments_cleared(self):
        self.team_story(self.fair, claimed_by=self.tomas.pk, claimed_date=moment(CLAIMED_AT))
        self.team_story(
            self.ferry,
            assignee_id=self.rosa.pk,
            assigned_by=self.marta.pk,
            assigned_date=moment(ASSIGNED_AT),
            assign_kind="assigned",
            reactions={"eyes": [self.rosa.pk]},
        )
        self.team_story(self.vote, claimed_by=self.marta.pk, claimed_date=moment(CLAIMED_AT))

        removed = self.post(self.marta, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
        self.assertEqual(removed["code"], 1, removed)
        self.assertIsNone(
            self.committed(Profile.objects.get(user=self.rosa).delete_user, confirm=True, fast=True)
        )

        self.assertEqual(
            self.by_hash(self.marta, self.fair, self.ferry, self.vote),
            {
                "Harbor fair": None,
                "Ferry delays": {"reactions": {"eyes": [self.rosa.pk]}},
                "Council vote": {"claimed_by": self.marta.pk, "claimed_at": CLAIMED_AT},
            },
        )


class Test_StoryStateTeamEnd(StoryStateMixin, TestCase):
    def test_the_team_ending_with_its_owners_account_deletes_its_story_state_and_nobody_elses(self):
        bay_owner = self.reader("bay-owner")
        bay = self.create_team(bay_owner, "Bay Desk")
        self.team_story(self.fair, status="done", status_by=self.rosa.pk, status_date=moment(STATUS_AT))
        self.team_story(self.ferry, claimed_by=self.marta.pk, claimed_date=moment(CLAIMED_AT))
        self.team_story(
            self.fair, team=bay, status="in_review", status_by=bay_owner.pk, status_date=moment(STATUS_AT)
        )
        for user in (self.marta, self.rosa, self.tomas):
            self.leave(user)

        self.assertIsNone(
            self.committed(Profile.objects.get(user=self.owner).delete_user, confirm=True, fast=True)
        )

        self.assertFalse(Team.objects.filter(pk=self.team.pk).exists())
        self.assertEqual(self.documents(), {})
        self.assertEqual(list(self.documents(bay)), [self.fair.story_hash])


class Test_StoryStateFeedMerge(StoryStateMixin, TestCase):
    def story_with_guid(self, feed, title, guid, days_ago=1):
        """A story with a guid of its own, so the same story can be on two sites under the same guid."""
        story_date = datetime.datetime.now() - datetime.timedelta(days=days_ago)
        story = MStory(
            story_feed_id=feed.pk,
            story_date=story_date,
            story_title=title,
            story_content=title,
            story_guid=guid,
            story_permalink="https://%s.example/%s" % (feed.feed_title, guid),
        )
        story.save()
        self.r.zadd("zF:%s" % feed.pk, {story.story_hash: time.mktime(story_date.timetuple())})
        return story

    def test_a_merged_sites_stories_keep_their_teams_state_on_the_site_it_was_merged_into(self):
        # apps/team/test_story_state.py: the analytics database the merge clears fetch history from isn't a test one
        # (apps/team/test_lifecycle.py).
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        mirror = self.site("harbor-mirror")
        bay = self.create_team(self.reader("bay-owner"), "Bay Desk")
        stories = {}
        for title, guid, days_ago in (("Harbor regatta", "regatta", 1), ("Harbor dredging", "dredging", 2)):
            stories[title] = (
                self.story_with_guid(self.harbor, title, guid, days_ago),
                self.story_with_guid(mirror, title, guid, days_ago),
            )
        regatta, regatta_kept = stories["Harbor regatta"]
        dredging, dredging_kept = stories["Harbor dredging"]
        self.team_story(regatta, status="done", status_by=self.rosa.pk, status_date=moment(STATUS_AT))
        self.team_story(regatta, team=bay, reactions={"eyes": [self.rosa.pk]})
        # apps/team/test_story_state.py: the team acted on the dredging story on both sites, and the mirror's, the site
        # that is kept, keeps its own.
        self.team_story(dredging, claimed_by=self.rosa.pk, claimed_date=moment(CLAIMED_AT))
        self.team_story(
            dredging_kept, status="ignored", status_by=self.marta.pk, status_date=moment(STATUS_AT)
        )
        self.add_sites(self.root, mirror)

        merge_feeds(mirror.pk, self.harbor.pk, force=True)

        documents = self.documents()
        self.assertEqual(sorted(documents), sorted([regatta_kept.story_hash, dredging_kept.story_hash]))
        self.assertEqual({document["story_feed_id"] for document in documents.values()}, {mirror.pk})
        self.assertEqual(
            (documents[regatta_kept.story_hash]["status"], documents[dredging_kept.story_hash]["status"]),
            ("done", "ignored"),
        )
        self.assertNotIn("claimed_by", documents[dredging_kept.story_hash])
        self.assertEqual(
            {hash_: document["story_feed_id"] for hash_, document in self.documents(bay).items()},
            {regatta_kept.story_hash: mirror.pk},
        )
        shown = self.shown(self.rosa, "feed/%s" % mirror.pk, read_filter="all")[0]
        self.assertEqual(
            shown,
            {
                "Harbor regatta": {"status": "done", "status_by": self.rosa.pk, "status_at": STATUS_AT},
                "Harbor dredging": {"status": "ignored", "status_by": self.marta.pk, "status_at": STATUS_AT},
            },
        )


class Test_StoryStateStart(StoryStateMixin, TestCase):
    def test_a_teams_first_story_state_records_when_the_team_started_keeping_it_once(self):
        team = Team.objects.get(pk=self.team.pk)
        # apps/team/test_story_state.py: a request that read the team before the first write and writes after it.
        stale = Team.objects.get(pk=self.team.pk)
        self.assertIsNone(team.story_state_since)

        with CaptureQueriesContext(connection) as first:
            start_story_state(team)
        started = Team.objects.get(pk=self.team.pk).story_state_since
        self.assertIsNotNone(started)
        self.assertEqual(len(first.captured_queries), 1)
        with CaptureQueriesContext(connection) as again:
            start_story_state(team)
        self.assertEqual(again.captured_queries, [])

        start_story_state(stale)
        self.assertEqual(Team.objects.get(pk=self.team.pk).story_state_since, started)


class Test_StoryStateListIndexes(StoryStateMixin, TestCase):
    def test_the_indexes_of_assigned_must_read_and_shared_stories_hold_only_the_stories_on_those_lists(self):
        """A write to a story on none of these lists updates none of their indexes: each holds an entry only for a
        document on its list, as the server counts them (the validate command's keys per index)."""
        self.team_story(
            self.fair,
            assignee_id=self.rosa.pk,
            assigned_by=self.marta.pk,
            assigned_date=moment(ASSIGNED_AT),
            assign_kind="assigned",
        )
        self.team_story(self.ferry, must_read_by=self.marta.pk, must_read_date=moment(MUST_READ_AT))
        self.team_story(
            self.vote, shares={str(self.rosa.pk): CLAIMED_AT}, last_shared_date=moment(CLAIMED_AT)
        )
        self.team_story(self.scoop, status="done", status_by=self.marta.pk, status_date=moment(STATUS_AT))
        on_lists = {
            "team_story": MTeamStory.objects.count(),
            "team_assigned": MTeamStory.objects(assignee_id__exists=True).count(),
            "team_must_read": MTeamStory.objects(must_read_date__exists=True).count(),
            "team_shared": MTeamStory.objects(last_shared_date__exists=True).count(),
        }

        collection = MTeamStory._get_collection()
        validated = collection.database.command("validate", collection.name)
        # apps/team/test_story_state.py: older servers name each index "<database>.<collection>.$<name>".
        keys = {index.split("$")[-1]: count for index, count in validated["keysPerIndex"].items()}

        self.assertEqual({name: keys[name] for name in on_lists}, on_lists)
        for name in ("team_assigned", "team_must_read", "team_shared"):
            self.assertLess(on_lists[name], on_lists["team_story"], name)


class StoryStateCostMixin(TeamStoryStateMixin, ExtrasRecordingMixin):
    """apps/team/test_story_state.py: Harbor Dispatch as ReadingMixin has it, beside a Premium Archive and a Premium
    Pro account on no team. Each of them and rosa, a teammate, files two sites of their own, one at the top level and
    one in a folder, with a story in each, and has saved the second. The team's harbor and city have a story each, and
    rosa saved harbor's."""

    first_ids = STORY_STATE_COST_IDS

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for name, user in (
            ("archive", self.reader("solo-archive", "archive", premium_expire=self.now + self.days(30))),
            ("pro", self.reader("solo-pro", "pro", premium_expire=self.now + self.days(30))),
            ("teammate", self.rosa),
        ):
            near, far = self.site("near-%s" % name), self.site("far-%s" % name)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            stories = [
                self.story(near, "Ferry delays %s" % name, days_ago=1),
                self.story(far, "Storm watch %s" % name, days_ago=1.5),
            ]
            self.save(user, stories[1])
            self.accounts[name] = (user, near, far, stories)
        self.team_stories = [
            self.story(self.harbor, "Harbor fair", days_ago=2),
            self.story(self.city, "Council vote", days_ago=2.5),
        ]
        self.save(self.rosa, self.team_stories[0])
        UserSubscription.objects.update(unread_count_neutral=1, needs_unread_recalc=False)
        Profile.objects.update(last_seen_on=datetime.datetime.now())

    def requests(self, name):
        """(step, path, data) of each story list the account reads: its own site, the river over its sites, the apps'
        sync of stories by hash, and its saved stories, all of them and by hash. A teammate's include the team's sites,
        and the team's harbor on its own."""
        user, near, far, stories = self.accounts[name]
        sites = [near.pk, far.pk]
        hashes = [story.story_hash for story in stories]
        if name == "teammate":
            sites += [self.harbor.pk, self.city.pk]
            hashes += [story.story_hash for story in self.team_stories]
        steps = [
            ("own site", "/reader/feed/%s" % near.pk, {"read_filter": "all"}),
            ("river", "/reader/river_stories", {"feeds": sites, "read_filter": "all"}),
            ("hash sync", "/reader/river_stories", {"h": hashes}),
            ("saved stories", "/reader/starred_stories", {}),
            ("saved stories by hash", "/reader/starred_stories", {"h": hashes}),
        ]
        if name == "teammate":
            steps.append(("team site", "/reader/feed/%s" % self.harbor.pk, {"read_filter": "all"}))
        return steps

    def recordings(self, name):
        """{step: (SQL queries, Redis commands, Mongo commands, response keys)} of each request, each made once first
        so the team folders' cache and every other first read of a process is filled before it is recorded."""
        user = self.accounts[name][0]
        recorded = {}
        for step, path, data in self.requests(name):
            self.record_request(user, "get", path, data)
            recorded[step] = self.record_request(user, "get", path, data)
        return recorded

    def mongo_value(self, value, names):
        """As ExtrasRecordingMixin writes it, with the items of a list in sorted order: a query names a page's story
        hashes in the order an earlier read without an order returned them."""
        if isinstance(value, (list, tuple)):
            return sorted(
                (self.mongo_value(item, names) for item in value),
                key=lambda item: stdlib_json.dumps(item, sort_keys=True),
            )
        return super().mongo_value(value, names)


class Test_StoryStateCostBeforeUse(StoryStateCostMixin, TestCase):
    """A single site, the river, the apps' sync by hash and saved stories run for every account many times a minute,
    and almost none is on a team, or on one that keeps story state. A Premium Archive account on no team runs exactly
    the SQL queries, Redis commands and Mongo commands it ran on the commit before story state was read with a page,
    with the same response keys, and a Pro account on no team and a teammate whose team keeps none the same, with the
    seat lookups they made then. The account's sites come from queries with no order, so the commands of each step are
    compared in any order, and so are the sites a query names in an IN list (in_any_order)."""

    def test_an_account_on_no_team_and_a_teammate_whose_team_keeps_none_run_the_commands_they_ran_before(
        self,
    ):
        recorded = {name: self.recordings(name) for name in self.accounts}
        if os.environ.get("RECORD_STORY_STATE_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1, sort_keys=True)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        self.maxDiff = None
        for name, steps in recorded.items():
            for step, (sql, commands, mongo_commands, keys) in steps.items():
                with self.subTest(account=name, step=step):
                    before_sql, before_commands, before_mongo, before_keys = before[name][step]
                    # apps/team/test_story_state.py: the seat lookup reads the team's row, whose columns grow with the
                    # team's features, so it is counted rather than compared.
                    self.assertEqual(
                        len([query for query in sql if SEAT_QUERY in query]),
                        len([query for query in before_sql if SEAT_QUERY in query]),
                    )
                    self.assertEqual(
                        in_any_order([query for query in sql if SEAT_QUERY not in query]),
                        in_any_order([query for query in before_sql if SEAT_QUERY not in query]),
                    )
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(sorted(mongo_commands), sorted(before_mongo))
                    self.assertEqual(keys, before_keys)


class Test_StoryStateCostOnceUsed(StoryStateCostMixin, TestCase):
    """Once a team keeps story state, a teammate's story list with a story of a team site they see pays one Mongo
    query for the page, on the team and story index, with a projection, and every other command as before; a list with
    no such story pays nothing more."""

    def test_a_page_pays_one_query_when_it_has_a_team_story_and_nothing_when_it_has_none(self):
        before = self.recordings("teammate")
        harbor_fair = self.team_stories[0]
        self.team_story(
            harbor_fair, status="in_review", status_by=self.rosa.pk, status_date=datetime.datetime.now()
        )
        after = self.recordings("teammate")
        names = self.ids()
        # apps/team/test_story_state.py: the page's stories of team sites, whether the team acted on them or not.
        both = self.mongo_value([story.story_hash for story in self.team_stories], names)
        harbor_only = self.mongo_value([harbor_fair.story_hash], names)
        team_stories_on = {
            "river": both,
            "hash sync": both,
            "saved stories": harbor_only,
            "saved stories by hash": harbor_only,
            "team site": harbor_only,
        }

        self.maxDiff = None
        for step, (sql, commands, mongo_commands, keys) in after.items():
            before_sql, before_commands, before_mongo, before_keys = before[step]
            with self.subTest(step=step):
                self.assertEqual(in_any_order(sql), in_any_order(before_sql))
                self.assertEqual(sorted(commands), sorted(before_commands))
                self.assertEqual(keys, before_keys)
                added = list(mongo_commands)
                for command in before_mongo:
                    added.remove(command)
                added = [stdlib_json.loads(command) for command in added]
                if step == "own site":
                    self.assertEqual(added, [])
                    continue
                self.assertEqual(len(added), 1)
                projection = added[0][1].pop("projection", {})
                page_read = {
                    "filter": {"story_hash": {"$in": team_stories_on[step]}, "team_id": self.team.pk},
                    "find": "team_stories",
                    "hint": {"story_hash": 1, "team_id": 1},
                }
                self.assertEqual(added, [["find", page_read]])
                self.assertEqual(projection.get("story_hash"), 1)
                self.assertNotIn("story_title", projection)
