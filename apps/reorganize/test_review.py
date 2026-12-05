"""Tests for the rules apps/reorganize/review.py and apps/reorganize/intents.py work out for every
client: what a reader's taps on the review of a proposal decide, and what the review then shows.

Each test builds a folder tree and a proposal, taps through apps/reorganize/intents.py as a client's
intents do, and reads the review every client renders (Review.to_json()). The endpoints that carry
them are tested in apps/reorganize/test_views.py.
"""

import unittest

from apps.reorganize import intents, review
from apps.reorganize.decisions import merge_decisions
from apps.reorganize.test_plan import dead_site, move, new_folder, op

NO_LOCKS = {"keep": [], "skip": []}
A, B, C = '["A"]', '["B"]', '["C"]'


def feeds_in(tree):
    found = []
    for item in tree:
        if isinstance(item, dict):
            for children in item.values():
                found.extend(feeds_in(children))
        else:
            found.append(item)
    return found


def proposal_for(paths, ops=(), moves=(), dead=(), adds=(), new_folders=None):
    """A proposal whose existing folders are `paths`, keyed e0, e1... in order."""
    folders = {"e%s" % index: {"path": list(path)} for index, path in enumerate(paths)}
    folders.update(new_folders or {})
    return {
        "folders": folders,
        "ops": list(ops),
        "moves": list(moves),
        "dead": list(dead),
        "adds": list(adds),
    }


def removal(move_id, feed_id, source, destination):
    """A move that takes away an extra copy of a site, keeping the one in `destination`."""
    return dict(move(move_id, feed_id, source, destination), reason="", removes_copy=True)


def quiet_site(dead_id, feed_id, suggest="mute"):
    return dict(dead_site(dead_id, feed_id, suggest), cause="quiet")


def suggestion(add_id, feed_id, destination, rank):
    return {"id": add_id, "feed_id": feed_id, "to": destination, "rank": rank, "reason": "fits"}


class Reader:
    """A reader reviewing `proposal` for their stored folders `tree`, every site of which they follow.
    tap() sends one intent as a client does, and review() is what every client is then sent."""

    def __init__(self, tree, proposal, decisions=None, level="some", locks=NO_LOCKS):
        sites = {feed_id: {"title": "Site %s" % feed_id, "active": True} for feed_id in feeds_in(tree)}
        described = {
            str(entry["feed_id"]): {"id": entry["feed_id"], "feed_title": "Suggested %s" % entry["feed_id"]}
            for entry in proposal["adds"]
        }

        def make_review(proposal_decisions, review_level, hand_kept):
            return review.Review(
                proposal,
                proposal_decisions,
                review_level,
                hand_kept,
                tree,
                review.read_locks(locks),
                sites,
                described,
                {"can_apply": True, "sites_left": None},
            )

        self.state = intents.State(
            make_review, proposal, merge_decisions(decisions or {}, {}, proposal), level, []
        )

    def tap(self, do, **fields):
        actions = intents.parse_actions([dict(fields, do=do)])
        assert actions is not None, fields
        intents.apply_intents(self.state, actions)
        return self

    def review(self, preview=False):
        return self.state.review.to_json(preview=preview)

    def item(self, section, item_id):
        return next(entry for entry in self.review()[section] if entry["id"] == item_id)

    def preview_site(self, feed_id):
        def walk(nodes):
            for node in nodes:
                for site in node["sites"]:
                    if site["feed_id"] == feed_id:
                        yield site
                yield from walk(node["children"])

        return next(walk(self.review(preview=True)["preview"]["folders"]))


class Test_CopyRemovals(unittest.TestCase):
    def test_a_taken_away_copy_is_kept_where_the_site_stays_or_where_the_move_names_when_nowhere(self):
        # Site 1 is at the top level and in A. Its copy in A is filed in B, so the top-level one goes.
        tree = [1, {"A": [1, 2]}, {"B": [3]}]
        proposal = proposal_for(
            [["A"], ["B"]],
            moves=[move("m1", 1, "e0", "e1"), removal("m2", 1, "root", "e1")],
            dead=[quiet_site("d1", 1, suggest="keep")],
        )
        reader = Reader(tree, proposal)
        self.assertEqual(reader.item("moves", "m2")["kept_in"], B)

        # With the filing turned down, the site stays in A, which keeps it.
        reader.tap("toggle_move", id="m1")
        self.assertEqual(reader.item("moves", "m2")["kept_in"], A)
        self.assertTrue(reader.item("moves", "m2")["happens"])

        # Unsubscribed, the site is left in no folder, and the copy is said to be kept where the
        # move names rather than nowhere.
        reader.tap("dead", id="d1", value="unsubscribe")
        self.assertEqual(reader.item("moves", "m2")["kept_in"], B)


class Test_ChosenFolders(unittest.TestCase):
    def setUp(self):
        self.tree = [{"A": [1, 2]}, {"B": [3]}]
        self.proposal = proposal_for(
            [["A"], ["B"]],
            ops=[op("o1", "create", "n1")],
            moves=[move("m1", 1, "e0", "e1"), move("m2", 2, "e0", "n1")],
            new_folders={"n1": new_folder("C")},
        )

    def test_a_move_brought_back_after_its_chosen_folder_is_turned_down_goes_to_the_proposals(self):
        reader = Reader(self.tree, self.proposal).tap("choose_folder", id="m1", key="n1")
        self.assertEqual(reader.item("moves", "m1")["destination_id"], "n1")

        # Turning the new folder down turns down every move into it, the reader's choice too.
        reader.tap("toggle_op", id="o1")
        self.assertTrue(reader.item("moves", "m1")["turned_down"])

        reader.tap("toggle_move", id="m1")

        brought_back = reader.item("moves", "m1")
        self.assertEqual(
            (brought_back["destination_id"], brought_back["redirected"], brought_back["happens"]),
            (B, False, True),
        )
        # The folder the reader turned down stays turned down, with the move the proposal sent there.
        self.assertFalse(reader.item("ops", "o1")["approved"])
        self.assertTrue(reader.item("moves", "m2")["turned_down"])

    def test_a_site_accepted_into_a_turned_down_new_folder_brings_it_back_with_only_that_site(self):
        # D is a new folder inside the new folder C. One site is offered to D and two to C.
        tree = [{"A": [1, 2, 3]}]
        proposal = proposal_for(
            [["A"]],
            ops=[op("o1", "create", "n1"), op("o2", "create", "n2")],
            moves=[move("m1", 1, "e0", "n2"), move("m2", 2, "e0", "n1"), move("m3", 3, "e0", "n1")],
            new_folders={"n1": new_folder("C"), "n2": new_folder("D", parent="n1")},
        )
        reader = Reader(tree, proposal).tap("toggle_op", id="o1")
        self.assertEqual(
            [reader.item("moves", move_id)["turned_down"] for move_id in ("m1", "m2", "m3")], [True] * 3
        )

        reader.tap("toggle_move", id="m1")

        result = reader.review()
        self.assertTrue(reader.item("ops", "o1")["approved"])
        self.assertEqual(
            [reader.item("moves", move_id)["turned_down"] for move_id in ("m1", "m2", "m3")],
            [False, True, True],
        )
        self.assertEqual((result["folders"]["n1"]["after"], result["folders"]["n2"]["after"]), (0, 1))
        self.assertTrue(result["folders"]["n2"]["exists"])


class Test_BulkChoices(unittest.TestCase):
    def test_a_folders_merge_row_governs_its_leaving_sites_so_a_bulk_choice_leaves_them_to_it(self):
        # A merges into B: site 1 goes with the merge, and sites 2 and 4 are filed in C.
        tree = [{"A": [1, 2, 4]}, {"B": [3]}, {"C": [5]}]
        proposal = proposal_for(
            [["A"], ["B"], ["C"]],
            ops=[op("o1", "merge", "e0", into="e1")],
            moves=[
                dict(move("m1", 1, "e0", "e1"), reason=""),
                move("m2", 2, "e0", "e2"),
                move("m3", 4, "e0", "e2"),
            ],
        )
        reader = Reader(tree, proposal)
        [card] = [card for card in reader.review()["cards"] if card["folder_id"] == A]
        everything = card["bulk_by_filter"]["all"]
        self.assertEqual((everything["bulk"]["leaving"], everything["bulk_counts"]["leaving"]), (["keep"], 2))

        reader.tap("bulk", folder_id=A, choice="keep")

        self.assertEqual(
            [reader.item("moves", move_id)["turned_down"] for move_id in ("m1", "m2", "m3")],
            [False, True, True],
        )
        self.assertEqual(reader.item("ops", "o1")["blocked"], {"code": "not_empty", "count": 2})

    def test_a_bulk_choice_under_a_filter_covers_only_the_rows_that_filter_shows(self):
        tree = [{"A": [1, 2, 3, 4, 5]}, {"B": [6]}]
        proposal = proposal_for([["A"], ["B"]], moves=[move("m%s" % n, n, "e0", "e1") for n in range(1, 6)])
        # Two moves are turned down, two made into copies, and one is left as proposed.
        decisions = {
            "moves": {
                "m1": {"arrive": False},
                "m2": {"arrive": False},
                "m3": {"arrive": True, "leave": False},
                "m4": {"arrive": True, "leave": False},
            }
        }
        reader = Reader(tree, proposal, decisions)
        [card] = [card for card in reader.review()["cards"] if card["folder_id"] == B]
        self.assertEqual(card["bulk_by_filter"]["both"]["bulk"]["arriving"], ["reject"])
        self.assertEqual(card["bulk_by_filter"]["both"]["bulk_counts"]["arriving"], 2)

        reader.tap("bulk", folder_id=B, choice="reject", filter="both")

        outcomes = [reader.item("moves", "m%s" % n)["outcome"] for n in range(1, 6)]
        self.assertEqual(outcomes, ["stay", "stay", "stay", "stay", "move"])


class Test_DeadSites(unittest.TestCase):
    def setUp(self):
        self.tree = [{"A": [1, 2, 3]}]
        self.proposal = proposal_for([["A"]], dead=[quiet_site("d1", 1), quiet_site("d2", 2)])

    def test_sites_kept_one_by_one_keep_their_own_undo_until_their_groups_switch_takes_them(self):
        reader = (
            Reader(self.tree, self.proposal)
            .tap("dead", id="d1", value="keep")
            .tap("dead", id="d2", value="keep")
        )

        # Every site of the group is kept, as the group's Keep would have it, but each by its own
        # control, so each keeps the Final preview's ✗ that undoes it.
        self.assertEqual(
            [reader.item("dead", dead_id)["kept_by_hand"] for dead_id in ("d1", "d2")], [True, True]
        )
        self.assertEqual(reader.preview_site(1)["change"], {"kind": "dead", "id": "d1"})

        reader.tap("dead_group", group="quiet", value="keep")

        self.assertEqual(
            [reader.item("dead", dead_id)["kept_by_hand"] for dead_id in ("d1", "d2")], [False, False]
        )
        self.assertIsNone(reader.preview_site(1)["change"])
        self.assertEqual(reader.review()["dead_groups"][0]["pressed"], "keep")

    def test_a_site_kept_by_hand_goes_back_to_what_the_rest_of_its_group_has(self):
        reader = Reader(self.tree, self.proposal).tap("dead", id="d1", value="keep")
        reader.tap("dead", id="d2", value="unsubscribe")

        reader.tap("preview_change", kind="dead", id="d1")

        dead = reader.item("dead", "d1")
        self.assertEqual((dead["action"], dead["kept_by_hand"]), ("unsubscribe", False))


class Test_SuggestedSitesLevel(unittest.TestCase):
    def test_a_lower_level_hides_sites_past_it_and_keeps_their_decisions_for_when_it_comes_back(self):
        tree = [{"A": [1]}, {"B": [2]}]
        proposal = proposal_for(
            [["A"], ["B"]],
            moves=[move("m1", 1, "e0", "e1")],
            adds=[suggestion("a1", 101, "e0", 1), suggestion("a2", 102, "e0", 2)],
        )
        reader = Reader(tree, proposal, level="some").tap("toggle_add", id="a2")

        # A change made while the site is out of play leaves its decision alone.
        reader.tap("level", value="few").tap("toggle_move", id="m1")
        hidden = reader.item("adds", "a2")
        self.assertEqual((hidden["in_play"], hidden["filters"]), (False, []))
        self.assertEqual(reader.review()["tally"]["suggested"], 1)

        reader.tap("level", value="some")

        self.assertTrue(reader.item("adds", "a2")["rejected"])
        self.assertTrue(reader.item("moves", "m1")["turned_down"])
        self.assertEqual(reader.review()["level"], "some")
