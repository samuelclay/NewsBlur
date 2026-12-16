"""Time to first read for each team folder (apps/team/folder_days.py): the hourly task counts each day of the owner's
time zone two days after it, from when each story came in to its first read by anyone on the team, and Coverage and a
folder's trend show it to the people who see the folder.

Ways this can fail, listed before the code:
- a story is timed from the date its site gave it rather than from when NewsBlur received it;
- a story cleared by a mark as read counts as read;
- a personal folder's reading is counted, there or in a shared folder above it;
- a folder counts a story of a site that isn't in it;
- a read made 23 hours after a story came in is missed or put in the wrong bucket;
- a site in two folders of one tree counts twice in the tree's figure;
- the day is the server's or UTC's rather than the owner's;
- a teammate who doesn't get a folder inside one reads its tree figure, in Coverage or in its trend;
- a day counted again changes its rows;
- four days missed leave a hole, or ten days missed are counted past the last seven;
- rows older than 400 days stay;
- Coverage queries the rows of a team never counted;
- the trend answers for a folder the person doesn't see;
- a team is queued before its owner's 3 AM two days after its last counted day, or not after it;
- Coverage's median, its callout past four hours, or a read receipts assignee's own median is wrong;
- a count's queries grow with the team, or it reads the read records of a site the team records no reads of."""

import datetime
import os
import struct
from unittest.mock import patch

import pytz
import redis
from bson.objectid import ObjectId
from django.test import TestCase

from apps.profile.models import Profile
from apps.rss_feeds.models import MStory
from apps.team import folder_days, reads
from apps.team.models import Team, TeamFolderDay
from apps.team.test_coverage import CoverageMixin
from apps.team.test_folders import PERSONAL, RECEIPTS

# apps/team/test_team_folder_days.py: the owner's time zone, twelve or thirteen hours ahead of the servers' UTC, so a
# morning there is the day before in UTC.
OWNER_ZONE = "Pacific/Auckland"
MINUTE = 60
HOUR = 60 * MINUTE
DAY = datetime.timedelta(days=1)


class FolderDaysMixin(CoverageMixin):
    """apps/team/test_team_folder_days.py: Harbor Dispatch as CoverageMixin has it, its owner in Auckland. The clock
    the count reads is noon of the owner's today, so the day two days back (self.day) is the last one due, and the
    team has counted every day before it."""

    def setUp(self):
        super().setUp()
        Profile.objects.filter(user=self.owner).update(timezone=OWNER_ZONE)
        self.zone = pytz.timezone(OWNER_ZONE)
        self.today = datetime.datetime.now(self.zone).date()
        self.day = self.today - 2 * DAY
        self.count_clock = self.patch(folder_days, "now_unix", return_value=self.local(self.today, 12))
        self.counted_through(self.day - DAY)

    def local(self, day, hour, minute=0):
        """The Unix time of a moment on the owner's clock."""
        return int(
            self.zone.localize(datetime.datetime.combine(day, datetime.time(hour, minute))).timestamp()
        )

    def counted_through(self, day):
        Team.objects.filter(pk=self.team.pk).update(folder_days_through=day)

    def arrive(self, feed, title, came_in, dated=None):
        """A story NewsBlur received at came_in, its Mongo id made then, which its site dated at dated."""
        dated = came_in if dated is None else dated
        story = MStory(
            id=ObjectId(struct.pack(">I", came_in) + os.urandom(8)),
            story_feed_id=feed.pk,
            story_date=datetime.datetime.fromtimestamp(dated),
            story_title=title,
            story_content=title,
            story_guid="%s-%s" % (feed.pk, title),
            story_permalink="https://%s.example/%s" % (feed.feed_title, title.replace(" ", "-")),
        )
        story.save()
        self.r.zadd("zF:%s" % feed.pk, {story.story_hash: dated})
        return story

    def count(self):
        from apps.team.tasks import CountTeamFolderDays

        CountTeamFolderDays(team_id=self.team.pk)

    def row(self, folder, day=None):
        """(own, tree) of the folder's day."""
        return (
            TeamFolderDay.objects.filter(team_folder=folder, day=day or self.day)
            .values_list("own", "tree")
            .first()
        )

    def trend(self, user, folder):
        return self.get(user, "coverage/trend", team_id=self.team.pk, folder_id=folder.pk)


class Test_TeamFolderDays(FolderDaysMixin, TestCase):
    def test_a_story_waits_from_when_newsblur_received_it_not_from_the_date_its_site_gave_it(self):
        # apps/team/test_team_folder_days.py: dated two days before the counted day, as a rarely fetched or backdated
        # site's story is, alongside an older story that actually came in two days earlier and must stay out.
        talks = self.arrive(
            self.dock, "Dock talks", self.local(self.day, 10), dated=self.local(self.day - 2 * DAY, 10)
        )
        self.arrive(
            self.dock,
            "Earlier memo",
            self.local(self.day - 2 * DAY, 10),
            dated=self.local(self.day - 2 * DAY, 10),
        )
        self.read_at(self.local(self.day, 10, 30), self.rosa, talks)

        self.count()

        own, _ = self.row(self.labor)
        self.assertEqual((own["in"], own["read"], own["seconds"]), (1, 1, 30 * MINUTE))

    def test_a_story_cleared_by_a_mark_as_read_counts_as_never_read(self):
        strike = self.arrive(self.dock, "Dock strike", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9, 30), self.rosa, strike)
        self.arrive(self.dock, "Dock talks", self.local(self.day, 10))
        self.clock.time.return_value = self.local(self.day, 18)
        marked = self.reader_post(self.marta, "mark_feed_as_read", feed_id=[self.dock.pk])
        self.assertIn("team_undo_id", marked)

        self.count()

        own, _ = self.row(self.labor)
        self.assertEqual(
            (own["in"], own["read"], own["first"], own["reads"]),
            (2, 1, {str(self.rosa.pk): 1}, {str(self.rosa.pk): 1}),
        )

    def test_a_read_made_23_hours_after_a_story_came_in_counts_among_those_within_24_hours(self):
        strike = self.arrive(self.dock, "Dock strike", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9) + 23 * HOUR, self.rosa, strike)
        self.read_at(self.local(self.day, 9) + 25 * HOUR, self.tomas, strike)

        self.count()

        own, _ = self.row(self.labor)
        self.assertEqual(
            (own["read"], own["within"], own["seconds"], own["first"]),
            (1, [0, 0, 0, 0, 0, 0, 0, 0, 1, 0], 23 * HOUR, {str(self.rosa.pk): 1}),
        )
        self.assertEqual(own["reads"], {str(self.rosa.pk): 1, str(self.tomas.pk): 1})

    def test_a_personal_folder_counts_what_came_in_and_nothing_of_its_reading(self):
        schools = self.site("schools")
        schools_folder = self.team_folder(
            "Schools", read_mode=PERSONAL, feeds=[schools], assigned=[self.rosa]
        )
        lunch = self.arrive(schools, "School lunch", self.local(self.day, 9))
        # apps/team/test_team_folder_days.py: a read the team recorded while the folder was shared.
        pipeline = self.r.pipeline()
        reads.write_team_reads(
            pipeline,
            self.team.pk,
            self.rosa.pk,
            [lunch.story_hash],
            last_read=False,
            now=self.local(self.day, 10),
        )
        pipeline.execute()
        fair = self.arrive(self.harbor, "Harbor fair", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9, 10), self.tomas, fair)

        self.count()

        own, tree = self.row(schools_folder)
        self.assertEqual(own, tree)
        self.assertEqual(
            (own["in"], own["read"], own["within"], own["first"], own["reads"]), (1, 0, [0] * 10, {}, {})
        )
        # apps/team/test_team_folder_days.py: the team's top level folder holds Schools, and counts only harbor's story.
        _, root_tree = self.row(self.root)
        self.assertEqual(
            (root_tree["in"], root_tree["read"], root_tree["reads"]), (1, 1, {str(self.tomas.pk): 1})
        )

    def test_a_folders_own_figure_counts_only_the_sites_in_it(self):
        for feed, title, reader in (
            (self.port, "Port fees", self.rosa),
            (self.dock, "Dock strike", self.tomas),
            (self.rival, "Rival scoop", self.marta),
        ):
            self.read_at(
                self.local(self.day, 9, 10), reader, self.arrive(feed, title, self.local(self.day, 9))
            )

        self.count()

        port_own, port_tree = self.row(self.port_folder)
        self.assertEqual((port_own["in"], port_own["reads"]), (1, {str(self.rosa.pk): 1}))
        # apps/team/test_team_folder_days.py: Labor, inside Port, holds dock.
        self.assertEqual(port_tree["in"], 2)
        self.assertIsNone(self.row(self.city_hall))
        self.assertEqual(self.row(self.competitors)[0]["reads"], {str(self.marta.pk): 1})

    def test_a_site_in_two_folders_of_one_tree_counts_once_in_its_tree(self):
        # apps/team/test_team_folder_days.py: city is in Port, in Labor inside it, and in City Hall.
        vote = self.arrive(self.city, "Council vote", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9, 10), self.rosa, vote)

        self.count()

        port_own, port_tree = self.row(self.port_folder)
        labor_own, _ = self.row(self.labor)
        _, root_tree = self.row(self.root)
        self.assertEqual(
            (port_own["in"], labor_own["in"], port_tree["in"], port_tree["read"], root_tree["in"]),
            (1, 1, 1, 1, 1),
        )

    def test_a_day_is_the_owners_day_however_far_their_time_zone_is_from_the_servers(self):
        # apps/team/test_team_folder_days.py: 9 AM in Auckland is the evening before in UTC, 10 PM the same day.
        self.arrive(self.city, "Council breakfast", self.local(self.day, 9))
        self.arrive(self.city, "Council dinner", self.local(self.day, 22))

        self.count()

        self.assertEqual(
            {
                day: own["in"]
                for day, own in TeamFolderDay.objects.filter(team_folder=self.city_hall).values_list(
                    "day", "own"
                )
            },
            {self.day: 2},
        )
        self.assertEqual(Team.objects.get(pk=self.team.pk).folder_days_through, self.day)

    def test_a_day_counted_again_keeps_its_rows_as_they_were(self):
        vote = self.arrive(self.city, "Council vote", self.local(self.day, 9))
        recess = self.arrive(self.city, "Council recess", self.local(self.day, 10))
        self.read_at(self.local(self.day, 9, 20), self.rosa, vote)
        self.count()
        counted = list(
            TeamFolderDay.objects.filter(team=self.team).order_by("pk").values_list("pk", "own", "tree")
        )

        # apps/team/test_team_folder_days.py: a story read since, and the day counted again.
        self.read_at(self.local(self.today, 11), self.tomas, recess)
        self.counted_through(self.day - DAY)
        self.count()

        self.assertEqual(
            list(
                TeamFolderDay.objects.filter(team=self.team).order_by("pk").values_list("pk", "own", "tree")
            ),
            counted,
        )
        self.assertEqual(Team.objects.get(pk=self.team.pk).folder_days_through, self.day)

    def test_four_days_missed_are_all_counted_and_of_ten_only_the_last_seven(self):
        for back in range(10):
            self.arrive(self.city, "Council %s" % back, self.local(self.day - back * DAY, 12))

        def counted_days(through):
            TeamFolderDay.objects.filter(team=self.team).delete()
            self.counted_through(through)
            self.count()
            return sorted(
                TeamFolderDay.objects.filter(team_folder=self.city_hall).values_list("day", flat=True)
            )

        self.assertEqual(counted_days(self.day - 4 * DAY), [self.day - back * DAY for back in (3, 2, 1, 0)])
        self.assertEqual(Team.objects.get(pk=self.team.pk).folder_days_through, self.day)
        self.assertEqual(
            counted_days(self.day - 10 * DAY), [self.day - back * DAY for back in range(6, -1, -1)]
        )
        # apps/team/test_team_folder_days.py: a team never counted starts at the day it was made.
        Team.objects.filter(pk=self.team.pk).update(
            created_date=datetime.datetime.fromtimestamp(self.local(self.day - DAY, 8))
        )
        self.assertEqual(counted_days(None), [self.day - DAY, self.day])

    def test_rows_older_than_400_days_are_deleted_by_the_count(self):
        for back in (410, 390):
            TeamFolderDay.objects.create(
                team=self.team, team_folder=self.city_hall, day=self.today - back * DAY, own={}, tree={}
            )

        self.count()

        self.assertEqual(
            list(TeamFolderDay.objects.filter(team=self.team).values_list("day", flat=True)),
            [self.today - 390 * DAY],
        )

    def test_a_team_is_queued_once_its_owners_clock_passes_3_am_two_days_after_its_last_counted_day(self):
        from apps.team.tasks import CountTeamFolderDays, TeamFolderDays

        queued = self.patch(CountTeamFolderDays, "delay")

        def queued_at(hour, through):
            queued.reset_mock()
            self.counted_through(through)
            self.count_clock.return_value = self.local(self.today, hour)
            TeamFolderDays()
            return [call[1]["team_id"] for call in queued.call_args_list]

        self.assertEqual(queued_at(2, self.today - 3 * DAY), [])
        self.assertEqual(queued_at(4, self.today - 3 * DAY), [self.team.pk])
        self.assertEqual(queued_at(4, self.today - 2 * DAY), [])
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
        self.assertEqual(queued_at(4, self.today - 3 * DAY), [])


class Test_TeamFolderDaysInCoverage(FolderDaysMixin, TestCase):
    def test_coverage_gives_a_shared_folder_its_median_wait_and_calls_out_one_past_four_hours(self):
        vote = self.arrive(self.city, "Council vote", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9, 10), self.rosa, vote)
        transit = self.site("transit")
        self.team_folder("Transit", feeds=[transit])
        delays = self.arrive(transit, "Bus delays", self.local(self.day, 9))
        self.read_at(self.local(self.day, 15), self.tomas, delays)

        self.count()

        folders = self.folders(self.owner)
        self.assertEqual(
            (folders["City Hall"]["first_read"], folders["City Hall"]["slow"]),
            (
                {
                    "median_seconds": 10 * MINUTE,
                    "mean_seconds": 10 * MINUTE,
                    "in": 1,
                    "read": 1,
                    "within_hour": 1,
                },
                False,
            ),
        )
        self.assertEqual(
            (folders["Transit"]["first_read"], folders["Transit"]["slow"]),
            (
                {"median_seconds": 6 * HOUR, "mean_seconds": 6 * HOUR, "in": 1, "read": 1, "within_hour": 0},
                True,
            ),
        )

    def test_each_assignee_of_a_read_receipts_folder_has_their_own_time_to_first_read(self):
        wire = self.site("wire")
        wire_folder = self.team_folder("Wire", feeds=[wire], assigned=[self.rosa, self.tomas])
        answer = self.team_post(self.owner, "folders/read_mode", folder_id=wire_folder.pk, read_mode=RECEIPTS)
        self.assertEqual(answer["code"], 1, answer)
        flash = self.arrive(wire, "Wire flash", self.local(self.day, 9))
        self.read_at(self.local(self.day, 10), self.rosa, flash)
        self.read_at(self.local(self.day, 14), self.tomas, flash)

        self.count()

        wire_entry = self.folders(self.marta)["Wire"]
        self.assertEqual(
            {each["user_id"]: each["first_read"] for each in wire_entry["backlogs"]},
            {
                self.rosa.pk: {"median_seconds": 45 * MINUTE, "mean_seconds": HOUR, "read": 1},
                self.tomas.pk: {"median_seconds": 6 * HOUR, "mean_seconds": 5 * HOUR, "read": 1},
            },
        )
        self.assertNotIn("first_read", wire_entry)

    def test_a_teammate_who_does_not_get_a_folder_inside_one_reads_its_own_sites_figure(self):
        fees = self.arrive(self.port, "Port fees", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9, 10), self.rosa, fees)
        # apps/team/test_team_folder_days.py: Private, inside Port, is for marta and tomas, so rosa doesn't get it.
        memo = self.arrive(self.secret, "Secret memo", self.local(self.day, 9))
        self.read_at(self.local(self.day, 11), self.tomas, memo)

        self.count()

        def port_numbers(user):
            first_read = self.folders(user)["Port"]["first_read"]
            trend = self.trend(user, self.port_folder)
            self.assertEqual(
                (len(trend["weeks"]), trend["weeks"][-1]["end"], trend["through"]),
                (12, self.day.isoformat(), self.day.isoformat()),
            )
            last_week = trend["weeks"][-1]
            return (
                (first_read["in"], first_read["read"]),
                (last_week["in"], last_week["read"]),
                trend["whole"],
            )

        for user in (self.owner, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(port_numbers(user), ((2, 2), (2, 2), True))
        self.assertEqual(port_numbers(self.rosa), ((1, 1), (1, 1), False))

    def test_the_trend_refuses_a_folder_the_person_does_not_see_as_one_that_is_not_there(self):
        self.count()

        for folder in (self.private, self.competitors):
            with self.subTest(folder=folder.title):
                answer = self.trend(self.rosa, folder)
                self.assertEqual((answer["code"], answer.get("reason")), (-1, "not_found"))
        missing = self.get(self.rosa, "coverage/trend", team_id=self.team.pk, folder_id=999999999)
        self.assertEqual(missing["reason"], "not_found")
        self.assertEqual(self.trend(self.marta, self.competitors)["code"], 1)

    def test_coverage_reads_the_counted_days_in_one_query_and_none_for_a_team_never_counted(self):
        vote = self.arrive(self.city, "Council vote", self.local(self.day, 9))
        self.read_at(self.local(self.day, 9, 10), self.rosa, vote)

        def day_queries(user):
            with self.queries() as queries:
                folders = self.folders(user)
            return folders, [
                query["sql"] for query in queries.captured_queries if "team_teamfolderday" in query["sql"]
            ]

        self.counted_through(None)
        folders, never_counted = day_queries(self.rosa)
        self.assertEqual(never_counted, [])
        self.assertNotIn("first_read", folders["City Hall"])

        self.counted_through(self.day - DAY)
        self.count()
        folders, counted = day_queries(self.rosa)
        self.assertEqual(len(counted), 1)
        self.assertEqual(folders["City Hall"]["first_read"]["read"], 1)


class Test_TeamFolderDaysCost(FolderDaysMixin, TestCase):
    # apps/team/test_team_folder_days.py: a count's queries: the team with its owner's time zone, its folders, their
    # people and their sites, then under the team row lock (the lock, the folders still there, the rows, the last day
    # counted, inside the savepoint a test wraps a transaction in), and the rows past their days.
    QUERIES = 11

    def measure(self):
        """(SQL queries, Redis commands) of one count."""
        commands = []

        def counting(original):
            def call(*args, **kwargs):
                commands.append([str(arg) for arg in args[1:]])
                return original(*args, **kwargs)

            return call

        with patch.object(
            redis.Redis, "execute_command", counting(redis.Redis.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute_command", counting(redis.client.Pipeline.execute_command)
        ), self.queries() as queries:
            self.count()
        return [query["sql"] for query in queries.captured_queries], commands

    def test_a_count_costs_the_same_queries_however_large_the_team_and_one_command_per_site_and_recorded_story(
        self,
    ):
        schools = self.site("schools")
        self.team_folder("Schools", read_mode=PERSONAL, feeds=[schools])
        self.arrive(schools, "School lunch", self.local(self.day, 9))
        self.arrive(self.city, "Council vote", self.local(self.day, 9))
        self.arrive(self.dock, "Dock strike", self.local(self.day, 10))
        small_sql, small_commands = self.measure()

        for number in range(3):
            folder = self.team_folder("Beat %s" % number, parent=self.labor)
            sites = [self.site("beat-%s-%s" % (number, site)) for site in range(2)]
            self.add_sites(folder, *sites)
            self.arrive(sites[0], "Beat story %s" % number, self.local(self.day, 11))
        TeamFolderDay.objects.filter(team=self.team).delete()
        self.counted_through(self.day - DAY)
        large_sql, large_commands = self.measure()

        # apps/team/test_team_folder_days.py: harbor, city, gazette, port, dock, secret, rival and schools, and the
        # stories of the sites whose reads the team records, never schools'.
        self.assertEqual(
            sorted(command[0] for command in small_commands), ["HGETALL"] * 2 + ["ZRANGEBYSCORE"] * 8
        )
        self.assertEqual(
            sorted(command[0] for command in large_commands), ["HGETALL"] * 5 + ["ZRANGEBYSCORE"] * 14
        )
        self.assertEqual((len(small_sql), len(large_sql)), (self.QUERIES, self.QUERIES))
