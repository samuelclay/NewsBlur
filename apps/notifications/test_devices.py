"""The device reports of apps/notifications/devices.py, through POST /notifications/device and POST
/notifications/device/forget (views.py), as the apps and the web send them.

Ways this can fail, listed before the code:
- a device_id is held by two accounts at once;
- a report from one account changes another account's device;
- a bad platform, permission, device_id or token is stored, or a long name or version is stored whole;
- a forget removes another account's device, or says whether a device_id is another account's;
- a report without push leaves a token or subscription it did not name;
- a device that moves to another account still carries the earlier account's token, name or records;
- a malformed Web Push subscription is stored, or any is stored while Web Push is not set up;
- an account holds a twenty first device, or the ceiling drops a device of another account or the one reporting;
- two documents hold one push token;
- an anonymous report is accepted."""

import base64
import datetime
import json as std_json
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.test.utils import override_settings

from apps.notifications.devices import MAX_DEVICES
from apps.notifications.models import MNotificationDevice
from utils import json_functions as json

# test_devices.py: a public key for the server, which is all web_push.available() asks of the settings.
WEB_PUSH_ON = override_settings(WEB_PUSH_VAPID_PUBLIC_KEY="BTestPublicKeyForDeviceReports")


def base64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def browser_key():
    """A p256dh key as a browser makes one: an uncompressed P-256 point, base64url."""
    public_key = ec.generate_private_key(ec.SECP256R1()).public_key()
    return base64url(
        public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )


def subscription(endpoint="https://fcm.googleapis.com/fcm/send/abc123", p256dh=None, auth=None, **more):
    """A browser's PushSubscription.toJSON(), as JSON."""
    keys = {
        "p256dh": browser_key() if p256dh is None else p256dh,
        "auth": base64url(os.urandom(16)) if auth is None else auth,
    }
    return std_json.dumps(dict({"endpoint": endpoint, "keys": keys}, **more))


class Test_NotificationDevices(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user(
            username="deviceana", password="testpass", email="ana@example.com"
        )
        self.ben = User.objects.create_user(
            username="deviceben", password="testpass", email="ben@example.com"
        )
        # test_devices.py: only this module writes the collection, and a report a broken guard stores as the
        # homepage account must not outlive the test either.
        self.addCleanup(lambda: MNotificationDevice.objects.delete())

    def client_for(self, user):
        # test_devices.py: a fault comes back as a 500 the helpers assert on, rather than raising in the test.
        client = Client(raise_request_exception=False)
        if user:
            client.force_login(user)
        return client

    def report(self, user, device_id, platform="ios", permission="allowed", expect=200, **fields):
        response = self.client_for(user).post(
            "/notifications/device",
            dict(device_id=device_id, platform=platform, permission=permission, **fields),
        )
        self.assertEqual(response.status_code, expect)
        return json.decode(response.content) if expect == 200 else None

    def forget(self, user, device_id):
        response = self.client_for(user).post("/notifications/device/forget", {"device_id": device_id})
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def stored(self, device_id):
        """The device's stored document, without its _id, or None."""
        found = MNotificationDevice._get_collection().find_one({"device_id": device_id}, {"_id": 0})
        return found

    def test_a_device_id_is_held_by_one_account_the_one_that_reported_it_last(self):
        self.assertEqual(self.report(self.ana, "device-1", push="AAAA1111")["code"], 1)

        moved = self.report(self.ben, "device-1")

        self.assertEqual(moved["code"], 1, moved)
        self.assertEqual(MNotificationDevice._get_collection().count_documents({"device_id": "device-1"}), 1)
        self.assertEqual(self.stored("device-1")["user_id"], self.ben.pk)

    def test_a_report_changes_only_the_device_it_names(self):
        self.report(self.ana, "ana-phone", push="AAAA1111", name="Ana's iPhone")
        self.report(self.ana, "ana-pixel", platform="android", push="fcm-token-2", app_on="true")
        before = [self.stored("ana-phone"), self.stored("ana-pixel")]

        self.report(self.ben, "ben-phone", push="BBBB3333")

        self.assertEqual([self.stored("ana-phone"), self.stored("ana-pixel")], before)

    def test_a_bad_platform_permission_device_id_or_token_is_refused_and_long_text_is_cut(self):
        refused = {
            "platform": self.report(self.ana, "device-1", platform="windows"),
            "permission": self.report(self.ana, "device-1", permission="maybe"),
            "empty id": self.report(self.ana, ""),
            "id with a space": self.report(self.ana, "device 1"),
            "long id": self.report(self.ana, "d" * 65),
            "token with a space": self.report(self.ana, "device-1", push="AAAA 1111"),
            "long token": self.report(self.ana, "device-1", push="A" * 4097),
        }

        self.assertEqual(
            {label: answer.get("reason") for label, answer in refused.items()},
            {
                "platform": "invalid_platform",
                "permission": "invalid_permission",
                "empty id": "invalid_device",
                "id with a space": "invalid_device",
                "long id": "invalid_device",
                "token with a space": "invalid_push",
                "long token": "invalid_push",
            },
        )
        self.assertFalse(MNotificationDevice.objects(user_id=self.ana.pk).count())
        stored = self.report(self.ana, "device-1", name="n" * 100, app_version="v" * 50)["device"]
        self.assertEqual((len(stored["name"]), len(stored["app_version"])), (80, 40))

    def test_a_forget_removes_only_the_askers_own_device_and_answers_alike_for_anyone_elses(self):
        self.report(self.ana, "ana-phone")

        answers = [self.forget(self.ben, "ana-phone"), self.forget(self.ben, "no-such-device")]

        self.assertEqual((answers[0], answers[0]["code"]), (answers[1], 1))
        self.assertEqual(self.stored("ana-phone")["user_id"], self.ana.pk)
        self.assertEqual(self.forget(self.ana, "ana-phone")["code"], 1)
        self.assertIsNone(self.stored("ana-phone"))
        self.assertEqual(self.forget(self.ana, "bad id")["reason"], "invalid_device")

    def test_a_report_without_push_drops_the_token_or_subscription_the_device_held(self):
        self.report(self.ana, "ana-phone", push="AAAA1111")
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome", platform="web", push=subscription())

        phone = self.report(self.ana, "ana-phone")["device"]
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome", platform="web")

        self.assertEqual(phone["push_kind"], "none")
        for device_id in ("ana-phone", "ana-chrome"):
            stored = self.stored(device_id)
            self.assertEqual(
                (stored["push_kind"], "push_token" in stored, "web_keys" in stored), ("none", False, False)
            )

    def test_a_device_that_moves_to_another_account_keeps_nothing_of_the_earlier_one(self):
        self.report(self.ana, "shared-phone", push="AAAA1111", name="Ana's iPhone", app_version="13.1")
        # test_devices.py: what the senders and a test acknowledgement record on a device (pieces S2 and S6).
        MNotificationDevice._get_collection().update_one(
            {"device_id": "shared-phone"},
            {
                "$set": {
                    "last_sent_date": datetime.datetime.utcnow(),
                    "last_failure": {"date": datetime.datetime.utcnow(), "reason": "unregistered"},
                    "last_ack_date": datetime.datetime.utcnow(),
                }
            },
        )

        moved = self.report(self.ben, "shared-phone", permission="denied")

        stored = self.stored("shared-phone")
        self.assertEqual(
            {key: stored.get(key) for key in ("user_id", "name", "app_version", "permission", "push_kind")},
            {
                "user_id": self.ben.pk,
                "name": "",
                "app_version": "",
                "permission": "denied",
                "push_kind": "none",
            },
        )
        self.assertEqual(
            {"push_token", "web_keys", "last_sent_date", "last_failure", "last_ack_date"} & set(stored), set()
        )
        self.assertEqual((moved["device"]["name"], moved["device"]["push_kind"]), ("", "none"))

    def test_a_malformed_web_subscription_is_refused_and_none_is_stored_without_web_push(self):
        off_curve = base64url(b"\x04" + b"\x00" * 64)
        malformed = {
            "not json": "{endpoint",
            "a list": "[]",
            "http": subscription(endpoint="http://fcm.googleapis.com/fcm/send/abc"),
            "no host": subscription(endpoint="https:///fcm/send/abc"),
            "credentials": subscription(endpoint="https://user:pass@fcm.googleapis.com/fcm/send/abc"),
            "long endpoint": subscription(endpoint="https://push.example.com/" + "a" * 2000),
            "short key": subscription(p256dh=base64url(b"\x04" + b"\x01" * 63)),
            "key off the curve": subscription(p256dh=off_curve),
            "key not base64url": subscription(p256dh="ab+/cd"),
            "short auth": subscription(auth=base64url(os.urandom(15))),
            "no keys": std_json.dumps({"endpoint": "https://fcm.googleapis.com/fcm/send/abc"}),
        }

        with WEB_PUSH_ON:
            reasons = {
                label: self.report(self.ana, "ana-chrome", platform="web", push=value).get("reason")
                for label, value in malformed.items()
            }
            self.assertIsNone(self.stored("ana-chrome"))
            stored = self.report(self.ana, "ana-chrome", platform="web", push=subscription())

        self.assertEqual(reasons, {label: "invalid_push" for label in malformed})
        self.assertEqual(stored["device"]["push_kind"], "web")
        kept = self.stored("ana-chrome")
        self.assertEqual(
            (kept["push_token"], sorted(kept["web_keys"])),
            ("https://fcm.googleapis.com/fcm/send/abc123", ["auth", "p256dh"]),
        )
        self.assertEqual(
            self.report(self.ana, "ana-firefox", platform="web", push=subscription())["reason"],
            "web_push_unavailable",
        )
        self.assertIsNone(self.stored("ana-firefox"))

    def test_the_twenty_first_device_drops_the_accounts_device_reported_longest_ago(self):
        self.report(self.ben, "ben-old-phone")
        collection = MNotificationDevice._get_collection()
        collection.update_one(
            {"device_id": "ben-old-phone"},
            {"$set": {"reported_date": datetime.datetime.utcnow() - datetime.timedelta(days=400)}},
        )
        for number in range(MAX_DEVICES):
            self.report(self.ana, "ana-%s" % number)
            # test_devices.py: ana-0 reported longest ago, ana-19 most recently.
            collection.update_one(
                {"device_id": "ana-%s" % number},
                {
                    "$set": {
                        "reported_date": datetime.datetime.utcnow()
                        - datetime.timedelta(hours=MAX_DEVICES - number)
                    }
                },
            )
        # test_devices.py: ana-0 reports again, so ana-1 is now the one reported longest ago.
        self.report(self.ana, "ana-0")

        self.report(self.ana, "ana-new")

        held = sorted(MNotificationDevice.objects(user_id=self.ana.pk).scalar("device_id"))
        self.assertEqual(len(held), MAX_DEVICES)
        self.assertNotIn("ana-1", held)
        self.assertIn("ana-0", held)
        self.assertIn("ana-new", held)
        self.assertIsNotNone(self.stored("ben-old-phone"))

    def test_a_push_token_is_held_by_one_device(self):
        self.report(self.ana, "ana-old-install", push="AAAA1111")

        # test_devices.py: the app is reinstalled, which keeps the token under a new device_id, and then the phone
        # changes hands.
        self.assertEqual(self.report(self.ana, "ana-new-install", push="AAAA1111")["code"], 1)
        self.assertEqual(self.report(self.ben, "ben-phone", push="AAAA1111")["code"], 1)

        holders = list(MNotificationDevice.objects(push_token="AAAA1111").scalar("device_id"))
        self.assertEqual(holders, ["ben-phone"])
        for device_id in ("ana-old-install", "ana-new-install"):
            self.assertEqual(self.stored(device_id)["push_kind"], "none")

    def test_an_anonymous_report_is_refused_and_a_get_is_not_a_report(self):
        self.report(None, "anonymous-phone", expect=403)
        response = self.client_for(self.ana).get("/notifications/device", {"device_id": "ana-phone"})

        self.assertEqual(response.status_code, 405)
        self.assertIsNone(self.stored("anonymous-phone"))
        self.assertIsNone(self.stored("ana-phone"))
