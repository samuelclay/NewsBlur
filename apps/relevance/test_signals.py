"""What relevance learns from reading, saving and sharing (apps/relevance/signals.py), each person's list of what they
taught it and removing from it (apps/relevance/contributions.py, apps/relevance/views.py), what leaving a team takes
off the team's relevance, and what marking stories read costs for each kind of account."""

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

from apps.profile.models import Profile
from apps.relevance import signals
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.contributions import (
    CONTRIBUTIONS_CURSOR_SECONDS,
    CONTRIBUTIONS_PAGE_SIZE,
)
from apps.relevance.models import (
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
from apps.relevance.signals import collect_signals, drain_reads
from apps.relevance.test_feedback import FeedbackMixin
from apps.rss_feeds.models import MStarredStory, MStory
from apps.social.models import MSharedStory
from apps.team.models import Team, TeamFolder, TeamFolderMember, TeamMember
from apps.team.sites import add_team_site
from apps.team.test_folder_callers import FIRST_USER_ID


class SignalsMixin(FeedbackMixin):
    """apps/relevance/test_signals.py: RelevanceMixin's team and accounts (apps/relevance/test_access.py), reading
    with reading times as the clients send them, and the hourly collection run in place."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_read_times)
        self.addCleanup(lambda: MSharedStory.objects(user_id__gte=FIRST_USER_ID).delete())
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

    def waiting_profiles(self):
        return {
            member
            for member in self.relevance_redis.smembers(WAITING_PROFILES_KEY)
            if member.split(":")[0].isdigit() and int(member.split(":")[0]) >= FIRST_USER_ID
        }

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
        self.assertEqual(len(commands), 5)
        self.assertEqual(
            pipelines,
            [
                [
                    "LPUSH RLVe:%s:personal" % user.pk,
                    "LTRIM RLVe:%s:personal" % user.pk,
                    "EXPIRE RLVe:%s:personal" % user.pk,
                    "SADD RLVw",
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
            {"code", "scope", "contributions", "feeds", "next_cursor", "team_total"},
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
        rosas = self.contributions(self.rosa, scope="team")["next_cursor"]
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
        self.assertEqual(len(self.contributions(self.rosa, scope="team", cursor=rosas)["contributions"]), 1)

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
