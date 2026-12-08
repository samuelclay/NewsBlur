import redis
from django.conf import settings
from django.shortcuts import render
from django.views import View

from utils.x_api import MILLS_PER_CENT, SCHEDULED, SPEND_KINDS, XApiBudget


class XApiUsage(View):
    def get(self, request):
        """Prometheus metrics for the X API v2 pay-per-use budget (utils/x_api.py)."""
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
            for unit in ("requests", "posts", "users"):
                value = spend["%s_%s" % (kind, unit)]
                formatted_data[
                    f"today_{kind}_{unit}"
                ] = f'{chart_name}{{metric="today_{unit}",kind="{kind}"}} {value}'
            cents_today = spend["%s_mills" % kind] / float(MILLS_PER_CENT)
            formatted_data[
                f"today_{kind}_cents"
            ] = f'{chart_name}{{metric="today_cents",kind="{kind}"}} {cents_today:.1f}'

            last_req, last_mills, last_posts, last_users = budget.last_day_spend(kind)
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
                f"last_day_{kind}_cents"
            ] = f'{chart_name}{{metric="last_day_cents",kind="{kind}"}} {last_mills / float(MILLS_PER_CENT):.1f}'

        projected_mills, projected_posts = budget.projected_month()
        formatted_data[
            "projected_month_cents"
        ] = f'{chart_name}{{metric="projected_month_cents"}} {projected_mills / float(MILLS_PER_CENT):.1f}'
        formatted_data[
            "projected_month_posts"
        ] = f'{chart_name}{{metric="projected_month_posts"}} {projected_posts:.0f}'

        credits = budget.cached_credits()
        if isinstance(credits, dict) and credits.get("total_balance") is not None:
            try:
                balance = float(credits["total_balance"])
                formatted_data[
                    "credit_balance_usd"
                ] = f'{chart_name}{{metric="credit_balance_usd"}} {balance:.4f}'
            except (TypeError, ValueError):
                pass

        context = {
            "data": formatted_data,
            "chart_name": chart_name,
            "chart_type": "gauge",
        }
        return render(request, "monitor/prometheus_data.html", context, content_type="text/plain")
