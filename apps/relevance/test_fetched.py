"""Scoring a fetch's new stories for the relevance profiles that rank their site (apps/relevance/fetched.py): what the
fetch sends (apps/rss_feeds/models.py Feed.add_update_stories), who is scored and what finding them costs, the cap,
a profile that fails, a story whose embedding isn't ready, a batch reading training and embeddings once for every
profile (apps/relevance/scorer.py SiteBatch), first use, and what the measuring command says of a site."""

import datetime
import io
import re
import time
from collections import Counter
from unittest.mock import patch

import redis
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo.errors import OperationFailure

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.notifications.models import MUserFeedNotification
from apps.reader.models import MCustomFeedIcon, UserSubscription
from apps.relevance import builder, fetched, models, scorer
from apps.relevance.access import relevance_profile_for
from apps.relevance.fetched import start_relevance
from apps.relevance.models import MRelevanceProfile, scores_key
from apps.relevance.scorer import forget_scores, score_stories
from apps.relevance.test_access import MONGO_WRITES, REDIS_READS
from apps.relevance.test_scorer import ScorerMixin
from apps.rss_feeds.models import Feed, MStarredStoryCounts, MStory
from apps.rss_feeds.tasks import IndexDiscoverStories
from apps.search.models import MUserSearch
from apps.social.models import MActivity
from apps.team.models import Team
from apps.team.state_move import run_state_move
from apps.team.tasks import MoveTeamState

# apps/relevance/test_fetched.py: these tests' own block of account and site ids.
FIRST_FETCHED_USER_ID = 913000
FIRST_FETCHED_FEED_ID = 991003000
# apps/relevance/test_fetched.py: Test_RelevanceFetchedHandOver's own block of account, site and team ids.
HAND_OVER_IDS = (("auth_user", 923000), ("feeds", 992003000), ("team_team", 923000))
# apps/relevance/test_fetched.py: the two sides finding who a fetch scores starts from (FetchedMixin.found_from).
RECENT, SUBSCRIBED = "recent", "subscribed"
CLASSIFIER_COLLECTIONS = {
    document._get_collection_name()
    for document in (
        MClassifierFeed,
        MClassifierAuthor,
        MClassifierTitle,
        MClassifierTag,
        MClassifierText,
        MClassifierUrl,
    )
}


def tables(queries):
    """The table each captured SQL query reads, in order."""
    return [query["sql"].split('FROM "')[1].split('"')[0] for query in queries.captured_queries]


def named_accounts(queries):
    """The accounts each captured query of subscriptions names by id (user_id IN), sorted, query by query."""
    return [
        sorted(int(account_id) for account_id in named.split(","))
        for query in queries.captured_queries
        for named in re.findall(r'"reader_usersubscription"\."user_id" IN \(([^)]*)\)', query["sql"])
    ]


class FetchedMixin(ScorerMixin):
    """apps/relevance/test_fetched.py: the team and accounts of apps/relevance/test_access.py RelevanceMixin in an id
    block of their own, with sites counted as a fetch reads them and fetches whose queued tasks are kept off the dev
    broker."""

    first_ids = (("auth_user", FIRST_FETCHED_USER_ID), ("feeds", FIRST_FETCHED_FEED_ID))

    def setUp(self):
        super().setUp()
        self.fetched_sites = []
        self.addCleanup(self.delete_cluster_claims)
        # apps/relevance/test_fetched.py: the accounts that use relevance are kept in a sorted set of these tests'
        # own, so what finding who a fetch scores asks depends on these tests alone, whatever other runs sharing this
        # Redis add to the real one or take from it.
        self.accounts_key = "%s:%s" % (models.RELEVANCE_ACCOUNTS_KEY, FIRST_FETCHED_USER_ID)
        self.patch(models, "RELEVANCE_ACCOUNTS_KEY", new=self.accounts_key)
        self.addCleanup(self.relevance_redis.delete, self.accounts_key)

    def found_from(self, feed, side):
        """The site counted so that finding who a fetch of it scores starts from side (apps/relevance/fetched.py
        _found_candidates): RECENT, the accounts that used relevance most recently, for a site counting at least as
        many Premium Archive subscribers as accounts use relevance, or SUBSCRIBED, its own subscriptions, for one
        counting fewer."""
        Feed.objects.filter(pk=feed.pk).update(archive_subscribers=10**6 if side == RECENT else 0)

    def delete_cluster_claims(self):
        """The claim a fetch with new stories on an Archive site takes to cluster them (apps/rss_feeds/models.py
        Feed.add_update_stories), kept in a Redis the dev server shares."""
        claims = ["cluster_queued:%s" % feed_id for feed_id in self.fetched_sites]
        if claims:
            redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL).delete(*claims)

    def person(self, username, plan="archive"):
        return self.reader(username, plan, premium_expire=self.now + self.days(30))

    def counted(self, feed, archive_subscribers=1):
        """The site as its subscriber count and discovery indexing leave it for a fetch."""
        Feed.objects.filter(pk=feed.pk).update(archive_subscribers=archive_subscribers, discover_indexed=True)
        return Feed.objects.get(pk=feed.pk)

    def follows(self, feed, *users, active=True):
        for user in users:
            UserSubscription.objects.update_or_create(user=user, feed=feed, defaults={"active": active})

    def using(self, user, seconds_ago=0):
        """The account counted among those that use relevance, last seconds_ago seconds ago."""
        self.relevance_redis.zadd(models.RELEVANCE_ACCOUNTS_KEY, {user.pk: time.time() - seconds_ago})

    def entries(self, feed, *titles):
        """New stories as a fetch hands them to Feed.add_update_stories."""
        published = datetime.datetime.utcnow() - datetime.timedelta(hours=2)
        entries = []
        for title in titles:
            guid = "%s-%s" % (feed.pk, title)
            story_hash = MStory.feed_guid_hash_unsaved(feed.pk, guid)
            self.story_titles[story_hash] = title
            entries.append(
                {
                    "story_hash": story_hash,
                    "guid": guid,
                    "title": title,
                    "published": published,
                    "story_content": "<p>%s</p>" % title,
                    "author": "",
                    "link": "https://%s.example/%s" % (feed.feed_title, title.replace(" ", "-")),
                }
            )
        return entries

    def fetch(self, feed, *titles):
        """A fetch storing new stories on the site: (their hashes, the scoring linked to their embeddings, or None,
        and what the fetch asked of SQL, Mongo and Redis). Neither the embeddings, the clustering nor the scoring
        reach the dev broker."""
        from apps.clustering.tasks import ComputeStoryClusters
        from apps.relevance.tasks import ScoreFetchedStories

        feed = Feed.objects.get(pk=feed.pk)
        entries = self.entries(feed, *titles)
        self.fetched_sites.append(feed.pk)
        with patch.object(IndexDiscoverStories, "apply_async") as embeddings, patch.object(
            ComputeStoryClusters, "apply_async"
        ), patch.object(ScoreFetchedStories, "apply_async") as scoring, CaptureQueriesContext(
            connection
        ) as queries, self.mongo_calls() as calls, self.redis_commands() as commands:
            result = feed.add_update_stories(entries, {})
        # apps/relevance/test_fetched.py: the fetch never queues the scoring itself.
        scoring.assert_not_called()
        link = embeddings.call_args.kwargs.get("link") if embeddings.called else None
        return result["new_story_hashes"], link, {"sql": tables(queries), "mongo": calls, "redis": commands}

    def score_fetched(self, feed, *stories):
        """The task a fetch links to its new stories' embeddings, run in place for these stories."""
        from apps.relevance.tasks import ScoreFetchedStories

        return ScoreFetchedStories(feed_id=feed.pk, story_hashes=[story.story_hash for story in stories])

    def kept_titles(self, key, feed):
        """The titles of the stories the profile key has scores kept for on the site."""
        return {
            self.story_titles.get(story_hash, story_hash)
            for story_hash in self.relevance_redis.hkeys(scores_key(key.account_id, key.scope, feed.pk))
        }


class Test_RelevanceFetchHook(FetchedMixin, TestCase):
    def test_a_fetch_links_scoring_to_its_new_stories_embeddings_and_asks_nothing_of_relevance_itself(self):
        free, premium = self.solo["free"][0], self.solo["premium"][0]
        archive = self.solo["archive"][0]
        never, muting = self.person("never"), self.person("muting")
        self.using(archive)
        self.using(muting)
        self.using(self.owner)
        plain = self.counted(self.site("plain"), archive_subscribers=0)
        self.follows(plain, free, premium)
        unused = self.counted(self.site("unused"))
        self.follows(unused, never)
        used = self.counted(self.site("used"))
        self.follows(used, archive)
        muted = self.counted(self.site("muted"))
        self.follows(muted, never)
        self.follows(muted, muting, active=False)
        kinds = {
            "free and Premium": plain,
            "never used": unused,
            "used": used,
            "muted": muted,
            "team": self.counted(self.harbor),
        }

        costs = {}
        for kind, feed in kinds.items():
            with self.subTest(kind=kind):
                new_hashes, link, cost = self.fetch(feed, "%s one" % kind, "%s two" % kind)
                self.assertEqual(len(new_hashes), 2)
                # apps/relevance/test_fetched.py: nothing of relevance is read or written in the fetch.
                self.assertFalse([table for table in cost["sql"] if table.startswith(("reader_", "team_"))])
                self.assertFalse([call for call in cost["mongo"] if call[0].startswith("relevance")])
                self.assertFalse(
                    [command for command in cost["redis"] if any(arg.startswith("RLV") for arg in command)]
                )
                costs[kind] = (
                    cost["sql"],
                    sorted(cost["mongo"]),
                    [
                        [command[0]] + [arg.replace(str(feed.pk), "<site>") for arg in command[1:2]]
                        for command in cost["redis"]
                    ],
                )
                if kind == "free and Premium":
                    self.assertIsNone(link)
                    continue
                # apps/relevance/test_fetched.py: run once the embeddings are written, the linked task scores the new
                # stories for whoever ranks the site and uses relevance.
                link()
                self.assertEqual(
                    {
                        "used": self.kept_titles(self.key(archive), used),
                        "team": self.kept_titles(self.key(self.owner, self.team_scope), self.harbor),
                        "never used": self.kept_titles(self.key(never), unused),
                        "muted": self.kept_titles(self.key(muting), muted)
                        | self.kept_titles(self.key(never), muted),
                    }[kind],
                    {"%s one" % kind, "%s two" % kind} if kind in ("used", "team") else set(),
                )
        # apps/relevance/test_fetched.py: what a fetch asks is the same on every Archive site, whoever follows it.
        archive_costs = [costs[kind] for kind in ("never used", "used", "muted", "team")]
        self.assertEqual(archive_costs, [archive_costs[0]] * 4)


class Test_RelevanceFetchedStories(FetchedMixin, TestCase):
    def test_finding_who_to_score_costs_two_counts_one_query_and_one_lookup_and_a_site_nobody_ranks_nothing_more(
        self,
    ):
        free, premium = self.solo["free"][0], self.solo["premium"][0]
        archive = self.solo["archive"][0]
        never, never_either, muting = (self.person(name) for name in ("never", "never-either", "muting"))
        self.using(archive)
        self.using(muting)
        self.using(self.owner)
        plain, unused, used, muted = (self.site(name) for name in ("plain", "unused", "used", "muted"))
        self.follows(plain, free, premium)
        self.follows(unused, never, never_either)
        self.follows(used, archive)
        self.follows(muted, never)
        self.follows(muted, muting, active=False)
        # apps/relevance/test_fetched.py: the team's folders as its owner sees them, cached as any story list leaves
        # them, so scoring the team's profile alone and in the task reads them alike.
        relevance_profile_for(User.objects.get(pk=self.owner.pk), self.harbor.pk)

        def cost(run):
            with CaptureQueriesContext(
                connection
            ) as queries, self.mongo_calls() as calls, self.redis_commands() as commands:
                run()
            return {
                "sql": tables(queries),
                "mongo": ["%s.%s" % call for call in calls],
                # apps/relevance/test_fetched.py: each command and the key it names, which holds no story hash.
                "redis": [command[:2] for command in commands],
            }

        def fetched_cost(feed, title="New"):
            story = self.story(feed, "%s on %s" % (title, feed.feed_title))
            return cost(lambda: self.score_fetched(feed, story))

        # apps/relevance/test_fetched.py: how many accounts use relevance, and the site's count of Premium Archive
        # subscribers, which counts fewer, so its own subscriptions are read.
        counted = ["ZCARD", self.accounts_key]
        nothing = {"sql": ["feeds", "reader_usersubscription"], "mongo": []}
        self.assertEqual(fetched_cost(plain), dict(nothing, redis=[counted]))
        # apps/relevance/test_fetched.py: one lookup for every Premium Archive subscriber together.
        with self.redis_commands() as commands:
            self.assertEqual(
                fetched_cost(unused), dict(nothing, redis=[counted, ["ZMSCORE", self.accounts_key]])
            )
        self.assertEqual(
            [command for command in commands if command[0] == "ZMSCORE"],
            [["ZMSCORE", self.accounts_key] + sorted([str(never.pk), str(never_either.pk)])],
        )
        # apps/relevance/test_fetched.py: a muted subscription is never asked about, so the lookup names only the
        # account that follows the site unmuted.
        with self.redis_commands() as commands:
            self.assertEqual(
                fetched_cost(muted), dict(nothing, redis=[counted, ["ZMSCORE", self.accounts_key]])
            )
        self.assertEqual(
            [command for command in commands if command[0] == "ZMSCORE"],
            [["ZMSCORE", self.accounts_key, str(never.pk)]],
        )

        # apps/relevance/test_fetched.py: a site that is ranked costs the finding, one read of its new stories, and
        # one profile's scoring as the scorer costs it alone: for a team's site, one more query of the seats on teams
        # holding it, and the team's profile scored once. A site counting at least as many Premium Archive
        # subscribers as accounts use relevance is found from those accounts, the most recent first, instead.
        for feed, key, finding in (
            (used, self.key(archive), ["feeds", "reader_usersubscription"]),
            (
                self.harbor,
                self.key(self.owner, self.team_scope),
                ["feeds", "reader_usersubscription", "team_teammember"],
            ),
        ):
            for side, lookup in ((SUBSCRIBED, "ZMSCORE"), (RECENT, "ZREVRANGE")):
                with self.subTest(site=feed.feed_title, side=side):
                    self.found_from(feed, side)
                    alone_stories = self.formatted(self.story(feed, "Alone from %s" % side))
                    alone = cost(lambda: score_stories(key, alone_stories))
                    forget_scores(key)
                    self.assertEqual(
                        fetched_cost(feed, "New from %s" % side),
                        {
                            "sql": finding + alone["sql"],
                            "mongo": ["stories.find"] + alone["mongo"],
                            "redis": [counted, [lookup, self.accounts_key]] + alone["redis"],
                        },
                    )
                    self.assertTrue(alone["redis"])

    def test_a_sites_new_stories_and_only_those_are_scored_once_for_each_profile_that_ranks_it(self):
        archive, pro = self.solo["archive"][0], self.solo["pro"][0]
        never, muting = self.person("never"), self.person("muting")
        for user in (archive, pro, muting, self.owner, self.rosa):
            self.using(user)
        commons = self.site("commons")
        self.follows(commons, archive, pro, never)
        self.follows(commons, muting, active=False)
        # apps/relevance/test_fetched.py: rosa follows a site of the team's on her own account too, and a person
        # with no team follows it as well.
        self.follows(self.harbor, self.rosa, archive)
        new = {}
        for feed in (commons, self.harbor, self.weather, self.hers):
            self.story(feed, "Older on %s" % feed.feed_title, days_ago=3)
            new[feed.pk] = [self.story(feed, "%s %s" % (feed.feed_title, name)) for name in ("one", "two")]

        outcomes = {
            feed.feed_title: self.score_fetched(feed, *new[feed.pk])["profiles"]
            for feed in (commons, self.harbor, self.weather, self.hers)
        }

        team = self.key(self.owner, self.team_scope)
        kept = {
            (user, feed.feed_title): self.kept_titles(key, feed)
            for user, key, feed in (
                ("archive", self.key(archive), commons),
                ("pro", self.key(pro), commons),
                ("never", self.key(never), commons),
                ("muting", self.key(muting), commons),
                ("team", team, self.harbor),
                ("owner", self.key(self.owner), self.harbor),
                ("rosa", self.key(self.rosa), self.harbor),
                ("archive", self.key(archive), self.harbor),
                ("owner", self.key(self.owner), self.weather),
                ("team", team, self.weather),
                ("rosa", self.key(self.rosa), self.hers),
                ("team", team, self.hers),
            )
        }
        self.assertEqual(
            kept,
            {
                ("archive", "commons"): {"commons one", "commons two"},
                ("pro", "commons"): {"commons one", "commons two"},
                ("never", "commons"): set(),
                ("muting", "commons"): set(),
                ("team", "harbor"): {"harbor one", "harbor two"},
                ("owner", "harbor"): set(),
                ("rosa", "harbor"): set(),
                ("archive", "harbor"): {"harbor one", "harbor two"},
                ("owner", "weather"): {"weather one", "weather two"},
                ("team", "weather"): set(),
                ("rosa", "hers"): {"hers one", "hers two"},
                ("team", "hers"): set(),
            },
        )
        # apps/relevance/test_fetched.py: the team's site is scored once, for the team, beside the person with no
        # team who follows it, and never for a teammate's own profile.
        self.assertEqual(outcomes, {"commons": 2, "harbor": 2, "weather": 1, "hers": 1})
        # apps/relevance/test_fetched.py: found from the accounts that used relevance most recently rather than from
        # the site's subscriptions, each site's fetch finds the same profiles in the same order.
        for feed in (commons, self.harbor, self.weather, self.hers):
            with self.subTest(site=feed.feed_title):
                self.found_from(feed, SUBSCRIBED)
                subscribed = fetched.fetch_candidates(feed.pk)
                self.found_from(feed, RECENT)
                self.assertEqual(fetched.fetch_candidates(feed.pk), subscribed)
                self.assertTrue([candidate for candidate in subscribed if candidate.reason == fetched.SCORED])

    def test_past_the_cap_the_profiles_used_longest_ago_are_left_for_their_lists(self):
        busy = self.site("busy")
        people = {name: self.person(name) for name in ("oldest", "newest", "middle")}
        self.follows(busy, *people.values())
        for name, seconds_ago in (("oldest", 300), ("newest", 100), ("middle", 200)):
            self.using(people[name], seconds_ago)

        for side in (SUBSCRIBED, RECENT):
            with self.subTest(side=side):
                self.found_from(busy, side)
                story = self.story(busy, "Busy news from %s" % side)

                with patch.object(fetched, "FETCH_PROFILES_CAP", 2):
                    outcome = self.score_fetched(busy, story)

                self.assertEqual(
                    {
                        name: "Busy news from %s" % side in self.kept_titles(self.key(user), busy)
                        for name, user in people.items()
                    },
                    {"newest": True, "middle": True, "oldest": False},
                )
                self.assertEqual((outcome["profiles"], outcome["past_cap"]), (2, 1))

        # apps/relevance/test_fetched.py: found from the accounts that used relevance most recently, one at a time,
        # the finding stops once it has the cap, and never asks about the account that used it longest ago.
        self.found_from(busy, RECENT)
        story = self.story(busy, "Busy news, one at a time")
        with patch.object(fetched, "FETCH_PROFILES_CAP", 2), patch.object(
            fetched, "FETCH_FINDING_BATCH", 1
        ), CaptureQueriesContext(connection) as queries, self.redis_commands() as commands:
            outcome = self.score_fetched(busy, story)
        self.assertEqual(named_accounts(queries), [[people["newest"].pk], [people["middle"].pk]])
        self.assertEqual(
            [command[:4] for command in commands if command[0] == "ZREVRANGE"],
            [["ZREVRANGE", self.accounts_key, "0", "0"], ["ZREVRANGE", self.accounts_key, "1", "1"]],
        )
        self.assertEqual((outcome["profiles"], outcome["past_cap"]), (2, 0))
        self.assertNotIn("Busy news, one at a time", self.kept_titles(self.key(people["oldest"]), busy))

    def test_a_site_found_in_many_batches_counts_each_account_once_and_asks_and_finds_what_it_always_has(
        self,
    ):
        archive = self.solo["archive"][0]
        self.follows(self.harbor, archive, self.tomas, self.rosa, self.marta)
        # apps/relevance/test_fetched.py: the newest first, three teammates who read harbor through the team's
        # profile and so bring none, a person on no team, then the owner, whose profile is the team's.
        order = (self.tomas, self.rosa, self.marta, archive, self.owner)
        for place, user in enumerate(order):
            self.using(user, 100 * (place + 1))
        self.found_from(self.harbor, RECENT)
        reads = Counter()
        candidate = fetched._candidate

        class Read(fetched.FetchCandidate):
            """A FetchCandidate that counts each time the finding asks whether it has a profile."""

            __slots__ = ()

            @property
            def key(self):
                reads[self.user_id] += 1
                return tuple.__getitem__(self, 1)

        def counted(row, last_used, seats):
            return Read(*candidate(row, last_used, seats))

        with patch.object(fetched, "FETCH_FINDING_BATCH", 1), patch.object(
            fetched, "_candidate", counted
        ), CaptureQueriesContext(connection) as queries, self.redis_commands() as commands:
            found = fetched.fetch_candidates(self.harbor.pk)
        asked_of_each = dict(reads)

        # apps/relevance/test_fetched.py: every account is counted as its own batch brings it, so each is asked
        # about as often as any other, whichever batch found it.
        self.assertEqual(set(asked_of_each), {user.pk for user in order})
        self.assertEqual(len(set(asked_of_each.values())), 1)
        self.assertEqual(
            [(found_one.user_id, found_one.reason, tuple(found_one)[1]) for found_one in found],
            [
                (archive.pk, fetched.SCORED, self.key(archive)),
                (self.owner.pk, fetched.SCORED, self.key(self.owner, self.team_scope)),
                (self.tomas.pk, fetched.TEAM_SITE, None),
                (self.rosa.pk, fetched.TEAM_SITE, None),
                (self.marta.pk, fetched.TEAM_SITE, None),
            ],
        )
        self.assertEqual(named_accounts(queries), [[user.pk] for user in order])
        self.assertEqual(
            tables(queries),
            ["feeds"]
            + ["reader_usersubscription", "team_teammember"] * 3
            + ["reader_usersubscription"]
            + ["reader_usersubscription", "team_teammember"],
        )
        self.assertEqual(
            [command[2:4] for command in commands if command[0] == "ZREVRANGE"],
            [[str(place), str(place)] for place in range(len(order) + 1)],
        )

    def test_finding_who_to_score_asks_one_count_when_nobody_uses_relevance_and_then_only_about_those_who_do(
        self,
    ):
        readers = [self.person("reader-%s" % number) for number in range(6)]
        busy = self.site("busy")
        self.follows(busy, *readers)
        Feed.objects.filter(pk=busy.pk).update(archive_subscribers=len(readers))
        story = self.story(busy, "Busy news")

        with CaptureQueriesContext(
            connection
        ) as queries, self.mongo_calls() as calls, self.redis_commands() as commands:
            outcome = self.score_fetched(busy, story)

        self.assertEqual(
            (tables(queries), calls, commands, outcome["profiles"]),
            ([], [], [["ZCARD", self.accounts_key]], 0),
        )

        # apps/relevance/test_fetched.py: two of the site's six Premium Archive subscribers use relevance, so the site
        # counts more and the accounts using it are asked about: the one query of its subscriptions names those two
        # alone, however many follow the site.
        self.using(readers[4], 100)
        self.using(readers[1], 200)
        later = self.story(busy, "Later news")
        with CaptureQueriesContext(connection) as queries, self.redis_commands() as commands:
            outcome = self.score_fetched(busy, later)

        self.assertEqual(named_accounts(queries), [sorted([readers[1].pk, readers[4].pk])])
        self.assertEqual(
            [command[:2] for command in commands][:2],
            [["ZCARD", self.accounts_key], ["ZREVRANGE", self.accounts_key]],
        )
        self.assertEqual(
            [
                number
                for number, user in enumerate(readers)
                if "Later news" in self.kept_titles(self.key(user), busy)
            ],
            [1, 4],
        )
        self.assertEqual(outcome["profiles"], 2)

    def test_a_profile_whose_scoring_fails_leaves_the_others_scored_and_running_out_of_time_stops_quietly(
        self,
    ):
        site = self.site("shaky")
        people = {name: self.person(name) for name in ("first", "second", "third")}
        self.follows(site, *people.values())
        for seconds_ago, name in enumerate(("first", "second", "third")):
            self.using(people[name], seconds_ago * 100)
        learned_profile = scorer.learned_profile

        def failing(account, error):
            def learned(key):
                if key.account_id == people[account].pk:
                    raise error
                return learned_profile(key)

            return learned

        story = self.story(site, "Shaky news")
        with patch.object(scorer, "learned_profile", side_effect=failing("first", OperationFailure("lost"))):
            outcome = self.score_fetched(site, story)
        self.assertEqual(
            {name: self.kept_titles(self.key(user), site) for name, user in people.items()},
            {"first": set(), "second": {"Shaky news"}, "third": {"Shaky news"}},
        )
        self.assertEqual((outcome["profiles"], outcome["failed"]), (2, 1))

        later = self.story(site, "Later news")
        with patch.object(scorer, "learned_profile", side_effect=failing("second", SoftTimeLimitExceeded())):
            outcome = self.score_fetched(site, later)
        self.assertEqual(
            {name: "Later news" in self.kept_titles(self.key(user), site) for name, user in people.items()},
            {"first": True, "second": False, "third": False},
        )
        self.assertEqual((outcome["profiles"], outcome["past_cap"], outcome["failed"]), (1, 2, 0))

    def test_a_story_whose_embedding_is_not_ready_is_not_kept_so_its_list_scores_it(self):
        archive, site = self.solo["archive"]
        key = self.similar_profile(archive, site)
        near = self.embed(self.story(site, "Lighthouse tour"), 1.0, 0.2, offset=40)
        late = self.story(site, "Late embedding")

        outcome = self.score_fetched(site, near, late)

        self.assertEqual(
            self.kept_titles(key, site) & {"Lighthouse tour", "Late embedding"}, {"Lighthouse tour"}
        )
        self.assertEqual((outcome["profiles"], outcome["pending"]), (1, 1))


class Test_RelevanceFetchBatch(FetchedMixin, TestCase):
    def test_a_batch_scores_every_profile_as_it_would_alone_reading_training_and_embeddings_once(self):
        archive, pro = self.solo["archive"][0], self.solo["pro"][0]
        self.follows(self.harbor, archive, pro)
        self.indexed(self.harbor)
        self.recent_stories(self.harbor, 24, axis=0)
        # apps/relevance/test_fetched.py: what each profile learned from, a press on a story in a direction of its
        # own: rosa's for the team, and each person's own.
        for user, title, offset in (
            (self.rosa, "Regatta report", 40),
            (archive, "Ferry schedule", 60),
            (pro, "Fish market", 80),
        ):
            self.pressed(user, self.embed(self.story(self.harbor, title), 1.0, offset=offset), 1)
        # apps/relevance/test_fetched.py: the team likes Regatta on the site, and the person with Premium Archive
        # dislikes Delays on it and likes Market everywhere.
        self.train_title(self.owner, self.harbor, "Regatta", 1)
        self.train_title(archive, self.harbor, "Delays", -1)
        self.train_title(archive, None, "Market", 1, scope="global")
        keys = [self.key(self.owner, self.team_scope), self.key(archive), self.key(pro)]
        for key in keys:
            self.assertEqual(self.rebuild(key.account_id, key.scope), builder.REBUILT)
        new = [
            self.embed(self.story(self.harbor, "Regatta day"), 1.0, 0.2, offset=40),
            self.embed(self.story(self.harbor, "Ferry delays"), 1.0, 0.2, offset=60),
            self.embed(self.story(self.harbor, "Market report"), 1.0, 0.2, offset=80),
            self.embed(self.story(self.harbor, "Quiet news"), 1.0, offset=200),
            self.story(self.harbor, "No embedding yet"),
        ]
        stories = self.formatted(*new)

        def classifier_finds(calls):
            return Counter(
                collection
                for collection, call in calls
                if call == "find" and collection in CLASSIFIER_COLLECTIONS
            )

        self.asked.clear()
        with self.mongo_calls() as calls:
            alone = {key: score_stories(key, stories) for key in keys}
        alone_finds, alone_asks = classifier_finds(calls), list(self.asked)
        kept_alone = {key: self.relevance_redis.hgetall(scores_key(*key, self.harbor.pk)) for key in keys}
        for key in keys:
            forget_scores(key, [self.harbor.pk])

        self.asked.clear()
        with self.mongo_calls() as calls:
            outcome = self.score_fetched(self.harbor, *new)
        batch_finds, batch_asks = classifier_finds(calls), list(self.asked)

        self.assertEqual(outcome["profiles"], 3)
        self.assertEqual(
            {key: self.relevance_redis.hgetall(scores_key(*key, self.harbor.pk)) for key in keys}, kept_alone
        )
        self.assertEqual(
            {
                key: {
                    story_hash: entry._replace(cached=False)
                    for story_hash, entry in score_stories(key, stories).items()
                }
                for key in keys
            },
            {
                key: {story_hash: entry._replace(cached=False) for story_hash, entry in answers.items()}
                for key, answers in alone.items()
            },
        )
        # apps/relevance/test_fetched.py: what the stories' training and embeddings were, so the comparison above
        # covers every part of the score.
        tiers = {
            self.story_titles[story_hash]: entry.reasons[0] for story_hash, entry in alone[keys[1]].items()
        }
        self.assertEqual(
            (tiers["Ferry delays"], tiers["Market report"], alone[keys[0]][new[0].story_hash].reasons[0]),
            ("T-title", "T+title", "T+title"),
        )
        self.assertTrue(all(answers[new[4].story_hash].pending for answers in alone.values()))
        # apps/relevance/test_fetched.py: alone, the team's and the person's training on the site are each read with
        # their own finds, beside the person's global training; together, the site's training is read once.
        site_only = MClassifierFeed._get_collection_name()
        self.assertEqual(
            (alone_finds, batch_finds),
            (
                {name: 2 if name == site_only else 3 for name in CLASSIFIER_COLLECTIONS},
                {name: 1 if name == site_only else 2 for name in CLASSIFIER_COLLECTIONS},
            ),
        )
        self.assertEqual((len(alone_asks), batch_asks), (3, [sorted(story.story_hash for story in new)]))

    def test_a_batch_profile_read_before_its_learning_changed_and_was_forgotten_keeps_nothing_of_it(self):
        first, second = self.solo["archive"][0], self.solo["pro"][0]
        pier = self.site("pier")
        self.follows(pier, first, second)
        self.found_from(pier, RECENT)
        for user in (first, second):
            self.learned_affinity(user, pier, 1, 0.5)
        # apps/relevance/test_fetched.py: the first is scored first, and its learning changes once its profile is read.
        self.using(first, 100)
        self.using(second, 200)
        story = self.story(pier, "Pier news")

        with self.relearned_once_read(first, pier) as relearned:
            outcome = self.score_fetched(pier, story)

        self.assertEqual((outcome["profiles"], relearned), (2, [first.pk]))
        self.assertIsNone(self.kept(self.key(first), pier, story))
        self.assertEqual(self.kept(self.key(second), pier, story).split("|")[::2], ["1", "F+"])
        self.assertEqual(self.tiers(self.key(first), story), {"Pier news": (scorer.LESS_RELEVANT, ("F-",))})

    def test_a_training_change_made_while_a_batch_scores_keeps_nothing_computed_from_the_training_read_before_it(
        self,
    ):
        first, second = self.solo["archive"][0], self.solo["pro"][0]
        pier = self.site("pier")
        self.follows(pier, first, second)
        self.found_from(pier, RECENT)
        for user in (first, second):
            self.train_title(user, pier, "gala", 1)
        # apps/relevance/test_fetched.py: the first is scored first, the second after it, in one batch.
        self.using(first, 100)
        self.using(second, 200)
        story = self.story(pier, "Gala night")
        read_training = scorer.site_classifiers
        changed = []

        def read_then_change(feed_id, account_ids):
            """The batch's reading of the site's training, and right after it, before the second profile's turn,
            the second account's like of gala turned into a dislike through the trainer."""
            training = read_training(feed_id, account_ids)
            if not changed:
                changed.append(feed_id)
                response = self.client_for(User.objects.get(pk=second.pk)).post(
                    "/classifier/save", {"feed_id": pier.pk, "dislike_title": "gala"}
                )
                self.assertEqual(response.status_code, 200)
            return training

        with patch.object(
            scorer, "site_classifiers", side_effect=read_then_change
        ), self.redis_commands() as commands:
            outcome = self.score_fetched(pier, story)

        self.assertEqual((outcome["profiles"], changed), (2, [pier.pk]))
        self.assertEqual(self.kept(self.key(first), pier, story).split("|")[::2], ["2", "T+title"])
        self.assertIsNone(self.kept(self.key(second), pier, story))
        self.assertEqual(
            self.tiers(self.key(second), story), {"Gala night": (scorer.NOT_RELEVANT, ("T-title",))}
        )
        self.assertEqual(self.kept(self.key(second), pier, story).split("|")[::2], ["-2", "T-title"])
        # apps/relevance/test_fetched.py: each profile's score generations are read once, both before the batch read
        # anyone's training, and the site's training once for both.
        self.assertEqual(
            [command[1] for command in commands if command[0] == "HMGET" and command[1].startswith("RLVv:")],
            [models.score_generations_key(user.pk, models.SCOPE_PERSONAL) for user in (first, second)],
        )


class Test_RelevanceFirstUse(FetchedMixin, TestCase):
    def test_first_use_counts_the_profile_used_and_queues_indexing_of_the_sites_not_indexed_yet(self):
        rosa = User.objects.get(pk=self.rosa.pk)
        indexed_own, muted_own = self.site("indexed-own"), self.site("muted-own")
        self.follows(indexed_own, rosa)
        self.follows(muted_own, rosa, active=False)
        self.indexed(indexed_own)
        self.addCleanup(lambda: MUserSearch.objects(user_id=rosa.pk).delete())
        key = relevance_profile_for(rosa, self.city.pk)
        self.assertEqual(key, self.key(self.owner, self.team_scope))

        with patch.object(MUserSearch, "schedule_remaining_discover_feeds", autospec=True) as schedule:
            queued = start_relevance(rosa, key)

        # apps/relevance/test_fetched.py: her own site and the team's sites she sees, but not the one hidden from her,
        # the one already indexed or the one she muted.
        expected = sorted([self.hers.pk, self.city.pk, self.harbor.pk])
        self.assertEqual(queued, expected)
        self.assertEqual([call.args[1] for call in schedule.call_args_list], [expected])
        self.assertIsNotNone(
            MRelevanceProfile.objects(account_id=self.owner.pk, scope=self.team_scope).first().used_date
        )
        # apps/relevance/test_fetched.py: the team's profile is kept on the owner's account, which is the one counted
        # among those that use relevance.
        self.assertEqual(
            [
                self.relevance_redis.zscore(models.RELEVANCE_ACCOUNTS_KEY, user.pk) is not None
                for user in (self.owner, rosa)
            ],
            [True, False],
        )


class Test_RelevanceMeasureFetched(FetchedMixin, TestCase):
    def test_the_measure_says_whose_profiles_a_fetch_scores_and_why_and_writes_nothing(self):
        free, archive = self.solo["free"][0], self.solo["archive"][0]
        never, muting = self.person("never"), self.person("muting")
        self.follows(self.harbor, self.rosa, archive, free, never)
        self.follows(self.harbor, muting, active=False)
        for user, seconds_ago in ((archive, 100), (self.owner, 200), (self.rosa, 300), (muting, 0)):
            self.using(user, seconds_ago)
        self.counted(self.harbor)
        quiet = self.site("quiet")
        self.follows(quiet, archive)

        def measured(feed):
            output = io.StringIO()
            with self.mongo_calls() as calls, self.redis_commands() as commands, patch.object(
                fetched, "FETCH_PROFILES_CAP", 1
            ):
                call_command("relevance_measure", "--fetched", str(feed.pk), stdout=output)
            self.assertFalse([call for call in calls if call[1] in MONGO_WRITES])
            self.assertFalse([command for command in commands if command[0] not in REDIS_READS])
            return [line.split(None, 1) for line in output.getvalue().splitlines()[2:]], output.getvalue()

        lines, output = measured(self.harbor)
        self.assertIn("harbor (%s): 6 subscribers, 5 with Premium Archive or higher" % self.harbor.pk, output)
        self.assertIn("a fetch of new stories scores them for 1 profiles", output)
        reasons = {username: reason.split(", last used")[0] for username, reason in lines}
        self.assertEqual(
            reasons,
            {
                "solo-archive": "scored, under their own profile",
                "owner": "not scored: past the 1 profiles a fetch scores, so their list scores it when it opens, "
                "under the team Harbor Dispatch's profile, kept on its owner's account",
                "rosa": "not scored: a site of the team Harbor Dispatch, which the team's profile ranks",
                "solo-free": "not scored: free has no relevance",
                "never": "not scored: has never used relevance",
                "muting": "not scored: muted",
            },
        )
        self.assertEqual([username for username, _ in lines][:2], ["solo-archive", "owner"])

        lines, output = measured(quiet)
        self.assertIn("scores nothing, since it isn't indexed for discovery", output)
        self.assertEqual(
            MRelevanceProfile.objects(
                account_id__gte=FIRST_FETCHED_USER_ID, account_id__lt=FIRST_FETCHED_USER_ID + 1000
            ).count(),
            0,
        )


class Test_RelevanceFetchedHandOver(FetchedMixin, TestCase):
    first_ids = HAND_OVER_IDS

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_moved_documents)

    def delete_moved_documents(self):
        """What a hand over's move of the team's state writes to Mongo for these tests' accounts
        (apps/team/state_move.py)."""
        user_ids = list(
            User.objects.filter(pk__gte=HAND_OVER_IDS[0][1], pk__lt=HAND_OVER_IDS[0][1] + 1000).values_list(
                "pk", flat=True
            )
        )
        for document in (MUserFeedNotification, MCustomFeedIcon, MStarredStoryCounts, MActivity):
            document.objects(user_id__in=user_ids).delete()

    def test_a_team_site_is_scored_on_the_account_holding_the_teams_state_while_a_hand_over_moves_it(self):
        held, handed = self.key(self.owner, self.team_scope), self.key(self.marta, self.team_scope)
        # apps/relevance/test_fetched.py: marta follows harbor on her own too, a copy that rests while it is a team
        # site of hers, and the owner hands her the team, whose move to her account is still to run.
        self.own_folders(self.marta, [{"Mine": [self.harbor.pk]}])
        with patch.object(MoveTeamState, "delay"):
            asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
            self.assertEqual(asked["code"], 1, asked)
            accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)
            self.assertEqual(accepted["code"], 1, accepted)
        self.assertEqual(
            Team.objects.filter(pk=self.team.pk).values_list("owner_id", "state_user_id").get(),
            (self.marta.pk, self.owner.pk),
        )

        self.using(self.owner)
        self.using(self.marta)
        moving = self.score_fetched(self.harbor, self.story(self.harbor, "Harbor while moving"))
        self.assertEqual(
            (
                self.kept_titles(held, self.harbor),
                self.kept_titles(handed, self.harbor),
                self.kept_titles(self.key(self.owner), self.harbor),
                self.kept_titles(self.key(self.marta), self.harbor),
                moving["profiles"],
            ),
            ({"Harbor while moving"}, set(), set(), set(), 1),
        )

        # apps/relevance/test_fetched.py: once the move has switched the team's sites over, they are scored on the new
        # owner's account, and the scores kept on the previous owner's are forgotten with the rest of the team's
        # relevance there (apps/relevance/handover.py).
        self.committed(run_state_move, self.team.pk)
        self.assertIsNone(Team.objects.get(pk=self.team.pk).state_user_id)
        self.using(self.owner)
        self.using(self.marta)
        moved = self.score_fetched(self.harbor, self.story(self.harbor, "Harbor once moved"))
        self.assertEqual(
            (
                self.kept_titles(held, self.harbor),
                self.kept_titles(handed, self.harbor),
                self.kept_titles(self.key(self.marta), self.harbor),
                moved["profiles"],
            ),
            (set(), {"Harbor once moved"}, set(), 1),
        )
