"""Prometheus metrics for story search indexing state and active search readers.

Exposed at `/monitor/user-searches` (apps/monitor/views/newsblur_user_searches.py).
"""

import datetime

from django.shortcuts import render
from django.views import View

from apps.search.models import MUserSearch
from apps.statistics.models import MStatistics

ACTIVE_CACHE_KEY = "monitor:user_searches_active:v1"
ACTIVE_CACHE_EXPIRATION_SEC = 5 * 60


def _active_search_readers(now=None):
    now = now or datetime.datetime.now()
    return {
        "active_24h": MUserSearch.objects.filter(
            last_search_date__gte=now - datetime.timedelta(days=1)
        ).count(),
        "active_7d": MUserSearch.objects.filter(
            last_search_date__gte=now - datetime.timedelta(days=7)
        ).count(),
        "active_30d": MUserSearch.objects.filter(
            last_search_date__gte=now - datetime.timedelta(days=30)
        ).count(),
    }


class UserSearches(View):
    def get(self, request):
        active = MStatistics.get(
            ACTIVE_CACHE_KEY,
            _active_search_readers,
            set_default=True,
            expiration_sec=ACTIVE_CACHE_EXPIRATION_SEC,
        )
        data = {
            "total": MUserSearch.objects.count(),
            "subscriptions_indexed": MUserSearch.objects.filter(subscriptions_indexed=True).count(),
            "subscriptions_indexing": MUserSearch.objects.filter(subscriptions_indexing=True).count(),
            "discover_indexed": MUserSearch.objects.filter(discover_indexed=True).count(),
            "discover_indexing": MUserSearch.objects.filter(discover_indexing=True).count(),
            "active_24h": active["active_24h"],
            "active_7d": active["active_7d"],
            "active_30d": active["active_30d"],
        }

        chart_name = "user_searches"
        chart_type = "counter"

        formatted_data = {}
        for k, v in data.items():
            formatted_data[k] = f'{chart_name}{{status="{k}"}} {v}'

        context = {
            "data": formatted_data,
            "chart_name": chart_name,
            "chart_type": chart_type,
        }
        return render(request, "monitor/prometheus_data.html", context, content_type="text/plain")
