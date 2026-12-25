"""Read receipts and personal folders (apps/team/read_rows.py): each teammate reads, counts and marks a team site in such
a folder on a read state of their own, started from the team's, while its training, mute and settings stay the team's;
read receipts tell everyone who gets the site who read each story, and a personal folder tells nobody anything.

Ways this can fail, listed before the code:
- a teammate's counts or unread stories in a read receipts or personal folder are the team's, or in a shared folder
  their own; the owner reads anything but the team's own subscription;
- a read or a mark by one changes someone else's read state, or tells their open pages the story is read;
- a switch from shared starts people with nothing read, loses their own reads of a site they follow, starts a site
  twice, or starts a site for someone who doesn't get its folder, or for a site that is shared through another folder;
- a switch stopped part way and run again starts a read state twice or loses a read made in between;
- someone who opens the folder before their own read state started reads nothing, or marks the team's;
- a read state outlives its reason (return to shared, the site taken out, the folder deleted or shared with fewer,
  the seat ended, the team lapsed), or takes away a subscription the person files in their own folders;
- these subscriptions show in a person's own folders, exports, site counts, feed chooser or deletions;
- a training or mute change counts the team's subscription again and nobody else's;
- a mark in read receipts or personal mode keeps a team Undo, asks the team's question or tells the team;
- personal mode records or answers who read a story anywhere;
- a teammate pays for any of it on a team whose folders are all shared;
- Coverage shows a read receipts folder's assignees the team's counts instead of their own, counts a site they get only
  in a personal folder, takes a count that waits for their feed list for caught up, or calls out the folder instead of
  the assignee who left it unread;
- Coverage shows anything of anyone's reading in a personal folder, or a shared folder above one counts the owner's own
  reading there among the team's numbers;
- Coverage costs more for a team without read receipts folders, or more than one query for any number of them;
- a mark started from a seat read before a change took the site away records a read state, makes a subscription or
  marks the team's read state;
- a return to shared loses a mark of the whole site that reached someone's own read state after the first join, moves
  the team's read date back past a mark made while it joins, or ends a read state joined seconds before its catch up;
- a page of sites the holding account doesn't follow fails the task and is tried again;
- a start copies a large read set in one step, records a read state before its copy is whole, or loses where a stopped
  copy got to;
- an ended read state leaves the team's reads in the person's read sets, or Read stories lists reads that were never
  theirs;
- a start's copy reaches someone's read sets before it is published, so one refused at its publish, as a seat that
  ended while it was staged, leaves the team's reads with a person who then follows the site on their own, or waits
  for a clearing that never comes;
- a return joins someone's reads to the team's after the site stopped being shared for them, between the join's
  staging and its publish;
- a later record of the same person and site takes the progress of an earlier one's return, so it skips its own join
  or ends before its own interval;
- a catch up's interval runs from before the first join was whole, so a join that took longer than the interval ends
  as soon as it is whole, while a request from before can still mark the person's own read state;
- clearing an ended read state, or forgetting a return, frees a large set on the story Redis's main thread (DEL);
- the feed lists name no mode for a site a person gets only in personal folders."""

import datetime
import threading
import time
import uuid
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection, reset_queries
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierTitle
from apps.feed_import.models import OPMLExporter
from apps.reader.models import RUserStory, UserSubscription, UserSubscriptionFolders
from apps.team import read_rows, reads
from apps.team.accounts import TeamAccounts, site_accounts
from apps.team.folder_edits import set_folder_audience, set_folder_read_mode
from apps.team.grants import activate_team, deactivate_team
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamMember,
    TeamReadRow,
    TeamReadRowSettling,
    TeamReadUndo,
)
from apps.team.read_rows import finish_left_read_rows, settle_read_rows
from apps.team.sites import TeamSites
from apps.team.tasks import SettleTeamReadRows
from apps.team.test_marking import MarkingMixin

PERSONAL, RECEIPTS, SHARED = TeamFolder.MODE_PERSONAL, TeamFolder.MODE_RECEIPTS, TeamFolder.MODE_SHARED


class ReadModesMixin(MarkingMixin):
    """apps/team/test_read_modes.py: Harbor Dispatch as MarkingMixin has it (City Hall with city, harbor in the top
    level folder, Competitors with rival for marta, the owner's own Desk with weather), and three more folders made
    shared, as every team folder starts: Receipts with port, Personal with schools and dock, and Board with memo for
    marta alone. dock is in City Hall too. rosa follows port in a folder of her own, Mine, and read one of its stories
    there before port became a team site. The owner read one port story for the team."""

    first_ids = (("auth_user", 934000), ("feeds", 993004000), ("team_team", 934000))

    def setUp(self):
        super().setUp()
        self.port, self.schools, self.memo, self.dock = (
            self.site(name) for name in ("port", "schools", "memo", "dock")
        )
        self.own_folders(self.rosa, [{"Mine": [self.port.pk]}])
        self.receipts = self.team_folder("Receipts", feeds=[self.port])
        self.personal = self.team_folder("Personal", feeds=[self.schools, self.dock])
        self.board = self.team_folder("Board", audience=[self.marta], feeds=[self.memo])
        self.add_sites(self.city_hall, self.dock)
        self.opens = self.story(self.port, "Port opens", days_ago=1)
        self.closes = self.story(self.port, "Port closes", days_ago=2)
        self.fees = self.story(self.port, "Port fees", days_ago=3)
        self.board_vote = self.story(self.schools, "School board", days_ago=1)
        self.lunch = self.story(self.schools, "School lunch", days_ago=2)
        self.memo_story = self.story(self.memo, "Memo one", days_ago=1)
        self.dock_vote = self.story(self.dock, "Dock vote", days_ago=1)
        for user, story in ((self.rosa, self.closes), (self.owner, self.fees)):
            self.r.sadd("RS:%s" % user.pk, story.story_hash)
            self.r.sadd("RS:%s:%s" % (user.pk, self.port.pk), story.story_hash)
        UserSubscription.objects.update(needs_unread_recalc=True)

    def set_mode(self, user, folder, mode):
        answer = self.team_post(user, "folders/read_mode", folder_id=folder.pk, read_mode=mode)
        self.assertEqual(answer["code"], 1, answer)
        return answer

    def own_reads(self):
        """{(username, site title)} of every teammate's own read state of a team site."""
        return {
            (row.user.username, row.feed.feed_title)
            for row in TeamReadRow.objects.filter(team=self.team).select_related("user", "feed")
        }

    def counts(self, user, *feeds):
        listed = self.feed_list(user)["feeds"]
        return {feed.feed_title: listed[str(feed.pk)]["nt"] for feed in feeds}

    def switch_modes(self):
        self.set_mode(self.owner, self.receipts, RECEIPTS)
        self.set_mode(self.marta, self.personal, PERSONAL)
        self.set_mode(self.owner, self.board, RECEIPTS)


class Test_TeamReadModes(ReadModesMixin, TestCase):
    def test_a_switch_from_shared_starts_each_teammate_on_a_read_state_of_their_own_from_the_teams(self):
        rosa_port = self.sub(self.rosa, self.port)

        self.switch_modes()

        # test_read_modes.py: everyone but the owner, for the sites they see in read receipts and personal folders
        # only: never dock, which City Hall shares, and memo only for marta, the one teammate who gets Board.
        self.assertEqual(
            self.own_reads(),
            {(user, site) for user in ("marta", "rosa", "tomas") for site in ("port", "schools")}
            | {("marta", "memo")},
        )
        # test_read_modes.py: rosa's own subscription to port holds her read state, theirs made for the others and
        # placed in none of their folders.
        self.assertEqual(self.sub(self.rosa, self.port).pk, rosa_port.pk)
        self.assertTrue(UserSubscription.objects.filter(user=self.tomas, feed=self.port).exists())
        expected = {"Port opens": 0, "Port closes": 0, "Port fees": 1}
        for user in (self.owner, self.marta, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.site_states(user, self.port), expected)
        # test_read_modes.py: what rosa read in Mine stays read, with what the team had read.
        self.assertEqual(self.site_states(self.rosa, self.port), dict(expected, **{"Port closes": 1}))
        self.assertEqual(self.counts(self.tomas, self.port, self.schools), {"port": 2, "schools": 2})
        self.assertEqual(self.counts(self.rosa, self.port), {"port": 1})

        self.mark_read(self.tomas, self.opens, self.board_vote, self.dock_vote)

        self.assertEqual(self.counts(self.tomas, self.port, self.schools), {"port": 1, "schools": 1})
        for user in (self.owner, self.marta, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(self.site_states(user, self.port)["Port opens"], 0)
                self.assertEqual(self.site_states(user, self.schools)["School board"], 0)
        self.assertEqual(self.counts(self.owner, self.port, self.schools), {"port": 2, "schools": 2})
        # test_read_modes.py: dock is shared through City Hall, so the read is the team's.
        for user in (self.owner, self.rosa):
            with self.subTest(user=user.username, site="dock"):
                self.assertEqual(self.site_states(user, self.dock), {"Dock vote": 1})
        self.assertIn(self.dock_vote.story_hash, self.read_set(self.owner, self.dock))
        self.assertNotIn(self.opens.story_hash, self.read_set(self.owner, self.port))
        self.assertIn(self.opens.story_hash, self.read_set(self.tomas, self.port))

    def test_read_receipts_say_who_read_a_story_and_how_many_get_it_and_a_personal_folder_says_nothing(self):
        self.switch_modes()
        self.messages.clear()

        self.mark_read(self.tomas, self.opens, self.board_vote)

        # test_read_modes.py: only tomas's own pages hear that the stories are read.
        self.assertEqual(self.told("story:read:%s" % self.opens.story_hash), {"tomas"})
        self.assertEqual(self.told("story:read:%s" % self.board_vote.story_hash), {"tomas"})
        # test_read_modes.py: everyone who gets port hears that tomas read one of its stories, which changes the
        # count of its readers and turns nothing read for them. Nobody hears of the personal folder's.
        receipts = [(channel, message) for channel, message in self.messages if message.startswith("team:")]
        self.assertEqual({channel for channel, _ in receipts}, {"owner", "marta", "rosa", "tomas"})
        self.assertTrue(all(message.endswith(self.opens.story_hash) for _, message in receipts))
        self.assertFalse(self.r.exists("TR:%s:%s" % (self.team.pk, self.board_vote.story_hash)))

        port_stories = self.reader_get(self.rosa, "feed/%s" % self.port.pk, read_filter="all")["stories"]
        self.assertEqual(
            {story["story_title"]: [reader for reader, _ in story["team_reads"]] for story in port_stories},
            {"Port opens": [self.tomas.pk], "Port closes": [], "Port fees": []},
        )
        school_stories = self.reader_get(self.rosa, "feed/%s" % self.schools.pk, read_filter="all")["stories"]
        self.assertFalse(any("team_reads" in story for story in school_stories))
        listed = self.feed_list(self.rosa)
        everyone = sorted(user.pk for user in (self.owner, self.marta, self.rosa, self.tomas))
        self.assertEqual(listed["team_site_receivers"], {str(self.port.pk): everyone})
        self.assertEqual(listed["team_sites"][str(self.port.pk)], RECEIPTS)
        self.assertNotIn(str(self.schools.pk), listed["team_sites"])
        # test_read_modes.py: nobody is asked before marking a read receipts or personal site read, as nobody else's
        # read state changes.
        for site in (self.port, self.schools):
            self.assertNotIn(str(site.pk), listed["team_site_readers"])

        # test_read_modes.py: the owner reads the team's own subscription, and a read of theirs there is one more
        # receipt, as anyone's is.
        self.messages.clear()
        self.mark_read(self.owner, self.closes)
        self.assertIn(self.closes.story_hash, self.read_set(self.owner, self.port))
        self.assertEqual(self.site_states(self.tomas, self.port)["Port closes"], 0)
        self.assertEqual(self.told("story:read:%s" % self.closes.story_hash), {"owner"})
        self.assertEqual(
            {channel for channel, message in self.messages if message.startswith("team:read:")},
            {"owner", "marta", "rosa", "tomas"},
        )

    def test_marks_in_read_receipts_and_personal_folders_change_the_markers_own_read_state_alone(self):
        self.switch_modes()
        owner_port = self.owner_dates(self.port)
        self.messages.clear()

        # test_read_modes.py: a released app marks a site read with nothing but its feed id.
        marked = self.reader_post(self.tomas, "mark_feed_as_read", feed_id=[self.port.pk])

        self.assertEqual(marked["code"], 1)
        self.assertNotIn("team_undo_id", marked)
        self.assertEqual(self.owner_dates(self.port), owner_port)
        self.assertEqual(set(self.site_states(self.tomas, self.port).values()), {1})
        self.assertEqual(self.site_states(self.rosa, self.port)["Port opens"], 0)
        self.assertEqual({channel for channel, _ in self.messages}, {"tomas"})

        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=self.fees.story_hash)
        self.assertEqual(unread["code"], 1)
        self.assertEqual(self.site_states(self.tomas, self.port)["Port fees"], 0)
        self.assertIn(self.fees.story_hash, self.read_set(self.owner, self.port))

        # test_read_modes.py: one request marking a shared site's story and a read receipts site's splits by account.
        harbor_fair = self.story(self.harbor, "Harbor fair")
        self.mark_read(self.rosa, harbor_fair, self.opens)
        self.assertIn(harbor_fair.story_hash, self.read_set(self.owner, self.harbor))
        self.assertIn(self.opens.story_hash, self.read_set(self.rosa, self.port))
        self.assertNotIn(self.opens.story_hash, self.read_set(self.owner, self.port))

        # test_read_modes.py: a site the team has read through is still listed unread for a teammate who hasn't.
        self.reader_post(self.owner, "mark_feed_as_read", feed_id=[self.port.pk])
        self.feed_list(self.owner)
        self.feed_list(self.tomas)
        self.assertEqual(self.sub(self.owner, self.port).unread_count_neutral, 0)
        unread_river = self.river(self.tomas, self.port, self.harbor, read_filter="unread")["stories"]
        self.assertIn("Port fees", self.titles(unread_river))

        # test_read_modes.py: what the team names port is the team's, and a save of rosa's own subscription leaves hers.
        self.reader_post(self.marta, "rename_feed", feed_id=self.port.pk, feed_title="Team Port")
        self.reader_post(self.rosa, "mark_all_as_read", days=1)
        self.assertIsNone(UserSubscription.objects.get(user=self.rosa, feed=self.port).user_title)
        self.assertEqual(self.feed_list(self.rosa)["feeds"][str(self.port.pk)]["feed_title"], "Team Port")
        owner_port = self.owner_dates(self.port)

        everything = self.reader_post(self.marta, "mark_all_as_read")
        self.assertEqual(self.owner_dates(self.port), owner_port)
        self.assertEqual(set(self.site_states(self.marta, self.memo).values()), {1})
        self.assertEqual(self.site_states(self.rosa, self.port)["Port closes"], 1)
        # test_read_modes.py: the Undo it keeps is of the shared sites alone.
        undone_sites = {
            int(feed_id) for feed_id in TeamReadUndo.objects.get(pk=everything["team_undo_id"]).changes
        }
        self.assertIn(self.harbor.pk, undone_sites)
        self.assertFalse(undone_sites & {self.port.pk, self.schools.pk, self.memo.pk})

    def test_a_training_or_mute_change_counts_every_teammates_own_read_state_again_with_the_teams_training(
        self,
    ):
        self.switch_modes()
        self.feed_list(self.tomas)
        self.feed_list(self.rosa)
        self.assertFalse(self.sub(self.tomas, self.port).needs_unread_recalc)

        trained = self.client_for(self.marta).post(
            "/classifier/save", {"feed_id": self.port.pk, "like_title": "fees"}
        )

        self.assertEqual(trained.status_code, 200)
        for user in (self.tomas, self.rosa):
            with self.subTest(user=user.username):
                self.assertTrue(self.sub(user, self.port).needs_unread_recalc)
        self.assertFalse(self.sub(self.tomas, self.schools).needs_unread_recalc)
        listed = self.feed_list(self.tomas)["feeds"][str(self.port.pk)]
        self.assertEqual((listed["ps"], listed["nt"]), (0, 2))
        self.mark_read(self.tomas, self.opens)
        self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=self.fees.story_hash)
        listed = self.feed_list(self.tomas)["feeds"][str(self.port.pk)]
        self.assertEqual((listed["ps"], listed["nt"]), (1, 1))
        # test_read_modes.py: tomas's own training of port, made before it was a team site, scores nothing.
        MClassifierTitle.objects.create(
            user_id=self.tomas.pk, feed_id=self.port.pk, social_user_id=0, title="closes", score=-1
        )
        UserSubscription.objects.filter(user=self.tomas, feed=self.port).update(needs_unread_recalc=True)
        listed = self.feed_list(self.tomas)["feeds"][str(self.port.pk)]
        self.assertEqual((listed["ps"], listed["nt"], listed["ng"]), (1, 1, 0))

        # test_read_modes.py: the team's auto mark read reads a story older than it for every teammate.
        UserSubscription.objects.filter(user__in=[self.tomas, self.rosa]).update(needs_unread_recalc=False)
        saved = self.reader_post(
            self.rosa, "save_feed_auto_mark_read", feed_id=self.port.pk, auto_mark_read_days=1
        )
        self.assertEqual(saved["code"], 1, saved)
        self.assertTrue(self.sub(self.tomas, self.port).needs_unread_recalc)
        listed = self.feed_list(self.tomas)["feeds"][str(self.port.pk)]
        self.assertEqual((listed["ps"], listed["nt"]), (0, 0))
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 1, "Port closes": 1, "Port fees": 1}
        )
        self.reader_post(self.rosa, "save_feed_auto_mark_read", feed_id=self.port.pk, auto_mark_read_days="")
        # test_read_modes.py: and so does the team's auto mark read on the folder, kept on the owner's account.
        UserSubscription.objects.filter(user__in=[self.tomas, self.rosa]).update(needs_unread_recalc=False)
        saved = self.reader_post(
            self.rosa, "save_folder_auto_mark_read", folder_title="Receipts", auto_mark_read_days=1
        )
        self.assertEqual(saved["code"], 1, saved)
        self.assertTrue(self.sub(self.tomas, self.port).needs_unread_recalc)
        self.assertEqual(self.feed_list(self.tomas)["feeds"][str(self.port.pk)]["nt"], 0)
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 1, "Port closes": 1, "Port fees": 1}
        )
        self.reader_post(
            self.rosa, "save_folder_auto_mark_read", folder_title="Receipts", auto_mark_read_days=""
        )

        UserSubscription.objects.filter(user__in=[self.tomas, self.rosa]).update(needs_unread_recalc=False)
        muted = self.reader_post(self.rosa, "set_feed_mute", feed_id=self.port.pk, mute="true")
        self.assertEqual(muted["code"], 1, muted)
        self.assertTrue(self.sub(self.tomas, self.port).needs_unread_recalc)
        self.assertFalse(self.sub(self.owner, self.port).active)
        self.assertTrue(UserSubscription.objects.get(user=self.tomas, feed=self.port).active)
        flat = self.feed_list(self.tomas, flat=True)
        self.assertNotIn(str(self.port.pk), flat["feeds"])

        # test_read_modes.py: a timed mute of the team's runs out on the team's subscription whoever loads first.
        UserSubscription.objects.filter(user=self.owner, feed=self.port).update(
            mute_expires_at=datetime.datetime.now() - datetime.timedelta(hours=1)
        )
        self.assertIn(str(self.port.pk), self.feed_list(self.tomas, flat=True)["feeds"])
        self.assertTrue(self.sub(self.owner, self.port).active)

    def test_the_fetcher_counts_the_teams_subscription_and_leaves_a_teammates_own_read_state_for_their_feed_list(
        self,
    ):
        from utils.feed_fetcher import FeedFetcherWorker

        self.switch_modes()
        UserSubscription.objects.filter(feed=self.port).update(
            needs_unread_recalc=False, unread_count_neutral=9
        )
        counted = []
        self.patch(
            FeedFetcherWorker,
            "calculate_feed_scores_with_stories",
            side_effect=lambda subs, stories, stories_cutoff=None: counted.extend(subs),
        )

        FeedFetcherWorker({"compute_scores": True, "verbose": 0}).count_unreads_for_subscribers(self.port)

        self.assertEqual([sub.user_id for sub in counted], [self.owner.pk])
        # test_read_modes.py: everyone's is flagged, and a teammate's own is counted by their next feed list.
        for user in (self.owner, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertTrue(self.sub(user, self.port).needs_unread_recalc)
        self.assertEqual(self.feed_list(self.tomas)["feeds"][str(self.port.pk)]["nt"], 2)

    def test_the_feed_lists_name_every_team_site_a_person_gets_with_its_mode_a_personal_one_among_them(self):
        self.switch_modes()
        everyone_sees = {
            self.city: SHARED,
            self.harbor: SHARED,
            self.port: RECEIPTS,
            self.schools: PERSONAL,
            # test_read_modes.py: dock is in City Hall, shared, as well as in Personal.
            self.dock: SHARED,
        }

        for listed in self.both_feed_lists(self.rosa):
            with self.subTest(flat="flat_folders" in listed):
                self.assertEqual(
                    listed["team_site_modes"], {str(site.pk): mode for site, mode in everyone_sees.items()}
                )
                self.assertNotIn(str(self.schools.pk), listed["team_sites"])
        self.assertNotIn("team_site_modes", self.feed_list(self.reader("casey")))


class Test_TeamFolderReadMode(ReadModesMixin, TestCase):
    def test_every_active_teammate_sets_read_mode_on_any_team_folder_and_outsiders_or_lapsed_teams_cannot(
        self,
    ):
        answer = self.set_mode(self.rosa, self.receipts, RECEIPTS)

        listed = {folder["id"]: folder["read_mode"] for folder in answer["folders"]}
        self.assertEqual(listed[self.receipts.pk], RECEIPTS)
        entry = TeamActivity.objects.get(team=self.team, action="folder_read_mode_changed")
        self.assertEqual(
            (entry.actor_id, entry.details["read_mode"], entry.details["old_read_mode"]),
            (self.rosa.pk, RECEIPTS, SHARED),
        )
        self.assertEqual({site for _, site in self.own_reads()}, {"port"})

        refused = self.team_post(
            self.marta, "folders/read_mode", folder_id=self.personal.pk, read_mode="everyone"
        )
        self.assertEqual(refused["reason"], "invalid_read_mode")
        # apps/team/test_read_modes.py: flat-team principle — every active teammate can change any team folder's
        # read mode, including folders outside their feed-list audience and even if legacy members_edit_folders is
        # False.
        self.stop_member_folder_edits()
        board_answer = self.team_post(
            self.tomas, "folders/read_mode", folder_id=self.board.pk, read_mode=PERSONAL
        )
        self.assertEqual(board_answer["code"], 1)
        self.assertEqual(TeamFolder.objects.get(pk=self.board.pk).read_mode, PERSONAL)

        outsider = self.reader("outsider")
        self.leave(self.tomas)
        for user in (outsider, self.tomas):
            with self.subTest(user=user.username):
                blocked = self.team_post(
                    user, "folders/read_mode", folder_id=self.personal.pk, read_mode=PERSONAL
                )
                self.assertEqual(blocked["reason"], "not_found")

        self.lapse(self.owner)
        lapsed = self.team_post(
            self.rosa, "folders/read_mode", folder_id=self.personal.pk, read_mode=PERSONAL
        )
        self.assertEqual(lapsed["reason"], "team_inactive")
        self.assertEqual(TeamFolder.objects.get(pk=self.personal.pk).read_mode, SHARED)


class Test_TeamReadModesEnding(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: each way a teammate's own read state loses its reason ends it, and a subscription
    the person files in their own folders stays theirs."""

    def setUp(self):
        super().setUp()
        self.own_folders(self.tomas, [{"Reading": [self.weather.pk]}])
        # test_read_modes.py: the team's shared site limit and tomas's count of his sites, before anyone kept a read
        # state of their own.
        self.room = TeamSites(self.team.pk).room_for([]).room
        self.site_count = site_accounts(User.objects.get(pk=self.tomas.pk)).site_count()
        self.switch_modes()

    def own_subscriptions(self, user):
        return set(UserSubscription.objects.filter(user=user).values_list("feed__feed_title", flat=True))

    def test_a_site_taken_out_or_a_folder_deleted_or_shared_with_fewer_ends_the_read_states_it_gave(self):
        # test_read_modes.py: in the change itself, so no site that left someone's team sites is ever listed as theirs.
        self.patch(SettleTeamReadRows, "delay")
        self.assertEqual(
            self.team_post(
                self.owner, "folders/remove_site", folder_id=self.personal.pk, feed_id=self.schools.pk
            )["code"],
            1,
        )
        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "schools"})
        self.assertNotIn("schools", self.own_subscriptions(self.tomas))

        self.assertEqual(
            self.team_post(
                self.owner,
                "folders/audience",
                folder_id=self.receipts.pk,
                audience="chosen",
                user_ids=[self.marta.pk],
            )["code"],
            1,
        )
        self.assertEqual({pair for pair in self.own_reads() if pair[1] == "port"}, {("marta", "port")})
        self.assertNotIn("port", self.own_subscriptions(self.tomas))
        # test_read_modes.py: rosa files port in Mine, so her subscription stays hers, read as her own site again.
        self.assertIn("port", self.own_subscriptions(self.rosa))
        self.assertIn(str(self.port.pk), self.feed_list(self.rosa)["feeds"])
        self.assertNotIn(str(self.port.pk), self.feed_list(self.rosa)["team_sites"])

        self.assertEqual(self.team_post(self.marta, "folders/delete", folder_id=self.board.pk)["code"], 1)
        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "memo"})
        self.assertNotIn("memo", self.own_subscriptions(self.marta))

    def test_a_site_moved_into_a_shared_folder_is_read_with_the_team_again(self):
        self.mark_read(self.tomas, self.board_vote)
        moved = self.team_post(
            self.rosa,
            "folders/move_site",
            feed_id=self.schools.pk,
            from_folder_id=self.personal.pk,
            to_folder_id=self.city_hall.pk,
        )
        self.assertEqual(moved["code"], 1, moved)
        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "schools"})
        self.assertNotIn("schools", self.own_subscriptions(self.tomas))
        self.mark_read(self.tomas, self.lunch)
        self.assertIn(self.lunch.story_hash, self.read_set(self.owner, self.schools))
        # test_read_modes.py: what tomas read in the personal folder is read for the team.
        self.assertEqual(self.site_states(self.rosa, self.schools), {"School board": 1, "School lunch": 1})

    def test_a_seat_that_ends_or_a_team_that_lapses_ends_them_and_a_revival_starts_them_again(self):
        self.leave(self.tomas)
        self.assertFalse({pair for pair in self.own_reads() if pair[0] == "tomas"})
        self.assertEqual(self.own_subscriptions(self.tomas), {"weather"})

        deactivate_team(self.team)
        self.assertEqual(self.own_reads(), set())
        self.assertEqual(self.own_subscriptions(self.marta), set())
        self.assertEqual(self.own_subscriptions(self.rosa), {"port"})
        self.assertIn(str(self.port.pk), self.feed_list(self.rosa)["feeds"])

        self.committed(activate_team, Team.objects.get(pk=self.team.pk))
        self.assertEqual(
            self.own_reads(),
            {(user, site) for user in ("marta", "rosa") for site in ("port", "schools")}
            | {("marta", "memo")},
        )

    def test_an_own_read_state_of_someone_who_now_holds_the_teams_sites_ends_and_leaves_the_teams_subscription(
        self,
    ):
        # test_read_modes.py: as a teammate who took the team over keeps the record of one they had
        # (apps/team/state_move.py), whose subscription the move made the team's.
        TeamReadRow.objects.create(team=self.team, user=self.owner, feed=self.port)

        settle_read_rows(self.team.pk)

        self.assertNotIn(("owner", "port"), self.own_reads())
        self.assertTrue(UserSubscription.objects.filter(user=self.owner, feed=self.port).exists())

    def test_nothing_of_them_shows_where_a_person_lists_files_exports_counts_or_deletes_their_own_sites(self):
        UserSubscriptionFolders.objects.get(user=self.tomas).add_missing_feeds()
        UserSubscription.collect_orphan_feeds(self.tomas)
        self.assertEqual(UserSubscriptionFolders.objects.get(user=self.tomas).flat(), [self.weather.pk])
        self.assertNotIn("port", OPMLExporter(self.tomas).process().decode())

        self.assertEqual(self.room, TeamSites(self.team.pk).room_for([]).room)
        self.assertEqual(site_accounts(User.objects.get(pk=self.tomas.pk)).site_count(), self.site_count)

        chosen = self.reader_post(self.tomas, "save_feed_chooser", approved_feeds=[self.weather.pk])
        self.assertEqual(chosen["muted"], 0, chosen)
        self.assertTrue(UserSubscription.objects.get(user=self.tomas, feed=self.port).active)

        deleted = self.client_for(self.tomas).post("/profile/delete_all_sites")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.own_subscriptions(self.tomas), {"port", "schools"})
        self.assertEqual(
            {pair for pair in self.own_reads() if pair[0] == "tomas"},
            {("tomas", "port"), ("tomas", "schools")},
        )


class Test_TeamReadModesSwitching(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: a switch from shared starts everyone's own read state in a task, a page at a time,
    and someone who reads or marks before theirs has started is served the team's and loses nothing."""

    def test_someone_who_opens_the_folder_before_their_own_read_state_starts_reads_the_teams_and_their_mark_starts_it(
        self,
    ):
        self.patch(SettleTeamReadRows, "delay")
        self.set_mode(self.owner, self.receipts, RECEIPTS)
        self.assertEqual(self.own_reads(), set())

        expected = {"Port opens": 0, "Port closes": 0, "Port fees": 1}
        self.assertEqual(self.site_states(self.tomas, self.port), expected)
        river = self.river(self.tomas, self.port, read_filter="all")["stories"]
        self.assertEqual(self.read_states(river), expected)

        self.mark_read(self.tomas, self.opens)
        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=self.fees.story_hash)
        self.assertEqual(unread["code"], 1)

        self.assertEqual(self.own_reads(), {("tomas", "port")})
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 1, "Port closes": 0, "Port fees": 0}
        )
        self.assertNotIn(self.opens.story_hash, self.read_set(self.owner, self.port))
        self.assertIn(self.fees.story_hash, self.read_set(self.owner, self.port))
        self.assertEqual(self.site_states(self.rosa, self.port), expected)

        settle_read_rows(self.team.pk)

        self.assertEqual(self.own_reads(), {(user, "port") for user in ("marta", "rosa", "tomas")})
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 1, "Port closes": 0, "Port fees": 0}
        )

    def test_a_switch_stopped_part_way_and_run_again_starts_each_read_state_once_and_keeps_what_was_read_between(
        self,
    ):
        self.patch(read_rows, "SETTLE_PAGE_SIZE", new=2)
        start_read_rows = read_rows.start_read_rows
        worker = {"stopping": True, "pages": 0}

        def pages_until_stopped(*args):
            worker["pages"] += 1
            if worker["stopping"] and worker["pages"] > 1:
                raise RuntimeError("the worker stopped")
            return start_read_rows(*args)

        self.patch(read_rows, "start_read_rows", side_effect=pages_until_stopped)
        # test_read_modes.py: the task's retries stop at the same page.
        with self.assertRaises(RuntimeError):
            self.set_mode(self.owner, self.receipts, RECEIPTS)
        self.assertEqual(self.own_reads(), {("marta", "port"), ("rosa", "port")})

        self.mark_read(self.marta, self.opens)
        self.reader_post(self.marta, "mark_story_hash_as_unread", story_hash=self.fees.story_hash)
        worker["stopping"] = False
        TeamReadRowSettling.objects.filter(team=self.team).update(
            progress_date=datetime.datetime.now()
            - read_rows.READ_ROWS_LEFT_AFTER
            - datetime.timedelta(minutes=1)
        )
        finish_left_read_rows()

        self.assertEqual(self.own_reads(), {(user, "port") for user in ("marta", "rosa", "tomas")})
        self.assertEqual(TeamReadRow.objects.filter(team=self.team).count(), 3)
        self.assertEqual(
            self.site_states(self.marta, self.port), {"Port opens": 1, "Port closes": 0, "Port fees": 0}
        )
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 0, "Port closes": 0, "Port fees": 1}
        )
        self.assertFalse(TeamReadRowSettling.objects.filter(team=self.team).exists())


class Test_TeamReadModesCost(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: what a teammate pays for reading a site on a read state of their own. A teammate on
    a team whose folders are all shared pays what they paid before (apps/team/test_reading.py Test_ReadingCost, and
    apps/team/test_accounts.py for the feed lists)."""

    def costs(self, user):
        """(feed list, river of port and harbor, a mark of one story) in SQL queries for the person."""
        # test_read_modes.py: a feed list makes the person's blurblog the first time, which no later one does.
        self.feed_list(user)
        UserSubscription.objects.update(needs_unread_recalc=False, unread_count_neutral=1)
        measured = []
        for request in (
            lambda: self.feed_list(user),
            lambda: self.river(user, self.port, self.harbor, read_filter="unread"),
            lambda: self.mark_read(user, self.closes),
        ):
            with CaptureQueriesContext(connection) as queries:
                request()
            measured.append(len(queries))
        self.reader_post(user, "mark_story_hash_as_unread", story_hash=self.closes.story_hash)
        return measured

    def test_a_teammate_pays_one_query_a_listing_for_reading_sites_on_their_own_read_state(self):
        # test_read_modes.py: tomas's first read of the month, which records once that he read in it
        # (apps/team/accounts.py note_reading), is behind him before either measure, each in the same month.
        self.pin_clock(self.mid_month())
        own = self.site("tomas-own")
        self.follow(self.tomas, own)
        self.mark_read(self.tomas, self.story(own, "Own notes"))
        shared = self.costs(User.objects.get(pk=self.tomas.pk))
        self.set_mode(self.owner, self.receipts, RECEIPTS)

        receipts = self.costs(User.objects.get(pk=self.tomas.pk))

        # test_read_modes.py: the feed list lists subscriptions once and the river twice, each listing one query for
        # the person's own read states, and a mark one query to see whether theirs has started.
        self.assertEqual([after - before for before, after in zip(shared, receipts)], [1, 2, 1])


class Test_TeamReadModesReturningToShared(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: a folder returning to shared makes a story read for the team that anyone who gets
    it read on their own, with the latest of their read dates (decided on 2026-11-30, apps/team/read_rows.py
    shared_state_on_return), and then their own read states end."""

    def setUp(self):
        super().setUp()
        self.news = self.story(self.port, "Port news", days_ago=0.5)
        UserSubscription.objects.update(needs_unread_recalc=True)
        self.switch_modes()

    def readers(self, user, feed):
        stories = self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"]
        return {
            story["story_title"]: [reader for reader, _ in story.get("team_reads", [])] for story in stories
        }

    def test_a_story_anyone_who_gets_the_folder_read_is_read_for_the_team_with_the_latest_read_date(self):
        # test_read_modes.py: marta reads port to a day and a half ago, rosa reads Port opens, and tomas, who will no
        # longer get the folder by then, reads Port news.
        cutoff = int((datetime.datetime.now() - datetime.timedelta(days=1.5)).timestamp())
        self.reader_post(self.marta, "mark_feed_as_read", feed_id=[self.port.pk], cutoff_timestamp=cutoff)
        self.mark_read(self.rosa, self.opens)
        self.mark_read(self.tomas, self.news)
        marta_date = self.sub(self.marta, self.port).mark_read_date
        self.assertEqual(
            self.team_post(
                self.owner,
                "folders/audience",
                folder_id=self.receipts.pk,
                audience="chosen",
                user_ids=[self.marta.pk, self.rosa.pk],
            )["code"],
            1,
        )

        self.set_mode(self.owner, self.receipts, SHARED)

        self.assertEqual(self.sub(self.owner, self.port).mark_read_date, marta_date)
        expected = {"Port news": 0, "Port opens": 1, "Port closes": 1, "Port fees": 1}
        for user in (self.owner, self.marta, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(self.site_states(user, self.port), expected)
        self.assertEqual(self.feed_list(self.rosa)["feeds"][str(self.port.pk)]["nt"], 1)
        # test_read_modes.py: who read a story is what read receipts recorded of it: rosa read Port opens, and the
        # stories read before the folder showed receipts name nobody.
        self.assertEqual(self.readers(self.marta, self.port)["Port opens"], [self.rosa.pk])
        self.assertEqual(self.readers(self.marta, self.port)["Port fees"], [])
        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "port"})
        self.assertFalse(UserSubscription.objects.filter(user=self.marta, feed=self.port).exists())
        self.assertTrue(UserSubscription.objects.filter(user=self.rosa, feed=self.port).exists())

    def test_a_personal_folder_returning_to_shared_names_nobody_for_what_was_read_in_it(self):
        self.mark_read(self.rosa, self.board_vote)

        self.set_mode(self.owner, self.personal, SHARED)

        self.assertEqual(self.site_states(self.tomas, self.schools), {"School board": 1, "School lunch": 0})
        self.assertEqual(self.readers(self.tomas, self.schools), {"School board": [], "School lunch": []})
        self.assertFalse(self.r.exists("TR:%s:%s" % (self.team.pk, self.board_vote.story_hash)))
        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "schools"})

    def test_a_read_reaching_someones_own_read_state_during_the_return_is_the_teams_and_an_unread_since_stays(
        self,
    ):
        self.patch(SettleTeamReadRows, "apply_async")
        self.mark_read(self.rosa, self.opens)

        self.set_mode(self.owner, self.receipts, SHARED)

        # test_read_modes.py: joined, and waiting for the catch up. The site is shared for everyone already.
        self.assertEqual(self.site_states(self.tomas, self.port)["Port opens"], 1)
        self.assertEqual(
            {pair for pair in self.own_reads() if pair[1] == "port"},
            {(user, "port") for user in ("marta", "rosa", "tomas")},
        )
        self.reader_post(self.owner, "mark_story_hash_as_unread", story_hash=self.opens.story_hash)
        # test_read_modes.py: requests that were running when the folder became shared mark rosa's own: one story,
        # and the whole site up to a day and a quarter ago, which reads Port tides by its date.
        RUserStory.mark_read(self.rosa.pk, self.port.pk, self.news.story_hash, read_user_id=self.rosa.pk)
        self.story(self.port, "Port tides", days_ago=1.3)
        self.sub(self.rosa, self.port).mark_feed_read(
            cutoff_date=datetime.datetime.now() - datetime.timedelta(days=1.25), force=True
        )
        rosa_date = self.sub(self.rosa, self.port).mark_read_date
        rosa_row = TeamReadRow.objects.get(user=self.rosa, feed=self.port).pk

        settle_read_rows(self.team.pk, catching_up=True)

        # test_read_modes.py: Port closes is read too, which rosa read on her own copy before it was a team site.
        self.assertEqual(
            self.site_states(self.tomas, self.port),
            {"Port news": 1, "Port opens": 0, "Port closes": 1, "Port fees": 1, "Port tides": 1},
        )
        self.assertEqual(self.sub(self.owner, self.port).mark_read_date, rosa_date)
        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "port"})
        self.assertFalse(self.r.exists(read_rows.returned_key(self.team.pk, rosa_row)))

    def test_a_return_stopped_after_any_page_and_run_again_ends_as_one_that_never_stopped(self):
        self.patch(read_rows, "RETURN_PAGE_SIZE", new=1)
        self.patch(SettleTeamReadRows, "delay")
        self.patch(SettleTeamReadRows, "apply_async")
        self.mark_read(self.rosa, self.opens)
        self.mark_read(self.tomas, self.board_vote)
        self.set_mode(self.owner, self.receipts, SHARED)
        self.set_mode(self.owner, self.personal, SHARED)
        return_page = read_rows._return_page
        worker = {"pages": 0}

        def stopping_at_the_second_page(*args):
            worker["pages"] += 1
            if worker["pages"] == 2:
                raise RuntimeError("the worker stopped")
            return return_page(*args)

        with self.patch_stopping(stopping_at_the_second_page):
            with self.assertRaises(RuntimeError):
                settle_read_rows(self.team.pk)
        self.assertEqual({site for _, site in self.own_reads()}, {"port", "schools", "memo"})
        settle_read_rows(self.team.pk, catching_up=True)
        settle_read_rows(self.team.pk, catching_up=True)

        self.assertEqual(self.own_reads(), {("marta", "memo")})
        self.assertEqual(self.site_states(self.owner, self.port)["Port opens"], 1)
        self.assertEqual(self.site_states(self.owner, self.schools)["School board"], 1)
        self.assertFalse(TeamReadRowSettling.objects.filter(team=self.team).exists())

    def patch_stopping(self, side_effect):
        return patch.object(read_rows, "_return_page", side_effect=side_effect)

    def test_the_teams_read_date_only_moves_forward_past_a_mark_of_the_site_made_while_the_return_joins(self):
        cutoff = int((datetime.datetime.now() - datetime.timedelta(days=1.5)).timestamp())
        self.reader_post(self.marta, "mark_feed_as_read", feed_id=[self.port.pk], cutoff_timestamp=cutoff)
        read_dates = read_rows._read_dates

        def with_rosa_marking_the_site_read(returning):
            dates = read_dates(returning)
            # test_read_modes.py: the site is shared for rosa now, so her mark of all of it is the team's.
            self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.port.pk])
            return dates

        with patch.object(read_rows, "_read_dates", side_effect=with_rosa_marking_the_site_read):
            self.set_mode(self.owner, self.receipts, SHARED)

        self.assertEqual(
            self.site_states(self.tomas, self.port),
            {"Port news": 1, "Port opens": 1, "Port closes": 1, "Port fees": 1},
        )

    def test_a_catch_up_ends_only_the_read_states_whose_join_has_had_the_whole_interval(self):
        self.patch(read_rows, "RETURN_CATCH_UP", new=datetime.timedelta(minutes=2))
        queued = self.patch(SettleTeamReadRows, "apply_async")
        clock = self.patch(read_rows, "time")
        clock.time.return_value = 1000
        self.set_mode(self.owner, self.receipts, SHARED)
        # test_read_modes.py: Personal returns to shared just before port's catch up is due.
        clock.time.return_value = 1110
        self.set_mode(self.owner, self.personal, SHARED)

        clock.time.return_value = 1125
        settle_read_rows(self.team.pk, catching_up=True)

        self.assertEqual({site for _, site in self.own_reads()}, {"schools", "memo"})
        # test_read_modes.py: a request that was running when Personal became shared marks tomas's own.
        RUserStory.mark_read(
            self.tomas.pk, self.schools.pk, self.lunch.story_hash, read_user_id=self.tomas.pk
        )
        clock.time.return_value = 1235
        settle_read_rows(self.team.pk, catching_up=True)

        self.assertEqual(self.own_reads(), {("marta", "memo")})
        self.assertEqual(self.site_states(self.owner, self.schools)["School lunch"], 1)
        # test_read_modes.py: each run asks for the next when the earliest join left waiting has had the interval.
        self.assertEqual([call.kwargs["countdown"] for call in queued.call_args_list], [120, 10, 105])

    def port_reads(self):
        return {pair for pair in self.own_reads() if pair[1] == "port"}

    def test_a_join_staged_while_the_site_was_shared_for_its_people_is_never_published_once_it_is_not(self):
        # test_read_modes.py: rosa reads Port opens and marta the whole site to a day and a half ago, on their own.
        self.mark_read(self.rosa, self.opens)
        cutoff = int((datetime.datetime.now() - datetime.timedelta(days=1.5)).timestamp())
        self.reader_post(self.marta, "mark_feed_as_read", feed_id=[self.port.pk], cutoff_timestamp=cutoff)
        team_date = self.sub(self.owner, self.port).mark_read_date
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        stage_returns = read_rows._stage_returns

        def read_receipts_again_once_staged(*args):
            stage_returns(*args)
            # test_read_modes.py: Receipts is read receipts again after the task staged the joins of port and before
            # their publish.
            if TeamFolder.objects.get(pk=self.receipts.pk).read_mode == SHARED:
                self.assertIsNone(set_folder_read_mode(owner_seat, self.receipts.pk, RECEIPTS))

        with patch.object(read_rows, "_stage_returns", side_effect=read_receipts_again_once_staged):
            self.set_mode(self.owner, self.receipts, SHARED)

        self.assertEqual(self.site_states(self.owner, self.port)["Port opens"], 0)
        self.assertNotIn(self.opens.story_hash, self.read_set(self.owner, self.port))
        self.assertEqual(self.sub(self.owner, self.port).mark_read_date, team_date)
        self.assertEqual(self.port_reads(), {(user, "port") for user in ("marta", "rosa", "tomas")})
        self.assertEqual(self.site_states(self.rosa, self.port)["Port opens"], 1)

    def test_a_read_state_recorded_again_during_a_return_has_its_own_join_and_its_own_interval(self):
        self.patch(read_rows, "RETURN_CATCH_UP", new=datetime.timedelta(minutes=2))
        self.patch(SettleTeamReadRows, "apply_async")
        clock = self.patch(read_rows, "time")
        clock.time.return_value = 1000
        self.set_mode(self.owner, self.receipts, SHARED)
        # test_read_modes.py: while the joins of port wait for their catch up, tomas's own read state of it ends with
        # his place in Receipts, and once Receipts is read receipts again and his again, a new one starts.
        chosen = self.team_post(
            self.owner,
            "folders/audience",
            folder_id=self.receipts.pk,
            audience=TeamFolder.AUDIENCE_CHOSEN,
            user_ids=[self.marta.pk, self.rosa.pk],
        )
        self.assertEqual(chosen["code"], 1, chosen)
        self.set_mode(self.owner, self.receipts, RECEIPTS)
        everyone = self.team_post(
            self.owner, "folders/audience", folder_id=self.receipts.pk, audience=TeamFolder.AUDIENCE_EVERYONE
        )
        self.assertEqual(everyone["code"], 1, everyone)
        self.assertIn(("tomas", "port"), self.own_reads())
        self.mark_read(self.tomas, self.news)

        clock.time.return_value = 1100
        self.set_mode(self.owner, self.receipts, SHARED)

        # test_read_modes.py: the new read state joined the team's with a join of its own.
        self.assertEqual(self.site_states(self.owner, self.port)["Port news"], 1)
        clock.time.return_value = 1150
        settle_read_rows(self.team.pk, catching_up=True)
        self.assertEqual(self.port_reads(), {(user, "port") for user in ("marta", "rosa", "tomas")})
        # test_read_modes.py: each waits the interval from its own join, which the first return's never shortens.
        clock.time.return_value = 1220
        settle_read_rows(self.team.pk, catching_up=True)
        self.assertEqual(self.port_reads(), set())

    def test_a_first_join_that_takes_longer_than_the_interval_waits_the_interval_from_when_it_was_whole(self):
        self.patch(read_rows, "RETURN_CATCH_UP", new=datetime.timedelta(minutes=2))
        queued = self.patch(SettleTeamReadRows, "apply_async")
        clock = self.patch(read_rows, "time")
        clock.time.return_value = 1000
        run_steps = read_rows._run_steps

        def taking_two_and_a_half_minutes(*args):
            # test_read_modes.py: each pass of steps over a large page takes two and a half minutes.
            clock.time.return_value += 150
            return run_steps(*args)

        with patch.object(read_rows, "_run_steps", side_effect=taking_two_and_a_half_minutes):
            self.set_mode(self.owner, self.receipts, SHARED)

        # test_read_modes.py: the joins were staged by 1150 and whole at 1300, so their catch up waits until 1420.
        clock.time.return_value = 1400
        settle_read_rows(self.team.pk, catching_up=True)
        self.assertEqual(self.port_reads(), {(user, "port") for user in ("marta", "rosa", "tomas")})
        clock.time.return_value = 1420
        settle_read_rows(self.team.pk, catching_up=True)
        self.assertEqual(self.port_reads(), set())
        self.assertEqual([call.kwargs["countdown"] for call in queued.call_args_list], [120, 20])


class Test_TeamReadModesStartedByAMark(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: a mark that starts the person's own read state (apps/team/accounts.py
    ensure_read_rows) when the task hasn't started it yet."""

    def test_a_mark_made_after_a_change_took_the_folder_away_starts_nothing_and_marks_nothing_of_the_teams(
        self,
    ):
        self.patch(SettleTeamReadRows, "delay")
        self.set_mode(self.owner, self.receipts, RECEIPTS)
        self.assertEqual(self.own_reads(), set())
        ensure_read_rows = TeamAccounts.ensure_read_rows
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)

        def after_the_folder_is_taken_away(accounts, items):
            # test_read_modes.py: the change commits after tomas's request read his seat and before his mark.
            self.assertIsNone(
                set_folder_audience(
                    owner_seat, self.receipts.pk, TeamFolder.AUDIENCE_CHOSEN, [self.marta.pk, self.rosa.pk]
                )
            )
            return ensure_read_rows(accounts, items)

        with patch.object(
            TeamAccounts, "ensure_read_rows", autospec=True, side_effect=after_the_folder_is_taken_away
        ):
            marked = self.reader_post(
                self.tomas, "mark_story_hashes_as_read", story_hash=[self.opens.story_hash]
            )

        self.assertEqual(marked["code"], 1)
        self.assertFalse(TeamReadRow.objects.filter(user=self.tomas).exists())
        self.assertFalse(UserSubscription.objects.filter(user=self.tomas, feed=self.port).exists())
        self.assertNotIn(self.opens.story_hash, self.read_set(self.owner, self.port))
        self.assertIsNone(self.r.hget(reads.receipts_key(self.team.pk, self.opens.story_hash), self.tomas.pk))


class Test_TeamReadModesStartingInSteps(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: starting own read states a few stories at a time (apps/team/read_rows.py
    STAGE_STEP), with the team's read state of port holding a thousand stories more than the story index does.
    """

    def setUp(self):
        super().setUp()
        self.patch(read_rows, "COPY_STEP", new=50)
        self.team_reads = {"%s:%06x" % (self.port.pk, number) for number in range(1000)} | {
            self.fees.story_hash
        }
        for key in ("RS:%s:%s" % (self.owner.pk, self.port.pk), "RS:%s" % self.owner.pk):
            self.r.sadd(key, *self.team_reads)

    def test_a_page_of_sites_the_holding_account_has_no_subscription_to_starts_nothing_and_is_done_with(self):
        UserSubscription.objects.filter(user=self.owner, feed=self.port).delete()

        self.set_mode(self.owner, self.receipts, RECEIPTS)

        self.assertEqual(self.own_reads(), set())
        self.assertFalse(TeamReadRowSettling.objects.filter(team=self.team).exists())

    def test_a_copy_stopped_part_way_is_recorded_only_once_whole_and_a_mark_meanwhile_finishes_it(self):
        run_steps = read_rows._run_steps
        steps = {"taken": 0}

        def stopping_after_one_step_each(r, pairs, run_step, step_done):
            def counted(pair, answer):
                steps["taken"] += 1
                if steps["taken"] > len(pairs):
                    raise RuntimeError("the worker stopped")
                return step_done(pair, answer)

            return run_steps(r, pairs, run_step, counted)

        # test_read_modes.py: the task and each of its retries stop after a step or two of each copy.
        with patch.object(read_rows, "_run_steps", side_effect=stopping_after_one_step_each):
            with self.assertRaises(RuntimeError):
                self.set_mode(self.owner, self.receipts, RECEIPTS)

        # test_read_modes.py: a few steps staged part of the team's read stories for each where nothing reads them, and
        # nothing is recorded or reaches anyone's read set.
        self.assertEqual(self.own_reads(), set())
        self.assertEqual(self.read_set(self.marta, self.port), set())
        staged = self.r.scard(read_rows.copy_reads_key(self.team.pk, self.marta.pk, self.port.pk))
        self.assertTrue(0 < staged < len(self.team_reads))

        self.mark_read(self.tomas, self.opens)

        self.assertEqual(self.own_reads(), {("tomas", "port")})
        self.assertEqual(self.read_set(self.tomas, self.port), self.team_reads | {self.opens.story_hash})
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 1, "Port closes": 0, "Port fees": 1}
        )
        TeamReadRowSettling.objects.filter(team=self.team).update(
            progress_date=datetime.datetime.now()
            - read_rows.READ_ROWS_LEFT_AFTER
            - datetime.timedelta(minutes=1)
        )
        finish_left_read_rows()
        self.assertEqual(self.own_reads(), {(user, "port") for user in ("marta", "rosa", "tomas")})
        self.assertEqual(self.read_set(self.marta, self.port), self.team_reads)

        # test_read_modes.py: and a return to shared joins everyone's back into the team's a few at a time too.
        self.set_mode(self.owner, self.receipts, SHARED)
        self.assertEqual(self.own_reads(), set())
        self.assertEqual(
            self.read_set(self.owner, self.port),
            self.team_reads | {self.opens.story_hash, self.closes.story_hash},
        )

    def test_a_copy_refused_at_its_publish_leaves_nothing_of_the_teams_with_someone_who_then_follows_the_site(
        self,
    ):
        stage_copies = read_rows._stage_copies
        tomas_seat = TeamMember.objects.get(team=self.team, user=self.tomas)

        def tomas_leaves_once_his_copy_is_staged(team_id, holder_id, pairs):
            stage_copies(team_id, holder_id, pairs)
            # test_read_modes.py: tomas's seat ends after the task staged his copy of port and before its publish.
            if TeamMember.objects.filter(pk=tomas_seat.pk, status=TeamMember.STATUS_ACTIVE).exists():
                self.assertIsNone(tomas_seat.leave())

        with patch.object(read_rows, "_stage_copies", side_effect=tomas_leaves_once_his_copy_is_staged):
            self.set_mode(self.owner, self.receipts, RECEIPTS)

        self.assertEqual(self.own_reads(), {("marta", "port"), ("rosa", "port")})
        # test_read_modes.py: tomas follows port on his own, and the task runs again, clearing whatever waits.
        self.own_folders(self.tomas, [{"Later": [self.port.pk]}])
        UserSubscription.objects.filter(user=self.tomas, feed=self.port).update(needs_unread_recalc=True)
        settle_read_rows(self.team.pk)

        self.assertEqual(self.read_set(self.tomas, self.port), set())
        self.assertFalse(self.team_reads & self.read_set(self.tomas))
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 0, "Port closes": 0, "Port fees": 0}
        )
        self.assertFalse(self.r.exists(read_rows.copy_reads_key(self.team.pk, self.tomas.pk, self.port.pk)))


class Test_TeamReadModesEnded(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: what an own read state that ended leaves in a person's Redis."""

    def test_an_ended_read_state_leaves_none_of_the_teams_reads_and_read_stories_lists_only_the_persons_own(
        self,
    ):
        self.switch_modes()
        self.mark_read(self.tomas, self.opens)
        self.mark_read(self.rosa, self.opens)
        # test_read_modes.py: Read stories lists what each read, never the team's reads their read state started with,
        # though the read status of a story reads those.
        for user in (self.tomas, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(
                    self.titles(self.reader_get(user, "read_stories")["stories"]), ["Port opens"]
                )
        self.assertIn(self.fees.story_hash, self.read_set(self.tomas))

        self.team_post(
            self.owner,
            "folders/audience",
            folder_id=self.receipts.pk,
            audience=TeamFolder.AUDIENCE_CHOSEN,
            user_ids=[self.marta.pk],
        )

        self.assertEqual({pair for pair in self.own_reads() if pair[1] == "port"}, {("marta", "port")})
        self.assertEqual(self.read_set(self.tomas, self.port), set())
        self.assertFalse({self.fees.story_hash, self.opens.story_hash} & self.read_set(self.tomas))
        self.assertEqual(self.titles(self.reader_get(self.tomas, "read_stories")["stories"]), ["Port opens"])
        # test_read_modes.py: a copy of port tomas follows on his own later starts with nothing read.
        self.own_folders(self.tomas, [{"Later": [self.port.pk]}])
        UserSubscription.objects.filter(user=self.tomas, feed=self.port).update(needs_unread_recalc=True)
        self.assertEqual(
            self.site_states(self.tomas, self.port), {"Port opens": 0, "Port closes": 0, "Port fees": 0}
        )
        # test_read_modes.py: rosa's own folders place port, so it stays hers with everything it holds.
        self.assertEqual(
            self.site_states(self.rosa, self.port), {"Port opens": 1, "Port closes": 1, "Port fees": 1}
        )

    def freed_while(self, change):
        """{"UNLINK": keys, "DEL": keys} the story Redis was told to remove while change ran, by any client or script,
        as its MONITOR showed them."""
        marker = "test_read_modes-%s" % uuid.uuid4().hex
        commands = []
        with redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).monitor() as monitor:

            def listen():
                for seen in monitor.listen():
                    if marker in seen["command"]:
                        return
                    commands.append(seen["command"].split())

            listener = threading.Thread(target=listen)
            listener.start()
            change()
            self.r.echo(marker)
            listener.join(timeout=60)
        freed = {"UNLINK": set(), "DEL": set()}
        for words in commands:
            if words and words[0].upper() in freed:
                freed[words[0].upper()].update(words[1:])
        return freed

    def test_clearing_an_ended_read_state_and_forgetting_a_return_unlink_what_they_free(self):
        self.switch_modes()
        self.mark_read(self.tomas, self.opens)
        tomas_port = "RS:%s:%s" % (self.tomas.pk, self.port.pk)

        freed = self.freed_while(
            lambda: self.team_post(
                self.owner,
                "folders/audience",
                folder_id=self.receipts.pk,
                audience=TeamFolder.AUDIENCE_CHOSEN,
                user_ids=[self.marta.pk],
            )
        )

        self.assertEqual(self.read_set(self.tomas, self.port), set())
        self.assertIn(tomas_port, freed["UNLINK"])
        self.assertNotIn(tomas_port, freed["DEL"])

        marta_row = TeamReadRow.objects.get(user=self.marta, feed=self.port).pk
        freed = self.freed_while(lambda: self.set_mode(self.owner, self.receipts, SHARED))

        self.assertFalse({pair for pair in self.own_reads() if pair[1] == "port"})
        record = read_rows.returned_key(self.team.pk, marta_row)
        self.assertIn(record, freed["UNLINK"])
        self.assertNotIn(record, freed["DEL"])


class Test_TeamReadModesCoverage(ReadModesMixin, TestCase):
    """apps/team/test_read_modes.py: Coverage (apps/team/coverage.py) of folders in each read mode, with rosa and tomas
    assigned to Receipts and tomas to Personal. Each read is made at a time the test sets."""

    first_ids = (("auth_user", 934600), ("feeds", 993004600), ("team_team", 934600))

    def setUp(self):
        super().setUp()
        self.clock = self.patch(reads, "time")
        self.now_unix = int(time.time())
        self.clock.time.return_value = self.now_unix
        self.assign(self.receipts, self.rosa, self.tomas)
        self.assign(self.personal, self.tomas)

    def assign(self, folder, *users):
        answer = self.team_post(
            self.owner, "folders/assignees", folder_id=folder.pk, user_ids=[user.pk for user in users]
        )
        self.assertEqual(answer["code"], 1, answer)

    def read_at(self, when, user, *stories):
        self.clock.time.return_value = when
        self.mark_read(user, *stories)

    def folders(self, user):
        answer = self.get(user, "coverage", team_id=self.team.pk)
        self.assertEqual(answer["code"], 1, answer)
        return {entry["title"]: entry for entry in answer["folders"]}

    def backlogs(self, entry):
        """{username: (still to read, recount pending, caught up, stale)} of a folder's assignees."""
        usernames = dict(User.objects.filter(team_memberships__team=self.team).values_list("pk", "username"))
        return {
            usernames[each["user_id"]]: (
                each["unread"]["nt"],
                each["recount_pending"],
                each["caught_up"],
                each["stale"],
            )
            for each in entry["backlogs"]
        }

    def test_a_read_receipts_folder_shows_each_assignees_own_backlog_and_a_personal_folder_nobodys_reading(
        self,
    ):
        notes = self.site("notes")
        inner = self.team_folder("Notes", parent=self.receipts, feeds=[notes])
        self.story(notes, "Note one")
        self.switch_modes()
        self.set_mode(self.owner, inner, PERSONAL)
        # test_read_modes.py: their own counts, as their feed lists count them.
        for user in (self.rosa, self.tomas):
            self.feed_list(user)
        self.read_at(self.now_unix - 60, self.tomas, self.opens, self.closes, self.board_vote)
        self.feed_list(self.tomas)
        # test_read_modes.py: the owner's own reading of notes, the team's subscription, has five stories to read.
        UserSubscription.objects.filter(user=self.owner, feed=notes).update(
            unread_count_neutral=5, needs_unread_recalc=False
        )

        folders = self.folders(self.marta)

        # test_read_modes.py: rosa read Port closes in her own folder and the team had read Port fees; tomas has read
        # every port story since. Notes is personal for both, so its story is in neither backlog.
        self.assertEqual(
            folders["Receipts"],
            {
                "id": self.receipts.pk,
                "parent_id": self.root.pk,
                "title": "Receipts",
                "path": ["Receipts"],
                "read_mode": RECEIPTS,
                "audience": TeamFolder.AUDIENCE_EVERYONE,
                "own_sites": 1,
                "feed_ids": [self.port.pk],
                "shows_reading": False,
                "assignees": [self.rosa.pk, self.tomas.pk],
                "sites": 2,
                "unread": None,
                "last_read": None,
                "last_story_date": None,
                "unassigned": False,
                "stale": False,
                "reading": "each",
                "backlogs": [
                    {
                        "user_id": self.rosa.pk,
                        "unread": {"ps": 0, "nt": 1, "ng": 0},
                        "recount_pending": False,
                        "last_read": None,
                        "caught_up": False,
                        "stale": False,
                    },
                    {
                        "user_id": self.tomas.pk,
                        "unread": {"ps": 0, "nt": 0, "ng": 0},
                        "recount_pending": False,
                        "last_read": self.now_unix - 60,
                        "caught_up": True,
                        "stale": False,
                    },
                ],
                "caught_up": 1,
                "stale_assignees": [],
            },
        )
        # test_read_modes.py: tomas read a story in Personal too, and nothing of it, or of anyone's reading there, is
        # in its entry.
        self.assertEqual(
            folders["Personal"],
            {
                "id": self.personal.pk,
                "parent_id": self.root.pk,
                "title": "Personal",
                "path": ["Personal"],
                "read_mode": PERSONAL,
                "audience": TeamFolder.AUDIENCE_EVERYONE,
                "own_sites": 2,
                "feed_ids": [self.schools.pk, self.dock.pk],
                "shows_reading": False,
                "assignees": [self.tomas.pk],
                "sites": 2,
                "unread": None,
                "last_read": None,
                "last_story_date": None,
                "unassigned": False,
                "stale": False,
                "reading": "private",
                "backlogs": None,
                "caught_up": None,
                "stale_assignees": None,
            },
        )
        # test_read_modes.py: City Hall, shared, shows the team's reading as it always has.
        self.assertEqual(
            {key: folders["City Hall"][key] for key in ("reading", "shows_reading", "backlogs", "caught_up")},
            {"reading": "team", "shows_reading": True, "backlogs": None, "caught_up": None},
        )

    def test_the_teams_count_waiting_for_a_recount_is_never_caught_up_for_its_holder_or_an_unstarted_read_state(
        self,
    ):
        # test_read_modes.py: tomas's own read state of port has not started, so he reads the team's.
        self.patch(SettleTeamReadRows, "delay")
        self.assign(self.receipts, self.owner, self.tomas)
        self.switch_modes()
        UserSubscription.objects.filter(user=self.owner, feed=self.port).update(
            unread_count_positive=0, unread_count_neutral=0, needs_unread_recalc=True
        )

        receipts = self.folders(self.marta)["Receipts"]

        self.assertEqual(
            self.backlogs(receipts), {"owner": (0, True, False, False), "tomas": (0, True, False, False)}
        )
        self.assertEqual(receipts["caught_up"], 0)

    def test_a_count_waiting_for_the_persons_feed_list_is_never_caught_up_and_each_assignee_is_called_out_alone(
        self,
    ):
        self.switch_modes()
        TeamFolder.objects.filter(pk=self.receipts.pk).update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=30)
        )
        for user in (self.rosa, self.tomas):
            self.feed_list(user)
        self.read_at(self.now_unix - 10 * 24 * 60 * 60, self.tomas, self.opens, self.closes)
        self.feed_list(self.tomas)

        receipts = self.folders(self.owner)["Receipts"]

        # test_read_modes.py: rosa has a story to read and has read nothing for the team's seven days; tomas read
        # everything ten days ago.
        self.assertEqual(
            self.backlogs(receipts), {"rosa": (1, False, False, True), "tomas": (0, False, True, False)}
        )
        self.assertEqual((receipts["caught_up"], receipts["stale_assignees"]), (1, [self.rosa.pk]))
        self.assertFalse(receipts["stale"])

        # test_read_modes.py: a new story arrives, and the fetcher counts only the team's subscription, leaving
        # everyone's own read state of port for their next feed list.
        self.story(self.port, "Port expands", days_ago=0)
        UserSubscription.objects.filter(feed=self.port).update(needs_unread_recalc=True)
        receipts = self.folders(self.owner)["Receipts"]
        self.assertEqual(
            self.backlogs(receipts), {"rosa": (1, True, False, True), "tomas": (0, True, False, True)}
        )
        self.assertEqual(
            (receipts["caught_up"], receipts["stale_assignees"]), (0, [self.rosa.pk, self.tomas.pk])
        )

        self.feed_list(self.tomas)
        self.assertEqual(
            self.backlogs(self.folders(self.owner)["Receipts"])["tomas"], (1, False, False, True)
        )

    def test_a_shared_folders_numbers_count_only_the_sites_the_team_reads_as_one(self):
        self.switch_modes()
        for feed, neutral in (
            (self.harbor, 1),
            (self.city, 2),
            (self.dock, 4),
            (self.port, 8),
            (self.schools, 16),
        ):
            UserSubscription.objects.filter(user=self.owner, feed=feed).update(
                unread_count_neutral=neutral,
                unread_count_positive=0,
                unread_count_negative=0,
                needs_unread_recalc=False,
            )
        # test_read_modes.py: the owner reads the team's own subscriptions, also of port in read receipts and of
        # schools in a personal folder, which is their own reading there.
        self.read_at(self.now_unix - 60, self.owner, self.board_vote)

        root = self.folders(self.rosa)["Harbor Dispatch"]

        # test_read_modes.py: harbor, city and dock, the last shared through City Hall.
        self.assertEqual(root["unread"], {"ps": 0, "nt": 7, "ng": 0})
        self.assertEqual(root["sites"], 5)
        self.assertIsNone(root["last_read"])

    def test_coverage_costs_one_query_more_with_read_receipts_folders_however_many_and_none_for_personal(
        self,
    ):
        self.assign(self.board, self.marta)

        def queries():
            reset_queries()
            with CaptureQueriesContext(connection) as captured:
                self.folders(self.owner)
            return len(captured)

        shared = queries()
        self.set_mode(self.owner, self.personal, PERSONAL)
        personal = queries()
        self.set_mode(self.owner, self.receipts, RECEIPTS)
        self.set_mode(self.owner, self.board, RECEIPTS)
        receipts = queries()

        self.assertEqual((personal - shared, receipts - shared), (0, 1))
