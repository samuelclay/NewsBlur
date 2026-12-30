"""Step 24: More billing — Pay by invoice / purchase order & Tax IDs on invoices (Section 18).

Flat-team principle: every active teammate on both Premium Team and Premium Team Enterprise can edit the team's
billing profile (legal company name, billing email, address, PO number, card vs invoice mode, Net 15/30/45/60
terms), add/remove structured Tax IDs (synced to Stripe Customer Tax IDs when available), create/void purchase
order invoice requests (with staff notification and optional Stripe `send_invoice` sync), and view/print every
team receipt and PO invoice."""

import datetime
import re

import stripe
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.urls import reverse

from apps.profile.models import Profile
from apps.profile.tasks import EmailStaffNotification
from apps.team import rates
from apps.team.client_billing import CURRENCY, subscription_charges
from apps.team.models import Team, TeamActivity, TeamMember, TeamPurchaseOrder, TeamTaxID
from utils import log as logging

BILLING_METHOD_CARD = "card"
BILLING_METHOD_INVOICE = "invoice"
BILLING_METHODS = (BILLING_METHOD_CARD, BILLING_METHOD_INVOICE)
NET_DAYS_CHOICES = (15, 30, 45, 60)
BILLING_MONTHS_CHOICES = (1, 3, 6, 12)
MAX_TAX_IDS_PER_TEAM = 10
MAX_PO_PER_TEAM = 200

TAX_ID_TYPES = (
    {"type": "eu_vat", "label": "EU VAT", "placeholder": "DE123456789"},
    {"type": "gb_vat", "label": "UK VAT", "placeholder": "GB123456789"},
    {"type": "us_ein", "label": "US EIN", "placeholder": "12-3456789"},
    {"type": "ca_bn", "label": "Canada BN", "placeholder": "123456789"},
    {"type": "ca_gst_hst", "label": "Canada GST/HST", "placeholder": "123456789RT0001"},
    {"type": "au_abn", "label": "Australia ABN", "placeholder": "12345678912"},
    {"type": "jp_cn", "label": "Japan Corporate Number", "placeholder": "1234567891234"},
    {"type": "in_gst", "label": "India GST", "placeholder": "12ABCDE3456FGZH"},
    {"type": "sg_gst", "label": "Singapore GST", "placeholder": "M12345678X"},
    {"type": "ch_vat", "label": "Switzerland VAT", "placeholder": "CHE-123.456.789 MWST"},
    {"type": "br_cnpj", "label": "Brazil CNPJ", "placeholder": "01.234.456/5432-10"},
    {"type": "nz_gst", "label": "New Zealand GST", "placeholder": "123456789"},
    {"type": "no_vat", "label": "Norway VAT", "placeholder": "123456789MVA"},
    {"type": "za_vat", "label": "South Africa VAT", "placeholder": "4123456789"},
    {"type": "other", "label": "Other Tax ID", "placeholder": "Tax registration number"},
)
TAX_ID_LABELS = {item["type"]: item["label"] for item in TAX_ID_TYPES}
TAX_VALUE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-\./ ]{1,98}[A-Za-z0-9]$")


def _owner_stripe_id(team):
    if not team or not team.owner_id:
        return None
    return Profile.objects.filter(user_id=team.owner_id).values_list("stripe_id", flat=True).first()


def _stripe_ready():
    return bool(getattr(settings, "STRIPE_SECRET", None))


def _sync_profile_to_stripe(team, actor_is_owner=False):
    """Best-effort sync of legal name, billing email, PO custom field, and card/invoice collection_method
    to the owner's Stripe Customer and team subscription. Only the team owner mutates the owner's Stripe
    Customer or switches the live subscription's collection_method, so teammates editing NewsBlur billing
    details cannot redirect the owner's personal receipts or disable automatic card renewal."""
    if not actor_is_owner:
        return False
    stripe_id = _owner_stripe_id(team)
    if not stripe_id or not _stripe_ready():
        return False
    stripe.api_key = settings.STRIPE_SECRET
    synced = False
    try:
        cust_params = {}
        if team.billing_company_name:
            cust_params["name"] = team.billing_company_name
        if team.billing_email:
            cust_params["email"] = team.billing_email
        existing_fields = []
        try:
            customer = stripe.Customer.retrieve(stripe_id)
            inv_settings = (
                customer.get("invoice_settings")
                if isinstance(customer, dict)
                else getattr(customer, "invoice_settings", None)
            )
            raw_fields = (
                inv_settings.get("custom_fields")
                if isinstance(inv_settings, dict)
                else getattr(inv_settings, "custom_fields", None)
            )
            existing_fields = [
                {"name": f["name"], "value": f["value"]}
                for f in (raw_fields or [])
                if isinstance(f, dict) and f.get("name") and f.get("name") != "PO Number"
            ]
        except Exception:
            existing_fields = []
        custom_fields = list(existing_fields)
        if team.billing_po_number:
            custom_fields.append({"name": "PO Number", "value": team.billing_po_number[:30]})
        cust_params["invoice_settings"] = {"custom_fields": custom_fields[:4] or ""}
        stripe.Customer.modify(stripe_id, **cust_params)
        synced = True
    except Exception as exc:
        logging.debug(" ---> Team %s Stripe customer billing profile sync skipped: %s" % (team.pk, exc))

    sub_id = (team.billing_reference or "").strip()
    if team.billing_provider == Team.PROVIDER_STRIPE and sub_id.startswith("sub_"):
        try:
            method = team.billing_method or BILLING_METHOD_CARD
            if method == BILLING_METHOD_INVOICE:
                net_days = int(team.billing_net_days or 30)
                stripe.Subscription.modify(
                    sub_id,
                    collection_method="send_invoice",
                    days_until_due=net_days,
                )
            else:
                stripe.Subscription.modify(sub_id, collection_method="charge_automatically")
            synced = True
        except Exception as exc:
            logging.debug(" ---> Team %s Stripe subscription invoice mode sync skipped: %s" % (team.pk, exc))
    return synced


def _sync_tax_id_create_stripe(team, tax_type, value):
    """Attach a Tax ID to the team owner's Stripe customer if Stripe is configured. Returns
    `(stripe_tax_id, verification_status)`."""
    if tax_type == "other":
        return "", "unverified"
    stripe_id = _owner_stripe_id(team)
    if not stripe_id or not _stripe_ready():
        return "", "unverified"
    stripe.api_key = settings.STRIPE_SECRET
    try:
        res = stripe.Customer.create_tax_id(stripe_id, type=tax_type, value=value)
        ver = (res.get("verification") or {}).get("status") or "pending"
        return str(res.get("id") or ""), str(ver)
    except Exception as exc:
        logging.debug(" ---> Team %s Stripe Tax ID sync skipped (%s): %s" % (team.pk, tax_type, exc))
        return "", "unverified"


def _sync_tax_id_delete_stripe(team, stripe_tax_id):
    if not stripe_tax_id or not _stripe_ready():
        return
    stripe_id = _owner_stripe_id(team)
    if not stripe_id:
        return
    stripe.api_key = settings.STRIPE_SECRET
    try:
        stripe.Customer.delete_tax_id(stripe_id, stripe_tax_id)
    except Exception as exc:
        logging.debug(" ---> Team %s Stripe Tax ID delete skipped: %s" % (team.pk, exc))


def serialize_billing_profile(team):
    sub_id = (team.billing_reference or "").strip()
    return {
        "company_name": team.billing_company_name or "",
        "billing_email": team.billing_email or (team.owner.email if team.owner else "") or "",
        "billing_address": team.billing_address or "",
        "po_number": team.billing_po_number or "",
        "billing_method": team.billing_method or BILLING_METHOD_CARD,
        "net_days": int(team.billing_net_days or 30),
        "notes": team.billing_notes or "",
        "can_edit": team.status == Team.STATUS_ACTIVE,
        "has_stripe_subscription": bool(
            team.billing_provider == Team.PROVIDER_STRIPE and sub_id.startswith("sub_")
        ),
        "net_days_choices": list(NET_DAYS_CHOICES),
        "billing_months_choices": list(BILLING_MONTHS_CHOICES),
    }


def serialize_tax_id(row):
    return {
        "id": row.pk,
        "tax_type": row.tax_type,
        "label": TAX_ID_LABELS.get(row.tax_type, row.tax_type),
        "value": row.value,
        "verification_status": row.verification_status or "unverified",
        "stripe_synced": bool(row.stripe_tax_id),
        "created_at": int(row.created_date.timestamp()) if row.created_date else None,
    }


def serialize_purchase_order(po):
    return {
        "id": po.pk,
        "invoice_number": po.invoice_number,
        "po_number": po.po_number or "",
        "status": po.status,
        "amount_cents": int(po.amount_cents or 0),
        "currency": po.currency or CURRENCY,
        "seat_count": int(po.seat_count or 1),
        "billing_months": int(po.billing_months or 1),
        "net_days": int(po.net_days or 30),
        "due_date": po.due_date.isoformat() if po.due_date else None,
        "period_start": po.period_start.isoformat() if po.period_start else None,
        "period_end": po.period_end.isoformat() if po.period_end else None,
        "company_name": po.company_name or "",
        "billing_email": po.billing_email or "",
        "billing_address": po.billing_address or "",
        "tax_ids": list(po.tax_ids_snapshot or []),
        "notes": po.notes or "",
        "stripe_invoice_id": po.stripe_invoice_id or "",
        "stripe_hosted_url": po.stripe_hosted_url or "",
        "printable_url": "%s?team_id=%s"
        % (reverse("team-billing-po-invoice", kwargs={"po_id": po.pk}), po.team_id),
        "created_by": po.created_by.username if po.created_by else None,
        "created_at": int(po.created_date.timestamp()) if po.created_date else None,
        "paid_at": int(po.paid_date.timestamp()) if po.paid_date else None,
    }


def list_team_receipts(team):
    """List past Stripe TeamCharge receipts for this team, accessible to every active teammate."""
    sub_id = (team.billing_reference or "").strip()
    if not sub_id:
        return []
    charges = subscription_charges(sub_id)[:50]
    rows = []
    for ch in charges:
        p = ch.payment
        rows.append(
            {
                "payment_id": p.pk,
                "invoice_number": "NB-%08d" % p.pk,
                "date": int(p.payment_date.timestamp()) if p.payment_date else None,
                "charged_cents": int(ch.charged_cents or 0),
                "refunded": bool(p.refunded),
                "printable_url": reverse("profile-invoice", kwargs={"payment_id": p.pk}),
            }
        )
    return rows


def list_tax_ids(team):
    return [
        serialize_tax_id(r) for r in TeamTaxID.objects.filter(team_id=team.pk).order_by("created_date", "pk")
    ]


def list_purchase_orders(team):
    return [
        serialize_purchase_order(po)
        for po in TeamPurchaseOrder.objects.filter(team_id=team.pk)
        .select_related("created_by")
        .order_by("-created_date", "-pk")[:50]
    ]


def estimate_po_amount_cents(team, seat_count, billing_months):
    """Calculate the estimated invoice amount in cents using the team's active rate version."""
    plan_rates = team.rates_this_month()
    seats = max(1, int(seat_count or 1))
    months_n = max(1, int(billing_months or 1))
    monthly_cents = plan_rates.base_cents + max(0, seats - 1) * plan_rates.teammate_cents
    return monthly_cents * months_n, plan_rates


def get_billing_invoices_overview(member):
    team = member.team
    plan_rates = team.rates_this_month()
    active_seats = TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).count()
    return {
        "profile": serialize_billing_profile(team),
        "tax_ids": list_tax_ids(team),
        "tax_id_types": list(TAX_ID_TYPES),
        "purchase_orders": list_purchase_orders(team),
        "receipts": list_team_receipts(team),
        "rates": {
            "plan": team.plan,
            "base_cents": plan_rates.base_cents,
            "teammate_cents": plan_rates.teammate_cents,
            "currency": CURRENCY,
            "active_seats": max(1, active_seats),
            "seat_limit": team.seat_limit,
        },
    }


def save_billing_profile(member, payload):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, False, "team_inactive"

    company_name = " ".join((payload.get("company_name") or "").split())[:200]
    billing_email = (payload.get("billing_email") or "").strip()[:254]
    if billing_email:
        try:
            validate_email(billing_email)
        except ValidationError:
            return None, False, "invalid_email"
    billing_address = (payload.get("billing_address") or "").strip()[:1000]
    po_number = " ".join((payload.get("po_number") or "").split())[:80]
    notes = (payload.get("notes") or "").strip()[:1000]

    method = (payload.get("billing_method") or BILLING_METHOD_CARD).strip().lower()
    if method not in BILLING_METHODS:
        return None, False, "invalid_billing_profile"

    try:
        net_days = int(payload.get("net_days") or 30)
    except (TypeError, ValueError):
        return None, False, "invalid_billing_profile"
    if net_days not in NET_DAYS_CHOICES:
        return None, False, "invalid_billing_profile"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, False, "team_inactive"
        actor_is_owner = team.owner_id == member.user_id
        current_method = team.billing_method or BILLING_METHOD_CARD
        if not actor_is_owner and method != current_method:
            return None, False, "owner_only"
        old_email = team.billing_email or ""
        team.billing_company_name = company_name or None
        team.billing_email = billing_email or None
        team.billing_address = billing_address or None
        team.billing_po_number = po_number or None
        team.billing_method = method
        team.billing_net_days = net_days
        team.billing_notes = notes or None
        team.save(
            update_fields=[
                "billing_company_name",
                "billing_email",
                "billing_address",
                "billing_po_number",
                "billing_method",
                "billing_net_days",
                "billing_notes",
            ]
        )
        activity_details = {
            "method": method,
            "po_number": po_number,
            "net_days": net_days,
        }
        if (billing_email or "") != old_email:
            activity_details["old_email"] = old_email
            activity_details["new_email"] = billing_email or ""
        TeamActivity.log(
            team,
            member.user,
            "billing_profile_changed",
            **activity_details,
        )

    member.team = team
    stripe_synced = _sync_profile_to_stripe(team, actor_is_owner=actor_is_owner)
    return serialize_billing_profile(team), stripe_synced, None


def add_tax_id(member, tax_type, raw_value):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"
    t_type = (tax_type or "").strip().lower()
    if t_type not in TAX_ID_LABELS:
        return None, "invalid_tax_id"
    value = " ".join((raw_value or "").split()).upper()[:100]
    if not value or not TAX_VALUE_RE.match(value):
        return None, "invalid_tax_id"

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        if TeamTaxID.objects.filter(team_id=team.pk).count() >= MAX_TAX_IDS_PER_TEAM:
            return None, "too_many_tax_ids"
        if TeamTaxID.objects.filter(team_id=team.pk, tax_type=t_type, value__iexact=value).exists():
            return None, "duplicate_tax_id"
        row = TeamTaxID.objects.create(
            team=team,
            tax_type=t_type,
            value=value,
            added_by=member.user,
        )
        TeamActivity.log(
            team,
            member.user,
            "tax_id_added",
            tax_type=t_type,
            label=TAX_ID_LABELS[t_type],
            value=value,
        )

    stripe_id, status = _sync_tax_id_create_stripe(team, t_type, value)
    if stripe_id or status != "unverified":
        TeamTaxID.objects.filter(pk=row.pk).update(stripe_tax_id=stripe_id, verification_status=status)
        row.stripe_tax_id = stripe_id
        row.verification_status = status

    return serialize_tax_id(row), None


def delete_tax_id(member, tax_id_pk):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        row = TeamTaxID.objects.filter(team_id=team.pk, pk=tax_id_pk).first()
        if not row:
            return "not_found"
        stripe_tax_id = row.stripe_tax_id
        t_type, value = row.tax_type, row.value
        row.delete()
        TeamActivity.log(
            team,
            member.user,
            "tax_id_removed",
            tax_type=t_type,
            label=TAX_ID_LABELS.get(t_type, t_type),
            value=value,
        )
    if stripe_tax_id:
        _sync_tax_id_delete_stripe(team, stripe_tax_id)
    return None


def _try_create_stripe_invoice(team, po):
    """Best-effort Stripe draft/open invoice creation for a PO when the team has a Stripe customer."""
    stripe_id = _owner_stripe_id(team)
    if not stripe_id or not _stripe_ready() or po.amount_cents <= 0:
        return "", "", po.status
    stripe.api_key = settings.STRIPE_SECRET
    try:
        custom_fields = []
        if po.po_number:
            custom_fields.append({"name": "PO Number", "value": po.po_number[:30]})
        inv = stripe.Invoice.create(
            customer=stripe_id,
            collection_method="send_invoice",
            days_until_due=int(po.net_days or 30),
            description="NewsBlur %s (%s months, up to %s seats)"
            % (team.get_plan_display(), po.billing_months, po.seat_count),
            custom_fields=custom_fields or None,
            metadata={"newsblur_team_id": str(team.pk), "newsblur_po_id": str(po.pk)},
        )
        stripe.InvoiceItem.create(
            customer=stripe_id,
            invoice=inv.id,
            amount=int(po.amount_cents),
            currency=po.currency or CURRENCY,
            description="NewsBlur %s — %s (%s months, %s seats)"
            % (team.get_plan_display(), po.invoice_number, po.billing_months, po.seat_count),
        )
        finalized = stripe.Invoice.finalize_invoice(inv.id)
        hosted_url = str(finalized.get("hosted_invoice_url") or "")
        return str(finalized.id), hosted_url, TeamPurchaseOrder.STATUS_ISSUED
    except Exception as exc:
        logging.debug(
            " ---> Team %s Stripe PO invoice creation fell back to NewsBlur PO: %s" % (team.pk, exc)
        )
        return "", "", po.status


def create_purchase_order(member, payload):
    if member.team.status != Team.STATUS_ACTIVE:
        return None, "team_inactive"

    po_number = " ".join((payload.get("po_number") or "").split())[:80]
    company_name = " ".join((payload.get("company_name") or member.team.billing_company_name or "").split())[
        :200
    ]
    billing_email = (
        payload.get("billing_email")
        or member.team.billing_email
        or (member.team.owner.email if member.team.owner else "")
        or ""
    ).strip()[:254]
    billing_address = (payload.get("billing_address") or member.team.billing_address or "").strip()[:1000]
    notes = (payload.get("notes") or member.team.billing_notes or "").strip()[:1000]

    if not company_name:
        return None, "missing_company_name"
    if not billing_email:
        return None, "invalid_email"
    try:
        validate_email(billing_email)
    except ValidationError:
        return None, "invalid_email"

    try:
        seat_count = int(payload.get("seat_count") or member.team.seat_limit or 1)
        billing_months = int(payload.get("billing_months") or 12)
        net_days = int(payload.get("net_days") or member.team.billing_net_days or 30)
    except (TypeError, ValueError):
        return None, "invalid_purchase_order"

    if seat_count < 1 or seat_count > Team.SEAT_LIMIT_COLUMN_MAX:
        return None, "invalid_purchase_order"
    if billing_months not in BILLING_MONTHS_CHOICES or net_days not in NET_DAYS_CHOICES:
        return None, "invalid_purchase_order"

    today = datetime.date.today()
    due_date = today + datetime.timedelta(days=net_days)
    period_start = today
    period_end = today + datetime.timedelta(days=30 * billing_months)

    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        if team.status != Team.STATUS_ACTIVE:
            return None, "team_inactive"
        if TeamPurchaseOrder.objects.filter(team_id=team.pk).count() >= MAX_PO_PER_TEAM:
            return None, "too_many_purchase_orders"

        amount_cents, plan_rates = estimate_po_amount_cents(team, seat_count, billing_months)
        seq = TeamPurchaseOrder.objects.filter(team_id=team.pk).count() + 1
        invoice_number = "NB-PO-%d-%04d" % (team.pk, seq)
        while TeamPurchaseOrder.objects.filter(invoice_number=invoice_number).exists():
            seq += 1
            invoice_number = "NB-PO-%d-%04d" % (team.pk, seq)

        tax_snapshot = [
            {
                "tax_type": t.tax_type,
                "label": TAX_ID_LABELS.get(t.tax_type, t.tax_type),
                "value": t.value,
            }
            for t in TeamTaxID.objects.filter(team_id=team.pk).order_by("created_date", "pk")
        ]

        po = TeamPurchaseOrder.objects.create(
            team=team,
            invoice_number=invoice_number,
            po_number=po_number or (team.billing_po_number or ""),
            status=TeamPurchaseOrder.STATUS_REQUESTED,
            amount_cents=amount_cents,
            base_rate_cents=plan_rates.base_cents,
            teammate_rate_cents=plan_rates.teammate_cents,
            currency=CURRENCY,
            seat_count=seat_count,
            billing_months=billing_months,
            net_days=net_days,
            due_date=due_date,
            period_start=period_start,
            period_end=period_end,
            company_name=company_name,
            billing_email=billing_email,
            billing_address=billing_address,
            tax_ids_snapshot=tax_snapshot,
            notes=notes,
            created_by=member.user,
        )
        # Also persist company details on the team if blank so future invoices carry them.
        updates = []
        if not team.billing_company_name and company_name:
            team.billing_company_name = company_name
            updates.append("billing_company_name")
        if not team.billing_email and billing_email:
            team.billing_email = billing_email
            updates.append("billing_email")
        if not team.billing_address and billing_address:
            team.billing_address = billing_address
            updates.append("billing_address")
        if po.po_number and not team.billing_po_number:
            team.billing_po_number = po.po_number
            updates.append("billing_po_number")
        if updates:
            team.save(update_fields=updates)

        TeamActivity.log(
            team,
            member.user,
            "purchase_order_created",
            invoice_number=po.invoice_number,
            po_number=po.po_number,
            amount_cents=po.amount_cents,
        )

    # billing_invoices.py: only the team owner auto-issues live Stripe invoices on the owner's customer;
    # teammate PO requests remain in `requested` state for the owner or staff to issue.
    if team.owner_id == member.user_id:
        stripe_inv_id, hosted_url, new_status = _try_create_stripe_invoice(team, po)
        if stripe_inv_id:
            TeamPurchaseOrder.objects.filter(pk=po.pk).update(
                stripe_invoice_id=stripe_inv_id,
                stripe_hosted_url=hosted_url,
                status=new_status,
            )
            po.stripe_invoice_id = stripe_inv_id
            po.stripe_hosted_url = hosted_url
            po.status = new_status

    try:
        EmailStaffNotification.delay(
            subject="Team PO Invoice %s — %s ($%s)"
            % (po.invoice_number, team.name, rates.dollars(po.amount_cents)),
            body=(
                "Team: %s (id %s, plan %s)\n"
                "Requested by: %s\n"
                "Company: %s\n"
                "Billing email: %s\n"
                "PO Number: %s\n"
                "Terms: Net %s (due %s)\n"
                "Seats: %s x %s months = $%s\n"
                "Stripe Invoice: %s\n"
                % (
                    team.name,
                    team.pk,
                    team.plan,
                    member.user.username,
                    po.company_name,
                    po.billing_email,
                    po.po_number or "(none)",
                    po.net_days,
                    po.due_date,
                    po.seat_count,
                    po.billing_months,
                    rates.dollars(po.amount_cents),
                    po.stripe_invoice_id or "(manual)",
                )
            ),
        )
    except Exception as exc:
        logging.debug(" ---> Staff notification for PO %s skipped: %s" % (po.invoice_number, exc))

    return serialize_purchase_order(po), None


def void_purchase_order(member, po_id):
    if member.team.status != Team.STATUS_ACTIVE:
        return "team_inactive"
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=member.team_id)
        po = TeamPurchaseOrder.objects.filter(team_id=team.pk, pk=po_id).first()
        if not po:
            return "not_found"
        if po.status == TeamPurchaseOrder.STATUS_PAID:
            return "purchase_order_paid"
        if po.status == TeamPurchaseOrder.STATUS_VOID:
            return None
        stripe_inv_id = po.stripe_invoice_id
        po.status = TeamPurchaseOrder.STATUS_VOID
        po.save(update_fields=["status", "updated_date"])
        TeamActivity.log(
            team,
            member.user,
            "purchase_order_voided",
            invoice_number=po.invoice_number,
            po_number=po.po_number,
        )
    if stripe_inv_id and _stripe_ready():
        stripe.api_key = settings.STRIPE_SECRET
        try:
            stripe.Invoice.void_invoice(stripe_inv_id)
        except Exception as exc:
            logging.debug(" ---> Stripe void_invoice %s skipped: %s" % (stripe_inv_id, exc))
    return None


def handle_po_invoice_paid(invoice):
    """Apply a paid Stripe PO invoice (`metadata.newsblur_po_id`) to its TeamPurchaseOrder and Team.

    Returns True when the invoice carried `newsblur_po_id` (so callers skip personal premium sync),
    False for unrelated invoices."""
    metadata = (
        invoice.get("metadata") if isinstance(invoice, dict) else getattr(invoice, "metadata", None)
    ) or {}
    po_id_raw = (
        metadata.get("newsblur_po_id")
        if isinstance(metadata, dict)
        else getattr(metadata, "newsblur_po_id", None)
    )
    if not po_id_raw:
        return False
    try:
        po_id = int(po_id_raw)
    except (TypeError, ValueError):
        return True

    from apps.team.grants import activate_team

    now = datetime.datetime.utcnow()
    with transaction.atomic():
        po = TeamPurchaseOrder.objects.select_for_update().select_related("team").filter(pk=po_id).first()
        if not po or po.status in (TeamPurchaseOrder.STATUS_PAID, TeamPurchaseOrder.STATUS_VOID):
            return True
        team = Team.objects.select_for_update().get(pk=po.team_id)
        po.status = TeamPurchaseOrder.STATUS_PAID
        po.paid_date = now
        inv_id = invoice.get("id") if isinstance(invoice, dict) else getattr(invoice, "id", "")
        if inv_id and not po.stripe_invoice_id:
            po.stripe_invoice_id = str(inv_id)
        po.save(update_fields=["status", "paid_date", "stripe_invoice_id", "updated_date"])

        update_fields = ["last_payment_date"]
        team.last_payment_date = now
        if po.seat_count and po.seat_count > (team.seat_limit or 0):
            team.seat_limit = po.seat_count
            update_fields.append("seat_limit")
        if po.period_end:
            new_paid_through = datetime.datetime.combine(po.period_end, datetime.time(23, 59, 59))
            if not team.paid_through or new_paid_through > team.paid_through:
                team.paid_through = new_paid_through
                update_fields.append("paid_through")
        team.save(update_fields=update_fields)
        if team.status != Team.STATUS_ACTIVE:
            activate_team(team)
        TeamActivity.log(
            team,
            None,
            "purchase_order_paid",
            invoice_number=po.invoice_number,
            po_number=po.po_number,
            amount_cents=po.amount_cents,
            seat_count=po.seat_count,
        )
    return True


def team_for_invoice_payment(payment, viewer):
    """Return the Team associated with a PaymentHistory row if `viewer` is authorized to view it.

    Non-staff teammates only gain access when a `TeamCharge` explicitly links this payment to the team's
    subscription, so teammates can never read the owner's personal Premium/Archive/Pro receipts."""
    from apps.team.models import TeamCharge

    team_charge = TeamCharge.objects.filter(payment=payment).first()
    team = None
    if team_charge and team_charge.subscription_id:
        team = Team.objects.filter(billing_reference=team_charge.subscription_id).first()
    if team and (
        viewer.is_staff
        or payment.user_id == viewer.pk
        or TeamMember.objects.filter(
            team_id=team.pk, user_id=viewer.pk, status=TeamMember.STATUS_ACTIVE
        ).exists()
    ):
        return team
    # billing_invoices.py: owner/staff fallback only — never grant a teammate access without TeamCharge.
    if viewer.is_staff or payment.user_id == viewer.pk:
        return Team.objects.filter(owner_id=payment.user_id).first()
    return None
