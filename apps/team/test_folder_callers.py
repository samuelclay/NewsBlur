"""Every server path that maps a folder to its sites sees the team's folders (apps/reader/folders.py
resolve_folders): folder scoped training, folder auto mark read, folder RSS, the briefing, IFTTT, marking a folder
unread, the trainer and classifier notifications. Team sites are held on the team owner's account, so what a team
folder does to its sites is tested as the owner, and who can see a folder is tested as members."""

import datetime
import time
from unittest.mock import patch

import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.analyzer.models import MClassifierPrompt, MClassifierTitle
from apps.briefing.scoring import select_briefing_stories
from apps.notifications.models import MUserClassifierNotification
from apps.profile.models import Profile
from apps.reader.models import MFolderAutoMarkRead, UserSubscription
from apps.reader.tasks import MarkStoriesAsUnread
from apps.rss_feeds.models import Feed, MStory
from apps.social.models import MSocialProfile, MSocialSubscription
from apps.statistics.rtrending import RTrendingStory
from apps.team.grants import deactivate_team
from apps.team.test_folders import TeamFoldersMixin
from utils import json_functions as json

# apps/team/test_folder_callers.py: the first ids these tests give accounts and sites. The dev server shares the
# Redis these tests write read state, story indexes, subscriber counts and river caches to, and none of its ids
# reach this high.
FIRST_USER_ID = 900000
FIRST_FEED_ID = 990000000
FIRST_IDS = (("auth_user", FIRST_USER_ID), ("feeds", FIRST_FEED_ID))
WRITTEN_REDIS_POOLS = ("REDIS_STORY_HASH_POOL", "REDIS_POOL", "REDIS_FEED_SUB_POOL")

CITY_HALL = "Harbor Dispatch - City Hall"


class TeamFolderCallersMixin(TeamFoldersMixin):
    """apps/team/test_folder_callers.py: Harbor Dispatch with City Hall (city) and harbor directly in the team's top
    level folder, both followed by the owner, who also files weather in a folder of their own, Desk."""

    # apps/team/test_folder_callers.py: the first account and site ids this class's tests get. A class may start
    # higher, in a block of its own, and stays at or above FIRST_USER_ID and FIRST_FEED_ID.
    first_ids = FIRST_IDS

    def setUp(self):
        # apps/team/test_folder_callers.py: a sequence keeps its place through a test's rollback, so it goes back
        # to where it was for the tests that follow.
        with connection.cursor() as cursor:
            for table, first_id in self.first_ids:
                cursor.execute("SELECT pg_get_serial_sequence(%s, 'id')", [table])
                sequence = cursor.fetchone()[0]
                cursor.execute("SELECT last_value, is_called FROM %s" % sequence)
                self.addCleanup(self.set_sequence, sequence, *cursor.fetchone())
                self.set_sequence(sequence, first_id, False)
        self.addCleanup(self.delete_written_state)
        super().setUp()
        self.patch(MarkStoriesAsUnread, "delay", side_effect=MarkStoriesAsUnread)
        self.r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.city, self.harbor, self.weather = (self.site(name) for name in ("city", "harbor", "weather"))
        self.city_hall = self.team_folder("City Hall", feeds=[self.city])
        self.add_sites(self.root, self.harbor)
        self.own_folders(self.owner, [{"Desk": [self.weather.pk]}])
        # apps/team/test_folder_callers.py: unread story lists only read sites that have unread stories.
        UserSubscription.objects.filter(user=self.owner).update(unread_count_neutral=1)
        Profile.objects.filter(user=self.owner).update(last_seen_on=datetime.datetime.now())

    def set_sequence(self, sequence, value, is_called):
        with connection.cursor() as cursor:
            cursor.execute("SELECT setval(%s, %s, %s)", [sequence, value, is_called])

    def delete_written_state(self):
        user_ids = list(User.objects.filter(pk__gte=FIRST_USER_ID).values_list("pk", flat=True))
        feed_ids = list(Feed.objects.filter(pk__gte=FIRST_FEED_ID).values_list("pk", flat=True))
        ids = {str(written_id) for written_id in user_ids + feed_ids}
        for pool in WRITTEN_REDIS_POOLS:
            r = redis.Redis(connection_pool=getattr(settings, pool))
            # apps/team/test_folder_callers.py: every key naming one of these ids after a colon, an account's own
            # read set (RS:<user id>) as much as a site's. Each of them is a 9 and five or more digits, from
            # FIRST_USER_ID or FIRST_FEED_ID up, and a key goes only when one of its parts is exactly such an id.
            for key in r.scan_iter(match="*:9[0-9][0-9][0-9][0-9][0-9]*", count=1000):
                if ids & set(key.split(":")):
                    r.delete(key)
        # apps/team/test_folder_callers.py: a team's last read of each site (apps/team/reads.py) names sites only in
        # its fields. Test teams reuse the dev server's team ids, so only these tests' sites leave it.
        last_reads = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        last_reads_key = "TL:%s" % self.team.pk
        test_sites = [feed_id for feed_id in last_reads.hkeys(last_reads_key) if feed_id in ids]
        if test_sites:
            last_reads.hdel(last_reads_key, *test_sites)
        # apps/team/test_folder_callers.py: and each teammate's last read of each site, "<user id>:<feed id>".
        reader_reads_key = "TLR:%s" % self.team.pk
        test_fields = [field for field in last_reads.hkeys(reader_reads_key) if ids & set(field.split(":"))]
        if test_fields:
            last_reads.hdel(reader_reads_key, *test_fields)
        # apps/team/test_folder_callers.py: the blurblog profile a feed list makes for each account, and the follow of
        # its own blurblog that comes with it, go too: a later test's account with the same id would otherwise find
        # that profile and never follow its own blurblog, so its feed list would list one blurblog fewer.
        for document in (
            MClassifierTitle,
            MClassifierPrompt,
            MFolderAutoMarkRead,
            MUserClassifierNotification,
            MSocialProfile,
            MSocialSubscription,
        ):
            document.objects(user_id__in=user_ids).delete()
        MStory.objects(story_feed_id__in=feed_ids).delete()

    def story(self, feed, title, days_ago=1):
        story_date = datetime.datetime.now() - datetime.timedelta(days=days_ago)
        story = MStory(
            story_feed_id=feed.pk,
            story_date=story_date,
            story_title=title,
            story_content=title,
            story_guid="%s-%s" % (feed.pk, title),
            story_permalink="https://%s.example/%s" % (feed.feed_title, title.replace(" ", "-")),
        )
        story.save()
        self.r.zadd("zF:%s" % feed.pk, {story.story_hash: time.mktime(story_date.timetuple())})
        return story

    def train_folder(self, user, folder_name, title, score=1):
        MClassifierTitle.objects.create(
            user_id=user.pk,
            feed_id=0,
            social_user_id=0,
            title=title,
            score=score,
            scope="folder",
            folder_name=folder_name,
        )
        Profile.objects.filter(user=user).update(has_scoped_classifiers=True)

    def sub(self, user, feed):
        return UserSubscription.objects.get(user=user, feed=feed)

    def recount(self, user, feed):
        UserSubscription.objects.filter(user=user, feed=feed).update(needs_unread_recalc=True)
        self.sub(user, feed).calculate_feed_scores(silent=True, force=True)
        return self.sub(user, feed)

    def reader_get(self, user, path, **data):
        response = self.client_for(user).get("/reader/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def reader_post(self, user, path, **data):
        response = self.client_for(user).post("/reader/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def ifttt(self, user, path, **body):
        response = self.client_for(user).post(
            "/oauth/%s" % path, data=json.encode(body), content_type="application/json"
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)["data"]

    def title_scores(self, stories):
        return {story["story_title"]: story["intelligence"]["title"] for story in stories}


class Test_TeamFolderTraining(TeamFolderCallersMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.train_folder(self.owner, CITY_HALL, "budget")
        self.city_story = self.story(self.city, "Budget vote at city hall")
        self.harbor_story = self.story(self.harbor, "Budget for the harbor")

    def test_training_on_a_team_folder_scores_the_sites_in_it_and_no_others(self):
        city, harbor = self.recount(self.owner, self.city), self.recount(self.owner, self.harbor)
        self.assertEqual((city.unread_count_positive, city.unread_count_neutral), (1, 0))
        self.assertEqual((harbor.unread_count_positive, harbor.unread_count_neutral), (0, 1))

        for feed, score in ((self.city, 1), (self.harbor, 0)):
            with self.subTest(feed=feed.feed_title):
                stories = self.reader_get(self.owner, "feed/%s" % feed.pk, read_filter="all")["stories"]
                self.assertEqual(list(self.title_scores(stories).values()), [score])

        river = self.reader_get(
            self.owner, "river_stories", feeds=[self.city.pk, self.harbor.pk], read_filter="all"
        )
        self.assertEqual(
            self.title_scores(river["stories"]),
            {"Budget vote at city hall": 1, "Budget for the harbor": 0},
        )

        with patch.object(
            RTrendingStory,
            "get_well_read_story_hashes",
            return_value=[self.city_story.story_hash, self.harbor_story.story_hash],
        ):
            trending = self.reader_get(self.owner, "trending_stories")
        self.assertEqual(
            self.title_scores(trending["stories"]),
            {"Budget vote at city hall": 1, "Budget for the harbor": 0},
        )

    def test_the_trainer_lists_team_folders_and_their_training(self):
        def trained_titles(feed):
            trainer = self.reader_get(self.owner, "feeds_trainer", feed_id=feed.pk)
            return list(trainer[0]["classifiers"]["titles"])

        self.assertEqual(trained_titles(self.city), ["budget"])
        self.assertEqual(trained_titles(self.harbor), [])

        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.city.pk, social_user_id=0, title="ferry", score=-1
        )
        folders = self.reader_get(self.owner, "all_classifiers")["folders"]
        self.assertEqual(
            [(folder["folder_name"], [feed["feed_id"] for feed in folder["feeds"]]) for folder in folders],
            [(CITY_HALL, [self.city.pk])],
        )

    def test_saving_training_on_a_team_folder_recounts_the_sites_in_it(self):
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)

        response = self.client_for(self.owner).post(
            "/classifier/save",
            {"feed_id": self.city.pk, "scope": "folder", "folder_name": CITY_HALL, "like_title": "ferry"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.sub(self.owner, self.city).needs_unread_recalc)
        self.assertFalse(self.sub(self.owner, self.harbor).needs_unread_recalc)

    def test_a_prompt_on_a_team_folder_covers_the_sites_in_it(self):
        prompt = MClassifierPrompt.objects.create(
            user_id=self.owner.pk,
            feed_id=0,
            folder_id=CITY_HALL,
            prompt="ferry delays",
            classifier_type="focus",
        )

        prompts_by_feed = MClassifierPrompt.get_prompts_by_feed(self.owner.pk, [self.city.pk, self.harbor.pk])

        self.assertEqual(prompts_by_feed, {self.city.pk: [prompt]})

    def test_a_notification_on_a_team_folder_is_sent_for_stories_from_the_sites_in_it(self):
        MUserClassifierNotification.objects.create(
            user_id=self.owner.pk,
            classifier_type="title",
            classifier_value="budget",
            scope="folder",
            folder_name=CITY_HALL,
            is_email=True,
        )

        with patch.object(
            MUserClassifierNotification,
            "claim_story_channels",
            return_value={"email": False, "web": False, "ios": False, "android": False},
        ) as claim:
            MUserClassifierNotification.push_classifier_notifications(self.harbor.pk, 1)
            MUserClassifierNotification.push_classifier_notifications(self.city.pk, 1)

        self.assertEqual(
            [call.args[:2] for call in claim.call_args_list], [(self.owner.pk, self.city_story.story_hash)]
        )


class Test_TeamFolderAutoMarkRead(TeamFolderCallersMixin, TestCase):
    def test_auto_mark_read_on_the_teams_top_level_folder_applies_to_every_team_site_under_it(self):
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)

        saved = self.reader_post(
            self.owner, "save_folder_auto_mark_read", folder_title="Harbor Dispatch", auto_mark_read_days=2
        )

        self.assertEqual(saved["code"], 1)
        self.assertEqual(
            {
                feed.feed_title: self.sub(self.owner, feed).needs_unread_recalc
                for feed in (self.city, self.harbor)
            },
            {"city": True, "harbor": True},
        )
        self.assertFalse(self.sub(self.owner, self.weather).needs_unread_recalc)
        self.assertEqual(
            self.sub(self.owner, self.city).get_effective_auto_mark_read_days(), (2, "folder:Harbor Dispatch")
        )
        self.assertNotEqual(self.sub(self.owner, self.weather).get_effective_auto_mark_read_days()[0], 2)

        self.story(self.city, "Old city story", days_ago=3)
        self.story(self.weather, "Old weather story", days_ago=3)
        feeds = [self.city.pk, self.weather.pk]
        unread = self.reader_get(self.owner, "river_stories", feeds=feeds, read_filter="unread")
        self.assertEqual([story["story_title"] for story in unread["stories"]], ["Old weather story"])
        every = self.reader_get(self.owner, "river_stories", feeds=feeds, read_filter="all")
        self.assertEqual(
            {story["story_title"]: story["read_status"] for story in every["stories"]},
            {"Old city story": 1, "Old weather story": 0},
        )

    def test_a_nested_team_folder_takes_its_parents_setting_until_it_has_its_own_and_never_an_own_folders(
        self,
    ):
        # apps/team/test_folder_callers.py: the owner has a folder of their own named like the team's Budget, with a
        # setting saved under that name, as the web saves one.
        budget, rain = self.site("budget"), self.site("rain")
        self.team_folder("Budget", parent=self.city_hall, feeds=[budget])
        self.own_folders(self.owner, [{"Desk": [self.weather.pk]}, {"Budget": [rain.pk]}])
        team_budget = CITY_HALL + " - Budget"

        for folder_title, days in (("Budget", 9), (CITY_HALL, 2)):
            saved = self.reader_post(
                self.owner, "save_folder_auto_mark_read", folder_title=folder_title, auto_mark_read_days=days
            )
            self.assertEqual(saved["code"], 1)

        self.assertEqual(
            self.sub(self.owner, budget).get_effective_auto_mark_read_days(), (2, "folder:" + CITY_HALL)
        )
        self.assertEqual(self.sub(self.owner, rain).get_effective_auto_mark_read_days(), (9, "folder:Budget"))

        saved = self.reader_post(
            self.owner, "save_folder_auto_mark_read", folder_title=team_budget, auto_mark_read_days=5
        )

        self.assertEqual(saved["code"], 1)
        self.assertEqual(
            self.sub(self.owner, budget).get_effective_auto_mark_read_days(), (5, "folder:" + team_budget)
        )
        self.assertEqual(
            self.sub(self.owner, self.city).get_effective_auto_mark_read_days(), (2, "folder:" + CITY_HALL)
        )

    def test_a_setting_on_an_own_folder_never_reaches_the_team_folder_of_its_name(self):
        rain = self.site("rain")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk]}, {"City Hall": [rain.pk]}])

        for folder_title, days in (("City Hall", 1), ("Harbor Dispatch", 30)):
            saved = self.reader_post(
                self.owner, "save_folder_auto_mark_read", folder_title=folder_title, auto_mark_read_days=days
            )
            self.assertEqual(saved["code"], 1)

        self.assertEqual(
            self.sub(self.owner, rain).get_effective_auto_mark_read_days(), (1, "folder:City Hall")
        )
        self.assertEqual(
            self.sub(self.owner, self.city).get_effective_auto_mark_read_days(),
            (30, "folder:Harbor Dispatch"),
        )
        self.story(self.city, "Older city story", days_ago=2)
        self.story(rain, "Older rain story", days_ago=2)
        unread = self.reader_get(
            self.owner, "river_stories", feeds=[self.city.pk, rain.pk], read_filter="unread"
        )
        self.assertEqual([story["story_title"] for story in unread["stories"]], ["Older city story"])

    def test_a_team_titled_news_desk_never_takes_the_setting_of_an_own_folder_named_news(self):
        renamed = self.client_for(self.owner).post(
            "/team/rename", {"team_id": self.team.pk, "name": "News - Desk"}
        )
        self.assertEqual(json.decode(renamed.content)["code"], 1, renamed.content)
        rain = self.site("rain")
        self.own_folders(self.owner, [{"Desk": [self.weather.pk]}, {"News": [rain.pk]}])
        # apps/team/test_folder_callers.py: a setting on another team folder, so the folders a recount reads hold
        # the team's (apps/reader/folders.py RecountFolders).
        self.team_folder("Archive")
        archived = self.reader_post(
            self.owner,
            "save_folder_auto_mark_read",
            folder_title="News - Desk - Archive",
            auto_mark_read_days=30,
        )
        self.assertEqual(archived["code"], 1)
        UserSubscription.objects.filter(user=self.owner).update(needs_unread_recalc=False)

        saved = self.reader_post(
            self.owner, "save_folder_auto_mark_read", folder_title="News", auto_mark_read_days=1
        )

        self.assertEqual(saved["code"], 1)
        self.assertEqual(
            {feed.feed_title: self.sub(self.owner, feed).needs_unread_recalc for feed in (rain, self.city)},
            {"rain": True, "city": False},
        )
        self.assertEqual(self.sub(self.owner, rain).get_effective_auto_mark_read_days(), (1, "folder:News"))
        # apps/team/test_folder_callers.py: city in the team's City Hall and harbor in its top level folder have no
        # folder setting, as weather in the owner's Desk has none.
        no_setting = self.sub(self.owner, self.weather).get_effective_auto_mark_read_days()
        self.assertEqual(
            [
                self.sub(self.owner, feed).get_effective_auto_mark_read_days()
                for feed in (self.city, self.harbor)
            ],
            [no_setting, no_setting],
        )
        self.story(self.city, "Older city story", days_ago=2)
        self.story(rain, "Older rain story", days_ago=2)
        unread = self.reader_get(
            self.owner, "river_stories", feeds=[self.city.pk, rain.pk], read_filter="unread"
        )
        self.assertEqual([story["story_title"] for story in unread["stories"]], ["Older city story"])


class Test_TeamFolderSources(TeamFolderCallersMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.story(self.city, "Ferry schedule")
        self.story(self.harbor, "Harbor dredging")
        self.story(self.weather, "Storm warning")

    def test_the_folder_rss_feed_of_a_team_folder_lists_its_stories(self):
        token = Profile.objects.get(user=self.owner).secret_token

        def titles(unread_filter):
            response = self.client.get(
                "/reader/folder_rss/%s/%s/%s/city-hall" % (self.owner.pk, token, unread_filter)
            )
            self.assertEqual(response.status_code, 200)
            content = response.content.decode()
            return {
                title for title in ("Ferry schedule", "Harbor dredging", "Storm warning") if title in content
            }

        self.assertEqual(titles("unread"), {"Ferry schedule"})
        self.train_folder(self.owner, CITY_HALL, "ferry")
        self.assertEqual(titles("focus"), {"Ferry schedule"})

    def folder_feed(self, user, slug, token=None):
        token = token or Profile.objects.get(user=user).secret_token
        return self.client.get("/reader/folder_rss/%s/%s/unread/%s" % (user.pk, token, slug))

    def test_a_feed_address_answers_only_with_the_accounts_own_token(self):
        token = Profile.objects.get(user=self.owner).secret_token
        other_token = Profile.objects.get(user=self.rosa).secret_token
        self.assertNotEqual(token, other_token)

        # apps/team/test_folder_callers.py: the first request leaves a copy in the cache for the next minute.
        self.assertEqual(self.folder_feed(self.owner, "city-hall").status_code, 200)
        self.assertEqual(self.folder_feed(self.owner, "city-hall", token=other_token).status_code, 404)
        self.assertEqual(self.folder_feed(self.owner, "desk", token=other_token).status_code, 404)

        saved = "/reader/starred_rss/%s/%s"
        self.assertEqual(self.client.get(saved % (self.owner.pk, token)).status_code, 200)
        self.assertEqual(self.client.get(saved % (self.owner.pk, other_token)).status_code, 404)

    def test_a_team_folders_feed_ends_with_the_team(self):
        self.assertEqual(self.folder_feed(self.owner, "city-hall").status_code, 200)
        deactivate_team(self.team)
        # apps/team/test_folder_callers.py: the copy cached a moment ago was made from the team's folder.
        self.assertEqual(self.folder_feed(self.owner, "city-hall").status_code, 404)

    def test_a_folder_address_keeps_naming_the_persons_own_folder_when_the_team_has_one_of_that_name(self):
        self.team_folder("Desk", feeds=[self.city])
        content = self.folder_feed(self.owner, "desk").content.decode()
        self.assertIn("Storm warning", content)
        self.assertNotIn("Ferry schedule", content)

    def test_ifttt_finds_no_stories_in_a_team_folder_without_sites(self):
        self.team_folder("Night Desk")
        entries = self.ifttt(
            self.owner,
            "triggers/new-unread-story",
            triggerFields={"feed_or_folder": "Harbor Dispatch - Night Desk"},
        )
        self.assertEqual(entries, [])

    def test_the_briefing_takes_a_team_folder_as_a_source(self):
        def briefing_titles(story_sources):
            now = datetime.datetime.now()
            stories = select_briefing_stories(
                self.owner.pk, now - datetime.timedelta(days=2), now, story_sources=story_sources
            )
            hashes = [story["story_hash"] for story in stories]
            return {story.story_title for story in MStory.objects(story_hash__in=hashes)}

        self.assertEqual(briefing_titles("folder:City Hall"), {"Ferry schedule"})
        self.assertEqual(briefing_titles("folder:Harbor Dispatch"), {"Ferry schedule", "Harbor dredging"})

        response = self.client_for(self.owner).get("/briefing/preferences")
        self.assertEqual(json.decode(response.content)["folders"], ["Desk", "Harbor Dispatch", CITY_HALL])

    def test_ifttt_lists_team_folders_and_their_stories(self):
        feed_list = self.ifttt(self.owner, "triggers/new-unread-story/fields/feed_or_folder/options")
        labels = [option["label"] for option in feed_list]
        self.assertEqual(labels[labels.index(" - Folder: %s" % CITY_HALL) + 1], "city")

        folder_list = self.ifttt(self.owner, "actions/add-site/fields/folder/options")
        self.assertIn(CITY_HALL, [option["value"] for option in folder_list])

        entries = self.ifttt(
            self.owner, "triggers/new-unread-story", triggerFields={"feed_or_folder": CITY_HALL}
        )
        self.assertEqual([entry["StoryTitle"] for entry in entries], ["Ferry schedule"])

    def test_marking_a_team_folders_last_days_unread_reaches_its_sites(self):
        now = datetime.datetime.now()
        UserSubscription.objects.filter(user=self.owner).update(mark_read_date=now, needs_unread_recalc=False)

        marked = self.reader_post(self.owner, "mark_stories_as_unread", folder=CITY_HALL, days=2)

        self.assertEqual(marked["code"], 1)
        city = self.sub(self.owner, self.city)
        self.assertTrue(city.needs_unread_recalc)
        self.assertLess(city.mark_read_date, now - datetime.timedelta(days=1))
        harbor = self.sub(self.owner, self.harbor)
        self.assertEqual((harbor.needs_unread_recalc, harbor.mark_read_date), (False, now))


class Test_TeamFolderAudienceOnFolderPaths(TeamFolderCallersMixin, TestCase):
    def test_a_member_gets_a_chosen_folders_sites_only_inside_its_audience(self):
        brief = self.site("brief")
        self.team_folder("Legal", audience=[self.rosa], feeds=[brief])
        legal = "Harbor Dispatch - Legal"

        for user, sees in ((self.rosa, True), (self.tomas, False)):
            with self.subTest(user=user.username):
                with patch.object(MarkStoriesAsUnread, "delay") as mark_unread:
                    marked = self.reader_post(user, "mark_stories_as_unread", folder=legal, days=2)
                self.assertEqual(
                    (marked["code"], [call.args[1] for call in mark_unread.call_args_list]),
                    (1, [[brief.pk]]) if sees else (-1, []),
                )
                folder_list = self.ifttt(user, "actions/add-site/fields/folder/options")
                self.assertEqual(legal in [option["value"] for option in folder_list], sees)
                preferences = json.decode(self.client_for(user).get("/briefing/preferences").content)
                self.assertEqual(legal in preferences["folders"], sees)


class Test_TeamFolderCallersCost(TeamFolderCallersMixin, TestCase):
    """The story loaders, recounts and auto mark read run for every account on every request and every feed fetch,
    and almost no account is on a team. Each count is the whole call's SQL queries for an account that files the
    site in a folder of its own, trains that folder and sets its auto mark read, loading the subscription fresh
    for the recount and the auto mark read, as a feed fetch does. The Archive account also keeps training and an
    auto mark read setting on a folder it no longer has, a path that could name a team folder, so every lookup has
    to tell whether it has Pro.

    Measured with this setup on the commit before these paths merged in team folders:
    Archive: river 14, single feed 24, recount 11, auto mark read 3.
    Pro on no team: river 15, single feed 25, recount 11, auto mark read 3.
    Auto mark read now reads the folders by user id, whose row brings the profile along, so it no longer loads the
    account first, and the single feed load gains that too. A Pro account's river and single feed load look up its
    team once for their folder scoped training, as its feed list does; auto mark read, which runs for every
    subscription, never does. The recount reads the folder settings and the folders once for all its steps
    (apps/reader/folders.py RecountFolders), where it read them once for the cutoff and again for the unread story
    hashes. A Pro account's recount with folder or global training looks its seat up once, since a team owner's
    team sites are scored by the team's training alone (apps/reader/models.py UserSubscription.held_for_team); a
    recount without such training, and any recount for an account without Pro, never does."""

    COSTS = {
        "archive": {"river": 14, "single_feed": 23, "recount": 9, "auto_mark_read": 2},
        "pro": {"river": 16, "single_feed": 25, "recount": 10, "auto_mark_read": 2},
    }

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for plan in ("archive", "pro"):
            user = self.reader(plan, plan, premium_expire=self.now + self.days(30))
            site = self.site("desk-%s" % plan)
            self.own_folders(user, [{"Desk": [site.pk]}])
            UserSubscription.objects.filter(user=user).update(unread_count_neutral=1)
            self.train_folder(user, "Desk", "budget")
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Desk", 5)
            if plan == "archive":
                self.train_folder(user, "Old Desk", "zoning")
                MFolderAutoMarkRead.save_folder_setting(user.pk, "Old Desk", 3)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
            self.story(site, "Budget hearing")
            self.accounts[plan] = (user, site)

    def count(self, call):
        with CaptureQueriesContext(connection) as queries:
            call()
        return len(queries.captured_queries)

    def costs(self, user, site):
        client = self.client_for(User.objects.get(pk=user.pk))
        UserSubscription.objects.filter(user=user, feed=site).update(needs_unread_recalc=True)
        return {
            "river": self.count(lambda: client.get("/reader/river_stories", {"feeds": [site.pk]})),
            "single_feed": self.count(lambda: client.get("/reader/feed/%s" % site.pk)),
            "recount": self.count(
                lambda: self.sub(user, site).calculate_feed_scores(silent=True, force=True)
            ),
            "auto_mark_read": self.count(lambda: self.sub(user, site).get_effective_auto_mark_read_days()),
        }

    def test_an_account_without_pro_pays_nothing_and_pro_on_no_team_one_lookup_per_story_load(self):
        for plan, (user, site) in self.accounts.items():
            with self.subTest(plan=plan):
                self.assertEqual(self.costs(user, site), self.COSTS[plan])
