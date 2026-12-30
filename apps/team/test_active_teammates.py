"""Who on a team read in each span of its billing (apps/team/accounts.py note_reading, apps/team/models.py
TeamMonthlyReader): a teammate who reads a story while on the team, on its sites or their own, any way they read it,
is one of the span's readers once, kept when they leave or delete their account. Marking a whole site, a folder or
everything read is no reading, nor is a story sent again that was read already, and the owner, who pays for the span,
is never one of its readers. A read costs an account on no team and a team's owner nothing more, and a teammate two
writes on their first read of a span (apps/team/test_marking.py holds what an account on no team runs)."""

import datetime
import threading
import time
from unittest.mock import patch

import mongoengine.errors
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import DEFAULT_DB_ALIAS, DatabaseError, connection, connections
from django.test import TestCase, TransactionTestCase

from apps.archive_extension.models import MArchivedStory
from apps.profile.models import Profile
from apps.rss_feeds.models import Feed
from apps.social.models import MSharedStory, MSocialProfile, MSocialSubscription
from apps.team import months, reads
from apps.team.grants import activate_team, deactivate_team
from apps.team.models import Team, TeamMember, TeamMonthlyReader, TeamSeatStint
from apps.team.test_marking import MarkingMixin
from apps.team.tests import TeamStripeMixin, utc_time
from utils import json_functions as json

# apps/team/test_active_teammates.py: the first ids these tests give accounts, sites and teams, a block no other test
# uses, so the read state they write to the Redis the dev server shares is theirs alone.
ACTIVE_IDS = (("auth_user", 946000), ("feeds", 994006000), ("team_team", 946000))

# apps/team/test_active_teammates.py: what a teammate's first read of a span adds to the queries a read runs, each
# inside the savepoint its transaction is in a test: their seat keeps the span and they join its readers.
FIRST_READ_WRITES = ('UPDATE "team_teammember"', 'INSERT INTO "team_teammonthlyreader"')


class ActiveTeammatesMixin(MarkingMixin):
    """apps/team/test_active_teammates.py: Harbor Dispatch as MarkingMixin has it, a team staff started as a comp,
    whose spans are its calendar months in UTC. rosa also follows a site of her own, column."""

    first_ids = ACTIVE_IDS

    def setUp(self):
        super().setUp()
        self.column = self.site("column")
        self.follow(self.rosa, self.column)

    def readers(self, team=None):
        """apps/team/test_active_teammates.py: each reader of each span of the team's billing, as their name and the
        span's start in Unix time, earliest span first."""
        return sorted(
            (int(months.as_unix(reader.span_start)), reader.username)
            for reader in TeamMonthlyReader.objects.filter(team=team or self.team)
        )

    def first_read_dates(self):
        return [
            int(months.as_unix(first_read))
            for first_read in TeamMonthlyReader.objects.filter(team=self.team)
            .order_by("span_start")
            .values_list("first_read_date", flat=True)
        ]

    def set_up_ways_of_reading(self):
        """apps/team/test_active_teammates.py: rosa follows marta's blurblog, the archive extension's own tasks are left
        queued, and a page shared from outside NewsBlur is found on column."""
        # apps/team/test_active_teammates.py: these are Celery's shared task proxies, which the test loader would set
        # Celery up by inspecting were they imported with the module.
        from apps.archive_extension.tasks import categorize_archives, index_archive_for_search

        self.patch(index_archive_for_search, "delay")
        self.patch(categorize_archives, "delay")
        self.patch(Feed, "get_feed_from_url", return_value=self.column)
        self.addCleanup(lambda: MSocialSubscription.objects(user_id=self.rosa.pk).delete())
        self.addCleanup(lambda: MSharedStory.objects(user_id__in=[self.rosa.pk, self.tomas.pk]).delete())
        self.addCleanup(lambda: MArchivedStory.objects(user_id=self.rosa.pk).delete())
        self.social = redis.Redis(connection_pool=settings.REDIS_POOL)
        self.social.sadd("F:%s:F" % self.rosa.pk, self.marta.pk)
        MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.marta.pk)

    def by_site(self, stories, story_id=lambda story: story.story_hash):
        """{feed id: [story ids]} of these stories, as the apps send them."""
        sites = {}
        for story in stories:
            sites.setdefault(str(story.story_feed_id), []).append(story_id(story))
        return sites

    def read_one_by_one(self, stories):
        """An older app's mark of stories of one site, column."""
        self.reader_post(
            self.rosa, "mark_story_as_read", feed_id=self.column.pk, story_id=[s.story_hash for s in stories]
        )

    def read_queued(self, stories):
        """An app sending the stories it marked read while offline."""
        self.reader_post(
            self.rosa, "mark_feed_stories_as_read", feeds_stories=json.encode(self.by_site(stories))
        )

    def read_through_blurblog(self, stories):
        """marta shared the stories on her blurblog, which rosa follows."""
        for story in stories:
            self.social.sadd("S:%s" % story.story_hash, self.marta.pk)
        self.reader_post(
            self.rosa,
            "mark_social_stories_as_read",
            users_feeds_stories=json.encode({str(self.marta.pk): self.by_site(stories)}),
        )

    def read_through_unfollowed_blurblog(self, stories):
        """tomas shared the stories on his blurblog, which rosa doesn't follow."""
        for story in stories:
            if not MSharedStory.objects(user_id=self.tomas.pk, story_guid=story.story_guid).first():
                MSharedStory.objects.insert(
                    MSharedStory(
                        user_id=self.tomas.pk,
                        story_feed_id=story.story_feed_id,
                        story_guid=story.story_guid,
                        story_hash=story.story_hash,
                        story_title=story.story_title,
                        story_date=story.story_date,
                        shared_date=datetime.datetime.now(),
                    )
                )
        self.reader_post(
            self.rosa,
            "mark_social_stories_as_read",
            users_feeds_stories=json.encode(
                {str(self.tomas.pk): self.by_site(stories, story_id=lambda story: story.story_guid)}
            ),
        )

    def visit(self, stories):
        """rosa opens each story's page with the archive extension."""
        for story in stories:
            visited = self.client_for(self.rosa).post(
                "/api/archive/ingest",
                {"url": story.story_permalink, "title": story.story_title, "content": story.story_title},
            )
            self.assertEqual(json.decode(visited.content)["matched_story_hash"], story.story_hash)

    def own_blurblog(self, followed):
        """Whether rosa follows her own blurblog, which a share is read through once she does, as her blurblog profile
        makes her when it is made (apps/social/models.py MSocialProfile.save)."""
        MSocialProfile.get_user(self.rosa.pk)
        own = MSocialSubscription.objects(user_id=self.rosa.pk, subscription_user_id=self.rosa.pk)
        if not followed:
            own.delete()
        elif not own.first():
            MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.rosa.pk)

    def share_by_ifttt(self, title, user=None):
        self.ifttt(
            user or self.rosa,
            "actions/share-story",
            actionFields={
                "story_url": "https://column.example/%s" % title,
                "story_title": title,
                "story_content": title,
            },
        )

    def share_by_bookmarklet(self, title, comments="", story_title=None, user=None):
        response = self.client_for(user or self.rosa).post(
            "/api/share_story",
            {
                "story_url": "https://column.example/%s" % title,
                "title": story_title or title,
                "content": title,
                "comments": comments,
                "feed_id": self.column.pk,
            },
        )
        self.assertEqual(response.status_code, 200)


class Test_ActiveTeammates(ActiveTeammatesMixin, TestCase):
    def test_a_teammate_is_active_in_a_month_they_read_one_story_in_whichever_way_they_read_it(self):
        self.set_up_ways_of_reading()
        year = self.common_year()

        def column_story(title):
            return self.story(self.column, title)

        ways = (
            (
                "a team story, from the web or the apps",
                lambda: self.mark_read(self.rosa, self.story(self.harbor, "Fair")),
            ),
            ("a story of her own", lambda: self.mark_read(self.rosa, column_story("Column"))),
            ("an older app's one story", lambda: self.read_one_by_one([column_story("Old")])),
            ("an app's queued reads", lambda: self.read_queued([column_story("Queued")])),
            ("a blurblog she follows", lambda: self.read_through_blurblog([column_story("Shared")])),
            (
                "a blurblog she doesn't follow",
                lambda: self.read_through_unfollowed_blurblog([column_story("Passed on")]),
            ),
            ("IFTTT", lambda: (self.own_blurblog(False), self.share_by_ifttt("ifttt"))),
            ("the bookmarklet", lambda: (self.own_blurblog(False), self.share_by_bookmarklet("bookmarklet"))),
            ("the archive extension", lambda: self.visit([column_story("Visited")])),
            (
                "IFTTT, through her own blurblog",
                lambda: (self.own_blurblog(True), self.share_by_ifttt("ifttt-again")),
            ),
            (
                "the bookmarklet, through her own blurblog",
                lambda: (self.own_blurblog(True), self.share_by_bookmarklet("again")),
            ),
        )
        # apps/team/test_active_teammates.py: each way is her one read of a month of its own, so a way that misses
        # leaves its month without her.
        for month, (way, read) in enumerate(ways, start=1):
            with self.subTest(way=way):
                self.pin_clock(utc_time(year, month, 15, 12))
                before = self.readers()
                read()
                self.assertEqual(self.readers(), before + [(utc_time(year, month, 1), "rosa")])

    def test_stories_read_already_and_sent_again_make_nobody_active_whichever_way_they_come_but_a_new_one_does(
        self,
    ):
        self.set_up_ways_of_reading()
        year = self.common_year()
        ways = (
            ("an older app's stories", self.read_one_by_one, (self.column, self.column)),
            ("an app's queued reads, a team story among them", self.read_queued, (self.column, self.harbor)),
            ("the archive extension", self.visit, (self.column,)),
            ("a blurblog she follows", self.read_through_blurblog, (self.column, self.column)),
            (
                "a blurblog she doesn't follow",
                self.read_through_unfollowed_blurblog,
                (self.column, self.column),
            ),
        )
        for number, (way, send, sites) in enumerate(ways):
            with self.subTest(way=way):
                month = 2 * number + 1
                read = [self.story(site, "%s %s" % (way, index)) for index, site in enumerate(sites)]
                new = self.story(self.column, "%s, new" % way)
                self.pin_clock(utc_time(year, month, 28, 23))
                send(read)
                active = self.readers()
                self.assertEqual(active[-1], (utc_time(year, month, 1), "rosa"))

                # apps/team/test_active_teammates.py: her app sends them again just after the month turns, and then
                # once more with a story she hadn't read.
                self.pin_clock(utc_time(year, month + 1, 1, 0, 5))
                send(read)
                self.assertEqual(self.readers(), active)
                send(read + [new])
                self.assertEqual(self.readers(), active + [(utc_time(year, month + 1, 1), "rosa")])

    def test_changing_a_share_or_sharing_a_story_again_makes_nobody_active_and_a_new_share_does(self):
        self.set_up_ways_of_reading()
        year = self.common_year()
        self.own_blurblog(False)
        self.pin_clock(utc_time(year, 1, 20))
        self.share_by_bookmarklet("harbor-tour", comments="Worth the trip")
        self.assertEqual(self.readers(), [(utc_time(year, 1, 1), "rosa")])

        self.pin_clock(utc_time(year, 2, 3))
        self.share_by_bookmarklet("harbor-tour", comments="Worth the trip, twice")
        # apps/team/test_active_teammates.py: she marked the shared story unread and follows her own blurblog, through
        # which a share's story is read, and changes the comments once more.
        tour = MSharedStory.objects.get(user_id=self.rosa.pk, story_guid="https://column.example/harbor-tour")
        self.r.srem("RS:%s" % self.rosa.pk, tour.story_hash)
        self.r.srem("RS:%s:%s" % (self.rosa.pk, self.column.pk), tour.story_hash)
        self.own_blurblog(True)
        self.share_by_bookmarklet("harbor-tour", comments="Bring a coat")
        self.assertEqual(self.readers(), [(utc_time(year, 1, 1), "rosa")])
        self.assertIn(tour.story_hash, self.read_set(self.rosa, self.column))

        self.own_blurblog(False)
        self.pin_clock(utc_time(year, 2, 10))
        self.share_by_ifttt("ferry-times")
        self.assertEqual(self.readers(), [(utc_time(year, 1, 1), "rosa"), (utc_time(year, 2, 1), "rosa")])

        # apps/team/test_active_teammates.py: IFTTT sends the same page again, which is shared already.
        self.pin_clock(utc_time(year, 3, 3))
        self.share_by_ifttt("ferry-times")
        self.assertEqual(len(self.readers()), 2)
        self.own_blurblog(True)
        self.share_by_bookmarklet("pier-lights")
        self.assertEqual(self.readers()[-1], (utc_time(year, 3, 1), "rosa"))

    def test_a_share_refused_when_it_is_made_makes_nobody_active_and_one_made_on_the_next_try_does(self):
        self.set_up_ways_of_reading()
        year = self.common_year()
        self.own_blurblog(False)
        shares = MSharedStory.objects(user_id=self.rosa.pk)
        self.pin_clock(utc_time(year, 1, 20))
        # apps/team/test_active_teammates.py: the bookmarklet sends a title longer than a shared story keeps, and the
        # database refuses the share IFTTT asks for.
        with self.assertRaises(mongoengine.errors.ValidationError):
            self.share_by_bookmarklet("long-title", story_title="Harbor news " * 100)
        with patch.object(MSharedStory, "save", side_effect=mongoengine.errors.OperationError("refused")):
            with self.assertRaises(mongoengine.errors.OperationError):
                self.share_by_ifttt("refused")
        self.assertEqual((self.readers(), shares.count()), ([], 0))

        # apps/team/test_active_teammates.py: a month that can't be recorded makes no share, so the same share sent
        # again makes it and records the month, through each way of sharing.
        for month, (way, share) in enumerate(
            (
                ("the bookmarklet", lambda: self.share_by_bookmarklet("pier-lights")),
                ("IFTTT", lambda: self.share_by_ifttt("ferry-times")),
            ),
            start=1,
        ):
            with self.subTest(way=way):
                self.pin_clock(utc_time(year, month, 25))
                before, shared_before = self.readers(), shares.count()
                with patch.object(
                    TeamMonthlyReader.objects,
                    "bulk_create",
                    side_effect=DatabaseError("the database went away"),
                ):
                    with self.assertRaises(DatabaseError):
                        share()
                self.assertEqual((self.readers(), shares.count()), (before, shared_before))

                share()

                self.assertEqual(self.readers(), before + [(utc_time(year, month, 1), "rosa")])
                self.assertEqual(shares.count(), shared_before + 1)

    def test_changing_a_share_from_an_earlier_month_or_from_before_joining_the_team_makes_nobody_active(self):
        self.set_up_ways_of_reading()
        self.own_blurblog(False)
        # apps/team/test_active_teammates.py: shares are dated by the real clock, so team billing's stays in this month.
        self.pin_clock(self.mid_month())

        # apps/team/test_active_teammates.py: rosa has held her seat for two months and shared a story last month.
        TeamMember.objects.filter(team=self.team, user=self.rosa).update(joined_date=self.now - self.days(60))
        MSharedStory.objects.create(
            user_id=self.rosa.pk,
            story_feed_id=self.column.pk,
            story_guid="https://column.example/last-month",
            story_permalink="https://column.example/last-month",
            story_title="Last month",
            story_date=self.now - self.days(40),
            shared_date=datetime.datetime.utcnow() - self.days(40),
        )
        self.share_by_bookmarklet("last-month", comments="Still worth reading")
        self.assertEqual(self.readers(), [])

        # apps/team/test_active_teammates.py: and she shares a story this month while off the team, then joins again.
        self.leave(self.rosa)
        self.share_by_bookmarklet("harbor-tour")
        self.join(self.rosa)
        self.share_by_bookmarklet("harbor-tour", comments="Shared before I joined")
        self.assertEqual(self.readers(), [])

    def test_a_new_share_by_an_account_on_no_team_or_by_the_owner_opens_no_transaction_for_the_month(self):
        self.set_up_ways_of_reading()
        solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        self.addCleanup(lambda: MSharedStory.objects(user_id__in=[self.owner.pk, solo.pk]).delete())
        self.pin_clock(utc_time(self.common_year(), 1, 20))
        for user in (solo, self.owner):
            with self.subTest(user=user.username):
                sql, _ = self.record(
                    user,
                    "/api/share_story",
                    {
                        "story_url": "https://column.example/%s-share" % user.username,
                        "title": "Shared by %s" % user.username,
                        "content": "Shared",
                        "feed_id": self.column.pk,
                    },
                    method="post",
                )
                self.assertEqual([query for query in sql if "SAVEPOINT" in query], [])
        self.assertEqual(self.readers(), [])

    def test_a_read_whose_month_could_not_be_recorded_stays_unread_and_is_recorded_when_sent_again(self):
        year = self.common_year()
        first_read = self.story(self.harbor, "Read first by tomas")
        self.mark_read(self.tomas, first_read)
        ways = (
            ("a story she hadn't read", lambda story: self.mark_read(self.rosa, story), self.column),
            ("a team story tomas read first", lambda story: self.mark_read(self.rosa, story), None),
            ("an app's queued reads", lambda story: self.read_queued([story]), self.column),
        )

        def read_by_rosa(story):
            readers = reads.team_reads(self.team.pk, [story.story_hash])[story.story_hash]
            return story.story_hash in self.read_set(self.rosa) or self.rosa.pk in [
                user_id for user_id, _ in readers
            ]

        for month, (way, send, site) in enumerate(ways, start=4):
            with self.subTest(way=way):
                story = self.story(site, way) if site else first_read
                self.pin_clock(utc_time(year, month, 10))
                before = self.readers()
                # apps/team/test_active_teammates.py: the database fails between the seat's write and the reader's.
                with patch.object(
                    TeamMonthlyReader.objects,
                    "bulk_create",
                    side_effect=DatabaseError("the database went away"),
                ):
                    with self.assertRaises(DatabaseError):
                        send(story)
                self.assertEqual(self.readers(), before)
                self.assertFalse(read_by_rosa(story))

                send(story)

                self.assertEqual(self.readers(), before + [(utc_time(year, month, 1), "rosa")])
                self.assertTrue(read_by_rosa(story))

    def test_marking_a_site_a_folder_or_everything_read_or_a_read_story_again_makes_nobody_active(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 2, 10))
        fair, column = self.story(self.harbor, "Harbor fair"), self.story(self.column, "Column")
        dredging, notice = self.story(self.harbor, "Harbor dredging"), self.story(
            self.harbor, "Harbor notice", 2
        )
        self.mark_read(self.rosa, fair, column)
        self.assertEqual(self.readers(), [(utc_time(year, 2, 1), "rosa")])

        self.pin_clock(utc_time(year, 3, 10))
        # apps/team/test_active_teammates.py: her app sends what she read in February again, a team story and one of
        # her own, and then a group of a list in relevance order is marked read as one.
        self.mark_read(self.rosa, fair, column)
        self.reader_post(
            self.rosa, "mark_story_hashes_as_read", story_hash=[dredging.story_hash], team_bulk=1
        )
        three_days_ago = int(time.time()) - 3 * 24 * 60 * 60
        for marking in (
            {"feed_id": [self.harbor.pk], "cutoff_timestamp": three_days_ago, "direction": "newer"},
            {"feed_id": [self.column.pk]},
            {"feed_id": [self.harbor.pk, self.city.pk]},
        ):
            self.reader_post(self.rosa, "mark_feed_as_read", **marking)
        self.reader_post(self.rosa, "mark_all_as_read")

        self.assertEqual(self.readers(), [(utc_time(year, 2, 1), "rosa")])
        # apps/team/test_active_teammates.py: the mark of the stories newer than three days ago read the notice one by
        # one, for the team.
        self.assertEqual(
            self.read_set(self.owner, self.harbor), {fair.story_hash, dredging.story_hash, notice.story_hash}
        )

    def test_a_teammate_reading_a_team_story_another_read_first_is_active_and_the_owner_never_is(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 5, 20))
        fair, notice = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor notice")

        self.mark_read(self.tomas, fair)
        # apps/team/test_active_teammates.py: the team has read it, and rosa reads it now too.
        self.mark_read(self.rosa, fair)
        self.mark_read(self.owner, notice)
        self.mark_read(self.owner, self.story(self.weather, "Owner's own"))

        may = utc_time(year, 5, 1)
        self.assertEqual(self.readers(), [(may, "rosa"), (may, "tomas")])

    def test_a_read_in_the_last_second_of_a_month_and_one_in_the_first_of_the_next_count_in_each_utc_month(
        self,
    ):
        year = self.common_year()
        february = utc_time(year, 2, 1)
        # apps/team/test_active_teammates.py: the server's clock and the owner's are 14 hours ahead of UTC, where the
        # last second of January is already February 1, and rosa's 11 hours behind, where the first of February is
        # still January 31.
        Profile.objects.filter(user=self.owner).update(timezone="Pacific/Kiritimati")
        Profile.objects.filter(user=self.rosa).update(timezone="Pacific/Pago_Pago")
        with self.settings(TIME_ZONE="Pacific/Kiritimati"):
            self.pin_clock(february - 1)
            self.mark_read(self.rosa, self.story(self.column, "Last of January"))
            self.pin_clock(february + 1)
            self.mark_read(self.rosa, self.story(self.column, "First of February"))

            self.assertEqual(self.readers(), [(utc_time(year, 1, 1), "rosa"), (february, "rosa")])
            self.assertEqual(self.first_read_dates(), [february - 1, february + 1])

    def test_a_teammate_who_reads_leaves_and_comes_back_in_a_month_is_one_of_its_readers_from_their_first_read(
        self,
    ):
        year = self.common_year()
        self.pin_clock(utc_time(year, 3, 10))
        self.mark_read(self.rosa, self.story(self.column, "Column"))
        self.pin_clock(utc_time(year, 3, 12))
        self.leave(self.rosa)
        self.assertEqual(self.readers(), [(utc_time(year, 3, 1), "rosa")])

        self.pin_clock(utc_time(year, 3, 14))
        self.join(self.rosa)
        self.mark_read(self.rosa, self.story(self.column, "Essay"))

        self.assertEqual(self.readers(), [(utc_time(year, 3, 1), "rosa")])
        self.assertEqual(self.first_read_dates(), [utc_time(year, 3, 10)])

    def test_nobody_reading_while_their_team_has_lapsed_is_active_until_it_comes_back(self):
        year = self.common_year()
        # apps/team/test_active_teammates.py: noor pays for Premium Pro on her own, which she keeps through the lapse.
        noor = self.reader("noor", "pro", premium_expire=self.now + self.days(30))
        self.join(noor)
        self.own_folders(noor, [self.column.pk])
        self.pin_clock(utc_time(year, 6, 5))
        self.committed(deactivate_team, self.team)

        self.mark_read(noor, self.story(self.column, "Read while lapsed"))
        self.assertEqual(self.readers(), [])

        self.pin_clock(utc_time(year, 6, 8))
        self.committed(activate_team, self.team)
        self.mark_read(noor, self.story(self.column, "Read once back"))
        self.assertEqual(self.readers(), [(utc_time(year, 6, 1), "noor")])

    def test_a_teammate_who_reads_and_deletes_their_account_stays_active_and_their_seat_ends_then(self):
        year = self.common_year()
        rosa_id = self.rosa.pk
        self.addCleanup(self.r.delete, "RS:%s" % rosa_id, "lRS:%s" % rosa_id)
        self.rosa.set_password("harbor-pass")
        self.rosa.save()
        self.pin_clock(utc_time(year, 4, 2))
        self.mark_read(self.rosa, self.story(self.column, "Column"))

        self.pin_clock(utc_time(year, 4, 9))
        deleted = self.client_for(self.rosa).post(
            "/profile/delete_account", {"password": "harbor-pass", "confirm": "Delete"}
        )

        self.assertEqual(deleted.status_code, 302)
        self.assertFalse(TeamMember.objects.filter(user_id=rosa_id).exists())
        self.assertEqual(self.readers(), [(utc_time(year, 4, 1), "rosa")])
        self.assertEqual(
            [
                int(months.as_unix(end_date)) if end_date else None
                for end_date in TeamSeatStint.objects.filter(team=self.team, user_id=rosa_id).values_list(
                    "end_date", flat=True
                )
            ],
            [utc_time(year, 4, 9)],
        )

    def test_a_read_costs_the_owner_nothing_more_and_a_teammate_two_writes_on_their_first_read_of_a_month(
        self,
    ):
        """Each read is one story by mark_story_hashes_as_read after a first that fills the request's caches, as
        apps/team/test_reading.py Test_ReadingCost measures. (SQL queries, Redis commands), measured on a104ac7195,
        before reads were recorded: a teammate's first read of a month adds the two writes and the savepoint around
        them, and nothing else does."""
        year = self.common_year()
        stories = [self.story(self.harbor, "Harbor %s" % number) for number in range(8)]
        columns = [self.story(self.column, "Column %s" % number) for number in range(4)]
        # apps/team/test_active_teammates.py: team story includes the 1 live presence touch (apps/team/presence.py
        # touch_on_read) added alongside hourly read counting in FIRST_READ_AND_COUNT_SCRIPT, plus 2 Timeless Reads
        # Redis commands (SREM TLRS + SMISMEMBER TL:known in RUserStory.mark_read / _persist_timeless_reads).
        before = {"team story": (10, 23), "own story": (10, 17)}
        measured = {}

        def read(name, user, story):
            sql, commands = self.record(
                user, "/reader/mark_story_hashes_as_read", {"story_hash": [story.story_hash]}, method="post"
            )
            writes = [write for query in sql for write in FIRST_READ_WRITES if write in query]
            measured[name] = ((len(sql), len(commands)), writes)

        self.pin_clock(utc_time(year, 3, 15, 12))
        read("owner fills caches", self.owner, stories[0])
        read("owner, a later read", self.owner, stories[1])
        read("teammate fills caches", self.rosa, stories[2])
        read("teammate, a later read", self.rosa, stories[3])
        read("teammate, a later read of her own", self.rosa, columns[0])
        self.pin_clock(utc_time(year, 4, 15, 12))
        read("owner, a first read of a month", self.owner, stories[4])
        read("teammate, a first read of a month", self.rosa, stories[5])
        read("teammate, a later read again", self.rosa, stories[6])
        self.pin_clock(utc_time(year, 5, 15, 12))
        read("teammate, a first read of a month of her own", self.rosa, columns[1])

        # apps/team/test_active_teammates.py: the two writes, and the savepoint their transaction opens and releases
        # inside the one each test runs in.
        first_read_cost = len(FIRST_READ_WRITES) + 2
        for name, (cost, writes) in (
            ("owner, a later read", (before["team story"], [])),
            ("owner, a first read of a month", (before["team story"], [])),
            ("teammate, a later read", (before["team story"], [])),
            ("teammate, a later read again", (before["team story"], [])),
            ("teammate, a later read of her own", (before["own story"], [])),
            (
                "teammate, a first read of a month",
                (
                    (before["team story"][0] + first_read_cost, before["team story"][1]),
                    list(FIRST_READ_WRITES),
                ),
            ),
            (
                "teammate, a first read of a month of her own",
                ((before["own story"][0] + first_read_cost, before["own story"][1]), list(FIRST_READ_WRITES)),
            ),
        ):
            with self.subTest(read=name):
                self.assertEqual(measured[name], (cost, writes))

    def test_a_read_sent_by_site_looks_its_stories_up_only_when_it_could_be_a_teammates_first_read_of_a_month(
        self,
    ):
        """Each read is one story by mark_feed_stories_as_read, which an app sends whether or not the story was read
        already, after a first that fills the request's caches. (SQL queries, Redis commands), measured on
        daa5b41824, before the stories were looked up: an owner and a teammate's later reads cost what they did. A
        teammate's first read of a month adds the two writes and their savepoint, and one round trip that asks
        whether the story is new to them, two commands for a story of their own and three for a team story; a story
        sent again while their month is unrecorded adds only that round trip."""
        year = self.common_year()
        stories = [self.story(self.harbor, "Harbor %s" % number) for number in range(8)]
        columns = [self.story(self.column, "Column %s" % number) for number in range(4)]
        # apps/team/test_active_teammates.py: team reads include the 1 live presence touch (apps/team/presence.py
        # touch_on_read) added alongside hourly read counting in FIRST_READ_AND_COUNT_SCRIPT, plus 2 Timeless Reads
        # Redis commands (SREM TLRS + SMISMEMBER TL:known in RUserStory.mark_read / _persist_timeless_reads).
        before = {"owner": (10, 20), "team story": (9, 20), "own story": (10, 14)}
        looked_up = {"team story": 3, "own story": 2}
        measured = {}

        def read(name, user, story):
            sql, commands = self.record(
                user,
                "/reader/mark_feed_stories_as_read",
                {"feeds_stories": json.encode(self.by_site([story]))},
                method="post",
            )
            writes = [write for query in sql for write in FIRST_READ_WRITES if write in query]
            measured[name] = ((len(sql), len(commands)), writes)

        self.pin_clock(utc_time(year, 3, 15, 12))
        read("owner fills caches", self.owner, stories[0])
        read("owner, a later read", self.owner, stories[1])
        read("teammate fills caches", self.rosa, stories[2])
        read("teammate, a later read", self.rosa, stories[3])
        # apps/team/test_active_teammates.py: and flags her own site for a recount, which no later read does again.
        read("teammate fills caches of her own", self.rosa, columns[2])
        read("teammate, a later read of her own", self.rosa, columns[0])
        self.pin_clock(utc_time(year, 4, 15, 12))
        read("owner, a first read of a month", self.owner, stories[4])
        read("teammate, a story read already sent again", self.rosa, stories[3])
        read("teammate, a first read of a month", self.rosa, stories[5])
        self.pin_clock(utc_time(year, 5, 15, 12))
        read("teammate, a first read of a month of her own", self.rosa, columns[1])

        first_read_sql = len(FIRST_READ_WRITES) + 2
        for name, (cost, writes) in (
            ("owner, a later read", (before["owner"], [])),
            ("owner, a first read of a month", (before["owner"], [])),
            ("teammate, a later read", (before["team story"], [])),
            ("teammate, a later read of her own", (before["own story"], [])),
            (
                "teammate, a story read already sent again",
                ((before["team story"][0], before["team story"][1] + looked_up["team story"]), []),
            ),
            (
                "teammate, a first read of a month",
                (
                    (
                        before["team story"][0] + first_read_sql,
                        before["team story"][1] + looked_up["team story"],
                    ),
                    list(FIRST_READ_WRITES),
                ),
            ),
            (
                "teammate, a first read of a month of her own",
                (
                    (
                        before["own story"][0] + first_read_sql,
                        before["own story"][1] + looked_up["own story"],
                    ),
                    list(FIRST_READ_WRITES),
                ),
            ),
        ):
            with self.subTest(read=name):
                self.assertEqual(measured[name], (cost, writes))


class Test_ActiveTeammatesOfABoughtTeam(ActiveTeammatesMixin, TeamStripeMixin, TestCase):
    def test_a_teammate_reading_before_and_after_a_hand_over_is_active_in_each_owners_span(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 4, 3, 12))
        owner = self.reader("deskowner")
        self.buy_team(owner)
        heir, team = self.heir_of(owner)
        deskhand = self.reader("deskhand")
        self.join(deskhand, self.join_link_token(team, owner))
        for user in (owner, heir, deskhand):
            self.follow(user, self.column)

        def everyone_reads(day):
            self.pin_clock(utc_time(year, 4, day))
            for user in (owner, heir, deskhand):
                self.mark_read(user, self.story(self.column, "%s on the %s" % (user.username, day)))

        everyone_reads(10)
        self.pin_clock(utc_time(year, 4, 20))
        self.buy_team(heir)
        self.assertEqual(self.owned_team(heir).pk, team.pk)
        everyone_reads(25)

        # apps/team/test_active_teammates.py: the first span runs from the purchase, and the second from the hand
        # over, where the new owner's subscription began billing the team. Neither owner is a reader of the span their
        # own subscription pays for, and the old owner, a manager now, reads in the new owner's.
        first, second = utc_time(year, 4, 3, 12), utc_time(year, 4, 20)
        self.assertEqual(
            self.readers(team),
            [(first, "deskhand"), (first, "heir"), (second, "deskhand"), (second, "deskowner")],
        )


class Test_ActiveTeammatesAtOnce(ActiveTeammatesMixin, TransactionTestCase):
    def test_two_first_reads_of_a_month_at_once_make_one_reader_and_both_reads(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 7, 15))
        column, essay = self.story(self.column, "Column"), self.story(self.column, "Essay")
        seat = TeamMember.objects.filter(team=self.team, user=self.rosa)

        # apps/team/test_active_teammates.py: one read holds her seat's row while it records her, and the other,
        # which read her seat before that committed, has to wait for it.
        first, second = self.while_held(
            lambda: seat.select_for_update().get(),
            lambda: self.reader_post(self.rosa, "mark_story_hashes_as_read", story_hash=[essay.story_hash]),
            lambda: self.reader_post(self.rosa, "mark_story_hashes_as_read", story_hash=[column.story_hash]),
        )

        self.assertEqual((first["code"], second["code"]), (1, 1))
        self.assertEqual(self.readers(), [(utc_time(year, 7, 1), "rosa")])
        self.assertEqual(self.read_set(self.rosa, self.column), {column.story_hash, essay.story_hash})

    def test_an_account_deleted_while_its_lapsed_team_comes_back_holds_no_seat_time_after_the_deletion(self):
        year = self.common_year()
        self.pin_clock(utc_time(year, 8, 10))
        self.committed(deactivate_team, self.team)
        rosa_id = self.rosa.pk
        self.rosa.set_password("harbor-pass")
        self.rosa.save()
        revivals, revived, waited = [], [], []

        def revive_in_another_request():
            try:
                activate_team(Team.objects.get(pk=self.team.pk))
                revived.append(True)
            finally:
                connection.close()

        delete = User.delete

        def delete_while_the_team_comes_back(user, *args, **kwargs):
            """apps/team/test_active_teammates.py: the team's payment lands in another request after the deletion found
            rosa's teams and before it deletes her account."""
            if user.pk == rosa_id:
                revivals.append(threading.Thread(target=revive_in_another_request))
                revivals[-1].start()
                revivals[-1].join(timeout=1)
                waited.append(revivals[-1].is_alive())
            return delete(user, *args, **kwargs)

        with patch.object(User, "delete", delete_while_the_team_comes_back):
            deleted = self.client_for(self.rosa).post(
                "/profile/delete_account", {"password": "harbor-pass", "confirm": "Delete"}
            )
        for revival in revivals:
            revival.join(timeout=10)

        self.assertEqual(deleted.status_code, 302)
        # apps/team/test_active_teammates.py: the revival waited for the deletion to commit, and then came about.
        self.assertEqual((waited, revived), ([True], [True]))
        self.assertFalse(User.objects.filter(pk=rosa_id).exists())
        self.assertEqual(
            set(
                TeamSeatStint.objects.filter(team=self.team, end_date=None).values_list("user_id", flat=True)
            ),
            {self.owner.pk, self.marta.pk, self.tomas.pk},
        )

    def test_a_share_saved_when_its_month_did_not_commit_records_the_month_when_it_is_sent_again(self):
        self.set_up_ways_of_reading()
        # apps/team/test_active_teammates.py: shares are dated by the real clock, so team billing's stays in this month.
        self.pin_clock(self.mid_month())
        month = months.month_start(self.billing_clock)
        database = connections[DEFAULT_DB_ALIAS]
        for way, user, share in (
            ("the bookmarklet", self.rosa, lambda: self.share_by_bookmarklet("pier-lights")),
            ("IFTTT", self.tomas, lambda: self.share_by_ifttt("ferry-times", user=self.tomas)),
        ):
            with self.subTest(way=way):
                before = self.readers()
                # apps/team/test_active_teammates.py: the database fails to commit the month's record after the share
                # is saved.
                with patch.object(database, "commit", side_effect=DatabaseError("the commit failed")):
                    with self.assertRaises(DatabaseError):
                        share()
                self.assertEqual(self.readers(), before)
                self.assertEqual(MSharedStory.objects(user_id=user.pk).count(), 1)

                share()

                self.assertEqual(self.readers(), sorted(before + [(month, user.username)]))
                self.assertEqual(MSharedStory.objects(user_id=user.pk).count(), 1)
