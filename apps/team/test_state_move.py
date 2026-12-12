"""A team handed to a teammate moves its state to the new owner's account (apps/team/state_move.py): every teammate
sees the team as they did, now through the new owner's account, the previous and the new owner keep what is their own,
reads, unreads, saves and training made during the move are all there after it, a move stopped in any batch ends the
same once restarted, and what a running move can't allow is refused."""

import datetime
import hashlib
import time
from unittest.mock import PropertyMock, patch

import redis
from bson import ObjectId
from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from apps.analyzer.models import MClassifierPrompt, MClassifierTitle
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.profile.models import Profile
from apps.profile.tasks import CleanupUser
from apps.reader.models import (
    MCustomFeedIcon,
    MFolderAutoMarkRead,
    RUserStory,
    RUserUnreadStory,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.relevance.builder import team_taught_since
from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.social.models import MActivity
from apps.team import lifecycle, state_move, test_folder_callers
from apps.team.accounts import site_accounts
from apps.team.folders import team_site_map
from apps.team.grants import deactivate_team
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFolder,
    TeamMember,
    TeamParkedSite,
    TeamProGrant,
    TeamReadRow,
    TeamSiteTaught,
    TeamStateMove,
    TeamViewSetting,
)
from apps.team.sites import add_team_site
from apps.team.state_move import run_state_move
from apps.team.tasks import MoveTeamState, SettleTeamReadRows, TeamProGrants
from apps.team.test_marking import MarkingMixin
from apps.team.tests import PLANS
from utils import json_functions as json

# apps/team/test_state_move.py: the first ids these tests give accounts, sites and teams, a block no other test uses, so
# the read state, prompt scores and team keys they write in the Redis the dev server shares are theirs alone.
OWN_FIRST_IDS = (("auth_user", 921500), ("feeds", 992001500), ("team_team", 921500))
CITY_HALL = "Harbor Dispatch - City Hall"


class TransferMixin(MarkingMixin):
    """apps/team/test_state_move.py: Harbor Dispatch as MarkingMixin has it: City Hall (city) and harbor that everyone
    sees, rival in Competitors, which only marta, a manager, and the owner see, and the owner's own Desk (weather).
    The team also has pier, which the owner files in Desk too. marta follows harbor on her own in her folder Mine,
    beside garden, a site of hers alone, and the owner hands the team to her."""

    first_ids = OWN_FIRST_IDS

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_moved_documents)
        # apps/team/test_state_move.py: the move runs in place, with what each of its steps queues for after its own
        # commit, and its finish waits for nothing.
        self.patch(
            MoveTeamState, "delay", side_effect=lambda team_id: self.committed(run_state_move, team_id)
        )
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(0))
        self.cache = redis.Redis(connection_pool=settings.REDIS_POOL)

        self.pier, self.garden = self.site("pier"), self.site("garden")
        self.add_sites(self.city_hall, self.pier)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.pier.pk]}])
        self.own_folders(self.marta, [{"Mine": [self.harbor.pk, self.garden.pk]}])
        UserSubscription.objects.filter(user=self.marta, feed=self.harbor).update(user_title="My Harbor")
        self.vote = self.story(self.city, "Council vote", days_ago=1)
        self.hearing = self.story(self.city, "Budget hearing", days_ago=2)
        self.fair = self.story(self.harbor, "Harbor fair", days_ago=1)
        self.ferry = self.story(self.harbor, "Ferry delays", days_ago=3)
        self.notice = self.story(self.harbor, "Harbor notice", days_ago=40)
        self.scoop = self.story(self.rival, "Rival scoop", days_ago=1)
        self.repairs = self.story(self.pier, "Pier repairs", days_ago=1)
        self.storm = self.story(self.weather, "Storm watch", days_ago=0.5)
        self.tips = self.story(self.garden, "Garden tips", days_ago=1)

        # apps/team/test_state_move.py: what the team holds on the owner's account.
        self.mark_read(self.rosa, self.vote, self.repairs)
        RUserUnreadStory.mark_unread(self.owner.pk, self.notice.story_hash, self.notice.story_date)
        self.title_rule(self.owner, self.city, "council")
        self.train_folder(self.owner, CITY_HALL, "budget")
        self.prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, prompt="ferry news", classifier_type="focus"
        )
        self.prompt_scores = MClassifierPrompt._cache_key(self.owner.pk, str(self.prompt.pk), self.harbor.pk)
        self.cache.hset(self.prompt_scores, mapping={self.ferry.story_hash: "1"})
        MCustomFeedIcon.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, icon_type="emoji", icon_data="h"
        )
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, CITY_HALL, 4)
        self.assertEqual(self.reader_post(self.marta, "set_feed_mute", feed_id=self.rival.pk)["code"], 1)
        renamed = self.reader_post(
            self.tomas, "rename_feed", feed_id=self.harbor.pk, feed_title="Harbor Desk"
        )
        self.assertEqual(renamed["code"], 1)
        TeamViewSetting.objects.create(
            team=self.team, key="feed:%s" % self.city.pk, setting='{"o": "oldest"}'
        )
        self.save_story(self.rosa, self.vote)
        # apps/team/test_state_move.py: marta saved Harbor fair on her own before harbor was a team site, and tomas
        # saved it for the team since.
        self.save(self.marta, self.fair)
        self.save_story(self.tomas, self.fair)

        # apps/team/test_state_move.py: what each owner keeps of their own.
        self.title_rule(self.owner, self.weather, "storm")
        self.title_rule(self.marta, self.garden, "tips")
        self.title_rule(self.marta, self.harbor, "fair", score=-1)
        RUserStory.mark_read(self.marta.pk, self.harbor.pk, self.ferry.story_hash)
        MUserFeedNotification.objects.create(user_id=self.owner.pk, feed_id=self.city.pk, is_email=True)
        MUserFeedNotification.objects.create(user_id=self.marta.pk, feed_id=self.harbor.pk, is_web=True)
        for user, scope, place in (
            (self.owner, "feed", {"feed_id": self.city.pk}),
            (self.owner, "folder", {"folder_name": CITY_HALL}),
            (self.marta, "feed", {"feed_id": self.harbor.pk}),
        ):
            MUserClassifierNotification.objects.create(
                user_id=user.pk,
                classifier_type="title",
                classifier_value="ferry",
                scope=scope,
                is_web=True,
                **place
            )

    def delete_moved_documents(self):
        user_ids = list(
            User.objects.filter(pk__gte=test_folder_callers.FIRST_USER_ID).values_list("pk", flat=True)
        )
        for document in (
            MUserFeedNotification,
            MUserClassifierNotification,
            MCustomFeedIcon,
            MStarredStoryCounts,
            MActivity,
        ):
            document.objects(user_id__in=user_ids).delete()

    def title_rule(self, user, feed, title, score=1):
        """Training on a site, its subscription marked trained, as saving training marks it."""
        MClassifierTitle.objects.create(
            user_id=user.pk, feed_id=feed.pk, social_user_id=0, title=title, score=score
        )
        UserSubscription.objects.filter(user=user, feed=feed).update(
            is_trained=True, needs_unread_recalc=True
        )

    def save_story(self, user, story):
        saved = self.reader_post(user, "mark_story_hash_as_starred", story_hash=story.story_hash)
        self.assertEqual(saved["code"], 1, saved)

    def hand_over(self):
        """The owner asks marta to take the team over, and she accepts, the team being a comp."""
        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        self.assertEqual(asked["code"], 1, asked)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)
        self.assertEqual(accepted["code"], 1, accepted)

    def view(self, user):
        """Everything of the team's sites a person's clients show: the feed list's folders, each site's title, counts,
        mute, notification setting and icon, each story's read state and score, and the folder settings."""
        listed = self.feed_list(user)
        feeds = {
            int(feed_id): (
                feed["feed_title"],
                feed["ps"],
                feed["nt"],
                feed["ng"],
                feed["active"],
                feed.get("notification_types"),
            )
            for feed_id, feed in listed["feeds"].items()
        }
        stories = {}
        for feed_id in sorted(feeds):
            for story in self.reader_get(user, "feed/%s" % feed_id, read_filter="all")["stories"]:
                stories[story["story_title"]] = (story["read_status"], story["score"])
        return {
            "folders": listed["folders"],
            "feeds": feeds,
            "icons": listed["feed_icons"],
            "folder_auto_mark_read": listed["folder_auto_mark_read"],
            "stories": stories,
        }

    def saved(self, user):
        return sorted(self.titles(self.reader_get(user, "starred_stories")["stories"]))

    def own_folders_of(self, user):
        return json.decode(UserSubscriptionFolders.objects.get(user=user).folders)

    def held(self, user):
        """The sites an account holds a subscription to."""
        return set(UserSubscription.objects.filter(user=user).values_list("feed_id", flat=True))

    def titles_trained(self, user, feed=None):
        rules = MClassifierTitle.objects(user_id=user.pk)
        if feed:
            rules = rules.filter(feed_id=feed.pk)
        return sorted((rule.feed_id, rule.title, rule.score, rule.folder_name) for rule in rules)

    def assert_previous_owner_keeps_their_own(self):
        self.assertEqual(self.titles_trained(self.owner), [(self.weather.pk, "storm", 1, "")])
        self.assertEqual(self.held(self.owner), {self.weather.pk, self.pier.pk})

    def assert_moved(self):
        """Where everything of the team is once the move is done."""
        owner, marta = self.owner, self.marta
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertIsNone(Team.objects.get(pk=self.team.pk).state_user_id)
        self.assertEqual(
            self.held(marta), {self.city.pk, self.harbor.pk, self.rival.pk, self.pier.pk, self.garden.pk}
        )
        self.assertEqual(self.held(owner), {self.weather.pk, self.pier.pk})
        # Neither owner's own folders changed: marta's still files harbor, now the team's subscription.
        self.assertEqual(self.own_folders_of(marta), [{"Mine": [self.harbor.pk, self.garden.pk]}])
        self.assertEqual(self.own_folders_of(owner), [{"Desk": [self.weather.pk, self.pier.pk]}])
        self.assertEqual(self.read_set(marta, self.city), {self.vote.story_hash})
        self.assertEqual(self.read_set(owner, self.city), set())
        # pier, which the previous owner files in Desk too, is theirs as well, with the team's read state as it was.
        self.assertEqual(self.read_set(marta, self.pier), {self.repairs.story_hash})
        self.assertEqual(self.read_set(owner, self.pier), {self.repairs.story_hash})
        # The team's read state of harbor took the place of what marta had read of it on her own.
        self.assertEqual(self.read_set(marta, self.harbor), set())
        self.assertEqual(self.manual_unreads(marta, self.harbor), [self.notice.story_hash])
        self.assertEqual(self.manual_unreads(owner, self.harbor), [])
        self.assertEqual(
            self.titles_trained(marta),
            sorted(
                [
                    (self.city.pk, "council", 1, ""),
                    (0, "budget", 1, CITY_HALL),
                    (self.garden.pk, "tips", 1, ""),
                ]
            ),
        )
        self.assertEqual(self.titles_trained(owner), [(self.weather.pk, "storm", 1, "")])
        self.assertEqual(MClassifierPrompt.objects(pk=self.prompt.pk).first().user_id, marta.pk)
        moved_scores = MClassifierPrompt._cache_key(marta.pk, str(self.prompt.pk), self.harbor.pk)
        self.assertEqual(
            (self.cache.hgetall(moved_scores), self.cache.exists(self.prompt_scores)),
            ({self.ferry.story_hash: "1"}, 0),
        )
        # Each owner's notification settings and training notifications are their own, and stay where they were.
        self.assertEqual(
            sorted(
                (n.user_id, n.feed_id, bool(n.is_email), bool(n.is_web))
                for n in MUserFeedNotification.objects(user_id__in=[owner.pk, marta.pk])
            ),
            sorted([(owner.pk, self.city.pk, True, False), (marta.pk, self.harbor.pk, False, True)]),
        )
        self.assertEqual(
            sorted(
                (n.user_id, n.scope, n.feed_id, n.folder_name)
                for n in MUserClassifierNotification.objects(user_id__in=[owner.pk, marta.pk])
            ),
            sorted(
                [
                    (owner.pk, "feed", self.city.pk, ""),
                    (owner.pk, "folder", 0, CITY_HALL),
                    (marta.pk, "feed", self.harbor.pk, ""),
                ]
            ),
        )
        self.assertEqual(
            [
                (icon.user_id, icon.feed_id)
                for icon in MCustomFeedIcon.objects(user_id__in=[owner.pk, marta.pk])
            ],
            [(marta.pk, self.harbor.pk)],
        )
        self.assertEqual(
            [
                (setting.user_id, setting.folder_title)
                for setting in MFolderAutoMarkRead.objects(user_id__in=[owner.pk, marta.pk])
            ],
            [(marta.pk, CITY_HALL)],
        )
        saves = sorted(
            (save.story_title, save.user_id, save.team_id, save.saved_by)
            for save in MStarredStory.objects(story_feed_id__in=[self.city.pk, self.harbor.pk], user_id__ne=0)
        )
        self.assertEqual(
            saves,
            sorted(
                [
                    ("Council vote", marta.pk, self.team.pk, self.rosa.pk),
                    # The team's save of the story marta had saved on her own is tomas's own now.
                    ("Harbor fair", self.tomas.pk, None, self.tomas.pk),
                    ("Harbor fair", marta.pk, None, None),
                ]
            ),
        )


class Test_TeamStateMove(TransferMixin, TestCase):
    maxDiff = None

    def test_every_teammate_sees_the_team_as_before_from_the_new_owners_account(self):
        before = {user.username: self.view(user) for user in (self.rosa, self.tomas, self.marta, self.owner)}
        saved_before = {user.username: self.saved(user) for user in (self.rosa, self.marta, self.owner)}

        self.hand_over()

        self.assert_moved()
        for user in (self.rosa, self.tomas, self.marta, self.owner):
            with self.subTest(user=user.username):
                self.assertEqual(self.view(user), before[user.username])
        # marta's saved stories are as they were. Harbor fair, which she had saved on her own, is tomas's own save now,
        # so the others on the team see the team's other save.
        self.assertEqual(self.saved(self.marta), saved_before["marta"])
        for user in (self.rosa, self.owner):
            with self.subTest(user=user.username):
                self.assertEqual(saved_before[user.username], ["Council vote", "Harbor fair"])
                self.assertEqual(self.saved(user), ["Council vote"])
        self.assertEqual(self.saved(self.tomas), ["Council vote", "Harbor fair"])
        self.assertEqual(
            sorted(
                (count.feed_id, count.count)
                for count in MStarredStoryCounts.objects(user_id=self.tomas.pk, feed_id__ne=None, tag=None)
            ),
            [(self.harbor.pk, 1)],
        )
        # Kept by team, where they were.
        self.assertTrue(TeamViewSetting.objects.filter(team=self.team, key="feed:%s" % self.city.pk).exists())
        self.assertEqual(
            self.reader_get(self.rosa, "feed/%s" % self.city.pk, read_filter="all")["stories"][0][
                "team_reads"
            ][0][0],
            self.rosa.pk,
        )

    def test_a_move_finished_and_run_again_changes_nothing(self):
        self.hand_over()
        # A read after the move, on the new owner's account.
        self.mark_read(self.rosa, self.hearing)
        before = self.view(self.rosa), self.held(self.owner), self.held(self.marta)

        self.assertTrue(run_state_move(self.team.pk))
        # A move left behind in its settle, as a task that ran late would find it.
        TeamStateMove.objects.create(
            team=self.team,
            from_user=self.owner,
            to_user=self.marta,
            phase=TeamStateMove.PHASE_SETTLE,
            kept_feed_ids=[self.pier.pk],
            flipped_date=datetime.datetime.now() - datetime.timedelta(minutes=5),
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual((self.view(self.rosa), self.held(self.owner), self.held(self.marta)), before)
        self.assertEqual(
            self.read_set(self.marta, self.city), {self.vote.story_hash, self.hearing.story_hash}
        )
        self.assert_previous_owner_keeps_their_own()


class Test_TeamStateMoveMidway(TransferMixin, TestCase):
    maxDiff = None

    def hand_over_and_copy(self):
        """The hand over, and a move that copies every site in batches of two and stops before its flip."""
        self.patch(state_move, "MOVE_BATCH_SIZE", new=2)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        self.assertEqual(Team.objects.get(pk=self.team.pk).state_user_id, self.owner.pk)
        with patch.object(state_move, "_flip", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FLIP)

    def team_tabs(self, user):
        """The team's folders as the team dialog's Folders and Coverage tabs show them, with their sites' titles and
        mutes, and their unread counts and last reads."""
        coverage = self.get(user, "coverage", team_id=self.team.pk)["folders"]
        return self.get(user, "folders", team_id=self.team.pk)["folders"], coverage

    def test_reads_unreads_saves_and_training_made_during_the_move_are_all_there_after_it(self):
        # apps/team/test_state_move.py: rosa set the team's council rule, and who set each rule moves with it.
        MClassifierTitle.objects(user_id=self.owner.pk, title="council").update(set__trained_by=self.rosa.pk)
        before = self.view(self.rosa), self.team_tabs(self.rosa)
        self.hand_over_and_copy()

        # Nobody's team folders vanish, double or lose their counts while the move runs, and the previous owner's
        # account, which holds them, files none of them in its own folders.
        self.assertEqual((self.view(self.rosa), self.team_tabs(self.rosa)), before)
        CleanupUser(self.owner.pk)
        self.assertEqual(self.own_folders_of(self.owner), [{"Desk": [self.weather.pk, self.pier.pk]}])
        self.mark_read(self.rosa, self.hearing)
        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=self.vote.story_hash)
        self.assertEqual(unread["code"], 1)
        self.save_story(self.rosa, self.hearing)
        trained = self.client_for(self.marta).post(
            "/classifier/save", {"feed_id": self.city.pk, "like_title": "hearing"}
        )
        self.assertEqual(trained.status_code, 200)

        self.committed(run_state_move, self.team.pk)

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(self.read_set(self.marta, self.city), {self.hearing.story_hash})
        self.assertEqual(
            [title for _, title, _, _ in self.titles_trained(self.marta, self.city)], ["council", "hearing"]
        )
        self.assertEqual(
            sorted(
                (rule.title, rule.trained_by)
                for rule in MClassifierTitle.objects(user_id=self.marta.pk, feed_id=self.city.pk)
            ),
            [("council", self.rosa.pk), ("hearing", self.marta.pk)],
        )
        self.assertEqual(
            [
                (save.user_id, save.team_id, save.saved_by)
                for save in MStarredStory.objects(story_hash=self.hearing.story_hash, user_id__ne=0)
            ],
            [(self.marta.pk, self.team.pk, self.rosa.pk)],
        )
        self.assertEqual(
            self.view(self.rosa)["stories"]["Council vote"][0], 0, "the unread made during the move was lost"
        )
        self.assertEqual(self.view(self.rosa)["stories"]["Budget hearing"][0], 1)
        self.assertEqual(self.saved(self.rosa), ["Budget hearing", "Council vote"])

    def test_what_requests_under_way_at_the_flip_write_to_the_previous_account_is_carried_over(self):
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        waiting = self.patch(MoveTeamState, "apply_async")
        self.hand_over()
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)
        self.assertGreater(waiting.call_args.kwargs["countdown"], 3500)

        # A read, training and a save of requests that read the team before the flip, landing after it.
        RUserStory.mark_read(self.rosa.pk, self.city.pk, self.hearing.story_hash, read_user_id=self.owner.pk)
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.city.pk, social_user_id=0, title="late", score=1
        )
        MStarredStory.objects.create(
            user_id=self.owner.pk,
            team_id=self.team.pk,
            saved_by=self.rosa.pk,
            story_feed_id=self.city.pk,
            story_hash=self.hearing.story_hash,
            story_guid=self.hearing.story_guid,
            story_title=self.hearing.story_title,
            story_date=self.hearing.story_date,
            starred_date=datetime.datetime.now(),
        )
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        # rosa's feed list counts the team's saves as the new owner's account holds them so far, and keeps the count.
        saved_so_far = self.reader_get(self.rosa, "feeds")["starred_count"]

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.reader_get(self.rosa, "feeds")["starred_count"], saved_so_far + 1)
        self.assertEqual(
            self.read_set(self.marta, self.city), {self.vote.story_hash, self.hearing.story_hash}
        )
        self.assertEqual(self.read_set(self.owner, self.city), set())
        self.assertEqual(
            [title for _, title, _, _ in self.titles_trained(self.marta, self.city)], ["council", "late"]
        )
        self.assertEqual(self.saved(self.rosa), ["Budget hearing", "Council vote"])
        self.assert_previous_owner_keeps_their_own()

    def test_an_undo_during_the_move_puts_the_teams_site_back_on_the_account_that_holds_it(self):
        before = self.sub(self.owner, self.harbor).mark_read_date
        marked = self.reader_post(self.rosa, "mark_feed_as_read", feed_id=[self.harbor.pk])
        self.assertNotEqual(self.sub(self.owner, self.harbor).mark_read_date, before)
        self.hand_over_and_copy()

        undone = self.post(self.tomas, "undo_mark_read", team_id=self.team.pk, undo_id=marked["team_undo_id"])
        self.assertEqual(undone["restored_feed_ids"], [self.harbor.pk])
        self.committed(run_state_move, self.team.pk)

        self.assertEqual(self.sub(self.marta, self.harbor).mark_read_date, before)


class Test_TeamStateMoveStopped(TransferMixin, TestCase):
    maxDiff = None

    def test_a_move_stopped_after_any_batch_or_inside_one_ends_as_one_that_never_stopped(self):
        before = {user.username: self.view(user) for user in (self.rosa, self.marta, self.owner)}
        self.patch(state_move, "MOVE_BATCH_SIZE", new=1)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()

        advance, move_saves = state_move._advance, state_move._move_saves
        stops = []

        def stop_after_commit(*args):
            advance(*args)
            stops.append("commit")
            if len(stops) % 2:
                raise RuntimeError("the worker stopped after a batch committed")

        def stop_inside(move, sites):
            stops.append("inside")
            if len(stops) % 3 == 0:
                raise RuntimeError("the worker stopped inside a batch")
            move_saves(move, sites)

        restarts = 0
        with patch.object(state_move, "_advance", side_effect=stop_after_commit), patch.object(
            state_move, "_move_saves", side_effect=stop_inside
        ):
            while TeamStateMove.objects.filter(team=self.team).exists():
                restarts += 1
                self.assertLess(restarts, 200, "the move never finished")
                try:
                    self.committed(run_state_move, self.team.pk)
                except RuntimeError:
                    continue
        self.assertGreater(restarts, 10)

        self.assert_moved()
        for user in (self.rosa, self.marta, self.owner):
            with self.subTest(user=user.username):
                self.assertEqual(self.view(user), before[user.username])

    def test_an_hourly_sweep_restarts_a_move_that_has_not_moved_on(self):
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        TeamStateMove.objects.filter(team=self.team).update(
            progress_date=datetime.datetime.now() - datetime.timedelta(minutes=11)
        )

        self.committed(TeamProGrants)

        self.assert_moved()


class Test_TeamStateMoveRefusals(TransferMixin, TestCase):
    def test_what_a_running_move_cannot_allow_is_refused_until_it_is_done(self):
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()

        asked = self.post(self.marta, "transfer_ownership", team_id=self.team.pk, user_id=self.rosa.pk)
        self.assertEqual(asked.get("reason"), "team_moving")
        self.assertEqual(self.post(self.owner, "leave", team_id=self.team.pk).get("reason"), "team_moving")
        removed = self.post(self.marta, "remove_member", team_id=self.team.pk, user_id=self.owner.pk)
        self.assertEqual(removed.get("reason"), "team_moving")
        self.assertIs(Profile.objects.get(user=self.owner).delete_user(confirm=True, fast=True), False)
        self.assertIs(Profile.objects.get(user=self.marta).delete_user(confirm=True, fast=True), False)
        made = self.post(self.marta, "folders/create", team_id=self.team.pk, title="Courts")
        self.assertEqual(made.get("reason"), "team_moving")
        self.assertEqual(
            TeamMember.objects.get(team=self.team, user=self.owner).status, TeamMember.STATUS_ACTIVE
        )

        self.committed(run_state_move, self.team.pk)

        self.assertEqual(self.post(self.owner, "leave", team_id=self.team.pk)["code"], 1)
        asked = self.post(self.marta, "transfer_ownership", team_id=self.team.pk, user_id=self.rosa.pk)
        self.assertEqual(asked["code"], 1, asked)

    def test_a_lapse_during_the_move_sets_the_teams_sites_aside_and_a_revival_brings_them_back_to_the_new_owner(
        self,
    ):
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        # The previous owner has no plan of their own, and as the account holding the team's sites keeps Pro through
        # a lapse, as an owner does, rather than going to free, which would mute every site it holds.
        TeamProGrant.objects.filter(user=self.owner).update(
            own_tier=TeamProGrant.TIER_FREE, own_trial_expire=None
        )
        self.lapse(self.marta)
        self.assertEqual(self.plan_of(self.owner), "pro")
        self.assertEqual(
            {feed.pk for feed in (self.city, self.harbor)}
            & {record.feed_id for record in TeamParkedSite.objects.filter(team=self.team, user=self.owner)},
            {self.city.pk, self.harbor.pk},
        )
        self.assertTrue(UserSubscription.objects.get(user=self.owner, feed=self.weather).active)

        self.committed(run_state_move, self.team.pk)

        self.assertEqual(
            set(TeamParkedSite.objects.filter(team=self.team).values_list("user_id", flat=True)),
            {self.marta.pk},
        )
        self.pay(self.marta, self.now + self.days(30))
        self.assertEqual(
            {
                feed.pk: UserSubscription.objects.get(user=self.marta, feed=feed).active
                for feed in (self.city, self.harbor, self.pier)
            },
            {self.city.pk: True, self.harbor.pk: True, self.pier.pk: True},
        )
        self.assertFalse(TeamParkedSite.objects.filter(team=self.team).exists())


class Test_TeamStateMoveAfterTheFlip(TransferMixin, TestCase):
    """What happens between the flip and the end of a move: the team's read state on the new owner's account is the
    team's own from the flip on, the team's sites stay as they were handed over, and what was written late to the
    previous account still arrives."""

    maxDiff = None

    def hand_over_and_flip(self):
        """The hand over, and a move that flips and stops before it settles anything."""
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        with patch.object(state_move, "_move_folder_state", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        move = TeamStateMove.objects.get(team=self.team)
        self.assertEqual((move.phase, move.cursor), (TeamStateMove.PHASE_SETTLE, None))
        self.assertIsNone(Team.objects.get(pk=self.team.pk).state_user_id)

    def snapshots_left(self):
        return sum(
            self.r.exists(*state_move._snapshot_keys(self.team.pk, feed.pk))
            for feed in (self.city, self.harbor, self.rival, self.pier)
        )

    def test_changes_made_since_the_flip_stand_and_what_was_written_late_to_the_previous_account_arrives(
        self,
    ):
        # Ferry delays, Harbor history, Harbor tour and Harbor charter are read by the team when its read state is
        # copied, and each is marked unread late on the previous account. Harbor levy, Bridge tolls and Berth fees are
        # not, and all three are well inside City Hall's 4 days of auto mark read.
        history = self.story(self.harbor, "Harbor history", days_ago=40)
        tour = self.story(self.harbor, "Harbor tour", days_ago=2)
        charter = self.story(self.harbor, "Harbor charter", days_ago=2)
        levy = self.story(self.city, "Harbor levy", days_ago=2.5)
        tolls = self.story(self.city, "Bridge tolls", days_ago=1.5)
        berths = self.story(self.city, "Berth fees", days_ago=2)
        self.mark_read(self.rosa, self.ferry, history, tour, charter)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()

        # On the new owner's account: the manual unread Harbor notice read, Council vote, read, marked unread, and
        # Harbor history, read, marked unread too, which the new owner's 30 days of unread stories make a manual unread,
        # Harbor charter, read, marked unread, and Berth fees read.
        Profile.objects.filter(user=self.marta).update(days_of_unread=30)
        self.mark_read(self.rosa, self.notice, berths)
        for story in (self.vote, history, charter):
            unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=story.story_hash)
            self.assertEqual(unread["code"], 1)
        self.assertEqual(self.manual_unreads(self.marta, self.harbor), [history.story_hash])
        # What requests that read the team on the previous account before the flip write to it after: reads, Berth
        # fees's among them, an unread, and unreads of stories the new account changed since.
        for story in (self.hearing, levy, tolls, berths):
            RUserStory.mark_read(self.rosa.pk, self.city.pk, story.story_hash, read_user_id=self.owner.pk)
        for story in (history, tour, charter):
            RUserStory.mark_unread(self.rosa.pk, self.harbor.pk, story.story_hash, read_user_id=self.owner.pk)

        # The settle runs twice: the worker stops once before its place is kept.
        advance, stops = state_move._advance, []

        def stop_once_settled(move, sites, done, next_phase):
            if move.phase == TeamStateMove.PHASE_SETTLE and not stops:
                stops.append(move.phase)
                raise RuntimeError("the worker stopped before the settle's place was kept")
            advance(move, sites, done, next_phase)

        with patch.object(state_move, "_advance", side_effect=stop_once_settled):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
            self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)
        # The settle carried the reads of Budget hearing, Harbor levy and Bridge tolls and the unread of Harbor tour,
        # and left Harbor history, Harbor charter and Berth fees as the new account has them.
        self.assertEqual(
            self.read_set(self.marta, self.city),
            {self.hearing.story_hash, levy.story_hash, tolls.story_hash, berths.story_hash},
        )
        self.assertEqual(
            self.read_set(self.marta, self.harbor), {self.notice.story_hash, self.ferry.story_hash}
        )

        # After the settle, on the new owner's account: Harbor levy, whose read it carried, marked unread, and Harbor
        # tour, whose unread it carried, and Harbor charter, which it left, both read.
        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=levy.story_hash)
        self.assertEqual(unread["code"], 1)
        self.mark_read(self.rosa, tour, charter)
        # Unreads written late to the previous account, arriving after the settle: Ferry delays, Bridge tolls, whose
        # read the settle carried, and Berth fees, which both accounts read since the copy.
        for story in (self.ferry, tolls, berths):
            RUserStory.mark_unread(
                self.rosa.pk, story.story_feed_id, story.story_hash, read_user_id=self.owner.pk
            )
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        # The finish runs twice: the worker stops once before the move's record goes.
        finished, finishes = state_move._finished, []

        def stop_once_finished(move):
            finishes.append(move.pk)
            if len(finishes) == 1:
                raise RuntimeError("the worker stopped before the move's record went")
            finished(move)

        with patch.object(state_move, "_finished", side_effect=stop_once_finished):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
            self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.read_set(self.marta, self.city), {self.hearing.story_hash, berths.story_hash})
        self.assertEqual(
            self.read_set(self.marta, self.harbor),
            {self.notice.story_hash, tour.story_hash, charter.story_hash},
        )
        self.assertEqual(self.manual_unreads(self.marta, self.harbor), [history.story_hash])
        stories = self.view(self.rosa)["stories"]
        self.assertEqual(
            {
                title: stories[title][0]
                for title in (
                    "Council vote",
                    "Budget hearing",
                    "Harbor notice",
                    "Ferry delays",
                    "Harbor history",
                    "Harbor levy",
                    "Harbor tour",
                    "Harbor charter",
                    "Bridge tolls",
                    "Berth fees",
                )
            },
            {
                "Council vote": 0,
                "Budget hearing": 1,
                "Harbor notice": 1,
                "Ferry delays": 0,
                "Harbor history": 0,
                "Harbor levy": 0,
                "Harbor tour": 1,
                "Harbor charter": 1,
                "Bridge tolls": 0,
                "Berth fees": 1,
            },
        )
        self.assertEqual(
            (self.read_set(self.owner, self.city), self.read_set(self.owner, self.harbor)), (set(), set())
        )
        self.assertEqual(self.snapshots_left(), 0)

    def test_a_site_whose_snapshot_is_gone_takes_what_the_new_account_holds_neither_way_and_the_move_still_ends(
        self,
    ):
        # Harbor history, Harbor log and Harbor survey, which nobody on the team has read, are older than any unread
        # window. Harbor survey is the team's manual unread when its read state is copied.
        history = self.story(self.harbor, "Harbor history", days_ago=40)
        log = self.story(self.harbor, "Harbor log", days_ago=40)
        survey = self.story(self.harbor, "Harbor survey", days_ago=40)
        RUserUnreadStory.mark_unread(self.owner.pk, survey.story_hash, survey.story_date)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # On the new owner's account, whose 30 days of unread stories make an unread of Harbor log a manual unread:
        # Harbor log marked unread, and Harbor survey read.
        Profile.objects.filter(user=self.marta).update(days_of_unread=30)
        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=log.story_hash)
        self.assertEqual(unread["code"], 1)
        self.mark_read(self.rosa, survey)
        # Written late to the previous account: reads of Budget hearing and Harbor log, and a manual unread of Harbor
        # history. The snapshots of City Hall and harbor are gone, as when Redis has lost them.
        RUserStory.mark_read(self.rosa.pk, self.city.pk, self.hearing.story_hash, read_user_id=self.owner.pk)
        RUserStory.mark_read(self.rosa.pk, self.harbor.pk, log.story_hash, read_user_id=self.owner.pk)
        RUserUnreadStory.mark_unread(self.owner.pk, history.story_hash, history.story_date)
        for feed in (self.city, self.harbor):
            self.r.delete(*state_move._snapshot_keys(self.team.pk, feed.pk))

        self.assertFalse(self.committed(run_state_move, self.team.pk))

        # The settle added what the new account held neither way, and left Harbor log, which it holds as a manual
        # unread, and Harbor survey, which it holds as read, as they are.
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)
        self.assertEqual(
            self.read_set(self.marta, self.city), {self.vote.story_hash, self.hearing.story_hash}
        )
        self.assertEqual(self.read_set(self.marta, self.harbor), {survey.story_hash})
        self.assertEqual(
            sorted(self.manual_unreads(self.marta, self.harbor)),
            sorted([self.notice.story_hash, history.story_hash, log.story_hash]),
        )

        # After the settle, on the new owner's account, Budget hearing marked unread, which stands. Written late to
        # the previous account, a read of Harbor fair, and harbor's snapshot gone again before the finish, which
        # catches harbor up before it clears the previous account's read state of it.
        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=self.hearing.story_hash)
        self.assertEqual(unread["code"], 1)
        RUserStory.mark_read(self.rosa.pk, self.harbor.pk, self.fair.story_hash, read_user_id=self.owner.pk)
        self.r.delete(*state_move._snapshot_keys(self.team.pk, self.harbor.pk))
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(self.read_set(self.marta, self.city), {self.vote.story_hash})
        self.assertEqual(self.read_set(self.marta, self.harbor), {self.fair.story_hash, survey.story_hash})
        self.assertEqual(
            sorted(self.manual_unreads(self.marta, self.harbor)),
            sorted([self.notice.story_hash, history.story_hash, log.story_hash]),
        )
        self.assertEqual(
            (
                self.read_set(self.owner, self.city),
                self.read_set(self.owner, self.harbor),
                self.manual_unreads(self.owner, self.harbor),
            ),
            (set(), set(), []),
        )
        stories = self.view(self.rosa)["stories"]
        self.assertEqual(
            {
                title: stories[title][0]
                for title in ("Council vote", "Budget hearing", "Harbor fair", "Harbor log", "Harbor survey")
            },
            {"Council vote": 1, "Budget hearing": 0, "Harbor fair": 1, "Harbor log": 0, "Harbor survey": 1},
        )
        self.assertEqual(self.snapshots_left(), 0)

    def test_a_move_that_moves_on_keeps_every_snapshot_it_still_needs(self):
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        answers = []
        catch_up = state_move._catch_up_read_state

        def answering(*args, **kwargs):
            answered = catch_up(*args, **kwargs)
            answers.extend(how for how, _ in answered.values())
            return answered

        self.patch(state_move, "_catch_up_read_state", side_effect=answering)
        self.hand_over_and_flip()
        # Every snapshot near the end of its time, as after a long wait between the copy and the settle: the read
        # stories of each site, and harbor's manual unreads.
        snapshots = [
            key
            for feed in (self.city, self.harbor, self.rival, self.pier)
            for key in state_move._snapshot_keys(self.team.pk, feed.pk)
            if self.r.exists(key)
        ]
        self.assertEqual(len(snapshots), 5)
        for key in snapshots:
            self.r.expire(key, 60)

        self.assertFalse(self.committed(run_state_move, self.team.pk))

        # The settle kept each one for SNAPSHOT_KEPT again, for the finish to compare against.
        self.assertEqual([key for key in snapshots if self.r.ttl(key) < state_move.SNAPSHOT_KEPT - 3600], [])
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(answers, [state_move.CAUGHT_UP_WITH_SNAPSHOT] * 8)
        self.assertEqual(self.snapshots_left(), 0)
        self.assert_moved()

    def test_a_move_that_stands_still_for_days_keeps_its_snapshots_and_an_unread_made_since_the_flip_stands(
        self,
    ):
        # Council vote was read when the team's read state was copied, and is marked unread on the new owner's
        # account after the flip, inside its unread window, which leaves no trace there but the missing read.
        self.hand_over_and_flip()
        unread = self.reader_post(self.tomas, "mark_story_hash_as_unread", story_hash=self.vote.story_hash)
        self.assertEqual(unread["code"], 1)
        self.assertNotIn(self.vote.story_hash, self.read_set(self.marta, self.city))
        # The move stands still for days: it began six days ago, no batch has moved on since, and every snapshot is
        # near the end of its time.
        snapshots = [
            key
            for feed in (self.city, self.harbor, self.rival, self.pier)
            for key in state_move._snapshot_keys(self.team.pk, feed.pk)
            if self.r.exists(key)
        ]
        self.assertEqual(len(snapshots), 5)
        for key in snapshots:
            self.r.expire(key, 60)
        six_days_ago = datetime.datetime.now() - datetime.timedelta(days=6)
        TeamStateMove.objects.filter(team=self.team).update(
            created_date=six_days_ago, progress_date=six_days_ago
        )

        # The hourly sweep keeps the snapshots of the move it queues again.
        with patch.object(MoveTeamState, "delay"):
            self.committed(TeamProGrants)
        self.assertEqual([key for key in snapshots if self.r.ttl(key) < state_move.SNAPSHOT_KEPT - 3600], [])

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertNotIn(self.vote.story_hash, self.read_set(self.marta, self.city))
        self.assertEqual(self.view(self.rosa)["stories"]["Council vote"][0], 0)
        self.assertEqual(self.snapshots_left(), 0)

    def test_nothing_of_the_previous_owners_own_reading_of_a_site_they_keep_reaches_the_team(self):
        # Besides pier, the previous owner keeps dock, a team site they file in Desk too.
        dock = self.site("dock")
        self.add_sites(self.city_hall, dock)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.pier.pk, dock.pk]}])
        landing = self.story(dock, "Ferry landing", days_ago=1)
        lights = self.story(self.pier, "Pier lights", days_ago=1)
        tide = self.story(self.pier, "Pier tide", days_ago=2)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        self.assertEqual(
            set(TeamStateMove.objects.get(team=self.team).kept_feed_ids), {self.pier.pk, dock.pk}
        )
        # Pier's snapshot is gone, as when Redis has lost it, and the previous account's pier holds a read of Pier
        # lights the new account lacks, which without a snapshot can't be told from the previous owner's own reading.
        self.r.delete(*state_move._snapshot_keys(self.team.pk, self.pier.pk))
        RUserStory.mark_read(self.owner.pk, self.pier.pk, lights.story_hash)

        self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(self.read_set(self.marta, self.pier), {self.repairs.story_hash})

        # After the settle the previous owner leaves the team, so pier and dock are theirs alone to read, and reads
        # Pier tide and Ferry landing on their own. Dock's snapshot is there.
        self.assertEqual(self.post(self.owner, "leave", team_id=self.team.pk)["code"], 1)
        self.mark_read(self.owner, tide, landing)
        self.assertEqual(self.read_set(self.owner, dock), {landing.story_hash})
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(self.read_set(self.marta, self.pier), {self.repairs.story_hash})
        self.assertEqual(self.read_set(self.marta, dock), set())
        self.assertEqual(
            (self.read_set(self.owner, self.pier), self.read_set(self.owner, dock)),
            ({self.repairs.story_hash, lights.story_hash, tide.story_hash}, {landing.story_hash}),
        )
        stories = self.view(self.rosa)["stories"]
        self.assertEqual(
            {
                title: stories[title][0]
                for title in ("Pier repairs", "Pier lights", "Pier tide", "Ferry landing")
            },
            {"Pier repairs": 1, "Pier lights": 0, "Pier tide": 0, "Ferry landing": 0},
        )
        self.assertEqual(self.snapshots_left(), 0)
        self.assertEqual(self.r.exists(*state_move._snapshot_keys(self.team.pk, dock.pk)), 0)

    def kept_dock(self):
        """Dock, a team site the previous owner files in Desk too, so keeps once the team is handed over, and a story
        of it nobody has read."""
        dock = self.site("dock")
        self.add_sites(self.city_hall, dock)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.pier.pk, dock.pk]}])
        return dock, self.story(dock, "Ferry landing", days_ago=1)

    def test_a_previous_owner_who_leaves_and_comes_back_during_the_move_gives_the_team_nothing_of_their_own_reading(
        self,
    ):
        dock, landing = self.kept_dock()
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The previous owner leaves the team, reads Ferry landing on their own copy of dock, and joins the team again
        # before the settle. The mark of their leaving is lost, as when Redis has lost a key, so only the move's
        # record of it is left.
        self.leave(self.owner)
        self.mark_read(self.owner, landing)
        self.join(self.owner, self.join_link_token(self.team, self.marta))
        self.assertTrue(
            TeamMember.objects.filter(
                team=self.team, user=self.owner, status=TeamMember.STATUS_ACTIVE
            ).exists()
        )
        self.r.delete(state_move._left_key(self.team.pk))
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.read_set(self.marta, dock), set())
        self.assertEqual(self.read_set(self.owner, dock), {landing.story_hash})
        self.assertEqual(self.site_states(self.rosa, dock), {"Ferry landing": 0})
        self.assertEqual(self.r.exists(*state_move._snapshot_keys(self.team.pk, dock.pk)), 0)

    def test_a_lapse_during_the_move_ends_what_it_carries_of_the_sites_the_previous_owner_keeps(self):
        dock, landing = self.kept_dock()
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The team lapses, so the previous owner reads Ferry landing on their own copy of dock, and the team is paid
        # for again before the settle. The mark of their seat's end is lost, as when Redis has lost a key.
        self.lapse(self.marta)
        self.mark_read(self.owner, landing)
        self.assertEqual(self.read_set(self.owner, dock), {landing.story_hash})
        self.pay(self.marta, self.now + self.days(30))
        self.r.delete(state_move._left_key(self.team.pk))
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.read_set(self.marta, dock), set())
        self.assertEqual(self.read_set(self.owner, dock), {landing.story_hash})
        self.assertEqual(self.site_states(self.rosa, dock), {"Ferry landing": 0})

    def change_on_their_own(self, user, feed):
        """A like and a dislike, a notification setting, an icon and a name, each set by user for feed the way the
        clients set them."""
        trained = self.client_for(user).post(
            "/classifier/save", {"feed_id": feed.pk, "like_title": "schedule", "dislike_title": "closure"}
        )
        self.assertEqual(trained.status_code, 200)
        notified = self.client_for(user).post(
            "/notifications/feed/", {"feed_id": feed.pk, "notification_types": ["email"]}
        )
        self.assertEqual(notified.status_code, 200)
        iconed = self.reader_post(user, "save_feed_icon", feed_id=feed.pk, icon_type="emoji", icon_data="d")
        self.assertEqual(iconed["code"], 1, iconed)
        renamed = self.reader_post(user, "rename_feed", feed_id=feed.pk, feed_title="My Dock")
        self.assertEqual(renamed["code"], 1, renamed)

    def site_state(self, user, feed):
        """(training, notification setting, icon, name) an account holds for a site."""
        return (
            self.titles_trained(user, feed),
            [
                (bool(notification.is_email), bool(notification.is_web))
                for notification in MUserFeedNotification.objects(user_id=user.pk, feed_id=feed.pk)
            ],
            [icon.icon_data for icon in MCustomFeedIcon.objects(user_id=user.pk, feed_id=feed.pk)],
            UserSubscription.objects.get(user=user, feed=feed).user_title,
        )

    def test_a_previous_owner_who_left_after_the_flip_keeps_their_own_training_and_settings_of_a_site_they_keep(
        self,
    ):
        dock, _ = self.kept_dock()
        # The team's training of dock, on the owner's account, which holds the team's sites.
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The previous owner leaves the team before the settle, and on their own copy of dock adds a like and a
        # dislike, a notification setting, an icon and a name.
        self.leave(self.owner)
        self.change_on_their_own(self.owner, dock)
        own = (
            [(dock.pk, "closure", -1, ""), (dock.pk, "ferry", 1, ""), (dock.pk, "schedule", 1, "")],
            [(True, False)],
            ["d"],
            "My Dock",
        )
        self.assertEqual(self.site_state(self.owner, dock), own)
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        # Nothing of dock is taken from their copy once their seat has ended, the team's own training of it included,
        # which stays on their copy; the team keeps dock with what the flip copied.
        self.assertEqual(self.site_state(self.marta, dock), ([], [], [], None))
        self.assertEqual(self.site_state(self.owner, dock), own)

    def test_a_lapse_after_the_flip_leaves_the_previous_owners_own_training_and_settings_of_a_site_they_keep_theirs(
        self,
    ):
        dock, _ = self.kept_dock()
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The team lapses before the settle, and the previous owner changes dock on their own copy; the team is paid
        # for again, and the mark of their seat's end is lost, as when Redis has lost a key.
        self.lapse(self.marta)
        self.change_on_their_own(self.owner, dock)
        own = self.site_state(self.owner, dock)
        self.assertEqual(own[0], [(dock.pk, "closure", -1, ""), (dock.pk, "schedule", 1, "")])
        self.pay(self.marta, self.now + self.days(30))
        self.r.delete(state_move._left_key(self.team.pk))
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.site_state(self.marta, dock), ([], [], [], None))
        self.assertEqual(self.site_state(self.owner, dock), own)

    def test_a_site_the_previous_owner_keeps_has_its_training_copied_once_so_what_the_team_removes_stays_removed(
        self,
    ):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()

        self.assertFalse(self.committed(run_state_move, self.team.pk))

        # The settle copied the team's training of dock, and a teammate removes it from the team after.
        self.assertEqual(self.titles_trained(self.marta, dock), [(dock.pk, "ferry", 1, "")])
        removed = self.client_for(self.tomas).post(
            "/classifier/save", {"feed_id": dock.pk, "remove_like_title": "ferry"}
        )
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(self.titles_trained(self.marta, dock), [])
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.titles_trained(self.marta, dock), [])
        self.assertEqual(self.titles_trained(self.owner, dock), [(dock.pk, "ferry", 1, "")])

    def test_a_kept_sites_training_copied_at_the_settle_keeps_who_set_it_and_adds_nothing_beside_a_rule_set_since(
        self,
    ):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.title_rule(self.owner, dock, "tolls")
        MClassifierTitle.objects(user_id=self.owner.pk, feed_id=dock.pk).update(set__trained_by=self.rosa.pk)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The team's training is on the new owner's account from the flip, where tomas sets ferry before the settle.
        trained = self.client_for(self.tomas).post(
            "/classifier/save", {"feed_id": dock.pk, "like_title": "ferry"}
        )
        self.assertEqual(trained.status_code, 200)

        self.assertFalse(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            sorted(
                (rule.title, rule.trained_by)
                for rule in MClassifierTitle.objects(user_id=self.marta.pk, feed_id=dock.pk)
            ),
            [("ferry", self.tomas.pk), ("tolls", self.rosa.pk)],
        )

    def test_a_previous_owner_who_left_keeps_the_training_of_a_folder_of_their_own_titled_like_the_teams(
        self,
    ):
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        # The settle moved the team's folder training as it always does.
        self.assertIn((0, "budget", 1, CITY_HALL), self.titles_trained(self.marta))
        # The previous owner leaves, then makes a folder of their own with the title the team's top level folder had
        # in their feed list, and trains it.
        self.leave(self.owner)
        self.own_folders(
            self.owner, [{"Desk": [self.weather.pk, self.pier.pk]}, {"Harbor Dispatch": [self.weather.pk]}]
        )
        self.train_folder(self.owner, "Harbor Dispatch", "regatta")
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertNotIn("regatta", [title for _, title, _, _ in self.titles_trained(self.marta)])
        self.assertIn((0, "regatta", 1, "Harbor Dispatch"), self.titles_trained(self.owner))

    def test_a_departure_between_a_settle_batchs_reads_and_its_check_stops_it_copying_a_kept_sites_training(
        self,
    ):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The settle's batch has read dock's training when, before it looks for a departure, the previous owner leaves
        # the team and trains dock on their own.
        taken, departures = state_move._kept_sites_taken, []

        def leaving_before_the_check(r, move, finishing):
            if not finishing and not departures:
                departures.append(move.from_user_left_date)
                self.leave(self.owner)
                trained = self.client_for(self.owner).post(
                    "/classifier/save", {"feed_id": dock.pk, "like_title": "schedule"}
                )
                self.assertEqual(trained.status_code, 200)
            return taken(r, move, finishing)

        with patch.object(state_move, "_kept_sites_taken", side_effect=leaving_before_the_check):
            self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(departures, [None])
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        # Nothing of dock is taken once the check finds the departure: neither what it read before, nor after.
        self.assertEqual(self.titles_trained(self.marta, dock), [])
        self.assertEqual(
            self.titles_trained(self.owner, dock), [(dock.pk, "ferry", 1, ""), (dock.pk, "schedule", 1, "")]
        )

    def test_a_departure_just_after_a_settle_batch_checks_copies_what_it_read_before_and_nothing_written_after(
        self,
    ):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The settle's batch finds no departure, and before it copies, the previous owner leaves the team, turns the
        # team's like of ferry on their copy of dock into a dislike and adds a like of their own.
        taken, answers = state_move._kept_sites_taken, []

        def leaving_after_the_check(r, move, finishing):
            answer = taken(r, move, finishing)
            if not finishing and not answers:
                answers.append(answer)
                self.leave(self.owner)
                trained = self.client_for(self.owner).post(
                    "/classifier/save",
                    {"feed_id": dock.pk, "dislike_title": "ferry", "like_title": "schedule"},
                )
                self.assertEqual(trained.status_code, 200)
            return answer

        with patch.object(state_move, "_kept_sites_taken", side_effect=leaving_after_the_check):
            self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(answers, [True])
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        # The team has dock's training as the batch read it, before the departure, and nothing written after it.
        self.assertEqual(self.titles_trained(self.marta, dock), [(dock.pk, "ferry", 1, "")])
        self.assertEqual(
            self.titles_trained(self.owner, dock), [(dock.pk, "ferry", -1, ""), (dock.pk, "schedule", 1, "")]
        )

    def late_read_carried(self, dock, landing):
        """A read of Ferry landing written late to the previous account's dock, then the rest of the move: the team
        has it."""
        RUserStory.mark_read(self.rosa.pk, dock.pk, landing.story_hash, read_user_id=self.owner.pk)
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))
        self.assertEqual(self.read_set(self.marta, dock), {landing.story_hash})

    def test_a_refused_removal_or_lapse_of_the_previous_owner_leaves_no_mark_and_their_kept_sites_still_move(
        self,
    ):
        dock, landing = self.kept_dock()
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        # marta, the owner now, may remove a manager, but not the previous owner while their account holds the team's
        # state; and the team, a comp, has not lapsed.
        refused = self.post(self.marta, "remove_member", team_id=self.team.pk, user_id=self.owner.pk)
        self.assertEqual(refused.get("reason"), "team_moving")
        deactivate_team(Team.objects.get(pk=self.team.pk), lapsed_at=datetime.datetime.now())
        self.assertEqual(Team.objects.get(pk=self.team.pk).status, Team.STATUS_ACTIVE)
        self.assertEqual(self.r.exists(state_move._left_key(self.team.pk)), 0)
        with patch.object(state_move, "_move_folder_state", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)

        self.late_read_carried(dock, landing)

    def test_a_refused_leave_of_the_previous_owner_leaves_no_mark_and_their_kept_sites_still_move(self):
        dock, landing = self.kept_dock()
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        # The previous owner may not leave while their account holds the team's state.
        refused = self.post(self.owner, "leave", team_id=self.team.pk)
        self.assertEqual(refused.get("reason"), "team_moving")
        self.assertEqual(self.r.exists(state_move._left_key(self.team.pk)), 0)
        with patch.object(state_move, "_move_folder_state", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)

        self.late_read_carried(dock, landing)

    def test_a_removal_of_the_previous_owner_is_marked_before_it_commits_and_one_that_rolls_back_is_not(self):
        self.hand_over_and_flip()
        # A removal whose activity can't be written ends nothing: its transaction rolls back.
        seats = TeamMember.objects.filter(team=self.team)
        with patch.object(TeamActivity, "log", side_effect=RuntimeError("the database went away")):
            with self.assertRaises(RuntimeError):
                Team.objects.get(pk=self.team.pk).remove_member(
                    seats.get(user=self.marta), seats.get(user=self.owner)
                )
        self.assertEqual(self.r.exists(state_move._left_key(self.team.pk)), 0)
        self.assertIsNone(TeamStateMove.objects.get(team=self.team).from_user_left_date)
        self.assertTrue(
            TeamMember.objects.filter(
                team=self.team, user=self.owner, status=TeamMember.STATUS_ACTIVE
            ).exists()
        )

        # One that goes through has its mark set by the time the seat ends, before the commit.
        seat_ended, marked = lifecycle.seat_ended, []

        def seeing_the_mark(member):
            marked.append(self.r.exists(state_move._left_key(self.team.pk)))
            seat_ended(member)

        with patch.object(lifecycle, "seat_ended", side_effect=seeing_the_mark):
            removed = self.post(self.marta, "remove_member", team_id=self.team.pk, user_id=self.owner.pk)
        self.assertEqual(removed["code"], 1, removed)
        self.assertEqual(marked, [1])
        self.assertIsNotNone(TeamStateMove.objects.get(team=self.team).from_user_left_date)

    def test_a_previous_owner_who_left_before_the_settle_keeps_their_own_folder_and_the_team_gets_its_own(
        self,
    ):
        # The team's folder training of City Hall, made an hour before the hand over.
        an_hour_ago = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)
        MClassifierTitle.objects.create(
            id=ObjectId.from_datetime(an_hour_ago),
            user_id=self.owner.pk,
            feed_id=0,
            social_user_id=0,
            title="harbormaster",
            score=1,
            scope="folder",
            folder_name=CITY_HALL,
        )
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # Before the settle's folder pass, the previous owner leaves, then makes a folder of their own with the title
        # the team's top level folder had in their feed list, and trains it.
        self.leave(self.owner)
        self.own_folders(
            self.owner, [{"Desk": [self.weather.pk, self.pier.pk]}, {"Harbor Dispatch": [self.weather.pk]}]
        )
        self.train_folder(self.owner, "Harbor Dispatch", "regatta")
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        team_titles = [(title, folder) for _, title, _, folder in self.titles_trained(self.marta)]
        self.assertIn(("harbormaster", CITY_HALL), team_titles)
        self.assertNotIn("regatta", [title for title, _ in team_titles])
        self.assertIn((0, "regatta", 1, "Harbor Dispatch"), self.titles_trained(self.owner))

    def folder_state(self, user):
        """(folder training, folder auto mark read) an account holds."""
        return (
            sorted(
                (rule.title, rule.score, rule.folder_name)
                for rule in MClassifierTitle.objects(user_id=user.pk, scope="folder")
            ),
            sorted(
                (setting.folder_title, setting.auto_mark_read_days)
                for setting in MFolderAutoMarkRead.objects(user_id=user.pk)
            ),
        )

    def test_a_previous_owner_who_left_and_renamed_a_folder_of_their_own_to_the_teams_title_keeps_its_training(
        self,
    ):
        # The previous owner has long trained their own Desk.
        self.train_folder(self.owner, "Desk", "lighthouse")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        # After the settle, a request under way at the flip trains City Hall for the team on the previous account.
        self.train_folder(self.owner, CITY_HALL, "ferry schedule")
        # The previous owner leaves, and renames Desk to the title the team's top level folder had in their feed list.
        self.leave(self.owner)
        renamed = self.reader_post(
            self.owner,
            "rename_folder",
            folder_to_rename="Desk",
            new_folder_name="Harbor Dispatch",
            in_folder="",
        )
        self.assertEqual(renamed["code"], 1, renamed)
        self.assertIn(("lighthouse", 1, "Harbor Dispatch"), self.folder_state(self.owner)[0])
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            self.folder_state(self.marta),
            ([("budget", 1, CITY_HALL), ("ferry schedule", 1, CITY_HALL)], [(CITY_HALL, 4)]),
        )
        self.assertEqual(self.folder_state(self.owner), ([("lighthouse", 1, "Harbor Dispatch")], []))

    def test_a_teams_folder_rule_made_in_the_second_of_the_previous_owners_departure_reaches_the_new_owner(
        self,
    ):
        # A teammate trains City Hall for the team at the start of a second, the team is handed over, and the previous
        # owner leaves before the settle, their departure recorded later in that same second.
        second = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        MClassifierTitle.objects.create(
            id=ObjectId.from_datetime(second),
            user_id=self.owner.pk,
            feed_id=0,
            social_user_id=0,
            title="pilot boats",
            score=1,
            scope="folder",
            folder_name=CITY_HALL,
        )
        self.hand_over_and_flip()
        self.leave(self.owner)
        departed = (second + datetime.timedelta(milliseconds=500)).astimezone().replace(tzinfo=None)
        TeamStateMove.objects.filter(team=self.team).update(from_user_left_date=departed)

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            self.folder_state(self.marta),
            ([("budget", 1, CITY_HALL), ("pilot boats", 1, CITY_HALL)], [(CITY_HALL, 4)]),
        )
        self.assertEqual(self.folder_state(self.owner), ([], []))

    def test_a_previous_owner_who_left_and_trains_a_folder_of_their_own_like_the_teams_keeps_what_they_set(
        self,
    ):
        self.train_folder(self.owner, CITY_HALL, "harbormaster")
        self.hand_over_and_flip()
        # Before the settle, the previous owner leaves, makes a folder of their own at the place City Hall had in their
        # feed list, dislikes budget and stops liking harbormaster there, and has it marked read after 30 days.
        self.leave(self.owner)
        Profile.objects.filter(user=self.owner).update(is_archive=True)
        self.own_folders(
            self.owner,
            [
                {"Desk": [self.weather.pk, self.pier.pk]},
                {"Harbor Dispatch": [{"City Hall": [self.weather.pk]}]},
            ],
        )
        trained = self.client_for(self.owner).post(
            "/classifier/save",
            {
                "feed_id": self.weather.pk,
                "scope": "folder",
                "folder_name": CITY_HALL,
                "dislike_title": "budget",
                "remove_like_title": "harbormaster",
            },
        )
        self.assertEqual(trained.status_code, 200)
        aged = self.reader_post(
            self.owner, "save_folder_auto_mark_read", folder_title=CITY_HALL, auto_mark_read_days=30
        )
        self.assertEqual(aged["code"], 1, aged)

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        # The team has City Hall as it taught it, and the previous owner their own folder as they set it.
        self.assertEqual(
            self.folder_state(self.marta),
            ([("budget", 1, CITY_HALL), ("harbormaster", 1, CITY_HALL)], [(CITY_HALL, 4)]),
        )
        self.assertEqual(self.folder_state(self.owner), ([("budget", -1, CITY_HALL)], [(CITY_HALL, 30)]))

    def test_a_removal_of_the_previous_owner_that_rolls_back_takes_its_capture_away_with_its_mark(self):
        self.hand_over_and_flip()
        # A removal whose activity can't be written, once the team's folder state is captured, ends nothing.
        captured = []

        def failing_log(*args, **kwargs):
            captured.append(self.r.hlen(state_move._captured_key(self.team.pk)))
            raise RuntimeError("the database went away")

        seats = TeamMember.objects.filter(team=self.team)
        with patch.object(TeamActivity, "log", side_effect=failing_log):
            with self.assertRaises(RuntimeError):
                Team.objects.get(pk=self.team.pk).remove_member(
                    seats.get(user=self.marta), seats.get(user=self.owner)
                )

        # It had captured City Hall's training and setting with its token, and they went with the rollback.
        self.assertEqual(captured, [3])
        self.assertEqual(
            self.r.exists(state_move._left_key(self.team.pk), state_move._captured_key(self.team.pk)), 0
        )

    def test_a_capture_with_no_departure_recorded_behind_it_is_never_acted_on(self):
        self.hand_over_and_flip()
        # A seat's end sets its mark and captures the team's folder state, and its process dies before it commits.
        with state_move.previous_owner_leaving(self.team.pk, self.owner.pk) as mark_leaving:
            mark_leaving()
        self.assertEqual(self.r.hlen(state_move._captured_key(self.team.pk)), 3)
        # Once the mark has lapsed, a request under way at the flip trains City Hall for the team on the previous
        # account.
        self.r.delete(state_move._left_key(self.team.pk))
        self.train_folder(self.owner, CITY_HALL, "pilot boats")

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            self.folder_state(self.marta),
            ([("budget", 1, CITY_HALL), ("pilot boats", 1, CITY_HALL)], [(CITY_HALL, 4)]),
        )
        self.assertEqual(self.folder_state(self.owner), ([], []))
        self.assertEqual(self.r.exists(state_move._captured_key(self.team.pk)), 0)

    def test_a_folder_pass_over_a_capture_that_stops_between_pages_moves_each_document_once(self):
        self.patch(state_move, "FOLDER_CAPTURE_PAGE_SIZE", new=1)
        for title in ("pilot boats", "harbormaster", "tide tables"):
            self.train_folder(self.owner, CITY_HALL, title)
        self.hand_over_and_flip()
        self.leave(self.owner)
        team_rules, team_settings = self.folder_state(self.owner)
        # The settle's pass over the captured folder state stops as its second page begins.
        locks, pages = state_move._classifier_locks, []

        def stopping_on_the_second_page(*user_ids):
            pages.append(user_ids)
            if len(pages) == 2:
                raise RuntimeError("the worker stopped")
            return locks(*user_ids)

        with patch.object(state_move, "_classifier_locks", side_effect=stopping_on_the_second_page):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        moved_rules, moved_settings = self.folder_state(self.marta)
        self.assertTrue(moved_rules or moved_settings)
        self.assertLess(len(moved_rules) + len(moved_settings), len(team_rules) + len(team_settings))
        # The team removes what reached the new account, and the move goes on.
        MClassifierTitle.objects(user_id=self.marta.pk, scope="folder").delete()
        MFolderAutoMarkRead.objects(user_id=self.marta.pk).delete()

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            self.folder_state(self.marta),
            (
                sorted(set(team_rules) - set(moved_rules)),
                sorted(set(team_settings) - set(moved_settings)),
            ),
        )
        self.assertEqual(self.folder_state(self.owner), ([], []))

    def test_a_folder_pass_that_stops_once_a_page_of_training_has_moved_still_has_that_training_read(self):
        self.patch(state_move, "FOLDER_CAPTURE_PAGE_SIZE", new=1)
        # Besides City Hall's training and setting, the team has its top level folder marked read after 7 days, so the
        # capture at the previous owner's departure is several pages, one of them training.
        MFolderAutoMarkRead.save_folder_setting(self.owner.pk, "Harbor Dispatch", 7)
        self.hand_over_and_flip()
        self.leave(self.owner)
        self.assertFalse(Profile.objects.get(user=self.marta).has_scoped_classifiers)
        # The settle's pass over the capture stops just after the page holding the training leaves it.
        captured_key, hdel = state_move._captured_key(self.team.pk), redis.Redis.hdel

        def stopping_once_training_has_left(client, name, *keys):
            removed = hdel(client, name, *keys)
            if name == captured_key and any(key.startswith("MClassifierTitle:") for key in keys):
                raise RuntimeError("the worker stopped")
            return removed

        with patch.object(redis.Redis, "hdel", new=stopping_once_training_has_left):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        self.assertIn(("budget", 1, CITY_HALL), self.folder_state(self.marta)[0])
        self.assertFalse(Profile.objects.get(user=self.marta).has_scoped_classifiers)

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        # A teammate reading City Hall has Budget hearing scored by the team's folder rule, the new account being
        # marked as holding folder training.
        self.assertEqual(self.view(self.rosa)["stories"]["Budget hearing"][1], 1)
        self.assertTrue(Profile.objects.get(user=self.marta).has_scoped_classifiers)

    def settle_meeting_a_departure_under_way(self, dock):
        """The settle's batch that holds dock meets the mark of a departure set after it began, and waits where it
        was, having copied nothing of dock."""
        taken, marked = state_move._kept_sites_taken, []

        def a_departure_under_way(r, move, finishing):
            if not finishing and not marked:
                marked.append(True)
                r.set(state_move._left_key(self.team.pk), "under way", ex=state_move.LEAVING_MARK_KEPT)
            return taken(r, move, finishing)

        with patch.object(state_move, "_kept_sites_taken", side_effect=a_departure_under_way):
            self.assertFalse(self.committed(run_state_move, self.team.pk))
        move = TeamStateMove.objects.get(team=self.team)
        self.assertEqual((marked, move.phase, move.cursor), ([True], TeamStateMove.PHASE_SETTLE, None))
        self.assertEqual(self.titles_trained(self.marta, dock), [])

    def test_a_kept_sites_batch_that_met_a_departure_which_rolled_back_copies_its_training_when_done_again(
        self,
    ):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        self.settle_meeting_a_departure_under_way(dock)

        # The departure rolls back, and its mark goes with it.
        self.r.delete(state_move._left_key(self.team.pk))
        self.assertFalse(self.committed(run_state_move, self.team.pk))

        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)
        self.assertEqual(self.titles_trained(self.marta, dock), [(dock.pk, "ferry", 1, "")])

    def test_a_kept_sites_batch_that_met_a_departure_which_committed_never_copies_its_training(self):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        self.settle_meeting_a_departure_under_way(dock)

        # The departure commits.
        self.leave(self.owner)
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.titles_trained(self.marta, dock), [])
        self.assertEqual(self.titles_trained(self.owner, dock), [(dock.pk, "ferry", 1, "")])

    def test_a_seat_end_that_fails_where_its_mark_cannot_be_taken_away_reports_its_own_error(self):
        dock, _ = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()

        def redis_away(*args, **kwargs):
            raise redis.exceptions.ConnectionError("Redis is away")

        # A removal of the previous owner fails after its mark is set, and Redis is away when the mark is to go.
        seats = TeamMember.objects.filter(team=self.team)
        with patch.object(TeamActivity, "log", side_effect=RuntimeError("the database went away")):
            with patch.object(redis.Redis, "register_script", return_value=redis_away):
                with self.assertRaisesRegex(RuntimeError, "the database went away"):
                    Team.objects.get(pk=self.team.pk).remove_member(
                        seats.get(user=self.marta), seats.get(user=self.owner)
                    )
        self.assertEqual(self.r.exists(state_move._left_key(self.team.pk)), 1)
        self.assertIsNone(TeamStateMove.objects.get(team=self.team).from_user_left_date)

        # The move waits on the mark left behind, and goes on once it has lapsed.
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_SETTLE)
        self.assertEqual(self.titles_trained(self.marta, dock), [])
        self.r.delete(state_move._left_key(self.team.pk))
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(self.titles_trained(self.marta, dock), [(dock.pk, "ferry", 1, "")])

    def test_a_mark_with_no_departure_behind_it_is_waited_on_and_never_acted_on(self):
        dock, landing = self.kept_dock()
        self.title_rule(self.owner, dock, "ferry")
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # A mark is set, as by a seat's end whose process died before it committed.
        self.r.set(state_move._left_key(self.team.pk), "lost", ex=state_move.LEAVING_MARK_KEPT)
        waiting = self.patch(MoveTeamState, "apply_async")

        self.assertFalse(self.committed(run_state_move, self.team.pk))

        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_SETTLE)
        self.assertEqual(self.titles_trained(self.marta, dock), [])
        self.assertEqual(waiting.call_args.kwargs["countdown"], state_move.DEPARTURE_WAIT)
        # Once the mark has lapsed the move goes on as one nobody left.
        self.r.delete(state_move._left_key(self.team.pk))
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(self.titles_trained(self.marta, dock), [(dock.pk, "ferry", 1, "")])
        self.late_read_carried(dock, landing)

    def test_a_previous_owner_leaving_while_a_catch_up_batch_is_under_way_is_seen_by_its_scripts(self):
        dock, landing = self.kept_dock()
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        # The settle has read the move, and finds no departure on it, when the previous owner leaves the team and
        # reads Ferry landing on their own copy of dock, just before the settle's scripts reach Redis.
        site_pipeline, departures = state_move._site_pipeline, []

        def leaving_before_the_scripts(r):
            pipeline = site_pipeline(r)
            execute = pipeline.execute

            def execute_after_leaving(*args, **kwargs):
                if not departures:
                    departures.append(TeamStateMove.objects.get(team=self.team).from_user_left_date)
                    self.leave(self.owner)
                    self.mark_read(self.owner, landing)
                return execute(*args, **kwargs)

            pipeline.execute = execute_after_leaving
            return pipeline

        with patch.object(state_move, "_site_pipeline", side_effect=leaving_before_the_scripts):
            self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(departures, [None])
        self.assertEqual(self.read_set(self.marta, dock), set())

        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.read_set(self.marta, dock), set())
        self.assertEqual(self.read_set(self.owner, dock), {landing.story_hash})
        self.assertEqual(self.site_states(self.rosa, dock), {"Ferry landing": 0})
        self.assertEqual(self.r.exists(state_move._left_key(self.team.pk)), 0)

    def finish_meeting_a_departure_under_way(self, dock, landing):
        """The settle done and a read of Ferry landing written late to the previous account's dock, the finish's batch
        that holds dock meets the mark of a departure set as its scripts go to Redis, and waits where it was, with
        nothing of dock carried and its snapshot kept."""
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.hand_over_and_flip()
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        RUserStory.mark_read(self.rosa.pk, dock.pk, landing.story_hash, read_user_id=self.owner.pk)
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        site_pipeline, marked = state_move._site_pipeline, []

        def a_departure_under_way(r):
            pipeline = site_pipeline(r)
            execute = pipeline.execute

            def execute_once_marked(*args, **kwargs):
                if not marked:
                    marked.append(True)
                    r.set(state_move._left_key(self.team.pk), "under way", ex=state_move.LEAVING_MARK_KEPT)
                return execute(*args, **kwargs)

            pipeline.execute = execute_once_marked
            return pipeline

        with patch.object(state_move, "_site_pipeline", side_effect=a_departure_under_way):
            self.assertFalse(self.committed(run_state_move, self.team.pk))
        move = TeamStateMove.objects.get(team=self.team)
        self.assertEqual((marked, move.phase, move.cursor), ([True], TeamStateMove.PHASE_FINISH, None))
        self.assertEqual(self.read_set(self.marta, dock), set())
        self.assertEqual(self.r.exists(state_move._snapshot_keys(self.team.pk, dock.pk)[0]), 1)

    def test_a_finish_batch_that_met_a_departure_which_rolled_back_carries_a_kept_sites_late_read_when_done_again(
        self,
    ):
        dock, landing = self.kept_dock()
        self.finish_meeting_a_departure_under_way(dock, landing)

        # The departure rolls back, and its mark goes with it.
        self.r.delete(state_move._left_key(self.team.pk))
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.read_set(self.marta, dock), {landing.story_hash})
        self.assertEqual(self.r.exists(*state_move._snapshot_keys(self.team.pk, dock.pk)), 0)

    def test_a_finish_batch_that_met_a_departure_which_committed_leaves_the_kept_site_as_it_is(self):
        dock, landing = self.kept_dock()
        self.finish_meeting_a_departure_under_way(dock, landing)

        # The departure commits.
        self.leave(self.owner)
        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(self.read_set(self.marta, dock), set())
        self.assertEqual(self.read_set(self.owner, dock), {landing.story_hash})
        self.assertEqual(self.r.exists(*state_move._snapshot_keys(self.team.pk, dock.pk)), 0)

    def test_a_move_that_keeps_moving_for_days_has_its_first_snapshots_kept(self):
        self.hand_over_and_flip()
        # The move began four days ago and its last batch has just moved on, and every snapshot is near the end of
        # its time, as the first sites' are when no pass has come back to them since the copy.
        snapshots = [
            key
            for feed in (self.city, self.harbor, self.rival, self.pier)
            for key in state_move._snapshot_keys(self.team.pk, feed.pk)
            if self.r.exists(key)
        ]
        self.assertEqual(len(snapshots), 5)
        for key in snapshots:
            self.r.expire(key, 60)
        TeamStateMove.objects.filter(team=self.team).update(
            created_date=datetime.datetime.now() - datetime.timedelta(days=4),
            progress_date=datetime.datetime.now(),
        )

        with patch.object(MoveTeamState, "delay"):
            self.committed(TeamProGrants)

        self.assertEqual([key for key in snapshots if self.r.ttl(key) < state_move.SNAPSHOT_KEPT - 3600], [])

    def test_a_previous_owner_who_left_before_the_teams_saves_moved_deletes_only_their_own_in_bulk(self):
        # The owner saves Storm watch on a site of their own, and Budget hearing for the team.
        self.save_story(self.owner, self.storm)
        self.save_story(self.owner, self.hearing)
        team_saves = sorted(
            (save.story_title, save.saved_by)
            for save in MStarredStory.objects(user_id=self.owner.pk, team_id=self.team.pk)
        )
        self.assertEqual(
            team_saves,
            [
                ("Budget hearing", self.owner.pk),
                ("Council vote", self.rosa.pk),
                ("Harbor fair", self.tomas.pk),
            ],
        )
        self.hand_over_and_flip()
        # The team's saves are still on the previous owner's account, waiting for the settle, and they leave the team.
        self.assertEqual(self.post(self.owner, "leave", team_id=self.team.pk)["code"], 1)
        self.assertFalse(
            TeamMember.objects.filter(
                team=self.team, user=self.owner, status=TeamMember.STATUS_ACTIVE
            ).exists()
        )

        client = self.client_for(self.owner)
        counted = json.decode(client.post("/profile/count_starred_stories").content)
        deleted = json.decode(client.post("/profile/delete_starred_stories").content)

        self.assertEqual((counted["count"], deleted["stories_deleted"]), (1, 1))
        self.assertEqual(MStarredStory.objects(story_hash=self.storm.story_hash, user_id__ne=0).count(), 0)
        self.assertEqual(
            sorted(
                (save.story_title, save.saved_by)
                for save in MStarredStory.objects(user_id=self.owner.pk, team_id=self.team.pk)
            ),
            team_saves,
        )
        # The answer counts what the account holds and lists until the move carries the team's saves away.
        self.assertEqual(self.saved(self.owner), ["Budget hearing", "Council vote", "Harbor fair"])
        self.assertEqual(deleted["starred_count"], 3)

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            sorted(
                (save.story_title, save.user_id, save.team_id, save.saved_by)
                for save in MStarredStory.objects(
                    story_hash__in=[self.vote.story_hash, self.fair.story_hash, self.hearing.story_hash],
                    user_id__ne=0,
                )
            ),
            sorted(
                [
                    ("Budget hearing", self.marta.pk, self.team.pk, self.owner.pk),
                    ("Council vote", self.marta.pk, self.team.pk, self.rosa.pk),
                    # The team's save of the story marta had saved on her own goes to tomas, who saved it.
                    ("Harbor fair", self.tomas.pk, None, self.tomas.pk),
                    ("Harbor fair", self.marta.pk, None, None),
                ]
            ),
        )
        self.assertEqual(self.saved(self.owner), [])
        self.assertEqual(self.reader_get(self.owner, "feeds")["starred_count"], 0)
        self.assertEqual(self.saved(self.rosa), ["Budget hearing", "Council vote"])

    def test_the_copy_before_the_switch_goes_a_batch_at_a_time_and_a_read_made_after_its_batch_arrives(self):
        before = self.view(self.rosa)
        self.patch(state_move, "MOVE_BATCH_SIZE", new=2)
        copy_sha = hashlib.sha1(state_move.COPY_SITE.encode("utf-8")).hexdigest()
        scripts_sent = []
        execute = redis.client.Pipeline.execute

        def counting(pipeline, *args, **kwargs):
            shas = [command[1] for command, _ in pipeline.command_stack if command[0] == "EVALSHA"]
            if shas:
                scripts_sent.append((shas.count(copy_sha), len(shas)))
            return execute(pipeline, *args, **kwargs)

        self.patch(redis.client.Pipeline, "execute", new=counting)
        advance, stops = state_move._advance, []

        def stop_after_the_first_copy(move, sites, done, next_phase):
            advance(move, sites, done, next_phase)
            if move.phase == TeamStateMove.PHASE_COPY and not stops:
                stops.append(sites)
                raise RuntimeError("the worker stopped between two batches")

        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        with patch.object(state_move, "_advance", side_effect=stop_after_the_first_copy):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        self.assertEqual(stops, [[self.city.pk, self.harbor.pk]])
        # Read on the previous account, which still holds the team, after City Hall's batch was copied.
        self.mark_read(self.rosa, self.hearing)
        self.assertIn(self.hearing.story_hash, self.read_set(self.owner, self.city))

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        # Four sites copied in two round trips of two, and no round trip of the move carried more than a batch.
        self.assertEqual([copies for copies, _ in scripts_sent if copies], [2, 2])
        self.assertLessEqual(max(sent for _, sent in scripts_sent), 2)
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(
            self.read_set(self.marta, self.city), {self.vote.story_hash, self.hearing.story_hash}
        )
        self.assertEqual(self.read_set(self.owner, self.city), set())
        # As before, but for Budget hearing, read now, and so no longer counted unread on City Hall.
        before["stories"]["Budget hearing"] = (1, before["stories"]["Budget hearing"][1])
        title, positive, neutral, negative, active, notified = before["feeds"][self.city.pk]
        before["feeds"][self.city.pk] = (title, positive - 1, neutral, negative, active, notified)
        self.assertEqual(self.view(self.rosa), before)
        self.assertEqual(self.snapshots_left(), 0)

    def test_the_teams_sites_stay_as_handed_over_until_the_move_is_done_and_a_site_added_after_starts_afresh(
        self,
    ):
        dock = self.site("dock")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.pier.pk, dock.pk]}])
        landing = self.story(dock, "Ferry landing", days_ago=1)
        self.story(dock, "Dock hours", days_ago=2)
        self.title_rule(self.owner, dock, "landing")
        RUserStory.mark_read(self.owner.pk, dock.pk, landing.story_hash)
        self.save(self.owner, landing)
        own = (
            self.titles_trained(self.owner, dock),
            self.read_set(self.owner, dock),
            [(save.user_id, save.team_id) for save in MStarredStory.objects(story_hash=landing.story_hash)],
        )
        self.hand_over_and_flip()

        added = self.post(
            self.owner, "folders/add_site", team_id=self.team.pk, folder_id=self.city_hall.pk, feed_id=dock.pk
        )
        removed = self.post(self.marta, "folders/remove_site", team_id=self.team.pk, feed_id=self.harbor.pk)
        for answer in (added, removed):
            self.assertEqual(answer.get("reason"), "team_moving")
            self.assertIn("moving to its new owner's account", answer["message"])
        self.committed(run_state_move, self.team.pk)
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertIsNone(
            add_team_site(TeamMember.objects.get(team=self.team, user=self.owner), self.city_hall, dock)
        )

        self.assertEqual(
            (
                self.titles_trained(self.owner, dock),
                self.read_set(self.owner, dock),
                [
                    (save.user_id, save.team_id)
                    for save in MStarredStory.objects(story_hash=landing.story_hash)
                ],
            ),
            own,
        )
        self.assertEqual(
            self.own_folders_of(self.owner), [{"Desk": [self.weather.pk, self.pier.pk, dock.pk]}]
        )
        team_dock = self.sub(self.marta, dock)
        self.assertEqual((team_dock.active, team_dock.needs_unread_recalc), (True, True))
        self.assertEqual(
            (self.read_set(self.marta, dock), self.titles_trained(self.marta, dock)), (set(), [])
        )
        self.assertEqual(self.site_states(self.rosa, dock), {"Ferry landing": 0, "Dock hours": 0})
        self.assertIn(self.harbor.pk, self.held(self.marta))


class OwnReadingMixin(TransferMixin):
    """apps/team/test_state_move.py: Harbor Dispatch as TransferMixin has it, City Hall shared and pier the owner's
    kept site, with a read receipts folder, Receipts (port and tides), and a personal one, Personal (schools), that
    everyone sees. The owner read Port fees, School lunch and Low tide for the team while the folders were shared, so
    when they were switched marta, rosa and tomas each started a read state of their own of the three sites with those
    read. Since then the owner read Port closes for the team, marta read Port opens and School board on her own and
    marked Port fees unread, and rosa read Port opens. marta's own read state of tides hasn't started: she reads the
    team's there, as before the settle reaches someone."""

    def setUp(self):
        super().setUp()
        self.port, self.tides, self.schools = (self.site(name) for name in ("port", "tides", "schools"))
        self.receipts = self.team_folder("Receipts", feeds=[self.port, self.tides])
        self.personal = self.team_folder("Personal", feeds=[self.schools])
        self.opens = self.story(self.port, "Port opens", days_ago=1)
        self.closes = self.story(self.port, "Port closes", days_ago=2)
        self.fees = self.story(self.port, "Port fees", days_ago=3)
        self.high = self.story(self.tides, "High tide", days_ago=1)
        self.low = self.story(self.tides, "Low tide", days_ago=2)
        self.board = self.story(self.schools, "School board", days_ago=1)
        self.lunch = self.story(self.schools, "School lunch", days_ago=2)
        self.mark_read(self.owner, self.fees, self.lunch, self.low)
        self.set_read_mode(self.receipts, TeamFolder.MODE_RECEIPTS)
        self.set_read_mode(self.personal, TeamFolder.MODE_PERSONAL)
        self.mark_read(self.owner, self.closes)
        self.mark_read(self.marta, self.opens, self.board)
        unread = self.reader_post(self.marta, "mark_story_hash_as_unread", story_hash=self.fees.story_hash)
        self.assertEqual(unread["code"], 1, unread)
        self.mark_read(self.rosa, self.opens)
        TeamReadRow.objects.filter(user=self.marta, feed=self.tides).delete()
        UserSubscription.objects.filter(user=self.marta, feed=self.tides).delete()
        self.r.delete("RS:%s:%s" % (self.marta.pk, self.tides.pk))

    def set_read_mode(self, folder, read_mode):
        answer = self.team_post(self.owner, "folders/read_mode", folder_id=folder.pk, read_mode=read_mode)
        self.assertEqual(answer["code"], 1, answer)

    def own_reads(self):
        """{(username, site title)} of every own read state of a team site."""
        return {
            (row.user.username, row.feed.feed_title)
            for row in TeamReadRow.objects.filter(team=self.team).select_related("user", "feed")
        }

    def reading(self, user):
        """{site title: {story title: read status}} of what this person reads of port, tides and schools."""
        return {
            feed.feed_title: self.site_states(user, feed) for feed in (self.port, self.tides, self.schools)
        }

    def counts(self, user):
        listed = self.feed_list(user)["feeds"]
        return {feed.feed_title: listed[str(feed.pk)]["nt"] for feed in (self.port, self.tides, self.schools)}

    def scored_by_the_fetcher(self, feed):
        """The accounts whose subscription to feed the fetcher scores, as its query picks them."""
        from utils.feed_fetcher import FeedFetcherWorker

        counted = []
        with patch.object(
            FeedFetcherWorker,
            "calculate_feed_scores_with_stories",
            side_effect=lambda subs, stories, stories_cutoff=None: counted.extend(subs),
        ):
            FeedFetcherWorker({"compute_scores": True, "verbose": 0}).count_unreads_for_subscribers(feed)
        return sorted(sub.user_id for sub in counted)

    def receipts_of(self, user, feed):
        """{story title: [who read it]} as a story list tells user, or None where it names nobody."""
        stories = self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"]
        return {
            story["story_title"]: (
                [reader for reader, _ in story["team_reads"]] if "team_reads" in story else None
            )
            for story in stories
        }


class Test_TeamStateMoveOwnReading(OwnReadingMixin, TestCase):
    """A hand over of a team with read receipts and personal folders: nobody's reading changes."""

    maxDiff = None

    def test_a_hand_over_keeps_everyones_reading_and_makes_the_new_owners_own_the_teams(self):
        before = {user.username: self.reading(user) for user in (self.owner, self.marta, self.rosa)}

        self.hand_over()

        after = {user.username: self.reading(user) for user in (self.owner, self.marta, self.rosa)}
        self.assertEqual(after, before)
        self.assertEqual(after["marta"]["port"], {"Port opens": 1, "Port closes": 0, "Port fees": 0})
        self.assertEqual(after["owner"]["port"], {"Port opens": 0, "Port closes": 1, "Port fees": 1})
        self.assertEqual(after["marta"]["tides"], {"High tide": 0, "Low tide": 1})
        self.assertEqual(
            {user.username: self.counts(user) for user in (self.owner, self.marta, self.rosa)},
            {
                "owner": {"port": 1, "tides": 1, "schools": 1},
                "marta": {"port": 2, "tides": 1, "schools": 0},
                "rosa": {"port": 1, "tides": 1, "schools": 1},
            },
        )
        # The new owner holds the team's sites and keeps no read state of their own; the previous owner keeps theirs.
        self.assertEqual(
            self.own_reads(),
            {(user, site) for user in ("owner", "rosa", "tomas") for site in ("port", "tides", "schools")},
        )
        for feed in (self.port, self.tides, self.schools):
            with self.subTest(site=feed.feed_title):
                self.assertEqual(self.scored_by_the_fetcher(feed), [self.marta.pk])
        # Read receipts still name who read each story, and the personal folder names nobody.
        self.assertEqual(
            self.receipts_of(self.rosa, self.port),
            {
                "Port opens": [self.marta.pk, self.rosa.pk],
                "Port closes": [self.owner.pk],
                "Port fees": [self.owner.pk],
            },
        )
        self.assertEqual(set(self.receipts_of(self.rosa, self.schools).values()), {None})
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())

    def test_a_hand_over_stopped_after_each_phase_and_run_again_ends_as_one_that_never_stopped(self):
        before = {user.username: self.reading(user) for user in (self.owner, self.marta, self.rosa)}
        self.patch(state_move, "MOVE_BATCH_SIZE", new=2)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        advance, flip, finished = state_move._advance, state_move._flip, state_move._finished
        finishes = []

        def stop_after_commit(*args):
            advance(*args)
            raise RuntimeError("the worker stopped after a batch committed")

        def stop_after_the_flip(*args):
            flip(*args)
            raise RuntimeError("the worker stopped after the flip committed")

        def stop_once_finished(move):
            finishes.append(move.pk)
            if len(finishes) == 1:
                raise RuntimeError("the worker stopped before the move's record went")
            finished(move)

        restarts, read_before_the_flip = 0, []
        with patch.object(state_move, "_advance", side_effect=stop_after_commit), patch.object(
            state_move, "_flip", side_effect=stop_after_the_flip
        ), patch.object(state_move, "_finished", side_effect=stop_once_finished):
            while TeamStateMove.objects.filter(team=self.team).exists():
                restarts += 1
                self.assertLess(restarts, 100, "the move never finished")
                # Once the copy is done, the previous owner reads High tide for the team before the flip.
                if TeamStateMove.objects.get(team=self.team).phase == TeamStateMove.PHASE_FLIP:
                    if not read_before_the_flip:
                        read_before_the_flip.append(True)
                        self.mark_read(self.owner, self.high)
                try:
                    self.committed(run_state_move, self.team.pk)
                except RuntimeError:
                    continue
        self.assertGreater(restarts, 5)
        self.assertEqual(read_before_the_flip, [True])

        # The team's tides, which marta takes as it was, and the previous owner's own have High tide read.
        before["owner"]["tides"]["High tide"] = before["marta"]["tides"]["High tide"] = 1
        self.assertEqual(
            {user.username: self.reading(user) for user in (self.owner, self.marta, self.rosa)}, before
        )
        self.assertEqual(
            self.own_reads(),
            {(user, site) for user in ("owner", "rosa", "tomas") for site in ("port", "tides", "schools")},
        )

    def test_a_mark_the_previous_account_takes_for_the_team_after_the_catch_up_before_the_flip_reaches_the_team(
        self,
    ):
        catch_up, marked = state_move._catch_up_before_the_flip, []

        def marking_after_the_catch_up(r, move):
            catch_up(r, move)
            # The previous owner, who still holds the team's sites, reads High tide for the team before the flip.
            self.mark_read(self.owner, self.high)
            marked.append(True)

        with patch.object(state_move, "_catch_up_before_the_flip", side_effect=marking_after_the_catch_up):
            self.hand_over()

        self.assertEqual(marked, [True])
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        # The team's tides, which marta takes as it was, and the previous owner's own both have High tide read.
        self.assertEqual(self.site_states(self.marta, self.tides), {"High tide": 1, "Low tide": 1})
        self.assertEqual(self.site_states(self.owner, self.tides), {"High tide": 1, "Low tide": 1})

    def test_the_flips_last_step_catches_up_only_the_sites_whose_read_state_changed_since_the_catch_up_before_it(
        self,
    ):
        # Besides tides, the previous owner will read buoys and ferries on their own, and marta hasn't started either.
        buoys, ferries = self.site("buoys"), self.site("ferries")
        self.add_sites(self.receipts, buoys, ferries)
        TeamReadRow.objects.filter(user=self.marta, feed__in=[buoys, ferries]).delete()
        UserSubscription.objects.filter(user=self.marta, feed__in=[buoys, ferries]).delete()
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        flip, catch_up, before_the_flip = (
            state_move._flip,
            state_move._catch_up_until_the_flip,
            state_move._catch_up_before_the_flip,
        )
        flipping, compared, catch_ups = [], [], []

        def marking_after_the_second_catch_up(r, move):
            before_the_flip(r, move)
            catch_ups.append(True)
            if len(catch_ups) == 2:
                # The previous owner, holding the team's sites still, marks High tide for the team.
                self.mark_read(self.owner, self.high)

        def in_the_flip(*args):
            flipping.append(True)
            try:
                return flip(*args)
            finally:
                flipping.pop()

        def counting(r, move, sites):
            if flipping:
                compared.append(sorted(sites))
                if len(compared) == 1:
                    raise RuntimeError("the flip rolled back")
            return catch_up(r, move, sites)

        with patch.object(state_move, "_flip", side_effect=in_the_flip), patch.object(
            state_move, "_catch_up_until_the_flip", side_effect=counting
        ), patch.object(
            state_move, "_catch_up_before_the_flip", side_effect=marking_after_the_second_catch_up
        ):
            # Nothing reached the previous account since the catch up before the flip, and the flip rolls back.
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
            self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FLIP)
            # The flip runs again, and High tide is marked between its catch up before the flip and the flip.
            self.assertTrue(self.committed(run_state_move, self.team.pk))

        # The flip's last step caught up no site the first time, and tides alone the second.
        self.assertEqual(compared, [[], [self.tides.pk]])
        self.assertEqual(self.site_states(self.marta, self.tides), {"High tide": 1, "Low tide": 1})

    def test_a_read_and_an_unread_from_a_request_built_before_the_hand_over_reach_the_new_owner(self):
        # A request of the previous owner's reads which account holds the team's sites before the hand over begins.
        accounts = site_accounts(User.objects.get(pk=self.owner.pk))
        before_the_flip, catch_up = state_move._catch_up_before_the_flip, state_move._catch_up_until_the_flip
        flipping, compared = [], []

        def marking_after_the_catch_up(r, move):
            before_the_flip(r, move)
            # Between the catch up before the flip and the flip, that request reads High tide and marks Low tide
            # unread, which leaves as many stories read as before.
            RUserStory.mark_story_hashes_read(self.owner.pk, [self.high.story_hash], accounts=accounts)
            RUserStory.mark_story_hash_unread(self.owner, self.low.story_hash, accounts=accounts)

        def counting(r, move, sites):
            if flipping:
                compared.append(sorted(sites))
            return catch_up(r, move, sites)

        flip = state_move._flip

        def in_the_flip(*args):
            flipping.append(True)
            try:
                return flip(*args)
            finally:
                flipping.pop()

        with patch.object(
            state_move, "_catch_up_before_the_flip", side_effect=marking_after_the_catch_up
        ), patch.object(state_move, "_catch_up_until_the_flip", side_effect=counting), patch.object(
            state_move, "_flip", side_effect=in_the_flip
        ):
            self.hand_over()

        self.assertEqual(compared, [[self.tides.pk]])
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        # The team's tides, which marta takes, and the previous owner's own both have the read and the unread.
        self.assertEqual(self.site_states(self.marta, self.tides), {"High tide": 1, "Low tide": 0})
        self.assertEqual(self.site_states(self.owner, self.tides), {"High tide": 1, "Low tide": 0})

    def test_a_hand_over_keeps_the_moment_each_read_state_began_to_teach_with_the_read_state(self):
        # Personal leaves personal: everyone reads schools in read receipts from then on, and each read state of it
        # began to teach then.
        self.set_read_mode(self.personal, TeamFolder.MODE_RECEIPTS)

        def moments():
            return dict(
                TeamSiteTaught.objects.filter(team=self.team, feed=self.schools).values_list(
                    "user_id", "taught_since"
                )
            )

        self.assertEqual(set(moments()), {None, self.marta.pk, self.rosa.pk, self.tomas.pk})
        # The team's read state, the previous owner's reading, began to teach five days ago, marta's own three days
        # ago and rosa's four.
        for user, days in ((None, 5), (self.marta, 3), (self.rosa, 4)):
            TeamSiteTaught.objects.filter(team=self.team, feed=self.schools, user=user).update(
                taught_since=datetime.datetime.now() - datetime.timedelta(days=days)
            )
        Team.bump_folders_version(self.team.pk)
        before = moments()

        self.hand_over()

        # marta's own read state of schools is the team's now, and the previous owner's own is the team's of before.
        self.assertEqual(
            moments(),
            {
                None: before[self.marta.pk],
                self.owner.pk: before[None],
                self.rosa.pk: before[self.rosa.pk],
                self.tomas.pk: before[self.tomas.pk],
            },
        )
        # The team's site habits measure each reader from that moment, marta's reading under her account, which holds
        # the team's sites.
        since = team_taught_since(team_site_map(Team.objects.get(pk=self.team.pk)), self.marta.pk)
        self.assertEqual(
            {user_id: when for (user_id, feed_id), when in since.items() if feed_id == self.schools.pk},
            {
                self.marta.pk: int(time.mktime(before[self.marta.pk].timetuple())),
                self.owner.pk: int(time.mktime(before[None].timetuple())),
                self.rosa.pk: int(time.mktime(before[self.rosa.pk].timetuple())),
                self.tomas.pk: int(time.mktime(before[self.tomas.pk].timetuple())),
            },
        )

    def hand_over_and_flip(self):
        """The hand over, and a move that flips and stops before it settles anything."""
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        with patch.object(state_move, "_move_folder_state", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_SETTLE)

    def test_a_previous_owner_who_leaves_before_the_settle_takes_their_own_reading_and_gives_the_team_none(
        self,
    ):
        before = {user.username: self.reading(user) for user in (self.marta, self.rosa)}
        self.hand_over_and_flip()
        # From the flip on the fetcher scores the team's subscription on the new owner's account.
        self.assertEqual(self.scored_by_the_fetcher(self.port), [self.marta.pk])
        # After the flip the previous owner reads Port opens, High tide and School board on their own, then leaves.
        self.mark_read(self.owner, self.opens, self.high, self.board)
        self.leave(self.owner)

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual({user.username: self.reading(user) for user in (self.marta, self.rosa)}, before)
        self.assertEqual(
            self.own_reads(),
            {(user, site) for user in ("rosa", "tomas") for site in ("port", "tides", "schools")},
        )
        self.assertEqual(self.held(self.owner), {self.weather.pk, self.pier.pk})

    def test_a_previous_owner_who_leaves_after_the_move_ends_their_own_read_states_as_any_teammate(self):
        before = {user.username: self.reading(user) for user in (self.marta, self.rosa)}
        self.hand_over()

        self.leave(self.owner)

        self.assertEqual(
            self.own_reads(),
            {(user, site) for user in ("rosa", "tomas") for site in ("port", "tides", "schools")},
        )
        self.assertEqual(self.held(self.owner), {self.weather.pk, self.pier.pk})
        self.assertEqual({user.username: self.reading(user) for user in (self.marta, self.rosa)}, before)

    def test_a_return_to_shared_under_way_when_the_move_begins_keeps_every_read_it_joins(self):
        tour = self.story(self.port, "Port tour", days_ago=1)
        # Receipts returns to shared, and its catch up waits, as it does for a while after the switch.
        held_back = []
        with patch.object(
            SettleTeamReadRows,
            "apply_async",
            side_effect=lambda kwargs=None, **options: held_back.append(kwargs),
        ):
            self.set_read_mode(self.receipts, TeamFolder.MODE_SHARED)
        self.assertEqual(held_back, [{"team_id": self.team.pk, "catching_up": True}])
        # A request already running at the switch reads Port tour on marta's own read state.
        RUserStory.mark_read(self.marta.pk, self.port.pk, tour.story_hash)

        self.hand_over()
        SettleTeamReadRows.apply(kwargs=held_back[0]).get()

        # Read by anyone is read: everyone now reads port with the team, Port tour and every other story read.
        for user in (self.owner, self.marta, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(
                    self.site_states(user, self.port),
                    {"Port opens": 1, "Port closes": 1, "Port fees": 1, "Port tour": 1},
                )
        self.assertEqual({site for _, site in self.own_reads()}, {"schools"})

    def test_a_return_to_shared_after_the_move_joins_what_the_previous_owner_read_on_their_own(self):
        bus = self.story(self.schools, "School bus", days_ago=1)
        # The previous owner reads School bus for the team before the hand over; marta's own read state lacks it.
        self.mark_read(self.owner, bus)
        self.hand_over()
        self.assertEqual(self.site_states(self.marta, self.schools)["School bus"], 0)
        self.assertEqual(self.site_states(self.owner, self.schools)["School bus"], 1)

        answer = self.team_post(
            self.marta, "folders/read_mode", folder_id=self.personal.pk, read_mode=TeamFolder.MODE_SHARED
        )
        self.assertEqual(answer["code"], 1, answer)

        for user in (self.owner, self.marta, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(
                    self.site_states(user, self.schools),
                    {"School board": 1, "School lunch": 1, "School bus": 1},
                )
        self.assertEqual({site for _, site in self.own_reads()}, {"port", "tides"})

    def test_a_teammate_whose_own_read_state_of_a_site_had_not_started_keeps_reading_what_the_team_read(self):
        # tomas's own read state of port hasn't started, so he reads the team's: what the previous owner read.
        TeamReadRow.objects.filter(user=self.tomas, feed=self.port).delete()
        UserSubscription.objects.filter(user=self.tomas, feed=self.port).delete()
        self.r.delete("RS:%s:%s" % (self.tomas.pk, self.port.pk))
        before = self.site_states(self.tomas, self.port)
        self.assertEqual(before, {"Port opens": 0, "Port closes": 1, "Port fees": 1})

        self.hand_over()

        self.assertEqual(self.site_states(self.tomas, self.port), before)
        self.assertIn(("tomas", "port"), self.own_reads())


class Test_TeamStateMoveSaves(TransferMixin, TestCase):
    maxDiff = None

    def counted_by_site(self, user):
        """{feed id: count} of an account's saved story counts, and of its saves, which should be the same."""
        counted = {
            count.feed_id: count.count
            for count in MStarredStoryCounts.objects(user_id=user.pk, feed_id__ne=None, tag=None)
            if count.count
        }
        saved = {}
        for save in MStarredStory.objects(user_id=user.pk):
            saved[save.story_feed_id] = saved.get(save.story_feed_id, 0) + 1
        return counted, saved

    def test_a_team_save_the_previous_owner_made_of_a_story_the_new_owner_saved_stays_the_previous_owners(
        self,
    ):
        self.save(self.marta, self.ferry)
        saved = self.reader_post(
            self.owner,
            "mark_story_hash_as_starred",
            story_hash=self.ferry.story_hash,
            user_tags=["schedule"],
            user_notes="Check the winter times",
        )
        self.assertEqual(saved["code"], 1, saved)
        self.assertIn("Ferry delays", self.saved(self.rosa))

        self.hand_over()

        self.assertEqual(
            sorted(
                (save.user_id, save.team_id, save.saved_by, save.user_tags, save.user_notes)
                for save in MStarredStory.objects(story_hash=self.ferry.story_hash, user_id__ne=0)
            ),
            sorted(
                [
                    (self.marta.pk, None, None, [], None),
                    (self.owner.pk, None, self.owner.pk, ["schedule"], "Check the winter times"),
                ]
            ),
        )
        self.assertNotIn("Ferry delays", self.saved(self.rosa))
        self.assertIn("Ferry delays", self.saved(self.owner))
        for user in (self.owner, self.marta):
            with self.subTest(user=user.username):
                counted, saved = self.counted_by_site(user)
                self.assertEqual(counted, saved)

    def test_a_sites_team_saves_move_a_page_at_a_time_and_a_stop_between_pages_misses_none(self):
        self.patch(state_move, "SAVES_PAGE_SIZE", new=2)
        scoops = [
            self.story(self.rival, "Rival scoop %s" % number, days_ago=number) for number in range(1, 6)
        ]
        for scoop in scoops:
            saved = self.reader_post(self.marta, "mark_story_hash_as_starred", story_hash=scoop.story_hash)
            self.assertEqual(saved["code"], 1, saved)
        before = self.saved(self.marta)
        reads, moved = [], []
        page, move_save = state_move._team_saves_page, state_move._move_save

        def reading(team_saves, feed_id, after):
            found = page(team_saves, feed_id, after)
            if feed_id == self.rival.pk:
                reads.append(len(found))
            return found

        def stop_after_the_first_page(move, save):
            move_save(move, save)
            if save.story_hash.startswith("%s:" % self.rival.pk):
                moved.append(save.story_hash)
                if len(moved) == 2:
                    raise RuntimeError("the worker stopped between two pages")

        def rival_saves():
            return sorted(
                (save.story_title, save.user_id, save.team_id, save.saved_by)
                for save in MStarredStory.objects(story_feed_id=self.rival.pk)
            )

        # The settle moves the saves, and the finish waits.
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        with patch.object(state_move, "_team_saves_page", side_effect=reading), patch.object(
            state_move, "_move_save", side_effect=stop_after_the_first_page
        ):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
            self.assertFalse(self.committed(run_state_move, self.team.pk))

        # The first page, then after the stop the three saves left in two pages, all within the settle; each save
        # moved once.
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)
        self.assertEqual(reads, [2, 2, 1])
        self.assertEqual(sorted(moved), sorted(scoop.story_hash for scoop in scoops))
        moved_saves = [(scoop.story_title, self.marta.pk, self.team.pk, self.marta.pk) for scoop in scoops]
        self.assertEqual(rival_saves(), moved_saves)

        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))
        self.assertEqual(rival_saves(), moved_saves)
        self.assert_moved()
        self.assertEqual(self.saved(self.marta), before)

    def test_two_team_saves_of_a_site_that_share_a_story_hash_both_move_in_the_settle(self):
        # A story hash keeps six hex digits of the guid's digest, so two stories of one site can share one. The move
        # reads a save at a time, and its finish waits.
        self.patch(state_move, "SAVES_PAGE_SIZE", new=1)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        scoops = [self.story(self.rival, "Rival scoop %s" % number, days_ago=number) for number in (1, 2)]
        with patch.object(MStarredStory, "guid_hash", new_callable=PropertyMock, return_value="c0ffee"):
            for scoop in scoops:
                saved = self.reader_post(
                    self.marta, "mark_story_hash_as_starred", story_hash=scoop.story_hash
                )
                self.assertEqual(saved["code"], 1, saved)
        self.assertEqual(
            {
                save.story_hash
                for save in MStarredStory.objects(story_feed_id=self.rival.pk, team_id=self.team.pk)
            },
            {"%s:c0ffee" % self.rival.pk},
        )
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()

        self.assertFalse(self.committed(run_state_move, self.team.pk))

        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)
        self.assertEqual(
            sorted(
                (save.story_title, save.user_id, save.team_id)
                for save in MStarredStory.objects(story_feed_id=self.rival.pk, user_id__ne=0)
            ),
            [("Rival scoop 1", self.marta.pk, self.team.pk), ("Rival scoop 2", self.marta.pk, self.team.pk)],
        )
