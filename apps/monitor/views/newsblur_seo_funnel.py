"""Prometheus metrics for Google Search Console and the 4-stage SEO conversion funnel.

Exposed at `/monitor/seo-funnel` and scraped every 5 minutes by Prometheus for the
standalone NewsBlur SEO & Conversion Funnel Grafana dashboard
(apps/monitor/views/newsblur_seo_funnel.py).
"""

import datetime

import redis
from django.conf import settings
from django.db.models import Q, Sum
from django.http import HttpResponse
from django.views import View

from apps.monitor.views.newsblur_languages import PAYMENT_PROVIDERS
from apps.profile.models import PaymentHistory
from apps.static.acquisition import (
    AI_CRAWL_PAGES,
    AI_CRAWLERS,
    CHANNELS,
    LLMS_FILES,
    PAID_TIERS,
    REDIS_AI_CRAWL_BOT_DAY_PREFIX,
    REDIS_AI_CRAWL_BOT_TOTAL,
    REDIS_AI_CRAWL_PAGE_DAY_PREFIX,
    REDIS_AI_CRAWL_PAGE_TOTAL,
    REDIS_LLMS_TXT_DAY_PREFIX,
    REDIS_LLMS_TXT_TOTAL,
    REDIS_VISIT_CHANNEL_DAY_PREFIX,
    REDIS_VISIT_CHANNEL_TOTAL,
    REDIS_VISIT_PAGE_DAY_PREFIX,
    REDIS_VISIT_PAGE_TOTAL,
    TRACKED_PAGES,
    MGscSnapshot,
    MUserAcquisition,
)
from apps.statistics.models import MStatistics

GSC_HOSTS = ("www", "blog", "forum", "other")
GSC_BRAND_SEGMENTS = ("branded", "non_branded", "www_non_branded")
GSC_CORE_METRICS = ("impressions", "clicks", "ctr", "position")
GSC_QUESTION_METRICS = ("queries", "impressions", "clicks", "ctr", "position", "low_ctr", "split_pages")
GSC_NEWSLETTER_METRICS = ("pages", "impressions", "clicks")
FUNNEL_STAGES = ("signup", "activated", "paid")
FUNNEL_WINDOWS = ("24h", "7d", "28d", "all")
BREAKDOWN_WINDOWS = ("28d", "all")

# Major SEO & product launches denoted on Grafana charts (apps/monitor/views/newsblur_seo_funnel.py).
SEO_LAUNCH_MILESTONES = (
    ("seo_search_console_2026_12_11", "SEO & Search Console Launch (PR #2326)", 1797049128),
    ("reader_redesign_2026_12_25", "Reader Redesign & Manual SEO Launch (PR #2256)", 1798211472),
    ("seo_aeo_upgrade_2026_12_26", "SEO/AEO Upgrade (llms.txt, New Guides & Clean Funnel)", 1798261200),
)


def _decode_hash(raw_hash):
    out = {}
    for k, v in (raw_hash or {}).items():
        key = k.decode("utf-8") if isinstance(k, bytes) else str(k)
        try:
            out[key] = int(v)
        except (TypeError, ValueError):
            continue
    return out


def _collect_visit_metrics(now):
    page_totals = {page: 0 for page in TRACKED_PAGES}
    channel_totals = {ch: 0 for ch in CHANNELS}
    channel_windows = {w: {ch: 0 for ch in CHANNELS} for w in ("24h", "7d", "28d")}
    page_windows = {w: {page: 0 for page in TRACKED_PAGES} for w in ("24h", "7d", "28d")}

    try:
        r = redis.Redis(connection_pool=settings.REDIS_ANALYTICS_POOL)
        pipe = r.pipeline(transaction=False)
        pipe.hgetall(REDIS_VISIT_PAGE_TOTAL)
        pipe.hgetall(REDIS_VISIT_CHANNEL_TOTAL)
        days = [(now - datetime.timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(28)]
        for day in days:
            pipe.hgetall(f"{REDIS_VISIT_CHANNEL_DAY_PREFIX}{day}")
        for day in days:
            pipe.hgetall(f"{REDIS_VISIT_PAGE_DAY_PREFIX}{day}")
        results = pipe.execute()
    except redis.RedisError:
        return page_totals, channel_totals, channel_windows, page_windows

    for page, count in _decode_hash(results[0]).items():
        if page in page_totals:
            page_totals[page] = count
    for ch, count in _decode_hash(results[1]).items():
        if ch in channel_totals:
            channel_totals[ch] = count

    ch_day_hashes = results[2 : 2 + 28]
    page_day_hashes = results[2 + 28 : 2 + 56]

    for idx, raw in enumerate(ch_day_hashes):
        decoded = _decode_hash(raw)
        for ch, count in decoded.items():
            if ch not in channel_totals:
                continue
            if idx == 0:
                channel_windows["24h"][ch] += count
            if idx < 7:
                channel_windows["7d"][ch] += count
            channel_windows["28d"][ch] += count

    for idx, raw in enumerate(page_day_hashes):
        decoded = _decode_hash(raw)
        for page, count in decoded.items():
            if page not in page_totals:
                continue
            if idx == 0:
                page_windows["24h"][page] += count
            if idx < 7:
                page_windows["7d"][page] += count
            page_windows["28d"][page] += count

    return page_totals, channel_totals, channel_windows, page_windows


def _collect_aeo_metrics(now):
    bot_totals = {bot: 0 for bot in AI_CRAWLERS}
    bot_windows = {w: {bot: 0 for bot in AI_CRAWLERS} for w in ("24h", "7d", "28d")}
    page_windows_28d = {page: 0 for page in AI_CRAWL_PAGES}
    llms_totals = {f: 0 for f in LLMS_FILES}
    llms_windows = {w: {f: 0 for f in LLMS_FILES} for w in ("24h", "7d", "28d")}

    try:
        r = redis.Redis(connection_pool=settings.REDIS_ANALYTICS_POOL)
        pipe = r.pipeline(transaction=False)
        pipe.hgetall(REDIS_AI_CRAWL_BOT_TOTAL)
        pipe.hgetall(REDIS_LLMS_TXT_TOTAL)
        days = [(now - datetime.timedelta(days=offset)).strftime("%Y-%m-%d") for offset in range(28)]
        for day in days:
            pipe.hgetall(f"{REDIS_AI_CRAWL_BOT_DAY_PREFIX}{day}")
        for day in days:
            pipe.hgetall(f"{REDIS_AI_CRAWL_PAGE_DAY_PREFIX}{day}")
        for day in days:
            pipe.hgetall(f"{REDIS_LLMS_TXT_DAY_PREFIX}{day}")
        results = pipe.execute()
    except redis.RedisError:
        return bot_totals, bot_windows, page_windows_28d, llms_totals, llms_windows

    for bot, count in _decode_hash(results[0]).items():
        if bot in bot_totals:
            bot_totals[bot] = count
    for f, count in _decode_hash(results[1]).items():
        if f in llms_totals:
            llms_totals[f] = count

    bot_day_hashes = results[2 : 2 + 28]
    page_day_hashes = results[2 + 28 : 2 + 56]
    llms_day_hashes = results[2 + 56 : 2 + 84]

    for idx, raw in enumerate(bot_day_hashes):
        for bot, count in _decode_hash(raw).items():
            if bot not in bot_totals:
                continue
            if idx == 0:
                bot_windows["24h"][bot] += count
            if idx < 7:
                bot_windows["7d"][bot] += count
            bot_windows["28d"][bot] += count

    for raw in page_day_hashes:
        for page, count in _decode_hash(raw).items():
            if page in page_windows_28d:
                page_windows_28d[page] += count

    for idx, raw in enumerate(llms_day_hashes):
        for f, count in _decode_hash(raw).items():
            if f not in llms_totals:
                continue
            if idx == 0:
                llms_windows["24h"][f] += count
            if idx < 7:
                llms_windows["7d"][f] += count
            llms_windows["28d"][f] += count

    return bot_totals, bot_windows, page_windows_28d, llms_totals, llms_windows


def _collect_funnel_metrics(now):
    cutoff_24h = now - datetime.timedelta(hours=24)
    cutoff_7d = now - datetime.timedelta(days=7)
    cutoff_28d = now - datetime.timedelta(days=28)

    users_overall = {w: {s: 0 for s in FUNNEL_STAGES} for w in FUNNEL_WINDOWS}
    by_channel = {w: {ch: {s: 0 for s in FUNNEL_STAGES} for ch in CHANNELS} for w in BREAKDOWN_WINDOWS}
    by_page = {w: {p: {s: 0 for s in FUNNEL_STAGES} for p in TRACKED_PAGES} for w in BREAKDOWN_WINDOWS}
    paid_by_tier = {w: {tier: {ch: 0 for ch in CHANNELS} for tier in PAID_TIERS} for w in BREAKDOWN_WINDOWS}

    # MongoDB evaluates $ne against null as True for missing fields; checking $type == "date"
    # accurately matches only populated DateTimeFields whether unset fields are omitted or null.
    is_activated = {"$eq": [{"$type": "$activated_date"}, "date"]}
    is_paid = {"$eq": [{"$type": "$paid_date"}, "date"]}

    def _window_stage_counts(field_filter):
        return [
            {"$match": field_filter},
            {
                "$group": {
                    "_id": None,
                    "signup": {"$sum": 1},
                    "activated": {"$sum": {"$cond": [is_activated, 1, 0]}},
                    "paid": {"$sum": {"$cond": [is_paid, 1, 0]}},
                }
            },
        ]

    def _group_by_dim(dim, match_filter):
        pipeline = []
        if match_filter:
            pipeline.append({"$match": match_filter})
        pipeline.append(
            {
                "$group": {
                    "_id": f"${dim}",
                    "signup": {"$sum": 1},
                    "activated": {"$sum": {"$cond": [is_activated, 1, 0]}},
                    "paid": {"$sum": {"$cond": [is_paid, 1, 0]}},
                }
            }
        )
        return pipeline

    def _group_by_page(match_filter):
        # Historical in-app signups stored landing_page="other" with channel="app"; normalize them to "app"
        # so mobile API signups do not drown out web landing pages (apps/monitor/views/newsblur_seo_funnel.py).
        normalized_page = {
            "$cond": [
                {"$and": [{"$eq": ["$channel", "app"]}, {"$eq": ["$landing_page", "other"]}]},
                "app",
                "$landing_page",
            ]
        }
        pipeline = []
        if match_filter:
            pipeline.append({"$match": match_filter})
        pipeline.append(
            {
                "$group": {
                    "_id": normalized_page,
                    "signup": {"$sum": 1},
                    "activated": {"$sum": {"$cond": [is_activated, 1, 0]}},
                    "paid": {"$sum": {"$cond": [is_paid, 1, 0]}},
                }
            }
        )
        return pipeline

    def _group_tier_channel(match_filter):
        match = {"paid_date": {"$type": "date"}}
        if match_filter:
            match.update(match_filter)
        return [
            {"$match": match},
            {"$group": {"_id": {"tier": "$paid_tier", "channel": "$channel"}, "count": {"$sum": 1}}},
        ]

    facet_stage = {
        "$facet": {
            "overall_24h": _window_stage_counts({"created_date": {"$gte": cutoff_24h}}),
            "overall_7d": _window_stage_counts({"created_date": {"$gte": cutoff_7d}}),
            "overall_28d": _window_stage_counts({"created_date": {"$gte": cutoff_28d}}),
            "overall_all": _window_stage_counts({}),
            "channel_28d": _group_by_dim("channel", {"created_date": {"$gte": cutoff_28d}}),
            "channel_all": _group_by_dim("channel", None),
            "page_28d": _group_by_page({"created_date": {"$gte": cutoff_28d}}),
            "page_all": _group_by_page(None),
            "tier_28d": _group_tier_channel({"created_date": {"$gte": cutoff_28d}}),
            "tier_all": _group_tier_channel(None),
        }
    }

    facets = list(MUserAcquisition.objects.aggregate(facet_stage))
    if facets:
        f = facets[0]
        for w in FUNNEL_WINDOWS:
            rows = f.get(f"overall_{w}") or []
            if rows:
                for stage in FUNNEL_STAGES:
                    users_overall[w][stage] = int(rows[0].get(stage, 0))

        for w in BREAKDOWN_WINDOWS:
            for row in f.get(f"channel_{w}") or []:
                ch = row.get("_id") if row.get("_id") in CHANNELS else "direct"
                for stage in FUNNEL_STAGES:
                    by_channel[w][ch][stage] += int(row.get(stage, 0))
            for row in f.get(f"page_{w}") or []:
                page = row.get("_id") if row.get("_id") in TRACKED_PAGES else "other"
                for stage in FUNNEL_STAGES:
                    by_page[w][page][stage] += int(row.get(stage, 0))
            for row in f.get(f"tier_{w}") or []:
                key = row.get("_id") or {}
                tier = key.get("tier")
                ch = key.get("channel") if key.get("channel") in CHANNELS else "direct"
                if tier in PAID_TIERS:
                    paid_by_tier[w][tier][ch] += int(row.get("count", 0))

    # Signed real-money revenue from PaymentHistory (matches apps/monitor/views/newsblur_languages.py:
    # positive charges + negative refund rows are summed together so refunds net accurately).
    revenue_by_channel = {w: {ch: 0 for ch in CHANNELS} for w in BREAKDOWN_WINDOWS}
    revenue_by_page = {w: {p: 0 for p in TRACKED_PAGES} for w in BREAKDOWN_WINDOWS}

    earliest = MUserAcquisition.objects.order_by("created_date").only("created_date").first()
    if earliest and earliest.created_date:
        cohort_start = earliest.created_date - datetime.timedelta(minutes=5)
        payment_rows = list(
            PaymentHistory.objects.filter(
                payment_provider__in=PAYMENT_PROVIDERS,
                user__date_joined__gte=cohort_start,
                payment_date__lte=now,
            )
            .values("user_id")
            .annotate(
                all_dollars=Sum("payment_amount"),
                d28_dollars=Sum("payment_amount", filter=Q(payment_date__gte=cutoff_28d)),
            )
            .order_by()
        )
        if payment_rows:
            user_ids = [row["user_id"] for row in payment_rows]
            acq_map = {}
            chunk_size = 500
            for idx in range(0, len(user_ids), chunk_size):
                chunk = user_ids[idx : idx + chunk_size]
                for doc in MUserAcquisition.objects(user_id__in=chunk).only(
                    "user_id", "channel", "landing_page"
                ):
                    ch = doc.channel if doc.channel in CHANNELS else "direct"
                    raw_page = doc.landing_page if doc.landing_page in TRACKED_PAGES else "other"
                    if ch == "app" and raw_page == "other":
                        raw_page = "app"
                    acq_map[doc.user_id] = (ch, raw_page)
            for row in payment_rows:
                mapped = acq_map.get(row["user_id"])
                if not mapped:
                    continue
                ch, page = mapped
                all_amt = int(row["all_dollars"] or 0)
                d28_amt = int(row["d28_dollars"] or 0)
                revenue_by_channel["all"][ch] += all_amt
                revenue_by_channel["28d"][ch] += d28_amt
                revenue_by_page["all"][page] += all_amt
                revenue_by_page["28d"][page] += d28_amt

    return users_overall, by_channel, by_page, paid_by_tier, revenue_by_channel, revenue_by_page


def seo_funnel_metrics(now=None) -> str:
    """Build Prometheus 0.0.4 exposition text for GSC snapshots and the 4-stage funnel."""
    now = now or datetime.datetime.utcnow()
    lines = []

    # 1. Google Search Console rolling 28-day metrics from latest MGscSnapshot.
    snapshot = MGscSnapshot.objects.order_by("-snapshot_date").first()
    totals = snapshot.totals if snapshot and snapshot.totals else {}
    by_host = snapshot.by_host if snapshot and snapshot.by_host else {}
    by_page_gsc = snapshot.by_page if snapshot and snapshot.by_page else {}
    by_brand_gsc = snapshot.by_brand if snapshot and snapshot.by_brand else {}
    questions = snapshot.questions if snapshot and snapshot.questions else {}
    newsletters = snapshot.newsletters_indexed if snapshot and snapshot.newsletters_indexed else {}
    last_ts = (
        snapshot.collected_at.replace(tzinfo=datetime.timezone.utc).timestamp()
        if snapshot and snapshot.collected_at
        else 0
    )

    lines.extend(
        [
            "# HELP seo_gsc_totals Rolling 28-day Google Search Console impressions, clicks, CTR, and average position by host.",
            "# TYPE seo_gsc_totals gauge",
        ]
    )
    for metric in GSC_CORE_METRICS:
        lines.append(f'seo_gsc_totals{{host="all",metric="{metric}"}} {totals.get(metric, 0)}')
    for host in GSC_HOSTS:
        host_data = by_host.get(host) or {}
        for metric in GSC_CORE_METRICS:
            lines.append(f'seo_gsc_totals{{host="{host}",metric="{metric}"}} {host_data.get(metric, 0)}')

    lines.extend(
        [
            "# HELP seo_gsc_page Rolling 28-day Google Search Console metrics for tracked NewsBlur SEO landing pages.",
            "# TYPE seo_gsc_page gauge",
        ]
    )
    for page in TRACKED_PAGES:
        if page in ("app", "other"):
            continue
        page_data = by_page_gsc.get(page) or {}
        for metric in GSC_CORE_METRICS:
            lines.append(f'seo_gsc_page{{page="{page}",metric="{metric}"}} {page_data.get(metric, 0)}')

    lines.extend(
        [
            "# HELP seo_gsc_brand Rolling 28-day Google Search Console metrics split by branded vs. non-branded queries.",
            "# TYPE seo_gsc_brand gauge",
        ]
    )
    for segment in GSC_BRAND_SEGMENTS:
        seg_data = by_brand_gsc.get(segment) or {}
        for metric in GSC_CORE_METRICS:
            lines.append(f'seo_gsc_brand{{segment="{segment}",metric="{metric}"}} {seg_data.get(metric, 0)}')

    lines.extend(
        [
            "# HELP seo_gsc_questions Rolling 28-day Google Search Console question-query health (noise-filtered).",
            "# TYPE seo_gsc_questions gauge",
        ]
    )
    for metric in GSC_QUESTION_METRICS:
        lines.append(f'seo_gsc_questions{{metric="{metric}"}} {questions.get(metric, 0)}')

    lines.extend(
        [
            "# HELP seo_gsc_newsletters_indexed Private /newsletters/story/ URLs still appearing in Google Search Console (target 0).",
            "# TYPE seo_gsc_newsletters_indexed gauge",
        ]
    )
    for metric in GSC_NEWSLETTER_METRICS:
        lines.append(f'seo_gsc_newsletters_indexed{{metric="{metric}"}} {newsletters.get(metric, 0)}')

    lines.extend(
        [
            "# HELP seo_gsc_last_success_timestamp Unix timestamp of the last successful GSC snapshot.",
            "# TYPE seo_gsc_last_success_timestamp gauge",
            f"seo_gsc_last_success_timestamp {last_ts}",
            "# HELP seo_launch_milestone_timestamp Unix timestamps of major NewsBlur SEO and product launches.",
            "# TYPE seo_launch_milestone_timestamp gauge",
        ]
    )
    for milestone_key, label, ts in SEO_LAUNCH_MILESTONES:
        escaped_label = label.replace("\\", "\\\\").replace('"', '\\"')
        lines.append(
            f'seo_launch_milestone_timestamp{{milestone="{milestone_key}",label="{escaped_label}"}} {ts}'
        )

    # 1b. AEO: AI crawler hits and /llms.txt fetches from Redis.
    bot_totals, bot_windows, ai_page_28d, llms_totals, llms_windows = _collect_aeo_metrics(now)
    lines.extend(
        [
            "# HELP seo_ai_crawler_hits_total Monotonic count of AI crawler fetches of public pages and llms.txt.",
            "# TYPE seo_ai_crawler_hits_total counter",
        ]
    )
    for bot in AI_CRAWLERS:
        lines.append(f'seo_ai_crawler_hits_total{{bot="{bot}"}} {bot_totals[bot]}')

    lines.extend(
        [
            "# HELP seo_ai_crawler_hits_window Rolling AI crawler fetches by bot over 24h, 7d, and 28d.",
            "# TYPE seo_ai_crawler_hits_window gauge",
        ]
    )
    for w in ("24h", "7d", "28d"):
        for bot in AI_CRAWLERS:
            lines.append(f'seo_ai_crawler_hits_window{{window="{w}",bot="{bot}"}} {bot_windows[w][bot]}')

    lines.extend(
        [
            "# HELP seo_ai_crawler_pages_window Rolling 28-day AI crawler fetches per public page.",
            "# TYPE seo_ai_crawler_pages_window gauge",
        ]
    )
    for page in AI_CRAWL_PAGES:
        lines.append(f'seo_ai_crawler_pages_window{{window="28d",page="{page}"}} {ai_page_28d[page]}')

    lines.extend(
        [
            "# HELP seo_llms_txt_requests_total Monotonic count of requests to /llms.txt and /llms-full.txt.",
            "# TYPE seo_llms_txt_requests_total counter",
        ]
    )
    for f in LLMS_FILES:
        lines.append(f'seo_llms_txt_requests_total{{file="{f}"}} {llms_totals[f]}')

    lines.extend(
        [
            "# HELP seo_llms_txt_requests_window Rolling requests to /llms.txt and /llms-full.txt over 24h, 7d, and 28d.",
            "# TYPE seo_llms_txt_requests_window gauge",
        ]
    )
    for w in ("24h", "7d", "28d"):
        for f in LLMS_FILES:
            lines.append(f'seo_llms_txt_requests_window{{window="{w}",file="{f}"}} {llms_windows[w][f]}')

    # 2. Stage 1: Anonymous human public-page visits from Redis.
    page_totals, channel_totals, channel_windows, page_windows = _collect_visit_metrics(now)
    lines.extend(
        [
            "# HELP seo_funnel_visits_total Monotonic count of human anonymous visits to tracked public pages.",
            "# TYPE seo_funnel_visits_total counter",
        ]
    )
    for page in TRACKED_PAGES:
        lines.append(f'seo_funnel_visits_total{{page="{page}"}} {page_totals[page]}')

    lines.extend(
        [
            "# HELP seo_funnel_channel_visits_total Monotonic count of human anonymous visits by acquisition channel.",
            "# TYPE seo_funnel_channel_visits_total counter",
        ]
    )
    for ch in CHANNELS:
        lines.append(f'seo_funnel_channel_visits_total{{channel="{ch}"}} {channel_totals[ch]}')

    lines.extend(
        [
            "# HELP seo_funnel_visits_window Rolling human anonymous visits by channel over 24h, 7d, and 28d.",
            "# TYPE seo_funnel_visits_window gauge",
        ]
    )
    for w in ("24h", "7d", "28d"):
        for ch in CHANNELS:
            lines.append(f'seo_funnel_visits_window{{window="{w}",channel="{ch}"}} {channel_windows[w][ch]}')

    lines.extend(
        [
            "# HELP seo_funnel_page_visits_window Rolling 28-day human anonymous visits per tracked landing page.",
            "# TYPE seo_funnel_page_visits_window gauge",
        ]
    )
    for page in TRACKED_PAGES:
        lines.append(
            f'seo_funnel_page_visits_window{{window="28d",page="{page}"}} {page_windows["28d"][page]}'
        )

    # 3. Stages 2-4: Signups, Activations, Paid Tiers, and Signed-Ledger Revenue.
    (
        users_overall,
        by_channel,
        by_page,
        paid_by_tier,
        revenue_by_channel,
        revenue_by_page,
    ) = _collect_funnel_metrics(now)

    lines.extend(
        [
            "# HELP seo_funnel_users Attributed users reaching signup, activated, and paid stages by signup cohort window.",
            "# TYPE seo_funnel_users gauge",
        ]
    )
    for w in FUNNEL_WINDOWS:
        for stage in FUNNEL_STAGES:
            lines.append(f'seo_funnel_users{{window="{w}",stage="{stage}"}} {users_overall[w][stage]}')

    lines.extend(
        [
            "# HELP seo_funnel_by_channel Attributed users by acquisition channel and funnel stage.",
            "# TYPE seo_funnel_by_channel gauge",
        ]
    )
    for w in BREAKDOWN_WINDOWS:
        for ch in CHANNELS:
            for stage in FUNNEL_STAGES:
                lines.append(
                    f'seo_funnel_by_channel{{window="{w}",channel="{ch}",stage="{stage}"}} {by_channel[w][ch][stage]}'
                )

    lines.extend(
        [
            "# HELP seo_funnel_by_page Attributed users by first-touch landing page and funnel stage.",
            "# TYPE seo_funnel_by_page gauge",
        ]
    )
    for w in BREAKDOWN_WINDOWS:
        for page in TRACKED_PAGES:
            for stage in FUNNEL_STAGES:
                lines.append(
                    f'seo_funnel_by_page{{window="{w}",page="{page}",stage="{stage}"}} {by_page[w][page][stage]}'
                )

    lines.extend(
        [
            "# HELP seo_funnel_paid_by_tier Paid conversions broken down by tier and acquisition channel.",
            "# TYPE seo_funnel_paid_by_tier gauge",
        ]
    )
    for w in BREAKDOWN_WINDOWS:
        for tier in PAID_TIERS:
            for ch in CHANNELS:
                lines.append(
                    f'seo_funnel_paid_by_tier{{window="{w}",tier="{tier}",channel="{ch}"}} {paid_by_tier[w][tier][ch]}'
                )

    lines.extend(
        [
            "# HELP seo_funnel_revenue_dollars Signed whole-dollar PaymentHistory net revenue attributed by channel.",
            "# TYPE seo_funnel_revenue_dollars gauge",
        ]
    )
    for w in BREAKDOWN_WINDOWS:
        for ch in CHANNELS:
            lines.append(
                f'seo_funnel_revenue_dollars{{window="{w}",channel="{ch}"}} {revenue_by_channel[w][ch]}'
            )

    lines.extend(
        [
            "# HELP seo_funnel_revenue_by_page_dollars Signed whole-dollar PaymentHistory net revenue attributed by landing page.",
            "# TYPE seo_funnel_revenue_by_page_dollars gauge",
        ]
    )
    for w in BREAKDOWN_WINDOWS:
        for page in TRACKED_PAGES:
            lines.append(
                f'seo_funnel_revenue_by_page_dollars{{window="{w}",page="{page}"}} {revenue_by_page[w][page]}'
            )

    return "\n".join(lines) + "\n"


class SeoFunnel(View):
    def get(self, request):
        data = MStatistics.get(
            "seo_funnel:v1",
            seo_funnel_metrics,
            set_default=True,
            expiration_sec=300,
        )
        return HttpResponse(data, content_type="text/plain; version=0.0.4; charset=utf-8")
