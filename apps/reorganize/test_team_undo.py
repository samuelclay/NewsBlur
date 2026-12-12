"""Reorganize with AI for a team: the team's undo (apps/team/reorganize.py undo_team_reorganization), through
POST /team/undo_reorganize, of a run applied through POST /reorganize/apply, with teammates' changes in between made
through the team's own endpoints.

Ways this can fail, listed before the code, numbered as the team reorganization design numbers them:
- 2: an undo changes the owner's own folders, the owner's own placing of a team site, or a teammate's own
  subscription to a team site;
- 30: an undo leaves a folder the run renamed or moved where a teammate put it since, or leaves what teammates keep
  under its path behind;
- 31: an undo leaves a site the run moved, copied or took a copy of where a teammate put it since, keeps a teammate's
  later copy of it in another covered folder, or shows a folder's sites out of their order;
- 32: an undo does not make again a folder the run changed that a teammate deleted since, or makes it again without
  its id, read mode, assignees (those of people who left included), icon, the folders inside it, or their sites the
  team still follows;
- 33: an undo loses a merged or removed folder's columns, people rows or path keyed state;
- 34: an undo changes an item the run did not change: a folder a teammate made, renamed, moved or deleted, a site they
  added or moved, a mute or name they set;
- 35: an undo changes anything in a folder that is not covered now, puts a site into or takes one out of such a
  folder, or changes a site that sits in one now;
- 36: an undo follows again a site the team stopped following since whose following the run did not change;
- 37: an undo deletes a folder the run made that a teammate has put a site in since, or keeps one holding only what
  the run put there;
- 38: an undo gives a folder a title a sibling has, fails on a swap, or names a folder whose old title is taken
  anything but its old title with the first free number;
- 39: an undo of a mute or unsubscribe makes a site active past the team's room, leaves one muted while there is
  room, or loses its TeamSiteMute row;
- 40: an undo of an unsubscribe loses the site's name, read dates, auto mark read days, training or other settings;
- 41: an undo of an add ends a subscription the owner had before the run, leaves it unmuted when it was muted, or
  leaves the site in a folder a teammate copied it to since;
- 42: an undo leaves the run's assignees on the folder a merge went into, or removes a teammate's later assignment of
  someone else;
- 43: two people press Undo at once and a change is put back twice, or two entries are logged;
- 44: an undo is accepted after 7 days, for an older reorganization while a newer one stands, from a member, during
  or after a hand over, or of a record undone already or of another team;
- 45: the undo's answer or Activity entry miscounts what was put back, replaced or left, or a member lists the entry;
- 46: an undo that fails partway leaves some items put back, a path move recorded, or the record marked undone;
- the proposal of a record undone stays applied, the team's other managers are not told, or a process that ends
  after the undo commits leaves it applied for good;
- 47: a member's Activity lists a team reorganization or its undo, or anything offers them its Undo;
- 48: Activity offers Undo on an entry that is not the newest reorganization not undone, is undone, ran out or was
  applied before a hand over, or none on the one an undo would take, or names the wrong reorganization, or reads a
  record whole to say so;
- the dialog's undo of a team's proposal acts as a person's own undo, or a person's own undo as the team's;
- a team proposal's can_undo is true where the undo refuses or false where it would go through, its undo_until counts
  down to an undo that will be refused, or the status's superseded_undo names a reorganization an apply would leave
  undoable, or none where an apply would end one's undo;
- an account on no team, or a member, pays a query for any of it;
- a record is deleted while it can still be undone or kept after it ran out, its deletion makes a proposal left
  applying ready again, or work left on it queues a task for a record that is gone;
- /monitor/reorganize leaves out a team's apply or undo."""

import contextlib
import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import DatabaseError, connection
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierTitle
from apps.monitor.tests import ReorganizeGauges
from apps.reader.models import MFolderAutoMarkRead, UserSubscription
from apps.reorganize.models import APPLIED, APPLYING, UNDONE, MReorganizeProposal
from apps.reorganize.plan import SITE_LIMIT, WOULD_CYCLE
from apps.reorganize.team_scope import NOT_ALLOWED
from apps.reorganize.test_apply import add, dead_site, icon_entry, move, op
from apps.reorganize.test_team_apply import TeamApplyMixin
from apps.rss_feeds.models import Feed, MFetchHistory, merge_feeds
from apps.team import reorganize, sites
from apps.team import tasks as team_tasks
from apps.team.folders import visible_team_site_ids
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamPathMove,
    TeamReorganization,
    TeamSiteMute,
)
from apps.team.tasks import SetUpTeamSites, TeamProGrants
from utils import json_functions as json

# apps/reorganize/test_team_undo.py: a block of its own in apps/reorganize/test_team_runs.py's range, whose documents
# TeamRunMixin deletes.
UNDO_IDS = (("auth_user", 939800), ("feeds", 993009800), ("team_team", 939800))
# apps/reorganize/test_team_undo.py: a user id in this block no account holds, as an account deleted since leaves one.
GONE_USER_ID = 939999
SECOND = datetime.timedelta(seconds=1)
# apps/reorganize/test_team_undo.py: how apps/reorganize/views.py writes a date in a proposal's summary.
ISO = "%Y-%m-%dT%H:%M:%SZ"


def folder_titles(folders):
    """apps/reorganize/test_team_undo.py: every folder title in a feed list's folders, at any depth."""
    titles = []
    for item in folders:
        if isinstance(item, dict):
            for title, inside in item.items():
                titles.append(title)
                titles.extend(folder_titles(inside))
    return titles


class TeamUndoMixin(TeamApplyMixin):
    """apps/reorganize/test_team_undo.py: Harbor Dispatch as apps/reorganize/test_team_apply.py makes it: owner and
    marta its managers, rosa and tomas its members, City Hall (city) and harbor in its top level folder, and the
    owner's own Desk (weather)."""

    first_ids = UNDO_IDS

    def applied(self, applier=None, **sections):
        """A proposal of these sections made on the team's folders as they are now and applied, and the record."""
        proposal = self.proposal_ready(**sections)
        applied = self.apply(applier or self.owner, proposal)
        self.assertEqual(applied["code"], 1, applied)
        return proposal, TeamReorganization.objects.get(pk=applied["proposal"]["reorganization_id"])

    def undo(self, user, record):
        return self.post(user, "undo_reorganize", team_id=self.team.pk, reorganization_id=record.pk)

    def counts(self, undone):
        self.assertEqual(undone["code"], 1, undone)
        return undone["put_back"], undone["replaced"], undone["left"]

    def left_items(self, undone):
        return {
            (item["kind"], item.get("folder_id") or item.get("feed_id")): item["reason"]
            for item in undone["left_items"]
        }

    def rows_of(self, feed):
        """(TeamFeed id, folder id) of each of the site's placements, in id order."""
        return list(TeamFeed.objects.filter(feed=feed).order_by("pk").values_list("pk", "team_folder_id"))

    def owner_subscription(self, feed):
        return (
            UserSubscription.objects.filter(user=self.owner, feed=feed)
            .values("active", "mute_expires_at", "user_title")
            .first()
        )

    def folder_row(self, folder_id):
        return (
            TeamFolder.objects.filter(pk=folder_id)
            .values("parent_id", "title", "read_mode", "audience", *TeamFolder.ICON_FIELDS)
            .first()
        )

    def assigned(self, folder_id):
        return set(
            TeamFolderMember.objects.filter(
                team_folder_id=folder_id, kind=TeamFolderMember.KIND_ASSIGNED
            ).values_list("user_id", flat=True)
        )

    def left_teammate(self, name="gone"):
        """Someone who joins the team, to be assigned to folders, and leaves it again with leave_team()."""
        user = self.reader(name)
        self.join(user)
        return user


class Test_TeamUndo(TeamUndoMixin, TestCase):
    def test_folders_the_run_renamed_or_moved_go_back_over_a_teammates_later_change_and_take_their_state(
        self,
    ):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro")
        notes = self.team_folder("Notes", parent=metro, feeds=[alpha])
        MFolderAutoMarkRead.save_folder_setting(self.rosa.pk, "Harbor Dispatch - City Hall", 3)
        before = self.team_tree()
        proposal, record = self.applied(
            applier=self.marta,
            ops=[
                op("o1", "rename", ["City Hall"], name="Civic"),
                op("o2", "nest", ["Metro", "Notes"], parent=["City Hall"]),
            ],
        )
        # apps/reorganize/test_team_undo.py: since, marta renames Civic again and moves Notes to the top level.
        self.assertEqual(
            self.edit(self.marta, "rename", folder_id=self.city_hall.pk, title="Town")["code"], 1
        )
        self.assertEqual(self.edit(self.marta, "move", folder_id=notes.pk)["code"], 1)
        self.assertEqual(self.auto_mark_read(self.rosa), {"Harbor Dispatch - Town": 3})
        self.heard()

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 2, 0))
        self.assertEqual(self.team_tree(), before)
        self.assertEqual(self.auto_mark_read(self.rosa), {"Harbor Dispatch - City Hall": 3})
        record.refresh_from_db()
        self.assertEqual((record.undone_by, record.outcome["put_back"]), (self.owner, 2))
        self.assertIsNotNone(record.undone_date)
        self.assertEqual(self.stored(proposal).status, UNDONE)
        self.assertEqual(self.heard(), [("marta", "changed", str(proposal.id), "owner")])

    def test_a_folder_the_run_changed_that_a_teammate_deleted_since_comes_back_whole_with_its_id(self):
        alpha, beta = self.site("alpha"), self.site("beta")
        gone = self.left_teammate()
        metro = self.team_folder("Metro", feeds=[alpha], assigned=[self.rosa, gone])
        notes = self.team_folder("Notes", parent=metro, feeds=[beta])
        # apps/reorganize/test_team_undo.py: alpha is also in City Hall, so the team still follows it once Metro is
        # deleted, and beta only in Notes, so it leaves the team with it.
        self.add_sites(self.city_hall, alpha)
        TeamFolder.objects.filter(pk=metro.pk).update(
            icon_type="preset", icon_data="train", icon_color="#1e88e5", icon_set="lucide"
        )
        Team.bump_folders_version(self.team.pk)
        self.leave(gone)
        metro_before = self.folder_row(metro.pk)
        _, record = self.applied(ops=[op("o1", "rename", ["Metro"], name="Transit")])
        self.assertEqual(self.edit(self.marta, "delete", folder_id=metro.pk)["code"], 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 1, 0))
        self.assertEqual(self.folder_row(metro.pk), metro_before)
        self.assertEqual(self.assigned(metro.pk), {self.rosa.pk, gone.pk})
        self.assertEqual(self.folder_row(notes.pk)["parent_id"], metro.pk)
        self.assertEqual(
            self.team_tree(),
            [self.harbor.pk, {"City Hall": [self.city.pk, alpha.pk]}, {"Metro": [alpha.pk, {"Notes": []}]}],
        )

    def test_a_merged_and_a_removed_folder_come_back_with_their_columns_people_and_state_and_the_merge_assignees_go(
        self,
    ):
        alpha = self.site("alpha")
        gone = self.left_teammate()
        metro = self.team_folder("Metro", feeds=[alpha], assigned=[self.rosa, gone])
        since = datetime.datetime(2026, 11, 2, 9, 30)
        TeamFolder.objects.filter(pk=metro.pk).update(read_mode_since=since)
        old = self.team_folder("Old")
        self.leave(gone)
        MFolderAutoMarkRead.save_folder_setting(self.rosa.pk, "Harbor Dispatch - Metro", 4)
        before = self.team_tree()
        alpha_rows = self.rows_of(alpha)
        _, record = self.applied(
            ops=[op("o1", "merge", ["Metro"], into=["City Hall"]), op("o2", "remove", ["Old"])],
            moves=[move("m1", alpha.pk, ["Metro"], ["City Hall"])],
        )
        self.assertEqual(self.assigned(self.city_hall.pk), {self.rosa.pk, gone.pk})
        # apps/reorganize/test_team_undo.py: since, marta assigns tomas to City Hall as well.
        assigned = self.edit(
            self.marta, "assignees", folder_id=self.city_hall.pk, user_ids=[self.rosa.pk, self.tomas.pk]
        )
        self.assertEqual(assigned["code"], 1, assigned)

        undone = self.undo(self.owner, record)

        self.assertEqual(undone["left"], 0, undone)
        self.assertEqual(self.team_tree(), before)
        self.assertEqual(self.rows_of(alpha), alpha_rows)
        self.assertEqual(TeamFolder.objects.get(pk=metro.pk).read_mode_since, since)
        self.assertTrue(TeamFolder.objects.filter(pk=old.pk, title="Old").exists())
        self.assertEqual(self.assigned(metro.pk), {self.rosa.pk, gone.pk})
        self.assertEqual(self.assigned(self.city_hall.pk), {self.tomas.pk})
        self.assertEqual(self.auto_mark_read(self.rosa), {"Harbor Dispatch - Metro": 4})

    def test_sites_the_run_moved_copied_or_took_a_copy_of_get_exactly_their_rows_back(self):
        metro = self.team_folder("Metro")
        before = self.team_tree()
        harbor_rows, city_rows = self.rows_of(self.harbor), self.rows_of(self.city)
        _, record = self.applied(
            new_folders={"n1": {"name": "Wire", "parent": []}},
            ops=[op("o1", "create", "n1")],
            moves=[move("m1", self.harbor.pk, [], "n1"), move("m2", self.city.pk, ["City Hall"], ["Metro"])],
            decisions={"moves": {"m2": {"arrive": True, "leave": False}}},
        )
        wire = TeamFolder.objects.get(team=self.team, title="Wire")
        # apps/reorganize/test_team_undo.py: since, marta moves harbor on to Metro and copies city to the top level.
        moved = self.edit(
            self.marta, "move_site", from_folder_id=wire.pk, to_folder_id=metro.pk, feed_id=self.harbor.pk
        )
        self.assertEqual(moved["code"], 1, moved)
        self.assertEqual(self.edit(self.marta, "add_site", feed_id=self.city.pk)["code"], 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (3, 2, 0))
        self.assertEqual(self.team_tree(), before)
        self.assertEqual((self.rows_of(self.harbor), self.rows_of(self.city)), (harbor_rows, city_rows))
        self.assertFalse(TeamFolder.objects.filter(pk=wire.pk).exists())

    def test_what_teammates_changed_that_the_run_did_not_stays_as_they_left_it(self):
        quiet, gamma, courts = self.site("quiet"), self.site("gamma"), self.site("courts")
        self.add_sites(self.root, quiet)
        ledger = self.team_folder("Ledger", feeds=[gamma])
        old = self.team_folder("Old")
        _, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        for change, data in (
            ("create", dict(title="Courts")),
            ("rename", dict(folder_id=ledger.pk, title="Books")),
            ("delete", dict(folder_id=old.pk)),
            ("move_site", dict(to_folder_id=ledger.pk, feed_id=self.harbor.pk)),
        ):
            self.assertEqual(self.edit(self.marta, change, **data)["code"], 1, change)
        courts_folder = TeamFolder.objects.get(team=self.team, title="Courts")
        self.assertEqual(
            self.edit(self.marta, "add_site", folder_id=courts_folder.pk, feed_id=courts.pk)["code"], 1
        )
        for path, data in (
            ("set_feed_mute", dict(feed_id=quiet.pk, mute="true")),
            ("rename_feed", dict(feed_id=gamma.pk, feed_title="Gazette")),
        ):
            self.assertEqual(self.reader_post(self.marta, path, **data)["code"], 1, path)

        def everything_but_city_hall():
            folders = list(
                TeamFolder.objects.filter(team=self.team)
                .exclude(pk=self.city_hall.pk)
                .order_by("pk")
                .values("pk", "parent_id", "title")
            )
            placements = list(
                TeamFeed.objects.filter(team=self.team).order_by("pk").values_list("pk", "team_folder_id")
            )
            subscriptions = list(
                UserSubscription.objects.filter(user=self.owner)
                .order_by("feed_id")
                .values_list("feed_id", "active", "user_title")
            )
            mutes = list(TeamSiteMute.objects.filter(team=self.team).values_list("feed_id", "muted_by_id"))
            return folders, placements, subscriptions, mutes

        before = everything_but_city_hall()

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 0, 0))
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall")
        self.assertEqual(everything_but_city_hall(), before)

    def test_nothing_in_a_folder_that_is_not_covered_now_changes_and_the_undo_says_so(self):
        metro = self.team_folder("Metro")
        _, record = self.applied(
            ops=[op("o1", "rename", ["Metro"], name="Transit")],
            moves=[move("m1", self.city.pk, ["City Hall"], ["Metro"])],
        )
        # apps/reorganize/test_team_undo.py: since, Transit is shared with marta alone.
        shared = self.edit(
            self.owner, "audience", folder_id=metro.pk, audience="chosen", user_ids=[self.marta.pk]
        )
        self.assertEqual(shared["code"], 1, shared)
        city_rows = self.rows_of(self.city)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (0, 0, 2))
        self.assertEqual(
            self.left_items(undone),
            {("folder", metro.pk): reorganize.NOT_COVERED, ("site", self.city.pk): reorganize.NOT_COVERED},
        )
        self.assertEqual(TeamFolder.objects.get(pk=metro.pk).title, "Transit")
        self.assertEqual(self.rows_of(self.city), city_rows)

    def test_a_folder_made_again_leaves_a_site_a_teammate_moved_into_a_chosen_audience_only_where_it_is(self):
        alpha = self.site("alpha")
        metro = self.team_folder("Metro", feeds=[alpha])
        private = self.team_folder("Private", audience=[self.marta])
        _, record = self.applied(ops=[op("o1", "rename", ["Metro"], name="Transit")])
        # apps/reorganize/test_team_undo.py: since, marta moves alpha into Private, which only she sees of the
        # teammates, and deletes Transit, empty now.
        moved = self.edit(
            self.marta, "move_site", feed_id=alpha.pk, from_folder_id=metro.pk, to_folder_id=private.pk
        )
        self.assertEqual(moved["code"], 1, moved)
        self.assertEqual(self.edit(self.marta, "delete", folder_id=metro.pk)["code"], 1)
        alpha_rows = self.rows_of(alpha)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 1, 1))
        self.assertEqual(self.left_items(undone), {("site", alpha.pk): reorganize.NOT_COVERED})
        self.assertEqual(self.folder_row(metro.pk)["title"], "Metro")
        self.assertEqual(self.rows_of(alpha), alpha_rows)
        self.assertEqual([folder_id for _, folder_id in alpha_rows], [private.pk])
        self.assertNotIn(alpha.pk, visible_team_site_ids(User.objects.get(pk=self.rosa.pk)))

    def test_a_site_the_run_only_muted_that_a_teammate_moved_into_a_chosen_audience_stays_muted(self):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        private = self.team_folder("Private", audience=[self.marta])
        _, record = self.applied(dead=[dead_site("d1", quiet.pk, "mute")])
        mute = TeamSiteMute.objects.filter(team=self.team, feed=quiet).values("muted_by_id", "muted_date")[0]
        moved = self.edit(
            self.marta, "move_site", feed_id=quiet.pk, from_folder_id=self.root.pk, to_folder_id=private.pk
        )
        self.assertEqual(moved["code"], 1, moved)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.left_items(undone), {("site", quiet.pk): reorganize.NOT_COVERED})
        self.assertEqual(self.owner_subscription(quiet)["active"], False)
        self.assertEqual(
            TeamSiteMute.objects.filter(team=self.team, feed=quiet).values("muted_by_id", "muted_date")[0],
            mute,
        )

    def test_a_site_the_run_unsubscribed_that_was_deleted_or_merged_since_is_left_and_the_rest_goes_back(
        self,
    ):
        # apps/reorganize/test_team_undo.py: the analytics database the merge clears fetch history from isn't a test
        # one.
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        gone, merged, survivor = self.site("gone"), self.site("merged"), self.site("survivor")
        self.add_sites(self.city_hall, gone, merged)
        self.add_sites(self.root, survivor)
        _, record = self.applied(
            ops=[op("o1", "rename", ["City Hall"], name="Civic")],
            dead=[dead_site("d1", gone.pk, "unsubscribe"), dead_site("d2", merged.pk, "unsubscribe")],
        )
        Feed.objects.filter(pk=gone.pk).delete()
        merge_feeds(survivor.pk, merged.pk, force=True)
        survivor_rows = self.rows_of(survivor)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 0, 2))
        self.assertEqual(
            self.left_items(undone),
            {("site", gone.pk): reorganize.LEFT_TEAM, ("site", merged.pk): reorganize.LEFT_TEAM},
        )
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall")
        self.assertFalse(TeamFeed.objects.filter(feed_id__in=[gone.pk, merged.pk]).exists())
        self.assertEqual(self.rows_of(survivor), survivor_rows)
        # apps/reorganize/test_team_undo.py: every row names a feed that is there, which the commit at the end of a
        # real request checks and Django's TestCase never makes.
        connection.check_constraints()

    def test_a_site_the_run_added_that_the_owner_filed_as_their_own_frees_no_place_for_a_mute_to_come_back(
        self,
    ):
        quiet, fresh = self.site("quiet"), self.site("fresh")
        self.add_sites(self.root, quiet)
        _, record = self.applied(
            dead=[dead_site("d1", quiet.pk, "mute")], adds=[add("a1", fresh.pk, ["City Hall"])]
        )
        # apps/reorganize/test_team_undo.py: since, the owner files fresh in a folder of their own, and the team is at
        # its limit.
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, fresh.pk]}])
        limit = self.team_sites_count()
        self.patch(sites, "site_limit", return_value=limit)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.left_items(undone), {("site", quiet.pk): SITE_LIMIT})
        self.assertEqual(
            (self.owner_subscription(quiet)["active"], self.owner_subscription(fresh)["active"]),
            (False, True),
        )
        self.assertEqual(self.rows_of(fresh), [])
        self.assertEqual(self.team_sites_count(), limit)

    def test_a_site_the_owner_followed_before_the_run_added_it_keeps_a_mute_a_teammate_set_since(self):
        owned = self.site("owned")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, owned.pk]}])
        _, record = self.applied(adds=[add("a1", owned.pk, ["City Hall"])])
        muted = self.reader_post(self.marta, "set_feed_mute", feed_id=owned.pk, mute="true")
        self.assertEqual(muted["code"], 1, muted)
        mute = TeamSiteMute.objects.filter(team=self.team, feed=owned).values("muted_by_id", "muted_date")[0]

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 0, 0))
        self.assertEqual(self.rows_of(owned), [])
        self.assertEqual(self.owner_subscription(owned)["active"], False)
        self.assertEqual(
            TeamSiteMute.objects.filter(team=self.team, feed=owned).values("muted_by_id", "muted_date")[0],
            mute,
        )

    def test_a_site_the_team_left_stays_unfollowed_and_a_folder_the_run_made_stays_only_for_what_a_teammate_put_in_it(
        self,
    ):
        courts = self.site("courts")
        _, record = self.applied(
            new_folders={"n1": {"name": "Wire", "parent": []}, "n2": {"name": "Civic", "parent": []}},
            ops=[op("o1", "create", "n1"), op("o2", "create", "n2")],
            moves=[move("m1", self.harbor.pk, [], "n1"), move("m2", self.city.pk, ["City Hall"], "n2")],
        )
        wire = TeamFolder.objects.get(team=self.team, title="Wire")
        civic = TeamFolder.objects.get(team=self.team, title="Civic")
        # apps/reorganize/test_team_undo.py: since, marta takes harbor out of the team and puts courts in Wire.
        self.assertEqual(
            self.edit(self.marta, "remove_site", folder_id=wire.pk, feed_id=self.harbor.pk)["code"], 1
        )
        self.assertEqual(self.edit(self.marta, "add_site", folder_id=wire.pk, feed_id=courts.pk)["code"], 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(
            self.left_items(undone),
            {
                ("folder", wire.pk): reorganize.KEPT_FOR_TEAMMATES,
                ("site", self.harbor.pk): reorganize.LEFT_TEAM,
            },
        )
        self.assertEqual(self.counts(undone), (2, 0, 2))
        self.assertEqual(self.team_tree(), [{"City Hall": [self.city.pk]}, {"Wire": [courts.pk]}])
        self.assertFalse(TeamFolder.objects.filter(pk=civic.pk).exists())
        self.assertIsNone(self.owner_subscription(self.harbor))

    def test_a_folder_whose_old_title_a_teammates_folder_holds_now_comes_back_with_the_first_free_number(
        self,
    ):
        _, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        for title in ("City Hall", "City Hall (2)"):
            self.assertEqual(self.edit(self.marta, "create", title=title)["code"], 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(undone["renamed"], [{"folder_id": self.city_hall.pk, "title": "City Hall (3)"}])
        self.assertEqual(self.counts(undone), (1, 0, 0))
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall (3)")

    def test_two_folders_the_run_made_trade_titles_trade_them_back_with_what_teammates_keep_under_them(self):
        art, biz = self.site("art"), self.site("biz")
        self.team_folder("Arts", feeds=[art])
        self.team_folder("Business", feeds=[biz])
        for title, days in (("Arts", 1), ("Business", 2)):
            MFolderAutoMarkRead.save_folder_setting(self.rosa.pk, "Harbor Dispatch - %s" % title, days)
        before = self.team_tree()
        _, record = self.applied(
            ops=[
                op("o1", "rename", ["Arts"], name="Interim"),
                op("o2", "rename", ["Business"], name="Arts"),
                op("o3", "rename", ["Arts"], name="Business"),
            ]
        )
        self.assertEqual(
            self.auto_mark_read(self.rosa), {"Harbor Dispatch - Business": 1, "Harbor Dispatch - Arts": 2}
        )

        undone = self.undo(self.owner, record)

        self.assertEqual((self.counts(undone), undone["renamed"]), ((2, 0, 0), []))
        self.assertEqual(self.team_tree(), before)
        self.assertEqual(
            self.auto_mark_read(self.rosa), {"Harbor Dispatch - Arts": 1, "Harbor Dispatch - Business": 2}
        )
        self.assertEqual(TeamPathMove.objects.filter(team=self.team).count(), 0)

    def test_mutes_and_an_unsubscribe_come_back_within_the_teams_room_with_their_mute_rows(self):
        quiet, loud, hush = self.site("quiet"), self.site("loud"), self.site("hush")
        self.add_sites(self.root, quiet, loud, hush)
        self.assertEqual(
            self.reader_post(self.marta, "set_feed_mute", feed_id=hush.pk, mute="true")["code"], 1
        )
        hush_mute = TeamSiteMute.objects.filter(team=self.team, feed=hush).values(
            "muted_by_id", "muted_date"
        )[0]
        _, record = self.applied(
            dead=[
                dead_site("d1", quiet.pk, "mute"),
                dead_site("d2", loud.pk, "mute"),
                dead_site("d3", hush.pk, "unsubscribe"),
            ]
        )
        self.assertIsNone(self.owner_subscription(hush))
        # apps/reorganize/test_team_undo.py: the team has room for one more active site now.
        self.patch(sites, "site_limit", return_value=self.team_sites_count() + 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.left_items(undone), {("site", loud.pk): SITE_LIMIT})
        self.assertEqual(
            [self.owner_subscription(feed)["active"] for feed in (quiet, loud, hush)], [True, False, False]
        )
        self.assertFalse(TeamSiteMute.objects.filter(team=self.team, feed=quiet).exists())
        self.assertEqual(
            TeamSiteMute.objects.filter(team=self.team, feed=hush).values("muted_by_id", "muted_date")[0],
            hush_mute,
        )
        self.assertEqual(self.team_feed_ids(self.root), [self.harbor.pk, quiet.pk, loud.pk, hush.pk])

    def test_a_site_the_run_unsubscribed_comes_back_with_its_name_dates_settings_and_training(self):
        stale = self.site("stale")
        self.add_sites(self.city_hall, stale)
        UserSubscription.objects.filter(user=self.owner, feed=stale).update(
            user_title="Old News",
            last_read_date=datetime.datetime(2026, 11, 1, 8, 0),
            mark_read_date=datetime.datetime(2026, 11, 1, 8, 0),
            oldest_unread_story_date=datetime.datetime(2026, 10, 30, 7, 0),
            auto_mark_read_days=5,
            feed_opens=7,
            is_trained=True,
        )
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=stale.pk, social_user_id=0, title="harbor", score=1
        )
        kept = [
            "user_title",
            "active",
            "last_read_date",
            "mark_read_date",
            "oldest_unread_story_date",
            "auto_mark_read_days",
            "feed_opens",
            "is_trained",
        ]
        subscription_before = UserSubscription.objects.filter(user=self.owner, feed=stale).values(*kept)[0]
        stale_rows = self.rows_of(stale)
        _, record = self.applied(dead=[dead_site("d1", stale.pk, "unsubscribe")])
        self.assertIsNone(self.owner_subscription(stale))

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (1, 0, 0))
        self.assertEqual(
            UserSubscription.objects.filter(user=self.owner, feed=stale).values(*kept)[0], subscription_before
        )
        self.assertEqual(self.rows_of(stale), stale_rows)
        self.assertTrue(MClassifierTitle.objects(user_id=self.owner.pk, feed_id=stale.pk).count())

    def test_an_added_site_leaves_every_team_folder_and_a_subscription_the_owner_had_goes_back_to_muted(self):
        fresh, owned = self.site("fresh"), self.site("owned")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, owned.pk]}])
        UserSubscription.objects.filter(user=self.owner, feed=owned).update(active=False)
        owner_folders = self.own_folders_of(self.owner)
        _, record = self.applied(
            adds=[add("a1", fresh.pk, ["City Hall"]), add("a2", owned.pk, ["City Hall"])]
        )
        self.assertEqual(self.owner_subscription(owned)["active"], True)
        # apps/reorganize/test_team_undo.py: since, marta copies fresh to the top level.
        self.assertEqual(self.edit(self.marta, "add_site", feed_id=fresh.pk)["code"], 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 1, 0))
        self.assertEqual((self.rows_of(fresh), self.rows_of(owned)), ([], []))
        self.assertIsNone(self.owner_subscription(fresh))
        self.assertEqual(self.owner_subscription(owned)["active"], False)
        self.assertEqual(self.own_folders_of(self.owner), owner_folders)

    def test_an_undo_changes_nothing_of_the_owners_own_folders_or_a_teammates_own_subscription(self):
        stale = self.site("stale")
        self.add_sites(self.city_hall, stale)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk, stale.pk]}])
        self.own_folders(self.rosa, [{"Mine": [self.harbor.pk]}])
        # apps/reorganize/test_team_undo.py: rosa muted her own copy of harbor, which the team's mute is not.
        UserSubscription.objects.filter(user=self.rosa, feed=self.harbor).update(active=False)
        own_before = {
            user.username: (self.own_folders_of(user), self.subscribed(user)) for user in (self.rosa,)
        }
        owner_folders = self.own_folders_of(self.owner)
        before = self.team_tree()
        _, record = self.applied(
            moves=[move("m1", self.harbor.pk, [], ["City Hall"])],
            dead=[dead_site("d1", stale.pk, "unsubscribe"), dead_site("d2", self.harbor.pk, "mute")],
        )
        self.assertEqual(self.owner_subscription(stale)["active"], True)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 0, 0))
        self.assertEqual(self.team_tree(), before)
        self.assertEqual(self.own_folders_of(self.owner), owner_folders)
        self.assertEqual({"rosa": (self.own_folders_of(self.rosa), self.subscribed(self.rosa))}, own_before)
        self.assertEqual(
            (self.owner_subscription(stale)["active"], self.owner_subscription(self.harbor)["active"]),
            (True, True),
        )

    def test_a_folder_whose_folder_before_is_inside_it_now_stays_and_the_rest_of_the_undo_goes_on(self):
        alpha, beta = self.site("alpha"), self.site("beta")
        region = self.team_folder("Region")
        metro = self.team_folder("Metro", parent=region, feeds=[alpha])
        area = self.team_folder("Area")
        line = self.team_folder("Line", parent=area, feeds=[beta])
        _, record = self.applied(
            ops=[
                op("o1", "nest", ["Region", "Metro"], parent=[]),
                op("o2", "nest", ["Area", "Line"], parent=[]),
                op("o3", "rename", ["Area"], name="Zone"),
                op("o4", "rename", ["City Hall"], name="Civic"),
            ]
        )
        # apps/reorganize/test_team_undo.py: since, marta moves Region into Metro and Zone into Line, each folder into
        # the one the run took out of it. Region is not the run's, so Metro can't go back into it; Zone is, and once it
        # is back at the top level as Area, Line goes back into it.
        self.assertEqual(self.edit(self.marta, "move", folder_id=region.pk, parent_id=metro.pk)["code"], 1)
        self.assertEqual(self.edit(self.marta, "move", folder_id=area.pk, parent_id=line.pk)["code"], 1)

        undone = self.undo(self.owner, record)

        self.assertEqual(self.left_items(undone), {("folder", metro.pk): WOULD_CYCLE})
        self.assertEqual(self.counts(undone), (3, 1, 1))
        self.assertEqual(
            self.team_tree(),
            [
                self.harbor.pk,
                {"Area": [{"Line": [beta.pk]}]},
                {"City Hall": [self.city.pk]},
                {"Metro": [alpha.pk, {"Region": []}]},
            ],
        )

    def test_a_sites_rows_go_back_whatever_order_they_are_in_and_wherever_a_teammate_left_them(self):
        early_metro, early_arts, traded = (
            self.site("early-metro"),
            self.site("early-arts"),
            self.site("traded"),
        )
        arts, metro = self.team_folder("Arts"), self.team_folder("Metro")
        # apps/reorganize/test_team_undo.py: one site's row in Metro is older than its row in Arts, another's is newer,
        # and a third is in both.
        for folder, feed in (
            (metro, early_metro),
            (arts, early_metro),
            (arts, early_arts),
            (metro, early_arts),
        ):
            self.add_sites(folder, feed)
        self.add_sites(arts, traded)
        self.add_sites(metro, traded)
        before = self.team_tree()
        rows_before = {feed.pk: self.rows_of(feed) for feed in (early_metro, early_arts, traded)}
        _, record = self.applied(
            new_folders={"n1": {"name": "Wire", "parent": []}},
            ops=[op("o1", "create", "n1")],
            moves=[
                dict(move("m1", early_metro.pk, ["Metro"], ["Arts"]), removes_copy=True),
                dict(move("m2", early_arts.pk, ["Metro"], ["Arts"]), removes_copy=True),
                move("m3", traded.pk, ["Arts"], "n1"),
            ],
            decisions={"moves": {"m3": {"arrive": True, "leave": False}}},
        )
        # apps/reorganize/test_team_undo.py: since, marta moves the first two sites' rows from Arts to Metro, where the
        # run took their copies away, and makes the third site's two rows trade folders through a folder of hers.
        self.assertEqual(self.edit(self.marta, "create", title="Spare")["code"], 1)
        spare = TeamFolder.objects.get(team=self.team, title="Spare")
        for feed, from_folder, to_folder in (
            (early_metro, arts, metro),
            (early_arts, arts, metro),
            (traded, arts, spare),
            (traded, metro, arts),
            (traded, spare, metro),
        ):
            moved = self.edit(
                self.marta,
                "move_site",
                from_folder_id=from_folder.pk,
                to_folder_id=to_folder.pk,
                feed_id=feed.pk,
            )
            self.assertEqual(moved["code"], 1, moved)
        traded_rows = dict(self.rows_of(traded))
        (arts_row, _), (metro_row, _) = rows_before[traded.pk]
        self.assertEqual((traded_rows[arts_row], traded_rows[metro_row]), (metro.pk, arts.pk))

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (4, 3, 0))
        self.assertEqual(
            {feed.pk: self.rows_of(feed) for feed in (early_metro, early_arts, traded)}, rows_before
        )
        self.assertEqual(self.team_tree(), before + [{"Spare": []}])

    def test_a_site_whose_folder_is_gone_stays_an_icon_goes_back_and_a_site_a_teammate_added_back_returns_to_its_place(
        self,
    ):
        gamma, stale = self.site("gamma"), self.site("stale")
        metro = self.team_folder("Metro", feeds=[stale])
        ledger = self.team_folder("Ledger", feeds=[gamma])
        inner = self.team_folder("Inner", parent=ledger)
        stale_rows = self.rows_of(stale)
        _, record = self.applied(
            ops=[op("o1", "merge", ["Ledger", "Inner"], into=["City Hall"])],
            moves=[move("m1", self.city.pk, ["City Hall"], ["Metro"])],
            dead=[dead_site("d1", stale.pk, "unsubscribe")],
            icons=[icon_entry("i1", ["Metro"])],
        )
        # apps/reorganize/test_team_undo.py: since, a teammate deletes City Hall, which the run emptied but did not
        # change, gives Metro another icon, reads Ledger with read receipts, and adds stale, which she follows on her
        # own, back at the top level.
        self.follow(self.marta, stale)
        for change, data in (
            ("delete", dict(folder_id=self.city_hall.pk)),
            ("icon", dict(folder_id=metro.pk, icon_type="preset", icon_data="star", icon_color="#e53935")),
            ("read_mode", dict(folder_id=ledger.pk, read_mode="receipts")),
            ("add_site", dict(feed_id=stale.pk)),
        ):
            changed = self.edit(self.marta, change, **data)
            self.assertEqual(changed["code"], 1, (change, changed))
        stale_subscription = self.owner_subscription(stale)

        undone = self.undo(self.owner, record)

        self.assertEqual(
            self.left_items(undone),
            {("site", self.city.pk): reorganize.FOLDER_GONE, ("folder", inner.pk): reorganize.NOT_COVERED},
        )
        self.assertEqual(self.counts(undone), (2, 2, 2))
        self.assertEqual(
            self.team_tree(), [self.harbor.pk, {"Ledger": [gamma.pk]}, {"Metro": [self.city.pk, stale.pk]}]
        )
        self.assertEqual(self.rows_of(stale), stale_rows)
        self.assertEqual(self.owner_subscription(stale), stale_subscription)
        metro_icon = self.folder_row(metro.pk)
        self.assertIsNone(TeamFolder.icon_json(*(metro_icon[field] for field in TeamFolder.ICON_FIELDS)))
        self.assertFalse(TeamFolder.objects.filter(pk=inner.pk).exists())

    def test_an_undo_after_a_hand_over_is_refused_whoever_asks(self):
        _, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        self.assertEqual(asked["code"], 1, asked)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)
        self.assertEqual(accepted["code"], 1, accepted)
        self.assertEqual(Team.objects.get(pk=self.team.pk).owner_id, self.marta.pk)

        refused = [self.undo(user, record)["reason"] for user in (self.marta, self.owner)]

        self.assertEqual(refused, [reorganize.HANDED_OVER, reorganize.HANDED_OVER])
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "Civic")

    def test_an_undo_is_refused_to_a_member_and_for_a_record_gone_undone_expired_superseded_or_handed_over(
        self,
    ):
        _, first = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        _, second = self.applied(ops=[op("o1", "rename", ["Civic"], name="Town")])
        state = self.folder_state()

        refused = {
            "member": self.undo(self.rosa, second)["reason"],
            "older": self.undo(self.owner, first)["reason"],
            "unknown": self.post(
                self.owner, "undo_reorganize", team_id=self.team.pk, reorganization_id=second.pk + 1000
            )["reason"],
        }
        TeamReorganization.objects.filter(pk=second.pk).update(
            expire_date=datetime.datetime.now() - datetime.timedelta(seconds=1)
        )
        refused["expired"] = self.undo(self.owner, second)["reason"]
        TeamReorganization.objects.filter(pk=second.pk).update(
            expire_date=datetime.datetime.now() + datetime.timedelta(days=1)
        )
        Team.objects.filter(pk=self.team.pk).update(state_user_id=self.tomas.pk)
        refused["moving"] = self.undo(self.owner, second)["reason"]
        Team.objects.filter(pk=self.team.pk).update(state_user_id=None)
        TeamReorganization.objects.filter(pk=second.pk).update(owner=self.marta)
        refused["handed over"] = self.undo(self.owner, second)["reason"]
        TeamReorganization.objects.filter(pk=second.pk).update(owner=self.owner)

        self.assertEqual(
            refused,
            {
                "member": "not_allowed",
                "older": reorganize.SUPERSEDED,
                "unknown": reorganize.UNDO_NOT_FOUND,
                "expired": reorganize.UNDO_EXPIRED,
                "moving": "team_moving",
                "handed over": reorganize.HANDED_OVER,
            },
        )
        self.assertEqual(self.folder_state(), state)
        self.assertEqual(self.counts(self.undo(self.marta, second)), (1, 0, 0))
        self.assertEqual(self.undo(self.owner, second)["reason"], reorganize.ALREADY_UNDONE)
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "Civic")

    def test_the_undos_answer_and_entry_count_what_was_put_back_replaced_and_left_and_no_member_lists_it(
        self,
    ):
        metro, ledger = self.team_folder("Metro"), self.team_folder("Ledger")
        _, record = self.applied(
            applier=self.marta,
            ops=[
                op("o1", "rename", ["City Hall"], name="Civic"),
                op("o2", "rename", ["Metro"], name="Transit"),
                op("o3", "rename", ["Ledger"], name="Books"),
            ],
        )
        # apps/reorganize/test_team_undo.py: since, a teammate renamed Transit again, and Books is read with read
        # receipts.
        self.assertEqual(self.edit(self.owner, "rename", folder_id=metro.pk, title="Lines")["code"], 1)
        self.assertEqual(
            self.edit(self.owner, "read_mode", folder_id=ledger.pk, read_mode="receipts")["code"], 1
        )

        undone = self.undo(self.owner, record)

        self.assertEqual(self.counts(undone), (2, 1, 1))
        self.assertEqual(self.left_items(undone), {("folder", ledger.pk): reorganize.NOT_COVERED})
        [entry] = TeamActivity.objects.filter(team=self.team, action=reorganize.UNDO_ACTION)
        self.assertEqual(
            (entry.actor, entry.details),
            (
                self.owner,
                {
                    "reorganization_id": record.pk,
                    "applied_by": self.marta.pk,
                    "put_back": 2,
                    "replaced": 1,
                    "left": 1,
                },
            ),
        )
        entries = {
            user.username: self.get(user, "activity", team_id=self.team.pk)["activities"]
            for user in (self.marta, self.rosa)
        }
        listed = {username: [item["action"] for item in items] for username, items in entries.items()}
        self.assertIn(reorganize.UNDO_ACTION, listed["marta"])
        self.assertNotIn(reorganize.UNDO_ACTION, listed["rosa"])
        # apps/reorganize/test_team_undo.py: a member lists neither entry, so nothing offers them its Undo or names
        # who made or applied a reorganization (failure 47).
        self.assertNotIn(reorganize.ACTION, listed["rosa"])
        self.assertEqual(
            [
                item
                for item in entries["rosa"]
                if "undo_until" in item
                or {"made_by", "applied_by", "reorganization_id"} & set(item["details"])
            ],
            [],
        )

    def test_an_undo_that_fails_partway_changes_nothing_and_can_be_tried_again(self):
        quiet = self.site("quiet")
        self.add_sites(self.root, quiet)
        _, record = self.applied(
            ops=[op("o1", "rename", ["City Hall"], name="Civic")], dead=[dead_site("d1", quiet.pk, "mute")]
        )
        state = self.folder_state()
        self.heard()

        # apps/reorganize/test_team_undo.py: the database refuses the mute's undo, after City Hall's name went back
        # and its path move was recorded.
        with patch.object(UserSubscription, "save", side_effect=DatabaseError("connection lost")):
            with self.assertRaises(DatabaseError):
                self.undo(self.owner, record)

        self.assertEqual(self.folder_state(), state)
        self.assertFalse(TeamPathMove.objects.filter(team=self.team).exists())
        record.refresh_from_db()
        self.assertEqual((record.undone_date, record.outcome), (None, None))
        self.assertEqual((self.reloads(), self.heard()), ([], []))

        self.assertEqual(self.counts(self.undo(self.owner, record)), (2, 0, 0))
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall")

    def test_a_proposal_whose_undo_ended_with_its_process_after_the_commit_is_undone_by_the_next_read(self):
        class ProcessGone(BaseException):
            """apps/reorganize/test_team_undo.py: the process ends here, so nothing after it runs."""

        proposal, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        with patch.object(reorganize._TeamUndo, "finish", side_effect=ProcessGone):
            with self.assertRaises(ProcessGone):
                self.undo(self.owner, record)
        self.assertEqual(self.stored(proposal).status, APPLIED)

        shown = self.team_status(self.marta)["proposal"]

        self.assertEqual(shown["status"], UNDONE)
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall")


class Test_TeamUndoOffered(TeamUndoMixin, ReorganizeGauges, TestCase):
    """apps/reorganize/test_team_undo.py: what a client reads about a team's undo: the dialog's undo of a team's
    proposal, can_undo, undo_until and superseded_undo, Activity's Undo and names, the hourly deletion of records that
    ran out, and /monitor/reorganize."""

    def dialog_undo(self, user, proposal_id):
        return self.reorganize(user, "undo", proposal_id=str(proposal_id))

    def offered(self, user):
        """(can_undo, undo_until) of the team's proposal as `user`'s dialog shows it."""
        shown = self.team_status(user)["proposal"]
        return shown["can_undo"], shown["undo_until"]

    def activity_offers(self, user):
        """{reorganization id: (undoable, undo_until)} of each apply's entry in `user`'s Activity."""
        return {
            item["details"]["reorganization_id"]: (item["undoable"], item["undo_until"])
            for item in self.get(user, "activity", team_id=self.team.pk)["activities"]
            if item["action"] == reorganize.ACTION
        }

    @contextlib.contextmanager
    def records_read_whole(self):
        """The ids of the TeamReorganization rows the ORM builds holding before or changes while the block runs. A
        row read with values() is never built, and one read with only() or defer() is built without them. The SQL a
        test captures can't tell, since NewsBlur's query log writes every column list as *."""
        whole = []
        build = TeamReorganization.from_db.__func__

        def counted(cls, db, field_names, values):
            record = build(cls, db, field_names, values)
            if {"before", "changes"} & set(field_names):
                whole.append(record.pk)
            return record

        with patch.object(TeamReorganization, "from_db", classmethod(counted)):
            yield whole

    def test_the_dialogs_undo_of_a_teams_proposal_is_the_teams_undo_and_a_persons_own_stays_their_own(self):
        self.own_folders(self.marta, [{"Inbox": [self.weather.pk]}])
        own_id = self.proposal_on(self.marta, ops=[op("o1", "rename", "e0", name="Mail")])
        self.assertEqual(self.reorganize(self.marta, "apply", proposal_id=own_id)["code"], 1)
        proposal, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        owners_own = self.own_folders_of(self.owner)

        # apps/reorganize/test_team_undo.py: marta's own undo puts back only her own folders, and the team's
        # reorganization stands.
        own_undone = self.dialog_undo(self.marta, own_id)
        self.assertEqual(own_undone["code"], 1, own_undone)
        self.assertNotIn("put_back", own_undone)
        self.assertEqual(self.own_folders_of(self.marta), [{"Inbox": [self.weather.pk]}])
        record.refresh_from_db()
        self.assertIsNone(record.undone_date)
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "Civic")

        # apps/reorganize/test_team_undo.py: marta, a manager who did not apply it, undoes the team's proposal from
        # the dialog.
        undone = self.dialog_undo(self.marta, proposal.id)

        self.assertEqual(
            {
                key: undone.get(key)
                for key in ("code", "put_back", "replaced", "left", "left_items", "renamed")
            },
            {"code": 1, "put_back": 1, "replaced": 0, "left": 0, "left_items": [], "renamed": []},
        )
        shown = undone["proposal"]
        self.assertEqual(
            (shown["id"], shown["status"], shown["can_undo"], shown["undo_until"]),
            (str(proposal.id), UNDONE, False, None),
        )
        self.assertIn("City Hall", folder_titles(undone["folders"]))
        self.assertNotIn("Civic", folder_titles(undone["folders"]))
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall")
        record.refresh_from_db()
        self.assertEqual(record.undone_by, self.marta)
        self.assertEqual(self.own_folders_of(self.owner), owners_own)
        self.assertEqual(self.own_folders_of(self.marta), [{"Inbox": [self.weather.pk]}])

        again = self.dialog_undo(self.owner, proposal.id)
        never_applied = self.dialog_undo(self.owner, self.proposal_ready().id)
        self.assertEqual(
            [
                (answer["code"], answer["reason"], bool(answer["message"]))
                for answer in (again, never_applied)
            ],
            [(-1, reorganize.ALREADY_UNDONE, True), (-1, reorganize.UNDO_NOT_FOUND, True)],
        )

    def test_an_undone_proposal_says_who_undid_it_when_and_what_came_of_it_while_its_record_is_kept(self):
        metro = self.team_folder("Metro")
        proposal, record = self.applied(
            ops=[
                op("o1", "rename", ["City Hall"], name="Civic"),
                op("o2", "rename", ["Metro"], name="Transit"),
            ]
        )
        # apps/reorganize/test_team_undo.py: since, the owner renamed Transit again, so the undo replaces that change.
        self.assertEqual(self.edit(self.owner, "rename", folder_id=metro.pk, title="Lines")["code"], 1)
        undone = self.dialog_undo(self.marta, proposal.id)
        self.assertEqual(self.counts(undone), (2, 1, 0))
        record.refresh_from_db()

        shown = self.team_status(self.owner)["proposal"]

        self.assertEqual(
            (shown["status"], shown["undone_by"], shown["undone_date"], shown["undo_outcome"]),
            (
                UNDONE,
                {"user_id": self.marta.pk, "username": "marta"},
                record.undone_date.strftime(ISO),
                {key: undone[key] for key in ("put_back", "replaced", "left", "left_items", "renamed")},
            ),
        )
        # apps/reorganize/test_team_undo.py: once the record is gone, as the hourly task deletes one, the summary
        # says only that it was undone.
        TeamReorganization.objects.filter(pk=record.pk).delete()
        gone = self.team_status(self.owner)["proposal"]
        self.assertEqual(
            (gone["status"], gone["undone_by"], gone["undone_date"], gone["undo_outcome"]),
            (UNDONE, None, None, None),
        )

    def test_a_team_proposal_offers_its_undo_exactly_while_the_undo_would_go_through(self):
        proposal, record = self.applied(
            applier=self.marta, ops=[op("o1", "rename", ["City Hall"], name="Civic")]
        )
        until = record.expire_date.strftime(ISO)
        self.assertEqual([self.offered(user) for user in (self.owner, self.marta)], [(True, until)] * 2)
        state = self.folder_state()

        def refused_while(**changed):
            """What marta's dialog offers and what the owner's undo answers while the record is changed so."""
            kept = {field: getattr(record, field) for field in changed}
            TeamReorganization.objects.filter(pk=record.pk).update(**changed)
            seen = (self.offered(self.marta), self.dialog_undo(self.owner, proposal.id)["reason"])
            TeamReorganization.objects.filter(pk=record.pk).update(**kept)
            return seen

        refused = {
            "out of days": refused_while(expire_date=datetime.datetime.now() - SECOND),
            "handed over": refused_while(owner=self.marta),
        }
        # apps/reorganize/test_team_undo.py: a later reorganization of the team's, standing.
        later = TeamReorganization.objects.create(
            team=self.team,
            actor=self.owner,
            owner=self.owner,
            proposal_id="0" * 24,
            created_date=record.created_date + SECOND,
            expire_date=record.expire_date + SECOND,
        )
        refused["superseded"] = (
            self.offered(self.marta),
            self.dialog_undo(self.owner, proposal.id)["reason"],
        )
        later.delete()

        self.assertEqual(
            refused,
            {
                "out of days": ((False, None), reorganize.UNDO_EXPIRED),
                "handed over": ((False, None), reorganize.HANDED_OVER),
                "superseded": ((False, None), reorganize.SUPERSEDED),
            },
        )
        self.assertEqual(self.folder_state(), state)
        self.assertEqual(self.offered(self.marta), (True, until))
        self.assertEqual(self.dialog_undo(self.owner, proposal.id)["code"], 1)
        self.assertEqual(self.offered(self.marta), (False, None))

        # apps/reorganize/test_team_undo.py: another apply, whose record then goes, as the hourly task deletes one.
        second, gone = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Town")])
        self.assertEqual(self.offered(self.marta), (True, gone.expire_date.strftime(ISO)))
        gone.delete()
        self.assertEqual(
            (self.offered(self.marta), self.dialog_undo(self.owner, second.id)["reason"]),
            ((False, None), reorganize.UNDO_NOT_FOUND),
        )

    def test_activity_offers_undo_only_on_the_reorganization_an_undo_would_take_and_names_who_made_and_applied_it(
        self,
    ):
        first_proposal = self.proposal_ready(
            starter=self.marta, ops=[op("o1", "rename", ["City Hall"], name="Civic")]
        )
        self.assertEqual(self.apply(self.marta, first_proposal)["code"], 1)
        first = TeamReorganization.objects.get(proposal_id=str(first_proposal.id))
        _, second = self.applied(ops=[op("o1", "rename", ["Civic"], name="Town")])

        # apps/reorganize/test_team_undo.py: only the newest reorganization not undone, for the owner and managers alike.
        self.assertEqual(
            [self.activity_offers(user) for user in (self.owner, self.marta)],
            [{first.pk: (False, None), second.pk: (True, str(second.expire_date))}] * 2,
        )
        self.assertEqual(self.counts(self.undo(self.marta, second)), (1, 0, 0))
        # apps/reorganize/test_team_undo.py: with the newer one undone, the older one is the one an undo takes.
        self.assertEqual(
            self.activity_offers(self.marta),
            {first.pk: (True, str(first.expire_date)), second.pk: (False, None)},
        )
        TeamReorganization.objects.filter(pk=first.pk).update(expire_date=datetime.datetime.now() - SECOND)
        ran_out = self.activity_offers(self.marta)
        TeamReorganization.objects.filter(pk=first.pk).update(expire_date=first.expire_date, owner=self.marta)
        handed_over = self.activity_offers(self.marta)
        self.assertEqual((ran_out, handed_over), ({first.pk: (False, None), second.pk: (False, None)},) * 2)

        listed = self.get(self.marta, "activity", team_id=self.team.pk)["activities"]
        made_by = {
            item["details"]["reorganization_id"]: item["details"]["made_by"]
            for item in listed
            if item["action"] == reorganize.ACTION
        }
        [undone] = [item for item in listed if item["action"] == reorganize.UNDO_ACTION]
        self.assertEqual(
            (made_by, undone["details"]["applied_by"]),
            (
                {
                    first.pk: {"user_id": self.marta.pk, "username": "marta"},
                    second.pk: {"user_id": self.owner.pk, "username": "owner"},
                },
                {"user_id": self.owner.pk, "username": "owner"},
            ),
        )
        # apps/reorganize/test_team_undo.py: the entries keep ids, so one naming an account deleted since names nobody.
        entry = TeamActivity.objects.get(pk=undone["id"])
        entry.details["applied_by"] = GONE_USER_ID
        entry.save()
        [undone] = [
            item
            for item in self.get(self.marta, "activity", team_id=self.team.pk)["activities"]
            if item["action"] == reorganize.UNDO_ACTION
        ]
        self.assertIsNone(undone["details"]["applied_by"])

    def test_whether_an_undo_is_offered_reads_no_record_whole_and_costs_a_member_nothing(self):
        self.applied(applier=self.marta, ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        self.applied(ops=[op("o1", "rename", ["Civic"], name="Town")])

        def reads(user, path, **data):
            """(queries of the team's reorganization records, the records read whole, queries naming people by id) a
            request makes."""
            with CaptureQueriesContext(connection) as queries, self.records_read_whole() as whole:
                response = self.client_for(user).get(path, data)
            self.assertEqual(response.status_code, 200)
            records = [query["sql"] for query in queries if '"team_teamreorganization"' in query["sql"]]
            naming = [query["sql"] for query in queries if '"auth_user"."id" IN' in query["sql"]]
            return len(records), whole, len(naming)

        self.assertEqual(reads(self.marta, "/team/activity", team_id=self.team.pk), (1, [], 1))
        self.assertEqual(reads(self.rosa, "/team/activity", team_id=self.team.pk), (0, [], 0))
        self.assertEqual(reads(self.marta, "/reorganize/status", scope="team")[1], [])

    def test_the_status_names_the_reorganization_an_apply_would_end_the_undo_of(self):
        _, record = self.applied(applier=self.marta, ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        named = {"user_id": self.marta.pk, "username": "marta"}
        date = record.created_date.strftime(ISO)

        def superseded():
            return self.team_status(self.owner)["superseded_undo"]

        # apps/reorganize/test_team_undo.py: while the team's proposal is the applied one, no apply can come.
        seen = [superseded()]
        self.proposal_ready(ops=[op("o1", "rename", ["Civic"], name="Town")])
        seen.append(superseded())
        TeamReorganization.objects.filter(pk=record.pk).update(actor=None)
        seen.append(superseded())
        TeamReorganization.objects.filter(pk=record.pk).update(
            actor=self.marta, expire_date=datetime.datetime.now() - SECOND
        )
        seen.append(superseded())
        TeamReorganization.objects.filter(pk=record.pk).update(expire_date=record.expire_date)
        self.assertEqual(self.counts(self.undo(self.owner, record)), (1, 0, 0))
        seen.append(superseded())

        self.assertEqual(
            seen,
            [
                None,
                {"applied_by": named, "date": date},
                {"applied_by": None, "date": date},
                None,
                None,
            ],
        )

    def test_the_hourly_task_deletes_the_records_that_ran_out_and_keeps_the_rest_and_their_activity(self):
        class ProcessGone(BaseException):
            """apps/reorganize/test_team_undo.py: the process ends here, so nothing after it runs."""

        proposal = self.proposal_ready(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        with patch.object(reorganize._TeamApply, "finish", side_effect=ProcessGone):
            with self.assertRaises(ProcessGone):
                self.apply(self.owner, proposal)
        record = TeamReorganization.objects.get(proposal_id=str(proposal.id))

        with patch.object(SetUpTeamSites, "delay") as set_up:
            TeamProGrants()
            self.assertTrue(TeamReorganization.objects.filter(pk=record.pk).exists())
            self.assertEqual(self.stored(proposal).status, APPLYING)
            # apps/reorganize/test_team_undo.py: it runs out, with a site's setup still left on it since a week ago.
            TeamReorganization.objects.filter(pk=record.pk).update(
                expire_date=datetime.datetime.now() - SECOND,
                pending_work={
                    "since": (datetime.datetime.now() - datetime.timedelta(days=8)).isoformat(),
                    "set_up": [[self.harbor.pk, False, False]],
                },
            )
            with CaptureQueriesContext(connection) as queries, self.records_read_whole() as whole:
                TeamProGrants()

        self.assertFalse(TeamReorganization.objects.filter(pk=record.pk).exists())
        set_up.assert_not_called()
        # apps/reorganize/test_team_undo.py: one DELETE, which reads no record whole.
        deletes = [
            query["sql"] for query in queries if 'DELETE FROM "team_teamreorganization"' in query["sql"]
        ]
        self.assertEqual((len(deletes), whole), (1, []))
        # apps/reorganize/test_team_undo.py: the proposal its apply left applying is applied, not made ready again,
        # and its Activity entry stays, without Undo.
        shown = self.team_status(self.marta)["proposal"]
        self.assertEqual(
            (
                shown["id"],
                shown["status"],
                shown["reorganization_id"],
                shown["can_undo"],
                shown["undo_until"],
            ),
            (str(proposal.id), APPLIED, record.pk, False, None),
        )
        self.assertEqual(self.activity_offers(self.marta), {record.pk: (False, None)})
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "Civic")

    def test_an_undo_whose_process_ended_after_its_commit_leaves_its_proposal_undone_when_the_record_goes(
        self,
    ):
        class ProcessGone(BaseException):
            """apps/reorganize/test_team_undo.py: the process ends here, so nothing after it runs."""

        proposal, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        with patch.object(reorganize._TeamUndo, "finish", side_effect=ProcessGone):
            with self.assertRaises(ProcessGone):
                self.undo(self.owner, record)
        record.refresh_from_db()
        self.assertEqual(self.stored(proposal).status, APPLIED)
        # apps/reorganize/test_team_undo.py: the record runs out before anyone reads the team's proposals.
        TeamReorganization.objects.filter(pk=record.pk).update(expire_date=datetime.datetime.now() - SECOND)

        TeamProGrants()

        self.assertFalse(TeamReorganization.objects.filter(pk=record.pk).exists())
        stored = self.stored(proposal)
        self.assertEqual(stored.status, UNDONE)
        self.assertAlmostEqual(
            stored.undone_date, record.undone_date, delta=datetime.timedelta(milliseconds=1)
        )
        self.assertEqual(self.team_status(self.marta)["proposal"]["status"], UNDONE)

    def test_a_record_past_its_days_keeps_the_work_an_undo_left_just_before_until_its_task_takes_it(self):
        stale = self.site("stale")
        self.add_sites(self.city_hall, stale)
        _, record = self.applied(dead=[dead_site("d1", stale.pk, "unsubscribe")])
        queued = []
        self.patch(SetUpTeamSites, "delay", side_effect=lambda **kwargs: queued.append(kwargs))
        # apps/reorganize/test_team_undo.py: the undo comes just before the record runs out, and the setup task it
        # queued is still waiting when the hourly task runs.
        self.assertEqual(self.counts(self.undo(self.owner, record)), (1, 0, 0))
        TeamReorganization.objects.filter(pk=record.pk).update(expire_date=datetime.datetime.now() - SECOND)

        TeamProGrants()

        self.assertTrue(TeamReorganization.objects.filter(pk=record.pk).exists())
        self.assertEqual(self.undo(self.marta, record)["reason"], reorganize.ALREADY_UNDONE)
        set_up = []
        with patch.object(
            team_tasks,
            "set_up_team_sites",
            side_effect=lambda started, fetch_now=True: set_up.append([feed.pk for feed, _, _ in started]),
        ):
            for kwargs in queued:
                SetUpTeamSites.apply(kwargs=kwargs).get()
        self.assertEqual((queued, set_up), ([{"reorganization_id": record.pk}], [[stale.pk]]))

        TeamProGrants()

        self.assertFalse(TeamReorganization.objects.filter(pk=record.pk).exists())

    def test_a_lapsed_teams_activity_offers_no_undo_and_its_undo_is_refused(self):
        _, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)

        self.assertEqual(self.activity_offers(self.owner), {record.pk: (False, None)})
        # apps/reorganize/test_team_undo.py: the dialog shows a lapsed team's proposal to nobody.
        self.assertEqual(self.team_status(self.owner)["reason"], NOT_ALLOWED)
        self.assertEqual(self.undo(self.owner, record)["reason"], "team_inactive")

    def test_a_team_being_handed_over_is_offered_no_undo_in_activity_or_the_dialog(self):
        proposal, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        Team.objects.filter(pk=self.team.pk).update(state_user_id=self.tomas.pk)

        self.assertEqual(self.activity_offers(self.marta), {record.pk: (False, None)})
        self.assertEqual(self.offered(self.marta), (False, None))
        self.assertEqual(self.dialog_undo(self.owner, proposal.id)["reason"], "team_moving")
        # apps/reorganize/test_team_undo.py: once the hand over has moved the team, the same reorganization is offered.
        Team.objects.filter(pk=self.team.pk).update(state_user_id=None)
        self.assertEqual(self.activity_offers(self.marta), {record.pk: (True, str(record.expire_date))})

    def test_the_monitor_counts_a_teams_apply_and_undo_with_a_persons_own(self):
        def readers():
            """The Archive or Pro readers /monitor/reorganize counts as having applied and undone in the last day."""
            gauges = self.gauges(now=datetime.datetime.now() + datetime.timedelta(minutes=1))
            return [
                self.value(gauges, metric="readers", step=step, plan="archive")
                for step in ("applied", "undid")
            ]

        before = readers()
        proposal, _ = self.applied(applier=self.marta, ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        applied = readers()
        self.assertEqual(self.dialog_undo(self.marta, proposal.id)["code"], 1)
        undone = readers()

        self.assertEqual(
            [after - earlier for earlier, after in zip(before, applied)]
            + [after - earlier for earlier, after in zip(applied, undone)],
            [1, 0, 0, 1],
        )


class Test_TeamUndoAtOnce(TeamUndoMixin, TransactionTestCase):
    def test_two_people_pressing_undo_at_once_undo_it_once(self):
        _, record = self.applied(ops=[op("o1", "rename", ["City Hall"], name="Civic")])
        clients = {user.username: self.client_for(user) for user in (self.owner, self.marta)}

        def undo_by(username):
            return lambda: json.decode(
                clients[username]
                .post("/team/undo_reorganize", {"team_id": self.team.pk, "reorganization_id": record.pk})
                .content
            )

        first, second = self.while_held(self.team.lock, undo_by("marta"), undo_by("owner"))

        self.assertEqual((first["code"], second["reason"]), (1, reorganize.ALREADY_UNDONE))
        self.assertEqual(
            TeamActivity.objects.filter(team=self.team, action=reorganize.UNDO_ACTION).count(), 1
        )
        self.assertEqual(TeamFolder.objects.get(pk=self.city_hall.pk).title, "City Hall")
        self.assertEqual(TeamReorganization.objects.get(pk=record.pk).undone_by, self.owner)
