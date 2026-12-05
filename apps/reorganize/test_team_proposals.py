"""Reorganize with AI for a team: the team's one proposal, which its owner and managers share
(apps/reorganize/team_proposals.py), through the endpoints the Organize sites dialog calls, with scope=team where a
request names no proposal.

Ways this can fail, listed before the code, numbered as the team reorganization design numbers them:
- 5: a team's proposal is shown, found or set aside as someone's own, or someone's own as the team's, or a team
  proposal applied since makes a person's own undo refused as superseded;
- 11: a member, someone on no team or a manager of another team reads, decides on, revises, applies or undoes the
  team's proposal, or a manager is shown another team's;
- 12: two runs work at once for one team, two managers starting at the same moment included, one person has a team
  run and a run of their own working at once, or a stalled team run keeps blocking the team;
- 13: a new team run sets aside a ready proposal the request did not name, or one already being applied;
- 14: two managers' choices on different items, saved at the same moment, lose one of them;
- 16: a revision asked for by a manager who did not start the proposal is not found or refused, or its failure is not
  shown on the proposal;
- 17: an owner or manager misses a run's events or a change another made, whoever acted is told of their own change,
  or a member hears any of it;
- 18: a ready team proposal is decided on or applied more than 7 days after it was made or last revised, or one that
  expired, a revision as much as a first proposal, is not what the team's status shows until a new run starts;
- 20: a manager made a member or removed keeps reading or deciding on the proposal, or it or their choices disappear
  for the others;
- while runs only make proposals of a person's own folders: a team run reaches the model, or a team proposal is
  applied or undone by a person's own apply and undo, or any of it counts a run;
- a team with no folder, or none covered, uses up a run;
- the team status's tree is not the team's folders as the web builds a tree, or an answer names a teammate's own
  sites.

Each test drives the endpoints, with queued runs run in this process and the model replaced, as
apps/reorganize/test_teams.py does, and every event published on Redis recorded (apps/team/test_sites.py)."""

import datetime
from unittest.mock import patch

from django.test import TestCase

from apps.reorganize import usage
from apps.reorganize.apply import NOT_FOUND, TEAM_PROPOSAL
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
from apps.reorganize.tasks import GenerateReorganizeProposal
from apps.reorganize.team_proposals import EXPIRED, PROPOSAL_WAITING
from apps.reorganize.team_scope import (
    LEFT_OUT_AUDIENCE,
    LEFT_OUT_READ_MODE,
    NOT_ALLOWED,
)
from apps.reorganize.test_apply import op
from apps.reorganize.test_team_runs import TeamRunMixin, places_naming
from apps.team.models import TeamFolder, TeamMember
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
    def test_a_team_run_ends_before_any_model_call_and_no_persons_apply_or_undo_acts_on_a_team_proposal(self):
        before = self.status(self.owner)["limits"]

        started = self.team_propose(self.owner)
        self.assertEqual(started["code"], 1, started)
        self.assertEqual(
            (started["proposal"]["status"], started["proposal"]["made_by"]["username"]), (WORKING, "owner")
        )
        self.run_queued()

        failed = self.team_status(self.owner)["proposal"]
        self.assertEqual(
            (failed["id"], failed["status"], failed["error"]),
            (started["proposal"]["id"], FAILED, TEAM_PROPOSAL),
        )
        self.assertEqual(self.model.calls, [])
        after = self.status(self.owner)["limits"]
        self.assertEqual((after["remaining"], after["running"]), (before["remaining"], False))

        # apps/reorganize/test_team_proposals.py: a ready and an applied team proposal the owner started, whose
        # renames the owner's own apply could carry out on the owner's own folders.
        own_folders, folder_state = self.own_folders_of(self.owner), self.folder_state()
        ready = self.team_proposal_on(self.owner)
        applied = self.team_proposal_on(
            self.owner, status=APPLIED, applied_date=usage.clock(), undo={"folders": json.encode([])}
        )

        refused = (
            self.reorganize(self.owner, "apply", proposal_id=str(ready.id))["reason"],
            self.reorganize(self.owner, "undo", proposal_id=str(applied.id))["reason"],
        )

        self.assertEqual(refused, (TEAM_PROPOSAL, TEAM_PROPOSAL))
        ready.reload()
        applied.reload()
        self.assertEqual((ready.status, applied.status), (READY, APPLIED))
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
            sorted([(self.marta.pk, FAILED, usage.STALLED), (self.owner.pk, WORKING, None)]),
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

    def test_any_manager_revises_the_teams_proposal_whoever_started_it(self):
        proposal = self.team_proposal_on(self.owner)

        revised = self.reorganize(
            self.marta, "revise", proposal_id=str(proposal.id), request="Fewer folders."
        )

        self.assertEqual(revised["code"], 1, revised)
        revision = revised["proposal"]
        self.assertEqual(
            (revision["revises"], revision["made_by"]["username"], revision["revised_by"]["username"]),
            (str(proposal.id), "owner", "marta"),
        )
        # apps/reorganize/test_team_proposals.py: the run finds the proposal it revises, then ends as every team run
        # does here, which leaves the proposal ready and names the failed revision on it.
        self.run_queued()
        shown = self.team_status(self.owner)["proposal"]
        failed = shown["failed_revision"]
        self.assertEqual(
            (shown["id"], shown["status"], failed["id"], failed["error"], failed["request"]),
            (str(proposal.id), READY, revision["id"], TEAM_PROPOSAL, "Fewer folders."),
        )


class Test_TeamProposalEvents(TeamProposalMixin, TestCase):
    def test_the_teams_other_owners_and_managers_hear_of_each_run_and_change_and_members_hear_nothing(self):
        self.make_manager(self.tomas)
        self.heard()
        managers = ("owner", "marta", "tomas")

        def run_events(proposal_id, to=managers):
            return [(name, kind, proposal_id, None) for kind in ("start", "error") for name in to]

        started = self.team_propose(self.owner)
        self.run_queued()
        first_run = started["proposal"]["id"]
        self.assertEqual(self.heard(), run_events(first_run))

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
        self.assertEqual(revision_ran, run_events(revision_id))
        self.assertEqual(set_aside["code"], 1, set_aside)
        self.assertEqual(
            set_aside_heard,
            [("owner", "changed", proposal_id, "tomas"), ("marta", "changed", proposal_id, "tomas")],
        )
        self.assertEqual(
            expired,
            [("owner", "changed", str(expiring.id), None), ("tomas", "changed", str(expiring.id), None)],
        )
        self.assertEqual(self.heard(), run_events(after_demotion["proposal"]["id"], to=("owner", "tomas")))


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

        self.assertEqual(refused, (EXPIRED, EXPIRED, EXPIRED))
        proposal.reload()
        self.assertEqual(
            (proposal.status, proposal.error, proposal.decisions), (FAILED, EXPIRED, {"ops": {"o1": False}})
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
            (str(revision.id), FAILED, EXPIRED, str(revised.id), None),
        )
        self.assertEqual((shown["made_by"]["username"], shown["revised_by"]["username"]), ("owner", "marta"))
        named = dict(proposal_id=str(revision.id))
        refused = (
            self.choose(self.marta, revision, o1=False)["reason"],
            self.reorganize(self.owner, "revise", request="Fewer folders.", **named)["reason"],
            self.reorganize(self.marta, "apply", **named)["reason"],
        )
        self.assertEqual(refused, (EXPIRED, EXPIRED, EXPIRED))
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
            (REPLACED, FAILED, EXPIRED, {}),
        )
