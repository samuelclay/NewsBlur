"""Behavioral tests for SEO acquisition attribution, 4-stage funnel, GSC snapshots, and /monitor/seo-funnel
(apps/static/test_acquisition.py)."""

import datetime
import json
import re
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

import redis
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from apps.profile.models import PaymentHistory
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
        self.patchers = []
        for module in ("apps.static.acquisition", "apps.monitor.views.newsblur_seo_funnel"):
            for attr, val in (
                ("REDIS_VISIT_PAGE_TOTAL", self.visit_page_total),
                ("REDIS_VISIT_CHANNEL_TOTAL", self.visit_channel_total),
                ("REDIS_VISIT_PAGE_DAY_PREFIX", self.visit_page_day_prefix),
                ("REDIS_VISIT_CHANNEL_DAY_PREFIX", self.visit_channel_day_prefix),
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

        # Non-search Google/Yahoo subdomains must classify as referral, not organic_search.
        self.assertEqual(classify_referrer("mail.google.com"), "referral")
        self.assertEqual(classify_referrer("news.google.com"), "referral")
        self.assertEqual(classify_referrer("mail.yahoo.com"), "referral")
        self.assertEqual(classify_referrer("google.co.uk"), "organic_search")
        self.assertEqual(classify_referrer("search.yahoo.com"), "organic_search")
        self.assertEqual(classify_referrer("yandex.com.tr"), "organic_search")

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
            side_effect=[page_rows, question_rows, [], date_rows],
        ):
            snap = collect_gsc_snapshot(window_days=28, today=datetime.date(2026, 12, 11))

        self.assertIsNotNone(snap)
        self.assertEqual(snap.snapshot_date, "2026-12-08")
        self.assertEqual(snap.totals["clicks"], 150)
        self.assertEqual(snap.totals["impressions"], 3525)
        self.assertEqual(snap.by_host["www"]["clicks"], 40)
        self.assertEqual(snap.by_host["blog"]["clicks"], 100)
        self.assertEqual(snap.by_page["what_is_rss"]["impressions"], 1000)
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
        self.assertIn('seo_gsc_newsletters_indexed{metric="pages"} 3', body)
        self.assertIn('seo_funnel_users{window="28d",stage="signup"} 2', body)
        self.assertIn('seo_funnel_users{window="28d",stage="activated"} 1', body)
        self.assertIn('seo_funnel_users{window="28d",stage="paid"} 1', body)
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
