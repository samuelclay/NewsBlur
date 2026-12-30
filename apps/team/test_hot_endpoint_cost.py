"""Compact hot-endpoint SQL guard ensuring non-team accounts pay zero team SQL on /reader/feeds,
/reader/river_stories, and /reader/mark_story_hashes_as_read, and Pro accounts on no team pay only
their bounded seat lookup (apps/team/test_hot_endpoint_cost.py)."""

import datetime

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from apps.rss_feeds.models import MStory
from apps.team.test_folders import TeamFoldersMixin


class Test_TeamHotEndpointQueryCost(TeamFoldersMixin, TestCase):
    """Hot reader endpoints must never run team table queries for non-Pro accounts and must keep
    Pro accounts on no team to bounded seat lookups (apps/team/test_hot_endpoint_cost.py)."""

    def setUp(self):
        super().setUp()
        self.weather = self.site("weather")
        self.story = MStory.objects.create(
            story_feed_id=self.weather.pk,
            story_guid="hot-endpoint-1",
            story_hash="%s:hot001" % self.weather.pk,
            story_title="Weather alert",
            story_date=datetime.datetime.utcnow(),
        )
        self.addCleanup(MStory.objects(story_feed_id=self.weather.pk).delete)

    def _team_queries(self, client, method, path, data):
        with CaptureQueriesContext(connection) as queries:
            response = getattr(client, method)(path, data)
        self.assertEqual(response.status_code, 200, (path, response.content[:200]))
        return [q["sql"] for q in queries.captured_queries if '"team_' in q["sql"]]

    def test_hot_reader_endpoints_run_no_team_queries_for_non_pro_and_bounded_lookups_for_pro(self):
        premium = self.reader("hotpremium", "premium", premium_expire=self.now + self.days(30))
        pro = self.reader("hotpro", "pro", premium_expire=self.now + self.days(30))
        for user in (premium, pro):
            self.own_folders(user, [self.weather.pk])

        # Warm sessions before measuring so force_login is excluded from endpoint query counts.
        premium_client = self.client_for(User.objects.get(pk=premium.pk))
        pro_client = self.client_for(User.objects.get(pk=pro.pk))

        endpoints = (
            ("feeds", "get", "/reader/feeds", {"flat": "true"}, 3),
            (
                "river_stories",
                "get",
                "/reader/river_stories",
                {"feeds": str(self.weather.pk), "page": "1", "read_filter": "all"},
                2,
            ),
            (
                "mark_story_hashes_as_read",
                "post",
                "/reader/mark_story_hashes_as_read",
                {"story_hash": self.story.story_hash},
                2,
            ),
        )

        for label, method, path, data, pro_max in endpoints:
            with self.subTest(endpoint=label):
                premium_team_sql = self._team_queries(premium_client, method, path, data)
                pro_team_sql = self._team_queries(pro_client, method, path, data)
                self.assertEqual(
                    premium_team_sql, [], f"{label} ran team SQL for non-Pro: {premium_team_sql}"
                )
                self.assertLessEqual(
                    len(pro_team_sql),
                    pro_max,
                    f"{label} ran {len(pro_team_sql)} team queries for Pro on no team (max {pro_max})",
                )
