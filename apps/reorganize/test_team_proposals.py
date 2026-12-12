"""Reorganize with AI for a team: the team's one proposal, which its owner and managers share
(apps/reorganize/team_proposals.py), through the endpoints the Organize sites dialog calls, with scope=team where a
request names no proposal.

Ways this can fail, listed before the code, numbered as the team reorganization design numbers them:
- 5: a team's proposal is shown, found or set aside as someone's own, or someone's own as the team's, or a team
  proposal applied since makes a person's own undo refused as superseded;
- 6: a team run shows the model a folder that is not covered, or a site also in one, or its proposal changes either;
- 7: a new or renamed folder takes the title of a sibling the model was not shown, or a name no team folder can have;
- 9: a site suggested for a team folder is a newsletter, briefing or private branch, or a site already in any team
  folder;
- 11: a member, someone on no team or a manager of another team reads, decides on, revises, applies or undoes the
  team's proposal, or a manager is shown another team's;
- 12: two runs work at once for one team, two managers starting at the same moment included, one person has a team
  run and a run of their own working at once, or a stalled team run keeps blocking the team;
- 13: a new team run sets aside a ready proposal the request did not name, or one already being applied;
- 14: two managers' choices on different items, saved at the same moment, lose one of them;
- 16: a revision asked for by a manager who did not start the proposal is not found or refused, its failure is not
  shown on the proposal, or it drops a choice another manager saved while it worked, or who saved it;
- 17: an owner or manager misses a run's events or a change another made, a stale run failed by a read of its
  starter's own limits among them, hears of one twice, whoever acted is told of their own change, or a member hears
  any of it;
- 18: a ready team proposal is decided on or applied more than 7 days after it was made or last revised, or one that
  expired, a revision as much as a first proposal, is not what the team's status shows until a new run starts;
- 19: a team run is counted against anyone but whoever asked for it, spends credits, or is costed without them or
  the team;
- 20: a manager made a member or removed keeps reading or deciding on the proposal, or it or their choices disappear
  for the others, or a run whose asker was made a member, removed or deleted before its task began starts its model
  calls or counts;
- a run whose team lapsed, is being handed over or has nothing left to organize by the time its task begins starts
  its model calls or counts;
- anyone's own folders, subscriptions or folder icons, the asker's included, change what the model is sent, what is
  suggested or what a team proposal holds, or a team site is named, muted or found dead other than as the account
  holding the team's sites has it, or a folder shows an icon other than its TeamFolder row's;
- a team proposal is applied or undone by a person's own apply and undo;
- a team's run is run by a task of the release before teams, whatever the order a deploy restarts the web and task
  servers in, or the task runs a run whose document is not the kind it was queued as;
- a team's scope pairs its folders, audiences and read modes at one moment with its sites or the asker's seat at
  another, or the team's row lock is held through a model call or a publish;
- a revision shows the model the name of a folder left out of the team's runs since its proposal was made, the name
  the proposal gave that folder, a folder the proposal made inside it, or a site now only in it;
- a team folder titled Newsletters is kept where it is, gets no suggested sites, or the team's prompts speak of a
  Newsletters folder or of email;
- a team with no folder, or none covered, uses up a run;
- the team status's tree is not the team's folders as the web builds a tree, or an answer names a teammate's own
  sites.

Each test drives the endpoints, with queued runs run in this process and the model replaced, as
apps/reorganize/test_teams.py does, every event published on Redis recorded (apps/team/test_sites.py), and the
Discover index's searches answered in this process (TeamGenerationMixin)."""

import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.monitor.models import MLLMCost
from apps.reader.models import MFolderIcon, UserSubscription
from apps.reorganize import generate, tasks, team_scope, usage
from apps.reorganize.apply import NOT_FOUND
from apps.reorganize.generate import NOTHING_TO_ORGANIZE
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    FAILED,
    READY,
    REPLACED,
    WORKING,
    MReorganizeProposal,
)
from apps.reorganize.plan import FolderTree
from apps.reorganize.tasks import GenerateReorganizeProposal
from apps.reorganize.team_proposals import (
    DECISIONS_CHANGED,
    PROPOSAL_EXPIRED,
    PROPOSAL_WAITING,
)
from apps.reorganize.team_scope import (
    LEFT_OUT_AUDIENCE,
    LEFT_OUT_READ_MODE,
    NOT_ALLOWED,
    TEAM_INACTIVE,
    TEAM_MOVING,
    TeamRunScope,
    read_team,
)
from apps.reorganize.test_apply import op
from apps.reorganize.test_derive import assign, target
from apps.reorganize.test_generate import (
    answer,
    design_in,
    digests_in,
    icon_answer,
    sites_in,
)
from apps.reorganize.test_team_runs import TeamRunMixin, alike, places_naming
from apps.rss_feeds.models import Feed
from apps.search.models import SearchFeed
from apps.team.models import Team, TeamFolder, TeamMember
from apps.team.reorganize import UNDO_NOT_FOUND
from utils import json_functions as json

# apps/reorganize/test_team_proposals.py: the upper half of apps/reorganize/test_team_runs.py's block of ids, whose
# documents TeamRunMixin deletes.
PROPOSAL_IDS = (("auth_user", 939500), ("feeds", 993009500), ("team_team", 939500))
SECONDS = datetime.timedelta(seconds=1)
# apps/reorganize/test_team_proposals.py: how long a ready team proposal waits after it was made or last revised, as
# the team reorganization design settles it.
SEVEN_DAYS = datetime.timedelta(days=7)


class TeamProposalMixin(TeamRunMixin):
    """apps/reorganize/test_team_proposals.py: Harbor Dispatch with owner and marta its managers, rosa and tomas its
    members."""

    first_ids = PROPOSAL_IDS

    def team_status(self, user):
        return json.decode(self.client_for(user).get("/reorganize/status", {"scope": "team"}).content)

    def team_propose(self, user, **data):
        return self.reorganize(user, "propose", scope="team", level="reorganize", **data)

    def choose(self, user, proposal, **ops):
        """Save choices on the proposal's renames, o1 and o2, as the review sends them."""
        return self.reorganize(
            user, "decisions", proposal_id=str(proposal.id), decisions=json.encode({"ops": ops})
        )

    def team_proposal_on(self, starter, status=READY, team=None, made=SECONDS * 0, finished=None, **fields):
        """A team proposal of two folder renames, o1 and o2, asked for by `starter` `made` ago and ready `finished`
        ago, as one kept from an earlier run would be."""
        now = usage.clock()
        return MReorganizeProposal.objects.create(
            user_id=starter.pk,
            team_id=(team or self.team).pk,
            started_by=fields.pop("started_by", starter.pk),
            request_id="team-request-%s" % starter.pk,
            status=status,
            level="reorganize",
            proposal={
                "folders": {},
                "ops": [op("o1", "rename", "root", name="Desk"), op("o2", "rename", "root", name="Wire")],
                "moves": [],
                "dead": [],
                "adds": [],
                "icons": [],
            },
            decisions={},
            created_date=now - made,
            updated_date=now - made,
            finished_date=now - (made if finished is None else finished),
            **fields,
        )

    def heard(self):
        """(channel, type, proposal_id, username of who acted) of each Reorganize event published since the last
        call, in order."""
        heard = []
        for call in self.published.call_args_list:
            channel, message = call.args
            if isinstance(message, str) and message.startswith("reorganize:"):
                event = json.decode(message[len("reorganize:") :])
                by = event.get("by") or {}
                heard.append((channel, event["type"], event["proposal_id"], by.get("username")))
        self.published.reset_mock()
        return heard

    def make_manager(self, user):
        TeamMember.objects.filter(team=self.team, user=user).update(role=TeamMember.ROLE_MANAGER)


class Test_TeamProposalBounds(TeamProposalMixin, TestCase):
    def test_a_team_run_makes_the_teams_proposal_and_no_persons_apply_or_undo_acts_on_a_team_proposal(self):
        # apps/reorganize/test_team_proposals.py: the model renames City Hall, the team's first folder.
        self.model.design = lambda: answer({"targets": [target("t1", "Civic", continues=["e0"])]})
        before = self.status(self.owner)["limits"]

        started = self.team_propose(self.owner)
        self.assertEqual(started["code"], 1, started)
        self.assertEqual(
            (started["proposal"]["status"], started["proposal"]["made_by"]["username"]), (WORKING, "owner")
        )
        self.run_queued()

        made = self.team_status(self.marta)["proposal"]
        self.assertEqual(
            (made["id"], made["status"], made["can_undo"], made["undo_until"]),
            (started["proposal"]["id"], READY, False, None),
        )
        [rename] = made["proposal"]["ops"]
        self.assertEqual((rename["type"], rename["name"]), ("rename", "Civic"))
        after = self.status(self.owner)["limits"]
        self.assertEqual((after["remaining"], after["running"]), (before["remaining"] - 1, False))
        decided = self.reorganize(
            self.marta,
            "decisions",
            proposal_id=made["id"],
            decisions=json.encode({"ops": {rename["id"]: False}}),
        )
        self.assertEqual((decided["code"], decided["decisions_version"]), (1, 1))
        waiting = self.team_propose(self.marta)
        self.assertEqual((waiting["reason"], waiting["proposal"]["id"]), (PROPOSAL_WAITING, made["id"]))

        own_folders, folder_state = self.own_folders_of(self.owner), self.folder_state()
        # apps/reorganize/test_team_proposals.py: an apply sent as a person's own dialog sends it, without the
        # decisions_version marta's choice raised, goes to the team's apply, which refuses it before anything changes
        # (apps/reorganize/test_team_apply.py applies team proposals).
        refused_apply = self.reorganize(self.owner, "apply", proposal_id=made["id"])["reason"]
        ready = MReorganizeProposal.objects.get(id=made["id"])
        self.assertEqual(ready.status, READY)
        # apps/reorganize/test_team_proposals.py: the proposal expires seven days after the run made it.
        with patch.object(usage, "clock", return_value=ready.finished_date + SEVEN_DAYS + SECONDS):
            expired = self.team_status(self.owner)["proposal"]
        self.assertEqual(
            (expired["id"], expired["status"], expired["error"]), (made["id"], FAILED, PROPOSAL_EXPIRED)
        )
        # apps/reorganize/test_team_proposals.py: an applied team proposal the owner started, whose renames the owner's
        # own undo could carry out on the owner's own folders. The dialog's undo hands it to the team's undo of its
        # record, and the team keeps none for it (apps/reorganize/test_team_undo.py undoes team proposals).
        applied = self.team_proposal_on(
            self.owner, status=APPLIED, applied_date=usage.clock(), undo={"folders": json.encode([])}
        )

        refused_undo = self.reorganize(self.owner, "undo", proposal_id=str(applied.id))["reason"]

        self.assertEqual((refused_apply, refused_undo), (DECISIONS_CHANGED, UNDO_NOT_FOUND))
        applied.reload()
        self.assertEqual(applied.status, APPLIED)
        self.assertEqual(self.own_folders_of(self.owner), own_folders)
        self.assertEqual(self.folder_state(), folder_state)

    def test_a_team_with_nothing_to_organize_starts_no_run_and_uses_none(self):
        ready = self.team_proposal_on(self.owner)
        # apps/reorganize/test_team_proposals.py: the team's top level folder read personally leaves out every folder
        # in it (apps/reorganize/team_scope.py).
        self.assertEqual(self.edit(self.owner, "read_mode", read_mode="personal")["code"], 1)
        before = self.status(self.marta)["limits"]["remaining"]

        refused = (
            self.team_propose(self.marta, set_aside=str(ready.id))["reason"],
            self.reorganize(self.marta, "revise", proposal_id=str(ready.id), request="Fewer folders.")[
                "reason"
            ],
        )

        self.assertEqual(refused, (NOTHING_TO_ORGANIZE, NOTHING_TO_ORGANIZE))
        self.assertEqual(list(MReorganizeProposal.objects(team_id=self.team.pk).scalar("id")), [ready.id])
        ready.reload()
        self.assertEqual(ready.status, READY)
        self.assertEqual(self.status(self.marta)["limits"]["remaining"], before)
        self.assertEqual(self.queued, [])

    def test_the_team_status_shows_the_teams_folders_as_the_web_builds_a_tree_and_no_teammates_own_sites(
        self,
    ):
        tips, wire, own = (self.site(name) for name in ("tips", "wire", "marta-own"))
        self.team_folder("Tips", audience=[self.marta], feeds=[tips])
        self.team_folder("Wire", read_mode=TeamFolder.MODE_RECEIPTS, feeds=[wire])
        self.own_folders(self.marta, [{"Mine": [own.pk]}])
        locked = self.reorganize(self.owner, "locks", scope="team", keep=json.encode([["City Hall"]]))
        self.assertEqual(locked["code"], 1, locked)
        proposal = self.team_proposal_on(self.owner)
        decided = self.choose(self.marta, proposal, o1=False)

        status = self.team_status(self.marta)

        self.assertEqual(
            status["tree"],
            [
                {"path": [], "feed_ids": [self.harbor.pk], "left_out": None},
                {"path": ["City Hall"], "feed_ids": [self.city.pk], "left_out": None},
                {"path": ["Tips"], "feed_ids": [tips.pk], "left_out": LEFT_OUT_AUDIENCE},
                {"path": ["Wire"], "feed_ids": [wire.pk], "left_out": LEFT_OUT_READ_MODE},
            ],
        )
        self.assertEqual(status["pinned_feed_ids"], sorted([tips.pk, wire.pk]))
        self.assertEqual(status["locks"], {"keep": [["City Hall"]], "skip": []})
        self.assertEqual(
            (
                status["proposal"]["id"],
                status["proposal"]["decided_by"]["username"],
                status["superseded_undo"],
            ),
            (str(proposal.id), "marta", None),
        )
        self.assertEqual(status["team_run"], {"team_id": self.team.pk, "team_name": "Harbor Dispatch"})
        self.assertEqual(
            places_naming([status, decided, [list(event) for event in self.heard()]], {own.pk}), []
        )


class Test_TeamProposalKeptApart(TeamProposalMixin, TestCase):
    def test_a_team_proposal_and_a_persons_own_are_never_shown_found_or_set_aside_as_each_other(self):
        # apps/reorganize/test_team_proposals.py: marta's own proposal, applied two hours ago, then a team proposal she
        # started, applied an hour ago, and the team's ready one, made last.
        self.own_folders(self.marta, [{"Inbox": [self.weather.pk]}])
        applied_own = MReorganizeProposal.objects.get(id=self.proposal_on(self.marta))
        applied_own.update(
            set__status=APPLIED,
            set__applied_date=datetime.datetime.now() - datetime.timedelta(hours=2),
            set__created_date=usage.clock() - datetime.timedelta(hours=3),
        )
        self.team_proposal_on(
            self.marta,
            status=APPLIED,
            made=SECONDS * 20,
            applied_date=datetime.datetime.now() - datetime.timedelta(hours=1),
        )
        team_ready = self.team_proposal_on(self.marta, made=SECONDS * 10)

        own = self.status(self.marta)["proposal"]
        self.assertEqual((own["id"], own["status"], own["can_undo"]), (str(applied_own.id), APPLIED, True))
        self.assertNotIn("scope", own)
        # apps/reorganize/test_team_proposals.py: nor any field only a team's proposal has.
        self.assertEqual(
            {"made_by", "made_date", "undone_by", "undone_date", "undo_outcome"} & set(own), set()
        )
        self.assertEqual(self.team_status(self.marta)["proposal"]["id"], str(team_ready.id))
        self.assertIsNone(self.status(self.owner)["proposal"])

        ready_own = self.proposal_on(self.marta)
        named_own = self.team_propose(self.owner, set_aside=ready_own)
        self.assertEqual(
            (named_own["reason"], named_own["proposal"]["id"]), (PROPOSAL_WAITING, str(team_ready.id))
        )
        started = self.team_propose(self.owner, set_aside=str(team_ready.id))
        self.assertEqual(started["code"], 1, started)

        team_ready.reload()
        self.assertEqual(
            (team_ready.status, MReorganizeProposal.objects.get(id=ready_own).status), (REPLACED, READY)
        )
        self.assertEqual(self.status(self.marta)["proposal"]["id"], ready_own)
        self.assertEqual(self.team_status(self.marta)["proposal"]["id"], started["proposal"]["id"])


class Test_TeamProposalAccess(TeamProposalMixin, TestCase):
    def test_only_the_teams_owner_and_managers_read_decide_on_revise_apply_or_undo_its_proposal(self):
        proposal = self.team_proposal_on(self.owner)
        pier = self.reader("pier")
        pier_desk = self.create_team(pier, "Pier Desk")
        theirs = self.team_proposal_on(pier, team=pier_desk)
        drifter = self.reader("drifter", plan="pro")

        def asked(user):
            """What each of the dialog's requests about Harbor Dispatch's proposal answers `user`."""
            named = dict(proposal_id=str(proposal.id))
            status = self.team_status(user)
            return (
                status.get("reason") or status["proposal"]["id"],
                self.choose(user, proposal, o1=False).get("reason"),
                self.reorganize(user, "revise", request="Fewer folders.", **named).get("reason"),
                self.reorganize(user, "apply", **named).get("reason"),
                self.reorganize(user, "undo", **named).get("reason"),
            )

        # apps/reorganize/test_team_proposals.py: Harbor Dispatch lets its members change its folders, which plays no
        # part.
        self.assertTrue(self.team.members_may_edit_folders)
        self.assertEqual(asked(self.rosa), (NOT_ALLOWED,) * 5)
        self.assertEqual(asked(drifter), (NOT_ALLOWED,) + (NOT_FOUND,) * 4)
        self.assertEqual(asked(pier), (str(theirs.id),) + (NOT_FOUND,) * 4)
        self.assertEqual(self.team_propose(self.rosa)["reason"], NOT_ALLOWED)
        self.assertEqual(self.team_status(self.marta)["proposal"]["id"], str(proposal.id))
        self.assertEqual(
            [self.status(user)["team_run"] for user in (self.owner, self.marta, self.rosa, drifter, pier)],
            [
                {"team_id": self.team.pk, "team_name": "Harbor Dispatch"},
                {"team_id": self.team.pk, "team_name": "Harbor Dispatch"},
                None,
                None,
                {"team_id": pier_desk.pk, "team_name": "Pier Desk"},
            ],
        )
        proposal.reload()
        self.assertEqual((proposal.status, proposal.decisions, proposal.decisions_version), (READY, {}, 0))
        self.assertEqual(MReorganizeProposal.objects(team_id=self.team.pk).count(), 1)

    def test_a_manager_made_a_member_or_removed_loses_the_proposal_and_the_others_keep_it_with_their_choices(
        self,
    ):
        proposal = self.team_proposal_on(self.marta)
        self.assertEqual(self.choose(self.marta, proposal, o1=False)["code"], 1)
        self.make_manager(self.tomas)
        demoted = self.post(
            self.owner,
            "change_role",
            team_id=self.team.pk,
            user_id=self.marta.pk,
            role=TeamMember.ROLE_MEMBER,
        )
        self.assertEqual(demoted["code"], 1, demoted)
        removed = self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
        self.assertEqual(removed["code"], 1, removed)

        named = dict(proposal_id=str(proposal.id))
        refused = {
            user.username: (
                self.team_status(user)["reason"],
                self.choose(user, proposal, o2=False)["reason"],
                self.reorganize(user, "revise", request="Fewer folders.", **named)["reason"],
                self.reorganize(user, "apply", **named)["reason"],
                self.team_propose(user)["reason"],
                self.status(user)["team_run"],
            )
            for user in (self.marta, self.tomas)
        }

        self.assertEqual(
            refused,
            {
                "marta": (NOT_ALLOWED, NOT_ALLOWED, NOT_ALLOWED, NOT_ALLOWED, NOT_ALLOWED, None),
                "tomas": (NOT_ALLOWED, NOT_FOUND, NOT_FOUND, NOT_FOUND, NOT_ALLOWED, None),
            },
        )
        shown = self.team_status(self.owner)["proposal"]
        self.assertEqual(
            (
                shown["id"],
                shown["made_by"]["username"],
                shown["decided_by"]["username"],
                shown["decisions"]["ops"],
            ),
            (str(proposal.id), "marta", "marta", {"o1": False}),
        )


class Test_TeamProposalOneAtATime(TeamProposalMixin, TestCase):
    def test_a_team_has_one_run_working_whoever_starts_it_and_a_stalled_one_never_blocks_it(self):
        own_run = self.reorganize(self.marta, "propose", level="reorganize")
        self.assertEqual(own_run["code"], 1, own_run)
        while_own = self.team_propose(self.marta)
        self.assertEqual((while_own["reason"], while_own["running_by"]), (usage.ALREADY_RUNNING, None))
        MReorganizeProposal.objects(user_id=self.marta.pk, status=WORKING).update(
            set__created_date=usage.clock() - usage.STALE_AFTER - SECONDS
        )

        # apps/reorganize/test_team_proposals.py: marta's start comes in between the owner's look at the team's
        # proposals and the owner's save.
        can_start, asked, martas = usage.can_start, [], []

        def marta_starts_first(user, revision=False):
            asked.append(user.pk)
            if len(asked) == 1:
                martas.append(self.team_propose(self.marta))
            return can_start(user, revision=revision)

        with patch.object(usage, "can_start", side_effect=marta_starts_first):
            owners = self.team_propose(self.owner)

        self.assertEqual(martas[0]["code"], 1, martas)
        self.assertEqual(
            (owners["reason"], owners["running_by"]),
            (usage.ALREADY_RUNNING, {"user_id": self.marta.pk, "username": "marta"}),
        )
        working = MReorganizeProposal.objects(team_id=self.team.pk, status=WORKING)
        self.assertEqual(
            [str(proposal_id) for proposal_id in working.scalar("id")], [martas[0]["proposal"]["id"]]
        )
        self.assertEqual(
            self.reorganize(self.marta, "propose", level="reorganize")["reason"], usage.ALREADY_RUNNING
        )

        working.update(set__created_date=usage.clock() - usage.STALE_AFTER - SECONDS)
        restarted = self.team_propose(self.owner)

        self.assertEqual(restarted["code"], 1, restarted)
        self.assertEqual(
            sorted(MReorganizeProposal.objects(team_id=self.team.pk).scalar("user_id", "status", "error")),
            sorted([(self.marta.pk, FAILED, usage.NOT_STARTED), (self.owner.pk, WORKING, None)]),
        )

    def test_a_new_team_run_sets_aside_only_the_ready_proposal_it_names_and_never_one_being_applied(self):
        ready = self.team_proposal_on(self.owner)
        self.own_folders(self.marta, [{"Inbox": [self.weather.pk]}])
        own = self.proposal_on(self.marta)

        unnamed = self.team_propose(self.marta)
        named_own = self.team_propose(self.marta, set_aside=own)
        self.assertEqual(
            [(answer["reason"], answer["proposal"]["id"]) for answer in (unnamed, named_own)],
            [(PROPOSAL_WAITING, str(ready.id))] * 2,
        )
        self.assertEqual(MReorganizeProposal.objects(team_id=self.team.pk, status=WORKING).count(), 0)

        named = self.team_propose(self.marta, set_aside=str(ready.id))
        self.assertEqual(named["code"], 1, named)
        ready.reload()
        self.assertEqual((ready.status, ready.set_aside_by), (REPLACED, self.marta.pk))
        self.run_queued()

        # apps/reorganize/test_team_proposals.py: the owner's apply claims the next ready proposal between marta's
        # look at it and her setting it aside.
        claimed = self.team_proposal_on(self.owner)

        def claimed_then_queued(kwargs=None, **options):
            MReorganizeProposal.objects(id=claimed.id).update(set__status=APPLYING)
            self.queued.append(kwargs)

        with patch.object(GenerateReorganizeProposal, "apply_async", side_effect=claimed_then_queued):
            during_apply = self.team_propose(self.marta, set_aside=str(claimed.id))

        self.assertEqual(during_apply["code"], 1, during_apply)
        claimed.reload()
        self.assertEqual((claimed.status, claimed.set_aside_by), (APPLYING, None))
        self.assertEqual(MReorganizeProposal.objects.get(id=own).status, READY)

    def test_two_managers_choosing_different_items_at_the_same_moment_both_keep_theirs(self):
        proposal = self.team_proposal_on(self.owner)
        change_decisions, answers = MReorganizeProposal.change_decisions, {}

        # apps/reorganize/test_team_proposals.py: marta's choice is saved between the owner's read of the choices and
        # the owner's save.
        def marta_saves_first(*args):
            if "marta" not in answers:
                answers["marta"] = None
                answers["marta"] = self.choose(self.marta, proposal, o2=False)
            return change_decisions(*args)

        with patch.object(MReorganizeProposal, "change_decisions", side_effect=marta_saves_first):
            answers["owner"] = self.choose(self.owner, proposal, o1=False)

        self.assertEqual(
            [(answers[name]["code"], answers[name]["decisions_version"]) for name in ("marta", "owner")],
            [(1, 1), (1, 2)],
        )
        shown = self.team_status(self.marta)["proposal"]
        self.assertEqual(
            (shown["decisions"]["ops"], shown["decisions_version"], shown["decided_by"]["username"]),
            ({"o1": False, "o2": False}, 2, "owner"),
        )

    def test_any_manager_revises_the_teams_proposal_whoever_started_it_with_the_choices_saved_meanwhile(self):
        # apps/reorganize/test_team_proposals.py: the owner's proposal renames City Hall, and marta's revision of it
        # files harbor there too.
        self.model.design = lambda: answer({"targets": [target("t1", "Civic", continues=["e0"])]})
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [assign(self.harbor.pk, "t1")]}
        )
        started = self.team_propose(self.owner)
        self.assertEqual(started["code"], 1, started)
        self.run_queued()
        # apps/reorganize/test_team_proposals.py: the owner's proposal was made two days before marta revises it.
        made = (datetime.datetime.now() - datetime.timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        MReorganizeProposal.objects(id=started["proposal"]["id"]).update_one(
            set__created_date=datetime.datetime.strptime(made, "%Y-%m-%dT%H:%M:%SZ")
        )
        proposal = self.team_status(self.owner)["proposal"]
        [rename] = proposal["proposal"]["ops"]
        self.assertEqual((proposal["made_date"], proposal["revised_date"]), (made, None))

        revised = self.reorganize(
            self.marta, "revise", proposal_id=proposal["id"], request="Put the harbor with the city."
        )

        self.assertEqual(revised["code"], 1, revised)
        revision = revised["proposal"]
        self.assertEqual(
            (revision["revises"], revision["made_by"]["username"], revision["revised_by"]["username"]),
            (proposal["id"], "owner", "marta"),
        )
        self.assertEqual((revision["made_date"], revision["revised_date"]), (made, revision["created_date"]))
        self.assertNotEqual(revision["revised_date"], made)
        # apps/reorganize/test_team_proposals.py: while the revision works, the owner turns the rename down.
        decided = self.reorganize(
            self.owner,
            "decisions",
            proposal_id=proposal["id"],
            decisions=json.encode({"ops": {rename["id"]: False}}),
        )
        self.assertEqual((decided["code"], decided["decisions_version"]), (1, 1))
        self.run_queued()

        shown = [self.team_status(user)["proposal"] for user in (self.owner, self.marta)]
        self.assertEqual(shown[0], shown[1])
        [carried_rename] = shown[0]["proposal"]["ops"]
        self.assertEqual(
            (
                shown[0]["id"],
                shown[0]["status"],
                shown[0]["revises"],
                shown[0]["made_by"]["username"],
                shown[0]["revised_by"]["username"],
                [entry["feed_id"] for entry in shown[0]["proposal"]["moves"]],
            ),
            (revision["id"], READY, proposal["id"], "owner", "marta", [self.harbor.pk]),
        )
        self.assertEqual(
            (shown[0]["decisions"]["ops"], shown[0]["decided_by"], shown[0]["decisions_version"]),
            ({carried_rename["id"]: False}, {"user_id": self.owner.pk, "username": "owner"}, 1),
        )
        self.assertEqual(shown[0]["made_date"], made)
        self.assertEqual(MReorganizeProposal.objects.get(id=proposal["id"]).status, REPLACED)


class Test_TeamProposalEvents(TeamProposalMixin, TestCase):
    def test_the_teams_other_owners_and_managers_hear_of_each_run_and_change_and_members_hear_nothing(self):
        self.make_manager(self.tomas)
        self.heard()
        managers = ("owner", "marta", "tomas")

        def run_events(heard, proposal_id, to=managers):
            """(the first kind, the other kinds but the last, the last kind) of a run's events, `heard`, each of which
            names `proposal_id` and went to every one of `to`, in turn, and to nobody else."""
            kinds = [kind for _, kind, _, _ in heard[:: len(to)]]
            self.assertEqual(heard, [(name, kind, proposal_id, None) for kind in kinds for name in to])
            return kinds[0], set(kinds[1:-1]), kinds[-1]

        started = self.team_propose(self.owner)
        self.run_queued()
        first_run = started["proposal"]["id"]
        self.assertEqual(run_events(self.heard(), first_run), ("start", {"progress"}, "ready"))

        proposal = self.team_proposal_on(self.owner)
        self.choose(self.marta, proposal, o1=False)
        decided = self.heard()
        revision = self.reorganize(
            self.owner, "revise", proposal_id=str(proposal.id), request="Fewer folders."
        )
        revision_started = self.heard()
        self.run_queued()
        revision_ran = self.heard()
        set_aside = self.team_propose(self.tomas, set_aside=str(proposal.id))
        set_aside_heard = self.heard()
        self.run_queued()
        self.heard()
        expiring = self.team_proposal_on(self.owner, finished=SEVEN_DAYS + SECONDS)
        self.team_status(self.marta)
        expired = self.heard()
        self.post(self.owner, "change_role", team_id=self.team.pk, user_id=self.marta.pk, role="member")
        after_demotion = self.team_propose(self.owner)
        self.run_queued()

        proposal_id, revision_id = str(proposal.id), revision["proposal"]["id"]
        self.assertEqual(
            decided, [("owner", "changed", proposal_id, "marta"), ("tomas", "changed", proposal_id, "marta")]
        )
        self.assertEqual(
            revision_started,
            [("marta", "changed", revision_id, "owner"), ("tomas", "changed", revision_id, "owner")],
        )
        # apps/reorganize/test_team_proposals.py: the revision changes nothing of the proposal, so it fails.
        self.assertEqual(run_events(revision_ran, revision_id), ("start", {"progress"}, "error"))
        self.assertEqual(set_aside["code"], 1, set_aside)
        self.assertEqual(
            set_aside_heard,
            [("owner", "changed", proposal_id, "tomas"), ("marta", "changed", proposal_id, "tomas")],
        )
        self.assertEqual(
            expired,
            [("owner", "changed", str(expiring.id), None), ("tomas", "changed", str(expiring.id), None)],
        )
        self.assertEqual(
            run_events(self.heard(), after_demotion["proposal"]["id"], to=("owner", "tomas")),
            ("start", {"progress"}, "ready"),
        )


class Test_TeamProposalTask(TeamProposalMixin, TestCase):
    def test_a_teams_run_is_queued_so_that_only_a_task_that_knows_teams_runs_it(self):
        """A deploy restarts the web and task servers at different moments, and either order works. A team's run is
        queued with the team's id, which the task as the release before teams has it does not take, so that task fails
        on the call itself, before it reads anything, while a person's own run is queued as it always was and either
        task runs it. No task began the team's run, so once usage.STALE_AFTER has passed it is failed as not_started,
        which counts against nothing: its asker has the runs left that they had before it, today's included, the
        team's other owners and managers are told, and the team can start another."""

        def task_before_teams(proposal_id):
            # apps/reorganize/test_team_proposals.py: the signature of GenerateReorganizeProposal in
            # apps/reorganize/tasks.py at origin/main, the release before teams.
            ran.append(proposal_id)

        ran = []
        remaining = self.status(self.marta)["limits"]["remaining"]
        own = self.reorganize(self.owner, "propose", level="reorganize")
        team = self.team_propose(self.marta)
        self.assertEqual((own["code"], team["code"]), (1, 1), (own, team))
        own_queued, team_queued = self.queued
        self.queued.clear()

        task_before_teams(**own_queued)
        with self.assertRaises(TypeError):
            task_before_teams(**team_queued)

        self.assertEqual(ran, [own["proposal"]["id"]])
        left = MReorganizeProposal.objects.get(id=team["proposal"]["id"])
        self.assertEqual(
            (left.status, left.proposal or None, left.answer or None, left.progress or None),
            (WORKING, None, None, None),
        )
        self.assertEqual(self.model.calls, [])
        self.heard()
        with patch.object(usage, "clock", return_value=usage.clock() + usage.STALE_AFTER + SECONDS):
            ended = self.team_status(self.owner)["proposal"]
            told = self.heard()
            remaining_after = self.status(self.marta)["limits"]["remaining"]
            # apps/reorganize/test_team_proposals.py: with room for one run a day, marta still has it.
            with patch.object(usage, "DAILY_RUNS", 1):
                again = self.team_propose(self.marta)
        self.assertEqual(
            (ended["id"], ended["status"], ended["error"]),
            (team["proposal"]["id"], FAILED, usage.NOT_STARTED),
        )
        self.assertEqual(told, [("marta", "changed", team["proposal"]["id"], None)])
        self.assertEqual(remaining_after, remaining)
        self.assertEqual(again["code"], 1, again)

    def stale_team_run(self, starter):
        """The id of a team's run `starter` starts, which no task begins, with every event published so far
        cleared."""
        started = self.team_propose(starter)
        self.assertEqual(started["code"], 1, started)
        self.queued.clear()
        self.heard()
        return started["proposal"]["id"]

    def test_the_starter_reading_the_team_status_first_fails_their_stale_run_and_the_others_hear_once(self):
        """The starter's own limits fail their stale team run before the team's proposals are settled, and the team's
        other owners and managers are told all the same, once, and the starter is not."""
        self.make_manager(self.tomas)
        run_id = self.stale_team_run(self.marta)

        with patch.object(usage, "clock", return_value=usage.clock() + usage.STALE_AFTER + SECONDS):
            ended = self.team_status(self.marta)["proposal"]
            told = self.heard()
            self.team_status(self.owner)
            self.team_status(self.marta)
            told_again = self.heard()

        self.assertEqual((ended["id"], ended["status"], ended["error"]), (run_id, FAILED, usage.NOT_STARTED))
        self.assertEqual(told, [("owner", "changed", run_id, None), ("tomas", "changed", run_id, None)])
        self.assertEqual(told_again, [])

    def test_the_starters_own_status_read_first_fails_their_stale_team_run_and_the_others_hear_once(self):
        """The starter opening the dialog on their own folders fails their stale team run with the limits it reads, and
        the team's other owners and managers are told, once, and the starter is not."""
        self.make_manager(self.tomas)
        run_id = self.stale_team_run(self.marta)

        with patch.object(usage, "clock", return_value=usage.clock() + usage.STALE_AFTER + SECONDS):
            own_running = self.status(self.marta)["limits"]["running"]
            told = self.heard()
            ended = self.team_status(self.owner)["proposal"]
            told_again = self.heard()

        self.assertFalse(own_running)
        self.assertEqual((ended["id"], ended["status"], ended["error"]), (run_id, FAILED, usage.NOT_STARTED))
        self.assertEqual(told, [("owner", "changed", run_id, None), ("tomas", "changed", run_id, None)])
        self.assertEqual(told_again, [])

    def test_a_teams_run_whose_task_began_and_then_stopped_is_failed_as_stalled_and_counted(self):
        """A team's run whose task began (apps/reorganize/tasks.py _began) and then stopped, as a worker that is
        restarted or killed partway stops it, is failed as stalled once usage.STALE_AFTER has passed, and counts
        toward its asker's runs as a person's own stalled run does."""

        class WorkerGone(BaseException):
            """apps/reorganize/test_team_proposals.py: the worker's process ends here, so nothing after it runs."""

        team = self.team_propose(self.marta)
        self.assertEqual(team["code"], 1, team)
        [queued] = self.queued
        self.queued.clear()
        with patch.object(tasks, "read_team", side_effect=WorkerGone), self.assertRaises(WorkerGone):
            GenerateReorganizeProposal(**queued)

        with patch.object(usage, "clock", return_value=usage.clock() + usage.STALE_AFTER + SECONDS):
            ended = self.team_status(self.owner)["proposal"]
            with patch.object(usage, "DAILY_RUNS", 1):
                refused = self.team_propose(self.marta)
        self.assertEqual(
            (ended["id"], ended["status"], ended["error"]),
            (team["proposal"]["id"], FAILED, usage.STALLED),
        )
        self.assertEqual(refused.get("reason"), usage.DAILY_CAP, refused)
        self.assertEqual(self.model.calls, [])

    def test_the_task_ends_a_run_whose_document_is_not_the_kind_it_was_queued_as_before_any_model_call(self):
        """The task takes the team's id for a team's run and none for a person's own, and a run whose document says
        otherwise ends with not_found before any model call, counted against nothing: a team's document queued
        without the team's id, and a person's own queued with one."""
        people = (self.owner, self.marta)
        remaining = [self.status(user)["limits"]["remaining"] for user in people]
        team = self.team_propose(self.marta)
        own = self.reorganize(self.owner, "propose", level="reorganize")
        self.assertEqual((team["code"], own["code"]), (1, 1), (team, own))
        self.queued.clear()
        team_id, own_id = team["proposal"]["id"], own["proposal"]["id"]

        GenerateReorganizeProposal.apply(kwargs={"proposal_id": team_id}, throw=True)
        GenerateReorganizeProposal.apply(kwargs={"proposal_id": own_id, "team_id": self.team.pk}, throw=True)

        ended = {
            str(doc.id): (doc.status, doc.error)
            for doc in MReorganizeProposal.objects(id__in=[team_id, own_id])
        }
        self.assertEqual(ended, {team_id: (FAILED, NOT_FOUND), own_id: (FAILED, NOT_FOUND)})
        self.assertEqual(self.model.calls, [])
        self.assertEqual([self.status(user)["limits"]["remaining"] for user in people], remaining)

    def test_a_persons_revision_never_revises_a_teams_proposal_and_ends_before_any_model_call(self):
        """A person's revision revises only a proposal of their own (apps/reorganize/tasks.py _revised), whoever
        queued it. One whose document names the team's proposal, even one its starter made, ends not_found before any
        model call and counts against nothing, and the team's proposal stays ready with the choices saved on it.
        """
        proposal = self.team_proposal_on(self.owner)
        self.assertEqual(self.choose(self.marta, proposal, o1=False)["code"], 1)
        chosen = MReorganizeProposal.objects.get(id=proposal.id).decisions
        now = usage.clock()
        revision = MReorganizeProposal.objects.create(
            user_id=self.owner.pk,
            level="reorganize",
            revises=proposal.id,
            revisions=1,
            revision_request="Put the harbor with the city.",
            created_date=now,
            updated_date=now,
        )

        GenerateReorganizeProposal.apply(kwargs={"proposal_id": str(revision.id)}, throw=True)

        revision.reload()
        proposal.reload()
        self.assertEqual((revision.status, revision.error), (FAILED, NOT_FOUND))
        self.assertEqual(self.model.calls, [])
        self.assertTrue(chosen)
        self.assertEqual((proposal.status, proposal.decisions), (READY, chosen))
        # apps/reorganize/test_team_proposals.py: with room for one revision a day, the owner still has it.
        with patch.object(usage, "DAILY_REVISIONS", 1):
            self.assertEqual(usage.can_start(self.owner, revision=True), {"allowed": True})

    def test_a_teams_folders_and_the_askers_seat_are_read_at_one_moment_under_the_team_row_lock(self):
        """A team's scope, its folders with their audiences and read modes and the sites in them, is read with the
        asker's seat in one transaction holding the team's row lock, which every change to the team's folders and
        seats takes first (apps/team/sites.py lock_folder_change), so none lands between those reads; and the
        transaction ends before a model call or a publish. Shown by the order of the queries each reading makes, for
        the status, the locks saved, a start, a revision's start and the task of each run. A test is one transaction
        on one connection, so it cannot show two connections at once, nor that every writer of a team's folders takes
        the lock first."""
        self.model.design = lambda: answer({"targets": [target("t1", "Civic", continues=["e0"])]})
        queries = CaptureQueriesContext(connection)
        marks = []

        def marked(what, function):
            def call(*args, **kwargs):
                start = len(queries.captured_queries)
                result = function(*args, **kwargs)
                marks.append((what, start, len(queries.captured_queries)))
                return result

            return call

        self.patch(TeamRunScope, "__init__", new=marked("scope", TeamRunScope.__init__))
        self.patch(team_scope, "_manager_seat", new=marked("seat", team_scope._manager_seat))
        self.patch(generate, "call_model", new=marked("model call", self.model))
        self.patch(tasks, "publish", new=marked("publish", tasks.publish))

        with queries:
            self.assertEqual(self.team_status(self.marta)["code"], 1)
            self.assertEqual(
                self.reorganize(self.marta, "locks", scope="team", keep="[]", skip="[]")["code"], 1
            )
            made = self.team_propose(self.marta)
            self.assertEqual(made["code"], 1, made)
            self.run_queued()
            revised = self.reorganize(
                self.owner, "revise", proposal_id=made["proposal"]["id"], request="Call it Civic Center."
            )
            self.assertEqual(revised["code"], 1, revised)
            self.run_queued()

        statements = [query["sql"] for query in queries.captured_queries]
        locked = []
        for index, statement in enumerate(statements):
            # apps/reorganize/test_team_proposals.py: the query log marks each query with its depth (~FY).
            if 'SELECT * FROM "team_team" WHERE' in statement and statement.endswith("FOR SHARE"):
                savepoint = statements[index - 1]
                self.assertTrue(savepoint.startswith("SAVEPOINT "), savepoint)
                locked.append((index, statements.index("RELEASE " + savepoint, index)))

        def under_lock(start, end):
            return any(lock < start and end <= released for lock, released in locked)

        reads = [what for what, _, _ in marks if what in ("scope", "seat")]
        self.assertEqual(reads, ["seat", "scope"] * 6)
        self.assertEqual(
            [mark for mark in marks if mark[0] in ("scope", "seat") and not under_lock(*mark[1:])], []
        )
        self.assertEqual(
            [mark for mark in marks if mark[0] in ("model call", "publish") and under_lock(mark[1], mark[1])],
            [],
        )
        self.assertTrue(any(what == "model call" for what, _, _ in marks))


class TeamGenerationMixin(TeamProposalMixin):
    """apps/reorganize/test_team_proposals.py: Harbor Dispatch with harbor and stale, which last published years ago, in
    its top level folder beside City Hall (city); Metro (alpha, gamma, fox, hush, which the team muted, and beta),
    which shows an icon of its own; Tips, which only marta and the owner get (delta); and Ledger, read with read
    receipts (echo and beta). The team calls alpha "Alpha Desk". The Discover index finds the same sites nearest every
    folder whatever a search leaves out, as one that leaves out more than SearchFeed.MAX_EXCLUDED_FEEDS sites does:
    brisk and gale, ordinary sites, then a newsletter, a briefing, a reader's private copy of brisk and a site with a
    single reader, then the team's alpha, delta and echo."""

    def setUp(self):
        super().setUp()
        self.alpha, self.beta, self.gamma, self.fox, self.hush, self.stale, self.delta, self.echo = (
            self.site(name) for name in ("alpha", "beta", "gamma", "fox", "hush", "stale", "delta", "echo")
        )
        self.add_sites(self.root, self.stale)
        self.metro = self.team_folder("Metro", feeds=[self.alpha, self.gamma, self.fox, self.hush, self.beta])
        TeamFolder.objects.filter(pk=self.metro.pk).update(
            icon_type="preset", icon_data="train", icon_color="#1e88e5", icon_set="lucide"
        )
        Team.bump_folders_version(self.team.pk)
        self.team_folder("Tips", audience=[self.marta], feeds=[self.delta])
        self.team_folder("Ledger", read_mode=TeamFolder.MODE_RECEIPTS, feeds=[self.echo, self.beta])
        for path, changed in (
            ("set_feed_mute", dict(feed_id=self.hush.pk, mute="true")),
            ("rename_feed", dict(feed_id=self.alpha.pk, feed_title="Alpha Desk")),
        ):
            self.assertEqual(self.reader_post(self.marta, path, **changed)["code"], 1)
        self.story(self.alpha, "Harbor reopens")
        self.story(self.stale, "Last word", days_ago=800)
        self.story(self.hush, "Long ago", days_ago=800)

        self.brisk, self.gale, self.lonely = (self.candidate(name) for name in ("brisk", "gale", "lonely"))
        Feed.objects.filter(pk=self.lonely.pk).update(num_subscribers=1)
        self.letter = self.candidate("letter", feed_address="newsletter:letter@example.com")
        self.briefing = self.candidate("briefing", feed_address="daily-briefing:%s" % self.owner.pk)
        self.copy = self.candidate("copy", branch_from_feed_id=self.brisk.pk)
        nearest = [
            self.brisk,
            self.gale,
            self.letter,
            self.briefing,
            self.copy,
            self.lonely,
            self.alpha,
            self.delta,
            self.echo,
        ]
        self.patch(
            SearchFeed,
            "content_vectors",
            side_effect=lambda feed_ids: [(feed_id, [1.0, 0.0]) for feed_id in sorted(feed_ids)],
        )
        self.patch(
            SearchFeed,
            "nearest_feeds",
            side_effect=lambda queries, size: [
                [(feed.pk, 0.9 - index / 100) for index, feed in enumerate(nearest)] for _ in queries
            ],
        )
        self.addCleanup(lambda: MFolderIcon.objects(user_id__in=[self.owner.pk, self.marta.pk]).delete())

    def candidate(self, name, **fields):
        """A healthy site that published this week, which nobody on the team follows."""
        feed = self.site(name)
        Feed.objects.filter(pk=feed.pk).update(
            fetched_once=True,
            last_story_date=datetime.datetime.utcnow() - datetime.timedelta(days=3),
            stories_last_month=3,
            average_stories_per_month=12,
            **fields,
        )
        feed.refresh_from_db()
        return feed

    def folder_key(self, *path):
        keys = FolderTree.from_list(read_team(self.team.pk, None).scope.folders).folder_keys()
        return {tuple(folder_path): key for key, folder_path in keys.items()}[path]

    def plan_runs(self):
        """The model's answers: Metro and City Hall go on as they are, harbor and stale go into a new folder, Wire,
        every folder asked about gets an icon and every candidate is picked; a revision files harbor in City Hall.
        """
        metro, city_hall = self.folder_key("Metro"), self.folder_key("City Hall")
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Metro", continues=[metro]),
                    target("t2", "City Hall", continues=[city_hall]),
                    target("t3", "Wire"),
                ]
            }
        )
        into = {self.harbor.pk: "t3", self.stale.pk: "t3", self.city.pk: "t2"}
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [assign(feed_id, into.get(feed_id, "t1")) for feed_id in feed_ids]}
        )
        self.model.icons = lambda folders: icon_answer(
            *[(folder["id"], "lucide", "cpu", "#1e88e5") for folder in folders]
        )
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [assign(self.harbor.pk, "t2")]}
        )

    def propose(self, user, **settings):
        started = self.team_propose(user, find_dead="true", find_sites="true", **settings)
        self.assertEqual(started["code"], 1, started)
        self.run_queued()
        made = self.team_status(user)["proposal"]
        self.assertEqual((made["id"], made["status"]), (started["proposal"]["id"], READY))
        return made


class Test_TeamProposalRuns(TeamGenerationMixin, TestCase):
    def test_nothing_of_anyones_own_folders_subscriptions_or_icons_changes_a_team_run(self):
        self.plan_runs()

        def run_steps():
            """(what the model is sent, what is shown) for a proposal marta asks for and the owner's revision of it,
            each answer made alike (alike), after which the runs are dropped so the steps can run again."""
            self.model.calls.clear()
            made = self.propose(self.marta)
            revised = self.reorganize(
                self.owner, "revise", proposal_id=made["id"], request="Put the harbor with the city."
            )
            self.assertEqual(revised["code"], 1, revised)
            self.run_queued()
            shown = {"made": made, "revised": self.team_status(self.owner)["proposal"]}
            self.assertEqual(shown["revised"]["status"], READY)
            asked = {
                kind for call in self.model.calls for kind in ("designs", "suggests", "icons") if call[kind]
            }
            self.assertEqual(asked, {"designs", "suggests", "icons"})
            sent = sorted(call["text"] for call in self.model.calls)
            self.delete_reorganize_documents()
            return sent, alike(shown)

        before = run_steps()
        # apps/reorganize/test_team_proposals.py: marta files alpha in a folder of her own, under her own name for
        # it and muted, and follows gale and lonely; rosa has a Metro of her own holding brisk and the muted hush; the
        # owner's own Desk also holds gamma and gale; and marta and the owner keep icons for City Hall and Wire.
        self.own_folders(self.marta, [{"Mine": [self.alpha.pk, self.gale.pk, self.lonely.pk]}])
        UserSubscription.objects.filter(user=self.marta, feed=self.alpha).update(
            user_title="Marta's Alpha", active=False
        )
        self.own_folders(self.rosa, [{"Metro": [self.brisk.pk, self.hush.pk]}])
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.gamma.pk, self.gale.pk]}])
        for user, title in ((self.marta, "City Hall"), (self.owner, "Wire")):
            MFolderIcon(
                user_id=user.pk, folder_title=title, icon_type="preset", icon_data="cpu", icon_color="#1e88e5"
            ).save()

        self.assertEqual(run_steps(), before)

    def test_a_managers_setup_and_review_of_the_teams_proposal_are_the_team_folders_whoever_asks(self):
        """The setup screen of the team's folders and the review every client draws of the team's proposal are worked
        out on the team's folders as a run covers them (apps/reorganize/views.py TeamReviewInputs), the folders no run
        covers locked of their own, and never on the folders of the manager who asks."""
        self.plan_runs()
        self.propose(self.marta)

        shown = self.team_status(self.marta)
        self.assertEqual(
            [(row["name"], row["lock"]) for row in shown["setup"]["folders"]],
            [("City Hall", None), ("Ledger", "own"), ("Metro", None), ("Tips", "own")],
        )
        review = shown["proposal"]["review"]
        # apps/reorganize/test_team_proposals.py: harbor and stale go into Wire, and only stale is found dead.
        self.assertEqual(review["tally"]["moved"], 2)
        self.assertEqual([dead["feed_id"] for dead in review["dead"]], [self.stale.pk])

    def test_a_team_run_is_shown_only_covered_folders_as_the_team_has_them_and_suggests_no_team_site(self):
        self.plan_runs()

        made = self.propose(self.marta)

        # apps/reorganize/test_team_proposals.py: beta is also in Ledger, and delta and echo are only in Tips and
        # Ledger, so the model never sees them; hush, which the team muted, is filed like any other site.
        digests = self.model.digests()
        self.assertEqual(
            set(digests),
            {
                self.harbor.pk,
                self.stale.pk,
                self.city.pk,
                self.alpha.pk,
                self.gamma.pk,
                self.fox.pk,
                self.hush.pk,
            },
        )
        self.assertEqual(digests[self.alpha.pk]["title"], "Alpha Desk")
        self.assertEqual(
            [call["text"] for call in self.model.calls if "Tips" in call["text"] or "Ledger" in call["text"]],
            [],
        )
        proposal = made["proposal"]
        self.assertEqual(places_naming(proposal, {self.beta.pk, self.delta.pk, self.echo.pk}), [])
        # apps/reorganize/test_team_proposals.py: only stale is found dead, since the team muted hush.
        self.assertEqual([entry["feed_id"] for entry in proposal["dead"]], [self.stale.pk])
        # apps/reorganize/test_team_proposals.py: Metro alone has three sites the team reads, and of the sites nearest
        # it only brisk and gale could go in a team folder.
        self.assertEqual(list(self.model.offered().values()), [[self.brisk.pk, self.gale.pk]])
        self.assertEqual(
            sorted(entry["feed_id"] for entry in proposal["adds"]), sorted([self.brisk.pk, self.gale.pk])
        )
        self.assertEqual(
            [folder["name"] for call in self.model.icon_calls() for folder in digests_in(call["content"])],
            ["City Hall", "Wire"],
        )

    def test_a_team_runs_new_and_renamed_folders_take_no_hidden_siblings_title_or_name_a_team_folder_cannot_have(
        self,
    ):
        longest, too_long = "A" * TeamFolder.TITLE_MAX_LENGTH, "B" * (TeamFolder.TITLE_MAX_LENGTH + 1)
        metro, city_hall = self.folder_key("Metro"), self.folder_key("City Hall")
        # apps/reorganize/test_team_proposals.py: City Hall renamed as Ledger, which the model is never shown, and
        # three new folders, one named as long as a team folder's title may be, one longer and one on two lines.
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Ledger", continues=[city_hall]),
                    target("t2", longest),
                    target("t3", too_long),
                    target("t4", "Two\nlines"),
                    target("t5", "Metro", continues=[metro]),
                ]
            }
        )
        into = {self.city.pk: "t1", self.harbor.pk: "t2", self.stale.pk: "t3", self.alpha.pk: "t4"}
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [assign(feed_id, into.get(feed_id, "t5")) for feed_id in feed_ids]}
        )

        proposal = self.propose(self.owner)["proposal"]

        names = [entry["name"] for entry in proposal["folders"].values() if "name" in entry]
        renames = [entry["name"] for entry in proposal["ops"] if entry["type"] == "rename"]
        self.assertEqual((names, renames), ([longest], []))
        self.assertEqual([entry["feed_id"] for entry in proposal["moves"]], [self.harbor.pk])

    def test_each_team_run_is_costed_to_whoever_asked_for_it_with_the_team_and_spends_no_credits(self):
        self.plan_runs()

        with override_settings(AI_CREDITS_USAGE_BILLING=True):
            made = self.propose(self.marta)
            revised = self.reorganize(
                self.owner, "revise", proposal_id=made["id"], request="Put the harbor with the city."
            )
            self.assertEqual(revised["code"], 1, revised)
            self.run_queued()

        costs = MLLMCost.objects(feature="reorganize", user_id__in=[self.owner.pk, self.marta.pk])
        self.assertEqual(
            sorted({(cost.user_id, cost.metadata.get("team_id"), cost.billed_user_id) for cost in costs}),
            sorted([(self.marta.pk, self.team.pk, None), (self.owner.pk, self.team.pk, None)]),
        )

    def test_a_run_whose_asker_or_team_changed_before_its_task_began_ends_before_any_model_call_uncounted(
        self,
    ):
        before = self.status(self.marta)["limits"]["remaining"]
        ended = {}

        def run_after(name, user, change):
            started = self.team_propose(user)
            self.assertEqual(started["code"], 1, (name, started))
            change()
            self.run_queued()
            ended[name] = MReorganizeProposal.objects(id=started["proposal"]["id"]).scalar("status", "error")[
                0
            ]

        def lapse():
            Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)
            ended["start while lapsed"] = self.team_propose(self.owner)["reason"]

        def hand_over():
            Team.objects.filter(pk=self.team.pk).update(state_user_id=self.tomas.pk)
            ended["start while handed over"] = self.team_propose(self.owner)["reason"]

        run_after("lapsed", self.marta, lapse)
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_ACTIVE)
        run_after("handed over", self.marta, hand_over)
        Team.objects.filter(pk=self.team.pk).update(state_user_id=None)
        run_after("emptied", self.marta, lambda: self.edit(self.owner, "read_mode", read_mode="personal"))
        self.assertEqual(self.edit(self.owner, "read_mode", read_mode="shared")["code"], 1)
        run_after(
            "made a member",
            self.marta,
            lambda: self.post(
                self.owner,
                "change_role",
                team_id=self.team.pk,
                user_id=self.marta.pk,
                role=TeamMember.ROLE_MEMBER,
            ),
        )
        self.make_manager(self.tomas)
        run_after(
            "removed",
            self.tomas,
            lambda: self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk),
        )
        self.make_manager(self.rosa)
        run_after("deleted", self.rosa, lambda: User.objects.filter(pk=self.rosa.pk).delete())

        self.assertEqual(
            ended,
            {
                "start while lapsed": NOT_ALLOWED,
                "lapsed": (FAILED, TEAM_INACTIVE),
                "start while handed over": TEAM_MOVING,
                "handed over": (FAILED, TEAM_MOVING),
                "emptied": (FAILED, NOTHING_TO_ORGANIZE),
                "made a member": (FAILED, NOT_ALLOWED),
                "removed": (FAILED, NOT_ALLOWED),
                "deleted": (FAILED, NOT_ALLOWED),
            },
        )
        self.assertEqual(self.model.calls, [])
        self.assertEqual(self.status(self.marta)["limits"]["remaining"], before)

    def test_a_revision_shows_the_model_nothing_of_a_folder_shared_with_chosen_teammates_since_its_proposal(
        self,
    ):
        """A proposal waits up to seven days, and meanwhile a folder it renamed, made a folder inside and moved a site
        out of can be shared with chosen teammates, which leaves it out of the team's runs. A revision of it, asked for
        by a manager outside that folder's audience, shows the model neither the folder's name, nor the one the
        proposal gave it, nor the folder made inside it, nor a site now only in it, in any of its calls."""
        metro, city_hall = self.folder_key("Metro"), self.folder_key("City Hall")
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Transit", continues=[metro]),
                    target("t2", "City Hall", continues=[city_hall]),
                    target("t3", "Wire"),
                    target("t4", "Railways", parent="t1"),
                ]
            }
        )
        into = {
            self.harbor.pk: "t3",
            self.stale.pk: "t3",
            self.city.pk: "t2",
            self.alpha.pk: "t3",
            self.gamma.pk: "t4",
        }
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [assign(feed_id, into.get(feed_id, "t1")) for feed_id in feed_ids]}
        )
        self.model.icons = lambda folders: icon_answer(
            *[(folder["id"], "lucide", "cpu", "#1e88e5") for folder in folders]
        )
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [assign(self.harbor.pk, "t2")]}
        )
        proposal = self.propose(self.owner)["proposal"]
        made_id = self.team_status(self.owner)["proposal"]["id"]
        self.assertIn(
            ("rename", metro, "Transit"),
            [(op["type"], op["folder"], op.get("name")) for op in proposal["ops"]],
        )
        self.assertIn("Railways", [entry.get("name") for entry in proposal["folders"].values()])
        self.assertIn((self.alpha.pk, metro), [(move["feed_id"], move["from"]) for move in proposal["moves"]])
        shared = self.edit(
            self.owner, "audience", folder_id=self.metro.pk, audience="chosen", user_ids=[self.rosa.pk]
        )
        self.assertEqual(shared["code"], 1, shared)
        self.model.calls.clear()

        revised = self.reorganize(
            self.marta, "revise", proposal_id=made_id, request="Put the harbor with the city."
        )
        self.assertEqual(revised["code"], 1, revised)
        self.run_queued()

        self.assertEqual(self.team_status(self.marta)["proposal"]["status"], READY)
        self.assertTrue(self.model.revise_calls())
        only_in_metro = [self.alpha, self.gamma, self.fox, self.hush, self.beta]
        hidden = ["Metro", "Transit", "Railways", "Alpha Desk"]
        hidden += ["%s.example" % feed.feed_title for feed in only_in_metro] + [
            str(feed.pk) for feed in only_in_metro
        ]
        self.assertEqual([name for call in self.model.calls for name in hidden if name in call["text"]], [])

    def test_a_revision_offers_a_folder_that_took_an_earlier_ones_place_as_the_plain_folder_it_is(self):
        """A team's run keeps the TeamFolder each folder key stands for, and a revision takes a key for the folder the
        earlier run meant only while that same TeamFolder is at the key's path (apps/reorganize/generate.py
        same_team_keys). So when a manager moves a folder the proposal renamed and made a folder inside under one
        shared with chosen teammates, and makes a new folder with the old title in its place, the revision shows the
        model nothing the proposal meant for the folder that moved, and offers the new folder as the plain folder it
        is: no target carries it on, its sites are listed under its own title, and none of the moved folder's
        suggested sites or changes follow it."""
        metro, city_hall = self.folder_key("Metro"), self.folder_key("City Hall")
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Transit", continues=[metro]),
                    target("t2", "City Hall", continues=[city_hall]),
                    target("t3", "Wire"),
                    target("t4", "Railways", parent="t1"),
                ]
            }
        )
        into = {self.harbor.pk: "t3", self.stale.pk: "t4", self.city.pk: "t2"}
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [assign(feed_id, into.get(feed_id, "t1")) for feed_id in feed_ids]}
        )
        self.model.icons = lambda folders: icon_answer(
            *[(folder["id"], "lucide", "cpu", "#1e88e5") for folder in folders]
        )
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [assign(self.harbor.pk, "t2")]}
        )
        made = self.propose(self.owner)
        self.assertIn(
            ("rename", metro, "Transit"),
            [(op["type"], op["folder"], op.get("name")) for op in made["proposal"]["ops"]],
        )
        self.assertIn(metro, [entry["to"] for entry in made["proposal"]["adds"]])
        tips = TeamFolder.objects.get(team=self.team, title="Tips")
        moved = self.edit(self.owner, "move", folder_id=self.metro.pk, parent_id=tips.pk)
        self.assertEqual(moved["code"], 1, moved)
        created = self.edit(self.owner, "create", title="Metro")
        self.assertEqual(created["code"], 1, created)
        # apps/reorganize/test_team_proposals.py: enough active sites of its own to be offered suggested sites.
        omega, sigma, theta = (self.site(name) for name in ("omega", "sigma", "theta"))
        self.add_sites(
            TeamFolder.objects.get(team=self.team, title="Metro", parent=self.root), omega, sigma, theta
        )
        # apps/reorganize/test_team_proposals.py: the new folder holds the key the moved one had.
        self.assertEqual(self.folder_key("Metro"), metro)
        self.model.calls.clear()

        revised = self.reorganize(
            self.marta, "revise", proposal_id=made["id"], request="Put the harbor with the city."
        )
        self.assertEqual(revised["code"], 1, revised)
        self.run_queued()

        shown = self.team_status(self.marta)["proposal"]
        self.assertEqual(shown["status"], READY)
        [revise_call] = self.model.revise_calls()
        earlier = ["Transit", "Railways", "Alpha Desk"] + [
            "%s.example" % feed.feed_title
            for feed in (self.alpha, self.gamma, self.fox, self.hush, self.beta)
        ]
        self.assertEqual([name for call in self.model.calls for name in earlier if name in call["text"]], [])
        self.assertEqual(
            [entry for entry in design_in(revise_call["content"]) if metro in entry["continues"]], []
        )
        self.assertEqual(sites_in(revise_call["content"])[omega.pk], (["Metro"], ["Metro"]))
        self.assertEqual(
            [
                (section, entry["id"])
                for section in ("ops", "adds", "moves")
                for entry in shown["proposal"][section]
                if metro in (entry.get("folder"), entry.get("to"), entry.get("from"))
            ],
            [],
        )

    def test_a_team_folder_titled_newsletters_is_offered_sites_and_renamed_like_any_other(self):
        """Email newsletters stay in a person's own folders (personal_site_reason in apps/team/sites.py), so a team
        folder titled Newsletters holds ordinary sites: a team's run offers it suggested sites as any folder of its
        size, a revision renames it as the model says, and neither tells the model anything of a Newsletters folder or
        of email."""
        renamed = self.edit(self.owner, "rename", folder_id=self.metro.pk, title="Newsletters")
        self.assertEqual(renamed["code"], 1, renamed)
        newsletters, city_hall = self.folder_key("Newsletters"), self.folder_key("City Hall")
        self.model.design = lambda: answer(
            {
                "targets": [
                    target("t1", "Newsletters", continues=[newsletters]),
                    target("t2", "City Hall", continues=[city_hall]),
                ]
            }
        )
        into = {self.city.pk: "t2", self.harbor.pk: "t2", self.stale.pk: "t2"}
        self.model.assign = lambda feed_ids: answer(
            {"assignments": [assign(feed_id, into.get(feed_id, "t1")) for feed_id in feed_ids]}
        )

        def renaming_it(content):
            targets = design_in(content)
            for entry in targets:
                if entry["continues"] == [newsletters]:
                    entry["name"] = "Bulletins"
            return answer({"targets": targets, "assignments": []})

        self.model.revise = renaming_it

        made = self.propose(self.owner)
        revised = self.reorganize(
            self.marta, "revise", proposal_id=made["id"], request="Call the newsletters Bulletins."
        )
        self.assertEqual(revised["code"], 1, revised)
        self.run_queued()
        shown = self.team_status(self.marta)["proposal"]

        self.assertEqual(self.model.offered(), {newsletters: [self.brisk.pk, self.gale.pk]})
        self.assertEqual(
            sorted(entry["feed_id"] for entry in made["proposal"]["adds"]),
            sorted([self.brisk.pk, self.gale.pk]),
        )
        self.assertEqual(shown["status"], READY)
        self.assertEqual(
            [(entry["type"], entry["folder"], entry.get("name")) for entry in shown["proposal"]["ops"]],
            [("rename", newsletters, "Bulletins")],
        )
        self.assertTrue(self.model.revise_calls())
        self.assertEqual(
            [
                call["system"]
                for call in self.model.calls
                if "Newsletters folder" in call["system"] or "email" in call["system"]
            ],
            [],
        )


class Test_TeamProposalExpiry(TeamProposalMixin, TestCase):
    def test_a_ready_team_proposal_expires_seven_days_after_it_was_made_or_last_revised(self):
        proposal = self.team_proposal_on(self.owner, made=SEVEN_DAYS - datetime.timedelta(hours=1))
        self.assertEqual(self.choose(self.marta, proposal, o1=False)["code"], 1)
        # apps/reorganize/test_team_proposals.py: a revision of an older proposal, made yesterday.
        older = self.team_proposal_on(self.owner, status=REPLACED, made=SEVEN_DAYS * 2)
        revision = self.team_proposal_on(
            self.marta, started_by=self.owner.pk, revises=older.id, made=datetime.timedelta(days=1)
        )
        MReorganizeProposal.objects(id=proposal.id).update(
            set__finished_date=usage.clock() - SEVEN_DAYS - SECONDS
        )

        named = dict(proposal_id=str(proposal.id))
        refused = (
            self.reorganize(self.marta, "apply", **named)["reason"],
            self.choose(self.owner, proposal, o2=False)["reason"],
            self.reorganize(self.owner, "revise", request="Fewer folders.", **named)["reason"],
        )

        self.assertEqual(refused, (PROPOSAL_EXPIRED, PROPOSAL_EXPIRED, PROPOSAL_EXPIRED))
        proposal.reload()
        self.assertEqual(
            (proposal.status, proposal.error, proposal.decisions),
            (FAILED, PROPOSAL_EXPIRED, {"ops": {"o1": False}}),
        )
        self.assertEqual(self.choose(self.owner, revision, o1=False)["code"], 1)
        self.assertEqual(self.team_status(self.owner)["proposal"]["id"], str(revision.id))

    def test_a_revision_that_expired_is_what_the_team_status_shows_until_a_new_run_starts_and_takes_nothing(
        self,
    ):
        # apps/reorganize/test_team_proposals.py: the owner's proposal, which marta revised eight days ago.
        revised = self.team_proposal_on(self.owner, status=REPLACED, made=SEVEN_DAYS * 2)
        revision = self.team_proposal_on(
            self.marta,
            started_by=self.owner.pk,
            revises=revised.id,
            made=SEVEN_DAYS + datetime.timedelta(days=1),
        )

        shown = self.team_status(self.owner)["proposal"]

        self.assertEqual(
            (shown["id"], shown["status"], shown["error"], shown["revises"], shown["failed_revision"]),
            (str(revision.id), FAILED, PROPOSAL_EXPIRED, str(revised.id), None),
        )
        self.assertEqual((shown["made_by"]["username"], shown["revised_by"]["username"]), ("owner", "marta"))
        named = dict(proposal_id=str(revision.id))
        refused = (
            self.choose(self.marta, revision, o1=False)["reason"],
            self.reorganize(self.owner, "revise", request="Fewer folders.", **named)["reason"],
            self.reorganize(self.marta, "apply", **named)["reason"],
        )
        self.assertEqual(refused, (PROPOSAL_EXPIRED, PROPOSAL_EXPIRED, PROPOSAL_EXPIRED))
        self.assertEqual(self.queued, [])
        self.assertIsNone(self.status(self.marta)["proposal"])

        started = self.team_propose(self.owner)

        self.assertEqual(started["code"], 1, started)
        now_shown = self.team_status(self.marta)["proposal"]
        self.assertEqual((now_shown["id"], now_shown["status"]), (started["proposal"]["id"], WORKING))
        revised.reload()
        revision.reload()
        self.assertEqual(
            (revised.status, revision.status, revision.error, revision.decisions),
            (REPLACED, FAILED, PROPOSAL_EXPIRED, {}),
        )
