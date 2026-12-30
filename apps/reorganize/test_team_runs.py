"""Reorganize with AI for a team: what a team run covers (apps/reorganize/team_scope.py), the team's locks
(POST /reorganize/locks with scope=team) and the room the team shares (apps/reorganize/usage.py sites_left), which no
answer counts site by site.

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
- an answer that carries a proposal says which sites a teammate follows in folders of their own, a suggested site or
  one of the reader's dead sites among them, by naming, counting or leaving them out;
- the room a reader on a team is shown is not the room the apply starts from, or the apply lets a suggested site a
  teammate follows take room or a muted one a teammate still follows free some;
- someone on an active team, whatever their role, is not shown its name (apps/reorganize/test_teams.py), or an
  account on no team is shown one, or pays a query more for any of it on the paths a personal run takes.

Team folders are made and changed through the team's own functions and endpoints (apps/team/test_folders.py), the
reorganize endpoints are called as the Organize sites dialog calls them, and what a run would do is read from the
engine a run feeds the scope to (apps/reorganize/derive.py model_view, apps/reorganize/sites.py gather_sites,
apps/reorganize/plan.py apply_plan)."""

import re
import unittest
from unittest.mock import patch

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.reorganize import intents, review
from apps.reorganize.decisions import merge_decisions
from apps.reorganize.derive import model_view
from apps.reorganize.models import (
    WORKING,
    MReorganizeLocks,
    MReorganizeProposal,
    MReorganizeTeamLocks,
)
from apps.reorganize.plan import LOCKED, NAME_TAKEN, SITE_LIMIT, FolderTree, apply_plan
from apps.reorganize.sites import gather_sites
from apps.reorganize.team_scope import NOT_ALLOWED, read_team
from apps.reorganize.test_apply import add, dead_site, move, op
from apps.reorganize.test_teams import ReorganizeTeamMixin
from apps.team.models import Team, TeamFolder
from utils import json_functions as json

# apps/reorganize/test_team_runs.py: this module's own block of account, site and team ids.
FIRST_USER_ID = 939000
LAST_USER_ID = 940000
TEAM_RUN_IDS = (("auth_user", FIRST_USER_ID), ("feeds", 993009000), ("team_team", FIRST_USER_ID))
OBJECT_ID = re.compile(r"^[0-9a-f]{24}$")


def alike(value, key=None):
    """`value`, a decoded answer, with every proposal id, request id and date in it made alike, since each run of a
    test's steps makes proposals of its own."""
    if isinstance(value, dict):
        return {item_key: alike(item, item_key) for item_key, item in value.items()}
    if isinstance(value, list):
        return [alike(item) for item in value]
    if isinstance(value, str) and OBJECT_ID.match(value):
        return "<id>"
    if (
        value is not None
        and key is not None
        and (key.endswith("_date") or key in ("undo_until", "request_id"))
    ):
        return "<made>"
    return value


def places_naming(value, feed_ids, path=()):
    """The paths in `value`, a decoded answer, at which one of `feed_ids` is a value or a key."""
    if isinstance(value, dict):
        places = []
        for key, item in value.items():
            if str(key) in {str(feed_id) for feed_id in feed_ids}:
                places.append(path + (key,))
            places += places_naming(item, feed_ids, path + (key,))
        return places
    if isinstance(value, list):
        return [
            place
            for index, item in enumerate(value)
            for place in places_naming(item, feed_ids, path + (index,))
        ]
    if isinstance(value, int) and not isinstance(value, bool) and value in feed_ids:
        return [path]
    return []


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

        scope = read_team(self.team.pk, None).scope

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
        self.assertEqual(set(self.shown(read_team(self.team.pk, None).scope)), {self.harbor.pk, self.city.pk})

        # apps/reorganize/test_team_runs.py: City Hall read with read receipts, harbor taken out of the team's top
        # level folder, and only marta and the owner get the folder it went to.
        changed = self.edit(self.owner, "read_mode", folder_id=self.city_hall.pk, read_mode="receipts")
        self.assertEqual(changed["code"], 1, changed)
        desk = self.team_folder("Desk", audience=[self.marta])
        self.assertEqual(
            self.edit(self.owner, "move_site", feed_id=self.harbor.pk, to_folder_id=desk.pk)["code"], 1
        )
        scope = read_team(self.team.pk, None).scope
        self.assertFalse(scope.nothing_to_organize)
        self.assertEqual(self.shown(scope), {})

        # apps/reorganize/test_team_runs.py: the team's top level folder read personally leaves out every folder in it.
        self.assertEqual(self.edit(self.owner, "read_mode", read_mode="personal")["code"], 1)
        self.assertEqual(
            self.edit(self.owner, "read_mode", folder_id=self.city_hall.pk, read_mode="shared")["code"], 1
        )
        scope = read_team(self.team.pk, None).scope
        self.assertTrue(scope.nothing_to_organize)
        self.assertEqual(scope.covered, [])
        self.assertEqual(self.shown(scope), {})

        TeamFolder.objects.filter(team=self.team).delete()
        Team.bump_folders_version(self.team.pk)
        scope = read_team(self.team.pk, None).scope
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

        # apps/reorganize/test_team_runs.py: flat-team principle — every active teammate shares the team locks,
        # while an outsider is refused.
        self.assertTrue(Team.objects.get(pk=self.team.pk).members_may_edit_folders)
        refused = self.lock(outsider, skip=[["Metro"]], scope="team")
        self.assertEqual((refused["code"], refused.get("reason")), (-1, NOT_ALLOWED))
        saved = self.lock(
            self.rosa, keep=[["Metro"]], skip=[["Metro", "Notes"], ["Private"], ["Nowhere"]], scope="team"
        )

        self.assertEqual(
            (saved["code"], saved["locks"]), (1, {"keep": [["Metro"]], "skip": [["Metro", "Notes"]]})
        )
        team_locks = MReorganizeTeamLocks.for_team(self.team.pk)
        self.assertEqual(team_locks, saved["locks"])
        # apps/reorganize/test_team_runs.py: nothing goes into the skipped Notes, and nothing leaves the kept Metro
        # unless a copy of it is accepted.
        plan = self.plan_on(
            read_team(self.team.pk, None).scope,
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


class Test_TeamRunAnswers(TeamRunMixin, TestCase):
    def answers(self, reader, folders, dead, adds):
        """{step: answer} for every answer to `reader` that carries a proposal summary, on proposals holding these
        entries made on these folders of the reader's own, in the order the Organize sites dialog asks: status on a
        ready proposal, its apply, status, its undo, status, a new run started, and a revision started of a second
        ready proposal. Each answer has its proposal ids and dates made alike (alike) and its sites_left taken out
        into {step: sites_left}, returned beside it. The folders are set first and the runs started are dropped
        after, so the steps can run again from the same place, an undo leaving unsubscribed what the apply
        unsubscribed from (apps/reorganize/apply.py)."""
        self.own_folders(reader, folders)
        proposal_id = self.proposal_on(reader, dead=dead, adds=adds)
        answers = {"ready": self.status(reader)}
        answers["apply"] = self.reorganize(reader, "apply", proposal_id=proposal_id)
        answers["applied"] = self.status(reader)
        answers["undo"] = self.reorganize(reader, "undo", proposal_id=proposal_id)
        answers["undone"] = self.status(reader)
        answers["propose"] = self.reorganize(reader, "propose", level="reorganize")
        MReorganizeProposal.objects(user_id=reader.pk, status=WORKING).delete()
        second_id = self.proposal_on(reader, dead=dead, adds=adds)
        answers["revise"] = self.reorganize(reader, "revise", proposal_id=second_id, request="Fewer folders.")
        self.queued.clear()
        self.delete_reorganize_documents()

        sites_left = {}
        for step, answer in answers.items():
            self.assertEqual(answer["code"], 1, (step, answer))
            if "limits" in answer:
                sites_left[step] = answer["limits"].pop("sites_left")
        return alike(answers), sites_left

    def test_an_answer_never_says_which_sites_a_teammate_follows_on_their_own(self):
        kept, gazette, own_quiet, private = (
            self.site(name) for name in ("kept", "gazette", "own-quiet", "marta-private-desk")
        )
        folders = [{"Reading": [kept.pk, own_quiet.pk]}]
        # apps/reorganize/test_team_runs.py: gazette is suggested to rosa and own-quiet is one of her dead sites.
        dead, adds = [dead_site("d1", own_quiet.pk, "unsubscribe")], [add("a1", gazette.pk, "e0")]

        alone, alone_sites_left = self.answers(self.rosa, folders, dead, adds)
        # apps/reorganize/test_team_runs.py: marta follows both in a folder of her own, which the team cannot see.
        self.own_folders(self.marta, [{"Inbox": [gazette.pk, own_quiet.pk]}])
        followed, followed_sites_left = self.answers(self.rosa, folders, dead, adds)

        # apps/reorganize/test_team_runs.py: the one number about the whole team counts gazette, new to the team.
        self.assertEqual(followed_sites_left["ready"], alone_sites_left["ready"] - 1)
        self.assertEqual(followed, alone)
        # apps/reorganize/test_team_runs.py: the proposal's own entries name both, as does the description of a
        # suggested site, an apply's result and the reader's own folders after an apply or undo; and the review of a
        # ready proposal (apps/reorganize/review.py), whose sites are the proposal's own entries that the reader follows
        # or that the proposal describes (Review._collect_items) and the sites in the reader's own folders, titled from
        # the reader's own subscriptions or that description (Review.title); nothing else does.
        own_entries = (
            ("proposal", "proposal"),
            ("proposal", "suggested_feeds"),
            ("proposal", "result"),
            ("proposal", "review"),
            ("folders",),
        )
        self.assertEqual(
            [
                (step,) + place
                for step, answer in followed.items()
                for place in places_naming(answer, {gazette.pk, own_quiet.pk})
                if not any(place[: len(entries)] == entries for entries in own_entries)
            ],
            [],
        )

        # apps/reorganize/test_team_runs.py: a site marta alone follows, in her own folder, changes no answer but the
        # team's room and is named in none, by id or by title.
        self.own_folders(self.marta, [{"Inbox": [gazette.pk, own_quiet.pk, private.pk]}])
        with_private, with_private_sites_left = self.answers(self.rosa, folders, dead, adds)
        self.assertEqual(with_private_sites_left["ready"], followed_sites_left["ready"] - 1)
        self.assertEqual(with_private, followed)
        self.assertEqual(
            [
                (step,) + place
                for step, answer in with_private.items()
                for place in places_naming(answer, {private.pk})
            ],
            [],
        )
        self.assertNotIn(private.feed_title, json.encode(with_private))


class Test_TeamRunRoom(TeamRunMixin, TestCase):
    def test_a_reader_on_a_team_is_shown_the_room_the_apply_starts_from_and_the_apply_counts_teammates_sites(
        self,
    ):
        nieman, gazette, shared_quiet, own_quiet, first, second, third = (
            self.site(name)
            for name in ("nieman", "gazette", "shared-quiet", "own-quiet", "first", "second", "third")
        )
        self.own_folders(self.rosa, [{"Reading": [nieman.pk, shared_quiet.pk, own_quiet.pk]}, {"Later": []}])
        self.own_folders(self.marta, [{"Desk": [gazette.pk, shared_quiet.pk]}])
        # apps/reorganize/test_team_runs.py: third goes to Later, since a folder is offered three suggested sites at
        # the level a proposal starts at (apps/reorganize/models.py SITES_PER_FOLDER).
        proposal_id = self.proposal_on(
            self.rosa,
            dead=[dead_site("d1", shared_quiet.pk, "mute"), dead_site("d2", own_quiet.pk, "unsubscribe")],
            adds=[
                add("a1", gazette.pk, "e0"),
                add("a2", first.pk, "e0"),
                add("a3", second.pk, "e0"),
                add("a4", third.pk, "e1"),
            ],
        )

        # apps/reorganize/test_team_runs.py: room for one site more than the team follows now.
        with patch.object(Profile, "PRO_FEED_LIMIT", self.team_sites_count() + 1):
            shown = self.status(self.rosa)["limits"]["sites_left"]
            response = self.reorganize(self.rosa, "apply", proposal_id=proposal_id)

        # apps/reorganize/test_team_runs.py: that one place, and one more freed by leaving own-quiet, which only rosa
        # followed. Muting shared-quiet, which marta still follows, frees none, and gazette, which marta follows, takes
        # none, so first and second fit and third is left out.
        self.assertEqual(shown, 1)
        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), {"a4": SITE_LIMIT})


class Test_TeamRunReviewRoom(unittest.TestCase):
    def suggest(self, limits):
        """The review's Suggested sites module (apps/reorganize/review.py _suggest_json) for a reader with these limits,
        on a proposal that mutes 1 and 3 and unsubscribes from 2, of the reader's own sites, which follow on, and
        mutes 4, which the reader muted already. 3 is kept by the reader's tap, as a client sends it."""
        tree = [{"Reading": [1, 2, 3, 4]}]
        proposal = {
            "folders": {"e0": {"path": ["Reading"]}},
            "ops": [],
            "moves": [],
            "dead": [
                dead_site("d1", 1, "mute"),
                dead_site("d2", 2, "unsubscribe"),
                dead_site("d3", 3, "mute"),
                dead_site("d4", 4, "mute"),
            ],
            "adds": [],
        }
        sites = {feed_id: {"title": "Site %s" % feed_id, "active": feed_id != 4} for feed_id in (1, 2, 3, 4)}
        no_locks = review.read_locks({"keep": [], "skip": []})

        def make_review(decisions, level, hand_kept):
            return review.Review(proposal, decisions, level, hand_kept, tree, no_locks, sites, {}, limits)

        state = intents.State(make_review, proposal, merge_decisions({}, {}, proposal), "some", [])
        intents.apply_intents(state, intents.parse_actions([{"do": "dead", "id": "d3", "value": "keep"}]))
        return state.review.to_json()["suggest"]

    def test_the_room_counts_a_still_active_site_muted_or_left_and_on_a_team_is_sent_as_what_the_apply_frees(
        self,
    ):
        """The web adds `frees` to the limits' sites_left on a team (team_room in
        media/js/newsblur/reader/reader_organizer_ai.js), so the review of a team's proposal stays the same whatever
        teammates follow on their own."""
        on_no_team = self.suggest({"can_apply": True, "sites_left": 0, "team_name": None})
        team = [
            self.suggest({"can_apply": True, "sites_left": sites_left, "team_name": "Harbor Dispatch"})
            for sites_left in (0, 5)
        ]

        # apps/reorganize/test_team_runs.py: 1 and 2 free a place each; 3, kept, and 4, muted already, free none.
        self.assertEqual((on_no_team["room"], "frees" in on_no_team), (2, False))
        self.assertEqual((team[0]["room"], team[0]["frees"]), (None, 2))
        self.assertEqual(team[0], team[1])


class Test_TeamRunCost(TeamRunMixin, TestCase):
    def test_an_account_on_no_team_runs_the_queries_it_ran_before_team_runs(self):
        """Measured on the commit before team runs (7ecbf20a91), for an account with Premium Archive and one with
        Premium Pro on no team, each with a proposal that moves a site, mutes one and suggests one. Pro's apply runs
        one fewer than the 31 it ran then: its limits now take the seat lookup its apply made already
        (apps/reorganize/team_scope.py team_seat). The limits they are shown name no team."""
        team_names = {}

        def counted(user, method, endpoint, **data):
            client = self.client_for(user)
            with CaptureQueriesContext(connection) as queries:
                response = getattr(client, method)("/reorganize/%s" % endpoint, data)
            self.assertEqual(response.status_code, 200)
            answer = json.decode(response.content)
            if "limits" in answer:
                team_names[(user.username, endpoint)] = answer["limits"]["team_name"]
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
        # apps/reorganize/test_team_runs.py: main's review worked out on the server (593f016c14, merged in 0383c8c408)
        # reads more on each path, for both plans and none of it team code. The status records the organize prompt as
        # seen (rollout.record_prompt_seen: the preferences read and saved) and reads the stored folders and the
        # subscriptions (views.py ReviewInputs) for its setup and the proposal's review; the apply and the undo read
        # those two for their setup and applied screen (review.setup, review.applied); and a start reads them for the
        # site count of its progress steps (review.progress_steps). main's private feed credentials (2c06be1026,
        # FeedCredential ON DELETE CASCADE on UserSubscription) adds 1 cascade delete query in undo for both plans.
        main_reads = {"status": 4, "apply": 2, "undo": 3, "propose": 2}
        self.assertEqual(
            counts,
            {
                plan: {endpoint: count + main_reads[endpoint] for endpoint, count in measured.items()}
                for plan, measured in (("archive", archive), ("pro", dict(pro, apply=30)))
            },
        )
        self.assertEqual(
            team_names,
            {
                (username, endpoint): None
                for username in ("cost-archive", "cost-pro")
                for endpoint in ("status", "apply", "propose")
            },
        )
