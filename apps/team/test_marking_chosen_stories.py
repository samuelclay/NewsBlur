"""A mark of chosen stories as one bulk mark for the team (apps/reader/views.py mark_story_hashes_as_read with
team_bulk, apps/team/reads.py TeamBulkRead.mark_stories_read): the team stories it turns from unread to read are kept
to undo for 7 days, through the same undo as the team's other bulk marks, and listed in the team's Activity.

Ways this can fail, listed before the code:
- the mark keeps no undo, or answers none, or the Activity doesn't list it with who made it and how many stories;
- the undo keeps a story that was read before the mark, a personal story, or a story of a site in a folder the person
  can't see, so Undo marks it unread;
- Undo leaves a story of the mark read, or puts back one a teammate read since, or marked unread and read again;
- the mark's own record of who read each story makes Undo take every story as read since;
- a manual unread of a Premium Archive owner the mark cleared doesn't come back, one a teammate made the moment
  before the mark cleared it included;
- a story a friend shared stays unread under that friend's blurblog for the person who marked it, or is marked read
  there for a teammate who didn't;
- a second Undo puts anything back again, or someone who may not undo the team's other bulk marks undoes this one;
- a mark of more stories than the cap keeps an undo of unbounded size, or fails;
- an account on no team, or a request with no team story, pays more."""

import datetime
import json as stdlib_json
import os
from unittest.mock import patch

import redis
from django.conf import settings
from django.test import TestCase

from apps.profile.models import Profile
from apps.reader.models import MFolderAutoMarkRead, RUserUnreadStory, UserSubscription
from apps.social.models import MSocialSubscription
from apps.team import reads
from apps.team.models import TeamActivity, TeamReadUndo
from apps.team.test_marking import MarkingMixin
from apps.team.test_team_extras_cost import ExtrasRecordingMixin

# apps/team/test_marking_chosen_stories.py: what a mark of chosen stories ran for an account on no team, with and
# without team_bulk, on the commit before team_bulk made such a mark one bulk mark for the team
# (Test_MarkingChosenStoriesCostOnNoTeam). Written by running that test with RECORD_CHOSEN_STORIES_COMMANDS=1 on that
# commit.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_marking_chosen_stories_commands.json")
PLANS = ("free", "premium", "archive", "pro")


class Test_MarkingChosenStoriesCostOnNoTeam(ExtrasRecordingMixin, TestCase):
    """Marking stories by their hashes runs for every account all day long, and almost none is on a team. A free,
    Premium, Premium Archive or Premium Pro account on no team runs exactly the SQL queries, Redis commands and Mongo
    commands it ran on the commit before team_bulk, with the same response keys, whether or not the request sends
    team_bulk. Each request follows the one before it on the same two sites."""

    first_ids = (("auth_user", 932100), ("feeds", 993002100), ("team_team", 932100))

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for plan in PLANS:
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            UserSubscription.objects.filter(user=user).update(
                unread_count_neutral=2, needs_unread_recalc=False
            )
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Desk", 20)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
            stories = {
                title: self.story(feed, title, days_ago=days_ago)
                for feed, title, days_ago in (
                    (near, "Dock notice", 0.5),
                    (near, "Ferry delays", 1),
                    (near, "Harbor fair", 2),
                    (near, "Tide tables", 4),
                    (far, "Storm watch", 1.5),
                    (far, "Pier repairs", 3.5),
                )
            }
            self.r.sadd("RS:%s" % user.pk, stories["Harbor fair"].story_hash)
            self.r.sadd("RS:%s:%s" % (user.pk, near.pk), stories["Harbor fair"].story_hash)
            tide = stories["Tide tables"]
            RUserUnreadStory.mark_unread(user.pk, tide.story_hash, tide.story_date)
            # apps/team/test_marking_chosen_stories.py: the account follows no blurblog, whatever another test left in
            # Mongo under the same id.
            MSocialSubscription.objects(user_id=user.pk).delete()
            self.accounts[plan] = (user, stories)

    def requests(self, stories):
        def hashes(*titles):
            return [stories[title].story_hash for title in titles]

        return (
            ("read hashes", {"story_hash": hashes("Dock notice", "Harbor fair", "Storm watch")}),
            (
                "read hashes as one bulk mark",
                {"story_hash": hashes("Ferry delays", "Pier repairs", "Tide tables"), "team_bulk": "1"},
            ),
            ("read hashes again as one bulk mark", {"story_hash": hashes("Ferry delays"), "team_bulk": "1"}),
            ("read hashes again", {"story_hash": hashes("Dock notice")}),
        )

    def recordings(self, plan):
        user, stories = self.accounts[plan]
        return {
            name: self.record_request(user, "post", "/reader/mark_story_hashes_as_read", data)
            for name, data in self.requests(stories)
        }

    def test_an_account_on_no_team_marks_chosen_stories_with_the_commands_it_ran_before_with_or_without_team_bulk(
        self,
    ):
        recorded = {plan: self.recordings(plan) for plan in PLANS}
        if os.environ.get("RECORD_CHOSEN_STORIES_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in PLANS:
            for name, (sql, commands, mongo_commands, keys) in recorded[plan].items():
                with self.subTest(account=plan, request=name):
                    before_sql, before_commands, before_mongo, before_keys = before[plan][name]
                    self.assertEqual(sorted(sql), sorted(before_sql))
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(sorted(mongo_commands), sorted(before_mongo))
                    self.assertEqual(keys, before_keys)


class ChosenStoriesMixin(MarkingMixin):
    """apps/team/test_marking_chosen_stories.py: Harbor Dispatch as MarkingMixin has it: city and harbor in folders
    everyone sees, and rival in Competitors, which only marta, a manager, and the owner see. rosa and tomas are
    members. Each site's stories start unread."""

    first_ids = (("auth_user", 932000), ("feeds", 993002000), ("team_team", 932000))

    def setUp(self):
        super().setUp()
        self.fair = self.story(self.harbor, "Harbor fair", days_ago=2)
        self.dredging = self.story(self.harbor, "Harbor dredging", days_ago=1)
        self.vote = self.story(self.city, "Council vote", days_ago=1)

    def mark(self, user, *stories):
        """Stories marked read by their hashes as one bulk mark for the team, as a group of a list in relevance order
        marks them."""
        marked = self.reader_post(
            user, "mark_story_hashes_as_read", story_hash=[story.story_hash for story in stories], team_bulk=1
        )
        self.assertEqual(marked["code"], 1)
        return marked

    def kept(self, undo_id):
        """{feed id: story hashes} an undo keeps to mark unread again."""
        changes = TeamReadUndo.objects.get(pk=undo_id).changes
        return {int(feed_id): change["read"] for feed_id, change in changes.items()}

    def readers(self, story):
        return [
            user_id for user_id, _ in reads.team_reads(self.team.pk, [story.story_hash])[story.story_hash]
        ]

    def days_ago(self, days):
        return datetime.datetime.now() - self.days(days)


class Test_MarkingChosenTeamStories(ChosenStoriesMixin, TestCase):
    def test_a_members_mark_of_chosen_team_stories_is_read_for_the_team_kept_to_undo_and_listed(self):
        marked = self.mark(self.tomas, self.fair, self.dredging, self.vote)

        self.assertEqual(marked["teammates"], 3)
        self.assertEqual(
            self.kept(marked["team_undo_id"]),
            {
                self.harbor.pk: [self.fair.story_hash, self.dredging.story_hash],
                self.city.pk: [self.vote.story_hash],
            },
        )
        self.assertEqual(set(self.site_states(self.rosa, self.harbor).values()), {1})
        self.assertEqual(self.site_states(self.owner, self.city), {"Council vote": 1})
        self.assertEqual(
            self.told("story:read:%s" % self.fair.story_hash), {"owner", "marta", "rosa", "tomas"}
        )
        self.assertEqual(
            self.told("refresh:%s,%s" % (self.harbor.pk, self.city.pk)), {"owner", "marta", "rosa"}
        )
        activity = TeamActivity.objects.get(team=self.team, action="stories_marked_read")
        self.assertEqual(
            (activity.actor_id, activity.details),
            (
                self.tomas.pk,
                {
                    "undo_id": marked["team_undo_id"],
                    "kind": "read_stories",
                    "sites": 2,
                    "stories": 3,
                    "teammates": 3,
                },
            ),
        )
        listed = self.get(self.rosa, "activity", team_id=self.team.pk)["activities"]
        self.assertEqual(
            [
                (entry["action"], entry["actor"], entry["undoable"])
                for entry in listed
                if entry["action"] == "stories_marked_read"
            ],
            [("stories_marked_read", "tomas", True)],
        )
        # A bulk mark is nobody's reading of each story: no story names a reader, nobody's "Read stories" list gains
        # them, and tomas is the last to have read each site.
        self.assertEqual(
            [self.readers(story) for story in (self.fair, self.dredging, self.vote)], [[], [], []]
        )
        self.assertEqual(self.r.lrange("lRS:%s" % self.tomas.pk, 0, -1), [])
        last_reads = reads.last_reads(self.team.pk)
        self.assertEqual(
            (last_reads[self.harbor.pk][0], last_reads[self.city.pk][0]), (self.tomas.pk, self.tomas.pk)
        )

    def test_stories_read_before_the_mark_are_not_kept_and_stay_read_after_undo(self):
        # The team marked harbor read up to three days ago, so an older story was read before the mark, and another
        # is in the site's read set though not in the account's.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=self.days_ago(3)
        )
        memo = self.story(self.harbor, "Harbor memo", days_ago=4)
        notice = self.story(self.harbor, "Harbor notice", days_ago=1.5)
        self.r.sadd("RS:%s:%s" % (self.owner.pk, self.harbor.pk), notice.story_hash)

        marked = self.mark(self.tomas, memo, notice, self.fair)

        self.assertEqual(self.kept(marked["team_undo_id"]), {self.harbor.pk: [self.fair.story_hash]})
        self.assertEqual(TeamActivity.objects.get(action="stories_marked_read").details["stories"], 1)
        self.undo(self.rosa, marked["team_undo_id"])
        self.assertEqual(
            self.site_states(self.tomas, self.harbor),
            {"Harbor memo": 1, "Harbor notice": 1, "Harbor fair": 0, "Harbor dredging": 0},
        )

    def test_a_team_story_read_already_names_no_new_reader(self):
        self.mark_read(self.rosa, self.fair)

        marked = self.mark(self.tomas, self.fair, self.vote)

        self.assertEqual(self.readers(self.fair), [self.rosa.pk])
        self.assertEqual(self.kept(marked["team_undo_id"]), {self.city.pk: [self.vote.story_hash]})

    def test_a_mark_of_team_and_other_stories_keeps_only_the_team_stories_and_marks_the_rest_as_always(self):
        dock = self.site("dock")
        self.own_folders(self.tomas, [dock.pk])
        ferry = self.story(dock, "Ferry delays", days_ago=1)
        # tomas can't see Competitors, so rival is no team site of his.
        scoop = self.story(self.rival, "Rival scoop", days_ago=1)

        marked = self.mark(self.tomas, self.fair, ferry, scoop)

        self.assertEqual(self.kept(marked["team_undo_id"]), {self.harbor.pk: [self.fair.story_hash]})
        self.assertEqual(marked["teammates"], 3)
        self.assertEqual(self.read_set(self.tomas, dock), {ferry.story_hash})
        self.assertEqual(self.read_set(self.tomas, self.rival), {scoop.story_hash})
        self.assertEqual(self.read_set(self.owner), {self.fair.story_hash})
        self.assertEqual(
            set(self.r.lrange("lRS:%s" % self.tomas.pk, 0, -1)), {ferry.story_hash, scoop.story_hash}
        )

        self.undo(self.rosa, marked["team_undo_id"])
        self.assertEqual(self.read_set(self.owner), set())
        self.assertEqual(self.read_set(self.tomas, dock), {ferry.story_hash})
        self.assertEqual(self.read_set(self.tomas, self.rival), {scoop.story_hash})

    def test_a_mark_of_more_team_stories_than_the_limit_is_made_and_says_it_keeps_no_undo(self):
        self.patch(reads, "CHOSEN_STORIES_LIMIT", new=2)

        marked = self.mark(self.tomas, self.fair, self.dredging, self.vote)

        self.assertEqual(
            [marked.get(key) for key in ("team_undo_id", "team_undo_reason", "team_undo_limit")],
            [None, "too_many_stories", 2],
        )
        self.assertFalse(TeamReadUndo.objects.filter(team=self.team).exists())
        self.assertFalse(TeamActivity.objects.filter(team=self.team, action="stories_marked_read").exists())
        self.assertEqual(set(self.site_states(self.rosa, self.harbor).values()), {1})
        self.assertEqual(self.site_states(self.rosa, self.city), {"Council vote": 1})

        # As many as the limit are kept.
        news, notice = self.story(self.harbor, "Harbor news", 0.5), self.story(
            self.city, "Council notice", 0.5
        )
        marked = self.mark(self.tomas, news, notice)
        self.assertEqual(
            self.kept(marked["team_undo_id"]),
            {self.harbor.pk: [news.story_hash], self.city.pk: [notice.story_hash]},
        )


class Test_UndoingChosenTeamStories(ChosenStoriesMixin, TestCase):
    def test_undo_puts_back_the_marks_stories_but_those_a_teammate_read_again_since(self):
        notice = self.story(self.harbor, "Harbor notice", days_ago=1.5)
        marked = self.mark(self.tomas, self.fair, self.dredging, notice, self.vote)
        # rosa reads the dredging story again, marta marks the vote unread and reads it again, and the owner marks
        # the notice unread.
        self.mark_read(self.rosa, self.dredging)
        self.reader_post(self.marta, "mark_story_hash_as_unread", story_hash=self.vote.story_hash)
        self.mark_read(self.marta, self.vote)
        self.reader_post(self.owner, "mark_story_hash_as_unread", story_hash=notice.story_hash)

        undone = self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(sorted(undone["restored_feed_ids"]), sorted([self.harbor.pk, self.city.pk]))
        self.assertEqual(
            self.site_states(self.tomas, self.harbor),
            {"Harbor fair": 0, "Harbor dredging": 1, "Harbor notice": 0},
        )
        self.assertEqual(self.site_states(self.tomas, self.city), {"Council vote": 1})

    def test_a_member_undoes_their_own_mark_and_another_members_once(self):
        rosas, tomass = self.mark(self.rosa, self.fair), self.mark(self.tomas, self.vote)

        self.assertEqual(self.undo(self.rosa, rosas["team_undo_id"])["restored_feed_ids"], [self.harbor.pk])
        self.assertEqual(self.undo(self.rosa, tomass["team_undo_id"])["restored_feed_ids"], [self.city.pk])
        self.assertEqual(self.undo(self.tomas, tomass["team_undo_id"])["reason"], "already_undone")

        self.assertEqual(self.site_states(self.marta, self.harbor)["Harbor fair"], 0)
        self.assertEqual(self.site_states(self.marta, self.city), {"Council vote": 0})
        undone = TeamActivity.objects.filter(team=self.team, action="sites_read_undone").order_by("pk")
        self.assertEqual(
            [(entry.actor_id, entry.details["kind"], entry.details["sites"]) for entry in undone],
            [(self.rosa.pk, "read_stories", 1), (self.rosa.pk, "read_stories", 1)],
        )

    def test_undo_brings_back_a_manual_unread_the_mark_cleared(self):
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=self.days_ago(30)
        )
        memo = self.story(self.harbor, "Harbor memo", days_ago=40)
        RUserUnreadStory.mark_unread(self.owner.pk, memo.story_hash, memo.story_date)

        marked = self.mark(self.tomas, memo, self.fair)

        self.assertEqual(
            self.kept(marked["team_undo_id"]), {self.harbor.pk: [memo.story_hash, self.fair.story_hash]}
        )
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [])
        self.undo(self.rosa, marked["team_undo_id"])
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [memo.story_hash])
        self.assertEqual(
            self.site_states(self.tomas, self.harbor),
            {"Harbor memo": 0, "Harbor fair": 0, "Harbor dredging": 0},
        )

    def test_a_manual_unread_made_the_moment_before_the_mark_clears_it_comes_back_on_undo(self):
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=self.days_ago(30)
        )
        memo = self.story(self.harbor, "Harbor memo", days_ago=40)
        feed_read_key = "RS:%s:%s" % (self.owner.pk, self.harbor.pk)
        execute = redis.client.Pipeline.execute
        landed = []

        def landing(pipeline, *args, **kwargs):
            # The owner marks the memo unread the moment before the mark writes the site's read state.
            writes = any(
                command[0] in ("SADD", "EVALSHA") and feed_read_key in command
                for command, _ in pipeline.command_stack
            )
            if writes and not landed:
                landed.append(memo.story_hash)
                RUserUnreadStory.mark_unread(self.owner.pk, memo.story_hash, memo.story_date)
            return execute(pipeline, *args, **kwargs)

        with patch.object(redis.client.Pipeline, "execute", landing):
            marked = self.mark(self.tomas, memo, self.fair)

        self.assertEqual(landed, [memo.story_hash])
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [])
        self.undo(self.rosa, marked["team_undo_id"])
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [memo.story_hash])
        self.assertEqual(self.site_states(self.tomas, self.harbor)["Harbor memo"], 0)

    def test_a_friends_share_of_a_marked_team_story_is_read_on_the_markers_blurblog_alone(self):
        # tomas and rosa both follow marta's blurblog, where she shared the fair.
        social = redis.Redis(connection_pool=settings.REDIS_POOL)
        for user in (self.tomas, self.rosa):
            MSocialSubscription.objects.create(
                user_id=user.pk, subscription_user_id=self.marta.pk, needs_unread_recalc=False
            )
            social.sadd("F:%s:F" % user.pk, self.marta.pk)
        social.sadd("S:%s" % self.fair.story_hash, self.marta.pk)
        blurblog_reads = "RS:%s:B:%s"

        marked = self.mark(self.tomas, self.fair, self.dredging)

        self.assertEqual(marked["friend_user_ids"], [self.marta.pk])
        self.assertEqual(
            self.r.smembers(blurblog_reads % (self.tomas.pk, self.marta.pk)), {self.fair.story_hash}
        )
        recounts = {
            sub.user_id: sub.needs_unread_recalc
            for sub in MSocialSubscription.objects(subscription_user_id=self.marta.pk)
        }
        self.assertEqual(recounts, {self.tomas.pk: True, self.rosa.pk: False})
        self.assertEqual(self.told("social:%s" % self.marta.pk), {"tomas"})
        for user in (self.rosa, self.owner):
            self.assertFalse(self.r.exists(blurblog_reads % (user.pk, self.marta.pk)), user.username)

        # The team's Undo puts back the team's read state and leaves tomas's own blurblog read state.
        self.undo(self.rosa, marked["team_undo_id"])
        self.assertEqual(self.site_states(self.tomas, self.harbor)["Harbor fair"], 0)
        self.assertEqual(
            self.r.smembers(blurblog_reads % (self.tomas.pk, self.marta.pk)), {self.fair.story_hash}
        )

    def test_every_active_teammates_activity_counts_all_stories_of_the_mark(self):
        scoop = self.story(self.rival, "Rival scoop", days_ago=1)

        marked = self.mark(self.marta, self.fair, self.dredging, scoop)

        for user in (self.rosa, self.marta, self.owner):
            with self.subTest(user=user.username):
                listed = self.get(user, "activity", team_id=self.team.pk)["activities"]
                entry = next(entry for entry in listed if entry["action"] == "stories_marked_read")
                self.assertEqual(
                    (entry["details"]["undo_id"], entry["details"]["sites"], entry["details"]["stories"]),
                    (marked["team_undo_id"], 2, 3),
                )


class Test_MarkingChosenStoriesCostOnATeam(ChosenStoriesMixin, TestCase):
    def test_a_mark_with_no_team_story_runs_the_same_commands_with_or_without_team_bulk(self):
        dock = self.site("dock")
        self.own_folders(self.tomas, [dock.pk])
        ferry, pier = self.story(dock, "Ferry delays", days_ago=1), self.story(
            dock, "Pier repairs", days_ago=2
        )
        # The first request reads what every request after it finds read already.
        self.mark_read(self.tomas, pier)
        recorded = []
        for data in ({}, {"team_bulk": 1}):
            for key in ("RS:%s" % self.tomas.pk, "RS:%s:%s" % (self.tomas.pk, dock.pk)):
                self.r.srem(key, ferry.story_hash)
            sql, commands = self.record(
                self.tomas,
                "/reader/mark_story_hashes_as_read",
                dict(story_hash=ferry.story_hash, **data),
                "post",
            )
            answer = stdlib_json.loads(self.recorded_response.content)
            recorded.append((sorted(sql), sorted(commands), sorted(answer)))

        self.assertEqual(recorded[1], recorded[0])
        self.assertNotIn("team_undo_id", recorded[1][2])
