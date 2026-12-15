import json

import redis
from django.conf import settings
from django.db.models import Q
from django.shortcuts import render
from django.views import View

from apps.analyzer import ai_credits
from apps.profile.models import Profile
from apps.reader.models import UserSubscription
from utils.twitter_fetcher import FEED_STATE_KEY, is_x_user_address
from utils.x_api import EVENT_NAMES, MILLS_PER_CENT, SCHEDULED, SPEND_KINDS, XApiBudget

MICRODOLLARS_PER_CENT = 10_000.0
PLANS = ("free", "premium", "archive", "pro")


def _plan_name(profile):
    # Premium Pro sets is_archive too, so check highest tier first (newsblur_x_api.py).
    if profile.is_pro:
        return "pro"
    if profile.is_archive:
        return "archive"
    if profile.is_premium:
        return "premium"
    return "free"


class XApiUsage(View):
    def get(self, request):
        """Prometheus metrics for X API v2 budget, events, active feeds, usage-billing readers,
        and reader-billed revenue vs wholesale cost (apps/monitor/views/newsblur_x_api.py)."""
        chart_name = "x_api"
        formatted_data = {}

        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        budget = XApiBudget(r=r)
        usage = budget.usage()
        background_mills, background_posts = budget.caps(SCHEDULED, usage)
        monthly = {
            "cents_used": usage["mills"] / float(MILLS_PER_CENT),
            "cents_limit": usage["limit_mills"] / float(MILLS_PER_CENT),
            "cents_background_cap": background_mills / float(MILLS_PER_CENT),
            "posts_used": usage["posts"],
            "posts_limit": usage["post_limit"],
            "posts_background_cap": background_posts,
            "users_used": usage["users"],
            "media_used": usage["media"],
            "requests_used": usage["requests"],
            "credits_exhausted": int(budget.credits_exhausted()),
        }
        for name, value in monthly.items():
            formatted_data[name] = (
                f'{chart_name}{{metric="{name}"}} {value:.1f}'
                if isinstance(value, float)
                else f'{chart_name}{{metric="{name}"}} {value}'
            )

        spend = budget.spend()
        for kind in SPEND_KINDS:
            for unit in ("requests", "posts", "users", "media"):
                value = spend["%s_%s" % (kind, unit)]
                formatted_data[
                    f"today_{kind}_{unit}"
                ] = f'{chart_name}{{metric="today_{unit}",kind="{kind}"}} {value}'
            cents_today = spend["%s_mills" % kind] / float(MILLS_PER_CENT)
            formatted_data[
                f"today_{kind}_cents"
            ] = f'{chart_name}{{metric="today_cents",kind="{kind}"}} {cents_today:.1f}'

            last_req, last_mills, last_posts, last_users, last_media = budget.last_day_spend(kind)
            formatted_data[
                f"last_day_{kind}_requests"
            ] = f'{chart_name}{{metric="last_day_requests",kind="{kind}"}} {last_req:.0f}'
            formatted_data[
                f"last_day_{kind}_posts"
            ] = f'{chart_name}{{metric="last_day_posts",kind="{kind}"}} {last_posts:.0f}'
            formatted_data[
                f"last_day_{kind}_users"
            ] = f'{chart_name}{{metric="last_day_users",kind="{kind}"}} {last_users:.0f}'
            formatted_data[
                f"last_day_{kind}_media"
            ] = f'{chart_name}{{metric="last_day_media",kind="{kind}"}} {last_media:.0f}'
            formatted_data[
                f"last_day_{kind}_cents"
            ] = f'{chart_name}{{metric="last_day_cents",kind="{kind}"}} {last_mills / float(MILLS_PER_CENT):.1f}'

        projected_mills, projected_posts = budget.projected_month()
        formatted_data[
            "projected_month_cents"
        ] = f'{chart_name}{{metric="projected_month_cents"}} {projected_mills / float(MILLS_PER_CENT):.1f}'
        formatted_data[
            "projected_month_posts"
        ] = f'{chart_name}{{metric="projected_month_posts"}} {projected_posts:.0f}'

        today_events = budget.events()
        last_day_events = budget.last_day_events()
        for event_name in EVENT_NAMES:
            formatted_data[
                f"today_event_{event_name}"
            ] = f'{chart_name}{{metric="today_events",event="{event_name}"}} {today_events[event_name]}'
            formatted_data[
                f"last_day_event_{event_name}"
            ] = f'{chart_name}{{metric="last_day_events",event="{event_name}"}} {last_day_events[event_name]:.0f}'

        credits = budget.cached_credits()
        if isinstance(credits, dict) and credits.get("total_balance") is not None:
            try:
                balance = float(credits["total_balance"])
                formatted_data[
                    "credit_balance_usd"
                ] = f'{chart_name}{{metric="credit_balance_usd"}} {balance:.4f}'
            except (TypeError, ValueError):
                pass

        formatted_data.update(self._subscription_and_billing_lines(chart_name, r))

        context = {
            "data": formatted_data,
            "chart_name": chart_name,
            "chart_type": "gauge",
        }
        return render(request, "monitor/prometheus_data.html", context, content_type="text/plain")

    def _subscription_and_billing_lines(self, chart_name, feed_update_redis):
        """Active X user feeds, paused legacy Twitter feeds, usage-billing subscribers by plan,
        and monthly reader-billed revenue. Scoped to the small set of usage-billing profiles so
        Postgres never scans the full Feed table (apps/monitor/views/newsblur_x_api.py)."""
        lines = {}
        billed_profiles = list(
            Profile.objects.filter(is_usage_billing=True)
            .exclude(stripe_id__isnull=True)
            .exclude(stripe_id="")
            .only(
                "user_id",
                "is_premium",
                "is_archive",
                "is_pro",
                "is_usage_billing",
                "stripe_id",
                "usage_billing_limit",
                "timezone",
            )
        )
        profiles_by_id = {p.user_id: p for p in billed_profiles}
        lines[
            "users_usage_billing_total"
        ] = f'{chart_name}{{metric="users_usage_billing_total"}} {len(billed_profiles)}'

        candidate_subs = []
        candidate_feeds = {}
        if profiles_by_id:
            x_address_filter = Q(feed__feed_address__icontains="x.com/") | Q(
                feed__feed_address__icontains="twitter.com/"
            )
            sub_rows = (
                UserSubscription.objects.filter(user_id__in=profiles_by_id.keys(), active=True)
                .filter(x_address_filter)
                .values_list(
                    "user_id",
                    "feed_id",
                    "feed__feed_address",
                    "feed__has_feed_exception",
                    "feed__fetched_once",
                )
            )
            for user_id, feed_id, feed_address, has_feed_exception, fetched_once in sub_rows:
                if not is_x_user_address(feed_address):
                    continue
                candidate_subs.append((user_id, feed_id))
                candidate_feeds[feed_id] = (bool(has_feed_exception), bool(fetched_once))

        # Mirror TwitterFetcher._authorize_fetch (utils/twitter_fetcher.py): pre-v2 legacy feeds
        # stay paused until refreshed or re-added, so count them separately from live X feeds.
        fetch_legacy = bool(getattr(settings, "X_API_FETCH_LEGACY_FEEDS", False))
        enabled_feed_ids = set()
        if candidate_feeds:
            ordered_fids = list(candidate_feeds.keys())
            state_pipe = feed_update_redis.pipeline(transaction=False)
            for fid in ordered_fids:
                state_pipe.get(FEED_STATE_KEY % fid)
            raw_states = state_pipe.execute()
            for fid, raw_state in zip(ordered_fids, raw_states):
                _has_exc, fetched_once = candidate_feeds[fid]
                is_enabled = fetch_legacy or not fetched_once
                if not is_enabled and raw_state:
                    try:
                        decoded = raw_state.decode() if isinstance(raw_state, bytes) else raw_state
                        parsed = json.loads(decoded)
                        is_enabled = isinstance(parsed, dict) and bool(parsed.get("enabled"))
                    except (UnicodeDecodeError, ValueError):
                        is_enabled = False
                if is_enabled:
                    enabled_feed_ids.add(fid)

        active_feed_ids = set()
        errored_feed_ids = set()
        legacy_paused_feed_ids = set()
        users_with_x = set()
        active_subs = 0

        for user_id, feed_id in candidate_subs:
            if feed_id in enabled_feed_ids:
                active_subs += 1
                active_feed_ids.add(feed_id)
                users_with_x.add(user_id)
                if candidate_feeds[feed_id][0]:
                    errored_feed_ids.add(feed_id)
            else:
                legacy_paused_feed_ids.add(feed_id)

        active_feed_count = len(active_feed_ids)
        avg_subs = (active_subs / float(active_feed_count)) if active_feed_count else 0.0
        lines["active_feeds"] = f'{chart_name}{{metric="active_feeds"}} {active_feed_count}'
        lines[
            "active_feeds_errored"
        ] = f'{chart_name}{{metric="active_feeds_errored"}} {len(errored_feed_ids)}'
        lines[
            "legacy_paused_feeds"
        ] = f'{chart_name}{{metric="legacy_paused_feeds"}} {len(legacy_paused_feed_ids)}'
        lines["active_subscriptions"] = f'{chart_name}{{metric="active_subscriptions"}} {active_subs}'
        lines["avg_subs_per_feed"] = f'{chart_name}{{metric="avg_subs_per_feed"}} {avg_subs:.2f}'

        users_by_plan = {plan: 0 for plan in PLANS}
        for user_id in users_with_x:
            users_by_plan[_plan_name(profiles_by_id[user_id])] += 1
        for plan in PLANS:
            lines[
                f"users_with_x_feeds_{plan}"
            ] = f'{chart_name}{{metric="users_with_x_feeds",plan="{plan}"}} {users_by_plan[plan]}'

        billing = ai_credits.x_month_summary(billed_profiles)
        users_at_limit = len(users_with_x & billing["at_limit_user_ids"])
        billed_cents = billing["micro"] / MICRODOLLARS_PER_CENT
        overage_cents = billing["overage_micro"] / MICRODOLLARS_PER_CENT
        included_cents = billing["included_micro"] / MICRODOLLARS_PER_CENT
        # newsblur_x_api.py: A credit is a cent, so billed_x_credits counts whole cents billed.
        billed_credits = billing["micro"] // ai_credits.MICRODOLLARS_PER_CREDIT

        lines[
            "users_spending_x_month"
        ] = f'{chart_name}{{metric="users_spending_x_month"}} {billing["users_spending"]}'
        lines["users_at_limit"] = f'{chart_name}{{metric="users_at_limit"}} {users_at_limit}'
        lines["billed_x_cents"] = f'{chart_name}{{metric="billed_x_cents"}} {billed_cents:.2f}'
        lines[
            "billed_x_overage_cents"
        ] = f'{chart_name}{{metric="billed_x_overage_cents"}} {overage_cents:.2f}'
        lines[
            "billed_x_included_cents"
        ] = f'{chart_name}{{metric="billed_x_included_cents"}} {included_cents:.2f}'
        lines["billed_x_credits"] = f'{chart_name}{{metric="billed_x_credits"}} {billed_credits}'
        lines["billed_x_posts"] = f'{chart_name}{{metric="billed_x_posts"}} {billing["posts"]}'
        lines[
            "billed_x_media_posts"
        ] = f'{chart_name}{{metric="billed_x_media_posts"}} {billing["media_posts"]}'
        lines[
            "billed_x_quoted_posts"
        ] = f'{chart_name}{{metric="billed_x_quoted_posts"}} {billing["quoted_posts"]}'
        lines["billed_x_lookups"] = f'{chart_name}{{metric="billed_x_lookups"}} {billing["lookups"]}'
        return lines
