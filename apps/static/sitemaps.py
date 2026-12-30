"""Sitemap definitions for public-facing pages."""

from django.contrib.sitemaps import Sitemap
from django.urls import reverse


class StaticSitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return [
            "index",
            "features",
            "pricing",
            "about",
            "contact",
            "faq",
            "what-is-rss",
            "best-rss-reader",
            "integrations",
            "api",
            "compare-readwise",
            "compare-the-old-reader",
            "compare-rss-readers",
            "alt-open-source",
            "alt-self-hosted",
            "alt-google-reader",
            "alt-feedly",
            "alt-inoreader",
            "alt-flipboard-google-news",
            "compare-feedbin",
            "feature-intelligence-training",
            "feature-ask-ai",
            "feature-listen",
            "feature-web-feeds",
            "feature-newsletters",
            "feature-search",
            "feature-archive",
            "feature-saved-stories",
            "feature-native-apps",
            "feature-mcp",
            "feature-cli",
            "feature-story-clustering",
            "feature-daily-briefing",
            "feature-discover",
            "feature-reorganize",
            "feature-reddit-and-x",
            "feature-youtube",
            "feature-import",
            "feature-team",
            "pricing-premium",
            "pricing-archive",
            "pricing-pro",
            "press",
            "privacy",
            "tos",
            "ios-static",
            "mac-static",
            "android-static",
            "web-windows-linux",
        ]

    def location(self, item):
        return reverse(item)
