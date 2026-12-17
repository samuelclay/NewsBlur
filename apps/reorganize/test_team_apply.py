"""Reorganize with AI for a team: the team's apply (apps/team/reorganize.py), through POST /reorganize/apply as the
Organize sites dialog sends it, on a team built through the team's own functions and endpoints.

Ways this can fail, listed before the code, numbered as the team reorganization design numbers them:
- 1: a team apply changes a folder or site of the applier's own, such as a folder of their own titled like a team
  folder, or a folder setting kept under its title;
- 2: a team apply changes the owner's own folders or their own placing of a team site, or a teammate's own
  subscription to a team site;
- 3: a team unsubscribe deletes the owner's subscription when the owner also files the site in their own folders;
- 15: an apply uses choices the applier's screen did not show instead of refusing decisions_changed, or one with no
  version at all;
- 18: a ready team proposal is applied more than seven days after it was made or last revised, one that runs out
  while its apply waits for the team row included;
- 21: two managers apply one proposal at once and it is applied twice, or an apply and a manager's add both take the
  team's last room;
- 22: a manager made a member while their apply waits applies anyway, or an apply goes on while a hand over moves the
  team's sites, and the proposal is not ready again afterwards;
- 23: renames carry path keyed state to the wrong folder: a chain, two folders trading titles, a folder and the one
  inside it renamed in one run;
- 24: a teammate's open page is told to reload once per change instead of once per run, or not at all;
- 25: a teammate with an unsubscribed site open marks a story on it and the mark lands on the owner's account or
  errors;
- 26: an apply that fails partway leaves some folders changed, a path move recorded, a record written, a reload sent,
  or the proposal stuck applying;
- 27: a merge or remove deletes a folder that still holds a site, which goes with it;
- 28: a merge leaves the merged folder's assignees, those who have left included, off the folder it merged into, or
  assigns someone there twice;
- 29: the record is missing part of `before` or a change, or `before` was read after a write;
- 47: a member's Activity lists a team reorganization;
- an item naming a folder a teammate renamed, moved or deleted since is applied to whatever sits at its path now, or
  a proposal kept without its folders' ids is applied at all;
- an item in a folder no longer covered, or of a site now also in one, is applied;
- a suggested site the team can't add (written for one account, refused by id, or past the team's room counted
  with what the run mutes) is added;
- an apply that adds stale sites fetches them in its request;
- a process that ends after the claim, before or after the commit, leaves the proposal applying for good;
- a reader settling an abandoned claim, or an apply releasing its own after a fault, ends a claim a manager made since,
  so an apply that commits leaves its proposal ready;
- the recounts and setup an apply leaves for after its commit are lost when a broker refuses them or the process ends
  first, or are done twice when queued again.

Each test drives the endpoints, as apps/reorganize/test_team_proposals.py does, with what a request queues for after
its commit run once it answers, as a real commit runs it (apps/team/tests.py post)."""

import datetime
from unittest.mock import patch

from django.db import DatabaseError, connection
from django.test import TestCase, TransactionTestCase
from kombu.exceptions import OperationalError

from apps.reader.models import MFolderAutoMarkRead, MFolderIcon, UserSubscription
from apps.reorganize import team_proposals, usage
from apps.reorganize.apply import ALREADY_APPLIED
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    PROPOSAL_EXPIRED,
    READY,
    UNDONE,
    MReorganizeProposal,
)
from apps.reorganize.plan import (
    ALREADY_SUBSCRIBED,
    FOLDER_CHANGED,
    LOCKED,
    NOT_EMPTY,
    SITE_LIMIT,
    UNAVAILABLE,
    FolderTree,
    PlanError,
)
from apps.reorganize.team_proposals import DECISIONS_CHANGED, PROPOSAL_OUTDATED
from apps.reorganize.team_scope import NOT_ALLOWED, TEAM_MOVING, read_team
from apps.reorganize.test_apply import add, dead_site, icon_entry, move, op
from apps.reorganize.test_team_proposals import SECONDS, SEVEN_DAYS, TeamProposalMixin
from apps.rss_feeds.models import Feed
from apps.team import reorganize, sites
from apps.team import tasks as team_tasks
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamPathMove,
    TeamReorganization,
    TeamSiteMute,
)
from apps.team.tasks import (
    MoveTeamFolderPaths,
    RecountTeamSites,
    SetUpTeamSites,
    TeamProGrants,
)
from utils import json_functions as json

# apps/reorganize/test_team_apply.py: a block of its own in apps/reorganize/test_team_runs.py's range, whose documents
# TeamRunMixin deletes.
APPLY_IDS = (("auth_user", 939700), ("feeds", 993009700), ("team_team", 939700))
KEY_FIELDS = ("folder", "parent", "into", "from", "to")
# apps/reorganize/test_team_apply.py: what an applied proposal's result counts, and what it skipped.
COUNTED = (
    "moved",
    "copied",
    "folders_created",
    "folders_changed",
    "folders_merged",
    "folders_removed",
    "muted",
    "unsubscribed",
    "added",
    "icons",
    "skipped",
)


class TeamApplyMixin(TeamProposalMixin):
    """apps/reorganize/test_team_apply.py: Harbor Dispatch as apps/reorganize/test_team_proposals.py makes it: owner
    and marta its managers, rosa and tomas its members, City Hall (city) and harbor in its top level folder, and the
    owner's own Desk (weather)."""

    first_ids = APPLY_IDS

    def proposal_ready(self, starter=None, new_folders=None, decisions=None, **sections):
        """A ready team proposal made on the team's folders as they are now, holding exactly these entries, each
        existing folder named by its path below the team's top level folder ([] for it) and a new one by its key, as a
        run keeps one: with the TeamFolder id of each folder key in its answer."""
        scope = read_team(self.team.pk, None).scope
        keys = {tuple(path): key for key, path in FolderTree.from_list(scope.folders).folder_keys().items()}

        def key(value):
            if isinstance(value, str):
                return value
            return keys[tuple(value)] if value else "root"

        def keyed(entries):
            return [
                dict(entry, **{field: key(entry[field]) for field in KEY_FIELDS if field in entry})
                for entry in entries
            ]

        folders = {folder_key: {"path": list(path)} for path, folder_key in keys.items()}
        for new_key, entry in (new_folders or {}).items():
            folders[new_key] = dict(entry, parent=key(entry["parent"]))
        starter = starter or self.owner
        now = usage.clock()
        return MReorganizeProposal.objects.create(
            user_id=starter.pk,
            team_id=self.team.pk,
            started_by=starter.pk,
            request_id="team-apply-%s" % starter.pk,
            status=READY,
            level="reorganize",
            site_amount="many",
            proposal={
                "folders": folders,
                **{
                    section: keyed(sections.get(section, []))
                    for section in ("ops", "moves", "dead", "adds", "icons")
                },
            },
            answer={"folder_ids": scope.key_ids()},
            decisions=decisions or {},
            created_date=now,
            updated_date=now,
            finished_date=now,
        )

    def apply(self, user, proposal, version=None):
        """POST /reorganize/apply as the dialog sends it, with the decisions_version it shows unless another is given,
        and then what the request queued for after its commit, as the commit at the end of a real request runs it.
        """
        if version is None:
            proposal.reload()
            version = proposal.decisions_version or 0
        queued = len(connection.run_on_commit)
        response = self.client_for(user).post(
            "/reorganize/apply", {"proposal_id": str(proposal.id), "decisions_version": version}
        )
        callbacks = connection.run_on_commit[queued:]
        del connection.run_on_commit[queued:]
        for _, callback in callbacks:
            callback()
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def team_tree(self):
        """The team's folders as a run reads them: each folder's sites in the order they were added, then its folders
        by title."""
        return read_team(self.team.pk, None).scope.folders

    def reloads(self):
        """The accounts told to load their feed list again since the last heard(), once for each time."""
        told = sorted(
            call.args[0] for call in self.published.call_args_list if call.args[1] == "reload:feeds"
        )
        return told

    def auto_mark_read(self, user):
        return {
            setting.folder_title: setting.auto_mark_read_days
            for setting in MFolderAutoMarkRead.objects(user_id=user.pk)
        }

    def stale(self, *feeds):
        """Sites last fetched two days ago, which following them fetches first (apps/team/sites.py)."""
        Feed.objects.filter(pk__in=[feed.pk for feed in feeds]).update(
            last_update=datetime.datetime.utcnow() - datetime.timedelta(days=2)
        )

    def stored(self, proposal):
        return MReorganizeProposal.objects.get(id=proposal.id)


class Test_TeamApply(TeamApplyMixin, TestCase):
    def test_an_apply_makes_each_change_once_for_everyone_and_keeps_all_it_changed_in_its_record(self):
        alpha, beta, stale, fresh, quiet = (
            self.site(name) for name in ("alpha", "beta", "stale", "fresh", "quiet")
        )
        metro = self.team_folder("Metro", feeds=[alpha, beta], assigned=[self.rosa])
        old = self.team_folder("Old")
        self.add_sites(self.city_hall, stale)
        self.add_sites(self.root, quiet)
        proposal = self.proposal_ready(
            new_folders={"n1": {"name": "Wire", "parent": []}},
            ops=[
                op("o1", "create", "n1"),
                op("o2", "rename", ["City Hall"], name="Civic"),
                op("o3", "merge", ["Metro"], into=["City Hall"]),
                op("o4", "remove", ["Old"]),
            ],
            moves=[
                move("m1", self.harbor.pk, [], "n1"),
                move("m2", alpha.pk, ["Metro"], ["City Hall"]),
                move("m3", beta.pk, ["Metro"], "n1"),
                move("m4", self.city.pk, ["City Hall"], "n1"),
            ],
            dead=[dead_site("d1", quiet.pk, "mute"), dead_site("d2", stale.pk, "unsubscribe")],
            adds=[add("a1", fresh.pk, "n1")],
            icons=[icon_entry("i1", "n1")],
            decisions={"moves": {"m4": {"arrive": True, "leave": False}}},
        )
        city_hall_id, metro_id, old_id, root_id = self.city_hall.pk, metro.pk, old.pk, self.root.pk
        before_placements = list(
            TeamFeed.objects.filter(team=self.team)
            .order_by("pk")
            .values_list("pk", "team_folder_id", "feed_id")
        )
        self.heard()

        applied = self.apply(self.marta, proposal)

        self.assertEqual(applied["code"], 1, applied)
        wire = TeamFolder.objects.get(team=self.team, title="Wire")
        self.assertEqual(
            self.team_tree(),
            [
                quiet.pk,
                {"Civic": [self.city.pk, alpha.pk]},
                {"Wire": [self.harbor.pk, beta.pk, self.city.pk, fresh.pk]},
            ],
        )
        result = applied["proposal"]["result"]
        self.assertEqual(
            {name: result[name] for name in COUNTED},
            {
                "moved": 3,
                "copied": 1,
                "folders_created": 1,
                "folders_changed": 1,
                "folders_merged": 1,
                "folders_removed": 1,
                "muted": 1,
                "unsubscribed": 1,
                "added": 1,
                "icons": 1,
                "skipped": [],
            },
        )
        self.assertEqual(
            self.subscribed(self.owner),
            {
                self.city.pk: True,
                self.harbor.pk: True,
                self.weather.pk: True,
                alpha.pk: True,
                beta.pk: True,
                quiet.pk: False,
                fresh.pk: True,
            },
        )
        self.assertEqual(TeamSiteMute.objects.get(team=self.team, feed=quiet).muted_by, self.marta)
        self.assertEqual(
            TeamFolder.icon_json(*(getattr(wire, field) for field in TeamFolder.ICON_FIELDS)),
            {"icon_type": "preset", "icon_data": "newspaper", "icon_color": "#1e88e5", "icon_set": "lucide"},
        )
        self.assertEqual(self.assignees(TeamFolder.objects.get(pk=city_hall_id)), {self.rosa.pk})
        # apps/reorganize/test_team_apply.py: everyone on the team is told to reload once for the whole run, and the
        # team's other manager hears that marta applied it.
        self.assertEqual(self.reloads(), ["marta", "owner", "rosa", "tomas"])
        self.assertEqual(
            self.heard(),
            [
                ("owner", "changed", str(proposal.id), "marta"),
                ("rosa", "changed", str(proposal.id), "marta"),
                ("tomas", "changed", str(proposal.id), "marta"),
            ],
        )

        record = TeamReorganization.objects.get(team=self.team)
        shown = applied["proposal"]
        # apps/reorganize/test_team_apply.py: the applier's dialog offers its undo until the record runs out.
        self.assertEqual(
            (shown["status"], shown["reorganization_id"], shown["applied_by"]["username"], shown["can_undo"]),
            (APPLIED, record.pk, "marta", True),
        )
        self.assertEqual(shown["undo_until"], record.expire_date.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertEqual(record.expire_date - record.created_date, datetime.timedelta(days=7))
        self.assertEqual(
            (record.actor, record.owner, record.proposal_id), (self.marta, self.owner, str(proposal.id))
        )
        before = record.before
        self.assertEqual(before["covered"], [root_id, city_hall_id, metro_id, old_id])
        folders = {folder["id"]: folder for folder in before["folders"]}
        self.assertEqual(
            (folders[city_hall_id]["title"], folders[city_hall_id]["parent_id"], folders[old_id]["title"]),
            ("City Hall", root_id, "Old"),
        )
        self.assertEqual(
            [(person["user_id"], person["kind"]) for person in folders[metro_id]["people"]],
            [(self.rosa.pk, "assigned")],
        )
        self.assertEqual(
            [(row["id"], row["team_folder_id"], row["feed_id"]) for row in before["placements"]],
            before_placements,
        )
        self.assertEqual(
            {site["feed_id"]: (site["subscription"] or {}).get("active") for site in before["sites"]},
            {quiet.pk: True, stale.pk: True, fresh.pk: None},
        )
        changes = record.changes
        self.assertEqual(changes["folders_created"], [{"id": wire.pk, "parent_id": root_id, "title": "Wire"}])
        self.assertEqual(
            changes["folders_changed"],
            [
                {
                    "id": city_hall_id,
                    "before": {"parent_id": root_id, "title": "City Hall"},
                    "after": {"parent_id": root_id, "title": "Civic"},
                }
            ],
        )
        self.assertEqual(
            changes["folders_deleted"],
            [{"id": metro_id, "into_id": city_hall_id}, {"id": old_id, "into_id": None}],
        )
        self.assertEqual(
            sorted(
                (row["feed_id"], row["from_folder_id"], row["to_folder_id"])
                for row in changes["placements_moved"]
            ),
            sorted(
                [
                    (self.harbor.pk, root_id, wire.pk),
                    (alpha.pk, metro_id, city_hall_id),
                    (beta.pk, metro_id, wire.pk),
                ]
            ),
        )
        self.assertEqual(
            sorted((row["feed_id"], row["folder_id"]) for row in changes["placements_added"]),
            sorted([(self.city.pk, wire.pk), (fresh.pk, wire.pk)]),
        )
        self.assertEqual(
            [(row["feed_id"], row["folder_id"]) for row in changes["placements_deleted"]],
            [(stale.pk, city_hall_id)],
        )
        self.assertEqual(changes["muted"], [{"feed_id": quiet.pk}])
        self.assertEqual(changes["unsubscribed"], [{"feed_id": stale.pk, "owner_keeps": False}])
        self.assertEqual(
            [(row["feed_id"], row["made"], row["unmuted"]) for row in changes["added"]],
            [(fresh.pk, True, False)],
        )
        self.assertEqual(
            changes["added"][0]["placement_id"], TeamFeed.objects.get(team_folder=wire, feed=fresh).pk
        )
        self.assertEqual([row["folder_id"] for row in changes["icons"]], [wire.pk])
        self.assertEqual(
            changes["assignees_moved"],
            [{"from_folder_id": metro_id, "to_folder_id": city_hall_id, "user_ids": [self.rosa.pk]}],
        )

        # apps/reorganize/test_team_apply.py: flat-team principle — every active teammate lists the Activity entry.
        [entry] = TeamActivity.objects.filter(team=self.team, action=reorganize.ACTION)
        self.assertEqual((entry.actor, entry.details["reorganization_id"]), (self.marta, record.pk))
        listed = {
            user.username: [
                item["action"] for item in self.get(user, "activity", team_id=self.team.pk)["activities"]
            ]
            for user in (self.owner, self.rosa)
        }
        self.assertIn(reorganize.ACTION, listed["owner"])
        self.assertIn(reorganize.ACTION, listed["rosa"])

    def test_an_apply_changes_nothing_of_anyones_own_but_the_owners_subscriptions_as_the_teams_sites(self):
        gale, stale = self.site("gale"), self.site("stale")
        self.add_sites(self.city_hall, stale)
        # apps/reorganize/test_team_apply.py: the owner also files stale in their own Desk, marta, who applies, has a
        # folder of her own titled as the team's City Hall with a setting under that title, and rosa files the
        # team's harbor in a folder of her own.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, stale.pk]}])
        self.own_folders(self.marta, [{"City Hall": [gale.pk]}])
        MFolderAutoMarkRead.save_folder_setting(self.marta.pk, "City Hall", 5)
        self.own_folders(self.rosa, [{"Mine": [self.harbor.pk]}])
        people = (self.owner, self.marta, self.rosa)
        own_before = {
            user.username: (self.own_folders_of(user), self.subscribed(user)) for user in people[1:]
        }
        owner_folders = self.own_folders_of(self.owner)
        proposal = self.proposal_ready(
            ops=[op("o1", "rename", ["City Hall"], name="Civic")],
            dead=[dead_site("d1", stale.pk, "unsubscribe"), dead_site("d2", self.harbor.pk, "mute")],
            icons=[icon_entry("i1", ["City Hall"])],
        )

        applied = self.apply(self.marta, proposal)

        self.assertEqual(applied["code"], 1, applied)
        self.assertEqual(self.team_tree(), [self.harbor.pk, {"Civic": [self.city.pk]}])
        self.assertEqual(
            {user.username: (self.own_folders_of(user), self.subscribed(user)) for user in people[1:]},
            own_before,
        )
        self.assertEqual(self.own_folders_of(self.owner), owner_folders)
        # apps/reorganize/test_team_apply.py: stale left the team and stays the owner's own, filed in Desk; harbor is
        # muted for the team on the owner's subscription, and rosa's own stays as it was.
        owner_subscriptions = self.subscribed(self.owner)
        self.assertEqual((owner_subscriptions[stale.pk], owner_subscriptions[self.harbor.pk]), (True, False))
        self.assertEqual(
            TeamReorganization.objects.get(team=self.team).changes["unsubscribed"],
            [{"feed_id": stale.pk, "owner_keeps": True}],
        )
        self.assertEqual(MFolderIcon.objects(user_id__in=[user.pk for user in people]).count(), 0)
        self.assertEqual(self.auto_mark_read(self.marta), {"City Hall": 5})

    def test_an_apply_uses_only_the_choices_its_screen_showed(self):
        self.team_folder("Old")
        proposal = self.proposal_ready(
            ops=[op("o1", "rename", ["City Hall"], name="Civic"), op("o2", "remove", ["Old"])]
        )
        self.assertEqual(self.choose(self.marta, proposal, o1=False)["decisions_version"], 1)
        before = self.folder_state()

        refused = [self.apply(self.owner, proposal, version=sent) for sent in (0, "")]

        self.assertEqual([answer["reason"] for answer in refused], [DECISIONS_CHANGED, DECISIONS_CHANGED])
        # apps/reorganize/test_team_apply.py: the dialog is sent the proposal as it is now, to draw again.
        self.assertEqual(
            (refused[0]["proposal"]["decisions_version"], refused[0]["proposal"]["decisions"]["ops"]["o1"]),
            (1, False),
        )
        self.assertEqual(self.folder_state(), before)
        stored = self.stored(proposal)
        self.assertEqual((stored.status, stored.applied_by), (READY, None))

        applied = self.apply(self.owner, proposal, version=1)

        self.assertEqual(applied["code"], 1, applied)
        self.assertEqual(self.team_tree(), [self.harbor.pk, {"City Hall": [self.city.pk]}])

    def test_renames_carry_what_each_teammate_keeps_under_a_folder_with_it_through_a_trade_and_a_chain(self):
        art, biz, ward = (self.site(name) for name in ("art", "biz", "ward"))
        self.team_folder("Arts", feeds=[art])
        self.team_folder("Business", feeds=[biz])
        politics = self.team_folder("Politics")
        self.team_folder("Quarter", parent=politics, feeds=[ward])
        for title, days in (("Arts", 1), ("Business", 2), ("Politics", 3), ("Politics - Quarter", 4)):
            MFolderAutoMarkRead.save_folder_setting(self.rosa.pk, "Harbor Dispatch - %s" % title, days)
        # apps/reorganize/test_team_apply.py: Arts and Business trade titles by way of a third, and Politics and the
        # folder inside it are both renamed.
        proposal = self.proposal_ready(
            ops=[
                op("o1", "rename", ["Arts"], name="Interim"),
                op("o2", "rename", ["Business"], name="Arts"),
                op("o3", "rename", ["Arts"], name="Business"),
                op("o4", "rename", ["Politics"], name="Policy"),
                op("o5", "rename", ["Politics", "Quarter"], name="Ward"),
            ]
        )
        queued = []
        self.patch(MoveTeamFolderPaths, "delay", side_effect=lambda **kwargs: queued.append(kwargs))

        applied = self.apply(self.marta, proposal)

        self.assertEqual((applied["code"], applied["proposal"]["result"]["skipped"]), (1, []), applied)
        self.assertEqual(
            self.team_tree(),
            [
                self.harbor.pk,
                {"Arts": [biz.pk]},
                {"Business": [art.pk]},
                {"City Hall": [self.city.pk]},
                {"Policy": [{"Ward": [ward.pk]}]},
            ],
        )
        self.assertEqual(TeamPathMove.objects.filter(team=self.team).count(), 1)
        for kwargs in queued:
            MoveTeamFolderPaths.apply(kwargs=kwargs).get()
        self.assertEqual(
            self.auto_mark_read(self.rosa),
            {
                "Harbor Dispatch - Business": 1,
                "Harbor Dispatch - Arts": 2,
                "Harbor Dispatch - Policy": 3,
                "Harbor Dispatch - Policy - Ward": 4,
            },
        )

    def test_an_apply_that_fails_partway_changes_nothing_and_its_proposal_is_ready_again_with_its_choices(
        self,
    ):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        self.team_folder("Old")
        proposal = self.proposal_ready(
            ops=[op("o1", "rename", ["City Hall"], name="Civic"), op("o2", "remove", ["Old"])],
            dead=[dead_site("d1", quiet.pk, "mute")],
        )
        self.choose(self.marta, proposal, o2=False)
        before = self.folder_state()
        self.heard()

        # apps/reorganize/test_team_apply.py: the database refuses the mute, after the run renamed City Hall and
        # recorded its path move.
        with patch.object(UserSubscription, "save", side_effect=DatabaseError("connection lost")):
            with self.assertRaises(DatabaseError):
                self.apply(self.owner, proposal)

        self.assertEqual(self.folder_state(), before)
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())
        self.assertFalse(TeamReorganization.objects.filter(team=self.team).exists())
        self.assertEqual((self.reloads(), self.heard()), ([], []))
        stored = self.stored(proposal)
        self.assertEqual(
            (
                stored.status,
                stored.decisions,
                stored.applied_by,
                stored.result or None,
                stored.reorganization_id,
            ),
            (READY, {"ops": {"o2": False}}, None, None, None),
        )

        applied = self.apply(self.owner, proposal)

        self.assertEqual(applied["code"], 1, applied)
        self.assertEqual(self.team_tree(), [self.harbor.pk, quiet.pk, {"Civic": [self.city.pk]}, {"Old": []}])

    def test_no_merge_or_remove_takes_a_folder_that_still_holds_a_site_with_it(self):
        alpha = self.site("alpha")
        self.team_folder("Metro", feeds=[alpha])
        # apps/reorganize/test_team_apply.py: alpha is also in a folder only marta and the owner get, so no run moves
        # it, and Metro keeps it.
        self.team_folder("Private", audience=[self.marta], feeds=[alpha])
        proposal = self.proposal_ready(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"])],
        )

        applied = self.apply(self.owner, proposal)

        self.assertEqual(self.skips(applied), {"m1": LOCKED, "o1": NOT_EMPTY})
        self.assertEqual(
            self.team_feed_ids(TeamFolder.objects.get(team=self.team, title="Metro")), [alpha.pk]
        )

        # apps/reorganize/test_team_apply.py: a plan that merged Metro all the same is a fault, and the whole apply
        # rolls back, the rename before it included.
        plan_for = reorganize.apply_plan

        def merging_metro(folders, proposal, decisions, locks, refused=None):
            result = plan_for(folders, proposal, decisions, locks, refused=refused)
            result.merged.append({"old": ["Metro"], "into": [], "into_key": "root"})
            return result

        second = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        before = self.folder_state()
        with patch.object(reorganize, "apply_plan", side_effect=merging_metro):
            with self.assertRaises(PlanError):
                self.apply(self.owner, second)

        self.assertEqual(self.folder_state(), before)
        self.assertEqual(self.stored(second).status, READY)

    def test_a_merge_gives_its_assignees_to_the_folder_it_merges_into_once_those_who_left_included(self):
        gone = self.reader("gone")
        self.join(gone)
        metro = self.team_folder("Metro", assigned=[self.rosa, gone])
        TeamFolderMember.objects.create(
            team_folder=self.city_hall, user=self.rosa, kind=TeamFolderMember.KIND_ASSIGNED
        )
        self.leave(gone)
        proposal = self.proposal_ready(ops=[op("o1", "merge", ["Metro"], into=["City Hall"])])

        applied = self.apply(self.owner, proposal)

        self.assertEqual(applied["code"], 1, applied)
        self.assertFalse(TeamFolder.objects.filter(pk=metro.pk).exists())
        self.assertEqual(
            sorted(
                TeamFolderMember.objects.filter(
                    team_folder=self.city_hall, kind=TeamFolderMember.KIND_ASSIGNED
                ).values_list("user_id", flat=True)
            ),
            [self.rosa.pk, gone.pk],
        )
        self.assertEqual(
            TeamReorganization.objects.get(team=self.team).changes["assignees_moved"],
            [{"from_folder_id": metro.pk, "to_folder_id": self.city_hall.pk, "user_ids": [gone.pk]}],
        )

    def test_an_item_for_a_folder_changed_or_no_longer_covered_since_is_skipped_and_one_without_ids_refused(
        self,
    ):
        alpha, beta, gamma = (self.site(name) for name in ("alpha", "beta", "gamma"))
        metro = self.team_folder("Metro", feeds=[alpha])
        self.team_folder("Notes", parent=metro, feeds=[beta])
        ledger = self.team_folder("Ledger", feeds=[gamma])
        proposal = self.proposal_ready(
            new_folders={"n1": {"name": "Lines", "parent": ["Metro"]}},
            ops=[
                op("o1", "rename", ["Metro"], name="Mobility"),
                op("o2", "create", "n1"),
                op("o3", "rename", ["City Hall"], name="Civic"),
                op("o4", "rename", ["Ledger"], name="Books"),
                op("o5", "rename", ["Metro", "Notes"], name="Memos"),
            ],
            moves=[
                move("m1", alpha.pk, ["Metro"], "n1"),
                move("m2", self.city.pk, ["City Hall"], ["Ledger"]),
            ],
            icons=[icon_entry("i1", ["Metro"])],
        )
        # apps/reorganize/test_team_apply.py: since the proposal was made, marta renamed Metro, the owner made a new
        # folder titled Metro in its place, and Ledger is read with read receipts.
        self.assertEqual(self.edit(self.marta, "rename", folder_id=metro.pk, title="Transit")["code"], 1)
        self.assertEqual(self.edit(self.owner, "create", title="Metro")["code"], 1)
        self.assertEqual(
            self.edit(self.owner, "read_mode", folder_id=ledger.pk, read_mode="receipts")["code"], 1
        )

        applied = self.apply(self.owner, proposal)

        self.assertEqual(
            self.skips(applied),
            {
                "o1": FOLDER_CHANGED,
                "o2": FOLDER_CHANGED,
                "o5": FOLDER_CHANGED,
                "m1": FOLDER_CHANGED,
                "i1": FOLDER_CHANGED,
                "o4": LOCKED,
                "m2": LOCKED,
            },
        )
        self.assertEqual(
            self.team_tree(),
            [
                self.harbor.pk,
                {"Civic": [self.city.pk]},
                {"Ledger": [gamma.pk]},
                {"Metro": []},
                {"Transit": [alpha.pk, {"Notes": [beta.pk]}]},
            ],
        )
        new_metro = TeamFolder.objects.get(team=self.team, title="Metro")
        self.assertIsNone(
            TeamFolder.icon_json(*(getattr(new_metro, field) for field in TeamFolder.ICON_FIELDS))
        )

        # apps/reorganize/test_team_apply.py: a proposal kept without its folders' ids, as one made before they were
        # kept, can't be checked against the team's folders, so it is refused and stays as it was.
        outdated = self.proposal_ready(ops=[op("o1", "rename", ["Civic"], name="Civic Center")])
        MReorganizeProposal.objects(id=outdated.id).update(set__answer={})
        before = self.folder_state()

        refused = self.apply(self.owner, outdated)

        self.assertEqual(refused["reason"], PROPOSAL_OUTDATED)
        self.assertEqual(self.folder_state(), before)
        self.assertEqual((self.stored(outdated).status, self.stored(outdated).applied_by), (READY, None))

    def test_an_apply_adds_only_the_sites_the_team_can_and_fetches_none_in_its_request(self):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        self.team_folder("Metro")
        brisk, gale, lonely, extra = (self.site(name) for name in ("brisk", "gale", "lonely", "extra"))
        Feed.objects.filter(pk=lonely.pk).update(num_subscribers=1)
        letter = self.site("letter")
        Feed.objects.filter(pk=letter.pk).update(feed_address="newsletter:letter@example.com")
        self.stale(brisk, gale)
        # apps/reorganize/test_team_apply.py: the team has room for one more site, and muting quiet makes one more.
        self.patch(sites, "site_limit", return_value=self.team_sites_count() + 1)
        proposal = self.proposal_ready(
            dead=[dead_site("d1", quiet.pk, "mute")],
            adds=[
                add("a1", brisk.pk, ["City Hall"]),
                add("a2", lonely.pk, ["City Hall"]),
                add("a3", letter.pk, ["City Hall"]),
                add("a4", gale.pk, ["City Hall"]),
                add("a5", extra.pk, ["Metro"]),
                add("a6", self.harbor.pk, ["Metro"]),
            ],
        )
        fetched, queued_fetches = [], []
        self.patch(Feed, "update", new=lambda feed, *args, **kwargs: fetched.append(feed.pk))
        self.patch(
            Feed,
            "schedule_feed_fetch_immediately",
            new=lambda feed, verbose=True: queued_fetches.append(feed.pk),
        )
        set_up = self.patch(SetUpTeamSites, "delay")

        applied = self.apply(self.owner, proposal)

        self.assertEqual(
            self.skips(applied),
            {"a2": UNAVAILABLE, "a3": UNAVAILABLE, "a5": SITE_LIMIT, "a6": ALREADY_SUBSCRIBED},
        )
        self.assertEqual(self.team_tree()[2], {"City Hall": [self.city.pk, brisk.pk, gale.pk]})
        owner_subscriptions = self.subscribed(self.owner)
        self.assertEqual(
            [owner_subscriptions.get(feed.pk) for feed in (brisk, gale, lonely, letter, extra, quiet)],
            [True, True, None, None, None, False],
        )
        # apps/reorganize/test_team_apply.py: the request fetched nothing, and queued one task to set both sites up,
        # which its record keeps until the task takes them.
        self.assertEqual(fetched, [])
        [setup] = set_up.call_args_list
        record = TeamReorganization.objects.get(pk=setup.kwargs["reorganization_id"])
        self.assertEqual(
            [(feed_id, made) for feed_id, made, _ in record.pending_work["set_up"]],
            [(brisk.pk, True), (gale.pk, True)],
        )

        SetUpTeamSites.apply(kwargs=setup.kwargs).get()

        self.assertEqual((fetched, queued_fetches), ([], [brisk.pk, gale.pk]))
        record.refresh_from_db()
        self.assertIsNone(record.pending_work)

    def test_a_teammate_marking_a_story_of_a_site_the_team_left_marks_nothing_on_the_owners_account(self):
        stale = self.site("stale")
        self.add_sites(self.city_hall, stale)
        before, after = self.story(stale, "Before"), self.story(stale, "After")
        self.reader_post(self.rosa, "mark_story_hashes_as_read", story_hash=[before.story_hash])
        owner_reads = "RS:%s:%s" % (self.owner.pk, stale.pk)
        self.assertTrue(self.r.sismember(owner_reads, before.story_hash))
        proposal = self.proposal_ready(dead=[dead_site("d1", stale.pk, "unsubscribe")])
        self.assertEqual(self.apply(self.owner, proposal)["code"], 1)

        marked = self.reader_post(self.rosa, "mark_story_hashes_as_read", story_hash=[after.story_hash])

        self.assertEqual(marked["code"], 1, marked)
        self.assertFalse(self.r.sismember(owner_reads, after.story_hash))

    def test_an_apply_waits_while_a_hand_over_moves_the_teams_sites_and_applies_after(self):
        proposal = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        Team.objects.filter(pk=self.team.pk).update(state_user_id=self.tomas.pk)
        before = self.folder_state()

        refused = self.apply(self.owner, proposal)

        self.assertEqual(refused["reason"], TEAM_MOVING)
        self.assertEqual(self.folder_state(), before)
        self.assertEqual(self.stored(proposal).status, READY)
        Team.objects.filter(pk=self.team.pk).update(state_user_id=None)
        self.assertEqual(self.apply(self.owner, proposal)["code"], 1)

    def test_a_proposal_whose_apply_ended_with_its_process_is_settled_by_the_next_read_by_its_record(self):
        class ProcessGone(BaseException):
            """apps/reorganize/test_team_apply.py: the process ends here, so nothing after it runs."""

        proposal = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        with patch.object(TeamActivity, "log", side_effect=ProcessGone), self.assertRaises(ProcessGone):
            self.apply(self.owner, proposal)
        self.assertEqual(self.stored(proposal).status, APPLYING)
        self.heard()

        # apps/reorganize/test_team_apply.py: before its commit, so nothing was kept and the proposal is ready again.
        shown = self.team_status(self.marta)["proposal"]

        self.assertEqual((shown["status"], shown["applied_by"]), (READY, None))
        self.assertEqual(
            self.heard(),
            [
                ("owner", "changed", str(proposal.id), None),
                ("rosa", "changed", str(proposal.id), None),
                ("tomas", "changed", str(proposal.id), None),
            ],
        )
        self.assertEqual(self.team_tree(), [self.harbor.pk, {"City Hall": [self.city.pk]}])

        with patch.object(reorganize._TeamApply, "finish", side_effect=ProcessGone), self.assertRaises(
            ProcessGone
        ):
            self.apply(self.owner, proposal)
        self.assertEqual(self.stored(proposal).status, APPLYING)

        # apps/reorganize/test_team_apply.py: after its commit, so its record is kept and the proposal is applied.
        shown = self.team_status(self.marta)["proposal"]

        record = TeamReorganization.objects.get(team=self.team)
        self.assertEqual(
            (shown["status"], shown["reorganization_id"], shown["result"]["folders_changed"]),
            (APPLIED, record.pk, 1),
        )
        self.assertEqual(self.team_tree(), [self.harbor.pk, {"Civic": [self.city.pk]}])

        # apps/reorganize/test_team_apply.py: another apply left applying after its commit, whose record an undo
        # marks undone through the team's undo, the undo's process ending too before it moves the proposal on, is
        # undone at the record's date by the next read.
        later = self.proposal_ready(ops=[op("o1", "rename", ["Civic"], name="Town")])
        with patch.object(reorganize._TeamApply, "finish", side_effect=ProcessGone), self.assertRaises(
            ProcessGone
        ):
            self.apply(self.owner, later)
        later_record = TeamReorganization.objects.get(proposal_id=str(later.id))
        with patch.object(reorganize._TeamUndo, "finish", side_effect=ProcessGone), self.assertRaises(
            ProcessGone
        ):
            self.post(self.owner, "undo_reorganize", team_id=self.team.pk, reorganization_id=later_record.pk)
        self.assertEqual(self.stored(later).status, APPLYING)
        self.assertEqual(self.team_status(self.marta)["proposal"]["status"], UNDONE)
        later_record.refresh_from_db()
        undone_date = later_record.undone_date
        self.assertEqual(
            self.stored(later).undone_date,
            undone_date.replace(microsecond=undone_date.microsecond // 1000 * 1000),
        )


class Test_TeamApplyClaims(TeamApplyMixin, TestCase):
    def test_a_late_settle_of_an_abandoned_claim_leaves_a_newer_claim_alone_and_its_apply_ends_applied(self):
        proposal = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        # apps/reorganize/test_team_apply.py: a process that ended after claiming the proposal left this claim, and a
        # reader settles it: ready again.
        MReorganizeProposal.objects(id=proposal.id).update(set__status=APPLYING, set__apply_claim="abandoned")
        self.assertEqual(self.team_status(self.marta)["proposal"]["status"], READY)
        bump = Team.bump_folders_version

        def late_settle(team_id):
            # apps/reorganize/test_team_apply.py: another reader, which found the same claim before the first ended
            # it, settles it while the owner's apply of the proposal writes.
            team_proposals._settle_claim(self.team.pk, proposal.id, "abandoned")
            return bump(team_id)

        with patch.object(Team, "bump_folders_version", side_effect=late_settle):
            applied = self.apply(self.owner, proposal)

        self.assertEqual(applied["code"], 1, applied)
        stored = self.stored(proposal)
        self.assertEqual(
            (stored.status, stored.reorganization_id),
            (APPLIED, TeamReorganization.objects.get(team=self.team).pk),
        )

    def test_a_late_release_by_an_apply_that_faulted_leaves_a_newer_claim_alone(self):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        proposal = self.proposal_ready(
            ops=[op("o1", "rename", ["City Hall"], name="Civic")], dead=[dead_site("d1", quiet.pk, "mute")]
        )
        mute, release = reorganize.mute_for_team, reorganize.release_team_apply
        faults = [DatabaseError("connection lost")]
        newer = []

        def mute_once(*args, **kwargs):
            if faults:
                raise faults.pop()
            return mute(*args, **kwargs)

        def late_release(proposal_id, claim):
            # apps/reorganize/test_team_apply.py: before the owner's apply, rolled back, ends its claim, a reader
            # settles the claim away and marta applies the proposal again, and the owner's release lands while her
            # apply writes.
            self.team_status(self.owner)
            bump = Team.bump_folders_version

            def release_then_bump(team_id):
                release(proposal_id, claim)
                return bump(team_id)

            with patch.object(Team, "bump_folders_version", side_effect=release_then_bump):
                newer.append(self.apply(self.marta, proposal))
            return release(proposal_id, claim)

        with patch.object(reorganize, "mute_for_team", side_effect=mute_once):
            with patch.object(reorganize, "release_team_apply", side_effect=late_release):
                with self.assertRaises(DatabaseError):
                    self.apply(self.owner, proposal)

        self.assertEqual(newer[0]["code"], 1, newer)
        stored = self.stored(proposal)
        self.assertEqual((stored.status, stored.applied_by), (APPLIED, self.marta.pk))
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "Civic")


class Test_TeamApplyWorkLeft(TeamApplyMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.stale, self.fresh = self.site("stale"), self.site("fresh")
        self.add_sites(self.city_hall, self.stale)
        self.proposal = self.proposal_ready(
            dead=[dead_site("d1", self.stale.pk, "unsubscribe")],
            adds=[add("a1", self.fresh.pk, ["City Hall"])],
        )

    def hourly_runs_twice(self, record):
        """The work `record` left, as old as the hourly task looks for, then the hourly task run, the setup task it
        queued run, and the hourly task run again: [(the recounts it queued, the setups it queued)] after each run.
        """
        TeamReorganization.objects.filter(pk=record.pk).update(
            pending_work=dict(
                record.pending_work,
                since=(datetime.datetime.now() - reorganize.WORK_LEFT_AFTER * 2).isoformat(),
            )
        )
        recounts, setups = [], []
        self.patch(RecountTeamSites, "delay", side_effect=lambda **kwargs: recounts.append(kwargs))
        self.patch(SetUpTeamSites, "delay", side_effect=lambda **kwargs: setups.append(kwargs))
        queued = []
        TeamProGrants()
        queued.append((list(recounts), list(setups)))
        for kwargs in setups:
            SetUpTeamSites.apply(kwargs=kwargs).get()
        TeamProGrants()
        queued.append((list(recounts), list(setups)))
        return queued

    def test_work_a_broker_refused_after_the_commit_is_queued_again_by_the_hourly_task_once(self):
        refused = OperationalError("broker unreachable")
        with patch.object(RecountTeamSites, "delay", side_effect=refused):
            with patch.object(SetUpTeamSites, "delay", side_effect=refused):
                applied = self.apply(self.owner, self.proposal)

        self.assertEqual(applied["code"], 1, applied)
        self.assertEqual(self.stored(self.proposal).status, APPLIED)
        record = TeamReorganization.objects.get(team=self.team)
        self.assertEqual(
            (record.pending_work["recount"], [entry[0] for entry in record.pending_work["set_up"]]),
            ([self.stale.pk], [self.fresh.pk]),
        )

        queued = self.hourly_runs_twice(record)

        once = ([{"feed_ids": [self.stale.pk]}], [{"reorganization_id": record.pk}])
        self.assertEqual(queued, [once, once])
        record.refresh_from_db()
        self.assertIsNone(record.pending_work)

    def test_work_a_process_that_ended_after_the_commit_left_is_queued_by_the_hourly_task(self):
        class ProcessGone(BaseException):
            """apps/reorganize/test_team_apply.py: the process ends here, so nothing after it runs."""

        with patch.object(reorganize, "queue_left_work", side_effect=ProcessGone):
            with self.assertRaises(ProcessGone):
                self.apply(self.owner, self.proposal)
        record = TeamReorganization.objects.get(team=self.team)
        self.assertEqual(
            (record.pending_work or {}).get("recount"), [self.stale.pk], "the record keeps the work left"
        )

        queued = self.hourly_runs_twice(record)

        once = ([{"feed_ids": [self.stale.pk]}], [{"reorganization_id": record.pk}])
        self.assertEqual(queued, [once, once])
        record.refresh_from_db()
        self.assertIsNone(record.pending_work)

    def test_a_setup_that_ends_partway_leaves_the_sites_after_it_on_the_record_for_the_hourly_task(self):
        class WorkerGone(BaseException):
            """apps/reorganize/test_team_apply.py: the worker ends here, so nothing after it runs."""

        brisk, gale = self.site("brisk"), self.site("gale")
        proposal = self.proposal_ready(
            adds=[
                add("a1", self.fresh.pk, ["City Hall"]),
                add("a2", brisk.pk, ["City Hall"]),
                add("a3", gale.pk, ["City Hall"]),
            ]
        )
        self.patch(SetUpTeamSites, "delay")
        self.assertEqual(self.apply(self.owner, proposal)["code"], 1)
        record = TeamReorganization.objects.get(team=self.team)
        first, *after = [entry[0] for entry in record.pending_work["set_up"]]
        self.assertEqual(sorted([first, *after]), sorted([self.fresh.pk, brisk.pk, gale.pk]))
        set_up = []

        def set_up_one(started, fetch_now=True):
            set_up.append([feed.pk for feed, _, _ in started])

        def worker_ends_after_one(started, fetch_now=True):
            set_up_one(started)
            raise WorkerGone

        with patch.object(team_tasks, "set_up_team_sites", side_effect=worker_ends_after_one):
            with self.assertRaises(WorkerGone):
                SetUpTeamSites.apply(kwargs={"reorganization_id": record.pk}).get()
        record.refresh_from_db()
        left = [entry[0] for entry in (record.pending_work or {}).get("set_up") or []]
        self.assertEqual((set_up, left), ([[first]], after))

        TeamReorganization.objects.filter(pk=record.pk).update(
            pending_work=dict(
                record.pending_work,
                since=(datetime.datetime.now() - reorganize.WORK_LEFT_AFTER * 2).isoformat(),
            )
        )
        setups = []
        self.patch(SetUpTeamSites, "delay", side_effect=lambda **kwargs: setups.append(kwargs))
        TeamProGrants()
        with patch.object(team_tasks, "set_up_team_sites", side_effect=set_up_one):
            for kwargs in setups:
                SetUpTeamSites.apply(kwargs=kwargs).get()

        self.assertEqual(setups, [{"reorganization_id": record.pk}])
        self.assertEqual(set_up, [[first], [after[0]], [after[1]]])
        record.refresh_from_db()
        self.assertIsNone(record.pending_work)


class Test_TeamApplyFoldersLeavingTogether(TeamApplyMixin, TestCase):
    """A design that keeps neither a folder nor a folder inside it makes a merge or a remove of each (apps/reorganize/
    derive.py), listed outer folder first, and a merge into a folder that leaves too names that folder by where it was
    when it left."""

    def setUp(self):
        super().setUp()
        # apps/reorganize/test_team_apply.py: Old (old) with Inner (inner) inside it, and Keep (keep). rosa and gone,
        # who has left the team since, are assigned to Old, tomas and gone to Inner, and rosa to Keep.
        self.gone = self.reader("gone")
        self.join(self.gone)
        self.old_site, self.inner_site, self.keep_site = (
            self.site(name) for name in ("old", "inner", "keep")
        )
        self.old = self.team_folder("Old", feeds=[self.old_site], assigned=[self.rosa, self.gone])
        self.inner = self.team_folder(
            "Inner", parent=self.old, feeds=[self.inner_site], assigned=[self.tomas, self.gone]
        )
        self.keep = self.team_folder("Keep", feeds=[self.keep_site], assigned=[self.rosa])
        self.leave(self.gone)
        self.moves = [
            move("m1", self.old_site.pk, ["Old"], ["Keep"]),
            move("m2", self.inner_site.pk, ["Old", "Inner"], ["Keep"]),
        ]

    def left_for_keep(self, applied, assigned):
        """Old and Inner gone with every row of theirs, their sites in Keep, and Keep's assignees `assigned`, each
        once. Returns the record's changes."""
        self.assertEqual((applied["code"], self.skips(applied)), (1, {}), applied)
        self.assertFalse(TeamFolder.objects.filter(pk__in=[self.old.pk, self.inner.pk]).exists())
        self.assertFalse(
            TeamFolderMember.objects.filter(team_folder_id__in=[self.old.pk, self.inner.pk]).exists()
        )
        self.assertEqual(
            self.team_tree(),
            [
                self.harbor.pk,
                {"City Hall": [self.city.pk]},
                {"Keep": [self.old_site.pk, self.inner_site.pk, self.keep_site.pk]},
            ],
        )
        self.assertEqual(
            sorted(
                TeamFolderMember.objects.filter(
                    team_folder=self.keep, kind=TeamFolderMember.KIND_ASSIGNED
                ).values_list("user_id", flat=True)
            ),
            sorted(user.pk for user in assigned),
        )
        return TeamReorganization.objects.get(team=self.team).changes

    def test_a_folder_and_the_folder_inside_it_both_merged_into_one_that_stays_are_deleted_inner_first(self):
        proposal = self.proposal_ready(
            ops=[
                op("o1", "merge", ["Old"], into=["Keep"]),
                op("o2", "merge", ["Old", "Inner"], into=["Keep"]),
            ],
            moves=self.moves,
        )

        changes = self.left_for_keep(self.apply(self.owner, proposal), [self.rosa, self.gone, self.tomas])

        self.assertEqual(
            changes["folders_deleted"],
            [{"id": self.inner.pk, "into_id": self.keep.pk}, {"id": self.old.pk, "into_id": self.keep.pk}],
        )
        self.assertEqual(
            changes["assignees_moved"],
            [
                {"from_folder_id": self.old.pk, "to_folder_id": self.keep.pk, "user_ids": [self.gone.pk]},
                {"from_folder_id": self.inner.pk, "to_folder_id": self.keep.pk, "user_ids": [self.tomas.pk]},
            ],
        )

    def test_a_folder_merged_away_with_the_folder_inside_it_removed_gives_only_its_own_assignees(self):
        proposal = self.proposal_ready(
            ops=[op("o1", "merge", ["Old"], into=["Keep"]), op("o2", "remove", ["Old", "Inner"])],
            moves=self.moves,
        )

        changes = self.left_for_keep(self.apply(self.owner, proposal), [self.rosa, self.gone])

        self.assertEqual(
            changes["folders_deleted"],
            [{"id": self.inner.pk, "into_id": None}, {"id": self.old.pk, "into_id": self.keep.pk}],
        )
        self.assertEqual(
            changes["assignees_moved"],
            [{"from_folder_id": self.old.pk, "to_folder_id": self.keep.pk, "user_ids": [self.gone.pk]}],
        )

    def test_a_merge_into_a_folder_that_leaves_too_gives_its_assignees_to_the_folder_that_stays(self):
        proposal = self.proposal_ready(
            ops=[
                op("o1", "merge", ["Old", "Inner"], into=["Old"]),
                op("o2", "merge", ["Old"], into=["Keep"]),
            ],
            moves=self.moves,
        )

        changes = self.left_for_keep(self.apply(self.owner, proposal), [self.rosa, self.tomas, self.gone])

        self.assertEqual(
            changes["folders_deleted"],
            [{"id": self.inner.pk, "into_id": self.keep.pk}, {"id": self.old.pk, "into_id": self.keep.pk}],
        )
        self.assertEqual(
            changes["assignees_moved"],
            [
                {
                    "from_folder_id": self.inner.pk,
                    "to_folder_id": self.keep.pk,
                    "user_ids": [self.tomas.pk, self.gone.pk],
                }
            ],
        )

    def test_a_folder_that_leaves_while_a_folder_that_stays_is_inside_it_is_a_fault_that_changes_nothing(
        self,
    ):
        # apps/reorganize/test_team_apply.py: a plan that merges Old away and leaves Inner where it is.
        plan_for = reorganize.apply_plan

        def merging_old(folders, proposal, decisions, locks, refused=None):
            result = plan_for(folders, proposal, decisions, locks, refused=refused)
            result.merged.append({"old": ["Old"], "into": [], "into_key": "root"})
            return result

        proposal = self.proposal_ready(moves=self.moves[:1])
        before = self.folder_state()
        with patch.object(reorganize, "apply_plan", side_effect=merging_old):
            with self.assertRaises(PlanError):
                self.apply(self.owner, proposal)

        self.assertEqual(self.folder_state(), before)
        self.assertEqual(self.stored(proposal).status, READY)


class Test_TeamApplyAtOnce(TeamApplyMixin, TransactionTestCase):
    def request_apply(self, user, proposal, version=0):
        client = self.client_for(user)
        return lambda: json.decode(
            client.post(
                "/reorganize/apply", {"proposal_id": str(proposal.id), "decisions_version": version}
            ).content
        )

    def city_hall_title(self):
        return TeamFolder.objects.get(pk=self.city_hall.pk).title

    def test_two_managers_applying_one_proposal_at_once_apply_it_once(self):
        proposal = self.proposal_ready(
            new_folders={"n1": {"name": "Wire", "parent": []}},
            ops=[op("o1", "create", "n1")],
            moves=[move("m1", self.harbor.pk, [], "n1")],
        )

        first, second = self.while_held(
            self.team.lock, self.request_apply(self.marta, proposal), self.request_apply(self.owner, proposal)
        )

        self.assertEqual((first["code"], second["reason"]), (1, ALREADY_APPLIED))
        self.assertEqual(TeamFolder.objects.filter(team=self.team, title="Wire").count(), 1)
        self.assertEqual(TeamReorganization.objects.filter(team=self.team).count(), 1)
        self.assertEqual(self.stored(proposal).applied_by, self.owner.pk)

    def test_an_apply_and_a_managers_add_at_once_take_the_teams_last_room_once(self):
        fresh, other = self.site("fresh"), self.site("other")
        self.patch(sites, "site_limit", return_value=self.team_sites_count() + 1)
        proposal = self.proposal_ready(adds=[add("a1", fresh.pk, ["City Hall"])])
        client = self.client_for(self.owner)

        def add_by_hand():
            return json.decode(
                client.post(
                    "/team/folders/add_site",
                    {"team_id": self.team.pk, "folder_id": self.city_hall.pk, "feed_id": other.pk},
                ).content
            )

        # apps/reorganize/test_team_apply.py: marta's apply waits for the owner's add, which takes the team's last
        # place, and then counts the room again under the lock.
        added, applied = self.while_held(
            self.team.lock, self.request_apply(self.marta, proposal), add_by_hand
        )

        self.assertEqual(added["code"], 1, added)
        self.assertEqual(applied["code"], 1, applied)
        self.assertEqual(self.skips(applied), {"a1": SITE_LIMIT})
        self.assertEqual(self.team_feed_ids(self.city_hall), [self.city.pk, other.pk])

    def test_a_teammate_removed_while_their_apply_waits_is_refused_and_the_proposal_stays_ready(self):
        proposal = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])

        def remove():
            TeamMember.objects.filter(team=self.team, user=self.marta).update(
                status=TeamMember.STATUS_REMOVED
            )

        _, refused = self.while_held(self.team.lock, self.request_apply(self.marta, proposal), remove)

        self.assertEqual(refused["reason"], NOT_ALLOWED)
        self.assertEqual(self.city_hall_title(), "City Hall")
        self.assertEqual((self.stored(proposal).status, self.stored(proposal).applied_by), (READY, None))

    def test_a_proposal_that_runs_out_while_its_apply_waits_is_never_applied(self):
        proposal = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        MReorganizeProposal.objects(id=proposal.id).update(
            set__finished_date=usage.clock() - SEVEN_DAYS + 30 * SECONDS
        )
        later = usage.clock() + 60 * SECONDS

        def a_minute_passes():
            self.patch(usage, "clock", return_value=later)

        _, refused = self.while_held(
            self.team.lock, self.request_apply(self.marta, proposal), a_minute_passes
        )

        self.assertEqual(refused["reason"], PROPOSAL_EXPIRED)
        self.assertEqual(self.city_hall_title(), "City Hall")
        self.assertFalse(TeamReorganization.objects.filter(team=self.team).exists())
