"""The payment rows of the Stripe charges that pay for a team, and the receipt of one. Every Stripe event runs
Profile.setup_premium_history, which hands each charge it lists to record_team_charge here first. A charge whose invoice
has a line at a team plan's price, or a line for a span's teammates (apps/team/month_bill.py), is a team's: it gets one
payment row of its own, found again by the charge's id, so two charges on one day are two rows however the sync
dedupes the rest by day, and revenue, a sum of those rows, counts each once. The row records what Stripe charged, in
whole dollars, and the plan and period the invoice names: a base line's plan and the end of the period it paid for, so a
renewal, which also carries the month before's teammates, pays for the month its base began; and for an invoice of a
month's teammates alone, the plan their line was priced at and the end of the span it billed, which had ended before it
was charged, so such a charge pays for no time of any plan whatever its amount (Profile.premium_expire_from_payments).
The invoice's lines are kept in cents (apps/team/models.py TeamCharge) for the receipt (team_receipt), whose lines add
up to the charge.

When a plan of the account's own that Stripe bills ends with its unused part credited to the account's Stripe balance,
which pays toward the team's next invoices (apps/team/renewals.py), its payment row keeps its amount, collected once,
and ends its period where the plan ended (own_plan_turned_to_credit), once Stripe gives its invoices, which the hourly
TeamProGrants tries until it does (apps/team/models.py TeamOwnPlanCredit); the team invoices that credit pays are
recorded as Stripe charged them, for what was left or not at all when nothing was."""

import datetime

import stripe
from django.db import IntegrityError, transaction

from apps.profile.models import PaymentHistory, Profile
from apps.team import months, rates
from apps.team.models import Team, TeamBillingMonth, TeamCharge, TeamOwnPlanCredit
from apps.team.month_bill import SPAN_METADATA, invoice_subscription
from utils import log as logging

TEAM_PLANS = (Team.PLAN_TEAM, Team.PLAN_TEAM_ENTERPRISE)
# payments.py: how far back the invoices of a plan that ended with credit are read for the charges that paid for time
# after it ended: a yearly plan's, and a day more.
CREDIT_LOOKBACK = 366 * 24 * 60 * 60


def charge_invoice(charge):
    """The invoice a Stripe charge paid, as Charge.list(expand=["data.invoice"]) gives it, or read from Stripe when only
    its id came with the charge. None for a charge of no invoice or one Stripe can't read now."""
    invoice = charge.get("invoice")
    if isinstance(invoice, str):
        try:
            return stripe.Invoice.retrieve(invoice)
        except stripe.error.StripeError as e:
            logging.debug(
                " ---> Couldn't read Stripe invoice %s of charge %s: %s" % (invoice, charge.get("id"), e)
            )
            return None
    return invoice or None


def all_invoice_lines(invoice):
    """Every line of a Stripe invoice. An invoice comes with the first page of its lines, and while Stripe says more
    follow, the pages after it are read by the invoice's id (Invoice.list_lines). Errors from Stripe reach the caller,
    so a charge is never named from part of its invoice."""
    page = invoice.get("lines") or {}
    lines = list(page.get("data") or [])
    while page.get("has_more") is True and lines:
        page = stripe.Invoice.list_lines(invoice.get("id"), limit=100, starting_after=lines[-1].get("id"))
        lines.extend(page.get("data") or [])
    return lines


def invoice_lines(invoice, stripe_lines=None):
    """Each line of a Stripe invoice, all its pages (all_invoice_lines), or stripe_lines when the caller read them
    already, as TeamCharge keeps them: kind "teammates" for a span's line, which names its span and the plan its
    teammates were priced at; "plan" for a line at a plan's price (_price_plan), a credit for a plan left below zero;
    and "other" for any other, with Stripe's description. Errors from Stripe reach the caller."""
    lines = []
    for line in all_invoice_lines(invoice) if stripe_lines is None else stripe_lines:
        metadata = line.get("metadata") or {}
        period = line.get("period") or {}
        span = _span_key(metadata)
        if span:
            # payments.py: every span's line names its plan (apps/team/month_bill.py _add_item).
            kind, plan = "teammates", metadata.get("newsblur_plan") or Team.PLAN_TEAM
        else:
            plan = _price_plan(line.get("price"))
            kind = "plan" if plan else "other"
        lines.append(
            {
                "kind": kind,
                "plan": plan,
                "cents": int(line.get("amount") or 0),
                "start": period.get("start"),
                "end": period.get("end"),
                "span": span,
                "description": None if plan else line.get("description"),
            }
        )
    return lines


def _price_plan(price):
    """The plan a line's price is for: a team plan's by its lookup key, the team plans' archived flat prices included
    (apps/team/rates.py paid_lookup_key_plan), or one of an account's own (Profile.stripe_price_plan)."""
    if not price:
        return None
    if not isinstance(price, str):
        team_plan = rates.paid_lookup_key_plan(price.get("lookup_key"))
        if team_plan:
            return team_plan
    return Profile.stripe_price_plan(price)


def is_team_invoice(invoice, lines):
    """Whether an invoice charged anything of a team's: a team plan's price, or a span's teammates, on their own invoice
    or with the first month of a plan the team switched down to."""
    if _span_key(invoice.get("metadata") or {}):
        return True
    return any(line["kind"] == "teammates" or line["plan"] in TEAM_PLANS for line in lines)


def _span_key(metadata):
    """The span an invoice or a line of one bills, by the key its metadata names (apps/team/month_bill.py span_key),
    which Stripe keeps as a string, or None."""
    key = metadata.get(SPAN_METADATA)
    return key if isinstance(key, str) and key else None


def plan_and_period(lines):
    """(plan, end of the period paid for) of a team charge's lines. The base line's: the first line at a plan's price
    that charges, never a teammates line, whose period is the month before. For the teammates alone, the plan they
    were priced at and the end of their span. (None, None) when the lines name neither."""
    for line in lines:
        if line["kind"] == "plan" and line["cents"] > 0 and line["end"]:
            return line["plan"], datetime.datetime.fromtimestamp(line["end"])
    for line in lines:
        if line["kind"] == "teammates" and line["end"]:
            return line["plan"], datetime.datetime.fromtimestamp(line["end"])
    return None, None


def record_team_charge(user, charge, stripe_lines=None):
    """The payment row of a Stripe charge the account made, when it paid for anything of a team's (is_team_invoice),
    found by the charge's id, or a row the sync wrote for it before it recorded charges by id, at the same moment with
    none. It holds what Stripe charged in whole dollars, which a balance paid part of is less than the invoice's lines,
    whether it was refunded in full or disputed, and the plan and period its invoice names (plan_and_period). A team's
    charge always names a team plan or the owner's own plan, never none, so nothing reads it by its amount, and when its
    lines name no period it pays for none. Its invoice's lines, every page of them, are kept beside it (TeamCharge).
    Two notices of one charge at once write one row: each looks for the row only once it holds the account's profile
    row lock (_lock_payment_rows), so the second finds the row the first wrote, and TeamCharge's one record per charge
    stands behind that. Returns True for a team's charge, for the caller to leave out of the rows it dedupes by day, and
    False for any other. A charge whose invoice's later pages Stripe won't give now is left for the next sync, and True
    is returned for it too, so it is never recorded from part of its invoice as a plan of the account's own. A caller
    that read every line of the invoice already passes them as stripe_lines, and nothing more is read from Stripe. A
    charge staff refunded the unused share of has how much of it was refunded kept up to date (TeamCharge.refunded_cents).
    """
    invoice = charge_invoice(charge)
    if not invoice:
        return False
    try:
        lines = invoice_lines(invoice, stripe_lines)
    except stripe.error.StripeError as e:
        logging.user(user, "~FRCouldn't read every line of the invoice of charge %s: %s" % (charge["id"], e))
        return True
    if not is_team_invoice(invoice, lines):
        return False
    plan, period_end = plan_and_period(lines)
    paid_at = datetime.datetime.fromtimestamp(charge["created"])
    fields = dict(
        # payments.py: a row of $0 is a gift (Profile.premium_expire_from_payments), and Stripe charges no less than
        # 50 cents, so a charge is a dollar at the least.
        payment_amount=max(1, int(round(charge["amount"] / 100.0))),
        plan=plan or Team.PLAN_TEAM,
        period_end=period_end or paid_at,
        # payments.py: a disputed charge is taken back as a refunded one is (apps/team/billing.py end_team_now).
        refunded=True if charge.get("refunded") or charge.get("disputed") is True else None,
    )
    # payments.py: a charge staff refunded the unused share of keeps how much of it was refunded for its receipt
    # (apps/team/stripe_billing.py refund_unused_share), which grows when more of it is refunded later, as in Stripe's
    # dashboard, and never shrinks for a sync that read the charge before a refund.
    refunded_cents = charge.get("amount_refunded") or 0
    TeamCharge.objects.filter(charge_id=charge["id"], refunded_cents__lt=refunded_cents).update(
        refunded_cents=refunded_cents
    )
    if _recorded_as(charge["id"], fields["refunded"]):
        return True
    try:
        with transaction.atomic():
            _lock_payment_rows(user)
            if _recorded_as(charge["id"], fields["refunded"]):
                return True
            row = _charge_row(user, charge["id"], paid_at)
            if row:
                PaymentHistory.objects.filter(pk=row.pk).update(payment_identifier=charge["id"], **fields)
            else:
                row = PaymentHistory.objects.create(
                    user=user,
                    payment_date=paid_at,
                    payment_provider="stripe",
                    payment_identifier=charge["id"],
                    **fields,
                )
            TeamCharge.objects.update_or_create(
                charge_id=charge["id"],
                defaults=dict(
                    payment=row,
                    invoice_id=invoice.get("id"),
                    subscription_id=invoice_subscription(invoice),
                    charged_cents=charge["amount"],
                    lines=lines,
                ),
            )
    except IntegrityError:
        # payments.py: another notice of the same charge recorded it first.
        logging.user(user, "~FMTeam charge %s already recorded" % charge["id"])
    return True


def _recorded_as(charge_id, refunded):
    """Whether the charge is recorded already as it is now: a charge recorded changes only by being refunded or
    disputed. A row once refunded stays so, since a refund is never taken back, and staff refunding the unused share
    of a team's charge mark its row refunded while Stripe shows the charge refunded only in part
    (apps/team/stripe_billing.py refund_unused_share)."""
    recorded = TeamCharge.objects.filter(charge_id=charge_id).select_related("payment").first()
    return bool(recorded) and (recorded.payment.refunded is True or recorded.payment.refunded == refunded)


def _lock_payment_rows(user):
    """Called inside a transaction before a Stripe charge's row is looked for: the account's profile row is locked,
    which every writer here of a row that names a charge takes first, so two notices of one charge look for its row
    one after the other, and the second finds what the first wrote once it commits. The profile comes after a team row
    in the lock order, which the history sync may already hold (apps/team/billing.py record_team_payment)."""
    list(Profile.objects.select_for_update().filter(user_id=user.pk).values_list("pk", flat=True))


def _charge_row(user, charge_id, paid_at):
    """The payment row of a Stripe charge: the one that names it, or else one the sync wrote for it at the moment it was
    paid before it named charges, when none at that moment names another."""
    rows = PaymentHistory.objects.filter(user=user, payment_provider="stripe", payment_amount__gt=0)
    return (
        rows.filter(payment_identifier=charge_id).first()
        or rows.filter(payment_identifier=None, payment_date=paid_at).first()
    )


def own_plan_turned_to_credit(user, subscription_id, at):
    """A plan of the account's own that Stripe billed through subscription_id ended at at, a Unix time, and Stripe
    credited the unused part of its period to the account's balance, which pays toward the team's next invoices
    (apps/team/renewals.py stop_renewals_made_before). Each payment row of a charge of that subscription that paid for
    time after at keeps its amount, which Stripe collected once and revenue counts once, now names the charge and its
    plan, and ends its period at at, so it pays for no time after it (Profile.premium_expire_from_payments). The
    account's premium_expire, which only ever moves forward, comes back to where its payments and its team's paid
    period leave it (_bring_premium_expire_back). Returns True once the rows are right, and False, with the rows as
    they were, when Stripe won't give every invoice and line now (settle_own_plan_credit tries again). Running it again
    once it is done changes nothing."""
    ended = datetime.datetime.fromtimestamp(at)
    try:
        paid = []
        for invoice in stripe.Invoice.list(
            subscription=subscription_id,
            status="paid",
            created={"gte": int(at) - CREDIT_LOOKBACK},
            expand=["data.charge"],
            limit=100,
        ).auto_paging_iter():
            charge = invoice.get("charge")
            if isinstance(charge, dict) and charge.get("amount"):
                paid.append((charge, [line for line in invoice_lines(invoice) if line["kind"] == "plan"]))
    except stripe.error.StripeError as e:
        logging.user(
            user, "~FRCouldn't read the invoices of %s, ended with credit: %s" % (subscription_id, e)
        )
        return False
    for charge, plan_lines in paid:
        paid_for = [line for line in plan_lines if line["cents"] > 0]
        if not paid_for or max(line["end"] or 0 for line in paid_for) <= at:
            continue
        paid_at = datetime.datetime.fromtimestamp(charge["created"])
        fields = dict(payment_identifier=charge["id"], plan=paid_for[0]["plan"], period_end=ended)
        with transaction.atomic():
            _lock_payment_rows(user)
            row = _charge_row(user, charge["id"], paid_at)
            if row:
                PaymentHistory.objects.filter(pk=row.pk).update(**fields)
            else:
                PaymentHistory.objects.create(
                    user=user,
                    payment_date=paid_at,
                    payment_amount=max(1, int(round(charge["amount"] / 100.0))),
                    payment_provider="stripe",
                    refunded=True if charge.get("refunded") or charge.get("disputed") is True else None,
                    **fields,
                )
    logging.user(user, "~FCOwn plan %s ended with its unused part as credit" % subscription_id)
    _bring_premium_expire_back(user)
    return True


def settle_own_plan_credit(credit):
    """Ends the payment rows of a plan of the owner's own that ended as credit (apps/team/models.py TeamOwnPlanCredit)
    where it ended (own_plan_turned_to_credit), and marks the work settled only once they are right, so a read Stripe
    refuses is tried again by the next hourly run, and a run after it is settled does nothing. Returns whether it is
    settled."""
    if credit.settled_date:
        return True
    if not own_plan_turned_to_credit(credit.user, credit.subscription_id, months.as_unix(credit.ended_date)):
        return False
    TeamOwnPlanCredit.objects.filter(pk=credit.pk, settled_date=None).update(
        settled_date=datetime.datetime.now()
    )
    return True


def settle_own_plan_credits_left():
    """The hourly TeamProGrants (apps/team/tasks.py): every plan of an owner's own that ended as credit whose payment
    rows a read Stripe refused left as they were is settled now (settle_own_plan_credit)."""
    for credit in TeamOwnPlanCredit.objects.filter(settled_date=None).select_related("user"):
        settle_own_plan_credit(credit)


def _bring_premium_expire_back(user):
    """The account's premium_expire, once a plan of its own ended with credit, moves back to the later of what its
    payments pay for and the end of its team's paid period, so the plan's year no longer carries it past the team's
    end. A $0 payment row, a gift or a referral credit, may stand behind a later date no payment shows, so it is left
    as it is then."""
    profile = Profile.objects.get(user=user)
    if profile.premium_expire is None:
        return
    paid_through, given, _ = Profile.premium_expire_from_payments(PaymentHistory.objects.filter(user=user))
    if given:
        return
    team = Team.objects.filter(owner=user).first()
    ends = [end for end in (paid_through, team.paid_through if team else None) if end]
    if ends and profile.premium_expire > max(ends):
        Profile.objects.filter(pk=profile.pk, premium_expire=profile.premium_expire).update(
            premium_expire=max(ends)
        )


def team_receipt(team_charge):
    """The lines of a team charge's receipt (apps/profile/views.py invoice), each with its cents, which add up to what
    Stripe charged: a base line for the month it paid for, from the purchase for a first part month, with the credit
    for a plan left on a switch between the team plans; a plan of the owner's own; a span's teammates, each with the
    dates they held a seat in its month and their cents, and the rounding down to whole dollars as a line of its own
    when it isn't nothing (apps/team/month_bill.py span_bill); the account's Stripe balance, which paid part of it or
    brought forward a charge too small to make; and any other line Stripe had. A renewal also shows the month before's
    teammates as not charged when their span was failed or waived. Each line is a dict with kind, cents and amount, and
    what its kind shows."""
    items = []
    for line in team_charge.lines:
        if line["kind"] == "teammates":
            items.extend(_teammates_lines(line))
        elif line["kind"] == "plan":
            kind = "plan"
            if line["plan"] in TEAM_PLANS:
                kind = "base" if line["cents"] >= 0 else "unused"
            items.append(
                _line(
                    kind,
                    line["cents"],
                    plan=line["plan"],
                    month=_utc(months.month_start(line["start"])) if line["start"] else None,
                    start=_utc(line["start"]) if line["start"] else None,
                    last_day=_utc(line["end"] - 1) if line["end"] else None,
                )
            )
        else:
            items.append(_line("other", line["cents"], description=line["description"]))
    items.extend(_not_charged_lines(team_charge))
    balance = team_charge.balance_cents
    if balance:
        items.append(_line("credit" if balance < 0 else "brought_forward", balance))
    return items


def _teammates_lines(line):
    """A span's teammates: a heading for their month, then each teammate with the dates they held a seat and their cents,
    then the rounding down to whole dollars, all from the span's record (TeamBillingMonth.shares), when they add up to
    the line Stripe charged, and otherwise the line alone."""
    month = _utc(months.month_start(line["start"])) if line["start"] else None
    span = _span_of(line)
    shares = (span.shares or []) if span else []
    rounding = sum(share["cents"] for share in shares) - line["cents"]
    if not shares or not 0 <= rounding < 100:
        return [_line("teammates_total", line["cents"], month=month)]
    items = [_line("teammates", None, month=month)]
    for share in shares:
        items.append(
            _line(
                "teammate",
                share["cents"],
                username=share["username"],
                held=[(_utc(start), _utc(end - 1)) for start, end in share["held"]],
            )
        )
    if rounding:
        items.append(_line("rounding", -rounding))
    return items


def _span_of(line):
    """The span a teammates line billed, by its key's team and start (apps/team/month_bill.py span_key)."""
    team_id, start = line["span"].rsplit("-", 2)[-2:]
    if not team_id.isdigit() or not start.isdigit():
        return None
    return TeamBillingMonth.objects.filter(
        team_id=int(team_id), span_start=months.as_datetime(int(start))
    ).first()


def _not_charged_lines(team_charge):
    """On a renewal's receipt, the spans of the month before whose teammates weren't charged on it or anywhere, as their
    span was failed, for staff to settle, or waived."""
    starts = [
        line["start"]
        for line in team_charge.lines
        if line["kind"] == "plan" and line["plan"] in TEAM_PLANS and line["cents"] > 0 and line["start"]
    ]
    if not team_charge.subscription_id or not starts or months.month_start(starts[0]) != starts[0]:
        return []
    spans = TeamBillingMonth.objects.filter(
        billing_reference=team_charge.subscription_id,
        span_end=months.as_datetime(starts[0]),
        status__in=(TeamBillingMonth.STATUS_FAILED, TeamBillingMonth.STATUS_WAIVED),
    ).order_by("span_start")
    return [
        _line("not_charged", None, month=_utc(months.month_start(months.as_unix(span.span_start))))
        for span in spans
    ]


def _line(kind, cents, **shown):
    return dict(shown, kind=kind, cents=cents, amount=None if cents is None else receipt_amount(cents))


def receipt_amount(cents):
    """Cents as a receipt shows them: "$49.00", or "-$0.20" taken off."""
    return ("-$%.2f" if cents < 0 else "$%.2f") % (abs(cents) / 100.0)


def _utc(unix_time):
    """A Unix time as a date on the UTC calendar, which a team's months are, for the receipt to write."""
    return datetime.datetime.fromtimestamp(unix_time, months.UTC).replace(tzinfo=None)
