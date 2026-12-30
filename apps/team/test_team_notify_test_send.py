"""Test notifications between teammates, POST and GET /team/notifications/test (apps/team/notify_test_send.py), sent
on Harbor Dispatch to devices reported through POST /notifications/device, with every push service stood in for and
each recipient's test delivered in place.

Ways this can fail, listed before the code (design 2's 11e and 5.3, the reconcile's S6 row and the brief):
- a sender sends a second test within 5 minutes, or a person's own test and a test to teammates keep two clocks;
- a test reaches someone who has had 5 this hour, from anyone; a test to several people is refused outright when only
  one of them is at the limit; or someone skipped at their limit is counted as having received it;
- the team sends a 21st test in a day;
- two requests at once both pass a limit;
- a refused test uses up the sender's 5 minutes or the team's day;
- a test reaches someone who holds no seat now, or does not say who sent it;
- an ack for one test or device counts for another, or tells anyone but the sender, or tells them twice;
- a team test's ack costs a device more than its own test's did, beyond the one message to the sender;
- an active teammate misses each channel outcome or device name on a team test, someone reads a teammate's
  step 10 test, or an outsider or another team reads the team's test;
- the results read each recipient's test with a query of its own;
- a test email's "I got it" is not shown to the sender."""

import datetime
import json as stdlib_json
import re

from django.test import TestCase, TransactionTestCase

from apps.notifications import checkups
from apps.notifications.models import MNotificationTest
from apps.team.models import TeamActivity, TeamNotificationTest
from apps.team.test_team_notify_checkup import NotifyCheckupMixin
from utils import json_functions as json

# apps/team/test_team_notify_test_send.py: the second half of apps/team/test_team_notify_checkup.py's thousand of ids,
# whose cleanup removes what these tests leave under them.
NOTIFY_TEST_SEND_IDS = (("auth_user", 951500), ("feeds", 994011500), ("team_team", 951500))


class TeamTestsMixin(NotifyCheckupMixin):
    """apps/team/test_team_notify_test_send.py: Harbor Dispatch as NotifyCheckupMixin has it, everyone with one phone
    reported."""

    first_ids = NOTIFY_TEST_SEND_IDS

    def setUp(self):
        super().setUp()
        self.phones = {
            "owner": ("owner-iphone", "ios", "abcd04"),
            "marta": ("marta-pixel", "android", "fcm:marta-pixel"),
            "rosa": ("rosa-iphone", "ios", "abcd01"),
            "tomas": ("tomas-iphone", "ios", "abcd02"),
        }
        for user in (self.owner, self.marta, self.rosa, self.tomas):
            device_id, platform, token = self.phones[user.username]
            self.report(user, device_id, platform, push=token, name="%s's phone" % user.username.title())

    def send(self, user, **data):
        return self.post(user, "notifications/test", team_id=self.team.pk, **data)

    def results(self, user, test_id):
        return self.get(user, "notifications/test", team_id=self.team.pk, test_id=test_id)

    def earlier_tests(self, ages, recipients, sender=None):
        """Tests the team sent before, one for each age (a timedelta ago), each to these people."""
        now = datetime.datetime.now()
        return [
            TeamNotificationTest.objects.create(
                team=self.team,
                sender=sender or self.owner,
                recipient_ids=[person.pk for person in recipients],
                created_date=now - age,
            ).pk
            for age in ages
        ]

    def recipient_test(self, user):
        return MNotificationTest._get_collection().find_one(
            {"recipient": user.pk}, sort=[("created_date", -1)]
        )

    def pushed_to(self, user):
        token = self.phones[user.username][2]
        return [payload for pushed, payload in self.test_pushes if pushed == token]

    def ack(self, test_id, device_id, ack):
        response = self.client_for(None).post(
            "/notifications/test_ack",
            {"test_id": test_id, "device_id": device_id, "ack": ack, "shown": "true"},
        )
        return json.decode(response.content)

    def seconds_until(self, date):
        return (
            datetime.datetime.strptime(date, checkups.DATE_FORMAT) - datetime.datetime.utcnow()
        ).total_seconds()

    def started_clock(self, user):
        return self.r.exists(checkups.START_KEY % user.pk)


class Test_TeamNotificationTests(TeamTestsMixin, TestCase):
    def test_a_sender_keeps_one_clock_of_5_minutes_for_their_own_tests_and_tests_to_teammates(self):
        to_tomas = self.send(self.rosa, user_ids=[self.tomas.pk])
        rosas_own = json.decode(self.client_for(self.rosa).post("/notifications/test").content)
        martas_own = json.decode(self.client_for(self.marta).post("/notifications/test").content)
        martas_to_tomas = self.send(self.marta, user_ids=[self.tomas.pk])

        self.assertEqual((to_tomas["code"], martas_own["code"]), (1, 1))
        self.assertEqual(
            (rosas_own.get("reason"), martas_to_tomas.get("reason")), ("too_soon", "test_too_soon")
        )
        self.assertTrue(4 * 60 < self.seconds_until(martas_to_tomas["retry_date"]) <= 5 * 60)

    def test_someone_at_5_tests_this_hour_is_skipped_from_a_test_to_several_and_a_test_to_them_alone_is_refused(
        self,
    ):
        minutes = datetime.timedelta(minutes=1)
        self.earlier_tests(
            [50 * minutes, 40 * minutes, 30 * minutes, 20 * minutes, 10 * minutes], [self.rosa]
        )

        to_both = self.send(self.marta, user_ids=[self.rosa.pk, self.tomas.pk])
        to_rosa = self.send(self.owner, user_ids=[self.rosa.pk])

        self.assertEqual(to_both["sent"], [{"user_id": self.tomas.pk, "username": "tomas"}])
        self.assertEqual(
            [(skip["username"], skip["reason"]) for skip in to_both["skipped"]],
            [("rosa", "test_recipient_limit")],
        )
        self.assertTrue(9 * 60 < self.seconds_until(to_both["skipped"][0]["retry_date"]) <= 10 * 60)
        self.assertEqual(
            TeamNotificationTest.objects.get(pk=to_both["test_id"]).recipient_ids, [self.tomas.pk]
        )
        self.assertEqual(self.pushed_to(self.rosa), [])
        self.assertEqual(
            (to_rosa.get("reason"), to_rosa.get("message")),
            ("test_recipient_limit", "rosa has had 5 test notifications in the last hour."),
        )
        self.assertFalse(self.started_clock(self.owner))

    def test_the_team_sends_at_most_20_tests_in_a_day(self):
        hours = [datetime.timedelta(hours=2 + number) for number in range(20)]
        self.earlier_tests(hours, [self.tomas])

        refused = self.send(self.rosa, user_ids=[self.tomas.pk])

        self.assertEqual(refused.get("reason"), "test_limit")
        # test_team_notify_test_send.py: the oldest of the 20, sent 21 hours ago, leaves the day 3 hours from now.
        self.assertTrue(3 * 60 * 60 - 60 < self.seconds_until(refused["retry_date"]) <= 3 * 60 * 60)
        self.assertEqual(TeamNotificationTest.objects.filter(team=self.team).count(), 20)

    def test_a_refused_test_uses_up_neither_the_senders_5_minutes_nor_the_teams_day(self):
        earlier = self.earlier_tests(
            [datetime.timedelta(hours=2 + number) for number in range(20)], [self.tomas]
        )
        at_the_limit = self.send(self.rosa, user_ids=[self.tomas.pk])
        TeamNotificationTest.objects.filter(pk__in=earlier[:5]).delete()
        to_a_stranger = self.send(self.rosa, user_ids=[self.solo.pk])

        sent = self.send(self.rosa, user_ids=[self.tomas.pk])

        self.assertEqual(
            (at_the_limit.get("reason"), to_a_stranger.get("reason")), ("test_limit", "not_found")
        )
        self.assertEqual(sent["code"], 1)
        self.assertEqual(TeamNotificationTest.objects.filter(team=self.team).count(), 16)

    def test_a_test_goes_only_to_teammates_holding_a_seat_and_says_who_sent_it(self):
        self.leave(self.tomas)

        to_tomas = self.send(self.owner, user_ids=[self.tomas.pk])
        to_solo = self.send(self.owner, user_ids=[self.solo.pk])
        everyone = self.send(self.owner, everyone=1)

        self.assertEqual((to_tomas.get("reason"), to_solo.get("reason")), ("not_found", "not_found"))
        self.assertEqual([person["username"] for person in everyone["sent"]], ["owner", "marta", "rosa"])
        self.assertEqual(self.pushed_to(self.tomas), [])
        for user in (self.marta, self.rosa):
            said = stdlib_json.dumps(self.pushed_to(user))
            self.assertIn("Sent by owner.", said)
        logged = TeamActivity.objects.get(team=self.team, action="notification_test_sent")
        self.assertEqual(
            (logged.details["everyone"], logged.details["usernames"]), (True, ["owner", "marta", "rosa"])
        )

    def test_an_ack_tells_the_sender_alone_once_and_counts_for_no_other_test_or_device(self):
        answer = self.send(self.owner, user_ids=[self.rosa.pk, self.tomas.pk])
        rosas, tomas = self.recipient_test(self.rosa), self.recipient_test(self.tomas)
        rosas_ack = self.pushed_to(self.rosa)[0]["ack"]
        self.messages.clear()

        acks = [
            self.ack(str(rosas["_id"]), "rosa-iphone", rosas_ack)["code"],
            self.ack(str(tomas["_id"]), "tomas-iphone", rosas_ack).get("reason"),
            self.ack(str(rosas["_id"]), "rosa-iphone", rosas_ack)["code"],
        ]

        self.assertEqual(acks, [1, "bad_ack", 1])
        self.assertEqual(self.messages, [("owner", "team:test:%s" % answer["test_id"])])
        phones = {
            recipient["username"]: recipient["channels"]["phone"]["acked_date"] is not None
            for recipient in self.results(self.owner, answer["test_id"])["test"]["recipients"]
        }
        self.assertEqual(phones, {"rosa": True, "tomas": False})

    def test_every_active_teammate_reads_test_outcomes_with_device_names_and_outsiders_are_refused(self):
        answer = self.send(self.rosa, user_ids=[self.tomas.pk])

        for viewer in (self.rosa, self.marta, self.tomas):
            with self.subTest(viewer=viewer.username):
                seen = self.results(viewer, answer["test_id"])
                self.assertEqual(seen["code"], 1, seen)
                tomas_row = seen["test"]["recipients"][0]
                self.assertEqual(
                    (tomas_row["channels"]["phone"]["outcome"], tomas_row["channels"]["email"]["outcome"]),
                    ("accepted", "accepted"),
                )
                self.assertEqual(
                    [(device["platform"], device["name"]) for device in tomas_row["devices"]],
                    [("ios", "Tomas's phone")],
                )

        self.assertEqual(self.results(self.solo, answer["test_id"]).get("reason"), "not_found")
        other = self.reader("otherowner")
        other_team = self.create_team(other, "Bayport Courier")
        across = self.get(other, "notifications/test", team_id=other_team.pk, test_id=answer["test_id"])
        self.assertEqual(across.get("reason"), "test_not_found")

    def test_a_teammates_test_is_read_at_step_10s_address_by_its_recipient_alone(self):
        self.send(self.rosa, user_ids=[self.tomas.pk])
        test_id = str(self.recipient_test(self.tomas)["_id"])

        as_tomas = self.get_step_10(self.tomas, test_id)
        as_rosa = self.get_step_10(self.rosa, test_id)

        self.assertEqual(as_tomas["code"], 1)
        self.assertEqual(as_rosa.get("reason"), "unknown_test")

    def get_step_10(self, user, test_id):
        return json.decode(self.client_for(user).get("/notifications/test/%s" % test_id).content)

    def test_the_results_read_every_recipients_test_in_one_mongo_query(self):
        answer = self.send(self.owner, everyone=1)

        results, cost = self.measure(lambda: self.results(self.owner, answer["test_id"]))

        self.assertEqual(len(results["test"]["recipients"]), 4)
        self.assertEqual(len([command for command in cost.mongo if '"notification_tests"' in command]), 1)

    def test_a_team_tests_ack_costs_a_device_what_its_own_test_did_beyond_telling_the_sender(self):
        self.client_for(self.rosa).post("/notifications/test")
        own = self.recipient_test(self.rosa)
        own_ack = self.pushed_to(self.rosa)[0]["ack"]
        self.send(self.owner, user_ids=[self.rosa.pk])
        team = self.recipient_test(self.rosa)
        team_ack = self.pushed_to(self.rosa)[1]["ack"]
        self.messages.clear()

        own_cost = self.measure(lambda: self.ack(str(own["_id"]), "rosa-iphone", own_ack))[1]
        own_told = list(self.messages)
        team_cost = self.measure(lambda: self.ack(str(team["_id"]), "rosa-iphone", team_ack))[1]

        def shape(cost):
            return cost.sql, cost.redis, [stdlib_json.loads(command)[:2] for command in cost.mongo]

        self.assertEqual(shape(own_cost), shape(team_cost))
        self.assertEqual((own_told, len(self.messages)), ([], 1))

    def test_a_test_emails_i_got_it_shows_in_the_senders_results_and_tells_them(self):
        answer = self.send(self.marta, user_ids=[self.rosa.pk])
        link = re.search(
            r"https://[^/]+(/notifications/test_email/[^\s\"<]+)", self.mail_to(self.rosa)[0].body
        )
        self.messages.clear()

        self.client_for(None).post(link.group(1))

        email = self.results(self.marta, answer["test_id"])["test"]["recipients"][0]["channels"]["email"]
        self.assertIsNotNone(email["acked_date"])
        self.assertEqual(self.messages, [("marta", "team:test:%s" % answer["test_id"])])


class Test_TeamNotificationTestsAtOnce(TeamTestsMixin, TransactionTestCase):
    def test_two_tests_at_once_cannot_both_pass_the_teams_day(self):
        self.earlier_tests([datetime.timedelta(hours=2 + number) for number in range(19)], [self.tomas])
        client = self.client_for(self.rosa)

        def twentieth():
            self.team.lock()
            self.earlier_tests([datetime.timedelta(hours=1, minutes=30)], [self.tomas], sender=self.marta)

        _, other = self.while_held(
            twentieth,
            lambda: json.decode(
                client.post(
                    "/team/notifications/test", {"team_id": self.team.pk, "user_ids": self.tomas.pk}
                ).content
            ),
        )

        self.assertEqual(other.get("reason"), "test_limit")
        self.assertEqual(TeamNotificationTest.objects.filter(team=self.team).count(), 20)
