"""Prometheus metrics for NewsBlur subscription revenue, renewals, and variable margin.

Exposed at `/monitor/revenue` and scraped every 5 minutes by Prometheus for the
standalone Neon NewsBlur Grafana dashboard (apps/monitor/views/newsblur_revenue.py).
All database aggregates are cached in MStatistics for 15 minutes so scrapes stay fast.
"""

import datetime

from django.db.models import Count, Max, Min, Q, Sum
from django.db.models.functions import Abs, Coalesce
from django.http import HttpResponse
from django.views import View

from apps.monitor.views.newsblur_languages import PAYMENT_PROVIDERS
from apps.oauth.usage import metrics_authorized
from apps.profile.models import PaymentHistory, Profile
from apps.statistics.models import MStatistics

# apps/monitor/views/newsblur_revenue.py: Starting 2026-03-26, Stripe and PayPal refunds insert a
# separate negative PaymentHistory row in addition to setting refunded=True on the original positive
# row (see apps/monitor/views/newsblur_languages.py). Before 2026-03-26, and for iOS/Android store
# receipts on all dates, refunds only mark refunded=True on the positive row without a negative row.
SIGNED_REFUND_PROVIDERS = ("stripe", "paypal")
SIGNED_REFUND_CUTOFF = datetime.datetime(2026, 3, 26)

REVENUE_TIERS = ("premium_36", "archive_99", "pro_29", "legacy_12_24", "usage_other")
PROVIDER_GROUPS = ("stripe", "paypal", "ios", "android")

# Approximate blended processing fee rates used for live variable gross margin (no private P&L).
PROVIDER_FEE_RATES = {
    "stripe": 0.032,
    "paypal": 0.035,
    "ios": 0.15,
    "android": 0.15,
}

CACHE_KEY = "monitor:revenue:v1"
CACHE_EXPIRATION_SEC = 15 * 60


def _in_place_refund_q():
    """Positive rows flagged refunded=True that do NOT have a paired negative refund row."""
    return Q(payment_amount__gt=0, refunded=True) & (
        ~Q(payment_provider__in=SIGNED_REFUND_PROVIDERS) | Q(payment_date__lt=SIGNED_REFUND_CUTOFF)
    )


def _provider_group(payment_provider):
    if payment_provider == "stripe":
        return "stripe"
    if payment_provider == "paypal":
        return "paypal"
    if payment_provider and payment_provider.startswith("ios"):
        return "ios"
    if payment_provider and payment_provider.startswith("android"):
        return "android"
    return None


def _tier_bucket(payment_amount, payment_provider):
    if payment_amount in (29, 299) or payment_provider in ("ios-pro-subscription", "android-pro"):
        return "pro_29"
    if payment_amount == 99 or payment_provider in (
        "ios-archive-subscription",
        "android-archive",
        "ios-archive-extra-subscription",
        "android-archive-extra",
    ):
        return "archive_99"
    if payment_amount == 36:
        return "premium_36"
    if payment_amount in (12, 24):
        return "legacy_12_24"
    return "usage_other"


def _subtract_one_year(dt):
    """Shift a datetime back by one calendar year, clamping Feb 29 to Feb 28."""
    try:
        return dt.replace(year=dt.year - 1)
    except ValueError:
        return dt.replace(year=dt.year - 1, day=28)


def _add_months(year, month, delta):
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def _window_totals(qs, start, end):
    """Return gross, refunds, and net whole-dollar sums for [start, end)."""
    window = qs.filter(payment_date__gte=start, payment_date__lt=end)
    agg = window.aggregate(
        gross=Coalesce(Sum("payment_amount", filter=Q(payment_amount__gt=0)), 0),
        neg_refunds=Coalesce(Sum(Abs("payment_amount"), filter=Q(payment_amount__lt=0)), 0),
        legacy_refunds=Coalesce(Sum("payment_amount", filter=_in_place_refund_q()), 0),
    )
    gross = int(agg["gross"] or 0)
    refunds = int(agg["neg_refunds"] or 0) + int(agg["legacy_refunds"] or 0)
    return {"gross": gross, "refunds": refunds, "net": gross - refunds}


def _breakdown_for_window(qs, start, end, first_payment_map):
    """Return gross by tier, gross by provider, new vs renewal, and estimated payment fees."""
    by_tier = {t: 0 for t in REVENUE_TIERS}
    by_provider = {p: 0 for p in PROVIDER_GROUPS}
    by_kind = {"new": 0, "renewal": 0}

    rows = qs.filter(payment_date__gte=start, payment_date__lt=end, payment_amount__gt=0).values_list(
        "user_id", "deleted_user_id", "payment_date", "payment_amount", "payment_provider"
    )
    new_grace = datetime.timedelta(days=2)
    for user_id, deleted_user_id, payment_date, amount, provider in rows:
        grp = _provider_group(provider)
        if grp:
            by_provider[grp] += amount
        by_tier[_tier_bucket(amount, provider)] += amount

        payer_key = user_id if user_id is not None else (-deleted_user_id if deleted_user_id else None)
        first_dt = first_payment_map.get(payer_key) if payer_key is not None else None
        if first_dt is not None and payment_date <= first_dt + new_grace:
            by_kind["new"] += amount
        else:
            by_kind["renewal"] += amount

    fees = round(sum(by_provider[p] * PROVIDER_FEE_RATES[p] for p in PROVIDER_GROUPS), 2)
    return {
        "by_tier": by_tier,
        "by_provider": by_provider,
        "by_kind": by_kind,
        "estimated_fees": fees,
    }


def _first_payment_by_payer(qs, payer_user_ids, payer_deleted_ids):
    """Find each payer's earliest positive payment date across all history."""
    first_map = {}
    if payer_user_ids:
        for row in (
            qs.filter(user_id__in=payer_user_ids, payment_amount__gt=0)
            .values("user_id")
            .annotate(first_dt=Min("payment_date"))
        ):
            first_map[row["user_id"]] = row["first_dt"]
    if payer_deleted_ids:
        for row in (
            qs.filter(user_id__isnull=True, deleted_user_id__in=payer_deleted_ids, payment_amount__gt=0)
            .values("deleted_user_id")
            .annotate(first_dt=Min("payment_date"))
        ):
            first_map[-row["deleted_user_id"]] = row["first_dt"]
    return first_map


def _subscriber_book_and_renewals(qs, now):
    """Compute active ARR book, auto-renew split, and 12-month upcoming renewal calendar."""
    paid_profiles = Profile.objects.filter(is_premium=True).exclude(is_premium_trial=True)
    counts = paid_profiles.aggregate(
        premium_only=Count("pk", filter=Q(is_archive=False, is_pro=False)),
        archive_only=Count("pk", filter=Q(is_archive=True, is_pro=False)),
        pro=Count("pk", filter=Q(is_pro=True)),
        grandfathered=Count("pk", filter=Q(is_grandfathered=True, is_archive=False, is_pro=False)),
        renewing=Count("pk", filter=Q(premium_renewal=True)),
        non_renewing=Count("pk", filter=Q(premium_renewal=False)),
    )
    premium_only = counts["premium_only"] or 0
    grandfathered = min(counts["grandfathered"] or 0, premium_only)
    archive_only = counts["archive_only"] or 0
    pro = counts["pro"] or 0
    renewing = counts["renewing"] or 0
    non_renewing = counts["non_renewing"] or 0

    active_arr = (premium_only - grandfathered) * 36 + grandfathered * 24 + archive_only * 99 + pro * 29 * 12
    total_paid = renewing + non_renewing
    renewing_arr = round(active_arr * (renewing / total_paid)) if total_paid else 0

    # Upcoming 12 calendar months starting from next month (or current month if day == 1).
    start_year, start_month = now.year, now.month
    months = [_add_months(start_year, start_month, i) for i in range(12)]
    month_keys = [f"{y:04d}-{m:02d}" for y, m in months]
    cal_start = datetime.datetime(months[0][0], months[0][1], 1)
    end_y, end_m = _add_months(months[-1][0], months[-1][1], 1)
    cal_end = datetime.datetime(end_y, end_m, 1)

    upcoming_usd = {mk: {"true": 0, "false": 0} for mk in month_keys}
    upcoming_cnt = {mk: {"true": 0, "false": 0} for mk in month_keys}

    expiring_profiles = list(
        paid_profiles.filter(premium_expire__gte=cal_start, premium_expire__lt=cal_end).values_list(
            "user_id", "premium_expire", "premium_renewal", "is_archive", "is_pro"
        )
    )
    expiring_user_ids = [row[0] for row in expiring_profiles]

    latest_price_by_user = {}
    if expiring_user_ids:
        for uid, amt in (
            qs.filter(user_id__in=expiring_user_ids, payment_amount__gt=0)
            .exclude(refunded=True)
            .order_by("user_id", "-payment_date")
            .distinct("user_id")
            .values_list("user_id", "payment_amount")
        ):
            latest_price_by_user[uid] = amt

    for uid, expire_dt, auto_renew, is_archive, is_pro in expiring_profiles:
        mk = f"{expire_dt.year:04d}-{expire_dt.month:02d}"
        if mk not in upcoming_usd:
            continue
        fallback = 29 if is_pro else (99 if is_archive else 36)
        price = latest_price_by_user.get(uid, fallback)
        flag = "true" if auto_renew else "false"
        upcoming_usd[mk][flag] += price
        upcoming_cnt[mk][flag] += 1

    return {
        "active_arr": active_arr,
        "renewing_arr": renewing_arr,
        "renewing": renewing,
        "non_renewing": non_renewing,
        "upcoming_usd": upcoming_usd,
        "upcoming_cnt": upcoming_cnt,
    }


def _payer_retention_metrics(qs, now):
    """Compute active 12m payers, 30d new/returned/lapsed counts, and 12m annual renewal rate."""
    day_30_ago = now - datetime.timedelta(days=30)
    day_365_ago = now - datetime.timedelta(days=365)
    # Cohort who paid 13-25 months ago so they've had a full 12m cycle + 30d grace to renew.
    cohort_end = now - datetime.timedelta(days=395)
    cohort_start = cohort_end - datetime.timedelta(days=365)

    valid_pos = qs.filter(payment_amount__gt=0).exclude(_in_place_refund_q())

    # Active distinct payers in trailing 365 days
    active_rows = valid_pos.filter(payment_date__gte=day_365_ago, payment_date__lt=now).values_list(
        "user_id", "deleted_user_id"
    )
    active_payers = {
        uid if uid is not None else -duid for uid, duid in active_rows if uid is not None or duid is not None
    }

    # Payers in the last 30 days: split into New vs Returned (paid previously > 400 days ago)
    recent_rows = list(
        valid_pos.filter(payment_date__gte=day_30_ago, payment_date__lt=now).values_list(
            "user_id", "deleted_user_id", "payment_date"
        )
    )
    recent_user_ids = {uid for uid, _, _ in recent_rows if uid is not None}
    recent_del_ids = {duid for uid, duid, _ in recent_rows if uid is None and duid is not None}

    prior_max_date = {}
    if recent_user_ids:
        for row in (
            valid_pos.filter(user_id__in=recent_user_ids, payment_date__lt=day_30_ago)
            .values("user_id")
            .annotate(max_dt=Max("payment_date"))
        ):
            prior_max_date[row["user_id"]] = row["max_dt"]

    new_payers = set()
    returned_payers = set()
    for uid, duid, pdt in recent_rows:
        key = uid if uid is not None else (-duid if duid is not None else None)
        if key is None:
            continue
        if uid is not None and uid in prior_max_date:
            if (pdt - prior_max_date[uid]).days > 400:
                returned_payers.add(key)
        elif uid is not None:
            new_payers.add(key)
        elif duid in recent_del_ids:
            new_payers.add(key)

    # Lapsed in last 30 days: paid 395-425 days ago (13-14m ago) and has NOT paid since
    lapse_win_start = now - datetime.timedelta(days=425)
    lapse_win_end = now - datetime.timedelta(days=395)
    lapse_candidates = set(
        valid_pos.filter(
            user_id__isnull=False, payment_date__gte=lapse_win_start, payment_date__lt=lapse_win_end
        ).values_list("user_id", flat=True)
    )
    renewed_after = (
        set(
            valid_pos.filter(user_id__in=lapse_candidates, payment_date__gte=lapse_win_end).values_list(
                "user_id", flat=True
            )
        )
        if lapse_candidates
        else set()
    )
    lapsed_count = len(lapse_candidates - renewed_after)

    # 12-month annual renewal rate: payers with a user_id in [cohort_start, cohort_end)
    # who paid again within 300-395d.
    cohort_payments = list(
        valid_pos.filter(user_id__isnull=False, payment_date__gte=cohort_start, payment_date__lt=cohort_end)
        .values("user_id")
        .annotate(last_dt=Min("payment_date"))
    )
    cohort_user_ids = [r["user_id"] for r in cohort_payments]
    renewed_cohort = set()
    if cohort_user_ids:
        subsequent = valid_pos.filter(
            user_id__in=cohort_user_ids,
            payment_date__gte=cohort_start + datetime.timedelta(days=300),
            payment_date__lt=now,
        ).values_list("user_id", "payment_date")
        cohort_date_map = {r["user_id"]: r["last_dt"] for r in cohort_payments}
        for uid, pdt in subsequent:
            orig = cohort_date_map.get(uid)
            if orig and 300 <= (pdt - orig).days <= 395:
                renewed_cohort.add(uid)

    renewal_rate_pct = (
        round(100.0 * len(renewed_cohort) / len(cohort_user_ids), 1) if cohort_user_ids else 0.0
    )

    return {
        "active_12m": len(active_payers),
        "new_30d": len(new_payers),
        "returned_30d": len(returned_payers),
        "lapsed_30d": lapsed_count,
        "renewal_rate_12m_pct": renewal_rate_pct,
    }


def collect_revenue_metrics(now=None):
    """Compute all revenue, renewal, and variable-fee metrics as a dict."""
    now = now or datetime.datetime.utcnow()
    qs = PaymentHistory.objects.filter(payment_provider__in=PAYMENT_PROVIDERS)

    day_24h = now - datetime.timedelta(hours=24)
    day_7d = now - datetime.timedelta(days=7)
    day_30d = now - datetime.timedelta(days=30)
    day_365d = now - datetime.timedelta(days=365)
    mtd_start = datetime.datetime(now.year, now.month, 1)
    ytd_start = datetime.datetime(now.year, 1, 1)

    prev_now = _subtract_one_year(now)
    prev_7d_start = prev_now - datetime.timedelta(days=7)
    prev_30d_start = prev_now - datetime.timedelta(days=30)
    prev_365d_start = prev_now - datetime.timedelta(days=365)
    prev_mtd_start = datetime.datetime(prev_now.year, prev_now.month, 1)
    prev_ytd_start = datetime.datetime(prev_now.year, 1, 1)

    windows = {
        "24h": (day_24h, now),
        "7d": (day_7d, now),
        "30d": (day_30d, now),
        "mtd": (mtd_start, now),
        "ytd": (ytd_start, now),
        "365d": (day_365d, now),
        "prev_7d": (prev_7d_start, prev_now),
        "prev_30d": (prev_30d_start, prev_now),
        "prev_mtd": (prev_mtd_start, prev_now),
        "prev_ytd": (prev_ytd_start, prev_now),
        "prev_365d": (prev_365d_start, prev_now),
    }

    totals = {name: _window_totals(qs, s, e) for name, (s, e) in windows.items()}

    # First-payment lookup covers all payers seen in the last 365d (superset of 30d/mtd/ytd)
    payer_rows = qs.filter(
        payment_date__gte=min(day_365d, ytd_start), payment_date__lt=now, payment_amount__gt=0
    ).values_list("user_id", "deleted_user_id")
    payer_user_ids = {uid for uid, _ in payer_rows if uid is not None}
    payer_del_ids = {duid for uid, duid in payer_rows if uid is None and duid is not None}
    first_payment_map = _first_payment_by_payer(qs, payer_user_ids, payer_del_ids)

    breakdowns = {
        period: _breakdown_for_window(qs, windows[period][0], windows[period][1], first_payment_map)
        for period in ("30d", "mtd", "ytd", "365d")
    }

    book = _subscriber_book_and_renewals(qs, now)
    retention = _payer_retention_metrics(qs, now)

    return {
        "totals": totals,
        "breakdowns": breakdowns,
        "book": book,
        "retention": retention,
    }


def format_revenue_prometheus(metrics):
    """Render collected revenue metrics into Prometheus exposition format."""
    lines = []

    def add_family(name, help_text, samples):
        lines.append(f"# HELP {name} {help_text}")
        lines.append(f"# TYPE {name} gauge")
        for labels, val in samples:
            if labels:
                label_str = ",".join(f'{k}="{v}"' for k, v in labels.items())
                lines.append(f"{name}{{{label_str}}} {val}")
            else:
                lines.append(f"{name} {val}")

    totals = metrics["totals"]
    add_family(
        "newsblur_revenue_net_usd",
        "Net subscription revenue in USD (gross minus refunds) over rolling and calendar windows.",
        [({"period": p}, totals[p]["net"]) for p in totals],
    )
    add_family(
        "newsblur_revenue_gross_usd",
        "Gross positive subscription payments in USD over rolling and calendar windows.",
        [({"period": p}, totals[p]["gross"]) for p in ("24h", "30d", "mtd", "ytd", "365d")],
    )
    add_family(
        "newsblur_revenue_refunds_usd",
        "Subscription refunds in positive USD (deduplicated across legacy and signed refund rows).",
        [({"period": p}, totals[p]["refunds"]) for p in ("30d", "mtd", "ytd", "365d")],
    )

    breakdowns = metrics["breakdowns"]
    add_family(
        "newsblur_revenue_by_tier_usd",
        "Gross subscription revenue in USD by plan tier.",
        [
            ({"period": p, "tier": t}, breakdowns[p]["by_tier"][t])
            for p in ("30d", "mtd", "ytd", "365d")
            for t in REVENUE_TIERS
        ],
    )
    add_family(
        "newsblur_revenue_by_provider_usd",
        "Gross subscription revenue in USD by payment provider group.",
        [
            ({"period": p, "provider": prov}, breakdowns[p]["by_provider"][prov])
            for p in ("30d", "mtd", "ytd", "365d")
            for prov in PROVIDER_GROUPS
        ],
    )
    add_family(
        "newsblur_revenue_by_kind_usd",
        "Gross subscription revenue in USD split between first-time buyers and renewals.",
        [
            ({"period": p, "kind": k}, breakdowns[p]["by_kind"][k])
            for p in ("30d", "mtd", "ytd", "365d")
            for k in ("new", "renewal")
        ],
    )
    add_family(
        "newsblur_revenue_estimated_fees_usd",
        "Estimated payment processing and app store fees in USD (Stripe 3.2%, PayPal 3.5%, IAP 15%).",
        [({"period": p}, breakdowns[p]["estimated_fees"]) for p in ("30d", "mtd", "ytd", "365d")],
    )

    book = metrics["book"]
    add_family(
        "newsblur_revenue_run_rate_arr_usd",
        "Estimated annual recurring revenue from active non-trial paid subscribers.",
        [
            ({"kind": "active_book"}, book["active_arr"]),
            ({"kind": "renewing_only"}, book["renewing_arr"]),
        ],
    )
    add_family(
        "newsblur_revenue_subscribers_renewal",
        "Active non-trial paid subscribers by auto-renewal status.",
        [
            ({"state": "renewing"}, book["renewing"]),
            ({"state": "non_renewing"}, book["non_renewing"]),
        ],
    )
    add_family(
        "newsblur_revenue_upcoming_renewal_usd",
        "Scheduled renewal dollars due in each of the next 12 calendar months by auto-renew flag.",
        [
            ({"month": mk, "auto_renew": flag}, book["upcoming_usd"][mk][flag])
            for mk in sorted(book["upcoming_usd"])
            for flag in ("true", "false")
        ],
    )
    add_family(
        "newsblur_revenue_upcoming_renewal_count",
        "Scheduled renewal subscriber counts due in each of the next 12 calendar months by auto-renew flag.",
        [
            ({"month": mk, "auto_renew": flag}, book["upcoming_cnt"][mk][flag])
            for mk in sorted(book["upcoming_cnt"])
            for flag in ("true", "false")
        ],
    )

    retention = metrics["retention"]
    add_family(
        "newsblur_revenue_payers_active_12m",
        "Distinct paying readers who made at least one non-refunded payment in the trailing 365 days.",
        [({}, retention["active_12m"])],
    )
    add_family(
        "newsblur_revenue_payers_monthly",
        "Trailing 30-day counts of new, returned, and lapsed paying readers.",
        [
            ({"kind": "new"}, retention["new_30d"]),
            ({"kind": "returned"}, retention["returned_30d"]),
            ({"kind": "lapsed"}, retention["lapsed_30d"]),
        ],
    )
    add_family(
        "newsblur_revenue_renewal_rate_12m_pct",
        "12-month rolling annual renewal rate percentage across non-deleted paying accounts.",
        [({}, retention["renewal_rate_12m_pct"])],
    )

    return "\n".join(lines) + "\n"


def revenue_metrics_text(now=None):
    return format_revenue_prometheus(collect_revenue_metrics(now=now))


class Revenue(View):
    def get(self, request):
        if not metrics_authorized(request):
            return HttpResponse(status=403)
        data = MStatistics.get(
            CACHE_KEY,
            revenue_metrics_text,
            set_default=True,
            expiration_sec=CACHE_EXPIRATION_SEC,
        )
        return HttpResponse(data, content_type="text/plain; version=0.0.4; charset=utf-8")
