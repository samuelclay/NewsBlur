"""Behavioral tests for utils/search_console.py."""

import json
import unittest
from datetime import date
from unittest.mock import Mock, patch

from googleapiclient.errors import HttpError
from httplib2 import Response

from utils import search_console


def _http_error(status: int, reason: str, message: str) -> HttpError:
    payload = json.dumps(
        {
            "error": {
                "code": status,
                "message": message,
                "errors": [{"reason": reason, "message": message}],
            }
        }
    ).encode("utf-8")
    return HttpError(Response({"status": str(status)}), payload)


class Test_SearchConsole(unittest.TestCase):
    def setUp(self):
        self.creds_info = {
            "project_id": "newsblur-premium",
            "client_email": "newsblur-play-billing@newsblur-premium.iam.gserviceaccount.com",
        }

    def test_build_service_requests_only_readonly_scope(self):
        with patch("google.oauth2.service_account.Credentials.from_service_account_info") as from_info, patch(
            "googleapiclient.discovery.build"
        ) as build_mock:
            search_console.build_service(self.creds_info)
            _, kwargs = from_info.call_args
            self.assertEqual(
                kwargs["scopes"],
                ["https://www.googleapis.com/auth/webmasters.readonly"],
            )
            build_mock.assert_called_once_with(
                "searchconsole",
                "v1",
                credentials=from_info.return_value,
                cache_discovery=False,
            )

    def test_resolve_date_range_respects_lag_and_rejects_inverted_bounds(self):
        start, end = search_console.resolve_date_range(days=365, today=date(2026, 12, 9))
        self.assertEqual(end, "2026-12-06")
        self.assertEqual(start, "2025-12-07")

        with self.assertRaises(ValueError):
            search_console.resolve_date_range(start_date="2026-12-06", end_date="2026-12-01")

    def test_fetch_analytics_rows_paginates_and_honors_max_rows(self):
        service = Mock()
        query_endpoint = service.searchanalytics.return_value.query
        query_endpoint.return_value.execute.side_effect = [
            {"rows": [{"keys": ["q1", "p1"]}, {"keys": ["q2", "p1"]}]},
            {"rows": [{"keys": ["q3", "p1"]}, {"keys": ["q4", "p1"]}]},
            {"rows": [{"keys": ["q5", "p1"]}]},
        ]

        rows = search_console.fetch_analytics_rows(
            service=service,
            credentials_info=self.creds_info,
            site_url="sc-domain:newsblur.com",
            start_date="2025-12-07",
            end_date="2026-12-06",
            dimensions=["query", "page"],
            page_size=2,
            max_rows=5,
        )

        self.assertEqual([row["keys"][0] for row in rows], ["q1", "q2", "q3", "q4", "q5"])
        sent_bodies = [call.kwargs["body"] for call in query_endpoint.call_args_list]
        self.assertEqual([body["startRow"] for body in sent_bodies], [0, 2, 4])
        self.assertEqual([body["rowLimit"] for body in sent_bodies], [2, 2, 1])

    def test_aggregate_query_pages_weights_metrics_and_flags_issues(self):
        # First query splits impressions across two pages and has low overall CTR.
        # Second query has tiny secondary noise that should NOT trigger split_pages.
        raw_rows = [
            {
                "keys": ["how does newsblur work", "https://newsblur.com/features/"],
                "clicks": 1,
                "impressions": 150,
                "ctr": 1 / 150,
                "position": 4.0,
            },
            {
                "keys": ["how does newsblur work", "https://newsblur.com/faq/"],
                "clicks": 1,
                "impressions": 50,
                "ctr": 1 / 50,
                "position": 12.0,
            },
            {
                "keys": ["newsblur how to export opml", "https://forum.newsblur.com/t/export/1"],
                "clicks": 12,
                "impressions": 100,
                "ctr": 0.12,
                "position": 2.0,
            },
            {
                "keys": ["newsblur how to export opml", "https://newsblur.com/faq/"],
                "clicks": 0,
                "impressions": 5,
                "ctr": 0.0,
                "position": 18.0,
            },
        ]

        # Simulate duplicate rows coming back from both leading + broad queries.
        deduped = search_console.merge_raw_rows([raw_rows[:2], raw_rows])
        results = search_console.aggregate_query_pages(deduped, high_impressions=100, low_ctr=0.02)

        self.assertEqual(len(results), 2)
        first, second = results[0], results[1]

        self.assertEqual(first["query"], "how does newsblur work")
        self.assertEqual(first["impressions"], 200)
        self.assertEqual(first["clicks"], 2)
        self.assertAlmostEqual(first["ctr"], 0.01, places=4)
        # Impression-weighted position: (4.0 * 150 + 12.0 * 50) / 200 = 6.0 (not unweighted 8.0)
        self.assertAlmostEqual(first["position"], 6.0, places=2)
        self.assertTrue(first["matches_leading"])
        self.assertTrue(first["mentions_newsblur"])
        self.assertEqual(first["top_page"], "https://newsblur.com/features/")
        self.assertEqual(first["flags"], ["low_ctr", "split_pages"])

        self.assertEqual(second["query"], "newsblur how to export opml")
        self.assertFalse(second["matches_leading"])
        self.assertTrue(second["mentions_newsblur"])
        self.assertEqual(second["flags"], [])

    def test_403_api_disabled_raises_actionable_setup_guidance(self):
        service = Mock()
        service.sites.return_value.list.return_value.execute.side_effect = _http_error(
            403,
            "accessNotConfigured",
            (
                "Google Search Console API has not been used in project "
                "newsblur-premium before or it is disabled."
            ),
        )

        with self.assertRaises(search_console.SearchConsoleError) as ctx:
            search_console.list_sites(service, self.creds_info)

        message = str(ctx.exception)
        self.assertIn("searchconsole.googleapis.com?project=newsblur-premium", message)
        self.assertIn("newsblur-play-billing@newsblur-premium.iam.gserviceaccount.com", message)
        self.assertIn("Restricted", message)

    def test_choose_default_site_prefers_domain_property_and_rejects_ambiguous(self):
        preferred = search_console.choose_default_site(
            [
                {"siteUrl": "https://blog.newsblur.com/", "permissionLevel": "siteRestrictedUser"},
                {"siteUrl": "sc-domain:newsblur.com", "permissionLevel": "siteRestrictedUser"},
            ]
        )
        self.assertEqual(preferred, "sc-domain:newsblur.com")

        with self.assertRaises(search_console.SearchConsoleError):
            search_console.choose_default_site(
                [
                    {"siteUrl": "https://blog.newsblur.com/", "permissionLevel": "siteRestrictedUser"},
                    {"siteUrl": "https://forum.newsblur.com/", "permissionLevel": "siteRestrictedUser"},
                ]
            )
