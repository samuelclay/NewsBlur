from unittest.mock import patch

import redis
from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse
from pymongo.errors import AutoReconnect, ServerSelectionTimeoutError

from utils import analytics_degradation
from utils.llm_costs import LLMCostTracker


class AnalyticsOutageTestCase(TestCase):
    """The circuit breaker and the outage are shared state, so each test gets its own."""

    def setUp(self):
        self.keys = {
            name: "test_%s" % getattr(analytics_degradation, name)
            for name in ("EMAIL_THROTTLE_KEY", "OUTAGE_STARTED_KEY", "OUTAGE_SERVERS_KEY")
        }
        for name, value in dict(self.keys, _circuit_opened_at=None).items():
            patcher = patch.object(analytics_degradation, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        r = redis.Redis(connection_pool=settings.REDIS_ANALYTICS_POOL)
        r.delete(*self.keys.values())
        self.addCleanup(r.delete, *self.keys.values())


@override_settings(ADMINS=[("Admin", "admin@example.com")])
class Test_AnalyticsOutageEmail(AnalyticsOutageTestCase):
    """The admins hear about the analytics database when it is down, not each time it blinks."""

    def servers_fail(self, minutes, servers):
        """Every server fails once a minute from the first minute through the last, which is how
        often a process whose circuit breaker is open tries again."""
        for minute in minutes:
            for server in servers:
                with override_settings(SERVER_NAME=server), patch.object(
                    analytics_degradation.time, "time", return_value=1_800_000_000 + minute * 60
                ):
                    analytics_degradation._circuit_opened_at = None
                    analytics_degradation.record_analytics_failure("test", AutoReconnect("gone"))

    def test_a_blip_across_the_fleet_is_not_emailed(self):
        self.servers_fail(range(0, 4), ["happ-web-01", "htask-work-1", "htask-work-2", "htask-celery-10"])

        self.assertEqual(mail.outbox, [])

    def test_one_server_that_cannot_reach_it_is_not_an_outage(self):
        self.servers_fail(range(0, 45), ["htask-celery-10"])

        self.assertEqual(mail.outbox, [])

    def test_separate_blips_do_not_add_up_to_an_outage(self):
        servers = ["happ-web-01", "htask-work-1", "htask-work-2"]
        for start in (0, 6, 12, 18):
            self.servers_fail(range(start, start + 2), servers)

        self.assertEqual(mail.outbox, [])

    def test_a_lasting_outage_is_emailed_once_an_hour(self):
        self.servers_fail(range(0, 30), ["happ-web-01", "htask-work-1", "htask-work-2"])

        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("down for 10 minutes", mail.outbox[0].subject)
        self.assertIn("happ-web-01, htask-work-1, htask-work-2", mail.outbox[0].body)


class Test_AnalyticsBlipIsNotAnError(AnalyticsOutageTestCase):
    """Sentry opens an issue for anything logged as an error, so a blip must not log one."""

    def test_a_cost_that_cannot_be_recorded_is_let_go(self):
        with patch(
            "apps.monitor.models.MLLMCost.save", side_effect=ServerSelectionTimeoutError("dns")
        ) as save:
            with self.assertNoErrorLogs():
                for _ in range(3):
                    LLMCostTracker.record_usage("xai", "grok-4.7", "daily_briefing", 10, 5)

        # Each attempt blocks for the connection timeout, so only the first one is made.
        self.assertEqual(save.call_count, 1)

    def test_monitor_pages_answer_without_metrics(self):
        pages = ("app_servers", "app_times", "task_codes", "task_pipeline", "task_servers", "task_times")
        with patch.object(settings, "MONGOANALYTICSDB") as database:
            database.nbanalytics.page_loads.aggregate.side_effect = ServerSelectionTimeoutError("dns")
            database.nbanalytics.feed_fetches.aggregate.side_effect = ServerSelectionTimeoutError("dns")
            for page in pages:
                with self.subTest(page=page), self.assertNoErrorLogs():
                    analytics_degradation._circuit_opened_at = None
                    response = self.client.get(reverse(page))
                    self.assertEqual(response.status_code, 200)
                    self.assertNotIn("{", response.content.decode())

    def assertNoErrorLogs(self):
        # Python 3.9 has no assertNoLogs.
        test = self

        class NoErrorLogs:
            def __enter__(self):
                self.logs = test.assertLogs(level="ERROR")
                self.logs.__enter__()

            def __exit__(self, *exc_info):
                records = self.logs.watcher.records[:]
                try:
                    self.logs.__exit__(None, None, None)
                except AssertionError:
                    pass
                if exc_info[0] is None:
                    test.assertEqual([record.getMessage() for record in records], [])

        return NoErrorLogs()
