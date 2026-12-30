"""Behavioral SEO tests for static pages, server-rendered FAQ, JSON-LD, assets, and sitemap (apps/static/)."""

import html as html_lib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.static import manual
from apps.static.sitemaps import StaticSitemap
from apps.static.views import _load_faq_data

JSON_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
META_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="([^"]+)"', re.I)
H1_RE = re.compile(r"<h1\b[^>]*>.*?</h1>", re.S | re.I)
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S | re.I)
TABLE_CELL_RE = re.compile(r"<td\b[^>]*>(.*?)</td>", re.S | re.I)
CURRENT_LINK_RE = re.compile(r'<a\b[^>]*href="([^"]+)"[^>]*aria-current="page"', re.I)
ELEMENT_ID_RE = re.compile(r'\sid="([^"]+)"')
FRAGMENT_LINK_RE = re.compile(r'<a\b[^>]*href="(/[^"#?]*)#([^"]+)"', re.I)
LOCAL_MEDIA_RE = re.compile(
    r'(?:src|content)="(?:https://www\.newsblur\.com)?/media/([^"?#]+)"',
    re.I,
)
FAST_STATIC_PIPELINE = {
    **settings.PIPELINE,
    "PIPELINE_ENABLED": True,
    "PIPELINE_COLLECTOR_ENABLED": False,
}


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(value)).strip()


@override_settings(
    DEBUG_ASSETS=False,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
    PIPELINE=FAST_STATIC_PIPELINE,
)
class Test_StaticSeoPages(TestCase):
    def test_faq_renders_server_side_questions_and_valid_faqpage_json_ld(self):
        """/faq must render faq.yml server-side (not client-only Loading...) with valid FAQPage JSON-LD."""
        faq_data = _load_faq_data()
        expected_questions = [
            item["question"] for section in faq_data["sections"] for item in section["items"]
        ]

        response = self.client.get(reverse("faq"))
        self.assertEqual(response.status_code, 200)
        page_html = response.content.decode("utf-8")

        self.assertNotIn("NB-faq-loading", page_html)
        unescaped_html = html_lib.unescape(page_html)
        for question in expected_questions:
            self.assertIn(question, unescaped_html)

        # A second FAQPage on the page would make search engines drop both.
        faq_schemas = [
            schema
            for schema in map(json.loads, JSON_LD_RE.findall(page_html))
            if schema["@type"] == "FAQPage"
        ]
        self.assertEqual(len(faq_schemas), 1)
        schema = faq_schemas[0]
        self.assertEqual(len(schema["mainEntity"]), len(expected_questions))
        for entry in schema["mainEntity"]:
            answer_text = entry["acceptedAnswer"]["text"]
            self.assertTrue(answer_text)
            self.assertNotIn("<p>", answer_text)
            self.assertNotIn("</p>", answer_text)

    def test_pages_folded_into_another_redirect_permanently_to_it(self):
        """A merged page must answer 301 with the page that replaced it, so the links and search standing
        it earned carry over instead of ending at a 404."""
        merged = {
            "/compare/feedly": reverse("alt-feedly"),
            "/compare/inoreader": reverse("alt-inoreader"),
        }
        for old_path, new_path in merged.items():
            response = self.client.get(old_path)
            self.assertEqual(response.status_code, 301, f"{old_path} returned {response.status_code}")
            self.assertEqual(response["Location"], new_path)

    def test_sitemap_pages_render_with_valid_json_ld_headings_and_existing_media(self):
        """Every page in StaticSitemap must appear in /sitemap.xml, render HTTP 200, emit valid JSON-LD
        whose FAQPage questions appear visibly in the HTML, and reference existing local media assets
        (apps/static/test_seo_pages.py)."""
        sitemap_response = self.client.get("/sitemap.xml")
        self.assertEqual(sitemap_response.status_code, 200)
        root = ET.fromstring(sitemap_response.content)
        ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [el.text for el in root.findall("sm:url/sm:loc", ns)]

        sitemap_items = StaticSitemap().items()
        media_root = Path(settings.MEDIA_ROOT)
        pages_without_h1_requirement = {"privacy", "tos"}
        pages_without_meta_desc_requirement = {"privacy", "tos"}

        for item in sitemap_items:
            path = reverse(item)
            self.assertTrue(
                any(loc.endswith(path) for loc in locs),
                f"{path} missing from /sitemap.xml",
            )
            if item == "index":
                continue

            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, f"{path} returned {response.status_code}")

            page_html = response.content.decode("utf-8")
            if item not in pages_without_meta_desc_requirement:
                self.assertTrue(
                    META_DESC_RE.search(page_html),
                    f"{path} missing <meta name='description'>",
                )
            if item not in pages_without_h1_requirement:
                self.assertTrue(H1_RE.search(page_html), f"{path} missing <h1>")

            # Every JSON-LD block must parse as JSON, and FAQPage questions must appear in visible HTML.
            body_without_scripts = re.sub(r"<script\b.*?</script>", "", page_html, flags=re.S | re.I)
            visible_text = _normalize_text(re.sub(r"<[^>]+>", " ", body_without_scripts))
            for block in JSON_LD_RE.findall(page_html):
                parsed = json.loads(block)
                if parsed.get("@type") == "FAQPage":
                    self.assertGreater(len(parsed.get("mainEntity", [])), 0, f"{path} empty FAQPage")
                    for entry in parsed["mainEntity"]:
                        question = _normalize_text(entry["name"])
                        self.assertIn(
                            question,
                            visible_text,
                            f"{path} JSON-LD FAQ question not visible in HTML: {question!r}",
                        )

            # Every local /media/ image referenced on the page must exist on disk.
            for rel_media in set(LOCAL_MEDIA_RE.findall(page_html)):
                if rel_media.startswith(("js/", "css/", "embed/")):
                    continue
                if rel_media.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".ico")):
                    self.assertTrue(
                        (media_root / rel_media).is_file(),
                        f"{path} references missing media asset: /media/{rel_media}",
                    )

    def test_feature_team_and_welcome_render_live_team_rates(self):
        """/features/team and the logged-out welcome page must render Premium Team sections with live offered rates
        from apps/team/rates.py (apps/static/test_seo_pages.py)."""
        from apps.team import rates as team_rates
        from apps.team.models import Team

        offered = team_rates.offered_rates()
        team_base = team_rates.dollars(offered.of(Team.PLAN_TEAM).base_cents)
        team_seat = team_rates.dollars(offered.of(Team.PLAN_TEAM).teammate_cents)
        ent_base = team_rates.dollars(offered.of(Team.PLAN_TEAM_ENTERPRISE).base_cents)
        ent_seat = team_rates.dollars(offered.of(Team.PLAN_TEAM_ENTERPRISE).teammate_cents)

        team_response = self.client.get(reverse("feature-team"))
        self.assertEqual(team_response.status_code, 200)
        team_html = team_response.content.decode("utf-8")
        self.assertIn("NewsBlur for Teams", team_html)
        self.assertIn(f"${team_base}", team_html)
        self.assertIn(f"${team_seat}", team_html)
        self.assertIn(f"${ent_base}", team_html)
        self.assertIn(f"${ent_seat}", team_html)
        self.assertIn("/media/img/features/team/team-reader-folder.png", team_html)

        welcome_response = self.client.get(reverse("index"))
        self.assertEqual(welcome_response.status_code, 200)
        welcome_html = welcome_response.content.decode("utf-8")
        self.assertIn("NB-welcome-team", welcome_html)
        self.assertIn(reverse("feature-team"), welcome_html)
        self.assertIn(f"${team_base}/mo + ${team_seat}", welcome_html)


@override_settings(
    DEBUG_ASSETS=False,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
    PIPELINE=FAST_STATIC_PIPELINE,
)
class Test_ManualPages(TestCase):
    """Pages on templates/static/manual_base.xhtml, whose shared parts come from apps/static/manual.py."""

    def test_sidebar_and_sitemap_list_the_same_pages(self):
        """A page in the sitemap but not the sidebar can only be reached from a search, and a page in the
        sidebar but not the sitemap is one search engines are never told about."""
        in_sitemap = set(StaticSitemap().items()) - {"index"}
        in_sidebar = {page.url_name for page in manual.ORDERED_PAGES}
        self.assertEqual(in_sitemap, in_sidebar)

    def test_plan_page_buttons_never_lead_back_to_the_page_they_are_on(self):
        """The plans table ends with a button for its plan. On that plan's own page the button has to start
        the sign-up, because a link to the page being read goes nowhere."""
        for url_name in ("pricing", "pricing-premium", "pricing-archive", "pricing-pro", "feature-team"):
            path = reverse(url_name)
            page = self.client.get(path).content.decode()
            buttons = re.findall(r'<a class="NB-manual-(?:cta|button)" href="([^"]+)"', page)
            self.assertTrue(buttons, f"{url_name} has no buttons")
            self.assertNotIn(path, buttons, f"{url_name} has a button that links to itself")

    def test_search_titles_and_descriptions_are_never_shared_between_pages(self):
        """Two pages with the same title or description compete for the same search, so each must be its own.
        A page added to the sidebar without copy in apps/static/manual_copy.py has neither and fails here."""
        pages = manual.ORDERED_PAGES
        for field in ("title", "description"):
            seen = {}
            for page in pages:
                value = str(getattr(page, field) or "")
                self.assertTrue(value, f"{page.url_name} has no search {field}")
                self.assertNotIn(value, seen, f"{page.url_name} and {seen.get(value)} share a search {field}")
                seen[value] = page.url_name

    def test_page_shows_its_own_title_sidebar_entry_and_breadcrumb_trail(self):
        """A manual page must serve its registry title, highlight itself alone in the sidebar, and publish a
        BreadcrumbList that ends at its own address."""
        for page in manual.ORDERED_PAGES:
            response = self.client.get(page.url)
            self.assertEqual(response.status_code, 200, f"{page.url} returned {response.status_code}")
            page_html = response.content.decode("utf-8")

            served_title = _normalize_text(TITLE_RE.search(page_html).group(1))
            self.assertEqual(served_title, str(page.title), f"{page.url} serves the wrong <title>")

            self.assertEqual(
                CURRENT_LINK_RE.findall(page_html),
                [page.url],
                f"{page.url} must mark exactly its own sidebar link as the current page",
            )

            trails = [
                parsed
                for parsed in map(json.loads, JSON_LD_RE.findall(page_html))
                if parsed.get("@type") == "BreadcrumbList"
            ]
            self.assertEqual(len(trails), 1, f"{page.url} needs one BreadcrumbList")
            steps = trails[0]["itemListElement"]
            self.assertEqual([step["position"] for step in steps], list(range(1, len(steps) + 1)))
            self.assertEqual(steps[-1]["item"], manual.SITE_ROOT + page.url)

    def test_links_to_a_part_of_another_page_name_a_part_that_exists(self):
        """A menu or article link such as /faq#faq-is-newsblur-free must match an id on the page it opens, or
        the reader lands at the top with no sign of what they asked for."""
        pages = {page.url: self.client.get(page.url).content.decode("utf-8") for page in manual.ORDERED_PAGES}
        ids = {url: set(ELEMENT_ID_RE.findall(page_html)) for url, page_html in pages.items()}
        dead = {
            (url, fragment)
            for page_html in pages.values()
            for url, fragment in FRAGMENT_LINK_RE.findall(page_html)
            if url in ids and html_lib.unescape(fragment) not in ids[url]
        }
        self.assertEqual(dead, set())

    def test_a_table_cell_that_draws_something_also_says_it_in_words(self):
        """A plans table draws a check mark or a dash where a plan has or lacks a feature. The cell must keep
        its words, or a screen reader and a search engine read a cell with nothing in it."""
        marks = 0
        for page in manual.ORDERED_PAGES:
            page_html = self.client.get(page.url).content.decode("utf-8")
            for cell in TABLE_CELL_RE.findall(page_html):
                if "<" not in cell:
                    continue
                marks += "NB-manual-mark" in cell
                self.assertTrue(
                    _normalize_text(re.sub(r"<[^>]+>", " ", cell)),
                    f"{page.url} has a table cell that draws something without words: {cell[:120]!r}",
                )
        self.assertGreater(marks, 0, "no plans table draws a mark, so this test checks nothing")

    def test_questions_on_the_page_match_the_faqpage_answers(self):
        """The visible answers and the FAQPage answers come from one list, so a page can never tell search
        engines something its readers do not see."""
        for page in manual.ORDERED_PAGES:
            if not page.faq:
                continue
            page_html = self.client.get(page.url).content.decode("utf-8")
            body_without_scripts = re.sub(r"<script\b.*?</script>", "", page_html, flags=re.S | re.I)
            visible_text = _normalize_text(re.sub(r"<[^>]+>", " ", body_without_scripts))
            schemas = [
                parsed
                for parsed in map(json.loads, JSON_LD_RE.findall(page_html))
                if parsed.get("@type") == "FAQPage"
            ]
            self.assertEqual(len(schemas), 1, f"{page.url} needs one FAQPage")
            self.assertEqual(len(schemas[0]["mainEntity"]), len(page.faq))
            for entry in schemas[0]["mainEntity"]:
                self.assertIn(_normalize_text(entry["acceptedAnswer"]["text"]), visible_text)

    def test_llms_txt_and_llms_full_txt_publish_canonical_manual_and_faq_knowledge(self):
        """AI agents fetch /llms.txt and /llms-full.txt to cite NewsBlur; both must return UTF-8
        plain Markdown listing every public manual URL, MCP/CLI setup, pricing, and clean Q&As."""
        short_resp = self.client.get("/llms.txt")
        self.assertEqual(short_resp.status_code, 200)
        self.assertIn("text/plain", short_resp["Content-Type"])
        short_body = short_resp.content.decode("utf-8")
        self.assertIn("https://newsblur.com/mcp/", short_body)
        self.assertIn("https://www.newsblur.com/llms-full.txt", short_body)
        for page in manual.ORDERED_PAGES:
            self.assertIn(f"{manual.SITE_ROOT}{page.url}", short_body)

        full_resp = self.client.get("/llms-full.txt")
        self.assertEqual(full_resp.status_code, 200)
        self.assertIn("text/plain", full_resp["Content-Type"])
        full_body = full_resp.content.decode("utf-8")
        self.assertIn("newsblur-cli", full_body)
        self.assertIn("$36/year", full_body)
        self.assertIn("What is the best RSS reader in 2026?", full_body)
        self.assertNotIn("<p>", full_body)

        # Verify the production in-memory cache stores and serves /llms-full.txt on repeat hits.
        from unittest.mock import patch

        from apps.static import llms

        llms._llms_cache.clear()
        with override_settings(DEBUG=False):
            first = llms.render_llms_full_txt()
            self.assertIn("full", llms._llms_cache)
            with patch("apps.static.views._load_faq_data", side_effect=AssertionError("should use cache")):
                second = llms.render_llms_full_txt()
            self.assertEqual(first, second)
        llms._llms_cache.clear()

    def test_homepage_emits_rss_title_full_json_ld_and_direct_feature_links(self):
        """The homepage must target RSS in its title, emit Organization/WebSite/SoftwareApplication/FAQPage
        JSON-LD matching its visible FAQs, and link directly to dedicated /features/* pages."""
        resp = self.client.get(reverse("index"))
        self.assertEqual(resp.status_code, 200)
        page_html = resp.content.decode("utf-8")

        title = _normalize_text(TITLE_RE.search(page_html).group(1))
        self.assertIn("RSS", title)
        self.assertIn('href="https://www.newsblur.com/llms.txt"', page_html)

        schemas = [json.loads(block) for block in JSON_LD_RE.findall(page_html)]
        schema_types = {s.get("@type") for s in schemas}
        self.assertTrue({"Organization", "WebSite", "SoftwareApplication", "FAQPage"}.issubset(schema_types))

        body_without_scripts = re.sub(r"<script\b.*?</script>", "", page_html, flags=re.S | re.I)
        visible_text = _normalize_text(re.sub(r"<[^>]+>", " ", body_without_scripts))
        faq_schema = next(s for s in schemas if s.get("@type") == "FAQPage")
        self.assertGreaterEqual(len(faq_schema["mainEntity"]), 8)
        for entry in faq_schema["mainEntity"]:
            self.assertIn(_normalize_text(entry["name"]), visible_text)

        for url_name in (
            "feature-newsletters",
            "feature-youtube",
            "feature-reddit-and-x",
            "feature-mcp",
            "best-rss-reader",
            "compare-rss-readers",
            "alt-flipboard-google-news",
        ):
            self.assertIn(f'href="{reverse(url_name)}"', page_html)
