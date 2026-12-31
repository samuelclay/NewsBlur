"""Read-only feed directory. Publisher checks run in management/commands/feed_directory.py."""

import hashlib
import re
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.db.models import Exists, OuterRef
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_variables
from django.views.decorators.http import require_safe

from apps.discover.models import FeedDirectoryAccess, PopularFeed, VerifiedFeed
from apps.reader import feed_auth
from apps.rss_feeds.models import Feed

# feed_directory.py: restrict both sources to plain web addresses. Omit query
# strings, userinfo, escapes, fragments and ports rather than rewriting a URL.
WEB_ADDRESS = re.compile(
    r"https?://(?P<host>(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63})(?:/[\w./~-]*)?",
    re.ASCII | re.IGNORECASE,
)
PRIVATE_ADDRESS = re.compile(
    r"(?:^|[./_-])(?:auth|key|apikey|secret|password|private|token|inbox|personal|session|notifications)"
    r"(?:[./_-]|$)|[a-z0-9]{24,}|[a-f0-9]{16,}|[a-f0-9]{8}-[a-f0-9]{4}-",
    re.IGNORECASE,
)


def public_host(address):
    match = WEB_ADDRESS.fullmatch(address)
    if not match or PRIVATE_ADDRESS.search(address):
        return None
    host = match["host"].lower()
    if host == "uptimerobot.com" or host.endswith((".uptimerobot.com", ".internal", ".local", ".localhost")):
        return None
    return host


def catalog():
    # Only expose the curated address, never a replacement URL from the linked feed.
    return PopularFeed.objects.filter(
        is_active=True, feed_type="rss", feed__branch_from_feed__isnull=True
    ).exclude(feed__feed_address__startswith=feed_auth.PREFIX)


def eligible_feeds():
    return Feed.objects.filter(num_subscribers__gte=3, branch_from_feed__isnull=True)


def directory_page(after, limit):
    # Recheck eligibility by exact URL. A subscriber loss, move or private branch
    # takes effect without waiting for management/commands/feed_directory.py.
    verified = VerifiedFeed.objects.filter(
        Exists(eligible_feeds().filter(feed_address=OuterRef("feed_url"))),
        verified_at__gte=timezone.now() - timedelta(days=30),
    )
    results = []
    batch_size = max(limit + 1, 100)
    while True:
        # Bound both inputs before UNION deduplicates and orders them. Each source
        # has unique URLs, so the first batch_size in each covers a full batch.
        sources = [
            source.filter(feed_url__gt=after)
            .order_by("feed_url")
            .values_list("feed_url", flat=True)[:batch_size]
            for source in (catalog(), verified)
        ]
        batch = list(sources[0].union(sources[1]).order_by("feed_url")[:batch_size])
        for address in batch:
            if public_host(address):
                results.append(address)
                if len(results) > limit:
                    return results[:limit], True
        if len(batch) < batch_size:
            return results, False
        after = batch[-1]


def directory_url(token, **params):
    base = settings.NEWSBLUR_URL.rstrip("/") + reverse("feed-directory")
    return base + "?" + urlencode({"token": token, **params})


def protect_directory_link(get_response):
    """Remove the token before request logging and slow-request recording."""

    @sensitive_variables()
    def middleware(request):
        if request.path_info.rstrip("/") != "/discover/feed_directory":
            return get_response(request)

        # feed_directory.py: Gunicorn logs RAW_URI and Referer after Django returns.
        query = request.GET.copy()
        tokens = query.pop("token", [])
        request.GET = query
        request.META["QUERY_STRING"] = query.urlencode()
        request.META["RAW_URI"] = request.get_full_path()
        request.META.pop("HTTP_REFERER", None)
        request.directory_token = tokens[0] if len(tokens) == 1 else ""
        try:
            response = get_response(request)
        finally:
            del request.directory_token
        response["Referrer-Policy"] = "no-referrer"
        response["X-Robots-Tag"] = "noindex, nofollow"
        return response

    return middleware


@never_cache
@require_safe
@sensitive_variables("token", "next_url")
def feed_directory(request):
    token = getattr(request, "directory_token", "")
    if (
        not token
        or not FeedDirectoryAccess.objects.filter(
            pk=1, token_digest=hashlib.sha256(token.encode()).hexdigest()
        ).exists()
    ):
        return JsonResponse({"error": "Invalid directory link."}, status=403)

    after = request.GET.get("after", "")
    limit = request.GET.get("limit", "100")
    if not re.fullmatch(r"[1-9][0-9]{0,2}|1000", limit) or (
        after and (len(after) > 764 or not public_host(after))
    ):
        return JsonResponse(
            {"error": "Use a limit of 1 to 1000 and follow the returned next URL."}, status=400
        )

    feeds, more = directory_page(after, int(limit))
    next_url = directory_url(token, after=feeds[-1], limit=limit) if more else None
    return JsonResponse({"feeds": feeds, "next": next_url})
