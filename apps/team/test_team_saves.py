"""A story saved on a team site is saved for the team (apps/team/saves.py): one save on the team owner's account that
names who saved it, whoever on the team saves it, seen by everyone who sees the site in each place saved stories show,
unsaved for the team by anyone, and never seen by anyone who cannot see the site. A save of a person's own stays
theirs, the owner's from before a site joined the team included."""

import datetime
from unittest.mock import patch

from django.test import TestCase

from apps.rss_feeds.models import MStarredStory
from apps.team.models import TeamMember
from apps.team.saves import SavedStories
from apps.team.sites import remove_team_site
from apps.team.test_marking import MarkingMixin
from apps.team.test_team_extras_cost import ExtrasIdsMixin

EVERYONE = {"owner", "marta", "rosa", "tomas"}


class TeamSavesMixin(ExtrasIdsMixin, MarkingMixin):
    """apps/team/test_team_saves.py: Harbor Dispatch as MarkingMixin has it: City Hall (city) and harbor seen by
    everyone, Competitors (rival) seen only by marta, a manager, and the owner, and the owner's own Desk (weather).
    rosa and tomas are members. solo is a Premium Pro account on no team."""

    def setUp(self):
        super().setUp()
        self.solo = self.reader("solo", "pro", premium_expire=self.now + self.days(30))

    def save_story(self, user, story, **data):
        saved = self.reader_post(user, "mark_story_hash_as_starred", story_hash=story.story_hash, **data)
        self.assertEqual(saved["code"], 1, saved)
        return saved

    def unsave_story(self, user, story):
        unsaved = self.reader_post(user, "mark_story_hash_as_unstarred", story_hash=story.story_hash)
        self.assertEqual(unsaved["code"], 1, unsaved)
        return unsaved

    def own_save(self, user, story, days_ago=1, **fields):
        """A save on the person's own account as saving has always made it, with no team."""
        return MStarredStory.objects.create(
            user_id=user.pk,
            story_feed_id=story.story_feed_id,
            story_guid=story.story_guid,
            story_title=story.story_title,
            story_date=story.story_date,
            starred_date=datetime.datetime.now() - datetime.timedelta(days=days_ago),
            **fields,
        )

    def saves_held(self, story):
        """(account, team, saved by, tags) of each save of a story kept under an account."""
        return sorted(
            (save.user_id, save.team_id, save.saved_by, sorted(save.user_tags or []))
            for save in MStarredStory.objects(story_guid=story.story_guid, user_id__ne=0)
        )

    def everywhere(self, user, *feeds):
        """Where saved stories show for a person, each as the sorted titles it shows: the saved list, the hashes the
        apps sync, the river filtered to saved over these sites, each site filtered to saved, and the saved state each
        story carries in the river and in its site's list."""
        site_stories = [
            story
            for feed in feeds
            for story in self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"]
        ]
        titles_by_hash = {story["story_hash"]: story["story_title"] for story in site_stories}
        hashes = self.reader_get(user, "starred_story_hashes")["starred_story_hashes"]
        return {
            "list": sorted(self.titles(self.reader_get(user, "starred_stories")["stories"])),
            "hashes": sorted(titles_by_hash.get(story_hash, story_hash) for story_hash in hashes),
            "river": sorted(self.titles(self.river(user, *feeds, read_filter="starred")["stories"])),
            "sites": sorted(
                story["story_title"]
                for feed in feeds
                for story in self.reader_get(user, "feed/%s" % feed.pk, read_filter="starred")["stories"]
            ),
            "saved state in sites": sorted(
                story["story_title"] for story in site_stories if story.get("starred")
            ),
            "saved state in river": sorted(
                story["story_title"]
                for story in self.river(user, *feeds, read_filter="all")["stories"]
                if story.get("starred")
            ),
        }

    def counts(self, user):
        """(total, {tag: count}, {feed id: count}, highlights) of the saved counts the feed list gives a person."""
        feed_list = self.feed_list(user)
        starred_counts = feed_list["starred_counts"]
        return (
            feed_list["starred_count"],
            {count["tag"]: count["count"] for count in starred_counts if count["tag"]},
            {count["feed_id"]: count["count"] for count in starred_counts if count["feed_id"]},
            sum(count["count"] for count in starred_counts if count["is_highlights"]),
        )

    def payload_story(self, user, feed, title):
        """A story as the person's list of its site gives it."""
        stories = self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")["stories"]
        return next(story for story in stories if story["story_title"] == title)


class Test_TeamSaves(TeamSavesMixin, TestCase):
    def test_a_members_save_of_a_team_story_is_the_teams_on_the_owners_account_and_names_them(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.messages.clear()

        saved = self.save_story(self.rosa, fair, user_tags=["port"])

        self.assertEqual(self.saves_held(fair), [(self.owner.pk, self.team.pk, self.rosa.pk, ["port"])])
        self.assertEqual((saved["starred_count"], self.counts(self.owner)[:2]), (1, (1, {"port": 1})))
        self.assertEqual(self.told("story:starred:%s" % fair.story_hash), EVERYONE)
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                story = self.payload_story(user, self.harbor, "Harbor fair")
                listed = self.reader_get(user, "starred_stories")["stories"]
                self.assertEqual(
                    (story.get("starred"), story.get("user_tags"), story.get("team_saved_by")),
                    (True, ["port"], {"user_id": self.rosa.pk, "username": "rosa"}),
                )
                self.assertEqual(
                    [(entry["story_title"], entry.get("team_saved_by")) for entry in listed],
                    [("Harbor fair", {"user_id": self.rosa.pk, "username": "rosa"})],
                )

        self.mark_read(self.tomas, fair)
        read = self.reader_get(self.tomas, "read_stories")["stories"]
        self.assertEqual(
            [(story["story_title"], story.get("starred"), story.get("team_saved_by")) for story in read],
            [("Harbor fair", True, {"user_id": self.rosa.pk, "username": "rosa"})],
        )

        self.messages.clear()
        scoop = self.story(self.rival, "Rival scoop")
        self.save_story(self.marta, scoop)
        self.assertEqual(self.told("story:starred:%s" % scoop.story_hash), {"owner", "marta"})

    def test_everyone_who_sees_a_team_site_sees_its_saves_everywhere_and_nobody_else_does(self):
        solo_site = self.site("solo-site")
        self.own_folders(self.solo, [solo_site.pk])
        fair, scoop = self.story(self.harbor, "Harbor fair"), self.story(self.rival, "Rival scoop")
        forecast, column = self.story(self.weather, "Forecast"), self.story(solo_site, "Solo column")
        self.save_story(self.rosa, fair, user_tags=["port"])
        self.save_story(self.marta, scoop, user_tags=["rivals"])
        self.save_story(self.owner, forecast, user_tags=["private"])
        self.save_story(self.solo, column, user_tags=["solo"])

        self.assertEqual(self.saves_held(forecast), [(self.owner.pk, None, None, ["private"])])
        expected = {
            self.owner: ["Forecast", "Harbor fair", "Rival scoop"],
            self.marta: ["Harbor fair", "Rival scoop"],
            self.rosa: ["Harbor fair"],
            self.tomas: ["Harbor fair"],
            self.solo: ["Solo column"],
        }
        for user, titles in expected.items():
            with self.subTest(user=user.username):
                places = self.everywhere(user, self.harbor, self.rival, self.weather, solo_site)
                self.assertEqual(places, dict.fromkeys(places, titles))

        # apps/team/test_team_saves.py: a story of a site rosa sees in no team folder she reaches another way is
        # saved as hers alone.
        leak = self.story(self.rival, "Rival leak")
        self.save_story(self.rosa, leak)
        self.assertEqual(self.saves_held(leak), [(self.rosa.pk, None, None, [])])
        for user, titles in (
            (self.rosa, ["Harbor fair", "Rival leak"]),
            (self.marta, ["Harbor fair", "Rival scoop"]),
        ):
            with self.subTest(user=user.username):
                self.assertEqual(
                    sorted(self.titles(self.reader_get(user, "starred_stories")["stories"])), titles
                )
        self.assertEqual(self.counts(self.rosa), (2, {"port": 1}, {self.harbor.pk: 1, self.rival.pk: 1}, 0))
        self.assertEqual(
            self.counts(self.marta), (2, {"port": 1, "rivals": 1}, {self.harbor.pk: 1, self.rival.pk: 1}, 0)
        )
        self.assertEqual(self.counts(self.tomas), (1, {"port": 1}, {self.harbor.pk: 1}, 0))
        self.assertEqual(self.counts(self.owner)[:2], (3, {"port": 1, "rivals": 1, "private": 1}))
        self.assertEqual(self.reader_get(self.tomas, "starred_counts")["starred_count"], 1)

    def test_saves_made_before_a_site_joined_the_team_stay_their_own(self):
        pier = self.site("pier")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, pier.pk]}])
        self.own_folders(self.rosa, [pier.pk])
        notice, repairs = self.story(pier, "Pier notice"), self.story(pier, "Pier repairs", days_ago=2)
        self.save_story(self.owner, notice, user_tags=["owner's"])
        self.save_story(self.rosa, repairs, user_tags=["rosa's"])

        self.add_sites(self.city_hall, pier)

        def listed(user):
            return sorted(self.titles(self.reader_get(user, "starred_stories")["stories"]))

        self.assertEqual(
            (listed(self.owner), listed(self.rosa), listed(self.tomas)),
            (["Pier notice"], ["Pier repairs"], []),
        )

        self.save_story(self.tomas, repairs, user_tags=["team"])
        self.assertEqual(
            self.saves_held(repairs),
            [(self.owner.pk, self.team.pk, self.tomas.pk, ["team"]), (self.rosa.pk, None, None, ["rosa's"])],
        )
        rosa_repairs = self.payload_story(self.rosa, pier, "Pier repairs")
        self.assertEqual(
            (listed(self.rosa), rosa_repairs["user_tags"], self.counts(self.rosa)[:2]),
            (["Pier repairs"], ["rosa's"], (1, {"rosa's": 1})),
        )
        self.assertEqual(listed(self.tomas), ["Pier repairs"])

        # apps/team/test_team_saves.py: the owner's account keeps one save of a story, the owner's own from before,
        # so a teammate's save of that story is their own.
        self.save_story(self.tomas, notice)
        self.assertEqual(
            self.saves_held(notice),
            [(self.owner.pk, None, None, ["owner's"]), (self.tomas.pk, None, None, [])],
        )
        self.assertEqual(listed(self.rosa), ["Pier repairs"])

        self.unsave_story(self.rosa, repairs)
        self.assertEqual(self.saves_held(repairs), [])
        self.assertEqual((listed(self.rosa), listed(self.tomas)), ([], ["Pier notice"]))

    def test_anyone_on_the_team_unsaves_a_team_save_for_everyone_and_only_on_sites_they_see(self):
        fair, scoop = self.story(self.harbor, "Harbor fair"), self.story(self.rival, "Rival scoop")
        self.save_story(self.rosa, fair, user_tags=["port"])
        self.save_story(self.marta, scoop)
        self.messages.clear()

        unsaved = self.unsave_story(self.tomas, fair)

        self.assertEqual(self.saves_held(fair), [])
        self.assertEqual(self.told("story:unstarred:%s" % fair.story_hash), EVERYONE)
        self.assertEqual([count["count"] for count in unsaved["starred_counts"]], [0])
        self.assertEqual(self.counts(self.owner)[:2], (1, {}))
        for user in (self.owner, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertFalse(self.payload_story(user, self.harbor, "Harbor fair").get("starred"))

        self.reader_post(self.rosa, "mark_story_hash_as_unstarred", story_hash=scoop.story_hash)
        self.reader_post(self.tomas, "mark_story_as_unstarred", story_id=scoop.story_guid)
        self.assertEqual(self.saves_held(scoop), [(self.owner.pk, self.team.pk, self.marta.pk, [])])

        self.reader_post(self.owner, "mark_story_as_unstarred", story_id=scoop.story_guid)
        self.assertEqual(self.saves_held(scoop), [])
        self.assertEqual(self.told("story:unstarred:%s" % scoop.story_hash), {"owner", "marta"})

    def test_tags_highlights_and_notes_on_a_team_save_are_the_teams(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair, user_tags=["port"], highlights=["fair"])
        self.assertEqual(self.counts(self.tomas)[3], 1)

        self.save_story(self.tomas, fair, user_tags=["port", "boats"], user_notes="Ask the harbor master")

        self.assertEqual(
            self.saves_held(fair), [(self.owner.pk, self.team.pk, self.rosa.pk, ["boats", "port"])]
        )
        for user in (self.owner, self.rosa):
            with self.subTest(user=user.username):
                story = self.payload_story(user, self.harbor, "Harbor fair")
                self.assertEqual(
                    (sorted(story["user_tags"]), story["user_notes"], story["highlights"]),
                    (["boats", "port"], "Ask the harbor master", []),
                )
                self.assertEqual(self.counts(user)[1:], ({"boats": 1, "port": 1}, {self.harbor.pk: 1}, 0))

    def test_a_site_that_leaves_the_team_leaves_its_team_saves_with_the_owner_alone(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair)
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))

        self.assertEqual(
            self.titles(self.reader_get(self.owner, "starred_stories")["stories"]), ["Harbor fair"]
        )
        for user in (self.rosa, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.reader_get(user, "starred_stories")["stories"], [])
                self.assertEqual(self.counts(user)[0], 0)


class Test_TeamSavesAtOnce(TeamSavesMixin, TestCase):
    def test_two_teammates_saving_one_story_at_once_end_with_one_save_and_both_are_told_it_worked(self):
        fair = self.story(self.harbor, "Harbor fair")
        save_to_team = SavedStories.save_to_team

        def tomas_saves_it_meanwhile(saves, story):
            found = save_to_team(saves, story)
            MStarredStory.objects.create(
                user_id=self.owner.pk,
                team_id=self.team.pk,
                saved_by=self.tomas.pk,
                story_feed_id=story.story_feed_id,
                story_guid=story.story_guid,
                story_title=story.story_title,
                story_date=story.story_date,
                starred_date=datetime.datetime.now(),
                user_tags=["tomas"],
            )
            return found

        with patch.object(SavedStories, "save_to_team", autospec=True, side_effect=tomas_saves_it_meanwhile):
            saved = self.save_story(self.rosa, fair, user_tags=["rosa"])

        self.assertEqual(saved["starred_count"], 1)
        self.assertEqual(self.saves_held(fair), [(self.owner.pk, self.team.pk, self.tomas.pk, ["rosa"])])
