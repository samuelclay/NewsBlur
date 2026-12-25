"""The team's notification checkup, GET /team/notifications/checkup (apps/team/notify_checkup.py), read as the owner,
a manager and a member of Harbor Dispatch, with devices reported through POST /notifications/device and every push
service stood in for.

Ways this can fail, listed before the code (design 2's 11e, the reconcile's S6 row and the brief):
- a cell shows ok before anything reached the person's device, or for a token the push service said is gone;
- the checkup omits a teammate's device names for an active teammate, or gives anyone a token, key, app
  version or permission;
- a member gets a column for a folder or site they don't get, or the columns differ from the rules the Notifications
  tab lists for them;
- a channel the person dropped is judged, or shows as a problem;
- a required rule's channel reads as dropped because of a choice made while the rule was optional;
- a cell disagrees with what the rule sends that person (apps/team/notify_send.py, the feed list's types);
- not seeing a place, not being in a rule's audience, and turning a rule off read alike;
- the own row (own=1) shows another person, or costs what the team costs;
- the checkup's queries, Redis round trips or Mongo commands grow with the team;
- an account with no seat pays more than its seat lookup, at the checkup or at a test send."""

import datetime
import json as stdlib_json
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

import redis
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from pymongo import monitoring

from apps.notifications import models as notification_models
from apps.notifications.models import (
    MNotificationDevice,
    MNotificationTest,
    MUserAndroidTokens,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.profile.models import Profile
from apps.team.models import Team
from apps.team.test_team_notify_rules import NotifyRulesMixin
from utils import json_functions as json

# apps/team/test_team_notify_checkup.py: the S6 tests' thousand of account, site and team ids, which no other test file
# uses: this file's from the start of it, apps/team/test_team_notify_test_send.py's from 951500. Team ids are in it too,
# since the rule map and the markers are kept under the team's id in the Redis and Mongo the dev server shares, and the
# cleanup below removes them for the whole thousand.
NOTIFY_CHECKUP_IDS = (("auth_user", 951000), ("feeds", 994011000), ("team_team", 951000))
FIRST_ID = 951000
LAST_ID = FIRST_ID + 999
MONGO_DATA_COMMANDS = ("find", "getMore", "insert", "update", "delete", "aggregate", "count", "distinct")
JOINING = ("ines", "jonah", "kofi")
DEVICE_FIELDS = ["name", "platform", "reached_date", "reason", "reported_date", "state"]


class RequestCost:
    """What one request ran: SQL queries, Redis round trips (a command sent on its own, or a pipeline), and Mongo
    commands as [name, collection, filter]. Redis commands on the keys Django's cache keeps ("DB:") are left out.
    """

    def __init__(self):
        self.sql = 0
        self.redis = []
        self.mongo = []

    def counts(self):
        return self.sql, len(self.redis), len(self.mongo)


class NotifyCheckupMixin(NotifyRulesMixin):
    """apps/team/test_team_notify_checkup.py: Harbor Dispatch as NotifyRulesMixin has it: harbor in the team's top
    level folder, city in City Hall, which everyone sees, and rival in Competitors, which marta and the owner see. A
    person's own test runs in place, and every push is kept with what it carried, by the token it went to."""

    first_ids = NOTIFY_CHECKUP_IDS

    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_notification_documents)
        from apps.notifications.tasks import SendTestNotification

        self.patch(SendTestNotification, "delay", side_effect=SendTestNotification)
        self.test_pushes = []
        test = self

        class FakeAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                test.test_pushes.append((device_token, notification.payload.to_dict()))

            def close(self):
                pass

        def fcm_post(url, json, timeout):
            test.test_pushes.append((json["message"]["token"], json["message"]["data"]))
            return SimpleNamespace(status_code=200)

        self.patch(notification_models, "APNSClient", new=FakeAPNSClient)
        self.patch(notification_models, "fcm_session", return_value=SimpleNamespace(post=fcm_post))

    def delete_rule_state(self):
        MUserFeedNotification.objects(user_id__lte=-FIRST_ID, user_id__gte=-LAST_ID).delete()
        for pattern in ("team:nmap:v*:951[0-9][0-9][0-9]:*", "team:nsync:951[0-9][0-9][0-9]"):
            for key in self.r.scan_iter(match=pattern, count=1000):
                self.r.delete(key)

    def delete_notification_documents(self):
        ids = {"$gte": FIRST_ID, "$lte": LAST_ID}
        MNotificationDevice._get_collection().delete_many({"user_id": ids})
        MNotificationTest._get_collection().delete_many({"recipient": ids})
        MUserNotificationTokens._get_collection().delete_many({"user_id": ids})
        MUserAndroidTokens._get_collection().delete_many({"user_id": ids})

    def report(self, user, device_id, platform, push="", name=""):
        response = self.client_for(user).post(
            "/notifications/device",
            {
                "device_id": device_id,
                "platform": platform,
                "permission": "allowed",
                "push": push,
                "name": name,
                "app_version": "7.1",
            },
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

    def checkup(self, user, **params):
        answer = self.get(user, "notifications/checkup", team_id=self.team.pk, **params)
        self.assertEqual(answer["code"], 1, answer)
        return answer

    def cells(self, answer, rule):
        """{username: their cell for the rule}."""
        return {row["username"]: row["cells"][str(rule.pk)] for row in answer["people"]}

    def row(self, answer, user):
        return next(row for row in answer["people"] if row["user_id"] == user.pk)

    def acknowledge_own_test(self, user, device_id, token):
        """The person's own test, with its push to this device acknowledged as shown."""
        response = self.client_for(user).post("/notifications/test")
        test_id = json.decode(response.content)["test_id"]
        ack = next(payload["ack"] for pushed, payload in self.test_pushes if pushed == token)
        answer = self.client_for(None).post(
            "/notifications/test_ack",
            {"test_id": test_id, "device_id": device_id, "ack": ack, "shown": "true"},
        )
        self.assertEqual(json.decode(answer.content)["code"], 1)

    def join_more(self, *usernames):
        token = self.join_link_token(self.team, self.owner)
        for username in usernames:
            person = self.reader(username)
            self.join(person, token=token)
            Profile.objects.filter(user=person).update(last_seen_on=datetime.datetime.now())

    def measure(self, request):
        """(what request() answered, its RequestCost)."""
        cost = RequestCost()

        def direct(original):
            def call(client, *args, **options):
                key = str(args[1]) if len(args) > 1 else ""
                if not key.startswith("DB:"):
                    cost.redis.append(str(args[0]))
                return original(client, *args, **options)

            return call

        def pipeline(original):
            def call(pipe, *args, **options):
                if pipe.command_stack:
                    cost.redis.append("pipeline")
                return original(pipe, *args, **options)

            return call

        def mongo_started(listeners, command, database_name, *args, **kwargs):
            name = next(iter(command))
            if name in MONGO_DATA_COMMANDS:
                cost.mongo.append(
                    stdlib_json.dumps(
                        [name, command[name], command.get("filter")], sort_keys=True, default=str
                    )
                )

        with patch.object(redis.Redis, "execute_command", direct(redis.Redis.execute_command)), patch.object(
            redis.client.Pipeline, "execute", pipeline(redis.client.Pipeline.execute)
        ), patch.object(
            monitoring._EventListeners, "enabled_for_commands", new_callable=PropertyMock, return_value=True
        ), patch.object(
            monitoring._EventListeners, "publish_command_start", mongo_started
        ), CaptureQueriesContext(
            connection
        ) as queries:
            answer = request()
        cost.sql = len(queries.captured_queries)
        return answer, cost


class Test_TeamNotificationCheckup(NotifyCheckupMixin, TestCase):
    def test_a_cell_is_ok_only_once_something_reached_a_device_and_a_gone_token_is_a_problem(self):
        rule = self.rule(self.root, phone=True)
        self.report(self.rosa, "rosa-iphone", "ios", push="abcd01", name="Rosa's iPhone")
        self.report(self.tomas, "tomas-pixel", "android", push="fcm:tomas-pixel", name="Tomas's Pixel")

        before = self.cells(self.checkup(self.owner), rule)
        self.acknowledge_own_test(self.rosa, "rosa-iphone", "abcd01")
        # test_team_notify_checkup.py: a story's send found tomas's token gone, as the senders record it.
        notification_models.record_device_sends(
            self.tomas.pk, "fcm", {"fcm:tomas-pixel": "refused:unregistered"}, dropped=["fcm:tomas-pixel"]
        )
        after = self.cells(self.checkup(self.owner), rule)

        self.assertEqual(
            (before["rosa"]["state"], before["rosa"]["channels"]["phone"]["reason"]),
            ("warning", "nothing_delivered_yet"),
        )
        self.assertEqual(after["rosa"]["state"], "ok")
        self.assertEqual(
            (after["tomas"]["state"], after["tomas"]["channels"]["phone"]["reason"]),
            ("problem", "push_unregistered"),
        )

    def test_every_active_teammate_gets_device_names_and_nobody_gets_a_token_or_app_version(self):
        self.rule(self.root, phone=True)
        self.report(self.rosa, "rosa-iphone", "ios", push="abcd01", name="Rosa's iPhone")
        self.report(self.tomas, "tomas-pixel", "android", push="fcm:tomas-pixel", name="Tomas's Pixel")

        for viewer in (self.rosa, self.marta, self.owner):
            with self.subTest(viewer=viewer.username):
                answer = self.checkup(viewer)
                self.assertEqual(
                    [device["name"] for device in self.row(answer, self.rosa)["devices"]],
                    ["Rosa's iPhone"],
                )
                tomas_devices = self.row(answer, self.tomas)["devices"]
                self.assertEqual(
                    [(device["platform"], device["name"]) for device in tomas_devices],
                    [("android", "Tomas's Pixel")],
                )
                self.assertEqual(sorted(tomas_devices[0]), DEVICE_FIELDS)
                dumped = stdlib_json.dumps(answer)
                for secret in ("fcm:tomas-pixel", "abcd01", "7.1", "allowed", "tomas-pixel"):
                    self.assertNotIn(secret, dumped)

    def test_the_columns_are_the_rules_the_notifications_tab_lists_for_the_asker(self):
        on_root = self.rule(self.root, phone=True)
        on_competitors = self.rule(self.competitors, email=True)
        on_rival = self.rule(self.rival, browser=True)

        columns = {
            user.username: [column["rule_id"] for column in self.checkup(user)["rules"]]
            for user in (self.owner, self.marta, self.rosa)
        }
        listed = {
            user.username: [
                listed_rule["rule_id"]
                for listed_rule in self.get(user, "notifications", team_id=self.team.pk)["rules"]
            ]
            for user in (self.owner, self.marta, self.rosa)
        }

        self.assertEqual(columns, listed)
        self.assertEqual(columns["rosa"], [on_root.pk])
        self.assertEqual(columns["marta"], [on_root.pk, on_competitors.pk, on_rival.pk])

    def test_a_dropped_channel_is_reported_dropped_and_never_judged(self):
        rule = self.rule(self.root, phone=True, email=True)
        self.report(self.rosa, "rosa-iphone", "ios", push="abcd01", name="Rosa's iPhone")
        self.acknowledge_own_test(self.rosa, "rosa-iphone", "abcd01")
        User.objects.filter(pk=self.rosa.pk).update(email="")
        self.choose(self.rosa, rule, email_off=True)

        cell = self.cells(self.checkup(self.owner), rule)["rosa"]

        self.assertEqual(cell["cell"], "reached")
        self.assertEqual(
            (cell["state"], sorted(cell["channels"]), cell["dropped"]), ("ok", ["phone"], ["email"])
        )

    def test_a_required_rule_judges_every_channel_it_names_whatever_was_dropped_before(self):
        rule = self.rule(self.root, phone=True, email=True)
        User.objects.filter(pk=self.rosa.pk).update(email="")
        self.choose(self.rosa, rule, email_off=True)
        self.change_rule(rule, required=True)

        cell = self.cells(self.checkup(self.owner), rule)["rosa"]

        self.assertEqual(cell["dropped"], [])
        self.assertEqual(
            (cell["channels"]["email"]["state"], cell["channels"]["email"]["reason"]),
            ("problem", "no_email_address"),
        )

    def test_a_cell_reads_reached_exactly_for_those_the_feed_list_says_the_rule_sends_to(self):
        on_city_hall = self.rule(self.city_hall, phone=True)
        on_city = self.rule(self.city, audience="chosen", people=[self.marta], phone=True)

        answer = self.checkup(self.owner)
        sent_by_feed_list = {
            person.username
            for person in (self.owner, self.marta, self.rosa, self.tomas)
            if self.listed_types(person, self.city)
        }

        reached = {
            username for username, cell in self.cells(answer, on_city).items() if cell["cell"] == "reached"
        }
        self.assertEqual(reached, sent_by_feed_list)
        self.assertEqual(reached, {"marta"})
        self.assertEqual(self.cells(answer, on_city)["rosa"], {"cell": "not_included"})
        # test_team_notify_checkup.py: city's own rule replaces City Hall's, which then reaches nobody on any site.
        self.assertEqual(
            {cell["cell"] for cell in self.cells(answer, on_city_hall).values()}, {"not_covered"}
        )

    def test_not_seeing_a_place_not_being_in_its_audience_and_turning_it_off_are_told_apart(self):
        on_competitors = self.rule(self.competitors, audience="chosen", people=[self.owner], phone=True)
        on_root = self.rule(self.root, phone=True)
        self.choose(self.tomas, on_root, off=True)

        answer = self.checkup(self.owner)

        self.assertEqual(
            {username: cell["cell"] for username, cell in self.cells(answer, on_competitors).items()},
            {"owner": "reached", "marta": "not_included", "rosa": "not_seeing", "tomas": "not_seeing"},
        )
        self.assertEqual(
            {username: cell["cell"] for username, cell in self.cells(answer, on_root).items()},
            {"owner": "reached", "marta": "reached", "rosa": "reached", "tomas": "turned_off"},
        )

    def test_the_own_row_is_the_askers_alone_and_reads_only_their_devices(self):
        self.rule(self.root, phone=True)
        self.report(self.rosa, "rosa-iphone", "ios", push="abcd01", name="Rosa's iPhone")
        self.report(self.tomas, "tomas-pixel", "android", push="fcm:tomas-pixel", name="Tomas's Pixel")
        self.checkup(self.rosa, own=1)

        answer, cost = self.measure(lambda: self.checkup(self.rosa, own=1))

        self.assertEqual([row["username"] for row in answer["people"]], ["rosa"])
        devices_read = [command for command in cost.mongo if '"notification_devices"' in command]
        self.assertEqual(len(devices_read), 1)
        self.assertIn('"$in": [%s]' % self.rosa.pk, devices_read[0])

    def test_the_checkup_costs_the_same_for_a_bigger_team_whole_or_own_row(self):
        self.rule(self.root, phone=True, email=True)
        self.rule(self.rival, audience="chosen", people=[self.marta], browser=True)
        self.report(self.rosa, "rosa-iphone", "ios", push="abcd01", name="Rosa's iPhone")
        self.checkup(self.owner)
        four = [self.measure(lambda: self.checkup(user, **params))[1] for user, params in self.askers()]

        self.join_more(*JOINING)
        self.checkup(self.owner)
        seven = [self.measure(lambda: self.checkup(user, **params))[1] for user, params in self.askers()]

        self.assertEqual(len(self.checkup(self.owner)["people"]), 7)
        self.assertEqual([cost.counts() for cost in four], [cost.counts() for cost in seven])

    def askers(self):
        return [(self.owner, {}), (self.marta, {}), (self.rosa, {"own": 1})]

    def test_an_account_with_no_seat_pays_only_its_seat_lookup_at_the_checkup_and_the_tests(self):
        self.rule(self.root, phone=True)
        tab = self.measure(lambda: self.get(self.solo, "notifications", team_id=self.team.pk))[1]

        costs = {
            "checkup": self.measure(
                lambda: self.get(self.solo, "notifications/checkup", team_id=self.team.pk)
            ),
            "send": self.measure(
                lambda: self.post(self.solo, "notifications/test", team_id=self.team.pk, everyone=1)
            ),
            "results": self.measure(
                lambda: self.get(self.solo, "notifications/test", team_id=self.team.pk, test_id=1)
            ),
        }

        for name, (answer, cost) in costs.items():
            self.assertEqual(answer["reason"], "not_found", name)
            self.assertEqual((cost.sql, cost.redis, cost.mongo), (tab.sql, tab.redis, tab.mongo), name)

    def test_a_lapsed_team_has_no_checkup(self):
        Team.objects.filter(pk=self.team.pk).update(status=Team.STATUS_INACTIVE)

        answer = self.get(self.owner, "notifications/checkup", team_id=self.team.pk)

        self.assertEqual(answer["reason"], "notifications_paused")
