"""Live folder and site presence (apps/team/presence.py, apps/reader/views.py, apps/team/story_views.py):
- Writing and broadcasting via authenticated story list requests with team_place on page 1, and refreshing on marks
  of recorded team stories (re-announcing after ANNOUNCE_SECONDS, fading out after PRESENCE_SECONDS).
- Never written or shown for personal-mode folders, unseen folders, private sites, or teammates who opted out
  (presence_hidden=True, Q12).
- Untrusted client team_place values (unseen folders, personal folders, private sites) are treated as none.
- Cleared immediately when toggling presence_hidden=True, when leaving/removed, or when the team ends.
- Zero extra Redis commands for accounts on no team."""

from unittest.mock import patch

import redis
from django.conf import settings
from django.test import TestCase

from apps.team import presence
from apps.team.models import TeamFolder
from apps.team.test_story_state import StoryStateMixin

PRESENCE_IDS = (("auth_user", 984000), ("feeds", 994034000), ("team_team", 984400))


class Test_TeamPresence(StoryStateMixin, TestCase):
    first_ids = PRESENCE_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup_presence)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        self.competitors = TeamFolder.objects.get(team=self.team, title="Competitors")

    def _cleanup_presence(self):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        r.delete(presence.presence_key(self.team.pk))

    def presence_messages(self):
        heard = {}
        for channel, msg in self.messages:
            if msg.startswith("team:presence:"):
                heard.setdefault(channel, []).append(msg)
        return heard

    def test_folder_and_feed_presence_broadcast_visibility_and_opt_out(self):
        t0 = 1766000000
        self.messages.clear()

        # Rosa opens City Hall (visible to everyone) -> everyone hears folder:<city_hall>.
        with patch("apps.team.presence._now_unix", return_value=t0):
            self.reader_get(
                self.rosa,
                "river_stories",
                feeds=[self.city.pk],
                page=1,
                team_place="folder:%s" % self.city_hall.pk,
            )

        msgs = self.presence_messages()
        expected_msg = "team:presence:%s:folder:%s:%s" % (self.rosa.pk, self.city_hall.pk, t0)
        self.assertEqual(
            set(msgs),
            {self.owner.username, self.marta.username, self.rosa.username, self.tomas.username},
        )
        self.assertEqual(msgs[self.tomas.username], [expected_msg])

        # Marta opens Competitors (hidden from rosa and tomas) -> only owner and marta hear it, and rosa's feed list
        # omits marta's presence in Competitors!
        self.messages.clear()
        with patch("apps.team.presence._now_unix", return_value=t0 + 10):
            self.reader_get(
                self.marta,
                "river_stories",
                feeds=[self.rival.pk],
                page=1,
                team_place="folder:%s" % self.competitors.pk,
            )
        self.assertEqual(set(self.presence_messages()), {self.owner.username, self.marta.username})

        with patch("apps.team.presence._now_unix", return_value=t0 + 20):
            rosa_feeds = self.reader_get(self.rosa, "feeds")
            marta_feeds = self.reader_get(self.marta, "feeds")
        self.assertEqual(set(rosa_feeds["team_presence"]), {str(self.rosa.pk)})
        self.assertEqual(set(marta_feeds["team_presence"]), {str(self.rosa.pk), str(self.marta.pk)})

        # Untrusted client: rosa tries to claim presence in hidden Competitors -> treated as none, clears her entry!
        self.messages.clear()
        with patch("apps.team.presence._now_unix", return_value=t0 + 30):
            self.reader_get(
                self.rosa,
                "river_stories",
                feeds=[self.city.pk],
                page=1,
                team_place="folder:%s" % self.competitors.pk,
            )
        self.assertIn(
            "team:presence:%s:none:%s" % (self.rosa.pk, t0 + 30),
            self.presence_messages()[self.tomas.username],
        )

        # Rosa opens harbor feed, then turns presence_hidden ON -> cleared immediately and future opens write nothing.
        with patch("apps.team.presence._now_unix", return_value=t0 + 40):
            self.reader_get(
                self.rosa,
                "feed/%s" % self.harbor.pk,
                page=1,
                team_place="feed:%s" % self.harbor.pk,
            )
        self.messages.clear()
        with patch("apps.team.presence._now_unix", return_value=t0 + 50):
            hid = self.post(self.rosa, "presence", hidden=1)
        self.assertEqual(hid["code"], 1)
        self.assertTrue(hid["presence_hidden"])
        self.assertIn(
            "team:presence:%s:none:%s" % (self.rosa.pk, t0 + 50),
            self.presence_messages()[self.tomas.username],
        )
        # GET /team/ reports presence_hidden=True for rosa.
        self.assertTrue(self.get(self.rosa, "")["team"]["presence_hidden"])

        self.messages.clear()
        with patch("apps.team.presence._now_unix", return_value=t0 + 60):
            self.reader_get(
                self.rosa,
                "feed/%s" % self.harbor.pk,
                page=1,
                team_place="feed:%s" % self.harbor.pk,
            )
        self.assertEqual(self.presence_messages(), {})

    def test_personal_mode_expiry_reannounce_on_read_and_departure_cleanup(self):
        t0 = 1766100000

        # Personal-mode folder NEVER writes or broadcasts presence.
        self.post(
            self.owner,
            "folders/read_mode",
            team_id=self.team.pk,
            folder_id=self.city_hall.pk,
            read_mode=TeamFolder.MODE_PERSONAL,
        )
        self.messages.clear()
        with patch("apps.team.presence._now_unix", return_value=t0):
            self.reader_get(
                self.rosa,
                "river_stories",
                feeds=[self.city.pk],
                page=1,
                team_place="folder:%s" % self.city_hall.pk,
            )
            feeds = self.reader_get(self.tomas, "feeds")
        self.assertEqual(self.presence_messages(), {})
        self.assertEqual(feeds["team_presence"], {})

        # Shared feed presence re-announces when marking a story read after ANNOUNCE_SECONDS (120s),
        # and fades out after PRESENCE_SECONDS (300s) of inactivity.
        with patch("apps.team.presence._now_unix", return_value=t0):
            self.reader_get(
                self.tomas,
                "feed/%s" % self.harbor.pk,
                page=1,
                team_place="feed:%s" % self.harbor.pk,
            )
        self.messages.clear()
        with patch("apps.team.presence._now_unix", return_value=t0 + 130):
            self.reader_post(self.tomas, "mark_story_hashes_as_read", story_hash=self.fair.story_hash)
        self.assertIn(
            "team:presence:%s:feed:%s:%s" % (self.tomas.pk, self.harbor.pk, t0 + 130),
            self.presence_messages()[self.rosa.username],
        )

        # Still visible at t0 + 130 + 299, faded at t0 + 130 + 301.
        with patch("apps.team.presence._now_unix", return_value=t0 + 130 + 299):
            self.assertIn(str(self.tomas.pk), self.reader_get(self.rosa, "feeds")["team_presence"])
        with patch("apps.team.presence._now_unix", return_value=t0 + 130 + 301):
            self.assertEqual(self.reader_get(self.rosa, "feeds")["team_presence"], {})

        # Leaving the team clears live presence immediately.
        with patch("apps.team.presence._now_unix", return_value=t0 + 500):
            self.reader_get(
                self.tomas,
                "feed/%s" % self.harbor.pk,
                page=1,
                team_place="feed:%s" % self.harbor.pk,
            )
            self.post(self.owner, "remove_member", team_id=self.team.pk, user_id=self.tomas.pk)
            self.assertEqual(self.reader_get(self.rosa, "feeds")["team_presence"], {})

        # Solo user has no team_presence key and gets not_found on /team/presence.
        solo_feeds = self.reader_get(self.solo, "feeds")
        self.assertNotIn("team_presence", solo_feeds)
        self.assertEqual(self.get(self.solo, "presence")["reason"], "not_found")
