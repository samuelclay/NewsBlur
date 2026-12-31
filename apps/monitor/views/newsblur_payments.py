"""Private Prometheus gauges for what NewsBlur earns, read from PaymentHistory.

Exposed at /monitor/payments for the Opus NewsBlur dashboard
(docker/grafana/dashboards/opus_newsblur_dashboard.json). Every series carries its month or day as a
label, so the charts have their full history from the first scrape. All dollars are net of refunds.
"""

import calendar
import datetime
from bisect import bisect_right
from collections import Counter, defaultdict, namedtuple
from functools import lru_cache

from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Count
from django.db.models.functions import TruncMonth
from django.http import HttpResponse
from prometheus_client import generate_latest
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.exposition import CONTENT_TYPE_LATEST

from apps.oauth.usage import metrics_authorized
from apps.profile.models import PaymentHistory, Profile
from apps.statistics.models import MStatistics

CACHE_KEY = "monitor:payments"
CACHE_SECONDS = 15 * 60

YEARLY_PLANS = {12: "premium", 24: "premium", 36: "premium", 99: "archive", 159: "archive", 299: "pro"}
MONTHLY_PRO = 29
SERVICES = (("stripe", "stripe"), ("paypal", "paypal"), ("ios", "apple"), ("android", "google"))

# A yearly payment has 30 days after its renewal date before the reader counts as lapsed.
LAPSED_AFTER = datetime.timedelta(days=395)
# A renewal can land early or late, so look for it from 300 to 425 days after the last payment.
RENEWED_BETWEEN = (datetime.timedelta(days=300), datetime.timedelta(days=425))

BAR_MONTHS = 24
RUN_RATE_MONTHS = 48
PAYER_MONTHS = 108

utcnow = datetime.datetime.utcnow

Payment = namedtuple("Payment", "payer has_account date amount provider refunded")
# One line of net revenue. A refund is its own negative entry, so entries always add up to the net.
Entry = namedtuple("Entry", "date amount plan service source")


def payments(request):
    if not metrics_authorized(request):
        return HttpResponse(status=403)

    return HttpResponse(generate_latest(PaymentsCollector()), content_type=CONTENT_TYPE_LATEST)


class PaymentsCollector:
    # Metric families belong only to this authenticated scrape, never to the shared /metrics store.
    def collect(self):
        metrics = MStatistics.get(
            CACHE_KEY, lambda: payment_metrics(utcnow()), set_default=True, expiration_sec=CACHE_SECONDS
        )
        for name, help_text, labels, samples in metrics:
            family = GaugeMetricFamily(f"newsblur_payments_{name}", help_text, labels=labels)
            for values, amount in samples:
                family.add_metric(values, amount)
            yield family


def month_label(date):
    # Called for every payment several times over, and strftime takes four times as long.
    return f"{date.year}-{date.month:02d}"


def plan_for(amount, provider):
    amount = abs(amount)
    if "archive" in provider or amount in (99, 159):
        return "archive"
    if "-pro" in provider or amount in (MONTHLY_PRO, 299):
        return "pro"
    return YEARLY_PLANS.get(amount, "prorated")


@lru_cache(maxsize=None)
def service_for(provider):
    return next((service for prefix, service in SERVICES if provider.startswith(prefix)), "other")


def load_payments():
    rows = (
        PaymentHistory.objects.exclude(payment_amount=0)
        .order_by("payment_date", "id")
        .values_list(
            "id",
            "user_id",
            "deleted_user_id",
            "payment_date",
            "payment_amount",
            "payment_provider",
            "refunded",
        )
    )
    # A payment outlives its account, so a deleted reader keeps one identity across both columns.
    return [
        Payment(user_id or deleted_id or f"payment-{pk}", bool(user_id), date, amount, provider, refunded)
        for pk, user_id, deleted_id, date, amount, provider, refunded in rows.iterator()
    ]


def net_entries(history):
    last_refund = {}
    for payment in history:
        if payment.amount < 0:
            last_refund[payment.payer] = payment.date.date()

    entries, last_paid = [], {}
    for payment in history:
        plan = plan_for(payment.amount, payment.provider)
        service = service_for(payment.provider)
        if payment.amount < 0:
            entries.append(Entry(payment.date, payment.amount, plan, service, "refund"))
            continue
        previous = last_paid.get(payment.payer)
        if previous is None:
            source = "new"
        elif previous < payment.date - LAPSED_AFTER:
            source = "returning"
        else:
            source = "renewal"
        last_paid[payment.payer] = payment.date
        entries.append(Entry(payment.date, payment.amount, plan, service, source))
        # Some refunds only flag the payment. Others also have a negative row, which is already counted.
        has_refund_row = last_refund.get(payment.payer, datetime.date.min) >= payment.date.date()
        if payment.refunded and not has_refund_row:
            entries.append(Entry(payment.date, -payment.amount, plan, service, "refund"))
    return entries


class Ledger:
    """Net revenue between any two moments, from a running total."""

    def __init__(self, entries):
        self.dates = [entry.date for entry in entries]
        self.totals = [0]
        for entry in entries:
            self.totals.append(self.totals[-1] + entry.amount)

    def between(self, start, end):
        """Dollars after start, up to and including end."""
        return self.totals[bisect_right(self.dates, end)] - self.totals[bisect_right(self.dates, start)]


def payment_metrics(now):
    history = load_payments()
    entries = net_entries(history)
    ledger = Ledger(entries)
    trailing_year = ledger.between(now - relativedelta(years=1), now)
    return (
        monthly_revenue(entries, now)
        + revenue_to_date(entries, ledger, now)
        + daily_revenue(entries, now)
        + trailing_revenue(history, ledger, entries, now)
        + payer_changes(history, now)
        + [run_rate(history, now), renewal_rate(history, now)]
        + renewals_due(history, now)
        + [signups(now)]
        + yearly_costs(trailing_year)
    )


def samples_from(totals):
    return [[list(labels), amount] for labels, amount in sorted(totals.items())]


def months_ago(now, count):
    """The same day and time in each of the last count months, oldest first."""
    return [now - relativedelta(months=i) for i in range(count - 1, -1, -1)]


def monthly_revenue(entries, now):
    start = datetime.datetime(now.year, now.month, 1) - relativedelta(months=BAR_MONTHS - 1)
    plans, services, sources = Counter(), Counter(), Counter()
    for entry in entries:
        if start <= entry.date <= now:
            month = month_label(entry.date)
            plans[month, entry.plan] += entry.amount
            services[month, entry.service] += entry.amount
            sources[month, entry.source] += entry.amount

    totals = Counter()
    for (month, _), amount in plans.items():
        totals[month] += amount
    year_on_year = {}
    for month in months_ago(datetime.datetime(now.year, now.month, 1), 12):
        year_on_year[month_label(month), "this_year"] = totals[month_label(month)]
        year_on_year[month_label(month), "last_year"] = totals[month_label(month - relativedelta(years=1))]
    return [
        ["plan_dollars", "Net revenue each month by plan", ["month", "plan"], samples_from(plans)],
        [
            "service_dollars",
            "Net revenue each month by payment service",
            ["month", "service"],
            samples_from(services),
        ],
        [
            "source_dollars",
            "Revenue each month from new readers, returning readers and renewals, with refunds negative",
            ["month", "source"],
            samples_from(sources),
        ],
        [
            "year_on_year_dollars",
            "Net revenue in each of the last 12 months and in the same month a year earlier",
            ["month", "year"],
            samples_from(year_on_year),
        ],
    ]


def revenue_to_date(entries, ledger, now):
    """This month so far against the same days of last month and of the same month last year."""
    start = datetime.datetime(now.year, now.month, 1)
    periods = {
        "this_month": (start, now),
        "last_month": (start - relativedelta(months=1), now - relativedelta(months=1)),
        "last_year": (start - relativedelta(years=1), now - relativedelta(years=1)),
    }
    sources = ("new", "returning", "renewal", "refund")
    totals = {(period, source): 0 for period in periods for source in sources}
    for entry in entries:
        for period, (first, last) in periods.items():
            if first <= entry.date <= last:
                totals[period, entry.source] += entry.amount

    weeks = {}
    for year, end in (("this_year", now), ("last_year", now - relativedelta(years=1))):
        weeks[(year,)] = ledger.between(end - datetime.timedelta(days=7), end)
    midnight = datetime.datetime(now.year, now.month, now.day)
    today = sum(entry.amount for entry in entries if midnight <= entry.date <= now)
    return [
        [
            "to_date_dollars",
            "Month to date by source, over the same days of each period",
            ["period", "source"],
            samples_from(totals),
        ],
        ["week_dollars", "Net revenue over 7 days, now and a year ago", ["year"], samples_from(weeks)],
        ["today_dollars", "Net revenue since midnight UTC", [], [[[], today]]],
    ]


def daily_revenue(entries, now):
    by_day = Counter()
    for entry in entries:
        by_day[entry.date.date()] += entry.amount

    def week_average(day):
        return round(sum(by_day[day - datetime.timedelta(days=i)] for i in range(7)) / 7, 2)

    averages = {}
    for days_ago in range(1, 91):
        day = now.date() - datetime.timedelta(days=days_ago)
        averages[day.isoformat(), "this_year"] = week_average(day)
        averages[day.isoformat(), "last_year"] = week_average(day - relativedelta(years=1))

    running = {}
    days_last_year = calendar.monthrange(now.year - 1, now.month)[1]
    for label, year, last_day in (
        ("this_year", now.year, now.day),
        ("last_year", now.year - 1, days_last_year),
    ):
        total = 0
        for day in range(1, last_day + 1):
            total += by_day[datetime.date(year, now.month, day)]
            running[f"{day:02d}", label] = total
    return [
        [
            "day_dollars",
            "Net revenue per day, 7-day average, on the same date this year and last",
            ["day", "year"],
            samples_from(averages),
        ],
        [
            "running_dollars",
            "Running total of net revenue by day of this month, this year and last",
            ["day", "year"],
            samples_from(running),
        ],
    ]


def trailing_revenue(history, ledger, entries, now):
    """Totals over the year that ends on this day of each month, so the newest point never dips on the 1st."""
    year = relativedelta(years=1)
    revenue, payers = {}, {}
    if history:
        first = history[0].date
        count = (now.year - first.year) * 12 + now.month - first.month + 1
        for end in months_ago(now, count):
            if end - year >= first:
                revenue[(month_label(end),)] = ledger.between(end - year, end)

    paid = [(payment.date, payment.payer) for payment in history if payment.amount > 0]
    dates = [date for date, _ in paid]
    for end in months_ago(now, PAYER_MONTHS):
        window = paid[bisect_right(dates, end - year) : bisect_right(dates, end)]
        if window:
            payers[(month_label(end),)] = len({payer for _, payer in window})

    refunded = sum(
        -entry.amount for entry in entries if entry.source == "refund" and now - year < entry.date <= now
    )
    sales = ledger.between(now - year, now) + refunded
    return [
        [
            "trailing_year_dollars",
            "Net revenue over the year ending in each month",
            ["month"],
            samples_from(revenue),
        ],
        ["payers", "Readers who paid in the year ending in each month", ["month"], samples_from(payers)],
        ["refunded_dollars", "Refunds over the last 12 months", [], [[[], refunded]]],
        ["sales_dollars", "Sales before refunds over the last 12 months", [], [[[], sales]]],
    ]


def payer_changes(history, now):
    start = month_label(now - relativedelta(months=BAR_MONTHS - 1))
    by_payer = defaultdict(list)
    for payment in history:
        if payment.amount > 0:
            by_payer[payment.payer].append(payment)

    changes = Counter()
    for paid in by_payer.values():
        for i, payment in enumerate(paid):
            if i == 0:
                changes[month_label(payment.date), "new"] += 1
            elif paid[i - 1].date < payment.date - LAPSED_AFTER:
                changes[month_label(payment.date), "returned"] += 1
            lapses = payment.date + LAPSED_AFTER
            paid_again = i + 1 < len(paid) and paid[i + 1].date <= lapses
            if payment.amount in YEARLY_PLANS and not paid_again and lapses < now:
                changes[month_label(lapses), "lapsed"] += 1
    recent = {labels: count for labels, count in changes.items() if labels[0] >= start}
    return [
        [
            "payer_changes",
            "Paying readers gained and lost each month",
            ["month", "change"],
            samples_from(recent),
        ]
    ]


def run_rate(history, now):
    """What everyone who is paid up would bring in over a year at the price they last paid."""
    paid = [payment for payment in history if payment.amount >= 5 and not payment.refunded]
    dates = [payment.date for payment in paid]
    year = datetime.timedelta(days=380)
    totals = Counter()
    for end in months_ago(now, RUN_RATE_MONTHS):
        month, latest = month_label(end), {}
        for payment in paid[bisect_right(dates, end - year) : bisect_right(dates, end)]:
            latest[payment.payer] = payment
        for payment in latest.values():
            if payment.amount == MONTHLY_PRO:
                if payment.date > end - datetime.timedelta(days=40):
                    totals[month, "pro"] += MONTHLY_PRO * 12
            elif payment.amount in YEARLY_PLANS:
                totals[month, YEARLY_PLANS[payment.amount]] += payment.amount
            elif payment.amount > 36:
                # A prorated upgrade doesn't say its full price, only that it was above Premium's.
                totals[month, "archive"] += 99
            else:
                totals[month, "premium"] += 36
    return [
        "run_rate_dollars",
        "Yearly value of paid subscriptions by plan",
        ["month", "plan"],
        samples_from(totals),
    ]


def renewal_rate(history, now):
    """Share of yearly payments followed by another a year later, averaged over 12 months.

    A deleted account can't renew, so its payments are left out.
    """
    dates = defaultdict(list)
    for payment in history:
        if payment.amount > 0 and payment.has_account:
            dates[payment.payer].append(payment.date)

    earliest, latest = RENEWED_BETWEEN
    due, renewed = Counter(), Counter()
    for payment in history:
        if payment.amount in YEARLY_PLANS and payment.has_account:
            paid = dates[payment.payer]
            following = bisect_right(paid, payment.date + earliest)
            month = month_label(payment.date)
            due[month] += 1
            renewed[month] += following < len(paid) and paid[following] < payment.date + latest

    rates = {}
    for month in months_ago(datetime.datetime(now.year, now.month, 1), PAYER_MONTHS):
        paid_in = month - relativedelta(years=1)
        # The last payment of that month needs its whole renewal window to have passed.
        if paid_in + relativedelta(months=1) + latest > now:
            continue
        months = [month_label(paid_in - relativedelta(months=i)) for i in range(12)]
        total = sum(due[label] for label in months)
        if total:
            rates[(month_label(month),)] = round(100 * sum(renewed[label] for label in months) / total, 2)
    return [
        "renewal_rate_percent",
        "Yearly payments renewed, 12-month average ending in each month",
        ["month"],
        samples_from(rates),
    ]


def renewals_due(history, now):
    last_yearly = {}
    for payment in history:
        if payment.has_account and payment.amount in YEARLY_PLANS and not payment.refunded:
            last_yearly[payment.payer] = payment.amount

    due = Counter()
    end = datetime.datetime(now.year, now.month, 1) + relativedelta(months=13)
    premium = Profile.objects.filter(is_premium=True)
    expiring = premium.filter(premium_expire__gte=now, premium_expire__lt=end)
    for user_id, expires, renews in expiring.values_list("user_id", "premium_expire", "premium_renewal"):
        if user_id in last_yearly:
            due[month_label(expires), "on" if renews else "off"] += last_yearly[user_id]

    accounts = {("on",): 0, ("off",): 0}
    paid = premium.exclude(is_premium_trial=True).values("premium_renewal").annotate(count=Count("id"))
    for row in paid.order_by():
        accounts[("on" if row["premium_renewal"] else "off",)] += row["count"]
    return [
        [
            "due_dollars",
            "Yearly renewals coming up, at the price each reader last paid",
            ["month", "renews"],
            samples_from(due),
        ],
        ["accounts", "Paid accounts by whether they renew", ["renews"], samples_from(accounts)],
    ]


def signups(now):
    start = datetime.datetime(now.year, now.month, 1) - relativedelta(months=BAR_MONTHS - 1)
    months = (
        User.objects.filter(date_joined__gte=start)
        .annotate(month=TruncMonth("date_joined"))
        .values("month")
        .annotate(count=Count("id"))
        .order_by("month")
    )
    return [
        "signups",
        "Accounts created each month",
        ["month"],
        [[[month_label(row["month"])], row["count"]] for row in months],
    ]


def yearly_costs(trailing_year):
    """Where each year's revenue went, from ANNUAL_COSTS in the private settings.

    The last 12 months use the most recent year's costs until its own are entered.
    """
    costs = getattr(settings, "ANNUAL_COSTS", None)
    if not costs:
        return []
    years = {year: dict(amounts) for year, amounts in costs.items()}
    years["Last 12 months"] = {**costs[max(costs)], "revenue": trailing_year}
    uses = {}
    for year, amounts in years.items():
        revenue = amounts.pop("revenue")
        for use, amount in amounts.items():
            uses[year, use] = amount
        uses[year, "left"] = revenue - sum(amounts.values())
    return [["year_dollars", "What each year's revenue paid for", ["year", "use"], samples_from(uses)]]
