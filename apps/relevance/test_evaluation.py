"""Measuring the relevance order on an account's own reading (apps/relevance/evaluation.py, relevance_measure
--evaluate): the stories it opened, read long, saved, pressed and left unread fall in the groups the current constants
and each alternative give them, each placed without what it taught, scored per setting, and nothing is written."""

import datetime
import io
import json

from django.core.management import call_command
from django.test import TestCase

from apps.relevance.models import SCOPE_PERSONAL, MRelevanceSignal
from apps.relevance.test_access import MONGO_WRITES, REDIS_READS
from apps.relevance.test_scorer import ScorerMixin

# apps/relevance/test_evaluation.py: this class's own block of account, site and team ids.
MEASURE_IDS = (("auth_user", 918400), ("feeds", 991008400), ("team_team", 918400))


class Test_RelevanceEvaluation(ScorerMixin, TestCase):
    first_ids = MEASURE_IDS

    def reading(self, user, story, kind, seconds):
        """What relevance collected of the person opening (open) or reading (read) a story."""
        MRelevanceSignal.objects.create(
            account_id=user.pk,
            scope=SCOPE_PERSONAL,
            user_id=user.pk,
            story_hash=story.story_hash,
            kind=kind,
            seconds=seconds,
            date=datetime.datetime.utcnow(),
        )

    def measured(self, user, *options):
        out = io.StringIO()
        call_command("relevance_measure", user.username, "--evaluate", *options, stdout=out)
        return out.getvalue()

    def test_a_hand_built_history_falls_in_its_groups_per_setting_with_its_score_and_nothing_is_written(self):
        user = self.reader("measured", "archive", premium_expire=self.now + self.days(30))
        site = self.site("paper")
        self.own_folders(user, [site.pk])
        self.indexed(site)
        titles = (
            "Gala opened",
            "Gala read long",
            "Gala left",
            "Gala pressed less",
            "Crime left",
            "Crime saved",
            "Plain opened",
            "Plain pressed more",
            "Plain left",
        )
        stories = {title: self.story(site, title) for title in titles}
        self.train_title(user, site, "Gala", 1)
        self.train_title(user, site, "Crime", -1)
        self.reading(user, stories["Gala opened"], "open", 10)
        self.reading(user, stories["Gala read long"], "read", 45)
        self.reading(user, stories["Plain opened"], "open", 8)
        self.save(user, stories["Crime saved"])
        self.press_document(user, SCOPE_PERSONAL, user, stories["Gala pressed less"].story_hash, value=-1)
        self.press_document(user, SCOPE_PERSONAL, user, stories["Plain pressed more"].story_hash, value=1)
        # apps/relevance/test_evaluation.py: the story left unread is like the one pressed More, at a cosine of 0.6:
        # nudged a third of the way by the current thresholds and all the way by the alternative's.
        self.embed(stories["Plain pressed more"], 1.0, offset=10)
        self.embed(stories["Plain left"], 1.0, 1.333, offset=10)
        self.embed(stories["Gala pressed less"], 1.0, offset=60)

        with self.redis_commands() as commands, self.mongo_calls() as calls:
            report = json.loads(self.measured(user, "--json", "--alternative", "nudge=0.3,0.5"))

        self.assertEqual(
            [command for command in commands if command[0] not in REDIS_READS],
            [],
        )
        self.assertEqual([call for call in calls if call[1] in MONGO_WRITES], [])
        self.assertEqual(
            report["stories"],
            {"opened": 3, "read_30s": 1, "saved": 1, "shared": 0, "more": 1, "less": 1, "unread": 3},
        )
        current, nudged = report["settings"]
        self.assertEqual(
            current["groups"],
            {
                "opened": {"2": 2, "1": 0, "0": 1, "-1": 0, "-2": 0},
                "read_30s": {"2": 1, "1": 0, "0": 0, "-1": 0, "-2": 0},
                "saved": {"2": 0, "1": 0, "0": 0, "-1": 0, "-2": 1},
                "shared": {"2": 0, "1": 0, "0": 0, "-1": 0, "-2": 0},
                "more": {"2": 0, "1": 0, "0": 1, "-1": 0, "-2": 0},
                "less": {"2": 1, "1": 0, "0": 0, "-1": 0, "-2": 0},
                "unread": {"2": 1, "1": 0, "0": 1, "-1": 0, "-2": 1},
            },
        )
        less = stories["Gala pressed less"].story_hash
        self.assertEqual(
            (current["score"], current["less_in_top_stories"]),
            (
                {
                    "opened_top": 0.6667,
                    "unread_top": 0.3333,
                    "lift": 2.0,
                    "less_in_top": 1,
                    "more_in_bottom": 0,
                },
                [less],
            ),
        )
        self.assertEqual(nudged["name"], "nudge=0.3,0.5")
        self.assertEqual(nudged["groups"]["unread"], {"2": 1, "1": 1, "0": 0, "-1": 0, "-2": 1})
        self.assertEqual(nudged["score"]["lift"], 1.0)

        # apps/relevance/test_evaluation.py: the table names stories by hash, and by title only when asked.
        table = self.measured(user)
        self.assertIn("pressed Less, in the top two: %s" % less, table)
        self.assertNotIn("Gala pressed less", table)
        self.assertIn("Gala pressed less", self.measured(user, "--titles"))
