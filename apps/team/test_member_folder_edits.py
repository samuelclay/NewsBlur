"""Flat-team folder editing (apps/team/models.py TeamMember.can_edit_folders, Team.members_edit_folders): under
the Flat-Team Principle every active teammate can edit every team folder (including folders narrowed outside their
own feed-list audience), `members_edit_folders` is always True, `can_change_members_edit_folders` is always False,
and the legacy `POST /team/members_edit_folders` endpoint is a no-op for active teammates. Non-members, removed
teammates, and inactive/lapsed teams are refused on every path."""

from django.test import TestCase

from apps.rss_feeds.models import Feed
from apps.team import views as team_views
from apps.team.folder_edits import create_team_folder
from apps.team.folders import active_seat
from apps.team.models import Team, TeamActivity, TeamFolder, TeamMember
from apps.team.test_folder_edits import ROOT
from apps.team.test_move_to_team import MoveToTeamMixin
from utils import json_functions as json


class MemberFolderEditsMixin(MoveToTeamMixin):
    """apps/team/test_member_folder_edits.py: Harbor Dispatch as TeamFolderEditsMixin makes it (owner, marta the
    manager, rosa and tomas the members, City Hall holding city and harbor in the top level folder), with Budget inside
    City Hall shared with rosa only, so tomas doesn't see it, holding budget, a site tomas also follows in his own
    Mine. Ports, Archive and Old are empty folders everyone sees. tomas also files courts in Mine, nieman in Reading,
    and papers in Budget inside his own Papers."""

    first_ids = (("auth_user", 933000), ("feeds", 993003000), ("team_team", 933000))

    def setUp(self):
        super().setUp()
        self.budget_site = self.site("budget")
        self.budget = self.team_folder(
            "Budget", parent=self.city_hall, audience=[self.rosa], feeds=[self.budget_site]
        )
        self.ports = self.team_folder("Ports")
        self.archive = self.team_folder("Archive")
        self.old = self.team_folder("Old")
        self.courts, self.nieman, self.papers = (self.site(name) for name in ("courts", "nieman", "papers"))
        self.own_folders(
            self.tomas,
            [
                {"Mine": [self.budget_site.pk, self.courts.pk]},
                {"Reading": [self.nieman.pk]},
                {"Papers": [{"Budget": [self.papers.pk]}]},
            ],
        )
        self.reloaded()

    def setting(self, user, allowed):
        return self.post(user, "members_edit_folders", team_id=self.team.pk, allowed=allowed)

    def coverage_days(self, user, days):
        return self.post(user, "coverage/stale_days", team_id=self.team.pk, days=days)

    def flat_paths(self, user):
        """The team's folders in the person's flat feed list, with their sites."""
        return {
            path: sorted(feed_ids)
            for path, feed_ids in self.feed_list(user, flat=True)["flat_folders"].items()
            if path.startswith(ROOT)
        }

    def last_activity(self):
        entry = TeamActivity.objects.filter(team=self.team).order_by("-pk").first()
        return entry.actor.username, entry.action

    def member_changes(self):
        """One of each change the owner and managers make to the team's folders, each on fixture folders of its own,
        so they can be made in any order: (name, the request as a function of who sends it, the activity entry it
        writes, the reason a member is refused with while the team doesn't let them)."""
        city_hall_path = json.encode([ROOT, "City Hall"])
        return [
            (
                "create",
                lambda user: self.edit(user, "create", title="Courts", parent_id=self.city_hall.pk),
                "folder_created",
            ),
            (
                "rename",
                lambda user: self.edit(user, "rename", folder_id=self.ports.pk, title="Docks"),
                "folder_renamed",
            ),
            (
                "move",
                lambda user: self.edit(user, "move", folder_id=self.archive.pk, parent_id=self.city_hall.pk),
                "folder_moved",
            ),
            ("delete", lambda user: self.edit(user, "delete", folder_id=self.old.pk), "folder_deleted"),
            (
                "add site",
                lambda user: self.edit(user, "add_site", folder_id=self.city_hall.pk, feed_id=self.courts.pk),
                "site_added",
            ),
            (
                "move site",
                lambda user: self.edit(user, "move_site", feed_id=self.harbor.pk, to_folder_id=self.ports.pk),
                "site_moved",
            ),
            (
                "remove site",
                lambda user: self.edit(
                    user, "remove_site", folder_id=self.city_hall.pk, feed_id=self.city.pk
                ),
                "site_removed",
            ),
            (
                "audience",
                lambda user: self.edit(
                    user, "audience", folder_id=self.ports.pk, audience="chosen", user_ids=[self.tomas.pk]
                ),
                "folder_audience_changed",
            ),
            (
                "assignees",
                lambda user: self.edit(
                    user, "assignees", folder_id=self.city_hall.pk, user_ids=[self.tomas.pk]
                ),
                "folder_assignees_changed",
            ),
            (
                "icon",
                lambda user: self.edit(
                    user, "icon", folder_id=self.city_hall.pk, icon_type="emoji", icon_data="⚓"
                ),
                "folder_icon_changed",
            ),
            ("coverage days", lambda user: self.coverage_days(user, 14), "coverage_stale_days_changed"),
            ("move to team", lambda user: self.move(user, folder_path=["Reading"]), "moved_to_team"),
            (
                "personal add folder",
                lambda user: self.reader_post(
                    user, "add_folder", folder="Clips", parent_folder_path=city_hall_path
                ),
                "folder_created",
            ),
        ]


class Test_MembersEditFolders(MemberFolderEditsMixin, TestCase):
    def test_a_member_of_a_team_made_before_the_setting_changes_its_folders_for_everyone(self):
        self.assertIsNone(Team.objects.get(pk=self.team.pk).members_edit_folders)

        for name, change, action in self.member_changes():
            with self.subTest(change=name):
                response = change(self.tomas)
                self.assertEqual(response["code"], 1, response)
                self.assertEqual(self.last_activity(), ("tomas", action))
                # apps/team/test_member_folder_edits.py: the personal endpoint's commit work isn't run here, and
                # Coverage's days are in no feed list.
                if name not in ("coverage days", "personal add folder"):
                    self.assertIn("rosa", self.reloaded())

        city_hall = ROOT + " - City Hall"
        rosas = self.flat_paths(self.rosa)
        self.assertEqual(rosas[city_hall], [self.courts.pk])
        for path in ("Courts", "Archive", "Clips", "Budget"):
            self.assertIn("%s - %s" % (city_hall, path), rosas)
        self.assertIn(ROOT + " - Reading", rosas)
        # apps/team/test_member_folder_edits.py: Docks, which Ports became, is shared with tomas, and Old is gone.
        self.assertNotIn(ROOT + " - Docks", rosas)
        self.assertNotIn(ROOT + " - Old", rosas)
        self.assertEqual(self.flat_paths(self.tomas)[ROOT + " - Docks"], [self.harbor.pk])
        self.assertEqual(Team.objects.get(pk=self.team.pk).coverage_stale_days, 14)

    def test_non_members_removed_teammates_and_inactive_teams_change_nothing(self):
        # apps/team/test_member_folder_edits.py: the legacy toggle is a no-op; non-members, removed seats and
        # lapsed teams are refused across every folder endpoint.
        noop = self.setting(self.marta, "false")
        self.assertEqual(noop["code"], 1)
        self.assertTrue(noop["team"]["members_edit_folders"])
        self.assertFalse(noop["team"]["can_change_members_edit_folders"])

        outsider = self.reader("outsider")
        self.own_folders(outsider, [])
        self.own_folders(self.rosa, [])
        self.leave(self.tomas)
        self.reloaded()
        before = self.everything(), Team.objects.get(pk=self.team.pk).coverage_stale_days

        for user in (self.tomas, outsider):
            for name, change, _ in self.member_changes():
                with self.subTest(user=user.username, change=name):
                    response = change(user)
                    self.assertEqual(response["code"], -1)
                    if name != "personal add folder":
                        self.assertEqual(response["reason"], "not_found")

        self.assertEqual((self.everything(), Team.objects.get(pk=self.team.pk).coverage_stale_days), before)
        self.assertEqual(self.reloaded(), set())

        self.lapse(self.owner)
        self.reloaded()
        lapsed_before = self.everything()
        for name, change, _ in self.member_changes():
            if name == "coverage days":
                continue
            with self.subTest(team="lapsed", change=name):
                response = change(self.rosa)
                self.assertEqual(response["code"], -1)
                if name != "personal add folder":
                    self.assertEqual(response["reason"], "team_inactive")
        self.assertEqual(self.everything(), lapsed_before)
        self.assertEqual(self.reloaded(), set())

    def test_every_active_teammate_can_edit_folders_outside_their_feed_list_audience(self):
        missing = TeamFolder.objects.order_by("-pk").first().pk + 1000
        missing_changes = [
            ("rename", dict(folder_id=missing, title="Bills")),
            ("move", dict(folder_id=missing, parent_id=self.ports.pk)),
            ("move", dict(folder_id=self.archive.pk, parent_id=missing)),
            ("delete", dict(folder_id=missing)),
            ("audience", dict(folder_id=missing, audience="everyone")),
            ("assignees", dict(folder_id=missing, user_ids=[self.tomas.pk])),
            ("icon", dict(folder_id=missing, icon_type="emoji", icon_data="💰")),
            ("create", dict(title="Bills", parent_id=missing)),
            ("add_site", dict(folder_id=missing, feed_id=self.courts.pk)),
            ("remove_site", dict(folder_id=missing, feed_id=self.budget_site.pk)),
            (
                "move_site",
                dict(feed_id=self.budget_site.pk, from_folder_id=missing, to_folder_id=self.ports.pk),
            ),
            ("move_site", dict(feed_id=self.city.pk, from_folder_id=self.city_hall.pk, to_folder_id=missing)),
        ]
        before = self.everything()
        for change, data in missing_changes:
            with self.subTest(missing=change):
                self.assertEqual(self.edit(self.tomas, change, **data)["reason"], "not_found")
        for key, extra in (("to_folder_id", {}), ("parent_id", {"title": "Bills"})):
            for send in (self.move, self.preview):
                with self.subTest(send=send.__name__, key=key):
                    self.assertEqual(
                        send(self.tomas, folder_path=["Reading"], **{key: missing}, **extra)["reason"],
                        "not_found",
                    )
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())

        # apps/team/test_member_folder_edits.py: Budget is narrowed to rosa, so tomas doesn't see it in his feed
        # list, yet under flat-team he sees it in the team dialog and can manage every aspect of it.
        self.assertNotIn(ROOT + " - City Hall - Budget", self.flat_paths(self.tomas))
        self.assertIn(["City Hall", "Budget"], [f["path"] for f in self.listing(self.tomas)["folders"]])
        # apps/team/test_member_folder_edits.py: under flat-team any active teammate can preview moving their
        # own sites into any team folder.
        self.assertEqual(
            self.preview(self.tomas, folder_path=["Reading"], to_folder_id=self.budget.pk)["code"],
            1,
        )

        steps = [
            ("rename", dict(folder_id=self.budget.pk, title="Bills")),
            ("create", dict(title="Notes", parent_id=self.budget.pk)),
            ("icon", dict(folder_id=self.budget.pk, icon_type="emoji", icon_data="💰")),
            ("add_site", dict(folder_id=self.budget.pk, feed_id=self.courts.pk)),
            (
                "move_site",
                dict(feed_id=self.courts.pk, from_folder_id=self.budget.pk, to_folder_id=self.ports.pk),
            ),
            ("remove_site", dict(folder_id=self.budget.pk, feed_id=self.budget_site.pk)),
            ("move", dict(folder_id=self.budget.pk, parent_id=self.ports.pk)),
            ("audience", dict(folder_id=self.budget.pk, audience="everyone")),
            ("assignees", dict(folder_id=self.budget.pk, user_ids=[self.tomas.pk])),
        ]
        for change, data in steps:
            with self.subTest(change=change):
                self.assertEqual(self.edit(self.tomas, change, **data)["code"], 1)
        self.assertIn(ROOT + " - Ports - Bills", self.flat_paths(self.tomas))
        self.assertEqual(self.edit(self.tomas, "delete", folder_id=self.budget.pk)["code"], 1)
        self.assertFalse(TeamFolder.objects.filter(pk=self.budget.pk).exists())

    def test_a_member_sees_normal_title_conflicts_and_can_act_on_folders_containing_narrowed_subfolders(self):
        notes = self.team_folder("Notes", parent=self.city_hall)
        budget_at_top = self.team_folder("Budget")
        before = self.everything()

        # apps/team/test_member_folder_edits.py: flat-team — every active teammate gets the real title conflict
        # reason rather than managed_by_team.
        title_conflicts = {
            "a new folder with its title": self.edit(
                self.tomas, "create", title="budget", parent_id=self.city_hall.pk
            ),
            "a folder renamed to its title": self.edit(
                self.tomas, "rename", folder_id=notes.pk, title="BUDGET"
            ),
            "a folder with its title moved beside it": self.edit(
                self.tomas, "move", folder_id=budget_at_top.pk, parent_id=self.city_hall.pk
            ),
            "moving a folder of his own in with its title": self.move(
                self.tomas, folder_path=["Reading"], title="Budget", parent_id=self.city_hall.pk
            ),
        }
        for name, response in title_conflicts.items():
            with self.subTest(change=name):
                self.assertEqual((response["code"], response["reason"]), (-1, "folder_title_taken"))

        # apps/team/test_member_folder_edits.py: moving a personal folder whose subfolder would join Budget (not
        # shared with tomas) refuses with folder_not_shared, naming the subfolder path.
        unshared_join = self.move(self.tomas, folder_path=["Papers"], to_folder_id=self.city_hall.pk)
        self.assertEqual(
            (unshared_join["code"], unshared_join["reason"], unshared_join["folder_path"]),
            (-1, "folder_not_shared", ["Papers", "Budget"]),
        )
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())

        # apps/team/test_member_folder_edits.py: a rename leaves Budget inside Town Hall with its audience intact,
        # and tomas can also move, narrow and delete the parent folder holding Budget.
        self.assertEqual(
            self.edit(self.tomas, "rename", folder_id=self.city_hall.pk, title="Town Hall")["code"], 1
        )
        self.assertEqual(self.flat_paths(self.rosa)[ROOT + " - Town Hall - Budget"], [self.budget_site.pk])
        self.assertNotIn(ROOT + " - Town Hall - Budget", self.flat_paths(self.tomas))
        self.assertEqual(
            self.listed(self.owner)["Town Hall - Budget"]["effective_audience"], [self.owner.pk, self.rosa.pk]
        )
        self.assertEqual(
            self.edit(self.tomas, "move", folder_id=self.city_hall.pk, parent_id=self.ports.pk)["code"], 1
        )
        self.assertEqual(
            self.edit(
                self.tomas,
                "audience",
                folder_id=self.city_hall.pk,
                audience="chosen",
                user_ids=[self.tomas.pk],
            )["code"],
            1,
        )
        self.assertEqual(self.edit(self.tomas, "delete", folder_id=self.city_hall.pk)["code"], 1)
        self.assertFalse(TeamFolder.objects.filter(pk=self.budget.pk).exists())

    def test_every_active_teammate_sees_all_team_sites_for_add_by_id_and_move_preview(self):
        memo, lone = self.site("memo"), self.site("lone")
        Feed.objects.filter(pk__in=[memo.pk, lone.pk]).update(num_subscribers=1)
        self.add_sites(self.budget, memo)
        both = self.site("both")
        self.add_sites(self.city_hall, both)
        self.add_sites(self.budget, both)
        self.own_folders(self.marta, [{"Desk": [self.budget_site.pk]}])

        # apps/team/test_member_folder_edits.py: memo is already a team site (in Budget), so any active teammate
        # can file it by id, whereas lone is in no team folder and still refused with not_by_id.
        self.assertEqual(
            self.edit(self.tomas, "add_site", folder_id=self.city_hall.pk, feed_id=memo.pk)["code"], 1
        )
        self.assertEqual(
            self.edit(self.tomas, "add_site", folder_id=self.city_hall.pk, feed_id=lone.pk)["reason"],
            "not_by_id",
        )
        previewed = {
            user.username: self.previewed_sites(self.preview(user, feed_id=self.budget_site.pk))["budget"]
            for user in (self.tomas, self.marta)
        }
        self.assertEqual(previewed["tomas"]["in_team_folders"], [["City Hall", "Budget"]])
        self.assertEqual(previewed["marta"]["in_team_folders"], [["City Hall", "Budget"]])

        removed = self.edit(self.tomas, "remove_site", folder_id=self.city_hall.pk, feed_id=both.pk)

        self.assertEqual(removed["code"], 1)
        self.assertEqual(self.team_feed_ids(self.budget), [self.budget_site.pk, memo.pk, both.pk])
        self.assertTrue(self.subscribed(self.owner)[both.pk])
        self.assertIn(both.pk, self.flat_paths(self.rosa)[ROOT + " - City Hall - Budget"])

    def test_a_member_who_leaves_themselves_out_of_a_folder_loses_it_from_their_feed_list_but_can_still_manage_it(
        self,
    ):
        response = self.edit(
            self.rosa, "audience", folder_id=self.ports.pk, audience="chosen", user_ids=[self.tomas.pk]
        )

        self.assertEqual(response["code"], 1)
        # apps/team/test_member_folder_edits.py: Ports leaves rosa's feed list, stays visible in the team dialog,
        # and rosa can still update its audience back to everyone.
        self.assertIn(["Ports"], [folder["path"] for folder in response["folders"]])
        self.assertNotIn(ROOT + " - Ports", self.flat_paths(self.rosa))
        self.assertIn(ROOT + " - Ports", self.flat_paths(self.tomas))
        self.assertIn("rosa", self.reloaded())
        self.assertEqual(self.listed(self.owner)["Ports"]["audience"], [self.owner.pk, self.tomas.pk])
        self.assertEqual(
            self.edit(self.rosa, "audience", folder_id=self.ports.pk, audience="everyone")["code"], 1
        )
        self.assertIn(ROOT + " - Ports", self.flat_paths(self.rosa))


class Test_MemberFolderEditsSetting(MemberFolderEditsMixin, TestCase):
    def test_members_edit_folders_endpoint_is_an_active_teammate_noop_and_refuses_others(self):
        outsider = self.reader("outsider")
        self.create_team(outsider, "Elsewhere")
        tomas_seat = TeamMember.objects.get(team=self.team, user=self.tomas)
        self.leave(self.tomas)
        self.reloaded()

        self.assertEqual(self.setting(outsider, "false")["reason"], "not_found")
        self.assertEqual(self.setting(self.tomas, "false")["reason"], "not_found")
        self.assertEqual(self.team.set_members_edit_folders(tomas_seat, False), "not_allowed")

        for user in (self.owner, self.marta, self.rosa):
            for allowed in ("false", "true"):
                with self.subTest(user=user.username, allowed=allowed):
                    response = self.setting(user, allowed)
                    self.assertEqual(response["code"], 1)
                    self.assertTrue(response["team"]["members_edit_folders"])
                    self.assertFalse(response["team"]["can_change_members_edit_folders"])
                    self.assertTrue(response["team"]["can_edit_folders"])

        self.assertFalse(
            TeamActivity.objects.filter(team=self.team, action="members_edit_folders_changed").exists()
        )
        self.assertIsNone(Team.objects.get(pk=self.team.pk).members_edit_folders)
        self.assertEqual(self.reloaded(), set())

    def test_legacy_toggle_keeps_every_active_teammate_editing_while_a_removed_seat_is_refused(self):
        self.assertTrue(self.listing(self.rosa)["can_edit"])
        self.assertTrue(self.feed_list(self.rosa)["team_folders"][ROOT]["can_edit"])
        seat_before = TeamMember.objects.select_related("team").get(team=self.team, user=self.rosa)
        folders_version = Team.objects.get(pk=self.team.pk).folders_version

        self.setting(self.marta, "false")
        self.stop_member_folder_edits()

        self.assertEqual(Team.objects.get(pk=self.team.pk).folders_version, folders_version)
        self.assertTrue(self.listing(self.rosa)["can_edit"])
        self.assertTrue(self.feed_list(self.rosa)["team_folders"][ROOT]["can_edit"])
        self.assertEqual(self.edit(self.rosa, "create", title="Courts")["code"], 1)

        # apps/team/test_member_folder_edits.py: once rosa leaves, both her endpoint call and a change made with
        # her pre-removal seat are refused under the team row lock.
        self.leave(self.rosa)
        self.assertEqual(self.edit(self.rosa, "create", title="After")["reason"], "not_found")
        self.assertEqual(create_team_folder(seat_before, None, "After"), (None, "not_allowed"))
        self.assertFalse(TeamFolder.objects.filter(team=self.team, title="After").exists())

    def test_every_answer_says_what_its_viewer_may_change(self):
        def answers(user):
            team = self.get(user, "")["team"]
            return (
                self.listing(user)["can_edit"],
                team["can_edit_folders"],
                team["members_edit_folders"],
                team["can_change_members_edit_folders"],
            )

        expected = {
            "owner": (True, True, True, False),
            "marta": (True, True, True, False),
            "rosa": (True, True, True, False),
        }
        before = {user.username: answers(user) for user in (self.owner, self.marta, self.rosa)}
        self.setting(self.owner, "false")
        self.stop_member_folder_edits()
        after = {user.username: answers(user) for user in (self.owner, self.marta, self.rosa)}

        self.assertEqual(before, expected)
        self.assertEqual(after, expected)

    def test_a_member_has_flat_team_permissions_while_owner_only_and_staff_guards_hold(self):
        self.assertEqual(
            self.post(self.owner, "invite", team_id=self.team.pk, emails="new@example.com")["code"], 1
        )
        invite_id = self.team.pending_invites().get().pk
        self.assertEqual(self.edit(self.rosa, "create", title="Courts")["code"], 1)

        # apps/team/test_member_folder_edits.py: flat-team principle — active members manage invites, join links,
        # team name, member removals, billing, and full activity.
        allowed = {
            "revoke invite": self.post(self.rosa, "revoke_invite", team_id=self.team.pk, invite_id=invite_id),
            "invite": self.post(self.rosa, "invite", team_id=self.team.pk, emails="more@example.com"),
            "join link": self.post(self.rosa, "join_link", team_id=self.team.pk),
            "revoke join link": self.post(self.rosa, "revoke_join_link", team_id=self.team.pk),
            "name": self.post(self.rosa, "rename", team_id=self.team.pk, name="Rosa's Desk"),
            "setting": self.setting(self.rosa, "false"),
            "removal": self.post(self.rosa, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk),
        }
        for name, response in allowed.items():
            with self.subTest(allowed=name):
                self.assertEqual(response["code"], 1, response)

        # apps/team/test_member_folder_edits.py: role changes are disabled, removing the owner and initiating
        # ownership transfer remain owner-only, and staff remains staff-only.
        refused = {
            "role": self.post(
                self.rosa, "change_role", team_id=self.team.pk, user_id=self.marta.pk, role="manager"
            ),
            "remove owner": self.post(
                self.rosa, "remove_member", team_id=self.team.pk, user_id=self.owner.pk
            ),
            "transfer": self.post(
                self.rosa, "transfer_ownership", team_id=self.team.pk, user_id=self.rosa.pk
            ),
        }
        for name, response in refused.items():
            with self.subTest(refused=name):
                self.assertEqual(response["reason"], "not_allowed")

        self.assertEqual(self.team.pending_invites().count(), 1)
        self.assertEqual(
            sorted(TeamMember.objects.filter(team=self.team).values_list("user__username", "role", "status")),
            [
                ("marta", "manager", "active"),
                ("owner", "owner", "active"),
                ("rosa", "member", "active"),
                ("tomas", "member", "removed"),
            ],
        )
        team = Team.objects.get(pk=self.team.pk)
        self.assertEqual((team.name, team.pending_owner_id), ("Rosa's Desk", None))
        activities = [
            a["action"] for a in self.get(self.rosa, "activity", team_id=self.team.pk)["activities"]
        ]
        self.assertIn("folder_created", activities)
        self.assertEqual(
            {"invites", "join_link", "billing"} & set(self.get(self.rosa, "")["team"]),
            {"invites", "join_link", "billing"},
        )
        self.assertEqual(
            self.client_for(self.rosa).get("/team/staff", {"user_id": self.rosa.pk}).status_code, 302
        )

    def test_whether_someone_may_change_the_teams_folders_rides_on_the_team_their_seat_is_read_with(self):
        # apps/team/test_member_folder_edits.py: the seat the feed list and every team site path read
        # (apps/team/folders.py active_seat), and the one the team endpoints read (apps/team/views.py _membership).
        seats = (active_seat(self.rosa.pk), team_views._membership(self.rosa, self.team.pk))

        for seat in seats:
            with self.assertNumQueries(0):
                self.assertTrue(seat.can_edit_folders())
