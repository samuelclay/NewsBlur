"""A story saved on a team site is saved for the team (apps/team/saves.py): one save on the team owner's account that
names who saved it, whoever on the team saves it, seen by everyone who sees the site in each place saved stories show,
unsaved for the team by anyone, and never seen by anyone who cannot see the site. A save of a person's own stays
theirs, the owner's from before a site joined the team included."""

import datetime
import time
from unittest.mock import patch
from urllib.parse import urlparse

from django.test import TestCase

from apps.profile.models import Profile
from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts, MStory
from apps.team.models import TeamFolder, TeamMember
from apps.team.saves import SavedStories
from apps.team.sites import remove_team_site
from apps.team.test_marking import MarkingMixin
from apps.team.test_team_extras_cost import FEED_ENTRY_TITLE, ExtrasIdsMixin, ExtrasRecordingMixin
from utils import json_functions as json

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

    def story_with_guid(self, feed, title, guid):
        """A story of a site with the guid given, as two sites can both carry one guid."""
        story_date = datetime.datetime.now() - datetime.timedelta(days=1)
        story = MStory(
            story_feed_id=feed.pk,
            story_date=story_date,
            story_title=title,
            story_content=title,
            story_guid=guid,
            story_permalink="https://%s.example/%s" % (feed.feed_title, title.replace(" ", "-")),
        )
        story.save()
        self.r.zadd("zF:%s" % feed.pk, {story.story_hash: time.mktime(story_date.timetuple())})
        return story

    def held_by_hash(self, story):
        """(account, team, saved by, tags, notes, highlights) of each save of this very story, its site and guid."""
        return sorted(
            (
                save.user_id,
                save.team_id,
                save.saved_by,
                sorted(save.user_tags or []),
                save.user_notes,
                save.highlights or [],
            )
            for save in MStarredStory.objects(story_hash=story.story_hash, user_id__ne=0)
        )

    def answer_counts(self, answer):
        """(total, {tag: count}, {feed id: count}, highlights) of the saved counts a save or unsave answers with."""
        starred_counts = answer["starred_counts"]
        return (
            answer.get("starred_count"),
            {count["tag"]: count["count"] for count in starred_counts if count["tag"]},
            {count["feed_id"]: count["count"] for count in starred_counts if count["feed_id"]},
            sum(count["count"] for count in starred_counts if count["is_highlights"]),
        )

    def makers_shown(self, user, feed, title):
        """{story list: (the highlighted_by the story carries there, the list's team_former_readers)} of each list
        that carries a save's highlights: its site's stories, the river over its site and the saved list."""
        shown = {}
        for name, answer in (
            ("site", self.reader_get(user, "feed/%s" % feed.pk, read_filter="all")),
            ("river", self.river(user, feed, read_filter="all")),
            ("saved list", self.reader_get(user, "starred_stories")),
        ):
            story = next(story for story in answer["stories"] if story["story_title"] == title)
            shown[name] = (story.get("highlighted_by"), answer.get("team_former_readers"))
        return shown

    def stored_save(self, user, story):
        """A person's save of a story as Mongo holds it."""
        return MStarredStory.objects(user_id=user.pk, story_hash=story.story_hash).as_pymongo().first()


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

    def test_teammates_changing_a_team_save_from_pages_that_knew_nothing_of_each_others_changes_keep_all_of_them(
        self,
    ):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(
            self.rosa,
            fair,
            add_highlights=["Harbor fair opens"],
            add_user_tags=["port"],
            user_notes="Ask the harbor master",
        )
        # apps/team/test_team_saves.py: tomas's page was loaded before rosa saved, so the whole lists it sends beside
        # what it adds hold nothing of hers. They are ignored, and the note it doesn't send stays.
        self.save_story(
            self.tomas,
            fair,
            add_highlights=["Ferries run late"],
            add_user_tags=["boats"],
            highlights=["Ferries run late"],
            user_tags=["boats"],
        )

        self.assertEqual(
            self.held_by_hash(fair),
            [
                (
                    self.owner.pk,
                    self.team.pk,
                    self.rosa.pk,
                    ["boats", "port"],
                    "Ask the harbor master",
                    ["Harbor fair opens", "Ferries run late"],
                )
            ],
        )
        makers = {"Harbor fair opens": self.rosa.pk, "Ferries run late": self.tomas.pk}
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            with self.subTest(user=user.username):
                shown = self.makers_shown(user, self.harbor, "Harbor fair")
                self.assertEqual(shown, dict.fromkeys(shown, (makers, None)))
                self.assertEqual(self.counts(user)[1:], ({"boats": 1, "port": 1}, {self.harbor.pk: 1}, 1))

    def test_removing_a_highlight_or_a_tag_leaves_a_teammates_others_and_the_counts_follow(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair, add_highlights=["Harbor fair opens"], add_user_tags=["port"])
        self.save_story(self.tomas, fair, add_highlights=["Ferries run late"], add_user_tags=["boats"])

        self.save_story(
            self.marta,
            fair,
            remove_highlights=["Harbor fair opens"],
            remove_user_tags=["port"],
            user_notes="Ferries first",
        )

        self.assertEqual(
            self.held_by_hash(fair),
            [(self.owner.pk, self.team.pk, self.rosa.pk, ["boats"], "Ferries first", ["Ferries run late"])],
        )
        self.assertEqual(
            self.makers_shown(self.rosa, self.harbor, "Harbor fair")["site"],
            ({"Ferries run late": self.tomas.pk}, None),
        )
        for user in (self.owner, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(self.counts(user)[1:], ({"boats": 1}, {self.harbor.pk: 1}, 1))

        self.save_story(self.rosa, fair, remove_highlights=["Ferries run late"], remove_user_tags=["boats"])

        self.assertEqual(
            self.held_by_hash(fair), [(self.owner.pk, self.team.pk, self.rosa.pk, [], "Ferries first", [])]
        )
        self.assertNotIn("highlighted_by", self.payload_story(self.rosa, self.harbor, "Harbor fair"))
        for user in (self.owner, self.rosa):
            with self.subTest(user=user.username):
                self.assertEqual(self.counts(user)[1:], ({}, {self.harbor.pk: 1}, 0))

    def test_the_same_highlight_or_tag_added_twice_is_kept_once_and_the_highlight_names_its_first_maker(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair, add_highlights=["Harbor fair opens"], add_user_tags=["port"])

        self.save_story(
            self.tomas,
            fair,
            add_highlights=["Harbor fair opens", "Harbor fair opens"],
            add_user_tags=["port"],
        )

        self.assertEqual(
            self.held_by_hash(fair),
            [(self.owner.pk, self.team.pk, self.rosa.pk, ["port"], None, ["Harbor fair opens"])],
        )
        self.assertEqual(
            self.makers_shown(self.tomas, self.harbor, "Harbor fair")["site"],
            ({"Harbor fair opens": self.rosa.pk}, None),
        )
        for user in (self.owner, self.tomas):
            with self.subTest(user=user.username):
                self.assertEqual(self.counts(user)[1:], ({"port": 1}, {self.harbor.pk: 1}, 1))

    def test_a_whole_list_from_a_client_without_the_new_arguments_replaces_and_keeps_the_makers_of_what_stays(
        self,
    ):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair, add_highlights=["Harbor fair opens"], add_user_tags=["port"])
        self.save_story(self.tomas, fair, add_highlights=["Ferries run late"])

        self.save_story(
            self.marta, fair, highlights=["Harbor fair opens", "Pier closes"], user_tags=["council"]
        )

        self.assertEqual(
            self.held_by_hash(fair),
            [
                (
                    self.owner.pk,
                    self.team.pk,
                    self.rosa.pk,
                    ["council"],
                    None,
                    ["Harbor fair opens", "Pier closes"],
                )
            ],
        )
        shown = self.makers_shown(self.tomas, self.harbor, "Harbor fair")
        self.assertEqual(
            shown,
            dict.fromkeys(shown, ({"Harbor fair opens": self.rosa.pk, "Pier closes": self.marta.pk}, None)),
        )
        self.assertEqual(self.counts(self.owner)[1:], ({"council": 1}, {self.harbor.pk: 1}, 1))

        self.save_story(self.tomas, fair)

        self.assertNotIn("highlighted_by", self.stored_save(self.owner, fair))
        self.assertNotIn("highlighted_by", self.payload_story(self.rosa, self.harbor, "Harbor fair"))
        self.assertEqual(self.counts(self.rosa)[1:], ({}, {self.harbor.pk: 1}, 0))

    def test_a_highlights_maker_who_has_left_the_team_is_named_through_team_former_readers(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.tomas, fair, add_highlights=["Ferries run late"])
        shown = self.makers_shown(self.rosa, self.harbor, "Harbor fair")
        self.assertEqual(shown, dict.fromkeys(shown, ({"Ferries run late": self.tomas.pk}, None)))

        self.leave(self.tomas)

        shown = self.makers_shown(self.rosa, self.harbor, "Harbor fair")
        self.assertEqual(
            shown,
            dict.fromkeys(shown, ({"Ferries run late": self.tomas.pk}, {str(self.tomas.pk): "tomas"})),
        )

    def own_sites(self):
        """(person, a site of their own) for solo, on no team, and the owner, whose Desk is their own."""
        solo_site = self.site("solo-site")
        self.own_folders(self.solo, [solo_site.pk])
        return ((self.solo, solo_site), (self.owner, self.weather))

    def own_save_held(self, user, story, site):
        """(highlights, tags, notes) of a person's own save of a story as Mongo holds it, after checking that it is
        their own, that it stores no maker of a highlight and that neither its site's stories nor the saved list send
        one."""
        stored = self.stored_save(user, story)
        self.assertEqual((stored.get("team_id"), "highlighted_by" in stored), (None, False))
        self.assertNotIn("highlighted_by", self.payload_story(user, site, story.story_title))
        listed = self.reader_get(user, "starred_stories")["stories"]
        self.assertEqual(
            [
                entry.get("highlighted_by", "none")
                for entry in listed
                if entry["story_hash"] == story.story_hash
            ],
            ["none"],
        )
        return stored.get("highlights") or [], stored.get("user_tags") or [], stored.get("user_notes")

    def test_a_persons_own_save_changes_by_the_changes_named_and_names_no_maker(self):
        for user, site in self.own_sites():
            with self.subTest(user=user.username):
                column = self.story(site, "Desk column")
                self.save_story(
                    user,
                    column,
                    highlights=["Desk column"],
                    user_tags=["mine"],
                    add_highlights=["First look"],
                    add_user_tags=["desk"],
                    user_notes="Read twice",
                )
                self.assertEqual(
                    self.own_save_held(user, column, site), (["First look"], ["desk"], "Read twice")
                )

                self.save_story(
                    user,
                    column,
                    remove_highlights=["First look"],
                    add_highlights=["Second look"],
                    remove_user_tags=["desk"],
                    add_user_tags=["other"],
                )

                self.assertEqual(
                    self.own_save_held(user, column, site), (["Second look"], ["other"], "Read twice")
                )

    def test_a_persons_own_save_sent_only_highlights_to_add_keeps_every_highlight_and_tag_it_held(self):
        for user, site in self.own_sites():
            with self.subTest(user=user.username):
                column = self.story(site, "Desk column")
                self.save_story(user, column, highlights=["Desk", "column"], user_tags=["mine", "desk"])

                self.save_story(user, column, add_highlights=["Second look"])

                self.assertEqual(
                    self.own_save_held(user, column, site),
                    (["Desk", "column", "Second look"], ["mine", "desk"], None),
                )

    def test_a_persons_own_save_sent_only_tags_to_remove_keeps_the_rest_and_the_counts_follow(self):
        for user, site in self.own_sites():
            with self.subTest(user=user.username):
                column = self.story(site, "Desk column")
                self.save_story(user, column, highlights=["Desk", "column"], user_tags=["mine", "desk"])

                saved = self.save_story(user, column, remove_user_tags=["mine"])

                self.assertEqual(self.own_save_held(user, column, site), (["Desk", "column"], ["desk"], None))
                self.assertEqual(self.answer_counts(saved)[1:], ({"desk": 1}, {site.pk: 1}, 1))

    def test_a_persons_first_save_sent_only_highlights_to_add_is_made_with_them(self):
        for user, site in self.own_sites():
            with self.subTest(user=user.username):
                column = self.story(site, "Desk column")

                saved = self.save_story(user, column, add_highlights=["Desk column"])

                self.assertEqual(self.own_save_held(user, column, site), (["Desk column"], [], None))
                self.assertEqual(self.answer_counts(saved)[1:], ({}, {site.pk: 1}, 1))

    def test_a_teammate_changes_nothing_of_a_team_save_of_a_site_in_a_folder_they_cannot_see(self):
        scoop = self.story(self.rival, "Rival scoop")
        self.save_story(self.marta, scoop, add_highlights=["Rival scoop"], add_user_tags=["rivals"])
        team_save = (self.owner.pk, self.team.pk, self.marta.pk, ["rivals"], None, ["Rival scoop"])

        self.save_story(
            self.rosa,
            scoop,
            remove_highlights=["Rival scoop"],
            remove_user_tags=["rivals"],
            add_highlights=["Leaked"],
            add_user_tags=["leak"],
        )

        # apps/team/test_team_saves.py: rosa's request makes a save of her own, with its changes.
        self.assertEqual(
            self.held_by_hash(scoop),
            sorted([team_save, (self.rosa.pk, None, None, ["leak"], None, ["Leaked"])]),
        )
        self.assertEqual(
            self.makers_shown(self.marta, self.rival, "Rival scoop")["site"],
            ({"Rival scoop": self.marta.pk}, None),
        )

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

    def test_two_teammates_changing_one_team_save_at_the_same_moment_keep_both_changes(self):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair, add_user_tags=["port"])
        save_to_team = SavedStories.save_to_team

        def tomas_changes_it_meanwhile(saves, story):
            found = save_to_team(saves, story)
            if saves.user_id == self.marta.pk:
                self.save_story(
                    self.tomas, story, add_highlights=["Ferries run late"], remove_user_tags=["port"]
                )
            return found

        with patch.object(
            SavedStories, "save_to_team", autospec=True, side_effect=tomas_changes_it_meanwhile
        ):
            self.save_story(self.marta, fair, add_highlights=["Pier closes"], add_user_tags=["council"])

        self.assertEqual(
            self.held_by_hash(fair),
            [
                (
                    self.owner.pk,
                    self.team.pk,
                    self.rosa.pk,
                    ["council"],
                    None,
                    ["Ferries run late", "Pier closes"],
                )
            ],
        )
        makers = {"Ferries run late": self.tomas.pk, "Pier closes": self.marta.pk}
        self.assertEqual(self.makers_shown(self.rosa, self.harbor, "Harbor fair")["site"], (makers, None))
        self.assertEqual(self.counts(self.owner)[1:], ({"council": 1}, {self.harbor.pk: 1}, 1))

    def test_a_teammates_change_meeting_an_unsave_of_the_team_save_at_that_moment_brings_none_of_it_back(
        self,
    ):
        fair = self.story(self.harbor, "Harbor fair")
        self.save_story(self.rosa, fair, add_user_tags=["port"])
        save_to_team = SavedStories.save_to_team

        def tomas_unsaves_it_meanwhile(saves, story):
            found = save_to_team(saves, story)
            self.unsave_story(self.tomas, story)
            return found

        with patch.object(
            SavedStories, "save_to_team", autospec=True, side_effect=tomas_unsaves_it_meanwhile
        ):
            answer = self.reader_post(
                self.marta,
                "mark_story_hash_as_starred",
                story_hash=fair.story_hash,
                add_highlights=["Pier closes"],
                add_user_tags=["council"],
            )

        self.assertEqual(answer["code"], -1)
        self.assertEqual(self.held_by_hash(fair), [])
        self.assertEqual(self.counts(self.owner), (0, {}, {}, 0))


class Test_TeamSavesOfOneGuid(TeamSavesMixin, TestCase):
    """Two sites can carry stories with the same guid, and the owner's account holds one save of a guid
    (apps/team/saves.py). The team's save of a story is that story's: a save of another story is never read, changed
    or answered with when a story with its guid is saved, and when it holds the owner's one place for the guid, a
    teammate's save goes to their own account and the owner's is refused. harbor is seen by everyone, rival only by
    marta and the owner."""

    HIDDEN_SAVE_MARKS = ("rivals", "Call the desk", "Rival wire")

    def setUp(self):
        super().setUp()
        self.shared = self.story_with_guid(self.harbor, "Harbor wire", "wire-1")
        self.hidden = self.story_with_guid(self.rival, "Rival wire", "wire-1")

    def save_hidden(self, user):
        return self.save_story(
            user, self.hidden, user_tags=["rivals"], user_notes="Call the desk", highlights=["wire"]
        )

    def assert_nothing_of_the_hidden_save(self, *answers):
        for answer in answers:
            text = json.encode(answer)
            for mark in self.HIDDEN_SAVE_MARKS:
                self.assertNotIn(mark, text)

    def test_a_members_save_of_a_story_whose_guid_the_team_saved_on_a_site_they_cannot_see_is_their_own(self):
        self.save_hidden(self.marta)
        hidden_save = [(self.owner.pk, self.team.pk, self.marta.pk, ["rivals"], "Call the desk", ["wire"])]
        self.assertEqual(self.held_by_hash(self.hidden), hidden_save)

        saved = self.save_story(self.rosa, self.shared, user_tags=["port"])

        self.assertEqual(self.held_by_hash(self.hidden), hidden_save)
        self.assertEqual(self.held_by_hash(self.shared), [(self.rosa.pk, None, None, ["port"], None, [])])
        self.assertEqual(self.answer_counts(saved), (1, {"port": 1}, {self.harbor.pk: 1}, 0))
        story = self.payload_story(self.rosa, self.harbor, "Harbor wire")
        listed = self.reader_get(self.rosa, "starred_stories")["stories"]
        self.assertEqual(
            (story.get("starred"), story.get("user_tags"), story.get("team_saved_by")), (True, ["port"], None)
        )
        self.assertEqual(
            [(entry["story_title"], entry["user_tags"]) for entry in listed], [("Harbor wire", ["port"])]
        )
        self.assert_nothing_of_the_hidden_save(saved, story, listed, self.feed_list(self.rosa))

        # apps/team/test_team_saves.py: the owner's one place for the guid holds the team's save of the hidden story,
        # so the owner's own save of the shared story is refused and the team's save stays as it was.
        refused = self.reader_post(
            self.owner, "mark_story_hash_as_starred", story_hash=self.shared.story_hash, user_tags=["owner"]
        )
        self.assertEqual(refused["code"], -1)
        self.assertEqual(self.held_by_hash(self.hidden), hidden_save)
        self.assertFalse(self.payload_story(self.owner, self.harbor, "Harbor wire").get("starred"))

        # apps/team/test_team_saves.py: an unsave by guid is of rosa's own save, and tomas, who holds none, reaches
        # nothing of a site he cannot see.
        self.reader_post(self.rosa, "mark_story_as_unstarred", story_id="wire-1")
        self.reader_post(self.tomas, "mark_story_as_unstarred", story_id="wire-1")
        self.assertEqual((self.held_by_hash(self.shared), self.held_by_hash(self.hidden)), ([], hidden_save))

    def test_a_members_save_of_a_team_story_that_is_their_own_changes_it_by_the_changes_named(self):
        self.save_hidden(self.marta)
        hidden_save = [(self.owner.pk, self.team.pk, self.marta.pk, ["rivals"], "Call the desk", ["wire"])]

        self.save_story(self.rosa, self.shared, add_highlights=["Harbor"], add_user_tags=["port"])
        self.save_story(self.rosa, self.shared, add_highlights=["delays"], add_user_tags=["boats"])
        saved = self.save_story(self.rosa, self.shared, remove_user_tags=["port"])

        self.assertEqual(
            (self.held_by_hash(self.shared), self.held_by_hash(self.hidden)),
            ([(self.rosa.pk, None, None, ["boats"], None, ["Harbor", "delays"])], hidden_save),
        )
        self.assertEqual(self.answer_counts(saved), (1, {"boats": 1}, {self.harbor.pk: 1}, 1))
        self.assertNotIn("highlighted_by", self.stored_save(self.rosa, self.shared))
        story = self.payload_story(self.rosa, self.harbor, "Harbor wire")
        self.assertEqual((story["highlights"], story.get("highlighted_by")), (["Harbor", "delays"], None))

    def test_a_managers_save_of_a_hidden_story_whose_guid_the_team_saved_on_a_shared_site_is_their_own(self):
        pier = self.site("pier")
        self.own_folders(self.rosa, [pier.pk])
        column = self.story_with_guid(pier, "Pier wire", "wire-1")
        self.save_story(self.rosa, column, user_tags=["mine"])

        self.save_story(self.rosa, self.shared, user_tags=["port"])
        shared_save = [(self.owner.pk, self.team.pk, self.rosa.pk, ["port"], None, [])]
        self.assertEqual(self.held_by_hash(self.shared), shared_save)
        self.assertEqual(self.held_by_hash(column), [(self.rosa.pk, None, None, ["mine"], None, [])])

        saved = self.save_hidden(self.marta)

        self.assertEqual(self.held_by_hash(self.shared), shared_save)
        self.assertEqual(
            self.held_by_hash(self.hidden),
            [(self.marta.pk, None, None, ["rivals"], "Call the desk", ["wire"])],
        )
        self.assertEqual(
            self.answer_counts(saved),
            (2, {"port": 1, "rivals": 1}, {self.harbor.pk: 1, self.rival.pk: 1}, 1),
        )
        story = self.payload_story(self.marta, self.rival, "Rival wire")
        self.assertEqual(
            (
                story.get("starred"),
                story.get("user_tags"),
                story.get("user_notes"),
                story.get("team_saved_by"),
            ),
            (True, ["rivals"], "Call the desk", None),
        )
        listed = self.reader_get(self.rosa, "starred_stories")["stories"]
        self.assertEqual(sorted(self.titles(listed)), ["Harbor wire", "Pier wire"])
        self.assert_nothing_of_the_hidden_save(
            listed, self.feed_list(self.rosa), self.payload_story(self.rosa, self.harbor, "Harbor wire")
        )

    def test_a_members_save_meeting_another_storys_save_of_its_guid_at_that_moment_is_their_own(self):
        save_to_team = SavedStories.save_to_team

        def marta_saves_the_hidden_story_meanwhile(saves, story):
            found = save_to_team(saves, story)
            MStarredStory.objects.create(
                user_id=self.owner.pk,
                team_id=self.team.pk,
                saved_by=self.marta.pk,
                story_feed_id=self.hidden.story_feed_id,
                story_guid=self.hidden.story_guid,
                story_title=self.hidden.story_title,
                story_date=self.hidden.story_date,
                starred_date=datetime.datetime.now(),
                user_tags=["rivals"],
            )
            return found

        with patch.object(
            SavedStories, "save_to_team", autospec=True, side_effect=marta_saves_the_hidden_story_meanwhile
        ):
            saved = self.save_story(self.rosa, self.shared, user_tags=["port"])

        self.assertEqual(
            self.held_by_hash(self.hidden),
            [(self.owner.pk, self.team.pk, self.marta.pk, ["rivals"], None, [])],
        )
        self.assertEqual(self.held_by_hash(self.shared), [(self.rosa.pk, None, None, ["port"], None, [])])
        self.assertEqual(self.answer_counts(saved), (1, {"port": 1}, {self.harbor.pk: 1}, 0))


class Test_TeamSavedCountsKept(TeamSavesMixin, ExtrasRecordingMixin, TestCase):
    """A teammate's saved counts, their own and the team's saves on the team sites they see, are kept between feed
    lists (apps/team/saves.py team_counts): a feed list after no change reads no saved story, the next one after any
    change to what the counts hold has it, and nobody is given the counts of what another teammate sees. rosa follows
    pier herself; marta also sees rival; the owner saved forecast on their own weather."""

    def setUp(self):
        super().setUp()
        self.pier = self.site("pier")
        self.own_folders(self.rosa, [self.pier.pk])
        self.column = self.story(self.pier, "Pier column")
        self.fair = self.story(self.harbor, "Harbor fair")
        self.notice = self.story(self.city, "City notice")
        self.scoop = self.story(self.rival, "Rival scoop")
        self.forecast = self.story(self.weather, "Forecast")
        self.save_story(self.owner, self.forecast, user_tags=["desk"])
        self.save_story(self.rosa, self.column, user_tags=["mine"])
        self.save_story(self.tomas, self.fair, user_tags=["port"])
        self.save_story(self.marta, self.scoop, user_tags=["rivals"])

    def load(self, user, flat=False):
        """The saved counts of a person's feed list (answer_counts), and the Mongo commands it sent to count the
        team's saves: those that read the team's saves or the person's own on team sites. A feed list also counts the
        saves of a person who has none of their own, as it always has."""
        client = self.client_for(user)
        _, _, mongo_commands, response = self.record_commands(
            lambda: client.get("/reader/feeds", {"flat": "true" if flat else "false"})
        )
        self.assertEqual(response.status_code, 200)
        read_saves = [
            command
            for command in mongo_commands
            if '"starred_stories"' in command and ('"team_id"' in command or '"story_feed_id"' in command)
        ]
        return self.answer_counts(json.decode(response.content)), read_saves

    def seen(self, total, tags, feeds, highlights=0):
        return (total, tags, {feed.pk: count for feed, count in feeds.items()}, highlights)

    def test_a_second_feed_list_reads_no_saved_story_and_each_teammate_gets_what_they_see(self):
        rosas = self.seen(2, {"mine": 1, "port": 1}, {self.pier: 1, self.harbor: 1})
        martas = self.seen(2, {"port": 1, "rivals": 1}, {self.harbor: 1, self.rival: 1})

        counts, read_saves = self.load(self.rosa)
        self.assertEqual((counts, len(read_saves)), (rosas, 2))
        for flat in (False, True):
            with self.subTest(flat=flat):
                self.assertEqual(self.load(self.rosa, flat), (rosas, []))
        self.assertEqual(self.load(self.marta)[0], martas)
        self.assertEqual(self.load(self.marta), (martas, []))
        self.assertEqual(self.load(self.rosa), (rosas, []))

    def test_the_next_feed_list_after_any_change_to_what_a_teammate_sees_has_it(self):
        competitors = TeamFolder.objects.get(team=self.team, title="Competitors")
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)

        def next_feed_list(change, expected):
            with self.subTest(change=change):
                self.assertEqual(self.load(self.rosa)[0], expected)

        self.assertEqual(
            self.load(self.rosa)[0], self.seen(2, {"mine": 1, "port": 1}, {self.pier: 1, self.harbor: 1})
        )

        saved = self.reader_post(
            self.tomas,
            "mark_story_as_starred",
            story_id=self.notice.story_guid,
            feed_id=self.city.pk,
            user_tags=["council"],
        )
        self.assertEqual(saved["code"], 1)
        next_feed_list(
            "a team save made by story id",
            self.seen(3, {"mine": 1, "port": 1, "council": 1}, {self.pier: 1, self.harbor: 1, self.city: 1}),
        )
        self.save_story(self.tomas, self.notice, user_tags=["council", "budget"])
        next_feed_list(
            "a team save retagged",
            self.seen(
                3,
                {"mine": 1, "port": 1, "council": 1, "budget": 1},
                {self.pier: 1, self.harbor: 1, self.city: 1},
            ),
        )
        self.save_story(self.tomas, self.fair, user_tags=["port"], highlights=["Harbor"])
        next_feed_list(
            "a team save gaining highlights",
            self.seen(
                3,
                {"mine": 1, "port": 1, "council": 1, "budget": 1},
                {self.pier: 1, self.harbor: 1, self.city: 1},
                1,
            ),
        )
        self.unsave_story(self.tomas, self.notice)
        next_feed_list(
            "a team save removed", self.seen(2, {"mine": 1, "port": 1}, {self.pier: 1, self.harbor: 1}, 1)
        )
        self.save_story(self.owner, self.fair, user_tags=["port", "owner"], highlights=["Harbor"])
        next_feed_list(
            "the owner's own edit of a team save",
            self.seen(2, {"mine": 1, "port": 1, "owner": 1}, {self.pier: 1, self.harbor: 1}, 1),
        )
        renamed = self.client_for(self.owner).post(
            "/reader/rename_starred_tag", {"old_tag_name": "port", "new_tag_name": "wharf"}
        )
        self.assertEqual(json.decode(renamed.content)["code"], 1)
        next_feed_list(
            "the owner renaming a tag the team's save has",
            self.seen(2, {"mine": 1, "wharf": 1, "owner": 1}, {self.pier: 1, self.harbor: 1}, 1),
        )
        removed = self.client_for(self.owner).post("/reader/delete_starred_tag", {"tag_name": "owner"})
        self.assertEqual(json.decode(removed.content)["code"], 1)
        settled = self.seen(2, {"mine": 1, "wharf": 1}, {self.pier: 1, self.harbor: 1}, 1)
        next_feed_list("the owner removing a tag from the team's save", settled)

        with_rival = self.seen(
            3, {"mine": 1, "wharf": 1, "rivals": 1}, {self.pier: 1, self.harbor: 1, self.rival: 1}, 1
        )
        self.add_sites(self.city_hall, self.rival)
        next_feed_list("a site added to a team folder the person sees", with_rival)
        self.assertIsNone(remove_team_site(owner_seat, self.city_hall, self.rival))
        next_feed_list("a site taken out of a team folder the person sees", settled)
        shared = self.team_post(
            self.owner,
            "folders/audience",
            folder_id=competitors.pk,
            audience="chosen",
            user_ids=[self.marta.pk, self.rosa.pk],
        )
        self.assertEqual(shared["code"], 1)
        next_feed_list("a team folder shared with the person", with_rival)
        self.team_post(
            self.owner,
            "folders/audience",
            folder_id=competitors.pk,
            audience="chosen",
            user_ids=[self.marta.pk],
        )
        next_feed_list("a team folder no longer shared with the person", settled)
        self.assertIsNone(remove_team_site(owner_seat, None, self.harbor))
        next_feed_list("a site leaving the team", self.seen(1, {"mine": 1}, {self.pier: 1}))
        self.add_sites(self.root, self.harbor)
        next_feed_list("the site joining the team again", settled)

        # apps/team/test_team_saves.py: weather joins the team with the owner's own save of forecast from before,
        # so rosa's save of it is her own.
        self.add_sites(self.city_hall, self.weather)
        self.save_story(self.rosa, self.forecast, user_tags=["weather"])
        next_feed_list(
            "the person's own save of a story on a team site",
            self.seen(
                3, {"mine": 1, "wharf": 1, "weather": 1}, {self.pier: 1, self.harbor: 1, self.weather: 1}, 1
            ),
        )
        self.unsave_story(self.rosa, self.forecast)
        next_feed_list("the person's own unsave of a story on a team site", settled)

        # apps/team/test_team_saves.py: pier joins the team and the team saves rosa's column too, which she sees
        # once, as her own, until her own saves go.
        self.add_sites(self.city_hall, self.pier)
        self.save_story(self.tomas, self.column, user_tags=["team"])
        next_feed_list("a team save of a story the person saved themselves", settled)
        deleted = self.client_for(self.rosa).post("/profile/delete_starred_stories")
        self.assertEqual(json.decode(deleted.content)["code"], 1)
        next_feed_list(
            "the person's own saves removed, the team's staying",
            self.seen(2, {"team": 1, "wharf": 1}, {self.pier: 1, self.harbor: 1}, 1),
        )

        self.leave(self.rosa)
        next_feed_list("the person's seat ending", self.seen(0, {}, {}))

    def test_a_teammate_whose_own_save_on_a_team_site_goes_and_another_comes_has_each_save_counted_once(self):
        # apps/team/test_team_saves.py: rosa saved Harbor tour on her own before harbor joined the team, and tomas
        # saved it for the team since. The owner saved Harbor lights on their own before, so rosa's save of it will be
        # her own.
        tour = self.story(self.harbor, "Harbor tour", days_ago=3)
        lights = self.story(self.harbor, "Harbor lights", days_ago=2)
        self.own_save(self.rosa, tour, days_ago=3, user_tags=["tour"])
        self.own_save(self.owner, lights, days_ago=3)
        for user in (self.rosa, self.owner):
            MStarredStoryCounts.count_for_user(user.pk)
        self.save_story(self.tomas, tour, user_tags=["port"])
        self.assertEqual(
            self.load(self.rosa)[0],
            self.seen(3, {"mine": 1, "tour": 1, "port": 1}, {self.pier: 1, self.harbor: 2}),
        )

        # Her saves from before two days ago go, which takes her own Harbor tour and leaves the team's.
        deleted = self.client_for(self.rosa).post(
            "/profile/delete_starred_stories", {"timestamp": int(time.time()) - 2 * 24 * 60 * 60}
        )
        self.assertEqual(json.decode(deleted.content)["stories_deleted"], 1)
        self.save_story(self.rosa, lights)
        self.assertEqual(self.held_by_hash(lights)[-1][:3], (self.rosa.pk, None, None))

        self.assertEqual(
            self.load(self.rosa)[0], self.seen(4, {"mine": 1, "port": 2}, {self.pier: 1, self.harbor: 3})
        )

    def test_a_teammates_own_unsave_on_a_team_site_has_their_next_feed_list_count_what_they_hold(self):
        # apps/team/test_team_saves.py: rosa saved Harbor tour on her own before harbor joined the team, and the team
        # saved Harbor lights.
        tour = self.story(self.harbor, "Harbor tour", days_ago=3)
        lights = self.story(self.harbor, "Harbor lights", days_ago=2)
        self.own_save(self.rosa, tour, days_ago=3)
        MStarredStoryCounts.count_for_user(self.rosa.pk)
        self.save_story(self.tomas, lights, user_tags=["port"])
        self.assertEqual(
            self.load(self.rosa)[0], self.seen(4, {"mine": 1, "port": 2}, {self.pier: 1, self.harbor: 3})
        )

        self.unsave_story(self.rosa, tour)
        # An own save of the team's Harbor lights made outside the save endpoints, as an IFTTT applet makes one, which
        # counts her saves again.
        self.own_save(self.rosa, lights, days_ago=0)
        MStarredStoryCounts.count_for_user(self.rosa.pk)

        self.assertEqual(
            self.load(self.rosa)[0], self.seen(3, {"mine": 1, "port": 1}, {self.pier: 1, self.harbor: 2})
        )


class Test_SavedHighlightsCount(TeamSavesMixin, TestCase):
    """The Highlights count is how many saved stories have highlights (apps/rss_feeds/models.py
    MStarredStoryCounts.adjust_highlights_count), however many each has: a person's own, and the team's, which the
    owner's account counts."""

    COUNTED = [
        ("saved with none", 0),
        ("none to two at once", 1),
        ("two to one", 1),
        ("one replaced by another", 1),
        ("one to none", 0),
        ("a new save that arrives with two", 1),
    ]

    def highlights_counted(self, saver, site, highlights_count):
        """The Highlights count after each of saver's saves of two stories of a site, as highlights_count reads it
        from the save's answer."""
        first, second = self.story(site, "Ferry fares"), self.story(site, "Gala night", days_ago=2)
        counted = []
        for name, highlights in (
            ("saved with none", []),
            ("none to two at once", ["Ferry", "fares"]),
            ("two to one", ["Ferry"]),
            ("one replaced by another", ["fares"]),
            ("one to none", []),
        ):
            counted.append((name, highlights_count(self.save_story(saver, first, highlights=highlights))))
        saved = self.save_story(saver, second, highlights=["Gala", "night"])
        counted.append(("a new save that arrives with two", highlights_count(saved)))
        return counted

    def test_a_persons_highlights_count_follows_their_saves_gaining_and_losing_highlights(self):
        site = self.site("solo-site")
        self.own_folders(self.solo, [site.pk])
        counted = self.highlights_counted(self.solo, site, lambda saved: self.answer_counts(saved)[3])
        self.assertEqual(counted, self.COUNTED)

    def test_the_teams_highlights_count_follows_its_saves_gaining_and_losing_highlights(self):
        # apps/team/test_team_saves.py: the team's count is the owner's, which their own feed list gives them.
        counted = self.highlights_counted(self.rosa, self.harbor, lambda saved: self.counts(self.owner)[3])
        self.assertEqual(counted, self.COUNTED)


class Test_TeamSavedStoriesFeeds(TeamSavesMixin, TestCase):
    """A person's saved stories feeds are at addresses of their own, their id and their secret token, the ones their
    saved counts give each tag. A teammate's list what they see when the feed is fetched, as their saved list does:
    their own saves and the team's on the team sites they see, newest first (apps/reader/views.py
    starred_stories_rss_feed_tag). harbor and city are seen by everyone, rival only by marta and the owner, and rosa
    follows pier herself."""

    def setUp(self):
        super().setUp()
        pier = self.site("pier")
        self.own_folders(self.rosa, [pier.pk])
        self.save_story(
            self.tomas, self.story(self.harbor, "Harbor fair"), user_tags=["port"], highlights=["fair"]
        )
        self.save_story(self.marta, self.story(self.city, "City notice"), user_tags=["council"])
        self.save_story(
            self.marta,
            self.story(self.rival, "Rival scoop"),
            user_tags=["port", "rivals"],
            highlights=["scoop"],
        )
        self.save_story(self.rosa, self.story(pier, "Pier column"), user_tags=["port", "mine"])

    def addresses(self, user):
        """{tag, "Highlights", or "" for all saved stories: (the feed address the person's counts give it, its
        count)}."""
        feed_list = self.feed_list(user)
        return {
            count["tag"]
            or ("Highlights" if count["is_highlights"] else ""): (
                urlparse(count["feed_address"]).path,
                count["count"],
            )
            for count in feed_list["starred_counts"]
            if not count["feed_id"]
        }

    def feed(self, path):
        """The titles a saved stories feed lists, newest first, or the status it answers with when it lists none."""
        response = self.client_for(None).get(path)
        if response.status_code != 200:
            return response.status_code
        return FEED_ENTRY_TITLE.findall(response.content.decode())

    def test_a_teammates_feeds_list_what_their_counts_say_of_the_saves_they_see(self):
        token = Profile.objects.get(user=self.rosa).secret_token
        addresses = self.addresses(self.rosa)
        listed = {
            "": ["Pier column", "City notice", "Harbor fair"],
            "council": ["City notice"],
            "port": ["Pier column", "Harbor fair"],
            "mine": ["Pier column"],
            "Highlights": ["Harbor fair"],
        }
        self.assertEqual(sorted(addresses), sorted(listed))
        for name, titles in listed.items():
            path, count = addresses[name]
            with self.subTest(feed=name):
                self.assertTrue(path.startswith("/reader/starred_rss/%s/%s/" % (self.rosa.pk, token)), path)
                self.assertEqual((self.feed(path), count), (titles, len(titles)))

        martas = self.addresses(self.marta)
        self.assertEqual(self.feed(martas["port"][0]), ["Rival scoop", "Harbor fair"])
        other_token = Profile.objects.get(user=self.marta).secret_token
        self.assertEqual(self.feed(addresses["council"][0].replace(token, other_token)), 403)

        self.leave(self.rosa)
        self.assertEqual(
            (
                self.feed(addresses[""][0]),
                self.feed(addresses["port"][0]),
                self.feed(addresses["council"][0]),
            ),
            (["Pier column"], ["Pier column"], 404),
        )


class Test_TeamSaveSharedNotes(TeamSavesMixin, TestCase):
    """Q8: one shared note for the team on a team save that anyone can edit, naming who last edited it
    (team_notes_by) across single feed, river, and saved story lists, preserving the note editor when another
    teammate changes only tags or highlights, clearing attribution when the note is cleared, and naming a former
    teammate editor via team_former_readers."""

    def test_shared_note_tracks_last_editor_preserves_across_tag_edits_and_names_former_teammates(self):
        fair = self.story(self.harbor, "Harbor fair")
        forecast = self.story(self.weather, "Forecast")

        # Rosa saves fair with a note; single feed, river, and starred stories all report rosa as team_notes_by.
        self.save_story(self.rosa, fair, user_tags=["port"], user_notes="Verify permit date.")
        for path, params in (
            ("feed/%s" % self.harbor.pk, {}),
            ("river_stories", {"feeds": [self.harbor.pk]}),
            ("starred_stories", {}),
        ):
            with self.subTest(list=path):
                answer = self.reader_get(self.tomas, path, **params)
                story = next(s for s in answer["stories"] if s["story_hash"] == fair.story_hash)
                self.assertEqual(story["user_notes"], "Verify permit date.")
                self.assertEqual(story["team_notes_by"]["user_id"], self.rosa.pk)
                self.assertIn("at", story["team_notes_by"])

        # Tomas adds a highlight via merge without editing the note -> rosa stays the note's editor.
        self.save_story(
            self.tomas,
            fair,
            add_highlights=["Harbor fair"],
            user_notes="Verify permit date.",
        )
        answer = self.reader_get(self.marta, "starred_stories")
        story = next(s for s in answer["stories"] if s["story_hash"] == fair.story_hash)
        self.assertEqual(story["team_notes_by"]["user_id"], self.rosa.pk)

        # Tomas edits the note -> team_notes_by switches to tomas.
        self.save_story(self.tomas, fair, add_user_tags=["verified"], user_notes="Confirmed for Saturday.")
        answer = self.reader_get(self.marta, "starred_stories")
        story = next(s for s in answer["stories"] if s["story_hash"] == fair.story_hash)
        self.assertEqual(story["user_notes"], "Confirmed for Saturday.")
        self.assertEqual(story["team_notes_by"]["user_id"], self.tomas.pk)

        # If tomas leaves the team, team_former_readers names him for the note.
        self.leave(self.tomas)
        answer = self.reader_get(self.marta, "starred_stories")
        self.assertEqual(answer["team_former_readers"][str(self.tomas.pk)], self.tomas.username)

        # Clearing the note clears team_notes_by while preserving existing tags and highlights.
        self.save_story(self.marta, fair, user_notes="")
        answer = self.reader_get(self.marta, "starred_stories")
        story = next(s for s in answer["stories"] if s["story_hash"] == fair.story_hash)
        self.assertNotIn("team_notes_by", story)
        self.assertEqual(sorted(story["user_tags"]), ["port", "verified"])
        self.assertEqual(story["highlights"], ["Harbor fair"])

        # Posting only a new note keeps existing tags and highlights intact.
        self.save_story(self.rosa, fair, user_notes="Follow-up note only.")
        answer = self.reader_get(self.marta, "starred_stories")
        story = next(s for s in answer["stories"] if s["story_hash"] == fair.story_hash)
        self.assertEqual(story["user_notes"], "Follow-up note only.")
        self.assertEqual(sorted(story["user_tags"]), ["port", "verified"])
        self.assertEqual(story["highlights"], ["Harbor fair"])

        # Owner's own personal save never carries team_notes_by.
        self.save_story(self.owner, forecast, user_notes="My private weather note.")
        owner_answer = self.reader_get(self.owner, "starred_stories")
        personal = next(s for s in owner_answer["stories"] if s["story_hash"] == forecast.story_hash)
        self.assertEqual(personal["user_notes"], "My private weather note.")
        self.assertNotIn("team_notes_by", personal)
