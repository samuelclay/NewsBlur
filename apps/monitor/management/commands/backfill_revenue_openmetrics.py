"""Export historical NewsBlur subscription revenue in OpenMetrics format for Prometheus backfill.

Usage (on a web or analytics host with read access to Postgres):
    python manage.py backfill_revenue_openmetrics --start-year 2012 --output /tmp/revenue.om

Then ingest once into Prometheus on hdb-metrics:
    promtool tsdb create-blocks-from openmetrics /tmp/revenue.om /mnt/metrics/prometheus_data

Emits the exact same metric names as `/monitor/revenue` (apps/monitor/views/newsblur_revenue.py)
so backfilled 2012-present history merges seamlessly with live 5-minute scrapes.
"""

import calendar
import datetime
import sys
from collections import defaultdict

from django.core.management.base import BaseCommand

from apps.monitor.views.newsblur_languages import PAYMENT_PROVIDERS
from apps.monitor.views.newsblur_revenue import (
    PROVIDER_GROUPS,
    REVENUE_TIERS,
    SIGNED_REFUND_CUTOFF,
    SIGNED_REFUND_PROVIDERS,
    _provider_group,
    _tier_bucket,
)
from apps.profile.models import PaymentHistory


def _is_in_place_refund(payment_amount, refunded, payment_provider, payment_date):
    if payment_amount <= 0 or not refunded:
        return False
    return payment_provider not in SIGNED_REFUND_PROVIDERS or payment_date < SIGNED_REFUND_CUTOFF


def generate_openmetrics(start_year=2012, end_date=None):
    """Build OpenMetrics text for daily rolling TTM, MTD, tier, and provider revenue series."""
    end_date = end_date or datetime.datetime.utcnow().date()
    query_start = datetime.datetime(start_year - 1, 1, 1)
    query_end = datetime.datetime.combine(end_date + datetime.timedelta(days=1), datetime.time.min)

    rows = (
        PaymentHistory.objects.filter(
            payment_provider__in=PAYMENT_PROVIDERS,
            payment_date__gte=query_start,
            payment_date__lt=query_end,
        )
        .values_list("payment_date", "payment_amount", "payment_provider", "refunded")
        .order_by("payment_date")
    )

    daily_net = defaultdict(int)
    daily_gross = defaultdict(int)
    daily_refunds = defaultdict(int)
    daily_tier = defaultdict(lambda: defaultdict(int))
    daily_provider = defaultdict(lambda: defaultdict(int))

    for payment_date, amount, provider, refunded in rows.iterator(chunk_size=10000):
        day = payment_date.date()
        if amount > 0:
            daily_gross[day] += amount
            daily_tier[day][_tier_bucket(amount, provider)] += amount
            grp = _provider_group(provider)
            if grp:
                daily_provider[day][grp] += amount
            if _is_in_place_refund(amount, refunded, provider, payment_date):
                daily_refunds[day] += amount
            else:
                daily_net[day] += amount
        elif amount < 0:
            daily_refunds[day] += abs(amount)
            daily_net[day] += amount

    out = []
    # Emit daily points from start_year-01-01 through end_date at 23:55 UTC (strictly monotonic)
    series_buffers = defaultdict(list)

    cur = datetime.date(start_year, 1, 1)
    rolling_365 = 0
    rolling_30 = 0
    mtd_net = 0
    mtd_tier = defaultdict(int)
    mtd_provider = defaultdict(int)

    # Seed rolling 365-day & 30-day sums before start_year-01-01
    seed = cur - datetime.timedelta(days=365)
    while seed < cur:
        rolling_365 += daily_net[seed]
        if (cur - seed).days <= 30:
            rolling_30 += daily_net[seed]
        seed += datetime.timedelta(days=1)

    while cur <= end_date:
        if cur.day == 1:
            mtd_net = 0
            mtd_tier = defaultdict(int)
            mtd_provider = defaultdict(int)

        rolling_365 += daily_net[cur] - daily_net[cur - datetime.timedelta(days=365)]
        rolling_30 += daily_net[cur] - daily_net[cur - datetime.timedelta(days=30)]
        mtd_net += daily_net[cur]
        for t in REVENUE_TIERS:
            mtd_tier[t] += daily_tier[cur][t]
        for p in PROVIDER_GROUPS:
            mtd_provider[p] += daily_provider[cur][p]

        ts = int(
            datetime.datetime(cur.year, cur.month, cur.day, 23, 55, tzinfo=datetime.timezone.utc).timestamp()
        )
        series_buffers['newsblur_revenue_net_usd{period="365d"}'].append((rolling_365, ts))
        series_buffers['newsblur_revenue_net_usd{period="30d"}'].append((rolling_30, ts))
        series_buffers['newsblur_revenue_net_usd{period="mtd"}'].append((mtd_net, ts))
        series_buffers['newsblur_revenue_net_usd{period="24h"}'].append((daily_net[cur], ts))
        series_buffers['newsblur_revenue_gross_usd{period="24h"}'].append((daily_gross[cur], ts))
        series_buffers['newsblur_revenue_refunds_usd{period="24h"}'].append((daily_refunds[cur], ts))

        # Emit monthly tier/provider totals on month-end (and today) to keep backfill block size compact
        last_dom = calendar.monthrange(cur.year, cur.month)[1]
        if cur.day == last_dom or cur == end_date:
            for t in REVENUE_TIERS:
                series_buffers[f'newsblur_revenue_by_tier_usd{{period="mtd",tier="{t}"}}'].append(
                    (mtd_tier[t], ts)
                )
            for p in PROVIDER_GROUPS:
                series_buffers[f'newsblur_revenue_by_provider_usd{{period="mtd",provider="{p}"}}'].append(
                    (mtd_provider[p], ts)
                )

        cur += datetime.timedelta(days=1)

    families = [
        ("newsblur_revenue_net_usd", "Net subscription revenue in USD (backfilled from PaymentHistory)."),
        ("newsblur_revenue_gross_usd", "Gross positive subscription payments in USD (backfilled)."),
        ("newsblur_revenue_refunds_usd", "Subscription refunds in USD (backfilled)."),
        ("newsblur_revenue_by_tier_usd", "Gross subscription revenue in USD by plan tier (backfilled)."),
        (
            "newsblur_revenue_by_provider_usd",
            "Gross subscription revenue in USD by payment provider (backfilled).",
        ),
    ]
    for fam, help_text in families:
        out.append(f"# HELP {fam} {help_text}")
        out.append(f"# TYPE {fam} gauge")
        for metric_key in sorted(k for k in series_buffers if k.startswith(fam + "{")):
            for val, ts in series_buffers[metric_key]:
                out.append(f"{metric_key} {val} {ts}")

    out.append("# EOF")
    return "\n".join(out) + "\n"


class Command(BaseCommand):
    help = "Export historical PaymentHistory revenue in OpenMetrics format for Prometheus TSDB backfill."

    def add_arguments(self, parser):
        parser.add_argument(
            "--start-year",
            type=int,
            default=2012,
            help="First calendar year to emit daily revenue points for (default: 2012).",
        )
        parser.add_argument(
            "--output",
            type=str,
            default="-",
            help="Output file path, or '-' for stdout (default: '-').",
        )

    def handle(self, *args, **options):
        text = generate_openmetrics(start_year=options["start_year"])
        output = options["output"]
        if output == "-":
            sys.stdout.write(text)
        else:
            with open(output, "w", encoding="utf-8") as fh:
                fh.write(text)
            self.stderr.write(f"Wrote OpenMetrics backfill to {output} ({len(text):,} bytes)\n")
