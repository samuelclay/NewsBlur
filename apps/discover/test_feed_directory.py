import datetime
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.discover.models import PopularFeed, VerifiedFeed
from apps.rss_feeds.models import Feed
from utils.sentry_filters import scrub_feed_credentials


@override_settings(NEWSBLUR_URL="https://www.newsblur.com")
class Test_FeedDirectory(TestCase):
    path = "/discover/feed_directory/"

    def issue(self):
        output = StringIO()
        call_command("feed_directory", "issue", stdout=output)
        return output.getvalue().strip()

    def catalog(self, address, **kwargs):
        return PopularFeed.objects.create(feed_url=address, feed_type="rss", category="news", **kwargs)

    def test_issued_url_loses_access_on_rotation_or_revocation(self):
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.assertEqual(self.client.get(self.path, {"token": "incorrect"}).status_code, 403)
        first = self.issue()
        self.assertEqual(self.client.get(first).status_code, 200)
        second = self.issue()
        self.assertEqual(self.client.get(first).status_code, 403)
        self.assertEqual(self.client.get(second).status_code, 200)
        call_command("feed_directory", "revoke", stdout=StringIO())
        self.assertEqual(self.client.get(second).status_code, 403)

    def test_link_is_private_even_in_request_logs(self):
        link = self.issue()
        token = parse_qs(urlsplit(link).query)["token"][0]
        response = self.client.get(link, RAW_URI=link, HTTP_REFERER=link)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        request = response.wsgi_request
        self.assertNotIn(token, request.get_full_path())
        self.assertNotIn("token", request.GET)
        for key in ("RAW_URI", "QUERY_STRING", "HTTP_REFERER"):
            self.assertNotIn(token, request.META.get(key, ""))

    def test_sentry_cannot_recover_the_link_from_the_early_wsgi_snapshot(self):
        link = self.issue()
        token = parse_qs(urlsplit(link).query)["token"][0]
        snapshot = {
            "method": "GET",
            "url": link,
            "query_string": urlsplit(link).query,
            "headers": {"Referer": link},
            "env": {"RAW_URI": link},
        }
        frame = {"module": "apps.discover.feed_directory", "vars": {"next_url": link}}
        error = {"type": "TimeoutError", "stacktrace": {"frames": [frame]}}
        for event in ({"exception": {"values": [error]}}, {"type": "transaction"}):
            report = scrub_feed_credentials(dict(event, request=snapshot.copy()), {})
            self.assertNotIn(token, str(report))
            self.assertIn(self.path, report["request"]["url"])
            if "exception" in event:
                self.assertEqual(report["exception"]["values"][0]["type"], "TimeoutError")

    def test_only_public_catalog_addresses_are_returned(self):
        public = "http://publisher.example.com/rss.xml"
        self.catalog(public, subscriber_count=0)
        self.catalog("https://example.com/retired", is_active=False)
        PopularFeed.objects.create(feed_url="https://example.com/audio", feed_type="podcast")
        parent = Feed.objects.create(feed_address=public)
        branch = Feed.objects.create(feed_address="https://example.com/copy", branch_from_feed=parent)
        self.catalog(branch.feed_address, feed=branch)
        for address in [
            "privatefeed:opaque",
            "https://reader:pw@example.com/feed",
            "https://example.com/feed?key=abc",
            "https://example.com/private/feed",
            "https://example.com/feed/0123456789abcdef0123456789abcdef",
            "https://example.com/feed#secret",
            "https://rss.uptimerobot.com/status",
            "http://127.0.0.1/feed",
        ]:
            self.catalog(address)
        response = self.client.get(self.issue())
        self.assertEqual(response.json(), {"feeds": [public], "next": None})

    def test_paging_merges_sources_once_and_does_not_skip_after_a_removal(self):
        url = self.issue()
        addresses = ["https://example.com/" + name for name in ("arts", "business", "culture", "weather")]
        self.catalog(addresses[0])
        self.catalog(addresses[2])
        self.catalog(addresses[3])
        for address in addresses[1:3]:
            Feed.objects.create(feed_address=address, num_subscribers=3)
            VerifiedFeed.objects.create(feed_url=address, verified_at=timezone.now())
        self.catalog("https://example.com/blog?private=yes")
        first = self.client.get(url + "&limit=2").json()
        self.assertEqual(first["feeds"], addresses[:2])
        link = urlsplit(first["next"])
        self.assertEqual((link.scheme, link.netloc, link.path), ("https", "www.newsblur.com", self.path))
        PopularFeed.objects.filter(feed_url=addresses[0]).delete()
        second = self.client.get(first["next"])
        self.assertEqual(second.json(), {"feeds": addresses[2:], "next": None})
        for limit in ("0", "-1", "1001", "abc"):
            self.assertEqual(self.client.get(url + "&limit=" + limit).status_code, 400)

    @patch("apps.discover.management.commands.feed_directory.read_response")
    def test_verification_needs_an_exact_publisher_link_and_current_eligibility(self, read):
        url = self.issue()
        root = "https://press.example.com/"
        public = Feed.objects.create(feed_address=root + "daily.xml", num_subscribers=3)
        Feed.objects.create(feed_address=root + "daily.xml/archive", num_subscribers=5)
        Feed.objects.create(feed_address=root + "members.xml", num_subscribers=2)
        Feed.objects.create(feed_address=root + "copy.xml", num_subscribers=4, branch_from_feed=public)
        response = SimpleNamespace(url=root, status_code=200)
        read.return_value = (
            response,
            b"""
            <link rel="alternate" type="application/rss+xml" href="/daily.xml">
            <link rel="alternate" type="application/atom+xml" href="/members.xml">
            <link rel="alternate" type="application/rss+xml" href="/copy.xml">""",
        )

        def addresses():
            return self.client.get(url).json()["feeds"]

        self.assertEqual(addresses(), [])
        call_command("feed_directory", "verify", stdout=StringIO())
        self.assertEqual(addresses(), [public.feed_address])
        Feed.objects.filter(pk=public.pk).update(num_subscribers=2)
        self.assertEqual(addresses(), [])
        Feed.objects.filter(pk=public.pk).update(num_subscribers=3)
        VerifiedFeed.objects.update(verified_at=timezone.now() - datetime.timedelta(days=31))
        self.assertEqual(addresses(), [])
        call_command("feed_directory", "verify", stdout=StringIO())
        self.assertEqual(addresses(), [public.feed_address])
        read.return_value = (
            response,
            b'<base href="https://elsewhere.example.com/"><link rel="alternate" type="application/rss+xml" href="/daily.xml">',
        )
        call_command("feed_directory", "verify", stdout=StringIO())
        self.assertEqual(addresses(), [])

    def test_private_rows_cannot_hide_later_pages(self):
        PopularFeed.objects.bulk_create(
            [
                PopularFeed(feed_url=f"https://example.com/alerts?user={n}", feed_type="rss")
                for n in range(130)
            ]
        )
        self.catalog("https://example.com/local")
        self.catalog("https://example.com/world")
        url = self.issue()
        page = self.client.get(url + "&limit=1").json()
        self.assertEqual(page["feeds"], ["https://example.com/local"])
        self.assertEqual(
            self.client.get(page["next"]).json(),
            {"feeds": ["https://example.com/world"], "next": None},
        )

    @patch("apps.discover.management.commands.feed_directory.read_response")
    def test_resume_skips_the_catalog_and_checks_the_next_publisher_without_reader_urls(self, read):
        root = "https://local.example.com/"
        first = Feed.objects.create(feed_address=root + "one", num_subscribers=3)
        catalog = Feed.objects.create(feed_address=root + "catalog", num_subscribers=10)
        self.catalog(catalog.feed_address, feed=catalog)
        second = Feed.objects.create(feed_address=root + "two", num_subscribers=3)
        Feed.objects.create(feed_address=root + "three", num_subscribers=3)
        read.return_value = (
            SimpleNamespace(url=root, status_code=200),
            b"""
            <link rel="alternate" type="application/atom+xml" href="one">
            <link rel="alternate" type="application/atom+xml" href="two">
            <link rel="alternate" type="application/atom+xml" href="three">""",
        )
        call_command("feed_directory", "verify", after_id=first.pk, limit=1, stdout=StringIO())
        self.assertEqual(list(VerifiedFeed.objects.values_list("feed_url", flat=True)), [second.feed_address])
        self.assertEqual(read.call_args.args[0], root)
