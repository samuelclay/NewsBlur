"""Reorganize with AI for a team: what a team run covers (apps/reorganize/team_scope.py), the team's locks
(POST /reorganize/locks with scope=team) and the room the team shares (apps/reorganize/usage.py sites_left and room).

Ways this can fail, listed before the code:
- a team run shows the model, or a plan on its scope moves, mutes, unsubscribes from or nests into, a folder shared
  with chosen teammates or read with read receipts or personally, itself or through a folder above it, or a site that
  is also in such a folder;
- a folder left out of a run loses its say over a sibling's new title;
- a team with no folder, or whose folders are none of them covered, gives a run something to work on;
- a member, even one the team lets edit its folders, or someone on no team saves the team's locks;
- a team lock names a folder a run does not cover, the owner and managers keep separate sets, or a team lock and a
  person's own locks reach each other;
- a lock saved for the team does not reach the run's plan;
- the room the review is told differs from what the apply refuses: a suggested site a teammate follows, a dead site a
  teammate still follows that frees nothing;
- an account on no team pays a query more for any of it on the paths a personal run takes.

Team folders are made and changed through the team's own functions and endpoints (apps/team/test_folders.py), the
reorganize endpoints are called as the Organize sites dialog calls them, and what a run would do is read from the
engine a run feeds the scope to (apps/reorganize/derive.py model_view, apps/reorganize/sites.py gather_sites,
apps/reorganize/plan.py apply_plan)."""

from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.reorganize.derive import model_view
from apps.reorganize.models import (
    MReorganizeLocks,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.plan import LOCKED, NAME_TAKEN, SITE_LIMIT, FolderTree, apply_plan
from apps.reorganize.sites import gather_sites
from apps.reorganize.team_scope import NOT_ALLOWED, TeamRunScope
from apps.reorganize.test_apply import add, dead_site, move, op
from apps.reorganize.test_teams import ReorganizeTeamMixin
from apps.team.models import Team, TeamFolder
from utils import json_functions as json

# apps/reorganize/test_team_runs.py: this module's own block of account, site and team ids.
FIRST_USER_ID = 939000
LAST_USER_ID = 940000
TEAM_RUN_IDS = (("auth_user", FIRST_USER_ID), ("feeds", 993009000), ("team_team", FIRST_USER_ID))


class TeamRunMixin(ReorganizeTeamMixin):
    """apps/reorganize/test_team_runs.py: Harbor Dispatch as apps/reorganize/test_teams.py makes it, harbor directly in
    the team's top level folder and city in City Hall, with this module's ids."""

    first_ids = TEAM_RUN_IDS

    def delete_reorganize_documents(self):
        """The proposals, locks and cost records of this module's accounts and teams."""
        in_block = dict(user_id__gte=FIRST_USER_ID, user_id__lt=LAST_USER_ID)
        for document in (MReorganizeProposal, MReorganizeLocks):
            document.objects(**in_block).delete()
        MReorganizeTeamLocks.objects(team_id__gte=FIRST_USER_ID, team_id__lt=LAST_USER_ID).delete()
        MLLMCost.objects(feature="reorganize", **in_block).delete()

    def shown(self, scope, team_locks=None):
        """{feed id: the folders the model reads it in} for each site a run on `scope` would show the model, as
        apps/reorganize/generate.py generate_proposal reads them, and with none a run fails as nothing to organize.
        """
        view = model_view(scope.folders, scope.locks(team_locks))
        return {site.feed_id: site.folders for site in gather_sites(scope.holder_id, view, describe=False)}

    def plan_on(self, scope, team_locks=None, new_folders=None, **sections):
        """What a team apply's plan would do with a proposal of these sections made on `scope`, each existing folder
        named by its path: apps/reorganize/plan.py apply_plan on the scope's tree and locks, as an apply runs it.
        """
        keys = {tuple(path): key for key, path in FolderTree.from_list(scope.folders).folder_keys().items()}

        def key(path):
            """The key of the folder at `path`, a new folder's key as it is."""
            return path if isinstance(path, str) else keys[tuple(path)] if path else "root"

        folders = {folder_key: {"path": list(path)} for path, folder_key in keys.items()}
        for new_key, entry in (new_folders or {}).items():
            folders[new_key] = dict(entry, parent=key(entry["parent"]))
        proposal = {"folders": folders, "ops": [], "moves": [], "dead": [], "adds": [], "icons": []}
        for entry in sections.get("ops", []):
            entry = dict(entry, folder=key(entry["folder"]))
            if "parent" in entry:
                entry["parent"] = key(entry["parent"])
            proposal["ops"].append(entry)
        for entry in sections.get("moves", []):
            proposal["moves"].append(dict(entry, **{"from": key(entry["from"]), "to": key(entry["to"])}))
        proposal["dead"] = list(sections.get("dead", []))
        for entry in sections.get("adds", []):
            proposal["adds"].append(dict(entry, to=key(entry["to"])))
        return apply_plan(scope.folders, proposal, {}, scope.locks(team_locks))


class Test_TeamRunScope(TeamRunMixin, TestCase):
    def test_a_run_shows_and_changes_only_folders_everyone_gets_and_reads_as_one_and_their_other_sites(self):
        alpha, beta, gamma, delta, echo, fox, golf, hotel, fresh = (
            self.site(name)
            for name in ("alpha", "beta", "gamma", "delta", "echo", "fox", "golf", "hotel", "fresh")
        )
        metro = self.team_folder("Metro", feeds=[alpha, beta])
        notes = self.team_folder("Notes", parent=metro, feeds=[gamma])
        quiet = self.team_folder("Quiet", parent=metro, read_mode=TeamFolder.MODE_PERSONAL, feeds=[golf])
        # apps/reorganize/test_team_runs.py: beta is in Metro, which everyone gets, and in Private, which only marta
        # and the owner get.
        private = self.team_folder("Private", audience=[self.marta], feeds=[delta, beta])
        # apps/reorganize/test_team_runs.py: Inner is shared with everyone, inside a folder read with read receipts,
        # and hotel is in it and in City Hall.
        receipts = self.team_folder("Receipts", read_mode=TeamFolder.MODE_RECEIPTS, feeds=[echo])
        inner = self.team_folder("Inner", parent=receipts, feeds=[fox, hotel])
        self.add_sites(self.city_hall, hotel)

        scope = TeamRunScope(self.team)

        self.assertFalse(scope.nothing_to_organize)
        self.assertEqual(
            self.shown(scope),
            {
                self.harbor.pk: ["(top level)"],
                self.city.pk: ["City Hall"],
                alpha.pk: ["Metro"],
                gamma.pk: ["Metro / Notes"],
            },
        )
        self.assertEqual(
            scope.folder_ids,
            {
                (): self.root.pk,
                ("City Hall",): self.city_hall.pk,
                ("Metro",): metro.pk,
                ("Metro", "Notes"): notes.pk,
                ("Metro", "Quiet"): quiet.pk,
                ("Private",): private.pk,
                ("Receipts",): receipts.pk,
                ("Receipts", "Inner"): inner.pk,
            },
        )

        plan = self.plan_on(
            scope,
            new_folders={"n0": {"name": "Briefs", "parent": ["Private"]}},
            ops=[
                op("o1", "nest", ["Metro", "Notes"], parent=["Receipts"]),
                op("o2", "rename", ["City Hall"], name="private"),
                op("o3", "rename", ["Metro", "Quiet"], name="Calm"),
                op("o4", "create", "n0"),
            ],
            moves=[
                move("m1", alpha.pk, ["Metro"], ["Private"]),
                move("m2", beta.pk, ["Metro"], ["City Hall"]),
                move("m3", fox.pk, ["Receipts", "Inner"], ["Metro"]),
                move("m4", gamma.pk, ["Metro", "Notes"], ["Metro"]),
                move("m5", hotel.pk, ["City Hall"], ["Metro"]),
            ],
            dead=[
                dead_site("d1", echo.pk, "mute"),
                dead_site("d2", golf.pk, "unsubscribe"),
                dead_site("d3", beta.pk, "mute"),
            ],
            adds=[add("a1", fresh.pk, ["Private"])],
        )

        self.assertEqual(
            {entry["id"]: entry["reason"] for entry in plan.skipped},
            {
                "o1": LOCKED,
                # apps/reorganize/test_team_runs.py: Private keeps its title from a sibling, though the model never
                # sees it.
                "o2": NAME_TAKEN,
                "o3": LOCKED,
                "o4": LOCKED,
                "m1": LOCKED,
                "m2": LOCKED,
                "m3": LOCKED,
                "m5": LOCKED,
                "d1": LOCKED,
                "d2": LOCKED,
                "d3": LOCKED,
                "a1": LOCKED,
            },
        )
        self.assertEqual([(feed_id, to_path) for feed_id, _, to_path in plan.moved], [(gamma.pk, ["Metro"])])
        self.assertEqual((plan.mute_feed_ids, plan.unsubscribe_feed_ids), ([], []))

    def test_a_team_with_no_folder_or_none_covered_has_nothing_to_organize(self):
        # apps/reorganize/test_team_runs.py: City Hall's city and the top level's harbor are something to organize.
        self.assertEqual(set(self.shown(TeamRunScope(self.team))), {self.harbor.pk, self.city.pk})

        # apps/reorganize/test_team_runs.py: City Hall read with read receipts, harbor taken out of the team's top
        # level folder, and only marta and the owner get the folder it went to.
        changed = self.edit(self.owner, "read_mode", folder_id=self.city_hall.pk, read_mode="receipts")
        self.assertEqual(changed["code"], 1, changed)
        desk = self.team_folder("Desk", audience=[self.marta])
        self.assertEqual(
            self.edit(self.owner, "move_site", feed_id=self.harbor.pk, to_folder_id=desk.pk)["code"], 1
        )
        scope = TeamRunScope(self.team)
        self.assertFalse(scope.nothing_to_organize)
        self.assertEqual(self.shown(scope), {})

        # apps/reorganize/test_team_runs.py: the team's top level folder read personally leaves out every folder in it.
        self.assertEqual(self.edit(self.owner, "read_mode", read_mode="personal")["code"], 1)
        self.assertEqual(
            self.edit(self.owner, "read_mode", folder_id=self.city_hall.pk, read_mode="shared")["code"], 1
        )
        scope = TeamRunScope(self.team)
        self.assertTrue(scope.nothing_to_organize)
        self.assertEqual(scope.covered, [])
        self.assertEqual(self.shown(scope), {})

        TeamFolder.objects.filter(team=self.team).delete()
        Team.bump_folders_version(self.team.pk)
        scope = TeamRunScope(self.team)
        self.assertTrue(scope.nothing_to_organize)
        self.assertEqual(scope.folders, [])


class Test_TeamRunLocks(TeamRunMixin, TestCase):
    def lock(self, user, keep=(), skip=(), **data):
        return self.reorganize(
            user, "locks", keep=json.encode(list(keep)), skip=json.encode(list(skip)), **data
        )

    def test_the_owner_and_managers_keep_one_set_of_team_locks_on_covered_folders_and_nobody_else_saves_any(
        self,
    ):
        alpha, gamma = self.site("alpha"), self.site("gamma")
        metro = self.team_folder("Metro", feeds=[alpha])
        self.team_folder("Notes", parent=metro, feeds=[gamma])
        self.team_folder("Private", audience=[self.marta])
        outsider = self.reader("outsider", plan="pro")
        self.own_folders(self.marta, [{"Metro": []}])

        # apps/reorganize/test_team_runs.py: the team lets its members change its folders, and rosa still may not.
        self.assertTrue(Team.objects.get(pk=self.team.pk).members_may_edit_folders)
        for user in (self.rosa, outsider):
            refused = self.lock(user, skip=[["Metro"]], scope="team")
            self.assertEqual((refused["code"], refused.get("reason")), (-1, NOT_ALLOWED))
        saved = self.lock(
            self.marta, keep=[["Metro"]], skip=[["Metro", "Notes"], ["Private"], ["Nowhere"]], scope="team"
        )

        self.assertEqual(
            (saved["code"], saved["locks"]), (1, {"keep": [["Metro"]], "skip": [["Metro", "Notes"]]})
        )
        team_locks = MReorganizeTeamLocks.for_team(self.team.pk)
        self.assertEqual(team_locks, saved["locks"])
        # apps/reorganize/test_team_runs.py: nothing goes into the skipped Notes, and nothing leaves the kept Metro
        # unless a copy of it is accepted.
        plan = self.plan_on(
            TeamRunScope(self.team),
            team_locks,
            moves=[
                move("m1", self.harbor.pk, [], ["Metro", "Notes"]),
                move("m2", alpha.pk, ["Metro"], ["City Hall"]),
            ],
        )
        self.assertEqual({entry["id"]: entry["reason"] for entry in plan.skipped}, {"m1": LOCKED})
        self.assertEqual((plan.moved, plan.copied), ([], []))
        # apps/reorganize/test_team_runs.py: marta's own Metro has no lock of hers.
        self.assertEqual(self.status(self.marta)["locks"], {"keep": [], "skip": []})

        # apps/reorganize/test_team_runs.py: the owner's save replaces marta's, and marta's own locks reach no team's.
        self.assertEqual(
            self.lock(self.owner, skip=[["Metro"]], scope="team")["locks"], {"keep": [], "skip": [["Metro"]]}
        )
        self.assertEqual(self.lock(self.marta, keep=[["Metro"]])["locks"], {"keep": [["Metro"]], "skip": []})
        self.assertEqual(MReorganizeTeamLocks.for_team(self.team.pk), {"keep": [], "skip": [["Metro"]]})
        self.assertEqual(MReorganizeTeamLocks.objects(team_id=self.team.pk).count(), 1)


class Test_TeamRunRoom(TeamRunMixin, TestCase):
    def left_out_by_review(self, status):
        """{add id: SITE_LIMIT} for each suggested site of the proposal `status` shows that the review says won't fit,
        counted as section 5 of the design has the web count it from the limits and the proposal's room: the room
        left, one place more for each approved mute or unsubscribe of a site in frees, and one place taken by each
        approved add, in the proposal's order, of a site not in followed."""
        proposal, room = status["proposal"], status["proposal"]["room"]
        places = status["limits"]["sites_left"]
        places += sum(
            1
            for entry in proposal["proposal"]["dead"]
            if entry["suggest"] in ("mute", "unsubscribe") and entry["feed_id"] in room["frees"]
        )
        left_out = {}
        for entry in proposal["proposal"]["adds"]:
            if entry["feed_id"] in room["followed"]:
                continue
            if places > 0:
                places -= 1
            else:
                left_out[entry["id"]] = SITE_LIMIT
        return left_out

    def test_the_room_a_review_counts_from_a_proposal_is_the_room_its_apply_finds(self):
        nieman, gazette, shared_quiet, own_quiet, first, second = (
            self.site(name) for name in ("nieman", "gazette", "shared-quiet", "own-quiet", "first", "second")
        )
        self.own_folders(self.rosa, [{"Reading": [nieman.pk, shared_quiet.pk, own_quiet.pk]}])
        self.own_folders(self.marta, [{"Desk": [gazette.pk, shared_quiet.pk]}])
        proposal_id = self.proposal_on(
            self.rosa,
            dead=[dead_site("d1", shared_quiet.pk, "mute"), dead_site("d2", own_quiet.pk, "unsubscribe")],
            adds=[add("a1", gazette.pk, "e0"), add("a2", first.pk, "e0"), add("a3", second.pk, "e0")],
        )

        # apps/reorganize/test_team_runs.py: the team follows as many sites as it may.
        with patch.object(Profile, "PRO_FEED_LIMIT", self.team_sites_count()):
            status = self.status(self.rosa)
            response = self.reorganize(self.rosa, "apply", proposal_id=proposal_id)

        # apps/reorganize/test_team_runs.py: marta still follows shared-quiet, so muting rosa's frees no place, and
        # follows gazette, so adding it takes none.
        self.assertEqual(status["limits"]["sites_left"], 0)
        self.assertEqual(status["proposal"]["room"], {"frees": [own_quiet.pk], "followed": [gazette.pk]})
        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), self.left_out_by_review(status))
        self.assertEqual(self.skips(response), {"a3": SITE_LIMIT})


class Test_TeamRunCost(TeamRunMixin, TestCase):
    def test_an_account_on_no_team_runs_the_queries_it_ran_before_team_runs(self):
        """Measured on the commit before team runs (7ecbf20a91), for an account with Premium Archive and one with
        Premium Pro on no team, each with a proposal that moves a site, mutes one and suggests one. Pro's apply runs
        one fewer than the 31 it ran then: its limits now take the seat lookup its apply made already
        (apps/reorganize/team_scope.py team_seat)."""

        def counted(user, method, endpoint, **data):
            client = self.client_for(user)
            with CaptureQueriesContext(connection) as queries:
                response = getattr(client, method)("/reorganize/%s" % endpoint, data)
            self.assertEqual(response.status_code, 200)
            return len(queries.captured_queries)

        counts = {}
        for plan in ("archive", "pro"):
            user = self.reader("cost-%s" % plan, plan=plan)
            kept, quiet, fresh = (self.site("%s-%s" % (name, plan)) for name in ("kept", "quiet", "fresh"))
            self.own_folders(user, [{"Desk": [kept.pk, quiet.pk]}, {"Later": []}])
            proposal_id = self.proposal_on(
                user,
                moves=[move("m1", kept.pk, "e0", "e1")],
                dead=[dead_site("d1", quiet.pk, "mute")],
                adds=[add("a1", fresh.pk, "e1")],
            )
            counts[plan] = {
                "status": counted(user, "get", "status"),
                "apply": counted(user, "post", "apply", proposal_id=proposal_id),
                "undo": counted(user, "post", "undo", proposal_id=proposal_id),
                "propose": counted(user, "post", "propose", level="reorganize"),
            }

        archive = {"status": 6, "apply": 28, "undo": 20, "propose": 3}
        pro = {"status": 7, "apply": 31, "undo": 22, "propose": 4}
        self.assertEqual(counts, {"archive": archive, "pro": dict(pro, apply=30)})
