"""A team's comments on a story (apps/team/story_comments.py, apps/team/story_views.py): written, edited, deleted and
paged through at /team/stories/comment, /comment/edit, /comment/delete and /comments, carried inline by the story
lists (team_story's comment_thread), told live to everyone who sees the story's site, and to nobody else. A teammate
who doesn't see a folder, an account on no team and a teammate who has left read and write nothing of its threads. A
deleted account's comments lose their text, the team's end deletes them, and a feed merge carries them along.
"""

import datetime
import json as stdlib_json
from types import SimpleNamespace
from unittest.mock import patch

import redis
from bson import ObjectId
from django.test import TestCase
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from apps.profile.models import Profile
from apps.rss_feeds.models import MFetchHistory, merge_feeds
from apps.team import story_comments, test_story_state
from apps.team.models import Team
from apps.team.story_comments import MTeamComment
from apps.team.test_story_state import StoryStateCostMixin, StoryStateMixin
from apps.team.test_team_extras_cost import in_any_order

# apps/team/test_story_comments.py: the first ids these tests give accounts, sites and teams, blocks no other test
# uses. Teams start apart from accounts, so a team's id is never its owner's.
COMMENT_IDS = (("auth_user", 977000), ("feeds", 994027000), ("team_team", 977400))
COMMENT_COST_IDS = (("auth_user", 977500), ("feeds", 994027500), ("team_team", 977900))


class TeamCommentsMixin(StoryStateMixin):
    """apps/team/test_story_comments.py: Harbor Dispatch as StoryStateMixin has it (apps/team/test_story_state.py):
    harbor (Harbor fair, Ferry delays) and city (Council vote) that everyone sees, rival (Rival scoop) in Competitors,
    which only marta, a manager, and the owner see. rosa and tomas are members. solo is a Premium Pro account on no
    team. The comments and story state of every team a test wrote for are removed after it."""

    first_ids = COMMENT_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self.delete_team_comments)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))

    def delete_team_comments(self):
        MTeamComment.objects(team_id__in=sorted(self.story_state_teams)).delete()

    def said(self, answer):
        """An endpoint's answer without what every JSON answer carries about the request (utils/json_functions.py
        json_view)."""
        return {
            key: value for key, value in answer.items() if key not in ("result", "authenticated", "user_id")
        }

    def comment(self, user, story, text="A note for the team.", mentions=(), **data):
        return self.said(
            self.post(
                user,
                "stories/comment",
                story_hash=story.story_hash,
                text=text,
                **{"mentions[]": [str(user_id) for user_id in mentions]},
                **data
            )
        )

    def written(self, user, story, text="A note for the team.", **data):
        """A comment the endpoint takes, as it answers it."""
        answer = self.comment(user, story, text, **data)
        self.assertEqual(answer["code"], 1, answer)
        return answer["comment"]

    def edit(self, user, comment_id, text, mentions=()):
        return self.said(
            self.post(
                user,
                "stories/comment/edit",
                comment_id=comment_id,
                text=text,
                **{"mentions[]": [str(user_id) for user_id in mentions]}
            )
        )

    def delete(self, user, comment_id):
        return self.said(self.post(user, "stories/comment/delete", comment_id=comment_id))

    def thread(self, user, story, **data):
        return self.said(self.get(user, "stories/comments", story_hash=story.story_hash, **data))

    def told(self, kind, story):
        """{username: [what each team:<kind> message about this story said, as JSON]}."""
        prefix = "team:%s:%s:" % (kind, story.story_hash)
        heard = {}
        for channel, message in self.messages:
            if message.startswith(prefix):
                heard.setdefault(channel, []).append(stdlib_json.loads(message[len(prefix) :]))
        return heard

    def stored(self, **query):
        """The team's comments as kept, oldest first, without their ids and moments."""
        return [
            {
                key: value
                for key, value in document.items()
                if key not in ("_id", "created_date", "edited_date")
            }
            for document in MTeamComment.objects(team_id=self.team.pk, **query)
            .order_by("created_date", "id")
            .as_pymongo()
        ]


class Test_TeamCommentsWriting(TeamCommentsMixin, TestCase):
    def test_a_teammates_comment_reaches_every_teammate_who_sees_its_site_in_lists_and_live(self):
        self.save(self.tomas, self.fair)
        self.assertIsNone(Team.objects.get(pk=self.team.pk).story_state_since)

        answer = self.comment(
            self.rosa,
            self.fair,
            "The fair moved to Saturday.",
            mentions=[self.marta.pk],
            highlight="moved to Saturday",
        )

        self.assertEqual(answer["code"], 1, answer)
        comment = answer["comment"]
        self.assertEqual(
            {key: value for key, value in comment.items() if key not in ("id", "at")},
            {
                "user_id": self.rosa.pk,
                "text": "The fair moved to Saturday.",
                "mentions": [self.marta.pk],
                "highlight": "moved to Saturday",
            },
        )
        self.assertEqual(answer["team_story"], {"comments": 1})
        self.assertIsNotNone(Team.objects.get(pk=self.team.pk).story_state_since)
        threaded = {"comments": 1, "comment_thread": [comment]}
        for name, path, data in (
            ("harbor", "feed/%s" % self.harbor.pk, {"read_filter": "all"}),
            ("river", "river_stories", {"feeds": [self.harbor.pk, self.city.pk], "read_filter": "all"}),
            ("sync by hash", "river_stories", {"h": [self.fair.story_hash, self.vote.story_hash]}),
            ("saved stories", "starred_stories", {}),
        ):
            with self.subTest(story_list=name):
                shown, response = self.shown(self.tomas, path, **data)
                self.assertEqual(shown["Harbor fair"], threaded)
                self.assertNotIn("team_former_readers", response)
        everyone = {"owner", "marta", "rosa", "tomas"}
        self.assertEqual(self.told("comment", self.fair), {username: [comment] for username in everyone})
        self.assertEqual(
            self.told("story", self.fair), {username: [{"comments": 1}] for username in everyone}
        )

    def test_an_empty_or_too_long_comment_or_highlight_is_refused_and_nothing_is_written(self):
        for text, highlight, reason in (
            ("", "", "empty_comment"),
            ("  \n  ", "", "empty_comment"),
            ("x" * 4001, "", "comment_too_long"),
            ("Fine words", "y" * 4001, "highlight_too_long"),
        ):
            with self.subTest(reason=reason, length=len(text)):
                self.assertEqual(
                    self.comment(self.rosa, self.fair, text, highlight=highlight)["reason"], reason
                )
        self.assertEqual(self.stored(), [])
        self.assertEqual(self.documents(), {})
        self.assertIsNone(Team.objects.get(pk=self.team.pk).story_state_since)
        self.assertEqual(self.messages, [])

        longest = self.written(self.rosa, self.fair, "x" * 4000, highlight="y" * 4000)
        self.assertEqual(self.edit(self.rosa, longest["id"], " ")["reason"], "empty_comment")
        self.assertEqual(self.edit(self.rosa, longest["id"], "z" * 4001)["reason"], "comment_too_long")
        self.assertEqual([comment["text"] for comment in self.stored()], ["x" * 4000])

    def test_a_mention_names_only_teammates_who_see_the_site_and_never_the_writer(self):
        harbor_note = self.written(
            self.rosa,
            self.fair,
            mentions=[self.marta.pk, self.rosa.pk, self.solo.pk, self.tomas.pk, self.marta.pk, self.owner.pk],
        )
        self.assertEqual(harbor_note["mentions"], [self.marta.pk, self.tomas.pk, self.owner.pk])
        # apps/team/test_story_comments.py: rosa and tomas don't see Competitors, where rival is.
        rival_note = self.written(
            self.marta, self.scoop, mentions=[self.rosa.pk, self.owner.pk, self.tomas.pk, self.marta.pk]
        )
        self.assertEqual(rival_note["mentions"], [self.owner.pk])
        self.assertNotIn("mentions", self.written(self.tomas, self.fair, mentions=[self.tomas.pk, 0]))

        edited = self.edit(
            self.rosa, harbor_note["id"], "Now for tomas", mentions=[self.solo.pk, self.tomas.pk]
        )
        self.assertEqual(edited["comment"]["mentions"], [self.tomas.pk])
        self.assertEqual(
            [comment.get("mentions") for comment in self.stored()],
            [[self.tomas.pk], [self.owner.pk], []],
        )

    def test_only_its_writer_edits_a_comment_and_everyone_who_sees_the_site_hears_the_edit(self):
        note = self.written(self.rosa, self.fair, "First draft")
        self.messages.clear()

        for user in (self.marta, self.owner, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.edit(user, note["id"], "Not yours")["reason"], "not_yours")
        self.assertEqual(self.messages, [])

        edited = self.edit(self.rosa, note["id"], "Second draft")
        self.assertEqual(edited["code"], 1, edited)
        self.assertEqual((edited["comment"]["id"], edited["comment"]["text"]), (note["id"], "Second draft"))
        self.assertIn("edited_at", edited["comment"])
        self.assertEqual(edited["team_story"], {"comments": 1})
        self.assertEqual(self.told("comment", self.fair)["tomas"], [edited["comment"]])
        self.assertEqual(
            self.by_hash(self.tomas, self.fair)["Harbor fair"]["comment_thread"], [edited["comment"]]
        )

        self.assertEqual(self.delete(self.rosa, note["id"])["code"], 1)
        self.assertEqual(self.edit(self.rosa, note["id"], "Third draft")["reason"], "comment_removed")

    def test_any_active_teammate_who_sees_the_site_deletes_comments_and_outsiders_cannot(self):
        first = self.written(self.rosa, self.fair, "First")
        second = self.written(self.tomas, self.fair, "Second")
        third = self.written(self.rosa, self.fair, "Third")
        fourth = self.written(self.marta, self.fair, "Fourth")
        hidden = self.written(self.marta, self.scoop, "Hidden")
        self.messages.clear()

        # apps/team/test_story_comments.py: outsiders and teammates who don't see the folder get not_found.
        self.assertEqual(self.delete(self.solo, first["id"])["reason"], "not_found")
        self.assertEqual(self.delete(self.rosa, hidden["id"])["reason"], "not_found")
        self.assertEqual(self.messages, [])

        # apps/team/test_story_comments.py: flat-team principle — any active teammate who sees the site deletes
        # comments on it, whether another teammate's or their own.
        removed = {first["id"]: (self.tomas, 3), second["id"]: (self.owner, 2), third["id"]: (self.rosa, 1)}
        for comment_id, (user, left) in removed.items():
            with self.subTest(deleted_by=user.username):
                answer = self.delete(user, comment_id)
                self.assertEqual(answer["code"], 1, answer)
                self.assertEqual(answer["team_story"], {"comments": left})
                self.assertEqual(self.told("story", self.fair)["tomas"][-1], {"comments": left})
        self.assertEqual(self.delete(self.marta, first["id"])["reason"], "comment_removed")

        # apps/team/test_story_comments.py: a deleted comment keeps its place in the thread, with nothing it said.
        thread = self.by_hash(self.rosa, self.fair)["Harbor fair"]["comment_thread"]
        self.assertEqual(
            [(comment["user_id"], comment.get("text"), comment.get("removed")) for comment in thread],
            [
                (self.rosa.pk, None, True),
                (self.tomas.pk, None, True),
                (self.rosa.pk, None, True),
                (self.marta.pk, "Fourth", None),
            ],
        )
        self.assertEqual([comment["text"] for comment in self.stored(removed=True)], ["", "", ""])

        last = self.delete(self.rosa, fourth["id"])
        self.assertEqual(last["team_story"], {})
        self.assertEqual(self.told("story", self.fair)["rosa"][-1], {})
        self.assertEqual(self.by_hash(self.rosa, self.fair), {"Harbor fair": None})

    def test_two_first_comments_at_the_same_moment_both_count(self):
        find_one_and_update = Collection.find_one_and_update
        raced = []

        def racing(collection, *args, **kwargs):
            if collection.name == "team_stories" and not raced:
                raced.append(True)
                # apps/team/test_story_comments.py: tomas's first comment makes the story's document while rosa's
                # looks for it, so her insert then meets his, as two first comments at once do on Mongo 4.0.
                self.written(self.tomas, self.fair, "At the same moment")
                raise DuplicateKeyError(
                    "E11000 duplicate key error collection: team_stories index: team_story"
                )
            return find_one_and_update(collection, *args, **kwargs)

        with patch.object(Collection, "find_one_and_update", racing):
            answer = self.comment(self.rosa, self.fair, "First")

        self.assertEqual(answer["code"], 1, answer)
        self.assertEqual(answer["team_story"], {"comments": 2})
        self.assertEqual(self.documents()[self.fair.story_hash]["comment_count"], 2)
        self.assertEqual(
            [
                comment["text"]
                for comment in self.by_hash(self.rosa, self.fair)["Harbor fair"]["comment_thread"]
            ],
            ["First", "At the same moment"],
        )

    def test_a_thread_of_25_gives_the_newest_20_and_pages_back_through_the_rest(self):
        written = [self.written(self.rosa, self.fair, "Comment %s" % number) for number in range(1, 26)]
        removed = self.delete(self.marta, written[9]["id"])["comment"]
        texts = [comment.get("text", "removed") for comment in written]
        texts[9] = "removed"

        team_story = self.by_hash(self.tomas, self.fair)["Harbor fair"]
        self.assertEqual(team_story["comments"], 24)
        self.assertTrue(team_story["comment_thread_more"])
        inline = team_story["comment_thread"]
        self.assertEqual([comment.get("text", "removed") for comment in inline], texts[5:])
        self.assertEqual(inline[4], removed)
        newest = self.thread(self.tomas, self.fair)
        self.assertEqual(newest, {"code": 1, "comment_thread": inline, "comment_thread_more": True})

        earlier = self.thread(self.tomas, self.fair, before=inline[0]["id"])
        self.assertEqual(earlier, {"code": 1, "comment_thread": written[:5]})
        self.assertEqual(
            self.thread(self.tomas, self.fair, before=written[0]["id"]), {"code": 1, "comment_thread": []}
        )

    def test_a_page_with_two_commented_stories_gives_each_its_own_newest_20_oldest_first(self):
        # apps/team/test_story_comments.py: the two threads are written turn about, so a thread read across stories
        # would mix them.
        fair, vote = [], []
        for number in range(1, 24):
            fair.append(self.written(self.rosa, self.fair, "Fair %s" % number))
            if number <= 3:
                vote.append(self.written(self.tomas, self.vote, "Vote %s" % number))

        shown = self.shown(
            self.marta, "river_stories", feeds=[self.harbor.pk, self.city.pk], read_filter="all"
        )[0]

        self.assertEqual(
            shown["Harbor fair"], {"comments": 23, "comment_thread": fair[3:], "comment_thread_more": True}
        )
        self.assertEqual(shown["Council vote"], {"comments": 3, "comment_thread": vote})
        self.assertEqual(shown["Ferry delays"], None)


class Test_TeamCommentsPrivacy(TeamCommentsMixin, TestCase):
    def test_a_teammate_who_does_not_see_a_folder_gets_nothing_of_its_threads(self):
        note = self.written(self.marta, self.scoop, "Rival news", mentions=[self.owner.pk])
        self.assertEqual(set(self.told("comment", self.scoop)), {"owner", "marta"})
        self.assertEqual(set(self.told("story", self.scoop)), {"owner", "marta"})
        self.messages.clear()
        # apps/team/test_story_comments.py: what rosa is answered for a story of a site she sees that doesn't exist,
        # and for a comment that doesn't exist.
        missing_story = self.comment(self.rosa, SimpleNamespace(story_hash="%s:000000" % self.harbor.pk))
        missing_comment = self.delete(self.rosa, str(ObjectId()))

        for user in (self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.comment(user, self.scoop, "Mine too"), missing_story)
                self.assertEqual(self.edit(user, note["id"], "Changed"), missing_comment)
                self.assertEqual(self.delete(user, note["id"]), missing_comment)
                self.assertEqual(self.thread(user, self.scoop), missing_story)
                self.assertEqual(self.by_hash(user, self.scoop), {"Rival scoop": None})
        self.assertEqual(missing_story["reason"], "not_found")
        self.assertEqual(self.messages, [])
        self.assertEqual([comment["text"] for comment in self.stored()], ["Rival news"])
        self.assertEqual(
            self.by_hash(self.marta, self.scoop)["Rival scoop"], {"comments": 1, "comment_thread": [note]}
        )

    def test_an_account_on_no_team_reads_and_writes_no_comment(self):
        note = self.written(self.rosa, self.fair, "Team only")
        self.messages.clear()

        self.assertEqual(self.comment(self.solo, self.fair)["reason"], "not_found")
        self.assertEqual(self.edit(self.solo, note["id"], "Changed")["reason"], "not_found")
        self.assertEqual(self.delete(self.solo, note["id"])["reason"], "not_found")
        self.assertEqual(self.thread(self.solo, self.fair)["reason"], "not_found")
        self.assertEqual(self.messages, [])
        self.assertEqual([comment["text"] for comment in self.stored()], ["Team only"])

    def test_a_teammate_who_leaves_reads_nothing_more_and_their_comments_stay_named_as_a_former_teammate(
        self,
    ):
        note = self.written(self.tomas, self.fair, "Before I go", highlight="fair")
        self.save(self.tomas, self.fair)

        self.leave(self.tomas)
        self.messages.clear()

        self.assertEqual(self.comment(self.tomas, self.fair)["reason"], "not_found")
        self.assertEqual(self.edit(self.tomas, note["id"], "Changed")["reason"], "not_found")
        self.assertEqual(self.delete(self.tomas, note["id"])["reason"], "not_found")
        self.assertEqual(self.thread(self.tomas, self.fair)["reason"], "not_found")
        for path, data in (
            ("feed/%s" % self.harbor.pk, {"read_filter": "all"}),
            ("river_stories", {"h": [self.fair.story_hash]}),
            ("starred_stories", {}),
        ):
            with self.subTest(story_list=path):
                self.assertEqual(self.shown(self.tomas, path, **data)[0].get("Harbor fair"), None)
                shown, response = self.shown(self.rosa, path, **data)
                if path != "starred_stories":
                    self.assertEqual(shown["Harbor fair"]["comment_thread"], [note])
                    self.assertEqual(response["team_former_readers"], {str(self.tomas.pk): "tomas"})
        self.assertEqual(
            self.thread(self.rosa, self.fair)["team_former_readers"], {str(self.tomas.pk): "tomas"}
        )

        self.written(self.rosa, self.fair, "After you left")
        self.assertNotIn("tomas", self.told("comment", self.fair))
        self.assertNotIn("tomas", self.told("story", self.fair))


class Test_TeamCommentsCleanup(TeamCommentsMixin, TestCase):
    def delete_account(self, user):
        self.assertIsNone(self.committed(Profile.objects.get(user=user).delete_user, confirm=True, fast=True))

    def test_a_deleted_accounts_comments_lose_their_text_and_keep_their_place(self):
        self.written(self.rosa, self.fair, "Rosa one", mentions=[self.tomas.pk], highlight="fair")
        kept = self.written(self.tomas, self.fair, "Tomas one", mentions=[self.rosa.pk])
        self.written(self.rosa, self.fair, "Rosa two")
        self.written(self.rosa, self.vote, "Rosa on the vote")
        rosa_id = self.rosa.pk

        self.delete_account(self.rosa)

        shown = self.by_hash(self.marta, self.fair, self.vote)
        self.assertEqual(
            [
                (comment["user_id"], comment.get("removed"))
                for comment in shown["Harbor fair"]["comment_thread"]
            ],
            [(rosa_id, True), (self.tomas.pk, None), (rosa_id, True)],
        )
        self.assertEqual(shown["Harbor fair"]["comment_thread"][1], kept)
        self.assertEqual(shown["Harbor fair"]["comments"], 1)
        self.assertEqual(shown["Council vote"], None)
        for comment in self.stored(user_id=rosa_id):
            self.assertEqual(
                (comment["text"], comment["mentions"], comment.get("highlight"), comment["removed"]),
                ("", [], None, True),
            )
        self.assertEqual(self.documents()[self.vote.story_hash]["comment_count"], 0)

    def test_a_former_teammate_who_deletes_their_account_has_their_comments_removed(self):
        self.written(self.tomas, self.fair, "Before I go")
        self.leave(self.tomas)
        tomas_id = self.tomas.pk

        self.delete_account(self.tomas)

        self.assertEqual(
            [(comment["text"], comment["removed"]) for comment in self.stored(user_id=tomas_id)], [("", True)]
        )
        self.assertEqual(self.by_hash(self.rosa, self.fair), {"Harbor fair": None})

    def test_the_team_ending_with_its_owners_account_deletes_its_comments_and_nobody_elses(self):
        bay = self.create_team(self.reader("bay-owner"), "Bay Desk")
        self.story_state_teams.add(bay.pk)
        self.written(self.rosa, self.fair, "Harbor's")
        MTeamComment(
            team_id=bay.pk,
            story_hash=self.fair.story_hash,
            story_feed_id=self.harbor.pk,
            user_id=bay.owner_id,
            text="Bay's",
            created_date=datetime.datetime.now(),
        ).save()
        for user in (self.marta, self.rosa, self.tomas):
            self.leave(user)

        self.delete_account(self.owner)

        self.assertFalse(Team.objects.filter(pk=self.team.pk).exists())
        self.assertEqual(self.stored(), [])
        self.assertEqual([comment.text for comment in MTeamComment.objects(team_id=bay.pk)], ["Bay's"])


class Test_TeamCommentsFeedMerge(TeamCommentsMixin, TestCase):
    # apps/team/test_story_comments.py: the same story on two sites under one guid.
    story_with_guid = test_story_state.Test_StoryStateFeedMerge.story_with_guid

    def test_a_merged_sites_comments_move_to_the_site_it_was_merged_into_and_count_there(self):
        # apps/team/test_story_comments.py: the analytics database the merge clears fetch history from isn't a test
        # one (apps/team/test_lifecycle.py).
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        mirror = self.site("harbor-mirror")
        self.add_sites(self.root, mirror)
        regatta = self.story_with_guid(self.harbor, "Harbor regatta", "regatta", 1)
        regatta_kept = self.story_with_guid(mirror, "Harbor regatta", "regatta", 1)
        dredging = self.story_with_guid(self.harbor, "Harbor dredging", "dredging", 2)
        dredging_kept = self.story_with_guid(mirror, "Harbor dredging", "dredging", 2)
        self.written(self.rosa, regatta, "Regatta on the harbor")
        # apps/team/test_story_comments.py: the team commented on the dredging story on both sites.
        self.written(self.rosa, dredging, "Dredging on the harbor")
        self.written(self.marta, dredging_kept, "Dredging on the mirror")
        self.written(self.tomas, dredging, "More dredging on the harbor")

        merge_feeds(mirror.pk, self.harbor.pk, force=True)

        self.assertEqual(MTeamComment.objects(team_id=self.team.pk, story_feed_id=self.harbor.pk).count(), 0)
        shown = self.shown(self.rosa, "feed/%s" % mirror.pk, read_filter="all")[0]
        self.assertEqual(
            {
                title: (team_story["comments"], [comment["text"] for comment in team_story["comment_thread"]])
                for title, team_story in shown.items()
            },
            {
                "Harbor regatta": (1, ["Regatta on the harbor"]),
                "Harbor dredging": (
                    3,
                    ["Dredging on the harbor", "Dredging on the mirror", "More dredging on the harbor"],
                ),
            },
        )
        self.assertEqual(
            {comment["story_hash"] for comment in self.stored()},
            {regatta_kept.story_hash, dredging_kept.story_hash},
        )


class Test_TeamCommentsCost(StoryStateCostMixin, TestCase):
    """Once stories on a page have comments, a teammate's story list pays one more Mongo command for each of them, a
    read of at most a thread page and one more of its newest comments on the thread index, however long its thread,
    and every other command as before. An account on no team, a team that never acted on a story and a page with no
    commented story run what they ran before comments (apps/team/test_story_state.py Test_StoryStateCostBeforeUse and
    Test_StoryStateCostOnceUsed)."""

    first_ids = COMMENT_COST_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(lambda: MTeamComment.objects(team_id=self.team.pk).delete())
        # apps/team/test_story_comments.py: a comment is told to the teammates' open clients, which no test reaches.
        self.patch(redis.Redis, "publish")

    def commented(self, story, text):
        answer = self.post(self.rosa, "stories/comment", story_hash=story.story_hash, text=text)
        self.assertEqual(answer["code"], 1, answer)

    def thread_read(self, story):
        """The read of a story's newest comments, written as the recording writes a command
        (StoryStateCostMixin.mongo_value): a thread page and one more of them, newest first, on the thread index.
        """
        return [
            "find",
            self.mongo_value(
                {
                    "find": "team_comments",
                    "filter": {"story_hash": story.story_hash, "team_id": self.team.pk},
                    "projection": dict.fromkeys(story_comments.COMMENT_FIELDS, 1),
                    "sort": {"created_date": -1, "_id": -1},
                    "limit": story_comments.THREAD_PAGE + 1,
                    "hint": story_comments.THREAD_INDEX,
                },
                self.ids(),
            ),
        ]

    def assert_only_added(self, before, after, added_reads):
        """Each step of after ran the SQL queries, Redis commands and Mongo commands it ran in before, with the same
        response keys, and the Mongo commands added_reads names for it more, in any order."""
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
                self.assertEqual(
                    sorted(added),
                    sorted(stdlib_json.dumps(read, sort_keys=True) for read in added_reads[step]),
                )

    def test_a_page_reads_at_most_a_thread_page_and_one_of_each_commented_storys_comments(self):
        harbor_fair, council_vote = self.team_stories
        self.team_story(
            harbor_fair, status="in_review", status_by=self.rosa.pk, status_date=datetime.datetime.now()
        )
        before = self.recordings("teammate")
        for number in range(1, 26):
            self.commented(harbor_fair, "Fair %s" % number)
        for number in range(1, 3):
            self.commented(council_vote, "Vote %s" % number)
        after = self.recordings("teammate")

        # apps/team/test_story_comments.py: the read the recording shows each page asks of a 25 comment thread examines
        # no more of it than it returns, its order coming from the thread index.
        examined = (
            MTeamComment._get_collection()
            .find(
                {"team_id": self.team.pk, "story_hash": harbor_fair.story_hash},
                dict.fromkeys(story_comments.COMMENT_FIELDS, 1),
            )
            .sort([("created_date", -1), ("_id", -1)])
            .limit(story_comments.THREAD_PAGE + 1)
            .hint(story_comments.THREAD_INDEX)
            .explain()["executionStats"]
        )
        self.assertEqual(
            (examined["nReturned"], examined["totalDocsExamined"]),
            (story_comments.THREAD_PAGE + 1, story_comments.THREAD_PAGE + 1),
        )
        both = [self.thread_read(harbor_fair), self.thread_read(council_vote)]
        harbor_only = [self.thread_read(harbor_fair)]
        self.assert_only_added(
            before,
            after,
            {
                "own site": [],
                "river": both,
                "hash sync": both,
                "saved stories": harbor_only,
                "saved stories by hash": harbor_only,
                "team site": harbor_only,
            },
        )

    def test_a_page_with_more_commented_stories_than_the_limit_reads_only_that_many_threads(self):
        # apps/team/test_story_comments.py: a limit of one thread stands in for a page of more commented stories than
        # PAGE_THREAD_LIMIT. The river lists Harbor fair before the older Council vote.
        self.patch(story_comments, "PAGE_THREAD_LIMIT", new=1)
        harbor_fair, council_vote = self.team_stories
        self.team_story(
            harbor_fair, status="in_review", status_by=self.rosa.pk, status_date=datetime.datetime.now()
        )
        before = self.recordings("teammate")["river"]
        for story in (harbor_fair, council_vote):
            for number in (1, 2):
                self.commented(story, "%s %s" % (story.story_title, number))
        after = self.recordings("teammate")["river"]

        self.assert_only_added(
            {"river": before}, {"river": after}, {"river": [self.thread_read(harbor_fair)]}
        )
        river = self.reader_get(
            self.rosa,
            "river_stories",
            feeds=[self.harbor.pk, self.city.pk],
            read_filter="all",
        )["stories"]
        team_stories = {story["story_title"]: story["team_story"] for story in river}
        self.assertEqual(
            [comment["text"] for comment in team_stories["Harbor fair"]["comment_thread"]],
            ["Harbor fair 1", "Harbor fair 2"],
        )
        self.assertEqual(team_stories["Council vote"], {"comments": 2})
        opened = self.get(self.rosa, "stories/comments", story_hash=council_vote.story_hash)
        self.assertEqual(
            [comment["text"] for comment in opened["comment_thread"]], ["Council vote 1", "Council vote 2"]
        )

    def test_a_page_with_a_commented_story_pays_one_query_for_its_threads(self):
        harbor_fair = self.team_stories[0]
        self.team_story(
            harbor_fair, status="in_review", status_by=self.rosa.pk, status_date=datetime.datetime.now()
        )
        before = self.recordings("teammate")
        answer = self.post(
            self.rosa, "stories/comment", story_hash=harbor_fair.story_hash, text="Worth a look"
        )
        self.assertEqual(answer["code"], 1, answer)
        after = self.recordings("teammate")

        # apps/team/test_story_comments.py: the newest comments of the page's one commented story.
        thread_read = [self.thread_read(harbor_fair)]
        self.assert_only_added(
            before,
            after,
            {
                "own site": [],
                "river": thread_read,
                "hash sync": thread_read,
                "saved stories": thread_read,
                "saved stories by hash": thread_read,
                "team site": thread_read,
            },
        )
