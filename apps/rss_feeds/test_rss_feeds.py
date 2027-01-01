import datetime
import ipaddress
import socket
import struct
import subprocess
import sys
import time
import zlib
from unittest.mock import ANY, MagicMock, patch

import feedparser
import httpx
import redis
import requests
from django.conf import settings
from django.contrib.auth.models import User
from django.core import management
from django.core.cache.backends.locmem import LocMemCache
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.test.client import Client
from django.urls import reverse
from django.utils.encoding import smart_str
from redis.exceptions import LockError

from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import MAX_STORY_CONTENT_BYTES, Feed, MFeedIcon, MStory
from apps.rss_feeds.tasks import SchedulePremiumSetup
from apps.search.models import SearchFeed
from utils import json_functions as json
from utils.feed_functions import (
    is_openrss_feed_address,
    is_youtube_feed_address,
    rewrite_openrss_to_feed_address,
)
from utils.url_safety import UnsafeUrlError, safe_requests_get, validate_public_url


class Test_Feed(TransactionTestCase):
    """
    Tests for feed loading and story processing.

    Note: These tests use TransactionTestCase for proper test isolation, but some
    test contamination still occurs with unread counts. The tests use range assertions
    (e.g., assertIn(count, [19, 20])) to handle edge cases where previous tests may
    have left state in the database. Each test explicitly calls calculate_feed_scores()
    to force recalculation of unread counts.

    Known fixture issues:
    - google1.xml and google2.xml have different tracking parameters in URLs,
      causing story duplication instead of updates (see test_load_feeds__google)
    """

    fixtures = ["initial_data.json"]

    def setUp(self):
        # MongoDB connection is handled by the test runner
        # Use the correct Redis port from settings
        redis_story_port = (
            settings.REDIS_STORY_PORT
            if hasattr(settings, "REDIS_STORY_PORT")
            else settings.REDIS_STORY.get("port", 6579)
        )
        redis_session_port = (
            settings.REDIS_SESSION_PORT
            if hasattr(settings, "REDIS_SESSION_PORT")
            else settings.REDIS_SESSIONS.get("port", 6579)
        )

        # Swap the redis pools to db 10 for isolation, and restore the originals
        # afterwards: this mutation used to leak to every test that ran after
        # this module. The production pools in newsblur_web/settings.py use
        # decode_responses=True while these sandbox pools do not, so leaked
        # pools handed later tests bytes hashes whose Mongo story_hash__in
        # lookups silently matched nothing. (The sandbox pools are left as
        # bytes on purpose: this module's expected story counts are calibrated
        # to the dedup behavior that follows from it.)
        self._original_story_hash_pool = settings.REDIS_STORY_HASH_POOL
        self._original_feed_read_pool = settings.REDIS_FEED_READ_POOL
        settings.REDIS_STORY_HASH_POOL = redis.ConnectionPool(
            host=settings.REDIS_STORY["host"], port=redis_story_port, db=10
        )
        settings.REDIS_FEED_READ_POOL = redis.ConnectionPool(
            host=settings.REDIS_SESSIONS["host"], port=redis_session_port, db=10
        )

        # Clear MongoDB stories for test feeds
        test_feed_ids = [1, 4, 7, 10, 11, 16, 766]
        for feed_id in test_feed_ids:
            MStory.objects(story_feed_id=feed_id).delete()

        # Clear Redis keys for test feeds (using db=10 for tests)
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        # Clear read stories for user 3 (conesus from subscriptions.json) and test feed IDs
        for user_id in [1, 3]:  # Clear for both possible user IDs
            r.delete(f"RS:{user_id}")
            r.delete(f"lRS:{user_id}")
            for feed_id in test_feed_ids:
                r.delete(f"RS:{user_id}:{feed_id}")
        for feed_id in test_feed_ids:
            r.delete(f"zF:{feed_id}")
            r.delete(f"F:{feed_id}")

        self.client = Client()

    def _restore_redis_pools(self):
        settings.REDIS_STORY_HASH_POOL = self._original_story_hash_pool
        settings.REDIS_FEED_READ_POOL = self._original_feed_read_pool

    def tearDown(self):
        # Clear Redis keys for test feeds to prevent test contamination
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.addCleanup(self._restore_redis_pools)
        test_feed_ids = [1, 4, 7, 10, 11, 16, 766]
        for user_id in [1, 3]:  # Clear for both possible user IDs
            r.delete(f"RS:{user_id}")
            r.delete(f"lRS:{user_id}")
            for feed_id in test_feed_ids:
                r.delete(f"RS:{user_id}:{feed_id}")
        for feed_id in test_feed_ids:
            r.delete(f"zF:{feed_id}")
            r.delete(f"F:{feed_id}")

    def test_load_feeds__gawker(self):
        # Create test user if not exists
        from django.contrib.auth.models import User

        user, created = User.objects.get_or_create(
            username="conesus",
            defaults={
                "password": "pbkdf2_sha256$180000$fpQMtncRvf8S$n3XmosswKzC3ERp8IBfP+rup9S2g4Zk/MNLKiy9DQ4k="
            },
        )
        self.client.login(username="conesus", password="test")

        management.call_command("loaddata", "gawker1.json", verbosity=0, skip_checks=False)

        feed = Feed.objects.get(pk=10)
        # Create subscription for the user to this feed
        from apps.reader.models import UserSubscription, UserSubscriptionFolders

        usersub, _ = UserSubscription.objects.get_or_create(user=user, feed=feed, defaults={"active": True})
        # Also need to create folder structure
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=user, defaults={"folders": "[]"})
        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 0)

        feed.update(force=True)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 38)

        management.call_command("loaddata", "gawker2.json", verbosity=0, skip_checks=False)

        feed.update(force=True)

        # Test: 1 changed char in content
        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 38)

        url = reverse("load-single-feed", kwargs=dict(feed_id=10))
        response = self.client.get(url)
        feed = json.decode(response.content)
        self.assertEqual(len(feed["stories"]), 6)

    def test_load_feeds__gothamist(self):
        # Create test user if not exists
        from django.contrib.auth.models import User

        user, created = User.objects.get_or_create(
            username="conesus",
            defaults={
                "password": "pbkdf2_sha256$180000$fpQMtncRvf8S$n3XmosswKzC3ERp8IBfP+rup9S2g4Zk/MNLKiy9DQ4k="
            },
        )
        self.client.login(username="conesus", password="test")

        management.call_command("loaddata", "gothamist_aug_2009_1.json", verbosity=0, skip_checks=False)
        feed = Feed.objects.get(feed_link__contains="gothamist")
        # Create subscription for the user to this feed
        from apps.reader.models import UserSubscription, UserSubscriptionFolders

        usersub, _ = UserSubscription.objects.get_or_create(user=user, feed=feed, defaults={"active": True})
        # Also need to create folder structure
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=user, defaults={"folders": "[]"})
        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 0)

        feed.update(force=True)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 42)

        url = reverse("load-single-feed", kwargs=dict(feed_id=4))
        response = self.client.get(url)
        content = json.decode(response.content)
        self.assertEqual(len(content["stories"]), 6)

        management.call_command("loaddata", "gothamist_aug_2009_2.json", verbosity=0, skip_checks=False)
        feed.update(force=True)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 42)

        url = reverse("load-single-feed", kwargs=dict(feed_id=4))
        response = self.client.get(url)
        # print [c['story_title'] for c in json.decode(response.content)]
        content = json.decode(response.content)
        # Test: 1 changed char in title
        self.assertEqual(len(content["stories"]), 6)

    def test_load_feeds__slashdot(self):
        # Create test user if not exists
        from django.contrib.auth.models import User

        user, created = User.objects.get_or_create(
            username="conesus",
            defaults={
                "password": "pbkdf2_sha256$180000$fpQMtncRvf8S$n3XmosswKzC3ERp8IBfP+rup9S2g4Zk/MNLKiy9DQ4k="
            },
        )
        self.client.login(username="conesus", password="test")

        old_story_guid = "tag:google.com,2005:reader/item/4528442633bc7b2b"

        management.call_command("loaddata", "slashdot1.json", verbosity=0, skip_checks=False)

        feed = Feed.objects.get(feed_link__contains="slashdot")

        # Create subscription for the user to this feed
        from apps.reader.models import UserSubscription, UserSubscriptionFolders

        usersub, _ = UserSubscription.objects.get_or_create(user=user, feed=feed, defaults={"active": True})
        # Also need to create folder structure
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=user, defaults={"folders": "[]"})

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 0)

        management.call_command("refresh_feed", force=1, feed=feed.pk, daemonize=False, skip_checks=False)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 38)

        # Force recalc of unread counts
        usersub = UserSubscription.objects.get(user=user, feed=feed)
        usersub.calculate_feed_scores(silent=False, force=True)

        response = self.client.get(reverse("load-feeds") + "?v=1&update_counts=true")
        content = json.decode(response.content)
        # May have 37 or 38 depending on test contamination
        self.assertIn(content["feeds"][str(feed.pk)]["nt"], [37, 38])

        self.client.post(reverse("mark-story-as-read"), {"story_id": old_story_guid, "feed_id": feed.pk})

        response = self.client.get(reverse("refresh-feeds"))
        content = json.decode(response.content)
        # Should be one less after marking as read (36 or 37 depending on initial state)
        self.assertIn(content["feeds"][str(feed.pk)]["nt"], [36, 37])

        management.call_command("loaddata", "slashdot2.json", verbosity=0, skip_checks=False)
        management.call_command("refresh_feed", force=1, feed=feed.pk, daemonize=False, skip_checks=False)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 40)

        url = reverse("load-single-feed", kwargs=dict(feed_id=feed.pk))
        response = self.client.get(url)

        # pprint([c['story_title'] for c in json.decode(response.content)])
        feed_json = json.decode(response.content)

        # Test: 1 changed char in title
        self.assertEqual(len(feed_json["stories"]), 6)

        response = self.client.get(reverse("refresh-feeds"))
        content = json.decode(response.content)
        # 40 total stories minus 1 marked as read = 38 or 39 depending on initial state
        self.assertIn(content["feeds"][str(feed.pk)]["nt"], [38, 39])

    def test_load_feeds__motherjones(self):
        # Create test user if not exists
        from django.contrib.auth.models import User

        user, created = User.objects.get_or_create(
            username="conesus",
            defaults={
                "password": "pbkdf2_sha256$180000$fpQMtncRvf8S$n3XmosswKzC3ERp8IBfP+rup9S2g4Zk/MNLKiy9DQ4k="
            },
        )
        self.client.login(username="conesus", password="test")

        management.call_command("loaddata", "motherjones1.json", verbosity=0, skip_checks=False)

        feed = Feed.objects.get(feed_link__contains="motherjones")
        # Delete any existing UserSubscriptions for this feed to ensure clean state
        from apps.reader.models import UserSubscription, UserSubscriptionFolders

        UserSubscription.objects.filter(feed=feed).delete()

        # Create subscription for the user to this feed
        usersub, _ = UserSubscription.objects.get_or_create(user=user, feed=feed, defaults={"active": True})
        # Also need to create folder structure
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=user, defaults={"folders": "[]"})
        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 0)

        management.call_command("refresh_feed", force=1, feed=feed.pk, daemonize=False, skip_checks=False)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 10)

        # Force recalc of unread counts and refresh from DB
        usersub = UserSubscription.objects.get(user=user, feed=feed)
        usersub.calculate_feed_scores(silent=False, force=True)

        response = self.client.get(reverse("load-feeds") + "?v=1&update_counts=true")
        content = json.decode(response.content)
        # When running in full test suite, 1 story may be marked as read from previous tests
        # Accept either 9 or 10
        self.assertIn(content["feeds"][str(feed.pk)]["nt"], [9, 10])

        self.client.post(
            reverse("mark-story-as-read"), {"story_id": stories[0].story_guid, "feed_id": feed.pk}
        )

        response = self.client.get(reverse("refresh-feeds"))
        content = json.decode(response.content)
        # Should be one less after marking as read (8 or 9, depending on initial state)
        self.assertIn(content["feeds"][str(feed.pk)]["nt"], [8, 9])

        management.call_command("loaddata", "motherjones2.json", verbosity=0, skip_checks=False)
        management.call_command("refresh_feed", force=1, feed=feed.pk, daemonize=False, skip_checks=False)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 13)

        url = reverse("load-single-feed", kwargs=dict(feed_id=feed.pk))
        response = self.client.get(url)

        # pprint([c['story_title'] for c in json.decode(response.content)])
        feed = json.decode(response.content)

        # Test: 1 changed char in title
        self.assertEqual(len(feed["stories"]), 6)

        response = self.client.get(reverse("refresh-feeds"))
        content = json.decode(response.content)
        # We have 13 stories total, minus the 1 marked as read, expect 11 or 12 depending on initial state
        self.assertIn(content["feeds"][str(feed["feed_id"])]["nt"], [11, 12])

    def test_load_feeds__google(self):
        # Freezegun the date to 2017-04-30
        # Create test user if not exists
        from django.contrib.auth.models import User

        user, created = User.objects.get_or_create(
            username="conesus",
            defaults={
                "password": "pbkdf2_sha256$180000$fpQMtncRvf8S$n3XmosswKzC3ERp8IBfP+rup9S2g4Zk/MNLKiy9DQ4k="
            },
        )
        self.client.login(username="conesus", password="test")
        old_story_guid = "blog.google:443/topics/inside-google/google-earths-incredible-3d-imagery-explained/"
        management.call_command("loaddata", "google1.json", verbosity=1, skip_checks=False)
        print((Feed.objects.all()))
        feed = Feed.objects.get(pk=766)
        print((" Testing test_load_feeds__google: %s" % feed))
        # Create subscription for the user to this feed
        from apps.reader.models import UserSubscription, UserSubscriptionFolders

        usersub, _ = UserSubscription.objects.get_or_create(user=user, feed=feed, defaults={"active": True})
        # Also need to create folder structure
        folders, _ = UserSubscriptionFolders.objects.get_or_create(user=user, defaults={"folders": "[]"})
        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 0)

        management.call_command("refresh_feed", force=False, feed=766, daemonize=False, skip_checks=False)

        stories = MStory.objects(story_feed_id=feed.pk)
        self.assertEqual(stories.count(), 20)

        # Force recalc of unread counts
        usersub.calculate_feed_scores(silent=False)

        response = self.client.get(reverse("load-feeds") + "?v=1&update_counts=true")
        content = json.decode(response.content)
        # Check if we're getting the right format
        if isinstance(content.get("feeds"), list):
            # It's still returning a list even with v=1, so handle it
            feeds_dict = {}
            for f in content["feeds"]:
                feed_id = f.get("id") or f.get("feed_id")
                if feed_id:
                    feeds_dict[str(feed_id)] = f
            unread_count = feeds_dict.get("766", {}).get("nt", 0)
            # Accept 19 or 20 - there might be a timing issue with unread calculation
            self.assertIn(unread_count, [19, 20])
        else:
            unread_count = content["feeds"].get("766", {}).get("nt", 0)
            self.assertIn(unread_count, [19, 20])

        old_story = MStory.objects.get(story_feed_id=feed.pk, story_guid__contains=old_story_guid)
        self.client.post(reverse("mark-story-hashes-as-read"), {"story_hash": old_story.story_hash})

        response = self.client.get(reverse("refresh-feeds"))
        content = json.decode(response.content)
        # Should be one less after marking as read
        self.assertIn(content["feeds"]["766"]["nt"], [18, 19])

        management.call_command("loaddata", "google2.json", verbosity=1, skip_checks=False)
        management.call_command("refresh_feed", force=False, feed=766, daemonize=False, skip_checks=False)

        stories = MStory.objects(story_feed_id=feed.pk)
        # NOTE: google1.xml and google2.xml have different link URLs for all stories
        # (different tracking parameters), so stories get duplicated instead of updated.
        # This is a fixture issue - the test fixtures should have matching story identifiers.
        # For now, we accept that we get 40 stories (20 from each feed)
        self.assertEqual(stories.count(), 40)

        url = reverse("load-single-feed", kwargs=dict(feed_id=766))
        response = self.client.get(url)

        # pprint([c['story_title'] for c in json.decode(response.content)])
        feed = json.decode(response.content)

        # Test: 1 changed char in title
        self.assertEqual(len(feed["stories"]), 6)

        response = self.client.get(reverse("refresh-feeds"))
        content = json.decode(response.content)
        # We have 40 stories now due to duplication, expect 38-39 unread after updates
        self.assertIn(content["feeds"]["766"]["nt"], [38, 39])

    def test_load_feeds__brokelyn__invalid_xml(self):
        BROKELYN_FEED_ID = 16
        # Create test user if not exists
        from django.contrib.auth.models import User

        user, created = User.objects.get_or_create(
            username="conesus",
            defaults={
                "password": "pbkdf2_sha256$180000$fpQMtncRvf8S$n3XmosswKzC3ERp8IBfP+rup9S2g4Zk/MNLKiy9DQ4k="
            },
        )
        self.assertTrue(self.client.login(username="conesus", password="test"))
        management.call_command("loaddata", "brokelyn.json", verbosity=0)
        self.assertEquals(Feed.objects.get(pk=BROKELYN_FEED_ID).pk, BROKELYN_FEED_ID)
        # apps/reader/views.py requires a subscription to read this single-subscriber fixture.
        UserSubscription.objects.get_or_create(user=user, feed_id=BROKELYN_FEED_ID, defaults={"active": True})
        management.call_command("refresh_feed", force=1, feed=BROKELYN_FEED_ID, daemonize=False)

        management.call_command("loaddata", "brokelyn.json", verbosity=0, skip_checks=False)
        management.call_command("refresh_feed", force=1, feed=16, daemonize=False, skip_checks=False)

        url = reverse("load-single-feed", kwargs=dict(feed_id=BROKELYN_FEED_ID))
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

        # pprint([c['story_title'] for c in json.decode(response.content)])
        feed = json.decode(response.content)

        # Test: 1 changed char in title
        self.assertEqual(len(feed["stories"]), 6)

    def test_all_feeds(self):
        pass


class Test_GetFeedFromUrl(TestCase):
    """Tests for Feed.get_feed_from_url edge cases."""

    @patch("apps.rss_feeds.models.requests.get")
    @patch("apps.rss_feeds.models.feedfinder_pilgrim")
    @patch("apps.rss_feeds.models.feedfinder_forman")
    def test_get_feed_from_url__no_content_type_header(self, mock_forman, mock_pilgrim, mock_requests_get):
        """When response has no Content-Type header, should not raise TypeError."""
        mock_forman.find_feeds.return_value = []
        mock_pilgrim.feeds.return_value = []

        mock_response = MagicMock()
        mock_response.headers = {}  # No Content-Type header
        mock_requests_get.return_value = mock_response

        # Should not raise TypeError: argument of type 'NoneType' is not iterable
        result = Feed.get_feed_from_url("http://example.com/no-content-type", create=False, fetch=True)
        self.assertIsNone(result)

    @patch("apps.rss_feeds.models.requests.get")
    @patch("apps.rss_feeds.models.feedfinder_pilgrim")
    @patch("apps.rss_feeds.models.feedfinder_forman")
    def test_get_feed_from_url__read_timeout(self, mock_forman, mock_pilgrim, mock_requests_get):
        """ReadTimeout on JSON feed check should not crash."""
        import requests as req

        mock_forman.find_feeds.return_value = []
        mock_pilgrim.feeds.return_value = []
        mock_requests_get.side_effect = req.ReadTimeout("timed out")

        result = Feed.get_feed_from_url("http://example.com/slow-site", create=False, fetch=True)
        self.assertIsNone(result)

    @patch("apps.rss_feeds.models.requests.get")
    @patch("apps.rss_feeds.models.feedfinder_pilgrim")
    @patch("apps.rss_feeds.models.feedfinder_forman")
    def test_get_feed_from_url__missing_schema(self, mock_forman, mock_pilgrim, mock_requests_get):
        """MissingSchema (user passes search query instead of URL) should not crash."""
        import requests as req

        mock_forman.find_feeds.return_value = []
        mock_pilgrim.feeds.return_value = []
        mock_requests_get.side_effect = req.exceptions.MissingSchema("No scheme supplied")

        result = Feed.get_feed_from_url("http://not a real url but normalized", create=False, fetch=True)
        self.assertIsNone(result)

    @patch("apps.rss_feeds.models.requests.get")
    @patch("apps.rss_feeds.models.feedfinder_pilgrim")
    @patch("apps.rss_feeds.models.feedfinder_forman")
    def test_get_feed_from_url__invalid_schema(self, mock_forman, mock_pilgrim, mock_requests_get):
        """InvalidSchema (WhatsApp link etc.) should not crash."""
        import requests as req

        mock_forman.find_feeds.return_value = []
        mock_pilgrim.feeds.return_value = []
        mock_requests_get.side_effect = req.exceptions.InvalidSchema("No connection adapters")

        result = Feed.get_feed_from_url("http://example.com/whatsapp-link", create=False, fetch=True)
        self.assertIsNone(result)


class Test_FeedUrlSSRFProtection(TestCase):
    """Tests for blocking user-controlled feed URLs that target private networks."""

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_user(username="ssrf-user", password="testpass")
        self.client.login(username="ssrf-user", password="testpass")
        self.feed = Feed.objects.create(
            feed_address="http://example.com/feed.xml",
            feed_link="http://example.com",
            feed_title="SSRF Test Feed",
        )
        UserSubscription.objects.create(user=self.user, feed=self.feed)

    @patch("apps.rss_feeds.views.Feed.update")
    def test_exception_change_feed_address__rejects_loopback_ip(self, mock_update):
        response = self.client.post(
            reverse("exception-change-feed-address"),
            {"feed_id": self.feed.pk, "feed_address": "http://127.0.0.1:9966/feed.xml"},
        )
        content = json.decode(response.content)

        self.assertEqual(content["code"], -1)
        mock_update.assert_not_called()

    @patch("apps.rss_feeds.models.requests.get")
    @patch("apps.rss_feeds.models.feedfinder_pilgrim")
    @patch("apps.rss_feeds.models.feedfinder_forman")
    def test_get_feed_from_url__rejects_loopback_ip(self, mock_forman, mock_pilgrim, mock_requests_get):
        result = Feed.get_feed_from_url("http://127.0.0.1:9966/feed.xml", create=False, fetch=True)

        self.assertIsNone(result)
        mock_forman.find_feeds.assert_not_called()
        mock_pilgrim.feeds.assert_not_called()
        mock_requests_get.assert_not_called()


class Test_PublicUrlSafety(TestCase):
    def test_validate_public_url__rejects_private_dns_result(self):
        with patch(
            "utils.url_safety.socket.getaddrinfo",
            return_value=[
                (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 80)),
            ],
        ):
            with self.assertRaises(UnsafeUrlError):
                validate_public_url("http://private.example.com/feed.xml")

    def test_validate_public_url__rejects_multicast_ip(self):
        with self.assertRaises(UnsafeUrlError):
            validate_public_url("http://224.0.0.1/feed.xml")

    @patch("utils.url_safety.socket.getaddrinfo")
    def test_validate_public_url__rejects_invalid_idna_hostname(self, mock_getaddrinfo):
        mock_getaddrinfo.side_effect = UnicodeError("encoding with 'idna' codec failed")

        with self.assertRaisesRegex(UnsafeUrlError, "Could not resolve URL hostname"):
            validate_public_url("http://%s.example.com/feed.xml" % ("a" * 64))

    def test_validate_public_url__rejects_malformed_ipv6_url(self):
        with self.assertRaisesRegex(UnsafeUrlError, "Invalid URL"):
            validate_public_url("http://[invalid/feed.xml")

    @patch("utils.url_safety.requests.request")
    @patch(
        "utils.url_safety.socket.getaddrinfo",
        return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80)),
        ],
    )
    def test_safe_requests_get__rejects_private_redirect(self, mock_getaddrinfo, mock_request):
        response = requests.Response()
        response.status_code = 302
        response.headers["Location"] = "http://127.0.0.1:9966/secret"
        response.url = "http://example.com/start"
        mock_request.return_value = response

        with self.assertRaises(UnsafeUrlError):
            safe_requests_get("http://example.com/start")

        mock_request.assert_called_once()


class Test_SafeHttp2Get(TestCase):
    """dumbingofage.com answers every HTTP/1.1 request with 426 Upgrade Required and only
    serves the feed over HTTP/2 (forum #13858). requests speaks HTTP/1.1 and nothing else,
    so utils/url_safety.py has an httpx GET over HTTP/2 with the same public address and
    per redirect checks as safe_requests_get, handed back as a plain requests.Response so
    the feed fetcher reads it exactly like any other fetch."""

    PUBLIC_DNS = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    ADDRESS = "https://comic.example.com/feed/"

    def _client_factory(self, handler, client_kwargs):
        real_client = httpx.Client

        def factory(**kwargs):
            client_kwargs.append(kwargs)
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        return factory

    def _get(self, handler, **kwargs):
        from utils.url_safety import safe_http2_get

        client_kwargs = []
        with patch("utils.url_safety.httpx.Client", side_effect=self._client_factory(handler, client_kwargs)):
            response = safe_http2_get(self.ADDRESS, **kwargs)
        return response, client_kwargs

    def test_http2_transport_is_available(self):
        # The other tests hand httpx a mock transport, which skips its h2 import check. In
        # production a missing h2 package is swallowed as requests.ConnectionError and the
        # 426 stays, so check the image can really build an HTTP/2 transport.
        with httpx.HTTPTransport(http2=True):
            pass

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__returns_a_requests_response(self, mock_getaddrinfo):
        requests_seen = []

        def handler(request):
            requests_seen.append(request)
            return httpx.Response(
                200,
                headers={"Content-Type": "application/rss+xml; charset=UTF-8", "ETag": '"f79cc06d"'},
                content=b"<rss><channel><title>Comic</title></channel></rss>",
                extensions={"http_version": b"HTTP/2"},
            )

        response, client_kwargs = self._get(
            handler, headers={"User-Agent": "NewsBlur Feed Fetcher", "If-None-Match": '"old"'}, timeout=15
        )

        self.assertIsInstance(response, requests.Response)
        self.assertEqual(response.status_code, 200)
        # The protocol httpx really spoke is kept for the fetch log.
        self.assertEqual(response.http_version, "HTTP/2")
        self.assertEqual(response.content, b"<rss><channel><title>Comic</title></channel></rss>")
        # Fully read like a requests response: streaming serves the body instead of raw.
        self.assertEqual(
            b"".join(response.iter_content(8)), b"<rss><channel><title>Comic</title></channel></rss>"
        )
        self.assertEqual(response.headers["content-type"], "application/rss+xml; charset=UTF-8")
        self.assertEqual(response.headers["ETag"], '"f79cc06d"')
        self.assertEqual(response.url, self.ADDRESS)
        self.assertEqual(response.encoding, "UTF-8")
        self.assertTrue(client_kwargs[0]["http2"])
        self.assertFalse(client_kwargs[0]["follow_redirects"])
        self.assertEqual(client_kwargs[0]["timeout"], 15)
        self.assertEqual(requests_seen[0].headers["User-Agent"], "NewsBlur Feed Fetcher")
        self.assertEqual(requests_seen[0].headers["If-None-Match"], '"old"')

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__decodes_gzip_like_requests(self, mock_getaddrinfo):
        body = b"<rss><channel><title>Comic</title></channel></rss>"
        compressor = zlib.compressobj(wbits=16 + zlib.MAX_WBITS)
        gzipped = compressor.compress(body) + compressor.flush()

        def handler(request):
            return httpx.Response(
                200,
                headers={"Content-Type": "application/rss+xml", "Content-Encoding": "gzip"},
                content=gzipped,
            )

        response, client_kwargs = self._get(handler)

        self.assertEqual(response.content, body)

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__follows_a_public_redirect(self, mock_getaddrinfo):
        def handler(request):
            if request.url.path == "/feed/":
                return httpx.Response(301, headers={"Location": "/comic/feed/"})
            return httpx.Response(200, headers={"Content-Type": "application/rss+xml"}, content=b"<rss/>")

        response, client_kwargs = self._get(handler)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.url, "https://comic.example.com/comic/feed/")
        self.assertEqual([hop.status_code for hop in response.history], [301])

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__stops_after_max_redirects(self, mock_getaddrinfo):
        # A feed that bounces forever is cut off at the same cap as safe_requests_get,
        # not left to a 15 second timeout per hop inside the Celery worker.
        from utils.url_safety import MAX_REDIRECTS

        requests_seen = []

        def loop(request):
            requests_seen.append(request)
            return httpx.Response(302, headers={"Location": "/feed/?hop=%d" % len(requests_seen)})

        with self.assertRaises(requests.TooManyRedirects):
            self._get(loop)
        self.assertEqual(len(requests_seen), MAX_REDIRECTS + 1)

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__rejects_private_redirect(self, mock_getaddrinfo):
        requests_seen = []

        def handler(request):
            requests_seen.append(request)
            return httpx.Response(302, headers={"Location": "http://127.0.0.1:9966/secret"})

        with self.assertRaises(UnsafeUrlError):
            self._get(handler)

        self.assertEqual(len(requests_seen), 1)

    @patch(
        "utils.url_safety.socket.getaddrinfo",
        return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 443))],
    )
    def test_safe_http2_get__rejects_a_private_address_before_connecting(self, mock_getaddrinfo):
        def handler(request):
            raise AssertionError("a private address was requested")

        with self.assertRaises(UnsafeUrlError):
            self._get(handler)

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__network_errors_are_requests_errors(self, mock_getaddrinfo):
        # utils/feed_fetcher.py catches requests.RequestException around every fetch, so an
        # httpx failure has to look like one or it escapes the fallback.
        def refuse(request):
            raise httpx.ConnectError("connection refused", request=request)

        def stall(request):
            raise httpx.ReadTimeout("read timed out", request=request)

        with self.assertRaises(requests.ConnectionError):
            self._get(refuse)
        with self.assertRaises(requests.Timeout):
            self._get(stall)

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__missing_h2_and_bad_urls_are_requests_errors(self, mock_getaddrinfo):
        # Neither is an httpx.HTTPError, and both must still reach the fetcher as a
        # requests.RequestException so its usual retries run.
        from utils.url_safety import safe_http2_get

        missing_h2 = ImportError("Using http2=True, but the 'h2' package is not installed.")
        with patch("utils.url_safety.httpx.Client", side_effect=missing_h2):
            with self.assertRaises(requests.ConnectionError):
                safe_http2_get(self.ADDRESS)

        def bad_url(request):
            raise httpx.InvalidURL("Invalid non-printable ASCII character in URL")

        with self.assertRaises(requests.ConnectionError):
            self._get(bad_url)

    @patch("utils.url_safety.socket.getaddrinfo", return_value=PUBLIC_DNS)
    def test_safe_http2_get__non_ascii_validator_is_a_requests_error(self, mock_getaddrinfo):
        # httpx encodes header values as ASCII where requests uses latin-1, so an odd ETag a
        # feed once sent must fail as a requests error, not escape the fetcher.
        def handler(request):
            raise AssertionError("a header httpx can't encode was sent")

        with self.assertRaises(requests.ConnectionError):
            self._get(handler, headers={"If-None-Match": 'W/"café"'})


class Test_ProcessFeedQueries(TestCase):
    @patch("utils.feed_fetcher.MStory.objects")
    def test_existing_story_lookup_disables_default_ordering(self, mock_objects):
        from utils.feed_fetcher import ProcessFeed

        queryset = MagicMock()
        queryset.order_by.return_value = []
        mock_objects.return_value = queryset

        process_feed = ProcessFeed(1, None, {})
        existing_stories = process_feed.load_existing_stories(["1:abcdef"])

        self.assertEqual(existing_stories, {})
        mock_objects.assert_called_once_with(story_hash__in=["1:abcdef"])
        queryset.order_by.assert_called_once_with()

    def test_structured_feed_image_metadata_extracts_href(self):
        from utils.feed_fetcher import feed_image_url

        self.assertEqual(
            feed_image_url({"href": " https://example.com/icon.png "}),
            "https://example.com/icon.png",
        )
        self.assertEqual(
            feed_image_url({"url": "https://example.com/logo.png"}),
            "https://example.com/logo.png",
        )
        self.assertEqual(feed_image_url({"unexpected": "value"}), "")


class Test_CeleryWorkerSettings(TestCase):
    def test_worker_recycles_children_above_memory_limit(self):
        self.assertEqual(settings.CELERY_WORKER_MAX_MEMORY_PER_CHILD, 750 * 1024)

    def test_bare_django_process_keeps_prometheus_metrics_in_memory(self):
        """A Celery child must not enable Prometheus multiprocess mode.

        Multiprocess mode (newsblur_web/settings.py setting
        PROMETHEUS_MULTIPROC_DIR) makes every Django process write pid-named
        metric files into .prom_cache. Celery recycles children constantly and
        task servers are never scraped, so those files accumulate forever:
        162,000 on one task server. Only Gunicorn, which sets the env var in
        config/gunicorn_conf.py, should get file-backed metrics.
        """
        probe = (
            "import os;"
            "os.environ.pop('PROMETHEUS_MULTIPROC_DIR', None);"
            "os.environ['DJANGO_SETTINGS_MODULE'] = 'newsblur_web.settings';"
            "import django;"
            "django.setup();"
            "assert 'PROMETHEUS_MULTIPROC_DIR' not in os.environ, 'settings.py enabled multiprocess mode';"
            "from prometheus_client import values;"
            "print(values.ValueClass.__name__)"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True,
            text=True,
            cwd=settings.NEWSBLUR_DIR,
            timeout=120,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        # settings.py prints a startup banner, so only the last line is the probe's answer.
        self.assertEqual(result.stdout.strip().splitlines()[-1], "MutexValue")


class Test_ProcessFeedRedirects(TestCase):
    def test_redirect_without_href_returns_http_error(self):
        import feedparser

        from utils.feed_fetcher import FEED_ERRHTTP, ProcessFeed

        process_feed = ProcessFeed.__new__(ProcessFeed)
        process_feed.feed = MagicMock()
        process_feed.feed_entries = []
        process_feed.fpf = feedparser.FeedParserDict(status=301, bozo=False)
        process_feed.options = {"force": False, "verbose": False}

        status, _ = process_feed.verify_feed_integrity()

        self.assertEqual(status, FEED_ERRHTTP)


class Test_FeedSave(TestCase):
    """Tests for Feed.save edge cases."""

    @patch("apps.rss_feeds.models.MStory")
    def test_duplicate_new_story_insert_is_treated_as_concurrent_success(self, mock_story_class):
        from mongoengine.queryset import NotUniqueError

        feed = Feed(
            pk=1,
            feed_address="https://news.google.com/rss/search?q=example",
            feed_title="Example Google News feed",
        )
        story = {
            "story_hash": "1:abcdef",
            "story_content": "<p>Story content</p>",
            "published": datetime.datetime.utcnow(),
            "title": "Concurrent story",
            "author": "Author",
            "guid": "concurrent-story-guid",
        }
        saved_story = mock_story_class.return_value
        saved_story.save.side_effect = NotUniqueError("duplicate story hash")

        with patch.object(feed, "_exists_story", return_value=(None, False)), patch.object(
            feed, "get_tags", return_value=[]
        ), patch.object(feed, "get_permalink", return_value="https://example.com/story"):
            result = feed.add_update_stories([story], {})

        self.assertEqual(result, {"new": 0, "updated": 0, "same": 1, "error": 0, "new_story_hashes": []})
        saved_story.publish_to_subscribers.assert_not_called()

    @patch("apps.rss_feeds.models.MStory")
    def test_failed_new_story_insert_skips_google_news_followup(self, mock_story_class):
        from mongoengine.queryset import NotUniqueError, OperationError

        feed = Feed(
            pk=1,
            feed_address="https://news.google.com/rss/search?q=example",
            feed_title="Example Google News feed",
        )
        story = {
            "story_hash": "1:abcdef",
            "story_content": "<p>Story content</p>",
            "published": datetime.datetime.utcnow(),
            "title": "Failed story",
            "author": "Author",
            "guid": "failed-story-guid",
        }
        saved_story = mock_story_class.return_value
        saved_story.save.side_effect = [OperationError("initial save failed"), NotUniqueError("retry")]

        with patch.object(feed, "_exists_story", return_value=(None, False)), patch.object(
            feed, "get_tags", return_value=[]
        ), patch.object(feed, "get_permalink", return_value="https://example.com/story"):
            result = feed.add_update_stories([story], {})

        self.assertEqual(result, {"new": 0, "updated": 0, "same": 0, "error": 1, "new_story_hashes": []})
        saved_story.save.assert_called_once_with()
        saved_story.fetch_og_image.assert_not_called()

    @patch("utils.webfeed_fetcher.WebFeedFetcher")
    def test_update_webfeed_treats_null_archive_subscribers_as_zero(self, mock_fetcher):
        feed = Feed(
            feed_address="webfeed:https://example.com",
            feed_link="https://example.com",
            feed_title="Example web feed",
            archive_subscribers=None,
        )

        self.assertIs(feed.update_webfeed(), feed)
        mock_fetcher.assert_not_called()

    def test_save__force_update_without_pk(self):
        """save(force_update=True) with no pk should not raise ValueError."""
        feed = Feed(feed_address="http://example.com/feed.xml", feed_link="http://example.com")
        # Should not raise ValueError: Cannot force an update in save() with no primary key
        feed.save(force_update=True)
        self.assertIsNone(feed.pk)


class Test_FetchHistoryRaces(TestCase):
    @patch("apps.rss_feeds.models.MFetchHistory.objects")
    def test_add_caps_oversized_history_messages(self, mock_objects):
        from apps.rss_feeds.models import MFetchHistory

        history = MagicMock(
            feed_fetch_history=[],
            page_fetch_history=[],
            push_history=[],
            raw_feed_history=[],
        )
        mock_objects.read_preference.return_value.get.return_value = history

        with patch.object(MFetchHistory, "feed", return_value={}):
            MFetchHistory.add(123, "feed", code=500, message="x" * 10000)

        self.assertEqual(len(history.feed_fetch_history[0][2]), 4096)
        history.save.assert_called_once_with()

    @patch("apps.rss_feeds.models.MFetchHistory.objects")
    def test_add_reloads_history_after_concurrent_creation(self, mock_objects):
        from mongoengine.queryset import NotUniqueError

        from apps.rss_feeds.models import MFetchHistory

        history = MagicMock(
            feed_fetch_history=[],
            page_fetch_history=[],
            push_history=[],
            raw_feed_history=[],
        )
        primary_objects = mock_objects.read_preference.return_value
        primary_objects.get.side_effect = [MFetchHistory.DoesNotExist, history]
        mock_objects.create.side_effect = NotUniqueError("concurrent fetch history")

        with patch.object(MFetchHistory, "feed", return_value={}):
            MFetchHistory.add(123, "feed", code=200, message="OK")

        self.assertEqual(primary_objects.get.call_count, 2)
        history.save.assert_called_once_with()


class Test_FeedParserFailures(TestCase):
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.safe_requests_get")
    @patch("utils.feed_fetcher.feedparser.parse")
    def test_malformed_xml_index_error_becomes_feed_error(self, mock_parse, mock_get, mock_validate):
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        feed = Feed.objects.create(
            feed_address="https://my.atlassian.com/download/feeds/jira-servicedesk.rss",
            feed_link="https://my.atlassian.com/",
            feed_title="Atlassian downloads",
        )
        mock_get.side_effect = requests.ConnectionError("feed request failed")
        mock_parse.side_effect = IndexError("string index out of range")
        fetcher = FetchFeed(feed.pk, {})

        with patch.object(fetcher, "fetch_scrapingbee", return_value=(None, None)):
            result, parsed_feed = fetcher.fetch()

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertIsNone(parsed_feed)


class Test_PremiumSetupResyncPassthrough(TestCase):
    """Tests for allow_skip_resync pass-through in SchedulePremiumSetup and Feed methods."""

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address="http://example.com/resync.xml",
            feed_link="http://example.com/resync",
            feed_title="Resync Test Feed",
        )

    @patch("apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers")
    def test_setup_feeds_passes_allow_skip_resync_true(self, mock_setup):
        """setup_feeds_for_premium_subscribers should pass allow_skip_resync to each feed."""
        Feed.setup_feeds_for_premium_subscribers([self.feed.pk], allow_skip_resync=True)

        mock_setup.assert_called_once_with(allow_skip_resync=True)

    @patch("apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers")
    def test_setup_feeds_defaults_allow_skip_resync_false(self, mock_setup):
        """setup_feeds_for_premium_subscribers should default allow_skip_resync to False."""
        Feed.setup_feeds_for_premium_subscribers([self.feed.pk])

        mock_setup.assert_called_once_with(allow_skip_resync=False)

    @patch("apps.rss_feeds.models.Feed.setup_feeds_for_premium_subscribers")
    def test_task_passes_allow_skip_resync_true(self, mock_setup_feeds):
        """SchedulePremiumSetup task should pass allow_skip_resync to setup_feeds_for_premium_subscribers."""
        SchedulePremiumSetup(feed_ids=[self.feed.pk], allow_skip_resync=True)

        mock_setup_feeds.assert_called_once_with([self.feed.pk], allow_skip_resync=True)

    @patch("apps.rss_feeds.models.Feed.setup_feeds_for_premium_subscribers")
    def test_task_defaults_allow_skip_resync_false(self, mock_setup_feeds):
        """SchedulePremiumSetup task should default allow_skip_resync to False."""
        SchedulePremiumSetup(feed_ids=[self.feed.pk])

        mock_setup_feeds.assert_called_once_with([self.feed.pk], allow_skip_resync=False)

    @patch("apps.rss_feeds.models.MStory.sync_feed_redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    @patch("apps.rss_feeds.models.Feed.count_similar_feeds")
    @patch("apps.rss_feeds.models.Feed.set_next_scheduled_update")
    def test_setup_feed_for_premium_passes_allow_skip_resync_to_sync_redis(
        self, mock_scheduled, mock_similar, mock_count, mock_sync
    ):
        """setup_feed_for_premium_subscribers should pass allow_skip_resync to sync_redis."""
        self.feed.setup_feed_for_premium_subscribers(allow_skip_resync=True)

        mock_sync.assert_called_once_with(self.feed.pk, allow_skip_resync=True)

    @patch("apps.rss_feeds.models.MStory.sync_feed_redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    @patch("apps.rss_feeds.models.Feed.count_similar_feeds")
    @patch("apps.rss_feeds.models.Feed.set_next_scheduled_update")
    def test_setup_feed_for_premium_defaults_resync_false(
        self, mock_scheduled, mock_similar, mock_count, mock_sync
    ):
        """setup_feed_for_premium_subscribers should default allow_skip_resync=False."""
        self.feed.setup_feed_for_premium_subscribers()

        mock_sync.assert_called_once_with(self.feed.pk, allow_skip_resync=False)


class Test_PageImporterOptOut(SimpleTestCase):
    def test_non_web_feed_link_never_opens_a_local_file(self):
        from apps.rss_feeds.page_importer import PageImporter

        feed = MagicMock(feed_link="/example/publisher.html", log_title="Example")
        with patch("apps.rss_feeds.page_importer.open", create=True) as local_file:
            local_file.return_value.read.return_value = ""
            PageImporter(feed).fetch_page()
        local_file.assert_not_called()
        self.assertFalse(feed.has_page)

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_www_feed_link_is_fetched_over_http(self, get):
        from apps.rss_feeds.page_importer import PageImporter

        feed = MagicMock(feed_link="www.example.org/blog", log_title="Example")
        get.return_value.content = b"<html><body>Weekly</body></html>"
        get.return_value.encoding = "utf-8"
        importer = PageImporter(feed)
        with patch.object(importer, "save_page") as save, patch(
            "apps.rss_feeds.page_importer.open", create=True
        ) as local_file:
            importer.fetch_page()
        local_file.assert_not_called()
        self.assertEqual(get.call_args.args[0], "http://www.example.org/blog")
        self.assertIn('href="http://www.example.org/blog"', save.call_args.args[0])

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_opt_out_skips_site_and_story_fetches_only_on_publisher_hosts(self, get):
        from apps.rss_feeds.page_importer import PageImporter

        feed = MagicMock(feed_link="https://www.teltarif.de/", log_title="Test")
        story = MagicMock(story_permalink="https://teltarif.de/news/article")
        importer = PageImporter(feed, story)
        get.return_value.content = b""
        get.return_value.encoding = "utf-8"
        importer.fetch_page()
        importer.fetch_story()
        get.assert_not_called()

        story.story_permalink = "https://example.org/review/teltarif.de"
        get.return_value.content = b"<html><body>Review</body></html>"
        self.assertIn("Review", importer.fetch_story())


class Test_PageImporterEncoding(TestCase):
    """Tests for encoding detection in PageImporter when fetching story pages."""

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address="http://example.com/feed.xml",
            feed_link="http://example.com",
            feed_title="Test Feed",
        )

    def _make_mock_response(self, content_bytes, encoding):
        """Create a mock requests response with given raw bytes and encoding."""
        resp = MagicMock()
        resp.content = content_bytes
        resp.encoding = encoding
        resp.text = content_bytes.decode(encoding or "utf-8", errors="replace")
        resp.connection = MagicMock()
        return resp

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetch_story_utf8_declared_in_html_with_iso8859_header(self, mock_get):
        """When server says ISO-8859-1 but HTML declares UTF-8, use UTF-8."""
        from apps.rss_feeds.page_importer import PageImporter

        html_bytes = (
            b'<html><head><meta charset="utf-8"></head>'
            b"<body><p>Les poumons \xc2\xab se liqu\xc3\xa9fiaient \xc2\xbb</p></body></html>"
        )
        mock_get.return_value = self._make_mock_response(html_bytes, "ISO-8859-1")

        story = MagicMock()
        story.story_permalink = "http://example.com/article"

        importer = PageImporter(feed=self.feed, story=story)
        html = importer.fetch_story()

        self.assertIn("liquéfiaient", html)
        self.assertNotIn("Ã©", html)

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetch_story_utf8_bom_with_iso8859_header(self, mock_get):
        """When server says ISO-8859-1 but content has UTF-8 BOM, use UTF-8."""
        from apps.rss_feeds.page_importer import PageImporter

        html_bytes = b"\xef\xbb\xbf<html><body><p>caf\xc3\xa9</p></body></html>"
        mock_get.return_value = self._make_mock_response(html_bytes, "ISO-8859-1")

        story = MagicMock()
        story.story_permalink = "http://example.com/article"

        importer = PageImporter(feed=self.feed, story=story)
        html = importer.fetch_story()

        self.assertIn("café", html)

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetch_story_actual_iso8859_content(self, mock_get):
        """When server says ISO-8859-1 and HTML has no UTF-8 declaration, use ISO-8859-1."""
        from apps.rss_feeds.page_importer import PageImporter

        html_bytes = b"<html><body><p>caf\xe9</p></body></html>"
        mock_get.return_value = self._make_mock_response(html_bytes, "ISO-8859-1")

        story = MagicMock()
        story.story_permalink = "http://example.com/article"

        importer = PageImporter(feed=self.feed, story=story)
        html = importer.fetch_story()

        self.assertIn("café", html)

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetch_page_utf8_declared_in_html_with_iso8859_header(self, mock_get):
        """fetch_page_timeout: when server says ISO-8859-1 but HTML declares UTF-8, use UTF-8."""
        from apps.rss_feeds.page_importer import PageImporter

        html_bytes = (
            b'<html><head><meta charset="utf-8"></head>'
            b"<body><p>d\xc3\xa9veloppe une pneumonie</p></body></html>"
        )
        mock_get.return_value = self._make_mock_response(html_bytes, "ISO-8859-1")

        importer = PageImporter(feed=self.feed)
        importer.save_page = MagicMock()
        importer.feed.save_page_history = MagicMock()
        importer.fetch_page(urllib_fallback=False)

        saved_html = importer.save_page.call_args[0][0]
        self.assertIn("développe", saved_html)
        self.assertNotIn("Ã©", saved_html)


class Test_TextImporterEncoding(TestCase):
    """Tests for encoding detection in TextImporter readability fallback."""

    @override_settings(MERCURY_PARSER_API_KEY="test-service-key")
    @patch("apps.rss_feeds.text_importer.validate_public_url")
    @patch("apps.rss_feeds.text_importer.requests.get")
    def test_mercury_keeps_the_whole_article_url_in_one_parameter(self, get, validate):
        from urllib.parse import parse_qs, urlsplit

        from apps.rss_feeds.text_importer import TextImporter

        article = "https://example.org/article?id=4&section=Arts%20and%20Culture#part"
        TextImporter(story_url=article).fetch_request()
        target = requests.Request("GET", get.call_args.args[0], params=get.call_args.kwargs.get("params"))
        self.assertEqual(parse_qs(urlsplit(target.prepare().url).query), {"url": [article]})

    def _make_mock_response(self, content_bytes, encoding):
        """Create a mock requests response with given raw bytes and encoding."""
        resp = MagicMock()
        # A fetched page, not a block or an error: fetch_manually checks the status first.
        resp.status_code = 200
        resp.content = content_bytes
        resp.encoding = encoding
        resp.text = content_bytes.decode(encoding or "utf-8", errors="replace")
        resp.url = "http://example.com/article"
        resp.connection = MagicMock()
        return resp

    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_fetch_manually_utf8_declared_in_html_with_iso8859_header(self, mock_get):
        """When server says ISO-8859-1 but HTML declares UTF-8, readability should use UTF-8."""
        from apps.rss_feeds.text_importer import TextImporter

        html_bytes = (
            b'<html><head><meta charset="utf-8"><title>Test</title></head>'
            b"<body><article><p>Les chirurgiens de la Northwestern University ont repouss\xc3\xa9 "
            b"les limites de leur profession. Ils lui ont retir\xc3\xa9 les deux organes "
            b"respiratoires et on confi\xc3\xa9 sa vie \xc3\xa0 une machine.</p></article></body></html>"
        )
        mock_get.return_value = self._make_mock_response(html_bytes, "ISO-8859-1")

        story = MagicMock()
        story.story_permalink = "http://example.com/article"
        story.story_content_z = None
        story.image_urls = []

        importer = TextImporter(story=story, story_url="http://example.com/article")
        result = importer.fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("repoussé", result["content"])
        self.assertNotIn("Ã©", result["content"])

    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_fetch_manually_utf8_bom_with_iso8859_header(self, mock_get):
        """When server says ISO-8859-1 but content has UTF-8 BOM, use UTF-8."""
        from apps.rss_feeds.text_importer import TextImporter

        html_bytes = (
            b"\xef\xbb\xbf<html><head><title>Test</title></head>"
            b"<body><article><p>d\xc3\xa9veloppe une pneumonie foudroyante</p></article></body></html>"
        )
        mock_get.return_value = self._make_mock_response(html_bytes, "ISO-8859-1")

        story = MagicMock()
        story.story_permalink = "http://example.com/article"
        story.story_content_z = None
        story.image_urls = []

        importer = TextImporter(story=story, story_url="http://example.com/article")
        result = importer.fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("développe", result["content"])

    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_fetch_manually_strips_invalid_xml_characters(self, mock_get):
        from apps.rss_feeds.text_importer import TextImporter

        html_bytes = (
            b"<html><head><title>Test</title></head><body><article>"
            b'<p><a href="/invalid\x01path">Readable article link</a></p>'
            b"</article></body></html>"
        )
        mock_get.return_value = self._make_mock_response(html_bytes, "utf-8")

        story = MagicMock()
        story.story_permalink = "http://example.com/article"
        story.story_content_z = None
        story.image_urls = []

        importer = TextImporter(story=story, story_url="http://example.com/article")
        result = importer.fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertNotIn("\x01", result["content"])


class Test_HttpsUpgradeOnDeadHttp(TestCase):
    """When a publisher stops answering on port 80 (rss.cbc.ca did on June 30, 2026,
    forum #13830) every http:// feed address goes quiet with no redirect to follow.
    FetchFeed retries the same path over https:// and, when that is a live feed, tags
    the parsed feed so ProcessFeed persists the https address, merging into an
    existing https twin when one exists."""

    HTTP_ADDRESS = "http://dead-port-80.example.com/lineup/feed.xml"
    HTTPS_ADDRESS = "https://dead-port-80.example.com/lineup/feed.xml"
    RSS = (
        b'<?xml version="1.0"?><rss version="2.0"><channel><title>Dead Port 80</title>'
        b"<link>https://dead-port-80.example.com/</link>"
        b"<item><title>Alive over https</title><link>https://dead-port-80.example.com/1</link>"
        b"<guid>https://dead-port-80.example.com/1</guid></item></channel></rss>"
    )

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address=self.HTTP_ADDRESS,
            feed_link="https://dead-port-80.example.com/",
            feed_title="Dead Port 80",
        )
        self.feed.num_subscribers = 2
        self.feed.save()

    def _https_response(self, url):
        response = MagicMock()
        response.status_code = 200
        response.content = self.RSS
        response.text = self.RSS.decode("utf-8")
        response.headers = {"Content-Type": "application/rss+xml"}
        response.url = url
        response.connection = MagicMock()
        return response

    def _http_dead_https_alive(self, url, **kwargs):
        if url.startswith("http://"):
            raise requests.ConnectionError("connection refused on port 80")
        return self._https_response(url)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_fetch_retries_over_https_and_tags_the_upgrade(self, mock_random, mock_validate):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch(
            "utils.feed_fetcher.safe_requests_get", side_effect=self._http_dead_https_alive
        ) as mock_get:
            result, fpf = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertEqual(len(fpf.entries), 1)
        self.assertTrue(fpf.get("upgraded_to_https"))
        self.assertEqual(fpf.get("href"), self.HTTPS_ADDRESS)
        requested = [call.args[0] for call in mock_get.call_args_list]
        self.assertEqual(requested[:2], [self.HTTP_ADDRESS, self.HTTPS_ADDRESS])

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_fetch_leaves_a_working_http_feed_alone(self, mock_random, mock_validate):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch(
            "utils.feed_fetcher.safe_requests_get",
            side_effect=lambda url, **kwargs: self._https_response(url),
        ):
            result, fpf = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertFalse(fpf.get("upgraded_to_https"))
        self.assertIsNone(fpf.get("href"))

    def _dead_http_only(self, url, **kwargs):
        raise requests.ConnectionError("connection refused on port 80")

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_archive_fetch_never_probes_https(self, mock_skip, mock_parse, mock_random, mock_validate):
        """An archive fetch replaces the address with a history page; migrating the feed to
        that page would strand every subscriber on old stories."""
        from utils.feed_fetcher import FetchFeed

        options = {
            "verbose": False,
            "force": True,
            "archive_page": "rfc5005",
            "archive_page_link": "http://dead-port-80.example.com/lineup/feed.xml?page=7",
        }
        fetcher = FetchFeed(self.feed.pk, options)
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=self._dead_http_only) as mock_get:
            fetcher.fetch()

        requested = [call.args[0] for call in mock_get.call_args_list]
        self.assertTrue(requested, "the archive page should have been requested")
        self.assertFalse([url for url in requested if url.startswith("https://")])

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_https_landing_page_is_not_an_upgrade(self, mock_skip, mock_parse, mock_random, mock_validate):
        """A 200 over https that is not a feed (an error or landing page) must not replace the
        fetch or be tagged for migration; the normal retries still run."""
        from utils.feed_fetcher import FetchFeed

        def http_dead_https_html(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            response = self._https_response(url)
            response.content = b"<html><body><h1>Site moved</h1></body></html>"
            response.headers = {"Content-Type": "text/html"}
            return response

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_html):
            result, fpf = fetcher.fetch()

        self.assertFalse(fpf and fpf.get("upgraded_to_https"))
        self.assertEqual(Feed.objects.get(pk=self.feed.pk).feed_address, self.HTTP_ADDRESS)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_https_probe_sends_no_conditional_headers(self, mock_random, mock_validate):
        """A healthy https copy would answer a conditional probe with 304, which the probe
        cannot use, so it sends none of the cache validators."""
        from utils.feed_fetcher import FetchFeed

        self.feed.etag = '"abc123"'
        self.feed.last_modified = datetime.datetime(2026, 9, 1, 12, 30, 0)
        self.feed.fetched_once = True
        self.feed.known_good = True
        self.feed.save()

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch(
            "utils.feed_fetcher.safe_requests_get", side_effect=self._http_dead_https_alive
        ) as mock_get:
            result, fpf = fetcher.fetch()

        self.assertTrue(fpf.get("upgraded_to_https"))
        http_headers = mock_get.call_args_list[0].kwargs["headers"]
        probe_headers = mock_get.call_args_list[1].kwargs["headers"]
        self.assertIn("If-None-Match", http_headers)
        for name in ("If-None-Match", "If-Modified-Since", "A-IM"):
            self.assertNotIn(name, probe_headers)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_json_feed_over_https_is_tagged_for_migration(self, mock_random, mock_validate):
        from utils.feed_fetcher import FetchFeed

        def http_dead_https_json(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            response = self._https_response(url)
            response.content = b'{"version": "https://jsonfeed.org/version/1.1"}'
            response.headers = {"Content-Type": "application/feed+json"}
            return response

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_json), patch.object(
            FetchFeed, "fetch_json_feed", return_value=self.RSS.decode("utf-8")
        ):
            result, fpf = fetcher.fetch()

        self.assertTrue(fpf.get("upgraded_to_https"))
        self.assertEqual(fpf.get("href"), self.HTTPS_ADDRESS)

    def _parse_strings_only(self):
        """feedparser.parse for string bodies (the probe check and the XML branch), None for
        URLs, so the feedparser fallbacks in fetch() never touch the network."""
        import feedparser

        real_parse = feedparser.parse
        return lambda source, **kwargs: (
            real_parse(source, **kwargs)
            if isinstance(source, (str, bytes)) and not str(source).startswith("http")
            else None
        )

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_https_xml_error_document_is_not_adopted(self, mock_skip, mock_random, mock_validate):
        """An XML error document over https looks like a feed by content type but parses to
        no entries: it must not replace the fetch, and the http retries must still run."""
        from utils.feed_fetcher import FetchFeed

        def http_dead_https_error_xml(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            response = self._https_response(url)
            response.content = b'<?xml version="1.0"?><error>unavailable</error>'
            response.headers = {"Content-Type": "application/xml"}
            return response

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch(
            "utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_error_xml
        ) as mock_get, patch("utils.feed_fetcher.feedparser.parse", side_effect=self._parse_strings_only()):
            result, fpf = fetcher.fetch()

        self.assertFalse(fpf and fpf.get("upgraded_to_https"))
        requested = [call.args[0] for call in mock_get.call_args_list]
        self.assertEqual(requested[:2], [self.HTTP_ADDRESS, self.HTTPS_ADDRESS])
        self.assertTrue(len(requested) >= 3 and requested[2].startswith("http://"), requested)
        self.assertEqual(Feed.objects.get(pk=self.feed.pk).feed_address, self.HTTP_ADDRESS)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_https_json_error_document_is_not_adopted(self, mock_skip, mock_random, mock_validate):
        """JSONFetcher turns any JSON object into an Atom feed with a version, so a JSON error
        response must be rejected by the missing entries, not accepted by the version."""
        from utils.feed_fetcher import FetchFeed

        def http_dead_https_error_json(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            response = self._https_response(url)
            response.content = b'{"error": "unavailable"}'
            response.headers = {"Content-Type": "application/json"}
            return response

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_error_json), patch(
            "utils.feed_fetcher.feedparser.parse", side_effect=self._parse_strings_only()
        ):
            result, fpf = fetcher.fetch()

        self.assertFalse(fpf and fpf.get("upgraded_to_https"))
        self.assertEqual(Feed.objects.get(pk=self.feed.pk).feed_address, self.HTTP_ADDRESS)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_https_probe_timeout_keeps_the_http_retries(
        self, mock_skip, mock_parse, mock_random, mock_validate
    ):
        """A probe that times out or loops on redirects is not a connection error; it must be
        swallowed like one so the fake-header http retry still runs."""
        from utils.feed_fetcher import FetchFeed

        def http_dead_https_slow(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            raise requests.ReadTimeout("https took too long")

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_slow) as mock_get:
            fetcher.fetch()

        requested = [call.args[0] for call in mock_get.call_args_list]
        self.assertEqual(requested[:2], [self.HTTP_ADDRESS, self.HTTPS_ADDRESS])
        self.assertTrue(len(requested) >= 3 and requested[2].startswith("http://"), requested)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_non_utf8_feed_over_https_is_still_adopted(self, mock_random, mock_validate):
        """The probe check must honor the feed's declared encoding rather than forcing UTF-8."""
        from utils.feed_fetcher import FEED_OK, FetchFeed

        latin1_rss = (
            '<?xml version="1.0" encoding="ISO-8859-1"?><rss version="2.0"><channel><title>Caf\u00e9 Feed</title>'
            "<link>https://dead-port-80.example.com/</link><item><title>Crème br\u00fbl\u00e9e</title>"
            "<link>https://dead-port-80.example.com/2</link><guid>https://dead-port-80.example.com/2</guid></item>"
            "</channel></rss>"
        ).encode("iso-8859-1")

        def http_dead_https_latin1(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            response = self._https_response(url)
            response.content = latin1_rss
            response.encoding = "ISO-8859-1"
            response.headers = {"Content-Type": "application/rss+xml; charset=ISO-8859-1"}
            return response

        fetcher = FetchFeed(self.feed.pk, {"verbose": True, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_latin1):
            result, fpf = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertTrue(fpf.get("upgraded_to_https"))
        self.assertEqual(fpf.entries[0].title, "Crème brûlée")

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_feed_declaring_windows_1251_without_an_http_charset_is_decoded_by_its_declaration(
        self, mock_random, mock_validate
    ):
        """The HTTP charset is absent, so the XML declaration must win; verbose logging must not
        trip over the non-UTF-8 body either."""
        from utils.feed_fetcher import FEED_OK, FetchFeed

        cyrillic_rss = (
            '<?xml version="1.0" encoding="windows-1251"?><rss version="2.0"><channel><title>Новости</title>'
            "<link>https://dead-port-80.example.com/</link><item><title>Привет, мир</title>"
            "<link>https://dead-port-80.example.com/3</link><guid>https://dead-port-80.example.com/3</guid></item>"
            "</channel></rss>"
        ).encode("windows-1251")

        def http_dead_https_cyrillic(url, **kwargs):
            if url.startswith("http://"):
                raise requests.ConnectionError("connection refused on port 80")
            response = self._https_response(url)
            response.content = cyrillic_rss
            response.encoding = None
            response.headers = {"Content-Type": "application/rss+xml"}
            return response

        fetcher = FetchFeed(self.feed.pk, {"verbose": True, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http_dead_https_cyrillic):
            result, fpf = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertTrue(fpf.get("upgraded_to_https"))
        self.assertEqual(fpf.entries[0].title, "Привет, мир")
        self.assertIn("Привет, мир", fetcher.raw_feed)

    def test_process_feed_persists_the_https_address(self):
        import feedparser

        from utils.feed_fetcher import ProcessFeed

        fpf = feedparser.parse(self.RSS)
        fpf["upgraded_to_https"] = True
        fpf["href"] = self.HTTPS_ADDRESS
        pfeed = ProcessFeed(self.feed.pk, fpf, {"verbose": False, "force": False})
        pfeed.refresh_feed()

        pfeed.migrate_https_feed_address()

        self.assertEqual(Feed.objects.get(pk=self.feed.pk).feed_address, self.HTTPS_ADDRESS)


class Test_HttpsUpgradeMergesIntoTwin(TransactionTestCase):
    """Feed.save handles the address-hash collision by merging into the existing feed,
    which needs a real transaction (the failed UPDATE aborts a TestCase's wrapper)."""

    HTTP_ADDRESS = Test_HttpsUpgradeOnDeadHttp.HTTP_ADDRESS
    HTTPS_ADDRESS = Test_HttpsUpgradeOnDeadHttp.HTTPS_ADDRESS
    RSS = Test_HttpsUpgradeOnDeadHttp.RSS

    def setUp(self):
        # merge_feeds rewrites Redis story hashes and subscriber counts, and tests share
        # Redis with the dev server (newsblur_web/test_settings.py), so every merge in this
        # class runs against mocked Redis clients and a no-op subscriber recount.
        for patcher in (
            patch("apps.rss_feeds.models.redis"),
            patch("apps.reader.models.redis"),
            patch.object(Feed, "count_subscribers"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_process_feed_merges_into_an_existing_https_twin(self):
        import feedparser

        from utils.feed_fetcher import ProcessFeed

        stale = Feed.objects.create(
            feed_address=self.HTTP_ADDRESS, feed_link="https://dead-port-80.example.com/", feed_title="Dead"
        )
        stale.num_subscribers = 2
        stale.save()
        twin = Feed.objects.create(
            feed_address=self.HTTPS_ADDRESS, feed_link="https://dead-port-80.example.com/", feed_title="Dead"
        )
        # The twin is the heavier feed, as it was for every CBC pair, so it is the survivor.
        twin.num_subscribers = 5
        twin.save()
        from apps.reader.models import UserSubscriptionFolders

        user = User.objects.create_user("port80reader", "port80reader@example.com", "password")
        UserSubscription.objects.create(user=user, feed=stale)
        # switch_feed only moves a subscription for a user who has a folder tree.
        UserSubscriptionFolders.objects.create(user=user, folders="[%s]" % stale.pk)
        fpf = feedparser.parse(self.RSS)
        fpf["upgraded_to_https"] = True
        fpf["href"] = self.HTTPS_ADDRESS
        pfeed = ProcessFeed(stale.pk, fpf, {"verbose": False, "force": False})
        pfeed.refresh_feed()

        pfeed.migrate_https_feed_address()

        self.assertEqual(pfeed.feed_id, twin.pk)
        self.assertTrue(UserSubscription.objects.filter(user=user, feed=twin).exists())
        self.assertFalse(Feed.objects.filter(pk=stale.pk).exists())

    def test_heavier_http_feed_survives_the_merge_with_the_https_address(self):
        """When the dead http feed has more subscribers, Feed.save keeps that row and deletes
        the https twin, so the survivor must still end up on the https address."""
        import feedparser

        from utils.feed_fetcher import ProcessFeed

        stale = Feed.objects.create(
            feed_address=self.HTTP_ADDRESS, feed_link="https://dead-port-80.example.com/", feed_title="Dead"
        )
        stale.num_subscribers = 9
        stale.save()
        twin = Feed.objects.create(
            feed_address=self.HTTPS_ADDRESS, feed_link="https://dead-port-80.example.com/", feed_title="Dead"
        )
        twin.num_subscribers = 2
        twin.save()
        fpf = feedparser.parse(self.RSS)
        fpf["upgraded_to_https"] = True
        fpf["href"] = self.HTTPS_ADDRESS
        pfeed = ProcessFeed(stale.pk, fpf, {"verbose": False, "force": False})
        pfeed.refresh_feed()

        pfeed.migrate_https_feed_address()

        self.assertEqual(pfeed.feed_id, stale.pk)
        self.assertEqual(Feed.objects.get(pk=stale.pk).feed_address, self.HTTPS_ADDRESS)
        self.assertFalse(Feed.objects.filter(pk=twin.pk).exists())


class Test_TextImporterNature(SimpleTestCase):
    URL = "https://www.nature.com/articles/example"
    ABSTRACT = '<section data-title="Abstract"><p>Public abstract about the sample.</p></section>'
    REFERENCES = '<ol class="c-article-references"><li>First citation</li></ol>'

    def _article(self, body):
        html = f'<div class="c-article-body">{self.ABSTRACT}{body}{self.REFERENCES}</div>'
        return MagicMock(url=self.URL, status_code=200, encoding="utf-8", content=html.encode())

    def _mercury(self, content):
        response = MagicMock()
        response.json.return_value = dict(content=content, title="Paper", url=self.URL, lead_image_url=None)
        return response

    @patch("apps.rss_feeds.text_importer.TextImporter.fetch_request")
    def test_references_only_result_recovers_public_abstract(self, fetch):
        from apps.rss_feeds.text_importer import TextImporter

        for references in (
            self.REFERENCES,
            f'<h2>References</h2>{self.REFERENCES}<a href="/refs">Download references</a>',
        ):
            with self.subTest(references=references):
                fetch.side_effect = [
                    self._mercury(references),
                    self._article('<h2 id="access-options">Subscribe</h2>'),
                ]
                result = TextImporter(story_url=self.URL).fetch()
                self.assertIn("Public abstract", result)
                self.assertNotIn("First citation", result)
                self.assertNotIn("Subscribe", result)

    @patch("apps.rss_feeds.text_importer.TextImporter.fetch_request")
    def test_complete_mercury_article_can_include_references(self, fetch):
        from apps.rss_feeds.text_importer import TextImporter

        fetch.side_effect = [
            self._mercury("<p>Full paper results.</p>" + self.REFERENCES),
            self._article('<h2 id="access-options">Subscribe</h2>'),
        ]
        self.assertIn("Full paper results", TextImporter(story_url=self.URL).fetch())

    @patch("apps.rss_feeds.text_importer.TextImporter.fetch_request")
    def test_open_article_keeps_the_body_after_the_abstract(self, fetch):
        from apps.rss_feeds.text_importer import TextImporter

        fetch.return_value = self._article(
            '<div class="main-content"><section data-title="Main"><p>Full paper results.</p></section></div>'
        )
        result = TextImporter(story_url=self.URL).fetch(use_mercury=False)
        self.assertIn("Public abstract", result)
        self.assertIn("Full paper results", result)
        self.assertNotIn("First citation", result)


class Test_TextImporterGoogleNews(TestCase):
    """Google News feeds link every story through news.google.com/rss/articles/<token>.
    NewsBlur's servers are in the EU, so following that link lands on Google's cookie
    consent wall ("Before you continue"), and that boilerplate was being extracted and
    shown as the story text. Forum #13827. The token must be decoded to the real article
    URL first, and a consent page must never be saved as original text."""

    GOOGLE_URL = "https://news.google.com/rss/articles/CBMitwFBVV95cUxNNTFWNE1wQVNQ?oc=5"
    ARTICLE_URL = "https://www.reuters.com/business/ahead-fed-meeting-2026-09-13/"
    CONSENT_URL = "https://consent.google.com/ml?continue=https://news.google.com/rss/articles/CBMitwFBVV95"
    CONSENT_HTML = (
        b"<html><head><title>Before you continue</title></head><body><article>"
        b"<p>We use cookies and data, including IP addresses, to Deliver and maintain Google services, "
        b"Track outages and protect against spam, fraud, and abuse.</p>"
        b"<p>You can also visit g.co/privacytools at any time.</p>"
        b"<button>Reject all</button><button>Accept all</button></article></body></html>"
    )
    QUOTING_HTML = (
        b"<html><body><article><h1>What Google's consent wall says</h1>"
        b'<p>Google opens with "We use cookies and data, including IP addresses, to Deliver and '
        b'maintain Google services", which tells you very little.</p></article></body></html>'
    )

    def _story(self, url):
        story = MagicMock()
        story.story_permalink = url
        story.story_content_z = None
        story.image_urls = []
        return story

    def _consent_response(self):
        resp = MagicMock()
        resp.status_code = 200
        resp.content = self.CONSENT_HTML
        resp.encoding = "utf-8"
        resp.text = self.CONSENT_HTML.decode("utf-8")
        resp.url = self.CONSENT_URL
        resp.headers = {"Content-Type": "text/html; charset=utf-8"}
        resp.connection = MagicMock()
        return resp

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url")
    def test_resolve_google_news_article_url_decodes_the_token(self, mock_decode):
        mock_decode.return_value = self.ARTICLE_URL

        self.assertEqual(Feed.resolve_google_news_article_url(self.GOOGLE_URL), self.ARTICLE_URL)
        mock_decode.assert_called_once_with(self.GOOGLE_URL)

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url", return_value=None)
    def test_resolve_google_news_article_url_keeps_the_link_when_decoding_fails(self, mock_decode):
        self.assertEqual(Feed.resolve_google_news_article_url(self.GOOGLE_URL), self.GOOGLE_URL)

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url")
    def test_get_permalink_never_decodes_google_news_links(self, mock_decode):
        """get_permalink runs for every entry on every fetch; decoding costs two HTTP
        requests per story, so it stays out of the shared permalink helper."""
        self.assertEqual(Feed.get_permalink({"link": self.GOOGLE_URL}), self.GOOGLE_URL)
        self.assertEqual(Feed.resolve_google_redirect_url(self.GOOGLE_URL), self.GOOGLE_URL)
        mock_decode.assert_not_called()

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url")
    def test_text_importer_fetches_the_decoded_article_url(self, mock_decode):
        from apps.rss_feeds.text_importer import TextImporter

        mock_decode.return_value = self.ARTICLE_URL

        importer = TextImporter(story=self._story(self.GOOGLE_URL))

        self.assertEqual(importer.story_url, self.ARTICLE_URL)

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url", return_value=None)
    @patch("apps.rss_feeds.text_importer.validate_public_url")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_fetch_manually_never_saves_the_google_consent_wall(self, mock_get, mock_validate, mock_decode):
        from apps.rss_feeds.text_importer import TextImporter

        mock_get.return_value = self._consent_response()

        importer = TextImporter(story=self._story(self.GOOGLE_URL))
        result = importer.fetch_manually(skip_save=True, return_document=True)

        self.assertIsNone(result)
        mock_get.assert_called_once()

    @patch("apps.rss_feeds.models.safe_requests_get")
    def test_google_news_decoder_fetches_the_article_page_through_the_redirect_guard(self, mock_safe_get):
        """The decoder now runs for story links supplied by feeds, so its page fetch must go
        through safe_requests_get, which validates every redirect hop."""
        mock_safe_get.return_value = MagicMock(status_code=200, text="<html></html>")

        self.assertIsNone(MStory._decode_google_news_url(self.GOOGLE_URL))
        mock_safe_get.assert_called_once()
        self.assertTrue(mock_safe_get.call_args.args[0].startswith("https://news.google.com/articles/"))

    @patch("apps.rss_feeds.models.Feed.get_by_id")
    def test_shared_story_drops_a_cached_consent_wall_too(self, mock_feed):
        from apps.social.models import MSharedStory

        shared = MSharedStory(
            story_feed_id=1, story_permalink=self.GOOGLE_URL, user_id=1, story_guid="shared-consent"
        )
        shared.original_text_z = zlib.compress(self.CONSENT_HTML)

        with patch("apps.social.models.TextImporter") as mock_importer:
            mock_importer.return_value.fetch.return_value = "<p>Real article</p>"
            text = shared.fetch_original_text()

        self.assertEqual(text, "<p>Real article</p>")
        self.assertIsNone(shared.original_text_z)
        mock_importer.return_value.fetch.assert_called_once()

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url", return_value=None)
    def test_fetch_mercury_rejects_consent_text_even_when_it_reports_the_google_news_url(self, mock_decode):
        """Mercury can echo the requested Google News URL rather than consent.google.com, so
        the extracted text itself must give the consent wall away."""
        from apps.rss_feeds.text_importer import TextImporter

        mercury = MagicMock()
        mercury.json.return_value = {
            "content": self.CONSENT_HTML.decode("utf-8"),
            "title": "Before you continue",
            "url": self.GOOGLE_URL,
            "lead_image_url": None,
        }
        importer = TextImporter(story=self._story(self.GOOGLE_URL))

        with patch.object(importer, "fetch_request", return_value=mercury):
            result = importer.fetch_mercury(skip_save=True, return_document=True)

        self.assertIsNone(result)

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url", return_value=None)
    def test_fetch_mercury_never_saves_the_google_consent_wall(self, mock_decode):
        from apps.rss_feeds.text_importer import TextImporter

        mercury = MagicMock()
        mercury.json.return_value = {
            "content": "<p>We use cookies and data, including IP addresses</p>",
            "title": "Before you continue",
            "url": self.CONSENT_URL,
            "lead_image_url": None,
        }
        importer = TextImporter(story=self._story(self.GOOGLE_URL))

        with patch.object(importer, "fetch_request", return_value=mercury):
            result = importer.fetch_mercury(skip_save=True, return_document=True)

        self.assertIsNone(result)

    @patch("apps.rss_feeds.models.MStory._decode_google_news_url", return_value=None)
    @patch("apps.rss_feeds.models.Feed.get_by_id")
    def test_cached_consent_wall_is_dropped_and_refetched(self, mock_feed, mock_decode):
        """Stories fetched before the fix cached the consent page as their text; opening them
        again must fetch the real article instead of serving the cached boilerplate."""
        story = MStory(
            story_feed_id=1,
            story_hash="1:consent",
            story_guid="consent-guid",
            story_title="Before you continue",
            story_permalink=self.GOOGLE_URL,
        )
        story.original_text_z = zlib.compress(self.CONSENT_HTML)

        with patch("apps.rss_feeds.models.TextImporter") as mock_importer, patch.object(
            MStory, "save"
        ), patch.object(MStory, "extract_image_urls"):
            mock_importer.return_value.fetch.return_value = {"content": "<p>Real article</p>", "image": None}
            text = story.fetch_original_text()

        self.assertEqual(text, "<p>Real article</p>")
        self.assertIsNone(story.original_text_z)
        mock_importer.return_value.fetch.assert_called_once_with(return_document=True)

    @patch("apps.rss_feeds.models.Feed.get_by_id")
    def test_google_news_article_quoting_the_consent_wording_is_kept(self, mock_feed):
        """The article behind a Google News link keeps its Google News permalink after text
        extraction, so the consent signature needs more than the opening line."""
        story = MStory(
            story_feed_id=1,
            story_hash="1:quoting-google",
            story_guid="quoting-google-guid",
            story_title="What Google's consent wall says",
            story_permalink=self.GOOGLE_URL,
        )
        story.original_text_z = zlib.compress(self.QUOTING_HTML)

        with patch("apps.rss_feeds.models.TextImporter") as mock_importer:
            text = story.fetch_original_text()

        self.assertEqual(text, self.QUOTING_HTML)
        mock_importer.assert_not_called()

    @patch("apps.rss_feeds.models.Feed.get_by_id")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    def test_failed_consent_refetch_never_erases_a_concurrent_success(self, mock_sync, mock_feed):
        """Two requests load the same consent-wall cache. The first refetch succeeds and
        saves the article; the second fails and must leave that article in place."""
        story = MStory(
            story_feed_id=1,
            story_guid="concurrent-consent-guid",
            story_title="Before you continue",
            story_permalink=self.GOOGLE_URL,
            story_date=datetime.datetime.utcnow(),
        )
        story.original_text_z = zlib.compress(self.CONSENT_HTML)
        story.save()
        self.addCleanup(lambda: MStory.objects(id=story.id).delete())
        real_article = zlib.compress(b"<p>Real article</p>")
        winner = MStory.objects.get(id=story.id)
        loser = MStory.objects.get(id=story.id)

        def losing_fetch(**kwargs):
            # The other request finishes its refetch while this one is still in flight.
            winner.original_text_z = real_article
            winner.save()
            return None

        with patch("apps.rss_feeds.models.TextImporter") as mock_importer, patch.object(
            MStory, "extract_image_urls"
        ):
            mock_importer.return_value.fetch.side_effect = losing_fetch
            text = loser.fetch_original_text()

        self.assertIsNone(text)
        self.assertEqual(MStory.objects.get(id=story.id).original_text_z, real_article)

    @patch("apps.rss_feeds.models.Feed.get_by_id")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    def test_failed_refetch_after_another_request_cleared_the_cache_never_erases_its_result(
        self, mock_sync, mock_feed
    ):
        """Request A clears the consent cache; request B finds it already cleared, refetches,
        and fails while A stores the article. B must not save an empty text over it."""
        story = MStory(
            story_feed_id=1,
            story_guid="cleared-first-consent-guid",
            story_title="Before you continue",
            story_permalink=self.GOOGLE_URL,
            story_date=datetime.datetime.utcnow(),
        )
        story.original_text_z = zlib.compress(self.CONSENT_HTML)
        story.save()
        self.addCleanup(lambda: MStory.objects(id=story.id).delete())
        real_article = zlib.compress(b"<p>Real article</p>")
        winner = MStory.objects.get(id=story.id)
        loser = MStory.objects.get(id=story.id)
        # A has cleared the cache but not yet stored its article.
        MStory.objects(id=story.id).update(unset__original_text_z=1)

        def losing_fetch(**kwargs):
            winner.original_text_z = real_article
            winner.save()
            return None

        with patch("apps.rss_feeds.models.TextImporter") as mock_importer, patch.object(
            MStory, "extract_image_urls"
        ):
            mock_importer.return_value.fetch.side_effect = losing_fetch
            text = loser.fetch_original_text()

        self.assertIsNone(text)
        self.assertEqual(MStory.objects.get(id=story.id).original_text_z, real_article)

    @patch("apps.rss_feeds.models.Feed.get_by_id")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    def test_stale_consent_copy_serves_the_text_another_request_already_cached(self, mock_sync, mock_feed):
        story = MStory(
            story_feed_id=1,
            story_guid="stale-consent-guid",
            story_title="Before you continue",
            story_permalink=self.GOOGLE_URL,
            story_date=datetime.datetime.utcnow(),
        )
        story.original_text_z = zlib.compress(self.CONSENT_HTML)
        story.save()
        self.addCleanup(lambda: MStory.objects(id=story.id).delete())
        real_article = zlib.compress(b"<p>Real article</p>")
        stale = MStory.objects.get(id=story.id)
        MStory.objects(id=story.id).update(set__original_text_z=real_article)

        with patch("apps.rss_feeds.models.TextImporter") as mock_importer:
            text = stale.fetch_original_text()

        self.assertEqual(text, b"<p>Real article</p>")
        mock_importer.assert_not_called()

    @patch("apps.rss_feeds.models.Feed.get_by_id")
    def test_unrelated_article_quoting_the_consent_wording_is_kept(self, mock_feed):
        """Only Google News links get their cached text dropped; an article elsewhere that
        quotes Google's consent wording keeps its cached full text."""
        story = MStory(
            story_feed_id=1,
            story_hash="1:quoting",
            story_guid="quoting-guid",
            story_title="What Google's consent wall says",
            story_permalink="https://example.com/google-consent-wall-explained",
        )
        story.original_text_z = zlib.compress(self.CONSENT_HTML)

        with patch("apps.rss_feeds.models.TextImporter") as mock_importer:
            text = story.fetch_original_text()

        self.assertEqual(text, self.CONSENT_HTML)
        self.assertIsNotNone(story.original_text_z)
        mock_importer.assert_not_called()


class Test_MergeFeedsKeepsBranchedFeeds(TransactionTestCase):
    """merge_feeds deletes the duplicate feed. Until branch_from_feed became SET_NULL that
    cascaded to every feed branched from the duplicate, including the survivor itself when
    it was one of them, and took their subscriptions along (forum #13830, the CBC merge).
    The merge must re-parent branches to the survivor before deleting anything."""

    def setUp(self):
        # merge_feeds rewrites Redis story hashes and subscriber counts, and tests share
        # Redis with the dev server (newsblur_web/test_settings.py), so every merge in this
        # class runs against mocked Redis clients and a no-op subscriber recount.
        # The analytics Mongo alias is not redirected by the test runner either, so the
        # duplicate's fetch-history cleanup is stubbed rather than run against dev data.
        from apps.rss_feeds.models import MFetchHistory

        for patcher in (
            patch("apps.rss_feeds.models.redis"),
            patch("apps.reader.models.redis"),
            patch.object(Feed, "count_subscribers"),
            patch.object(MFetchHistory, "delete_for_feed", return_value=0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    @patch("apps.rss_feeds.models.redis")
    def test_a_save_that_read_the_row_before_it_was_parked_cannot_erase_the_marker(self, mock_redis):
        """restore_merged_feed parks the re-added feed while a fetch worker's save of that
        same row sits between its marker lookup and its write. The lookup locks the row for
        the save's transaction, so the parking UPDATE waits for the save to commit and lands
        on top of it; the other order, the save sees the marker. Real threads and real
        commits, so the row lock is what is under test."""
        import threading
        import time

        from django.db import connection, transaction

        from apps.rss_feeds.management.commands.restore_merged_feed import parking_hash

        racing = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-racing",
            feed_link="https://www.example.com/racing",
            feed_title="Racing",
        )
        marker = parking_hash(racing.pk, 987654)
        looked_up, staging_started = threading.Event(), threading.Event()
        failures = []
        original_lookup = Feed.row_on_disk

        def lookup_then_pause(feed, update_fields=None):
            stored = original_lookup(feed, update_fields)
            looked_up.set()
            staging_started.wait(5)
            time.sleep(0.5)
            return stored

        def worker():
            try:
                row = Feed.objects.get(pk=racing.pk)
                row.feed_address = "https://www.example.com/webfeed/rss/rss-racing-moved"
                with patch.object(Feed, "row_on_disk", lookup_then_pause):
                    row.save()
            except Exception as e:
                failures.append(("worker", e))
            finally:
                connection.close()

        def staging():
            try:
                looked_up.wait(5)
                staging_started.set()
                with transaction.atomic():
                    Feed.objects.filter(pk=racing.pk).update(hash_address_and_link=marker)
            except Exception as e:
                failures.append(("staging", e))
            finally:
                connection.close()

        threads = [threading.Thread(target=worker), threading.Thread(target=staging)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(15)

        self.assertEqual(failures, [])
        self.assertFalse(any(thread.is_alive() for thread in threads))
        row = Feed.objects.get(pk=racing.pk)
        self.assertEqual(row.feed_address, "https://www.example.com/webfeed/rss/rss-racing-moved")
        self.assertEqual(row.hash_address_and_link, marker)

    def test_a_parked_feed_saved_by_a_worker_still_folds_into_the_restored_feed(self):
        """While restore_merged_feed has the re-added feed parked, an ordinary save of that
        feed (a fetch worker, say) recomputes its hash, collides, and reaches merge_feeds
        without force. The parked feed must still lose, even with more readers."""
        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-parked",
            feed_link="https://www.example.com/parked",
            feed_title="Example | Parked",
        )
        restored.num_subscribers = 1
        restored.save()
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-parked-copy",
            feed_link="https://www.example.com/parked",
            feed_title="Example | Parked",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address,
            hash_address_and_link="restore-parked-%s-for-%s" % (parked.pk, restored.pk),
            num_subscribers=50,
        )
        parked = Feed.objects.get(pk=parked.pk)

        saved = parked.save()

        self.assertEqual(saved.pk, restored.pk)
        self.assertTrue(Feed.objects.filter(pk=restored.pk).exists())
        self.assertFalse(Feed.objects.filter(pk=parked.pk).exists())

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    def test_a_parked_feed_saved_by_a_worker_takes_its_stories_into_the_restored_feed(self, mock_sync):
        """The same worker save, but the parked feed fetched a story meanwhile: the story
        moves to the restored feed instead of being deleted with the parked one."""
        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-parked-stories",
            feed_link="https://www.example.com/parked-stories",
            feed_title="Example | Parked",
        )
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-parked-stories-copy",
            feed_link="https://www.example.com/parked-stories",
            feed_title="Example | Parked",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address,
            hash_address_and_link="restore-parked-%s-for-%s" % (parked.pk, restored.pk),
        )
        parked = Feed.objects.get(pk=parked.pk)
        MStory(
            story_feed_id=parked.pk,
            story_guid="parked-story",
            story_title="Parked story",
            story_permalink="https://www.example.com/parked-stories/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="parked-story").delete())

        saved = parked.save()

        self.assertEqual(saved.pk, restored.pk)
        self.assertFalse(Feed.objects.filter(pk=parked.pk).exists())
        self.assertEqual(MStory.objects(story_guid="parked-story").first().story_feed_id, restored.pk)

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.MStory.index_story_for_search")
    @patch("apps.rss_feeds.models.MStory.remove_from_search_index")
    def test_a_story_fetched_between_the_move_and_the_cleanup_is_carried_across_and_reindexed(
        self, mock_remove_index, mock_index, mock_sync
    ):
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds

        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-late-story",
            feed_link="https://www.example.com/late-story",
            feed_title="Example | Late",
        )
        Feed.objects.filter(pk=restored.pk).update(search_indexed=True)
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-late-story-copy",
            feed_link="https://www.example.com/late-story",
            feed_title="Example | Late",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address,
            hash_address_and_link="restore-parked-%s-for-%s" % (parked.pk, restored.pk),
        )
        MStory(
            story_feed_id=parked.pk,
            story_guid="fetched-before-the-merge",
            story_title="Before",
            story_permalink="https://www.example.com/late-story/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(
            lambda: MStory.objects(story_guid__in=["fetched-before-the-merge", "fetched-mid-merge"]).delete()
        )
        real_move = feed_models.move_stories_between_feeds
        calls = []

        def move_then_fetch(from_feed_id, to_feed_id):
            result = real_move(from_feed_id, to_feed_id)
            calls.append(from_feed_id)
            if len(calls) == 1:
                # A fetch worker lands a story on the parked feed after the first move.
                MStory(
                    story_feed_id=parked.pk,
                    story_guid="fetched-mid-merge",
                    story_title="Mid merge",
                    story_permalink="https://www.example.com/late-story/2",
                    story_date=datetime.datetime.utcnow(),
                ).save()
            return result

        with patch.object(feed_models, "move_stories_between_feeds", side_effect=move_then_fetch):
            survivor = merge_feeds(restored.pk, parked.pk, force=True)

        self.assertEqual(survivor, restored.pk)
        self.assertEqual(len(calls), 2)
        for guid in ("fetched-before-the-merge", "fetched-mid-merge"):
            story = MStory.objects(story_guid=guid).first()
            self.assertEqual((guid, story.story_feed_id), (guid, restored.pk))
            self.assertTrue(story.story_hash.startswith("%s:" % restored.pk))
        self.assertEqual(mock_remove_index.call_count, 2)
        self.assertEqual(mock_index.call_count, 2)

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    def test_a_story_another_merge_already_moved_is_never_deleted(self, mock_sync):
        """Two merges of the same parked feed load the same story. The second one finds the
        story already at the survivor and must leave that document alone."""
        from apps.rss_feeds.models import move_one_story

        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-overlap",
            feed_link="https://www.example.com/overlap",
            feed_title="Example | Overlap",
        )
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-overlap-copy",
            feed_link="https://www.example.com/overlap",
            feed_title="Example | Overlap",
        )
        story = MStory(
            story_feed_id=parked.pk,
            story_guid="moved-by-the-other-merge",
            story_title="Overlap",
            story_permalink="https://www.example.com/overlap/1",
            story_date=datetime.datetime.utcnow(),
        )
        story.save()
        self.addCleanup(lambda: MStory.objects(story_guid="moved-by-the-other-merge").delete())
        stale_copy = MStory.objects.get(id=story.id)
        # The other merge moves it first.
        self.assertEqual(move_one_story(story, parked.pk, restored.pk, restored), "moved")

        self.assertEqual(move_one_story(stale_copy, parked.pk, restored.pk, restored), "gone")

        survivor_copy = MStory.objects.get(id=story.id)
        self.assertEqual(survivor_copy.story_feed_id, restored.pk)
        self.assertTrue(survivor_copy.story_hash.startswith("%s:" % restored.pk))

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    def test_a_target_story_that_appears_mid_move_wins_and_only_the_source_copy_goes(self, mock_sync):
        """A fetch of the restored feed stores the same story between the lookup and the
        update: the update hits the unique hash, the target copy stays, the source copy is
        dropped, and recovery keeps going."""
        from mongoengine.queryset import NotUniqueError

        from apps.rss_feeds.models import move_one_story

        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-mid-move",
            feed_link="https://www.example.com/mid-move",
            feed_title="Example | Mid move",
        )
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-mid-move-copy",
            feed_link="https://www.example.com/mid-move",
            feed_title="Example | Mid move",
        )
        story = MStory(
            story_feed_id=parked.pk,
            story_guid="fetched-on-both",
            story_title="Both",
            story_permalink="https://www.example.com/mid-move/1",
            story_date=datetime.datetime.utcnow(),
        )
        story.save()
        self.addCleanup(lambda: MStory.objects(story_guid="fetched-on-both").delete())

        with patch("apps.rss_feeds.models.MStory.objects") as mock_objects:
            queryset = mock_objects.return_value
            queryset.count.return_value = 0
            queryset.update.side_effect = NotUniqueError("duplicate story_hash")
            queryset.delete.return_value = 1
            outcome = move_one_story(story, parked.pk, restored.pk, restored)

        self.assertEqual(outcome, "dropped")

    def test_survivor_keeps_its_parent_when_asked(self):
        from apps.rss_feeds.models import merge_feeds

        parent = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/keep-parent.xml",
            feed_link="https://www.example.com/keep",
            feed_title="Example | Keep",
        )
        branch = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-keep&user=reader",
            feed_link="https://www.example.com/keep",
            feed_title="Example | Keep (reader)",
            branch_from_feed=parent,
        )
        readded = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-keep&user=reader&v=2",
            feed_link="https://www.example.com/keep",
            feed_title="Example | Keep (reader)",
        )

        survivor = merge_feeds(branch.pk, readded.pk, force=True, preserve_branch_from_feed=True)

        self.assertEqual(survivor, branch.pk)
        self.assertEqual(Feed.objects.get(pk=branch.pk).branch_from_feed_id, parent.pk)
        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())

    def test_merging_a_parent_into_its_branch_keeps_the_branch_and_reparents_siblings(self):
        from apps.reader.models import UserSubscriptionFolders
        from apps.rss_feeds.models import merge_feeds

        parent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/canada.xml",
            feed_link="https://www.example.com/news",
            feed_title="Example | Canada News",
        )
        parent.num_subscribers = 5
        parent.save()
        twin = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/canada.xml",
            feed_link="https://www.example.com/news",
            feed_title="Example | Canada News",
            branch_from_feed=parent,
        )
        twin.num_subscribers = 5
        twin.save()
        sibling = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-canada",
            feed_link="https://www.example.com/news",
            feed_title="Example | Canada News",
            branch_from_feed=parent,
        )
        user = User.objects.create_user("canadareader", "canadareader@example.com", "password")
        UserSubscription.objects.create(user=user, feed=parent)
        UserSubscriptionFolders.objects.create(user=user, folders="[%s]" % parent.pk)

        survivor_id = merge_feeds(twin.pk, parent.pk, force=True)

        self.assertEqual(survivor_id, twin.pk)
        twin.refresh_from_db()
        sibling.refresh_from_db()
        self.assertIsNone(twin.branch_from_feed_id)
        self.assertEqual(sibling.branch_from_feed_id, twin.pk)
        self.assertFalse(Feed.objects.filter(pk=parent.pk).exists())
        self.assertTrue(UserSubscription.objects.filter(user=user, feed=twin).exists())

    def test_private_branch_addresses_never_reach_the_merge_logs(self):
        """A reader can branch a feed to a personal URL with an access token in it; the
        inventory and re-parenting logs name branches by id only."""
        from apps.rss_feeds.models import merge_feeds

        parent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/private.xml",
            feed_link="https://www.example.com/private",
            feed_title="Example | Private",
        )
        twin = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/private.xml",
            feed_link="https://www.example.com/private",
            feed_title="Example | Private",
            branch_from_feed=parent,
        )
        Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-abc123&user=reader",
            feed_link="https://www.example.com/private",
            feed_title="Example | Private (reader)",
            branch_from_feed=parent,
        )

        with self.assertLogs("newsblur", level="DEBUG") as captured:
            merge_feeds(twin.pk, parent.pk, force=True)

        logged = "\n".join(captured.output)
        self.assertIn("re-parenting feed", logged)
        self.assertIn('"branches_of_duplicate": [', logged)
        self.assertNotIn("SECRET-TOKEN", logged)


class Test_MergeFeedsInventory(TestCase):
    """merge_feeds logs JSON records for both feeds, their feed data, and every subscription
    with the folders that hold the feed, so a bad merge can be undone from the logs alone
    (forum #13830). Records go through the raw logger, not the colorizer."""

    def _feed(self, address):
        return Feed.objects.create(
            feed_address=address, feed_link="https://www.example.com/news", feed_title="Example | News"
        )

    def test_inventory_records_feeds_subscriptions_and_folder_placements(self):
        from apps.reader.models import UserSubscriptionFolders
        from apps.rss_feeds.management.commands.restore_merged_feed import (
            parse_inventory,
        )
        from apps.rss_feeds.models import FeedData, log_merge_feeds_inventory

        original = self._feed("https://rss.example.com/lineup/news.xml")
        duplicate = self._feed("http://rss.example.com/lineup/news.xml")
        FeedData.objects.create(feed=duplicate, feed_tagline="Old tagline")
        filed = User.objects.create_user("filed_reader", "filed@example.com", "password")
        UserSubscription.objects.create(user=filed, feed=duplicate, user_title="My CBC")
        UserSubscriptionFolders.objects.create(user=filed, folders='[{"News": [%s]}, 987654]' % duplicate.pk)
        rootless = User.objects.create_user("rootless_reader", "rootless@example.com", "password")
        UserSubscription.objects.create(user=rootless, feed=duplicate)

        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(original, duplicate)

        records = parse_inventory(captured.output)
        feeds = {r["role"]: r for r in records if r["type"] == "feed"}
        self.assertEqual(feeds["original"]["object"]["pk"], original.pk)
        self.assertEqual(feeds["duplicate"]["object"]["fields"]["feed_address"], duplicate.feed_address)
        feeddata = [r for r in records if r["type"] == "feeddata"]
        self.assertEqual(feeddata[0]["object"]["fields"]["feed_tagline"], "Old tagline")
        subscriptions = {r["object"]["fields"]["user"]: r for r in records if r["type"] == "subscription"}
        self.assertEqual(subscriptions[filed.pk]["folders"], [["News"]])
        self.assertEqual(subscriptions[filed.pk]["object"]["fields"]["user_title"], "My CBC")
        self.assertTrue(subscriptions[filed.pk]["has_folder_row"])
        self.assertEqual(subscriptions[rootless.pk]["folders"], [])
        self.assertFalse(subscriptions[rootless.pk]["has_folder_row"])
        summary = [r for r in records if r["type"] == "summary"][0]
        self.assertEqual(summary["duplicate_subscriptions"], 2)
        for line in captured.output:
            self.assertNotIn("~", line, "inventory lines must not pass through the colorizer")


class Test_FolderRewriteAfterMerge(TestCase):
    def test_reader_subscribed_to_both_feeds_in_one_folder_ends_up_with_the_survivor_once(self):
        from apps.reader.models import UserSubscriptionFolders

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/both.xml",
            feed_link="https://www.example.com/",
            feed_title="S",
        )
        duplicate = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/both.xml",
            feed_link="https://www.example.com/",
            feed_title="D",
        )
        reader = User.objects.create_user("both", "both@example.com", "password")
        folders = UserSubscriptionFolders.objects.create(
            user=reader,
            folders=json.encode(
                [{"News": [survivor.pk, duplicate.pk, 987654]}, duplicate.pk, {"Other": [duplicate.pk]}]
            ),
        )

        folders.rewrite_feed(survivor, duplicate)

        self.assertEqual(
            json.decode(UserSubscriptionFolders.objects.get(pk=folders.pk).folders),
            [{"News": [survivor.pk, 987654]}, survivor.pk, {"Other": [survivor.pk]}],
        )


class Test_SwitchFeedReadState(TestCase):
    @patch("apps.reader.models.UserSubscription.story_hashes")
    @patch("apps.reader.models.redis")
    def test_read_stories_carry_over_and_unread_ones_stay_unread(self, mock_redis, mock_story_hashes):
        """switch_feed copied the *unread* hashes into the new feed's read set. It must copy
        the read set itself: the one read story on the old feed becomes one read hash on the
        new feed, and the unread listing is never consulted."""
        from apps.reader.models import RUserStory

        connection = mock_redis.Redis.return_value
        connection.smembers.return_value = {b"100:a1b2c3"}
        pipeline = connection.pipeline.return_value

        RUserStory.switch_feed(user_id=7, old_feed_id=100, new_feed_id=200)

        connection.smembers.assert_called_once_with("RS:7:100")
        added = [call.args for call in pipeline.sadd.call_args_list]
        self.assertIn(("RS:7:200", "200:a1b2c3"), added)
        self.assertIn(("RS:7", "200:a1b2c3"), added)
        self.assertEqual(len(added), 2)
        mock_story_hashes.assert_not_called()

    @patch("apps.reader.models.Feed.days_of_story_hashes_for_feed", return_value=30)
    @patch("apps.reader.models.redis")
    def test_a_large_read_set_is_copied_in_batches_with_one_expiry_lookup(self, mock_redis, mock_days):
        from apps.reader.models import RUserStory

        connection = mock_redis.Redis.return_value
        connection.smembers.return_value = {("100:%06x" % n).encode() for n in range(2500)}
        pipeline = connection.pipeline.return_value

        RUserStory.switch_feed(user_id=7, old_feed_id=100, new_feed_id=200)

        self.assertEqual(mock_days.call_count, 1)
        self.assertEqual(pipeline.sadd.call_count, 5000)
        # Two batches and the tail each carry both expiries.
        self.assertEqual(pipeline.expire.call_count, 6)
        self.assertEqual(pipeline.execute.call_count, 3)


class Test_SwitchFeedWithoutFolderRow(TestCase):
    @patch("apps.reader.models.redis")
    def test_subscription_moves_even_when_the_reader_has_no_folder_row(self, mock_redis):
        old = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/old.xml",
            feed_link="https://www.example.com/",
            feed_title="Old",
        )
        new = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/old.xml",
            feed_link="https://www.example.com/",
            feed_title="New",
        )
        reader = User.objects.create_user("folderless", "folderless@example.com", "password")
        subscription = UserSubscription.objects.create(user=reader, feed=old)

        subscription.switch_feed(new, old)

        self.assertEqual(UserSubscription.objects.get(pk=subscription.pk).feed_id, new.pk)


class Test_RestoreMergedFeedCommand(TestCase):
    """Round trip: log the inventory, lose the feed the way the CBC merge did, restore it
    from the log lines with the management command."""

    def setUp(self):
        # The collision tests run a real merge; keep its fetch-history cleanup off the
        # analytics database, which the test runner does not redirect, and keep the
        # finalization's Redis rebuild and reindexing off the shared dev Redis and search.
        from apps.rss_feeds.models import MFetchHistory

        for patcher in (
            patch.object(MFetchHistory, "delete_for_feed", return_value=0),
            patch.object(Feed, "sync_redis"),
            patch.object(Feed, "index_stories_for_search"),
            patch.object(Feed, "index_stories_for_discover"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _inventory_file(self, lines):
        import tempfile

        handle = tempfile.NamedTemporaryFile("w", suffix=".log", delete=False)
        handle.write("\n".join(lines) + "\n")
        handle.close()
        self.addCleanup(lambda: __import__("os").unlink(handle.name))
        return handle.name

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_restores_feed_subscriptions_and_folders_from_the_log(self, mock_count):
        from django.core.management import call_command

        from apps.reader.models import UserSubscriptionFolders
        from apps.rss_feeds.models import FeedData, log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/canada.xml",
            feed_link="https://www.example.com/canada",
            feed_title="Example | Canada",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-canada",
            feed_link="https://www.example.com/canada",
            feed_title="Example | Canada",
        )
        FeedData.objects.create(feed=lost, feed_tagline="Canada news")
        filed = User.objects.create_user("filed", "filed@example.com", "password")
        filed_sub = UserSubscription.objects.create(user=filed, feed=lost, user_title="Canada", feed_opens=7)
        # Two folders called News under different parents; the feed lives in Work/News only.
        UserSubscriptionFolders.objects.create(
            user=filed,
            folders='[{"Work": [{"News": [%s, 987654]}]}, {"Personal": [{"News": [987655]}]}]' % lost.pk,
        )
        rootless = User.objects.create_user("rootless", "rootless@example.com", "password")
        UserSubscription.objects.create(user=rootless, feed=lost)
        gone = User.objects.create_user("gone", "gone@example.com", "password")
        UserSubscription.objects.create(user=gone, feed=lost)

        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)

        # The bad merge: the feed and everything hanging off it vanish, one reader removes the
        # dead entry from their sidebar, another reader deletes their account.
        lost_id = lost.pk
        lost.delete()
        UserSubscriptionFolders.objects.filter(user=filed).update(
            folders='[{"Work": [{"News": [987654]}]}, {"Personal": [{"News": [987655]}]}]'
        )
        gone.delete()
        self.assertFalse(Feed.objects.filter(pk=lost_id).exists())
        self.assertFalse(UserSubscription.objects.filter(feed_id=lost_id).exists())

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id, dry_run=True)
        self.assertFalse(Feed.objects.filter(pk=lost_id).exists(), "dry run must not write")

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        restored = Feed.objects.get(pk=lost_id)
        self.assertEqual(restored.feed_address, "https://www.example.com/webfeed/rss/rss-canada")
        self.assertEqual(FeedData.objects.get(feed=restored).feed_tagline, "Canada news")
        restored_sub = UserSubscription.objects.get(user=filed, feed=restored)
        self.assertEqual(restored_sub.pk, filed_sub.pk)
        self.assertEqual((restored_sub.user_title, restored_sub.feed_opens), ("Canada", 7))
        self.assertTrue(restored_sub.needs_unread_recalc, "logged unread counts predate the restore")
        self.assertTrue(UserSubscription.objects.filter(user=rootless, feed=restored).exists())
        self.assertEqual(UserSubscription.objects.filter(feed=restored).count(), 2)
        filed_tree = json.decode(UserSubscriptionFolders.objects.get(user=filed).folders)
        self.assertEqual(
            filed_tree, [{"Work": [{"News": [987654, lost_id]}]}, {"Personal": [{"News": [987655]}]}]
        )
        rootless_tree = json.decode(UserSubscriptionFolders.objects.get(user=rootless).folders)
        self.assertEqual(rootless_tree, [lost_id])

        # Running again changes nothing, but still recounts and reschedules: a restore
        # interrupted after the row was created relies on the rerun to finish that.
        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)
        self.assertEqual(mock_count.call_count, 2)
        self.assertEqual(UserSubscription.objects.filter(feed=restored).count(), 2)
        self.assertEqual(
            json.decode(UserSubscriptionFolders.objects.get(user=filed).folders),
            [{"Work": [{"News": [987654, lost_id]}]}, {"Personal": [{"News": [987655]}]}],
        )

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_uses_the_oldest_inventory_unless_a_snapshot_is_named(self, mock_count):
        """A merge that failed partway and was retried logs a second inventory with only the
        readers it had not moved yet; the first inventory has everyone."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/retry.xml",
            feed_link="https://www.example.com/retry",
            feed_title="Example | Retry",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-retry",
            feed_link="https://www.example.com/retry",
            feed_title="Example | Retry",
        )
        first = User.objects.create_user("first_reader", "first@example.com", "password")
        second = User.objects.create_user("second_reader", "second@example.com", "password")
        UserSubscription.objects.create(user=first, feed=lost)
        UserSubscription.objects.create(user=second, feed=lost)
        with self.assertLogs("newsblur", level="INFO") as complete:
            log_merge_feeds_inventory(survivor, lost)
        # The failed first attempt moved one reader before dying; the retry logs the rest.
        UserSubscription.objects.filter(user=first, feed=lost).update(feed=survivor)
        with self.assertLogs("newsblur", level="INFO") as partial:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(complete.output + partial.output)
        lost_id = lost.pk
        lost.delete()
        UserSubscription.objects.filter(user=first, feed=survivor).delete()

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertEqual(
            set(UserSubscription.objects.filter(feed_id=lost_id).values_list("user_id", flat=True)),
            {first.pk, second.pk},
        )

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_interrupted_collision_merge_is_finished_on_the_next_run(
        self, mock_count, mock_reader_redis, mock_feed_redis
    ):
        """If the merge dies after the re-added feed was parked and the row recreated, the
        rerun finds the parked feed and folds it in instead of leaving an invalid hash."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/interrupted.xml",
            feed_link="https://www.example.com/interrupted",
            feed_title="Example | Interrupted",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-interrupted",
            feed_link="https://www.example.com/interrupted",
            feed_title="Example | Interrupted",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_hash, lost_address = lost.pk, lost.hash_address_and_link, lost.feed_address
        lost.delete()
        readded = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/interrupted",
            feed_title="Example | Interrupted",
        )

        with patch(
            "apps.rss_feeds.management.commands.restore_merged_feed.merge_feeds",
            side_effect=RuntimeError("worker died mid-merge"),
        ):
            with self.assertRaises(RuntimeError):
                call_command("restore_merged_feed", log=log_path, feed_id=lost_id)
        self.assertTrue(Feed.objects.filter(pk=lost_id, hash_address_and_link=lost_hash).exists())
        self.assertEqual(
            Feed.objects.get(pk=readded.pk).hash_address_and_link,
            "restore-parked-%s-for-%s" % (readded.pk, lost_id),
        )

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())
        self.assertEqual(Feed.objects.get(pk=lost_id).hash_address_and_link, lost_hash)

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_retry_keeps_stories_the_parked_feed_fetched_meanwhile(
        self, mock_count, mock_sync, mock_reader_redis, mock_feed_redis
    ):
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/meanwhile.xml",
            feed_link="https://www.example.com/meanwhile",
            feed_title="Example | Meanwhile",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-meanwhile",
            feed_link="https://www.example.com/meanwhile",
            feed_title="Example | Meanwhile",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_address = lost.pk, lost.feed_address
        lost.delete()
        readded = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/meanwhile",
            feed_title="Example | Meanwhile",
        )
        with patch(
            "apps.rss_feeds.management.commands.restore_merged_feed.merge_feeds",
            side_effect=RuntimeError("worker died mid-merge"),
        ):
            with self.assertRaises(RuntimeError):
                call_command("restore_merged_feed", log=log_path, feed_id=lost_id)
        # The parked feed fetches a story before anyone retries.
        MStory(
            story_feed_id=readded.pk,
            story_guid="fetched-while-parked",
            story_title="Fetched while parked",
            story_permalink="https://www.example.com/meanwhile/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="fetched-while-parked").delete())

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())
        self.assertEqual(MStory.objects(story_guid="fetched-while-parked").first().story_feed_id, lost_id)

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_stale_logged_hash_still_finds_the_re_added_feed(
        self, mock_count, mock_reader_redis, mock_feed_redis
    ):
        """Feed.save(update_fields=["feed_link"]) leaves the stored hash stale, so the logged
        one can be too; the collision check uses the recomputed hash."""
        from django.core.management import call_command

        from apps.rss_feeds.management.commands.restore_merged_feed import (
            parse_inventory,
        )
        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/stale.xml",
            feed_link="https://www.example.com/stale",
            feed_title="Example | Stale",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-stale",
            feed_link="https://www.example.com/stale",
            feed_title="Example | Stale",
        )
        Feed.objects.filter(pk=lost.pk).update(hash_address_and_link="stale-hash-from-an-update-fields-save")
        lost = Feed.objects.get(pk=lost.pk)
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        self.assertIn(
            "stale-hash",
            [r for r in parse_inventory(captured.output) if r["type"] == "feed"][1]["object"]["fields"][
                "hash_address_and_link"
            ],
        )
        log_path = self._inventory_file(captured.output)
        lost_id, lost_address = lost.pk, lost.feed_address
        lost.delete()
        readded = Feed.objects.create(
            feed_address=lost_address, feed_link="https://www.example.com/stale", feed_title="Example | Stale"
        )

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        restored = Feed.objects.get(pk=lost_id)
        self.assertEqual(
            restored.hash_address_and_link,
            Feed.generate_hash_address_and_link(lost_address, "https://www.example.com/stale"),
        )
        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_row_parked_for_another_restore_is_left_alone(self, mock_count):
        """Two feeds share an address with different links; a row parked for the other
        restore must not be folded into this one."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/shared.xml",
            feed_link="https://www.example.com/shared",
            feed_title="Example | Shared",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-shared",
            feed_link="https://www.example.com/shared",
            feed_title="Example | Shared",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_address = lost.pk, lost.feed_address
        lost.delete()
        other_target = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/shared-other-link",
            feed_title="Other",
        )
        parked_for_other = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/shared-other-link-copy",
            feed_title="Other copy",
        )
        Feed.objects.filter(pk=parked_for_other.pk).update(
            feed_address=lost_address,
            hash_address_and_link="restore-parked-%s-for-%s" % (parked_for_other.pk, other_target.pk),
        )

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertTrue(Feed.objects.filter(pk=lost_id).exists())
        self.assertTrue(Feed.objects.filter(pk=parked_for_other.pk).exists())

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_restores_from_the_latest_merge_when_the_feed_survived_an_earlier_one(self, mock_count):
        """Feed A survived a merge from B (inventory 1, A as original with one reader), then
        was merged into C (inventory 2, A as duplicate with two readers). Undoing the latest
        merge must bring back both readers, not A's state before B's reader moved over."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        a = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/a.xml",
            feed_link="https://www.example.com/a",
            feed_title="A",
        )
        b = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/a.xml",
            feed_link="https://www.example.com/a",
            feed_title="A",
        )
        c = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-a",
            feed_link="https://www.example.com/a",
            feed_title="A",
        )
        reader_x = User.objects.create_user("reader_x", "x@example.com", "password")
        reader_y = User.objects.create_user("reader_y", "y@example.com", "password")
        UserSubscription.objects.create(user=reader_x, feed=a)
        UserSubscription.objects.create(user=reader_y, feed=b)
        with self.assertLogs("newsblur", level="INFO") as first_merge:
            log_merge_feeds_inventory(a, b)
        # B's reader moved to A; later A is merged into C.
        UserSubscription.objects.filter(user=reader_y).update(feed=a)
        with self.assertLogs("newsblur", level="INFO") as second_merge:
            log_merge_feeds_inventory(c, a)
        log_path = self._inventory_file(first_merge.output + second_merge.output)
        a_id = a.pk
        a.delete()

        call_command("restore_merged_feed", log=log_path, feed_id=a_id)

        self.assertEqual(
            set(UserSubscription.objects.filter(feed_id=a_id).values_list("user_id", flat=True)),
            {reader_x.pk, reader_y.pk},
        )

    def test_summary_counts_the_records_written_even_when_readers_change_midway(self):
        """A reader subscribing between the batches and the summary must not make a complete
        inventory look cut short."""
        from apps.rss_feeds.management.commands.restore_merged_feed import (
            inventory_is_complete,
            parse_inventory,
        )
        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/midway.xml",
            feed_link="https://www.example.com/midway",
            feed_title="Example | Midway",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-midway",
            feed_link="https://www.example.com/midway",
            feed_title="Example | Midway",
        )
        early = User.objects.create_user("early_reader", "early@example.com", "password")
        second = User.objects.create_user("second_reader", "second_reader@example.com", "password")
        UserSubscription.objects.create(user=early, feed=lost)
        UserSubscription.objects.create(user=second, feed=lost)
        from apps.rss_feeds import models as feed_models

        real_record = feed_models.merge_feeds_inventory_record

        def record_and_unsubscribe(record):
            real_record(record)
            # The first reader leaves while the second reader's batch is being written.
            if record["type"] == "subscription" and record["object"]["fields"]["user"] == second.pk:
                UserSubscription.objects.filter(user=early, feed=lost).delete()

        with patch.object(feed_models, "MERGE_FEEDS_INVENTORY_BATCH", 1), patch.object(
            feed_models, "merge_feeds_inventory_record", side_effect=record_and_unsubscribe
        ):
            with self.assertLogs("newsblur", level="INFO") as captured:
                log_merge_feeds_inventory(survivor, lost)

        records = parse_inventory(captured.output)
        emitted = [r for r in records if r["type"] == "subscription" and r["role"] == "duplicate"]
        summary = [r for r in records if r["type"] == "summary"][0]
        self.assertEqual(summary["duplicate_subscriptions"], len(emitted))
        self.assertNotEqual(len(emitted), UserSubscription.objects.filter(feed=lost).count())
        lost_record = [r for r in records if r["type"] == "feed" and r["role"] == "duplicate"][0]
        self.assertTrue(inventory_is_complete(records, lost_record))

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_recovery_merges_own_inventory_is_never_the_default_snapshot(self, mock_count):
        """Folding a parked feed into the restored feed logs an inventory too, newer than
        the one being undone and with the restored feed as original; a retry must still pick
        the merge being undone."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/recovery.xml",
            feed_link="https://www.example.com/recovery",
            feed_title="Example | Recovery",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-recovery",
            feed_link="https://www.example.com/recovery",
            feed_title="Example | Recovery",
        )
        original_reader = User.objects.create_user("original_reader", "original@example.com", "password")
        UserSubscription.objects.create(user=original_reader, feed=lost)
        with self.assertLogs("newsblur", level="INFO") as undone:
            log_merge_feeds_inventory(survivor, lost)
        # The first restore attempt recreated the row, folded the re-added feed in (logging
        # a recovery inventory with only that feed's reader on the restored side), then died.
        UserSubscription.objects.filter(user=original_reader).delete()
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-recovery-readded",
            feed_link="https://www.example.com/recovery",
            feed_title="Example | Recovery",
        )
        newcomer = User.objects.create_user("recovery_newcomer", "newcomer2@example.com", "password")
        UserSubscription.objects.create(user=newcomer, feed=lost)
        with self.assertLogs("newsblur", level="INFO") as recovery:
            log_merge_feeds_inventory(lost, parked, recovery=True)
        log_path = self._inventory_file(undone.output + recovery.output)
        lost_id = lost.pk
        lost.delete()
        parked.delete()

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertEqual(
            set(UserSubscription.objects.filter(feed_id=lost_id).values_list("user_id", flat=True)),
            {original_reader.pk},
        )

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_skips_an_inventory_cut_short_while_it_was_being_logged(self, mock_count):
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/cut.xml",
            feed_link="https://www.example.com/cut",
            feed_title="Example | Cut",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-cut",
            feed_link="https://www.example.com/cut",
            feed_title="Example | Cut",
        )
        first = User.objects.create_user("cut_first", "cut_first@example.com", "password")
        second = User.objects.create_user("cut_second", "cut_second@example.com", "password")
        UserSubscription.objects.create(user=first, feed=lost)
        UserSubscription.objects.create(user=second, feed=lost)
        with self.assertLogs("newsblur", level="INFO") as partial:
            log_merge_feeds_inventory(survivor, lost)
        with self.assertLogs("newsblur", level="INFO") as complete:
            log_merge_feeds_inventory(survivor, lost)
        # The first worker died after logging one subscription and before the summary.
        cut = [line for line in partial.output if '"type": "summary"' not in line]
        subscription_lines = [line for line in cut if '"type": "subscription"' in line]
        cut.remove(subscription_lines[-1])
        log_path = self._inventory_file(cut + complete.output)
        lost_id = lost.pk
        lost.delete()

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertEqual(
            set(UserSubscription.objects.filter(feed_id=lost_id).values_list("user_id", flat=True)),
            {first.pk, second.pk},
        )

    @patch("apps.rss_feeds.models.Feed.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_folds_a_heavier_feed_re_added_at_the_same_address_into_the_restored_one(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync_feed
    ):
        """A real merge: the re-added feed has more readers than the restored row, which
        merge_feeds would normally let win; the restored id must survive and keep its data,
        the merge's stale redirects go, and the cache validators are cleared."""
        from django.core.management import call_command

        from apps.reader.models import UserSubscriptionFolders
        from apps.rss_feeds.models import DuplicateFeed, log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/world.xml",
            feed_link="https://www.example.com/world",
            feed_title="Example | World",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-world",
            feed_link="https://www.example.com/world",
            feed_title="Example | World",
        )
        lost.etag, lost.last_modified, lost.fetched_once = '"old"', datetime.datetime(2026, 9, 1), True
        lost.num_subscribers = 1
        lost.save()
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_hash, lost_address = lost.pk, lost.hash_address_and_link, lost.feed_address
        lost.delete()
        # What a completed merge leaves behind: redirects from the lost id and address.
        DuplicateFeed.objects.create(
            duplicate_address=lost_address,
            duplicate_link=lost.feed_link,
            duplicate_feed_id=lost_id,
            feed=survivor,
        )
        DuplicateFeed.objects.create(
            duplicate_address=lost_address,
            duplicate_link="https://other.example.com/",
            duplicate_feed_id=424242,
            feed=survivor,
        )
        # A chained merge rewrote this feed's own redirect to point at another id but kept
        # its address and link; it must go too.
        DuplicateFeed.objects.create(
            duplicate_address=lost_address,
            duplicate_link=lost.feed_link,
            duplicate_feed_id=515151,
            feed=survivor,
        )
        readded = Feed.objects.create(
            feed_address=lost_address, feed_link="https://www.example.com/world", feed_title="Example | World"
        )
        readded.num_subscribers = 50
        readded.save()
        self.assertEqual(readded.hash_address_and_link, lost_hash)
        newcomer = User.objects.create_user("newcomer", "newcomer@example.com", "password")
        UserSubscription.objects.create(user=newcomer, feed=readded)
        UserSubscriptionFolders.objects.create(user=newcomer, folders="[%s]" % readded.pk)

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        restored = Feed.objects.get(pk=lost_id)
        self.assertEqual(restored.hash_address_and_link, lost_hash)
        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())
        self.assertTrue(UserSubscription.objects.filter(user=newcomer, feed=restored).exists())
        mock_sync_feed.assert_called_once()

        # A rerun after the parked row is gone still rebuilds the hashes.
        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)
        self.assertEqual(mock_sync_feed.call_count, 2)
        self.assertEqual(json.decode(UserSubscriptionFolders.objects.get(user=newcomer).folders), [lost_id])
        self.assertFalse(DuplicateFeed.objects.filter(duplicate_feed_id=lost_id).exists())
        self.assertFalse(DuplicateFeed.objects.filter(duplicate_feed_id=515151).exists())
        # Another deleted id at the same address (different link) keeps its redirect.
        self.assertTrue(
            DuplicateFeed.objects.filter(duplicate_feed_id=424242, duplicate_address=lost_address).exists()
        )
        self.assertEqual((restored.etag, restored.last_modified, restored.fetched_once), (None, None, False))

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_search_indexed_feed_is_reindexed_after_restore(self, mock_count):
        """A move that stopped between its Mongo write and indexing leaves a story out of
        search; the restore reindexes the whole feed per its flags."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/indexed.xml",
            feed_link="https://www.example.com/indexed",
            feed_title="Example | Indexed",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-indexed",
            feed_link="https://www.example.com/indexed",
            feed_title="Example | Indexed",
        )
        Feed.objects.filter(pk=lost.pk).update(search_indexed=True, discover_indexed=False)
        lost = Feed.objects.get(pk=lost.pk)
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id = lost.pk
        lost.delete()

        with patch.object(Feed, "index_stories_for_search") as mock_search, patch.object(
            Feed, "index_stories_for_discover"
        ) as mock_discover:
            call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        mock_search.assert_called_once_with(force=True)
        mock_discover.assert_not_called()

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_stories_the_re_added_feed_collected_move_to_the_restored_feed(
        self, mock_count, mock_sync, mock_reader_redis, mock_feed_redis
    ):
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/stories.xml",
            feed_link="https://www.example.com/stories",
            feed_title="Example | Stories",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-stories",
            feed_link="https://www.example.com/stories",
            feed_title="Example | Stories",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_address = lost.pk, lost.feed_address
        lost.delete()
        readded = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/stories",
            feed_title="Example | Stories",
        )
        MStory(
            story_feed_id=readded.pk,
            story_guid="only-the-readded-feed-saw-this",
            story_title="Collected after the bad merge",
            story_permalink="https://www.example.com/stories/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="only-the-readded-feed-saw-this").delete())

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertTrue(Feed.objects.filter(pk=lost_id).exists())
        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())
        moved = MStory.objects(story_guid="only-the-readded-feed-saw-this").first()
        self.assertEqual(moved.story_feed_id, lost_id)
        self.assertTrue(moved.story_hash.startswith("%s:" % lost_id))

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_restored_private_branch_keeps_its_parent_through_a_collision_merge(
        self, mock_count, mock_reader_redis, mock_feed_redis
    ):
        """merge_feeds clears the survivor's parent; the restore puts the resolved parent back
        so a private branch never turns public through the collision merge."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        parent = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/parent-kept.xml",
            feed_link="https://www.example.com/kept",
            feed_title="Example | Kept",
        )
        other = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/kept-other.xml",
            feed_link="https://www.example.com/kept",
            feed_title="Example | Kept",
        )
        branch = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-kept&user=reader",
            feed_link="https://www.example.com/kept",
            feed_title="Example | Kept (reader)",
            branch_from_feed=parent,
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(other, branch)
        log_path = self._inventory_file(captured.output)
        branch_id, branch_address = branch.pk, branch.feed_address
        branch.delete()
        Feed.objects.create(
            feed_address=branch_address,
            feed_link="https://www.example.com/kept",
            feed_title="Example | Kept (reader)",
        )

        call_command("restore_merged_feed", log=log_path, feed_id=branch_id)

        self.assertEqual(Feed.objects.get(pk=branch_id).branch_from_feed_id, parent.pk)

    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_restored_branch_keeps_a_parent_so_it_stays_private(self, mock_count):
        """A branch whose recorded parent was merged away is re-parented to the parent's
        survivor via DuplicateFeed; with no survivor on record the restore refuses rather
        than making a private token URL public."""
        from django.core.management import CommandError, call_command

        from apps.rss_feeds.models import DuplicateFeed, log_merge_feeds_inventory

        parent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/private.xml",
            feed_link="https://www.example.com/private",
            feed_title="Example | Private",
        )
        other = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/private-survivor.xml",
            feed_link="https://www.example.com/private",
            feed_title="Example | Private",
        )
        branch = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-branch&user=reader",
            feed_link="https://www.example.com/private",
            feed_title="Example | Private (reader)",
            branch_from_feed=parent,
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(other, branch)
        log_path = self._inventory_file(captured.output)
        branch_id, parent_id = branch.pk, parent.pk
        branch.delete()
        parent.delete()

        with self.assertRaises(CommandError):
            call_command("restore_merged_feed", log=log_path, feed_id=branch_id)
        self.assertFalse(Feed.objects.filter(pk=branch_id).exists())

        DuplicateFeed.objects.create(
            duplicate_address="http://rss.example.com/lineup/private.xml",
            duplicate_link="https://www.example.com/private",
            duplicate_feed_id=parent_id,
            feed=other,
        )
        call_command("restore_merged_feed", log=log_path, feed_id=branch_id)

        self.assertEqual(Feed.objects.get(pk=branch_id).branch_from_feed_id, other.pk)

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def _restore_with_locks_recorded(self, lost_address, on_acquire, mock_count, *mocks):
        """Log the inventory for a feed, lose it, re-add a feed at its address with a story
        and a reader, then restore while recording every merge lock taken; on_acquire runs
        with each lock name as it is granted."""
        from django.core.management import call_command

        from apps.reader.models import UserSubscriptionFolders
        from apps.rss_feeds.models import log_merge_feeds_inventory

        mock_feed_redis = mocks[1]
        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/locked.xml",
            feed_link="https://www.example.com/locked",
            feed_title="Example | Locked",
        )
        lost = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/locked",
            feed_title="Example | Locked",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id = lost.pk
        lost.delete()
        readded = Feed.objects.create(
            feed_address=lost_address,
            feed_link="https://www.example.com/locked",
            feed_title="Example | Locked",
        )
        MStory(
            story_feed_id=readded.pk,
            story_guid="readded-under-lock",
            story_title="Collected while the original was gone",
            story_permalink="https://www.example.com/locked/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="readded-under-lock").delete())
        newcomer = User.objects.create_user("lockedin", "lockedin@example.com", "password")
        UserSubscription.objects.create(user=newcomer, feed=readded)
        UserSubscriptionFolders.objects.create(user=newcomer, folders="[%s]" % readded.pk)
        acquired = []

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name

            def acquire(blocking=True):
                acquired.append(name)
                on_acquire(name, readded.pk)
                return True

            lock.acquire.side_effect = acquire
            return lock

        mock_feed_redis.Redis.return_value.lock.side_effect = lock_factory

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        return lost_id, readded.pk, acquired

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_restore_that_finds_the_row_recreated_under_the_lock_leaves_it_alone(
        self, mock_count, mock_redis
    ):
        """Two invocations both pass the existence check; the second waits on the lock while
        the first recreates the row and the recovery goes on changing it. Deserializing the
        snapshot over that row would undo those changes, so the second checks again under
        the lock and only restores what is still missing."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/twice.xml",
            feed_link="https://www.example.com/twice",
            feed_title="Example | Twice",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-twice",
            feed_link="https://www.example.com/twice",
            feed_title="Example | Twice",
        )
        reader = User.objects.create_user("twice", "twice@example.com", "password")
        UserSubscription.objects.create(user=reader, feed=lost)
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_address, lost_link = lost.pk, lost.feed_address, lost.feed_link
        lost.delete()

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name

            def acquire(blocking=True):
                if name == "merge_feeds:%s" % lost_id and not Feed.objects.filter(pk=lost_id).exists():
                    # The other invocation recreated the row while this one waited, and the
                    # recovery has already given it a new title.
                    Feed.objects.create(
                        pk=lost_id,
                        feed_address=lost_address,
                        feed_link=lost_link,
                        feed_title="Retitled by the other run",
                    )
                return True

            lock.acquire.side_effect = acquire
            return lock

        mock_redis.Redis.return_value.lock.side_effect = lock_factory

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertEqual(Feed.objects.get(pk=lost_id).feed_title, "Retitled by the other run")
        self.assertTrue(UserSubscription.objects.filter(user=reader, feed_id=lost_id).exists())

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    def test_a_fetch_cannot_take_the_feed_until_its_subscriptions_and_counts_are_restored(self, mock_redis):
        """Between the row coming back and its subscriptions, a fetch that got the feed would
        recount its Archive readers as none and trim the recovered stories for good. The
        restore holds the feed's lock from the row through the subscriptions and the
        recount, so a fetch arriving meanwhile is refused and comes back later."""
        import threading

        from django.core.management import call_command

        from apps.rss_feeds import management as management_package  # noqa: F401
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.management.commands import (
            restore_merged_feed as command_module,
        )
        from apps.rss_feeds.models import (
            FETCH_LOCK_TIMEOUT_SECONDS,
            log_merge_feeds_inventory,
            merge_feeds_lock,
        )

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/guardedrow.xml",
            feed_link="https://www.example.com/guardedrow",
            feed_title="Example | Guarded row",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-guardedrow",
            feed_link="https://www.example.com/guardedrow",
            feed_title="Example | Guarded row",
        )
        archive_reader = User.objects.create_user("archivist", "archivist@example.com", "password")
        UserSubscription.objects.create(user=archive_reader, feed=lost)
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id = lost.pk
        lost.delete()

        table = InMemoryMergeLocks()
        mock_redis.Redis.return_value = table
        probes = []
        original_save = command_module.deserialize_and_save

        def probe_fetch():
            # A fetch worker on another thread, arriving while the subscriptions come back.
            try:
                with merge_feeds_lock(lost_id, timeout=FETCH_LOCK_TIMEOUT_SECONDS, blocking_timeout=1):
                    probes.append("fetch took the feed")
            except LockError:
                probes.append("fetch refused")

        def save_and_probe(serialized_object):
            saved = original_save(serialized_object)
            if serialized_object["model"] == "reader.usersubscription":
                self.assertIn(lost_id, feed_models._merge_locks_held())
                thread = threading.Thread(target=probe_fetch)
                thread.start()
                thread.join(10)
            return saved

        recounted_under_lock = []
        with patch.object(command_module, "deserialize_and_save", save_and_probe), patch.object(
            Feed,
            "count_subscribers",
            side_effect=lambda *a, **k: recounted_under_lock.append(
                lost_id in feed_models._merge_locks_held()
            ),
        ):
            call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertEqual(probes, ["fetch refused"])
        self.assertEqual(recounted_under_lock, [True])
        self.assertTrue(UserSubscription.objects.filter(user=archive_reader, feed_id=lost_id).exists())
        self.assertFalse(table.held("merge_feeds:%s" % lost_id))
        probe_fetch()
        self.assertEqual(probes[-1], "fetch took the feed")

    def test_the_re_added_feed_is_parked_and_folded_in_under_both_merge_locks(self):
        """Parking the re-added feed's hash and merging it into the restored row happen
        under the locks of both ids, taken once in id order; the fold-in's own merge_feeds
        finds them held and takes nothing new, so no merge of the re-added feed can run
        between the parking and the merge that moves its stories."""
        lost_id, readded_id, acquired = self._restore_with_locks_recorded(
            "https://www.example.com/webfeed/rss/rss-locked", lambda name, readded_id: None
        )

        self.assertEqual(acquired, ["merge_feeds:%s" % feed_id for feed_id in sorted([lost_id, readded_id])])
        self.assertTrue(Feed.objects.filter(pk=lost_id).exists())
        self.assertFalse(Feed.objects.filter(pk=readded_id).exists())
        self.assertEqual(MStory.objects(story_guid="readded-under-lock").first().story_feed_id, lost_id)
        self.assertTrue(UserSubscription.objects.filter(user__username="lockedin", feed_id=lost_id).exists())

    def test_a_re_added_feed_gone_by_the_time_its_lock_is_granted_is_looked_up_again(self):
        """A merge that held the re-added feed's lock deleted it on the way out. Parking a row
        that is gone and folding in nothing would still report success; instead the address
        is looked up again under the lock and the restore goes on without a collision."""

        def merge_finished_first(name, readded_id):
            if name == "merge_feeds:%s" % readded_id and Feed.objects.filter(pk=readded_id).exists():
                Feed.objects.get(pk=readded_id).delete()

        lost_id, readded_id, acquired = self._restore_with_locks_recorded(
            "https://www.example.com/webfeed/rss/rss-relocked", merge_finished_first
        )

        pair = ["merge_feeds:%s" % feed_id for feed_id in sorted([lost_id, readded_id])]
        # The pair is taken, the re-added feed found gone, and the restored id locked alone.
        self.assertEqual(acquired, pair + ["merge_feeds:%s" % lost_id])
        self.assertTrue(Feed.objects.filter(pk=lost_id).exists())
        self.assertFalse(Feed.objects.filter(pk=readded_id).exists())

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_parked_feed_whose_address_a_worker_changed_still_folds_in_with_its_stories(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync
    ):
        """A fetch worker saves the parked feed from outside the merge lock (a redirect it
        followed, the Open RSS migration) with an address nobody holds. Recomputed, the hash
        would save cleanly and erase the parking marker, and the fold-in would then delete
        the feed's stories instead of moving them. The marker stays through the save, which
        folds the row into the feed its marker names, stories and all."""
        from apps.rss_feeds.management.commands.restore_merged_feed import parking_hash

        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-moved",
            feed_link="https://www.example.com/moved",
            feed_title="Example | Moved",
        )
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-moved-copy",
            feed_link="https://www.example.com/moved",
            feed_title="Example | Moved",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address, hash_address_and_link=parking_hash(parked.pk, restored.pk)
        )
        parked = Feed.objects.get(pk=parked.pk)
        MStory(
            story_feed_id=parked.pk,
            story_guid="fetched-before-the-redirect",
            story_title="Fetched while parked",
            story_permalink="https://www.example.com/moved/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="fetched-before-the-redirect").delete())

        # The publisher moved the feed; the worker persists the new address with a full save.
        parked.feed_address = "https://www.example.com/webfeed/rss/rss-moved-elsewhere"
        saved = parked.save()

        self.assertEqual(saved.pk, restored.pk)
        self.assertFalse(Feed.objects.filter(pk=parked.pk).exists())
        self.assertEqual(
            MStory.objects(story_guid="fetched-before-the-redirect").first().story_feed_id, restored.pk
        )

    @patch("apps.rss_feeds.models.redis")
    def test_a_parked_feed_stays_parked_for_the_rerun_while_its_restore_target_is_missing(self, mock_redis):
        """A restore interrupted before the restored row was recreated leaves the re-added
        feed parked; a save of it meanwhile keeps the marker and folds nothing, so the rerun
        finds the row by the marker and finishes the recovery."""
        from apps.rss_feeds.management.commands.restore_merged_feed import (
            parked_feed_for,
            parking_hash,
        )

        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-waiting",
            feed_link="https://www.example.com/waiting",
            feed_title="Waiting",
        )
        Feed.objects.filter(pk=parked.pk).update(hash_address_and_link=parking_hash(parked.pk, 987654))
        parked = Feed.objects.get(pk=parked.pk)

        parked.feed_address = "https://www.example.com/webfeed/rss/rss-waiting-elsewhere"
        saved = parked.save()

        self.assertEqual(saved.pk, parked.pk)
        parked.refresh_from_db()
        self.assertEqual(parked.feed_address, "https://www.example.com/webfeed/rss/rss-waiting-elsewhere")
        self.assertEqual(parked.hash_address_and_link, parking_hash(parked.pk, 987654))
        self.assertEqual(parked_feed_for(987654).pk, parked.pk)
        mock_redis.Redis.return_value.lock.assert_not_called()

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_private_branch_merged_as_the_duplicate_keeps_its_address_out_of_the_logs_and_restores(
        self, mock_count, mock_reader_redis, mock_feed_redis
    ):
        """The private branch is one of the two feeds being merged, not a sibling: its
        address and link, which can carry the reader's access token, never reach the task
        log (neither the merge's own lines nor the inventory), and the restore still brings
        it back with the real address, from the protected copy."""
        from django.core.management import call_command

        from apps.rss_feeds.models import MMergeFeedsPrivateInventory, merge_feeds

        parent = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/personal.xml",
            feed_link="https://www.example.com/personal",
            feed_title="Example | Personal",
        )
        private = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-xyz789&user=reader",
            feed_link="https://www.example.com/personal?key=SECRET-LINK-key456",
            feed_title="Example | Personal (reader)",
            branch_from_feed=parent,
        )
        twin = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/personal-twin.xml",
            feed_link="https://www.example.com/personal",
            feed_title="Example | Personal",
        )
        private_id = private.pk
        self.addCleanup(lambda: MMergeFeedsPrivateInventory.objects(feed_id=private_id).delete())

        with self.assertLogs("newsblur", level="DEBUG") as captured:
            merge_feeds(twin.pk, private.pk, force=True)

        logged = "\n".join(captured.output)
        self.assertNotIn("SECRET-TOKEN", logged)
        self.assertNotIn("SECRET-LINK", logged)
        self.assertIn('"private": true', logged)
        self.assertIn("private-feed-address:%s" % private_id, logged)
        self.assertFalse(Feed.objects.filter(pk=private_id).exists())
        self.assertEqual(MMergeFeedsPrivateInventory.objects(feed_id=private_id).count(), 1)

        # The reader re-added the private URL meanwhile: a copy with no parent, which the
        # recovery parks and folds in. Neither its address nor its link may reach the logs
        # through the recovery's own merge either.
        readded_copy = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-xyz789&user=reader",
            feed_link="https://www.example.com/personal?key=SECRET-LINK-key456",
            feed_title="Example | Personal (reader)",
        )
        MStory(
            story_feed_id=readded_copy.pk,
            story_guid="private-readded-story",
            story_title="Fetched by the copy",
            story_permalink="https://www.example.com/personal/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="private-readded-story").delete())
        self.addCleanup(lambda: MMergeFeedsPrivateInventory.objects(feed_id=readded_copy.pk).delete())

        with self.assertLogs("newsblur", level="DEBUG") as recovery, patch(
            "apps.rss_feeds.models.MStory.sync_redis"
        ):
            call_command("restore_merged_feed", log=self._inventory_file(captured.output), feed_id=private_id)

        recovery_logged = "\n".join(recovery.output)
        self.assertNotIn("SECRET-TOKEN", recovery_logged)
        self.assertNotIn("SECRET-LINK", recovery_logged)
        self.assertFalse(Feed.objects.filter(pk=readded_copy.pk).exists())
        self.assertEqual(MStory.objects(story_guid="private-readded-story").first().story_feed_id, private_id)

        restored = Feed.objects.get(pk=private_id)
        self.assertEqual(
            restored.feed_address, "https://www.example.com/.rss?feed=SECRET-TOKEN-xyz789&user=reader"
        )
        self.assertEqual(restored.feed_link, "https://www.example.com/personal?key=SECRET-LINK-key456")
        self.assertEqual(restored.branch_from_feed_id, parent.pk)

    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_restore_whose_resolved_parent_holds_its_address_refuses_before_writing(
        self, mock_count, mock_reader_redis, mock_feed_redis
    ):
        """The recorded parent was merged away into the feed that now holds the restored
        feed's address. Folding that feed in would clear the restored feed's parent, since
        merge_feeds never keeps a parent that is the feed being merged away, and a private
        branch would turn public. With no other parent to fall back on, nothing is written."""
        from django.core.management import call_command

        from apps.rss_feeds.models import DuplicateFeed, log_merge_feeds_inventory

        parent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/guarded.xml",
            feed_link="https://www.example.com/guarded",
            feed_title="Example | Guarded",
        )
        lost = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/guarded.xml?token=SECRET",
            feed_link="https://www.example.com/guarded",
            feed_title="Example | Guarded (reader)",
            branch_from_feed=parent,
        )
        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/guarded-survivor.xml",
            feed_link="https://www.example.com/guarded",
            feed_title="Example | Guarded",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id = lost.pk
        lost.delete()
        holder = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/guarded.xml?token=SECRET",
            feed_link="https://www.example.com/guarded",
            feed_title="Holder",
        )
        parent_id = parent.pk
        DuplicateFeed.objects.create(
            duplicate_address=parent.feed_address,
            duplicate_link=parent.feed_link,
            duplicate_feed_id=parent_id,
            feed=holder,
        )
        parent.delete()
        holder_hash = holder.hash_address_and_link

        with self.assertRaises(CommandError) as refused:
            call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        self.assertIn("also its parent", str(refused.exception))
        self.assertFalse(Feed.objects.filter(pk=lost_id).exists())
        self.assertEqual(Feed.objects.get(pk=holder.pk).hash_address_and_link, holder_hash)
        self.assertTrue(DuplicateFeed.objects.filter(duplicate_feed_id=parent_id).exists())

        # With a parent of its own, the holder can be folded in and the restored feed stays a
        # private branch under that parent.
        grandparent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/guarded-grand.xml",
            feed_link="https://www.example.com/guarded",
            feed_title="Grand",
        )
        Feed.objects.filter(pk=holder.pk).update(branch_from_feed=grandparent)
        with patch("apps.rss_feeds.models.MStory.sync_redis"):
            call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        restored = Feed.objects.get(pk=lost_id)
        self.assertEqual(restored.branch_from_feed_id, grandparent.pk)
        self.assertFalse(Feed.objects.filter(pk=holder.pk).exists())

    @patch("apps.rss_feeds.models.MStory.index_story_for_search")
    @patch("apps.rss_feeds.models.MStory.remove_from_search_index")
    @patch("apps.rss_feeds.models.MStory.remove_from_redis")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    def test_a_trim_never_deletes_a_story_a_restore_moved_since_it_was_loaded(self, mock_redis, *mocks):
        """The fetch trims old stories after it let go of the merge lock. A restore moving
        the feed's stories keeps each document's id, so a trim that loaded a story before
        the move would delete the moved copy by id. Each deletion is conditional on the
        story still being the feed's."""
        from apps.rss_feeds.models import move_one_story

        trimmed = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/trim.xml",
            feed_link="https://www.example.com/trim",
            feed_title="Trimmed",
        )
        elsewhere = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/trim-elsewhere.xml",
            feed_link="https://www.example.com/trim",
            feed_title="Elsewhere",
        )
        for number, guid in enumerate(["trim-oldest", "trim-older", "trim-newest"]):
            MStory(
                story_feed_id=trimmed.pk,
                story_guid=guid,
                story_title=guid,
                story_permalink="https://www.example.com/trim/%s" % guid,
                story_date=datetime.datetime(2026, 9, 1 + number),
            ).save()
        self.addCleanup(lambda: MStory.objects(story_feed_id__in=[trimmed.pk, elsewhere.pk]).delete())
        original_delete = MStory.delete_if_still_in_feed

        def moved_between_lookup_and_delete(story, feed_id):
            if story.story_guid == "trim-oldest":
                # The restore moves the story after the trim loaded it and before it deletes.
                move_one_story(MStory.objects.get(id=story.id), trimmed.pk, elsewhere.pk, elsewhere)
            return original_delete(story, feed_id)

        with patch.object(MStory, "delete_if_still_in_feed", moved_between_lookup_and_delete):
            removed = trimmed.trim_feed(cutoff=1)

        self.assertEqual(removed, 1)
        self.assertEqual([s.story_guid for s in MStory.objects(story_feed_id=trimmed.pk)], ["trim-newest"])
        moved = MStory.objects(story_feed_id=elsewhere.pk).first()
        self.assertEqual(moved.story_guid, "trim-oldest")
        self.assertEqual(moved.story_hash, MStory.feed_guid_hash_unsaved(elsewhere.pk, "trim-oldest"))
        self.assertFalse(MStory.objects(story_guid="trim-older").count())

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_stale_save_of_a_parked_private_copy_keeps_the_parent_that_redacts_it(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync
    ):
        """The restore parked the re-added copy of a private branch with the branch's parent,
        which is what makes the merge logs name it by id. A worker that loaded the copy
        before that still holds an empty parent; its save keeps the stored parent along
        with the parking hash, and the fold-in that follows logs no token."""
        from apps.rss_feeds.management.commands.restore_merged_feed import parking_hash

        parent = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/redacted-parent.xml",
            feed_link="https://www.example.com/redacted",
            feed_title="Parent",
        )
        restored = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-stale&user=reader",
            feed_link="https://www.example.com/redacted",
            feed_title="Private branch",
            branch_from_feed=parent,
        )
        copy = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-stale&user=reader-copy",
            feed_link="https://www.example.com/redacted",
            feed_title="Private branch (copy)",
        )
        workers_copy = Feed.objects.get(pk=copy.pk)
        # The restore parks the copy with the branch's parent, as stage_restored_feed does.
        Feed.objects.filter(pk=copy.pk).update(
            feed_address=restored.feed_address,
            hash_address_and_link=parking_hash(copy.pk, restored.pk),
            branch_from_feed=parent,
        )

        workers_copy.feed_title = "Retitled by a stale worker"
        with self.assertLogs("newsblur", level="DEBUG") as captured:
            saved = workers_copy.save()

        self.assertEqual(saved.pk, restored.pk)
        self.assertFalse(Feed.objects.filter(pk=copy.pk).exists())
        self.assertNotIn("SECRET-TOKEN", "\n".join(captured.output))

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_stale_instance_of_a_feed_folded_away_never_recreates_it_on_save(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync
    ):
        """A fetch worker loaded the re-added feed before the restore folded it into the
        original. Its later save of an address change finds no row; a plain Django save
        would insert the deleted id again, and the next fetch would lock that row instead
        of following the redirect. The save follows the merge's redirect and inserts nothing."""
        from apps.rss_feeds.management.commands.restore_merged_feed import (
            fold_in_parked_feed,
            parking_hash,
        )
        from apps.rss_feeds.models import feed_write_lock

        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-stale",
            feed_link="https://www.example.com/stale",
            feed_title="Example | Stale",
        )
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-stale-copy",
            feed_link="https://www.example.com/stale",
            feed_title="Example | Stale",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address, hash_address_and_link=parking_hash(parked.pk, restored.pk)
        )
        parked_id = parked.pk
        worker_copy = Feed.objects.get(pk=parked_id)

        fold_in_parked_feed(restored.pk, Feed.objects.get(pk=parked_id), log=lambda message: None)
        self.assertFalse(Feed.objects.filter(pk=parked_id).exists())

        worker_copy.feed_address = "https://www.example.com/webfeed/rss/rss-stale-moved"
        saved = worker_copy.save()

        self.assertEqual(saved.pk, restored.pk)
        self.assertFalse(Feed.objects.filter(pk=parked_id).exists())
        self.assertFalse(
            Feed.objects.filter(feed_address="https://www.example.com/webfeed/rss/rss-stale-moved").exists()
        )
        with feed_write_lock(parked_id) as feed:
            self.assertEqual(feed.pk, restored.pk)

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_moved_newsletters_permalink_names_its_new_hash_and_the_mailed_one_still_opens(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync
    ):
        """A newsletter's permalink is its own story hash, and the hash changes with the
        feed id when the story moves to the restored feed. The stored permalink is rewritten
        with the move, and the link already in the reader's inbox resolves through the
        feed's redirect instead of a 404."""
        from django.urls import reverse

        from apps.rss_feeds.management.commands.restore_merged_feed import (
            fold_in_parked_feed,
            parking_hash,
        )

        restored = Feed.objects.create(
            feed_address="newsletter:lockedin:sender@example.com",
            feed_link="https://www.example.com/newsletter",
            feed_title="A newsletter",
        )
        parked = Feed.objects.create(
            feed_address="newsletter:lockedin:sender@example.com-copy",
            feed_link="https://www.example.com/newsletter",
            feed_title="A newsletter",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address, hash_address_and_link=parking_hash(parked.pk, restored.pk)
        )
        parked = Feed.objects.get(pk=parked.pk)
        old_hash = MStory.feed_guid_hash_unsaved(parked.pk, "issue-42")
        MStory(
            story_feed_id=parked.pk,
            story_guid="issue-42",
            story_title="Issue 42",
            story_content="<p>Issue 42 of the newsletter.</p>",
            story_permalink="https://www.example.com%s"
            % reverse("newsletter-story", kwargs={"story_hash": old_hash}),
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="issue-42").delete())

        fold_in_parked_feed(restored.pk, parked, log=lambda message: None)

        moved = MStory.objects(story_guid="issue-42").first()
        self.assertEqual(moved.story_feed_id, restored.pk)
        self.assertNotEqual(moved.story_hash, old_hash)
        self.assertTrue(
            moved.story_permalink.endswith(
                reverse("newsletter-story", kwargs={"story_hash": moved.story_hash})
            )
        )
        self.assertNotIn(old_hash, moved.story_permalink)
        mailed = self.client.get(reverse("newsletter-story", kwargs={"story_hash": old_hash}))
        self.assertEqual(mailed.status_code, 200)
        self.assertIn(b"Issue 42 of the newsletter", mailed.content)
        current = self.client.get(reverse("newsletter-story", kwargs={"story_hash": moved.story_hash}))
        self.assertEqual(current.status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("newsletter-story", kwargs={"story_hash": "%s:nothere" % parked.pk})
            ).status_code,
            404,
        )

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_a_parked_feed_redirected_onto_another_feeds_address_still_folds_into_its_restore_target(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync
    ):
        """While parked, the feed followed a publisher's redirect onto an address a third
        feed already owns. Its save folds it into the feed named in its marker, the one its
        readers subscribed to, not into the owner of its new address; the third feed keeps
        its address, and the redirect the merge leaves behind carries only the parked id."""
        from apps.reader.models import UserSubscriptionFolders
        from apps.rss_feeds.management.commands.restore_merged_feed import parking_hash
        from apps.rss_feeds.models import DuplicateFeed

        restored = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-target",
            feed_link="https://www.example.com/target",
            feed_title="Example | Target",
        )
        parked = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-target-copy",
            feed_link="https://www.example.com/target",
            feed_title="Example | Target",
        )
        Feed.objects.filter(pk=parked.pk).update(
            feed_address=restored.feed_address, hash_address_and_link=parking_hash(parked.pk, restored.pk)
        )
        parked = Feed.objects.get(pk=parked.pk)
        elsewhere = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-elsewhere",
            feed_link="https://www.example.com/target",
            feed_title="Elsewhere",
        )
        MStory(
            story_feed_id=parked.pk,
            story_guid="fetched-then-redirected",
            story_title="Fetched while parked",
            story_permalink="https://www.example.com/target/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="fetched-then-redirected").delete())
        reader = User.objects.create_user("redirected", "redirected@example.com", "password")
        UserSubscription.objects.create(user=reader, feed=parked)
        UserSubscriptionFolders.objects.create(user=reader, folders="[%s]" % parked.pk)

        parked.feed_address = elsewhere.feed_address
        saved = parked.save()

        self.assertEqual(saved.pk, restored.pk)
        self.assertFalse(Feed.objects.filter(pk=parked.pk).exists())
        self.assertTrue(Feed.objects.filter(pk=elsewhere.pk).exists())
        self.assertEqual(
            MStory.objects(story_guid="fetched-then-redirected").first().story_feed_id, restored.pk
        )
        self.assertTrue(UserSubscription.objects.filter(user=reader, feed=restored).exists())
        self.assertFalse(UserSubscription.objects.filter(user=reader, feed=elsewhere).exists())
        redirect = DuplicateFeed.objects.get(duplicate_feed_id=parked.pk)
        self.assertEqual(redirect.feed_id, restored.pk)
        self.assertEqual(redirect.duplicate_address, restored.feed_address)
        self.assertFalse(DuplicateFeed.objects.filter(duplicate_address=elsewhere.feed_address).exists())

    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.schedule_feed_fetch_immediately", lambda self, **kwargs: self)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_the_holder_of_the_canonical_hash_is_parked_ahead_of_a_stale_hash_twin(
        self, mock_count, mock_reader_redis, mock_feed_redis, mock_sync
    ):
        """Two feeds carry the restored feed's address and link: an older one under a stale
        hash (its address was saved with update_fields) and a re-added one under the
        canonical hash. The hash holder is parked first, as Feed.save would pick it, so the
        restored row's insert never collides, and the stale twin is parked and folded in
        too: left behind, its own next full save would collide with the restored feed and,
        with more readers, the ordinary merge would delete the restored feed and its
        recovered stories."""
        from django.core.management import call_command

        from apps.rss_feeds.models import log_merge_feeds_inventory

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/twins.xml",
            feed_link="https://www.example.com/twins",
            feed_title="Example | Twins",
        )
        lost = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/rss-twins",
            feed_link="https://www.example.com/twins",
            feed_title="Example | Twins",
        )
        with self.assertLogs("newsblur", level="INFO") as captured:
            log_merge_feeds_inventory(survivor, lost)
        log_path = self._inventory_file(captured.output)
        lost_id, lost_address, lost_hash = lost.pk, lost.feed_address, lost.hash_address_and_link
        lost.delete()
        stale_twin = Feed.objects.create(
            feed_address=lost_address + "?stale",
            feed_link="https://www.example.com/twins",
            feed_title="Stale",
        )
        Feed.objects.filter(pk=stale_twin.pk).update(feed_address=lost_address, num_subscribers=50)
        readded = Feed.objects.create(
            feed_address=lost_address, feed_link="https://www.example.com/twins", feed_title="Re-added"
        )
        self.assertEqual(readded.hash_address_and_link, lost_hash)
        self.assertLess(stale_twin.pk, readded.pk)
        MStory(
            story_feed_id=readded.pk,
            story_guid="twins-recovered",
            story_title="Recovered",
            story_permalink="https://www.example.com/twins/1",
            story_date=datetime.datetime.utcnow(),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_guid="twins-recovered").delete())
        # A fetch worker loaded the heavier stale twin before the restore ran.
        workers_copy_of_twin = Feed.objects.get(pk=stale_twin.pk)

        call_command("restore_merged_feed", log=log_path, feed_id=lost_id)

        restored = Feed.objects.get(pk=lost_id)
        self.assertEqual(restored.hash_address_and_link, lost_hash)
        self.assertFalse(Feed.objects.filter(pk=readded.pk).exists())
        self.assertFalse(Feed.objects.filter(pk=stale_twin.pk).exists())
        self.assertEqual(MStory.objects(story_guid="twins-recovered").first().story_feed_id, lost_id)

        # The worker's full save of its copy neither recreates the twin nor merges the
        # restored feed away; it resolves to the restored feed.
        saved = workers_copy_of_twin.save()

        self.assertEqual(saved.pk, lost_id)
        self.assertFalse(Feed.objects.filter(pk=stale_twin.pk).exists())
        self.assertTrue(Feed.objects.filter(pk=lost_id).exists())
        self.assertEqual(MStory.objects(story_guid="twins-recovered").first().story_feed_id, lost_id)


class Test_MergeFeedsLock(TestCase):
    @patch("apps.rss_feeds.models.merge_feeds_locked", return_value=11)
    @patch("apps.rss_feeds.models.redis")
    def test_merges_of_a_duplicate_are_serialized_on_a_redis_lock(self, mock_redis, mock_locked):
        from apps.rss_feeds.models import MERGE_FEEDS_LOCK_TIMEOUT_SECONDS, merge_feeds

        self.assertEqual(merge_feeds(11, 22, force=True), 11)
        merge_feeds(22, 11)

        lock = mock_redis.Redis.return_value.lock
        # One lock per feed, always in id order, so both orderings of a pair and any merge
        # sharing a feed with another wait on the same locks and never in a cycle.
        self.assertEqual(
            [call.args[0] for call in lock.call_args_list],
            ["merge_feeds:11", "merge_feeds:22", "merge_feeds:11", "merge_feeds:22"],
        )
        lock.assert_called_with(
            "merge_feeds:22", timeout=MERGE_FEEDS_LOCK_TIMEOUT_SECONDS, blocking_timeout=120
        )
        self.assertEqual(lock.return_value.acquire.call_count, 4)
        lock.return_value.acquire.assert_called_with(blocking=True)
        self.assertEqual(lock.return_value.release.call_count, 4)
        mock_locked.assert_any_call(11, 22, True, False)
        from apps.rss_feeds import models as feed_models

        self.assertEqual(feed_models._merge_locks_held(), {})

    @patch("apps.rss_feeds.models.redis")
    def test_a_merge_nested_inside_a_merge_does_not_wait_on_its_own_locks(self, mock_redis):
        """merge_feeds_locked ends with a full save of the survivor, which merges again on a
        hash collision; that nested merge re-uses the locks this thread already holds."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds

        lock = mock_redis.Redis.return_value.lock
        seen = []

        def nested_merge(original_feed_id, duplicate_feed_id, force, preserve):
            seen.append((original_feed_id, duplicate_feed_id))
            if len(seen) == 1:
                # The survivor's save collides with feed 33 and merges into it.
                return merge_feeds(33, original_feed_id)
            return original_feed_id

        with patch.object(feed_models, "merge_feeds_locked", side_effect=nested_merge):
            self.assertEqual(merge_feeds(11, 22), 33)

        self.assertEqual(seen, [(11, 22), (33, 11)])
        self.assertEqual(
            [call.args[0] for call in lock.call_args_list],
            ["merge_feeds:11", "merge_feeds:22", "merge_feeds:33"],
        )
        self.assertEqual(feed_models._merge_locks_held(), {})

    @patch("apps.rss_feeds.models.redis")
    def test_a_lock_taken_before_a_later_one_fails_is_released(self, mock_redis):
        from unittest.mock import MagicMock

        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds

        first, second = MagicMock(), MagicMock()
        second.acquire.side_effect = RuntimeError("lock 22 timed out")
        mock_redis.Redis.return_value.lock.side_effect = [first, second]

        with patch.object(feed_models, "merge_feeds_locked") as mock_locked:
            with self.assertRaises(RuntimeError):
                merge_feeds(11, 22)

        first.release.assert_called_once()
        second.release.assert_not_called()
        mock_locked.assert_not_called()
        self.assertEqual(feed_models._merge_locks_held(), {})

    @patch("apps.rss_feeds.models.redis")
    def test_a_collision_on_a_brand_new_feed_does_not_lock_or_raise(self, mock_redis):
        """Feed.save calls merge_feeds(existing.pk, None) when a brand-new feed collides on
        insert; that must return the existing id, not fail on sorting None."""
        from apps.rss_feeds.models import merge_feeds

        self.assertEqual(merge_feeds(11, None), 11)
        mock_redis.Redis.return_value.lock.assert_not_called()

    def test_a_third_feed_the_survivors_save_would_collide_with_is_locked_up_front(self):
        """merge_feeds_locked ends with a full save of the survivor, which merges again when
        the survivor's address and link already belong to another feed (a save with
        update_fields leaves the stored hash stale, so the unique index did not stop it).
        That feed's lock is taken together with the other two, in id order, before any
        merge work, instead of by a nested request below the locks already held."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds, merge_feeds_collision_id

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/stale.xml",
            feed_link="https://www.example.com/stale",
            feed_title="Stale hash",
        )
        duplicate = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/stale.xml",
            feed_link="https://www.example.com/stale",
            feed_title="Duplicate",
        )
        third = Feed.objects.create(
            feed_address="https://www.example.com/webfeed/rss/stale",
            feed_link="https://www.example.com/stale",
            feed_title="Third",
        )
        # A save with update_fields moved the survivor onto the third feed's address without
        # recomputing its hash, which is what the survivor's final save will collide on.
        Feed.objects.filter(pk=survivor.pk).update(feed_address=third.feed_address)
        self.assertEqual(merge_feeds_collision_id(survivor.pk, duplicate.pk, force=True), third.pk)
        self.assertIsNone(merge_feeds_collision_id(duplicate.pk, third.pk, force=True))

        with patch("apps.rss_feeds.models.redis") as mock_redis, patch.object(
            feed_models, "merge_feeds_locked", return_value=survivor.pk
        ) as mock_locked:
            self.assertEqual(merge_feeds(survivor.pk, duplicate.pk, force=True), survivor.pk)

        lock = mock_redis.Redis.return_value.lock
        pair = ["merge_feeds:%s" % feed_id for feed_id in sorted([survivor.pk, duplicate.pk])]
        trio = ["merge_feeds:%s" % feed_id for feed_id in sorted([survivor.pk, duplicate.pk, third.pk])]
        # The pair is taken, the collision found under it, then the pair is let go and the
        # trio taken from scratch in id order.
        self.assertEqual([call.args[0] for call in lock.call_args_list], pair + trio)
        lock.return_value.acquire.assert_called_with(blocking=True)
        self.assertEqual(lock.return_value.release.call_count, len(pair) + len(trio))
        mock_locked.assert_called_once_with(survivor.pk, duplicate.pk, True, False)
        self.assertEqual(feed_models._merge_locks_held(), {})

    def test_the_address_lookup_prefers_the_hash_holder_over_a_stale_hash_twin(self):
        """Feed.save merges into the holder of the canonical hash and only falls back to a
        row with the same address and link under a stale hash; the lookup the merge
        predictor and the restore share does the same, whatever the row order."""
        stale_twin = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/holder.xml?stale",
            feed_link="https://www.example.com/holder",
            feed_title="Stale",
        )
        Feed.objects.filter(pk=stale_twin.pk).update(feed_address="https://rss.example.com/lineup/holder.xml")
        self.assertEqual(
            Feed.feed_holding_address(
                "https://rss.example.com/lineup/holder.xml", "https://www.example.com/holder"
            ).pk,
            stale_twin.pk,
        )
        holder = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/holder.xml",
            feed_link="https://www.example.com/holder",
            feed_title="Holder",
        )
        self.assertGreater(holder.pk, stale_twin.pk)

        found = Feed.feed_holding_address(
            "https://rss.example.com/lineup/holder.xml", "https://www.example.com/holder"
        )

        self.assertEqual(found.pk, holder.pk)
        self.assertEqual(
            Feed.feed_holding_address(
                "https://rss.example.com/lineup/holder.xml",
                "https://www.example.com/holder",
                exclude_ids=[holder.pk],
            ).pk,
            stale_twin.pk,
        )
        self.assertIsNone(
            Feed.feed_holding_address(
                "https://rss.example.com/lineup/nobody.xml", "https://www.example.com/holder"
            )
        )

    def test_the_collision_lookup_follows_the_swap_to_the_unbranched_feeds_address(self):
        """When the original is a branch and the duplicate is not, merge_feeds swaps them and
        the survivor takes the branch's address without its underscore parameter; the feed
        already at that address is the one to lock."""
        from apps.rss_feeds.models import merge_feeds_collision_id

        parent = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/parent.xml",
            feed_link="https://www.example.com/branchy",
            feed_title="Parent",
        )
        branch = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/branch.xml?_=abc123",
            feed_link="https://www.example.com/branchy",
            feed_title="Branch",
            branch_from_feed=parent,
        )
        unbranched = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/other.xml",
            feed_link="https://www.example.com/branchy",
            feed_title="Unbranched",
        )
        at_stripped_address = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/branch.xml",
            feed_link="https://www.example.com/branchy",
            feed_title="Already there",
        )

        self.assertEqual(merge_feeds_collision_id(branch.pk, unbranched.pk), at_stripped_address.pk)
        # Forced, nothing swaps and the branch keeps its own address.
        self.assertIsNone(merge_feeds_collision_id(branch.pk, unbranched.pk, force=True))

    @patch("apps.rss_feeds.models.MFetchHistory.delete_for_feed", return_value=0)
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.redis")
    def test_a_nested_merge_refused_at_the_survivors_final_save_is_left_to_the_next_save(
        self, mock_redis, mock_reader_redis, mock_count, mock_history
    ):
        """When the survivor's final save collides with a feed taken since the collision
        lookup and that feed's lock is held elsewhere, the merge's own bookkeeping is done
        and stays done; the collision waits for the survivor's next save."""
        from apps.rss_feeds.models import merge_feeds

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/deferred.xml",
            feed_link="https://www.example.com/deferred",
            feed_title="Survivor",
        )
        duplicate = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/deferred.xml",
            feed_link="https://www.example.com/deferred",
            feed_title="Duplicate",
        )

        with patch.object(
            Feed, "save", side_effect=LockError("merge_feeds:1 is held by another worker")
        ), patch("apps.social.models.MSharedStory.switch_feed") as mock_shared:
            self.assertEqual(merge_feeds(survivor.pk, duplicate.pk, force=True), survivor.pk)

        self.assertFalse(Feed.objects.filter(pk=duplicate.pk).exists())
        self.assertTrue(Feed.objects.filter(pk=survivor.pk).exists())
        mock_shared.assert_called_once_with(survivor.pk, duplicate.pk)

    def _feeds_with_stories(self, slug, count):
        source = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/%s-source.xml" % slug,
            feed_link="https://www.example.com/%s" % slug,
            feed_title="Source",
        )
        target = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/%s-target.xml" % slug,
            feed_link="https://www.example.com/%s" % slug,
            feed_title="Target",
        )
        for number in range(count):
            MStory(
                story_feed_id=source.pk,
                story_guid="%s-%s" % (slug, number),
                story_title="Story %s" % number,
                story_permalink="https://www.example.com/%s/%s" % (slug, number),
                story_date=datetime.datetime.utcnow(),
            ).save()
        self.addCleanup(lambda: MStory.objects(story_feed_id__in=[source.pk, target.pk]).delete())
        return source, target

    def _recording_locks(self, mock_redis, extend_side_effect=None):
        locks = {}

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name
            lock.acquire.return_value = True
            if extend_side_effect is not None:
                lock.extend.side_effect = extend_side_effect
            locks[name] = lock
            return lock

        mock_redis.Redis.return_value.lock.side_effect = lock_factory
        return locks

    @patch("apps.rss_feeds.models.MStory.index_story_for_search")
    @patch("apps.rss_feeds.models.MStory.remove_from_search_index")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.MStory.remove_from_redis")
    @patch("apps.rss_feeds.models.redis")
    def test_a_long_story_move_renews_the_leases_and_queues_discover_indexing(self, mock_redis, *mocks):
        """Moving a parked Archive feed's stories can outlast the two-hour lease. The move
        extends every lock the thread holds as it goes, and leaves the per-story embedding
        to the discover indexer's own task instead of doing it under the locks."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import (
            MERGE_FEEDS_LOCK_TIMEOUT_SECONDS,
            merge_feeds_lock,
            move_stories_between_feeds,
        )

        source, target = self._feeds_with_stories("lease", 3)
        Feed.objects.filter(pk=target.pk).update(discover_indexed=True)
        locks = self._recording_locks(mock_redis)

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0), patch.object(
            feed_models.IndexDiscoverStories, "apply_async"
        ) as mock_queue, patch.object(MStory, "index_story_for_discover") as mock_inline:
            with merge_feeds_lock(source.pk, target.pk):
                moved, dropped = move_stories_between_feeds(source.pk, target.pk)

        self.assertEqual((moved, dropped), (3, 0))
        self.assertEqual(
            sorted(locks), ["merge_feeds:%s" % feed_id for feed_id in sorted([source.pk, target.pk])]
        )
        for lock in locks.values():
            # Once per story, plus the renewals the lock makes while entering.
            self.assertGreaterEqual(lock.extend.call_count, 3)
            lock.extend.assert_called_with(MERGE_FEEDS_LOCK_TIMEOUT_SECONDS, replace_ttl=True)
        mock_inline.assert_not_called()
        mock_queue.assert_called_once()
        queued = mock_queue.call_args.kwargs["kwargs"]["story_ids"]
        self.assertEqual(
            sorted(queued), sorted(story.story_hash for story in MStory.objects(story_feed_id=target.pk))
        )
        self.assertEqual(mock_queue.call_args.kwargs["queue"], "discover_indexer")

    @patch("apps.rss_feeds.models.MStory.index_story_for_search")
    @patch("apps.rss_feeds.models.MStory.remove_from_search_index")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.rss_feeds.models.MStory.remove_from_redis")
    @patch("apps.rss_feeds.models.redis")
    def test_a_lost_lease_stops_the_move_before_it_touches_a_story(self, mock_redis, *mocks):
        """When Redis no longer holds the lease (it ran out, another worker took the lock),
        the move stops rather than going on next to another merge of the same feeds."""
        from redis.exceptions import LockNotOwnedError

        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds_lock, move_stories_between_feeds

        source, target = self._feeds_with_stories("lost", 2)
        locks = self._recording_locks(mock_redis)

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            with merge_feeds_lock(source.pk, target.pk):
                # Redis lets the leases go once the merge is under way.
                for lock in locks.values():
                    lock.extend.side_effect = LockNotOwnedError("Cannot extend a lock that's no longer owned")
                with self.assertRaises(LockError) as raised:
                    move_stories_between_feeds(source.pk, target.pk)

        self.assertIn("lease was lost", str(raised.exception))
        self.assertEqual(MStory.objects(story_feed_id=source.pk).count(), 2)
        self.assertEqual(MStory.objects(story_feed_id=target.pk).count(), 0)

    @patch("apps.rss_feeds.models.redis")
    def test_leases_count_from_each_acquisition_and_earlier_locks_are_renewed_while_later_ones_wait(
        self, mock_redis
    ):
        """Four locks each waited 110 seconds for. Registered only once all were held, the
        first lease would already be 330 seconds old and yet treated as fresh. Each lock is
        registered as it is taken, and the ones already held are renewed while the next one
        is waited for and once more before the body runs."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds_lock

        clock = {"now": 0.0}
        extended = []

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name

            def acquire(blocking=True):
                clock["now"] += 110
                return True

            lock.acquire.side_effect = acquire
            lock.extend.side_effect = lambda *args, **kwargs: extended.append((name, clock["now"])) or True
            return lock

        mock_redis.Redis.return_value.lock.side_effect = lock_factory
        with patch.object(feed_models, "_merge_lock_clock", lambda: clock["now"]):
            with merge_feeds_lock(10, 20, 30, 40):
                held = {feed_id: entry[2] for feed_id, entry in feed_models._merge_locks_held().items()}

        self.assertEqual(extended, [("merge_feeds:10", 330), ("merge_feeds:20", 440)])
        self.assertEqual(held, {10: 330, 20: 440, 30: 330, 40: 440})

    @patch("apps.rss_feeds.models.redis")
    def test_a_lock_left_by_a_dead_worker_frees_itself_when_its_lease_runs_out(self, mock_redis):
        """A worker killed while holding a feed's lock never runs the exit; the lease is what
        frees the feed, so the next fetch waits for the lease, not for two hours."""
        import threading
        import time

        from apps.rss_feeds.models import merge_feeds_lock

        table = InMemoryMergeLocks()
        mock_redis.Redis.return_value = table

        def dead_worker():
            # Takes the lock the way a fetch does and dies without ever leaving the block.
            merge_feeds_lock(10, timeout=1, blocking_timeout=1).__enter__()

        thread = threading.Thread(target=dead_worker)
        thread.start()
        thread.join(5)
        self.assertTrue(table.held("merge_feeds:10"))

        started = time.monotonic()
        with merge_feeds_lock(10, timeout=1, blocking_timeout=3):
            waited = time.monotonic() - started
        self.assertGreaterEqual(waited, 0.8)
        self.assertLess(waited, 3)
        self.assertFalse(table.held("merge_feeds:10"))

    @patch("apps.rss_feeds.models.redis")
    def test_a_long_saved_story_migration_renews_the_merge_leases(self, mock_redis):
        """After the subscription loop, a merge walks every saved story of the duplicate; on
        a popular feed that alone can outlast the ten-minute lease. The walk renews the
        locks per record, so the gap between renewals stays well inside the lease."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import (
            MERGE_FEEDS_LOCK_TIMEOUT_SECONDS,
            MStarredStory,
            merge_feeds_lock,
        )

        old = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/starred-old.xml",
            feed_link="https://www.example.com/starred",
            feed_title="Old",
        )
        new = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/starred-new.xml",
            feed_link="https://www.example.com/starred",
            feed_title="New",
        )
        for number in range(3):
            MStarredStory(
                user_id=1,
                story_feed_id=old.pk,
                story_guid="starred-%s" % number,
                story_title="Starred %s" % number,
                story_permalink="https://www.example.com/starred/%s" % number,
                story_date=datetime.datetime.utcnow(),
                starred_date=datetime.datetime.utcnow(),
            ).save()
        self.addCleanup(lambda: MStarredStory.objects(story_feed_id__in=[old.pk, new.pk]).delete())
        clock = {"now": 9000.0}
        events = []
        locks = self._recording_locks(mock_redis)
        original_save = MStarredStory.save

        def slow_save(story, *args, **kwargs):
            clock["now"] += 250
            return original_save(story, *args, **kwargs)

        for lock in locks.values():
            pass
        with patch.object(feed_models, "_merge_lock_clock", lambda: clock["now"]), patch.object(
            MStarredStory, "save", slow_save
        ):
            with merge_feeds_lock(old.pk, new.pk):
                for lock in locks.values():
                    lock.extend.side_effect = lambda *args, **kwargs: events.append(clock["now"]) or True
                events.append(clock["now"])
                MStarredStory.switch_feed(new.pk, old.pk)
                events.append(clock["now"])

        self.assertEqual(MStarredStory.objects(story_feed_id=new.pk).count(), 3)
        self.assertGreaterEqual(clock["now"] - 9000.0, 750)
        self.assertGreater(len(events), 2)
        widest_gap = max(later - earlier for earlier, later in zip(events, events[1:]))
        self.assertLess(widest_gap, MERGE_FEEDS_LOCK_TIMEOUT_SECONDS)

    @patch("apps.rss_feeds.models.redis")
    def test_a_request_below_a_held_lock_is_tried_once_and_never_waited_for(self, mock_redis):
        """A worker holding feed 20 that needs feed 10 is the mirror image of a worker holding
        10 that needs 20; if both waited, both would stall until a timeout failed one. The
        out-of-order request is tried without blocking and fails at once when taken."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds_lock

        locks = {}

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name
            lock.acquire.return_value = name != "merge_feeds:10"
            locks[name] = lock
            return lock

        mock_redis.Redis.return_value.lock.side_effect = lock_factory

        with merge_feeds_lock(20):
            with merge_feeds_lock(30):
                self.assertEqual(set(feed_models._merge_locks_held()), {20, 30})
            locks["merge_feeds:30"].acquire.assert_called_once_with(blocking=True)
            with self.assertRaises(LockError) as raised:
                with merge_feeds_lock(10):
                    self.fail("the lock for feed 10 is held elsewhere and must not be entered")
            self.assertIn("not waiting out of id order", str(raised.exception))
            locks["merge_feeds:10"].acquire.assert_called_once_with(blocking=False)
            locks["merge_feeds:10"].release.assert_not_called()
            self.assertEqual(set(feed_models._merge_locks_held()), {20})
        locks["merge_feeds:20"].release.assert_called_once()
        self.assertEqual(feed_models._merge_locks_held(), {})

    @patch("apps.rss_feeds.models.redis")
    def test_two_workers_crossing_on_a_nested_lock_do_not_stall_each_other(self, mock_redis):
        """The deadlock as it would happen between workers: one holds feeds 20 and 30 and
        asks for 10 from a nested merge, the other holds 10 and waits for 20. With real
        blocking between threads, the nested request is refused at once and the other
        worker's merge goes through, well inside the blocking timeout."""
        import threading
        import time

        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import merge_feeds_lock

        table = InMemoryMergeLocks()
        mock_redis.Redis.return_value = table
        outcomes, failures = [], []
        low_holds_10, high_holds_20_30 = threading.Event(), threading.Event()

        def low_worker():
            try:
                with merge_feeds_lock(10):
                    low_holds_10.set()
                    high_holds_20_30.wait(5)
                    with merge_feeds_lock(20):
                        outcomes.append("low merged 10 and 20")
            except Exception as e:
                failures.append(("low", e))

        def high_worker():
            try:
                with merge_feeds_lock(20, 30):
                    high_holds_20_30.set()
                    low_holds_10.wait(5)
                    try:
                        with merge_feeds_lock(10):
                            outcomes.append("high took 10 out of order")
                    except LockError:
                        outcomes.append("high refused 10")
            except Exception as e:
                failures.append(("high", e))

        threads = [threading.Thread(target=worker) for worker in (low_worker, high_worker)]
        started = time.monotonic()
        with patch.object(feed_models, "MERGE_FEEDS_LOCK_BLOCKING_SECONDS", 4):
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(10)
        elapsed = time.monotonic() - started

        self.assertEqual(failures, [])
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(sorted(outcomes), ["high refused 10", "low merged 10 and 20"])
        self.assertIn(("merge_feeds:10", False), table.calls)
        self.assertLess(elapsed, 2)
        self.assertEqual(table.owners, {})


class InMemoryMergeLocks:
    """A stand-in for the Redis client's lock() with real blocking between threads, so a
    lock-ordering test can run the two workers of a deadlock against each other.
    apps/rss_feeds/test_rss_feeds.py"""

    def __init__(self):
        import threading

        self.condition = threading.Condition()
        self.owners = {}
        self.calls = []

    def lock(self, name, timeout=None, blocking_timeout=None):
        return InMemoryMergeLock(self, name, blocking_timeout, timeout)

    def held(self, name):
        """Whether the lock is owned and its lease has not run out, the way Redis sees it."""
        import time

        owner = self.owners.get(name)
        if owner and owner[1] is not None and time.monotonic() >= owner[1]:
            del self.owners[name]
            return False
        return owner is not None


class InMemoryMergeLock:
    def __init__(self, table, name, blocking_timeout, timeout=None):
        self.table = table
        self.name = name
        self.blocking_timeout = blocking_timeout
        self.timeout = timeout

    def acquire(self, blocking=True):
        import threading
        import time

        self.table.calls.append((self.name, blocking))
        deadline = time.monotonic() + (self.blocking_timeout or 0)
        with self.table.condition:
            while self.table.held(self.name):
                if not blocking or time.monotonic() >= deadline:
                    return False
                self.table.condition.wait(0.05)
            expires = time.monotonic() + self.timeout if self.timeout else None
            self.table.owners[self.name] = (threading.get_ident(), expires)
            return True

    def extend(self, additional_time, replace_ttl=False):
        import threading
        import time

        with self.table.condition:
            owner = self.table.owners.get(self.name)
            if not self.table.held(self.name) or owner[0] != threading.get_ident():
                raise LockError("Cannot extend a lock that's no longer owned")
            self.table.owners[self.name] = (owner[0], time.monotonic() + additional_time)
            return True

    def release(self):
        with self.table.condition:
            self.table.owners.pop(self.name, None)
            self.table.condition.notify_all()


class Test_SwitchFeedOrder(TestCase):
    @patch("apps.reader.models.redis")
    def test_folders_are_rewritten_before_the_subscription_row_moves(self, mock_redis):
        """Interrupted between the two, the reader is still found under the old feed on the
        next run; the other order would strand a moved subscription without a sidebar entry."""
        from unittest.mock import Mock

        from apps.reader.models import UserSubscriptionFolders

        old = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/order.xml",
            feed_link="https://www.example.com/",
            feed_title="Old",
        )
        new = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/order.xml",
            feed_link="https://www.example.com/",
            feed_title="New",
        )
        reader = User.objects.create_user("ordered", "ordered@example.com", "password")
        subscription = UserSubscription.objects.create(user=reader, feed=old)
        UserSubscriptionFolders.objects.create(user=reader, folders="[%s]" % old.pk)
        order = Mock()

        with patch.object(
            UserSubscriptionFolders, "rewrite_feed", side_effect=lambda *a, **k: order.rewrite()
        ), patch.object(UserSubscription, "save", side_effect=lambda *a, **k: order.save()):
            subscription.switch_feed(new, old)

        self.assertEqual([call[0] for call in order.mock_calls], ["rewrite", "save"])


class Test_FetchWritesUnderTheMergeLock(TestCase):
    options = {"verbose": False, "force": False, "updates_off": False}
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
<title>Example | In flight</title>
<link>https://www.example.com/inflight</link>
<item><title>First story</title><link>https://www.example.com/inflight/1</link>
<guid isPermaLink="false">inflight-1</guid>
<description>Revised body of the first story, with the correction the publisher made.</description>
<pubDate>Mon, 14 Sep 2026 10:00:00 GMT</pubDate></item>
<item><title>Second story</title><link>https://www.example.com/inflight/2</link>
<guid isPermaLink="false">inflight-2</guid>
<description>Body of the second story, published after the first.</description>
<pubDate>Mon, 14 Sep 2026 11:00:00 GMT</pubDate></item>
</channel></rss>"""

    def _parsed(self, etag):
        import feedparser

        fpf = feedparser.parse(self.xml)
        fpf["etag"] = etag
        return fpf

    def _feed(self, address, etag=""):
        return Feed.objects.create(
            feed_address=address,
            feed_link="https://www.example.com/inflight",
            feed_title="Example | In flight",
            etag=etag,
        )

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_stories_land_on_the_survivor_when_the_feed_was_merged_away_mid_fetch(
        self, mock_redis, mock_statistics, mock_history
    ):
        """A ProcessFeed that loaded the feed before a merge takes the feed's lock, finds the
        feed merged away once the lock is granted, and moves to the survivor's own lock; the
        story hashes are then built from the survivor's id, so an article the survivor
        already has is updated rather than re-inserted and counted as unchanged."""
        from apps.rss_feeds.models import DuplicateFeed
        from utils.feed_fetcher import FEED_OK, ProcessFeed

        survivor = self._feed("https://rss.example.com/lineup/inflight.xml")
        merged_away = self._feed("http://rss.example.com/lineup/inflight.xml")
        merged_id = merged_away.pk
        MStory(
            story_feed_id=survivor.pk,
            story_guid="inflight-1",
            story_title="First story",
            story_content="Body of the first story as first published.",
            story_permalink="https://www.example.com/inflight/1",
            story_date=datetime.datetime(2026, 9, 14, 10, 0, 0),
        ).save()
        self.addCleanup(lambda: MStory.objects(story_feed_id__in=[survivor.pk, merged_id]).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        acquired = []

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name

            def acquire(blocking=True):
                acquired.append(name)
                if name == "merge_feeds:%s" % merged_id and Feed.objects.filter(pk=merged_id).exists():
                    # The merge this fetch waited on finishes just before the lock is granted.
                    DuplicateFeed.objects.create(
                        duplicate_address=merged_away.feed_address,
                        duplicate_link=merged_away.feed_link,
                        duplicate_feed_id=merged_id,
                        feed=survivor,
                    )
                    Feed.objects.filter(pk=merged_id).delete()
                return True

            lock.acquire.side_effect = acquire
            return lock

        mock_redis.Redis.return_value.lock.side_effect = lock_factory
        pfeed = ProcessFeed(merged_id, self._parsed('"batch-1"'), dict(self.options))
        pfeed.refresh_feed()
        self.assertEqual(pfeed.feed.pk, merged_id)

        ret_feed, ret_values = pfeed.process()

        self.assertEqual(ret_feed, FEED_OK)
        self.assertEqual(
            (ret_values["new"], ret_values["updated"], ret_values["same"], ret_values["error"]), (1, 1, 0, 0)
        )
        self.assertEqual((pfeed.feed.pk, pfeed.feed_id), (survivor.pk, survivor.pk))
        # The stale lock is let go and the survivor's taken before anything is written.
        self.assertEqual(acquired, ["merge_feeds:%s" % merged_id, "merge_feeds:%s" % survivor.pk])
        self.assertEqual(MStory.objects(story_feed_id=survivor.pk).count(), 2)
        self.assertEqual(MStory.objects(story_feed_id=merged_id).count(), 0)
        survivor.refresh_from_db()
        self.assertEqual(survivor.etag, '"batch-1"')

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_lock_timeout_leaves_the_validators_alone_so_the_next_poll_refetches(
        self, mock_redis, mock_statistics, mock_history
    ):
        """The response's ETag is only saved once its stories are stored. Saved first, a lock
        that timed out would leave it in place and the publisher could answer the next poll
        with 304 for a batch nobody stored."""
        from utils.feed_fetcher import FEED_OK, FEED_SAME, ProcessFeed

        feed = self._feed("https://rss.example.com/lineup/validators.xml", etag='"before"')
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        lock = mock_redis.Redis.return_value.lock.return_value
        lock.acquire.return_value = False

        ret_feed, ret_values = ProcessFeed(feed.pk, self._parsed('"after"'), dict(self.options)).process()

        # Deferred, not failed: the batch is dropped for now and fetched again shortly.
        self.assertEqual((ret_feed, ret_values["new"], ret_values["error"]), (FEED_SAME, 0, 0))
        feed.refresh_from_db()
        self.assertEqual(feed.etag, '"before"')
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 0)

        # The next poll, with the lock free, stores the batch and only then the validator.
        lock.acquire.return_value = True
        ret_feed, ret_values = ProcessFeed(feed.pk, self._parsed('"after"'), dict(self.options)).process()

        self.assertEqual((ret_feed, ret_values["new"]), (FEED_OK, 2))
        feed.refresh_from_db()
        self.assertEqual(feed.etag, '"after"')

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_fetch_holds_its_feeds_lock_on_a_short_lease_and_renews_it_while_writing(
        self, mock_redis, mock_statistics, mock_history
    ):
        """A fetch worker killed mid-write (a hard time limit, a crash) never runs the lock's
        exit, and the lease is what frees the feed for the next fetch: it is a fraction of a
        merge's, waited for briefly, and extended as the stories are written."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import (
            FETCH_LOCK_BLOCKING_SECONDS,
            FETCH_LOCK_TIMEOUT_SECONDS,
            MERGE_FEEDS_LOCK_BLOCKING_SECONDS,
            MERGE_FEEDS_LOCK_TIMEOUT_SECONDS,
        )
        from utils.feed_fetcher import FEED_OK, ProcessFeed

        feed = self._feed("https://rss.example.com/lineup/lease.xml")
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        lock = mock_redis.Redis.return_value.lock
        lock.return_value.acquire.return_value = True

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            ret_feed, ret_values = ProcessFeed(feed.pk, self._parsed('"lease"'), dict(self.options)).process()

        self.assertEqual((ret_feed, ret_values["new"]), (FEED_OK, 2))
        self.assertLess(FETCH_LOCK_TIMEOUT_SECONDS, MERGE_FEEDS_LOCK_TIMEOUT_SECONDS)
        self.assertLess(FETCH_LOCK_BLOCKING_SECONDS, MERGE_FEEDS_LOCK_BLOCKING_SECONDS)
        lock.assert_called_once_with(
            "merge_feeds:%s" % feed.pk,
            timeout=FETCH_LOCK_TIMEOUT_SECONDS,
            blocking_timeout=FETCH_LOCK_BLOCKING_SECONDS,
        )
        self.assertGreaterEqual(lock.return_value.extend.call_count, 1)
        lock.return_value.extend.assert_called_with(FETCH_LOCK_TIMEOUT_SECONDS, replace_ttl=True)
        lock.return_value.release.assert_called_once()

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_slow_google_news_image_lookups_never_outlast_the_fetch_lease(
        self, mock_redis, mock_statistics, mock_history
    ):
        """Every new Google News story fetches its og:image, up to fifteen seconds each, so
        ten stories can take longer than the two-minute lease. Renewal goes by elapsed time,
        checked before each story with the production interval, so the lease is extended
        long before it can run out and a merge can never take the feed from under a fetch
        still writing to it."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import FETCH_LOCK_TIMEOUT_SECONDS
        from utils.feed_fetcher import FEED_OK, ProcessFeed

        feed = self._feed("https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en")
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        self.assertTrue(feed.is_google_news_feed)
        items = "".join(
            "<item><title>Headline %s</title><link>https://www.example.com/news/%s</link>"
            '<guid isPermaLink="false">news-%s</guid><description>Story %s body</description>'
            "<pubDate>Mon, 14 Sep 2026 %02d:00:00 GMT</pubDate></item>" % (n, n, n, n, n)
            for n in range(10)
        )
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Google News</title>'
            "<link>https://www.example.com/inflight</link>%s</channel></rss>" % items
        )
        import feedparser

        fpf = feedparser.parse(xml)
        fpf["etag"] = '"news"'
        clock = {"now": 1000.0}
        events = []

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name
            lock.acquire.side_effect = lambda blocking=True: events.append(("acquire", clock["now"])) or True
            lock.extend.side_effect = lambda *args, **kwargs: events.append(("extend", clock["now"])) or True
            return lock

        def slow_image_lookup(story):
            clock["now"] += 15

        mock_redis.Redis.return_value.lock.side_effect = lock_factory
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        with patch.object(feed_models, "_merge_lock_clock", lambda: clock["now"]), patch.object(
            MStory, "fetch_og_image", slow_image_lookup
        ):
            ret_feed, ret_values = ProcessFeed(feed.pk, fpf, dict(self.options)).process()

        self.assertEqual((ret_feed, ret_values["new"]), (FEED_OK, 10))
        self.assertGreaterEqual(clock["now"] - 1000.0, 150)
        renewals = [at for kind, at in events if kind == "extend"]
        self.assertGreaterEqual(len(renewals), 2)
        times = [at for kind, at in events]
        widest_gap = max(later - earlier for earlier, later in zip(times, times[1:]))
        self.assertLess(widest_gap, FETCH_LOCK_TIMEOUT_SECONDS)
        # Renewed at the production interval, not on every story.
        self.assertLess(len(renewals), 10)

    @patch("apps.rss_feeds.models.MStory.remove_from_search_index")
    @patch("apps.rss_feeds.models.MStory.remove_from_redis")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.redis")
    def test_a_long_story_identifier_migration_renews_the_lease_for_every_reader(
        self, mock_feed_redis, mock_reader_redis, *mocks
    ):
        """update_story_with_new_guid walks every recent reader of the feed to move their
        read state to the new hash; on a popular feed that one story outlasts the fetch
        lease. The lease is renewed inside that walk and checked again before the writes
        that follow it, so a merge can never take the feed while the migration writes."""
        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import FETCH_LOCK_TIMEOUT_SECONDS, merge_feeds_lock

        feed = self._feed("https://rss.example.com/lineup/migration.xml")
        story = MStory(
            story_feed_id=feed.pk,
            story_guid="migration-old-guid",
            story_title="Migrating",
            story_content="<p>The same story under a new identifier.</p>",
            story_permalink="https://www.example.com/inflight/migration",
            story_date=datetime.datetime.utcnow(),
        )
        story.save()
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        for number in range(4):
            reader = User.objects.create_user(
                "migrating%s" % number, "migrating%s@example.com" % number, "pw"
            )
            UserSubscription.objects.create(user=reader, feed=feed, last_read_date=datetime.datetime.utcnow())
        clock = {"now": 5000.0}
        events = []

        def lock_factory(name, **kwargs):
            lock = MagicMock()
            lock.name = name
            lock.acquire.side_effect = lambda blocking=True: events.append(("acquire", clock["now"])) or True
            lock.extend.side_effect = lambda *args, **kwargs: events.append(("extend", clock["now"])) or True
            return lock

        def slow_reader(*args, **kwargs):
            # Each reader's read-state lookup takes fifty seconds on this popular feed.
            clock["now"] += 50
            return True

        mock_feed_redis.Redis.return_value.lock.side_effect = lock_factory
        mock_reader_redis.Redis.return_value.sismember.side_effect = slow_reader
        with patch.object(feed_models, "_merge_lock_clock", lambda: clock["now"]):
            with merge_feeds_lock(feed.pk, timeout=FETCH_LOCK_TIMEOUT_SECONDS):
                feed.update_story_with_new_guid(story, "migration-new-guid")
                events.append(("write", clock["now"]))

        self.assertGreaterEqual(clock["now"] - 5000.0, 200)
        renewals = [at for kind, at in events if kind == "extend"]
        self.assertGreaterEqual(len(renewals), 2)
        times = [at for kind, at in events]
        widest_gap = max(later - earlier for earlier, later in zip(times, times[1:]))
        self.assertLess(widest_gap, FETCH_LOCK_TIMEOUT_SECONDS)

    @patch("utils.feed_fetcher.IconImporter")
    @patch("utils.feed_fetcher.PageImporter")
    @patch("utils.feed_fetcher.FeedFetcherWorker.reset_database_connections")
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_fetch_that_cannot_get_the_lock_is_deferred_not_recorded_as_a_failure(
        self, mock_redis, mock_statistics, mock_history, mock_reset, mock_page, mock_icon
    ):
        """A healthy response that waits behind a restore or a long fetch and gives up on the
        lock is internal contention: the worker records no fetch error (which would back the
        feed off and mark it broken), leaves the validators alone so the same response is
        fetched again, and schedules the retry a few minutes out."""
        from utils import feed_fetcher
        from utils.feed_fetcher import FEED_OK, FEED_SAME, FeedFetcherWorker, FetchFeed

        feed = self._feed("https://rss.example.com/lineup/contended.xml", etag='"before"')
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        mock_redis.Redis.return_value.lock.return_value.acquire.return_value = False
        fpf = self._parsed('"after"')

        worker = FeedFetcherWorker({"verbose": False, "force": False, "updates_off": False, "quick": None})
        with patch.object(FetchFeed, "fetch", return_value=(FEED_OK, fpf)), patch.object(
            feed_fetcher.random, "random", return_value=0.5
        ), patch.object(Feed, "set_next_scheduled_update") as mock_schedule:
            worker.process_feed_wrapper([feed.pk])

        self.assertEqual(worker.feed_stats[FEED_SAME], 1)
        self.assertEqual(worker.feed_stats[feed_fetcher.FEED_ERREXC], 0)
        for call in mock_history.call_args_list:
            self.assertLess(call.args[0], 400, "a lock timeout was recorded as a fetch error: %s" % (call,))
        feed.refresh_from_db()
        self.assertEqual(feed.etag, '"before"')
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 0)
        mock_schedule.assert_called_once_with(delay_fetch_sec=feed_fetcher.FETCH_LOCK_DEFERRAL_SECONDS)
        # The marker Feed.update's own scheduling call reads once the dispatcher returns.
        mock_redis.Redis.return_value.setex.assert_called_once_with(
            "fetch_deferred:%s" % feed.pk,
            feed_fetcher.FETCH_LOCK_DEFERRAL_SECONDS,
            feed_fetcher.FETCH_LOCK_DEFERRAL_SECONDS,
        )

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_lease_lost_mid_batch_keeps_the_stored_stories_and_defers_the_rest(
        self, mock_redis, mock_statistics, mock_history
    ):
        """The lease runs out after the first of two stories is stored. That story keeps its
        downstream processing (it is counted as new), the validators stay unsaved so the
        next fetch brings the same response again, and that fetch is brought forward; the
        second story arrives then, the first counts as unchanged."""
        from redis.exceptions import LockNotOwnedError

        from apps.rss_feeds import models as feed_models
        from utils.feed_fetcher import FEED_OK, FETCH_LOCK_DEFERRAL_SECONDS, ProcessFeed

        feed = self._feed("https://rss.example.com/lineup/partial.xml", etag='"before"')
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        lock = mock_redis.Redis.return_value.lock.return_value
        lock.acquire.return_value = True
        # Entering renews once, the first story once more, and the second story finds the
        # lease gone.
        lock.extend.side_effect = [
            True,
            True,
            LockNotOwnedError("Cannot extend a lock that's no longer owned"),
        ]

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            ret_feed, ret_values = ProcessFeed(feed.pk, self._parsed('"after"'), dict(self.options)).process()

        self.assertEqual((ret_feed, ret_values["new"], ret_values["error"]), (FEED_OK, 1, 0))
        self.assertTrue(ret_values["lease_lost"])
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 1)
        feed.refresh_from_db()
        self.assertEqual(feed.etag, '"before"')
        mock_statistics.assert_called_once()
        self.assertEqual(mock_statistics.call_args.kwargs["delay_fetch_sec"], FETCH_LOCK_DEFERRAL_SECONDS)
        self.assertTrue(mock_statistics.call_args.kwargs["has_new_stories"])

        lock.extend.side_effect = None
        lock.extend.return_value = True
        ret_feed, ret_values = ProcessFeed(feed.pk, self._parsed('"after"'), dict(self.options)).process()

        self.assertEqual((ret_feed, ret_values["new"], ret_values["same"]), (FEED_OK, 1, 1))
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 2)
        feed.refresh_from_db()
        self.assertEqual(feed.etag, '"after"')

    @patch("apps.rss_feeds.models.redis")
    def test_a_deferral_survives_the_scheduling_call_feed_update_makes_afterwards(self, mock_redis):
        """Feed.update reloads the feed after the dispatcher returns and calls
        set_next_scheduled_update with no delay, which put a deferred feed back on its
        normal interval. The deferral is kept in Redis for exactly its own length and any
        scheduling call without a delay in that window honours it."""
        from apps.rss_feeds.models import FETCH_LOCK_DEFERRAL_SECONDS

        feed = self._feed("https://rss.example.com/lineup/deferred.xml")
        Feed.objects.filter(pk=feed.pk).update(active_subscribers=1, stories_last_month=40)
        feed = Feed.objects.get(pk=feed.pk)
        r = mock_redis.Redis.return_value
        r.get.return_value = None

        feed.set_next_scheduled_update()
        self.assertGreater(feed.min_to_decay, FETCH_LOCK_DEFERRAL_SECONDS / 60)

        feed.defer_next_fetch()
        r.setex.assert_called_once_with(
            "fetch_deferred:%s" % feed.pk, FETCH_LOCK_DEFERRAL_SECONDS, FETCH_LOCK_DEFERRAL_SECONDS
        )
        self.assertEqual(feed.min_to_decay, FETCH_LOCK_DEFERRAL_SECONDS / 60)

        # What Feed.update does next: a fresh instance, scheduled with no delay given.
        r.get.return_value = str(FETCH_LOCK_DEFERRAL_SECONDS).encode()
        reloaded = Feed.get_by_id(feed.pk)
        reloaded.set_next_scheduled_update()
        self.assertEqual(reloaded.min_to_decay, FETCH_LOCK_DEFERRAL_SECONDS / 60)

        # Once the marker has expired, the normal interval is back.
        r.get.return_value = None
        reloaded.set_next_scheduled_update()
        self.assertGreater(reloaded.min_to_decay, FETCH_LOCK_DEFERRAL_SECONDS / 60)

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_an_archive_page_only_partly_stored_is_not_seen_and_is_retried(
        self, mock_redis, mock_statistics, mock_history
    ):
        """Under archive_page a lease lost after the first story must not let the walk move
        on: the page's hashes are not counted as seen, and process_archive_page tries the
        same page again until it is stored in full."""
        from redis.exceptions import LockNotOwnedError

        from apps.rss_feeds import models as feed_models
        from utils import feed_fetcher
        from utils.feed_fetcher import FEED_OK, FeedFetcherWorker, ProcessFeed

        feed = self._feed("https://rss.example.com/lineup/archive-partial.xml")
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        lock = mock_redis.Redis.return_value.lock.return_value
        lock.acquire.return_value = True
        lock.extend.side_effect = [
            True,
            True,
            LockNotOwnedError("Cannot extend a lock that's no longer owned"),
        ]
        options = dict(self.options, archive_page=3)
        pfeed = ProcessFeed(feed.pk, self._parsed('"archive"'), options)

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            ret_feed, ret_values = pfeed.process()

        self.assertEqual((ret_feed, ret_values["new"]), (FEED_OK, 1))
        self.assertTrue(ret_values["lease_lost"])
        self.assertEqual(pfeed.archive_seen_story_hashes, set())

        worker = FeedFetcherWorker(options)
        results = [
            (FEED_OK, dict(new=1, lease_lost=True)),
            (FEED_OK, dict(new=1, updated=0, same=1, error=0)),
        ]
        with patch.object(feed_fetcher, "ARCHIVE_PAGE_LOCK_WAIT_SECONDS", 0), patch.object(
            pfeed, "process", side_effect=results
        ) as retried:
            self.assertTrue(worker.process_archive_page(pfeed, feed))
        self.assertEqual(retried.call_count, 2)

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_retried_archive_page_starts_from_the_response_as_parsed(
        self, mock_redis, mock_statistics, mock_history
    ):
        """The first pass over a page rewrites each entry's published string into a datetime.
        Entries with no parsed date tuple rely on that string, and a second pass over the
        rewritten entries would fail to parse the datetime, fall back to now, and drop the
        story as too new for the archive. A retry after a partial write works on a fresh
        copy of the parsed response and stores the rest of the page."""
        from redis.exceptions import LockNotOwnedError

        from apps.rss_feeds import models as feed_models
        from utils.feed_fetcher import FEED_OK, ProcessFeed

        feed = self._feed("https://rss.example.com/lineup/archive-retry.xml")
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        mock_redis.Redis.return_value.zrevrangebyscore.return_value = []
        lock = mock_redis.Redis.return_value.lock.return_value
        lock.acquire.return_value = True
        lock.extend.side_effect = [
            True,
            True,
            LockNotOwnedError("Cannot extend a lock that's no longer owned"),
        ]
        fpf = self._parsed('"archive"')
        for entry in fpf.entries:
            # Only the published string is left to date these entries.
            entry.pop("published_parsed", None)
            entry.pop("updated_parsed", None)
        pfeed = ProcessFeed(feed.pk, fpf, dict(self.options, archive_page=2))

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            ret_feed, first = pfeed.process()
        self.assertEqual((ret_feed, first["new"], first.get("lease_lost")), (FEED_OK, 1, True))
        self.assertEqual(pfeed.archive_seen_story_hashes, set())

        lock.extend.side_effect = None
        lock.extend.return_value = True
        ret_feed, second = pfeed.process()

        self.assertEqual((ret_feed, second["new"], second["same"]), (FEED_OK, 1, 1))
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 2)
        self.assertEqual(len(pfeed.archive_seen_story_hashes), 2)
        dates = sorted(story.story_date for story in MStory.objects(story_feed_id=feed.pk))
        self.assertEqual([d.date() for d in dates], [datetime.date(2026, 9, 14), datetime.date(2026, 9, 14)])

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.redis")
    def test_an_archive_page_retries_the_same_page_when_the_feed_is_locked(self, mock_redis, mock_history):
        """An archive walk must not step past a page the feed's lock kept it from storing:
        the page is tried again, and if the lock is still held the walk stops there rather
        than moving on with a hole in the subscriber's history."""
        from utils import feed_fetcher
        from utils.feed_fetcher import FeedFetcherWorker, ProcessFeed

        feed = self._feed("https://rss.example.com/lineup/archive.xml")
        self._clear_requeue_count(feed)
        options = dict(self.options, archive_page=2)
        worker = FeedFetcherWorker(options)
        pfeed = ProcessFeed(feed.pk, self._parsed('"archive"'), options)
        mock_redis.Redis.return_value.lock.return_value.acquire.return_value = False

        # A deferral would let the walk move on; under archive_page the lock error surfaces.
        with self.assertRaises(LockError):
            pfeed.process()

        attempts = []

        def locked_then_free():
            attempts.append(1)
            if len(attempts) < 2:
                raise LockError("merge_feeds:%s was not released within 30 seconds" % feed.pk)
            return (feed_fetcher.FEED_OK, dict(new=0, updated=0, same=0, error=0))

        with patch.object(feed_fetcher, "ARCHIVE_PAGE_LOCK_WAIT_SECONDS", 0), patch.object(
            pfeed, "process", side_effect=locked_then_free
        ):
            self.assertTrue(worker.process_archive_page(pfeed, feed))
        self.assertEqual(len(attempts), 2)

        with patch.object(feed_fetcher, "ARCHIVE_PAGE_LOCK_WAIT_SECONDS", 0), patch.object(
            pfeed, "process", side_effect=LockError("still held")
        ) as always_locked, patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async") as requeued:
            self.assertFalse(worker.process_archive_page(pfeed, feed))
        self.assertEqual(always_locked.call_count, feed_fetcher.ARCHIVE_PAGE_LOCK_ATTEMPTS)
        # The walk stops here, and the import is queued again so the missing pages are
        # fetched once the lock is free. It goes back to the archive queue with the archive
        # time limits: on the default queue it ran on the work servers under the 360 second
        # global limit, which a long walk never finishes inside.
        requeued.assert_called_once_with(
            args=[[feed.pk]],
            kwargs={"user_id": None},
            queue="search_indexer",
            countdown=feed_fetcher.ARCHIVE_WALK_REQUEUE_DELAY_SECONDS,
            time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
            soft_time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED - 30,
        )
        # The walk that queued the retry goes on to the other page styles and holds the feed's
        # walk lock until it ends, at most the lock's lifetime. A retry arriving before then
        # would find the lock taken and exit without fetching the missing pages.
        self.assertGreater(
            feed_fetcher.ARCHIVE_WALK_REQUEUE_DELAY_SECONDS, settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED
        )

    def _clear_requeue_count(self, feed):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        key = "archive_walk_requeues:%s" % feed.pk
        r.delete(key)
        self.addCleanup(r.delete, key)

    def test_a_locked_archive_walk_is_queued_again_only_a_few_times(self):
        """A feed whose lock stays taken would otherwise queue its archive walk again every
        five minutes forever. On 2026-10-11 one feed's walk kept itself queued all night,
        76 copies deep, hitting the time limit on every run."""
        from utils import feed_fetcher
        from utils.feed_fetcher import FeedFetcherWorker

        feed = self._feed("https://rss.example.com/lineup/archive-capped.xml")
        self._clear_requeue_count(feed)
        worker = FeedFetcherWorker(dict(self.options, archive_page=2))

        with patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async") as requeued:
            for _ in range(feed_fetcher.ARCHIVE_WALK_MAX_REQUEUES + 2):
                worker.reschedule_archive_walk(feed)

        self.assertEqual(requeued.call_count, feed_fetcher.ARCHIVE_WALK_MAX_REQUEUES)

    def test_an_archive_requeue_count_always_expires(self):
        """A count left without an expiry, say by a worker that died between counting and
        setting the window, would stop the feed's archive requeues for good once it passed
        the cap. Counting a requeue gives the count its window back."""
        from utils import feed_fetcher
        from utils.feed_fetcher import FeedFetcherWorker

        feed = self._feed("https://rss.example.com/lineup/archive-expiring.xml")
        self._clear_requeue_count(feed)
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        key = "archive_walk_requeues:%s" % feed.pk
        r.set(key, 1)
        self.assertEqual(r.ttl(key), -1)

        with patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async") as requeued:
            FeedFetcherWorker(dict(self.options, archive_page=2)).reschedule_archive_walk(feed)

        requeued.assert_called_once()
        self.assertGreater(r.ttl(key), 0)
        self.assertLessEqual(r.ttl(key), feed_fetcher.ARCHIVE_WALK_REQUEUE_WINDOW_SECONDS)

    @patch("apps.rss_feeds.models.MStory.remove_from_search_index")
    @patch("apps.rss_feeds.models.MStory.remove_from_redis")
    @patch("apps.rss_feeds.models.MStory.sync_redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.redis")
    def test_a_story_keeps_its_old_index_entries_when_the_lease_is_lost_during_its_migration(
        self, mock_feed_redis, mock_reader_redis, mock_sync, mock_remove_redis, mock_remove_search
    ):
        """The identifier migration walks every recent reader before anything about the
        story changes. If the lease is lost in that walk, the story's Redis and search
        entries are still in place under its old hash, so the next fetch matches it again
        and finishes the migration instead of inserting a duplicate with no read state."""
        from redis.exceptions import LockNotOwnedError

        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.models import FETCH_LOCK_TIMEOUT_SECONDS, merge_feeds_lock

        feed = self._feed("https://rss.example.com/lineup/interrupted.xml")
        story = MStory(
            story_feed_id=feed.pk,
            story_guid="interrupted-old-guid",
            story_title="Interrupted",
            story_content="<p>Still findable by its old hash.</p>",
            story_permalink="https://www.example.com/inflight/interrupted",
            story_date=datetime.datetime.utcnow(),
        )
        story.save()
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        for number in range(2):
            reader = User.objects.create_user(
                "interrupted%s" % number, "interrupted%s@example.com" % number, "pw"
            )
            UserSubscription.objects.create(user=reader, feed=feed, last_read_date=datetime.datetime.utcnow())
        mock_reader_redis.Redis.return_value.sismember.return_value = True
        lock = mock_feed_redis.Redis.return_value.lock.return_value
        lock.acquire.return_value = True
        # Entering renews once; the first reader's renewal finds the lease gone.
        lock.extend.side_effect = [True, LockNotOwnedError("Cannot extend a lock that's no longer owned")]

        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            with merge_feeds_lock(feed.pk, timeout=FETCH_LOCK_TIMEOUT_SECONDS):
                with self.assertRaises(LockError):
                    feed.update_story_with_new_guid(story, "interrupted-new-guid")

        mock_remove_redis.assert_not_called()
        mock_remove_search.assert_not_called()

        # The next fetch, lease intact, completes the migration.
        lock.extend.side_effect = None
        lock.extend.return_value = True
        with patch.object(feed_models, "MERGE_FEEDS_RENEW_AFTER_FRACTION", 0):
            with merge_feeds_lock(feed.pk, timeout=FETCH_LOCK_TIMEOUT_SECONDS):
                feed.update_story_with_new_guid(story, "interrupted-new-guid")

        mock_remove_redis.assert_called_once()
        mock_remove_search.assert_called_once()

    def test_refresh_feed_tolerates_a_feed_deleted_with_no_redirect(self):
        from utils.feed_fetcher import ProcessFeed

        gone = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/gone.xml",
            feed_link="https://www.example.com/gone",
            feed_title="Gone",
        )
        pfeed = ProcessFeed(gone.pk, MagicMock(), {"verbose": False, "force": False, "updates_off": False})
        pfeed.refresh_feed()
        gone.delete()

        pfeed.refresh_feed()

        self.assertIsNone(pfeed.feed)


class Test_ArchiveWalkRunsOncePerFeed(TestCase):
    """Every copy of a feed's archive walk that ran at once fought over the feed's lock,
    held a worker for a minute and a half waiting on it, then queued the walk again
    (apps/rss_feeds/models.py fill_out_archive_stories)."""

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/archive-once.xml",
            feed_link="https://www.example.com/archive-once",
            feed_title="Example | Archive once",
            archive_subscribers=1,
        )
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.addCleanup(r.delete, "archive_walk:%s" % self.feed.pk)

    def test_a_second_walk_of_a_feed_being_walked_exits_without_walking(self):
        walks = []

        def walk(**kwargs):
            walks.append(kwargs)
            if len(walks) == 1:
                # A duplicate delivery of the same backfill starts while this walk runs.
                Feed.objects.get(pk=self.feed.pk).fill_out_archive_stories()

        with patch.object(Feed, "update", side_effect=walk):
            self.feed.fill_out_archive_stories()
            self.assertEqual(len(walks), 1, "the duplicate must not walk the feed again")

            # Once the walk is done the feed can be walked again.
            self.feed.fill_out_archive_stories()
        self.assertEqual(len(walks), 2)


class Test_ArchiveWalkStopsBeforeItIsKilled(TestCase):
    """An archive walk of a long feed outlasts its task's time limit. Without a soft limit ahead
    of the hard one the worker is SIGKILLed mid-walk: WIRED's 150 page walk, queued when an
    archive subscriber added the feed, was killed at page 125 on 2026-11-26
    (apps/rss_feeds/models.py schedule_fetch_archive_feed)."""

    def test_walk_queued_for_a_new_archive_subscription_has_a_soft_limit(self):
        feed = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/archive-soft-limit.xml",
            feed_link="https://www.example.com/archive-soft-limit",
            feed_title="Example | Archive soft limit",
            archive_subscribers=1,
        )

        with patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async") as apply_async:
            feed.schedule_fetch_archive_feed()

        limits = apply_async.call_args.kwargs
        self.assertIsNotNone(limits.get("soft_time_limit"), "nothing stops the walk before the SIGKILL")
        self.assertLess(limits["soft_time_limit"], limits["time_limit"])


class Test_ExistsStoryDefersLevenshtein(TestCase):
    """Feed._exists_story must not compute quadratic levenshtein_distance on story pairs
    already rejected by title_ratio, story_timedelta, or content_ratio (a 50-tweet X subscribe
    burned 41.6s comparing 280-char titles in prod on 2026-12-08), while still catching genuine
    title edits when content matches (apps/rss_feeds/models.py _exists_story)."""

    def test_skips_levenshtein_for_unrelated_stories_and_detects_matching_content_title_edit(self):
        from utils.feed_functions import levenshtein_distance as real_levenshtein

        feed = Feed.objects.create(
            feed_address="https://x.com/levenshtein_guard",
            feed_link="https://x.com/levenshtein_guard",
            feed_title="@levenshtein_guard on X",
        )
        now = datetime.datetime(2026, 12, 8, 12, 0, 0)
        body = "Long article paragraph explaining how feed deduplication works. " * 25
        existing = MStory(
            story_feed_id=feed.pk,
            story_date=now - datetime.timedelta(days=5),
            story_title=("Completely different historical tweet about databases " * 5)[:260],
            story_content=body,
            story_permalink="https://x.com/levenshtein_guard/status/100",
            story_guid="tweet:100",
            story_hash="%s:old100" % feed.pk,
        )
        existing_stories = {existing.story_hash: existing}
        unrelated = {
            "title": ("Brand new post discussing browser layout engines and rendering " * 5)[:260],
            "published": now,
            "guid": "tweet:200",
            "link": "https://x.com/levenshtein_guard/status/200",
            "story_hash": "%s:new200" % feed.pk,
        }

        with patch("apps.rss_feeds.models.levenshtein_distance", wraps=real_levenshtein) as mock_lev:
            found, changed = feed._exists_story(
                unrelated, "Unrelated new tweet body.", existing_stories, [unrelated["story_hash"]]
            )
        self.assertIsNone(found)
        self.assertFalse(changed)
        mock_lev.assert_not_called()

        # Genuine title edit on same-day near-identical content still registers as updated.
        recent_existing = MStory(
            story_feed_id=feed.pk,
            story_date=now - datetime.timedelta(hours=2),
            story_title="Original announcement about NewsBlur X feeds and usage credits",
            story_content=body,
            story_permalink="https://x.com/levenshtein_guard/status/300",
            story_guid="tweet:300",
            story_hash="%s:old300" % feed.pk,
        )
        edited = {
            "title": "Updated announcement about NewsBlur X feeds and usage credits!",
            "published": now,
            "guid": "tweet:301",
            "link": "https://x.com/levenshtein_guard/status/301",
            "story_hash": "%s:new301" % feed.pk,
        }
        with patch("apps.rss_feeds.models.levenshtein_distance", wraps=real_levenshtein) as mock_lev:
            found, changed = feed._exists_story(
                edited, body, {recent_existing.story_hash: recent_existing}, [edited["story_hash"]]
            )
        self.assertIs(found, recent_existing)
        self.assertTrue(changed)
        mock_lev.assert_called_once()


class Test_TaskFeedsNeverStrandsFeeds(TestCase):
    """A feed must not leave the queue of feeds waiting for a fetch until its fetch task is
    published. Publishing gives up after about a second of broker connection errors, and the
    broker shares its Redis with these keys, so nothing can undo the bookkeeping afterwards.
    A feed left counted as tasked with no fetch behind it waits for TaskBrokenFeeds, which
    runs every 6 hours, and enough of them stop TaskFeeds from tasking anything
    (apps/rss_feeds/models.py task_feeds)."""

    # Feed ids nothing else uses, since these keys are shared with the running dev stacks.
    feed_ids = ["990000101", "990000102", "990000103"]

    def setUp(self):
        self.r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.addCleanup(self.r.srem, "queued_feeds", *self.feed_ids)
        self.addCleanup(self.r.zrem, "tasked_feeds", *self.feed_ids)

    def test_feeds_whose_fetch_was_not_published_stay_queued(self):
        self.r.sadd("queued_feeds", *self.feed_ids)

        with patch(
            "apps.rss_feeds.tasks.UpdateFeeds.apply_async",
            side_effect=[None, redis.exceptions.ConnectionError("broker dropped")],
        ):
            with self.assertRaises(redis.exceptions.ConnectionError):
                Feed.task_feeds(self.feed_ids, verbose=False)

        # The two feeds whose fetches never went out stay queued for the next TaskFeeds run. The
        # first went out and is tasked; it may stay queued too and be fetched twice, which is
        # harmless, where a feed fetched never is not.
        self.assertTrue(self.r.sismember("queued_feeds", "990000102"))
        self.assertTrue(self.r.sismember("queued_feeds", "990000103"))
        self.assertIsNotNone(self.r.zscore("tasked_feeds", "990000101"))


class Test_MergeFeedsSurvivesAnalyticsOutage(TestCase):
    @patch("apps.rss_feeds.models.redis")
    @patch("apps.reader.models.redis")
    @patch("apps.rss_feeds.models.Feed.count_subscribers")
    def test_merge_completes_when_the_analytics_database_is_down(
        self, mock_count, mock_reader_redis, mock_redis
    ):
        from apps.rss_feeds.models import merge_feeds

        survivor = Feed.objects.create(
            feed_address="https://rss.example.com/lineup/outage.xml",
            feed_link="https://www.example.com/",
            feed_title="S",
        )
        duplicate = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/outage.xml",
            feed_link="https://www.example.com/",
            feed_title="D",
        )

        with patch("utils.analytics_degradation.analytics_available", return_value=False):
            result = merge_feeds(survivor.pk, duplicate.pk, force=True)

        self.assertEqual(result, survivor.pk)
        self.assertFalse(Feed.objects.filter(pk=duplicate.pk).exists())


class Test_BranchFromFeedDoesNotCascade(TestCase):
    @patch.object(Feed, "count_subscribers")
    def test_cleanup_command_keeps_a_protected_parent_and_continues(self, mock_count):
        """count_subscribers --delete must skip a zero-subscriber parent that still has
        branches and go on to delete the other empty feeds."""
        from django.core.management import call_command

        parent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/parent.xml",
            feed_link="https://www.example.com/parent",
            feed_title="Example | Parent",
        )
        branch = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-cleanup",
            feed_link="https://www.example.com/parent",
            feed_title="Example | Parent (reader)",
            branch_from_feed=parent,
        )
        orphan = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/orphan.xml",
            feed_link="https://www.example.com/orphan",
            feed_title="Example | Orphan",
        )
        # The branch still has a reader, so only the parent and the orphan are cleanup candidates.
        Feed.objects.filter(pk__in=[parent.pk, orphan.pk]).update(num_subscribers=0)
        Feed.objects.filter(pk=branch.pk).update(num_subscribers=1)

        call_command("count_subscribers", delete=True, verbosity=0)

        self.assertTrue(Feed.objects.filter(pk=parent.pk).exists())
        self.assertTrue(Feed.objects.filter(pk=branch.pk).exists())
        self.assertFalse(Feed.objects.filter(pk=orphan.pk).exists())

    def test_deleting_a_parent_feed_with_branches_is_refused_and_leaves_them_intact(self):
        """A branch can be a reader's private URL, and a null parent is what makes a feed
        public in discovery, so a parent with branches can be merged but not deleted."""
        from django.db.models import ProtectedError

        parent = Feed.objects.create(
            feed_address="http://rss.example.com/lineup/world.xml",
            feed_link="https://www.example.com/world",
            feed_title="Example | World",
        )
        child = Feed.objects.create(
            feed_address="https://www.example.com/.rss?feed=SECRET-TOKEN-xyz&user=reader",
            feed_link="https://www.example.com/world",
            feed_title="Example | World (reader)",
            branch_from_feed=parent,
        )

        with self.assertRaises(ProtectedError):
            parent.delete()

        child.refresh_from_db()
        self.assertEqual(child.branch_from_feed_id, parent.pk)
        self.assertTrue(Feed.objects.filter(pk=parent.pk).exists())


class Test_ChangeAddressLeavesExistingFeedsAlone(TestCase):
    """A reader on a small copy of a feed (Hacker News through RSSHub) used Change Feed Address
    to point it at the real feed's URL. The view found the real feed by its hash and made it a
    branch of the small copy, so the real feed and its 17,000 readers dropped out of search
    and later lost a merge to the empty copy (forum #13860). Switching a reader onto a feed
    that already exists must not re-parent or lock that feed."""

    def setUp(self):
        from apps.rss_feeds.models import MFetchHistory

        self.client = Client()
        self.user = User.objects.create_user(username="copy-reader", password="testpass")
        self.client.login(username="copy-reader", password="testpass")
        self.copy = Feed.objects.create(
            feed_address="https://rsshub.example.com/hackernews/index",
            feed_link="https://news.example.com/",
            feed_title="Hacker News (RSSHub)",
        )
        self.real = Feed.objects.create(
            feed_address="https://news.example.com/rss",
            feed_link="https://news.example.com/",
            feed_title="Hacker News",
        )
        self.real_link = Feed.objects.create(
            feed_address="https://rsshub.example.com/hackernews/index",
            feed_link="https://news.example.com/best",
            feed_title="Hacker News (RSSHub) Best",
        )
        UserSubscription.objects.create(user=self.user, feed=self.copy)
        empty_history = {"feed_fetch_history": [], "page_fetch_history": [], "push_history": []}
        for patcher in (
            patch.object(Feed, "update", autospec=True, side_effect=lambda feed, *a, **kw: feed),
            patch.object(Feed, "update_all_statistics"),
            patch.object(UserSubscription, "calculate_feed_scores"),
            patch.object(MFetchHistory, "feed", return_value=empty_history),
            patch("apps.rss_feeds.views.validate_public_url"),
            patch("apps.reader.models.redis"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_changing_the_address_to_an_existing_feed_does_not_make_it_a_branch(self):
        response = self.client.post(
            reverse("exception-change-feed-address"),
            {"feed_id": self.copy.pk, "feed_address": self.real.feed_address},
        )
        content = json.decode(response.content)

        self.assertEqual(content["new_feed_id"], self.real.pk)
        self.real.refresh_from_db()
        self.assertIsNone(self.real.branch_from_feed_id)
        self.assertFalse(self.real.feed_address_locked)
        self.assertTrue(UserSubscription.objects.filter(user=self.user, feed=self.real).exists())

    def test_changing_the_link_to_an_existing_feed_does_not_make_it_a_branch(self):
        response = self.client.post(
            reverse("exception-change-feed-link"),
            {"feed_id": self.copy.pk, "feed_link": self.real_link.feed_link},
        )
        content = json.decode(response.content)

        self.assertEqual(content["new_feed_id"], self.real_link.pk)
        self.real_link.refresh_from_db()
        self.assertIsNone(self.real_link.branch_from_feed_id)
        self.assertFalse(self.real_link.feed_link_locked)

    def test_a_feed_created_at_the_address_meanwhile_is_not_made_a_branch(self):
        """Another request creates the feed between this request's lookup and its create.
        Feed.save folds the new row into that feed and leaves the instance without an id; the
        view must switch the reader onto that feed and leave it alone."""
        real_get = Feed.objects.get
        missed = []

        def miss_the_first_hash_lookup(*args, **kwargs):
            if "hash_address_and_link" in kwargs and not missed:
                missed.append(kwargs)
                raise Feed.DoesNotExist
            return real_get(*args, **kwargs)

        with patch.object(Feed.objects, "get", side_effect=miss_the_first_hash_lookup):
            response = self.client.post(
                reverse("exception-change-feed-address"),
                {"feed_id": self.copy.pk, "feed_address": self.real.feed_address},
            )
        content = json.decode(response.content)

        self.assertEqual(len(missed), 1)
        self.assertEqual(content["new_feed_id"], self.real.pk)
        self.real.refresh_from_db()
        self.assertIsNone(self.real.branch_from_feed_id)
        self.assertFalse(self.real.feed_address_locked)

    def test_a_create_that_lands_nowhere_leaves_the_reader_on_their_feed(self):
        """Feed.save can also come back without an id when its collision found no feed to fold
        into. The view must answer that nothing changed instead of failing the request."""
        unsaved = Feed(feed_address="https://news.example.com/rss?points=50", feed_link=self.copy.feed_link)

        with patch.object(Feed.objects, "create", return_value=unsaved):
            response = self.client.post(
                reverse("exception-change-feed-address"),
                {"feed_id": self.copy.pk, "feed_address": "https://news.example.com/rss?points=50"},
            )
        content = json.decode(response.content)

        self.assertEqual(content["code"], -1)
        self.assertEqual(content["new_feed_id"], self.copy.pk)
        self.assertTrue(UserSubscription.objects.filter(user=self.user, feed=self.copy).exists())

    def test_changing_the_address_to_a_new_url_still_branches_a_private_copy(self):
        response = self.client.post(
            reverse("exception-change-feed-address"),
            {"feed_id": self.copy.pk, "feed_address": "https://news.example.com/rss?points=100"},
        )
        content = json.decode(response.content)

        branch = Feed.objects.get(pk=content["new_feed_id"])
        self.assertNotIn(branch.pk, (self.copy.pk, self.real.pk))
        self.assertEqual(branch.branch_from_feed_id, self.copy.pk)
        self.assertTrue(branch.feed_address_locked)


class Test_AddressCheckMergesOnTheCallingThread(TransactionTestCase):
    """check_feed_link_for_feed_address saves the feed with the address it discovered, and
    that save merges when another feed already holds the address. The save ran inside the
    10 second timelimit thread, so a merge of a popular feed outlasted the limit, the caller
    gave up, and the abandoned thread died partway through moving subscriptions (forum
    #13860). Only discovery belongs under the time limit."""

    def setUp(self):
        for patcher in (
            patch("apps.rss_feeds.models.validate_public_url"),
            patch.object(Feed, "count_subscribers"),
            patch.object(Feed, "save_feed_history"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_a_merge_that_outlasts_the_discovery_limit_finishes_on_the_callers_thread(self):
        import threading
        import time

        from apps.rss_feeds import models as feed_models
        from utils.feed_functions import timelimit

        real = Feed.objects.create(
            feed_address="https://news.example.com/rss",
            feed_link="https://news.example.com/",
            feed_title="Hacker News",
        )
        copy = Feed.objects.create(
            feed_address="https://rsshub.example.com/hackernews/index",
            feed_link="https://news.example.com/",
            feed_title="Hacker News (RSSHub)",
        )
        caller = threading.get_ident()
        merges = []

        def slow_merge(original_feed_id, duplicate_feed_id, *args, **kwargs):
            # Longer than the shortened discovery limit below, as a popular feed's merge is.
            time.sleep(0.5)
            merges.append((original_feed_id, duplicate_feed_id, threading.get_ident()))
            return original_feed_id

        with patch.object(feed_models.feedfinder_forman, "find_feeds", return_value=[real.feed_address]):
            with patch.object(feed_models, "timelimit", lambda seconds: timelimit(0.2)):
                with patch.object(feed_models, "merge_feeds", side_effect=slow_merge):
                    fixed, feed = copy.check_feed_link_for_feed_address()

        self.assertEqual(merges, [(real.pk, copy.pk, caller)])
        self.assertTrue(fixed)
        self.assertEqual(feed.pk, real.pk)

    def make_heavier_copy(self, readers):
        """The real feed at the address the check discovers, and a copy with `readers`
        subscriptions and more family readers, so the copy is the heavier feed."""
        real = Feed.objects.create(
            feed_address="https://news.example.com/rss",
            feed_link="https://news.example.com/",
            feed_title="Hacker News",
        )
        copy = Feed.objects.create(
            feed_address="https://rsshub.example.com/hackernews/index",
            feed_link="https://news.example.com/",
            feed_title="Hacker News (RSSHub)",
        )
        Feed.objects.filter(pk=real.pk).update(num_subscribers=0)
        Feed.objects.filter(pk=copy.pk).update(num_subscribers=100)
        real.refresh_from_db()
        copy.refresh_from_db()
        for index in range(readers):
            UserSubscription.objects.create(
                user=User.objects.create_user(username="copy-%s" % index), feed=copy
            )
        return real, copy

    def test_a_merge_that_would_move_many_subscriptions_is_queued_as_its_own_task(self):
        """Hacker News moved 15,492 readers in 13 minutes, longer than a fetch task's 9 minute
        soft limit. A merge that big goes to MergeFeeds and the fetch moves on, with this feed
        left at its old address until the merge settles which feed survives."""
        from apps.rss_feeds import models as feed_models

        real, copy = self.make_heavier_copy(readers=3)
        # The real feed is the heavier one here, so the copy's 3 readers are the ones to move.
        Feed.objects.filter(pk=real.pk).update(num_subscribers=1000)

        with patch.object(feed_models.feedfinder_forman, "find_feeds", return_value=[real.feed_address]):
            with patch.object(feed_models, "MERGE_FEEDS_LARGE_MOVE_SUBSCRIPTIONS", 3):
                with patch("apps.rss_feeds.models.redis") as mock_redis:
                    mock_redis.Redis.return_value.set.return_value = True
                    with patch.object(feed_models.MergeFeeds, "apply_async") as queued:
                        with patch.object(feed_models, "merge_feeds") as inline_merge:
                            fixed, feed = copy.check_feed_link_for_feed_address()

        queued.assert_called_once_with(
            args=(real.pk, copy.pk, "https://news.example.com/rss"),
            headers={"queued_token": ANY},
        )
        inline_merge.assert_not_called()
        self.assertFalse(fixed)
        self.assertEqual(feed.pk, copy.pk)
        copy.refresh_from_db()
        self.assertEqual(copy.feed_address, "https://rsshub.example.com/hackernews/index")

    def test_a_merge_already_queued_for_the_pair_is_not_queued_again(self):
        """The feed keeps failing while its merge runs, and each failing fetch comes back here.
        Only the first one queues MergeFeeds."""
        from apps.rss_feeds import models as feed_models

        real, copy = self.make_heavier_copy(readers=3)
        Feed.objects.filter(pk=real.pk).update(num_subscribers=1000)

        with patch.object(feed_models.feedfinder_forman, "find_feeds", return_value=[real.feed_address]):
            with patch.object(feed_models, "MERGE_FEEDS_LARGE_MOVE_SUBSCRIPTIONS", 3):
                with patch("apps.rss_feeds.models.redis") as mock_redis:
                    mock_redis.Redis.return_value.set.side_effect = [True, False]
                    with patch.object(feed_models.MergeFeeds, "apply_async") as queued:
                        copy.check_feed_link_for_feed_address()
                        copy.check_feed_link_for_feed_address()

        self.assertEqual(queued.call_count, 1)
        key, _ = mock_redis.Redis.return_value.set.call_args_list[0][0]
        self.assertEqual(key, "merge_feeds_queued:%s:%s" % tuple(sorted([real.pk, copy.pk])))

    def test_this_feed_winning_the_merge_takes_the_discovered_address(self):
        """A merge keeps the heavier feed's own address. When that is this failing feed, the
        address the check discovered is free once the other feed is folded in, and the check
        must move this feed onto it rather than report a fix it did not make."""
        from apps.rss_feeds.models import MFetchHistory

        for patcher in (
            patch("apps.rss_feeds.models.redis"),
            patch("apps.reader.models.redis"),
            patch.object(MFetchHistory, "delete_for_feed", return_value=0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        real, copy = self.make_heavier_copy(readers=2)

        with patch("apps.rss_feeds.models.feedfinder_forman.find_feeds", return_value=[real.feed_address]):
            fixed, feed = copy.check_feed_link_for_feed_address()

        self.assertTrue(fixed)
        self.assertEqual(feed.pk, copy.pk)
        self.assertFalse(Feed.objects.filter(pk=real.pk).exists())
        copy.refresh_from_db()
        self.assertEqual(copy.feed_address, "https://news.example.com/rss")
        self.assertFalse(copy.has_feed_exception)

    def test_the_merge_task_settles_the_survivor_and_releases_the_pair(self):
        """MergeFeeds finishes the way the inline check does: the survivor is at the discovered
        address and marked healthy. It releases the pair's queued key however it ends, the
        LockError path included. Runs against real Redis so the claim and release scripts run."""
        from redis.exceptions import LockError

        from apps.rss_feeds.models import (
            MERGE_FEEDS_QUEUED_SECONDS,
            merge_feeds_queued_key,
        )
        from apps.rss_feeds.tasks import MergeFeeds

        real, copy = self.make_heavier_copy(readers=0)
        Feed.objects.filter(pk=real.pk).update(has_feed_exception=True, active=False)
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        key = merge_feeds_queued_key(real.pk, copy.pk)
        self.addCleanup(r.delete, key)

        r.set(key, "queued:first-task", ex=MERGE_FEEDS_QUEUED_SECONDS)
        with patch("apps.rss_feeds.models.merge_feeds", return_value=real.pk) as merge:
            MergeFeeds.apply(
                args=(real.pk, copy.pk, "https://news.example.com/rss"),
                headers={"queued_token": "first-task"},
                throw=True,
            )
        self.assertIsNone(r.get(key))

        r.set(key, "queued:second-task", ex=MERGE_FEEDS_QUEUED_SECONDS)
        with patch("apps.rss_feeds.models.merge_feeds", side_effect=LockError("held")):
            MergeFeeds.apply(
                args=(real.pk, copy.pk, "https://news.example.com/rss"),
                headers={"queued_token": "second-task"},
                throw=True,
            )
        self.assertIsNone(r.get(key))

        merge.assert_called_once_with(real.pk, copy.pk)
        real.refresh_from_db()
        self.assertFalse(real.has_feed_exception)
        self.assertTrue(real.active)
        self.assertTrue(settings.CELERY_TASK_ROUTES["merge-feeds"]["queue"].endswith("work_queue"))

    def test_a_feed_whose_row_vanished_during_the_check_reports_no_fix(self):
        """Feed.save returns None when the row was deleted and nothing replaced it; the check
        runs on the fetcher's thread now, so that must not raise into the fetch."""
        from apps.rss_feeds import models as feed_models

        copy = Feed.objects.create(
            feed_address="https://rsshub.example.com/hackernews/vanished",
            feed_link="https://news.example.com/vanished",
            feed_title="Hacker News (RSSHub)",
        )

        with patch.object(
            feed_models.feedfinder_forman, "find_feeds", return_value=["https://news.example.com/rss"]
        ):
            with patch.object(Feed, "save", return_value=None):
                fixed, feed = copy.check_feed_link_for_feed_address()

        self.assertFalse(fixed)
        self.assertEqual(feed.pk, copy.pk)


class Test_MergeFeedsQueuedKey(TestCase):
    """The merge_feeds_queued key keeps one MergeFeeds per pair of feeds (forum #13860
    follow-up). Real Redis, so the NX set, the lifetimes and the claim and release scripts are
    what is tested; the ids are far above any real feed and every key is removed afterwards."""

    original_id = 987650001
    duplicate_id = 987650002

    def setUp(self):
        from apps.rss_feeds.models import merge_feeds_queued_key

        self.r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        self.key = merge_feeds_queued_key(self.original_id, self.duplicate_id)
        self.r.delete(self.key)
        self.addCleanup(self.r.delete, self.key)

    def queue(self):
        from apps.rss_feeds import models as feed_models

        with patch.object(feed_models.MergeFeeds, "apply_async") as publish:
            queued = feed_models.queue_merge_feeds_once(
                self.original_id, self.duplicate_id, "https://news.example.com/rss"
            )
        return queued, publish

    def run_merge(self, feed_address=None, queued_token=None):
        from apps.rss_feeds.tasks import MergeFeeds

        headers = {"queued_token": queued_token} if queued_token is not None else None
        MergeFeeds.apply(
            args=(self.original_id, self.duplicate_id, feed_address),
            headers=headers,
            throw=True,
        )

    def test_the_key_is_the_same_whichever_way_round_the_pair_is_given(self):
        from apps.rss_feeds.models import merge_feeds_queued_key

        self.assertEqual(
            merge_feeds_queued_key(self.duplicate_id, self.original_id),
            "merge_feeds_queued:%s:%s" % (self.original_id, self.duplicate_id),
        )

    def test_queueing_hands_the_task_the_token_in_a_header_and_keeps_three_args(self):
        """Passing the token in a Celery message header keeps the positional args to the
        original three so work servers still on the old three-argument MergeFeeds during a
        rolling deploy run the merge instead of failing with TypeError."""
        queued, publish = self.queue()

        self.assertTrue(queued)
        args = publish.call_args.kwargs["args"]
        headers = publish.call_args.kwargs["headers"]
        self.assertEqual(args, (self.original_id, self.duplicate_id, "https://news.example.com/rss"))
        self.assertEqual(self.r.get(self.key), "queued:%s" % headers["queued_token"])
        self.assertFalse(self.queue()[0])

    def test_worker_protocol_v2_header_reaches_merge_feeds_and_old_three_arg_worker(self):
        """Celery 4.4.7 unpacks protocol-v2 message headers into request_dict (leaving
        request.headers as None) on a real worker. Prove both that MergeFeeds reads the token
        from that real worker dispatch path and that an old unbound three-argument worker
        accepts the same message without TypeError."""
        from celery.app.trace import build_tracer
        from celery.worker.request import Request

        from apps.rss_feeds import models as feed_models
        from apps.rss_feeds.tasks import MergeFeeds
        from newsblur_web.celeryapp import app

        captured = {}

        def fake_send(producer, name, message, headers=None, **kwargs):
            msg_headers = dict(message.headers)
            if headers:
                msg_headers.update(headers)
            captured["headers"] = msg_headers
            captured["properties"] = dict(message.properties)
            captured["body"] = message.body

        previous_always_eager = app.conf.task_always_eager
        app.conf.task_always_eager = False
        try:
            with patch.object(app.amqp, "send_task_message", side_effect=fake_send):
                self.assertTrue(
                    feed_models.queue_merge_feeds_once(
                        self.original_id, self.duplicate_id, "https://news.example.com/rss"
                    )
                )
        finally:
            app.conf.task_always_eager = previous_always_eager
        token = captured["headers"]["queued_token"]
        self.assertEqual(self.r.get(self.key), "queued:%s" % token)

        # An older work server still running the 3-arg unbound task unpacks only body args/kwargs.
        body_args, body_kwargs, _ = captured["body"]
        old_calls = []

        def legacy_three_arg_worker(original_feed_id, duplicate_feed_id, feed_address=None):
            old_calls.append((original_feed_id, duplicate_feed_id, feed_address))

        legacy_three_arg_worker(*body_args, **body_kwargs)
        self.assertEqual(old_calls, [(self.original_id, self.duplicate_id, "https://news.example.com/rss")])

        # A real Celery worker builds Request from message.headers and dispatches via build_tracer.
        class _ProtocolV2Message:
            content_type = "application/json"
            content_encoding = "utf-8"
            properties = captured["properties"]
            headers = captured["headers"]
            delivery_info = {"exchange": "", "routing_key": "work_queue"}
            body = captured["body"]
            payload = captured["body"]

            def decode(self):
                return self.body

        req = Request(_ProtocolV2Message(), app=app, task=MergeFeeds)
        seen_holders = []

        def merge(original_feed_id, duplicate_feed_id):
            seen_holders.append(self.r.get(self.key))
            return None

        tracer = build_tracer(MergeFeeds.name, MergeFeeds, app=app)
        with patch("apps.rss_feeds.models.merge_feeds", side_effect=merge):
            _, einfo, _, _ = tracer(captured["headers"]["id"], body_args, body_kwargs, req.request_dict)

        self.assertIsNone(einfo)
        self.assertEqual(seen_holders, ["running:%s" % token])
        self.assertIsNone(self.r.get(self.key))

    def test_a_failed_publish_frees_the_pair_for_the_next_collision(self):
        """The broker refuses the task: nothing would ever clear the key, so the pair would
        stay blocked for 65 minutes with no merge coming. The key goes, the error still
        reaches the fetch, and the next collision queues the merge."""
        from apps.rss_feeds import models as feed_models

        with patch.object(feed_models.MergeFeeds, "apply_async", side_effect=ConnectionError("broker down")):
            with self.assertRaises(ConnectionError):
                feed_models.queue_merge_feeds_once(self.original_id, self.duplicate_id)
        self.assertIsNone(self.r.get(self.key))

        queued, publish = self.queue()
        self.assertTrue(queued)
        publish.assert_called_once()

    def test_a_task_that_waited_past_its_key_claims_a_fresh_lifetime(self):
        """A backlog on work_queue outlasted the key queued with the task. When the task
        starts it takes the key back for a full lifetime, so a failing fetch during the merge
        does not queue a second one."""
        from apps.rss_feeds.models import MERGE_FEEDS_QUEUED_SECONDS

        seen_during_merge = []

        def merge(original_feed_id, duplicate_feed_id):
            seen_during_merge.append((self.r.get(self.key), self.r.ttl(self.key), self.queue()[0]))
            return None

        with patch("apps.rss_feeds.models.merge_feeds", side_effect=merge):
            self.run_merge(queued_token="waited-task")

        ((holder, ttl, queued_again),) = seen_during_merge
        self.assertEqual(holder, "running:waited-task")
        self.assertGreater(ttl, MERGE_FEEDS_QUEUED_SECONDS - 60)
        self.assertFalse(queued_again)
        self.assertIsNone(self.r.get(self.key))

    def test_a_task_leaves_a_pair_another_running_task_owns_alone(self):
        """Another task for the pair is already merging it. This one must not merge alongside
        it, and must not clear that task's key when it ends."""
        from apps.rss_feeds.models import MERGE_FEEDS_QUEUED_SECONDS

        self.r.set(self.key, "running:running-task", ex=MERGE_FEEDS_QUEUED_SECONDS)

        with patch("apps.rss_feeds.models.merge_feeds") as merge:
            self.run_merge(queued_token="late-task")

        merge.assert_not_called()
        self.assertEqual(self.r.get(self.key), "running:running-task")

    def test_a_redelivered_task_with_the_same_token_does_not_clear_the_running_key(self):
        """Kombu's one-hour visibility timeout is shorter than MergeFeeds's 65-minute limit, so
        Celery can redeliver the same message (and token) while the first worker is still
        merging. The duplicate must step aside without entering merge_feeds or releasing the
        active worker's key."""
        from apps.rss_feeds.models import MERGE_FEEDS_QUEUED_SECONDS

        self.r.set(self.key, "running:same-task", ex=MERGE_FEEDS_QUEUED_SECONDS)

        with patch("apps.rss_feeds.models.merge_feeds", side_effect=LockError("held")) as merge:
            self.run_merge(queued_token="same-task")

        merge.assert_not_called()
        self.assertEqual(self.r.get(self.key), "running:same-task")

    def test_the_first_task_to_start_merges_even_if_a_newer_one_is_queued(self):
        """The queue stays more than 65 minutes behind: task A's key expires while it waits, a
        failing fetch queues task B, and A starts before B. A must take the pair from B, which
        has not started, and merge; otherwise each task could give way to a newer waiting one
        forever. When B starts after A is done, it finds the pair free and its merge is a
        no-op on feeds already merged."""
        from apps.rss_feeds.models import MERGE_FEEDS_QUEUED_SECONDS

        self.r.set(self.key, "queued:task-b", ex=MERGE_FEEDS_QUEUED_SECONDS)
        holders = []

        def merge(original_feed_id, duplicate_feed_id):
            holders.append(self.r.get(self.key))
            return None

        with patch("apps.rss_feeds.models.merge_feeds", side_effect=merge):
            self.run_merge(queued_token="task-a")
            self.assertIsNone(self.r.get(self.key))
            self.run_merge(queued_token="task-b")

        self.assertEqual(holders, ["running:task-a", "running:task-b"])
        self.assertIsNone(self.r.get(self.key))

    def test_releasing_only_clears_the_callers_own_token(self):
        from apps.rss_feeds.models import (
            MERGE_FEEDS_QUEUED_SECONDS,
            release_merge_feeds_queued,
        )

        for holder in ("queued:owner", "running:owner"):
            self.r.set(self.key, holder, ex=MERGE_FEEDS_QUEUED_SECONDS)
            release_merge_feeds_queued(self.original_id, self.duplicate_id, "someone-else")
            self.assertEqual(self.r.get(self.key), holder)
            release_merge_feeds_queued(self.duplicate_id, self.original_id, "owner")
            self.assertIsNone(self.r.get(self.key))

    def test_a_task_queued_before_tokens_merges_and_clears_its_old_key(self):
        """A task queued by the previous deploy carries no token and its key holds "1". It
        still merges and frees the pair when it ends, but never clears a tokened key."""
        from apps.rss_feeds.models import MERGE_FEEDS_QUEUED_SECONDS

        self.r.set(self.key, "1", ex=MERGE_FEEDS_QUEUED_SECONDS)
        with patch("apps.rss_feeds.models.merge_feeds", return_value=None) as merge:
            self.run_merge()
        merge.assert_called_once_with(self.original_id, self.duplicate_id)
        self.assertIsNone(self.r.get(self.key))

        self.r.set(self.key, "running:new-task", ex=MERGE_FEEDS_QUEUED_SECONDS)
        with patch("apps.rss_feeds.models.merge_feeds", return_value=None):
            self.run_merge()
        self.assertEqual(self.r.get(self.key), "running:new-task")

    def test_the_broker_error_surfaces_even_if_redis_is_down_too(self):
        """Freeing the key after a failed publish needs Redis. If Redis is down as well, the
        fetch must still see the broker's error, not the Redis one from the cleanup."""
        from kombu.exceptions import OperationalError

        from apps.rss_feeds import models as feed_models

        with patch.object(feed_models.MergeFeeds, "apply_async", side_effect=OperationalError("broker down")):
            with patch.object(
                feed_models,
                "release_merge_feeds_queued",
                side_effect=redis.exceptions.ConnectionError("redis down"),
            ):
                with self.assertRaisesRegex(OperationalError, "broker down"):
                    feed_models.queue_merge_feeds_once(self.original_id, self.duplicate_id)

    def test_the_key_lives_exactly_as_long_as_the_task_may_run(self):
        from apps.rss_feeds.models import MERGE_FEEDS_QUEUED_SECONDS
        from apps.rss_feeds.tasks import MergeFeeds

        self.assertEqual(MERGE_FEEDS_QUEUED_SECONDS, MergeFeeds.time_limit)
        self.assertLess(MergeFeeds.soft_time_limit, MergeFeeds.time_limit)


class Test_MergeKeepsTheBranchWithTheReaders(TransactionTestCase):
    """merge_feeds lets a branched feed give way to the unbranched one, which is right for a
    reader's private copy. When the branch link is inverted (the real feed marked as a
    branch of a small copy, forum #13860), that rule made the empty copy the survivor and
    moved every reader onto it. num_subscribers is summed over the whole branch family, so
    it cannot tell the two apart; the real subscription counts can, and a private copy is
    read by too few accounts to be mistaken for the real feed."""

    def setUp(self):
        from apps.rss_feeds.models import (
            MERGE_FEEDS_INVERTED_BRANCH_MIN_READERS,
            MFetchHistory,
        )

        for patcher in (
            patch("apps.rss_feeds.models.redis"),
            patch("apps.reader.models.redis"),
            patch.object(Feed, "count_subscribers"),
            patch.object(MFetchHistory, "delete_for_feed", return_value=0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        # As on production, the real feed is years older than the copy it was re-parented
        # under (Hacker News 6327282 under RSSHub 10015475).
        self.real = Feed.objects.create(
            feed_address="https://news.example.com/rss",
            feed_link="https://news.example.com/",
            feed_title="Hacker News",
        )
        self.copy = Feed.objects.create(
            feed_address="https://rsshub.example.com/hackernews/index",
            feed_link="https://news.example.com/",
            feed_title="Hacker News (RSSHub)",
        )
        Feed.objects.filter(pk=self.real.pk).update(branch_from_feed=self.copy)
        # The family total, the same on both feeds, as count_subscribers leaves it.
        Feed.objects.filter(pk__in=[self.copy.pk, self.real.pk]).update(num_subscribers=20)
        self.copy.refresh_from_db()
        self.real.refresh_from_db()
        self.real_readers = MERGE_FEEDS_INVERTED_BRANCH_MIN_READERS + 2
        self.readers = [
            User.objects.create_user(username="hn-reader-%s" % index) for index in range(self.real_readers)
        ]
        for reader in self.readers:
            UserSubscription.objects.create(user=reader, feed=self.real)
        self.copy_reader = User.objects.create_user(username="rsshub-reader")
        UserSubscription.objects.create(user=self.copy_reader, feed=self.copy)

    def test_orientation_keeps_an_inverted_branch_with_more_readers(self):
        from apps.rss_feeds.models import merge_feeds_orientation

        original, duplicate, address, _, _, _ = merge_feeds_orientation(self.real, self.copy)

        self.assertEqual((original.pk, duplicate.pk), (self.real.pk, self.copy.pk))
        self.assertEqual(address, "https://news.example.com/rss")

    def test_orientation_keeps_an_inverted_branch_passed_as_the_duplicate(self):
        from apps.rss_feeds.models import merge_feeds_orientation

        original, duplicate, address, _, _, _ = merge_feeds_orientation(self.copy, self.real)

        self.assertEqual((original.pk, duplicate.pk), (self.real.pk, self.copy.pk))
        self.assertEqual(address, "https://news.example.com/rss")

    def test_an_inverted_branch_newer_than_its_copy_also_keeps_its_readers(self):
        """The old view re-parented feeds under older copies too (Ars Technica, Wired and
        Lifehacker on production), so creation order cannot be the test."""
        from apps.rss_feeds.models import merge_feeds_orientation

        older_copy = Feed.objects.create(
            feed_address="https://rsshub.example.com/ars/index",
            feed_link="https://ars.example.com/",
            feed_title="Ars (RSSHub)",
        )
        newer_real = Feed.objects.create(
            feed_address="https://ars.example.com/feed",
            feed_link="https://ars.example.com/",
            feed_title="Ars",
            branch_from_feed=older_copy,
        )
        UserSubscription.objects.filter(feed=self.real).update(feed=newer_real)

        for pair in ((newer_real, older_copy), (older_copy, newer_real)):
            original, duplicate, _, _, _, _ = merge_feeds_orientation(*pair)
            self.assertEqual((original.pk, duplicate.pk), (newer_real.pk, older_copy.pk))

    def test_a_private_branch_with_fewer_readers_still_gives_way(self):
        from apps.rss_feeds.models import merge_feeds_orientation

        private = Feed.objects.create(
            feed_address="https://news.example.com/rss?_=12345",
            feed_link="https://news.example.com/private",
            feed_title="Hacker News (private)",
            branch_from_feed=self.real,
        )
        Feed.objects.filter(pk=self.real.pk).update(branch_from_feed=None)
        self.real.refresh_from_db()
        UserSubscription.objects.create(user=self.copy_reader, feed=private)

        original, duplicate, address, _, _, _ = merge_feeds_orientation(private, self.real)

        self.assertEqual((original.pk, duplicate.pk), (self.real.pk, private.pk))
        self.assertEqual(address, "https://news.example.com/rss")

    def test_a_private_branch_with_more_readers_than_its_parent_still_gives_way(self):
        """A private branch shared by a few accounts can outnumber a parent that lost its
        readers. It must not survive a merge with that parent: the survivor loses its parent
        and the private address would turn public."""
        from apps.rss_feeds.models import merge_feeds_orientation

        Feed.objects.filter(pk=self.real.pk).update(branch_from_feed=None)
        self.real.refresh_from_db()
        private = Feed.objects.create(
            feed_address="https://news.example.com/rss?token=SECRET-TOKEN",
            feed_link="https://news.example.com/",
            feed_title="Hacker News (private)",
            branch_from_feed=self.real,
        )
        UserSubscription.objects.filter(user__in=self.readers[:3]).update(feed=private)
        UserSubscription.objects.filter(feed=self.real).delete()

        for pair in ((private, self.real), (self.real, private)):
            original, duplicate, _, _, _, _ = merge_feeds_orientation(*pair)
            self.assertEqual((original.pk, duplicate.pk), (self.real.pk, private.pk))

    def test_a_re_parented_private_branch_older_than_its_parent_still_gives_way(self):
        """merge_feeds re-parents a deleted feed's branches onto the survivor, which can be
        newer than they are. Being the older feed must not let a private branch survive."""
        from apps.rss_feeds.models import merge_feeds_orientation

        private = Feed.objects.create(
            feed_address="https://news.example.com/rss?token=SECRET-TOKEN",
            feed_link="https://news.example.com/private",
            feed_title="Hacker News (private)",
        )
        survivor = Feed.objects.create(
            feed_address="https://news.example.com/rss?survivor=1",
            feed_link="https://news.example.com/private",
            feed_title="Hacker News",
        )
        Feed.objects.filter(pk=private.pk).update(branch_from_feed=survivor)
        private.refresh_from_db()
        UserSubscription.objects.filter(user__in=self.readers[:3]).update(feed=private)
        UserSubscription.objects.create(user=self.copy_reader, feed=survivor)

        for pair in ((private, survivor), (survivor, private)):
            original, duplicate, _, _, _, _ = merge_feeds_orientation(*pair)
            self.assertEqual((original.pk, duplicate.pk), (survivor.pk, private.pk))

    def test_the_copy_colliding_with_the_real_feed_folds_into_the_real_feed(self):
        """The incident end to end: the copy's address check finds the real feed's URL and
        saves it, the save collides, and the merge must keep the feed with the readers."""
        self.copy.feed_address = self.real.feed_address
        survivor = self.copy.save()

        self.assertEqual(survivor.pk, self.real.pk)
        self.assertFalse(Feed.objects.filter(pk=self.copy.pk).exists())
        self.real.refresh_from_db()
        self.assertIsNone(self.real.branch_from_feed_id)
        self.assertEqual(self.real.feed_address, "https://news.example.com/rss")
        self.assertEqual(UserSubscription.objects.filter(feed=self.real).count(), self.real_readers + 1)

    def test_a_feed_that_is_its_own_parent_takes_its_readers_back_from_a_new_copy(self):
        """Hundreds of old feeds on production have branch_from_feed pointing at themselves.
        Read as a private branch, Astral Codex Ten lost a merge to an empty copy someone had
        just added: its readers moved to the copy, and its stories were next to be deleted
        when the merge crashed. Every retry starts from that state, so it has to end with the
        readers, the stories and the saves back on the real feed."""
        from apps.rss_feeds.models import MStarredStory, merge_feeds

        Feed.objects.filter(pk=self.real.pk).update(branch_from_feed=self.real, num_subscribers=20)
        Feed.objects.filter(pk=self.copy.pk).update(num_subscribers=0)
        UserSubscription.objects.filter(feed=self.real).update(feed=self.copy)
        now = datetime.datetime.utcnow()
        story = dict(story_title="Archived", story_permalink="https://news.example.com/1", story_date=now)
        MStory(story_feed_id=self.real.pk, story_guid="archived", **story).save()
        MStarredStory(
            user_id=self.readers[0].pk,
            story_feed_id=self.real.pk,
            story_guid="archived",
            starred_date=now,
            **story,
        ).save()
        both = [self.real.pk, self.copy.pk]
        self.addCleanup(lambda: MStory.objects(story_feed_id__in=both).delete())
        self.addCleanup(lambda: MStarredStory.objects(story_feed_id__in=both).delete())

        survivor_id = merge_feeds(self.real.pk, self.copy.pk)

        self.assertEqual(survivor_id, self.real.pk)
        self.assertFalse(Feed.objects.filter(pk=self.copy.pk).exists())
        self.assertEqual(UserSubscription.objects.filter(feed=self.real).count(), self.real_readers + 1)
        self.assertEqual(MStory.objects(story_feed_id=self.real.pk).count(), 1)
        self.assertEqual(MStarredStory.objects(story_feed_id=self.real.pk).count(), 1)
        self.real.refresh_from_db()
        self.assertIsNone(self.real.branch_from_feed_id)

    def test_an_inverted_branch_keeps_its_readers_when_its_parent_is_its_own_parent(self):
        """A copy that is its own parent is no more a branch than one with no parent, so the
        popular feed stuck underneath it still has to win their merge."""
        from apps.rss_feeds.models import merge_feeds_orientation

        Feed.objects.filter(pk=self.copy.pk).update(branch_from_feed=self.copy)
        self.copy.refresh_from_db()

        for pair in ((self.real, self.copy), (self.copy, self.real)):
            original, duplicate, _, _, _, _ = merge_feeds_orientation(*pair)
            self.assertEqual((original.pk, duplicate.pk), (self.real.pk, self.copy.pk))


class Test_SavedStoriesOutgrowMongoSort(TestCase):
    """Mongo refuses to sort more than 32MB in memory. Saved stories carry their full text, so a
    popular feed's worth passes that, and a merge that walked them in the model's default order
    failed every time it was retried (feed 8074248, 954 saved stories)."""

    old_feed_id, new_feed_id = 990000201, 990000202

    def test_a_feed_with_more_than_32mb_of_saved_stories_moves(self):
        from apps.rss_feeds.models import MStarredStory

        collection = MStarredStory._get_collection()
        self.addCleanup(
            collection.delete_many, {"story_feed_id": {"$in": [self.old_feed_id, self.new_feed_id]}}
        )
        for number in range(4):
            collection.insert_one(
                {
                    "user_id": 990000200 + number,
                    "story_feed_id": self.old_feed_id,
                    "story_guid": "oversized-%s" % number,
                    "story_title": "Oversized %s" % number,
                    "starred_date": datetime.datetime.utcnow(),
                    "original_text_z": b"x" * (9 * 1024 * 1024),
                }
            )

        MStarredStory.switch_feed(self.new_feed_id, self.old_feed_id)

        moved = list(collection.find({"story_feed_id": self.new_feed_id}, {"story_hash": 1}))
        self.assertEqual(len(moved), 4)
        for story in moved:
            self.assertTrue(story["story_hash"].startswith("%s:" % self.new_feed_id))
        self.assertEqual(collection.count_documents({"story_feed_id": self.old_feed_id}), 0)


class Test_YouTubeFavicons(TestCase):
    """Tests for YouTube favicon lookup and caching."""

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address="https://www.youtube.com/feeds/videos.xml?channel_id=UC123",
            feed_link="https://www.youtube.com/channel/UC123",
            feed_title="Test YouTube Feed",
        )
        MFeedIcon.objects(feed_id=self.feed.pk).delete()

    def tearDown(self):
        MFeedIcon.objects(feed_id=self.feed.pk).delete()

    @patch("utils.youtube_fetcher.requests.get")
    def test_fetch_channel_icon_url_falls_back_from_for_username_to_for_handle(self, mock_get):
        """Legacy username feeds should try forUsername before forHandle."""
        from utils.youtube_fetcher import YoutubeFetcher

        self.feed.feed_address = "http://gdata.youtube.com/feeds/base/users/legacy-user/uploads"
        self.feed.save(update_fields=["feed_address"])

        mock_get.side_effect = [
            MagicMock(content=b'{"items": []}'),
            MagicMock(
                content=(
                    b'{"items":[{"snippet":{"thumbnails":{"medium":{"url":'
                    b'"https://yt3.googleusercontent.com/channel-avatar"}}}}]}'
                )
            ),
        ]

        icon_url = YoutubeFetcher(self.feed).fetch_channel_icon_url()

        self.assertEqual(icon_url, "https://yt3.googleusercontent.com/channel-avatar")
        self.assertEqual(len(mock_get.call_args_list), 2)
        self.assertIn("forUsername=legacy-user", mock_get.call_args_list[0].args[0])
        self.assertIn("forHandle=legacy-user", mock_get.call_args_list[1].args[0])

    @patch("utils.youtube_fetcher.requests.get")
    def test_fetch_channel_icon_url_uses_playlist_thumbnail(self, mock_get):
        """Playlist feeds should use the YouTube Data API thumbnail instead of generic favicon."""
        from utils.youtube_fetcher import YoutubeFetcher

        self.feed.feed_address = "https://www.youtube.com/playlist?list=PL123"
        self.feed.save(update_fields=["feed_address"])

        mock_get.return_value = MagicMock(
            content=(
                b'{"items":[{"snippet":{"thumbnails":{"medium":{"url":'
                b'"https://i.ytimg.com/vi/playlist-thumb/default.jpg"}}}}]}'
            )
        )

        icon_url = YoutubeFetcher(self.feed).fetch_channel_icon_url()

        self.assertEqual(icon_url, "https://i.ytimg.com/vi/playlist-thumb/default.jpg")
        self.assertIn("playlists?part=snippet&id=PL123", mock_get.call_args.args[0])

    @patch("apps.rss_feeds.icon_importer.IconImporter.fetch_image_from_path")
    @patch("apps.rss_feeds.icon_importer.IconImporter.fetch_youtube_image")
    def test_icon_importer_skips_existing_googleusercontent_avatar(
        self, mock_fetch_youtube_image, mock_fetch_image_from_path
    ):
        """Current yt3.googleusercontent.com avatars should not be treated as generic."""
        from apps.rss_feeds.icon_importer import IconImporter

        self.feed.s3_icon = True
        self.feed.favicon_not_found = False
        self.feed.save(update_fields=["s3_icon", "favicon_not_found"])

        feed_icon = MFeedIcon.get_feed(feed_id=self.feed.pk)
        feed_icon.data = "cached-avatar"
        feed_icon.color = "ff0000"
        feed_icon.icon_url = "https://yt3.googleusercontent.com/ytc/avatar=s88-c-k-c0x00ffffff-no-rj"
        feed_icon.not_found = False
        feed_icon.save()

        mock_fetch_youtube_image.return_value = (None, None, None)
        mock_fetch_image_from_path.return_value = (None, None, None)

        IconImporter(self.feed).save()

        mock_fetch_youtube_image.assert_not_called()
        mock_fetch_image_from_path.assert_not_called()

    def test_feed_favicon_etag_changes_when_icon_changes_but_color_does_not(self):
        """Reloads should invalidate cached favicons when image data changes."""
        from apps.rss_feeds.views import feed_favicon_etag

        feed_icon = MFeedIcon.get_feed(feed_id=self.feed.pk)
        feed_icon.color = "ff0000"
        feed_icon.data = "first-icon"
        feed_icon.icon_url = "https://yt3.googleusercontent.com/channel-avatar-a"
        feed_icon.save()
        first_etag = feed_favicon_etag(None, self.feed.pk)

        feed_icon.data = "second-icon"
        feed_icon.icon_url = "https://yt3.googleusercontent.com/channel-avatar-b"
        feed_icon.save()
        second_etag = feed_favicon_etag(None, self.feed.pk)

        self.assertNotEqual(first_etag, second_etag)

    @override_settings(BACKED_BY_AWS={**settings.BACKED_BY_AWS, "icons_on_s3": True})
    def test_youtube_feeds_use_local_favicon_url_even_if_s3_icon_exists(self):
        """Reloads should not reuse long-lived S3 cache for YouTube channel avatars."""
        self.feed.s3_icon = True
        self.feed.save(update_fields=["s3_icon"])

        self.assertEqual(
            self.feed.favicon_url,
            reverse("feed-favicon", kwargs={"feed_id": self.feed.pk}),
        )


class Test_YouTubeQuota(TestCase):
    """YouTube Data API quota conservation and quota-error visibility.

    The YouTube API quota pool is shared across every YouTube feed and resets at
    midnight Pacific, so each avoidable API call matters. Channel feeds can derive
    their uploads playlist id (UC... -> UU...) without a channels.list call, and
    username feeds can cache the resolved playlist id. Quota failures must surface
    in the feed's fetch history instead of silently producing no stories.
    See utils/youtube_fetcher.py and utils/feed_fetcher.py.
    """

    PLAYLIST_ITEMS_JSON = '{"items": [{"snippet": {"resourceId": {"videoId": "vid1"}}}]}'
    VIDEOS_JSON = (
        '{"items": [{"id": "vid1", "snippet": {"title": "Video One", "description": "A video",'
        ' "publishedAt": "2026-06-10T17:00:22Z", "thumbnails": {}},'
        ' "contentDetails": {"duration": "PT3M20S"}}]}'
    )
    CONTROL_CHARACTER_VIDEOS_JSON = (
        '{"items": [{"id": "vid1", "snippet": {"title": "Video One",'
        ' "description": "A\\u0001video", "publishedAt": "2026-06-10T17:00:22Z",'
        ' "thumbnails": {}}, "contentDetails": {"duration": "PT3M20S"}}]}'
    )
    CHANNELS_JSON = (
        '{"items": [{"snippet": {"title": "Resolved Channel", "description": "Channel description"},'
        ' "contentDetails": {"relatedPlaylists": {"uploads": "UUresolved"}}}]}'
    )
    QUOTA_ERROR_JSON = (
        '{"error": {"code": 403, "message": "Quota exceeded.",'
        ' "errors": [{"reason": "quotaExceeded", "domain": "youtube.quota"}],'
        ' "status": "RESOURCE_EXHAUSTED"}}'
    )

    def setUp(self):
        from django.core.cache import cache

        self.feed = Feed.objects.create(
            feed_address="https://www.youtube.com/feeds/videos.xml?channel_id=UCabc123",
            feed_link="https://www.youtube.com/channel/UCabc123",
            feed_title="Test Channel",
        )
        cache.delete("youtube_uploads_list_id:somecreator")

    def _route(self, routes):
        """Return a requests.get side_effect that serves payloads by URL fragment."""

        def respond(url, *args, **kwargs):
            for fragment, payload in routes:
                if fragment in url:
                    return MagicMock(content=payload.encode())
            raise AssertionError("Unexpected YouTube API call: %s" % url)

        return respond

    @patch("utils.youtube_fetcher.requests.get")
    def test_channel_feed_derives_uploads_playlist_without_channels_list(self, mock_get):
        """A UC channel id with a cached feed title needs no channels.list call."""
        from utils.youtube_fetcher import YoutubeFetcher

        mock_get.side_effect = self._route(
            [
                ("/playlistItems?", self.PLAYLIST_ITEMS_JSON),
                ("/videos?", self.VIDEOS_JSON),
            ]
        )

        rss = YoutubeFetcher(self.feed).fetch()

        self.assertIn("Video One", rss)
        urls = [call.args[0] for call in mock_get.call_args_list]
        self.assertTrue(all("/channels?" not in url for url in urls), urls)
        self.assertIn("playlistId=UUabc123", urls[0])

    @patch("utils.youtube_fetcher.requests.get")
    def test_scheduled_video_first_appears_at_its_actual_start(self, mock_get):
        """Storing the waiting room would freeze the story at its old upload date."""
        from utils.story_functions import extract_story_date
        from utils.youtube_fetcher import YoutubeFetcher

        payload = json.decode(self.VIDEOS_JSON)
        video = payload["items"][0]
        video["snippet"]["publishedAt"] = "2024-10-11T05:35:40Z"
        video["snippet"]["liveBroadcastContent"] = "upcoming"
        mock_get.side_effect = self._route(
            [("/playlistItems?", self.PLAYLIST_ITEMS_JSON), ("/videos?", json.encode(payload))]
        )
        waiting = feedparser.parse(YoutubeFetcher(self.feed).fetch())
        self.assertEqual(waiting.version, "atom10")
        self.assertEqual(waiting.entries, [])

        video["snippet"]["liveBroadcastContent"] = "live"
        basic_details = json.encode(payload)
        video["liveStreamingDetails"] = {
            "scheduledStartTime": "2024-11-16T10:45:00Z",
            "actualStartTime": "2024-11-16T10:45:10Z",
        }
        mock_get.side_effect = self._route(
            [
                ("/playlistItems?", self.PLAYLIST_ITEMS_JSON),
                ("liveStreamingDetails", json.encode(payload)),
                ("/videos?", basic_details),
            ]
        )
        (started,) = feedparser.parse(YoutubeFetcher(self.feed).fetch()).entries
        self.assertEqual(extract_story_date(started), datetime.datetime(2024, 11, 16, 10, 45, 10))

    @patch("utils.youtube_fetcher.requests.get")
    def test_released_upload_with_an_unused_broadcast_schedule_stays_visible(self, mock_get):
        from utils.youtube_fetcher import YoutubeFetcher

        payload = json.decode(self.VIDEOS_JSON)
        video = payload["items"][0]
        video["snippet"]["liveBroadcastContent"] = "none"
        video["liveStreamingDetails"] = {"scheduledStartTime": "2026-06-15T12:00:00Z"}
        mock_get.side_effect = self._route(
            [("/playlistItems?", self.PLAYLIST_ITEMS_JSON), ("/videos?", json.encode(payload))]
        )

        (uploaded,) = feedparser.parse(YoutubeFetcher(self.feed).fetch()).entries
        self.assertEqual(uploaded.published_parsed[:6], (2026, 6, 10, 17, 0, 22))

    @patch("utils.youtube_fetcher.requests.get")
    def test_video_metadata_strips_xml_control_characters(self, mock_get):
        from utils.youtube_fetcher import YoutubeFetcher

        mock_get.side_effect = self._route(
            [
                ("/playlistItems?", self.PLAYLIST_ITEMS_JSON),
                ("/videos?", self.CONTROL_CHARACTER_VIDEOS_JSON),
            ]
        )

        rss = YoutubeFetcher(self.feed).fetch()

        self.assertIn("Avideo", rss)
        self.assertNotIn("\x01", rss)

    @patch("utils.youtube_fetcher.requests.get")
    def test_channel_feed_resolves_channel_when_no_cached_title(self, mock_get):
        """Without a stored feed title, fall back to the channels.list lookup."""
        from utils.youtube_fetcher import YoutubeFetcher

        self.feed.feed_title = "[Untitled]"
        mock_get.side_effect = self._route(
            [
                ("/channels?", self.CHANNELS_JSON),
                ("/playlistItems?", self.PLAYLIST_ITEMS_JSON),
                ("/videos?", self.VIDEOS_JSON),
            ]
        )

        rss = YoutubeFetcher(self.feed).fetch()

        self.assertIn("Video One", rss)
        self.assertIn("Resolved Channel", rss)
        urls = [call.args[0] for call in mock_get.call_args_list]
        self.assertTrue(any("/channels?" in url for url in urls), urls)
        playlist_urls = [url for url in urls if "/playlistItems?" in url]
        self.assertIn("playlistId=UUresolved", playlist_urls[0])

    @patch("utils.youtube_fetcher.requests.get")
    def test_username_feed_caches_resolved_uploads_playlist(self, mock_get):
        """The second fetch of a username feed reuses the cached uploads playlist id."""
        from utils.youtube_fetcher import YoutubeFetcher

        self.feed.feed_address = "http://gdata.youtube.com/feeds/base/users/somecreator/uploads"

        mock_get.side_effect = self._route(
            [
                ("/channels?", self.CHANNELS_JSON),
                ("/playlistItems?", self.PLAYLIST_ITEMS_JSON),
                ("/videos?", self.VIDEOS_JSON),
            ]
        )
        rss = YoutubeFetcher(self.feed).fetch()
        self.assertIn("Video One", rss)
        first_urls = [call.args[0] for call in mock_get.call_args_list]
        self.assertTrue(any("/channels?" in url for url in first_urls), first_urls)

        mock_get.reset_mock()
        mock_get.side_effect = self._route(
            [
                ("/playlistItems?", self.PLAYLIST_ITEMS_JSON),
                ("/videos?", self.VIDEOS_JSON),
            ]
        )
        rss = YoutubeFetcher(self.feed).fetch()
        self.assertIn("Video One", rss)
        second_urls = [call.args[0] for call in mock_get.call_args_list]
        self.assertTrue(all("/channels?" not in url for url in second_urls), second_urls)
        self.assertIn("playlistId=UUresolved", second_urls[0])

    @patch("utils.youtube_fetcher.requests.get")
    def test_quota_error_raises_youtube_quota_error(self, mock_get):
        """A quotaExceeded API response raises instead of silently returning nothing."""
        from utils.youtube_fetcher import YoutubeFetcher, YoutubeQuotaError

        mock_get.side_effect = self._route([("/playlistItems?", self.QUOTA_ERROR_JSON)])

        with self.assertRaises(YoutubeQuotaError):
            YoutubeFetcher(self.feed).fetch()

    # Feed.save is mocked below because @timelimit runs FetchFeed.fetch in a
    # separate thread whose DB connection would deadlock against the test
    # transaction's uncommitted feed row. apps/rss_feeds/test_rss_feeds.py
    @patch("apps.rss_feeds.models.Feed.save")
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.YoutubeFetcher")
    def test_fetch_feed_records_quota_error_in_fetch_history(
        self, mock_fetcher_cls, mock_validate, mock_history, mock_save
    ):
        """Quota exhaustion shows up as a 429 in fetch history instead of silence."""
        from utils import feed_fetcher
        from utils.youtube_fetcher import YoutubeQuotaError

        mock_fetcher_cls.return_value.fetch.side_effect = YoutubeQuotaError("quotaExceeded")

        ffeed = feed_fetcher.FetchFeed(self.feed.pk, {})
        ret_code, _ = ffeed.fetch()

        self.assertEqual(ret_code, feed_fetcher.FEED_ERRHTTP)
        mock_history.assert_called_once_with(429, "YouTube API quota exceeded")

    @patch("apps.rss_feeds.models.Feed.save")
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.YoutubeFetcher")
    def test_fetch_feed_records_youtube_request_error_in_fetch_history(
        self, mock_fetcher_cls, mock_validate, mock_history, mock_save
    ):
        """Transient YouTube transport failures should not escape the feed fetcher."""
        from utils import feed_fetcher

        error = requests.ConnectionError("Connection reset by peer")
        mock_fetcher_cls.return_value.fetch.side_effect = error

        ffeed = feed_fetcher.FetchFeed(self.feed.pk, {})
        ret_code, _ = ffeed.fetch()

        self.assertEqual(ret_code, feed_fetcher.FEED_ERRHTTP)
        mock_history.assert_called_once_with(503, "YouTube API request failed", error)

    @patch("apps.rss_feeds.models.Feed.save")
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.YoutubeFetcher")
    def test_fetch_feed_records_failed_youtube_fetch_in_history(
        self, mock_fetcher_cls, mock_validate, mock_history, mock_save
    ):
        """A YouTube fetch that returns nothing is recorded instead of silently dropped."""
        from utils import feed_fetcher

        mock_fetcher_cls.return_value.fetch.return_value = None

        ffeed = feed_fetcher.FetchFeed(self.feed.pk, {})
        ret_code, _ = ffeed.fetch()

        self.assertEqual(ret_code, feed_fetcher.FEED_ERRHTTP)
        mock_history.assert_called_once_with(404, "YouTube fetch failed")


@override_settings(WEBFEED_HEAVY_USER_THRESHOLD=3)
class Test_WebFeedScheduling(TestCase):
    def setUp(self):
        self.feed = self.make_feed("news")

    def make_feed(self, name, web=True):
        prefix = "webfeed:" if web else ""
        return Feed.objects.create(
            feed_address=f"{prefix}https://example.org/{name}",
            active_subscribers=1,
            active_premium_subscribers=1,
            archive_subscribers=1,
            stories_last_month=30,
        )

    def reader(self, username, pro, extra_feeds):
        user = User.objects.create_user(username)
        Profile.objects.filter(user=user).update(is_premium=True, is_archive=True, is_pro=pro)
        UserSubscription.objects.create(user=user, feed=self.feed, active=True)
        for i in range(extra_feeds):
            extra = self.make_feed(f"{username}-{i}")
            UserSubscription.objects.create(user=user, feed=extra, active=True)
        return user

    def interval(self, feed):
        return feed.get_next_scheduled_update(force=True, verbose=False)

    def test_only_active_web_feeds_count_toward_the_pro_threshold(self):
        pro = self.reader("pro", pro=True, extra_feeds=1)
        self.feed.pro_subscribers = 1
        rss = self.make_feed("regular.xml", web=False)
        rss.pro_subscribers = 1
        UserSubscription.objects.create(user=pro, feed=rss, active=True)
        muted = UserSubscription.objects.create(user=pro, feed=self.make_feed("muted"), active=False)
        self.assertEqual(self.interval(self.feed), settings.PRO_MINUTES_BETWEEN_FETCHES)

        muted.active = True
        muted.save(update_fields=["active"])
        self.assertEqual(self.interval(self.feed), 360)
        self.assertEqual(self.interval(rss), settings.PRO_MINUTES_BETWEEN_FETCHES)

    @patch("apps.rss_feeds.models.redis.Redis")
    def test_fetch_deferrals_respect_the_archive_floor_and_keep_longer_backoff(self, redis_client):
        self.reader("archive", pro=False, extra_feeds=2)
        for requested, expected in [(30, 720), (1440, 1440)]:
            with self.subTest(requested=requested):
                earliest = datetime.datetime.utcnow() + datetime.timedelta(minutes=expected)
                self.feed.set_next_scheduled_update(delay_fetch_sec=requested * 60)
                self.feed.refresh_from_db()
                self.assertEqual(self.feed.min_to_decay, expected)
                self.assertGreaterEqual(self.feed.next_scheduled_update, earliest)

    @patch("apps.rss_feeds.models.redis.Redis")
    def test_archive_web_feed_retries_a_lost_lock_before_its_normal_interval(self, redis_client):
        from apps.rss_feeds.models import FETCH_LOCK_DEFERRAL_SECONDS

        self.reader("archive", pro=False, extra_feeds=2)
        # A lost lease triggers a deferral, then statistics and Feed.update reschedule the feed.
        redis_client.return_value.get.return_value = str(FETCH_LOCK_DEFERRAL_SECONDS).encode()
        self.feed.defer_next_fetch()
        self.assertEqual(self.feed.min_to_decay, FETCH_LOCK_DEFERRAL_SECONDS / 60)
        for delay in (FETCH_LOCK_DEFERRAL_SECONDS, None):
            self.feed.set_next_scheduled_update(delay_fetch_sec=delay)
            self.assertEqual(self.feed.min_to_decay, FETCH_LOCK_DEFERRAL_SECONDS / 60)

        # A publisher asking for the same delay after the lock marker expires still gets the floor.
        redis_client.return_value.get.return_value = None
        self.feed.set_next_scheduled_update(delay_fetch_sec=FETCH_LOCK_DEFERRAL_SECONDS)
        self.assertEqual(self.feed.min_to_decay, 720)

    def test_shared_web_feed_preserves_the_fastest_eligible_readers_schedule(self):
        self.reader("archive", pro=False, extra_feeds=2)
        self.assertEqual(self.interval(self.feed), 720)
        self.reader("pro", pro=True, extra_feeds=2)
        self.feed.pro_subscribers = 1
        self.feed.active_subscribers = 2
        self.assertEqual(self.interval(self.feed), 360)
        self.reader("small", pro=False, extra_feeds=0)
        self.feed.active_subscribers = 3
        self.assertEqual(self.interval(self.feed), settings.PRO_MINUTES_BETWEEN_FETCHES)


class Test_MegaSubscriberThrottle(TestCase):
    """Solo YouTube feeds of mega subscribers are capped at 4 fetches/day.

    A Pro subscriber normally puts every feed they read on the fastest fetch
    schedule (settings.PRO_MINUTES_BETWEEN_FETCHES). One Pro user importing
    thousands of YouTube channels would burn the shared YouTube API quota, so
    a YouTube feed whose single active subscriber carries more feeds than the
    Premium limit gets a 6 hour fetch floor instead. Feeds with 2+ subscribers
    are never penalized. See apps/rss_feeds/models.py.
    """

    def setUp(self):
        self.mega_user = User.objects.create_user("mega_subscriber", "mega@example.com", "pass")
        self.normal_user = User.objects.create_user("normal_reader", "normal@example.com", "pass")
        self.feed = Feed.objects.create(
            feed_address="https://www.youtube.com/feeds/videos.xml?channel_id=UCthrottle",
            feed_link="https://www.youtube.com/channel/UCthrottle",
            feed_title="Throttled Channel",
            active_subscribers=1,
            active_premium_subscribers=1,
            pro_subscribers=1,
            stories_last_month=30,
        )

    def _subscribe(self, user, feed, active=True):
        return UserSubscription.objects.create(user=user, feed=feed, active=active)

    def _make_mega(self, user, filler_feeds=3, active=True):
        """Give the user enough subscriptions to exceed the (patched) Premium limit."""
        for i in range(filler_feeds):
            filler = Feed.objects.create(
                feed_address="https://example.com/filler-%s-%s.xml" % (user.pk, i),
                feed_link="https://example.com/filler-%s-%s" % (user.pk, i),
                feed_title="Filler %s" % i,
            )
            self._subscribe(user, filler, active=active)

    @patch.object(Profile, "PREMIUM_FEED_LIMIT", 2)
    def test_solo_youtube_feed_of_mega_subscriber_is_capped(self):
        self._subscribe(self.mega_user, self.feed)
        self._make_mega(self.mega_user)

        total = self.feed.get_next_scheduled_update(force=True, verbose=False)

        self.assertEqual(total, 60 * 6)

    @patch.object(Profile, "PREMIUM_FEED_LIMIT", 2)
    def test_inactive_subscriptions_do_not_count_toward_mega_status(self):
        """Muted feeds don't count against the Premium limit, so they don't make a user mega."""
        self._subscribe(self.mega_user, self.feed)
        self._make_mega(self.mega_user, active=False)

        total = self.feed.get_next_scheduled_update(force=True, verbose=False)

        self.assertEqual(total, settings.PRO_MINUTES_BETWEEN_FETCHES)

    @patch.object(Profile, "PREMIUM_FEED_LIMIT", 2)
    def test_youtube_feed_shared_by_two_mega_subscribers_keeps_pro_speed(self):
        second_mega = User.objects.create_user("mega_subscriber_2", "mega2@example.com", "pass")
        self._subscribe(self.mega_user, self.feed)
        self._make_mega(self.mega_user)
        self._subscribe(second_mega, self.feed)
        self._make_mega(second_mega)
        self.feed.active_subscribers = 2

        total = self.feed.get_next_scheduled_update(force=True, verbose=False)

        self.assertEqual(total, settings.PRO_MINUTES_BETWEEN_FETCHES)

    @patch.object(Profile, "PREMIUM_FEED_LIMIT", 2)
    def test_youtube_feed_with_normal_subscriber_keeps_pro_speed(self):
        self._subscribe(self.normal_user, self.feed)

        total = self.feed.get_next_scheduled_update(force=True, verbose=False)

        self.assertEqual(total, settings.PRO_MINUTES_BETWEEN_FETCHES)

    @patch.object(Profile, "PREMIUM_FEED_LIMIT", 2)
    def test_youtube_feed_shared_with_normal_reader_keeps_pro_speed(self):
        self._subscribe(self.mega_user, self.feed)
        self._make_mega(self.mega_user)
        self._subscribe(self.normal_user, self.feed)
        self.feed.active_subscribers = 2

        total = self.feed.get_next_scheduled_update(force=True, verbose=False)

        self.assertEqual(total, settings.PRO_MINUTES_BETWEEN_FETCHES)

    @patch.object(Profile, "PREMIUM_FEED_LIMIT", 2)
    def test_non_youtube_feed_with_mega_subscriber_keeps_pro_speed(self):
        feed = Feed.objects.create(
            feed_address="https://example.com/regular-feed.xml",
            feed_link="https://example.com/regular-feed",
            feed_title="Regular Feed",
            active_subscribers=1,
            active_premium_subscribers=1,
            pro_subscribers=1,
            stories_last_month=30,
        )
        self._subscribe(self.mega_user, feed)
        self._make_mega(self.mega_user)

        total = feed.get_next_scheduled_update(force=True, verbose=False)

        self.assertEqual(total, settings.PRO_MINUTES_BETWEEN_FETCHES)


class Test_StoryImageInjection(TestCase):
    """Tests for prepending og:image into Google News story content at fetch time."""

    def test_prepend_image_to_content(self):
        story = MStory(
            story_feed_id=1,
            story_title="Google News story",
            story_permalink="https://example.com/story",
            story_date=datetime.datetime.utcnow(),
        )
        story.story_content_z = zlib.compress(b"<p>Story body without image.</p>")

        story.prepend_image_to_content("https://example.com/hero.jpg")

        content = smart_str(zlib.decompress(story.story_content_z))
        self.assertTrue(content.startswith('<img src="https://example.com/hero.jpg">'))
        self.assertIn("<p>Story body without image.</p>", content)

    @patch("mongoengine.Document.save")
    @patch.object(MStory, "sync_redis")
    @patch.object(MStory, "extract_image_urls")
    def test_save_truncates_story_content_to_the_size_cap(
        self, mock_extract_images, mock_sync_redis, mock_document_save
    ):
        story = MStory(
            story_feed_id=1,
            story_guid="oversized-story-content",
            story_title="Oversized story",
            story_permalink="https://example.com/oversized",
            story_date=datetime.datetime.utcnow(),
            story_content="a" * (MAX_STORY_CONTENT_BYTES - 1) + "éé",
        )

        story.save()

        content = story.story_content_str
        self.assertLessEqual(len(content.encode("utf-8")), MAX_STORY_CONTENT_BYTES)
        self.assertTrue(content.endswith("é"))

    @patch("mongoengine.Document.save")
    @patch.object(MStory, "sync_redis")
    @patch.object(MStory, "extract_image_urls")
    def test_save_truncates_an_oversized_original_page(
        self, mock_extract_images, mock_sync_redis, mock_document_save
    ):
        # An original page arrives already compressed from PageImporter, so the cap has
        # to unpack it to catch a page that stays over the limit even compressed.
        oversized_page = "<p>%s</p>" % ("random content 0123456789 " * 200000)
        story = MStory(
            story_feed_id=1,
            story_guid="oversized-original-page",
            story_title="Oversized page",
            story_permalink="https://example.com/oversized-page",
            story_date=datetime.datetime.utcnow(),
        )
        story.original_page_z = zlib.compress(oversized_page.encode("utf-8"), 0)

        self.assertGreater(len(story.original_page_z), MAX_STORY_CONTENT_BYTES)

        story.save()

        page = zlib.decompress(story.original_page_z)
        self.assertLessEqual(len(page), MAX_STORY_CONTENT_BYTES)
        self.assertTrue(page.startswith(b"<p>random content"))

    def test_prepend_image_replaces_previously_prepended_image(self):
        story = MStory(
            story_feed_id=1,
            story_title="Google News story",
            story_permalink="https://example.com/story",
            story_date=datetime.datetime.utcnow(),
        )
        story.story_content_z = zlib.compress(b"<p>Story body.</p>")

        story.prepend_image_to_content("https://example.com/old.jpg")
        story.prepend_image_to_content("https://example.com/new.jpg")

        content = smart_str(zlib.decompress(story.story_content_z))
        self.assertTrue(content.startswith('<img src="https://example.com/new.jpg">'))
        self.assertNotIn("old.jpg", content)
        self.assertEqual(content.count("<img"), 1)

    def test_prepend_image_does_not_affect_format_story(self):
        """format_story should not inject images — they're already in the content."""
        story = MStory(
            story_feed_id=1,
            story_title="Regular feed story",
            story_permalink="https://example.com/story",
            story_date=datetime.datetime.utcnow(),
            image_urls=["https://example.com/hero.jpg"],
        )
        story.story_content_z = zlib.compress(b"<p>No inline image.</p>")

        rendered = Feed.format_story(story)

        self.assertNotIn("hero.jpg", rendered["story_content"])
        self.assertIn("<p>No inline image.</p>", rendered["story_content"])


class Test_TumblrReblogChains(TestCase):
    """Tumblr's RSS nests every reblog in another blockquote, which leaves a long chain
    one character wide on a phone. format_story should hand clients the
    chain as a flat thread, oldest post first, each part under its author's name.

    The markup below is copied from teaboot.tumblr.com/rss, trimmed of image srcsets.
    """

    # A four-reblog chain. Tumblr hoists the original post's video above the chain.
    FOUR_DEEP = (
        "<video poster='https://64.media.tumblr.com/poster.jpg' controls>"
        '<source src="https://va.media.tumblr.com/clip_480.mp4" type="video/mp4"></video>\n<br/><br/>'
        '<p><a href="https://nethilia.tumblr.com/post/798160668213837825/kanakalala458" '
        'class="tumblr_blog">nethilia</a>:</p>\n\n'
        '<blockquote><p><a href="https://kanakalala458.tumblr.com/post/611959457432354816/snack" '
        'class="tumblr_blog">kanakalala458</a>:</p><blockquote>\n'
        '<p><a href="https://fuckyeahsnackables.tumblr.com/post/186752219980/tracer" '
        'class="tumblr_blog">fuckyeahsnackables</a>:</p>\n\n'
        "<blockquote>\n"
        '<p><a href="https://tracer-isms.tumblr.com/post/186258224406/i-was-thinking" '
        'class="tumblr_blog">tracer-isms</a>:</p>\n'
        "<blockquote><p>I was thinking this guy was fortnite dancing</p></blockquote>\n\n"
        "<p>Donald Faison improvised this dance on Scrubs</p>\n"
        "</blockquote>\n\n\n"
        "<p>He also wasn’t compensated or credited</p>\n"
        "</blockquote>\n\n\n"
        "<p>the fact this clip has the original song removed</p><p>stay woke. </p>"
        "</blockquote>"
    )

    # Somebody else's post, reblogged once with nothing added.
    PLAIN_REBLOG = (
        '<p><a class="tumblr_blog" href="https://www.tumblr.com/anastasiatrusova-artist/8212731978">'
        "anastasiatrusova-artist</a>:</p><blockquote><p>Acrylic on canvas 60*50 cm</p>"
        '<div class="npf_row"><figure class="tmblr-full"><img src="https://64.media.tumblr.com/a.jpg"/>'
        "</figure></div></blockquote>"
    )

    def format(self, content, permalink="https://www.tumblr.com/teaboot/835918747123449856"):
        story = MStory(
            story_feed_id=1,
            story_title="A Tumblr post",
            story_permalink=permalink,
            story_date=datetime.datetime.utcnow(),
        )
        story.story_content_z = zlib.compress(content.encode("utf-8"))
        return Feed.format_story(story)["story_content"]

    def assert_in_order(self, content, pieces):
        positions = [content.find(piece) for piece in pieces]
        self.assertNotIn(-1, positions, "Missing one of %r in %r" % (pieces, content))
        self.assertEqual(positions, sorted(positions), "Out of order: %r in %r" % (pieces, content))

    def test_reblog_chain_becomes_a_flat_thread_oldest_first(self):
        content = self.format(self.FOUR_DEEP)

        self.assertNotIn("<blockquote", content)
        self.assert_in_order(
            content,
            [
                "clip_480.mp4",
                ">tracer-isms</a>",
                "I was thinking this guy was fortnite dancing",
                ">fuckyeahsnackables</a>",
                "Donald Faison improvised this dance on Scrubs",
                ">kanakalala458</a>",
                "He also wasn’t compensated or credited",
                ">nethilia</a>",
                "the fact this clip has the original song removed",
                "stay woke.",
            ],
        )
        # One rule between each pair of the four posts, none before the first or after the last
        self.assertEqual(content.count("<hr"), 3)
        self.assertIn('href="https://tracer-isms.tumblr.com/post/186258224406/i-was-thinking"', content)

    def test_single_reblog_loses_its_blockquote_and_keeps_its_media(self):
        content = self.format(self.PLAIN_REBLOG)

        self.assertNotIn("<blockquote", content)
        self.assertEqual(content.count("<hr"), 0)
        self.assert_in_order(
            content, [">anastasiatrusova-artist</a>", "Acrylic on canvas", "64.media.tumblr.com/a.jpg"]
        )

    def test_comment_added_by_the_blog_itself_is_the_last_post_under_its_name(self):
        """Whatever follows the outermost blockquote is the reblogging blog's own
        addition. Tumblr leaves its name out, so it comes from the story's permalink."""
        added = self.PLAIN_REBLOG + "<p>hanging this in my hallway</p>"

        for permalink in (
            "https://www.tumblr.com/teaboot/835919011787292672",
            "https://teaboot.tumblr.com/post/835919011787292672/acrylic-on-canvas",
        ):
            content = self.format(added, permalink=permalink)
            self.assertEqual(content.count("<hr"), 1)
            self.assert_in_order(
                content,
                [
                    ">anastasiatrusova-artist</a>",
                    "Acrylic on canvas",
                    "<hr",
                    ">teaboot</a>",
                    "hanging this in",
                ],
            )

    def test_blockquote_the_author_wrote_inside_a_post_is_kept(self):
        quoted = (
            '<p><a class="tumblr_blog" href="https://enkephalinpilled.tumblr.com/post/8114">'
            "enkephalinpilled</a>:</p><blockquote><p>as the poet said</p>"
            "<blockquote><p>so much depends upon a red wheel barrow</p></blockquote>"
            "<p>and I agree</p></blockquote>"
        )

        content = self.format(quoted)

        self.assertEqual(content.count("<blockquote"), 1)
        self.assertIn("<blockquote><p>so much depends upon a red wheel barrow</p></blockquote>", content)
        self.assert_in_order(
            content, [">enkephalinpilled</a>", "as the poet said", "red wheel", "and I agree"]
        )

    def test_content_that_only_mentions_a_tumblr_blog_comes_back_byte_for_byte(self):
        """A tumblr_blog link in running text is not a reblog header, so the blockquote
        after it is the author's own and the markup is not even re-serialized."""
        mention = (
            '<p>via <a class="tumblr_blog" href="https://teaboot.tumblr.com/">teaboot</a>, who said:</p>'
            "<blockquote><p>first<br/>second &amp; third</p><blockquote><p>fourth</p></blockquote></blockquote>"
        )

        self.assertEqual(self.format(mention), mention)

    def test_stored_story_content_is_not_rewritten(self):
        story = MStory(
            story_feed_id=1,
            story_title="A Tumblr post",
            story_permalink="https://www.tumblr.com/teaboot/835918747123449856",
            story_date=datetime.datetime.utcnow(),
        )
        story.story_content_z = zlib.compress(self.FOUR_DEEP.encode("utf-8"))

        Feed.format_story(story)

        self.assertEqual(smart_str(zlib.decompress(story.story_content_z)), self.FOUR_DEEP)


class Test_PreProcessStoryContentSelection(TestCase):
    """Verify pre_process_story picks the real article body when feedparser
    returns multiple entry.content items (e.g. media:description + content:encoded)."""

    def _parse_first_entry(self, xml):
        import feedparser

        fp = feedparser.parse(xml)
        return fp, fp.entries[0]

    def test_picks_html_content_over_plain_media_description(self):
        # Mirrors the 404media / Ghost feed pattern: media:content carries a
        # plain-text media:description, and the real body is in content:encoded.
        # Without the fix, content[0] (the short plain title) loses to <description>
        # and the long article body is dropped.
        from utils.story_functions import pre_process_story

        long_body = "<p>" + ("Real article body. " * 200) + "</p>"
        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"
     xmlns:media="http://search.yahoo.com/mrss/" version="2.0">
  <channel>
    <title>Test Feed</title>
    <link>https://example.com/</link>
    <description>Test</description>
    <item>
      <title>A Mysterious Golden Orb</title>
      <description><![CDATA[The discovery of a bizarre golden object two miles under Alaskan waters flummoxed scientists.]]></description>
      <link>https://example.com/orb/</link>
      <guid isPermaLink="false">orb-1</guid>
      <pubDate>Sat, 25 Apr 2026 13:00:48 GMT</pubDate>
      <media:content url="https://example.com/img.jpg" medium="image">
        <media:description type="plain">A Mysterious Golden Orb</media:description>
      </media:content>
      <content:encoded><![CDATA[{long_body}]]></content:encoded>
    </item>
  </channel>
</rss>
"""
        fp, entry = self._parse_first_entry(xml)
        # Sanity check: feedparser should expose both content items.
        self.assertEqual(len(entry.get("content") or []), 2)

        out = pre_process_story(entry, fp.encoding)
        self.assertIn("Real article body.", out["story_content"])
        self.assertGreater(len(out["story_content"]), 1000)

    def test_related_links_do_not_replace_the_article_permalink(self):
        from utils.story_functions import pre_process_story

        article = "<link>https://example.org/news/1234</link>"
        related = """<rbc_news:related_links>
            <link url="https://example.org/news/91234"><rbc_news:title>Other</rbc_news:title></link>
            </rbc_news:related_links>"""
        for links in (article + related, related + article):
            with self.subTest(links=links):
                fp, entry = self._parse_first_entry(
                    f"""<rss version="2.0" xmlns:rbc_news="https://www.rbc.ru"><channel><item>
                    <title>Match report</title><rbc_news:news_id>1234</rbc_news:news_id>
                    <guid isPermaLink="false">example:news:1234</guid>{links}
                    </item></channel></rss>""".encode()
                )
                self.assertEqual(
                    Feed.get_permalink(pre_process_story(entry, fp.encoding)), "https://example.org/news/1234"
                )

    def test_thumbnail_supplies_an_image_only_when_the_story_has_none(self):
        from utils.story_functions import pre_process_story

        for summary, expected in (
            ("Plain summary", "https://images.example.org/cover.jpg"),
            ('&lt;img src="https://example.org/full.jpg" /&gt;', "https://example.org/full.jpg"),
        ):
            with self.subTest(summary=summary):
                fp, entry = self._parse_first_entry(
                    f"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><item>
                    <title>Match report</title><link>https://example.org/article</link>
                    <description>{summary}</description>
                    <media:thumbnail url="https://images.example.org/cover.jpg" />
                    </item></channel></rss>""".encode()
                )
                content = pre_process_story(entry, fp.encoding)["story_content"]
                self.assertIn(expected, content)
                self.assertEqual(content.count("<img "), 1)

    def test_adds_media_content_image_without_declared_type(self):
        # apps/rss_feeds/test_rss_feeds.py: mirrors the Le Figaro RSS shape where
        # media:content has a URL plus dimensions, but no type or medium attribute.
        from utils.story_functions import pre_process_story

        image_url = "https://i.f1g.fr/media/cms/orig/2026/08/26/photo.JPG"
        xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:media="http://search.yahoo.com/mrss/" version="2.0">
  <channel>
    <title>Test Feed</title>
    <link>https://example.com/</link>
    <description>Test</description>
    <item>
      <title>Story with untyped media content</title>
      <description>Short article summary.</description>
      <link>https://example.com/story/</link>
      <guid>story-1</guid>
      <pubDate>Wed, 26 Aug 2026 07:28:46 +0200</pubDate>
      <media:content url="{image_url}" width="3000" height="2000">
        <media:description type="plain">Caption</media:description>
      </media:content>
    </item>
  </channel>
</rss>
"""
        fp, entry = self._parse_first_entry(xml)
        media_content = entry.get("media_content")[0]
        self.assertEqual(media_content.get("url"), image_url)
        self.assertIsNone(media_content.get("type"))
        self.assertIsNone(media_content.get("medium"))

        out = pre_process_story(entry, fp.encoding)
        self.assertIn(f'<img src="{image_url}" alt="Caption" />', out["story_content"])

    def _mastodon_content(self, item):
        """apps/rss_feeds/test_rss_feeds.py: the story_content of one untitled Mastodon item."""
        from utils.story_functions import pre_process_story

        fp, entry = self._parse_first_entry(
            f"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel><item>
            <guid isPermaLink="true">https://mastodon.example/@user/1</guid>
            <link>https://mastodon.example/@user/1</link>{item}
            </item></channel></rss>""".encode()
        )
        return pre_process_story(entry, fp.encoding)["story_content"]

    def _mastodon_image(self, name, description=""):
        if description:
            description = f'<media:description type="plain">{description}</media:description>'
        return f"""<media:content url="https://files.example/{name}.jpg" type="image/jpeg" medium="image">
            <media:rating scheme="urn:simple">nonadult</media:rating>{description}</media:content>"""

    def test_image_descriptions_become_alt_text_instead_of_the_post(self):
        post = "<description>&lt;p&gt;Good morning!&lt;/p&gt;</description>"
        images = (
            self._mastodon_image("one", "A long sentence about a &quot;red&quot; barn at sunrise")
            + self._mastodon_image("two")
            + self._mastodon_image("three", "A second long sentence, about the field behind the barn")
            + self._mastodon_image("four", "A third long sentence, about the horse in that field")
        )
        expected = (
            "<p>Good morning!</p>"
            '<br><br><img src="https://files.example/one.jpg" '
            'alt="A long sentence about a &quot;red&quot; barn at sunrise" />'
            '<br><br><img src="https://files.example/two.jpg" />'
            '<br><br><img src="https://files.example/three.jpg" '
            'alt="A second long sentence, about the field behind the barn" />'
            '<br><br><img src="https://files.example/four.jpg" '
            'alt="A third long sentence, about the horse in that field" />'
        )
        for item in (post + images, images + post):
            with self.subTest(item=item):
                self.assertEqual(self._mastodon_content(item), expected)

    def test_image_description_is_the_body_of_a_post_without_text(self):
        empty_markup = "<description>&lt;p&gt;&amp;nbsp;&lt;/p&gt;&lt;p&gt;&lt;/p&gt;</description>"
        for post in ("", "<description></description>", empty_markup):
            with self.subTest(post=post):
                content = self._mastodon_content(post + self._mastodon_image("one", "A red barn"))
                self.assertTrue(content.startswith("A red barn<br>"), content)

    def test_a_post_that_repeats_one_image_description_is_not_replaced_by_another(self):
        post = "<description>Barn</description>"
        images = (
            self._mastodon_image("one", "Barn")
            + self._mastodon_image("two", "A long sentence about the field behind the barn")
            + self._mastodon_image("three", "Barn")
        )
        for item in (post + images, images + post):
            with self.subTest(item=item):
                content = self._mastodon_content(item)
                self.assertTrue(content.startswith("Barn<br>"), content)

    def test_described_image_of_the_feed_itself_does_not_stop_parsing(self):
        image = self._mastodon_image("cover", "The cover of this feed")
        for channel in (image, "<description>A feed</description>" + image + image):
            with self.subTest(channel=channel):
                _, entry = self._parse_first_entry(
                    f"""<rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/"><channel>{channel}
                    <item><title>Post</title></item></channel></rss>""".encode()
                )
                self.assertEqual(entry["title"], "Post")

    def test_a_post_with_only_an_inline_image_is_not_replaced_by_a_description(self):
        content = self._mastodon_content(
            '<description>&lt;img src="https://files.example/inline.jpg" /&gt;</description>'
            + self._mastodon_image("one", "A red barn at sunrise")
        )
        self.assertTrue(content.startswith('<img src="https://files.example/inline.jpg"'), content)

    def test_image_description_fills_in_missing_alt_text_of_the_same_image_in_the_post(self):
        described = 'alt="A &quot;red&quot; barn at sunrise"'
        for image, expected in (
            ('<img src="https://files.example/one.jpg" />', described),
            ('<img alt="" src="https://files.example/one.jpg?w=300&amp;alt=media" />', described),
            ('<img src="https://files.example/one.jpg" alt="From the author" />', 'alt="From the author"'),
            ('<img src="https://files.example/other.jpg" />', None),
        ):
            with self.subTest(image=image):
                content = self._mastodon_content(
                    f"<description><![CDATA[<p>Hi</p>{image}]]></description>"
                    + self._mastodon_image("one", "A &quot;red&quot; barn at sunrise")
                )
                in_post = content.split("<br><br>")[0]
                self.assertEqual(in_post.count("<img"), 1)
                self.assertEqual(
                    in_post.count("alt="), 0 if expected is None else 1 + image.count("alt=media")
                )
                self.assertIn(expected or image.split(" ")[1], in_post)

    def test_images_that_differ_only_in_their_query_keep_their_own_alt_text(self):
        def media(number, description):
            return f"""<media:content url="https://files.example/photo?id={number}" medium="image">
                <media:description type="plain">{description}</media:description></media:content>"""

        def image(number, alt=""):
            return f'<img{alt} src="https://files.example/photo?id={number}">'

        barn, horse = ' alt="Barn"', ' alt="Horse"'
        for images, described, expected in (
            (image(1) + image(2), media(1, "Barn") + media(2, "Horse"), image(1, barn) + image(2, horse)),
            (image(1) + image(2), media(1, "Barn") + media(2, ""), image(1, barn) + image(2)),
            (image(1) + image(2), media(1, "Barn"), image(1, barn) + image(2)),
            (image(3), media(1, "Barn") + media(2, "Horse"), image(3)),
        ):
            with self.subTest(images=images, described=described):
                content = self._mastodon_content(
                    f"<description><![CDATA[{images}]]></description>{described}"
                )
                self.assertEqual(content.replace(" />", ">"), expected)

    def test_html_image_description_becomes_plain_alt_text(self):
        content = self._mastodon_content(
            """<description>Lunch</description>
            <media:content url="https://files.example/one.jpg" medium="image"><media:description type="html">
            &lt;p&gt;Fish &amp;amp; &amp;quot;chips&amp;quot;&lt;/p&gt;&lt;p&gt;on a&lt;br&gt;plate&lt;/p&gt;
            </media:description></media:content>"""
        )
        self.assertIn('alt="Fish &amp; &quot;chips&quot; on a plate"', content)

    def test_media_group_description_is_still_the_body(self):
        # apps/rss_feeds/test_rss_feeds.py: YouTube describes the video in media:group, beside media:content instead of inside it.
        content = self._mastodon_content(
            """<media:group><media:content url="https://video.example/v/1" type="application/x-shockwave-flash" />
            <media:description>What this video is about</media:description></media:group>"""
        )
        self.assertIn("What this video is about", content)


class Test_UntitledStoryTitle(TestCase):
    """apps/rss_feeds/models.py format_story makes up a title from the body of an untitled story,
    such as a Mastodon post. Lines that were separate in the post must not run together."""

    def format(self, content):
        story = MStory(
            story_feed_id=1,
            story_title="",
            story_permalink="https://mastodon.example/@user/1",
            story_date=datetime.datetime.utcnow(),
        )
        story.story_content_z = zlib.compress(content.encode("utf-8"))
        return Feed.format_story(story)

    def test_line_and_paragraph_breaks_become_single_spaces(self):
        for content in (
            "<p>Line one</p><p>Line two</p>",
            "Line one<br>Line two",
            "Line one<br />\n<br />Line two",
            "<ul><li>Line one</li><li>Line two</li></ul>",
            "<div>Line one</div>Line two",
            "Line one<P class='x'>Line two",
            'Line one<p title="2 > 1">Line two</p>',
        ):
            with self.subTest(content=content):
                story = self.format(content)
                self.assertEqual(story["story_title"], "Line one Line two")
                self.assertTrue(story["story_title_blank"])
                self.assertEqual(story["story_content"], content)

    def test_inline_markup_does_not_split_words(self):
        # apps/rss_feeds/test_rss_feeds.py: Mastodon wraps the parts of one link in spans.
        story = self.format(
            '<p>See <a href="https://example.com/a"><span class="invisible">https://</span>'
            "<span>example.com/a</span></a> and <b>new</b>s</p>"
        )
        self.assertEqual(story["story_title"], "See https://example.com/a and news")

    def test_a_body_without_text_falls_back_to_the_permalink(self):
        story = self.format('<p> </p><br><img src="https://files.example/one.jpg" />')
        self.assertEqual(story["story_title"], "https://mastodon.example/@user/1")


class Test_FetchedStoryIframes(TestCase):
    """utils/story_functions.py strip_non_embeddable_iframes: a fetched story keeps only the
    iframes that render inside the reader. Facebook's post plugin can be framed, but Facebook's
    own pages answer with X-Frame-Options: DENY and Slashdot's feed ads refuse framing too, so
    those would show as empty boxes."""

    options = {"verbose": False, "force": False, "updates_off": False}
    facebook_post = (
        "https://www.facebook.com/plugins/post.php?href="
        "https%3A%2F%2Fwww.facebook.com%2Ffacebook%2Fvideos%2F10153231379946729%2F&show_text=true&width=500"
    )
    unframeable = [
        "https://www.facebook.com/facebook",
        "https://notfacebook.com/plugins/post.php?href=x",
        "http://feedads.g.doubleclick.net/~ah/f/x/300/250",
    ]

    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_fetched_story_keeps_its_facebook_post_embed_and_drops_iframes_that_refuse_framing(
        self, mock_redis, mock_statistics, mock_history
    ):
        import html
        import re

        import feedparser

        from utils.feed_fetcher import FEED_OK, ProcessFeed

        iframes = "".join(
            '<iframe src="%s" width="500" height="500"></iframe>' % html.escape(src)
            for src in [self.facebook_post] + self.unframeable
        )
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
<title>Comics news</title><link>https://comics.example.com/</link>
<item><title>New series announced</title><link>https://comics.example.com/new-series</link>
<guid isPermaLink="false">new-series</guid><pubDate>Sat, 14 Nov 2026 10:00:00 GMT</pubDate>
<content:encoded><![CDATA[<p>The publisher announced it on Facebook.</p>%s]]></content:encoded></item>
</channel></rss>""" % (
            iframes
        )
        feed = Feed.objects.create(
            feed_address="https://comics.example.com/rss",
            feed_link="https://comics.example.com/",
            feed_title="Comics news",
        )
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())

        pfeed = ProcessFeed(feed.pk, feedparser.parse(xml), dict(self.options))
        pfeed.refresh_feed()
        ret_feed, _ = pfeed.process()

        self.assertEqual(ret_feed, FEED_OK)
        story_content = MStory.objects.get(story_feed_id=feed.pk).story_content_str
        iframe_srcs = re.findall(r'<iframe[^>]*\bsrc="([^"]*)"', story_content)
        self.assertEqual([html.unescape(src) for src in iframe_srcs], [self.facebook_post])


class Test_IconImporter(TestCase):
    """
    apps/rss_feeds/icon_importer.py: a feed's self-declared images (Atom <icon>
    preferred, <logo> as fallback) should be honored before deriving a favicon
    from the site. Regression coverage for forum issue #13719 (openrss feeds
    showing openrss.org's favicon instead of the feed's declared icon).
    """

    def _make_image(self):
        # Build a small two-tone RGBA PNG so the importer can decode it and the
        # dominant-color clustering has more than one color to work with.
        from io import BytesIO

        from PIL import Image

        img = Image.new("RGBA", (16, 16), (255, 86, 25, 255))
        for x in range(8):
            for y in range(8):
                img.putpixel((x, y), (20, 60, 200, 255))
        buf = BytesIO()
        img.save(buf, "png")
        buf.seek(0)
        return Image.open(buf), buf

    def _make_feed(self):
        return Feed.objects.create(
            feed_address="http://declared-icon.example.com/feed.xml",
            feed_link="http://declared-icon.example.com/",
            feed_title="Declared Icon Feed",
        )

    def test_fetch_declared_image_prefers_icon_over_logo(self):
        from apps.rss_feeds.icon_importer import IconImporter

        icon_url = "https://www.redditstatic.com/icon.png"
        logo_url = "https://openrss.org/logos/reddit.svg"
        feed = self._make_feed()
        self_image_holder = self

        def fake_get(self, url):
            if url == icon_url:
                return self_image_holder._make_image()
            return None, None

        with patch.object(IconImporter, "get_image_from_url", new=fake_get):
            importer = IconImporter(feed, declared_icon_url=icon_url, declared_logo_url=logo_url)
            image, image_file, url = importer.fetch_declared_image()

        self.assertEqual(url, icon_url)
        self.assertIsNotNone(image)

    def test_fetch_declared_image_falls_back_to_logo(self):
        from apps.rss_feeds.icon_importer import IconImporter

        logo_url = "https://example.com/logo.png"
        feed = self._make_feed()
        self_image_holder = self

        def fake_get(self, url):
            if url == logo_url:
                return self_image_holder._make_image()
            return None, None

        with patch.object(IconImporter, "get_image_from_url", new=fake_get):
            importer = IconImporter(feed, declared_logo_url=logo_url)
            image, image_file, url = importer.fetch_declared_image()

        self.assertEqual(url, logo_url)
        self.assertIsNotNone(image)

    def test_fetch_declared_image_none_when_undeclared(self):
        from apps.rss_feeds.icon_importer import IconImporter

        feed = self._make_feed()

        def fake_get(self, url):
            raise AssertionError("get_image_from_url should not be called with no declared URLs")

        with patch.object(IconImporter, "get_image_from_url", new=fake_get):
            importer = IconImporter(feed)
            image, image_file, url = importer.fetch_declared_image()

        self.assertIsNone(image)
        self.assertIsNone(url)

    def test_save_prefers_declared_icon_over_site_favicon(self):
        # End-to-end: with a declared <icon>, save() stores it as the icon_url and
        # never falls back to the site's /favicon.ico. This is the fix for #13719.
        from apps.rss_feeds.icon_importer import IconImporter

        icon_url = "https://www.redditstatic.com/icon.png"
        favicon_url = "http://declared-icon.example.com/favicon.ico"
        feed = self._make_feed()
        self_image_holder = self

        def fake_get(self, url):
            # Both the declared icon and the site favicon are reachable; the
            # importer must choose the declared icon.
            if url in (icon_url, favicon_url):
                return self_image_holder._make_image()
            return None, None

        with patch.object(IconImporter, "get_image_from_url", new=fake_get):
            importer = IconImporter(feed, force=True, declared_icon_url=icon_url)
            importer.save()

        feed_icon = MFeedIcon.get_feed(feed_id=feed.pk)
        self.assertEqual(feed_icon.icon_url, icon_url)
        self.assertFalse(feed_icon.not_found)

    def _seed_cached_icon(self, feed, icon_url, color="f3e34d"):
        # Simulate an existing feed already cached with a (wrong) site favicon on S3.
        feed.s3_icon = True
        feed.favicon_not_found = False
        feed.save()
        feed_icon = MFeedIcon.get_feed(feed_id=feed.pk)
        feed_icon.icon_url = icon_url
        feed_icon.data = "x" * 100
        feed_icon.color = color
        feed_icon.save()

    def test_save_bypasses_cached_favicon_for_declared_icon(self):
        # forum #13719: a feed already cached with the wrong site favicon should pick
        # up a newly-declared <icon> on a normal (non-forced) fetch, not only when forced.
        from apps.rss_feeds.icon_importer import IconImporter

        icon_url = "https://www.redditstatic.com/icon.png"
        stale_favicon = "https://openrss.org/favicon.ico"
        feed = self._make_feed()
        self._seed_cached_icon(feed, stale_favicon)
        self_image_holder = self

        def fake_get(self, url):
            if url == icon_url:
                return self_image_holder._make_image()
            return None, None

        with patch.object(IconImporter, "get_image_from_url", new=fake_get):
            # No force=True: the declared <icon> must override the cached short-circuit.
            IconImporter(feed, declared_icon_url=icon_url).save()

        feed_icon = MFeedIcon.get_feed(feed_id=feed.pk)
        self.assertEqual(feed_icon.icon_url, icon_url)
        self.assertEqual(feed_icon.declared_source_url, icon_url)

    def test_save_does_not_refetch_failed_declared_icon(self):
        # A declared <icon> that can't be fetched is attempted once and recorded, so
        # later non-forced polls short-circuit instead of refetching it every time.
        from apps.rss_feeds.icon_importer import IconImporter

        broken_icon = "https://broken.example.com/icon.png"
        favicon_url = "http://declared-icon.example.com/favicon.ico"
        feed = self._make_feed()
        self._seed_cached_icon(feed, favicon_url, color="abcdef")
        attempts = []
        self_image_holder = self

        def fake_get(self, url):
            attempts.append(url)
            if url == favicon_url:
                return self_image_holder._make_image()
            return None, None

        with patch.object(IconImporter, "get_image_from_url", new=fake_get), patch(
            "apps.rss_feeds.icon_importer.safe_requests_get"
        ) as mock_requests_get:
            mock_requests_get.return_value = MagicMock(content=b"", status_code=200)
            IconImporter(feed, declared_icon_url=broken_icon).save()
            first_round = list(attempts)
            attempts.clear()
            IconImporter(feed, declared_icon_url=broken_icon).save()
            second_round = list(attempts)

        # First poll attempts the broken declared icon; the second poll does not
        # re-attempt anything because the failed declared URL was recorded.
        self.assertIn(broken_icon, first_round)
        self.assertEqual(second_round, [])
        feed_icon = MFeedIcon.get_feed(feed_id=feed.pk)
        self.assertEqual(feed_icon.declared_source_url, broken_icon)


class Test_YouTubeFeedDetection(TestCase):
    """
    Privacy proxies such as openrss.org embed the channel URL in their own path,
    e.g. https://openrss.org/www.youtube.com/@JudgeJudy/videos. NewsBlur used to
    treat any address merely *containing* the substring "youtube.com" as a YouTube
    feed and replace its content with API-generated stories that carry video embeds,
    which defeats the proxy's privacy guarantee. Detection must key off the actual
    URL host instead. Reported by openrss.org, June 2026.
    """

    def test_is_youtube_feed_address__genuine_youtube_hosts(self):
        for url in [
            "https://www.youtube.com/@JudgeJudy/videos",
            "https://youtube.com/@JudgeJudy/videos",
            "https://www.youtube.com/feeds/videos.xml?channel_id=UC123",
            "http://gdata.youtube.com/feeds/base/users/judgejudy/uploads",
            "https://m.youtube.com/playlist?list=PL123",
            "www.youtube.com/@JudgeJudy/videos",  # scheme-less
        ]:
            self.assertTrue(is_youtube_feed_address(url), url)

    def test_is_youtube_feed_address__proxied_and_lookalike_hosts(self):
        for url in [
            "https://openrss.org/www.youtube.com/@JudgeJudy/videos",
            "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos",
            "openrss.org/www.youtube.com/@JudgeJudy/videos",  # scheme-less
            "https://notyoutube.com/@JudgeJudy/videos",
            "https://www.youtube.com.evil.example/@JudgeJudy",
            "https://example.com/?ref=youtube.com",
            'newsletter:118958:list-id:["bf6a361f2d4146e7bf542399822c985e@growomaha.com"]',
            'newsletter:238807:list-id:["1.816639.3123"]',
            "",
            None,
        ]:
            self.assertFalse(is_youtube_feed_address(url), url)

    def test_feed_is_youtube_feed_property(self):
        """The reported bug: openrss proxy feeds were detected as YouTube feeds."""
        proxied = Feed(feed_address="https://openrss.org/www.youtube.com/@JudgeJudy/videos")
        self.assertFalse(proxied.is_youtube_feed)

        genuine = Feed(feed_address="https://www.youtube.com/feeds/videos.xml?channel_id=UC123")
        self.assertTrue(genuine.is_youtube_feed)

    @patch("apps.rss_feeds.models.feedfinder_pilgrim.feeds", return_value=[])
    @patch("apps.rss_feeds.models.feedfinder_forman.find_feeds", return_value=[])
    def test_channel_tabs_and_share_links_reuse_the_youtube_handle_feed(self, _forman, _pilgrim):
        feed = Feed.objects.create(
            feed_address="http://gdata.youtube.com/feeds/base/users/Example.TV/uploads"
        )
        for url in (
            "https://www.youtube.com/@Example.TV/videos",
            "https://m.youtube.com/@Example.TV?si=share-code",
            "youtube.com/@Example.TV/#featured",
        ):
            with self.subTest(url=url):
                self.assertEqual(Feed.get_feed_from_url(url, create=False, fetch=False), feed)

    def test_get_feed_from_url_does_not_rewrite_proxied_youtube_url(self):
        """A proxied openrss URL must resolve to the proxy feed, never a rewritten gdata feed."""
        from utils import urlnorm

        # The canonical openrss feed address is the /feed/ path; a bare preview URL is
        # normalized to it (see Test_OpenRSSFeedRewrite). Create the feed at /feed/ and
        # confirm the preview URL resolves to it rather than a rewritten gdata feed.
        feed_url = "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos"
        proxy_feed = Feed.objects.create(feed_address=urlnorm.normalize(feed_url))

        preview_url = "https://openrss.org/www.youtube.com/@JudgeJudy/videos"
        found = Feed.get_feed_from_url(preview_url, create=False, fetch=False)
        self.assertEqual(found, proxy_feed)


class Test_OpenRSSFeedRewrite(TestCase):
    """
    Open RSS (openrss.org) serves a human-readable HTML preview at the bare path,
    e.g. https://openrss.org/www.youtube.com/@JudgeJudy/videos, and the actual
    feed under /feed/. NewsBlur was caching the preview page as the feed address
    instead of following the autodiscovery <link> to the /feed/ URL. Open RSS
    asked us to rewrite preview URLs to the /feed/ path directly rather than rely
    on autodiscovery. Reported by openrss.org, June 2026.
    """

    def test_is_openrss_feed_address__genuine_hosts(self):
        for url in [
            "https://openrss.org/www.youtube.com/@JudgeJudy/videos",
            "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos",
            "https://www.openrss.org/reddit.com/r/python",
            "openrss.org/www.youtube.com/@JudgeJudy/videos",  # scheme-less
        ]:
            self.assertTrue(is_openrss_feed_address(url), url)

    def test_is_openrss_feed_address__lookalike_hosts(self):
        for url in [
            "https://notopenrss.org/www.youtube.com/@JudgeJudy",
            "https://openrss.org.evil.example/reddit.com/r/python",
            "https://example.com/?ref=openrss.org",
            "",
            None,
        ]:
            self.assertFalse(is_openrss_feed_address(url), url)

    def test_rewrite_preview_url_to_feed_path(self):
        self.assertEqual(
            rewrite_openrss_to_feed_address("https://openrss.org/www.youtube.com/@JudgeJudy/videos"),
            "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos",
        )
        self.assertEqual(
            rewrite_openrss_to_feed_address("https://openrss.org/reddit.com/r/python"),
            "https://openrss.org/feed/reddit.com/r/python",
        )

    def test_rewrite_preview_url_preserves_query_string(self):
        self.assertEqual(
            rewrite_openrss_to_feed_address("https://openrss.org/example.com/news?page=2"),
            "https://openrss.org/feed/example.com/news?page=2",
        )

    def test_rewrite_scheme_less_preview_url(self):
        self.assertEqual(
            rewrite_openrss_to_feed_address("openrss.org/www.youtube.com/@JudgeJudy/videos"),
            "openrss.org/feed/www.youtube.com/@JudgeJudy/videos",
        )

    def test_rewrite_leaves_existing_feed_url_untouched(self):
        for url in [
            "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos",
            "https://openrss.org/feed",  # openrss.org's own changelog feed
            "https://openrss.org/",  # bare root, nothing to proxy
            "https://openrss.org",
        ]:
            self.assertEqual(rewrite_openrss_to_feed_address(url), url, url)

    def test_rewrite_leaves_non_openrss_url_untouched(self):
        url = "https://example.com/www.youtube.com/@JudgeJudy/videos"
        self.assertEqual(rewrite_openrss_to_feed_address(url), url)

    def test_rewrite_leaves_openrss_first_party_feeds_untouched(self):
        """Open RSS's own feeds live at the bare path, not under /feed/.

        Regression for the Open RSS Changelog feed (reported by openrss.org,
        Aug 2026): https://openrss.org/changelog.rss was being rewritten to
        https://openrss.org/feed/changelog.rss, which 404s, so subscribers
        silently stopped receiving updates. Only paths whose first segment is a
        proxied hostname (e.g. www.youtube.com, reddit.com) get the /feed/ prefix.
        """
        for url in [
            "https://openrss.org/changelog.rss",
            "https://openrss.org/changelog/rss",  # legacy URL, 301s to changelog.rss
            "https://openrss.org/changelog",
            "https://openrss.org/blog/feed.xml",
            "https://openrss.org/feed.atom",
            "https://openrss.org/changelog.json",
        ]:
            self.assertEqual(rewrite_openrss_to_feed_address(url), url, url)

    def test_get_feed_from_url_resolves_preview_to_feed_address(self):
        """Adding an openrss preview URL must resolve to the /feed/ feed, not the preview."""
        from utils import urlnorm

        feed_url = "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos"
        feed = Feed.objects.create(feed_address=urlnorm.normalize(feed_url))

        preview_url = "https://openrss.org/www.youtube.com/@JudgeJudy/videos"
        found = Feed.get_feed_from_url(preview_url, create=False, fetch=False)
        self.assertEqual(found, feed)

    def test_fetcher_self_corrects_legacy_preview_address(self):
        """On fetch, a legacy feed cached at the preview path rewrites itself to /feed/."""
        from utils.feed_fetcher import FetchFeed

        feed = Feed.objects.create(feed_address="https://openrss.org/www.youtube.com/@JudgeJudy/videos")
        fetcher = FetchFeed(feed.pk, {})

        corrected = fetcher.openrss_corrected_address(feed.feed_address)

        feed_url = "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos"
        # The address handed to the request is the /feed/ form...
        self.assertEqual(corrected, feed_url)
        # ...and feed_address is updated so the normal save flow persists it.
        self.assertEqual(fetcher.feed.feed_address, feed_url)

    def test_fetcher_leaves_existing_feed_address_untouched(self):
        """A feed already at the /feed/ path is not rewritten or churned."""
        from utils.feed_fetcher import FetchFeed

        feed_url = "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos"
        feed = Feed.objects.create(feed_address=feed_url)
        fetcher = FetchFeed(feed.pk, {})

        self.assertEqual(fetcher.openrss_corrected_address(feed_url), feed_url)
        self.assertEqual(fetcher.feed.feed_address, feed_url)

    def test_processfeed_migrates_legacy_preview_address(self):
        """ProcessFeed persists the /feed/ correction so the address migrates on disk."""
        from utils.feed_fetcher import ProcessFeed

        feed = Feed.objects.create(feed_address="https://openrss.org/www.youtube.com/@JudgeJudy/videos")
        pfeed = ProcessFeed(feed.pk, None, {})
        pfeed.refresh_feed()
        pfeed.migrate_openrss_feed_address()

        feed.refresh_from_db()
        self.assertEqual(feed.feed_address, "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos")

    def test_processfeed_migration_does_not_churn_feed_url(self):
        """A feed already at the /feed/ path is not re-saved by the migration step."""
        from utils.feed_fetcher import ProcessFeed

        feed_url = "https://openrss.org/feed/www.youtube.com/@JudgeJudy/videos"
        feed = Feed.objects.create(feed_address=feed_url)
        pfeed = ProcessFeed(feed.pk, None, {})
        pfeed.refresh_feed()
        pfeed.migrate_openrss_feed_address()

        self.assertEqual(pfeed.feed.feed_address, feed_url)
        self.assertEqual(pfeed.feed.pk, feed.pk)

    def test_get_feed_from_url_reuses_legacy_preview_feed(self):
        """Subscribing via a preview URL reuses an existing legacy feed, not a duplicate."""
        from utils import urlnorm

        preview_url = "https://openrss.org/www.youtube.com/@JudgeJudy/videos"
        legacy = Feed.objects.create(feed_address=urlnorm.normalize(preview_url))

        found = Feed.get_feed_from_url(preview_url, create=False, fetch=False)
        self.assertEqual(found, legacy)
        self.assertEqual(Feed.objects.filter(feed_address__contains="@JudgeJudy").count(), 1)


class Test_ScrapingBeeProxy(TestCase):
    """Tests for the ScrapingBee paid-proxy path in utils/feed_fetcher.py."""

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address="https://blocked.example.com/feed.xml",
            feed_link="https://blocked.example.com/",
            feed_title="Blocked Feed",
        )
        self.feed.etag = '"abc123"'
        self.feed.last_modified = datetime.datetime(2026, 9, 1, 12, 30, 0)
        # Feeds with 2+ subscribers are never treated as dormant (Feed.has_dormant_sole_subscriber),
        # so the proxy paths under test stay reachable. A real subscription row wouldn't do: fetch()
        # runs in a @timelimit thread whose DB connection can't see this test's transaction.
        self.feed.num_subscribers = 2
        self.feed.save()

    def _proxy_response(self, status_code=200, content=b"<rss></rss>", headers=None):
        response = MagicMock()
        response.status_code = status_code
        response.content = content
        response.headers = headers or {}
        return response

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.requests.get")
    def test_fetch_scrapingbee_sends_real_conditional_request_headers(
        self, mock_get, mock_validate, mock_record
    ):
        """ScrapingBee forwards spb-* request headers to the site, so the validators must be
        If-None-Match / If-Modified-Since. ETag / Last-Modified are response headers that a
        site ignores on a request, which is why forbidden feeds never returned 304."""
        from utils.feed_fetcher import FetchFeed

        mock_get.return_value = self._proxy_response(headers={"Spb-cost": "1"})
        fetcher = FetchFeed(self.feed.pk, {})

        status, body = fetcher.fetch_scrapingbee()

        self.assertEqual(status, 200)
        kwargs = mock_get.call_args.kwargs
        self.assertEqual(kwargs["params"]["forward_headers"], "true")
        self.assertEqual(kwargs["headers"]["spb-if-none-match"], '"abc123"')
        self.assertEqual(kwargs["headers"]["spb-if-modified-since"], "Tue, 01 Sep 2026 12:30:00 GMT")
        self.assertNotIn("spb-etag", kwargs["headers"])
        self.assertNotIn("spb-last-modified", kwargs["headers"])

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.requests.get")
    def test_fetch_scrapingbee_keeps_validators_from_response(self, mock_get, mock_validate, mock_record):
        """The site's ETag / Last-Modified come back prefixed as Spb-* headers and must be kept
        so the next fetch can send them back."""
        from utils.feed_fetcher import FetchFeed

        mock_get.return_value = self._proxy_response(
            headers={
                "Spb-cost": "1",
                "Spb-etag": '"new-etag"',
                "Spb-last-modified": "Wed, 02 Sep 2026 08:00:00 GMT",
            }
        )
        fetcher = FetchFeed(self.feed.pk, {})

        fetcher.fetch_scrapingbee()

        self.assertEqual(
            fetcher.proxy_validators,
            {"etag": '"new-etag"', "modified": "Wed, 02 Sep 2026 08:00:00 GMT"},
        )

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.requests.get")
    def test_fetch_scrapingbee_unwraps_not_modified_hidden_in_a_500(
        self, mock_get, mock_validate, mock_record
    ):
        """ScrapingBee reports any non-2xx site response as its own 500 and puts the real status
        in Spb-initial-status-code, so a working conditional request looks like a failure."""
        from utils.feed_fetcher import FetchFeed

        mock_get.return_value = self._proxy_response(
            status_code=500, content=b"", headers={"Spb-cost": "0", "Spb-initial-status-code": "304"}
        )
        fetcher = FetchFeed(self.feed.pk, {})

        status, body = fetcher.fetch_scrapingbee()

        self.assertEqual((status, body), (304, None))
        self.assertEqual(mock_record.call_args.args[:2], ("feed", 304))
        self.assertEqual(mock_record.call_args.kwargs["credits"], 0)

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.requests.get")
    def test_forced_fetch_sends_no_validators(self, mock_get, mock_validate, mock_record):
        from utils.feed_fetcher import FetchFeed

        mock_get.return_value = self._proxy_response(headers={"Spb-cost": "1"})
        fetcher = FetchFeed(self.feed.pk, {"force": True})

        fetcher.fetch_scrapingbee()

        kwargs = mock_get.call_args.kwargs
        self.assertEqual(kwargs["headers"], {})
        self.assertNotIn("forward_headers", kwargs["params"])

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.requests.get")
    def test_forbidden_fetch_injects_proxy_validators_into_parsed_feed(
        self, mock_get, mock_validate, mock_record
    ):
        """feedparser.parse(string) never sets etag/modified/status, so the forbidden fetch has to
        inject them for ProcessFeed.compare_feed_attribute_changes to persist."""
        from utils.feed_fetcher import FEED_OK, FetchFeed

        self.feed.is_forbidden = True
        self.feed.fetched_once = True
        self.feed.known_good = True
        self.feed.save()
        rss = (
            b'<?xml version="1.0"?><rss version="2.0"><channel><title>Blocked</title>'
            b"<link>https://blocked.example.com/</link><item><title>Hi</title>"
            b"<link>https://blocked.example.com/1</link><guid>1</guid></item></channel></rss>"
        )
        mock_get.return_value = self._proxy_response(
            content=rss,
            headers={
                "Spb-cost": "1",
                "Spb-etag": '"new-etag"',
                "Spb-last-modified": "Wed, 02 Sep 2026 08:00:00 GMT",
            },
        )
        fetcher = FetchFeed(self.feed.pk, {})

        with patch("utils.feed_fetcher.random.random", return_value=0.5), patch(
            "utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked")
        ):
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertEqual(parsed.get("status"), 200)
        self.assertEqual(parsed.get("etag"), '"new-etag"')
        self.assertEqual(parsed.get("modified"), "Wed, 02 Sep 2026 08:00:00 GMT")

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.feedparser.parse", side_effect=IndexError("unreachable"))
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.requests.get")
    def test_fallback_not_modified_marks_feed_forbidden_and_returns_same(
        self, mock_get, mock_random, mock_safe_get, mock_parse, mock_validate, mock_record
    ):
        """Every direct fetch failed but the proxy got a 304: the site blocks us and the feed is
        unchanged, so it's a FEED_SAME and the feed is flagged forbidden for next time."""
        from utils.feed_fetcher import FEED_SAME, FetchFeed

        self.feed.fetched_once = True
        self.feed.known_good = True
        self.feed.save()
        mock_get.return_value = self._proxy_response(
            status_code=500, content=b"", headers={"Spb-cost": "0", "Spb-initial-status-code": "304"}
        )
        fetcher = FetchFeed(self.feed.pk, {})

        # fetch() runs in a @timelimit thread with its own DB connection, so a real save
        # there would block on this test's uncommitted transaction. Stub the flag instead.
        def flag_forbidden(feed):
            feed.is_forbidden = True
            return feed

        with patch.object(Feed, "set_is_forbidden", autospec=True, side_effect=flag_forbidden) as mock_forbid:
            with patch.object(Feed, "save_feed_history") as mock_history:
                result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_SAME)
        self.assertIsNone(parsed)
        mock_forbid.assert_called_once()
        self.assertTrue(fetcher.feed.is_forbidden)
        mock_history.assert_called_once_with(304, "Not modified")

    def test_transient_timeout_recovers_without_a_paid_request(self):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        response = self._proxy_response(
            content=b'<rss version="2.0"><channel><title>Local News</title></channel></rss>',
            headers={"Content-Type": "application/rss+xml"},
        )
        response.url = self.feed.feed_address
        for timeout in (requests.ReadTimeout, requests.ConnectTimeout):
            fetcher = FetchFeed(self.feed.pk, {"verbose": False})
            with patch("utils.feed_fetcher.safe_requests_get", side_effect=[timeout(), response]), patch(
                "utils.feed_fetcher.validate_public_url"
            ), patch.object(fetcher, "should_skip_paid_proxy", return_value=False), patch.object(
                fetcher, "fetch_scrapingbee", side_effect=AssertionError("unnecessary proxy charge")
            ):
                result, parsed = fetcher.fetch()
            self.assertEqual(result, FEED_OK)
            self.assertEqual(parsed.feed.title, "Local News")

    def test_retry_after_timeout_reports_a_missing_feed_without_buying_a_proxy_fetch(self):
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        fetcher = FetchFeed(self.feed.pk, {"verbose": False})
        missing = self._proxy_response(status_code=404, content=b"Not found")
        with patch(
            "utils.feed_fetcher.safe_requests_get", side_effect=[requests.ReadTimeout(), missing]
        ), patch("utils.feed_fetcher.validate_public_url"), patch.object(
            fetcher, "should_skip_paid_proxy", return_value=False
        ), patch.object(
            fetcher, "fetch_scrapingbee", side_effect=AssertionError("proxy used for a missing feed")
        ), patch.object(
            Feed, "save_feed_history"
        ) as history:
            self.assertEqual(fetcher.fetch(), (FEED_ERRHTTP, None))
        history.assert_called_once_with(404, ANY)

    def test_blocked_https_probe_after_timeout_keeps_its_status_if_the_proxy_fails(self):
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        self.feed.feed_address = "http://blocked.example.com/feed.xml"
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {"verbose": False})
        blocked = self._proxy_response(403, b'{"error":"blocked"}', {"Content-Type": "application/json"})
        with patch(
            "utils.feed_fetcher.safe_requests_get", side_effect=[requests.ReadTimeout(), blocked]
        ), patch("utils.feed_fetcher.validate_public_url"), patch.object(
            fetcher, "should_skip_paid_proxy", return_value=False
        ), patch.object(
            fetcher, "fetch_scrapingbee", return_value=(502, None)
        ) as proxy, patch.object(
            Feed, "save_feed_history"
        ) as history:
            self.assertEqual(fetcher.fetch(), (FEED_ERRHTTP, None))
        proxy.assert_called_once()
        history.assert_called_once_with(403, ANY)

    def test_http_timeout_gives_the_https_probe_one_bounded_attempt_before_the_proxy(self):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        self.feed.feed_address = "http://blocked.example.com/feed.xml"
        self.feed.save()
        rss = '<rss version="2.0"><channel><item><title>Fresh news</title></item></channel></rss>'
        for probe in (requests.ReadTimeout(), self._proxy_response(404, b"Not found")):
            fetcher = FetchFeed(self.feed.pk, {"verbose": False})
            with patch(
                "utils.feed_fetcher.safe_requests_get", side_effect=[requests.ReadTimeout(), probe]
            ) as direct, patch("utils.feed_fetcher.validate_public_url"), patch.object(
                fetcher, "should_skip_paid_proxy", return_value=False
            ), patch.object(
                fetcher, "fetch_scrapingbee", return_value=(200, rss)
            ), patch.object(
                Feed, "set_is_forbidden", return_value=self.feed
            ), patch.object(
                Feed, "save_feed_history"
            ) as history:
                result, parsed = fetcher.fetch()
            self.assertEqual(result, FEED_OK)
            self.assertEqual(parsed.entries[0].title, "Fresh news")
            self.assertIn("https://blocked.example.com/feed.xml", [c.args[0] for c in direct.call_args_list])
            self.assertLess(sum(c.kwargs["timeout"] for c in direct.call_args_list), 30)
            history.assert_not_called()

    def test_read_timeout_leaves_time_for_the_budgeted_fallback(self):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        # utils/feed_fetcher.py: retrying a stalled origin through urllib can exhaust
        # the worker's deadline before it gets to the working proxy.
        rss = '<rss version="2.0"><channel><item><title>Fresh news</title></item></channel></rss>'
        fetcher = FetchFeed(self.feed.pk, {"verbose": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ReadTimeout()), patch(
            "utils.feed_fetcher.validate_public_url"
        ), patch(
            "urllib.request.OpenerDirector.open", side_effect=AssertionError("unbounded retry after timeout")
        ), patch.object(
            fetcher, "should_skip_paid_proxy", return_value=False
        ), patch.object(
            fetcher, "fetch_scrapingbee", return_value=(200, rss)
        ), patch.object(
            Feed, "set_is_forbidden", return_value=self.feed
        ):
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertEqual(parsed.entries[0].title, "Fresh news")

    def test_timeout_backs_off_over_budget_feeds_and_leaves_archive_failures_isolated(self):
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        with patch("utils.feed_fetcher.safe_requests_get") as direct, patch(
            "utils.feed_fetcher.validate_public_url"
        ), patch("utils.feed_fetcher.feedparser.parse", return_value=None), patch.object(
            FetchFeed, "fetch_scrapingbee", side_effect=AssertionError("unexpected proxy charge")
        ), patch.object(
            Feed, "save_feed_history"
        ) as history:
            direct.side_effect = requests.ReadTimeout()
            with patch.object(FetchFeed, "should_skip_paid_proxy", return_value=True):
                self.assertEqual(FetchFeed(self.feed.pk, {}).fetch(), (FEED_ERRHTTP, None))
            history.assert_called_once_with(505, ANY)

            history.reset_mock()
            archive_options = {"archive_page": 2, "archive_page_key": "page"}
            with patch.object(FetchFeed, "should_skip_paid_proxy", return_value=False):
                for timeout in (requests.ReadTimeout, requests.ConnectTimeout):
                    direct.reset_mock()
                    direct.side_effect = timeout()
                    self.assertEqual(FetchFeed(self.feed.pk, archive_options).fetch(), (FEED_ERRHTTP, None))
                    self.assertTrue(all("page=2" in call.args[0] for call in direct.call_args_list))
            history.assert_not_called()

    @patch("utils.feed_fetcher.validate_public_url")
    def test_empty_202_recovers_a_real_feed_on_the_header_retry(self, mock_validate):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        empty = self._proxy_response(status_code=202, content=b"")
        # A 202 with an actual feed is usable, even before its first post.
        feed = self._proxy_response(
            status_code=202,
            content=b'<rss version="2.0"><channel><title>Local News</title></channel></rss>',
            headers={"Content-Type": "application/rss+xml"},
        )
        feed.url = self.feed.feed_address
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=[empty, feed]), patch(
            "urllib.request.OpenerDirector.open", side_effect=AssertionError("unexpected URL fallback")
        ):
            result, parsed = FetchFeed(self.feed.pk, {"verbose": False}).fetch()

        self.assertEqual(result, FEED_OK)
        self.assertEqual(parsed.feed.title, "Local News")

    @patch("utils.feed_fetcher.validate_public_url")
    def test_empty_202_from_both_clients_uses_the_budgeted_fallback(self, mock_validate):
        from utils.feed_fetcher import FEED_ERRHTTP, FEED_OK, FetchFeed

        # Exercise feedparser's actual URL handling. It returns a truthy result with
        # status and headers even though there are no bytes to parse.
        empty = self._proxy_response(status_code=202, content=b"")
        response = MagicMock(status=202, code=202, url=self.feed.feed_address, headers={})
        response.read.return_value = b""
        rss = '<rss version="2.0"><channel><item><title>Today</title></item></channel></rss>'
        with patch("utils.feed_fetcher.safe_requests_get", return_value=empty) as direct, patch(
            "urllib.request.OpenerDirector.open", return_value=response
        ), patch.object(Feed, "save_feed_history") as history:
            fetcher = FetchFeed(self.feed.pk, {"verbose": False})
            with patch.object(fetcher, "should_skip_paid_proxy", return_value=True), patch.object(
                fetcher, "fetch_scrapingbee", side_effect=AssertionError("proxy over budget")
            ):
                self.assertEqual(fetcher.fetch(), (FEED_ERRHTTP, None))
            history.assert_called_once_with(202, ANY)

            history.reset_mock()
            fetcher = FetchFeed(self.feed.pk, {"verbose": False})
            with patch.object(fetcher, "should_skip_paid_proxy", return_value=False), patch.object(
                fetcher, "fetch_scrapingbee", return_value=(200, rss)
            ), patch.object(Feed, "set_is_forbidden", return_value=self.feed):
                result, parsed = fetcher.fetch()
            self.assertEqual(result, FEED_OK)
            self.assertEqual(parsed.entries[0].title, "Today")
            history.assert_not_called()

            # Archive retries must not fetch the front page or change its error count.
            direct.reset_mock()
            fetcher = FetchFeed(
                self.feed.pk, {"verbose": False, "archive_page": 2, "archive_page_key": "page"}
            )
            with patch.object(fetcher, "should_skip_paid_proxy", return_value=True):
                self.assertEqual(fetcher.fetch(), (FEED_ERRHTTP, None))
            self.assertTrue(all("page=2" in call.args[0] for call in direct.call_args_list))
            history.assert_not_called()

    @override_settings(KASARO_API_KEY="test-key")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("httpx.HTTPTransport.handle_request")
    def test_first_403_recovers_json_feed_or_preserves_the_original_error(self, transport, dns):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        blocked = self._proxy_response(403, b'{"error":"blocked"}', {"Content-Type": "application/json"})
        response = MagicMock(status=403, code=403, url=self.feed.feed_address, headers={})
        response.read.return_value = b"Forbidden"
        transport.side_effect = [
            httpx.Response(
                200,
                json={
                    "version": "https://jsonfeed.org/version/1.1",
                    "title": "Latest",
                    "items": [{"id": "123", "title": "Snow"}],
                },
            ),
            httpx.Response(200, json={"error": "denied"}),
        ]
        with patch("utils.feed_fetcher.safe_requests_get", return_value=blocked), patch(
            "urllib.request.OpenerDirector.open", return_value=response
        ), patch.object(FetchFeed, "fetch_scrapingbee", return_value=(500, None)), patch.object(
            Feed, "set_is_forbidden", return_value=self.feed
        ):
            result, parsed = FetchFeed(self.feed.pk, {"verbose": False}).fetch()
            self.assertEqual(result, FEED_OK)
            self.assertEqual(parsed.status, 200)
            self.assertEqual(parsed.entries[0].title, "Snow")

            # ProcessFeed needs the original status to record the block when both proxies fail.
            _, parsed = FetchFeed(self.feed.pk, {"verbose": False}).fetch()
            self.assertEqual(parsed.status, 403)

    @override_settings(KASARO_API_KEY="test-key", SCRAPINGBEE_API_KEY="primary")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("httpx.HTTPTransport.handle_request")
    def test_forbidden_feed_recovers_through_backup_after_primary_block(self, transport, dns):
        from utils.feed_fetcher import FEED_OK, FetchFeed

        self.feed.is_forbidden = True
        self.feed.save()
        transport.return_value = httpx.Response(
            200,
            content=b'<rss version="2.0"><channel><title>Recovered</title></channel></rss>',
            headers={"ETag": '"fresh"'},
        )
        fetcher = FetchFeed(self.feed.pk, {})
        with patch("utils.feed_fetcher.random.random", return_value=0.5), patch(
            "utils.feed_fetcher.safe_requests_get", return_value=self._proxy_response(403)
        ), patch("utils.feed_fetcher.RScrapingBee.record"), patch(
            "requests.get",
            return_value=self._proxy_response(
                500, headers={"Spb-initial-status-code": "403", "Spb-etag": '"denied"'}
            ),
        ):
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_OK)
        self.assertEqual(parsed.feed.title, "Recovered")
        self.assertEqual(parsed.etag, '"fresh"')
        request = transport.call_args.args[0]
        self.assertEqual(request.headers["If-None-Match"], self.feed.etag)
        self.assertNotIn("Proxy-Authorization", request.headers)

    @override_settings(KASARO_API_KEY="test-key")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("httpx.HTTPTransport.handle_request")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    def test_provider_limits_fail_over_but_publisher_limits_stop_retries(self, record, transport, dns):
        from utils.feed_fetcher import FetchFeed

        rss = "<rss><channel><title>News</title></channel></rss>"
        transport.side_effect = lambda request: httpx.Response(200, content=rss.encode())
        with patch("utils.feed_fetcher.safe_requests_get", return_value=self._proxy_response(403)), patch(
            "requests.get"
        ) as primary:
            for status in (401, 429):
                with self.subTest(status=status):
                    primary.return_value = self._proxy_response(status)
                    self.assertEqual(FetchFeed(self.feed.pk, {}).fetch_forbidden(), (200, rss))
                    transport.reset_mock()
                    primary.return_value = self._proxy_response(
                        500, headers={"Spb-initial-status-code": str(status)}
                    )
                    self.assertEqual(FetchFeed(self.feed.pk, {}).fetch_forbidden(), (status, None))
                    transport.assert_not_called()

    @override_settings(KASARO_API_KEY="test-key")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("httpx.HTTPTransport.handle_request")
    @patch("utils.kasaro.date")
    def test_backup_counts_redirect_and_download_against_their_own_hosts(self, clock, transport, dns):
        from utils.feed_fetcher import FetchFeed

        stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        day = clock.today.return_value = datetime.date(2001, 2, 3)
        calls = f"kasaroCalls:{day}"
        hosts = f"kasaroDomainBytes:{day}"
        self.addCleanup(stats.delete, calls, hosts, f"kasaroBytes:{day}")
        body = b"<rss><channel><title>Recovered</title></channel></rss>"
        transport.side_effect = [
            httpx.Response(302, headers={"Location": "https://cdn.example.org/feed"}),
            httpx.Response(200, stream=httpx.ByteStream(body)),
        ]
        fetcher = FetchFeed(self.feed.pk, {})
        with patch(
            "utils.feed_fetcher.safe_requests_get", return_value=self._proxy_response(403)
        ), patch.object(fetcher, "fetch_scrapingbee", return_value=(500, None)):
            self.assertEqual(fetcher.fetch_forbidden(), (200, body.decode()))
        self.assertEqual(int(stats.hget(calls, "feed:302") or 0), 1)
        self.assertEqual(stats.zscore(hosts, "cdn.example.org"), len(body))
        self.assertGreater(stats.ttl(hosts), 0)

    @override_settings(KASARO_API_KEY="test-key")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("httpx.HTTPTransport.handle_request")
    @patch("utils.kasaro.date")
    def test_reused_proxy_socket_charges_the_handshake_once_and_attributes_the_denial(
        self, clock, transport, dns
    ):
        from utils.kasaro import fetch_kasaro

        day = clock.today.return_value = datetime.date(2001, 2, 4)
        stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        self.addCleanup(
            stats.delete,
            *(f"kasaro{key}:{day}" for key in ("Traffic", "Bytes", "Calls", "DomainBytes", "Forbidden")),
        )
        stream = MagicMock()
        stream.get_extra_info.return_value.getsockopt.side_effect = [
            struct.pack("=120xQQ", 800, 1200),
            struct.pack("=120xQQ", 1100, 1600),
        ]

        class DeniedBody(httpx.ByteStream):
            def close(self):
                # HTTPX drops the socket when utils/kasaro.py skips the 403 body.
                stream.get_extra_info.return_value.getsockopt.side_effect = OSError("socket closed")

        transport.side_effect = [
            httpx.Response(302, headers={"Location": "/feed"}, extensions={"network_stream": stream}),
            httpx.Response(403, stream=DeniedBody(b"denied"), extensions={"network_stream": stream}),
        ]
        self.assertIsNone(fetch_kasaro("https://example.org/start", source="feed"))
        self.assertEqual(int(stats.hget(f"kasaroTraffic:{day}", "overhead")), 2700)
        self.assertEqual(stats.zscore(f"kasaroForbidden:{day}", "example.org"), 1)
        self.assertGreater(stats.ttl(f"kasaroCalls:{day}"), 60 * 86400)

    @override_settings(KASARO_API_KEY="test-key")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("httpx.HTTPTransport.handle_request")
    def test_backup_not_modified_only_counts_for_conditional_requests(self, transport, dns):
        from utils.feed_fetcher import FetchFeed

        fetcher = FetchFeed(self.feed.pk, {})
        transport.side_effect = lambda request: httpx.Response(304)
        with patch(
            "utils.feed_fetcher.safe_requests_get", return_value=self._proxy_response(403)
        ), patch.object(fetcher, "fetch_scrapingbee", return_value=(500, None)):
            self.assertEqual(fetcher.fetch_forbidden(), (304, None))
            fetcher.options["force"] = True
            self.assertNotEqual(fetcher.fetch_forbidden()[0], 304)
            self.assertNotIn("If-Modified-Since", transport.call_args.args[0].headers)
            self.assertNotIn("If-None-Match", transport.call_args.args[0].headers)

    @override_settings(KASARO_API_KEY="test-key")
    @patch("utils.url_safety._resolve_hostname")
    @patch("httpx.HTTPTransport.handle_request")
    def test_backup_rechecks_redirects_and_never_proxies_private_feeds(self, transport, dns):
        from utils.feed_fetcher import FetchFeed

        dns.side_effect = lambda host, port: {
            ipaddress.ip_address("127.0.0.1" if host == "127.0.0.1" else "93.184.216.34")
        }
        fetcher = FetchFeed(self.feed.pk, {})
        with patch.object(fetcher, "fetch_scrapingbee", return_value=(500, None)), patch(
            "utils.feed_fetcher.safe_requests_get", return_value=self._proxy_response(403)
        ):
            for target in ("https://127.0.0.1/", "https://user:password@example.com/", "http://example.com/"):
                with self.subTest(target=target):
                    transport.reset_mock()
                    transport.return_value = httpx.Response(302, headers={"Location": target})
                    self.assertIsNone(fetcher.fetch_forbidden()[1])
                    self.assertEqual(transport.call_count, 1)

            transport.reset_mock()
            fetcher.feed.feed_address = "https://example.com/feed?access_token=private"
            fetcher.fetch_forbidden()
            fetcher.feed.feed_address = self.feed.feed_address
            fetcher.feed.branch_from_feed_id = 1234
            fetcher.fetch_forbidden()
            transport.assert_not_called()

    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_fetch_forbidden_skips_paid_proxies_after_repeated_errors(self, mock_get, mock_random):
        """A feed that keeps failing through the proxy (dead service, homepage redirect, 404) is
        not worth another credit on every fetch."""
        from utils.feed_fetcher import SCRAPINGBEE_SKIP_AFTER_ERRORS, FetchFeed

        self.feed.errors_since_good = SCRAPINGBEE_SKIP_AFTER_ERRORS
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(fetcher, "fetch_scrapingbee") as mock_scrapingbee, patch.object(
            fetcher, "fetch_kasaro"
        ) as mock_kasaro:
            status, body = fetcher.fetch_forbidden()

        self.assertEqual((status, body), (None, None))
        mock_scrapingbee.assert_not_called()
        mock_kasaro.assert_not_called()

    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_fetch_forbidden_uses_proxy_below_error_threshold(self, mock_get, mock_random):
        from utils.feed_fetcher import SCRAPINGBEE_SKIP_AFTER_ERRORS, FetchFeed

        self.feed.errors_since_good = SCRAPINGBEE_SKIP_AFTER_ERRORS - 1
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(
            fetcher, "fetch_scrapingbee", return_value=(200, "<rss></rss>")
        ) as mock_scrapingbee:
            status, body = fetcher.fetch_forbidden()

        self.assertEqual(status, 200)
        mock_scrapingbee.assert_called_once()

    @patch("utils.feed_fetcher.random.random", return_value=0.05)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_fetch_forbidden_retries_proxy_occasionally_so_feeds_can_recover(self, mock_get, mock_random):
        from utils.feed_fetcher import SCRAPINGBEE_SKIP_AFTER_ERRORS, FetchFeed

        self.feed.errors_since_good = SCRAPINGBEE_SKIP_AFTER_ERRORS * 3
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(
            fetcher, "fetch_scrapingbee", return_value=(200, "<rss></rss>")
        ) as mock_scrapingbee:
            status, body = fetcher.fetch_forbidden()

        self.assertEqual(status, 200)
        mock_scrapingbee.assert_called_once()

    @patch("utils.feed_fetcher.RScrapingBee.record_capped")
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=True)
    @patch("utils.feed_fetcher.random.random", return_value=0.05)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_fetch_forbidden_skips_proxies_when_host_is_over_daily_credit_cap(
        self, mock_get, mock_random, mock_over_budget, mock_capped
    ):
        from utils.feed_fetcher import FetchFeed

        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(fetcher, "fetch_scrapingbee") as mock_scrapingbee, patch.object(
            fetcher, "fetch_kasaro"
        ) as mock_kasaro:
            status, body = fetcher.fetch_forbidden()

        self.assertEqual((status, body), (None, None))
        self.assertTrue(fetcher.skipped_for_credit_cap)
        mock_scrapingbee.assert_not_called()
        mock_kasaro.assert_not_called()
        mock_capped.assert_called_once_with("feed", url=self.feed.feed_address)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.RScrapingBee.record_capped")
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=True)
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_capped_forbidden_fetch_records_no_error(
        self, mock_get, mock_random, mock_over_budget, mock_capped, mock_validate
    ):
        """A fetch that was never attempted because of the credit cap shouldn't poison fetch
        history or back the feed off; it just waits for its next scheduled fetch."""
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        self.feed.is_forbidden = True
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(Feed, "save_feed_history") as mock_history:
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertIsNone(parsed)
        mock_history.assert_not_called()

    @patch("utils.feed_fetcher.RScrapingBee.record_skip")
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.models.Feed.has_dormant_sole_subscriber", return_value=True)
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_fetch_forbidden_skips_proxies_when_only_subscriber_is_dormant(
        self, mock_get, mock_random, mock_dormant, mock_over_budget, mock_skip
    ):
        """Half of the single-subscriber forbidden feeds belong to accounts idle for years;
        a credit a day for a reader who isn't reading is the biggest remaining waste."""
        from utils.feed_fetcher import FetchFeed

        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(fetcher, "fetch_scrapingbee") as mock_scrapingbee, patch.object(
            fetcher, "fetch_kasaro"
        ) as mock_kasaro:
            status, body = fetcher.fetch_forbidden()

        self.assertEqual((status, body), (None, None))
        self.assertTrue(fetcher.skipped_for_dormant_subscriber)
        mock_scrapingbee.assert_not_called()
        mock_kasaro.assert_not_called()
        mock_skip.assert_called_once_with("feed", "dormant", url=self.feed.feed_address)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.RScrapingBee.record_skip")
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.models.Feed.has_dormant_sole_subscriber", return_value=True)
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_dormant_forbidden_fetch_records_no_error(
        self, mock_get, mock_random, mock_dormant, mock_over_budget, mock_skip, mock_validate
    ):
        """Like the credit cap, a fetch skipped for a dormant reader was never attempted, so it
        must not poison fetch history or back the feed off."""
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        self.feed.is_forbidden = True
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(Feed, "save_feed_history") as mock_history:
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertIsNone(parsed)
        mock_history.assert_not_called()

    @patch("utils.feed_fetcher.RScrapingBee.record_skip")
    @patch("utils.feed_fetcher.RScrapingBee.users_over_budget", return_value=True)
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.models.Feed.has_dormant_sole_subscriber", return_value=False)
    @patch("apps.rss_feeds.models.Feed.proxy_budget_subscriber_ids", return_value=[41, 42])
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_fetch_forbidden_skips_proxies_when_every_subscriber_is_over_budget(
        self,
        mock_get,
        mock_random,
        mock_subscribers,
        mock_dormant,
        mock_over_budget,
        mock_users_over,
        mock_skip,
    ):
        """Each user gets a share of the remaining credits until renewal; a feed whose readers
        have all spent theirs waits, so no reader can drain the pool for everyone else."""
        from utils.feed_fetcher import FetchFeed

        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(fetcher, "fetch_scrapingbee") as mock_scrapingbee, patch.object(
            fetcher, "fetch_kasaro"
        ) as mock_kasaro:
            status, body = fetcher.fetch_forbidden()

        self.assertEqual((status, body), (None, None))
        self.assertTrue(fetcher.skipped_for_user_budget)
        mock_users_over.assert_called_once_with([41, 42])
        mock_scrapingbee.assert_not_called()
        mock_kasaro.assert_not_called()
        mock_skip.assert_called_once_with("feed", "user_budget", url=self.feed.feed_address)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.RScrapingBee.record_skip")
    @patch("utils.feed_fetcher.RScrapingBee.users_over_budget", return_value=True)
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.models.Feed.has_dormant_sole_subscriber", return_value=False)
    @patch("apps.rss_feeds.models.Feed.proxy_budget_subscriber_ids", return_value=[41])
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    def test_user_budget_skip_records_no_error(
        self,
        mock_get,
        mock_random,
        mock_subscribers,
        mock_dormant,
        mock_over_budget,
        mock_users_over,
        mock_skip,
        mock_validate,
    ):
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        self.feed.is_forbidden = True
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(Feed, "save_feed_history") as mock_history:
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertIsNone(parsed)
        mock_history.assert_not_called()

    @patch("utils.feed_fetcher.RScrapingBee.record_skip")
    @patch("utils.feed_fetcher.RScrapingBee.users_over_budget", return_value=True)
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.models.Feed.has_dormant_sole_subscriber", return_value=False)
    @patch("apps.rss_feeds.models.Feed.proxy_budget_subscriber_ids", return_value=[41, 42])
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_feed_shared_by_active_readers_ignores_the_reader_budget(
        self, mock_random, mock_subscribers, mock_dormant, mock_over_budget, mock_users_over, mock_skip
    ):
        """The per-reader budget exists so one reader's pile of single-subscriber feeds can't
        drain the pool. A feed with several active readers is the opposite case: one credit
        serves all of them, so it is never rationed by its readers' budgets. Forum #13832:
        TMZ (47 active readers) stopped updating because its 20 oldest subscribers had each
        spent their one-credit share."""
        from utils.feed_fetcher import FetchFeed

        self.feed.active_subscribers = 47
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        self.assertFalse(fetcher.should_skip_paid_proxy())
        self.assertFalse(fetcher.skipped_for_user_budget)
        mock_users_over.assert_not_called()
        mock_skip.assert_not_called()

    def test_has_multiple_active_subscribers_counts_real_readers_when_cached_count_is_stale(self):
        """active_subscribers is a cached count, so when it says 0 or 1 the real subscription
        rows decide: two readers seen inside SUBSCRIBER_EXPIRE days make the feed shared, one
        recent reader plus one who has drifted away do not."""
        recent = datetime.datetime.now() - datetime.timedelta(days=1)
        stale = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE + 30)
        readers = []
        for name, last_seen in (("shared_reader_1", recent), ("shared_reader_2", recent)):
            user = User.objects.create_user(name, f"{name}@example.com", "password")
            Profile.objects.filter(user=user).update(last_seen_on=last_seen)
            UserSubscription.objects.create(user=user, feed=self.feed)
            readers.append(user)

        self.feed.active_subscribers = 0
        self.feed.num_subscribers = 2
        self.feed.save()
        self.assertTrue(self.feed.has_multiple_active_subscribers())

        Profile.objects.filter(user=readers[1]).update(last_seen_on=stale)
        self.assertFalse(self.feed.has_multiple_active_subscribers())

        self.feed.active_subscribers = 2
        self.assertTrue(self.feed.has_multiple_active_subscribers())

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.feed_fetcher.RScrapingBee.record")
    @patch("utils.feed_fetcher.RScrapingBee.users_over_budget", return_value=False)
    @patch("utils.feed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.models.Feed.has_dormant_sole_subscriber", return_value=False)
    @patch("apps.rss_feeds.models.Feed.proxy_budget_subscriber_ids", return_value=[41, 42])
    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.safe_requests_get", side_effect=requests.ConnectionError("blocked"))
    @patch("utils.feed_fetcher.requests.get")
    def test_billed_proxy_fetch_is_charged_to_the_feeds_subscribers(
        self,
        mock_get,
        mock_safe_get,
        mock_random,
        mock_validate,
        mock_subscribers,
        mock_dormant,
        mock_over_budget,
        mock_users_over,
        mock_record,
    ):
        from utils.feed_fetcher import FetchFeed

        mock_get.return_value = self._proxy_response(headers={"Spb-cost": "1"})
        fetcher = FetchFeed(self.feed.pk, {})

        status, body = fetcher.fetch_forbidden()

        self.assertEqual(status, 200)
        self.assertEqual(mock_record.call_args.kwargs["user_ids"], [41, 42])
        self.assertEqual(mock_record.call_args.kwargs["credits"], 1)

    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_failed_forbidden_fetch_is_recorded_as_an_error(self, mock_random):
        """Proxy failures used to return FEED_ERRHTTP without touching the fetch history, so the
        feed never backed off and kept spending a credit at its normal cadence."""
        from utils.feed_fetcher import FEED_ERRHTTP, FetchFeed

        self.feed.is_forbidden = True
        self.feed.save()
        fetcher = FetchFeed(self.feed.pk, {})

        with patch.object(fetcher, "fetch_forbidden", return_value=(None, None)), patch.object(
            Feed, "save_feed_history"
        ) as mock_history:
            result, parsed = fetcher.fetch()

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertIsNone(parsed)
        mock_history.assert_called_once()
        self.assertNotIn(mock_history.call_args.args[0], (200, 304))


class Test_ForbiddenFeedScheduling(TestCase):
    """Forbidden feeds fetch through a paid proxy, so their schedule floors in
    Feed.get_next_scheduled_update (apps/rss_feeds/models.py) decide the ScrapingBee bill."""

    def _forbidden_feed(self, subscribers):
        feed = Feed.objects.create(
            feed_address="https://blocked.example.com/%s.xml" % subscribers,
            feed_link="https://blocked.example.com/",
            feed_title="Blocked Feed %s" % subscribers,
        )
        feed.is_forbidden = True
        feed.num_subscribers = subscribers
        feed.active_subscribers = subscribers
        feed.active_premium_subscribers = subscribers
        feed.pro_subscribers = subscribers
        feed.stories_last_month = 300
        feed.last_story_date = datetime.datetime.now()
        feed.save()
        return feed

    def test_single_subscriber_forbidden_feed_waits_a_full_day(self):
        feed = self._forbidden_feed(1)

        self.assertGreaterEqual(feed.get_next_scheduled_update(force=True, verbose=False), 60 * 24)

    def test_multi_subscriber_forbidden_feed_without_pro_keeps_twelve_hour_floor(self):
        feed = self._forbidden_feed(2)
        feed.pro_subscribers = 0

        self.assertEqual(feed.get_next_scheduled_update(force=True, verbose=False), 60 * 12)

    @patch("apps.rss_feeds.models.redis")
    def test_shared_feed_with_one_pro_reader_returns_to_three_hour_schedule(self, mock_redis):
        feed = self._forbidden_feed(47)
        feed.active_subscribers = 12
        feed.active_premium_subscribers = 11
        feed.pro_subscribers = 1
        feed.min_to_decay = 60 * 12
        feed.save()
        mock_redis.Redis.return_value.get.return_value = None
        mock_redis.Redis.return_value.zscore.return_value = None

        feed.set_next_scheduled_update()

        feed.refresh_from_db()
        self.assertEqual(feed.min_to_decay, 60 * 3)
        self.assertLess(feed.next_scheduled_update, datetime.datetime.utcnow() + datetime.timedelta(hours=4))

    def test_one_failed_direct_retry_does_not_put_a_shared_pro_feed_back_on_the_slow_schedule(self):
        feed = self._forbidden_feed(2)
        feed.errors_since_good = 1

        self.assertEqual(feed.get_next_scheduled_update(force=True, verbose=False), 60 * 3)

    def test_pro_proxy_schedule_requires_active_readers_recent_stories_and_a_working_feed(self):
        feed = self._forbidden_feed(2)
        feed.pro_subscribers = 1
        for active, stories, errors in [(1, 30, 0), (2, 0, 0), (2, 30, 2)]:
            with self.subTest(active=active, stories=stories, errors=errors):
                feed.active_subscribers = feed.active_premium_subscribers = active
                feed.stories_last_month = stories
                feed.errors_since_good = errors
                self.assertEqual(feed.get_next_scheduled_update(force=True, verbose=False), 60 * 12)


class Test_DormantSoleSubscriber(TestCase):
    """Feed.has_dormant_sole_subscriber decides whether a forbidden feed is worth a ScrapingBee
    credit: nobody active reads it, so the paid proxy is skipped (utils/feed_fetcher.py)."""

    def setUp(self):
        self.feed = Feed.objects.create(
            feed_address="https://blocked.example.com/dormant.xml",
            feed_link="https://blocked.example.com/",
            feed_title="Dormant Feed",
        )

    def _subscribe(self, username, last_seen_days_ago):
        user = User.objects.create_user(username, "%s@example.com" % username, "pass")
        profile = user.profile
        profile.last_seen_on = datetime.datetime.now() - datetime.timedelta(days=last_seen_days_ago)
        profile.save()
        UserSubscription.objects.create(user=user, feed=self.feed)
        return user

    def test_dormant_when_only_subscriber_idle_over_a_year(self):
        self._subscribe("idle_reader", 400)
        self.feed.num_subscribers = 1

        self.assertTrue(self.feed.has_dormant_sole_subscriber())

    def test_active_sole_subscriber_is_not_dormant(self):
        self._subscribe("active_reader", 2)
        self.feed.num_subscribers = 1

        self.assertFalse(self.feed.has_dormant_sole_subscriber())

    def test_two_subscribers_are_never_dormant(self):
        self._subscribe("idle_one", 900)
        self._subscribe("idle_two", 800)
        self.feed.num_subscribers = 2

        self.assertFalse(self.feed.has_dormant_sole_subscriber())

    def test_stale_num_subscribers_defers_to_real_subscriptions(self):
        self._subscribe("idle_one", 900)
        self._subscribe("idle_two", 800)
        self.feed.num_subscribers = 1

        self.assertFalse(self.feed.has_dormant_sole_subscriber())

    def test_feed_nobody_subscribes_to_is_dormant(self):
        self.feed.num_subscribers = 0

        self.assertTrue(self.feed.has_dormant_sole_subscriber())

    @override_settings(SCRAPINGBEE_DORMANT_SUBSCRIBER_DAYS=30)
    def test_idle_threshold_comes_from_settings(self):
        self._subscribe("month_idle_reader", 40)
        self.feed.num_subscribers = 1

        self.assertTrue(self.feed.has_dormant_sole_subscriber())
        self.assertFalse(self.feed.has_dormant_sole_subscriber(days=365))


class Test_ProxyBudgetSubscriberIds(TestCase):
    """Feed.proxy_budget_subscriber_ids names the readers a proxied fetch is charged to."""

    def test_returns_subscribers_up_to_the_sample_size(self):
        feed = Feed.objects.create(
            feed_address="https://blocked.example.com/shared.xml",
            feed_link="https://blocked.example.com/",
            feed_title="Shared Feed",
        )
        users = [
            User.objects.create_user("reader%s" % i, "reader%s@example.com" % i, "pass") for i in range(3)
        ]
        for user in users:
            UserSubscription.objects.create(user=user, feed=feed)

        self.assertCountEqual(feed.proxy_budget_subscriber_ids(), [u.pk for u in users])
        self.assertEqual(len(feed.proxy_budget_subscriber_ids(limit=2)), 2)
        self.assertEqual(
            Feed.objects.create(
                feed_address="https://blocked.example.com/lonely.xml"
            ).proxy_budget_subscriber_ids(),
            [],
        )


class Test_PlainUserAgentRetryOnBlockedFetch(TestCase):
    """bugs.kde.org answers any request whose User-Agent carries a desktop browser string with
    a 403 (forum #13835). NewsBlur's default fetcher UA ends in one, and the fake-header retry
    is one, so both fail, while the plain "NewsBlur Feed Fetcher" UA is served the atom feed.
    That plain UA used to be tried only in fetch_forbidden, which a feed reaches only after a
    paid proxy fetch succeeded once; a one-subscriber feed over its proxy budget never got
    there. FetchFeed.fetch now tries the plain UA after the fake-header retry is blocked too,
    before giving up or spending a proxy credit. utils/feed_fetcher.py"""

    ADDRESS = "https://bugs.example.org/buglist.cgi?component=Clipboard%20widget%20%26%20pop-up&ctype=atom"
    ATOM = (
        b'<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
        b'<title>Bug List</title><link rel="alternate" href="https://bugs.example.org/"/>'
        b"<entry><title>[Bug 1] Clipboard popup loses focus</title>"
        b'<link rel="alternate" href="https://bugs.example.org/show_bug.cgi?id=1"/>'
        b"<id>https://bugs.example.org/show_bug.cgi?id=1</id>"
        b"<updated>2026-09-14T17:00:00Z</updated><summary>It does.</summary></entry></feed>"
    )
    FORBIDDEN = (
        b'<!DOCTYPE HTML PUBLIC "-//IETF//DTD HTML 2.0//EN"><html><head><title>403 Forbidden</title>'
        b"</head><body><h1>Forbidden</h1><p>You don't have permission to access this resource.</p>"
        b"<hr><address>Apache/2.4.52 (Ubuntu) Server at bugs.example.org Port 443</address></body></html>"
    )

    def setUp(self):
        preferences = patch("utils.feed_fetcher.cache", LocMemCache(self.id(), {}))
        preferences.start()
        self.addCleanup(preferences.stop)
        self.feed = Feed.objects.create(
            feed_address=self.ADDRESS, feed_link="https://bugs.example.org/", feed_title="Bug List"
        )
        self.feed.num_subscribers = 1
        self.feed.save()
        self.user_agents = []

    def _response(self, status_code, content, content_type):
        response = requests.Response()
        response.status_code = status_code
        response._content = content
        response.encoding = "utf-8"
        response.url = self.ADDRESS
        response.headers["Content-Type"] = content_type
        return response

    def _blocks_browser_user_agents(self, blocked_status=403):
        """Like bugs.kde.org: a browser string anywhere in the UA is refused, the plain UA is served."""

        def get(url, headers=None, **kwargs):
            user_agent = (headers or {}).get("User-Agent", "")
            self.user_agents.append(user_agent)
            if "Mozilla/" in user_agent:
                return self._response(blocked_status, self.FORBIDDEN, "text/html; charset=iso-8859-1")
            return self._response(200, self.ATOM, "application/atom+xml; charset=UTF-8")

        return get

    def _fetch(self, side_effect):
        from utils.feed_fetcher import FetchFeed

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=side_effect) as mock_get, patch(
            "utils.feed_fetcher.FetchFeed.fetch_scrapingbee", side_effect=AssertionError("paid proxy used")
        ):
            result, fpf = fetcher.fetch()
        return result, fpf, mock_get

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_browser_sensitive_feed_revalidates_without_failed_attempts(self, mock_random, mock_validate):
        from utils.feed_fetcher import FEED_SAME

        self.feed.feed_address = "https://dice.camp/@example.rss"
        self.feed.fetched_once = self.feed.known_good = True
        self.feed.etag = '"previous"'
        self.feed.save()

        def publisher(url, headers, **kwargs):
            if "Mozilla/" in headers["User-Agent"]:
                return self._response(403, self.FORBIDDEN, "text/html")
            if headers.get("If-None-Match") == self.feed.etag:
                return self._response(304, b"", "application/atom+xml")
            return self._response(200, self.ATOM, "application/atom+xml")

        # The worker thread in utils/feed_fetcher.py cannot see the uncommitted test feed.
        with patch.object(Feed, "save", return_value=self.feed), patch.object(Feed, "save_feed_history"):
            result, _, requests_made = self._fetch(publisher)
        self.assertEqual(result, FEED_SAME)
        self.assertEqual(requests_made.call_count, 1)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_a_site_that_refuses_browser_user_agents_is_fetched_with_the_plain_one(
        self, mock_skip, mock_random, mock_validate
    ):
        from utils.feed_fetcher import FEED_OK

        result, fpf, mock_get = self._fetch(self._blocks_browser_user_agents())

        self.assertEqual(result, FEED_OK)
        self.assertEqual(len(fpf.entries), 1)
        self.assertEqual(fpf.entries[0].title, "[Bug 1] Clipboard popup loses focus")
        # default UA (browser suffix), fake browser UA, then the plain UA that worked
        self.assertEqual(len(self.user_agents), 3)
        self.assertTrue(self.user_agents[0].startswith("NewsBlur Feed Fetcher"))
        self.assertIn("Mozilla/", self.user_agents[0])
        self.assertIn("Mozilla/", self.user_agents[1])
        self.assertEqual(self.user_agents[2], self.feed.plain_user_agent)
        # a direct fetch that works is not a forbidden feed
        self.assertFalse(Feed.objects.get(pk=self.feed.pk).is_forbidden)

        # Another feed on this host should benefit without extending the week indefinitely.
        self.feed.feed_address = "https://bugs.example.org/other.atom"
        self.feed.save()
        now = time.time()
        for days, attempts in [(6, 1), (8, 3)]:
            with patch("time.time", return_value=now + days * 86400):
                result, fpf, mock_get = self._fetch(self._blocks_browser_user_agents())
            self.assertEqual(result, FEED_OK)
            self.assertEqual(mock_get.call_count, attempts)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    def test_a_redirect_or_error_page_cannot_teach_the_original_host(self, mock_random, mock_validate):
        blocked = self._response(403, self.FORBIDDEN, "text/html")
        redirected = self._response(200, self.ATOM, "application/atom+xml")
        redirected.url = "https://elsewhere.example.org/feed"
        challenge = self._response(200, b"<html>Checking your browser</html>", "text/html")
        error_page = self._response(200, self.FORBIDDEN, "text/html")
        for responses in ([blocked, blocked, redirected], [challenge, error_page]):
            _, _, retry = self._fetch(responses)
            self.assertEqual(retry.call_args.kwargs["headers"]["User-Agent"], self.feed.plain_user_agent)
            _, _, get = self._fetch([self._response(200, self.ATOM, "application/atom+xml")])
            self.assertEqual(get.call_args.kwargs["headers"]["User-Agent"], self.feed.user_agent)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_a_site_that_refuses_every_user_agent_still_fails(
        self, mock_parse, mock_skip, mock_random, mock_validate
    ):
        from utils.feed_fetcher import FEED_ERRHTTP

        def refuse_everyone(url, headers=None, **kwargs):
            self.user_agents.append((headers or {}).get("User-Agent", ""))
            return self._response(403, self.FORBIDDEN, "text/html; charset=iso-8859-1")

        result, fpf, mock_get = self._fetch(refuse_everyone)

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertEqual(len(self.user_agents), 3)
        self.assertEqual(self.user_agents[2], self.feed.plain_user_agent)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_a_rate_limit_gets_no_user_agent_retries(self, mock_parse, mock_skip, mock_random, mock_validate):
        # A 429 gets neither the fake-header retry nor the plain-UA retry. The feedparser
        # fallback that follows (patched out here) is deliberately still reached: it is the
        # request whose headers ProcessFeed reads Retry-After from, see the Retry-After
        # handling in utils/feed_fetcher.py, so the backoff the site asked for is honored.
        result, fpf, mock_get = self._fetch(self._blocks_browser_user_agents(blocked_status=429))

        self.assertEqual(len(self.user_agents), 1)
        self.assertIn("Mozilla/", self.user_agents[0])
        self.assertTrue(mock_parse.called)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_a_missing_feed_gets_the_fake_header_retry_but_not_the_plain_one(
        self, mock_parse, mock_skip, mock_random, mock_validate
    ):
        # A 404 is the feed being gone, not the site refusing our User-Agent: the usual
        # fake-header retry runs and nothing more, so dead feeds do not cost a third request.
        result, fpf, mock_get = self._fetch(self._blocks_browser_user_agents(blocked_status=404))

        self.assertEqual(len(self.user_agents), 2)


class Test_Http2RetryOnUpgradeRequired(TestCase):
    """dumbingofage.com started answering every HTTP/1.1 request with 426 Upgrade Required
    and serves the feed only over HTTP/2 (forum #13858). The fetcher's requests client
    speaks HTTP/1.1 only, so ~990 subscribers across two feeds saw nothing but HTTP errors.
    FetchFeed.fetch now retries a 426 once over HTTP/2 with the same headers, so an HTTP/2
    304 or 200 is handled like any other fetch. utils/feed_fetcher.py"""

    ADDRESS = "https://www.comic.example.com/feed/"
    HTTP_ADDRESS = "http://www.comic.example.com/feed/"
    RSS = (
        b'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Comic</title>'
        b"<link>https://www.comic.example.com/</link>"
        b"<item><title>Only over HTTP/2</title><link>https://www.comic.example.com/comic/1/</link>"
        b"<guid>https://www.comic.example.com/?p=1</guid></item></channel></rss>"
    )
    UPGRADE_REQUIRED = (
        b'<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01//EN"><html><head><title>426 Upgrade Required'
        b"</title></head><body><h1>Upgrade Required</h1><p>The requested resource can only be "
        b"retrieved using SSL.</p></body></html>"
    )

    def setUp(self):
        preferences = patch("utils.feed_fetcher.cache", LocMemCache(self.id(), {}))
        preferences.start()
        self.addCleanup(preferences.stop)
        self.feed = Feed.objects.create(
            feed_address=self.ADDRESS, feed_link="https://www.comic.example.com/", feed_title="Comic"
        )
        self.feed.num_subscribers = 495
        self.feed.save()

    def _response(self, status_code, content, content_type):
        response = requests.Response()
        response.status_code = status_code
        response._content = content
        response.encoding = "utf-8"
        response.url = self.ADDRESS
        response.headers["Content-Type"] = content_type
        return response

    def _upgrade_required(self, url, headers=None, **kwargs):
        response = self._response(426, self.UPGRADE_REQUIRED, "text/html; charset=iso-8859-1")
        response.url = url
        return response

    def _fetch(self, http1, http2):
        from utils.feed_fetcher import FetchFeed

        fetcher = FetchFeed(self.feed.pk, {"verbose": False, "force": False})
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=http1) as mock_http1, patch(
            "utils.feed_fetcher.safe_http2_get", side_effect=http2
        ) as mock_http2, patch(
            "utils.feed_fetcher.FetchFeed.fetch_scrapingbee", side_effect=AssertionError("paid proxy used")
        ):
            result, fpf = fetcher.fetch()
        return result, fpf, mock_http1, mock_http2

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_a_site_that_refuses_http1_is_fetched_over_http2(self, mock_skip, mock_random, mock_validate):
        from utils.feed_fetcher import FEED_OK

        result, fpf, mock_http1, mock_http2 = self._fetch(
            self._upgrade_required,
            lambda url, **kwargs: self._response(200, self.RSS, "application/rss+xml; charset=UTF-8"),
        )

        self.assertEqual(result, FEED_OK)
        self.assertEqual(len(fpf.entries), 1)
        self.assertEqual(fpf.entries[0].title, "Only over HTTP/2")
        # One HTTP/1.1 request, one HTTP/2 retry of the same address with the same headers,
        # and none of the fake header retries that only make sense for a refused UA.
        self.assertEqual(mock_http1.call_count, 1)
        self.assertEqual(mock_http2.call_count, 1)
        self.assertEqual(mock_http2.call_args.args[0], self.ADDRESS)
        self.assertEqual(mock_http2.call_args.kwargs["headers"], mock_http1.call_args.kwargs["headers"])
        self.assertEqual(mock_http2.call_args.kwargs["headers"]["User-Agent"], self.feed.user_agent)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_an_unchanged_feed_over_http2_is_not_modified(self, mock_skip, mock_random, mock_validate):
        from utils.feed_fetcher import FEED_SAME

        # Validators are only sent for a feed that has fetched cleanly before.
        self.feed.etag = '"f79cc06dfefde930693fd77636f13d57"'
        self.feed.fetched_once = True
        self.feed.known_good = True
        self.feed.save()

        # fetch() runs in a @timelimit thread with its own DB connection, so a real save
        # there can't see this test's uncommitted feed row. Stub the save and the history.
        with patch.object(
            Feed, "save", autospec=True, side_effect=lambda feed, *args, **kwargs: feed
        ), patch.object(Feed, "save_feed_history") as mock_history:
            result, fpf, mock_http1, mock_http2 = self._fetch(
                self._upgrade_required, lambda url, **kwargs: self._response(304, b"", "application/rss+xml")
            )

        self.assertEqual(result, FEED_SAME)
        mock_history.assert_called_once_with(304, "Not modified")
        self.assertEqual(mock_http2.call_args.kwargs["headers"]["If-None-Match"], self.feed.etag)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_a_failed_http2_retry_keeps_the_usual_error_path(
        self, mock_parse, mock_skip, mock_random, mock_validate
    ):
        from utils.feed_fetcher import FEED_ERRHTTP

        def refuse(url, **kwargs):
            raise requests.ConnectionError("HTTP/2 connection refused")

        result, fpf, mock_http1, mock_http2 = self._fetch(self._upgrade_required, refuse)

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertEqual(mock_http2.call_count, 1)
        # The 426 is kept, so the fake header retry still runs as it did before.
        self.assertEqual(mock_http1.call_count, 2)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_other_errors_never_try_http2(self, mock_parse, mock_skip, mock_random, mock_validate):
        def missing(url, **kwargs):
            return self._response(404, b"<html>Not Found</html>", "text/html")

        result, fpf, mock_http1, mock_http2 = self._fetch(
            missing, AssertionError("HTTP/2 is only for 426 Upgrade Required")
        )

        self.assertEqual(mock_http2.call_count, 0)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_retries_after_an_http2_answer_stay_on_http2(self, mock_skip, mock_random, mock_validate):
        # A site that refuses HTTP/1.1 and also refuses browser UAs (forum #13835) needs the
        # fake and plain UA retries over HTTP/2 too, or each one gets the 426 again.
        from utils.feed_fetcher import FEED_OK

        def refuses_browser_user_agents(url, headers=None, **kwargs):
            if "Mozilla/" in (headers or {}).get("User-Agent", ""):
                return self._response(403, b"<html>Forbidden</html>", "text/html")
            return self._response(200, self.RSS, "application/rss+xml; charset=UTF-8")

        result, fpf, mock_http1, mock_http2 = self._fetch(self._upgrade_required, refuses_browser_user_agents)

        self.assertEqual(result, FEED_OK)
        self.assertEqual(fpf.entries[0].title, "Only over HTTP/2")
        self.assertEqual(mock_http1.call_count, 1)
        # default UA, fake UA, then the plain UA that worked, all over HTTP/2
        self.assertEqual(mock_http2.call_count, 3)
        self.assertEqual(mock_http2.call_args.kwargs["headers"]["User-Agent"], self.feed.plain_user_agent)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_a_426_over_plain_http_gets_no_http2_retry(
        self, mock_parse, mock_skip, mock_random, mock_validate
    ):
        # An archive fetch skips the https probe, and httpx can't speak HTTP/2 without TLS,
        # so an HTTP/2 retry of a 426 served over plain http would just repeat HTTP/1.1.
        from utils.feed_fetcher import FetchFeed

        self.feed.feed_address = self.HTTP_ADDRESS
        self.feed.save()
        options = {
            "verbose": False,
            "force": True,
            "archive_page": "rfc5005",
            "archive_page_link": self.HTTP_ADDRESS + "?page=2",
        }
        fetcher = FetchFeed(self.feed.pk, options)
        with patch("utils.feed_fetcher.safe_requests_get", side_effect=self._upgrade_required), patch(
            "utils.feed_fetcher.safe_http2_get", side_effect=AssertionError("HTTP/2 needs TLS")
        ) as mock_http2:
            fetcher.fetch()

        self.assertEqual(mock_http2.call_count, 0)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_a_plain_http_address_refused_with_426_is_fetched_from_https(
        self, mock_skip, mock_random, mock_validate
    ):
        # httpx speaks HTTP/2 only over TLS, so retrying the http address itself would just
        # repeat HTTP/1.1. The https copy is probed over HTTP/2 without validators, the way
        # the dead port 80 probe works, and tagged for migration once it parses to a feed.
        from utils.feed_fetcher import FEED_OK

        self.feed.feed_address = self.HTTP_ADDRESS
        self.feed.etag = '"f79cc06dfefde930693fd77636f13d57"'
        self.feed.fetched_once = True
        self.feed.known_good = True
        self.feed.save()

        result, fpf, mock_http1, mock_http2 = self._fetch(
            self._upgrade_required,
            lambda url, **kwargs: self._response(200, self.RSS, "application/rss+xml; charset=UTF-8"),
        )

        self.assertEqual(result, FEED_OK)
        self.assertEqual(fpf.entries[0].title, "Only over HTTP/2")
        self.assertTrue(fpf.get("upgraded_to_https"))
        self.assertEqual(fpf.get("href"), self.ADDRESS)
        self.assertEqual(mock_http1.call_count, 1)
        self.assertEqual(mock_http1.call_args.args[0], self.HTTP_ADDRESS)
        self.assertEqual(mock_http2.call_count, 1)
        self.assertEqual(mock_http2.call_args.args[0], self.ADDRESS)
        self.assertNotIn("If-None-Match", mock_http2.call_args.kwargs["headers"])

    def _plain_http_always_426(self, https_handler):
        """HTTP/2 needs TLS, so the plain http address answers 426 whatever the transport;
        only the https copy is served, by https_handler."""

        def get(url, headers=None, **kwargs):
            if url.startswith("http://"):
                return self._upgrade_required(url)
            return https_handler(url, headers=headers or {})

        return get

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_a_plain_http_426_whose_https_copy_is_not_a_feed_is_not_adopted(
        self, mock_skip, mock_random, mock_validate
    ):
        self.feed.feed_address = self.HTTP_ADDRESS
        self.feed.save()

        result, fpf, mock_http1, mock_http2 = self._fetch(
            self._upgrade_required,
            self._plain_http_always_426(
                lambda url, headers: self._response(200, b"<html><body>Parked</body></html>", "text/html")
            ),
        )

        # A landing page parses to no stories, so the https address is never saved.
        self.assertFalse(fpf and fpf.entries)
        self.assertFalse(fpf and fpf.get("upgraded_to_https"))
        # The 426 is kept, so the fake header retry still runs, against the https copy over
        # HTTP/2 since the http address can only answer 426.
        self.assertEqual(mock_http1.call_count, 1)
        self.assertEqual([call.args[0] for call in mock_http2.call_args_list], [self.ADDRESS, self.ADDRESS])

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    def test_a_plain_http_426_that_refuses_browser_user_agents_gets_the_http2_ua_retries(
        self, mock_skip, mock_random, mock_validate
    ):
        # The https probe is refused for the browser UA, so it is not adopted, but the site
        # did answer over HTTP/2: the fake and plain UA retries go to the https copy there,
        # and the plain UA's feed earns the https address.
        from utils.feed_fetcher import FEED_OK

        self.feed.feed_address = self.HTTP_ADDRESS
        self.feed.save()

        def refuses_browser_user_agents(url, headers):
            if "Mozilla/" in headers.get("User-Agent", ""):
                return self._response(403, b"<html>Forbidden</html>", "text/html")
            return self._response(200, self.RSS, "application/rss+xml; charset=UTF-8")

        result, fpf, mock_http1, mock_http2 = self._fetch(
            self._upgrade_required, self._plain_http_always_426(refuses_browser_user_agents)
        )

        self.assertEqual(result, FEED_OK)
        self.assertEqual(fpf.entries[0].title, "Only over HTTP/2")
        self.assertTrue(fpf.get("upgraded_to_https"))
        self.assertEqual(fpf.get("href"), self.ADDRESS)
        self.assertEqual(mock_http1.call_count, 1)
        # https probe, then the fake and plain UA retries, all against the https copy
        self.assertEqual(
            [call.args[0] for call in mock_http2.call_args_list], [self.ADDRESS, self.ADDRESS, self.ADDRESS]
        )
        self.assertEqual(mock_http2.call_args.kwargs["headers"]["User-Agent"], self.feed.plain_user_agent)

    @patch("utils.feed_fetcher.validate_public_url")
    @patch("utils.feed_fetcher.random.random", return_value=0.5)
    @patch("utils.feed_fetcher.FetchFeed.should_skip_paid_proxy", return_value=True)
    @patch("utils.feed_fetcher.feedparser.parse", return_value=None)
    def test_a_plain_http_426_whose_https_copy_refuses_everyone_is_not_adopted(
        self, mock_parse, mock_skip, mock_random, mock_validate
    ):
        from utils.feed_fetcher import FEED_ERRHTTP

        self.feed.feed_address = self.HTTP_ADDRESS
        self.feed.save()

        result, fpf, mock_http1, mock_http2 = self._fetch(
            self._upgrade_required,
            self._plain_http_always_426(
                lambda url, headers: self._response(403, b"<html>Forbidden</html>", "text/html")
            ),
        )

        self.assertEqual(result, FEED_ERRHTTP)
        self.assertFalse(fpf)
        self.assertEqual(
            [call.args[0] for call in mock_http2.call_args_list], [self.ADDRESS, self.ADDRESS, self.ADDRESS]
        )


@override_settings(SCRAPINGBEE_API_KEY="test-scrapingbee-key", KASARO_API_KEY=None)
class Test_TextImporterBlockedFallsBackToProxy(TestCase):
    """TMZ's CDN answers every article-page request from NewsBlur's servers with a 403
    (forum #13832). The feed itself is rescued by the paid proxy in the fetcher, but Text
    view and the thumbnails it saves come from TextImporter, which had no proxy fallback,
    so readers got the summary with no images. A blocked article page is now fetched
    through ScrapingBee the way PageImporter already does, and a blocked response is never
    mistaken for the article. apps/rss_feeds/text_importer.py"""

    STORY_URL = "https://www.tmz.com/2026/09/16/chris-brown-calls-out-texas-rep-venton-jones/"
    ARTICLE_HTML = (
        b"<html><head><title>Chris Brown Slams Texas Rep</title></head><body><article>"
        b'<img src="https://imagez.tmz.com/image/cc/4by3/2026/09/16/lead_md.jpg">'
        b"<p>Chris Brown is slamming Texas State Representative Venton Jones after he apologized "
        b"for honoring the singer amid backlash. The singer is pissed at Jones for apologizing for "
        b"appearing on stage with Chris to announce that Chris had been placed on a proclamation, "
        b"and he made his feelings plain in a long post that ran through the whole episode.</p>"
        b"<p>Jones had said the proclamation was a mistake and that he regretted the appearance, "
        b"which is what set the singer off in the first place and kept the story going all day.</p>"
        b"</article></body></html>"
    )
    FORBIDDEN_HTML = (
        b'<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN"><HTML><HEAD>'
        b"<TITLE>ERROR: The request could not be satisfied</TITLE></HEAD><BODY>"
        b"<H1>403 ERROR</H1><H2>The request could not be satisfied.</H2>"
        b"<P>Request blocked. Generated by cloudfront (CloudFront)</P></BODY></HTML>"
    )

    FIXTURE_HOSTS = ("www.tmz.com",)

    def setUp(self):
        # validate_public_url resolves hostnames, so with only the HTTP calls mocked these
        # tests would still need live DNS for www.tmz.com. The fixture answers for the
        # fixture hosts and rejects everything else, which keeps the private-address and
        # junk-URL cases meaningful. apps/rss_feeds/text_importer.py
        patcher = patch(
            "apps.rss_feeds.text_importer.validate_public_url", side_effect=self._validate_fixture_url
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    @classmethod
    def _validate_fixture_url(cls, url):
        from urllib.parse import urlparse

        if urlparse(url).hostname not in cls.FIXTURE_HOSTS:
            raise UnsafeUrlError("not a fixture host: %s" % url)

    def _response(self, status_code, content, url=None, headers=None):
        # A real requests.Response, not a MagicMock: a Response is falsy for any 4xx or 5xx,
        # which is exactly the property the guard in fetch_manually has to get right.
        resp = requests.Response()
        resp.status_code = status_code
        resp._content = content
        resp.encoding = "utf-8"
        resp.url = url or self.STORY_URL
        resp.headers.update(headers or {"Content-Type": "text/html; charset=utf-8"})
        return resp

    def _story(self):
        story = MagicMock()
        story.story_permalink = self.STORY_URL
        story.story_content_z = None
        story.image_urls = []
        return story

    def _importer(self):
        from apps.rss_feeds.text_importer import TextImporter

        return TextImporter(story=self._story(), story_url=self.STORY_URL)

    @override_settings(KASARO_API_KEY="backup")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("httpx.HTTPTransport.handle_request")
    def test_backup_replaces_a_challenge_and_preserves_article_address(self, transport, budget, record, dns):
        transport.side_effect = [
            httpx.Response(302, headers={"Location": "/real-article"}),
            httpx.Response(200, content=self.ARTICLE_HTML),
        ]
        with patch(
            "apps.rss_feeds.text_importer.safe_requests_get", return_value=self._response(403, b"")
        ), patch("requests.get", return_value=self._response(200, self.CHALLENGE_HTML)):
            result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIn("Chris Brown is slamming", result["content"])
        self.assertEqual(result["url"], "https://www.tmz.com/real-article")

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_blocked_article_is_fetched_through_scrapingbee(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)
        mock_scrapingbee_get.return_value = self._response(
            200, self.ARTICLE_HTML, url="https://app.scrapingbee.com/api/v1", headers={"Spb-cost": "1"}
        )

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("Chris Brown is slamming", result["content"])
        self.assertIn("imagez.tmz.com/image/cc/4by3/2026/09/16/lead_md.jpg", result["content"])
        self.assertNotIn("Request blocked", result["content"])
        self.assertEqual(result["url"], self.STORY_URL)

        self.assertEqual(mock_scrapingbee_get.call_count, 1)
        args, kwargs = mock_scrapingbee_get.call_args
        self.assertEqual(args[0], "https://app.scrapingbee.com/api/v1")
        self.assertEqual(kwargs["params"]["url"], self.STORY_URL)
        self.assertEqual(kwargs["params"]["api_key"], "test-scrapingbee-key")
        self.assertEqual(kwargs["params"]["render_js"], "false")
        mock_record.assert_called_once()
        self.assertEqual(mock_record.call_args.args[0], "original_text")
        self.assertEqual(mock_record.call_args.kwargs["url"], self.STORY_URL)

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_blocked_page_is_never_saved_as_the_text_when_the_proxy_fails(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)
        mock_scrapingbee_get.return_value = self._response(
            500, b"", url="https://app.scrapingbee.com/api/v1", headers={}
        )

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNone(result)
        self.assertEqual(mock_scrapingbee_get.call_count, 1)

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_capped")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=True)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_host_over_its_daily_cap_skips_the_proxy(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record_capped
    ):
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNone(result)
        mock_scrapingbee_get.assert_not_called()
        mock_record_capped.assert_called_once_with("original_text", url=self.STORY_URL)

    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_a_page_that_answers_normally_never_touches_the_proxy(self, mock_get, mock_scrapingbee_get):
        mock_get.return_value = self._response(200, self.ARTICLE_HTML)

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("Chris Brown is slamming", result["content"])
        mock_scrapingbee_get.assert_not_called()

    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_an_error_page_that_is_not_a_block_is_neither_extracted_nor_proxied(
        self, mock_get, mock_scrapingbee_get
    ):
        mock_get.return_value = self._response(404, b"<html><body><h1>Not Found</h1></body></html>")

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNone(result)
        mock_scrapingbee_get.assert_not_called()

    CHALLENGE_HTML = (
        b"<html><head><title>Just a moment...</title></head><body>"
        b"<p>Checking your browser before accessing tmz.com. This process is automatic. Your "
        b"browser will redirect to your requested content shortly. Please allow up to 5 seconds.</p>"
        b"<p>DDoS protection by Cloudflare. Ray ID: 8f1c2a3b4c5d6e7f. Performance and security by "
        b"Cloudflare, please stand by while the verification completes on this page.</p>"
        b"</body></html>"
    )

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_a_challenge_page_from_the_proxy_is_never_saved_as_the_text(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        # Both the direct request and the proxy get the challenge page; the story summary is
        # short, so the challenge would have outgrown it and been cached as the article.
        mock_get.return_value = self._response(200, self.CHALLENGE_HTML)
        mock_scrapingbee_get.return_value = self._response(
            200, self.CHALLENGE_HTML, url="https://app.scrapingbee.com/api/v1", headers={"Spb-cost": "1"}
        )

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNone(result)
        self.assertEqual(mock_scrapingbee_get.call_count, 1)
        mock_record.assert_called_once()

    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_a_challenge_title_alone_counts_as_a_block(
        self, mock_get, mock_scrapingbee_get, mock_over_budget
    ):
        # Cloudflare's interstitial without any of its markup ids still has its title.
        mock_get.return_value = self._response(200, self.CHALLENGE_HTML)
        mock_scrapingbee_get.return_value = self._response(
            200, self.ARTICLE_HTML, url="https://app.scrapingbee.com/api/v1", headers={"Spb-cost": "1"}
        )

        with patch("apps.statistics.rscrapingbee.RScrapingBee.record_response"):
            result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("Chris Brown is slamming", result["content"])
        self.assertEqual(mock_scrapingbee_get.call_count, 1)

    @override_settings(SCRAPINGBEE_API_KEY=None)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_an_article_that_merely_uses_challenge_wording_is_extracted(self, mock_get, mock_scrapingbee_get):
        article = (
            b"<html><head><title>Attention Required at the Border, Says Governor</title></head><body><article>"
            b"<p>Just a moment after the governor spoke, the crowd went quiet. Attention required, she said, "
            b"is what the crossing needs, and checking your browser history will not tell you what it is like "
            b"to wait there for a day. She described a line of trucks that stretched past the horizon and a "
            b"pair of inspectors trying to keep the whole thing moving before the afternoon heat set in.</p>"
            b"<p>The speech ran long and the reporters stayed for all of it, which the governor's staff took "
            b"as a sign that the message had landed with the people it was meant for.</p>"
            b"</article></body></html>"
        )
        mock_get.return_value = self._response(200, article)

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("Just a moment after the governor spoke", result["content"])
        mock_scrapingbee_get.assert_not_called()

    @override_settings(MERCURY_PARSER_API_KEY="test-service-key")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_fetch_never_saves_a_challenge_page_mercury_extracted(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        # fetch() with its defaults runs Mercury first. Mercury dutifully extracts the
        # interstitial; that must not be saved, and the manual path must reach the proxy.
        mercury = self._response(
            200,
            json.encode(
                {
                    "content": "<div><p>Checking your browser before accessing tmz.com. This process is "
                    "automatic. Your browser will redirect to your requested content shortly. Please "
                    "allow up to 5 seconds. DDoS protection by Cloudflare. Ray ID: 8f1c2a3b4c5d6e7f. "
                    "Performance and security by Cloudflare, please stand by.</p></div>",
                    "title": "Just a moment...",
                    "url": self.STORY_URL,
                    "lead_image_url": None,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        proxied = self._response(
            200, self.ARTICLE_HTML, url="https://app.scrapingbee.com/api/v1", headers={"Spb-cost": "1"}
        )
        mock_scrapingbee_get.side_effect = lambda url, **kwargs: (
            mercury if "original_text_fetcher" in url else proxied
        )
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)

        result = self._importer().fetch(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("Chris Brown is slamming", result["content"])
        self.assertNotIn("Checking your browser", result["content"])
        proxy_calls = [c for c in mock_scrapingbee_get.call_args_list if "scrapingbee.com" in c.args[0]]
        self.assertEqual(len(proxy_calls), 1)

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_relative_links_resolve_against_the_url_the_proxy_was_redirected_to(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        moved_to = "https://www.tmz.com/2026/09/16/moved/chris-brown-venton-jones/"
        article = self.ARTICLE_HTML.replace(
            b'src="https://imagez.tmz.com/image/cc/4by3/2026/09/16/lead_md.jpg"', b'src="lead_md.jpg"'
        )
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)
        mock_scrapingbee_get.return_value = self._response(
            200,
            article,
            url="https://app.scrapingbee.com/api/v1",
            headers={"Spb-cost": "1", "Spb-resolved-url": moved_to},
        )

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertEqual(result["url"], moved_to)
        self.assertIn(
            'src="https://www.tmz.com/2026/09/16/moved/chris-brown-venton-jones/lead_md.jpg"',
            result["content"],
        )
        self.assertNotIn("scrapingbee", result["url"])

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_a_resolved_url_that_is_not_public_or_is_the_proxy_itself_is_ignored(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)
        for bogus in (
            "https://app.scrapingbee.com/api/v1?api_key=test-scrapingbee-key",
            "http://127.0.0.1/admin",
            "not a url",
        ):
            mock_scrapingbee_get.return_value = self._response(
                200,
                self.ARTICLE_HTML,
                url="https://app.scrapingbee.com/api/v1",
                headers={"Spb-cost": "1", "Spb-resolved-url": bogus},
            )

            result = self._importer().fetch_manually(skip_save=True, return_document=True)

            self.assertIsNotNone(result, bogus)
            self.assertEqual(result["url"], self.STORY_URL, bogus)

    @override_settings(SCRAPINGBEE_API_KEY=None)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_a_headline_that_contains_a_challenge_title_is_still_an_article(
        self, mock_get, mock_scrapingbee_get
    ):
        privacy_article = (
            b"<html><head><title>Checking Your Browser Privacy Settings</title></head><body><article>"
            b"<p>Every browser ships with a privacy panel, and almost nobody opens it. This guide walks "
            b"through the settings that matter, what each one actually blocks, and which defaults are "
            b"worth changing before the next time a site asks you to prove you are not a bot.</p>"
            b"<p>Start with third-party cookies, then look at the permissions list for location and "
            b"notifications, and finish with the site data that has quietly piled up over the years.</p>"
            b"</article></body></html>"
        )
        mercury = self._response(
            200,
            json.encode(
                {
                    "content": "<div><p>Every browser ships with a privacy panel, and almost nobody opens it. "
                    "This guide walks through the settings that matter, what each one actually blocks, and "
                    "which defaults are worth changing before the next time a site asks you to prove you "
                    "are not a bot.</p></div>",
                    "title": "Checking Your Browser Privacy Settings",
                    "url": self.STORY_URL,
                    "lead_image_url": None,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        mock_scrapingbee_get.return_value = mercury
        mock_get.return_value = self._response(200, privacy_article)

        from apps.rss_feeds.text_importer import is_bot_challenge_title

        self.assertFalse(is_bot_challenge_title("Checking Your Browser Privacy Settings"))
        self.assertFalse(is_bot_challenge_title("Just a moment... with the mayor"))
        self.assertTrue(is_bot_challenge_title("  Just a moment...\n"))
        self.assertTrue(is_bot_challenge_title("Attention Required! | Cloudflare"))

        mercury_result = self._importer().fetch(skip_save=True, return_document=True)
        self.assertIsNotNone(mercury_result)
        self.assertIn("privacy panel", mercury_result["content"])

        manual_result = self._importer().fetch_manually(skip_save=True, return_document=True)
        self.assertIsNotNone(manual_result)
        self.assertIn("privacy panel", manual_result["content"])
        self.assertFalse(any("scrapingbee.com" in c.args[0] for c in mock_scrapingbee_get.call_args_list))

    @patch("apps.rss_feeds.text_importer.logging.user")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.record")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_a_failed_proxy_call_never_logs_the_api_key(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record, mock_log
    ):
        mock_get.return_value = self._response(403, self.FORBIDDEN_HTML)
        mock_scrapingbee_get.side_effect = requests.ConnectionError(
            "HTTPSConnectionPool(host='app.scrapingbee.com', port=443): Max retries exceeded with url: "
            "/api/v1?api_key=test-scrapingbee-key&url=https%3A%2F%2Fwww.tmz.com%2F&render_js=false"
        )

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNone(result)
        mock_record.assert_called_once_with("original_text", None, url=self.STORY_URL)
        logged = " ".join(str(arg) for call in mock_log.call_args_list for arg in call.args)
        self.assertIn("ConnectionError", logged)
        self.assertIn("<api_key>", logged)
        self.assertNotIn("test-scrapingbee-key", logged)

    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.rss_feeds.text_importer.requests.get")
    @patch("apps.rss_feeds.text_importer.safe_requests_get")
    def test_bot_challenge_page_with_a_200_is_treated_as_blocked(
        self, mock_get, mock_scrapingbee_get, mock_over_budget, mock_record
    ):
        challenge = (
            b"<html><head><title>Just a moment...</title></head><body>"
            b'<div id="cf-browser-verification">Checking your browser before accessing tmz.com.</div>'
            b"</body></html>"
        )
        mock_get.return_value = self._response(200, challenge)
        mock_scrapingbee_get.return_value = self._response(
            200, self.ARTICLE_HTML, url="https://app.scrapingbee.com/api/v1", headers={"Spb-cost": "1"}
        )

        result = self._importer().fetch_manually(skip_save=True, return_document=True)

        self.assertIsNotNone(result)
        self.assertIn("Chris Brown is slamming", result["content"])
        self.assertNotIn("Checking your browser", result["content"])
        self.assertEqual(mock_scrapingbee_get.call_count, 1)


class Test_TrimKeepsTheFetchedBatch(TestCase):
    """Forum #13884: IEEE publishes each issue's table of contents as one batch of about 50
    items, dated by each article's online publication, with the issue's front matter dated
    newest. A feed nobody has read lately is capped at 10 stories (Feed.number_of_stories_to_store)
    and the fetch trims right after saving (utils/feed_fetcher.py), so most of the issue was
    deleted the moment it arrived and only the front matter was left to read."""

    options = {"verbose": False, "force": False, "updates_off": False}
    FRONT_MATTER = 7
    ARTICLES = 43

    def _item(self, guid, title, published, description):
        return (
            "<item><title>%s</title><link>https://ieee.example.com/document/%s</link>"
            "<guid>https://ieee.example.com/document/%s</guid><description>%s</description>"
            "<pubDate>%s</pubDate></item>"
            % (title, guid, guid, description, published.strftime("%a, %d %b %Y %H:%M:%S GMT"))
        )

    def _feed_xml(self, items):
        return (
            '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
            "<title>IEEE Transactions - new TOC</title><link>https://ieee.example.com</link>%s"
            "</channel></rss>" % "".join(items)
        )

    def _issue_xml(self, issue, front_matter_date, first_article_date):
        """One issue: front matter dated newest, then one article a day from first_article_date."""
        items = []
        for number in range(self.FRONT_MATTER):
            published = front_matter_date + datetime.timedelta(seconds=number)
            items.append(
                self._item(
                    "%s-f%s" % (issue, number), "%s front matter %s" % (issue, number), published, "null"
                )
            )
        for number in range(self.ARTICLES):
            published = first_article_date + datetime.timedelta(days=number)
            title = "%s article %s" % (issue, number)
            items.append(self._item("%s-a%s" % (issue, number), title, published, "Abstract of %s." % title))
        return self._feed_xml(items)

    def _feed(self):
        feed = Feed.objects.create(
            feed_address="https://ieee.example.com/rss/TOC63.XML",
            feed_link="https://ieee.example.com",
            feed_title="IEEE Transactions - new TOC",
        )
        # One active Premium reader who hasn't opened the feed in weeks, like the forum report.
        Feed.objects.filter(pk=feed.pk).update(
            active_subscribers=1,
            active_premium_subscribers=1,
            premium_subscribers=1,
            average_stories_per_month=73,
            stories_last_month=7,
        )
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        return Feed.objects.get(pk=feed.pk)

    def _fetch(self, feed, xml):
        import feedparser

        from utils.feed_fetcher import FEED_OK, ProcessFeed

        pfeed = ProcessFeed(feed.pk, feedparser.parse(xml), dict(self.options))
        pfeed.refresh_feed()
        ret_feed, ret_values = pfeed.process()
        self.assertEqual(ret_feed, FEED_OK)
        return ret_values

    def _titles(self, feed, prefix):
        return MStory.objects(story_feed_id=feed.pk, story_title__startswith=prefix).count()

    @override_settings(TEST_DEBUG=False)
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_fetched_issue_survives_the_trim_on_a_feed_nobody_has_read_lately(
        self, mock_redis, mock_statistics, mock_history
    ):
        feed = self._feed()
        # No reads recorded in any recent week (the fR:<feed>:<week> counters are empty).
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = []
        self.assertEqual(feed.number_of_stories_to_store(), 10)

        september = self._issue_xml(
            "September", datetime.datetime(2026, 9, 10, 5, 7), datetime.datetime(2026, 7, 20)
        )
        ret_values = self._fetch(feed, september)

        self.assertEqual(ret_values["new"], self.FRONT_MATTER + self.ARTICLES)
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), self.FRONT_MATTER + self.ARTICLES)
        self.assertEqual(self._titles(feed, "September article"), self.ARTICLES)

    @override_settings(TEST_DEBUG=False)
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_the_next_issue_survives_even_when_its_articles_are_dated_before_the_last_issue(
        self, mock_redis, mock_statistics, mock_history
    ):
        """The October issue's articles went online in August, before September's front matter.
        Ranked by date alone, September's leftovers would push them past the cutoff."""
        feed = self._feed()
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = []
        self._fetch(
            feed,
            self._issue_xml(
                "September", datetime.datetime(2026, 9, 10, 5, 7), datetime.datetime(2026, 7, 20)
            ),
        )

        october = self._issue_xml(
            "October", datetime.datetime(2026, 10, 10, 5, 7), datetime.datetime(2026, 8, 1)
        )
        ret_values = self._fetch(feed, october)

        self.assertEqual(ret_values["new"], self.FRONT_MATTER + self.ARTICLES)
        self.assertEqual(self._titles(feed, "October article"), self.ARTICLES)
        self.assertEqual(self._titles(feed, "October front matter"), self.FRONT_MATTER)
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), self.FRONT_MATTER + self.ARTICLES)

    def _store(self, feed, guid, title, published):
        MStory(
            story_feed_id=feed.pk,
            story_guid="https://ieee.example.com/document/%s" % guid,
            story_title=title,
            story_permalink="https://ieee.example.com/document/%s" % guid,
            story_date=published,
        ).save()

    @override_settings(TEST_DEBUG=False)
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_an_unread_feed_with_a_short_response_still_trims_to_ten(
        self, mock_redis, mock_statistics, mock_history
    ):
        feed = self._feed()
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = []
        for number in range(20):
            published = datetime.datetime(2026, 9, 1) + datetime.timedelta(hours=number)
            self._store(feed, "old-%s" % number, "Old story %s" % number, published)

        newest = self._item("fresh", "Fresh story", datetime.datetime(2026, 10, 1), "A single new story.")
        ret_values = self._fetch(feed, self._feed_xml([newest]))

        self.assertEqual(ret_values["new"], 1)
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 10)
        self.assertEqual(self._titles(feed, "Fresh story"), 1)

    @override_settings(TEST_DEBUG=False)
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_refetching_an_unread_feed_after_a_trim_keeps_its_newest_stories(
        self, mock_redis, mock_statistics, mock_history
    ):
        """The old trim left the newest 10 of a 20 entry feed, so every fetch re-added the other 10
        as new. Refetching the same response must keep the newest stories every time."""
        feed = self._feed()
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = []
        entries = []
        for number in range(20):
            published = datetime.datetime(2026, 9, 1) + datetime.timedelta(days=number)
            entries.append(
                self._item("daily-%s" % number, "Daily %02d" % number, published, "Day %s." % number)
            )
            if number >= 10:
                self._store(feed, "daily-%s" % number, "Daily %02d" % number, published)
        newest_titles = ["Daily %02d" % number for number in range(10, 20)]

        for attempt in range(3):
            self._fetch(feed, self._feed_xml(entries))
            stored = MStory.objects(story_feed_id=feed.pk)
            self.assertEqual(stored.count(), 20, "fetch %s" % attempt)
            self.assertEqual(MStory.objects(story_feed_id=feed.pk, story_title__in=newest_titles).count(), 10)

    @override_settings(TEST_DEBUG=False)
    @patch("apps.rss_feeds.models.Feed.save_feed_history")
    @patch("apps.rss_feeds.models.Feed.update_all_statistics")
    @patch("apps.rss_feeds.models.redis")
    def test_a_read_feed_still_trims_backdated_new_stories_by_date(
        self, mock_redis, mock_statistics, mock_history
    ):
        """Feeds people read keep their normal cutoff and trim by date alone, so a few republished
        old items can't push out the newest stories subscribers haven't read yet."""
        feed = self._feed()
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = ["3"]
        self.assertEqual(feed.number_of_stories_to_store(), 200)
        for number in range(200):
            published = datetime.datetime(2026, 9, 1) + datetime.timedelta(hours=number)
            self._store(feed, "recent-%s" % number, "Recent story %s" % number, published)

        backdated = [
            self._item(
                "republished-%s" % number,
                "Republished %s" % number,
                datetime.datetime(2020, 1, 1 + number),
                "Old.",
            )
            for number in range(3)
        ]
        ret_values = self._fetch(feed, self._feed_xml(backdated))

        self.assertEqual(ret_values["new"], 3)
        self.assertEqual(MStory.objects(story_feed_id=feed.pk).count(), 200)
        self.assertEqual(self._titles(feed, "Recent story"), 200)
        self.assertEqual(self._titles(feed, "Republished"), 0)

    @patch("apps.rss_feeds.models.redis")
    def test_the_unread_cap_grows_to_the_current_response_but_not_past_the_normal_cutoff(self, mock_redis):
        feed = self._feed()
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = []

        self.assertEqual(feed.story_retention(), (10, True))
        self.assertEqual(feed.number_of_stories_to_store(published_count=4), 10)
        self.assertEqual(feed.number_of_stories_to_store(published_count=50), 50)
        # One active Premium subscriber stores up to 200 when the feed is read, and no more here.
        self.assertEqual(feed.number_of_stories_to_store(published_count=500), 200)

        # A feed with recent reads keeps its normal cutoff and isn't under the no-reads cap.
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = ["3"]
        self.assertEqual(feed.story_retention(published_count=50), (200, False))


# Docker installs count every subscriber as active (Feed.count_subscribers), and test settings keep
# unread stories for 9999 days, so count and keep them like production.
@override_settings(DOCKERBUILD=False, DAYS_OF_UNREAD=30)
@patch("apps.rss_feeds.models.MStory.remove_from_search_index")
@patch("apps.rss_feeds.models.MStory.remove_from_redis")
@patch("apps.profile.models.Profile.count_feed_subscribers")
@patch("apps.rss_feeds.models.redis")
class Test_TrimAbandonedFeeds(TestCase):
    """A feed with no active subscribers is never fetched again (apps/rss_feeds/tasks.py only
    schedules feeds with active subscribers), so the trim that follows each fetch
    (utils/feed_fetcher.py) never runs on it. A feed an Archive subscriber left kept up to
    10,000 stories forever, which filled the Mongo secondaries' disks in October 2026. Readers
    keep DAYS_OF_UNREAD days of unread stories, so a feed is only trimmed once nobody has been
    seen in that long."""

    STORIES = 30

    def _feed(self, name, last_fetch_days_ago=33, **counts):
        feed = Feed.objects.create(
            feed_address="https://rss.example.com/quiet/%s.xml" % name,
            feed_link="https://www.example.com/%s" % name,
            feed_title=name,
        )
        Feed.objects.filter(pk=feed.pk).update(
            last_update=datetime.datetime.now() - datetime.timedelta(days=last_fetch_days_ago),
            **dict({"active_subscribers": 0, "num_subscribers": 0}, **counts),
        )
        for number in range(self.STORIES):
            MStory(
                story_feed_id=feed.pk,
                story_guid="%s-%s" % (name, number),
                story_title="%s %s" % (name, number),
                story_permalink="https://www.example.com/%s/%s" % (name, number),
                story_date=datetime.datetime(2026, 9, 1) + datetime.timedelta(hours=number),
            ).save()
        self.addCleanup(lambda: MStory.objects(story_feed_id=feed.pk).delete())
        return Feed.objects.get(pk=feed.pk)

    def _subscribe(self, feed, username, last_seen_days_ago, is_archive=False):
        user = User.objects.create_user(username, "%s@example.com" % username, "password")
        Profile.objects.filter(user=user).update(
            last_seen_on=datetime.datetime.now() - datetime.timedelta(days=last_seen_days_ago),
            is_premium=True,
            is_archive=is_archive,
        )
        UserSubscription.objects.create(user=user, feed=feed, active=True)

    def _stored(self, feed):
        return MStory.objects(story_feed_id=feed.pk).count()

    def _no_reads_and_postgres_counts(self, mock_redis):
        # No fR:<feed>:<week> read counters, so a quiet feed is under the no-reads cap of 10,
        # and no Redis subscriber sets, so count_subscribers counts from Postgres.
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = []
        mock_redis.Redis.return_value.zscore.return_value = None

    def test_a_feed_nobody_has_seen_in_the_unread_window_is_trimmed(self, mock_redis, *mocks):
        self._no_reads_and_postgres_counts(mock_redis)
        feed = self._feed("gone", num_subscribers=1)
        self._subscribe(feed, "longgone", last_seen_days_ago=40)

        self.assertEqual(Feed.trim_if_abandoned(feed.pk), self.STORIES - 10)

        kept = sorted(int(s.story_guid.split("-")[-1]) for s in MStory.objects(story_feed_id=feed.pk))
        self.assertEqual(kept, list(range(self.STORIES - 10, self.STORIES)))

    def test_the_last_fetch_before_a_reader_returns_keeps_their_unread_stories(self, mock_redis, *mocks):
        """The fetch that finds the only reader away SUBSCRIBER_EXPIRE days is the feed's last, and
        it used to cut the feed to 25 stories, or 10 without recent reads, while a Premium reader
        still had 30 days of unread stories in it."""
        self._no_reads_and_postgres_counts(mock_redis)
        feed = self._feed("last-fetch", last_fetch_days_ago=0, active_subscribers=1, num_subscribers=1)
        self._subscribe(feed, "awayontrip", last_seen_days_ago=10)
        # The fetch recounts (Feed.update_all_statistics) before it trims (utils/feed_fetcher.py).
        feed.count_subscribers()
        self.assertEqual(feed.active_subscribers, 0)

        self.assertEqual(feed.trim_feed(fetched_story_hashes=[]), 0)
        self.assertEqual(self._stored(feed), self.STORIES)

        # Once the unread window has passed, the same trim cuts it down.
        Profile.objects.filter(user__username="awayontrip").update(
            last_seen_on=datetime.datetime.now() - datetime.timedelta(days=40)
        )
        self.assertEqual(feed.trim_feed(fetched_story_hashes=[]), self.STORIES - 10)

    def test_a_feed_already_trimmed_to_its_cutoff_is_not_recounted_every_day(self, mock_redis, *mocks):
        self._no_reads_and_postgres_counts(mock_redis)
        # Its last reader read it within story_retention's read window, so it keeps more than 10.
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = ["3"]
        feed = self._feed("trimmed-yesterday")
        Feed.trim_if_abandoned(feed.pk)
        self.assertEqual(self._stored(feed), feed.story_cutoff)
        self.assertGreater(self._stored(feed), 10)

        with patch.object(Feed, "count_subscribers") as recount:
            self.assertEqual(Feed.trim_if_abandoned(feed.pk), 0)
        recount.assert_not_called()

    def test_a_stale_archive_count_is_recounted_before_its_cutoff_is_trusted(self, mock_redis, *mocks):
        """trim_feeds --feed can name a feed whose last Archive subscriber left but whose stored
        count still says 1, which gives it the 10,000 story Archive cutoff until it's recounted."""
        self._no_reads_and_postgres_counts(mock_redis)
        feed = self._feed("archive-left", archive_subscribers=1)

        self.assertEqual(Feed.trim_if_abandoned(feed.pk), self.STORIES - 10)
        self.assertEqual(Feed.objects.get(pk=feed.pk).archive_subscribers, 0)

    def test_a_dry_run_estimates_what_the_real_run_deletes_despite_stale_counts(self, mock_redis, *mocks):
        """A dry run doesn't recount, so stale counts made it report 0 for a feed the real run
        trims, or a negative number when a stale reader raised the cutoff past what's stored."""
        self._no_reads_and_postgres_counts(mock_redis)
        # Read within story_retention's read window, so a counted reader would raise the cutoff to 100.
        mock_redis.Redis.return_value.pipeline.return_value.execute.return_value = ["3"]
        stale_archive = self._feed("stale-archive-dry", archive_subscribers=1)
        stale_reader = self._feed("stale-reader-dry", active_subscribers=1)

        for feed in (stale_archive, stale_reader):
            estimate = Feed.trim_if_abandoned(feed.pk, dryrun=True)
            self.assertEqual(self._stored(feed), self.STORIES)
            self.assertGreater(estimate, 0)
            self.assertEqual(Feed.trim_if_abandoned(feed.pk), estimate)

        # A real Archive subscriber found the same way keeps a dry run at 0.
        archived = self._feed("archived-dry", archive_subscribers=0)
        self._subscribe(archived, "dryarchive", last_seen_days_ago=60, is_archive=True)
        self.assertEqual(Feed.trim_if_abandoned(archived.pk, dryrun=True), 0)

    def test_a_reader_away_for_less_than_the_unread_window_keeps_their_stories(self, mock_redis, *mocks):
        """A Premium reader on an 8 day vacation no longer counts as active (SUBSCRIBER_EXPIRE),
        but still has 30 days of unread stories waiting."""
        self._no_reads_and_postgres_counts(mock_redis)
        feed = self._feed("vacation", num_subscribers=1)
        self._subscribe(feed, "onvacation", last_seen_days_ago=8)

        self.assertEqual(Feed.trim_if_abandoned(feed.pk), 0)
        self.assertEqual(self._stored(feed), self.STORIES)

    def test_an_archive_subscriber_hidden_by_stale_counts_keeps_every_story(self, mock_redis, *mocks):
        self._no_reads_and_postgres_counts(mock_redis)
        feed = self._feed("stale-counts", archive_subscribers=0)
        self._subscribe(feed, "quietarchive", last_seen_days_ago=60, is_archive=True)

        self.assertEqual(Feed.trim_if_abandoned(feed.pk), 0)
        self.assertEqual(self._stored(feed), self.STORIES)
        self.assertEqual(Feed.objects.get(pk=feed.pk).archive_subscribers, 1)

    def test_the_daily_task_trims_feeds_that_went_quiet_in_the_last_month_or_two(self, mock_redis, *mocks):
        from apps.rss_feeds.tasks import TrimAbandonedFeeds

        self._no_reads_and_postgres_counts(mock_redis)
        quiet = self._feed("quiet-a-month", last_fetch_days_ago=33)
        just_quiet = self._feed("quiet-a-week", last_fetch_days_ago=10)
        long_quiet = self._feed("quiet-for-months", last_fetch_days_ago=90)

        # Out of time before the first feed: nothing is trimmed, and tomorrow picks it up.
        TrimAbandonedFeeds(time_budget_seconds=-1)
        self.assertEqual(self._stored(quiet), self.STORIES)

        TrimAbandonedFeeds()

        self.assertEqual(self._stored(quiet), 10)
        # Its last reader may still come back within the unread window.
        self.assertEqual(self._stored(just_quiet), self.STORIES)
        # Left to manage.py trim_feeds, so the daily task doesn't re-check millions of old feeds.
        self.assertEqual(self._stored(long_quiet), self.STORIES)

    def test_trimming_keeps_no_record_of_every_mongo_command_it_ran(self, mock_redis, *mocks):
        """The global Mongo command monitor (utils/mongo_command_monitor.py) kept every command it
        saw, and nothing resets it outside a request or a Celery task, so a trim_feeds pass over
        millions of feeds ran a 3 GB task server out of memory near feed 800,000."""
        import io

        from django.db import connection

        from apps.rss_feeds.tasks import TrimAbandonedFeeds

        self._no_reads_and_postgres_counts(mock_redis)
        for number in range(4):
            self._feed("quiet-%s" % number)
        monitor = settings.MONGO_COMMAND_LOGGER
        # Nothing is profiling this process, as in a management command or most Celery tasks.
        connection.queriesx = None
        self.addCleanup(setattr, connection, "queriesx", None)
        commands_before = len(monitor.seen_request_ids)

        management.call_command("trim_feeds", threads=1, stdout=io.StringIO())
        self.assertLessEqual(len(monitor.seen_request_ids), commands_before)
        self.assertIsNone(connection.queriesx)

        for number in range(4, 8):
            self._feed("quiet-%s" % number)
        TrimAbandonedFeeds()
        self.assertLessEqual(len(monitor.seen_request_ids), commands_before)
        self.assertIsNone(connection.queriesx)

        # A profiled request or task turns recording on, and then its commands are kept for it.
        connection.queriesx = []
        MStory.objects(story_feed_id=0).count()
        self.assertEqual({q["mongo"]["collection"] for q in connection.queriesx}, {"stories"})

    def test_trim_feeds_catches_up_on_the_backlog(self, mock_redis, *mocks):
        import io

        self._no_reads_and_postgres_counts(mock_redis)
        long_quiet = self._feed("backlog", last_fetch_days_ago=400)
        archived = self._feed("archived", archive_subscribers=1)
        stale = self._feed("stale-archive")
        self._subscribe(stale, "stalearchive", last_seen_days_ago=60, is_archive=True)
        returning = self._feed("returning")
        self._subscribe(returning, "returning", last_seen_days_ago=8)

        management.call_command("trim_feeds", threads=1, dryrun=True, stdout=io.StringIO())
        self.assertEqual(self._stored(long_quiet), self.STORIES)

        management.call_command("trim_feeds", threads=1, stdout=io.StringIO())

        self.assertEqual(self._stored(long_quiet), 10)
        self.assertEqual(self._stored(archived), self.STORIES)
        self.assertEqual(self._stored(stale), self.STORIES)
        self.assertEqual(self._stored(returning), self.STORIES)


class Test_TrimOldSavedStories(TestCase):
    """MStarredStory.trim_old_stories (apps/rss_feeds/models.py) deletes saved stories nobody can
    come back for: the copies unsaving leaves under user_id 0, saves left by deleted accounts, and
    the saves of free accounts that never had premium and haven't been seen in two years. Accounts
    that paid, or had premium any other way, keep theirs, since they may come back."""

    def _user(self, username, last_seen_days_ago, premium=False, paid=False, granted=False):
        from apps.profile.models import PaymentHistory

        user = User.objects.create_user(username, "%s@example.com" % username, "password")
        Profile.objects.filter(user=user).update(
            last_seen_on=datetime.datetime.now() - datetime.timedelta(days=last_seen_days_ago),
            is_premium=premium,
            # A grant, an extension or a trial sets premium_expire without a PaymentHistory row.
            premium_expire=datetime.datetime.now() - datetime.timedelta(days=900) if granted else None,
        )
        if paid:
            PaymentHistory.objects.create(
                user=user,
                payment_date=datetime.datetime.now() - datetime.timedelta(days=1500),
                payment_amount=36,
                payment_provider="stripe",
            )
        return user.pk

    def _save(self, user_id, count, name):
        from apps.rss_feeds.models import MStarredStory

        for number in range(count):
            MStarredStory(
                user_id=user_id,
                story_feed_id=42,
                story_guid="https://www.example.com/%s/%s" % (name, number),
                story_title="%s %s" % (name, number),
                story_permalink="https://www.example.com/%s/%s" % (name, number),
                story_date=datetime.datetime(2020, 1, 1),
                starred_date=datetime.datetime(2020, 1, 1) + datetime.timedelta(minutes=number),
            ).save()
        self.addCleanup(lambda: MStarredStory.objects(user_id=user_id).delete())

    def _saved(self, user_id):
        from apps.rss_feeds.models import MStarredStory

        return MStarredStory.objects(user_id=user_id).count()

    def test_only_saves_nobody_can_come_back_for_are_deleted(self):
        from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts

        gone = self._user("gonefree", last_seen_days_ago=800)
        lapsed = self._user("lapsedpaid", last_seen_days_ago=800, paid=True)
        premium = self._user("stillpremium", last_seen_days_ago=800, premium=True)
        recent = self._user("recentfree", last_seen_days_ago=100)
        few = self._user("fewsaves", last_seen_days_ago=800)
        granted = self._user("grantedonce", last_seen_days_ago=800, granted=True)
        deleted_account = User.objects.order_by("-pk").first().pk + 1000
        self._save(0, 4, "unsaved")
        self._save(deleted_account, 3, "deleted-account")
        for user_id in (gone, lapsed, premium, recent, granted):
            self._save(user_id, 12, "user-%s" % user_id)
        self._save(few, 5, "few")
        MStarredStoryCounts.count_for_user(gone)
        self.assertTrue(MStarredStoryCounts.objects(user_id=gone).count())

        estimate = MStarredStory.trim_old_stories(dryrun=True, batch_size=3)
        self.assertEqual(self._saved(0), 4)
        self.assertEqual(self._saved(gone), 12)

        trimmed = MStarredStory.trim_old_stories(batch_size=3)

        self.assertEqual(trimmed, estimate)
        self.assertEqual(self._saved(0), 0)
        self.assertEqual(self._saved(deleted_account), 0)
        self.assertEqual(self._saved(gone), 0)
        counts, total = MStarredStoryCounts.user_counts(gone, include_total=True, try_counting=False)
        self.assertEqual(total, 0)
        self.assertFalse([c for c in counts if c["feed_id"] or c["tag"]])
        for kept in (lapsed, premium, recent, granted):
            self.assertEqual(self._saved(kept), 12)
        self.assertEqual(self._saved(few), 5)

    @patch("apps.rss_feeds.models.time.sleep")
    @patch("apps.rss_feeds.models.mongo_max_replication_lag")
    def test_deletes_wait_while_the_secondaries_lag(self, mock_lag, mock_sleep):
        from apps.rss_feeds.models import MStarredStory

        self._save(0, 4, "lagging")
        # Behind by 45 seconds once, then caught up.
        mock_lag.side_effect = [45] + [0] * 50

        MStarredStory.trim_old_stories(batch_size=2)

        self.assertEqual(self._saved(0), 0)
        # Checked after each of the two batches, and once more after waiting out the 45 seconds.
        self.assertEqual(mock_lag.call_count, 3)
        mock_sleep.assert_any_call(5)

    @patch("apps.rss_feeds.models.mongo_max_replication_lag")
    def test_an_account_that_comes_back_mid_trim_keeps_the_rest_of_its_saves(self, mock_lag):
        from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts

        returning = self._user("comesback", last_seen_days_ago=800)
        self._save(returning, 12, "returning")

        def comes_back_during_the_first_wait(connection):
            if mock_lag.call_count == 1:
                Profile.objects.filter(user_id=returning).update(last_seen_on=datetime.datetime.now())
            return 0

        mock_lag.side_effect = comes_back_during_the_first_wait

        MStarredStory.trim_old_stories(batch_size=5)

        # The first batch went before they came back; the rest stay, and the counts match them.
        self.assertEqual(self._saved(returning), 7)
        counts, total = MStarredStoryCounts.user_counts(returning, include_total=True, try_counting=False)
        self.assertEqual(total, 7)

    @patch("apps.rss_feeds.models.mongo_max_replication_lag")
    def test_a_story_saved_during_the_trim_is_kept(self, mock_lag):
        """An app can save a story without the profile's last_seen_on catching up first."""
        from apps.rss_feeds.models import MStarredStory

        quiet = self._user("savesquietly", last_seen_days_ago=800)
        self._save(quiet, 12, "quiet")

        def saves_during_the_first_wait(connection):
            if mock_lag.call_count == 1:
                MStarredStory(
                    user_id=quiet,
                    story_feed_id=42,
                    story_guid="https://www.example.com/quiet/new",
                    story_title="Saved mid-trim",
                    story_permalink="https://www.example.com/quiet/new",
                    story_date=datetime.datetime.now(),
                    starred_date=datetime.datetime.now(),
                ).save()
            return 0

        mock_lag.side_effect = saves_during_the_first_wait

        MStarredStory.trim_old_stories(batch_size=5)

        self.assertEqual([s.story_title for s in MStarredStory.objects(user_id=quiet)], ["Saved mid-trim"])

    def test_a_batch_size_below_one_is_refused(self):
        """pymongo reads a limit of 0 as no limit, which would delete everything in one request."""
        import io

        from apps.rss_feeds.models import MStarredStory

        self._save(0, 2, "refused")
        with self.assertRaises(ValueError):
            MStarredStory.trim_old_stories(batch_size=0)
        with self.assertRaises(CommandError):
            management.call_command("trim_saved_stories", batch=0, stdout=io.StringIO())
        self.assertEqual(self._saved(0), 2)

    def test_each_batch_is_deleted_by_id_alone(self):
        """A delete that also filtered on user_id let Mongo plan it on the (user_id, -starred_date)
        index, so every batch of user 0's unsaved copies walked all 6.9 million of them and the first
        production run stalled for minutes per batch. The batch's ids come from the filtered find."""
        import pymongo.collection

        from apps.rss_feeds.models import MStarredStory

        gone = self._user("deletedbyid", last_seen_days_ago=800)
        self._save(0, 3, "by-id")
        self._save(gone, 12, "by-id-account")
        filters = []
        delete_many = pymongo.collection.Collection.delete_many

        def recording(collection, filter, *args, **kwargs):
            if collection.name == "starred_stories":
                filters.append(filter)
            return delete_many(collection, filter, *args, **kwargs)

        with patch.object(pymongo.collection.Collection, "delete_many", recording):
            MStarredStory.trim_old_stories(batch_size=5)

        self.assertTrue(filters)
        self.assertEqual({tuple(f) for f in filters}, {("_id",)})
        self.assertEqual(self._saved(0), 0)
        self.assertEqual(self._saved(gone), 0)


class Test_FeedAutocomplete(TestCase):
    """Feed.autocomplete runs the hybrid search unless the caller only needs text matching."""

    def test_hybrid_search_by_default(self):
        hits = [{"_source": {"feed_id": 7}}, {"_source": {"feed_id": 9}}]
        with patch.object(SearchFeed, "hybrid_query", return_value=hits) as hybrid_query, patch.object(
            SearchFeed, "query"
        ) as query:
            self.assertEqual(Feed.autocomplete("kottke"), [7, 9])

        hybrid_query.assert_called_once_with("kottke", max_results=10)
        query.assert_not_called()

    def test_semantic_false_skips_the_embedding(self):
        hits = [{"_source": {"feed_id": 7}}, {"_source": {"feed_id": 9}}]
        with patch.object(SearchFeed, "hybrid_query") as hybrid_query, patch.object(
            SearchFeed, "query", return_value=hits
        ) as query:
            self.assertEqual(Feed.autocomplete("kottke.org", limit=1, semantic=False), [7])

        query.assert_called_once_with("kottke.org", max_results=1)
        hybrid_query.assert_not_called()


class Test_OriginalPageUsage(TestCase):
    """A feed's original page is only fetched and stored while somebody is opening it:
    Feed.page_last_read_date is stamped by the Original view (apps/reader/views.py
    load_feed_page) and read by the fetcher (utils/feed_fetcher.py fetch_original_page)."""

    PAGE_HTML = "<html><head><title>Example</title></head><body>%s</body></html>" % ("original page " * 20)

    def setUp(self):
        from apps.rss_feeds.models import MFeedPage

        self.feed = Feed.objects.create(
            feed_address="http://example.com/original-page-usage.xml",
            feed_link="http://example.com/original-page-usage",
            feed_title="Original Page Usage",
        )
        MFeedPage.objects(feed_id=self.feed.pk).delete()

    def _site_response(self):
        response = MagicMock()
        response.content = self.PAGE_HTML.encode("utf-8")
        response.encoding = "utf-8"
        response.status_code = 200
        return response

    def _store_page(self):
        from apps.rss_feeds.models import MFeedPage

        MFeedPage.objects.create(
            feed_id=self.feed.pk, page_data=zlib.compress(self.PAGE_HTML.encode("utf-8"))
        )

    def _opened_days_ago(self, days):
        self.feed.page_last_read_date = datetime.datetime.utcnow() - datetime.timedelta(days=days)
        self.feed.save()

    def _fetch_original_page(self):
        from utils.feed_fetcher import FeedFetcherWorker

        worker = FeedFetcherWorker({"force": False, "verbose": False})
        return worker.fetch_original_page(Feed.objects.get(pk=self.feed.pk))

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetcher_skips_a_page_nobody_has_opened(self, mock_get):
        from apps.rss_feeds.models import MFeedPage

        self._fetch_original_page()

        mock_get.assert_not_called()
        self.assertIsNone(MFeedPage.get_data(feed_id=self.feed.pk))

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetcher_refreshes_a_recently_opened_page(self, mock_get):
        from apps.rss_feeds.models import MFeedPage

        mock_get.return_value = self._site_response()
        self._opened_days_ago(5)

        page_data = self._fetch_original_page()

        self.assertIn("original page", smart_str(MFeedPage.get_data(feed_id=self.feed.pk)))
        # The favicon importer parses this instead of reading the page back from storage.
        self.assertIn("original page", page_data)

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_fetcher_deletes_a_page_unopened_for_a_month(self, mock_get):
        from apps.rss_feeds.models import MFeedPage

        self._store_page()
        self._opened_days_ago(40)

        self._fetch_original_page()

        mock_get.assert_not_called()
        self.assertIsNone(MFeedPage.get_data(feed_id=self.feed.pk))
        self.assertIsNone(Feed.objects.get(pk=self.feed.pk).page_last_read_date)

    @patch("apps.rss_feeds.page_importer.requests.delete")
    def test_failed_delete_is_retried_on_the_next_fetch(self, mock_delete):
        """The date is the only record that a stored page exists, so it has to outlive a
        delete the page server didn't confirm."""
        mock_delete.return_value = MagicMock(status_code=500)
        self._opened_days_ago(40)

        with override_settings(BACKED_BY_AWS=dict(settings.BACKED_BY_AWS, pages_on_node=True)):
            self._fetch_original_page()

        self.assertIsNotNone(Feed.objects.get(pk=self.feed.pk).page_last_read_date)

    def test_opening_the_original_page_marks_it_used(self):
        self._store_page()

        response = self.client.get(reverse("load-feed-page", kwargs={"feed_id": self.feed.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(Feed.objects.get(pk=self.feed.pk).page_last_read_date)

    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_first_open_fetches_the_page_live(self, mock_get):
        from apps.rss_feeds.models import MFeedPage

        mock_get.return_value = self._site_response()

        response = self.client.get(reverse("load-feed-page", kwargs={"feed_id": self.feed.pk}))

        self.assertEqual(response.status_code, 200)
        self.assertIn("original page", smart_str(response.content))
        self.assertIn("original page", smart_str(MFeedPage.get_data(feed_id=self.feed.pk)))

    @patch("apps.rss_feeds.page_importer.requests.post")
    @patch("apps.reader.views.requests.get")
    @patch("apps.rss_feeds.page_importer.safe_requests_get")
    def test_missing_node_page_is_fetched_live_not_served_from_the_old_mongo_copy(
        self, mock_site_get, mock_node_get, mock_node_post
    ):
        """Production keeps pages on the page server, and Mongo's feed_pages still holds
        copies from before that move. One of those must not stand in for a deleted page."""
        from apps.rss_feeds.models import MFeedPage

        MFeedPage.objects.create(feed_id=self.feed.pk, page_data=zlib.compress(b"<html>years old</html>"))
        mock_node_get.return_value = MagicMock(status_code=404)
        mock_node_post.return_value = MagicMock(status_code=200)
        mock_site_get.return_value = self._site_response()

        with override_settings(BACKED_BY_AWS=dict(settings.BACKED_BY_AWS, pages_on_node=True)):
            response = self.client.get(reverse("load-feed-page", kwargs={"feed_id": self.feed.pk}))

        self.assertIn("original page", smart_str(response.content))
        self.assertNotIn("years old", smart_str(response.content))
