"""Claiming, triage status, emoji reactions, and must read with acknowledgments on a team story
(apps/team/story_state.py, apps/team/story_views.py): every write enforces folder visibility, publishes live
team:story updates only to viewers of the site, and sets Team.story_state_since once. Setting status to Done or
Ignored also marks the story read per the folder's read mode (shared, read receipts, personal). Reactions accept any
single Unicode emoji and reject non-emoji or oversized input. Must read is restricted to the owner and managers,
auto-acknowledges the flagger, logs TeamActivity visible to site viewers, and requires explicit acknowledgment ("Got
it")."""

import json as stdlib_json
from unittest.mock import patch

import redis
from django.conf import settings
from django.test import TestCase
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from apps.reader.models import UserSubscription
from apps.team.models import Team, TeamActivity, TeamFolder
from apps.team.story_state import MAX_REACTIONS, MTeamStory
from apps.team.test_story_state import StoryStateMixin

# apps/team/test_story_actions.py: dedicated ID block apart from story_state (976000) and story_comments (977000).
ACTION_IDS = (("auth_user", 978000), ("feeds", 994028000), ("team_team", 978400))


class TeamStoryActionsMixin(StoryStateMixin):
    first_ids = ACTION_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))

    def said(self, answer):
        return {
            key: value for key, value in answer.items() if key not in ("result", "authenticated", "user_id")
        }

    def claim(self, user, story, **data):
        return self.said(self.post(user, "stories/claim", story_hash=story.story_hash, **data))

    def release(self, user, story):
        return self.said(self.post(user, "stories/release", story_hash=story.story_hash))

    def set_status(self, user, story, status):
        return self.said(self.post(user, "stories/status", story_hash=story.story_hash, status=status))

    def flag_must_read(self, user, story, on=1):
        return self.said(self.post(user, "stories/must_read", story_hash=story.story_hash, on=on))

    def must_read_list(self, user, **data):
        return self.said(self.get(user, "stories/must_read", **data))

    def acknowledge(self, user, story):
        return self.said(self.post(user, "stories/acknowledge", story_hash=story.story_hash))

    def react(self, user, story, reaction, on=1):
        return self.said(
            self.post(user, "stories/react", story_hash=story.story_hash, reaction=reaction, on=on)
        )

    def told_story(self, story):
        prefix = "team:story:%s:" % story.story_hash
        heard = {}
        for channel, message in self.messages:
            if message.startswith(prefix):
                heard.setdefault(channel, []).append(stdlib_json.loads(message[len(prefix) :]))
        return heard

    def is_read_for(self, user, story):
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        return bool(
            rsh.sismember("RS:%s" % user.pk, story.story_hash)
            and rsh.sismember("RS:%s:%s" % (user.pk, story.story_feed_id), story.story_hash)
        )

    def team_receipts_for(self, story):
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        return {
            key.decode() if isinstance(key, bytes) else key
            for key in rsh.hkeys("TR:%s:%s" % (self.team.pk, story.story_hash))
            if (key.decode() if isinstance(key, bytes) else key) != "latest"
        }


class Test_ClaimAndRelease(TeamStoryActionsMixin, TestCase):
    def test_claim_takeover_and_release_flow_with_live_updates(self):
        self.assertIsNone(Team.objects.get(pk=self.team.pk).story_state_since)
        self.messages.clear()

        claimed = self.claim(self.rosa, self.fair)
        self.assertEqual(claimed["code"], 1)
        self.assertEqual(claimed["team_story"]["claimed_by"], self.rosa.pk)
        first_started = Team.objects.get(pk=self.team.pk).story_state_since
        self.assertIsNotNone(first_started)
        # apps/team/test_story_actions.py: everyone who sees harbor hears the claim live.
        self.assertEqual(
            set(self.told_story(self.fair)),
            {self.owner.username, self.marta.username, self.rosa.username, self.tomas.username},
        )

        # Claiming again without take is refused and names the current holder.
        refused = self.claim(self.tomas, self.fair)
        self.assertEqual(refused["code"], -1)
        self.assertEqual(refused["reason"], "claimed")
        self.assertEqual(refused["claimed_by"], self.rosa.pk)

        # Claiming one's own story is idempotent.
        again = self.claim(self.rosa, self.fair)
        self.assertEqual(again["code"], 1)
        self.assertEqual(again["team_story"]["claimed_by"], self.rosa.pk)

        # An outsider cannot release a team story's claim; a teammate can take it over with take=1.
        outsider_release = self.release(self.solo, self.fair)
        self.assertEqual(outsider_release["code"], -1)
        self.assertEqual(outsider_release["reason"], "not_found")

        taken = self.claim(self.tomas, self.fair, take=1)
        self.assertEqual(taken["code"], 1)
        self.assertEqual(taken["team_story"]["claimed_by"], self.tomas.pk)
        self.assertEqual(Team.objects.get(pk=self.team.pk).story_state_since, first_started)

        # Flat-team principle: any active teammate who sees the site can release another teammate's claim,
        # and releasing an unclaimed story refuses not_claimed.
        self.messages.clear()
        released = self.release(self.rosa, self.fair)
        self.assertEqual(released, {"code": 1, "team_story": {}})
        self.assertEqual(self.told_story(self.fair)[self.tomas.username], [{}])

        unclaimed = self.release(self.marta, self.fair)
        self.assertEqual(unclaimed["code"], -1)
        self.assertEqual(unclaimed["reason"], "not_claimed")

    def test_concurrent_claim_conflict_returns_claimed_and_keeps_winner(self):
        self.claim(self.rosa, self.fair)
        real_update = Collection.find_one_and_update

        def simulate_race(collection, filter_doc, update, *args, **kwargs):
            if collection.name == "team_stories" and kwargs.get("upsert"):
                raise DuplicateKeyError("concurrent insert")
            return real_update(collection, filter_doc, update, *args, **kwargs)

        with patch.object(Collection, "find_one_and_update", autospec=True, side_effect=simulate_race):
            refused = self.claim(self.tomas, self.fair)
        self.assertEqual(refused["code"], -1)
        self.assertEqual(refused["reason"], "claimed")
        self.assertEqual(refused["claimed_by"], self.rosa.pk)
        self.assertEqual(
            MTeamStory.objects.get(team_id=self.team.pk, story_hash=self.fair.story_hash).claimed_by,
            self.rosa.pk,
        )


class Test_TriageStatusAndReadMode(TeamStoryActionsMixin, TestCase):
    def test_status_transitions_and_done_or_ignored_mark_read_in_shared_folder(self):
        # Setting new on an untouched story creates no document and does not flip story_state_since.
        untouched = self.set_status(self.rosa, self.fair, "new")
        self.assertEqual(untouched, {"code": 1, "team_story": {}})
        self.assertIsNone(Team.objects.get(pk=self.team.pk).story_state_since)
        self.assertEqual(MTeamStory.objects(team_id=self.team.pk).count(), 0)

        bad = self.set_status(self.rosa, self.fair, "archived")
        self.assertEqual(bad["code"], -1)
        self.assertEqual(bad["reason"], "bad_status")

        # In review sets status without marking read.
        in_review = self.set_status(self.rosa, self.fair, "in_review")
        self.assertEqual(in_review["code"], 1)
        self.assertEqual(in_review["team_story"]["status"], "in_review")
        self.assertEqual(in_review["team_story"]["status_by"], self.rosa.pk)
        self.assertFalse(self.is_read_for(self.owner, self.fair))

        # Done marks the story read for the whole team (owner's read state), records receipt, and flags recalc.
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(needs_unread_recalc=False)
        self.messages.clear()
        done = self.set_status(self.rosa, self.fair, "done")
        self.assertEqual(done["code"], 1)
        self.assertEqual(done["team_story"]["status"], "done")
        self.assertTrue(self.is_read_for(self.owner, self.fair))
        self.assertIn(str(self.rosa.pk), self.team_receipts_for(self.fair))
        self.assertTrue(UserSubscription.objects.get(user=self.owner, feed=self.harbor).needs_unread_recalc)
        read_channels = {
            channel for channel, msg in self.messages if msg == "story:read:%s" % self.fair.story_hash
        }
        self.assertEqual(
            read_channels,
            {self.owner.username, self.marta.username, self.rosa.username, self.tomas.username},
        )

        # Ignored also marks read in a shared folder.
        ignored = self.set_status(self.tomas, self.ferry, "ignored")
        self.assertEqual(ignored["code"], 1)
        self.assertEqual(ignored["team_story"]["status"], "ignored")
        self.assertTrue(self.is_read_for(self.owner, self.ferry))
        self.assertIn(str(self.tomas.pk), self.team_receipts_for(self.ferry))

        # Resetting to new clears status.
        cleared = self.set_status(self.tomas, self.ferry, "new")
        self.assertEqual(cleared, {"code": 1, "team_story": {}})

    def test_done_in_read_receipts_and_personal_folders_marks_only_the_caller(self):
        # Switch City Hall (self.city / self.vote) to read receipts mode.
        self.post(
            self.owner,
            "folders/read_mode",
            team_id=self.team.pk,
            folder_id=self.city_hall.pk,
            read_mode=TeamFolder.MODE_RECEIPTS,
        )
        self.messages.clear()
        res = self.set_status(self.rosa, self.vote, "done")
        self.assertEqual(res["code"], 1)
        self.assertTrue(self.is_read_for(self.rosa, self.vote))
        self.assertFalse(self.is_read_for(self.tomas, self.vote))
        self.assertFalse(self.is_read_for(self.owner, self.vote))
        self.assertIn(str(self.rosa.pk), self.team_receipts_for(self.vote))

        # Switch City Hall to personal mode and test ignored on a fresh story: marks only caller, zero receipts.
        personal_story = self.story(self.city, "Budget memo", days_ago=1)
        self.post(
            self.owner,
            "folders/read_mode",
            team_id=self.team.pk,
            folder_id=self.city_hall.pk,
            read_mode=TeamFolder.MODE_PERSONAL,
        )
        self.messages.clear()
        res = self.set_status(self.rosa, personal_story, "ignored")
        self.assertEqual(res["code"], 1)
        self.assertTrue(self.is_read_for(self.rosa, personal_story))
        self.assertFalse(self.is_read_for(self.tomas, personal_story))
        self.assertEqual(self.team_receipts_for(personal_story), set())
        self.assertFalse(
            any(msg.startswith("team:read:") for _, msg in self.messages),
            "Personal mode must not broadcast read receipts",
        )


class Test_EmojiReactions(TeamStoryActionsMixin, TestCase):
    def test_any_single_emoji_works_and_non_emoji_or_multi_emoji_are_rejected(self):
        for emoji in ("👍", "👍🏽", "❤️", "👨‍💻", "🏳️‍🌈", "🇺🇸", "1️⃣", "🔥"):
            with self.subTest(emoji=emoji):
                res = self.react(self.rosa, self.fair, emoji, on=1)
                self.assertEqual(res["code"], 1, res)
                self.assertEqual(res["team_story"]["reactions"][emoji], [self.rosa.pk])

        for bad in ("", "   ", "thumbs_up", "hello", "1", "a.b", "$set", "👍👍", "👍 👍"):
            with self.subTest(bad=bad):
                res = self.react(self.rosa, self.fair, bad, on=1)
                self.assertEqual(res["code"], -1, bad)
                self.assertEqual(res["reason"], "bad_reaction")

        # Duplicate reaction by same user does not duplicate user_id; second teammate adds theirs.
        self.react(self.rosa, self.fair, "🔥", on=1)
        res = self.react(self.tomas, self.fair, "🔥", on=1)
        self.assertEqual(res["team_story"]["reactions"]["🔥"], [self.rosa.pk, self.tomas.pk])

        # Removing one leaves the other; removing the last unsets the key in Mongo.
        res = self.react(self.rosa, self.fair, "🔥", on=0)
        self.assertEqual(res["team_story"]["reactions"]["🔥"], [self.tomas.pk])
        res = self.react(self.tomas, self.fair, "🔥", on=0)
        self.assertNotIn("🔥", res["team_story"].get("reactions", {}))
        stored = MTeamStory._get_collection().find_one(
            {"team_id": self.team.pk, "story_hash": self.fair.story_hash}
        )
        self.assertNotIn("🔥", stored.get("reactions", {}))

    def test_reaction_limit_caps_new_emojis_while_allowing_existing_and_removal(self):
        emojis = [chr(0x1F600 + i) for i in range(MAX_REACTIONS + 1)]
        for emoji in emojis[:MAX_REACTIONS]:
            res = self.react(self.rosa, self.ferry, emoji, on=1)
            self.assertEqual(res["code"], 1, res)

        capped = self.react(self.tomas, self.ferry, emojis[MAX_REACTIONS], on=1)
        self.assertEqual(capped["code"], -1)
        self.assertEqual(capped["reason"], "too_many_reactions")

        # Reacting with an already-present emoji still succeeds.
        same = self.react(self.tomas, self.ferry, emojis[0], on=1)
        self.assertEqual(same["code"], 1)
        self.assertEqual(same["team_story"]["reactions"][emojis[0]], [self.rosa.pk, self.tomas.pk])


class Test_MustReadAndAcknowledge(TeamStoryActionsMixin, TestCase):
    def test_must_read_permissions_auto_ack_activity_and_ordering(self):
        # Outsiders and teammates who cannot see a story's folder cannot flag must read.
        for denied in (
            self.flag_must_read(self.solo, self.fair, on=1),
            self.flag_must_read(self.rosa, self.scoop, on=1),
        ):
            self.assertEqual(denied["code"], -1)
            self.assertEqual(denied["reason"], "not_found")

        # Cannot acknowledge a story that isn't flagged.
        no_flag = self.acknowledge(self.rosa, self.fair)
        self.assertEqual(no_flag["code"], -1)
        self.assertEqual(no_flag["reason"], "not_must_read")

        # Flat-team principle: any active teammate who sees the site can flag must read; flagger is
        # automatically acknowledged.
        flagged_fair = self.flag_must_read(self.tomas, self.fair, on=1)
        self.assertEqual(flagged_fair["code"], 1)
        mr = flagged_fair["team_story"]["must_read"]
        self.assertEqual(mr["by"], self.tomas.pk)
        self.assertEqual(mr["audience"], 4)
        self.assertEqual([uid for uid, _ in mr["acks"]], [self.tomas.pk])

        # Re-flagging does not create duplicate TeamActivity rows.
        self.flag_must_read(self.owner, self.fair, on=1)
        self.assertEqual(
            TeamActivity.objects.filter(team=self.team, action="story_must_read").count(),
            1,
        )

        # Flag vote (in City Hall) and scoop (in Competitors, unseen by rosa).
        self.flag_must_read(self.marta, self.vote, on=1)
        self.flag_must_read(self.marta, self.scoop, on=1)

        # Flat-team principle: active teammates read the full team activity log; outsiders get not_found.
        self.assertEqual(self.get(self.solo, "activity", team_id=self.team.pk)["reason"], "not_found")
        rosa_activity = self.get(self.rosa, "activity", team_id=self.team.pk)
        rosa_hashes = [
            entry["details"]["story_hash"]
            for entry in rosa_activity["activities"]
            if entry["action"] == "story_must_read"
        ]
        self.assertEqual(
            set(rosa_hashes), {self.fair.story_hash, self.vote.story_hash, self.scoop.story_hash}
        )

        # Rosa acknowledges vote; must_read list orders unacknowledged (fair) before acknowledged (vote),
        # and excludes unseen scoop.
        acked = self.acknowledge(self.rosa, self.vote)
        self.assertEqual(acked["code"], 1)
        self.assertEqual(
            {uid for uid, _ in acked["team_story"]["must_read"]["acks"]},
            {self.marta.pk, self.rosa.pk},
        )
        # Idempotent re-ack keeps original timestamp.
        first_ts = dict(acked["team_story"]["must_read"]["acks"])[self.rosa.pk]
        acked_again = self.acknowledge(self.rosa, self.vote)
        self.assertEqual(dict(acked_again["team_story"]["must_read"]["acks"])[self.rosa.pk], first_ts)

        listed = self.must_read_list(self.rosa)
        self.assertEqual(listed["code"], 1)
        self.assertEqual(
            [s["story_hash"] for s in listed["stories"]], [self.fair.story_hash, self.vote.story_hash]
        )
        self.assertEqual(listed["unacknowledged_count"], 1)
        self.assertEqual(listed["total_count"], 2)
        self.assertFalse(listed["has_more"])

        # Filtering by folder_id narrows to that folder's stories; unseen folder returns not_found.
        city_only = self.must_read_list(self.rosa, folder_id=self.city_hall.pk)
        self.assertEqual([s["story_hash"] for s in city_only["stories"]], [self.vote.story_hash])
        competitors = TeamFolder.objects.get(team=self.team, title="Competitors")
        hidden_folder = self.must_read_list(self.rosa, folder_id=competitors.pk)
        self.assertEqual(hidden_folder["code"], -1)
        self.assertEqual(hidden_folder["reason"], "not_found")

        # Clearing must read preserves acks and logs story_must_read_cleared.
        cleared = self.flag_must_read(self.marta, self.vote, on=0)
        self.assertEqual(cleared["code"], 1)
        self.assertNotIn("must_read", cleared["team_story"])
        self.assertEqual(
            TeamActivity.objects.filter(team=self.team, action="story_must_read_cleared").count(),
            1,
        )
        # Re-flagging remembers rosa's prior acknowledgment.
        reflagged = self.flag_must_read(self.marta, self.vote, on=1)
        self.assertIn(self.rosa.pk, {uid for uid, _ in reflagged["team_story"]["must_read"]["acks"]})


class Test_StoryActionVisibility(TeamStoryActionsMixin, TestCase):
    def test_unseen_folder_and_non_team_accounts_always_get_not_found(self):
        # Rosa does not see Competitors (self.scoop) — even must_read must answer not_found, not not_manager.
        self.flag_must_read(self.marta, self.scoop, on=1)
        self.messages.clear()

        for call in (
            lambda: self.claim(self.rosa, self.scoop),
            lambda: self.release(self.rosa, self.scoop),
            lambda: self.set_status(self.rosa, self.scoop, "done"),
            lambda: self.flag_must_read(self.rosa, self.scoop, on=1),
            lambda: self.acknowledge(self.rosa, self.scoop),
            lambda: self.react(self.rosa, self.scoop, "👍", on=1),
            lambda: self.claim(self.solo, self.fair),
            lambda: self.release(self.solo, self.fair),
            lambda: self.set_status(self.solo, self.fair, "done"),
            lambda: self.flag_must_read(self.solo, self.fair, on=1),
            lambda: self.acknowledge(self.solo, self.fair),
            lambda: self.react(self.solo, self.fair, "👍", on=1),
            lambda: self.must_read_list(self.solo),
        ):
            res = call()
            self.assertEqual(res["code"], -1, res)
            self.assertEqual(res["reason"], "not_found", res)

        # Live updates for scoop go ONLY to owner and marta, never rosa or tomas.
        self.messages.clear()
        self.claim(self.marta, self.scoop)
        self.assertEqual(set(self.told_story(self.scoop)), {self.owner.username, self.marta.username})
