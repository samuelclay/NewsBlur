"""Behavioral tests for SEO acquisition attribution, 4-stage funnel, GSC snapshots, and /monitor/seo-funnel
(apps/static/test_acquisition.py)."""

import datetime
import json
import re
import uuid
from html import unescape as html_unescape
from pathlib import Path
from unittest.mock import Mock, patch

import redis
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.profile.models import PaymentHistory, Profile
from apps.profile.web_social_auth import finish_signup as web_social_finish_signup
from apps.reader.forms import SignupForm
from apps.static.acquisition import (
    ACQ_COOKIE_NAME,
    MGscSnapshot,
    MUserAcquisition,
    classify_referrer,
    collect_gsc_snapshot,
    decode_acquisition_cookie,
    encode_acquisition_cookie,
)
from apps.statistics.models import MStatistics

FAST_STATIC_PIPELINE = {
    **settings.PIPELINE,
    "PIPELINE_ENABLED": True,
    "PIPELINE_COLLECTOR_ENABLED": False,
}

HUMAN_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"
GOOGLEBOT_UA = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"


def _clear_seo_redis_prefix(prefix: str):
    r = redis.Redis(connection_pool=settings.REDIS_ANALYTICS_POOL)
    for key in r.scan_iter(match=f"{prefix}*"):
        r.delete(key)


@override_settings(
    DEBUG_ASSETS=False,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
    PIPELINE=FAST_STATIC_PIPELINE,
    SESSION_COOKIE_SECURE=False,
    AUTO_ENABLE_NEW_USERS=True,
    AUTO_PREMIUM_NEW_USERS=False,
)
class Test_SeoAcquisitionFunnel(TestCase):
    def setUp(self):
        self.redis_prefix = f"test:{uuid.uuid4().hex}:seo:"
        self.visit_page_total = f"{self.redis_prefix}visits:page:total"
        self.visit_channel_total = f"{self.redis_prefix}visits:channel:total"
        self.visit_page_day_prefix = f"{self.redis_prefix}visits:page:day:"
        self.visit_channel_day_prefix = f"{self.redis_prefix}visits:channel:day:"
        self.ai_bot_total = f"{self.redis_prefix}ai_crawl:bot:total"
        self.ai_bot_day_prefix = f"{self.redis_prefix}ai_crawl:bot:day:"
        self.ai_page_total = f"{self.redis_prefix}ai_crawl:page:total"
        self.ai_page_day_prefix = f"{self.redis_prefix}ai_crawl:page:day:"
        self.llms_total = f"{self.redis_prefix}llms_txt:total"
        self.llms_day_prefix = f"{self.redis_prefix}llms_txt:day:"
        self.patchers = []
        for module in ("apps.static.acquisition", "apps.monitor.views.newsblur_seo_funnel"):
            for attr, val in (
                ("REDIS_VISIT_PAGE_TOTAL", self.visit_page_total),
                ("REDIS_VISIT_CHANNEL_TOTAL", self.visit_channel_total),
                ("REDIS_VISIT_PAGE_DAY_PREFIX", self.visit_page_day_prefix),
                ("REDIS_VISIT_CHANNEL_DAY_PREFIX", self.visit_channel_day_prefix),
                ("REDIS_AI_CRAWL_BOT_TOTAL", self.ai_bot_total),
                ("REDIS_AI_CRAWL_BOT_DAY_PREFIX", self.ai_bot_day_prefix),
                ("REDIS_AI_CRAWL_PAGE_TOTAL", self.ai_page_total),
                ("REDIS_AI_CRAWL_PAGE_DAY_PREFIX", self.ai_page_day_prefix),
                ("REDIS_LLMS_TXT_TOTAL", self.llms_total),
                ("REDIS_LLMS_TXT_DAY_PREFIX", self.llms_day_prefix),
            ):
                p = patch(f"{module}.{attr}", val)
                p.start()
                self.patchers.append(p)
        MUserAcquisition.objects.delete()
        MGscSnapshot.objects.delete()
        MStatistics.objects(key="seo_funnel:v1").delete()
        _clear_seo_redis_prefix(self.redis_prefix)

    def tearDown(self):
        MUserAcquisition.objects.delete()
        MGscSnapshot.objects.delete()
        MStatistics.objects(key="seo_funnel:v1").delete()
        _clear_seo_redis_prefix(self.redis_prefix)
        for p in reversed(self.patchers):
            p.stop()

    def test_middleware_sets_first_touch_cookie_preserves_it_and_skips_bots(self):
        """First human visit sets signed nb_acq; later pages keep first touch; bots and tampered cookies are handled."""
        resp1 = self.client.get(
            reverse("what-is-rss") + "?utm_source=hn&utm_medium=social&utm_campaign=seo2026",
            HTTP_USER_AGENT=HUMAN_UA,
            HTTP_REFERER="https://www.google.com/search?q=what+is+rss",
        )
        self.assertEqual(resp1.status_code, 200)
        self.assertIn(ACQ_COOKIE_NAME, resp1.cookies)
        decoded = decode_acquisition_cookie(resp1.cookies[ACQ_COOKIE_NAME].value)
        self.assertEqual(decoded["landing_page"], "what_is_rss")
        self.assertEqual(decoded["referrer_host"], "google.com")
        self.assertEqual(decoded["channel"], "organic_search")
        self.assertEqual(decoded["utm_source"], "hn")
        self.assertEqual(decoded["utm_campaign"], "seo2026")

        # Navigating next to /pricing keeps original first-touch cookie intact while counting the visit.
        resp2 = self.client.get(
            reverse("pricing"),
            HTTP_USER_AGENT=HUMAN_UA,
            HTTP_REFERER="https://www.newsblur.com/what-is-rss",
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertNotIn(ACQ_COOKIE_NAME, resp2.cookies)

        r = redis.Redis(connection_pool=settings.REDIS_ANALYTICS_POOL)
        self.assertEqual(int(r.hget(self.visit_page_total, "what_is_rss")), 1)
        self.assertEqual(int(r.hget(self.visit_page_total, "pricing")), 1)
        self.assertEqual(int(r.hget(self.visit_channel_total, "organic_search")), 2)

        # Bots never get an attribution cookie and never inflate visit counts.
        bot_client = self.client_class()
        bot_resp = bot_client.get(reverse("faq"), HTTP_USER_AGENT=GOOGLEBOT_UA)
        self.assertEqual(bot_resp.status_code, 200)
        self.assertNotIn(ACQ_COOKIE_NAME, bot_resp.cookies)
        self.assertIsNone(r.hget(self.visit_page_total, "faq"))

        # Non-search Google/Yahoo subdomains must classify as referral, not organic_search;
        # newly added AI search assistants (Meta AI, Grok) must classify as ai_search.
        self.assertEqual(classify_referrer("mail.google.com"), "referral")
        self.assertEqual(classify_referrer("news.google.com"), "referral")
        self.assertEqual(classify_referrer("mail.yahoo.com"), "referral")
        self.assertEqual(classify_referrer("google.co.uk"), "organic_search")
        self.assertEqual(classify_referrer("search.yahoo.com"), "organic_search")
        self.assertEqual(classify_referrer("yandex.com.tr"), "organic_search")
        self.assertEqual(classify_referrer("l.meta.ai"), "ai_search")
        self.assertEqual(classify_referrer("grok.com"), "ai_search")

        # Monitors, scanners, and bare Mozilla/5.0 UAs must not inflate human visit counts.
        for noisy_ua in ("Uptime-Kuma/3.0.0-beta.4", "Mozilla/5.0", "USScan/0.1 (+security)", "5wh.news"):
            noisy_client = self.client_class()
            noisy_resp = noisy_client.get(reverse("about"), HTTP_USER_AGENT=noisy_ua)
            self.assertEqual(noisy_resp.status_code, 200)
            self.assertNotIn(ACQ_COOKIE_NAME, noisy_resp.cookies)
        self.assertIsNone(r.hget(self.visit_page_total, "about"))

        # AI crawlers must be tracked in AEO counters without inflating human visit totals.
        ai_client = self.client_class()
        ai_resp = ai_client.get(
            reverse("best-rss-reader"),
            HTTP_USER_AGENT="Mozilla/5.0 (compatible; OAI-SearchBot/1.0; +https://openai.com/searchbot)",
        )
        self.assertEqual(ai_resp.status_code, 200)
        self.assertNotIn(ACQ_COOKIE_NAME, ai_resp.cookies)
        self.assertIsNone(r.hget(self.visit_page_total, "best_rss_reader"))
        self.assertEqual(int(r.hget(self.ai_bot_total, "oai_searchbot")), 1)
        self.assertEqual(int(r.hget(self.ai_page_total, "best_rss_reader")), 1)

        # /llms.txt requests increment llms_txt counters (and AI crawler counters when fetched by an AI bot).
        llms_resp = ai_client.get(
            "/llms.txt",
            HTTP_USER_AGENT="Mozilla/5.0 (compatible; Claude-SearchBot/1.0)",
        )
        self.assertEqual(llms_resp.status_code, 200)
        self.assertEqual(int(r.hget(self.llms_total, "llms_txt")), 1)
        self.assertEqual(int(r.hget(self.ai_bot_total, "claude_searchbot")), 1)
        self.assertEqual(int(r.hget(self.ai_page_total, "llms_txt")), 1)

        # Blurblog subdomains (<username>.newsblur.com) must never inflate home visits or set nb_acq.
        sub_client = self.client_class()
        sub_resp = sub_client.get(
            reverse("pricing"),
            HTTP_HOST="alvinashcraft.newsblur.com",
            HTTP_USER_AGENT=HUMAN_UA,
        )
        self.assertEqual(sub_resp.status_code, 200)
        self.assertNotIn(ACQ_COOKIE_NAME, sub_resp.cookies)
        self.assertEqual(int(r.hget(self.visit_page_total, "pricing")), 1)

        # Staging/dev hosts and utility routes must emit X-Robots-Tag: noindex, nofollow.
        staging_resp = sub_client.get(
            reverse("pricing"),
            HTTP_HOST="staging.newsblur.com",
            HTTP_USER_AGENT=HUMAN_UA,
        )
        self.assertEqual(staging_resp["X-Robots-Tag"], "noindex, nofollow")
        del_resp = sub_client.get(reverse("profile-delete-account"), HTTP_USER_AGENT=HUMAN_UA)
        self.assertEqual(del_resp["X-Robots-Tag"], "noindex, nofollow")
        fp_resp = sub_client.get(reverse("profile-forgot-password"), HTTP_USER_AGENT=HUMAN_UA)
        self.assertEqual(fp_resp["X-Robots-Tag"], "noindex, nofollow")

        # Tampered cookie is rejected and replaced with a fresh signed first-touch cookie.
        tampered_client = self.client_class()
        tampered_client.cookies[ACQ_COOKIE_NAME] = '{"lp":"forged","ch":"forged"}:bad-sig'
        resp3 = tampered_client.get(
            reverse("integrations"),
            HTTP_USER_AGENT=HUMAN_UA,
            HTTP_REFERER="https://chatgpt.com/",
        )
        self.assertEqual(resp3.status_code, 200)
        redecoded = decode_acquisition_cookie(resp3.cookies[ACQ_COOKIE_NAME].value)
        self.assertEqual(redecoded["landing_page"], "integrations")
        self.assertEqual(redecoded["channel"], "ai_search")

    @patch("apps.reader.forms.query", return_value=True)
    @patch("apps.profile.tasks.EmailNewUser.delay")
    @patch("apps.profile.tasks.EmailNewPremiumTrial.delay")
    @patch("apps.profile.tasks.EmailStaffPremiumUpgrade.delay")
    @patch("apps.profile.tasks.EmailNewPremium.delay")
    @patch("apps.rss_feeds.tasks.SchedulePremiumSetup.apply_async")
    @patch("apps.reader.models.UserSubscription.schedule_fetch_archive_feeds_for_user")
    @patch("apps.reader.models.UserSubscription.queue_new_feeds")
    @patch("apps.profile.models.Profile.setup_premium_history")
    def test_four_stage_funnel_records_signup_activation_and_paid_tier_once(self, *_mocks):
        """Signup -> Activation -> Paid tier records each milestone once and ignores trials."""
        cookie_val = encode_acquisition_cookie(
            {
                "lp": "what_is_rss",
                "rh": "chatgpt.com",
                "ch": "ai_search",
                "us": "launch",
                "um": "organic",
                "uc": "rss_guide",
                "ts": 1733900000,
            }
        )
        rf = RequestFactory()
        req = rf.post("/reader/signup")
        req.user = AnonymousUser()
        req.COOKIES[ACQ_COOKIE_NAME] = cookie_val

        form = SignupForm(
            data={"username": "funnelreader", "email": "funnel@example.com", "password": "secret"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        with patch("apps.reader.forms.transaction.on_commit", side_effect=lambda fn: fn()):
            user = form.save(request=req)

        doc = MUserAcquisition.objects(user_id=user.pk).first()
        self.assertIsNotNone(doc)
        self.assertEqual(doc.landing_page, "what_is_rss")
        self.assertEqual(doc.channel, "ai_search")
        self.assertEqual(doc.referrer_host, "chatgpt.com")
        self.assertEqual(doc.utm_campaign, "rss_guide")
        self.assertIsNone(doc.activated_date)
        self.assertIsNone(doc.paid_date)

        # Stage 3: first activation sticks; subsequent activations do not overwrite it.
        MUserAcquisition.record_activation(user.pk, method="add_feed")
        doc = MUserAcquisition.objects(user_id=user.pk).first()
        first_activated_at = doc.activated_date
        self.assertIsNotNone(first_activated_at)
        self.assertEqual(doc.activation_method, "add_feed")

        MUserAcquisition.record_activation(user.pk, method="opml_import")
        doc = MUserAcquisition.objects(user_id=user.pk).first()
        self.assertEqual(doc.activation_method, "add_feed")
        self.assertEqual(doc.activated_date, first_activated_at)

        # Stage 4: trial must not set paid_date, while activate_archive sets paid_tier="archive".
        self.assertIsNone(doc.paid_date)
        user.profile.is_premium = True
        user.profile.is_premium_trial = True
        user.profile.save()
        self.assertIsNone(MUserAcquisition.objects(user_id=user.pk).first().paid_date)

        user.profile.activate_archive()
        doc = MUserAcquisition.objects(user_id=user.pk).first()
        self.assertIsNotNone(doc.paid_date)
        self.assertEqual(doc.paid_tier, "archive")

        # Subsequent higher-tier upgrade preserves the first conversion timestamp and tier.
        first_paid_at = doc.paid_date
        MUserAcquisition.record_conversion(user.pk, tier="pro")
        doc = MUserAcquisition.objects(user_id=user.pk).first()
        self.assertEqual(doc.paid_tier, "archive")
        self.assertEqual(doc.paid_date, first_paid_at)

    def test_web_social_auth_preserves_stashed_acquisition_cookie(self):
        """OAuth finish_signup restores first-touch attribution from server state even if callback omits cookie."""
        with patch("apps.profile.tasks.EmailNewPremiumTrial.delay"):
            user = User.objects.create_user(username="oauthacq", email="oauth@example.com", password="pw")

        stashed_cookie = encode_acquisition_cookie(
            {
                "lp": "compare_feedly",
                "rh": "blog.newsblur.com",
                "ch": "blog",
                "us": "",
                "um": "",
                "uc": "",
                "ts": 1733900000,
            }
        )
        rf = RequestFactory()
        req = rf.post("/profile/social/continue")
        req.user = user

        # Simulate initial SignupForm save running without the cookie, then web_social_auth.finish_signup running.
        MUserAcquisition.record_signup(user.pk, request=req)
        web_social_finish_signup(req, {"provider": "google", "acq": stashed_cookie})

        doc = MUserAcquisition.objects(user_id=user.pk).first()
        self.assertEqual(doc.landing_page, "compare_feedly")
        self.assertEqual(doc.channel, "blog")
        self.assertEqual(doc.referrer_host, "blog.newsblur.com")
        self.assertEqual(doc.signup_method, "web_google")

    def test_collect_gsc_snapshot_aggregates_metrics_and_filters_consent_noise(self):
        """collect_gsc_snapshot stores host/page rollups, indexed newsletter count, and drops banner spam."""
        page_rows = [
            {
                "keys": ["https://www.newsblur.com/what-is-rss"],
                "clicks": 40,
                "impressions": 1000,
                "ctr": 0.04,
                "position": 5.0,
            },
            {
                "keys": ["https://www.newsblur.com/newsletters/story/123:abc"],
                "clicks": 0,
                "impressions": 25,
                "ctr": 0.0,
                "position": 18.0,
            },
            {
                "keys": ["https://blog.newsblur.com/2026/12/08/x-feeds-are-back/"],
                "clicks": 100,
                "impressions": 2000,
                "ctr": 0.05,
                "position": 4.0,
            },
            {
                "keys": ["https://forum.newsblur.com/t/example/1"],
                "clicks": 10,
                "impressions": 500,
                "ctr": 0.02,
                "position": 9.0,
            },
        ]
        question_rows = [
            {
                "keys": [
                    "is newsblur open source",
                    "https://www.newsblur.com/alternative/open-source-rss-reader",
                ],
                "clicks": 20,
                "impressions": 400,
                "ctr": 0.05,
                "position": 2.5,
            },
            {
                "keys": [
                    "if you choose to 'accept all', we will also use cookies and data, including ip addresses "
                    * 4,
                    "https://forum.newsblur.com/t/spam/1",
                ],
                "clicks": 0,
                "impressions": 900,
                "ctr": 0.0,
                "position": 3.0,
            },
        ]
        brand_query_rows = [
            {
                "keys": ["newsblur", "https://www.newsblur.com/"],
                "clicks": 100,
                "impressions": 1000,
                "ctr": 0.10,
                "position": 1.2,
            },
            {
                "keys": ["feedly alternative", "https://www.newsblur.com/alternative/feedly"],
                "clicks": 25,
                "impressions": 500,
                "ctr": 0.05,
                "position": 4.5,
            },
            {
                "keys": ["reddit rss", "https://forum.newsblur.com/t/example/1"],
                "clicks": 10,
                "impressions": 200,
                "ctr": 0.05,
                "position": 6.0,
            },
        ]
        date_rows = [
            {"keys": ["2026-12-08"], "clicks": 150, "impressions": 3525, "ctr": 0.0425, "position": 5.1}
        ]

        with patch(
            "utils.search_console.load_service_account_info",
            return_value=({"client_email": "test@example.com"}, "settings"),
        ), patch("utils.search_console.build_service", return_value=Mock()), patch(
            "utils.search_console.list_sites",
            return_value=[{"siteUrl": "sc-domain:newsblur.com", "permissionLevel": "siteRestrictedUser"}],
        ), patch(
            "utils.search_console.fetch_analytics_rows",
            side_effect=[page_rows, question_rows, [], brand_query_rows, date_rows],
        ):
            snap = collect_gsc_snapshot(window_days=28, today=datetime.date(2026, 12, 11))

        self.assertIsNotNone(snap)
        self.assertEqual(snap.snapshot_date, "2026-12-08")
        self.assertEqual(snap.totals["clicks"], 150)
        self.assertEqual(snap.totals["impressions"], 3525)
        self.assertEqual(snap.by_host["www"]["clicks"], 40)
        self.assertEqual(snap.by_host["blog"]["clicks"], 100)
        self.assertEqual(snap.by_page["what_is_rss"]["impressions"], 1000)
        self.assertEqual(snap.by_brand["branded"]["clicks"], 100)
        self.assertEqual(snap.by_brand["non_branded"]["clicks"], 35)
        self.assertEqual(snap.by_brand["www_non_branded"]["clicks"], 25)
        self.assertEqual(snap.newsletters_indexed["pages"], 1)
        self.assertEqual(snap.newsletters_indexed["impressions"], 25)
        # Consent-banner spam query must be filtered out, leaving only the real question.
        self.assertEqual(snap.questions["queries"], 1)
        self.assertEqual(snap.questions["impressions"], 400)
        self.assertEqual(snap.questions["clicks"], 20)

    def test_monitor_seo_funnel_exports_gsc_funnel_net_revenue_and_matches_dashboard(self):
        """/monitor/seo-funnel emits GSC, visit, funnel, and signed-ledger revenue metrics used by Grafana."""
        now = datetime.datetime.utcnow()
        MGscSnapshot(
            snapshot_date="2026-12-08",
            collected_at=now,
            site_url="sc-domain:newsblur.com",
            window_days=28,
            start_date="2026-11-11",
            end_date="2026-12-08",
            totals={"impressions": 10000, "clicks": 450, "ctr": 0.045, "position": 6.2},
            by_host={"www": {"impressions": 6000, "clicks": 300, "ctr": 0.05, "position": 5.0}},
            by_page={"what_is_rss": {"impressions": 1200, "clicks": 80, "ctr": 0.0667, "position": 3.4}},
            by_brand={
                "branded": {"impressions": 4000, "clicks": 320, "ctr": 0.08, "position": 1.3},
                "non_branded": {"impressions": 6000, "clicks": 130, "ctr": 0.0217, "position": 8.2},
                "www_non_branded": {"impressions": 3000, "clicks": 95, "ctr": 0.0317, "position": 7.1},
            },
            questions={
                "queries": 50,
                "impressions": 2000,
                "clicks": 90,
                "ctr": 0.045,
                "position": 5.5,
                "low_ctr": 4,
                "split_pages": 1,
            },
            newsletters_indexed={"pages": 3, "impressions": 45, "clicks": 0},
        ).save()

        with patch("apps.profile.tasks.EmailNewPremiumTrial.delay"):
            u1 = User.objects.create_user(username="seo_u1", email="u1@example.com", password="pw")
            u2 = User.objects.create_user(username="seo_u2", email="u2@example.com", password="pw")
            u3 = User.objects.create_user(username="seo_u3", email="u3@example.com", password="pw")

        MUserAcquisition(
            user_id=u1.pk,
            created_date=now - datetime.timedelta(days=2),
            landing_page="what_is_rss",
            channel="organic_search",
            activated_date=now - datetime.timedelta(days=2),
            activation_method="add_feed",
            paid_date=now - datetime.timedelta(days=1),
            paid_tier="archive",
        ).save()
        MUserAcquisition(
            user_id=u2.pk,
            created_date=now - datetime.timedelta(days=1),
            landing_page="faq",
            channel="ai_search",
        ).save()
        # Historical in-app signup stored landing_page="other" with channel="app"; must normalize to "app".
        MUserAcquisition(
            user_id=u3.pk,
            created_date=now - datetime.timedelta(days=1),
            landing_page="other",
            channel="app",
            paid_date=now - datetime.timedelta(hours=12),
            paid_tier="premium",
        ).save()

        # Signed ledger: $99 Stripe charge + -$36 partial refund = $63 net; referral credit ignored.
        PaymentHistory.objects.create(
            user=u1,
            payment_date=now - datetime.timedelta(days=1),
            payment_amount=99,
            payment_provider="stripe",
        )
        PaymentHistory.objects.create(
            user=u1,
            payment_date=now - datetime.timedelta(hours=12),
            payment_amount=-36,
            payment_provider="stripe",
        )
        PaymentHistory.objects.create(
            user=u2,
            payment_date=now - datetime.timedelta(hours=6),
            payment_amount=36,
            payment_provider="referral credit",
        )

        resp = self.client.get("/monitor/seo-funnel")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/plain", resp["Content-Type"])
        body = resp.content.decode("utf-8")

        self.assertIn('seo_gsc_totals{host="all",metric="clicks"} 450', body)
        self.assertIn('seo_gsc_page{page="what_is_rss",metric="clicks"} 80', body)
        self.assertIn('seo_gsc_brand{segment="non_branded",metric="clicks"} 130', body)
        self.assertIn('seo_gsc_brand{segment="www_non_branded",metric="clicks"} 95', body)
        self.assertIn('seo_gsc_newsletters_indexed{metric="pages"} 3', body)
        self.assertIn('seo_launch_milestone_timestamp{milestone="reader_redesign_2026_12_25"', body)
        self.assertIn('seo_funnel_users{window="28d",stage="signup"} 3', body)
        self.assertIn('seo_funnel_users{window="28d",stage="activated"} 1', body)
        self.assertIn('seo_funnel_users{window="28d",stage="paid"} 2', body)
        self.assertIn('seo_funnel_by_page{window="28d",page="app",stage="signup"} 1', body)
        self.assertIn('seo_funnel_by_page{window="28d",page="other",stage="signup"} 0', body)
        self.assertIn('seo_funnel_paid_by_tier{window="28d",tier="archive",channel="organic_search"} 1', body)
        self.assertIn('seo_funnel_revenue_dollars{window="28d",channel="organic_search"} 63', body)
        self.assertIn('seo_funnel_revenue_by_page_dollars{window="all",page="what_is_rss"} 63', body)
        self.assertIn('seo_funnel_revenue_dollars{window="all",channel="ai_search"} 0', body)

        # Every seo_* metric referenced in the Grafana dashboard must actually be exported here.
        emitted_metrics = set(re.findall(r"^# TYPE (seo_[a-z0-9_]+) ", body, re.MULTILINE))
        dashboard_path = (
            Path(settings.NEWSBLUR_DIR) / "docker" / "grafana" / "dashboards" / "seo_funnel_dashboard.json"
        )
        dashboard = json.loads(dashboard_path.read_text(encoding="utf-8"))
        referenced_metrics = set()
        for panel in dashboard["panels"]:
            for t in panel.get("targets", []):
                referenced_metrics.update(re.findall(r"\bseo_[a-z0-9_]+\b", t.get("expr", "")))
        self.assertTrue(referenced_metrics, "Grafana dashboard has no seo_* PromQL queries")
        self.assertEqual(
            referenced_metrics - emitted_metrics,
            set(),
            f"Dashboard queries missing from /monitor/seo-funnel: {referenced_metrics - emitted_metrics}",
        )


# test_acquisition.py: a paid feature's page also has a button for its plan, so the sign-up button is known
# by its intent.
SIGN_UP_LINK_RE = re.compile(r'<a\b[^>]*href="(/\?intent=[^"#]+)')
SIGN_UP_NOTE_RE = re.compile(r'<p class="NB-formcard-intent">(.*?)</p>', re.S)


@override_settings(
    DEBUG_ASSETS=False,
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
    PIPELINE=FAST_STATIC_PIPELINE,
    ENFORCE_SIGNUP_CAPTCHA=False,
)
class Test_SignupIntent(TestCase):
    """What a visitor came for travels from a public page to their new account, where the reader opens it
    first (apps/static/acquisition.py, media/js/newsblur/reader/reader_signup_intent.js)."""

    def setUp(self):
        for target in (
            "apps.static.acquisition.record_public_visit",
            "apps.profile.tasks.EmailNewUser.delay",
            "apps.profile.tasks.EmailNewPremiumTrial.delay",
        ):
            patcher = patch(target)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, value in (
            ("apps.reader.forms.query", True),
            ("apps.reader.forms.transaction.on_commit", None),
        ):
            patcher = (
                patch(target, return_value=value)
                if value is not None
                else patch(target, side_effect=lambda finish: finish())
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        MUserAcquisition.objects.delete()
        self.addCleanup(MUserAcquisition.objects.delete)

    def _visit(self, path):
        response = self.client.get(path, HTTP_USER_AGENT=HUMAN_UA)
        self.assertEqual(response.status_code, 200, path)
        return response

    def _sign_up(self, username):
        response = self.client.post(
            reverse("welcome-signup"),
            {
                "signup-username": username,
                "signup-email": "%s@example.com" % username,
                "signup-password": "secret",
            },
            HTTP_USER_AGENT=HUMAN_UA,
        )
        self.assertEqual(response.status_code, 302, response.content[:300])
        return User.objects.get(username=username)

    def _sign_up_note(self, homepage_html):
        """The feature the sign-up form says the new account will be taken to, or None when it says nothing."""
        note = SIGN_UP_NOTE_RE.search(homepage_html)
        return re.search(r"<b>(.*?)</b>", note.group(1)).group(1) if note else None

    def _stored_intent(self, user):
        preferences = json.loads(Profile.objects.get(user=user).preferences)
        return preferences.get("signup_intent")

    def test_sign_up_button_on_a_feature_page_reaches_the_new_account(self):
        """The button's feature wins over the page first landed on, without rewriting where the visitor
        first came from, and the homepage it leads to opens on Sign Up."""
        self._visit(reverse("faq"))
        feature_page = self._visit(reverse("feature-web-feeds")).content.decode("utf-8")
        sign_up_link = html_unescape(SIGN_UP_LINK_RE.search(feature_page).group(1))

        homepage = self._visit(sign_up_link).content.decode("utf-8")
        self.assertRegex(homepage, r"NB-segment-signup\s+NB-active")
        self.assertNotRegex(homepage, r"NB-segment-login\s+NB-active")
        self.assertEqual(self._sign_up_note(homepage), "Web Feeds")

        user = self._sign_up("camefromwebfeeds")

        self.assertEqual(self._stored_intent(user), "web_feeds")
        record = MUserAcquisition.objects(user_id=user.pk).first()
        self.assertEqual(record.landing_page, "faq")
        self.assertEqual(record.intent, "web_feeds")

    def test_feature_page_landed_on_is_the_intent_when_no_button_was_used(self):
        """Someone who lands on a feature page from a search and signs up later on the homepage still gets
        that feature first."""
        self._visit(reverse("feature-newsletters"))
        homepage = self._visit(reverse("index")).content.decode("utf-8")
        self.assertEqual(self._sign_up_note(homepage), "Email Newsletters")

        user = self._sign_up("camefromnewsletters")

        self.assertEqual(self._stored_intent(user), "newsletters")

    def test_made_up_intent_is_dropped_and_a_homepage_visitor_gets_none(self):
        """The intent ends up in the account's preferences and in the reader's page, so only names the
        manual defines may pass."""
        response = self._visit(reverse("index") + "?intent=%3Cscript%3Ealert(1)%3C/script%3E")
        cookie = decode_acquisition_cookie(response.cookies[ACQ_COOKIE_NAME].value)
        self.assertIsNone(cookie["intent"])
        self.assertIsNone(self._sign_up_note(response.content.decode("utf-8")))

        user = self._sign_up("camefromhome")

        self.assertIsNone(self._stored_intent(user))
        self.assertFalse(MUserAcquisition.objects(user_id=user.pk).first().intent)

    def test_sign_up_form_names_no_feature_for_a_plan_and_escapes_a_feature_name(self):
        """A plan button opens the plans, which is no feature to name, and a feature name with an ampersand
        must reach the page as text."""
        plan_homepage = self._visit(reverse("index") + "?intent=premium_archive").content.decode("utf-8")
        self.assertRegex(plan_homepage, r"NB-segment-signup\s+NB-active")
        self.assertIsNone(self._sign_up_note(plan_homepage))

        homepage = self._visit(reverse("index") + "?intent=reddit_x").content.decode("utf-8")
        self.assertEqual(self._sign_up_note(homepage), "Reddit &amp; X Feeds")

        # best-rss-reader sits earlier in GROUPS with intent="discover", but the signup note
        # must still name the feature page that ?intent=discover opens.
        discover_homepage = self._visit(reverse("index") + "?intent=discover").content.decode("utf-8")
        self.assertEqual(self._sign_up_note(discover_homepage), "Discover &amp; Describe")

    def test_social_sign_up_keeps_the_intent_carried_through_the_provider(self):
        """Apple posts back without the browser's cookies, so the intent has to survive in the state that
        apps/profile/web_social_auth.py stashes before leaving for the provider."""
        user = User.objects.create_user(username="socialintent", email="social@example.com", password="pw")
        stashed_cookie = encode_acquisition_cookie(
            {
                "lp": "home",
                "rh": "",
                "ch": "direct",
                "us": "",
                "um": "",
                "uc": "",
                "ts": 1733900000,
                "in": "discover",
            }
        )
        request = RequestFactory().post("/profile/social/continue")
        request.user = user

        web_social_finish_signup(request, {"provider": "apple", "acq": stashed_cookie})

        self.assertEqual(self._stored_intent(user), "discover")
