import ipaddress
import json
from unittest.mock import patch

import requests
import sentry_sdk
from django.contrib.auth.models import User
from django.test import TransactionTestCase
from sentry_sdk.integrations.django import DjangoIntegration

from apps.reader.models import StandardEbooksAccess
from apps.rss_feeds.models import Feed
from utils.feed_fetcher import FEED_ERRHTTP, FEED_OK, FetchFeed
from utils.sentry_filters import scrub_feed_credentials


class Test_StandardEbooks(TransactionTestCase):
    collection = "https://standardebooks.org/feeds/atom/collections/martian"
    email = "patron+books@example.org"

    def setUp(self):
        self.user = User.objects.create_user("martian")
        self.client.force_login(self.user)
        for target in (
            "apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers",
            "apps.search.models.MUserSearch.schedule_index_feeds_for_search",
            "apps.social.models.MActivity.new_feed_subscription",
            "apps.statistics.rtrending_subscriptions.RTrendingSubscription.add_subscription",
        ):
            mock = patch(target)
            mock.start()
            self.addCleanup(mock.stop)
        dns = patch(
            "utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")}
        )
        dns.start()
        self.addCleanup(dns.stop)
        outbound = patch("requests.adapters.HTTPAdapter.send", side_effect=self.publisher)
        self.send = outbound.start()
        self.addCleanup(outbound.stop)
        self.redirect = False

    def publisher(self, request, **kwargs):
        self.assertEqual(request.url, self.collection)
        response = requests.Response()
        response.url = request.url
        response.request = request
        response.status_code = 401
        response.headers["WWW-Authenticate"] = 'Basic realm="Patrons"'
        response._content = b"<html>Sign in</html>"
        auth = requests.auth.HTTPBasicAuth(self.email, "")
        expected = requests.Request("GET", self.collection, auth=auth).prepare().headers["Authorization"]
        if request.headers.get("Authorization") == expected:
            if self.redirect:
                response.status_code = 302
                response.headers["Location"] = "https://other.example/collect"
            else:
                response.status_code = 200
                response._content = b'<feed xmlns="http://www.w3.org/2005/Atom"><title>Martian</title></feed>'
        return response

    def add(self, **params):
        with patch.object(Feed, "update", autospec=True, side_effect=lambda feed, **kw: feed):
            response = self.client.post("/reader/add_url", {"url": self.collection, **params})
        self.assertNotIn(self.email, response.content.decode())
        return json.loads(response.content)

    def test_add_and_refresh_private_collection(self):
        denied = self.add()
        self.assertTrue(denied["standardebooks"])
        self.assertFalse(self.user.subscriptions.exists())
        added = self.add(standardebooks_email=self.email)
        self.assertEqual(added["code"], 1)
        feed = self.user.subscriptions.get().feed
        self.assertNotIn("patron", feed.feed_address)
        self.assertTrue(feed.is_private_branch)
        self.assertNotIn(self.email.encode(), bytes(StandardEbooksAccess.objects.get().encrypted_email))
        self.assertEqual(
            self.add(url=self.collection.replace("://", "://patron+books%40example.org@"))["feed"]["id"],
            feed.pk,
        )
        status, parsed = FetchFeed(feed.pk, {"force": True}).fetch()
        self.assertEqual(status, FEED_OK)
        self.assertEqual(parsed.feed.title, "Martian")
        self.send.reset_mock()
        self.redirect = True
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        self.assertEqual(self.send.call_count, 1)
        self.user.subscriptions.all().delete()
        self.assertFalse(StandardEbooksAccess.objects.exists())
        self.send.reset_mock()
        self.assertEqual(FetchFeed(feed.pk, {}).fetch()[0], FEED_ERRHTTP)
        self.send.assert_not_called()

    def test_rejected_credentials_never_subscribe_or_reach_a_proxy(self):
        with patch("utils.feed_fetcher.fetch_url_with_scrapingbee") as proxy:
            result = self.add(standardebooks_email="wrong@example.org")
            self.assertEqual(result["code"], -1)
            self.assertTrue(result["requires_feed_auth"])
            self.assertFalse(self.user.subscriptions.exists())
            proxy.assert_not_called()

    def test_accounts_cannot_reuse_another_readers_credential(self):
        self.add(standardebooks_email=self.email)
        feed = self.user.subscriptions.get().feed
        other = User.objects.create_user("venus", is_staff=True)
        self.client.force_login(other)
        self.assertEqual(self.client.get(f"/reader/feed/{feed.pk}").status_code, 404)
        self.assertEqual(self.add()["code"], -1)
        self.assertEqual(self.add(url=feed.feed_address)["code"], -1)
        self.assertFalse(other.subscriptions.exists())
        self.add(standardebooks_email=self.email)
        self.assertNotEqual(other.subscriptions.get().feed_id, feed.pk)

    def test_sign_in_fields_do_not_reach_request_logs(self):
        with self.settings(DEBUG=True), patch("utils.log.debug") as debug, patch("utils.log.user") as user:
            self.add(standardebooks_email=self.email)
            self.add(url=self.collection.replace("://", "://patron+books%40example.org@"))
        self.assertNotIn("patron+books", str(debug.call_args_list) + str(user.call_args_list))

    def test_exception_reports_exclude_sign_in_fields(self):
        events = []
        client = sentry_sdk.Client(
            dsn="https://key@sentry.example.com/1",
            transport=events.append,
            integrations=[DjangoIntegration()],
            auto_enabling_integrations=False,
            send_default_pii=True,
            before_send=scrub_feed_credentials,
        )
        with sentry_sdk.Hub(client), patch(
            "apps.reader.standard_ebooks.safe_requests_get", side_effect=RuntimeError("publisher offline")
        ):
            with self.assertRaises(RuntimeError):
                self.client.post(
                    "/reader/add_url/", {"url": self.collection, "standardebooks_email": self.email}
                )
        self.assertIn("publisher offline", str(events))
        self.assertNotIn(self.email, str(events))

    def test_email_cannot_be_sent_to_another_destination(self):
        for url in (
            self.collection.replace("https:", "http:"),
            self.collection.replace(".org/", ".org:444/"),
            self.collection.replace(".org/", ".org.example/"),
            self.collection.replace("collections/martian", "../../donations"),
        ):
            with self.subTest(url=url):
                self.assertEqual(self.add(url=url, standardebooks_email=self.email)["code"], -1)
        self.send.assert_not_called()
