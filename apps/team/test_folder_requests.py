"""The personal folder endpoints (apps/reader/views.py) when the folder they are handed is one of the team's
(apps/team/folder_requests.py): every active teammate's change is made on the team's tables, and nothing crosses
between someone's own folders and the team's. Renames and moves, of someone's own folders and of the team's, take
what is kept under a folder's place with them (apps/reader/folders.py move_folder_path)."""

import datetime
import threading
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.db import OperationalError, connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer import models as analyzer_models
from apps.analyzer.models import MClassifierTitle, save_classifier_score
from apps.briefing.models import MBriefingPreferences
from apps.categories.models import MCategory
from apps.feed_import.models import OPMLImporter
from apps.notifications.models import MUserClassifierNotification
from apps.profile.models import MDashboardRiver, Profile
from apps.reader import views as reader_views
from apps.reader.models import (
    MFolderAutoMarkRead,
    MFolderIcon,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.rss_feeds import models as feed_models
from apps.rss_feeds.models import Feed, MSavedSearch
from apps.team import folder_requests
from apps.team import folders as team_folders
from apps.team.folders import PATH_MOVES_LEFT_AFTER
from apps.team.models import (
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamPathMove,
)
from apps.team.tasks import FinishTeamPathMoves, MoveTeamFolderPaths
from apps.team.test_folder_callers import FIRST_USER_ID
from apps.team.test_sites import TeamSitesMixin
from utils import json_functions as json

TEAM = "Harbor Dispatch"


class TeamFolderRequestsMixin(TeamSitesMixin):
    """apps/team/test_folder_requests.py: Harbor Dispatch as TeamFolderCallersMixin makes it (City Hall holding city,
    harbor in the team's top level folder, the owner's own Desk), with an empty Ports beside City Hall. rosa, a member,
    files notes in her own Notes, and marta, a manager, files her own copy of it in Mine. tomas has no folders of his
    own."""

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_folder_settings)
        # apps/team/test_folder_requests.py: the test sites' addresses don't resolve.
        self.patch(reader_views, "validate_public_url")
        self.patch(feed_models, "validate_public_url")
        self.ports = self.team_folder("Ports")
        self.notes = self.site("notes")
        self.own_folders(self.rosa, [{"Notes": [self.notes.pk]}])
        self.own_folders(self.marta, [{"Mine": [self.notes.pk]}])
        self.reloaded()

    def delete_folder_settings(self):
        for document in (MFolderIcon, MBriefingPreferences, MDashboardRiver, MSavedSearch):
            document.objects(user_id__gte=FIRST_USER_ID).delete()

    def send(self, user, path, **data):
        """A POST to /reader/<path>, with what it queued for after its commit run in place."""
        response = self.committed(self.client_for(user).post, "/reader/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def blobs(self):
        """Everyone's own folders, as stored."""
        return dict(UserSubscriptionFolders.objects.values_list("user_id", "folders"))

    def state(self):
        """What a refused change leaves as it was: the team's folders and sites, everyone's own folders and
        subscriptions."""
        return (
            sorted(TeamFolder.objects.filter(team=self.team).values_list("pk", "parent_id", "title")),
            sorted(TeamFeed.objects.filter(team=self.team).values_list("team_folder_id", "feed_id")),
            self.blobs(),
            {user.pk: self.subscribed(user) for user in (self.owner, self.marta, self.rosa, self.tomas)},
        )

    def flat_folders(self, user):
        return self.feed_list(user, flat=True)["flat_folders"]

    def top_level_titles(self, tree):
        return [title for item in tree if isinstance(item, dict) for title in item]

    def collapsed(self, user):
        return json.decode(Profile.objects.get(user=user).collapsed_folders)

    def collapse(self, user, *titles):
        Profile.objects.filter(user=user).update(collapsed_folders=json.encode(list(titles)))

    def auto_mark_read(self, user):
        return {
            setting.folder_title: setting.auto_mark_read_days
            for setting in MFolderAutoMarkRead.objects(user_id=user.pk)
        }


class Test_TeamFolderRequestsMembers(TeamFolderRequestsMixin, TestCase):
    def test_a_member_edits_team_folders_on_every_folder_endpoint_by_path_and_by_title(self):
        # apps/team/test_folder_requests.py: flat-team principle — every active teammate edits team folders through
        # every personal folder endpoint, by path and by title, even when legacy members_edit_folders is False.
        self.stop_member_folder_edits()
        courts, docks, ships, ferries = (self.site(name) for name in ("courts", "docks", "ships", "ferries"))
        city_hall = json.encode([TEAM, "City Hall"])
        ports_path = json.encode([TEAM, "Ports"])
        blobs = self.blobs()
        steps = [
            (
                self.rosa,
                "add_url by title",
                "add_url",
                {"url": courts.feed_address, "folder": "City Hall", "skip_fetch": "true"},
            ),
            (
                self.tomas,
                "add_url by path",
                "add_url",
                {"url": docks.feed_address, "folder_path": city_hall, "skip_fetch": "true"},
            ),
            (self.rosa, "add_feeds by title", "add_feeds", {"feed_ids": [ships.pk], "folder": "Ports"}),
            (
                self.tomas,
                "add_feeds by path",
                "add_feeds",
                {"feed_ids": [ferries.pk], "folder_path": ports_path},
            ),
            (
                self.rosa,
                "add_folder by title",
                "add_folder",
                {"folder": "Budget", "parent_folder": "City Hall"},
            ),
            (
                self.tomas,
                "add_folder by path",
                "add_folder",
                {"folder": "Slips", "parent_folder_path": ports_path},
            ),
            (
                self.rosa,
                "rename_folder by title",
                "rename_folder",
                {"folder_name": "Budget", "in_folder": "City Hall", "new_folder_name": "Bills"},
            ),
            (
                self.tomas,
                "rename_folder by path",
                "rename_folder",
                {"folder_path": json.encode([TEAM, "Ports", "Slips"]), "new_folder_name": "Berths"},
            ),
            (
                self.rosa,
                "move_folder_to_folder by title",
                "move_folder_to_folder",
                {"folder_name": "Bills", "in_folder": "City Hall", "to_folder": "Ports"},
            ),
            (
                self.tomas,
                "move_folder_to_folder by path",
                "move_folder_to_folder",
                {"folder_name": "Berths", "in_folder_path": ports_path, "to_folder_path": city_hall},
            ),
            (
                self.rosa,
                "move_feed_to_folder",
                "move_feed_to_folder",
                {"feed_id": courts.pk, "in_folder": "City Hall", "to_folder": "Ports"},
            ),
            (
                self.tomas,
                "move_feed_to_folders by title",
                "move_feed_to_folders",
                {"feed_id": docks.pk, "in_folders": ["City Hall"], "to_folders": ["Ports"]},
            ),
            (
                self.rosa,
                "move_feed_to_folders by path",
                "move_feed_to_folders",
                {
                    "feed_id": ships.pk,
                    "in_folder_paths": json.encode([[TEAM, "Ports"]]),
                    "to_folder_paths": json.encode([[TEAM, "City Hall"]]),
                },
            ),
            (
                self.tomas,
                "move_feeds_by_folder_to_folder",
                "move_feeds_by_folder_to_folder",
                {"feeds_by_folder": json.encode([[ferries.pk, "Ports"]]), "to_folder": "City Hall"},
            ),
            (self.rosa, "delete_feed by title", "delete_feed", {"feed_id": courts.pk, "in_folder": "Ports"}),
            (
                self.tomas,
                "delete_feed by path",
                "delete_feed",
                {"feed_id": docks.pk, "folder_path": ports_path},
            ),
            (
                self.rosa,
                "delete_feed_by_url",
                "delete_feed_by_url",
                {"url": ships.feed_address, "in_folder": "City Hall"},
            ),
            (
                self.tomas,
                "delete_feeds_by_folder by title",
                "delete_feeds_by_folder",
                {"feeds_by_folder": json.encode([[ferries.pk, "City Hall"]])},
            ),
            (
                self.rosa,
                "delete_feeds_by_folder by path",
                "delete_feeds_by_folder",
                {"feeds_by_folder": json.encode([[self.city.pk, [TEAM, "City Hall"]]])},
            ),
            (
                self.tomas,
                "delete_folder by title",
                "delete_folder",
                {"folder_name": "Bills", "in_folder": "Ports"},
            ),
            (
                self.rosa,
                "delete_folder by path",
                "delete_folder",
                {"folder_path": json.encode([TEAM, "City Hall", "Berths"])},
            ),
        ]

        for member, name, path, data in steps:
            with self.subTest(member=member.username, request=name):
                response = self.send(member, path, **data)
                self.assertEqual(response["code"], 1, response)
                self.assertIn("owner", self.reloaded())

        self.assertEqual(self.blobs(), blobs)
        self.assertEqual(self.subscribed(self.owner), {self.harbor.pk: True, self.weather.pk: True})
        flat_folders = self.flat_folders(self.owner)
        self.assertEqual(
            {path: feed_ids for path, feed_ids in flat_folders.items() if path.startswith(TEAM)},
            {TEAM: [self.harbor.pk], "Harbor Dispatch - City Hall": [], "Harbor Dispatch - Ports": []},
        )
        self.assertEqual(mail.outbox, [])

    def test_a_folder_title_two_team_folders_share_names_neither_of_them(self):
        self.team_folder("Budget", parent=self.city_hall)
        self.team_folder("Budget", parent=self.ports)
        courts = self.site("courts")
        before = self.state()

        shared = self.send(self.marta, "add_url", url=courts.feed_address, folder="Budget", skip_fetch="true")
        member = self.send(self.rosa, "add_url", url=courts.feed_address, folder="Budget", skip_fetch="true")

        self.assertEqual(
            shared, dict(shared, code=-1, message=folder_requests.SHARED_TITLE % {"title": "Budget"})
        )
        # apps/team/test_folder_requests.py: flat-team principle — every active teammate can edit team folders, so
        # rosa is told what marta is, even if legacy members_edit_folders is False.
        self.assertEqual(member["message"], folder_requests.SHARED_TITLE % {"title": "Budget"})
        self.assertEqual(self.state(), before)
        self.stop_member_folder_edits()
        member = self.send(self.rosa, "add_url", url=courts.feed_address, folder="Budget", skip_fetch="true")
        self.assertEqual(member["message"], folder_requests.SHARED_TITLE % {"title": "Budget"})
        self.assertEqual(self.state(), before)
        by_path = json.encode([TEAM, "Ports", "Budget"])
        self.assertEqual(
            self.send(self.marta, "add_url", url=courts.feed_address, folder_path=by_path, skip_fetch="true")[
                "code"
            ],
            1,
        )
        self.assertEqual(
            self.send(
                self.marta,
                "rename_folder",
                folder_name="Budget",
                in_folder="City Hall",
                new_folder_name="Bills",
            )["code"],
            1,
        )
        flat_folders = self.flat_folders(self.rosa)
        self.assertEqual(flat_folders["Harbor Dispatch - Ports - Budget"], [courts.pk])
        self.assertEqual(flat_folders["Harbor Dispatch - City Hall - Bills"], [])


class Test_TeamFolderRequestsManagers(TeamFolderRequestsMixin, TestCase):
    def test_a_manager_adds_sites_and_folders_for_everyone_through_the_personal_endpoints(self):
        courts, budget, docks = (self.site(name) for name in ("courts", "budget", "docks"))
        newsletter = Feed.objects.create(
            feed_address="newsletter:%s:letters" % self.marta.pk, feed_title="Letters", num_subscribers=1
        )
        # apps/team/test_folder_requests.py: a site with one follower may be someone's private address, and isn't
        # added by its id (apps/reader/subscription_batch.py).
        unknown = Feed.objects.create(feed_address="https://unknown.example/feed.xml", num_subscribers=1)
        blobs = self.blobs()

        by_title = self.send(
            self.marta, "add_url", url=courts.feed_address, folder="City Hall", skip_fetch="true"
        )
        by_path = self.send(
            self.marta,
            "add_url",
            url=budget.feed_address,
            folder_path=json.encode([TEAM, "City Hall"]),
            new_folder="Budget",
            skip_fetch="true",
        )
        folder = self.send(self.marta, "add_folder", folder="Archive", parent_folder=TEAM)
        batch = self.send(
            self.marta, "add_feeds", feed_ids=[docks.pk], folder_path=json.encode([TEAM, "Archive"])
        )
        refused = self.send(self.owner, "add_url", url=newsletter.feed_address, folder="City Hall")
        not_by_id = self.send(self.marta, "add_feeds", feed_ids=[unknown.pk], folder="City Hall")

        self.assertEqual([response["code"] for response in (by_title, by_path, folder, batch)], [1, 1, 1, 1])
        self.assertEqual(refused["reason"], "newsletter")
        self.assertEqual([result["code"] for result in not_by_id["results"]], [-1])
        flat_folders = self.flat_folders(self.rosa)
        self.assertEqual(flat_folders["Harbor Dispatch - City Hall"], [self.city.pk, courts.pk])
        self.assertEqual(flat_folders["Harbor Dispatch - City Hall - Budget"], [budget.pk])
        self.assertEqual(flat_folders["Harbor Dispatch - Archive"], [docks.pk])
        self.assertEqual(batch["folders"], self.feed_list(self.marta)["folders"])
        owner_sites = self.subscribed(self.owner)
        self.assertTrue(all(owner_sites[site.pk] for site in (courts, budget, docks)))
        self.assertNotIn(newsletter.pk, owner_sites)
        self.assertNotIn(unknown.pk, owner_sites)
        self.assertEqual(self.blobs(), blobs)
        self.assertNotIn(courts.pk, self.subscribed(self.marta))
        self.assertEqual(
            sorted(
                TeamActivity.objects.filter(team=self.team, actor=self.marta)
                .exclude(action="member_joined")
                .values_list("action", flat=True)
            ),
            ["folder_created", "folder_created", "site_added", "site_added", "site_added"],
        )
        self.assertIn("rosa", self.reloaded())

    def test_a_manager_renames_moves_and_removes_through_the_personal_endpoints_for_everyone(self):
        budget_site, courts = self.site("budget"), self.site("courts")
        self.team_folder("Budget", parent=self.city_hall, feeds=[budget_site])
        self.add_sites(self.ports, courts)
        blobs = self.blobs()

        steps = [
            ("rename_folder", {"folder_name": "Ports", "in_folder": TEAM, "new_folder_name": "Docks"}),
            (
                "move_folder_to_folder",
                {
                    "folder_name": "Budget",
                    "in_folder_path": json.encode([TEAM, "City Hall"]),
                    "to_folder_path": json.encode([TEAM, "Docks"]),
                },
            ),
            (
                "move_feed_to_folders",
                {
                    "feed_id": courts.pk,
                    "in_folder_paths": json.encode([[TEAM, "Docks"]]),
                    "to_folder_paths": json.encode([[TEAM, "City Hall"]]),
                },
            ),
            (
                "move_feed_to_folder",
                {"feed_id": self.city.pk, "in_folder": "City Hall", "to_folder": "Docks"},
            ),
            (
                "move_feeds_by_folder_to_folder",
                {"feeds_by_folder": json.encode([[self.harbor.pk, TEAM]]), "to_folder": "Docks"},
            ),
        ]
        for path, data in steps:
            with self.subTest(request=path):
                self.assertEqual(self.send(self.marta, path, **data)["code"], 1)
        flat_folders = self.flat_folders(self.rosa)
        self.assertEqual(
            {path: sorted(feed_ids) for path, feed_ids in flat_folders.items() if path.startswith(TEAM)},
            {
                TEAM: [],
                "Harbor Dispatch - City Hall": [courts.pk],
                "Harbor Dispatch - Docks": sorted([self.city.pk, self.harbor.pk]),
                "Harbor Dispatch - Docks - Budget": [budget_site.pk],
            },
        )

        removals = [
            ("delete_feed", {"feed_id": courts.pk, "in_folder": "City Hall"}),
            ("delete_feeds_by_folder", {"feeds_by_folder": json.encode([[self.city.pk, "Docks"]])}),
            ("delete_folder", {"folder_path": json.encode([TEAM, "Docks"])}),
        ]
        for path, data in removals:
            with self.subTest(request=path):
                self.assertEqual(self.send(self.marta, path, **data)["code"], 1)
        flat_folders = self.flat_folders(self.rosa)
        self.assertEqual(
            {path: feed_ids for path, feed_ids in flat_folders.items() if path.startswith(TEAM)},
            {TEAM: [], "Harbor Dispatch - City Hall": []},
        )
        self.assertEqual(self.subscribed(self.owner), {self.weather.pk: True})
        self.assertEqual(self.blobs(), blobs)

    def test_a_site_moved_into_several_team_folders_at_once_stays_the_team_s_throughout(self):
        self.team_folder("Archive")
        subscription = UserSubscription.objects.get(user=self.owner, feed=self.city)

        moved = self.send(
            self.marta,
            "move_feed_to_folders",
            feed_id=self.city.pk,
            in_folder_paths=json.encode([[TEAM, "City Hall"]]),
            to_folder_paths=json.encode([[TEAM, "Ports"], [TEAM, "Archive"]]),
        )
        filed = self.send(self.marta, "move_feed_to_folders", feed_id=self.harbor.pk, to_folders=["Ports"])

        self.assertEqual((moved["code"], filed["code"]), (1, 1))
        flat_folders = self.flat_folders(self.rosa)
        self.assertEqual(
            {path: feed_ids for path, feed_ids in flat_folders.items() if path.startswith(TEAM)},
            {
                TEAM: [self.harbor.pk],
                "Harbor Dispatch - Archive": [self.city.pk],
                "Harbor Dispatch - City Hall": [],
                "Harbor Dispatch - Ports": [self.city.pk, self.harbor.pk],
            },
        )
        self.assertEqual(UserSubscription.objects.get(user=self.owner, feed=self.city).pk, subscription.pk)

    def test_a_site_filed_in_team_folders_from_no_folder_passes_the_checks_for_adding_it_by_id(self):
        # apps/team/test_folder_requests.py: a site with one follower may be someone's private address, and goes in
        # by its id only for the one who follows it (apps/reader/subscription_batch.py team_site_refusals).
        unknown = Feed.objects.create(feed_address="https://unknown.example/feed.xml", num_subscribers=1)
        followed = Feed.objects.create(feed_address="https://followed.example/feed.xml", num_subscribers=1)
        self.follow(self.marta, followed)
        before = self.state()

        by_title = self.send(self.marta, "move_feed_to_folders", feed_id=unknown.pk, to_folders=["Ports"])
        by_path = self.send(
            self.marta,
            "move_feed_to_folders",
            feed_id=unknown.pk,
            in_folder_paths=json.encode([]),
            to_folder_paths=json.encode([[TEAM, "Ports"], [TEAM, "City Hall"]]),
        )

        self.assertEqual((by_title["code"], by_path["code"]), (-1, -1))
        self.assertEqual(self.state(), before)
        self.assertEqual(self.reloaded(), set())
        filed = self.send(self.marta, "move_feed_to_folders", feed_id=followed.pk, to_folders=["Ports"])
        self.assertEqual(filed["code"], 1)
        self.assertEqual(self.flat_folders(self.rosa)["Harbor Dispatch - Ports"], [followed.pk])
        self.assertTrue(self.subscribed(self.owner)[followed.pk])

    def test_a_bulk_move_whose_last_site_can_t_move_moves_none_of_them(self):
        # apps/team/test_folder_requests.py: harbor is in the team's top level folder, not City Hall, as a list the
        # client read before another manager's change would have it.
        stale = json.encode([[self.city.pk, "City Hall"], [self.harbor.pk, "City Hall"]])
        before = self.state()
        activity = TeamActivity.objects.filter(team=self.team).count()

        refused = self.send(
            self.marta, "move_feeds_by_folder_to_folder", feeds_by_folder=stale, to_folder="Ports"
        )

        self.assertEqual(refused["code"], -1)
        self.assertEqual(self.state(), before)
        self.assertEqual(TeamActivity.objects.filter(team=self.team).count(), activity)
        self.assertEqual(self.reloaded(), set())
        current = json.encode([[self.city.pk, "City Hall"], [self.harbor.pk, TEAM]])
        self.assertEqual(
            self.send(
                self.marta, "move_feeds_by_folder_to_folder", feeds_by_folder=current, to_folder="Ports"
            )["code"],
            1,
        )
        self.assertEqual(
            self.flat_folders(self.rosa)["Harbor Dispatch - Ports"], [self.city.pk, self.harbor.pk]
        )

    def test_a_bulk_delete_of_team_sites_and_someone_s_own_answers_with_the_folders_left(self):
        deleted = self.send(
            self.marta,
            "delete_feeds_by_folder",
            feeds_by_folder=json.encode([[self.notes.pk, "Mine"], [self.city.pk, "City Hall"]]),
        )

        self.assertEqual(deleted["code"], 1)
        self.assertEqual(deleted["folders"], self.feed_list(self.marta)["folders"])
        self.assertEqual(deleted["folders"][0], {"Mine": []})

    def test_an_owner_or_manager_with_no_folders_of_their_own_deletes_team_sites_in_bulk(self):
        UserSubscriptionFolders.objects.filter(user__in=[self.owner, self.marta]).delete()

        by_manager = self.send(
            self.marta, "delete_feeds_by_folder", feeds_by_folder=json.encode([[self.city.pk, "City Hall"]])
        )
        by_owner = self.send(
            self.owner, "delete_feeds_by_folder", feeds_by_folder=json.encode([[self.harbor.pk, [TEAM]]])
        )

        self.assertEqual((by_manager["code"], by_owner["code"]), (1, 1))
        self.assertEqual(by_owner["folders"], self.feed_list(self.owner)["folders"])
        flat_folders = self.flat_folders(self.rosa)
        self.assertEqual((flat_folders[TEAM], flat_folders["Harbor Dispatch - City Hall"]), ([], []))

    def test_a_move_between_someone_s_own_folders_and_the_team_s_is_refused_both_ways(self):
        before = self.state()
        city_hall = json.encode([[TEAM, "City Hall"]])
        moves = {
            "site into the team": (
                "move_feed_to_folder",
                {"feed_id": self.notes.pk, "in_folder": "Mine", "to_folder": "City Hall"},
            ),
            "site out of the team": (
                "move_feed_to_folder",
                {"feed_id": self.city.pk, "in_folder": "City Hall", "to_folder": "Mine"},
            ),
            "site into the team by path": (
                "move_feed_to_folders",
                {
                    "feed_id": self.notes.pk,
                    "in_folder_paths": json.encode([["Mine"]]),
                    "to_folder_paths": city_hall,
                },
            ),
            "site out of the team by path": (
                "move_feed_to_folders",
                {
                    "feed_id": self.city.pk,
                    "in_folder_paths": city_hall,
                    "to_folder_paths": json.encode([["Mine"]]),
                },
            ),
            "folder into the team": (
                "move_folder_to_folder",
                {"folder_name": "Mine", "in_folder": "", "to_folder": "City Hall"},
            ),
            "folder out of the team": (
                "move_folder_to_folder",
                {"folder_name": "City Hall", "in_folder": TEAM, "to_folder": "Mine"},
            ),
            "sites into the team": (
                "move_feeds_by_folder_to_folder",
                {"feeds_by_folder": json.encode([[self.notes.pk, "Mine"]]), "to_folder": "City Hall"},
            ),
            "sites out of the team": (
                "move_feeds_by_folder_to_folder",
                {"feeds_by_folder": json.encode([[self.city.pk, "City Hall"]]), "to_folder": "Mine"},
            ),
        }

        for name, (path, data) in moves.items():
            with self.subTest(move=name):
                response = self.send(self.marta, path, **data)
                self.assertEqual(
                    (response["code"], response["message"]), (-1, str(folder_requests.ACROSS_FOLDERS))
                )
                self.assertEqual(self.state(), before)
        own_site_into_team = self.send(
            self.rosa, "move_feed_to_folder", feed_id=self.notes.pk, in_folder="Notes", to_folder="City Hall"
        )
        # apps/team/test_folder_requests.py: flat-team principle — every active teammate can edit team folders, so
        # rosa is told what marta is even when legacy members_edit_folders is False.
        self.assertEqual(own_site_into_team["message"], str(folder_requests.ACROSS_FOLDERS))
        self.stop_member_folder_edits()
        own_site_into_team = self.send(
            self.rosa, "move_feed_to_folder", feed_id=self.notes.pk, in_folder="Notes", to_folder="City Hall"
        )
        self.assertEqual(own_site_into_team["message"], str(folder_requests.ACROSS_FOLDERS))
        self.assertEqual(self.state(), before)

    def test_the_team_s_top_level_folder_is_renamed_only_as_the_team(self):
        before = self.state()
        root = json.encode([TEAM])
        changes = {
            "rename by path": ("rename_folder", {"folder_path": root, "new_folder_name": "Bay Desk"}),
            "rename by title": (
                "rename_folder",
                {"folder_name": TEAM, "in_folder": "", "new_folder_name": "Bay"},
            ),
            "delete by path": ("delete_folder", {"folder_path": root}),
            "delete by title": ("delete_folder", {"folder_name": TEAM, "in_folder": ""}),
            "move": ("move_folder_to_folder", {"folder_name": TEAM, "in_folder": "", "to_folder": "Ports"}),
        }

        for user in (self.owner, self.marta):
            for name, (path, data) in changes.items():
                with self.subTest(user=user.username, change=name):
                    response = self.send(user, path, **data)
                    self.assertEqual(
                        (response["code"], response["message"]), (-1, str(folder_requests.TOP_LEVEL_FOLDER))
                    )
                    self.assertEqual(self.state(), before)
        self.team.refresh_from_db()
        self.assertEqual(self.team.name, TEAM)


class Test_TeamFolderRequestsOwnFolders(TeamFolderRequestsMixin, TestCase):
    def test_nobody_s_own_top_level_folder_takes_the_title_the_team_s_has_for_them(self):
        self.own_folders(self.rosa, [{"Notes": [self.notes.pk, {"Harbor Dispatch": []}]}])
        courts = self.site("courts")
        before = self.state()
        refused = {
            "add a folder": ("add_folder", {"folder": "harbor dispatch", "parent_folder": ""}),
            "rename a folder": (
                "rename_folder",
                {"folder_name": "Notes", "in_folder": "", "new_folder_name": TEAM},
            ),
            "rename by path": (
                "rename_folder",
                {"folder_path": json.encode(["Notes"]), "new_folder_name": TEAM},
            ),
            "add a site in a new folder": (
                "add_url",
                {"url": courts.feed_address, "folder": "", "new_folder": TEAM, "skip_fetch": "true"},
            ),
            "add sites in a new folder": ("add_feeds", {"feed_ids": [courts.pk], "new_folder": TEAM}),
            "move a folder to the top level": (
                "move_folder_to_folder",
                {"folder_name": TEAM, "in_folder": "Notes", "to_folder": ""},
            ),
            "move sites to a new folder": (
                "move_feeds_by_folder_to_folder",
                {
                    "feeds_by_folder": json.encode([[self.notes.pk, "Notes"]]),
                    "to_folder": "",
                    "new_folder": TEAM,
                },
            ),
        }
        message = folder_requests.TEAM_TITLE % {"title": TEAM}

        for name, (path, data) in refused.items():
            with self.subTest(change=name):
                response = self.send(self.rosa, path, **data)
                self.assertEqual((response["code"], response["message"]), (-1, message))
                self.assertEqual(self.state(), before)
        nested = self.send(
            self.rosa, "add_folder", folder=TEAM, parent_folder_path=json.encode(["Notes", TEAM])
        )
        self.assertEqual(nested["code"], 1)

    def test_a_saved_feed_order_keeps_the_team_s_folders_out_of_someone_s_own(self):
        team_tree = self.feed_list(self.rosa)["folders"][-1][TEAM]
        later = self.site("later")
        self.follow(self.rosa, later)

        saved = self.send(
            self.rosa,
            "save_feed_order",
            folders=json.encode([later.pk, {TEAM: team_tree[::-1]}, {"Notes": [self.notes.pk]}]),
        )
        self.assertNotEqual(saved.get("code"), -1)
        self.assertEqual(
            json.decode(UserSubscriptionFolders.objects.get(user=self.rosa).folders),
            [later.pk, {"Notes": [self.notes.pk]}],
        )
        self.assertEqual(self.top_level_titles(self.feed_list(self.rosa)["folders"]), ["Notes", TEAM])

        before = self.state()
        changed_team_trees = {
            "a site taken out": [item for item in team_tree if item != self.harbor.pk],
            "a site put in": team_tree + [later.pk],
            "a folder put in": team_tree + [{"Mine": []}],
        }
        for name, changed in changed_team_trees.items():
            with self.subTest(change=name):
                response = self.send(
                    self.rosa,
                    "save_feed_order",
                    folders=json.encode([{"Notes": [self.notes.pk]}, {TEAM: changed}]),
                )
                self.assertEqual(
                    (response["code"], response["message"]), (-1, str(folder_requests.TEAM_ARRANGED))
                )
                self.assertEqual(self.state(), before)

        owner_tree = self.feed_list(self.owner)["folders"]
        self.assertNotEqual(
            self.send(self.owner, "save_feed_order", folders=json.encode(owner_tree)).get("code"), -1
        )
        self.assertEqual(
            json.decode(UserSubscriptionFolders.objects.get(user=self.owner).folders),
            [{"Desk": [self.weather.pk]}],
        )

    def test_a_change_to_someone_s_own_folders_answers_with_the_team_s_folders_too(self):
        later = self.site("later")
        self.follow(self.rosa, later)
        changes = [
            ("add_folder", {"folder": "Later", "parent_folder": ""}),
            ("add_feeds", {"feed_ids": [later.pk], "folder": "Later"}),
            ("move_feed_to_folder", {"feed_id": self.notes.pk, "in_folder": "Notes", "to_folder": "Later"}),
            (
                "move_feed_to_folders",
                {"feed_id": self.notes.pk, "in_folders": ["Later"], "to_folders": ["Notes"]},
            ),
            (
                "move_feeds_by_folder_to_folder",
                {"feeds_by_folder": json.encode([[later.pk, "Later"]]), "to_folder": "Notes"},
            ),
            ("move_folder_to_folder", {"folder_name": "Later", "in_folder": "", "to_folder": "Notes"}),
            ("move_folder_to_folder", {"folder_name": "Gone", "in_folder": "", "to_folder": "Notes"}),
            ("delete_feeds_by_folder", {"feeds_by_folder": json.encode([[later.pk, "Notes"]])}),
            ("delete_folder", {"folder_name": "Later", "in_folder": "Notes"}),
        ]

        for path, data in changes:
            with self.subTest(change=path, data=data):
                response = self.send(self.rosa, path, **data)
                own = json.decode(UserSubscriptionFolders.objects.get(user=self.rosa).folders)
                self.assertEqual(
                    response["folders"], own + [{TEAM: self.feed_list(self.rosa)["folders"][-1][TEAM]}]
                )

    def test_an_older_call_filing_a_site_under_a_team_folder_s_title_files_it_in_someone_s_own_folders(self):
        courts, ports_site, clips, harbor_news = (
            self.site(name) for name in ("courts", "ports", "clips", "harbor-news")
        )
        category = MCategory.objects.create(title=TEAM, feed_ids=[harbor_news.pk])
        self.addCleanup(category.delete)
        team_sites = sorted(TeamFeed.objects.filter(team=self.team).values_list("team_folder_id", "feed_id"))
        client = self.client_for(self.rosa)

        for site, folder, new_folder in (
            (courts, "City Hall", ""),
            (ports_site, TEAM, ""),
            (clips, "Ports", "Clips"),
        ):
            data = {"url": site.feed_address, "folder": folder, "new_folder": new_folder, "callback": "added"}
            response = self.committed(client.get, "/api/add_site", data)
            self.assertIn(b'"code": 1', response.content)
        subscribed = self.committed(client.post, "/categories/subscribe", {"category": TEAM})
        opml = (
            '<?xml version="1.0"?><opml version="1.0"><body>'
            '<outline text="Harbor Dispatch" title="Harbor Dispatch"></outline></body></opml>'
        )
        OPMLImporter(opml, User.objects.get(pk=self.rosa.pk)).process()

        own_folders = [
            {"Notes": [self.notes.pk]},
            {"City Hall": [courts.pk]},
            ports_site.pk,
            {"Ports": [{"Clips": [clips.pk]}]},
            {"Harbor Dispatch 2": [harbor_news.pk]},
        ]
        self.assertEqual(
            json.decode(UserSubscriptionFolders.objects.get(user=self.rosa).folders), own_folders
        )
        self.assertEqual(
            sorted(TeamFeed.objects.filter(team=self.team).values_list("team_folder_id", "feed_id")),
            team_sites,
        )
        team_folder = self.feed_list(self.rosa)["folders"][-1]
        self.assertEqual(list(team_folder), [TEAM])
        self.assertEqual(json.decode(subscribed.content)["folders"][-1], team_folder)


class Test_FolderPathMoves(TeamFolderRequestsMixin, TestCase):
    def test_renaming_or_moving_someone_s_own_folder_takes_what_is_kept_under_its_place_with_it(self):
        rosa = self.rosa
        self.own_folders(rosa, [{"Notes": [self.notes.pk, {"Deep": []}]}, {"Work": []}])
        MFolderAutoMarkRead.save_folder_setting(rosa.pk, "Notes", 3)
        MFolderAutoMarkRead.save_folder_setting(rosa.pk, "Notes - Deep", 5)
        MFolderIcon.save_folder_icon(rosa.pk, "Notes", "emoji", icon_data="📓")
        self.collapse(rosa, "Notes", "starred")
        Profile.objects.filter(user=rosa).update(view_settings=json.encode({"river:Notes": {"r": "unread"}}))
        MBriefingPreferences.objects.create(user_id=rosa.pk, story_sources="folder:Notes")
        MDashboardRiver.objects.create(
            user_id=rosa.pk, river_id="river:Notes", river_side="left", river_order=0
        )
        MSavedSearch.objects.create(user_id=rosa.pk, feed_id="river:Notes", query="ferry")
        self.train_folder(rosa, "Notes - Deep", "tides")
        MUserClassifierNotification.objects.create(
            user_id=rosa.pk,
            classifier_type="title",
            classifier_value="tides",
            scope="folder",
            folder_name="Notes",
        )

        def kept():
            return {
                "auto mark read": self.auto_mark_read(rosa),
                "icons": sorted(icon.folder_title for icon in MFolderIcon.objects(user_id=rosa.pk)),
                "collapsed": self.collapsed(rosa),
                "view settings": sorted(json.decode(Profile.objects.get(user=rosa).view_settings)),
                "briefing": MBriefingPreferences.objects.get(user_id=rosa.pk).story_sources,
                "dashboard": MDashboardRiver.objects.get(user_id=rosa.pk).river_id,
                "saved search": MSavedSearch.objects.get(user_id=rosa.pk).feed_id,
                "training": MClassifierTitle.objects.get(user_id=rosa.pk).folder_name,
                "notification": MUserClassifierNotification.objects.get(user_id=rosa.pk).folder_name,
            }

        self.send(rosa, "rename_folder", folder_name="Notes", in_folder="", new_folder_name="Journal")
        self.assertEqual(
            kept(),
            {
                "auto mark read": {"Journal": 3, "Journal - Deep": 5},
                "icons": ["Journal"],
                "collapsed": ["Journal", "starred"],
                "view settings": ["river:Journal"],
                "briefing": "folder:Journal",
                "dashboard": "river:Journal",
                "saved search": "river:Journal",
                "training": "Journal - Deep",
                "notification": "Journal",
            },
        )

        # apps/team/test_folder_requests.py: a move keeps the folder's title, which the web names it by.
        self.send(rosa, "move_folder_to_folder", folder_name="Journal", in_folder="", to_folder="Work")
        self.assertEqual(
            kept(),
            {
                "auto mark read": {"Work - Journal": 3, "Work - Journal - Deep": 5},
                "icons": ["Journal"],
                "collapsed": ["Journal", "starred"],
                "view settings": ["river:Journal"],
                "briefing": "folder:Journal",
                "dashboard": "river:Journal",
                "saved search": "river:Journal",
                "training": "Work - Journal - Deep",
                "notification": "Work - Journal",
            },
        )

    def test_renaming_someone_s_own_folder_leaves_what_the_web_keeps_under_a_title_their_team_s_still_has(
        self,
    ):
        self.own_folders(self.rosa, [{"Notes": [self.notes.pk]}, {"City Hall": []}])
        self.collapse(self.rosa, "City Hall")
        MFolderAutoMarkRead.save_folder_setting(self.rosa.pk, "City Hall", 3)

        self.send(self.rosa, "rename_folder", folder_name="City Hall", in_folder="", new_folder_name="Town")

        self.assertEqual(self.collapsed(self.rosa), ["City Hall"])
        self.assertEqual(self.auto_mark_read(self.rosa), {"Town": 3})

    def test_a_view_setting_already_at_a_renamed_folder_s_new_place_stays_and_the_old_place_s_goes(self):
        # apps/team/test_folder_requests.py: rosa once had a Journal folder, whose river setting outlived it.
        Profile.objects.filter(user=self.rosa).update(
            view_settings=json.encode({"river:Notes": {"r": "unread"}, "river:Journal": {"r": "all"}})
        )

        self.send(self.rosa, "rename_folder", folder_name="Notes", in_folder="", new_folder_name="Journal")

        self.assertEqual(
            json.decode(Profile.objects.get(user=self.rosa).view_settings), {"river:Journal": {"r": "all"}}
        )

    def queue_path_moves(self):
        """The kwargs of each MoveTeamFolderPaths a change queues, for the test to run when it chooses."""
        queued = []
        self.patch(MoveTeamFolderPaths, "delay", side_effect=lambda **kwargs: queued.append(kwargs))
        return queued

    def test_a_team_folder_s_path_moves_are_made_in_the_order_they_were_made_whichever_task_runs_first(self):
        budget = self.team_folder("Budget", parent=self.city_hall)
        self.train_folder(self.owner, "Harbor Dispatch - City Hall - Budget", "levy")
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch - City Hall - Budget", 2)
        queued = self.queue_path_moves()

        self.post(self.marta, "folders/rename", team_id=self.team.pk, folder_id=budget.pk, title="Bills")
        self.post(
            self.marta, "folders/move", team_id=self.team.pk, folder_id=budget.pk, parent_id=self.ports.pk
        )
        self.post(self.owner, "rename", team_id=self.team.pk, name="Bay Desk")
        self.assertEqual(len(queued), 3)
        for kwargs in reversed(queued):
            MoveTeamFolderPaths.apply(kwargs=kwargs).get()

        self.assertEqual(self.auto_mark_read(self.owner), {"Bay Desk - Ports - Bills": 2})
        self.assertEqual(
            MClassifierTitle.objects.get(user_id=self.owner.pk).folder_name, "Bay Desk - Ports - Bills"
        )
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_a_team_folder_s_path_move_that_failed_is_made_before_a_later_one(self):
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch - City Hall", 7)
        queued = self.queue_path_moves()

        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Council"
        )
        # apps/team/test_folder_requests.py: the account's classifier lock times out on every try of the first move.
        with patch(
            "apps.analyzer.models.classifier_write_lock", side_effect=OperationalError("lock timeout")
        ):
            with self.assertRaises(OperationalError):
                MoveTeamFolderPaths.apply(kwargs=queued[0]).get()
        self.assertEqual(self.auto_mark_read(self.owner), {"Harbor Dispatch - City Hall": 7})
        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Chambers"
        )
        MoveTeamFolderPaths.apply(kwargs=queued[1]).get()
        # apps/team/test_folder_requests.py: the first move's task, retried later, finds it made.
        MoveTeamFolderPaths.apply(kwargs=queued[0]).get()

        self.assertEqual(self.auto_mark_read(self.owner), {"Harbor Dispatch - Chambers": 7})
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_a_team_folder_s_path_move_that_failed_partway_is_finished_by_its_retry(self):
        for user in (self.owner, self.marta, self.rosa):
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Harbor Dispatch - City Hall", 7)
        queued = self.queue_path_moves()
        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Council"
        )
        classifier_write_lock = analyzer_models.classifier_write_lock

        def times_out_for_marta(user_id):
            if user_id == self.marta.pk:
                raise OperationalError("lock timeout")
            return classifier_write_lock(user_id)

        # apps/team/test_folder_requests.py: the owner's move is made and marta's classifier lock times out on every
        # try, the task's own retries included.
        with patch("apps.analyzer.models.classifier_write_lock", side_effect=times_out_for_marta):
            with self.assertRaises(OperationalError):
                MoveTeamFolderPaths.apply(kwargs=queued[0]).get()
        self.assertEqual(self.auto_mark_read(self.owner), {"Harbor Dispatch - Council": 7})
        self.assertEqual(self.auto_mark_read(self.marta), {"Harbor Dispatch - City Hall": 7})

        MoveTeamFolderPaths.apply(kwargs=queued[0]).get()

        for user in (self.owner, self.marta, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(self.auto_mark_read(user), {"Harbor Dispatch - Council": 7})
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_an_account_s_path_move_and_its_count_in_the_queue_commit_together(self):
        self.collapse(self.marta, "City Hall")
        self.queue_path_moves()
        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Council"
        )
        move_folder_path = team_folders.move_folder_path
        moved = []

        def fails_once_after_martas_move(user_id, old_path, new_path, **kwargs):
            move_folder_path(user_id, old_path, new_path, **kwargs)
            moved.append(user_id)
            if user_id == self.marta.pk and moved.count(user_id) == 1:
                # apps/team/test_folder_requests.py: the worker fails once marta's move has run, before the queue
                # counts her done.
                raise RuntimeError("worker went away")

        self.patch(team_folders, "move_folder_path", side_effect=fails_once_after_martas_move)
        with self.assertRaises(RuntimeError):
            team_folders.apply_path_moves(self.team.pk)
        self.assertEqual(self.collapsed(self.marta), ["City Hall"])

        team_folders.apply_path_moves(self.team.pk)

        self.assertEqual(self.collapsed(self.marta), ["Council"])
        self.assertEqual(
            {user_id: moved.count(user_id) for user_id in moved if user_id != self.marta.pk},
            {self.owner.pk: 1, self.rosa.pk: 1, self.tomas.pk: 1},
        )
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_a_path_move_counts_each_account_done_with_one_number_however_many_it_lists(self):
        queued = self.queue_path_moves()
        self.post(self.owner, "rename", team_id=self.team.pk, name="Bay Desk")
        self.assertEqual(len(TeamPathMove.objects.get(team=self.team).moves), 4)

        with CaptureQueriesContext(connection) as queries:
            MoveTeamFolderPaths.apply(kwargs=queued[0]).get()

        counts = [
            query["sql"]
            for query in queries.captured_queries
            if query["sql"].startswith('UPDATE "team_teampathmove"')
        ]
        self.assertEqual(len(counts), 4)
        for sql in counts:
            self.assertRegex(sql, r'^UPDATE "team_teampathmove" SET "moves_done" = \d+ WHERE ')
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_a_team_folder_s_path_move_whose_task_was_lost_is_made_by_the_hourly_task(self):
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch - City Hall", 7)
        lost = self.queue_path_moves()

        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Council"
        )
        self.assertEqual(len(lost), 1)
        self.patch(
            MoveTeamFolderPaths,
            "delay",
            side_effect=lambda **kwargs: MoveTeamFolderPaths.apply(kwargs=kwargs).get(),
        )
        TeamPathMove.objects.filter(team=self.team).update(
            created_date=datetime.datetime.now() - PATH_MOVES_LEFT_AFTER - datetime.timedelta(minutes=1)
        )
        FinishTeamPathMoves.apply().get()

        self.assertEqual(self.auto_mark_read(self.owner), {"Harbor Dispatch - Council": 7})
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_renaming_or_moving_a_team_folder_moves_the_team_s_training_and_each_teammate_s_own_keys(self):
        self.team_folder("Budget", parent=self.city_hall)
        self.train_folder(self.owner, "Harbor Dispatch - City Hall", "council")
        self.train_folder(self.owner, "Harbor Dispatch - City Hall - Budget", "levy")
        # apps/team/test_folder_requests.py: who set each of the team's folder rules goes where the rule goes.
        for title, user in (("council", self.rosa), ("levy", self.tomas)):
            MClassifierTitle.objects(user_id=self.owner.pk, title=title).update(set__trained_by=user.pk)
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch - City Hall", 7)
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch - City Hall - Budget", 2)
        self.collapse(self.rosa, "City Hall")
        MDashboardRiver.objects.create(
            user_id=self.rosa.pk, river_id="river:City Hall", river_side="left", river_order=0
        )
        # apps/team/test_folder_requests.py: marta's feed list calls the team's top level folder by another title,
        # and tomas has a folder of his own with City Hall's title, which his collapsed state may be for.
        TeamMember.objects.filter(user=self.marta).update(folder_title="Harbor Dispatch (Team)")
        MFolderAutoMarkRead.save_folder_setting(self.marta.pk, "Harbor Dispatch (Team) - City Hall", 1)
        self.own_folders(self.tomas, [{"City Hall": []}])
        self.collapse(self.tomas, "City Hall")

        self.send(
            self.marta,
            "rename_folder",
            folder_name="City Hall",
            in_folder="Harbor Dispatch (Team)",
            new_folder_name="Council",
        )

        self.assertEqual(
            self.folder_rules(),
            [
                ("council", "Harbor Dispatch - Council", self.rosa.pk),
                ("levy", "Harbor Dispatch - Council - Budget", self.tomas.pk),
            ],
        )
        self.assertEqual(
            self.auto_mark_read(self.owner),
            {"Harbor Dispatch - Council": 7, "Harbor Dispatch - Council - Budget": 2},
        )
        self.assertEqual(self.auto_mark_read(self.marta), {"Harbor Dispatch (Team) - Council": 1})
        self.assertEqual(self.collapsed(self.rosa), ["Council"])
        self.assertEqual(MDashboardRiver.objects.get(user_id=self.rosa.pk).river_id, "river:Council")
        self.assertEqual(self.collapsed(self.tomas), ["City Hall"])

        self.send(
            self.marta,
            "move_folder_to_folder",
            folder_name="Budget",
            in_folder_path=json.encode(["Harbor Dispatch (Team)", "Council"]),
            to_folder_path=json.encode(["Harbor Dispatch (Team)", "Ports"]),
        )
        self.assertEqual(
            self.auto_mark_read(self.owner),
            {"Harbor Dispatch - Council": 7, "Harbor Dispatch - Ports - Budget": 2},
        )
        self.assertEqual(self.folder_rules()[1], ("levy", "Harbor Dispatch - Ports - Budget", self.tomas.pk))

    def folder_rules(self):
        """(title, folder, who set it) of the owner's folder rules."""
        return sorted(
            (rule.title, rule.folder_name, rule.trained_by)
            for rule in MClassifierTitle.objects(user_id=self.owner.pk)
        )

    def test_renaming_the_team_moves_what_is_kept_under_its_top_level_folder_s_title(self):
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, TEAM, 4)
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch - City Hall", 7)
        self.collapse(self.rosa, TEAM, "Notes")
        MDashboardRiver.objects.create(
            user_id=self.rosa.pk, river_id="river:%s" % TEAM, river_side="left", river_order=0
        )

        self.assertEqual(self.post(self.owner, "rename", team_id=self.team.pk, name="Bay Desk")["code"], 1)

        self.assertEqual(self.auto_mark_read(self.owner), {"Bay Desk": 4, "Bay Desk - City Hall": 7})
        self.assertEqual(self.collapsed(self.rosa), ["Bay Desk", "Notes"])
        self.assertEqual(MDashboardRiver.objects.get(user_id=self.rosa.pk).river_id, "river:Bay Desk")
        self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})


class Test_FolderPathMovesAtOnce(TeamFolderRequestsMixin, TransactionTestCase):
    def test_an_account_saves_training_once_its_path_move_is_made_while_the_team_s_others_wait(self):
        queued = []
        self.patch(MoveTeamFolderPaths, "delay", side_effect=lambda **kwargs: queued.append(kwargs))
        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Council"
        )
        move_folder_path = team_folders.move_folder_path
        saves = []

        def save_owners_training():
            try:
                identity = dict(user_id=self.owner.pk, feed_id=self.city.pk, social_user_id=0, title="levy")
                save_classifier_score(MClassifierTitle, identity, 1)
            finally:
                connection.close()

        def moved_while_the_owner_trains(user_id, old_path, new_path, **kwargs):
            if user_id == self.marta.pk:
                # apps/team/test_folder_requests.py: the owner's move is made and marta's is next, when the owner
                # saves training in another request.
                save = threading.Thread(target=save_owners_training)
                save.start()
                save.join(timeout=5)
                saves.append((save, save.is_alive()))
            return move_folder_path(user_id, old_path, new_path, **kwargs)

        self.patch(team_folders, "move_folder_path", side_effect=moved_while_the_owner_trains)
        try:
            MoveTeamFolderPaths.apply(kwargs=queued[0]).get()
        finally:
            for save, _ in saves:
                save.join(timeout=10)

        self.assertEqual([waited for _, waited in saves], [False])
        self.assertEqual(MClassifierTitle.objects.get(user_id=self.owner.pk).title, "levy")
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())

    def test_an_account_saves_training_once_its_path_move_is_counted_done(self):
        queued = []
        self.patch(MoveTeamFolderPaths, "delay", side_effect=lambda **kwargs: queued.append(kwargs))
        self.post(
            self.marta, "folders/rename", team_id=self.team.pk, folder_id=self.city_hall.pk, title="Council"
        )
        move_folder_path = team_folders.move_folder_path

        def save_martas_training():
            try:
                identity = dict(user_id=self.marta.pk, feed_id=self.city.pk, social_user_id=0, title="levy")
                save_classifier_score(MClassifierTitle, identity, 1)
            finally:
                connection.close()

        save = threading.Thread(target=save_martas_training)
        waited = []

        def moved_while_marta_trains(user_id, old_path, new_path, **kwargs):
            moved = move_folder_path(user_id, old_path, new_path, **kwargs)
            if user_id == self.marta.pk:
                # apps/team/test_folder_requests.py: marta's move has run and the queue hasn't counted her done yet
                # when she saves training in another request.
                save.start()
                save.join(timeout=1)
                waited.append(save.is_alive())
            return moved

        self.patch(team_folders, "move_folder_path", side_effect=moved_while_marta_trains)
        try:
            MoveTeamFolderPaths.apply(kwargs=queued[0]).get()
        finally:
            if save.ident is not None:
                save.join(timeout=10)

        self.assertEqual(waited, [True])
        self.assertFalse(save.is_alive())
        self.assertEqual(MClassifierTitle.objects.get(user_id=self.marta.pk).title, "levy")
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())


class Test_TeamFolderRequestsCost(TeamFolderRequestsMixin, TestCase):
    """The personal folder endpoints, measured for accounts on no team with the same setup on the commit before they
    learned about team folders. A Pro account on no team looks up its team once on each, unless every folder the
    request names is one of its own and it makes no top level folder."""

    # apps/team/test_folder_requests.py: delete_folder, delete_feeds_by_folder and move_feeds_by_folder_to_folder
    # send the backup email of a bulk change, and count its export as apps/feed_import/models.py
    # OPMLExporter.fetch_feeds reads it, every subscription's site in one query.
    BEFORE = {
        "add_url": 27,
        "add_url_by_path": 28,
        "add_feeds": 16,
        "add_folder": 4,
        "delete_feed": 17,
        "delete_feed_by_url": 19,
        "delete_folder": 10,
        "delete_feeds_by_folder": 11,
        "rename_folder": 9,
        "rename_folder_by_path": 10,
        "move_feed_to_folder": 7,
        "move_feed_to_folders": 7,
        "move_folder_to_folder": 11,
        "move_feeds_by_folder_to_folder": 10,
        "save_feed_order": 5,
    }

    def account(self, username, plan):
        user = self.reader(username, plan, premium_expire=self.now + self.days(30))
        sites = [self.site("%s-%s" % (username, number)) for number in range(4)]
        self.own_folders(user, [{"Desk": [sites[0].pk, sites[1].pk]}, {"Other": [sites[2].pk]}])
        return User.objects.get(pk=user.pk), sites

    def sql_count(self, change):
        with CaptureQueriesContext(connection) as queries:
            change()
        return len(queries.captured_queries)

    def posted(self, user, path, data):
        client = self.client_for(user)

        def post():
            response = client.post("/reader/%s" % path, data)
            self.assertEqual(response.status_code, 200)
            self.assertNotEqual(json.decode(response.content).get("code"), -1, (path, response.content))

        return self.sql_count(post)

    def counts(self, plan):
        requests = {
            "add_url": lambda sites: {"url": sites[3].feed_address, "folder": "Desk", "skip_fetch": "true"},
            "add_url_by_path": lambda sites: {
                "url": sites[3].feed_address,
                "folder_path": json.encode(["Desk"]),
                "skip_fetch": "true",
            },
            "add_feeds": lambda sites: {"feed_ids": [sites[3].pk], "folder": "Desk"},
            "add_folder": lambda sites: {"folder": "Inbox", "parent_folder": ""},
            "delete_feed": lambda sites: {"feed_id": sites[0].pk, "in_folder": "Desk"},
            "delete_feed_by_url": lambda sites: {"url": sites[0].feed_address, "in_folder": "Desk"},
            "delete_folder": lambda sites: {
                "folder_name": "Other",
                "in_folder": "",
                "feed_id": [sites[2].pk],
            },
            "delete_feeds_by_folder": lambda sites: {"feeds_by_folder": json.encode([[sites[0].pk, "Desk"]])},
            "rename_folder": lambda sites: {
                "folder_name": "Desk",
                "new_folder_name": "Office",
                "in_folder": "",
            },
            "rename_folder_by_path": lambda sites: {
                "folder_path": json.encode(["Desk"]),
                "new_folder_name": "Office",
            },
            "move_feed_to_folder": lambda sites: {
                "feed_id": sites[0].pk,
                "in_folder": "Desk",
                "to_folder": "Other",
            },
            "move_feed_to_folders": lambda sites: {
                "feed_id": sites[0].pk,
                "in_folders": ["Desk"],
                "to_folders": ["Other"],
            },
            "move_folder_to_folder": lambda sites: {
                "folder_name": "Other",
                "in_folder": "",
                "to_folder": "Desk",
            },
            "move_feeds_by_folder_to_folder": lambda sites: {
                "feeds_by_folder": json.encode([[sites[0].pk, "Desk"]]),
                "to_folder": "Other",
            },
            "save_feed_order": lambda sites: {
                "folders": json.encode([{"Other": [sites[2].pk]}, {"Desk": [sites[1].pk, sites[0].pk]}])
            },
        }
        counts = {}
        for path, data in requests.items():
            user, sites = self.account("%s-%s" % (plan, path.replace("_", "")), plan)
            counts[path] = self.posted(user, path.replace("_by_path", ""), data(sites))
        return counts

    def test_an_account_without_pro_runs_the_same_queries_as_before_and_pro_on_no_team_one_lookup(self):
        own_folders_only = {"delete_feed", "delete_feed_by_url", "save_feed_order"}
        pro_before = dict(self.BEFORE, add_url=28, add_url_by_path=29, add_feeds=17)
        pro = {path: count + (path not in own_folders_only) for path, count in pro_before.items()}

        self.assertEqual(self.counts("archive"), self.BEFORE)
        self.assertEqual(self.counts("pro"), pro)
