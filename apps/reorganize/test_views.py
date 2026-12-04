"""Tests for apps/reorganize/views.py, the endpoints the Organize sites dialog calls, and for the
revisions apps/reorganize/tasks.py makes through them.

Every test drives the endpoints with Django's test client. As in apps/reorganize/test_tasks.py, the
model is replaced at call_model() in apps/reorganize/generate.py and queued runs are run in this
process, so the real generate_proposal(), apply and undo run behind every response.
"""

import datetime
import json
import re
from unittest.mock import Mock, patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import DatabaseError
from django.test import TestCase, override_settings
from mongoengine.queryset.queryset import QuerySet
from pymongo.errors import ServerSelectionTimeoutError

from apps.monitor.models import MLLMCost
from apps.profile.models import Profile
from apps.reader.models import MFolderIcon, UserSubscription, UserSubscriptionFolders
from apps.reorganize import apply, generate, intents, rollout, sites, tasks, usage
from apps.reorganize.models import (
    FAILED,
    MReorganizeLocks,
    MReorganizePromptDay,
    MReorganizeProposal,
)
from apps.reorganize.tasks import GenerateReorganizeProposal
from apps.reorganize.test_derive import assign, homes, moves_of, target
from apps.reorganize.test_generate import (
    COOKING,
    LETTERS,
    TECH,
    DiscoverIndexMixin,
    FakeModel,
    answer,
    declined,
    design_in,
    folders_in,
    sites_in,
)
from apps.rss_feeds.models import Feed, MStory
from apps.statistics.models import MStatistics

# The dev server shares this Redis and MongoDB, so test sites take ids far above any local feed and
# apart from the ids other test modules use.
FIRST_FEED_ID = 2_000_300_000
# The sites the growth prompt's readers follow (Test_OrganizePrompt).
PROMPT_FEED_ID = 2_000_390_000

NO_DECISIONS = {"ops": {}, "moves": {}, "dead": {}, "adds": {}, "icons": {}}

# The keys of the model's raw answer and of a proposal's undo snapshot.
PRIVATE_KEYS = {
    "answer",
    "targets",
    "assignments",
    "undo",
    "carried",
    "muted_feed_ids",
    "added_subscription_ids",
}


def move_id(summary, feed_id):
    return next(entry["id"] for entry in summary["proposal"]["moves"] if entry["feed_id"] == feed_id)


def op_id(summary, op_type):
    return next(entry["id"] for entry in summary["proposal"]["ops"] if entry["type"] == op_type)


def all_keys(value):
    """Every dict key anywhere inside a decoded JSON value."""
    if isinstance(value, dict):
        return set(value).union(*(all_keys(item) for item in value.values()))
    if isinstance(value, list):
        return set().union(*(all_keys(item) for item in value))
    return set()


@override_settings(ANTHROPIC_API_KEY="sk-ant-test-" + "k" * 24)
class ViewsTestCase(TestCase):
    def setUp(self):
        self.user = self.make_user("reorganize_views_test")
        self.set_plan(self.user, archive=True)
        self.client.force_login(self.user)
        # Sessions live in the Redis the dev server shares, and logging out deletes this one.
        self.addCleanup(self.client.logout)

        self.next_feed_id = FIRST_FEED_ID
        self.gadgets = self.add_site("Gadget Blog")
        self.phones = self.add_site("Phones Weekly")
        self.laptops = self.add_site("Laptop News")
        self.notes = self.add_site("Field Notes")
        self.set_tree([{"Tech": [self.gadgets, self.phones, self.laptops]}, {"Sorted": [self.notes]}])

        # Gadget Blog moves to Sorted, and Phones Weekly to a new Handsets folder.
        self.targets = [
            target("t1", "Tech", continues=["e0"]),
            target("t2", "Sorted", continues=["e1"]),
            target("t3", "Handsets"),
        ]
        self.assignments = [assign(self.gadgets, "t2"), assign(self.phones, "t3")]
        # A revision keeps the design it is shown and moves these sites, or with none, makes a change of
        # its own (changing_revision).
        self.revision_moves = []
        self.model = FakeModel(
            design=lambda: answer({"targets": self.targets}),
            assign=lambda feed_ids: answer(
                {"assignments": [entry for entry in self.assignments if entry["feed_id"] in feed_ids]}
            ),
            revise=self.changing_revision,
        )
        model_call = patch.object(generate, "call_model", self.model)
        model_call.start()
        self.addCleanup(model_call.stop)

        # Queued runs wait here until the test runs them in this process.
        self.queued = []
        queue = patch.object(
            GenerateReorganizeProposal,
            "apply_async",
            side_effect=lambda kwargs=None, **options: self.queued.append(kwargs),
        )
        queue.start()
        self.addCleanup(queue.stop)

        # Cost records land in the shared analytics database, so each test removes the ones it made.
        # The per-day cost counters in Redis are shared with the dev server and are left alone.
        counters = patch("apps.statistics.rllm_costs.RLLMCosts.record")
        counters.start()
        self.addCleanup(counters.stop)
        self.costs_before = set(self.cost_records().scalar("id"))
        self.addCleanup(self.delete_new_cost_records)

    def changing_revision(self, content):
        """A revise answer that keeps the design it is shown and moves the sites in revision_moves.
        With none, it moves Field Notes into Handsets, or back to Sorted when the proposal already puts
        it there (for a tidy proposal, the phone blog into Sorted or back to Tech), so that each revision
        changes the proposal it revises, as one that changes nothing fails."""
        moves = self.revision_moves
        if not moves:
            shown = sites_in(content)
            if design_in(content):
                moved = "Handsets" in shown[self.notes][1]
                moves = [assign(self.notes, "t2" if moved else "t3")]
            else:
                moved = "Sorted" in shown[self.phones][1]
                moves = [assign(self.phones, "e0" if moved else "e1")]
        return answer({"targets": design_in(content), "assignments": moves})

    def make_user(self, username):
        user = User.objects.create_user(username=username, password="test")
        for model in (MReorganizeProposal, MReorganizeLocks):
            model.objects(user_id=user.pk).delete()
            self.addCleanup(model.objects(user_id=user.pk).delete)
        return user

    def set_plan(self, user, archive):
        Profile.objects.filter(user=user).update(
            is_premium=archive, is_archive=archive, is_pro=False, timezone="America/New_York"
        )
        if user.pk == self.user.pk:
            self.user = User.objects.get(pk=user.pk)

    def cost_records(self):
        return MLLMCost.objects(user_id=self.user.pk, feature="reorganize")

    def delete_new_cost_records(self):
        for record in self.cost_records():
            if record.id not in self.costs_before:
                record.delete()

    def add_site(self, title):
        feed_id = self.next_feed_id
        self.next_feed_id += 1
        feed = Feed.objects.create(
            pk=feed_id,
            feed_address="https://site-%s.example.com/rss" % feed_id,
            feed_link="https://site-%s.example.com/" % feed_id,
            feed_title=title,
        )
        UserSubscription.objects.create(user=self.user, feed=feed, active=True)
        return feed_id

    def set_tree(self, folders):
        UserSubscriptionFolders.objects.update_or_create(
            user=self.user, defaults={"folders": json.dumps(folders)}
        )

    def tree(self):
        return json.loads(UserSubscriptionFolders.objects.get(user=self.user).folders)

    def at(self, moment):
        """Run the limits at `moment`, a naive UTC time."""
        return patch.object(usage, "clock", lambda: moment)

    def status(self):
        return self.client.get("/reorganize/status").json()

    def post(self, endpoint, **data):
        return self.client.post("/reorganize/%s" % endpoint, data).json()

    def decide(self, proposal_id, changes):
        return self.post("decisions", proposal_id=proposal_id, decisions=json.dumps(changes))

    def run_queued(self):
        """Run every queued run in this process, oldest first."""
        while self.queued:
            GenerateReorganizeProposal.apply(kwargs=self.queued.pop(0), throw=True)

    def propose_ready(self, level="reorganize"):
        """Start a proposal, run it, and return the summary status gives for it."""
        started = self.post("propose", level=level)
        self.assertEqual(started["code"], 1, started)
        self.run_queued()
        current = self.status()["proposal"]
        self.assertEqual((current["id"], current["status"]), (started["proposal"]["id"], "ready"))
        return current

    def revise_ready(self, proposal_id, request):
        """Revise a proposal, run the revision, and return the summary status gives for it."""
        started = self.post("revise", proposal_id=proposal_id, request=request)
        self.assertEqual(started["code"], 1, started)
        self.run_queued()
        current = self.status()["proposal"]
        self.assertEqual(
            (current["id"], current["status"], current["revises"]),
            (started["proposal"]["id"], "ready", proposal_id),
        )
        return current

    def stored(self, summary):
        return MReorganizeProposal.objects.get(id=summary["id"])

    def proposal_count(self, user=None):
        return MReorganizeProposal.objects(user_id=(user or self.user).pk).count()


class Test_SignedOut(ViewsTestCase):
    def test_every_endpoint_refuses_a_signed_out_request_and_changes_nothing(self):
        proposal = self.propose_ready()
        tree = self.tree()
        changes = json.dumps({"moves": {move_id(proposal, self.gadgets): {"arrive": False}}})
        self.client.logout()

        for method, endpoint, data in (
            ("get", "status", {}),
            ("post", "locks", {"keep": '[["Tech"]]', "skip": "[]"}),
            ("post", "propose", {"level": "fresh"}),
            ("post", "decisions", {"proposal_id": proposal["id"], "decisions": changes}),
            ("post", "revise", {"proposal_id": proposal["id"], "request": "Fewer folders."}),
            ("post", "apply", {"proposal_id": proposal["id"]}),
            ("post", "undo", {"proposal_id": proposal["id"]}),
        ):
            response = getattr(self.client, method)("/reorganize/%s" % endpoint, data)
            self.assertEqual(response.status_code, 403, endpoint)

        self.assertEqual((self.queued, self.proposal_count()), ([], 1))
        stored = self.stored(proposal)
        self.assertEqual((stored.status, stored.decisions), ("ready", {}))
        self.assertEqual(MReorganizeLocks.objects(user_id=self.user.pk).count(), 0)
        self.assertEqual(self.tree(), tree)


class Test_Status(ViewsTestCase):
    def test_a_new_user_has_no_proposal_empty_locks_and_their_limits(self):
        self.set_plan(self.user, archive=False)

        status = self.status()

        self.assertEqual(status["code"], 1)
        self.assertIsNone(status["proposal"])
        self.assertEqual(status["locks"], {"keep": [], "skip": []})
        limits = status["limits"]
        self.assertFalse(limits["can_apply"])
        self.assertFalse(limits["running"])
        self.assertEqual(limits["remaining"], limits["limit"])
        self.assertGreater(limits["remaining"], 0)

    def test_folders_are_listed_in_the_order_of_the_readers_language(self):
        # English reads Ł as an accented L, so Łódź comes before Lublin; Polish puts Ł after L.
        self.set_tree([{"Lublin": []}, {"Łódź": []}])

        names = {}
        for language in ("en", "pl"):
            setup = self.client.get("/reorganize/status", HTTP_ACCEPT_LANGUAGE=language).json()["setup"]
            names[language] = [row["name"] for row in setup["folders"]]

        self.assertEqual(names, {"en": ["Łódź", "Lublin"], "pl": ["Lublin", "Łódź"]})

    def test_a_number_ends_at_punctuation_the_readers_language_ignores(self):
        # Thai ignores the hyphen, but "1-2" is still the numbers 1 and 2, so it comes before "3".
        self.set_tree([{"3": []}, {"1-2": []}])

        setup = self.client.get("/reorganize/status", HTTP_ACCEPT_LANGUAGE="th").json()["setup"]

        self.assertEqual([row["name"] for row in setup["folders"]], ["1-2", "3"])


class Test_Propose(ViewsTestCase):
    def test_a_run_shows_its_progress_while_it_works_and_its_proposal_once_ready(self):
        seen_while_working = []
        save_progress = tasks._Run.progress

        def progress_then_look(run, step, done, total):
            # The model calls run in worker threads, whose database connections cannot see this
            # test's data, so the dialog's view is fetched from the run's own thread as it reports.
            save_progress(run, step, done, total)
            if step == "design":
                seen_while_working.append(self.status()["proposal"])

        self.model.design = lambda: answer({"targets": self.targets})

        started = self.client.post(
            "/reorganize/propose",
            {"level": "reorganize", "find_dead": "false", "instructions": "Keep it short"},
            HTTP_ACCEPT_LANGUAGE="de",
        ).json()

        self.assertEqual((started["code"], started["proposal"]["status"]), (1, "working"))
        self.assertTrue(started["limits"]["running"])
        self.assertEqual(self.status()["proposal"]["id"], started["proposal"]["id"])

        with patch.object(tasks._Run, "progress", progress_then_look):
            self.run_queued()

        working = seen_while_working[0]
        self.assertEqual((working["id"], working["status"]), (started["proposal"]["id"], "working"))
        self.assertGreaterEqual(working["progress"]["done"], 1)
        self.assertLess(working["progress"]["done"], working["progress"]["total"])
        # The apps list the steps as the web's progress screen does: the four sites are read and the
        # design sketched, and the sites are being sorted.
        self.assertEqual(
            [(step["step"], step["count"], step["state"]) for step in working["progress_steps"][:4]],
            [
                ("reading", 4, "done"),
                ("sketching", None, "done"),
                ("sorting", None, "current"),
                ("icons", None, "pending"),
            ],
        )
        self.assertNotIn("review", working)
        current = self.status()["proposal"]
        self.assertEqual((current["id"], current["status"]), (started["proposal"]["id"], "ready"))
        self.assertNotIn("progress_steps", current)
        self.assertEqual(current["decisions"], NO_DECISIONS)
        self.assertEqual(
            sorted(entry["feed_id"] for entry in current["proposal"]["moves"]),
            sorted([self.gadgets, self.phones]),
        )
        self.assertEqual(current["sites"], 4)
        self.assertEqual(self.stored(current).language, "de")

    def test_a_second_start_while_one_works_is_refused_with_the_limits(self):
        self.assertEqual(self.post("propose", level="reorganize")["code"], 1)

        refused = self.post("propose", level="fresh")

        self.assertEqual((refused["code"], refused["reason"]), (-1, "already_running"))
        self.assertTrue(refused["limits"]["running"])
        self.assertEqual((self.proposal_count(), len(self.queued)), (1, 1))


class Test_Locks(ViewsTestCase):
    def test_locks_are_saved_and_paths_that_name_no_folder_are_dropped(self):
        saved = self.post("locks", keep='[["Tech"]]', skip='[["Sorted"], ["Nowhere"], ["Tech", "Nested"]]')

        expected = {"keep": [["Tech"]], "skip": [["Sorted"]]}
        self.assertEqual((saved["code"], saved["locks"]), (1, expected))
        self.assertEqual(self.status()["locks"], expected)

    def test_a_malformed_path_is_refused_and_nothing_is_saved(self):
        self.post("locks", keep='[["Tech"]]', skip="[]")

        for malformed in ('[["Tech", ""]]', '[["Tech", 3]]', '["Tech"]', "[[]]", '{"Tech": []}', "not json"):
            refused = self.post("locks", keep="[]", skip=malformed)
            self.assertEqual((refused["code"], refused["reason"]), (-1, "invalid_locks"), malformed)

        self.assertEqual(self.status()["locks"], {"keep": [["Tech"]], "skip": []})

    def test_locks_sent_with_a_proposal_answer_with_its_review_under_them(self):
        proposal = self.propose_ready()
        gadgets_move, phones_move = move_id(proposal, self.gadgets), move_id(proposal, self.phones)

        # A "keep" lock an earlier version of the dialog saved locks a folder just as "skip" does.
        for kind in ("skip", "keep"):
            with self.subTest(kind=kind):
                saved = self.post(
                    "locks",
                    keep='[["Tech"]]' if kind == "keep" else "[]",
                    skip='[["Tech"]]' if kind == "skip" else "[]",
                    proposal_id=proposal["id"],
                )

                moves = {entry["id"]: entry for entry in saved["review"]["moves"]}
                self.assertEqual(
                    (moves[gadgets_move]["offered"], moves[phones_move]["offered"]), (False, False)
                )
                [tech_card] = [card for card in saved["review"]["cards"] if card["folder_id"] == '["Tech"]']
                self.assertEqual(tech_card["note"], {"code": "skip_locked"})
                tech_row = next(row for row in saved["setup"]["folders"] if row["path"] == ["Tech"])
                self.assertEqual(tech_row["lock"], "own")
                self.assertEqual((saved["setup"]["sites_sent"], saved["setup"]["total_sites"]), (1, 4))
                self.assertEqual(self.status()["proposal"]["review"], saved["review"])

        # Without the proposal, as the setup screen saves them, the answer has no review.
        self.assertIsNone(self.post("locks", keep="[]", skip="[]")["review"])


class Test_Decisions(ViewsTestCase):
    def test_partial_updates_accumulate_null_clears_and_unusable_changes_are_dropped(self):
        proposal = self.propose_ready()
        gadgets_move, phones_move = move_id(proposal, self.gadgets), move_id(proposal, self.phones)
        create = op_id(proposal, "create")

        self.decide(proposal["id"], {"moves": {gadgets_move: {"arrive": True}}})
        second = self.decide(
            proposal["id"], {"moves": {gadgets_move: {"leave": False}, phones_move: {"arrive": False}}}
        )
        self.assertEqual(
            second["decisions"]["moves"],
            {gadgets_move: {"arrive": True, "leave": False}, phones_move: {"arrive": False}},
        )

        third = self.decide(
            proposal["id"],
            {
                "moves": {
                    gadgets_move: {"arrive": None},
                    "m99": {"arrive": False},
                    phones_move: {"leave": "no"},
                },
                "ops": {create: False},
                "dead": {"d1": "mute"},
            },
        )

        expected = {
            "ops": {create: False},
            "moves": {gadgets_move: {"leave": False}, phones_move: {"arrive": False}},
            "dead": {},
            "adds": {},
            "icons": {},
        }
        self.assertEqual((third["code"], third["decisions"]), (1, expected))
        self.assertEqual(self.status()["proposal"]["decisions"], expected)

    def test_a_decision_saved_while_another_request_saves_one_is_kept(self):
        proposal = self.propose_ready()
        gadgets_move, phones_move = move_id(proposal, self.gadgets), move_id(proposal, self.phones)
        save = MReorganizeProposal.change_decisions
        racing = [True]

        def another_request_saves_first(*args):
            if racing:
                racing.clear()
                self.decide(proposal["id"], {"moves": {phones_move: {"arrive": False}}})
            return save(*args)

        with patch.object(MReorganizeProposal, "change_decisions", side_effect=another_request_saves_first):
            saved = self.decide(proposal["id"], {"moves": {gadgets_move: {"leave": False}}})

        expected = {gadgets_move: {"leave": False}, phones_move: {"arrive": False}}
        self.assertEqual(saved["decisions"]["moves"], expected)
        self.assertEqual(self.status()["proposal"]["decisions"]["moves"], expected)

    def test_intents_answer_with_the_review_of_what_is_saved_when_another_request_saved_meanwhile(self):
        proposal = self.propose_ready()
        gadgets_move, phones_move = move_id(proposal, self.gadgets), move_id(proposal, self.phones)
        save = MReorganizeProposal.change_decisions
        racing = [True]

        def another_request_saves_first(*args, **kwargs):
            if racing:
                racing.clear()
                self.decide(proposal["id"], {"moves": {phones_move: {"arrive": False}}})
            return save(*args, **kwargs)

        with patch.object(MReorganizeProposal, "change_decisions", side_effect=another_request_saves_first):
            answer = self.post(
                "decisions",
                proposal_id=proposal["id"],
                actions=json.dumps([{"do": "toggle_move", "id": gadgets_move}]),
            )

        turned_down = {entry["id"]: entry["turned_down"] for entry in answer["review"]["moves"]}
        self.assertEqual((turned_down[gadgets_move], turned_down[phones_move]), (True, True))
        self.assertEqual(answer["review"], self.status()["proposal"]["review"])

    def test_a_decision_is_refused_once_an_apply_has_claimed_the_proposal(self):
        proposal = self.propose_ready()
        save = MReorganizeProposal.change_decisions

        def an_apply_claims_it_first(*args):
            MReorganizeProposal.objects(id=proposal["id"]).update_one(set__status="applying")
            return save(*args)

        with patch.object(MReorganizeProposal, "change_decisions", side_effect=an_apply_claims_it_first):
            refused = self.post(
                "decisions",
                proposal_id=proposal["id"],
                decisions=json.dumps({"moves": {move_id(proposal, self.gadgets): {"arrive": False}}}),
                site_amount="none",
            )

        self.assertEqual((refused["code"], refused.get("reason")), (-1, "already_applied"))
        self.assertEqual((self.stored(proposal).decisions, self.stored(proposal).site_amount), ({}, "some"))

    def test_a_level_and_decisions_are_saved_together_or_not_at_all(self):
        # An apply claims the proposal right after the request's first write to it, so a level saved
        # apart from the decisions would miss it.
        proposal = self.propose_ready()
        update_one = QuerySet.update_one
        claimed = []

        def claimed_after_the_first_write(queryset, *args, **kwargs):
            changed = update_one(queryset, *args, **kwargs)
            if not claimed:
                claimed.append(True)
                MReorganizeProposal.objects(id=proposal["id"]).update(set__status="applying")
            return changed

        move = move_id(proposal, self.gadgets)
        with patch.object(QuerySet, "update_one", autospec=True, side_effect=claimed_after_the_first_write):
            self.post(
                "decisions",
                proposal_id=proposal["id"],
                decisions=json.dumps({"moves": {move: {"arrive": False}}}),
                site_amount="none",
            )

        stored = self.stored(proposal)
        self.assertEqual(
            (stored.decisions.get("moves"), stored.site_amount), ({move: {"arrive": False}}, "none")
        )

    def test_intents_apply_in_order_each_on_what_the_ones_before_left_and_save_together(self):
        proposal = self.propose_ready()
        gadgets_move, phones_move = move_id(proposal, self.gadgets), move_id(proposal, self.phones)
        create = op_id(proposal, "create")

        # Turning down the new Handsets folder turns down the phone blog's move into it, and bringing
        # that move back makes the folder again. An intent naming a move the proposal lacks does
        # nothing, and the rest still apply.
        answer = self.post(
            "decisions",
            proposal_id=proposal["id"],
            actions=json.dumps(
                [
                    {"do": "toggle_op", "id": create},
                    {"do": "route", "id": phones_move, "value": "move"},
                    {"do": "toggle_move", "id": "m404"},
                    {"do": "toggle_move", "id": gadgets_move},
                ]
            ),
        )

        expected = dict(NO_DECISIONS, moves={gadgets_move: {"arrive": False}})
        self.assertEqual((answer["code"], answer["decisions"]), (1, expected))
        moves = {entry["id"]: entry for entry in answer["review"]["moves"]}
        self.assertEqual((moves[gadgets_move]["turned_down"], moves[phones_move]["happens"]), (True, True))
        self.assertEqual(self.status()["proposal"]["decisions"], expected)
        self.assertEqual(self.status()["proposal"]["review"], answer["review"])

    def test_a_list_that_isnt_intents_is_refused_with_the_review_as_saved(self):
        proposal = self.propose_ready()
        gadgets_move = move_id(proposal, self.gadgets)
        # The form earlier web builds send answers with the review too.
        decided = self.decide(proposal["id"], {"moves": {gadgets_move: {"arrive": False}}})
        [gadgets] = [entry for entry in decided["review"]["moves"] if entry["id"] == gadgets_move]
        self.assertTrue(gadgets["turned_down"])

        for malformed in (
            "not json",
            '{"do": "toggle_move", "id": "m1"}',
            '[{"do": "fly"}]',
            '[{"do": "toggle_move"}]',
            '[{"do": "route", "id": "m1", "value": "sideways"}]',
            '[{"do": ["toggle_move"], "id": "m1"}]',
            json.dumps([{"do": "toggle_move", "id": gadgets_move}] * (intents.MAX_ACTIONS + 1)),
        ):
            refused = self.post("decisions", proposal_id=proposal["id"], actions=malformed)
            self.assertEqual((refused["code"], refused["reason"]), (-1, "invalid_decisions"), malformed)
            self.assertEqual(refused["review"], decided["review"], malformed)

        self.assertEqual(self.status()["proposal"]["decisions"], decided["decisions"])

    def test_a_dead_site_kept_by_hand_reads_so_in_later_requests_until_its_group_is_set(self):
        # Field Notes has never had a story and its feed is years old, so the proposal finds it dead.
        Feed.objects.filter(pk=self.notes).update(
            creation=datetime.date(2020, 1, 1), last_story_date=datetime.datetime.utcnow()
        )
        self.post("propose", level="reorganize", find_dead="true")
        self.run_queued()
        proposal = self.status()["proposal"]
        [dead] = proposal["review"]["dead"]
        self.assertNotEqual(dead["action"], "keep")

        def kept_by_hand(summary):
            [entry] = summary["review"]["dead"]
            return entry["action"], entry["kept_by_hand"]

        # Kept with its own control, the only site of its group reads as kept by hand, which the
        # decisions alone can't tell from the group's Keep.
        kept = self.post(
            "decisions",
            proposal_id=proposal["id"],
            actions=json.dumps([{"do": "dead", "id": dead["id"], "value": "keep"}]),
        )
        self.assertEqual(kept_by_hand(kept), ("keep", True))
        self.assertEqual(kept_by_hand(self.status()["proposal"]), ("keep", True))

        self.post(
            "decisions",
            proposal_id=proposal["id"],
            actions=json.dumps([{"do": "dead_group", "group": dead["group"], "value": "keep"}]),
        )

        self.assertEqual(kept_by_hand(self.status()["proposal"]), ("keep", False))

    def test_two_requests_keeping_different_dead_sites_by_hand_both_keep_theirs(self):
        # Field Notes and Laptop News have never had a story and their feeds are years old, so the
        # proposal finds both dead.
        Feed.objects.filter(pk__in=[self.notes, self.laptops]).update(
            creation=datetime.date(2020, 1, 1), last_story_date=datetime.datetime.utcnow()
        )
        self.post("propose", level="reorganize", find_dead="true")
        self.run_queued()
        proposal = self.status()["proposal"]
        first, second = proposal["review"]["dead"]
        save = MReorganizeProposal.change_decisions
        racing = [True]

        def keep_by_hand(dead):
            return self.post(
                "decisions",
                proposal_id=proposal["id"],
                actions=json.dumps([{"do": "dead", "id": dead["id"], "value": "keep"}]),
            )

        def another_request_keeps_the_other_site_first(*args, **kwargs):
            if racing:
                racing.clear()
                keep_by_hand(second)
            return save(*args, **kwargs)

        with patch.object(
            MReorganizeProposal, "change_decisions", side_effect=another_request_keeps_the_other_site_first
        ):
            answer = keep_by_hand(first)

        for summary in (answer, self.status()["proposal"]):
            kept = {
                entry["id"]: (entry["action"], entry["kept_by_hand"]) for entry in summary["review"]["dead"]
            }
            self.assertEqual(kept, {first["id"]: ("keep", True), second["id"]: ("keep", True)})

    def test_decisions_are_refused_while_the_proposal_is_working(self):
        started = self.post("propose", level="reorganize")["proposal"]

        refused = self.decide(started["id"], {"ops": {"op1": False}})

        self.assertEqual((refused["code"], refused["reason"]), (-1, "not_ready"))
        self.run_queued()
        self.assertEqual(self.status()["proposal"]["decisions"], NO_DECISIONS)


class Test_ApplyAndUndo(ViewsTestCase):
    def test_applying_changes_the_folders_as_the_decisions_say(self):
        proposal = self.propose_ready()
        self.decide(proposal["id"], {"moves": {move_id(proposal, self.phones): {"arrive": False}}})

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(applied["code"], 1)
        after = [{"Tech": [self.phones, self.laptops]}, {"Sorted": [self.notes, self.gadgets]}]
        self.assertEqual(self.tree(), after)
        self.assertEqual(applied["folders"], after)
        summary = applied["proposal"]
        self.assertEqual(
            (summary["status"], summary["result"]["moved"], summary["can_undo"]), ("applied", 1, True)
        )
        self.assertEqual((summary["applied"]["lines"]["moved"], summary["applied"]["skipped"]), (1, []))
        self.assertTrue(applied["limits"]["can_apply"])
        self.assertEqual(self.status()["proposal"]["status"], "applied")

    def test_the_applied_screen_names_each_change_that_couldnt_be_made(self):
        proposal = self.propose_ready()
        gadgets_move = move_id(proposal, self.gadgets)
        # Since the proposal was made, the reader filed Gadget Blog in Sorted by hand.
        self.set_tree([{"Tech": [self.phones, self.laptops]}, {"Sorted": [self.notes, self.gadgets]}])

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(
            applied["proposal"]["applied"]["skipped"],
            [
                {
                    "id": gadgets_move,
                    "what": "move",
                    "names": {"site": "Gadget Blog", "folder": "Sorted"},
                    "reason": "feed_not_in_folder",
                }
            ],
        )
        self.assertEqual(self.status()["proposal"]["applied"], applied["proposal"]["applied"])

    def test_applying_needs_premium_archive_and_leaves_the_folders(self):
        self.set_plan(self.user, archive=False)
        proposal = self.propose_ready()
        tree = self.tree()

        refused = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual((refused["code"], refused["reason"]), (-1, "archive_required"))
        self.assertEqual(self.tree(), tree)
        self.assertEqual(self.status()["proposal"]["status"], "ready")

    def test_undo_puts_the_folders_back(self):
        before = self.tree()
        proposal = self.propose_ready()
        setup_before = self.status()["setup"]
        applied = self.post("apply", proposal_id=proposal["id"])
        self.assertNotEqual(self.tree(), before)
        # Start over on the applied screen leads to the setup screen, which shows the folders as the
        # apply left them.
        self.assertEqual(applied["setup"], self.status()["setup"])
        self.assertNotEqual(applied["setup"], setup_before)

        undone = self.post("undo", proposal_id=proposal["id"])

        self.assertEqual(undone["code"], 1)
        self.assertEqual(self.tree(), before)
        self.assertEqual((undone["proposal"]["status"], undone["proposal"]["can_undo"]), ("undone", False))
        # An undo leads to the setup screen too.
        self.assertEqual(undone["setup"], setup_before)


class Test_OtherUsers(ViewsTestCase):
    def test_another_users_proposal_a_malformed_id_and_a_missing_id_are_all_not_found(self):
        applied = self.propose_ready()
        self.post("apply", proposal_id=applied["id"])
        self.assignments = [assign(self.laptops, "t2")]
        ready = self.propose_ready()
        tree = self.tree()

        intruder = self.make_user("reorganize_views_other")
        self.set_plan(intruder, archive=True)
        self.client.force_login(intruder)
        changes = json.dumps({"moves": {move_id(ready, self.laptops): {"arrive": False}}})
        for endpoint, proposal_id, data in (
            ("decisions", ready["id"], {"decisions": changes}),
            ("revise", ready["id"], {"request": "Fewer folders."}),
            ("apply", ready["id"], {}),
            ("undo", applied["id"], {}),
        ):
            for given in (
                {"proposal_id": proposal_id},
                {"proposal_id": "not-an-id"},
                {"proposal_id": ""},
                {},
            ):
                refused = self.post(endpoint, **given, **data)
                self.assertEqual((refused["code"], refused["reason"]), (-1, "not_found"), (endpoint, given))

        self.client.force_login(self.user)
        self.assertEqual((self.proposal_count(), self.proposal_count(intruder), self.queued), (2, 0, []))
        self.assertEqual((self.stored(applied).status, self.stored(ready).status), ("applied", "ready"))
        self.assertEqual(self.status()["proposal"]["decisions"], NO_DECISIONS)
        self.assertEqual(self.tree(), tree)


class Test_SuggestedSites(DiscoverIndexMixin, ViewsTestCase):
    def setUp(self):
        super().setUp()
        # Every site stays in Tech, which holds three sites near the same subject.
        self.assignments = []
        for feed_id in (self.gadgets, self.phones, self.laptops):
            self.index_feed(feed_id, "Tech site", self.topic(TECH))
        self.suggested = self.next_feed_id
        self.next_feed_id += 1
        Feed.objects.create(
            pk=self.suggested,
            feed_address="https://www.arstechnica.com/rss",
            feed_link="https://www.arstechnica.com/",
            feed_title="Ars Technica",
            num_subscribers=40,
            fetched_once=True,
            last_story_date=datetime.datetime.utcnow(),
            stories_last_month=90,
            average_stories_per_month=90,
            favicon_color="ff6600",
        )
        self.index_feed(self.suggested, "Ars Technica", self.topic(TECH), "https://www.arstechnica.com/", 40)
        self.refresh()

    def add_suggestable(self, title, domain, dimension=TECH):
        """A site near `dimension`, Tech's subject unless another is given, that the reader does not
        follow, which a proposal can suggest."""
        feed_id = self.next_feed_id
        self.next_feed_id += 1
        Feed.objects.create(
            pk=feed_id,
            feed_address="https://www.%s/rss" % domain,
            feed_link="https://www.%s/" % domain,
            feed_title=title,
            num_subscribers=40,
            fetched_once=True,
            last_story_date=datetime.datetime.utcnow(),
            stories_last_month=90,
            average_stories_per_month=90,
        )
        self.index_feed(feed_id, title, self.topic(dimension), "https://www.%s/" % domain, 40)
        return feed_id

    def add_indexed_site(self, title, dimension):
        """A site the reader follows, with a vector near `dimension`."""
        feed_id = self.add_site(title)
        self.index_feed(feed_id, title, self.topic(dimension))
        return feed_id

    def adds_of(self, summary):
        return [(entry["feed_id"], entry["to"], entry["rank"]) for entry in summary["proposal"]["adds"]]

    def revise_reporting(self, proposal_id, request):
        """revise_ready(), checking that the revision's progress only rises and ends at the total its
        first report gave, so the dialog's bar fills once whether or not it looks for sites."""
        reports = []
        save_progress = tasks._Run.progress

        def record_progress(run, step, done, total):
            reports.append((step, done, total))
            save_progress(run, step, done, total)

        with patch.object(tasks._Run, "progress", record_progress):
            revision = self.revise_ready(proposal_id, request)
        dones = [done for _, done, _ in reports]
        self.assertEqual(dones, sorted(dones))
        self.assertEqual({total for _, _, total in reports}, {dones[-1]})
        self.assertEqual(reports[-1][0], generate.PROPOSAL_STEP)
        return revision

    def propose_then_split_tech(self):
        """A ready proposal for a Tech of six sites with eight candidates, which suggests five of them
        for Tech, and a revise answer that moves three of Tech's sites into a new Gadgets folder.
        Returns (the proposal's summary, the ids of the three candidates it left)."""
        extra = [self.add_indexed_site("Tech Site %d" % index, TECH) for index in range(3)]
        self.set_tree([{"Tech": [self.gadgets, self.phones, self.laptops] + extra}, {"Sorted": [self.notes]}])
        candidates = {self.suggested} | {
            self.add_suggestable("Tech Candidate %d" % index, "tech-candidate-%d.example.com" % index)
            for index in range(7)
        }
        self.refresh()
        self.post("propose", level="reorganize", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual(
            [(to, rank) for _, to, rank in self.adds_of(original)], [("e0", n) for n in range(1, 6)]
        )
        self.model.revise = lambda content: answer(
            {
                "targets": design_in(content) + [target("t4", "Gadgets")],
                "assignments": [assign(feed_id, "t4") for feed_id in extra],
            }
        )
        return original, candidates - {feed_id for feed_id, _, _ in self.adds_of(original)}

    def propose_with_candidates(self, site_amount):
        """A ready proposal asked at `site_amount` for Tech, which has six candidates, Ars Technica
        and five more. Returns its summary."""
        for index, name in enumerate(("Verge", "Engadget", "Wired", "Gizmodo", "Register")):
            self.add_suggestable(name, "%s-%d.example.com" % (name.lower(), index))
        self.refresh()
        started = self.post("propose", level="reorganize", find_sites="true", site_amount=site_amount)
        self.assertEqual(started["code"], 1, started)
        self.run_queued()
        return self.status()["proposal"]

    def adds_by_rank(self, summary):
        return {entry["rank"]: entry for entry in summary["proposal"]["adds"]}

    def follows(self, feed_id):
        return UserSubscription.objects.filter(user=self.user, feed_id=feed_id).exists()

    def test_a_proposal_fetches_five_a_folder_and_offers_and_applies_only_its_level(self):
        proposal = self.propose_with_candidates("few")

        # Five of Tech's six candidates are fetched, best first, though the reader asked for few.
        self.assertEqual(proposal["site_amount"], "few")
        self.assertEqual(
            [(entry["to"], entry["rank"]) for entry in proposal["proposal"]["adds"]],
            [("e0", rank) for rank in range(1, 6)],
        )
        self.assertEqual(len(proposal["suggested_feeds"]), 5)
        best = self.adds_by_rank(proposal)[1]["feed_id"]

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(applied["proposal"]["result"]["added"], 1)
        added = set(UserSubscription.objects.filter(user=self.user).values_list("feed_id", flat=True))
        self.assertEqual(added & {entry["feed_id"] for entry in proposal["proposal"]["adds"]}, {best})

    def test_the_level_changes_through_the_decisions_request_and_none_adds_nothing(self):
        proposal = self.propose_with_candidates("some")

        refused = self.post("decisions", proposal_id=proposal["id"], site_amount="lots")
        self.assertEqual((refused["code"], refused["reason"]), (-1, "unknown_site_amount"))
        changed = self.post("decisions", proposal_id=proposal["id"], site_amount="none")
        self.assertEqual(changed["code"], 1, changed)
        self.assertEqual(self.status()["proposal"]["site_amount"], "none")

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(applied["proposal"]["result"]["added"], 0)
        refused = self.post("decisions", proposal_id=proposal["id"], site_amount="many")
        self.assertEqual((refused["code"], refused["reason"]), (-1, "already_applied"))

    def test_a_turned_down_suggestion_stays_turned_down_when_the_level_drops_and_comes_back(self):
        proposal = self.propose_with_candidates("some")
        second = self.adds_by_rank(proposal)[2]
        self.decide(proposal["id"], {"adds": {second["id"]: False}})

        for level in ("few", "some"):
            self.assertEqual(self.post("decisions", proposal_id=proposal["id"], site_amount=level)["code"], 1)
            self.assertEqual(self.status()["proposal"]["decisions"]["adds"], {second["id"]: False}, level)
        applied = self.post("apply", proposal_id=proposal["id"])

        # Ranks 1 and 3 of the three offered at "some".
        self.assertEqual(applied["proposal"]["result"]["added"], 2)
        self.assertFalse(self.follows(second["feed_id"]))

    def test_the_level_intent_saves_with_the_decisions_and_the_apply_follows_both(self):
        proposal = self.propose_with_candidates("some")
        best, second = self.adds_by_rank(proposal)[1], self.adds_by_rank(proposal)[2]

        answer = self.post(
            "decisions",
            proposal_id=proposal["id"],
            actions=json.dumps([{"do": "toggle_add", "id": second["id"]}, {"do": "level", "value": "few"}]),
        )

        adds = {entry["id"]: entry for entry in answer["review"]["adds"]}
        self.assertEqual((answer["review"]["level"], adds[second["id"]]["in_play"]), ("few", False))
        current = self.status()["proposal"]
        self.assertEqual(
            (current["site_amount"], current["decisions"]["adds"]), ("few", {second["id"]: False})
        )
        applied = self.post("apply", proposal_id=proposal["id"])
        self.assertEqual(applied["proposal"]["result"]["added"], 1)
        self.assertTrue(self.follows(best["feed_id"]))

    def test_a_revision_keeps_the_level_and_the_ranks(self):
        proposal = self.propose_with_candidates("few")
        calls_before = len(self.model.calls)
        self.revision_moves = [assign(self.notes, "t1")]
        started = self.post("revise", proposal_id=proposal["id"], request="Put the field notes in Tech.")
        self.assertEqual(started["code"], 1, started)
        # The reader changes the level while the revision works.
        self.assertEqual(self.post("decisions", proposal_id=proposal["id"], site_amount="many")["code"], 1)

        self.run_queued()

        revision = self.status()["proposal"]
        self.assertEqual((revision["id"], revision["status"]), (started["proposal"]["id"], "ready"))
        self.assertEqual(revision["site_amount"], "many")
        ranks = [(entry["feed_id"], entry["rank"]) for entry in revision["proposal"]["adds"]]
        self.assertEqual(ranks, [(entry["feed_id"], entry["rank"]) for entry in proposal["proposal"]["adds"]])
        # The revision creates no folder, so it asks for no sites, though Tech has a candidate left.
        self.assertEqual(
            [call["revises"] for call in self.model.calls[calls_before:] if not call["icons"]], [True]
        )

    def test_a_revision_takes_a_level_and_decision_saved_the_moment_before_it_replaces_the_proposal(self):
        proposal = self.propose_with_candidates("few")
        best = self.adds_by_rank(proposal)[1]
        self.revision_moves = [assign(self.notes, "t1")]
        started = self.post("revise", proposal_id=proposal["id"], request="Put the field notes in Tech.")
        replace = tasks._replace

        def the_reader_saves_first(proposal_doc):
            self.post(
                "decisions",
                proposal_id=proposal["id"],
                decisions=json.dumps({"adds": {best["id"]: False}}),
                site_amount="many",
            )
            return replace(proposal_doc)

        with patch.object(tasks, "_replace", side_effect=the_reader_saves_first):
            self.run_queued()

        revision = self.status()["proposal"]
        self.assertEqual((revision["id"], revision["site_amount"]), (started["proposal"]["id"], "many"))
        carried = next(entry for entry in revision["proposal"]["adds"] if entry["feed_id"] == best["feed_id"])
        self.assertEqual(revision["decisions"]["adds"], {carried["id"]: False})

    def test_a_proposal_stored_before_adds_had_ranks_ranks_them_in_order(self):
        proposal = self.propose_with_candidates("few")
        stored = self.stored(proposal)
        adds = [
            {key: value for key, value in entry.items() if key != "rank"} for entry in stored.proposal["adds"]
        ]
        MReorganizeProposal.objects(id=stored.id).update_one(set__proposal__adds=adds)

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(applied["proposal"]["result"]["added"], 1)
        self.assertTrue(self.follows(adds[0]["feed_id"]))

    def test_a_proposal_suggests_sites_the_dialog_can_show_decide_on_and_apply(self):
        started = self.post("propose", level="reorganize", find_sites="true", site_amount="few")
        self.assertEqual(
            (started["proposal"]["find_sites"], started["proposal"]["site_amount"]), (True, "few")
        )
        self.run_queued()

        status = self.status()
        proposal = status["proposal"]
        [entry] = proposal["proposal"]["adds"]
        self.assertEqual(
            (entry["id"], entry["feed_id"], entry["to"], entry["reason"]),
            ("a1", self.suggested, "e0", "Fits"),
        )
        self.assertEqual(
            proposal["suggested_feeds"],
            {
                str(self.suggested): {
                    "id": self.suggested,
                    "feed_title": "Ars Technica",
                    "feed_link": "https://www.arstechnica.com/",
                    "address": "arstechnica.com",
                    "tagline": "",
                    "num_subscribers": 40,
                    "average_stories_per_month": 90,
                    "favicon_url": Feed.objects.get(pk=self.suggested).favicon_url,
                    "favicon_color": "ff6600",
                }
            },
        )
        sites_left = Profile.ARCHIVE_FEED_LIMIT - 4
        self.assertEqual(status["limits"]["sites_left"], sites_left)

        rejected = self.decide(proposal["id"], {"adds": {"a1": False}})
        self.assertEqual(rejected["decisions"]["adds"], {"a1": False})
        cleared = self.decide(proposal["id"], {"adds": {"a1": None}})
        self.assertEqual(cleared["decisions"]["adds"], {})

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(applied["proposal"]["result"]["added"], 1)
        self.assertEqual(applied["limits"]["sites_left"], sites_left - 1)
        self.assertEqual(self.tree()[0], {"Tech": [self.gadgets, self.phones, self.laptops, self.suggested]})

    def test_an_unknown_amount_is_refused(self):
        refused = self.post("propose", level="reorganize", find_sites="true", site_amount="lots")

        self.assertEqual((refused["code"], refused["reason"]), (-1, "unknown_site_amount"))
        self.assertEqual((self.queued, self.proposal_count()), ([], 0))

    def test_suggested_and_dead_sites_carry_into_revisions_until_their_folder_goes(self):
        # Field Notes has never had a story and its feed is years old, so the proposal finds it dead.
        Feed.objects.filter(pk=self.notes).update(
            creation=datetime.date(2020, 1, 1), last_story_date=datetime.datetime.utcnow()
        )
        # A fourth Tech site keeps Tech at three active sites once the laptop blog leaves it.
        tablets = self.add_site("Tablet Times")
        self.set_tree(
            [{"Tech": [self.gadgets, self.phones, self.laptops, tablets]}, {"Sorted": [self.notes]}]
        )
        self.post("propose", level="reorganize", find_dead="true", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual(
            [(entry["feed_id"], entry["to"]) for entry in original["proposal"]["adds"]],
            [(self.suggested, "e0")],
        )
        self.assertEqual([entry["feed_id"] for entry in original["proposal"]["dead"]], [self.notes])
        suggest_calls = len(self.model.suggest_calls())
        self.revision_moves = [assign(self.laptops, "t3")]

        kept = self.revise_ready(original["id"], "Put the laptop blog in a Handsets folder.")

        self.assertEqual(
            [(entry["feed_id"], entry["to"]) for entry in kept["proposal"]["adds"]], [(self.suggested, "e0")]
        )
        self.assertEqual(kept["proposal"]["dead"], original["proposal"]["dead"])
        self.assertEqual(len(self.model.suggest_calls()), suggest_calls)

        # Tech merges into Sorted, so the suggestion for it goes, and the dead site stays.
        self.model.revise = lambda content: answer(
            {
                "targets": [target("t2", "Sorted", continues=["e1", "e0"]), target("t3", "Handsets")],
                "assignments": [],
            }
        )
        merged = self.revise_ready(kept["id"], "Merge Tech into Sorted.")

        self.assertEqual(merged["proposal"]["adds"], [])
        self.assertEqual(merged["proposal"]["dead"], original["proposal"]["dead"])
        self.assertIn((self.laptops, "e0", "n0"), moves_of(merged["proposal"]))

    def test_a_folder_a_revision_leaves_with_too_few_active_sites_loses_its_suggestions(self):
        cooking = [self.add_indexed_site("Kitchen %d" % index, COOKING) for index in range(3)]
        self.set_tree(
            [
                {"Tech": [self.gadgets, self.phones, self.laptops]},
                {"Sorted": [self.notes]},
                {"Cooking": cooking},
            ]
        )
        self.targets.append(target("t4", "Cooking", continues=["e2"]))
        recipes = self.add_suggestable("Serious Eats", "seriouseats.example.com", COOKING)
        self.refresh()
        self.post("propose", level="reorganize", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual(self.adds_of(original), [(self.suggested, "e0", 1), (recipes, "e2", 1)])
        self.revision_moves = [assign(self.laptops, "t2")]

        revision = self.revise_reporting(original["id"], "Put the laptop blog in Sorted.")

        # Tech is down to two sites, too few to be asked about, so Ars Technica goes. Cooking still has
        # its three and keeps its suggestion.
        self.assertEqual(self.adds_of(revision), [(recipes, "e2", 1)])

    def test_a_revision_suggests_sites_for_a_folder_it_creates_and_none_suggested_already(self):
        original, left = self.propose_then_split_tech()
        calls_before = len(self.model.calls)

        revision = self.revise_reporting(original["id"], "Put three of the Tech sites in a Gadgets folder.")

        gadgets = next(
            key for key, entry in revision["proposal"]["folders"].items() if entry.get("name") == "Gadgets"
        )
        # Tech keeps its three sites and its five suggestions, and Gadgets is offered only the three
        # candidates no folder has, best first.
        tech_adds = [entry for entry in self.adds_of(revision) if entry[1] == "e0"]
        self.assertEqual(tech_adds, [entry for entry in self.adds_of(original) if entry[1] == "e0"])
        gadget_adds = [(feed_id, rank) for feed_id, to, rank in self.adds_of(revision) if to == gadgets]
        self.assertEqual(sorted(feed_id for feed_id, _ in gadget_adds), sorted(left))
        self.assertEqual([rank for _, rank in gadget_adds], [1, 2, 3])
        [suggest_call] = [call for call in self.model.calls[calls_before:] if call["suggests"]]
        shown = {
            folder["header"]["id"]: sorted(candidate["id"] for candidate in folder["candidates"])
            for folder in folders_in(suggest_call["content"])
        }
        self.assertEqual(shown, {gadgets: sorted(left)})
        stats = self.stored(revision).stats
        self.assertEqual(
            (stats["suggest_folders"], stats["suggest_batches"], stats["suggest_skipped_batches"]), (1, 1, 0)
        )
        self.assertEqual(stats["input_tokens"], 100 * len(self.model.calls[calls_before:]))

    def test_a_failed_suggest_call_leaves_the_revision_ready_with_the_suggestions_it_carries(self):
        original, _ = self.propose_then_split_tech()
        self.model.suggest = lambda folders: declined()

        revision = self.revise_ready(original["id"], "Put three of the Tech sites in a Gadgets folder.")

        self.assertEqual(self.adds_of(revision), self.adds_of(original))
        stats = self.stored(revision).stats
        self.assertEqual((stats["suggest_batches"], stats["suggest_skipped_batches"]), (1, 1))

    def test_a_folder_a_revision_creates_inside_newsletters_gets_no_suggestions(self):
        letters = [self.add_indexed_site("Letter %d" % index, LETTERS) for index in range(3)]
        self.set_tree(
            [
                {"Tech": [self.gadgets, self.phones, self.laptops]},
                {"Sorted": [self.notes]},
                {"Newsletters": letters},
            ]
        )
        self.post("propose", level="reorganize", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        # A site near the newsletters' subject appears only now, so the proposal could not have
        # suggested it for Tech, and it would be Weekly's candidate if Weekly were asked about.
        self.add_suggestable("Morning Digest", "morningdigest.example.com", LETTERS)
        self.refresh()
        calls_before = len(self.model.calls)

        def weekly_inside_newsletters(content):
            design = design_in(content)
            newsletters = next(entry["id"] for entry in design if entry["name"] == "Newsletters")
            return answer(
                {
                    "targets": design + [target("t5", "Weekly", parent=newsletters)],
                    "assignments": [assign(feed_id, "t5") for feed_id in letters],
                }
            )

        self.model.revise = weekly_inside_newsletters

        revision = self.revise_ready(
            original["id"], "Put the newsletters in a Weekly folder inside Newsletters."
        )

        weekly = next(
            key for key, entry in revision["proposal"]["folders"].items() if entry.get("name") == "Weekly"
        )
        self.assertNotIn(weekly, {to for _, to, _ in self.adds_of(revision)})
        self.assertEqual(
            [call["revises"] for call in self.model.calls[calls_before:] if not call["icons"]], [True]
        )

    def revise_tech_into_newsletters(self):
        """A ready proposal that suggests Ars Technica for Tech and Serious Eats for Cooking, revised
        so Tech and its three sites go inside Newsletters. Returns (the revision's summary, the
        suggestion for Cooking, which the revision leaves where it is)."""
        letters = [self.add_site("Letter %d" % index) for index in range(3)]
        cooking = [self.add_indexed_site("Kitchen %d" % index, COOKING) for index in range(3)]
        self.set_tree(
            [
                {"Tech": [self.gadgets, self.phones, self.laptops]},
                {"Sorted": [self.notes]},
                {"Cooking": cooking},
                {"Newsletters": letters},
            ]
        )
        self.targets.append(target("t4", "Cooking", continues=["e2"]))
        recipes = self.add_suggestable("Serious Eats", "seriouseats.example.com", COOKING)
        self.refresh()
        self.post("propose", level="reorganize", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual(self.adds_of(original), [(self.suggested, "e0", 1), (recipes, "e2", 1)])

        def tech_inside_newsletters(content):
            design = design_in(content)
            newsletters = next(entry["id"] for entry in design if entry["name"] == "Newsletters")
            targets = [
                target(
                    entry["id"],
                    entry["name"],
                    newsletters if entry["name"] == "Tech" else entry["parent"],
                    entry["continues"],
                )
                for entry in design
            ]
            return answer({"targets": targets, "assignments": []})

        self.model.revise = tech_inside_newsletters
        revision = self.revise_ready(original["id"], "Move Tech inside Newsletters.")
        nests = [entry["folder"] for entry in revision["proposal"]["ops"] if entry["type"] == "nest"]
        self.assertEqual(nests, ["e0"])
        return revision, (recipes, "e2", 1)

    def test_a_folder_a_revision_moves_inside_newsletters_loses_its_suggestions(self):
        revision, cooking_suggestion = self.revise_tech_into_newsletters()

        # Tech keeps its three sites and is now inside Newsletters, where nothing is suggested. Cooking
        # is where it was and keeps its own.
        self.assertEqual(self.adds_of(revision), [cooking_suggestion])

    def test_a_folder_moved_inside_newsletters_loses_its_suggestions_when_sites_cannot_be_counted(self):
        # Where a folder ends up is known without the read of the reader's subscriptions that fails.
        with patch.object(generate.suggest, "askable_folders", side_effect=DatabaseError("down")):
            revision, cooking_suggestion = self.revise_tech_into_newsletters()

        # Only Tech's goes: a count that cannot be made costs no other folder its suggestions.
        self.assertEqual(self.adds_of(revision), [cooking_suggestion])

    def test_a_suggestion_for_a_new_folder_follows_it_when_a_revision_renames_it(self):
        # Every Tech site moves to the new Handsets folder, so the suggestion is for that folder.
        self.assignments = [assign(feed_id, "t3") for feed_id in (self.gadgets, self.phones, self.laptops)]
        self.post("propose", level="reorganize", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual(
            [(entry["feed_id"], entry["to"]) for entry in original["proposal"]["adds"]],
            [(self.suggested, "n0")],
        )
        self.model.revise = lambda content: answer(
            {
                "targets": [
                    dict(entry, name="Mobile") if entry["id"] == "t3" else entry
                    for entry in design_in(content)
                ],
                "assignments": [],
            }
        )

        renamed = self.revise_ready(original["id"], "Call Handsets Mobile.")

        self.assertEqual(renamed["proposal"]["folders"]["n0"]["name"], "Mobile")
        self.assertEqual(
            [(entry["feed_id"], entry["to"]) for entry in renamed["proposal"]["adds"]],
            [(self.suggested, "n0")],
        )

    def propose_two_new_folders_then_shift_them(self):
        """A ready proposal with two new folders and a suggestion for the second, then a hand edit
        that numbers both differently. Returns the proposal's summary."""
        # Handsets (n0) gets a site that brings no suggestions, and Cameras (n1) every Tech site, so the
        # suggestion is for Cameras.
        radio = self.add_site("Ham Radio")
        self.set_tree([radio, {"Tech": [self.gadgets, self.phones, self.laptops]}, {"Sorted": [self.notes]}])
        self.targets.append(target("t4", "Cameras"))
        self.assignments = [assign(radio, "t3")] + [
            assign(feed_id, "t4") for feed_id in (self.gadgets, self.phones, self.laptops)
        ]
        self.post("propose", level="reorganize", find_sites="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual(
            [(entry["feed_id"], entry["to"]) for entry in original["proposal"]["adds"]],
            [(self.suggested, "n1")],
        )
        # The reader deletes Sorted by hand, so the Sorted target now makes a new folder, n0, and
        # Handsets and Cameras become n1 and n2.
        self.set_tree([radio, self.notes, {"Tech": [self.gadgets, self.phones, self.laptops]}])
        return original

    def revise_renaming(self, proposal, target_id, name):
        self.model.revise = lambda content: answer(
            {
                "targets": [
                    dict(entry, name=name) if entry["id"] == target_id else entry
                    for entry in design_in(content)
                ],
                "assignments": [],
            }
        )
        revision = self.revise_ready(proposal["id"], "Call it %s." % name)
        folder_names = {key: entry.get("name") for key, entry in revision["proposal"]["folders"].items()}
        adds = [(entry["feed_id"], entry["to"]) for entry in revision["proposal"]["adds"]]
        return folder_names, adds

    def test_a_suggestion_stays_with_its_folder_when_new_folders_number_differently_after_a_hand_edit(self):
        original = self.propose_two_new_folders_then_shift_them()

        folder_names, adds = self.revise_renaming(original, "t3", "Mobile")

        self.assertEqual((folder_names["n1"], folder_names["n2"]), ("Mobile", "Cameras"))
        self.assertEqual(adds, [(self.suggested, "n2")])

    def test_a_suggestion_follows_its_new_folder_through_a_hand_edit_and_a_rename(self):
        original = self.propose_two_new_folders_then_shift_them()

        folder_names, adds = self.revise_renaming(original, "t4", "Photography")

        self.assertEqual((folder_names["n1"], folder_names["n2"]), ("Handsets", "Photography"))
        self.assertEqual(adds, [(self.suggested, "n2")])

    def test_a_suggested_site_that_can_no_longer_be_subscribed_to_is_not_described(self):
        proposal = self.post("propose", level="reorganize", find_sites="true")["proposal"]
        self.run_queued()
        self.assertEqual(list(self.status()["proposal"]["suggested_feeds"]), [str(self.suggested)])

        # Down to one reader and outside the public catalogue, so subscribing would refuse it.
        Feed.objects.filter(pk=self.suggested).update(num_subscribers=1)

        current = self.status()["proposal"]
        self.assertEqual(current["id"], proposal["id"])
        self.assertEqual([entry["feed_id"] for entry in current["proposal"]["adds"]], [self.suggested])
        self.assertEqual(current["suggested_feeds"], {})

    def test_a_suggested_twitter_feed_is_never_available_and_no_remote_account_is_asked(self):
        proposal = self.post("propose", level="reorganize", find_sites="true")["proposal"]
        self.run_queued()
        # Its address has since become a Twitter feed's, which add_feed_ids() checks with the
        # reader's own Twitter account.
        Feed.objects.filter(pk=self.suggested).update(feed_address="https://twitter.com/arstechnica")
        remote = patch(
            "apps.reader.subscription_batch._twitter_access_error",
            side_effect=AssertionError("asked the reader's Twitter account"),
        )

        with remote:
            described = self.status()["proposal"]["suggested_feeds"]
            applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(described, {})
        result = applied["proposal"]["result"]
        self.assertEqual((result["added"], result["skipped"]), (0, [{"id": "a1", "reason": "unavailable"}]))
        self.assertFalse(UserSubscription.objects.filter(user=self.user, feed_id=self.suggested).exists())


class Test_Summary(ViewsTestCase):
    def test_the_summary_never_carries_the_undo_snapshot_or_the_models_answer(self):
        proposal = self.propose_ready()
        self.assertFalse(PRIVATE_KEYS & all_keys(self.status()))

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertTrue(self.stored(proposal).undo["folders"])
        self.assertTrue(self.stored(proposal).answer["targets"])
        self.assertFalse(PRIVATE_KEYS & all_keys(applied))
        self.assertFalse(PRIVATE_KEYS & all_keys(self.status()))


class Test_FinalPreview(ViewsTestCase):
    def test_every_request_answering_with_a_review_carries_the_final_preview_only_when_asked(self):
        # The Final preview names every site the reader follows, so an app asks for it with
        # `preview=1` only while it shows that view, and every request that answers with a review
        # takes the flag.
        proposal = self.propose_ready()
        self.assertNotIn("preview", proposal["review"])
        toggle = json.dumps([{"do": "toggle_move", "id": move_id(proposal, self.gadgets)}])

        def status_review(**data):
            return self.client.get("/reorganize/status", data).json()["proposal"]["review"]

        requests = {
            "status": status_review,
            "locks": lambda **data: self.post(
                "locks", keep="[]", skip="[]", proposal_id=proposal["id"], **data
            )["review"],
            "decisions": lambda **data: self.post(
                "decisions", proposal_id=proposal["id"], actions=toggle, **data
            )["review"],
            "earlier web decisions": lambda **data: self.post(
                "decisions", proposal_id=proposal["id"], decisions="{}", **data
            )["review"],
            "refused decisions": lambda **data: self.post(
                "decisions", proposal_id=proposal["id"], actions="not json", **data
            )["review"],
        }
        for name, review_of in requests.items():
            with self.subTest(name):
                self.assertNotIn("preview", review_of())
                previewed = review_of(preview="1")
                self.assertTrue(previewed["preview"]["folders"])
                # It is the preview of what is saved, so status shows the same.
                self.assertEqual(previewed["preview"], status_review(preview="1")["preview"])


class Test_Revise(ViewsTestCase):
    def test_a_one_site_request_moves_that_site_with_one_call_and_keeps_the_rest(self):
        original = self.propose_ready()
        calls_before = len(self.model.calls)
        self.revision_moves = [assign(self.notes, "t3")]
        steps = []
        save_progress = tasks._Run.progress

        def record_progress(run, step, done, total):
            steps.append((step, done, total))
            save_progress(run, step, done, total)

        with patch.object(tasks._Run, "progress", record_progress):
            revision = self.revise_ready(original["id"], "Put the field notes with the handsets.")

        [call] = [call for call in self.model.calls[calls_before:] if not call["icons"]]
        self.assertTrue(call["revises"])
        self.assertEqual(steps, [("sites", 1, 4), ("revise", 2, 4), ("icons", 3, 4), ("proposal", 4, 4)])
        # The call is shown where each site is now and where the proposal puts it.
        shown = sites_in(call["content"])
        self.assertEqual(shown[self.gadgets], (["Tech"], ["Sorted"]))
        self.assertEqual(shown[self.laptops], (["Tech"], ["Tech"]))

        def ops(summary):
            return [(entry["type"], entry["folder"]) for entry in summary["proposal"]["ops"]]

        self.assertEqual(ops(revision), ops(original))
        self.assertEqual(
            sorted(moves_of(revision["proposal"])),
            sorted(moves_of(original["proposal"]) + [(self.notes, "e1", "n0")]),
        )

    def test_a_request_that_merges_and_renames_folders_carries_their_sites(self):
        original = self.propose_ready()
        self.model.revise = lambda content: answer(
            {
                "targets": [target("t1", "Technology", continues=["e0", "e1"]), target("t3", "Handsets")],
                # The gadget blog was bound for Sorted, which is going, and this answer names its folder
                # by path.
                "assignments": [assign(self.gadgets, "Technology")],
            }
        )

        revision = self.revise_ready(original["id"], "Merge Sorted into Tech and call it Technology.")

        self.assertEqual(self.post("apply", proposal_id=revision["id"])["code"], 1)
        self.assertEqual(
            self.tree(),
            [{"Technology": [self.gadgets, self.laptops, self.notes]}, {"Handsets": [self.phones]}],
        )

    def test_a_site_whose_folder_the_revision_takes_away_stays_where_it_is(self):
        original = self.propose_ready()
        # The design drops Handsets, where the proposal filed the phone blog, and says nothing of it,
        # and it sends the laptop blog to a folder there is no such thing as.
        self.model.revise = lambda content: answer(
            {
                "targets": [entry for entry in design_in(content) if entry["id"] != "t3"],
                "assignments": [assign(self.laptops, "t9")],
            }
        )

        revision = self.revise_ready(original["id"], "No Handsets folder.")

        self.assertEqual(revision["proposal"]["ops"], [])
        self.assertEqual(moves_of(revision["proposal"]), [(self.gadgets, "e0", "e1")])

        # A later revision that brings a folder back under the same id does not bring the phone blog
        # with it.
        self.model.revise = lambda content: answer(
            {
                "targets": design_in(content) + [target("t3", "Cameras")],
                "assignments": [assign(self.notes, "t3")],
            }
        )
        again = self.revise_ready(revision["id"], "A Cameras folder for the field notes.")

        self.assertEqual(
            sorted(moves_of(again["proposal"])),
            sorted([(self.gadgets, "e0", "e1"), (self.notes, "e1", "n0")]),
        )

    def test_a_revision_can_keep_a_site_where_it_is_now_instead_of_where_the_proposal_moves_it(self):
        loose = self.add_site("Loose Site")
        self.set_tree([loose, {"Tech": [self.gadgets, self.phones, self.laptops]}, {"Sorted": [self.notes]}])
        self.assignments.append(assign(loose, "t1"))
        original = self.propose_ready()
        self.assertEqual(
            sorted(moves_of(original["proposal"])),
            sorted([(loose, "root", "e0"), (self.gadgets, "e0", "e1"), (self.phones, "e0", "n0")]),
        )
        # One site at the top level and one in a folder stay put, and the answer moves neither.
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [], "stays": [loose, self.gadgets]}
        )

        revision = self.revise_ready(original["id"], "Leave the loose site and the gadget blog alone.")

        self.assertEqual(moves_of(revision["proposal"]), [(self.phones, "e0", "n0")])

    def test_a_dead_site_that_has_published_since_the_proposal_is_not_dead_in_the_revision(self):
        # Field Notes has never had a story and its feed is years old, so the proposal finds it dead.
        Feed.objects.filter(pk=self.notes).update(
            creation=datetime.date(2020, 1, 1), last_story_date=datetime.datetime.utcnow()
        )
        self.post("propose", level="reorganize", find_dead="true")
        self.run_queued()
        original = self.status()["proposal"]
        self.assertEqual([entry["feed_id"] for entry in original["proposal"]["dead"]], [self.notes])

        # Saving a story also records it in the Redis the dev server shares.
        story_hashes = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.addCleanup(story_hashes.delete, "F:%s" % self.notes, "zF:%s" % self.notes)
        self.addCleanup(MStory.objects(story_feed_id=self.notes).delete)
        MStory(
            story_feed_id=self.notes,
            story_date=datetime.datetime.utcnow() - datetime.timedelta(days=1),
            story_title="Back again",
            story_guid="field-notes-back-again",
            story_permalink="https://example.com/field-notes/back-again",
        ).save()
        revision = self.revise_ready(original["id"], "Put the field notes with the handsets.")

        self.assertEqual(revision["proposal"]["dead"], [])

    def assert_unchanged(self, original, request):
        """Revise `original` as `request` asks and check the revision fails as unchanged, leaving
        `original` the current, ready proposal."""
        started = self.post("revise", proposal_id=original["id"], request=request)
        self.run_queued()

        revision = self.stored(started["proposal"])
        self.assertEqual((revision.status, revision.error), ("failed", "unchanged"))
        current = self.status()["proposal"]
        self.assertEqual((current["id"], current["status"]), (original["id"], "ready"))
        return revision

    def test_a_revision_that_changes_nothing_fails_as_unchanged_and_leaves_the_proposal_current(self):
        original = self.propose_ready()
        # The same design and the same moves, only with other reasons.
        self.model.revise = lambda content: answer(
            {
                "targets": [dict(entry, reason="Said another way") for entry in design_in(content)],
                "assignments": [assign(self.gadgets, "t2", reason="Still fits")],
            }
        )

        revision = self.assert_unchanged(original, "Make it better.")

        # Its call was made, so the run keeps what it cost.
        self.assertEqual(
            (revision.stats["sites"], revision.stats["input_tokens"], revision.stats["output_tokens"]),
            (4, 100, 10),
        )
        self.assertIn("cost", revision.stats)

        # A dialog that polls, or opens again, learns why from the status.
        failed = self.status()["proposal"]["failed_revision"]
        self.assertEqual(
            (failed["id"], failed["error"], failed["request"]),
            (str(revision.id), "unchanged", "Make it better."),
        )
        self.assertIsNotNone(failed["finished_date"])

        self.model.revise = self.changing_revision
        changed = self.revise_ready(original["id"], "Put the field notes with the handsets.")

        self.assertIsNone(changed["failed_revision"])

    def test_a_revision_that_stalled_is_reported_with_when_it_was_failed(self):
        with self.at(datetime.datetime(2026, 11, 10, 12, 0)):
            original = self.propose_ready()
        # A revision whose worker went away, so it is still working half an hour later.
        MReorganizeProposal(
            user_id=self.user.pk,
            status="working",
            level=original["level"],
            revises=original["id"],
            revision_request="Fewer folders.",
            created_date=datetime.datetime(2026, 11, 10, 12, 1),
            updated_date=datetime.datetime(2026, 11, 10, 12, 1),
        ).save()

        with self.at(datetime.datetime(2026, 11, 10, 12, 30)):
            current = self.status()["proposal"]

        failed = current["failed_revision"]
        self.assertEqual(current["id"], original["id"])
        self.assertEqual(
            (failed["error"], failed["request"], failed["finished_date"]),
            ("stalled", "Fewer folders.", "2026-11-10T12:30:00Z"),
        )

    def test_a_revision_that_only_finds_a_dead_site_alive_again_is_unchanged(self):
        # Field Notes fails to fetch, has never had a story and its feed is years old, so the proposal
        # suggests unsubscribing from it, which would take it out of Sorted.
        Feed.objects.filter(pk=self.notes).update(
            creation=datetime.date(2020, 1, 1),
            last_story_date=datetime.datetime.utcnow(),
            has_feed_exception=True,
        )
        self.post("propose", level="reorganize", find_dead="true")
        self.run_queued()
        original = self.status()["proposal"]
        [entry] = original["proposal"]["dead"]
        self.assertEqual((entry["feed_id"], entry["suggest"]), (self.notes, "unsubscribe"))
        story_hashes = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.addCleanup(story_hashes.delete, "F:%s" % self.notes, "zF:%s" % self.notes)
        self.addCleanup(MStory.objects(story_feed_id=self.notes).delete)
        MStory(
            story_feed_id=self.notes,
            story_date=datetime.datetime.utcnow() - datetime.timedelta(days=1),
            story_title="Back again",
            story_guid="field-notes-back-again",
            story_permalink="https://example.com/field-notes/back-again",
        ).save()
        self.model.revise = lambda content: answer({"targets": design_in(content), "assignments": []})

        self.assert_unchanged(original, "Make it better.")

    def test_a_dead_site_whose_feed_works_again_but_stays_quiet_is_suggested_for_muting(self):
        # Field Notes fails to fetch, has never had a story and its feed is years old.
        Feed.objects.filter(pk=self.notes).update(
            creation=datetime.date(2020, 1, 1),
            last_story_date=datetime.datetime.utcnow(),
            has_feed_exception=True,
        )
        self.post("propose", level="reorganize", find_dead="true")
        self.run_queued()
        original = self.status()["proposal"]
        [entry] = original["proposal"]["dead"]
        self.assertEqual(
            (entry["feed_id"], entry["cause"], entry["suggest"]), (self.notes, "failing", "unsubscribe")
        )
        self.decide(original["id"], {"dead": {entry["id"]: "keep"}})

        # Its feed fetches again, but it is still years without a story.
        Feed.objects.filter(pk=self.notes).update(has_feed_exception=False)
        revision = self.revise_ready(original["id"], "Put the field notes with the handsets.")

        [entry] = revision["proposal"]["dead"]
        self.assertEqual((entry["feed_id"], entry["cause"], entry["suggest"]), (self.notes, "quiet", "mute"))
        self.assertEqual(revision["decisions"]["dead"], {entry["id"]: "keep"})

    def test_a_folder_named_like_the_group_of_unplaced_sites_is_told_apart_from_it_in_the_revise_call(self):
        # The Locked folder is kept as it is, so the loose site in it is in no folder the model can
        # change.
        loose = self.add_site("Loose Site")
        self.set_tree(
            [
                {"Tech": [self.gadgets, self.phones, self.laptops]},
                {generate.prompts.NO_OPEN_FOLDER: [self.notes]},
                {"Locked": [loose]},
            ]
        )
        self.post("locks", keep='[["Locked"]]', skip="[]")
        # The design leaves the folder named like the group as it is, so the proposal keeps Field Notes
        # there.
        self.targets = [target("t1", "Tech", continues=["e0"]), target("t3", "Handsets")]
        self.assignments = [assign(self.phones, "t3")]
        original = self.propose_ready()
        calls_before = len(self.model.calls)

        self.revise_ready(original["id"], "Fewer folders.")

        [call] = [call for call in self.model.calls[calls_before:] if not call["icons"]]
        shown = sites_in(call["content"])
        self.assertEqual((shown[self.notes][1], shown[loose][1]), ([generate.prompts.NO_OPEN_FOLDER], []))

    def test_a_revision_reads_no_taglines_tags_or_headlines(self):
        # The revise call shows each site's title, hostname and folders only, so a read of the rest
        # fails the revision, which revise_ready() checks is ready.
        original = self.propose_ready()
        unread = AssertionError("read what a revision does not show")
        feed_data = Mock()
        feed_data.objects.filter.side_effect = unread

        with patch.object(sites, "_newest_stories", side_effect=unread), patch.object(
            sites, "_story_titles", side_effect=unread
        ), patch.object(sites, "FeedData", feed_data):
            self.revise_ready(original["id"], "Fewer folders.")

    def test_a_revision_of_a_revision_starts_from_every_change_so_far(self):
        original = self.propose_ready()
        self.revision_moves = [assign(self.laptops, "t3")]
        first = self.revise_ready(original["id"], "Put the laptop blog with the handsets.")
        self.revision_moves = [assign(self.notes, "t1")]

        second = self.revise_ready(first["id"], "And the field notes in Tech.")

        self.assertEqual(
            sorted(moves_of(second["proposal"])),
            sorted(
                [
                    (self.gadgets, "e0", "e1"),
                    (self.phones, "e0", "n0"),
                    (self.laptops, "e0", "n0"),
                    (self.notes, "e1", "e0"),
                ]
            ),
        )

    def test_a_tidy_revision_only_moves_sites_among_the_folders_there_are(self):
        self.assignments = [assign(self.gadgets, "e1")]
        original = self.propose_ready(level="tidy")
        self.revision_moves = [assign(self.phones, "Sorted")]

        revision = self.revise_ready(original["id"], "Put the phone blog in Sorted too.")

        self.assertEqual(revision["proposal"]["ops"], [])
        self.assertEqual(
            sorted(moves_of(revision["proposal"])),
            sorted([(self.gadgets, "e0", "e1"), (self.phones, "e0", "e1")]),
        )

    def test_a_revision_keeps_its_folders_icons_and_turned_down_ones_and_asks_only_about_new_folders(self):
        self.addCleanup(MFolderIcon.objects(user_id=self.user.pk).delete)
        asked = []

        def icon_each(folders):
            # The first call gives each folder a newspaper, the next a cpu.
            asked.append([folder["name"] for folder in folders])
            name = "newspaper" if len(asked) == 1 else "cpu"
            return answer(
                {
                    "icons": [
                        {"folder": folder["id"], "set": "lucide", "icon": name, "color": "#1e88e5"}
                        for folder in folders
                    ]
                }
            )

        def folder_names(summary):
            folders = summary["proposal"]["folders"]
            return {
                entry["id"]: (folders[entry["folder"]].get("name") or folders[entry["folder"]]["path"][-1])
                for entry in summary["proposal"]["icons"]
            }

        self.model.icons = icon_each
        original = self.propose_ready()
        names = folder_names(original)
        handsets_icon = next(entry_id for entry_id, name in names.items() if name == "Handsets")
        self.decide(original["id"], {"icons": {handsets_icon: False}})
        # The revision adds a Journals folder for the field notes.
        self.model.revise = lambda content: answer(
            {
                "targets": design_in(content) + [target("t4", "Journals")],
                "assignments": [assign(self.notes, "t4")],
            }
        )

        revision = self.revise_ready(original["id"], "Give the field notes a folder of their own.")

        self.assertEqual(asked[1:], [["Journals"]])
        names = folder_names(revision)
        icons = {names[entry["id"]]: entry["icon"] for entry in revision["proposal"]["icons"]}
        self.assertEqual(
            icons, {"Tech": "newspaper", "Sorted": "newspaper", "Handsets": "newspaper", "Journals": "cpu"}
        )
        handsets_icon = next(entry_id for entry_id, name in names.items() if name == "Handsets")
        self.assertEqual(revision["decisions"]["icons"], {handsets_icon: False})

        self.assertEqual(self.post("apply", proposal_id=revision["id"])["code"], 1)

        given = {
            document.folder_title: document.icon_data
            for document in MFolderIcon.objects(user_id=self.user.pk)
        }
        self.assertEqual(given, {"Tech": "newspaper", "Sorted": "newspaper", "Journals": "cpu"})

    def test_a_revision_call_carries_the_proposals_instructions_and_the_request(self):
        self.post("propose", level="reorganize", instructions="Never put a phone blog in Sorted.")
        self.run_queued()
        original = self.status()["proposal"]
        calls_before = len(self.model.calls)

        self.revise_ready(original["id"], "Put the field notes with the handsets.")

        [call] = [call for call in self.model.calls[calls_before:] if not call["icons"]]
        self.assertIn("Never put a phone blog in Sorted.", call["text"])
        self.assertIn("Put the field notes with the handsets.", call["text"])

    def test_the_revise_call_is_shown_the_design_with_the_folders_keys_now(self):
        original = self.propose_ready()
        # A folder added since moves every key along, so Tech is e1 and Sorted is e2 now.
        self.set_tree(
            [{"Inbox": []}, {"Tech": [self.gadgets, self.phones, self.laptops]}, {"Sorted": [self.notes]}]
        )
        calls_before = len(self.model.calls)

        self.revise_ready(original["id"], "Split News by country.")

        [call] = [call for call in self.model.calls[calls_before:] if not call["icons"]]
        self.assertIn("Split News by country.", call["text"])
        self.assertEqual(
            {entry["id"]: (entry["name"], entry["continues"]) for entry in design_in(call["content"])},
            {"t1": ("Tech", ["e1"]), "t2": ("Sorted", ["e2"]), "t3": ("Handsets", [])},
        )

    def test_a_finished_revision_replaces_the_proposal_and_carries_the_decisions_it_still_has(self):
        original = self.propose_ready()
        self.decide(
            original["id"],
            {
                "moves": {
                    move_id(original, self.gadgets): {"arrive": False},
                    move_id(original, self.phones): {"leave": False},
                }
            },
        )
        self.revision_moves = [assign(self.phones, "t1")]

        started = self.post("revise", proposal_id=original["id"], request="Leave the phone blogs in Tech.")

        self.assertEqual((started["code"], started["proposal"]["status"]), (1, "working"))
        self.run_queued()
        current = self.status()["proposal"]
        self.assertEqual(
            (current["id"], current["status"], current["revises"]),
            (started["proposal"]["id"], "ready", original["id"]),
        )
        self.assertEqual([entry["feed_id"] for entry in current["proposal"]["moves"]], [self.gadgets])
        self.assertEqual(
            current["decisions"],
            {
                "ops": {},
                "moves": {move_id(current, self.gadgets): {"arrive": False}},
                "dead": {},
                "adds": {},
                "icons": {},
            },
        )
        self.assertEqual(self.stored(original).status, "replaced")

    def test_a_revision_that_breaks_after_replacing_its_proposal_gives_it_back(self):
        original = self.propose_ready()
        gadgets_move = move_id(original, self.gadgets)
        self.post(
            "decisions",
            proposal_id=original["id"],
            decisions=json.dumps({"moves": {gadgets_move: {"arrive": False}}}),
            site_amount="many",
        )
        started = self.post(
            "revise", proposal_id=original["id"], request="Put the field notes with the handsets."
        )

        # Carrying the decisions over raises once the proposal is already marked replaced.
        broken = patch.object(tasks, "carry_decisions", side_effect=RuntimeError("could not carry"))
        with broken, self.assertRaises(RuntimeError):
            self.run_queued()

        revision = self.stored(started["proposal"])
        self.assertEqual((revision.status, revision.error), ("failed", "run_failed"))
        current = self.status()["proposal"]
        self.assertEqual(
            (current["id"], current["status"], current["site_amount"]), (original["id"], "ready", "many")
        )
        self.assertEqual(current["decisions"]["moves"], {gadgets_move: {"arrive": False}})

    def test_a_failed_revision_leaves_the_proposal_current_and_ready_with_its_decisions(self):
        original = self.propose_ready()
        decisions = self.decide(
            original["id"], {"moves": {move_id(original, self.gadgets): {"arrive": False}}}
        )
        self.model.revise = lambda content: declined()

        started = self.post("revise", proposal_id=original["id"], request="Fewer folders.")
        self.run_queued()

        self.assertEqual(self.stored(started["proposal"]).status, "failed")
        current = self.status()["proposal"]
        self.assertEqual((current["id"], current["status"]), (original["id"], "ready"))
        self.assertEqual(current["decisions"], decisions["decisions"])

    def test_a_proposal_applied_while_its_revision_works_stays_applied_and_current(self):
        original = self.propose_ready()
        started = self.post("revise", proposal_id=original["id"], request="Fewer folders.")
        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)

        self.run_queued()

        revision = self.stored(started["proposal"])
        self.assertEqual((revision.status, revision.error), ("failed", "already_applied"))
        current = self.status()["proposal"]
        self.assertEqual(
            (current["id"], current["status"], current["can_undo"]), (original["id"], "applied", True)
        )

    def test_a_revision_needs_a_request(self):
        original = self.propose_ready()

        refused = self.post("revise", proposal_id=original["id"], request="   ")

        self.assertEqual((refused["code"], refused["reason"]), (-1, "empty_request"))
        self.assertEqual((self.proposal_count(), self.queued), (1, []))

    def test_a_replaced_proposal_refuses_decisions_revise_and_apply(self):
        original = self.propose_ready()
        gadgets_move = move_id(original, self.gadgets)
        self.decide(original["id"], {"moves": {gadgets_move: {"arrive": False}}})
        self.revise_ready(original["id"], "Fewer folders.")
        tree = self.tree()

        for endpoint, data in (
            ("decisions", {"decisions": json.dumps({"moves": {gadgets_move: {"arrive": True}}})}),
            ("revise", {"request": "Fewer still."}),
            ("apply", {}),
        ):
            refused = self.post(endpoint, proposal_id=original["id"], **data)
            self.assertEqual((refused["code"], refused["reason"]), (-1, "replaced"), endpoint)

        stored = self.stored(original)
        self.assertEqual(
            (stored.status, stored.decisions["moves"]), ("replaced", {gadgets_move: {"arrive": False}})
        )
        self.assertEqual((self.proposal_count(), self.queued), (2, []))
        self.assertEqual(self.tree(), tree)


def copy_removals(summary):
    return [
        (entry["feed_id"], entry["from"], entry["to"])
        for entry in summary["proposal"]["moves"]
        if entry.get("removes_copy")
    ]


class Test_ChosenFolder(ViewsTestCase):
    def test_a_move_the_reader_sends_to_a_folder_the_proposal_leaves_alone_lands_there(self):
        # Reading holds a site of its own, so the proposal leaves it alone.
        loose = self.add_site("Loose Site")
        self.set_tree(
            [
                {"Tech": [self.gadgets, self.phones, self.laptops]},
                {"Sorted": [self.notes]},
                {"Reading": [loose]},
            ]
        )
        proposal = self.propose_ready()
        self.assertEqual(proposal["proposal"]["folders"]["e2"], {"path": ["Reading"]})
        gadgets_move = move_id(proposal, self.gadgets)

        unknown = self.decide(proposal["id"], {"moves": {gadgets_move: {"to": "e9"}}})
        self.assertEqual(unknown["decisions"]["moves"], {})
        chosen = self.decide(proposal["id"], {"moves": {gadgets_move: {"to": "e2"}}})
        self.assertEqual(chosen["decisions"]["moves"], {gadgets_move: {"to": "e2"}})

        applied = self.post("apply", proposal_id=proposal["id"])

        self.assertEqual(applied["proposal"]["result"]["redirected"], 1)
        self.assertEqual(
            self.tree(),
            [
                {"Tech": [self.laptops]},
                {"Sorted": [self.notes]},
                {"Reading": [loose, self.gadgets]},
                {"Handsets": [self.phones]},
            ],
        )


class Test_TopLevelCopies(ViewsTestCase):
    def setUp(self):
        super().setUp()
        # The laptop blog and the field notes are at the top level as well as in their folders.
        self.set_tree(
            [
                self.laptops,
                self.notes,
                {"Tech": [self.gadgets, self.phones, self.laptops]},
                {"Sorted": [self.notes]},
            ]
        )

    def test_a_revision_keeps_a_site_at_the_top_level_through_later_revisions_until_asked_otherwise(self):
        original = self.propose_ready()
        self.assertEqual(copy_removals(original), [(self.laptops, "root", "e0"), (self.notes, "root", "e1")])

        # "Why take the laptop blog off the top level? I like one thing there."
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [], "stays": [], "keeps_top_level": [self.laptops]}
        )
        kept = self.revise_ready(original["id"], "Leave the laptop blog at the top level.")

        self.assertEqual(copy_removals(kept), [(self.notes, "root", "e1")])
        self.assertEqual(
            sorted(moves_of(kept["proposal"])),
            sorted(entry for entry in moves_of(original["proposal"]) if entry[0] != self.laptops),
        )

        # A later revision about something else keeps it there.
        self.model.revise = self.changing_revision
        later = self.revise_ready(kept["id"], "Put the field notes with the handsets.")

        self.assertNotIn(self.laptops, [move[0] for move in moves_of(later["proposal"])])

        # Filed in another folder, it is still kept at the top level.
        self.revision_moves = [assign(self.laptops, "t3")]
        elsewhere = self.revise_ready(later["id"], "Put the laptop blog with the handsets.")

        laptop_moves = [move for move in moves_of(elsewhere["proposal"]) if move[0] == self.laptops]
        self.assertEqual(laptop_moves, [(self.laptops, "e0", "n0")])

        # Kept in Tech after all, as a model answers "keep it in Tech", it is still kept at the top level.
        self.revision_moves = [assign(self.laptops, "t1")]
        in_tech = self.revise_ready(elsewhere["id"], "Keep the laptop blog in Tech.")

        self.assertNotIn(self.laptops, [move[0] for move in moves_of(in_tech["proposal"])])

        # Only an answer that takes it off the top level does.
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [], "leaves_top_level": [self.laptops]}
        )
        again = self.revise_ready(in_tech["id"], "Take the laptop blog off the top level after all.")

        self.assertIn((self.laptops, "root", "e0"), copy_removals(again))

    def test_keeping_a_site_only_at_the_top_level_there_cancels_its_move(self):
        loose = self.add_site("Loose Site")
        self.set_tree(
            [loose, self.laptops, self.notes]
            + [{"Tech": [self.gadgets, self.phones, self.laptops]}, {"Sorted": [self.notes]}]
        )
        self.assignments.append(assign(loose, "t1"))
        original = self.propose_ready()
        self.assertIn((loose, "root", "e0"), moves_of(original["proposal"]))

        # "Keep the loose site at the top level", answered with the top-level list alone.
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [], "stays": [], "keeps_top_level": [loose]}
        )
        kept = self.revise_ready(original["id"], "Keep the loose site at the top level.")

        self.assertNotIn(loose, [move[0] for move in moves_of(kept["proposal"])])

    def test_keeping_a_site_in_its_folder_still_takes_it_off_the_top_level(self):
        # The proposal files the laptop blog's Tech copy in Handsets, and its top-level copy with it.
        self.assignments.append(assign(self.laptops, "t3"))
        original = self.propose_ready()
        self.assertIn((self.laptops, "e0", "n0"), moves_of(original["proposal"]))
        self.assertIn((self.laptops, "root", "n0"), copy_removals(original))

        # "Keep the laptop blog in Tech."
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [], "stays": [self.laptops], "keeps_top_level": []}
        )
        kept_in_tech = self.revise_ready(original["id"], "Keep the laptop blog in Tech.")

        laptop_moves = [move for move in moves_of(kept_in_tech["proposal"]) if move[0] == self.laptops]
        self.assertEqual(laptop_moves, [(self.laptops, "root", "e0")])
        self.assertEqual(self.stored(kept_in_tech).answer["kept_at_top_level"], [])

    def test_a_rejected_removal_stays_rejected_when_a_revision_files_the_site_elsewhere(self):
        original = self.propose_ready()
        laptops_copy = next(
            entry["id"] for entry in original["proposal"]["moves"] if entry["feed_id"] == self.laptops
        )
        self.decide(original["id"], {"moves": {laptops_copy: {"arrive": False}}})
        self.revision_moves = [assign(self.laptops, "t3")]

        revision = self.revise_ready(original["id"], "Put the laptop blog with the handsets.")

        removal = next(
            entry
            for entry in revision["proposal"]["moves"]
            if entry["feed_id"] == self.laptops and entry.get("removes_copy")
        )
        self.assertEqual(removal["to"], "n0")
        self.assertEqual(revision["decisions"]["moves"].get(removal["id"]), {"arrive": False})

    def test_a_reader_who_rejects_taking_a_site_off_the_top_level_keeps_it_there(self):
        original = self.propose_ready()
        laptops_copy = next(
            entry["id"] for entry in original["proposal"]["moves"] if entry["feed_id"] == self.laptops
        )
        self.decide(original["id"], {"moves": {laptops_copy: {"arrive": False}}})

        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)

        # The field notes' move off the top level was approved, as every move starts.
        self.assertEqual(homes(self.tree(), self.laptops), [[], ["Tech"]])
        self.assertEqual(homes(self.tree(), self.notes), [["Sorted"]])


def top_folders(folders):
    return sorted(next(iter(item)) for item in folders if isinstance(item, dict))


class Test_DroppedFolderCopies(ViewsTestCase):
    def setUp(self):
        super().setUp()
        # Simon's blog is in Tech and in Blogs / People. The design keeps Blogs / People and makes
        # Handsets but has no Tech, so Tech's other sites go to Handsets and Simon's blog is filed where
        # it already is, as the model filed it in the proposal this was reported on.
        self.simon = self.add_site("Simon Willison's Weblog")
        self.set_tree(
            [
                {"Tech": [self.gadgets, self.phones, self.laptops, self.simon]},
                {"Blogs": [{"People": [self.notes, self.simon]}]},
            ]
        )
        self.targets = [
            target("t1", "Blogs", continues=["e1"]),
            target("t2", "People", parent="t1", continues=["e2"]),
            target("t3", "Handsets"),
        ]
        self.assignments = [assign(feed_id, "t3") for feed_id in (self.gadgets, self.phones, self.laptops)]
        self.assignments.append(assign(self.simon, "t2", reason="Tech folder is being removed"))

    def removal_id(self, summary):
        return next(
            entry["id"]
            for entry in summary["proposal"]["moves"]
            if entry["feed_id"] == self.simon and entry.get("removes_copy")
        )

    def test_a_site_also_in_a_kept_folder_leaves_the_folder_the_design_drops_and_the_folder_goes(self):
        original = self.propose_ready()

        self.assertEqual(copy_removals(original), [(self.simon, "e0", "e2")])
        self.assertIn(
            ("remove", "e0"), [(entry["type"], entry["folder"]) for entry in original["proposal"]["ops"]]
        )
        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)
        self.assertEqual(top_folders(self.tree()), ["Blogs", "Handsets"])
        self.assertEqual(homes(self.tree(), self.simon), [["Blogs", "People"]])

    def test_a_reader_who_turns_the_removal_down_keeps_the_site_in_both_and_the_folder(self):
        original = self.propose_ready()
        self.decide(original["id"], {"moves": {self.removal_id(original): {"arrive": False}}})

        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)

        self.assertEqual(top_folders(self.tree()), ["Blogs", "Handsets", "Tech"])
        self.assertEqual(homes(self.tree(), self.simon), [["Tech"], ["Blogs", "People"]])
        self.assertEqual(homes(self.tree(), self.gadgets), [["Handsets"]])

    def test_a_revision_whose_design_drops_the_folder_keeps_the_removal_and_the_readers_no(self):
        original = self.propose_ready()
        self.decide(original["id"], {"moves": {self.removal_id(original): {"arrive": False}}})
        self.revision_moves = [assign(self.notes, "t3")]

        revision = self.revise_ready(original["id"], "Put the field notes in Handsets.")

        self.assertEqual(copy_removals(revision), [(self.simon, "e0", "e2")])
        self.assertEqual(revision["decisions"]["moves"], {self.removal_id(revision): {"arrive": False}})

    def test_a_site_also_at_the_top_level_is_said_to_stay_in_the_folder_the_design_keeps(self):
        self.set_tree([self.simon] + self.tree())

        original = self.propose_ready()

        # Its top-level copy goes too, and both removals name Blogs / People, not the Tech that goes.
        self.assertEqual(copy_removals(original), [(self.simon, "root", "e2"), (self.simon, "e0", "e2")])

    def file_into_a_third_folder(self, kept_first):
        """Propose filing Simon's blog, in Tech and in Blogs / People, into the new Handsets folder,
        with Blogs / People before Tech in the tree or after it, apply it, and check that the move
        takes the Tech copy, so the site ends in Blogs / People and Handsets and Tech goes."""
        tech = {"Tech": [self.gadgets, self.phones, self.laptops, self.simon]}
        blogs = {"Blogs": [{"People": [self.notes, self.simon]}]}
        self.set_tree([blogs, tech] if kept_first else [tech, blogs])
        blogs_key, people_key, tech_key = ("e0", "e1", "e2") if kept_first else ("e1", "e2", "e0")
        self.targets = [
            target("t1", "Blogs", continues=[blogs_key]),
            target("t2", "People", parent="t1", continues=[people_key]),
            target("t3", "Handsets"),
        ]
        self.assignments = [
            assign(feed_id, "t3") for feed_id in (self.gadgets, self.phones, self.laptops, self.simon)
        ]

        original = self.propose_ready()

        simon_moves = [
            (entry["from"], entry["to"], entry.get("removes_copy", False))
            for entry in original["proposal"]["moves"]
            if entry["feed_id"] == self.simon
        ]
        self.assertEqual(simon_moves, [(tech_key, "n0", False)])
        self.assertIn(
            ("remove", tech_key), [(entry["type"], entry["folder"]) for entry in original["proposal"]["ops"]]
        )
        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)
        self.assertEqual(top_folders(self.tree()), ["Blogs", "Handsets"])
        self.assertEqual(homes(self.tree(), self.simon), [["Blogs", "People"], ["Handsets"]])

    def test_a_site_filed_elsewhere_leaves_the_dropped_folder_though_the_kept_one_comes_first(self):
        self.file_into_a_third_folder(kept_first=True)

    def test_a_site_filed_elsewhere_leaves_the_dropped_folder_when_it_comes_first(self):
        self.file_into_a_third_folder(kept_first=False)

    def test_a_site_a_revision_keeps_where_it_is_stays_in_the_dropped_folder_too(self):
        # The proposal files Simon's blog into Handsets, which takes its Tech copy there.
        self.assignments[-1] = assign(self.simon, "t3")
        original = self.propose_ready()
        self.assertIn((self.simon, "e0", "n0"), moves_of(original["proposal"]))
        self.model.revise = lambda content: answer(
            {"targets": design_in(content), "assignments": [], "stays": [self.simon]}
        )

        kept = self.revise_ready(original["id"], "Leave Simon's blog where it is.")
        self.revision_moves = [assign(self.notes, "t3")]
        self.model.revise = self.changing_revision
        later = self.revise_ready(kept["id"], "Put the field notes in Handsets.")

        for revision in (kept, later):
            self.assertNotIn(self.simon, [move[0] for move in moves_of(revision["proposal"])])
            self.assertNotIn(
                ("remove", "e0"), [(op["type"], op["folder"]) for op in revision["proposal"]["ops"]]
            )
        self.assertEqual(self.post("apply", proposal_id=later["id"])["code"], 1)
        self.assertEqual(homes(self.tree(), self.simon), [["Tech"], ["Blogs", "People"]])

    def test_a_site_the_answer_does_not_file_stays_in_the_dropped_folder_and_keeps_it(self):
        self.assignments = self.assignments[:3]

        original = self.propose_ready()

        self.assertNotIn(self.simon, [move[0] for move in moves_of(original["proposal"])])
        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)
        self.assertEqual(top_folders(self.tree()), ["Blogs", "Handsets", "Tech"])
        self.assertEqual(homes(self.tree(), self.simon), [["Tech"], ["Blogs", "People"]])

    def test_a_site_filed_into_the_dropped_folder_by_its_key_keeps_its_copy_there(self):
        self.assignments[-1] = assign(self.simon, "e0")

        original = self.propose_ready()

        self.assertNotIn(self.simon, [move[0] for move in moves_of(original["proposal"])])
        self.assertNotIn(("remove", "e0"), [(op["type"], op["folder"]) for op in original["proposal"]["ops"]])
        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)
        self.assertEqual(homes(self.tree(), self.simon), [["Tech"], ["Blogs", "People"]])

    def test_a_site_in_two_folders_the_design_keeps_stays_in_both(self):
        self.targets.append(target("t4", "Tech", continues=["e0"]))

        original = self.propose_ready()

        self.assertNotIn(self.simon, [move[0] for move in moves_of(original["proposal"])])
        self.assertNotIn("remove", [entry["type"] for entry in original["proposal"]["ops"]])

    def test_a_site_whose_other_copy_is_in_a_locked_folder_keeps_its_copy_in_the_dropped_folder(self):
        self.post("locks", keep='[["Blogs", "People"]]', skip="[]")
        self.targets = [target("t1", "Blogs", continues=["e1"]), target("t3", "Handsets")]
        self.assignments = self.assignments[:3]

        original = self.propose_ready()

        self.assertNotIn(self.simon, [move[0] for move in moves_of(original["proposal"])])
        self.assertNotIn("remove", [entry["type"] for entry in original["proposal"]["ops"]])
        self.assertEqual(self.post("apply", proposal_id=original["id"])["code"], 1)
        self.assertEqual(homes(self.tree(), self.simon), [["Tech"], ["Blogs", "People"]])


class Test_FolderSize(ViewsTestCase):
    def test_a_folder_size_the_dialog_does_not_offer_is_refused_and_starts_nothing(self):
        for value in ("15", "55", "210", "-10", "fifty", "50.0"):
            refused = self.post("propose", level="reorganize", max_folder_sites=value)

            self.assertEqual((refused["code"], refused["reason"]), (-1, "unknown_folder_size"), value)
        self.assertEqual((self.queued, self.proposal_count()), ([], 0))

    def test_without_a_folder_size_the_proposal_splits_at_the_default(self):
        proposal = self.propose_ready()

        self.assertEqual(proposal["max_folder_sites"], 50)
        [design] = [call for call in self.model.calls if call["designs"]]
        self.assertIn("50", design["system"])

    def test_the_chosen_folder_size_reaches_the_design_call_and_a_revision_keeps_it(self):
        for size in ("120", "0"):
            started = self.post("propose", level="reorganize", max_folder_sites=size)
            self.run_queued()
            proposal = self.status()["proposal"]

            self.assertEqual((started["code"], proposal["max_folder_sites"]), (1, int(size)))
            design = [call for call in self.model.calls if call["designs"]][-1]
            self.assertNotIn("50", design["system"])
            revision = self.revise_ready(proposal["id"], "Fewer folders.")
            self.assertEqual(revision["max_folder_sites"], int(size))
            # The revise call is told the reader's size, and none at all for no limit.
            revise = self.model.revise_calls()[-1]
            self.assertNotIn("50", revise["system"])
            self.assertEqual("120" in revise["system"], size == "120")

    def test_a_tidy_revision_is_told_no_folder_size(self):
        # A tidy proposal's folders stay as they are, so a size could only make the model split one.
        self.assignments = [assign(self.gadgets, "e1")]
        original = self.propose_ready(level="tidy")

        self.revise_ready(original["id"], "Put the phone blog in Sorted.")

        self.assertNotIn("50", self.model.revise_calls()[-1]["system"])


class Test_RevisionLimits(ViewsTestCase):
    def test_without_archive_a_reader_who_used_the_months_proposal_still_revises_and_uses_nothing(self):
        self.set_plan(self.user, archive=False)
        with self.at(datetime.datetime(2026, 11, 10, 12, 0)):
            original = self.propose_ready()
            self.assertEqual(self.post("propose", level="reorganize")["reason"], "monthly_limit")
            limits = self.status()["limits"]
            revision = original
            for request in ("Fewer folders.", "Now split Tech.", "One more.", "And one more."):
                revision = self.revise_ready(revision["id"], request)
            self.model.revise = lambda content: declined()
            self.post("revise", proposal_id=revision["id"], request="Once more.")
            self.run_queued()

            self.assertEqual(self.status()["limits"], limits)
        with self.at(datetime.datetime(2026, 12, 2, 12, 0)):
            self.assertEqual(self.post("propose", level="reorganize")["code"], 1)

    def add_revisions(self, revised, dates, error=generate.MODEL_FAILED):
        """A revision of `revised` started at each of `dates` that has since failed with `error`."""
        for created in dates:
            MReorganizeProposal(
                user_id=self.user.pk,
                status=FAILED,
                error=error,
                level=revised["level"],
                revises=revised["id"],
                revision_request="Fewer folders.",
                created_date=created,
                updated_date=created,
            ).save()

    def test_revisions_stop_at_the_daily_ceiling_until_the_oldest_is_a_day_old(self):
        with self.at(datetime.datetime(2026, 11, 10, 12, 0)):
            original = self.propose_ready()
        # The ceiling's worth of revisions that asked the model, a minute apart from 13:00, and two
        # that failed before asking it anything, which count toward nothing.
        first = datetime.datetime(2026, 11, 10, 13, 0)
        self.add_revisions(
            original, [first + datetime.timedelta(minutes=i) for i in range(usage.DAILY_REVISIONS)]
        )
        later = first + datetime.timedelta(hours=2)
        self.add_revisions(original, [later], error=generate.NO_API_KEY)
        self.add_revisions(original, [later], error=apply.NOT_FOUND)

        with self.at(datetime.datetime(2026, 11, 11, 12, 30)):
            refused = self.post("revise", proposal_id=original["id"], request="Fewer folders.")
        self.assertEqual(
            (refused["code"], refused["reason"], refused["next_date"], refused["limit"]),
            (-1, "daily_revisions", "2026-11-11T13:00:00Z", usage.DAILY_REVISIONS),
        )
        self.assertEqual(self.queued, [])

        with self.at(datetime.datetime(2026, 11, 11, 13, 0, 30)):
            started = self.post("revise", proposal_id=original["id"], request="Fewer folders.")
        self.assertEqual(started["code"], 1, started)

    def test_a_reader_at_the_revision_ceiling_can_still_start_a_proposal(self):
        with self.at(datetime.datetime(2026, 11, 10, 12, 0)):
            original = self.propose_ready()
        first = datetime.datetime(2026, 11, 10, 13, 0)
        self.add_revisions(
            original, [first + datetime.timedelta(minutes=i) for i in range(usage.DAILY_REVISIONS)]
        )

        with self.at(datetime.datetime(2026, 11, 11, 11, 0)):
            self.assertEqual(
                self.post("revise", proposal_id=original["id"], request="Again.")["reason"], "daily_revisions"
            )
            self.assertEqual(self.status()["limits"]["remaining"], usage.DAILY_RUNS - 1)
            started = self.post("propose", level="reorganize")

        self.assertEqual(started["code"], 1, started)

    def test_a_reader_out_of_daily_runs_still_revises_and_revisions_use_none_of_them(self):
        with self.at(datetime.datetime(2026, 11, 10, 12, 0)), patch.object(usage, "DAILY_RUNS", 2):
            original = self.propose_ready()
            revision = self.revise_ready(original["id"], "Fewer folders.")
            revise = self.model.revise
            self.model.revise = lambda content: declined()
            self.post("revise", proposal_id=revision["id"], request="Fewer still.")
            self.run_queued()
            self.assertEqual(self.status()["limits"]["remaining"], 1)

            self.model.revise = revise
            second = self.propose_ready()
            self.assertEqual(self.status()["limits"]["remaining"], 0)
            self.revise_ready(second["id"], "Fewer folders.")


class Test_OrganizePrompt(TestCase):
    """The growth prompt that invites readers into Reorganize with AI: the share of readers each page
    tells it to reach (NEWSBLUR.Globals in templates/base.html, from apps/reorganize/rollout.py), and
    the counts POST /reorganize/prompt keeps (prompt_event).

    The rollout's start and the daily counts live in the test MongoDB, which other test runs share,
    so each test removes both first and after, along with the start this process keeps, and dates
    its events years from today.
    """

    DAY = datetime.date(2031, 3, 15)
    LATER = datetime.timedelta(days=4)

    def setUp(self):
        self.archive = self.make_reader("reorganize_prompt_archive", is_archive=True)
        self.pro = self.make_reader("reorganize_prompt_pro", is_pro=True)
        self.free = self.make_reader("reorganize_prompt_free")
        self.forget_prompt()
        self.addCleanup(self.forget_prompt)
        # Sessions live in the Redis the dev server shares, and logging out deletes this one.
        self.addCleanup(self.client.logout)

    def make_reader(self, username, is_archive=False, is_pro=False):
        user = User.objects.create_user(username=username, password="test")
        Profile.objects.filter(user=user).update(is_premium=True, is_archive=is_archive, is_pro=is_pro)
        return user

    def forget_prompt(self):
        MStatistics.objects(key=rollout.START_KEY).delete()
        rollout.forget_start()
        MReorganizePromptDay.objects.delete()

    def on(self, day):
        """Run at noon UTC on `day`."""
        moment = datetime.datetime.combine(day, datetime.time(12, 0))
        return patch.object(usage, "clock", lambda: moment)

    def page_share(self, day):
        """The share the reader's page carries on `day`, as JavaScript reads it."""
        self.client.force_login(self.free)
        with self.on(day):
            response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        found = re.search(r"'organize_prompt_percent'\s*:\s*([^,}\n]*)", response.content.decode())
        self.assertIsNotNone(found)
        return json.loads(found.group(1))

    def mongodb_failing(self, reads):
        """MongoDB refusing what the rollout asks of it: every read when `reads`, else only the write
        that records a start, after a read that found none."""
        failing = Mock()
        failing.get.side_effect = ServerSelectionTimeoutError("no primary") if reads else None
        failing.get.return_value = None
        failing.objects.side_effect = ServerSelectionTimeoutError("no primary")
        return patch.object(rollout, "MStatistics", failing)

    def record_elsewhere(self, day):
        """Record the start as another process does, without this process learning of it."""
        MStatistics.set(rollout.START_KEY, day.isoformat())

    def post_event(self, reader, event):
        self.client.force_login(reader)
        return self.client.post("/reorganize/prompt", {"event": event}).json()

    def counts(self, day):
        day_doc = MReorganizePromptDay.objects(date=day.isoformat()).first()
        return day_doc.counts if day_doc else None

    def test_page_gives_the_share_as_a_number_javascript_reads(self):
        rollout.record_start(self.DAY - datetime.timedelta(days=10))

        share = self.page_share(self.DAY)

        # A JSON number is what a JavaScript object literal reads as one; a quoted value would be a
        # string, which reader_growth_prompts.js treats as no rollout at all.
        self.assertEqual(share, 21)
        self.assertIsInstance(share, int)

    def test_page_still_renders_and_reaches_nobody_when_the_start_cannot_be_read_or_recorded(self):
        for reads in (True, False):
            with self.subTest(reads_fail=reads), self.mongodb_failing(reads):
                self.assertEqual(self.page_share(self.DAY), 0)

    def test_once_read_or_recorded_the_start_keeps_the_share_growing_without_mongodb(self):
        # Read: another process recorded the start ten days before.
        self.record_elsewhere(self.DAY - datetime.timedelta(days=10))
        self.assertEqual(self.page_share(self.DAY), 21)
        with self.mongodb_failing(reads=True):
            self.assertEqual(self.page_share(self.DAY + self.LATER), 29)

        # Recorded: this process served the rollout's first page.
        self.forget_prompt()
        self.assertEqual(self.page_share(self.DAY), 1)
        with self.mongodb_failing(reads=True):
            self.assertEqual(self.page_share(self.DAY + self.LATER), 9)

    @override_settings(SERVER_NAME="hstaging")
    def test_staging_never_records_and_picks_up_the_start_production_records_later(self):
        self.assertEqual(self.page_share(self.DAY), 0)
        self.assertIsNone(MStatistics.get(rollout.START_KEY))

        # Production, a separate process on the databases staging shares, serves its first page.
        self.record_elsewhere(self.DAY)

        self.assertEqual(self.page_share(self.DAY + self.LATER), 9)

    def test_each_event_counts_once_on_its_day_under_the_readers_plan(self):
        with self.on(self.DAY):
            for reader, event in (
                (self.archive, "shown"),
                (self.archive, "clicked"),
                (self.pro, "shown"),
                (self.free, "shown"),
                (self.free, "dismissed"),
            ):
                self.assertEqual(self.post_event(reader, event)["code"], 1)
        with self.on(self.DAY + datetime.timedelta(days=1)):
            self.post_event(self.free, "shown")

        # Pro counts with Archive, the plans that may apply a proposal.
        self.assertEqual(
            self.counts(self.DAY),
            {"shown": {"archive": 2, "other": 1}, "clicked": {"archive": 1}, "dismissed": {"other": 1}},
        )
        self.assertEqual(self.counts(self.DAY + datetime.timedelta(days=1)), {"shown": {"other": 1}})

    def follow_sites(self, reader, count, muted=0):
        """Subscribe `reader` to `count` sites, the last `muted` of them muted."""
        for index in range(count):
            feed_id = PROMPT_FEED_ID + index
            feed, _ = Feed.objects.get_or_create(
                pk=feed_id,
                defaults={
                    "feed_address": "https://prompt-%s.example.com/rss" % feed_id,
                    "feed_link": "https://prompt-%s.example.com/" % feed_id,
                    "feed_title": "Prompt Site %s" % index,
                },
            )
            UserSubscription.objects.create(user=reader, feed=feed, active=index < count - muted)
        UserSubscriptionFolders.objects.update_or_create(
            user=reader, defaults={"folders": json.dumps([PROMPT_FEED_ID + index for index in range(count)])}
        )

    def prompt_due(self, reader):
        """What each form of the feed list tells `reader`'s apps about the prompt."""
        self.client.force_login(reader)
        due = set()
        for url in ("/reader/feeds", "/reader/feeds?flat=true"):
            response = self.client.get(url, HTTP_USER_AGENT="NewsBlur iOS App")
            self.assertEqual(response.status_code, 200, url)
            due.add(response.json()["organize_prompt_due"])
        self.assertEqual(len(due), 1, "both forms agree")
        return due.pop()

    def test_the_apps_show_the_prompt_until_it_is_shown_once_or_reorganize_is_opened(self):
        # Fifty days in, the rollout reaches everyone.
        rollout.record_start(self.DAY - datetime.timedelta(days=50))
        for reader in (self.archive, self.free):
            self.follow_sites(reader, 20)
        self.follow_sites(self.pro, 20, muted=1)

        with self.on(self.DAY):
            self.assertEqual([self.prompt_due(reader) for reader in (self.archive, self.free)], [True, True])
            # Too few sites for organizing to help: a muted site doesn't count.
            self.assertFalse(self.prompt_due(self.pro))

            # One app shows the prompt, and another reader opens Reorganize with AI on any client.
            self.post_event(self.free, "shown")
            self.client.force_login(self.archive)
            self.assertEqual(self.client.get("/reorganize/status").json()["code"], 1)

            self.assertEqual(
                [self.prompt_due(reader) for reader in (self.archive, self.free)], [False, False]
            )

    def test_marking_the_prompt_seen_keeps_a_setting_the_reader_saved_meanwhile(self):
        reader = User.objects.get(pk=self.free.pk)
        self.assertNotIn(rollout.PROMPT_PREFERENCE, json.loads(reader.profile.preferences or "{}"))
        # Another request, /profile/set_preference, saves a setting after this one read the profile.
        Profile.objects.filter(user=reader).update(preferences=json.dumps({"timezone": "Europe/Paris"}))

        with self.on(self.DAY):
            rollout.record_prompt_seen(reader)

        stored = json.loads(Profile.objects.get(user=reader).preferences)
        self.assertEqual(stored["timezone"], "Europe/Paris")
        self.assertIn(rollout.PROMPT_PREFERENCE, stored)

    def test_an_unknown_event_or_a_signed_out_request_counts_nothing(self):
        with self.on(self.DAY):
            self.assertEqual(self.post_event(self.free, "opened")["code"], -1)
            self.assertEqual(self.client.post("/reorganize/prompt", {}).json()["code"], -1)
            self.client.logout()
            self.assertEqual(self.client.post("/reorganize/prompt", {"event": "shown"}).status_code, 403)

        self.assertEqual(MReorganizePromptDay.objects.count(), 0)
