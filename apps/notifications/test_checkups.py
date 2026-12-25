"""Test notifications and their acknowledgements (apps/notifications/checkups.py), through POST /notifications/test,
POST /notifications/test_ack and GET /notifications/test/<test_id> (views.py), to devices reported through POST
/notifications/device.

Ways this can fail, listed before the code:
- an acknowledgement is taken with a forged ack, or with another device's;
- an ack of one test acknowledges another;
- an expired ack is taken;
- a second acknowledgement changes the first's date or what it said;
- a stranger reads a test, or learns that it exists;
- a person starts tests faster than one every 5 minutes, or one is started by another site's page;
- a test reaches a device of another account;
- a device without a push destination (an F-Droid build) reads as not received instead of skipped;
- a push the push service refused is recorded accepted;
- the test email is counted against the day's notification emails, or sent twice in an hour, or not sent to an
  account with no device;
- the test email's "I got it" is recorded by opening its link, as a mail scanner does, or by a link not its own, or
  changes the person's health;
- a push does not name its device, or its ack does not acknowledge it, or does not say where to post it;
- one delivery's failure stops the others, or a task run again after one that died repeats a delivery or skips one;
- a test's counters are the dev server's own keys, or a test email changes a counter already there;
- a send that was refused is recorded as sent, or a send is recorded on another device or another account's;
- health reads ok for a denied permission, a gone token or a stale report, or gives a problem no reason;
- health reads ok for an account not seen in 90 days, or from a send or acknowledgement older than 7 days, or from an
  acknowledgement of a push the device did not show;
- one working device does not decide its channel;
- email reads a problem before the person's own day's limit, from what their team sent, or ok at it;
- a failed write of what a send did stops the send's other channels or its sent marks;
- a delivery's failure writes its message, which may hold an address, to the log;
- a new token or subscription inherits the records of the one it replaced;
- a failure of APNs itself drops a token, or reads as a token that is gone;
- an APNs client that cannot be built stops a story's other channels, or drops the tokens;
- a token or key is in the answer, or another person's health is answered."""

import datetime
import json as std_json
import re
import smtplib
import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pymongo
import redis
import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core import mail
from django.core.mail.backends.locmem import EmailBackend
from django.test import Client, TestCase
from django.test.utils import override_settings
from pyapns_client import (
    APNSServerException,
    IOSPayload,
    IOSPayloadAlert,
    UnregisteredException,
)
from pymongo.errors import AutoReconnect

from apps.notifications import checkups, devices
from apps.notifications import models as notification_models
from apps.notifications.models import (
    MNotificationDevice,
    MNotificationTest,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.notifications.tasks import SendTestNotification
from apps.notifications.test_devices import WEB_PUSH_ON, subscription
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed
from apps.team.models import Team, TeamMember
from utils import json_functions as json

FEED_ID = 990000123


class Test_NotificationCheckups(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user(username="checkana", password="testpass", email="ana@example.com")
        self.ben = User.objects.create_user(username="checkben", password="testpass", email="ben@example.com")
        Profile.objects.filter(user__in=[self.ana, self.ben]).update(last_seen_on=datetime.datetime.now())
        self.r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        # test_checkups.py: these accounts' ids are ordinary ones that the dev server and other checkouts' runs share
        # this Redis with, so every key the code under test counts in is one of the test's own.
        prefix = "test:%s:" % uuid.uuid4().hex
        self.emails_sent_key = prefix + "emails_sent"
        self.patch(checkups, "START_KEY", new=prefix + "notify_test_started:%s")
        self.patch(checkups, "EMAIL_KEY", new=prefix + "notify_test_email:%s")
        self.patch(notification_models, "emails_sent_key", return_value=self.emails_sent_key)
        self.test_keys = [
            prefix + key % user.pk
            for user in (self.ana, self.ben)
            for key in ("notify_test_started:%s", "notify_test_email:%s")
        ]
        self.addCleanup(lambda: self.r.delete(*self.test_keys))
        self.addCleanup(lambda: self.statistics.delete(self.emails_sent_key))
        self.addCleanup(lambda: MNotificationDevice.objects(user_id__in=[self.ana.pk, self.ben.pk]).delete())
        self.addCleanup(lambda: MNotificationTest.objects(recipient__in=[self.ana.pk, self.ben.pk]).delete())
        self.patch(SendTestNotification, "delay", side_effect=SendTestNotification)
        self.patch(devices, "validate_public_url", side_effect=lambda url: url)

        self.pushes = []
        self.apns_refusals = set()
        # test_checkups.py: tokens whose push fails at APNs itself, as in an outage.
        self.apns_failures = set()
        self.fcm_refusals = set()
        # test_checkups.py: while set, the APNs client cannot be built, as with a key file that cannot be read.
        self.apns_broken = False
        test = self

        class FakeAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                if test.apns_broken:
                    raise RuntimeError("the APNs key could not be read")

            def push(self, notification, device_token):
                if device_token in test.apns_refusals:
                    raise UnregisteredException(410, "apns-id", int(time.time() * 1000))
                if device_token in test.apns_failures:
                    raise APNSServerException(503, "apns-id")
                test.pushes.append((device_token, notification.payload.to_dict()))

            def close(self):
                pass

        def fcm_post(url, json, timeout):
            message = json["message"]
            if message["token"] in test.fcm_refusals:
                response = requests.Response()
                response.status_code = 404
                response._content = std_json_error("UNREGISTERED")
                return response
            test.pushes.append((message["token"], message["data"]))
            return SimpleNamespace(status_code=200)

        self.patch(notification_models, "APNSClient", new=FakeAPNSClient)
        self.patch(notification_models, "fcm_session", return_value=SimpleNamespace(post=fcm_post))
        fcm_settings = override_settings(FCM_SERVICE_ACCOUNT_INFO={"project_id": "newsblur-test"})
        fcm_settings.enable()
        self.addCleanup(fcm_settings.disable)

    def patch(self, target, attribute, **kwargs):
        patcher = patch.object(target, attribute, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def client_for(self, user):
        client = Client(raise_request_exception=False)
        if user:
            client.force_login(user)
        return client

    def report(self, user, device_id, platform, push=""):
        response = self.client_for(user).post(
            "/notifications/device",
            {"device_id": device_id, "platform": platform, "permission": "allowed", "push": push},
        )
        self.assertEqual(json.decode(response.content)["code"], 1)

    def start(self, user, expect=200, **headers):
        response = self.client_for(user).post("/notifications/test", **headers)
        self.assertEqual(response.status_code, expect)
        return json.decode(response.content) if expect == 200 else None

    def ack(self, test_id, device_id, ack, shown="true"):
        response = self.client_for(None).post(
            "/notifications/test_ack",
            {"test_id": test_id, "device_id": device_id, "ack": ack, "shown": shown},
        )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def status(self, user, test_id):
        return json.decode(self.client_for(user).get("/notifications/test/%s" % test_id).content)

    def outcomes(self, user, test_id):
        """{device_id, or "email": outcome} of a test, as its sender reads it."""
        deliveries = self.status(user, test_id)["test"]["deliveries"]
        return {delivery["device_id"] or delivery["channel"]: delivery["outcome"] for delivery in deliveries}

    def ack_sent_to(self, token):
        """The ack the push to this token carried, from an iOS payload or an Android message."""
        payload = next(payload for pushed, payload in self.pushes if pushed == token)
        return payload["ack"]

    def two_phones(self, user, prefix):
        self.report(user, "%s-iphone" % prefix, "ios", push="abcd%s" % ("01" if prefix == "ana" else "02"))
        self.report(user, "%s-pixel" % prefix, "android", push="fcm:%s-pixel" % prefix)

    def test_each_push_names_its_device_and_carries_an_ack_that_acknowledges_it(self):
        self.two_phones(self.ana, "ana")

        test_id = self.start(self.ana)["test_id"]

        iphone = dict(self.pushes)["abcd01"]
        self.assertEqual(
            {key: iphone[key] for key in ("type", "test_id", "device_id")},
            {"type": "test", "test_id": test_id, "device_id": "ana-iphone"},
        )
        self.assertEqual(
            (iphone["aps"]["alert"]["title"], iphone["aps"]["mutable-content"]), ("Test notification", 1)
        )
        pixel = dict(self.pushes)["fcm:ana-pixel"]
        self.assertEqual(
            {key: pixel[key] for key in ("type", "test_id", "device_id", "user_id")},
            {"type": "test", "test_id": test_id, "device_id": "ana-pixel", "user_id": str(self.ana.pk)},
        )
        self.assertEqual(self.ack(test_id, "ana-iphone", iphone["ack"])["code"], 1)
        delivery = next(
            delivery
            for delivery in self.status(self.ana, test_id)["test"]["deliveries"]
            if delivery["device_id"] == "ana-iphone"
        )
        self.assertEqual(delivery["shown"], True)
        self.assertIsNotNone(delivery["acked_date"])
        self.assertIsNotNone(MNotificationDevice.objects.get(device_id="ana-iphone").last_ack_date)

    def test_a_forged_ack_or_another_devices_ack_is_refused(self):
        self.two_phones(self.ana, "ana")
        test_id = self.start(self.ana)["test_id"]
        iphone_ack = self.ack_sent_to("abcd01")

        refused = [
            self.ack(test_id, "ana-pixel", iphone_ack)["reason"],
            self.ack(test_id, "ana-pixel", iphone_ack[:-2] + "xx")["reason"],
            self.ack(test_id, "ana-pixel", "not an ack")["reason"],
        ]

        self.assertEqual(refused, ["bad_ack"] * 3)
        acked = [delivery["acked_date"] for delivery in self.status(self.ana, test_id)["test"]["deliveries"]]
        self.assertEqual(acked, [None] * len(acked))

    def test_an_ack_of_one_test_acknowledges_no_other(self):
        self.two_phones(self.ana, "ana")
        first = self.start(self.ana)["test_id"]
        first_ack = self.ack_sent_to("abcd01")
        second = checkups.send_test(self.ana, self.ana)

        self.assertEqual(self.ack(second, "ana-iphone", first_ack)["reason"], "bad_ack")
        self.assertIsNone(self.status(self.ana, second)["test"]["deliveries"][0]["acked_date"])

    def test_an_expired_ack_is_refused(self):
        self.two_phones(self.ana, "ana")
        test_id = self.start(self.ana)["test_id"]
        ack = self.ack_sent_to("abcd01")

        with patch("django.core.signing.time.time", return_value=time.time() + checkups.TEST_SECONDS + 60):
            answer = self.ack(test_id, "ana-iphone", ack)

        self.assertEqual(answer["reason"], "expired")

    def test_a_second_acknowledgement_changes_nothing_and_is_still_taken(self):
        self.two_phones(self.ana, "ana")
        test_id = self.start(self.ana)["test_id"]
        ack = self.ack_sent_to("fcm:ana-pixel")
        self.ack(test_id, "ana-pixel", ack, shown="true")
        tests = MNotificationTest._get_collection()
        first = tests.find_one({"recipient": self.ana.pk})["deliveries"]

        self.assertEqual(self.ack(test_id, "ana-pixel", ack, shown="false")["code"], 1)

        self.assertEqual(tests.find_one({"recipient": self.ana.pk})["deliveries"], first)

    def test_a_stranger_reads_a_test_as_one_that_does_not_exist(self):
        self.two_phones(self.ana, "ana")
        test_id = self.start(self.ana)["test_id"]

        strangers = self.status(self.ben, test_id)

        self.assertEqual(strangers, self.status(self.ben, "5f0000000000000000000000"))
        self.assertEqual(strangers["reason"], "unknown_test")
        self.assertEqual(self.status(self.ana, test_id)["code"], 1)

    def test_a_person_starts_at_most_one_test_every_5_minutes(self):
        self.two_phones(self.ana, "ana")

        answers = [self.start(self.ana), self.start(self.ana)]
        self.two_minutes_later(self.ana)
        answers.append(self.start(self.ana))

        self.assertEqual([answer["code"] for answer in answers], [1, -1, -1])
        self.assertEqual([answer.get("reason") for answer in answers[1:]], ["too_soon", "too_soon"])
        self.assertEqual(MNotificationTest.objects(recipient=self.ana.pk).count(), 1)

    def two_minutes_later(self, user):
        """The person's clock of tests as it stands two minutes on (checkups.py START_KEY)."""
        key = checkups.START_KEY % user.pk
        left = self.r.ttl(key) - 120
        if left > 0:
            self.r.expire(key, left)
        else:
            self.r.delete(key)

    def test_a_test_emails_link_records_that_it_arrived_only_when_its_button_is_pressed(self):
        self.two_phones(self.ana, "ana")
        test_id = self.start(self.ana)["test_id"]
        path = re.search(r"https://[^/]+(/notifications/test_email/\S+)", mail.outbox[0].body).group(1)
        health = self.client_for(self.ana).get("/notifications/health").content

        opened = self.client_for(None).get(path)
        email_after_opening = self.email_delivery(test_id)
        pressed = self.client_for(None).post(path)
        tampered = self.client_for(None).post(path[:-2] + "xx")

        self.assertEqual((opened.status_code, pressed.status_code, tampered.status_code), (200, 200, 200))
        self.assertIn(b"I got it", opened.content)
        self.assertIsNone(email_after_opening["acked_date"])
        self.assertIsNotNone(self.email_delivery(test_id)["acked_date"])
        self.assertIn(b"Send a new test notification to try again.", tampered.content)
        self.assertEqual(self.client_for(self.ana).get("/notifications/health").content, health)

    def email_delivery(self, test_id):
        deliveries = self.status(self.ana, test_id)["test"]["deliveries"]
        return next(delivery for delivery in deliveries if delivery["channel"] == "email")

    def test_a_test_started_from_another_sites_page_is_refused(self):
        self.two_phones(self.ana, "ana")

        self.start(self.ana, expect=403, HTTP_ORIGIN="https://elsewhere.example")

        self.assertEqual((MNotificationTest.objects(recipient=self.ana.pk).count(), self.pushes), (0, []))

    def test_a_test_reaches_only_the_recipients_own_devices(self):
        self.two_phones(self.ana, "ana")
        self.two_phones(self.ben, "ben")

        test_id = self.start(self.ana)["test_id"]

        self.assertEqual(sorted(token for token, _ in self.pushes), ["abcd01", "fcm:ana-pixel"])
        self.assertEqual(sorted(self.outcomes(self.ana, test_id)), ["ana-iphone", "ana-pixel", "email"])

    def test_a_device_without_push_or_a_browser_is_recorded_skipped(self):
        self.report(self.ana, "ana-fdroid", "android")
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome", "web", push=subscription())

        test_id = self.start(self.ana)["test_id"]

        self.assertEqual(
            self.outcomes(self.ana, test_id),
            {
                "ana-fdroid": "skipped:no_push",
                "ana-chrome": "skipped:web_push_unavailable",
                "email": "accepted",
            },
        )

    def test_a_push_the_push_service_refused_is_recorded_refused(self):
        self.two_phones(self.ana, "ana")
        self.apns_refusals.add("abcd01")
        self.fcm_refusals.add("fcm:ana-pixel")

        test_id = self.start(self.ana)["test_id"]

        self.assertEqual(
            self.outcomes(self.ana, test_id),
            {"ana-iphone": "refused:unregistered", "ana-pixel": "refused:unregistered", "email": "accepted"},
        )

    def test_the_test_email_goes_once_an_hour_and_outside_the_days_email_limit(self):
        self.statistics.hset(self.emails_sent_key, self.ana.pk, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER)

        first = self.start(self.ana)["test_id"]
        second = checkups.send_test(self.ana, self.ana)

        self.assertEqual(
            (self.outcomes(self.ana, first), self.outcomes(self.ana, second)),
            ({"email": "accepted"}, {"email": "skipped:limit"}),
        )
        self.assertEqual([message.subject for message in mail.outbox], ["Test notification from NewsBlur"])
        self.assertEqual(
            int(self.statistics.hget(self.emails_sent_key, self.ana.pk)),
            settings.MAX_EMAILS_SENT_PER_DAY_PER_USER,
        )

    def test_each_delivery_is_tried_on_its_own_and_a_failure_is_recorded_on_it(self):
        self.two_phones(self.ana, "ana")
        self.apns_broken = True

        test_id = self.start(self.ana)["test_id"]

        self.assertEqual(
            self.outcomes(self.ana, test_id),
            {"ana-iphone": "refused:error", "ana-pixel": "accepted", "email": "accepted"},
        )
        self.assertEqual(len(mail.outbox), 1)

    def test_a_test_run_again_after_its_task_died_sends_only_what_was_never_tried(self):
        self.two_phones(self.ana, "ana")
        record = checkups._record

        def dying_after_the_first(*args):
            # test_checkups.py: the worker stops right after the first delivery is recorded, and only once.
            record(*args)
            checkups._record = record
            raise SystemExit("worker stopped")

        self.patch(checkups, "_record", new=dying_after_the_first)
        with self.assertRaises(SystemExit):
            self.start(self.ana)
        test_id = str(MNotificationTest.objects.get(recipient=self.ana.pk).id)

        SendTestNotification(test_id)

        self.assertEqual(sorted(token for token, _ in self.pushes), ["abcd01", "fcm:ana-pixel"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            self.outcomes(self.ana, test_id),
            {"ana-iphone": "accepted", "ana-pixel": "accepted", "email": "accepted"},
        )

    def test_every_test_push_says_where_to_acknowledge_it(self):
        self.two_phones(self.ana, "ana")
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome", "web", push=subscription())
        web_payloads = []
        self.patch(
            checkups.web_push,
            "send",
            side_effect=lambda device, payload: web_payloads.append(payload) or "accepted",
        )

        test_id = self.start(self.ana)["test_id"]

        here = "https://%s/notifications/test_ack" % Site.objects.get_current().domain
        payloads = dict(self.pushes)
        self.assertEqual(
            [payloads["abcd01"]["ack_url"], payloads["fcm:ana-pixel"]["ack_url"], web_payloads[0]["ack_url"]],
            [here] * 3,
        )
        self.assertEqual(self.ack(test_id, "ana-iphone", payloads["abcd01"]["ack"])["code"], 1)

    def sender(self, user):
        return MUserFeedNotification(user_id=user.pk, feed_id=1, is_ios=True, is_android=True)

    def send_to_tokens(self, user):
        """A story's pushes, as send_ios and send_android send them, to every token on the account's sender lists."""
        sender = self.sender(user)
        sender.send_apns(user, IOSPayload(alert=IOSPayloadAlert(title="Site", body="Story")), "test push")
        sender.send_fcm(user, {"story_hash": "1:abcdef", "user_id": str(user.pk)}, "test push")

    def register_the_old_way(self, user, apns_token=None, android_tokens=()):
        if apns_token:
            self.client_for(user).post("/notifications/apns_token/", {"apns_token": apns_token})
        for token in android_tokens:
            self.client_for(user).post("/notifications/android_token/", {"token": token})

    def device(self, device_id):
        return MNotificationDevice._get_collection().find_one({"device_id": device_id})

    def test_a_send_records_on_each_device_whether_its_push_service_took_it(self):
        self.two_phones(self.ana, "ana")
        self.report(self.ana, "ana-old-pixel", "android", push="fcm:ana-old-pixel")
        self.register_the_old_way(self.ana, "ABCD01", ["fcm:ana-pixel", "fcm:ana-old-pixel"])
        self.fcm_refusals.add("fcm:ana-old-pixel")

        self.send_to_tokens(self.ana)

        self.assertIsNotNone(self.device("ana-iphone").get("last_sent_date"))
        self.assertIsNotNone(self.device("ana-pixel").get("last_sent_date"))
        old = self.device("ana-old-pixel")
        self.assertEqual((old.get("last_sent_date"), old["last_failure"]["reason"]), (None, "unregistered"))

    def test_a_send_is_recorded_only_on_this_accounts_device_that_holds_the_token(self):
        self.report(self.ben, "ben-pixel", "android", push="fcm:shared-pixel")
        self.report(self.ana, "ana-pixel", "android", push="fcm:ana-pixel")
        # test_checkups.py: ana's list still names the phone ben reports as now, registered the way that cleans nobody.
        self.register_the_old_way(self.ana, android_tokens=["fcm:shared-pixel"])

        self.send_to_tokens(self.ana)

        self.assertNotIn("last_sent_date", self.device("ben-pixel"))
        self.assertNotIn("last_sent_date", self.device("ana-pixel"))

    def a_story(self):
        """A new story of a site, with its claims and marks for these accounts deleted after the test."""
        story_hash = "%s:%s" % (FEED_ID, uuid.uuid4().hex[:6])
        keys = [
            MUserClassifierNotification.story_sent_key(user.pk, story_hash, channel)
            for user in (self.ana, self.ben)
            for channel in ("email", "web", "ios", "android")
        ]
        self.addCleanup(lambda: self.r.delete(*keys))
        return {
            "story_hash": story_hash,
            "story_feed_id": FEED_ID,
            "story_title": "Storm watch",
            "story_content": "<p>Wind from the west all night.</p>",
            "story_permalink": "https://weather.example/storm",
            "image_urls": [],
            "story_date": datetime.datetime.now(),
        }

    def own_site(self, user):
        """The account's subscription to a site of its own, as the senders take it."""
        feed = Feed(
            pk=FEED_ID,
            feed_title="Weather",
            feed_address="https://weather.example/feed",
            feed_link="https://weather.example/",
        )
        return UserSubscription(user=user, feed=feed)

    def test_a_failed_record_of_a_send_stops_nothing_and_the_story_is_marked_sent(self):
        self.two_phones(self.ana, "ana")
        self.register_the_old_way(self.ana, "ABCD01", ["fcm:ana-pixel"])
        story = self.a_story()
        sender = MUserFeedNotification(
            user_id=self.ana.pk, feed_id=FEED_ID, is_ios=True, is_android=True, is_email=True
        )
        self.patch(
            pymongo.collection.Collection, "bulk_write", side_effect=AutoReconnect("the database went away")
        )

        self.assertTrue(sender.send_story_now(story, self.own_site(self.ana)))

        self.assertEqual(sorted(token for token, _ in self.pushes), ["ABCD01", "fcm:ana-pixel"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            [
                self.r.get(
                    MUserClassifierNotification.story_sent_key(self.ana.pk, story["story_hash"], channel)
                )
                for channel in ("ios", "android", "email")
            ],
            ["1", "1", "1"],
        )

    def test_an_apns_client_that_cannot_be_built_is_a_refused_send_and_the_story_goes_on(self):
        self.two_phones(self.ana, "ana")
        self.register_the_old_way(self.ana, "ABCD01", ["fcm:ana-pixel"])
        story = self.a_story()
        sender = MUserFeedNotification(
            user_id=self.ana.pk, feed_id=FEED_ID, is_ios=True, is_android=True, is_email=True
        )
        self.apns_broken = True

        self.assertTrue(sender.send_story_now(story, self.own_site(self.ana)))

        self.assertEqual([token for token, _ in self.pushes], ["fcm:ana-pixel"])
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(self.device("ana-iphone")["last_failure"]["reason"], "error")
        self.assertEqual(MUserNotificationTokens.objects.get(user_id=self.ana.pk).ios_tokens, ["ABCD01"])
        self.assertEqual(
            [
                self.r.get(
                    MUserClassifierNotification.story_sent_key(self.ana.pk, story["story_hash"], channel)
                )
                for channel in ("android", "email")
            ],
            ["1", "1"],
        )

    def test_a_failure_of_a_delivery_is_logged_by_its_class_never_its_message(self):
        refused = smtplib.SMTPRecipientsRefused({"ana@example.com": (550, b"5.1.1 mailbox unavailable")})
        self.patch(EmailBackend, "send_messages", side_effect=refused)

        with self.assertLogs("newsblur", level="ERROR") as logs:
            test_id = self.start(self.ana)["test_id"]

        self.assertEqual(self.outcomes(self.ana, test_id), {"email": "refused:error"})
        logged = "\n".join(logs.output)
        self.assertIn("%s failed on email" % test_id, logged)
        self.assertIn("SMTPRecipientsRefused", logged)
        self.assertNotIn("ana@example.com", logged)

    def test_a_new_token_starts_without_the_records_of_the_one_it_replaces(self):
        self.report(self.ana, "ana-pixel", "android", push="fcm:old-pixel")
        self.register_the_old_way(self.ana, android_tokens=["fcm:old-pixel"])
        self.fcm_refusals.add("fcm:old-pixel")
        self.send_to_tokens(self.ana)
        self.report(self.ana, "ana-pixel", "android", push="fcm:old-pixel")
        self.assertEqual(self.channel(self.ana, "android"), ("problem", "push_unregistered"))

        self.report(self.ana, "ana-pixel", "android", push="fcm:new-pixel")

        self.assertEqual(self.channel(self.ana, "android"), ("warning", "nothing_delivered_yet"))
        test_id = self.start(self.ana)["test_id"]
        self.ack(test_id, "ana-pixel", self.ack_sent_to("fcm:new-pixel"))
        self.assertEqual(self.channel(self.ana, "android"), ("ok", None))

    def test_an_apple_failure_keeps_the_token_and_only_a_gone_token_is_dropped(self):
        self.report(self.ana, "ana-iphone", "ios", push="abcd01")
        self.report(self.ana, "ana-ipad", "ios", push="abcd03")
        self.register_the_old_way(self.ana, apns_token="ABCD01")
        self.register_the_old_way(self.ana, apns_token="ABCD03")
        self.apns_failures.add("ABCD01")
        self.apns_refusals.add("ABCD03")

        self.send_to_tokens(self.ana)

        self.assertEqual(
            {
                row["device_id"]: (row["state"], row["reason"], row["last_failure"]["reason"])
                for row in self.health(self.ana)["devices"]
            },
            {
                "ana-iphone": ("warning", "nothing_delivered_yet", "apns_server"),
                "ana-ipad": ("problem", "push_unregistered", "unregistered"),
            },
        )
        self.assertEqual(MUserNotificationTokens.objects.get(user_id=self.ana.pk).ios_tokens, ["ABCD01"])

    def set_device(self, device_id, **fields):
        MNotificationDevice._get_collection().update_one({"device_id": device_id}, {"$set": fields})

    def days_ago(self, days):
        return datetime.datetime.utcnow() - datetime.timedelta(days=days)

    def health(self, user, **params):
        response = self.client_for(user).get("/notifications/health", params)
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)["health"]

    def channel(self, user, channel):
        found = self.health(user)["channels"][channel]
        return found["state"], found["reason"]

    def test_a_denied_permission_a_gone_token_or_a_stale_report_never_reads_ok(self):
        self.two_phones(self.ana, "ana")
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome", "web", push=subscription())
        self.set_device("ana-iphone", permission="denied", last_sent_date=self.days_ago(1))
        self.set_device(
            "ana-pixel",
            last_sent_date=self.days_ago(2),
            last_failure={"date": self.days_ago(1), "reason": "unregistered"},
        )
        self.set_device("ana-chrome", reported_date=self.days_ago(20))

        channels = self.health(self.ana)["channels"]

        self.assertEqual(
            {channel: (found["state"], found["reason"]) for channel, found in channels.items()},
            {
                "ios": ("problem", "permission_denied"),
                "android": ("problem", "push_unregistered"),
                "web": ("warning", "not_reported_since"),
                "email": ("ok", None),
            },
        )
        self.assertTrue(channels["web"]["as_of"].startswith(self.days_ago(20).strftime("%Y-%m-%d")))

    def test_an_account_not_seen_in_90_days_is_a_problem_on_every_channel(self):
        self.two_phones(self.ana, "ana")
        self.set_device("ana-iphone", last_sent_date=self.days_ago(1))
        Profile.objects.filter(user=self.ana).update(
            last_seen_on=datetime.datetime.now() - datetime.timedelta(days=100)
        )

        channels = self.health(self.ana)["channels"]

        self.assertEqual(sorted(channels), ["android", "email", "ios", "web"])
        self.assertEqual(
            {(found["state"], found["reason"]) for found in channels.values()},
            {("problem", "not_seen_90_days")},
        )

    def test_ok_needs_a_send_or_an_acknowledgement_within_seven_days(self):
        self.report(self.ana, "ana-iphone", "ios", push="abcd01")
        self.set_device("ana-iphone", last_sent_date=self.days_ago(8))
        self.assertEqual(self.channel(self.ana, "ios"), ("warning", "nothing_delivered_yet"))

        self.set_device("ana-iphone", last_ack_date=self.days_ago(2))

        self.assertEqual(self.channel(self.ana, "ios"), ("ok", None))

    def test_an_acknowledgement_of_a_push_not_shown_never_reads_ok(self):
        self.report(self.ana, "ana-pixel", "android", push="fcm:ana-pixel")
        test_id = self.start(self.ana)["test_id"]

        self.ack(test_id, "ana-pixel", self.ack_sent_to("fcm:ana-pixel"), shown="false")

        self.assertEqual(self.channel(self.ana, "android"), ("warning", "nothing_delivered_yet"))

    def test_one_working_device_decides_its_channel_and_each_shows_its_own(self):
        self.report(self.ana, "ana-iphone", "ios", push="abcd01")
        self.report(self.ana, "ana-ipad", "ios", push="abcd03")
        self.set_device("ana-iphone", last_sent_date=self.days_ago(1))
        self.set_device("ana-ipad", permission="denied")

        health = self.health(self.ana)

        self.assertEqual(
            (health["channels"]["ios"]["state"], health["channels"]["ios"]["reason"]), ("ok", None)
        )
        self.assertEqual(
            {row["device_id"]: (row["state"], row["reason"]) for row in health["devices"]},
            {"ana-iphone": ("ok", None), "ana-ipad": ("problem", "permission_denied")},
        )

    def test_email_is_a_problem_only_at_the_persons_own_limit_whatever_their_team_sent(self):
        team = Team.objects.create(name="Newsroom", slug="newsroom-%s" % uuid.uuid4().hex[:8], owner=self.ana)
        TeamMember.objects.create(team=team, user=self.ana, role=TeamMember.ROLE_OWNER)
        TeamMember.objects.create(team=team, user=self.ben)
        # test_checkups.py: ben has had all of his notification emails today, and ana one short of hers.
        self.statistics.hset(self.emails_sent_key, self.ben.pk, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER)
        self.statistics.hset(self.emails_sent_key, self.ana.pk, settings.MAX_EMAILS_SENT_PER_DAY_PER_USER - 1)
        self.assertEqual(self.channel(self.ana, "email"), ("ok", None))

        self.statistics.hincrby(self.emails_sent_key, self.ana.pk, 1)

        self.assertEqual(
            self.health(self.ana)["channels"]["email"],
            {"state": "problem", "reason": "email_limit_reached", "as_of": None},
        )

    def test_the_health_answer_carries_no_token_or_key(self):
        self.two_phones(self.ana, "ana")
        browser = subscription()
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome", "web", push=browser)

        answer = self.client_for(self.ana).get("/notifications/health").content.decode()

        secrets = ["abcd01", "fcm:ana-pixel"] + list(std_json.loads(browser)["keys"].values())
        secrets.append(std_json.loads(browser)["endpoint"])
        self.assertEqual([secret for secret in secrets if secret in answer], [])
        self.assertEqual(len(json.decode(answer)["health"]["devices"]), 3)

    def test_a_person_is_answered_only_their_own_health(self):
        self.two_phones(self.ana, "ana")

        bens = self.health(self.ben, user_id=self.ana.pk)

        self.assertEqual((bens["devices"], bens["channels"]["ios"]["reason"]), ([], "no_device"))


def std_json_error(code):
    """test_checkups.py: FCM's error body for a refused message, as models.py fcm_error_code reads it."""
    return json.encode(
        {
            "error": {
                "code": 404,
                "status": "NOT_FOUND",
                "details": [
                    {"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError", "errorCode": code}
                ],
            }
        }
    ).encode("utf-8")
