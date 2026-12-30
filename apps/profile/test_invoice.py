import datetime
import re
from unittest.mock import patch

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.profile.forms import AccountSettingsForm
from apps.profile.models import PaymentHistory
from utils import json_functions as json


class Test_InvoiceDetails(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("invoiceowner", email="invoice@example.com")
        self.user.profile.preferences = json.encode({"language": "en", "unrelated": "keep"})
        self.user.profile.save()
        self.payment = PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime(2025, 1, 15),
            payment_amount=36,
            payment_provider="stripe",
        )
        self.client.force_login(self.user)
        self.url = reverse("profile-invoice", args=[self.payment.pk])

    def save_details(self, **fields):
        with patch("apps.profile.forms.MCustomStyling.save_user"), patch(
            "apps.profile.views.MSocialProfile.profile", return_value={}
        ):
            response = self.client.post(
                "/profile/set_account_settings",
                {"username": self.user.username, "email": self.user.email, **fields},
            )
        self.assertEqual(response.status_code, 200)
        return json.decode(response.content)

    def preferences(self):
        self.user.profile.refresh_from_db()
        return json.decode(self.user.profile.preferences)

    def test_saved_details_update_old_invoices_and_escape_html(self):
        details = 'Example & Sons\nVAT: DE123456789\n<script>alert("invoice")</script>'
        result = self.save_details(invoice_text=details)
        self.assertEqual(result["code"], 1, result)
        self.assertEqual(result["payload"]["invoice_text"], details)
        self.assertEqual(self.preferences()["invoice_text"], details)
        self.assertEqual(self.preferences()["unrelated"], "keep")
        response = self.client.get(self.url)
        self.assertContains(response, "Example &amp; Sons\nVAT: DE123456789\n&lt;script&gt;")
        self.assertNotContains(response, '<script>alert("invoice")</script>')
        self.save_details(invoice_text="New address")
        self.assertContains(self.client.get(self.url), "New address")

    def test_omitted_field_preserves_details_and_empty_field_removes_them(self):
        self.save_details(invoice_text="VAT: DE123456789")
        self.save_details()
        self.assertEqual(self.preferences()["invoice_text"], "VAT: DE123456789")
        self.save_details(invoice_text=" \n ")
        self.assertNotIn("invoice_text", self.preferences())
        self.assertNotContains(self.client.get(self.url), 'class="invoice-custom-text"')

    def test_invalid_account_or_oversized_details_do_not_overwrite_saved_text(self):
        self.save_details(invoice_text="Original")
        result = self.save_details(invoice_text="x" * 2001)
        self.assertEqual(result["code"], -4)
        self.assertEqual(self.preferences()["invoice_text"], "Original")
        result = self.save_details(invoice_text="Changed", email="invalid")
        self.assertEqual(result["code"], -1)
        self.assertEqual(self.preferences()["invoice_text"], "Original")

    def test_staff_see_invoice_owners_details_and_other_users_cannot_view_them(self):
        self.save_details(invoice_text="Owner VAT details")
        viewer = User.objects.create_user("invoiceviewer", email="viewer@example.com")
        viewer.profile.preferences = json.encode({"invoice_text": "Viewer VAT details"})
        viewer.profile.save()
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        viewer.is_staff = True
        viewer.save()
        response = self.client.get(self.url)
        self.assertContains(response, "Owner VAT details")
        self.assertNotContains(response, "Viewer VAT details")
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_account_saves_invoice_and_email_preferences_together(self):
        result = self.save_details(
            invoice_text="VAT: DE123456789", send_emails="false", notify_before_renewal="true"
        )
        self.assertEqual(result["code"], 1, result)
        preferences = self.preferences()
        self.assertFalse(self.user.profile.send_emails)
        self.assertTrue(preferences["notify_before_renewal"])
        self.assertEqual(preferences["invoice_text"], "VAT: DE123456789")
        self.assertFalse(result["payload"]["send_emails"])
        self.assertTrue(result["payload"]["notify_before_renewal"])
        self.save_details(invoice_text="Updated address")
        self.assertTrue(self.preferences()["notify_before_renewal"])
        self.assertFalse(self.user.profile.send_emails)
        self.save_details(notify_before_renewal="false", send_emails="true")
        self.assertFalse(self.preferences()["notify_before_renewal"])
        self.assertTrue(self.user.profile.send_emails)
        self.assertEqual(self.preferences()["invoice_text"], "Updated address")

    def test_rejected_account_save_does_not_change_email_preferences(self):
        result = self.save_details(invoice_text="x" * 2001, send_emails="false", notify_before_renewal="true")
        self.assertEqual(result["code"], -4)
        self.assertNotIn("notify_before_renewal", self.preferences())
        self.assertTrue(self.user.profile.send_emails)

    def test_unchanged_invoice_text_does_not_rewrite_preferences(self):
        self.save_details(invoice_text="Original")
        self.preferences()
        form = AccountSettingsForm(
            user=self.user,
            data={"username": self.user.username, "email": self.user.email, "invoice_text": "Original"},
        )
        self.assertTrue(form.is_valid(), form.errors)
        with patch("apps.profile.forms.MCustomStyling.save_user"), CaptureQueriesContext(
            connection
        ) as queries:
            form.save()
        writes = [query["sql"] for query in queries if query["sql"].startswith('UPDATE "profile_profile"')]
        self.assertFalse(any('"preferences" =' in query for query in writes), writes)

    def test_invoice_waits_for_licensed_fonts_before_printing_only_on_newsblur(self):
        # test_invoice.py: invoice.xhtml prints as soon as it loads, so on NewsBlur's own domains its font
        # stylesheet must block the print script, and a self-hosted install must not request it at all.
        for newsblur_url, loads_fonts in (
            ("https://www.newsblur.com", True),
            ("https://news.example.org", False),
        ):
            with self.subTest(newsblur_url=newsblur_url), override_settings(NEWSBLUR_URL=newsblur_url):
                html = self.client.get(self.url).content.decode()
                self.assertEqual("cloud.typography.com" in html, loads_fonts)
                font_links = [
                    link for link in re.findall(r"<link\b[^>]*>", html) if "cloud.typography.com" in link
                ]
                self.assertTrue(all('rel="stylesheet"' in link for link in font_links), font_links)

    def test_generic_preferences_cannot_overwrite_account_invoice_details(self):
        self.save_details(invoice_text="Original")
        self.client.post("/profile/set_preference", {"invoice_text": "x" * 2001, "hide_read_feeds": "true"})
        self.assertEqual(self.preferences()["invoice_text"], "Original")
        self.assertTrue(self.preferences()["hide_read_feeds"])

    def test_a_receipt_names_the_plan_recorded_with_its_payment_and_never_one_from_its_amount(self):
        # test_invoice.py: a payment names the plan and the end of the period its provider recorded with it.
        team_payment = PaymentHistory.objects.create(
            user=self.user,
            payment_date=datetime.datetime(2025, 3, 15),
            payment_amount=37,
            payment_provider="paypal",
            plan="team_enterprise",
            period_end=datetime.datetime(2025, 4, 15),
        )
        response = self.client.get(reverse("profile-invoice", args=[team_payment.pk]))
        self.assertContains(response, "NewsBlur Premium Team Enterprise Subscription")
        self.assertContains(response, "April 15, 2025")
        self.assertNotContains(response, "March 15, 2026")
        # One recorded with no plan, at what a team plan's base costs or a team plan once cost, still renders and
        # names no team plan.
        for amount in (49, 79, 129):
            unnamed = PaymentHistory.objects.create(
                user=self.user,
                payment_date=datetime.datetime(2025, 5, 15),
                payment_amount=amount,
                payment_provider="stripe",
            )
            response = self.client.get(reverse("profile-invoice", args=[unnamed.pk]))
            self.assertContains(response, "NewsBlur Premium Subscription", msg_prefix=str(amount))
            self.assertNotContains(response, "Team", msg_prefix=str(amount))
        self.assertContains(self.client.get(self.url), "January 15, 2026")
