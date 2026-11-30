"""The relevance counters (apps/relevance/metrics.py): each rises once for each thing it counts, where the reader learns
of it, by group where a story has one, and no label carries a story, a site or an account."""

from django.test import TestCase
from prometheus_client import REGISTRY

from apps.relevance.models import add_relevance_account
from apps.relevance.test_order import OrderMixin

# apps/relevance/test_metrics.py: this class's own block of account, site and team ids.
COUNTER_IDS = (("auth_user", 918300), ("feeds", 991008300), ("team_team", 918300))
# apps/relevance/test_metrics.py: the counters, by the name each sample is exported under.
SAMPLES = {
    "newsblur_relevance_stories_total": ("event", "group"),
    "newsblur_relevance_actions_total": ("action",),
    "newsblur_relevance_lists_opened_total": ("order",),
}
# apps/relevance/test_metrics.py: the groups these tests' stories land in, by what decides them.
GROUP_LABELS = {"top": "2", "plain": "0", "bottom": "-2"}


class Test_RelevanceCounters(OrderMixin, TestCase):
    first_ids = COUNTER_IDS

    def counted(self):
        """{(sample name, (label values...)): value} of every relevance counter sample exported now."""
        counted = {}
        for metric in REGISTRY.collect():
            for sample in metric.samples:
                if sample.name in SAMPLES:
                    counted[(sample.name, tuple(sorted(sample.labels.items())))] = sample.value
        return counted

    def risen(self, before):
        """{(sample name, ((label, value), ...)): how far it rose} since before, for those that rose."""
        after = self.counted()
        return {
            name: value - before.get(name, 0) for name, value in after.items() if value != before.get(name, 0)
        }

    def stories(self, event, **groups):
        """{(sample name, labels): count} of a story counter's samples for these groups (GROUP_LABELS)."""
        return {
            ("newsblur_relevance_stories_total", (("event", event), ("group", GROUP_LABELS[group]))): count
            for group, count in groups.items()
        }

    def assert_named_by_what_happened(self, user, site, *stories):
        """Every relevance counter sample exported names what happened and, for a story, its group, and nothing else:
        no story, site or account."""
        for (name, labels), _ in self.counted().items():
            with self.subTest(sample=name, labels=labels):
                self.assertEqual(tuple(label for label, _ in labels), SAMPLES[name])
                values = set(dict(labels).values())
                if name == "newsblur_relevance_stories_total":
                    self.assertIn(dict(labels)["group"], {"2", "1", "0", "-1", "-2"})
                named = {str(user.pk), str(site.pk)} | {story.story_hash for story in stories}
                self.assertFalse(values & named)

    def test_shown_opened_and_long_read_stories_rise_once_each_in_their_group_and_lists_by_order(self):
        user, site = self.solo["archive"]
        add_relevance_account(user.pk)
        gala, plain, crime = (
            self.story(site, title) for title in ("Gala night", "Plain news", "Crime watch")
        )
        self.train_title(user, site, "Gala", 1)
        self.train_title(user, site, "Crime", -1)
        self.unread(user)
        opened = ("newsblur_relevance_lists_opened_total", (("order", "relevance"),))
        by_date = ("newsblur_relevance_lists_opened_total", (("order", "date"),))

        # apps/relevance/test_metrics.py: the first page of a list in relevance order shows its stories in their
        # groups and counts one list opened; the next page counts its own stories and no opening.
        before = self.counted()
        first = self.open_list(user, site, limit=2)
        self.assertEqual([story["relevance_tier"] for story in first["stories"]], [2, 0])
        self.assert_named_by_what_happened(user, site, gala, plain, crime)
        self.assertEqual(self.risen(before), {**self.stories("shown", top=1, plain=1), opened: 1})
        before = self.counted()
        self.open_list(
            user,
            site,
            limit=2,
            relevance_snapshot=first["relevance_snapshot"],
            relevance_cursor=first["relevance_cursor"],
        )
        self.assertEqual(self.risen(before), self.stories("shown", bottom=1))

        # apps/relevance/test_metrics.py: opening the same list by date counts a list in date order and no story.
        before = self.counted()
        self.river(user, site)
        self.river(user, site, page=2)
        self.assertEqual(self.risen(before), {by_date: 1})
        # apps/relevance/test_metrics.py: and an account without relevance counts nothing either way.
        premium, premium_site = self.solo["premium"]
        before = self.counted()
        self.river(premium, premium_site)
        self.river(premium, premium_site, order="relevance")
        self.assertEqual(self.risen(before), {})

        # apps/relevance/test_metrics.py: reading out of the list counts each story opened in its group, and a read of
        # 30 seconds or more a long read too, once: the same reads sent again count nothing, and a story the list
        # doesn't hold nothing at all.
        late = self.story(site, "Late arrival")
        before = self.counted()
        self.read(user, (gala, 12), (crime, 45), (late, 50))
        self.assertEqual(
            self.risen(before),
            {**self.stories("opened", top=1, bottom=1), **self.stories("read_long", bottom=1)},
        )
        before = self.counted()
        self.read(user, (gala, 12), (crime, 45))
        self.assertEqual(self.risen(before), {})
        before = self.counted()
        self.read(user, (gala, 40))
        self.assertEqual(self.risen(before), self.stories("read_long", top=1))
        self.assert_named_by_what_happened(user, site, gala, plain, crime, late)

    def test_presses_undo_why_and_reset_each_count_once_and_nothing_names_who_made_them(self):
        user, site = self.solo["archive"]
        add_relevance_account(user.pk)
        story = self.story(site, "Plain news")

        def action(name):
            return {("newsblur_relevance_actions_total", (("action", name),)): 1}

        for value, name in ((1, "more"), (-1, "less"), (0, "clear")):
            before = self.counted()
            self.pressed(user, story, value)
            self.assertEqual(self.risen(before), action(name))
        before = self.counted()
        self.assertEqual(self.press(user, story, 0, undo_moved="1")["code"], 1)
        self.assertEqual(self.risen(before), action("undo"))

        before = self.counted()
        self.assertEqual(self.relevance(user, "why", method="get", story_hash=story.story_hash)["code"], 1)
        self.assertEqual(self.relevance(user, "why", method="get", story_hash="nothing")["code"], -1)
        self.assertEqual(self.risen(before), action("why"))

        before = self.counted()
        self.assertEqual(self.relevance(user, "reset", scope="personal", confirm="no")["code"], -1)
        self.assertEqual(self.relevance(user, "reset", scope="personal", confirm="reset")["code"], 1)
        self.assertEqual(self.risen(before), action("reset"))

        self.assert_named_by_what_happened(user, site, story)
