"""Who on a team read in each span of its billing (apps/team/accounts.py note_reading, apps/team/models.py
TeamMonthlyReader): a teammate who reads a story while on the team, on its sites or their own, any way they read it,
is one of the span's readers once, kept when they leave or delete their account. Marking a whole site, a folder or
everything read is no reading, nor is a story sent again that was read already, and the owner, who pays for the span,
is never one of its readers. A read costs an account on no team and a team's owner nothing more, and a teammate two
writes on their first read of a span (apps/team/test_marking.py holds what an account on no team runs)."""

import datetime
import time

import redis
from django.conf import settings
from django.test import TestCase, TransactionTestCase

from apps.archive_extension.models import MArchivedStory
from apps.profile.models import Profile
from apps.rss_feeds.models import Feed
from apps.social.models import MSharedStory, MSocialProfile, MSocialSubscription
from apps.team import months
from apps.team.grants import activate_team, deactivate_team
from apps.team.models import TeamMember, TeamMonthlyReader, TeamSeatStint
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


class Test_ActiveTeammates(ActiveTeammatesMixin, TestCase):
    def test_a_teammate_is_active_in_a_month_they_read_one_story_in_whichever_way_they_read_it(self):
        # apps/team/test_active_teammates.py: these are Celery's shared task proxies, which the test loader would set
        # Celery up by inspecting were they imported with the module.
        from apps.archive_extension.tasks import (
            categorize_archives,
            index_archive_for_search,
        )

        self.patch(index_archive_for_search, "delay")
        self.patch(categorize_archives, "delay")
        self.patch(Feed, "get_feed_from_url", return_value=self.column)
        self.addCleanup(lambda: MSocialSubscription.objects(user_id=self.rosa.pk).delete())
        self.addCleanup(lambda: MSharedStory.objects(user_id__in=[self.rosa.pk, self.tomas.pk]).delete())
        self.addCleanup(lambda: MArchivedStory.objects(user_id=self.rosa.pk).delete())
        social = redis.Redis(connection_pool=settings.REDIS_POOL)
        social.sadd("F:%s:F" % self.rosa.pk, self.marta.pk)
        MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.marta.pk)
        year = self.common_year()

        def column_story(title):
            return self.story(self.column, title)

        def blurblog(story):
            """marta shared the story on her blurblog, which rosa follows."""
            social.sadd("S:%s" % story.story_hash, self.marta.pk)
            self.reader_post(
                self.rosa,
                "mark_social_stories_as_read",
                users_feeds_stories=json.encode(
                    {str(self.marta.pk): {str(self.column.pk): [story.story_hash]}}
                ),
            )

        def unfollowed_blurblog(story):
            """tomas shared the story on his blurblog, which rosa doesn't follow."""
            MSharedStory.objects.insert(
                MSharedStory(
                    user_id=self.tomas.pk,
                    story_feed_id=self.column.pk,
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
                    {str(self.tomas.pk): {str(self.column.pk): [story.story_guid]}}
                ),
            )

        def own_blurblog(followed):
            """Whether rosa follows her own blurblog, which a share is read through once she does, as her blurblog
            profile makes her when it is made (apps/social/models.py MSocialProfile.save)."""
            MSocialProfile.get_user(self.rosa.pk)
            own = MSocialSubscription.objects(user_id=self.rosa.pk, subscription_user_id=self.rosa.pk)
            if not followed:
                own.delete()
            elif not own.first():
                MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=self.rosa.pk)

        def ifttt(title):
            self.ifttt(
                self.rosa,
                "actions/share-story",
                actionFields={
                    "story_url": "https://column.example/%s" % title,
                    "story_title": title,
                    "story_content": title,
                },
            )

        def bookmarklet(title):
            response = self.client_for(self.rosa).post(
                "/api/share_story",
                {
                    "story_url": "https://column.example/%s" % title,
                    "title": title,
                    "content": title,
                    "feed_id": self.column.pk,
                },
            )
            self.assertEqual(response.status_code, 200)

        def archive_extension(story):
            visited = self.client_for(self.rosa).post(
                "/api/archive/ingest",
                {"url": story.story_permalink, "title": story.story_title, "content": story.story_title},
            )
            self.assertEqual(json.decode(visited.content)["matched_story_hash"], story.story_hash)

        ways = (
            (
                "a team story, from the web or the apps",
                lambda: self.mark_read(self.rosa, self.story(self.harbor, "Fair")),
            ),
            ("a story of her own", lambda: self.mark_read(self.rosa, column_story("Column"))),
            (
                "an older app's one story",
                lambda: self.reader_post(
                    self.rosa,
                    "mark_story_as_read",
                    feed_id=self.column.pk,
                    story_id=[column_story("Old").story_hash],
                ),
            ),
            (
                "an app's queued reads",
                lambda: self.reader_post(
                    self.rosa,
                    "mark_feed_stories_as_read",
                    feeds_stories=json.encode({str(self.column.pk): [column_story("Queued").story_hash]}),
                ),
            ),
            ("a blurblog she follows", lambda: blurblog(column_story("Shared"))),
            ("a blurblog she doesn't follow", lambda: unfollowed_blurblog(column_story("Passed on"))),
            ("IFTTT", lambda: (own_blurblog(False), ifttt("ifttt"))),
            ("the bookmarklet", lambda: (own_blurblog(False), bookmarklet("bookmarklet"))),
            ("the archive extension", lambda: archive_extension(column_story("Visited"))),
            ("IFTTT, through her own blurblog", lambda: (own_blurblog(True), ifttt("ifttt-again"))),
            ("the bookmarklet, through her own blurblog", lambda: (own_blurblog(True), bookmarklet("again"))),
        )
        # apps/team/test_active_teammates.py: each way is her one read of a month of its own, so a way that misses
        # leaves its month without her.
        for month, (way, read) in enumerate(ways, start=1):
            with self.subTest(way=way):
                self.pin_clock(utc_time(year, month, 15, 12))
                before = self.readers()
                read()
                self.assertEqual(self.readers(), before + [(utc_time(year, month, 1), "rosa")])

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
        before = {"team story": (10, 20), "own story": (10, 15)}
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
