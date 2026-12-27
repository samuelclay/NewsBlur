"""Prometheus gauges for the Kasaro traffic counters written by utils/kasaro.py."""

from datetime import date, datetime, time, timedelta

import redis
from django.conf import settings
from django.http import HttpResponse
from prometheus_client import generate_latest
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.exposition import CONTENT_TYPE_LATEST

from apps.oauth.usage import metrics_authorized

# Kasaro credits are decimal GB. The proxy credential has no billing API access.
START = date(2026, 12, 25)
END = date(2027, 2, 23)
ALLOWANCE = 250_000_000_000
# The two HTTPS controls measured 14-15 KB above the raw body per connection.
# Allow for a handshake on failures and on requests before socket metering shipped.
UNMETERED_OVERHEAD = 16 * 1024
utcnow = datetime.utcnow


def _text(value):
    return value.decode() if isinstance(value, bytes) else value


def kasaro_usage(request):
    if not metrics_authorized(request):
        return HttpResponse(status=403)

    return HttpResponse(generate_latest(KasaroCollector()), content_type=CONTENT_TYPE_LATEST)


class KasaroCollector:
    # Gauge writes to the multiprocess store in config/gunicorn_conf.py even with
    # a private registry. Metric families belong only to this authenticated scrape.
    def collect(self):
        now = utcnow()
        today = now.date()
        db = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        # Compare the grant total with the last six full UTC days plus today. A single
        # pipeline keeps the cost to one round trip regardless of the day of the grant.
        # Today's keys also supply the live panels outside the grant period.
        prior_days = (min(today, END) - START).days
        days = [START + timedelta(days=i) for i in range(prior_days)] + [today]
        pipe = db.pipeline(transaction=False)
        for day in days:
            for key in ("kasaroCalls", "kasaroBytes", "kasaroTraffic"):
                pipe.hgetall(f"{key}:{day}")
        pipe.zrevrange(f"kasaroDomainBytes:{today}", 0, 9, withscores=True)
        pipe.zrevrange(f"kasaroForbidden:{today}", 0, 9, withscores=True)
        results = iter(pipe.execute())

        used = recent_usage = 0
        first_activity = today
        for day in days:
            calls, sizes, traffic = next(results), next(results), next(results)
            traffic = {_text(k): int(v) for k, v in traffic.items()}
            unmetered = max(0, sum(map(int, calls.values())) - traffic.get("measured", 0))
            estimated = (
                sum(map(int, sizes.values())) + traffic.get("overhead", 0) + unmetered * UNMETERED_OVERHEAD
            )
            if START <= day < END:
                used += estimated
                if estimated:
                    first_activity = min(first_activity, day)
                if (today - day).days <= 6:
                    recent_usage += estimated

        seconds_left = max(0, (datetime.combine(END, time.min) - now).total_seconds())
        recent = max(first_activity, today - timedelta(days=6))
        elapsed = max(3600, (now - datetime.combine(recent, time.min)).total_seconds())
        remaining = max(0, ALLOWANCE - used) if START <= today < END else 0

        yield GaugeMetricFamily("kasaro_allowance_bytes", "Traffic in the promotional grant.", ALLOWANCE)
        yield GaugeMetricFamily(
            "kasaro_estimated_used_bytes", "Estimated two-way traffic during the grant.", used
        )
        yield GaugeMetricFamily(
            "kasaro_estimated_remaining_bytes", "Estimated credit left, zero after expiry.", remaining
        )
        yield GaugeMetricFamily("kasaro_seconds_left", "Time remaining on the grant.", seconds_left)
        yield GaugeMetricFamily(
            "kasaro_forecast_bytes",
            "Projected total traffic at expiry using recent consumption.",
            used + recent_usage * seconds_left / elapsed,
        )
        yield GaugeMetricFamily(
            "kasaro_estimated_daily_bytes",
            "Daily pace over six previous UTC days and today.",
            recent_usage * 86400 / elapsed,
        )
        yield GaugeMetricFamily("kasaro_estimated_today_bytes", "Estimated two-way traffic today.", estimated)
        yield GaugeMetricFamily(
            "kasaro_unmetered_today", "Requests using the fallback overhead estimate today.", unmetered
        )
        requests = GaugeMetricFamily(
            "kasaro_requests_today", "Proxy requests by caller and response.", labels=["source", "status"]
        )
        for key, value in calls.items():
            source, status = _text(key).split(":", 1)
            requests.add_metric([source, status], int(value))
        yield requests

        payload = GaugeMetricFamily(
            "kasaro_payload_today_bytes", "Raw downloaded HTTP bodies by caller.", labels=["source"]
        )
        for source, value in sizes.items():
            payload.add_metric([_text(source)], int(value))
        yield payload

        for name, help_text in (
            ("kasaro_host_payload_today_bytes", "Largest ten hosts by raw response body bytes."),
            ("kasaro_host_forbidden_today", "Ten hosts returning the most 403 responses today."),
        ):
            hosts = GaugeMetricFamily(name, help_text, labels=["host"])
            for host, value in next(results):
                hosts.add_metric([_text(host)], value)
            yield hosts
