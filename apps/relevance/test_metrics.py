"""The relevance counters (apps/relevance/metrics.py): each rises once for each thing it counts, where the reader learns
of it, by group where a story has one, and no label carries a story, a site or an account."""

from unittest.mock import patch

from django.test import TestCase
from prometheus_client import REGISTRY

from apps.relevance import metrics, order
from apps.relevance.models import (
    add_relevance_account,
    snapshot_info_key,
    snapshot_key,
    snapshots_key,
)
from apps.relevance.test_order import OrderMixin

# apps/relevance/test_metrics.py: each class's own block of account, site and team ids.
COUNTER_IDS = (("auth_user", 918300), ("feeds", 991008300), ("team_team", 918300))
BOUNDS_IDS = (("auth_user", 918600), ("feeds", 991008600), ("team_team", 918600))
# apps/relevance/test_metrics.py: the counters, by the name each sample is exported under.
SAMPLES = {
    "newsblur_relevance_stories_total": ("event", "group"),
    "newsblur_relevance_actions_total": ("action",),
    "newsblur_relevance_lists_opened_total": ("order",),
}
# apps/relevance/test_metrics.py: the groups these tests' stories land in, by what decides them.
GROUP_LABELS = {"top": "2", "plain": "0", "bottom": "-2"}


class CountersMixin(OrderMixin):
    """apps/relevance/test_metrics.py: the counters as exported, read before and after what each test does."""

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

    def read(self, user, *read_times, **marked):
        """Reads sent as the clients send them, with the account counted among those using relevance again first,
        since other test runs sharing this Redis take test accounts out of that set."""
        add_relevance_account(user.pk)
        return super().read(user, *read_times, **marked)


class Test_RelevanceCounters(CountersMixin, TestCase):
    first_ids = COUNTER_IDS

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
        # apps/relevance/test_metrics.py: a story the list holds but hasn't served the person, read from elsewhere,
        # counts nothing: a list counts a story opened only once it counted it shown.
        before = self.counted()
        self.read(user, (crime, 45))
        self.assertEqual(self.risen(before), {})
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


class Test_RelevanceCountingBounds(CountersMixin, TestCase):
    first_ids = BOUNDS_IDS

    def setUp(self):
        super().setUp()
        self.user = self.reader("bounds", "archive", premium_expire=self.now + self.days(30))
        self.sites = [self.site("bounds-%s" % number) for number in range(4)]
        self.own_folders(self.user, [site.pk for site in self.sites])
        self.stories = [self.story(site, "Story of %s" % site.feed_title) for site in self.sites]
        add_relevance_account(self.user.pk)
        self.unread(self.user)

    def snapshots(self):
        return self.relevance_redis.zrange(snapshots_key(self.user.pk), 0, -1)

    def test_a_persons_snapshot_set_keeps_only_lists_that_live_and_at_most_its_bound(self):
        with patch.object(order, "SNAPSHOTS_KEPT", 2):
            first, second, third = (self.open_list(self.user, site) for site in self.sites[:3])
            # apps/relevance/test_metrics.py: the oldest beyond the bound is gone, and its list asks for a refresh.
            self.assertEqual(
                set(self.snapshots()), {second["relevance_snapshot"], third["relevance_snapshot"]}
            )
            later = self.open_list(
                self.user,
                self.sites[0],
                relevance_snapshot=first["relevance_snapshot"],
                relevance_cursor="%s:%s" % (order.TIER_SPAN * 2, self.stories[0].story_hash),
            )
            self.assertEqual((later["code"], later["relevance_reason"]), (-1, "snapshot_expired"))
            # apps/relevance/test_metrics.py: a list that ended, the newest here, is dropped at the next opening and
            # takes no place, so the live one before it stays.
            ended = third["relevance_snapshot"]
            self.relevance_redis.delete(
                snapshot_key(self.user.pk, ended), snapshot_info_key(self.user.pk, ended)
            )
            fourth = self.open_list(self.user, self.sites[3])
            self.assertEqual(
                set(self.snapshots()), {second["relevance_snapshot"], fourth["relevance_snapshot"]}
            )
            self.assertTrue(
                self.relevance_redis.exists(snapshot_info_key(self.user.pk, second["relevance_snapshot"]))
            )

    def test_a_read_is_looked_for_in_the_newest_lists_only_and_in_a_bounded_batch(self):
        self.open_list(self.user, self.sites[0])
        self.open_list(self.user, self.sites[1], self.sites[2])
        opened = ("newsblur_relevance_stories_total", (("event", "opened"), ("group", "0")))

        with patch.object(metrics, "OPENED_LISTS", 1):
            # apps/relevance/test_metrics.py: a story only an older list served counts nothing.
            before = self.counted()
            self.read(self.user, (self.stories[0], 10))
            self.assertEqual(self.risen(before), {})
            before = self.counted()
            self.read(self.user, (self.stories[1], 10))
            self.assertEqual(self.risen(before), {opened: 1})
        with patch.object(metrics, "OPENED_STORIES", 1):
            # apps/relevance/test_metrics.py: of a request's reads, only the first are looked for.
            before = self.counted()
            self.read(self.user, (self.stories[0], 10), (self.stories[2], 10))
            self.assertEqual(self.risen(before), {opened: 1})
