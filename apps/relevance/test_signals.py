"""What relevance learns from reading, saving and sharing (apps/relevance/signals.py), each person's list of what they
taught it and removing from it (apps/relevance/contributions.py, apps/relevance/views.py), what leaving a team takes
off the team's relevance, and what marking stories read costs for each kind of account."""

import contextlib
import datetime
import json as stdlib_json
import threading
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import baseconv
from pymongo.collection import Collection
from pymongo.errors import AutoReconnect

from apps.profile.models import Profile
from apps.relevance import metrics, signals
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.contributions import (
    CONTRIBUTIONS_CURSOR_SECONDS,
    CONTRIBUTIONS_PAGE_SIZE,
)
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    SCOPE_PERSONAL,
    WAITING_PROFILES_KEY,
    MRelevanceFeedback,
    MRelevanceSignal,
    add_relevance_account,
    drain_lease_key,
    draining_reads_key,
    team_scope,
    waiting_reads_key,
)
from apps.relevance.signals import collect_signals, drain_reads, mirror_saves_and_shares
from apps.relevance.test_feedback import FeedbackMixin
from apps.rss_feeds.models import Feed, MStarredStory, MStarredStoryCounts, MStory
from apps.social.models import MActivity, MSharedStory, MSocialProfile
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import site_accounts
from apps.team.models import Team, TeamFolder, TeamFolderMember, TeamMember
from apps.team.sites import add_team_site, remove_team_site
from apps.team.test_folder_callers import FIRST_FEED_ID, FIRST_USER_ID
from utils import json_functions as json


class SignalsMixin(FeedbackMixin):
    """apps/relevance/test_signals.py: RelevanceMixin's team and accounts (apps/relevance/test_access.py), reading
    with reading times as the clients send them, and the hourly collection run in place."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_read_times)
        self.addCleanup(self.delete_quality_actions)
        self.addCleanup(lambda: MSharedStory.objects(user_id__gte=FIRST_USER_ID).delete())
        for document in (MActivity, MSocialProfile, MStarredStoryCounts):
            self.addCleanup(document.objects(user_id__gte=FIRST_USER_ID).delete)
        self.story_titles = {}

    def story(self, feed, title, days_ago=1):
        story = super().story(feed, title, days_ago=days_ago)
        self.story_titles[story.story_hash] = title
        return story

    def read(self, user, *read_times, story_hash=()):
        """Stories marked read, story_hash, with the reading times of (story, seconds) pairs, as clients send both."""
        data = {"story_hash": [story.story_hash for story in story_hash]}
        if read_times:
            data["read_times"] = stdlib_json.dumps(
                {
                    story if isinstance(story, str) else story.story_hash: seconds
                    for story, seconds in read_times
                }
            )
        response = self.reader_post(User.objects.get(pk=user.pk), "mark_story_hashes_as_read", **data)
        self.assertEqual(response["code"], 1)
        return response

    def collect(self):
        """The hourly collection, with each waiting profile's own task run in place. Only these tests' profiles are
        collected: the dev server shares the set of profiles with reads waiting."""
        from apps.relevance.tasks import CollectProfileSignals, CollectRelevanceSignals

        def collect_profile(account_id, scope):
            if account_id >= FIRST_USER_ID:
                CollectProfileSignals(account_id=account_id, scope=scope)

        with patch.object(CollectProfileSignals, "delay", side_effect=collect_profile):
            CollectRelevanceSignals()

    def learned(self, account, scope):
        """{(who, story title, kind): (seconds, excluded)} of every signal under a profile, an account or its id and a
        scope."""
        usernames = dict(User.objects.filter(pk__gte=FIRST_USER_ID).values_list("pk", "username"))
        found = MRelevanceSignal.objects(account_id=getattr(account, "pk", account), scope=scope)
        return {
            (usernames.get(signal.user_id), self.story_titles.get(signal.story_hash), signal.kind): (
                signal.seconds,
                signal.excluded,
            )
            for signal in found
        }

    def signal_count(self):
        return MRelevanceSignal.objects(user_id__gte=FIRST_USER_ID).count()

    def waiting(self, account, scope):
        return self.relevance_redis.lrange(waiting_reads_key(getattr(account, "pk", account), scope), 0, -1)

    def waiting_profiles(self, key=WAITING_PROFILES_KEY):
        return {
            member
            for member in self.relevance_redis.smembers(key)
            if member.split(":")[0].isdigit() and int(member.split(":")[0]) >= FIRST_USER_ID
        }

    def collecting_profiles(self):
        return self.waiting_profiles(key=COLLECTING_PROFILES_KEY)

    def share(self, user, story):
        MSharedStory.objects.insert(
            MSharedStory(
                user_id=user.pk,
                story_feed_id=story.story_feed_id,
                story_guid=story.story_guid,
                story_hash=story.story_hash,
                story_title=story.story_title,
                story_permalink=story.story_permalink,
                story_date=story.story_date,
                shared_date=datetime.datetime.now(),
            )
        )

    def starred(self, user, story, saved=True):
        """A story saved, or unsaved, the way the clients do it."""
        path = "mark_story_hash_as_starred" if saved else "mark_story_hash_as_unstarred"
        response = self.reader_post(User.objects.get(pk=user.pk), path, story_hash=story.story_hash)
        self.assertEqual(response["code"], 1, response)

    def shared(self, user, story, shared=True):
        """A story shared, or unshared, the way the clients do it."""
        path = "share_story" if shared else "unshare_story"
        response = self.client_for(User.objects.get(pk=user.pk)).post(
            "/social/%s" % path, {"story_id": story.story_guid, "feed_id": story.story_feed_id}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.decode(response.content)["code"], 1)

    def delete_quality_actions(self):
        """Take these tests' saves and shares off the trending statistics the dev server shares (apps/statistics/
        rtrending.py RTrendingStory.record_quality_action)."""
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        today = datetime.date.today()
        for days in (0, 1):
            day = (today - datetime.timedelta(days=days)).strftime("%Y-%m-%d")
            for shard in range(RTrendingStory.USER_EVENT_SHARDS):
                key = "%s:%s:%s" % (RTrendingStory.QUALITY_ACTION_PREFIX, day, shard)
                members = [
                    member
                    for member in statistics.smembers(key)
                    if member.split(":")[0].isdigit() and int(member.split(":")[0]) >= FIRST_FEED_ID
                ]
                if members:
                    statistics.srem(key, *members)

    def contributions(self, user, **params):
        return self.relevance(user, "contributions", method="get", **params)

    def remove(self, user, story, kind, scope, restore=False):
        data = dict(story_hash=story.story_hash, kind=kind, scope=scope)
        if restore:
            data["restore"] = "1"
        return self.relevance(user, "remove_contribution", **data)


class Test_RelevanceReading(SignalsMixin, TestCase):
    def test_reads_of_3_seconds_become_opens_and_of_30_reads_once_each_and_only_a_longer_read_raises_one(
        self,
    ):
        user, site = self.solo["archive"]
        ferry, harbor, tide, storm = (
            self.story(site, title) for title in ("Ferry", "Harbor", "Tide", "Storm")
        )
        add_relevance_account(user.pk)
        me = (user, SCOPE_PERSONAL)

        self.read(user, story_hash=[ferry])
        self.read(user, (harbor, 2))
        self.assertEqual(self.waiting(*me), [])
        self.assertEqual(self.waiting_profiles(), set())

        self.read(user, (ferry, 3), (harbor, 30), (tide, 29), (storm, 1))
        self.assertEqual(len(self.waiting(*me)), 3)
        self.assertEqual(self.waiting_profiles(), {"%s:personal" % user.pk})
        self.collect()
        self.assertEqual(
            self.learned(*me),
            {
                ("solo-archive", "Ferry", "open"): (3, False),
                ("solo-archive", "Harbor", "read"): (30, False),
                ("solo-archive", "Tide", "open"): (29, False),
            },
        )
        self.assertEqual((self.waiting(*me), self.waiting_profiles()), ([], set()))
        # apps/relevance/test_signals.py: what a signal keeps of its story, to list it once the story expires.
        kept = MRelevanceSignal.objects.get(story_hash=ferry.story_hash)
        self.assertEqual((kept.story_title, kept.story_permalink), ("Ferry", ferry.story_permalink))

        self.read(user, (ferry, 40), (harbor, 10), (tide, 12))
        self.read(user, (tide, 5))
        self.collect()
        self.assertEqual(
            self.learned(*me),
            {
                ("solo-archive", "Ferry", "read"): (40, False),
                ("solo-archive", "Harbor", "read"): (30, False),
                ("solo-archive", "Tide", "open"): (29, False),
            },
        )
        self.assertEqual(self.signal_count(), 3)

    def test_a_teammates_reading_on_a_team_site_teaches_the_team_and_reading_on_their_own_sites_teaches_them(
        self,
    ):
        fair, council = self.story(self.harbor, "Harbor fair"), self.story(self.city, "Council vote")
        scoop, storm = self.story(self.rival, "Rival scoop"), self.story(self.weather, "Storm watch")
        column = self.story(self.hers, "Her column")
        for account in (self.owner, self.rosa):
            add_relevance_account(account.pk)

        self.read(self.rosa, (fair, 40), (column, 10))
        self.read(self.tomas, (council, 31))
        self.read(self.marta, (scoop, 35))
        self.read(self.owner, (storm, 50), (fair, 5))
        self.collect()

        self.assertEqual(
            self.learned(self.owner, self.team_scope),
            {
                ("rosa", "Harbor fair", "read"): (40, False),
                ("tomas", "Council vote", "read"): (31, False),
                ("marta", "Rival scoop", "read"): (35, False),
                ("owner", "Harbor fair", "open"): (5, False),
            },
        )
        self.assertEqual(
            self.learned(self.rosa, SCOPE_PERSONAL), {("rosa", "Her column", "open"): (10, False)}
        )
        self.assertEqual(
            self.learned(self.owner, SCOPE_PERSONAL), {("owner", "Storm watch", "read"): (50, False)}
        )
        self.assertEqual(self.signal_count(), 6)

    def test_a_read_on_a_site_the_person_does_not_read_or_for_a_profile_not_using_relevance_records_nothing(
        self,
    ):
        archive, archive_site = self.solo["archive"]
        pro, pro_site = self.solo["pro"]
        scoop, fair = self.story(self.rival, "Rival scoop"), self.story(self.harbor, "Harbor fair")
        theirs = self.story(pro_site, "Not theirs")
        for account in (self.owner, self.rosa, archive):
            add_relevance_account(account.pk)

        council = self.story(self.city, "Council vote")
        # apps/relevance/test_signals.py: a team site in a folder hidden from rosa, a team site archive isn't on, a site
        # another account follows, and hashes no story has.
        self.read(self.rosa, (scoop, 40))
        self.read(archive, (fair, 40), (theirs, 40), ("bad", 40), ("%s:abc" % archive_site.pk, 40))
        # apps/relevance/test_signals.py: pro reads its own site, but its profile has never used relevance.
        self.read(pro, (self.story(pro_site, "Own story"), 40))
        # apps/relevance/test_signals.py: a team site rosa sees as she reads it, in a folder hidden from rosa before
        # the reads are drained.
        self.read(self.rosa, (council, 40))
        TeamFolder.objects.filter(pk=self.city_hall.pk).update(audience=TeamFolder.AUDIENCE_CHOSEN)
        TeamFolderMember.objects.create(
            team_folder=self.city_hall, user=self.marta, kind=TeamFolderMember.KIND_AUDIENCE
        )
        Team.bump_folders_version(self.team.pk)

        self.collect()
        self.assertEqual(self.signal_count(), 0)
        self.assertEqual(self.waiting_profiles(), set())

    def test_the_reads_waiting_for_a_profile_stay_within_their_cap_newest_first_and_expire(self):
        user, site = self.solo["archive"]
        stories = [self.story(site, "Story %s" % number) for number in range(6)]
        add_relevance_account(user.pk)
        with patch.object(signals, "WAITING_READS_CAP", 4):
            self.read(user, *[(story, 10) for story in stories[:3]])
            self.read(user, *[(story, 10) for story in stories[3:]])

        # apps/relevance/test_signals.py: the newest reads, every one of the second request and one of the first.
        waiting = [note.split("|")[0] for note in self.waiting(user, SCOPE_PERSONAL)]
        self.assertEqual(len(waiting), 4)
        self.assertEqual(set(waiting[:3]), {story.story_hash for story in stories[3:]})
        self.assertIn(waiting[3], {story.story_hash for story in stories[:3]})
        self.assertGreater(self.relevance_redis.ttl(waiting_reads_key(user.pk, SCOPE_PERSONAL)), 0)


class Test_RelevanceReadingCost(SignalsMixin, TestCase):
    """What relevance adds to marking stories read beyond the recorded comparison (apps/team/test_marking.py
    Test_MarkingCostOnNoTeam): nothing without reading times, one Redis command with them, and once the profile uses
    relevance one pipeline on top, with no query and nothing written to Mongo."""

    RELEVANCE_COLLECTIONS = ("relevance_signal", "relevance_profile", "relevance_feedback")

    def marking_cost(self, user, *read_times, story_hash=()):
        """(Redis commands on relevance keys, pipelines that write them, SQL queries written without the ids and times
        that change from run to run, relevance Mongo calls)."""
        names = self.ids()
        pipelines = []
        original_execute = redis.client.Pipeline.execute

        def execute(pipeline, *args, **kwargs):
            commands = [" ".join(str(arg) for arg in command[:2]) for command, _ in pipeline.command_stack]
            if any("RLV" in command for command in commands):
                pipelines.append(commands)
            return original_execute(pipeline, *args, **kwargs)

        with self.redis_commands() as commands, self.mongo_calls() as calls, CaptureQueriesContext(
            connection
        ) as queries, patch.object(redis.client.Pipeline, "execute", execute):
            self.read(user, *read_times, story_hash=story_hash)
        return (
            [command for command in commands if any("RLV" in arg for arg in command)],
            pipelines,
            [self.sql(query["sql"], names) for query in queries.captured_queries],
            [call for call in calls if call[0] in self.RELEVANCE_COLLECTIONS],
        )

    def test_marking_read_costs_one_lookup_with_read_times_and_once_used_one_pipeline_and_never_a_query(self):
        user, site = self.solo["archive"]
        ferry, harbor, tide = self.story(site, "Ferry"), self.story(site, "Harbor"), self.story(site, "Tide")

        commands, pipelines, _, calls = self.marking_cost(user, story_hash=[ferry])
        self.assertEqual((commands, pipelines, calls), ([], [], []))

        lookup = ["ZMSCORE", "RLVa", str(user.pk)]
        commands, pipelines, unused_sql, calls = self.marking_cost(user, (harbor, 40), (tide, 5))
        self.assertEqual((commands, pipelines, calls), ([lookup], [], []))

        add_relevance_account(user.pk)
        commands, pipelines, used_sql, calls = self.marking_cost(user, (harbor, 40), (tide, 5))
        self.assertEqual(commands[0], lookup)
        self.assertEqual(len(commands), 6)
        self.assertEqual(
            pipelines,
            [
                [
                    "LPUSH RLVe:%s:personal" % user.pk,
                    "LTRIM RLVe:%s:personal" % user.pk,
                    "EXPIRE RLVe:%s:personal" % user.pk,
                    "SADD RLVw",
                    # apps/relevance/test_signals.py: which of the stories were opened out of a list in relevance
                    # order, for the counters (apps/relevance/metrics.py), in the same round trip.
                    "EVAL %s" % metrics.OPENED_SCRIPT,
                ]
            ],
        )
        # apps/relevance/test_signals.py: exactly the queries the request asked before the profile used relevance.
        self.assertEqual(used_sql, unused_sql)
        self.assertEqual(calls, [])

        # apps/relevance/test_signals.py: with a story marked read too, the same queries as once relevance is unused.
        _, pipelines, used_sql, calls = self.marking_cost(user, (ferry, 40), story_hash=[tide])
        self.assertEqual((len(pipelines), calls), (1, []))
        self.relevance_redis.zrem("RLVa", user.pk)
        _, pipelines, unused_sql, _ = self.marking_cost(user, (ferry, 40), story_hash=[harbor])
        self.assertEqual((pipelines, used_sql), ([], unused_sql))

        # apps/relevance/test_signals.py: a teammate reading a team site and one of their own asks one lookup for both
        # accounts, and once the team's profile uses relevance, one pipeline and the same queries as before.
        fair, column = self.story(self.harbor, "Harbor fair"), self.story(self.hers, "Her column")
        self.read(self.rosa, story_hash=[fair, column])
        before = self.marking_cost(self.rosa, (fair, 40), (column, 40))
        self.assertEqual(before[:2], ([["ZMSCORE", "RLVa", str(self.owner.pk), str(self.rosa.pk)]], []))
        add_relevance_account(self.owner.pk)
        commands, pipelines, sql, calls = self.marking_cost(self.rosa, (fair, 40), (column, 40))
        self.assertEqual([command for command in commands if command[0] == "ZMSCORE"], before[0])
        self.assertEqual(
            pipelines, [["LPUSH %s" % waiting_reads_key(self.owner.pk, self.team_scope)] + pipelines[0][1:]]
        )
        self.assertEqual((len(pipelines), sql, calls), (1, before[2], []))


class Test_RelevanceCollecting(SignalsMixin, TestCase):
    def test_collecting_twice_or_twice_at_once_counts_each_story_once(self):
        user, site = self.solo["archive"]
        ferry, harbor, tide = self.story(site, "Ferry"), self.story(site, "Harbor"), self.story(site, "Tide")
        add_relevance_account(user.pk)
        key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
        self.read(user, (ferry, 40), (harbor, 5))
        self.read(user, (tide, 31), (ferry, 12))
        self.save(user, harbor)

        # apps/relevance/test_signals.py: the drains at once. Threads can't see this test's rows, so which sites the
        # person reads is the answer the drain gets in this thread.
        sites_read = signals._sites_read(key, {site.pk})
        self.assertEqual(sites_read, {user.pk: {site.pk}})
        start, results, failures = threading.Barrier(4), [], []

        def collect():
            start.wait()
            try:
                results.append(drain_reads(key))
            except Exception as error:
                failures.append(error)

        threads = [threading.Thread(target=collect) for _ in range(4)]
        with patch.object(signals, "_sites_read", return_value=sites_read):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

        self.assertEqual(failures, [])
        expected = {
            ("solo-archive", "Ferry", "read"): (40, False),
            ("solo-archive", "Harbor", "open"): (5, False),
            ("solo-archive", "Tide", "read"): (31, False),
        }
        self.assertEqual(self.learned(*key), expected)
        self.assertEqual(sum(changes["reads_added"] for changes in results if changes), 3)

        expected[("solo-archive", "Harbor", "save")] = (None, False)
        for _ in range(2):
            self.assertFalse(collect_signals(key)["reads_added"])
            self.assertEqual(self.learned(*key), expected)
        self.assertEqual(self.signal_count(), 4)

        # apps/relevance/test_signals.py: while another collection holds the profile's lease, a second does nothing
        # and the reads keep waiting for it.
        self.read(user, (harbor, 33))
        lease = self.relevance_redis.lock(drain_lease_key(*key), timeout=60)
        self.assertTrue(lease.acquire(blocking=False))
        self.assertIsNone(collect_signals(key))
        self.collect()
        lease.release()
        self.assertEqual(len(self.waiting(*key)), 1)
        self.collect()
        self.assertEqual(self.learned(*key)[("solo-archive", "Harbor", "read")], (33, False))
        self.assertEqual(self.signal_count(), 4)

    def test_a_collection_stopped_half_way_loses_nothing_and_counts_nothing_twice(self):
        user, site = self.solo["archive"]
        ferry, harbor, tide = self.story(site, "Ferry"), self.story(site, "Harbor"), self.story(site, "Tide")
        add_relevance_account(user.pk)
        key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
        self.read(user, (ferry, 40), (harbor, 5))

        collection = type(MRelevanceSignal._get_collection())
        original_bulk_write = collection.bulk_write

        def stop_before_writing(written_collection, *args, **kwargs):
            raise RuntimeError("stopped")

        def stop_after_writing(written_collection, *args, **kwargs):
            original_bulk_write(written_collection, *args, **kwargs)
            raise RuntimeError("stopped")

        # apps/relevance/test_signals.py: stopped before its signals are written, then once more after they are and
        # before its list is let go.
        with patch.object(collection, "bulk_write", stop_before_writing), self.assertRaises(RuntimeError):
            collect_signals(key)
        self.assertEqual(self.learned(*key), {})
        self.assertEqual(len(self.relevance_redis.lrange(draining_reads_key(*key), 0, -1)), 2)
        with patch.object(collection, "bulk_write", stop_after_writing), self.assertRaises(RuntimeError):
            collect_signals(key)
        self.assertEqual(
            self.learned(*key),
            {("solo-archive", "Ferry", "read"): (40, False), ("solo-archive", "Harbor", "open"): (5, False)},
        )
        self.assertEqual(len(self.relevance_redis.lrange(draining_reads_key(*key), 0, -1)), 2)
        self.assertEqual(self.waiting_profiles(), {"%s:personal" % user.pk})

        self.read(user, (tide, 31), (harbor, 7))
        self.collect()
        self.assertEqual(
            self.learned(*key),
            {
                ("solo-archive", "Ferry", "read"): (40, False),
                ("solo-archive", "Harbor", "open"): (7, False),
                ("solo-archive", "Tide", "read"): (31, False),
            },
        )
        self.assertEqual(self.relevance_redis.exists(draining_reads_key(*key), waiting_reads_key(*key)), 0)
        self.assertEqual(self.waiting_profiles(), set())

        # apps/relevance/test_signals.py: a read noted while a drain writes, after its last round, waits for the next.
        original_write_reads = signals._write_reads

        def write_reads_while_reading(*args):
            self.read(user, (ferry, 50))
            return original_write_reads(*args)

        self.read(user, (tide, 33))
        with patch.object(signals, "DRAIN_ROUNDS", 1), patch.object(
            signals, "_write_reads", write_reads_while_reading
        ):
            self.collect()
        self.assertEqual(self.waiting_profiles(), {"%s:personal" % user.pk})
        self.collect()
        self.assertEqual(self.learned(*key)[("solo-archive", "Ferry", "read")], (50, False))
        self.assertEqual(self.waiting_profiles(), set())

    def test_a_profile_stops_waiting_only_once_its_whole_collection_is_done(self):
        user, site = self.solo["archive"]
        ferry, harbor, tide = self.story(site, "Ferry"), self.story(site, "Harbor"), self.story(site, "Tide")
        add_relevance_account(user.pk)
        key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
        member = "%s:personal" % user.pk
        self.read(user, (ferry, 40))
        self.save(user, harbor)

        # apps/relevance/test_signals.py: the mirror fails, as it does while Mongo is away, after the drain wrote.
        original_find = Collection.find

        def find(collection, *args, **kwargs):
            if collection.name == MStarredStory._get_collection_name():
                raise AutoReconnect("Mongo is away")
            return original_find(collection, *args, **kwargs)

        with patch.object(Collection, "find", find), self.assertRaises(AutoReconnect):
            self.collect()
        self.assertEqual(self.learned(*key), {("solo-archive", "Ferry", "read"): (40, False)})
        self.assertEqual((self.waiting_profiles(), self.collecting_profiles()), ({member}, set()))
        self.collect()
        self.assertEqual(
            self.learned(*key),
            {
                ("solo-archive", "Ferry", "read"): (40, False),
                ("solo-archive", "Harbor", "save"): (None, False),
            },
        )
        self.assertEqual((self.waiting_profiles(), self.collecting_profiles()), (set(), set()))

        # apps/relevance/test_signals.py: a read noted while the collection mirrors, after its drain, still waits, and
        # so does a save made once the mirror has read the person's saves.
        original_mirror = signals._mirror

        def mirror_while_reading(mirrored_key, reset):
            self.read(user, (tide, 31))
            return original_mirror(mirrored_key, reset)

        def mirror_then_save(mirrored_key, reset):
            changes = original_mirror(mirrored_key, reset)
            self.starred(user, tide)
            return changes

        for mirror, noted in ((mirror_while_reading, ("Tide", "read")), (mirror_then_save, ("Tide", "save"))):
            with self.subTest(noted=noted):
                self.read(user, (ferry, 45))
                with patch.object(signals, "_mirror", mirror):
                    self.collect()
                self.assertEqual(self.waiting_profiles(), {member})
                self.collect()
                self.assertIn(("solo-archive",) + noted, self.learned(*key))
                self.assertEqual(self.waiting_profiles(), set())

        # apps/relevance/test_signals.py: a collection that stops for good once it has begun, as a worker that is
        # killed does with nothing of its own run after, leaves its profile to the next hourly run.
        MStarredStory.objects(user_id=user.pk, story_hash=harbor.story_hash).delete()
        self.read(user, (tide, 33))

        def stop_for_good(mirrored_key, reset):
            raise SystemExit()

        with patch.object(signals, "_mirror", stop_for_good), self.assertRaises(SystemExit):
            self.collect()
        self.assertEqual((self.waiting_profiles(), self.collecting_profiles()), (set(), {member}))
        self.collect()
        self.assertEqual(
            self.learned(*key),
            {
                ("solo-archive", "Ferry", "read"): (45, False),
                ("solo-archive", "Tide", "read"): (33, False),
                ("solo-archive", "Tide", "save"): (None, False),
            },
        )
        self.assertEqual((self.waiting_profiles(), self.collecting_profiles()), (set(), set()))

    def test_a_drain_or_a_mirror_alone_leaves_the_profile_waiting_for_what_it_did_not_do(self):
        user, site = self.solo["archive"]
        ferry, harbor = self.story(site, "Ferry"), self.story(site, "Harbor")
        add_relevance_account(user.pk)
        key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
        member = "%s:personal" % user.pk
        self.save(user, harbor)
        self.relevance_redis.sadd(WAITING_PROFILES_KEY, member)

        # apps/relevance/test_signals.py: a profile waiting for its mirror keeps waiting through a drain alone.
        self.assertFalse(drain_reads(key))
        self.assertEqual(self.waiting_profiles(), {member})
        self.assertEqual(mirror_saves_and_shares(key)["saves_added"], 1)
        self.assertEqual(self.waiting_profiles(), set())

        # apps/relevance/test_signals.py: one with reads waiting keeps waiting through a mirror alone, and a drain
        # alone leaves it for the mirror it skipped.
        self.read(user, (ferry, 40))
        self.assertFalse(mirror_saves_and_shares(key))
        self.assertEqual(self.waiting_profiles(), {member})
        self.assertEqual(drain_reads(key)["reads_added"], 1)
        self.assertEqual(self.waiting_profiles(), {member})
        self.assertFalse(collect_signals(key))
        self.assertEqual((self.waiting_profiles(), self.collecting_profiles()), (set(), set()))


class Test_RelevanceSavesAndShares(SignalsMixin, TestCase):
    def test_saves_and_shares_of_the_last_180_days_become_signals_once_and_go_when_the_save_or_share_goes(
        self,
    ):
        user, site = self.solo["archive"]
        ferry, harbor, tide = self.story(site, "Ferry"), self.story(site, "Harbor"), self.story(site, "Tide")
        add_relevance_account(user.pk)
        key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
        self.save(user, ferry)
        self.share(user, harbor)
        self.share(user, ferry)
        # apps/relevance/test_signals.py: a save from well before the 180 days.
        self.save(user, tide)
        MStarredStory.objects(user_id=user.pk, story_hash=tide.story_hash).update(
            set__starred_date=datetime.datetime.now() - datetime.timedelta(days=200)
        )

        expected = {
            ("solo-archive", "Ferry", "save"): (None, False),
            ("solo-archive", "Ferry", "share"): (None, False),
            ("solo-archive", "Harbor", "share"): (None, False),
        }
        changes = collect_signals(key)
        self.assertEqual((changes["saves_added"], changes["shares_added"]), (1, 2))
        self.assertEqual(self.learned(*key), expected)
        kept = MRelevanceSignal.objects.get(story_hash=harbor.story_hash)
        self.assertEqual((kept.story_title, kept.story_permalink), ("Harbor", harbor.story_permalink))

        collect_signals(key)
        self.assertEqual(self.learned(*key), expected)
        self.assertEqual(self.signal_count(), 3)

        MStarredStory.objects(user_id=user.pk, story_hash=ferry.story_hash).delete()
        MSharedStory.objects(user_id=user.pk, story_hash=harbor.story_hash).delete()
        changes = collect_signals(key)
        self.assertEqual((changes["saves_removed"], changes["shares_removed"]), (1, 1))
        self.assertEqual(self.learned(*key), {("solo-archive", "Ferry", "share"): (None, False)})

        # apps/relevance/test_signals.py: an account that leaves Premium Archive keeps what it taught, untouched.
        Profile.objects.filter(user=user).update(is_archive=False)
        MSharedStory.objects(user_id=user.pk).delete()
        self.assertFalse(collect_signals(key))
        self.assertEqual(self.learned(*key), {("solo-archive", "Ferry", "share"): (None, False)})

    def test_a_removed_contribution_never_comes_back_by_mirroring_or_by_reading_the_story_again(self):
        user, site = self.solo["archive"]
        ferry, harbor = self.story(site, "Ferry"), self.story(site, "Harbor")
        add_relevance_account(user.pk)
        key = RelevanceProfileKey(user.pk, SCOPE_PERSONAL)
        self.read(user, (ferry, 5))
        self.save(user, harbor)
        self.collect()
        collect_signals(key)

        for story, kind in ((ferry, "open"), (harbor, "save")):
            response = self.remove(user, story, kind, "personal")
            self.assertEqual((response["code"], response["excluded"]), (1, True))

        self.read(user, (ferry, 45))
        self.collect()
        collect_signals(key)
        expected = {
            ("solo-archive", "Ferry", "read"): (45, True),
            ("solo-archive", "Harbor", "save"): (None, True),
        }
        self.assertEqual(self.learned(*key), expected)

        # apps/relevance/test_signals.py: unsaved and saved again, it stays removed.
        MStarredStory.objects(user_id=user.pk, story_hash=harbor.story_hash).delete()
        collect_signals(key)
        self.assertEqual(self.learned(*key), expected)
        self.save(user, harbor)
        collect_signals(key)
        self.assertEqual(self.learned(*key), expected)

        # apps/relevance/test_signals.py: an open that a longer read raised is still one contribution, named by either.
        response = self.remove(user, ferry, "open", "personal", restore=True)
        self.assertEqual((response["code"], response["excluded"]), (1, False))
        self.assertEqual(self.learned(*key)[("solo-archive", "Ferry", "read")], (45, False))
        self.assertEqual(self.signal_count(), 2)

    def test_a_teammates_saves_on_team_sites_they_see_teach_the_team_and_every_other_save_is_their_own(self):
        fair, council = self.story(self.harbor, "Harbor fair"), self.story(self.city, "Council vote")
        scoop, column = self.story(self.rival, "Rival scoop"), self.story(self.hers, "Her column")
        team, rosas = RelevanceProfileKey(self.owner.pk, self.team_scope), RelevanceProfileKey(
            self.rosa.pk, SCOPE_PERSONAL
        )
        self.save(self.rosa, fair)
        self.share(self.rosa, council)
        self.save(self.rosa, column)
        # apps/relevance/test_signals.py: a team site in a folder hidden from rosa, which rosa doesn't follow either.
        self.save(self.rosa, scoop)
        self.save(self.marta, scoop)

        collect_signals(team)
        collect_signals(rosas)
        self.assertEqual(
            self.learned(*team),
            {
                ("rosa", "Harbor fair", "save"): (None, False),
                ("rosa", "Council vote", "share"): (None, False),
                ("marta", "Rival scoop", "save"): (None, False),
            },
        )
        self.assertEqual(
            self.learned(*rosas),
            {("rosa", "Her column", "save"): (None, False), ("rosa", "Rival scoop", "save"): (None, False)},
        )

        # apps/relevance/test_signals.py: once City Hall is hidden from rosa, rosa's share of its story is rosa's own.
        TeamFolder.objects.filter(pk=self.city_hall.pk).update(audience=TeamFolder.AUDIENCE_CHOSEN)
        TeamFolderMember.objects.create(
            team_folder=self.city_hall, user=self.marta, kind=TeamFolderMember.KIND_AUDIENCE
        )
        Team.bump_folders_version(self.team.pk)
        collect_signals(team)
        collect_signals(rosas)
        self.assertNotIn(("rosa", "Council vote", "share"), self.learned(*team))
        self.assertIn(("rosa", "Council vote", "share"), self.learned(*rosas))
        self.assertEqual(self.signal_count(), 5)

    def test_a_save_or_share_alone_reaches_relevance_at_the_next_collection_and_so_does_its_removal(self):
        fair, column = self.story(self.harbor, "Harbor fair"), self.story(self.hers, "Her column")
        team = RelevanceProfileKey(self.owner.pk, self.team_scope)
        add_relevance_account(self.owner.pk)

        # apps/relevance/test_signals.py: rosa's own profile doesn't use relevance, so her save on her own site leaves
        # nothing waiting, and her save on a team site waits for the team's collection.
        self.starred(self.rosa, column)
        self.assertEqual(self.waiting_profiles(), set())
        steps = (
            (lambda: self.starred(self.rosa, fair), {("rosa", "Harbor fair", "save")}),
            (
                lambda: self.shared(self.rosa, fair),
                {("rosa", "Harbor fair", "save"), ("rosa", "Harbor fair", "share")},
            ),
            (lambda: self.starred(self.rosa, fair, saved=False), {("rosa", "Harbor fair", "share")}),
            (lambda: self.shared(self.rosa, fair, shared=False), set()),
        )
        for number, (change, expected) in enumerate(steps):
            with self.subTest(step=number):
                change()
                self.assertEqual(self.waiting_profiles(), {"%s:%s" % team})
                self.collect()
                self.assertEqual(set(self.learned(*team)), expected)
                self.assertEqual((self.waiting_profiles(), self.collecting_profiles()), (set(), set()))
        self.assertEqual(self.learned(self.rosa, SCOPE_PERSONAL), {})

    def test_a_story_saved_for_the_team_teaches_the_team_as_its_savers_and_never_the_owners_own_profile(self):
        fair, forecast = self.story(self.harbor, "Harbor fair"), self.story(self.weather, "Forecast")
        team = RelevanceProfileKey(self.owner.pk, self.team_scope)
        owners = RelevanceProfileKey(self.owner.pk, SCOPE_PERSONAL)
        add_relevance_account(self.owner.pk)

        def saves_held():
            """(account, team, saver) of each save of Harbor fair on an account, not those unsaving set aside."""
            return [
                (save.user_id, save.team_id, save.saved_by)
                for save in MStarredStory.objects(story_hash=fair.story_hash, user_id__ne=0)
            ]

        # apps/relevance/test_signals.py: rosa's save of a team site's story is the team's, kept on the owner's account
        # (apps/team/saves.py), and teaches the team as hers; the owner's save of a site of their own is the owner's.
        self.starred(self.rosa, fair)
        self.assertEqual(saves_held(), [(self.owner.pk, self.team.pk, self.rosa.pk)])
        self.starred(self.owner, forecast)
        self.assertEqual(self.waiting_profiles(), {"%s:%s" % team, "%s:%s" % owners})
        self.collect()
        self.assertEqual(self.learned(*team), {("rosa", "Harbor fair", "save"): (None, False)})
        self.assertEqual(self.learned(*owners), {("owner", "Forecast", "save"): (None, False)})

        # apps/relevance/test_signals.py: tomas unsaves the team's save, and rosa's signal goes at the next collection.
        self.starred(self.tomas, fair, saved=False)
        self.assertEqual(self.waiting_profiles(), {"%s:%s" % team})
        self.collect()
        self.assertEqual(self.learned(*team), {})

        # apps/relevance/test_signals.py: saved for the team again, it stays the team's once harbor leaves the team,
        # where the owner keeps it: it teaches neither the owner's own profile nor, on a site no longer the team's,
        # the team.
        self.starred(self.rosa, fair)
        self.collect()
        self.assertEqual(self.learned(*team), {("rosa", "Harbor fair", "save"): (None, False)})
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))
        collect_signals(team)
        collect_signals(owners)
        self.assertEqual(saves_held(), [(self.owner.pk, self.team.pk, self.rosa.pk)])
        self.assertEqual(self.learned(*team), {})
        self.assertEqual(self.learned(*owners), {("owner", "Forecast", "save"): (None, False)})

    def noting_cost(self, changes):
        """[(request, SQL, Redis commands, Mongo calls)] that noting each change for relevance (apps/relevance/
        signals.py note_saves_and_shares) costs within its request, for changes, (request, a callable that makes it)
        pairs. Each request must note once. Everything else those requests run is the code they ran before, which
        changed only to collect what they note."""
        costs = []
        with self.redis_commands() as commands, self.mongo_calls() as calls, CaptureQueriesContext(
            connection
        ) as queries:

            def noting(*args, **kwargs):
                start = (len(queries.captured_queries), len(commands), len(calls))
                noted = signals.note_saves_and_shares(*args, **kwargs)
                costs[-1].extend(
                    [
                        [query["sql"] for query in queries.captured_queries[start[0] :]],
                        commands[start[1] :],
                        calls[start[2] :],
                    ]
                )
                return noted

            with contextlib.ExitStack() as stack:
                for views in ("reader", "social", "api", "oauth", "profile"):
                    stack.enter_context(patch("apps.%s.views.note_saves_and_shares" % views, noting))
                for name, change in changes:
                    costs.append([name])
                    change()
        return [tuple(cost) for cost in costs]

    def saving_and_sharing(self, user, story):
        """A story saved, shared, unsaved and unshared the way the clients do it, as noting_cost takes them."""
        return (
            ("save", lambda: self.starred(user, story)),
            ("share", lambda: self.shared(user, story)),
            ("unsave", lambda: self.starred(user, story, saved=False)),
            ("unshare", lambda: self.shared(user, story, shared=False)),
        )

    def test_noting_saves_and_shares_costs_nothing_without_relevance_and_one_lookup_with_it(self):
        lookup = ["ZMSCORE", "RLVa"]
        for plan in ("free", "premium", "archive", "pro"):
            user, site = self.solo[plan]
            with self.subTest(plan=plan):
                costs = self.noting_cost(self.saving_and_sharing(user, self.story(site, "Ferry %s" % plan)))
                self.assertEqual([cost[0] for cost in costs], ["save", "share", "unsave", "unshare"])
                for name, sql, commands, calls in costs:
                    with self.subTest(request=name):
                        self.assertEqual(calls, [])
                        if plan in ("free", "premium"):
                            self.assertEqual((sql, commands), ([], []))
                            continue
                        self.assertEqual(commands, [lookup + [str(user.pk)]])
                        # apps/relevance/test_signals.py: Premium Pro finds whether its sites are a team's with the
                        # seat lookup site_accounts makes once a request (apps/team/folders.py active_seat). A save
                        # and an unsave made it already, to find whose saved stories the person sees (apps/team/
                        # saves.py saved_stories), and noting shares it.
                        self.assertEqual([query for query in sql if '"team_teammember"' not in query], [])
                        self.assertEqual(len(sql), 1 if plan == "pro" and name in ("share", "unshare") else 0)

                add_relevance_account(user.pk)
                costs = self.noting_cost(self.saving_and_sharing(user, self.story(site, "Harbor %s" % plan)))
                expected = (
                    []
                    if plan in ("free", "premium")
                    else [
                        lookup + [str(user.pk)],
                        ["SADD", WAITING_PROFILES_KEY, "%s:personal" % user.pk],
                    ]
                )
                self.assertEqual({str(cost[2]) for cost in costs}, {str(expected)})
                self.assertEqual({str(cost[3]) for cost in costs}, {"[]"})

        # apps/relevance/test_signals.py: a teammate's save on a team site, the team's save, asks about the owner's
        # account, the team's profile, and adds it once it uses relevance. Finding that the site is the team's takes
        # the seat lookup and the read of the cached team folders they see that site_accounts makes once a request,
        # cached here by an earlier request (apps/team/folders.py seat_and_overlay_data; these tests keep that cache in
        # memory). A save and an unsave made that lookup already to find the team's saves, and noting shares it.
        fair = self.story(self.harbor, "Harbor fair")
        add_relevance_account(self.owner.pk)
        site_accounts(User.objects.get(pk=self.rosa.pk))
        team_member = "%s:%s" % (self.owner.pk, self.team_scope)
        costs = self.noting_cost(self.saving_and_sharing(self.rosa, fair))
        for name, sql, commands, calls in costs:
            with self.subTest(teammate=name):
                self.assertEqual(
                    commands, [lookup + [str(self.owner.pk)], ["SADD", WAITING_PROFILES_KEY, team_member]]
                )
                self.assertEqual([query for query in sql if '"team_teammember"' not in query], [])
                self.assertEqual((len(sql), calls), (1 if name in ("share", "unshare") else 0, []))

        # apps/relevance/test_signals.py: removing every save at once asks about both of the teammate's profiles in
        # the one lookup, and adds the one that uses relevance. The removal has already made the seat lookup, to
        # have the team's kept counts of its saves counted again (apps/team/saves.py own_saves_removed), and noting
        # shares it.
        self.save(self.rosa, fair)
        client = self.client_for(User.objects.get(pk=self.rosa.pk))
        [(_, sql, commands, calls)] = self.noting_cost(
            [("every save removed", lambda: client.post("/profile/delete_starred_stories"))]
        )
        self.assertEqual(
            commands,
            [
                lookup + sorted([str(self.owner.pk), str(self.rosa.pk)]),
                ["SADD", WAITING_PROFILES_KEY, team_member],
            ],
        )
        self.assertEqual((len(sql), calls), (0, []))

    def other_ways_of_saving_and_sharing(self, user, site):
        """The bookmarklet's and IFTTT's saves and shares, and removing every share or save at once, as noting_cost
        takes them, with no two shares of the site on one day kept at once."""
        client = self.client_for(User.objects.get(pk=user.pk))
        page = {"title": "Ferry", "content": "<p>On time</p>", "feed_id": site.pk}
        ifttt = {"story_title": "Tide", "story_content": "<p>High</p>"}
        return (
            (
                "bookmarklet save",
                lambda: client.post("/api/save_story", dict(page, story_url="https://own.example/saved")),
            ),
            (
                "bookmarklet share",
                lambda: client.post("/api/share_story", dict(page, story_url="https://own.example/shared")),
            ),
            (
                "IFTTT save",
                lambda: self.ifttt(
                    user,
                    "actions/save-story",
                    actionFields=dict(ifttt, story_url="https://own.example/saved-2"),
                ),
            ),
            ("every share removed", lambda: client.post("/profile/delete_shared_stories")),
            (
                "IFTTT share",
                lambda: self.ifttt(
                    user,
                    "actions/share-story",
                    actionFields=dict(ifttt, story_url="https://own.example/shared-2"),
                ),
            ),
            ("every save removed", lambda: client.post("/profile/delete_starred_stories")),
        )

    def test_noting_from_the_bookmarklet_ifttt_or_a_removal_of_all_costs_the_same_and_reuses_a_seat_lookup(
        self,
    ):
        lookup = ["ZMSCORE", "RLVa"]
        for plan in ("free", "premium", "archive", "pro"):
            user, site = self.solo[plan]
            with self.subTest(plan=plan), patch.object(Feed, "get_feed_from_url", return_value=site):
                costs = self.noting_cost(self.other_ways_of_saving_and_sharing(user, site))
                for name, sql, commands, calls in costs:
                    with self.subTest(request=name):
                        self.assertEqual(calls, [])
                        if plan in ("free", "premium"):
                            self.assertEqual((sql, commands), ([], []))
                            continue
                        self.assertEqual(commands, [lookup + [str(user.pk)]])
                        self.assertEqual([query for query in sql if '"team_teammember"' not in query], [])
                        # apps/relevance/test_signals.py: the bookmarklet's and IFTTT's shares already found the
                        # person's sites to mark the story read, the bookmarklet's and IFTTT's saves already found the
                        # person's sites to know whether the save is the team's, and removing every save already found
                        # the person's team to have its kept counts counted again, so noting shares that request's seat
                        # lookup.
                        shares_lookup = (
                            "bookmarklet share",
                            "IFTTT share",
                            "bookmarklet save",
                            "IFTTT save",
                            "every save removed",
                        )
                        seat_lookups = 1 if plan == "pro" and name not in shares_lookup else 0
                        self.assertEqual(len(sql), seat_lookups)

    def test_every_other_way_a_save_or_share_is_added_or_removed_puts_its_profile_waiting(self):
        user, site = self.solo["archive"]
        add_relevance_account(user.pk)
        member = "%s:personal" % user.pk
        self.patch(Feed, "get_feed_from_url", return_value=site)
        client = self.client_for(User.objects.get(pk=user.pk))
        page = {"title": "Ferry", "content": "<p>On time</p>", "feed_id": site.pk}
        ifttt = {"story_title": "Tide", "story_content": "<p>High</p>"}

        def kinds():
            return sorted(signal.kind for signal in MRelevanceSignal.objects(account_id=user.pk))

        for name, change, expected in (
            (
                "bookmarklet save",
                lambda: client.post("/api/save_story", dict(page, story_url="https://own.example/saved")),
                ["save"],
            ),
            (
                "bookmarklet share",
                lambda: client.post("/api/share_story", dict(page, story_url="https://own.example/shared")),
                ["save", "share"],
            ),
            (
                "IFTTT save",
                lambda: self.ifttt(
                    user,
                    "actions/save-story",
                    actionFields=dict(ifttt, story_url="https://own.example/ifttt-saved"),
                ),
                ["save", "save", "share"],
            ),
            (
                "IFTTT share",
                lambda: self.ifttt(
                    user,
                    "actions/share-story",
                    actionFields=dict(ifttt, story_url="https://own.example/ifttt-shared"),
                ),
                ["save", "save", "share", "share"],
            ),
            (
                "every save removed",
                lambda: client.post("/profile/delete_starred_stories"),
                ["share", "share"],
            ),
            ("every share removed", lambda: client.post("/profile/delete_shared_stories"), []),
        ):
            with self.subTest(path=name):
                change()
                self.assertEqual(self.waiting_profiles(), {member})
                self.collect()
                self.assertEqual(kinds(), expected)
                self.assertEqual(self.waiting_profiles(), set())


class Test_RelevanceContributions(SignalsMixin, TestCase):
    def test_an_account_without_relevance_is_refused_before_anything_is_asked(self):
        for plan in ("free", "premium"):
            user, site = self.solo[plan]
            story = self.story(site, "Story %s" % plan)
            for path, method, data in (
                ("contributions", "get", {"scope": "personal"}),
                (
                    "remove_contribution",
                    "post",
                    {"story_hash": story.story_hash, "kind": "read", "scope": "personal"},
                ),
            ):
                client = self.client_for(user)
                session_key = client.cookies[settings.SESSION_COOKIE_NAME].value
                with self.subTest(
                    plan=plan, path=path
                ), self.mongo_calls() as calls, self.redis_commands() as commands, CaptureQueriesContext(
                    connection
                ) as queries:
                    response = self.relevance(user, path, method=method, client=client, **data)
                self.assertEqual((response["code"], response["reason"]), (-1, "not_allowed"))
                self.assertEqual(calls, [])
                self.assertEqual([command for command in commands if session_key not in command], [])
                self.assertEqual(
                    [
                        query["sql"]
                        for query in queries.captured_queries
                        if not any(
                            table in query["sql"]
                            for table in ('"auth_user"', '"django_session"', '"profile_profile"')
                        )
                    ],
                    [],
                )

    def test_a_person_lists_only_their_own_contributions_on_either_profile_and_the_team_total_is_only_a_count(
        self,
    ):
        fair, council = self.story(self.harbor, "Harbor fair", 1), self.story(self.city, "Council vote", 2)
        column, storm = self.story(self.hers, "Her column", 3), self.story(self.weather, "Storm watch", 4)
        for account in (self.owner, self.rosa):
            add_relevance_account(account.pk)
        self.read(self.rosa, (fair, 40), (column, 10))
        self.read(self.tomas, (fair, 17), (council, 35))
        self.read(self.owner, (storm, 50))
        self.save(self.rosa, council)
        self.collect()
        collect_signals(RelevanceProfileKey(self.owner.pk, self.team_scope))
        MStory.objects(story_hash=fair.story_hash).delete()

        def listed(user, scope):
            response = self.contributions(user, scope=scope)
            self.assertEqual(response["code"], 1, response)
            return response, sorted(
                (item["story_title"], item["kind"], item["seconds"], item["excluded"])
                for item in response["contributions"]
            )

        response, rosas = listed(self.rosa, "team")
        self.assertEqual(rosas, [("Council vote", "save", None, False), ("Harbor fair", "read", 40, False)])
        self.assertEqual(response["team_total"], 2)
        fair_item = next(item for item in response["contributions"] if item["story_hash"] == fair.story_hash)
        self.assertEqual(
            (fair_item["story_permalink"], fair_item["story_feed_id"]), (fair.story_permalink, self.harbor.pk)
        )
        self.assertEqual(response["feeds"][str(self.harbor.pk)]["feed_title"], self.harbor.feed_title)
        # apps/relevance/test_signals.py: nothing in the answer says who taught what beyond rosa's own.
        self.assertEqual(
            set(response) - {"authenticated", "result", "user_id"},
            {"code", "scope", "contributions", "feeds", "next_cursor", "team_total", "team_totals"},
        )
        self.assertEqual(response["user_id"], self.rosa.pk)
        self.assertEqual(
            set(fair_item),
            {
                "story_hash",
                "story_feed_id",
                "story_title",
                "story_permalink",
                "story_date",
                "kind",
                "seconds",
                "date",
                "excluded",
            },
        )
        self.assertEqual(
            listed(self.tomas, "team")[1],
            [("Council vote", "read", 35, False), ("Harbor fair", "open", 17, False)],
        )
        for user in (self.owner, self.marta):
            with self.subTest(user=user.username):
                response, items = listed(user, "team")
                self.assertEqual((items, response["team_total"]), ([], 2))
        self.assertEqual(listed(self.rosa, "personal")[1], [("Her column", "open", 10, False)])
        self.assertNotIn("team_total", listed(self.rosa, "personal")[0])
        self.assertEqual(listed(self.owner, "personal")[1], [("Storm watch", "read", 50, False)])

        self.remove(self.tomas, council, "read", "team")
        self.assertEqual(listed(self.tomas, "team")[1][0], ("Council vote", "read", 35, True))
        self.assertEqual(listed(self.rosa, "team")[0]["team_total"], 2)
        self.remove(self.rosa, council, "save", "team")
        self.assertEqual(listed(self.rosa, "team")[0]["team_total"], 1)

    def test_nobody_removes_or_restores_another_persons_contribution_whatever_their_role(self):
        fair = self.story(self.harbor, "Harbor fair")
        add_relevance_account(self.owner.pk)
        self.read(self.tomas, (fair, 40))
        self.collect()
        tomas = ("tomas", "Harbor fair", "read")

        for user, scope in (
            (self.owner, "team"),
            (self.marta, "team"),
            (self.rosa, "team"),
            (self.owner, "personal"),
        ):
            with self.subTest(user=user.username, scope=scope):
                response = self.remove(user, fair, "read", scope)
                self.assertEqual((response["code"], response["reason"]), (-1, "not_found"))
        self.assertEqual(self.learned(self.owner, self.team_scope)[tomas], (40, False))

        self.assertEqual(self.remove(self.tomas, fair, "read", "team")["code"], 1)
        response = self.remove(self.owner, fair, "read", "team", restore=True)
        self.assertEqual((response["code"], response["reason"]), (-1, "not_found"))
        self.assertEqual(self.learned(self.owner, self.team_scope)[tomas], (40, True))
        self.assertEqual(self.remove(self.tomas, fair, "read", "team", restore=True)["code"], 1)
        self.assertEqual(self.learned(self.owner, self.team_scope)[tomas], (40, False))

        for data, reason in (
            ({"story_hash": "bad", "kind": "read", "scope": "team"}, "invalid"),
            ({"story_hash": fair.story_hash, "kind": "press", "scope": "team"}, "invalid"),
            ({"story_hash": fair.story_hash, "kind": "read", "scope": "everyone"}, "invalid_scope"),
        ):
            with self.subTest(data=data):
                response = self.relevance(self.tomas, "remove_contribution", **data)
                self.assertEqual((response["code"], response["reason"]), (-1, reason))
        archive = self.solo["archive"][0]
        response = self.remove(archive, fair, "read", "team")
        self.assertEqual((response["code"], response["reason"]), (-1, "no_team"))

    def test_the_contributions_page_newest_first_with_a_cursor_only_for_its_person_and_list(self):
        user, site = self.solo["archive"]
        now = datetime.datetime.utcnow()
        # apps/relevance/test_signals.py: signals at one moment and an older one, so paging must break ties.
        for number in range(CONTRIBUTIONS_PAGE_SIZE + 2):
            self.signal_document(user, SCOPE_PERSONAL, user, "%s:%06x" % (site.pk, number))
        MRelevanceSignal.objects(user_id=user.pk).update(set__date=now)
        self.signal_document(user, SCOPE_PERSONAL, user, "%s:ffffff" % site.pk)
        MRelevanceSignal.objects(story_hash="%s:ffffff" % site.pk).update(
            set__date=now - datetime.timedelta(days=1)
        )

        first = self.contributions(user, scope="personal")
        self.assertEqual(len(first["contributions"]), CONTRIBUTIONS_PAGE_SIZE)
        second = self.contributions(user, scope="personal", cursor=first["next_cursor"])
        self.assertIsNone(second["next_cursor"])
        listed = [item["story_hash"] for item in first["contributions"] + second["contributions"]]
        self.assertEqual(len(set(listed)), CONTRIBUTIONS_PAGE_SIZE + 3)
        self.assertEqual(listed[-1], "%s:ffffff" % site.pk)

        for number in range(CONTRIBUTIONS_PAGE_SIZE + 1):
            self.signal_document(self.owner, self.team_scope, self.rosa, "%s:%06x" % (self.harbor.pk, number))
            self.signal_document(
                self.owner, SCOPE_PERSONAL, self.owner, "%s:%06x" % (self.weather.pk, number)
            )
        rosas_first = self.contributions(self.rosa, scope="team")
        self.assertEqual(rosas_first["team_total"], CONTRIBUTIONS_PAGE_SIZE + 1)
        rosas = rosas_first["next_cursor"]
        owners = self.contributions(self.owner, scope="personal")["next_cursor"]
        for who, params in (
            (self.solo["pro"][0], {"scope": "personal", "cursor": first["next_cursor"]}),
            (self.tomas, {"scope": "team", "cursor": rosas}),
            (self.owner, {"scope": "team", "cursor": owners}),
            (user, {"scope": "personal", "cursor": first["next_cursor"][:-2]}),
        ):
            with self.subTest(user=who.username, params=params):
                response = self.contributions(who, **params)
                self.assertEqual((response["code"], response["reason"]), (-1, "cursor_expired"))
        # apps/relevance/test_signals.py: the team's total comes with the first page alone, and a later page groups
        # nothing to count it.
        with self.mongo_calls() as calls:
            rosas_next = self.contributions(self.rosa, scope="team", cursor=rosas)
        self.assertEqual(len(rosas_next["contributions"]), 1)
        self.assertNotIn("team_total", rosas_next)
        self.assertNotIn(("relevance_signal", "aggregate"), calls)

        # apps/relevance/test_signals.py: a cursor given out more than an hour ago.
        stamped = baseconv.base62.encode(int(time.time()) - CONTRIBUTIONS_CURSOR_SECONDS - 60)
        with patch.object(signing.TimestampSigner, "timestamp", return_value=stamped):
            stale = self.contributions(user, scope="personal")["next_cursor"]
        response = self.contributions(user, scope="personal", cursor=stale)
        self.assertEqual((response["code"], response["reason"]), (-1, "cursor_expired"))
        for scope, reason in (("team", "no_team"), ("everyone", "invalid_scope")):
            response = self.contributions(user, scope=scope)
            self.assertEqual((response["code"], response["reason"]), (-1, reason))


class Test_RelevanceLeavingTeam(SignalsMixin, TestCase):
    def test_a_seat_that_ends_takes_its_reading_saves_and_shares_off_the_team_and_leaves_its_presses(self):
        fair, council = self.story(self.harbor, "Harbor fair"), self.story(self.city, "Council vote")
        column = self.story(self.hers, "Her column")
        team = RelevanceProfileKey(self.owner.pk, self.team_scope)
        for account in (self.owner, self.rosa):
            add_relevance_account(account.pk)
        self.read(self.rosa, (fair, 40), (column, 12))
        self.read(self.tomas, (council, 31))
        self.save(self.rosa, council)
        self.share(self.rosa, fair)
        self.pressed(self.rosa, fair, 1)
        self.collect()
        collect_signals(team)
        self.assertEqual(
            set(self.learned(*team)),
            {
                ("rosa", "Harbor fair", "read"),
                ("rosa", "Council vote", "save"),
                ("rosa", "Harbor fair", "share"),
                ("tomas", "Council vote", "read"),
            },
        )
        # apps/relevance/test_signals.py: a read of rosa's still waiting when rosa leaves.
        self.read(self.rosa, (council, 8))

        self.leave(self.rosa)

        self.assertEqual(set(self.learned(*team)), {("tomas", "Council vote", "read")})
        self.assertEqual(self.presses(fair), {(self.owner.pk, self.team_scope): (1, self.rosa.pk)})
        self.assertEqual(
            self.learned(self.rosa, SCOPE_PERSONAL), {("rosa", "Her column", "open"): (12, False)}
        )
        changes = collect_signals(team)
        self.assertEqual((changes["dropped"], changes["reads_added"]), (1, 0))
        self.assertEqual(set(self.learned(*team)), {("tomas", "Council vote", "read")})

        response = self.post(self.marta, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
        self.assertEqual(response["code"], 1)
        self.assertEqual(self.learned(*team), {})
        self.assertEqual(MRelevanceFeedback.objects(user_id=self.rosa.pk).count(), 1)

    def test_a_seat_that_ends_while_the_team_is_collected_leaves_nothing_of_its_person_once_the_collection_ends(
        self,
    ):
        fair, council = self.story(self.harbor, "Harbor fair"), self.story(self.city, "Council vote")
        scoop, notice = self.story(self.rival, "Rival scoop"), self.story(self.harbor, "Harbor notice")
        team = RelevanceProfileKey(self.owner.pk, self.team_scope)
        add_relevance_account(self.owner.pk)
        self.read(self.rosa, (fair, 40))
        self.read(self.marta, (scoop, 35))
        self.read(self.owner, (council, 31))
        self.share(self.tomas, fair)
        self.pressed(self.rosa, fair, 1)
        self.pressed(self.tomas, council, -1)
        self.collect()
        self.assertEqual(
            set(self.learned(*team)),
            {
                ("rosa", "Harbor fair", "read"),
                ("marta", "Rival scoop", "read"),
                ("owner", "Council vote", "read"),
                ("tomas", "Harbor fair", "share"),
            },
        )
        # apps/relevance/test_signals.py: what the next collection has to write, a read of rosa's and a save of
        # tomas's.
        self.read(self.rosa, (council, 8))
        self.save(self.tomas, notice)

        # apps/relevance/test_signals.py: each seat ends, with its cleanup run after its commit, once the collection
        # has chosen whose reads and saves count and just before it writes that person's: rosa's in the drain, tomas's
        # in the mirror.
        collection = type(MRelevanceSignal._get_collection())
        original_bulk_write = collection.bulk_write
        leaving = {self.rosa.pk: self.rosa, self.tomas.pk: self.tomas}

        def leave_then_write(written_collection, operations, *args, **kwargs):
            if written_collection.name == MRelevanceSignal._get_collection_name():
                for operation in operations:
                    user = leaving.pop(operation._filter.get("user_id"), None)
                    if user:
                        self.leave(user)
            return original_bulk_write(written_collection, operations, *args, **kwargs)

        with patch.object(collection, "bulk_write", leave_then_write):
            self.collect()

        self.assertEqual(leaving, {})
        self.assertEqual(
            self.learned(*team),
            {
                ("marta", "Rival scoop", "read"): (35, False),
                ("owner", "Council vote", "read"): (31, False),
            },
        )
        self.assertEqual(MRelevanceSignal.objects(user_id__in=[self.rosa.pk, self.tomas.pk]).count(), 0)
        self.assertEqual(self.presses(fair), {(self.owner.pk, self.team_scope): (1, self.rosa.pk)})
        self.assertEqual(self.presses(council), {(self.owner.pk, self.team_scope): (-1, self.tomas.pk)})


class Test_RelevanceTeamProfiles(SignalsMixin, TestCase):
    def test_a_team_keeps_its_own_relevance_when_its_owner_later_owns_another_team_with_the_same_site(self):
        fair = self.story(self.harbor, "Harbor fair")
        first = self.team
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, fair, 1)
        self.read(self.rosa, (fair, 40))

        # apps/relevance/test_signals.py: the first team passes to marta, and its former owner starts a second team
        # with harbor in it.
        Team.objects.filter(pk=first.pk).update(owner=self.marta)
        TeamMember.objects.filter(team=first, user=self.owner).update(status=TeamMember.STATUS_REMOVED)
        TeamMember.objects.filter(team=first, user=self.marta).update(role=TeamMember.ROLE_OWNER)
        Team.bump_folders_version(first.pk)
        second = self.create_team(User.objects.get(pk=self.owner.pk), "Second Desk")
        self.assertIsNone(
            add_team_site(TeamMember.objects.get(team=second, user=self.owner), None, self.harbor)
        )
        self.collect()

        self.assertEqual(self.site_votes(self.owner, self.harbor), {})
        self.assertEqual(self.river_votes(self.owner, self.harbor), {})
        self.assertEqual(self.history(self.owner, scope="team")["presses"], [])
        listed = self.contributions(self.owner, scope="team")
        self.assertEqual((listed["contributions"], listed["team_total"]), ([], 0))
        self.assertEqual(self.learned(self.owner, team_scope(second.pk)), {})

        # apps/relevance/test_signals.py: the first team's own press and reading are kept for it, as they were.
        self.assertEqual(self.presses(fair), {(self.owner.pk, team_scope(first.pk)): (1, self.rosa.pk)})
        self.assertEqual(
            self.learned(self.owner, team_scope(first.pk)), {("rosa", "Harbor fair", "read"): (40, False)}
        )
        self.assertEqual(self.pressed(self.owner, fair, -1)["scope"], "team")
        self.assertEqual(
            self.presses(fair),
            {
                (self.owner.pk, team_scope(first.pk)): (1, self.rosa.pk),
                (self.owner.pk, team_scope(second.pk)): (-1, self.owner.pk),
            },
        )


class Test_RelevanceCleanupOfReads(SignalsMixin, TestCase):
    def test_deleting_an_account_removes_the_reads_waiting_for_its_profiles(self):
        fair, column = self.story(self.harbor, "Harbor fair"), self.story(self.hers, "Her column")
        for account in (self.owner, self.rosa):
            add_relevance_account(account.pk)
        self.read(self.rosa, (fair, 40), (column, 12))
        # apps/relevance/test_signals.py: what a collection of rosa's own profile stopped half way would leave.
        self.relevance_redis.rpush(
            draining_reads_key(self.rosa.pk, SCOPE_PERSONAL), "%s|12|%s|1" % (column.story_hash, self.rosa.pk)
        )
        self.relevance_redis.set(drain_lease_key(self.rosa.pk, SCOPE_PERSONAL), "held")
        self.assertEqual(
            self.waiting_profiles(),
            {"%s:personal" % self.rosa.pk, "%s:%s" % (self.owner.pk, self.team_scope)},
        )

        Profile.objects.get(user=self.rosa).delete_user(confirm=True, fast=True)

        for key in (waiting_reads_key, draining_reads_key, drain_lease_key):
            with self.subTest(key=key.__name__):
                self.assertEqual(self.relevance_redis.exists(key(self.rosa.pk, SCOPE_PERSONAL)), 0)
        self.assertEqual(self.waiting_profiles(), {"%s:%s" % (self.owner.pk, self.team_scope)})
        changes = collect_signals(RelevanceProfileKey(self.owner.pk, self.team_scope))
        self.assertEqual((changes["dropped"], changes["reads_added"]), (1, 0))

        # apps/relevance/test_signals.py: an account that kept a team's reads on it, as an owner does, takes them along.
        former_owner = self.solo["archive"][0]
        self.relevance_redis.rpush(
            waiting_reads_key(former_owner.pk, self.team_scope), "%s|40|1|1" % fair.story_hash
        )
        self.relevance_redis.sadd(WAITING_PROFILES_KEY, "%s:%s" % (former_owner.pk, self.team_scope))
        Profile.objects.get(user=former_owner).delete_user(confirm=True, fast=True)
        self.assertEqual(self.relevance_redis.exists(waiting_reads_key(former_owner.pk, self.team_scope)), 0)
        self.assertEqual(self.waiting_profiles(), set())


# apps/relevance/test_signals.py: the team's totals, in an id block of their own.
TEAM_TOTALS_IDS = (("auth_user", 924400), ("feeds", 992004400), ("team_team", 924400))


class Test_RelevanceTeamTotals(SignalsMixin, TestCase):
    first_ids = TEAM_TOTALS_IDS

    def test_the_team_totals_count_stories_read_saves_and_shares_and_the_presses_each_person_sees(self):
        fair, council = self.story(self.harbor, "Harbor fair", 1), self.story(self.city, "Council vote", 2)
        scoop, gala = self.story(self.rival, "Rival scoop", 3), self.story(self.harbor, "Harbor gala", 4)
        team = (self.owner, self.team_scope)
        for user, story, kind in (
            (self.rosa, fair, "read"),
            (self.tomas, fair, "read"),
            (self.tomas, council, "open"),
            (self.rosa, fair, "save"),
            (self.tomas, fair, "save"),
            (self.marta, scoop, "share"),
            (self.rosa, gala, "read"),
        ):
            self.signal_document(*team, user, story.story_hash, kind)
        MRelevanceSignal.objects(user_id=self.rosa.pk, story_hash=gala.story_hash).update(set__excluded=True)
        self.press_document(*team, self.rosa, gala.story_hash)
        self.press_document(*team, self.marta, scoop.story_hash, value=-1)
        column = self.story(self.hers, "Her column")
        self.signal_document(self.rosa, SCOPE_PERSONAL, self.rosa, column.story_hash)

        def totals(answer):
            return answer["team_total"], answer["team_totals"]

        counted = {"read": 2, "saves_and_shares": 2}
        for user, presses in ((self.rosa, 1), (self.tomas, 1), (self.marta, 2), (self.owner, 2)):
            with self.subTest(user=user.username):
                first = self.contributions(user, scope="team")
                self.assertEqual(totals(first), (3, dict(counted, presses=presses)))
        with self.mongo_calls() as calls:
            self.contributions(self.rosa, scope="team")
        self.assertEqual(
            sorted(call for call in calls if call[1] == "aggregate"),
            [("relevance_feedback", "aggregate"), ("relevance_signal", "aggregate")],
        )

        # apps/relevance/test_signals.py: each removal and its undo answers the totals after it, and a story another
        # teammate also taught stays counted.
        for user, story, kind, restore, expected in (
            (self.rosa, fair, "read", False, (3, {"read": 2, "saves_and_shares": 2})),
            (self.rosa, fair, "save", False, (3, {"read": 2, "saves_and_shares": 2})),
            (self.tomas, fair, "save", False, (3, {"read": 2, "saves_and_shares": 1})),
            (self.tomas, fair, "read", False, (2, {"read": 1, "saves_and_shares": 1})),
            (self.tomas, fair, "read", True, (3, {"read": 2, "saves_and_shares": 1})),
        ):
            with self.subTest(user=user.username, kind=kind, restore=restore):
                answer = self.remove(user, story, kind, "team", restore=restore)
                self.assertEqual(answer["code"], 1, answer)
                self.assertEqual(totals(answer), (expected[0], dict(expected[1], presses=1)))
        self.assertEqual(totals(self.contributions(self.rosa, scope="team")), totals(answer))
        mine = self.remove(self.rosa, column, "read", "personal")
        self.assertEqual(mine["code"], 1, mine)
        self.assertFalse({"team_total", "team_totals"} & set(mine))
