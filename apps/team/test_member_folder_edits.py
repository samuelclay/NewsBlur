"""Members changing the team's folders (apps/team/models.py TeamMember.can_edit_folders, Team.members_edit_folders): a
team lets its members do everything its owner and managers do with its folders until the owner or a manager stops
them, a team made before the setting included. A member then reaches only the folders they see in their feed list
(apps/team/folders.py FolderReach), and every answer that tells a client what its viewer may change asks the same
question.

Ways this can fail, listed before the code:
- a member of a team that lets them is still refused by an endpoint, or a team made before the setting stops them;
- a member of a team that doesn't let them gets a change through one path: the team dialog's endpoints, the personal
  folder endpoints, Move to team, an exception fix or Coverage;
- a member renames, moves, deletes, fills or empties a folder they don't see, gives it people or an icon, or moves a
  folder or a site into one, and the answer differs from the one for a folder that isn't there;
- a member's new folder, renamed folder or moved folder takes the title of one beside it they don't see, and the
  refusal says a folder has that title;
- a member's delete, move or change of who gets a folder takes, moves or narrows a folder inside it they don't see;
- a member's move to team, or a new folder named in a personal request, joins a folder they don't see;
- a member takes a site out of a folder they see and the folder they don't see that also holds it loses it;
- an answer to a member lists a folder they don't see, or the place of a site in one: the Folders listing, the move
  to team preview, an add by id that passes or fails because of it;
- a member changes the setting, a manager made a member while the change waits changes it, or the team's activity
  doesn't say who changed it and to what, or teammates' open pages aren't told;
- the setting turned off still lets a member's next change through, because the seat, the team folders or the site
  map cached from before still say they may;
- can_edit in the Folders listing or the team's own answer says the wrong thing for the owner, a manager or a member;
- a member who may change the team's folders also gets to run invites, roles, removals, the transfer, the name, the
  setting or the full activity log;
- asking costs a query more than the seat the request reads anyway."""

from django.test import TestCase

from apps.rss_feeds.models import Feed
from apps.team import views as team_views
from apps.team.folder_edits import FAILURE_MESSAGES, create_team_folder
from apps.team.folders import active_seat
from apps.team.models import Team, TeamActivity, TeamFolder, TeamMember
from apps.team.test_folder_edits import ROOT
from apps.team.test_move_to_team import MoveToTeamMixin
from utils import json_functions as json

MANAGED = str(FAILURE_MESSAGES["managed_by_team"])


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

    def test_a_member_of_a_team_that_stopped_them_changes_nothing_of_its_folders(self):
        self.assertEqual(self.setting(self.marta, "false")["code"], 1)
        self.reloaded()
        before = self.everything(), Team.objects.get(pk=self.team.pk).coverage_stale_days

        for name, change, _ in self.member_changes():
            with self.subTest(change=name):
                response = change(self.tomas)
                self.assertEqual(response["code"], -1)
                if name == "personal add folder":
                    self.assertEqual(response["message"], "Managed by your team")
                else:
                    self.assertEqual(response["reason"], "not_allowed")

        self.assertEqual((self.everything(), Team.objects.get(pk=self.team.pk).coverage_stale_days), before)
        self.assertEqual(self.reloaded(), set())

    def test_a_folder_a_member_does_not_see_is_not_found_by_any_change(self):
        missing = TeamFolder.objects.order_by("-pk").first().pk + 1000

        def changes(folder_id):
            return [
                ("rename", dict(folder_id=folder_id, title="Bills")),
                ("move", dict(folder_id=folder_id, parent_id=self.ports.pk)),
                ("move", dict(folder_id=self.archive.pk, parent_id=folder_id)),
                ("delete", dict(folder_id=folder_id)),
                ("audience", dict(folder_id=folder_id, audience="everyone")),
                ("assignees", dict(folder_id=folder_id, user_ids=[self.tomas.pk])),
                ("icon", dict(folder_id=folder_id, icon_type="emoji", icon_data="💰")),
                ("create", dict(title="Bills", parent_id=folder_id)),
                ("add_site", dict(folder_id=folder_id, feed_id=self.courts.pk)),
                ("remove_site", dict(folder_id=folder_id, feed_id=self.budget_site.pk)),
                (
                    "move_site",
                    dict(feed_id=self.budget_site.pk, from_folder_id=folder_id, to_folder_id=self.ports.pk),
                ),
                (
                    "move_site",
                    dict(feed_id=self.city.pk, from_folder_id=self.city_hall.pk, to_folder_id=folder_id),
                ),
            ]

        before = self.everything()

        for (change, hidden), (_, absent) in zip(changes(self.budget.pk), changes(missing)):
            with self.subTest(change=change, data=hidden):
                self.assertEqual(
                    self.edit(self.tomas, change, **hidden), self.edit(self.tomas, change, **absent)
                )
        for key, extra in (("to_folder_id", {}), ("parent_id", {"title": "Bills"})):
            for send in (self.move, self.preview):
                with self.subTest(send=send.__name__, key=key):
                    hidden = send(self.tomas, folder_path=["Reading"], **{key: self.budget.pk}, **extra)
                    absent = send(self.tomas, folder_path=["Reading"], **{key: missing}, **extra)
                    self.assertEqual(hidden, absent)
                    self.assertEqual(hidden["reason"], "not_found")

        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())
        # apps/team/test_member_folder_edits.py: rosa, who sees Budget, changes it.
        self.assertEqual(self.edit(self.rosa, "rename", folder_id=self.budget.pk, title="Bills")["code"], 1)

    def test_a_change_that_would_reach_a_folder_a_member_does_not_see_is_managed_by_your_team(self):
        notes = self.team_folder("Notes", parent=self.city_hall)
        budget_at_top = self.team_folder("Budget")
        city_hall_path = json.encode([ROOT, "City Hall"])
        before = self.everything()

        refusals = {
            "a new folder with its title": self.edit(
                self.tomas, "create", title="budget", parent_id=self.city_hall.pk
            ),
            "a folder renamed to its title": self.edit(
                self.tomas, "rename", folder_id=notes.pk, title="BUDGET"
            ),
            "a folder with its title moved beside it": self.edit(
                self.tomas, "move", folder_id=budget_at_top.pk, parent_id=self.city_hall.pk
            ),
            "deleting the folder holding it": self.edit(self.tomas, "delete", folder_id=self.city_hall.pk),
            "moving the folder holding it": self.edit(
                self.tomas, "move", folder_id=self.city_hall.pk, parent_id=self.ports.pk
            ),
            "narrowing the folder holding it": self.edit(
                self.tomas,
                "audience",
                folder_id=self.city_hall.pk,
                audience="chosen",
                user_ids=[self.tomas.pk],
            ),
            "moving a folder of his own whose folder joins it": self.move(
                self.tomas, folder_path=["Papers"], to_folder_id=self.city_hall.pk
            ),
            "moving a folder of his own in with its title": self.move(
                self.tomas, folder_path=["Reading"], title="Budget", parent_id=self.city_hall.pk
            ),
        }
        personal = self.reader_post(
            self.tomas,
            "add_feeds",
            feed_ids=[self.courts.pk],
            folder_path=city_hall_path,
            new_folder="Budget",
        )

        for name, response in refusals.items():
            with self.subTest(change=name):
                self.assertEqual(response, dict(response, code=-1, reason="managed_by_team", message=MANAGED))
                self.assertNotIn("folder_path", response)
        self.assertEqual((personal["code"], personal["message"]), (-1, MANAGED))
        self.assertEqual(self.everything(), before)
        self.assertEqual(self.reloaded(), set())
        # apps/team/test_member_folder_edits.py: marta manages every folder, and is told what the title clash is.
        self.assertEqual(
            self.edit(self.marta, "create", title="budget", parent_id=self.city_hall.pk)["reason"],
            "folder_title_taken",
        )

        # apps/team/test_member_folder_edits.py: a rename leaves Budget inside City Hall, shared with the same people.
        self.assertEqual(
            self.edit(self.tomas, "rename", folder_id=self.city_hall.pk, title="Town Hall")["code"], 1
        )
        self.assertEqual(self.flat_paths(self.rosa)[ROOT + " - Town Hall - Budget"], [self.budget_site.pk])
        self.assertNotIn(ROOT + " - Town Hall - Budget", self.flat_paths(self.tomas))
        self.assertEqual(
            self.listed(self.owner)["Town Hall - Budget"]["effective_audience"], [self.owner.pk, self.rosa.pk]
        )

    def test_a_member_is_told_nothing_of_a_site_in_a_folder_they_do_not_see(self):
        memo, lone = self.site("memo"), self.site("lone")
        Feed.objects.filter(pk__in=[memo.pk, lone.pk]).update(num_subscribers=1)
        self.add_sites(self.budget, memo)
        both = self.site("both")
        self.add_sites(self.city_hall, both)
        self.add_sites(self.budget, both)
        self.own_folders(self.marta, [{"Desk": [self.budget_site.pk]}])

        # apps/team/test_member_folder_edits.py: memo, in Budget only, is asked what lone, in no team folder, is.
        added = {
            site.feed_title: self.edit(self.tomas, "add_site", folder_id=self.city_hall.pk, feed_id=site.pk)
            for site in (memo, lone)
        }
        self.assertEqual(added["memo"], added["lone"])
        self.assertEqual(added["memo"]["reason"], "not_by_id")
        previewed = {
            user.username: self.previewed_sites(self.preview(user, feed_id=self.budget_site.pk))["budget"]
            for user in (self.tomas, self.marta)
        }
        self.assertEqual(previewed["tomas"]["in_team_folders"], [])
        self.assertEqual(previewed["marta"]["in_team_folders"], [["City Hall", "Budget"]])

        removed = self.edit(self.tomas, "remove_site", folder_id=self.city_hall.pk, feed_id=both.pk)

        self.assertEqual(removed["code"], 1)
        self.assertEqual(self.team_feed_ids(self.budget), [self.budget_site.pk, memo.pk, both.pk])
        self.assertTrue(self.subscribed(self.owner)[both.pk])
        self.assertIn(both.pk, self.flat_paths(self.rosa)[ROOT + " - City Hall - Budget"])
        # apps/team/test_member_folder_edits.py: rosa sees memo, so it goes in by its id.
        self.assertEqual(
            self.edit(self.rosa, "add_site", folder_id=self.city_hall.pk, feed_id=memo.pk)["code"], 1
        )

    def test_a_member_who_leaves_themselves_out_of_a_folder_loses_it_at_once(self):
        response = self.edit(
            self.rosa, "audience", folder_id=self.ports.pk, audience="chosen", user_ids=[self.tomas.pk]
        )

        self.assertEqual(response["code"], 1)
        self.assertNotIn(["Ports"], [folder["path"] for folder in response["folders"]])
        self.assertNotIn(ROOT + " - Ports", self.flat_paths(self.rosa))
        self.assertIn(ROOT + " - Ports", self.flat_paths(self.tomas))
        self.assertIn("rosa", self.reloaded())
        # apps/team/test_member_folder_edits.py: she can't give it back to herself, as she can't reach it.
        self.assertEqual(
            self.edit(self.rosa, "audience", folder_id=self.ports.pk, audience="everyone")["reason"],
            "not_found",
        )
        self.assertEqual(self.listed(self.owner)["Ports"]["audience"], [self.owner.pk, self.tomas.pk])


class Test_MemberFolderEditsSetting(MemberFolderEditsMixin, TestCase):
    def test_only_the_owner_and_managers_turn_it_on_and_off_and_the_activity_names_them(self):
        outsider = self.reader("outsider")
        self.create_team(outsider, "Elsewhere")

        self.assertEqual(self.setting(self.rosa, "false")["reason"], "not_allowed")
        self.assertEqual(self.setting(outsider, "false")["reason"], "not_found")
        self.assertIsNone(Team.objects.get(pk=self.team.pk).members_edit_folders)
        self.assertEqual(self.reloaded(), set())

        stopped = self.setting(self.marta, "false")
        again = self.setting(self.marta, "false")
        self.assertEqual(self.reloaded(), {"owner", "marta", "rosa", "tomas"})
        started = self.setting(self.owner, "true")

        self.assertEqual(
            (stopped["team"]["members_edit_folders"], again["code"], started["team"]["members_edit_folders"]),
            (False, 1, True),
        )
        self.assertEqual(
            [
                (entry.actor.username, entry.details)
                for entry in TeamActivity.objects.filter(
                    team=self.team, action="members_edit_folders_changed"
                ).order_by("pk")
            ],
            [("marta", {"allowed": False}), ("owner", {"allowed": True})],
        )

        # apps/team/test_member_folder_edits.py: marta made a member while her change waits for the team row is refused.
        seat = TeamMember.objects.get(team=self.team, user=self.marta)
        TeamMember.objects.filter(pk=seat.pk).update(role=TeamMember.ROLE_MEMBER)
        self.assertEqual(self.team.set_members_edit_folders(seat, False), "not_allowed")
        self.assertTrue(Team.objects.get(pk=self.team.pk).members_edit_folders)

    def test_turning_it_off_stops_a_members_next_change_at_once(self):
        self.assertTrue(self.listing(self.rosa)["can_edit"])
        self.assertTrue(self.feed_list(self.rosa)["team_folders"][ROOT]["can_edit"])
        seat_before = TeamMember.objects.select_related("team").get(team=self.team, user=self.rosa)
        folders_version = Team.objects.get(pk=self.team.pk).folders_version

        self.setting(self.marta, "false")

        # apps/team/test_member_folder_edits.py: nothing cached of the team's folders says what anyone may change, so they
        # stay at their version and are read again as they are.
        self.assertEqual(Team.objects.get(pk=self.team.pk).folders_version, folders_version)
        self.assertEqual(self.edit(self.rosa, "create", title="Courts")["reason"], "not_allowed")
        self.assertFalse(self.listing(self.rosa)["can_edit"])
        self.assertFalse(self.feed_list(self.rosa)["team_folders"][ROOT]["can_edit"])
        # apps/team/test_member_folder_edits.py: a change made with her seat as it was read before is refused under the
        # team row lock.
        self.assertEqual(create_team_folder(seat_before, None, "Courts"), (None, "not_allowed"))
        self.assertFalse(TeamFolder.objects.filter(team=self.team, title="Courts").exists())

    def test_every_answer_says_what_its_viewer_may_change(self):
        def answers(user):
            team = self.get(user, "")["team"]
            return (
                self.listing(user)["can_edit"],
                team["can_edit_folders"],
                team["members_edit_folders"],
                team["can_change_members_edit_folders"],
            )

        allowed = {user.username: answers(user) for user in (self.owner, self.marta, self.rosa)}
        self.setting(self.owner, "false")
        stopped = {user.username: answers(user) for user in (self.owner, self.marta, self.rosa)}

        self.assertEqual(
            allowed,
            {
                "owner": (True, True, True, True),
                "marta": (True, True, True, True),
                "rosa": (True, True, True, False),
            },
        )
        self.assertEqual(
            stopped,
            {
                "owner": (True, True, False, True),
                "marta": (True, True, False, True),
                "rosa": (False, False, False, False),
            },
        )

    def test_a_member_who_may_change_the_teams_folders_still_runs_nothing_else_of_the_team(self):
        self.assertEqual(
            self.post(self.owner, "invite", team_id=self.team.pk, emails="new@example.com")["code"], 1
        )
        invite_id = self.team.pending_invites().get().pk
        self.assertEqual(self.edit(self.rosa, "create", title="Courts")["code"], 1)

        refused = {
            "invite": self.post(self.rosa, "invite", team_id=self.team.pk, emails="more@example.com"),
            "revoke invite": self.post(self.rosa, "revoke_invite", team_id=self.team.pk, invite_id=invite_id),
            "join link": self.post(self.rosa, "join_link", team_id=self.team.pk),
            "revoke join link": self.post(self.rosa, "revoke_join_link", team_id=self.team.pk),
            "role": self.post(
                self.rosa, "change_role", team_id=self.team.pk, user_id=self.tomas.pk, role="manager"
            ),
            "removal": self.post(self.rosa, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk),
            "transfer": self.post(
                self.rosa, "transfer_ownership", team_id=self.team.pk, user_id=self.rosa.pk
            ),
            "name": self.post(self.rosa, "rename", team_id=self.team.pk, name="Rosa's Desk"),
            "setting": self.setting(self.rosa, "false"),
        }

        for name, response in refused.items():
            with self.subTest(change=name):
                self.assertEqual(response["reason"], "not_allowed")
        self.assertEqual(self.team.pending_invites().count(), 1)
        self.assertEqual(
            sorted(TeamMember.objects.filter(team=self.team).values_list("user__username", "role", "status")),
            [
                ("marta", "manager", "active"),
                ("owner", "owner", "active"),
                ("rosa", "member", "active"),
                ("tomas", "member", "active"),
            ],
        )
        team = Team.objects.get(pk=self.team.pk)
        self.assertEqual((team.name, team.pending_owner_id), (ROOT, None))
        # apps/team/test_member_folder_edits.py: her activity log still lists only the team's bulk marks, not the folder
        # she made, and her team answer still has no invites, join link or billing.
        self.assertEqual(self.get(self.rosa, "activity", team_id=self.team.pk)["activities"], [])
        self.assertEqual({"invites", "join_link", "billing"} & set(self.get(self.rosa, "")["team"]), set())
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
