"""The tier relevance gives each story for a profile (apps/relevance/scorer.py): presses and the story's own training
as floors, the score from similarity and site affinity cut into five tiers, the reasons, whose training scores a team's
sites, the cache that keeps scores per profile and site, forgetting it, and what a call costs."""

import contextlib
import io
from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.relevance import builder, scorer, vectors
from apps.relevance.access import relevance_profile_for
from apps.relevance.learned import learned_profile
from apps.relevance.management.commands import relevance_measure
from apps.relevance.models import (
    SCOPE_PERSONAL,
    MRelevanceFeedback,
    MRelevanceProfile,
    scored_sites_key,
    scores_key,
    team_scope,
)
from apps.relevance.scorer import (
    HIGHLY_RELEVANT,
    HIGHLY_RELEVANT_CUT,
    LESS_RELEVANT,
    LESS_RELEVANT_CUT,
    LIKELY_RELEVANT,
    LIKELY_RELEVANT_CUT,
    NEUTRAL,
    NOT_RELEVANT,
    NOT_RELEVANT_CUT,
    SCORE_DAYS_CAP,
    forget_scores,
    score_stories,
    tier_for,
)
from apps.relevance.test_builder import BuilderMixin
from apps.rss_feeds.models import Feed, MStory
from apps.team.test_folder_callers import CITY_HALL, FIRST_USER_ID

# apps/relevance/test_scorer.py: these tests' own block of account and site ids.
FIRST_SCORER_USER_ID = 912000
FIRST_SCORER_FEED_ID = 991002000
# apps/relevance/test_scorer.py: Test_RelevanceSearchWaits's own block.
FIRST_WAITS_USER_ID = 915000
FIRST_WAITS_FEED_ID = 991005000
# apps/relevance/test_scorer.py: the embedding reader the tests stand in for, to count its requests.
REAL_STORY_VECTORS = vectors.story_vectors
DAY = 24 * 60 * 60


class ScorerMixin(BuilderMixin):
    """apps/relevance/test_scorer.py: the team and accounts of apps/relevance/test_access.py RelevanceMixin in an id
    block of their own, with the stories' embeddings given by the tests (apps/relevance/test_builder.py)."""

    first_ids = (("auth_user", FIRST_SCORER_USER_ID), ("feeds", FIRST_SCORER_FEED_ID))

    def setUp(self):
        super().setUp()
        for document in (MClassifierAuthor, MClassifierTag):
            self.addCleanup(lambda document=document: document.objects(user_id__gte=FIRST_USER_ID).delete())
        self.asked = []

    def stored_vectors(self, story_hashes, wait):
        self.asked.append(sorted(story_hashes))
        return super().stored_vectors(story_hashes, wait)

    def formatted(self, *stories):
        return Feed.format_stories(MStory.objects(story_hash__in=[story.story_hash for story in stories]))

    def scores(self, key, *stories):
        """{story title: StoryScore} of these stories for the profile key."""
        return {
            self.story_titles[story_hash]: entry
            for story_hash, entry in score_stories(key, self.formatted(*stories)).items()
        }

    def tiers(self, key, *stories):
        """{story title: (tier, reasons)} of these stories for the profile key."""
        return {title: (entry.tier, entry.reasons) for title, entry in self.scores(key, *stories).items()}

    def kept(self, key, feed, story):
        return self.relevance_redis.hget(scores_key(key.account_id, key.scope, feed.pk), story.story_hash)

    def learned_affinity(self, user, feed, revision, affinity):
        """The account's own profile as a build leaves it, at revision, having learned only the site's affinity."""
        MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
            upsert=True, set__revision=revision, set__affinity={str(feed.pk): affinity}
        )

    @contextlib.contextmanager
    def relearned_once_read(self, user, feed):
        """The scorer's reading of the account's learned profile, and right after it, before anything is kept, its
        learning replaced (the site's affinity turned round, at a new revision) and every kept score of the profile
        forgotten, as a change to what a profile learned forgets them. [the account's id] once it has happened.
        """
        read = scorer.learned_profile
        relearned = []

        def read_then_relearn(key):
            learned = read(key)
            if not relearned and key.account_id == user.pk:
                relearned.append(user.pk)
                self.learned_affinity(user, feed, learned.revision + 1, -learned.affinity[feed.pk])
                scorer.forget_scores(key)
            return learned

        with patch.object(scorer, "learned_profile", side_effect=read_then_relearn):
            yield relearned

    def written(self, story, **fields):
        MStory.objects(story_hash=story.story_hash).update(**fields)
        return story

    def similar_profile(self, user, site):
        """The account's own profile, built from a save in direction 40 (its first positive centroid), a long read
        in direction 50 (its second) and a Less press in direction 100 (its negative centroid), and calibrated over 24
        of the site's recent stories, which are near none of them."""
        self.indexed(site)
        self.recent_stories(site, 24, axis=0)
        saved = self.embed(self.story(site, "Lighthouse"), 1.0, offset=40)
        long_read = self.embed(self.story(site, "Harbor history"), 1.0, offset=50)
        tabloid = self.embed(self.story(site, "Tabloid"), 1.0, offset=100)
        # apps/relevance/test_scorer.py: the press first, which counts the account among those using relevance, whose
        # reading times are kept.
        self.pressed(user, tabloid, -1)
        self.starred(user, saved)
        self.read(user, (long_read, 40))
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        return self.key(user)

    @contextlib.contextmanager
    def redis_trips(self):
        """[[command, ...]] of each round trip to Redis while the block runs: one command sent alone, or a
        pipeline's commands."""
        trips = []
        execute, execute_command = redis.client.Pipeline.execute, redis.Redis.execute_command

        def pipeline_execute(pipeline, *args, **kwargs):
            trips.append([str(arguments[0]).upper() for arguments, _ in pipeline.command_stack])
            return execute(pipeline, *args, **kwargs)

        def command(connection_self, *args, **options):
            trips.append([str(args[0]).upper()])
            return execute_command(connection_self, *args, **options)

        with patch.object(redis.client.Pipeline, "execute", pipeline_execute), patch.object(
            redis.Redis, "execute_command", command
        ):
            yield trips


class Test_RelevanceScoreFloors(ScorerMixin, TestCase):
    def test_a_press_beats_training_and_the_storys_own_training_settles_the_top_and_bottom_tiers(self):
        user, site = self.solo["archive"]
        titles = (
            "Gala night",
            "Harbor crime",
            "Gossip column",
            "Ferry report",
            "Rainy day",
            "Gossip rescue",
            "Gala dinner",
            "Plain story",
            "Pier safety",
            "Pier closure",
        )
        stories = {title: self.story(site, title) for title in titles}
        self.written(stories["Ferry report"], set__story_author_name="Ann Lee")
        self.written(stories["Rainy day"], set__story_tags=["weather"])
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "crime", -1)
        self.train_title(user, site, "gossip", -2)
        MClassifierAuthor.objects.create(
            user_id=user.pk, feed_id=site.pk, social_user_id=0, author="Ann Lee", score=1
        )
        MClassifierTag.objects.create(
            user_id=user.pk, feed_id=site.pk, social_user_id=0, tag="weather", score=-1
        )
        # apps/relevance/test_scorer.py: the whole site is liked too, which lifts its stories and sets no tier.
        self.train_site(user, site, 1)
        # apps/relevance/test_scorer.py: two AI filters whose verdicts the fetcher has cached, one Focus filter that
        # matched a story and one hidden filter that matched another.
        Profile.objects.filter(user=user).update(is_usage_billing=True)
        for prompt_text, classifier_type, story, verdict in (
            ("harbor safety", "focus", stories["Pier safety"], 1),
            ("closures", "hidden", stories["Pier closure"], -1),
        ):
            prompt = MClassifierPrompt.objects.create(
                user_id=user.pk, feed_id=site.pk, prompt=prompt_text, classifier_type=classifier_type
            )
            MClassifierPrompt.set_cached_scores(user.pk, str(prompt.pk), site.pk, {story.story_hash: verdict})
        self.pressed(user, stories["Gossip rescue"], 1)
        self.pressed(user, stories["Gala dinner"], -1)
        self.assertEqual(self.rebuild(user), builder.REBUILT)

        scored = self.scores(self.key(user), *stories.values())

        self.assertEqual(
            {title: (entry.tier, entry.reasons) for title, entry in scored.items()},
            {
                "Gala night": (HIGHLY_RELEVANT, ("T+title", "F+")),
                "Harbor crime": (NOT_RELEVANT, ("T-title", "F+")),
                "Gossip column": (NOT_RELEVANT, ("H-title", "F+")),
                "Ferry report": (HIGHLY_RELEVANT, ("T+author", "F+")),
                "Rainy day": (NOT_RELEVANT, ("T-tags", "F+")),
                # apps/relevance/test_scorer.py: a press beats a Hide, and Less beats a story level like.
                "Gossip rescue": (HIGHLY_RELEVANT, ("V+", "H-title", "F+")),
                "Gala dinner": (NOT_RELEVANT, ("V-", "T+title", "F+")),
                # apps/relevance/test_scorer.py: the site's training alone lifts a story to Likely relevant, its
                # affinity counted as the whole score since it is the only part present.
                "Plain story": (LIKELY_RELEVANT, ("F+",)),
                "Pier safety": (HIGHLY_RELEVANT, ("A+", "F+")),
                "Pier closure": (NOT_RELEVANT, ("A-", "F+")),
            },
        )
        self.assertEqual(scored["Plain story"].score, learned_profile(self.key(user)).affinity[site.pk])

    def test_each_cut_puts_a_score_on_it_in_the_tier_further_from_neutral(self):
        step = 10**-scorer.SCORE_PLACES
        for cut, on_it, inside in (
            (HIGHLY_RELEVANT_CUT, HIGHLY_RELEVANT, LIKELY_RELEVANT),
            (LIKELY_RELEVANT_CUT, LIKELY_RELEVANT, NEUTRAL),
            (LESS_RELEVANT_CUT, LESS_RELEVANT, NEUTRAL),
            (NOT_RELEVANT_CUT, NOT_RELEVANT, LESS_RELEVANT),
        ):
            toward_neutral = cut - step if cut > 0 else cut + step
            with self.subTest(cut=cut):
                self.assertEqual((tier_for(cut), tier_for(toward_neutral)), (on_it, inside))
        self.assertEqual(
            (tier_for(1.0), tier_for(0.0), tier_for(-1.0)), (HIGHLY_RELEVANT, NEUTRAL, NOT_RELEVANT)
        )

    def test_a_profile_with_nothing_to_go_on_puts_every_story_in_neutral_and_says_so(self):
        user, site = self.solo["archive"]
        plain, other = self.story(site, "Plain"), self.story(site, "Other")
        # apps/relevance/test_scorer.py: no profile at all yet.
        self.assertEqual(self.tiers(self.key(user), plain), {"Plain": (NEUTRAL, (scorer.REASON_NOTHING,))})
        # apps/relevance/test_scorer.py: a profile built from a press on a story without an embedding, on a site
        # nobody's reading or training lifts or lowers.
        self.pressed(user, self.story(site, "Pressed"), 1)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        scored = self.scores(self.key(user), other)
        self.assertEqual(
            (scored["Other"].tier, scored["Other"].reasons, scored["Other"].score, scored["Other"].revision),
            (NEUTRAL, (scorer.REASON_NOTHING,), 0.0, 1),
        )


class Test_RelevanceScoreSimilarity(ScorerMixin, TestCase):
    def test_a_story_near_a_saved_one_ranks_above_an_unrelated_one_and_one_near_a_less_press_below(self):
        user, site = self.solo["archive"]
        key = self.similar_profile(user, site)
        near_saved = self.embed(self.story(site, "Lighthouse tour"), 1.0, 0.2, offset=40)
        near_read = self.embed(self.story(site, "Harbor museum"), 1.0, 0.2, offset=50)
        unrelated = self.embed(self.story(site, "Unrelated"), 1.0, offset=200)
        near_less = self.embed(self.story(site, "Tabloid sequel"), 1.0, 0.2, offset=100)

        scored = self.scores(key, near_saved, near_read, unrelated, near_less)

        self.assertEqual(
            {title: (entry.tier, entry.reasons) for title, entry in scored.items()},
            {
                "Lighthouse tour": (HIGHLY_RELEVANT, ("S+0", "F+")),
                # apps/relevance/test_scorer.py: named by the centroid it is nearest, the long read's.
                "Harbor museum": (HIGHLY_RELEVANT, ("S+1", "F+")),
                "Unrelated": (NEUTRAL, ("F+",)),
                "Tabloid sequel": (NOT_RELEVANT, ("S-0", "F+")),
            },
        )
        self.assertGreater(scored["Lighthouse tour"].score, scored["Unrelated"].score)
        self.assertGreater(scored["Unrelated"].score, scored["Tabloid sequel"].score)


class Test_RelevanceTeamScores(ScorerMixin, TestCase):
    def test_a_teams_sites_are_scored_with_the_teams_training_whoever_asks_and_none_of_the_owners_own(self):
        regatta = self.story(self.harbor, "Regatta results")
        council_notes = self.story(self.harbor, "Council notes")
        council_budget = self.story(self.city, "Council budget")
        scoop = self.story(self.rival, "Rival scoop")
        garden = self.story(self.weather, "Council garden")
        column = self.story(self.hers, "Her column")
        # apps/relevance/test_scorer.py: the team's training on the owner's account, on a team site and on the City
        # Hall team folder, and the owner's own global training, which trains only the owner's own sites.
        self.train_title(self.owner, self.harbor, "Regatta", 1)
        self.train_folder(self.owner, CITY_HALL, "Budget", -1)
        self.train_title(self.owner, None, "Council", 1, scope="global")
        team = self.key(self.owner, self.team_scope)
        for person in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(person=person.username):
                self.assertEqual(relevance_profile_for(User.objects.get(pk=person.pk), self.harbor.pk), team)

        self.assertEqual(
            self.tiers(team, regatta, council_notes, council_budget, scoop),
            {
                "Regatta results": (HIGHLY_RELEVANT, ("T+title",)),
                "Council notes": (NEUTRAL, (scorer.REASON_NOTHING,)),
                "Council budget": (NOT_RELEVANT, ("T-title",)),
                "Rival scoop": (NEUTRAL, (scorer.REASON_NOTHING,)),
            },
        )
        self.assertEqual(
            self.tiers(self.key(self.owner), garden), {"Council garden": (HIGHLY_RELEVANT, ("T+title",))}
        )

        # apps/relevance/test_scorer.py: a member's Less and the manager's More, on a folder only the manager sees
        # beside the owner, are the team's, for everyone.
        self.pressed(self.rosa, regatta, -1)
        self.pressed(self.marta, scoop, 1)
        self.assertEqual(
            self.tiers(team, regatta, scoop),
            {
                "Regatta results": (NOT_RELEVANT, ("V-", "T+title")),
                "Rival scoop": (HIGHLY_RELEVANT, ("V+",)),
            },
        )
        # apps/relevance/test_scorer.py: a member's own site is no team site, a team site is no member's own, and a
        # scope of another team the owner doesn't own ranks nothing.
        self.assertEqual(self.tiers(team, column), {})
        self.assertEqual(self.tiers(self.key(self.rosa), regatta), {})
        self.assertEqual(self.tiers(self.key(self.owner, team_scope(self.team.pk + 1)), regatta), {})


class Test_RelevanceScoreCache(ScorerMixin, TestCase):
    def test_scores_are_kept_by_site_a_second_ask_computes_nothing_and_a_press_counts_at_once(self):
        user, site = self.solo["archive"]
        key = self.similar_profile(user, site)
        near = self.embed(self.story(site, "Lighthouse tour"), 1.0, 0.2, offset=40)
        plain = self.embed(self.story(site, "Plain"), 1.0, offset=200)
        first = self.scores(key, near, plain)
        self.assertEqual(self.kept(key, site, near), "2|%.4f|S+0,F+|1" % first["Lighthouse tour"].score)
        self.assertEqual(self.relevance_redis.smembers(scored_sites_key(*key)), {str(site.pk)})
        self.asked.clear()
        stories = self.formatted(near, plain)

        with self.mongo_calls() as calls:
            second = score_stories(key, stories)

        self.assertEqual(self.asked, [])
        self.assertEqual(
            sorted(collection for collection, _ in calls), ["relevance_feedback", "relevance_profile"]
        )
        self.assertEqual(
            {
                self.story_titles[story_hash]: entry._replace(cached=False)
                for story_hash, entry in second.items()
            },
            first,
        )
        self.assertTrue(all(entry.cached for entry in second.values()))

        # apps/relevance/test_scorer.py: a press on a kept story counts on the next ask, and its clearing too, with
        # the kept score left as it was, and a story pressed before its first score is kept without its press.
        pressed_first = self.embed(self.story(site, "Pressed first"), 1.0, offset=200)
        self.pressed(user, pressed_first, 1)
        self.pressed(user, plain, 1)
        self.assertEqual(
            self.tiers(key, plain, pressed_first),
            {"Plain": (HIGHLY_RELEVANT, ("V+", "F+")), "Pressed first": (HIGHLY_RELEVANT, ("V+", "F+"))},
        )
        self.pressed(user, plain, 0)
        self.pressed(user, pressed_first, 0)
        self.assertEqual(
            self.tiers(key, plain, pressed_first),
            {"Plain": (NEUTRAL, ("F+",)), "Pressed first": (NEUTRAL, ("F+",))},
        )
        self.assertEqual(self.asked, [[pressed_first.story_hash]])

    def test_a_new_revision_marks_kept_scores_stale_without_computing_them_again(self):
        user, site = self.solo["archive"]
        key = self.similar_profile(user, site)
        near = self.embed(self.story(site, "Lighthouse tour"), 1.0, 0.2, offset=40)
        before = self.scores(key, near)["Lighthouse tour"]
        self.pressed(user, self.embed(self.story(site, "Another liked"), 1.0, offset=60), 1)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        new = self.embed(self.story(site, "New today"), 1.0, offset=60)
        self.asked.clear()

        scored = self.scores(key, near, new)

        self.assertEqual(scored["Lighthouse tour"], before._replace(stale=True, cached=True))
        self.assertEqual(
            (scored["New today"].revision, scored["New today"].stale, scored["New today"].cached),
            (2, False, False),
        )
        self.assertEqual(self.asked, [[new.story_hash]])

    def test_a_story_waiting_for_its_embedding_is_scored_without_it_and_kept_only_once_it_has_one(self):
        user, site = self.solo["archive"]
        key = self.similar_profile(user, site)
        elsewhere_site = self.site("elsewhere")
        self.follow(user, elsewhere_site)
        fresh = self.story(site, "Fresh")
        elsewhere = self.story(elsewhere_site, "Elsewhere")
        self.asked.clear()

        for attempt in range(2):
            with self.subTest(attempt=attempt):
                scored = self.scores(key, fresh, elsewhere)
                self.assertEqual(
                    {title: (entry.tier, entry.reasons, entry.pending) for title, entry in scored.items()},
                    {
                        "Fresh": (NEUTRAL, ("F+",), True),
                        "Elsewhere": (NEUTRAL, (scorer.REASON_NOTHING,), False),
                    },
                )
                self.assertIsNone(self.kept(key, site, fresh))
        # apps/relevance/test_scorer.py: a site with no embeddings is never asked about, and its story is kept.
        self.assertEqual(self.asked, [[fresh.story_hash], [fresh.story_hash]])
        self.assertIsNotNone(self.kept(key, elsewhere_site, elsewhere))

        self.search_away = True
        self.assertTrue(self.scores(key, fresh)["Fresh"].pending)
        self.assertIsNone(self.kept(key, site, fresh))

        self.search_away = False
        self.embed(fresh, 1.0, 0.2, offset=40)
        scored = self.scores(key, fresh)["Fresh"]
        self.assertEqual(
            (scored.tier, scored.reasons, scored.pending), (HIGHLY_RELEVANT, ("S+0", "F+"), False)
        )
        self.assertIsNotNone(self.kept(key, site, fresh))

    def test_a_sites_scores_live_as_long_as_its_stories_can_stay_unread_counted_from_the_first(self):
        user, site = self.solo["archive"]
        short_site = self.site("short")
        self.follow(user, short_site)
        UserSubscription.objects.filter(user=user, feed=short_site).update(auto_mark_read_days=3)
        Profile.objects.filter(user=user).update(days_of_unread=9999)
        key = self.key(user)
        self.scores(key, self.story(site, "Long"), self.story(short_site, "Short"))

        lifetimes = {
            feed.feed_title: self.relevance_redis.ttl(scores_key(key.account_id, key.scope, feed.pk))
            for feed in (site, short_site)
        }
        self.assertTrue(
            SCORE_DAYS_CAP * DAY - 60 <= lifetimes["own-archive"] <= SCORE_DAYS_CAP * DAY, lifetimes
        )
        self.assertTrue(3 * DAY - 60 <= lifetimes["short"] <= 3 * DAY, lifetimes)
        self.assertGreaterEqual(self.relevance_redis.ttl(scored_sites_key(*key)), SCORE_DAYS_CAP * DAY - 60)

        # apps/relevance/test_scorer.py: a later score joins the site's hash and leaves its lifetime as it was.
        site_scores = scores_key(key.account_id, key.scope, site.pk)
        self.relevance_redis.expire(site_scores, 100)
        later = self.story(site, "Later")
        self.scores(key, later)
        self.assertLessEqual(self.relevance_redis.ttl(site_scores), 100)
        self.assertIsNotNone(self.kept(key, site, later))

        # apps/relevance/test_scorer.py: a hash that ends after the scorer read the kept scores and before it writes
        # the new ones is made again with the site's whole lifetime, never without one.
        compute = scorer._compute

        def ending_meanwhile(*args):
            self.relevance_redis.delete(site_scores)
            return compute(*args)

        last = self.story(site, "Last")
        with patch.object(scorer, "_compute", side_effect=ending_meanwhile):
            self.scores(key, last)
        self.assertIsNotNone(self.kept(key, site, last))
        lifetime = self.relevance_redis.ttl(site_scores)
        self.assertTrue(SCORE_DAYS_CAP * DAY - 60 <= lifetime <= SCORE_DAYS_CAP * DAY, lifetime)

    def test_the_owners_own_profile_and_the_teams_never_share_a_score_and_each_forgets_only_its_own(self):
        garden = self.story(self.weather, "Council garden")
        regatta = self.story(self.harbor, "Regatta results")
        council = self.story(self.city, "Council budget")
        self.train_title(self.owner, None, "Council", 1, scope="global")
        own, team = self.key(self.owner), self.key(self.owner, self.team_scope)
        self.assertEqual(self.tiers(own, garden), {"Council garden": (HIGHLY_RELEVANT, ("T+title",))})

        # apps/relevance/test_scorer.py: the owner's own site moves to the team, whose training has no global part,
        # and its stories are the team's to score.
        self.add_sites(self.root, self.weather)
        self.assertEqual(
            self.tiers(team, garden, regatta, council),
            {
                "Council garden": (NEUTRAL, (scorer.REASON_NOTHING,)),
                "Regatta results": (NEUTRAL, (scorer.REASON_NOTHING,)),
                "Council budget": (NEUTRAL, (scorer.REASON_NOTHING,)),
            },
        )
        self.assertEqual(self.kept(own, self.weather, garden), "2|0.0000|T+title|0")
        self.assertEqual(self.kept(team, self.weather, garden), "0|0.0000|N|0")

        self.assertEqual(forget_scores(team, [self.weather.pk]), 1)
        self.assertIsNone(self.kept(team, self.weather, garden))
        self.assertIsNotNone(self.kept(team, self.harbor, regatta))
        self.assertIsNotNone(self.kept(own, self.weather, garden))

        self.assertEqual(forget_scores(team), 2)
        self.assertEqual(
            [self.kept(team, self.harbor, regatta), self.kept(team, self.city, council)], [None, None]
        )
        self.assertFalse(self.relevance_redis.exists(scored_sites_key(*team)))
        self.assertIsNotNone(self.kept(own, self.weather, garden))

    def test_deleting_an_account_forgets_its_kept_scores_and_leaves_the_teams(self):
        column, regatta = self.story(self.hers, "Her column"), self.story(self.harbor, "Regatta results")
        rosas, team = self.key(self.rosa), self.key(self.owner, self.team_scope)
        self.scores(rosas, column)
        self.scores(team, regatta)
        self.assertIsNotNone(self.kept(rosas, self.hers, column))

        Profile.objects.get(user=self.rosa).delete_user(confirm=True, fast=True)

        self.assertIsNone(self.kept(rosas, self.hers, column))
        self.assertFalse(self.relevance_redis.exists(scored_sites_key(*rosas)))
        self.assertIsNotNone(self.kept(team, self.harbor, regatta))


class Test_RelevanceScoreCost(ScorerMixin, TestCase):
    def test_a_page_of_thirty_stories_costs_the_same_few_round_trips_whatever_is_kept(self):
        user, site = self.solo["archive"]
        key = self.similar_profile(user, site)
        self.train_title(user, site, "Unmatched", 1)
        learned_profile(key)
        pages = [
            [
                self.embed(
                    self.story(site, "Page %s story %s" % (page, number)), 1.0, 0.1 * number, offset=40
                )
                for number in range(30)
            ]
            for page in range(2)
        ]
        classifiers = sorted(
            document._get_collection_name()
            for document in (
                MClassifierFeed,
                MClassifierAuthor,
                MClassifierTitle,
                MClassifierTag,
                MClassifierText,
                MClassifierUrl,
            )
        )
        requests = []
        embeddings = self.embeddings

        class Index:
            def mget(self, body, index, _source_includes, request_timeout):
                requests.append(len(body["ids"]))
                return {
                    "docs": [
                        {
                            "_id": story_hash,
                            "found": True,
                            "_source": {vectors.VECTOR_FIELD: embeddings[story_hash].tolist()},
                        }
                        for story_hash in body["ids"]
                    ]
                }

        def cost(stories):
            stories = self.formatted(*stories)
            with CaptureQueriesContext(
                connection
            ) as queries, self.mongo_calls() as calls, self.redis_trips() as trips:
                with patch.object(vectors, "story_vectors", REAL_STORY_VECTORS), patch.object(
                    vectors, "discover_client", return_value=Index()
                ):
                    scored = score_stories(key, stories)
            self.assertEqual(len(scored), len(stories))
            asked, requests[:] = list(requests), []
            return {
                "sql": [query["sql"].split('FROM "')[1].split('"')[0] for query in queries.captured_queries],
                "mongo": sorted("%s.%s" % call for call in calls),
                "redis": trips,
                "search": asked,
            }

        # apps/relevance/test_scorer.py: Premium Archive's monthly credits run natural language classifiers
        # (apps/analyzer/ai_credits.py), so their verdicts are read too: a count of the account's prompts, then the
        # prompts for these sites (apps/reader/views.py get_prompt_scores_or_queue).
        computing = {
            "sql": ["auth_user", "reader_usersubscription", "feeds"],
            "mongo": sorted(
                ["relevance_profile.find", "relevance_feedback.find"]
                + ["%s.find" % collection for collection in classifiers]
                + ["prompt_classifier.count_documents", "prompt_classifier.find"]
            ),
        }
        # apps/relevance/test_scorer.py: the read is the site's score generations and its kept scores, and the write
        # the one script that keeps them while those generations stand.
        self.assertEqual(
            cost(pages[0]),
            dict(computing, redis=[["HMGET", "HMGET"], ["EVAL"]], search=[30]),
        )
        self.assertEqual(
            cost(pages[0]),
            {
                "sql": ["auth_user"],
                "mongo": ["relevance_feedback.find", "relevance_profile.find"],
                "redis": [["HMGET", "HMGET"]],
                "search": [],
            },
        )
        score_stories(key, self.formatted(*pages[1][:15]))
        # apps/relevance/test_scorer.py: the site's hash already has its lifetime, which the write's EXPIRE NX
        # leaves as it is, in the same round trip.
        self.assertEqual(
            cost(pages[1]),
            dict(computing, redis=[["HMGET", "HMGET"], ["EVAL"]], search=[15]),
        )

        # apps/relevance/test_scorer.py: an account without relevance is answered with nothing, from its plan alone.
        premium, premium_site = self.solo["premium"]
        stories = self.formatted(self.story(premium_site, "Free"))
        with self.mongo_calls() as calls, self.redis_trips() as trips:
            self.assertEqual(score_stories(self.key(premium), stories), {})
        self.assertEqual((calls, trips), ([], []))


class Test_RelevanceSearchWaits(ScorerMixin, TestCase):
    first_ids = (("auth_user", FIRST_WAITS_USER_ID), ("feeds", FIRST_WAITS_FEED_ID))

    def test_a_list_waits_for_the_index_as_long_as_a_person_can_and_a_rebuild_or_a_fetch_as_a_task_can(self):
        user, site = self.solo["archive"]
        waits = []
        stored = self.stored_vectors

        def recording(story_hashes, wait):
            waits.append(wait)
            return stored(story_hashes, wait)

        vectors.story_vectors.side_effect = recording
        key = self.similar_profile(user, site)
        self.assertEqual(waits, [vectors.TASK_WAIT_SECONDS])

        listed = self.formatted(self.embed(self.story(site, "Lighthouse tour"), 1.0, 0.2, offset=40))
        fetched = self.formatted(self.embed(self.story(site, "Harbor museum"), 1.0, 0.2, offset=50))
        score_stories(key, listed)
        score_stories(key, fetched, batch=scorer.SiteBatch(site.pk, fetched, []))
        self.assertEqual(waits[1:], [vectors.REQUEST_WAIT_SECONDS, vectors.TASK_WAIT_SECONDS])


class Test_RelevanceMeasureScores(ScorerMixin, TestCase):
    def test_the_measure_scores_a_sites_unread_stories_only_when_asked_and_says_how_many_were_kept(self):
        user, site = self.solo["archive"]
        self.train_title(user, site, "gala", 1)
        for title in ("Gala night", "Plain one", "Plain two"):
            self.story(site, title)
        read = self.story(site, "Already read")
        self.mark_read(user, read)

        class Index:
            def mget(self, body, index, _source):
                return {"docs": [{"_id": story_hash, "found": False} for story_hash in body["ids"]]}

        def measured(*options):
            output = io.StringIO()
            with patch.object(relevance_measure, "discover_client", return_value=Index()):
                call_command("relevance_measure", user.username, *options, stdout=output)
            return output.getvalue()

        self.assertNotIn("scored for", measured())
        self.assertFalse(self.relevance_redis.exists(scored_sites_key(*self.key(user))))

        first = measured("--score", str(site.pk))
        second = measured("--score", str(site.pk))

        self.assertIn("unread: 3, scored: 3 of the newest; from the cache: 0, stale: 0", first)
        self.assertIn("unread: 3, scored: 3 of the newest; from the cache: 3, stale: 0", second)
        self.assertIn(
            "Highly relevant 1, Likely relevant 0, Neutral 2, Less relevant 0, Not at all relevant 0", second
        )
        lines = [
            line.split()
            for line in second.splitlines()
            if line.startswith("    +") or line.startswith("    -")
        ]
        self.assertEqual(lines[0], ["+2", "T+title", "Gala", "night"])
        self.assertEqual(sorted(line[1] for line in lines[1:]), ["N", "N"])
        self.assertEqual(MRelevanceProfile.objects(account_id=user.pk).count(), 0)
        self.assertEqual(MRelevanceFeedback.objects(account_id=user.pk).count(), 0)
