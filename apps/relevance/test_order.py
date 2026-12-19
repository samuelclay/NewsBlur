"""The relevance order (apps/relevance/order.py): a list opened with order=relevance in five groups, newest first
inside each, paged by cursor from a snapshot, with each group's count, nothing hidden, each story ranked by the
profile that ranks its site, and an account without the plan served Newest first."""

import contextlib
import datetime
import time
from unittest.mock import patch

import redis
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.profile.models import Profile
from apps.reader.models import RUserUnreadStory, UserSubscription
from apps.relevance import order
from apps.relevance.models import (
    MRelevanceProfile,
    add_relevance_account,
    date_copy_key,
    delete_account_relevance,
    scores_key,
    snapshot_info_key,
    snapshot_key,
    snapshots_key,
)
from apps.relevance.scorer import forget_scores
from apps.relevance.test_scorer import ScorerMixin
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.search.models import MUserSearch
from apps.team.models import Team, TeamFolderMember

# apps/relevance/test_order.py: each class's own block of account, site and team ids.
ORDER_IDS = (("auth_user", 914000), ("feeds", 991004000), ("team_team", 914000))
PAGING_IDS = (("auth_user", 914100), ("feeds", 991004100), ("team_team", 914100))
TEAM_IDS = (("auth_user", 914200), ("feeds", 991004200), ("team_team", 914200))
LIMIT_IDS = (("auth_user", 914300), ("feeds", 991004300), ("team_team", 914300))
FILTER_IDS = (("auth_user", 914400), ("feeds", 991004400), ("team_team", 914400))
COST_IDS = (("auth_user", 914500), ("feeds", 991004500), ("team_team", 914500))
GATE_IDS = (("auth_user", 914600), ("feeds", 991004600), ("team_team", 914600))
LOST_IDS = (("auth_user", 924000), ("feeds", 992004000), ("team_team", 924000))
TAKEN_OFF_IDS = (("auth_user", 924100), ("feeds", 992004100), ("team_team", 924100))
DATED_IDS = (("auth_user", 924200), ("feeds", 992004200), ("team_team", 924200))
CANDIDATE_IDS = (("auth_user", 924700), ("feeds", 992004700), ("team_team", 924700))
LEARNING_IDS = (("auth_user", 924900), ("feeds", 992004900), ("team_team", 924900))
# apps/relevance/test_order.py: a script, put in place of SCRIPT, run with every redis.call it makes noted
# with the size of its reply, or the reply itself when that is a number, and the notes answered beside its own
# reply.
RECORDING_SCRIPT = """
local calls, server = {}, redis
local redis = {
  call = function(...)
    local reply = server.call(...)
    local call = {...}
    call[#call + 1] = type(reply) == 'table' and #reply or reply
    calls[#calls + 1] = call
    return reply
  end,
}
local function script()
SCRIPT
end
return {script(), calls}
"""


class OrderMixin(ScorerMixin):
    """apps/relevance/test_order.py: RelevanceMixin's team and accounts (apps/relevance/test_access.py), in an id
    block of each class's own, opening lists in relevance order through the river."""

    first_ids = ORDER_IDS

    def setUp(self):
        super().setUp()
        from apps.relevance.tasks import RankRelevanceList, StartRelevance

        # apps/relevance/test_order.py: what an opening queues is recorded here and never reaches a broker.
        self.rankings = self.patch(RankRelevanceList, "apply_async")
        self.startings = self.patch(StartRelevance, "apply_async")

    def unread(self, *users):
        """Every subscription of these accounts counted as holding unread stories, as a recount leaves them."""
        UserSubscription.objects.filter(user__in=users).update(
            unread_count_neutral=1, needs_unread_recalc=True
        )

    def open_list(self, user, *feeds, **params):
        params.setdefault("order", "relevance")
        return self.river(user, *feeds, **params)

    def pages(self, user, *feeds, **params):
        """Every page of a list in relevance order, following each page's cursor, as [answer]."""
        answers = [self.open_list(user, *feeds, **params)]
        while answers[-1].get("relevance_cursor"):
            self.assertLess(len(answers), 40)
            answers.append(
                self.open_list(
                    user,
                    *feeds,
                    relevance_snapshot=answers[0]["relevance_snapshot"],
                    relevance_cursor=answers[-1]["relevance_cursor"],
                    **params,
                )
            )
        return answers

    def listed(self, answers):
        """[(title, tier)] of every story of these pages, in order."""
        return [
            (story["story_title"], story["relevance_tier"])
            for answer in answers
            for story in answer["stories"]
        ]

    def tiers_of(self, answers):
        return {title: tier for title, tier in self.listed(answers)}


class Test_RelevanceOrder(OrderMixin, TestCase):
    first_ids = ORDER_IDS

    def test_a_list_comes_in_five_groups_newest_first_inside_each_every_story_once_across_its_pages(self):
        user, site = self.solo["archive"]
        second = self.site("second")
        self.own_folders(user, [site.pk, second.pk])
        self.unread(user)
        stories = {
            title: self.story(feed, title, days_ago=days)
            for title, feed, days in (
                ("Gala night", site, 1),
                ("Second plain", second, 0.5),
                ("Plain one", site, 1.5),
                ("Harbor crime", site, 2),
                ("Plain two", site, 2.5),
                ("Gala dinner", site, 3),
                ("Second pressed", second, 3.5),
                ("Gossip column", site, 4),
                ("Rescued gossip", site, 5),
                ("Dull gala", site, 6),
            )
        }
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "crime", -1)
        self.train_title(user, site, "gossip", -2)
        # apps/relevance/test_order.py: the whole second site is disliked, which hides its stories in Newest first and
        # sets no tier.
        self.train_site(user, second, -1)
        self.pressed(user, stories["Rescued gossip"], 1)
        self.pressed(user, stories["Dull gala"], -1)
        self.pressed(user, stories["Second pressed"], -1)

        answers = self.pages(user, site, second, limit=2, include_hidden="false")

        self.assertEqual(
            self.listed(answers),
            [
                ("Gala night", 2),
                ("Gala dinner", 2),
                ("Rescued gossip", 2),
                ("Second plain", 0),
                ("Plain one", 0),
                ("Plain two", 0),
                ("Harbor crime", -2),
                ("Second pressed", -2),
                ("Gossip column", -2),
                ("Dull gala", -2),
            ],
        )
        self.assertEqual([len(answer["stories"]) for answer in answers], [2, 2, 2, 2, 2])
        self.assertEqual(
            {answer["relevance_snapshot"] for answer in answers}, {answers[0]["relevance_snapshot"]}
        )
        for answer in answers:
            self.assertEqual(answer["order"], "relevance")
            self.assertEqual(answer["hidden_stories_removed"], 0)
            self.assertEqual(answer["relevance_counts"], {"2": 3, "1": 0, "0": 3, "-1": 0, "-2": 4})
            # apps/relevance/test_order.py: Harbor crime and Gossip column by their own training, Second pressed by its
            # site's; Dull gala's own training likes it.
            self.assertEqual(answer["relevance_hidden"], 3)
            self.assertFalse(answer["relevance_older"])
        self.assertEqual([answer["has_more"] for answer in answers], [True] * 4 + [False])
        # apps/relevance/test_order.py: each row keeps its training score for its colour, the ones training hides too.
        scores = {story["story_title"]: story["score"] for answer in answers for story in answer["stories"]}
        self.assertEqual(
            {
                title: scores[title]
                for title in ("Second plain", "Harbor crime", "Gossip column", "Rescued gossip")
            },
            {"Second plain": -1, "Harbor crime": -1, "Gossip column": -2, "Rescued gossip": -2},
        )
        ranks = [story["relevance_rank"] for answer in answers for story in answer["stories"]]
        self.assertEqual(ranks, sorted(ranks, reverse=True))
        self.assertEqual(len(set(ranks)), 10)


class Test_RelevancePaging(OrderMixin, TestCase):
    first_ids = PAGING_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)
        self.train_title(self.user, self.site_, "gala", 1)
        self.train_title(self.user, self.site_, "crime", -1)
        for title, days in (
            ("Gala one", 1),
            ("Gala two", 2),
            ("Plain one", 1.5),
            ("Plain two", 2.5),
            ("Plain three", 3.5),
            ("Crime one", 0.5),
            ("Crime two", 4),
        ):
            self.story(self.site_, title, days_ago=days)

    def page(self, first, cursor_from=None, **params):
        return self.open_list(
            self.user,
            self.site_,
            relevance_snapshot=first["relevance_snapshot"],
            relevance_cursor=(cursor_from or first)["relevance_cursor"],
            **params,
        )

    def titles_of(self, answer):
        return [story["story_title"] for story in answer["stories"]]

    def test_a_story_that_arrives_above_the_cursor_neither_shifts_nor_repeats_the_next_page(self):
        first = self.open_list(self.user, self.site_, limit=2)
        self.assertEqual(self.titles_of(first), ["Gala one", "Gala two"])

        # apps/relevance/test_order.py: newer stories arrive in every tier above the reader, and one below.
        for title, days in (("Gala new", 0.1), ("Plain new", 0.2), ("Crime new", 0.3), ("Plain old", 9)):
            self.story(self.site_, title, days_ago=days)

        second = self.page(first, limit=2)
        third = self.page(first, cursor_from=second, limit=2)
        fourth = self.page(first, cursor_from=third, limit=2)
        self.assertEqual(self.titles_of(second), ["Plain one", "Plain two"])
        self.assertEqual(self.titles_of(third), ["Plain three", "Crime one"])
        self.assertEqual(self.titles_of(fourth), ["Crime two"])
        self.assertFalse(fourth["has_more"])
        self.assertIsNone(fourth["relevance_cursor"])
        # apps/relevance/test_order.py: the next opening is a new snapshot, which ranks them all.
        reopened = self.pages(self.user, self.site_, limit=4)
        self.assertNotEqual(reopened[0]["relevance_snapshot"], first["relevance_snapshot"])
        self.assertEqual(len(self.listed(reopened)), 11)

    def test_collapsed_groups_are_skipped_and_one_can_be_paged_on_its_own(self):
        open_ends = self.pages(self.user, self.site_, limit=2, relevance_tiers="2,-2")
        self.assertEqual(
            self.listed(open_ends),
            [("Gala one", 2), ("Gala two", 2), ("Crime one", -2), ("Crime two", -2)],
        )
        # apps/relevance/test_order.py: the counts are every group's, collapsed ones too.
        self.assertEqual(open_ends[0]["relevance_counts"], {"2": 2, "1": 0, "0": 3, "-1": 0, "-2": 2})

        snapshot = open_ends[0]["relevance_snapshot"]
        neutral = [
            self.open_list(self.user, self.site_, limit=2, relevance_snapshot=snapshot, relevance_tiers="0")
        ]
        neutral.append(
            self.open_list(
                self.user,
                self.site_,
                limit=2,
                relevance_snapshot=snapshot,
                relevance_tiers="0",
                relevance_cursor=neutral[0]["relevance_cursor"],
            )
        )
        self.assertEqual(self.listed(neutral), [("Plain one", 0), ("Plain two", 0), ("Plain three", 0)])
        self.assertIsNone(neutral[1]["relevance_cursor"])

    def test_stories_that_share_a_rank_are_each_listed_once_in_the_order_of_their_hashes(self):
        # apps/relevance/test_order.py: three plain stories at one second, and ranks without the hash's part, so all
        # three share one rank.
        stories = [self.story(self.site_, "Tied %s" % number, days_ago=6) for number in range(3)]
        timestamp = self.r.zscore("zF:%s" % self.site_.pk, stories[0].story_hash)
        self.r.zadd("zF:%s" % self.site_.pk, {story.story_hash: timestamp for story in stories})

        def untied_rank(tier, story_timestamp, story_hash):
            return (tier + 2) * order.TIER_SPAN + int(story_timestamp) * order.TIE_SPAN

        with patch.object(order, "rank_of", side_effect=untied_rank):
            answers = self.pages(self.user, self.site_, limit=1, relevance_tiers="0")

        tied = [
            story["story_hash"]
            for answer in answers
            for story in answer["stories"]
            if story["story_title"].startswith("Tied")
        ]
        self.assertEqual(tied, sorted((story.story_hash for story in stories), reverse=True))
        self.assertEqual(len(self.listed(answers)), 6)

    def test_an_expired_unknown_or_other_lists_snapshot_asks_for_a_refresh(self):
        first = self.open_list(self.user, self.site_, limit=2)
        other_site = self.site("other")
        self.follow(self.user, other_site)

        refusals = {
            "unknown": self.open_list(self.user, self.site_, relevance_snapshot="0123456789", limit=2),
            "malformed": self.open_list(self.user, self.site_, relevance_snapshot="../RLVa", limit=2),
            "another list": self.open_list(
                self.user, self.site_, other_site, relevance_snapshot=first["relevance_snapshot"], limit=2
            ),
            "another read filter": self.page(first, limit=2, read_filter="all"),
            "a cursor it never made": self.open_list(
                self.user,
                self.site_,
                relevance_snapshot=first["relevance_snapshot"],
                relevance_cursor="12:nothing",
                limit=2,
            ),
        }
        self.r.delete(
            snapshot_key(self.user.pk, first["relevance_snapshot"]),
            snapshot_info_key(self.user.pk, first["relevance_snapshot"]),
        )
        refusals["expired"] = self.page(first, limit=2)

        for case, answer in refusals.items():
            with self.subTest(case=case):
                self.assertEqual(answer["code"], -1)
                self.assertEqual(answer["message"], "Refresh to see the latest order.")
                self.assertEqual(answer["stories"], [])
                self.assertFalse(answer["has_more"])
        self.assertEqual(refusals["a cursor it never made"]["relevance_reason"], "invalid_cursor")
        self.assertEqual(refusals["expired"]["relevance_reason"], "snapshot_expired")

    def test_a_snapshot_lives_an_hour_from_its_last_use(self):
        first = self.open_list(self.user, self.site_, limit=2)
        keys = (
            snapshot_key(self.user.pk, first["relevance_snapshot"]),
            snapshot_info_key(self.user.pk, first["relevance_snapshot"]),
            snapshots_key(self.user.pk),
        )
        for key in keys:
            self.assertGreater(self.r.ttl(key), order.SNAPSHOT_SECONDS - 60)
            self.r.expire(key, 30)
        self.page(first, limit=2)
        for key in keys:
            self.assertGreater(self.r.ttl(key), order.SNAPSHOT_SECONDS - 60)


class Test_RelevanceTeamOrder(OrderMixin, TestCase):
    first_ids = TEAM_IDS

    def test_a_list_mixing_own_and_team_sites_ranks_each_story_by_the_profile_of_its_site(self):
        self.follow(self.tomas, self.harbor)
        self.unread(self.owner, self.rosa, self.tomas, self.marta)
        # apps/relevance/test_order.py: the team's training on harbor, the owner's for all of their own sites, and
        # rosa's on her own site.
        self.train_title(self.owner, self.harbor, "regatta", 1)
        self.train_title(self.owner, None, "council", -1, scope="global")
        self.train_title(self.rosa, self.hers, "regatta", -1)
        stories = {
            title: self.story(feed, title, days_ago=days)
            for title, feed, days in (
                ("Regatta win", self.harbor, 1),
                ("Council meeting", self.harbor, 2),
                ("Ferry news", self.city, 3),
                ("Regatta lost", self.hers, 1.5),
                ("Her plain", self.hers, 2.5),
                ("Council storm", self.weather, 0.5),
                ("Rival news", self.rival, 0.7),
            )
        }
        # apps/relevance/test_order.py: tomas presses More on a team story before anyone opens a list.
        self.pressed(self.tomas, stories["Ferry news"], 1)

        rosa = self.pages(self.rosa, self.hers, self.harbor, self.city, self.rival, limit=3)
        tomas = self.pages(self.tomas, self.harbor, self.city, limit=3)
        marta = self.pages(self.marta, self.harbor, self.city, self.rival, limit=3)
        owner = self.pages(self.owner, self.weather, self.harbor, self.city, self.rival, limit=3)

        self.assertEqual(
            self.listed(rosa),
            [
                ("Regatta win", 2),
                ("Ferry news", 2),
                ("Council meeting", 0),
                ("Her plain", 0),
                ("Regatta lost", -2),
            ],
        )
        self.assertEqual(rosa[0]["relevance_hidden"], 1)
        team_tiers = {"Regatta win": 2, "Council meeting": 0, "Ferry news": 2}
        self.assertEqual(self.tiers_of(tomas), team_tiers)
        self.assertEqual(self.tiers_of(marta), dict(team_tiers, **{"Rival news": 0}))
        # apps/relevance/test_order.py: the owner's own training for all sites ranks their own site and none of the
        # team's.
        self.assertEqual(self.tiers_of(owner), dict(team_tiers, **{"Rival news": 0, "Council storm": -2}))

        team = self.key(self.owner, self.team_scope)
        kept = {
            (key.account_id, key.scope, feed.feed_title): set(
                self.r.hkeys(scores_key(key.account_id, key.scope, feed.pk))
            )
            for key in (team, self.key(self.owner), self.key(self.rosa), self.key(self.tomas))
            for feed in (self.harbor, self.city, self.rival, self.hers, self.weather)
        }
        self.assertEqual(
            {name: len(hashes) for name, hashes in kept.items() if hashes},
            {
                (self.owner.pk, self.team_scope, "harbor"): 2,
                (self.owner.pk, self.team_scope, "city"): 1,
                (self.owner.pk, self.team_scope, "rival"): 1,
                (self.rosa.pk, "personal", "hers"): 2,
                (self.owner.pk, "personal", "weather"): 1,
            },
        )
        self.assertEqual(
            {
                (profile.account_id, profile.scope)
                for profile in MRelevanceProfile.objects(used_date__ne=None)
            },
            {
                (self.owner.pk, self.team_scope),
                (self.owner.pk, "personal"),
                (self.rosa.pk, "personal"),
            },
        )


class Test_RelevanceLimits(OrderMixin, TestCase):
    first_ids = LIMIT_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)
        self.train_title(self.user, self.site_, "gala", 1)
        for number in range(6):
            self.story(self.site_, "Gala %s" % number, days_ago=1 + number)

    def kept(self):
        return self.r.hlen(scores_key(self.user.pk, "personal", self.site_.pk))

    def test_at_most_the_requests_share_is_scored_in_it_and_the_rest_wait_in_neutral(self):
        with patch.object(order, "SCORED_IN_REQUEST", 3):
            first = self.pages(self.user, self.site_, limit=10)
            self.assertEqual(
                self.listed(first),
                [("Gala 0", 2), ("Gala 1", 2), ("Gala 2", 2), ("Gala 3", 0), ("Gala 4", 0), ("Gala 5", 0)],
            )
            self.assertEqual(first[0]["relevance_unranked"], 3)
            self.assertEqual(self.kept(), 3)

            again = self.pages(self.user, self.site_, limit=10)
        self.assertEqual({tier for _, tier in self.listed(again)}, {2})
        self.assertEqual(again[0]["relevance_unranked"], 0)
        self.assertEqual(self.kept(), 6)

    def test_the_newest_stories_up_to_the_cap_are_listed_and_the_answer_says_older_ones_are_left(self):
        with patch.object(order, "CANDIDATES_CAP", 4):
            capped = self.pages(self.user, self.site_, limit=10)
            self.assertEqual(
                [title for title, _ in self.listed(capped)], ["Gala 0", "Gala 1", "Gala 2", "Gala 3"]
            )
            self.assertTrue(capped[0]["relevance_older"])
            self.assertEqual(capped[0]["relevance_counts"]["2"], 4)
        with patch.object(order, "CANDIDATES_CAP", 6):
            self.assertFalse(self.pages(self.user, self.site_, limit=10)[0]["relevance_older"])

    @contextlib.contextmanager
    def received(self, feeds):
        """[story hashes] of these sites in every Redis reply read while the block runs, as they reach the request."""
        feed_ids = {str(feed.pk) for feed in feeds}
        hashes = []
        parse_response = redis.Redis.parse_response

        def collect(reply):
            if isinstance(reply, (list, tuple)):
                for item in reply:
                    collect(item)
            elif isinstance(reply, (str, bytes)):
                text = reply.decode("utf-8", "replace") if isinstance(reply, bytes) else reply
                if text.split(":")[0] in feed_ids and MStory.RE_STORY_HASH.match(text):
                    hashes.append(text)

        def parsing(client, connection_self, command_name, **options):
            reply = parse_response(client, connection_self, command_name, **options)
            collect(reply)
            return reply

        with patch.object(redis.Redis, "parse_response", parsing):
            yield hashes

    def test_an_opening_reads_its_newest_stories_up_to_the_cap_and_one_more_however_many_sites_it_has(self):
        busy = [self.site("busy-%s" % number) for number in range(3)]
        self.follow(self.user, *busy)
        self.unread(self.user)
        for count in range(6):
            for number, site in enumerate(busy):
                self.story(site, "Busy %s %s" % (number, count), days_ago=0.5 + count + number * 0.3)
        sites = [self.site_] + busy

        with patch.object(order, "CANDIDATES_CAP", 5), self.received(sites) as received:
            capped = self.open_list(self.user, *sites, limit=10)
        # apps/relevance/test_order.py: four sites of six stories each, and the request reads six of them, not a cap
        # and one more from each site.
        self.assertEqual(len(received), 6)
        self.assertEqual(
            self.listed([capped]),
            [("Gala 0", 2), ("Busy 0 0", 0), ("Busy 1 0", 0), ("Busy 2 0", 0), ("Busy 0 1", 0)],
        )
        self.assertTrue(capped["relevance_older"])

        with patch.object(order, "CANDIDATES_CAP", 24), self.received(sites) as received:
            whole = self.pages(self.user, *sites, limit=30)
        self.assertEqual(len(received), 24)
        self.assertEqual(len(self.listed(whole)), 24)
        self.assertFalse(whole[0]["relevance_older"])


class Test_RelevanceFilters(OrderMixin, TestCase):
    first_ids = FILTER_IDS

    def setUp(self):
        super().setUp()
        self.user, self.site_ = self.solo["archive"]
        self.unread(self.user)
        self.train_title(self.user, self.site_, "gala", 1)

    def test_the_read_filter_and_the_date_filters_choose_the_candidates(self):
        # apps/relevance/test_order.py: stories under two days old and over three, so a filter from the start of the
        # day two days back, where the account is, falls between them at any hour.
        stories = {
            title: self.story(self.site_, title, days_ago=days)
            for title, days in (
                ("Read plain", 0.5),
                ("Fresh gala", 1),
                ("Read gala", 1.5),
                ("Old plain", 4),
                ("Old gala", 5),
            )
        }
        self.mark_read(self.user, stories["Read plain"], stories["Read gala"])
        account_now = datetime.datetime.now(Profile.objects.get(user=self.user).timezone)
        two_days_ago = (account_now - datetime.timedelta(days=2)).strftime("%Y-%m-%d")

        unread = self.pages(self.user, self.site_, limit=2)
        every = self.pages(self.user, self.site_, limit=2, read_filter="all")
        recent_unread = self.pages(self.user, self.site_, limit=2, date_filter_start=two_days_ago)
        recent_every = self.pages(
            self.user, self.site_, limit=2, read_filter="all", date_filter_start=two_days_ago
        )

        self.assertEqual(self.listed(unread), [("Fresh gala", 2), ("Old gala", 2), ("Old plain", 0)])
        self.assertEqual(
            self.listed(every),
            [("Fresh gala", 2), ("Read gala", 2), ("Old gala", 2), ("Read plain", 0), ("Old plain", 0)],
        )
        self.assertEqual(
            {story["story_title"]: story["read_status"] for answer in every for story in answer["stories"]},
            {"Fresh gala": 0, "Read gala": 1, "Old gala": 0, "Read plain": 1, "Old plain": 0},
        )
        # apps/relevance/test_order.py: a group's count is of its unread stories.
        self.assertEqual(every[0]["relevance_counts"], {"2": 2, "1": 0, "0": 1, "-1": 0, "-2": 0})
        self.assertEqual(self.listed(recent_unread), [("Fresh gala", 2)])
        self.assertEqual(self.listed(recent_every), [("Fresh gala", 2), ("Read gala", 2), ("Read plain", 0)])

    def test_a_site_whose_unread_stories_training_all_hides_is_listed(self):
        disliked = self.site("disliked")
        self.follow(self.user, disliked)
        self.train_site(self.user, disliked, -1)
        self.story(self.site_, "Shown", days_ago=1)
        self.story(disliked, "Hidden", days_ago=2)
        UserSubscription.objects.filter(user=self.user, feed=self.site_).update(
            unread_count_neutral=1, needs_unread_recalc=False
        )
        UserSubscription.objects.filter(user=self.user, feed=disliked).update(
            unread_count_neutral=0,
            unread_count_positive=0,
            unread_count_negative=1,
            needs_unread_recalc=False,
        )

        newest = self.river(self.user, self.site_, disliked, include_hidden="true")
        self.assertEqual(self.titles(newest["stories"]), ["Shown"])
        relevance = self.open_list(self.user, self.site_, disliked, include_hidden="false")
        self.assertEqual(self.listed([relevance]), [("Shown", 0), ("Hidden", 0)])
        self.assertEqual(
            {story["story_title"]: story["score"] for story in relevance["stories"]},
            {"Shown": 0, "Hidden": -1},
        )

    def test_a_search_saved_stories_and_a_filter_view_are_served_in_their_own_order(self):
        newer = self.story(self.site_, "Plain newer", days_ago=1)
        older = self.story(self.site_, "Gala older", days_ago=3)
        self.save(self.user, older)
        self.save(self.user, newer)
        # apps/relevance/test_order.py: saved a minute apart, so the saved order never rests on two saves a
        # millisecond apart.
        MStarredStory.objects(user_id=self.user.pk, story_hash=older.story_hash).update(
            set__starred_date=datetime.datetime.now() - datetime.timedelta(minutes=1)
        )
        found = Feed.format_stories([newer, older])

        with patch.object(Feed, "find_feed_stories", return_value=found), patch.object(
            MUserSearch, "touch_search_date"
        ):
            answers = {
                "search": self.open_list(self.user, self.site_, query="harbor"),
                "saved": self.open_list(self.user, self.site_, read_filter="starred"),
                "filter view": self.open_list(
                    self.user,
                    self.site_,
                    classifier_filter_type="title",
                    classifier_filter_value="gala older",
                ),
            }
        for case, answer in answers.items():
            with self.subTest(case=case):
                self.assertEqual(answer["order"], "newest")
                self.assertNotIn("relevance_snapshot", answer)
                self.assertFalse(any("relevance_tier" in story for story in answer["stories"]))
        self.assertEqual(self.titles(answers["search"]["stories"]), ["Plain newer", "Gala older"])
        self.assertEqual(self.titles(answers["saved"]["stories"]), ["Plain newer", "Gala older"])
        self.assertEqual(self.titles(answers["filter view"]["stories"]), ["Gala older"])
        self.assertFalse(self.r.exists(snapshots_key(self.user.pk)))


class Test_RelevanceGate(OrderMixin, TestCase):
    first_ids = GATE_IDS

    def test_an_account_without_the_plan_is_served_newest_first_and_nothing_is_ranked(self):
        premium, premium_site = self.solo["premium"]
        archive, archive_site = self.solo["archive"]
        # apps/relevance/test_order.py: an account that had the plan and no longer has it.
        Profile.objects.filter(user=archive).update(is_archive=False, is_pro=False)
        for user, site in ((premium, premium_site), (archive, archive_site)):
            self.unread(user)
            self.train_title(user, site, "gala", 1)
            self.story(site, "Plain newer", days_ago=1)
            self.story(site, "Gala older", days_ago=3)

        for user, site in ((premium, premium_site), (archive, archive_site)):
            with self.subTest(user=user.username):
                answer = self.open_list(user, site)
                self.assertEqual(answer["order"], "newest")
                self.assertEqual(self.titles(answer["stories"]), ["Plain newer", "Gala older"])
                self.assertFalse([key for key in answer if key.startswith("relevance_")])
                self.assertFalse(self.r.exists(snapshots_key(user.pk)))
                self.assertFalse(self.r.exists(scores_key(user.pk, "personal", site.pk)))
                self.assertFalse(MRelevanceProfile.objects(account_id=user.pk))
        # apps/relevance/test_order.py: an answer to an account that never asked for relevance says nothing of it.
        self.assertNotIn("order", self.river(premium, premium_site))

    def test_deleting_an_account_forgets_the_order_of_every_list_it_opened(self):
        user, site = self.solo["archive"]
        second = self.site("second")
        self.follow(user, second)
        self.unread(user)
        self.story(site, "Plain", days_ago=1)
        self.story(second, "Other", days_ago=1)
        snapshots = [
            self.open_list(user, site)["relevance_snapshot"],
            self.open_list(user, second)["relevance_snapshot"],
        ]
        keys = [snapshots_key(user.pk)] + [
            key(user.pk, snapshot) for snapshot in snapshots for key in (snapshot_key, snapshot_info_key)
        ]
        self.assertEqual(self.r.exists(*keys), 5)

        delete_account_relevance(user.pk)

        self.assertEqual(self.r.exists(*keys), 0)


class Test_RelevanceOrderCost(OrderMixin, TestCase):
    first_ids = COST_IDS

    @contextlib.contextmanager
    def trips(self):
        """[[(command, key), ...]] of each Redis round trip while the block runs, without what every request writes
        about itself (apps/team/test_reading.py ReadingMixin.record)."""
        trips = []
        execute, execute_command = redis.client.Pipeline.execute, redis.Redis.execute_command

        def named(arguments):
            command = str(arguments[0]).upper()
            # apps/relevance/test_order.py: a script's keys come after the script and how many keys it takes.
            key = 3 if command in ("EVAL", "EVALSHA") else 1
            return (command, str(arguments[key]) if len(arguments) > key else "")

        def pipeline_execute(pipeline, *args, **kwargs):
            trip = [named(arguments) for arguments, _ in pipeline.command_stack]
            if trip:
                trips.append(trip)
            return execute(pipeline, *args, **kwargs)

        def command(connection_self, *args, **options):
            if not (len(args) > 1 and str(args[1]).startswith(("DB:", "ipr:"))):
                trips.append([named(args)])
            return execute_command(connection_self, *args, **options)

        with patch.object(redis.client.Pipeline, "execute", pipeline_execute), patch.object(
            redis.Redis, "execute_command", command
        ):
            yield trips

    def cost(self, user, *feeds, **params):
        with CaptureQueriesContext(connection) as queries, self.mongo_calls() as calls, self.trips() as trips:
            answer = self.open_list(user, *feeds, **params)
        return answer, [query["sql"] for query in queries.captured_queries], calls, trips

    def relevance_trips(self, trips):
        """The command names of each round trip that touched a relevance key."""
        return [
            [command for command, _ in trip]
            for trip in trips
            if any(key.startswith("RLV") for _, key in trip)
        ]

    def list_of(self, user, sites, stories_a_site):
        self.unread(user)
        self.train_title(user, sites[0], "gala", 1)
        for number in range(stories_a_site * len(sites)):
            self.story(sites[number % len(sites)], "Gala %s" % number, days_ago=1 + number / 10)

    def costs(self, user, sites):
        """{step: (answer, SQL queries, Mongo calls, Redis round trips)} of the first page with no score kept, the
        first page with every score kept, the page after it, and the first page after training a site."""
        costs = {"none kept": self.cost(user, *sites, limit=1)}
        costs["all kept"] = self.cost(user, *sites, limit=1)
        first = costs["all kept"][0]
        costs["later page"] = self.cost(
            user,
            *sites,
            limit=1,
            relevance_snapshot=first["relevance_snapshot"],
            relevance_cursor=first["relevance_cursor"],
        )
        add_relevance_account(user.pk)
        response = self.client_for(user).post(
            "/classifier/save", {"feed_id": sites[1].pk, "like_title": "story"}
        )
        self.assertEqual(response.status_code, 200)
        costs["after training"] = self.cost(user, *sites, limit=1)
        return costs

    def test_a_page_costs_the_same_whatever_the_lists_size_and_a_later_page_scores_nothing(self):
        small, small_site = self.solo["archive"]
        small_sites = [small_site, self.site("small-2")]
        self.follow(small, small_sites[1])
        large = self.reader("large", "archive", premium_expire=self.now + self.days(30))
        large_sites = [self.site("large-%s" % number) for number in range(6)]
        self.follow(large, *large_sites)
        self.list_of(small, small_sites, 3)
        self.list_of(large, large_sites, 7)

        small_costs = self.costs(small, small_sites)
        large_costs = self.costs(large, large_sites)

        # apps/relevance/test_order.py: 6 stories on 2 sites and 42 on 6 cost the same, step by step: the same SQL
        # queries, Mongo calls and Redis round trips. The large list's stories were all scored in its first request.
        self.assertEqual(large_costs["none kept"][0]["relevance_unranked"], 0)
        self.assertEqual(large_costs["none kept"][0]["relevance_counts"]["2"], 7)
        for step in small_costs:
            with self.subTest(step=step):
                _, small_sql, small_calls, small_trips = small_costs[step]
                _, large_sql, large_calls, large_trips = large_costs[step]
                self.assertEqual(len(small_sql), len(large_sql))
                self.assertEqual(small_calls, large_calls)
                self.assertEqual(len(small_trips), len(large_trips))

        def relevance_calls(calls):
            return [call for call in calls if call[0].startswith("relevance_") or call == ("stories", "find")]

        def classifier_finds(calls):
            return sum(1 for collection, _ in calls if collection.startswith("classifier_"))

        scored = [
            ("relevance_profile", "find"),
            ("stories", "find"),
            ("relevance_feedback", "find"),
            ("relevance_profile", "update_one"),
            ("stories", "find"),
            ("relevance_feedback", "find"),
        ]
        # apps/relevance/test_order.py: the order, its info, the person's snapshots (one script keeping only those that
        # live, apps/relevance/order.py KEEP_SNAPSHOTS_SCRIPT), the ranking profiles' use, and whether this is the
        # person's first opening of the day.
        snapshot_write = ["ZADD", "EXPIRE", "HSET", "EXPIRE", "EVAL", "EXPIRE", "ZADD", "SET"]
        # apps/relevance/test_order.py: whether presses are used, and the page's stories marked served for the
        # counters in the same round trip (apps/relevance/metrics.py SHOWN_SCRIPT).
        presses_and_shown = ["ZMSCORE", "EVAL"]
        # apps/relevance/test_order.py: the list's newest stories merged by one read-only script over the sites' own
        # keys, in a round trip of its own, which names no key of relevance's (apps/relevance/order.py
        # list_candidates).
        merge = [["EVAL_RO"]]

        def merges(trips):
            return [
                [command for command, _ in trip] for trip in trips if any(c == "EVAL_RO" for c, _ in trip)
            ]

        expected = {
            # apps/relevance/test_order.py: the profile's revision, the stories to score, the presses, the profile
            # marked used, then the page and its presses (apps/relevance/feedback.py attach_relevance_votes); the
            # score generations and the kept scores of each site, the new scores kept by the one script
            # (apps/relevance/scorer.py), the snapshot written, and whether presses are used. The page loads the
            # six standard classifier collections plus classifier_hidden_text (7), and scoring adds its six (13).
            "none kept": (13, scored, 13, [["HMGET", "HMGET", "HMGET"], ["EVAL"]]),
            "all kept": (12, scored[:1] + scored[2:], 7, [["HMGET", "HMGET", "HMGET"]]),
            # apps/relevance/test_order.py: the training on the second site forgot its scores, and only they are
            # scored again.
            "after training": (13, scored, 13, [["HMGET", "HMGET", "HMGET"], ["EVAL"]]),
        }
        for step, (sql_count, calls, finds, trips) in expected.items():
            with self.subTest(step=step):
                _, sql, step_calls, step_trips = small_costs[step]
                self.assertEqual(len(sql), sql_count)
                self.assertEqual(relevance_calls(step_calls), calls)
                self.assertEqual(classifier_finds(step_calls), finds)
                self.assertEqual(
                    self.relevance_trips(step_trips), trips + [snapshot_write, presses_and_shown]
                )
                self.assertEqual(merges(step_trips), merge)
        # apps/relevance/test_order.py: a later page reads its snapshot in one round trip, scores nothing and marks
        # nothing used.
        _, sql, calls, trips = small_costs["later page"]
        self.assertEqual(len(sql), 9)
        self.assertEqual(relevance_calls(calls), [("stories", "find"), ("relevance_feedback", "find")])
        self.assertEqual(classifier_finds(calls), 7)
        self.assertEqual(
            self.relevance_trips(trips),
            [["HMGET"] + ["ZREVRANGEBYSCORE"] * 6 + ["EXPIRE"] * 3, presses_and_shown],
        )
        self.assertEqual(merges(trips), [])
        # apps/relevance/test_order.py: the first opening of the day queued what relevance needs on each account's
        # sites, once, and nothing waited for the background.
        self.assertEqual(
            sorted(call.kwargs["kwargs"]["user_id"] for call in self.startings.call_args_list),
            sorted([small.pk, large.pk]),
        )
        self.assertFalse(self.rankings.called)
        # apps/relevance/test_order.py: no profile here has similarity, so nothing asks for embeddings.
        self.assertEqual(self.asked, [])


class Test_RelevanceLostSites(OrderMixin, TestCase):
    first_ids = LOST_IDS

    def following(self, user, feeds, first, **params):
        """The pages of a list after its first, following each page's cursor, as [answer]."""
        answers = [first]
        while answers[-1].get("relevance_cursor"):
            self.assertLess(len(answers), 20)
            answers.append(
                self.open_list(
                    user,
                    *feeds,
                    relevance_snapshot=first["relevance_snapshot"],
                    relevance_cursor=answers[-1]["relevance_cursor"],
                    **params,
                )
            )
        return answers[1:]

    def held(self, user, answer):
        return {
            self.story_titles.get(story_hash, story_hash)
            for story_hash in self.r.zrange(snapshot_key(user.pk, answer["relevance_snapshot"]), 0, -1)
        }

    def test_a_later_page_serves_nothing_of_a_team_folder_the_member_lost_and_takes_it_off_with_its_counts(
        self,
    ):
        self.unread(self.owner)
        stories = {
            title: self.story(feed, title, days_ago=days)
            for title, feed, days in (
                ("Harbor one", self.harbor, 1),
                ("Rival one", self.rival, 1.5),
                ("Rival two", self.rival, 2),
                ("Harbor two", self.harbor, 2.5),
            )
        }
        feeds = (self.harbor, self.rival)
        first = self.open_list(self.marta, *feeds, limit=1)
        self.assertEqual(self.listed([first]), [("Harbor one", 0)])
        self.assertEqual(first["relevance_counts"]["0"], 4)

        # apps/relevance/test_order.py: marta no longer sees Competitors.
        TeamFolderMember.objects.filter(team_folder=self.competitors, user=self.marta).delete()
        Team.bump_folders_version(self.team.pk)
        rest = self.following(self.marta, feeds, first, limit=1)

        # apps/relevance/test_order.py: the next page asked, whose first stories were both Competitors', serves
        # harbor's next story in the same answer, and left both of Competitors' stories, and their counts.
        self.assertEqual([self.listed([answer]) for answer in rest], [[("Harbor two", 0)]])
        for answer in rest:
            self.assertNotIn("Rival", str(answer))
        self.assertEqual(rest[0]["relevance_counts"]["0"], 2)
        self.assertEqual(self.held(self.marta, first), {"Harbor one", "Harbor two"})

        # apps/relevance/test_order.py: nor do they come back with a place when asked for by hash.
        arrived = self.river(
            self.marta,
            h=[stories["Rival two"].story_hash, self.story(self.rival, "Rival new", days_ago=0.1).story_hash],
            order="relevance",
            relevance_snapshot=first["relevance_snapshot"],
        )
        self.assertFalse([story for story in arrived["stories"] if "relevance_tier" in story])
        self.assertEqual(arrived["relevance_counts"]["0"], 2)

    def lose_competitors(self):
        """marta no longer sees Competitors."""
        TeamFolderMember.objects.filter(team_folder=self.competitors, user=self.marta).delete()
        Team.bump_folders_version(self.team.pk)

    def test_a_later_page_past_a_lost_folders_stories_at_the_top_of_a_group_serves_that_group_first(self):
        self.unread(self.owner)
        # apps/relevance/test_order.py: the team's training puts its regatta stories, harbor's and Competitors', in
        # the top group, above harbor's plain story.
        self.train_title(self.owner, self.harbor, "regatta", 1)
        self.train_title(self.owner, self.rival, "regatta", 1)
        for title, feed, days in (
            ("Harbor plain", self.harbor, 0.5),
            ("Regatta harbor one", self.harbor, 0.8),
            ("Regatta rival one", self.rival, 1),
            ("Regatta rival two", self.rival, 1.2),
            ("Regatta harbor two", self.harbor, 1.4),
        ):
            self.story(feed, title, days_ago=days)
        feeds = (self.harbor, self.rival)
        first = self.open_list(self.marta, *feeds, limit=1)
        self.assertEqual(self.listed([first]), [("Regatta harbor one", 2)])
        self.lose_competitors()

        rest = self.following(self.marta, feeds, first, limit=1)

        # apps/relevance/test_order.py: the page read the top group only as far as Competitors' two stories, so it
        # read on there, and served the top group's next story before the plain one, each once.
        self.assertEqual(
            [self.listed([answer]) for answer in rest], [[("Regatta harbor two", 2)], [("Harbor plain", 0)]]
        )

    def test_a_later_page_of_only_a_lost_folders_stories_ends_the_list_without_a_cursor(self):
        self.unread(self.owner)
        self.story(self.harbor, "Harbor one", days_ago=1)
        for number in range(3):
            self.story(self.rival, "Rival %s" % number, days_ago=1.5 + number / 10)
        feeds = (self.harbor, self.rival)
        first = self.open_list(self.marta, *feeds, limit=1)
        self.assertEqual(self.listed([first]), [("Harbor one", 0)])
        self.lose_competitors()

        rest = self.following(self.marta, feeds, first, limit=1)

        self.assertEqual(len(rest), 1)
        self.assertEqual(rest[0]["stories"], [])
        self.assertIsNone(rest[0]["relevance_cursor"])
        self.assertEqual(rest[0]["relevance_counts"]["0"], 1)
        self.assertEqual(self.held(self.marta, first), {"Harbor one"})

    def test_a_later_page_reads_on_past_a_lost_folders_stories_in_at_most_its_further_reads(self):
        self.unread(self.owner)
        self.story(self.harbor, "Harbor one", days_ago=0.5)
        # apps/relevance/test_order.py: as many of Competitors' stories as the page's first read and every further
        # read take, two each at a limit of one, then harbor's next story.
        lost = 2 * (order.FURTHER_READS + 1)
        for number in range(lost):
            self.story(self.rival, "Rival %02d" % number, days_ago=1 + number / 10)
        self.story(self.harbor, "Harbor two", days_ago=3)
        feeds = (self.harbor, self.rival)
        first = self.open_list(self.marta, *feeds, limit=1)
        self.assertEqual(first["relevance_counts"]["0"], lost + 2)
        self.lose_competitors()

        with self.redis_trips() as trips:
            short = self.open_list(
                self.marta,
                *feeds,
                limit=1,
                relevance_snapshot=first["relevance_snapshot"],
                relevance_cursor=first["relevance_cursor"],
            )

        self.assertEqual(len([trip for trip in trips if "ZREVRANGEBYSCORE" in trip]), order.FURTHER_READS + 1)
        # apps/relevance/test_order.py: a short page, here empty, with a cursor past every story it read, all of
        # them taken off with their counts.
        self.assertEqual(short["stories"], [])
        self.assertTrue(short["relevance_cursor"])
        self.assertEqual(short["relevance_counts"]["0"], 2)
        self.assertEqual(self.held(self.marta, first), {"Harbor one", "Harbor two"})
        rest = self.following(
            self.marta, feeds, dict(first, relevance_cursor=short["relevance_cursor"]), limit=1
        )
        self.assertEqual([self.listed([answer]) for answer in rest], [[("Harbor two", 0)]])

    def test_a_later_page_serves_nothing_of_a_site_unfollowed_or_muted_and_keeps_one_whose_stories_were_read(
        self,
    ):
        user, site = self.solo["archive"]
        unfollowed, muted, read = (self.site(name) for name in ("unfollowed", "muted", "read"))
        self.follow(user, unfollowed, muted, read)
        self.unread(user)
        stories = {
            title: self.story(feed, title, days_ago=days)
            for title, feed, days in (
                ("Own one", site, 1),
                ("Unfollowed one", unfollowed, 1.2),
                ("Muted one", muted, 1.4),
                ("Read one", read, 1.6),
                ("Own two", site, 2),
            )
        }
        feeds = (site, unfollowed, muted, read)
        first = self.open_list(user, *feeds, limit=1)
        self.assertEqual(first["relevance_counts"]["0"], 5)

        UserSubscription.objects.filter(user=user, feed=unfollowed).delete()
        UserSubscription.objects.filter(user=user, feed=muted).update(active=False)
        # apps/relevance/test_order.py: every story of this site read since, so it holds no unread story now.
        UserSubscription.objects.filter(user=user, feed=read).update(
            unread_count_neutral=0,
            unread_count_positive=0,
            unread_count_negative=0,
            needs_unread_recalc=False,
        )
        rest = self.following(user, feeds, first, limit=2)

        self.assertEqual([title for title, _ in self.listed(rest)], ["Read one", "Own two"])
        for answer in rest:
            self.assertNotIn("Unfollowed", str(answer))
            self.assertNotIn("Muted", str(answer))
        self.assertEqual(rest[-1]["relevance_counts"]["0"], 3)
        self.assertEqual(self.held(user, first), {"Own one", "Read one", "Own two"})


class Test_RelevanceTakenOff(OrderMixin, TestCase):
    first_ids = TAKEN_OFF_IDS

    def test_a_story_gone_before_its_page_leaves_its_counts_once_whoever_meets_it(self):
        user, site = self.solo["archive"]
        self.unread(user)
        self.train_title(user, site, "crime", -1)
        stories = {
            title: self.story(site, title, days_ago=days)
            for title, days in (("Plain one", 1), ("Crime one", 2), ("Crime two", 3))
        }
        first = self.open_list(user, site, limit=1)
        self.assertEqual(first["relevance_counts"], {"2": 0, "1": 0, "0": 1, "-1": 0, "-2": 2})
        self.assertEqual(first["relevance_hidden"], 2)
        stories["Crime one"].delete()

        # apps/relevance/test_order.py: two requests for the next page at once, the second answered between the
        # first's reading of the page and its change to the snapshot.
        change = order.RelevanceList._change
        meanwhile = []

        def change_after_another(listing, taken_off, arrivals):
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = self.open_list(user, site, limit=1, **cursor)
            return change(listing, taken_off, arrivals)

        cursor = dict(
            relevance_snapshot=first["relevance_snapshot"], relevance_cursor=first["relevance_cursor"]
        )
        with patch.object(order.RelevanceList, "_change", change_after_another):
            second = self.open_list(user, site, limit=1, **cursor)

        for answer in (meanwhile[0], second):
            self.assertEqual(answer["stories"], [])
            self.assertEqual(answer["relevance_counts"], {"2": 0, "1": 0, "0": 1, "-1": 0, "-2": 1})
            self.assertEqual(answer["relevance_hidden"], 1)
        third = self.open_list(
            user,
            site,
            limit=1,
            relevance_snapshot=first["relevance_snapshot"],
            relevance_cursor=second["relevance_cursor"],
        )
        self.assertEqual(self.listed([third]), [("Crime two", -2)])
        self.assertEqual(third["relevance_counts"]["-2"], 1)

    def test_a_story_read_when_its_list_opened_leaves_no_count_when_it_is_gone(self):
        user, site = self.solo["archive"]
        self.unread(user)
        stories = {
            title: self.story(site, title, days_ago=days)
            for title, days in (("Fresh", 1), ("Read", 2), ("Unread", 3))
        }
        self.mark_read(user, stories["Read"])
        first = self.open_list(user, site, limit=1, read_filter="all")
        self.assertEqual(first["relevance_counts"]["0"], 2)
        stories["Read"].delete()
        stories["Unread"].delete()

        rest = [first]
        while rest[-1].get("relevance_cursor"):
            rest.append(
                self.open_list(
                    user,
                    site,
                    limit=1,
                    read_filter="all",
                    relevance_snapshot=first["relevance_snapshot"],
                    relevance_cursor=rest[-1]["relevance_cursor"],
                )
            )
        self.assertEqual(self.listed(rest), [("Fresh", 0)])
        self.assertEqual(rest[-1]["relevance_counts"]["0"], 1)


class Test_RelevanceDatedOpenings(OrderMixin, TestCase):
    first_ids = DATED_IDS

    def test_an_opening_reads_only_its_own_dates_while_another_with_other_dates_opens_and_leaves_no_copy(
        self,
    ):
        user, site = self.solo["archive"]
        self.unread(user)
        for title, days in (("Fresh", 1), ("Recent", 1.5), ("Old", 4.5), ("Older", 5)):
            self.story(site, title, days_ago=days)
        # apps/relevance/test_order.py: stories under two days old and over four and a half, so a filter from the
        # start of the day two days back, and one to the end of the day four days back, where the account is, fall
        # between them at any hour.
        account_now = datetime.datetime.now(Profile.objects.get(user=user).timezone)
        two_days_ago = (account_now - datetime.timedelta(days=2)).strftime("%Y-%m-%d")
        four_days_ago = (account_now - datetime.timedelta(days=4)).strftime("%Y-%m-%d")

        # apps/relevance/test_order.py: the second opening, with the other dates, made and read whole between the
        # first's preparing of its sites' copies and its reading of them.
        prepare = UserSubscription.story_hashes
        meanwhile = []
        prepared = []

        def another_opening_between(*args, **kwargs):
            hashes = prepare(*args, **kwargs)
            if kwargs.get("prepared_keys") is not None and not meanwhile:
                meanwhile.append(None)
                prepared.extend((key, self.relevance_redis.ttl(key)) for key in kwargs["prepared_keys"])
                meanwhile[0] = self.open_list(user, site, read_filter="all", date_filter_end=four_days_ago)
            return hashes

        with patch.object(UserSubscription, "story_hashes", side_effect=another_opening_between):
            recent = self.open_list(user, site, read_filter="all", date_filter_start=two_days_ago)

        self.assertEqual(self.listed([recent]), [("Fresh", 0), ("Recent", 0)])
        self.assertEqual(self.listed(meanwhile), [("Old", 0), ("Older", 0)])
        # apps/relevance/test_order.py: the first opening's copy was its own, made with a lifetime, and each
        # opening deleted its copy as it read it.
        own_copy = date_copy_key(user.pk, recent["relevance_snapshot"], site.pk)
        self.assertEqual([key for key, _ in prepared], [own_copy])
        self.assertGreater(prepared[0][1], 0)
        self.assertEqual(list(self.relevance_redis.scan_iter(match="RLVf:%s:*" % user.pk)), [])

    def test_an_opening_stopped_before_it_deletes_its_copies_leaves_each_with_a_lifetime(self):
        # apps/relevance/test_order.py: marta reads harbor with the owner's read state, which holds a story
        # the owner marked unread again, so the union with the manual unreads stores over the opening's copy.
        self.unread(self.owner)
        self.story(self.harbor, "Harbor fresh", days_ago=1)
        older = self.story(self.harbor, "Harbor older", days_ago=5)
        RUserUnreadStory.mark_unread(self.owner.pk, older.story_hash, older.story_date)
        account_now = datetime.datetime.now(Profile.objects.get(user=self.marta).timezone)
        two_days_ago = (account_now - datetime.timedelta(days=2)).strftime("%Y-%m-%d")

        # apps/relevance/test_order.py: the request stops as it is about to delete its copies.
        queue_delete = redis.client.Pipeline.delete

        def stopping_at_the_copies(pipeline, *names):
            if any(str(name).startswith("RLVf:") for name in names):
                raise redis.exceptions.ConnectionError("the request stopped")
            return queue_delete(pipeline, *names)

        with patch.object(redis.client.Pipeline, "delete", stopping_at_the_copies), self.assertRaises(
            redis.exceptions.ConnectionError
        ):
            self.open_list(self.marta, self.harbor, date_filter_start=two_days_ago)

        copies = list(self.relevance_redis.scan_iter(match="RLVf:%s:*" % self.marta.pk))
        self.assertEqual(len(copies), 1)
        self.assertEqual({key: self.relevance_redis.ttl(key) > 0 for key in copies}, {copies[0]: True})


class Test_RelevanceCandidates(OrderMixin, TestCase):
    first_ids = CANDIDATE_IDS

    def dated_stories(self, sites, count, base):
        """{story hash: date} of count stories on each site, dated an hour apart and alike on every third site, so
        stories of one date are on several sites."""
        dates = {}
        for number in range(count):
            for place, site in enumerate(sites):
                story = self.story(site, "Story %s %s" % (place, number), days_ago=1)
                dates[story.story_hash] = base - 3600 * number - 600 * (place % 3)
                self.r.zadd("zF:%s" % site.pk, {story.story_hash: dates[story.story_hash]})
        return dates

    def held(self, user, answer):
        return set(self.r.zrange(snapshot_key(user.pk, answer["relevance_snapshot"]), 0, -1))

    def test_an_opening_lists_the_newest_unread_stories_a_merge_of_every_site_would_choose(self):
        user, first = self.solo["archive"]
        sites = [first] + [self.site("site-%s" % number) for number in range(6)]
        self.follow(user, *sites[1:])
        base = int(time.time()) - 24 * 3600
        dates = self.dated_stories(sites, 10, base)
        self.unread(user)
        by_site = {}
        for story_hash in dates:
            by_site.setdefault(int(story_hash.split(":")[0]), []).append(story_hash)
        # apps/relevance/test_order.py: three stories read, the first site read up to a date seven hours back, and
        # one older story of it marked unread again.
        read = [by_site[sites[place].pk][number] for place, number in ((1, 0), (3, 2), (5, 4))]
        self.mark_read(user, *MStory.objects(story_hash__in=read))
        read_date = datetime.datetime.fromtimestamp(base - 7 * 3600 - 300)
        UserSubscription.objects.filter(user=user, feed=first).update(mark_read_date=read_date)
        read_date = int(UserSubscription.objects.get(user=user, feed=first).mark_read_date.strftime("%s"))
        again = max((h for h in by_site[first.pk] if dates[h] < read_date), key=lambda h: (-dates[h], h))
        RUserUnreadStory.mark_unread(user.pk, again, dates[again])

        unread = {
            story_hash
            for story_hash, date in dates.items()
            if story_hash not in read
            and (int(story_hash.split(":")[0]) != first.pk or date >= read_date or story_hash == again)
        }
        # apps/relevance/test_order.py: newest first, and by story hash, the greatest first, between stories of one
        # date.
        merged = sorted(unread, key=lambda story_hash: (dates[story_hash], story_hash), reverse=True)
        self.assertIn(again, merged)
        for cap in (25, 26, len(unread)):
            with self.subTest(cap=cap), patch.object(order, "CANDIDATES_CAP", cap), patch.object(
                order, "CANDIDATES_CHUNK", 2
            ):
                opened = self.open_list(user, *sites, limit=1)
                self.assertEqual(self.held(user, opened), set(merged[:cap]))
                self.assertEqual(opened["relevance_older"], cap < len(unread))

    def test_an_opening_reads_a_few_stories_a_site_and_the_cap_however_many_each_site_holds(self):
        user, first = self.solo["archive"]
        sites = [first] + [self.site("site-%s" % number) for number in range(9)]
        self.follow(user, *sites[1:])
        base = int(time.time()) - 24 * 3600
        self.dated_stories(sites, 3, base)
        cap = 10
        story_keys = {"zF:%s" % site.pk for site in sites} | {
            "zU:%s:%s" % (user.pk, site.pk) for site in sites
        }

        def opening(older, **params):
            """What opening the list asked of Redis, with older stories on every site, which no story is."""
            for site in sites:
                self.r.zadd(
                    "zF:%s" % site.pk,
                    {"%s:%06x" % (site.pk, number): base - 86400 - number for number in range(older)},
                )
            self.unread(user)
            # apps/relevance/test_order.py: each opening scores its candidates afresh, so both ask the same.
            forget_scores(self.key(user))
            replies = []
            parse_response = redis.Redis.parse_response

            def parsing(client, connection_self, command_name, **options):
                reply = parse_response(client, connection_self, command_name, **options)
                replies.append(reply)
                return reply

            with patch.object(order, "CANDIDATES_CAP", cap), patch.object(
                redis.Redis, "parse_response", parsing
            ), self.redis_commands() as commands:
                self.open_list(user, *sites, limit=5, **params)
            return commands, replies

        def entries(reply):
            if isinstance(reply, (list, tuple)):
                return sum(entries(item) for item in reply)
            return 1 if isinstance(reply, str) and MStory.RE_STORY_HASH.match(reply) else 0

        few, few_replies = opening(40)
        many, many_replies = opening(400)

        # apps/relevance/test_order.py: ten times as many stories a site ask exactly the same commands, no reply
        # carries more than the cap and one more stories, and nothing merges or stores the list's stories: the one
        # store is each site's own unread cache, made from its own stories and reads as the river makes it.
        self.assertEqual([command[0] for command in few], [command[0] for command in many])
        self.assertLessEqual(max(entries(reply) for reply in few_replies + many_replies), cap + 1)
        for command in many:
            with self.subTest(command=command[0]):
                if command[0].endswith("STORE"):
                    self.assertEqual(command[0], "ZDIFFSTORE")
                    self.assertTrue(
                        set(command[1:2] + command[3:])
                        <= story_keys | {"RS:%s:%s" % (user.pk, site.pk) for site in sites}
                    )
        merges = [command for command in many if command[0] == "EVAL_RO"]
        self.assertEqual(len(merges), 1)
        self.assertEqual(
            set(merges[0][3 : 3 + int(merges[0][2])]), {"zU:%s:%s" % (user.pk, site.pk) for site in sites}
        )

        # apps/relevance/test_order.py: one site holding three times the cap, every story newer than any other
        # site's, read through to the cap two stories at a time in a list of all stories, which reads each
        # site's own stories, and one more of it dated a week ahead, past the newest date an opening reads,
        # which ranks above them all and is never read.
        busy = sites[0]
        busy_dates = {}
        for number in range(3 * cap):
            story = self.story(busy, "Busy %s" % number, days_ago=1)
            busy_dates[story.story_hash] = base + 60 * (number + 1)
        ahead = self.story(busy, "Busy ahead", days_ago=1)
        self.r.zadd("zF:%s" % busy.pk, {**busy_dates, ahead.story_hash: base + 8 * 86400})
        with patch.object(order, "CANDIDATES_CHUNK", 2):
            busy_opening, _ = opening(1, read_filter="all")
        merge = [command for command in busy_opening if command[0] == "EVAL_RO"][0]
        # apps/relevance/test_order.py: the merge's own reads, from the script the opening sent run again on
        # the same keys and arguments with each call it makes noted (RECORDING_SCRIPT). Redis skips a read by
        # date's offset one entry at a time and then walks what it returns, and goes to a read by rank's first
        # rank without walking, so what a read walks is its offset, for a read by date, and what it returns.
        recording = RECORDING_SCRIPT.replace("SCRIPT", order.NEWEST_SCRIPT)
        newest, calls = self.r.execute_command("EVAL_RO", recording, *merge[2:])
        self.assertEqual(newest, self.r.execute_command("EVAL_RO", order.NEWEST_SCRIPT, *merge[2:]))
        busy_key = "zF:%s" % busy.pk
        self.assertEqual(
            newest[::2],
            sorted(busy_dates, key=lambda story_hash: busy_dates[story_hash], reverse=True)[: cap + 1],
        )
        walked = {}
        for call in calls:
            name, key = call[0].upper(), call[1]
            if name == "ZREVRANGEBYSCORE":
                walked[key] = walked.get(key, 0) + call[call.index("LIMIT") + 1] + call[-1] // 2
            elif name == "ZREVRANGE":
                walked[key] = walked.get(key, 0) + call[-1] // 2
        # apps/relevance/test_order.py: the busy site walks the twelve stories of its six reads, the cap and
        # one more and the one read with the last, and every other site the two of its first read.
        keys = merge[3 : 3 + int(merge[2])]
        self.assertEqual(walked, {key: 12 if key == busy_key else 2 for key in keys})


class Test_RelevanceOrderLearning(OrderMixin, TestCase):
    first_ids = LEARNING_IDS

    def test_an_opening_that_read_the_profile_before_its_learning_changed_and_was_forgotten_keeps_nothing_of_it(
        self,
    ):
        user, site = self.solo["archive"]
        self.unread(user)
        self.learned_affinity(user, site, 1, 0.5)
        story = self.story(site, "Plain news", days_ago=1)
        key = self.key(user)

        with self.relearned_once_read(user, site) as relearned:
            first = self.open_list(user, site)

        # apps/relevance/test_order.py: ranked by the learning it read, and none of it kept.
        self.assertEqual((relearned, self.listed([first])), ([user.pk], [("Plain news", 1)]))
        self.assertIsNone(self.kept(key, site, story))
        self.assertEqual(self.listed([self.open_list(user, site)]), [("Plain news", -1)])
        self.assertEqual(self.kept(key, site, story).split("|")[::2], ["-1", "F-"])
