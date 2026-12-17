"""Training, mute, names, auto mark read and icons of team sites act for the whole team (apps/team/accounts.py,
apps/team/site_settings.py): any teammate who sees a team site changes them on the team owner's account, every
teammate who sees the site is told, and nothing reaches a site in a folder the teammate can't see. An account on no
team changes them exactly as it did."""

import datetime
import json as stdlib_json
import os
import threading
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, TransactionTestCase

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.profile.models import Profile
from apps.reader.models import (
    MCustomFeedIcon,
    MFolderAutoMarkRead,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.rss_feeds import models as rss_feed_models
from apps.rss_feeds import views as rss_feed_views
from apps.rss_feeds.models import Feed, MFetchHistory, merge_feeds
from apps.social.models import MSharedStory, MSocialProfile, MSocialSubscription
from apps.team.accounts import TeamAccounts
from apps.team.folder_edits import FAILURE_MESSAGES
from apps.team.folder_requests import MANAGED_BY_TEAM
from apps.team.models import (
    Team,
    TeamActivity,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamSiteMute,
)
from apps.team.sites import remove_team_site
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_folder_callers import CITY_HALL, FIRST_USER_ID
from apps.team.test_marking import MarkingMixin
from apps.team.test_reading import ReadingMixin
from utils import json_functions as json

# apps/team/test_team_settings.py: what each way of training, muting, renaming and setting up a site ran, command by
# command, for an account on no team on the commit before these went through the owner's account
# (Test_TeamSettingsCostOnNoTeam). Written by running that test with RECORD_TEAM_SETTINGS_COMMANDS=1 on that commit.
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_team_settings_commands.json")

# apps/team/test_team_settings.py: the Mongo documents these tests write beside the ones
# TeamFolderCallersMixin.delete_written_state removes.
WRITTEN_DOCUMENTS = (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierText,
    MClassifierUrl,
    MCustomFeedIcon,
)

# apps/team/test_team_settings.py: rosa keeps a top level folder of her own named like the team, so her feed list
# titles the team's top level folder this way (apps/team/folders.py stored_root_title).
ROSA_ROOT = "Harbor Dispatch (Team)"
ROSA_CITY_HALL = ROSA_ROOT + " - City Hall"
EVERYONE = {"owner", "marta", "rosa", "tomas"}


class WrittenDocumentsMixin:
    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_written_documents)

    def delete_written_documents(self):
        user_ids = list(User.objects.filter(pk__gte=FIRST_USER_ID).values_list("pk", flat=True))
        for document in WRITTEN_DOCUMENTS:
            document.objects(user_id__in=user_ids).delete()


class TeamSettingsMixin(WrittenDocumentsMixin, MarkingMixin):
    """apps/team/test_team_settings.py: Harbor Dispatch as MarkingMixin has it: City Hall (city) and harbor seen by
    everyone, Competitors (rival) seen only by marta, a manager, and the owner, and the owner's own Desk (weather). rosa
    and tomas are members. Every message to an open client is kept."""

    def classifier_post(self, user, path, **data):
        response = self.client_for(user).post("/classifier/%s" % path, data)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def train(self, user, feed, **data):
        trained = self.classifier_post(user, "save", feed_id=feed.pk, **data)
        self.assertEqual(trained["code"], 0)
        return trained

    def save_all(self, user, classifiers):
        response = self.client_for(user).post(
            "/classifier/save_all",
            stdlib_json.dumps({"classifiers": classifiers}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        saved = json.decode(response.content)
        self.assertEqual(saved["code"], 0)
        return saved

    def titles_of(self, user_id):
        return sorted(
            (rule.feed_id, rule.title, rule.score, rule.scope or "feed", rule.folder_name or "")
            for rule in MClassifierTitle.objects(user_id=user_id)
        )

    def site_rules_of(self, user):
        """(site, score) of each rule on a site this account keeps."""
        return sorted((rule.feed_id, rule.score) for rule in MClassifierFeed.objects(user_id=user.pk))

    def merge_into_new_feed(self, feed):
        """Fold feed into a new feed the way a fetch that finds it moved does, and return the new feed."""
        # apps/team/test_team_settings.py: the analytics database a merge clears fetch history from isn't a test one.
        self.patch(MFetchHistory, "delete_for_feed", return_value=0)
        survivor = self.site("%s-moved" % feed.feed_title)
        merge_feeds(survivor.pk, feed.pk, force=True)
        return Feed.objects.get(pk=survivor.pk)

    def team_site_ids(self):
        return sorted(TeamFeed.objects.filter(team=self.team).values_list("feed_id", flat=True))

    def give_rosa_a_folder_named_like_the_team(self):
        own = self.site("own")
        self.own_folders(self.rosa, [{"Harbor Dispatch": [own.pk]}])
        flat_folders = self.feed_list(self.rosa, flat=True)["flat_folders"]
        self.assertIn(ROSA_CITY_HALL, flat_folders)
        return own

    def folder_days(self, user, folder_title):
        """The auto mark read days a folder setting on this account keeps, or None when it keeps none."""
        setting = MFolderAutoMarkRead.get_folder_setting(user.pk, folder_title)
        return setting and setting.auto_mark_read_days

    def activity(self, action):
        return [
            (entry.actor.username, entry.details)
            for entry in TeamActivity.objects.filter(team=self.team, action=action).order_by("pk")
        ]

    def feed_entry(self, user, feed, flat=False):
        if flat:
            response = self.client_for(user).get(
                "/reader/feeds", {"flat": "true", "include_inactive": "true"}
            )
            data = json.decode(response.content)
            return data["feeds"].get(str(feed.pk)) or data["inactive_feeds"].get(str(feed.pk))
        return self.feed_list(user)["feeds"][str(feed.pk)]


class Test_TeamSettingsCostOnNoTeam(WrittenDocumentsMixin, ReadingMixin, TestCase):
    """Training, renaming, muting and setting up a site are what every account does, and almost none is on a team. An
    account without Premium Pro runs exactly the SQL queries and Redis commands it ran on the commit before these went
    through the owner's account, and a Pro account on no team the same with at most its one seat lookup on top. Each
    request follows the one before it on the same two sites. The account's sites come from queries with no order, so
    the queries and commands of each request are compared in any order."""

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for plan in ("archive", "pro"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            UserSubscription.objects.filter(user=user).update(
                unread_count_neutral=2, needs_unread_recalc=False
            )
            self.train_folder(user, "Desk", "storm", score=-1)
            MFolderAutoMarkRead.save_folder_setting(user.pk, "Desk", 20)
            Profile.objects.filter(user=user).update(last_seen_on=datetime.datetime.now())
            self.story(near, "Ferry delays", days_ago=1)
            self.story(far, "Storm watch", days_ago=1.5)
            self.accounts[plan] = (user, near, far)

    def requests(self, near, far):
        return (
            ("train site", "post", "/classifier/save", {"feed_id": near.pk, "like_title": "ferry"}),
            (
                "train folder",
                "post",
                "/classifier/save",
                {"feed_id": far.pk, "scope": "folder", "folder_name": "Desk", "dislike_author": "Ann"},
            ),
            (
                "train everywhere",
                "post",
                "/classifier/save",
                {"feed_id": near.pk, "scope": "global", "like_tag": "harbor"},
            ),
            (
                "save prompt",
                "post",
                "/classifier/save_prompt",
                {"feed_id": near.pk, "prompt": "ferry schedules", "classifier_type": "focus"},
            ),
            ("rename", "post", "/reader/rename_feed", {"feed_id": near.pk, "feed_title": "Near desk"}),
            (
                "mute",
                "post",
                "/reader/set_feed_mute",
                {"feed_id": far.pk, "mute": "true", "mute_duration_days": 3},
            ),
            ("unmute", "post", "/reader/set_feed_mute", {"feed_id": far.pk, "mute": "false"}),
            (
                "site auto mark read",
                "post",
                "/reader/save_feed_auto_mark_read",
                {"feed_id": near.pk, "auto_mark_read_days": 5},
            ),
            (
                "folder auto mark read",
                "post",
                "/reader/save_folder_auto_mark_read",
                {"folder_title": "Desk", "auto_mark_read_days": 7},
            ),
            ("auto mark read settings", "get", "/reader/get_auto_mark_read_settings", {}),
            (
                "site icon",
                "post",
                "/reader/save_feed_icon",
                {"feed_id": near.pk, "icon_type": "emoji", "icon_data": "x"},
            ),
            ("trainer", "get", "/reader/feeds_trainer", {"feed_id": near.pk}),
            ("site training", "get", "/classifier/%s" % near.pk, {}),
            ("all training", "get", "/reader/all_classifiers", {}),
        )

    def recordings(self, plan):
        user, near, far = self.accounts[plan]
        recorded = {}
        for name, method, path, data in self.requests(near, far):
            sql, commands = self.record(user, path, data, method=method)
            response = stdlib_json.loads(self.recorded_response.content)
            keys = sorted(response) if isinstance(response, dict) else [sorted(item) for item in response]
            recorded[name] = (sql, commands, keys)
        return recorded

    def test_an_account_on_no_team_trains_mutes_renames_and_sets_up_sites_with_the_commands_it_ran_before(
        self,
    ):
        recorded = {plan: self.recordings(plan) for plan in self.accounts}
        if os.environ.get("RECORD_TEAM_SETTINGS_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in ("archive", "pro"):
            for name, (sql, commands, keys) in recorded[plan].items():
                with self.subTest(account=plan, request=name):
                    before_sql, before_commands, before_keys = before[plan][name]
                    if plan == "pro":
                        self.assertLessEqual(len([query for query in sql if SEAT_QUERY in query]), 1)
                        sql = [query for query in sql if SEAT_QUERY not in query]
                        before_sql = [query for query in before_sql if SEAT_QUERY not in query]
                    self.assertEqual(sorted(sql), sorted(before_sql))
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(keys, before_keys)


class Test_TeamTraining(TeamSettingsMixin, TestCase):
    def test_a_member_trains_a_team_site_for_the_team_and_everyone_who_sees_it_is_told(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        MClassifierTitle.objects.create(
            user_id=self.rosa.pk, feed_id=own.pk, social_user_id=0, title="column", score=1
        )
        self.story(self.harbor, "Ferry delays")
        UserSubscription.objects.update(needs_unread_recalc=False, is_trained=False)

        self.train(self.rosa, self.harbor, like_title="ferry")

        self.assertEqual(self.titles_of(self.owner.pk), [(self.harbor.pk, "ferry", 1, "feed", "")])
        self.assertEqual(self.titles_of(self.rosa.pk), [(own.pk, "column", 1, "feed", "")])
        harbor = self.sub(self.owner, self.harbor)
        self.assertEqual((harbor.needs_unread_recalc, harbor.is_trained), (True, True))
        self.assertFalse(self.sub(self.rosa, own).needs_unread_recalc)
        self.assertEqual(self.told("feed:%s" % self.harbor.pk), EVERYONE)
        for user in (self.owner, self.tomas, self.rosa):
            with self.subTest(user=user.username):
                stories = self.reader_get(user, "feed/%s" % self.harbor.pk, read_filter="all")["stories"]
                self.assertEqual(self.title_scores(stories), {"Ferry delays": 1})
        self.assertEqual(self.recount(self.owner, self.harbor).unread_count_positive, 1)

        self.messages.clear()
        self.train(self.marta, self.rival, like_title="scoop")
        self.assertEqual(self.told("feed:%s" % self.rival.pk), {"owner", "marta"})

    def test_a_members_folder_training_on_a_team_folder_is_the_teams_under_each_ones_own_title(self):
        self.give_rosa_a_folder_named_like_the_team()
        self.story(self.city, "Council vote")
        Profile.objects.filter(user=self.owner).update(has_scoped_classifiers=False)
        UserSubscription.objects.update(needs_unread_recalc=False)

        self.train(self.rosa, self.city, scope="folder", folder_name=ROSA_CITY_HALL, like_title="council")

        self.assertEqual(self.titles_of(self.owner.pk), [(0, "council", 1, "folder", CITY_HALL)])
        self.assertEqual(self.titles_of(self.rosa.pk), [])
        self.assertTrue(self.sub(self.owner, self.city).needs_unread_recalc)
        self.assertFalse(self.sub(self.owner, self.harbor).needs_unread_recalc)
        self.assertEqual(self.recount(self.owner, self.city).unread_count_positive, 1)
        for user, folder_name in (
            (self.rosa, ROSA_CITY_HALL),
            (self.tomas, CITY_HALL),
            (self.owner, CITY_HALL),
        ):
            with self.subTest(user=user.username):
                site = self.reader_get(user, "feed/%s" % self.city.pk, read_filter="all")
                self.assertEqual(self.title_scores(site["stories"]), {"Council vote": 1})
                self.assertEqual(site["classifiers"]["titles_scope"]["council"]["folder_name"], folder_name)
                river = self.river(user, self.city, self.harbor, read_filter="all")
                self.assertEqual(
                    river["classifiers"][str(self.city.pk)]["titles_scope"]["council"]["folder_name"],
                    folder_name,
                )
                listed = self.reader_get(user, "all_classifiers")["scoped_classifiers"]["titles"]
                self.assertEqual(
                    [(entry["title"], entry["folder_name"], entry.get("team")) for entry in listed],
                    [("council", folder_name, True)],
                )

        # apps/team/test_team_settings.py: what rosa is sent is what she sends back to take it off again.
        self.train(
            self.rosa, self.city, scope="folder", folder_name=ROSA_CITY_HALL, remove_like_title="council"
        )
        self.assertEqual(self.titles_of(self.owner.pk), [])

    def test_a_members_global_training_stays_their_own_and_scores_no_team_story(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        UserSubscription.objects.filter(user=self.rosa).update(unread_count_neutral=1)
        self.story(own, "Storm watch")
        self.story(self.harbor, "Storm surge")

        self.train(self.rosa, self.harbor, scope="global", dislike_title="storm")

        self.assertEqual(self.titles_of(self.rosa.pk), [(0, "storm", -1, "global", "")])
        self.assertEqual(self.titles_of(self.owner.pk), [])
        for feed, score in ((own, -1), (self.harbor, 0)):
            with self.subTest(site=feed.feed_title):
                stories = self.reader_get(
                    self.rosa, "feed/%s" % feed.pk, read_filter="all", include_hidden="true"
                )["stories"]
                self.assertEqual(list(self.title_scores(stories).values()), [score])

    def test_a_training_save_landing_beside_a_rename_of_the_teams_site_keeps_the_rename(self):
        subscription = TeamAccounts.subscription

        def renamed_as_loaded(accounts, feed):
            row = subscription(accounts, feed)
            UserSubscription.objects.filter(pk=row.pk).update(user_title="Harbor Desk")
            return row

        UserSubscription.objects.update(needs_unread_recalc=False, is_trained=False)
        with patch.object(TeamAccounts, "subscription", renamed_as_loaded):
            self.train(self.rosa, self.harbor, like_title="ferry")

        harbor = self.sub(self.owner, self.harbor)
        self.assertEqual((harbor.user_title, harbor.is_trained), ("Harbor Desk", True))

    def test_a_member_saves_and_takes_off_an_ai_prompt_on_a_team_site_for_the_team(self):
        private = MClassifierPrompt.objects.create(
            user_id=self.owner.pk, feed_id=0, prompt="owner's own", classifier_type="focus"
        )
        UserSubscription.objects.update(needs_unread_recalc=False)

        saved = self.classifier_post(
            self.rosa,
            "save_prompt",
            feed_id=self.harbor.pk,
            prompt="ferry schedules",
            classifier_type="focus",
        )

        prompt = MClassifierPrompt.objects.get(feed_id=self.harbor.pk)
        self.assertEqual((prompt.user_id, prompt.prompt), (self.owner.pk, "ferry schedules"))
        self.assertEqual([entry["prompt"] for entry in saved["prompt_classifiers"]], ["ferry schedules"])
        self.assertTrue(self.sub(self.owner, self.harbor).needs_unread_recalc)
        self.assertEqual(self.told("feed:%s" % self.harbor.pk), EVERYONE)

        refused = self.classifier_post(
            self.rosa, "save_prompt", feed_id=self.harbor.pk, action="delete", prompt_id=str(private.pk)
        )
        self.assertEqual(refused["code"], -1)
        self.assertTrue(MClassifierPrompt.objects(pk=private.pk).count())
        taken_off = self.classifier_post(
            self.tomas, "save_prompt", feed_id=self.harbor.pk, action="delete", prompt_id=str(prompt.pk)
        )
        self.assertEqual((taken_off["code"], taken_off.get("prompt_classifiers")), (0, []))
        self.assertFalse(MClassifierPrompt.objects(pk=prompt.pk).count())

    def test_the_trainer_lists_the_teams_training_as_the_teams_and_nothing_else_of_the_owners(self):
        own = self.site("own")
        self.own_folders(self.rosa, [{"Mine": [own.pk]}])

        def title(user, feed, value, **scope):
            MClassifierTitle.objects.create(
                user_id=user.pk,
                feed_id=feed.pk if feed else 0,
                social_user_id=0,
                title=value,
                score=1,
                **scope
            )

        title(self.owner, self.harbor, "team ferry")
        title(self.owner, self.weather, "owner weather")
        title(self.owner, self.rival, "rival scoop")
        title(self.owner, None, "owner everywhere", scope="global")
        title(self.owner, None, "owner desk", scope="folder", folder_name="Desk")
        title(self.owner, None, "hidden folder", scope="folder", folder_name="Harbor Dispatch - Competitors")
        title(self.owner, None, "team council", scope="folder", folder_name=CITY_HALL)
        title(self.rosa, own, "rosa column")
        title(self.rosa, self.harbor, "rosa resting")
        title(self.rosa, None, "rosa everywhere", scope="global")
        title(self.rosa, None, "rosa resting folder", scope="folder", folder_name=CITY_HALL)
        Profile.objects.filter(user__in=[self.owner, self.rosa]).update(has_scoped_classifiers=True)

        listing = self.reader_get(self.rosa, "all_classifiers")
        sites = {
            feed["feed_id"]: ([entry["title"] for entry in feed["classifiers"]["titles"]], feed.get("team"))
            for folder in listing["folders"]
            for feed in folder["feeds"]
        }
        self.assertEqual(sites, {own.pk: (["rosa column"], None), self.harbor.pk: (["team ferry"], True)})
        self.assertEqual(
            sorted((entry["title"], entry.get("team")) for entry in listing["scoped_classifiers"]["titles"]),
            [("rosa everywhere", None), ("team council", True)],
        )

        trainer = self.reader_get(self.rosa, "feeds_trainer", feed_id=self.harbor.pk)
        self.assertEqual(
            [(site.get("team"), sorted(site["classifiers"]["titles"])) for site in trainer],
            [(True, ["team ferry"])],
        )
        site_training = self.client_for(self.rosa).get("/classifier/%s" % self.harbor.pk)
        site_training = json.decode(site_training.content)
        self.assertEqual(
            (site_training.get("team"), list(site_training["payload"]["titles"])), (True, ["team ferry"])
        )

        owner_listing = self.reader_get(self.owner, "all_classifiers")
        self.assertEqual(
            {
                feed["feed_id"]: feed.get("team")
                for folder in owner_listing["folders"]
                for feed in folder["feeds"]
            },
            {self.harbor.pk: True, self.weather.pk: None, self.rival.pk: True},
        )
        self.assertEqual(
            sorted(
                (entry["title"], entry.get("team")) for entry in owner_listing["scoped_classifiers"]["titles"]
            ),
            [
                ("hidden folder", True),
                ("owner desk", None),
                ("owner everywhere", None),
                ("team council", True),
            ],
        )

    def test_a_site_rule_a_member_sends_with_a_team_site_for_another_site_is_kept_as_their_own(self):
        MClassifierFeed.objects.create(
            user_id=self.owner.pk, feed_id=self.rival.pk, social_user_id=0, score=-1
        )

        self.train(self.rosa, self.harbor, like_feed=[self.harbor.pk, self.rival.pk])

        self.assertEqual(self.site_rules_of(self.owner), [(self.harbor.pk, 1), (self.rival.pk, -1)])
        self.assertEqual(self.site_rules_of(self.rosa), [(self.rival.pk, 1)])

        self.train(self.rosa, self.harbor, remove_like_feed=self.rival.pk)

        self.assertEqual(self.site_rules_of(self.owner), [(self.harbor.pk, 1), (self.rival.pk, -1)])
        self.assertEqual(self.site_rules_of(self.rosa), [])

    def test_a_bulk_training_save_keeps_a_site_rule_for_another_site_on_the_members_own_account(self):
        MClassifierFeed.objects.create(
            user_id=self.owner.pk, feed_id=self.rival.pk, social_user_id=0, score=-1
        )

        self.save_all(self.rosa, {str(self.harbor.pk): {"like_feed": [self.harbor.pk, self.rival.pk]}})

        self.assertEqual(self.site_rules_of(self.owner), [(self.harbor.pk, 1), (self.rival.pk, -1)])
        self.assertEqual(self.site_rules_of(self.rosa), [(self.rival.pk, 1)])

        self.save_all(self.rosa, {str(self.harbor.pk): {"remove_like_feed": [self.rival.pk]}})

        self.assertEqual(self.site_rules_of(self.owner), [(self.harbor.pk, 1), (self.rival.pk, -1)])
        self.assertEqual(self.site_rules_of(self.rosa), [])

    def test_everyone_told_of_a_training_save_hears_only_of_the_sites_they_see(self):
        own = self.site("own")
        self.follow(self.marta, own)
        self.messages.clear()

        self.save_all(
            self.marta,
            {
                str(own.pk): {"like_title": ["column"]},
                str(self.harbor.pk): {"like_title": ["ferry"]},
                str(self.rival.pk): {"like_title": ["scoop"]},
            },
        )

        self.assertEqual(
            sorted(self.messages),
            [
                ("marta", "feed:%s,%s,%s" % (own.pk, self.harbor.pk, self.rival.pk)),
                ("owner", "feed:%s,%s" % (self.harbor.pk, self.rival.pk)),
                ("rosa", "feed:%s" % self.harbor.pk),
                ("tomas", "feed:%s" % self.harbor.pk),
            ],
        )

        # apps/team/test_team_settings.py: training a team folder from a story of a site of her own.
        mine = self.site("mine")
        self.follow(self.rosa, mine)
        self.messages.clear()

        self.train(self.rosa, mine, scope="folder", folder_name=CITY_HALL, like_title="council")

        self.assertEqual(
            sorted(self.messages),
            [
                ("marta", "feed:%s" % self.city.pk),
                ("owner", "feed:%s" % self.city.pk),
                ("rosa", "feed:%s" % mine.pk),
                ("tomas", "feed:%s" % self.city.pk),
            ],
        )

    def test_a_site_rule_naming_a_team_site_the_member_sees_is_the_teams_and_scores_for_everyone(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        self.story(self.harbor, "Ferry delays")
        UserSubscription.objects.update(needs_unread_recalc=False, is_trained=False)
        self.messages.clear()

        self.train(self.rosa, own, like_feed=self.harbor.pk)

        self.assertEqual(self.site_rules_of(self.owner), [(self.harbor.pk, 1)])
        self.assertEqual(self.site_rules_of(self.rosa), [])
        harbor = self.sub(self.owner, self.harbor)
        self.assertEqual((harbor.needs_unread_recalc, harbor.is_trained), (True, True))
        self.assertEqual(
            sorted(self.messages),
            [
                ("marta", "feed:%s" % self.harbor.pk),
                ("owner", "feed:%s" % self.harbor.pk),
                ("rosa", "feed:%s,%s" % (own.pk, self.harbor.pk)),
                ("tomas", "feed:%s" % self.harbor.pk),
            ],
        )
        for user in (self.tomas, self.rosa):
            with self.subTest(user=user.username):
                stories = self.reader_get(user, "feed/%s" % self.harbor.pk, read_filter="all")["stories"]
                self.assertEqual(self.scores(stories), {"Ferry delays": 1})

        self.save_all(self.rosa, {str(own.pk): {"remove_like_feed": [self.harbor.pk]}})

        self.assertEqual(self.site_rules_of(self.owner), [])

    def test_a_site_rule_for_a_members_own_other_site_marks_that_subscription_and_tells_them(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        bulk = {str(self.harbor.pk): {"dislike_feed": [own.pk]}}

        for name, save in (
            ("save", lambda: self.train(self.rosa, self.harbor, like_feed=own.pk)),
            ("save_all", lambda: self.save_all(self.rosa, bulk)),
        ):
            with self.subTest(endpoint=name):
                UserSubscription.objects.filter(user=self.rosa, feed=own).update(
                    needs_unread_recalc=False, is_trained=False
                )
                self.messages.clear()

                save()

                own_sub = self.sub(self.rosa, own)
                self.assertEqual((own_sub.needs_unread_recalc, own_sub.is_trained), (True, True))
                self.assertEqual(
                    sorted(self.messages),
                    [
                        ("marta", "feed:%s" % self.harbor.pk),
                        ("owner", "feed:%s" % self.harbor.pk),
                        ("rosa", "feed:%s,%s" % (self.harbor.pk, own.pk)),
                        ("tomas", "feed:%s" % self.harbor.pk),
                    ],
                )

    def test_a_site_rule_a_member_trains_from_a_blurblog_is_their_own_and_scores_only_that_blurblog(self):
        notice = self.story(self.harbor, "Harbor notice")
        blogger = self.reader("blogger")
        blurblog = "social:%s" % blogger.pk
        # apps/team/test_team_settings.py: rosa follows the blurblog of blogger, who is on no team and shared a story
        # of harbor, and the team keeps a rule of its own on harbor.
        MSocialSubscription.objects(user_id=self.rosa.pk).delete()
        MSocialSubscription.objects.create(user_id=self.rosa.pk, subscription_user_id=blogger.pk)
        MSharedStory.objects.insert(
            MSharedStory(
                user_id=blogger.pk,
                story_feed_id=self.harbor.pk,
                story_guid=notice.story_guid,
                story_hash=notice.story_hash,
                story_title=notice.story_title,
                story_date=notice.story_date,
                shared_date=datetime.datetime.now(),
            )
        )
        self.addCleanup(lambda: MSocialSubscription.objects(user_id__in=[self.rosa.pk, blogger.pk]).delete())
        self.addCleanup(lambda: MSocialProfile.objects(user_id=blogger.pk).delete())
        self.addCleanup(lambda: MSharedStory.objects(user_id=blogger.pk).delete())
        MClassifierFeed.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, social_user_id=0, score=-1
        )
        teams_rule = [(self.harbor.pk, 0, -1)]

        def site_rules(user):
            """(site, blurblog, score) of each rule on a site this account keeps."""
            return sorted(
                (rule.feed_id, rule.social_user_id, rule.score)
                for rule in MClassifierFeed.objects(user_id=user.pk)
            )

        def blurblog_site_scores():
            response = self.client_for(self.rosa).get("/social/stories/%s/blogger" % blogger.pk)
            self.assertEqual(response.status_code, 200)
            return [story["intelligence"]["feed"] for story in json.decode(response.content)["stories"]]

        def save(**opinion):
            self.assertEqual(self.classifier_post(self.rosa, "save", feed_id=blurblog, **opinion)["code"], 0)

        def save_all(**opinion):
            self.save_all(self.rosa, {blurblog: {key: [value] for key, value in opinion.items()}})

        for name, train in (("save", save), ("save_all", save_all)):
            with self.subTest(endpoint=name):
                self.messages.clear()

                train(like_feed=self.harbor.pk)

                self.assertEqual(site_rules(self.rosa), [(self.harbor.pk, blogger.pk, 1)])
                self.assertEqual(site_rules(self.owner), teams_rule)
                self.assertEqual({channel for channel, _ in self.messages}, {"rosa"})
                self.assertEqual(blurblog_site_scores(), [1])
                self.messages.clear()

                train(remove_like_feed=self.harbor.pk)

                self.assertEqual(site_rules(self.rosa), [])
                self.assertEqual(site_rules(self.owner), teams_rule)
                self.assertEqual({channel for channel, _ in self.messages}, {"rosa"})
                self.assertEqual(blurblog_site_scores(), [0])


class Test_TeamTrainingSetBy(TeamSettingsMixin, TestCase):
    """Who set each rule of the team's training (apps/analyzer/views.py _team_trainer, apps/team/training.py). Ways it
    can fail: a member's save is recorded as the owner's; a change of score keeps the first setter, or a save of a
    rule as it is takes the name; anyone's own rule, or an account on no team, records a name; the AI prompt's
    document, which loads strictly, is written with the field; a trainer answer, the one the apps read among them,
    leaves the name out, or names someone who has left the team, or puts it where an older client reads scores; the
    names cost a query a rule."""

    first_ids = (("auth_user", 962500), ("feeds", 994022500))

    def stored(self, model, **lookup):
        """The rule's document as Mongo keeps it, fields the model has no value for left out."""
        return model._get_collection().find_one(lookup)

    def set_by(self, user):
        return {"user_id": user.pk, "username": user.username}

    def site_training(self, user, feed):
        return json.decode(self.client_for(user).get("/classifier/%s" % feed.pk).content)

    def listed_names(self, user):
        """{(kind, value): who set it} of every rule the person's Manage Training lists, None for nobody."""
        listing = self.reader_get(user, "all_classifiers")
        rules = [
            (kind, entry)
            for folder in listing["folders"]
            for feed in folder["feeds"]
            for kind, entries in feed["classifiers"].items()
            for entry in entries
        ]
        rules.extend(
            (kind, entry)
            for kind, entries in listing.get("scoped_classifiers", {}).items()
            for entry in entries
        )
        value_of = {"titles": "title", "authors": "author", "tags": "tag", "prompts": "prompt"}
        return {
            (kind, entry[value_of[kind]]): entry.get("trained_by")
            for kind, entry in rules
            if kind in value_of
        }

    def test_a_members_save_is_recorded_as_theirs_and_a_change_of_score_as_whoever_changed_it(self):
        self.train(self.rosa, self.harbor, like_title="ferry")
        made = self.stored(MClassifierTitle, user_id=self.owner.pk, title="ferry")["trained_by"]
        self.train(self.tomas, self.harbor, like_title="ferry")
        saved_as_it_is = self.stored(MClassifierTitle, user_id=self.owner.pk, title="ferry")["trained_by"]
        self.train(self.tomas, self.harbor, dislike_title="ferry")
        changed = self.stored(MClassifierTitle, user_id=self.owner.pk, title="ferry")
        self.save_all(self.marta, {str(self.city.pk): {"like_author": ["Ana"]}})
        self.train(self.rosa, self.city, scope="folder", folder_name=CITY_HALL, like_tag="zoning")
        self.train(self.owner, self.harbor, like_title_regex="^Harbor")

        self.assertEqual((made, saved_as_it_is), (self.rosa.pk, self.rosa.pk))
        self.assertEqual((changed["score"], changed["trained_by"]), (-1, self.tomas.pk))
        self.assertEqual(self.stored(MClassifierAuthor, user_id=self.owner.pk)["trained_by"], self.marta.pk)
        self.assertEqual(
            self.stored(MClassifierTag, user_id=self.owner.pk, folder_name=CITY_HALL)["trained_by"],
            self.rosa.pk,
        )
        self.assertEqual(
            self.stored(MClassifierTitle, user_id=self.owner.pk, title="^Harbor")["trained_by"], self.owner.pk
        )

    def test_each_trainer_answer_names_who_set_each_team_rule_while_they_are_on_the_team(self):
        self.train(self.rosa, self.harbor, like_title="ferry")
        self.train(self.tomas, self.harbor, dislike_title="ferry")
        self.train(self.owner, self.harbor, like_title_regex="^Harbor")
        self.save_all(self.marta, {str(self.city.pk): {"like_author": ["Ana"]}})
        self.train(self.rosa, self.city, scope="folder", folder_name=CITY_HALL, like_tag="zoning")
        tomas, owner, marta, rosa = (
            self.set_by(user) for user in (self.tomas, self.owner, self.marta, self.rosa)
        )

        harbor = {"titles": {"ferry": tomas}, "title_regex": {"^Harbor": owner}}
        site = self.site_training(self.rosa, self.harbor)
        self.assertEqual((site["trained_by"], site["payload"]["titles"]), (harbor, {"ferry": -1}))
        trainer = self.reader_get(self.rosa, "feeds_trainer", feed_id=self.harbor.pk)[0]
        self.assertEqual((trainer["trained_by"], trainer["classifiers"]["titles"]), (harbor, {"ferry": -1}))
        city = {"authors": {"Ana": marta}, "tags": {"zoning": rosa}}
        self.assertEqual(self.site_training(self.rosa, self.city)["trained_by"], city)
        self.assertEqual(
            self.listed_names(self.rosa),
            {
                ("titles", "ferry"): tomas,
                ("titles", "^Harbor"): owner,
                ("authors", "Ana"): marta,
                ("tags", "zoning"): rosa,
            },
        )

        self.leave(self.tomas)

        self.assertEqual(
            self.site_training(self.rosa, self.harbor)["trained_by"], {"title_regex": {"^Harbor": owner}}
        )
        self.assertIsNone(self.listed_names(self.rosa)[("titles", "ferry")])

    def test_no_rule_of_anyones_own_records_who_set_it(self):
        own = self.site("own")
        self.own_folders(self.rosa, [{"Mine": [own.pk]}])
        loner = self.reader("loner", "pro", premium_expire=self.now + self.days(30))
        loners = self.site("loners")
        self.own_folders(loner, [loners.pk])

        self.train(self.rosa, own, like_title="column")
        self.train(self.rosa, self.harbor, scope="global", like_title="storm")
        self.train(self.owner, self.weather, like_title="rain")
        self.train(loner, loners, like_title="tides")

        for user, title in (
            (self.rosa, "column"),
            (self.rosa, "storm"),
            (self.owner, "rain"),
            (loner, "tides"),
        ):
            with self.subTest(title=title):
                self.assertNotIn("trained_by", self.stored(MClassifierTitle, user_id=user.pk, title=title))

    def test_a_teams_ai_prompt_records_nobody_while_its_document_loads_strictly(self):
        # test_team_settings.py: a save runs no filter; one that did would fail here.
        self.patch(MClassifierPrompt, "classify_stories", side_effect=AssertionError("a filter was run"))

        self.classifier_post(
            self.rosa,
            "save_prompt",
            feed_id=self.harbor.pk,
            prompt="ferry schedules",
            classifier_type="focus",
        )
        self.train(self.rosa, self.harbor, like_prompt="port news")

        for prompt in ("ferry schedules", "port news"):
            with self.subTest(prompt=prompt):
                self.assertNotIn(
                    "trained_by", self.stored(MClassifierPrompt, user_id=self.owner.pk, prompt=prompt)
                )
        self.assertIsNone(self.listed_names(self.rosa)[("prompts", "port news")])

    def test_the_trainer_answers_name_who_set_each_rule_with_the_queries_they_ran_without_names(self):
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, social_user_id=0, title="ferry", score=1
        )
        MClassifierAuthor.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, social_user_id=0, author="Ana", score=1
        )
        self.train_folder(self.owner, CITY_HALL, "council")
        requests = (
            ("/reader/all_classifiers", {}),
            ("/reader/feeds_trainer", {"feed_id": self.harbor.pk}),
            ("/classifier/%s" % self.harbor.pk, {}),
        )
        # test_team_settings.py: each asked once first, so both recordings find the caches the first one fills.
        for path, data in requests:
            self.record(self.rosa, path, data)
        unnamed = [self.record(self.rosa, path, data) for path, data in requests]

        for model, user in ((MClassifierTitle, self.rosa), (MClassifierAuthor, self.tomas)):
            model.objects(user_id=self.owner.pk).update(set__trained_by=user.pk)
        named = [self.record(self.rosa, path, data) for path, data in requests]

        self.assertEqual(self.listed_names(self.rosa)[("titles", "ferry")], self.set_by(self.rosa))
        for (path, _), (sql, commands), (unnamed_sql, unnamed_commands) in zip(requests, named, unnamed):
            with self.subTest(request=path):
                self.assertEqual(sorted(sql), sorted(unnamed_sql))
                self.assertEqual(sorted(commands), sorted(unnamed_commands))


class Test_TeamTrainingAtOnce(TeamSettingsMixin, TransactionTestCase):
    def test_two_teammates_training_a_team_site_at_once_both_keep_their_rules(self):
        def tomas_trains():
            return self.classifier_post(self.tomas, "save", feed_id=self.harbor.pk, dislike_title="storm")

        def rosa_trains():
            return self.classifier_post(self.rosa, "save", feed_id=self.harbor.pk, like_title="ferry")

        # apps/team/test_team_settings.py: rosa's save holds the classifier lock it takes while tomas saves his.
        self.while_held(
            lambda: User.objects.select_for_update().get(pk=self.owner.pk), tomas_trains, during=rosa_trains
        )

        self.assertEqual(
            self.titles_of(self.owner.pk),
            [(self.harbor.pk, "ferry", 1, "feed", ""), (self.harbor.pk, "storm", -1, "feed", "")],
        )


class Test_TeamSiteMute(TeamSettingsMixin, TestCase):
    def test_a_member_mutes_a_team_site_for_everyone_and_the_feed_list_and_folders_tab_say_who(self):
        muted = self.reader_post(
            self.rosa, "set_feed_mute", feed_id=self.harbor.pk, mute="true", mute_duration_days=3
        )

        self.assertEqual((muted["code"], muted.get("muted")), (1, True))
        harbor = self.sub(self.owner, self.harbor)
        self.assertFalse(harbor.active)
        self.assertIsNotNone(harbor.mute_expires_at)
        self.assertEqual(self.told("reload:feeds"), EVERYONE)
        self.assertEqual(
            self.activity("site_muted"),
            [("rosa", {"feed_id": self.harbor.pk, "feed_title": "harbor", "days": 3})],
        )
        for user in (self.tomas, self.owner):
            with self.subTest(user=user.username):
                for flat in (False, True):
                    entry = self.feed_entry(user, self.harbor, flat=flat)
                    muted_by = entry.get("team_muted_by") or {}
                    self.assertEqual((entry["active"], muted_by.get("username")), (False, "rosa"))
        folders = self.get(self.tomas, "folders", team_id=self.team.pk)["folders"]
        harbor_site = next(
            site for folder in folders for site in folder["sites"] if site["feed_id"] == self.harbor.pk
        )
        self.assertEqual(
            (harbor_site["muted"], (harbor_site["muted_by"] or {}).get("username")), (True, "rosa")
        )

        self.messages.clear()
        unmuted = self.reader_post(self.tomas, "set_feed_mute", feed_id=self.harbor.pk, mute="false")

        self.assertEqual(unmuted["code"], 1)
        self.assertTrue(self.sub(self.owner, self.harbor).active)
        self.assertFalse(TeamSiteMute.objects.filter(team=self.team).exists())
        self.assertEqual(self.told("reload:feeds"), EVERYONE)
        self.assertEqual(
            self.activity("site_unmuted"), [("tomas", {"feed_id": self.harbor.pk, "feed_title": "harbor"})]
        )
        self.assertNotIn("team_muted_by", self.feed_entry(self.rosa, self.harbor))

        self.messages.clear()
        self.reader_post(self.marta, "set_feed_mute", feed_id=self.rival.pk, mute="true")
        self.assertEqual(self.told("reload:feeds"), {"owner", "marta"})

    def test_unmuting_a_team_site_at_the_teams_site_limit_is_refused_with_the_teams_message(self):
        self.reader_post(self.rosa, "set_feed_mute", feed_id=self.harbor.pk, mute="true")
        # apps/team/test_team_settings.py: the 10,000 sites a team shares, made 3 here: city, weather and rival are
        # the owner's active sites.
        self.patch(Profile, "PRO_FEED_LIMIT", new=3)

        refused = self.reader_post(self.tomas, "set_feed_mute", feed_id=self.harbor.pk, mute="false")
        chosen = self.reader_post(self.tomas, "save_feed_chooser", approved_feeds=[self.harbor.pk])

        message = "Harbor Dispatch has reached the 3 sites everyone on the team shares"
        self.assertEqual(refused["code"], -1)
        self.assertIn(message, refused["message"])
        self.assertIn(message, chosen["message"])
        self.assertFalse(self.sub(self.owner, self.harbor).active)
        self.assertEqual(TeamSiteMute.objects.get(team=self.team).muted_by, self.rosa)

    def test_the_feed_chooser_never_mutes_a_team_site_and_brings_a_muted_one_back_for_the_team(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        self.reader_post(self.marta, "set_feed_mute", feed_id=self.harbor.pk, mute="true")
        self.messages.clear()

        self.reader_post(self.rosa, "save_feed_chooser", approved_feeds=[own.pk])
        self.assertEqual(
            (self.sub(self.owner, self.harbor).active, self.sub(self.owner, self.city).active), (False, True)
        )

        self.reader_post(self.rosa, "save_feed_chooser", approved_feeds=[own.pk, self.harbor.pk])

        self.assertTrue(self.sub(self.owner, self.harbor).active)
        self.assertTrue(self.sub(self.owner, self.city).active)
        self.assertFalse(TeamSiteMute.objects.filter(team=self.team).exists())
        self.assertEqual(
            self.activity("site_unmuted"), [("rosa", {"feed_id": self.harbor.pk, "feed_title": "harbor"})]
        )
        self.assertEqual(self.told("reload:feeds"), EVERYONE)

    def test_a_team_mute_that_runs_out_names_nobody_once_the_site_is_back(self):
        self.reader_post(
            self.rosa, "set_feed_mute", feed_id=self.harbor.pk, mute="true", mute_duration_days=1
        )
        UserSubscription.objects.filter(user=self.owner, feed=self.harbor).update(
            mute_expires_at=datetime.datetime.now() - datetime.timedelta(hours=1)
        )

        self.assertTrue(self.feed_entry(self.tomas, self.harbor)["active"])

        self.assertFalse(TeamSiteMute.objects.filter(team=self.team).exists())

    def test_a_merge_of_a_muted_team_sites_feed_keeps_who_muted_it(self):
        self.reader_post(self.rosa, "set_feed_mute", feed_id=self.harbor.pk, mute="true")

        survivor = self.merge_into_new_feed(self.harbor)

        for user in (self.tomas, self.owner):
            with self.subTest(user=user.username):
                entry = self.feed_entry(user, survivor)
                muted_by = entry.get("team_muted_by") or {}
                self.assertEqual((entry["active"], muted_by.get("username")), (False, "rosa"))


class Test_TeamSiteNamesSettingsAndIcons(TeamSettingsMixin, TestCase):
    def test_a_members_name_auto_mark_read_and_icon_for_a_team_site_are_everyones(self):
        own = self.site("own")
        self.follow(self.rosa, own)
        MCustomFeedIcon.save_feed_icon(self.rosa.pk, own.pk, "emoji", icon_data="o")

        renamed = self.reader_post(self.rosa, "rename_feed", feed_id=self.harbor.pk, feed_title="Harbor Desk")
        self.assertEqual(renamed["code"], 1)
        self.assertEqual(self.told("reload:feeds"), EVERYONE)
        self.assertEqual(
            self.activity("site_renamed"),
            [("rosa", {"feed_id": self.harbor.pk, "feed_title": "harbor", "title": "Harbor Desk"})],
        )

        aging = self.reader_post(
            self.rosa, "save_feed_auto_mark_read", feed_id=self.harbor.pk, auto_mark_read_days=5
        )
        self.assertEqual((aging["code"], aging.get("effective_days"), aging.get("source")), (1, 5, "feed"))

        iconed = self.reader_post(
            self.rosa, "save_feed_icon", feed_id=self.harbor.pk, icon_type="emoji", icon_data="h"
        )
        self.assertEqual(
            {feed_id: icon["icon_data"] for feed_id, icon in iconed["feed_icons"].items()},
            {str(own.pk): "o", str(self.harbor.pk): "h"},
        )

        harbor = self.sub(self.owner, self.harbor)
        self.assertEqual((harbor.user_title, harbor.auto_mark_read_days), ("Harbor Desk", 5))
        self.assertEqual(MCustomFeedIcon.get_feed_icon(self.owner.pk, self.harbor.pk).icon_data, "h")
        for user in (self.owner, self.tomas, self.rosa):
            with self.subTest(user=user.username):
                feed_list = self.feed_list(user)
                entry = feed_list["feeds"][str(self.harbor.pk)]
                self.assertEqual((entry["feed_title"], entry["auto_mark_read_days"]), ("Harbor Desk", 5))
                self.assertEqual(feed_list["feed_icons"][str(self.harbor.pk)]["icon_data"], "h")
        self.assertNotIn(str(own.pk), self.feed_list(self.tomas)["feed_icons"])

    def test_a_members_auto_mark_read_on_a_team_folder_is_the_teams_under_each_ones_own_title(self):
        self.give_rosa_a_folder_named_like_the_team()
        # apps/team/test_team_settings.py: what rosa kept on her own account for the team's folder before it was the
        # team's stays where it is and does nothing.
        MFolderAutoMarkRead.save_folder_setting(self.rosa.pk, "City Hall", 9)
        UserSubscription.objects.update(needs_unread_recalc=False)

        saved = self.reader_post(
            self.rosa, "save_folder_auto_mark_read", folder_title="City Hall", auto_mark_read_days=4
        )

        self.assertEqual(
            (self.folder_days(self.owner, CITY_HALL), self.folder_days(self.rosa, "City Hall")), (4, 9)
        )
        self.assertTrue(self.sub(self.owner, self.city).needs_unread_recalc)
        self.assertFalse(self.sub(self.owner, self.harbor).needs_unread_recalc)
        self.assertEqual(
            self.sub(self.owner, self.city).get_effective_auto_mark_read_days(), (4, "folder:" + CITY_HALL)
        )
        self.assertEqual(self.told("reload:feeds"), EVERYONE)
        for user, path, response in (
            (self.rosa, ROSA_CITY_HALL, saved["folder_auto_mark_read"]),
            (self.rosa, ROSA_CITY_HALL, self.feed_list(self.rosa)["folder_auto_mark_read"]),
            (self.tomas, CITY_HALL, self.feed_list(self.tomas)["folder_auto_mark_read"]),
            (
                self.owner,
                CITY_HALL,
                self.reader_get(self.owner, "get_auto_mark_read_settings")["folder_auto_mark_read"],
            ),
        ):
            with self.subTest(user=user.username, path=path):
                self.assertEqual(
                    {title: setting["auto_mark_read_days"] for title, setting in response.items()},
                    {path: 4, "City Hall": 4},
                )
        source = self.reader_post(
            self.rosa, "save_feed_auto_mark_read", feed_id=self.city.pk, auto_mark_read_days=""
        )
        self.assertEqual(source["source"], "folder:" + ROSA_CITY_HALL)


class Test_TeamSiteAccess(TeamSettingsMixin, TestCase):
    def test_a_member_changes_nothing_of_the_teams_for_a_site_in_a_folder_they_cannot_see(self):
        competitors = "Harbor Dispatch - Competitors"
        UserSubscription.objects.update(needs_unread_recalc=False)

        self.train(self.rosa, self.rival, like_title="scoop")
        self.train(self.rosa, self.rival, scope="folder", folder_name=competitors, like_title="rivals")
        self.classifier_post(
            self.rosa, "save_prompt", feed_id=self.rival.pk, prompt="scoops", classifier_type="focus"
        )
        refusals = [
            self.reader_post(self.rosa, "set_feed_mute", feed_id=self.rival.pk, mute="true"),
            self.reader_post(self.rosa, "rename_feed", feed_id=self.rival.pk, feed_title="Mine"),
            self.reader_post(
                self.rosa, "save_feed_auto_mark_read", feed_id=self.rival.pk, auto_mark_read_days=3
            ),
        ]
        self.reader_post(self.rosa, "save_feed_icon", feed_id=self.rival.pk, icon_type="emoji", icon_data="r")
        self.reader_post(
            self.rosa, "save_folder_auto_mark_read", folder_title="Competitors", auto_mark_read_days=3
        )

        self.assertEqual([refusal["code"] for refusal in refusals], [-1, -1, -1])
        rival = self.sub(self.owner, self.rival)
        self.assertEqual(
            (rival.active, rival.user_title, rival.auto_mark_read_days, rival.needs_unread_recalc),
            (True, None, None, False),
        )
        self.assertEqual(self.titles_of(self.owner.pk), [])
        self.assertEqual(MClassifierPrompt.objects(user_id=self.owner.pk).count(), 0)
        self.assertIsNone(MCustomFeedIcon.get_feed_icon(self.owner.pk, self.rival.pk))
        self.assertIsNone(MFolderAutoMarkRead.get_folder_setting(self.owner.pk, competitors))
        self.assertEqual({channel for channel, _ in self.messages}, {"rosa"})
        self.assertEqual(self.reader_get(self.rosa, "feeds_trainer", feed_id=self.rival.pk), [])


class TeamSiteExceptionFixMixin(TeamSettingsMixin):
    """apps/team/test_team_settings.py: exception fixes of team sites, whose fetch returns the feed as it is unless a
    test changes something during it (fetching)."""

    NEW_ADDRESS = "https://harbor.example/new.xml"

    def setUp(self):
        super().setUp()
        # apps/team/test_team_settings.py: the test sites' addresses don't resolve, and a fix fetches the site.
        self.patch(rss_feed_views, "validate_public_url")
        self.patch(rss_feed_models, "validate_public_url")
        self.fetch = self.patch(Feed, "update", autospec=True, side_effect=lambda feed, *args, **kwargs: feed)
        self.patch(Feed, "schedule_feed_fetch_immediately")
        self.patch(Feed, "update_all_statistics")

    def fix_address(self, user, feed=None):
        response = self.client_for(user).post(
            "/rss_feeds/exception_change_feed_address",
            {"feed_id": (feed or self.harbor).pk, "feed_address": self.NEW_ADDRESS},
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def fix_link(self, user):
        response = self.client_for(user).post(
            "/rss_feeds/exception_change_feed_link",
            {"feed_id": self.harbor.pk, "feed_link": "https://harbor.example/news/"},
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def retry(self, user):
        response = self.client_for(user).post(
            "/rss_feeds/exception_retry", {"feed_id": self.harbor.pk, "reset_fetch": "false"}
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def feed_ids(self):
        return set(Feed.objects.values_list("pk", flat=True))

    def feed_at_new_address(self, title, **fields):
        """A feed already at the address the fixes here send, beside harbor's link, so a fix lands on it."""
        return Feed.objects.create(
            feed_address=self.NEW_ADDRESS, feed_link=self.harbor.feed_link, feed_title=title, **fields
        )

    def fetching(self, change):
        """The fix's fetch of the site, during which change() happens."""

        def fetch(feed, *args, **kwargs):
            change()
            return feed

        self.fetch.side_effect = fetch

    def owner_site_ids(self):
        return set(UserSubscription.objects.filter(user=self.owner).values_list("feed_id", flat=True))


class Test_TeamSiteExceptionFixes(TeamSiteExceptionFixMixin, TestCase):
    def test_any_active_teammate_fixes_a_team_site_and_the_teams_folders_and_mute_follow_the_new_feed(self):
        # apps/team/test_team_settings.py: flat-team principle — any active teammate can retry or fix a team site
        # even when legacy members_edit_folders is False, and TeamFeed + TeamSiteMute follow the new feed.
        self.stop_member_folder_edits()
        self.reader_post(self.tomas, "set_feed_mute", feed_id=self.harbor.pk, mute="true")
        retried = self.client_for(self.rosa).post(
            "/rss_feeds/exception_retry", {"feed_id": self.harbor.pk, "reset_fetch": "false"}
        )
        self.assertEqual(json.decode(retried.content)["code"], 1)
        self.messages.clear()

        fixed = self.fix_address(self.rosa)

        new_feed = Feed.objects.get(feed_address="https://harbor.example/new.xml")
        self.assertEqual((fixed["code"], fixed.get("new_feed_id")), (1, new_feed.pk))
        self.assertEqual(
            sorted(TeamFeed.objects.filter(team=self.team).values_list("feed_id", flat=True)),
            sorted([self.city.pk, self.rival.pk, new_feed.pk]),
        )
        self.assertTrue(UserSubscription.objects.filter(user=self.owner, feed=new_feed).exists())
        self.assertFalse(UserSubscription.objects.filter(user=self.owner, feed=self.harbor).exists())
        self.assertEqual(TeamSiteMute.objects.get(team=self.team).feed_id, new_feed.pk)
        self.assertIn(str(new_feed.pk), self.feed_list(self.marta)["feeds"])
        self.assertEqual(self.told("reload:feeds"), EVERYONE)

    def test_a_member_whose_team_lets_members_change_its_folders_fixes_a_team_site_for_everyone(self):
        fixed = self.fix_address(self.rosa)

        self.assertEqual(fixed["code"], 1, fixed)
        new_feed = Feed.objects.get(feed_address=self.NEW_ADDRESS)
        self.assertEqual(fixed.get("new_feed_id"), new_feed.pk)
        self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk, new_feed.pk]))
        self.assertTrue(UserSubscription.objects.filter(user=self.owner, feed=new_feed).exists())
        self.assertEqual(self.told("reload:feeds"), EVERYONE)

    def test_a_members_fix_of_a_team_site_moved_to_another_team_folder_while_fetched_updates_the_team_site(
        self,
    ):
        competitors = TeamFolder.objects.get(team=self.team, title="Competitors")

        def moved_to_competitors():
            TeamFeed.objects.filter(team=self.team, feed=self.harbor).update(team_folder=competitors)
            Team.bump_folders_version(self.team.pk)

        self.fetching(moved_to_competitors)
        self.messages.clear()

        response = self.fix_address(self.rosa)

        # apps/team/test_team_settings.py: flat-team principle — rosa is an active teammate whose FolderReach
        # covers every team folder, so the team site switches to the new feed in Competitors, while rosa's own
        # response omits subscription details because Competitors is outside her feed-list audience.
        new_feed = Feed.objects.get(feed_address=self.NEW_ADDRESS)
        self.assertEqual((response["code"], response.get("message")), (-1, None))
        self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk, new_feed.pk]))
        self.assertTrue(UserSubscription.objects.filter(user=self.owner, feed=new_feed).exists())
        self.assertFalse(UserSubscription.objects.filter(user=self.owner, feed=self.harbor).exists())
        self.assertEqual(self.told("reload:feeds"), {"owner", "marta", "rosa"})

    def test_an_owners_retry_whose_fetch_merges_the_site_keeps_the_teams_site_on_the_feed_it_moved_to(self):
        MClassifierTitle.objects.create(
            user_id=self.owner.pk, feed_id=self.harbor.pk, social_user_id=0, title="ferry", score=1
        )
        merged = []

        def fetch_that_merges(feed, *args, **kwargs):
            merged.append(self.merge_into_new_feed(feed))
            return merged[0]

        self.fetch.side_effect = fetch_that_merges

        retried = self.client_for(self.owner).post(
            "/rss_feeds/exception_retry", {"feed_id": self.harbor.pk, "reset_fetch": "false"}
        )

        survivor = merged[0]
        self.assertEqual(json.decode(retried.content)["code"], 1)
        self.assertEqual(self.owner_site_ids(), {self.city.pk, self.rival.pk, self.weather.pk, survivor.pk})
        self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk, survivor.pk]))
        self.assertEqual(self.titles_of(self.owner.pk), [(survivor.pk, "ferry", 1, "feed", "")])
        self.assertIn(str(survivor.pk), self.feed_list(self.rosa)["feeds"])

    def test_a_fix_onto_a_branch_made_for_someone_elses_subscription_is_refused_for_the_team_site(self):
        # apps/team/test_team_settings.py: another reader's own copy of a site, at the address marta types for harbor.
        theirs = self.feed_at_new_address("their copy", branch_from_feed=self.site("elsewhere"))
        outsider = self.reader("outsider")
        self.follow(outsider, theirs)
        self.messages.clear()

        refused = self.fix_address(self.marta)

        self.assertEqual(
            (refused["code"], refused.get("reason"), refused.get("message")),
            (-1, "private_branch", str(FAILURE_MESSAGES["private_branch"])),
        )
        self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk, self.harbor.pk]))
        self.assertEqual(
            self.owner_site_ids(), {self.city.pk, self.rival.pk, self.weather.pk, self.harbor.pk}
        )
        self.assertEqual(
            list(UserSubscription.objects.filter(feed=theirs).values_list("user_id", flat=True)),
            [outsider.pk],
        )
        self.assertEqual(self.messages, [])

    def test_a_fix_onto_a_site_the_team_holds_in_another_folder_puts_it_in_the_sites_folders_once(self):
        held = self.feed_at_new_address("harbor too", num_subscribers=20)
        self.add_sites(self.city_hall, held, self.harbor)
        self.messages.clear()

        fixed = self.fix_address(self.marta)

        self.assertEqual((fixed["code"], fixed.get("new_feed_id")), (1, held.pk))
        self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk, held.pk, held.pk]))
        self.assertEqual(self.owner_site_ids(), {self.city.pk, self.rival.pk, self.weather.pk, held.pk})
        # apps/team/test_team_settings.py: tomas read harbor in the team's top level folder and in City Hall.
        flat_folders = self.feed_list(self.tomas, flat=True)["flat_folders"]
        self.assertEqual(flat_folders["Harbor Dispatch"], [held.pk])
        self.assertEqual(sorted(flat_folders[CITY_HALL]), sorted([self.city.pk, held.pk]))
        self.assertIn(str(held.pk), self.feed_list(self.tomas)["feeds"])
        self.assertEqual(self.told("reload:feeds"), EVERYONE)

    def test_a_fix_onto_a_site_the_team_holds_tells_everyone_who_sees_either_site_to_reload(self):
        # apps/team/test_team_settings.py: marta fixes rival, in Competitors, which only she sees beside the owner,
        # onto a feed the team holds already in Ferries, which only rosa sees beside the owner.
        held = Feed.objects.create(
            feed_address=self.NEW_ADDRESS,
            feed_link=self.rival.feed_link,
            feed_title="rival too",
            num_subscribers=20,
        )
        self.team_folder("Ferries", audience=[self.rosa], feeds=[held])
        self.messages.clear()

        fixed = self.fix_address(self.marta, self.rival)

        self.assertEqual((fixed["code"], fixed.get("new_feed_id")), (1, held.pk))
        self.assertEqual(self.told("reload:feeds"), {"owner", "marta", "rosa"})

    def test_a_teammate_removed_while_the_site_is_fetched_moves_nothing_and_leaves_no_new_feed(self):
        def removed():
            TeamMember.objects.filter(team=self.team, user=self.marta).update(
                status=TeamMember.STATUS_REMOVED
            )

        self.fetching(removed)

        for fix in (self.fix_address, self.fix_link, self.retry):
            with self.subTest(fix=fix.__name__):
                TeamMember.objects.filter(team=self.team, user=self.marta).update(
                    status=TeamMember.STATUS_ACTIVE
                )
                feeds_before = self.feed_ids()
                self.messages.clear()

                refused = fix(self.marta)

                self.assertEqual((refused["code"], refused.get("message")), (-1, str(MANAGED_BY_TEAM)))
                self.assertEqual(self.feed_ids(), feeds_before)
                self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk, self.harbor.pk]))
                self.assertEqual(
                    self.owner_site_ids(), {self.city.pk, self.rival.pk, self.weather.pk, self.harbor.pk}
                )
                self.assertEqual(self.messages, [])

    def test_a_site_that_leaves_the_team_while_it_is_fetched_stays_where_its_owner_files_it(self):
        self.own_folders(self.owner, [{"Desk": [self.weather.pk, self.harbor.pk]}])
        owner_seat = TeamMember.objects.get(team=self.team, user=self.owner)
        self.fetching(lambda: self.assertIsNone(remove_team_site(owner_seat, None, self.harbor)))

        for fix in (self.fix_address, self.fix_link, self.retry):
            with self.subTest(fix=fix.__name__):
                if not TeamFeed.objects.filter(team=self.team, feed=self.harbor).exists():
                    self.add_sites(self.root, self.harbor)
                feeds_before = self.feed_ids()
                self.messages.clear()

                refused = fix(self.marta)

                self.assertEqual((refused["code"], refused.get("message")), (-1, str(MANAGED_BY_TEAM)))
                self.assertEqual(self.feed_ids(), feeds_before)
                self.assertEqual(self.team_site_ids(), sorted([self.city.pk, self.rival.pk]))
                self.assertEqual(
                    self.owner_site_ids(), {self.city.pk, self.rival.pk, self.weather.pk, self.harbor.pk}
                )
                self.assertEqual(
                    json.decode(UserSubscriptionFolders.objects.get(user=self.owner).folders),
                    [{"Desk": [self.weather.pk, self.harbor.pk]}],
                )


class Test_TeamSiteExceptionFixFeedRemoval(TeamSiteExceptionFixMixin, TransactionTestCase):
    def test_a_follow_of_the_feed_a_refused_fix_made_waits_for_its_removal_and_never_goes_with_it(self):
        outsider = self.reader("outsider")
        # apps/team/test_team_settings.py: marta's fix is refused, as she is removed from the team while it
        # fetches, so the feed it made for the new address is removed again.
        self.fetching(
            lambda: TeamMember.objects.filter(team=self.team, user=self.marta).update(
                status=TeamMember.STATUS_REMOVED
            )
        )
        follows = []
        followers = []

        def follow(feed_id):
            """outsider adds the feed in a request of their own, in one transaction as adding a site does
            (apps/reader/models.py UserSubscription.add_subscription)."""
            try:
                with transaction.atomic():
                    UserSubscription.objects.create(user=outsider, feed_id=feed_id, active=True)
                follows.append("followed")
            except IntegrityError:
                follows.append("failed")
            finally:
                connection.close()

        feeds_before = self.feed_ids()

        def followed_once_its_followers_are_looked_for(execute, sql, params, many, context):
            # apps/team/test_team_settings.py: the follow is sent just after the refused fix has looked for followers
            # of the feed it made, so the look for a team holding it and the delete come while it is under way.
            looked = execute(sql, params, many, context)
            if (
                not followers
                and sql.endswith(
                    'FROM "reader_usersubscription" WHERE "reader_usersubscription"."feed_id" = %s LIMIT 1'
                )
                and params[0] not in feeds_before
            ):
                follower = threading.Thread(target=follow, args=(params[0],))
                follower.start()
                follower.join(timeout=1)
                followers.append((follower, follower.is_alive()))
            return looked

        with connection.execute_wrapper(followed_once_its_followers_are_looked_for):
            refused = self.fix_address(self.marta)

        [(follower, waited)] = followers
        follower.join(timeout=10)
        self.assertEqual((refused["code"], refused.get("message")), (-1, str(MANAGED_BY_TEAM)))
        # apps/team/test_team_settings.py: outsider's follow, made while the feed was being removed, failed, rather
        # than going through and then being deleted with the feed.
        self.assertEqual(
            (follows, UserSubscription.objects.filter(user=outsider).exists()), (["failed"], False)
        )
        self.assertTrue(waited, "the follow went ahead while the feed was being removed")
        self.assertEqual(self.feed_ids(), feeds_before)
