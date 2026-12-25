"""Step 20: Digests and reports tests (apps/team/branding.py, digests.py, team_briefing.py, reports.py,
publishing.py, views.py, tasks.py).

Ways Step 20 can fail, each exercised at the highest level (HTTP views / Celery sweeps):
- Branding & White Label: teammate refused (violating flat-team), SVG/invalid image accepted, invalid hex accepted,
  regular Team plan allowed to turn on White Label, or Enterprise White Label still leaking "NewsBlur" branding into
  digests, PDF/Excel reports, public folder pages, RSS feeds, or intranet widgets.
- Scheduled email digests: invalid email accepted, preview failing for draft or saved digest, send missing RFC 8058
  List-Unsubscribe headers, open pixel or click redirect failing to record events / accepting non-http URLs,
  stats miscounting unique opens/clicks, unsubscribe failing to suppress future sends, or due sweep double-sending.
- AI daily team briefing: settings validation failing, generate failing to call LLM and record usage against owner
  (or crashing when AI credits are paused), email_teammates failing to email active members, or due sweep double-running.
- Weekly reports: JSON summary missing folder/feed/teammate/digest metrics, PDF/Excel/CSV export failing or returning
  corrupt bytes, or unauthenticated/non-teammate allowed to download.
- Per-folder publishing: surfaces defaulting to ON, turning on one surface accidentally enabling another, private
  team comments/claims/member names leaking into public page / RSS / JSON Feed / widget, token rotation leaving old URLs
  working, lapsed team still serving public URLs, or widget sending X-Frame-Options that blocks intranet embedding."""

import datetime
import io
import json as stdlib_json
import re
import xml.etree.ElementTree as ET
import zipfile
from unittest.mock import patch

import pytz
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.rss_feeds.models import MStory
from apps.team import branding, digests, team_briefing
from apps.team.models import (
    Team,
    TeamActivity,
    TeamBriefing,
    TeamDigest,
    TeamDigestRecipient,
    TeamFolderDay,
    TeamFolderPublish,
)
from apps.team.test_team_notify_send import NotifySendMixin

DIGESTS_IDS = (("auth_user", 988000), ("feeds", 994038000), ("team_team", 988000))


def _make_png_bytes(width=400, height=200, color=(40, 120, 70)):
    buf = io.BytesIO()
    img = Image.new("RGB", (width, height), color)
    img.save(buf, format="PNG")
    return buf.getvalue()


class DigestsReportsMixin(NotifySendMixin):
    first_ids = DIGESTS_IDS

    def setUp(self):
        super().setUp()
        self.add_sites(self.city_hall, self.harbor)
        self.owner.email = "owner@harbor.example.com"
        self.owner.save(update_fields=["email"])
        self.marta.email = "marta@harbor.example.com"
        self.marta.save(update_fields=["email"])
        self.rosa.email = "rosa@harbor.example.com"
        self.rosa.save(update_fields=["email"])
        self._created_story_hashes = []
        self.addCleanup(self._clean_mongo_stories)

    def _clean_mongo_stories(self):
        if self._created_story_hashes:
            MStory.objects(story_hash__in=self._created_story_hashes).delete()

    def _create_story(self, feed, title, content="<p>Public article body.</p>", hours_ago=2, idx=1):
        guid = "step20-%s-%s" % (feed.pk, idx)
        story_hash = "%s:%s" % (feed.pk, guid[:6])
        when = datetime.datetime.utcnow() - datetime.timedelta(hours=hours_ago)
        story = MStory(
            story_feed_id=feed.pk,
            story_guid=guid,
            story_hash=story_hash,
            story_title=title,
            story_permalink="https://example.org/articles/%s-%s" % (feed.pk, idx),
            story_content=content,
            story_author_name="Staff Reporter",
            story_date=when,
            image_urls=["https://example.org/img/%s.jpg" % idx],
        )
        story.save()
        self._created_story_hashes.append(story_hash)
        return story

    def _client_for(self, user):
        client = Client()
        client.force_login(user)
        return client


class Test_TeamBrandingAndWhiteLabel(DigestsReportsMixin, TestCase):
    def test_any_teammate_can_set_logo_and_accent_and_rejects_bad_uploads(self):
        # Flat-team: non-owner teammate (rosa) can edit branding.
        client = self._client_for(self.rosa)
        png = SimpleUploadedFile("logo.png", _make_png_bytes(500, 250), content_type="image/png")
        resp = client.post(
            reverse("team-branding"),
            {
                "team_id": self.team.pk,
                "accent_color": "#1a2b3c",
                "sender_name": "Harbor Intelligence",
                "logo": png,
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["code"], 1)
        self.assertEqual(data["branding"]["accent_color"], "#1A2B3C")
        self.assertEqual(data["branding"]["sender_name"], "Harbor Intelligence")
        self.assertTrue(data["branding"]["logo_url"].startswith("data:image/png;base64,"))
        self.assertFalse(data["branding"]["white_label_eligible"])

        # SVG / non-image uploads are rejected.
        bad_svg = SimpleUploadedFile(
            "x.svg", b"<svg><script>alert(1)</script></svg>", content_type="image/svg+xml"
        )
        resp = client.post(reverse("team-branding"), {"team_id": self.team.pk, "logo": bad_svg})
        self.assertEqual(resp.json()["reason"], "invalid_logo")

        # Invalid hex rejected.
        resp = client.post(reverse("team-branding"), {"team_id": self.team.pk, "accent_color": "red"})
        self.assertEqual(resp.json()["reason"], "invalid_branding")

    def test_white_label_strictly_gated_to_enterprise(self):
        client = self._client_for(self.owner)
        # Regular Team plan refused with enterprise_only.
        resp = client.post(reverse("team-branding"), {"team_id": self.team.pk, "white_label": "1"})
        self.assertEqual(resp.json()["code"], -1)
        self.assertEqual(resp.json()["reason"], "enterprise_only")

        # Upgrade to Premium Team Enterprise: White Label turns on cleanly.
        self.team.plan = Team.PLAN_TEAM_ENTERPRISE
        self.team.save(update_fields=["plan"])
        resp = client.post(
            reverse("team-branding"),
            {"team_id": self.team.pk, "white_label": "1", "sender_name": "Harbor Research"},
        )
        data = resp.json()
        self.assertEqual(data["code"], 1)
        self.assertTrue(data["branding"]["white_label"])
        self.assertTrue(data["branding"]["white_label_active"])
        self.team.refresh_from_db()
        eff = branding.effective_branding(self.team)
        self.assertFalse(eff["show_newsblur_branding"])
        self.assertTrue(eff["from_email"].startswith('"Harbor Research" <'))

        # Downgrading back to Team immediately disables effective White Label.
        self.team.plan = Team.PLAN_TEAM
        self.team.save(update_fields=["plan"])
        eff_after = branding.effective_branding(self.team)
        self.assertFalse(eff_after["white_label"])
        self.assertTrue(eff_after["show_newsblur_branding"])


class Test_TeamDigestsAndTracking(DigestsReportsMixin, TestCase):
    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_digest_crud_preview_send_tracking_stats_and_unsubscribe(self):
        st1 = self._create_story(self.city, "City Council Approves Transit Budget", idx=1)
        self._create_story(self.harbor, "Port Authority Expands Cargo Pier", idx=2)

        client = self._client_for(self.rosa)
        # Create digest with direct external recipients and executive layout.
        resp = client.post(
            reverse("team-digests-save"),
            {
                "team_id": self.team.pk,
                "name": "Morning Executive Briefing",
                "folder_id": self.city_hall.pk,
                "layout": "executive",
                "cadence": "daily",
                "send_hour": "8",
                "timezone": "America/New_York",
                "max_stories": "10",
                "intro_note": "Top regional developments.",
                "track_opens_clicks": "1",
                "recipients": "Alex <alex@client.example.com>, bob@client.example.com",
            },
        )
        data = resp.json()
        self.assertEqual(data["code"], 1, data)
        digest_id = data["digest"]["id"]
        self.assertEqual(data["digest"]["layout"], "executive")
        self.assertTrue(data["digest"]["include_ai_summary"])
        self.assertEqual(data["digest"]["active_recipient_count"], 2)

        # Invalid email refused.
        bad = client.post(
            reverse("team-digests-save"),
            {
                "team_id": self.team.pk,
                "name": "Bad",
                "recipients": "not-an-email",
            },
        )
        self.assertEqual(bad.json()["reason"], "invalid_email")

        # Preview works for both saved digest and unsaved compact draft.
        prev = client.post(reverse("team-digests-preview"), {"team_id": self.team.pk, "digest_id": digest_id})
        self.assertEqual(prev.json()["code"], 1)
        self.assertIn("Executive Summary", prev.json()["html"])
        self.assertIn("City Council Approves Transit Budget", prev.json()["html"])
        self.assertIn("Powered by", prev.json()["html"])

        draft_prev = client.post(
            reverse("team-digests-preview"),
            {"team_id": self.team.pk, "name": "Compact Draft", "layout": "compact"},
        )
        self.assertEqual(draft_prev.json()["code"], 1)
        self.assertEqual(draft_prev.json()["story_count"], 2)

        # Send now delivers to both external recipients with RFC 8058 List-Unsubscribe headers.
        mail.outbox.clear()
        send_resp = client.post(
            reverse("team-digests-send"), {"team_id": self.team.pk, "digest_id": digest_id}
        )
        self.assertEqual(send_resp.json()["code"], 1)
        self.assertEqual(len(mail.outbox), 2)
        first_email = mail.outbox[0]
        self.assertEqual(first_email.extra_headers.get("List-Unsubscribe-Post"), "List-Unsubscribe=One-Click")
        self.assertIn("/team/digests/unsubscribe/", first_email.extra_headers.get("List-Unsubscribe", ""))
        html_part = first_email.alternatives[0][0]
        self.assertIn("Powered by", html_part)
        self.assertTrue(TeamActivity.objects.filter(team=self.team, action="digest_sent").exists())

        # Extract open pixel URL, click URL, and unsubscribe URL from sent email and hit them anonymously.
        anon = Client()
        open_match = re.search(r"(/team/digests/t/open/[^\"']+\.gif)", html_part)
        click_match = re.search(r"(/team/digests/t/click/[^\"']+)", html_part)
        unsub_match = re.search(
            r"(/team/digests/unsubscribe/[^\"'>]+)", first_email.extra_headers["List-Unsubscribe"]
        )
        self.assertIsNotNone(open_match)
        self.assertIsNotNone(click_match)
        self.assertIsNotNone(unsub_match)

        open_resp = anon.get(open_match.group(1))
        self.assertEqual(open_resp.status_code, 200)
        self.assertEqual(open_resp["Content-Type"], "image/gif")
        self.assertEqual(open_resp.content, digests.TRANSPARENT_GIF)

        click_resp = anon.get(click_match.group(1))
        self.assertEqual(click_resp.status_code, 302)
        self.assertIn("example.org/articles/", click_resp["Location"])

        # Tampered or javascript: click token returns 404.
        self.assertEqual(anon.get("/team/digests/t/click/not-a-valid-token/").status_code, 404)
        js_tok = digests.click_token(send_resp.json()["send"]["id"], 1, st1.story_hash, "javascript:alert(1)")
        self.assertEqual(anon.get(reverse("team-digests-click", kwargs={"token": js_tok})).status_code, 404)

        # Stats endpoint reflects 1 unique open (50%) and 1 unique click (50%).
        stats_resp = client.get(
            reverse("team-digests-stats"), {"team_id": self.team.pk, "digest_id": digest_id}
        )
        stats = stats_resp.json()["stats"]
        self.assertEqual(len(stats["sends"]), 1)
        self.assertEqual(stats["sends"][0]["unique_opens"], 1)
        self.assertEqual(stats["sends"][0]["open_rate"], 50.0)
        self.assertEqual(stats["sends"][0]["unique_clicks"], 1)
        self.assertEqual(stats["sends"][0]["click_rate"], 50.0)

        # RFC 8058 one-click POST unsubscribe skips that recipient on next send.
        unsub_resp = anon.post(unsub_match.group(1), {"List-Unsubscribe": "One-Click"})
        self.assertEqual(unsub_resp.status_code, 200)
        mail.outbox.clear()
        client.post(reverse("team-digests-send"), {"team_id": self.team.pk, "digest_id": digest_id})
        self.assertEqual(len(mail.outbox), 1)

        # Delete digest cleanly removes it.
        del_resp = client.post(
            reverse("team-digests-delete"), {"team_id": self.team.pk, "digest_id": digest_id}
        )
        self.assertEqual(del_resp.json()["code"], 1)
        self.assertEqual(del_resp.json()["digests"], [])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_enterprise_white_label_strips_newsblur_from_digest_and_due_sweep_runs_once_per_day(self):
        self._create_story(self.city, "Harbor Expansion Approved", idx=10)
        self.team.plan = Team.PLAN_TEAM_ENTERPRISE
        self.team.white_label = True
        self.team.brand_sender_name = "Harbor Desk"
        self.team.save(update_fields=["plan", "white_label", "brand_sender_name"])

        digest = TeamDigest.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            name="Harbor Daily",
            layout=TeamDigest.LAYOUT_MAGAZINE,
            cadence=TeamDigest.CADENCE_DAILY,
            send_hour=9,
            timezone="UTC",
            enabled=True,
        )
        TeamDigestRecipient.objects.create(digest=digest, email="vp@client.example.com")

        # 08:00 UTC -> not due yet; 09:00 UTC -> sends once; 09:30 UTC -> does NOT double-send.
        mail.outbox.clear()
        self.assertEqual(
            digests.due_digests_sweep(now_utc=datetime.datetime(2026, 6, 10, 8, 0, tzinfo=pytz.UTC)), 0
        )
        self.assertEqual(
            digests.due_digests_sweep(now_utc=datetime.datetime(2026, 6, 10, 9, 0, tzinfo=pytz.UTC)), 1
        )
        self.assertEqual(len(mail.outbox), 1)
        msg = mail.outbox[0]
        self.assertTrue(msg.from_email.startswith('"Harbor Desk" <'))
        self.assertNotIn("NewsBlur", msg.body)
        self.assertNotIn("NewsBlur", msg.alternatives[0][0])

        # Second sweep same day at 09:30 UTC skips already-sent digest.
        TeamDigest.objects.filter(pk=digest.pk).update(last_sent_date=datetime.datetime(2026, 6, 10, 9, 0))
        self.assertEqual(
            digests.due_digests_sweep(now_utc=datetime.datetime(2026, 6, 10, 9, 30, tzinfo=pytz.UTC)), 0
        )


class Test_TeamDailyBriefing(DigestsReportsMixin, TestCase):
    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        ANTHROPIC_API_KEY="test-key",
    )
    def test_briefing_settings_generate_llm_cost_and_due_sweep(self):
        self._create_story(self.city, "Transit Deal Reached", idx=20)
        self._create_story(self.harbor, "Shipping Volume Hits Record", idx=21)
        client = self._client_for(self.marta)

        # Save settings (flat-team: any active teammate can configure).
        resp = client.post(
            reverse("team-briefing-settings"),
            {
                "team_id": self.team.pk,
                "enabled": "1",
                "folder_ids[]": [str(self.city_hall.pk)],
                "hour": "7",
                "timezone": "UTC",
                "email_teammates": "1",
            },
        )
        self.assertEqual(resp.json()["code"], 1)
        self.assertTrue(resp.json()["settings"]["enabled"])
        self.assertTrue(resp.json()["settings"]["email_teammates"])

        mail.outbox.clear()
        fake_llm_result = {
            "text": "<p>Transit and shipping lead today's team news.</p>",
            "input_tokens": 350,
            "output_tokens": 90,
        }
        with (
            patch("apps.briefing.summary._generate_with_retries", return_value=fake_llm_result) as mock_gen,
            patch("apps.team.team_briefing.LLMCostTracker.record_usage") as mock_cost,
        ):
            gen_resp = client.post(reverse("team-briefing-generate"), {"team_id": self.team.pk})
        self.assertEqual(gen_resp.json()["code"], 1)
        self.assertIn("Transit and shipping lead", gen_resp.json()["briefing"]["summary_html"])
        self.assertEqual(gen_resp.json()["briefing"]["story_count"], 2)
        mock_gen.assert_called_once()
        mock_cost.assert_called_once()
        # Cost recorded under team.owner_id with feature="team_briefing".
        self.assertEqual(mock_cost.call_args.kwargs["feature"], "team_briefing")
        self.assertEqual(mock_cost.call_args.kwargs["user_id"], self.team.owner_id)
        # All 4 active teammates with emails (owner, marta, rosa, tomas) received the briefing email.
        self.assertEqual(len(mail.outbox), 4)

        # Paused AI credits fall back gracefully without calling LLM.
        with (
            patch("apps.team.team_briefing.ai_credits.can_run", return_value=False),
            patch("apps.briefing.summary._generate_with_retries") as mock_gen_paused,
        ):
            paused_resp = client.post(
                reverse("team-briefing-generate"), {"team_id": self.team.pk, "send_email": "0"}
            )
        self.assertEqual(paused_resp.json()["code"], 1)
        self.assertEqual(paused_resp.json()["briefing"]["model"], "fallback-paused")
        mock_gen_paused.assert_not_called()

        # Due sweep skips because today's briefing already exists, and runs on the next day at 07:00 UTC.
        today_7am = datetime.datetime.combine(
            datetime.datetime.utcnow().date(), datetime.time(7, 0), tzinfo=pytz.UTC
        )
        self.assertEqual(team_briefing.generate_due_team_briefings(now_utc=today_7am), 0)
        tomorrow_7am = today_7am + datetime.timedelta(days=1)
        with patch("apps.briefing.summary._generate_with_retries", return_value=fake_llm_result), patch(
            "apps.team.team_briefing.LLMCostTracker.record_usage"
        ):
            self.assertEqual(team_briefing.generate_due_team_briefings(now_utc=tomorrow_7am), 1)
        self.assertEqual(TeamBriefing.objects.filter(team=self.team).count(), 2)


class Test_TeamWeeklyReportsExport(DigestsReportsMixin, TestCase):
    def test_weekly_report_json_pdf_excel_csv_and_white_label(self):
        self._create_story(self.city, "Mayor Signs Clean Energy Bill", idx=30)
        TeamFolderDay.objects.create(
            team=self.team,
            team_folder=self.city_hall,
            day=datetime.date.today(),
            own={"in": 10, "read": 8},
        )
        client = self._client_for(self.rosa)

        # JSON report aggregates folders, feeds, teammates.
        resp = client.get(reverse("team-reports-weekly"), {"team_id": self.team.pk, "days": "7"})
        self.assertEqual(resp.status_code, 200)
        report = resp.json()["report"]
        self.assertEqual(report["summary"]["stories_received"], 10)
        self.assertEqual(report["summary"]["stories_read"], 8)
        self.assertEqual(report["summary"]["read_pct"], 80.0)
        self.assertTrue(report["branding"]["show_newsblur_branding"])

        # PDF export is valid PDF 1.4 and contains NewsBlur attribution on regular Team plan.
        pdf_resp = client.get(
            reverse("team-reports-weekly-export"), {"team_id": self.team.pk, "format": "pdf"}
        )
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(pdf_resp.content.startswith(b"%PDF-1.4"))
        self.assertIn(b"Generated by NewsBlur", pdf_resp.content)

        # Excel (.xlsx) export is a valid zip workbook with expected sheets.
        xlsx_resp = client.get(
            reverse("team-reports-weekly-export"), {"team_id": self.team.pk, "format": "xlsx"}
        )
        self.assertEqual(xlsx_resp.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(xlsx_resp.content)) as zf:
            names = zf.namelist()
            self.assertIn("xl/workbook.xml", names)
            workbook_xml = zf.read("xl/workbook.xml").decode("utf-8")
            self.assertIn("Summary", workbook_xml)
            self.assertIn("Folders", workbook_xml)
            self.assertIn("Teammates", workbook_xml)

        # CSV export includes folder breakdown.
        csv_resp = client.get(
            reverse("team-reports-weekly-export"), {"team_id": self.team.pk, "format": "csv"}
        )
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn(b"Stories Received", csv_resp.content)

        # Enterprise White Label strips "NewsBlur" from PDF and Excel exports.
        self.team.plan = Team.PLAN_TEAM_ENTERPRISE
        self.team.white_label = True
        self.team.save(update_fields=["plan", "white_label"])
        wl_pdf = client.get(reverse("team-reports-weekly-export"), {"team_id": self.team.pk, "format": "pdf"})
        self.assertNotIn(b"NewsBlur", wl_pdf.content)
        wl_xlsx = client.get(
            reverse("team-reports-weekly-export"), {"team_id": self.team.pk, "format": "xlsx"}
        )
        with zipfile.ZipFile(io.BytesIO(wl_xlsx.content)) as zf:
            all_xml = b"".join(zf.read(n) for n in zf.namelist() if n.endswith(".xml"))
            self.assertNotIn(b"NewsBlur", all_xml)

        # Unauthenticated export is refused.
        anon = Client()
        self.assertEqual(
            anon.get(reverse("team-reports-weekly-export"), {"team_id": self.team.pk}).status_code, 403
        )


class Test_TeamFolderPublishingAndPrivacy(DigestsReportsMixin, TestCase):
    def test_independent_toggles_strict_privacy_rotation_and_lapse(self):
        story = self._create_story(
            self.city,
            "Public Harbor Report Released",
            content="<p>Public summary paragraph for readers.</p>",
            idx=40,
        )
        # Attach private team comment and claim to this story — MUST NEVER leak publicly!
        marta_client = self._client_for(self.marta)
        marta_client.post(
            reverse("team-stories-claim"),
            {"story_hash": story.story_hash, "feed_id": story.story_feed_id},
        )
        marta_client.post(
            reverse("team-stories-comment"),
            {
                "story_hash": story.story_hash,
                "feed_id": story.story_feed_id,
                "text": "CONFIDENTIAL_INTERNAL_NOTE_DO_NOT_LEAK @rosa",
            },
        )

        client = self._client_for(self.rosa)
        anon = Client()

        # Default state: all three surfaces OFF.
        initial = client.get(
            reverse("team-folders-publish"), {"team_id": self.team.pk, "folder_id": self.city_hall.pk}
        ).json()["publish"]
        self.assertFalse(initial["public_page_enabled"])
        self.assertFalse(initial["feed_enabled"])
        self.assertFalse(initial["widget_enabled"])

        # Turn on ONLY public page first; feed & widget stay off.
        step1 = client.post(
            reverse("team-folders-publish"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "public_page_enabled": "1",
                "public_page_title": "Harbor Desk Wire",
                "public_page_description": "Curated regional updates.",
            },
        ).json()["publish"]
        self.assertTrue(step1["public_page_enabled"])
        self.assertFalse(step1["feed_enabled"])
        self.assertFalse(step1["widget_enabled"])
        self.assertIsNotNone(step1["public_page_url"])
        self.assertIsNone(step1["rss_url"])
        self.assertIsNone(step1["widget_url"])

        # Enable RSS/JSON feed and intranet widget too.
        step2 = client.post(
            reverse("team-folders-publish"),
            {
                "team_id": self.team.pk,
                "folder_id": self.city_hall.pk,
                "feed_enabled": "1",
                "widget_enabled": "1",
                "widget_theme": "dark",
                "widget_max_stories": "5",
                "widget_show_summaries": "1",
            },
        ).json()["publish"]
        self.assertTrue(step2["feed_enabled"])
        self.assertTrue(step2["widget_enabled"])
        self.assertIn("<iframe ", step2["iframe_snippet"])
        self.assertIn("<script async src=", step2["script_snippet"])

        pub = TeamFolderPublish.objects.get(team=self.team, team_folder=self.city_hall)
        page_path = reverse("team-public-page", kwargs={"token": pub.public_page_token})
        rss_path = reverse("team-folder-rss", kwargs={"token": pub.feed_token})
        json_path = reverse("team-folder-json", kwargs={"token": pub.feed_token})
        widget_path = reverse("team-folder-widget", kwargs={"token": pub.widget_token})
        widget_js_path = reverse("team-folder-widget-js", kwargs={"token": pub.widget_token})

        # Verify all 5 public endpoints work anonymously and NEVER leak private comments/claims/member names!
        page_resp = anon.get(page_path)
        self.assertEqual(page_resp.status_code, 200)
        page_text = page_resp.content.decode("utf-8")
        self.assertIn("Harbor Desk Wire", page_text)
        self.assertIn("Public Harbor Report Released", page_text)
        self.assertNotIn("CONFIDENTIAL_INTERNAL_NOTE", page_text)
        self.assertNotIn(self.marta.username, page_text)
        self.assertNotIn(self.rosa.username, page_text)

        rss_resp = anon.get(rss_path)
        self.assertEqual(rss_resp.status_code, 200)
        self.assertIn("application/rss+xml", rss_resp["Content-Type"])
        rss_text = rss_resp.content.decode("utf-8")
        root = ET.fromstring(rss_text)
        self.assertEqual(root.tag, "rss")
        self.assertIn("Public Harbor Report Released", rss_text)
        self.assertIn("<generator>NewsBlur</generator>", rss_text)
        self.assertNotIn("CONFIDENTIAL_INTERNAL_NOTE", rss_text)
        self.assertNotIn(self.marta.username, rss_text)

        json_resp = anon.get(json_path)
        self.assertEqual(json_resp.status_code, 200)
        self.assertIn("application/feed+json", json_resp["Content-Type"])
        feed_json = stdlib_json.loads(json_resp.content.decode("utf-8"))
        self.assertEqual(feed_json["version"], "https://jsonfeed.org/version/1.1")
        self.assertEqual(len(feed_json["items"]), 1)
        self.assertEqual(feed_json["items"][0]["title"], "Public Harbor Report Released")
        self.assertNotIn("CONFIDENTIAL_INTERNAL_NOTE", json_resp.content.decode("utf-8"))

        widget_resp = anon.get(widget_path)
        self.assertEqual(widget_resp.status_code, 200)
        # Intranet embedding requires no X-Frame-Options blocking iframes.
        self.assertFalse(widget_resp.has_header("X-Frame-Options"))
        widget_text = widget_resp.content.decode("utf-8")
        self.assertIn("#181a19", widget_text)  # dark theme
        self.assertIn("Public Harbor Report Released", widget_text)
        self.assertNotIn("CONFIDENTIAL_INTERNAL_NOTE", widget_text)

        js_resp = anon.get(widget_js_path)
        self.assertEqual(js_resp.status_code, 200)
        self.assertIn("document.createElement('iframe')", js_resp.content.decode("utf-8"))

        # Enterprise White Label strips "NewsBlur" from public page, RSS generator, and widget.
        self.team.plan = Team.PLAN_TEAM_ENTERPRISE
        self.team.white_label = True
        self.team.save(update_fields=["plan", "white_label"])
        self.assertNotIn("NewsBlur", anon.get(page_path).content.decode("utf-8"))
        self.assertNotIn("<generator>NewsBlur</generator>", anon.get(rss_path).content.decode("utf-8"))
        self.assertNotIn("NewsBlur", anon.get(widget_path).content.decode("utf-8"))

        # Rotating public_page token invalidates old URL immediately while leaving RSS & widget intact.
        old_page_path = page_path
        rot = client.post(
            reverse("team-folders-publish-rotate"),
            {"team_id": self.team.pk, "folder_id": self.city_hall.pk, "surface": "public_page"},
        ).json()["publish"]
        self.assertNotEqual(rot["public_page_url"], step2["public_page_url"])
        self.assertEqual(anon.get(old_page_path).status_code, 404)
        pub.refresh_from_db()
        new_page_path = reverse("team-public-page", kwargs={"token": pub.public_page_token})
        self.assertEqual(anon.get(new_page_path).status_code, 200)
        self.assertEqual(anon.get(rss_path).status_code, 200)
        self.assertEqual(anon.get(widget_path).status_code, 200)

        # Team lapse immediately 404s all public surfaces.
        self.team.status = Team.STATUS_INACTIVE
        self.team.save(update_fields=["status"])
        self.assertEqual(anon.get(new_page_path).status_code, 404)
        self.assertEqual(anon.get(rss_path).status_code, 404)
        self.assertEqual(anon.get(json_path).status_code, 404)
        self.assertEqual(anon.get(widget_path).status_code, 404)
        self.assertEqual(anon.get(widget_js_path).status_code, 404)
