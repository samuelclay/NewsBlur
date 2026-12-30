"""RSS feed views: feed CRUD, story detail, feed statistics, and exception handling.

API endpoints for adding/removing/moving feeds, loading individual stories,
fetching original page content, viewing feed statistics, and managing feed
exceptions (address changes, duplicate detection).
"""

import base64
import datetime
import hashlib
import re
import time
from collections import defaultdict
from urllib.parse import urlparse

import redis
import requests
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import ProtectedError
from django.http import Http404, HttpResponse, HttpResponseForbidden, HttpResponseRedirect
from django.shortcuts import get_object_or_404, render
from django.utils.translation import gettext
from django.views.decorators.http import condition

from apps.analyzer.hidden_text import HiddenTextFilters
from apps.analyzer.models import get_classifiers_for_user
from apps.discover.views import IGNORE_AUTOCOMPLETE, TRENDING_CATEGORIES
from apps.push.models import PushSubscription
from apps.reader import feed_auth
from apps.reader.models import FeedCredential, UserSubscription
from apps.rss_feeds.models import Feed, MFeedIcon, MFetchHistory, MStory, empty_fetch_history, merge_feeds
from apps.search.models import MUserSearch
from apps.statistics.rdiscover_usage import RDiscoverUsage
from apps.statistics.rtrending_subscriptions import RTrendingSubscription
from apps.team.accounts import forget_site_accounts, site_accounts
from apps.team.folder_edits import folder_failure
from apps.team.folder_requests import MANAGED_BY_TEAM
from apps.team.models import TeamFeed
from apps.team.site_settings import switch_team_site
from utils import feedfinder_forman as feedfinder
from utils import json_functions as json
from utils import log as logging
from utils.feed_functions import relative_timesince, relative_timeuntil
from utils.ratelimit import ratelimit
from utils.url_safety import BLOCKED_PRIVATE_URL_MESSAGE, UnsafeUrlError, validate_public_url
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import get_argument_or_404, is_true, required_params
from vendor.timezones.utilities import localtime_for_timezone


def normalize_feed_id(feed_id):
    """Clients sometimes send the DOM element id ('feed:123') instead of the bare feed id."""
    if not feed_id:
        return None

    feed_id = str(feed_id)
    if feed_id.startswith("feed:"):
        feed_id = feed_id[len("feed:") :]
    if not feed_id.isdigit():
        return None

    return int(feed_id)


def _reader_feed(request, feed_id):
    feed = get_object_or_404(Feed, pk=feed_id)
    if not FeedCredential.can_read(feed, request.user):
        raise Http404
    return feed


def _subscribed(request, feed):
    # utils/user_functions.py returns the homepage reader for guests. Only the actual reader counts,
    # or a teammate viewing a non-private team site (apps/team/accounts.py site_accounts).
    if not request.user.is_authenticated:
        return False
    if request.user.subscriptions.filter(feed=feed).exists():
        return True
    if not feed.is_authenticated_feed and not feed.is_private_branch:
        from apps.team.accounts import site_accounts

        return site_accounts(request.user).is_team_site(feed.pk)
    return False


def _published_recommendation(feed):
    # Match apps/recommendations/views.py's publication date. The Add button in reader.js needs the URL.
    return (
        not feed.is_private_branch
        and not feed.is_newsletter
        and feed.feed_address.startswith(("http://", "https://"))
        and feed.recommendations.filter(is_public=True, approved_date__lte=datetime.date.today()).exists()
    )


def _feed_details(feed, show_address, full=False):
    details = feed.canonical(full=full)
    if not show_address:
        # apps/rss_feeds/models.py can also use the submitted URL as the site link.
        details["feed_address"] = ""
        if feed.is_private_branch:
            details["feed_link"] = ""
        for key in ("feed_link", "feed_title", "tagline", "favicon_url"):
            if feed.feed_address and feed.feed_address in (details.get(key) or ""):
                details[key] = ""
    return details


@json.json_view
def load_single_feed(request, feed_id):
    user = get_user(request)
    feed = _reader_feed(request, feed_id)
    classifiers = get_classifiers_for_user(user, feed_id=feed.pk)

    show_address = _subscribed(request, feed) or _published_recommendation(feed)
    payload = _feed_details(feed, show_address, full=True)
    payload["classifiers"] = classifiers

    return payload


def feed_favicon_etag(request, feed_id):
    try:
        feed_icon = MFeedIcon.objects.get(feed_id=feed_id)
    except MFeedIcon.DoesNotExist:
        return

    etag_source = "%s:%s:%s:%s" % (
        feed_icon.color or "",
        feed_icon.icon_url or "",
        feed_icon.not_found or False,
        feed_icon.data or "",
    )
    return hashlib.md5(etag_source.encode("utf-8")).hexdigest()


@condition(etag_func=feed_favicon_etag)
def load_feed_favicon(request, feed_id):
    not_found = False
    try:
        feed_icon = MFeedIcon.objects.get(feed_id=feed_id)
    except MFeedIcon.DoesNotExist:
        logging.user(request, "~FBNo feed icon found: %s" % feed_id)
        not_found = True

    if not_found or not feed_icon.data:
        return HttpResponseRedirect(settings.MEDIA_URL + "img/icons/nouns/world.svg")

    icon_data = base64.b64decode(feed_icon.data)
    return HttpResponse(icon_data, content_type="image/png")


@json.json_view
def feed_autocomplete(request):
    query = request.GET.get("term") or request.GET.get("query")
    version = int(request.GET.get("v", 1))
    autocomplete_format = request.GET.get("format", "autocomplete")
    limit = int(request.GET.get("limit", 5))

    # user = get_user(request)
    # if True or not user.profile.is_premium:
    #     return dict(code=-1, message="Overloaded, no autocomplete results.", feeds=[], term=query)

    if not query:
        return dict(code=-1, message=gettext("Specify a search 'term'."), feeds=[], term=query)

    if "." in query:
        try:
            parts = urlparse(query)
            if not parts.hostname and not re.match(r"https?://", query):
                parts = urlparse("http://%s" % re.sub(r"^https?:", "", query))
            if parts.hostname:
                query = [parts.hostname]
                query.extend([p for p in parts.path.split("/") if p])
                query = " ".join(query)
        except:
            logging.user(request, "~FGAdd search, could not parse url in ~FR%s" % query)

    query_params = query.split(" ")
    tries_left = 5
    while len(query_params) and tries_left:
        tries_left -= 1
        feed_ids = Feed.autocomplete(" ".join(query_params), limit=limit)
        if feed_ids:
            break
        else:
            query_params = query_params[:-1]

    feeds = list(set([Feed.get_by_id(feed_id) for feed_id in feed_ids]))
    feeds = [feed for feed in feeds if feed and not feed.branch_from_feed]
    feeds = [feed for feed in feeds if all([x not in feed.feed_address for x in IGNORE_AUTOCOMPLETE])]

    if autocomplete_format == "autocomplete":
        feeds = [
            {
                "id": feed.pk,
                "value": feed.feed_address,
                "label": feed.feed_title,
                "tagline": feed.data and feed.data.feed_tagline,
                "num_subscribers": feed.num_subscribers,
            }
            for feed in feeds
        ]
    else:
        feeds = [feed.canonical(full=True) for feed in feeds]
    feeds = sorted(feeds, key=lambda f: -1 * f["num_subscribers"])

    feed_ids = [f["id"] for f in feeds]
    feed_icons = dict((icon.feed_id, icon) for icon in MFeedIcon.objects.filter(feed_id__in=feed_ids))

    for feed in feeds:
        if feed["id"] in feed_icons:
            feed_icon = feed_icons[feed["id"]]
            if feed_icon.data:
                feed["favicon_color"] = feed_icon.color
                feed["favicon"] = feed_icon.data

    logging.user(
        request,
        "~FGAdd Search: ~SB%s ~SN(%s matches)"
        % (
            query,
            len(feeds),
        ),
    )

    if version > 1:
        return {
            "feeds": feeds,
            "term": query,
        }
    else:
        return feeds


@ratelimit(minutes=1, requests=30)
@json.json_view
def load_feed_statistics(request, feed_id):
    user = get_user(request)
    feed = _reader_feed(request, feed_id)
    stats = assemble_statistics(user, feed, _subscribed(request, feed))

    logging.user(request, "~FBStatistics: ~SB%s" % (feed))

    return stats


def load_feed_statistics_embedded(request, feed_id):
    user = get_user(request)
    feed = _reader_feed(request, feed_id)
    subscribed = _subscribed(request, feed)
    stats = assemble_statistics(user, feed, subscribed)

    logging.user(request, "~FBStatistics (~FCembedded~FB): ~SB%s" % (feed))

    return render(
        request,
        "rss_feeds/statistics.xhtml",
        {
            "stats": json.json_encode(stats),
            "feed_js": json.json_encode(_feed_details(feed, subscribed)),
            "feed": feed,
        },
    )


def assemble_statistics(user, feed, subscribed):
    user_timezone = user.profile.timezone
    stats = dict()
    feed.update_all_statistics()
    feed.set_next_scheduled_update(verbose=True, skip_scheduling=True)
    feed.save_feed_story_history_statistics()
    feed.save_classifier_counts()

    # Dates of last and next update
    stats["active"] = feed.active
    stats["last_update"] = relative_timesince(feed.last_update)
    stats["next_update"] = relative_timeuntil(feed.next_scheduled_update)
    stats["push"] = feed.is_push
    stats["fs_size_bytes"] = feed.fs_size_bytes
    stats["archive_count"] = feed.archive_count
    if feed.is_push:
        try:
            stats["push_expires"] = localtime_for_timezone(feed.push.lease_expires, user_timezone).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
        except PushSubscription.DoesNotExist:
            stats["push_expires"] = "Missing push"
            feed.is_push = False
            feed.save()

    # Minutes between updates
    update_interval_minutes = feed.get_next_scheduled_update(force=True, verbose=False)
    stats["update_interval_minutes"] = update_interval_minutes
    original_active_premium_subscribers = feed.active_premium_subscribers
    original_premium_subscribers = feed.premium_subscribers
    feed.active_premium_subscribers = max(feed.active_premium_subscribers + 1, 1)
    feed.premium_subscribers += 1
    premium_update_interval_minutes = feed.get_next_scheduled_update(
        force=True, verbose=False, premium_speed=True
    )
    feed.active_premium_subscribers = original_active_premium_subscribers
    feed.premium_subscribers = original_premium_subscribers
    stats["premium_update_interval_minutes"] = premium_update_interval_minutes
    stats["errors_since_good"] = feed.errors_since_good

    # Stories per month - average and month-by-month breakout
    average_stories_per_month, story_count_history = (
        feed.average_stories_per_month,
        feed.data.story_count_history,
    )
    stats["average_stories_per_month"] = average_stories_per_month
    story_count_history = story_count_history and json.decode(story_count_history)
    if story_count_history and isinstance(story_count_history, dict):
        stats["story_count_history"] = story_count_history["months"]
        stats["story_days_history"] = story_count_history["days"]
        stats["story_hours_history"] = story_count_history["hours"]
    else:
        stats["story_count_history"] = story_count_history

    # Rotate hours to match user's timezone offset
    localoffset = user_timezone.utcoffset(datetime.datetime.utcnow())
    hours_offset = int(localoffset.total_seconds() / 3600)
    rotated_hours = {}
    for hour, value in list(stats["story_hours_history"].items()):
        rotated_hours[str(int(hour) + hours_offset)] = value
    stats["story_hours_history"] = rotated_hours

    # Subscribers
    stats["subscriber_count"] = feed.num_subscribers
    stats["num_subscribers"] = feed.num_subscribers
    stats["stories_last_month"] = feed.stories_last_month
    stats["last_load_time"] = feed.last_load_time
    stats["premium_subscribers"] = feed.premium_subscribers
    stats["active_subscribers"] = feed.active_subscribers
    stats["active_premium_subscribers"] = feed.active_premium_subscribers

    # Classifier counts
    stats["classifier_counts"] = json.decode(feed.data.feed_classifier_counts)

    stats.update(_fetch_history(feed, user_timezone, subscribed))

    return stats


def _fetch_history(feed, timezone, subscribed):
    # utils/feed_fetcher.py records error messages that can include the URL being fetched.
    history = MFetchHistory.feed(feed.pk, timezone=timezone) if subscribed else empty_fetch_history()
    return {
        "feed_fetch_history": history["feed_fetch_history"],
        "page_fetch_history": history["page_fetch_history"],
        "feed_push_history": history["push_history"],
    }


@json.json_view
def load_feed_settings(request, feed_id):
    user = get_user(request)
    feed = _reader_feed(request, feed_id)
    subscribed = _subscribed(request, feed)
    stats = _fetch_history(feed, user.profile.timezone, subscribed)
    stats["duplicate_addresses"] = feed.duplicate_addresses.all() if subscribed else []
    if feed.is_authenticated_feed:
        access = (
            FeedCredential.objects.select_related("subscription")
            .filter(subscription__feed=feed, subscription__user=request.user)
            .first()
        )
        login = feed_auth.decrypt_credentials(access, feed)
        if login:
            stats["feed_auth_type"] = login["credentials"]["type"]

    return stats


@ratelimit(minutes=1, requests=30)
@json.json_view
def exception_retry(request):
    user = get_user(request)
    feed_id = get_argument_or_404(request, "feed_id")
    reset_fetch = json.decode(request.POST["reset_fetch"])
    feed = Feed.get_by_id(feed_id)
    original_feed = feed

    if not feed or not FeedCredential.can_read(feed, request.user):
        raise Http404

    accounts = site_accounts(user)
    refusal = _team_site_refusal(accounts, original_feed)
    if refusal:
        return refusal

    from utils.twitter_fetcher import is_x_host, x_refresh_caller_check

    is_x_feed = is_x_host(feed.feed_address)
    x_caller_id = None
    if is_x_feed:
        x_error, x_caller_id = x_refresh_caller_check(request, feed)
        if x_error:
            return {"code": -1, "message": x_error}

    feed.schedule_feed_fetch_immediately()
    changed = False
    if feed.has_page_exception:
        changed = True
        feed.has_page_exception = False
    if feed.has_feed_exception:
        changed = True
        feed.has_feed_exception = False
    if not feed.active:
        changed = True
        feed.active = True
    if changed:
        feed.save(update_fields=["has_page_exception", "has_feed_exception", "active"])

    original_fetched_once = feed.fetched_once
    if reset_fetch:
        logging.user(request, "~FRRefreshing exception feed: ~SB%s" % (feed))
        feed.fetched_once = False
    else:
        logging.user(request, "~FRForcing refreshing feed: ~SB%s" % (feed))

        feed.fetched_once = True
    if feed.fetched_once != original_fetched_once:
        feed.save(update_fields=["fetched_once"])

    update_kwargs = dict(force=True, compute_scores=False, verbose=True)
    if is_x_feed:
        update_kwargs["requesting_user_id"] = x_caller_id
    feed = feed.update(**update_kwargs)
    feed = Feed.get_by_id(feed.pk)

    if accounts.is_team_site(original_feed.pk):
        accounts, usersub, refusal = _team_site_after_fix(accounts, user, original_feed, feed)
        if refusal:
            return refusal
        if not usersub:
            return {"code": -1}
        usersub.calculate_feed_scores(silent=False, force=usersub.user_id != user.pk)
        feeds = {feed.pk: usersub.canonical(full=True), feed_id: usersub.canonical(full=True)}
        return {"code": 1, "feeds": feeds}

    try:
        usersub = UserSubscription.objects.get(user=user, feed=feed)
    except UserSubscription.DoesNotExist:
        usersubs = UserSubscription.objects.filter(user=user, feed=original_feed)
        if usersubs:
            usersub = usersubs[0]
            usersub.switch_feed(feed, original_feed)
        else:
            return {"code": -1}
    usersub.calculate_feed_scores(silent=False)

    feeds = {feed.pk: usersub and usersub.canonical(full=True), feed_id: usersub.canonical(full=True)}
    return {"code": 1, "feeds": feeds}


def _team_site_refusal(accounts, feed):
    """An exception fix can move a site onto another feed, and for a team site that changes which feed the whole team
    follows, so only someone who may change the team's folders may make one (apps/team/models.py
    TeamMember.can_edit_folders, asked of the seat and the team read with it; apps/team/site_settings.py
    switch_team_site). The response refusing anyone else, or None."""
    if accounts.is_team_site(feed.pk) and not accounts.seat.can_edit_folders():
        return {"code": -1, "message": str(MANAGED_BY_TEAM)}
    return None


def _fixed_site_classifiers(accounts, usersub):
    """The training sent with the site an exception fix left: a team site's the team's, read on the owner's account
    the way its stories are scored (apps/team/accounts.py classifier_contexts)."""
    if accounts.is_team_site(usersub.feed_id):
        site = usersub.feed_id
        return (
            accounts.classifier_contexts([site], [site], feed_id=site)
            .for_feed(site)
            .classifiers_for_feed(site)
        )
    return get_classifiers_for_user(usersub.user, feed_id=usersub.feed_id)


def _team_site_after_fix(accounts, user, original_feed, feed, created_feed_id=None):
    """(accounts, subscription, refusal) once an exception fix by someone who may change the team's folders left the
    team site original_feed following feed: the team owner's subscription, moved onto feed with its read state and
    training when the fix moved the site, and the team's folders with it (apps/team/site_settings.py switch_team_site),
    or as it is when the fix left the site where it was. When a merge during the fix has moved them already, the subscription
    is the one feed has now, as for any account. created_feed_id is the id of the feed this fix made for its new
    address or link (find_or_create_feed_for_branch), or None.

    The fixer can lose the site while it is fetched, so their seat and the site's place on the team are read again
    under the team row lock before anything of the owner's is answered, whether or not the fix moved the site, and
    the accounts are read afresh. refusal is the response refusing the fix, with nothing of the team's moved and the
    feed the fix made removed again while nobody follows it (_remove_unfollowed_feed): a feed that has to stay in its
    follower's own folders is refused with that reason's message, and a fixer who may no longer change the team's
    folders, or whose team no longer holds the site in a folder they reach (apps/team/folders.py FolderReach), as
    anyone who may not is refused (_team_site_refusal).
    """
    reason = switch_team_site(accounts, original_feed, feed, created_feed_id)
    if reason:
        _remove_unfollowed_feed(created_feed_id)
        if reason == "not_allowed":
            return accounts, None, {"code": -1, "message": str(MANAGED_BY_TEAM)}
        return accounts, None, folder_failure(reason)
    forget_site_accounts(user)
    accounts = site_accounts(user)
    return accounts, accounts.subscription(feed), None


def _remove_unfollowed_feed(feed_id):
    """Remove the feed with this id, made by a fix that was then refused, while nobody follows it and no team holds
    it, as an unfollowed feed is removed (apps/rss_feeds/management/commands/count_subscribers.py). A feed id of None
    removes nothing.

    Subscriptions and team sites go with the feed they point to when it is deleted, so the feed's row is locked before
    either is looked for and stays locked until the delete commits. A follow committed first is seen and keeps the
    feed. One made meanwhile commits only after the delete, since its foreign key check waits on that lock, and then
    fails for want of the feed, so no follow is ever deleted with it."""
    if not feed_id:
        return
    try:
        with transaction.atomic():
            feed = Feed.objects.select_for_update().filter(pk=feed_id).first()
            if not feed:
                return
            if UserSubscription.objects.filter(feed_id=feed_id).exists():
                return
            if TeamFeed.objects.filter(feed_id=feed_id).exists():
                return
            feed.delete()
    except ProtectedError:
        # views.py: Feed.branch_from_feed is PROTECT, so a feed something was branched from meanwhile stays.
        logging.info(" ---> Kept refused fix's feed %s, which has branched feeds" % feed_id)


def find_or_create_feed_for_branch(original_feed, feed_address, feed_link):
    """The feed a reader leaving original_feed for this address and link moves onto, whether
    this call created it (only then do the Change Feed Address views make it a branch), and
    whether nothing holds the address at all, in which case the reader stays on
    original_feed. A feed that already holds the address has readers of its own and is never
    re-parented under the reader's feed (forum #13860). Feed.save folds a new row into a feed
    another request created at this address meanwhile and leaves the instance without an id,
    so the id is what says the row is ours (Feed.save handles the IntegrityError itself).
    apps/rss_feeds/views.py
    """
    hash_address_and_link = Feed.generate_hash_address_and_link(feed_address, feed_link)
    try:
        return Feed.objects.get(hash_address_and_link=hash_address_and_link), False, False
    except Feed.DoesNotExist:
        pass
    new_feed = Feed.objects.create(feed_address=feed_address, feed_link=feed_link)
    if new_feed.pk is not None:
        return new_feed, True, False
    existing_feed = Feed.objects.filter(hash_address_and_link=hash_address_and_link).first()
    if existing_feed:
        return existing_feed, False, False
    return original_feed, False, True


@ajax_login_required
@json.json_view
def exception_change_feed_address(request):
    feed_id = normalize_feed_id(request.POST.get("feed_id"))
    if not feed_id:
        return {"code": -1, "message": gettext("Missing or invalid feed id.")}

    feed = _reader_feed(request, feed_id)
    original_feed = feed
    feed_address = request.POST["feed_address"]
    if feed.is_authenticated_feed:
        return {"code": -1, "message": gettext("Add the new URL as a separate private feed.")}
    timezone = request.user.profile.timezone
    code = -1
    created_feed_id = None

    try:
        validate_public_url(feed_address)
    except UnsafeUrlError:
        return {"code": -1, "message": BLOCKED_PRIVATE_URL_MESSAGE}

    accounts = site_accounts(request.user)
    refusal = _team_site_refusal(accounts, original_feed)
    if refusal:
        return refusal

    from utils.twitter_fetcher import (
        canonical_x_user_url,
        extract_x_username,
        is_x_user_address,
        x_url_access_error,
    )

    x_error = x_url_access_error(request.user, feed_address)
    if x_error:
        return {"code": -1, "message": x_error}
    x_username = extract_x_username(feed_address)
    if x_username:
        feed_address = canonical_x_user_url(x_username)

    if False and (feed.has_page_exception or feed.has_feed_exception):
        # Fix broken feed
        logging.user(
            request,
            "~FRFixing feed exception by address: %s - ~SB%s~SN to ~SB%s"
            % (feed, feed.feed_address, feed_address),
        )
        feed.has_feed_exception = False
        feed.active = True
        feed.fetched_once = False
        feed.feed_address = feed_address
        duplicate_feed = feed.schedule_feed_fetch_immediately()
        code = 1
        if duplicate_feed:
            new_feed = Feed.objects.get(pk=duplicate_feed.pk)
            feed = new_feed
            new_feed.schedule_feed_fetch_immediately()
            new_feed.has_feed_exception = False
            new_feed.active = True
            new_feed = new_feed.save()
            if new_feed.pk != feed.pk:
                merge_feeds(new_feed.pk, feed.pk)
    else:
        # Branch good feed
        logging.user(
            request, "~FRBranching feed by address: ~SB%s~SN to ~SB%s" % (feed.feed_address, feed_address)
        )
        feed, created_branch, left_in_place = find_or_create_feed_for_branch(
            original_feed, feed_address, feed.feed_link
        )
        # views.py: the feed this request made for the address, the one a team site may move onto though it is
        # a branch (apps/team/site_settings.py switch_team_site).
        created_feed_id = feed.pk if created_branch else None
        code = -1 if left_in_place else 1
        # Only a feed made here for this reader becomes a branch. A feed that already holds the
        # address has readers of its own: re-parenting it under this one hid it from search and
        # let it lose a merge to this feed, moving all of them (forum #13860). The reader is
        # switched onto it below either way. apps/rss_feeds/views.py
        if created_branch and feed.pk != original_feed.pk:
            try:
                feed.branch_from_feed = original_feed.branch_from_feed or original_feed
            except Feed.DoesNotExist:
                feed.branch_from_feed = original_feed
            feed.feed_address_locked = True
            feed = feed.save()

    if is_x_user_address(feed.feed_address):
        feed = feed.update(requesting_user_id=request.user.pk, reader_requested=True)
    else:
        feed = feed.update()
    feed = Feed.get_by_id(feed.pk)
    if accounts.is_team_site(original_feed.pk):
        accounts, usersub, refusal = _team_site_after_fix(
            accounts, request.user, original_feed, feed, created_feed_id
        )
        if refusal:
            return refusal
    else:
        try:
            usersub = UserSubscription.objects.get(user=request.user, feed=feed)
        except UserSubscription.DoesNotExist:
            usersubs = UserSubscription.objects.filter(user=request.user, feed=original_feed)
            usersub = usersubs[0] if usersubs else None
            if usersub:
                usersub.switch_feed(feed, original_feed)
    if not usersub:
        fetch_history = MFetchHistory.feed(feed_id, timezone=timezone)
        return {
            "code": -1,
            "feed_fetch_history": fetch_history["feed_fetch_history"],
            "page_fetch_history": fetch_history["page_fetch_history"],
            "push_history": fetch_history["push_history"],
        }

    usersub.calculate_feed_scores(silent=False, force=usersub.user_id != request.user.pk)

    feed.update_all_statistics()
    classifiers = _fixed_site_classifiers(accounts, usersub)

    feeds = {
        original_feed.pk: usersub and usersub.canonical(full=True, classifiers=classifiers),
    }

    if feed and feed.has_feed_exception:
        code = -1

    fetch_history = MFetchHistory.feed(feed_id, timezone=timezone)
    return {
        "code": code,
        "feeds": feeds,
        "new_feed_id": usersub.feed_id,
        "feed_fetch_history": fetch_history["feed_fetch_history"],
        "page_fetch_history": fetch_history["page_fetch_history"],
        "push_history": fetch_history["push_history"],
    }


@ajax_login_required
@json.json_view
def exception_change_feed_link(request):
    feed_id = normalize_feed_id(request.POST.get("feed_id"))
    if not feed_id:
        return {"code": -1, "message": gettext("Missing or invalid feed id.")}

    feed = _reader_feed(request, feed_id)
    original_feed = feed
    feed_link = request.POST["feed_link"]
    if feed.is_authenticated_feed:
        return {"code": -1, "message": gettext("Add the new URL as a separate private feed.")}
    timezone = request.user.profile.timezone
    code = -1
    created_feed_id = None

    try:
        validate_public_url(feed_link)
    except UnsafeUrlError:
        return {"code": -1, "message": BLOCKED_PRIVATE_URL_MESSAGE}

    accounts = site_accounts(request.user)
    refusal = _team_site_refusal(accounts, original_feed)
    if refusal:
        return refusal

    if False and (feed.has_page_exception or feed.has_feed_exception):
        # Fix broken feed
        logging.user(
            request, "~FRFixing feed exception by link: ~SB%s~SN to ~SB%s" % (feed.feed_link, feed_link)
        )
        found_feed_urls = feedfinder.find_feeds(feed_link)
        if len(found_feed_urls):
            code = 1
            feed.has_page_exception = False
            feed.active = True
            feed.fetched_once = False
            feed.feed_link = feed_link
            feed.feed_address = found_feed_urls[0]
            duplicate_feed = feed.schedule_feed_fetch_immediately()
            if duplicate_feed:
                new_feed = Feed.objects.get(pk=duplicate_feed.pk)
                feed = new_feed
                new_feed.schedule_feed_fetch_immediately()
                new_feed.has_page_exception = False
                new_feed.active = True
                new_feed.save()
    else:
        # Branch good feed
        logging.user(request, "~FRBranching feed by link: ~SB%s~SN to ~SB%s" % (feed.feed_link, feed_link))
        feed, created_branch, left_in_place = find_or_create_feed_for_branch(
            original_feed, feed.feed_address, feed_link
        )
        # views.py: as in exception_change_feed_address, the feed this request made for the link.
        created_feed_id = feed.pk if created_branch else None
        code = -1 if left_in_place else 1
        # As in exception_change_feed_address: an existing feed at this link is never
        # re-parented or locked, only switched to (forum #13860). apps/rss_feeds/views.py
        if created_branch and feed.pk != original_feed.pk:
            try:
                feed.branch_from_feed = original_feed.branch_from_feed or original_feed
            except Feed.DoesNotExist:
                feed.branch_from_feed = original_feed
            feed.feed_link_locked = True
            feed.save()

    feed = feed.update()
    feed = Feed.get_by_id(feed.pk)

    if accounts.is_team_site(original_feed.pk):
        accounts, usersub, refusal = _team_site_after_fix(
            accounts, request.user, original_feed, feed, created_feed_id
        )
        if refusal:
            return refusal
    else:
        try:
            usersub = UserSubscription.objects.get(user=request.user, feed=feed)
        except UserSubscription.DoesNotExist:
            usersubs = UserSubscription.objects.filter(user=request.user, feed=original_feed)
            usersub = usersubs[0] if usersubs else None
            if usersub:
                usersub.switch_feed(feed, original_feed)
    if not usersub:
        fetch_history = MFetchHistory.feed(feed_id, timezone=timezone)
        return {
            "code": -1,
            "feed_fetch_history": fetch_history["feed_fetch_history"],
            "page_fetch_history": fetch_history["page_fetch_history"],
            "push_history": fetch_history["push_history"],
        }

    usersub.calculate_feed_scores(silent=False, force=usersub.user_id != request.user.pk)

    feed.update_all_statistics()
    classifiers = _fixed_site_classifiers(accounts, usersub)

    if feed and feed.has_feed_exception:
        code = -1

    feeds = {
        original_feed.pk: usersub.canonical(full=True, classifiers=classifiers),
    }
    fetch_history = MFetchHistory.feed(feed_id, timezone=timezone)
    return {
        "code": code,
        "feeds": feeds,
        "new_feed_id": usersub.feed_id,
        "feed_fetch_history": fetch_history["feed_fetch_history"],
        "page_fetch_history": fetch_history["page_fetch_history"],
        "push_history": fetch_history["push_history"],
    }


@login_required
def status(request):
    if not request.user.is_staff and not settings.DEBUG:
        logging.user(request, "~SKNON-STAFF VIEWING RSS FEEDS STATUS!")
        assert False
        return HttpResponseForbidden()
    minutes = int(request.GET.get("minutes", 1))
    now = datetime.datetime.now()
    hour_ago = now + datetime.timedelta(minutes=minutes)
    username = request.GET.get("user", "") or request.GET.get("username", "")
    if username == "all":
        feeds = Feed.objects.filter(next_scheduled_update__lte=hour_ago).order_by("next_scheduled_update")
    else:
        if username:
            user = User.objects.get(username=username)
        else:
            user = request.user
        usersubs = UserSubscription.objects.filter(user=user)
        feed_ids = usersubs.values("feed_id")
        if minutes > 0:
            feeds = Feed.objects.filter(pk__in=feed_ids, next_scheduled_update__lte=hour_ago).order_by(
                "next_scheduled_update"
            )
        else:
            feeds = Feed.objects.filter(pk__in=feed_ids, last_update__gte=hour_ago).order_by("-last_update")

    feeds = feeds.exclude(feed_address__startswith=feed_auth.PREFIX)
    r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    queues = {
        "tasked_feeds": r.zcard("tasked_feeds"),
        "queued_feeds": r.scard("queued_feeds"),
        "scheduled_updates": r.zcard("scheduled_updates"),
    }
    return render(request, "rss_feeds/status.xhtml", {"feeds": feeds, "queues": queues})


def _check_story_access(request, story):
    # apps/rss_feeds/views.py: use the resolved story, never an ID supplied alongside its hash.
    if not FeedCredential.can_read_story(story, request.user):
        raise Http404


@ratelimit(minutes=1, requests=30)
@json.json_view
def original_text(request):
    # iOS sends a POST, web sends a GET
    GET_POST = getattr(request, request.method)
    story_id = GET_POST.get("story_id")
    feed_id = GET_POST.get("feed_id")
    story_hash = GET_POST.get("story_hash", None)
    force = GET_POST.get("force", False)
    debug = GET_POST.get("debug", False)

    if not story_hash and not story_id:
        return {"code": -1, "message": gettext("Missing story_hash."), "original_text": None, "failed": True}

    if story_hash:
        story, _ = MStory.find_story(story_hash=story_hash)
    else:
        story, _ = MStory.find_story(story_id=story_id, story_feed_id=feed_id)

    if not story:
        logging.user(request, "~FYFetching ~FGoriginal~FY story text: ~FRstory not found")
        return {"code": -1, "message": gettext("Story not found."), "original_text": None, "failed": True}

    _check_story_access(request, story)
    original_text = story.fetch_original_text(force=force, request=request, debug=debug)
    # A cached copy comes back from zlib as bytes (MStory.fetch_original_text), and the
    # Hide Text patterns below match on str. Bytes that aren't UTF-8 are dropped, as the JSON
    # encoder (utils/json_functions.py) did before.
    if isinstance(original_text, bytes):
        original_text = original_text.decode("utf-8", "ignore")
    failed = not original_text or len(original_text) < 100

    # Hide Text patterns (apps/analyzer/hidden_text.py). show_hidden_text marks the text
    # instead, for the clients' "Show hidden text" link.
    original_text, has_hidden_text = HiddenTextFilters.for_user(request.user).apply_to_html(
        original_text,
        story.story_feed_id,
        show_hidden_text=is_true(GET_POST.get("show_hidden_text", False)),
    )

    data = {
        "feed_id": story.story_feed_id,
        "story_hash": story.story_hash,
        "story_id": story.story_guid,
        "image_urls": story.image_urls,
        "secure_image_urls": Feed.secure_image_urls(story.image_urls),
        "original_text": original_text,
        "failed": failed,
    }
    if has_hidden_text:
        data["has_hidden_text"] = True
    return data


@required_params("story_hash", method="GET")
def original_story(request):
    story_hash = request.GET.get("story_hash")
    force = request.GET.get("force", False)
    debug = request.GET.get("debug", False)

    story, _ = MStory.find_story(story_hash=story_hash)

    if not story:
        logging.user(request, "~FYFetching ~FGoriginal~FY story page: ~FRstory not found")
        # return {'code': -1, 'message': 'Story not found.', 'original_page': None, 'failed': True}
        raise Http404

    _check_story_access(request, story)
    original_page = story.fetch_original_page(force=force, request=request, debug=debug)

    return HttpResponse(original_page or "")


@required_params("story_hash", method="GET")
@json.json_view
def story_changes(request):
    story_hash = request.GET.get("story_hash", None)
    show_changes = is_true(request.GET.get("show_changes", True))
    story, _ = MStory.find_story(story_hash=story_hash)
    if not story:
        logging.user(request, "~FYFetching ~FGoriginal~FY story page: ~FRstory not found")
        return {"code": -1, "message": gettext("Story not found."), "original_page": None, "failed": True}

    _check_story_access(request, story)
    formatted_story = Feed.format_story(story, show_changes=show_changes)
    # Hide Text patterns (apps/analyzer/hidden_text.py) stay applied while story changes
    # are shown, unless the client asks to see the hidden text too.
    HiddenTextFilters.for_user(request.user).apply_to_stories(
        [formatted_story], show_hidden_text=is_true(request.GET.get("show_hidden_text", False))
    )
    return {"story": formatted_story}


@ajax_login_required
@json.json_view
def discover_feeds(request, feed_id=None):
    page = int(request.GET.get("page") or request.POST.get("page") or 1)
    limit = 5
    offset = (page - 1) * limit

    if request.method == "GET" and feed_id:
        similar_feed_ids = list(
            Feed.get_by_id(feed_id)
            .count_similar_feeds(force=True, offset=offset, limit=limit)
            .values_list("pk", flat=True)
        )
    elif request.method == "POST":
        feed_ids = request.POST.getlist("feed_ids")
        similar_feeds = Feed.find_similar_feeds(feed_ids=feed_ids, offset=offset, limit=limit)
        similar_feed_ids = [result["_source"]["feed_id"] for result in similar_feeds]
    else:
        return {"code": -1, "message": gettext("Missing feed_ids."), "discover_feeds": None, "failed": True}

    feeds = Feed.objects.filter(pk__in=similar_feed_ids).exclude(feed_address__startswith=feed_auth.PREFIX)
    discover_feeds = defaultdict(dict)
    for feed in feeds:
        discover_feeds[feed.pk]["feed"] = feed.canonical(include_favicon=False)
        discover_feeds[feed.pk]["stories"] = feed.get_stories(limit=5)

    logging.user(request, "~FCDiscovering similar feeds, page %s: ~SB%s" % (page, similar_feed_ids))
    RDiscoverUsage.record("feeds", request.user.pk)
    return {"discover_feeds": discover_feeds}


@ajax_login_required
@json.json_view
def discover_stories(request, story_hash):
    page = int(request.GET.get("page") or request.POST.get("page") or 1)
    feed_ids = request.GET.getlist("feed_ids") or request.POST.getlist("feed_ids")
    limit = 5
    offset = (page - 1) * limit
    story, _ = MStory.find_story(story_hash=story_hash)
    if not FeedCredential.can_read_story(story, request.user):
        return {"code": -1, "message": gettext("Story not found."), "discover_stories": None, "failed": True}

    user_search = MUserSearch.get_user(request.user.pk)
    user_search.touch_discover_date()
    RDiscoverUsage.record("stories", request.user.pk)

    similar_stories = story.fetch_similar_stories(feed_ids=feed_ids, offset=offset, limit=limit)
    similar_story_hashes = [result["_id"] for result in similar_stories]
    stories = FeedCredential.visible_stories(
        MStory.objects.filter(story_hash__in=similar_story_hashes), request.user
    )
    stories = Feed.format_stories(stories)

    # Find unsubscribed feeds
    subscribed_feed_ids = UserSubscription.objects.filter(
        user=request.user, feed_id__in=set(story["story_feed_id"] for story in stories)
    ).values_list("feed_id", flat=True)
    feeds = Feed.objects.filter(
        pk__in=set(story["story_feed_id"] for story in stories) - set(subscribed_feed_ids)
    )
    feeds = {feed.pk: feed.canonical(include_favicon=False) for feed in feeds}

    return {"discover_stories": stories, "feeds": feeds}


@json.json_view
def trending_sites(request):
    """
    Returns trending feeds with their recent stories for the Trending Sites feature.
    Supports categories: popular, rising, hidden_gems, new_arrivals.
    """
    page = int(request.GET.get("page", 1))
    days = int(request.GET.get("days", 7))
    category = request.GET.get("category", "popular")
    limit = 10
    offset = (page - 1) * limit

    if days not in [1, 7, 30]:
        days = 7
    if category not in TRENDING_CATEGORIES:
        category = "popular"

    one_year_ago = datetime.datetime.now() - datetime.timedelta(days=365)

    get_trending = TRENDING_CATEGORIES[category]
    trending_feed_ids, score_map, has_more, use_fallback = get_trending(days, limit, offset, one_year_ago)

    if not trending_feed_ids:
        return {"trending_feeds": {}, "has_more": False}

    feeds = Feed.objects.filter(
        pk__in=trending_feed_ids, last_story_date__gte=one_year_ago, branch_from_feed__isnull=True
    )
    feeds_dict = {feed.pk: feed for feed in feeds}

    trending_feeds = {}
    for feed_id in trending_feed_ids:
        if feed_id in feeds_dict:
            feed = feeds_dict[feed_id]
            score = feed.num_subscribers if use_fallback else score_map.get(feed_id, 0)
            trending_feeds[feed_id] = {
                "feed": feed.canonical(include_favicon=False),
                "stories": feed.get_stories(limit=5),
                "trending_score": score,
            }

    logging.user(
        request,
        "~FCTrending sites/%s (page %s, %sd): ~SB%s feeds" % (category, page, days, len(trending_feeds)),
    )
    return {"trending_feeds": trending_feeds, "has_more": has_more}
