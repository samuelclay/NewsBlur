"""Web Push to browsers (apps/notifications/web_push.py), the key it offers (GET /notifications/web_push), the
service worker's route (GET /push_worker.js) and the web app manifest (GET /manifest.webmanifest), through the
story, summary and test senders, against a fake push service and a key pair made here.

Ways this can fail, listed before the code:
- a push is sent with no key, or Web Push reads as available with the package or any setting missing;
- the package missing breaks an import somewhere, a device report or the key's endpoint;
- the key is offered in a form a browser does not take;
- a payload is readable without the subscription's keys, is not signed with the server's key, or lives too briefly;
- a payload over the limit is sent whole, or is cut where it did not need to be;
- a story, a summary or a test reaches a browser without what its worker needs;
- an account without Premium is sent the story's text;
- a 400 or 413 prunes a subscription, a 404 or 410 leaves one, or a dropped subscription takes its device with it;
- a redirect is followed;
- an endpoint whose name turned to a private address is sent to;
- a key, a signed header or more of an endpoint than its host is in a log line or a report;
- a browser's push is not counted by the team's budget;
- what a push service did is not recorded on the browser it was sent to;
- email or a phone stops because a push service failed;
- the worker is served with a cookie, cached, or to a method other than GET;
- the manifest is not valid JSON, or names an icon that is not there or not of its size."""

import base64
import datetime
import importlib
import json as std_json
import os
import struct
import sys
import tempfile
import time
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import http_ece
import redis
import requests
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import Client, TestCase
from django.test.utils import override_settings
from py_vapid import Vapid02

from apps.notifications import budget, checkups, devices
from apps.notifications import models as notification_models
from apps.notifications import views, web_push
from apps.notifications.models import (
    MNotificationDevice,
    MNotificationTest,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from apps.notifications.tasks import SendTestNotification
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed
from utils import json_functions as json

FEED_ID = 990000123


def base64url(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def decoded(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


class FakePushService(requests.adapters.BaseAdapter):
    """test_web_push.py: a push service that keeps every request it is sent and answers the test's next answer: a
    status, (a status, headers), or an exception to raise; 201 when none is left."""

    def __init__(self, test):
        super().__init__()
        self.test = test

    def send(self, request, **kwargs):
        self.test.requests.append(request)
        answer = self.test.answers.pop(0) if self.test.answers else 201
        if isinstance(answer, Exception):
            raise answer
        status, headers = answer if isinstance(answer, tuple) else (answer, {})
        response = requests.Response()
        response.status_code = status
        response.headers.update(headers)
        response.request = request
        response.url = request.url
        response._content = b""
        response._content_consumed = True
        return response

    def close(self):
        pass


class Test_WebPush(TestCase):
    def setUp(self):
        self.ana = User.objects.create_user(username="pushana", password="testpass", email="ana@example.com")
        self.ben = User.objects.create_user(username="pushben", password="testpass", email="")
        Profile.objects.filter(user=self.ana).update(is_premium=True, last_seen_on=datetime.datetime.now())
        Profile.objects.filter(user=self.ben).update(is_premium=False, last_seen_on=datetime.datetime.now())
        self.ana, self.ben = [
            User.objects.select_related("profile").get(pk=user.pk) for user in (self.ana, self.ben)
        ]
        self.users = [self.ana, self.ben]
        self.addCleanup(lambda: MNotificationDevice.objects(user_id__in=[u.pk for u in self.users]).delete())
        self.addCleanup(lambda: MNotificationTest.objects(recipient__in=[u.pk for u in self.users]).delete())
        self.addCleanup(
            lambda: MUserNotificationTokens.objects(user_id__in=[u.pk for u in self.users]).delete()
        )
        self.r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        # test_web_push.py: every Redis key the senders count in is one of the test's own.
        self.prefix = "test:%s:" % uuid.uuid4().hex
        self.patch(notification_models, "emails_sent_key", return_value=self.prefix + "emails_sent")
        self.addCleanup(lambda: self.statistics.delete(self.prefix + "emails_sent"))
        self.story_keys = []
        self.addCleanup(lambda: self.story_keys and self.r.delete(*self.story_keys))

        # test_web_push.py: the server's key pair, made here, and the contact the push services see.
        server_key = ec.generate_private_key(ec.SECP256R1())
        self.private_key = base64url(server_key.private_numbers().private_value.to_bytes(32, "big"))
        self.public_key = base64url(
            server_key.public_key().public_bytes(
                serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
            )
        )
        self.keys_set = override_settings(
            WEB_PUSH_VAPID_PUBLIC_KEY=self.public_key,
            WEB_PUSH_VAPID_PRIVATE_KEY=self.private_key,
            WEB_PUSH_CONTACT="mailto:notifications@example.com",
        )
        self.keys_set.enable()
        self.addCleanup(self.keys_set.disable)

        self.requests = []
        self.answers = []
        self.reports = []
        self.patch(web_push, "capture_message", side_effect=self.reports.append)
        self.patch(web_push, "_adapter", side_effect=lambda: FakePushService(self))
        self.patch(devices, "validate_public_url", side_effect=lambda url: url)
        self.browsers = {}

    def patch(self, target, attribute, **kwargs):
        patcher = patch.object(target, attribute, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def client_for(self, user):
        client = Client(raise_request_exception=False)
        if user:
            client.force_login(user)
        return client

    def subscribe(self, user, device_id):
        """A browser's subscription, reported as the web client reports it, with its own keys kept to read what it
        is sent. Returns its endpoint."""
        browser_key = ec.generate_private_key(ec.SECP256R1())
        auth = os.urandom(16)
        endpoint = "https://push.example.test/send/%s" % uuid.uuid4().hex
        subscription = {
            "endpoint": endpoint,
            "keys": {
                "p256dh": base64url(
                    browser_key.public_key().public_bytes(
                        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
                    )
                ),
                "auth": base64url(auth),
            },
        }
        response = self.client_for(user).post(
            "/notifications/device",
            {
                "device_id": device_id,
                "platform": "web",
                "permission": "allowed",
                "push": std_json.dumps(subscription),
            },
        )
        self.assertEqual(json.decode(response.content)["code"], 1)
        self.browsers[endpoint] = (browser_key, auth, subscription)
        return endpoint

    def opened(self, request):
        """What a browser reads of a push: the payload decrypted with its own keys."""
        browser_key, auth, _ = self.browsers[request.url]
        return std_json.loads(
            http_ece.decrypt(request.body, private_key=browser_key, auth_secret=auth, version="aes128gcm")
        )

    def device(self, device_id):
        return MNotificationDevice._get_collection().find_one({"device_id": device_id})

    def feed_and_subscription(self, user):
        feed = Feed(
            pk=FEED_ID,
            feed_title="Weather",
            feed_address="https://weather.example/feed",
            feed_link="https://weather.example/",
        )
        return feed, UserSubscription(user=user, feed=feed)

    def story(self, title="Storm watch", content="<p>Wind from the west all night.</p>"):
        story_hash = "%s:%s" % (FEED_ID, uuid.uuid4().hex[:6])
        for user in self.users:
            for channel in ("email", "web", "ios", "android"):
                self.story_keys.append(
                    notification_models.MUserClassifierNotification.story_sent_key(
                        user.pk, story_hash, channel
                    )
                )
        return {
            "story_hash": story_hash,
            "story_feed_id": FEED_ID,
            "story_title": title,
            "story_content": content,
            "story_permalink": "https://weather.example/storm",
            "image_urls": [],
            "story_date": datetime.datetime.now(),
        }

    def send_story(self, user, story, **channels):
        _, usersub = self.feed_and_subscription(user)
        sender = MUserFeedNotification(user_id=user.pk, feed_id=FEED_ID, **channels)
        return sender.send_story_now(story, usersub)

    def push_to(self, device_id, answer=201):
        """One push of a payload to one browser, its service answering `answer`. Returns the outcome."""
        self.answers.append(answer)
        return web_push.send(
            self.device(device_id), {"type": "story", "title": "Weather", "body": "Storm watch"}
        )

    def test_web_push_is_off_without_the_package_and_nothing_breaks(self):
        self.subscribe(self.ana, "ana-chrome")
        self.addCleanup(importlib.reload, web_push)

        with patch.dict(sys.modules, {"pywebpush": None}):
            importlib.reload(web_push)
            self.patch(web_push, "_adapter", side_effect=lambda: FakePushService(self))
            offered = json.decode(self.client_for(self.ana).get("/notifications/web_push").content)
            report = self.client_for(self.ana).post(
                "/notifications/device",
                {
                    "device_id": "ana-firefox",
                    "platform": "web",
                    "permission": "allowed",
                    "push": std_json.dumps(list(self.browsers.values())[0][2]),
                },
            )
            outcome = self.push_to("ana-chrome")

        self.assertEqual((offered["code"], offered["available"]), (1, False))
        self.assertEqual(json.decode(report.content)["reason"], "web_push_unavailable")
        self.assertEqual((outcome, self.requests), ("skipped:web_push_unavailable", []))

    def test_web_push_is_off_while_any_of_its_settings_is_missing(self):
        self.subscribe(self.ana, "ana-chrome")

        for name in web_push.SETTING_NAMES:
            with override_settings(**{name: None}):
                self.assertEqual((name, web_push.available()), (name, False))
                self.assertEqual(self.push_to("ana-chrome"), "skipped:web_push_unavailable")

        self.assertEqual(self.requests, [])

    def test_the_key_is_offered_as_a_browsers_application_server_key(self):
        with override_settings(WEB_PUSH_VAPID_PUBLIC_KEY=" %s== " % self.public_key):
            offered = json.decode(self.client_for(self.ana).get("/notifications/web_push").content)
            signed_out = self.client_for(None).get("/notifications/web_push")

        self.assertEqual(
            (offered["code"], offered["available"], offered["public_key"]), (1, True, self.public_key)
        )
        self.assertEqual(len(decoded(offered["public_key"])), 65)
        self.assertEqual(signed_out.status_code, 403)

    def test_a_push_is_signed_with_the_servers_key_and_only_its_browser_can_read_it(self):
        endpoint = self.subscribe(self.ana, "ana-chrome")
        other = self.subscribe(self.ana, "ana-firefox")

        self.assertEqual(self.push_to("ana-chrome"), "accepted")

        request = self.requests[0]
        self.assertEqual(request.url, endpoint)
        self.assertEqual(self.opened(request), {"type": "story", "title": "Weather", "body": "Storm watch"})
        self.assertNotIn(b"Storm watch", request.body)
        other_key, other_auth, _ = self.browsers[other]
        with self.assertRaises(Exception):
            http_ece.decrypt(request.body, private_key=other_key, auth_secret=other_auth, version="aes128gcm")
        authorization = request.headers["Authorization"]
        self.assertTrue(Vapid02.verify(authorization))
        self.assertEqual(authorization.split("k=")[1], self.public_key)
        claims = std_json.loads(decoded(authorization.split("t=")[1].split(",")[0].split(".")[1]))
        self.assertEqual(
            (claims["aud"], claims["sub"]), ("https://push.example.test", "mailto:notifications@example.com")
        )
        self.assertLessEqual(claims["exp"], time.time() + 24 * 60 * 60)
        self.assertEqual(
            (request.headers["TTL"], request.headers["Content-Encoding"]),
            (str(2 * 24 * 60 * 60), "aes128gcm"),
        )

    def test_a_long_story_is_cut_to_fit_its_body_first(self):
        self.subscribe(self.ana, "ana-chrome")
        text = "Ciel très chargé, " * 200
        story = self.story(content="<p>%s</p>" % text)
        feed, usersub = self.feed_and_subscription(self.ana)
        title, _, body = MUserFeedNotification(user_id=self.ana.pk, feed_id=FEED_ID).title_and_body(
            story, usersub
        )

        self.send_story(self.ana, story, is_web=True)

        payload = self.opened(self.requests[0])
        self.assertLessEqual(
            len(std_json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()),
            web_push.MAX_PAYLOAD_BYTES,
        )
        self.assertEqual(payload["title"], title)
        self.assertTrue(
            body.startswith(payload["body"]) and len(payload["body"]) > 1000, payload["body"][:80]
        )
        self.assertEqual(payload["story_hash"], story["story_hash"])

    def test_a_story_a_summary_and_a_test_reach_a_browser_with_what_its_worker_needs(self):
        self.subscribe(self.ana, "ana-chrome")
        self.patch(SendTestNotification, "delay", side_effect=SendTestNotification)
        self.patch(checkups, "EMAIL_KEY", new=self.prefix + "notify_test_email:%s")
        self.addCleanup(lambda: self.r.delete(self.prefix + "notify_test_email:%s" % self.ana.pk))
        story = self.story()
        feed, usersub = self.feed_and_subscription(self.ana)
        sender = MUserFeedNotification(user_id=self.ana.pk, feed_id=FEED_ID, is_web=True)

        sender.send_web(story, self.ana, usersub)
        sender.send_summary_web([story], 5, self.ana, usersub)
        test_id = checkups.send_test(self.ana, self.ana)

        story_payload, summary_payload, test_payload = [self.opened(request) for request in self.requests]
        self.assertEqual(
            story_payload,
            {
                "type": "story",
                "story_hash": story["story_hash"],
                "story_feed_id": FEED_ID,
                "user_id": self.ana.pk,
                "title": "Weather",
                "body": "Storm watch\n※ Wind from the west all night.",
                "icon": feed.favicon_url_fqdn,
            },
        )
        self.assertEqual(
            summary_payload,
            {
                "type": "summary",
                "story_feed_id": FEED_ID,
                "story_hash": story["story_hash"],
                "count": 5,
                "title": "Weather",
                "body": "5 new stories",
                "user_id": self.ana.pk,
            },
        )
        self.assertEqual(
            {key: test_payload[key] for key in ("type", "test_id", "device_id", "ack_url")},
            {"type": "test", "test_id": test_id, "device_id": "ana-chrome", "ack_url": checkups.ack_url()},
        )
        self.assertEqual(
            checkups.acknowledge(test_id, "ana-chrome", test_payload["ack"], True), None, test_payload
        )

    def test_an_account_without_premium_is_not_sent_the_storys_text(self):
        self.subscribe(self.ana, "ana-chrome")
        self.subscribe(self.ben, "ben-chrome")
        story = self.story()

        for user in (self.ana, self.ben):
            self.send_story(user, story, is_web=True)

        anas, bens = [self.opened(request) for request in self.requests]
        self.assertIn("Wind from the west", anas["body"])
        self.assertNotIn("Wind from the west", std_json.dumps(bens))
        self.assertEqual(
            bens["body"], "Please upgrade to a premium subscription to receive full push notifications."
        )

    def test_a_gone_subscription_is_dropped_and_its_device_stays(self):
        for status in (404, 410):
            device_id = "ana-chrome-%s" % status
            self.subscribe(self.ana, device_id)

            self.assertEqual(self.push_to(device_id, status), "refused:expired")

            device = self.device(device_id)
            self.assertEqual(
                (
                    device["push_kind"],
                    "push_token" in device,
                    "web_keys" in device,
                    device["last_failure"]["reason"],
                ),
                ("none", False, False, "unregistered"),
            )

    def test_a_refused_or_unreachable_push_prunes_nothing(self):
        answers = {
            400: "refused:request",
            413: "refused:request",
            401: "refused:key",
            403: "refused:key",
            429: "refused:unreachable",
            500: "refused:unreachable",
            503: "refused:unreachable",
            "timeout": "refused:unreachable",
            "connection": "refused:unreachable",
        }
        failures = {"timeout": requests.Timeout("slow"), "connection": requests.ConnectionError("gone")}
        endpoint = self.subscribe(self.ana, "ana-chrome")

        found = {answer: self.push_to("ana-chrome", failures.get(answer, answer)) for answer in answers}

        self.assertEqual(found, answers)
        device = self.device("ana-chrome")
        self.assertEqual((device["push_kind"], device["push_token"]), ("web", endpoint))
        self.assertEqual(len(self.reports), 2)

    def test_a_redirect_is_not_followed(self):
        self.subscribe(self.ana, "ana-chrome")

        outcome = self.push_to("ana-chrome", (301, {"Location": "https://push.example.test/elsewhere"}))

        self.assertEqual((outcome, len(self.requests)), ("refused:unreachable", 1))

    def test_an_endpoint_whose_name_turned_to_a_private_address_is_sent_nothing(self):
        self.subscribe(self.ana, "ana-chrome")
        # test_web_push.py: the real connection, made to a name that now answers with a private address.
        self.patch(web_push, "_adapter", side_effect=web_push.PublicAddressAdapter)
        sent = []
        closed = []
        connection = SimpleNamespace(
            getpeername=lambda: ("10.0.0.5", 443),
            sendall=sent.append,
            send=sent.append,
            close=lambda: closed.append(True),
            settimeout=lambda timeout: None,
            setsockopt=lambda *args: None,
        )
        self.patch(
            sys.modules["urllib3.util.connection"],
            "create_connection",
            side_effect=lambda *a, **k: connection,
        )

        outcome = self.push_to("ana-chrome")

        self.assertEqual((outcome, sent, closed[:1]), ("refused:unreachable", [], [True]))

    def test_no_key_signed_header_or_endpoint_is_logged_or_reported(self):
        endpoint = self.subscribe(self.ana, "ana-chrome")
        _, _, subscription = self.browsers[endpoint]

        with self.assertLogs("newsblur", level="DEBUG") as logs:
            self.answers.extend([403, requests.Timeout("slow"), 500])
            for _ in range(3):
                web_push.send(self.device("ana-chrome"), {"type": "story", "body": "Storm watch"})
            self.answers.append(410)
            web_push.send_to_devices(self.ana, [self.device("ana-chrome")], {"type": "story"}, "Story push")

        secrets = [
            endpoint.split("push.example.test")[1],
            subscription["keys"]["p256dh"],
            subscription["keys"]["auth"],
            self.private_key,
            self.requests[0].headers["Authorization"].split(" ", 1)[1],
        ]
        written = logs.output + self.reports
        self.assertEqual([secret for secret in secrets if any(secret in line for line in written)], [])
        self.assertTrue(any("push.example.test" in line for line in logs.output))

    def test_a_browsers_push_from_a_team_source_is_counted_by_the_teams_budget(self):
        spent = self.subscribe(self.ana, "ana-chrome")
        fresh = self.subscribe(self.ana, "ana-firefox")
        today = budget.today()
        keys = [
            budget.destination_pushes_key(budget.destination_digest(endpoint), today)
            for endpoint in (spent, fresh)
        ]
        keys += ["notify_destination_cut:%s:%s" % (budget.destination_digest(spent), today)]
        self.addCleanup(lambda: self.r.delete(*keys))
        self.r.set(keys[0], budget.PUSHES_PER_DESTINATION_PER_DAY)
        team_source = budget.team_source(990000, "rule", 1)

        web_push.send_to_devices(
            self.ana,
            web_push.subscribed_devices(self.ana),
            {"type": "story"},
            "Story push",
            team_source=team_source,
        )

        self.assertEqual([request.url for request in self.requests], [fresh])
        self.assertEqual(self.r.get(keys[1]), "1")

    def test_what_each_push_service_did_is_recorded_on_its_browser(self):
        self.subscribe(self.ana, "ana-chrome")
        self.subscribe(self.ana, "ana-firefox")
        self.answers.extend([201, 500])

        web_push.send_to_devices(
            self.ana, web_push.subscribed_devices(self.ana), {"type": "story"}, "Story push"
        )

        chrome, firefox = self.device("ana-chrome"), self.device("ana-firefox")
        self.assertIsNotNone(chrome.get("last_sent_date"))
        self.assertEqual(
            (firefox.get("last_sent_date"), firefox["last_failure"]["reason"]), (None, "unreachable")
        )

    def test_email_and_phones_are_still_sent_when_a_push_service_fails(self):
        self.subscribe(self.ana, "ana-chrome")
        MUserNotificationTokens.objects.create(user_id=self.ana.pk, ios_tokens=["iphone-ana"])
        pushed = []

        class FakeAPNSClient:
            MODE_DEV, MODE_PROD = "dev", "prod"

            def __init__(self, **kwargs):
                pass

            def push(self, notification, device_token):
                pushed.append(device_token)

            def close(self):
                pass

        self.patch(notification_models, "APNSClient", new=FakeAPNSClient)
        self.answers.append(RuntimeError("the push service's answer could not be read"))

        sent = self.send_story(self.ana, self.story(), is_web=True, is_ios=True, is_email=True)

        self.assertTrue(sent)
        self.assertEqual((pushed, len(mail.outbox), len(self.requests)), (["iphone-ana"], 1, 1))

    def test_the_worker_is_served_to_anyone_uncached_and_with_no_cookie(self):
        with tempfile.NamedTemporaryFile(suffix=".js") as worker:
            worker.write(b"self.addEventListener('push', () => {});")
            worker.flush()
            self.patch(views, "PUSH_WORKER_PATH", new=worker.name)

            served = self.client_for(None).get("/push_worker.js")
            posted = self.client_for(None).post("/push_worker.js")

        self.assertEqual(
            (served.status_code, served["Content-Type"], served["Cache-Control"]),
            (200, "application/javascript", "no-cache"),
        )
        self.assertEqual(served.content, b"self.addEventListener('push', () => {});")
        self.assertEqual((served.cookies, served.has_header("Set-Cookie")), ({}, False))
        self.assertEqual(posted.status_code, 405)
        self.assertEqual(self.client_for(None).get("/push_worker.js").status_code, 404)

    def test_the_manifest_is_json_naming_the_sites_own_icons_at_their_sizes(self):
        response = self.client_for(None).get("/manifest.webmanifest")

        self.assertEqual(response["Content-Type"], "application/manifest+json")
        manifest = std_json.loads(response.content)
        self.assertEqual(
            (manifest["name"], manifest["start_url"], manifest["display"]), ("NewsBlur", "/", "standalone")
        )
        self.assertTrue(manifest["icons"])
        for icon in manifest["icons"]:
            path = os.path.join(settings.MEDIA_ROOT, icon["src"][len("/media/") :])
            with open(path, "rb") as image:
                header = image.read(64)
            if icon.get("type") == "image/svg+xml":
                self.assertEqual(icon["sizes"], "any", icon["src"])
                self.assertTrue(
                    header.lstrip().startswith((b"<svg", b"<?xml")),
                    icon["src"],
                )
            else:
                self.assertEqual(header[:8], b"\x89PNG\r\n\x1a\n", icon["src"])
                self.assertEqual("%sx%s" % struct.unpack(">II", header[16:24]), icon["sizes"], icon["src"])
