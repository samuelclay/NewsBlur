"""Residential backup for public feeds and pages when ScrapingBee fails."""

import re
import time
from contextlib import contextmanager
from datetime import date
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

import httpx
import redis
from django.conf import settings

from utils import log as logging
from utils.url_safety import (
    MAX_REDIRECTS,
    UnsafeUrlError,
    requests_response_from_httpx,
    validate_public_url,
)

KASARO_SKIP_STATUSES = (401, 404, 410, 429, 451)
MAX_RESPONSE_BYTES = 10 * 1024 * 1024
PRIVATE_PARAM = re.compile(
    r"token|secret|password|passwd|passkey|auth(?!or)|signature|session|api[_-]?key|^(key|sig|code|hash|pw|pass|pwd)$",
    re.I,
)
PRIVATE_PATH = re.compile(
    r"/(?:private|login|secret|token|folder_rss|user_rss|starred_rss)(?:[./_-]|$)"
    r"|(?:^|/)[a-f0-9-]{32,}(?:[./]|$)|/[a-z0-9_]{35,}(?:[./]|$)",
    re.I,
)


def scrapingbee_origin_status(response):
    """A bare 401 or 429 is from ScrapingBee. Only the header reports the publisher's status."""
    try:
        return int(response.headers.get("Spb-initial-status-code"))
    except (ValueError, TypeError):
        return None


@contextmanager
def _metered_get(client, url, source, headers, timeout):
    """Count each hop, including failed connections. HTTPX counts raw body bytes before decoding."""
    response = None
    try:
        with client.stream("GET", url, headers=headers, timeout=timeout) as response:
            yield response
    finally:
        # Keep bandwidth separate from the credit budgets in apps/statistics/rscrapingbee.py.
        status = response.status_code if response is not None else "error"
        size = response.num_bytes_downloaded if response is not None else 0
        today = date.today()
        calls, sizes, hosts = f"kasaroCalls:{today}", f"kasaroBytes:{today}", f"kasaroDomainBytes:{today}"
        try:
            pipe = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL).pipeline()
            pipe.hincrby(calls, f"{source}:{status}", 1)
            pipe.hincrby(sizes, source, size)
            pipe.zincrby(hosts, size, urlsplit(url).hostname)
            for key in (calls, sizes, hosts):
                pipe.expire(key, 35 * 86400)
            pipe.execute()
        except redis.RedisError:
            logging.debug("   ***> Kasaro statistics unavailable")


def _public_destination(url):
    # utils/url_safety.py checks DNS and reserved addresses. Only use TLS to a public
    # website and exclude personal feed links and restricted government destinations.
    parsed = urlsplit(validate_public_url(url))
    host = parsed.hostname.rstrip(".")
    return (
        parsed.scheme == "https"
        and parsed.port in (None, 443)
        and parsed.username is None
        and not host.endswith((".gov", ".mil", ".bank"))
        and ".gov." not in host
        and not PRIVATE_PATH.search(unquote(parsed.path))
        and not any(PRIVATE_PARAM.search(name) for name, _ in parse_qsl(parsed.query, keep_blank_values=True))
    )


def fetch_kasaro(url, *, source, headers=None, feed=None):
    """Return the origin response or None. Never put the proxy key in a URL or a log."""
    from apps.rss_feeds.text_importer import is_blocked_response

    key = getattr(settings, "KASARO_API_KEY", None)
    if not key or not url or (feed is not None and feed.is_private_branch):
        return None

    # utils/kasaro.py: a residential exit must never see plaintext content. For an
    # old http feed try its HTTPS counterpart, but never follow a downgrade.
    if url.startswith("http://"):
        url = "https://" + url[7:]
    allowed = {"accept", "accept-encoding", "user-agent", "if-none-match", "if-modified-since"}
    headers = {k: v for k, v in (headers or {}).items() if k.lower() in allowed}
    headers.setdefault("User-Agent", "NewsBlur Feed Fetcher (https://newsblur.com)")
    deadline = time.monotonic() + 12
    try:
        if not _public_destination(url):
            return None
        proxy = httpx.Proxy("https://proxy.kasaro.com:443", auth=("v1_rotate", key))
        with httpx.Client(proxy=proxy, trust_env=False, follow_redirects=False) as client:
            for _ in range(MAX_REDIRECTS + 1):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                with _metered_get(client, url, source, headers, remaining) as response:
                    if response.has_redirect_location:
                        next_url = urljoin(str(response.url), response.headers["location"])
                        if not _public_destination(next_url):
                            return None
                        client.cookies.clear()
                        if urlsplit(next_url).hostname != urlsplit(url).hostname:
                            headers = {k: v for k, v in headers.items() if not k.lower().startswith("if-")}
                        url = next_url
                        continue

                    logging.debug("   ---> Kasaro %s returned %s" % (source, response.status_code))
                    if response.status_code == 304 and any(k.lower().startswith("if-") for k in headers):
                        return requests_response_from_httpx(response, b"")
                    if response.status_code != 200:
                        return None
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if len(body) + len(chunk) > MAX_RESPONSE_BYTES or time.monotonic() > deadline:
                            return None
                        body.extend(chunk)
                    if not body:
                        return None
                    page = requests_response_from_httpx(response, bytes(body))
                    if is_blocked_response(page):
                        return None
                    logging.debug("   ---> Kasaro %s received %s bytes" % (source, len(body)))
                    return page
    except (UnsafeUrlError, httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:
        logging.debug("   ***> Kasaro %s failed: %s" % (source, type(exc).__name__))
    return None
