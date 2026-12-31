"""Prometheus metrics for Daily Briefing reader adoption and generation volume.

Exposed at `/monitor/briefing` and scraped every 5 minutes by Prometheus
(apps/monitor/views/newsblur_briefing.py).
"""

import datetime

from django.shortcuts import render
from django.views import View

from apps.briefing.models import MBriefing, MBriefingPreferences
from apps.statistics.models import MStatistics

CACHE_KEY = "monitor:briefing:v1"
CACHE_EXPIRATION_SEC = 5 * 60


def collect_briefing_metrics(now=None):
    now = now or datetime.datetime.utcnow()
    periods = {
        "daily": now - datetime.timedelta(days=1),
        "weekly": now - datetime.timedelta(days=7),
        "monthly": now - datetime.timedelta(days=30),
    }
    stats = {
        "enabled_users": MBriefingPreferences.objects.filter(enabled=True).count(),
        "active_users": {},
        "briefings_generated": {},
    }
    for period, cutoff in periods.items():
        qs = MBriefing.objects.filter(status="complete", briefing_date__gte=cutoff)
        stats["active_users"][period] = len(qs.distinct("user_id"))
        stats["briefings_generated"][period] = qs.count()
    return stats


class BriefingUsage(View):
    def get(self, request):
        stats = MStatistics.get(
            CACHE_KEY,
            collect_briefing_metrics,
            set_default=True,
            expiration_sec=CACHE_EXPIRATION_SEC,
        )

        chart_name = "briefing_usage"
        chart_type = "gauge"
        formatted_data = {
            "enabled_users": f'{chart_name}{{metric="enabled_users"}} {stats["enabled_users"]}',
        }
        for period in ("daily", "weekly", "monthly"):
            active_val = stats["active_users"][period]
            generated_val = stats["briefings_generated"][period]
            formatted_data[
                f"active_users_{period}"
            ] = f'{chart_name}{{metric="active_users",period="{period}"}} {active_val}'
            formatted_data[
                f"briefings_generated_{period}"
            ] = f'{chart_name}{{metric="briefings_generated",period="{period}"}} {generated_val}'

        context = {
            "data": formatted_data,
            "chart_name": chart_name,
            "chart_type": chart_type,
        }
        return render(request, "monitor/prometheus_data.html", context, content_type="text/plain")
