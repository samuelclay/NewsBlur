"""Marking team sites read and unread through the team owner's account (apps/team/accounts.py, apps/team/reads.py):
every way a teammate marks a team story read or unread changes the team's read state, every teammate who reads the
site is told, each read records who made it, and a bulk read of team sites moves forward only and can be undone for
7 days. An account on no team marks read and unread exactly as it did."""

import datetime
import json as stdlib_json
import os
import re
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import RequestFactory, TestCase
from django.urls import resolve, reverse

from apps.archive_extension.models import MArchivedStory
from apps.profile.models import Profile
from apps.reader.models import MFolderAutoMarkRead, RUserUnreadStory, UserSubscription
from apps.rss_feeds.models import Feed
from apps.social.models import MSharedStory, MSocialSubscription
from apps.team import reads
from apps.team.accounts import TeamAccounts, site_accounts
from apps.team.models import TeamActivity, TeamFolder, TeamMember, TeamReadUndo
from apps.team.tasks import TeamProGrants
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_reading import ReadingMixin
from utils import json_functions as json

# apps/team/test_marking.py: what each way of marking read and unread ran, command by command, for an account on no
# team (Test_MarkingCostOnNoTeam). The Premium Archive and Pro recordings of the first twelve requests were written on
# the commit before marking went through the owner's account; the two requests with reading times, for those plans,
# once relevance added its one lookup to them, and every free and Premium recording on the commit before relevance
# took in reading times. Written by running that test with RECORD_MARKING_COMMANDS=1. The story:invalidate a read of
# stories sends every account once its marks are in (apps/reader/views.py mark_story_hashes_as_read) was added by
# hand to the two requests that read stories, so the rest stays as recorded before.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_marking_commands.json")

# apps/team/test_marking.py: a subscription's save, the SET list of columns it writes and what it saves.
SUBSCRIPTION_UPDATE = re.compile(r'UPDATE "reader_usersubscription" SET (.*) WHERE (.*)$')


class Test_MarkingCostOnNoTeam(ReadingMixin, TestCase):
    """Marking read and unread runs for every account all day long, and almost none is on a team. An account without
    Premium Pro runs exactly the Redis commands it ran on the commit before marking went through the owner's
    account, and the same SQL queries, but that a subscription's mark as read and its unread of an older story save
    only the columns they change; a Pro account on no team the same with at most its one seat lookup on top. A free or
    Premium account runs exactly what it ran before relevance took in reading times, and a Premium Archive or Pro
    account that has never used relevance pays one Redis command for it, whether its profile uses relevance
    (apps/relevance/signals.py note_reads), only on a request that carries reading times. Each request follows the one
    before it on the same two sites, from single stories to everything, then the reading times clients send.

    The account's sites come from queries with no order, so the SQL queries and Redis commands of each request are
    compared in any order."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_read_times)
        self.accounts = {}
        for plan in ("archive", "pro", "free", "premium"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            UserSubscription.objects.filter(user=user).update(
                unread_count_neutral=2, needs_unread_recalc=False
            )
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Desk", 20)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
            stories = {
                title: self.story(feed, title, days_ago=days_ago)
                for feed, title, days_ago in (
                    (near, "Dock notice", 0.5),
                    (near, "Ferry delays", 1),
                    (near, "Harbor fair", 2),
                    (near, "Tide tables", 4),
                    (far, "Storm watch", 1.5),
                    (far, "Pier repairs", 3.5),
                )
            }
            self.r.sadd("RS:%s" % user.pk, stories["Harbor fair"].story_hash)
            self.r.sadd("RS:%s:%s" % (user.pk, near.pk), stories["Harbor fair"].story_hash)
            tide = stories["Tide tables"]
            RUserUnreadStory.mark_unread(user.pk, tide.story_hash, tide.story_date)
            # apps/team/test_marking.py: the account follows no blurblog, whatever another test left in Mongo under
            # the same id (mark_all_as_read marks every blurblog it follows read).
            MSocialSubscription.objects(user_id=user.pk).delete()
            self.accounts[plan] = (user, near, far, stories)

    def requests(self, near, far, stories):
        def hashes(*titles):
            return [stories[title].story_hash for title in titles]

        def days_ago(days):
            return int(time.time() - days * 24 * 60 * 60)

        def read_times(seconds):
            return stdlib_json.dumps({stories[title].story_hash: count for title, count in seconds.items()})

        return (
            (
                "read hashes",
                "mark_story_hashes_as_read",
                {"story_hash": hashes("Ferry delays", "Harbor fair", "Storm watch")},
            ),
            ("read hashes again", "mark_story_hashes_as_read", {"story_hash": hashes("Ferry delays")}),
            ("read story", "mark_story_as_read", {"story_id": hashes("Dock notice"), "feed_id": near.pk}),
            (
                "read feed stories",
                "mark_feed_stories_as_read",
                {"feeds_stories": stdlib_json.dumps({str(far.pk): hashes("Pier repairs")})},
            ),
            ("unread hash", "mark_story_hash_as_unread", {"story_hash": hashes("Storm watch")}),
            ("site read", "mark_feed_as_read", {"feed_id": [far.pk]}),
            (
                "unread story",
                "mark_story_as_unread",
                {"story_id": stories["Pier repairs"].story_guid, "feed_id": far.pk},
            ),
            ("unread days", "mark_stories_as_unread", {"feed_id": near.pk, "days": 3}),
            (
                "site read newer",
                "mark_feed_as_read",
                {"feed_id": [near.pk], "cutoff_timestamp": days_ago(1.5), "direction": "newer"},
            ),
            (
                "sites read",
                "mark_feed_as_read",
                {"feed_id": [near.pk, far.pk], "cutoff_timestamp": days_ago(2)},
            ),
            ("all read days", "mark_all_as_read", {"days": 1}),
            ("all read", "mark_all_as_read", {}),
            # apps/team/test_marking.py: the reading times clients send for stories read before, on their own as the
            # web and iOS send them when a story closes, and with the next story marked read.
            (
                "read times",
                "mark_story_hashes_as_read",
                {"read_times": read_times({"Ferry delays": 45, "Storm watch": 12, "Harbor fair": 2})},
            ),
            (
                "read hashes with read times",
                "mark_story_hashes_as_read",
                {
                    "story_hash": hashes("Pier repairs"),
                    "read_times": read_times({"Pier repairs": 31, "Dock notice": 4}),
                },
            ),
        )

    def recordings(self, plan):
        user, near, far, stories = self.accounts[plan]
        recorded = {}
        for name, path, data in self.requests(near, far, stories):
            sql, commands = self.record(user, "/reader/%s" % path, data, method="post")
            response = stdlib_json.loads(self.recorded_response.content)
            keys = sorted(response) if isinstance(response, dict) else [sorted(item) for item in response]
            recorded[name] = (sql, commands, keys)
        return recorded

    def unordered(self, sql):
        """The queries of one request in any order, each subscription update without the columns it sets."""
        return sorted(
            SUBSCRIPTION_UPDATE.sub(r'UPDATE "reader_usersubscription" SET <columns> WHERE \2', query)
            for query in sql
        )

    def assignments(self, sql):
        return [
            set(match.group(1).split(", "))
            for match in map(SUBSCRIPTION_UPDATE.search, sql)
            if match is not None
        ]

    def assert_same_commands(self, sql, commands, before_sql, before_commands):
        self.assertEqual(self.unordered(sql), self.unordered(before_sql))
        saved = self.assignments(before_sql)
        for columns in self.assignments(sql):
            self.assertTrue(
                any(columns <= before for before in saved),
                "%s sets what no save before set" % sorted(columns),
            )
        self.assertEqual(sorted(commands), sorted(before_commands))

    def test_an_account_on_no_team_marks_read_and_unread_with_the_commands_it_ran_before_team_sites(self):
        recorded = {plan: self.recordings(plan) for plan in self.accounts}
        if os.environ.get("RECORD_MARKING_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in ("free", "premium", "archive"):
            for name, (sql, commands, keys) in recorded[plan].items():
                with self.subTest(account=plan, request=name):
                    before_sql, before_commands, before_keys = before[plan][name]
                    self.assert_same_commands(sql, commands, before_sql, before_commands)
                    self.assertEqual(keys, before_keys)
        for name, (sql, commands, keys) in recorded["pro"].items():
            with self.subTest(account="pro", request=name):
                self.assertLessEqual(len([query for query in sql if SEAT_QUERY in query]), 1)
                before_sql, before_commands, before_keys = before["pro"][name]
                self.assertEqual(keys, before_keys)
                self.assert_same_commands(
                    [query for query in sql if SEAT_QUERY not in query],
                    commands,
                    [query for query in before_sql if SEAT_QUERY not in query],
                    before_commands,
                )


class MarkingMixin(ReadingMixin):
    """apps/team/test_marking.py: Harbor Dispatch as ReadingMixin has it, with rival in Competitors, a team folder
    only marta sees beside the owner. Every message to a teammate's open clients is kept, by username."""

    def setUp(self):
        super().setUp()
        self.rival = self.site("rival")
        self.team_folder("Competitors", audience=[self.marta], feeds=[self.rival])
        UserSubscription.objects.filter(user=self.owner).update(unread_count_neutral=1)
        self.messages = []
        self.patch(
            redis.Redis,
            "publish",
            side_effect=lambda channel, message: self.messages.append((channel, message)),
        )

    def told(self, message):
        """The usernames told this."""
        return {channel for channel, told in self.messages if told == message}

    def read_set(self, user, feed=None):
        key = "RS:%s:%s" % (user.pk, feed.pk) if feed else "RS:%s" % user.pk
        return self.r.smembers(key)

    def site_states(self, user, feed):
        return self.read_states(self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"])

    def team_post(self, user, path, **data):
        return self.post(user, path, team_id=self.team.pk, **data)

    def owner_dates(self, feed):
        row = self.sub(self.owner, feed)
        return row.mark_read_date, row.oldest_unread_story_date

    def manual_unreads(self, user, feed):
        return self.r.zrange("uU:%s:%s" % (user.pk, feed.pk), 0, -1)

    def undo(self, user, undo_id):
        return self.team_post(user, "undo_mark_read", undo_id=undo_id)


class Test_MarkingTeamStories(MarkingMixin, TestCase):
    def test_a_teammates_read_of_a_team_story_is_read_for_the_team_and_told_to_everyone_who_reads_the_site(
        self,
    ):
        fair, dredging = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor dredging", 2)
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)

        self.mark_read(self.rosa, fair)

        self.assertTrue(self.sub(self.owner, self.harbor).needs_unread_recalc)
        everyone = {"owner", "marta", "rosa", "tomas"}
        self.assertEqual(self.told("story:read:%s" % fair.story_hash), everyone)
        self.assertEqual(self.told("feed:%s" % self.harbor.pk), everyone)
        for user in (self.owner, self.tomas, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(
                    self.site_states(user, self.harbor), {"Harbor fair": 1, "Harbor dredging": 0}
                )
        # apps/team/test_marking.py: what she read is in her own Read stories, and the owner read nothing.
        self.assertEqual(self.titles(self.reader_get(self.rosa, "read_stories")["stories"]), ["Harbor fair"])
        self.assertEqual(self.reader_get(self.owner, "read_stories")["stories"], [])

        scoop = self.story(self.rival, "Rival scoop")
        self.mark_read(self.marta, scoop)
        self.assertEqual(self.told("story:read:%s" % scoop.story_hash), {"owner", "marta"})

    def test_a_batch_of_a_teammates_own_and_team_stories_marks_each_on_the_account_that_holds_its_site(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        column, fair = self.story(own, "Own column"), self.story(self.harbor, "Harbor fair")
        notice = self.story(self.harbor, "Harbor notice", days_ago=40)
        RUserUnreadStory.mark_unread(self.owner.pk, notice.story_hash, notice.story_date)
        UserSubscription.objects.update(needs_unread_recalc=False)

        self.mark_read(self.rosa, column, fair, notice)

        self.assertEqual(self.read_set(self.rosa), {column.story_hash})
        self.assertEqual(self.read_set(self.owner), {fair.story_hash, notice.story_hash})
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [])
        self.assertEqual(
            [
                self.sub(user, feed).needs_unread_recalc
                for user, feed in ((self.rosa, own), (self.owner, self.harbor))
            ],
            [True, True],
        )
        self.assertEqual(self.told("story:read:%s" % column.story_hash), {"rosa"})
        self.assertEqual(self.told("feed:%s" % own.pk), {"rosa"})
        self.assertEqual(self.told("story:read:%s" % fair.story_hash), {"owner", "marta", "rosa", "tomas"})

    def test_a_second_teammate_reading_a_story_keeps_who_read_it_first_and_both_reads(self):
        fair, dredging = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor dredging", 2)
        clock = self.patch(reads, "time")

        clock.time.return_value = 1000
        self.mark_read(self.rosa, fair)
        # apps/team/test_marking.py: tomas's open list still showed it unread, and rosa's app sends it again.
        clock.time.return_value = 2000
        self.mark_read(self.tomas, fair)
        clock.time.return_value = 3000
        self.mark_read(self.rosa, fair)

        stories = self.reader_get(self.owner, "feed/%s" % self.harbor.pk, read_filter="all")["stories"]
        self.assertEqual(
            {story["story_title"]: story["team_reads"] for story in stories},
            {"Harbor fair": [[self.rosa.pk, 1000], [self.tomas.pk, 2000]], "Harbor dredging": []},
        )
        self.assertEqual(reads.last_reads(self.team.pk), {self.harbor.pk: (self.rosa.pk, 1000)})
        clock.time.return_value = 4000
        self.mark_read(self.tomas, dredging)
        self.assertEqual(reads.last_reads(self.team.pk), {self.harbor.pk: (self.tomas.pk, 4000)})

    def test_who_read_a_story_rides_in_the_story_lists_of_teammates_who_see_its_site_and_nobody_elses(self):
        casey = self.reader("casey", "pro", premium_expire=self.now + self.days(30))
        self.follow(casey, self.harbor)
        notes = self.site("notes")
        self.team_folder("Notes", read_mode=TeamFolder.MODE_PERSONAL, feeds=[notes])
        UserSubscription.objects.update(unread_count_neutral=1)
        fair, scoop, memo = (
            self.story(self.harbor, "Harbor fair"),
            self.story(self.rival, "Rival scoop"),
            self.story(notes, "Notes memo"),
        )
        for user, story in ((self.rosa, fair), (self.marta, scoop), (self.rosa, memo), (self.owner, memo)):
            self.mark_read(user, story)

        def team_reads(user, path, **params):
            stories = self.reader_get(user, path, read_filter="all", **params)["stories"]
            return {story["story_title"]: story.get("team_reads") for story in stories}

        by_hash = {"h": [fair.story_hash, scoop.story_hash, memo.story_hash]}
        self.assertEqual(
            team_reads(self.rosa, "river_stories", **by_hash),
            {
                "Harbor fair": [[self.rosa.pk, self.when_read(fair, self.rosa)]],
                "Rival scoop": None,
                "Notes memo": None,
            },
        )
        self.assertEqual(
            team_reads(self.marta, "feed/%s" % self.rival.pk),
            {"Rival scoop": [[self.marta.pk, self.when_read(scoop, self.marta)]]},
        )
        self.assertEqual(team_reads(casey, "feed/%s" % self.harbor.pk), {"Harbor fair": None})
        self.assertEqual(team_reads(casey, "river_stories", feeds=[self.harbor.pk]), {"Harbor fair": None})
        self.assertFalse(self.r.exists(reads.receipts_key(self.team.pk, memo.story_hash)))

    def when_read(self, story, user):
        return int(self.r.hget(reads.receipts_key(self.team.pk, story.story_hash), user.pk))

    def test_a_teammate_marking_a_team_story_unread_marks_it_for_the_team_and_tells_everyone(self):
        notice = self.story(self.harbor, "Harbor notice", days_ago=3)
        fair = self.story(self.harbor, "Harbor fair", days_ago=2)
        self.story(self.harbor, "Harbor news", days_ago=0.5)
        # apps/team/test_marking.py: the team marked the site read up to a day ago.
        day_ago = datetime.datetime.now() - self.days(1)
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(mark_read_date=day_ago)
        everyone = {"owner", "marta", "rosa", "tomas"}

        self.reader_post(
            self.rosa, "mark_story_as_unread", story_id=notice.story_hash, feed_id=self.harbor.pk
        )

        self.assertLess(self.sub(self.owner, self.harbor).mark_read_date, notice.story_date)
        self.assertEqual(self.read_set(self.owner, self.harbor), {fair.story_hash})
        self.assertEqual(self.told("story:unread:%s" % notice.story_hash), everyone)
        self.assertEqual(
            self.site_states(self.tomas, self.harbor),
            {"Harbor notice": 0, "Harbor fair": 1, "Harbor news": 0},
        )

        self.messages.clear()
        self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=fair.story_hash)
        self.assertEqual(self.read_set(self.owner, self.harbor), set())
        self.assertEqual(self.told("story:unread:%s" % fair.story_hash), everyone)
        self.assertEqual(self.told("feed:%s" % self.harbor.pk), everyone)
        self.assertEqual(self.read_set(self.rosa) | self.read_set(self.tomas), set())

    def test_reading_a_team_story_through_a_blurblog_ifttt_the_bookmarklet_or_the_archive_extension_is_the_teams(
        self,
    ):
        # apps/team/test_marking.py: these are Celery's shared task proxies, which the test loader would set Celery up
        # by inspecting were they imported with the module.
        from apps.archive_extension.tasks import (
            categorize_archives,
            index_archive_for_search,
        )

        fair, notice = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor notice")
        # apps/team/test_marking.py: rosa follows marta, who shared the story on her blurblog.
        MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.marta.pk)
        social = redis.Redis(connection_pool=settings.REDIS_POOL)
        social.sadd("F:%s:F" % self.rosa.pk, self.marta.pk)
        social.sadd("S:%s" % fair.story_hash, self.marta.pk)
        self.addCleanup(lambda: MSocialSubscription.objects(user_id=self.rosa.pk).delete())
        self.addCleanup(lambda: MSharedStory.objects(user_id__in=[self.rosa.pk, self.tomas.pk]).delete())
        self.addCleanup(lambda: MArchivedStory.objects(user_id=self.rosa.pk).delete())
        self.patch(index_archive_for_search, "delay")
        self.patch(categorize_archives, "delay")
        self.patch(Feed, "get_feed_from_url", return_value=self.harbor)

        self.reader_post(
            self.rosa,
            "mark_social_stories_as_read",
            users_feeds_stories=json.encode({str(self.marta.pk): {str(self.harbor.pk): [fair.story_hash]}}),
        )
        self.assertIn(fair.story_hash, self.read_set(self.owner, self.harbor))
        self.assertEqual(self.r.smembers("RS:%s:B:%s" % (self.rosa.pk, self.marta.pk)), {fair.story_hash})
        self.assertFalse(self.r.exists("RS:%s:B:%s" % (self.owner.pk, self.marta.pk)))
        self.assertIn("tomas", self.told("story:read:%s" % fair.story_hash))

        self.ifttt(
            self.rosa,
            "actions/share-story",
            actionFields={
                "story_url": "https://harbor.example/ifttt",
                "story_title": "Ferry",
                "story_content": "On time",
            },
        )
        response = self.client_for(self.tomas).post(
            "/api/share_story",
            {
                "story_url": "https://harbor.example/bookmarklet",
                "title": "Dredging",
                "content": "Deeper",
                "feed_id": self.harbor.pk,
            },
        )
        self.assertEqual(response.status_code, 200)
        shared = MSharedStory.objects(user_id__in=[self.rosa.pk, self.tomas.pk])
        self.assertEqual(len(shared), 2)
        for story in shared:
            with self.subTest(shared=story.story_title):
                self.assertIn(story.story_hash, self.read_set(self.owner, self.harbor))

        visited = self.client_for(self.rosa).post(
            "/api/archive/ingest",
            {"url": notice.story_permalink, "title": "Harbor notice", "content": "Notice"},
        )
        self.assertEqual(json.decode(visited.content)["matched_story_hash"], notice.story_hash)
        self.assertIn(notice.story_hash, self.read_set(self.owner, self.harbor))
        self.assertEqual(self.told("story:read:%s" % notice.story_hash), {"owner", "marta", "rosa", "tomas"})
        self.assertEqual(self.read_set(self.rosa) | self.read_set(self.tomas), set())

    def test_a_team_site_marks_only_its_own_stories_read_or_unread_whatever_else_is_sent_with_it(self):
        fair, notice, column = (
            self.story(self.harbor, title) for title in ("Harbor fair", "Harbor notice", "Harbor column")
        )
        # apps/team/test_marking.py: rival is in Competitors, which only marta sees.
        scoop, leak = self.story(self.rival, "Rival scoop"), self.story(self.rival, "Rival leak")
        archived = self.story(self.rival, "Rival archive", days_ago=3)
        day_ago = datetime.datetime.now() - self.days(1)
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(mark_read_date=day_ago)
        MSocialSubscription.objects(user_id=self.rosa.pk).delete()
        MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.marta.pk)
        self.addCleanup(lambda: MSocialSubscription.objects(user_id=self.rosa.pk).delete())

        # apps/team/test_marking.py: an old style story id, the story's guid, is the site's own story too.
        self.reader_post(
            self.rosa,
            "mark_story_as_read",
            feed_id=self.harbor.pk,
            story_id=[scoop.story_hash, fair.story_hash, notice.story_guid],
        )
        self.reader_post(
            self.rosa,
            "mark_social_stories_as_read",
            users_feeds_stories=json.encode(
                {str(self.marta.pk): {str(self.harbor.pk): [leak.story_hash, column.story_hash]}}
            ),
        )
        unread = self.reader_post(
            self.rosa, "mark_story_as_unread", feed_id=self.harbor.pk, story_id=archived.story_hash
        )

        harbor_read = {fair.story_hash, notice.story_hash, column.story_hash}
        self.assertEqual(self.read_set(self.owner), harbor_read)
        self.assertEqual(self.read_set(self.owner, self.harbor), harbor_read)
        self.assertEqual(self.read_set(self.rosa), set())
        self.assertEqual(unread["code"], -1)
        self.assertEqual(self.sub(self.owner, self.harbor).mark_read_date, day_ago)
        rival_hashes = (scoop.story_hash, leak.story_hash, archived.story_hash)
        self.assertEqual(
            [message for _, message in self.messages if message.endswith(rival_hashes)],
            [],
        )

    def test_a_team_story_marked_unread_still_lists_who_read_it_and_when_they_first_did(self):
        fair, news = self.story(self.harbor, "Harbor fair", days_ago=2), self.story(
            self.harbor, "Harbor news", days_ago=0.5
        )
        clock = self.patch(reads, "time")
        clock.time.return_value = 1000
        self.mark_read(self.rosa, fair, news)

        self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=fair.story_hash)
        self.reader_post(self.marta, "mark_stories_as_unread", feed_id=self.harbor.pk, days=1)

        stories = self.reader_get(self.owner, "feed/%s" % self.harbor.pk, read_filter="all")["stories"]
        self.assertEqual(
            {story["story_title"]: (story["read_status"], story["team_reads"]) for story in stories},
            {"Harbor fair": (0, [[self.rosa.pk, 1000]]), "Harbor news": (0, [[self.rosa.pk, 1000]])},
        )

    def test_undoing_a_bulk_read_keeps_a_story_read_again_since_by_someone_who_had_read_it_before(self):
        fair, news = self.story(self.harbor, "Harbor fair", days_ago=1), self.story(
            self.harbor, "Harbor news", days_ago=0.5
        )
        clock = self.patch(reads, "time")
        clock.time.return_value = 1000
        self.mark_read(self.rosa, fair, news)
        for story in (fair, news):
            self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=story.story_hash)
        marked = self.reader_post(
            self.rosa,
            "mark_feed_as_read",
            feed_id=[self.harbor.pk],
            cutoff_timestamp=int(time.mktime((datetime.datetime.now() - self.days(2)).timetuple())),
            direction="newer",
        )

        # apps/team/test_marking.py: rosa's open list still showed the fair unread when she read it again, and
        # nobody touched the news after the mark as read.
        clock.time.return_value = time.time() + 60
        self.mark_read(self.rosa, fair)
        self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(self.site_states(self.tomas, self.harbor), {"Harbor fair": 1, "Harbor news": 0})

    def test_a_blurblog_read_of_a_team_story_racing_a_rename_of_the_teams_site_keeps_the_rename(self):
        fair, notice = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor notice")
        # apps/team/test_marking.py: rosa follows marta's blurblog and not tomas's, who shared the notice.
        MSocialSubscription.objects(user_id=self.rosa.pk).delete()
        MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.marta.pk)
        MSharedStory.objects.insert(
            MSharedStory(
                user_id=self.tomas.pk,
                story_feed_id=self.harbor.pk,
                story_guid=notice.story_guid,
                story_hash=notice.story_hash,
                story_title=notice.story_title,
                story_date=notice.story_date,
                shared_date=datetime.datetime.now(),
            )
        )
        self.addCleanup(lambda: MSocialSubscription.objects(user_id=self.rosa.pk).delete())
        self.addCleanup(lambda: MSharedStory.objects(user_id=self.tomas.pk).delete())
        subscription = TeamAccounts.subscription

        def renaming(accounts, feed):
            # apps/team/test_marking.py: someone renames the team's site while the read holds its row.
            row = subscription(accounts, feed)
            UserSubscription.objects.filter(pk=row.pk).update(user_title="Harbor Desk")
            return row

        for blurblog, story_id in ((self.marta, fair.story_hash), (self.tomas, notice.story_guid)):
            with self.subTest(blurblog=blurblog.username):
                UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
                    user_title=None, needs_unread_recalc=False
                )
                with patch.object(TeamAccounts, "subscription", renaming):
                    self.reader_post(
                        self.rosa,
                        "mark_social_stories_as_read",
                        users_feeds_stories=json.encode(
                            {str(blurblog.pk): {str(self.harbor.pk): [story_id]}}
                        ),
                    )
                row = self.sub(self.owner, self.harbor)
                self.assertEqual((row.user_title, row.needs_unread_recalc), ("Harbor Desk", True))

    def test_a_teammate_marks_nothing_of_the_team_on_a_site_in_a_folder_they_cannot_see(self):
        scoop = self.story(self.rival, "Rival scoop")
        before = self.owner_dates(self.rival)

        self.mark_read(self.rosa, scoop)
        self.assertEqual(self.read_set(self.rosa), {scoop.story_hash})
        marked = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.rival.pk])
        self.reader_post(self.rosa, "mark_stories_as_unread", feed_id=self.rival.pk, days=3)

        self.assertEqual(self.read_set(self.owner), set())
        self.assertEqual(self.owner_dates(self.rival), before)
        self.assertTrue(marked["errors"])
        self.assertNotIn("team_undo_id", marked)
        self.assertEqual({channel for channel, _ in self.messages}, {"rosa"})


class Test_MarkingReadBack(MarkingMixin, TestCase):
    """A client unsure of a story's read state, after a read or an unread that crossed a message about it, asks the
    server for it as the view that listed it reads it (apps/reader/views.py story_read_status). A team story's read
    state is the team's, so a teammate is answered with the team's, and every teammate told of a read is told when
    asking again will see it."""

    CONTEXTS = ("explicit", "feed", "single_feed")

    def read_back(self, user, story, context):
        answer = self.reader_get(user, "story_read_status", story_hash=story.story_hash, read_context=context)
        return answer["read_status"]

    def test_a_teammate_reads_back_a_team_story_as_the_team_has_it_and_a_story_of_their_own_as_they_do(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        fair, column = self.story(self.harbor, "Harbor fair"), self.story(own, "Own column")
        # apps/team/test_marking.py: the team marked the site read up to two days ago.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=datetime.datetime.now() - self.days(2)
        )

        def read_backs(user, story):
            return {context: self.read_back(user, story, context) for context in self.CONTEXTS}

        unread, read = dict.fromkeys(self.CONTEXTS, 0), dict.fromkeys(self.CONTEXTS, 1)
        self.assertEqual(read_backs(self.rosa, fair), unread)
        self.mark_read(self.tomas, fair)
        self.assertEqual(read_backs(self.rosa, fair), read)
        self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=fair.story_hash)
        self.assertEqual(read_backs(self.rosa, fair), unread)

        # apps/team/test_marking.py: rosa's own site is hers, which the owner doesn't read.
        self.mark_read(self.rosa, column)
        self.assertEqual(read_backs(self.rosa, column), read)
        self.assertEqual(self.read_back(self.owner, column, "explicit"), 0)

    def test_everyone_told_of_a_read_is_told_when_asking_again_sees_it_and_only_of_what_they_read(self):
        own = self.site("own")
        self.follow(self.tomas, own)
        fair, column = self.story(self.harbor, "Harbor fair"), self.story(own, "Own column")
        # apps/team/test_marking.py: the team's unread stories of harbor are cached, with nothing waiting to recount
        # them, so a read back before the read's subscription is flagged would still find Harbor fair unread.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            needs_unread_recalc=False, mark_read_date=datetime.datetime.now() - self.days(2)
        )
        self.r.zadd(
            "zU:%s:%s" % (self.owner.pk, self.harbor.pk),
            {fair.story_hash: time.mktime(fair.story_date.timetuple())},
        )

        def rosas_read_back():
            url = reverse("story-read-status")
            request = RequestFactory().get(
                url, {"story_hash": fair.story_hash, "read_context": "single_feed"}
            )
            request.user = User.objects.get(pk=self.rosa.pk)
            return json.decode(resolve(url).func(request).content)["read_status"]

        self.assertEqual(rosas_read_back(), 0)
        read_back_when_told = []

        def publish(channel, message):
            self.messages.append((channel, message))
            if channel == "rosa" and message.startswith("story:invalidate:"):
                read_back_when_told.append(rosas_read_back())

        with patch.object(redis.Redis, "publish", side_effect=publish):
            self.mark_read(self.tomas, fair, column)

        self.assertEqual(read_back_when_told, [1])
        self.assertEqual(
            self.told("story:invalidate:%s,%s" % (fair.story_hash, column.story_hash)), {"tomas"}
        )
        self.assertEqual(self.told("story:invalidate:%s" % fair.story_hash), {"owner", "marta", "rosa"})


class Test_MarkingTeamSitesInBulk(MarkingMixin, TestCase):
    def test_a_teammate_marking_a_team_site_read_moves_the_teams_date_tells_the_team_and_can_be_undone(self):
        memo = self.story(self.harbor, "Harbor memo", days_ago=50)
        notice = self.story(self.harbor, "Harbor notice", days_ago=40)
        fair = self.story(self.harbor, "Harbor fair", days_ago=2)
        news = self.story(self.harbor, "Harbor news", days_ago=1)
        for kept_unread in (memo, notice):
            RUserUnreadStory.mark_unread(self.owner.pk, kept_unread.story_hash, kept_unread.story_date)
        before = self.owner_dates(self.harbor)

        marked = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.harbor.pk])

        self.assertGreater(self.owner_dates(self.harbor)[0], news.story_date)
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [])
        self.assertEqual(marked["teammates"], 3)
        self.assertEqual(self.told("feed:%s" % self.harbor.pk), {"owner", "marta", "rosa", "tomas"})
        self.assertEqual(set(self.site_states(self.tomas, self.harbor).values()), {1})
        activity = TeamActivity.objects.get(team=self.team, action="sites_marked_read")
        self.assertEqual(
            (activity.actor_id, activity.details["undo_id"], activity.details["feed_title"]),
            (self.rosa.pk, marked["team_undo_id"], "harbor"),
        )
        listed = self.get(self.marta, "activity", team_id=self.team.pk)["activities"]
        self.assertTrue(next(entry for entry in listed if entry["action"] == "sites_marked_read")["undoable"])

        # apps/team/test_marking.py: tomas reads two stories after the mark as read, one the owner had kept unread,
        # and both stay read once it is undone.
        self.mark_read(self.tomas, fair, memo)
        self.messages.clear()
        undone = self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(undone["restored_feed_ids"], [self.harbor.pk])
        self.assertEqual(self.owner_dates(self.harbor), before)
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [notice.story_hash])
        self.assertEqual(
            self.site_states(self.tomas, self.harbor),
            {"Harbor memo": 1, "Harbor notice": 0, "Harbor fair": 1, "Harbor news": 0},
        )
        self.assertEqual(self.told("feed:%s" % self.harbor.pk), {"owner", "marta", "rosa", "tomas"})
        self.assertTrue(TeamActivity.objects.filter(team=self.team, action="sites_read_undone").exists())
        listed = self.get(self.marta, "activity", team_id=self.team.pk)["activities"]
        self.assertFalse(
            next(entry for entry in listed if entry["action"] == "sites_marked_read")["undoable"]
        )

    def test_undoing_a_mark_as_read_of_newer_stories_keeps_those_a_teammate_read_since(self):
        older = self.story(self.harbor, "Harbor notice", days_ago=3)
        fair, news = self.story(self.harbor, "Harbor fair", days_ago=1), self.story(
            self.harbor, "Harbor news", 0.5
        )
        clock = self.patch(reads, "time")

        marked = self.reader_post(
            self.rosa,
            "mark_feed_as_read",
            feed_id=[self.harbor.pk],
            cutoff_timestamp=int(time.mktime((datetime.datetime.now() - self.days(2)).timetuple())),
            direction="newer",
        )
        self.assertEqual(self.read_set(self.owner, self.harbor), {fair.story_hash, news.story_hash})
        # apps/team/test_marking.py: tomas's open list still showed it unread when he read it.
        clock.time.return_value = time.time() + 60
        self.mark_read(self.tomas, fair)
        self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(self.read_set(self.owner, self.harbor), {fair.story_hash})
        self.assertEqual(
            self.site_states(self.tomas, self.harbor),
            {"Harbor notice": 0, "Harbor fair": 1, "Harbor news": 0},
        )
        self.assertNotIn(older.story_hash, self.read_set(self.owner))

    def test_a_mark_as_read_never_moves_the_teams_read_date_back(self):
        self.story(self.harbor, "Harbor fair", days_ago=7)
        day_ago, ten_days_ago = datetime.datetime.now() - self.days(1), datetime.datetime.now() - self.days(
            10
        )
        # apps/team/test_marking.py: the team marked everything older than a day read (mark_all_as_read with
        # days), which leaves the oldest unread story's date where it was.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=day_ago, oldest_unread_story_date=ten_days_ago
        )

        marked = self.reader_post(
            self.rosa,
            "mark_feed_as_read",
            feed_id=[self.harbor.pk],
            cutoff_timestamp=int(time.mktime((datetime.datetime.now() - self.days(5)).timetuple())),
        )

        self.assertEqual(self.owner_dates(self.harbor), (day_ago, ten_days_ago))
        self.assertNotIn("team_undo_id", marked)

    def test_an_undo_leaves_a_site_read_again_since_and_any_teammate_can_undo_once_for_7_days(self):
        for feed in (self.harbor, self.city):
            self.story(feed, "%s story" % feed.feed_title, days_ago=2)
        before = self.owner_dates(self.harbor)
        rosas = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.harbor.pk, self.city.pk])
        self.assertEqual(
            self.told("refresh:%s,%s" % (self.harbor.pk, self.city.pk)), {"owner", "marta", "rosa", "tomas"}
        )
        self.story(self.city, "Council vote", days_ago=0)
        city_read_since = self.reader_post(self.tomas, "mark_feed_as_read", feed_id=[self.city.pk])
        city_dates = self.owner_dates(self.city)

        undone = self.undo(self.tomas, rosas["team_undo_id"])
        self.assertEqual(
            (undone["restored_feed_ids"], undone["unchanged_feed_ids"]), ([self.harbor.pk], [self.city.pk])
        )
        self.assertEqual((self.owner_dates(self.harbor), self.owner_dates(self.city)), (before, city_dates))
        self.assertEqual(self.undo(self.owner, rosas["team_undo_id"])["reason"], "already_undone")

        week_ago = datetime.datetime.now() - self.days(TeamReadUndo.KEEP_DAYS)
        TeamReadUndo.objects.filter(pk=city_read_since["team_undo_id"]).update(expire_date=week_ago)
        self.assertEqual(self.undo(self.tomas, city_read_since["team_undo_id"])["reason"], "undo_expired")
        self.assertEqual(self.owner_dates(self.city), city_dates)
        TeamProGrants()
        self.assertEqual(list(TeamReadUndo.objects.values_list("pk", flat=True)), [rosas["team_undo_id"]])

    def test_mark_all_as_read_from_an_app_that_cannot_ask_first_marks_the_team_sites_and_can_be_undone(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        for feed in (own, self.harbor, self.city, self.rival):
            self.story(feed, "%s story" % feed.feed_title, days_ago=2)
        UserSubscription.objects.update(unread_count_neutral=1)
        rival_dates, before = self.owner_dates(self.rival), self.owner_dates(self.harbor)

        marked = self.reader_post(self.rosa, "mark_all_as_read")

        two_days_ago = datetime.datetime.now() - self.days(2)
        for user, feed in ((self.rosa, own), (self.owner, self.harbor), (self.owner, self.city)):
            with self.subTest(site=feed.feed_title):
                self.assertGreater(self.sub(user, feed).mark_read_date, two_days_ago)
        self.assertEqual(self.owner_dates(self.rival), rival_dates)
        self.assertEqual(marked["teammates"], 3)
        sites = sorted([self.harbor.pk, self.city.pk])
        refreshed = [self.told("refresh:%s,%s" % tuple(order)) for order in (sites, sites[::-1])]
        self.assertEqual(set().union(*refreshed), {"owner", "marta", "tomas"})
        self.assertEqual(self.told("reload:feeds"), {"rosa"})
        self.assertEqual(TeamActivity.objects.get(action="sites_marked_read").details["sites"], 2)

        self.assertEqual(self.undo(self.rosa, marked["team_undo_id"])["code"], 1)
        self.assertEqual(self.owner_dates(self.harbor), before)

        marked = self.reader_post(self.marta, "mark_all_as_read", days=1)
        day_ago = datetime.datetime.now() - self.days(1)
        for feed in (self.harbor, self.city, self.rival):
            with self.subTest(site=feed.feed_title, days=1):
                self.assertAlmostEqual(
                    self.owner_dates(feed)[0], day_ago, delta=datetime.timedelta(minutes=1)
                )
        self.assertEqual(marked["teammates"], 3)

    def test_an_undo_leaves_a_site_that_has_left_the_team_as_it_is(self):
        memo = self.story(self.harbor, "Harbor memo", days_ago=40)
        RUserUnreadStory.mark_unread(self.owner.pk, memo.story_hash, memo.story_date)
        for feed in (self.harbor, self.city):
            self.story(feed, "%s story" % feed.feed_title, days_ago=2)
        # apps/team/test_marking.py: the owner also files harbor in a folder of their own, so they keep following it
        # once it leaves the team.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        city_before = self.owner_dates(self.city)
        marked = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.harbor.pk, self.city.pk])
        harbor_marked = self.owner_dates(self.harbor)

        self.assertEqual(self.team_post(self.marta, "folders/remove_site", feed_id=self.harbor.pk)["code"], 1)
        undone = self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(
            (undone["restored_feed_ids"], undone["unchanged_feed_ids"]), ([self.city.pk], [self.harbor.pk])
        )
        self.assertEqual(self.owner_dates(self.harbor), harbor_marked)
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [])
        self.assertEqual(self.owner_dates(self.city), city_before)

    def test_a_manual_unread_added_while_a_mark_as_read_clears_them_stays_in_both_its_sets(self):
        memo = self.story(self.harbor, "Harbor memo", days_ago=50)
        notice = self.story(self.harbor, "Harbor notice", days_ago=40)
        self.story(self.harbor, "Harbor news", days_ago=0.5)
        site_key, account_key = "uU:%s:%s" % (self.owner.pk, self.harbor.pk), "uU:%s" % self.owner.pk
        zrangebyscore = redis.Redis.zrangebyscore
        added = []

        def reading(r, name, *args, **kwargs):
            # apps/team/test_marking.py: the owner marks the notice unread right after the mark as read reads the
            # site's manual unreads.
            manual_unreads = zrangebyscore(r, name, *args, **kwargs)
            if name == site_key and not added:
                added.append(notice.story_hash)
                RUserUnreadStory.mark_unread(self.owner.pk, notice.story_hash, notice.story_date)
            return manual_unreads

        for path, data in (
            ("mark_all_as_read", {"days": 1}),
            ("mark_feed_as_read", {"feed_id": [self.harbor.pk]}),
        ):
            with self.subTest(request=path):
                self.r.delete(site_key, account_key)
                RUserUnreadStory.mark_unread(self.owner.pk, memo.story_hash, memo.story_date)
                added.clear()
                with patch.object(redis.Redis, "zrangebyscore", reading):
                    marked = self.reader_post(self.rosa, path, **data)

                self.assertEqual(added, [notice.story_hash])
                self.assertEqual(self.manual_unreads(self.owner, self.harbor), [notice.story_hash])
                self.assertIsNotNone(self.r.zscore(account_key, notice.story_hash))
                changes = TeamReadUndo.objects.get(pk=marked["team_undo_id"]).changes
                self.assertEqual(
                    [story_hash for story_hash, _ in changes[str(self.harbor.pk)]["unreads"]],
                    [memo.story_hash],
                )

    def marked_with_manual_unreads(self):
        """apps/team/test_marking.py: rosa marks city and harbor read, each with a manual unread of the owner's that
        the mark as read clears. (sites in the order an undo puts them back, {feed id: dates before}, the
        response, {feed id: its manual unread})."""
        sites = sorted([self.city, self.harbor], key=lambda feed: feed.pk)
        memos = {}
        for feed in sites:
            self.story(feed, "%s story" % feed.feed_title, days_ago=2)
            memo = self.story(feed, "%s memo" % feed.feed_title, days_ago=40)
            RUserUnreadStory.mark_unread(self.owner.pk, memo.story_hash, memo.story_date)
            memos[feed.pk] = memo.story_hash
        before = {feed.pk: self.owner_dates(feed) for feed in sites}
        marked = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[feed.pk for feed in sites])
        self.assertEqual([self.manual_unreads(self.owner, feed) for feed in sites], [[], []])
        return sites, before, marked, memos

    def test_an_undo_that_fails_partway_is_finished_by_the_next_undo_once(self):
        (first, second), before, marked, memos = self.marked_with_manual_unreads()
        execute = redis.client.Pipeline.execute
        second_key = "uU:%s:%s" % (self.owner.pk, second.pk)

        def timing_out(pipeline, *args, **kwargs):
            # apps/team/test_marking.py: Redis times out on the second site's manual unreads.
            if any(command[:2] == ("ZADD", second_key) for command, _ in pipeline.command_stack):
                raise redis.exceptions.TimeoutError("Timeout reading from socket")
            return execute(pipeline, *args, **kwargs)

        with patch.object(redis.client.Pipeline, "execute", timing_out):
            with self.assertRaises(redis.exceptions.TimeoutError):
                self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(self.owner_dates(first), before[first.pk])
        self.assertEqual(self.manual_unreads(self.owner, first), [memos[first.pk]])
        self.assertFalse(TeamActivity.objects.filter(team=self.team, action="sites_read_undone").exists())
        listed = self.get(self.marta, "activity", team_id=self.team.pk)["activities"]
        self.assertTrue(next(entry for entry in listed if entry["action"] == "sites_marked_read")["undoable"])

        undone = self.undo(self.marta, marked["team_undo_id"])

        self.assertEqual(
            (sorted(undone["restored_feed_ids"]), undone["unchanged_feed_ids"]), ([first.pk, second.pk], [])
        )
        for feed in (first, second):
            with self.subTest(site=feed.feed_title):
                self.assertEqual(self.owner_dates(feed), before[feed.pk])
                self.assertEqual(self.manual_unreads(self.owner, feed), [memos[feed.pk]])
        undone_entries = TeamActivity.objects.filter(team=self.team, action="sites_read_undone")
        self.assertEqual([entry.details["sites"] for entry in undone_entries], [2])
        self.assertEqual(self.undo(self.owner, marked["team_undo_id"])["reason"], "already_undone")

    def test_two_people_undoing_at_the_same_moment_put_each_site_back_once(self):
        sites, before, marked, memos = self.marked_with_manual_unreads()
        undo_site = reads._undo_site
        pressed, owners = [], []

        def pressing_together(undo_id, team_id, feed_id, now):
            # apps/team/test_marking.py: the owner presses Undo too, once rosa's undo has finished every site and
            # before it marks the change undone.
            done = undo_site(undo_id, team_id, feed_id, now)
            if feed_id == str(sites[-1].pk) and not pressed:
                pressed.append(self.owner)
                seat = TeamMember.objects.select_related("team").get(team=self.team, user=self.owner)
                undo = TeamReadUndo.objects.get(pk=marked["team_undo_id"])
                owners.append(reads.undo_bulk_read(undo, seat, self.owner))
            return done

        with patch.object(reads, "_undo_site", pressing_together):
            rosas = self.undo(self.rosa, marked["team_undo_id"])

        refusal, restored, left = owners[0]
        self.assertEqual((refusal, sorted(restored), left), (None, [feed.pk for feed in sites], []))
        self.assertEqual(rosas["reason"], "already_undone")
        for feed in sites:
            with self.subTest(site=feed.feed_title):
                self.assertEqual(self.owner_dates(feed), before[feed.pk])
                self.assertEqual(self.manual_unreads(self.owner, feed), [memos[feed.pk]])
        self.assertEqual(TeamActivity.objects.filter(team=self.team, action="sites_read_undone").count(), 1)

    def test_an_undo_reads_what_the_change_did_to_its_sites_once_however_many_sites_it_puts_back(self):
        sites, before, marked, memos = self.marked_with_manual_unreads()
        selected = []

        def recording(execute, sql, params, many, context):
            # apps/team/test_marking.py: the SQL as sent, before the request profiler shortens what it logs.
            selected.append(sql)
            return execute(sql, params, many, context)

        with connection.execute_wrapper(recording):
            undone = self.undo(self.rosa, marked["team_undo_id"])

        self.assertEqual(sorted(undone["restored_feed_ids"]), [feed.pk for feed in sites])
        changes_read = [
            sql for sql in selected if sql.startswith("SELECT") and '"team_teamreadundo"."changes"' in sql
        ]
        self.assertEqual(len(changes_read), 1)

    def test_marking_the_last_days_of_a_team_site_unread_is_the_teams_and_can_be_undone(self):
        Profile.objects.filter(user=self.owner).update(days_of_unread=2)
        news, fair = self.story(self.harbor, "Harbor news", days_ago=1), self.story(
            self.harbor, "Harbor fair", 2.5
        )
        notice = self.story(self.harbor, "Harbor notice", days_ago=10)
        self.mark_read(self.owner, news, fair, notice)
        before = self.owner_dates(self.harbor)
        self.messages.clear()

        marked = self.reader_post(self.rosa, "mark_stories_as_unread", feed_id=self.harbor.pk, days=3)

        self.assertEqual(self.read_set(self.owner, self.harbor), {notice.story_hash})
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [fair.story_hash])
        self.assertLess(self.owner_dates(self.harbor)[0], fair.story_date)
        self.assertEqual(marked["teammates"], 3)
        self.assertEqual(
            (self.told("feed:%s" % self.harbor.pk), self.told("reload:feeds")),
            ({"owner", "marta", "tomas"}, {"rosa"}),
        )
        self.assertEqual(TeamActivity.objects.get(action="sites_marked_unread").details["days"], 3)

        self.assertEqual(self.undo(self.rosa, marked["team_undo_id"])["restored_feed_ids"], [self.harbor.pk])
        self.assertEqual(
            self.read_set(self.owner, self.harbor), {news.story_hash, fair.story_hash, notice.story_hash}
        )
        self.assertEqual(self.manual_unreads(self.owner, self.harbor), [])
        self.assertEqual(self.owner_dates(self.harbor), before)


class Test_MarkingAtTheSameMoment(MarkingMixin, TestCase):
    """A mark as read, or an unread of a story older than the site's read date, saves the row it read a moment
    before. Another teammate's rename, mute or later read of the same team site in between stays, and a bulk change
    keeps to undo the dates its own write replaced, so undoing it leaves the other teammate's change in place.
    """

    def land_after_load(self, mark):
        """mark(), another teammate's change, lands once right after rosa's request reads the team's row of a site,
        before that request writes it. The dates mark left are kept in self.landed."""
        through_owner = TeamAccounts._through_owner
        self.landed = None

        def landing(accounts, rows):
            loaded = through_owner(accounts, rows)
            if accounts.user_id == self.rosa.pk and self.landed is None:
                self.landed = mark()
            return loaded

        self.patch(TeamAccounts, "_through_owner", new=landing)

    def tomas_marks_read(self, feed, days_ago):
        """tomas marks the site read up to days_ago, as his own mark as read would. (his undo id, the dates of the
        team's row after it)."""
        accounts = site_accounts(User.objects.get(pk=self.tomas.pk))
        bulk = reads.TeamBulkRead(accounts, TeamReadUndo.KIND_READ)
        bulk.mark_read(
            accounts.subscription(feed.pk), cutoff_date=datetime.datetime.now() - self.days(days_ago)
        )
        return bulk.finish()["team_undo_id"], self.row_dates(feed)

    def row_dates(self, feed):
        return reads.TeamBulkRead.dates(self.sub(self.owner, feed))

    def assert_each_undo_keeps_what_its_change_replaced(self, rosas_undo_id, before):
        tomas_undo_id, landed = self.landed
        site = str(self.harbor.pk)
        self.assertEqual(TeamReadUndo.objects.get(pk=tomas_undo_id).changes[site]["from"], before)
        self.assertEqual(TeamReadUndo.objects.get(pk=rosas_undo_id).changes[site]["from"], landed)

        self.assertIn(self.harbor.pk, self.undo(self.rosa, rosas_undo_id)["restored_feed_ids"])
        self.assertEqual(self.row_dates(self.harbor)[:2], landed[:2])
        self.assertEqual(self.undo(self.tomas, tomas_undo_id)["restored_feed_ids"], [self.harbor.pk])
        self.assertEqual(self.row_dates(self.harbor)[:2], before[:2])

    def test_a_mark_as_read_landing_after_another_teammates_keeps_what_each_replaced_to_undo(self):
        self.story(self.harbor, "Harbor fair", days_ago=1)
        before = self.row_dates(self.harbor)
        self.land_after_load(lambda: self.tomas_marks_read(self.harbor, days_ago=2))

        marked = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.harbor.pk])

        self.assert_each_undo_keeps_what_its_change_replaced(marked["team_undo_id"], before)

    def test_a_mark_all_as_read_of_older_stories_landing_after_another_teammates_keeps_what_each_replaced(
        self,
    ):
        self.story(self.harbor, "Harbor fair", days_ago=1)
        before = self.row_dates(self.harbor)
        self.land_after_load(lambda: self.tomas_marks_read(self.harbor, days_ago=2.5))

        marked = self.reader_post(self.rosa, "mark_all_as_read", days=1)

        self.assert_each_undo_keeps_what_its_change_replaced(marked["team_undo_id"], before)

    def test_an_unread_of_the_last_days_landing_after_another_teammates_read_keeps_what_each_replaced(self):
        self.story(self.harbor, "Harbor fair", days_ago=1)
        two_days_ago = datetime.datetime.now() - self.days(2)
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=two_days_ago, oldest_unread_story_date=two_days_ago
        )
        before = self.row_dates(self.harbor)
        self.land_after_load(lambda: self.tomas_marks_read(self.harbor, days_ago=1.5))

        marked = self.reader_post(self.rosa, "mark_stories_as_unread", feed_id=self.harbor.pk, days=3)

        self.assert_each_undo_keeps_what_its_change_replaced(marked["team_undo_id"], before)

    def test_a_mark_as_read_racing_a_rename_and_a_later_read_keeps_both(self):
        casey = self.reader("casey", "archive", premium_expire=self.now + self.days(30))
        self.follow(casey, self.harbor)
        self.story(self.harbor, "Harbor fair", days_ago=2)
        hour_from_now = datetime.datetime.now() + datetime.timedelta(hours=1)
        mark_feed_read = UserSubscription.mark_feed_read

        def racing(sub, *args, **kwargs):
            # apps/team/test_marking.py: someone renames the site and reads it up to an hour from now while this
            # mark as read holds the row.
            UserSubscription.objects.filter(pk=sub.pk).update(
                user_title="Harbor Desk", mark_read_date=hour_from_now
            )
            return mark_feed_read(sub, *args, **kwargs)

        with patch.object(UserSubscription, "mark_feed_read", racing):
            self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.harbor.pk])
            self.reader_post(casey, "mark_feed_as_read", feed_id=[self.harbor.pk])

        row = self.sub(self.owner, self.harbor)
        self.assertEqual((row.user_title, row.mark_read_date), ("Harbor Desk", hour_from_now))
        # apps/team/test_marking.py: a site of one's own keeps its rename too, and its read date is the one read.
        self.assertEqual(self.sub(casey, self.harbor).user_title, "Harbor Desk")

    def test_an_unread_of_an_older_story_racing_a_mute_keeps_both(self):
        notice = self.story(self.harbor, "Harbor notice", days_ago=3)
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mark_read_date=datetime.datetime.now() - self.days(1)
        )
        invert = UserSubscription.invert_read_stories_after_unread_story

        def racing(sub, *args, **kwargs):
            UserSubscription.objects.filter(pk=sub.pk).update(active=False, user_title="Harbor Desk")
            return invert(sub, *args, **kwargs)

        with patch.object(UserSubscription, "invert_read_stories_after_unread_story", racing):
            self.reader_post(self.rosa, "mark_story_hash_as_unread", story_hash=notice.story_hash)

        row = self.sub(self.owner, self.harbor)
        self.assertEqual((row.active, row.user_title), (False, "Harbor Desk"))
        self.assertLess(row.mark_read_date, notice.story_date)
