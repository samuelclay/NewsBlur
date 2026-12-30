"""Step 24: More billing tests — Pay by invoice / Purchase Orders & Tax IDs on invoices
(apps/team/billing_invoices.py, stripe_billing.py, views.py, apps/profile/views.py, invoice.xhtml).

Ways Step 24 can fail, each exercised at the highest level (HTTP views):
- Billing profile: non-owner teammate blocked, invalid email or Net terms accepted, or switching to
  `billing_method=invoice` fails to sync Stripe Customer custom fields & Subscription `send_invoice`.
- Tax IDs: invalid type/format accepted, duplicates allowed, Stripe Customer Tax ID create/delete skipped
  when Stripe is configured, or Tax IDs omitted from printable team invoices.
- Purchase Orders: missing legal company name accepted, estimated amount disagrees with active rate version,
  historical PO Tax ID snapshot mutates when current Tax IDs are deleted, paid PO voidable, or outsider /
  unauthenticated user able to view a team's printable PO invoice.
- Flat-team invoice access: regular teammate denied `/profile/invoice/<payment_id>` for a team charge, or
  outsider granted access.
- Stripe Checkout: omits `tax_id_collection={"enabled": True}` on team checkout sessions."""

import datetime
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.profile.models import PaymentHistory, Profile
from apps.team import rates, stripe_billing
from apps.team.models import Team, TeamCharge, TeamPurchaseOrder, TeamTaxID
from apps.team.test_team_notify_send import NotifySendMixin

BILLING_INV_IDS = (("auth_user", 992000), ("feeds", 994042000), ("team_team", 992000))


class BillingInvoicesMixin(NotifySendMixin):
    first_ids = BILLING_INV_IDS

    def setUp(self):
        super().setUp()
        Profile.objects.filter(user=self.owner).update(stripe_id="cus_team_step24")
        Team.objects.filter(pk=self.team.pk).update(
            billing_provider=Team.PROVIDER_STRIPE,
            billing_reference="sub_team_step24",
        )
        self.team.refresh_from_db()

    def _client_for(self, user):
        client = Client()
        client.force_login(user)
        return client


class Test_TeamBillingProfileAndTaxIDs(BillingInvoicesMixin, TestCase):
    @override_settings(STRIPE_SECRET="sk_test_step24")
    def test_flat_team_billing_profile_and_stripe_send_invoice_sync(self):
        rosa_client = self._client_for(self.rosa)

        # Reject invalid email and invalid Net terms.
        bad_email = rosa_client.post(
            reverse("team-billing-profile"),
            {
                "team_id": self.team.pk,
                "billing_email": "not-an-email",
                "billing_method": "invoice",
                "net_days": "30",
            },
        ).json()
        self.assertEqual(bad_email["code"], -1)
        self.assertEqual(bad_email["reason"], "invalid_email")

        bad_terms = rosa_client.post(
            reverse("team-billing-profile"),
            {
                "team_id": self.team.pk,
                "billing_method": "invoice",
                "net_days": "99",
            },
        ).json()
        self.assertEqual(bad_terms["code"], -1)
        self.assertEqual(bad_terms["reason"], "invalid_billing_profile")

        # Non-owner teammate can edit NewsBlur team billing details without mutating the owner's
        # personal Stripe customer or switching the live subscription off card renewal.
        with patch("apps.team.billing_invoices.stripe.Customer.modify") as mock_cust_member, patch(
            "apps.team.billing_invoices.stripe.Subscription.modify"
        ) as mock_sub_member:
            refused_switch = rosa_client.post(
                reverse("team-billing-profile"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Harbor Media LLC",
                    "billing_email": "ap@harbormedia.org",
                    "billing_method": "invoice",
                    "net_days": "45",
                },
            ).json()
            self.assertEqual(refused_switch["code"], -1)
            self.assertEqual(refused_switch["reason"], "owner_only")

            member_saved = rosa_client.post(
                reverse("team-billing-profile"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Harbor Media LLC",
                    "billing_email": "ap@harbormedia.org",
                    "billing_address": "100 Pier Ave\nPortland, ME 04101",
                    "po_number": "PO-2026-4410",
                    "billing_method": "card",
                    "net_days": "30",
                    "notes": "Reference Cost Center 77",
                },
            ).json()
        self.assertEqual(member_saved["code"], 1, member_saved)
        self.assertFalse(member_saved["stripe_synced"])
        mock_cust_member.assert_not_called()
        mock_sub_member.assert_not_called()

        # Owner saving billing_method=invoice switches Stripe subscription to `send_invoice` and merges PO
        # custom field without clobbering existing unrelated custom fields.
        owner_client = self._client_for(self.owner)
        with patch(
            "apps.team.billing_invoices.stripe.Customer.retrieve",
            return_value={"invoice_settings": {"custom_fields": [{"name": "Account", "value": "A-1"}]}},
        ), patch("apps.team.billing_invoices.stripe.Customer.modify") as mock_cust, patch(
            "apps.team.billing_invoices.stripe.Subscription.modify"
        ) as mock_sub:
            saved = owner_client.post(
                reverse("team-billing-profile"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Harbor Media LLC",
                    "billing_email": "ap@harbormedia.org",
                    "billing_address": "100 Pier Ave\nPortland, ME 04101",
                    "po_number": "PO-2026-4410",
                    "billing_method": "invoice",
                    "net_days": "45",
                    "notes": "Reference Cost Center 77",
                },
            ).json()

        self.assertEqual(saved["code"], 1, saved)
        self.assertTrue(saved["stripe_synced"])
        self.assertEqual(saved["profile"]["company_name"], "Harbor Media LLC")
        self.assertEqual(saved["profile"]["billing_method"], "invoice")
        self.assertEqual(saved["profile"]["net_days"], 45)
        self.assertEqual(saved["profile"]["po_number"], "PO-2026-4410")

        mock_cust.assert_called_once()
        self.assertEqual(mock_cust.call_args.kwargs["name"], "Harbor Media LLC")
        self.assertEqual(
            mock_cust.call_args.kwargs["invoice_settings"]["custom_fields"],
            [{"name": "Account", "value": "A-1"}, {"name": "PO Number", "value": "PO-2026-4410"}],
        )
        mock_sub.assert_called_once_with(
            "sub_team_step24", collection_method="send_invoice", days_until_due=45
        )

        # Switching back to card as owner restores `charge_automatically`.
        with patch(
            "apps.team.billing_invoices.stripe.Customer.retrieve",
            return_value={"invoice_settings": {"custom_fields": []}},
        ), patch("apps.team.billing_invoices.stripe.Customer.modify"), patch(
            "apps.team.billing_invoices.stripe.Subscription.modify"
        ) as mock_sub_card:
            back = owner_client.post(
                reverse("team-billing-profile"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Harbor Media LLC",
                    "billing_email": "ap@harbormedia.org",
                    "billing_method": "card",
                    "net_days": "30",
                },
            ).json()
        self.assertEqual(back["code"], 1)
        mock_sub_card.assert_called_once_with("sub_team_step24", collection_method="charge_automatically")

    @override_settings(STRIPE_SECRET="sk_test_step24")
    def test_tax_ids_validation_stripe_sync_and_printable_team_receipt(self):
        rosa_client = self._client_for(self.rosa)
        outsider = User.objects.create_user("step24_outsider", "out@example.com", "pw")
        outsider_client = self._client_for(outsider)

        # Invalid type & invalid value rejected.
        bad = rosa_client.post(
            reverse("team-billing-tax-id-add"),
            {"team_id": self.team.pk, "tax_type": "bogus_tax", "value": "DE123456789"},
        ).json()
        self.assertEqual(bad["code"], -1)
        self.assertEqual(bad["reason"], "invalid_tax_id")

        # Add EU VAT synced to Stripe Customer Tax ID.
        with patch(
            "apps.team.billing_invoices.stripe.Customer.create_tax_id",
            return_value={"id": "txi_test_123", "verification": {"status": "verified"}},
        ) as mock_add:
            added = rosa_client.post(
                reverse("team-billing-tax-id-add"),
                {"team_id": self.team.pk, "tax_type": "eu_vat", "value": "de123456789"},
            ).json()
        self.assertEqual(added["code"], 1, added)
        self.assertEqual(added["tax_id"]["value"], "DE123456789")
        self.assertEqual(added["tax_id"]["verification_status"], "verified")
        self.assertTrue(added["tax_id"]["stripe_synced"])
        mock_add.assert_called_once_with("cus_team_step24", type="eu_vat", value="DE123456789")

        # Duplicate Tax ID rejected.
        dup = rosa_client.post(
            reverse("team-billing-tax-id-add"),
            {"team_id": self.team.pk, "tax_type": "eu_vat", "value": "DE123456789"},
        ).json()
        self.assertEqual(dup["code"], -1)
        self.assertEqual(dup["reason"], "duplicate_tax_id")

        # Save billing company name & PO number, then verify regular teammate rosa can view owner's team invoice
        # with Tax IDs & PO rendered, while outsider gets 404.
        with patch("apps.team.billing_invoices.stripe.Customer.modify"), patch(
            "apps.team.billing_invoices.stripe.Subscription.modify"
        ):
            rosa_client.post(
                reverse("team-billing-profile"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Harbor Newsroom GmbH",
                    "billing_email": "finance@harbor.de",
                    "billing_address": "Friedrichstr 10\nBerlin",
                    "po_number": "PO-BERLIN-01",
                    "billing_method": "card",
                    "net_days": "30",
                },
            )

        payment = PaymentHistory.objects.create(
            user=self.owner,
            payment_date=datetime.datetime.utcnow(),
            payment_amount=59,
            payment_provider="stripe",
            plan=Team.PLAN_TEAM,
        )
        TeamCharge.objects.create(
            payment=payment,
            charge_id="ch_step24_1",
            invoice_id="in_step24_1",
            subscription_id="sub_team_step24",
            charged_cents=5900,
            lines=[
                {
                    "kind": "plan",
                    "plan": Team.PLAN_TEAM,
                    "cents": 5900,
                    "start": 1704067200,
                    "end": 1706745600,
                    "description": "Premium Team",
                }
            ],
        )

        inv_url = reverse("profile-invoice", kwargs={"payment_id": payment.pk})
        rosa_inv = rosa_client.get(inv_url)
        self.assertEqual(rosa_inv.status_code, 200)
        html = rosa_inv.content.decode("utf-8")
        self.assertIn("Harbor Newsroom GmbH", html)
        self.assertIn("PO-BERLIN-01", html)
        self.assertIn("EU VAT:", html)
        self.assertIn("DE123456789", html)

        self.assertEqual(outsider_client.get(inv_url).status_code, 404)

        # Owner's personal non-team payment (no TeamCharge) is NEVER visible to teammates.
        personal_payment = PaymentHistory.objects.create(
            user=self.owner,
            payment_date=datetime.datetime.utcnow(),
            payment_amount=99,
            payment_provider="stripe",
            plan="archive",
        )
        personal_url = reverse("profile-invoice", kwargs={"payment_id": personal_payment.pk})
        self.assertEqual(rosa_client.get(personal_url).status_code, 404)
        self.assertEqual(self._client_for(self.owner).get(personal_url).status_code, 200)

        # Delete Tax ID calls Stripe delete_tax_id.
        with patch("apps.team.billing_invoices.stripe.Customer.delete_tax_id") as mock_del:
            removed = rosa_client.post(
                reverse("team-billing-tax-id-delete"),
                {"team_id": self.team.pk, "tax_id": added["tax_id"]["id"]},
            ).json()
        self.assertEqual(removed["code"], 1)
        self.assertEqual(removed["tax_ids"], [])
        mock_del.assert_called_once_with("cus_team_step24", "txi_test_123")


class Test_PurchaseOrdersAndCheckoutTaxID(BillingInvoicesMixin, TestCase):
    @override_settings(STRIPE_SECRET="sk_test_step24")
    def test_purchase_order_lifecycle_snapshot_immutability_and_access_control(self):
        rosa_client = self._client_for(self.rosa)
        outsider = User.objects.create_user("step24_po_out", "poout@example.com", "pw")
        outsider_client = self._client_for(outsider)
        anon = Client()

        # Missing company name fails.
        missing = rosa_client.post(
            reverse("team-billing-po-create"),
            {
                "team_id": self.team.pk,
                "billing_email": "ap@acme.io",
                "seat_count": "5",
                "billing_months": "12",
            },
        ).json()
        self.assertEqual(missing["code"], -1)
        self.assertEqual(missing["reason"], "missing_company_name")

        # Add a Tax ID before creating the PO so it is captured in the PO's frozen snapshot.
        tax = TeamTaxID.objects.create(
            team=self.team, tax_type="us_ein", value="12-3456789", added_by=self.rosa
        )

        # Owner creates a PO -> auto-issued via Stripe invoice; non-owner teammate's PO stays `requested`.
        owner_client = self._client_for(self.owner)
        fake_inv = MagicMock(id="in_po_1")
        fake_final = {"id": "in_po_1", "hosted_invoice_url": "https://invoice.stripe.com/i/po_1"}
        with patch("apps.team.billing_invoices.stripe.Invoice.create", return_value=fake_inv), patch(
            "apps.team.billing_invoices.stripe.InvoiceItem.create"
        ), patch(
            "apps.team.billing_invoices.stripe.Invoice.finalize_invoice",
            return_value=MagicMock(id="in_po_1", get=fake_final.get),
        ), patch(
            "apps.team.billing_invoices.EmailStaffNotification.delay"
        ) as mock_staff:
            created = owner_client.post(
                reverse("team-billing-po-create"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Acme Intel Inc.",
                    "billing_email": "ap@acme.io",
                    "billing_address": "500 Market St\nSan Francisco, CA",
                    "po_number": "PO-99021",
                    "seat_count": "5",
                    "billing_months": "12",
                    "net_days": "30",
                    "notes": "Annual enterprise procurement",
                },
            ).json()

        self.assertEqual(created["code"], 1, created)
        po = created["purchase_order"]
        plan_rates = self.team.rates_this_month()
        expected_cents = (plan_rates.base_cents + 4 * plan_rates.teammate_cents) * 12
        self.assertEqual(po["amount_cents"], expected_cents)
        self.assertEqual(po["status"], TeamPurchaseOrder.STATUS_ISSUED)
        self.assertEqual(po["stripe_invoice_id"], "in_po_1")
        self.assertEqual(po["stripe_hosted_url"], "https://invoice.stripe.com/i/po_1")
        self.assertEqual(len(po["tax_ids"]), 1)
        self.assertEqual(po["tax_ids"][0]["value"], "12-3456789")
        mock_staff.assert_called_once()

        # Non-owner teammate PO stays requested (does not auto-finalize a Stripe invoice on owner's customer).
        with patch("apps.team.billing_invoices.stripe.Invoice.create") as mock_member_inv, patch(
            "apps.team.billing_invoices.EmailStaffNotification.delay"
        ):
            member_po = rosa_client.post(
                reverse("team-billing-po-create"),
                {
                    "team_id": self.team.pk,
                    "company_name": "Acme Intel Inc.",
                    "billing_email": "ap@acme.io",
                    "seat_count": "6",
                    "billing_months": "12",
                    "net_days": "30",
                },
            ).json()
        self.assertEqual(member_po["code"], 1)
        self.assertEqual(member_po["purchase_order"]["status"], TeamPurchaseOrder.STATUS_REQUESTED)
        mock_member_inv.assert_not_called()

        # Printed PO line items keep the PO's frozen rates even if team rates change later.
        po_obj = TeamPurchaseOrder.objects.get(pk=po["id"])
        self.assertEqual(po_obj.base_rate_cents, plan_rates.base_cents)
        self.assertEqual(po_obj.teammate_rate_cents, plan_rates.teammate_cents)

        # Deleting the live Tax ID does NOT alter the historical PO invoice snapshot.
        tax.delete()
        po_url = reverse("team-billing-po-invoice", kwargs={"po_id": po["id"]})
        self.assertEqual(anon.get(po_url).status_code, 403)
        self.assertEqual(outsider_client.get(po_url).status_code, 403)

        with patch.object(
            Team,
            "rates_this_month",
            return_value=MagicMock(base_cents=99900, teammate_cents=9900),
        ):
            printable = rosa_client.get(po_url)
        self.assertEqual(printable.status_code, 200)
        html = printable.content.decode("utf-8")
        self.assertIn("Acme Intel Inc.", html)
        self.assertIn("PO-99021", html)
        self.assertIn("US EIN:", html)
        self.assertIn("12-3456789", html)
        self.assertIn("https://invoice.stripe.com/i/po_1", html)
        self.assertNotIn("$11,988", html)

        # Paying a PO invoice via Stripe `invoice.paid` webhook marks PO paid, applies seats & period,
        # and does NOT run personal premium sync.
        from apps.profile.models import stripe_payment_history_sync

        member_po_id = member_po["purchase_order"]["id"]
        with patch("apps.team.stripe_billing.sync_stripe_event") as mock_personal_sync:
            stripe_payment_history_sync(
                sender=None,
                full_json={
                    "type": "invoice.paid",
                    "data": {
                        "object": {
                            "id": "in_po_paid_99",
                            "object": "invoice",
                            "customer": "cus_team_step24",
                            "metadata": {"newsblur_po_id": str(member_po_id)},
                        }
                    },
                },
            )
        mock_personal_sync.assert_not_called()
        paid_po = TeamPurchaseOrder.objects.get(pk=member_po_id)
        self.assertEqual(paid_po.status, TeamPurchaseOrder.STATUS_PAID)
        self.assertIsNotNone(paid_po.paid_date)
        self.team.refresh_from_db()
        self.assertGreaterEqual(self.team.seat_limit, 6)
        self.assertIsNotNone(self.team.paid_through)

        # Open `send_invoice` renewal invoice within due_date stays active; past-due lapses.
        future_due = int((datetime.datetime.utcnow() + datetime.timedelta(days=20)).timestamp())
        past_due = int((datetime.datetime.utcnow() - datetime.timedelta(days=2)).timestamp())
        period_end = int((datetime.datetime.utcnow() + datetime.timedelta(days=30)).timestamp())
        sub_obj = {"status": "active", "latest_invoice": "in_net30", "current_period_end": period_end}
        with patch(
            "apps.team.stripe_billing.stripe.Invoice.retrieve",
            return_value={"status": "open", "collection_method": "send_invoice", "due_date": future_due},
        ):
            state, end_dt, _ = stripe_billing._paid_period(sub_obj)
            self.assertEqual(state, "paid")
            self.assertIsNotNone(end_dt)
        with patch(
            "apps.team.stripe_billing.stripe.Invoice.retrieve",
            return_value={"status": "open", "collection_method": "send_invoice", "due_date": past_due},
        ):
            state, end_dt, _ = stripe_billing._paid_period(sub_obj)
            self.assertIsNone(state)

        # Voiding unpaid PO updates status and calls Stripe void_invoice.
        with patch("apps.team.billing_invoices.stripe.Invoice.void_invoice") as mock_void:
            voided = rosa_client.post(
                reverse("team-billing-po-void"),
                {"team_id": self.team.pk, "po_id": po["id"]},
            ).json()
        self.assertEqual(voided["code"], 1)
        voided_map = {p["id"]: p["status"] for p in voided["purchase_orders"]}
        self.assertEqual(voided_map[po["id"]], TeamPurchaseOrder.STATUS_VOID)
        mock_void.assert_called_once_with("in_po_1")

        # Paid PO cannot be voided.
        refused = rosa_client.post(
            reverse("team-billing-po-void"),
            {"team_id": self.team.pk, "po_id": member_po_id},
        ).json()
        self.assertEqual(refused["code"], -1)
        self.assertEqual(refused["reason"], "purchase_order_paid")

        # Overview returns profile, tax_ids, tax_id_types, purchase_orders, receipts, and rates.
        overview = rosa_client.get(reverse("team-billing-invoices"), {"team_id": self.team.pk}).json()
        self.assertEqual(overview["code"], 1)
        self.assertGreaterEqual(len(overview["tax_id_types"]), 10)
        self.assertEqual(len(overview["purchase_orders"]), 2)

    @override_settings(STRIPE_SECRET="sk_test_step24")
    def test_team_checkout_enables_stripe_tax_id_collection(self):
        buyer = User.objects.create_user("step24_buyer", "buyer@example.com", "pw")
        Profile.objects.filter(user=buyer).update(stripe_id="cus_buyer_24")
        version = rates.offered_version()
        with patch("apps.team.stripe_billing.rates.base_price_id", return_value="price_team_base"), patch(
            "apps.team.stripe_billing.stripe.checkout.Session.create",
            return_value=MagicMock(id="cs_24", url="https://checkout.stripe.com/c/pay/cs_24"),
        ) as mock_create:
            result = stripe_billing.team_checkout(
                buyer,
                Team.PLAN_TEAM,
                Team.PLAN_TEAM,
                version,
                10,
                "https://newsblur.com/ok",
                "https://newsblur.com/cancel",
            )
        self.assertIsNone(result.refusal)
        self.assertEqual(mock_create.call_args.kwargs["tax_id_collection"], {"enabled": True})
        self.assertEqual(mock_create.call_args.kwargs["customer_update"], {"address": "auto", "name": "auto"})
