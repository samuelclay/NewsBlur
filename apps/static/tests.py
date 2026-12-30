"""Tests for static pages, URL precedence, and Django 4.x CSRF origin trust behind HAProxy."""

from django.test import Client, SimpleTestCase, TestCase
from django.urls import resolve


class Test_StaticPageLoading(TestCase):
    """Verify static content pages render 200 without template or YAML errors."""

    fixtures = [
        "apps/rss_feeds/fixtures/initial_data.json",
    ]

    def setUp(self):
        self.client = Client(HTTP_USER_AGENT="Mozilla/5.0 (Test)")

    def test_static_pages_render(self):
        pages = [
            "/about",
            "/faq",
            "/api",
            "/press",
            "/feedback",
            "/privacy",
            "/tos",
            "/ios",
            "/android",
            "/ios/download",
            "/health-check",
            "/_haproxychk",
            "/manifest.webmanifest",
            "/.well-known/apple-app-site-association",
            "/.well-known/apple-developer-merchantid-domain-association",
            "/.well-known/assetlinks.json",
        ]
        for path in pages:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, f"{path} returned {response.status_code}")

    def test_csrf_trusted_origins_allows_https_origin_behind_http_proxy(self):
        """Behind HAProxy TLS termination, Django sees HTTP while browsers send Origin: https://...newsblur.com."""
        csrf_client = Client(enforce_csrf_checks=True, HTTP_USER_AGENT="Mozilla/5.0 (Test)")
        csrf_client.get("/account/login")
        csrf_token = csrf_client.cookies["csrftoken"].value

        for origin, host in (
            ("https://www.newsblur.com", "www.newsblur.com"),
            ("https://staging.newsblur.com", "staging.newsblur.com"),
        ):
            with self.subTest(origin=origin):
                response = csrf_client.post(
                    "/account/social/start",
                    {"provider": "google", "csrfmiddlewaretoken": csrf_token},
                    HTTP_HOST=host,
                    HTTP_ORIGIN=origin,
                )
                self.assertNotEqual(
                    response.status_code,
                    403,
                    f"CSRF rejected trusted origin {origin} behind HTTP proxy",
                )


class Test_StaticPageRouting(SimpleTestCase):
    """Verify routes with competing prefixes resolve to their intended static views."""

    def test_feedback_routes_to_static_view(self):
        """Verify /feedback hits static feedback view, not ^feed/?$ social feed view."""
        resolved = resolve("/feedback")
        self.assertEqual(resolved.func.__name__, "feedback")

    def test_api_page_routes_to_static_view(self):
        """Verify /api hits static api view, not ^api/ include."""
        resolved = resolve("/api")
        self.assertEqual(resolved.func.__name__, "api")
