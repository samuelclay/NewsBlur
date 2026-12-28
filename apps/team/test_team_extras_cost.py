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

from apps.notifications.models import MUserAndroidTokens, MUserFeedNotification, MUserNotificationTokens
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
        # apps/team/test_team_extras_cost.py: usage-credit Redis reads run only when Stripe usage billing is
        # configured in local_settings.py (apps/analyzer/ai_credits.py is_unlimited), so every machine runs
        # these cost baselines in the same unlimited mode as CI.
        self.patch(settings, "AI_CREDITS_USAGE_BILLING", new=False)
        self.patch(settings, "STRIPE_PRICE_TEXT_CLASSIFICATION", new="")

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
