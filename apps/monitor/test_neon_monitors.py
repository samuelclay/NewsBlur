"""Tests for the Neon NewsBlur revenue exporter, OpenMetrics backfill, and 30d feature reader monitors."""

import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.test.client import Client
from prometheus_client.parser import text_string_to_metric_families

from apps.briefing.models import MBriefing, MBriefingPreferences
from apps.monitor.management.commands.backfill_revenue_openmetrics import generate_openmetrics
from apps.monitor.views import newsblur_briefing, newsblur_revenue, newsblur_user_searches
from apps.profile.models import PaymentHistory
from apps.search.models import MUserSearch
from apps.statistics.models import MStatistics
from apps.statistics.rmcp_usage import RMCPUsage
from apps.statistics.rtrending_webfeeds import RTrendingWebFeed


def _parse_prometheus(response_bytes):
    out = {}
    for family in text_string_to_metric_families(response_bytes.decode("utf-8")):
        for sample in family.samples:
            out[(sample.name, tuple(sorted(sample.labels.items())))] = sample.value
    return out


@override_settings(OAUTH_METRICS_TOKEN="test-monitor")
class Test_RevenueMonitor(TestCase):
    """Verify /monitor/revenue auth, refund accounting, renewal calendar, retention, and backfill."""

    AUTH = {"HTTP_AUTHORIZATION": "OAuthMetrics test-monitor"}

    def setUp(self):
        self.client = Client()
        self.now = datetime.datetime(2026, 12, 31, 15, 0, 0)
        MStatistics.objects(key=newsblur_revenue.CACHE_KEY).delete()
        self.addCleanup(lambda: MStatistics.objects(key=newsblur_revenue.CACHE_KEY).delete())

    def test_revenue_endpoint_requires_metrics_token(self):
        self.assertEqual(self.client.get("/monitor/revenue").status_code, 403)
        self.assertEqual(
            self.client.get("/monitor/revenue", HTTP_AUTHORIZATION="OAuthMetrics wrong").status_code, 403
        )

    def _make_user(self, username, **profile_fields):
        user = User.objects.create_user(username=username, password="pw")
        profile = user.profile
        for key, value in profile_fields.items():
            setattr(profile, key, value)
        profile.save()
        return user

    def _pay(self, user, amount, dt, provider="stripe", refunded=False):
        return PaymentHistory.objects.create(
            user=user,
            payment_date=dt,
            payment_amount=amount,
            payment_provider=provider,
            refunded=refunded,
        )

    def test_refunds_deduplicate_post_cutoff_signed_rows_and_preserve_legacy_and_iap_refunds(self):
        u1 = self._make_user("rev_u1", is_premium=True, is_premium_trial=False, premium_renewal=True)
        u2 = self._make_user("rev_u2", is_premium=True, is_premium_trial=False, is_archive=True)

        # Legacy pre-2026-03-26 Stripe refund: only a positive row flagged refunded=True (no negative row).
        self._pay(u1, 36, datetime.datetime(2026, 2, 10, 12, 0), provider="stripe", refunded=True)
        # Normal Stripe $36 in Dec (within 30d & MTD & YTD & 365d).
        self._pay(u1, 36, datetime.datetime(2026, 12, 15, 12, 0), provider="stripe")
        # Post-2026-03-26 Stripe refund: BOTH positive row flagged refunded=True AND negative -36 row.
        # Net impact across the pair must be $0 (gross +36, refunds +36), never -$36.
        self._pay(u2, 36, datetime.datetime(2026, 12, 16, 12, 0), provider="stripe", refunded=True)
        self._pay(u2, -36, datetime.datetime(2026, 12, 17, 12, 0), provider="stripe", refunded=True)
        # Post-2026-03-26 iOS refund: positive row flagged refunded=True (Apple has no negative rows).
        self._pay(
            u2, 99, datetime.datetime(2026, 12, 18, 12, 0), provider="ios-archive-subscription", refunded=True
        )
        # Valid Android Archive + PayPal Pro payments.
        self._pay(u2, 99, datetime.datetime(2026, 12, 20, 12, 0), provider="android-archive")
        self._pay(u2, 29, datetime.datetime(2026, 12, 21, 12, 0), provider="paypal")
        # Non-revenue credit row must be ignored completely.
        self._pay(u1, 500, datetime.datetime(2026, 12, 22, 12, 0), provider="referral credit")

        with patch("apps.monitor.views.newsblur_revenue.datetime") as mock_dt:
            mock_dt.datetime.utcnow.return_value = self.now
            mock_dt.datetime.side_effect = lambda *a, **kw: datetime.datetime(*a, **kw)
            mock_dt.timedelta = datetime.timedelta
            resp = self.client.get("/monitor/revenue", **self.AUTH)

        self.assertEqual(resp.status_code, 200)
        samples = _parse_prometheus(resp.content)

        # Dec MTD gross = 36+36+99+99+29 = 299; refunds = 36 (signed) + 99 (iOS in-place) = 135; net = 164.
        self.assertEqual(samples[("newsblur_revenue_gross_usd", (("period", "mtd"),))], 299)
        self.assertEqual(samples[("newsblur_revenue_refunds_usd", (("period", "mtd"),))], 135)
        self.assertEqual(samples[("newsblur_revenue_net_usd", (("period", "mtd"),))], 164)

        # YTD adds Feb legacy $36 gross and $36 legacy in-place refund -> gross 335, refunds 171, net 164.
        self.assertEqual(samples[("newsblur_revenue_gross_usd", (("period", "ytd"),))], 335)
        self.assertEqual(samples[("newsblur_revenue_refunds_usd", (("period", "ytd"),))], 171)
        self.assertEqual(samples[("newsblur_revenue_net_usd", (("period", "ytd"),))], 164)

        # Tier & provider breakdowns for MTD
        self.assertEqual(
            samples[("newsblur_revenue_by_tier_usd", (("period", "mtd"), ("tier", "premium_36")))], 72
        )
        self.assertEqual(
            samples[("newsblur_revenue_by_tier_usd", (("period", "mtd"), ("tier", "archive_99")))], 198
        )
        self.assertEqual(
            samples[("newsblur_revenue_by_tier_usd", (("period", "mtd"), ("tier", "pro_29")))], 29
        )
        self.assertEqual(
            samples[("newsblur_revenue_by_provider_usd", (("period", "mtd"), ("provider", "stripe")))], 72
        )
        self.assertEqual(
            samples[("newsblur_revenue_by_provider_usd", (("period", "mtd"), ("provider", "ios")))], 99
        )
        self.assertEqual(
            samples[("newsblur_revenue_by_provider_usd", (("period", "mtd"), ("provider", "android")))], 99
        )
        self.assertEqual(
            samples[("newsblur_revenue_by_provider_usd", (("period", "mtd"), ("provider", "paypal")))], 29
        )

    def test_upcoming_renewals_exclude_trials_and_payer_retention_splits_new_returned_lapsed(self):
        # Renewing Archive expiring Mar 2027 (no prior payment -> falls back to $99)
        self._make_user(
            "ren_arch",
            is_premium=True,
            is_premium_trial=False,
            is_archive=True,
            premium_renewal=True,
            premium_expire=datetime.datetime(2027, 3, 15, 0, 0),
        )
        # Non-renewing Premium expiring Mar 2027 with prior $24 legacy payment
        u_leg = self._make_user(
            "ren_leg",
            is_premium=True,
            is_premium_trial=False,
            is_grandfathered=True,
            premium_renewal=False,
            premium_expire=datetime.datetime(2027, 3, 20, 0, 0),
        )
        self._pay(u_leg, 24, datetime.datetime(2026, 3, 20, 12, 0))
        # Trial user expiring Mar 2027 MUST be excluded from renewals & ARR
        self._make_user(
            "ren_trial",
            is_premium=True,
            is_premium_trial=True,
            premium_renewal=True,
            premium_expire=datetime.datetime(2027, 3, 25, 0, 0),
        )
        # New payer in last 30d
        u_new = self._make_user("payer_new", is_premium=True, is_premium_trial=False)
        self._pay(u_new, 36, datetime.datetime(2026, 12, 20, 12, 0))
        # Returned payer (>400d gap between prior payment and Dec 2026 payment)
        u_ret = self._make_user("payer_ret", is_premium=True, is_premium_trial=False)
        self._pay(u_ret, 36, datetime.datetime(2024, 6, 1, 12, 0))
        self._pay(u_ret, 36, datetime.datetime(2026, 12, 22, 12, 0))
        # Lapsed payer (paid ~410 days ago, never renewed)
        u_lap = self._make_user("payer_lap", is_premium=False)
        self._pay(u_lap, 36, self.now - datetime.timedelta(days=410))

        metrics = newsblur_revenue.collect_revenue_metrics(now=self.now)
        self.assertEqual(metrics["book"]["upcoming_usd"]["2027-03"]["true"], 99)
        self.assertEqual(metrics["book"]["upcoming_usd"]["2027-03"]["false"], 24)
        self.assertEqual(metrics["book"]["upcoming_cnt"]["2027-03"]["true"], 1)
        self.assertEqual(metrics["book"]["upcoming_cnt"]["2027-03"]["false"], 1)
        self.assertEqual(metrics["retention"]["new_30d"], 1)
        self.assertEqual(metrics["retention"]["returned_30d"], 1)
        self.assertEqual(metrics["retention"]["lapsed_30d"], 1)

    def test_openmetrics_backfill_deduplicates_refunds_and_emits_monotonic_timestamps(self):
        u = self._make_user("bf_u", is_premium=True, is_premium_trial=False)
        self._pay(u, 36, datetime.datetime(2026, 12, 1, 10, 0), provider="stripe")
        self._pay(u, 99, datetime.datetime(2026, 12, 2, 10, 0), provider="stripe", refunded=True)
        self._pay(u, -99, datetime.datetime(2026, 12, 3, 10, 0), provider="stripe", refunded=True)
        self._pay(u, 36, datetime.datetime(2026, 12, 4, 10, 0), provider="ios-subscription", refunded=True)

        text = generate_openmetrics(start_year=2026, end_date=datetime.date(2026, 12, 5))
        self.assertTrue(text.endswith("# EOF\n"))

        mtd_points = []
        for line in text.splitlines():
            if line.startswith('newsblur_revenue_net_usd{period="mtd"} '):
                _, val, ts = line.split()
                mtd_points.append((int(ts), int(val)))
        # Strictly increasing timestamps
        self.assertEqual([t for t, _ in mtd_points], sorted({t for t, _ in mtd_points}))
        # Dec 5 MTD net must equal $36 (Dec 1 +36, Dec 2 +99, Dec 3 -99, Dec 4 iOS refunded 0)
        self.assertEqual(mtd_points[-1][1], 36)


class Test_FeatureReaderMonitors(TestCase):
    """Verify new 30-day unique reader metrics for Daily Briefing, Story Search, MCP, and Web Feeds."""

    def setUp(self):
        self.client = Client()
        self._cleanup_mongo()
        self.addCleanup(self._cleanup_mongo)

    def _cleanup_mongo(self):
        MBriefing.objects.delete()
        MBriefingPreferences.objects.delete()
        MUserSearch.objects.delete()
        MStatistics.objects(
            key__in=[newsblur_briefing.CACHE_KEY, newsblur_user_searches.ACTIVE_CACHE_KEY]
        ).delete()

    def test_briefing_monitor_deduplicates_completed_users_and_skips_failed(self):
        now = datetime.datetime.utcnow()
        MBriefingPreferences(user_id=101, enabled=True).save()
        MBriefingPreferences(user_id=102, enabled=False).save()
        # Same user receives 2 completed briefings in 30d -> must count as 1 active user, 2 briefings.
        MBriefing(user_id=101, briefing_date=now - datetime.timedelta(hours=2), status="complete").save()
        MBriefing(user_id=101, briefing_date=now - datetime.timedelta(days=5), status="complete").save()
        # Second user completed 20 days ago -> monthly only.
        MBriefing(user_id=103, briefing_date=now - datetime.timedelta(days=20), status="complete").save()
        # Failed briefing must be excluded.
        MBriefing(user_id=104, briefing_date=now - datetime.timedelta(hours=1), status="failed").save()

        resp = self.client.get("/monitor/briefing")
        self.assertEqual(resp.status_code, 200)
        samples = _parse_prometheus(resp.content)

        self.assertEqual(samples[("briefing_usage", (("metric", "enabled_users"),))], 1)
        self.assertEqual(samples[("briefing_usage", (("metric", "active_users"), ("period", "daily")))], 1)
        self.assertEqual(samples[("briefing_usage", (("metric", "active_users"), ("period", "weekly")))], 1)
        self.assertEqual(samples[("briefing_usage", (("metric", "active_users"), ("period", "monthly")))], 2)
        self.assertEqual(
            samples[("briefing_usage", (("metric", "briefings_generated"), ("period", "monthly")))], 3
        )

    def test_user_searches_monitor_exports_active_windows_and_preserves_total(self):
        now = datetime.datetime.now()
        MUserSearch(user_id=201, last_search_date=now - datetime.timedelta(hours=6)).save()
        MUserSearch(user_id=202, last_search_date=now - datetime.timedelta(days=4)).save()
        MUserSearch(user_id=203, last_search_date=now - datetime.timedelta(days=20)).save()
        MUserSearch(user_id=204, last_search_date=now - datetime.timedelta(days=45)).save()

        resp = self.client.get("/monitor/user-searches")
        self.assertEqual(resp.status_code, 200)
        # prometheus_client normalizes `# TYPE user_searches counter` samples to `user_searches_total`.
        samples = _parse_prometheus(resp.content)

        self.assertEqual(samples[("user_searches_total", (("status", "total"),))], 4)
        self.assertEqual(samples[("user_searches_total", (("status", "active_24h"),))], 1)
        self.assertEqual(samples[("user_searches_total", (("status", "active_7d"),))], 2)
        self.assertEqual(samples[("user_searches_total", (("status", "active_30d"),))], 3)

    def test_webfeed_usage_deduplicates_30d_users_across_days(self):
        r = RTrendingWebFeed._redis()
        today = datetime.date.today()
        d0 = today.strftime("%Y-%m-%d")
        d10 = (today - datetime.timedelta(days=10)).strftime("%Y-%m-%d")
        keys = [f"wfAnaUsers:{d0}", f"wfAnaUsers:{d10}", f"wfSubUsers:{d0}", f"wfSubUsers:{d10}"]
        self.addCleanup(lambda: r.delete(*keys))
        r.delete(*keys)
        r.sadd(f"wfAnaUsers:{d0}", "501", "502")
        r.sadd(f"wfAnaUsers:{d10}", "501", "503")
        r.sadd(f"wfSubUsers:{d10}", "501")

        resp = self.client.get("/monitor/webfeed-usage")
        self.assertEqual(resp.status_code, 200)
        samples = _parse_prometheus(resp.content)
        self.assertEqual(samples[("webfeed_usage", (("metric", "unique_users_analyzing_30d"),))], 3)
        self.assertEqual(samples[("webfeed_usage", (("metric", "unique_users_subscribing_30d"),))], 1)

    @patch.object(RMCPUsage, "get_alltime_stats", return_value={"requests": 500, "unique_users": 40})
    @patch.object(RMCPUsage, "get_period_stats")
    def test_mcp_usage_exports_monthly_30d_period(self, mock_period, _mock_alltime):
        mock_period.side_effect = lambda days=1: {"requests": days * 10, "unique_users": days}
        resp = self.client.get("/monitor/mcp-usage")
        self.assertEqual(resp.status_code, 200)
        samples = _parse_prometheus(resp.content)
        self.assertEqual(samples[("mcp_usage", (("metric", "unique_users"), ("period", "monthly")))], 30)
        self.assertEqual(samples[("mcp_usage", (("metric", "requests"), ("period", "monthly")))], 300)
