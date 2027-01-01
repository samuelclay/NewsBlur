import datetime
import hashlib
import ipaddress
import uuid
from unittest.mock import MagicMock, patch

import httpx
from billiard.exceptions import SoftTimeLimitExceeded
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.client import Client, RequestFactory
from django.urls import reverse

from apps.statistics.rscrapingbee import RScrapingBee
from apps.webfeed.models import MWebFeedConfig, is_degenerate_container_xpath
from apps.webfeed.prompts import get_analysis_messages
from apps.webfeed.tasks import (
    choose_better_attempt,
    extract_image_url,
    extract_preview_stories,
    fetch_page_html,
    filter_degenerate_variants,
    parse_variants_json,
    rank_variants_by_previews,
)
from utils import feedfinder_forman
from utils import json_functions as json
from utils.webfeed_fetcher import WebFeedFetcher


class Test_ExtractPreviewStories(TestCase):
    def setUp(self):
        self.html = """
        <html><body>
        <div class="post">
            <h2><a href="/article-1">First Article</a></h2>
            <p class="excerpt">This is the first article excerpt.</p>
        </div>
        <div class="post">
            <h2><a href="/article-2">Second Article</a></h2>
            <p class="excerpt">This is the second article excerpt.</p>
        </div>
        <div class="post">
            <h2><a href="/article-3">Third Article</a></h2>
            <p class="excerpt">This is the third article excerpt.</p>
        </div>
        </body></html>
        """

    def test_extract_stories_basic(self):
        variant = {
            "story_container": "//div[@class='post']",
            "title": ".//h2/a/text()",
            "link": ".//h2/a/@href",
            "content": ".//p[@class='excerpt']/text()",
        }
        stories = extract_preview_stories(self.html, variant, "https://example.com")
        self.assertEqual(len(stories), 3)
        self.assertEqual(stories[0]["title"], "First Article")
        self.assertEqual(stories[0]["link"], "https://example.com/article-1")
        self.assertEqual(stories[0]["content"], "This is the first article excerpt.")

    def test_extract_stories_relative_links(self):
        variant = {
            "story_container": "//div[@class='post']",
            "title": ".//h2/a/text()",
            "link": ".//h2/a/@href",
        }
        stories = extract_preview_stories(self.html, variant, "https://example.com")
        self.assertTrue(stories[0]["link"].startswith("https://"))

    def test_extract_stories_bad_xpath(self):
        variant = {
            "story_container": "//div[@class='nonexistent']",
            "title": ".//h2/a/text()",
            "link": ".//h2/a/@href",
        }
        stories = extract_preview_stories(self.html, variant, "https://example.com")
        self.assertEqual(len(stories), 0)

    def test_extract_stories_invalid_html(self):
        variant = {
            "story_container": "//div",
            "title": ".//h2/text()",
            "link": ".//a/@href",
        }
        stories = extract_preview_stories("", variant, "https://example.com")
        self.assertEqual(len(stories), 0)

    def test_extract_stories_css_background_image(self):
        html = """
        <html><body>
        <div class="card">
            <div class="thumb" style="background-image: url(/images/photo1.webp); background-size: cover;"></div>
            <h2><a href="/article-1">First Article</a></h2>
        </div>
        <div class="card">
            <div class="thumb" style="background-image: url('/images/photo2.webp');"></div>
            <h2><a href="/article-2">Second Article</a></h2>
        </div>
        </body></html>
        """
        variant = {
            "story_container": "//div[@class='card']",
            "title": ".//h2/a/text()",
            "link": ".//h2/a/@href",
            "image": ".//div[@class='thumb']/@style",
        }
        stories = extract_preview_stories(html, variant, "https://example.com")
        self.assertEqual(len(stories), 2)
        self.assertEqual(stories[0]["image"], "https://example.com/images/photo1.webp")
        self.assertEqual(stories[1]["image"], "https://example.com/images/photo2.webp")


class Test_XPathBrittleness(TestCase):
    """Reproduces the csis.org failure report: an exact full-class XPath breaks
    the moment a site reorders its utility classes (or the LLM mis-copies the
    long class string), while contains() on a single stable token keeps working.

    csis.org is a Tailwind/utility-CSS site, so its story containers carry long
    class strings like "@container ts-card-slim relative". Matching the whole
    string with @class='...' is fragile both at generation time and across site
    deploys; matching contains(@class,'ts-card-slim') is not.
    """

    # The same two article cards in two layouts. HTML_REORDERED only shuffles
    # the order of the utility classes -- exactly what a front-end rebuild does.
    HTML_ORIGINAL = """
    <html><body><main>
    <article class="@container ts-card-slim relative">
        <h3 class="ts-card-slim__headline"><span>First Analysis</span></h3>
        <a class="card_overlay-link" href="/analysis/first"></a>
    </article>
    <article class="@container ts-card-slim relative">
        <h3 class="ts-card-slim__headline"><span>Second Analysis</span></h3>
        <a class="card_overlay-link" href="/analysis/second"></a>
    </article>
    </main></body></html>
    """
    HTML_REORDERED = """
    <html><body><main>
    <article class="relative ts-card-slim @container">
        <h3 class="ts-card-slim__headline"><span>First Analysis</span></h3>
        <a class="card_overlay-link" href="/analysis/first"></a>
    </article>
    <article class="relative ts-card-slim @container">
        <h3 class="ts-card-slim__headline"><span>Second Analysis</span></h3>
        <a class="card_overlay-link" href="/analysis/second"></a>
    </article>
    </main></body></html>
    """

    EXACT_VARIANT = {
        "story_container": "//article[@class='@container ts-card-slim relative']",
        "title": ".//h3/span/text()",
        "link": ".//a/@href",
    }
    CONTAINS_VARIANT = {
        "story_container": "//article[contains(@class,'ts-card-slim')]",
        "title": ".//h3/span/text()",
        "link": ".//a/@href",
    }

    def test_exact_class_match_works_on_original_layout(self):
        stories = extract_preview_stories(self.HTML_ORIGINAL, self.EXACT_VARIANT, "https://csis.org")
        self.assertEqual(len(stories), 2)

    def test_exact_class_match_breaks_when_classes_reorder(self):
        # The bug: a trivial utility-class reorder yields zero stories.
        stories = extract_preview_stories(self.HTML_REORDERED, self.EXACT_VARIANT, "https://csis.org")
        self.assertEqual(len(stories), 0)

    def test_contains_match_is_robust_to_reorder(self):
        # The fix: contains() on a stable token extracts in both layouts.
        original = extract_preview_stories(self.HTML_ORIGINAL, self.CONTAINS_VARIANT, "https://csis.org")
        reordered = extract_preview_stories(self.HTML_REORDERED, self.CONTAINS_VARIANT, "https://csis.org")
        self.assertEqual(len(original), 2)
        self.assertEqual(len(reordered), 2)
        self.assertEqual(original[0]["title"], "First Analysis")


class Test_ExtractImageUrl(TestCase):
    def test_plain_url_passthrough(self):
        self.assertEqual(extract_image_url("/images/photo.jpg"), "/images/photo.jpg")

    def test_absolute_url_passthrough(self):
        self.assertEqual(extract_image_url("https://example.com/photo.jpg"), "https://example.com/photo.jpg")

    def test_css_background_image_unquoted(self):
        result = extract_image_url("background-image: url(/images/photo.jpg); background-size: cover;")
        self.assertEqual(result, "/images/photo.jpg")

    def test_css_background_image_single_quoted(self):
        result = extract_image_url("background-image: url('/images/photo.jpg')")
        self.assertEqual(result, "/images/photo.jpg")

    def test_css_background_image_double_quoted(self):
        result = extract_image_url('background-image: url("/images/photo.jpg")')
        self.assertEqual(result, "/images/photo.jpg")

    def test_none_input(self):
        self.assertIsNone(extract_image_url(None))

    def test_empty_string(self):
        self.assertIsNone(extract_image_url(""))

    def test_data_uri(self):
        result = extract_image_url("background-image: url(data:image/png;base64,ABC123)")
        self.assertEqual(result, "data:image/png;base64,ABC123")


class Test_ParseVariantsJson(TestCase):
    def test_plain_json_array(self):
        self.assertEqual(parse_variants_json('[{"a": 1}]'), [{"a": 1}])

    def test_strips_code_fences(self):
        self.assertEqual(parse_variants_json('```json\n[{"a": 1}]\n```'), [{"a": 1}])

    def test_invalid_json_returns_none(self):
        self.assertIsNone(parse_variants_json("not json at all"))

    def test_non_list_returns_none(self):
        self.assertIsNone(parse_variants_json('{"a": 1}'))

    def test_empty_list_returns_empty_list(self):
        self.assertEqual(parse_variants_json("[]"), [])


class Test_RankVariantsByPreviews(TestCase):
    def test_ranks_by_story_count_descending(self):
        variants = [
            {"label": "few", "preview_stories": [{"t": 1}]},
            {"label": "many", "preview_stories": [{"t": 1}, {"t": 2}, {"t": 3}]},
            {"label": "none", "preview_stories": []},
        ]
        ranked, usable = rank_variants_by_previews(variants)
        self.assertEqual([v["label"] for v in ranked], ["many", "few", "none"])
        self.assertEqual(usable, 2)
        # index is renumbered to match the new display order
        self.assertEqual([v["index"] for v in ranked], [0, 1, 2])

    def test_zero_usable_when_no_previews(self):
        ranked, usable = rank_variants_by_previews([{"preview_stories": []}, {"preview_stories": []}])
        self.assertEqual(usable, 0)

    def test_stable_order_for_ties(self):
        variants = [
            {"label": "a", "preview_stories": [{"t": 1}]},
            {"label": "b", "preview_stories": [{"t": 1}]},
        ]
        ranked, usable = rank_variants_by_previews(variants)
        self.assertEqual([v["label"] for v in ranked], ["a", "b"])
        self.assertEqual(usable, 2)


class Test_ChooseBetterAttempt(TestCase):
    def test_prefers_more_usable(self):
        first = ([{"x": 1}], 0, "ra")
        second = ([{"y": 1}], 2, "rb")
        self.assertIs(choose_better_attempt(first, second), second)

    def test_keeps_first_when_it_has_more(self):
        first = ([{"x": 1}], 3, "ra")
        second = ([{"y": 1}], 1, "rb")
        self.assertIs(choose_better_attempt(first, second), first)

    def test_falls_back_to_nonempty_when_both_zero(self):
        first = (None, 0, "ra")
        second = ([{"y": 1}], 0, "rb")
        self.assertIs(choose_better_attempt(first, second), second)

    def test_both_unparseable_returns_first(self):
        first = (None, 0, "ra")
        second = (None, 0, "rb")
        self.assertIs(choose_better_attempt(first, second), first)


class Test_AnalysisMessages(TestCase):
    def test_system_prompt_steers_to_contains_matching(self):
        msgs = get_analysis_messages("https://example.com", "<html></html>")
        system = msgs[0]["content"]
        self.assertIn("contains(@class", system)
        self.assertIn("NEVER match the whole class attribute", system)

    def test_retry_appends_nudge(self):
        base = get_analysis_messages("https://example.com", "<html></html>", retry=False)
        retried = get_analysis_messages("https://example.com", "<html></html>", retry=True)
        self.assertNotIn("RETRY NOTE", base[1]["content"])
        self.assertIn("RETRY NOTE", retried[1]["content"])


class Test_GuidGeneration(TestCase):
    def test_guid_from_permalink(self):
        fetcher = MagicMock(spec=WebFeedFetcher)
        fetcher.feed = MagicMock()
        fetcher.feed.pk = 1
        fetcher._generate_guid = WebFeedFetcher._generate_guid.__get__(fetcher)

        guid = fetcher._generate_guid("https://example.com/article-1", "Article 1")
        expected = hashlib.sha256("https://example.com/article-1".encode("utf-8")).hexdigest()[:32]
        self.assertEqual(guid, expected)

    def test_guid_from_permalink_normalized(self):
        fetcher = MagicMock(spec=WebFeedFetcher)
        fetcher.feed = MagicMock()
        fetcher.feed.pk = 1
        fetcher._generate_guid = WebFeedFetcher._generate_guid.__get__(fetcher)

        guid1 = fetcher._generate_guid("https://example.com/article/", "Article")
        guid2 = fetcher._generate_guid("https://example.com/article", "Article")
        self.assertEqual(guid1, guid2)

    def test_guid_from_title_fallback(self):
        fetcher = MagicMock(spec=WebFeedFetcher)
        fetcher.feed = MagicMock()
        fetcher.feed.pk = 42
        fetcher._generate_guid = WebFeedFetcher._generate_guid.__get__(fetcher)

        guid = fetcher._generate_guid(None, "Some Title")
        expected = hashlib.sha256("42:some title".encode("utf-8")).hexdigest()[:32]
        self.assertEqual(guid, expected)

    def test_guid_length(self):
        fetcher = MagicMock(spec=WebFeedFetcher)
        fetcher.feed = MagicMock()
        fetcher.feed.pk = 1
        fetcher._generate_guid = WebFeedFetcher._generate_guid.__get__(fetcher)

        guid = fetcher._generate_guid("https://example.com/test", "Test")
        self.assertEqual(len(guid), 32)


class Test_MWebFeedConfig(TestCase):
    def test_record_failure_triggers_reanalysis(self):
        config = MWebFeedConfig(
            feed_id=99999,
            url="https://example.com",
            story_container_xpath="//div",
            title_xpath=".//h2/text()",
            link_xpath=".//a/@href",
        )
        config.save = MagicMock()

        config.record_failure()
        self.assertEqual(config.consecutive_failures, 1)
        self.assertFalse(config.needs_reanalysis)

        config.record_failure()
        self.assertEqual(config.consecutive_failures, 2)
        self.assertFalse(config.needs_reanalysis)

        config.record_failure()
        self.assertEqual(config.consecutive_failures, 3)
        self.assertTrue(config.needs_reanalysis)

    def test_record_success_resets_failures(self):
        config = MWebFeedConfig(
            feed_id=99999,
            url="https://example.com",
            story_container_xpath="//div",
            title_xpath=".//h2/text()",
            link_xpath=".//a/@href",
            consecutive_failures=5,
            needs_reanalysis=True,
        )
        config.save = MagicMock()

        config.record_success()
        self.assertEqual(config.consecutive_failures, 0)
        self.assertFalse(config.needs_reanalysis)
        self.assertIsNotNone(config.last_successful_extract)


class Test_FeedParserFormat(TestCase):
    def test_feedparser_result_structure(self):
        from utils.webfeed_fetcher import FeedParserResult

        fpf = FeedParserResult(
            entries=[{"title": "Test", "link": "https://example.com", "guid": "abc123"}],
            feed_title="Test Feed",
            feed_link="https://example.com",
        )
        self.assertEqual(len(fpf.entries), 1)
        self.assertEqual(fpf.encoding, "utf-8")
        self.assertEqual(fpf.feed.title, "Test Feed")
        self.assertEqual(fpf.status, 200)
        self.assertEqual(fpf.bozo, 0)

    def test_link_free_story_uses_source_page_permalink(self):
        fetcher = WebFeedFetcher.__new__(WebFeedFetcher)
        fetcher.feed = MagicMock()
        fetcher.url = "https://example.com/releases"

        fpf = fetcher._to_feedparser_format(
            [
                {
                    "title": "Version 1.2.3",
                    "link": None,
                    "guid": "release-1.2.3",
                    "content": "Release notes",
                }
            ]
        )

        self.assertEqual(fpf.entries[0]["link"], "https://example.com/releases")


class Test_UrlIsFeed(TestCase):
    """feedfinder_forman.url_is_feed answers the narrow question "is the document
    at this URL already a feed?" so the Web Feed page-monitoring flow can hand a
    real feed URL off to a normal (free) subscription. It must say yes for a URL
    that itself serves feed content, and no for a web *page* that merely links to
    a feed -- that referenced feed may not be what the user wants.
    apps/webfeed/tests.py
    """

    ATOM = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom"><title>Bubbles Briefing</title>'
        "<entry><title>An entry</title></entry></feed>"
    )
    RSS = (
        '<?xml version="1.0"?><rss version="2.0"><channel><title>X</title>'
        "<item><title>An item</title></item></channel></rss>"
    )
    JSON_FEED = '{"version":"https://jsonfeed.org/version/1","title":"X","items":[{"id":"1"}]}'
    HTML_WITH_FEED_LINK = (
        "<!doctype html><html><head>"
        '<link rel="alternate" type="application/rss+xml" href="/feed">'
        "</head><body><h1>A web page</h1></body></html>"
    )
    HTML_PLAIN = "<!doctype html><html><head><title>Hi</title></head><body><p>hello</p></body></html>"

    def _patch_fetch(self, text):
        return patch.object(feedfinder_forman.FeedFinder, "get_feed", return_value=text)

    def test_atom_url_is_feed(self):
        with self._patch_fetch(self.ATOM):
            self.assertTrue(feedfinder_forman.url_is_feed("https://bubbles.town/briefing/feed"))

    def test_rss_url_is_feed(self):
        with self._patch_fetch(self.RSS):
            self.assertTrue(feedfinder_forman.url_is_feed("https://example.com/rss.xml"))

    def test_json_feed_url_is_feed(self):
        with self._patch_fetch(self.JSON_FEED):
            self.assertTrue(feedfinder_forman.url_is_feed("https://example.com/feed.json"))

    def test_html_page_with_feed_link_is_not_feed(self):
        # The user explicitly wants the Web Feed flow left alone for a web page
        # that happens to reference an RSS feed.
        with self._patch_fetch(self.HTML_WITH_FEED_LINK):
            self.assertFalse(feedfinder_forman.url_is_feed("https://example.com/"))

    def test_plain_html_page_is_not_feed(self):
        with self._patch_fetch(self.HTML_PLAIN):
            self.assertFalse(feedfinder_forman.url_is_feed("https://example.com/"))

    def test_unfetchable_url_is_not_feed(self):
        with self._patch_fetch(None):
            self.assertFalse(feedfinder_forman.url_is_feed("https://example.com/"))


class Test_WebFeedAnalyzeRedirectsRealFeeds(TestCase):
    """Reproduces forum report "Cannot subscribe to rss feeds any more": pasting a
    real RSS/Atom feed URL into the Web Feed tab ran the Premium-Archive
    page-monitoring analysis instead of just subscribing. The analyze endpoint
    should short-circuit (code 2) when the URL is itself a feed, and only run the
    page analysis (code 1) for an actual web page.
    apps/webfeed/tests.py
    """

    def setUp(self):
        self.user = User.objects.create_user("webfeed_tester", "wf@example.com", "test")
        self.client = Client()
        self.client.force_login(self.user)

    @patch("apps.webfeed.views.AnalyzeWebFeedPage.apply_async")
    @patch("apps.webfeed.views.RTrendingWebFeed.record_analysis")
    @patch("utils.feedfinder_forman.url_is_feed", return_value=True)
    def test_real_feed_url_redirects_to_subscribe(self, mock_is_feed, mock_record, mock_task):
        response = self.client.post(reverse("webfeed-analyze"), {"url": "https://bubbles.town/briefing/feed"})
        data = json.decode(response.content)
        self.assertEqual(data["code"], 2)
        self.assertEqual(data["feed_address"], "https://bubbles.town/briefing/feed")
        # The expensive page-monitoring analysis must NOT run for a real feed.
        mock_task.assert_not_called()

    @patch("apps.webfeed.views.AnalyzeWebFeedPage.apply_async")
    @patch("apps.webfeed.views.RTrendingWebFeed.record_analysis")
    @patch("utils.feedfinder_forman.url_is_feed", return_value=False)
    def test_web_page_still_runs_analysis(self, mock_is_feed, mock_record, mock_task):
        response = self.client.post(reverse("webfeed-analyze"), {"url": "https://example.com/"})
        data = json.decode(response.content)
        self.assertEqual(data["code"], 1)
        # A real web page keeps the page-monitoring flow.
        mock_task.assert_called_once()


class Test_AnalyzeWebFeedPageModel(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("webfeed_model_tester", "wf-model@example.com", "test")

    @patch("apps.statistics.rtrending_webfeeds.RTrendingWebFeed.record_analysis_result")
    @patch("apps.webfeed.tasks.fetch_page_html", side_effect=SoftTimeLimitExceeded())
    @patch("apps.webfeed.tasks.redis.Redis")
    def test_a_page_too_slow_to_fetch_tells_the_reader_it_timed_out(
        self, mock_redis, mock_fetch, mock_record_result
    ):
        """The task's time limit can run out while the page is still being fetched, before the
        model is involved. The error handler crashed there, so the reader waited on a page that
        never answered."""
        from apps.webfeed.tasks import AnalyzeWebFeedPage

        result = AnalyzeWebFeedPage(self.user.pk, "https://example.com/slow", request_id="slow")

        self.assertEqual(result["code"], -1)
        channel, message = mock_redis.return_value.publish.call_args.args
        event = json.decode(message.split(":", 1)[1])
        self.assertEqual((channel, event["type"], event["request_id"]), (self.user.username, "error", "slow"))
        self.assertEqual(event["error"], "Analysis timed out. Please try again.")
        mock_record_result.assert_called_once_with(success=False)

    @patch("apps.statistics.rtrending_webfeeds.RTrendingWebFeed.record_analysis_result")
    @patch("apps.webfeed.tasks.LLMCostTracker")
    @patch("apps.ask_ai.providers.get_briefing_provider")
    @patch("apps.webfeed.tasks.fetch_page_html")
    @patch("apps.webfeed.tasks.redis.Redis")
    def test_analysis_uses_luna_medium_thinking_and_openai_cost_labels(
        self, mock_redis, mock_fetch, mock_get_provider, mock_cost, mock_record_result
    ):
        from apps.webfeed.tasks import AnalyzeWebFeedPage

        mock_fetch.return_value = """
        <html><head><title>Example</title></head><body><main>
        <article class="post">
            <h2><a href="/one">First Story</a></h2>
            <p class="summary">One summary.</p>
        </article>
        </main></body></html>
        """

        mock_provider = MagicMock()
        mock_provider.is_configured.return_value = True
        mock_provider.stream_response.return_value = [
            json.encode(
                [
                    {
                        "label": "Main stories",
                        "description": "Primary article list",
                        "story_container": "//article[contains(@class, 'post')]",
                        "title": ".//h2/a/text()",
                        "link": ".//h2/a/@href",
                        "content": ".//p[contains(@class, 'summary')]/text()",
                        "image": None,
                        "author": None,
                        "date": None,
                    }
                ]
            )
        ]
        mock_provider.get_last_usage.return_value = (100, 25)
        mock_get_provider.return_value = (mock_provider, "gpt-6-luna")

        request_id = "shared-request-id"
        result = AnalyzeWebFeedPage(self.user.pk, "https://example.com/", request_id=request_id)

        self.assertEqual(result["code"], 1)
        mock_get_provider.assert_called_once_with("openai")
        mock_provider.stream_response.assert_called_once()
        self.assertEqual(
            mock_provider.stream_response.call_args.kwargs["thinking_config"],
            {"reasoning_effort": "medium"},
        )
        mock_cost.record_usage.assert_called_once()
        self.assertEqual(mock_cost.record_usage.call_args.kwargs["provider"], "openai")
        self.assertEqual(mock_cost.record_usage.call_args.kwargs["model"], "gpt-6-luna")
        self.assertEqual(mock_cost.record_usage.call_args.kwargs["feature"], "webfeed")
        mock_record_result.assert_called_once_with(success=True)
        stored_keys = {call.args[0] for call in mock_redis.return_value.set.call_args_list}
        self.assertEqual(
            stored_keys,
            {
                f"webfeed:status:{self.user.pk}:{request_id}",
                f"webfeed:results:{self.user.pk}:{request_id}",
            },
        )


class Test_DegenerateContainerXPaths(TestCase):
    """A container XPath pinned to specific item ids can only ever re-match the
    analysis-time items, so the feed never finds a new story. See
    is_degenerate_container_xpath in apps/webfeed/models.py."""

    def test_hardcoded_item_ids_are_degenerate(self):
        # The exact pattern that froze a production AbeBooks web feed.
        xpath = (
            "//li[@data-test-id='listing-item-32438580283' or "
            "@data-test-id='listing-item-32414887644' or "
            "@data-test-id='listing-item-32297928829' or "
            "@data-test-id='listing-item-32283704996']"
        )
        self.assertTrue(is_degenerate_container_xpath(xpath))

    def test_single_item_id_is_degenerate(self):
        self.assertTrue(is_degenerate_container_xpath("//div[@id='post-84721']"))

    def test_long_or_chain_is_degenerate(self):
        xpath = "//li[@data-name='alpha' or @data-name='beta' or " "@data-name='gamma' or @data-name='delta']"
        self.assertTrue(is_degenerate_container_xpath(xpath))

    def test_generic_containers_are_fine(self):
        for xpath in [
            "//li[contains(@class, 'result-item')]",
            "//div[contains(@class, 'post')]",
            "//li[contains(@class, 'result-item') or @data-srp-item-role='listing']"
            " | //ul[@id='srp-search-results-list']/li",
            "//li[starts-with(@data-test-id, 'listing-item-')]",
            "//article",
        ]:
            self.assertFalse(is_degenerate_container_xpath(xpath), xpath)

    def test_empty_is_not_degenerate(self):
        self.assertFalse(is_degenerate_container_xpath(""))
        self.assertFalse(is_degenerate_container_xpath(None))

    def test_filter_drops_only_degenerate_variants(self):
        variants = [
            {"story_container": "//li[contains(@class, 'result-item')]", "title": ".//a/text()"},
            {"story_container": "//li[@data-test-id='listing-item-32438580283']", "title": ".//a/text()"},
        ]
        kept = filter_degenerate_variants(variants)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["story_container"], "//li[contains(@class, 'result-item')]")


class Test_WebFeedNotifiesSubscribers(TestCase):
    """New webfeed stories must run the same subscriber notification steps as the
    regular fetch pipeline, or unread counts never update until the user opens the
    feed by hand. See Feed.update_webfeed in apps/rss_feeds/models.py."""

    def make_feed(self):
        from apps.rss_feeds.models import Feed

        return Feed(
            pk=101,
            feed_title="AbeBooks search",
            feed_address="webfeed:https://example.com/search",
            archive_subscribers=1,
        )

    @patch("utils.feed_fetcher.FeedFetcherWorker")
    @patch("utils.feed_fetcher.ProcessFeed")
    @patch("utils.webfeed_fetcher.WebFeedFetcher")
    def test_new_stories_notify_subscribers(self, MockFetcher, MockProcess, MockWorker):
        feed = self.make_feed()
        MockFetcher.return_value.fetch.return_value = MagicMock()
        MockProcess.return_value.process.return_value = (0, {"new": 3, "updated": 0, "same": 9})

        feed.update_webfeed()

        worker = MockWorker.return_value
        worker.publish_to_subscribers.assert_called_once_with(feed, 3)
        worker.count_unreads_for_subscribers.assert_called_once_with(feed, new_story_count=3)

    @patch("utils.feed_fetcher.FeedFetcherWorker")
    @patch("utils.feed_fetcher.ProcessFeed")
    @patch("utils.webfeed_fetcher.WebFeedFetcher")
    def test_no_new_stories_skips_notification(self, MockFetcher, MockProcess, MockWorker):
        feed = self.make_feed()
        MockFetcher.return_value.fetch.return_value = MagicMock()
        MockProcess.return_value.process.return_value = (0, {"new": 0, "updated": 2, "same": 10})

        feed.update_webfeed()

        MockWorker.assert_not_called()

    @patch("utils.feed_fetcher.FeedFetcherWorker")
    @patch("utils.feed_fetcher.ProcessFeed")
    @patch("utils.webfeed_fetcher.WebFeedFetcher")
    def test_failed_fetch_skips_processing(self, MockFetcher, MockProcess, MockWorker):
        feed = self.make_feed()
        MockFetcher.return_value.fetch.return_value = None

        feed.update_webfeed()

        MockProcess.assert_not_called()
        MockWorker.assert_not_called()


class Test_HashedUtilityClassXPaths(TestCase):
    """AbeBooks' hashed atomic-CSS classes (d_fc, d_fa, d_hr) churn on every site
    rebuild, so containers matched on them die at the next deploy. The July 19
    analyses produced d_hr containers that never extracted a story."""

    def test_hashed_atomic_class_is_degenerate(self):
        self.assertTrue(is_degenerate_container_xpath("//li[contains(@class, 'd_hr')]"))
        self.assertTrue(is_degenerate_container_xpath("//li[contains(@class, 'd_fc')]"))
        self.assertTrue(is_degenerate_container_xpath("//ul[@id='srp-results']/li[contains(@class, 'a_b1')]"))

    def test_semantic_tokens_are_fine(self):
        for xpath in [
            "//li[contains(@class, 'result-item')]",
            "//div[contains(@class, 'story_card')]",
            "//article[contains(@class, 'post')]",
        ]:
            self.assertFalse(is_degenerate_container_xpath(xpath), xpath)


class Test_EmptySearchResults(TestCase):
    """A results page that says the search matched nothing is a healthy feed with
    zero stories: it must not count toward reanalysis or flag exception 590."""

    def make_fetcher(self, html):
        from apps.rss_feeds.models import Feed

        feed = Feed(
            pk=202,
            feed_title="Empty search",
            feed_address="webfeed:https://example.com/search?q=rare",
            archive_subscribers=1,
        )
        config = MagicMock()
        config.story_container_xpath = "//li[contains(@class, 'result-item')]"
        with patch.object(MWebFeedConfig, "get_config", return_value=config):
            fetcher = WebFeedFetcher(feed)
        fetcher.config = config
        fetcher._fetch_html = lambda: html
        return fetcher, config, feed

    def test_no_results_page_records_success_not_failure(self):
        html = "<html><body><h2>No exact matches</h2><p>Try a new search.</p></body></html>"
        fetcher, config, feed = self.make_fetcher(html)
        feed.has_feed_exception = True
        feed.exception_code = 590
        with patch.object(type(feed), "save") as mock_save:
            result = fetcher.fetch()
        self.assertIsNone(result)
        config.record_success.assert_called_once()
        config.record_failure.assert_not_called()
        self.assertFalse(feed.has_feed_exception)
        mock_save.assert_called_once()

    def test_zero_extraction_without_marker_still_counts_as_failure(self):
        html = "<html><body><div class='totally-different-markup'>listings here</div></body></html>"
        fetcher, config, feed = self.make_fetcher(html)
        config.needs_reanalysis = False
        result = fetcher.fetch()
        self.assertIsNone(result)
        config.record_failure.assert_called_once()
        config.record_success.assert_not_called()


class Test_InitialFetchIsForced(TestCase):
    """The first fetch after subscribing must bypass the per-domain fetch budget:
    a deferred initial fetch leaves a brand-new feed empty for an hour or more on
    a saturated domain, which reads as a broken subscription."""

    @patch("apps.webfeed.tasks.redis.Redis")
    @patch("apps.webfeed.tasks.User")
    def test_fetch_webfeed_forces_update(self, MockUser, MockRedis):
        from apps.webfeed.tasks import FetchWebFeed

        feed = MagicMock()
        with patch("apps.rss_feeds.models.Feed.get_by_id", return_value=feed):
            FetchWebFeed(feed_id=101, user_id=1)
        feed.update.assert_called_once_with(force=True)


class Test_WebFeedProxySkips(TestCase):
    """Bot challenges and the per-host daily credit cap in WebFeedFetcher._fetch_html
    (utils/webfeed_fetcher.py): neither should cost a ScrapingBee credit or count as a failure."""

    URL = "https://www.abebooks.com/servlet/SearchResults?an=keynes"

    def _fetcher(self, last_direct_fetch=None):
        fetcher = WebFeedFetcher.__new__(WebFeedFetcher)
        fetcher.feed = MagicMock(log_title="AbeBooks: keynes")
        fetcher.url = self.URL
        fetcher.config = MWebFeedConfig(
            feed_id=99999,
            url=self.URL,
            story_container_xpath="//div",
            title_xpath=".//h2/text()",
            link_xpath=".//a/@href",
            last_direct_fetch=last_direct_fetch,
        )
        fetcher.config.save = MagicMock()
        fetcher.config.record_failure = MagicMock()
        fetcher.skip_reason = None
        return fetcher

    def _response(self, status_code, body=b"<html>Just a moment</html>"):
        response = MagicMock()
        response.status_code = status_code
        response.content = body
        response.headers = {"Content-Type": "text/html; charset=utf-8"}
        response.text = body.decode("utf-8")
        return response

    def _isolate_proxy_usage(self):
        # apps/statistics/rscrapingbee.py uses daily and billing-period keys in a shared Redis.
        period = "webfeed-test-" + uuid.uuid4().hex
        for method in ("_date", "period_key"):
            clock = patch.object(RScrapingBee, method, return_value=period)
            clock.start()
            self.addCleanup(clock.stop)
        keys = ("sbCalls", "sbDomains", "sbCredits", "sbDomainCredits", "sbUserCredits", "sbUsersCharged")
        self.addCleanup(RScrapingBee._redis().delete, *[f"{key}:{period}" for key in keys])
        return period

    @override_settings(SCRAPINGBEE_API_KEY="test-key", SCRAPINGBEE_USER_PERIOD_CREDIT_BUDGET=2)
    @patch("utils.webfeed_fetcher.validate_public_url")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("apps.webfeed.tasks.requests.get")
    @patch("apps.webfeed.tasks.fetch_kasaro")
    def test_reader_proxy_spend_follows_web_feeds_across_hosts(self, backup, proxy, direct, validate):
        period = self._isolate_proxy_usage()
        direct.return_value = self._response(403)
        proxy.return_value = self._response(200, b"<html><div><h2>Title</h2></div></html>")
        proxy.return_value.headers["Spb-cost"] = "2"
        first = self._fetcher()
        second = self._fetcher()
        second.url = "https://second.example.org/stories"
        for fetcher in (first, second):
            fetcher.feed.has_multiple_active_subscribers.return_value = False
            fetcher.feed.proxy_budget_subscriber_ids.return_value = [42]

        self.assertIn("Title", first._fetch_html())
        self.assertIsNone(second.fetch())
        self.assertEqual(proxy.call_count, 1)
        backup.assert_not_called()
        second.config.record_failure.assert_not_called()
        self.assertEqual(RScrapingBee.user_credits_this_period([42]), {42: 2})
        self.assertEqual(int(RScrapingBee._redis().hget(f"sbCalls:{period}", "webfeed:user_budget")), 1)
        direct.return_value = self._response(200, b"<html><h2>Available directly</h2></html>")
        self.assertIn("Available directly", first._fetch_html())
        self.assertEqual(proxy.call_count, 1)

    @override_settings(SCRAPINGBEE_API_KEY="test-key", SCRAPINGBEE_USER_PERIOD_CREDIT_BUDGET=1)
    @patch("utils.webfeed_fetcher.validate_public_url")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("apps.webfeed.tasks.requests.get")
    def test_shared_web_feed_still_fetches_and_accounts_for_subscribers(self, proxy, direct, validate):
        self._isolate_proxy_usage()
        RScrapingBee.record("feed", 200, credits=1, user_ids=[42, 73])
        fetcher = self._fetcher()
        fetcher.feed.has_multiple_active_subscribers.return_value = True
        fetcher.feed.proxy_budget_subscriber_ids.return_value = [42, 73]
        direct.return_value = self._response(403)
        proxy.return_value = self._response(200, b"<html><h2>Shared article</h2></html>")
        self.assertIn("Shared article", fetcher._fetch_html())
        self.assertEqual(RScrapingBee.user_credits_this_period([42, 73]), {42: 2, 73: 2})

    @override_settings(SCRAPINGBEE_API_KEY="primary", KASARO_API_KEY="backup")
    @patch("utils.url_safety._resolve_hostname", return_value={ipaddress.ip_address("93.184.216.34")})
    @patch("apps.statistics.rscrapingbee.RScrapingBee.host_over_budget", return_value=False)
    @patch("apps.statistics.rscrapingbee.RScrapingBee.record_response")
    @patch("httpx.HTTPTransport.handle_request")
    def test_preview_and_scheduled_fetch_recover_the_same_html(self, transport, record, budget, dns):
        html = "<html><div><h2>Éditions</h2></div></html>"
        transport.side_effect = lambda request: httpx.Response(200, content=html.encode())
        fetcher = self._fetcher()
        fetcher.feed.is_private_branch = False
        with patch("requests.request", return_value=self._response(403)), patch("requests.get") as primary:
            for status in (500, 429):
                with self.subTest(status=status):
                    primary.return_value = self._response(status)
                    self.assertEqual(fetch_page_html(self.URL), html)
                    self.assertEqual(fetcher._fetch_html(), html)
        self.assertIsNone(fetcher.config.last_direct_fetch)

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.webfeed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("utils.webfeed_fetcher.requests.get")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("utils.webfeed_fetcher.validate_public_url")
    def test_challenge_on_a_site_other_servers_reach_skips_the_proxy(
        self, mock_validate, mock_direct, mock_proxy, mock_budget
    ):
        mock_direct.return_value = self._response(202)
        fetcher = self._fetcher(last_direct_fetch=datetime.datetime.utcnow() - datetime.timedelta(minutes=10))

        result = fetcher.fetch()

        self.assertIsNone(result)
        mock_proxy.assert_not_called()
        fetcher.config.record_failure.assert_not_called()
        self.assertIn("bot challenge (202)", fetcher.skip_reason)

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.webfeed_fetcher.RScrapingBee.record_response")
    @patch("utils.webfeed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("utils.webfeed_fetcher.requests.get")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("utils.webfeed_fetcher.validate_public_url")
    def test_challenge_on_a_site_that_blocks_every_server_still_uses_the_proxy(
        self, mock_validate, mock_direct, mock_proxy, mock_budget, mock_record
    ):
        mock_direct.return_value = self._response(403)
        mock_proxy.return_value = self._response(
            200, b"<html><div><h2>Title</h2><a href='/x'>x</a></div></html>"
        )
        fetcher = self._fetcher(last_direct_fetch=None)

        html = fetcher._fetch_html()

        self.assertIn("Title", html)
        mock_proxy.assert_called_once()
        self.assertIsNone(fetcher.skip_reason)

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.webfeed_fetcher.RScrapingBee.record_response")
    @patch("utils.webfeed_fetcher.RScrapingBee.host_over_budget", return_value=False)
    @patch("utils.webfeed_fetcher.requests.get")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("utils.webfeed_fetcher.validate_public_url")
    def test_stale_direct_fetch_means_the_site_blocks_every_server(
        self, mock_validate, mock_direct, mock_proxy, mock_budget, mock_record
    ):
        mock_direct.return_value = self._response(202)
        mock_proxy.return_value = self._response(200, b"<html><div><h2>Title</h2></div></html>")
        fetcher = self._fetcher(last_direct_fetch=datetime.datetime.utcnow() - datetime.timedelta(days=2))

        html = fetcher._fetch_html()

        self.assertIn("Title", html)
        mock_proxy.assert_called_once()

    @patch("utils.webfeed_fetcher.requests.get")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("utils.webfeed_fetcher.validate_public_url")
    def test_direct_success_records_last_direct_fetch(self, mock_validate, mock_direct, mock_proxy):
        mock_direct.return_value = self._response(200, b"<html><div><h2>Title</h2></div></html>")
        fetcher = self._fetcher(last_direct_fetch=None)

        html = fetcher._fetch_html()

        self.assertIn("Title", html)
        mock_proxy.assert_not_called()
        age = datetime.datetime.utcnow() - fetcher.config.last_direct_fetch
        self.assertLess(age, datetime.timedelta(minutes=1))

    @override_settings(SCRAPINGBEE_API_KEY="test-key")
    @patch("utils.webfeed_fetcher.RScrapingBee.record_capped")
    @patch("utils.webfeed_fetcher.RScrapingBee.host_over_budget", return_value=True)
    @patch("utils.webfeed_fetcher.requests.get")
    @patch("utils.webfeed_fetcher.safe_requests_get")
    @patch("utils.webfeed_fetcher.validate_public_url")
    def test_host_over_daily_credit_cap_skips_proxies_without_failing(
        self, mock_validate, mock_direct, mock_proxy, mock_budget, mock_capped
    ):
        mock_direct.return_value = self._response(403)
        fetcher = self._fetcher(last_direct_fetch=None)

        result = fetcher.fetch()

        self.assertIsNone(result)
        mock_proxy.assert_not_called()
        fetcher.config.record_failure.assert_not_called()
        mock_capped.assert_called_once_with("webfeed", url=self.URL)
        self.assertIn("daily proxy credit cap", fetcher.skip_reason)


class Test_WebFeedStatus(TestCase):
    """apps/webfeed/views.py must preserve the worker payload for the iOS poller."""

    def setUp(self):
        self.user = User.objects.create_user("webfeed_poll_tester")
        self.client.force_login(self.user)
        self.request_id = "12345678-1234-1234-1234-123456789012"

    @patch("apps.statistics.rtrending_webfeeds.RTrendingWebFeed.record_analysis_result")
    @patch("apps.webfeed.tasks.fetch_page_html", return_value=None)
    @patch("apps.webfeed.tasks.redis.Redis")
    def test_same_request_id_is_isolated_between_users(self, redis_client, mock_fetch, mock_record):
        from apps.webfeed.tasks import AnalyzeWebFeedPage

        other_user = User.objects.create_user("other_webfeed_poll_tester")
        stored = {}
        redis_client.return_value.set.side_effect = lambda key, value, **kwargs: stored.update({key: value})
        redis_client.return_value.get.side_effect = stored.get

        AnalyzeWebFeedPage(self.user.pk, "https://example.com/first", request_id=self.request_id)
        owner_response = self.client.get("/webfeed/status", {"request_id": self.request_id})
        self.assertEqual(json.decode(owner_response.content)["url"], "https://example.com/first")

        self.client.force_login(other_user)
        other_response = self.client.get("/webfeed/status", {"request_id": self.request_id})
        other_data = json.decode(other_response.content)
        self.assertEqual(other_data["code"], -1)
        self.assertEqual(other_data["status"], "unknown")
        self.assertNotIn("url", other_data)

        AnalyzeWebFeedPage(other_user.pk, "https://example.com/second", request_id=self.request_id)
        other_response = self.client.get("/webfeed/status", {"request_id": self.request_id})
        self.assertEqual(json.decode(other_response.content)["url"], "https://example.com/second")
        self.client.force_login(self.user)
        owner_response = self.client.get("/webfeed/status", {"request_id": self.request_id})
        self.assertEqual(json.decode(owner_response.content)["url"], "https://example.com/first")

    @patch("apps.webfeed.views.redis.Redis")
    def test_complete_includes_preview_patterns_and_page_title(self, redis_client):
        variants = {
            "page_title": "Example Stories",
            "html_hash": "page-hash",
            "variants": [
                {
                    "story_container": "//article",
                    "title": ".//h2/text()",
                    "preview_stories": [{"title": "First story", "link": "https://example.com/story"}],
                }
            ],
        }
        stored = {
            f"webfeed:status:{self.user.pk}:{self.request_id}": json.encode({"type": "complete"}),
            f"webfeed:results:{self.user.pk}:{self.request_id}": json.encode(variants),
            f"webfeed:results:{self.request_id}": json.encode({"page_title": "Another user's result"}),
        }
        redis_client.return_value.get.side_effect = stored.get
        response = self.client.get("/webfeed/status", {"request_id": self.request_id})
        data = json.decode(response.content)
        self.assertEqual(data["code"], 1)
        self.assertEqual(data["variants_data"], variants)

    @patch("apps.webfeed.views.redis.Redis")
    def test_pending_and_worker_error_are_distinct(self, redis_client):
        redis_client.return_value.get.return_value = None
        pending = self.client.get("/webfeed/status", {"request_id": self.request_id})
        self.assertEqual(json.decode(pending.content)["status"], "unknown")
        redis_client.return_value.get.return_value = json.encode(
            {"type": "error", "error": "No stories found"}
        )
        failed = self.client.get("/webfeed/status", {"request_id": self.request_id})
        self.assertEqual(json.decode(failed.content)["error"], "No stories found")

    @patch("apps.webfeed.views.redis.Redis")
    def test_invalid_identifier_does_not_query_redis(self, redis_client):
        response = self.client.get("/webfeed/status", {"request_id": "not a request id"})
        self.assertEqual(json.decode(response.content)["status"], "invalid")
        redis_client.assert_not_called()

    def test_requires_authentication(self):
        self.client.logout()
        self.assertEqual(self.client.get("/webfeed/status", {"request_id": self.request_id}).status_code, 403)


class Test_WebFeedAnalysisOwnership(SimpleTestCase):
    """apps/webfeed/tasks.py and views.py must isolate identical request IDs by account."""

    def setUp(self):
        self.owner = User(pk=101, username="webfeed_analysis_owner")
        self.other = User(pk=102, username="webfeed_analysis_other")
        self.request_id = "shared-analysis-request"
        self.values = {}
        self.redis = MagicMock()
        self.redis.get.side_effect = self.values.get
        self.redis.set.side_effect = lambda key, value, **kwargs: self.values.__setitem__(key, value)
        self.redis_patch = patch("apps.webfeed.tasks.redis.Redis", return_value=self.redis)
        self.redis_patch.start()
        self.addCleanup(self.redis_patch.stop)

    def analyze(self, user, url):
        from apps.webfeed.tasks import AnalyzeWebFeedPage

        provider = MagicMock()
        provider.is_configured.return_value = True
        provider.stream_response.return_value = [
            json.encode(
                [
                    {
                        "label": "Stories",
                        "story_container": "//article",
                        "title": ".//h2/text()",
                        "link": ".//a/@href",
                    }
                ]
            )
        ]
        provider.get_last_usage.return_value = (10, 5)
        html = f'<html><title>{url}</title><article><h2>{user.username}</h2><a href="/story">Read</a></article></html>'
        with patch("apps.webfeed.tasks.User.objects.get", return_value=user), patch(
            "apps.webfeed.tasks.fetch_page_html", return_value=html
        ), patch("apps.ask_ai.providers.get_briefing_provider", return_value=(provider, "test-model")), patch(
            "apps.webfeed.tasks.LLMCostTracker"
        ), patch(
            "apps.webfeed.tasks.logging.user"
        ), patch(
            "apps.statistics.rtrending_webfeeds.RTrendingWebFeed.record_analysis_result"
        ):
            self.assertEqual(AnalyzeWebFeedPage(user.pk, url, self.request_id)["code"], 1)

    def status(self, user):
        from apps.webfeed.views import status

        request = RequestFactory().get("/webfeed/status", {"request_id": self.request_id})
        request.user = user
        return json.decode(status(request).content)

    def test_other_account_cannot_read_completed_analysis(self):
        self.analyze(self.owner, "https://owner.example.com/")
        self.assertEqual(self.status(self.owner)["variants_data"]["page_title"], "https://owner.example.com/")
        other_status = self.status(self.other)
        self.assertEqual(other_status["code"], -1)
        self.assertEqual(other_status.get("status"), "unknown")

    def test_same_request_id_does_not_overwrite_other_accounts_results(self):
        self.analyze(self.owner, "https://owner.example.com/")
        self.analyze(self.other, "https://other.example.com/")
        for user, url in [
            (self.owner, "https://owner.example.com/"),
            (self.other, "https://other.example.com/"),
        ]:
            status = self.status(user)
            self.assertEqual(status["url"], url)
            self.assertEqual(status["variants_data"]["page_title"], url)
            self.assertEqual(
                status["variants_data"]["variants"][0]["preview_stories"][0]["title"], user.username
            )

    def test_legacy_unowned_results_are_not_exposed(self):
        self.values[f"webfeed:status:{self.request_id}"] = json.encode(
            {"type": "complete", "url": "https://owner.example.com/"}
        )
        self.values[f"webfeed:results:{self.request_id}"] = json.encode({"page_title": "Other account"})
        other_status = self.status(self.other)
        self.assertEqual(other_status["code"], -1)
        self.assertEqual(other_status.get("status"), "unknown")
