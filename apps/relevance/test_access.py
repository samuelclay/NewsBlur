"""Who may use relevance and whose taste ranks each site for them (apps/relevance/access.py), what deleting an account
removes of it (apps/relevance/models.py delete_account_relevance), and the measuring command."""

import contextlib
import datetime
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase
from pymongo.collection import Collection

from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.relevance.access import RelevanceProfileKey, relevance_profile_for
from apps.relevance.management.commands import relevance_measure
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    QUEUING_REFRESHES_KEY,
    QUEUING_RESCORES_KEY,
    REFRESH_REQUESTS_KEY,
    RELEVANCE_ACCOUNTS_KEY,
    REQUEST_KEYS,
    RESCORE_REQUESTS_KEY,
    SCOPE_PERSONAL,
    WAITING_PROFILES_KEY,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    profile_member,
    refresh_lease_key,
    rescore_claim_key,
    rescore_sites_key,
    team_scope,
)
from apps.relevance.refresh import request_refresh
from apps.relevance.rescoring import ask_rescore
from apps.statistics.rtrending import RTrendingStory
from apps.team.test_folder_callers import FIRST_USER_ID
from apps.team.test_reading import ReadingMixin

# apps/relevance/test_access.py: the pymongo calls through which mongoengine reads and writes documents.
MONGO_CALLS = (
    "find",
    "find_one",
    "find_one_and_update",
    "update_one",
    "update_many",
    "replace_one",
    "insert_one",
    "insert_many",
    "delete_one",
    "delete_many",
    "count_documents",
    "aggregate",
    "bulk_write",
)
MONGO_WRITES = {
    "find_one_and_update",
    "update_one",
    "update_many",
    "replace_one",
    "insert_one",
    "insert_many",
    "delete_one",
    "delete_many",
    "bulk_write",
}
REDIS_READS = {
    "EXISTS",
    "GET",
    "LRANGE",
    "SISMEMBER",
    "SMISMEMBER",
    "SMEMBERS",
    "ZRANGEBYSCORE",
    "ZSCORE",
    "ZMSCORE",
    "ZRANGE",
    "ZREVRANGE",
    "ZREVRANGEBYSCORE",
    "ZCARD",
    "SCARD",
    "HGET",
    "HMGET",
    "TTL",
}


class RelevanceMixin(ReadingMixin):
    """apps/relevance/test_access.py: Harbor Dispatch as apps/team/test_reading.py makes it, with the owner, marta (a
    manager), rosa and tomas (members), City Hall (city) and harbor, which everyone sees, and the owner's own Desk
    (weather). Competitors (rival) is a team folder only marta sees beside the owner, and rosa follows a site of her
    own, hers. Four accounts on no team, one per plan, each follow a site of their own."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_relevance)
        self.rival = self.site("rival")
        self.competitors = self.team_folder("Competitors", audience=[self.marta], feeds=[self.rival])
        self.hers = self.site("hers")
        self.follow(self.rosa, self.hers)
        self.solo = {}
        for plan in ("free", "premium", "archive", "pro"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            site = self.site("own-%s" % plan)
            self.own_folders(user, [site.pk])
            self.solo[plan] = (user, site)
        UserSubscription.objects.update(unread_count_neutral=1, needs_unread_recalc=False)
        self.relevance_redis = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        # apps/relevance/test_access.py: the scope Harbor Dispatch's profile is kept under on the owner's account.
        self.team_scope = team_scope(self.team.pk)

    def delete_relevance(self):
        MRelevanceProfile.objects(account_id__gte=FIRST_USER_ID).delete()
        for document in (MRelevanceFeedback, MRelevanceSignal):
            document.objects(account_id__gte=FIRST_USER_ID).delete()
            document.objects(user_id__gte=FIRST_USER_ID).delete()
        test_accounts = [
            member
            for member in self.relevance_redis.zrange(RELEVANCE_ACCOUNTS_KEY, 0, -1)
            if int(member) >= FIRST_USER_ID
        ]
        if test_accounts:
            self.relevance_redis.zrem(RELEVANCE_ACCOUNTS_KEY, *test_accounts)
        # apps/relevance/test_access.py: the profiles of these tests' accounts waiting or being collected. Their lists
        # go with every key naming a test account (apps/team/test_folder_callers.py delete_written_state).
        for key in (WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY):
            test_profiles = [
                member
                for member in self.relevance_redis.smembers(key)
                if member.split(":")[0].isdigit() and int(member.split(":")[0]) >= FIRST_USER_ID
            ]
            if test_profiles:
                self.relevance_redis.srem(key, *test_profiles)
        # apps/relevance/test_access.py: the rebuilds these tests' presses and collections asked for, and the
        # rescorings their training asked for, waiting or being queued.
        for key in REQUEST_KEYS:
            test_requests = [
                member
                for member in self.relevance_redis.zrange(key, 0, -1)
                if member.split(":")[0].isdigit() and int(member.split(":")[0]) >= FIRST_USER_ID
            ]
            if test_requests:
                self.relevance_redis.zrem(key, *test_requests)

    def using_relevance(self):
        return {
            int(member)
            for member in self.relevance_redis.zrange(RELEVANCE_ACCOUNTS_KEY, 0, -1)
            if int(member) >= FIRST_USER_ID
        }

    @contextlib.contextmanager
    def mongo_calls(self):
        """[(collection, pymongo call)] of everything mongoengine asks Mongo while the block runs."""
        calls = []

        def recording(name, original):
            def call(collection, *args, **kwargs):
                calls.append((collection.name, name))
                return original(collection, *args, **kwargs)

            return call

        with contextlib.ExitStack() as stack:
            for name in MONGO_CALLS:
                stack.enter_context(
                    patch.object(Collection, name, recording(name, getattr(Collection, name)))
                )
            yield calls

    @contextlib.contextmanager
    def redis_commands(self):
        """[[command, args...]] of every Redis command sent while the block runs, without what every request writes
        about itself (apps/team/test_reading.py ReadingMixin.record)."""
        commands = []

        def recording(original):
            def call(connection_self, *args, **options):
                command = [str(arg) for arg in args]
                if not (len(command) > 1 and command[1].startswith(("DB:", "ipr:"))):
                    commands.append(command)
                return original(connection_self, *args, **options)

            return call

        with patch.object(
            redis.Redis, "execute_command", recording(redis.Redis.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute_command", recording(redis.client.Pipeline.execute_command)
        ):
            yield commands

    def press_document(self, account, scope, user, story_hash, value=1, **fields):
        return MRelevanceFeedback.objects.create(
            account_id=account.pk,
            scope=scope,
            story_hash=story_hash,
            story_feed_id=int(story_hash.split(":")[0]),
            value=value,
            user_id=user.pk,
            story_title=fields.pop("story_title", story_hash),
            updated_date=fields.pop("updated_date", datetime.datetime.utcnow()),
            **fields,
        )

    def signal_document(self, account, scope, user, story_hash, kind="read"):
        return MRelevanceSignal.objects.create(
            account_id=account.pk,
            scope=scope,
            user_id=user.pk,
            story_hash=story_hash,
            kind=kind,
            seconds=40,
            date=datetime.datetime.utcnow(),
        )


class Test_RelevanceProfiles(RelevanceMixin, TestCase):
    def test_a_teams_sites_rank_by_the_teams_taste_for_who_sees_them_and_every_other_site_by_the_persons(
        self,
    ):
        archive, archive_site = self.solo["archive"]
        pro, pro_site = self.solo["pro"]
        owner, team = (self.owner.pk, SCOPE_PERSONAL), (self.owner.pk, self.team_scope)
        expected = [
            (self.solo["free"][0], self.solo["free"][1], None),
            (self.solo["premium"][0], self.solo["premium"][1], None),
            (archive, archive_site, (archive.pk, SCOPE_PERSONAL)),
            (archive, self.harbor, (archive.pk, SCOPE_PERSONAL)),
            (pro, pro_site, (pro.pk, SCOPE_PERSONAL)),
            (self.owner, self.harbor, team),
            (self.owner, self.rival, team),
            (self.owner, self.weather, owner),
            (self.marta, self.city, team),
            (self.marta, self.rival, team),
            (self.rosa, self.harbor, team),
            (self.rosa, self.rival, (self.rosa.pk, SCOPE_PERSONAL)),
            (self.rosa, self.hers, (self.rosa.pk, SCOPE_PERSONAL)),
            (self.tomas, self.weather, (self.tomas.pk, SCOPE_PERSONAL)),
        ]
        for user, site, profile in expected:
            with self.subTest(user=user.username, site=site.feed_title):
                user = User.objects.get(pk=user.pk)
                self.assertEqual(relevance_profile_for(user, site.pk), profile)
                story_hash = "%s:abcdef" % site.pk
                self.assertEqual(relevance_profile_for(user, story_hash), profile)


class Test_RelevanceCleanup(RelevanceMixin, TestCase):
    def test_deleting_an_account_removes_its_relevance_and_leaves_its_presses_on_the_team(self):
        harbor_story, hers_story = "%s:aaaaaa" % self.harbor.pk, "%s:bbbbbb" % self.hers.pk
        MRelevanceProfile.objects.create(account_id=self.rosa.pk, scope=SCOPE_PERSONAL)
        MRelevanceProfile.objects.create(account_id=self.owner.pk, scope=self.team_scope)
        self.press_document(self.rosa, SCOPE_PERSONAL, self.rosa, hers_story)
        self.signal_document(self.rosa, SCOPE_PERSONAL, self.rosa, hers_story)
        self.press_document(self.owner, self.team_scope, self.rosa, harbor_story)
        self.signal_document(self.owner, self.team_scope, self.rosa, harbor_story)
        self.press_document(self.owner, self.team_scope, self.marta, "%s:cccccc" % self.harbor.pk)
        self.signal_document(self.owner, self.team_scope, self.marta, harbor_story)
        for account in (self.rosa, self.owner):
            add_relevance_account(account.pk)
        rosas, teams = RelevanceProfileKey(self.rosa.pk, SCOPE_PERSONAL), RelevanceProfileKey(
            self.owner.pk, self.team_scope
        )
        for key in (rosas, teams):
            request_refresh(key)
            # apps/relevance/test_access.py: and a rescoring of each, as a change to training asks for one.
            asking = self.relevance_redis.pipeline()
            ask_rescore(key, [self.hers.pk])(asking)
            asking.execute()
            # apps/relevance/test_access.py: and the sites a rescoring of each has claimed.
            self.relevance_redis.hset(
                rescore_claim_key(*key),
                mapping={"run": "a run", "at": time.time(), "sites": str(self.hers.pk)},
            )
        self.relevance_redis.set(refresh_lease_key(*rosas), "held", ex=60)
        # apps/relevance/test_access.py: rebuilds and rescorings of hers being queued, one under a scope nothing else
        # names.
        for queuing in (QUEUING_REFRESHES_KEY, QUEUING_RESCORES_KEY):
            self.relevance_redis.zadd(
                queuing,
                {
                    profile_member(*rosas): time.time(),
                    profile_member(self.rosa.pk, team_scope(self.team.pk + 1)): time.time(),
                },
            )

        Profile.objects.get(user=self.rosa).delete_user(confirm=True, fast=True)

        # apps/relevance/test_access.py: her rebuild and rescoring requests, waiting or being queued, the sites waiting
        # for her rescoring and her lease go, and the team's requests stay.
        for key, kept in (
            (REFRESH_REQUESTS_KEY, {profile_member(*teams)}),
            (QUEUING_REFRESHES_KEY, set()),
            (RESCORE_REQUESTS_KEY, {profile_member(*teams)}),
            (QUEUING_RESCORES_KEY, set()),
        ):
            with self.subTest(key=key):
                self.assertEqual(
                    {
                        member
                        for member in self.relevance_redis.zrange(key, 0, -1)
                        if member.startswith(("%s:" % self.rosa.pk, "%s:" % self.owner.pk))
                    },
                    kept,
                )
        self.assertFalse(self.relevance_redis.exists(refresh_lease_key(*rosas)))
        self.assertFalse(self.relevance_redis.exists(rescore_sites_key(*rosas), rescore_claim_key(*rosas)))
        self.assertEqual(self.relevance_redis.exists(rescore_sites_key(*teams), rescore_claim_key(*teams)), 2)
        self.assertEqual(MRelevanceProfile.objects(account_id=self.rosa.pk).count(), 0)
        self.assertEqual(MRelevanceFeedback.objects(account_id=self.rosa.pk).count(), 0)
        self.assertEqual(MRelevanceSignal.objects(user_id=self.rosa.pk).count(), 0)
        # apps/relevance/test_access.py: her press on the team's site stays the team's, with who made it.
        self.assertEqual(
            sorted(
                MRelevanceFeedback.objects(account_id=self.owner.pk, scope=self.team_scope).values_list(
                    "story_hash", "user_id"
                )
            ),
            sorted([(harbor_story, self.rosa.pk), ("%s:cccccc" % self.harbor.pk, self.marta.pk)]),
        )
        self.assertEqual(MRelevanceSignal.objects(user_id=self.marta.pk).count(), 1)
        self.assertEqual(MRelevanceProfile.objects(account_id=self.owner.pk).count(), 1)
        self.assertEqual(self.using_relevance(), {self.owner.pk})

        # apps/relevance/test_access.py: an account that kept a team's taste on it, as an owner does, takes it along.
        former_owner, site = self.solo["archive"]
        MRelevanceProfile.objects.create(account_id=former_owner.pk, scope=self.team_scope)
        self.press_document(former_owner, SCOPE_PERSONAL, former_owner, "%s:dddddd" % site.pk)
        self.press_document(former_owner, self.team_scope, self.tomas, "%s:eeeeee" % site.pk)
        self.signal_document(former_owner, self.team_scope, self.tomas, "%s:eeeeee" % site.pk)
        add_relevance_account(former_owner.pk)

        Profile.objects.get(user=former_owner).delete_user(confirm=True, fast=True)

        for document in (MRelevanceProfile, MRelevanceFeedback, MRelevanceSignal):
            with self.subTest(document=document.__name__):
                self.assertEqual(document.objects(account_id=former_owner.pk).count(), 0)
        self.assertEqual(self.using_relevance(), {self.owner.pk})


class Test_RelevanceMeasure(RelevanceMixin, TestCase):
    def test_a_teammate_is_measured_with_the_team_sites_they_see_under_the_team_and_nothing_is_written(self):
        own = [self.story(self.hers, "Her column", 1), self.story(self.hers, "Her letter", 2)]
        harbor_fair = self.story(self.harbor, "Harbor fair", 1)
        harbor_notes = self.story(self.harbor, "Notes", 2)
        council = self.story(self.city, "Council vote", 1)
        self.story(self.rival, "Rival scoop", 1)
        self.mark_read(self.owner, harbor_notes)
        self.save(self.rosa, harbor_fair)
        self.save(self.marta, council)
        self.save(self.rosa, own[0])
        # apps/relevance/test_access.py: rosa read the harbor fair for 40 seconds today, as clients report it.
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        dwell_key = "%s:%s:%s" % (
            RTrendingStory.USER_DURATION_PREFIX,
            datetime.date.today().strftime("%Y-%m-%d"),
            RTrendingStory._story_shard(harbor_fair.story_hash),
        )
        dwell_member = RTrendingStory._story_user_member(harbor_fair.story_hash, self.rosa.pk)
        statistics.zadd(dwell_key, {dwell_member: 40})
        self.addCleanup(statistics.zrem, dwell_key, dwell_member)
        self.r.lpush("lRS:%s" % self.rosa.pk, harbor_fair.story_hash)

        class Index:
            def mget(self, body, index, _source):
                return {
                    "docs": [
                        {"_id": story_hash, "found": story_hash == council.story_hash}
                        for story_hash in body["ids"]
                    ]
                }

        with patch.object(
            relevance_measure, "discover_client", return_value=Index()
        ), self.mongo_calls() as calls, self.redis_commands() as commands:
            report = relevance_measure.measure(User.objects.get(pk=self.rosa.pk))
            owners = relevance_measure.measure(User.objects.get(pk=self.owner.pk))

        # apps/relevance/test_access.py: the owner holds the team's sites on their own account, and they still count
        # under the team, every team folder's.
        self.assertEqual(
            {scope: (profile["account"], profile["sites"]) for scope, profile in owners["profiles"].items()},
            {"personal": ("owner", 1), "team": ("owner", 3)},
        )

        self.assertEqual(
            {
                scope: (
                    profile["account"],
                    profile["sites"],
                    profile["unread"],
                    profile["unread_with_embeddings"],
                )
                for scope, profile in report["profiles"].items()
            },
            {"personal": ("rosa", 1, 2, 0), "team": ("owner", 2, 2, 1)},
        )
        self.assertEqual(
            {
                scope: (profile["people"], profile["saves"], profile["reads_3s"], profile["reads_30s"])
                for scope, profile in report["profiles"].items()
            },
            {"personal": (1, 1, 0, 0), "team": (4, 2, 1, 1)},
        )
        self.assertEqual([call for call in calls if call[1] in MONGO_WRITES], [])
        self.assertEqual([command for command in commands if command[0].upper() not in REDIS_READS], [])

    def measured(self, user):
        """measure(user), with a discovery index that has none of the stories."""

        class Index:
            def mget(self, body, index, _source):
                return {"docs": [{"_id": story_hash, "found": False} for story_hash in body["ids"]]}

        with patch.object(relevance_measure, "discover_client", return_value=Index()):
            return relevance_measure.measure(User.objects.get(pk=user.pk))

    def test_read_times_are_asked_one_command_per_day_and_shard_in_short_batches_outside_a_transaction(self):
        stories = [self.story(self.hers, "Her story %s" % number, number + 1) for number in range(6)]
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        today = datetime.date.today().strftime("%Y-%m-%d")
        for story, seconds in ((stories[0], 40), (stories[1], 12)):
            dwell_key = "%s:%s:%s" % (
                RTrendingStory.USER_DURATION_PREFIX,
                today,
                RTrendingStory._story_shard(story.story_hash),
            )
            dwell_member = RTrendingStory._story_user_member(story.story_hash, self.rosa.pk)
            statistics.zadd(dwell_key, {dwell_member: seconds})
            self.addCleanup(statistics.zrem, dwell_key, dwell_member)
        self.r.lpush("lRS:%s" % self.rosa.pk, *[story.story_hash for story in stories])
        shards = {RTrendingStory._story_shard(story.story_hash) for story in stories}

        batches = []
        execute = redis.client.Pipeline.execute

        def recording_execute(pipeline, *args, **kwargs):
            if pipeline.connection_pool is settings.REDIS_STATISTICS_POOL:
                batches.append((pipeline.transaction, [command[0] for command, _ in pipeline.command_stack]))
            return execute(pipeline, *args, **kwargs)

        with patch.object(relevance_measure, "READ_TIME_BATCH", 5), patch.object(
            redis.client.Pipeline, "execute", recording_execute
        ):
            report = self.measured(self.rosa)

        # apps/relevance/test_access.py: rosa's read times are asked once for each profile rosa has, rosa's own and
        # the team's.
        self.assertEqual(
            [name for _, names in batches for name in names],
            ["ZMSCORE"] * 2 * RTrendingStory.TTL_DAYS * len(shards),
        )
        self.assertEqual({len(names) <= 5 for _, names in batches}, {True})
        self.assertEqual({transaction for transaction, _ in batches}, {False})
        personal = report["profiles"]["personal"]
        self.assertEqual((personal["reads_3s"], personal["reads_30s"]), (2, 1))

    def test_the_median_unread_of_an_even_number_of_sites_is_the_mean_of_the_middle_two(self):
        for number in range(3):
            self.story(self.harbor, "Harbor story %s" % number, number + 1)
        self.story(self.city, "Council vote", 1)

        report = self.measured(self.rosa)

        team = report["profiles"]["team"]
        self.assertEqual((team["sites"], team["unread"]), (2, 4))
        self.assertEqual(team["unread_median_per_site"], 2)
