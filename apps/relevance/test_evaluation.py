"""Measuring the relevance order on an account's own reading (apps/relevance/evaluation.py, relevance_measure
--evaluate): the stories it opened, read long, saved, pressed and left unread fall in the groups the current constants
and each alternative give them, each placed without what it taught, scored per setting, and nothing is written."""

import datetime
import io
import json
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase

from apps.reader.models import RUserUnreadStory, UserSubscription
from apps.relevance import evaluation
from apps.relevance.models import SCOPE_PERSONAL, MRelevanceSignal
from apps.relevance.test_access import MONGO_WRITES, REDIS_READS
from apps.relevance.test_scorer import ScorerMixin

# apps/relevance/test_evaluation.py: this class's own block of account, site and team ids.
MEASURE_IDS = (("auth_user", 918400), ("feeds", 991008400), ("team_team", 918400))


class Test_RelevanceEvaluation(ScorerMixin, TestCase):
    first_ids = MEASURE_IDS

    def reading(self, user, story, kind, seconds, hours_ago=0):
        """What relevance collected of the person opening (open) or reading (read) a story, hours_ago."""
        MRelevanceSignal.objects.create(
            account_id=user.pk,
            scope=SCOPE_PERSONAL,
            user_id=user.pk,
            story_hash=story.story_hash,
            kind=kind,
            seconds=seconds,
            date=datetime.datetime.utcnow() - datetime.timedelta(hours=hours_ago),
        )

    def measured_json(self, user, *options):
        return json.loads(self.measured(user, "--json", *options))

    def measured_account(self, name):
        """A Premium Archive account following one site of its own, indexed for discovery."""
        user = self.reader(name, "archive", premium_expire=self.now + self.days(30))
        site = self.site("%s-site" % name)
        self.own_folders(user, [site.pk])
        self.indexed(site)
        return user, site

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

    def test_a_press_places_only_the_stories_it_came_before_each_at_its_own_moment(self):
        user, site = self.measured_account("moments")
        stories = {
            title: self.story(site, title)
            for title in (
                "Plain pressed more",
                "Plain opened before the press",
                "Plain opened after the press",
            )
        }
        # apps/relevance/test_evaluation.py: the two opened stories are as like the pressed one as the first test's
        # unread story, nudged all the way by the alternative's thresholds when the press came before.
        self.embed(stories["Plain pressed more"], 1.0, offset=10)
        for title in ("Plain opened before the press", "Plain opened after the press"):
            self.embed(stories[title], 1.0, 1.333, offset=10)
        self.press_document(
            user,
            SCOPE_PERSONAL,
            user,
            stories["Plain pressed more"].story_hash,
            value=1,
            updated_date=datetime.datetime.utcnow() - datetime.timedelta(hours=2),
        )
        self.reading(user, stories["Plain opened before the press"], "open", 10, hours_ago=3)
        self.reading(user, stories["Plain opened after the press"], "open", 10, hours_ago=1)

        report = self.measured_json(user, "--alternative", "nudge=0.3,0.5")

        current, nudged = report["settings"]
        self.assertEqual(current["groups"]["opened"], {"2": 0, "1": 0, "0": 2, "-1": 0, "-2": 0})
        self.assertEqual(nudged["groups"]["opened"], {"2": 0, "1": 1, "0": 1, "-1": 0, "-2": 0})
        self.assertEqual(nudged["groups"]["more"], {"2": 0, "1": 0, "0": 1, "-1": 0, "-2": 0})

    def test_a_story_engaged_with_on_a_busy_site_is_measured_and_only_the_unread_sample_keeps_to_the_newest(
        self,
    ):
        user, site = self.measured_account("busy")
        opened = self.story(site, "Older opened", days_ago=5)
        saved = self.story(site, "Older saved", days_ago=5)
        for title in ("Newer one", "Newer two", "Newer three"):
            self.story(site, title, days_ago=1)
        self.reading(user, opened, "open", 10)
        self.save(user, saved)

        with patch.object(evaluation, "UNREAD_PER_SITE", 2):
            report = self.measured_json(user)

        self.assertEqual(
            report["stories"],
            {"opened": 1, "read_30s": 0, "saved": 1, "shared": 0, "more": 0, "less": 0, "unread": 2},
        )

    def test_the_unread_sample_is_what_the_reader_counts_unread_after_a_site_marked_read_and_a_story_marked_unread(
        self,
    ):
        user, site = self.measured_account("bulk")
        for title in ("Before the bulk read", "Before the bulk read too"):
            self.story(site, title, days_ago=3)
        self.story(site, "After the bulk read", days_ago=1)
        again = self.story(site, "Crime read and unread again", days_ago=1)
        self.train_title(user, site, "After", 1)
        self.train_title(user, site, "Crime", -1)
        # apps/relevance/test_evaluation.py: the site marked read two days ago, and one story read, then marked unread.
        UserSubscription.objects.filter(user=user, feed=site).update(
            mark_read_date=datetime.datetime.utcnow() - datetime.timedelta(days=2)
        )
        self.relevance_redis.sadd("RS:%s:%s" % (user.pk, site.pk), again.story_hash)
        RUserUnreadStory.mark_unread(user.pk, again.story_hash, again.story_date)

        with self.redis_commands() as commands, self.mongo_calls() as calls:
            report = self.measured_json(user)

        self.assertEqual(
            report["settings"][0]["groups"]["unread"], {"2": 1, "1": 0, "0": 0, "-1": 0, "-2": 1}
        )
        self.assertEqual([command for command in commands if command[0] not in REDIS_READS], [])
        self.assertEqual([call for call in calls if call[1] in MONGO_WRITES], [])
