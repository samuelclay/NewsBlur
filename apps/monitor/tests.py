import uuid
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase
from django.test.client import Client

from apps.statistics.rllm_costs import RLLMCosts
from apps.statistics.rscrapingbee import RScrapingBee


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
