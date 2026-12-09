"""Reorganize with AI on an account with a team (apps/reorganize/teams.py): a reorganization changes only the person's
own folders and sites. A team's folders are never in the stored tree a reorganization reads and writes, the owner's
included, and the team sites a person files in folders of their own stay as they are.

Ways this can fail, listed before the code:
- the model is shown a team site the person files in a folder of their own, or a folder's size counts it;
- a proposal makes a top level folder titled as the team's, or moves, mutes or suggests a team site;
- an apply carries out such an entry, from a hand made proposal or from one made before a folder or site became the
  team's (Move to team);
- an apply gives an icon under the name of a team folder, which the web shows on the team folder too;
- an undo unmutes or unsubscribes from a site that has become the team's since, or files it in the person's own
  folders again;
- a teammate on Premium Pro through the team cannot reorganize, or still can once their seat ends;
- one teammate's runs use up another's, or a teammate's apply adds sites past the room the team shares;
- an account on no team is held back by any of this, as by a team site it follows as an ordinary site.

Each test drives the reorganize endpoints, with the model replaced at call_model() in apps/reorganize/generate.py and
queued runs run in this process, as apps/reorganize/test_views.py does."""

import re
from unittest.mock import patch

from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.reader.models import MFolderIcon, UserSubscription
from apps.reorganize import generate, usage
from apps.reorganize.apply import ARCHIVE_REQUIRED
from apps.reorganize.models import MReorganizeLocks, MReorganizeProposal
from apps.reorganize.plan import (
    FOLDER_CHANGED,
    LOCKED,
    NAME_TAKEN,
    SITE_LIMIT,
    FolderTree,
)
from apps.reorganize.tasks import GenerateReorganizeProposal
from apps.reorganize.test_apply import add, dead_site, icon_entry, move, op
from apps.reorganize.test_derive import assign, target
from apps.reorganize.test_generate import FakeModel, answer, design_in, digests_in
from apps.rss_feeds.models import DuplicateFeed
from apps.statistics.rllm_costs import RLLMCosts
from apps.team.models import TeamMember
from apps.team.test_folder_edits import ROOT
from apps.team.test_move_to_team import MoveToTeamMixin
from utils import json_functions as json

# apps/reorganize/test_teams.py: this module's own block of account, site and team ids.
FIRST_USER_ID = 938000
LAST_USER_ID = 939000
REORGANIZE_IDS = (("auth_user", FIRST_USER_ID), ("feeds", 993008000), ("team_team", FIRST_USER_ID))


class ReorganizeTeamMixin(MoveToTeamMixin):
    """apps/reorganize/test_teams.py: Harbor Dispatch as apps/team/test_folder_callers.py makes it, owned by owner,
    with marta the manager and rosa and tomas the members, City Hall (city) and harbor in the team's top level folder,
    and the owner's own Desk (weather). Each person reorganizes through the endpoints the Organize sites dialog
    calls."""

    first_ids = REORGANIZE_IDS

    def setUp(self):
        super().setUp()
        self.delete_reorganize_documents()
        self.addCleanup(self.delete_reorganize_documents)
        api_key = override_settings(ANTHROPIC_API_KEY="sk-ant-test-" + "k" * 24)
        api_key.enable()
        self.addCleanup(api_key.disable)
        self.model = FakeModel()
        self.patch(generate, "call_model", new=self.model)
        # apps/reorganize/test_teams.py: queued runs wait here until the test runs them in this process.
        self.queued = []
        self.patch(
            GenerateReorganizeProposal,
            "apply_async",
            side_effect=lambda kwargs=None, **options: self.queued.append(kwargs),
        )
        # apps/reorganize/test_teams.py: the per day cost counters live in the Redis the dev server shares.
        self.patch(RLLMCosts, "record")

    def delete_reorganize_documents(self):
        """The proposals, locks and cost records of this module's accounts, which MongoDB keeps between tests."""
        in_block = dict(user_id__gte=FIRST_USER_ID, user_id__lt=LAST_USER_ID)
        for document in (MReorganizeProposal, MReorganizeLocks):
            document.objects(**in_block).delete()
        MLLMCost.objects(feature="reorganize", **in_block).delete()

    def reorganize(self, user, endpoint, **data):
        response = self.client_for(user).post("/reorganize/%s" % endpoint, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def status(self, user):
        return json.decode(self.client_for(user).get("/reorganize/status").content)

    def run_queued(self):
        while self.queued:
            GenerateReorganizeProposal.apply(kwargs=self.queued.pop(0), throw=True)

    def propose_ready(self, user):
        started = self.reorganize(user, "propose", level="reorganize")
        self.assertEqual(started["code"], 1, started)
        self.run_queued()
        current = self.status(user)["proposal"]
        self.assertEqual((current["id"], current["status"]), (started["proposal"]["id"], "ready"))
        return current

    def proposal_on(self, user, ops=(), moves=(), dead=(), adds=(), icons=(), new_folders=None):
        """A ready proposal made on the person's stored tree as it is now, holding exactly these entries, as a
        proposal kept from before a change to the account would."""
        paths = FolderTree.from_list(self.own_folders_of(user)).folder_keys()
        folders = {key: {"path": path} for key, path in paths.items()}
        folders.update(new_folders or {})
        proposal = MReorganizeProposal.objects.create(
            user_id=user.pk,
            request_id="request-%s" % user.pk,
            status="ready",
            level="reorganize",
            locks=MReorganizeLocks.for_user(user.pk),
            proposal={
                "folders": folders,
                "ops": list(ops),
                "moves": list(moves),
                "dead": list(dead),
                "adds": list(adds),
                "icons": list(icons),
            },
            decisions={},
        )
        return str(proposal.id)

    def skips(self, response):
        return {item["id"]: item["reason"] for item in response["proposal"]["result"]["skipped"]}

    def icon_titles(self, user):
        return set(MFolderIcon.objects(user_id=user.pk).scalar("folder_title"))

    def team_sites_count(self):
        """How many sites everyone on the team follows between them, active, which the room the team shares counts
        (apps/team/sites.py TeamSites.room_for)."""
        member_ids = TeamMember.objects.filter(team=self.team, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", flat=True
        )
        return (
            UserSubscription.objects.filter(user_id__in=list(member_ids), active=True)
            .values("feed_id")
            .distinct()
            .count()
        )


class Test_ReorganizeTeamOwner(ReorganizeTeamMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.gazette, self.tribune, self.rain = (self.site(name) for name in ("gazette", "tribune", "rain"))

    def test_the_owners_proposal_never_shows_counts_or_changes_a_team_folder_or_site(self):
        self.own_folders(
            self.owner, [{"Desk": [self.weather.pk]}, {"Council": [self.gazette.pk, self.tribune.pk]}]
        )
        # apps/reorganize/test_teams.py: the owner files the team's city in Desk too.
        filed = self.reader_post(self.owner, "add_feeds", feed_ids=[self.city.pk], folder="Desk")
        self.assertEqual(filed["code"], 1)
        self.assertEqual(
            self.own_folders_of(self.owner),
            [{"Desk": [self.weather.pk, self.city.pk]}, {"Council": [self.gazette.pk, self.tribune.pk]}],
        )
        # apps/reorganize/test_teams.py: the model asks for a top level folder titled as the team's, and files
        # weather in it.
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Desk", continues=["e0"]),
                    target("t2", "Council", continues=["e1"]),
                    target("t3", ROOT),
                ]
            }
        )
        assignments = [assign(self.weather.pk, "t3"), assign(self.gazette.pk, "t1")]
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [entry for entry in assignments if entry["feed_id"] in feed_ids]}
        )
        folder_state = self.folder_state()

        proposal = self.propose_ready(self.owner)["proposal"]

        self.assertEqual(set(self.model.digests()), {self.weather.pk, self.gazette.pk, self.tribune.pk})
        design_content = next(call["content"] for call in self.model.calls if call["designs"])
        folder_sizes = {
            tuple(line["path"]): line["sites"] for line in digests_in(design_content) if "sites" in line
        }
        self.assertEqual(folder_sizes, {("Desk",): 1, ("Council",): 2})
        for call in self.model.calls:
            self.assertNotIn("City Hall", call["content"])
            self.assertNotIn(ROOT, call["content"])
        self.assertEqual(
            [(entry["feed_id"], entry["from"], entry["to"]) for entry in proposal["moves"]],
            [(self.gazette.pk, "e1", "e0")],
        )
        self.assertEqual([entry["type"] for entry in proposal["ops"]], [])
        self.assertEqual(
            [folder.get("path") for folder in proposal["folders"].values()], [["Desk"], ["Council"]]
        )
        self.assertEqual(self.folder_state(), folder_state)

    def test_an_apply_naming_the_teams_sites_or_title_skips_those_and_applies_the_rest(self):
        self.own_folders(
            self.owner,
            [{"Desk": [self.weather.pk, self.city.pk]}, {"City Hall": [self.gazette.pk, self.tribune.pk]}],
        )
        proposal_id = self.proposal_on(
            self.owner,
            moves=[move("m1", self.city.pk, "e0", "root"), move("m2", self.weather.pk, "e0", "e1")],
            dead=[dead_site("d1", self.city.pk, "mute")],
            ops=[op("o1", "create", "n0"), op("o2", "rename", "e0", name=ROOT)],
            new_folders={"n0": {"name": ROOT.lower(), "parent": "root"}},
            icons=[icon_entry("i1", "e1"), icon_entry("i2", "e0")],
        )
        folder_state = self.folder_state()

        response = self.reorganize(self.owner, "apply", proposal_id=proposal_id)

        self.assertEqual(response["code"], 1, response)
        self.assertEqual(
            self.skips(response), {"m1": LOCKED, "d1": LOCKED, "o1": NAME_TAKEN, "o2": NAME_TAKEN}
        )
        self.assertEqual(
            self.own_folders_of(self.owner),
            [{"Desk": [self.city.pk]}, {"City Hall": [self.gazette.pk, self.tribune.pk, self.weather.pk]}],
        )
        self.assertEqual(self.folder_state(), folder_state)
        # apps/reorganize/test_teams.py: an icon saved under City Hall would show on the team's City Hall too.
        self.assertEqual(self.icon_titles(self.owner), {"Desk"})

    def test_a_proposal_from_before_a_folder_moved_to_the_team_leaves_it_and_its_sites_alone(self):
        self.own_folders(
            self.owner,
            [{"Desk": [self.weather.pk, self.rain.pk]}, {"Council": [self.gazette.pk, self.rain.pk]}],
        )
        proposal_id = self.proposal_on(
            self.owner,
            ops=[op("o1", "rename", "e0", name="Forecast")],
            moves=[move("m1", self.rain.pk, "e1", "root")],
            dead=[dead_site("d1", self.rain.pk, "mute")],
            icons=[icon_entry("i1", "e0")],
        )
        moved = self.move(self.owner, folder_path=["Desk"])
        self.assertEqual(moved["code"], 1, moved)
        # apps/reorganize/test_teams.py: rain is the team's now, and still filed in the owner's Council.
        self.assertEqual(self.own_folders_of(self.owner), [{"Council": [self.gazette.pk, self.rain.pk]}])
        folder_state = self.folder_state()
        icons = self.icon_titles(self.owner)

        response = self.reorganize(self.owner, "apply", proposal_id=proposal_id)

        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), {"o1": FOLDER_CHANGED, "m1": LOCKED, "d1": LOCKED})
        self.assertEqual(self.own_folders_of(self.owner), [{"Council": [self.gazette.pk, self.rain.pk]}])
        self.assertEqual(self.folder_state(), folder_state)
        self.assertEqual(self.icon_titles(self.owner), icons)

    def test_undo_leaves_what_moved_to_the_team_since_as_the_team_has_it(self):
        tides = self.site("tides")
        self.own_folders(
            self.owner, [{"Desk": [self.weather.pk, self.rain.pk]}, {"Council": [self.gazette.pk]}]
        )
        proposal_id = self.proposal_on(
            self.owner, dead=[dead_site("d1", self.rain.pk, "mute")], adds=[add("a1", tides.pk, "e0")]
        )
        applied = self.reorganize(self.owner, "apply", proposal_id=proposal_id)
        self.assertEqual((applied["code"], self.skips(applied)), (1, {}))
        self.assertEqual(
            {
                feed_id: active
                for feed_id, active in self.subscribed(self.owner).items()
                if feed_id in (self.rain.pk, tides.pk)
            },
            {self.rain.pk: False, tides.pk: True},
        )
        # apps/reorganize/test_teams.py: since the apply, the owner gave Desk, with the site it muted and the site it
        # added, to the team.
        moved = self.move(self.owner, folder_path=["Desk"])
        self.assertEqual(moved["code"], 1, moved)
        folder_state = self.folder_state()

        undone = self.reorganize(self.owner, "undo", proposal_id=proposal_id)

        self.assertEqual(undone["code"], 1, undone)
        self.assertEqual(self.folder_state(), folder_state)
        self.assertEqual(self.subscribed(self.owner)[self.rain.pk], False)
        self.assertEqual(self.subscribed(self.owner)[tides.pk], True)
        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": []}, {"Council": [self.gazette.pk]}])

    def test_a_dead_site_merged_into_a_team_site_since_leaves_that_subscription_and_frees_no_room(self):
        retired, fresh = self.site("retired"), self.site("fresh")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, retired.pk]}])
        proposal_id = self.proposal_on(
            self.owner, dead=[dead_site("d1", retired.pk, "unsubscribe")], adds=[add("a1", fresh.pk, "e0")]
        )
        # apps/reorganize/test_teams.py: since the proposal, retired has merged into the team's city, so the owner's
        # Desk names the subscription to city by retired's id, as UserSubscriptionFolders.delete_feed finds it.
        UserSubscription.objects.filter(user=self.owner, feed=retired).delete()
        DuplicateFeed.objects.create(
            duplicate_address=retired.feed_address, duplicate_feed_id=str(retired.pk), feed=self.city
        )

        with patch.object(Profile, "PRO_FEED_LIMIT", self.team_sites_count()):
            response = self.reorganize(self.owner, "apply", proposal_id=proposal_id)

        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), {"a1": SITE_LIMIT})
        self.assertEqual(response["proposal"]["result"]["unsubscribed"], 0)
        self.assertEqual(self.subscribed(self.owner).get(self.city.pk), True)
        self.assertNotIn(fresh.pk, self.subscribed(self.owner))

    def test_a_team_apply_looks_up_each_site_it_unsubscribes_from_as_often_as_one_on_no_team(self):
        outsider = self.reader("outsider", plan="archive")

        def lookups(user):
            """How many queries the apply makes for the user's subscription to the one site it unsubscribes from."""
            dead, fresh = self.site("dead-%s" % user.pk), self.site("fresh-%s" % user.pk)
            self.own_folders(user, [{"Desk": [dead.pk]}])
            proposal_id = self.proposal_on(
                user, dead=[dead_site("d1", dead.pk, "unsubscribe")], adds=[add("a1", fresh.pk, "e0")]
            )
            with CaptureQueriesContext(connection) as queries:
                response = self.reorganize(user, "apply", proposal_id=proposal_id)
            self.assertEqual((response["code"], response["proposal"]["result"]["unsubscribed"]), (1, 1))
            lookup = re.compile(r'"reader_usersubscription"\."feed_id" = %s\b' % dead.pk)
            return sum(1 for query in queries.captured_queries if lookup.search(query["sql"]))

        on_no_team = lookups(outsider)

        self.assertGreater(on_no_team, 0)
        self.assertEqual(lookups(self.owner), on_no_team)


class Test_ReorganizeTeammates(ReorganizeTeamMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.nieman, self.gazette, self.tribune = (
            self.site(name) for name in ("nieman", "gazette", "tribune")
        )

    def test_a_teammate_reorganizes_with_pro_from_the_team_and_is_refused_once_their_seat_ends(self):
        self.own_folders(
            self.rosa, [{"Reading": [self.nieman.pk, self.gazette.pk]}, {"Later": [self.tribune.pk]}]
        )
        filed = self.reader_post(self.rosa, "add_feeds", feed_ids=[self.city.pk], folder="Reading")
        self.assertEqual(filed["code"], 1)
        # apps/reorganize/test_teams.py: rosa's feed list has the team's folders, and the tree a reorganization
        # reads and writes has none of them.
        self.assertIn(ROOT, self.root_titles(self.rosa))
        stored_paths = FolderTree.from_list(self.own_folders_of(self.rosa)).folder_keys().values()
        self.assertEqual(sorted(stored_paths), [["Later"], ["Reading"]])
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Reading", continues=["e0"]),
                    target("t2", "Later", continues=["e1"]),
                    target("t3", "Press"),
                ]
            }
        )
        assignments = [assign(self.nieman.pk, "t3"), assign(self.gazette.pk, "t2")]
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [entry for entry in assignments if entry["feed_id"] in feed_ids]}
        )

        proposal = self.propose_ready(self.rosa)
        applied = self.reorganize(self.rosa, "apply", proposal_id=proposal["id"])

        self.assertEqual(set(self.model.digests()), {self.nieman.pk, self.gazette.pk, self.tribune.pk})
        self.assertEqual(applied["code"], 1, applied)
        self.assertEqual(
            self.own_folders_of(self.rosa),
            [
                {"Reading": [self.city.pk]},
                {"Later": [self.tribune.pk, self.gazette.pk]},
                {"Press": [self.nieman.pk]},
            ],
        )

        second = self.propose_ready(self.rosa)
        removed = self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.rosa.pk)
        self.assertEqual(removed["code"], 1)
        refused = self.reorganize(self.rosa, "apply", proposal_id=second["id"])

        self.assertEqual((refused["code"], refused["reason"]), (-1, ARCHIVE_REQUIRED))
        self.assertFalse(refused["limits"]["can_apply"])

    def test_runs_are_counted_per_person(self):
        self.own_folders(self.marta, [{"Desk": [self.nieman.pk, self.gazette.pk]}])
        self.model.design = lambda: answer({"targets": [target("t1", "Desk", continues=["e0"])]})
        # apps/reorganize/test_teams.py: a revision of the team's proposal files harbor in the folder it renames.
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [assign(self.harbor.pk, "t1")]}
        )
        TeamMember.objects.filter(team=self.team, user=self.rosa).update(role=TeamMember.ROLE_MANAGER)

        def team_run(user, endpoint="propose", **data):
            started = self.reorganize(user, endpoint, scope="team", level="reorganize", **data)
            self.run_queued()
            return started

        with patch.object(usage, "DAILY_RUNS", 1), patch.object(usage, "DAILY_REVISIONS", 1):
            self.propose_ready(self.owner)
            refused = self.reorganize(self.owner, "propose", level="reorganize")
            self.propose_ready(self.marta)
            # apps/reorganize/test_teams.py: a team's first proposal counts in its asker's own pool, whoever else
            # used theirs.
            refused_team_runs = [team_run(user) for user in (self.owner, self.marta)]
            rosas = team_run(self.rosa)
            rosas_own = self.reorganize(self.rosa, "propose", level="reorganize")
            # apps/reorganize/test_teams.py: and a revision of it in its reviser's, whoever started it.
            owners_revision = team_run(
                self.owner, "revise", proposal_id=rosas["proposal"]["id"], request="Harbor."
            )
            owners_second = team_run(
                self.owner, "revise", proposal_id=owners_revision["proposal"]["id"], request="Harbor."
            )
            martas_revision = team_run(
                self.marta, "revise", proposal_id=owners_revision["proposal"]["id"], request="Harbor."
            )

        self.assertEqual((refused["code"], refused["reason"]), (-1, usage.DAILY_CAP))
        self.assertEqual(
            [(answer["code"], answer.get("reason")) for answer in refused_team_runs + [rosas_own]],
            [(-1, usage.DAILY_CAP)] * 3,
        )
        self.assertEqual((owners_second["code"], owners_second.get("reason")), (-1, usage.DAILY_REVISION_CAP))
        # apps/reorganize/test_teams.py: rosa's proposal was replaced by the owner's revision, which marta could then
        # revise.
        made = [
            MReorganizeProposal.objects.get(id=answer["proposal"]["id"])
            for answer in (rosas, owners_revision)
        ]
        self.assertEqual(
            [(proposal.user_id, proposal.revises) for proposal in made],
            [(self.rosa.pk, None), (self.owner.pk, made[0].id)],
        )
        self.assertEqual((made[0].status, martas_revision["code"]), ("replaced", 1))

    def test_at_the_shared_limit_a_teammate_is_shown_no_room_and_apply_adds_a_site_a_teammate_follows(self):
        self.own_folders(self.rosa, [{"Reading": [self.nieman.pk]}])
        self.own_folders(self.marta, [{"Desk": [self.gazette.pk]}])
        fresh = self.site("fresh")
        proposal_id = self.proposal_on(
            self.rosa, adds=[add("a1", self.gazette.pk, "e0"), add("a2", fresh.pk, "e0")]
        )

        # apps/reorganize/test_teams.py: no room for a site the team does not follow yet.
        with patch.object(Profile, "PRO_FEED_LIMIT", self.team_sites_count()):
            shown = [self.status(user)["limits"] for user in (self.owner, self.marta, self.rosa)]
            response = self.reorganize(self.rosa, "apply", proposal_id=proposal_id)

        # apps/reorganize/test_teams.py: everyone on the team, whatever their role, is shown the room the team shares
        # and the team's name, and the apply's result names what it left out.
        self.assertEqual(
            [(limits["sites_left"], limits["team_name"]) for limits in shown], [(0, "Harbor Dispatch")] * 3
        )
        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), {"a2": SITE_LIMIT})
        self.assertEqual(self.own_folders_of(self.rosa), [{"Reading": [self.nieman.pk, self.gazette.pk]}])

    def test_a_teammates_apply_adds_suggested_sites_only_while_the_team_has_room(self):
        self.own_folders(self.rosa, [{"Reading": [self.nieman.pk]}])
        first, second = self.site("first"), self.site("second")
        proposal_id = self.proposal_on(
            self.rosa, adds=[add("a1", first.pk, "e0"), add("a2", second.pk, "e0")]
        )

        # apps/reorganize/test_teams.py: room for one site more than the team follows now.
        with patch.object(Profile, "PRO_FEED_LIMIT", self.team_sites_count() + 1):
            response = self.reorganize(self.rosa, "apply", proposal_id=proposal_id)

        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), {"a2": SITE_LIMIT})
        self.assertEqual(self.own_folders_of(self.rosa), [{"Reading": [self.nieman.pk, first.pk]}])
        self.assertNotIn(second.pk, self.subscribed(self.rosa))


class Test_ReorganizeWithoutATeam(ReorganizeTeamMixin, TestCase):
    def test_an_account_on_no_team_reorganizes_a_folder_titled_as_the_team_and_a_team_site_it_follows(self):
        outsider = self.reader("outsider", plan="archive")
        gazette = self.site("gazette")
        # apps/reorganize/test_teams.py: city is one of the team's sites, which outsider follows as anyone may.
        self.own_folders(outsider, [{ROOT: [gazette.pk]}, {"City Hall": [self.city.pk]}])
        proposal_id = self.proposal_on(
            outsider,
            moves=[move("m1", self.city.pk, "e1", "e0")],
            dead=[dead_site("d1", gazette.pk, "mute")],
            ops=[op("o1", "rename", "e1", name="Hall")],
            icons=[icon_entry("i1", "e0")],
        )

        response = self.reorganize(outsider, "apply", proposal_id=proposal_id)

        self.assertEqual(response["code"], 1, response)
        self.assertEqual(self.skips(response), {})
        self.assertEqual(self.own_folders_of(outsider), [{ROOT: [gazette.pk, self.city.pk]}, {"Hall": []}])
        self.assertEqual(self.subscribed(outsider), {gazette.pk: False, self.city.pk: True})
        self.assertEqual(self.icon_titles(outsider), {ROOT})

        undone = self.reorganize(outsider, "undo", proposal_id=proposal_id)

        self.assertEqual(undone["code"], 1, undone)
        self.assertEqual(self.own_folders_of(outsider), [{ROOT: [gazette.pk]}, {"City Hall": [self.city.pk]}])
        self.assertEqual(self.subscribed(outsider), {gazette.pk: True, self.city.pk: True})
        self.assertEqual(self.icon_titles(outsider), set())


class Test_ReorganizeTeamFolderOnOwnSetup(ReorganizeTeamMixin, TestCase):
    def test_a_member_and_a_manager_see_the_team_folder_beside_their_own_and_an_account_on_no_team_does_not(
        self,
    ):
        """The team's top level folder shows on a teammate's own Set up as one band (setup_team_folder in
        apps/reorganize/teams.py) with the team sites they see in it, city and harbor, which no row of their own
        folders, nor the sites sent, nor the total counts, and an apply's and an undo's setup keep it."""
        reading = self.site("own-reading")
        band = {"name": ROOT, "sites": 2}
        for person in (self.marta, self.rosa):
            self.own_folders(person, [{"Reading": [reading.pk]}])
            setup = self.status(person)["setup"]
            self.assertEqual(setup["team_folder"], band, person.username)
            self.assertEqual([row["path"] for row in setup["folders"]], [["Reading"]])
            self.assertEqual((setup["sites_sent"], setup["total_sites"]), (1, 1))

        proposal_id = self.proposal_on(self.rosa, ops=[op("o1", "rename", "e0", name="Later")])
        applied = self.reorganize(self.rosa, "apply", proposal_id=proposal_id)
        undone = self.reorganize(self.rosa, "undo", proposal_id=proposal_id)
        self.assertEqual((applied["code"], undone["code"]), (1, 1), (applied, undone))
        self.assertEqual([applied["setup"]["team_folder"], undone["setup"]["team_folder"]], [band, band])

        for plan in ("archive", "pro"):
            loner = self.reader("own-setup-%s" % plan, plan=plan)
            self.own_folders(loner, [{"Reading": [reading.pk]}])
            self.assertNotIn("team_folder", self.status(loner)["setup"], plan)
