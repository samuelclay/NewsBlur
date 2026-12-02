"""apps/describe/views.py: endpoints for searching feeds by description.

Mounted under /discover/describe/ (see apps/discover/urls.py). The web Describe
tab and mobile apps use these endpoints:

  POST start    {prompt, search_id?, request_id?}  start, or re-run in place
  GET  status   ?search_id=                        progress and results so far
  GET  lookup   ?prompt=&share_token=              shared results or the viewer's own search
  GET  history                                     the user's last searches
  POST delete   {search_id}                        remove one history entry
"""

import re
import uuid

from django.conf import settings
from django.core.cache import cache
from django.core.signing import Signer
from django.utils.crypto import constant_time_compare
from django.utils.translation import gettext
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from apps.describe.models import STATUS_COMPLETE, MDescribeResult, MDescribeSearch
from apps.describe.tasks import DescribeFeedsSearch
from apps.describe.usage import DescribeUsageTracker
from utils import json_functions as json
from utils import log as logging
from utils.user_functions import ajax_login_required

MIN_PROMPT_LENGTH = 3
MAX_PROMPT_LENGTH = 500
# apps/describe/views.py: long enough to cover the handful of queries a start makes.
START_LOCK_SECONDS = 15
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{8,64}$")


def share_token(prompt):
    return Signer(salt="newsblur.describe.shared-result").signature(prompt)


def owner_payload(search, cached=None):
    payload = search.to_payload(cached=cached)
    if payload["status"] == STATUS_COMPLETE and "note" not in search.stats and cached is None:
        # apps/describe/views.py: retain an old successful result when its owner first opens it,
        # so a copied link continues to work if the history entry is later trimmed.
        if not MDescribeResult.objects(pk=search.prompt).only("pk").first():
            MDescribeResult.for_prompt(search.prompt)
    payload["share_token"] = share_token(search.prompt)
    return payload


@ajax_login_required
@require_http_methods(["POST"])
@json.json_view
def start_search(request):
    prompt = " ".join((request.POST.get("prompt") or "").split())
    search_id = request.POST.get("search_id") or None
    request_id = request.POST.get("request_id") or ""

    if request_id and not REQUEST_ID_RE.match(request_id):
        return {"code": -1, "message": gettext("Invalid request identifier")}
    if not request_id:
        request_id = str(uuid.uuid4())

    if len(prompt) < MIN_PROMPT_LENGTH:
        return {"code": -1, "message": gettext("Describe what you'd like to read in a few words.")}
    if len(prompt) > MAX_PROMPT_LENGTH:
        return {
            "code": -1,
            "message": gettext("Descriptions are limited to %(limit)d characters")
            % {"limit": MAX_PROMPT_LENGTH},
        }

    if search_id:
        existing = MDescribeSearch.for_user(request.user.pk, search_id)
        if not existing:
            return {"code": -1, "message": gettext("That search is no longer in your history.")}
        if existing.is_running:
            return {
                "code": -1,
                "message": gettext("That search is still running. Wait for it to finish first."),
            }

    # apps/describe/views.py: one search at a time per person. Each holds a work_queue worker for a
    # minute or more, and a stuck one is expired by running_for_user so it never blocks for long.
    # The check, the quota and the new search are claimed together: cache.add is atomic, so two
    # starts that arrive at once (a double tap, web and phone) cannot both pass the checks below.
    already_running = {
        "code": -1,
        "message": gettext("You already have a search running. Wait for it to finish first."),
    }
    start_lock = f"describe:start:{request.user.pk}"
    if not cache.add(start_lock, request_id, START_LOCK_SECONDS):
        return already_running
    try:
        return start_search_locked(request, prompt, search_id, request_id, already_running)
    finally:
        cache.delete(start_lock)


def start_search_locked(request, prompt, search_id, request_id, already_running):
    """The part of start_search that runs while this user's start lock is held."""
    if MDescribeSearch.running_for_user(request.user.pk):
        return already_running

    tracker = DescribeUsageTracker(request.user)
    if tracker.daily_limit != 0 and not search_id and request.POST.get("refresh") != "1":
        cached = MDescribeResult.for_prompt(prompt)
        if cached:
            entry = cached.remember_for_user(request.user.pk, request_id)
            return {"code": 1, "search": owner_payload(entry, cached=cached), "usage": tracker.snapshot()}
    can_use, limit_message = tracker.can_use()
    if not can_use:
        tracker.record_denied(search_id=search_id, request_id=request_id)
        return {
            "code": -1,
            "message": limit_message,
            "upgrade": tracker.daily_limit == 0,
            "usage": tracker.snapshot(),
        }

    search = MDescribeSearch.start(request.user.pk, prompt, request_id, search_id=search_id)
    search.charge(tracker.record_usage(search_id=search.id, request_id=request_id))
    DescribeFeedsSearch.apply_async(
        kwargs={"user_id": request.user.pk, "search_id": str(search.id), "request_id": request_id},
        queue=settings.DESCRIBE_SEARCH_QUEUE,
    )
    logging.user(request, f"~FBDescribe: ~SB{'re-running' if search_id else 'starting'}~SN {prompt[:80]!r}")

    return {
        "code": 1,
        "search": owner_payload(search),
        "usage": tracker.snapshot(),
    }


@require_http_methods(["GET"])
@never_cache
@json.json_view
def lookup_search(request):
    """Opening a link can resume the reader's own active run, but never starts or charges for a search."""
    prompt = " ".join(request.GET.get("prompt", "").split())
    if MIN_PROMPT_LENGTH <= len(prompt) <= MAX_PROMPT_LENGTH:
        own = None
        if request.user.is_authenticated:
            own = (
                MDescribeSearch.objects(user_id=request.user.pk, prompt=prompt)
                .order_by("-created_date", "-id")
                .first()
            )
            if own and own.is_running and not own.expire_if_stale():
                return {"code": 1, "search": owner_payload(own)}
        token = request.GET.get("share_token", "")
        if token and constant_time_compare(token, share_token(prompt)):
            result = MDescribeResult.objects(pk=prompt).first()
            if result:
                return {"code": 1, "search": dict(result.to_payload(), share_token=token)}
        if own:
            return {"code": 1, "search": owner_payload(own)}
    return {
        "code": 1,
        "search": None,
        "message": gettext("Please login to continue.") if request.user.is_anonymous else "",
    }


@ajax_login_required
@json.json_view
def search_status(request):
    search_id = request.GET.get("search_id") or request.POST.get("search_id")
    search = MDescribeSearch.for_user(request.user.pk, search_id)
    if not search:
        return {"code": -1, "message": gettext("That search is no longer in your history.")}
    return {"code": 1, "search": owner_payload(search)}


@ajax_login_required
@json.json_view
def search_history(request):
    tracker = DescribeUsageTracker(request.user)
    return {
        "code": 1,
        "searches": MDescribeSearch.history_for_user(request.user.pk),
        "usage": tracker.snapshot(),
    }


@ajax_login_required
@require_http_methods(["POST"])
@json.json_view
def delete_search(request):
    search_id = request.POST.get("search_id")
    search = MDescribeSearch.for_user(request.user.pk, search_id)
    if not search:
        return {"code": -1, "message": gettext("That search is no longer in your history.")}
    search.delete()
    logging.user(request, f"~FBDescribe: deleted search ~SB{search_id}~SN")
    return {"code": 1, "searches": MDescribeSearch.history_for_user(request.user.pk)}
