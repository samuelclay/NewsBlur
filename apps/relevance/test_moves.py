"""What a More or Less press does to a list open in relevance order (apps/relevance/moves.py): the unread stories like
the pressed one below the reader move at once, in the snapshot and the kept scores, never past a floor and never above
the reader; Undo puts back exactly what the press moved; a press with no list or another's costs what a press always
has; teammates hear a team press as it happens and see who pressed; Why names the press that moved a story until the
profile learns it, and the builder counts it once."""

import contextlib
import io
import json
from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.relevance import builder, moves, order, scorer, vectors
from apps.relevance.management.commands import relevance_measure
from apps.relevance.models import (
    MRelevanceFeedback,
    add_relevance_account,
    delete_account_relevance,
    press_moves_key,
    scores_key,
    snapshot_info_key,
    snapshot_key,
)
from apps.relevance.scorer import NUDGE_LIMIT, forget_scores, score_stories
from apps.relevance.test_access import MONGO_WRITES, REDIS_READS
from apps.relevance.test_order import OrderMixin

# apps/relevance/test_moves.py: each class's own block of account, site and team ids.
MOVES_IDS = (("auth_user", 917000), ("feeds", 991007000), ("team_team", 917000))
CURSOR_IDS = (("auth_user", 917100), ("feeds", 991007100), ("team_team", 917100))
UNDO_IDS = (("auth_user", 917200), ("feeds", 991007200), ("team_team", 917200))
TEAM_IDS = (("auth_user", 917300), ("feeds", 991007300), ("team_team", 917300))
LEARNED_IDS = (("auth_user", 917400), ("feeds", 991007400), ("team_team", 917400))
COST_IDS = (("auth_user", 917500), ("feeds", 991007500), ("team_team", 917500))
VOTED_BY_IDS = (("auth_user", 917600), ("feeds", 991007600), ("team_team", 917600))
MEASURE_IDS = (("auth_user", 917700), ("feeds", 991007700), ("team_team", 917700))
RESET_IDS = (("auth_user", 917800), ("feeds", 991007800), ("team_team", 917800))
# apps/relevance/test_moves.py: what a press's nudge amounts to for a story at each of the tests' similarities: 0.958
# (weights 1 and 0.3 on the pressed story's axis) is past NUDGE_FULL_SIMILARITY, 0.707 (1 and 1) part of the way.
FULL = 3500
PART = 2416


class MovesMixin(OrderMixin):
    """apps/relevance/test_moves.py: lists opened in relevance order through the river (apps/relevance/test_order.py),
    with the discovery index's search for stories like the pressed one stood in for by the embeddings the tests give
    stories."""

    first_ids = MOVES_IDS

    def setUp(self):
        super().setUp()
        self.searches = []
        self.patch(vectors, "similar_stories", side_effect=self.searched)

    def searched(self, vector, story_hashes, cut, wait):
        self.searches.append((sorted(story_hashes), wait))
        if self.search_away:
            return None
        alike = {}
        for story_hash in story_hashes:
            if story_hash in self.embeddings:
                similarity = float(self.embeddings[story_hash] @ vector)
                if similarity >= cut:
                    alike[story_hash] = similarity
        return alike

    def press_in(self, user, opened, story, value, after=None, **data):
        """A press on story in the list whose first page is opened, the reader on after (the pressed story itself
        unless named), as the list sends it."""
        return self.press(
            user,
            story,
            value,
            snapshot=opened["relevance_snapshot"],
            after_story_hash=(after or story).story_hash,
            **data,
        )

    def undo(self, user, story, pressed, value, **data):
        """The Undo of a press whose answer was pressed: the value from before and the list it moved, sent back."""
        return self.press(user, story, value, undo_moved=json.dumps(pressed["moved"]), **data)

    def ranks(self, user, opened):
        """{title: rank} of every story the list's snapshot holds."""
        return {
            self.story_titles.get(story_hash, story_hash): int(rank)
            for story_hash, rank in self.r.zrange(
                snapshot_key(user.pk, opened["relevance_snapshot"]), 0, -1, withscores=True
            )
        }

    def snapshot_counts(self, user, opened):
        return self.r.hmget(snapshot_info_key(user.pk, opened["relevance_snapshot"]), moves.COUNT_FIELDS)

    def moved(self, answer):
        return [(self.story_titles[entry["story_hash"]], entry["tier"]) for entry in answer["moved"]]

    def kept_of(self, key, *stories):
        return {
            self.story_titles[story.story_hash]: self.r.hget(
                scores_key(key.account_id, key.scope, story.story_feed_id), story.story_hash
            )
            for story in stories
        }

    def stories_of(self, feed, *titled):
        """{title: story} of (title, days old, embedding weights or None, the embedding's axis) made on feed."""
        stories = {}
        for title, days, weights, axis in titled:
            stories[title] = self.story(feed, title, days_ago=days)
            if weights:
                self.embed(stories[title], *weights, offset=axis)
        return stories


class Test_RelevancePressMoves(MovesMixin, TestCase):
    first_ids = MOVES_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)
        self.train_title(self.user, self.site_, "gala", 1)
        self.train_title(self.user, self.site_, "crime", -1)
        # apps/relevance/test_moves.py: the pressed story lies on axis 0. Weights 1 and 0.3 there are FULL alike, 1
        # and 1 PART alike, and axis 100 or 120 nothing alike. Gala near, below the reader, is liked by its own
        # training, which decides its tier.
        self.stories = self.stories_of(
            self.site_,
            ("Gala lead", 1, (1.0, 0.3), 0),
            ("Gala pressed", 2, (1.0,), 0),
            ("Gala near", 3, (1.0, 0.3), 0),
            ("Near plain", 1.5, (1.0, 0.3), 0),
            ("Mid plain", 2.5, (1.0, 1.0), 0),
            ("Far plain", 3, (1.0,), 100),
            ("Read plain", 3.5, (1.0, 0.3), 0),
            ("Crime near", 4, (1.0, 0.3), 0),
            ("Pressed plain", 4.5, (1.0, 0.3), 0),
            ("Gone plain", 5, (1.0, 0.3), 0),
        )
        self.pressed(self.user, self.stories["Pressed plain"], -1)

    def test_a_more_press_moves_the_unread_stories_like_it_below_the_reader_up_and_the_list_follows_at_once(
        self,
    ):
        s = self.stories
        key = self.key(self.user)
        opened = self.open_list(self.user, self.site_, limit=2)
        self.assertEqual(self.titles(opened["stories"]), ["Gala lead", "Gala pressed"])
        before = self.ranks(self.user, opened)
        # apps/relevance/test_moves.py: read since the list opened, and a story whose kept score was forgotten.
        self.mark_read(self.user, s["Read plain"])
        forget_scores(key, story_hashes=[s["Gone plain"].story_hash])

        pressed = self.press_in(self.user, opened, s["Gala pressed"], 1)

        self.assertEqual((pressed["code"], pressed["value"]), (1, 1))
        self.assertEqual(self.moved(pressed), [("Near plain", 1), ("Mid plain", 1)])
        self.assertEqual(pressed["moved_count"], 2)
        after = self.ranks(self.user, opened)
        for title in ("Near plain", "Mid plain"):
            self.assertEqual(after[title], before[title] + order.TIER_SPAN)
            self.assertEqual(
                [
                    entry["rank"]
                    for entry in pressed["moved"]
                    if self.story_titles[entry["story_hash"]] == title
                ],
                [after[title]],
            )
        self.assertEqual(
            {title: rank for title, rank in after.items() if rank != before[title]},
            {"Near plain": after["Near plain"], "Mid plain": after["Mid plain"]},
        )
        self.assertEqual(pressed["relevance_counts"], {"2": 3, "1": 2, "0": 3, "-1": 0, "-2": 2})
        self.assertEqual(pressed["relevance_hidden"], 1)
        # apps/relevance/test_moves.py: only the stories below the reader that the list's info doesn't flag are asked
        # about, at a person's short wait; the story training hides is flagged, the one above the reader isn't asked.
        self.assertEqual(
            self.searches,
            [
                (
                    sorted(
                        s[title].story_hash
                        for title in (
                            "Gala near",
                            "Near plain",
                            "Mid plain",
                            "Far plain",
                            "Read plain",
                            "Pressed plain",
                            "Gone plain",
                        )
                    ),
                    vectors.PRESS_WAIT_SECONDS,
                )
            ],
        )
        press_hash = s["Gala pressed"].story_hash
        self.assertEqual(
            self.kept_of(key, *s.values()),
            {
                "Gala lead": "2|0.0000|T+title|0",
                "Gala pressed": "2|0.0000|T+title|0",
                "Gala near": "2|0.0000|T+title|0",
                "Near plain": "1|0.0000|M+%d@%s,N|0" % (FULL, press_hash),
                "Mid plain": "1|0.0000|M+%d@%s,N|0" % (PART, press_hash),
                "Far plain": "0|0.0000|N|0",
                "Read plain": "0|0.0000|N|0",
                "Crime near": "-2|0.0000|T-title|0",
                "Pressed plain": "0|0.0000|N|0",
                "Gone plain": None,
            },
        )
        # apps/relevance/test_moves.py: the next pages serve the moved stories in their new group, every story once.
        rest = self.pages_after(opened, limit=2)
        self.assertEqual(
            self.listed(rest),
            [
                ("Gala near", 2),
                ("Near plain", 1),
                ("Mid plain", 1),
                ("Far plain", 0),
                ("Read plain", 0),
                ("Gone plain", 0),
                ("Crime near", -2),
                ("Pressed plain", -2),
            ],
        )
        for answer in rest:
            self.assertEqual(answer["relevance_counts"], pressed["relevance_counts"])
        # apps/relevance/test_moves.py: the next opening ranks them there too, from the kept scores.
        reopened = self.pages(self.user, self.site_, limit=20)
        self.assertEqual(self.tiers_of(reopened)["Near plain"], 1)
        self.assertEqual(self.tiers_of(reopened)["Mid plain"], 1)

    def pages_after(self, opened, limit):
        answers = [
            self.open_list(
                self.user,
                self.site_,
                limit=limit,
                relevance_snapshot=opened["relevance_snapshot"],
                relevance_cursor=opened["relevance_cursor"],
            )
        ]
        while answers[-1].get("relevance_cursor"):
            answers.append(
                self.open_list(
                    self.user,
                    self.site_,
                    limit=limit,
                    relevance_snapshot=opened["relevance_snapshot"],
                    relevance_cursor=answers[-1]["relevance_cursor"],
                )
            )
        return answers

    def test_a_less_press_moves_stories_below_the_reader_down_and_nothing_above_it_or_outside_its_list(self):
        s = self.stories
        key = self.key(self.user)
        opened = self.open_list(self.user, self.site_, limit=5)
        self.assertEqual(
            self.titles(opened["stories"]),
            ["Gala lead", "Gala pressed", "Gala near", "Near plain", "Mid plain"],
        )
        # apps/relevance/test_moves.py: a story that arrives after the list opened, kept but in no place of it.
        late = self.embed(self.story(self.site_, "Late plain", days_ago=0.2), 1.0, 0.3)
        score_stories(key, self.formatted(late))
        before = self.ranks(self.user, opened)
        kept_before = self.kept_of(key, *s.values(), late)

        # apps/relevance/test_moves.py: the reader is on Mid plain, axis 0 at 45 degrees: Near plain, above it, and
        # the stories below at weights 1 and 0.3 are all about 0.88 alike.
        pressed = self.press_in(self.user, opened, s["Mid plain"], -1)

        self.assertEqual(self.moved(pressed), [("Read plain", -1), ("Gone plain", -1)])
        after = self.ranks(self.user, opened)
        self.assertEqual(
            {title for title, rank in after.items() if rank != before[title]}, {"Read plain", "Gone plain"}
        )
        self.assertEqual(after["Read plain"], before["Read plain"] - order.TIER_SPAN)
        self.assertEqual(pressed["relevance_counts"], {"2": 3, "1": 0, "0": 3, "-1": 2, "-2": 2})
        kept_after = self.kept_of(key, *s.values(), late)
        self.assertEqual(
            {title for title in kept_after if kept_after[title] != kept_before[title]},
            {"Read plain", "Gone plain"},
        )
        self.assertEqual(
            kept_after["Read plain"], "-1|0.0000|M-%d@%s,N|0" % (FULL, s["Mid plain"].story_hash)
        )
        self.assertNotIn("Late plain", self.ranks(self.user, opened))

    def test_a_switch_takes_back_what_more_moved_up_before_moving_it_down_and_its_undo_brings_the_more_back(
        self,
    ):
        s = self.stories
        key = self.key(self.user)
        opened = self.open_list(self.user, self.site_, limit=2)
        original = self.ranks(self.user, opened)
        more = self.press_in(self.user, opened, s["Gala pressed"], 1)
        after_more = (self.ranks(self.user, opened), self.kept_of(key, *s.values()))

        less = self.press_in(self.user, opened, s["Gala pressed"], -1)

        self.assertEqual(
            self.moved(less), [("Near plain", -1), ("Mid plain", -1), ("Read plain", -1), ("Gone plain", -1)]
        )
        ranks = self.ranks(self.user, opened)
        for title in ("Near plain", "Mid plain", "Read plain", "Gone plain"):
            self.assertEqual(ranks[title], original[title] - order.TIER_SPAN)
        self.assertEqual(less["relevance_counts"], {"2": 3, "1": 0, "0": 1, "-1": 4, "-2": 2})
        press_hash = s["Gala pressed"].story_hash
        self.assertEqual(
            self.kept_of(key, s["Near plain"], s["Mid plain"]),
            {
                "Near plain": "-1|0.0000|M-%d@%s,N|0" % (FULL, press_hash),
                "Mid plain": "-1|0.0000|M-%d@%s,N|0" % (PART, press_hash),
            },
        )

        undone = self.undo(self.user, s["Gala pressed"], less, 1)

        self.assertTrue(undone["undone"])
        self.assertEqual(more["relevance_counts"], undone["relevance_counts"])
        self.assertEqual((self.ranks(self.user, opened), self.kept_of(key, *s.values())), after_more)
        self.assertEqual(MRelevanceFeedback.objects(story_hash=press_hash).first().value, 1)

    def test_with_the_index_away_slow_or_without_the_stories_embedding_a_press_is_saved_and_moves_nothing(
        self,
    ):
        s = self.stories
        key = self.key(self.user)
        opened = self.open_list(self.user, self.site_, limit=2)
        before = (self.ranks(self.user, opened), self.kept_of(key, *s.values()))
        search = vectors.similar_stories.side_effect

        for case in ("index away", "search away", "no embedding"):
            with self.subTest(case=case):
                self.search_away = case == "index away"
                vectors.similar_stories.side_effect = (
                    (lambda *args: None) if case == "search away" else search
                )
                if case == "no embedding":
                    del self.embeddings[s["Gala pressed"].story_hash]
                pressed = self.press_in(self.user, opened, s["Gala pressed"], 1)
                self.assertEqual((pressed["code"], pressed["moved"], pressed["moved_count"]), (1, [], 0))
                self.assertEqual(pressed["relevance_counts"]["1"], 0)
                self.assertEqual(
                    MRelevanceFeedback.objects(story_hash=s["Gala pressed"].story_hash).first().value, 1
                )
                self.assertEqual((self.ranks(self.user, opened), self.kept_of(key, *s.values())), before)
                self.assertFalse(self.r.exists(press_moves_key(*key)))
                self.pressed(self.user, s["Gala pressed"], 0)


class Test_RelevancePressCursor(MovesMixin, TestCase):
    """A list read by cursor: a story the press moves from below the page's cursor to above it, and one it moves from
    above to below, as the page sees them."""

    first_ids = CURSOR_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)

    def following(self, opened, cursor_from):
        answers = [cursor_from]
        while answers[-1].get("relevance_cursor"):
            answers.append(
                self.open_list(
                    self.user,
                    self.site_,
                    limit=2,
                    relevance_snapshot=opened["relevance_snapshot"],
                    relevance_cursor=answers[-1]["relevance_cursor"],
                )
            )
        return answers[1:]

    def test_a_story_moved_from_below_the_cursor_to_above_it_is_answered_for_the_page_and_never_paged_again(
        self,
    ):
        stories = self.stories_of(
            self.site_,
            ("Plain reader", 0.5, (1.0,), 0),
            ("Plain next", 1, None, 0),
            ("Plain third", 1.5, None, 0),
            ("Plain fourth", 2, None, 0),
            ("Plain old near", 3, (1.0, 0.3), 0),
        )
        opened = self.open_list(self.user, self.site_, limit=2)
        self.assertEqual(self.titles(opened["stories"]), ["Plain reader", "Plain next"])
        cursor_rank = int(opened["relevance_cursor"].split(":")[0])
        reader_rank = self.ranks(self.user, opened)["Plain reader"]

        pressed = self.press_in(self.user, opened, stories["Plain reader"], 1)

        # apps/relevance/test_moves.py: Likely relevant is a group the reader has passed, so the story comes just
        # below the reader, above the page's cursor, where the page puts it from the answer.
        self.assertEqual(self.moved(pressed), [("Plain old near", 0)])
        self.assertEqual(pressed["moved"][0]["rank"], reader_rank - 1)
        self.assertGreater(pressed["moved"][0]["rank"], cursor_rank)
        rest = self.following(opened, opened)
        self.assertEqual(
            self.titles([story for answer in rest for story in answer["stories"]]),
            ["Plain third", "Plain fourth"],
        )
        # apps/relevance/test_moves.py: asked for by hash with the list's snapshot, as the page fetches a story it
        # doesn't hold, it comes with that place.
        fetched = self.river(
            self.user,
            h=[stories["Plain old near"].story_hash],
            order="relevance",
            relevance_snapshot=opened["relevance_snapshot"],
        )
        self.assertEqual(
            [(story["relevance_tier"], story["relevance_rank"]) for story in fetched["stories"]],
            [(0, reader_rank - 1)],
        )

    def test_a_story_another_press_moved_above_the_reader_meanwhile_is_left_where_that_press_put_it(self):
        stories = self.stories_of(
            self.site_,
            ("Plain top", 0.5, (1.0,), 0),
            ("Plain reader", 1, (1.0,), 10),
            ("Plain between", 2, None, 0),
        )
        between = self.direction(1.0)
        between[10] = 1.0
        self.embeddings[stories["Plain between"].story_hash] = between / float((between @ between) ** 0.5)
        opened = self.open_list(self.user, self.site_, limit=3)
        top_rank = self.ranks(self.user, opened)["Plain top"]
        nudges = moves._nudges
        meanwhile = []

        def another_press_meanwhile(*args, **kwargs):
            found = nudges(*args, **kwargs)
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = self.press_in(self.user, opened, stories["Plain top"], 1)
            return found

        # apps/relevance/test_moves.py: the press on Plain reader has found Plain between below it, and before it moves
        # anything a press on Plain top moves Plain between up, just below Plain top, above Plain reader.
        with patch.object(moves, "_nudges", side_effect=another_press_meanwhile):
            pressed = self.press_in(self.user, opened, stories["Plain reader"], -1)

        self.assertEqual(self.moved(meanwhile[0]), [("Plain between", 0)])
        self.assertEqual(
            (pressed["moved"], self.ranks(self.user, opened)["Plain between"]), ([], top_rank - 1)
        )
        self.assertEqual(
            self.kept_of(self.key(self.user), stories["Plain between"])["Plain between"],
            "1|0.0000|M+%d@%s,N|0" % (PART, stories["Plain top"].story_hash),
        )

    def test_the_undo_of_a_switch_puts_the_stories_the_more_put_below_the_reader_back_exactly_there(self):
        stories = self.stories_of(
            self.site_,
            ("Plain reader", 0.5, (1.0,), 0),
            ("Plain next", 1, None, 0),
            ("Plain near", 2, (1.0, 0.3), 0),
        )
        key = self.key(self.user)
        opened = self.open_list(self.user, self.site_, limit=2)
        reader_rank = self.ranks(self.user, opened)["Plain reader"]
        self.press_in(self.user, opened, stories["Plain reader"], 1)
        after_more = (self.ranks(self.user, opened), self.kept_of(key, *stories.values()))
        self.assertEqual(after_more[0]["Plain near"], reader_rank - 1)
        less = self.press_in(self.user, opened, stories["Plain reader"], -1)
        self.assertEqual(self.moved(less), [("Plain near", -1)])

        undone = self.undo(self.user, stories["Plain reader"], less, 1)

        self.assertTrue(undone["undone"])
        self.assertEqual((self.ranks(self.user, opened), self.kept_of(key, *stories.values())), after_more)

    def test_a_story_moved_from_above_the_cursor_to_below_it_is_paged_again_once_in_its_new_place(self):
        stories = self.stories_of(
            self.site_,
            ("Plain reader", 0.5, (1.0,), 0),
            ("Plain near", 1, (1.0, 0.3), 0),
            ("Plain third", 1.5, None, 0),
            ("Plain fourth", 2, None, 0),
        )
        opened = self.open_list(self.user, self.site_, limit=3)
        self.assertEqual(self.titles(opened["stories"]), ["Plain reader", "Plain near", "Plain third"])
        cursor_rank = int(opened["relevance_cursor"].split(":")[0])

        pressed = self.press_in(self.user, opened, stories["Plain reader"], -1)

        self.assertEqual(self.moved(pressed), [("Plain near", -1)])
        self.assertLess(pressed["moved"][0]["rank"], cursor_rank)
        rest = self.following(opened, opened)
        self.assertEqual(self.listed(rest), [("Plain fourth", 0), ("Plain near", -1)])


class Test_RelevancePressUndo(MovesMixin, TestCase):
    first_ids = UNDO_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)
        self.train_title(self.user, self.site_, "gala", 1)
        # apps/relevance/test_moves.py: one press on axis 0 and one on axis 10; Both is 0.707 alike to each.
        self.stories = self.stories_of(
            self.site_,
            ("Gala first", 1, (1.0,), 0),
            ("Gala second", 2, (1.0,), 10),
            ("Only first", 1.5, (1.0, 0.3), 0),
            ("Only second", 2.5, (1.0, 0.3), 10),
            ("Both", 3, None, 0),
            ("Neither", 3.5, (1.0,), 100),
        )
        both = self.direction(1.0)
        both[10] = 1.0
        self.embeddings[self.stories["Both"].story_hash] = both / float((both @ both) ** 0.5)
        self.key_ = self.key(self.user)

    def state(self, opened):
        return (
            self.ranks(self.user, opened),
            self.kept_of(self.key_, *self.stories.values()),
            self.snapshot_counts(self.user, opened),
        )

    def test_an_undo_puts_back_exactly_every_score_group_and_place_the_press_moved_and_the_counts(self):
        s = self.stories
        opened = self.open_list(self.user, self.site_, limit=2)
        before = self.state(opened)

        pressed = self.press_in(self.user, opened, s["Gala second"], 1, after=s["Gala second"])
        self.assertEqual(self.moved(pressed), [("Only second", 1), ("Both", 1)])
        self.assertNotEqual(self.state(opened), before)

        undone = self.undo(self.user, s["Gala second"], pressed, 0)

        self.assertTrue(undone["undone"])
        self.assertEqual(self.state(opened), before)
        self.assertEqual(sorted(self.moved(undone)), [("Both", 0), ("Only second", 0)])
        self.assertEqual(undone["relevance_counts"], opened["relevance_counts"])
        self.assertFalse(self.r.hexists(press_moves_key(*self.key_), s["Gala second"].story_hash))
        self.assertIsNone(MRelevanceFeedback.objects(story_hash=s["Gala second"].story_hash).first())

    def test_two_presses_then_an_undo_of_the_first_leave_the_seconds_moves_standing(self):
        s = self.stories
        opened = self.open_list(self.user, self.site_, limit=2)
        before = self.state(opened)
        first = self.press_in(self.user, opened, s["Gala first"], 1, after=s["Gala second"])
        self.assertEqual(self.moved(first), [("Only first", 1), ("Both", 1)])
        second = self.press_in(self.user, opened, s["Gala second"], 1)
        # apps/relevance/test_moves.py: Both is already where the second press would put it.
        self.assertEqual(self.moved(second), [("Only second", 1)])
        after_both = self.state(opened)

        undone = self.undo(self.user, s["Gala first"], first, 0)

        self.assertTrue(undone["undone"])
        self.assertEqual(self.moved(undone), [("Only first", 0)])
        ranks, kept, _ = self.state(opened)
        self.assertEqual(ranks["Only first"], before[0]["Only first"])
        self.assertEqual(
            {title: ranks[title] for title in ("Only second", "Both")},
            {title: after_both[0][title] for title in ("Only second", "Both")},
        )
        self.assertEqual(kept["Both"], "1|0.0000|M+%d@%s,N|0" % (PART, s["Gala second"].story_hash))

        # apps/relevance/test_moves.py: then the second's Undo too leaves the list as it opened.
        self.undo(self.user, s["Gala second"], second, 0)
        self.assertEqual(self.state(opened), before)

    def test_an_undo_once_its_record_is_gone_or_its_list_was_ranked_again_saves_the_value_and_moves_nothing(
        self,
    ):
        s = self.stories
        for case in ("record gone", "ranked again"):
            with self.subTest(case=case):
                opened = self.open_list(self.user, self.site_, limit=2)
                pressed = self.press_in(self.user, opened, s["Gala second"], 1)
                self.assertEqual(len(pressed["moved"]), 2)
                after_press = self.ranks(self.user, opened)
                data = {}
                if case == "ranked again":
                    data["snapshot"] = self.open_list(self.user, self.site_, limit=2)["relevance_snapshot"]
                    undone = self.undo(self.user, s["Gala second"], pressed, 0, **data)
                else:
                    with patch.object(moves, "UNDO_SECONDS", -1):
                        undone = self.undo(self.user, s["Gala second"], pressed, 0)

                self.assertEqual((undone["code"], undone["undone"], undone["moved"]), (1, False, []))
                self.assertIsNone(MRelevanceFeedback.objects(story_hash=s["Gala second"].story_hash).first())
                self.assertEqual(self.ranks(self.user, opened), after_press)
                # apps/relevance/test_moves.py: the press they came from is undone, so its nudges go.
                self.assertEqual(
                    self.kept_of(self.key_, s["Only second"], s["Both"]),
                    {"Only second": "0|0.0000|N|0", "Both": "0|0.0000|N|0"},
                )


class Test_RelevanceTeamPress(MovesMixin, TestCase):
    first_ids = TEAM_IDS

    def setUp(self):
        super().setUp()
        self.follow(self.tomas, self.harbor)
        self.unread(self.owner, self.rosa, self.tomas, self.marta)
        self.stories = {}
        self.stories.update(
            self.stories_of(
                self.harbor,
                ("Harbor pressed", 1, (1.0,), 0),
                ("Harbor near", 2, (1.0, 0.3), 0),
                ("Harbor other", 2.5, (1.0, 0.5), 0),
            )
        )
        self.stories.update(self.stories_of(self.rival, ("Rival pressed", 0.8, (1.0,), 0)))
        self.stories.update(
            self.stories_of(self.hers, ("Her pressed", 1.2, (1.0,), 0), ("Her near", 3, (1.0, 0.3), 0))
        )
        self.team_key = self.key(self.owner, self.team_scope)

    def published(self, commands):
        """[(channel, message)] of what a request published."""
        return sorted((command[1], command[2]) for command in commands if command[0] == "PUBLISH")

    def test_a_teammates_press_moves_only_their_own_list_teaches_the_team_and_everyone_who_sees_it_hears_it_once(
        self,
    ):
        s = self.stories
        rosa = self.open_list(self.rosa, self.hers, self.harbor, limit=1)
        marta = self.open_list(self.marta, self.harbor, self.rival, limit=1)
        tomas = self.open_list(self.tomas, self.harbor, limit=1)
        marta_before = self.ranks(self.marta, marta)
        tomas_before = self.ranks(self.tomas, tomas)

        with self.redis_commands() as commands:
            pressed = self.press_in(self.rosa, rosa, s["Harbor pressed"], 1)

        # apps/relevance/test_moves.py: the team's press moves the team's stories in rosa's list, never her own
        # site's, however alike, which the index isn't even asked about.
        self.assertEqual(self.moved(pressed), [("Harbor near", 0), ("Harbor other", 0)])
        self.assertEqual(
            [asked for asked, _ in self.searches],
            [sorted([s["Harbor near"].story_hash, s["Harbor other"].story_hash])],
        )
        self.assertEqual(self.ranks(self.marta, marta), marta_before)
        self.assertEqual(self.ranks(self.tomas, tomas), tomas_before)
        self.assertEqual(
            self.kept_of(self.team_key, s["Harbor near"])["Harbor near"],
            "1|0.0000|M+%d@%s,N|0" % (FULL, s["Harbor pressed"].story_hash),
        )
        self.assertEqual(self.kept_of(self.key(self.rosa), s["Her near"])["Her near"], "0|0.0000|N|0")
        message = "relevance:vote:%s:1:%s:rosa" % (s["Harbor pressed"].story_hash, self.rosa.pk)
        self.assertEqual(
            self.published(commands),
            sorted((username, message) for username in ("owner", "marta", "rosa", "tomas")),
        )
        # apps/relevance/test_moves.py: tomas, who follows harbor himself too, sees the team's nudge on his next opening.
        self.assertEqual(self.tiers_of(self.pages(self.tomas, self.harbor, limit=5))["Harbor near"], 1)

        # apps/relevance/test_moves.py: a press on Competitors is told only to those who see it; one on a person's own
        # site, and a clear or an Undo of it, to nobody.
        with self.redis_commands() as commands:
            self.press_in(self.marta, marta, s["Rival pressed"], -1)
        self.assertEqual({channel for channel, _ in self.published(commands)}, {"owner", "marta"})
        with self.redis_commands() as commands:
            own = self.press_in(self.rosa, rosa, s["Her pressed"], 1)
            self.undo(self.rosa, s["Her pressed"], own, 0)
        self.assertEqual(self.published(commands), [])
        # apps/relevance/test_moves.py: rosa's Undo of her team press is told like the press, with the value it leaves.
        with self.redis_commands() as commands:
            self.undo(self.rosa, s["Harbor pressed"], pressed, 0)
        cleared = "relevance:vote:%s:0:%s:rosa" % (s["Harbor pressed"].story_hash, self.rosa.pk)
        self.assertEqual(
            self.published(commands),
            sorted((username, cleared) for username in ("owner", "marta", "rosa", "tomas")),
        )

    def test_why_names_a_teammates_press_that_moved_a_story_and_never_one_on_a_folder_the_person_cant_see(
        self,
    ):
        s = self.stories
        marta = self.open_list(self.marta, self.harbor, self.rival, limit=1)
        self.assertEqual(self.titles(marta["stories"]), ["Rival pressed"])
        self.press_in(self.marta, marta, s["Harbor pressed"], 1, after=s["Rival pressed"])

        why = self.relevance(self.rosa, "why", method="get", story_hash=s["Harbor near"].story_hash)

        self.assertEqual(why["tier"], 1)
        reason = why["reasons"][0]
        self.assertEqual(
            (reason["kind"], reason["sign"], reason["nudge"], reason["decided"]),
            ("pressed_similar", 1, NUDGE_LIMIT, True),
        )
        self.assertEqual(
            [
                (example["story_title"], example["example"], example["username"])
                for example in reason["examples"]
            ],
            [("Harbor pressed", "more", "marta")],
        )

        # apps/relevance/test_moves.py: marta's Less on a Competitors story moves the harbor story back; rosa is told
        # it moved without being told of a story she can't see.
        self.press_in(self.marta, marta, s["Harbor pressed"], 0, after=s["Rival pressed"])
        marta = self.open_list(self.marta, self.rival, self.harbor, limit=1)
        self.assertEqual(self.titles(marta["stories"]), ["Rival pressed"])
        self.press_in(self.marta, marta, s["Rival pressed"], -1)
        why = self.relevance(self.rosa, "why", method="get", story_hash=s["Harbor near"].story_hash)
        self.assertEqual(why["tier"], -1)
        self.assertEqual((why["reasons"][0]["kind"], why["reasons"][0]["examples"]), ("pressed_similar", []))
        self.assertNotIn("Rival", json.dumps(why))


class Test_RelevanceVotedBy(MovesMixin, TestCase):
    first_ids = VOTED_BY_IDS

    def name_queries(self, queries):
        """How many queries asked for accounts by a list of ids, as naming pressers no longer on the team does."""
        return sum(
            1
            for query in queries.captured_queries
            if 'FROM "auth_user" WHERE "auth_user"."id" IN (' in query["sql"]
        )

    def voted(self, user, *feeds):
        # apps/relevance/test_moves.py: counted among the accounts using relevance right before the list asks, as other
        # runs on this machine's Redis clear the test accounts there.
        add_relevance_account(self.owner.pk)
        add_relevance_account(user.pk)
        stories = self.river(user, *feeds, read_filter="all")["stories"]
        return {
            story["story_title"]: (story.get("relevance_vote"), story.get("relevance_voted_by"))
            for story in stories
        }

    def test_a_team_story_says_who_pressed_it_from_the_team_already_read_and_a_persons_own_site_names_nobody(
        self,
    ):
        self.unread(self.owner, self.rosa)
        harbor = self.story(self.harbor, "Harbor one")
        city = self.story(self.city, "City one")
        hers = self.story(self.hers, "Her one")
        self.pressed(self.owner, harbor, 1)
        self.pressed(self.rosa, city, -1)
        self.pressed(self.rosa, hers, 1)

        with CaptureQueriesContext(connection) as queries:
            voted = self.voted(self.rosa, self.harbor, self.city, self.hers)
        self.assertEqual(voted, {"Harbor one": (1, "owner"), "City one": (-1, "rosa"), "Her one": (1, None)})
        names_asked = self.name_queries(queries)

        # apps/relevance/test_moves.py: a press by someone no longer on the team costs one query for the page.
        _, leaver_site = self.solo["archive"]
        leaver = User.objects.get(username="solo-archive")
        MRelevanceFeedback.objects(story_hash=harbor.story_hash).update(set__user_id=leaver.pk)
        with CaptureQueriesContext(connection) as queries:
            voted = self.voted(self.rosa, self.harbor, self.city, self.hers)
        self.assertEqual(voted["Harbor one"], (1, "solo-archive"))
        self.assertEqual(self.name_queries(queries), names_asked + 1)

        # apps/relevance/test_moves.py: an account on no team carries no name and asks for none.
        user, site = self.solo["pro"]
        own = self.story(site, "Pro one")
        self.pressed(user, own, 1)
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.voted(user, site), {"Pro one": (1, None)})
        self.assertEqual(self.name_queries(queries), 0)


class Test_RelevancePressLearned(MovesMixin, TestCase):
    first_ids = LEARNED_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)
        self.train_title(self.user, self.site_, "gala", 1)
        self.stories = self.stories_of(
            self.site_,
            ("Gala pressed", 1, (1.0,), 0),
            ("Near plain", 2, (1.0, 0.3), 0),
            ("Other plain", 3, (1.0, 0.3), 0),
        )
        self.key_ = self.key(self.user)

    def test_why_names_the_press_that_moved_a_story_until_the_profile_learns_it_which_then_counts_once(self):
        s = self.stories
        opened = self.open_list(self.user, self.site_, limit=1)
        self.press_in(self.user, opened, s["Gala pressed"], 1)

        why = self.relevance(self.user, "why", method="get", story_hash=s["Near plain"].story_hash)
        self.assertEqual(why["tier"], 1)
        self.assertEqual(
            [(reason["kind"], reason["decided"]) for reason in why["reasons"]], [("pressed_similar", True)]
        )
        self.assertEqual(
            [(example["story_title"], example["example"]) for example in why["reasons"][0]["examples"]],
            [("Gala pressed", "more")],
        )
        self.assertNotIn("username", why["reasons"][0]["examples"][0])
        # apps/relevance/test_moves.py: cleared from a list in date order, the press no longer explains the story,
        # though its nudge waits in the kept score until the profile is rebuilt; pressed again in the list, it does.
        self.pressed(self.user, s["Gala pressed"], 0)
        why = self.relevance(self.user, "why", method="get", story_hash=s["Near plain"].story_hash)
        self.assertEqual((why["tier"], [reason["kind"] for reason in why["reasons"]]), (0, ["nothing"]))
        self.press_in(self.user, opened, s["Gala pressed"], 1)
        why = self.relevance(self.user, "why", method="get", story_hash=s["Near plain"].story_hash)
        self.assertEqual((why["tier"], why["reasons"][0]["kind"]), (1, "pressed_similar"))
        self.assertEqual(
            self.kept_of(self.key_, s["Near plain"])["Near plain"],
            "1|0.0000|M+%d@%s,N|0" % (FULL, s["Gala pressed"].story_hash),
        )
        # apps/relevance/test_moves.py: switched to Less in a list in date order, the More's nudge, still kept, no longer
        # explains it either.
        self.pressed(self.user, s["Gala pressed"], -1)
        why = self.relevance(self.user, "why", method="get", story_hash=s["Near plain"].story_hash)
        self.assertEqual((why["tier"], [reason["kind"] for reason in why["reasons"]]), (0, ["nothing"]))

        # apps/relevance/test_moves.py: the builder learns the press; the kept nudge is then older than the profile.
        self.indexed(self.site_)
        self.assertEqual(self.rebuild(self.user), builder.REBUILT)
        self.assertIn("Gala pressed", self.examples(self.user))
        why = self.relevance(self.user, "why", method="get", story_hash=s["Near plain"].story_hash)
        self.assertNotIn("pressed_similar", [reason["kind"] for reason in why["reasons"]])

        # apps/relevance/test_moves.py: the next opening ranks it again in the background from the profile alone, so
        # the press counts once, as what the profile learned.
        self.pages(self.user, self.site_, limit=5)
        queued = self.rankings.call_args.kwargs["kwargs"]
        order.rank_list(**queued)
        relearned = self.kept_of(self.key_, s["Near plain"])["Near plain"]
        self.assertNotIn("M+", relearned)
        forget_scores(self.key_, story_hashes=[s["Near plain"].story_hash])
        fresh = score_stories(self.key_, self.formatted(s["Near plain"]))[s["Near plain"].story_hash]
        self.assertEqual(relearned, scorer._kept_value(fresh))

    def test_a_scoring_that_read_its_generations_before_a_press_keeps_nothing_over_the_nudge(self):
        s = self.stories
        opened = self.open_list(self.user, self.site_, limit=1)
        forget_scores(self.key_, story_hashes=[s["Near plain"].story_hash])
        compute = scorer._compute
        meanwhile = []

        def press_meanwhile(*args, **kwargs):
            computed = compute(*args, **kwargs)
            if not meanwhile:
                meanwhile.append(True)
                # apps/relevance/test_moves.py: another scoring keeps the story, then the press nudges it.
                score_stories(self.key_, self.formatted(s["Near plain"]))
                self.press_in(self.user, opened, s["Gala pressed"], 1)
            return computed

        with patch.object(scorer, "_compute", side_effect=press_meanwhile):
            score_stories(self.key_, self.formatted(s["Near plain"], s["Other plain"]))

        self.assertEqual(
            self.kept_of(self.key_, s["Near plain"])["Near plain"],
            "1|0.0000|M+%d@%s,N|0" % (FULL, s["Gala pressed"].story_hash),
        )


class Test_RelevancePressCost(MovesMixin, TestCase):
    first_ids = COST_IDS

    @contextlib.contextmanager
    def round_trips(self):
        """[[command, ...]] of each Redis round trip that names a key of relevance's while the block runs."""
        trips = []
        execute, execute_command = redis.client.Pipeline.execute, redis.Redis.execute_command

        def named(arguments):
            command = str(arguments[0]).upper()
            # apps/relevance/test_moves.py: a script's first key comes after the script and how many keys it takes.
            return (
                command,
                str(arguments[3 if command.startswith("EVAL") else 1]) if len(arguments) > 1 else "",
            )

        def pipeline_execute(pipeline, *args, **kwargs):
            trip = [named(arguments) for arguments, _ in pipeline.command_stack]
            if any(key.startswith("RLV") for _, key in trip):
                trips.append([command for command, _ in trip])
            return execute(pipeline, *args, **kwargs)

        def command(connection_self, *args, **options):
            name, key = named(args)
            if key.startswith("RLV"):
                trips.append([name])
            return execute_command(connection_self, *args, **options)

        with patch.object(redis.client.Pipeline, "execute", pipeline_execute), patch.object(
            redis.Redis, "execute_command", command
        ):
            yield trips

    def cost(self, user, story, **data):
        client = self.client_for(User.objects.get(pk=user.pk))
        self.asked, self.searches = [], []
        with CaptureQueriesContext(
            connection
        ) as queries, self.mongo_calls() as calls, self.round_trips() as trips:
            answer = self.press(user, story, 1, client=client, **data)
        costs = {
            "sql": [query["sql"].split(" FROM ")[1].split(" ")[0] for query in queries.captured_queries],
            "mongo": calls,
            "redis": trips,
            "embeddings": len(self.asked),
            "searches": len(self.searches),
        }
        # apps/relevance/test_moves.py: after the costs are read, as each request starts the query log again.
        self.pressed(user, story, 0)
        return answer, costs

    def test_a_press_naming_no_list_of_its_own_moves_nothing_and_costs_what_a_press_always_has(self):
        user, site = self.solo["archive"]
        self.unread(user, self.marta)
        stories = self.stories_of(site, ("Pressed", 1, (1.0,), 0), ("Near", 2, (1.0, 0.3), 0))
        opened = self.open_list(user, site, limit=1)
        before = self.ranks(user, opened)
        martas = self.open_list(self.marta, self.harbor, limit=1)
        expired = self.open_list(user, site, limit=1)
        self.r.delete(snapshot_info_key(user.pk, expired["relevance_snapshot"]))

        answer, plain = self.cost(user, stories["Pressed"])
        # apps/relevance/test_moves.py: a press naming no list answers and costs exactly what it always has.
        self.assertEqual(
            {"moved", "moved_count", "relevance_counts", "relevance_hidden", "undone"} & set(answer), set()
        )
        self.assertEqual(plain["redis"], [["ZADD"], ["ZADD"]])
        self.assertEqual(plain["sql"], ['"auth_user"', '"profile_profile"', '"reader_usersubscription"'])
        for case, snapshot in (
            ("another person's", martas["relevance_snapshot"]),
            ("unknown", "0123456789"),
            ("expired", expired["relevance_snapshot"]),
            ("not a snapshot", "newest"),
        ):
            with self.subTest(case=case):
                answer, costs = self.cost(
                    user,
                    stories["Pressed"],
                    snapshot=snapshot,
                    after_story_hash=stories["Pressed"].story_hash,
                )
                self.assertEqual((answer["moved"], answer["moved_count"]), ([], 0))
                self.assertNotIn("relevance_counts", answer)
                self.assertEqual((costs["sql"], costs["mongo"]), (plain["sql"], plain["mongo"]))
                self.assertEqual((costs["embeddings"], costs["searches"]), (0, 0))
                self.assertEqual(len(costs["redis"]), len(plain["redis"]))
                self.assertEqual(costs["redis"][:-1], plain["redis"][:-1])
                self.assertIn(costs["redis"][-1], (["ZADD"], ["ZADD", "EVAL_RO", "HEXISTS"]))
        # apps/relevance/test_moves.py: and the person's own open list, which none of them named, is as it was.
        self.assertEqual(self.ranks(user, opened), before)

    def test_a_press_in_a_list_costs_the_same_whatever_the_lists_size(self):
        costs = {}
        for name, sites, stories_a_site in (("small", 1, 3), ("large", 6, 12)):
            user = self.reader("%s-press" % name, "archive", premium_expire=self.now + self.days(30))
            feeds = [self.site("%s site %s" % (name, number)) for number in range(sites)]
            self.own_folders(user, [feed.pk for feed in feeds])
            self.unread(user)
            pressed = self.embed(self.story(feeds[0], "%s pressed" % name, days_ago=0.1), 1.0)
            for feed in feeds:
                for number in range(stories_a_site):
                    story = self.story(feed, "%s %s %s" % (name, feed.pk, number), days_ago=1 + number)
                    self.embed(
                        story, 1.0, 0.3 if number % 3 == 0 else 0.0, offset=0 if number % 2 == 0 else 50
                    )
            opened = self.open_list(user, *feeds, limit=1)
            self.assertEqual(self.titles(opened["stories"]), ["%s pressed" % name])
            answer, costs[name] = self.cost(
                user, pressed, snapshot=opened["relevance_snapshot"], after_story_hash=pressed.story_hash
            )
            self.assertGreater(answer["moved_count"], 0)
        for kind in ("sql", "mongo", "embeddings", "searches"):
            self.assertEqual(costs["small"][kind], costs["large"][kind], kind)
        self.assertEqual(costs["small"]["redis"], costs["large"]["redis"])
        # apps/relevance/test_moves.py: the press as it always was; the rebuild's request beside the snapshot's read
        # and the record's check; one find of the presses among the similar stories; the embedding and the search;
        # then the one script.
        self.assertEqual(costs["large"]["redis"][-2:], [["ZADD", "EVAL_RO", "HEXISTS"], ["EVAL"]])
        self.assertEqual(
            costs["large"]["mongo"],
            [
                ("stories", "find"),
                ("relevance_profile", "update_one"),
                ("relevance_feedback", "update_one"),
                ("relevance_feedback", "find"),
            ],
        )
        self.assertEqual((costs["large"]["embeddings"], costs["large"]["searches"]), (1, 1))
        self.assertEqual(
            costs["large"]["sql"], ['"auth_user"', '"profile_profile"', '"reader_usersubscription"']
        )


class Test_RelevancePressForgotten(MovesMixin, TestCase):
    first_ids = RESET_IDS

    def test_a_reset_or_deleting_the_account_forgets_what_its_presses_moved_and_an_undo_after_moves_nothing(
        self,
    ):
        user, site = self.solo["archive"]
        self.unread(user)
        stories = self.stories_of(site, ("Pressed", 1, (1.0,), 0), ("Near", 2, (1.0, 0.3), 0))
        key = self.key(user)
        opened = self.open_list(user, site, limit=1)
        pressed = self.press_in(user, opened, stories["Pressed"], 1)
        self.assertEqual(self.moved(pressed), [("Near", 0)])
        self.assertTrue(self.r.exists(press_moves_key(*key)))

        reset = self.relevance(user, "reset", scope="personal", confirm="reset")
        self.assertEqual(reset["code"], 1)
        self.assertFalse(self.r.exists(press_moves_key(*key)))
        self.assertIsNone(self.kept_of(key, stories["Near"])["Near"])
        undone = self.undo(user, stories["Pressed"], pressed, 0)
        self.assertEqual((undone["undone"], undone["moved"]), (False, []))

        opened = self.open_list(user, site, limit=1)
        self.press_in(user, opened, stories["Pressed"], 1)
        self.assertTrue(self.r.exists(press_moves_key(*key)))
        delete_account_relevance(user.pk)
        self.assertFalse(self.r.exists(press_moves_key(*key)))


class Test_RelevancePressMeasure(MovesMixin, TestCase):
    first_ids = MEASURE_IDS

    def test_the_measure_prints_what_a_press_would_move_writing_nothing_unless_told(self):
        user, site = self.solo["archive"]
        self.unread(user)
        stories = self.stories_of(
            site, ("Pressed", 1, (1.0,), 0), ("Near", 2, (1.0, 0.3), 0), ("Far", 3, (1.0,), 100)
        )
        key = self.key(user)
        opened = self.open_list(user, site, limit=1)
        before = (self.ranks(user, opened), self.kept_of(key, *stories.values()))
        arguments = [
            user.username,
            "--press",
            stories["Pressed"].story_hash,
            "--snapshot",
            opened["relevance_snapshot"],
            "--after",
            stories["Pressed"].story_hash,
        ]

        with self.mongo_calls() as calls, self.redis_commands() as commands:
            printed = self.measured(*arguments)

        self.assertIn("dry run, nothing written", printed)
        self.assertIn("alike enough to nudge: 1", printed)
        self.assertIn("Near", printed)
        self.assertIn(
            "kept 0|0.0000|N|0 -> 1|0.0000|M+%d@%s,N|0" % (FULL, stories["Pressed"].story_hash), printed
        )
        self.assertIn("moves from Neutral", printed)
        self.assertEqual([call for call in calls if call[1] in MONGO_WRITES], [])
        self.assertEqual(
            [command for command in commands if command[0] not in REDIS_READS | {"EVAL_RO", "HEXISTS"}], []
        )
        self.assertEqual((self.ranks(user, opened), self.kept_of(key, *stories.values())), before)

        printed = self.measured(*arguments, "--write")
        self.assertNotIn("dry run", printed)
        self.assertNotEqual(self.ranks(user, opened), before[0])
        self.assertEqual(
            MRelevanceFeedback.objects(story_hash=stories["Pressed"].story_hash).first().value, 1
        )

    def measured(self, *arguments):
        out = io.StringIO()
        call_command(relevance_measure.Command(), *arguments, stdout=out)
        return out.getvalue()
