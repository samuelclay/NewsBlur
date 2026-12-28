"""Tests for apps/reorganize/plan.py, which applies a reviewed reorganization to a folder tree."""

import copy
import random
import unittest

from apps.reorganize.plan import (
    FolderTree,
    apply_plan,
    resolve_decisions,
    restore_folders,
    sanitize_proposal,
)

TREE = [
    1,
    2,
    {"Any Broken Feeds": [10, 11, 12, 30, {"Science": [20, 21]}]},
    {"Blogs": [40, 41, 42, {"People": [50, 51]}]},
    {"Bloglets": [60, 61]},
    {"Tech": [30, 31, 32, 33]},
    {"Science": [21, 22]},
    {"mobility": [70]},
    {"Wood": []},
    {"New York": [80]},
    {"Boston": [81]},
]

# Keys a proposal made on TREE uses for its existing folders, in depth-first document order.
PATHS = {
    "e0": ["Any Broken Feeds"],
    "e1": ["Any Broken Feeds", "Science"],
    "e2": ["Blogs"],
    "e3": ["Blogs", "People"],
    "e4": ["Bloglets"],
    "e5": ["Tech"],
    "e6": ["Science"],
    "e7": ["mobility"],
    "e8": ["Wood"],
    "e9": ["New York"],
    "e10": ["Boston"],
}
ABF, ABF_SCIENCE, BLOGS, PEOPLE, BLOGLETS, TECH, SCIENCE, MOBILITY, WOOD, NEW_YORK, BOSTON = PATHS

NO_LOCKS = {"keep": [], "skip": []}


def make_proposal(ops=(), moves=(), dead=(), new_folders=None, adds=()):
    folders = {key: {"path": list(path)} for key, path in PATHS.items()}
    folders.update(new_folders or {})
    return {
        "folders": folders,
        "ops": list(ops),
        "moves": list(moves),
        "dead": list(dead),
        "adds": list(adds),
    }


def add(add_id, feed_id, destination):
    return {"id": add_id, "feed_id": feed_id, "to": destination, "reason": "fits the folder"}


def move(move_id, feed_id, source, destination):
    return {"id": move_id, "feed_id": feed_id, "from": source, "to": destination, "reason": "fits better"}


def op(op_id, op_type, folder, **fields):
    return {"id": op_id, "type": op_type, "folder": folder, "reason": "tidier", **fields}


def new_folder(name, parent="root"):
    return {"name": name, "parent": parent}


def dead_site(dead_id, feed_id, suggest):
    return {"id": dead_id, "feed_id": feed_id, "reason": "no stories in a year", "suggest": suggest}


def locks(keep=(), skip=()):
    return {"keep": [list(path) for path in keep], "skip": [list(path) for path in skip]}


def skips(result):
    return {item["id"]: item["reason"] for item in result.skipped}


def tree_of(result):
    return FolderTree.from_list(result.folders)


def folder_paths(folders):
    return {tuple(path) for path in FolderTree.from_list(folders).folder_keys().values()}


def child_paths(tree, path):
    return [child for child in tree.folder_keys().values() if child[:-1] == list(path)]


def folder_items(folders, *path):
    items = folders
    for name in path:
        items = next(item[name] for item in items if isinstance(item, dict) and name in item)
    return items


class Test_FolderTree(unittest.TestCase):
    def test_same_named_sibling_folders_are_merged_on_load(self):
        stored = [{"News": [1, 2]}, 3, {"News": [2, 4, {"Local": [5]}]}, {"News": [{"Local": [6]}]}]

        self.assertEqual(FolderTree.from_list(stored).to_list(), [{"News": [1, 2, 4, {"Local": [5, 6]}]}, 3])

        proposal = {
            "folders": {"e1": {"path": ["News", "Local"]}},
            "ops": [],
            "moves": [move("m1", 6, "e1", "root")],
            "dead": [],
        }
        result = apply_plan(stored, proposal, {}, NO_LOCKS)
        self.assertEqual(result.folders, [{"News": [1, 2, 4, {"Local": [5]}]}, 3, 6])


class Test_SiteMoves(unittest.TestCase):
    def test_keep_here_copies_only_with_an_explicit_accept(self):
        proposal = make_proposal(moves=[move("m1", 60, BLOGLETS, TECH)])

        copied = apply_plan(TREE, proposal, {"moves": {"m1": {"arrive": True, "leave": False}}}, NO_LOCKS)
        self.assertEqual(tree_of(copied).feeds_in(["Bloglets"]), [60, 61])
        self.assertEqual(tree_of(copied).feeds_in(["Tech"]), [30, 31, 32, 33, 60])
        self.assertEqual(copied.copied, [(60, ["Bloglets"], ["Tech"])])
        self.assertEqual(copied.moved, [])

        kept = apply_plan(TREE, proposal, {"moves": {"m1": {"leave": False}}}, NO_LOCKS)
        self.assertEqual(kept.folders, TREE)
        resolved = resolve_decisions(proposal, {"moves": {"m1": {"leave": False}}}, TREE, NO_LOCKS)
        self.assertEqual(resolved["moves"], {"m1": "ask"})

    def test_moving_into_a_folder_that_holds_the_site_leaves_one_entry(self):
        proposal = make_proposal(moves=[move("m1", 30, ABF, TECH)])

        result = apply_plan(TREE, proposal, {}, NO_LOCKS)

        # Read the stored list itself, since FolderTree.from_list() in apps/reorganize/plan.py drops
        # repeated ids on load.
        self.assertEqual(folder_items(result.folders, "Tech"), [30, 31, 32, 33])
        self.assertEqual(
            folder_items(result.folders, "Any Broken Feeds"), [10, 11, 12, {"Science": [20, 21]}]
        )
        self.assertEqual(result.moved, [(30, ["Any Broken Feeds"], ["Tech"])])


def copies_proposal(moves, ops=(), new_folders=None):
    """A proposal for a tree of its own: site 1 at the top level and in A, site 2 in A, site 3 in B."""
    folders = {"e0": {"path": ["A"]}, "e1": {"path": ["B"]}, **(new_folders or {})}
    return {"folders": folders, "ops": list(ops), "moves": list(moves), "dead": [], "adds": []}


COPIES_TREE = [1, {"A": [1, 2]}, {"B": [3]}]


def removal(move_id, feed_id, destination):
    return dict(move(move_id, feed_id, "root", destination), reason="", removes_copy=True)


class Test_CopyRemovals(unittest.TestCase):
    """A move marked "removes_copy" takes its site out of its source and adds it nowhere."""

    def test_an_approved_removal_drops_the_copy_and_a_turned_down_one_keeps_it(self):
        proposal = copies_proposal([removal("m1", 1, "e0")])

        approved = apply_plan(COPIES_TREE, proposal, {}, NO_LOCKS)
        rejected = apply_plan(COPIES_TREE, proposal, {"moves": {"m1": {"arrive": False}}}, NO_LOCKS)

        self.assertEqual(approved.folders, [{"A": [1, 2]}, {"B": [3]}])
        self.assertEqual(approved.moved, [(1, [], None)])
        self.assertEqual(rejected.folders, COPIES_TREE)

    def test_a_removal_kept_while_the_merge_it_expects_is_turned_down_adds_the_site_nowhere(self):
        # A merges into B, and the site's top-level copy is expected to end up in B with it.
        proposal = copies_proposal(
            [move("m1", 1, "e0", "e1"), move("m2", 2, "e0", "e1"), removal("m3", 1, "e1")],
            ops=[op("op1", "merge", "e0", into="e1")],
        )
        turned_down = {"ops": {"op1": False}, "moves": {"m1": {"arrive": False}, "m2": {"arrive": False}}}

        everything = apply_plan(COPIES_TREE, proposal, {}, NO_LOCKS)
        merge_rejected = apply_plan(COPIES_TREE, proposal, turned_down, NO_LOCKS)

        self.assertEqual(everything.folders, [{"B": [3, 1, 2]}])
        self.assertEqual(merge_rejected.folders, [{"A": [1, 2]}, {"B": [3]}])
        self.assertEqual(merge_rejected.skipped, [])

    def test_a_removal_kept_while_the_filed_move_it_expects_is_turned_down_adds_the_site_nowhere(self):
        # The site's copy in A is filed in B, and its top-level copy is expected to end up there too.
        proposal = copies_proposal([move("m1", 1, "e0", "e1"), removal("m2", 1, "e1")])

        everything = apply_plan(COPIES_TREE, proposal, {}, NO_LOCKS)
        filing_rejected = apply_plan(COPIES_TREE, proposal, {"moves": {"m1": {"arrive": False}}}, NO_LOCKS)

        self.assertEqual(everything.folders, [{"A": [2]}, {"B": [3, 1]}])
        self.assertEqual(filing_rejected.folders, [{"A": [1, 2]}, {"B": [3]}])

    def test_a_removal_expected_in_a_new_folder_the_reader_turned_down_still_drops_the_copy(self):
        proposal = copies_proposal(
            [move("m1", 1, "e0", "n0"), removal("m2", 1, "n0")],
            ops=[op("op1", "create", "n0")],
            new_folders={"n0": new_folder("C")},
        )

        result = apply_plan(COPIES_TREE, proposal, {"ops": {"op1": False}}, NO_LOCKS)

        self.assertEqual(result.folders, [{"A": [1, 2]}, {"B": [3]}])

    def test_of_two_removals_that_would_leave_a_site_nowhere_only_the_first_is_skipped(self):
        # Each takes away one of the site's two places. The first is checked while the second still
        # leaves, so it is dropped, and once it no longer leaves the top level, the second can.
        from_a = dict(move("m2", 1, "e0", "root"), reason="", removes_copy=True)
        proposal = copies_proposal([removal("m1", 1, "e0"), from_a])

        result = apply_plan(COPIES_TREE, proposal, {}, NO_LOCKS)

        self.assertEqual(result.folders, [1, {"A": [2]}, {"B": [3]}])
        self.assertEqual(result.skipped, [{"id": "m1", "reason": "feed_not_in_folder"}])

    def test_a_removal_that_would_leave_the_site_in_no_folder_is_skipped(self):
        # Since the proposal was made, the reader took the site out of A by hand.
        proposal = copies_proposal([removal("m1", 1, "e0")])
        tree = [1, {"A": [2]}, {"B": [3]}]

        result = apply_plan(tree, proposal, {}, NO_LOCKS)

        self.assertEqual(result.folders, tree)
        self.assertEqual(result.skipped, [{"id": "m1", "reason": "feed_not_in_folder"}])


def chose(move_id, key, **sides):
    """Decisions sending one move to the folder `key` the reader chose instead."""
    return {"moves": {move_id: {"to": key, **sides}}}


class Test_ChosenFolders(unittest.TestCase):
    """A move goes to the folder its decision's "to" names, the reader's choice, when it can."""

    def test_a_move_goes_to_the_folder_the_reader_chose_or_the_top_level(self):
        proposal = make_proposal(moves=[move("m1", 31, TECH, BLOGS)])

        science = apply_plan(TREE, proposal, chose("m1", SCIENCE), NO_LOCKS)
        top = apply_plan(TREE, proposal, chose("m1", "root"), NO_LOCKS)

        self.assertEqual(science.moved, [(31, ["Tech"], ["Science"])])
        self.assertEqual((science.redirected, skips(science)), (1, {}))
        self.assertNotIn(31, tree_of(science).feeds_in(["Blogs"]))
        self.assertIn(31, tree_of(top).feeds_in([]))
        self.assertNotIn(31, tree_of(top).feeds_in(["Tech"]))

    def test_a_site_unsubscribed_as_dead_is_not_counted_as_sent_to_a_chosen_folder(self):
        # Both sites are sent to Science by the reader, and 31 is also unsubscribed as dead, which
        # takes its move out of what the result reports.
        proposal = make_proposal(
            moves=[move("m1", 31, TECH, BLOGS), move("m2", 32, TECH, BLOGS)],
            dead=[dead_site("d1", 31, "unsubscribe")],
        )
        decisions = {"moves": {"m1": {"to": SCIENCE}, "m2": {"to": SCIENCE}}}

        result = apply_plan(TREE, proposal, decisions, NO_LOCKS)

        self.assertEqual(result.moved, [(32, ["Tech"], ["Science"])])
        self.assertEqual(result.redirected, 1)

    def test_a_choice_that_cannot_be_honoured_leaves_the_site_where_it_is_unreported(self):
        cases = {
            "its own source": (make_proposal(moves=[move("m1", 31, TECH, BLOGS)]), TECH, {}, NO_LOCKS),
            "a new folder turned down": (
                make_proposal(
                    moves=[move("m1", 31, TECH, BLOGS)],
                    ops=[op("op1", "create", "n0")],
                    new_folders={"n0": new_folder("Apple")},
                ),
                "n0",
                {"ops": {"op1": False}},
                NO_LOCKS,
            ),
            "a folder the proposal removes": (
                make_proposal(moves=[move("m1", 31, TECH, BLOGS)], ops=[op("op1", "remove", WOOD)]),
                WOOD,
                {},
                NO_LOCKS,
            ),
            "a folder merged away": (
                make_proposal(
                    moves=[move("m1", 31, TECH, BLOGS), move("m2", 81, BOSTON, NEW_YORK)],
                    ops=[op("op1", "merge", BOSTON, into=NEW_YORK)],
                ),
                BOSTON,
                {},
                NO_LOCKS,
            ),
            "a locked folder": (
                make_proposal(moves=[move("m1", 31, TECH, SCIENCE)]),
                BLOGS,
                {},
                locks(keep=[["Blogs"]]),
            ),
            "a folder gone since": (
                make_proposal(moves=[move("m1", 31, TECH, BLOGS)], new_folders={"e11": {"path": ["Gone"]}}),
                "e11",
                {},
                NO_LOCKS,
            ),
        }
        for name, (proposal, key, decisions, guarded) in cases.items():
            with self.subTest(name):
                decisions = dict(decisions, **chose("m1", key))

                result = apply_plan(TREE, proposal, decisions, guarded)

                self.assertEqual(tree_of(result).feeds_in(["Tech"]), [30, 31, 32, 33])
                self.assertNotIn("m1", skips(result))
                self.assertEqual(result.redirected, 0)
                # Each but a folder gone since can be known before the apply, so the review shows it.
                if name != "a folder gone since":
                    resolved = resolve_decisions(proposal, decisions, TREE, guarded)
                    self.assertEqual(resolved["moves"]["m1"], "stay")

    def test_a_folder_whose_remove_the_reader_turned_down_can_be_chosen(self):
        proposal = make_proposal(moves=[move("m1", 31, TECH, BLOGS)], ops=[op("op1", "remove", WOOD)])

        result = apply_plan(TREE, proposal, dict(chose("m1", WOOD), ops={"op1": False}), NO_LOCKS)

        self.assertEqual(tree_of(result).feeds_in(["Wood"]), [31])

    def test_a_site_already_in_the_chosen_folder_only_leaves_its_source(self):
        # Site 30 is in Any Broken Feeds and in Tech.
        proposal = make_proposal(moves=[move("m1", 30, ABF, BLOGS)])

        result = apply_plan(TREE, proposal, chose("m1", TECH), NO_LOCKS)

        self.assertEqual(folder_items(result.folders, "Tech"), [30, 31, 32, 33])
        self.assertNotIn(30, tree_of(result).feeds_in(["Any Broken Feeds"]))
        self.assertNotIn(30, tree_of(result).feeds_in(["Blogs"]))

    def test_a_removal_of_an_extra_copy_ignores_a_chosen_folder(self):
        tree = [31] + TREE
        proposal = make_proposal(moves=[dict(move("m1", 31, "root", TECH), removes_copy=True)])

        result = apply_plan(tree, proposal, chose("m1", BLOGS), NO_LOCKS)

        self.assertEqual([tree_of(result).feeds_in(path) for path in ([], ["Blogs"])], [[1, 2], [40, 41, 42]])

    def test_a_copy_out_of_a_keep_folder_goes_to_the_chosen_folder(self):
        proposal = make_proposal(moves=[move("m1", 60, BLOGLETS, TECH)])

        result = apply_plan(TREE, proposal, chose("m1", SCIENCE, arrive=True), locks(keep=[["Bloglets"]]))

        self.assertEqual(
            [tree_of(result).feeds_in(path) for path in (["Bloglets"], ["Science"], ["Tech"])],
            [[60, 61], [21, 22, 60], [30, 31, 32, 33]],
        )

    def test_folders_emptied_or_merged_away_still_go_when_their_sites_are_sent_elsewhere(self):
        proposal = make_proposal(
            moves=[move("m1", 70, MOBILITY, TECH), move("m2", 81, BOSTON, NEW_YORK)],
            ops=[op("op1", "remove", MOBILITY), op("op2", "merge", BOSTON, into=NEW_YORK)],
        )
        decisions = {"moves": {"m1": {"to": SCIENCE}, "m2": {"to": TECH}}}

        result = apply_plan(TREE, proposal, decisions, NO_LOCKS)

        self.assertEqual(skips(result), {})
        self.assertEqual(
            (result.removed, [merge["old"] for merge in result.merged]), ([["mobility"]], [["Boston"]])
        )
        self.assertEqual(tree_of(result).feeds_in(["Science"]), [21, 22, 70])
        self.assertEqual(tree_of(result).feeds_in(["Tech"]), [30, 31, 32, 33, 81])


class Test_FolderOps(unittest.TestCase):
    def test_rejected_create_leaves_its_sites_in_place(self):
        proposal = make_proposal(
            new_folders={"n0": new_folder("Apple")},
            ops=[op("op1", "create", "n0")],
            moves=[move("m1", 31, TECH, "n0"), move("m2", 32, TECH, "n0")],
        )
        decisions = {"ops": {"op1": False}, "moves": {"m1": {"arrive": True}}}

        result = apply_plan(TREE, proposal, decisions, NO_LOCKS)

        self.assertEqual(result.folders, TREE)
        self.assertEqual(result.created, [])
        self.assertEqual(result.skipped, [])
        resolved = resolve_decisions(proposal, decisions, TREE, NO_LOCKS)
        self.assertEqual(resolved["moves"], {"m1": "stay", "m2": "stay"})

    def test_merge_with_a_rejected_move_keeps_the_folder_with_that_site(self):
        proposal = make_proposal(
            ops=[op("op1", "merge", ABF, into=BLOGS)],
            moves=[
                move("m1", 10, ABF, BLOGS),
                move("m2", 11, ABF, BLOGS),
                move("m3", 12, ABF, BLOGS),
                move("m4", 30, ABF, BLOGS),
            ],
        )

        result = apply_plan(TREE, proposal, {"moves": {"m3": {"arrive": False}}}, NO_LOCKS)

        self.assertEqual(folder_items(result.folders, "Any Broken Feeds"), [12, {"Science": [20, 21]}])
        self.assertEqual(
            folder_items(result.folders, "Blogs"), [40, 41, 42, {"People": [50, 51]}, 10, 11, 30]
        )
        self.assertEqual(skips(result), {"op1": "not_empty"})
        self.assertEqual(result.merged, [])
        self.assertEqual(result.path_changes, [])

    def test_merge_whose_subfolder_name_is_taken_in_the_target_moves_no_folder(self):
        proposal = make_proposal(
            ops=[op("op1", "rename", SCIENCE, name="SCIENCE"), op("op2", "merge", ABF, into="root")],
            moves=[move("m%d" % feed_id, feed_id, ABF, "root") for feed_id in (10, 11, 12, 30)],
        )

        result = apply_plan(TREE, proposal, {}, NO_LOCKS)

        self.assertEqual(skips(result), {"op2": "name_taken"})
        self.assertEqual(folder_items(result.folders, "Any Broken Feeds"), [{"Science": [20, 21]}])
        self.assertEqual(folder_items(result.folders, "SCIENCE"), [21, 22])
        self.assertEqual(result.merged, [])
        self.assertEqual(tree_of(result).feeds_in([]), [1, 2, 10, 11, 12, 30])

    def test_remove_skips_a_folder_that_still_holds_a_site_or_folder(self):
        proposal = make_proposal(
            ops=[
                op("op1", "remove", WOOD),
                op("op2", "remove", BOSTON),
                op("op3", "remove", BLOGS),
                op("op4", "remove", NEW_YORK),
            ],
            moves=[
                move("m1", 40, BLOGS, TECH),
                move("m2", 41, BLOGS, TECH),
                move("m3", 42, BLOGS, TECH),
                move("m4", 80, NEW_YORK, TECH),
            ],
        )

        result = apply_plan(TREE, proposal, {}, NO_LOCKS)

        self.assertEqual(result.removed, [["Wood"], ["New York"]])
        self.assertEqual(skips(result), {"op2": "not_empty", "op3": "not_empty"})
        self.assertEqual(folder_items(result.folders, "Blogs"), [{"People": [50, 51]}])
        self.assertEqual(folder_items(result.folders, "Boston"), [81])

    def test_removing_a_folder_and_its_only_subfolder_removes_both(self):
        proposal = make_proposal(
            ops=[op("op1", "remove", BLOGS), op("op2", "remove", PEOPLE)],
            moves=[move("m%d" % feed_id, feed_id, BLOGS, TECH) for feed_id in (40, 41, 42)]
            + [move("m%d" % feed_id, feed_id, PEOPLE, TECH) for feed_id in (50, 51)],
        )

        result = apply_plan(TREE, proposal, {}, NO_LOCKS)

        self.assertEqual(result.skipped, [])
        self.assertEqual(result.removed, [["Blogs", "People"], ["Blogs"]])

    def test_name_clashes_and_cycles_are_skipped(self):
        proposal = make_proposal(
            ops=[
                op("op1", "rename", MOBILITY, name="boston"),
                op("op2", "nest", ABF, parent=ABF_SCIENCE),
                op("op3", "nest", ABF_SCIENCE, parent="root"),
                op("op4", "nest", ABF, parent=ABF),
            ]
        )

        result = apply_plan(TREE, proposal, {}, NO_LOCKS)

        self.assertEqual(result.folders, TREE)
        self.assertEqual(
            skips(result),
            {"op1": "name_taken", "op2": "would_cycle", "op3": "name_taken", "op4": "would_cycle"},
        )

    def test_rename_moves_and_nest_of_one_folder_compose(self):
        proposal = make_proposal(
            ops=[op("op1", "rename", BLOGS, name="Weblogs"), op("op2", "nest", BLOGS, parent=TECH)],
            moves=[move("m1", 60, BLOGLETS, BLOGS)],
        )

        result = apply_plan(TREE, proposal, {}, NO_LOCKS)

        self.assertEqual(
            folder_items(result.folders, "Tech"),
            [30, 31, 32, 33, {"Weblogs": [40, 41, 42, {"People": [50, 51]}, 60]}],
        )
        self.assertNotIn(("Blogs",), folder_paths(result.folders))
        self.assertEqual(result.moved, [(60, ["Bloglets"], ["Tech", "Weblogs"])])
        self.assertEqual(
            result.path_changes,
            [
                {"old": ["Blogs"], "new": ["Tech", "Weblogs"]},
                {"old": ["Blogs", "People"], "new": ["Tech", "Weblogs", "People"]},
            ],
        )


class Test_Locks(unittest.TestCase):
    def test_keep_lock_blocks_every_change_but_an_accepted_copy(self):
        proposal = make_proposal(
            new_folders={"n0": new_folder("Drafts", BLOGLETS)},
            ops=[
                op("op1", "rename", BLOGLETS, name="Shorts"),
                op("op2", "nest", BLOGLETS, parent=BLOGS),
                op("op3", "merge", BLOGLETS, into=BLOGS),
                op("op4", "remove", BLOGLETS),
                op("op5", "create", "n0"),
                op("op6", "nest", WOOD, parent=BLOGLETS),
            ],
            moves=[
                move("m1", 60, BLOGLETS, TECH),
                move("m2", 61, BLOGLETS, TECH),
                move("m3", 31, TECH, BLOGLETS),
                move("m4", 32, TECH, "n0"),
            ],
        )
        decisions = {"moves": {"m1": {"leave": True}, "m2": {"arrive": True, "leave": True}}}
        keep = locks(keep=[["Bloglets"]])

        result = apply_plan(TREE, proposal, decisions, keep)

        expected = copy.deepcopy(TREE)
        folder_items(expected, "Tech").append(61)
        self.assertEqual(result.folders, expected)
        self.assertEqual(result.copied, [(61, ["Bloglets"], ["Tech"])])
        self.assertEqual(
            skips(result),
            {
                "m3": "locked",
                "m4": "locked",
                "op1": "locked",
                "op2": "locked",
                "op3": "locked",
                "op4": "locked",
                "op5": "locked",
                "op6": "locked",
            },
        )
        resolved = resolve_decisions(proposal, decisions, TREE, keep)
        self.assertEqual(resolved["moves"]["m1"], "ask")
        self.assertEqual(resolved["moves"]["m2"], "both")

    def test_skip_lock_drops_moves_out_including_copies(self):
        proposal = make_proposal(moves=[move("m1", 60, BLOGLETS, TECH), move("m2", 61, BLOGLETS, TECH)])
        decisions = {"moves": {"m1": {"arrive": True, "leave": False}}}
        skip = locks(skip=[["Bloglets"]])

        result = apply_plan(TREE, proposal, decisions, skip)

        self.assertEqual(result.folders, TREE)
        self.assertEqual(skips(result), {"m1": "locked", "m2": "locked"})
        self.assertEqual(
            resolve_decisions(proposal, decisions, TREE, skip)["moves"], {"m1": "stay", "m2": "stay"}
        )

    def test_top_level_cannot_be_locked(self):
        proposal = make_proposal(moves=[move("m1", 31, TECH, "root"), move("m2", 1, "root", WOOD)])

        result = apply_plan(TREE, proposal, {}, locks(keep=[[]], skip=[[]]))

        self.assertEqual(result.skipped, [])
        self.assertEqual(tree_of(result).feeds_in([]), [2, 31])

    def test_renaming_a_folder_that_holds_a_locked_folder_is_skipped(self):
        proposal = make_proposal(
            ops=[op("op1", "rename", BLOGS, name="Weblogs"), op("op2", "nest", BLOGS, parent=TECH)]
        )

        result = apply_plan(TREE, proposal, {}, locks(keep=[["Blogs", "People"]]))

        self.assertEqual(result.folders, TREE)
        self.assertEqual(skips(result), {"op1": "locked", "op2": "locked"})


class Test_DeadSites(unittest.TestCase):
    def test_unsubscribe_mute_and_suggestions(self):
        # A choice wins over the suggestion, and a site with no choice takes its suggestion,
        # an unsubscribe as much as a mute.
        proposal = make_proposal(
            dead=[
                dead_site("d1", 30, "unsubscribe"),
                dead_site("d2", 70, "unsubscribe"),
                dead_site("d3", 80, "unsubscribe"),
                dead_site("d4", 81, "mute"),
                dead_site("d5", 1, "mute"),
                dead_site("d6", 2, "unsubscribe"),
            ]
        )
        decisions = {"dead": {"d1": "unsubscribe", "d2": "mute", "d5": "keep", "d6": "keep"}}

        result = apply_plan(TREE, proposal, decisions, NO_LOCKS)

        expected = copy.deepcopy(TREE)
        folder_items(expected, "Any Broken Feeds").remove(30)
        folder_items(expected, "Tech").remove(30)
        folder_items(expected, "New York").remove(80)
        self.assertEqual(result.folders, expected)
        self.assertEqual(result.unsubscribe_feed_ids, [30, 80])
        self.assertEqual(result.mute_feed_ids, [70, 81])


class Test_SuggestedSites(unittest.TestCase):
    def test_an_add_happens_unless_turned_down_or_its_folder_is_locked_rejected_or_cannot_be_made(self):
        proposal = make_proposal(
            ops=[
                op("op1", "create", "n0"),
                op("op2", "create", "n1"),
                op("op3", "create", "n2"),
            ],
            new_folders={
                "n0": new_folder("Podcasts"),
                "n1": new_folder("Video", parent="n0"),
                "n2": new_folder("Physics", parent=ABF),
                "n3": new_folder("Never Created"),
            },
            adds=[
                add("a1", 901, TECH),
                add("a2", 902, BLOGS),
                add("a3", 903, "n0"),
                add("a4", 904, "n1"),
                add("a5", 905, ABF_SCIENCE),
                add("a6", 906, "n2"),
                add("a7", 907, "n3"),
            ],
        )
        decisions = {"adds": {"a2": False}, "ops": {"op1": False}}
        locked = locks(keep=[PATHS[ABF]])

        resolved = resolve_decisions(proposal, decisions, TREE, locked)["adds"]
        result = apply_plan(TREE, proposal, decisions, locked)

        self.assertEqual(
            resolved,
            {"a1": True, "a2": False, "a3": None, "a4": None, "a5": None, "a6": None, "a7": None},
        )
        self.assertEqual([(entry_id, feed_id) for entry_id, feed_id, _ in result.added], [("a1", 901)])
        self.assertEqual(tree_of(result).feeds_in(PATHS[TECH]), [30, 31, 32, 33, 901])
        # Turning down a site or its new folder skips no add. A lock does, as for a dead site.
        self.assertEqual(
            skips(result),
            {"op2": "folder_rejected", "op3": "locked", "a5": "locked", "a6": "locked", "a7": "invalid"},
        )

    def test_sanitizing_keeps_only_adds_that_can_happen(self):
        proposal = make_proposal(
            ops=[op("op1", "create", "n0")],
            new_folders={"n0": new_folder("Podcasts")},
            adds=[
                add("a1", 901, TECH),
                add("a2", 31, BLOGS),
                add("a3", 902, "e99"),
                add("a4", 901, BLOGS),
                add("a5", 903, "root"),
                {"id": "a6", "feed_id": "904", "to": TECH},
                add("a7", 905, "n0"),
            ],
        )

        clean = sanitize_proposal(proposal, TREE, NO_LOCKS)

        # A site the reader follows, an unknown folder, a site already added, the top level and a
        # malformed id are dropped. A new folder that only an add fills is kept with it.
        self.assertEqual([entry["id"] for entry in clean["adds"]], ["a1", "a7"])
        self.assertEqual([entry["id"] for entry in clean["ops"]], ["op1"])
        # Every existing folder stays in the map, which a reader can choose as a move's folder.
        self.assertEqual(set(clean["folders"]), set(PATHS) | {"n0"})
        result = apply_plan(TREE, clean, {}, NO_LOCKS)
        self.assertEqual((skips(result), tree_of(result).feeds_in(["Podcasts"])), ({}, [905]))


class Test_SanitizeProposal(unittest.TestCase):
    def test_drops_items_that_could_never_apply(self):
        proposal = make_proposal(
            new_folders={"n0": new_folder("Inbox", BLOGS), "n1": new_folder("Empty")},
            moves=[
                move("m1", 61, TECH, WOOD),
                move("m2", 31, TECH, TECH),
                move("m3", 32, TECH, WOOD),
                move("m4", 32, TECH, BOSTON),
                move("m5", 60, BLOGLETS, TECH),
                move("m6", 33, TECH, BLOGS),
                move("m7", 50, PEOPLE, TECH),
                move("m8", 31, TECH, "n0"),
                move("m9", 80, NEW_YORK, WOOD),
            ],
            ops=[
                op("op1", "rename", BLOGS, name="Weblogs"),
                op("op2", "create", "n0"),
                op("op3", "nest", ABF, parent=ABF_SCIENCE),
                op("op4", "merge", TECH, into=TECH),
                op("op5", "merge", TECH, into=BLOGLETS),
                op("op6", "rename", MOBILITY, name="BOSTON"),
                op("op7", "rename", BOSTON, name="   "),
                op("op8", "rename", NEW_YORK, name="river:NYC"),
                op("op9", "remove", BOSTON),
                op("op10", "remove", NEW_YORK),
                op("op11", "remove", WOOD),
                op("op12", "create", "n1"),
                op("op13", "nest", WOOD, parent=BOSTON),
                op("op14", "nest", BOSTON, parent=WOOD),
                op("op15", "rename", MOBILITY, name="Bikes - Transit"),
                op("op16", "rename", MOBILITY, name="top level"),
                op("op17", "rename", MOBILITY, name="global"),
            ],
        )
        guarded = locks(keep=[["Blogs"]], skip=[["Bloglets"]])

        clean = sanitize_proposal(proposal, TREE, guarded)

        self.assertEqual([item["id"] for item in clean["moves"]], ["m3", "m7", "m9"])
        self.assertEqual([item["id"] for item in clean["ops"]], ["op10", "op13"])
        # Every open folder stays in the map for a reader to choose as a move's folder. Of the locked
        # ones only People stays, which a kept move leaves, and neither new folder, which nothing
        # kept names.
        open_or_named = (ABF, ABF_SCIENCE, PEOPLE, TECH, SCIENCE, MOBILITY, WOOD, NEW_YORK, BOSTON)
        self.assertEqual(clean["folders"], {key: {"path": PATHS[key]} for key in open_or_named})
        self.assertEqual(apply_plan(TREE, clean, {}, guarded).skipped, [])

    def test_create_matching_an_existing_folder_points_at_that_folder(self):
        proposal = make_proposal(
            new_folders={
                "n0": new_folder("tech"),
                "n1": new_folder("Apple"),
                "n2": new_folder("APPLE"),
                "n3": new_folder("people", BLOGS),
            },
            ops=[op("op%d" % (index + 1), "create", "n%d" % index) for index in range(4)],
            moves=[
                move("m1", 1, "root", "n0"),
                move("m2", 2, "root", "n1"),
                move("m3", 70, MOBILITY, "n2"),
                move("m4", 80, NEW_YORK, "n3"),
            ],
        )
        del proposal["folders"][TECH]

        clean = sanitize_proposal(proposal, TREE, NO_LOCKS)

        self.assertEqual([item["id"] for item in clean["ops"]], ["op2"])
        self.assertEqual([item["to"] for item in clean["moves"]], [TECH, "n1", "n1", PEOPLE])
        self.assertEqual(clean["folders"][TECH], {"path": ["Tech"]})
        self.assertNotIn("n0", clean["folders"])
        self.assertNotIn("n2", clean["folders"])
        result = apply_plan(TREE, clean, {}, NO_LOCKS)
        self.assertEqual(folder_items(result.folders, "Apple"), [2, 70])
        self.assertEqual(folder_items(result.folders, "Tech"), [30, 31, 32, 33, 1])
        self.assertEqual(folder_items(result.folders, "Blogs", "People"), [50, 51, 80])

    def test_dead_entries_for_unknown_or_locked_sites_are_dropped(self):
        proposal = make_proposal(
            dead=[
                dead_site("d1", 999, "mute"),
                dead_site("d2", 50, "mute"),
                dead_site("d3", 30, "archive"),
                dead_site("d4", 30, "unsubscribe"),
                dead_site("d5", 81, "unsubscribe"),
            ]
        )

        clean = sanitize_proposal(proposal, TREE, locks(keep=[["Blogs"]]))

        self.assertEqual(
            [(item["id"], item["suggest"]) for item in clean["dead"]], [("d3", "mute"), ("d5", "unsubscribe")]
        )


# A proposal over TREE that touches nearly every site and folder.
BROAD_PROPOSAL = make_proposal(
    new_folders={"n0": new_folder("Apple"), "n1": new_folder("Reading"), "n2": new_folder("Local", "n1")},
    ops=[
        op("c0", "create", "n0"),
        op("c1", "create", "n1"),
        op("c2", "create", "n2"),
        op("r0", "rename", MOBILITY, name="Bikes & Transit"),
        op("r1", "rename", WOOD, name="Woodworking"),
        op("s0", "nest", NEW_YORK, parent="n2"),
        op("s1", "nest", BOSTON, parent="n2"),
        op("s2", "nest", PEOPLE, parent="n1"),
        op("g0", "merge", BLOGLETS, into=BLOGS),
        op("g1", "merge", ABF, into=TECH),
        op("x0", "remove", WOOD),
        op("x1", "remove", SCIENCE),
    ],
    moves=[
        move("m0", 31, TECH, "n0"),
        move("m1", 32, TECH, "n0"),
        move("m2", 60, BLOGLETS, BLOGS),
        move("m3", 61, BLOGLETS, BLOGS),
        move("m4", 10, ABF, TECH),
        move("m5", 11, ABF, TECH),
        move("m6", 12, ABF, TECH),
        move("m7", 30, ABF, TECH),
        move("m8", 21, SCIENCE, ABF_SCIENCE),
        move("m9", 22, SCIENCE, ABF_SCIENCE),
        move("m10", 40, BLOGS, "n1"),
        move("m11", 1, "root", "n1"),
        move("m12", 70, MOBILITY, "root"),
        move("m13", 50, PEOPLE, "root"),
        move("m14", 80, NEW_YORK, "n2"),
        move("m15", 2, "root", WOOD),
    ],
    dead=[
        dead_site("d0", 33, "unsubscribe"),
        dead_site("d1", 41, "mute"),
        dead_site("d2", 81, "unsubscribe"),
        dead_site("d3", 20, "mute"),
        dead_site("d4", 30, "unsubscribe"),
    ],
)


class Test_RandomPlans(unittest.TestCase):
    def test_random_decisions_and_locks_keep_every_invariant(self):
        start = FolderTree.from_list(TREE)
        for seed in range(300):
            rng = random.Random(seed)
            keep, skip = [], []
            for path in PATHS.values():
                roll = rng.random()
                if roll < 0.15:
                    keep.append(path)
                elif roll < 0.25:
                    skip.append(path)
            guarded = locks(keep=keep, skip=skip)
            proposal = sanitize_proposal(BROAD_PROPOSAL, TREE, guarded) if seed % 2 else BROAD_PROPOSAL
            decisions = {
                "moves": {
                    item["id"]: {
                        "arrive": rng.choice([True, False, None]),
                        "leave": rng.choice([True, False, None]),
                    }
                    for item in proposal["moves"]
                },
                "ops": {item["id"]: False for item in proposal["ops"] if rng.random() < 0.3},
                "dead": {
                    item["id"]: rng.choice(["keep", "mute", "unsubscribe", None]) for item in proposal["dead"]
                },
            }

            with self.subTest(seed=seed):
                result = apply_plan(TREE, proposal, decisions, guarded)
                end = tree_of(result)

                # A site is unsubscribed only when the user chose it, or it was suggested and the
                # user chose nothing else.
                chosen_unsubscribes = {
                    item["feed_id"]
                    for item in proposal["dead"]
                    if decisions["dead"][item["id"]] == "unsubscribe"
                    or (decisions["dead"][item["id"]] is None and item["suggest"] == "unsubscribe")
                }
                self.assertLessEqual(set(result.unsubscribe_feed_ids), chosen_unsubscribes)
                self.assertEqual(end.feed_ids(), start.feed_ids() - set(result.unsubscribe_feed_ids))

                final_paths = folder_paths(result.folders)
                for path in keep + skip:
                    for locked in [path] + [p for p in PATHS.values() if p[: len(path)] == path]:
                        self.assertIn(tuple(locked), final_paths)
                        self.assertEqual(end.feeds_in(locked), start.feeds_in(locked))
                        self.assertEqual(child_paths(end, locked), child_paths(start, locked))

                for path in result.created:
                    self.assertTrue(end.feeds_in(path) or child_paths(end, path))

                changed = {tuple(change["old"]): tuple(change["new"]) for change in result.path_changes}
                gone = {tuple(path) for path in result.removed} | {tuple(m["old"]) for m in result.merged}
                kept = {tuple(path) for path in PATHS.values()} - gone
                expected = {changed.get(path, path) for path in kept} | {
                    tuple(path) for path in result.created
                }
                self.assertEqual(final_paths, expected)
                self.assertEqual(len(final_paths), len(kept) + len(result.created))

                for path in [[]] + list(end.folder_keys().values()):
                    names = [child[-1].lower() for child in child_paths(end, path)]
                    self.assertEqual(len(names), len(set(names)))


SNAPSHOT = [1, {"Tech": [2, 3]}, {"Blogs": [4, {"People": [5]}]}, {"Old": [6]}]


class Test_RestoreFolders(unittest.TestCase):
    def test_a_site_added_since_stays_in_a_folder_the_snapshot_has_and_otherwise_goes_to_the_top(self):
        # 7 to 11 were subscribed to since the snapshot, and 12 is listed without a subscription.
        current = [
            1,
            7,
            {"Gadgets": [2, 3, 8, 9, 11, 12]},
            {"Blogs": [4, 9, {"People": [5, 10]}]},
            {"Old": [6, 8]},
            {"News": [11]},
        ]

        restored = restore_folders(SNAPSHOT, current, range(1, 12))

        self.assertEqual(
            restored,
            [1, {"Tech": [2, 3]}, {"Blogs": [4, {"People": [5, 10]}, 9]}, {"Old": [6, 8]}, 7, 11],
        )


if __name__ == "__main__":
    unittest.main()
