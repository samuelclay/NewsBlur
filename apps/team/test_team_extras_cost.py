"""Saved stories, notification settings and view settings of an account on no team cost exactly what they cost before
the team's work on them (apps/team/saves.py, apps/team/notifications.py, apps/team/view_settings.py): every SQL query,
Redis command and Mongo command of each request, and of sending a site's notifications, is compared with a recording
made on the commit before."""

import datetime
import json as stdlib_json
import os
import re
from unittest.mock import PropertyMock, patch

import redis
from bson import Binary, ObjectId
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo import monitoring

from apps.notifications.models import (
    MUserAndroidTokens,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.reorganize import rollout
from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.rss_feeds.tasks import ScheduleCountTagsForUser
from apps.social.models import MActivity
from apps.statistics.models import MStatistics
from apps.statistics.rtrending import RTrendingStory
from apps.team.test_accounts import SEAT_QUERY
from apps.team.test_folder_callers import FIRST_USER_ID
from apps.team.test_reading import ReadingMixin
from utils import json_functions as json

# apps/team/test_team_extras_cost.py: what each request ran, command by command, for an account on no team on the
# commit before saved stories, notification settings and view settings of team sites became the team's
# (Test_TeamExtrasCostOnNoTeam). Written by running that test with RECORD_TEAM_EXTRAS_COMMANDS=1 on that commit. A
# command later work legitimately adds for every account is added by hand to the steps that make it, such as the
# ZMSCORE RLVa that a new save and an unsave ask for relevance (apps/relevance/signals.py note_saves_and_shares), and
# so is a key every account's answer gains, such as the read_context of a single site's stories (apps/reader/views.py
# load_single_feed) and the organize_prompt_due of both feed lists (apps/reader/views.py load_feeds and
# load_feeds_flat, main's growth prompt into Reorganize with AI). Working that key out reads the answer's own feeds and
# the rollout's start, once a process (apps/reorganize/rollout.py recorded_start), the one Mongo find added by hand to
# the Archive account's first feed list (Test_TeamExtrasCostOnNoTeam.setUp).
RECORDED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_team_extras_commands.json")
# apps/team/test_team_extras_cost.py: what each saved stories feed ran for an account on no team, on the commit before a
# teammate's feeds listed the team's saves (Test_TeamSavedFeedsCostOnNoTeam). Written by running that test with
# RECORD_TEAM_SAVED_FEEDS_COMMANDS=1 on that commit.
RECORDED_FEED_COMMANDS = os.path.join(os.path.dirname(__file__), "test_team_saved_feeds_commands.json")
FEED_ENTRY_TITLE = re.compile(r"<entry>.*?<title>(.*?)</title>", re.S)

# apps/team/test_team_extras_cost.py: the first ids the tests of this part give accounts and sites, a block of their
# own so runs of other parts' tests at the same moment never share an account or a site with them.
EXTRAS_FIRST_IDS = (("auth_user", 930000), ("feeds", 993000000))

# apps/team/test_team_extras_cost.py: the Mongo commands that read or write documents. Index builds, which
# mongoengine sends the first time a process uses a collection, and the driver's own housekeeping are left out.
MONGO_DATA_COMMANDS = ("find", "getMore", "insert", "update", "delete", "aggregate", "count", "distinct")
MONGO_VOLATILE_FIELDS = ("lsid", "$clusterTime", "$db", "$readPreference", "txnNumber", "cursor", "getMore")
WRITTEN_MONGO_DOCUMENTS = (
    MStarredStoryCounts,
    MActivity,
    MUserFeedNotification,
    MUserNotificationTokens,
    MUserAndroidTokens,
)
STORY_HASH_PART = re.compile(r"^[0-9a-f]{6}$")
# apps/team/test_team_extras_cost.py: a query that names an account's sites in an IN list takes them in the order an
# earlier query without an order returned them, which is the database's to choose from one run to the next.
IN_LIST = re.compile(r"IN \(([^()]*)\)")


def in_any_order(sql):
    """The queries of `sql` sorted, each with the items of its IN lists sorted, so two runs of the same queries
    compare equal whichever order the database listed an account's sites in."""
    return sorted(
        IN_LIST.sub(lambda found: "IN (%s)" % ", ".join(sorted(found.group(1).split(", "))), query)
        for query in sql
    )


class ExtrasIdsMixin:
    """apps/team/test_team_extras_cost.py: for a test mixin built on ReadingMixin, this part's block of ids, its own
    Mongo documents removed after each test, and the shared trending statistics and Celery broker kept out of reach.
    """

    first_ids = EXTRAS_FIRST_IDS

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_extras_state)
        # apps/team/test_team_extras_cost.py: what a save adds to the trending statistics goes to the dev server's
        # Redis, and recounting tags is a task for the dev broker; neither is what these tests measure.
        self.patch(RTrendingStory, "record_quality_action")
        self.patch(ScheduleCountTagsForUser, "apply_async")
        # apps/team/test_team_extras_cost.py: an Android push looks up the person's devices only once the Firebase
        # key is set (apps/notifications/models.py send_android), so every machine runs these tests with one.
        self.patch(settings, "FCM_SERVICE_ACCOUNT_INFO", new={"project_id": "newsblur-test"})

    def delete_extras_state(self):
        user_ids = list(User.objects.filter(pk__gte=FIRST_USER_ID).values_list("pk", flat=True))
        for document in WRITTEN_MONGO_DOCUMENTS:
            document.objects(user_id__in=user_ids).delete()
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        for day in (datetime.date.today(), datetime.date.today() - datetime.timedelta(days=1)):
            if user_ids:
                statistics.hdel("emails_sent:%s" % day.strftime("%Y%m%d"), *user_ids)


class ExtrasRecordingMixin(ExtrasIdsMixin, ReadingMixin):
    """apps/team/test_team_extras_cost.py: a recorder for the Mongo commands a request sends beside its SQL queries and
    Redis commands."""

    def record_commands(self, run):
        """(SQL queries, Redis commands, Mongo commands) of run(), each written without the ids and times that change
        from run to run, and what run() returned."""
        names = self.ids()
        commands = []
        mongo_commands = []

        def recording(original):
            def call(connection_self, *args, **options):
                db = connection_self.connection_pool.connection_kwargs.get("db")
                command = ["db%s" % db] + [self.redis_arg(arg, names) for arg in args]
                # apps/team/test_team_extras_cost.py: what every request writes about itself, as ReadingMixin.record
                # leaves it out.
                if not (len(command) > 2 and command[2].startswith(("DB:", "ipr:"))):
                    commands.append(command)
                return original(connection_self, *args, **options)

            return call

        def mongo_started(listeners, command, database_name, *args, **kwargs):
            name = next(iter(command))
            if name not in MONGO_DATA_COMMANDS:
                return
            written = {
                key: self.mongo_value(value, names)
                for key, value in command.items()
                if key not in MONGO_VOLATILE_FIELDS
            }
            mongo_commands.append(stdlib_json.dumps([name, written], sort_keys=True))

        # apps/team/test_team_extras_cost.py: the site's domain is read once a process (Site.objects.get_current), so
        # it is read in every step, whichever test asked first.
        Site.objects.clear_cache()
        with patch.object(
            redis.Redis, "execute_command", recording(redis.Redis.execute_command)
        ), patch.object(
            redis.client.Pipeline, "execute_command", recording(redis.client.Pipeline.execute_command)
        ), patch.object(
            monitoring._EventListeners, "enabled_for_commands", new_callable=PropertyMock, return_value=True
        ), patch.object(
            monitoring._EventListeners, "publish_command_start", mongo_started
        ), CaptureQueriesContext(
            connection
        ) as queries:
            result = run()
        sql = [self.sql(query["sql"], names) for query in queries.captured_queries]
        return sql, commands, mongo_commands, result

    def record_request(self, user, method, path, data):
        client = self.client_for(User.objects.get(pk=user.pk))
        sql, commands, mongo_commands, response = self.record_commands(
            lambda: getattr(client, method)(path, data)
        )
        self.assertEqual(response.status_code, 200, path)
        decoded = stdlib_json.loads(response.content)
        keys = sorted(decoded) if isinstance(decoded, dict) else [sorted(item) for item in decoded]
        return sql, commands, mongo_commands, keys

    def mongo_value(self, value, names):
        """A Mongo command's value without the ids, times and stored content that change from run to run."""
        if isinstance(value, dict):
            return {str(key): self.mongo_value(item, names) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self.mongo_value(item, names) for item in value]
        if isinstance(value, ObjectId):
            return "<oid>"
        if isinstance(value, (datetime.datetime, datetime.date)):
            return "<date>"
        if isinstance(value, (bytes, Binary)):
            return "<bytes>"
        if isinstance(value, re.Pattern):
            return "re:%s" % value.pattern
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, int):
            return names.get(value, value)
        if isinstance(value, float):
            return "<n>"
        if isinstance(value, str):
            parts = value.split(":")
            return ":".join(names.get(int(part), part) if part.isdigit() else part for part in parts)
        return str(value)


class Test_TeamExtrasCostOnNoTeam(ExtrasRecordingMixin, TestCase):
    """Saving and unsaving stories, the saved list, the saved hashes the apps sync, the story lists that carry each
    story's saved state, the feed lists that carry saved counts and notification settings, notification settings,
    sending a site's notifications and view settings are what every account does, and almost none is on a team. A
    Premium Archive account runs exactly the SQL queries, Redis commands and Mongo commands it ran on the commit
    before these became the team's on team sites, with the same response keys, and a Pro account on no team the same
    with at most its one seat lookup on top. Each step follows the one before it on the same two sites. The account's
    sites come from queries with no order, so the commands of each step are compared in any order, and so are the
    sites a query names in an IN list (in_any_order)."""

    def setUp(self):
        super().setUp()
        # apps/team/test_team_extras_cost.py: the growth prompt into Reorganize with AI (organize_prompt_due in both
        # feed lists) reads the rollout's recorded start once a process (apps/reorganize/rollout.py recorded_start), so
        # each run starts where a web process does once the rollout has begun: a start recorded and not yet read. The
        # Archive account's first feed list makes that one read, which the recording holds, and no request after it.
        MStatistics.objects(key=rollout.START_KEY).delete()
        rollout.record_start(rollout.today())
        rollout.forget_start()
        self.addCleanup(rollout.forget_start)
        self.addCleanup(lambda: MStatistics.objects(key=rollout.START_KEY).delete())
        self.accounts = {}
        week_ago = datetime.datetime.now() - datetime.timedelta(days=7)
        for plan in ("archive", "pro"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            UserSubscription.objects.filter(user=user).update(
                unread_count_neutral=2, needs_unread_recalc=False
            )
            Profile.objects.filter(user=user).update(
                last_seen_on=datetime.datetime.now(),
                view_settings=json.encode({"river:Desk": {"l": "list"}, str(far.pk): {"o": "oldest"}}),
            )
            stories = [
                self.story(near, "Ferry delays", days_ago=1),
                self.story(near, "Harbor fair", days_ago=2),
                self.story(far, "Storm watch", days_ago=1.5),
            ]
            self.save(user, stories[2])
            MUserFeedNotification.objects.create(
                user_id=user.pk,
                feed_id=near.pk,
                is_web=True,
                is_email=True,
                is_android=True,
                last_notification_date=week_ago,
            )
            self.accounts[plan] = (user, near, far, stories)

    def steps(self, user, near, far, stories):
        """(name, how) of each step: a request (method, path, data), or a call."""
        ferry, fair, storm = stories
        sites = [near.pk, far.pk]
        return (
            ("feed list", ("get", "/reader/feeds", {})),
            ("flat feed list", ("get", "/reader/feeds", {"flat": "true", "include_inactive": "true"})),
            (
                "save",
                (
                    "post",
                    "/reader/mark_story_hash_as_starred",
                    {"story_hash": ferry.story_hash, "user_tags": ["harbor"], "highlights": ["Ferry"]},
                ),
            ),
            # apps/team/test_team_extras_cost.py: the next two also send the arguments a save of the team's names its
            # changes with (apps/team/saves.py SaveChanges), which a person's own save takes no notice of, so each runs
            # what the commit before ran for the same request without them.
            (
                "save again with a tag",
                (
                    "post",
                    "/reader/mark_story_hash_as_starred",
                    {
                        "story_hash": ferry.story_hash,
                        "user_tags": ["harbor", "boats"],
                        "add_highlights": ["delays"],
                        "remove_highlights": ["Ferry"],
                        "add_user_tags": ["ferry"],
                        "remove_user_tags": ["harbor"],
                    },
                ),
            ),
            (
                "save by story id",
                (
                    "post",
                    "/reader/mark_story_as_starred",
                    {
                        "story_id": fair.story_guid,
                        "feed_id": near.pk,
                        "add_highlights": ["fair"],
                        "add_user_tags": ["harbor"],
                    },
                ),
            ),
            ("saved list", ("get", "/reader/starred_stories", {})),
            ("saved list by tag", ("get", "/reader/starred_stories", {"tag": "harbor"})),
            ("saved list by hash", ("get", "/reader/starred_stories", {"h": [ferry.story_hash]})),
            ("saved search", ("get", "/reader/starred_stories", {"query": "Ferry"})),
            ("saved highlights", ("get", "/reader/starred_stories", {"highlights": "true"})),
            ("saved hashes", ("get", "/reader/starred_story_hashes", {"include_timestamps": "true"})),
            ("saved counts", ("get", "/reader/starred_counts", {})),
            ("river saved", ("get", "/reader/river_stories", {"feeds": sites, "read_filter": "starred"})),
            ("river all", ("get", "/reader/river_stories", {"feeds": sites, "read_filter": "all"})),
            ("site saved", ("get", "/reader/feed/%s" % near.pk, {"read_filter": "starred"})),
            ("site all", ("get", "/reader/feed/%s" % near.pk, {"read_filter": "all"})),
            ("read stories", ("get", "/reader/read_stories", {})),
            ("feed list with saves", ("get", "/reader/feeds", {})),
            ("unsave", ("post", "/reader/mark_story_hash_as_unstarred", {"story_hash": ferry.story_hash})),
            (
                "unsave by story id",
                ("post", "/reader/mark_story_as_unstarred", {"story_id": fair.story_guid}),
            ),
            ("notification settings", ("get", "/notifications/", {})),
            (
                "set notifications",
                (
                    "post",
                    "/notifications/feed/",
                    {
                        "feed_id": near.pk,
                        "notification_types": ["web", "email", "android"],
                        "notification_filter": "unread",
                    },
                ),
            ),
            (
                "send notifications",
                lambda: MUserFeedNotification.push_feed_notifications(near.pk, new_stories=2),
            ),
            (
                "set a site's view setting",
                ("post", "/profile/set_view_setting", {"feed_id": near.pk, "feed_order_setting": "oldest"}),
            ),
            (
                "set a folder's view setting",
                (
                    "post",
                    "/profile/set_view_setting",
                    {
                        "feed_id": "river:Desk",
                        "feed_layout_setting": "split",
                        "feed_read_filter_setting": "all",
                    },
                ),
            ),
            (
                "set all site stories' view setting",
                ("post", "/profile/set_view_setting", {"feed_id": "river:", "feed_view_setting": "feed"}),
            ),
            ("get a view setting", ("post", "/profile/get_view_setting", {"feed_id": "river:Desk"})),
            ("clear view settings", ("post", "/profile/clear_view_setting", {"view_setting_type": "layout"})),
        )

    def recordings(self, plan):
        user, near, far, stories = self.accounts[plan]
        recorded = {}
        # apps/team/test_team_extras_cost.py: a save recounts its tags now and then (apps/reader/views.py), which no
        # recording may leave to chance.
        with patch("random.random", return_value=0.5):
            for name, step in self.steps(user, near, far, stories):
                if callable(step):
                    sql, commands, mongo_commands, _ = self.record_commands(step)
                    recorded[name] = (sql, commands, mongo_commands, None)
                else:
                    recorded[name] = self.record_request(user, *step)
        return recorded

    def test_an_account_on_no_team_saves_sets_up_notifications_and_views_with_the_commands_it_ran_before(
        self,
    ):
        recorded = {plan: self.recordings(plan) for plan in self.accounts}
        if os.environ.get("RECORD_TEAM_EXTRAS_COMMANDS"):
            with open(RECORDED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in ("archive", "pro"):
            for name, (sql, commands, mongo_commands, keys) in recorded[plan].items():
                with self.subTest(account=plan, step=name):
                    before_sql, before_commands, before_mongo, before_keys = before[plan][name]
                    if plan == "pro":
                        self.assertLessEqual(len([query for query in sql if SEAT_QUERY in query]), 1)
                        sql = [query for query in sql if SEAT_QUERY not in query]
                        before_sql = [query for query in before_sql if SEAT_QUERY not in query]
                    self.assertEqual(in_any_order(sql), in_any_order(before_sql))
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(sorted(mongo_commands), sorted(before_mongo))
                    self.assertEqual(keys, before_keys)


class Test_TeamSavedFeedsCostOnNoTeam(ExtrasRecordingMixin, TestCase):
    """A person's saved stories feeds, all of them, by tag and of their highlights, are read by feed readers all day,
    and almost no account is on a team. A Premium Archive account on no team runs exactly the SQL queries, Redis
    commands and Mongo commands it ran on the commit before a teammate's feeds listed the team's saves, and answers
    with the same stories, and a Pro account on no team the same with at most its one seat lookup on top."""

    def setUp(self):
        super().setUp()
        self.accounts = {}
        for plan in ("archive", "pro"):
            user = self.reader("solo-%s" % plan, plan, premium_expire=self.now + self.days(30))
            near, far = self.site("near-%s" % plan), self.site("far-%s" % plan)
            self.own_folders(user, [near.pk, {"Desk": [far.pk]}])
            storm = self.story(far, "Storm watch", days_ago=1.5)
            ferry = self.story(near, "Ferry delays", days_ago=1)
            for days_ago, story, fields in (
                (2, storm, {}),
                (1, ferry, {"user_tags": ["harbor"], "highlights": ["Ferry"]}),
            ):
                MStarredStory.objects.create(
                    user_id=user.pk,
                    story_feed_id=story.story_feed_id,
                    story_guid=story.story_guid,
                    story_title=story.story_title,
                    story_permalink=story.story_permalink,
                    story_date=story.story_date,
                    starred_date=datetime.datetime.now() - datetime.timedelta(days=days_ago),
                    **fields,
                )
            MStarredStoryCounts.count_for_user(user.pk)
            self.accounts[plan] = user

    def steps(self, user):
        token = Profile.objects.get(user=user).secret_token
        feed = "/reader/starred_rss/%s/%s" % (user.pk, token)
        return (
            ("saved feed", feed),
            ("saved feed by tag", "%s/harbor" % feed),
            ("saved highlights feed", "%s/highlights" % feed),
            ("a tag the account does not have", "%s/boats" % feed),
            ("a wrong token", "/reader/starred_rss/%s/%s" % (user.pk, "0" * len(token))),
        )

    def recordings(self, plan):
        user = self.accounts[plan]
        client = self.client_for(user)
        recorded = {}
        for name, path in self.steps(user):
            sql, commands, mongo_commands, response = self.record_commands(lambda: client.get(path))
            titles = (
                FEED_ENTRY_TITLE.findall(response.content.decode()) if response.status_code == 200 else []
            )
            recorded[name] = (sql, commands, mongo_commands, [response.status_code, titles])
        return recorded

    def test_an_account_on_no_team_reads_its_saved_stories_feeds_with_the_commands_it_ran_before(self):
        recorded = {plan: self.recordings(plan) for plan in self.accounts}
        if os.environ.get("RECORD_TEAM_SAVED_FEEDS_COMMANDS"):
            with open(RECORDED_FEED_COMMANDS, "w") as recording:
                stdlib_json.dump(recorded, recording, indent=1)
            return
        with open(RECORDED_FEED_COMMANDS) as recording:
            before = stdlib_json.load(recording)

        for plan in ("archive", "pro"):
            for name, (sql, commands, mongo_commands, answer) in recorded[plan].items():
                with self.subTest(account=plan, step=name):
                    before_sql, before_commands, before_mongo, before_answer = before[plan][name]
                    if plan == "pro":
                        self.assertLessEqual(len([query for query in sql if SEAT_QUERY in query]), 1)
                        sql = [query for query in sql if SEAT_QUERY not in query]
                        before_sql = [query for query in before_sql if SEAT_QUERY not in query]
                    self.assertEqual(in_any_order(sql), in_any_order(before_sql))
                    self.assertEqual(sorted(commands), sorted(before_commands))
                    self.assertEqual(sorted(mongo_commands), sorted(before_mongo))
                    self.assertEqual(answer, before_answer)
