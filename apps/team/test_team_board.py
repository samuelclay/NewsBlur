"""The team's board of saved stories (apps/team/saves.py, apps/reader/views.py load_starred_stories?team=1,
apps/team/story_views.py /team/board/*): lists only the team's saves on sites the viewer sees plus private-site
stories explicitly added to the board (Q10), never owner or caller personal saves, exposes separate team_saved
counts in /reader/feeds and /reader/load_feeds without owner private tags, supports tag/untagged Kanban columns
and atomic card moves, and preserves zero extra cost for accounts on no team."""

from django.test import TestCase

from apps.reader.models import UserSubscription
from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.team.test_story_state import StoryStateMixin

BOARD_IDS = (("auth_user", 982000), ("feeds", 994032000), ("team_team", 982400))


class Test_TeamSavedBoard(StoryStateMixin, TestCase):
    first_ids = BOARD_IDS

    def setUp(self):
        super().setUp()
        self.story_state_teams.add(self.team.pk)
        self.addCleanup(self._cleanup_board)
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))
        self.pier = self.site("rosa-pier")
        UserSubscription.objects.create(user=self.rosa, feed=self.pier, active=True)
        self.pier_story = self.story(self.pier, "Pier report", days_ago=1)
        self.forecast = self.story(self.weather, "Owner forecast", days_ago=1)

    def _cleanup_board(self):
        user_ids = [self.owner.pk, self.marta.pk, self.rosa.pk, self.tomas.pk, self.solo.pk, 0]
        MStarredStory.objects(user_id__in=user_ids).delete()
        MStarredStoryCounts.objects(user_id__in=user_ids).delete()

    def said(self, answer):
        return {
            key: value for key, value in answer.items() if key not in ("result", "authenticated", "user_id")
        }

    def save_story(self, user, story, **data):
        return self.reader_post(user, "mark_story_hash_as_starred", story_hash=story.story_hash, **data)

    def test_board_lists_only_visible_team_saves_and_excludes_personal_and_hidden_tags(self):
        # Owner personal save with private tag "owner-secret", rosa personal save with "mine",
        # hidden team site save (rival / scoop) with "rivals", and shared team saves with "port" and untagged.
        self.save_story(self.owner, self.forecast, user_tags=["owner-secret"])
        self.save_story(self.rosa, self.pier_story, user_tags=["mine"])
        self.save_story(self.marta, self.scoop, user_tags=["rivals"])
        self.save_story(self.tomas, self.fair, user_tags=["port"], highlights=["Harbor fair"])
        self.save_story(self.rosa, self.vote)

        # Rosa opens team board: sees fair and vote ONLY (not forecast, not pier_story, not hidden scoop).
        board = self.reader_get(self.rosa, "starred_stories", team=1)
        self.assertEqual(
            {s["story_hash"] for s in board["stories"]}, {self.fair.story_hash, self.vote.story_hash}
        )
        self.assertEqual(board["team_saved"]["total"], 2)
        self.assertEqual(board["team_saved"]["highlights"], 1)
        self.assertEqual(board["team_saved"]["tags"], [{"tag": "port", "count": 1}])

        # Tag filter and untagged filter work for Kanban columns.
        port_col = self.reader_get(self.rosa, "starred_stories", team=1, tag="port")
        self.assertEqual([s["story_hash"] for s in port_col["stories"]], [self.fair.story_hash])
        untagged_col = self.reader_get(self.rosa, "starred_stories", team=1, untagged=1)
        self.assertEqual([s["story_hash"] for s in untagged_col["stories"]], [self.vote.story_hash])

        # Owner's feed list team_saved NEVER includes owner's personal tag ("owner-secret") or personal save!
        owner_feeds = self.reader_get(self.owner, "feeds")
        owner_team_saved = owner_feeds["team_saved"]
        self.assertEqual(owner_team_saved["total"], 3)
        self.assertEqual(
            {item["tag"]: item["count"] for item in owner_team_saved["tags"]},
            {"port": 1, "rivals": 1},
        )
        self.assertNotIn("owner-secret", {item["tag"] for item in owner_team_saved["tags"]})

        # Rosa's feed list (both nested and flat) shows only visible team tags (never "rivals", "mine", "owner-secret").
        for flat in ("false", "true"):
            rosa_feeds = self.reader_get(self.rosa, "feeds", flat=flat)
            self.assertEqual(
                rosa_feeds["team_saved"],
                {"total": 2, "tags": [{"tag": "port", "count": 1}], "highlights": 1},
            )

        # Solo user has no team_saved key and gets not_found on team=1.
        solo_feeds = self.reader_get(self.solo, "feeds")
        self.assertNotIn("team_saved", solo_feeds)
        solo_board = self.reader_get(self.solo, "starred_stories", team=1)
        self.assertEqual(solo_board["code"], -1)
        self.assertEqual(solo_board["reason"], "not_found")

    def test_kanban_card_move_and_q10_private_site_story_on_team_board(self):
        # Rosa adds a story from her private site (self.pier) to the team board with tag "research".
        added = self.said(
            self.post(
                self.rosa,
                "board/add",
                story_hash=self.pier_story.story_hash,
                **{"user_tags[]": ["research"]},
                user_notes="Key background on pier zoning.",
            )
        )
        self.assertEqual(added["code"], 1, added)
        self.assertEqual(added["team_saved"]["total"], 1)
        self.assertEqual(added["team_saved"]["tags"], [{"tag": "research", "count": 1}])

        # Tomas (who does NOT subscribe to self.pier) sees it on the team board with team_saved_by=rosa and feed info.
        tomas_board = self.reader_get(self.tomas, "starred_stories", team=1)
        self.assertEqual([s["story_hash"] for s in tomas_board["stories"]], [self.pier_story.story_hash])
        card = tomas_board["stories"][0]
        self.assertEqual(card["team_saved_by"]["user_id"], self.rosa.pk)
        self.assertEqual(card["team_notes_by"]["user_id"], self.rosa.pk)
        self.assertIn(str(self.pier.pk), tomas_board["feeds"])

        # Tomas drags the card from "research" to "ready" column via /team/board/move.
        moved = self.said(
            self.post(
                self.tomas,
                "board/move",
                story_hash=self.pier_story.story_hash,
                from_tag="research",
                to_tag="ready",
            )
        )
        self.assertEqual(moved["code"], 1)
        self.assertEqual(moved["user_tags"], ["ready"])
        self.assertEqual(moved["team_saved"]["tags"], [{"tag": "ready", "count": 1}])

        # Hidden team site (self.rival in Competitors) STILL cannot be added by rosa even with a personal subscription.
        UserSubscription.objects.get_or_create(user=self.rosa, feed=self.rival, defaults={"active": True})
        hidden = self.said(self.post(self.rosa, "board/add", story_hash=self.scoop.story_hash))
        self.assertEqual(hidden["code"], -1)
        self.assertEqual(hidden["reason"], "not_found")

        # Marta removes the private story from the board -> board empties for everyone.
        removed = self.said(self.post(self.marta, "board/remove", story_hash=self.pier_story.story_hash))
        self.assertEqual(removed["code"], 1)
        self.assertEqual(removed["team_saved"]["total"], 0)
        self.assertEqual(self.reader_get(self.tomas, "starred_stories", team=1)["stories"], [])
