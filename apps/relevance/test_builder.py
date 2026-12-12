"""What a relevance profile learns (apps/relevance/builder.py): its examples, centroids, calibration and site affinity,
whose reading and training teach a person's profile and a team's, how a rebuild fails and how two meet; when rebuilds
are asked for and run (apps/relevance/refresh.py, apps/relevance/tasks.py); what the scorer reads
(apps/relevance/learned.py); the one place embeddings are asked for (apps/relevance/vectors.py); and what the measuring
command shows of it."""

import datetime
import io
import time
from unittest.mock import ANY, patch

import elasticsearch
import numpy as np
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management import call_command
from django.db import DatabaseError, connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo.collection import Collection
from pymongo.errors import AutoReconnect

from apps.analyzer.models import MClassifierFeed, MClassifierTitle
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.relevance import builder, refresh, vectors
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.learned import NOTHING_LEARNED, learned_profile, unpack_vectors
from apps.relevance.management.commands import relevance_measure
from apps.relevance.models import (
    QUEUING_REFRESHES_KEY,
    REFRESH_REQUESTS_KEY,
    SCOPE_PERSONAL,
    STATE_BUILDING,
    STATE_BUILT,
    STATE_FAILED,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    drain_lease_key,
    profile_member,
    refresh_lease_key,
)
from apps.relevance.refresh import REFRESH_DEBOUNCE_SECONDS, request_refresh
from apps.relevance.test_access import MONGO_WRITES, REDIS_READS
from apps.relevance.test_signals import SignalsMixin
from apps.rss_feeds.models import Feed
from apps.search.models import DiscoverStory
from apps.team.test_folder_callers import FIRST_USER_ID

# apps/relevance/test_builder.py: these tests' own block of account and site ids.
FIRST_BUILDER_USER_ID = 911000
FIRST_BUILDER_FEED_ID = 991001000


class BuilderMixin(SignalsMixin):
    """apps/relevance/test_builder.py: RelevanceMixin's team and accounts (apps/relevance/test_access.py) in an id
    block of their own, with the discovery index stood in for by embeddings the tests give stories."""

    first_ids = (("auth_user", FIRST_BUILDER_USER_ID), ("feeds", FIRST_BUILDER_FEED_ID))

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: MClassifierFeed.objects(user_id__gte=FIRST_USER_ID).delete())
        self.embeddings = {}
        self.search_away = False
        self.patch(vectors, "story_vectors", side_effect=self.stored_vectors)

    def stored_vectors(self, story_hashes, wait):
        if self.search_away:
            return None
        return {
            story_hash: self.embeddings[story_hash]
            for story_hash in story_hashes
            if story_hash in self.embeddings
        }

    def direction(self, *weights, offset=0):
        vector = np.zeros(256, dtype=np.float32)
        vector[offset : offset + len(weights)] = weights
        return vector / np.linalg.norm(vector)

    def embed(self, story, *weights, offset=0):
        story_hash = story if isinstance(story, str) else story.story_hash
        self.embeddings[story_hash] = self.direction(*weights, offset=offset)
        return story

    def indexed(self, *feeds):
        Feed.objects.filter(pk__in=[feed.pk for feed in feeds]).update(discover_indexed=True)

    def recent_stories(self, feed, count, axis):
        """count stories on feed from the last three weeks, each with an embedding near axis, none the same."""
        stories = []
        for number in range(count):
            story = self.story(feed, "%s recent %s" % (feed.feed_title, number), days_ago=2 + number % 19)
            self.embed(story, 1.0, 0.3 + 0.05 * number, offset=axis)
            stories.append(story)
        return stories

    def key(self, account, scope=SCOPE_PERSONAL):
        return RelevanceProfileKey(getattr(account, "pk", account), scope)

    def start(self, account, scope=SCOPE_PERSONAL):
        """A profile as its first press makes it."""
        MRelevanceProfile.objects(account_id=account.pk, scope=scope).update_one(
            upsert=True, set_on_insert__created_date=datetime.datetime.utcnow()
        )
        return self.key(account, scope)

    def rebuild(self, account, scope=SCOPE_PERSONAL):
        return builder.refresh_profile(self.key(account, scope))

    def profile(self, account, scope=SCOPE_PERSONAL):
        return MRelevanceProfile.objects(account_id=account.pk, scope=scope).first()

    def examples(self, account, scope=SCOPE_PERSONAL):
        """{story title: (sign, weight, kind)} of the profile's examples."""
        return {
            self.story_titles.get(example.story_hash, example.story_hash): (
                example.sign,
                example.weight,
                example.kind,
            )
            for example in self.profile(account, scope).examples
        }

    def train_title(self, user, feed, title, score, scope="feed"):
        MClassifierTitle.objects.create(
            user_id=user.pk,
            feed_id=feed.pk if feed else 0,
            social_user_id=0,
            title=title,
            score=score,
            scope=scope,
        )
        if feed:
            UserSubscription.objects.filter(user=user, feed=feed).update(is_trained=True)
        else:
            Profile.objects.filter(user=user).update(has_scoped_classifiers=True)

    def train_site(self, user, feed, score):
        MClassifierFeed.objects.create(user_id=user.pk, feed_id=feed.pk, social_user_id=0, score=score)
        UserSubscription.objects.filter(user=user, feed=feed).update(is_trained=True)

    def requested(self):
        """{member: when due} of these tests' rebuild requests."""
        return {
            member: due
            for member, due in self.relevance_redis.zrange(REFRESH_REQUESTS_KEY, 0, -1, withscores=True)
            if member.split(":")[0].isdigit() and int(member.split(":")[0]) >= FIRST_USER_ID
        }


class Test_RelevanceExamples(BuilderMixin, TestCase):
    def test_each_kind_of_example_counts_with_its_weight_and_sign(self):
        user, site = self.solo["archive"]
        add_relevance_account(user.pk)
        stories = {
            title: self.story(site, title)
            for title in (
                "Ferry",
                "Storm",
                "Tide",
                "Pier",
                "Dock",
                "Buoy",
                "Harbor gala",
                "Harbor crime",
                "Saved crime",
                "Opened crime",
            )
        }
        self.train_title(user, site, "gala", 1)
        self.train_title(user, site, "crime", -1)
        self.pressed(user, stories["Ferry"], 1)
        self.pressed(user, stories["Storm"], -1)
        self.starred(user, stories["Tide"])
        self.starred(user, stories["Saved crime"])
        self.share(user, stories["Pier"])
        self.read(user, (stories["Dock"], 40), (stories["Buoy"], 5), (stories["Opened crime"], 5))

        self.assertEqual(self.rebuild(user), builder.REBUILT)

        self.assertEqual(
            self.examples(user),
            {
                "Ferry": (1, 1.0, "more"),
                "Storm": (-1, 1.0, "less"),
                "Tide": (1, 0.8, "save"),
                "Pier": (1, 0.8, "share"),
                "Dock": (1, 0.4, "read"),
                "Buoy": (1, 0.15, "open"),
                "Harbor gala": (1, 0.6, "trained"),
                "Harbor crime": (-1, 0.4, "trained"),
                # apps/relevance/test_builder.py: a story counts as the strongest of what was done with it and what
                # its training says.
                "Saved crime": (1, 0.8, "save"),
                "Opened crime": (-1, 0.4, "trained"),
            },
        )

    def test_a_press_beats_reading_and_nothing_skipped_or_removed_is_an_example(self):
        user, site = self.solo["archive"]
        add_relevance_account(user.pk)
        titles = (
            "Long read",
            "Scrolled past",
            "Brief look",
            "Never opened",
            "Marked in bulk",
            "Removed save",
        )
        stories = {title: self.story(site, title) for title in titles}
        removed_read = self.story(site, "Removed read")
        self.read(user, (stories["Long read"], 60), (removed_read, 45))
        self.pressed(user, stories["Long read"], -1)
        self.read(user, story_hash=[stories["Scrolled past"]])
        self.read(user, (stories["Brief look"], 2))
        self.starred(user, stories["Removed save"])
        self.collect()
        self.assertEqual(self.remove(user, stories["Removed save"], "save", "personal")["code"], 1)
        self.assertEqual(self.remove(user, removed_read, "read", "personal")["code"], 1)
        self.reader_post(user, "mark_feed_as_read", feed_id=site.pk)

        self.assertEqual(self.rebuild(user), builder.REBUILT)

        # apps/relevance/test_builder.py: Less on a story read for a minute is one negative, the press.
        self.assertEqual(self.examples(user), {"Long read": (-1, 1.0, "less")})

    def test_at_most_the_strongest_then_newest_examples_are_kept(self):
        user, site = self.solo["archive"]
        key = self.start(user)
        now = datetime.datetime.utcnow()
        for number, (title, value, days) in enumerate(
            (
                ("More old", 1, 9),
                ("More new", 1, 3),
                ("Less oldest", -1, 9),
                ("Less older", -1, 6),
                ("Less newest", -1, 3),
            )
        ):
            story_hash = "%s:press%d" % (site.pk, number)
            self.story_titles[story_hash] = title
            self.press_document(
                user,
                SCOPE_PERSONAL,
                user,
                story_hash,
                value,
                updated_date=now - datetime.timedelta(days=days),
            )
        for number, (title, days) in enumerate((("Read old", 8), ("Read new", 2))):
            story_hash = "%s:read%d" % (site.pk, number)
            self.story_titles[story_hash] = title
            MRelevanceSignal.objects.create(
                account_id=user.pk,
                scope=SCOPE_PERSONAL,
                user_id=user.pk,
                story_hash=story_hash,
                kind="read",
                seconds=40,
                date=now - datetime.timedelta(days=days),
            )

        with patch.object(builder, "MAX_POSITIVES", 3), patch.object(builder, "MAX_NEGATIVES", 2):
            self.assertEqual(builder.refresh_profile(key), builder.REBUILT)

        self.assertEqual(
            self.examples(user),
            {
                "More new": (1, 1.0, "more"),
                "More old": (1, 1.0, "more"),
                "Read new": (1, 0.4, "read"),
                "Less newest": (-1, 1.0, "less"),
                "Less older": (-1, 1.0, "less"),
            },
        )

    def test_many_examples_make_at_most_eight_positive_and_four_negative_centroids(self):
        user, site = self.solo["archive"]
        key = self.start(user)
        for number in range(70):
            story_hash = "%s:p%05d" % (site.pk, number)
            if number < 60:
                self.press_document(user, SCOPE_PERSONAL, user, story_hash, 1)
            else:
                self.signal_document(user, SCOPE_PERSONAL, user, story_hash, kind="read")
            self.embed(story_hash, 1.0, offset=number)
        for number in range(30):
            story_hash = "%s:n%05d" % (site.pk, number)
            self.press_document(user, SCOPE_PERSONAL, user, story_hash, -1)
            self.embed(story_hash, 1.0, offset=100 + number)

        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)

        profile = self.profile(user)
        self.assertEqual((len(profile.positive_weights), len(profile.negative_weights)), (8, 4))
        self.assertEqual(unpack_vectors(profile.positive_centroids).shape, (8, 256))
        self.assertEqual(unpack_vectors(profile.negative_centroids).shape, (4, 256))
        # apps/relevance/test_builder.py: every example lands in a centroid, which weighs what its examples weigh: 60
        # presses and 10 reads.
        self.assertAlmostEqual(sum(profile.positive_weights), 64.0, places=3)
        self.assertAlmostEqual(sum(profile.negative_weights), 30.0, places=3)
        self.assertEqual(
            {(example.sign, example.centroid is not None) for example in profile.examples},
            {(1, True), (-1, True)},
        )

    def test_a_story_without_an_embedding_counts_for_its_site_and_for_no_centroid(self):
        user, indexed_site = self.solo["archive"]
        plain_site = self.site("plain")
        self.follow(user, plain_site)
        self.indexed(indexed_site)
        add_relevance_account(user.pk)
        embedded = self.embed(self.story(indexed_site, "Embedded"), 1.0)
        unembedded = [self.story(plain_site, "Plain %s" % number) for number in range(3)]
        self.pressed(user, embedded, 1)
        for story in unembedded:
            self.starred(user, story)

        self.assertEqual(self.rebuild(user), builder.REBUILT)

        profile = self.profile(user)
        self.assertEqual(
            {
                self.story_titles[example.story_hash]: (example.kind, example.has_vector, example.centroid)
                for example in profile.examples
            },
            {
                "Embedded": ("more", True, 0),
                "Plain 0": ("save", False, None),
                "Plain 1": ("save", False, None),
                "Plain 2": ("save", False, None),
            },
        )
        self.assertEqual(profile.positive_weights, [1.0])
        np.testing.assert_allclose(
            unpack_vectors(profile.positive_centroids)[0], self.embeddings[embedded.story_hash]
        )
        self.assertGreater(profile.affinity.get(str(plain_site.pk), 0), 0)

    def test_one_positive_example_or_none_gives_a_profile_the_scorer_can_use(self):
        user, site = self.solo["archive"]
        self.indexed(site)
        key = self.start(user)

        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        nothing = learned_profile(key)
        self.assertEqual(nothing.revision, 1)
        self.assertFalse(nothing.has_similarity)
        self.assertIsNone(nothing.similarity([self.direction(1.0)]))
        self.assertEqual(learned_profile(self.key(self.solo["pro"][0])), NOTHING_LEARNED)

        # apps/relevance/test_builder.py: the sample's embeddings lean toward the liked story's by different amounts.
        liked = self.embed(self.story(site, "Liked"), 1.0, offset=1)
        sample = self.recent_stories(site, 24, axis=0)
        self.pressed(user, liked, 1)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)

        one = learned_profile(key)
        self.assertEqual((one.revision, one.positive.shape, one.negative), (2, (1, 256), None))
        np.testing.assert_allclose(one.positive[0], self.embeddings[liked.story_hash], atol=1e-6)
        self.assertEqual(one.calibration.stories, 24)
        scores = one.similarity([self.embeddings[liked.story_hash], self.embeddings[sample[0].story_hash]])
        self.assertGreater(scores[0], scores[1])
        # apps/relevance/test_builder.py: calibrated over the sample, so the sample's own scores center on 0.
        sample_scores = one.similarity([self.embeddings[story.story_hash] for story in sample])
        self.assertAlmostEqual(float(sample_scores.mean()), 0.0, places=2)

    def test_the_same_inputs_give_the_same_centroids_and_no_new_revision_and_a_change_one_new_revision(self):
        user, site = self.solo["archive"]
        self.indexed(site)
        key = self.start(user)
        self.recent_stories(site, 24, axis=0)
        # apps/relevance/test_builder.py: presses spread evenly along an arc, which can be split into clusters in many
        # ways, so only the same start gives the same clusters.
        for number in range(24):
            story_hash = "%s:s%05d" % (site.pk, number)
            self.press_document(user, SCOPE_PERSONAL, user, story_hash, 1 if number < 20 else -1)
            angle = number * np.pi / 40
            self.embed(story_hash, np.cos(angle), np.sin(angle), 0.1, offset=50)

        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        first = self.profile(user)
        self.assertEqual(builder.refresh_profile(key), builder.UNCHANGED)
        second = self.profile(user)
        self.assertEqual(second.revision, 1)
        self.assertEqual(
            (second.positive_centroids, second.negative_centroids, second.fingerprint),
            (first.positive_centroids, first.negative_centroids, first.fingerprint),
        )
        self.assertEqual(second.state, STATE_BUILT)

        story_hash = "%s:s%05d" % (site.pk, 99)
        self.press_document(user, SCOPE_PERSONAL, user, story_hash, 1)
        self.embed(story_hash, 1.0, offset=60)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        self.assertEqual(builder.refresh_profile(key), builder.UNCHANGED)
        self.assertEqual(self.profile(user).revision, 2)


class Test_RelevanceTeamProfile(BuilderMixin, TestCase):
    def test_a_teams_profile_learns_from_every_teammate_with_a_seat_and_the_teams_training_and_nothing_of_their_own(
        self,
    ):
        add_relevance_account(self.owner.pk)
        add_relevance_account(self.rosa.pk)
        fair, notes = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor notes")
        council_vote, fares, lanes = (
            self.story(self.city, title) for title in ("Council vote", "Ferry fares", "Bus lanes")
        )
        scoop = self.story(self.rival, "Rival scoop")
        column = self.story(self.hers, "Her column")
        # apps/relevance/test_builder.py: stories nobody touched, which only training can make examples of.
        self.story(self.harbor, "Regatta results")
        self.story(self.city, "Council budget")
        self.story(self.weather, "Council garden")
        # apps/relevance/test_builder.py: the team's training, kept on the owner's account, and the owner's own
        # training for every site, which never reaches the team's sites.
        self.train_title(self.owner, self.harbor, "Regatta", 1)
        self.train_site(self.owner, self.city, 1)
        self.train_site(self.owner, self.rival, -1)
        self.train_title(self.owner, None, "Council", 1, scope="global")
        self.train_site(self.rosa, self.hers, 1)

        self.pressed(self.owner, fair, 1)
        self.starred(self.marta, council_vote)
        self.read(self.rosa, (notes, 40), (column, 40))
        self.read(self.marta, (scoop, 40))
        self.pressed(self.tomas, fares, -1)
        self.read(self.tomas, (lanes, 5))
        self.collect()
        self.assertEqual(self.post(self.tomas, "leave", team_id=self.team.pk)["code"], 1)
        # apps/relevance/test_builder.py: a signal a collection that began before tomas left wrote after its cleanup.
        self.signal_document(self.owner, self.team_scope, self.tomas, lanes.story_hash, kind="open")
        team = self.start(self.owner, self.team_scope)
        lease = self.relevance_redis.lock(drain_lease_key(*team), timeout=60)
        self.assertTrue(lease.acquire(blocking=False))
        try:
            self.assertEqual(builder.refresh_profile(team), builder.REBUILT)
        finally:
            lease.release()
        for person in (self.owner, self.rosa):
            self.start(person)
            self.assertEqual(self.rebuild(person), builder.REBUILT)

        self.assertEqual(
            self.examples(self.owner, self.team_scope),
            {
                "Harbor fair": (1, 1.0, "more"),
                "Council vote": (1, 0.8, "save"),
                "Harbor notes": (1, 0.4, "read"),
                "Rival scoop": (1, 0.4, "read"),
                "Regatta results": (1, 0.6, "trained"),
                # apps/relevance/test_builder.py: a press stays with the team after its presser leaves.
                "Ferry fares": (-1, 1.0, "less"),
            },
        )
        self.assertEqual(self.examples(self.owner), {"Council garden": (1, 0.6, "trained")})
        self.assertEqual(self.examples(self.rosa), {"Her column": (1, 0.4, "read")})

        team_affinity = self.profile(self.owner, self.team_scope).affinity
        self.assertLessEqual(
            set(team_affinity), {str(site.pk) for site in (self.city, self.harbor, self.rival)}
        )
        # apps/relevance/test_builder.py: a long read lifts a site a little, and the team's training of the site
        # nudges it up or down past that, never beyond the cap.
        self.assertGreater(team_affinity.get(str(self.city.pk), 0), team_affinity.get(str(self.harbor.pk), 0))
        self.assertGreater(team_affinity.get(str(self.harbor.pk), 0), 0)
        self.assertLess(team_affinity.get(str(self.rival.pk), 0), 0)
        self.assertLessEqual(max(abs(value) for value in team_affinity.values()), builder.AFFINITY_CAP)
        self.assertLessEqual(set(self.profile(self.owner).affinity), {str(self.weather.pk)})
        self.assertEqual(set(self.profile(self.rosa).affinity), {str(self.hers.pk)})

    def test_each_profile_is_calibrated_and_measured_on_its_own_sites_and_reading(self):
        add_relevance_account(self.owner.pk)
        self.indexed(self.harbor, self.weather)
        team_sample = self.recent_stories(self.harbor, 22, axis=0)
        self.recent_stories(self.weather, 25, axis=20)
        for number in range(6):
            self.story(self.city, "City %s" % number, days_ago=2 + number)
        team_liked = self.embed(self.story(self.harbor, "Team liked"), 1.0, offset=40)
        own_liked = self.embed(self.story(self.weather, "Own liked"), 1.0, offset=41)
        self.pressed(self.owner, team_liked, 1)
        self.pressed(self.owner, own_liked, 1)
        # apps/relevance/test_builder.py: rosa reads most of the harbor's recent stories, and none of City Hall's,
        # on the team's shared read state.
        self.mark_read(self.rosa, *team_sample[:20])

        for scope in (self.team_scope, SCOPE_PERSONAL):
            self.assertEqual(self.rebuild(self.owner, scope), builder.REBUILT)

        team = self.profile(self.owner, self.team_scope)
        own = self.profile(self.owner)
        self.assertEqual((team.calibration["stories"], own.calibration["stories"]), (22, 25))
        self.assertGreater(team.affinity.get(str(self.harbor.pk), 0), 0)
        self.assertLess(team.affinity.get(str(self.city.pk), 0), 0)
        self.assertNotIn(str(self.harbor.pk), own.affinity)


class Test_RelevanceRebuilds(BuilderMixin, TestCase):
    def test_a_rebuild_that_fails_keeps_the_last_profile_and_says_when_and_the_next_one_succeeds(self):
        user, site = self.solo["archive"]
        self.indexed(site)
        self.recent_stories(site, 24, axis=0)
        first = self.embed(self.story(site, "First"), 1.0, offset=40)
        self.pressed(user, first, 1)
        key = self.key(user)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        built = self.profile(user)
        second = self.embed(self.story(site, "Second"), 1.0, offset=41)
        self.pressed(user, second, 1)

        self.search_away = True
        before = datetime.datetime.utcnow() - datetime.timedelta(seconds=1)
        self.assertEqual(builder.refresh_profile(key), builder.FAILED)
        failed = self.profile(user)
        self.assertEqual((failed.state, failed.failure), (STATE_FAILED, builder.SEARCH_UNAVAILABLE))
        self.assertGreaterEqual(failed.state_date, before)
        self.assertEqual(
            (failed.revision, failed.fingerprint, failed.positive_centroids, failed.calibration),
            (built.revision, built.fingerprint, built.positive_centroids, built.calibration),
        )
        self.assertEqual(set(self.examples(user)), {"First"})

        self.search_away = False
        find = Collection.find

        def mongo_away(collection, *args, **kwargs):
            if collection.name == "relevance_signal":
                raise AutoReconnect("relevance_signal is away")
            return find(collection, *args, **kwargs)

        with patch.object(Collection, "find", mongo_away):
            self.assertEqual(builder.refresh_profile(key), builder.FAILED)
        self.assertEqual(self.profile(user).failure, "AutoReconnect")
        self.assertEqual(self.profile(user).revision, 1)

        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        rebuilt = self.profile(user)
        self.assertEqual((rebuilt.state, rebuilt.failure, rebuilt.revision), (STATE_BUILT, None, 2))
        self.assertEqual(set(self.examples(user)), {"First", "Second"})

    def test_a_rebuild_whose_last_write_fails_says_so_and_keeps_what_the_profile_held(self):
        user, site = self.solo["archive"]
        self.indexed(site)
        self.recent_stories(site, 24, axis=0)
        self.pressed(user, self.embed(self.story(site, "First"), 1.0, offset=40), 1)
        key = self.key(user)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        built = self.profile(user)
        self.pressed(user, self.embed(self.story(site, "Second"), 1.0, offset=41), 1)
        update_one = Collection.update_one

        def last_write_away(collection, query, update, *args, **kwargs):
            if collection.name == "relevance_profile" and "examples" in update.get("$set", {}):
                raise AutoReconnect("relevance_profile is away")
            return update_one(collection, query, update, *args, **kwargs)

        with patch.object(Collection, "update_one", last_write_away):
            self.assertEqual(builder.refresh_profile(key), builder.FAILED)

        failed = self.profile(user)
        self.assertEqual((failed.state, failed.failure), (STATE_FAILED, "AutoReconnect"))
        self.assertEqual(
            (failed.revision, failed.fingerprint, failed.positive_centroids, failed.calibration),
            (built.revision, built.fingerprint, built.positive_centroids, built.calibration),
        )
        self.assertEqual(set(self.examples(user)), {"First"})

        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        rebuilt = self.profile(user)
        self.assertEqual((rebuilt.state, rebuilt.failure, rebuilt.revision), (STATE_BUILT, None, 2))
        self.assertEqual(set(self.examples(user)), {"First", "Second"})

    def test_a_rebuild_whose_worker_stopped_reads_as_failed_once_its_lease_is_over_and_the_next_one_runs(
        self,
    ):
        user, site = self.solo["archive"]
        self.pressed(user, self.embed(self.story(site, "Liked"), 1.0), 1)
        key = self.key(user)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)

        def stopped(seconds_ago):
            """A rebuild began seconds_ago and its worker stopped, its lease gone with it."""
            MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
                set__state=STATE_BUILDING,
                set__state_date=datetime.datetime.utcnow() - datetime.timedelta(seconds=seconds_ago),
                set__attempt="a worker that stopped",
            )
            return relevance_measure.describe_learned(self.profile(user))

        held = stopped(60)
        self.assertEqual((held["state"], held["failure"]), (STATE_BUILDING, None))
        held = stopped(builder.LEASE_SECONDS + 60)
        self.assertEqual((held["state"], held["failure"]), (STATE_FAILED, builder.STOPPED))

        self.pressed(user, self.embed(self.story(site, "Another"), 1.0, offset=1), 1)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        rebuilt = self.profile(user)
        self.assertEqual((rebuilt.state, rebuilt.failure, rebuilt.revision), (STATE_BUILT, None, 2))

    def test_only_the_rebuild_that_began_last_reports_on_the_profile(self):
        user, site = self.solo["archive"]
        self.pressed(user, self.embed(self.story(site, "Liked"), 1.0), 1)
        key = self.key(user)
        began, newer = [], []

        def newer_rebuild(newer_finds_index, older_finds_index):
            """An index answer that, the first time, lets the older rebuild's lease run out while it waits and runs a
            newer rebuild to its end, each finding the index there or away."""

            def answer(story_hashes, wait):
                if began:
                    return self.stored_vectors(story_hashes, wait) if newer_finds_index else None
                began.append(True)
                self.relevance_redis.delete(refresh_lease_key(*key))
                newer.append(builder.refresh_profile(key))
                return self.stored_vectors(story_hashes, wait) if older_finds_index else None

            return answer

        # apps/relevance/test_builder.py: the older one fails after the newer one rebuilt the profile.
        vectors.story_vectors.side_effect = newer_rebuild(newer_finds_index=True, older_finds_index=False)
        self.assertEqual(builder.refresh_profile(key), builder.SUPERSEDED)
        self.assertEqual(newer, [builder.REBUILT])
        profile = self.profile(user)
        self.assertEqual((profile.state, profile.failure, profile.revision), (STATE_BUILT, None, 1))

        # apps/relevance/test_builder.py: the older one finishes after a newer one began, which found the index away.
        self.pressed(user, self.embed(self.story(site, "Another"), 1.0, offset=1), 1)
        began.clear()
        newer.clear()
        vectors.story_vectors.side_effect = newer_rebuild(newer_finds_index=False, older_finds_index=True)
        self.assertEqual(builder.refresh_profile(key), builder.SUPERSEDED)
        self.assertEqual(newer, [builder.FAILED])
        profile = self.profile(user)
        self.assertEqual(
            (profile.state, profile.failure, profile.revision),
            (STATE_FAILED, builder.SEARCH_UNAVAILABLE, 1),
        )
        self.assertEqual(set(self.examples(user)), {"Liked"})

    def test_a_rebuild_that_read_the_profile_before_another_began_changes_nothing_whether_it_builds_or_fails(
        self,
    ):
        user, site = self.solo["archive"]
        self.pressed(user, self.embed(self.story(site, "Liked"), 1.0), 1)
        key = self.key(user)
        profile_sites = builder.profile_sites
        newer = []

        def stalled(then):
            """profile_sites for a rebuild that has read the profile and stalls there, its lease running out while a
            newer rebuild runs to its end, and then carries on (then is None) or fails (then is raised)."""

            def sites(asked_key):
                if newer:
                    return profile_sites(asked_key)
                newer.append(None)
                self.relevance_redis.delete(refresh_lease_key(*key))
                newer[0] = builder.refresh_profile(key)
                if then:
                    raise then
                return profile_sites(asked_key)

            return sites

        for revision, then in ((1, None), (2, DatabaseError("reader_usersubscription is away"))):
            with self.subTest(fails=bool(then)):
                newer.clear()
                self.pressed(
                    user, self.embed(self.story(site, "Liked %s" % revision), 1.0, offset=revision), 1
                )
                with patch.object(builder, "profile_sites", side_effect=stalled(then)):
                    self.assertEqual(builder.refresh_profile(key), builder.SUPERSEDED)
                self.assertEqual(newer, [builder.REBUILT])
                profile = self.profile(user)
                self.assertEqual(
                    (profile.state, profile.failure, profile.revision), (STATE_BUILT, None, revision)
                )

    def test_a_rebuild_asked_for_while_another_runs_builds_nothing_and_waits_and_both_make_one_revision(self):
        user, site = self.solo["archive"]
        self.pressed(user, self.embed(self.story(site, "Liked"), 1.0), 1)
        key = self.key(user)
        self.relevance_redis.zrem(REFRESH_REQUESTS_KEY, profile_member(*key))
        collect = builder.collect_signals
        meanwhile = []

        def collect_while_another_asks(collected_key):
            if not meanwhile:
                meanwhile.append(None)
                meanwhile[0] = builder.refresh_profile(collected_key)
            return collect(collected_key)

        with patch.object(builder, "collect_signals", side_effect=collect_while_another_asks):
            self.assertEqual(builder.refresh_profile(key), builder.REBUILT)

        self.assertEqual(meanwhile, [builder.BUSY])
        self.assertEqual(set(self.requested()), {profile_member(*key)})
        self.assertEqual(self.profile(user).revision, 1)
        self.assertEqual(builder.refresh_profile(key), builder.UNCHANGED)
        self.assertEqual(self.profile(user).revision, 1)

    def test_a_rebuild_whose_profile_was_written_meanwhile_writes_nothing(self):
        user, site = self.solo["archive"]
        self.pressed(user, self.embed(self.story(site, "Liked"), 1.0), 1)
        key = self.key(user)

        def written_meanwhile(story_hashes, wait):
            MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL).update_one(
                set__revision=7, set__fingerprint="another rebuild"
            )
            return self.stored_vectors(story_hashes, wait)

        vectors.story_vectors.side_effect = written_meanwhile
        self.assertEqual(builder.refresh_profile(key), builder.SUPERSEDED)

        profile = self.profile(user)
        self.assertEqual(
            (profile.revision, profile.fingerprint, profile.examples), (7, "another rebuild", [])
        )

    def test_a_profile_whose_account_lost_relevance_is_left_as_it_was(self):
        user, site = self.solo["archive"]
        self.pressed(user, self.embed(self.story(site, "Liked"), 1.0), 1)
        key = self.key(user)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        built = self.profile(user)
        Profile.objects.filter(user=user).update(is_archive=False, is_pro=False)

        self.assertEqual(builder.refresh_profile(key), builder.NOT_SERVED)

        profile = self.profile(user)
        self.assertEqual(
            (profile.revision, profile.fingerprint, profile.state_date),
            (built.revision, built.fingerprint, built.state_date),
        )


class Test_RelevanceRefreshRequests(BuilderMixin, TestCase):
    def queue_due(self, now=None):
        """The minute's task, with each rebuild it queues recorded rather than run. Requests of accounts outside
        these tests are put back, since the dev server shares them."""
        from apps.relevance.tasks import (
            RefreshRelevanceProfile,
            RefreshRequestedProfiles,
        )

        queued = []

        def record(account_id, scope):
            if account_id >= FIRST_USER_ID:
                queued.append((account_id, scope))
            else:
                request_refresh(RelevanceProfileKey(account_id, scope))

        with patch.object(RefreshRelevanceProfile, "delay", side_effect=record), patch.object(
            refresh.time, "time", return_value=now or time.time()
        ):
            RefreshRequestedProfiles()
        return queued

    def written(self, commands, session_key=None):
        """The Redis commands a request sent besides its session's, each without its scores, which are times."""
        return [
            [part[2:-1] if part.startswith("b'") else part for part in command if "." not in part]
            for command in commands
            if not session_key or session_key not in command
        ]

    def test_removing_or_restoring_a_contribution_asks_for_one_rebuild_only_when_it_changed(self):
        add_relevance_account(self.owner.pk)
        notes, fair = self.story(self.harbor, "Harbor notes"), self.story(self.harbor, "Harbor fair")
        self.read(self.rosa, (notes, 40))
        self.collect()
        team = profile_member(self.owner.pk, self.team_scope)
        client = self.client_for(User.objects.get(pk=self.rosa.pk))
        session_key = client.cookies[settings.SESSION_COOKIE_NAME].value

        def changing(story, restore=False):
            """(answer code, the Redis commands the request sent) of removing or restoring rosa's read of story."""
            self.relevance_redis.zrem(REFRESH_REQUESTS_KEY, team)
            data = dict(story_hash=story.story_hash, kind="read", scope="team")
            if restore:
                data["restore"] = "1"
            with self.redis_commands() as commands:
                answer = self.relevance(self.rosa, "remove_contribution", client=client, **data)
            return answer["code"], self.written(commands, session_key)

        asked = [["ZADD", "RLVr", "NX", team]]
        self.assertEqual(changing(notes), (1, asked))
        self.assertEqual(changing(notes), (1, []))
        self.assertEqual(changing(notes, restore=True), (1, asked))
        self.assertEqual(changing(notes, restore=True), (1, []))
        self.assertEqual(changing(fair), (-1, []))

    def test_a_seat_that_ends_with_reading_on_the_team_asks_for_one_rebuild_of_the_teams_profile(self):
        add_relevance_account(self.owner.pk)
        self.read(self.rosa, (self.story(self.harbor, "Harbor notes"), 40))
        self.collect()
        team = profile_member(self.owner.pk, self.team_scope)
        self.relevance_redis.zrem(REFRESH_REQUESTS_KEY, team)

        # apps/relevance/test_builder.py: tomas taught the team nothing by reading, saving or sharing.
        with self.redis_commands() as commands:
            self.assertEqual(self.post(self.tomas, "leave", team_id=self.team.pk)["code"], 1)
        self.assertEqual([command for command in commands if "RLVr" in command], [])
        self.assertEqual(self.requested(), {})

        self.assertEqual(self.post(self.rosa, "leave", team_id=self.team.pk)["code"], 1)
        self.assertEqual(set(self.requested()), {team})

    def test_presses_in_a_burst_ask_for_one_rebuild_due_after_the_first_and_the_minutes_task_queues_it_once(
        self,
    ):
        from apps.relevance.tasks import RefreshRelevanceProfile

        user, site = self.solo["archive"]
        first, second = self.story(site, "First"), self.story(site, "Second")
        member = profile_member(user.pk, SCOPE_PERSONAL)
        with patch.object(RefreshRelevanceProfile, "delay") as queued_by_request:
            before = time.time()
            self.pressed(user, first, 1)
            due = self.requested()[member]
            self.assertGreaterEqual(due, before + REFRESH_DEBOUNCE_SECONDS)
            self.pressed(user, first, -1)
            self.pressed(user, second, 1)
            self.pressed(user, first, 0)
            self.pressed(self.rosa, self.story(self.harbor, "Harbor"), 1)
        self.assertEqual(queued_by_request.call_count, 0)
        self.assertEqual(self.requested(), {member: due, profile_member(self.owner.pk, self.team_scope): ANY})
        # apps/relevance/test_builder.py: a press counts as using the profile, which the nightly rebuild goes by.
        self.assertGreaterEqual(
            self.profile(user).used_date or datetime.datetime.min,
            datetime.datetime.utcfromtimestamp(before) - datetime.timedelta(seconds=1),
        )

        self.assertEqual(self.queue_due(now=due - 1), [])
        self.assertEqual(
            sorted(self.queue_due(now=due + 1)),
            sorted([(user.pk, SCOPE_PERSONAL), (self.owner.pk, self.team_scope)]),
        )
        self.assertEqual(self.requested(), {})
        self.assertEqual(self.queue_due(now=due + 60), [])

    def test_a_request_leaves_only_once_its_rebuild_is_queued_and_one_that_fails_waits_with_those_after_it(
        self,
    ):
        from kombu.exceptions import OperationalError

        from apps.relevance.tasks import (
            RefreshRelevanceProfile,
            RefreshRequestedProfiles,
        )

        first, second, third = (self.key(self.solo[plan][0]) for plan in ("archive", "pro", "premium"))
        members = {key: profile_member(*key) for key in (first, second, third)}
        now = time.time()
        for place, key in enumerate((first, second, third)):
            request_refresh(key, now=now - 100 + place)
        queued, meanwhile = [], []

        def queue(account_id, scope):
            key = RelevanceProfileKey(account_id, scope)
            if account_id < FIRST_USER_ID:
                # apps/relevance/test_builder.py: the dev server's own requests share the set, and go back to it.
                request_refresh(key)
            elif key == second:
                raise OperationalError("the broker is away")
            else:
                queued.append(key)
            if key == first:
                # apps/relevance/test_builder.py: another run at the same moment, and a press on the first profile.
                meanwhile.append(self.queue_due())
                request_refresh(first)

        with patch.object(RefreshRelevanceProfile, "delay", side_effect=queue):
            RefreshRequestedProfiles()

        self.assertEqual((queued, meanwhile), ([first], [[]]))
        requested = self.requested()
        self.assertEqual(set(requested), set(members.values()))
        self.assertLessEqual(max(requested[members[second]], requested[members[third]]), time.time())
        # apps/relevance/test_builder.py: the press made while the run went on is a request of its own, due later.
        self.assertGreater(requested[members[first]], now)
        self.assertEqual(
            [
                member
                for member in self.relevance_redis.zrange(QUEUING_REFRESHES_KEY, 0, -1)
                if int(member.split(":")[0]) >= FIRST_USER_ID
            ],
            [],
        )

        # apps/relevance/test_builder.py: both went back due when the run took them, so in either order.
        self.assertEqual(sorted(self.queue_due()), sorted([second, third]))
        self.assertEqual(set(self.requested()), {members[first]})

    def test_a_press_costs_one_redis_command_more_and_nothing_else(self):
        user, site = self.solo["archive"]
        story = self.story(site, "Ferry")
        client = self.client_for(User.objects.get(pk=user.pk))
        session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
        with self.mongo_calls() as calls, self.redis_commands() as commands, CaptureQueriesContext(
            connection
        ) as queries:
            self.assertEqual(self.press(user, story, 1, client=client)["code"], 1)

        # apps/relevance/test_builder.py: the press as S2 made it, and the one request for a rebuild.
        self.assertEqual(
            self.written(commands, session_key),
            [
                ["ZADD", "RLVa", str(user.pk)],
                ["ZADD", "RLVr", "NX", profile_member(user.pk, SCOPE_PERSONAL)],
            ],
        )
        self.assertEqual(
            calls,
            [("stories", "find"), ("relevance_profile", "update_one"), ("relevance_feedback", "update_one")],
        )
        self.assertEqual(
            [query["sql"].split(" FROM ")[1].split(" ")[0] for query in queries.captured_queries],
            ['"auth_user"', '"profile_profile"', '"reader_usersubscription"'],
        )

    def test_a_collection_that_changed_what_a_profile_learns_from_marks_it_used_and_asks_for_a_rebuild(self):
        add_relevance_account(self.owner.pk)
        notes = self.story(self.harbor, "Harbor notes")
        team = self.key(self.owner, self.team_scope)
        before = datetime.datetime.utcnow() - datetime.timedelta(seconds=1)

        self.read(self.rosa, (notes, 40))
        self.collect()

        self.assertEqual(set(self.requested()), {profile_member(*team)})
        self.assertGreaterEqual(self.profile(self.owner, self.team_scope).used_date, before)

        # apps/relevance/test_builder.py: a read on a site rosa doesn't read now is dropped, and asks for nothing.
        self.relevance_redis.zrem(REFRESH_REQUESTS_KEY, profile_member(*team))
        rival_story = self.story(self.rival, "Rival scoop")
        self.relevance_redis.lpush(
            "RLVe:%s:%s" % team, "%s|40|%s|%s" % (rival_story.story_hash, self.rosa.pk, int(time.time()))
        )
        self.relevance_redis.sadd("RLVw", profile_member(*team))
        self.collect()
        self.assertEqual(self.requested(), {})

    def test_the_nightly_rebuild_takes_the_profiles_used_in_the_last_30_days_a_page_at_a_time(self):
        from apps.relevance.tasks import RefreshRelevanceProfile, RefreshUsedProfiles

        now = datetime.datetime.utcnow()
        used = {}
        for plan, days in (("archive", 2), ("pro", 12), ("premium", 25), ("free", 45)):
            account = self.solo[plan][0]
            MRelevanceProfile.objects.create(
                account_id=account.pk,
                scope=SCOPE_PERSONAL,
                used_date=now - datetime.timedelta(days=days),
            )
            used[plan] = account.pk
        MRelevanceProfile.objects.create(account_id=self.owner.pk, scope=self.team_scope)
        queued = []
        finds = []
        find = Collection.find

        def recording_find(collection, *args, **kwargs):
            if collection.name == "relevance_profile":
                finds.append(args[0] if args else kwargs.get("filter"))
            return find(collection, *args, **kwargs)

        with patch.object(refresh, "USED_PROFILES_BATCH", 2), patch.object(
            RefreshRelevanceProfile,
            "delay",
            side_effect=lambda account_id, scope: queued.append((account_id, scope)),
        ), patch.object(Collection, "find", recording_find), CaptureQueriesContext(connection) as queries:
            RefreshUsedProfiles()

        self.assertEqual(
            sorted(entry for entry in queued if entry[0] >= FIRST_USER_ID),
            sorted((used[plan], SCOPE_PERSONAL) for plan in ("archive", "pro", "premium")),
        )
        self.assertEqual(len(finds), 2)
        self.assertTrue(all("used_date" in str(query) for query in finds))
        self.assertEqual(queries.captured_queries, [])


class Test_RelevanceLearnedProfile(BuilderMixin, TestCase):
    def test_the_learned_profile_is_read_again_only_for_a_new_revision_or_a_new_profile(self):
        user, site = self.solo["archive"]
        self.indexed(site)
        self.recent_stories(site, 24, axis=0)
        self.pressed(user, self.embed(self.story(site, "First"), 1.0, offset=40), 1)
        key = self.key(user)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        first = learned_profile(key)

        with self.mongo_calls() as calls:
            again = learned_profile(key)
        self.assertIs(again, first)
        self.assertEqual(calls, [("relevance_profile", "find")])

        self.pressed(user, self.embed(self.story(site, "Second"), 1.0, offset=41), 1)
        self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        second = learned_profile(key)
        self.assertEqual((second.revision, second.positive.shape[0]), (2, 2))

        # apps/relevance/test_builder.py: a profile made again after its account's relevance was removed starts over,
        # and reaches the revision the first one had with what it learned itself.
        MRelevanceProfile.objects(account_id=user.pk).delete()
        MRelevanceFeedback.objects(account_id=user.pk).delete()
        for title, axis in (("Third", 42), ("Fourth", 43)):
            self.pressed(user, self.embed(self.story(site, title), 1.0, offset=axis), 1)
            self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        again = learned_profile(key)
        self.assertEqual(again.revision, 2)
        np.testing.assert_allclose(
            sorted(again.positive.tolist()),
            sorted([self.direction(1.0, offset=42).tolist(), self.direction(1.0, offset=43).tolist()]),
            atol=1e-6,
        )


class Test_RelevanceVectors(TestCase):
    def test_embeddings_are_asked_by_id_five_hundred_a_request_reading_only_the_vector(self):
        story_hashes = ["991001000:%06d" % number for number in range(1100)]
        requests = []

        class Index:
            def mget(self, body, index, **params):
                requests.append((sorted(body), len(body["ids"]), index, params))
                return {
                    "docs": [
                        {
                            "_id": story_hash,
                            "found": True,
                            "_source": {"content_vector": [3.0, 4.0] + [0.0] * 254},
                        }
                        if story_hash.endswith("0")
                        else {"_id": story_hash, "found": False}
                        for story_hash in body["ids"]
                    ]
                }

        with patch.object(vectors, "discover_client", return_value=Index()):
            found = vectors.story_vectors(story_hashes + story_hashes[:50], wait=7)

        # apps/relevance/test_builder.py: each request waits as long as its caller said it may.
        asked = {"_source_includes": ["content_vector"], "request_timeout": 7}
        self.assertEqual(
            requests,
            [
                (["ids"], 500, DiscoverStory.index_name(), asked),
                (["ids"], 500, DiscoverStory.index_name(), asked),
                (["ids"], 100, DiscoverStory.index_name(), asked),
            ],
        )
        self.assertEqual(set(found), {story_hash for story_hash in story_hashes if story_hash.endswith("0")})
        vector = found["991001000:000010"]
        self.assertEqual((vector.dtype, vector.shape), (np.float32, (256,)))
        np.testing.assert_allclose(vector[:2], [0.6, 0.8], atol=1e-6)

        for failure in (
            elasticsearch.exceptions.ConnectionError("N/A", "away", None),
            elasticsearch.exceptions.ConnectionTimeout("TIMEOUT", "waited out its time", None),
        ):

            class Away:
                def mget(self, body, index, **params):
                    raise failure

            with self.subTest(failure=type(failure).__name__), patch.object(
                vectors, "discover_client", return_value=Away()
            ):
                self.assertIsNone(vectors.story_vectors(story_hashes[:3], wait=1))

    def test_a_story_the_index_could_not_answer_for_makes_the_answer_unknown_and_a_missing_one_is_left_out(
        self,
    ):
        found = {"_id": "991001000:000001", "found": True, "_source": {"content_vector": [1.0] + [0.0] * 255}}
        missing = {"_id": "991001000:000002", "found": False}
        # apps/relevance/test_builder.py: what an index answers for a document on a shard that is away.
        unanswered = {
            "_id": "991001000:000003",
            "error": {"type": "no_shard_available_action_exception", "reason": "No shard available"},
        }

        def answered(*docs):
            class Index:
                def mget(self, body, index, **params):
                    return {"docs": list(docs)}

            with patch.object(vectors, "discover_client", return_value=Index()):
                return vectors.story_vectors([doc["_id"] for doc in docs], wait=1)

        self.assertEqual(set(answered(found, missing)), {"991001000:000001"})
        self.assertIsNone(answered(found, unanswered))

    def test_every_ask_in_a_process_shares_one_client_for_the_discovery_index(self):
        made = []

        class Index:
            def __init__(self, *args, **kwargs):
                made.append(self)

            def mget(self, body, index, **params):
                return {"docs": [{"_id": story_hash, "found": False} for story_hash in body["ids"]]}

        with patch.object(vectors, "_client", None), patch.object(
            vectors.elasticsearch, "Elasticsearch", Index
        ):
            self.assertEqual(vectors.story_vectors(["991001000:000001"], wait=1), {})
            self.assertEqual(vectors.story_vectors(["991001000:000002"], wait=30), {})
            self.assertIs(vectors.discover_client(), made[0])
        self.assertEqual(len(made), 1)


class Test_RelevanceMeasureLearned(BuilderMixin, TestCase):
    def test_the_measure_shows_what_each_profile_learned_and_rebuilds_only_when_asked(self):
        add_relevance_account(self.owner.pk)
        add_relevance_account(self.rosa.pk)
        column, notes = self.story(self.hers, "Her column"), self.story(self.harbor, "Harbor notes")
        self.read(self.rosa, (column, 40), (notes, 40))

        class Index:
            def mget(self, body, index, _source):
                return {"docs": [{"_id": story_hash, "found": False} for story_hash in body["ids"]]}

        def measured(*options):
            output = io.StringIO()
            call_command("relevance_measure", self.rosa.username, *options, stdout=output)
            return output.getvalue()

        with patch.object(relevance_measure, "discover_client", return_value=Index()):
            with self.mongo_calls() as calls, self.redis_commands() as commands:
                looked = measured()
            rebuilt = measured("--rebuild")

        self.assertEqual([call for call in calls if call[1] in MONGO_WRITES], [])
        self.assertEqual([command for command in commands if command[0].upper() not in REDIS_READS], [])
        self.assertEqual(looked.count("no profile yet"), 2)
        self.assertEqual(rebuilt.count("rebuilt just now: rebuilt"), 2)
        self.assertIn("examples: 1, 0 with an embedding; positive: 1 read; negative: none", rebuilt)
        self.assertIn("calibration: no centroid to calibrate", rebuilt)
        self.assertEqual(
            (self.examples(self.rosa), self.examples(self.owner, self.team_scope)),
            ({"Her column": (1, 0.4, "read")}, {"Harbor notes": (1, 0.4, "read")}),
        )
