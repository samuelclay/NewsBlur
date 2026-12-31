"""Admission for reader-initiated feed refreshes in reader/views.py and rss_feeds/views.py."""

import math
import re
import time
from threading import Lock

from django.core.cache import cache
from django.http import HttpResponseForbidden

from utils.ratelimit import ratelimit

# Ordinary reader apps can also use API sessions. Treat script identifiers, blank agents
# and secret-token requests as automation. Every client shares the same per-account limits.
SCRIPT_AGENT = re.compile(
    r"\b(?:curl|wget|httpie|python-requests|python-urllib|urllib3|httpx|python-httpx|aiohttp|"
    r"go-http-client|node-fetch|axios|undici|scrapy|newsblur-cli|playwright|headlesschrome|postmanruntime)\b",
    re.IGNORECASE,
)
MINUTE_LIMIT = 10
HOUR_LIMIT = 20

# utils/insta_fetch.py keeps just the last 20 admissions, newest first. The tenth and
# twentieth timestamps tell us when both windows will be open. Redis supplies the clock
# and makes the decision and write indivisible across app servers, including tied times.
ADMIT_FETCH = """
redis.replicate_commands()
local clock = redis.call('TIME')
local now = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2]) / 1000)
local function wait_for(limit, seconds)
    local stamp = redis.call('LINDEX', KEYS[1], limit - 1)
    if not stamp then return 0 end
    return math.ceil((tonumber(stamp) - now) / 1000 + seconds)
end
local delay = math.max(wait_for(tonumber(ARGV[1]), 60), wait_for(tonumber(ARGV[2]), 3600))
if delay > 0 then return delay end
redis.call('LPUSH', KEYS[1], now)
redis.call('LTRIM', KEYS[1], 0, tonumber(ARGV[2]) - 1)
redis.call('EXPIRE', KEYS[1], 3600)
return 0
"""

_local_lock = Lock()
_limiter = ratelimit()


def _reserve_fetch(user_id):
    key = "insta-fetch:%s" % user_id
    client = _limiter.redis_client()
    if client is not None:
        return client.eval(ADMIT_FETCH, 1, cache.make_key(key), MINUTE_LIMIT, HOUR_LIMIT)

    # Local-memory caches only have to serialize callers in this process.
    with _local_lock:
        now = time.time()
        history = cache.get(key, [])
        minute = history[MINUTE_LIMIT - 1] + 60 if len(history) >= MINUTE_LIMIT else 0
        hour = history[HOUR_LIMIT - 1] + 3600 if len(history) >= HOUR_LIMIT else 0
        wait = math.ceil(max(minute, hour) - now)
        if wait > 0:
            return wait
        cache.set(key, [now] + history[: HOUR_LIMIT - 1], timeout=3600)
        return 0


def insta_fetch_denial(request):
    """Call after get_user() has resolved any token, before scheduling or changing the feed."""
    # utils/user_functions.py returns the homepage reader for guests. Only request.user
    # identifies the caller actually making this refresh.
    user = request.user
    if not user.is_authenticated or not user.is_active:
        return HttpResponseForbidden()
    agent = request.META.get("HTTP_USER_AGENT", "").strip()
    if not user.profile.paid_plan and (
        request.GET.get("secret_token")
        or request.POST.get("secret_token")
        or not agent
        or SCRIPT_AGENT.search(agent)
    ):
        return HttpResponseForbidden()
    wait = _reserve_fetch(user.pk)
    if wait:
        return _limiter.disallowed(request, retry_after=wait)
    return None
