"""Team folders in the feed list (apps/team/folders.py, apps/reader/folders.py). Old iOS, Android and web clients
render the team's folders as one more top level folder in `folders` and the flat maps, and new clients read
`team_folders` and `team_sites` beside them."""

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.profile.tasks import CleanupUser
from apps.reader.folders import resolve_folders
from apps.reader.models import MFolderIcon, UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.models import Feed
from apps.rss_feeds.tasks import ScheduleImmediateFetches
from apps.team.models import Team, TeamFolder, TeamFolderMember, TeamMember
from apps.team.sites import add_team_site
from apps.team.tests import TeamProMixin
from utils import json_functions as json
from utils import urlnorm

# apps/team/test_folders.py: the dev server shares the Redis cache, and test teams reuse its team ids, so the
# cached team folders of these tests stay in this process.
LOCAL_CACHE = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "team-folders"}
}

PERSONAL, RECEIPTS, SHARED = TeamFolder.MODE_PERSONAL, TeamFolder.MODE_RECEIPTS, TeamFolder.MODE_SHARED


class TeamFoldersMixin(TeamProMixin):
    """apps/team/test_folders.py: the team Harbor Dispatch, owned by owner, with marta as a manager and rosa and tomas
    as members. Its folders are made the way the team folder writes will make them, each write raising the team's
    folders_version."""

    TEAM_NAME = "Harbor Dispatch"

    def setUp(self):
        local_cache = override_settings(CACHES=LOCAL_CACHE)
        local_cache.enable()
        self.addCleanup(local_cache.disable)
        # apps/team/test_folders.py: the local cache outlives each test, and tests that start their ids again start
        # their teams at the same id and folders version, so every test starts with it empty and never reads team
        # folders a test before it cached.
        cache.clear()
        super().setUp()
        self.patch(ScheduleImmediateFetches, "apply_async")
        self.patch(CleanupUser, "delay")
        Team.objects.filter(pk=self.team.pk).update(name=self.TEAM_NAME)
        self.team.refresh_from_db()
        self.marta = self.reader("marta")
        self.rosa = self.reader("rosa")
        self.tomas = self.reader("tomas")
        for user in (self.marta, self.rosa, self.tomas):
            self.join(user)
        TeamMember.objects.filter(user=self.marta).update(role=TeamMember.ROLE_MANAGER)
        self.root = TeamFolder.root_of(self.team)

    def stop_member_folder_edits(self):
        """apps/team/test_folders.py: the team stops its members changing its folders, as its owner or a manager does
        (apps/team/models.py Team.set_members_edit_folders). A team lets them until then, so the tests of what a member
        is refused start with this."""
        Team.objects.filter(pk=self.team.pk).update(members_edit_folders=False)

    def site(self, name):
        return Feed.objects.create(
            feed_address=urlnorm.normalize("https://%s.example/feed.xml" % name),
            feed_link=urlnorm.normalize("https://%s.example/" % name),
            feed_title=name,
            num_subscribers=20,
        )

    def team_folder(self, title, parent=None, read_mode=None, audience=(), assigned=(), feeds=()):
        """A team folder in the mode a manager picked, or the mode a new team folder starts in."""
        folder = TeamFolder.objects.create(
            team=self.team,
            parent=parent or self.root,
            title=title,
            audience=TeamFolder.AUDIENCE_CHOSEN if audience else TeamFolder.AUDIENCE_EVERYONE,
            **({"read_mode": read_mode} if read_mode else {}),
        )
        for user in audience:
            TeamFolderMember.objects.create(
                team_folder=folder, user=user, kind=TeamFolderMember.KIND_AUDIENCE
            )
        for user in assigned:
            TeamFolderMember.objects.create(
                team_folder=folder, user=user, kind=TeamFolderMember.KIND_ASSIGNED
            )
        Team.bump_folders_version(self.team.pk)
        self.add_sites(folder, *feeds)
        return folder

    def add_sites(self, folder, *feeds, by=None):
        """Team sites, added the one way a site enters a team folder, by the owner unless a teammate is named. The
        team's owner follows them, and teammates read them through those subscriptions."""
        seat = TeamMember.objects.get(team=self.team, user=by or self.owner)
        for feed in feeds:
            self.assertIsNone(add_team_site(seat, folder, feed))

    def follow(self, user, *feeds):
        for feed in feeds:
            UserSubscription.objects.get_or_create(user=user, feed=feed, defaults={"active": True})

    def own_folders(self, user, folders):
        """A person's own folders, and their subscriptions to the sites in them."""
        self.follow(
            user, *Feed.objects.filter(pk__in=UserSubscriptionFolders(folders=json.encode(folders)).flat())
        )
        UserSubscriptionFolders.objects.update_or_create(
            user=user, defaults={"folders": json.encode(folders)}
        )

    def feed_list(self, user, flat=False):
        response = self.client_for(user).get("/reader/feeds", {"flat": "true" if flat else "false"})
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def both_feed_lists(self, user):
        return self.feed_list(user), self.feed_list(user, flat=True)

    def rename_own_folder(self, user, folder_name, new_folder_name):
        response = self.client_for(user).post(
            "/reader/rename_folder",
            {"folder_name": folder_name, "new_folder_name": new_folder_name, "in_folder": ""},
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

    def root_titles(self, user):
        """The titles of the person's top level folders in both feed lists."""
        nested, flat = self.both_feed_lists(user)
        nested_titles = {title for item in nested["folders"] if isinstance(item, dict) for title in item}
        flat_titles = {path for path in flat["flat_folders"] if path != " " and " - " not in path}
        self.assertEqual(nested_titles, flat_titles)
        return nested_titles


class Test_TeamFoldersFeedList(TeamFoldersMixin, TestCase):
    def test_both_feed_lists_show_the_team_folders_as_one_more_top_level_folder(self):
        weather, unfollowed, courts, harbor, city, budget = (
            self.site(name) for name in ("weather", "unfollowed", "courts", "harbor", "city", "budget")
        )
        self.own_folders(self.rosa, [weather.pk, unfollowed.pk, {"Local": [courts.pk]}])
        UserSubscription.objects.filter(user=self.rosa, feed=unfollowed).delete()
        self.add_sites(self.root, harbor)
        city_hall = self.team_folder("City Hall", read_mode=RECEIPTS, feeds=[city])
        self.team_folder("Budget", parent=city_hall, feeds=[budget])

        nested, flat = self.both_feed_lists(self.rosa)

        self.assertEqual(
            nested["folders"],
            [
                weather.pk,
                unfollowed.pk,
                {"Local": [courts.pk]},
                {"Harbor Dispatch": [harbor.pk, {"City Hall": [city.pk, {"Budget": [budget.pk]}]}]},
            ],
        )
        # apps/team/test_folders.py: rosa follows none of the team's sites herself, and still gets all of them.
        self.assertEqual(
            flat["flat_folders"],
            {
                " ": [weather.pk],
                "Local": [courts.pk],
                "Harbor Dispatch": [harbor.pk],
                "Harbor Dispatch - City Hall": [city.pk],
                "Harbor Dispatch - City Hall - Budget": [budget.pk],
            },
        )
        for response in (nested, flat):
            team_folders = response["team_folders"]
            self.assertEqual(
                set(team_folders),
                {"Harbor Dispatch", "Harbor Dispatch - City Hall", "Harbor Dispatch - City Hall - Budget"},
            )
            self.assertEqual(team_folders["Harbor Dispatch - City Hall"]["id"], city_hall.pk)
            self.assertEqual(
                team_folders["Harbor Dispatch - City Hall"]["path"], ["Harbor Dispatch", "City Hall"]
            )
            self.assertEqual(team_folders["Harbor Dispatch - City Hall"]["read_mode"], RECEIPTS)
            root = team_folders["Harbor Dispatch"]
            self.assertTrue(root["root"])
            self.assertEqual(root["id"], self.root.pk)
            self.assertEqual(
                (root["team_id"], root["team_name"], root["role"]),
                (self.team.pk, "Harbor Dispatch", "member"),
            )
            self.assertEqual(
                [member["username"] for member in root["members"]], ["owner", "marta", "rosa", "tomas"]
            )
            # apps/team/test_folders.py: the top level folder and Budget were left in the mode new team folders
            # start in.
            self.assertEqual(
                response["team_sites"],
                {str(harbor.pk): SHARED, str(city.pk): RECEIPTS, str(budget.pk): SHARED},
            )

    def test_a_teammate_with_no_folders_of_their_own_sees_the_teams(self):
        city = self.site("city")
        self.team_folder("City Hall", feeds=[city])

        nested, flat = self.both_feed_lists(self.tomas)

        self.assertEqual(nested["folders"], [{"Harbor Dispatch": [{"City Hall": [city.pk]}]}])
        self.assertEqual(flat["flat_folders"]["Harbor Dispatch - City Hall"], [city.pk])
        self.assertIn("Harbor Dispatch", nested["team_folders"])

    def test_joining_with_a_private_folder_named_like_the_team_sets_the_team_folder_aside_from_the_start(
        self,
    ):
        weather, city = self.site("weather"), self.site("city")
        self.team_folder("City Hall", feeds=[city])
        ines = self.reader("ines")
        self.own_folders(ines, [{"harbor dispatch": [weather.pk]}])

        self.join(ines)

        self.assertEqual(
            json.decode(UserSubscriptionFolders.objects.get(user=ines).folders),
            [{"harbor dispatch": [weather.pk]}],
        )
        # apps/team/test_folders.py: before her first feed list, so the title can only come from the join.
        self.rename_own_folder(ines, "harbor dispatch", "Weather")

        self.assertEqual(self.root_titles(ines), {"Weather", "Harbor Dispatch (Team)"})
        flat = self.feed_list(ines, flat=True)
        self.assertEqual(flat["flat_folders"]["Harbor Dispatch (Team) - City Hall"], [city.pk])
        self.assertTrue(flat["team_folders"]["Harbor Dispatch (Team)"]["root"])

    def test_a_private_folder_named_like_the_team_after_joining_moves_the_team_folder_aside_for_good(self):
        weather, city = self.site("weather"), self.site("city")
        self.team_folder("City Hall", feeds=[city])
        # apps/team/test_folders.py: written straight into her folders, as code from before team folders could.
        self.own_folders(self.rosa, [{"Harbor Dispatch": [weather.pk]}])

        nested, flat = self.both_feed_lists(self.rosa)

        self.assertEqual(flat["flat_folders"]["Harbor Dispatch"], [weather.pk])
        self.assertEqual(flat["flat_folders"]["Harbor Dispatch (Team) - City Hall"], [city.pk])
        self.assertEqual(
            nested["folders"],
            [{"Harbor Dispatch": [weather.pk]}, {"Harbor Dispatch (Team)": [{"City Hall": [city.pk]}]}],
        )

        self.rename_own_folder(self.rosa, "Harbor Dispatch", "Weather")

        self.assertEqual(self.root_titles(self.rosa), {"Weather", "Harbor Dispatch (Team)"})

    def test_a_team_rename_moves_the_team_folder_aside_only_for_a_member_with_that_folder(self):
        weather, forecast = self.site("weather"), self.site("forecast")
        self.own_folders(self.tomas, [{"Weather Desk": [forecast.pk]}])
        self.own_folders(self.rosa, [{"Harbor Dispatch": [weather.pk]}])
        self.assertEqual(self.root_titles(self.rosa), {"Harbor Dispatch", "Harbor Dispatch (Team)"})

        self.assertEqual(
            self.post(self.owner, "rename", team_id=self.team.pk, name="Weather Desk")["code"], 1
        )
        self.rename_own_folder(self.tomas, "Weather Desk", "Forecasts")

        self.assertEqual(self.root_titles(self.tomas), {"Forecasts", "Weather Desk (Team)"})
        self.assertEqual(self.root_titles(self.rosa), {"Harbor Dispatch", "Weather Desk"})
        self.assertEqual(self.root_titles(self.marta), {"Weather Desk"})

    def test_a_folder_shared_with_chosen_teammates_is_absent_for_everyone_else(self):
        brief, filing = self.site("brief"), self.site("filing")
        legal = self.team_folder("Legal", audience=[self.rosa], feeds=[brief])
        # apps/team/test_folders.py: says everyone, but sits inside a folder shared only with rosa.
        self.team_folder("Filings", parent=legal, read_mode=SHARED, feeds=[filing])

        nested, flat = self.both_feed_lists(self.tomas)

        self.assertEqual(nested["folders"], [{"Harbor Dispatch": []}])
        self.assertNotIn(brief.pk, sum(flat["flat_folders"].values(), []))
        self.assertNotIn(filing.pk, sum(flat["flat_folders"].values(), []))
        self.assertEqual(set(nested["team_folders"]), {"Harbor Dispatch"})
        self.assertEqual(nested["team_sites"], {})

        nested = self.feed_list(self.rosa)

        self.assertEqual(
            nested["folders"], [{"Harbor Dispatch": [{"Legal": [brief.pk, {"Filings": [filing.pk]}]}]}]
        )
        self.assertEqual(
            nested["team_folders"]["Harbor Dispatch - Legal - Filings"]["audience"],
            sorted([self.owner.pk, self.rosa.pk]),
        )
        self.assertEqual(nested["team_folders"]["Harbor Dispatch"]["audience"], "everyone")

    def test_the_owner_sees_every_team_folder_and_a_manager_outside_its_audience_does_not(self):
        brief, filing = self.site("brief"), self.site("filing")
        legal = self.team_folder("Legal", audience=[self.rosa, self.tomas], feeds=[brief])
        # apps/team/test_folders.py: narrows Legal's audience to tomas alone, and still never leaves out the owner.
        self.team_folder("Filings", parent=legal, audience=[self.tomas], feeds=[filing])

        nested, flat = self.both_feed_lists(self.owner)

        self.assertEqual(
            nested["folders"], [{"Harbor Dispatch": [{"Legal": [brief.pk, {"Filings": [filing.pk]}]}]}]
        )
        self.assertEqual(flat["flat_folders"]["Harbor Dispatch - Legal - Filings"], [filing.pk])
        self.assertEqual(
            nested["team_folders"]["Harbor Dispatch - Legal"]["audience"],
            sorted([self.owner.pk, self.rosa.pk, self.tomas.pk]),
        )
        self.assertEqual(
            nested["team_folders"]["Harbor Dispatch - Legal - Filings"]["audience"],
            sorted([self.owner.pk, self.tomas.pk]),
        )
        self.assertEqual(nested["team_sites"], {str(brief.pk): SHARED, str(filing.pk): SHARED})

        self.assertEqual(self.feed_list(self.marta)["folders"], [{"Harbor Dispatch": []}])
        self.assertEqual(self.feed_list(self.rosa)["folders"], [{"Harbor Dispatch": [{"Legal": [brief.pk]}]}])

    def test_a_site_in_two_team_folders_takes_the_most_shared_mode_among_those_the_viewer_sees(self):
        city, harbor, weather = self.site("city"), self.site("harbor"), self.site("weather")
        self.team_folder("City Hall", read_mode=RECEIPTS, feeds=[city, harbor])
        self.team_folder("Legal", read_mode=SHARED, audience=[self.rosa], feeds=[city])
        self.team_folder("Ports", read_mode=SHARED, feeds=[harbor])
        self.team_folder("Desk", read_mode=PERSONAL, feeds=[weather])

        self.assertEqual(
            self.feed_list(self.rosa)["team_sites"], {str(city.pk): SHARED, str(harbor.pk): SHARED}
        )
        self.assertEqual(
            self.feed_list(self.tomas, flat=True)["team_sites"],
            {str(city.pk): RECEIPTS, str(harbor.pk): SHARED},
        )

    def test_the_owner_and_managers_can_edit_team_folders_and_members_only_while_the_team_lets_them(self):
        self.team_folder("City Hall")
        self.assertTrue(self.feed_list(self.rosa)["team_folders"]["Harbor Dispatch - City Hall"]["can_edit"])
        # apps/team/test_folders.py: the feed list rosa had cached stays at the same folders version, and still
        # answers what she may change now.
        self.stop_member_folder_edits()

        for user, role, can_edit in (
            (self.owner, "owner", True),
            (self.marta, "manager", True),
            (self.rosa, "member", False),
        ):
            with self.subTest(role=role):
                team_folders = self.feed_list(user)["team_folders"]
                self.assertEqual(team_folders["Harbor Dispatch"]["role"], role)
                self.assertEqual(
                    {path: folder["can_edit"] for path, folder in team_folders.items()},
                    {"Harbor Dispatch": can_edit, "Harbor Dispatch - City Hall": can_edit},
                )

    def test_someone_who_left_is_in_no_audience_or_assignment_and_sees_only_their_own_folders(self):
        weather, brief = self.site("weather"), self.site("brief")
        self.team_folder("Legal", audience=[self.rosa, self.tomas], assigned=[self.tomas], feeds=[brief])
        self.own_folders(self.tomas, [weather.pk, {"Mine": [brief.pk]}])
        legal = self.feed_list(self.rosa)["team_folders"]["Harbor Dispatch - Legal"]
        self.assertEqual(
            (legal["audience"], legal["assignees"]),
            (sorted([self.owner.pk, self.rosa.pk, self.tomas.pk]), [self.tomas.pk]),
        )

        self.leave(self.tomas)

        team_folders = self.feed_list(self.rosa)["team_folders"]
        self.assertEqual(
            (
                team_folders["Harbor Dispatch - Legal"]["audience"],
                team_folders["Harbor Dispatch - Legal"]["assignees"],
            ),
            (sorted([self.owner.pk, self.rosa.pk]), []),
        )
        self.assertNotIn(
            "tomas", [member["username"] for member in team_folders["Harbor Dispatch"]["members"]]
        )
        nested, flat = self.both_feed_lists(self.tomas)
        self.assertEqual(nested["folders"], [weather.pk, {"Mine": [brief.pk]}])
        self.assertEqual(flat["flat_folders"], {" ": [weather.pk], "Mine": [brief.pk]})
        for response in (nested, flat):
            self.assertNotIn("team_folders", response)
            self.assertNotIn("team_sites", response)

    def test_a_lapsed_team_shows_nobody_its_folders(self):
        city = self.site("city")
        self.team_folder("City Hall", read_mode=SHARED, feeds=[city])
        kofi = self.reader("kofi", "pro", premium_expire=self.now + self.days(30))
        self.join(kofi)
        self.assertIn("team_folders", self.feed_list(kofi))

        self.lapse(self.owner)

        # apps/team/test_folders.py: kofi pays for Premium Pro on his own and keeps it after the lapse, so only the
        # team's status keeps its folders away.
        self.assertEqual(self.plan_of(kofi), "pro")
        nested, flat = self.both_feed_lists(kofi)
        self.assertEqual(nested["folders"], [])
        self.assertEqual(flat["flat_folders"], [])
        for response in (nested, flat):
            self.assertNotIn("team_folders", response)
            self.assertNotIn("team_sites", response)

    def test_a_new_teammate_or_a_team_folder_change_shows_on_the_next_feed_list(self):
        city, budget = self.site("city"), self.site("budget")
        city_hall = self.team_folder("City Hall", feeds=[city])
        self.assertEqual(
            self.feed_list(self.rosa)["folders"], [{"Harbor Dispatch": [{"City Hall": [city.pk]}]}]
        )

        kofi = self.reader("kofi")
        self.join(kofi)

        members = self.feed_list(self.rosa)["team_folders"]["Harbor Dispatch"]["members"]
        self.assertIn("kofi", [member["username"] for member in members])

        self.add_sites(city_hall, budget)

        self.assertEqual(
            self.feed_list(self.rosa)["folders"], [{"Harbor Dispatch": [{"City Hall": [city.pk, budget.pk]}]}]
        )

    def test_team_folder_icons_fill_in_where_a_member_has_no_icon_of_their_own(self):
        city_hall = self.team_folder("City Hall")
        TeamFolder.objects.filter(pk=city_hall.pk).update(icon_type="emoji", icon_data="🏛")
        Team.bump_folders_version(self.team.pk)
        MFolderIcon.save_folder_icon(self.rosa.pk, "City Hall", "emoji", icon_data="📁")

        rosa_icons = self.feed_list(self.rosa)["folder_icons"]
        tomas_icons = self.feed_list(self.tomas, flat=True)["folder_icons"]

        self.assertEqual(rosa_icons["City Hall"]["icon_data"], "📁")
        self.assertEqual(rosa_icons["Harbor Dispatch - City Hall"]["icon_data"], "🏛")
        self.assertEqual(tomas_icons["City Hall"]["icon_data"], "🏛")
        self.assertEqual(tomas_icons["Harbor Dispatch - City Hall"]["icon_data"], "🏛")


class Test_TeamFoldersResolver(TeamFoldersMixin, TestCase):
    def test_a_folder_named_by_path_or_by_a_leaf_only_the_team_has_is_a_team_folder(self):
        city_hall = self.team_folder("City Hall")
        self.team_folder("Ports")
        self.team_folder("Budget", parent=city_hall)
        self.team_folder("Budget", parent=TeamFolder.objects.get(title="Ports"))
        self.own_folders(self.rosa, [{"Ports": []}])

        resolved = resolve_folders(User.objects.get(pk=self.rosa.pk))

        self.assertEqual(resolved.team_folder_for(["Harbor Dispatch", "City Hall"])["id"], city_hall.pk)
        self.assertEqual(resolved.team_folder_for("Harbor Dispatch - City Hall")["id"], city_hall.pk)
        self.assertEqual(resolved.team_folder_for("city hall")["id"], city_hall.pk)
        self.assertIsNone(resolved.team_folder_for("Ports"))
        self.assertIsNone(resolved.team_folder_for("Budget"))
        self.assertIsNone(resolved.team_folder_for(["Ports"]))

    def test_a_user_id_resolves_the_same_folders_and_looks_up_a_team_only_for_premium_pro(self):
        self.team_folder("City Hall", feeds=[self.site("city")])
        self.own_folders(self.rosa, [{"Local": [self.site("weather").pk]}])
        premium = self.reader("premium", "premium", premium_expire=self.now + self.days(30))
        self.own_folders(premium, [{"Local": [self.site("courts").pk]}])
        resolve_folders(self.rosa.pk)

        for user, team_queries in ((self.rosa, 1), (premium, 0)):
            with self.subTest(user=user.username):
                with CaptureQueriesContext(connection) as queries:
                    by_id = resolve_folders(user.pk)

                self.assertEqual(by_id.tree, resolve_folders(User.objects.get(pk=user.pk)).tree)
                # apps/team/test_folders.py: the folder row, which brings the profile along, and for a teammate the
                # membership, their team's folders coming from the cache.
                self.assertEqual(len(queries.captured_queries), 1 + team_queries)


class Test_TeamFoldersFeedListCost(TeamFoldersMixin, TestCase):
    """The feed list is the busiest request there is, and almost no account is on a team. The query counts before
    team folders existed, measured with this setup on the commit before them: 26 for the feed list and 29 for the flat
    one, 28 and 31 for a Pro account, which already looks up its team twice for its profile's plan."""

    def setUp(self):
        super().setUp()
        weather, city = self.site("weather"), self.site("city")
        self.folders = [weather.pk, {"City Hall": [city.pk]}]

    def queries(self, user, flat):
        client = self.client_for(User.objects.get(pk=user.pk))
        with CaptureQueriesContext(connection) as queries:
            response = client.get("/reader/feeds", {"flat": "true" if flat else "false"})
        self.assertEqual(response.status_code, 200)
        return [query["sql"] for query in queries.captured_queries]

    def team_folder_queries(self, queries):
        """The queries that read the team's folders, leaving out the one that reads the owner's subscriptions to the
        team's sites (apps/team/accounts.py), which every feed list of a teammate makes."""
        return [
            query
            for query in queries
            if ('"team_teamfolder' in query or '"team_teamfeed"' in query)
            and 'FROM "reader_usersubscription"' not in query
        ]

    def test_an_account_without_pro_pays_nothing_and_a_pro_account_on_no_team_one_lookup(self):
        premium = self.reader("premium", "premium", premium_expire=self.now + self.days(30))
        pro = self.reader("pro", "pro", premium_expire=self.now + self.days(30))
        for user in (premium, pro):
            self.own_folders(user, self.folders)

        for flat, premium_count, pro_count in ((False, 26, 29), (True, 29, 32)):
            with self.subTest(flat=flat):
                self.assertEqual(len(self.queries(premium, flat)), premium_count)
                self.assertEqual(len(self.queries(pro, flat)), pro_count)

    def test_a_teammate_reads_the_team_folders_from_the_cache_until_they_change(self):
        city_hall = self.team_folder("City Hall", feeds=[self.site("budget")])
        self.own_folders(self.rosa, self.folders)

        for flat in (False, True):
            with self.subTest(flat=flat):
                self.assertEqual(
                    len(self.team_folder_queries(self.queries(self.rosa, flat))), 0 if flat else 3
                )

        self.add_sites(city_hall, self.site("harbor"))
        self.assertEqual(len(self.team_folder_queries(self.queries(self.rosa, False))), 3)
