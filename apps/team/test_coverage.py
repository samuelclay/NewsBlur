"""The team's coverage (apps/team/coverage.py): every teammate sees, for the team folders they can see, who is assigned,
how much is still to read, who last read in each and when, and the folders that need someone; any active teammate
sets how long a folder may go unread. Also what a read on a team site tells the open lists of everyone who reads it,
and the names of readers who have left the team in a story list."""

import datetime
import time
from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.db import connection, reset_queries
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.reader.models import UserSubscription
from apps.team import reads
from apps.team.coverage import set_stale_days
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
)
from apps.team.test_folders import PERSONAL
from apps.team.test_marking import MarkingMixin

DAY = 24 * 60 * 60


class CoverageMixin(MarkingMixin):
    """apps/team/test_coverage.py: Harbor Dispatch as MarkingMixin has it, harbor in the team's top level folder, City
    Hall (city) for everyone and Competitors (rival) for marta, a manager, and the owner, with more around it. Port holds
    port and city, and Labor inside it holds dock and city, so city is in three folders. Private, inside Port, is for
    marta and tomas, so rosa, a member like tomas, can't see it. gazette, in City Hall, is muted for the team. Every
    folder was made 30 days ago, and every count is set on the owner's subscriptions."""

    def setUp(self):
        super().setUp()
        self.port, self.dock, self.secret, self.gazette = (
            self.site(name) for name in ("port", "dock", "secret", "gazette")
        )
        self.add_sites(self.city_hall, self.gazette)
        self.port_folder = self.team_folder("Port", feeds=[self.port, self.city], assigned=[self.rosa])
        self.labor = self.team_folder("Labor", parent=self.port_folder, feeds=[self.dock, self.city])
        self.private = self.team_folder(
            "Private", parent=self.port_folder, audience=[self.marta, self.tomas], feeds=[self.secret]
        )
        self.competitors = TeamFolder.objects.get(team=self.team, title="Competitors")
        TeamFolderMember.objects.create(
            team_folder=self.competitors, user=self.marta, kind=TeamFolderMember.KIND_ASSIGNED
        )
        Team.bump_folders_version(self.team.pk)
        TeamFolder.objects.filter(team=self.team).update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=30)
        )
        for feed, (positive, neutral, negative) in (
            (self.harbor, (0, 1, 0)),
            (self.city, (1, 2, 1)),
            (self.port, (0, 3, 0)),
            (self.dock, (2, 5, 0)),
            (self.secret, (0, 7, 0)),
            (self.rival, (0, 4, 0)),
            (self.gazette, (0, 9, 0)),
        ):
            UserSubscription.objects.filter(user=self.owner, feed=feed).update(
                unread_count_positive=positive,
                unread_count_neutral=neutral,
                unread_count_negative=negative,
                needs_unread_recalc=False,
            )
        UserSubscription.objects.filter(user=self.owner, feed=self.gazette).update(active=False)
        self.clock = self.patch(reads, "time")
        self.now_unix = int(time.time())
        self.clock.time.return_value = self.now_unix

    def coverage(self, user):
        response = self.get(user, "coverage", team_id=self.team.pk)
        self.assertEqual(response["code"], 1, response)
        return response

    def folders(self, user):
        return {entry["title"]: entry for entry in self.coverage(user)["folders"]}

    def last_readers(self, user):
        return {
            title: entry["last_read"] and (entry["last_read"]["username"], entry["last_read"]["date"])
            for title, entry in self.folders(user).items()
        }

    def read_at(self, when, user, *stories):
        self.clock.time.return_value = when
        self.mark_read(user, *stories)

    def queries(self):
        """CaptureQueriesContext on an emptied log. The log keeps only its last 9,000 queries, which a test that
        makes many requests fills, and a full log captures nothing."""
        reset_queries()
        return CaptureQueriesContext(connection)


class Test_Coverage(CoverageMixin, TestCase):
    def test_each_teammate_gets_the_folders_they_can_see_with_the_feed_lists_numbers_and_no_other(self):
        unread = {}
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                folders = self.folders(user)
                unread[user.username] = {title: entry["unread"] for title, entry in folders.items()}
        everything = {"Harbor Dispatch", "City Hall", "Competitors", "Port", "Labor", "Private"}
        self.assertEqual(set(unread["owner"]), everything)
        self.assertEqual(set(unread["marta"]), everything)
        self.assertEqual(set(unread["tomas"]), everything - {"Competitors"})
        self.assertEqual(set(unread["rosa"]), everything - {"Competitors", "Private"})

        # apps/team/test_coverage.py: a folder counts its sites and those of the folders inside it the person sees,
        # each once, and leaves the muted gazette out, as the feed list counts it.
        self.assertEqual(unread["owner"]["City Hall"], {"ps": 1, "nt": 2, "ng": 1})
        self.assertEqual(unread["owner"]["Labor"], {"ps": 3, "nt": 7, "ng": 1})
        self.assertEqual(unread["owner"]["Port"], {"ps": 3, "nt": 17, "ng": 1})
        self.assertEqual(unread["owner"]["Harbor Dispatch"], {"ps": 3, "nt": 22, "ng": 1})
        for user in ("marta", "rosa", "tomas"):
            for title in ("City Hall", "Labor"):
                self.assertEqual(unread[user][title], unread["owner"][title], (user, title))
        self.assertEqual(unread["tomas"]["Port"], unread["owner"]["Port"])
        # apps/team/test_coverage.py: Private adds nothing for rosa, who can't see it, nor does Competitors.
        self.assertEqual(unread["rosa"]["Port"], {"ps": 3, "nt": 10, "ng": 1})
        self.assertEqual(unread["rosa"]["Harbor Dispatch"], {"ps": 3, "nt": 11, "ng": 1})

        rosas = self.coverage(self.rosa)
        city_hall = next(entry for entry in rosas["folders"] if entry["title"] == "City Hall")
        self.assertEqual(
            {key: city_hall[key] for key in ("id", "parent_id", "path", "read_mode", "sites")},
            {
                "id": self.city_hall.pk,
                "parent_id": self.root.pk,
                "path": ["City Hall"],
                "read_mode": "shared",
                "sites": 2,
            },
        )
        # apps/team/test_coverage.py: flat-team principle — every active teammate assigns and sets the days, even if
        # the legacy members_edit_folders column was False.
        self.assertTrue(rosas["can_edit"])
        self.assertEqual(
            rosas["stale_days_editors"], [self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk]
        )
        self.stop_member_folder_edits()
        self.assertTrue(self.coverage(self.rosa)["can_edit"])
        self.assertTrue(self.coverage(self.marta)["can_edit"])
        self.assertEqual(
            self.coverage(self.rosa)["stale_days_editors"],
            [self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk],
        )
        # apps/team/test_coverage.py: marta's assignment to Competitors is hers, but rosa never hears of the folder.
        assigned = {person["username"]: person["assigned"] for person in rosas["people"]}
        self.assertEqual(assigned["rosa"], [self.port_folder.pk])
        self.assertEqual(
            {person["username"]: person["assigned"] for person in self.coverage(self.owner)["people"]}[
                "marta"
            ],
            [self.competitors.pk],
        )
        self.assertEqual(assigned["marta"], [])

    def test_each_folder_says_who_gets_it_and_which_sites_sit_in_it_as_the_folders_listing_says(self):
        # apps/team/test_coverage.py: Memos, inside Private, is shared with everyone, so it goes to Private's people.
        memos = self.site("memos")
        self.team_folder("Memos", parent=self.private, feeds=[memos])

        def listing(user):
            return {
                folder["id"]: folder for folder in self.get(user, "folders", team_id=self.team.pk)["folders"]
            }

        def as_listed(user):
            """Each folder of the person's Coverage, its audience, own sites and their ids, beside the listing's."""
            listed = listing(user)
            return [
                (
                    (entry["title"], entry["audience"], entry["own_sites"], entry["feed_ids"]),
                    (
                        entry["title"],
                        listed[entry["id"]]["effective_audience"],
                        len(listed[entry["id"]]["sites"]),
                        [site["feed_id"] for site in listed[entry["id"]]["sites"]],
                    ),
                )
                for entry in self.coverage(user)["folders"]
            ]

        for user in (self.owner, self.marta, self.rosa):
            with self.subTest(user=user.username):
                for covered, listed in as_listed(user):
                    self.assertEqual(covered, listed)

        owners = {entry["title"]: entry for entry in self.coverage(self.owner)["folders"]}
        private_people = sorted([self.owner.pk, self.marta.pk, self.tomas.pk])
        self.assertEqual(
            {title: (entry["audience"], entry["feed_ids"]) for title, entry in owners.items()},
            {
                "Harbor Dispatch": ("everyone", [self.harbor.pk]),
                "City Hall": ("everyone", [self.city.pk, self.gazette.pk]),
                "Competitors": (sorted([self.owner.pk, self.marta.pk]), [self.rival.pk]),
                "Port": ("everyone", [self.port.pk, self.city.pk]),
                "Labor": ("everyone", [self.dock.pk, self.city.pk]),
                "Private": (private_people, [self.secret.pk]),
                "Memos": (private_people, [memos.pk]),
            },
        )
        self.assertEqual(owners["Port"]["own_sites"], 2)
        # apps/team/test_coverage.py: in the team dialog listing rosa sees every team folder, while Coverage shows
        # only the folders in her feed list and no site of one she doesn't get.
        rosas = self.coverage(self.rosa)
        self.assertEqual(list(listing(self.rosa)), list(listing(self.owner)))
        self.assertEqual(
            [entry["id"] for entry in rosas["folders"]],
            [self.root.pk, self.city_hall.pk, self.port_folder.pk, self.labor.pk],
        )
        self.assertEqual(
            {feed_id for entry in rosas["folders"] for feed_id in entry["feed_ids"]},
            {self.harbor.pk, self.city.pk, self.gazette.pk, self.port.pk, self.dock.pk},
        )

        # apps/team/test_coverage.py: someone who has left gets no folder.
        self.leave(self.tomas)
        for covered, listed in as_listed(self.owner):
            self.assertEqual(covered, listed)
        owners = {entry["title"]: entry for entry in self.coverage(self.owner)["folders"]}
        self.assertEqual(owners["Memos"]["audience"], sorted([self.owner.pk, self.marta.pk]))

    def test_a_read_moves_a_folders_last_read_to_its_reader_and_a_hidden_folder_never_shows_one(self):
        city_story, secret_story = self.story(self.city, "Council vote"), self.story(
            self.secret, "Secret memo"
        )

        self.read_at(self.now_unix - 600, self.rosa, city_story)
        self.read_at(self.now_unix - 300, self.tomas, secret_story)

        rosa_said = ("rosa", self.now_unix - 600)
        self.assertEqual(
            self.last_readers(self.owner),
            {
                "Harbor Dispatch": ("tomas", self.now_unix - 300),
                "City Hall": rosa_said,
                "Competitors": None,
                "Port": ("tomas", self.now_unix - 300),
                "Labor": rosa_said,
                "Private": ("tomas", self.now_unix - 300),
            },
        )
        # apps/team/test_coverage.py: rosa can't see Private, so tomas's read there is in none of her numbers.
        self.assertEqual(
            self.last_readers(self.rosa),
            {"Harbor Dispatch": rosa_said, "City Hall": rosa_said, "Port": rosa_said, "Labor": rosa_said},
        )
        last_read = {person["username"]: person["last_read"] for person in self.coverage(self.rosa)["people"]}
        self.assertEqual(
            last_read, {"owner": None, "marta": None, "rosa": self.now_unix - 600, "tomas": None}
        )
        last_read = {
            person["username"]: person["last_read"] for person in self.coverage(self.owner)["people"]
        }
        self.assertEqual(last_read["tomas"], self.now_unix - 300)

    def test_a_bulk_read_is_its_makers_last_read_and_its_undo_puts_the_earlier_one_back(self):
        dock_story = self.story(self.dock, "Dock strike", days_ago=2)
        self.read_at(self.now_unix - 3600, self.tomas, dock_story)
        self.story(self.dock, "Dock talks", days_ago=1)

        self.clock.time.return_value = self.now_unix
        marked = self.reader_post(self.marta, "mark_feed_as_read", feed_id=[self.dock.pk])
        self.assertIn("team_undo_id", marked)

        self.assertEqual(self.last_readers(self.rosa)["Labor"], ("marta", self.now_unix))
        people = {person["username"]: person["last_read"] for person in self.coverage(self.rosa)["people"]}
        self.assertEqual((people["marta"], people["tomas"]), (self.now_unix, self.now_unix - 3600))

        self.clock.time.return_value = self.now_unix + 60
        self.assertEqual(self.undo(self.marta, marked["team_undo_id"])["code"], 1)

        self.assertEqual(self.last_readers(self.rosa)["Labor"], ("tomas", self.now_unix - 3600))
        people = {person["username"]: person["last_read"] for person in self.coverage(self.rosa)["people"]}
        self.assertEqual((people["marta"], people["tomas"]), (None, self.now_unix - 3600))

    def test_an_undo_keeps_a_read_made_after_the_bulk_read(self):
        self.story(self.dock, "Dock strike", days_ago=2)
        marked = self.reader_post(self.marta, "mark_feed_as_read", feed_id=[self.dock.pk])
        talks = self.story(self.dock, "Dock talks", days_ago=0)
        self.read_at(self.now_unix + 30, self.rosa, talks)

        self.undo(self.marta, marked["team_undo_id"])

        self.assertEqual(self.last_readers(self.tomas)["Labor"], ("rosa", self.now_unix + 30))

    def test_a_folder_with_stories_to_read_and_no_read_for_the_teams_days_is_stale_and_one_with_none_is_not(
        self,
    ):
        quiet = self.site("quiet")
        quiet_folder = self.team_folder("Quiet", feeds=[quiet], assigned=[self.tomas])
        TeamFolder.objects.filter(pk=quiet_folder.pk).update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=30)
        )
        UserSubscription.objects.filter(user=self.owner, feed=quiet).update(
            unread_count_positive=0, unread_count_neutral=0, unread_count_negative=4
        )
        self.read_at(self.now_unix - 20 * DAY, self.rosa, self.story(quiet, "Quiet notice", days_ago=21))
        self.read_at(self.now_unix - 10 * DAY, self.rosa, self.story(self.city, "Council vote", days_ago=11))
        self.read_at(self.now_unix - DAY, self.tomas, self.story(self.dock, "Dock strike", days_ago=2))

        def stale(user):
            return {title for title, entry in self.folders(user).items() if entry["stale"]}

        # apps/team/test_coverage.py: City Hall's last read was ten days ago. Labor and Port were read a day ago. Quiet
        # was read twenty days ago, but has nothing left to read but what training hides. Nobody has ever read
        # Competitors or Private, which rosa can't see.
        self.assertEqual(stale(self.owner), {"City Hall", "Competitors", "Private"})
        self.assertEqual(stale(self.rosa), {"City Hall"})

        # apps/team/test_coverage.py: a non-member is refused before what they sent is read, and a teammate removed
        # while their change waits for the team row lock is refused too.
        outsider = self.reader("outsider")
        for days in ("14", "0"):
            response = self.post(outsider, "coverage/stale_days", team_id=self.team.pk, days=days)
            self.assertEqual((response["code"], response["reason"]), (-1, "not_found"))
        seat = TeamMember.objects.get(team=self.team, user=self.marta)
        TeamMember.objects.filter(pk=seat.pk).update(status=TeamMember.STATUS_REMOVED)
        self.assertEqual(set_stale_days(seat, 14), "not_found")
        TeamMember.objects.filter(pk=seat.pk).update(status=TeamMember.STATUS_ACTIVE)
        for days in ("0", "91", "seven", ""):
            with self.subTest(days=days):
                response = self.post(self.tomas, "coverage/stale_days", team_id=self.team.pk, days=days)
                self.assertEqual(response["reason"], "invalid_stale_days")
        self.assertEqual(self.coverage(self.rosa)["stale_days"], 7)
        self.assertFalse(TeamActivity.objects.filter(action="coverage_stale_days_changed").exists())

        response = self.post(self.tomas, "coverage/stale_days", team_id=self.team.pk, days=14)

        self.assertEqual((response["code"], response["stale_days"]), (1, 14))
        self.assertEqual(stale(self.owner), {"Competitors", "Private"})
        activity = TeamActivity.objects.get(team=self.team, action="coverage_stale_days_changed")
        self.assertEqual((activity.actor_id, activity.details), (self.tomas.pk, {"days": 14, "old_days": 7}))

        self.post(self.owner, "coverage/stale_days", team_id=self.team.pk, days=31)
        self.assertEqual(stale(self.rosa), set())
        self.assertEqual(self.coverage(self.tomas)["stale_days"], 31)

    def test_a_folder_made_within_the_teams_days_is_never_stale_for_going_unread(self):
        fresh = self.team_folder("Fresh", feeds=[self.site("fresh")])
        UserSubscription.objects.filter(user=self.owner, feed__feed_title="fresh").update(
            unread_count_neutral=3
        )
        TeamFolder.objects.filter(pk=fresh.pk).update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=2)
        )

        self.assertFalse(self.folders(self.rosa)["Fresh"]["stale"])

    def test_a_folder_that_holds_sites_and_has_nobody_assigned_is_called_out_and_one_who_left_is_nobody(self):
        self.team_folder("Empty")
        unassigned = {title for title, entry in self.folders(self.owner).items() if entry["unassigned"]}
        # apps/team/test_coverage.py: the top level folder holds harbor and nobody is assigned to it. Private holds
        # secret. City Hall and Labor hold sites with nobody assigned. Empty holds nothing to cover.
        self.assertEqual(unassigned, {"Harbor Dispatch", "City Hall", "Labor", "Private"})

        assigned = self.post(
            self.marta,
            "folders/assignees",
            team_id=self.team.pk,
            folder_id=self.city_hall.pk,
            user_ids=[self.tomas.pk],
        )
        self.assertEqual(assigned["code"], 1)
        self.assertFalse(self.folders(self.owner)["City Hall"]["unassigned"])
        self.read_at(self.now_unix - 60, self.tomas, self.story(self.city, "Council vote"))
        self.leave(self.tomas)

        coverage = self.coverage(self.owner)
        city_hall = next(entry for entry in coverage["folders"] if entry["title"] == "City Hall")
        self.assertEqual((city_hall["assignees"], city_hall["unassigned"]), ([], True))
        self.assertNotIn("tomas", [person["username"] for person in coverage["people"]])
        # apps/team/test_coverage.py: who last read it is still named.
        self.assertEqual(
            city_hall["last_read"],
            {"user_id": self.tomas.pk, "username": "tomas", "date": self.now_unix - 60},
        )

    def test_a_personal_folder_shows_who_is_assigned_and_nothing_of_anyones_reading(self):
        schools = self.site("schools")
        self.team_folder("Schools", read_mode=PERSONAL, feeds=[schools], assigned=[self.rosa])
        TeamFolder.objects.filter(team=self.team, title="Schools").update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=30)
        )
        UserSubscription.objects.filter(user=self.owner, feed=schools).update(unread_count_neutral=6)
        # apps/team/test_coverage.py: a last read of the site kept from before it was in a personal folder.
        self.r.hset(
            reads.last_reads_key(self.team.pk), schools.pk, "%s:%s" % (self.rosa.pk, self.now_unix - 20 * DAY)
        )

        schools_entry = self.folders(self.tomas)["Schools"]

        self.assertEqual(
            {
                key: schools_entry[key]
                for key in ("shows_reading", "assignees", "unread", "last_read", "stale")
            },
            {
                "shows_reading": False,
                "assignees": [self.rosa.pk],
                "unread": None,
                "last_read": None,
                "stale": False,
            },
        )


class Test_CoverageCost(CoverageMixin, TestCase):
    # apps/team/test_coverage.py: (SQL queries, Redis commands) of the whole request. The view's own queries are the
    # seat, the folders and their people, the seats, the team's sites, the owner's subscriptions to them, and for the
    # owner, who sees the folder tomas last read before he left, his name. Its Redis commands are the two read
    # records, in one round trip.
    COSTS = {"owner": (9, 3), "rosa": (8, 3)}

    def measure(self, user, team_id=None):
        client = self.client_for(User.objects.get(pk=user.pk))
        commands = []

        def counting(original):
            def call(*args, **kwargs):
                # apps/team/test_coverage.py: the request profiler's time per database (apps/team/test_reading.py
                # ReadingMixin.record) is left out.
                if not (len(args) > 2 and str(args[2]).startswith("DB:")):
                    commands.append([str(arg) for arg in args[1:]])
                return original(*args, **kwargs)

            return call

        with patch.object(
            redis.Redis, "execute_command", counting(redis.Redis.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute_command", counting(redis.client.Pipeline.execute_command)
        ), self.queries() as queries:
            response = client.get("/team/coverage", {"team_id": team_id or self.team.pk})
        self.assertEqual(response.status_code, 200)
        return [query["sql"] for query in queries.captured_queries], commands

    def test_coverage_costs_the_same_however_many_folders_sites_and_teammates_the_team_has(self):
        # apps/team/test_coverage.py: in both sizes the last reader of one folder has since left the team.
        self.read_at(self.now_unix - 60, self.tomas, self.story(self.secret, "Secret memo"))
        self.leave(self.tomas)
        small = {user.username: self.measure(user) for user in (self.owner, self.rosa)}

        for number in range(4):
            newcomer = self.reader("newcomer%s" % number)
            self.join(newcomer)
            folder = self.team_folder("Beat %s" % number, parent=self.labor, assigned=[newcomer])
            sites = [self.site("beat-%s-%s" % (number, site)) for site in range(3)]
            self.add_sites(folder, *sites)
            self.read_at(self.now_unix - number, newcomer, self.story(sites[0], "Beat story %s" % number))
        self.team_folder("Desk only", audience=[self.marta], feeds=[self.site("desk")])
        large = {user.username: self.measure(user) for user in (self.owner, self.rosa)}

        for username in ("owner", "rosa"):
            with self.subTest(user=username):
                (small_sql, small_commands), (large_sql, large_commands) = small[username], large[username]
                self.assertEqual((len(small_sql), len(small_commands)), self.COSTS[username])
                self.assertEqual((len(large_sql), len(large_commands)), self.COSTS[username])
                self.assertEqual(
                    [command[0] for command in large_commands if command[1].startswith(("TL:", "TLR:"))],
                    ["HGETALL", "HGETALL"],
                )

    def test_an_account_on_no_team_is_answered_after_its_seat_lookup_alone(self):
        casey = self.reader(
            "casey", "pro", premium_expire=datetime.datetime.now() + datetime.timedelta(days=30)
        )

        sql, commands = self.measure(casey)

        self.assertEqual(self.get(casey, "coverage", team_id=self.team.pk)["reason"], "not_found")
        team_queries = [query for query in sql if '"team_' in query]
        self.assertEqual(len(team_queries), 1)
        self.assertIn('FROM "team_teammember"', team_queries[0])
        self.assertEqual([command for command in commands if command[1].startswith(("TL", "TR"))], [])


class Test_TeamReaderMessages(CoverageMixin, TestCase):
    def reader_messages(self):
        return {(channel, message) for channel, message in self.messages if message.startswith("team:")}

    def test_a_read_and_an_unread_tell_who_hears_of_it_who_made_it_and_when_beside_the_messages_apps_know(
        self,
    ):
        fair = self.story(self.harbor, "Harbor fair")

        self.read_at(1000, self.rosa, fair)

        read_message = "team:read:%s:1000:%s" % (self.rosa.pk, fair.story_hash)
        everyone = {"owner", "marta", "rosa", "tomas"}
        self.assertEqual(self.told("story:read:%s" % fair.story_hash), everyone)
        self.assertEqual(self.reader_messages(), {(username, read_message) for username in everyone})

        # apps/team/test_coverage.py: her app sends it again on its next sync, and nobody new read it.
        self.messages.clear()
        self.read_at(1500, self.rosa, fair)
        self.assertEqual(self.reader_messages(), set())
        # apps/team/test_coverage.py: tomas reads it after her, and he is one more of the people who read it.
        self.read_at(2000, self.tomas, fair)
        self.assertEqual(self.told("team:read:%s:2000:%s" % (self.tomas.pk, fair.story_hash)), everyone)

        self.messages.clear()
        self.clock.time.return_value = 3000
        self.assertEqual(
            self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=fair.story_hash)["code"], 1
        )
        self.assertEqual(self.told("story:unread:%s" % fair.story_hash), everyone)
        self.assertEqual(
            self.reader_messages(),
            {
                (username, "team:unread:%s:3000:%s" % (self.tomas.pk, fair.story_hash))
                for username in everyone
            },
        )

    def test_a_read_of_a_folder_few_see_reaches_only_them_and_a_site_in_no_team_folder_tells_nobody_who(self):
        secret_story, rival_story = self.story(self.secret, "Secret memo"), self.story(
            self.rival, "Rival scoop"
        )
        own = self.site("own")
        self.follow(self.rosa, own)
        own_story = self.story(own, "Own column")

        self.read_at(1000, self.tomas, secret_story)
        self.assertEqual(
            self.reader_messages(),
            {
                (username, "team:read:%s:1000:%s" % (self.tomas.pk, secret_story.story_hash))
                for username in ("owner", "marta", "tomas")
            },
        )

        self.messages.clear()
        # apps/team/test_coverage.py: rival is in no team folder rosa sees, so her read of it is her own.
        self.read_at(2000, self.rosa, rival_story, own_story)
        self.reader_post(self.rosa, "mark_story_hash_as_unread", story_hash=own_story.story_hash)
        self.assertTrue(self.told("story:read:%s" % own_story.story_hash))
        self.assertEqual(self.reader_messages(), set())


class Test_FormerReaders(CoverageMixin, TestCase):
    def counted_page(self, user, path, **params):
        """A story list and how many SQL queries it took."""
        with self.queries() as queries:
            page = self.reader_get(user, path, **params)
        return page, len(queries.captured_queries)

    def test_a_story_list_names_readers_who_left_once_and_costs_nothing_more_while_every_reader_is_on_the_team(
        self,
    ):
        harbor_page = "feed/%s" % self.harbor.pk
        fair, notice = self.story(self.harbor, "Harbor fair"), self.story(self.harbor, "Harbor notice", 2)
        self.reader_get(self.rosa, harbor_page, read_filter="all")
        page, nobody_read = self.counted_page(self.rosa, harbor_page, read_filter="all")
        self.assertNotIn("team_former_readers", page)

        self.read_at(1000, self.tomas, fair, notice)
        self.read_at(2000, self.marta, fair)
        # apps/team/test_coverage.py: the reads left the owner's count to recount, which this page would do.
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)
        page, all_on_team = self.counted_page(self.rosa, harbor_page, read_filter="all")
        self.assertNotIn("team_former_readers", page)
        self.assertEqual(all_on_team, nobody_read)

        self.leave(self.tomas)
        # apps/team/test_coverage.py: an account deleted since read notice, and has no name to give.
        pipeline = self.r.pipeline()
        reads.write_team_reads(pipeline, self.team.pk, 909999, [notice.story_hash], last_read=False, now=3000)
        pipeline.execute()
        # apps/team/test_coverage.py: his leaving changed the team, so rosa's team folders are read again once.
        self.reader_get(self.rosa, harbor_page, read_filter="all")
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)
        page, one_left = self.counted_page(self.rosa, harbor_page, read_filter="all")
        river = self.reader_get(self.rosa, "river_stories", feeds=[self.harbor.pk], read_filter="all")

        for story_list in (page, river):
            self.assertEqual(story_list["team_former_readers"], {str(self.tomas.pk): "tomas"})
            self.assertEqual(
                {story["story_title"]: story["team_reads"] for story in story_list["stories"]},
                {
                    "Harbor fair": [[self.tomas.pk, 1000], [self.marta.pk, 2000]],
                    "Harbor notice": [[self.tomas.pk, 1000], [909999, 3000]],
                },
            )
        self.assertEqual(one_left, all_on_team + 1)
