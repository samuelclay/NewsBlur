"""Tests for X API v2 pay-per-use budgeting, fetching, and Archive/Pro gating.

All network calls are mocked at requests.get and all Redis state lives in FakeRedis.
See utils/x_api.py and utils/twitter_fetcher.py.
"""

import datetime
from unittest.mock import MagicMock, patch

import feedparser
import requests
from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from apps.reader.models import UserSubscription
from apps.rss_feeds.fake_redis import FakeRedis
from apps.rss_feeds.models import Feed, MStory
from utils import domain_fetch_limiter
from utils.feed_fetcher import FEED_ERRHTTP, FEED_SAME, FetchFeed
from utils.twitter_fetcher import (
    FEED_MAX_POSTS_PER_DAY,
    FIRST_FETCH_LIMIT,
    MAX_FETCH_MINUTES,
    MAX_RESULTS_PER_FETCH,
    MIN_FETCH_MINUTES,
    TwitterFetcher,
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
    X_API_ARCHIVE_FEED_LIMIT=2,
    X_API_PRO_FEED_LIMIT=4,
)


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
        # 1,000 mills total: SCHEDULED caps at 900, ONE_OFF can spend the last 100.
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

    def test_reserve_settles_against_actual_resources_including_expansions(self):
        # 2 posts + 1 expanded tweet = 3 posts (15 mills); 1 expanded user = 10 mills; media = 0.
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
        self.assertEqual((result.posts, result.users, result.cost_mills), (3, 1, 25))
        usage = self.budget.usage()
        self.assertEqual((usage["mills"], usage["posts"], usage["users"]), (25, 3, 1))

        # Empty since_id response settles to 0 mills.
        with patch(
            "utils.x_api.requests.get", return_value=_make_response(200, {"meta": {"result_count": 0}})
        ):
            empty = self.client_api.get_user_tweets("42", since_id="2", max_results=20, kind=SCHEDULED)
        self.assertTrue(empty.ok)
        self.assertEqual(empty.cost_mills, 0)
        self.assertEqual(self.budget.usage()["mills"], 25)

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

    def test_minute_rate_limit_and_request_exception_release_budget(self):
        with patch("utils.x_api.requests.get", side_effect=requests.Timeout("boom")):
            failed = self.client_api.get_user_tweets("42", max_results=10, kind=ONE_OFF)
        self.assertFalse(failed.ok)
        self.assertEqual(self.budget.usage()["mills"], 0)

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
        self.fake_redis = FakeRedis()
        self.now = datetime.datetime(2026, 12, 6, 12, 0, 0)
        self.budget = XApiBudget(r=self.fake_redis, now=self.now)
        self.api_client = XApiClient(budget=self.budget)

        self.premium_user = User.objects.create_user(username="prem_x", password="pw")
        self.premium_user.profile.is_premium = True
        self.premium_user.profile.save()

        self.archive_user = User.objects.create_user(username="arch_x", password="pw")
        self.archive_user.profile.is_premium = True
        self.archive_user.profile.is_archive = True
        self.archive_user.profile.save()

        self.pro_user = User.objects.create_user(username="pro_x", password="pw")
        self.pro_user.profile.is_premium = True
        self.pro_user.profile.is_archive = True
        self.pro_user.profile.is_pro = True
        self.pro_user.profile.save()

    def _make_fetcher(self, feed, options=None):
        return TwitterFetcher(feed, options=options, client=self.api_client, r=self.fake_redis)

    def test_fetch_requires_bearer_token_and_archive_tier(self):
        feed = Feed.objects.create(
            feed_address="https://x.com/samuelclay", archive_subscribers=1, fetched_once=False
        )
        with override_settings(X_API_BEARER_TOKEN=None), patch("utils.x_api.requests.get") as mock_get:
            f = self._make_fetcher(feed)
            self.assertIsNone(f.fetch())
            self.assertEqual(f.http_error_status, 503)
            mock_get.assert_not_called()

        free_feed = Feed.objects.create(
            feed_address="https://x.com/freeonly",
            archive_subscribers=0,
            pro_subscribers=0,
            fetched_once=False,
        )
        with patch("utils.x_api.requests.get") as mock_get:
            f_free = self._make_fetcher(free_feed)
            self.assertIsNone(f_free.fetch())
            self.assertEqual(f_free.http_error_status, 403)

            # Anonymous (0) and regular Premium callers cannot force-fetch even a shared Archive feed.
            f_anon = self._make_fetcher(feed, {"force": True, "requesting_user_id": 0})
            self.assertIsNone(f_anon.fetch())
            self.assertEqual(f_anon.http_error_status, 403)

            f_prem = self._make_fetcher(feed, {"force": True, "requesting_user_id": self.premium_user.pk})
            self.assertIsNone(f_prem.fetch())
            self.assertEqual(f_prem.http_error_status, 403)
            mock_get.assert_not_called()

    def test_dormant_legacy_feed_paused_until_refreshed_by_within_cap_archive_user(self):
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

        # Over-cap Archive user (3 active X feeds > limit 2) cannot manually wake up the legacy feed.
        for handle in ("one", "two"):
            extra = Feed.objects.create(feed_address="https://twitter.com/%s" % handle)
            UserSubscription.objects.create(user=self.archive_user, feed=extra, active=True)
        UserSubscription.objects.create(user=self.archive_user, feed=legacy, active=True)

        with patch("utils.x_api.requests.get") as mock_get:
            over_cap = self._make_fetcher(
                legacy, {"reader_requested": True, "requesting_user_id": self.archive_user.pk}
            )
            self.assertIsNone(over_cap.fetch())
            self.assertEqual(over_cap.http_error_status, 403)
            mock_get.assert_not_called()

        # Drop back within limit (2) and manual refresh succeeds and unlocks scheduled polling.
        UserSubscription.objects.filter(
            user=self.archive_user, feed__feed_address="https://twitter.com/two"
        ).delete()
        responses = [
            _make_response(200, _sample_user_body(username="oldaccount")),
            _make_response(200, {"data": [_sample_tweet("500")]}),
            _make_response(200, {"data": [_sample_tweet("501")]}),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses):
            woke = self._make_fetcher(
                legacy, {"reader_requested": True, "requesting_user_id": self.archive_user.pk}
            )
            self.assertIsNotNone(woke.fetch())
            scheduled = self._make_fetcher(legacy)
            self.assertIsNotNone(scheduled.fetch())

    def test_profile_cached_author_id_omitted_and_since_id_incremental(self):
        feed = Feed.objects.create(
            feed_address="https://x.com/samuelclay", archive_subscribers=1, fetched_once=False
        )
        responses = [
            _make_response(200, _sample_user_body()),
            _make_response(200, {"data": [_sample_tweet("200"), _sample_tweet("150")]}),
            _make_response(200, {"data": [_sample_tweet("250")]}),
        ]
        with patch("utils.x_api.requests.get", side_effect=responses) as mock_get:
            xml1 = self._make_fetcher(feed).fetch()
            xml2 = self._make_fetcher(feed).fetch()

        self.assertIsNotNone(xml1)
        self.assertIsNotNone(xml2)
        self.assertEqual(mock_get.call_count, 3)

        first_timeline_params = mock_get.call_args_list[1].kwargs["params"]
        self.assertEqual(first_timeline_params["max_results"], FIRST_FETCH_LIMIT)
        self.assertEqual(first_timeline_params["exclude"], "replies,retweets")
        self.assertNotIn("author_id", first_timeline_params["expansions"])
        self.assertNotIn("since_id", first_timeline_params)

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
            self.assertIsNotNone(self._make_fetcher(feed).fetch())
            self.assertEqual(
                twitter_fetch_floor_minutes(feed.feed_address, feed.pk, r=self.fake_redis),
                MIN_FETCH_MINUTES,
            )
            status, fpf = FetchFeed(feed.pk, {}).fetch()

        self.assertEqual(status, FEED_SAME)
        self.assertIsNone(fpf)
        with patch(
            "apps.rss_feeds.models.twitter_fetch_floor_minutes",
            side_effect=lambda addr, fid=None: twitter_fetch_floor_minutes(addr, fid, r=self.fake_redis),
        ):
            interval = feed.get_next_scheduled_update(force=True)
        # Quiet count incremented to 1 -> 240 min floor, overriding Pro boost (PRO_MINUTES_BETWEEN_FETCHES).
        self.assertGreaterEqual(interval, MIN_FETCH_MINUTES * 2)

    def test_since_id_recovers_from_stale_400_and_mstory_fallback(self):
        feed = Feed.objects.create(
            feed_address="https://x.com/mongo_fallback", archive_subscribers=1, fetched_once=False
        )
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
        with patch("utils.x_api.requests.get", side_effect=responses) as mock_get:
            fetcher = self._make_fetcher(feed)
            self.assertIsNone(fetcher.fetch())
            recovered_xml = self._make_fetcher(feed).fetch()

        self.assertEqual(fetcher.http_error_status, 400)
        self.assertEqual(mock_get.call_args_list[1].kwargs["params"]["since_id"], "900")
        self.assertNotIn("since_id", mock_get.call_args_list[2].kwargs["params"])
        self.assertEqual(mock_get.call_args_list[2].kwargs["params"]["max_results"], FIRST_FETCH_LIMIT)
        self.assertIsNotNone(recovered_xml)
        MStory.objects(story_feed_id=feed.pk).delete()

    def test_200_with_errors_and_protected_user_avoid_timeline_call(self):
        missing = Feed.objects.create(
            feed_address="https://x.com/doesnotexist", archive_subscribers=1, fetched_once=False
        )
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

        locked = Feed.objects.create(
            feed_address="https://x.com/lockeduser", archive_subscribers=1, fetched_once=False
        )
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

    def test_daily_feed_post_cap_throttles_hyperactive_account(self):
        feed = Feed.objects.create(
            feed_address="https://x.com/noisy", archive_subscribers=1, fetched_once=False
        )
        self.fake_redis.set(
            "xapi:feed:%s" % feed.pk,
            '{"enabled": true, "day": "%s", "day_posts": %d, "since_id": "10"}'
            % (self.now.strftime("%Y%m%d"), FEED_MAX_POSTS_PER_DAY),
        )
        with patch("utils.twitter_fetcher.utcnow", return_value=self.now), patch(
            "utils.x_api.requests.get"
        ) as mock_get:
            fetcher = self._make_fetcher(feed)
            self.assertIsNone(fetcher.fetch())
        self.assertTrue(fetcher.rate_limited)
        self.assertEqual(fetcher.http_error_status, 429)
        mock_get.assert_not_called()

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
        feed = Feed.objects.create(
            feed_address="https://x.com/samuelclay", archive_subscribers=1, fetched_once=False
        )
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


@override_settings(**BASE_X_SETTINGS)
class Test_XSubscriptionGating(TestCase):
    def setUp(self):
        self.fake_redis = FakeRedis()
        self.premium_user = User.objects.create_user(username="prem_sub", password="pw")
        self.premium_user.profile.is_premium = True
        self.premium_user.profile.save()

        self.archive_user = User.objects.create_user(username="arch_sub", password="pw")
        self.archive_user.profile.is_premium = True
        self.archive_user.profile.is_archive = True
        self.archive_user.profile.save()

    @patch("apps.rss_feeds.models.validate_public_url")
    def test_add_subscription_enforces_tier_token_url_kind_and_feed_cap(self, _mock_validate):
        code, msg, us = UserSubscription.add_subscription(
            self.premium_user, "https://x.com/samuelclay", skip_fetch=True
        )
        self.assertEqual((code, us), (-1, None))
        self.assertIn("Premium Archive", msg)

        with override_settings(X_API_BEARER_TOKEN=None):
            code, msg, us = UserSubscription.add_subscription(
                self.archive_user, "https://x.com/samuelclay", skip_fetch=True
            )
            self.assertEqual((code, us), (-1, None))
            self.assertIn("not currently available", msg)

        code, msg, us = UserSubscription.add_subscription(
            self.archive_user, "https://x.com/i/lists/123", skip_fetch=True
        )
        self.assertEqual((code, us), (-1, None))
        self.assertIn("individual X user", msg)

        # Archive limit is 2 in BASE_X_SETTINGS: allow 2, allow re-adding existing, reject 3rd.
        with patch(
            "apps.rss_feeds.models.Feed.update", autospec=True, side_effect=lambda self, **kw: self
        ), patch("apps.rss_feeds.models.Feed.setup_feed_for_premium_subscribers"), patch(
            "utils.twitter_fetcher.mark_x_feed_enabled"
        ) as mock_enable:
            c1, _, u1 = UserSubscription.add_subscription(
                self.archive_user, "https://x.com/firstuser", folder="", skip_fetch=True
            )
            c2, _, u2 = UserSubscription.add_subscription(
                self.archive_user, "https://x.com/seconduser", folder="", skip_fetch=True
            )
            c_dup, _, _ = UserSubscription.add_subscription(
                self.archive_user, "https://twitter.com/FirstUser", folder="", skip_fetch=True
            )
            c3, msg3, u3 = UserSubscription.add_subscription(
                self.archive_user, "https://x.com/thirduser", folder="", skip_fetch=True
            )

        self.assertEqual((c1, c2, c_dup), (1, 1, 1))
        self.assertEqual(mock_enable.call_count, 2)
        self.assertIsNotNone(u1)
        self.assertIsNotNone(u2)
        self.assertEqual((c3, u3), (-1, None))
        self.assertIn("2", msg3)

        # /reader/add_url rejects non-Archive before creating new_folder.
        from apps.reader.models import UserSubscriptionFolders

        self.client.force_login(self.premium_user)
        with patch("apps.reader.views.validate_public_url"):
            resp = self.client.post(
                "/reader/add_url",
                {"url": "https://x.com/samuelclay", "new_folder": "ShouldNotExist"},
            )
        self.assertEqual(resp.json()["code"], -1)
        self.assertFalse(UserSubscriptionFolders.objects.filter(user=self.premium_user).exists())

    @patch("apps.rss_feeds.models.validate_public_url")
    def test_get_feed_from_url_canonicalizes_and_reuses_legacy_twitter_feed(self, _mock_validate):
        legacy = Feed.objects.create(feed_address="https://twitter.com/samuelclay")
        with patch("apps.rss_feeds.models.feedfinder_forman.find_feeds") as mock_finder:
            found = Feed.get_feed_from_url("https://x.com/SamuelClay?s=21", user=self.archive_user)
            self.assertEqual(found.pk, legacy.pk)
            mock_finder.assert_not_called()

            with patch(
                "apps.rss_feeds.models.Feed.update", autospec=True, side_effect=lambda self, **kw: self
            ) as mock_update:
                created = Feed.get_feed_from_url("https://x.com/BrandNewUser/?s=21", user=self.archive_user)
            self.assertEqual(created.feed_address, "https://x.com/brandnewuser")
            self.assertEqual(created.feed_link, "https://x.com/brandnewuser")
            self.assertTrue(mock_update.call_args.kwargs["reader_requested"])
            self.assertEqual(mock_update.call_args.kwargs["requesting_user_id"], self.archive_user.pk)
            mock_finder.assert_not_called()

    @patch("apps.rss_feeds.views.validate_public_url")
    def test_exception_change_feed_address_blocks_non_archive_user(self, _mock_validate):
        feed = Feed.objects.create(feed_address="https://example.com/rss")
        UserSubscription.objects.create(user=self.premium_user, feed=feed, active=True)
        self.client.force_login(self.premium_user)
        response = self.client.post(
            "/rss_feeds/exception_change_feed_address",
            {"feed_id": feed.pk, "feed_address": "https://x.com/samuelclay"},
        )
        data = response.json()
        self.assertEqual(data["code"], -1)
        self.assertIn("Premium Archive", data["message"])
