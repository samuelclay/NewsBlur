import datetime
import os
import re
import tempfile
import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.test.client import Client
from prometheus_client import multiprocess, values
from prometheus_client.parser import text_string_to_metric_families

from apps.profile.models import Profile
from apps.reorganize import rollout, usage
from apps.reorganize.apply import ALREADY_APPLIED
from apps.reorganize.generate import UNCHANGED
from apps.reorganize.models import (
    APPLIED,
    APPLYING,
    FAILED,
    PROPOSAL_EXPIRED,
    READY,
    REPLACED,
    UNDONE,
    WORKING,
    MReorganizePromptDay,
    MReorganizeProposal,
)
from apps.reorganize.team_scope import NOT_ALLOWED, TEAM_INACTIVE, TEAM_MOVING
from apps.statistics.models import MStatistics
from apps.statistics.rllm_costs import RLLMCosts
from apps.statistics.rscrapingbee import RScrapingBee


@override_settings(OAUTH_METRICS_TOKEN="test-monitor")
class Test_KasaroMonitor(TestCase):
    def test_only_the_scraper_can_read_destination_stats(self):
        self.assertEqual(self.client.get("/monitor/kasaro-usage").status_code, 403)

    def test_scrape_does_not_republish_private_metrics_on_each_gunicorn_worker(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, PROMETHEUS_MULTIPROC_DIR=directory
        ), patch.object(values, "ValueClass", values.MultiProcessValue()):
            response = self.client.get(
                "/monitor/kasaro-usage", HTTP_AUTHORIZATION="OAuthMetrics test-monitor"
            )
            self.assertContains(response, "kasaro_estimated_used_bytes")
            worker = multiprocess.MultiProcessCollector(None, path=directory)
            self.assertFalse(any(metric.name.startswith("kasaro_") for metric in worker.collect()))

    def test_estimate_spans_midnight_and_expires_with_the_grant(self):
        from apps.monitor.views import newsblur_kasaro as monitor

        db = RScrapingBee._redis()
        start = datetime.date(2002, 1, 1)
        end = datetime.date(2002, 3, 2)
        first = "kasaroBytes:2002-01-01"
        last = "kasaroBytes:2002-03-01"
        traffic = "kasaroTraffic:2002-03-01"
        calls = "kasaroCalls:2002-03-01"
        self.addCleanup(db.delete, first, last, traffic, calls)
        db.hset(first, "feed", 100000000000)
        db.hset(last, "webfeed", 2000000)
        db.hset(traffic, mapping={"overhead": 12000, "measured": 1})
        db.hset(calls, mapping={"webfeed:200": 1, "feed:error": 1})

        def scrape(now):
            with patch.object(monitor, "utcnow", return_value=now):
                response = self.client.get(
                    "/monitor/kasaro-usage", HTTP_AUTHORIZATION="OAuthMetrics test-monitor"
                )
            self.assertEqual(response.status_code, 200)
            return {
                sample.name: sample.value
                for family in text_string_to_metric_families(response.content.decode())
                for sample in family.samples
                if not sample.labels
            }

        with patch.object(monitor, "START", start), patch.object(monitor, "END", end):
            metrics = scrape(datetime.datetime(2002, 3, 1, 12))
            used = 100000000000 + 2000000 + 12000 + 16384
            self.assertEqual(metrics["kasaro_estimated_used_bytes"], used)
            self.assertEqual(metrics["kasaro_estimated_remaining_bytes"], 250000000000 - used)
            self.assertAlmostEqual(
                metrics["kasaro_forecast_bytes"], used + (used - 100000000000) / 13, places=3
            )
            self.assertEqual(scrape(datetime.datetime(2002, 3, 2))["kasaro_estimated_remaining_bytes"], 0)


class Test_ScrapingBeeMonitor(TestCase):
    """The /monitor/scrapingbee-usage Prometheus endpoint in apps/monitor/views/newsblur_scrapingbee.py."""

    def setUp(self):
        self.client = Client()
        self.r = RScrapingBee._redis()
        self._delete_keys()

    def tearDown(self):
        self._delete_keys()

    def _delete_keys(self):
        for pattern in (
            "sbCalls:*",
            "sbCredits:*",
            "sbDomains:*",
            "sbDomainCredits:*",
            "sbUsage",
            "sbUserCredits:*",
            "sbUsersCharged:*",
            "sbUserBudget",
        ):
            for key in self.r.scan_iter(match=pattern):
                self.r.delete(key)

    @patch("apps.monitor.views.newsblur_scrapingbee.RScrapingBee.get_account_usage")
    def test_exports_calls_credits_domains_and_account_usage(self, mock_usage):
        mock_usage.return_value = {
            "used": 918881,
            "max": 1020348,
            "remaining": 101467,
            "used_pct": 90.1,
            "concurrency": 1,
            "max_concurrency": 100,
            "renewal": "2026-09-30T10:28:41",
            "days_to_renewal": 20.5,
        }
        RScrapingBee.record("feed", 200, url="https://www.example.com/feed.xml", credits=1)
        RScrapingBee.record("original_story", 500, url="https://news.example.org/story", credits=0)

        response = self.client.get("/monitor/scrapingbee-usage")

        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn('scrapingbee_usage{metric="calls_today",source="feed",status="200"} 1', body)
        self.assertIn(
            'scrapingbee_usage{metric="calls_today",source="original_story",status="500"} 1',
            body,
        )
        self.assertIn('scrapingbee_usage{metric="calls_today_total"} 2', body)
        self.assertIn('scrapingbee_usage{metric="credits_today",source="feed"} 1', body)
        self.assertIn('scrapingbee_usage{metric="credits_today_total"} 1', body)
        self.assertIn('scrapingbee_usage{metric="domain_credits",host="example.com"} 1', body)
        self.assertIn('scrapingbee_usage{metric="domain_requests",host="example.com"} 1', body)
        self.assertIn('scrapingbee_usage{metric="credits_used"} 918881', body)
        self.assertIn('scrapingbee_usage{metric="credits_max"} 1020348', body)
        self.assertIn('scrapingbee_usage{metric="credits_remaining"} 101467', body)
        self.assertIn('scrapingbee_usage{metric="credits_used_pct"} 90.1', body)
        self.assertIn('scrapingbee_usage{metric="days_to_renewal"} 20.5', body)
        self.assertIn('scrapingbee_usage{metric="credits_per_day_remaining"} 4949', body)
        self.assertIn('scrapingbee_usage{metric="user_budget"} ', body)
        self.assertIn('scrapingbee_usage{metric="users_charged_period"} 0', body)
        self.assertIn('scrapingbee_usage{metric="users_over_budget"} 0', body)

    @patch(
        "apps.monitor.views.newsblur_scrapingbee.RScrapingBee.get_account_usage",
        return_value={},
    )
    def test_renders_without_account_usage(self, mock_usage):
        response = self.client.get("/monitor/scrapingbee-usage")

        self.assertEqual(response.status_code, 200)
        body = response.content.decode("utf-8")
        self.assertIn('scrapingbee_usage{metric="calls_today_total"} 0', body)
        self.assertNotIn('metric="credits_used"', body)


class Test_ClassifiersMonitor(TestCase):
    """The /monitor/classifiers Prometheus endpoint in apps/monitor/views/newsblur_classifiers.py."""

    def setUp(self):
        from apps.analyzer.models import MClassifierPrompt
        from apps.profile.models import Profile

        self.client = Client()
        MClassifierPrompt.objects.delete()
        self.addCleanup(MClassifierPrompt.objects.delete)
        plans = {
            "nlfree": {},
            "nlpremium": dict(is_premium=True),
            "nlarchive": dict(is_premium=True, is_archive=True),
            "nlpro": dict(is_premium=True, is_archive=True, is_pro=True),
        }
        for username, flags in plans.items():
            user = User.objects.create_user(
                username=username, password="x", email="%s@example.com" % username
            )
            Profile.objects.filter(user=user).update(
                **dict(dict(is_premium=False, is_archive=False, is_pro=False), **flags)
            )
            MClassifierPrompt.objects.create(
                user_id=user.pk, feed_id=1, prompt="sports", classifier_type="focus"
            )
            if username == "nlpro":
                MClassifierPrompt.objects.create(
                    user_id=user.pk, feed_id=2, prompt="cats", classifier_type="focus", include_images=True
                )

    def test_natural_language_classifiers_and_their_accounts_by_plan(self):
        """Pro sets is_archive too, and an account with two classifiers is one account."""
        body = self.client.get("/monitor/classifiers").content.decode("utf-8")
        for line in (
            'classifiers{classifier="natural_language_text",scope="natural_language"} 4',
            'classifiers{classifier="natural_language_image",scope="natural_language"} 1',
            'classifiers{classifier="natural_language_accounts",scope="natural_language",plan="free"} 1',
            'classifiers{classifier="natural_language_accounts",scope="natural_language",plan="premium"} 1',
            'classifiers{classifier="natural_language_accounts",scope="natural_language",plan="archive"} 1',
            'classifiers{classifier="natural_language_accounts",scope="natural_language",plan="pro"} 1',
        ):
            self.assertIn(line, body)


class Test_LLMCostsMonitor(TestCase):
    """The /monitor/llm-costs Prometheus endpoint in apps/monitor/views/newsblur_llm_costs.py."""

    def setUp(self):
        self.client = Client()
        # tests.py: A prefix of its own keeps this test out of the shared dev LLM stats.
        self.prefix = "LLMTEST%s" % uuid.uuid4().hex[:8]
        prefix_patch = patch.object(RLLMCosts, "KEY_PREFIX", self.prefix)
        prefix_patch.start()
        self.addCleanup(prefix_patch.stop)
        self.addCleanup(self._delete_keys)
        # tests.py: Recording AI filter usage spends AI credits too, under keys of the test's own.
        from apps.analyzer.test_ai_credits import isolate_ai_credits

        isolate_ai_credits(self)
        self.user = User.objects.create_user(
            username="jevreader", password="x", email="jevreader@example.com"
        )

    def _delete_keys(self):
        r = RLLMCosts._get_redis()
        for key in r.scan_iter(match=self.prefix + ":*"):
            r.delete(key)

    def test_ai_filter_usage_is_exported_by_provider_and_reader(self):
        """Grafana sees Jev's spend and which readers drive it, by user id: the endpoint is
        scraped without a login, so it never carries usernames."""
        from utils.llm_costs import LLMCostTracker
        from utils.llm_models import JEV_MODEL

        with patch("apps.monitor.models.MLLMCost.save"):
            for feature, tokens in (("story_classification", 4000), ("vision_classification", 3000)):
                LLMCostTracker.record_usage(
                    provider="openrouter",
                    model=JEV_MODEL,
                    feature=feature,
                    input_tokens=tokens,
                    user_id=self.user.pk,
                )

        body = self.client.get("/monitor/llm-costs").content.decode("utf-8")

        self.assertIn('llm_costs{metric="requests",provider="openrouter",period="daily"} 2', body)
        label = 'classifier="user",user_id="%s"' % self.user.pk
        self.assertIn('llm_costs{metric="cost_usd",%s} 0.000294' % label, body)
        self.assertIn('llm_costs{metric="text_requests",%s} 1' % label, body)
        self.assertIn('llm_costs{metric="image_requests",%s} 1' % label, body)
        self.assertNotIn("jevreader", body)

    def test_only_the_heaviest_readers_are_listed(self):
        """The table lists the readers who cost the most, so a scrape doesn't grow with every
        reader who has an AI filter."""
        for user_id, cost in ((101, 0.002), (102, 0.009), (103, 0.004)):
            RLLMCosts.record(
                provider="openrouter",
                model="typesafe/jev-1.14",
                feature="story_classification",
                input_tokens=1000,
                output_tokens=0,
                cost_usd=cost,
                user_id=user_id,
            )

        self.assertEqual(list(RLLMCosts.get_classifier_user_stats(days=30, limit=2)), [102, 103])


class Test_LLMCostPricing(TestCase):
    """Model prices in utils/llm_costs.py for the models named in utils/llm_models.py."""

    def test_every_current_model_has_a_price_and_provider(self):
        from utils import llm_models
        from utils.llm_costs import MODEL_PRICING, MODEL_PROVIDERS

        current_models = {
            llm_models.ANTHROPIC_MODEL: "anthropic",
            llm_models.ANTHROPIC_CHAT_MODEL: "anthropic",
            llm_models.ANTHROPIC_ARCHIVE_MODEL: "anthropic",
            llm_models.OPENAI_MODEL: "openai",
            llm_models.GOOGLE_MODEL: "google",
            llm_models.XAI_MODEL: "xai",
            llm_models.JEV_MODEL: "openrouter",
        }
        for model, provider in current_models.items():
            self.assertIn(model, MODEL_PRICING, f"{model} has no price, so its usage records $0")
            self.assertEqual(MODEL_PROVIDERS.get(model), provider)

    def test_flat_priced_model(self):
        from utils.llm_costs import LLMCostTracker

        cost = LLMCostTracker.calculate_cost("claude-sonnet-5-5", 1_000_000, 1_000_000)
        self.assertAlmostEqual(cost, 2.00 + 10.00)

    def test_haiku_5_5_short_prompt_uses_base_rates(self):
        from utils.llm_costs import LLMCostTracker

        cost = LLMCostTracker.calculate_cost("claude-haiku-5-5", 100_000, 1_000)
        self.assertAlmostEqual(cost, 100_000 / 1_000_000 * 0.10 + 1_000 / 1_000_000 * 0.50)

    def test_haiku_5_5_long_prompt_bills_whole_request_at_long_context_rates(self):
        from utils.llm_costs import LLMCostTracker

        cost = LLMCostTracker.calculate_cost("claude-haiku-5-5", 100_001, 1_000)
        self.assertAlmostEqual(cost, 100_001 / 1_000_000 * 0.50 + 1_000 / 1_000_000 * 2.50)

    def test_grok_4_7_doubles_at_200k_prompt_tokens(self):
        from utils.llm_costs import LLMCostTracker

        below = LLMCostTracker.calculate_cost("grok-4.7", 199_999, 1_000)
        at_threshold = LLMCostTracker.calculate_cost("grok-4.7", 200_000, 1_000)
        self.assertAlmostEqual(below, 199_999 / 1_000_000 * 2.00 + 1_000 / 1_000_000 * 6.00)
        self.assertAlmostEqual(at_threshold, 200_000 / 1_000_000 * 4.00 + 1_000 / 1_000_000 * 12.00)


class Test_RedListenMonitor(TestCase):
    """The /monitor/redlisten Prometheus endpoint in apps/monitor/views/newsblur_redlisten.py."""

    def test_exports_usage_spend_by_kind_and_the_month_end_projection(self):
        import datetime

        from apps.rss_feeds.fake_redis import FakeRedis
        from utils.redlisten import RedListenBudget

        # tests.py: the start of a day with ten days of the month left, so the projection is the month's 120
        # requests plus ten more days at the last day's 15.
        ten_days_left = datetime.datetime(2026, 11, 21)
        fake_redis = FakeRedis()
        with patch("utils.redlisten.utcnow", return_value=ten_days_left):
            budget = RedListenBudget(r=fake_redis)
            fake_redis.hset(budget.usage_key(), mapping={"requests": 120, "results": 4500})
            fake_redis.hset(budget.spend_key(), mapping={"scheduled_requests": 6, "one_off_requests": 9})

            with patch("apps.monitor.views.newsblur_redlisten.redis.Redis", return_value=fake_redis):
                response = self.client.get("/monitor/redlisten")

        body = response.content.decode()
        self.assertEqual(response.status_code, 200)
        self.assertIn('redlisten{metric="requests_used"} 120', body)
        self.assertIn('redlisten{metric="today_requests",kind="one_off"} 9', body)
        self.assertIn('redlisten{metric="last_day_requests",kind="scheduled"}', body)
        self.assertIn(
            'redlisten{metric="projected_month_requests"} 270', [line.strip() for line in body.splitlines()]
        )


class Test_XApiMonitor(TestCase):
    """The /monitor/x-api Prometheus endpoint in apps/monitor/views/newsblur_x_api.py."""

    def test_exports_budget_spend_by_kind_projection_and_cached_credits(self):
        import datetime

        from apps.rss_feeds.fake_redis import FakeRedis
        from utils.x_api import XApiBudget

        ten_days_left = datetime.datetime(2026, 11, 21)
        fake_redis = FakeRedis()
        with self.settings(X_API_MONTHLY_BUDGET_CENTS=5000, X_API_BACKGROUND_SHARE=0.90), patch(
            "utils.x_api.utcnow", return_value=ten_days_left
        ):
            budget = XApiBudget(r=fake_redis)
            fake_redis.hset(
                budget.usage_key(), mapping={"mills": 1200, "posts": 200, "users": 20, "requests": 40}
            )
            fake_redis.hset(
                budget.spend_key(),
                mapping={
                    "scheduled_mills": 50,
                    "scheduled_posts": 10,
                    "one_off_mills": 100,
                    "one_off_posts": 20,
                },
            )
            budget.save_cached_credits({"total_balance": 48.25})

            with patch("apps.monitor.views.newsblur_x_api.redis.Redis", return_value=fake_redis):
                response = self.client.get("/monitor/x-api")

        body = response.content.decode()
        lines = [line.strip() for line in body.splitlines()]
        self.assertEqual(response.status_code, 200)
        self.assertIn('x_api{metric="cents_used"} 120.0', lines)
        self.assertIn('x_api{metric="cents_limit"} 5000.0', lines)
        self.assertIn('x_api{metric="cents_background_cap"} 4500.0', lines)
        self.assertIn('x_api{metric="today_cents",kind="one_off"} 10.0', lines)
        self.assertIn('x_api{metric="projected_month_cents"} 270.0', lines)
        self.assertIn('x_api{metric="credit_balance_usd"} 48.2500', lines)

        # Every x_api{metric=...} and event=... queried in newsblur_dashboard.json must be emitted.
        import json as _json
        import os
        import re

        dashboard_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
            "docker",
            "grafana",
            "dashboards",
            "newsblur_dashboard.json",
        )
        with open(dashboard_path, "r", encoding="utf-8") as fh:
            dashboard = _json.load(fh)
        exprs = [
            target["expr"]
            for panel in dashboard.get("panels", [])
            for target in panel.get("targets", [])
            if "x_api{" in (target.get("expr") or "")
        ]
        self.assertGreater(len(exprs), 0)
        selector_re = re.compile(r"x_api\{([^}]+)\}")
        label_re = re.compile(r'([a-z_]+)="([^"]+)"')
        for expr in exprs:
            for selector in selector_re.findall(expr):
                labels = dict(label_re.findall(selector))
                expected_fragments = ['%s="%s"' % (k, v) for k, v in labels.items()]
                self.assertTrue(
                    any(
                        line.startswith("x_api{") and all(frag in line for frag in expected_fragments)
                        for line in lines
                    ),
                    "Grafana selector x_api{%s} missing from /monitor/x-api output" % selector,
                )

    def test_exports_event_counters_with_rolling_24h_blend(self):
        import datetime
        from unittest.mock import MagicMock

        import requests as req_lib

        from apps.rss_feeds.fake_redis import FakeRedis
        from apps.rss_feeds.models import Feed
        from utils.twitter_fetcher import (
            FEED_DAY_POSTS_KEY,
            FEED_LOCK_KEY,
            FEED_MAX_POSTS_PER_DAY,
            TwitterFetcher,
        )
        from utils.x_api import XApiBudget, XApiClient

        def _resp(status, body):
            r = MagicMock()
            r.status_code = status
            r.headers = {}
            r.json.return_value = body
            return r

        midday = datetime.datetime(2026, 12, 8, 12, 0, 0)
        yesterday = midday - datetime.timedelta(days=1)
        fake_redis = FakeRedis()
        with self.settings(
            DEBUG=False,
            X_API_BEARER_TOKEN="tok",
            X_API_MONTHLY_BUDGET_CENTS=5000,
            X_API_BACKGROUND_SHARE=0.90,
            X_API_REQUESTS_PER_MINUTE=60,
        ), patch("utils.x_api.utcnow", return_value=midday), patch(
            "utils.twitter_fetcher.utcnow", return_value=midday
        ):
            budget = XApiBudget(r=fake_redis, now=midday)
            # Yesterday had 4 upstream 429s -> at noon UTC, half (2) blends into rolling 24h.
            budget.record_event("upstream_429", count=4, day=yesterday)

            client = XApiClient(budget=budget, bearer_token="tok")
            with patch(
                "utils.x_api.requests.get",
                side_effect=[
                    _resp(429, {"title": "Too Many Requests"}),
                    _resp(502, {"title": "Bad Gateway"}),
                    _resp(404, {"title": "Not Found"}),
                    _resp(200, {"errors": [{"title": "Not Found Error"}]}),
                    req_lib.ConnectTimeout("timeout"),
                ],
            ):
                client.get_user_by_username("u1")
                client.get_user_by_username("u2")
                client.get_user_by_username("u3")
                client.get_user_by_username("u4")
                client.get_user_by_username("u5")

            # Local RPM cap and HTTP 402 cooldown.
            with self.settings(X_API_REQUESTS_PER_MINUTE=1), patch.object(
                budget, "reserve_minute_slot", return_value=False
            ):
                client.get_user_by_username("u_rpm")
            with patch("utils.x_api.requests.get", return_value=_resp(402, {"detail": "CreditsDepleted"})):
                client.get_user_by_username("u_402")
            # Second call during 402 cooldown also records credits_exhausted_402 without HTTP.
            client.get_user_by_username("u_402_cool")
            fake_redis.delete("xapi:credits_exhausted")

            # Budget cap denial.
            with patch.object(budget, "reserve", return_value=None):
                client.get_user_by_username("u_budget")

            # Fetcher-level events: lock skipped, daily cap, cache miss/hit, ok_posts, 304 empty.
            feed = Feed.objects.create(
                feed_address="https://x.com/ev_acct", feed_title="@ev_acct on X", active_subscribers=1
            )
            fake_redis.set(FEED_LOCK_KEY % feed.pk, "other", ex=60)
            TwitterFetcher(feed, client=client, r=fake_redis).fetch()
            fake_redis.delete(FEED_LOCK_KEY % feed.pk)

            with patch(
                "utils.x_api.requests.get",
                side_effect=[
                    _resp(200, {"data": {"id": "77", "username": "ev_acct", "name": "Ev"}}),
                    _resp(
                        200, {"data": [{"id": "500", "text": "hello", "created_at": "2026-12-08T10:00:00Z"}]}
                    ),
                    _resp(200, {"meta": {"result_count": 0}}),
                ],
            ):
                f1 = TwitterFetcher(feed, client=client, r=fake_redis)
                self.assertIsNotNone(f1.fetch())
                f1.commit_state()
                f2 = TwitterFetcher(feed, client=client, r=fake_redis)
                self.assertIsNone(f2.fetch())
                self.assertTrue(f2.not_modified)

            fake_redis.hset(
                FEED_DAY_POSTS_KEY % (feed.pk, midday.strftime("%Y%m%d")),
                mapping={"posts": FEED_MAX_POSTS_PER_DAY},
            )
            TwitterFetcher(feed, client=client, r=fake_redis).fetch()

            with patch("apps.monitor.views.newsblur_x_api.redis.Redis", return_value=fake_redis):
                response = self.client.get("/monitor/x-api")

        lines = [line.strip() for line in response.content.decode().splitlines()]
        self.assertIn('x_api{metric="today_events",event="upstream_429"} 1', lines)
        self.assertIn('x_api{metric="last_day_events",event="upstream_429"} 3', lines)
        self.assertIn('x_api{metric="today_events",event="local_rpm_429"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="daily_feed_cap_429"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="budget_cap"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="credits_exhausted_402"} 2', lines)
        self.assertIn('x_api{metric="today_events",event="error_4xx"} 2', lines)
        self.assertIn('x_api{metric="today_events",event="error_5xx"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="timeout_network"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="fetch_lock_skipped"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="profile_cache_miss"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="profile_cache_hit"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="fetch_ok_posts"} 1', lines)
        self.assertIn('x_api{metric="today_events",event="fetch_not_modified_304"} 1', lines)

    def test_exports_live_vs_legacy_feeds_plans_and_billed_revenue_including_churned_spender(self):
        from apps.analyzer import ai_credits
        from apps.analyzer.test_ai_credits import isolate_ai_credits
        from apps.reader.models import UserSubscription
        from apps.rss_feeds.fake_redis import FakeRedis
        from apps.rss_feeds.models import Feed
        from utils.twitter_fetcher import FEED_STATE_KEY

        isolate_ai_credits(self)
        fake_redis = FakeRedis()

        def _make_user(
            username, premium=False, archive=False, pro=False, billing=True, stripe_id="cus_1", limit=None
        ):
            u = User.objects.create_user(username=username, password="pw")
            p = u.profile
            p.is_premium = premium
            p.is_archive = archive
            p.is_pro = pro
            p.is_usage_billing = billing
            p.stripe_id = stripe_id
            p.usage_billing_limit = limit
            p.save()
            return u

        # Pro sets is_archive and is_premium too; must be counted strictly under plan="pro".
        u_pro = _make_user("xmon_pro", premium=True, archive=True, pro=True)
        u_free = _make_user("xmon_free", limit=1)  # $1/mo cap -> 100 credits; free has 0 included
        u_churned = _make_user("xmon_churned", premium=False)
        u_no_stripe = _make_user("xmon_nostripe", stripe_id="")
        u_unbilled = _make_user("xmon_unbilled", billing=False)
        u_legacy_only = _make_user("xmon_legacy_only", premium=True)

        live_shared = Feed.objects.create(
            feed_address="https://x.com/shared_live", fetched_once=True, has_feed_exception=False
        )
        live_errored = Feed.objects.create(
            feed_address="https://twitter.com/err_live", fetched_once=True, has_feed_exception=True
        )
        legacy_paused = Feed.objects.create(
            feed_address="https://twitter.com/old_dormant", fetched_once=True, has_feed_exception=True
        )
        non_user_x = Feed.objects.create(feed_address="https://x.com/i/lists/12345", fetched_once=False)
        rss_feed = Feed.objects.create(feed_address="https://example.com/feed.xml", fetched_once=True)

        fake_redis.set(FEED_STATE_KEY % live_shared.pk, '{"enabled": true}')
        fake_redis.set(FEED_STATE_KEY % live_errored.pk, '{"enabled": true}')

        # u_pro follows live_shared + live_errored + non-user X + RSS (2 live subs).
        UserSubscription.objects.create(user=u_pro, feed=live_shared, active=True)
        UserSubscription.objects.create(user=u_pro, feed=live_errored, active=True)
        UserSubscription.objects.create(user=u_pro, feed=non_user_x, active=True)
        UserSubscription.objects.create(user=u_pro, feed=rss_feed, active=True)
        # u_free follows live_shared (active) + muted live_errored (inactive -> excluded).
        UserSubscription.objects.create(user=u_free, feed=live_shared, active=True)
        UserSubscription.objects.create(user=u_free, feed=live_errored, active=False)
        # u_no_stripe and u_unbilled excluded from billed counts.
        UserSubscription.objects.create(user=u_no_stripe, feed=live_shared, active=True)
        UserSubscription.objects.create(user=u_unbilled, feed=live_shared, active=True)
        # u_legacy_only only has dormant pre-v2 Twitter feed -> legacy_paused_feeds=1, not live.
        UserSubscription.objects.create(user=u_legacy_only, feed=legacy_paused, active=True)

        # Spend X credits:
        # - u_free: 140 posts * $0.01 = $1.40 (140 credits) hits $1.00 limit (overage capped at $1.00).
        # - u_pro: 10 posts * $0.01 = $0.10 (10 credits), inside 1,000 included Pro allowance ($0 overage).
        # - u_churned: 1 post + 1 photo post = $0.03 (3 credits, 100% overage), then turns billing OFF.
        with patch("apps.profile.tasks.EmailAICreditsPaused.delay"), patch(
            "apps.profile.tasks.ChargeAICreditOverage.delay"
        ):
            ai_credits.spend_x(u_free.pk, live_shared.pk, posts=140, charge_id="chg_free")
            ai_credits.spend_x(u_pro.pk, live_shared.pk, posts=10, charge_id="chg_pro")
            ai_credits.spend_x(u_churned.pk, live_shared.pk, posts=2, media_posts=1, charge_id="chg_churn")
        u_churned.profile.is_usage_billing = False
        u_churned.profile.save()

        import redis as real_redis
        from django.conf import settings as django_settings

        orig_redis_cls = real_redis.Redis

        def _route_redis(*args, **kwargs):
            if kwargs.get("connection_pool") is django_settings.REDIS_FEED_UPDATE_POOL:
                return fake_redis
            return orig_redis_cls(*args, **kwargs)

        with patch("apps.monitor.views.newsblur_x_api.redis.Redis", side_effect=_route_redis):
            response = self.client.get("/monitor/x-api")

        lines = [line.strip() for line in response.content.decode().splitlines()]
        self.assertEqual(response.status_code, 200)
        # 3 currently active usage-billing profiles with stripe_id: u_pro, u_free, u_legacy_only.
        self.assertIn('x_api{metric="users_usage_billing_total"} 3', lines)
        self.assertIn('x_api{metric="active_feeds"} 2', lines)
        self.assertIn('x_api{metric="active_feeds_errored"} 1', lines)
        self.assertIn('x_api{metric="legacy_paused_feeds"} 1', lines)
        self.assertIn('x_api{metric="active_subscriptions"} 3', lines)
        self.assertIn('x_api{metric="avg_subs_per_feed"} 1.50', lines)
        self.assertIn('x_api{metric="users_with_x_feeds",plan="pro"} 1', lines)
        self.assertIn('x_api{metric="users_with_x_feeds",plan="archive"} 0', lines)
        self.assertIn('x_api{metric="users_with_x_feeds",plan="premium"} 0', lines)
        self.assertIn('x_api{metric="users_with_x_feeds",plan="free"} 1', lines)
        # All 3 spenders counted including u_churned.
        self.assertIn('x_api{metric="users_spending_x_month"} 3', lines)
        self.assertIn('x_api{metric="users_at_limit"} 1', lines)
        # Gross: $1.40 + $0.10 + $0.03 = $1.53 = 153.00 cents.
        # Overage: $1.00 (capped at u_free's $1 limit) + $0 + $0.03 = $1.03 = 103.00 cents.
        # Included/absorbed remainder: 50.00 cents.
        self.assertIn('x_api{metric="billed_x_cents"} 153.00', lines)
        self.assertIn('x_api{metric="billed_x_overage_cents"} 103.00', lines)
        self.assertIn('x_api{metric="billed_x_included_cents"} 50.00', lines)
        self.assertIn('x_api{metric="billed_x_credits"} 153', lines)
        self.assertIn('x_api{metric="billed_x_posts"} 152', lines)
        self.assertIn('x_api{metric="billed_x_media_posts"} 1', lines)
        self.assertIn('x_api{metric="billed_x_lookups"} 0', lines)


# The moment the Reorganize with AI tests read the gauges at, years from any document another test
# module writes to the shared test MongoDB, so only this class's runs fall inside its windows.
REORGANIZE_NOW = datetime.datetime(2031, 3, 15, 12, 0)


def ago(**delta):
    return REORGANIZE_NOW - datetime.timedelta(**delta)


def entries(prefix, count):
    """`count` proposal entries with ids like apps/reorganize/derive.py numbers them."""
    return [{"id": "%s%d" % (prefix, index), "feed_id": 900 + index} for index in range(1, count + 1)]


def run_stats(sites, batches, skipped_batches, input_tokens, output_tokens, cost=0.0):
    """A run's stats as generate_proposal() in apps/reorganize/generate.py counts them."""
    return {
        "sites": sites,
        "batches": batches,
        "skipped_batches": skipped_batches,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost": cost,
    }


class ReorganizeGauges:
    """Reads the /monitor/reorganize gauges (apps/monitor/views/newsblur_reorganize.py) at a moment."""

    def gauges(self, now=REORGANIZE_NOW):
        with patch.object(usage, "clock", lambda: now):
            response = self.client.get("/monitor/reorganize")
        self.assertEqual(response.status_code, 200)
        gauges = {}
        for line in response.content.decode().splitlines():
            match = re.fullmatch(r"reorganize\{(.*)\} (\S+)", line)
            if match:
                gauges[frozenset(re.findall(r'(\w+)="([^"]*)"', match.group(1)))] = float(match.group(2))
        return gauges

    def value(self, gauges, **labels):
        return gauges.get(frozenset(labels.items()))


class Test_ReorganizeMonitor(ReorganizeGauges, TestCase):
    """The /monitor/reorganize Prometheus endpoint in apps/monitor/views/newsblur_reorganize.py, over a
    day of Reorganize with AI runs by three readers on different plans."""

    def setUp(self):
        self.archive = self.make_reader("reorganize_monitor_archive", is_archive=True)
        self.pro = self.make_reader("reorganize_monitor_pro", is_pro=True)
        self.free = self.make_reader("reorganize_monitor_free")

        # The Archive reader applied a proposal three hours old, rejecting one move, one folder change,
        # the unsubscribe of one dead site and one suggested site, and has a run working now.
        self.add_run(
            self.archive,
            level="reorganize",
            status=APPLIED,
            find_dead=True,
            find_sites=True,
            max_folder_sites=120,
            instructions="Keep the news sites apart",
            created=ago(hours=3),
            finished=ago(hours=3) + datetime.timedelta(seconds=120),
            applied_date=ago(hours=2),
            stats=run_stats(
                40, batches=2, skipped_batches=1, input_tokens=1000, output_tokens=200, cost=0.05
            ),
            proposal={
                "folders": {},
                "moves": entries("m", 5),
                "ops": [
                    {"id": "op1", "type": "create", "folder": "n0"},
                    {"id": "op2", "type": "rename", "folder": "e0"},
                    {"id": "op3", "type": "nest", "folder": "e1"},
                ],
                "dead": [
                    {"id": "d1", "feed_id": 801, "suggest": "mute"},
                    {"id": "d2", "feed_id": 802, "suggest": "unsubscribe"},
                    {"id": "d3", "feed_id": 803, "suggest": "unsubscribe"},
                ],
                # a4 is for the new folder op1 creates, which the result shows was dropped.
                "adds": [
                    {"id": "a1", "feed_id": 901, "to": "e0"},
                    {"id": "a2", "feed_id": 902, "to": "e0"},
                    {"id": "a3", "feed_id": 903, "to": "e1"},
                    {"id": "a4", "feed_id": 904, "to": "n0"},
                ],
            },
            # m4 is a copy the reader accepted and m5 a copy they never accepted.
            decisions={
                "moves": {
                    "m2": {"arrive": False},
                    "m4": {"arrive": True, "leave": False},
                    "m5": {"leave": False},
                },
                "ops": {"op2": False},
                "dead": {"d2": "keep"},
                "adds": {"a2": False},
            },
            result={
                "moved": 1,
                "copied": 1,
                "muted": 1,
                "unsubscribed": 1,
                "added": 1,
                "skipped": [
                    {"id": "m3", "reason": "feed_not_in_folder"},
                    {"id": "op3", "reason": "name_taken"},
                    {"id": "a3", "reason": "site_limit"},
                ],
            },
        )
        self.add_run(
            self.archive, level="fresh", status=WORKING, max_folder_sites=100, created=ago(minutes=10)
        )
        # An apply that started an hour ago and never finished, of a proposal made days ago.
        self.add_run(
            self.archive,
            level="reorganize",
            status=APPLYING,
            created=ago(days=3),
            finished=ago(days=3) + datetime.timedelta(seconds=60),
            applied_date=ago(hours=1),
            proposal={"folders": {}, "moves": entries("m", 3), "ops": [], "dead": []},
        )
        # A run from the day before, outside every 24 hour count.
        self.add_run(
            self.archive,
            level="tidy",
            status=READY,
            created=ago(days=2),
            finished=ago(days=2) + datetime.timedelta(seconds=10),
            stats=run_stats(900, batches=9, skipped_batches=9, input_tokens=99999, output_tokens=9999),
        )

        # The free reader's first run stalled, then they got a tidy proposal and revised it, saving a
        # decision on the revision an hour ago.
        self.add_run(self.free, level="tidy", status=FAILED, error=usage.STALLED, created=ago(hours=20))
        first = self.add_run(
            self.free,
            level="tidy",
            status=REPLACED,
            created=ago(hours=5),
            finished=ago(hours=5) + datetime.timedelta(seconds=30),
            stats=run_stats(10, batches=1, skipped_batches=0, input_tokens=300, output_tokens=50, cost=0.01),
        )
        # A revision is one small call, with no batches, as revise_proposal() counts it.
        self.add_run(
            self.free,
            level="tidy",
            status=READY,
            revises=first.id,
            revisions=1,
            find_dead=True,
            created=ago(hours=4),
            finished=ago(hours=4) + datetime.timedelta(seconds=8),
            updated=ago(hours=1),
            stats={"sites": 10, "input_tokens": 120, "output_tokens": 30, "cost": 0.002},
        )

        # The Pro reader's fresh run failed after ten minutes, and they undid a proposal applied ten
        # days ago. A proposal they applied 40 days ago is outside the 30 days.
        self.add_run(
            self.pro,
            level="fresh",
            status=FAILED,
            error="model_failed",
            max_folder_sites=0,
            find_dead=True,
            created=ago(hours=10),
            finished=ago(hours=10) + datetime.timedelta(seconds=600),
        )
        self.add_run(
            self.pro,
            level="reorganize",
            status=UNDONE,
            created=ago(days=10),
            finished=ago(days=10) + datetime.timedelta(seconds=50),
            applied_date=ago(days=10) + datetime.timedelta(hours=1),
            undone_date=ago(hours=6),
            proposal={"folders": {}, "moves": entries("m", 2), "ops": [], "dead": []},
            result={"moved": 2, "copied": 0, "muted": 0, "unsubscribed": 0, "skipped": []},
        )
        self.add_run(
            self.pro,
            level="reorganize",
            status=APPLIED,
            created=ago(days=41),
            finished=ago(days=41) + datetime.timedelta(seconds=50),
            applied_date=ago(days=40),
            proposal={"folders": {}, "moves": entries("m", 4), "ops": [], "dead": []},
            result={"moved": 4, "copied": 0, "muted": 0, "unsubscribed": 0, "skipped": []},
        )
        # An apply five days ago was interrupted, and the undo took the proposal from applying
        # straight to undone, so the apply never stored what it did (apps/reorganize/apply.py).
        self.add_run(
            self.pro,
            level="fresh",
            status=UNDONE,
            created=ago(days=6),
            finished=ago(days=6) + datetime.timedelta(seconds=50),
            applied_date=ago(days=5),
            undone_date=ago(days=5) + datetime.timedelta(minutes=1),
            proposal={
                "folders": {},
                "moves": entries("m", 3),
                "ops": [
                    {"id": "op1", "type": "create", "folder": "n0"},
                    {"id": "op2", "type": "remove", "folder": "e0"},
                ],
                "dead": [{"id": "d1", "feed_id": 804, "suggest": "mute"}],
            },
        )

    def make_reader(self, username, is_archive=False, is_pro=False):
        user = User.objects.create_user(username=username, password="test")
        Profile.objects.filter(user=user).update(is_premium=True, is_archive=is_archive, is_pro=is_pro)
        MReorganizeProposal.objects(user_id=user.pk).delete()
        self.addCleanup(MReorganizeProposal.objects(user_id=user.pk).delete)
        return user

    def add_run(self, user, created, finished=None, updated=None, **fields):
        proposal_doc = MReorganizeProposal(
            user_id=user.pk,
            created_date=created,
            finished_date=finished,
            updated_date=updated or finished or created,
            **fields,
        )
        proposal_doc.save()
        return proposal_doc

    def test_funnel_counts_each_reader_once_per_step_by_plan(self):
        gauges = self.gauges()

        def readers(step, plan):
            return self.value(gauges, metric="readers", step=step, plan=plan)

        # Two Archive or Pro readers and one free reader started runs, each more than one.
        self.assertEqual((readers("asked", "archive"), readers("asked", "other")), (2, 1))
        # A proposal counts as got once it was made, whether it is still ready, replaced or applied.
        # The Pro reader's only run today failed.
        self.assertEqual((readers("got", "archive"), readers("got", "other")), (1, 1))
        self.assertEqual((readers("applied", "archive"), readers("applied", "other")), (1, 0))
        # The undo counts on the day it happened, though the proposal was made ten days before.
        self.assertEqual((readers("undid", "archive"), readers("undid", "other")), (1, 0))

    def test_runs_by_level_kind_and_outcome_with_their_time_and_tokens(self):
        gauges = self.gauges()

        def runs(level, kind):
            return self.value(gauges, metric="runs", level=level, kind=kind)

        self.assertEqual((runs("tidy", "proposal"), runs("tidy", "revision")), (2, 1))
        self.assertEqual((runs("reorganize", "proposal"), runs("fresh", "proposal")), (1, 2))
        outcomes = {
            outcome: self.value(gauges, metric="runs_by_outcome", outcome=outcome)
            for outcome in ("ready", "working", "stalled", "model_failed")
        }
        self.assertEqual(outcomes, {"ready": 3, "working": 1, "stalled": 1, "model_failed": 1})
        # Only first proposals look for dead sites, though the revision copies the option.
        self.assertEqual(self.value(gauges, metric="runs_with", option="find_dead"), 2)
        self.assertEqual(self.value(gauges, metric="runs_with", option="find_sites"), 1)
        self.assertEqual(self.value(gauges, metric="runs_with", option="instructions"), 1)
        # One first proposal asked for no folder limit. The others chose 120 and 100, and two set
        # nothing, which is the default of 50.
        self.assertEqual(self.value(gauges, metric="runs_with", option="no_folder_limit"), 1)
        self.assertEqual(self.value(gauges, metric="folder_size", stat="median"), 75)
        self.assertEqual(self.value(gauges, metric="skipped_batches"), 1)

        def by_kind(name, kind, **labels):
            return self.value(gauges, metric=name, kind=kind, **labels)

        # Run time ends when the run finished, not at the decision saved on the revision since. The
        # stalled run has no finish, so it is left out rather than timed as nothing. A revision's
        # few seconds are kept apart from the proposals' minutes.
        self.assertEqual(by_kind("run_seconds", "proposal", outcome="ready", stat="median"), 75)
        self.assertEqual(by_kind("run_seconds", "proposal", outcome="ready", stat="max"), 120)
        self.assertEqual(by_kind("run_seconds", "revision", outcome="ready", stat="median"), 8)
        self.assertEqual(by_kind("run_seconds", "proposal", outcome="failed", stat="median"), 600)

        # Tokens, cost and sites are averaged over the runs of each kind that made a proposal.
        self.assertEqual(by_kind("tokens", "proposal", direction="input", stat="total"), 1300)
        self.assertEqual(by_kind("tokens", "proposal", direction="input", stat="per_run"), 650)
        self.assertEqual(by_kind("tokens", "revision", direction="input", stat="per_run"), 120)
        self.assertEqual(by_kind("cost_cents", "proposal", stat="total"), 6)
        self.assertEqual(by_kind("cost_cents", "proposal", stat="per_run"), 3)
        self.assertEqual(by_kind("cost_cents", "revision", stat="per_run"), 0.2)
        self.assertEqual(by_kind("sites_per_run", "proposal", stat="average"), 25)
        self.assertEqual(by_kind("sites_per_run", "revision", stat="average"), 10)

        # A team's run that its task ended before any model call, because its asker is no longer the
        # team's owner or a manager, the team lapsed, or a hand over moves the team's sites
        # (apps/reorganize/tasks.py _team_scope), or that no task began before it went stale
        # (apps/reorganize/usage.py fail_stale_runs), has an outcome for each reason, none of them another error.
        reasons = (NOT_ALLOWED, TEAM_INACTIVE, TEAM_MOVING, usage.NOT_STARTED)
        for reason in reasons:
            self.add_run(
                self.pro,
                level="reorganize",
                status=FAILED,
                error=reason,
                team_id=939500,
                created=ago(hours=2),
                finished=ago(hours=2) + datetime.timedelta(seconds=1),
            )

        after = self.gauges()

        self.assertEqual(
            [self.value(after, metric="runs_by_outcome", outcome=reason) for reason in reasons],
            [1] * len(reasons),
        )
        self.assertEqual(
            self.value(after, metric="runs_by_outcome", outcome="other_error"),
            self.value(gauges, metric="runs_by_outcome", outcome="other_error"),
        )

    def test_a_revision_that_changed_nothing_has_an_outcome_of_its_own(self):
        before = self.gauges()
        first = MReorganizeProposal.objects.get(user_id=self.free.pk, status=REPLACED)
        self.add_run(
            self.free,
            level="tidy",
            status=FAILED,
            error=UNCHANGED,
            revises=first.id,
            revisions=1,
            created=ago(hours=3),
            finished=ago(hours=3) + datetime.timedelta(seconds=8),
            stats={"sites": 10, "input_tokens": 200, "output_tokens": 40, "cost": 0.004},
        )

        after = self.gauges()

        def outcome(gauges, name):
            return self.value(gauges, metric="runs_by_outcome", outcome=name)

        def seconds(gauges, name, stat):
            return self.value(gauges, metric="run_seconds", outcome=name, kind="revision", stat=stat)

        self.assertEqual((outcome(before, "unchanged"), outcome(after, "unchanged")), (0, 1))
        self.assertEqual(outcome(after, "other_error"), outcome(before, "other_error"))
        # Its 8 seconds are timed as unchanged, and kept out of the failed revisions' times.
        self.assertEqual((seconds(after, "unchanged", "median"), seconds(after, "unchanged", "max")), (8, 8))
        self.assertEqual(seconds(after, "failed", "median"), seconds(before, "failed", "median"))

    def test_a_team_proposal_that_expired_counts_as_a_run_that_made_one(self):
        before = self.gauges()
        # The Pro reader also started a team's proposal eight hours ago, made in 90 seconds over three
        # batches, which expired before anyone applied it (apps/reorganize/team_proposals.py settle).
        self.add_run(
            self.pro,
            level="reorganize",
            status=FAILED,
            error=PROPOSAL_EXPIRED,
            team_id=939500,
            created=ago(hours=8),
            finished=ago(hours=8) + datetime.timedelta(seconds=90),
            stats=run_stats(30, batches=3, skipped_batches=0, input_tokens=600, output_tokens=100, cost=0.02),
        )

        after = self.gauges()

        def changed(**labels):
            return self.value(after, **labels) - self.value(before, **labels)

        def proposal_seconds(gauges, outcome):
            return self.value(gauges, metric="run_seconds", outcome=outcome, kind="proposal", stat="median")

        self.assertEqual(
            (
                changed(metric="runs_by_outcome", outcome="ready"),
                changed(metric="runs_by_outcome", outcome="other_error"),
            ),
            (1, 0),
        )
        self.assertEqual(changed(metric="batches"), 3)
        # Its 90 seconds join the 120 and 30 of the proposals made today, and stay out of the 600 of the
        # run that failed.
        self.assertEqual((proposal_seconds(before, "ready"), proposal_seconds(after, "ready")), (75, 90))
        self.assertEqual(proposal_seconds(after, "failed"), 600)
        # The Pro reader's only other run today failed, so this is the proposal they got.
        self.assertEqual(changed(metric="readers", step="got", plan=usage.ARCHIVE_PLAN), 1)

    def test_tokens_and_cost_by_kind_cover_every_run_that_recorded_them(self):
        before = self.gauges()
        first = MReorganizeProposal.objects.get(user_id=self.free.pk, status=REPLACED)

        def failed_revision(error, hours, stats=None):
            self.add_run(
                self.free,
                level="tidy",
                status=FAILED,
                error=error,
                revises=first.id,
                revisions=1,
                created=ago(hours=hours),
                finished=ago(hours=hours) + datetime.timedelta(seconds=8),
                **({"stats": stats} if stats else {}),
            )

        # An unchanged revision and one whose proposal was applied while it worked both answered.
        failed_revision(UNCHANGED, 3, {"sites": 10, "input_tokens": 200, "output_tokens": 40, "cost": 0.004})
        failed_revision(
            ALREADY_APPLIED, 2, {"sites": 10, "input_tokens": 100, "output_tokens": 20, "cost": 0.002}
        )
        # An unchanged revision stored before failed runs kept their stats has none to count.
        failed_revision(UNCHANGED, 2.5)

        after = self.gauges()

        def revisions(gauges, name, **labels):
            return self.value(gauges, metric=name, kind="revision", **labels)

        self.assertEqual(
            (revisions(before, "cost_cents", stat="total"), revisions(after, "cost_cents", stat="total")),
            (0.2, 0.8),
        )
        # Over the three revisions that recorded stats: the one that made a proposal and these two.
        self.assertAlmostEqual(revisions(after, "cost_cents", stat="per_run"), 0.8 / 3, places=2)
        self.assertEqual(revisions(after, "tokens", direction="input", stat="per_run"), 140)

    def test_moves_sent_to_a_folder_the_reader_chose_count_as_applied_and_apart(self):
        before = self.gauges()
        self.add_run(
            self.archive,
            level="reorganize",
            status=APPLIED,
            created=ago(hours=1),
            finished=ago(hours=1) + datetime.timedelta(seconds=60),
            applied_date=ago(minutes=30),
            proposal={"folders": {}, "moves": entries("m", 3), "ops": [], "dead": []},
            decisions={"moves": {"m1": {"to": "e4"}, "m2": {"to": "root"}}},
            result={"moved": 3, "copied": 0, "skipped": [], "redirected": 2},
        )

        after = self.gauges()

        def change(name, **labels):
            return self.value(after, metric=name, **labels) - self.value(before, metric=name, **labels)

        self.assertEqual((change("moves", state="applied"), change("moves_redirected")), (3, 2))

    def test_suggested_sites_count_what_the_readers_level_offered(self):
        before = self.gauges()
        # Five suggestions a folder were fetched, the reader applied at "some", which offered three,
        # turned one of them down, and the apply added the other two.
        self.add_run(
            self.archive,
            level="reorganize",
            status=APPLIED,
            find_sites=True,
            site_amount="some",
            created=ago(hours=1),
            finished=ago(hours=1) + datetime.timedelta(seconds=60),
            applied_date=ago(minutes=30),
            proposal={"folders": {}, "moves": [], "ops": [], "dead": [], "adds": entries("a", 5)},
            decisions={"adds": {"a2": False, "a5": False}},
            result={
                "moved": 0,
                "copied": 0,
                "added": 2,
                "skipped": [],
                "suggested": 3,
                "suggested_rejected": 1,
            },
        )

        after = self.gauges()

        def change(state):
            return self.value(after, metric="suggested_sites", state=state) - self.value(
                before, metric="suggested_sites", state=state
            )

        # Not the two past the level, nor the turned-down one among them.
        self.assertEqual([change(state) for state in ("proposed", "added", "rejected")], [3, 2, 1])

    def test_acceptance_over_proposals_applied_in_30_days(self):
        gauges = self.gauges()

        def count(name, state, **labels):
            return self.value(gauges, metric=name, state=state, **labels)

        # The proposal undone after its apply finished counts. The apply still going, the one undone
        # before it finished and the one from 40 days ago do not, and none of their items count below.
        self.assertEqual(self.value(gauges, metric="applied_proposals"), 2)
        moves = {
            state: count("moves", state) for state in ("proposed", "applied", "rejected", "skipped", "other")
        }
        # Only the move the reader turned down is rejected, not the copy they accepted or the one they
        # left unaccepted.
        self.assertEqual(moves, {"proposed": 7, "applied": 4, "rejected": 1, "skipped": 1, "other": 1})
        folder_changes = {
            state: count("folder_changes", state) for state in ("proposed", "accepted", "rejected", "skipped")
        }
        self.assertEqual(folder_changes, {"proposed": 3, "accepted": 1, "rejected": 1, "skipped": 1})
        suggested = [count("dead_sites", "suggested", action=action) for action in ("mute", "unsubscribe")]
        self.assertEqual(suggested, [1, 2])
        # The reader kept one of the two sites the AI suggested unsubscribing from.
        done = [count("dead_sites", "done", action=action) for action in ("keep", "mute", "unsubscribe")]
        self.assertEqual(done, [1, 1, 1])
        sites = {
            state: count("suggested_sites", state)
            for state in ("proposed", "added", "rejected", "skipped", "other")
        }
        self.assertEqual(sites, {"proposed": 4, "added": 1, "rejected": 1, "skipped": 1, "other": 1})

    def test_a_day_without_runs_still_reports(self):
        gauges = self.gauges(now=REORGANIZE_NOW + datetime.timedelta(days=60))

        self.assertEqual(self.value(gauges, metric="readers", step="asked", plan="archive"), 0)
        self.assertEqual(self.value(gauges, metric="runs_by_outcome", outcome="ready"), 0)
        self.assertEqual(self.value(gauges, metric="applied_proposals"), 0)
        self.assertIsNone(self.value(gauges, metric="tokens", direction="input", stat="per_run"))


class Test_ReorganizePromptMonitor(ReorganizeGauges, TestCase):
    """The growth prompt's gauges in /monitor/reorganize: the rollout's share today
    (apps/reorganize/rollout.py) and the prompt's counts from MReorganizePromptDay, totalled.

    Both live in the test MongoDB, which other test runs share, so each test removes them first and
    after.
    """

    def setUp(self):
        self.forget_prompt()
        self.addCleanup(self.forget_prompt)

    def forget_prompt(self):
        MStatistics.objects(key=rollout.START_KEY).delete()
        rollout.forget_start()
        MReorganizePromptDay.objects.delete()

    def test_share_follows_the_recorded_start_and_a_scrape_never_records_one(self):
        before_start = self.gauges()
        rollout.record_start(REORGANIZE_NOW.date() - datetime.timedelta(days=10))
        tenth_day = self.gauges()

        # A scrape can come before any page is served, so only a page starts the rollout.
        self.assertEqual(self.value(before_start, metric="prompt_percent"), 0)
        self.assertEqual(self.value(tenth_day, metric="prompt_percent"), 21)

    def test_event_totals_add_up_over_every_day_by_event_and_plan(self):
        first_day = REORGANIZE_NOW.date() - datetime.timedelta(days=3)
        for day, event, plan in (
            (first_day, "shown", "archive"),
            (first_day, "shown", "archive"),
            (first_day, "clicked", "archive"),
            (REORGANIZE_NOW.date(), "shown", "archive"),
            (REORGANIZE_NOW.date(), "shown", "other"),
        ):
            MReorganizePromptDay.count(day, event, plan)

        gauges = self.gauges()

        totals = {
            (event, plan): self.value(gauges, metric="prompt_events", event=event, plan=plan)
            for event in ("shown", "clicked", "dismissed")
            for plan in ("archive", "other")
        }
        # Every event and plan is reported, at 0 when nothing happened, so Grafana's increase() has a
        # series to start from.
        self.assertEqual(
            totals,
            {
                ("shown", "archive"): 3,
                ("shown", "other"): 1,
                ("clicked", "archive"): 1,
                ("clicked", "other"): 0,
                ("dismissed", "archive"): 0,
                ("dismissed", "other"): 0,
            },
        )
