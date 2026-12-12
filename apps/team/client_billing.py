"""What the web, iOS and Android read of team billing, so that no client holds a price, a rate, a limit or a sentence
the server can say: the rates both team plans are sold at now (rates_canonical, in every account's profile and on the
reader's page), a team's billing as its owner sees it in the team dialog (owner_billing, GET /team/), what taking a team
over costs (transfer_terms), an owner's next invoice (next_invoice_terms, /profile/payment_history), and why a team
purchase was refused (purchase_refusal), each sentence in the reader's language.

Money is whole cents with its currency, never a formatted price, except inside a whole sentence. Every time is a Unix
time in seconds, which a client shows in the reader's own zone. A month is named on the UTC calendar team billing runs on
(apps/team/months.py), as "YYYY-MM", and is never moved into the reader's zone: November's bill is November's wherever
they live."""

import datetime

import pytz
from django.contrib.sites.models import Site
from django.urls import reverse
from django.utils import dateformat, formats
from django.utils.http import urlencode
from django.utils.translation import gettext, gettext_lazy, ngettext

from apps.team import months, rates
from apps.team.models import Team, TeamBillingMonth, TeamCharge, TeamMonthlyReader
from apps.team.month_bill import span_bill
from apps.team.stripe_billing import MONTH_TURNING, TEAM_PLANS
from utils.story_functions import uses_english_dates

# client_billing.py: the currency of every team price. Stripe bills team plans in US dollars alone.
CURRENCY = "usd"

# client_billing.py: why a team plan's checkout or switch sent the reader back (apps/profile/views.py
# _team_purchase_refused), in the words the reader's page shows them (purchase_refusal). The reasons come from
# apps/team/stripe_billing.py team_purchase_refusal, team_checkout and switch_team_plan.
PURCHASE_MESSAGES = {
    "on_team": gettext_lazy(
        "You can only be on one team at a time, so leave your current team before you start one."
    ),
    "team_comped": gettext_lazy(
        "This team's plan is free, so accept the request to take it over instead of buying it."
    ),
    "team_billed_elsewhere": gettext_lazy("Your team's plan is free, so there's nothing to buy."),
    "agree_to_rates": gettext_lazy("Agree to the team plan's rates as they are now, then try again."),
    "choose_size": gettext_lazy(
        "Choose your team's maximum size, the most people who may be on it with you included, then try again."
    ),
    "seat_limit_below_seats": gettext_lazy(
        "The team has more teammates than that. Choose a larger maximum size, or remove some first."
    ),
    "confirm_size": gettext_lazy(
        "Taking a team over keeps its maximum size, so confirm the size it has now, then try again."
    ),
    "month_turning": gettext_lazy(
        "Every team's month turns over at midnight UTC on the 1st, so no team plan can be bought in the half hour "
        "before it. Try again in a few minutes."
    ),
    "prices_unavailable": gettext_lazy("Team plans can't be bought right now. Try again in a little while."),
    "rates_changed": gettext_lazy(
        "Your team's rates changed after this page showed them, so nothing was switched. Look them over again, then "
        "confirm the switch."
    ),
    "card_declined": gettext_lazy(
        "Your card was declined, so your team stays on the plan it has. Update your card, then try again."
    ),
}


def unix(moment):
    """A time stored as the project stores every time (apps/team/months.py as_datetime) as whole Unix seconds, or None."""
    return int(months.as_unix(moment)) if moment else None


def _utc(unix_time):
    return datetime.datetime.fromtimestamp(unix_time, months.UTC)


def month_label(unix_time):
    """The month on the UTC calendar that holds unix_time, as "YYYY-MM"."""
    return _utc(unix_time).strftime("%Y-%m")


def _month_name(unix_time):
    """The UTC month that holds unix_time, named in the reader's language."""
    moment = _utc(unix_time)
    return dateformat.format(datetime.date(moment.year, moment.month, 1), "F")


def _day_name(unix_time):
    """The UTC day that holds unix_time, written in the reader's language, as emails write a date."""
    moment = _utc(unix_time)
    day = datetime.date(moment.year, moment.month, moment.day)
    if uses_english_dates():
        return dateformat.format(day, "F j, Y")
    return formats.date_format(day, "DATE_FORMAT", use_l10n=True)


def _time_for(profile, unix_time):
    """unix_time as a time of day in the reader's own zone (Profile.timezone), in their language."""
    moment = _utc(unix_time).astimezone(pytz.timezone(str(getattr(profile, "timezone", None) or "UTC")))
    if uses_english_dates():
        return moment.strftime("%I:%M%p").lstrip("0").lower()
    return formats.time_format(moment, use_l10n=True)


def _rates_sentence(plan_rates):
    return gettext(
        "It's $%(base)s a month, plus $%(teammate)s for each other teammate who reads a story that month."
    ) % {"base": rates.dollars(plan_rates.base_cents), "teammate": rates.dollars(plan_rates.teammate_cents)}


def rates_canonical(rate_version):
    """Both team plans' rates at a rate version (apps/team/rates.py), with the version a checkout agrees to
    (agreed_rate_version), and for each plan its base and teammate rate in cents and the sentence that says them.
    """
    data = {"version": rate_version.version, "currency": CURRENCY}
    for plan in TEAM_PLANS:
        plan_rates = rate_version.of(plan)
        data[plan] = {
            "base_cents": plan_rates.base_cents,
            "teammate_cents": plan_rates.teammate_cents,
            "message": _rates_sentence(plan_rates),
        }
    return data


def offered_rates_canonical():
    """The rates a team is sold at now (apps/team/rates.py offered_rates), for every account: the upgrade dialog's team
    cards, the apps' line that team plans are bought on the web, and the version a checkout posts. With them, the largest
    maximum team size a checkout takes (max_seat_limit, Team.chosen_seat_limit), so the start step refuses a larger one
    before it asks Stripe."""
    data = rates_canonical(rates.offered_rates())
    data["max_seat_limit"] = Team.SEAT_LIMIT_COLUMN_MAX
    return data


def team_plans_url(owns_active_team):
    """The web address where team plans are bought and managed: the Billing tab of the team dialog for the owner of an
    active team, and the "For teams" row of the upgrade dialog for everyone else, an owner whose team lapsed included,
    who renews it there (media/js/newsblur/views/feed_list_view.js load_url_next_param)."""
    if owns_active_team:
        query = {"next": "team", "team_tab": "billing"}
    else:
        query = {"next": "premium", "plan": "teams"}
    return "https://%s%s?%s" % (Site.objects.get_current().domain, reverse("index"), urlencode(query))


def transfer_terms(team):
    """What the teammate asked to take the team over pays from the day they pay for it (Team.transfer_rates): its plan's
    base and teammate rate at the rates offered now, the rate version and the maximum team size their checkout must
    post, as Stripe Checkout refuses any other size (apps/team/stripe_billing.py team_checkout, "confirm_size"), and a
    sentence saying so. A comp costs nothing and takes no checkout."""
    if team.is_comped:
        return {
            "currency": CURRENCY,
            "base_cents": 0,
            "teammate_cents": 0,
            "rate_version": None,
            "seat_limit": team.seat_limit,
            "message": gettext("The team's plan is free, so there's nothing to pay."),
        }
    plan_rates = team.transfer_rates()
    size = ngettext(
        "The team keeps its maximum size of %(count)s person.",
        "The team keeps its maximum size of %(count)s people.",
        team.seat_limit,
    ) % {"count": team.seat_limit}
    return {
        "currency": CURRENCY,
        "base_cents": plan_rates.base_cents,
        "teammate_cents": plan_rates.teammate_cents,
        "rate_version": rates.offered_version(),
        "seat_limit": team.seat_limit,
        "message": "%s %s" % (_rates_sentence(plan_rates), size),
    }


def _current_span(team, now):
    """The span of this month the owner's subscription paid for and still bills (TeamBillingMonth), or None: for a comp,
    a lapsed team, and on a 1st before the month's renewal is recorded."""
    moment = months.as_datetime(now)
    return (
        TeamBillingMonth.objects.filter(
            team_id=team.pk,
            payer_id=team.owner_id,
            status=TeamBillingMonth.STATUS_OPEN,
            span_start__lte=moment,
            span_end__gt=moment,
        )
        .order_by("-span_start")
        .first()
    )


def _first_reads(team_id, start, end, payer_id):
    """Each teammate other than payer_id who read in the span keyed from start to end, stored times, with their first
    read, in the order they first read (TeamMonthlyReader)."""
    first_reads = {}
    for reader in (
        TeamMonthlyReader.objects.filter(team_id=team_id, span_start__gte=start, span_start__lt=end)
        .exclude(user_id=payer_id)
        .order_by("first_read_date", "user_id")
    ):
        first_reads.setdefault(reader.user_id, reader)
    return list(first_reads.values())


def so_far(team, now):
    """The teammates who read so far in the part of this month the owner pays for, each with what they cost if they
    hold their seat to the month's end, the cents those come to, and the cents the 1st's bill rounds that down to, as the
    month's bill computes them for the same span (apps/team/month_bill.py span_bill): ([teammate], cents, rounded cents,
    span). A comp's teammates cost nothing, and nobody is billed for a month nothing paid for yet."""
    month, next_month = months.month_start(now), months.next_month_start(now)
    if team.is_comped:
        readers = _first_reads(
            team.pk, months.as_datetime(month), months.as_datetime(next_month), team.owner_id
        )
        return [_teammate(reader, 0) for reader in readers], 0, 0, None
    span = _current_span(team, now)
    if not span:
        return [], 0, 0, None
    bill = span_bill(span)
    cents = {share["user_id"]: share["cents"] for share in bill.shares}
    readers = _first_reads(team.pk, span.span_start, span.span_end, span.payer_id)
    teammates = [_teammate(reader, cents.get(reader.user_id, 0)) for reader in readers]
    return teammates, sum(cents.values()), bill.total_cents, span


def _teammate(reader, cents):
    return {
        "user_id": reader.user_id,
        "username": reader.username,
        "first_read_date": unix(reader.first_read_date),
        "cents": cents,
    }


def _so_far_message(team, teammates, rounded_cents, span):
    count = len(teammates)
    if team.is_comped:
        if not count:
            return gettext("So far this month, no teammate has read a story.")
        return ngettext(
            "So far this month, %(count)s teammate has read a story.",
            "So far this month, %(count)s teammates have read a story.",
            count,
        ) % {"count": count}
    if not span:
        return None
    if not count:
        return gettext("So far this month, no teammate has read a story.")
    if not rounded_cents:
        # client_billing.py: who read is the list, never the cents, which the 1st's bill rounds down to nothing below a
        # dollar.
        return ngettext(
            "So far this month, %(count)s teammate has read a story: less than a dollar if they stay on the team until "
            "the month ends, so nothing is billed for them.",
            "So far this month, %(count)s teammates have read a story: less than a dollar if they stay on the team "
            "until the month ends, so nothing is billed for them.",
            count,
        ) % {"count": count}
    return ngettext(
        "So far this month, %(count)s teammate has read a story: $%(amount)s if they stay on the team until the month "
        "ends.",
        "So far this month, %(count)s teammates have read a story: $%(amount)s if they stay on the team until the "
        "month ends.",
        count,
    ) % {"count": count, "amount": rates.dollars(rounded_cents)}


def _most_a_month_message(team):
    if team.is_comped:
        return None
    return ngettext(
        "At its maximum size of %(count)s person, the team costs at most $%(amount)s a month.",
        "At its maximum size of %(count)s people, the team costs at most $%(amount)s a month.",
        team.seat_limit,
    ) % {"count": team.seat_limit, "amount": rates.dollars(team.most_a_month_cents())}


def subscription_charges(subscription_id):
    """The charges of one Stripe subscription (apps/team/payments.py), newest first, with their payment rows, found
    through the index on their subscription (TeamCharge)."""
    return (
        TeamCharge.objects.filter(subscription_id=subscription_id)
        .select_related("payment")
        .order_by("-payment__payment_date", "-pk")
    )


def _last_payment(team):
    """The newest charge of the subscription that bills the team, or None."""
    if team.is_comped or not team.billing_reference:
        return None
    charge = subscription_charges(team.billing_reference).first()
    if not charge:
        return None
    return {
        "payment_id": charge.payment_id,
        "date": unix(charge.payment.payment_date),
        "cents": charge.charged_cents,
    }


# client_billing.py: what last month's bill came to, as the owner's Billing tab says it (last_month).
LAST_MONTH_OPEN = "open"
LAST_MONTH_BILLED = "billed"
LAST_MONTH_BILLED_NOTHING = "billed_nothing"


def last_month(team, now):
    """The bill for last month's teammates that the owner pays, from the newest span of last month their subscription
    paid for (TeamBillingMonth), or None. status is "open" while the 1st's bill hasn't added it yet, "billed" once it was
    put on a bill, "billed_nothing" when its teammates came to less than a dollar or there were none, "failed" when
    Stripe never billed it and staff settle it (apps/team/month_bill.py), and "waived" when the month's payment was taken
    back. teammates_cents is what the month's teammates came to, and billed_cents what was put on a bill for them: none
    for a failed or waived month, which was not charged."""
    month = months.month_start(now)
    previous = months.month_start(month - 1)
    span = (
        TeamBillingMonth.objects.filter(
            team_id=team.pk,
            payer_id=team.owner_id,
            span_start__gte=months.as_datetime(previous),
            span_start__lt=months.as_datetime(month),
        )
        .order_by("-span_start")
        .first()
    )
    if not span:
        return None
    if span.status in (TeamBillingMonth.STATUS_BILLED, TeamBillingMonth.STATUS_FAILED):
        teammates, cents = span.teammates or 0, span.teammates_cents or 0
    else:
        bill = span_bill(span)
        teammates, cents = len(bill.shares), bill.total_cents
    status = span.status
    if status == TeamBillingMonth.STATUS_BILLED and not cents:
        status = LAST_MONTH_BILLED_NOTHING
    return {
        "month": month_label(previous),
        "span_start": unix(span.span_start),
        "span_end": unix(span.span_end),
        "status": status,
        "teammates": teammates,
        "teammates_cents": cents,
        "billed_cents": cents if status == LAST_MONTH_BILLED else 0,
        "billed_date": unix(span.billed_date) if status == LAST_MONTH_BILLED else None,
        "message": _last_month_message(status, teammates, cents, _month_name(previous)),
    }


def _last_month_message(status, count, cents, month):
    values = {"count": count, "amount": rates.dollars(cents), "month": month}
    if status == TeamBillingMonth.STATUS_WAIVED:
        return gettext("Nothing was charged for the teammates who read a story in %(month)s.") % values
    if status == TeamBillingMonth.STATUS_FAILED:
        return (
            ngettext(
                "In %(month)s, %(count)s teammate read a story, which came to $%(amount)s. It wasn't charged, and NewsBlur "
                "will settle it with you.",
                "In %(month)s, %(count)s teammates read a story, which came to $%(amount)s. It wasn't charged, and "
                "NewsBlur will settle it with you.",
                count,
            )
            % values
        )
    if not count:
        return gettext("No teammate read a story in %(month)s, so nothing is billed for teammates.") % values
    if not cents:
        return (
            gettext(
                "In %(month)s, the teammates who read a story came to less than a dollar, so nothing is billed for "
                "them."
            )
            % values
        )
    if status == LAST_MONTH_OPEN:
        return (
            ngettext(
                "In %(month)s, %(count)s teammate read a story, and $%(amount)s for them is being billed now.",
                "In %(month)s, %(count)s teammates read a story, and $%(amount)s for them is being billed now.",
                count,
            )
            % values
        )
    return (
        ngettext(
            "In %(month)s, %(count)s teammate read a story, and $%(amount)s was billed for them.",
            "In %(month)s, %(count)s teammates read a story, and $%(amount)s was billed for them.",
            count,
        )
        % values
    )


def next_rates(team, now):
    """The newer rates the team's owner was told of by email (apps/team/rate_changes.py), while the month they start
    from is still to come, or None: both plans' rates at the new version, the team's own plan's, the first month they
    apply to and a sentence saying so."""
    if not (team.rate_notice_version and team.rate_notice_date and team.rate_change_month):
        return None
    from_month = unix(team.rate_change_month)
    if from_month <= months.month_start(now):
        return None
    rate_version = rates.RATE_VERSIONS[team.rate_notice_version]
    plan_rates = rate_version.of(team.plan)
    data = rates_canonical(rate_version)
    data.update(
        from_month=from_month,
        month=month_label(from_month),
        base_cents=plan_rates.base_cents,
        teammate_cents=plan_rates.teammate_cents,
        message=gettext(
            "From %(date)s, your team's plan costs $%(base)s a month, plus $%(teammate)s for each other teammate who "
            "reads a story that month."
        )
        % {
            "date": _day_name(from_month),
            "base": rates.dollars(plan_rates.base_cents),
            "teammate": rates.dollars(plan_rates.teammate_cents),
        },
    )
    return data


def _agreed(team):
    agreement = team.rate_agreement
    if not agreement:
        return None
    return {
        "username": agreement.username,
        "date": unix(agreement.agreed_date),
        "plan": agreement.plan,
        "rate_version": agreement.rate_version,
        "seat_limit": agreement.seat_limit,
    }


def owner_billing(team):
    """The team's billing as only its owner sees it in the team dialog's Billing tab (Team.canonical): who bills it, this
    UTC month and the part of it the owner pays for, the period paid through and the newest payment, a switch to a plan
    of the owner's own waiting for the month's end, the rates of both plans in force this month and as sold now, the
    owner's own plan's base and teammate rate (nothing for a comp), the most a month can cost at the team's maximum
    size, who read so far with what each costs if they stay to the month's end, last month's bill, who agreed to the
    rates and when, and newer rates coming."""
    now = months.now_unix()
    month = months.month_start(now)
    comped = team.is_comped
    in_force = rates.rates_in_force(team, month)
    plan_rates = in_force.of(team.plan)
    teammates, cents, rounded_cents, span = so_far(team, now)
    return {
        "currency": CURRENCY,
        "provider": team.billing_provider,
        "comped": comped,
        "month": month_label(month),
        "month_start": month,
        "month_end": months.next_month_start(now),
        "billed_since": unix(team.billed_since),
        "span_start": unix(span.span_start) if span else None,
        "paid_through": unix(team.paid_through),
        "last_payment": _last_payment(team),
        "pending_plan": team.pending_plan,
        "rates": rates_canonical(in_force),
        "offered_rates": offered_rates_canonical(),
        "base_cents": 0 if comped else plan_rates.base_cents,
        "teammate_cents": 0 if comped else plan_rates.teammate_cents,
        "most_a_month_cents": team.most_a_month_cents(),
        "most_a_month_message": _most_a_month_message(team),
        "active_teammates": teammates,
        "teammates_so_far_cents": cents,
        "teammates_so_far_rounded_cents": rounded_cents,
        "so_far_message": _so_far_message(team, teammates, rounded_cents, span),
        "last_month": last_month(team, now),
        "agreed": _agreed(team),
        "next_rates": None if comped else next_rates(team, now),
    }


def next_invoice_terms(user):
    """What the owner of an active team Stripe bills is told of their next invoice (apps/profile/views.py
    payment_history), or None: the team's base for next month at the rates in force then, unless a switch to a plan of
    their own waits for the month's end, and the teammates read so far this month, rounded down as the 1st's bill rounds
    them, which is an estimate until the month ends."""
    team = Team.objects.filter(
        owner=user, status=Team.STATUS_ACTIVE, billing_provider=Team.PROVIDER_STRIPE
    ).first()
    if not team:
        return None
    now = months.now_unix()
    next_month = months.next_month_start(now)
    teammates, _, teammates_cents, _ = so_far(team, now)
    base_cents = None
    if team.pending_plan is None or team.pending_plan in TEAM_PLANS:
        plan = team.pending_plan or team.plan
        base_cents = rates.rates_in_force(team, next_month).of(plan).base_cents
    values = {
        "base": rates.dollars(base_cents or 0),
        "teammates": rates.dollars(teammates_cents),
        "count": len(teammates),
        "month": _month_name(now),
        "next_month": _month_name(next_month),
    }
    return {
        "currency": CURRENCY,
        "team_plan": team.plan,
        "team_base_cents": base_cents,
        "team_teammates_so_far_cents": teammates_cents,
        "team_teammates_estimate": True,
        "message": _next_invoice_message(base_cents, len(teammates), teammates_cents, values),
    }


def _next_invoice_message(base_cents, count, teammates_cents, values):
    """next_invoice_terms' sentence. Who has read so far is the list of them, never the cents: teammates who read but
    come to less than a dollar, which the 1st's bill rounds down to nothing, are said to have read, and only an empty list
    says nobody has."""
    if teammates_cents:
        if base_cents is None:
            return (
                gettext(
                    "Your next bill adds about $%(teammates)s for your team's teammates who read a story in %(month)s "
                    "so far. That part is an estimate until %(month)s ends."
                )
                % values
            )
        return (
            gettext(
                "Your team's next bill is its $%(base)s base for %(next_month)s, plus about $%(teammates)s for the "
                "teammates who read a story in %(month)s so far. That part is an estimate until %(month)s ends."
            )
            % values
        )
    if count:
        if base_cents is None:
            return (
                ngettext(
                    "%(count)s teammate has read a story in %(month)s so far, which comes to less than a dollar, so your "
                    "next bill adds nothing for them yet.",
                    "%(count)s teammates have read a story in %(month)s so far, which comes to less than a dollar, so your "
                    "next bill adds nothing for them yet.",
                    count,
                )
                % values
            )
        return (
            ngettext(
                "Your team's next bill is its $%(base)s base for %(next_month)s. %(count)s teammate has read a story in "
                "%(month)s so far, which comes to less than a dollar, so nothing is added for them yet.",
                "Your team's next bill is its $%(base)s base for %(next_month)s. %(count)s teammates have read a story in "
                "%(month)s so far, which comes to less than a dollar, so nothing is added for them yet.",
                count,
            )
            % values
        )
    if base_cents is None:
        return (
            gettext(
                "No teammate has read a story in %(month)s so far, so your next bill adds nothing for them yet."
            )
            % values
        )
    return (
        gettext(
            "Your team's next bill is its $%(base)s base for %(next_month)s. Teammates who read a story in "
            "%(month)s are added to it, and none have so far."
        )
        % values
    )


def month_turning(profile):
    """The next half hour before a 1st in which no team checkout opens (apps/team/stripe_billing.py MONTH_TURNING), as
    Unix times from and until, with the sentence the buy button shows during it, for the reader's page."""
    now = months.now_unix()
    until = months.next_month_start(now)
    return {
        "from": until - MONTH_TURNING,
        "until": until,
        "message": _month_turning_message(profile, until),
    }


def _month_turning_message(profile, retry_at):
    if not profile or not retry_at:
        return str(PURCHASE_MESSAGES["month_turning"])
    return gettext(
        "Every team's month turns over at midnight UTC on the 1st, so no team plan can be bought in the half hour "
        "before it. Try again after %(time)s."
    ) % {"time": _time_for(profile, retry_at)}


def purchase_refusal(reason, retry_at, profile):
    """Why a team plan's checkout or switch sent the reader back, as the reader's page tells them
    (templates/base.html, apps/profile/views.py _team_purchase_refused), or None for a reason the server never gives:
    the reason, the sentence to show, and for "month_turning" the Unix time to try again from, said in the reader's own
    zone."""
    if reason not in PURCHASE_MESSAGES:
        return None
    if reason == "month_turning":
        retry_at = _retry_at(retry_at)
        message = _month_turning_message(profile, retry_at)
    else:
        retry_at = None
        message = str(PURCHASE_MESSAGES[reason])
    return {"reason": reason, "message": message, "retry_at": retry_at}


def _retry_at(value):
    """The time to try a team checkout again, from the page's address (apps/profile/views.py _team_purchase_refused),
    kept only when it is one the server gives: the 1st at 00:00 UTC the month turns to, or has just turned to, by team
    billing's clock. Any other value, text, a number below zero or far out of range, gives the next 1st, so nothing but a
    time the server worked out reaches a date function."""
    now = months.now_unix()
    next_1st = months.next_month_start(now)
    try:
        value = int(value)
    except (TypeError, ValueError):
        return next_1st
    return value if value in (months.month_start(now), next_1st) else next_1st
