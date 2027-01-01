"""Tests for X API v2 pay-per-use budgeting, fetching, usage billing, and charging.

All network calls are mocked at requests.get and all Redis state lives in FakeRedis.
See utils/x_api.py, utils/twitter_fetcher.py, and apps/analyzer/ai_credits.py.
"""

import datetime
import threading
import time
from decimal import Decimal
from unittest.mock import MagicMock, patch

import feedparser
import requests
from django.contrib.auth.models import User
from django.db import OperationalError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.analyzer import ai_credits
from apps.analyzer.test_ai_credits import isolate_ai_credits
from apps.reader.models import UserSubscription, UserSubscriptionFolders
from apps.rss_feeds.fake_redis import FakeRedis
from apps.rss_feeds.models import Feed, MFetchHistory, MStory
from utils import domain_fetch_limiter
from utils.feed_fetcher import (
    FEED_ERRHTTP,
    FEED_OK,
    FEED_SAME,
    Dispatcher,
    FeedFetcherWorker,
    FetchFeed,
    ProcessFeed,
)
from utils.twitter_fetcher import (
    FEED_DAY_POSTS_KEY,
    FEED_LOCK_KEY,
    FEED_MAX_POSTS_PER_DAY,
    FIRST_FETCH_LIMIT,
    MAX_FETCH_MINUTES,
    MAX_RESULTS_PER_FETCH,
    MIN_FETCH_MINUTES,
    TwitterFetcher,
    _reserve_daily_posts,
    charge_x_feed_commit,
    commit_x_feed_state,
    extract_x_username,
    is_x_host,
    twitter_fetch_floor_minutes,
)
from utils.x_api import (
    DENIED_BUDGET,
    DENIED_CREDITS_EXHAUSTED,
    DENIED_RATE_LIMIT,
    ONE_OFF,
    SCHEDULED,
    XApiBudget,
    XApiClient,
)

BASE_X_SETTINGS = dict(
    DEBUG=False,
    ORIGINAL_DEBUG=False,
    X_API_BEARER_TOKEN="test_x_bearer_token",
    X_API_MONTHLY_BUDGET_CENTS=100,  # $1.00 = 1,000 mills
    X_API_BACKGROUND_SHARE=0.90,
    X_API_REQUESTS_PER_MINUTE=60,
    X_API_BACKGROUND_IN_DEBUG=False,
    X_API_FETCH_LEGACY_FEEDS=False,
    X_API_EXCLUDE_REPLIES_RETWEETS=True,
)


def _enable_usage_billing(user, stripe_id=None, limit=None):
    user.profile.is_usage_billing = True
    user.profile.stripe_id = stripe_id or ("cus_test_%s" % user.pk)
    user.profile.usage_billing_limit = limit
    user.profile.save()
    return user


def _make_response(status_code=200, body=None, headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {}
    if body is None:
        resp.json.side_effect = ValueError("No JSON")
    else:
        resp.json.return_value = body
    return resp


def _sample_user_body(user_id="42", username="samuelclay", name="Samuel Clay", protected=False):
    return {
        "data": {
            "id": user_id,
            "username": username,
            "name": name,
            "profile_image_url": "https://pbs.twimg.com/profile_images/42/avatar.jpg",
            "description": "Maker of NewsBlur",
            "protected": protected,
        }
    }


def _sample_tweet(tweet_id="1001", text="Hello NewsBlur", created_at="2026-12-06T12:00:00.000Z", **extra):
    payload = {
        "id": tweet_id,
        "text": text,
        "created_at": created_at,
        "public_metrics": {"like_count": 3, "retweet_count": 1},
    }
    payload.update(extra)
    return payload


@override_settings(**BASE_X_SETTINGS)
class Test_XApiBudgetAndClient(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        self.now = datetime.datetime(2026, 12, 6, 12, 0, 0)
        self.budget = XApiBudget(r=self.fake_redis, now=self.now)
        self.client_api = XApiClient(budget=self.budget)

    def test_scheduled_stops_at_background_share_while_one_off_uses_reserve(self):
        # When X_API_HARD_BUDGET_CAP is enabled, 1,000 mills total caps SCHEDULED at 900 and ONE_OFF at 1,000.
        with override_settings(X_API_HARD_BUDGET_CAP=True):
            r1 = self.budget.reserve(SCHEDULED, max_mills=900, max_posts=180)
            self.assertIsNotNone(r1)
            r_denied = self.budget.reserve(SCHEDULED, max_mills=5, max_posts=1)
            self.assertIsNone(r_denied)
            self.assertEqual(self.budget.usage()["mills"], 900)
            self.assertEqual(self.budget.usage()["requests"], 1)

            r2 = self.budget.reserve(ONE_OFF, max_mills=100, max_posts=20)
            self.assertIsNotNone(r2)
            self.assertIsNone(self.budget.reserve(ONE_OFF, max_mills=5, max_posts=1))
            self.assertEqual(self.budget.usage()["mills"], 1000)

    def test_soft_budget_allows_spend_and_emails_admins_once_per_milestone_and_on_402(self):
        # Default X_API_HARD_BUDGET_CAP=False keeps fetching past the $1.00 (1,000 mill) soft budget
        # and sends one admin email per $1.00 milestone crossed (1x, 2x, ...).
        with override_settings(X_API_MONTHLY_BUDGET_CENTS=100, X_API_HARD_BUDGET_CAP=False), patch(
            "django.core.mail.mail_admins"
        ) as mock_mail:
            # First call settles at 990 mills (under $1.00) -> no email.
            r1 = self.budget.reserve(SCHEDULED, max_mills=990, max_posts=198)
            self.assertIsNotNone(r1)
            self.budget.settle(SCHEDULED, r1, posts=198, users=0)
            mock_mail.assert_not_called()

            # Second call crosses $1.00 (1,010 mills) -> NOT blocked, emails once for $1 milestone.
            r2 = self.budget.reserve(SCHEDULED, max_mills=20, max_posts=4)
            self.assertIsNotNone(r2)
            self.budget.settle(SCHEDULED, r2, posts=4, users=0)
            self.assertEqual(mock_mail.call_count, 1)
            self.assertIn("$1", mock_mail.call_args.args[0])

            # Another call still in the $1..$1.99 band -> no duplicate email.
            r3 = self.budget.reserve(SCHEDULED, max_mills=500, max_posts=100)
            self.assertIsNotNone(r3)
            self.budget.settle(SCHEDULED, r3, posts=100, users=0)
            self.assertEqual(mock_mail.call_count, 1)

            # Crossing $2.00 (2,010 mills) -> emails once for $2 milestone.
            r4 = self.budget.reserve(SCHEDULED, max_mills=500, max_posts=100)
            self.assertIsNotNone(r4)
            self.budget.settle(SCHEDULED, r4, posts=100, users=0)
            self.assertEqual(mock_mail.call_count, 2)
            self.assertIn("$2", mock_mail.call_args.args[0])

            # HTTP 402 triggers throttled admin email once per hour.
            self.budget.mark_credits_exhausted()
            self.budget.mark_credits_exhausted()
            self.assertEqual(mock_mail.call_count, 3)
            self.assertIn("402", mock_mail.call_args.args[0])

    def test_reserve_settles_against_actual_resources_including_expansions(self):
        # 2 posts + 1 expanded tweet = 3 posts (15 mills); 1 expanded user = 10 mills; X bills each
        # media item returned like a post, so 1 photo = 5 mills.
        payload = {
            "data": [_sample_tweet("1"), _sample_tweet("2")],
            "includes": {
                "users": [{"id": "99", "username": "other"}],
                "tweets": [{"id": "50", "text": "quoted"}],
                "media": [{"media_key": "3_1", "type": "photo", "url": "https://pbs.twimg.com/a.jpg"}],
            },
        }
        with patch("utils.x_api.requests.get", return_value=_make_response(200, payload)):
            result = self.client_api.get_user_tweets("42", max_results=20, kind=SCHEDULED)

        self.assertTrue(result.ok)
        self.assertEqual((result.posts, result.users, result.media, result.cost_mills), (3, 1, 1, 30))
        usage = self.budget.usage()
        self.assertEqual((usage["mills"], usage["posts"], usage["users"], usage["media"]), (30, 3, 1, 1))
        self.assertEqual(self.budget.spend()["scheduled_media"], 1)

        # Empty since_id response settles to 0 mills.
        with patch(
            "utils.x_api.requests.get", return_value=_make_response(200, {"meta": {"result_count": 0}})
        ):
            empty = self.client_api.get_user_tweets("42", since_id="2", max_results=20, kind=SCHEDULED)
        self.assertTrue(empty.ok)
        self.assertEqual(empty.cost_mills, 0)
        self.assertEqual(self.budget.usage()["mills"], 30)

    def test_http_402_triggers_credits_exhausted_cooldown(self):
        error_body = {"title": "CreditsDepleted", "detail": "Insufficient credits"}
        with patch("utils.x_api.requests.get", return_value=_make_response(402, error_body)) as mock_get:
            first = self.client_api.get_user_by_username("samuelclay", kind=ONE_OFF)
            second = self.client_api.get_user_by_username("newsblur", kind=ONE_OFF)

        self.assertEqual(mock_get.call_count, 1)
        self.assertTrue(first.throttled)
        self.assertEqual(first.status, 402)
        self.assertEqual(self.budget.usage()["mills"], 0)
        self.assertEqual(second.denied, DENIED_CREDITS_EXHAUSTED)
        self.assertTrue(second.throttled)

    def test_background_disabled_in_debug_unless_profiling_saved_original_debug(self):
        with override_settings(DEBUG=True, ORIGINAL_DEBUG=True, X_API_BACKGROUND_IN_DEBUG=False):
            with patch("utils.x_api.requests.get") as mock_get:
                denied = self.client_api.get_user_by_username("samuelclay", kind=SCHEDULED)
            self.assertEqual(denied.denied, DENIED_BUDGET)
            mock_get.assert_not_called()

        with override_settings(DEBUG=True, ORIGINAL_DEBUG=False, X_API_BACKGROUND_IN_DEBUG=False):
            with patch("utils.x_api.requests.get", return_value=_make_response(200, _sample_user_body())):
                allowed = self.client_api.get_user_by_username("samuelclay", kind=SCHEDULED)
            self.assertTrue(allowed.ok)

    def test_minute_rate_limit_and_ambiguous_failures_preserve_budget(self):
        # ConnectTimeout never reached X, so the reservation is released.
        with patch("utils.x_api.requests.get", side_effect=requests.ConnectTimeout("connect")):
            failed_connect = self.client_api.get_user_tweets("42", max_results=10, kind=ONE_OFF)
        self.assertFalse(failed_connect.ok)
        self.assertFalse(failed_connect.ambiguous_billing)
        self.assertEqual(self.budget.usage()["mills"], 0)

        # ReadTimeout and unreadable HTTP 200 may have been billed; keep worst-case reservation.
        with patch("utils.x_api.requests.get", side_effect=requests.ReadTimeout("read")):
            failed_read = self.client_api.get_user_tweets("42", max_results=10, kind=ONE_OFF)
        self.assertFalse(failed_read.ok)
        self.assertTrue(failed_read.ambiguous_billing)
        self.assertEqual(self.budget.usage()["mills"], 50)

        with patch("utils.x_api.requests.get", return_value=_make_response(200, body=None)):
            bad_json = self.client_api.get_user_tweets("42", max_results=10, kind=ONE_OFF)
        self.assertFalse(bad_json.ok)
        self.assertTrue(bad_json.ambiguous_billing)
        self.assertEqual(self.budget.usage()["mills"], 100)

        with override_settings(X_API_REQUESTS_PER_MINUTE=1):
            with patch("utils.x_api.requests.get") as mock_get:
                throttled = self.client_api.get_user_by_username("samuelclay", kind=ONE_OFF)
        self.assertEqual(throttled.denied, DENIED_RATE_LIMIT)
        mock_get.assert_not_called()


@override_settings(**BASE_X_SETTINGS)
class Test_XUrlParsingAndDomainLimiter(TestCase):
    def test_url_parsing_accepts_user_profiles_and_rejects_non_profiles_and_lookalikes(self):
        self.assertEqual(extract_x_username("x.com/samuelclay"), "samuelclay")
        self.assertEqual(extract_x_username("https://twitter.com/SamuelClay/?s=21&t=abc"), "SamuelClay")
        self.assertEqual(extract_x_username("https://mobile.x.com/user_1/"), "user_1")

        for non_profile in (
            "https://x.com/home",
            "https://x.com/search?q=newsblur",
            "https://x.com/i/lists/12345",
            "https://twitter.com/samuelclay/status/999",
            "https://x.com/too_long_username_16",
            "https://user:pass@x.com/samuelclay",
            "https://x.com:8443/samuelclay",
            "webfeed:https://x.com/samuelclay",
            "https://openrss.org/x.com/samuelclay",
            "https://dropbox.com/samuelclay",
            "https://netflix.com/browse",
        ):
            self.assertIsNone(extract_x_username(non_profile), non_profile)

        self.assertTrue(is_x_host("https://x.com/i/lists/12345"))
        self.assertFalse(is_x_host("webfeed:https://x.com/samuelclay"))
        self.assertFalse(is_x_host("https://dropbox.com/foo"))
        self.assertFalse(is_x_host("https://openrss.org/x.com/samuelclay"))

    def test_domain_fetch_limiter_skips_x_hosts_but_limits_lookalikes(self):
        fake_redis = FakeRedis()
        with override_settings(DOMAIN_FETCHES_PER_MINUTE=1), patch(
            "utils.domain_fetch_limiter.redis.Redis", return_value=fake_redis
        ):
            self.assertEqual(domain_fetch_limiter.reserve_fetch_slot("https://x.com/a"), (True, 0))
            self.assertEqual(domain_fetch_limiter.reserve_fetch_slot("https://x.com/b"), (True, 0))
            self.assertEqual(domain_fetch_limiter.reserve_fetch_slot("https://twitter.com/c"), (True, 0))
            self.assertEqual(domain_fetch_limiter.reserve_fetch_slot("webfeed:https://x.com/a"), (True, 0))
            wf_allowed, wf_defer = domain_fetch_limiter.reserve_fetch_slot("webfeed:https://x.com/b")
            self.assertFalse(wf_allowed)
            self.assertGreater(wf_defer, 0)
            self.assertEqual(domain_fetch_limiter.reserve_fetch_slot("https://dropbox.com/a"), (True, 0))
            allowed, defer_sec = domain_fetch_limiter.reserve_fetch_slot("https://dropbox.com/b")
            self.assertFalse(allowed)
            self.assertGreater(defer_sec, 0)


@override_settings(**BASE_X_SETTINGS)
class Test_TwitterFetcherV2(TestCase):
    def setUp(self):
        isolate_ai_credits(self)
        self.fake_redis = FakeRedis()
        self.now = datetime.datetime(2026, 12, 6, 12, 0, 0)
        self.budget = XApiBudget(r=self.fake_redis, now=self.now)
        self.api_client = XApiClient(budget=self.budget)

        self.free_billed_user = _enable_usage_billing(
            User.objects.create_user(username="free_billed_x", password="pw")
        )

        self.archive_unbilled_user = User.objects.create_user(username="arch_unbilled_x", password="pw")
        self.archive_unbilled_user.profile.is_premium = True
        self.archive_unbilled_user.profile.is_archive = True
        self.archive_unbilled_user.profile.save()

        self.archive_billed_user = User.objects.create_user(username="arch_billed_x", password="pw")
        self.archive_billed_user.profile.is_premium = True
        self.archive_billed_user.profile.is_archive = True
        _enable_usage_billing(self.archive_billed_user)

    def _subscribe_billed(self, feed, user=None):
        return UserSubscription.objects.create(user=user or self.free_billed_user, feed=feed, active=True)

    def _make_fetcher(self, feed, options=None):
        return TwitterFetcher(feed, options=options, client=self.api_client, r=self.fake_redis)

    def test_fetch_requires_bearer_token_and_usage_billing(self):
        feed = Feed.objects.create(feed_address="https://x.com/samuelclay", fetched_once=False)
        self._subscribe_billed(feed)
        with override_settings(X_API_BEARER_TOKEN=None), patch("utils.x_api.requests.get") as mock_get:
            f = self._make_fetcher(feed)
            self.assertIsNone(f.fetch())
            self.assertEqual(f.http_error_status, 503)
            mock_get.assert_not_called()

        unbilled_feed = Feed.objects.create(
            feed_address="https://x.com/unbilledonly",
            archive_subscribers=1,
            pro_subscribers=1,
            fetched_once=False,
        )
        UserSubscription.objects.create(user=self.archive_unbilled_user, feed=unbilled_feed, active=True)
        with patch("utils.x_api.requests.get") as mock_get:
            f_unbilled = self._make_fetcher(unbilled_feed)
            self.assertIsNone(f_unbilled.fetch())
            self.assertEqual(f_unbilled.http_error_status, 403)

            # Anonymous (0) and unbilled Archive callers cannot force-fetch even a shared billed feed.
            f_anon = self._make_fetcher(feed, {"force": True, "requesting_user_id": 0})
            self.assertIsNone(f_anon.fetch())
            self.assertEqual(f_anon.http_error_status, 403)

            f_arch = self._make_fetcher(
                feed, {"force": True, "requesting_user_id": self.archive_unbilled_user.pk}
            )
            self.assertIsNone(f_arch.fetch())
            self.assertEqual(f_arch.http_error_status, 403)
            mock_get.assert_not_called()

        # Once the sole billed subscriber hits their monthly limit, scheduled fetches pause too.
        self.free_billed_user.profile.usage_billing_limit = Decimal("0.01")
        self.free_billed_user.profile.save()
        # New accounts start on a Premium trial, whose 10 included credits come first: 12 posts
        # run 2 cents past them, over the 1 cent limit.
        ai_credits.spend_x(self.free_billed_user.pk, feed.pk, posts=12, charge_id="cap-hit")
        with patch("utils.x_api.requests.get") as mock_get:
            f_capped = self._make_fetcher(feed)
            self.assertIsNone(f_capped.fetch())
            self.assertEqual(f_capped.http_error_status, 403)
            mock_get.assert_not_called()

    def test_dormant_legacy_feed_paused_until_refreshed_by_usage_billed_user(self):
        legacy = Feed.objects.create(
            feed_address="https://twitter.com/oldaccount", archive_subscribers=1, fetched_once=True
        )
        self.assertEqual(
            twitter_fetch_floor_minutes(legacy.feed_address, legacy.pk, r=self.fake_redis),
            MAX_FETCH_MINUTES,
        )

        # Scheduled background fetch stays paused with zero X API calls.
        with patch("utils.x_api.requests.get") as mock_get:
            fetcher = self._make_fetcher(legacy)
            self.assertIsNone(fetcher.fetch())
            self.assertEqual(fetcher.http_error_status, 403)
            mock_get.assert_not_called()

        # Unbilled Archive user cannot manually wake up the legacy feed.
        UserSubscription.objects.create(user=self.archive_unbilled_user, feed=legacy, active=True)
        with patch("utils.x_api.requests.get") as mock_get:
            denied = self._make_fetcher(
                legacy, {"reader_requested": True, "requesting_user_id": self.archive_unbilled_user.pk}
            )
            self.assertIsNone(denied.fetch())
            self.assertEqual(denied.http_error_status, 403)
            mock_get.assert_not_called()

        # Free user with usage billing (even with 3+ active X feeds — no per-user cap) wakes it
        # and unlocks scheduled polling.
        for handle in ("one", "two", "three"):
            extra = Feed.objects.create(feed_address="https://twitter.com/%s" % handle)
            self._subscribe_billed(extra)
        self._subscribe_billed(legacy)

        responses = [
            _make_response(200, _sample_user_body(username="oldaccount")),
            _make_response(200, {"data": [_sample_tweet("500")]}),
            _make_response(200, {"data": [_sample_tweet("501")]}),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses):
            woke = self._make_fetcher(
                legacy, {"reader_requested": True, "requesting_user_id": self.free_billed_user.pk}
            )
            self.assertIsNotNone(woke.fetch())
            scheduled = self._make_fetcher(legacy)
            self.assertIsNotNone(scheduled.fetch())

    def test_profile_cached_author_id_omitted_and_since_id_incremental(self):
        feed = Feed.objects.create(feed_address="https://x.com/samuelclay", fetched_once=False)
        self._subscribe_billed(feed)
        responses = [
            _make_response(200, _sample_user_body()),
            _make_response(200, {"data": [_sample_tweet("200"), _sample_tweet("150")]}),
            _make_response(200, {"data": [_sample_tweet("250")]}),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses) as mock_get:
            f1 = self._make_fetcher(feed)
            xml1 = f1.fetch()
            # Cursor stays uncommitted until stories are persisted.
            f1.commit_state()
            xml2 = self._make_fetcher(feed).fetch()

        self.assertIsNotNone(xml1)
        self.assertIsNotNone(xml2)
        self.assertEqual(mock_get.call_count, 3)

        first_timeline_params = mock_get.call_args_list[1].kwargs["params"]
        self.assertEqual(first_timeline_params["max_results"], FIRST_FETCH_LIMIT)
        self.assertEqual(first_timeline_params["exclude"], "replies,retweets")
        expansions = first_timeline_params["expansions"].split(",")
        # Neither author_id nor referenced_tweets.id.author_id may be in timeline expansions;
        # X returns the feed owner in includes.users on every non-quote poll when either is set.
        self.assertNotIn("author_id", first_timeline_params["expansions"])
        self.assertIn("referenced_tweets.id", expansions)
        self.assertIn("referenced_tweets.id.attachments.media_keys", expansions)
        self.assertIn("author_id", first_timeline_params["tweet.fields"].split(","))
        self.assertNotIn("user.fields", first_timeline_params)
        self.assertNotIn("since_id", first_timeline_params)
        self.assertEqual(
            self.budget.usage()["users"], 1
        )  # Only the initial profile lookup, 0 on timeline polls.

        second_timeline_params = mock_get.call_args_list[2].kwargs["params"]
        self.assertEqual(second_timeline_params["since_id"], "200")
        self.assertEqual(second_timeline_params["max_results"], MAX_RESULTS_PER_FETCH)

    @patch("utils.feed_fetcher.validate_public_url")
    def test_empty_since_id_poll_returns_feed_same_304_and_backs_off_pro_floor(self, _mock_validate):
        feed = Feed.objects.create(
            feed_address="https://x.com/quietuser",
            archive_subscribers=1,
            pro_subscribers=1,
            stories_last_month=10,
            fetched_once=False,
        )
        self._subscribe_billed(feed)
        responses = [
            _make_response(200, _sample_user_body(username="quietuser")),
            _make_response(200, {"data": [_sample_tweet("300")]}),
            _make_response(200, {"meta": {"result_count": 0}}),
        ]

        def _build_fetcher(target_feed, opts=None):
            return TwitterFetcher(target_feed, options=opts, client=self.api_client, r=self.fake_redis)

        with patch("utils.x_api.requests.get", side_effect=responses), patch(
            "utils.feed_fetcher.TwitterFetcher", side_effect=_build_fetcher
        ), patch.object(
            FetchFeed, "fetch_scrapingbee", side_effect=AssertionError("must not call ScrapingBee")
        ):
            f1 = self._make_fetcher(feed)
            self.assertIsNotNone(f1.fetch())
            f1.commit_state()
            self.assertEqual(
                twitter_fetch_floor_minutes(feed.feed_address, feed.pk, r=self.fake_redis),
                MIN_FETCH_MINUTES,
            )
            status, fpf = FetchFeed(feed.pk, {}).fetch()

        self.assertEqual(status, FEED_SAME)
        self.assertIsNone(fpf)
        # Empty since_id poll bills 0 credits.
        self.assertEqual(ai_credits.state(self.free_billed_user.profile)["x_used"], 0)
        with patch(
            "apps.rss_feeds.models.twitter_fetch_floor_minutes",
            side_effect=lambda addr, fid=None: twitter_fetch_floor_minutes(addr, fid, r=self.fake_redis),
        ):
            interval = feed.get_next_scheduled_update(force=True)
        # Quiet count incremented to 1 -> 240 min floor, overriding Pro boost (PRO_MINUTES_BETWEEN_FETCHES).
        self.assertGreaterEqual(interval, MIN_FETCH_MINUTES * 2)

    def test_since_id_recovers_from_stale_400_and_mstory_fallback(self):
        feed = Feed.objects.create(feed_address="https://x.com/mongo_fallback", fetched_once=False)
        self._subscribe_billed(feed)
        MStory.objects.create(
            story_feed_id=feed.pk,
            story_date=self.now,
            story_title="old",
            story_permalink="https://twitter.com/mongo_fallback/status/900",
            story_guid="tweet:900",
            story_hash="%s:abc" % feed.pk,
        )
        responses = [
            _make_response(200, _sample_user_body(username="mongo_fallback")),
            _make_response(400, {"detail": "Invalid 'since_id': too old"}),
            _make_response(200, {"data": [_sample_tweet("950")]}),
        ]
        with patch("utils.twitter_fetcher.utcnow", return_value=self.now), patch(
            "utils.x_api.requests.get", side_effect=responses
        ) as mock_get:
            fetcher = self._make_fetcher(feed)
            self.assertIsNone(fetcher.fetch())
            recovered_xml = self._make_fetcher(feed).fetch()

        self.assertEqual(fetcher.http_error_status, 400)
        self.assertEqual(mock_get.call_args_list[1].kwargs["params"]["since_id"], "900")
        self.assertNotIn("since_id", mock_get.call_args_list[2].kwargs["params"])
        self.assertEqual(mock_get.call_args_list[2].kwargs["params"]["max_results"], FIRST_FETCH_LIMIT)
        self.assertIsNotNone(recovered_xml)
        MStory.objects(story_feed_id=feed.pk).delete()

    def test_legacy_old_mstory_does_not_seed_since_id_or_paginate_backfill(self):
        legacy_feed = Feed.objects.create(
            feed_address="https://twitter.com/legacy_backfill", fetched_once=True
        )
        self._subscribe_billed(legacy_feed)
        self.addCleanup(lambda: MStory.objects(story_feed_id=legacy_feed.pk).delete())
        MStory.objects.create(
            story_feed_id=legacy_feed.pk,
            story_date=self.now - datetime.timedelta(days=31),
            story_title="2023 tweet",
            story_permalink="https://twitter.com/legacy_backfill/status/1642859411591888902",
            story_guid="tweet:1642859411591888902",
            story_hash="%s:legacy" % legacy_feed.pk,
        )
        legacy_responses = [
            _make_response(200, _sample_user_body(username="legacy_backfill")),
            _make_response(
                200,
                {
                    "data": [_sample_tweet("2130149762842435915")],
                    "meta": {"next_token": "older_page_tok"},
                },
            ),
            _make_response(200, {"data": [_sample_tweet("2100000000000000000")]}),
        ]
        with patch("utils.twitter_fetcher.utcnow", return_value=self.now), patch(
            "utils.x_api.requests.get", side_effect=legacy_responses
        ) as mock_get:
            fetcher = self._make_fetcher(legacy_feed, options={"reader_requested": True})
            xml = fetcher.fetch()

        self.assertIsNotNone(xml)
        self.assertEqual(mock_get.call_count, 2)
        timeline_params = mock_get.call_args_list[1].kwargs["params"]
        self.assertNotIn("since_id", timeline_params)
        self.assertEqual(timeline_params["max_results"], FIRST_FETCH_LIMIT)
        self.assertEqual(fetcher.pending_state_commit["since_id"], "2130149762842435915")
        self.assertTrue(fetcher.pending_state_commit.get("clear_pending"))
        self.assertNotIn("pending_next_token", fetcher.pending_state_commit)

        # A recent story (within 30 days) still recovers since_id after Redis eviction.
        recent_feed = Feed.objects.create(feed_address="https://x.com/recent_evicted", fetched_once=True)
        self._subscribe_billed(recent_feed)
        self.addCleanup(lambda: MStory.objects(story_feed_id=recent_feed.pk).delete())
        MStory.objects.create(
            story_feed_id=recent_feed.pk,
            story_date=self.now - datetime.timedelta(days=29),
            story_title="recent tweet",
            story_permalink="https://x.com/recent_evicted/status/2120000000000000000",
            story_guid="tweet:2120000000000000000",
            story_hash="%s:recent" % recent_feed.pk,
        )
        recent_responses = [
            _make_response(200, _sample_user_body(username="recent_evicted")),
            _make_response(200, {"data": [_sample_tweet("2130000000000000000")]}),
        ]
        with patch("utils.twitter_fetcher.utcnow", return_value=self.now), patch(
            "utils.x_api.requests.get", side_effect=recent_responses
        ) as mock_recent_get:
            recent_fetcher = self._make_fetcher(recent_feed, options={"reader_requested": True})
            self.assertIsNotNone(recent_fetcher.fetch())
        self.assertEqual(
            mock_recent_get.call_args_list[1].kwargs["params"]["since_id"], "2120000000000000000"
        )

    def test_archive_walk_skips_x_user_feeds(self):
        feed = Feed.objects.create(
            feed_address="https://twitter.com/legacy_arch_x",
            feed_link="https://twitter.com/legacy_arch_x",
            feed_title="legacy_arch_x on Twitter",
            archive_subscribers=1,
            archive_count=145,
        )
        with patch("apps.profile.tasks.FetchArchiveFeedsChunk.apply_async") as apply_async:
            feed.schedule_fetch_archive_feed()
        apply_async.assert_not_called()

        worker = FeedFetcherWorker(
            {"archive_page": 2, "single_threaded": True, "force": False, "verbose": False, "timeout": 10}
        )
        with patch.object(FetchFeed, "fetch") as mock_fetch, patch("utils.x_api.requests.get") as mock_get:
            worker.fetch_and_process_archive_pages(feed.pk)
        mock_fetch.assert_not_called()
        mock_get.assert_not_called()

    def test_200_with_errors_and_protected_user_avoid_timeline_call(self):
        missing = Feed.objects.create(feed_address="https://x.com/doesnotexist", fetched_once=False)
        self._subscribe_billed(missing)
        not_found_body = {
            "errors": [
                {
                    "title": "Not Found Error",
                    "detail": "Could not find user with username: [doesnotexist].",
                }
            ]
        }
        with patch("utils.x_api.requests.get", return_value=_make_response(200, not_found_body)):
            f_missing = self._make_fetcher(missing)
            self.assertIsNone(f_missing.fetch())
        self.assertEqual(f_missing.http_error_status, 404)
        self.assertEqual(self.budget.usage()["mills"], 0)

        locked = Feed.objects.create(feed_address="https://x.com/lockeduser", fetched_once=False)
        self._subscribe_billed(locked)
        with patch(
            "utils.x_api.requests.get",
            return_value=_make_response(200, _sample_user_body(username="lockeduser", protected=True)),
        ) as mock_get:
            f_locked = self._make_fetcher(locked)
            self.assertIsNone(f_locked.fetch())
            # Second fetch reads cached protected=True and makes zero HTTP calls.
            self.assertIsNone(self._make_fetcher(locked).fetch())
        self.assertEqual(f_locked.http_error_status, 403)
        self.assertEqual(mock_get.call_count, 1)
        self.assertEqual(ai_credits.state(self.free_billed_user.profile)["x_used"], 0)

    def test_daily_feed_post_cap_and_concurrent_lock_protect_feed(self):
        feed = Feed.objects.create(feed_address="https://x.com/noisy", fetched_once=False)
        self._subscribe_billed(feed)
        today = self.now.strftime("%Y%m%d")
        self.fake_redis.set("xapi:feed:%s" % feed.pk, '{"enabled": true, "since_id": "10"}')
        # Overlapping fetch reservation near the cap cannot exceed FEED_MAX_POSTS_PER_DAY.
        self.fake_redis.hset(
            FEED_DAY_POSTS_KEY % (feed.pk, today), mapping={"posts": FEED_MAX_POSTS_PER_DAY - 7}
        )
        self.assertEqual(_reserve_daily_posts(self.fake_redis, feed.pk, today, 20), 7)
        self.assertEqual(_reserve_daily_posts(self.fake_redis, feed.pk, today, 20), 0)

        with patch("utils.twitter_fetcher.utcnow", return_value=self.now), patch(
            "utils.x_api.requests.get"
        ) as mock_get:
            fetcher = self._make_fetcher(feed)
            self.assertIsNone(fetcher.fetch())
        self.assertTrue(fetcher.rate_limited)
        self.assertEqual(fetcher.http_error_status, 429)
        mock_get.assert_not_called()

        # Holding the per-feed lock skips cleanly without writing an error or calling X.
        self.fake_redis.set(FEED_LOCK_KEY % feed.pk, "other-worker", ex=60)
        with patch("utils.x_api.requests.get") as mock_get:
            locked_fetcher = self._make_fetcher(feed)
            self.assertIsNone(locked_fetcher.fetch())
        self.assertTrue(locked_fetcher.fetch_skipped)
        mock_get.assert_not_called()

        # Releasing a lock via a real-Redis-like eval uses atomic compare-and-delete.
        eval_redis = MagicMock()
        TwitterFetcher(feed, client=self.api_client, r=eval_redis)._release_feed_lock(feed.pk, "tok-1")
        eval_redis.eval.assert_called_once()
        self.assertEqual(eval_redis.eval.call_args.args[2:], (FEED_LOCK_KEY % feed.pk, "tok-1"))
        eval_redis.delete.assert_not_called()

    @patch("utils.feed_fetcher.validate_public_url")
    def test_cursor_and_billing_commit_only_after_process_feed_succeeds(self, _mock_validate):
        feed = Feed.objects.create(feed_address="https://x.com/deferred", fetched_once=False)
        self._subscribe_billed(feed)
        self.fake_redis.set("xapi:feed:%s" % feed.pk, '{"enabled": true, "since_id": "100"}')
        responses = [
            _make_response(200, _sample_user_body(username="deferred")),
            _make_response(200, {"data": [_sample_tweet("120")]}),
            _make_response(200, {"data": [_sample_tweet("120")]}),
            _make_response(200, {"data": [_sample_tweet("120")]}),
        ]

        def _build_fetcher(target_feed, opts=None):
            return TwitterFetcher(target_feed, options=opts, client=self.api_client, r=self.fake_redis)

        opts = {"force": False, "single_threaded": True, "verbose": False, "timeout": 10}
        with patch("utils.x_api.requests.get", side_effect=responses) as mock_get, patch(
            "utils.feed_fetcher.TwitterFetcher", side_effect=_build_fetcher
        ), patch(
            "utils.feed_fetcher.commit_x_feed_state",
            side_effect=lambda fid, p: commit_x_feed_state(fid, p, r=self.fake_redis),
        ):
            # First run: ProcessFeed deferred by write lock (FEED_SAME) -> cursor stays at 100, 0 charged.
            def _deferred_process(pfeed_self):
                pfeed_self.feed = feed
                pfeed_self.lease_lost = False
                return FEED_SAME, {"new": 0, "updated": 0, "same": 0, "error": 0}

            with patch.object(ProcessFeed, "process", autospec=True, side_effect=_deferred_process):
                disp = Dispatcher(dict(opts), 1)
                disp.add_jobs([[feed.pk]])
                disp.run_jobs()
            self.assertIn('"since_id": "100"', self.fake_redis.get("xapi:feed:%s" % feed.pk))
            self.assertEqual(ai_credits.state(self.free_billed_user.profile)["x_used"], 0)

            # Second run: partial Mongo write error (FEED_OK with error=1) -> cursor stays at 100, 0 charged.
            def _error_process(pfeed_self):
                pfeed_self.feed = feed
                pfeed_self.lease_lost = False
                return FEED_OK, {"new": 0, "updated": 0, "same": 0, "error": 1}

            with patch.object(ProcessFeed, "process", autospec=True, side_effect=_error_process):
                disp_err = Dispatcher(dict(opts), 1)
                disp_err.add_jobs([[feed.pk]])
                disp_err.run_jobs()
            self.assertIn('"since_id": "100"', self.fake_redis.get("xapi:feed:%s" % feed.pk))
            self.assertEqual(ai_credits.state(self.free_billed_user.profile)["x_used"], 0)

            # Retry sends since_id=100 again, and only the 1 delivered post (1 credit) is billed
            # once ProcessFeed returns clean FEED_OK.
            def _ok_process(pfeed_self):
                pfeed_self.feed = feed
                pfeed_self.lease_lost = False
                return FEED_OK, {"new": 0, "updated": 0, "same": 0, "error": 0, "new_story_hashes": []}

            with patch.object(ProcessFeed, "process", autospec=True, side_effect=_ok_process):
                disp2 = Dispatcher(dict(opts), 1)
                disp2.add_jobs([[feed.pk]])
                disp2.run_jobs()

        self.assertEqual(mock_get.call_args_list[2].kwargs["params"]["since_id"], "100")
        self.assertEqual(mock_get.call_args_list[3].kwargs["params"]["since_id"], "100")
        self.assertIn('"since_id": "120"', self.fake_redis.get("xapi:feed:%s" % feed.pk))
        self.assertEqual(ai_credits.state(self.free_billed_user.profile)["x_used"], 1)
        # A slower worker with stale expected cursor/token cannot overwrite pagination progress.
        self.assertFalse(
            commit_x_feed_state(
                feed.pk,
                {
                    "since_id": "110",
                    "pending_next_token": "stale_tok",
                    "expected_since_id": "100",
                    "expected_next_token": None,
                },
                r=self.fake_redis,
            )
        )
        self.assertNotIn("stale_tok", self.fake_redis.get("xapi:feed:%s" % feed.pk))
        self.assertIn('"since_id": "120"', self.fake_redis.get("xapi:feed:%s" % feed.pk))

        # An older empty timeline response must not erase a newer worker's pagination token.
        def _empty_after_concurrent_token(*args, **kwargs):
            self.fake_redis.set(
                "xapi:feed:%s" % feed.pk,
                '{"enabled": true, "since_id": "120", "pending_next_token": "newer_tok", "pending_since_id": "140"}',
            )
            return _make_response(200, {"meta": {"result_count": 0}})

        with patch("utils.x_api.requests.get", side_effect=_empty_after_concurrent_token):
            stale_empty = self._make_fetcher(feed)
            self.assertIsNone(stale_empty.fetch())
            self.assertTrue(stale_empty.not_modified)
        self.assertIn('"pending_next_token": "newer_tok"', self.fake_redis.get("xapi:feed:%s" % feed.pk))

    def test_shared_feed_charges_each_billed_subscriber_for_posts_and_media_but_not_lookups(self):
        feed = Feed.objects.create(
            feed_address="https://x.com/sharedx", feed_title="@sharedx on X", fetched_once=False
        )
        self._subscribe_billed(feed, self.free_billed_user)
        self._subscribe_billed(feed, self.archive_billed_user)
        UserSubscription.objects.create(user=self.archive_unbilled_user, feed=feed, active=True)
        caller_not_yet_sub = _enable_usage_billing(
            User.objects.create_user(username="caller_x", password="pw")
        )

        # 3 of the 10 posts have their own photo; a fourth names a photo X didn't return.
        tweets = [_sample_tweet(str(1000 + i)) for i in range(10)]
        for i, tweet in enumerate(tweets[:4]):
            tweet["attachments"] = {"media_keys": ["3_%s" % i]}
        photos = [
            {"media_key": "3_%s" % i, "type": "photo", "url": "https://pbs.twimg.com/media/%s.jpg" % i}
            for i in range(3)
        ]
        responses = [
            _make_response(200, _sample_user_body(username="sharedx")),
            _make_response(200, {"data": tweets, "includes": {"media": photos}}),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses):
            fetcher = self._make_fetcher(
                feed, {"reader_requested": True, "requesting_user_id": caller_not_yet_sub.pk}
            )
            self.assertIsNotNone(fetcher.fetch())
            pending = dict(fetcher.pending_state_commit)
            self.assertTrue(commit_x_feed_state(feed.pk, pending, r=self.fake_redis))
            charge_x_feed_commit(feed.pk, pending)
            # Replaying the exact same commit must not double-charge.
            charge_x_feed_commit(feed.pk, pending)

        # 7 plain posts * 1 + 3 photo posts * 2 = 13 credits ($0.13) per eligible user; the
        # profile lookup costs readers nothing.
        for user in (self.free_billed_user, self.archive_billed_user, caller_not_yet_sub):
            st = ai_credits.state(user.profile, include_x_feeds=True)
            self.assertEqual(st["x_used"], 13)
            self.assertEqual((st["x_feeds"]["posts"], st["x_feeds"]["media_posts"]), (10, 3))
            self.assertAlmostEqual(st["x_feeds"]["used_usd"], 0.13)
            self.assertEqual(len(st["x_feeds"]["feeds"]), 1)
            self.assertEqual(st["x_feeds"]["feeds"][0]["feed_id"], feed.pk)
            self.assertEqual(st["x_feeds"]["feeds"][0]["credits"], 13)
        # Unbilled legacy Archive subscriber is charged nothing.
        self.assertEqual(ai_credits.state(self.archive_unbilled_user.profile)["x_used"], 0)

        # A brand-new account with 0 posts costs nothing, though NewsBlur looks its profile up.
        empty_feed = Feed.objects.create(feed_address="https://x.com/noposts", fetched_once=False)
        self._subscribe_billed(empty_feed, self.free_billed_user)
        with patch(
            "utils.x_api.requests.get",
            side_effect=[
                _make_response(200, _sample_user_body(user_id="99", username="noposts")),
                _make_response(200, {"meta": {"result_count": 0}}),
            ],
        ):
            self.assertIsNotNone(self._make_fetcher(empty_feed).fetch())
        self.assertEqual(ai_credits.state(self.free_billed_user.profile)["x_used"], 13)

    def test_a_billing_dict_from_before_media_and_quote_prices_still_bills(self):
        """A fetch that ran on a worker with the code from before media and quoted posts were
        priced apart leaves posts and lookups only. Its posts bill at the plain price."""
        feed = Feed.objects.create(feed_address="https://x.com/oldbilling", fetched_once=False)
        self._subscribe_billed(feed)
        old_billing = {"posts": 3, "lookups": 1, "requesting_user_id": None, "charge_id": "old-worker"}
        charge_x_feed_commit(feed.pk, {"since_id": "130", "billing": old_billing})
        st = ai_credits.state(self.free_billed_user.profile)
        self.assertEqual(st["x_used"], 3)
        self.assertEqual(st["x_feeds"]["posts"], 3)

    def test_two_page_timeline_drains_and_resumes_across_daily_cap_without_drops(self):
        feed = Feed.objects.create(feed_address="https://x.com/busyuser", fetched_once=True)
        self._subscribe_billed(feed)
        # Seed since_id via MStory only so we also verify it stays pinned across mid-interval cap.
        MStory.objects.create(
            story_feed_id=feed.pk,
            story_date=self.now,
            story_title="seed",
            story_permalink="https://x.com/busyuser/status/100",
            story_guid="tweet:100",
            story_hash="%s:seed" % feed.pk,
        )
        self.fake_redis.set("xapi:feed:%s" % feed.pk, '{"enabled": true}')
        today = self.now.strftime("%Y%m%d")
        # Leave room for only 20 posts today so page 2 waits for the next day.
        self.fake_redis.hset(
            FEED_DAY_POSTS_KEY % (feed.pk, today), mapping={"posts": FEED_MAX_POSTS_PER_DAY - 20}
        )
        page1 = [_sample_tweet(str(i)) for i in range(125, 105, -1)]
        page2 = [_sample_tweet(str(i)) for i in range(105, 100, -1)]
        responses = [
            _make_response(200, _sample_user_body(username="busyuser")),
            _make_response(200, {"data": page1, "meta": {"next_token": "tok_page_2"}}),
            _make_response(200, {"data": page2, "meta": {"result_count": 5}}),
        ]
        tomorrow = self.now + datetime.timedelta(days=1)
        with patch("utils.x_api.requests.get", side_effect=responses) as mock_get:
            with patch("utils.twitter_fetcher.utcnow", return_value=self.now):
                f1 = self._make_fetcher(feed)
                xml1 = f1.fetch()
                f1.commit_state()
            parsed1 = feedparser.parse(xml1, sanitize_html=False)
            self.assertEqual(len(parsed1.entries), 20)
            state_mid = self.fake_redis.get("xapi:feed:%s" % feed.pk)
            self.assertIn('"since_id": "100"', state_mid)
            self.assertIn('"pending_next_token": "tok_page_2"', state_mid)

            with patch("utils.twitter_fetcher.utcnow", return_value=tomorrow):
                f2 = self._make_fetcher(feed)
                xml2 = f2.fetch()
                f2.commit_state()
            parsed2 = feedparser.parse(xml2, sanitize_html=False)
            self.assertEqual(len(parsed2.entries), 5)

        p2_params = mock_get.call_args_list[2].kwargs["params"]
        self.assertEqual(p2_params["since_id"], "100")
        self.assertEqual(p2_params["pagination_token"], "tok_page_2")
        state_done = self.fake_redis.get("xapi:feed:%s" % feed.pk)
        self.assertIn('"since_id": "125"', state_done)
        self.assertNotIn("pending_next_token", state_done)
        MStory.objects(story_feed_id=feed.pk).delete()

    @patch("utils.feed_fetcher.validate_public_url")
    def test_unsupported_x_list_returns_410_without_scrapingbee(self, _mock_validate):
        feed = Feed.objects.create(feed_address="https://x.com/i/lists/12345", archive_subscribers=1)
        with patch("utils.x_api.requests.get") as mock_get, patch.object(
            FetchFeed, "fetch_scrapingbee", side_effect=AssertionError("must not call ScrapingBee")
        ):
            status, fpf = FetchFeed(feed.pk, {}).fetch()
        self.assertEqual(status, FEED_ERRHTTP)
        self.assertIsNone(fpf)
        mock_get.assert_not_called()

    def test_atom_rendering_escapes_html_uses_note_tweet_media_and_legacy_guid(self):
        feed = Feed.objects.create(feed_address="https://x.com/samuelclay", fetched_once=False)
        self._subscribe_billed(feed)
        tweet = _sample_tweet(
            tweet_id="777888",
            text="truncated...",
            note_tweet={
                "text": "Check <script>alert(1)</script> &amp; @newsblur https://t.co/link https://t.co/pic\x07",
                "entities": {
                    "urls": [
                        {
                            "url": "https://t.co/link",
                            "expanded_url": "https://mastodon.social/@user/1",
                            "display_url": "mastodon.social/@user/1",
                        },
                        {
                            "url": "https://t.co/pic",
                            "expanded_url": "https://x.com/samuelclay/status/777888/photo/1",
                            "display_url": "pic.x.com/abc",
                            "media_key": "3_1",
                        },
                    ]
                },
            },
            attachments={"media_keys": ["3_1", "7_2"]},
        )
        media_payload = [
            {
                "media_key": "3_1",
                "type": "photo",
                "url": "https://pbs.twimg.com/media/one.jpg",
                "alt_text": 'Quote "here" <tag>',
            },
            {
                "media_key": "7_2",
                "type": "video",
                "preview_image_url": "https://pbs.twimg.com/thumb.jpg",
                "variants": [
                    {"content_type": "application/x-mpegURL", "url": "https://video.twimg.com/pl.m3u8"},
                    {
                        "content_type": "video/mp4",
                        "bit_rate": 256000,
                        "url": "https://video.twimg.com/lo.mp4",
                    },
                    {
                        "content_type": "video/mp4",
                        "bit_rate": 2176000,
                        "url": "https://video.twimg.com/hi.mp4",
                    },
                ],
            },
        ]
        responses = [
            _make_response(200, _sample_user_body(name="Sam <b>Clay</b>")),
            _make_response(200, {"data": [tweet], "includes": {"media": media_payload}}),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses):
            xml = self._make_fetcher(feed).fetch()

        parsed = feedparser.parse(xml, sanitize_html=False)
        self.assertEqual(len(parsed.entries), 1)
        entry = parsed.entries[0]
        self.assertEqual(entry.id, "tweet:777888")
        self.assertEqual(entry.link, "https://x.com/samuelclay/status/777888")
        self.assertNotIn("https://t.co/pic", entry.title)
        self.assertNotIn("\x07", entry.title)
        body = entry.summary
        self.assertNotIn("<script>", body)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", body)
        self.assertIn('href="https://mastodon.social/@user/1"', body)
        self.assertIn('href="https://x.com/newsblur"', body)
        self.assertIn('src="https://pbs.twimg.com/media/one.jpg"', body)
        self.assertIn('src="https://video.twimg.com/hi.mp4"', body)
        self.assertNotIn("https://t.co/pic", body)

    def test_quote_tweet_embeds_blockquote_strips_status_url_and_bills_expanded_reads(self):
        feed = Feed.objects.create(feed_address="https://x.com/samuelclay", fetched_once=False)
        self._subscribe_billed(feed)
        # Pre-seed @samuelclay's cached profile so only the quoted author lookup is billed on this poll.
        self._make_fetcher(feed)._save_cached_profile("samuelclay", _sample_user_body()["data"])

        parent_quote = _sample_tweet(
            tweet_id="2130746001787126105",
            author_id="42",
            text="Look at that, I work at a hardware company again. https://t.co/tavusqt",
            referenced_tweets=[{"type": "quoted", "id": "2130712231503683697"}],
            entities={
                "urls": [
                    {
                        "url": "https://t.co/tavusqt",
                        "expanded_url": "https://twitter.com/tavus/status/2130712231503683697",
                        "display_url": "x.com/tavus/status/2\u2026",
                    }
                ]
            },
        )
        pure_quote = _sample_tweet(
            tweet_id="2130746001787126106",
            author_id="42",
            text="https://t.co/tavusqt",
            referenced_tweets=[{"type": "quoted", "id": "2130712231503683697"}],
            entities={
                "urls": [
                    {
                        "url": "https://t.co/tavusqt",
                        "expanded_url": "https://x.com/tavus/status/2130712231503683697?s=20",
                        "display_url": "x.com/tavus/status/2\u2026",
                    }
                ]
            },
        )
        missing_quote = _sample_tweet(
            tweet_id="2130746001787126107",
            author_id="42",
            text="Quoting a deleted post https://t.co/gone",
            referenced_tweets=[{"type": "quoted", "id": "999999999999"}],
            entities={
                "urls": [
                    {
                        "url": "https://t.co/gone",
                        "expanded_url": "https://x.com/deletedacct/status/999999999999",
                        "display_url": "x.com/deletedacct/status/999\u2026",
                    }
                ]
            },
        )
        quoted_tavus = _sample_tweet(
            tweet_id="2130712231503683697",
            author_id="777",
            text="Meet the new Tavus hardware device https://t.co/hwphoto https://t.co/deeper",
            created_at="2026-12-09T18:00:00.000Z",
            attachments={"media_keys": ["3_hw"]},
            referenced_tweets=[{"type": "quoted", "id": "888888888888"}],
            entities={
                "urls": [
                    {
                        "url": "https://t.co/hwphoto",
                        "expanded_url": "https://x.com/tavus/status/2130712231503683697/photo/1",
                        "display_url": "pic.x.com/hw",
                        "media_key": "3_hw",
                    },
                    {
                        "url": "https://t.co/deeper",
                        "expanded_url": "https://x.com/other/status/888888888888",
                        "display_url": "x.com/other/status/888\u2026",
                    },
                ]
            },
        )
        timeline_payload = {
            "data": [parent_quote, pure_quote, missing_quote],
            "includes": {
                "tweets": [
                    quoted_tavus,
                    _sample_tweet(tweet_id="888888888888", author_id="888", text="Nested level 2"),
                ],
                "media": [
                    {
                        "media_key": "3_hw",
                        "type": "photo",
                        "url": "https://pbs.twimg.com/media/tavus_hw.jpg",
                        "alt_text": "Tavus hardware",
                    }
                ],
            },
        }
        batch_users_payload = {
            "data": [
                {
                    "id": "777",
                    "username": "tavus",
                    "name": "Tavus AI",
                    "profile_image_url": "https://pbs.twimg.com/profile_images/777/tavus.jpg",
                    "description": "Conversational AI",
                    "protected": False,
                }
            ]
        }
        responses = [
            _make_response(200, timeline_payload),
            _make_response(200, batch_users_payload),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses) as mock_get:
            fetcher = self._make_fetcher(feed)
            xml = fetcher.fetch()
            pending = dict(fetcher.pending_state_commit)
            self.assertTrue(commit_x_feed_state(feed.pk, pending, r=self.fake_redis))
            charge_x_feed_commit(feed.pk, pending)

        # Only author 777 (embedded quoted tweet) is looked up via batch /2/users; level-2 author 888 is not.
        self.assertEqual(mock_get.call_count, 2)
        self.assertTrue(mock_get.call_args_list[1].args[0].endswith("/users"))
        self.assertEqual(mock_get.call_args_list[1].kwargs["params"]["ids"], "777")

        parsed = feedparser.parse(xml, sanitize_html=False)
        self.assertEqual(len(parsed.entries), 3)

        # 1. Parent quote tweet embeds blockquote with quoted body, media & author, strips redundant link.
        qt_entry = parsed.entries[0]
        self.assertEqual(qt_entry.title, "Look at that, I work at a hardware company again.")
        self.assertIn('<div class="NB-twitter-rss-quote-tweet"><blockquote>', qt_entry.summary)
        self.assertIn("Meet the new Tavus hardware device", qt_entry.summary)
        self.assertIn('src="https://pbs.twimg.com/media/tavus_hw.jpg"', qt_entry.summary)
        self.assertIn('src="https://pbs.twimg.com/profile_images/777/tavus.jpg"', qt_entry.summary)
        self.assertIn("Tavus AI (@tavus)", qt_entry.summary)
        self.assertIn('href="https://x.com/tavus/status/2130712231503683697"', qt_entry.summary)
        self.assertNotIn("x.com/tavus/status/2\u2026", qt_entry.summary)
        # Recursion stops at depth=1: level-2 quote is NOT embedded and its link stays intact.
        self.assertEqual(qt_entry.summary.count("<blockquote>"), 1)
        self.assertNotIn("Nested level 2", qt_entry.summary)
        self.assertIn('href="https://x.com/other/status/888888888888"', qt_entry.summary)

        # 2. Pure quote tweet without parent commentary uses QT @handle title fallback and omits empty body div.
        pure_entry = parsed.entries[1]
        self.assertTrue(pure_entry.title.startswith("QT @tavus: Meet the new Tavus hardware device"))
        self.assertIn('<div class="NB-twitter-rss-quote-tweet"><blockquote>', pure_entry.summary)
        self.assertNotIn('<div class="NB-twitter-rss-tweet"></div>', pure_entry.summary)

        # 3. Missing/deleted quoted tweet keeps its status link intact and renders no blockquote.
        missing_entry = parsed.entries[2]
        self.assertNotIn("<blockquote>", missing_entry.summary)
        self.assertIn('href="https://x.com/deletedacct/status/999999999999"', missing_entry.summary)
        self.assertIn("x.com/deletedacct/status/999", missing_entry.title)

        # Wholesale: 3 timeline posts + 2 expanded tweets = 5 posts (25 mills) + 1 photo (5 mills)
        # + 1 batch user lookup (10 mills) = 40 mills. The reader pays for the 3 posts delivered
        # and the 2 quotes expanded into them, whatever media the quoted post has: 5 credits
        # ($0.05). The missing quote isn't expanded, and the quoted author's lookup is free.
        usage = self.budget.usage()
        self.assertEqual((usage["posts"], usage["users"], usage["media"], usage["mills"]), (5, 1, 1, 40))
        st = ai_credits.state(self.free_billed_user.profile, include_x_feeds=True)
        self.assertEqual(st["x_used"], 5)
        self.assertEqual(
            (st["x_feeds"]["posts"], st["x_feeds"]["media_posts"], st["x_feeds"]["quoted_posts"]), (3, 0, 2)
        )
        self.assertAlmostEqual(st["x_feeds"]["used_usd"], 0.05)
        # Quoted author is cached for 30 days by both username and user_id.
        self.assertEqual(self._make_fetcher(feed)._get_cached_profile("tavus")["id"], "777")
        self.assertEqual(self._make_fetcher(feed)._get_cached_profile_by_id("777")["username"], "tavus")

        # 4. Repeat quote of @tavus hits the 30-day cache: zero /2/users calls and $0 lookup cost.
        repeat_payload = {
            "data": [
                _sample_tweet(
                    tweet_id="2130746001787126200",
                    author_id="42",
                    text="Quoting Tavus again https://t.co/tavus2",
                    referenced_tweets=[{"type": "quoted", "id": "2130712231503683697"}],
                    entities={
                        "urls": [
                            {
                                "url": "https://t.co/tavus2",
                                "expanded_url": "https://x.com/tavus/status/2130712231503683697",
                                "display_url": "x.com/tavus/status/2\u2026",
                            }
                        ]
                    },
                )
            ],
            "includes": {"tweets": [quoted_tavus]},
        }
        with patch(
            "utils.x_api.requests.get", return_value=_make_response(200, repeat_payload)
        ) as mock_repeat:
            f_repeat = self._make_fetcher(feed)
            xml_repeat = f_repeat.fetch()
            pending_repeat = dict(f_repeat.pending_state_commit)
            self.assertTrue(commit_x_feed_state(feed.pk, pending_repeat, r=self.fake_redis))
            charge_x_feed_commit(feed.pk, pending_repeat)
        self.assertEqual(mock_repeat.call_count, 1)
        self.assertIn(
            "Tavus AI (@tavus)", feedparser.parse(xml_repeat, sanitize_html=False).entries[0].summary
        )
        self.assertEqual(
            (pending_repeat["billing"]["posts"], pending_repeat["billing"]["quoted_posts"]), (1, 1)
        )

        # 5. If batch /2/users is throttled (429), the fetch still succeeds with URL-parsed @handle fallback.
        fallback_payload = {
            "data": [
                _sample_tweet(
                    tweet_id="2130746001787126300",
                    author_id="42",
                    text="Check this out https://t.co/fbqt",
                    referenced_tweets=[{"type": "quoted", "id": "555555555555"}],
                    entities={
                        "urls": [
                            {
                                "url": "https://t.co/fbqt",
                                "expanded_url": "https://x.com/fallbackuser/status/555555555555",
                                "display_url": "x.com/fallbackuser/status/555\u2026",
                            }
                        ]
                    },
                )
            ],
            "includes": {
                "tweets": [_sample_tweet(tweet_id="555555555555", author_id="555", text="Quoted despite 429")]
            },
        }
        with patch(
            "utils.x_api.requests.get",
            side_effect=[
                _make_response(200, fallback_payload),
                _make_response(429, {"title": "Too Many Requests"}),
            ],
        ):
            f_fb = self._make_fetcher(feed)
            xml_fb = f_fb.fetch()
        fb_entry = feedparser.parse(xml_fb, sanitize_html=False).entries[0]
        self.assertIn("Quoted despite 429", fb_entry.summary)
        self.assertIn("@fallbackuser", fb_entry.summary)
        self.assertEqual(
            (
                f_fb.pending_state_commit["billing"]["posts"],
                f_fb.pending_state_commit["billing"]["quoted_posts"],
            ),
            (1, 1),
        )


@override_settings(**BASE_X_SETTINGS)
class Test_XSubscriptionGating(TestCase):
    def setUp(self):
        isolate_ai_credits(self)
        self.fake_redis = FakeRedis()
        self.archive_unbilled_user = User.objects.create_user(username="arch_unbilled_sub", password="pw")
        self.archive_unbilled_user.profile.is_premium = True
        self.archive_unbilled_user.profile.is_archive = True
        self.archive_unbilled_user.profile.save()

        self.free_billed_user = _enable_usage_billing(
            User.objects.create_user(username="free_billed_sub", password="pw")
        )

    @patch("apps.rss_feeds.models.validate_public_url")
    def test_add_subscription_enforces_usage_billing_token_url_kind_and_unlimited_count(self, _mock_validate):
        # Even Premium Archive cannot add X feeds without usage billing enabled.
        code, msg, us = UserSubscription.add_subscription(
            self.archive_unbilled_user, "https://x.com/samuelclay", skip_fetch=True
        )
        self.assertEqual((code, us), (-1, None))
        self.assertIn("usage billing", msg.lower())
        # Old app builds count 1,000 credits to the cent, so the sentence quotes cents.
        self.assertIn("1¢ each, or 2¢ with photos or video", msg)
        self.assertNotIn("twitter", msg.lower())

        with override_settings(X_API_BEARER_TOKEN=None):
            code, msg, us = UserSubscription.add_subscription(
                self.free_billed_user, "https://x.com/samuelclay", skip_fetch=True
            )
            self.assertEqual((code, us), (-1, None))
            self.assertIn("not currently available", msg)

        code, msg, us = UserSubscription.add_subscription(
            self.free_billed_user, "https://x.com/i/lists/123", skip_fetch=True
        )
        self.assertEqual((code, us), (-1, None))
        self.assertIn("individual X user", msg)

        # Free user with usage billing can add unlimited X feeds (plus re-adding existing via twitter.com).
        with patch(
            "apps.rss_feeds.models.Feed.update", autospec=True, side_effect=lambda self, **kw: self
        ), patch("apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers"), patch(
            "utils.twitter_fetcher.mark_x_feed_enabled"
        ) as mock_enable:
            c1, _, u1 = UserSubscription.add_subscription(
                self.free_billed_user, "https://x.com/firstuser", folder="", skip_fetch=True
            )
            c2, _, u2 = UserSubscription.add_subscription(
                self.free_billed_user, "https://x.com/seconduser", folder="", skip_fetch=True
            )
            c_dup, _, _ = UserSubscription.add_subscription(
                self.free_billed_user, "https://twitter.com/FirstUser", folder="", skip_fetch=True
            )
            c3, _, u3 = UserSubscription.add_subscription(
                self.free_billed_user, "https://x.com/thirduser", folder="", skip_fetch=True
            )

        self.assertEqual((c1, c2, c_dup, c3), (1, 1, 1, 1))
        self.assertEqual(mock_enable.call_count, 3)
        self.assertIsNotNone(u1)
        self.assertIsNotNone(u2)
        self.assertIsNotNone(u3)

        # /reader/add_url rejects unbilled user before creating new_folder and includes pricing metadata.
        self.client.force_login(self.archive_unbilled_user)
        with patch("apps.reader.views.validate_public_url"):
            resp = self.client.post(
                "/reader/add_url",
                {"url": "https://x.com/samuelclay", "new_folder": "ShouldNotExist"},
            )
        payload = resp.json()
        self.assertEqual(payload["code"], -1)
        self.assertTrue(payload["requires_usage_billing"])
        self.assertEqual(payload["x_billing_reason"], "billing_off")
        self.assertEqual(payload["x_post_credits"], 1000)
        self.assertAlmostEqual(payload["x_post_usd"], 0.01)
        self.assertEqual(payload["x_lookup_credits"], 0)
        self.assertEqual(payload["usage_credits_prices"]["x_post_credits"], 1)
        self.assertEqual(payload["usage_credits_prices"]["x_media_post_credits"], 2)
        self.assertFalse(UserSubscriptionFolders.objects.filter(user=self.archive_unbilled_user).exists())

        # /reader/add_url reports x_billing_reason="limit" when monthly cap is reached.
        limited_user = _enable_usage_billing(
            User.objects.create_user(username="limited_sub", password="pw"),
            limit=Decimal("0.01"),
        )
        # Past the Premium trial's 10 included credits and the 1 cent limit.
        ai_credits.spend_x(limited_user.pk, u1.feed_id, posts=12, charge_id="limit-add")
        self.client.force_login(limited_user)
        with patch("apps.reader.views.validate_public_url"):
            limit_resp = self.client.post("/reader/add_url", {"url": "https://x.com/fourthuser"})
        limit_payload = limit_resp.json()
        self.assertEqual(limit_payload["code"], -1)
        self.assertTrue(limit_payload["requires_usage_billing"])
        self.assertEqual(limit_payload["x_billing_reason"], "limit")

    @patch("apps.rss_feeds.models.validate_public_url")
    def test_get_feed_from_url_canonicalizes_and_reuses_legacy_twitter_feed(self, _mock_validate):
        legacy = Feed.objects.create(feed_address="https://twitter.com/samuelclay")
        with patch("apps.rss_feeds.models.feedfinder_forman.find_feeds") as mock_finder:
            found = Feed.get_feed_from_url("https://x.com/SamuelClay?s=21", user=self.free_billed_user)
            self.assertEqual(found.pk, legacy.pk)
            mock_finder.assert_not_called()

            with patch(
                "apps.rss_feeds.models.Feed.update", autospec=True, side_effect=lambda self, **kw: self
            ) as mock_update:
                created = Feed.get_feed_from_url(
                    "https://x.com/BrandNewUser/?s=21", user=self.free_billed_user
                )
            self.assertEqual(created.feed_address, "https://x.com/brandnewuser")
            self.assertEqual(created.feed_link, "https://x.com/brandnewuser")
            self.assertTrue(mock_update.call_args.kwargs["reader_requested"])
            self.assertEqual(mock_update.call_args.kwargs["requesting_user_id"], self.free_billed_user.pk)
            mock_finder.assert_not_called()

    @patch("apps.rss_feeds.views.validate_public_url")
    def test_exception_change_feed_address_blocks_unbilled_user(self, _mock_validate):
        feed = Feed.objects.create(feed_address="https://example.com/rss")
        UserSubscription.objects.create(user=self.archive_unbilled_user, feed=feed, active=True)
        self.client.force_login(self.archive_unbilled_user)
        response = self.client.post(
            "/rss_feeds/exception_change_feed_address",
            {"feed_id": feed.pk, "feed_address": "https://x.com/samuelclay"},
        )
        data = response.json()
        self.assertEqual(data["code"], -1)
        self.assertIn("usage billing", data["message"].lower())

    def test_anonymous_refresh_does_not_use_billed_homepage_user_or_harm_feed_health(self):
        homepage, _ = User.objects.get_or_create(username="homepage_billed_test")
        _enable_usage_billing(homepage)

        x_feed = Feed.objects.create(
            feed_address="https://x.com/healthy",
            fetched_once=True,
            errors_since_good=0,
            has_feed_exception=False,
        )
        UserSubscription.objects.create(user=self.free_billed_user, feed=x_feed, active=True)
        fb_feed = Feed.objects.create(feed_address="https://facebook.com/somepage", fetched_once=True)
        before_update = x_feed.last_update

        with override_settings(HOMEPAGE_USERNAME=homepage.username), patch(
            "utils.x_api.requests.get"
        ) as mock_get, patch(
            "apps.rss_feeds.models.Feed.update", autospec=True, side_effect=lambda s, **kw: s
        ) as mock_fb_update:
            self.client.get("/reader/refresh_feed/%s" % x_feed.pk)
            mock_get.assert_not_called()
            mock_fb_update.assert_not_called()

            # Ineligible logged-in Archive user without usage billing must not reset feed flags.
            self.client.force_login(self.archive_unbilled_user)
            retry_resp = self.client.post(
                "/rss_feeds/exception_retry",
                {"feed_id": x_feed.pk, "reset_fetch": "true"},
            )
            self.assertEqual(retry_resp.json()["code"], -1)
            x_feed.refresh_from_db()
            self.assertTrue(x_feed.fetched_once)
            self.assertEqual(x_feed.errors_since_good, 0)
            self.assertEqual(x_feed.last_update, before_update)

            # Non-X feeds (e.g. Facebook) do not receive requesting_user_id on refresh.
            self.client.get("/reader/refresh_feed/%s" % fb_feed.pk, HTTP_USER_AGENT="NewsBlur iPhone app")
            self.assertEqual(mock_fb_update.call_count, 1)
            self.assertNotIn("requesting_user_id", mock_fb_update.call_args.kwargs)

        # Even if FetchFeed is invoked directly with an ineligible caller, shared feed history stays clean.
        MFetchHistory.objects(feed_id=x_feed.pk).delete()
        with patch("utils.feed_fetcher.validate_public_url"):
            status, _ = FetchFeed(
                x_feed.pk, {"force": True, "requesting_user_id": self.archive_unbilled_user.pk}
            ).fetch()
        self.assertEqual(status, FEED_SAME)
        self.assertEqual(MFetchHistory.objects(feed_id=x_feed.pk).count(), 0)

    def test_mute_unmute_feed_chooser_timed_unmute_and_auto_activate_follow_usage_billing(self):
        feeds = [Feed.objects.create(feed_address="https://x.com/acct%s" % i) for i in range(3)]
        sub0 = UserSubscription.objects.create(user=self.free_billed_user, feed=feeds[0], active=True)
        sub1 = UserSubscription.objects.create(user=self.free_billed_user, feed=feeds[1], active=True)
        sub2 = UserSubscription.objects.create(user=self.free_billed_user, feed=feeds[2], active=True)
        self.client.force_login(self.free_billed_user)

        # With usage billing on, user can mute and unmute all 3 X feeds freely (no X count cap).
        r_mute = self.client.post("/reader/set_feed_mute", {"feed_id": feeds[0].pk, "mute": "true"})
        self.assertEqual(r_mute.json()["code"], 1)
        r_unmute = self.client.post("/reader/set_feed_mute", {"feed_id": feeds[0].pk, "mute": "false"})
        self.assertEqual(r_unmute.json()["code"], 1)
        sub0.refresh_from_db()
        self.assertTrue(sub0.active)

        # Turn off usage billing: muting still works, unmuting is rejected, and feed chooser drops X feeds.
        self.client.post("/reader/set_feed_mute", {"feed_id": feeds[0].pk, "mute": "true"})
        self.free_billed_user.profile.is_usage_billing = False
        self.free_billed_user.profile.save()

        r_denied = self.client.post("/reader/set_feed_mute", {"feed_id": feeds[0].pk, "mute": "false"})
        self.assertEqual(r_denied.json()["code"], -1)
        sub0.refresh_from_db()
        self.assertFalse(sub0.active)

        # Approving all 3 refuses to re-activate muted sub0 while preserving existing active subs.
        self.client.post(
            "/reader/save_feed_chooser",
            {"approved_feeds": [feeds[0].pk, feeds[1].pk, feeds[2].pk]},
        )
        sub0.refresh_from_db()
        self.assertFalse(sub0.active)
        self.assertEqual(UserSubscription.objects.filter(user=self.free_billed_user, active=True).count(), 2)
        UserSubscription.objects.filter(user=self.free_billed_user).update(active=False)
        self.client.post(
            "/reader/save_feed_chooser",
            {"approved_feeds": [feeds[0].pk, feeds[1].pk, feeds[2].pk]},
        )
        self.assertEqual(UserSubscription.objects.filter(user=self.free_billed_user, active=True).count(), 0)

        # Expired timed mute locks the user row and stays muted while usage billing is off.
        folder_ids_initial = "[%s, %s, %s]" % (feeds[0].pk, feeds[1].pk, feeds[2].pk)
        usf, _ = UserSubscriptionFolders.objects.get_or_create(
            user=self.free_billed_user, defaults={"folders": folder_ids_initial}
        )
        sub1.active = False
        sub1.mute_expires_at = datetime.datetime.now() - datetime.timedelta(minutes=5)
        sub1.save()
        with patch.object(
            User.objects, "select_for_update", wraps=User.objects.select_for_update
        ) as lock_user:
            r_feeds = self.client.get("/reader/feeds")
            r_flat = self.client.get("/reader/feeds?flat=true")
        self.assertEqual(r_feeds.status_code, 200)
        self.assertEqual(r_flat.status_code, 200)
        self.assertEqual(lock_user.call_count, 2)
        sub1.refresh_from_db()
        self.assertFalse(sub1.active)

        # auto_activate skips ineligible X feeds without consuming max_feed_limit.
        rss_feed = Feed.objects.create(feed_address="https://example.com/after-x.xml")
        rss_sub = UserSubscription.objects.create(user=self.free_billed_user, feed=rss_feed, active=False)
        usf.folders = "[%s, %s, %s, %s]" % (feeds[0].pk, feeds[1].pk, feeds[2].pk, rss_feed.pk)
        usf.save()
        with patch.object(type(self.free_billed_user.profile), "max_feed_limit", property(lambda _s: 1)):
            usf.auto_activate()
        rss_sub.refresh_from_db()
        self.assertTrue(rss_sub.active)
        self.assertEqual(UserSubscription.objects.filter(user=self.free_billed_user, active=True).count(), 1)

        # Re-enable usage billing: extending a mute before _auto_unmute_expired_subs acquires the lock
        # keeps sub0 muted while activating sub1.
        self.free_billed_user.profile.is_usage_billing = True
        self.free_billed_user.profile.save()
        from apps.reader.views import _auto_unmute_expired_subs

        sub0.active = False
        sub0.mute_expires_at = datetime.datetime.now() - datetime.timedelta(minutes=5)
        sub0.save()
        stale_snapshot = [sub0, sub1]
        UserSubscription.objects.filter(pk=sub0.pk).update(
            mute_expires_at=datetime.datetime.now() + datetime.timedelta(days=7)
        )
        activated_pks = _auto_unmute_expired_subs(self.free_billed_user, stale_snapshot)
        self.assertEqual(activated_pks, {sub1.pk})
        self.assertFalse(sub0.active)
        self.assertTrue(sub1.active)
        self.assertIsNone(sub1.mute_expires_at)

        # If a sibling request already activated a candidate before we acquire the lock,
        # its in-memory active/mute_expires_at are refreshed while activated_pks stays empty.
        stale_sub1 = UserSubscription(
            pk=sub1.pk,
            user=self.free_billed_user,
            feed=feeds[1],
            active=False,
            mute_expires_at=datetime.datetime.now() - datetime.timedelta(minutes=5),
        )
        self.assertEqual(_auto_unmute_expired_subs(self.free_billed_user, [stale_sub1]), set())
        self.assertTrue(stale_sub1.active)
        self.assertIsNone(stale_sub1.mute_expires_at)

        # With usage billing on and max_feed_limit=None, auto_activate activates all 3 X feeds + RSS
        # in a single bulk UPDATE and isolates per-feed count_subscribers failures.
        UserSubscription.objects.filter(user=self.free_billed_user).update(active=False)
        Feed.objects.filter(pk__in=[f.pk for f in feeds] + [rss_feed.pk]).update(active_subscribers=0)
        recounted_ids = []

        def _count_with_first_failure(feed_obj, **_kw):
            recounted_ids.append(feed_obj.pk)
            if feed_obj.pk == feeds[0].pk:
                raise RuntimeError("transient recount failure")

        with CaptureQueriesContext(connection) as auto_queries, patch.object(
            type(self.free_billed_user.profile), "max_feed_limit", property(lambda _s: None)
        ), patch.object(Feed, "count_subscribers", autospec=True, side_effect=_count_with_first_failure):
            usf.auto_activate()
        self.assertEqual(UserSubscription.objects.filter(user=self.free_billed_user, active=True).count(), 4)
        sub_updates = [
            q["sql"] for q in auto_queries.captured_queries if 'UPDATE "reader_usersubscription"' in q["sql"]
        ]
        self.assertEqual(len(sub_updates), 1)
        self.assertEqual(recounted_ids, [feeds[0].pk, feeds[1].pk, feeds[2].pk, rss_feed.pk])
        self.assertIsNotNone(sub2)

    @patch("apps.rss_feeds.models.validate_public_url")
    def test_add_subscription_locks_user_row_after_feed_discovery(self, _mock_validate):
        saw_discovery_unlocked = []

        def _fake_get_feed(url, user=None, **kw):
            saw_discovery_unlocked.append(not any("FOR UPDATE" in q["sql"] for q in queries.captured_queries))
            return Feed.objects.create(feed_address="https://x.com/lockedadd")

        with CaptureQueriesContext(connection) as queries, patch(
            "apps.reader.models.Feed.get_feed_from_url", side_effect=_fake_get_feed
        ), patch("apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers"), patch(
            "utils.twitter_fetcher.mark_x_feed_enabled"
        ):
            code, _, _ = UserSubscription.add_subscription(
                self.free_billed_user, "https://x.com/lockedadd", folder="", skip_fetch=True
            )

        self.assertEqual(code, 1)
        self.assertEqual(saw_discovery_unlocked, [True])
        self.assertTrue(any("FOR UPDATE" in q["sql"] for q in queries.captured_queries))


@override_settings(**BASE_X_SETTINGS)
class Test_XAutoActivateConcurrency(TransactionTestCase):
    def setUp(self):
        isolate_ai_credits(self)

    def test_overlapping_auto_activate_serializes_under_user_row_lock(self):
        from utils.twitter_fetcher import is_x_user_address as real_is_x_user_address

        user = _enable_usage_billing(User.objects.create_user(username="billed_race", password="pw"))

        feeds = [Feed.objects.create(feed_address="https://x.com/race%s" % i) for i in range(3)]
        for feed in feeds:
            UserSubscription.objects.create(user=user, feed=feed, active=False)
        usf = UserSubscriptionFolders.objects.create(
            user=user, folders="[%s, %s, %s]" % (feeds[0].pk, feeds[1].pk, feeds[2].pk)
        )

        first_holding_lock = threading.Event()
        release_first = threading.Event()
        worker2_ready = threading.Event()
        second_in_loop = threading.Event()
        worker1_tid = []
        worker2_pid = []
        errors = []

        def _coordinated_is_x(address):
            tid = threading.get_ident()
            if worker1_tid and tid == worker1_tid[0]:
                if not first_holding_lock.is_set():
                    first_holding_lock.set()
                    release_first.wait()
            else:
                second_in_loop.set()
            return real_is_x_user_address(address)

        def _worker1():
            try:
                worker1_tid.append(threading.get_ident())
                worker_usf = UserSubscriptionFolders.objects.select_related("user__profile").get(pk=usf.pk)
                worker_usf.auto_activate()
            except Exception as exc:
                errors.append(exc)
            finally:
                first_holding_lock.set()
                connections.close_all()

        def _worker2():
            try:
                worker_usf = UserSubscriptionFolders.objects.select_related("user__profile").get(pk=usf.pk)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    worker2_pid.append(cursor.fetchone()[0])
                worker2_ready.set()
                worker_usf.auto_activate()
            except Exception as exc:
                errors.append(exc)
            finally:
                worker2_ready.set()
                connections.close_all()

        with patch("utils.twitter_fetcher.is_x_user_address", side_effect=_coordinated_is_x), patch.object(
            type(user.profile), "max_feed_limit", property(lambda _s: 2)
        ):
            t1 = threading.Thread(target=_worker1)
            t2 = threading.Thread(target=_worker2)
            t1.start()
            try:
                self.assertTrue(first_holding_lock.wait(timeout=5))
                # Probe from a separate connection to prove worker 1 holds the auth_user row lock.
                with self.assertRaises(OperationalError):
                    with transaction.atomic():
                        User.objects.select_for_update(nowait=True).get(pk=user.pk)

                t2.start()
                self.assertTrue(worker2_ready.wait(timeout=5))
                self.assertEqual(len(worker2_pid), 1)
                worker2_blocked = False
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline and t2.is_alive():
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT wait_event_type FROM pg_stat_activity WHERE pid = %s",
                            [worker2_pid[0]],
                        )
                        row = cursor.fetchone()
                    if row and row[0] == "Lock":
                        worker2_blocked = True
                        break
                    time.sleep(0.01)
                self.assertTrue(worker2_blocked)
                self.assertFalse(second_in_loop.is_set())
            finally:
                release_first.set()
                t1.join(timeout=10)
                if t2.ident is not None:
                    t2.join(timeout=10)

        self.assertEqual(errors, [])
        self.assertFalse(t1.is_alive() or t2.is_alive())
        active_feed_ids = list(
            UserSubscription.objects.filter(user=user, active=True).values_list("feed_id", flat=True)
        )
        self.assertCountEqual(active_feed_ids, [feeds[0].pk, feeds[1].pk])
        self.assertFalse(second_in_loop.is_set())
