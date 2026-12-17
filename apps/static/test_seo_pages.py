"""Behavioral SEO tests for static pages, server-rendered FAQ, JSON-LD, assets, and sitemap (apps/static/)."""

import html as html_lib
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.static.sitemaps import StaticSitemap
from apps.static.views import _load_faq_data

JSON_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
META_DESC_RE = re.compile(r'<meta\s+name="description"\s+content="([^"]+)"', re.I)
H1_RE = re.compile(r"<h1\b[^>]*>.*?</h1>", re.S | re.I)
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

        json_ld_blocks = JSON_LD_RE.findall(page_html)
        self.assertEqual(len(json_ld_blocks), 1)
        schema = json.loads(json_ld_blocks[0])
        self.assertEqual(schema["@type"], "FAQPage")
        self.assertEqual(len(schema["mainEntity"]), len(expected_questions))
        for entry in schema["mainEntity"]:
            answer_text = entry["acceptedAnswer"]["text"]
            self.assertTrue(answer_text)
            self.assertNotIn("<p>", answer_text)
            self.assertNotIn("</p>", answer_text)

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
        team_base = offered.of(Team.PLAN_TEAM).base_cents // 100
        team_seat = offered.of(Team.PLAN_TEAM).teammate_cents // 100
        ent_base = offered.of(Team.PLAN_TEAM_ENTERPRISE).base_cents // 100
        ent_seat = offered.of(Team.PLAN_TEAM_ENTERPRISE).teammate_cents // 100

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
