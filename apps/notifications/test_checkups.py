"""Test notifications and their acknowledgements (apps/notifications/checkups.py), through POST /notifications/test,
POST /notifications/test_ack and GET /notifications/test/<test_id> (views.py), to devices reported through POST
/notifications/device.

Ways this can fail, listed before the code:
- an acknowledgement is taken with a forged ack, or with another device's;
- an ack of one test acknowledges another;
- an expired ack is taken;
- a second acknowledgement changes the first's date or what it said;
- a stranger reads a test, or learns that it exists;
- a person starts tests faster than one a minute, or one is started by another site's page;
- a test reaches a device of another account;
- a device without a push destination (an F-Droid build) reads as not received instead of skipped;
- a push the push service refused is recorded accepted;
- the test email is counted against the day's notification emails, or sent twice in an hour, or not sent to an
  account with no device;
- a push does not name its device, or its ack does not acknowledge it."""

import datetime
import time
from types import SimpleNamespace
from unittest.mock import patch

import redis
import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, TestCase
from django.test.utils import override_settings
from pyapns_client import UnregisteredException

from apps.notifications import checkups, devices
from apps.notifications import models as notification_models
from apps.notifications.models import MNotificationDevice, MNotificationTest
from apps.notifications.tasks import SendTestNotification
from apps.notifications.test_devices import WEB_PUSH_ON, subscription
from utils import json_functions as json


class Test_NotificationCheckups(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user(username="checkana", password="testpass", email="ana@example.com")
        self.ben = User.objects.create_user(username="checkben", password="testpass", email="ben@example.com")
        self.r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        self.emails_sent_key = "emails_sent:%s" % datetime.datetime.now().strftime("%Y%m%d")
        # test_checkups.py: these accounts' ids are ordinary ones the dev server's share, so the keys go before and
        # after each test.
        self.delete_keys()
        self.addCleanup(self.delete_keys)
        self.addCleanup(lambda: MNotificationDevice.objects(user_id__in=[self.ana.pk, self.ben.pk]).delete())
        self.addCleanup(lambda: MNotificationTest.objects(recipient__in=[self.ana.pk, self.ben.pk]).delete())
        self.patch(SendTestNotification, "delay", side_effect=SendTestNotification)
        self.patch(devices, "validate_public_url", side_effect=lambda url: url)

        self.pushes = []
        self.apns_refusals = set()
        self.fcm_refusals = set()
        test = self

        class FakeAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                if device_token in test.apns_refusals:
                    raise UnregisteredException(410, "apns-id", int(time.time() * 1000))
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

    def delete_keys(self):
        for user in (self.ana, self.ben):
            self.r.delete("notify_test_started:%s" % user.pk, "notify_test_email:%s" % user.pk)
            self.statistics.hdel(self.emails_sent_key, user.pk)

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

    def test_a_person_starts_at_most_one_test_a_minute(self):
        self.two_phones(self.ana, "ana")

        answers = [self.start(self.ana), self.start(self.ana)]

        self.assertEqual([answer["code"] for answer in answers], [1, -1])
        self.assertEqual(answers[1]["reason"], "too_soon")
        self.assertEqual(MNotificationTest.objects(recipient=self.ana.pk).count(), 1)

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
