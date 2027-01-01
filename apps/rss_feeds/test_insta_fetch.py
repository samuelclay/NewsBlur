"""Insta-fetch admission at the reader and Site Settings endpoints."""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import Client, RequestFactory, TestCase, override_settings
from django.utils import timezone

from apps.discover.models import PopularFeed
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from utils.insta_fetch import insta_fetch_denial

REDIS_CACHE = {
    "default": {**settings.CACHES["default"], "KEY_PREFIX": "test-insta-fetch-%s" % uuid.uuid4().hex},
}


@override_settings(
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "insta-fetch"}
    },
    DEBUG=False,
)
class Test_InstaFetch(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username="instant")
        self.user.profile.is_premium = True
        self.user.profile.is_premium_trial = False
        self.user.profile.save()
        self.feed = Feed.objects.create(feed_address="https://example.com/news", fetched_once=True)
        self.other = Feed.objects.create(feed_address="https://example.net/news", fetched_once=True)
        self.retry_url = "/rss_feeds/exception_retry"
        self.refresh_url = "/reader/refresh_feed/%s" % self.other.pk
        self.retry = {"feed_id": self.feed.pk, "reset_fetch": "true"}
        schedule = patch.object(Feed, "schedule_feed_fetch_immediately")
        self.schedule_feed_fetch_immediately = schedule.start()
        self.addCleanup(schedule.stop)
        update = patch.object(Feed, "update", autospec=True, side_effect=lambda feed, **kwargs: feed)
        self.update = update.start()
        self.addCleanup(update.stop)

    def test_anonymous_requests_cannot_trigger_a_fetch_or_change_feed_state(self):
        retry = self.client.post(self.retry_url, self.retry)
        refresh = self.client.get(self.refresh_url)
        self.update.assert_not_called()
        self.schedule_feed_fetch_immediately.assert_not_called()
        self.feed.refresh_from_db()
        self.assertTrue(self.feed.fetched_once)
        self.assertEqual((retry.status_code, refresh.status_code), (403, 403))

    def test_anonymous_calls_are_rejected_before_feed_lookup(self):
        self.assertEqual(self.client.get("/reader/refresh_feed/9999999").status_code, 403)
        self.assertEqual(self.client.post(self.retry_url).status_code, 403)

    def test_minute_limit_follows_the_reader_across_sessions_feeds_and_endpoints(self):
        self.client.force_login(self.user)
        second = Client()
        second.force_login(self.user)
        for _ in range(10):
            self.assertEqual(self.client.get(self.refresh_url).status_code, 200)
        refused = second.post(self.retry_url, self.retry)
        self.assertEqual(refused.status_code, 429)
        self.assertTrue(0 < int(refused["Retry-After"]) <= 60)
        self.assertEqual(self.update.call_count, 10)
        self.schedule_feed_fetch_immediately.assert_not_called()
        self.feed.refresh_from_db()
        self.assertTrue(self.feed.fetched_once)

    def test_hour_limit_outlasts_minute_window_and_refusals_do_not_extend_it(self):
        self.client.force_login(self.user)
        now = time.time()
        for offset in (0, 65):
            with patch("time.time", return_value=now + offset):
                for _ in range(10):
                    self.assertEqual(self.client.get(self.refresh_url).status_code, 200)
        with patch("time.time", return_value=now + 130):
            refused = self.client.get(self.refresh_url)
        self.assertEqual(refused.status_code, 429)
        self.assertEqual(int(refused["Retry-After"]), 3470)
        self.assertEqual(self.update.call_count, 20)
        with patch("time.time", return_value=now + 3601):
            self.assertEqual(self.client.get(self.refresh_url).status_code, 200)
        self.assertEqual(self.update.call_count, 21)

    def test_free_reader_can_refresh_manually_but_a_script_needs_premium(self):
        user = User.objects.create_user(username="manual")
        user.profile.is_premium = False
        user.profile.is_premium_trial = False
        user.profile.save()
        self.client.force_login(user)
        self.assertEqual(self.client.get(self.refresh_url, HTTP_USER_AGENT="Mozilla/5.0").status_code, 200)
        for agent in ["python-requests/2.32", "", "   "]:
            with self.subTest(agent=agent):
                response = self.client.get(self.refresh_url, HTTP_USER_AGENT=agent)
                self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.get(self.refresh_url).status_code, 403)
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get(self.refresh_url, HTTP_USER_AGENT="python-requests/2.32").status_code, 200
        )
        self.assertEqual(self.client.get(self.refresh_url, HTTP_USER_AGENT="curl/8.23.0").status_code, 200)
        self.assertEqual(self.update.call_count, 3)

    def create_trial(self):
        trial = User.objects.create_user(username="trial")
        trial.profile.is_premium = True
        trial.profile.is_premium_trial = True
        trial.profile.save()
        return trial

    def test_trial_can_use_the_reader_but_cannot_script_site_settings(self):
        self.client.force_login(self.create_trial())
        response = self.client.post(self.retry_url, self.retry, HTTP_USER_AGENT="curl/8.23.0")
        self.assertEqual(response.status_code, 403)
        self.schedule_feed_fetch_immediately.assert_not_called()
        self.update.assert_not_called()
        response = self.client.get(self.refresh_url, HTTP_USER_AGENT="NewsBlur Android app")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.update.call_count, 1)

    def test_secret_token_does_not_let_a_trial_account_automate(self):
        trial = self.create_trial()
        for user, expected in [(trial, 403), (self.user, 200)]:
            response = self.client.get(
                self.refresh_url, {"secret_token": user.profile.secret_token}, HTTP_USER_AGENT="Mozilla/5.0"
            )
            self.assertEqual(response.status_code, expected)
        self.assertEqual(self.update.call_count, 1)

    def cache_preview_story(self):
        story = MStory(
            story_feed_id=self.feed.pk,
            story_date=timezone.now(),
            story_title="Still available",
            story_guid="cached-preview",
            story_content="Cached preview",
            story_permalink="https://example.com/cached-preview",
        )
        with patch.object(MStory, "sync_redis"):
            return story.save()

    def test_manual_insta_fetch_can_complete_without_a_subscription(self):
        self.client.force_login(self.user)
        result = self.client.post(self.retry_url, {**self.retry, "reset_fetch": "false"}).json()
        self.assertEqual(result["code"], 1)
        self.assertIn("feeds", result)
        self.assertFalse(UserSubscription.objects.filter(user=self.user, feed=self.feed).exists())
        self.assertEqual(self.update.call_count, 1)

    def test_try_feed_only_spends_a_refresh_when_it_fetches(self):
        self.client.force_login(self.user)
        url = "/reader/feed/%s" % self.feed.pk
        self.assertEqual(self.client.get(url, {"insta_fetch": 1}).status_code, 200)
        self.update.assert_not_called()
        for _ in range(10):
            self.assertEqual(self.client.get(self.refresh_url).status_code, 200)
        Feed.objects.filter(pk=self.other.pk).update(fetched_once=False)
        empty = self.client.get("/reader/feed/%s" % self.other.pk, {"insta_fetch": 1})
        self.assertEqual(empty.status_code, 429)
        self.assertTrue(0 < int(empty["Retry-After"]) <= 60)
        Feed.objects.filter(pk=self.feed.pk).update(last_update=timezone.now() - timedelta(days=2))
        story = self.cache_preview_story()
        preview = self.client.get(url, {"insta_fetch": 1})
        self.assertEqual(preview.status_code, 200)
        data = preview.json()
        self.assertEqual(data["insta_fetch_status"], 429)
        self.assertEqual([s["story_title"] for s in data["stories"]], [story.story_title])
        self.assertFalse(data["not_yet_fetched"])
        self.assertEqual(self.client.get(self.refresh_url).status_code, 429)
        initial = self.client.get(url)
        self.assertEqual(initial.status_code, 200)
        self.assertTrue(initial.json()["not_yet_fetched"])
        self.assertEqual([s["story_title"] for s in initial.json()["stories"]], [story.story_title])
        self.assertEqual(self.update.call_count, 10)

    def test_unfetched_preview_stops_polling_on_refusal_without_changing_feed(self):
        self.client.force_login(self.create_trial())
        url = "/reader/feed/%s" % self.feed.pk
        Feed.objects.filter(pk=self.feed.pk).update(fetched_once=False, feed_title="Untitled")
        PopularFeed.objects.create(
            feed=self.feed, feed_url=self.feed.feed_address, feed_type="rss", title="News"
        )
        empty = self.client.get(url, {"insta_fetch": 1}, HTTP_USER_AGENT="curl/8.23.0")
        self.assertEqual(empty.status_code, 403)
        story = self.cache_preview_story()
        response = self.client.get(url, {"insta_fetch": 1}, HTTP_USER_AGENT="curl/8.23.0")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["insta_fetch_status"], 403)
        self.assertEqual([s["story_title"] for s in data["stories"]], [story.story_title])
        self.assertFalse(data["not_yet_fetched"])
        self.assertFalse(data["fetched_once"])
        self.feed.refresh_from_db()
        self.assertEqual(self.feed.feed_title, "Untitled")
        self.update.assert_not_called()

    def test_new_subscription_reports_background_fetch_progress_without_spending_an_insta_fetch(self):
        self.client.force_login(self.user)
        Feed.objects.filter(pk=self.feed.pk).update(fetched_once=False)
        UserSubscription.objects.create(user=self.user, feed=self.feed, active=True)
        url = "/reader/feed/%s" % self.feed.pk
        first = self.client.get(url).json()
        self.assertTrue(first.get("not_yet_fetched"))
        self.assertFalse(self.client.get(url, {"insta_fetch": 1}).json()["fetched_once"])
        for active, failed in [(False, False), (True, True)]:
            with self.subTest(active=active, failed=failed):
                Feed.objects.filter(pk=self.feed.pk).update(active=active, has_feed_exception=failed)
                stopped = self.client.get(url).json()
                self.assertFalse(stopped["not_yet_fetched"])
                self.assertFalse(stopped["fetched_once"])
        Feed.objects.filter(pk=self.feed.pk).update(active=True, has_feed_exception=False, fetched_once=True)
        completed = self.client.get(url).json()
        self.assertTrue(completed["fetched_once"])
        self.assertFalse(completed["not_yet_fetched"])
        self.update.assert_not_called()
        for _ in range(10):
            self.assertEqual(self.client.get(self.refresh_url).status_code, 200)

    def test_mobile_polls_share_one_attempt_and_report_completion(self):
        self.client.force_login(self.user)
        Feed.objects.filter(pk=self.other.pk).update(fetched_once=False)
        url = "/reader/feed/%s" % self.other.pk
        initial = self.client.get(self.refresh_url).json()
        self.assertTrue(initial["not_yet_fetched"])
        now = time.time()
        for offset in (2, 58):
            with patch("time.time", return_value=now + offset):
                response = self.client.get(url, {"insta_fetch": 1}).json()
                self.assertTrue(response["not_yet_fetched"])
                self.assertFalse(response["fetched_once"])
        Feed.objects.filter(pk=self.other.pk).update(fetched_once=True, last_update=timezone.now())
        complete = self.client.get(url).json()
        self.assertFalse(complete["not_yet_fetched"])
        self.assertTrue(complete["fetched_once"])
        self.assertEqual(self.update.call_count, 1)

    def test_pending_preview_does_not_block_another_reader_or_explicit_refresh(self):
        self.client.force_login(self.user)
        Feed.objects.filter(pk=self.other.pk).update(last_update=timezone.now() - timedelta(days=2))
        url = "/reader/feed/%s" % self.other.pk
        self.client.get(self.refresh_url)
        self.client.get(url, {"insta_fetch": 1})
        self.assertEqual(self.update.call_count, 1)
        other_reader = Client(HTTP_USER_AGENT="NewsBlur Android app")
        other_reader.force_login(self.create_trial())
        other_reader.get(url, {"insta_fetch": 1})
        self.assertEqual(self.update.call_count, 2)
        for _ in range(9):
            self.assertEqual(self.client.get(self.refresh_url).status_code, 200)
        self.assertEqual(self.client.get(self.refresh_url).status_code, 429)
        self.assertEqual(self.update.call_count, 11)
        with patch("time.time", return_value=time.time() + 61):
            self.assertEqual(self.client.get(url, {"insta_fetch": 1}).status_code, 200)
        self.assertEqual(self.update.call_count, 12)

    def test_parallel_burst_obeys_both_windows_on_redis(self):
        # apps/rss_feeds/test_insta_fetch.py uses a unique prefix in the shared test Redis.
        with override_settings(CACHES=REDIS_CACHE):
            redis = cache.client.get_client(write=True)
            key = cache.make_key("insta-fetch:%s" % self.user.pk)
            barrier = Barrier(16)

            def hit(_):
                req = RequestFactory().get(self.refresh_url)
                req.user = self.user
                barrier.wait(timeout=10)
                return insta_fetch_denial(req)

            try:
                with ThreadPoolExecutor(max_workers=16) as pool:
                    results = list(pool.map(hit, range(16)))
                self.assertEqual(results.count(None), 10)
                blocked = [r for r in results if r is not None]
                self.assertTrue(all(r.status_code == 429 for r in blocked))
                self.assertTrue(all(0 < int(r["Retry-After"]) <= 60 for r in blocked))
                # Earlier requests in the same hour must still count after the minute window passes.
                stamp = (redis.time()[0] - 600) * 1000
                redis.rpush(key, *([stamp] * 10))
                request = RequestFactory().get(self.refresh_url)
                request.user = self.user
                refused = insta_fetch_denial(request)
                self.assertEqual(refused.status_code, 429)
                self.assertTrue(60 < int(refused["Retry-After"]) <= 3000)
            finally:
                redis.delete(key)
