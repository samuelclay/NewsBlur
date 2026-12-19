"""The month's bill for a team's active teammates. A team's Stripe subscription charges its base on the 1st of every
calendar month in UTC (apps/team/stripe_billing.py), and each span of a month it paid for (apps/team/models.py
TeamBillingMonth) is billed once its time has ended, at the 1st or at a hand over: every teammate other than the span's
payer who read a story in it (TeamMonthlyReader) pays the teammate rate for the share of the whole calendar month they
held a seat in it (TeamSeatStint), each share kept to the cent and the span's total rounded down to whole dollars
(span_bill).

The total is one Stripe invoice item. On the 1st it goes on the renewal invoice Stripe opens as a draft and charges about
an hour later with the new month's base: Stripe's invoice.created queues BillTeamMonth five minutes on (apps/team/tasks.py),
so every read recorded before midnight has committed. Where no draft will carry it, it goes on an invoice of its own,
charged to the payer's card: for a subscription that ended on the 1st, for the old owner's span on a hand over, and for
any span the hourly backstop finds still open (bill_spans_left_open). A span is billed once: its row is locked and billed
only while it is open, the item and its own invoice carry a Stripe idempotency key and metadata that name the span
(span_key), and an item already carrying the key, made by a try whose record was lost, is adopted instead of adding
another. No item is ever made without the invoice it goes on, since Stripe would add one to the customer's next invoice,
a month late."""

import contextlib
import datetime
from typing import NamedTuple

import stripe
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils.dates import MONTHS
from django.utils.translation import ngettext

from apps.profile.models import Profile
from apps.profile.tasks import EmailStaffNotification
from apps.team import months, rates
from apps.team.models import TeamBillingMonth, TeamMonthlyReader, TeamSeatStint
from apps.team.tasks import BillTeamMonth
from utils import log as logging
from utils.languages import account_translation

# month_bill.py: the metadata key that names the span an invoice item, or an invoice of its own, bills.
SPAN_METADATA = "newsblur_team_span"
# month_bill.py: how long after Stripe opens a renewal draft its teammates are added, so every read recorded before the
# month ended has committed. Stripe charges a draft about an hour after opening it.
BILL_AFTER = 5 * 60
# month_bill.py: how long after a span ends the hourly backstop bills it if it is still open, by when its renewal draft
# has been charged with or without it.
BACKSTOP_AFTER = 2 * 60 * 60
# month_bill.py: how long after a span ends Stripe may go on refusing to bill it before it is failed, tried no more,
# and staff are told: past the 24 hours Stripe keeps an idempotency key, which can hold a span's item back that long,
# and past an outage of Stripe's, while the month is still recent enough for staff to settle with the owner. Time, not
# a count of tries, so an hour the backstop didn't run takes nothing from the span.
GIVE_UP_AFTER = 3 * 24 * 60 * 60


class SpanBill(NamedTuple):
    """What a span's teammates cost (span_bill): the rate version and teammate cents of the plan the span ends on, each
    teammate's share, and the total charged, their cents summed and rounded down to whole dollars."""

    rate_version: int
    teammate_cents: int
    shares: list
    total_cents: int


def span_key(span):
    """The Stripe idempotency key of a span's invoice item, and the metadata naming the span on the item and on an
    invoice of its own: the team and the span's start, which never change."""
    return "team-teammates-%s-%s" % (span.team_id, int(months.as_unix(span.span_start)))


def span_bill(span):
    """What the span's teammates cost. Each reader of the span (TeamMonthlyReader, by its key inside the span) who is
    not its payer pays teammate_cents times the seconds they held a seat inside the span (TeamSeatStint, so a stint
    that ended, a gap between two and days the team was lapsed count for nothing) over the seconds of the whole
    calendar month, also for a first part month or a span a hand over cut short, kept to the cent with the fraction
    dropped. The rate is the teammate rate of the plan the span ends on (a switch between the team plans inside it
    changes it, apps/team/billing.py _open_span), at the rate version the span opened at, the one in force for its
    month then (apps/team/rates.py), or for a span opened before spans kept it, the one in force for its month now.
    """
    start, end = months.as_unix(span.span_start), months.as_unix(span.span_end)
    month = months.month_start(start)
    month_seconds = months.next_month_start(start) - month
    if span.rate_version:
        rate_version = rates.RATE_VERSIONS[span.rate_version]
    else:
        rate_version = rates.rates_in_force(span.team, month)
    teammate_cents = rate_version.of(span.plan).teammate_cents

    readers = {}
    for reader in (
        TeamMonthlyReader.objects.filter(
            team_id=span.team_id, span_start__gte=span.span_start, span_start__lt=span.span_end
        )
        .exclude(user_id=span.payer_id)
        .order_by("first_read_date", "user_id")
    ):
        readers.setdefault(reader.user_id, reader.username)
    held = {user_id: [] for user_id in readers}
    stints = (
        TeamSeatStint.objects.filter(
            team_id=span.team_id, user_id__in=list(readers), start_date__lt=span.span_end
        )
        .filter(Q(end_date=None) | Q(end_date__gt=span.span_start))
        .order_by("start_date")
    )
    for stint in stints:
        held_from = int(max(months.as_unix(stint.start_date), start))
        held_to = int(min(months.as_unix(stint.end_date), end) if stint.end_date else end)
        if held_to > held_from:
            held[stint.user_id].append([held_from, held_to])

    shares = []
    for user_id, username in readers.items():
        seconds = sum(held_to - held_from for held_from, held_to in held[user_id])
        shares.append(
            {
                "user_id": user_id,
                "username": username,
                "seconds": seconds,
                "held": held[user_id],
                "cents": teammate_cents * seconds // month_seconds,
            }
        )
    cents = sum(share["cents"] for share in shares)
    return SpanBill(rate_version.version, teammate_cents, shares, cents - cents % 100)


def queue_month_bill_from_event(full_json, draft):
    """Stripe's invoice.created, with draft, and customer.subscription.deleted (apps/profile/models.py). A team
    subscription's new invoice, the renewal draft on the 1st, gets its ended spans' teammates five minutes on, and a team
    subscription that ended on the 1st has its last month billed on an invoice of its own (queue_month_bill). This
    never raises, since an error answered to Stripe for invoice.created holds every invoice on the account for up to 72
    hours, and a team lapses a day after its paid month: a span this misses is billed by the hourly backstop.
    """
    try:
        event_object = full_json["data"]["object"]
        if draft:
            return queue_month_bill(invoice_subscription(event_object), event_object.get("id"))
        return queue_month_bill(event_object.get("id"))
    except Exception as e:
        # month_bill.py: whatever went wrong, Stripe hears nothing of it, and the backstop bills the span.
        logging.error(
            "~BR~FWA team's month bill wasn't queued from a Stripe event, the backstop bills it: %r" % e
        )
        return False


def queue_month_bill(subscription_id, invoice_id=None):
    """BillTeamMonth five minutes on, for a subscription that paid for a span still open, onto invoice_id, its renewal
    draft, or else an invoice of its own. Returns whether it was queued."""
    if not subscription_id:
        return False
    open_spans = TeamBillingMonth.objects.filter(
        billing_reference=subscription_id, status=TeamBillingMonth.STATUS_OPEN
    )
    if not open_spans.exists():
        return False
    BillTeamMonth.apply_async(
        kwargs=dict(subscription_id=subscription_id, invoice_id=invoice_id), countdown=BILL_AFTER
    )
    return True


def bill_spans_left_open():
    """The hourly backstop, run by TeamProGrants (apps/team/tasks.py): every span still open two hours after it ended,
    by when its renewal draft has been charged, is billed on an invoice of its own, one BillTeamMonth per subscription.
    Before adding anything each looks in Stripe for an item or an invoice of its own that already carries the span's
    key, so a span whose item Stripe made, on its draft or elsewhere, is never charged again."""
    ended_by = months.as_datetime(months.now_unix() - BACKSTOP_AFTER)
    references = (
        TeamBillingMonth.objects.filter(status=TeamBillingMonth.STATUS_OPEN, span_end__lte=ended_by)
        .values_list("billing_reference", flat=True)
        .distinct()
    )
    for reference in list(references):
        logging.debug(
            " ---> Team billing span of %s still open, billing it on an invoice of its own" % reference
        )
        BillTeamMonth.apply_async(kwargs=dict(subscription_id=reference))


def bill_ended_spans(subscription_id, invoice_id=None):
    """BillTeamMonth (apps/team/tasks.py): every span subscription_id paid for that has ended and is still open is
    billed, onto invoice_id, the renewal draft Stripe opened, while it is still a draft of that subscription, or with no
    invoice_id onto an invoice of its own charged to the payer's card. A draft Stripe has already finalized is left
    alone, and the hourly backstop bills its spans. A span Stripe errors on stays open for the backstop too, until
    GIVE_UP_AFTER from its end, when it is failed and staff are told once (_give_up). Returns the ids of the spans
    billed."""
    now = months.now_unix()
    spans = list(
        TeamBillingMonth.objects.filter(
            billing_reference=subscription_id,
            status=TeamBillingMonth.STATUS_OPEN,
            span_end__lte=months.as_datetime(now),
        )
        .order_by("span_start")
        .values_list("pk", "span_end")
    )
    if not spans:
        return []
    stripe.api_key = settings.STRIPE_SECRET
    draft = None
    if invoice_id:
        try:
            draft = stripe.Invoice.retrieve(invoice_id)
        except stripe.error.StripeError as e:
            logging.error(
                "~BR~FWCouldn't read Stripe invoice %s, the backstop bills its team: %s" % (invoice_id, e)
            )
            return []
        if draft.get("status") != "draft" or invoice_subscription(draft) != subscription_id:
            logging.debug(
                " ---> Stripe invoice %s isn't a draft of %s, so the backstop bills its team"
                % (invoice_id, subscription_id)
            )
            return []
    billed = []
    for span_id, span_end in spans:
        try:
            if _bill_span(span_id, draft, now):
                billed.append(span_id)
        except stripe.error.StripeError as e:
            if now - months.as_unix(span_end) >= GIVE_UP_AFTER:
                _give_up(span_id, e)
            else:
                logging.error(
                    "~BR~FWTeam billing span %s not billed, the backstop tries again: %s" % (span_id, e)
                )
    return billed


def _give_up(span_id, error):
    """A span Stripe has refused to bill since it ended GIVE_UP_AFTER ago, as for a customer Stripe no longer has, is
    failed under its row lock, so nothing tries it again, with what it comes to kept on it (span_bill), and staff are
    told once, now or by the hourly task (_tell_staff_span_failed)."""
    with transaction.atomic():
        span = (
            TeamBillingMonth.objects.select_for_update(of=("self",))
            .select_related("team")
            .filter(pk=span_id, status=TeamBillingMonth.STATUS_OPEN)
            .first()
        )
        if not span:
            return
        bill = span_bill(span)
        span.status = TeamBillingMonth.STATUS_FAILED
        span.rate_version = bill.rate_version
        span.teammate_cents = bill.teammate_cents
        span.teammates = len(bill.shares)
        span.teammates_cents = bill.total_cents
        span.shares = bill.shares
        span.save(
            update_fields=[
                "status",
                "rate_version",
                "teammate_cents",
                "teammates",
                "teammates_cents",
                "shares",
            ]
        )
    logging.error("~BR~FWTeam billing span %s failed, staff are told: %s" % (span_id, error))
    _tell_staff_span_failed(span_id, error)


def tell_staff_of_failed_spans():
    """Run hourly by TeamProGrants (apps/team/tasks.py): staff are told of each failed span they haven't been, as when
    the notice couldn't be queued the hour it failed (_tell_staff_span_failed)."""
    untold = TeamBillingMonth.objects.filter(status=TeamBillingMonth.STATUS_FAILED, staff_told_date=None)
    for span_id in list(untold.values_list("pk", flat=True)):
        _tell_staff_span_failed(span_id)


def _tell_staff_span_failed(span_id, error=None):
    """Staff hear of a failed span once, with the team, the payer and the amount: they bill it by hand in Stripe and set
    it billed, set it open for the backstop to try again, or waive it. Once is kept by claiming the span, a conditional
    update of its staff_told_date from empty, before the notice is queued, so of two runs at once only one sends it,
    and by undoing the claim when queueing fails, so the next hour sends it. Returns whether it was queued."""
    told_at = months.as_datetime(months.now_unix())
    claimed = TeamBillingMonth.objects.filter(
        pk=span_id, status=TeamBillingMonth.STATUS_FAILED, staff_told_date=None
    ).update(staff_told_date=told_at)
    if not claimed:
        return False
    span = TeamBillingMonth.objects.select_related("team").get(pk=span_id)
    payer = Profile.objects.filter(user_id=span.payer_id).select_related("user").first()
    payer_name = payer.user.username if payer else "account %s" % span.payer_id
    try:
        EmailStaffNotification.delay(
            event_type="team_span_not_billed",
            subject="Team teammates not billed: %s" % payer_name,
            body="Stripe has refused to bill %s teammates of %s (team %s), paid for by %s through %s, for %s to %s: "
            "$%.2f. It is tried no more (%s). Look in Stripe for an invoice item whose newsblur_team_span is %s first, "
            "since an earlier try may have made one. Then bill it in Stripe by hand and set TeamBillingMonth %s to "
            "billed, set it to open for the hourly backstop to try again, or set it to waived."
            % (
                span.teammates,
                span.team.name,
                span.team_id,
                payer_name,
                span.billing_reference,
                span.span_start,
                span.span_end,
                span.teammates_cents / 100.0,
                error or "Stripe's answer was logged when it failed",
                span_key(span),
                span.pk,
            ),
        )
    except Exception as e:
        # month_bill.py: whatever stopped the notice being queued, the span waits for the next hour to tell staff.
        TeamBillingMonth.objects.filter(pk=span_id, staff_told_date=told_at).update(staff_told_date=None)
        logging.error(
            "~BR~FWStaff not told of failed team billing span %s, the next hour tries: %r" % (span_id, e)
        )
        return False
    return True


def invoice_subscription(invoice):
    """The id of the subscription a Stripe invoice is for, or None."""
    subscription = invoice.get("subscription")
    if not subscription:
        # month_bill.py: newer Stripe API versions keep it under the invoice's parent.
        subscription = ((invoice.get("parent") or {}).get("subscription_details") or {}).get("subscription")
    return subscription.get("id") if isinstance(subscription, dict) else subscription


def _bill_span(span_id, draft, now):
    """Bills one span under its row lock, only while it is open and has ended, onto the draft or else an invoice of its
    own, which is charged once the span's record has committed. A total below a dollar adds nothing and the span is
    billed with nothing charged. Returns whether it billed the span."""
    own_invoice_id = None
    with transaction.atomic():
        # month_bill.py: the span's row alone is locked while Stripe is asked, never its team's, which every seat
        # change takes first (apps/team/billing.py end_team_now takes the team's, then the span's).
        span = (
            TeamBillingMonth.objects.select_for_update(of=("self",))
            .select_related("team")
            .filter(pk=span_id)
            .first()
        )
        if not span or span.status != TeamBillingMonth.STATUS_OPEN or months.as_unix(span.span_end) > now:
            return False
        bill = span_bill(span)
        invoice_id = item = None
        if bill.total_cents:
            key = span_key(span)
            if draft:
                invoice_id = draft.id
                item = _item_with_key(
                    stripe.InvoiceItem.list(invoice=draft.id, limit=100).auto_paging_iter(), key
                ) or _add_item(draft.get("customer"), draft.id, span, bill, key)
            else:
                invoice_id, item, own_invoice_id = _bill_on_own_invoice(span, bill, key)
        span.status = TeamBillingMonth.STATUS_BILLED
        span.rate_version = bill.rate_version
        span.teammate_cents = bill.teammate_cents
        span.teammates = len(bill.shares)
        # month_bill.py: what Stripe charges, which an item adopted from an earlier try already says.
        span.teammates_cents = item.get("amount") if item else 0
        span.shares = bill.shares
        span.stripe_invoice_id = invoice_id
        span.stripe_item_id = item.id if item else None
        span.billed_date = months.as_datetime(now)
        span.save(
            update_fields=[
                "status",
                "rate_version",
                "teammate_cents",
                "teammates",
                "teammates_cents",
                "shares",
                "stripe_invoice_id",
                "stripe_item_id",
                "billed_date",
            ]
        )
    logging.debug(
        " ---> Team %s billed %s teammates for its span from %s: %s cents on %s"
        % (span.team_id, span.teammates, span.span_start, span.teammates_cents, invoice_id)
    )
    if own_invoice_id:
        _collect(own_invoice_id)
    return True


def _bill_on_own_invoice(span, bill, key):
    """The span's teammates on an invoice of its own to the customer of the subscription that paid for the span,
    charged to that subscription's card, finalized here and paid once the span's record commits (_collect). An item
    Stripe already made for the span is adopted wherever it is, on a renewal invoice or on an invoice of its own, which
    is finalized if a try stopped before that, and an invoice of its own made by a try that stopped before its item is
    used again. Returns (the invoice id, the item, the id of the invoice of its own to collect or None)."""
    subscription = stripe.Subscription.retrieve(span.billing_reference)
    customer = subscription.get("customer")
    since = int(months.as_unix(span.span_start))
    item = _item_with_key(
        stripe.InvoiceItem.list(customer=customer, created={"gte": since}, limit=100).auto_paging_iter(), key
    )
    if item:
        invoice = stripe.Invoice.retrieve(item["invoice"]) if item.get("invoice") else None
        if not invoice or not _carries_key(invoice, key):
            return item.get("invoice"), item, None
        if invoice.get("status") == "draft":
            stripe.Invoice.finalize_invoice(invoice.id, auto_advance=True)
        return invoice.id, item, invoice.id

    invoice = next(
        (
            invoice
            for invoice in stripe.Invoice.list(
                customer=customer, created={"gte": since}, limit=100
            ).auto_paging_iter()
            if _carries_key(invoice, key) and invoice.get("status") == "draft"
        ),
        None,
    )
    if not invoice:
        params = dict(
            customer=customer,
            collection_method="charge_automatically",
            # month_bill.py: Stripe collects nothing until its item is on it and it is finalized here.
            auto_advance=False,
            pending_invoice_items_behavior="exclude",
            description=_line_description(span, len(bill.shares)),
            metadata={SPAN_METADATA: key},
        )
        card = subscription.get("default_payment_method")
        if card:
            params["default_payment_method"] = card.get("id") if isinstance(card, dict) else card
        invoice = stripe.Invoice.create(idempotency_key="%s-invoice" % key, **params)
    item = _add_item(customer, invoice.id, span, bill, key)
    stripe.Invoice.finalize_invoice(invoice.id, auto_advance=True)
    return invoice.id, item, invoice.id


def _add_item(customer, invoice_id, span, bill, key):
    """One invoice item for the span's teammates, always on invoice_id, with no names: the line says how many were
    active in the span's month, in the payer's language."""
    return stripe.InvoiceItem.create(
        customer=customer,
        invoice=invoice_id,
        amount=bill.total_cents,
        currency="usd",
        description=_line_description(span, len(bill.shares)),
        period={"start": int(months.as_unix(span.span_start)), "end": int(months.as_unix(span.span_end))},
        metadata={SPAN_METADATA: key, "newsblur_plan": span.plan},
        idempotency_key=key,
    )


def _line_description(span, teammates):
    """ "Active teammates, November: 3", in the payer's language, the month the span is in, in UTC."""
    profile = Profile.objects.filter(user_id=span.payer_id).first()
    month = datetime.datetime.fromtimestamp(months.as_unix(span.span_start), months.UTC).month
    with account_translation(profile) if profile else contextlib.nullcontext():
        return ngettext(
            "Active teammate, %(month)s: %(count)s", "Active teammates, %(month)s: %(count)s", teammates
        ) % {"month": MONTHS[month], "count": teammates}


def _item_with_key(items, key):
    return next((item for item in items if (item.get("metadata") or {}).get(SPAN_METADATA) == key), None)


def _carries_key(invoice, key):
    return (invoice.get("metadata") or {}).get(SPAN_METADATA) == key


def _collect(invoice_id):
    """Charges an invoice of a span's own now, while it is open. A card Stripe declines leaves it open for Stripe's own
    retries, as it does a renewal's."""
    try:
        if stripe.Invoice.retrieve(invoice_id).get("status") == "open":
            stripe.Invoice.pay(invoice_id)
    except stripe.error.CardError as e:
        logging.debug(" ---> Team teammates invoice %s declined, Stripe retries it: %s" % (invoice_id, e))
    except stripe.error.StripeError as e:
        logging.error(
            "~BR~FWTeam teammates invoice %s not charged now, Stripe collects it: %s" % (invoice_id, e)
        )
