import datetime
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from prometheus_client.parser import text_string_to_metric_families

from apps.monitor.views import newsblur_payments
from apps.profile.models import PaymentHistory, Profile
from apps.statistics.models import MStatistics

NOW = datetime.datetime(2026, 3, 10, 12)


@override_settings(OAUTH_METRICS_TOKEN="test-monitor", ANNUAL_COSTS=None)
class Test_PaymentsMonitor(TestCase):
    """The private /monitor/payments endpoint in apps/monitor/views/newsblur_payments.py."""

    def setUp(self):
        self.forget_cache()
        self.addCleanup(self.forget_cache)

    def forget_cache(self):
        MStatistics.objects(key=newsblur_payments.CACHE_KEY).delete()

    def reader(self, name, **profile):
        user = User.objects.create_user(name)
        Profile.objects.filter(user=user).update(**profile)
        return user

    def pay(self, user, date, amount, provider="stripe", **fields):
        return PaymentHistory.objects.create(
            user=user, payment_date=date, payment_amount=amount, payment_provider=provider, **fields
        )

    def scrape(self, now=NOW):
        self.forget_cache()
        with patch.object(newsblur_payments, "utcnow", return_value=now):
            response = self.client.get("/monitor/payments", HTTP_AUTHORIZATION="OAuthMetrics test-monitor")
        self.assertEqual(response.status_code, 200)
        metrics = {}
        for family in text_string_to_metric_families(response.content.decode()):
            for sample in family.samples:
                labels = tuple(value for _, value in sorted(sample.labels.items()))
                metrics.setdefault(sample.name.replace("newsblur_payments_", ""), {})[labels] = sample.value
        return metrics

    def test_only_the_scraper_can_read_revenue(self):
        self.assertEqual(self.client.get("/monitor/payments").status_code, 403)

    def test_each_refund_is_subtracted_once_however_it_was_recorded(self):
        flagged, both, row_only = (self.reader(name) for name in ("flagged", "both", "row_only"))
        day = datetime.datetime(2026, 2, 3)
        self.pay(self.reader("early"), datetime.datetime(2024, 1, 1), 36)
        self.pay(flagged, day, 36, refunded=True)
        self.pay(both, day, 99, refunded=True)
        self.pay(both, day + datetime.timedelta(days=2), -99)
        self.pay(row_only, day, 36, "paypal")
        self.pay(row_only, day + datetime.timedelta(days=2), -12, "paypal")

        metrics = self.scrape()

        self.assertEqual(sum(metrics["plan_dollars"].values()), 24)
        self.assertEqual(metrics["service_dollars"][("2026-02", "paypal")], 24)
        self.assertEqual(metrics["service_dollars"][("2026-02", "stripe")], 0)
        self.assertEqual(metrics["source_dollars"][("2026-02", "refund")], -147)
        self.assertEqual(metrics["trailing_year_dollars"][("2026-03",)], 24)
        self.assertEqual(metrics["refunded_dollars"][()], 147)
        self.assertEqual(metrics["sales_dollars"][()], 171)

    def test_new_returning_and_lapsed_readers_follow_the_30_day_grace_period(self):
        renewed, returned = self.reader("renewed"), self.reader("returned")
        self.pay(renewed, datetime.datetime(2025, 1, 5), 36)
        self.pay(renewed, datetime.datetime(2026, 2, 1), 36)
        self.pay(returned, datetime.datetime(2025, 1, 5), 36)
        self.pay(returned, datetime.datetime(2026, 2, 20), 36)

        metrics = self.scrape()

        self.assertEqual(metrics["source_dollars"][("2026-02", "renewal")], 36)
        self.assertEqual(metrics["source_dollars"][("2026-02", "returning")], 36)
        changes = metrics["payer_changes"]
        self.assertEqual(changes[("new", "2025-01")], 2)
        self.assertEqual(changes[("lapsed", "2026-02")], 1)
        self.assertEqual(changes[("returned", "2026-02")], 1)

    def test_a_deleted_reader_stays_one_payer(self):
        for year in (2024, 2025):
            self.pay(None, datetime.datetime(year, 6, 1), 36, deleted_user_id=987654)

        metrics = self.scrape()

        self.assertEqual(metrics["source_dollars"][("2025-06", "renewal")], 36)
        self.assertEqual(metrics["payers"][("2026-03",)], 1)
        self.assertNotIn("renewal_rate_percent", metrics)

    def test_the_trailing_year_does_not_dip_when_a_month_begins(self):
        reader = self.reader("monthly")
        self.pay(reader, datetime.datetime(2023, 12, 15), 29)
        for month in range(1, 13):
            self.pay(reader, datetime.datetime(2024, month, 15), 29)
            self.pay(reader, datetime.datetime(2025, month, 15), 29)

        metrics = self.scrape(datetime.datetime(2026, 1, 1, 1))

        self.assertEqual(metrics["trailing_year_dollars"][("2026-01",)], 12 * 29)
        self.assertEqual(metrics["trailing_year_dollars"][("2025-01",)], 12 * 29)

    def test_month_to_date_compares_the_same_days(self):
        reader = self.reader("reader")
        for date in ((2025, 3, 9), (2025, 3, 11), (2026, 2, 9), (2026, 2, 11), (2026, 3, 9)):
            self.pay(reader, datetime.datetime(*date), 29)

        metrics = self.scrape()

        totals = {
            period: sum(value for labels, value in metrics["to_date_dollars"].items() if labels[0] == period)
            for period in ("this_month", "last_month", "last_year")
        }
        self.assertEqual(totals, {"this_month": 29, "last_month": 29, "last_year": 29})
        self.assertEqual(metrics["year_on_year_dollars"][("2026-03", "this_year")], 29)
        self.assertEqual(metrics["year_on_year_dollars"][("2026-03", "last_year")], 58)
        self.assertEqual(metrics["running_dollars"][("10", "this_year")], 29)
        self.assertEqual(metrics["running_dollars"][("31", "last_year")], 58)

    def test_run_rate_stops_counting_monthly_pro_sooner_than_yearly_plans(self):
        self.pay(self.reader("yearly"), datetime.datetime(2025, 4, 1), 99)
        self.pay(self.reader("stopped_pro"), datetime.datetime(2026, 1, 1), 29)
        self.pay(self.reader("current_pro"), datetime.datetime(2026, 3, 1), 29)

        rates = self.scrape()["run_rate_dollars"]

        self.assertEqual(rates[("2026-03", "archive")], 99)
        self.assertEqual(rates[("2026-03", "pro")], 348)

    def test_renewals_due_use_the_last_price_paid_and_split_out_renewals_turned_off(self):
        paid = {"is_premium": True, "premium_expire": datetime.datetime(2026, 5, 20)}
        staying = self.reader("staying", is_premium_trial=False, **paid, premium_renewal=True)
        leaving = self.reader("leaving", is_premium_trial=False, **paid, premium_renewal=False)
        self.reader("trial", is_premium_trial=True, **paid)
        self.pay(staying, datetime.datetime(2024, 5, 20), 36)
        self.pay(staying, datetime.datetime(2025, 5, 20), 99)
        self.pay(leaving, datetime.datetime(2025, 5, 20), 36)

        metrics = self.scrape()

        self.assertEqual(metrics["due_dollars"], {("2026-05", "on"): 99, ("2026-05", "off"): 36})
        self.assertEqual(metrics["accounts"], {("on",): 1, ("off",): 1})

    def test_renewal_rate_waits_for_the_whole_renewal_window(self):
        renewed, lapsed, recent = (self.reader(name) for name in ("renewed", "lapsed", "recent"))
        self.pay(renewed, datetime.datetime(2024, 6, 1), 36)
        self.pay(renewed, datetime.datetime(2025, 6, 3), 36)
        self.pay(lapsed, datetime.datetime(2024, 6, 1), 36)
        self.pay(recent, datetime.datetime(2025, 2, 20), 36)

        rates = self.scrape()["renewal_rate_percent"]

        self.assertEqual(rates[("2025-06",)], 50)
        self.assertNotIn(("2026-02",), rates)

    def test_costs_stay_out_until_set_and_the_last_12_months_reuse_the_newest_year(self):
        self.pay(self.reader("reader"), datetime.datetime(2026, 1, 5), 299)
        self.assertNotIn("year_dollars", self.scrape())

        costs = {
            "2024": {"revenue": 1000, "people": 500, "servers": 100},
            "2025": {"revenue": 1200, "people": 150, "servers": 50},
        }
        with override_settings(ANNUAL_COSTS=costs):
            uses = self.scrape()["year_dollars"]

        self.assertEqual(uses[("left", "2024")], 400)
        self.assertEqual(uses[("people", "Last 12 months")], 150)
        self.assertEqual(uses[("left", "Last 12 months")], 99)
