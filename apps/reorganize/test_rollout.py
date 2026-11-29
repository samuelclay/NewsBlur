"""Tests for apps/reorganize/rollout.py: the share of readers the growth prompt that invites them into
Reorganize with AI reaches each day, and the start date it counts from, recorded once.

The start lives in the MStatistics collection of the test MongoDB, which other test runs share, so
each test removes it first and after.
"""

import datetime
from unittest.mock import patch

from django.test import TestCase, override_settings

from apps.reorganize import rollout, usage
from apps.statistics.models import MStatistics

START = datetime.date(2031, 3, 15)


class Test_Rollout(TestCase):
    def setUp(self):
        self.forget_start()
        self.addCleanup(self.forget_start)

    def forget_start(self):
        MStatistics.objects(key=rollout.START_KEY).delete()

    def on(self, day):
        """Read the rollout at noon UTC on `day`."""
        moment = datetime.datetime.combine(day, datetime.time(12, 0))
        return patch.object(usage, "clock", lambda: moment)

    def days_after_start(self, days):
        return START + datetime.timedelta(days=days)

    def test_nobody_is_reached_before_a_start_is_recorded(self):
        with self.on(START):
            self.assertEqual(rollout.current_percent(), 0)
        # A start recorded for a later day reaches nobody until that day.
        rollout.record_start(self.days_after_start(2))
        with self.on(self.days_after_start(1)):
            self.assertEqual(rollout.current_percent(), 0)

    def test_share_starts_at_one_grows_by_two_a_day_and_stops_at_everyone(self):
        rollout.record_start(START)
        shares = {}
        for days in (0, 1, 10, 49, 50, 80):
            with self.on(self.days_after_start(days)):
                shares[days] = rollout.page_percent()
        self.assertEqual(shares, {0: 1, 1: 3, 10: 21, 49: 99, 50: 100, 80: 100})

    def test_first_page_records_the_start_and_later_pages_keep_it(self):
        with self.on(START):
            self.assertEqual(rollout.page_percent(), 1)
        with self.on(self.days_after_start(3)):
            self.assertEqual(rollout.page_percent(), 7)
        self.assertEqual(rollout.recorded_start(), START)

    def test_a_page_that_found_no_start_keeps_the_one_recorded_meanwhile(self):
        # Two pages on the first day both find no start; the one that records second keeps the
        # first's date, even across midnight.
        self.assertEqual(rollout.record_start(START), START)
        self.assertEqual(rollout.record_start(self.days_after_start(1)), START)
        self.assertEqual(rollout.recorded_start(), START)

    @override_settings(SERVER_NAME="hstaging")
    def test_staging_reads_the_start_but_never_records_one(self):
        with self.on(START):
            self.assertEqual(rollout.page_percent(), 0)
        self.assertIsNone(rollout.recorded_start())

        # Production records the start in the databases staging shares.
        with override_settings(SERVER_NAME="happ-web-01"), self.on(START):
            rollout.page_percent()
        with self.on(self.days_after_start(4)):
            self.assertEqual(rollout.page_percent(), 9)
