"""The team folder endpoints (apps/team/views.py, apps/team/folder_edits.py): every active teammate makes, renames,
moves and deletes team folders, adds, removes and moves their sites, and chooses who gets each folder, who is
assigned to it and its icon. Former teammates, other teams, lapsed teams and logged-out visitors change nothing.
Every change reaches the feed list of everyone who saw the folder before it or sees it after, and nobody else is told
to reload."""

import threading

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, TransactionTestCase

from apps.profile.models import Profile
from apps.reader import models as reader_models
from apps.reader import views as reader_views
from apps.reader.models import UserSubscription
from apps.rss_feeds import models as rss_feeds_models
from apps.rss_feeds.models import Feed
from apps.team import sites
from apps.team import views as team_views
from apps.team.folder_edits import FAILURE_MESSAGES
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
)
from apps.team.tasks import RecountTeamSites
from apps.team.test_sites import TeamSitesMixin
from utils import json_functions as json

ROOT = "Harbor Dispatch"


class TeamFolderEditsMixin(TeamSitesMixin):
    """apps/team/test_folder_edits.py: Harbor Dispatch as TeamFolderCallersMixin makes it: owner, marta the manager,
    rosa and tomas the members, City Hall (city) and harbor in the top level folder, and the owner's own Desk
    (weather)."""

    def edit(self, user, change, **data):
        return self.post(user, "folders/%s" % change, team_id=self.team.pk, **data)

    def listing(self, user):
        return self.get(user, "folders", team_id=self.team.pk)

    def listed(self, user):
        """The listing's folders by path below the team's top level folder."""
        return {" - ".join(folder["path"]): folder for folder in self.listing(user)["folders"]}

    def folder(self, title, parent=None):
        return TeamFolder.objects.get(team=self.team, title=title, parent=parent or self.root)

    def team_paths(self, user):
        """The team folder paths in the person's flat feed list, with the sites in each."""
        flat_folders = self.feed_list(user, flat=True)["flat_folders"]
        return {path: feed_ids for path, feed_ids in flat_folders.items() if path.startswith(ROOT)}

    def assignees(self, folder):
        return set(
            TeamFolderMember.objects.filter(
                team_folder=folder, kind=TeamFolderMember.KIND_ASSIGNED
            ).values_list("user_id", flat=True)
        )

    def folder_state(self):
        """Everything a team folder change writes."""
        return (
            list(TeamFolder.objects.filter(team=self.team).order_by("pk").values()),
            list(
                TeamFeed.objects.filter(team=self.team)
                .order_by("pk")
                .values_list("team_folder_id", "feed_id")
            ),
            sorted(
                TeamFolderMember.objects.filter(team_folder__team=self.team).values_list(
                    "team_folder_id", "user_id", "kind"
                )
            ),
            self.subscribed(self.owner),
            Team.objects.get(pk=self.team.pk).folders_version,
            TeamActivity.objects.filter(team=self.team).count(),
        )

    def activities(self, *actions):
        return [
            (entry.actor.username, entry.action, entry.details)
            for entry in TeamActivity.objects.filter(team=self.team, action__in=actions).order_by("pk")
        ]


class Test_TeamFolderEditRoles(TeamFolderEditsMixin, TestCase):
    def test_a_former_teammate_another_team_and_a_logged_out_visitor_change_nothing(self):
        # apps/team/test_folder_edits.py: flat-team principle — former teammates, another team and logged-out
        # visitors are refused on every endpoint, while an active member can edit even if legacy
        # members_edit_folders is False.
        self.stop_member_folder_edits()
        legal = self.team_folder("Legal", audience=[self.rosa])
        courts = self.site("courts")
        self.assertEqual(
            self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)["code"], 1
        )
        outsider = self.reader("outsider")
        self.create_team(outsider, "Elsewhere")
        changes = [
            ("create", dict(title="")),
            ("rename", dict(folder_id=self.city_hall.pk, title="Town Hall")),
            ("move", dict(folder_id=legal.pk, parent_id=self.city_hall.pk)),
            ("delete", dict(folder_id=self.city_hall.pk)),
            ("audience", dict(folder_id=self.city_hall.pk, audience="chosen", user_ids=[self.rosa.pk])),
            ("assignees", dict(folder_id=self.city_hall.pk, user_ids=[self.rosa.pk])),
            ("icon", dict(folder_id=self.city_hall.pk, icon_type="emoji", icon_data="⚖")),
            ("add_site", dict(folder_id=self.city_hall.pk, feed_id=courts.pk)),
            ("remove_site", dict(folder_id=self.city_hall.pk, feed_id=self.city.pk)),
            (
                "move_site",
                dict(feed_id=self.city.pk, from_folder_id=self.city_hall.pk, to_folder_id=legal.pk),
            ),
        ]
        before = self.folder_state()
        self.reloaded()

        for user, reason in ((self.tomas, "not_found"), (outsider, "not_found")):
            for change, data in changes:
                with self.subTest(user=user.username, change=change):
                    self.assertEqual(self.edit(user, change, **data).get("reason"), reason)
        for change, data in changes:
            with self.subTest(user="logged out", change=change):
                response = self.client_for(None).post(
                    "/team/folders/%s" % change, dict(team_id=self.team.pk, **data)
                )
                self.assertEqual(response.status_code, 403)

        self.assertEqual(self.folder_state(), before)
        self.assertEqual(self.reloaded(), set())
        self.assertEqual(self.listing(self.tomas)["reason"], "not_found")
        self.assertEqual(self.listing(outsider)["reason"], "not_found")
        self.assertEqual(
            self.client_for(None).get("/team/folders", {"team_id": self.team.pk}).status_code, 403
        )

        created = self.edit(self.rosa, "create", title="Courts")
        self.assertEqual(created["code"], 1)
        self.assertEqual(self.edit(self.rosa, "delete", folder_id=created["folder_id"])["code"], 1)

    def test_a_lapsed_teams_folders_stay_and_cannot_be_changed(self):
        self.lapse(self.owner)
        before = self.folder_state()

        response = self.edit(self.owner, "create", title="Courts")
        self.assertEqual(response["reason"], "team_inactive")
        self.assertEqual(
            self.edit(self.owner, "rename", folder_id=self.city_hall.pk, title="Town")["reason"],
            "team_inactive",
        )

        self.assertEqual(self.folder_state(), before)
        self.assertIn("City Hall", self.listed(self.owner))

    def test_a_site_change_naming_no_folder_makes_the_top_level_folder_only_once_it_is_allowed(self):
        TeamFolder.objects.filter(team=self.team).delete()
        courts = self.site("courts")
        before = self.folder_state()

        # apps/team/test_folder_edits.py: a team without its top level folder has no site in it to take out.
        for change in ("remove_site", "move_site"):
            with self.subTest(change=change):
                self.assertEqual(self.edit(self.marta, change, feed_id=self.city.pk)["reason"], "not_found")
        self.assertEqual(self.folder_state(), before)

        self.lapse(self.owner)
        lapsed = self.folder_state()
        for change, feed in (("add_site", courts), ("remove_site", self.city), ("move_site", self.city)):
            with self.subTest(change=change, team="lapsed"):
                self.assertEqual(self.edit(self.owner, change, feed_id=feed.pk)["reason"], "team_inactive")
        self.assertEqual(self.folder_state(), lapsed)


class Test_TeamFolderEdits(TeamFolderEditsMixin, TestCase):
    def test_the_owner_and_a_manager_make_rename_and_move_folders_for_everyone(self):
        self.assertEqual(
            self.team_paths(self.rosa), {ROOT: [self.harbor.pk], ROOT + " - City Hall": [self.city.pk]}
        )

        response = self.edit(self.marta, "create", title="Courts")
        courts = TeamFolder.objects.get(pk=response["folder_id"])
        self.assertEqual(
            (courts.parent_id, courts.read_mode, courts.audience), (self.root.pk, "shared", "everyone")
        )
        filings_id = self.edit(self.owner, "create", title="Filings", parent_id=courts.pk)["folder_id"]
        self.assertIn(ROOT + " - Courts - Filings", self.team_paths(self.rosa))
        self.edit(self.marta, "rename", folder_id=courts.pk, title="Legal")
        self.assertEqual(
            sorted(self.team_paths(self.rosa)),
            [ROOT, ROOT + " - City Hall", ROOT + " - Legal", ROOT + " - Legal - Filings"],
        )
        response = self.edit(self.owner, "move", folder_id=filings_id, parent_id=self.city_hall.pk)

        self.assertEqual(
            [folder["path"] for folder in response["folders"]],
            [[], ["City Hall"], ["City Hall", "Filings"], ["Legal"]],
        )
        self.assertEqual(
            self.team_paths(self.rosa),
            {
                ROOT: [self.harbor.pk],
                ROOT + " - City Hall": [self.city.pk],
                ROOT + " - City Hall - Filings": [],
                ROOT + " - Legal": [],
            },
        )
        self.assertEqual(
            self.activities("folder_created", "folder_renamed", "folder_moved"),
            [
                ("marta", "folder_created", {"folder_id": courts.pk, "folder_path": ["Courts"]}),
                ("owner", "folder_created", {"folder_id": filings_id, "folder_path": ["Courts", "Filings"]}),
                (
                    "marta",
                    "folder_renamed",
                    {"folder_id": courts.pk, "old_path": ["Courts"], "folder_path": ["Legal"]},
                ),
                (
                    "owner",
                    "folder_moved",
                    {
                        "folder_id": filings_id,
                        "old_path": ["Legal", "Filings"],
                        "folder_path": ["City Hall", "Filings"],
                        "unassigned_user_ids": [],
                    },
                ),
            ],
        )

    def test_a_title_is_one_line_without_a_dash_between_spaces_and_unique_among_its_siblings(self):
        ports = self.team_folder("Ports")
        self.team_folder("Budget", parent=self.city_hall)
        budget = self.team_folder("budget", parent=ports)

        for title, reason in (
            ("", "invalid_folder_title"),
            ("   ", "invalid_folder_title"),
            ("x" * 256, "invalid_folder_title"),
            ("Courts\nAppeals", "invalid_folder_title"),
            ("Courts - Appeals", "folder_title_dash"),
            ("city hall", "folder_title_taken"),
        ):
            with self.subTest(title=title):
                self.assertEqual(self.edit(self.marta, "create", title=title)["reason"], reason)
        self.assertEqual(
            self.edit(self.marta, "rename", folder_id=ports.pk, title="CITY HALL")["reason"],
            "folder_title_taken",
        )
        self.assertEqual(
            self.edit(self.marta, "move", folder_id=budget.pk, parent_id=self.city_hall.pk)["reason"],
            "folder_title_taken",
        )

        self.assertEqual(
            self.edit(self.marta, "rename", folder_id=self.city_hall.pk, title="CITY HALL")["code"], 1
        )
        self.assertEqual(self.edit(self.marta, "create", title="City Hall", parent_id=ports.pk)["code"], 1)
        self.assertEqual(self.edit(self.marta, "create", title="Courts-Appeals " + "x" * 240)["code"], 1)
        self.assertEqual(
            sorted(
                TeamFolder.objects.filter(team=self.team, parent=self.root).values_list("title", flat=True)
            ),
            ["CITY HALL", "Courts-Appeals " + "x" * 240, "Ports"],
        )

    def test_a_folder_never_moves_into_itself_or_a_folder_inside_it(self):
        budget = self.team_folder("Budget", parent=self.city_hall)
        ward = self.team_folder("Ward", parent=budget)
        outsider = self.reader("outsider")
        elsewhere_root = TeamFolder.root_of(self.create_team(outsider, "Elsewhere"))
        before = self.folder_state()

        for parent, reason in (
            (self.city_hall, "folder_into_itself"),
            (budget, "folder_into_itself"),
            (ward, "folder_into_itself"),
            (elsewhere_root, "not_found"),
        ):
            with self.subTest(parent=parent.title):
                response = self.edit(self.marta, "move", folder_id=self.city_hall.pk, parent_id=parent.pk)
                self.assertEqual(response["reason"], reason)
        self.assertEqual(self.edit(self.marta, "move", folder_id=self.root.pk)["reason"], "top_level_folder")

        self.assertEqual(self.folder_state(), before)
        self.assertEqual(self.edit(self.marta, "move", folder_id=ward.pk)["code"], 1)
        self.assertEqual(TeamFolder.objects.get(pk=ward.pk).parent_id, self.root.pk)

    def test_deleting_a_folder_takes_its_folders_and_sites_and_the_owner_keeps_what_they_file_or_another_folder_holds(
        self,
    ):
        budget_site, courts = self.site("budget"), self.site("courts")
        budget = self.team_folder("Budget", parent=self.city_hall, feeds=[budget_site, self.weather, courts])
        ports = self.team_folder("Ports", feeds=[courts])
        self.assertEqual(self.subscribed(self.owner)[self.weather.pk], True)
        self.feed_list(self.rosa)
        self.reloaded()

        response = self.edit(self.marta, "delete", folder_id=self.city_hall.pk)

        self.assertEqual([folder["path"] for folder in response["folders"]], [[], ["Ports"]])
        self.assertFalse(TeamFolder.objects.filter(pk__in=[self.city_hall.pk, budget.pk]).exists())
        self.assertEqual(
            list(TeamFeed.objects.filter(team=self.team).values_list("team_folder_id", "feed_id")),
            [(self.root.pk, self.harbor.pk), (ports.pk, courts.pk)],
        )
        # apps/team/test_folder_edits.py: weather stays in the owner's own Desk and courts in the team's Ports.
        self.assertEqual(
            self.subscribed(self.owner), {self.harbor.pk: True, self.weather.pk: True, courts.pk: True}
        )
        self.assertEqual(self.team_paths(self.rosa), {ROOT: [self.harbor.pk], ROOT + " - Ports": [courts.pk]})
        self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})
        self.assertEqual(
            self.activities("folder_deleted"),
            [
                (
                    "marta",
                    "folder_deleted",
                    {
                        "folder_id": self.city_hall.pk,
                        "folder_path": ["City Hall"],
                        "folder_count": 2,
                        "site_count": 4,
                    },
                )
            ],
        )

    def test_deleting_a_folder_tells_everyone_at_once_and_recounts_its_sites_later_in_batches(self):
        self.patch(sites, "RECOUNT_BATCH_SIZE", new=2)
        wards = [self.site("ward-%s" % number) for number in range(4)]
        self.add_sites(self.city_hall, *wards)
        ended_ids = sorted([self.city.pk] + [ward.pk for ward in wards])
        queued = self.patch(RecountTeamSites, "delay")
        self.reloaded()

        def subscriber_counts():
            return set(Feed.objects.filter(pk__in=ended_ids).values_list("num_subscribers", flat=True))

        self.assertEqual(self.edit(self.marta, "delete", folder_id=self.city_hall.pk)["code"], 1)

        self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})
        self.assertEqual(subscriber_counts(), {20})
        batches = [call.kwargs["feed_ids"] for call in queued.call_args_list]
        self.assertEqual(sorted(feed_id for batch in batches for feed_id in batch), ended_ids)
        self.assertLessEqual(max(len(batch) for batch in batches), 2)

        for batch in batches:
            RecountTeamSites.apply(kwargs=dict(feed_ids=batch)).get()

        self.assertEqual(subscriber_counts(), {0})

    def test_everyone_is_told_of_a_site_added_whatever_its_first_fetch_does(self):
        def finds_no_feed(feed, **kwargs):
            return None

        def leaves_no_feed(feed, **kwargs):
            Feed.objects.filter(pk=feed.pk).delete()
            return None

        def times_out(feed, **kwargs):
            raise TimeoutError("The site took too long to answer.")

        update = self.patch(Feed, "update", autospec=True)
        for fetch in (finds_no_feed, leaves_no_feed, times_out):
            with self.subTest(fetch=fetch.__name__):
                site = self.site(fetch.__name__)
                # apps/team/test_folder_edits.py: a site last fetched days ago is fetched as it joins the team.
                Feed.objects.filter(pk=site.pk).update(last_update=self.now - self.days(2))
                update.side_effect = fetch
                self.reloaded()

                if fetch is times_out:
                    with self.assertRaises(TimeoutError):
                        self.edit(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=site.pk)
                else:
                    response = self.edit(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=site.pk)
                    self.assertEqual(response["code"], 1)

                self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})
        # apps/team/test_folder_edits.py: a site still there after a fetch that named no feed is set up as the
        # team's all the same, down to its subscriber count.
        self.assertEqual(Feed.objects.get(feed_title="finds_no_feed").num_subscribers, 1)

    def test_a_site_moves_between_folders_and_stays_the_teams(self):
        ports = self.team_folder("Ports", feeds=[self.harbor])
        subscription_id = self.sub(self.owner, self.city).pk

        self.edit(
            self.marta,
            "move_site",
            feed_id=self.city.pk,
            from_folder_id=self.city_hall.pk,
            to_folder_id=ports.pk,
        )
        # apps/team/test_folder_edits.py: Ports holds harbor already, so it is only taken out of the top level folder.
        self.edit(self.marta, "move_site", feed_id=self.harbor.pk, to_folder_id=ports.pk)

        # apps/team/test_folder_edits.py: a folder lists its sites in the order they joined the team.
        self.assertEqual(
            self.team_paths(self.rosa),
            {ROOT: [], ROOT + " - City Hall": [], ROOT + " - Ports": [self.city.pk, self.harbor.pk]},
        )
        self.assertEqual(self.sub(self.owner, self.city).pk, subscription_id)
        self.assertEqual(self.subscribed(self.owner)[self.harbor.pk], True)
        self.assertEqual(
            [
                (actor, details["feed_id"], details["from_path"], details["folder_path"])
                for actor, _, details in self.activities("site_moved")
            ],
            [("marta", self.city.pk, ["City Hall"], ["Ports"]), ("marta", self.harbor.pk, [], ["Ports"])],
        )

    def test_a_site_is_added_by_address_or_id_and_newsletters_and_a_full_team_are_refused(self):
        # apps/team/test_folder_edits.py: the test sites' hosts don't resolve.
        self.patch(team_views, "validate_public_url")
        self.patch(rss_feeds_models, "validate_public_url")
        courts = self.site("courts")
        newsletter = Feed.objects.create(feed_address="newsletter:marta-letters", feed_title="Letters")

        # apps/team/test_folder_edits.py: a site with one follower may be someone's private address, so it goes in
        # by its id only for the one who follows it (apps/reader/subscription_batch.py team_site_refusals).
        unknown = Feed.objects.create(feed_address="https://unknown.example/feed.xml", num_subscribers=1)

        response = self.edit(self.marta, "add_site", folder_id=self.city_hall.pk, url=courts.feed_address)
        self.assertEqual(response["feed_id"], courts.pk)
        self.assertEqual(self.edit(self.marta, "add_site", feed_id=newsletter.pk)["reason"], "newsletter")
        self.assertEqual(self.edit(self.marta, "add_site", feed_id=unknown.pk)["reason"], "not_by_id")
        self.patch(Profile, "PRO_FEED_LIMIT", new=4)
        response = self.edit(self.marta, "add_site", feed_id=self.site("tips").pk)
        self.assertEqual(response["reason"], "site_limit")
        # apps/team/test_folder_edits.py: making room is the owner's to do, so the message names them.
        self.assertIn("owner", response["message"])

        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, courts.pk])
        self.assertEqual(self.team_feed_ids(self.root), [self.harbor.pk])
        self.assertNotIn(newsletter.pk, self.subscribed(self.owner))
        self.assertNotIn(unknown.pk, self.subscribed(self.owner))
        self.assertEqual(
            [
                (actor, details["feed_id"], details["folder_path"])
                for actor, _, details in self.activities("site_added")
            ][-1],
            ("marta", courts.pk, ["City Hall"]),
        )
        self.follow(self.marta, unknown)
        self.assertEqual(
            self.edit(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=unknown.pk)["code"], 1
        )

    def test_a_folder_takes_the_icon_a_personal_folder_takes(self):
        self.edit(
            self.marta,
            "icon",
            folder_id=self.city_hall.pk,
            icon_type="preset",
            icon_data="landmark",
            icon_color="#356a9c",
        )

        self.assertEqual(
            self.listed(self.rosa)["City Hall"]["icon"],
            {"icon_type": "preset", "icon_data": "landmark", "icon_color": "#356a9c", "icon_set": "lucide"},
        )
        self.assertEqual(
            self.feed_list(self.rosa)["folder_icons"][ROOT + " - City Hall"]["icon_data"], "landmark"
        )
        for data in (
            dict(icon_type="sticker", icon_data="x"),
            dict(icon_type="preset", icon_data="Not A Name"),
            dict(icon_type="preset", icon_data="landmark", icon_color="red"),
        ):
            with self.subTest(**data):
                self.assertEqual(
                    self.edit(self.marta, "icon", folder_id=self.city_hall.pk, **data)["reason"],
                    "invalid_icon",
                )
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).icon_data, "landmark")

        self.edit(self.marta, "icon", folder_id=self.city_hall.pk, icon_type="none")

        self.assertIsNone(self.listed(self.rosa)["City Hall"]["icon"])
        self.assertEqual(
            [details["icon_type"] for _, _, details in self.activities("folder_icon_changed")],
            ["preset", "none"],
        )


class Test_TeamFolderAudiences(TeamFolderEditsMixin, TestCase):
    def test_narrowing_who_gets_a_folder_takes_it_from_the_others_feed_lists_and_assignments(self):
        TeamFolderMember.objects.bulk_create(
            [
                TeamFolderMember(team_folder=self.city_hall, user=user, kind=TeamFolderMember.KIND_ASSIGNED)
                for user in (self.rosa, self.tomas)
            ]
        )
        Team.bump_folders_version(self.team.pk)
        self.assertIn(ROOT + " - City Hall", self.team_paths(self.tomas))
        self.reloaded()

        self.edit(
            self.marta, "audience", folder_id=self.city_hall.pk, audience="chosen", user_ids=[self.rosa.pk]
        )

        self.assertNotIn(ROOT + " - City Hall", self.team_paths(self.tomas))
        self.assertIn(ROOT + " - City Hall", self.team_paths(self.rosa))
        self.assertEqual(self.assignees(self.city_hall), {self.rosa.pk})
        city_hall = self.listed(self.marta)["City Hall"]
        self.assertEqual(
            (city_hall["audience"], city_hall["effective_audience"], city_hall["assignees"]),
            (sorted([self.owner.pk, self.rosa.pk]),) * 2 + ([self.rosa.pk],),
        )
        self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})
        self.assertEqual(
            self.activities("folder_audience_changed")[0],
            (
                "marta",
                "folder_audience_changed",
                {
                    "folder_id": self.city_hall.pk,
                    "folder_path": ["City Hall"],
                    "audience": "chosen",
                    "user_ids": sorted([self.owner.pk, self.rosa.pk]),
                    "usernames": ["owner", "rosa"],
                    "unassigned_user_ids": [self.tomas.pk],
                },
            ),
        )

        # apps/team/test_folder_edits.py: widening tells only those who see it now and saw it before.
        self.edit(
            self.marta,
            "audience",
            folder_id=self.city_hall.pk,
            audience="chosen",
            user_ids=[self.rosa.pk, self.tomas.pk],
        )

        self.assertEqual(self.reloaded(), {"owner", "rosa", "tomas"})
        self.assertIn(ROOT + " - City Hall", self.team_paths(self.tomas))

    def test_a_folder_inside_another_is_seen_only_by_those_who_see_the_one_above(self):
        legal = self.team_folder("Legal", audience=[self.rosa])
        filings = self.team_folder("Filings", parent=legal)

        response = self.edit(
            self.marta,
            "audience",
            folder_id=filings.pk,
            audience="chosen",
            user_ids=[self.rosa.pk, self.tomas.pk],
        )

        self.assertEqual(response["code"], 1)
        filings_listed = self.listed(self.marta)["Legal - Filings"]
        self.assertEqual(filings_listed["audience"], sorted([self.owner.pk, self.rosa.pk, self.tomas.pk]))
        self.assertEqual(filings_listed["effective_audience"], sorted([self.owner.pk, self.rosa.pk]))
        self.assertNotIn(ROOT + " - Legal - Filings", self.team_paths(self.tomas))
        self.assertIn(ROOT + " - Legal - Filings", self.team_paths(self.rosa))

    def test_only_teammates_who_get_a_folder_can_be_assigned_to_it(self):
        legal = self.team_folder("Legal", audience=[self.rosa])
        # apps/team/test_folder_edits.py: shared with everyone, inside a folder only rosa and the owner get.
        filings = self.team_folder("Filings", parent=legal)
        outsider = self.reader("outsider")

        for folder, user, reason in (
            (legal, self.tomas, "assignee_cannot_see"),
            (filings, self.tomas, "assignee_cannot_see"),
            (legal, outsider, "not_teammate"),
        ):
            with self.subTest(folder=folder.title, user=user.username):
                response = self.edit(
                    self.marta, "assignees", folder_id=folder.pk, user_ids=[self.rosa.pk, user.pk]
                )
                self.assertEqual(response["reason"], reason)
        self.assertEqual(self.assignees(legal) | self.assignees(filings), set())

        self.edit(self.marta, "assignees", folder_id=filings.pk, user_ids=[self.rosa.pk, self.owner.pk])
        self.edit(self.marta, "assignees", user_ids=[self.tomas.pk])

        self.assertEqual(self.assignees(filings), {self.rosa.pk, self.owner.pk})
        self.assertEqual(self.assignees(self.root), {self.tomas.pk})
        self.assertEqual(
            self.feed_list(self.rosa)["team_folders"][ROOT + " - Legal - Filings"]["assignees"],
            sorted([self.owner.pk, self.rosa.pk]),
        )
        self.assertEqual(
            [
                (actor, details["folder_path"], details["usernames"])
                for actor, _, details in self.activities("folder_assignees_changed")
            ],
            [("marta", ["Legal", "Filings"], ["owner", "rosa"]), ("marta", [], ["tomas"])],
        )

    def test_moving_a_folder_under_one_fewer_people_get_drops_the_assignees_left_out(self):
        legal = self.team_folder("Legal", audience=[self.rosa])
        self.edit(
            self.marta, "assignees", folder_id=self.city_hall.pk, user_ids=[self.rosa.pk, self.tomas.pk]
        )

        self.edit(self.marta, "move", folder_id=self.city_hall.pk, parent_id=legal.pk)

        self.assertEqual(self.assignees(self.city_hall), {self.rosa.pk})
        self.assertNotIn(ROOT + " - Legal - City Hall", self.team_paths(self.tomas))


class Test_TeamFolderListing(TeamFolderEditsMixin, TestCase):
    def test_every_active_teammate_lists_every_team_folder_in_the_team_dialog(self):
        brief = self.site("brief")
        legal = self.team_folder(
            "Legal", audience=[self.rosa], assigned=[self.rosa], feeds=[brief, self.city]
        )
        UserSubscription.objects.filter(user=self.owner, feed=self.city).update(active=False)

        manager = self.listing(self.marta)
        member = self.listing(self.tomas)

        # apps/team/test_folder_edits.py: flat-team principle — every active teammate lists every team folder in
        # the team dialog, while feed-list audience narrowing still hides Legal from tomas's feed list.
        self.assertEqual((manager["can_edit"], member["can_edit"]), (True, True))
        self.assertEqual([folder["path"] for folder in manager["folders"]], [[], ["City Hall"], ["Legal"]])
        self.assertEqual([folder["path"] for folder in member["folders"]], [[], ["City Hall"], ["Legal"]])
        self.assertEqual(
            [folder["path"] for folder in self.listing(self.rosa)["folders"]], [[], ["City Hall"], ["Legal"]]
        )
        self.assertNotIn(ROOT + " - Legal", self.team_paths(self.tomas))
        self.assertEqual(
            [(person["username"], person["role"]) for person in manager["members"]],
            [("owner", "owner"), ("marta", "manager"), ("rosa", "member"), ("tomas", "member")],
        )
        root, city_hall, legal_listed = manager["folders"]
        self.assertEqual((root["id"], root["parent_id"], root["title"]), (self.root.pk, None, ROOT))
        self.assertEqual(
            {
                key: legal_listed[key]
                for key in (
                    "id",
                    "parent_id",
                    "title",
                    "read_mode",
                    "audience",
                    "effective_audience",
                    "assignees",
                )
            },
            {
                "id": legal.pk,
                "parent_id": self.root.pk,
                "title": "Legal",
                "read_mode": "shared",
                "audience": sorted([self.owner.pk, self.rosa.pk]),
                "effective_audience": sorted([self.owner.pk, self.rosa.pk]),
                "assignees": [self.rosa.pk],
            },
        )
        city_site = legal_listed["sites"][1]
        self.assertEqual(
            (city_site["feed_id"], city_site["feed_title"], city_site["also_in"], city_site["muted"]),
            (self.city.pk, "city", [self.city_hall.pk], True),
        )
        self.assertEqual(city_site["favicon_url"], self.city.favicon_url)
        # apps/team/test_folder_edits.py: tomas lists Legal in the team dialog too, so city names Legal in also_in.
        self.assertEqual(member["folders"][1]["sites"][0]["also_in"], [legal.pk])

    def test_a_new_team_lists_its_empty_top_level_folder(self):
        TeamFolder.objects.filter(team=self.team).delete()

        folders = self.listing(self.owner)["folders"]

        self.assertEqual(
            [(folder["id"], folder["title"], folder["sites"]) for folder in folders], [(None, ROOT, [])]
        )
        response = self.edit(self.marta, "add_site", feed_id=self.city.pk)
        self.assertEqual([folder["path"] for folder in response["folders"]], [[]])
        self.assertEqual(response["folders"][0]["sites"][0]["feed_id"], self.city.pk)


class Test_TeamFolderReloads(TeamFolderEditsMixin, TestCase):
    def test_reload_goes_to_exactly_those_who_saw_the_folder_before_or_see_it_after(self):
        # apps/team/test_folder_edits.py: marta makes every change from outside both folders' audiences, so she is
        # never told.
        legal = self.team_folder("Legal", audience=[self.rosa])
        ports = self.team_folder("Ports", audience=[self.tomas])
        courts = self.site("courts")
        self.reloaded()

        filings_id = self.edit(self.marta, "create", title="Filings", parent_id=legal.pk)["folder_id"]
        self.assertEqual(self.reloaded(), {"owner", "rosa"})
        self.edit(self.marta, "rename", folder_id=filings_id, title="Briefs")
        self.assertEqual(self.reloaded(), {"owner", "rosa"})
        self.edit(self.marta, "move", folder_id=filings_id, parent_id=ports.pk)
        self.assertEqual(self.reloaded(), {"owner", "rosa", "tomas"})
        self.edit(self.marta, "assignees", folder_id=filings_id, user_ids=[self.tomas.pk])
        self.assertEqual(self.reloaded(), {"owner", "tomas"})
        self.edit(self.marta, "icon", folder_id=filings_id, icon_type="emoji", icon_data="⚖")
        self.assertEqual(self.reloaded(), {"owner", "tomas"})
        self.edit(self.marta, "add_site", folder_id=legal.pk, feed_id=courts.pk)
        self.assertEqual(self.reloaded(), {"owner", "rosa"})
        self.edit(self.marta, "move_site", feed_id=courts.pk, from_folder_id=legal.pk, to_folder_id=ports.pk)
        self.assertEqual(self.reloaded(), {"owner", "rosa", "tomas"})
        self.edit(self.marta, "delete", folder_id=ports.pk)
        self.assertEqual(self.reloaded(), {"owner", "tomas"})
        self.assertEqual(TeamFolder.objects.filter(team=self.team).count(), 3)


class Test_TeamFoldersAtOnce(TeamFolderEditsMixin, TransactionTestCase):
    def request(self, user, change, **data):
        client = self.client_for(user)
        return lambda: json.decode(
            client.post("/team/folders/%s" % change, dict(team_id=self.team.pk, **data)).content
        )

    def test_two_managers_giving_two_folders_one_title_at_once_make_one(self):
        first, second = self.while_held(
            self.team.lock,
            self.request(self.marta, "create", title="Courts"),
            self.request(self.owner, "create", title="courts"),
        )

        self.assertEqual((first["code"], second["reason"]), (1, "folder_title_taken"))
        self.assertEqual(
            list(
                TeamFolder.objects.filter(team=self.team, title__iexact="courts").values_list(
                    "title", flat=True
                )
            ),
            ["courts"],
        )

    def test_two_managers_adding_one_site_at_once_add_it_once(self):
        courts = self.site("courts")

        first, second = self.while_held(
            self.team.lock,
            self.request(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=courts.pk),
            self.request(self.owner, "add_site", folder_id=self.city_hall.pk, feed_id=courts.pk),
        )

        self.assertEqual((first["code"], second["code"]), (1, 1))
        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, courts.pk])
        self.assertEqual(UserSubscription.objects.filter(feed=courts).count(), 1)

    def test_a_site_added_to_a_folder_as_it_is_deleted_is_left_nowhere(self):
        courts = self.site("courts")

        deleted, added = self.while_held(
            self.team.lock,
            self.request(self.marta, "add_site", folder_id=self.city_hall.pk, feed_id=courts.pk),
            self.request(self.owner, "delete", folder_id=self.city_hall.pk),
        )

        self.assertEqual((deleted["code"], added["reason"]), (1, "not_found"))
        self.assertFalse(TeamFeed.objects.filter(feed=courts).exists())
        self.assertNotIn(courts.pk, self.subscribed(self.owner))
        self.assertNotIn(self.city.pk, self.subscribed(self.owner))

    def test_a_teammate_removed_while_their_change_waits_is_refused(self):
        def remove():
            TeamMember.objects.filter(user=self.marta).update(status=TeamMember.STATUS_REMOVED)

        _, response = self.while_held(
            self.team.lock, self.request(self.marta, "create", title="Courts"), remove
        )

        self.assertEqual(response["reason"], "not_allowed")
        self.assertFalse(TeamFolder.objects.filter(title="Courts").exists())

    def test_a_teammate_removed_while_adding_to_a_new_teams_top_level_folder_makes_nothing(self):
        TeamFolder.objects.filter(team=self.team).delete()
        Team.bump_folders_version(self.team.pk)
        courts = self.site("courts")
        client = self.client_for(self.marta)
        before = self.folder_state()

        def remove():
            TeamMember.objects.filter(user=self.marta).update(status=TeamMember.STATUS_REMOVED)

        # apps/team/test_folder_edits.py: the personal endpoint, naming the team's top level folder by its title.
        _, response = self.while_held(
            self.team.lock,
            lambda: json.decode(
                client.post("/reader/add_feeds", {"feed_ids": [courts.pk], "folder": ROOT}).content
            ),
            remove,
        )

        self.assertEqual((response["code"], response["message"]), (-1, str(FAILURE_MESSAGES["not_allowed"])))
        self.assertEqual(self.folder_state(), before)

    def in_another_request(self, request):
        """apps/team/test_folder_edits.py: request runs in a second thread, which is given a second to finish.
        Returns a function that waits for it and returns what it answered."""
        answers = []

        def run():
            try:
                answers.append(request())
            finally:
                connection.close()

        thread = threading.Thread(target=run)
        thread.start()
        thread.join(timeout=1)

        def answer():
            thread.join(timeout=10)
            return answers[0]

        return answer

    def test_an_owner_filing_a_team_site_as_a_manager_takes_it_out_of_the_team_keeps_it(self):
        # apps/team/test_folder_edits.py: the test sites' hosts don't resolve.
        self.patch(reader_views, "validate_public_url")
        self.patch(rss_feeds_models, "validate_public_url")
        removal = self.request(self.marta, "remove_site", folder_id=self.root.pk, feed_id=self.harbor.pk)
        file_in_folder = reader_models.add_object_to_folder
        removals = []

        def filed_as_the_manager_removes_it(*args):
            # apps/team/test_folder_edits.py: marta takes harbor out of its one team folder just as the owner's
            # add files it in their own Desk.
            removals.append(self.in_another_request(removal))
            return file_in_folder(*args)

        self.patch(reader_models, "add_object_to_folder", side_effect=filed_as_the_manager_removes_it)
        added = self.client_for(self.owner).post(
            "/reader/add_url", {"url": self.harbor.feed_address, "folder": "Desk", "skip_fetch": "true"}
        )
        removed = removals[0]()

        self.assertEqual((json.decode(added.content)["code"], removed["code"]), (1, 1))
        self.assertFalse(TeamFeed.objects.filter(feed=self.harbor).exists())
        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk, self.harbor.pk]}])
        self.assertEqual(self.subscribed(self.owner).get(self.harbor.pk), True)
