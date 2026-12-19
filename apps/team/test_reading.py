"""Reading team sites through the team owner's account (apps/team/accounts.py): a teammate opens a team site, a team
folder or All Site Stories and gets the team's stories with the team's read state, scored with the team's training,
and nothing of the owner's outside the team folders they can see. An account on no team reads exactly as it did."""

import datetime
import json as stdlib_json
import os
import re
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache.backends.locmem import LocMemCache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierPrompt, MClassifierTitle
from apps.clustering.models import CLUSTER_TIER_RELATED, cluster_mode_prefixes
from apps.profile.models import Profile
from apps.reader.models import MFolderAutoMarkRead, RUserUnreadStory, UserSubscription
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_folder_callers import (
    CITY_HALL,
    FIRST_FEED_ID,
    FIRST_USER_ID,
    TeamFolderCallersMixin,
)
from utils.ip_rate_tracker import IPRateTracker

# apps/team/test_reading.py: what the river, a single site and the apps' offline sync ran, command by command, for an
# account on no team (Test_ReadingCostOnNoTeam). The Premium Archive and Pro recordings were written on the commit
# before team sites were read through the owner's account, and written again when relevance added its one lookup to
# their story lists; the free and Premium ones on the commit before relevance. Written by running that test with
# RECORD_READING_COMMANDS=1.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_reading_commands.json")

QUOTED_DATE = re.compile(r"'\d{4}-\d{2}-\d{2}[ T][0-9:.]+(?:[+-]\d{2}:?\d{2})?'")
SAVEPOINT = re.compile(r'"s\d+_x\d+"')
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])")
SESSION_KEY = re.compile(r"^[a-z0-9]{32}$")
# apps/team/test_reading.py: the week a site's weekly read count is kept under (RUserStory.aggregate_mark_read).
WEEK = re.compile(r"\d{4}-\d{2}")
# apps/team/test_reading.py: the day reading times are counted under (apps/statistics/rtrending.py add_read_time).
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# apps/team/test_reading.py: keys whose next part is the day they count, written without dashes, so a recording made
# on one day compares equal on any other.
COMPACT_DAY = re.compile(r"\d{8}")
DAY_STAMPED_KEYS = ("emails_sent",)
IN_LIST = re.compile(r"IN \(([^()]*)\)")
# apps/team/test_reading.py: from here on a number in a command is a time, a score or an expiry date. The tests' unread
# window is DAYS_OF_UNREAD, 9999 days, so its cutoff is a time in 1999.
FIRST_TIME = 10**8


class ReadingMixin(TeamFolderCallersMixin):
    """apps/team/test_reading.py: Harbor Dispatch as TeamFolderCallersMixin makes it: City Hall (city) and harbor held
    on the owner's account, and the owner's own Desk (weather). rosa and tomas follow nothing of their own."""

    def setUp(self):
        super().setUp()
        self.addCleanup(lambda: MStarredStory.objects(story_feed_id__gte=FIRST_FEED_ID).delete())
        # apps/team/test_reading.py: the dev server and every test run on this machine count story requests per
        # address in one Redis (utils/ip_rate_tracker.py), and these tests make many, so theirs go uncounted and
        # neither they nor the tests after them meet a limit the others ran up.
        self.patch(IPRateTracker, "track_request")
        self.patch(IPRateTracker, "is_rate_limited", return_value=False)

    def titles(self, stories):
        return [story["story_title"] for story in stories]

    def read_states(self, stories):
        return {story["story_title"]: story["read_status"] for story in stories}

    def scores(self, stories):
        return {story["story_title"]: story["score"] for story in stories}

    def mark_read(self, user, *stories):
        """Stories read the way every client reads them, on the reader's own account."""
        marked = self.reader_post(
            user, "mark_story_hashes_as_read", story_hash=[s.story_hash for s in stories]
        )
        self.assertEqual(marked["code"], 1)

    def river(self, user, *feeds, **params):
        return self.reader_get(user, "river_stories", feeds=[feed.pk for feed in feeds], **params)

    def every_page(self, user, path, **params):
        """The stories of every page of a story list, page after page until one comes back empty."""
        stories = []
        for page in range(1, 20):
            page_stories = self.reader_get(user, path, page=page, **params)["stories"]
            if not page_stories:
                return stories
            stories.extend(page_stories)
        self.fail("%s never ran out of stories" % path)

    def save(self, user, story):
        """A story saved on the person's own account, as saving is for now."""
        MStarredStory.objects.create(
            user_id=user.pk,
            story_feed_id=story.story_feed_id,
            story_hash=story.story_hash,
            story_guid=story.story_guid,
            story_title=story.story_title,
            story_date=story.story_date,
            starred_date=datetime.datetime.now(),
        )

    def delete_read_times(self):
        """Take what reading times sent to mark_story_hashes_as_read counted for these tests' sites (apps/statistics/
        rtrending.py RTrendingStory.add_read_time) off the trending statistics the dev server shares: the sites' and
        stories' places in each day's sets, each person's time on them, and their part of the day's totals."""
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        feed_ids = {
            str(feed_id)
            for feed_id in Feed.objects.filter(pk__gte=FIRST_FEED_ID).values_list("pk", flat=True)
        }

        def tested(member):
            return member.split("|")[0].split(":")[0] in feed_ids

        today = datetime.date.today()
        for day in {(today - datetime.timedelta(days=days)).strftime("%Y-%m-%d") for days in (0, 1)}:
            for feed_id, seconds in statistics.zrange("fRT:%s" % day, 0, -1, withscores=True):
                if tested(feed_id):
                    statistics.decrby("fRT:total:%s" % day, int(seconds))
            for feed_id, reads in statistics.zrange("fRTc:%s" % day, 0, -1, withscores=True):
                if tested(feed_id):
                    statistics.decrby("fRTc:total:%s" % day, int(reads))
                    statistics.decrby("sRTc:total:%s" % day, int(reads))
            keys = ["%s:%s" % (prefix, day) for prefix in ("fRT", "fRTc", "sRTi", "sRTc")] + [
                "%s:%s:%s" % (RTrendingStory.USER_DURATION_PREFIX, day, shard)
                for shard in range(RTrendingStory.USER_EVENT_SHARDS)
            ]
            for key in keys:
                members = [member for member in statistics.zrange(key, 0, -1) if tested(member)]
                if members:
                    statistics.zrem(key, *members)

    def ids(self):
        """{id: name} of the accounts and sites these tests made, for writing commands without their ids."""
        names = {
            user_id: "user:%s" % username
            for user_id, username in User.objects.filter(pk__gte=FIRST_USER_ID).values_list("pk", "username")
        }
        names.update(
            (feed_id, "feed:%s" % title)
            for feed_id, title in Feed.objects.filter(pk__gte=FIRST_FEED_ID).values_list("pk", "feed_title")
        )
        return names

    def record(self, user, path, data, method="get"):
        """(SQL queries, Redis commands) of one request as user, each written without the ids and times that change
        from run to run, so two runs of the same code write the same lists."""
        client = self.client_for(User.objects.get(pk=user.pk))
        names = self.ids()
        commands = []

        def recording(original):
            def call(connection_self, *args, **options):
                db = connection_self.connection_pool.connection_kwargs.get("db")
                command = ["db%s" % db] + [self.redis_arg(arg, names) for arg in args]
                # apps/team/test_reading.py: what every request writes about itself is left out: the request
                # profiler's time per database (apps/profile/middleware.py _save_times), written only when the time
                # it measured rounds above zero, and the per address request counts, which setUp leaves uncounted.
                if not (len(command) > 2 and command[2].startswith(("DB:", "ipr:"))):
                    commands.append(command)
                return original(connection_self, *args, **options)

            return call

        with patch.object(
            redis.Redis, "execute_command", recording(redis.Redis.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute_command", recording(redis.client.Pipeline.execute_command)
        ), CaptureQueriesContext(
            connection
        ) as queries:
            response = getattr(client, method)(path, data)
        self.assertEqual(response.status_code, 200)
        self.recorded_response = response
        return [self.sql(query["sql"], names) for query in queries.captured_queries], commands

    def sql(self, sql, names):
        sql = SAVEPOINT.sub('"<savepoint>"', QUOTED_DATE.sub("'<date>'", sql))
        return NUMBER.sub(lambda number: self.number(number.group(), names), sql)

    def number(self, text, names):
        if "." not in text and int(text) in names:
            return names[int(text)]
        return "<n>"

    def redis_arg(self, arg, names):
        if isinstance(arg, bytes):
            arg = arg.decode("utf-8", "replace")
        if isinstance(arg, (int, float)) and not isinstance(arg, bool):
            if isinstance(arg, int) and arg in names:
                return names[arg]
            return "<time>" if isinstance(arg, float) or abs(arg) >= FIRST_TIME else str(arg)
        if "|" in str(arg):
            # apps/team/test_reading.py: a member joining a story and an account, "<story hash>|<user id>".
            return "|".join(self.redis_arg(part, names) for part in str(arg).split("|"))
        parts = []
        for part in str(arg).split(":"):
            if part.lstrip("-").isdigit() and int(part) in names:
                part = names[int(part)]
            elif part.lstrip("-").isdigit() and abs(int(part)) >= FIRST_TIME:
                part = "<time>"
            elif re.fullmatch(r"-?\d+\.\d+", part):
                part = "<time>"
            elif WEEK.fullmatch(part):
                part = "<week>"
            elif DAY.fullmatch(part):
                part = "<day>"
            elif parts and parts[-1] in DAY_STAMPED_KEYS and COMPACT_DAY.fullmatch(part):
                # apps/team/test_reading.py: a key named for the day it counts, as emails_sent:<YYYYMMDD> is.
                part = "<day>"
            elif SESSION_KEY.match(part):
                part = "<session>"
            parts.append(part)
        return ":".join(parts)


class Test_ReadingCostOnNoTeam(ReadingMixin, TestCase):
    """The river, a single site and the apps' offline sync run for every account many times a minute, and almost
    none is on a team. A free or Premium account runs exactly the SQL queries and Redis commands it ran before
    relevance, and a Premium Archive account exactly those it ran before team sites were read through the owner's
    account and the one lookup relevance adds to a story list (apps/relevance/feedback.py attach_relevance_votes),
    with the same keys; a Pro account on no team the same as Premium Archive with at most its one seat lookup on top.
    The account files two sites in its own folders, trains one site and one folder, sets the folder's auto mark read,
    has read a story, kept an old one unread and saved one.

    The SQL queries are compared in order. The order of the account's sites comes from a query with no order, which
    Postgres can answer in either order from one run to the next, so the ids inside an IN list are compared as a set
    and the Redis commands, many of them one per site, as a list in any order."""

    def unordered_in_lists(self, sql):
        return [
            IN_LIST.sub(lambda ids: "IN (%s)" % ", ".join(sorted(ids.group(1).split(", "))), query)
            for query in sql
        ]

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for plan in ("archive", "pro", "free", "premium"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            UserSubscription.objects.filter(user=user).update(
                unread_count_neutral=2, is_trained=False, needs_unread_recalc=False
            )
            UserSubscription.objects.filter(user=user, feed=near).update(is_trained=True)
            MClassifierTitle.objects.create(
                user_id=user.pk, feed_id=near.pk, social_user_id=0, title="ferry", score=1
            )
            self.train_folder(user, "Desk", "storm", score=-1)
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Desk", 20)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
            stories = [
                self.story(near, "Ferry delays", days_ago=1),
                self.story(near, "Harbor fair", days_ago=2),
                self.story(near, "Tide tables", days_ago=4),
                self.story(far, "Storm watch", days_ago=1.5),
                self.story(far, "Pier repairs", days_ago=3.5),
            ]
            self.r.sadd("RS:%s" % user.pk, stories[1].story_hash)
            self.r.sadd("RS:%s:%s" % (user.pk, near.pk), stories[1].story_hash)
            RUserUnreadStory.mark_unread(user.pk, stories[2].story_hash, stories[2].story_date)
            self.save(user, stories[0])
            self.accounts[plan] = (user, near, far)

    def requests(self, user, near, far):
        sites = [near.pk, far.pk]
        # apps/team/test_reading.py: a filter from the start of the day two days back where the account is, so at any
        # time of day it starts between its stories of two days ago and of three and a half.
        account_now = datetime.datetime.now(Profile.objects.get(user=user).timezone)
        two_days_ago = (account_now - datetime.timedelta(days=2)).strftime("%Y-%m-%d")
        return (
            ("river unread", "/reader/river_stories", {"feeds": sites, "limit": 2}),
            ("river unread page 2", "/reader/river_stories", {"feeds": sites, "limit": 2, "page": 2}),
            ("river all", "/reader/river_stories", {"feeds": sites, "limit": 2, "read_filter": "all"}),
            (
                "river unread since",
                "/reader/river_stories",
                {"feeds": sites, "date_filter_start": two_days_ago},
            ),
            ("river saved", "/reader/river_stories", {"feeds": sites, "read_filter": "starred"}),
            ("site unread", "/reader/feed/%s" % near.pk, {"read_filter": "unread", "limit": 1}),
            (
                "site unread page 2",
                "/reader/feed/%s" % near.pk,
                {"read_filter": "unread", "limit": 1, "page": 2},
            ),
            ("site all", "/reader/feed/%s" % far.pk, {"read_filter": "all"}),
            ("offline sync", "/reader/unread_story_hashes", {"feed_id": sites, "include_timestamps": "true"}),
        )

    def recordings(self, plan):
        user, near, far = self.accounts[plan]
        return {name: self.record(user, path, data) for name, path, data in self.requests(user, near, far)}

    def test_an_account_on_no_team_reads_with_the_commands_it_ran_before_team_sites(self):
        recorded = {plan: self.recordings(plan) for plan in self.accounts}
        if os.environ.get("RECORD_READING_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in ("free", "premium", "archive"):
            for name, (sql, commands) in recorded[plan].items():
                with self.subTest(account=plan, request=name):
                    self.assertEqual(
                        self.unordered_in_lists(sql), self.unordered_in_lists(before[plan][name][0])
                    )
                    self.assertEqual(sorted(commands), sorted(before[plan][name][1]))
        for name, (sql, commands) in recorded["pro"].items():
            with self.subTest(account="pro", request=name):
                seats = [query for query in sql if SEAT_QUERY in query]
                self.assertLessEqual(len(seats), 1)
                self.assertEqual(
                    self.unordered_in_lists([query for query in sql if SEAT_QUERY not in query]),
                    self.unordered_in_lists(
                        [query for query in before["pro"][name][0] if SEAT_QUERY not in query]
                    ),
                )
                self.assertEqual(sorted(commands), sorted(before["pro"][name][1]))

    def test_an_account_without_relevance_asking_for_it_reads_newest_first_with_the_same_commands(self):
        """order=relevance from a free or Premium account is served Newest first (apps/relevance/order.py), with
        exactly the SQL queries and Redis commands of the recording made without it, and says so."""
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)
        for plan in ("free", "premium"):
            user, near, far = self.accounts[plan]
            for name, path, data in self.requests(user, near, far):
                if path == "/reader/unread_story_hashes":
                    continue
                with self.subTest(account=plan, request=name):
                    sql, commands = self.record(user, path, dict(data, order="relevance"))
                    self.assertEqual(
                        self.unordered_in_lists(sql), self.unordered_in_lists(before[plan][name][0])
                    )
                    self.assertEqual(sorted(commands), sorted(before[plan][name][1]))
                    answer = stdlib_json.loads(self.recorded_response.content)
                    self.assertEqual(answer["order"], "newest")


class Test_ReadingTeamSites(ReadingMixin, TestCase):
    def test_a_teammate_opens_a_team_site_only_the_owner_follows_and_reads_it_as_the_team_has(self):
        Feed.objects.filter(pk=self.harbor.pk).update(num_subscribers=1)
        self.story(self.harbor, "Storm", days_ago=1)
        dredging = self.story(self.harbor, "Dredging", days_ago=2)
        self.story(self.harbor, "Tide", days_ago=3)
        self.mark_read(self.owner, dredging)

        for user in (self.owner, self.rosa):
            with self.subTest(user=user.username):
                every = self.reader_get(user, "feed/%s" % self.harbor.pk, read_filter="all")
                self.assertEqual(self.read_states(every["stories"]), {"Storm": 0, "Dredging": 1, "Tide": 0})
                unread = self.reader_get(user, "feed/%s" % self.harbor.pk, read_filter="unread")
                self.assertEqual(self.titles(unread["stories"]), ["Storm", "Tide"])

    def test_the_river_over_a_teammates_own_and_team_sites_returns_every_story_once_in_order(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        UserSubscription.objects.filter(user=self.rosa).update(unread_count_neutral=1)
        stories = {
            title: self.story(feed, title, days_ago=days_ago)
            for feed, title, days_ago in (
                (self.harbor, "Harbor fair", 0.5),
                (self.city, "Council vote", 1),
                (own, "Own column", 1.5),
                (self.harbor, "Harbor dredging", 2.5),
                (self.city, "Budget hearing", 3),
                (own, "Own letter", 3.5),
            )
        }
        self.mark_read(self.owner, stories["Council vote"])
        self.mark_read(self.rosa, stories["Own letter"])
        feeds = [own.pk, self.harbor.pk, self.city.pk]

        unread = self.every_page(self.rosa, "river_stories", feeds=feeds, limit=2)
        self.assertEqual(
            self.titles(unread), ["Harbor fair", "Own column", "Harbor dredging", "Budget hearing"]
        )
        every = self.every_page(self.rosa, "river_stories", feeds=feeds, limit=2, read_filter="all")
        self.assertEqual(self.titles(every), list(stories))
        self.assertEqual(
            {title: state for title, state in self.read_states(every).items() if state},
            {"Council vote": 1, "Own letter": 1},
        )

        found = Feed.format_stories(MStory.objects(story_feed_id__in=[self.harbor.pk, self.city.pk]))
        with patch.object(Feed, "find_feed_stories", return_value=found) as search:
            searched = self.reader_get(self.rosa, "river_stories", feeds=feeds, query="council")
        self.assertEqual(set(search.call_args.args[0]), set(feeds))
        self.assertEqual(
            {
                title: self.read_states(searched["stories"])[title]
                for title in ("Council vote", "Harbor fair")
            },
            {"Council vote": 1, "Harbor fair": 0},
        )

        self.reader_get(self.rosa, "river_stories", feeds=feeds, dashboard="true")
        completed = self.reader_post(self.rosa, "complete_river", feeds=feeds)
        self.assertRegex(completed["message"], r"^Truncated [1-9]\d* stories from 3$")

    def test_a_story_gone_from_a_team_site_leaves_the_teams_unread_stories_once_a_teammate_meets_it(self):
        self.story(self.harbor, "Harbor fair")
        gone = self.story(self.harbor, "Harbor notice", days_ago=2)
        MStory.objects(story_hash=gone.story_hash).delete()
        team_unread = "zU:%s:%s" % (self.owner.pk, self.harbor.pk)
        # apps/team/test_reading.py: a settled count, so the river builds the team's unread cache once, before it
        # meets the missing story, and only pruning takes the story out of it.
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)

        self.assertEqual(self.titles(self.river(self.rosa, self.harbor)["stories"]), ["Harbor fair"])

        self.assertIsNone(self.r.zscore("zF:%s" % self.harbor.pk, gone.story_hash))
        self.assertTrue(self.r.exists(team_unread))
        self.assertIsNone(self.r.zscore(team_unread, gone.story_hash))

    def test_the_apps_offline_sync_holds_the_team_sites_a_teammate_sees_with_the_teams_read_state(self):
        rival = self.site("rival")
        self.team_folder("Competitors", audience=[self.marta], feeds=[rival])
        UserSubscription.objects.filter(user=self.owner).update(unread_count_neutral=1)
        fair, dredging = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor dredging", 2)
        vote = self.story(self.city, "Council vote")
        scoop = self.story(rival, "Rival scoop")
        self.mark_read(self.owner, dredging)

        def offline(user, **params):
            hashes = self.reader_get(user, "unread_story_hashes", **params)["unread_feed_story_hashes"]
            return {int(feed_id): feed_hashes for feed_id, feed_hashes in hashes.items() if feed_hashes}

        team_sites = {self.harbor.pk: [fair.story_hash], self.city.pk: [vote.story_hash]}
        self.assertEqual(offline(self.rosa), team_sites)
        self.assertEqual(
            offline(self.rosa, feed_id=[self.harbor.pk, rival.pk]), {self.harbor.pk: [fair.story_hash]}
        )
        self.assertEqual(offline(self.marta), {**team_sites, rival.pk: [scoop.story_hash]})

    def test_two_teammates_paging_one_team_site_each_get_every_story_once(self):
        stories = [self.story(self.harbor, "Story %s" % number, days_ago=number) for number in range(1, 7)]
        site = "feed/%s" % self.harbor.pk

        def page(user, number):
            return self.titles(
                self.reader_get(user, site, read_filter="unread", limit=2, page=number)["stories"]
            )

        self.assertEqual(page(self.rosa, 1), ["Story 1", "Story 2"])
        # apps/team/test_reading.py: the team reads the first two while rosa is on her first page.
        self.mark_read(self.owner, *stories[:2])
        self.assertEqual(page(self.tomas, 1), ["Story 3", "Story 4"])
        self.assertEqual(page(self.rosa, 2), ["Story 3", "Story 4"])
        self.assertEqual(page(self.tomas, 2), ["Story 5", "Story 6"])
        self.assertEqual(page(self.rosa, 3), ["Story 5", "Story 6"])

    def test_a_teammates_shorter_unread_window_or_date_filter_leaves_the_teams_unread_stories_whole(self):
        Profile.objects.filter(user=self.owner).update(days_of_unread=30)
        Profile.objects.filter(user=self.rosa).update(days_of_unread=2)
        for title, days_ago in (("Fresh", 1), ("Older", 5), ("Oldest", 10)):
            self.story(self.harbor, title, days_ago=days_ago)
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)
        whole = ["Fresh", "Older", "Oldest"]
        # apps/team/test_reading.py: a filter from the start of yesterday where rosa is, inside her own unread window,
        # so her river stays on unread stories (apps/reader/views.py adjust_read_filter_for_date_range).
        rosa_now = datetime.datetime.now(Profile.objects.get(user=self.rosa).timezone)
        yesterday = (rosa_now - datetime.timedelta(days=1)).strftime("%Y-%m-%d")

        self.assertEqual(self.titles(self.river(self.rosa, self.harbor)["stories"]), whole)
        offline = self.reader_get(self.rosa, "unread_story_hashes", feed_id=[self.harbor.pk])
        self.assertEqual(len(offline["unread_feed_story_hashes"][str(self.harbor.pk)]), 3)
        since = self.river(self.rosa, self.harbor, date_filter_start=yesterday)
        self.assertEqual(self.titles(since["stories"]), ["Fresh"])

        for user in (self.owner, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.titles(self.river(user, self.harbor)["stories"]), whole)

    def test_the_owners_date_filter_on_a_team_site_leaves_the_teams_unread_stories_whole(self):
        Profile.objects.filter(user=self.owner).update(days_of_unread=7)
        for title, days_ago in (("Fresh", 1), ("Recent", 2), ("Older", 5)):
            self.story(self.harbor, title, days_ago=days_ago)
        # apps/team/test_reading.py: a story older than the team's unread window, kept unread by hand.
        notice = self.story(self.harbor, "Old notice", days_ago=10)
        RUserUnreadStory.mark_unread(self.owner.pk, notice.story_hash, notice.story_date)
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)
        owner_now = datetime.datetime.now(Profile.objects.get(user=self.owner).timezone)
        since = (owner_now - datetime.timedelta(days=3)).strftime("%Y-%m-%d")

        dated = self.river(self.owner, self.harbor, date_filter_start=since)
        self.assertEqual(self.titles(dated["stories"]), ["Fresh", "Recent"])
        self.assertEqual(
            self.titles(self.river(self.rosa, self.harbor)["stories"]),
            ["Fresh", "Recent", "Older", "Old notice"],
        )
        pages = [
            self.titles(
                self.reader_get(
                    self.owner,
                    "feed/%s" % self.harbor.pk,
                    read_filter="unread",
                    limit=1,
                    page=page,
                    date_filter_start=since,
                )["stories"]
            )
            for page in (1, 2, 3)
        ]
        self.assertEqual(pages, [["Fresh"], ["Recent"], []])


class Test_ReadingTeamTraining(ReadingMixin, TestCase):
    """The training that scores a team site's stories in every list is the training its count is scored with: the
    owner's on the site and on the team folders that hold it. The reader's own training, anybody's global training
    and the owner's own folders' never score it."""

    def setUp(self):
        super().setUp()
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        self.competitors = self.team_folder("Competitors", audience=[self.marta], feeds=[self.harbor])
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(is_trained=True)
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, social_user_id=0, title="ferry", score=1
        )
        self.train_folder(self.owner, CITY_HALL, "budget")
        self.train_folder(self.owner, "Harbor Dispatch - Competitors", "dredging")
        self.train_folder(self.owner, "Desk", "tide", score=-1)
        for user, title, score in ((self.owner, "storm", -1), (self.rosa, "schedule", -2)):
            MClassifierTitle.objects.create(
                user_id=user.pk, feed_id=0, social_user_id=0, title=title, score=score, scope="global"
            )
            Profile.objects.filter(user=user).update(has_scoped_classifiers=True)
        for feed, title in (
            (self.harbor, "Ferry schedule"),
            (self.harbor, "Storm surge"),
            (self.harbor, "Tide tables"),
            (self.harbor, "Dredging update"),
            (self.city, "Budget vote"),
            (self.weather, "Storm watch"),
        ):
            self.story(feed, title, days_ago=len(title) / 10)
        UserSubscription.objects.filter(user=self.owner).update(unread_count_neutral=1)

    TEAM_SCORES = {
        "Ferry schedule": 1,
        "Storm surge": 0,
        "Tide tables": 0,
        "Dredging update": 1,
        "Budget vote": 1,
    }

    def test_a_team_story_is_scored_with_the_teams_training_in_every_list_as_in_its_count(self):
        harbor = self.recount(self.owner, self.harbor)
        self.assertEqual(
            (harbor.unread_count_positive, harbor.unread_count_neutral, harbor.unread_count_negative),
            (2, 2, 0),
        )
        self.assertEqual(self.recount(self.owner, self.city).unread_count_positive, 1)

        for user in (self.owner, self.rosa):
            with self.subTest(user=user.username):
                site = self.reader_get(
                    user, "feed/%s" % self.harbor.pk, read_filter="all", include_hidden="true"
                )
                river = self.river(user, self.harbor, self.city, read_filter="all", include_hidden="true")
                harbor_scores = {
                    title: score for title, score in self.TEAM_SCORES.items() if title != "Budget vote"
                }
                self.assertEqual(self.scores(site["stories"]), harbor_scores)
                self.assertEqual(self.scores(river["stories"]), self.TEAM_SCORES)
        # apps/team/test_reading.py: the owner's global training still scores the owner's own sites.
        owners = self.river(self.owner, self.weather, read_filter="all", include_hidden="true")
        self.assertEqual(self.scores(owners["stories"]), {"Storm watch": -1})

    def test_the_training_a_teammate_is_sent_names_no_folder_they_cannot_see(self):
        prompts = {}
        for feed_id, folder_id, prompt in (
            (self.harbor.pk, "", "site prompt"),
            (0, "", "global prompt"),
            (0, "Harbor Dispatch - Competitors", "rival prompt"),
        ):
            prompts[prompt] = MClassifierPrompt.objects.create(
                user_id=self.owner.pk,
                feed_id=feed_id,
                folder_id=folder_id,
                prompt=prompt,
                classifier_type="focus",
            )
        # apps/team/test_reading.py: the AI found the hidden folder's prompt in one harbor story, as the fetcher caches
        # it for the owner's account, which pays for the team's prompts.
        Profile.objects.filter(user=self.owner).update(is_usage_billing=True)
        surge = MStory.objects.get(story_feed_id=self.harbor.pk, story_title="Storm surge")
        MClassifierPrompt.set_cached_scores(
            self.owner.pk, str(prompts["rival prompt"].pk), self.harbor.pk, {surge.story_hash: 1}
        )
        rosa = self.reader_get(self.rosa, "feed/%s" % self.harbor.pk, read_filter="all")
        owner = self.reader_get(self.owner, "feed/%s" % self.harbor.pk, read_filter="all")
        river = self.river(self.rosa, self.harbor, self.city, read_filter="all")
        owners_river = self.river(self.owner, self.harbor, self.city, read_filter="all")

        self.assertEqual(
            (rosa["classifiers"]["titles"], rosa["classifiers"]["prompts"]),
            ({"ferry": 1}, {"site prompt": 1}),
        )
        self.assertEqual(
            (owner["classifiers"]["titles"], owner["classifiers"]["prompts"]),
            ({"ferry": 1, "dredging": 1}, {"site prompt": 1, "rival prompt": 1}),
        )
        self.assertEqual(river["classifiers"][str(self.harbor.pk)]["titles"], {"ferry": 1})
        self.assertEqual(river["classifiers"][str(self.city.pk)]["titles"], {"budget": 1})
        self.assertEqual(
            river["classifiers"][str(self.city.pk)]["titles_scope"]["budget"]["folder_name"], CITY_HALL
        )

        def surge_of(stories):
            story = next(story for story in stories if story["story_title"] == "Storm surge")
            return story["score"], [match["prompt"] for match in story["prompt_classifiers"]]

        # apps/team/test_reading.py: the hidden folder's prompt scores the story for everyone, as it scores the site's
        # count, and only the owner, who sees the folder, is told which prompt it was.
        for view, response in (("site", rosa), ("river", river)):
            with self.subTest(user="rosa", view=view):
                self.assertEqual(surge_of(response["stories"]), (1, []))
        for view, response in (("site", owner), ("river", owners_river)):
            with self.subTest(user="owner", view=view):
                self.assertEqual(surge_of(response["stories"]), (1, ["rival prompt"]))


class Test_ReadingTeamClusters(ReadingMixin, TestCase):
    """A story in a cluster with one on the page and not itself on the page is scored with the training of its own
    site, as the page's stories are: the team's for a team site, the reader's own for any other. The owner's global
    training sinks "levy" and the team's City Hall training lifts it."""

    def setUp(self):
        super().setUp()
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=0, social_user_id=0, title="levy", score=-2, scope="global"
        )
        self.train_folder(self.owner, CITY_HALL, "levy")

    def cluster(self, *stories):
        """The stories clustered as apps/clustering/models.py store_clusters_to_redis clusters them."""
        story_key, members_key = cluster_mode_prefixes(CLUSTER_TIER_RELATED)
        cluster_id = stories[0].story_hash
        members_key = "%s:%s" % (members_key, cluster_id)
        for story in stories:
            self.r.set("%s:%s" % (story_key, story.story_hash), cluster_id, ex=600)
            self.r.zadd(members_key, {story.story_hash: 1})
            self.addCleanup(self.r.delete, "%s:%s" % (story_key, story.story_hash))
        self.addCleanup(self.r.delete, members_key)

    def member_scores(self, stories, title):
        story = next(story for story in stories if story["story_title"] == title)
        return {member["story_title"]: member["score"] for member in story["cluster_stories"]}

    def test_a_cluster_member_off_the_page_is_scored_with_the_training_of_its_own_site(self):
        vote, levy = self.story(self.weather, "Council vote"), self.story(self.city, "Council levy vote")
        self.story(self.harbor, "Pier news")
        self.cluster(vote, levy)
        self.cluster(self.story(self.harbor, "Ferry times", 2), self.story(self.weather, "Ferry levy", 2))
        self.cluster(self.story(self.weather, "Rain report", 3), self.story(self.city, "Rain levy", 3))

        # apps/team/test_reading.py: the owner's own site and a team site, with the city story off the page.
        mixed = self.river(self.owner, self.weather, self.harbor, read_filter="all")
        self.assertEqual(self.member_scores(mixed["stories"], "Council vote"), {"Council levy vote": 1})
        # apps/team/test_reading.py: team sites alone, with the owner's own weather story off the page.
        team = self.river(self.owner, self.harbor, read_filter="all")
        self.assertEqual(self.member_scores(team["stories"], "Ferry times"), {"Ferry levy": -2})
        # apps/team/test_reading.py: the owner's own site alone, with a team site's story off the page.
        own = self.river(self.owner, self.weather, read_filter="all")
        self.assertEqual(self.member_scores(own["stories"], "Rain report"), {"Rain levy": 1})

        # apps/team/test_reading.py: a team site's own view, with the owner's own weather story off the page, and the
        # owner's own site's view, with a team site's story off the page.
        team_site = self.reader_get(self.owner, "feed/%s" % self.harbor.pk, read_filter="all")
        self.assertEqual(self.member_scores(team_site["stories"], "Ferry times"), {"Ferry levy": -2})
        own_site = self.reader_get(self.owner, "feed/%s" % self.weather.pk, read_filter="all")
        self.assertEqual(self.member_scores(own_site["stories"], "Rain report"), {"Rain levy": 1})


class Test_ReadingTeamAccess(ReadingMixin, TestCase):
    def test_a_site_in_a_team_folder_a_teammate_cannot_see_is_read_as_a_site_they_do_not_follow(self):
        rival = self.site("rival")
        self.team_folder("Competitors", audience=[self.marta], feeds=[rival])
        Feed.objects.filter(pk=rival.pk).update(num_subscribers=1)
        UserSubscription.objects.filter(user=self.owner, feed=rival).update(
            unread_count_neutral=1, is_trained=True
        )
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=rival.pk, social_user_id=0, title="scoop", score=1
        )
        self.train_folder(self.owner, "Harbor Dispatch - Competitors", "memo")
        scoop, memo = self.story(rival, "Rival scoop", days_ago=2), self.story(rival, "Rival memo")
        fair = self.story(self.harbor, "Harbor fair")
        self.mark_read(self.owner, memo)
        # apps/team/test_reading.py: with a story of a team site rosa sees, so her request reads the team's training.
        by_hash = {"h": [scoop.story_hash, memo.story_hash, fair.story_hash]}

        self.assertEqual(self.client_for(self.rosa).get("/reader/feed/%s" % rival.pk).status_code, 404)
        site = self.reader_get(self.marta, "feed/%s" % rival.pk, read_filter="all")
        self.assertEqual(self.read_states(site["stories"]), {"Rival scoop": 0, "Rival memo": 1})

        self.assertEqual(
            self.titles(self.river(self.rosa, rival, self.harbor, read_filter="all")["stories"]),
            ["Harbor fair"],
        )
        self.assertEqual(
            self.scores(self.reader_get(self.rosa, "river_stories", **by_hash)["stories"]),
            {
                "Rival scoop": 0,
                "Rival memo": 0,
                "Harbor fair": 0,
            },
        )
        self.assertEqual(
            self.scores(self.reader_get(self.marta, "river_stories", **by_hash)["stories"]),
            {
                "Rival scoop": 1,
                "Rival memo": 1,
                "Harbor fair": 0,
            },
        )


class Test_ReadingTeamViews(ReadingMixin, TestCase):
    def test_a_teammate_reads_a_team_folders_rss_feed_with_the_teams_site_titles(self):
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(user_title="Harbor Desk")
        self.story(self.city, "Ferry schedule")
        self.story(self.harbor, "Harbor dredging")
        self.story(self.weather, "Storm warning")
        token = Profile.objects.get(user=self.rosa).secret_token

        def feed(slug):
            response = self.client.get("/reader/folder_rss/%s/%s/unread/%s" % (self.rosa.pk, token, slug))
            self.assertEqual(response.status_code, 200)
            return response.content.decode()

        everything = feed("harbor-dispatch")
        self.assertIn("Harbor Desk: Harbor dredging", everything)
        self.assertIn("city: Ferry schedule", everything)
        self.assertNotIn("Storm warning", everything)
        city_hall = feed("city-hall")
        self.assertIn("Ferry schedule", city_hall)
        self.assertNotIn("Harbor dredging", city_hall)

    def test_saved_and_read_story_views_show_team_stories_as_the_team_has_read_them(self):
        dredging = self.story(self.harbor, "Harbor dredging")
        fair = self.story(self.harbor, "Harbor fair", days_ago=2)
        notes = self.story(self.harbor, "Harbor notes", days_ago=3)
        for story in (dredging, fair):
            self.save(self.rosa, story)
        self.mark_read(self.owner, dredging)
        self.mark_read(self.rosa, notes)

        saved = self.reader_get(self.rosa, "starred_stories")
        self.assertEqual(self.read_states(saved["stories"]), {"Harbor dredging": 1, "Harbor fair": 0})
        self.assertEqual(saved["feeds"], {})
        river = self.river(self.rosa, self.harbor, read_filter="starred")
        self.assertEqual(self.read_states(river["stories"]), {"Harbor dredging": 1, "Harbor fair": 0})
        # apps/team/test_reading.py: what she read herself, listed with the team's site as one she reads.
        read = self.reader_get(self.rosa, "read_stories")
        self.assertEqual((self.titles(read["stories"]), read["feeds"]), (["Harbor notes"], []))


class Test_ReadingCost(ReadingMixin, TestCase):
    """What the river, a single site and the apps' offline sync cost each kind of account: SQL queries, Redis
    commands and cache reads, and how many queries read a seat. Each account files two sites of its own, one at its
    top level and one in a folder, with an unread story in each. The teammate's team has harbor and city, with an
    unread story in each, and the requests read those too.

    An account without Premium Pro costs what it cost before team sites were read through the owner's account, and a
    Pro account on no team that and its one seat lookup (Test_ReadingCostOnNoTeam), each story list with relevance's
    one lookup on top, as every account here has Premium Archive or more. On top of what the same request
    costs for sites of their own, a teammate pays their own seat lookup and one cache read; one query for the owner's
    subscriptions wherever the request lists subscriptions, twice in an unread river; the owner's folder auto mark
    read settings and folders once a request, for the owner's unread window; and, once a team site's story is to be
    scored, the owner's folders, seat lookup and cache read for the team's training and the owner's usage billing
    lookup for the team's AI prompts. Each team site then costs the Redis commands a site of their own costs, and
    each of its stories one more, for who on the team read it, all in one round trip (apps/team/reads.py).
    """

    # apps/team/test_reading.py: (SQL queries, Redis commands, cache reads), seat lookups. Each story list of these
    # accounts, all Premium Archive or more, counts the one lookup of whether their relevance profiles' accounts use
    # relevance (apps/relevance/feedback.py attach_relevance_votes).
    COSTS = {
        "archive": {
            "river": ((13, 50, 0), 0),
            "own site": ((21, 18, 0), 0),
            "offline sync": ((6, 13, 0), 0),
        },
        "pro": {
            "river": ((15, 50, 0), 1),
            "own site": ((23, 18, 0), 1),
            "offline sync": ((7, 13, 0), 1),
        },
        "teammate": {
            "river": ((22, 74, 2), 2),
            "own site": ((22, 18, 1), 1),
            "team site": ((24, 19, 2), 2),
            "offline sync": ((9, 25, 1), 1),
        },
    }

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for name, user in (
            ("archive", self.reader("archive", "archive", premium_expire=self.now + self.days(30))),
            ("pro", self.reader("pro", "pro", premium_expire=self.now + self.days(30))),
            ("teammate", self.rosa),
        ):
            own_a, own_b = self.site("own-a-%s" % name), self.site("own-b-%s" % name)
            self.own_folders(user, [own_a.pk, {"Local": [own_b.pk]}])
            self.story(own_a, "Own story %s" % name)
            self.story(own_b, "Folder story %s" % name, days_ago=2)
            self.accounts[name] = (user, own_a, own_b)
        self.story(self.harbor, "Harbor story", days_ago=3)
        self.story(self.city, "City story", days_ago=4)
        UserSubscription.objects.update(unread_count_neutral=1, needs_unread_recalc=False)

    def measure(self, user, path, data):
        client = self.client_for(User.objects.get(pk=user.pk))
        counted = {"redis": 0, "cache": 0}

        def counting(original, kind):
            def call(*args, **kwargs):
                # apps/team/test_reading.py: the request profiler's time per database is written only when the time
                # it measured rounds above zero (ReadingMixin.record).
                if not (kind == "redis" and len(args) > 2 and str(args[2]).startswith("DB:")):
                    counted[kind] += 1
                return original(*args, **kwargs)

            return call

        with patch.object(
            redis.Redis, "execute_command", counting(redis.Redis.execute_command, "redis")
        ), patch.object(
            redis.client.Pipeline, "execute_command", counting(redis.client.Pipeline.execute_command, "redis")
        ), patch.object(
            LocMemCache, "get", counting(LocMemCache.get, "cache")
        ), CaptureQueriesContext(
            connection
        ) as queries:
            response = client.get(path, data)
        self.assertEqual(response.status_code, 200)
        sql = [query["sql"] for query in queries.captured_queries]
        return (len(sql), counted["redis"], counted["cache"]), len(
            [query for query in sql if SEAT_QUERY in query]
        )

    def test_a_teammate_pays_for_the_owners_account_once_a_request_and_no_one_else_pays_more(self):
        for name, (user, own_a, own_b) in self.accounts.items():
            sites = [own_a.pk, own_b.pk] + ([self.harbor.pk, self.city.pk] if name == "teammate" else [])
            for request, path, data in (
                ("river", "/reader/river_stories", {"feeds": sites}),
                ("own site", "/reader/feed/%s" % own_a.pk, {"read_filter": "unread"}),
                ("team site", "/reader/feed/%s" % self.harbor.pk, {"read_filter": "unread"}),
                ("offline sync", "/reader/unread_story_hashes", {"include_timestamps": "true"}),
            ):
                if request not in self.COSTS[name]:
                    continue
                # apps/team/test_reading.py: the first request fills the team folders' cache.
                self.measure(user, path, data)
                with self.subTest(account=name, request=request):
                    self.assertEqual(self.measure(user, path, data), self.COSTS[name][request])
