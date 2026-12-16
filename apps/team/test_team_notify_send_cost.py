"""What a fetch's notifications cost on a site a team's rules cover (apps/team/notify_send.py): the SQL queries, the
Redis round trips and the Mongo commands are the same for a team of four as for the same team with three more
teammates, and the same whether the team's owner set its limits or left them empty. Only the commands each delivery
makes grow, by the same number for each person sent to (DELIVERY_KEY_PREFIXES), with the commands a round trip carries
for each of them: the claims, the marks and each person's hour.

That an account on no team, on a site no team holds, runs what it ran before is the recorded comparison in
apps/team/test_team_extras_cost.py (Test_TeamExtrasCostOnNoTeam, its "send notifications" step)."""

import datetime
import json as stdlib_json
import re
from unittest.mock import PropertyMock, patch

import redis
from bson import Binary, ObjectId
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo import monitoring

from apps.notifications import models as notification_models
from apps.notifications.models import (
    MUserAndroidTokens,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.profile.models import Profile
from apps.team.test_team_notify_send import NotifySendMixin

# apps/team/test_team_notify_send_cost.py: this file's block of account, site and team ids, the second half of
# apps/team/test_team_notify_send.py's thousand, whose cleanup removes what these tests leave under them.
NOTIFY_SEND_COST_IDS = (("auth_user", 949500), ("feeds", 994009500), ("team_team", 949500))

# apps/team/test_team_notify_send_cost.py: the keys of the Redis commands each delivery makes on its own: a team
# source's count of a push destination's pushes today (apps/notifications/budget.py take_destination_push). An email's
# count against the person's own daily limit (apps/notifications/models.py count_email) is the other, under the key
# FrequencyMixin gives each test. A browser's message to its open pages is a PUBLISH that the tests take in hand
# before it reaches Redis.
DELIVERY_KEY_PREFIXES = ("notify_destination_pushes:", "notify_destination_cut:")
MONGO_DATA_COMMANDS = ("find", "getMore", "insert", "update", "delete", "aggregate", "count", "distinct")
MONGO_VOLATILE_FIELDS = ("lsid", "$clusterTime", "$db", "$readPreference", "txnNumber", "cursor", "getMore")
IN_LIST = re.compile(r"IN \(([^()]*)\)")
# apps/team/test_team_notify_send_cost.py: the rule map's key names the team's folders and notifications versions
# (apps/team/notify_rules.py), which every teammate joining raises.
RULE_MAP_VERSIONS = re.compile(r"^(team:nmap:v\d+:[^:]+):.+$")
TEAM_SIZE = ("owner", "marta", "rosa", "tomas")
JOINING = ("ines", "jonah", "kofi")


class FetchCost:
    """What one fetch's notifications ran: SQL queries, Redis commands sent on their own, Redis pipelines and Mongo
    commands, each written without the ids and times that change from run to run, with what each delivery made apart.
    """

    def __init__(self):
        self.sql = []
        self.commands = []
        self.deliveries = []
        self.pipelines = []
        self.mongo = []

    def shape(self):
        """Everything but the deliveries and the size of each list a command carries: the same for a team of any
        size."""
        return (
            sorted(IN_LIST.sub("IN (...)", query) for query in self.sql),
            sorted(self.commands),
            sorted((names, scripts) for names, scripts, _ in self.pipelines),
            sorted(self.mongo),
        )

    def round_trips(self):
        """Redis round trips but the deliveries': each command sent on its own, each pipeline, and the check a
        pipeline makes first that its scripts are loaded."""
        return len(self.commands) + sum(1 + (1 if scripts else 0) for _, scripts, _ in self.pipelines)


class NotifySendCostMixin(NotifySendMixin):
    first_ids = NOTIFY_SEND_COST_IDS

    def setUp(self):
        super().setUp()
        # test_team_notify_send_cost.py: every channel a rule sends on, by two rules covering harbor, one on the team's
        # top level folder and one on City Hall, which everyone sees too.
        self.add_sites(self.city_hall, self.harbor)
        self.rule(self.root, phone=True, email=True)
        self.rule(self.city_hall, trigger="focus", browser=True)
        self.like_title(self.owner, self.harbor, "fair")

    def join_more(self, *usernames):
        """Teammates joining by the team's link, seen today with a phone each."""
        token = self.join_link_token(self.team, self.owner)
        for username in usernames:
            person = self.reader(username)
            self.join(person, token=token)
            Profile.objects.filter(user=person).update(last_seen_on=datetime.datetime.now())
            MUserNotificationTokens.objects.create(user_id=person.pk, ios_tokens=["iphone-%s" % username])
            MUserAndroidTokens.objects.create(user_id=person.pk, android_tokens=["android-%s" % username])
        self.age_markers()

    def warm_up(self, title):
        """A fetch first, so the fetch measured after it finds the rule map cached and the scripts loaded, as every
        fetch after the first does."""
        self.arrive(self.harbor, title)

    def fetch_cost(self, title):
        """(FetchCost, who was sent what) of a fetch's notifications of one new story, the story made first and left
        out, as FrequencyMixin.arrive makes it."""
        self.arrived += 1
        story = self.story(self.harbor, title, days_ago=(10000 - self.arrived) / (24 * 60.0))
        self.stories[title] = story
        self.titles[story.story_hash] = title
        names = self.ids()
        cost = FetchCost()
        emails_key = notification_models.emails_sent_key()

        def fetched():
            MUserFeedNotification.push_feed_notifications(self.harbor.pk, new_stories=1)
            MUserClassifierNotification.push_classifier_notifications(self.harbor.pk, 1)

        def written(arg):
            if isinstance(arg, str):
                arg = RULE_MAP_VERSIONS.sub(r"\1:<versions>", arg)
            return self.redis_arg(arg, names)

        def direct(original):
            def call(client, *args, **options):
                command = [written(arg) for arg in args]
                key = str(args[1]) if len(args) > 1 else ""
                if key.startswith(DELIVERY_KEY_PREFIXES) or key == emails_key:
                    cost.deliveries.append(command)
                elif not key.startswith(("DB:", "ipr:")):
                    cost.commands.append(command)
                return original(client, *args, **options)

            return call

        def pipeline(original):
            def call(pipe, *args, **options):
                if pipe.command_stack:
                    command_names = sorted({str(queued[0][0]) for queued in pipe.command_stack})
                    cost.pipelines.append((command_names, bool(pipe.scripts), len(pipe.command_stack)))
                return original(pipe, *args, **options)

            return call

        def mongo_started(listeners, command, database_name, *args, **kwargs):
            name = next(iter(command))
            if name in MONGO_DATA_COMMANDS:
                written = {
                    key: self.mongo_shape(value, names)
                    for key, value in command.items()
                    if key not in MONGO_VOLATILE_FIELDS
                }
                cost.mongo.append(stdlib_json.dumps([name, written], sort_keys=True))

        with patch.object(redis.Redis, "execute_command", direct(redis.Redis.execute_command)), patch.object(
            redis.client.Pipeline, "execute", pipeline(redis.client.Pipeline.execute)
        ), patch.object(
            monitoring._EventListeners, "enabled_for_commands", new_callable=PropertyMock, return_value=True
        ), patch.object(
            monitoring._EventListeners, "publish_command_start", mongo_started
        ), CaptureQueriesContext(
            connection
        ) as queries:
            sent = self.sending(fetched)
        cost.sql = [self.sql(query["sql"], names) for query in queries.captured_queries]
        return cost, sent

    def mongo_shape(self, value, names):
        """A Mongo command's value without ids, times, stored content or the length of any list it carries."""
        if isinstance(value, dict):
            return {str(key): self.mongo_shape(item, names) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return sorted(
                {stdlib_json.dumps(self.mongo_shape(item, names), sort_keys=True) for item in value}
            )
        if isinstance(value, ObjectId):
            return "<oid>"
        if isinstance(value, (datetime.datetime, datetime.date)):
            return "<date>"
        if isinstance(value, (bytes, Binary)):
            return "<bytes>"
        if isinstance(value, bool) or value is None:
            return value
        if isinstance(value, int):
            return "<user>" if str(names.get(value, "")).startswith("user:") else names.get(value, value)
        if isinstance(value, float):
            return "<n>"
        if isinstance(value, str):
            return "<text>"
        return str(value)


class Test_TeamRuleSendingCost(NotifySendCostMixin, TestCase):
    def test_a_fetch_runs_the_same_queries_and_round_trips_for_a_bigger_team(self):
        self.warm_up("Harbor tides")
        four, sent_four = self.fetch_cost("Harbor fair")
        self.join_more(*JOINING)
        self.warm_up("Harbor dredging")
        seven, sent_seven = self.fetch_cost("Harbor fair again")

        self.assertEqual(sorted(sent_four), sorted(TEAM_SIZE))
        self.assertEqual(sorted(sent_seven), sorted(TEAM_SIZE + JOINING))
        self.assertEqual(four.shape(), seven.shape())
        self.assertEqual(four.round_trips(), seven.round_trips())
        # test_team_notify_send_cost.py: what grows is each delivery's own commands, the same for everyone.
        self.assertEqual(len(four.deliveries) * 7, len(seven.deliveries) * 4)

    def test_a_teams_limits_are_read_with_its_row_whether_set_or_empty(self):
        self.warm_up("Harbor tides")
        empty, sent_empty = self.fetch_cost("Harbor fair")
        self.set_limits(notify_fetch_limit=5, notify_hourly_limit=30, source_hourly_limit=30)
        limited, sent_limited = self.fetch_cost("Harbor fair again")

        self.assertEqual(sorted(sent_limited), sorted(sent_empty))
        self.assertEqual(empty.shape(), limited.shape())
        self.assertEqual(sorted(empty.deliveries), sorted(limited.deliveries))
        # test_team_notify_send_cost.py: the one read of the team's row is the read of the teams whose rules cover
        # the site (apps/team/notify_send.py send_team_rules), which the limits come with.
        for cost in (empty, limited):
            self.assertEqual(len([query for query in cost.sql if 'FROM "team_team"' in query]), 1)
