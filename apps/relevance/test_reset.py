"""Resetting relevance (apps/relevance/reset.py, POST /relevance/reset): a profile forgets exactly what it learned, its
presses, signals, waiting reads, learned data, kept scores and open lists, and nothing of the other profile, of
training, saves or read state; it learns only from what is done after; any teammate may reset the team's, which the
team's Activity records; and nothing is reset without the typed word."""

import datetime
import json
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.test import SimpleTestCase, TestCase

from apps.analyzer.models import MClassifierTitle
from apps.reader.models import UserSubscription
from apps.relevance import builder
from apps.relevance import reset as relevance_reset
from apps.relevance import signals as relevance_signals
from apps.relevance import vectors
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.learned import learned_profile
from apps.relevance.models import (
    REFRESH_REQUESTS_KEY,
    RELEVANCE_ACCOUNTS_KEY,
    SCOPE_PERSONAL,
    WAITING_PROFILES_KEY,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    cleared_presses_key,
    profile_member,
    rescore_claim_key,
    rescore_sites_key,
    scored_sites_key,
    snapshot_info_key,
    snapshot_key,
    waiting_reads_key,
)
from apps.relevance.scorer import score_stories
from apps.relevance.signals import collect_signals, profile_lease
from apps.relevance.test_why import WhyMixin
from apps.rss_feeds.models import MStarredStory, MStory
from apps.team.models import TeamActivity

# apps/relevance/test_reset.py: each class's own block of account, site and team ids.
RESET_IDS = (("auth_user", 916960), ("feeds", 991006960), ("team_team", 916960))
LEARNING_IDS = (("auth_user", 916970), ("feeds", 991006970), ("team_team", 916970))
TEAM_RESET_IDS = (("auth_user", 916980), ("feeds", 991006980), ("team_team", 916980))


class ResetMixin(WhyMixin):
    def reset(self, user, scope, confirm="reset"):
        return self.relevance(user, "reset", scope=scope, confirm=confirm)

    def open_list(self, user, *feeds):
        """The snapshot of a list opened in relevance order."""
        UserSubscription.objects.filter(user=user).update(unread_count_neutral=1, needs_unread_recalc=True)
        answer = self.river(user, *feeds, order="relevance")
        self.assertEqual(answer["order"], "relevance", answer)
        return answer["relevance_snapshot"]

    def listening(self, *users):
        listener = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pubsub()
        listener.subscribe(*[user.username for user in users])
        self.addCleanup(listener.close)
        return listener

    def told(self, listener, snapshots):
        """{(username, message)} of what the listener hears about these snapshots within a few seconds."""
        heard = set()
        deadline = time.time() + 5
        while time.time() < deadline and len(heard) < len(snapshots):
            message = listener.get_message(timeout=0.5)
            if not message or message["type"] != "message":
                continue
            data, channel = message["data"], message["channel"]
            data = data.decode("utf-8") if isinstance(data, bytes) else data
            channel = channel.decode("utf-8") if isinstance(channel, bytes) else channel
            if data.split(":")[-1] in snapshots:
                heard.add((channel, data))
        return heard

    def held(self, user, snapshot):
        return bool(
            self.relevance_redis.exists(snapshot_key(user.pk, snapshot), snapshot_info_key(user.pk, snapshot))
        )

    def learned_from(self, account, scope=SCOPE_PERSONAL):
        """{story title: kind} of the examples a profile learned from."""
        return {
            self.story_titles[example.story_hash]: example.kind
            for example in self.profile(account, scope).examples
        }

    def profile_state(self, key):
        """What a profile keeps: its presses and signals by story title, whether reads wait for it, whether it has kept
        scores, and what it learned (its revision and examples)."""
        learned = learned_profile(key)
        profile = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).first()
        return {
            "presses": sorted(
                self.story_titles[press.story_hash]
                for press in MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope)
            ),
            "signals": sorted(
                (self.story_titles[signal.story_hash], signal.kind)
                for signal in MRelevanceSignal.objects(account_id=key.account_id, scope=key.scope)
            ),
            "waiting": bool(self.relevance_redis.exists(waiting_reads_key(*key))),
            "scores": bool(self.relevance_redis.exists(scored_sites_key(*key))),
            "revision": learned.revision,
            "examples": len(profile.examples) if profile else None,
        }


class Test_RelevanceReset(ResetMixin, TestCase):
    first_ids = RESET_IDS

    def test_a_reset_forgets_its_own_profile_alone_and_leaves_training_saves_and_read_state(self):
        own = self.key(self.owner)
        team = RelevanceProfileKey(self.owner.pk, self.team_scope)
        storm, saved, waiting, read = (
            self.story(self.weather, title) for title in ("Storm", "Saved", "Wait", "Read")
        )
        regatta, notes = self.story(self.harbor, "Regatta"), self.story(self.harbor, "Notes")
        self.train_title(self.owner, self.weather, "storm", 1)
        self.pressed(self.owner, storm, 1)
        self.pressed(self.rosa, regatta, 1)
        self.save(self.owner, saved)
        self.signal_document(self.owner, SCOPE_PERSONAL, self.owner, read.story_hash, kind="read")
        self.signal_document(self.owner, self.team_scope, self.rosa, notes.story_hash, kind="read")
        self.mark_read(self.owner, read)
        for key in (own, team):
            self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        for person, story in ((self.owner, waiting), (self.rosa, regatta)):
            # apps/relevance/test_reset.py: other test runs on this machine empty the set of accounts using relevance.
            add_relevance_account(self.owner.pk)
            self.read(person, (story, 40))
        score_stories(own, self.formatted(storm, saved))
        score_stories(team, self.formatted(regatta, notes))
        lists = {
            "owner own": (self.owner, self.open_list(self.owner, self.weather)),
            "owner team": (self.owner, self.open_list(self.owner, self.harbor)),
            "rosa team": (self.rosa, self.open_list(self.rosa, self.harbor)),
            # apps/relevance/test_reset.py: All Site Stories, a list that names no sites and holds every site read.
            "owner all": (self.owner, self.open_list(self.owner)),
        }
        # apps/relevance/test_reset.py: sites waiting for a rescoring after training changed, and claimed by one.
        rescoring = {}
        for name, key in (("own", own), ("team", team)):
            self.relevance_redis.sadd(rescore_sites_key(*key), str(self.weather.pk))
            self.relevance_redis.hset(
                rescore_claim_key(*key),
                mapping={"run": "a run", "at": time.time(), "sites": str(self.harbor.pk)},
            )
            rescoring[name] = (rescore_sites_key(*key), rescore_claim_key(*key))
        before = {"own": self.profile_state(own), "team": self.profile_state(team)}
        self.assertEqual(
            before["own"],
            {
                "presses": ["Storm"],
                "signals": [("Read", "read"), ("Saved", "save")],
                "waiting": True,
                "scores": True,
                "revision": 1,
                "examples": 3,
            },
        )
        listener = self.listening(self.owner, self.rosa)

        # apps/relevance/test_reset.py: without the typed word nothing is forgotten.
        for confirm in ("", "yes"):
            refused = self.reset(self.owner, "personal", confirm=confirm)
            self.assertEqual((refused["code"], refused["reason"]), (-1, "not_confirmed"))
        self.assertEqual(self.profile_state(own), before["own"])

        with self.redis_commands() as commands:
            answer = self.reset(self.owner, "personal", confirm=" Reset ")
        self.assertEqual((answer["code"], answer["scope"]), (1, "personal"))

        self.assertEqual(
            self.profile_state(own),
            {"presses": [], "signals": [], "waiting": False, "scores": False, "revision": 0, "examples": 0},
        )
        self.assertEqual(self.profile_state(team), before["team"])
        self.assertEqual(
            {name: self.relevance_redis.exists(*keys) for name, keys in rescoring.items()},
            {"own": 0, "team": 2},
        )
        self.assertTrue(
            MRelevanceProfile.objects.get(account_id=self.owner.pk, scope=SCOPE_PERSONAL).reset_date
        )
        self.assertEqual(
            {name: self.held(user, snapshot) for name, (user, snapshot) in lists.items()},
            {"owner own": False, "owner team": True, "rosa team": True, "owner all": False},
        )
        self.assertEqual(
            self.told(listener, {snapshot for _, snapshot in lists.values()}),
            {
                (self.owner.username, "relevance:ranked:%s" % lists["owner own"][1]),
                (self.owner.username, "relevance:ranked:%s" % lists["owner all"][1]),
            },
        )
        # apps/relevance/test_reset.py: training, saves and read state stay, and the account still uses relevance
        # (read from the reset's own commands, since other test runs on this machine share the set of accounts).
        self.assertTrue(MClassifierTitle.objects(user_id=self.owner.pk, title="storm"))
        self.assertTrue(MStarredStory.objects(user_id=self.owner.pk, story_hash=saved.story_hash))
        self.assertEqual(
            self.read_states(self.river(self.owner, self.weather, read_filter="all")["stories"])["Read"], 1
        )
        self.assertIn(
            [RELEVANCE_ACCOUNTS_KEY, str(self.owner.pk)],
            [command[1:2] + command[3:4] for command in commands if command[0] == "ZADD"],
        )

    def test_a_reset_forgets_the_undo_of_presses_cleared_before_it_and_keeps_those_cleared_after_and_the_others(
        self,
    ):
        storm, gale = self.story(self.weather, "Storm"), self.story(self.weather, "Gale")
        regatta = self.story(self.harbor, "Regatta")
        own, team = (cleared_presses_key(self.owner.pk, scope) for scope in (SCOPE_PERSONAL, self.team_scope))
        for key in (own, team):
            self.addCleanup(self.relevance_redis.delete, key)
        self.pressed(self.owner, storm, 1)
        self.pressed(self.owner, gale, -1)
        self.pressed(self.rosa, regatta, 1)
        # apps/relevance/test_reset.py: the three stories are gone, so each cleared press keeps what restores it.
        MStory.objects(story_hash__in=[storm.story_hash, gale.story_hash, regatta.story_hash]).delete()
        self.pressed(self.owner, storm, 0)
        self.pressed(self.rosa, regatta, 0)
        self.relevance_redis.hset(own, "%s:000000" % self.weather.pk, "kept with no time")
        forget_waiting_reads = relevance_reset._forget_waiting_reads

        def gale_cleared_meanwhile(r, key, moment):
            """The person, on another device, clears a press once the reset has replaced the profile, and an entry
            appears whose time, after the moment, carries more than a clear writes."""
            self.pressed(self.owner, gale, 0)
            broken = dict(title="Broken", permalink="", author="", date=None)
            broken["cleared"] = datetime.datetime.utcnow().isoformat() + "broken"
            self.relevance_redis.hset(own, "%s:000001" % self.weather.pk, json.dumps(broken))
            return forget_waiting_reads(r, key, moment)

        with patch.object(relevance_reset, "_forget_waiting_reads", side_effect=gale_cleared_meanwhile):
            self.assertEqual(self.reset(self.owner, "personal")["code"], 1)

        self.assertEqual(
            (self.relevance_redis.hkeys(own), self.relevance_redis.hkeys(team)),
            ([gale.story_hash], [regatta.story_hash]),
        )
        self.assertGreater(self.relevance_redis.ttl(own), 0)
        # apps/relevance/test_reset.py: pressing the story again, the Undo, restores the press cleared since the
        # reset, and finds nothing of the one cleared before it.
        self.assertEqual(self.press(self.owner, gale, -1)["code"], 1)
        self.assertEqual(self.press(self.owner, storm, 1)["reason"], "not_found")
        self.assertEqual(self.profile_state(self.key(self.owner))["presses"], ["Gale"])


class Test_RelevanceResetLearning(ResetMixin, TestCase):
    first_ids = LEARNING_IDS

    def test_after_a_reset_what_was_saved_before_teaches_nothing_and_what_is_done_after_does(self):
        user, site = self.solo["archive"]
        key = self.key(user)
        self.indexed(site)
        self.recent_stories(site, 24, axis=0)
        saved, read, pressed, noted, after = (
            self.embed(self.story(site, title), 1.0, offset=offset)
            for title, offset in (
                ("Saved", 40),
                ("Read", 60),
                ("Pressed", 80),
                ("Noted", 100),
                ("After", 120),
            )
        )
        self.save(user, saved)
        self.signal_document(user, SCOPE_PERSONAL, user, read.story_hash, kind="read")
        self.press_document(user, SCOPE_PERSONAL, user, pressed.story_hash, 1)
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        self.assertEqual(
            {self.story_titles[hash_]: kind for hash_, kind in self.example_kinds(user).items()},
            {"Saved": "save", "Read": "read", "Pressed": "more"},
        )
        # apps/relevance/test_reset.py: this process holds what the profile learned, as a server would.
        self.assertIsNotNone(learned_profile(key).positive)

        self.assertEqual(self.reset(user, "personal")["code"], 1)
        reset_date = MRelevanceProfile.objects.get(account_id=user.pk, scope=SCOPE_PERSONAL).reset_date
        # apps/relevance/test_reset.py: what a collection running while the reset ran could write after it: a read it
        # had already taken, and a read still noted from before.
        straggler = self.signal_document(user, SCOPE_PERSONAL, user, read.story_hash, kind="read")
        straggler.update(set__date=reset_date - datetime.timedelta(minutes=1))
        before = int(time.time()) - 600
        self.relevance_redis.lpush(
            waiting_reads_key(user.pk, SCOPE_PERSONAL), "%s|40|%s|%s" % (noted.story_hash, user.pk, before)
        )
        self.relevance_redis.sadd(WAITING_PROFILES_KEY, profile_member(user.pk, SCOPE_PERSONAL))

        changes = collect_signals(key)

        # apps/relevance/test_reset.py: the story saved before the reset is still saved and teaches nothing, and what
        # was read before it is gone once the collection ends.
        self.assertTrue(MStarredStory.objects(user_id=user.pk, story_hash=saved.story_hash))
        self.assertNotIn("saves_added", changes)
        self.assertEqual(MRelevanceSignal.objects(account_id=user.pk).count(), 0)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        self.assertEqual(self.example_kinds(user), {})
        self.assertIsNone(learned_profile(key).positive)

        # apps/relevance/test_reset.py: what is done after the reset teaches as always.
        self.pressed(user, after, 1)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        self.assertEqual(
            {self.story_titles[hash_]: kind for hash_, kind in self.example_kinds(user).items()},
            {"After": "more"},
        )

    def test_after_a_reset_a_sites_habits_count_only_what_is_published_and_read_after(self):
        user, site = self.solo["archive"]
        quiet = self.site("quiet")
        self.own_folders(user, [site.pk, quiet.pk])
        read = [self.story(site, "Read %s" % number, days_ago=2) for number in range(6)]
        for number in range(6):
            self.story(quiet, "Quiet %s" % number, days_ago=2)
        self.mark_read(user, *read[:5])
        self.start(user)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        self.assertGreater(learned_profile(self.key(user)).affinity.get(site.pk, 0), 0)

        self.assertEqual(self.reset(user, "personal")["code"], 1)
        self.assertEqual(self.rebuild(user), builder.REBUILT)

        # apps/relevance/test_reset.py: the stories read before the reset stay read, and teach the site's habits
        # nothing.
        self.assertEqual(dict(learned_profile(self.key(user)).affinity), {})

    def test_a_press_or_signal_from_before_a_reset_still_there_teaches_nothing_and_asking_again_forgets_it(
        self,
    ):
        user, site = self.solo["archive"]
        key = self.key(user)
        old_press, old_read, new_press = (
            self.story(site, title) for title in ("Old press", "Old read", "New")
        )
        self.pressed(user, old_press, 1)
        self.assertEqual(self.reset(user, "personal")["code"], 1)
        reset_date = self.profile(user).reset_date
        # apps/relevance/test_reset.py: what a reset stopped before its deletes leaves, dated a second before its
        # moment.
        just_before = reset_date - datetime.timedelta(seconds=1)
        self.press_document(user, SCOPE_PERSONAL, user, old_press.story_hash, 1, updated_date=just_before)
        self.signal_document(user, SCOPE_PERSONAL, user, old_read.story_hash, kind="read").update(
            set__date=just_before
        )
        self.pressed(user, new_press, 1)

        # apps/relevance/test_reset.py: another collection holds the profile, so the rebuild learns from what is
        # stored, as it does then, without the collection's own removal of signals from before the reset.
        with profile_lease(key) as collecting:
            self.assertTrue(collecting)
            self.assertEqual(self.rebuild(user), builder.REBUILT)
        self.assertEqual(self.learned_from(user), {"New": "more"})

        self.assertEqual(self.reset(user, "personal")["code"], 1)
        self.assertEqual((self.profile_state(key)["presses"], self.profile_state(key)["signals"]), ([], []))

    def test_a_rebuild_under_way_when_its_profile_is_reset_publishes_nothing_whenever_it_read_the_profile(
        self,
    ):
        profile_sites = builder.profile_sites
        stored_vectors = vectors.story_vectors.side_effect
        resets = []

        def reset_then(user, carry_on):
            """carry_on, once the person has reset their profile while this rebuild holds its lease."""

            def meanwhile(*args, **kwargs):
                if not resets:
                    resets.append(None)
                    resets[0] = self.reset(user, "personal")
                return carry_on(*args, **kwargs)

            return meanwhile

        # apps/relevance/test_reset.py: on two profiles never built, a rebuild that has read the profile and not yet
        # begun, and one that has begun and read the press it learns from, its search for embeddings under way.
        pauses = {
            "archive": lambda user: patch.object(
                builder, "profile_sites", side_effect=reset_then(user, profile_sites)
            ),
            "pro": lambda user: patch.object(
                vectors.story_vectors, "side_effect", reset_then(user, stored_vectors)
            ),
        }
        for plan, pause in pauses.items():
            user, site = self.solo[plan]
            with self.subTest(plan=plan):
                resets.clear()
                self.pressed(user, self.story(site, "Liked"), 1)
                with patch.object(relevance_reset, "RESET_LEASE_WAIT_SECONDS", 0.05), pause(user):
                    self.assertEqual(self.rebuild(user), builder.SUPERSEDED)
                self.assertEqual(resets[0]["code"], 1)
                profile = self.profile(user)
                self.assertEqual(
                    (
                        profile.revision,
                        profile.state,
                        profile.examples,
                        learned_profile(self.key(user)).revision,
                    ),
                    (None, None, [], 0),
                )
                self.assertEqual(self.rebuild(user), builder.REBUILT)
                self.assertEqual(self.learned_from(user), {})

    def test_a_rebuild_or_a_collection_asked_for_while_a_reset_replaces_the_profile_waits_for_it(self):
        user, site = self.solo["archive"]
        key = self.key(user)
        self.pressed(user, self.story(site, "Before"), 1)
        self.relevance_redis.zrem(REFRESH_REQUESTS_KEY, profile_member(*key))
        replace_profile = relevance_reset._replace_profile
        meanwhile = []

        def while_a_rebuild_and_a_collection_are_asked(asked_key, reset_date):
            meanwhile.append(builder.refresh_profile(asked_key))
            meanwhile.append(collect_signals(asked_key))
            return replace_profile(asked_key, reset_date)

        with patch.object(
            relevance_reset, "_replace_profile", side_effect=while_a_rebuild_and_a_collection_are_asked
        ):
            self.assertEqual(self.reset(user, "personal")["code"], 1)

        # apps/relevance/test_reset.py: the rebuild asks again for later, and the collection, held off, leaves the
        # profile to the next.
        self.assertEqual(meanwhile, [builder.BUSY, None])
        self.assertIsNotNone(self.relevance_redis.zscore(REFRESH_REQUESTS_KEY, profile_member(*key)))
        self.assertIsNone(self.profile(user).revision)

    def test_a_shorter_read_collected_while_a_reset_runs_is_kept_and_the_longer_one_from_before_is_not(self):
        user, site = self.solo["archive"]
        key = self.key(user)
        forget_before = relevance_reset._forget_before
        read_again = {}

        def collect_now():
            """The person reads the stories again, and the collection drains it, as the reset runs."""
            add_relevance_account(user.pk)
            self.read(user, *read_again.items())
            self.assertTrue(collect_signals(key))

        def collected_then_deleted(asked_key, reset_date):
            collect_now()
            return forget_before(asked_key, reset_date)

        def deleted_then_collected(asked_key, reset_date):
            deleted = forget_before(asked_key, reset_date)
            collect_now()
            return deleted

        for order, meanwhile in (
            ("collected first", collected_then_deleted),
            ("deleted first", deleted_then_collected),
        ):
            with self.subTest(order=order):
                # apps/relevance/test_reset.py: two stories read for 40 seconds before the reset, then read again
                # once the reset has begun, the one for less time, the other for a few seconds, which is an open.
                ferry, tide = self.story(site, "Ferry %s" % order), self.story(site, "Tide %s" % order)
                for story in (ferry, tide):
                    self.signal_document(user, SCOPE_PERSONAL, user, story.story_hash, kind="read")
                read_again.clear()
                read_again.update({ferry: 33, tide: 10})

                with patch.object(relevance_reset, "_forget_before", side_effect=meanwhile):
                    self.assertEqual(self.reset(user, "personal")["code"], 1)

                reset_date = self.profile(user).reset_date
                signals = MRelevanceSignal.objects(account_id=user.pk, scope=SCOPE_PERSONAL)
                self.assertEqual(
                    {
                        (self.story_titles[signal.story_hash], signal.kind, signal.seconds)
                        for signal in signals
                    },
                    {(ferry.story_title, "read", 33), (tide.story_title, "open", 10)},
                )
                self.assertTrue(all(signal.date >= reset_date for signal in signals))

    def test_a_reset_walks_the_undo_of_cleared_presses_a_batch_at_a_time_judging_each_entry_as_it_drops_it(
        self,
    ):
        user, site = self.solo["archive"]
        kept = cleared_presses_key(user.pk, SCOPE_PERSONAL)
        self.addCleanup(self.relevance_redis.delete, kept)

        def entry(number, cleared):
            """What a cleared press keeps of a story, as apps/relevance/feedback.py _keep_cleared writes it."""
            return json.dumps(
                {
                    "title": "Story %s" % number,
                    "permalink": "https://own.example/story-%s" % number,
                    "author": "",
                    "date": None,
                    "cleared": cleared,
                }
            )

        ten_minutes_ago = (datetime.datetime.utcnow() - datetime.timedelta(minutes=10)).isoformat()
        old = {"%s:%06d" % (site.pk, number): entry(number, ten_minutes_ago) for number in range(12)}
        self.relevance_redis.hset(kept, mapping=old)
        self.relevance_redis.expire(kept, 3600)
        since = {}
        forget_waiting_reads = relevance_reset._forget_waiting_reads
        forget_cleared_batch = relevance_reset._forget_cleared_batch
        batches = []

        def cleared_meanwhile(r, key, moment):
            """Presses cleared once the reset has replaced the profile."""
            now = datetime.datetime.utcnow().isoformat()
            since.update({"%s:%06d" % (site.pk, number): entry(number, now) for number in range(100, 112)})
            self.relevance_redis.hset(kept, mapping=since)
            return forget_waiting_reads(r, key, moment)

        def cleared_again_after_the_first_batch(r, hash_key, cursor, moment):
            """After the walk's first step, a press is cleared again on a story whose entry it hasn't reached."""
            walked = forget_cleared_batch(r, hash_key, cursor, moment)
            not_reached = [field for field in sorted(old) if self.relevance_redis.hexists(kept, field)]
            if not batches and not_reached:
                since[not_reached[0]] = entry(0, datetime.datetime.utcnow().isoformat())
                self.relevance_redis.hset(kept, not_reached[0], since[not_reached[0]])
            batches.append(walked)
            return walked

        with patch.object(relevance_reset, "CLEARED_BATCH", 5), patch.object(
            relevance_reset, "_forget_waiting_reads", side_effect=cleared_meanwhile
        ), patch.object(
            relevance_reset, "_forget_cleared_batch", side_effect=cleared_again_after_the_first_batch
        ):
            self.assertEqual(self.reset(user, "personal")["code"], 1)

        self.assertGreater(len(batches), 1)
        self.assertEqual(len(since), 13)
        self.assertEqual(self.relevance_redis.hgetall(kept), since)
        self.assertGreater(self.relevance_redis.ttl(kept), 0)

    def test_the_collection_counts_signals_from_before_the_reset_by_what_its_own_delete_removed(self):
        user, site = self.solo["archive"]
        key = self.key(user)
        self.assertEqual(self.reset(user, "personal")["code"], 1)
        reset_date = self.profile(user).reset_date

        def left_from_before(title):
            """A save signal dated before the reset that its delete hasn't reached yet."""
            story = self.story(site, title)
            self.signal_document(user, SCOPE_PERSONAL, user, story.story_hash, kind="save").update(
                set__date=reset_date - datetime.timedelta(seconds=1)
            )

        left_from_before("Old one")
        left_from_before("Old two")
        self.save(user, self.story(site, "Saved since"))
        story_fields = relevance_signals._story_fields
        deleted = []

        def the_reset_deletes_meanwhile(row):
            """The reset's own delete runs once the mirror has found the signals and before it writes."""
            if not deleted:
                deleted.append(relevance_reset._forget_before(key, reset_date))
            return story_fields(row)

        with patch.object(relevance_signals, "_story_fields", side_effect=the_reset_deletes_meanwhile):
            changes = collect_signals(key)
        self.assertEqual((deleted, changes["saves_added"]), ([(0, 2)], 1))
        self.assertNotIn("before_reset_removed", changes)

        left_from_before("Old three")
        self.assertEqual(collect_signals(key)["before_reset_removed"], 1)

    def test_two_resets_at_once_leave_one_profile_reset_at_the_later_moment_with_nothing_from_before(self):
        user, site = self.solo["archive"]
        key = self.key(user)
        self.pressed(user, self.story(site, "Before"), 1)
        self.assertEqual(self.rebuild(user), builder.REBUILT)
        replace_profile = relevance_reset._replace_profile
        later = []

        def while_another_resets(asked_key, reset_date):
            if not later:
                later.append(None)
                later[0] = self.reset(user, "personal")
            return replace_profile(asked_key, reset_date)

        with patch.object(relevance_reset, "RESET_LEASE_WAIT_SECONDS", 0.05), patch.object(
            relevance_reset, "_replace_profile", side_effect=while_another_resets
        ) as replacing:
            self.assertEqual(self.reset(user, "personal")["code"], 1)

        self.assertEqual(later[0]["code"], 1)
        first, second = [replaced.args[1] for replaced in replacing.call_args_list]
        self.assertLess(first, second)
        profiles = MRelevanceProfile.objects(account_id=user.pk, scope=SCOPE_PERSONAL)
        self.assertEqual([profile.reset_date for profile in profiles], [second])
        self.assertEqual(
            self.profile_state(key),
            {"presses": [], "signals": [], "waiting": False, "scores": False, "revision": 0, "examples": 0},
        )

    def example_kinds(self, user):
        return {example.story_hash: example.kind for example in self.profile(user).examples}


class Test_RelevanceTeamReset(ResetMixin, TestCase):
    first_ids = TEAM_RESET_IDS

    def test_any_teammate_resets_the_teams_relevance_and_the_activity_names_them(self):
        own = self.key(self.owner)
        harbor, rival, weather = (
            self.story(self.harbor, "Harbor news"),
            self.story(self.rival, "Rival news"),
            self.story(self.weather, "Storm"),
        )
        self.pressed(self.rosa, harbor, 1)
        self.pressed(self.marta, rival, -1)
        self.pressed(self.owner, weather, 1)
        self.signal_document(self.owner, self.team_scope, self.rosa, harbor.story_hash, kind="read")
        lists = {
            "rosa team": (self.rosa, self.open_list(self.rosa, self.harbor)),
            "rosa own": (self.rosa, self.open_list(self.rosa, self.hers)),
            "marta rival": (self.marta, self.open_list(self.marta, self.rival)),
            "owner own": (self.owner, self.open_list(self.owner, self.weather)),
            # apps/relevance/test_reset.py: rosa's All Site Stories holds the team sites she sees.
            "rosa all": (self.rosa, self.open_list(self.rosa)),
        }
        listener = self.listening(self.rosa, self.marta, self.owner)
        # apps/relevance/test_reset.py: someone on no team has no team's relevance to reset.
        solo = self.solo["archive"][0]
        self.assertEqual(self.reset(solo, "team")["reason"], "no_team")

        # apps/relevance/test_reset.py: tomas, a member who doesn't see Competitors, resets the whole team's.
        self.assertEqual(self.reset(self.tomas, "team")["code"], 1)

        self.assertEqual(
            MRelevanceFeedback.objects(account_id=self.owner.pk, scope=self.team_scope).count(), 0
        )
        self.assertEqual(MRelevanceSignal.objects(account_id=self.owner.pk, scope=self.team_scope).count(), 0)
        self.assertEqual(self.profile_state(own)["presses"], ["Storm"])
        activity = TeamActivity.objects.filter(team=self.team).latest("pk")
        self.assertEqual(
            (activity.action, activity.actor_id, activity.details), ("relevance_reset", self.tomas.pk, {})
        )
        self.assertEqual(
            {name: self.held(user, snapshot) for name, (user, snapshot) in lists.items()},
            {
                "rosa team": False,
                "rosa own": True,
                "marta rival": False,
                "owner own": True,
                "rosa all": False,
            },
        )
        self.assertEqual(
            self.told(listener, {snapshot for _, snapshot in lists.values()}),
            {
                (self.rosa.username, "relevance:ranked:%s" % lists["rosa team"][1]),
                (self.rosa.username, "relevance:ranked:%s" % lists["rosa all"][1]),
                (self.marta.username, "relevance:ranked:%s" % lists["marta rival"][1]),
            },
        )

    def test_presses_reads_and_signals_recorded_while_a_reset_runs_are_kept_and_teach_the_next_rebuild(self):
        own, team = self.key(self.owner), self.key(self.owner, self.team_scope)
        weather = {title: self.story(self.weather, title) for title in ("Storm", "Pressed", "Read")}
        harbor = {
            title: self.story(self.harbor, title) for title in ("Regatta", "Switched", "Pressed", "Read")
        }
        harbor["Noted"] = self.story(self.harbor, "Noted")
        self.pressed(self.owner, weather["Storm"], 1)
        self.signal_document(self.owner, SCOPE_PERSONAL, self.owner, weather["Storm"].story_hash, kind="read")
        self.pressed(self.rosa, harbor["Regatta"], 1)
        self.pressed(self.marta, harbor["Switched"], 1)
        self.signal_document(
            self.owner, self.team_scope, self.rosa, harbor["Regatta"].story_hash, kind="read"
        )
        forget_waiting_reads = relevance_reset._forget_waiting_reads

        def while_it_runs(r, key, moment):
            """What the person, on another device, or a teammate does once the reset has replaced the profile and
            before it forgets anything: a press, a switch of a press made before the reset, a read noted with its
            reading time, and a signal a collection writes for a read noted since."""
            if key == own:
                self.pressed(self.owner, weather["Pressed"], 1)
                add_relevance_account(self.owner.pk)
                self.read(self.owner, (weather["Read"], 40))
            else:
                self.pressed(self.rosa, harbor["Pressed"], 1)
                self.pressed(self.rosa, harbor["Switched"], -1)
                add_relevance_account(self.owner.pk)
                self.read(self.rosa, (harbor["Read"], 40))
                self.signal_document(self.owner, self.team_scope, self.tomas, harbor["Noted"].story_hash)
            return forget_waiting_reads(r, key, moment)

        with patch.object(relevance_reset, "_forget_waiting_reads", side_effect=while_it_runs):
            self.assertEqual(self.reset(self.owner, "personal")["code"], 1)
            self.assertEqual(self.reset(self.tomas, "team")["code"], 1)

        self.assertEqual(
            {name: self.profile_state(key) for name, key in (("own", own), ("team", team))},
            {
                "own": {
                    "presses": ["Pressed"],
                    "signals": [],
                    "waiting": True,
                    "scores": False,
                    "revision": 0,
                    "examples": 0,
                },
                "team": {
                    "presses": ["Pressed", "Switched"],
                    "signals": [("Noted", "read")],
                    "waiting": True,
                    "scores": False,
                    "revision": 0,
                    "examples": 0,
                },
            },
        )
        for key in (own, team):
            self.assertEqual(builder.refresh_profile(key), builder.REBUILT)
        self.assertEqual(self.learned_from(self.owner), {"Pressed": "more", "Read": "read"})
        self.assertEqual(
            self.learned_from(self.owner, self.team_scope),
            {"Pressed": "more", "Switched": "less", "Read": "read", "Noted": "read"},
        )


class Test_RelevanceResetMoment(SimpleTestCase):
    def test_a_reset_waits_for_its_moment_even_when_the_clock_passes_it_between_two_readings(self):
        # apps/relevance/test_reset.py: the clock reads 0.05 seconds short of the moment, then 0.01 past it.
        readings = iter([1000.9, 1000.95, 1001.01])
        slept = []

        class Clock:
            @staticmethod
            def time():
                return next(readings, 1001.02)

            @staticmethod
            def sleep(seconds):
                slept.append(seconds)
                # apps/relevance/test_reset.py: the real wait, which refuses a negative one.
                time.sleep(seconds)

        with patch.object(relevance_reset, "time", Clock):
            self.assertEqual(relevance_reset._moment(), 1001)
        self.assertEqual([round(seconds, 2) for seconds in slept], [0.05])
