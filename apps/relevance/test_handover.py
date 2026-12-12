"""What a team taught Sort by relevance goes with the team when its owner hands it to a teammate
(apps/relevance/handover.py, run by the move of the team's state, apps/team/state_move.py): through the real hand
over, with the move run in place, the team's presses, signals, waiting reads, learned profile and Undo records end on
the new owner's account with who did each unchanged, nothing of anyone's own moves, what is written at any moment of
the move is there once, a rebuild or a collection under way at the flip publishes nothing on the previous account, a
reset waits for the move, open lists sort again and rank from the new account, fetches score the team where it is,
a departure takes nothing of the previous owner's own, a stopped move ends the same, and a team that never used
relevance costs only the checks."""

import calendar
import datetime
import json as stdlib_json
import time
from unittest.mock import patch

import redis
from django.contrib.auth.models import User
from django.test import TestCase
from pymongo.collection import Collection
from pymongo.errors import AutoReconnect

from apps.notifications.models import MUserFeedNotification
from apps.profile.models import Profile
from apps.reader.models import MCustomFeedIcon, UserSubscription
from apps.relevance import builder, handover, models
from apps.relevance import reset as relevance_reset
from apps.relevance import signals as relevance_signals
from apps.relevance.feedback import _save_press
from apps.relevance.fetched import score_fetched_stories
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    QUEUING_REFRESHES_KEY,
    QUEUING_RESCORES_KEY,
    REFRESH_REQUESTS_KEY,
    RELEVANCE_ACCOUNTS_KEY,
    RESCORE_REQUESTS_KEY,
    SCOPE_PERSONAL,
    WAITING_PROFILES_KEY,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    cleared_presses_key,
    drain_lease_key,
    press_moves_key,
    profile_member,
    relevance_account_uses,
    rescore_claim_key,
    rescore_sites_key,
    scored_sites_key,
    waiting_reads_key,
)
from apps.relevance.test_reset import ResetMixin
from apps.rss_feeds.models import Feed, MStarredStoryCounts, MStory
from apps.social.models import MActivity
from apps.team import state_move
from apps.team.models import Team, TeamStateMove
from apps.team.sites import team_moving
from apps.team.state_move import run_state_move
from apps.team.tasks import MoveTeamState
from apps.team.tests import PLANS

# apps/relevance/test_handover.py: these tests' own block of account, site and team ids.
FIRST_HANDOVER_ID = 919000
LAST_HANDOVER_ID = 920000
HANDOVER_IDS = (("auth_user", FIRST_HANDOVER_ID), ("feeds", 991009000), ("team_team", FIRST_HANDOVER_ID))


def in_block(member):
    """Whether a "<account id>:<scope>" member, or an account id, names one of these tests' accounts."""
    account = str(member).split(":")[0]
    return account.isdigit() and FIRST_HANDOVER_ID <= int(account) < LAST_HANDOVER_ID


class HandOverMixin(ResetMixin):
    """apps/relevance/test_handover.py: RelevanceMixin's Harbor Dispatch (apps/relevance/test_access.py), with the owner,
    marta (a manager, to whom the owner hands the team), rosa and tomas (members), City Hall (city) and harbor, which
    everyone sees, and Competitors (rival), which only marta sees beside the owner. The team also has pier, which the
    owner files in their own Desk beside weather, so keeps at the hand over, and marta follows garden on her own. The
    accounts that use relevance are kept in a sorted set of these tests' own, so what the move asks of it depends on
    these tests alone, whatever other runs sharing this Redis add to the real one or take from it."""

    first_ids = HANDOVER_IDS

    def setUp(self):
        super().setUp()
        from apps.relevance.tasks import CarryTeamRelevance

        self.addCleanup(self.delete_moved_documents)
        # apps/relevance/test_handover.py: a hand over's carry of its own is recorded as it is asked for, never reaching
        # a broker, and run in place by the tests that follow it (run_carries), and what a failed pass reports is
        # recorded rather than sent.
        self.carries = self.patch(CarryTeamRelevance, "apply_async")
        self.carries_run = 0
        self.reports = self.patch(handover, "capture_message")
        self.accounts_key = "%s:%s" % (RELEVANCE_ACCOUNTS_KEY, FIRST_HANDOVER_ID)
        self.patch(models, "RELEVANCE_ACCOUNTS_KEY", new=self.accounts_key)
        self.addCleanup(self.relevance_redis.delete, self.accounts_key)
        self.pier, self.garden = self.site("pier"), self.site("garden")
        self.add_sites(self.city_hall, self.pier)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.pier.pk]}])
        self.own_folders(self.marta, [{"Mine": [self.garden.pk]}])
        self.old = self.key(self.owner, self.team_scope)
        self.new = self.key(self.marta, self.team_scope)
        self.vote = self.story(self.city, "Council vote")
        self.hearing = self.story(self.city, "Budget hearing", days_ago=2)
        self.fair = self.story(self.harbor, "Harbor fair")
        self.ferry = self.story(self.harbor, "Ferry delays", days_ago=2)
        self.scoop = self.story(self.rival, "Rival scoop")
        self.repairs = self.story(self.pier, "Pier repairs")
        self.storm = self.story(self.weather, "Storm watch")
        self.tips = self.story(self.garden, "Garden tips")

    def delete_relevance(self):
        """What relevance keeps for these tests' accounts alone, in Mongo and in the sets the dev server shares."""
        own = {"account_id__gte": FIRST_HANDOVER_ID, "account_id__lt": LAST_HANDOVER_ID}
        MRelevanceProfile.objects(**own).delete()
        for document in (MRelevanceFeedback, MRelevanceSignal):
            document.objects(**own).delete()
            document.objects(user_id__gte=FIRST_HANDOVER_ID, user_id__lt=LAST_HANDOVER_ID).delete()
        for key in (WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY):
            members = [member for member in self.relevance_redis.smembers(key) if in_block(member)]
            if members:
                self.relevance_redis.srem(key, *members)
        for key in (
            REFRESH_REQUESTS_KEY,
            QUEUING_REFRESHES_KEY,
            RESCORE_REQUESTS_KEY,
            QUEUING_RESCORES_KEY,
            RELEVANCE_ACCOUNTS_KEY,
        ):
            members = [member for member in self.relevance_redis.zrange(key, 0, -1) if in_block(member)]
            if members:
                self.relevance_redis.zrem(key, *members)

    def delete_moved_documents(self):
        """What a hand over's move of the team's state writes to Mongo for these tests' accounts
        (apps/team/state_move.py)."""
        user_ids = list(
            User.objects.filter(pk__gte=FIRST_HANDOVER_ID, pk__lt=LAST_HANDOVER_ID).values_list(
                "pk", flat=True
            )
        )
        for document in (MUserFeedNotification, MCustomFeedIcon, MStarredStoryCounts, MActivity):
            document.objects(user_id__in=user_ids).delete()

    def hand_over(self):
        """The owner asks marta to take the team over, and she accepts, the team being a comp."""
        asked = self.post(self.owner, "transfer_ownership", team_id=self.team.pk, user_id=self.marta.pk)
        self.assertEqual(asked["code"], 1, asked)
        accepted = self.post(self.marta, "accept_transfer", team_id=self.team.pk)
        self.assertEqual(accepted["code"], 1, accepted)

    def hand_over_to_the_finish(self):
        """The hand over, and a move that copies, flips and settles and waits for its finish."""
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_FINISH)

    def finish(self):
        """The move's finish, once requests under way at the flip have ended."""
        TeamStateMove.objects.filter(team=self.team).update(
            flipped_date=datetime.datetime.now() - datetime.timedelta(hours=2)
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))

    def run_carries(self, most=20, asked_by_now=False):
        """Each carry of its own asked for and not run yet, run in place in the order asked, those it asks for in turn
        included, or with asked_by_now only those asked before this began. Returns [(attempt, seconds it waited, how it
        ended)] of those run now."""
        from apps.relevance.tasks import CarryTeamRelevance

        ran = []
        last = len(self.carries.call_args_list) if asked_by_now else None
        while self.carries_run < (last if last is not None else len(self.carries.call_args_list)):
            self.assertLess(len(ran), most, "the carry asked for itself without end")
            asked = self.carries.call_args_list[self.carries_run].kwargs
            self.carries_run += 1
            ran.append(
                (asked["kwargs"]["attempt"], asked["countdown"], CarryTeamRelevance(**asked["kwargs"]))
            )
        return ran

    def reported(self):
        """What failed passes reported, in order."""
        return [call.args[0] for call in self.reports.call_args_list]

    def press_record(self, user, pressed_at):
        """A record of what a More press made in a list moved, as apps/relevance/moves.py keeps one, pressed at a Unix
        time."""
        return stdlib_json.dumps(
            {"i": "press", "u": user.pk, "x": 1, "t": pressed_at, "s": "", "d": {}, "r": {}}
        )

    def cleared_entry(self, story, cleared_at):
        """What the Undo of a press cleared on a story since gone keeps of it, as apps/relevance/feedback.py
        _keep_cleared writes it, cleared at a UTC datetime."""
        return stdlib_json.dumps(
            {
                "title": story.story_title,
                "permalink": story.story_permalink,
                "author": "",
                "date": story.story_date.isoformat(),
                "cleared": cleared_at.isoformat(),
            }
        )

    def hand_over_with_the_profile_left(self):
        """The hand over, with the profile's carry failing at the flip and at the finish, so the move finishes and
        everything the team's scope holds stays on the previous account for a carry of its own."""
        with patch.object(handover, "_carry_profile", side_effect=AutoReconnect("the database is away")):
            self.hand_over()
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(len(self.carries.call_args_list), 1)

    def collect(self, key):
        """The hourly collection of one profile, run in place."""
        from apps.relevance.tasks import CollectProfileSignals

        CollectProfileSignals(account_id=key.account_id, scope=key.scope)

    def presses_on(self, key):
        """{(story title, value, who pressed)} of a profile's presses."""
        names = dict(User.objects.filter(pk__gte=FIRST_HANDOVER_ID).values_list("pk", "username"))
        return {
            (self.story_titles[press.story_hash], press.value, names.get(press.user_id))
            for press in MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope)
        }

    def late_read(self, user, story, seconds=40):
        """A read a request noted for the team's profile on the previous account before the flip and wrote after it,
        as apps/relevance/signals.py note_reads writes one."""
        self.relevance_redis.lpush(
            waiting_reads_key(*self.old),
            "%s|%s|%s|%s" % (story.story_hash, seconds, user.pk, int(time.time())),
        )
        self.relevance_redis.sadd(WAITING_PROFILES_KEY, profile_member(*self.old))

    def late_signal(self, user, story, kind, seconds, excluded=False):
        """A signal a collection of the team's profile on the previous account, under way at the flip, wrote after
        it."""
        MRelevanceSignal(
            account_id=self.owner.pk,
            scope=self.team_scope,
            user_id=user.pk,
            story_hash=story.story_hash,
            kind=kind,
            seconds=seconds,
            date=datetime.datetime.utcnow(),
            excluded=excluded,
        ).save()

    def nothing_of_the_team_on_the_previous_account(self):
        self.assertEqual(
            (
                self.presses_on(self.old),
                self.learned(self.owner, self.team_scope),
                self.profile(self.owner, self.team_scope),
                self.waiting(self.owner, self.team_scope),
                self.relevance_redis.exists(
                    scored_sites_key(*self.old), cleared_presses_key(*self.old), press_moves_key(*self.old)
                ),
                self.relevance_redis.sismember(WAITING_PROFILES_KEY, profile_member(*self.old)),
            ),
            (set(), {}, None, [], 0, False),
        )


class Test_RelevanceHandOver(HandOverMixin, TestCase):
    def test_a_hand_over_moves_what_the_team_taught_to_the_new_owner_and_nothing_of_anyones_own(self):
        add_relevance_account(self.owner.pk)
        # apps/relevance/test_handover.py: the team's relevance was reset once, and learns from then on.
        self.assertEqual(self.reset(self.rosa, "team")["code"], 1)
        self.pressed(self.rosa, self.vote, 1)
        self.pressed(self.tomas, self.ferry, -1)
        self.pressed(self.marta, self.scoop, 1)
        self.pressed(self.owner, self.repairs, 1)
        # apps/relevance/test_handover.py: what the owner and marta pressed on their own sites is their own.
        self.pressed(self.owner, self.storm, 1)
        self.pressed(self.marta, self.tips, 1)
        # apps/relevance/test_handover.py: a press cleared on a story since gone, kept for its Undo, and the record of
        # what a press made in a list moved, with when it was pressed, as apps/relevance/moves.py keeps one.
        archive = self.story(self.harbor, "Harbor archive")
        self.pressed(self.rosa, archive, 1)
        MStory.objects(story_hash=archive.story_hash).delete()
        self.assertEqual(self.press(self.rosa, archive, 0)["code"], 1)
        self.relevance_redis.hset(
            press_moves_key(*self.old), self.vote.story_hash, self.press_record(self.rosa, time.time())
        )
        self.relevance_redis.expire(press_moves_key(*self.old), 3600)
        self.read(self.rosa, (self.hearing, 40))
        self.read(self.tomas, (self.fair, 5))
        self.starred(self.rosa, self.vote)
        self.collect(self.old)
        self.assertEqual(self.remove(self.rosa, self.hearing, "read", "team")["code"], 1)
        self.assertEqual(builder.refresh_profile(self.old), builder.REBUILT)
        # apps/relevance/test_handover.py: a read still waiting to be collected.
        self.read(self.rosa, (self.ferry, 40))
        learned = self.profile(self.owner, self.team_scope)
        own = self.profile(self.owner, SCOPE_PERSONAL)
        marta_own = self.profile(self.marta, SCOPE_PERSONAL)

        self.hand_over()

        self.assertEqual(
            self.presses_on(self.new),
            {
                ("Council vote", 1, "rosa"),
                ("Ferry delays", -1, "tomas"),
                ("Rival scoop", 1, "marta"),
                ("Pier repairs", 1, self.owner.username),
            },
        )
        self.assertEqual(
            self.learned(self.marta, self.team_scope),
            {
                ("rosa", "Budget hearing", "read"): (40, True),
                ("tomas", "Harbor fair", "open"): (5, False),
                ("rosa", "Council vote", "save"): (None, False),
            },
        )
        self.assertEqual(
            [note.split("|")[:3] for note in self.waiting(self.marta, self.team_scope)],
            [[self.ferry.story_hash, "40", str(self.rosa.pk)]],
        )
        moved = self.profile(self.marta, self.team_scope)
        self.assertEqual(
            (moved.id, moved.revision, moved.reset_date, len(moved.examples)),
            (learned.id, learned.revision, learned.reset_date, len(learned.examples)),
        )
        self.assertNotEqual(moved.attempt, learned.attempt)
        self.nothing_of_the_team_on_the_previous_account()
        # apps/relevance/test_handover.py: everyone's own profile is where it was, as it was.
        self.assertEqual(self.presses_on(self.key(self.owner)), {("Storm watch", 1, self.owner.username)})
        self.assertEqual(self.presses_on(self.key(self.marta)), {("Garden tips", 1, "marta")})
        for before in (own, marta_own):
            after = MRelevanceProfile.objects(id=before.id).first()
            self.assertEqual((after.account_id, after.scope), (before.account_id, SCOPE_PERSONAL))
        # apps/relevance/test_handover.py: the new owner uses relevance, and the previous owner still does for their own.
        self.assertEqual(
            set(relevance_account_uses([self.owner.pk, self.marta.pk])), {self.owner.pk, self.marta.pk}
        )
        self.assertTrue(self.relevance_redis.sismember(WAITING_PROFILES_KEY, profile_member(*self.new)))
        self.assertIn(profile_member(*self.new), self.requested())
        self.assertNotIn(profile_member(*self.old), self.requested())
        self.assertGreater(self.relevance_redis.ttl(press_moves_key(*self.new)), 3000)
        # apps/relevance/test_handover.py: every teammate sees the team's presses, a folder's to those who see it.
        self.assertEqual(
            self.river_votes(self.rosa, self.city, self.harbor), {"Council vote": 1, "Ferry delays": -1}
        )
        self.assertEqual(self.site_votes(self.marta, self.rival), {"Rival scoop": 1})
        # apps/relevance/test_handover.py: the Undo of the press cleared before the hand over makes it again.
        self.assertEqual(self.press(self.rosa, archive, 1)["code"], 1)
        self.assertIn(("Harbor archive", 1, "rosa"), self.presses_on(self.new))

    def test_a_press_and_a_read_made_before_the_flip_between_it_and_the_finish_and_after_it_are_each_there_once(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        # apps/relevance/test_handover.py: before the flip, on the previous owner's account.
        self.pressed(self.tomas, self.hearing, -1)
        self.read(self.rosa, (self.fair, 40))
        self.assertFalse(self.committed(run_state_move, self.team.pk))

        # apps/relevance/test_handover.py: between the flip and the finish, on the new owner's account, Harbor fair
        # among them.
        self.pressed(self.marta, self.scoop, 1)
        self.pressed(self.rosa, self.fair, -1)
        self.read(self.tomas, (self.ferry, 40))
        # apps/relevance/test_handover.py: and what requests under way at the flip write to the previous account after
        # it: a press of Pier repairs, a press of Harbor fair the new account's press came after, and a read.
        _save_press(self.old, self.repairs.story_hash, 1, self.owner.pk, self.repairs)
        _save_press(self.old, self.fair.story_hash, 1, self.tomas.pk, self.fair)
        self.late_read(self.rosa, self.vote)
        self.finish()
        # apps/relevance/test_handover.py: after the move.
        self.pressed(self.tomas, self.ferry, 1)
        self.read(self.rosa, (self.hearing, 40))
        self.collect(self.new)

        self.assertEqual(
            self.presses_on(self.new),
            {
                ("Council vote", 1, "rosa"),
                ("Budget hearing", -1, "tomas"),
                ("Rival scoop", 1, "marta"),
                ("Harbor fair", -1, "rosa"),
                ("Pier repairs", 1, self.owner.username),
                ("Ferry delays", 1, "tomas"),
            },
        )
        self.assertEqual(
            self.learned(self.marta, self.team_scope),
            {
                ("rosa", "Harbor fair", "read"): (40, False),
                ("tomas", "Ferry delays", "read"): (40, False),
                ("rosa", "Council vote", "read"): (40, False),
                ("rosa", "Budget hearing", "read"): (40, False),
            },
        )
        self.assertEqual(MRelevanceFeedback.objects(scope=self.team_scope).count(), 6)
        self.assertEqual(MRelevanceSignal.objects(scope=self.team_scope).count(), 4)
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_signal_on_both_accounts_keeps_the_longer_read_and_stays_removed_when_either_was(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.rosa, (self.fair, 40))
        self.read(self.tomas, (self.hearing, 90))
        self.collect(self.old)
        self.assertEqual(self.remove(self.rosa, self.fair, "read", "team")["code"], 1)
        # apps/relevance/test_handover.py: the worker stops right after the flip, so the team's signals are still on
        # the previous owner's account while teammates read on the new one.
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        with patch.object(handover, "team_relevance_flipped", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        # apps/relevance/test_handover.py: on the new account, which a teammate's press counts among those using
        # relevance, rosa reads Harbor fair for longer than before, knowing nothing of her removing it, tomas reads
        # Budget hearing for less, and Ferry delays, of which a collection under way at the flip writes his open on
        # the previous account.
        add_relevance_account(self.marta.pk)
        self.read(self.rosa, (self.fair, 50))
        self.read(self.tomas, (self.hearing, 40), (self.ferry, 40))
        self.collect(self.new)
        self.late_signal(self.tomas, self.ferry, "open", 5)

        self.finish()

        self.assertEqual(
            self.learned(self.marta, self.team_scope),
            {
                ("rosa", "Harbor fair", "read"): (50, True),
                ("tomas", "Budget hearing", "read"): (90, False),
                ("tomas", "Ferry delays", "read"): (40, False),
            },
        )
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_rebuild_under_way_at_the_flip_publishes_nothing_and_the_new_account_asks_for_one(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.assertEqual(builder.refresh_profile(self.old), builder.REBUILT)
        self.pressed(self.tomas, self.hearing, -1)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        learn = builder.learn

        def learn_across_the_flip(key, sites, **kwargs):
            learned = learn(key, sites, **kwargs)
            self.assertTrue(self.committed(run_state_move, self.team.pk))
            return learned

        with patch.object(builder, "learn", side_effect=learn_across_the_flip):
            self.assertEqual(builder.refresh_profile(self.old), builder.SUPERSEDED)

        self.assertEqual(self.profile(self.marta, self.team_scope).revision, 1)
        self.assertIsNone(self.profile(self.owner, self.team_scope))
        self.assertIn(profile_member(*self.new), self.requested())
        self.assertEqual(builder.refresh_profile(self.new), builder.REBUILT)
        self.assertEqual(
            self.examples(self.marta, self.team_scope),
            {"Council vote": (1, 1.0, "more"), "Budget hearing": (-1, 1.0, "less")},
        )

    def test_reads_a_collection_is_draining_at_the_flip_arrive_once_on_the_new_account(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        made = self.profile(self.owner, self.team_scope)
        self.read(self.rosa, (self.fair, 40), (self.ferry, 40))
        self.patch(handover, "COLLECTION_WAIT_SECONDS", new=0.2)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        write_reads, flipped = relevance_signals._write_reads, []

        def write_across_the_flip(key, notes, reset=None):
            if key == self.old and not flipped:
                flipped.append(key)
                self.assertFalse(self.committed(run_state_move, self.team.pk))
            return write_reads(key, notes, reset)

        with patch.object(relevance_signals, "_write_reads", side_effect=write_across_the_flip):
            self.collect(self.old)
        self.assertEqual(
            set(self.learned(self.owner, self.team_scope)),
            {("rosa", "Harbor fair", "read"), ("rosa", "Ferry delays", "read")},
        )
        self.read(self.tomas, (self.hearing, 40))

        self.finish()
        self.collect(self.new)

        self.assertEqual(
            self.learned(self.marta, self.team_scope),
            {
                ("rosa", "Harbor fair", "read"): (40, False),
                ("rosa", "Ferry delays", "read"): (40, False),
                ("tomas", "Budget hearing", "read"): (40, False),
            },
        )
        # apps/relevance/test_handover.py: the collection made the profile again on the previous account as it ended,
        # and the team's, made first, stands on the new one.
        self.assertEqual(self.profile(self.marta, self.team_scope).id, made.id)
        self.nothing_of_the_team_on_the_previous_account()


class Test_RelevanceHandOverRefusals(HandOverMixin, TestCase):
    def test_a_reset_of_the_teams_relevance_waits_for_the_move_and_a_persons_own_does_not(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()

        refused = self.reset(self.rosa, "team")
        self.assertEqual((refused["code"], refused["reason"]), (-1, "team_moving"))
        self.assertIn("moving to its new owner's account", refused["message"])
        self.assertEqual(self.reset(self.rosa, "personal")["code"], 1)
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        self.assertFalse(self.committed(run_state_move, self.team.pk))
        self.assertEqual(self.reset(self.tomas, "team")["reason"], "team_moving")
        self.assertEqual(self.presses_on(self.new), {("Council vote", 1, "rosa")})

        self.finish()

        self.assertEqual(self.reset(self.tomas, "team")["code"], 1)
        self.assertEqual(self.presses_on(self.new), set())


class Test_RelevanceHandOverLists(HandOverMixin, TestCase):
    def test_open_lists_of_team_sites_sort_again_once_and_rank_and_explain_from_the_new_account(self):
        add_relevance_account(self.owner.pk)
        # apps/relevance/test_handover.py: the team learned harbor's stories like Lighthouse, which rosa saved, and
        # unlike Tabloid, which she pressed Less on, calibrated over 24 of harbor's recent stories.
        self.indexed(self.harbor)
        self.recent_stories(self.harbor, 24, axis=0)
        lighthouse = self.embed(self.story(self.harbor, "Lighthouse"), 1.0, offset=40)
        tabloid = self.embed(self.story(self.harbor, "Tabloid"), 1.0, offset=100)
        beacon = self.embed(self.story(self.harbor, "Beacon"), 1.0, 0.1, offset=40)
        self.pressed(self.rosa, tabloid, -1)
        self.starred(self.rosa, lighthouse)
        self.assertEqual(builder.refresh_profile(self.old), builder.REBUILT)
        explained = self.why(self.rosa, beacon)
        self.assertIn("similar", [reason["kind"] for reason in explained["reasons"]])
        team_list = self.open_list(self.rosa, self.city, self.harbor)
        own_list = self.open_list(self.owner, self.weather)
        listener = self.listening(self.rosa, self.owner)

        self.hand_over()

        self.assertEqual(
            self.told(listener, {team_list, own_list}),
            {(self.rosa.username, "relevance:ranked:%s" % team_list)},
        )
        self.assertEqual((self.held(self.rosa, team_list), self.held(self.owner, own_list)), (False, True))
        self.assertEqual(self.why(self.rosa, beacon), explained)
        self.open_list(self.rosa, self.city, self.harbor)
        self.assertEqual(
            (
                bool(self.relevance_redis.exists(scored_sites_key(*self.new))),
                bool(self.relevance_redis.exists(scored_sites_key(*self.old))),
            ),
            (True, False),
        )


class Test_RelevanceHandOverRescoring(HandOverMixin, TestCase):
    def relevance_tiers(self, user, *feeds):
        """{story title: tier} of a list opened in relevance order."""
        UserSubscription.objects.filter(feed__in=feeds).update(
            unread_count_neutral=1, needs_unread_recalc=True
        )
        answer = self.river(user, *feeds, order="relevance")
        self.assertEqual(answer["order"], "relevance", answer)
        return {story["story_title"]: story["relevance_tier"] for story in answer["stories"]}

    def test_a_rescoring_asked_for_just_before_the_flip_waits_on_neither_account_and_lists_rank_with_the_change(
        self,
    ):
        add_relevance_account(self.owner.pk)
        levy = self.story(self.city, "Harbor levy")
        self.pressed(self.rosa, self.hearing, 1)
        self.assertEqual(self.relevance_tiers(self.rosa, self.city)[levy.story_title], 0)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        # apps/relevance/test_handover.py: just before the flip rosa trains City Hall's site to like levy stories, on
        # the previous owner's account, which still holds the team's sites, and the change asks for the team's kept
        # scores of the site to be scored again there, as apps/relevance/rescoring.py ask_rescore asks, which a minute's
        # run has taken to queue.
        trained = self.client_for(self.rosa).post(
            "/classifier/save", {"feed_id": self.city.pk, "like_title": "levy"}
        )
        self.assertEqual(trained.status_code, 200)
        waiting, member = rescore_sites_key(*self.old), profile_member(*self.old)
        self.relevance_redis.sadd(waiting, str(self.city.pk))
        self.relevance_redis.expire(waiting, 24 * 60 * 60)
        # apps/relevance/test_handover.py: and a rescoring of the profile there holds a claim on a site of its own.
        claim = rescore_claim_key(*self.old)
        self.relevance_redis.hset(
            claim, mapping={"run": "a run", "at": time.time(), "sites": str(self.city.pk)}
        )
        self.relevance_redis.expire(claim, 24 * 60 * 60)
        self.relevance_redis.zadd(RESCORE_REQUESTS_KEY, {member: time.time() + 30})
        self.relevance_redis.zadd(QUEUING_RESCORES_KEY, {member: time.time()})

        # apps/relevance/test_handover.py: the worker stops once the flip has passed, before the team's training moves,
        # and rosa's list on the new account keeps a score of Harbor levy from before the training arrived there.
        with patch.object(state_move, "_move_folder_state", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        rescoring = (
            self.relevance_redis.exists(waiting, claim),
            self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, member),
            self.relevance_redis.zscore(QUEUING_RESCORES_KEY, member),
        )
        self.assertEqual(rescoring, (0, None, None))
        self.assertEqual(self.relevance_tiers(self.rosa, self.city)[levy.story_title], 0)

        self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertEqual(
            (
                self.relevance_redis.exists(waiting, claim),
                self.relevance_redis.zscore(RESCORE_REQUESTS_KEY, member),
                self.relevance_redis.zscore(QUEUING_RESCORES_KEY, member),
            ),
            (0, None, None),
        )
        self.assertEqual(self.relevance_tiers(self.rosa, self.city)[levy.story_title], 2)
        self.nothing_of_the_team_on_the_previous_account()


class Test_RelevanceHandOverAccounts(HandOverMixin, TestCase):
    def test_the_new_owner_uses_relevance_from_the_flip_and_a_fetch_scores_the_team_once_where_it_is(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        Feed.objects.filter(pk=self.harbor.pk).update(archive_subscribers=1, discover_indexed=False)
        used = relevance_account_uses([self.owner.pk])[self.owner.pk]
        self.hand_over_to_the_finish()

        self.assertEqual(relevance_account_uses([self.marta.pk]), {self.marta.pk: used})
        tonight = self.story(self.harbor, "Harbor tonight")
        scored = score_fetched_stories(self.harbor.pk, [tonight.story_hash])
        self.assertEqual(scored["profiles"], 1)
        self.assertEqual(
            (
                self.kept(self.new, self.harbor, tonight) is not None,
                self.kept(self.old, self.harbor, tonight),
                self.kept(self.key(self.marta), self.harbor, tonight),
            ),
            (True, None, None),
        )

        self.finish()

        # apps/relevance/test_handover.py: the previous owner used relevance only for the team.
        self.assertEqual(set(relevance_account_uses([self.owner.pk, self.marta.pk])), {self.marta.pk})

    def test_a_previous_owner_who_left_keeps_their_own_and_their_presses_as_a_teammate_stay_the_teams(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.owner, self.repairs, 1)
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.owner, (self.hearing, 40))
        self.collect(self.old)
        self.assertEqual(
            set(self.learned(self.owner, self.team_scope)), {(self.owner.username, "Budget hearing", "read")}
        )
        # apps/relevance/test_handover.py: the worker stops right after the flip, before it carries anything, so the
        # team's relevance is still on the previous owner's account when they leave.
        self.patch(state_move, "CATCH_UP_AFTER", new=datetime.timedelta(hours=1))
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        with patch.object(handover, "team_relevance_flipped", side_effect=RuntimeError("the worker stopped")):
            with self.assertRaises(RuntimeError):
                run_state_move(self.team.pk)
        self.assertEqual(TeamStateMove.objects.get(team=self.team).phase, TeamStateMove.PHASE_SETTLE)

        left = self.post(self.owner, "leave", team_id=self.team.pk)
        self.assertEqual(left["code"], 1, left)
        self.assertIsNotNone(TeamStateMove.objects.get(team=self.team).from_user_left_date)
        # apps/relevance/test_handover.py: on their own now, with a plan of their own: pier is their own site.
        Profile.objects.filter(user=self.owner).update(**PLANS["archive"])
        own_press = self.press(User.objects.get(pk=self.owner.pk), self.repairs, -1)
        self.assertEqual((own_press["code"], own_press["scope"]), (1, "personal"))

        self.finish()

        self.assertEqual(
            self.presses_on(self.new), {("Pier repairs", 1, self.owner.username), ("Council vote", 1, "rosa")}
        )
        self.assertEqual(self.learned(self.marta, self.team_scope), {})
        self.assertEqual(self.presses_on(self.key(self.owner)), {("Pier repairs", -1, self.owner.username)})
        self.nothing_of_the_team_on_the_previous_account()
        self.assertEqual(
            set(relevance_account_uses([self.owner.pk, self.marta.pk])), {self.owner.pk, self.marta.pk}
        )


class Test_RelevanceHandOverStopped(HandOverMixin, TestCase):
    def test_a_move_stopped_after_any_page_and_run_again_ends_as_one_that_never_stopped(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.pressed(self.tomas, self.hearing, -1)
        self.pressed(self.marta, self.scoop, 1)
        self.pressed(self.owner, self.repairs, 1)
        self.read(self.rosa, (self.fair, 40))
        self.read(self.tomas, (self.ferry, 5))
        self.collect(self.old)
        made = self.profile(self.owner, self.team_scope)
        self.patch(handover, "HANDOVER_PAGE_SIZE", new=1)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        move_each, pages = handover._move_each, []

        def stop_every_other_page(*args):
            pages.append(args[1])
            if len(pages) % 2:
                raise RuntimeError("the worker stopped between two pages")
            return move_each(*args)

        # apps/relevance/test_handover.py: a stop inside the team's relevance stops only its carry, never the move, which
        # finishes in one run; the carry of its own goes on from where each stop left it, asking for itself again.
        with patch.object(handover, "_move_each", side_effect=stop_every_other_page):
            self.assertTrue(self.committed(run_state_move, self.team.pk))
            ran = self.run_carries()
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertGreater(len(ran), 3)
        self.assertEqual(
            [outcome for _, _, outcome in ran], [handover.STORE_FAILED] * (len(ran) - 1) + [handover.DONE]
        )

        self.assertEqual(
            self.presses_on(self.new),
            {
                ("Council vote", 1, "rosa"),
                ("Budget hearing", -1, "tomas"),
                ("Rival scoop", 1, "marta"),
                ("Pier repairs", 1, self.owner.username),
            },
        )
        self.assertEqual(
            self.learned(self.marta, self.team_scope),
            {("rosa", "Harbor fair", "read"): (40, False), ("tomas", "Ferry delays", "open"): (5, False)},
        )
        self.assertEqual(self.profile(self.marta, self.team_scope).id, made.id)
        self.nothing_of_the_team_on_the_previous_account()


class Test_RelevanceHandOverCost(HandOverMixin, TestCase):
    def relevance_commands(self, trips):
        """Every Redis command of these round trips that names a relevance key."""
        return [
            command
            for trip in trips
            for command in trip
            if any(part.startswith("RLV") for part in command[1:])
        ]

    def test_a_team_that_never_used_relevance_costs_one_check_at_the_flip_and_one_at_the_finish(self):
        self.mark_read(self.rosa, self.vote)

        with self.round_trips() as trips, self.mongo_calls() as calls:
            self.hand_over()

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(
            self.relevance_commands(trips), [["ZMSCORE", self.accounts_key, str(self.owner.pk)]] * 2
        )
        self.assertEqual([call for call in calls if call[0].startswith("relevance_")], [])

    def test_a_team_whose_previous_owner_uses_relevance_on_their_own_moves_nothing_and_writes_nothing(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.owner, self.storm, 1)
        own = self.profile(self.owner, SCOPE_PERSONAL)

        with self.round_trips() as trips, self.mongo_calls() as calls:
            self.hand_over()

        self.assertEqual(
            sorted({call for call in calls if call[0].startswith("relevance_")}),
            [("relevance_profile", "find"), ("relevance_signal", "find")],
        )
        self.assertEqual(
            {command[0] for command in self.relevance_commands(trips)}, {"ZMSCORE", "SISMEMBER", "EXISTS"}
        )
        self.assertEqual(set(relevance_account_uses([self.owner.pk, self.marta.pk])), {self.owner.pk})
        self.assertEqual(MRelevanceProfile.objects(id=own.id).first().account_id, self.owner.pk)
        self.assertEqual(self.presses_on(self.key(self.owner)), {("Storm watch", 1, self.owner.username)})

    def test_a_hand_over_of_a_team_on_accounts_without_the_plan_carries_nothing_and_fails_nothing(self):
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            Profile.objects.filter(user=user).update(**PLANS["premium"])
        refused = self.press(self.rosa, self.vote, 1)
        self.assertEqual(refused["reason"], "not_allowed")

        with self.round_trips() as trips, self.mongo_calls() as calls:
            self.hand_over()

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(
            self.relevance_commands(trips), [["ZMSCORE", self.accounts_key, str(self.owner.pk)]] * 2
        )
        self.assertEqual([call for call in calls if call[0].startswith("relevance_")], [])
        self.assertEqual(
            MRelevanceProfile.objects(
                account_id__gte=FIRST_HANDOVER_ID, account_id__lt=LAST_HANDOVER_ID
            ).count(),
            0,
        )


class Test_RelevanceHandOverLeftOver(HandOverMixin, TestCase):
    """What a hand over's final pass leaves, a carry of its own finishes (apps/relevance/handover.py carry_left_over),
    while the move itself finishes without waiting on it."""

    def test_a_collection_holding_the_previous_lease_through_the_final_pass_has_its_writes_carried_once_later(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.patch(handover, "COLLECTION_WAIT_SECONDS", new=0.2)
        self.hand_over_to_the_finish()
        # apps/relevance/test_handover.py: reads a request under way at the flip noted on the previous account, which a
        # collection is draining when the move's finish comes, and which it writes there after the final pass.
        self.late_read(self.rosa, self.fair)
        self.late_read(self.tomas, self.ferry)
        write_reads, finished = relevance_signals._write_reads, []

        def finish_while_writing(key, notes, reset=None):
            if key == self.old and not finished:
                finished.append(key)
                self.finish()
            return write_reads(key, notes, reset)

        with patch.object(relevance_signals, "_write_reads", side_effect=finish_while_writing):
            self.collect(self.old)

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(
            set(self.learned(self.owner, self.team_scope)),
            {("rosa", "Harbor fair", "read"), ("tomas", "Ferry delays", "read")},
        )
        self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])
        self.assertEqual(
            self.learned(self.marta, self.team_scope),
            {("rosa", "Harbor fair", "read"): (40, False), ("tomas", "Ferry delays", "read"): (40, False)},
        )
        self.assertEqual(self.presses_on(self.new), {("Council vote", 1, "rosa")})
        self.nothing_of_the_team_on_the_previous_account()
        self.assertFalse(self.relevance_redis.sismember(COLLECTING_PROFILES_KEY, profile_member(*self.old)))
        self.assertEqual(self.reported(), [])

    def test_a_profile_a_press_keeps_making_again_moves_nothing_that_depends_on_it_until_it_is_carried_with_its_reset(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.assertEqual(self.reset(self.rosa, "team")["code"], 1)
        reset_date = self.profile(self.owner, self.team_scope).reset_date
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.tomas, (self.fair, 40))
        self.collect(self.old)
        # apps/relevance/test_handover.py: what a reset stopped half way leaves, a press from before its moment.
        before = reset_date - datetime.timedelta(hours=1)
        MRelevanceFeedback(
            account_id=self.owner.pk,
            scope=self.team_scope,
            story_hash=self.hearing.story_hash,
            story_feed_id=self.city.pk,
            value=-1,
            user_id=self.tomas.pk,
            created_date=before,
            updated_date=before,
        ).save()
        made = self.profile(self.owner, self.team_scope)
        with patch.object(MoveTeamState, "delay"):
            self.hand_over()
        # apps/relevance/test_handover.py: a press on the new account makes its profile as the flip comes, and again
        # each time the carry takes it away to put the team's in its place.
        MRelevanceProfile.objects(account_id=self.marta.pk, scope=self.team_scope).update_one(
            upsert=True, set_on_insert__created_date=datetime.datetime.utcnow()
        )
        delete_one = Collection.delete_one

        def press_meanwhile(collection, *args, **kwargs):
            deleted = delete_one(collection, *args, **kwargs)
            if (
                collection.name == "relevance_profile"
                and not MRelevanceProfile.objects(account_id=self.marta.pk, scope=self.team_scope).first()
            ):
                MRelevanceProfile.objects(account_id=self.marta.pk, scope=self.team_scope).update_one(
                    upsert=True, set_on_insert__created_date=datetime.datetime.utcnow()
                )
            return deleted

        with patch.object(Collection, "delete_one", press_meanwhile):
            self.assertTrue(self.committed(run_state_move, self.team.pk))

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual(
            (self.presses_on(self.new), set(self.learned(self.marta, self.team_scope))), (set(), set())
        )
        self.assertEqual(
            self.presses_on(self.old), {("Council vote", 1, "rosa"), ("Budget hearing", -1, "tomas")}
        )
        self.assertEqual(self.profile(self.owner, self.team_scope).id, made.id)

        self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])
        moved = self.profile(self.marta, self.team_scope)
        self.assertEqual((moved.id, moved.reset_date), (made.id, reset_date))
        self.assertEqual(self.presses_on(self.new), {("Council vote", 1, "rosa")})
        self.assertEqual(
            self.learned(self.marta, self.team_scope), {("tomas", "Harbor fair", "read"): (40, False)}
        )
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_carry_that_fails_at_the_flip_and_the_finish_lets_the_move_finish_and_its_own_carry_completes_it(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.pressed(self.tomas, self.ferry, -1)

        with patch.object(handover, "_carry_presses", side_effect=AutoReconnect("the database is away")):
            self.hand_over()

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertFalse(team_moving(Team.objects.get(pk=self.team.pk)))
        made = self.post(self.marta, "folders/create", team_id=self.team.pk, title="Courts")
        self.assertEqual(made["code"], 1, made)
        reported = self.reported()
        self.assertEqual(len(reported), 2)
        for when, message in zip(("at the flip", "at the finish"), reported):
            self.assertIn("Team %s's relevance carry" % self.team.pk, message)
            self.assertIn("failed %s, at its presses: AutoReconnect" % when, message)
            self.assertNotIn("Council vote", message)
        self.assertEqual(
            self.presses_on(self.old), {("Council vote", 1, "rosa"), ("Ferry delays", -1, "tomas")}
        )

        self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])
        self.assertEqual(
            self.presses_on(self.new), {("Council vote", 1, "rosa"), ("Ferry delays", -1, "tomas")}
        )
        self.nothing_of_the_team_on_the_previous_account()
        self.assertEqual(self.reset(self.rosa, "team")["code"], 1)

    def test_a_reset_made_before_a_carry_of_its_own_comes_stands_over_the_profile_it_carries(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        with patch.object(handover, "_carry_profile", side_effect=AutoReconnect("the database is away")):
            self.hand_over()
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        # apps/relevance/test_handover.py: once the move is done, before its carry of its own comes, rosa resets the
        # team's relevance on the new account, and presses Harbor fair after it.
        self.assertEqual(self.reset(self.rosa, "team")["code"], 1)
        reset_date = self.profile(self.marta, self.team_scope).reset_date
        self.pressed(self.rosa, self.fair, 1)

        self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])

        self.assertEqual(self.profile(self.marta, self.team_scope).reset_date, reset_date)
        self.assertEqual(self.presses_on(self.new), {("Harbor fair", 1, "rosa")})
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_carry_of_its_own_that_never_succeeds_stops_after_its_last_attempt_and_says_what_is_left(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)

        with patch.object(handover, "_carry_presses", side_effect=AutoReconnect("the database is away")):
            self.hand_over()
            ran = self.run_carries()

        self.assertEqual(
            ran,
            [
                (attempt, seconds, handover.STORE_FAILED)
                for attempt, seconds in enumerate(handover.CARRY_RETRY_SECONDS, start=1)
            ],
        )
        reported = self.reported()
        self.assertEqual(len(reported), 2 + len(handover.CARRY_RETRY_SECONDS) + 1)
        self.assertIn(
            "Team %s's relevance was not all carried from %s to %s after %s attempts"
            % (self.team.pk, self.owner.pk, self.marta.pk, len(handover.CARRY_RETRY_SECONDS)),
            reported[-1],
        )
        self.assertIn("1 presses", reported[-1])
        self.assertEqual(self.presses_on(self.old), {("Council vote", 1, "rosa")})

    def test_a_hand_over_whose_carry_leaves_nothing_asks_for_no_carry_of_its_own(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.tomas, (self.fair, 40))
        self.collect(self.old)

        self.hand_over()

        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())
        self.assertEqual((self.carries.call_count, self.reported()), (0, []))
        self.assertEqual(self.presses_on(self.new), {("Council vote", 1, "rosa")})
        self.nothing_of_the_team_on_the_previous_account()


class CarryAroundMixin(HandOverMixin):
    """apps/relevance/test_handover.py: a hand over that leaves the team's presses and a signal for a carry of its own,
    and a second hand over of the team, from marta to rosa."""

    def leave_presses_behind(self):
        """The team's presses and a signal, and a hand over whose presses' carry fails at the flip and the finish, so
        the move finishes with the profile on marta's account and the presses and the signal still on the owner's.
        """
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.pressed(self.tomas, self.ferry, -1)
        self.read(self.tomas, (self.fair, 40))
        self.collect(self.old)
        self.made = self.profile(self.owner, self.team_scope)
        with patch.object(handover, "_carry_presses", side_effect=AutoReconnect("the database is away")):
            self.hand_over()
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())

    def hand_over_from(self, giver, taker):
        """The team handed from giver to taker, its move run in place to its end."""
        asked = self.post(giver, "transfer_ownership", team_id=self.team.pk, user_id=taker.pk)
        self.assertEqual(asked["code"], 1, asked)
        accepted = self.post(taker, "accept_transfer", team_id=self.team.pk)
        self.assertEqual(accepted["code"], 1, accepted)

    def everything_on_rosa_and_nothing_on_the_two_before(self):
        self.everything_on(self.rosa, self.owner, self.marta)

    def everything_on(self, holder, *before):
        """The team's presses, its signal and the profile it learned on holder's account, and nothing of the team on
        the accounts before."""
        last = self.key(holder, self.team_scope)
        self.assertEqual(
            (
                self.presses_on(last),
                self.learned(holder, self.team_scope),
                self.profile(holder, self.team_scope).id,
            ),
            (
                {("Council vote", 1, "rosa"), ("Ferry delays", -1, "tomas")},
                {("tomas", "Harbor fair", "read"): (40, False)},
                self.made.id,
            ),
        )
        for account in before:
            with self.subTest(account=account.username):
                self.assertEqual(
                    (
                        self.presses_on(self.key(account, self.team_scope)),
                        self.learned(account, self.team_scope),
                        self.profile(account, self.team_scope),
                    ),
                    (set(), {}, None),
                )
        self.assertEqual(MRelevanceFeedback.objects(scope=self.team_scope).count(), 2)


class Test_RelevanceHandOverCarryMeets(CarryAroundMixin, TestCase):
    """A hand over's carry of its own and what can happen around it once the move is done: a reset of the team's
    relevance on the new account, and another hand over of the team (apps/relevance/handover.py carry_left_over).
    """

    def test_a_reset_that_goes_ahead_while_a_carry_of_its_own_runs_stands_and_nothing_from_before_it_is_carried(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.tomas, (self.fair, 40))
        self.collect(self.old)
        # apps/relevance/test_handover.py: what the Undo of a cleared press and a press's record of what it moved keep
        # on the previous account.
        archive = self.story(self.harbor, "Harbor archive")
        self.pressed(self.rosa, archive, 1)
        MStory.objects(story_hash=archive.story_hash).delete()
        self.assertEqual(self.press(self.rosa, archive, 0)["code"], 1)
        self.relevance_redis.hset(
            press_moves_key(*self.old), self.vote.story_hash, self.press_record(self.rosa, time.time())
        )
        self.hand_over_with_the_profile_left()
        # apps/relevance/test_handover.py: a press on the new account since the move makes its profile there.
        self.pressed(self.rosa, self.ferry, -1)
        # apps/relevance/test_handover.py: once the carry of its own has read both profiles, rosa resets the team's
        # relevance; the reset meets the carry's lease and goes ahead once it has waited, as it does for any lease.
        self.patch(relevance_reset, "RESET_LEASE_WAIT_SECONDS", new=0.2)
        stands, resets = handover._previous_stands, []

        def reset_once_read(previous, current):
            if not resets:
                resets.append(self.reset(self.rosa, "team"))
            return stands(previous, current)

        with patch.object(handover, "_previous_stands", side_effect=reset_once_read):
            self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])

        self.assertEqual(resets[0]["code"], 1, resets[0])
        reset_date = self.profile(self.marta, self.team_scope).reset_date
        self.assertIsNotNone(reset_date)
        self.assertEqual((self.presses_on(self.new), self.learned(self.marta, self.team_scope)), (set(), {}))
        self.assertEqual(
            (
                self.relevance_redis.hexists(cleared_presses_key(*self.new), archive.story_hash),
                self.relevance_redis.hexists(press_moves_key(*self.new), self.vote.story_hash),
            ),
            (False, False),
        )
        self.assertEqual(self.press(self.rosa, archive, 1)["reason"], "not_found")
        self.nothing_of_the_team_on_the_previous_account()
        self.pressed(self.rosa, self.fair, 1)
        self.assertEqual(self.presses_on(self.new), {("Harbor fair", 1, "rosa")})

    def test_a_carry_of_its_own_that_meets_a_reset_under_way_leaves_everything_and_comes_back(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.hand_over_with_the_profile_left()
        self.patch(handover, "COLLECTION_WAIT_SECONDS", new=0.2)

        # apps/relevance/test_handover.py: the new profile's lease held, as a reset holds it while it replaces the
        # profile.
        with relevance_signals.profile_lease(self.new) as held:
            self.assertTrue(held)
            met = self.run_carries(asked_by_now=True)
        self.assertEqual(met, [(1, handover.CARRY_RETRY_SECONDS[0], handover.NEW_PROFILE_BUSY)])
        self.assertEqual(self.presses_on(self.old), {("Council vote", 1, "rosa")})
        self.assertIsNotNone(self.profile(self.owner, self.team_scope))

        self.assertEqual(self.run_carries(), [(2, handover.CARRY_RETRY_SECONDS[1], handover.DONE)])
        self.assertEqual(self.presses_on(self.new), {("Council vote", 1, "rosa")})
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_carry_of_its_own_after_a_reset_carries_no_undo_from_before_it(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        archive = self.story(self.harbor, "Harbor archive")
        self.pressed(self.rosa, archive, 1)
        MStory.objects(story_hash=archive.story_hash).delete()
        self.assertEqual(self.press(self.rosa, archive, 0)["code"], 1)
        self.relevance_redis.hset(
            press_moves_key(*self.old), self.vote.story_hash, self.press_record(self.rosa, time.time())
        )
        self.hand_over_with_the_profile_left()
        self.assertEqual(self.reset(self.rosa, "team")["code"], 1)
        reset_date = self.profile(self.marta, self.team_scope).reset_date
        # apps/relevance/test_handover.py: what a request under way wrote on the previous account after the reset's
        # moment: a press cleared on a story since gone, and a press's record.
        later = reset_date + datetime.timedelta(seconds=5)
        notice = self.story(self.harbor, "Harbor notice")
        MStory.objects(story_hash=notice.story_hash).delete()
        self.relevance_redis.hset(
            cleared_presses_key(*self.old), notice.story_hash, self.cleared_entry(notice, later)
        )
        self.relevance_redis.hset(
            press_moves_key(*self.old),
            self.ferry.story_hash,
            self.press_record(self.rosa, calendar.timegm(later.timetuple())),
        )

        self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])

        self.assertEqual(
            (
                set(self.relevance_redis.hkeys(cleared_presses_key(*self.new))),
                set(self.relevance_redis.hkeys(press_moves_key(*self.new))),
            ),
            ({notice.story_hash}, {self.ferry.story_hash}),
        )
        self.assertEqual(self.press(self.rosa, archive, 1)["reason"], "not_found")
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_carry_of_its_own_waits_for_a_second_hand_over_under_way_then_carries_to_the_last_owner(self):
        self.leave_presses_behind()
        with patch.object(MoveTeamState, "delay"):
            self.hand_over_from(self.marta, self.rosa)

        self.assertEqual(
            self.run_carries(asked_by_now=True),
            [(1, handover.CARRY_RETRY_SECONDS[0], handover.MOVE_UNDER_WAY)],
        )
        self.assertEqual(
            self.presses_on(self.old), {("Council vote", 1, "rosa"), ("Ferry delays", -1, "tomas")}
        )
        self.assertTrue(self.committed(run_state_move, self.team.pk))
        self.assertEqual(self.run_carries(), [(2, handover.CARRY_RETRY_SECONDS[1], handover.DONE)])

        self.everything_on_rosa_and_nothing_on_the_two_before()

    def test_a_second_hand_over_that_ends_while_a_carry_of_its_own_runs_has_what_it_wrote_follow_the_team(
        self,
    ):
        self.leave_presses_behind()
        # apps/relevance/test_handover.py: marta hands the team to rosa, and its move runs to its end, after the carry
        # of its own has read who holds the team and before it writes.
        finish_carry, handed = handover.finish_carry, []

        def hand_on_first(*args, **kwargs):
            if not handed:
                handed.append(True)
                self.hand_over_from(self.marta, self.rosa)
            return finish_carry(*args, **kwargs)

        with patch.object(handover, "finish_carry", side_effect=hand_on_first):
            ran = self.run_carries()

        self.everything_on_rosa_and_nothing_on_the_two_before()
        self.assertEqual(
            ran,
            [
                (1, handover.CARRY_RETRY_SECONDS[0], handover.HANDED_ON),
                (1, handover.CARRY_RETRY_SECONDS[0], handover.DONE),
            ],
        )
        self.assertEqual(set(relevance_account_uses([self.marta.pk, self.rosa.pk])), {self.rosa.pk})

    def test_a_reset_that_goes_ahead_once_a_carry_of_its_own_chose_the_profile_forgets_what_the_carry_moves_after(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.tomas, (self.fair, 40))
        self.collect(self.old)
        self.hand_over_with_the_profile_left()
        # apps/relevance/test_handover.py: the carry of its own has moved the profile and is about to move the presses
        # when rosa resets the team's relevance; the reset waits for the carry's lease and goes ahead.
        self.patch(relevance_reset, "RESET_LEASE_WAIT_SECONDS", new=0.2)
        carry_presses, resets = handover._carry_presses, []

        def reset_first(move, reset_date):
            if not resets:
                resets.append(self.reset(self.rosa, "team"))
            return carry_presses(move, reset_date)

        with patch.object(handover, "_carry_presses", side_effect=reset_first):
            self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])

        self.assertEqual(resets[0]["code"], 1, resets[0])
        self.assertIsNotNone(self.profile(self.marta, self.team_scope).reset_date)
        self.assertEqual((self.presses_on(self.new), self.learned(self.marta, self.team_scope)), (set(), {}))
        self.nothing_of_the_team_on_the_previous_account()


class Test_RelevanceHandOverCarryAgain(CarryAroundMixin, TestCase):
    """A carry of its own run again after a pass stopped part way: what that pass wrote is still carried on, and still
    forgotten when a reset stands (apps/relevance/handover.py carry_left_over)."""

    def test_a_carry_that_stops_after_writing_to_an_account_the_team_moved_on_from_carries_on_from_there(
        self,
    ):
        self.leave_presses_behind()
        # apps/relevance/test_handover.py: once the carry of its own has read that marta holds the team, and before it
        # writes, marta hands the team to rosa and that move runs to its end; the carry then writes the presses to
        # marta's account, and a store fails as it moves the signal.
        finish_carry, carry_signals, handed = handover.finish_carry, handover._carry_signals, []

        def hand_on_first(*args, **kwargs):
            if not handed:
                handed.append(True)
                self.hand_over_from(self.marta, self.rosa)
            return finish_carry(*args, **kwargs)

        def fail_from_the_owner(move, reset_date):
            if move.from_user_id == self.owner.pk:
                raise AutoReconnect("the database is away")
            return carry_signals(move, reset_date)

        with patch.object(handover, "finish_carry", side_effect=hand_on_first), patch.object(
            handover, "_carry_signals", side_effect=fail_from_the_owner
        ):
            stopped = self.run_carries(asked_by_now=True)
        self.assertEqual(stopped, [(1, handover.CARRY_RETRY_SECONDS[0], handover.STORE_FAILED)])
        self.assertEqual(
            self.presses_on(self.new), {("Council vote", 1, "rosa"), ("Ferry delays", -1, "tomas")}
        )

        self.assertEqual(self.run_carries(), [(2, handover.CARRY_RETRY_SECONDS[1], handover.DONE)])
        self.everything_on_rosa_and_nothing_on_the_two_before()

    def test_a_carry_that_cannot_read_the_holder_after_writing_to_an_account_the_team_moved_on_from_carries_on(
        self,
    ):
        self.leave_presses_behind()
        # apps/relevance/test_handover.py: as above, marta hands the team to rosa before the carry of its own writes,
        # the carry writes everything to marta's account, and its reading of who holds the team afterwards fails. The
        # second hand over's own finish pass goes through finish_carry too, without own.
        finish_carry, read_teams, handed, carried, failed = (
            handover.finish_carry,
            Team.objects.filter,
            [],
            [],
            [],
        )

        def hand_on_first(*args, **kwargs):
            if not handed:
                handed.append(True)
                self.hand_over_from(self.marta, self.rosa)
            outcome = finish_carry(*args, **kwargs)
            if kwargs.get("own"):
                carried.append(outcome)
            return outcome

        def fail_after_the_carry(*args, **kwargs):
            if carried and not failed:
                failed.append(True)
                raise AutoReconnect("the database is away")
            return read_teams(*args, **kwargs)

        with patch.object(handover, "finish_carry", side_effect=hand_on_first), patch.object(
            Team.objects, "filter", side_effect=fail_after_the_carry
        ):
            stopped = self.run_carries(asked_by_now=True)
        self.assertEqual(
            (stopped, carried),
            ([(1, handover.CARRY_RETRY_SECONDS[0], handover.STORE_FAILED)], [handover.DONE]),
        )
        self.assertEqual(
            self.learned(self.marta, self.team_scope), {("tomas", "Harbor fair", "read"): (40, False)}
        )

        self.assertEqual(self.run_carries(), [(2, handover.CARRY_RETRY_SECONDS[1], handover.DONE)])
        self.everything_on_rosa_and_nothing_on_the_two_before()

    def test_a_carry_that_stops_between_writing_from_before_a_reset_and_forgetting_it_forgets_it_when_run_again(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.read(self.tomas, (self.fair, 40))
        self.collect(self.old)
        self.relevance_redis.hset(
            press_moves_key(*self.old), self.vote.story_hash, self.press_record(self.rosa, time.time())
        )
        self.hand_over_with_the_profile_left()
        # apps/relevance/test_handover.py: the carry of its own moves the profile, rosa's reset goes ahead after
        # waiting for the carry's lease, the carry moves the press, the signal and the record, all from before the
        # reset, and a store fails as it starts forgetting them.
        self.patch(relevance_reset, "RESET_LEASE_WAIT_SECONDS", new=0.2)
        carry_presses, forget_before, resets, failed = (
            handover._carry_presses,
            handover._forget_before,
            [],
            [],
        )

        def reset_first(move, reset_date):
            if not resets:
                resets.append(self.reset(self.rosa, "team"))
            return carry_presses(move, reset_date)

        def fail_once(key, reset_date):
            if not failed:
                failed.append(key)
                raise AutoReconnect("the database is away")
            return forget_before(key, reset_date)

        with patch.object(handover, "_carry_presses", side_effect=reset_first), patch.object(
            handover, "_forget_before", side_effect=fail_once
        ):
            ran = self.run_carries()

        self.assertEqual(resets[0]["code"], 1, resets[0])
        self.assertEqual(
            ran,
            [
                (1, handover.CARRY_RETRY_SECONDS[0], handover.STORE_FAILED),
                (2, handover.CARRY_RETRY_SECONDS[1], handover.DONE),
            ],
        )
        self.assertIsNotNone(self.profile(self.marta, self.team_scope).reset_date)
        self.assertEqual(
            (
                self.presses_on(self.new),
                self.learned(self.marta, self.team_scope),
                self.relevance_redis.hexists(press_moves_key(*self.new), self.vote.story_hash),
            ),
            (set(), {}, False),
        )
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_press_record_written_again_while_the_carry_forgets_the_old_one_is_kept(self):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        old_record = self.press_record(self.rosa, time.time())
        self.relevance_redis.hset(press_moves_key(*self.old), self.vote.story_hash, old_record)
        self.hand_over_with_the_profile_left()
        # apps/relevance/test_handover.py: rosa's reset goes ahead while the carry of its own runs, so the carry
        # forgets the record from before it it moved; between reading that record and forgetting it, rosa presses
        # Council vote again, which writes its record anew.
        self.patch(relevance_reset, "RESET_LEASE_WAIT_SECONDS", new=0.2)
        carry_presses, from_before, resets, pressed_again = (
            handover._carry_presses,
            handover._from_before,
            [],
            [],
        )

        def reset_first(move, reset_date):
            if not resets:
                resets.append(self.reset(self.rosa, "team"))
            return carry_presses(move, reset_date)

        def press_again_once_read(name, entry, reset_date):
            if name == "press_records" and entry == old_record and not pressed_again:
                pressed_again.append(self.press_record(self.rosa, time.time() + 1))
                self.relevance_redis.hset(press_moves_key(*self.new), self.vote.story_hash, pressed_again[0])
            return from_before(name, entry, reset_date)

        with patch.object(handover, "_carry_presses", side_effect=reset_first), patch.object(
            handover, "_from_before", side_effect=press_again_once_read
        ):
            self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])

        self.assertEqual(resets[0]["code"], 1, resets[0])
        self.assertEqual(
            self.relevance_redis.hget(press_moves_key(*self.new), self.vote.story_hash), pressed_again[0]
        )
        self.nothing_of_the_team_on_the_previous_account()

    def test_an_undo_record_written_again_on_the_previous_account_while_a_pass_moves_it_reaches_the_new_owner(
        self,
    ):
        add_relevance_account(self.owner.pk)
        self.pressed(self.rosa, self.vote, 1)
        self.hand_over_to_the_finish()
        # apps/relevance/test_handover.py: a press of rosa's in a list, under way at the flip, writes its record on
        # the previous account after it, and writes it again just after the finish's scan reads it, and again just
        # after the carry of its own's first attempt reads it.
        old_records = press_moves_key(*self.old)
        records = [self.press_record(self.rosa, time.time() + seconds) for seconds in range(3)]
        self.relevance_redis.hset(old_records, self.ferry.story_hash, records[0])
        scan, written = redis.Redis.hscan, [records[0]]

        def write_again_once_read(client, name, *args, **kwargs):
            read = scan(client, name, *args, **kwargs)
            if name == old_records and len(written) < len(records):
                written.append(records[len(written)])
                self.relevance_redis.hset(old_records, self.ferry.story_hash, written[-1])
            return read

        with patch.object(redis.Redis, "hscan", write_again_once_read):
            self.finish()
            ran = self.run_carries()

        self.assertEqual(
            ran,
            [
                (1, handover.CARRY_RETRY_SECONDS[0], handover.UNDO_WRITTEN_AGAIN),
                (2, handover.CARRY_RETRY_SECONDS[1], handover.DONE),
            ],
        )
        self.assertEqual(
            self.relevance_redis.hget(press_moves_key(*self.new), self.ferry.story_hash), records[-1]
        )
        self.nothing_of_the_team_on_the_previous_account()

    def test_an_attempt_from_three_accounts_two_holding_nothing_takes_no_lease_of_theirs_and_tells_lists_once(
        self,
    ):
        self.leave_presses_behind()
        # apps/relevance/test_handover.py: a collection of the owner's team profile holds its lease through two
        # attempts of the carry of its own, while marta hands the team to rosa and rosa to tomas, so the third attempt
        # carries from the owner's account, which still holds the presses and the signal, and from marta's and rosa's,
        # which their own hand overs emptied.
        self.patch(handover, "COLLECTION_WAIT_SECONDS", new=0.2)
        with relevance_signals.profile_lease(self.old) as held:
            self.assertTrue(held)
            self.assertEqual(
                self.run_carries(asked_by_now=True),
                [(1, handover.CARRY_RETRY_SECONDS[0], handover.WAITING_FOR_COLLECTION)],
            )
            self.hand_over_from(self.marta, self.rosa)
            self.assertEqual(
                self.run_carries(asked_by_now=True),
                [(2, handover.CARRY_RETRY_SECONDS[1], handover.WAITING_FOR_COLLECTION)],
            )
            self.hand_over_from(self.rosa, self.tomas)
        # apps/relevance/test_handover.py: rosa's page sorts her list again each time it is told to, opening it anew,
        # as a page does.
        team_list = self.open_list(self.rosa, self.city, self.harbor)
        tell, reopened = handover._tell_lists, []

        def tell_and_reopen(r, move):
            told = tell(r, move)
            reopened.append(self.open_list(self.rosa, self.city, self.harbor))
            return told

        with self.round_trips() as trips, patch.object(handover, "_tell_lists", side_effect=tell_and_reopen):
            ran = self.run_carries()

        self.assertEqual(ran, [(3, handover.CARRY_RETRY_SECONDS[2], handover.DONE)])
        commands = [command for trip in trips for command in trip]
        team_leases = {
            command[1]
            for command in commands
            if command[0] == "SET" and command[1].startswith("RLVl:") and command[1].endswith(self.team_scope)
        }
        self.assertEqual(
            team_leases,
            {drain_lease_key(*self.old), drain_lease_key(*self.key(self.tomas, self.team_scope))},
        )
        self.assertEqual(
            [(command[1], command[2]) for command in commands if command[0] == "PUBLISH"],
            [(self.rosa.username, "relevance:ranked:%s" % team_list)],
        )
        self.everything_on(self.tomas, self.owner, self.marta, self.rosa)

    def leave_a_signal_without_a_profile(self):
        """tomas's read of Harbor fair as the team's signal on the owner's account with no profile of the team on
        either account, and a hand over that leaves it there for a carry of its own."""
        from apps.relevance import tasks as relevance_tasks

        add_relevance_account(self.owner.pk)
        self.read(self.tomas, (self.fair, 40))
        # apps/relevance/test_handover.py: the collection writes tomas's read as a signal and stops on a store before
        # it counts the team's profile used, which is what makes the profile; and the hand over's carry of the signal
        # fails at the flip and at the finish.
        with patch.object(
            relevance_tasks, "mark_profile_used", side_effect=AutoReconnect("the database is away")
        ):
            with self.assertRaises(AutoReconnect):
                self.collect(self.old)
        self.signal = {("tomas", "Harbor fair", "read"): (40, False)}
        self.assertEqual(
            (self.learned(self.owner, self.team_scope), self.profile(self.owner, self.team_scope)),
            (self.signal, None),
        )
        with patch.object(handover, "_carry_signals", side_effect=AutoReconnect("the database is away")):
            self.hand_over()
        self.assertFalse(TeamStateMove.objects.filter(team=self.team).exists())

    def the_signal_teaches_a_profile_on_marta(self):
        """The signal on marta's account with a profile of the team there and its rebuild asked for, which finds the
        profile, and nothing of the team on the owner's account."""
        self.assertEqual(self.learned(self.marta, self.team_scope), self.signal)
        self.assertIsNotNone(self.profile(self.marta, self.team_scope))
        self.assertIsNotNone(self.relevance_redis.zscore(REFRESH_REQUESTS_KEY, profile_member(*self.new)))
        self.assertNotEqual(builder.refresh_profile(self.new), builder.NO_PROFILE)
        self.nothing_of_the_team_on_the_previous_account()

    def test_a_carry_of_its_own_that_moves_signals_where_no_profile_exists_makes_one_and_asks_for_its_rebuild(
        self,
    ):
        self.leave_a_signal_without_a_profile()

        self.assertEqual(self.run_carries(), [(1, handover.CARRY_RETRY_SECONDS[0], handover.DONE)])

        self.the_signal_teaches_a_profile_on_marta()

    def test_a_carry_of_its_own_whose_making_of_the_profile_fails_makes_it_when_run_again_from_an_emptied_account(
        self,
    ):
        self.leave_a_signal_without_a_profile()
        # apps/relevance/test_handover.py: the first attempt moves the signal to marta's account, which empties the
        # owner's, and fails on a store as it makes the profile; the second finds nothing of the team to move.
        make, failed = handover.mark_profile_used, []

        def fail_once(key):
            if not failed:
                failed.append(key)
                raise AutoReconnect("the database is away")
            return make(key)

        with patch.object(handover, "mark_profile_used", side_effect=fail_once):
            ran = self.run_carries()

        self.assertEqual(
            ran,
            [
                (1, handover.CARRY_RETRY_SECONDS[0], handover.STORE_FAILED),
                (2, handover.CARRY_RETRY_SECONDS[1], handover.DONE),
            ],
        )
        self.the_signal_teaches_a_profile_on_marta()
