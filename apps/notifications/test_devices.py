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
- an anonymous report is accepted;
- a report or a forget sent by another site's page is taken, or one from the site's own page or an app is refused;
- a phone that reports as another account is still sent the earlier account's notifications by the iOS or Android
  senders, or a forget takes its token from another account's lists;
- a subscription to a private address or another port is stored;
- the ceiling removes a device that reported again, or moved to another account, after it was chosen;
- an Apple token that is not whole bytes in hex is stored, or one token written in two cases is held twice;
- a report that repeats what the device held reads the other accounts' token lists, or a new device, a moved one or
  a changed token leaves its token in them, or an upper or mixed case entry there is missed;
- a cleanup of those lists that failed is never done again;
- a forget that fails between its two writes leaves the token in the account's lists for good;
- a token a report gives the device while a forget runs is left in the account's lists;
- a page on another port or scheme of the same host is taken, or the site's own page with its default port refused;
- a sign out that names its device leaves it, on either route or in the query string or a form body;
- a sign out that names another account's device forgets it, or a malformed one stops the sign out;
- a sign out fails because its forget did;
- a link from another site's page forgets a device through the sign out;
- an install that reports its token or subscription under a new device_id is listed twice, loses what was recorded
  for the token, or loses the token from its own account's lists;
- another account's device that held the token is removed, or an earlier device that changed its token meanwhile is;
- a sign out naming the new device_id leaves the earlier one."""

import base64
import datetime
import json as std_json
import os
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.test.utils import override_settings
from pyapns_client import IOSPayload, IOSPayloadAlert

from apps.notifications import devices
from apps.notifications import models as notification_models
from apps.notifications.devices import MAX_DEVICES
from apps.notifications.models import (
    MNotificationDevice,
    MUserAndroidTokens,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from utils import json_functions as json
from utils.url_safety import validate_public_url

# test_devices.py: the server's key pair and contact, as web_push.available() asks of the settings, for reports only:
# nothing is ever signed with them.
WEB_PUSH_ON = override_settings(
    WEB_PUSH_VAPID_PUBLIC_KEY="BTestPublicKeyForDeviceReports",
    WEB_PUSH_VAPID_PRIVATE_KEY="TestPrivateKeyForDeviceReports",
    WEB_PUSH_CONTACT="mailto:notifications@example.com",
)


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
        self.addCleanup(
            lambda: MUserNotificationTokens.objects(user_id__in=[self.ana.pk, self.ben.pk]).delete()
        )
        self.addCleanup(lambda: MUserAndroidTokens.objects(user_id__in=[self.ana.pk, self.ben.pk]).delete())
        # test_devices.py: a subscription's endpoint passes the public address check without resolving any name, and
        # the one test of that check gives it back its own work.
        patcher = patch.object(devices, "validate_public_url", side_effect=lambda url: url)
        self.public_address_check = patcher.start()
        self.addCleanup(patcher.stop)

    def patch(self, target, attribute, **kwargs):
        patcher = patch.object(target, attribute, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def client_for(self, user):
        # test_devices.py: a fault comes back as a 500 the helpers assert on, rather than raising in the test.
        client = Client(raise_request_exception=False)
        if user:
            client.force_login(user)
        return client

    def report(
        self, user, device_id, platform="ios", permission="allowed", expect=200, headers=None, **fields
    ):
        response = self.client_for(user).post(
            "/notifications/device",
            dict(device_id=device_id, platform=platform, permission=permission, **fields),
            **(headers or {}),
        )
        self.assertEqual(response.status_code, expect)
        return json.decode(response.content) if expect == 200 else None

    def forget(self, user, device_id, expect=200, headers=None):
        response = self.client_for(user).post(
            "/notifications/device/forget", {"device_id": device_id}, **(headers or {})
        )
        self.assertEqual(response.status_code, expect)
        return json.decode(response.content) if expect == 200 else None

    def pushed_to(self, user):
        """The tokens the iOS and Android senders (models.py send_apns and send_fcm) push to for this account."""
        pushed = []

        class FakeAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                pushed.append(device_token)

            def close(self):
                pass

        def fcm_post(url, json, timeout):
            pushed.append(json["message"]["token"])
            return SimpleNamespace(status_code=200)

        sender = MUserFeedNotification(user_id=user.pk, feed_id=1, is_ios=True, is_android=True)
        with patch.object(notification_models, "APNSClient", FakeAPNSClient), patch.object(
            notification_models, "fcm_session", return_value=SimpleNamespace(post=fcm_post)
        ), override_settings(FCM_SERVICE_ACCOUNT_INFO={"project_id": "newsblur-test"}):
            sender.send_apns(user, IOSPayload(alert=IOSPayloadAlert(title="Site", body="Story")), "test push")
            sender.send_fcm(user, {"story_hash": "1:abcdef"}, "test push")
        return sorted(pushed)

    def register_the_old_way(self, user, apns_token=None, android_token=None):
        """A token registered through the endpoints the apps register with (views.py set_apns_token and
        set_android_token), whose lists the senders read."""
        if apns_token:
            response = self.client_for(user).post("/notifications/apns_token/", {"apns_token": apns_token})
            self.assertEqual(response.status_code, 200)
        if android_token:
            response = self.client_for(user).post("/notifications/android_token/", {"token": android_token})
            self.assertEqual(response.status_code, 200)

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

        holders = list(MNotificationDevice.objects(push_token="aaaa1111").scalar("device_id"))
        self.assertEqual(holders, ["ben-phone"])
        self.assertEqual(
            (self.stored("ana-old-install"), self.stored("ana-new-install")["push_kind"]), (None, "none")
        )

    def test_an_anonymous_report_is_refused_and_a_get_is_not_a_report(self):
        self.report(None, "anonymous-phone", expect=403)
        response = self.client_for(self.ana).get("/notifications/device", {"device_id": "ana-phone"})

        self.assertEqual(response.status_code, 405)
        self.assertIsNone(self.stored("anonymous-phone"))
        self.assertIsNone(self.stored("ana-phone"))

    def test_a_report_or_forget_sent_by_another_sites_page_is_refused_and_changes_nothing(self):
        self.report(self.ana, "ana-phone", push="aaaa1111")
        other_pages = {
            "another site's origin": {"HTTP_ORIGIN": "https://elsewhere.example"},
            "a null origin": {"HTTP_ORIGIN": "null"},
            "another site's page and no origin": {"HTTP_REFERER": "https://elsewhere.example/page"},
        }

        for label, headers in other_pages.items():
            with self.subTest(label):
                self.report(
                    self.ana, "planted", platform="android", push="planted-token", expect=403, headers=headers
                )
                self.forget(self.ana, "ana-phone", expect=403, headers=headers)

        self.assertIsNone(self.stored("planted"))
        self.assertEqual(self.stored("ana-phone")["push_token"], "aaaa1111")

    def test_a_report_or_forget_from_the_sites_own_page_or_an_app_is_taken(self):
        own_pages = {
            "the site's own origin": {"HTTP_ORIGIN": "http://testserver"},
            "the site's own page and no origin": {"HTTP_REFERER": "http://testserver/reader"},
            "an app, with neither": {},
        }

        for label, headers in own_pages.items():
            with self.subTest(label):
                self.assertEqual(self.report(self.ana, "ana-phone", headers=headers)["code"], 1)
                self.assertIsNotNone(self.stored("ana-phone"))
                self.assertEqual(self.forget(self.ana, "ana-phone", headers=headers)["code"], 1)
                self.assertIsNone(self.stored("ana-phone"))

    def test_a_phone_that_reports_as_another_account_is_sent_nothing_more_of_the_earlier_ones(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234", android_token="fcm:shared-pixel")
        self.assertEqual(self.pushed_to(self.ana), ["ABCD1234", "fcm:shared-pixel"])

        self.report(self.ben, "shared-iphone", push="ABCD1234")
        self.report(self.ben, "shared-pixel", platform="android", push="fcm:shared-pixel")

        self.assertEqual(self.pushed_to(self.ana), [])

    def test_a_forget_takes_the_devices_token_out_of_the_accounts_own_lists_only(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234", android_token="fcm:pixel")
        self.report(self.ana, "ana-iphone", push="ABCD1234")
        self.report(self.ana, "ana-pixel", platform="android", push="fcm:pixel")
        # test_devices.py: the same tokens registered for ben afterwards, the way that takes them from nobody.
        self.register_the_old_way(self.ben, apns_token="ABCD1234", android_token="fcm:pixel")

        self.forget(self.ana, "ana-iphone")
        self.forget(self.ana, "ana-pixel")

        self.assertEqual(self.pushed_to(self.ana), [])
        self.assertEqual(self.pushed_to(self.ben), ["ABCD1234", "fcm:pixel"])

    def test_a_report_that_repeats_what_the_device_held_reads_neither_token_list(self):
        self.report(self.ana, "ana-iphone", push="abcd1234")
        self.report(self.ana, "ana-pixel", platform="android", push="fcm:pixel")

        with patch.object(devices, "_pull_native_token", wraps=devices._pull_native_token) as pulled:
            self.report(self.ana, "ana-iphone", push="ABCD1234", name="Ana's iPhone")
            self.report(self.ana, "ana-pixel", platform="android", push="fcm:pixel", app_on="true")

        self.assertEqual(pulled.call_count, 0)

    def test_a_device_that_moves_to_another_account_takes_its_token_from_the_earlier_ones(self):
        self.report(self.ana, "shared-iphone", push="abcd1234")
        self.register_the_old_way(self.ana, apns_token="ABCD1234")

        self.report(self.ben, "shared-iphone", push="abcd1234")

        self.assertEqual(self.pushed_to(self.ana), [])

    def test_a_device_that_now_holds_another_token_takes_it_from_the_other_accounts(self):
        self.report(self.ben, "ben-iphone", push="1111aaaa")
        self.register_the_old_way(self.ana, apns_token="2222BBBB")

        self.report(self.ben, "ben-iphone", push="2222bbbb")

        self.assertEqual(self.pushed_to(self.ana), [])

    def test_an_upper_case_entry_in_another_accounts_list_is_taken_by_a_lower_case_report(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")

        self.report(self.ben, "ben-iphone", push="abcd1234")

        self.assertEqual(self.pushed_to(self.ana), [])

    def test_a_mixed_case_entry_in_another_accounts_list_is_taken_by_a_lower_case_report(self):
        self.register_the_old_way(self.ana, apns_token="AbCd1234")

        self.report(self.ben, "ben-iphone", push="abcd1234")

        self.assertEqual(self.pushed_to(self.ana), [])

    def test_a_report_after_a_failed_cleanup_cleans_the_other_accounts_lists(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")
        pull_native_token = devices._pull_native_token

        def failing_once(*args):
            devices._pull_native_token = pull_native_token
            raise ConnectionError("the database went away")

        self.patch(devices, "_pull_native_token", new=failing_once)
        self.report(self.ben, "ben-iphone", push="abcd1234", expect=500)
        self.assertEqual(self.pushed_to(self.ana), ["ABCD1234"])

        self.report(self.ben, "ben-iphone", push="abcd1234")

        self.assertEqual(self.pushed_to(self.ana), [])
        self.assertNotIn(devices.CLEANUP_OWED, self.stored("ben-iphone"))

    def test_a_forget_that_fails_between_its_writes_finishes_when_retried(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")
        self.report(self.ana, "ana-iphone", push="abcd1234")
        pull_native_token = devices._pull_native_token

        def failing_once(*args):
            devices._pull_native_token = pull_native_token
            raise ConnectionError("the database went away")

        self.patch(devices, "_pull_native_token", new=failing_once)
        self.forget(self.ana, "ana-iphone", expect=500)
        self.assertIsNotNone(self.stored("ana-iphone"))

        self.forget(self.ana, "ana-iphone")

        self.assertIsNone(self.stored("ana-iphone"))
        self.assertEqual(self.pushed_to(self.ana), [])

    def test_a_token_reported_while_a_forget_runs_is_taken_out_too(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")
        self.report(self.ana, "ana-iphone", push="abcd1234")
        pull_native_token = devices._pull_native_token
        test = self

        def new_token_reported_after_the_first_pull(*args):
            # test_devices.py: the app reports a new token, also registered the old way, after the forget read the
            # device and took its first token out.
            pull_native_token(*args)
            devices._pull_native_token = pull_native_token
            test.register_the_old_way(test.ana, apns_token="EEEE5555")
            test.report(test.ana, "ana-iphone", push="eeee5555")

        self.patch(devices, "_pull_native_token", new=new_token_reported_after_the_first_pull)

        self.forget(self.ana, "ana-iphone")

        self.assertIsNone(self.stored("ana-iphone"))
        self.assertEqual(self.pushed_to(self.ana), [])

    def ana_device_ids(self):
        return sorted(MNotificationDevice.objects(user_id=self.ana.pk).scalar("device_id"))

    def test_an_install_that_reports_its_token_under_a_new_id_keeps_one_device(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")
        self.report(self.ana, "ana-old-install", push="abcd1234")
        sent = datetime.datetime.utcnow() - datetime.timedelta(days=1)
        MNotificationDevice._get_collection().update_one(
            {"device_id": "ana-old-install"}, {"$set": {"last_sent_date": sent}}
        )

        self.report(self.ana, "ana-new-install", push="ABCD1234", name="Ana's iPhone")

        self.assertEqual(self.ana_device_ids(), ["ana-new-install"])
        stored = self.stored("ana-new-install")
        self.assertEqual(
            (stored["push_token"], stored["name"], stored["last_sent_date"].date()),
            ("abcd1234", "Ana's iPhone", sent.date()),
        )
        self.assertEqual(self.pushed_to(self.ana), ["ABCD1234"])

    def test_a_browser_that_reports_its_subscription_under_a_new_id_keeps_one_device(self):
        browser = subscription()
        with WEB_PUSH_ON:
            self.report(self.ana, "ana-chrome-before", platform="web", push=browser)
            self.report(self.ana, "ana-chrome-after", platform="web", push=browser)

        self.assertEqual(self.ana_device_ids(), ["ana-chrome-after"])
        self.assertEqual(self.stored("ana-chrome-after")["push_kind"], "web")

    def test_another_accounts_device_that_held_the_token_is_kept_without_it(self):
        self.report(self.ben, "ben-iphone", push="abcd1234")

        self.report(self.ana, "ana-iphone", push="abcd1234")

        ben_device = self.stored("ben-iphone")
        self.assertEqual((ben_device["push_kind"], "push_token" in ben_device), ("none", False))
        self.assertEqual(self.stored("ana-iphone")["push_token"], "abcd1234")

    def test_an_earlier_device_that_reports_another_token_meanwhile_is_kept(self):
        self.report(self.ana, "ana-old-install", push="abcd1234")
        move_earlier = devices._move_earlier

        def old_install_reports_first(*args):
            # test_devices.py: the earlier id reports a new token after this report read it.
            devices._move_earlier = move_earlier
            self.report(self.ana, "ana-old-install", push="eeee5555")
            return move_earlier(*args)

        self.patch(devices, "_move_earlier", new=old_install_reports_first)

        self.report(self.ana, "ana-new-install", push="abcd1234")

        self.assertEqual(self.ana_device_ids(), ["ana-new-install", "ana-old-install"])
        self.assertEqual(
            (self.stored("ana-old-install")["push_token"], self.stored("ana-new-install")["push_token"]),
            ("eeee5555", "abcd1234"),
        )

    def test_a_sign_out_naming_the_new_id_leaves_no_device_for_the_install(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")
        self.report(self.ana, "ana-old-install", push="abcd1234")
        self.report(self.ana, "ana-new-install", push="abcd1234")
        client = self.client_for(self.ana)

        client.get("/reader/logout", {"api": 1, "device_id": "ana-new-install"})

        self.assertEqual(self.ana_device_ids(), [])
        self.assertEqual(self.pushed_to(self.ana), [])

    def signed_in(self, client):
        """Whether this client's login still holds, asked of an endpoint that needs one."""
        return client.get("/notifications/health").status_code == 200

    def test_a_sign_out_that_names_its_device_forgets_it_on_either_route(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234", android_token="fcm:pixel")
        self.report(self.ana, "ana-iphone", push="abcd1234")
        self.report(self.ana, "ana-pixel", platform="android", push="fcm:pixel")
        iphone, pixel = self.client_for(self.ana), self.client_for(self.ana)

        signed_out = iphone.get("/reader/logout", {"api": 1, "device_id": "ana-iphone"})
        pixel.post("/api/logout", {"device_id": "ana-pixel"})

        self.assertEqual(json.decode(signed_out.content)["code"], 1)
        self.assertEqual((self.stored("ana-iphone"), self.stored("ana-pixel")), (None, None))
        self.assertEqual(self.pushed_to(self.ana), [])
        self.assertEqual((self.signed_in(iphone), self.signed_in(pixel)), (False, False))

    def test_a_sign_out_naming_another_accounts_device_or_a_malformed_one_only_signs_out(self):
        self.register_the_old_way(self.ben, apns_token="ABCD1234")
        self.report(self.ben, "ben-iphone", push="abcd1234")
        others, malformed = self.client_for(self.ana), self.client_for(self.ana)

        others.get("/reader/logout", {"device_id": "ben-iphone"})
        malformed.get("/reader/logout", {"device_id": "not a device"})

        self.assertIsNotNone(self.stored("ben-iphone"))
        self.assertEqual(self.pushed_to(self.ben), ["ABCD1234"])
        self.assertEqual((self.signed_in(others), self.signed_in(malformed)), (False, False))

    def test_a_sign_out_whose_forget_fails_still_signs_out(self):
        self.register_the_old_way(self.ana, apns_token="ABCD1234")
        self.report(self.ana, "ana-iphone", push="abcd1234")
        self.patch(devices, "_pull_native_token", side_effect=ConnectionError("the database went away"))
        client = self.client_for(self.ana)

        signed_out = client.get("/reader/logout", {"api": 1, "device_id": "ana-iphone"})

        self.assertEqual((signed_out.status_code, self.signed_in(client)), (200, False))
        self.assertIsNotNone(self.stored("ana-iphone"))

    def test_a_link_from_another_sites_page_signs_out_and_forgets_nothing(self):
        self.report(self.ana, "ana-iphone", push="abcd1234")
        client = self.client_for(self.ana)

        client.get(
            "/reader/logout", {"device_id": "ana-iphone"}, HTTP_REFERER="https://elsewhere.example/page"
        )

        self.assertIsNotNone(self.stored("ana-iphone"))
        self.assertFalse(self.signed_in(client))

    def test_a_page_on_another_port_or_scheme_of_the_same_host_is_refused(self):
        other_pages = {
            "another port": {"HTTP_ORIGIN": "http://testserver:8080"},
            "another port in the referer": {"HTTP_REFERER": "http://testserver:8080/reader"},
            "http to a secure request": {"HTTP_ORIGIN": "http://testserver", "secure": True},
            "another scheme": {"HTTP_ORIGIN": "ftp://testserver"},
        }

        for label, headers in other_pages.items():
            with self.subTest(label):
                self.report(self.ana, "planted", expect=403, headers=headers)

        self.assertIsNone(self.stored("planted"))

    def test_the_sites_own_origin_with_or_without_its_default_port_is_taken(self):
        own_pages = {
            "no port": {"HTTP_ORIGIN": "http://testserver"},
            "the default port": {"HTTP_ORIGIN": "http://testserver:80"},
            "https to a secure request": {"HTTP_ORIGIN": "https://testserver", "secure": True},
            "https with its default port": {"HTTP_ORIGIN": "https://testserver:443", "secure": True},
        }

        for label, headers in own_pages.items():
            with self.subTest(label):
                self.assertEqual(self.report(self.ana, "ana-phone", headers=headers)["code"], 1)

    def test_a_subscription_on_another_port_is_refused(self):
        endpoints = {
            "another port": "https://push.example.com:8443/send/abc",
            "a port out of range": "https://push.example.com:99999/send/abc",
            "a port that is no number": "https://push.example.com:push/send/abc",
        }

        with WEB_PUSH_ON:
            reasons = {
                label: self.report(
                    self.ana, "ana-chrome", platform="web", push=subscription(endpoint=endpoint)
                ).get("reason")
                for label, endpoint in endpoints.items()
            }
            self.assertIsNone(self.stored("ana-chrome"))
            stored = self.report(
                self.ana,
                "ana-chrome",
                platform="web",
                push=subscription(endpoint="https://push.example.com:443/a"),
            )

        self.assertEqual(reasons, {label: "invalid_push" for label in endpoints})
        self.assertEqual(stored["device"]["push_kind"], "web")

    def test_a_subscription_whose_endpoint_is_no_public_address_is_refused(self):
        self.public_address_check.side_effect = validate_public_url
        endpoints = ("https://127.0.0.1/send/abc", "https://10.1.2.3/send/abc", "https://[::1]/send/abc")

        with WEB_PUSH_ON:
            reasons = [
                self.report(self.ana, "ana-chrome", platform="web", push=subscription(endpoint=endpoint)).get(
                    "reason"
                )
                for endpoint in endpoints
            ]

        self.assertEqual(reasons, ["invalid_push"] * len(endpoints))
        self.assertIsNone(self.stored("ana-chrome"))

    def test_a_device_chosen_for_the_ceiling_that_reports_again_or_moves_is_not_removed(self):
        collection = MNotificationDevice._get_collection()
        for number in range(MAX_DEVICES):
            self.report(self.ana, "ana-%s" % number)
            collection.update_one(
                {"device_id": "ana-%s" % number},
                {
                    "$set": {
                        "reported_date": datetime.datetime.utcnow() - datetime.timedelta(hours=50 - number)
                    }
                },
            )

        def one_over(device_id):
            # test_devices.py: a device past the ceiling, stored before the ceiling is kept, so the two steps of
            # keeping it can run apart.
            collection.insert_one(
                {"device_id": device_id, "user_id": self.ana.pk, "reported_date": datetime.datetime.utcnow()}
            )
            return devices.choose_over_ceiling(self.ana.pk, device_id)

        chosen = one_over("ana-new")
        self.assertEqual(
            [device["_id"] for device in chosen], [collection.find_one({"device_id": "ana-0"})["_id"]]
        )
        self.report(self.ana, "ana-0")
        devices.drop_chosen(chosen)
        self.assertIsNotNone(self.stored("ana-0"))

        chosen = one_over("ana-newer")
        self.assertEqual(
            [device["_id"] for device in chosen], [collection.find_one({"device_id": "ana-2"})["_id"]]
        )
        self.report(self.ben, "ana-2")
        devices.drop_chosen(chosen)
        self.assertEqual(self.stored("ana-2")["user_id"], self.ben.pk)

    def test_an_apple_token_is_whole_bytes_in_hex_and_one_token_in_either_case(self):
        refused = [
            self.report(self.ana, "ana-iphone", platform=platform, push=token).get("reason")
            for platform, token in (("ios", "ABCG1234"), ("ios", "ABC1234"), ("mac", "abcd:1234"))
        ]
        self.assertEqual(refused, ["invalid_push"] * 3)

        self.report(self.ana, "old-install", push="ABCDEF0123")
        self.report(self.ana, "new-install", platform="mac", push="abcdef0123")
        self.report(self.ana, "ana-pixel", platform="android", push="Fcm:AbC")

        self.assertEqual(
            list(MNotificationDevice.objects(push_token="abcdef0123").scalar("device_id")), ["new-install"]
        )
        # test_devices.py: the same token in another case is the same install, so its earlier device became the new one.
        self.assertIsNone(self.stored("old-install"))
        self.assertEqual(self.stored("ana-pixel")["push_token"], "Fcm:AbC")
