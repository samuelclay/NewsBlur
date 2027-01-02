"""Core feed reader views: subscriptions, story loading, folder management, and mark-read.

Handles the primary API endpoints for the NewsBlur reader -- loading feeds and
stories, managing folders and subscriptions, marking stories as read/unread/saved,
and river (multi-feed) story views.
"""

import base64
import concurrent
import datetime
import hashlib
import http.client
import random
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections import defaultdict

import pytz
import redis
import requests
from django.conf import settings
from django.contrib.auth import login as login_user
from django.contrib.auth import logout as logout_user
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.utils import DatabaseError
from django.http import (
    Http404,
    HttpResponse,
    HttpResponseForbidden,
    HttpResponseRedirect,
    UnreadablePostError,
)
from django.shortcuts import get_object_or_404, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import feedgenerator
from django.utils.crypto import constant_time_compare
from django.utils.encoding import smart_str
from django.utils.translation import gettext, gettext_lazy, ngettext
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST
from mongoengine.errors import SaveConditionError
from mongoengine.queryset import NotUniqueError, OperationError
from pymongo import ReadPreference
from pymongo.errors import PyMongoError

from apps.analyzer.hidden_text import HiddenTextFilters
from apps.analyzer.models import (
    SCOPED_CLASSIFIER_CLASSES,
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierHiddenText,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    apply_classifier_author_regex,
    apply_classifier_authors,
    apply_classifier_feeds,
    apply_classifier_tags,
    apply_classifier_text_regex,
    apply_classifier_texts,
    apply_classifier_title_regex,
    apply_classifier_titles,
    apply_classifier_url_regex,
    apply_classifier_urls,
    classifier_title_matches,
    classifier_write_lock,
    get_classifiers_for_user,
    load_scoped_classifiers,
    move_classifier,
    sort_classifiers_by_feed,
)
from apps.notifications.models import MUserFeedNotification
from apps.profile.models import MCustomStyling, MDashboardRiver, MGiftCode, MRedeemedCode, MReferral, Profile
from apps.reader import feed_auth
from apps.reader.forms import FeatureForm, LoginForm, SignupForm
from apps.reader.metrics import (
    READER_LOAD_PHASE_DURATION,
    READER_LOAD_REQUESTS,
    READER_LOAD_SLOW_REQUESTS,
    normalize_reader_metrics_read_filter,
)
from apps.reader.models import (
    Feature,
    FeedCredential,
    MCustomFeedIcon,
    MFolderAutoMarkRead,
    MFolderIcon,
    RUserStory,
    RUserUnreadStory,
    UserSubscription,
    UserSubscriptionFolders,
)
from apps.recommendations.models import RecommendedFeed
from apps.reorganize import rollout
from apps.rss_feeds.models import MFeedIcon, MSavedSearch, MStarredStoryCounts
from apps.search.models import MUserSearch, SearchStory
from apps.statistics.models import MAnalyticsLoader, MStatistics
from apps.statistics.rstats import RStats
from apps.statistics.rtrending import RTrendingStory

# from apps.search.models import SearchStarredStory
try:
    from apps.rss_feeds.models import DuplicateFeed, Feed, MFeedPage, MStarredStory, MStory
except:
    pass
import tweepy

from apps.categories.models import MCategory
from apps.reader.subscription_batch import BANNED_URLS
from apps.reader.tasks import MarkStoriesAsUnread
from apps.rss_feeds.page_importer import PageImporter
from apps.rss_feeds.tasks import ScheduleImmediateFetches
from apps.social.models import (
    MActivity,
    MInteraction,
    MSharedStory,
    MSocialProfile,
    MSocialServices,
    MSocialSubscription,
)
from apps.social.views import blurblog_unread_hashes, load_social_page
from utils import json_functions as json
from utils import log as logging
from utils.feed_functions import relative_timesince
from utils.feedfinder_forman import FeedAuthenticationRequired
from utils.folder_paths import (
    InvalidFolderPath,
    folder_path_errors,
    parse_folder_path,
    parse_folder_paths,
    resolve_folder_path,
)
from utils.insta_fetch import insta_fetch_denial
from utils.ratelimit import ratelimit, ratelimit_by_url_user
from utils.story_functions import (
    extract_shared_quote,
    format_story_link_date__long,
    format_story_link_date__short,
    localized_date,
    strip_tags,
    strip_tags_preserve_blockquote,
)
from utils.url_safety import BLOCKED_PRIVATE_URL_MESSAGE, UnsafeUrlError, validate_public_url
from utils.user_functions import ajax_login_required, extract_user_agent, get_user
from utils.view_functions import RequestDeduplicator, get_argument_or_404, is_true, render_to, required_params
from vendor.timezones.utilities import localtime_for_timezone

ALLOWED_SUBDOMAINS = [
    "dev",
    "www",
    "hwww",
    "dwww",
    # 'beta',  # Comment to redirect beta -> www, uncomment to allow beta -> staging (+ dns changes)
    "staging",
    "hstaging",
    "discovery",
    "debug",
    "debug3",
    "staging2",
    "staging3",
    "nb",
]
# Deprecated: lazy merge is now always used for all river loads (no ZUNIONSTORE)
RIVER_SLOWDOWN_USERS = []


def int_or_default(value, default):
    """
    Parse an integer request parameter, falling back to the default when it doesn't parse.

    Bots and broken clients regularly mangle querystrings, sending values like
    page="6&feed_address=https://444.hu/feed&order=newest" or limit="abc". Those are
    garbage rather than a real request, so silently using the default beats a 500.
    """
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def int_feed_ids(feed_ids):
    """
    Convert a list of feed id parameters to integers, dropping anything that isn't numeric.

    Same mangled-querystring problem as int_or_default: feed ids arrive as
    "Entrepreneuriat" or as an entire querystring crammed into one value.
    """
    parsed_feed_ids = []
    for feed_id in feed_ids:
        parsed_feed_id = int_or_default(feed_id, None)
        if parsed_feed_id is not None:
            parsed_feed_ids.append(parsed_feed_id)
    return parsed_feed_ids


def countable_feed_ids(feed_ids):
    """
    Keep the feed id parameters that UserSubscription.feeds_with_updated_counts can count.

    Clients also send the name of the open view ("add-site") or a missing id ("None"), which
    match no feed and fail the query. Rivers and saved views stay, because
    feeds_with_updated_counts in apps/reader/models.py answers those with every subscription.
    """
    return [feed_id for feed_id in feed_ids if feed_id.isdecimal() or feed_id.startswith(("river", "saved"))]


def adjust_read_filter_for_date_range(
    read_filter, date_filter_start_utc, date_filter_end_start_utc, unread_cutoff
):
    """
    Auto-switch from unread to all if date filter extends beyond unread cutoff.

    If the read filter is set to unread only and the date range starts or ends
    earlier than the user's unread cutoff, switch to all stories so we can show
    stories that wouldn't otherwise be surfaced.
    """
    if read_filter != "unread":
        return read_filter

    should_switch_to_all = False
    if unread_cutoff:
        unread_cutoff_naive = unread_cutoff.replace(tzinfo=None) if unread_cutoff.tzinfo else unread_cutoff
    else:
        unread_cutoff_naive = None

    if unread_cutoff_naive:
        if date_filter_start_utc and date_filter_start_utc < unread_cutoff_naive:
            should_switch_to_all = True

        if date_filter_end_start_utc and date_filter_end_start_utc < unread_cutoff_naive:
            should_switch_to_all = True

    if should_switch_to_all:
        logging.user(
            None,
            f"~FRSwitching read_filter from unread to all: "
            f"date_start={date_filter_start_utc}, date_end={date_filter_end_start_utc}, "
            f"unread_cutoff={unread_cutoff}",
        )
        return "all"

    return read_filter


def normalize_date_filters(date_filter_start, date_filter_end, user_timezone):
    """
    Convert date filter strings (YYYY-MM-DD) in the user's timezone into UTC datetimes.

    Returns a tuple of:
        (start_utc_inclusive, end_utc_exclusive, end_utc_start_of_day)
    """
    tz = user_timezone or pytz.UTC
    if isinstance(tz, str):
        try:
            tz = pytz.timezone(tz)
        except pytz.UnknownTimeZoneError:
            tz = pytz.UTC

    start_utc = None
    end_utc_exclusive = None
    end_utc_start_of_day = None

    if date_filter_start and date_filter_start != "all":
        try:
            start_naive = datetime.datetime.strptime(date_filter_start, "%Y-%m-%d")
            if hasattr(tz, "localize"):
                start_local = tz.localize(start_naive, is_dst=None)
            else:
                start_local = start_naive.replace(tzinfo=tz)
            start_utc = start_local.astimezone(pytz.UTC).replace(tzinfo=None)
        except (ValueError, pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
            start_utc = None

    if date_filter_end and date_filter_end != "all":
        try:
            end_start_naive = datetime.datetime.strptime(date_filter_end, "%Y-%m-%d")
            if hasattr(tz, "localize"):
                end_start_local = tz.localize(end_start_naive, is_dst=None)
            else:
                end_start_local = end_start_naive.replace(tzinfo=tz)
            end_utc_start_of_day = end_start_local.astimezone(pytz.UTC).replace(tzinfo=None)

            next_day_local = end_start_local + datetime.timedelta(days=1)
            if hasattr(tz, "normalize"):
                next_day_local = tz.normalize(next_day_local)
            end_utc_exclusive = next_day_local.astimezone(pytz.UTC).replace(tzinfo=None)
        except (ValueError, pytz.AmbiguousTimeError, pytz.NonExistentTimeError):
            end_utc_exclusive = None
            end_utc_start_of_day = None

    return start_utc, end_utc_exclusive, end_utc_start_of_day


# Classifier filter banner view: most stories are loaded via the normal
# feed/river/folder path and then narrowed here. Archive folder/global tag
# filters can use the story tag index before falling back to this bounded scan.
# Match semantics mirror apps/analyzer/models.py:apply_classifier_* so the
# banner hits the same stories a trained classifier would.
CLASSIFIER_FILTER_TYPES = ("tag", "author", "title", "url", "text")
# The multiplier inflates the fetch window so post-filtering has enough
# raw stories to actually find every match. Some pages may still return
# fewer than `limit` — deliberately dumb, pagination can keep going.
CLASSIFIER_FILTER_SCAN_MULTIPLIER = 20
# Story views 404 past this page.
MAX_STORY_PAGE = 400


def normalize_classifier_filter_params(type_value, raw_value, scope_value):
    classifier_type = (type_value or "").strip() or None
    classifier_value = (raw_value or "").strip() or None
    if classifier_type and classifier_type not in CLASSIFIER_FILTER_TYPES:
        classifier_type = None
        classifier_value = None
    scope = (scope_value or "feed").strip() or "feed"
    if scope not in ("feed", "folder", "global"):
        scope = "feed"
    return classifier_type, classifier_value, scope


def filter_stories_by_classifier(stories, classifier_type, classifier_value):
    if not stories or not classifier_type or not classifier_value:
        return stories

    needle_lower = classifier_value.lower()

    def matches(story):
        if classifier_type == "tag":
            return classifier_value in (story.get("story_tags") or [])
        if classifier_type == "author":
            return story.get("story_authors") == classifier_value
        if classifier_type == "title":
            return classifier_title_matches(story.get("story_title"), classifier_value)
        if classifier_type == "url":
            return needle_lower in (story.get("story_permalink") or "").lower()
        if classifier_type == "text":
            content = story.get("story_content") or ""
            return needle_lower in strip_tags(content).lower()
        return False

    return [story for story in stories if matches(story)]


@never_cache
@ensure_csrf_cookie
@render_to("reader/dashboard.xhtml")
def index(request, **kwargs):
    subdomain = request.subdomain
    if request.method == "GET" and subdomain and subdomain not in ALLOWED_SUBDOMAINS:
        username = subdomain
        if "." in username:
            username = username.split(".")[0]
        user = User.objects.filter(username=username)
        if not user:
            user = User.objects.filter(username__iexact=username)
        if user:
            user = user[0]
        if not user:
            return HttpResponseRedirect(
                "https://%s%s" % (Site.objects.get_current().domain, reverse("index"))
            )
        return load_social_page(request, user_id=user.pk, username=request.subdomain, **kwargs)
    if request.user.is_anonymous:
        return welcome(request, **kwargs)
    else:
        return dashboard(request, **kwargs)


def dashboard(request, **kwargs):
    user = request.user
    feed_count = UserSubscription.objects.filter(user=request.user).count()
    # recommended_feeds = RecommendedFeed.objects.filter(is_public=True,
    #                                                    approved_date__lte=datetime.datetime.now()
    #                                                    ).select_related('feed')[:2]
    unmoderated_feeds = []
    if user.is_staff:
        unmoderated_feeds = RecommendedFeed.objects.filter(
            is_public=False, declined_date__isnull=True
        ).select_related("feed")[:2]
    statistics = MStatistics.all()
    social_profile = MSocialProfile.get_user(user.pk)
    custom_styling = MCustomStyling.get_user(user.pk)
    dashboard_rivers = MDashboardRiver.get_user_rivers(user.pk)
    preferences = json.decode(user.profile.preferences)
    from apps.briefing.models import MBriefingPreferences

    briefing_prefs = MBriefingPreferences.objects.filter(user_id=user.pk).only("enabled").first()
    preferences["briefing_enabled"] = briefing_prefs.enabled if briefing_prefs else True
    user.profile.preferences = json.encode(preferences)

    if not user.is_active:
        url = "https://%s%s" % (Site.objects.get_current().domain, reverse("stripe-form"))
        return HttpResponseRedirect(url)

    logging.user(request, "~FBLoading dashboard")

    return {
        "user_profile": user.profile,
        "preferences": preferences,
        "feed_count": feed_count,
        "custom_styling": custom_styling,
        "dashboard_rivers": dashboard_rivers,
        "account_images": list(range(1, 4)),
        # 'recommended_feeds' : recommended_feeds,
        "unmoderated_feeds": unmoderated_feeds,
        "statistics": statistics,
        "social_profile": social_profile,
        "debug": settings.DEBUG,
        "debug_assets": settings.DEBUG_ASSETS,
    }, "reader/dashboard.xhtml"


@ensure_csrf_cookie
@render_to("reader/dashboard.xhtml")
def welcome_req(request, **kwargs):
    return welcome(request, **kwargs)


def welcome(request, **kwargs):
    user = get_user(request)
    statistics = MStatistics.all()
    social_profile = MSocialProfile.get_user(user.pk)

    if request.method == "POST":
        # views.py tells the two welcome forms apart by their fields, since the button label is translated.
        if "login-username" in request.POST:
            login_form = LoginForm(request.POST, prefix="login")
            signup_form = SignupForm(prefix="signup")
        else:
            signup_form = SignupForm(request.POST, prefix="signup")
            return {"form": signup_form}, "accounts/signup.html"
    else:
        login_form = LoginForm(prefix="login")
        signup_form = SignupForm(prefix="signup")

    logging.user(request, "~FBLoading welcome")

    from apps.reader.welcome_content import (
        build_bottom_catalog,
        build_faq_catalog,
        build_feature_catalog,
        build_pricing_catalog,
        build_style_catalog,
        build_testimonial_catalog,
        build_welcome_json_ld,
    )
    from apps.static import manual
    from apps.static.acquisition import expected_signup_intent

    faq_catalog = build_faq_catalog()

    return {
        "user_profile": hasattr(user, "profile") and user.profile,
        "login_form": login_form,
        "signup_form": signup_form,
        "statistics": statistics,
        "social_profile": social_profile,
        "post_request": request.method == "POST",
        # views.py: a sign-up button on a public page (templates/static/manual_base.xhtml) arrives with
        # ?intent=, so the form card opens on Sign Up for that visitor.
        "signup_first": request.method == "GET" and "intent" in request.GET,
        # views.py: the feature a sign-up from here will be taken to, named under the sign-up form.
        "signup_intent_label": manual.intent_label(expected_signup_intent(request)),
        "feature_catalog": build_feature_catalog(),
        "style_catalog": build_style_catalog(),
        "pricing_catalog": build_pricing_catalog(),
        "testimonial_catalog": build_testimonial_catalog(),
        "faq_catalog": faq_catalog,
        "welcome_json_ld": build_welcome_json_ld(faq_catalog),
        "bottom_catalog": build_bottom_catalog(statistics),
    }, "reader/welcome.xhtml"


@never_cache
def login(request):
    code = -1
    message = ""
    if request.method == "POST":
        form = LoginForm(request.POST, prefix="login")
        if form.is_valid():
            login_user(request, form.get_user(), backend="django.contrib.auth.backends.ModelBackend")
            if request.POST.get("api"):
                logging.user(form.get_user(), "~FG~BB~SKiPhone Login~FW")
                code = 1
            else:
                logging.user(form.get_user(), "~FG~BBLogin~FW")
                next_url = request.POST.get("next", "")
                if next_url:
                    return HttpResponseRedirect(next_url)
                return HttpResponseRedirect(reverse("index"))
        else:
            message = list(form.errors.items())[0][1][0]

    if request.POST.get("api"):
        return HttpResponse(json.encode(dict(code=code, message=message)), content_type="application/json")
    else:
        return index(request)


@never_cache
@ensure_csrf_cookie
@render_to("accounts/signup.html")
def signup(request):
    if request.method == "POST":
        if settings.ENFORCE_SIGNUP_CAPTCHA:
            signup_form = SignupForm(request.POST, prefix="signup")
            return {"form": signup_form}

        form = SignupForm(prefix="signup", data=request.POST)
        if form.is_valid():
            new_user = form.save(request=request)
            login_user(request, new_user, backend="django.contrib.auth.backends.ModelBackend")
            logging.user(new_user, "~FG~SB~BBNEW SIGNUP: ~FW%s" % new_user.email)

            # Record referral if present
            referrer_username = request.COOKIES.get("nb_referrer") or request.POST.get("referrer")
            if referrer_username:
                try:
                    referrer = User.objects.get(username__iexact=referrer_username)
                    if referrer.pk != new_user.pk:
                        MReferral.create_referral(referrer.pk, new_user.pk, new_user.username)
                except User.DoesNotExist:
                    pass

            # Redeem gift code if present
            gift_code = request.COOKIES.get("nb_gift_code") or request.POST.get("gift_code")
            if gift_code:
                gift = MGiftCode.objects.filter(gift_code__iexact=gift_code).first()
                if gift and not gift.redeemed_date:
                    MRedeemedCode.redeem(user=new_user, gift_code=gift_code)

            from apps.static.acquisition import clear_acquisition_cookie

            if not new_user.is_active:
                url = "https://%s%s" % (Site.objects.get_current().domain, reverse("stripe-form"))
                response = HttpResponseRedirect(url)
            else:
                response = HttpResponseRedirect(reverse("index"))
            clear_acquisition_cookie(response)
            return response

    # GET: show signup form, with referrer/gift context if present
    referrer_username = request.GET.get("ref") or request.COOKIES.get("nb_referrer")
    gift_code = request.GET.get("gift") or request.COOKIES.get("nb_gift_code")
    form = SignupForm(prefix="signup")

    return {
        "form": form,
        "referrer": referrer_username,
        "gift_code": gift_code,
    }


@never_cache
def logout(request):
    logging.user(request, "~FG~BBLogout~FW")
    logout_user(request)

    if request.GET.get("api"):
        return HttpResponse(json.encode(dict(code=1)), content_type="application/json")
    else:
        return HttpResponseRedirect(reverse("index"))


def autologin(request, username, secret):
    next = request.GET.get("next", "")

    if not username or not secret:
        return HttpResponseForbidden()

    profile = Profile.objects.filter(user__username=username, secret_token=secret)
    if not profile:
        return HttpResponseForbidden()

    user = profile[0].user
    user.backend = settings.AUTHENTICATION_BACKENDS[0]
    login_user(request, user, backend="django.contrib.auth.backends.ModelBackend")
    logging.user(user, "~FG~BB~SKAuto-Login. Next stop: %s~FW" % (next if next else "Homepage",))

    if next and not next.startswith("/"):
        next = "?next=" + next
        return HttpResponseRedirect(reverse("index") + next)
    elif next:
        return HttpResponseRedirect(next)
    else:
        return HttpResponseRedirect(reverse("index"))


def dev_autologin(request, username=None):
    """
    Development-only autologin endpoint. ONLY works in local dev environment.
    Requires both DEBUG=True AND 'localhost' in NEWSBLUR_URL.

    Usage:
        /reader/dev/autologin/           - Login as DEV_AUTOLOGIN_USERNAME
        /reader/dev/autologin/<username>/ - Login as specific user
    """
    is_local_dev = settings.DEBUG and "localhost" in getattr(settings, "NEWSBLUR_URL", "")
    if not is_local_dev:
        return HttpResponseForbidden("Dev autologin only available in local development")

    next_url = request.GET.get("next", "")

    if not username:
        username = getattr(settings, "DEV_AUTOLOGIN_USERNAME", None)
        if not username:
            return HttpResponseForbidden("No username provided and DEV_AUTOLOGIN_USERNAME not set")

    try:
        user = User.objects.get(username__iexact=username)
    except User.DoesNotExist:
        return HttpResponseForbidden(f"User '{username}' not found")

    user.backend = settings.AUTHENTICATION_BACKENDS[0]
    login_user(request, user, backend="django.contrib.auth.backends.ModelBackend")
    logging.user(user, "~FG~BB~SK[DEV] Auto-Login. Next: %s~FW" % (next_url or "Homepage"))

    if next_url and not next_url.startswith("/"):
        return HttpResponseRedirect(reverse("index") + "?next=" + next_url)
    elif next_url:
        return HttpResponseRedirect(next_url)
    return HttpResponseRedirect(reverse("index"))


def _auto_unmute_expired_subs(user, expired_subs):
    """Atomically unmute expired timed mutes while honoring free feed caps and X usage billing.

    Re-checks active=False and mute_expires_at<=now under row locks so a mute extended
    concurrently is never undone and never consumes a slot. Serializes X activations on
    User.objects.select_for_update() (the same lock used by add_subscription,
    subscription_batch, set_feed_mute, save_feed_chooser, and auto_activate). Returns the
    exact set of UserSubscription PKs activated. See apps/reader/views.py.
    """
    if not expired_subs:
        return set()
    from django.db import transaction

    from utils.twitter_fetcher import is_x_user_address, user_can_use_x

    candidate_pks = [sub.pk for sub in expired_subs]
    order = {pk: idx for idx, pk in enumerate(candidate_pks)}
    has_x = any(is_x_user_address(sub.feed.feed_address) for sub in expired_subs)

    with transaction.atomic():
        if has_x:
            User.objects.select_for_update().get(pk=user.pk)
        now = datetime.datetime.now()
        still_expired = list(
            UserSubscription.objects.select_for_update(of=("self",))
            .filter(
                pk__in=candidate_pks,
                user=user,
                active=False,
                mute_expires_at__isnull=False,
                mute_expires_at__lte=now,
            )
            .select_related("feed")
        )
        still_expired.sort(key=lambda sub: order.get(sub.pk, len(order)))
        regular_ids = []
        x_ids = []
        for sub in still_expired:
            if is_x_user_address(sub.feed.feed_address):
                x_ids.append(sub.pk)
            else:
                regular_ids.append(sub.pk)

        allowed_ids = list(regular_ids)
        if x_ids:
            x_allowed = bool(getattr(settings, "X_API_BEARER_TOKEN", None)) and user_can_use_x(
                user, refresh_profile=True
            )
            if x_allowed:
                allowed_ids.extend(x_ids)
        if not user.profile.is_premium:
            active_count = UserSubscription.objects.filter(user=user, active=True).count()
            allowed_ids = allowed_ids[: max(0, 64 - active_count)]
        if allowed_ids:
            UserSubscription.objects.filter(
                pk__in=allowed_ids,
                user=user,
                active=False,
                mute_expires_at__isnull=False,
                mute_expires_at__lte=now,
            ).update(active=True, mute_expires_at=None)
        refreshed = {
            row["pk"]: row
            for row in UserSubscription.objects.filter(pk__in=candidate_pks, user=user).values(
                "pk", "active", "mute_expires_at"
            )
        }
        for sub in expired_subs:
            row = refreshed.get(sub.pk)
            if row is not None:
                sub.active = row["active"]
                sub.mute_expires_at = row["mute_expires_at"]
        return set(allowed_ids)


def _feed_list_subscriptions(user):
    # apps/reader/models.py only needs the related row's presence to identify a paused login.
    return user.subscriptions.select_related("feed", "feedcredential").defer(
        "feedcredential__encrypted_credentials"
    )


@ratelimit(minutes=1, requests=60)
@never_cache
@json.json_view
def load_feeds(request):
    user = get_user(request)
    feeds = {}
    include_favicons = is_true(request.GET.get("include_favicons", False))
    flat = is_true(request.GET.get("flat", False))
    update_counts = is_true(request.GET.get("update_counts", True))
    try:
        version = int(request.GET.get("v", 1))
    except (ValueError, TypeError):
        version = 1

    if include_favicons == "false":
        include_favicons = False
    if update_counts == "false":
        update_counts = False
    if flat == "false":
        flat = False

    if flat:
        return load_feeds_flat(request)

    platform = extract_user_agent(request)
    if platform in ["iPhone", "iPad", "Androd"]:
        # Remove this check once the iOS and Android updates go out which have update_counts=False
        # and then guarantee a refresh_feeds call
        update_counts = False

    try:
        folders = UserSubscriptionFolders.objects.get(user=user)
    except UserSubscriptionFolders.DoesNotExist:
        data = dict(feeds=[], folders=[])
        return data
    except UserSubscriptionFolders.MultipleObjectsReturned:
        UserSubscriptionFolders.objects.filter(user=user)[1:].delete()
        folders = UserSubscriptionFolders.objects.get(user=user)

    user_subs = _feed_list_subscriptions(user)
    notifications = MUserFeedNotification.feeds_for_user(user.pk)

    now = datetime.datetime.now()
    day_ago = now - datetime.timedelta(days=1)
    scheduled_feeds = []
    expired_subs = [
        sub for sub in user_subs if not sub.active and sub.mute_expires_at and sub.mute_expires_at <= now
    ]
    unmuted_pks = _auto_unmute_expired_subs(user, expired_subs)
    if unmuted_pks:
        logging.user(request, "~BB~FWAuto-unmuted ~SB%s~SN expired feeds" % len(unmuted_pks))
    for sub in user_subs:
        pk = sub.feed_id
        if update_counts and sub.needs_unread_recalc:
            sub.calculate_feed_scores(silent=True)
        feeds[pk] = sub.canonical(include_favicon=include_favicons)

        if not sub.active:
            continue
        if pk in notifications:
            feeds[pk].update(notifications[pk])
        if not sub.feed.active and not sub.feed.has_feed_exception:
            scheduled_feeds.append(sub.feed.pk)
        elif sub.feed.active_subscribers <= 0:
            scheduled_feeds.append(sub.feed.pk)
        elif sub.feed.next_scheduled_update < day_ago:
            scheduled_feeds.append(sub.feed.pk)

    if len(scheduled_feeds) > 0 and request.user.is_authenticated:
        logging.user(
            request,
            "~SN~FMTasking the scheduling immediate fetch of ~SB%s~SN feeds..." % len(scheduled_feeds),
        )
        ScheduleImmediateFetches.apply_async(kwargs=dict(feed_ids=scheduled_feeds, user_id=user.pk))

    starred_counts, starred_count = MStarredStoryCounts.user_counts(user.pk, include_total=True)
    if not starred_count and len(starred_counts):
        starred_count = MStarredStory.objects(user_id=user.pk).count()

    saved_searches = MSavedSearch.user_searches(user.pk)

    social_params = {
        "user_id": user.pk,
        "include_favicon": include_favicons,
        "update_counts": update_counts,
    }
    social_feeds = MSocialSubscription.feeds(**social_params)
    social_profile = MSocialProfile.profile(user.pk)
    social_services = MSocialServices.profile(user.pk)
    dashboard_rivers = MDashboardRiver.get_user_rivers(user.pk)

    categories = None
    if not user_subs:
        categories = MCategory.serialize()

    folder_icons = MFolderIcon.get_folder_icons_for_user(user.pk)
    folder_icons_dict = {fi.folder_title: fi.to_json() for fi in folder_icons}

    feed_icons = MCustomFeedIcon.get_feed_icons_for_user(user.pk)
    feed_icons_dict = {str(fi.feed_id): fi.to_json() for fi in feed_icons}

    folder_auto_mark_read = MFolderAutoMarkRead.get_folder_settings_for_user(user.pk)
    folder_auto_mark_read_dict = {fs.folder_title: fs.to_json() for fs in folder_auto_mark_read}

    from apps.media_player.models import MMediaPlaybackState

    playback_state = MMediaPlaybackState.get_state_with_redis_position(user.pk)

    logging.user(
        request,
        "~FB~SBLoading ~FY%s~FB/~FM%s~FB feeds/socials%s"
        % (len(list(feeds.keys())), len(social_feeds), ". ~FCUpdating counts." if update_counts else ""),
    )

    data = {
        "feeds": list(feeds.values()) if version == 2 else feeds,
        "social_feeds": social_feeds,
        "social_profile": social_profile,
        "social_services": social_services,
        "user_profile": user.profile,
        "is_staff": user.is_staff,
        "user_id": user.pk,
        "folders": json.decode(folders.folders),
        "folder_paths_supported": True,
        "starred_count": starred_count,
        "starred_counts": starred_counts,
        "saved_searches": saved_searches,
        "dashboard_rivers": dashboard_rivers,
        "categories": categories,
        "folder_icons": folder_icons_dict,
        "feed_icons": feed_icons_dict,
        "folder_auto_mark_read": folder_auto_mark_read_dict,
        "playback_state": playback_state,
        "share_ext_token": user.profile.secret_token,
        # Whether to show the growth prompt into Reorganize with AI (apps/reorganize/rollout.py).
        "organize_prompt_due": (
            user.is_authenticated and rollout.prompt_due(user, rollout.active_count(feeds))
        ),
    }
    return data


@json.json_view
def load_feed_favicons(request):
    user = get_user(request)
    feed_ids = request.GET.getlist("feed_ids") or request.GET.getlist("feed_ids[]")

    if not feed_ids:
        user_subs = UserSubscription.objects.select_related("feed").filter(user=user, active=True)
        feed_ids = [sub["feed__pk"] for sub in user_subs.values("feed__pk")]

    feed_icons = dict([(i.feed_id, i.data) for i in MFeedIcon.objects(feed_id__in=feed_ids)])

    return feed_icons


def load_feeds_flat(request):
    user = request.user
    include_favicons = is_true(request.GET.get("include_favicons", False))
    update_counts = is_true(request.GET.get("update_counts", True))
    include_inactive = is_true(request.GET.get("include_inactive", False))
    background_ios = is_true(request.GET.get("background_ios", False))

    feeds = {}
    inactive_feeds = {}
    now = datetime.datetime.now()
    day_ago = now - datetime.timedelta(days=1)
    scheduled_feeds = []
    iphone_version = "2.1"  # Preserved forever. Don't change.
    latest_ios_build = "52"
    latest_ios_version = "5.0.0b2"

    if include_favicons == "false":
        include_favicons = False
    if update_counts == "false":
        update_counts = False

    if not user.is_authenticated:
        return HttpResponseForbidden()

    try:
        folders = UserSubscriptionFolders.objects.get(user=user)
    except UserSubscriptionFolders.DoesNotExist:
        folders = []

    # Include expired muted feeds alongside active feeds so they get auto-unmuted
    subscriptions = _feed_list_subscriptions(user)
    user_subs = subscriptions.filter(
        Q(active=True) | Q(active=False, mute_expires_at__isnull=False, mute_expires_at__lte=now)
    )
    notifications = MUserFeedNotification.feeds_for_user(user.pk)
    if not user_subs and folders:
        folders.auto_activate()
        user_subs = subscriptions.filter(active=True)
    if include_inactive:
        inactive_subs = subscriptions.filter(active=False)

    expired_subs = [
        sub for sub in user_subs if not sub.active and sub.mute_expires_at and sub.mute_expires_at <= now
    ]
    unmuted_pks = _auto_unmute_expired_subs(user, expired_subs)
    if unmuted_pks:
        logging.user(request, "~BB~FWAuto-unmuted ~SB%s~SN expired feeds" % len(unmuted_pks))
    for sub in user_subs:
        if not sub.active:
            continue

        pk = sub.feed_id
        if update_counts and sub.needs_unread_recalc:
            sub.calculate_feed_scores(silent=True)
        feeds[pk] = sub.canonical(include_favicon=include_favicons)
        if not sub.feed.active and not sub.feed.has_feed_exception:
            scheduled_feeds.append(sub.feed.pk)
        elif sub.feed.active_subscribers <= 0:
            scheduled_feeds.append(sub.feed.pk)
        elif sub.feed.next_scheduled_update < day_ago:
            scheduled_feeds.append(sub.feed.pk)
        if pk in notifications:
            feeds[pk].update(notifications[pk])

    if include_inactive:
        for sub in inactive_subs:
            inactive_feeds[sub.feed_id] = sub.canonical(include_favicon=include_favicons)

    if len(scheduled_feeds) > 0 and request.user.is_authenticated:
        logging.user(
            request,
            "~SN~FMTasking the scheduling immediate fetch of ~SB%s~SN feeds..." % len(scheduled_feeds),
        )
        ScheduleImmediateFetches.apply_async(kwargs=dict(feed_ids=scheduled_feeds, user_id=user.pk))

    flat_folders = []
    flat_folders_with_inactive = []
    if folders:
        flat_folders = folders.flatten_folders(feeds=feeds)
        flat_folders_with_inactive = folders.flatten_folders(feeds=feeds, inactive_feeds=inactive_feeds)

    social_params = {
        "user_id": user.pk,
        "include_favicon": include_favicons,
        "update_counts": update_counts,
    }
    social_feeds = MSocialSubscription.feeds(**social_params)
    social_profile = MSocialProfile.profile(user.pk)
    social_services = MSocialServices.profile(user.pk)
    starred_counts, starred_count = MStarredStoryCounts.user_counts(user.pk, include_total=True)
    if not starred_count and len(starred_counts):
        starred_count = MStarredStory.objects(user_id=user.pk).count()

    categories = None
    if not user_subs:
        categories = MCategory.serialize()

    saved_searches = MSavedSearch.user_searches(user.pk)
    dashboard_rivers = MDashboardRiver.get_user_rivers(user.pk)

    folder_icons = MFolderIcon.get_folder_icons_for_user(user.pk)
    folder_icons_dict = {fi.folder_title: fi.to_json() for fi in folder_icons}

    feed_icons = MCustomFeedIcon.get_feed_icons_for_user(user.pk)
    feed_icons_dict = {str(fi.feed_id): fi.to_json() for fi in feed_icons}

    folder_auto_mark_read = MFolderAutoMarkRead.get_folder_settings_for_user(user.pk)
    folder_auto_mark_read_dict = {fs.folder_title: fs.to_json() for fs in folder_auto_mark_read}

    from apps.media_player.models import MMediaPlaybackState

    playback_state = MMediaPlaybackState.get_state_with_redis_position(user.pk)

    logging.user(
        request,
        "~FB~SBLoading ~FY%s~FB/~FM%s~FB/~FR%s~FB feeds/socials/inactive ~FMflat~FB%s%s"
        % (
            len(list(feeds.keys())),
            len(social_feeds),
            len(inactive_feeds),
            ". ~FCUpdating counts." if update_counts else "",
            " ~BB(background fetch)" if background_ios else "",
        ),
    )

    data = {
        "flat_folders": flat_folders,
        "flat_folders_with_inactive": flat_folders_with_inactive,
        "feeds": feeds,
        "inactive_feeds": inactive_feeds if include_inactive else {"0": "Include `include_inactive=true`"},
        "social_feeds": social_feeds,
        "social_profile": social_profile,
        "social_services": social_services,
        "user": user.username,
        "user_id": user.pk,
        "is_staff": user.is_staff,
        "user_profile": user.profile,
        "iphone_version": iphone_version,
        "latest_ios_build": latest_ios_build,
        "latest_ios_version": latest_ios_version,
        "categories": categories,
        "starred_count": starred_count,
        "starred_counts": starred_counts,
        "saved_searches": saved_searches,
        "dashboard_rivers": dashboard_rivers,
        "folder_icons": folder_icons_dict,
        "feed_icons": feed_icons_dict,
        "folder_auto_mark_read": folder_auto_mark_read_dict,
        "playback_state": playback_state,
        "share_ext_token": user.profile.secret_token,
        # Whether the app should show the growth prompt into Reorganize with AI (apps/reorganize/rollout.py).
        "organize_prompt_due": rollout.prompt_due(user, rollout.active_count(feeds)),
    }
    return data


class ratelimit_refresh_feeds(ratelimit):
    def should_ratelimit(self, request):
        feed_ids = request.POST.getlist("feed_id") or request.POST.getlist("feed_id[]")
        if len(feed_ids) == 1:
            return False
        return True


@ratelimit_refresh_feeds(minutes=1, requests=30)
@never_cache
@json.json_view
def refresh_feeds(request):
    get_post = getattr(request, request.method)
    start = datetime.datetime.now()
    start_time = time.time()
    user = get_user(request)
    feed_ids = get_post.getlist("feed_id") or get_post.getlist("feed_id[]")
    check_fetch_status = get_post.get("check_fetch_status")
    favicons_fetching = get_post.getlist("favicons_fetching") or get_post.getlist("favicons_fetching[]")
    # reader/views.py: Decided before ids are dropped, so naming only unusable ids doesn't refresh everything.
    refresh_all = not any(feed_ids)
    social_feed_ids = [feed_id for feed_id in feed_ids if "social:" in feed_id]
    feed_ids = countable_feed_ids(set(feed_ids) - set(social_feed_ids))

    feeds = {}
    if feed_ids or refresh_all:
        feeds = UserSubscription.feeds_with_updated_counts(
            user, feed_ids=feed_ids, check_fetch_status=check_fetch_status
        )
    checkpoint1 = datetime.datetime.now()
    social_feeds = {}
    if social_feed_ids or refresh_all:
        social_feeds = MSocialSubscription.feeds_with_updated_counts(user, social_feed_ids=social_feed_ids)
    checkpoint2 = datetime.datetime.now()

    favicons_fetching = [int(f) for f in favicons_fetching if f]
    feed_icons = {}
    if favicons_fetching:
        feed_icons = dict([(i.feed_id, i) for i in MFeedIcon.objects(feed_id__in=favicons_fetching)])
        for feed_id, feed in list(feeds.items()):
            if feed_id in favicons_fetching and feed_id in feed_icons:
                feeds[feed_id]["favicon"] = feed_icons[feed_id].data
                feeds[feed_id]["favicon_color"] = feed_icons[feed_id].color
                feeds[feed_id]["favicon_fetching"] = feed.get("favicon_fetching")

    user_subs = UserSubscription.objects.filter(user=user, active=True).only("feed")
    sub_feed_ids = [s.feed_id for s in user_subs]

    if favicons_fetching:
        moved_feed_ids = [f for f in favicons_fetching if f not in sub_feed_ids]
        for moved_feed_id in moved_feed_ids:
            duplicate_feeds = DuplicateFeed.objects.filter(duplicate_feed_id=moved_feed_id)

            if duplicate_feeds and duplicate_feeds[0].feed.pk in feeds:
                feeds[moved_feed_id] = feeds[duplicate_feeds[0].feed_id]
                feeds[moved_feed_id]["dupe_feed_id"] = duplicate_feeds[0].feed_id

    if check_fetch_status:
        missing_feed_ids = list(set(feed_ids) - set(sub_feed_ids))
        if missing_feed_ids:
            duplicate_feeds = DuplicateFeed.objects.filter(duplicate_feed_id__in=missing_feed_ids)
            for duplicate_feed in duplicate_feeds:
                feeds[duplicate_feed.duplicate_feed_id] = {"id": duplicate_feed.feed_id}

    interactions_count = MInteraction.user_unread_count(user.pk)

    if True or settings.DEBUG or check_fetch_status:
        end = datetime.datetime.now()
        extra_fetch = ""
        if check_fetch_status or favicons_fetching:
            extra_fetch = "(%s/%s)" % (check_fetch_status, len(favicons_fetching))
        logging.user(
            request,
            "~FBRefreshing %s+%s feeds %s (%.4s/%.4s/%.4s)"
            % (
                len(list(feeds.keys())),
                len(list(social_feeds.keys())),
                extra_fetch,
                (checkpoint1 - start).total_seconds(),
                (checkpoint2 - start).total_seconds(),
                (end - start).total_seconds(),
            ),
        )

    MAnalyticsLoader.add(page_load=time.time() - start_time)

    return {
        "feeds": feeds,
        "social_feeds": social_feeds,
        "interactions_count": interactions_count,
    }


@json.json_view
def interactions_count(request):
    user = get_user(request)

    interactions_count = MInteraction.user_unread_count(user.pk)

    return {
        "interactions_count": interactions_count,
    }


@never_cache
@ajax_login_required
@json.json_view
def feed_unread_count(request):
    get_post = getattr(request, request.method)
    start = time.time()
    user = request.user
    feed_ids = get_post.getlist("feed_id") or get_post.getlist("feed_id[]")

    force = request.GET.get("force", False)
    social_feed_ids = [feed_id for feed_id in feed_ids if "social:" in feed_id]
    feed_ids = countable_feed_ids(set(feed_ids) - set(social_feed_ids))

    feeds = {}
    if feed_ids:
        feeds = UserSubscription.feeds_with_updated_counts(user, feed_ids=feed_ids, force=force)

    social_feeds = {}
    if social_feed_ids:
        social_feeds = MSocialSubscription.feeds_with_updated_counts(user, social_feed_ids=social_feed_ids)

    if len(feed_ids) == 1:
        if settings.DEBUG:
            feed_title = Feed.get_by_id(feed_ids[0]).feed_title
        else:
            feed_title = feed_ids[0]
    elif len(social_feed_ids) == 1:
        social_profile = MSocialProfile.objects.get(user_id=social_feed_ids[0].replace("social:", ""))
        feed_title = social_profile.user.username if social_profile.user else "[deleted]"
    else:
        feed_title = "%s feeds" % (len(feeds) + len(social_feeds))
    logging.user(request, "~FBUpdating unread count on: %s" % feed_title)
    MAnalyticsLoader.add(page_load=time.time() - start)

    return {"feeds": feeds, "social_feeds": social_feeds}


def _preview_needs_refresh(feed):
    return not feed.fetched_once or feed.last_update < datetime.datetime.utcnow() - datetime.timedelta(days=1)


def _preview_poll_key(request, feed):
    return f"preview-poll:{request.user.pk}:{feed.pk}"


def _refresh_for_reader(request, feed, **options):
    from utils.twitter_fetcher import is_x_host, x_refresh_caller_check

    if is_x_host(feed.feed_address) and request.user.is_authenticated:
        x_error, x_caller_id = x_refresh_caller_check(request, feed)
        if x_error:
            # apps/reader/views.py can still return the cached stories without spending a refresh.
            return feed, None
        options["requesting_user_id"] = x_caller_id
    denial = insta_fetch_denial(request)
    if denial is not None:
        return feed, denial
    updated = feed.update(force=True, compute_scores=False, **options)
    feed = Feed.get_by_id(updated.pk if updated else feed.pk)
    if not feed or not FeedCredential.can_read(feed, request.user):
        raise Http404
    if _preview_needs_refresh(feed):
        # FeedDetailViewController.swift and TryFeedStoryFetcher.kt send insta_fetch on every
        # poll for up to a minute. A stalled refresh should spend only one attempt.
        cache.set(_preview_poll_key(request, feed), True, timeout=60)
    return feed, None


def refresh_feed(request, feed_id):
    start = time.time()
    user = get_user(request)
    if not request.user.is_authenticated:
        return HttpResponseForbidden()
    feed = get_object_or_404(Feed, pk=feed_id)
    if not FeedCredential.can_read(feed, request.user):
        raise Http404

    feed, denial = _refresh_for_reader(request, feed)
    if denial is not None:
        return denial
    try:
        usersub = UserSubscription.objects.get(user=user, feed=feed)
    except UserSubscription.DoesNotExist:
        # An unsubscribed user can still refresh a feed, there are just no scores to
        # recalculate. load_single_feed below already handles a missing subscription.
        usersub = None
    if usersub:
        usersub.calculate_feed_scores(silent=False)

    logging.user(request, "~FBRefreshing feed: %s" % feed)
    MAnalyticsLoader.add(page_load=time.time() - start)

    return load_single_feed(request, feed_id, refreshed=True)


def get_prompt_scores_or_queue(user, stories, feed_ids, folder_feed_ids=None):
    """Read cached AI prompt classifier scores (cache-read-only).

    Classification happens at FeedFetch time, not at read time.
    This function only reads from Redis cache and returns whatever
    scores are available. Uncached stories get no score.

    A prompt's score is only read for feeds the prompt covers (its own feed, every
    feed for a global prompt, the sites in its folder for a folder prompt), matching
    MClassifierPrompt.classify_stories in apps/analyzer/models.py. Pass the view's
    folder_feed_ids map when it has one; otherwise it's loaded only if a folder prompt
    needs it.

    Returns dict with:
      "scores": {story_hash: prompt_score} - aggregate score per story
      "details": {story_hash: [{"prompt": text, "score": int, "include_images": bool}]}
    """
    empty_result = {"scores": {}, "details": {}}
    if not stories or not feed_ids:
        return empty_result

    if not user.profile.can_use_ai_classifiers:
        return empty_result

    # Quick check: does user have any prompt classifiers?
    prompt_count = MClassifierPrompt.objects.filter(user_id=user.pk).count()
    if not prompt_count:
        return empty_result

    # Group stories by feed
    stories_by_feed = defaultdict(list)
    for story in stories:
        stories_by_feed[story["story_feed_id"]].append(story)

    # Get the prompts that apply to each story's feed (feed-specific, global, and folder
    # prompts whose folder holds the feed). Keyed by the stories' own feed ids, which the
    # fetcher caches scores under, even when the request named a duplicate feed id.
    prompts_by_feed = MClassifierPrompt.get_prompts_by_feed(
        user.pk, list(stories_by_feed.keys()), folder_feed_ids=folder_feed_ids
    )
    if not prompts_by_feed:
        return empty_result

    # Check cache for all prompts
    prompt_scores = {}  # {story_hash: aggregated_score}
    prompt_details = defaultdict(list)  # {story_hash: [{prompt, score, include_images}]}

    for feed_id, feed_stories in stories_by_feed.items():
        story_hashes = [s["story_hash"] for s in feed_stories]

        for prompt in prompts_by_feed.get(feed_id, []):
            prompt_id = str(prompt.id)
            cached = MClassifierPrompt.get_cached_scores(user.pk, prompt_id, feed_id, story_hashes)

            for sh in story_hashes:
                if sh in cached:
                    score = cached[sh]
                    # The AI returns 1 (Focus/match), 0 (Neutral), or -1 (Hidden).
                    # Only apply the score when the AI's result aligns with the
                    # classifier's intent: focus classifiers use AI score 1,
                    # hidden classifiers use AI score -1.
                    effective_score = 0
                    if prompt.classifier_type == "focus" and score == 1:
                        effective_score = 1
                    elif prompt.classifier_type == "hidden" and score == -1:
                        effective_score = -1
                    if effective_score != 0:
                        # views.py: Several prompts can match one story. A focus match is a
                        # like and a hidden match is a dislike, and as with any other pair of
                        # classifiers the like wins, so the story keeps the strongest score.
                        prompt_scores[sh] = max(prompt_scores.get(sh, effective_score), effective_score)
                        prompt_details[sh].append(
                            {
                                "prompt": prompt.prompt,
                                "score": effective_score,
                                "include_images": prompt.include_images,
                            }
                        )

    return {"scores": prompt_scores, "details": dict(prompt_details)}


def single_feed_unread_hashes(user, usersub):
    default_cutoff = user.profile.unread_cutoff
    auto_cutoff = usersub.get_auto_mark_read_cutoff()
    return UserSubscription.story_hashes(
        user.pk,
        read_filter="unread",
        feed_ids=[usersub.feed_id],
        usersubs=[usersub],
        cutoff_date=max(auto_cutoff, default_cutoff) if auto_cutoff else default_cutoff,
        metrics_source="feed_request",
    )


@never_cache
@json.json_view
def load_single_feed(request, feed_id, refreshed=False):
    start = time.time()
    user = get_user(request)
    limit = min(max(int_or_default(request.GET.get("limit", 6), 6), 1), 100)
    page = int_or_default(request.GET.get("page", 1), 1)
    delay = int_or_default(request.GET.get("delay", 0), 0)
    (
        classifier_filter_type,
        classifier_filter_value,
        _classifier_filter_scope,
    ) = normalize_classifier_filter_params(
        request.GET.get("classifier_filter_type"),
        request.GET.get("classifier_filter_value"),
        request.GET.get("classifier_filter_scope"),
    )
    # Inflate the fetch window so the post-query filter has enough raw
    # stories to find matches. Offset scales with the inflated page so
    # successive pages don't re-scan the same window.
    effective_limit = (
        limit * CLASSIFIER_FILTER_SCAN_MULTIPLIER
        if classifier_filter_type and classifier_filter_value
        else limit
    )
    offset = effective_limit * (page - 1)
    order = request.GET.get("order", "newest")
    read_filter = request.GET.get("read_filter", "all")
    date_filter_start = request.GET.get("date_filter_start")
    date_filter_end = request.GET.get("date_filter_end")
    # Sanitize date filters - JS sends "null" as a string
    if date_filter_start in ("null", "None", "", None):
        date_filter_start = None
    if date_filter_end in ("null", "None", "", None):
        date_filter_end = None
    # Date filtering is a Premium Archive feature
    if not user.profile.is_archive:
        date_filter_start = None
        date_filter_end = None
    query = request.GET.get("query", "").strip()
    include_story_content = is_true(request.GET.get("include_story_content", True))
    include_hidden = is_true(request.GET.get("include_hidden", False))
    include_feeds = is_true(request.GET.get("include_feeds", False))
    # apps/reader/views.py: background catch-up and dashboard calls pass dashboard=true so they
    # don't inflate usersub.feed_opens, trigger unread recalcs, or skew page_load metrics.
    on_dashboard = is_true(request.GET.get("dashboard", False)) or is_true(
        request.GET.get("on_dashboard", False)
    )
    message = None
    user_search = None

    dupe_feed_id = None
    user_profiles = []
    now = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone)
    if not feed_id:
        raise Http404

    feed_address = request.GET.get("feed_address")
    feed = Feed.get_by_id(feed_id, feed_address=feed_address)
    if not feed or not FeedCredential.can_read(feed, request.user):
        if feed and request.user.is_authenticated and request.user.subscriptions.filter(feed=feed).exists():
            return dict(
                feed_id=feed.pk,
                feed_login_paused=True,
                stories=[],
                user_profiles=[],
                feed_tags=[],
                feed_authors=[],
                classifiers={},
                has_more=False,
                message=gettext("Updates are paused. Open Site Settings to sign in again."),
            )
        raise Http404

    try:
        usersub = UserSubscription.objects.get(user=user, feed=feed)
    except UserSubscription.DoesNotExist:
        usersub = None

    # apps/reader/views.py: newsletters also require a subscription, even for staff.
    if feed.is_newsletter and not usersub:
        raise Http404

    if feed.num_subscribers == 1 and not usersub and not user.is_staff:
        # This feed could be private so user must be subscribed in order to read it
        raise Http404

    if page > MAX_STORY_PAGE:
        logging.user(request, "~BR~FK~SBOver page 400 on single feed: %s" % page)
        raise Http404

    if feed.is_timeless:
        from apps.timeless.views import load_timeless_single_feed_payload

        return load_timeless_single_feed_payload(
            request,
            feed,
            offset=offset,
            limit=effective_limit,
            classifier_filter_type=classifier_filter_type,
            classifier_filter_value=classifier_filter_value,
        )

    # reader.js requests an optional refresh after showing the cached preview.
    insta_fetch = is_true(request.GET.get("insta_fetch", False))
    denial = None
    if (
        insta_fetch
        and not refreshed
        and not usersub
        and _preview_needs_refresh(feed)
        and not cache.get(_preview_poll_key(request, feed))
    ):
        original_title = feed.feed_title
        feed, denial = _refresh_for_reader(request, feed, verbose=True)
        # RSS fetch may overwrite a good title (from PopularFeed) with a generic
        # one like "search results". Restore from PopularFeed if available.
        if denial is None and feed.feed_title != original_title:
            from apps.discover.models import PopularFeed as PopularFeedModel

            pf = PopularFeedModel.objects.filter(feed_id=feed.pk).first()
            if pf and pf.title:
                feed.feed_title = pf.title
                feed.save(update_fields=["feed_title"])

    has_more = False
    if query:
        if user.profile.is_premium:
            user_search = MUserSearch.get_user(user.pk)
            user_search.touch_search_date()
            stories = feed.find_stories(query, order=order, offset=offset, limit=limit)
            has_more = len(stories) >= limit
        else:
            stories = []
            message = "You must be a premium subscriber to search."
    else:
        # Only run feed aggregation if stories weren't already fetched via query
        date_filter_start_utc, date_filter_end_utc, date_filter_end_start_utc = normalize_date_filters(
            date_filter_start, date_filter_end, user.profile.timezone
        )

        # Auto-switch from unread to all if date filter extends beyond unread cutoff
        read_filter = adjust_read_filter_for_date_range(
            read_filter, date_filter_start_utc, date_filter_end_start_utc, user.profile.unread_cutoff
        )

        # Calculate cutoff date based on auto_mark_read_days setting (for archive users)
        default_cutoff = user.profile.unread_cutoff
        if usersub:
            auto_mark_read_cutoff = usersub.get_auto_mark_read_cutoff()
            # Use the more restrictive (newer) cutoff date
            if auto_mark_read_cutoff:
                cutoff_date = max(auto_mark_read_cutoff, default_cutoff)
            else:
                cutoff_date = default_cutoff
        else:
            cutoff_date = default_cutoff

        if read_filter == "starred":
            mstories = MStarredStory.objects(user_id=user.pk, story_feed_id=feed_id).order_by(
                "%sstarred_date" % ("-" if order == "newest" else "")
            )[offset : offset + effective_limit]
            stories = Feed.format_stories(mstories)
            has_more = len(stories) >= effective_limit
        elif usersub and read_filter == "unread":
            stories = usersub.get_stories(
                order=order,
                read_filter=read_filter,
                offset=offset,
                limit=effective_limit,
                cutoff_date=cutoff_date,
                date_filter_start=date_filter_start_utc,
                date_filter_end=date_filter_end_utc,
                metrics_source="feed_request",
            )
            has_more = len(stories) >= effective_limit
        else:
            stories = feed.get_stories(
                offset,
                effective_limit,
                order=order,
                date_filter_start=date_filter_start_utc,
                date_filter_end=date_filter_end_utc,
            )
            has_more = len(stories) >= effective_limit

    has_more = has_more and page < MAX_STORY_PAGE
    if classifier_filter_type and classifier_filter_value:
        # has_more counts the stories before this filter, so a short or empty page can still say true.
        stories = filter_stories_by_classifier(stories, classifier_filter_type, classifier_filter_value)

    checkpoint1 = time.time()

    try:
        stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(stories, user.pk)
    except redis.ConnectionError:
        logging.user(request, "~BR~FK~SBRedis is unavailable for shared stories.")

    checkpoint2 = time.time()

    # Get intelligence classifier for user

    has_scoped = user.profile.is_archive and user.profile.has_scoped_classifiers
    if usersub and usersub.is_trained:
        classifier_feeds = list(MClassifierFeed.objects(user_id=user.pk, feed_id=feed_id, social_user_id=0))
        classifier_authors = list(MClassifierAuthor.objects(user_id=user.pk, feed_id=feed_id))
        classifier_titles = list(MClassifierTitle.objects(user_id=user.pk, feed_id=feed_id))
        classifier_tags = list(MClassifierTag.objects(user_id=user.pk, feed_id=feed_id))
        classifier_texts = list(MClassifierText.objects(user_id=user.pk, feed_id=feed_id))
        classifier_urls = list(MClassifierUrl.objects(user_id=user.pk, feed_id=feed_id))
    elif has_scoped:
        classifier_feeds = []
        classifier_authors = []
        classifier_titles = []
        classifier_tags = []
        classifier_texts = []
        classifier_urls = []
    else:
        classifier_feeds = []
        classifier_authors = []
        classifier_titles = []
        classifier_tags = []
        classifier_texts = []
        classifier_urls = []

    # Load global/folder classifiers for Pro users with scoped classifiers
    folder_feed_ids = None
    if has_scoped:
        scoped = load_scoped_classifiers(user.pk)
        classifier_titles.extend(scoped["titles"])
        classifier_texts.extend(scoped["texts"])
        classifier_urls.extend(scoped["urls"])
        classifier_authors.extend(scoped["authors"])
        classifier_tags.extend(scoped["tags"])
        # Build folder_feed_ids map for folder-scoped classifiers
        try:
            usf = UserSubscriptionFolders.objects.get(user=user)
            flat_folders = usf.flatten_folders()
            folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}
        except UserSubscriptionFolders.DoesNotExist:
            folder_feed_ids = {}

    hidden_text_filters = HiddenTextFilters.for_user(user)
    classifiers = get_classifiers_for_user(
        user,
        feed_id=feed_id,
        classifier_feeds=classifier_feeds,
        classifier_authors=classifier_authors,
        classifier_titles=classifier_titles,
        classifier_tags=classifier_tags,
        classifier_texts=classifier_texts,
        classifier_urls=classifier_urls,
        folder_feed_ids=folder_feed_ids,
        classifier_hidden_texts=hidden_text_filters.classifiers_for_feed(feed.pk),
    )
    checkpoint3 = time.time()

    story_read_filter = "all" if query else read_filter
    unread_story_hashes = []
    if stories:
        if story_read_filter == "all" and usersub:
            unread_story_hashes = single_feed_unread_hashes(user, usersub)
        story_hashes = [story["story_hash"] for story in stories if story["story_hash"]]
        starred_stories = MStarredStory.objects(
            user_id=user.pk, story_feed_id=feed.pk, story_hash__in=story_hashes
        ).hint([("user_id", 1), ("story_hash", 1)])
        shared_story_hashes = MSharedStory.check_shared_story_hashes(user.pk, story_hashes)
        shared_stories = []
        if shared_story_hashes:
            shared_stories = (
                MSharedStory.objects(user_id=user.pk, story_hash__in=shared_story_hashes)
                .hint([("story_hash", 1)])
                .only("story_hash", "shared_date", "comments", "quote")
            )
        starred_stories = dict([(story.story_hash, story) for story in starred_stories])
        shared_stories = dict(
            [
                (
                    story.story_hash,
                    dict(shared_date=story.shared_date, comments=story.comments, quote=story.quote),
                )
                for story in shared_stories
            ]
        )

    checkpoint4 = time.time()

    # Check if user wants YouTube captions enabled
    user_preferences = json.decode(user.profile.preferences)
    youtube_captions_enabled = user_preferences.get("youtube_captions", False)

    user_is_pro = user.profile.is_pro

    # AI prompt classifiers (cached in Redis, async classification for uncached)
    prompt_data = get_prompt_scores_or_queue(
        user, stories, feed_ids=[feed_id], folder_feed_ids=folder_feed_ids
    )

    for story in stories:
        # Calculate intelligence BEFORE deleting story content (text classifier needs it)
        story["intelligence"] = {
            "feed": apply_classifier_feeds(classifier_feeds, feed),
            "author": apply_classifier_authors(classifier_authors, story, folder_feed_ids=folder_feed_ids),
            "author_regex": (
                apply_classifier_author_regex(classifier_authors, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "tags": apply_classifier_tags(classifier_tags, story, folder_feed_ids=folder_feed_ids),
            "title": apply_classifier_titles(classifier_titles, story, folder_feed_ids=folder_feed_ids),
            "title_regex": (
                apply_classifier_title_regex(classifier_titles, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "text": (
                apply_classifier_texts(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user.profile.premium_available_text_classifiers
                else 0
            ),
            "text_regex": (
                apply_classifier_text_regex(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro and user.profile.premium_available_text_classifiers
                else 0
            ),
            "url": apply_classifier_urls(
                classifier_urls,
                story,
                user_is_premium=user.profile.is_premium,
                folder_feed_ids=folder_feed_ids,
            ),
            "url_regex": (
                apply_classifier_url_regex(classifier_urls, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "prompt": prompt_data["scores"].get(story["story_hash"], 0),
        }
        story["prompt_classifiers"] = prompt_data["details"].get(story["story_hash"], [])
        story["score"] = UserSubscription.score_story(story["intelligence"])

        # Apply YouTube captions if user preference is enabled
        if youtube_captions_enabled and "story_content" in story and story["story_content"]:
            story["story_content"] = Feed.apply_youtube_captions(story["story_content"])

        # Hide Text patterns run after scoring, so text classifiers still read the whole
        # story (apps/analyzer/hidden_text.py).
        if include_story_content:
            hidden_text_filters.apply_to_stories([story])
        else:
            del story["story_content"]
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        nowtz = localtime_for_timezone(now, user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, nowtz)
        story["long_parsed_date"] = format_story_link_date__long(story_date, nowtz)
        if usersub:
            story["read_status"] = 1
            if not user.profile.is_archive and story["story_date"] < user.profile.unread_cutoff:
                story["read_status"] = 1
            elif story_read_filter == "all":
                story["read_status"] = 1 if story["story_hash"] not in unread_story_hashes else 0
            elif story_read_filter == "unread":
                story["read_status"] = 0
            if story["story_hash"] in starred_stories:
                story["starred"] = True
                starred_story = Feed.format_story(starred_stories[story["story_hash"]])
                starred_date = localtime_for_timezone(starred_story["starred_date"], user.profile.timezone)
                story["starred_date"] = format_story_link_date__long(starred_date, now)
                story["starred_timestamp"] = int(starred_date.timestamp())
                story["user_tags"] = starred_story["user_tags"]
                story["user_notes"] = starred_story["user_notes"]
                story["highlights"] = starred_story["highlights"]
            if story["story_hash"] in shared_stories:
                story["shared"] = True
                shared_date = localtime_for_timezone(
                    shared_stories[story["story_hash"]]["shared_date"], user.profile.timezone
                )
                story["shared_date"] = format_story_link_date__long(shared_date, now)
                story["shared_comments"] = strip_tags_preserve_blockquote(
                    shared_stories[story["story_hash"]]["comments"]
                )
                story["shared_quote"] = extract_shared_quote(
                    shared_stories[story["story_hash"]]["quote"],
                    shared_stories[story["story_hash"]]["comments"],
                )
        else:
            story["read_status"] = 1

    # Intelligence
    feed_tags = json.decode(feed.data.popular_tags) if feed.data.popular_tags else []
    feed_authors = json.decode(feed.data.popular_authors) if feed.data.popular_authors else []

    if include_feeds:
        feeds = Feed.objects.filter(pk__in=set([story["story_feed_id"] for story in stories]))
        feeds = [f.canonical(include_favicon=False) for f in feeds]

    if usersub and not on_dashboard:
        usersub.feed_opens += 1
        usersub.needs_unread_recalc = True
        try:
            usersub.save(update_fields=["feed_opens", "needs_unread_recalc"])
        except DatabaseError as e:
            logging.user(request, f"~BR~FK~SBNo changes in usersub, ignoring... {e}")

    phase_load_stories = checkpoint1 - start
    phase_shared = checkpoint2 - checkpoint1
    phase_classifiers = checkpoint3 - checkpoint2
    phase_story_meta = checkpoint4 - checkpoint3
    timediff = time.time() - start
    last_update = relative_timesince(feed.last_update)
    time_breakdown = ""
    if timediff > 1 or settings.DEBUG:
        time_breakdown = "~SN~FR(~SB%.4s/%.4s/%.4s/%.4s~SN)" % (
            phase_load_stories,
            phase_shared,
            phase_classifiers,
            phase_story_meta,
        )

    search_log = "~SN~FG(~SB%s~SN) " % query if query else ""
    date_filter_log = ""
    if date_filter_start and date_filter_start != "all":
        date_filter_log = f"~SN~FG(dates: {date_filter_start}"
        if date_filter_end and date_filter_end != "all":
            date_filter_log += f" to {date_filter_end}"
        date_filter_log += "~SN) "
    elif date_filter_end and date_filter_end != "all":
        date_filter_log = f"~SN~FG(dates: up to {date_filter_end}~SN) "

    logging.user(
        request,
        "~FYLoading feed: ~SB%s%s (%s/%s) %s%s%s"
        % (
            feed.feed_title[:22],
            ("~SN/p%s" % page) if page > 1 else "",
            order,
            read_filter,
            search_log,
            date_filter_log,
            time_breakdown,
        ),
    )

    metrics_read_filter = normalize_reader_metrics_read_filter(read_filter, query=bool(query))
    READER_LOAD_REQUESTS.labels(endpoint="feed", read_filter=metrics_read_filter).inc()
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="feed", phase="load_stories", read_filter=metrics_read_filter
    ).observe(phase_load_stories)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="feed", phase="shared_profiles", read_filter=metrics_read_filter
    ).observe(phase_shared)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="feed", phase="classifiers", read_filter=metrics_read_filter
    ).observe(phase_classifiers)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="feed", phase="story_meta", read_filter=metrics_read_filter
    ).observe(phase_story_meta)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="feed", phase="total", read_filter=metrics_read_filter
    ).observe(timediff)
    if timediff >= 0.25:
        READER_LOAD_SLOW_REQUESTS.labels(endpoint="feed", read_filter=metrics_read_filter).inc()
        logging.info(
            "reader_load "
            f"endpoint=feed read_filter={metrics_read_filter} page={page} "
            f"total_ms={int(timediff * 1000)} "
            f"load_ms={int(phase_load_stories * 1000)} "
            f"shared_ms={int(phase_shared * 1000)} "
            f"classifiers_ms={int(phase_classifiers * 1000)} "
            f"story_meta_ms={int(phase_story_meta * 1000)}"
        )

    if not on_dashboard:
        MAnalyticsLoader.add(page_load=timediff)
        if hasattr(request, "start_time"):
            seconds = time.time() - request.start_time
            RStats.add("page_load", duration=seconds)

    if not include_hidden:
        hidden_stories_removed = 0
        new_stories = []
        for story in stories:
            if story["score"] >= 0:
                new_stories.append(story)
            else:
                hidden_stories_removed += 1
        stories = new_stories

    # Apply story clustering for authenticated users who have it enabled
    if request.user.is_authenticated:
        user_prefs = json.decode(user.profile.preferences)
        if user_prefs.get("story_clustering", True):
            from apps.statistics.models import MStatistics

            clustering_reads_disabled = MStatistics.get("clustering_reads_disabled")
            if not clustering_reads_disabled:
                from apps.clustering.models import apply_clustering_to_stories

                classifiers_context = {
                    "classifier_feeds": classifier_feeds,
                    "classifier_authors": classifier_authors,
                    "classifier_titles": classifier_titles,
                    "classifier_tags": classifier_tags,
                    "classifier_texts": classifier_texts,
                    "classifier_urls": classifier_urls,
                    "folder_feed_ids": folder_feed_ids,
                    "user_is_pro": user_is_pro,
                    "unread_feed_story_hashes": unread_story_hashes,
                    "read_filter": read_filter,
                }
                include_expanded = user_prefs.get("cluster_preview_style") == "expanded"
                cluster_mode = user_prefs.get("cluster_mode", "related")
                stories = apply_clustering_to_stories(
                    stories,
                    user,
                    classifiers_context=classifiers_context,
                    include_expanded_data=include_expanded,
                    cluster_mode=cluster_mode,
                    hidden_text_filters=hidden_text_filters,
                )

    data = dict(
        stories=stories,
        read_context="single_feed" if story_read_filter == "all" else None,
        user_profiles=user_profiles,
        feed_tags=feed_tags,
        feed_authors=feed_authors,
        classifiers=classifiers,
        updated=last_update,
        user_search=user_search,
        feed_id=feed.pk,
        elapsed_time=round(float(timediff), 2),
        message=message,
        has_more=has_more,
    )

    if include_feeds:
        data["feeds"] = feeds
    if not include_hidden:
        data["hidden_stories_removed"] = hidden_stories_removed
    if dupe_feed_id:
        data["dupe_feed_id"] = dupe_feed_id
    if not usersub:
        # FeedDetailViewController.swift and TryFeedStoryFetcher.kt retry empty, never-fetched
        # previews even when not_yet_fetched is false. Only return an error if there's nothing to show.
        if denial is not None and not feed.fetched_once and not stories:
            return denial
        data.update(feed.canonical())
        # Override bad DB title with PopularFeed title for try-feeds
        if denial is None and (
            not data.get("feed_title") or data["feed_title"] in ("[Untitled]", "Untitled")
        ):
            from apps.discover.models import PopularFeed as PopularFeedModel

            pf = PopularFeedModel.objects.filter(feed_id=feed.pk).first()
            if pf and pf.title:
                data["feed_title"] = pf.title
                if feed.feed_title != pf.title:
                    feed.feed_title = pf.title
                    feed.save(update_fields=["feed_title"])
        # apps/rss_feeds/models.py supplies both completion flags for fresh previews.
        if denial is not None:
            data["insta_fetch_status"] = denial.status_code
            data["not_yet_fetched"] = False
        elif _preview_needs_refresh(feed):
            data["not_yet_fetched"] = True
            data["fetched_once"] = False
    else:
        # reader.js checks a new subscription's background fetch with ordinary feed reads.
        data["not_yet_fetched"] = feed.active and not feed.fetched_once and not feed.has_feed_exception
        data["fetched_once"] = feed.fetched_once
    # if not usersub and feed.num_subscribers <= 1:
    #     data = dict(code=-1, message="You must be subscribed to this feed.")

    # time.sleep(random.randint(1, 3))
    if delay and user.is_staff:
        # time.sleep(random.randint(2, 7) / 10.0)
        time.sleep(delay)
    # if page == 1:
    #     time.sleep(1)
    # else:
    #     time.sleep(20)
    # if page == 2:
    #     assert False

    return data


def load_feed_page(request, feed_id):
    if not feed_id:
        raise Http404

    feed = Feed.get_by_id(feed_id)
    if feed:
        if not FeedCredential.can_read(feed, request.user):
            raise Http404
        # The fetcher only keeps a page fresh while it is being opened, see
        # Feed.is_original_page_in_use in apps/rss_feeds/models.py.
        feed.mark_original_page_read()
    if feed and feed.has_page and not feed.has_page_exception:
        if settings.BACKED_BY_AWS.get("pages_on_node"):
            domain = Site.objects.get_current().domain
            url = "https://%s/original_page/%s" % (
                domain,
                feed.pk,
            )
            try:
                page_response = requests.get(url, verify=not settings.DEBUG)
            except requests.ConnectionError as e:
                logging.user(request, f"~FR~SBError loading original page: {url} {e}")
                page_response = None
            if page_response and page_response.status_code == 200:
                response = HttpResponse(page_response.content, content_type="text/html; charset=utf-8")
                response["Content-Encoding"] = "deflate"
                response["Last-Modified"] = page_response.headers.get("Last-modified")
                response["Etag"] = page_response.headers.get("Etag")
                response["Content-Length"] = str(len(page_response.content))
                logging.user(
                    request,
                    "~FYLoading original page (%s), proxied from node: ~SB%s bytes"
                    % (feed_id, len(page_response.content)),
                )
                return response

        if settings.BACKED_BY_AWS["pages_on_s3"] and feed.s3_page:
            if settings.PROXY_S3_PAGES:
                key = settings.S3_CONN.Bucket(settings.S3_PAGES_BUCKET_NAME).Object(key=feed.s3_pages_key)
                if key:
                    compressed_data = key.get()["Body"]
                    response = HttpResponse(compressed_data, content_type="text/html; charset=utf-8")
                    response["Content-Encoding"] = "gzip"

                    logging.user(
                        request, "~FYLoading original page, proxied: ~SB%s bytes" % (len(compressed_data))
                    )
                    return response
            else:
                logging.user(request, "~FYLoading original page, non-proxied")
                return HttpResponseRedirect("//%s/%s" % (settings.S3_PAGES_BUCKET_NAME, feed.s3_pages_key))

    # Mongo is only where pages are stored when they aren't on the page server. When they
    # are, its feed_pages collection holds copies from before that move, which are a last
    # resort behind a live fetch.
    pages_in_mongo = not settings.BACKED_BY_AWS.get("pages_on_node")
    data = MFeedPage.get_data(feed_id=feed_id) if pages_in_mongo else None

    if not data and feed and feed.has_page and not feed.has_page_exception:
        # Nothing stored: the page was never opened before, or it went unopened long enough
        # to be deleted. Fetch it now, which also stores it for the next open.
        data = PageImporter(feed, request=request).fetch_page()
        if data:
            logging.user(request, "~FYLoading original page (%s), ~SBfetched live" % feed_id)
            return HttpResponse(data, content_type="text/html; charset=utf-8")
        feed = Feed.get_by_id(feed_id)

    if not data and not pages_in_mongo:
        data = MFeedPage.get_data(feed_id=feed_id)

    if not data or not feed or not feed.has_page or feed.has_page_exception:
        logging.user(request, "~FYLoading original page, ~FRmissing")
        return render(request, "static/404_original_page.xhtml", {}, content_type="text/html", status=404)

    logging.user(request, "~FYLoading original page, from the db")
    return HttpResponse(data, content_type="text/html; charset=utf-8")


# 100 per 5 minutes: clients that page saved stories 10 at a time need one request per page,
# and 50 cut a sync of a few hundred saved stories off partway (forum #13844). The limiter's
# window is the current minute plus the five before it, so this is really 100 per 5 to 6
# minutes and a client that spends the whole budget at once is told to retry in 301 to 360
# seconds, depending on how far into the minute it is. apps/reader/views.py
@ratelimit(minutes=5, requests=100, use_path=True)
@json.json_view
def load_starred_stories(request):
    user = get_user(request)
    offset = int(request.GET.get("offset", 0))
    limit = int(request.GET.get("limit", 10))
    page = int(request.GET.get("page", 0))
    query = request.GET.get("query", "").strip()
    order = request.GET.get("order", "newest")
    read_filter = request.GET.get("read_filter", "all")
    date_filter_start = request.GET.get("date_filter_start")
    date_filter_end = request.GET.get("date_filter_end")
    # Sanitize date filters - JS sends "null" as a string
    if date_filter_start in ("null", "None", "", None):
        date_filter_start = None
    if date_filter_end in ("null", "None", "", None):
        date_filter_end = None
    # Date filtering is a Premium Archive feature
    if not user.profile.is_archive:
        date_filter_start = None
        date_filter_end = None
    tag = request.GET.get("tag")
    highlights = is_true(request.GET.get("highlights", False))
    story_hashes = request.GET.getlist("h") or request.GET.getlist("h[]")
    story_hashes = story_hashes[:100]
    try:
        version = int(request.GET.get("v", 1))
    except (ValueError, TypeError):
        version = 1
    now = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone)
    message = None
    order_by = "-" if order == "newest" else ""
    if page:
        offset = limit * (page - 1)

    # Normalize date filters from user timezone to UTC
    date_filter_start_utc, date_filter_end_utc, date_filter_end_start_utc = normalize_date_filters(
        date_filter_start, date_filter_end, user.profile.timezone
    )

    # Auto-switch from unread to all if date filter extends beyond unread cutoff
    read_filter = adjust_read_filter_for_date_range(
        read_filter, date_filter_start_utc, date_filter_end_start_utc, user.profile.unread_cutoff
    )

    if query:
        # results = SearchStarredStory.query(user.pk, query)
        # story_ids = [result.db_id for result in results]
        if user.profile.is_premium:
            stories = MStarredStory.find_stories(
                query,
                user.pk,
                tag=tag,
                highlights=bool(highlights),
                offset=offset,
                limit=limit,
                order=order,
                date_filter_start=date_filter_start_utc,
                date_filter_end=date_filter_end_utc,
            )
        else:
            stories = []
            message = "You must be a premium subscriber to search."
    elif highlights:
        if user.profile.is_premium:
            mstories_query = MStarredStory.objects(
                user_id=user.pk, highlights__exists=True, __raw__={"$where": "this.highlights.length > 0"}
            )
            if date_filter_start_utc:
                mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
            if date_filter_end_utc:
                mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
            mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
            stories = Feed.format_stories(mstories)
        else:
            stories = []
            message = "You must be a premium subscriber to read through saved story highlights."
    elif tag:
        if user.profile.is_premium:
            mstories_query = MStarredStory.objects(user_id=user.pk, user_tags__contains=tag)
            if date_filter_start_utc:
                mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
            if date_filter_end_utc:
                mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
            mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
            stories = Feed.format_stories(mstories)
        else:
            stories = []
            message = "You must be a premium subscriber to read saved stories by tag."
    elif story_hashes:
        limit = 100
        mstories_query = MStarredStory.objects(user_id=user.pk, story_hash__in=story_hashes)
        if date_filter_start_utc:
            mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
        if date_filter_end_utc:
            mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
        mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
        stories = Feed.format_stories(mstories)
    else:
        mstories_query = MStarredStory.objects(user_id=user.pk)
        if date_filter_start_utc:
            mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
        if date_filter_end_utc:
            mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
        mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
        stories = Feed.format_stories(mstories)

    # apps/reader/views.py: these are the reader's own saved copies, which survive unsubscribing.
    # Only anonymous visitors borrowing the homepage account need the original feed check.
    if request.user.is_anonymous:
        stories = FeedCredential.visible_stories(stories, request.user)
    stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(stories, user.pk, check_all=True)

    story_hashes = [story["story_hash"] for story in stories]
    story_feed_ids = list(set(s["story_feed_id"] for s in stories))
    usersub_ids = UserSubscription.objects.filter(user__pk=user.pk, feed__pk__in=story_feed_ids).values(
        "feed__pk"
    )
    usersub_ids = [us["feed__pk"] for us in usersub_ids]
    unsub_feed_ids = list(set(story_feed_ids).difference(set(usersub_ids)))
    unsub_feeds = Feed.objects.filter(pk__in=unsub_feed_ids)
    unsub_feeds = dict((feed.pk, feed.canonical(include_favicon=False)) for feed in unsub_feeds)
    for story in stories:
        if story["story_feed_id"] in unsub_feeds:
            continue
        duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=story["story_feed_id"])
        if not duplicate_feed:
            continue
        feed_id = duplicate_feed[0].feed_id
        try:
            saved_story = MStarredStory.objects.get(user_id=user.pk, story_hash=story["story_hash"])
            saved_story.feed_id = feed_id
            _, story_hash = MStory.split_story_hash(story["story_hash"])
            saved_story.story_hash = "%s:%s" % (feed_id, story_hash)
            saved_story.story_feed_id = feed_id
            story["story_hash"] = saved_story.story_hash
            story["story_feed_id"] = saved_story.story_feed_id
            saved_story.save()
            logging.user(
                request, "~FCSaving new feed for starred story: ~SB%s -> %s" % (story["story_hash"], feed_id)
            )
        except (MStarredStory.DoesNotExist, MStarredStory.MultipleObjectsReturned):
            logging.user(request, "~FCCan't find feed for starred story: ~SB%s" % (story["story_hash"]))
            continue

    shared_story_hashes = MSharedStory.check_shared_story_hashes(user.pk, story_hashes)
    shared_stories = []
    if shared_story_hashes:
        shared_stories = (
            MSharedStory.objects(user_id=user.pk, story_hash__in=shared_story_hashes)
            .hint([("story_hash", 1)])
            .only("story_hash", "shared_date", "comments", "quote")
        )
    shared_stories = dict(
        [
            (
                story.story_hash,
                dict(shared_date=story.shared_date, comments=story.comments, quote=story.quote),
            )
            for story in shared_stories
        ]
    )

    # Look up actual read status for starred stories from Redis
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    read_stories_key = "RS:%s" % user.pk
    story_hash_list = [s["story_hash"] for s in stories]
    if story_hash_list:
        pipeline = r.pipeline()
        for sh in story_hash_list:
            pipeline.sismember(read_stories_key, sh)
        read_results = pipeline.execute()
        read_story_hashes = {sh for sh, is_read in zip(story_hash_list, read_results) if is_read}
    else:
        read_story_hashes = set()

    nowtz = localtime_for_timezone(now, user.profile.timezone)
    for story in stories:
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, nowtz)
        story["long_parsed_date"] = format_story_link_date__long(story_date, nowtz)
        starred_date = localtime_for_timezone(story["starred_date"], user.profile.timezone)
        story["starred_date"] = format_story_link_date__long(starred_date, nowtz)
        story["starred_timestamp"] = int(starred_date.timestamp())
        story["read_status"] = 1 if story["story_hash"] in read_story_hashes else 0
        story["starred"] = True
        story["intelligence"] = {
            "feed": 1,
            "author": 0,
            "tags": 0,
            "title": 0,
            "title_regex": 0,
            "text": 0,
            "text_regex": 0,
            "url": 0,
            "url_regex": 0,
        }
        if story["story_hash"] in shared_stories:
            story["shared"] = True
            story["shared_comments"] = strip_tags_preserve_blockquote(
                shared_stories[story["story_hash"]]["comments"]
            )
            story["shared_quote"] = extract_shared_quote(
                shared_stories[story["story_hash"]]["quote"],
                shared_stories[story["story_hash"]]["comments"],
            )

    # Hide Text patterns (apps/analyzer/hidden_text.py).
    HiddenTextFilters.for_user(user).apply_to_stories(stories)

    search_log = "~SN~FG(~SB%s~SN)" % query if query else ""
    logging.user(request, "~FCLoading starred stories: ~SB%s stories %s" % (len(stories), search_log))

    return {
        "stories": stories,
        "user_profiles": user_profiles,
        "feeds": list(unsub_feeds.values()) if version == 2 else unsub_feeds,
        "message": message,
    }


@json.json_view
def starred_story_hashes(request):
    user = get_user(request)
    include_timestamps = is_true(request.GET.get("include_timestamps", False))

    mstories = (
        MStarredStory.objects(user_id=user.pk)
        .only("story_hash", "starred_date", "starred_updated")
        .order_by("-starred_date")
    )

    if include_timestamps:
        story_hashes = []
        for s in mstories:
            date = s.starred_date
            if s.starred_updated:
                date = s.starred_updated
            story_hashes.append((s.story_hash, date.strftime("%s")))
    else:
        story_hashes = [s.story_hash for s in mstories]

    logging.user(request, "~FYLoading ~FCstarred story hashes~FY: %s story hashes" % (len(story_hashes)))

    return dict(starred_story_hashes=story_hashes)


def get_private_feed_owner(user_id, secret_token):
    """
    Return the user whose saved story and folder RSS feeds a token opens, or None if it isn't theirs.

    Feed readers can't sign in, so the token in the URL is all that keeps these feeds private.
    """
    try:
        user = User.objects.get(pk=user_id)
        owner_token = user.profile.secret_token
    except (User.DoesNotExist, Profile.DoesNotExist):
        return None
    if not owner_token or not constant_time_compare(secret_token, owner_token):
        return None
    return user


def starred_stories_rss_feed(request, user_id, secret_token):
    return starred_stories_rss_feed_tag(request, user_id, secret_token, tag_slug=None)


def starred_stories_rss_feed_tag(request, user_id, secret_token, tag_slug):
    user = get_private_feed_owner(user_id, secret_token)
    if not user:
        return HttpResponseForbidden()

    if tag_slug == "_highlights":
        tag_counts = MStarredStoryCounts.objects(user_id=user_id, is_highlights=True).first()
        if not tag_counts:
            raise Http404
    elif tag_slug:
        tag_counts = MStarredStoryCounts.objects(
            user_id=user_id, slug=tag_slug, is_highlights__ne=True
        ).first()
        if not tag_counts and tag_slug == "highlights":
            tag_counts = MStarredStoryCounts.objects(user_id=user_id, is_highlights=True).first()
        if not tag_counts:
            raise Http404
    else:
        _, starred_count = MStarredStoryCounts.user_counts(user.pk, include_total=True)

    data = {}
    if tag_slug and tag_counts.is_highlights:
        data["title"] = "Saved Stories - Highlights"
    elif tag_slug:
        data["title"] = "Saved Stories - %s" % tag_counts.tag
    else:
        data["title"] = "Saved Stories"
    # apps/reader/views.py: web routes Highlights to /saved/-highlights independently of the _highlights RSS slug.
    link_tag = "-highlights" if (tag_slug and tag_counts.is_highlights) else tag_slug
    data["link"] = "%s%s" % (
        settings.NEWSBLUR_URL,
        reverse("saved-stories-tag", kwargs=dict(tag_name=link_tag)),
    )
    if tag_slug and tag_counts.is_highlights:
        data["description"] = "Stories highlighted by %s on NewsBlur." % (user.username)
    elif tag_slug:
        data["description"] = 'Stories saved by %s on NewsBlur with the tag "%s".' % (
            user.username,
            tag_counts.tag,
        )
    else:
        data["description"] = "Stories saved by %s on NewsBlur." % (user.username)
    data["lastBuildDate"] = datetime.datetime.utcnow()
    data["generator"] = "NewsBlur - %s" % settings.NEWSBLUR_URL
    data["docs"] = None
    data["author_name"] = user.username
    data["feed_url"] = "%s%s" % (
        settings.NEWSBLUR_URL,
        reverse(
            "starred-stories-rss-feed-tag",
            kwargs=dict(user_id=user_id, secret_token=secret_token, tag_slug=tag_slug),
        ),
    )
    rss = feedgenerator.Atom1Feed(**data)

    if tag_slug and tag_counts.is_highlights:
        starred_stories = (
            MStarredStory.objects(
                user_id=user.pk, highlights__exists=True, __raw__={"$where": "this.highlights.length > 0"}
            )
            .order_by("-starred_date")
            .limit(25)
        )
    elif not tag_slug or not tag_counts.tag:
        starred_stories = MStarredStory.objects(user_id=user.pk).order_by("-starred_date").limit(25)
    else:
        starred_stories = (
            MStarredStory.objects(user_id=user.pk, user_tags__contains=tag_counts.tag)
            .order_by("-starred_date")
            .limit(25)
        )

    starred_stories = Feed.format_stories(starred_stories)

    for starred_story in starred_stories:
        story_data = {
            "title": smart_str(starred_story["story_title"]),
            "link": starred_story["story_permalink"],
            "description": smart_str(starred_story["story_content"]),
            "author_name": starred_story["story_authors"],
            "categories": starred_story["story_tags"],
            "unique_id": starred_story["story_permalink"],
            "pubdate": starred_story["starred_date"],
        }
        rss.add_item(**story_data)

    logging.user(
        request,
        "~FBGenerating ~SB%s~SN's saved story RSS feed (%s, %s stories): ~FM%s"
        % (
            user.username,
            "Highlights"
            if tag_slug and tag_counts.is_highlights
            else (tag_counts.tag if tag_slug else "[All stories]"),
            tag_counts.count if tag_slug else starred_count,
            request.META.get("HTTP_USER_AGENT", "")[:24],
        ),
    )
    return HttpResponse(rss.writeString("utf-8"), content_type="application/rss+xml")


@ratelimit_by_url_user(minutes=1, requests=30)
def folder_rss_feed(request, user_id, secret_token, unread_filter, folder_slug):
    # Before the cache, since the cached feed links to itself with the owner's token
    user = get_private_feed_owner(user_id, secret_token)
    if not user:
        return HttpResponseForbidden()

    # Check cache first (60 second TTL)
    cache_key = f"folder_rss:{user_id}:{folder_slug}:{unread_filter}"
    cached_response = cache.get(cache_key)
    if cached_response:
        return HttpResponse(cached_response, content_type="application/rss+xml")

    domain = Site.objects.get_current().domain
    date_hack_2023 = datetime.datetime.now() > datetime.datetime(2023, 7, 1)
    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=user)
    feed_ids, folder_title = user_sub_folders.feed_ids_under_folder_slug(folder_slug)
    if not folder_title:
        raise Http404

    usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=feed_ids)
    if feed_ids and ((user.profile.is_archive and date_hack_2023) or (not date_hack_2023)):
        params = {
            "user_id": user.pk,
            "feed_ids": feed_ids,
            "offset": 0,
            "limit": 20,
            "order": "newest",
            "read_filter": "all",
            "cache_prefix": "RSS:",
        }
        story_hashes, unread_feed_story_hashes = UserSubscription.feed_stories(**params)
    else:
        story_hashes = []

    mstories = MStory.objects(story_hash__in=story_hashes).order_by("-story_date")
    stories = Feed.format_stories(FeedCredential.visible_stories(mstories, user))

    filtered_stories = []
    found_feed_ids = list(set([story["story_feed_id"] for story in stories]))
    trained_feed_ids = [sub.feed_id for sub in usersubs if sub.is_trained]
    found_trained_feed_ids = list(set(trained_feed_ids) & set(found_feed_ids))
    has_scoped = user.profile.is_archive and user.profile.has_scoped_classifiers
    if found_trained_feed_ids or has_scoped:
        if found_trained_feed_ids:
            classifier_feeds = list(
                MClassifierFeed.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids, social_user_id=0)
            )
            classifier_authors = list(
                MClassifierAuthor.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_titles = list(
                MClassifierTitle.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_tags = list(
                MClassifierTag.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_texts = list(
                MClassifierText.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_urls = list(
                MClassifierUrl.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
        else:
            classifier_feeds = []
            classifier_authors = []
            classifier_titles = []
            classifier_tags = []
            classifier_texts = []
            classifier_urls = []
    else:
        classifier_feeds = []
        classifier_authors = []
        classifier_titles = []
        classifier_tags = []
        classifier_texts = []
        classifier_urls = []

    # Load global/folder classifiers for Pro users
    folder_feed_ids = None
    if has_scoped:
        scoped = load_scoped_classifiers(user.pk)
        classifier_titles.extend(scoped["titles"])
        classifier_texts.extend(scoped["texts"])
        classifier_urls.extend(scoped["urls"])
        classifier_authors.extend(scoped["authors"])
        classifier_tags.extend(scoped["tags"])
        flat_folders = user_sub_folders.flatten_folders()
        folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}

    sort_classifiers_by_feed(
        user=user,
        feed_ids=found_feed_ids,
        classifier_feeds=classifier_feeds,
        classifier_authors=classifier_authors,
        classifier_titles=classifier_titles,
        classifier_tags=classifier_tags,
        classifier_texts=classifier_texts,
        classifier_urls=classifier_urls,
        folder_feed_ids=folder_feed_ids,
    )
    user_is_pro = user.profile.is_pro
    for story in stories:
        story["intelligence"] = {
            "feed": apply_classifier_feeds(classifier_feeds, story["story_feed_id"]),
            "author": apply_classifier_authors(classifier_authors, story, folder_feed_ids=folder_feed_ids),
            "author_regex": (
                apply_classifier_author_regex(classifier_authors, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "tags": apply_classifier_tags(classifier_tags, story, folder_feed_ids=folder_feed_ids),
            "title": apply_classifier_titles(classifier_titles, story, folder_feed_ids=folder_feed_ids),
            "title_regex": (
                apply_classifier_title_regex(classifier_titles, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "text": (
                apply_classifier_texts(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user.profile.premium_available_text_classifiers
                else 0
            ),
            "text_regex": (
                apply_classifier_text_regex(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro and user.profile.premium_available_text_classifiers
                else 0
            ),
            "url": apply_classifier_urls(
                classifier_urls,
                story,
                user_is_premium=user.profile.is_premium,
                folder_feed_ids=folder_feed_ids,
            ),
            "url_regex": (
                apply_classifier_url_regex(classifier_urls, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
        }
        story["score"] = UserSubscription.score_story(story["intelligence"])
        if unread_filter == "focus" and story["score"] >= 1:
            filtered_stories.append(story)
        elif unread_filter == "unread" and story["score"] >= 0:
            filtered_stories.append(story)

    stories = filtered_stories

    data = {}
    data["title"] = "%s from %s (%s sites)" % (folder_title, user.username, len(feed_ids))
    data["link"] = "https://%s%s" % (domain, reverse("folder", kwargs=dict(folder_name=folder_title)))
    data["description"] = "Unread stories in %s on NewsBlur. From %s's account and contains %s sites." % (
        folder_title,
        user.username,
        len(feed_ids),
    )
    data["lastBuildDate"] = datetime.datetime.utcnow()
    data["generator"] = "NewsBlur - %s" % settings.NEWSBLUR_URL
    data["docs"] = None
    data["author_name"] = user.username
    data["feed_url"] = "https://%s%s" % (
        domain,
        reverse(
            "folder-rss-feed",
            kwargs=dict(
                user_id=user_id,
                secret_token=secret_token,
                unread_filter=unread_filter,
                folder_slug=folder_slug,
            ),
        ),
    )
    rss = feedgenerator.Atom1Feed(**data)

    for story in stories:
        feed = Feed.get_by_id(story["story_feed_id"])
        feed_title = feed.feed_title if feed else ""
        try:
            usersub = UserSubscription.objects.get(user=user, feed=feed)
            if usersub.user_title:
                feed_title = usersub.user_title
        except UserSubscription.DoesNotExist:
            usersub = None

        story_content = """%s<br><br><img src="//%s/rss_feeds/icon/%s" width="16" height="16"> %s""" % (
            smart_str(story["story_content"]),
            Site.objects.get_current().domain,
            story["story_feed_id"],
            feed_title,
        )
        story_content = re.sub(r"[\x00-\x08\x0B-\x0C\x0E-\x1F]", "", story_content)
        story_title = "%s%s" % (("%s: " % feed_title) if feed_title else "", story["story_title"])
        internal_story_url = "https://%s/site/%s/%s/" % (
            domain,
            story["story_feed_id"],
            story["guid_hash"],
        )
        story_data = {
            "title": story_title,
            "link": story["story_permalink"] or internal_story_url,
            "description": story_content,
            "categories": story["story_tags"],
            "unique_id": internal_story_url,
            "pubdate": localtime_for_timezone(story["story_date"], user.profile.timezone),
        }
        if story["story_authors"]:
            story_data["author_name"] = story["story_authors"]
        rss.add_item(**story_data)

    # TODO: Remove below date hack to accomodate users who paid for premium but want folder rss
    if not user.profile.is_archive and date_hack_2023:
        story_data = {
            "title": "You must have a premium archive subscription on NewsBlur to have RSS feeds for folders.",
            "link": "https://%s/?next=premium" % domain,
            "description": "You must have a premium archive subscription on NewsBlur to have RSS feeds for folders.",
            "unique_id": "https://%s/premium_only" % domain,
            "pubdate": localtime_for_timezone(datetime.datetime.now(), user.profile.timezone),
        }
        rss.add_item(**story_data)

    logging.user(
        request,
        "~FBGenerating ~SB%s~SN's folder RSS feed (%s, %s stories): ~FM%s"
        % (user.username, folder_title, len(stories), request.META.get("HTTP_USER_AGENT", "")[:24]),
    )

    # Cache the RSS response for 60 seconds
    rss_content = rss.writeString("utf-8")
    cache.set(cache_key, rss_content, 60)
    return HttpResponse(rss_content, content_type="application/rss+xml")


@json.json_view
def load_read_stories(request):
    user = get_user(request)
    offset = int(request.GET.get("offset", 0))
    limit = max(int(request.GET.get("limit", 10)), 1)
    page = int(request.GET.get("page", 0))
    order = request.GET.get("order", "newest")
    date_filter_start = request.GET.get("date_filter_start")
    date_filter_end = request.GET.get("date_filter_end")
    # Sanitize date filters - JS sends "null" as a string
    if date_filter_start in ("null", "None", "", None):
        date_filter_start = None
    if date_filter_end in ("null", "None", "", None):
        date_filter_end = None
    # Date filtering is a Premium Archive feature
    if not user.profile.is_archive:
        date_filter_start = None
        date_filter_end = None
    query = request.GET.get("query", "").strip()
    now = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone)
    message = None
    if page:
        offset = limit * (page - 1)

    # Normalize date filters from user timezone to UTC
    date_filter_start_utc, date_filter_end_utc, date_filter_end_start_utc = normalize_date_filters(
        date_filter_start, date_filter_end, user.profile.timezone
    )

    if date_filter_start or date_filter_end:
        logging.user(
            request,
            "~FBDate filters for read stories: start=%s end=%s (UTC: start=%s end=%s)"
            % (date_filter_start, date_filter_end, date_filter_start_utc, date_filter_end_utc),
        )

    # Optional feed_id filtering
    feed_ids = request.GET.getlist("feed_id") or request.GET.getlist("feed_id[]")
    feed_ids = [int(f) for f in feed_ids if f]

    if query:
        if user.profile.is_premium:
            user_search = MUserSearch.get_user(user.pk)
            user_search.touch_search_date()
            # Search ES for matching stories across the user's subscribed feeds
            search_feed_ids = feed_ids
            if not search_feed_ids:
                usersubs = UserSubscription.objects.filter(user__pk=user.pk).only("feed")
                search_feed_ids = [sub.feed_id for sub in usersubs]
            search_stories = Feed.find_feed_stories(search_feed_ids, query, order=order, offset=0, limit=200)
            # Intersect search results with read story hashes
            read_story_hashes_set = set(
                RUserStory.get_read_stories(user.pk, offset=0, limit=1000, order=order)
            )
            stories = [s for s in search_stories if s["story_hash"] in read_story_hashes_set]
            stories = FeedCredential.visible_stories(stories, request.user)[offset : offset + limit]
            has_more = len(stories) >= limit
        else:
            stories = []
            has_more = False
            message = "You must be a premium subscriber to search."
    else:
        story_hashes = RUserStory.get_read_stories(
            user.pk,
            offset=offset,
            limit=limit,
            order=order,
            date_filter_start=date_filter_start_utc,
            date_filter_end=date_filter_end_utc,
        )
        has_more = len(story_hashes) >= limit
        # apps/reader/views.py: Never fall back to unscoped MSharedStory copies in Read Stories,
        # which could leak private users' shared stories; resolve MStory + public active Timeless only.
        mstories = (
            MStory.find_by_story_hashes(list(story_hashes), include_shared=False) if story_hashes else []
        )
        seen_read_hashes = set()
        unique_mstories = []
        for ms in FeedCredential.visible_stories(mstories, request.user):
            if ms.story_hash not in seen_read_hashes:
                seen_read_hashes.add(ms.story_hash)
                unique_mstories.append(ms)
        stories = Feed.format_stories(unique_mstories)
        stories = sorted(
            stories,
            key=lambda story: story_hashes.index(story["story_hash"]),
            reverse=bool(order == "oldest"),
        )
        # Apply feed_id filter if specified
        if feed_ids:
            stories = [s for s in stories if s["story_feed_id"] in feed_ids]

    stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(stories, user.pk, check_all=True)

    story_hashes = [story["story_hash"] for story in stories]
    story_feed_ids = list(set(s["story_feed_id"] for s in stories))
    usersub_ids = UserSubscription.objects.filter(user__pk=user.pk, feed__pk__in=story_feed_ids).values(
        "feed__pk"
    )
    usersub_ids = [us["feed__pk"] for us in usersub_ids]
    unsub_feed_ids = list(set(story_feed_ids).difference(set(usersub_ids)))
    unsub_feeds = Feed.objects.filter(pk__in=unsub_feed_ids)
    unsub_feeds = [feed.canonical(include_favicon=False) for feed in unsub_feeds]

    shared_stories = (
        MSharedStory.objects(user_id=user.pk, story_hash__in=story_hashes)
        .hint([("story_hash", 1)])
        .only("story_hash", "shared_date", "comments", "quote")
    )
    shared_stories = dict(
        [
            (
                story.story_hash,
                dict(shared_date=story.shared_date, comments=story.comments, quote=story.quote),
            )
            for story in shared_stories
        ]
    )
    starred_stories = MStarredStory.objects(user_id=user.pk, story_hash__in=story_hashes).hint(
        [("user_id", 1), ("story_hash", 1)]
    )
    starred_stories = dict([(story.story_hash, story) for story in starred_stories])

    nowtz = localtime_for_timezone(now, user.profile.timezone)
    for story in stories:
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, nowtz)
        story["long_parsed_date"] = format_story_link_date__long(story_date, nowtz)
        story["read_status"] = 1
        story["intelligence"] = {
            "feed": 1,
            "author": 0,
            "tags": 0,
            "title": 0,
            "title_regex": 0,
            "text": 0,
            "text_regex": 0,
            "url": 0,
            "url_regex": 0,
        }
        if story["story_hash"] in starred_stories:
            story["starred"] = True
            starred_story = Feed.format_story(starred_stories[story["story_hash"]])
            starred_date = localtime_for_timezone(starred_story["starred_date"], user.profile.timezone)
            story["starred_date"] = format_story_link_date__long(starred_date, now)
            story["starred_timestamp"] = int(starred_date.timestamp())
        if story["story_hash"] in shared_stories:
            story["shared"] = True
            story["shared_comments"] = strip_tags_preserve_blockquote(
                shared_stories[story["story_hash"]]["comments"]
            )
            story["shared_quote"] = extract_shared_quote(
                shared_stories[story["story_hash"]]["quote"],
                shared_stories[story["story_hash"]]["comments"],
            )

    # Hide Text patterns (apps/analyzer/hidden_text.py).
    HiddenTextFilters.for_user(user).apply_to_stories(stories)

    search_log = "~SN~FG(~SB%s~SN)" % query if query else ""
    logging.user(request, "~FCLoading read stories: ~SB%s stories %s" % (len(stories), search_log))

    return {
        "stories": stories,
        "user_profiles": user_profiles,
        "feeds": unsub_feeds,
        "message": message,
        "has_more": has_more,
    }


def prune_missing_river_story_hashes(user_id, story_hashes):
    if not story_hashes:
        return

    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = r.pipeline()
    unique_story_hashes = []
    seen_story_hashes = set()

    for story_hash in story_hashes:
        if isinstance(story_hash, bytes):
            story_hash = story_hash.decode()
        if story_hash in seen_story_hashes:
            continue
        seen_story_hashes.add(story_hash)
        unique_story_hashes.append(story_hash)

    for story_hash in unique_story_hashes:
        feed_id = story_hash.split(":", 1)[0]
        pipeline.srem(f"F:{feed_id}", story_hash)
        pipeline.zrem(f"zF:{feed_id}", story_hash)
        pipeline.zrem(f"zU:{user_id}:{feed_id}", story_hash)
        pipeline.zrem(f"uU:{user_id}:{feed_id}", story_hash)
        pipeline.zrem(f"uU:{user_id}", story_hash)

    pipeline.execute()


def load_existing_mstories(
    user_id, story_hashes, unread_feed_story_hashes, story_date_order, limit, fetch_more=None
):
    if not story_hashes:
        return story_hashes, unread_feed_story_hashes, []

    current_story_hashes = story_hashes
    current_unread_feed_story_hashes = unread_feed_story_hashes
    fetch_limit = min(len(current_story_hashes), limit)
    max_fetch_limit = max(limit * 32, 400)

    while True:
        candidate_hashes = current_story_hashes[:fetch_limit]
        mstories = list(MStory.objects(story_hash__in=candidate_hashes).order_by(story_date_order))
        found_story_hashes = {story.story_hash for story in mstories}
        missing_story_hashes = [
            story_hash for story_hash in candidate_hashes if story_hash not in found_story_hashes
        ]

        if missing_story_hashes:
            prune_missing_river_story_hashes(user_id, missing_story_hashes)

        if (
            len(mstories) >= limit
            or len(candidate_hashes) < fetch_limit
            or not fetch_more
            or fetch_limit >= max_fetch_limit
        ):
            return current_story_hashes, current_unread_feed_story_hashes, mstories

        next_fetch_limit = min(fetch_limit * 2, max_fetch_limit)
        if next_fetch_limit <= fetch_limit:
            return current_story_hashes, current_unread_feed_story_hashes, mstories

        current_story_hashes, current_unread_feed_story_hashes = fetch_more(next_fetch_limit)
        if len(current_story_hashes) <= fetch_limit:
            return current_story_hashes, current_unread_feed_story_hashes, mstories

        fetch_limit = min(next_fetch_limit, len(current_story_hashes))


@json.json_view
def load_river_stories__redis(request):
    # get_post is request.REQUEST, since this endpoint needs to handle either
    # GET or POST requests, since the parameters for this endpoint can be
    # very long, at which point the max size of a GET url request is exceeded.
    get_post = getattr(request, request.method)
    limit = max(int_or_default(get_post.get("limit", 12), 12), 1)
    start = time.time()
    user = get_user(request)
    message = None
    feed_ids = get_post.getlist("feeds") or get_post.getlist("feeds[]")
    feed_ids = int_feed_ids(feed_ids)
    if not feed_ids:
        feed_ids = get_post.getlist("f") or get_post.getlist("f[]")
        feed_ids = int_feed_ids(get_post.getlist("f"))
    story_hashes = get_post.getlist("h") or get_post.getlist("h[]")
    story_hashes = story_hashes[:100]
    requested_hashes = len(story_hashes)
    original_feed_ids = list(feed_ids)
    page = int_or_default(get_post.get("page", 1), 1)
    order = get_post.get("order", "newest")
    read_filter = get_post.get("read_filter", "unread")
    if page > MAX_STORY_PAGE and not story_hashes:
        logging.user(request, "~BR~FK~SBOver page 400 on river stories: %s" % page)
        raise Http404
    date_filter_start = get_post.get("date_filter_start")
    date_filter_end = get_post.get("date_filter_end")
    # Sanitize date filters - JS sends "null" as a string
    if date_filter_start in ("null", "None", "", None):
        date_filter_start = None
    if date_filter_end in ("null", "None", "", None):
        date_filter_end = None
    # Date filtering is a Premium Archive feature
    if not user.profile.is_archive:
        date_filter_start = None
        date_filter_end = None

    query = get_post.get("query", "").strip()
    (
        classifier_filter_type,
        classifier_filter_value,
        classifier_filter_scope,
    ) = normalize_classifier_filter_params(
        get_post.get("classifier_filter_type"),
        get_post.get("classifier_filter_value"),
        get_post.get("classifier_filter_scope"),
    )
    classifier_filter_source_story = (get_post.get("classifier_filter_source_story") or "").strip()
    # Folder/global scopes are a Premium Archive feature (mirrors classifier
    # scoping in apps/analyzer/models.py). Silently coerce anyone else.
    if classifier_filter_scope != "feed" and not (user.is_authenticated and user.profile.is_archive):
        classifier_filter_scope = "feed"
    include_hidden = is_true(get_post.get("include_hidden", False))
    include_feeds = is_true(get_post.get("include_feeds", False))
    # views.py: include_story_content=false returns stories without their content, like
    # load_single_feed's flag. The iOS score refresh after a classifier save
    # (clients/ios StoryScoreRefresher.swift) only needs each story's scores.
    include_story_content = is_true(get_post.get("include_story_content", True))
    on_dashboard = is_true(get_post.get("dashboard", False)) or is_true(get_post.get("on_dashboard", False))
    infrequent = is_true(get_post.get("infrequent", False))
    if infrequent:
        infrequent = get_post.get("infrequent")
    is_free_river_user = user.is_authenticated and not user.profile.is_premium
    requested_limit = limit

    def log_free_river_access(action, effective_limit):
        sample_feed_ids = original_feed_ids[:10]
        feed_sample = ",".join(str(feed_id) for feed_id in sample_feed_ids)
        if len(original_feed_ids) > len(sample_feed_ids):
            feed_sample = f"{feed_sample},...(+{len(original_feed_ids) - len(sample_feed_ids)})"
        logging.user(
            request,
            "~FRFree user river %s~SN: page=%s read_filter=%s order=%s requested_limit=%s effective_limit=%s "
            "feeds_requested=%s [%s] include_feeds=%s include_hidden=%s query=%s requested_hashes=%s "
            "on_dashboard=%s infrequent=%s date_start=%s date_end=%s"
            % (
                action,
                page,
                read_filter,
                order,
                requested_limit,
                effective_limit,
                len(original_feed_ids),
                feed_sample,
                include_feeds,
                include_hidden,
                bool(query),
                requested_hashes,
                on_dashboard,
                infrequent,
                date_filter_start or "-",
                date_filter_end or "-",
            ),
        )

    if is_free_river_user:
        message = "The full River of News is a premium feature."
        if page > 1:
            log_free_river_access("blocked", effective_limit=0)
            data = dict(
                code=0,
                message=message,
                stories=[],
                classifiers={},
                elapsed_time=round(float(time.time() - start), 2),
                user_search=None,
                user_profiles=[],
                has_more=False,
            )
            if include_feeds:
                data["feeds"] = []
            if not include_hidden:
                data["hidden_stories_removed"] = 0
            return data
        limit = min(limit, 3)
        log_free_river_access("limited", effective_limit=limit)

    # Log when read_filter is "all" to understand why ZUNIONSTORE uses zF: keys
    if read_filter == "all":
        logging.user(
            request,
            f"~FRload_river_stories read_filter=all (before adjust), page={page}, on_dashboard={on_dashboard}",
        )
    now = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone)
    usersubs = []
    code = 0 if is_free_river_user else 1
    user_search = None
    use_indexed_tag_filter = bool(
        classifier_filter_type == "tag"
        and classifier_filter_value
        and classifier_filter_scope in ("folder", "global")
        and user.is_authenticated
        and user.profile.is_archive
    )

    def include_indexed_tag_source_story(indexed_story_hashes, selected_feed_ids):
        story_hashes_with_source = list(indexed_story_hashes)
        if page != 1 or not classifier_filter_source_story:
            return story_hashes_with_source

        source_feed_id, _ = MStory.split_story_hash(classifier_filter_source_story)
        if source_feed_id is None or int(source_feed_id) not in set(selected_feed_ids):
            return story_hashes_with_source
        if classifier_filter_source_story not in story_hashes_with_source:
            story_hashes_with_source.append(classifier_filter_source_story)
        return story_hashes_with_source

    effective_limit = (
        limit * CLASSIFIER_FILTER_SCAN_MULTIPLIER
        if (classifier_filter_type and classifier_filter_value)
        else limit
    )
    offset = (page - 1) * effective_limit
    story_date_order = "%sstory_date" % ("" if order == "oldest" else "-")
    has_more = False

    # Android app duplicate request deduplication - only kicks in when concurrent requests detected
    # The Android app has a bug where it fires multiple identical requests simultaneously
    platform = extract_user_agent(request)
    is_android = platform in ["Androd", "androd"]
    deduper = None
    if is_android and not story_hashes and not query:
        feeds_hash = hashlib.md5(",".join(str(f) for f in sorted(feed_ids)).encode()).hexdigest()[:12]
        cache_key = (
            f"river:{user.pk}:{feeds_hash}:{page}:{order}:{read_filter}:{date_filter_start}:{date_filter_end}"
            f":{int(include_story_content)}"
        )
        deduper = RequestDeduplicator(request, cache_key)
        cached = deduper.check_for_duplicate()
        if cached is not None:
            return cached

    if infrequent:
        feed_ids = Feed.low_volume_feeds(feed_ids, stories_per_month=infrequent)

    if story_hashes:
        unread_feed_story_hashes = None
        read_filter = "all"
        mstories = FeedCredential.visible_stories(
            MStory.objects(story_hash__in=story_hashes).order_by(story_date_order), request.user
        )
        found_hashes = {s.story_hash for s in mstories}
        missing_hashes = [h for h in story_hashes if h not in found_hashes]
        if missing_hashes:
            # apps/reader/views.py: Resolve public active Timeless-only essays in explicit-hash
            # fetches (e.g. NEWSBLUR.assets.refresh_hidden_text()) without touching private rows.
            from apps.timeless.models import MTimelessStory

            timeless_stories = list(MTimelessStory.objects(story_hash__in=missing_hashes, is_active=True))
            if timeless_stories:
                mstories.extend(s.as_mstory() for s in timeless_stories)
                mstories.sort(
                    key=lambda s: s.story_date or datetime.datetime.min,
                    reverse=(order != "oldest"),
                )
        stories = Feed.format_stories(mstories)
    elif query:
        if user.profile.is_premium:
            user_search = MUserSearch.get_user(user.pk)
            user_search.touch_search_date()
            usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=feed_ids, read_filter="all")
            feed_ids = [sub.feed_id for sub in usersubs]
            feed_ids = Feed.exclude_briefing_feeds(feed_ids)
            if infrequent:
                feed_ids = Feed.low_volume_feeds(feed_ids, stories_per_month=infrequent)
            stories = Feed.find_feed_stories(feed_ids, query, order=order, offset=offset, limit=limit)
            has_more = len(stories) >= limit
            mstories = stories
            unread_feed_story_hashes = UserSubscription.story_hashes(
                user.pk,
                feed_ids=feed_ids,
                read_filter="unread",
                order=order,
                cutoff_date=user.profile.unread_cutoff,
                metrics_source="river_request",
            )
        else:
            stories = []
            mstories = []
            unread_feed_story_hashes = []
            message = "You must be a premium subscriber to search."
    else:
        # Only run feed aggregation if stories weren't already fetched via story_hashes or query
        date_filter_start_utc, date_filter_end_utc, date_filter_end_start_utc = normalize_date_filters(
            date_filter_start, date_filter_end, user.profile.timezone
        )

        # Auto-switch from unread to all if date filter extends beyond unread cutoff
        original_read_filter = read_filter
        read_filter = adjust_read_filter_for_date_range(
            read_filter, date_filter_start_utc, date_filter_end_start_utc, user.profile.unread_cutoff
        )

        # Log if read_filter changed after adjust
        if original_read_filter != read_filter:
            logging.user(
                request,
                f"~FRload_river_stories read_filter changed: {original_read_filter} -> {read_filter} (after adjust)",
            )

        if read_filter == "starred":
            indexed_tag_story_hashes = None
            if use_indexed_tag_filter:
                indexed_tag_story_hashes = SearchStory.query_tag(
                    feed_ids,
                    classifier_filter_value,
                    order=order,
                    offset=(page - 1) * limit,
                    limit=limit,
                )

            if indexed_tag_story_hashes is not None:
                story_hashes = include_indexed_tag_source_story(indexed_tag_story_hashes, feed_ids)
                mstories = MStarredStory.objects(
                    user_id=user.pk,
                    story_feed_id__in=feed_ids,
                    story_hash__in=story_hashes,
                )
                if date_filter_start_utc:
                    mstories = mstories.filter(story_date__gte=date_filter_start_utc)
                if date_filter_end_utc:
                    mstories = mstories.filter(story_date__lt=date_filter_end_utc)
                mstories = mstories.order_by(story_date_order)
                has_more = len(indexed_tag_story_hashes) >= limit
            else:
                mstories = MStarredStory.objects(user_id=user.pk, story_feed_id__in=feed_ids).order_by(
                    "%sstarred_date" % ("-" if order == "newest" else "")
                )[offset : offset + effective_limit]
                has_more = len(mstories) >= effective_limit
            stories = Feed.format_stories(mstories)
            unread_feed_story_hashes = None
        else:
            requested_feed_ids = list(feed_ids)
            if read_filter == "unread":
                cache_usersubs = UserSubscription.subs_for_feeds(
                    user.pk, feed_ids=requested_feed_ids, read_filter="all"
                )
                cache_feed_ids = [sub.feed_id for sub in cache_usersubs]
            else:
                cache_feed_ids = []
            usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=feed_ids, read_filter=read_filter)
            feed_ids = [sub.feed_id for sub in usersubs]
            if not cache_feed_ids:
                cache_feed_ids = [sub.feed_id for sub in usersubs]
            feed_ids = Feed.exclude_briefing_feeds(feed_ids)
            cache_feed_ids = Feed.exclude_briefing_feeds(cache_feed_ids)
            if infrequent:
                feed_ids = Feed.low_volume_feeds(feed_ids, stories_per_month=infrequent)
                cache_feed_ids = Feed.low_volume_feeds(cache_feed_ids, stories_per_month=infrequent)

            indexed_tag_story_hashes = None
            if use_indexed_tag_filter:
                indexed_tag_story_hashes = SearchStory.query_tag(
                    feed_ids,
                    classifier_filter_value,
                    order=order,
                    offset=(page - 1) * limit,
                    limit=limit,
                )

            if indexed_tag_story_hashes is not None:
                # Counted before the unread filter below, which can empty a full page.
                has_more = len(indexed_tag_story_hashes) >= limit
                story_hashes = include_indexed_tag_source_story(indexed_tag_story_hashes, feed_ids)
                unread_feed_story_hashes = UserSubscription.unread_story_hashes_for_story_hashes(
                    user.pk,
                    story_hashes,
                    usersubs=usersubs,
                    cutoff_date=user.profile.unread_cutoff,
                )
                if read_filter == "unread":
                    unread_story_hashes = set(unread_feed_story_hashes)
                    story_hashes = [
                        story_hash for story_hash in story_hashes if story_hash in unread_story_hashes
                    ]
                    unread_feed_story_hashes = story_hashes

                mstories = MStory.objects(story_hash__in=story_hashes, story_feed_id__in=feed_ids)
                if date_filter_start_utc:
                    mstories = mstories.filter(story_date__gte=date_filter_start_utc)
                if date_filter_end_utc:
                    mstories = mstories.filter(story_date__lt=date_filter_end_utc)
                mstories = mstories.order_by(story_date_order)
            elif feed_ids:
                # apps/reader/views.py: Scope Redis river pagination cache by active date range on
                # Dashboard so a date-filtered module cannot collide with an unfiltered module.
                dashboard_cache_prefix = "dashboard:" if on_dashboard else ""
                if on_dashboard and (date_filter_start or date_filter_end):
                    dashboard_cache_prefix = f"dashboard:{date_filter_start or ''}:{date_filter_end or ''}:"
                params = {
                    "user_id": user.pk,
                    "feed_ids": feed_ids,
                    "all_feed_ids": cache_feed_ids,
                    "offset": offset,
                    "limit": effective_limit,
                    "order": order,
                    "read_filter": read_filter,
                    "usersubs": usersubs,
                    "cutoff_date": user.profile.unread_cutoff,
                    "cache_prefix": dashboard_cache_prefix,
                    "date_filter_start": date_filter_start_utc,
                    "date_filter_end": date_filter_end_utc,
                    "use_lazy_merge": user.pk in RIVER_SLOWDOWN_USERS,
                    "metrics_source": "river_request",
                }
                story_hashes, unread_feed_story_hashes = UserSubscription.feed_stories(**params)
                has_more = len(story_hashes) >= effective_limit

                def fetch_more_story_hashes(fetch_limit):
                    refill_params = dict(params)
                    refill_params["limit"] = fetch_limit
                    return UserSubscription.feed_stories(**refill_params)

                story_hashes, unread_feed_story_hashes, mstories = load_existing_mstories(
                    user.pk,
                    story_hashes,
                    unread_feed_story_hashes,
                    story_date_order,
                    effective_limit,
                    fetch_more=fetch_more_story_hashes,
                )
            else:
                story_hashes = []
                unread_feed_story_hashes = []
                mstories = []

            stories = Feed.format_stories(mstories)

    # Free users cannot open page 2, and page 401 is a 404.
    if is_free_river_user or page >= MAX_STORY_PAGE:
        has_more = False
    if classifier_filter_type and classifier_filter_value:
        # has_more counts the stories before this filter, so a short or empty page can still say true.
        stories = filter_stories_by_classifier(stories, classifier_filter_type, classifier_filter_value)

    checkpoint1 = time.time()
    found_feed_ids = list(set([story["story_feed_id"] for story in stories]))
    stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(stories, user.pk)
    checkpoint2 = time.time()

    if not usersubs:
        usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=found_feed_ids, read_filter=read_filter)

    trained_feed_ids = [sub.feed_id for sub in usersubs if sub.is_trained]
    found_trained_feed_ids = list(set(trained_feed_ids) & set(found_feed_ids))

    # Find starred stories
    if found_feed_ids:
        # Only reuse mstories directly when we know it contains MStarredStory objects
        # (i.e., when read_filter is "starred" and we're not searching or fetching specific hashes)
        if read_filter == "starred" and not query and not requested_hashes:
            starred_stories = mstories
        else:
            story_hashes = [s["story_hash"] for s in stories]
            starred_stories = MStarredStory.objects(user_id=user.pk, story_hash__in=story_hashes)
        starred_stories = dict(
            [
                (
                    story.story_hash,
                    dict(
                        starred_date=story.starred_date,
                        user_tags=story.user_tags,
                        highlights=story.highlights,
                        user_notes=story.user_notes,
                    ),
                )
                for story in starred_stories
            ]
        )
    else:
        starred_stories = {}

    # Intelligence classifiers for all feeds involved
    has_scoped = user.profile.is_archive and user.profile.has_scoped_classifiers
    if found_trained_feed_ids or has_scoped:
        if found_trained_feed_ids:
            classifier_feeds = list(
                MClassifierFeed.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids, social_user_id=0)
            )
            classifier_authors = list(
                MClassifierAuthor.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_titles = list(
                MClassifierTitle.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_tags = list(
                MClassifierTag.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_texts = list(
                MClassifierText.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
            classifier_urls = list(
                MClassifierUrl.objects(user_id=user.pk, feed_id__in=found_trained_feed_ids)
            )
        else:
            classifier_feeds = []
            classifier_authors = []
            classifier_titles = []
            classifier_tags = []
            classifier_texts = []
            classifier_urls = []
    else:
        classifier_feeds = []
        classifier_authors = []
        classifier_titles = []
        classifier_tags = []
        classifier_texts = []
        classifier_urls = []

    # Load global/folder classifiers for Pro users
    folder_feed_ids = None
    if has_scoped:
        scoped = load_scoped_classifiers(user.pk)
        classifier_titles.extend(scoped["titles"])
        classifier_texts.extend(scoped["texts"])
        classifier_urls.extend(scoped["urls"])
        classifier_authors.extend(scoped["authors"])
        classifier_tags.extend(scoped["tags"])
        try:
            usf = UserSubscriptionFolders.objects.get(user=user)
            flat_folders = usf.flatten_folders()
            folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}
        except UserSubscriptionFolders.DoesNotExist:
            folder_feed_ids = {}

    hidden_text_filters = HiddenTextFilters.for_user(user)
    classifiers = sort_classifiers_by_feed(
        user=user,
        feed_ids=found_feed_ids,
        classifier_feeds=classifier_feeds,
        classifier_authors=classifier_authors,
        classifier_titles=classifier_titles,
        classifier_tags=classifier_tags,
        classifier_texts=classifier_texts,
        classifier_urls=classifier_urls,
        folder_feed_ids=folder_feed_ids,
        hidden_text_filters=hidden_text_filters,
    )
    checkpoint3 = time.time()

    # Just need to format stories
    nowtz = localtime_for_timezone(now, user.profile.timezone)

    # Check if user wants YouTube captions enabled
    user_preferences = json.decode(user.profile.preferences)
    youtube_captions_enabled = user_preferences.get("youtube_captions", False)

    user_is_pro = user.profile.is_pro

    # AI prompt classifiers (cached in Redis, async classification for uncached)
    prompt_data = get_prompt_scores_or_queue(
        user, stories, feed_ids=found_feed_ids, folder_feed_ids=folder_feed_ids
    )

    # Look up actual read status for starred stories from Redis
    if read_filter == "starred":
        r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_stories_key = "RS:%s" % user.pk
        story_hash_list = [s["story_hash"] for s in stories]
        if story_hash_list:
            pipeline = r2.pipeline()
            for sh in story_hash_list:
                pipeline.sismember(read_stories_key, sh)
            read_results = pipeline.execute()
            starred_read_hashes = {sh for sh, is_read in zip(story_hash_list, read_results) if is_read}
        else:
            starred_read_hashes = set()

    for story in stories:
        if read_filter == "starred":
            story["read_status"] = 1 if story["story_hash"] in starred_read_hashes else 0
        else:
            story["read_status"] = 0
        if read_filter == "all" or query:
            if unread_feed_story_hashes is not None and story["story_hash"] not in unread_feed_story_hashes:
                story["read_status"] = 1
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, nowtz)
        story["long_parsed_date"] = format_story_link_date__long(story_date, nowtz)
        if story["story_hash"] in starred_stories:
            story["starred"] = True
            starred_date = localtime_for_timezone(
                starred_stories[story["story_hash"]]["starred_date"], user.profile.timezone
            )
            story["starred_date"] = format_story_link_date__long(starred_date, now)
            story["starred_timestamp"] = int(starred_date.timestamp())
            story["user_tags"] = starred_stories[story["story_hash"]]["user_tags"]
            story["user_notes"] = starred_stories[story["story_hash"]]["user_notes"]
            story["highlights"] = starred_stories[story["story_hash"]]["highlights"]
        story["intelligence"] = {
            "feed": apply_classifier_feeds(classifier_feeds, story["story_feed_id"]),
            "author": apply_classifier_authors(classifier_authors, story, folder_feed_ids=folder_feed_ids),
            "author_regex": (
                apply_classifier_author_regex(classifier_authors, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "tags": apply_classifier_tags(classifier_tags, story, folder_feed_ids=folder_feed_ids),
            "title": apply_classifier_titles(classifier_titles, story, folder_feed_ids=folder_feed_ids),
            "title_regex": (
                apply_classifier_title_regex(classifier_titles, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "text": (
                apply_classifier_texts(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user.profile.premium_available_text_classifiers
                else 0
            ),
            "text_regex": (
                apply_classifier_text_regex(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro and user.profile.premium_available_text_classifiers
                else 0
            ),
            "url": apply_classifier_urls(
                classifier_urls,
                story,
                user_is_premium=user.profile.is_premium,
                folder_feed_ids=folder_feed_ids,
            ),
            "url_regex": (
                apply_classifier_url_regex(classifier_urls, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "prompt": prompt_data["scores"].get(story["story_hash"], 0),
        }
        story["prompt_classifiers"] = prompt_data["details"].get(story["story_hash"], [])
        story["score"] = UserSubscription.score_story(story["intelligence"])

        # Apply YouTube captions if user preference is enabled
        if youtube_captions_enabled and "story_content" in story and story["story_content"]:
            story["story_content"] = Feed.apply_youtube_captions(story["story_content"])

        # Hide Text patterns run after scoring, so text classifiers still read the whole
        # story (apps/analyzer/hidden_text.py).
        if include_story_content:
            hidden_text_filters.apply_to_stories([story])

    if include_feeds:
        feeds = Feed.objects.filter(pk__in=set([story["story_feed_id"] for story in stories]))
        feeds = [feed.canonical(include_favicon=False) for feed in feeds]

    if not include_hidden:
        hidden_stories_removed = 0
        new_stories = []
        for story in stories:
            if story["score"] >= 0:
                new_stories.append(story)
            else:
                hidden_stories_removed += 1
        stories = new_stories

    # Apply story clustering for authenticated users who have it enabled
    if request.user.is_authenticated:
        if user_preferences.get("story_clustering", True):
            from apps.statistics.models import MStatistics

            clustering_reads_disabled = MStatistics.get("clustering_reads_disabled")
            if not clustering_reads_disabled:
                from apps.clustering.models import apply_clustering_to_stories

                classifiers_context = {
                    "classifier_feeds": classifier_feeds,
                    "classifier_authors": classifier_authors,
                    "classifier_titles": classifier_titles,
                    "classifier_tags": classifier_tags,
                    "classifier_texts": classifier_texts,
                    "classifier_urls": classifier_urls,
                    "folder_feed_ids": folder_feed_ids,
                    "user_is_pro": user_is_pro,
                    "unread_feed_story_hashes": unread_feed_story_hashes,
                    "read_filter": read_filter,
                }
                include_expanded = user_preferences.get("cluster_preview_style") == "expanded"
                cluster_mode = user_preferences.get("cluster_mode", "related")
                stories = apply_clustering_to_stories(
                    stories,
                    user,
                    classifiers_context=classifiers_context,
                    include_expanded_data=include_expanded,
                    cluster_mode=cluster_mode,
                    hidden_text_filters=hidden_text_filters,
                )

    checkpoint4 = time.time()
    diff = time.time() - start
    timediff = round(float(diff), 2)
    phase_load_stories = checkpoint1 - start
    phase_shared = checkpoint2 - checkpoint1
    phase_classifiers = checkpoint3 - checkpoint2
    phase_finalize = checkpoint4 - checkpoint3
    if requested_hashes and story_hashes:
        logging.user(
            request,
            "~FB%sLoading ~FC%s~FB stories: %s%s"
            % (
                "~FBAuto-" if on_dashboard else "",
                requested_hashes,
                story_hashes[:3],
                f"...(+{len(story_hashes)-3})" if len(story_hashes) > 3 else "",
            ),
        )
    else:
        date_filter_str = ""
        if date_filter_start and date_filter_start != "all":
            date_filter_str = f", dates: {date_filter_start}"
            if date_filter_end and date_filter_end != "all":
                date_filter_str += f" to {date_filter_end}"
        elif date_filter_end and date_filter_end != "all":
            date_filter_str = f", dates: up to {date_filter_end}"

        logging.user(
            request,
            "~FY%sLoading ~FC%sriver stories~FY: ~SBp%s~SN (%s/%s "
            "stories, ~SN%s/%s/%s feeds, %s/%s%s)"
            % (
                "~FCAuto-" if on_dashboard else "",
                "~FB~SBinfrequent~SN~FC " if infrequent else "",
                page,
                len(stories),
                len(mstories),
                len(found_feed_ids),
                len(feed_ids),
                len(original_feed_ids),
                order,
                read_filter,
                date_filter_str,
            ),
        )

    metrics_read_filter = normalize_reader_metrics_read_filter(read_filter, query=bool(query))
    READER_LOAD_REQUESTS.labels(endpoint="river", read_filter=metrics_read_filter).inc()
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="river", phase="load_stories", read_filter=metrics_read_filter
    ).observe(phase_load_stories)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="river", phase="shared_profiles", read_filter=metrics_read_filter
    ).observe(phase_shared)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="river", phase="classifiers", read_filter=metrics_read_filter
    ).observe(phase_classifiers)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="river", phase="finalize", read_filter=metrics_read_filter
    ).observe(phase_finalize)
    READER_LOAD_PHASE_DURATION.labels(
        endpoint="river", phase="total", read_filter=metrics_read_filter
    ).observe(diff)
    if diff >= 0.25:
        READER_LOAD_SLOW_REQUESTS.labels(endpoint="river", read_filter=metrics_read_filter).inc()
        logging.info(
            "reader_load "
            f"endpoint=river read_filter={metrics_read_filter} page={page} "
            f"total_ms={int(diff * 1000)} "
            f"load_ms={int(phase_load_stories * 1000)} "
            f"shared_ms={int(phase_shared * 1000)} "
            f"classifiers_ms={int(phase_classifiers * 1000)} "
            f"finalize_ms={int(phase_finalize * 1000)} "
            f"feeds_requested={len(original_feed_ids)} feeds_found={len(found_feed_ids)}"
        )

    if not on_dashboard and not (requested_hashes and story_hashes):
        MAnalyticsLoader.add(page_load=diff)  # Only count full pages, not individual stories
        if hasattr(request, "start_time"):
            seconds = time.time() - request.start_time
            RStats.add("page_load", duration=seconds)

    if not include_story_content:
        # views.py drops content only now, after clustering has read it for member previews.
        for story in stories:
            story.pop("story_content", None)
            for member in story.get("cluster_stories", []):
                member.pop("story_content", None)

    data = dict(
        code=code,
        message=message,
        stories=stories,
        classifiers=classifiers,
        elapsed_time=timediff,
        user_search=user_search,
        user_profiles=user_profiles,
        has_more=has_more,
    )

    if include_feeds:
        data["feeds"] = feeds
    if not include_hidden:
        data["hidden_stories_removed"] = hidden_stories_removed

    # Cache result briefly for any waiting duplicate Android requests
    if deduper:
        deduper.cache_result(data)

    return data


@json.json_view
def load_river_stories_widget(request):
    logging.user(request, "Widget load")
    river_stories_data = json.decode(load_river_stories__redis(request).content)
    add_widget_thumbnails(request, river_stories_data["stories"])
    return river_stories_data


def add_widget_thumbnails(request, stories):
    timeout = 3
    start = time.time()

    def load_url(url):
        original_url = url
        url = urllib.parse.urljoin(settings.NEWSBLUR_URL, url)

        # Ensure URL is properly encoded for non-ASCII characters and spaces
        parsed = urllib.parse.urlsplit(url)
        needs_path_encoding = False
        needs_query_encoding = False

        if parsed.path:
            try:
                # Check if path can be encoded as ASCII
                parsed.path.encode("ascii")
                # Also check for spaces which are valid ASCII but invalid in URLs
                if " " in parsed.path:
                    needs_path_encoding = True
            except UnicodeEncodeError:
                needs_path_encoding = True

        if parsed.query:
            # Check for spaces in query string (e.g., malformed srcset URLs like "w=16 16w")
            if " " in parsed.query:
                needs_query_encoding = True

        if needs_path_encoding or needs_query_encoding:
            encoded_path = parsed.path
            encoded_query = parsed.query

            if needs_path_encoding:
                encoded_path = urllib.parse.quote(parsed.path, safe="/:@!$&'()*+,;=")

            if needs_query_encoding:
                # Encode spaces in query string
                encoded_query = parsed.query.replace(" ", "%20")

            url = urllib.parse.urlunsplit(
                (parsed.scheme, parsed.netloc, encoded_path, encoded_query, parsed.fragment)
            )

        scontext = ssl.SSLContext(ssl.PROTOCOL_TLS)
        scontext.verify_mode = ssl.VerifyMode.CERT_NONE
        conn = None
        try:
            conn = urllib.request.urlopen(url, context=scontext, timeout=timeout)
        except (urllib.error.URLError, socket.timeout, UnicodeEncodeError, http.client.InvalidURL):
            pass
        if not conn:
            # logging.user(request.user, '"%s" wasn\'t fetched, trying again: %s' % (url, e))
            url = url.replace("localhost", "haproxy")
            try:
                conn = urllib.request.urlopen(url, context=scontext, timeout=timeout)
            except (
                urllib.error.HTTPError,
                urllib.error.URLError,
                socket.timeout,
                http.client.InvalidURL,
            ) as e:
                logging.user(
                    request.user, '~FB"%s" ~FRnot fetched~FB in %ss: ~SB%s' % (url, (time.time() - start), e)
                )
                return None

        data = conn.read()
        if not url.startswith("data:"):
            data = base64.b64encode(data).decode("utf-8")
        logging.user(request.user, '~FB"%s" ~SBfetched~SN in ~SB%ss' % (url, (time.time() - start)))
        return dict(url=original_url, data=data)

    # Find the image thumbnails and download in parallel
    thumbnail_urls = []
    for story in stories:
        thumbnail_values = list(story["secure_image_thumbnails"].values())
        for thumbnail_value in thumbnail_values:
            if "data:" in thumbnail_value:
                continue
            thumbnail_urls.append(thumbnail_value)
            break

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as executor:
        pages = executor.map(load_url, thumbnail_urls)

    # Reassemble thumbnails back into stories
    thumbnail_data = dict()
    for page in pages:
        if not page:
            continue
        thumbnail_data[page["url"]] = page["data"]
    for story in stories:
        thumbnail_values = list(story["secure_image_thumbnails"].values())
        if thumbnail_values and thumbnail_values[0] in thumbnail_data:
            page_url = thumbnail_values[0]
            story["select_thumbnail_data"] = thumbnail_data[page_url]

    logging.user(request, ("Elapsed Time: %ss" % (time.time() - start)))


@json.json_view
def complete_river(request):
    user = get_user(request)
    feed_ids = request.POST.getlist("feeds") or request.POST.getlist("feeds[]")
    feed_ids = [int(feed_id) for feed_id in feed_ids if feed_id and feed_id.isnumeric()]
    page = int(request.POST.get("page", 1))
    read_filter = request.POST.get("read_filter", "unread")
    infrequent = is_true(request.POST.get("infrequent", False))
    if infrequent:
        infrequent = request.POST.get("infrequent")
    stories_truncated = 0

    usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=feed_ids, read_filter=read_filter)
    feed_ids = [sub.feed_id for sub in usersubs]
    # Apply infrequent filter to match load_river_stories() behavior
    if infrequent:
        feed_ids = Feed.low_volume_feeds(feed_ids, stories_per_month=infrequent)
    if feed_ids:
        stories_truncated = UserSubscription.truncate_river(
            user.pk, feed_ids, read_filter, cache_prefix="dashboard:"
        )

    if page >= 1:
        logging.user(
            request,
            "~FC~BBRiver complete on page ~SB%s~SN, truncating ~SB%s~SN stories from ~SB%s~SN feeds"
            % (page, stories_truncated, len(feed_ids)),
        )

    return dict(code=1, message="Truncated %s stories from %s" % (stories_truncated, len(feed_ids)))


@json.json_view
def unread_story_hashes(request):
    user = get_user(request)
    feed_ids = request.GET.getlist("feed_id") or request.GET.getlist("feed_id[]")
    feed_ids = [int(feed_id) for feed_id in feed_ids if feed_id]
    include_timestamps = is_true(request.GET.get("include_timestamps", False))
    order = request.GET.get("order", "newest")
    read_filter = request.GET.get("read_filter", "unread")

    story_hashes = UserSubscription.story_hashes(
        user.pk,
        feed_ids=feed_ids,
        order=order,
        read_filter=read_filter,
        include_timestamps=include_timestamps,
        group_by_feed=True,
        cutoff_date=user.profile.unread_cutoff,
    )

    logging.user(
        request,
        "~FYLoading ~FCunread story hashes~FY: ~SB%s feeds~SN (%s story hashes)"
        % (len(feed_ids), len(story_hashes)),
    )
    return dict(unread_feed_story_hashes=story_hashes)


@never_cache
@ajax_login_required
@require_GET
@json.json_view
def story_read_status(request):
    """Read back the originating view's state. Single-feed and Blurblog contexts use the all-stories list."""
    story_hash = request.GET.get("story_hash", "")
    if not MStory.RE_STORY_HASH.fullmatch(story_hash):
        raise Http404
    context = request.GET.get("read_context", "feed")
    if context == "explicit":
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read = r.sismember(f"RS:{request.user.pk}", story_hash)
    elif context == "feed":
        read = not UserSubscription.unread_story_hashes_for_story_hashes(request.user.pk, [story_hash])
    elif context == "single_feed":
        feed_id, _ = MStory.split_story_hash(story_hash)
        try:
            usersub = UserSubscription.objects.get(user=request.user, feed_id=feed_id)
        except UserSubscription.DoesNotExist:
            read = True
        else:
            read = story_hash not in single_feed_unread_hashes(request.user, usersub)
            if not read and not request.user.profile.is_archive:
                # views.py: load_single_feed always marks stories outside this account's unread window read.
                read = (
                    MStory.objects(story_hash=story_hash, story_date__lt=request.user.profile.unread_cutoff)
                    .only("id")
                    .first()
                    is not None
                )
    elif re.fullmatch(r"social:[1-9][0-9]{0,9}", context):
        social_user_id = int(context.split(":")[1])
        try:
            socialsub = MSocialSubscription.objects.get(
                user_id=request.user.pk, subscription_user_id=social_user_id
            )
        except MSocialSubscription.DoesNotExist:
            read = True
        else:
            profile = (
                MSocialProfile.objects(user_id=social_user_id).only("private", "follower_user_ids").first()
            )
            if not profile or (profile.private and not profile.is_followed_by_user(request.user.pk)):
                raise Http404
            share = (
                MSharedStory.objects(user_id=social_user_id, story_hash=story_hash).only("story_date").first()
            )
            if not share:
                raise Http404
            # rss_feeds/models.py supplies the current date for an undated share when formatting the story.
            story_date = (share.story_date or datetime.datetime.now()).replace(tzinfo=None)
            story = {"story_hash": story_hash, "story_date": story_date}
            read = not blurblog_unread_hashes(socialsub, [story], request.user.profile.unread_cutoff)
    else:
        raise Http404
    return dict(story_hash=story_hash, read_status=int(read))


@ajax_login_required
@json.json_view
def mark_all_as_read(request):
    code = 1
    try:
        days = int(request.POST.get("days", 0))
    except ValueError:
        return dict(code=-1, message="Days parameter must be an integer, not: %s" % request.POST.get("days"))
    read_date = datetime.datetime.utcnow() - datetime.timedelta(days=days)

    feeds = UserSubscription.objects.filter(user=request.user)

    infrequent = is_true(request.POST.get("infrequent", False))
    if infrequent:
        infrequent = request.POST.get("infrequent")
        feed_ids = Feed.low_volume_feeds([usersub.feed.pk for usersub in feeds], stories_per_month=infrequent)
        feeds = UserSubscription.objects.filter(user=request.user, feed_id__in=feed_ids)

    socialsubs = MSocialSubscription.objects.filter(user_id=request.user.pk)
    updated_feed_ids = []
    for subtype in [feeds, socialsubs]:
        for sub in subtype:
            if days == 0:
                sub.mark_feed_read(force=True)
            else:
                if sub.mark_read_date < read_date:
                    sub.needs_unread_recalc = True
                    sub.mark_read_date = read_date
                    sub.save()
                    if hasattr(sub, "feed_id"):
                        updated_feed_ids.append(sub.feed_id)

    # apps/reader/views.py: Mirror multi-day mark_all_as_read cutoffs into durable Timeless TLRS
    # read state (days == 0 already goes through sub.mark_feed_read above).
    if updated_feed_ids:
        try:
            from apps.timeless.models import persist_timeless_feed_cutoff_read

            persist_timeless_feed_cutoff_read(request.user.pk, updated_feed_ids, read_date)
        except Exception as exc:
            logging.debug(f" ***> Timeless mark_all_as_read sync failed (user={request.user.pk}): {exc}")

    # Clean up manual unread entries (uU keys) for archive users.
    # mark_stories_as_unread populates uU for stories beyond unread_cutoff,
    # but mark_all_as_read needs to clear those that fall before the new read_date.
    if request.user.profile.is_archive and updated_feed_ids:
        r_story = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read_date_ts = int(read_date.strftime("%s"))
        if infrequent:
            # Infrequent: read entries first, then remove from per-feed and all-feeds keys
            read_pipeline = r_story.pipeline()
            for feed_id in updated_feed_ids:
                read_pipeline.zrangebyscore(f"uU:{request.user.pk}:{feed_id}", 0, read_date_ts)
            results = read_pipeline.execute()
            old_hashes = [h for result in results if result for h in result]
            if old_hashes:
                write_pipeline = r_story.pipeline()
                for feed_id in updated_feed_ids:
                    write_pipeline.zremrangebyscore(f"uU:{request.user.pk}:{feed_id}", 0, read_date_ts)
                for h in old_hashes:
                    write_pipeline.zrem(f"uU:{request.user.pk}", h)
                write_pipeline.execute()
        else:
            # All feeds: blanket cleanup on all-feeds and per-feed keys
            pipeline_story = r_story.pipeline()
            pipeline_story.zremrangebyscore(f"uU:{request.user.pk}", 0, read_date_ts)
            for feed_id in updated_feed_ids:
                pipeline_story.zremrangebyscore(f"uU:{request.user.pk}:{feed_id}", 0, read_date_ts)
            pipeline_story.execute()

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    logging.user(
        request,
        "~FMMarking %s as read: ~SB%s days"
        % (
            ("all" if not infrequent else "infrequent stories"),
            days,
        ),
    )
    return dict(code=code)


@ajax_login_required
@json.json_view
def mark_story_as_read(request):
    story_ids = request.POST.getlist("story_id") or request.POST.getlist("story_id[]")
    try:
        feed_id = int(get_argument_or_404(request, "feed_id"))
    except ValueError:
        return dict(code=-1, errors=["You must pass a valid feed_id: %s" % request.POST.get("feed_id")])

    try:
        usersub = UserSubscription.objects.select_related("feed").get(user=request.user, feed=feed_id)
    except Feed.DoesNotExist:
        duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
        if duplicate_feed:
            feed_id = duplicate_feed[0].feed_id
            try:
                usersub = UserSubscription.objects.get(user=request.user, feed=duplicate_feed[0].feed)
            except Feed.DoesNotExist:
                return dict(code=-1, errors=["No feed exists for feed_id %d." % feed_id])
        else:
            return dict(code=-1, errors=["No feed exists for feed_id %d." % feed_id])
    except UserSubscription.DoesNotExist:
        usersub = None

    if usersub:
        data = usersub.mark_story_ids_as_read(story_ids, request=request)
    else:
        data = dict(code=-1, errors=["User is not subscribed to this feed."])

    return data


@ajax_login_required
@json.json_view
def mark_story_hashes_as_read(request):
    retrying_failed = is_true(request.POST.get("retrying_failed", False))
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    try:
        story_hashes = request.POST.getlist("story_hash") or request.POST.getlist("story_hash[]")
    except UnreadablePostError:
        return dict(code=-1, message=gettext("Missing `story_hash` list parameter."))

    # Filter out story hashes already marked as read to avoid redundant work.
    # Some clients (e.g. NetNewsWire) re-send all read hashes on every sync cycle.
    # Check both global (RS:{user_id}) and feed-specific (RS:{user_id}:{feed_id}) sets,
    # because trim_read_stories can remove from the feed-specific set when a story is
    # temporarily missing from the feed (e.g. unpublish/republish), creating an
    # inconsistency where the global set says "read" but the feed set doesn't.
    if story_hashes:
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        all_read_key = "RS:%s" % request.user.pk
        p = rsh.pipeline()
        for story_hash in story_hashes:
            feed_id = story_hash.split(":")[0]
            p.sismember(all_read_key, story_hash)
            p.sismember("RS:%s:%s" % (request.user.pk, feed_id), story_hash)
        results = p.execute()
        original_count = len(story_hashes)
        # Only skip if read in BOTH global and feed-specific sets
        story_hashes = [
            sh for i, sh in enumerate(story_hashes) if not (results[i * 2] and results[i * 2 + 1])
        ]
        skipped_count = original_count - len(story_hashes)
        if skipped_count > 0 and not story_hashes:
            logging.user(
                request,
                "~FYRead ~SB%s~SN already read stories, skipping" % skipped_count,
            )
            return dict(code=1, story_hashes=[], feed_ids=[], friend_user_ids=[])
        elif skipped_count > 0:
            logging.user(
                request,
                "~FYSkipped ~SB%s~SN/%s already read, processing %s new"
                % (skipped_count, original_count, len(story_hashes)),
            )

    # Handle read times for trending feeds feature
    read_times_raw = request.POST.get("read_times", "{}")
    try:
        read_times = json.decode(read_times_raw)
        for story_hash, seconds in read_times.items():
            try:
                seconds = int(seconds)
                if seconds >= RTrendingStory.MIN_READ_TIME_SECONDS:
                    RTrendingStory.add_read_time(story_hash, seconds, user_id=request.user.pk)
                    # Log read time with feed/story titles
                    try:
                        feed_id = int(story_hash.split(":")[0])
                        feed = Feed.objects.filter(pk=feed_id).only("feed_title").first()
                        story = MStory.objects.filter(story_hash=story_hash).only("story_title").first()
                        feed_title = (feed.feed_title[:20] if feed else "Unknown")[:20]
                        story_title = (story.story_title[:60] if story else "Unknown")[:60]
                        # Color based on read time: <30s yellow, <60s cyan, 60s+ green+bold
                        if seconds < 30:
                            time_color = "~FY"
                        elif seconds < 60:
                            time_color = "~FC"
                        else:
                            time_color = "~FG~SB"
                        logging.user(
                            request,
                            "~FMRead for ~SB%s%ss~SN~FM on ~SB%s~SN: %s"
                            % (time_color, seconds, feed_title, story_title),
                        )
                    except Exception:
                        pass
            except (ValueError, TypeError):
                pass
    except (json.JSONDecodeError, AttributeError):
        pass

    # Expand story_hashes with cluster members if cluster_mark_read is enabled
    cluster_hashes = []
    if request.user.profile.is_archive:
        user_prefs = json.decode(request.user.profile.preferences or "{}")
        if user_prefs.get("cluster_mark_read", False):
            from apps.statistics.models import MStatistics

            clustering_reads_disabled = MStatistics.get("clustering_reads_disabled")
            if not clustering_reads_disabled:
                from apps.clustering.models import get_cluster_for_story, get_cluster_members

                # Use the same cluster universe the user reads in the river.
                cluster_mode = user_prefs.get("cluster_mode", "related")
                seen = set(story_hashes)
                for story_hash in list(story_hashes):
                    cluster_id = get_cluster_for_story(story_hash, mode=cluster_mode)
                    if cluster_id:
                        for member_hash in get_cluster_members(cluster_id, mode=cluster_mode):
                            if member_hash not in seen:
                                cluster_hashes.append(member_hash)
                                seen.add(member_hash)
                if cluster_hashes:
                    story_hashes = list(seen)
                    logging.user(
                        request,
                        "~FBCluster mark read: added %s duplicate%s"
                        % (len(cluster_hashes), "s" if len(cluster_hashes) != 1 else ""),
                    )
                    # reader/views.py: Record cluster mark-read metrics for Grafana
                    from apps.statistics.rclustering_usage import RClusteringUsage

                    RClusteringUsage.record_mark_read(len(cluster_hashes))

    feed_ids, friend_ids = RUserStory.mark_story_hashes_read(
        request.user.pk, story_hashes, username=request.user.username
    )

    if request.user.profile.is_archive:
        RUserUnreadStory.mark_read(request.user.pk, story_hashes)

    if friend_ids:
        socialsubs = MSocialSubscription.objects.filter(
            user_id=request.user.pk, subscription_user_id__in=friend_ids
        )
        for socialsub in socialsubs:
            if not socialsub.needs_unread_recalc:
                socialsub.needs_unread_recalc = True
                socialsub.save()
            r.publish(request.user.username, "social:%s" % socialsub.subscription_user_id)

    # Also count on original subscription
    for feed_id in feed_ids:
        usersubs = UserSubscription.objects.filter(user=request.user.pk, feed=feed_id)
        if usersubs:
            usersub = usersubs[0]
            usersub.last_read_date = datetime.datetime.now()
            if not usersub.needs_unread_recalc:
                usersub.needs_unread_recalc = True
                usersub.save(update_fields=["needs_unread_recalc", "last_read_date"])
            else:
                usersub.save(update_fields=["last_read_date"])
            r.publish(request.user.username, "feed:%s" % feed_id)

    hash_count = len(story_hashes)
    # views.py: A reader rechecking now sees the committed marks and rebuilds any affected unread cache.
    if story_hashes:
        r.publish(request.user.username, "story:invalidate:" + ",".join(story_hashes))
    logging.user(
        request,
        "~FYRead %s %s: %s %s"
        % (
            hash_count,
            "story" if hash_count == 1 else "stories",
            story_hashes,
            "(retrying failed)" if retrying_failed else "",
        ),
    )

    return dict(code=1, story_hashes=story_hashes, feed_ids=feed_ids, friend_user_ids=friend_ids)


@ajax_login_required
@json.json_view
def mark_feed_stories_as_read(request):
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    feeds_stories = request.POST.get("feeds_stories", "{}")
    feeds_stories = json.decode(feeds_stories)
    data = {"code": -1, "message": gettext("Nothing was marked as read")}

    for feed_id, story_ids in list(feeds_stories.items()):
        try:
            feed_id = int(feed_id)
        except ValueError:
            continue
        try:
            usersub = UserSubscription.objects.select_related("feed").get(user=request.user, feed=feed_id)
            data = usersub.mark_story_ids_as_read(story_ids, request=request)
        except UserSubscription.DoesNotExist:
            return dict(code=-1, error="You are not subscribed to this feed_id: %d" % feed_id)
        except Feed.DoesNotExist:
            duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
            try:
                if not duplicate_feed:
                    raise Feed.DoesNotExist
                usersub = UserSubscription.objects.get(user=request.user, feed=duplicate_feed[0].feed)
                data = usersub.mark_story_ids_as_read(story_ids, request=request)
            except (UserSubscription.DoesNotExist, Feed.DoesNotExist):
                return dict(code=-1, error="No feed exists for feed_id: %d" % feed_id)

        r.publish(request.user.username, "feed:%s" % feed_id)

    return data


@ajax_login_required
@json.json_view
def mark_social_stories_as_read(request):
    code = 1
    errors = []
    data = {}
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    users_feeds_stories = request.POST.get("users_feeds_stories", "{}")
    users_feeds_stories = json.decode(users_feeds_stories)

    for social_user_id, feeds in list(users_feeds_stories.items()):
        for feed_id, story_ids in list(feeds.items()):
            feed_id = int(feed_id)
            try:
                socialsub = MSocialSubscription.objects.get(
                    user_id=request.user.pk, subscription_user_id=social_user_id
                )
                data = socialsub.mark_story_ids_as_read(story_ids, feed_id, request=request)
            except OperationError as e:
                code = -1
                errors.append("Already read story: %s" % e)
            except MSocialSubscription.DoesNotExist:
                MSocialSubscription.mark_unsub_story_ids_as_read(
                    request.user.pk, social_user_id, story_ids, feed_id, request=request
                )
            except Feed.DoesNotExist:
                duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
                if duplicate_feed:
                    try:
                        socialsub = MSocialSubscription.objects.get(
                            user_id=request.user.pk, subscription_user_id=social_user_id
                        )
                        data = socialsub.mark_story_ids_as_read(
                            story_ids, duplicate_feed[0].feed.pk, request=request
                        )
                    except (UserSubscription.DoesNotExist, Feed.DoesNotExist):
                        code = -1
                        errors.append("No feed exists for feed_id %d." % feed_id)
                else:
                    continue
            r.publish(request.user.username, "feed:%s" % feed_id)
        r.publish(request.user.username, "social:%s" % social_user_id)

    data.update(code=code, errors=errors)
    return data


@required_params("story_id", feed_id=int)
@ajax_login_required
@json.json_view
def mark_story_as_unread(request):
    story_id = request.POST.get("story_id", None)
    feed_id = int(request.POST.get("feed_id", 0))

    try:
        usersub = UserSubscription.objects.select_related("feed").get(user=request.user, feed=feed_id)
        feed = usersub.feed
    except UserSubscription.DoesNotExist:
        usersub = None
        feed = Feed.get_by_id(feed_id)

    if usersub and not usersub.needs_unread_recalc:
        usersub.needs_unread_recalc = True
        usersub.save(update_fields=["needs_unread_recalc"])

    data = dict(code=0, payload=dict(story_id=story_id))

    story, found_original = MStory.find_story(feed_id, story_id)

    if not story:
        logging.user(request, "~FY~SBUnread~SN story in feed: %s (NOT FOUND)" % (feed))
        return dict(code=-1, message=gettext("Story not found."))

    message = RUserStory.story_can_be_marked_unread_by_user(story, request.user)
    if message:
        data["code"] = -1
        data["message"] = message
        return data

    if usersub:
        data = usersub.invert_read_stories_after_unread_story(story, request)

    social_subs = MSocialSubscription.mark_dirty_sharing_story(
        user_id=request.user.pk, story_feed_id=feed_id, story_guid_hash=story.guid_hash
    )
    dirty_count = social_subs and social_subs.count()
    dirty_count = ("(%s social_subs)" % dirty_count) if dirty_count else ""
    RUserStory.mark_story_hash_unread(request.user, story_hash=story.story_hash)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "feed:%s" % feed_id)

    logging.user(request, "~FY~SBUnread~SN story in feed: %s %s" % (feed, dirty_count))

    return data


@ajax_login_required
@json.json_view
@required_params("story_hash")
def mark_story_hash_as_unread(request):
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    story_hashes = request.POST.getlist("story_hash") or request.POST.getlist("story_hash[]")
    is_list = len(story_hashes) > 1
    datas = []
    for story_hash in story_hashes:
        feed_id, _ = MStory.split_story_hash(story_hash)
        story, _ = MStory.find_story(feed_id, story_hash)
        if not story:
            data = dict(
                code=-1,
                message=gettext("That story has been removed from the feed, no need to mark it unread."),
                story_hash=story_hash,
            )
            if not is_list:
                return data
            else:
                datas.append(data)
        message = RUserStory.story_can_be_marked_unread_by_user(story, request.user)
        if message:
            data = dict(code=-1, message=message, story_hash=story_hash)
            if not is_list:
                return data
            else:
                datas.append(data)

        # Also count on original subscription
        usersubs = UserSubscription.objects.filter(user=request.user.pk, feed=feed_id)
        if usersubs:
            usersub = usersubs[0]
            if not usersub.needs_unread_recalc:
                usersub.needs_unread_recalc = True
                usersub.save(update_fields=["needs_unread_recalc"])
            data = usersub.invert_read_stories_after_unread_story(story, request)
            r.publish(request.user.username, "feed:%s" % feed_id)

        feed_id, friend_ids = RUserStory.mark_story_hash_unread(request.user, story_hash)

        if friend_ids:
            socialsubs = MSocialSubscription.objects.filter(
                user_id=request.user.pk, subscription_user_id__in=friend_ids
            )
            for socialsub in socialsubs:
                if not socialsub.needs_unread_recalc:
                    socialsub.needs_unread_recalc = True
                    socialsub.save()
                r.publish(request.user.username, "social:%s" % socialsub.subscription_user_id)

        logging.user(request, "~FYUnread story in feed/socialsubs: %s/%s" % (feed_id, friend_ids))

        data = dict(code=1, story_hash=story_hash, feed_id=feed_id, friend_user_ids=friend_ids)
        if not is_list:
            return data
        else:
            datas.append(data)

    return datas


@ajax_login_required
@json.json_view
def mark_stories_as_unread(request):
    try:
        days = int(request.POST.get("days", 0))
    except ValueError:
        return dict(code=-1, message=gettext("Days parameter must be an integer."))

    if days <= 0:
        return dict(code=-1, message=gettext("Days must be a positive integer."))

    profile = request.user.profile
    if profile.is_archive:
        max_days = 365
    elif profile.is_premium:
        max_days = settings.DAYS_OF_UNREAD
    else:
        max_days = settings.DAYS_OF_UNREAD_FREE

    if days > max_days:
        return dict(code=-1, message="Cannot mark more than %s days as unread on your plan." % max_days)

    feed_id = request.POST.get("feed_id", None)
    folder = request.POST.get("folder", None)

    is_async = False
    if feed_id:
        try:
            feed_id = int(feed_id)
        except ValueError:
            return dict(code=-1, message=gettext("Invalid feed_id."))
        feed_ids = [feed_id]
        total = UserSubscription.mark_stories_as_unread(request.user.pk, feed_ids, days)
        logging.user(request, "~FY~SBUnread~SN %s stories in feed %s (%s days)" % (total, feed_id, days))
    elif folder:
        try:
            usf = UserSubscriptionFolders.objects.get(user=request.user)
            flat_folders = usf.flatten_folders()
            feed_ids = flat_folders.get(folder, [])
        except UserSubscriptionFolders.DoesNotExist:
            feed_ids = []
        if not feed_ids:
            return dict(code=-1, message="No feeds found in folder '%s'." % folder)
        MarkStoriesAsUnread.delay(request.user.pk, feed_ids, days)
        is_async = True
        logging.user(
            request,
            "~FY~SBUnread~SN stories in folder %s (%s feeds, %s days)" % (folder, len(feed_ids), days),
        )
    else:
        feed_ids = list(UserSubscription.objects.filter(user=request.user).values_list("feed_id", flat=True))
        if not feed_ids:
            return dict(code=-1, message=gettext("No feeds found."))
        MarkStoriesAsUnread.delay(request.user.pk, feed_ids, days)
        is_async = True
        logging.user(request, "~FY~SBUnread~SN stories in all %s feeds (%s days)" % (len(feed_ids), days))

    return dict(code=1, **{"async": is_async})


@ajax_login_required
@json.json_view
def mark_feed_as_read(request):
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    feed_ids = request.POST.getlist("feed_id") or request.POST.getlist("feed_id[]")
    cutoff_timestamp = int(request.POST.get("cutoff_timestamp", 0))
    direction = request.POST.get("direction", "older")
    infrequent = is_true(request.POST.get("infrequent", False))
    if infrequent:
        infrequent = request.POST.get("infrequent")
    multiple = len(feed_ids) > 1
    code = 1
    errors = []
    cutoff_date = datetime.datetime.fromtimestamp(cutoff_timestamp) if cutoff_timestamp else None

    if infrequent:
        feed_ids = Feed.low_volume_feeds(feed_ids, stories_per_month=infrequent)
        feed_ids = [str(f) for f in feed_ids]  # This method expects strings

    if cutoff_date:
        logging.user(
            request,
            "~FMMark %s feeds read, %s - cutoff: %s/%s"
            % (len(feed_ids), direction, cutoff_timestamp, cutoff_date),
        )

    for feed_id in feed_ids:
        if "social:" in feed_id:
            user_id = int(feed_id.replace("social:", ""))
            try:
                sub = MSocialSubscription.objects.get(user_id=request.user.pk, subscription_user_id=user_id)
            except MSocialSubscription.DoesNotExist:
                logging.user(request, "~FRCouldn't find socialsub: %s" % user_id)
                continue
            if not multiple:
                sub_user = User.objects.get(pk=sub.subscription_user_id)
                logging.user(request, "~FMMarking social feed as read: ~SB%s" % (sub_user.username,))
        else:
            try:
                feed = Feed.objects.get(id=feed_id)
                sub = UserSubscription.objects.get(feed=feed, user=request.user)
                if not multiple:
                    logging.user(request, "~FMMarking feed as read: ~SB%s" % (feed,))
            except (Feed.DoesNotExist, UserSubscription.DoesNotExist) as e:
                errors.append("User not subscribed: %s" % e)
                continue
            except ValueError as e:
                errors.append("Invalid feed_id: %s" % e)
                continue

        if not sub:
            errors.append("User not subscribed: %s" % feed_id)
            continue

        try:
            if direction == "older":
                marked_read = sub.mark_feed_read(cutoff_date=cutoff_date, force=True)
            else:
                marked_read = sub.mark_newer_stories_read(cutoff_date=cutoff_date)
            if marked_read and not multiple:
                r.publish(request.user.username, "feed:%s" % feed_id)
        except IntegrityError as e:
            errors.append("Could not mark feed as read: %s" % e)
            code = -1

    if multiple:
        logging.user(request, "~FMMarking ~SB%s~SN feeds as read" % len(feed_ids))
        r.publish(request.user.username, "refresh:%s" % ",".join(feed_ids))

    if errors:
        logging.user(request, "~FMMarking read had errors: ~FR%s" % errors)

    return dict(code=code, errors=errors, cutoff_date=cutoff_date, direction=direction)


def _parse_user_info(user):
    return {
        "user_info": {
            "is_anonymous": json.encode(user.is_anonymous),
            "is_authenticated": json.encode(user.is_authenticated),
            "username": json.encode(user.username if user.is_authenticated else "Anonymous"),
        }
    }


@require_POST
@ajax_login_required
@json.json_view
def remove_feed_login(request):
    feed_id = request.POST.get("feed_id", "")
    try:
        if re.fullmatch(r"[1-9][0-9]{0,17}", feed_id) and feed_auth.remove_login(request.user, int(feed_id)):
            return dict(code=1)
    except redis.exceptions.LockError:
        return dict(code=-1, message=gettext("The feed is busy. Please try again."))
    return dict(code=-1, message=gettext("Could not remove the feed login."))


def _save_feed_login(user, feed_id, url, credentials):
    if not feed_auth.allowed(user):
        return dict(code=-1, message=gettext("Feed login requires Premium Archive or Premium Pro."))
    if not re.fullmatch(r"[1-9][0-9]{0,17}", feed_id):
        return dict(code=-1, message=gettext("Invalid feed ID"))
    existing = user.subscriptions.select_related("feed", "feedcredential").filter(feed_id=feed_id).first()
    if not existing:
        return dict(code=-1, message=gettext("You are not subscribed to this feed"))
    try:
        if any(banned_url in url for banned_url in BANNED_URLS):
            raise FeedAuthenticationRequired
        subscription, _ = feed_auth.subscribe(user, url, credentials, existing.active, existing=existing)
    except feed_auth.FeedFetchError:
        return dict(code=-1, message=gettext("Could not load this feed. Check the URL and try again."))
    except FeedAuthenticationRequired:
        return dict(code=-1, message=gettext("Check the feed URL and login details."))
    subscription.feed.setup_feed_for_premium_subscribers()
    if subscription.feed_id != existing.feed_id:
        existing.feed.count_subscribers()
        MUserSearch.schedule_index_feeds_for_search(subscription.feed_id, user.pk)
    return dict(code=1, new_feed_id=subscription.feed_id)


@sensitive_post_parameters()
@ajax_login_required
@json.json_view
@folder_path_errors
def add_url(request):
    code = 0
    url = request.POST.get("url", "")
    credentials = None
    if any(key.startswith("feed_auth_") for key in request.POST):
        credentials = {
            key: request.POST.get("feed_auth_" + key, "") for key in ("type", "username", "secret", "header")
        }
    if "feed_auth_feed_id" in request.POST:
        return _save_feed_login(request.user, request.POST["feed_auth_feed_id"], url, credentials)

    folder = request.POST.get("folder", "").replace("river:", "")
    new_folder = request.POST.get("new_folder", "").replace("river:", "")
    auto_active = is_true(request.POST.get("auto_active", 1))
    skip_fetch = is_true(request.POST.get("skip_fetch", False))
    feed = None
    folder_path = parse_folder_path(request, "folder_path")
    if folder_path is not None:
        subscription_folders, _ = UserSubscriptionFolders.objects.get_or_create(user=request.user)
        resolve_folder_path(json.decode(subscription_folders.folders or "[]"), folder_path)
        folder = folder_path

    if not url:
        code = -1
        message = "Enter in the website address or the feed URL."
    elif any([(banned_url in url) for banned_url in BANNED_URLS]):
        code = -1
        message = "The publisher of this website has banned NewsBlur."
    else:
        try:
            validate_public_url(url)
        except UnsafeUrlError:
            code = -1
            message = BLOCKED_PRIVATE_URL_MESSAGE

    if code == 0:
        from apps.analyzer import ai_credits
        from utils.twitter_fetcher import x_url_access_error, x_url_denial_reason

        x_error = x_url_access_error(request.user, url)
        if x_error:
            x_reason = x_url_denial_reason(request.user, url)
            payload = dict(code=-1, message=x_error, x_billing_reason=x_reason)
            if x_reason in ("billing_off", "limit"):
                # views.py: usage_credits_prices in credits (cents); the x_* prices in millicents
                # for app builds that count 1,000 credits to the cent (apps/analyzer/ai_credits.py).
                payload.update(
                    requires_usage_billing=True,
                    usage_credits_prices=ai_credits.prices(),
                    **ai_credits.legacy_x_prices(),
                )
            return payload

    if code == -1:
        return dict(code=code, message=message)

    if new_folder:
        usf, _ = UserSubscriptionFolders.objects.get_or_create(user=request.user)
        usf.add_folder(folder, new_folder)
        folder = folder + [new_folder] if isinstance(folder, list) else new_folder

    code, message, us = UserSubscription.add_subscription(
        user=request.user,
        feed_address=url,
        folder=folder,
        auto_active=auto_active,
        skip_fetch=skip_fetch,
        credentials=credentials,
    )
    if code == UserSubscription.FEED_AUTH_REQUIRED:
        secure = bool(feed_auth.feed_url(url))
        allowed = feed_auth.allowed(request.user)
        return dict(
            code=-1,
            message=message,
            requires_feed_auth=True,
            feed_auth_allowed=secure and allowed,
            feed_auth_upgrade=secure and not allowed,
        )
    feed = us and us.feed
    if feed:
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(request.user.username, "reload:%s" % feed.pk)
        MUserSearch.schedule_index_feeds_for_search(feed.pk, request.user.pk)

    if code == -1:
        from utils.twitter_fetcher import is_x_host, x_url_denial_reason

        if is_x_host(url):
            x_reason = x_url_denial_reason(request.user, url, refresh_profile=True)
            if x_reason:
                payload = dict(code=code, message=message, feed=feed, x_billing_reason=x_reason)
                if x_reason in ("billing_off", "limit"):
                    from apps.analyzer import ai_credits

                    payload.update(
                        requires_usage_billing=True,
                        usage_credits_prices=ai_credits.prices(),
                        **ai_credits.legacy_x_prices(),
                    )
                return payload

    return dict(code=code, message=message, feed=feed)


@ajax_login_required
@json.json_view
@folder_path_errors
def add_feeds(request):
    """Subscribe a discovery selection in one request, using already known feed IDs."""
    from django.http import HttpResponseNotAllowed

    from apps.reader.subscription_batch import add_feed_ids

    if request.method == "GET":
        return {"batch_add_supported": True, "max_feeds": 100}
    if request.method != "POST":
        return HttpResponseNotAllowed(["GET", "POST"])
    feed_ids = request.POST.getlist("feed_ids") or request.POST.getlist("feed_ids[]")
    if len(feed_ids) == 1 and feed_ids[0].startswith("["):
        try:
            feed_ids = json.decode(feed_ids[0])
        except (ValueError, TypeError):
            feed_ids = None
    if not isinstance(feed_ids, list) or not 1 <= len(feed_ids) <= 100:
        return {"code": -1, "message": "Provide between 1 and 100 feed IDs.", "results": []}
    if any(not isinstance(value, (str, int)) for value in feed_ids):
        return {"code": -1, "message": "Invalid feed IDs.", "results": []}
    return add_feed_ids(
        request.user,
        feed_ids,
        folder_path=parse_folder_path(request, "folder_path"),
        folder=request.POST.get("folder", "").replace("river:", ""),
        new_folder=request.POST.get("new_folder", "").strip(),
        auto_active=is_true(request.POST.get("auto_active", 1)),
        banned_urls=BANNED_URLS,
    )


@ajax_login_required
@json.json_view
@folder_path_errors
def add_folder(request):
    folder = request.POST["folder"].replace("river:", "")
    parent_folder = request.POST.get("parent_folder", "").replace("river:", "")
    parent_path = parse_folder_path(request, "parent_folder_path")
    if parent_path is not None:
        parent_folder = parent_path
    folders = None
    logging.user(request, "~FRAdding Folder: ~SB%s (in %s)" % (folder, parent_folder))

    if folder:
        code = 1
        message = ""
        user_sub_folders_object, _ = UserSubscriptionFolders.objects.get_or_create(user=request.user)
        user_sub_folders_object.add_folder(parent_folder, folder)
        folders = json.decode(user_sub_folders_object.folders)
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(request.user.username, "reload:feeds")
    else:
        code = -1
        message = "Gotta write in a folder name."

    return dict(code=code, message=message, folders=folders)


@ajax_login_required
@json.json_view
@folder_path_errors
def delete_feed(request):
    feed_id = int(request.POST["feed_id"])
    in_folder = request.POST.get("in_folder", "").replace("river:", "")
    if not in_folder or in_folder == " ":
        in_folder = ""

    folder_path = parse_folder_path(request, "folder_path")
    if folder_path is not None:
        in_folder = folder_path

    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders.delete_feed(feed_id, in_folder)

    feed = Feed.objects.filter(pk=feed_id)
    if feed:
        feed[0].count_subscribers()

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    return dict(code=1, message="Removed %s from '%s'." % (feed, in_folder))


@ajax_login_required
@json.json_view
def delete_feed_by_url(request):
    message = ""
    code = 0
    url = request.POST["url"]
    in_folder = request.POST.get("in_folder", "").replace("river:", "")
    if in_folder == " ":
        in_folder = ""

    logging.user(request.user, "~FBFinding feed (delete_feed_by_url): %s" % url)
    feed = Feed.get_feed_from_url(url, create=False)
    if feed:
        user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
        user_sub_folders.delete_feed(feed.pk, in_folder)
        code = 1
        feed = Feed.objects.filter(pk=feed.pk)
        if feed:
            feed[0].count_subscribers()
    else:
        code = -1
        message = "URL not found."

    return dict(code=code, message=message)


@ajax_login_required
@json.json_view
@folder_path_errors
def delete_folder(request):
    folder_to_delete = request.POST.get("folder_name") or request.POST.get("folder_to_delete")
    in_folder = request.POST.get("in_folder", None)
    folder_path = parse_folder_path(request, "folder_path")
    if folder_path is not None:
        if not folder_path:
            raise InvalidFolderPath("Choose a folder, not Top Level.")
        folder_to_delete = folder_path[-1]
        in_folder = folder_path[:-1]
        folder_tree = UserSubscriptionFolders.objects.get(user=request.user)
        resolve_folder_path(json.decode(folder_tree.folders), folder_path)
    feed_ids_in_folder = request.POST.getlist("feed_id") or request.POST.getlist("feed_id[]")
    feed_ids_in_folder = [int(f) for f in feed_ids_in_folder if f]

    request.user.profile.send_opml_export_email(
        reason=gettext_lazy(
            "You have deleted an entire folder of feeds, so here's a backup of all of your subscriptions just in case."
        )
    )

    # Works piss poor with duplicate folder titles, if they are both in the same folder.
    # Deletes all, but only in the same folder parent. But nobody should be doing that, right?
    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders.delete_folder(folder_to_delete, in_folder, feed_ids_in_folder)
    folders = json.decode(user_sub_folders.folders)

    # Clean up folder icon when folder is deleted
    MFolderIcon.delete_folder_icon(
        request.user.pk, " - ".join(folder_path) if folder_path else folder_to_delete
    )

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    return dict(code=1, folders=folders)


@required_params("feeds_by_folder")
@ajax_login_required
@json.json_view
def delete_feeds_by_folder(request):
    feeds_by_folder = json.decode(request.POST["feeds_by_folder"])

    request.user.profile.send_opml_export_email(
        reason=gettext_lazy(
            "You have deleted a number of feeds at once, so here's a backup of all of your subscriptions just in case."
        )
    )

    # Works piss poor with duplicate folder titles, if they are both in the same folder.
    # Deletes all, but only in the same folder parent. But nobody should be doing that, right?
    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders.delete_feeds_by_folder(feeds_by_folder)
    folders = json.decode(user_sub_folders.folders)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    return dict(code=1, folders=folders)


@ajax_login_required
@json.json_view
def rename_feed(request):
    feed_id = request.POST.get("feed_id")
    feed_title = request.POST.get("feed_title")
    if not feed_id or not feed_title:
        return dict(code=-1, message=gettext("Missing feed_id or feed_title"))

    feed = get_object_or_404(Feed, pk=int(feed_id))
    try:
        user_sub = UserSubscription.objects.get(user=request.user, feed=feed)
    except UserSubscription.DoesNotExist:
        return dict(code=-1, message=f"You are not subscribed to {feed.feed_title}")

    logging.user(request, "~FRRenaming feed '~SB%s~SN' to: ~SB%s" % (feed.feed_title, feed_title))

    user_sub.user_title = feed_title
    user_sub.save()

    return dict(code=1)


def _find_full_folder_path(flat_folders, folder_leaf_name, parent_leaf_name):
    """Find the full flattened path for a folder given its leaf name and immediate parent name.

    flat_folders is the dict from UserSubscriptionFolders.flatten_folders(), where keys are
    full paths like "Parent - Child - Grandchild". parent_leaf_name is the immediate parent's
    leaf name (empty string for top-level folders).
    """
    if isinstance(parent_leaf_name, list):
        candidate = " - ".join(parent_leaf_name + [folder_leaf_name])
        return candidate if candidate in flat_folders else None

    for path in flat_folders:
        parts = path.split(" - ")
        if parts[-1] != folder_leaf_name:
            continue
        if not parent_leaf_name:
            if len(parts) == 1:
                return path
        elif len(parts) >= 2 and parts[-2] == parent_leaf_name:
            return path
    return None


def _update_classifiers_for_folder_path_change(user_id, old_path, new_path):
    with classifier_write_lock(user_id):
        for model in [*SCOPED_CLASSIFIER_CLASSES, MClassifierHiddenText, MClassifierPrompt]:
            field = "folder_id" if model is MClassifierPrompt else "folder_name"
            lookup = {"user_id": user_id, field + "__startswith": old_path}
            if model is not MClassifierPrompt:
                lookup["scope"] = "folder"
            rules = model.objects(**lookup).read_preference(ReadPreference.PRIMARY)
            for rule in list(rules):
                folder = getattr(rule, field)
                if folder == old_path or folder.startswith(old_path + " - "):
                    move_classifier(rule, field, new_path + folder[len(old_path) :])


@ajax_login_required
@json.json_view
@folder_path_errors
def rename_folder(request):
    folder_to_rename = request.POST.get("folder_name") or request.POST.get("folder_to_rename")
    new_folder_name = request.POST["new_folder_name"]
    in_folder = request.POST.get("in_folder", "").replace("river:", "")
    if "Top Level" in in_folder:
        in_folder = ""
    folder_path = parse_folder_path(request, "folder_path")
    if folder_path is not None:
        if not folder_path:
            raise InvalidFolderPath("Choose a folder, not Top Level.")
        folder_to_rename = folder_path[-1]
        in_folder = folder_path[:-1]
        folder_tree = UserSubscriptionFolders.objects.get(user=request.user)
        resolve_folder_path(json.decode(folder_tree.folders), folder_path)
    code = 0

    # Works piss poor with duplicate folder titles, if they are both in the same folder.
    # renames all, but only in the same folder parent. But nobody should be doing that, right?
    if folder_to_rename and new_folder_name:
        user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
        # Find the full flattened path before renaming so we can update classifiers
        old_flat = user_sub_folders.flatten_folders()
        old_path = _find_full_folder_path(old_flat, folder_to_rename, in_folder)

        user_sub_folders.rename_folder(folder_to_rename, new_folder_name, in_folder)
        # Update folder icon when folder is renamed
        icon_old_name = " - ".join(folder_path) if folder_path else folder_to_rename
        icon_new_name = " - ".join(folder_path[:-1] + [new_folder_name]) if folder_path else new_folder_name
        MFolderIcon.rename_folder_icon(request.user.pk, icon_old_name, icon_new_name)
        # Update folder-scoped classifiers using full flattened paths
        if old_path:
            parts = list(folder_path) if folder_path else old_path.split(" - ")
            parts[-1] = new_folder_name
            new_path = " - ".join(parts)
            _update_classifiers_for_folder_path_change(request.user.pk, old_path, new_path)
        code = 1
    else:
        code = -1

    return dict(code=code)


@ajax_login_required
@json.json_view
@folder_path_errors
def move_feed_to_folders(request):
    feed_id = int(request.POST["feed_id"])
    in_folders = request.POST.getlist("in_folders", "") or request.POST.getlist("in_folders[]", "")
    to_folders = request.POST.getlist("to_folders", "") or request.POST.getlist("to_folders[]", "")

    in_paths = parse_folder_paths(request, "in_folder_paths")
    to_paths = parse_folder_paths(request, "to_folder_paths")
    if in_paths is not None or to_paths is not None:
        if in_paths is None or to_paths is None:
            raise InvalidFolderPath("Supply both source and destination folder paths.")
        in_folders, to_folders = in_paths, to_paths

    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders = user_sub_folders.move_feed_to_folders(
        feed_id, in_folders=in_folders, to_folders=to_folders
    )

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    return dict(code=1, folders=json.decode(user_sub_folders.folders))


@ajax_login_required
@json.json_view
def move_feed_to_folder(request):
    feed_id = int(request.POST["feed_id"])
    in_folder = request.POST.get("in_folder", "")
    to_folder = request.POST.get("to_folder", "")

    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders = user_sub_folders.move_feed_to_folder(feed_id, in_folder=in_folder, to_folder=to_folder)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    return dict(code=1, folders=json.decode(user_sub_folders.folders))


@ajax_login_required
@json.json_view
def move_folder_to_folder(request):
    folder_name = request.POST.get("folder_name", "")
    with transaction.atomic():
        user_sub_folders = get_object_or_404(
            UserSubscriptionFolders.objects.select_for_update(), user=request.user
        )
        try:
            in_folder = parse_folder_path(request, "in_folder_path")
            to_folder = parse_folder_path(request, "to_folder_path")
            moved = user_sub_folders.move_folder_to_folder(
                folder_name,
                in_folder=in_folder if in_folder is not None else request.POST.get("in_folder", ""),
                to_folder=to_folder if to_folder is not None else request.POST.get("to_folder", ""),
            )
        except InvalidFolderPath as exc:
            return dict(code=-1, message=str(exc), folders=json.decode(user_sub_folders.folders))

        response = dict(code=1, folders=json.decode(user_sub_folders.folders))
        if moved:
            old_path, new_path = moved
            try:
                _update_classifiers_for_folder_path_change(
                    request.user.pk, " - ".join(old_path), " - ".join(new_path)
                )
            except (OperationError, PyMongoError):
                response["message"] = gettext(
                    "Folder moved, but some training rules may still use its old location."
                )
                logging.getlogger().exception(
                    "Could not move folder classifiers for user %s", request.user.pk
                )

    if moved:
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(request.user.username, "reload:feeds")

    return response


@required_params("feeds_by_folder", "to_folder")
@ajax_login_required
@json.json_view
def move_feeds_by_folder_to_folder(request):
    feeds_by_folder = json.decode(request.POST["feeds_by_folder"])
    to_folder = request.POST["to_folder"]
    new_folder = request.POST.get("new_folder", None)

    request.user.profile.send_opml_export_email(
        reason=gettext_lazy(
            "You have moved a number of feeds at once, so here's a backup of all of your subscriptions just in case."
        )
    )

    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)

    if new_folder:
        user_sub_folders.add_folder(to_folder, new_folder)
        to_folder = new_folder

    user_sub_folders = user_sub_folders.move_feeds_by_folder_to_folder(feeds_by_folder, to_folder)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    return dict(code=1, folders=json.decode(user_sub_folders.folders))


ICON_TYPES = {"upload", "preset", "emoji", "none"}
ICON_SETS = {"lucide", "heroicons-solid"}
ICON_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ICON_NAME_RE = re.compile(r"^[a-z0-9-]+$")
MAX_ICON_DATA_LENGTH = 120000
MAX_EMOJI_LENGTH = 16
MAX_ICON_UPLOAD_BYTES = 5 * 1024 * 1024
ICON_UPLOAD_FORMATS = {"PNG", "JPEG", "GIF", "WEBP"}


def _clean_icon_payload(icon_type, icon_data, icon_color, icon_set):
    icon_type = (icon_type or "none").strip()
    icon_color = icon_color.strip() if icon_color else None
    icon_set = icon_set.strip() if icon_set else None

    if icon_type not in ICON_TYPES:
        return None, "Invalid icon type"

    if icon_color and not ICON_COLOR_RE.match(icon_color):
        return None, "Invalid icon color"

    if icon_type == "none":
        payload = {"icon_type": "none", "icon_data": None, "icon_color": None, "icon_set": None}
        return payload, None

    if icon_type == "preset":
        if not icon_data:
            return None, "Icon name required"
        if not ICON_NAME_RE.match(icon_data):
            return None, "Invalid icon name"
        icon_set = icon_set or "lucide"
        if icon_set not in ICON_SETS:
            return None, "Invalid icon set"
        payload = {
            "icon_type": icon_type,
            "icon_data": icon_data,
            "icon_color": icon_color,
            "icon_set": icon_set,
        }
        return payload, None

    if icon_type == "emoji":
        if not icon_data:
            return None, "Emoji required"
        if len(icon_data) > MAX_EMOJI_LENGTH:
            return None, "Emoji is too long"
        payload = {"icon_type": icon_type, "icon_data": icon_data, "icon_color": None, "icon_set": None}
        return payload, None

    if icon_type == "upload":
        if not icon_data:
            return None, "Icon data required"
        if len(icon_data) > MAX_ICON_DATA_LENGTH:
            return None, "Icon data is too large"
        payload = {"icon_type": icon_type, "icon_data": icon_data, "icon_color": None, "icon_set": None}
        return payload, None

    return None, "Invalid icon type"


def _process_icon_upload(photo):
    from io import BytesIO

    from PIL import Image

    if photo.size > MAX_ICON_UPLOAD_BYTES:
        return None, "Image must be smaller than 5MB"

    photo_body = photo.read()
    if len(photo_body) > MAX_ICON_UPLOAD_BYTES:
        return None, "Image must be smaller than 5MB"

    try:
        image_file = BytesIO(photo_body)
        image = Image.open(image_file)
        image.verify()
        image_file.seek(0)
        image = Image.open(image_file)
    except Exception:
        return None, "Invalid image file"

    if image.format not in ICON_UPLOAD_FORMATS:
        return None, "Invalid image format"

    if image.mode not in ("RGBA", "RGB"):
        image = image.convert("RGBA")

    image.thumbnail((128, 128), Image.LANCZOS)

    canvas = Image.new("RGBA", (128, 128), (255, 255, 255, 0))
    offset = ((128 - image.width) // 2, (128 - image.height) // 2)
    canvas.paste(image, offset)

    buffer = BytesIO()
    canvas.save(buffer, format="PNG")
    icon_data = base64.b64encode(buffer.getvalue()).decode("utf-8")
    return icon_data, None


@ajax_login_required
@json.json_view
def save_folder_icon(request):
    """Save a folder icon (upload, preset, emoji, or remove)"""
    folder_title = request.POST.get("folder_title", "").replace("river:", "")
    icon_type = request.POST.get("icon_type", "none")  # upload, preset, emoji, none
    icon_data = request.POST.get("icon_data")  # base64, icon name, or emoji
    icon_color = request.POST.get("icon_color")  # hex color
    icon_set = request.POST.get("icon_set", "lucide")  # lucide, heroicons-solid

    if not folder_title:
        return {"code": -1, "message": gettext("Folder title required")}

    icon_payload, error_message = _clean_icon_payload(icon_type, icon_data, icon_color, icon_set)
    if error_message:
        return {"code": -1, "message": error_message}

    icon_type = icon_payload["icon_type"]
    icon_data = icon_payload["icon_data"]
    icon_color = icon_payload["icon_color"]
    icon_set = icon_payload["icon_set"]

    if icon_type == "none":
        MFolderIcon.delete_folder_icon(request.user.pk, folder_title)
        logging.user(request, "~FRRemoving folder icon: ~SB%s" % folder_title)
    else:
        MFolderIcon.save_folder_icon(
            request.user.pk,
            folder_title,
            icon_type,
            icon_data,
            icon_color,
            icon_set,
        )
        logging.user(request, "~FBSaving folder icon: ~SB%s (%s)" % (folder_title, icon_type))

    folder_icons = MFolderIcon.get_folder_icons_for_user(request.user.pk)
    return {
        "code": 1,
        "folder_icons": {fi.folder_title: fi.to_json() for fi in folder_icons},
    }


@ajax_login_required
@json.json_view
def upload_folder_icon(request):
    """Handle file upload for custom folder icons"""
    folder_title = request.POST.get("folder_title", "").replace("river:", "")
    photo = request.FILES.get("photo")

    if not folder_title or not photo:
        return {"code": -1, "message": gettext("Folder title and photo required")}

    try:
        icon_data, error_message = _process_icon_upload(photo)
        if error_message:
            return {"code": -1, "message": error_message}

        MFolderIcon.save_folder_icon(
            request.user.pk,
            folder_title,
            icon_type="upload",
            icon_data=icon_data,
            icon_color=None,
        )

        logging.user(request, "~FC~BM~SBUploading folder icon: %s" % folder_title)

        folder_icons = MFolderIcon.get_folder_icons_for_user(request.user.pk)
        return {
            "code": 1,
            "icon_data": icon_data,
            "folder_icons": {fi.folder_title: fi.to_json() for fi in folder_icons},
        }
    except Exception as e:
        logging.user(request, "~FRFolder icon upload error: %s" % e)
        return {"code": -1, "message": gettext("Invalid image file")}


@ajax_login_required
@json.json_view
def save_feed_icon(request):
    """Save a custom feed icon (upload, preset, emoji, or remove)"""
    feed_id = request.POST.get("feed_id")
    icon_type = request.POST.get("icon_type", "none")  # upload, preset, emoji, none
    icon_data = request.POST.get("icon_data")  # base64, icon name, or emoji
    icon_color = request.POST.get("icon_color")  # hex color
    icon_set = request.POST.get("icon_set", "lucide")  # lucide, heroicons-solid

    if not feed_id:
        return {"code": -1, "message": gettext("Feed ID required")}

    try:
        feed_id = int(feed_id)
    except (ValueError, TypeError):
        return {"code": -1, "message": gettext("Invalid feed ID")}

    icon_payload, error_message = _clean_icon_payload(icon_type, icon_data, icon_color, icon_set)
    if error_message:
        return {"code": -1, "message": error_message}

    icon_type = icon_payload["icon_type"]
    icon_data = icon_payload["icon_data"]
    icon_color = icon_payload["icon_color"]
    icon_set = icon_payload["icon_set"]

    if icon_type == "none":
        MCustomFeedIcon.delete_feed_icon(request.user.pk, feed_id)
        logging.user(request, "~FRRemoving feed icon: ~SB%s" % feed_id)
    else:
        MCustomFeedIcon.save_feed_icon(
            request.user.pk,
            feed_id,
            icon_type,
            icon_data,
            icon_color,
            icon_set,
        )
        logging.user(request, "~FBSaving feed icon: ~SB%s (%s)" % (feed_id, icon_type))

    feed_icons = MCustomFeedIcon.get_feed_icons_for_user(request.user.pk)
    return {
        "code": 1,
        "feed_icons": {str(fi.feed_id): fi.to_json() for fi in feed_icons},
    }


@ajax_login_required
@json.json_view
def upload_feed_icon(request):
    """Handle file upload for custom feed icons"""
    feed_id = request.POST.get("feed_id")
    photo = request.FILES.get("photo")

    if not feed_id or not photo:
        return {"code": -1, "message": gettext("Feed ID and photo required")}

    try:
        feed_id = int(feed_id)
    except (ValueError, TypeError):
        return {"code": -1, "message": gettext("Invalid feed ID")}

    try:
        icon_data, error_message = _process_icon_upload(photo)
        if error_message:
            return {"code": -1, "message": error_message}

        MCustomFeedIcon.save_feed_icon(
            request.user.pk,
            feed_id,
            icon_type="upload",
            icon_data=icon_data,
            icon_color=None,
        )

        logging.user(request, "~FC~BM~SBUploading feed icon: %s" % feed_id)

        feed_icons = MCustomFeedIcon.get_feed_icons_for_user(request.user.pk)
        return {
            "code": 1,
            "icon_data": icon_data,
            "feed_icons": {str(fi.feed_id): fi.to_json() for fi in feed_icons},
        }
    except Exception as e:
        logging.user(request, "~FRFeed icon upload error: %s" % e)
        return {"code": -1, "message": gettext("Invalid image file")}


@login_required
def add_feature(request):
    if not request.user.is_staff:
        return HttpResponseForbidden()

    code = -1
    form = FeatureForm(request.POST)

    if form.is_valid():
        form.save()
        code = 1
        return HttpResponseRedirect(reverse("index"))

    return dict(code=code)


@json.json_view
def load_features(request):
    user = get_user(request)
    page = max(int_or_default(request.GET.get("page", 0), 0), 0)
    if page > 1:
        logging.user(request, "~FBBrowse features: ~SBPage #%s" % (page + 1))
    features = list(Feature.objects.all()[page * 3 : (page + 1) * 3 + 1].values())
    features = [
        {
            "description": f["description"],
            "date": localized_date(localtime_for_timezone(f["date"], user.profile.timezone), "%b %d, %Y"),
        }
        for f in features
    ]
    return features


@json.json_view
def find_story_by_permalink(request):
    user = get_user(request)
    url = request.GET.get("story_url", "").strip()

    if not url:
        return dict(code=-1, message=gettext("No URL provided."))

    parsed = urllib.parse.urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return dict(code=-1, message=gettext("Invalid URL."))

    from apps.archive_extension.matching import _get_url_variants

    domain = parsed.netloc.lower()
    if domain.startswith("www."):
        domain = domain[4:]

    # Find the canonical feed: both feed_address and feed_link must match the domain
    feed = (
        Feed.objects.filter(feed_address__icontains=domain, feed_link__icontains=domain)
        .exclude(feed_address__icontains="/social/rss/")
        .order_by("-num_subscribers")
        .first()
    )
    if not feed or not FeedCredential.can_read(feed, request.user):
        return dict(code=-1, message=gettext("No feed found for this URL."))

    # Search for the story in this single feed
    story = None
    url_variants = _get_url_variants(url)
    for variant in url_variants:
        story = MStory.objects(story_permalink=variant, story_feed_id=feed.pk).first()
        if story:
            break
    if not story:
        for variant in url_variants:
            story = MStory.objects(story_guid=variant, story_feed_id=feed.pk).first()
            if story:
                break

    if not story:
        return dict(code=-1, message=gettext("Story not found."))

    is_subscribed = UserSubscription.objects.filter(user=user, feed_id=feed.pk, active=True).exists()

    return dict(
        code=1,
        story_hash=story.story_hash,
        story_feed_id=feed.pk,
        is_subscribed=is_subscribed,
        feed=feed.canonical(),
    )


@ajax_login_required
@json.json_view
def save_feed_order(request):
    folders = request.POST.get("folders")
    if folders:
        # Test that folders can be JSON decoded
        folders_list = json.decode(folders)
        assert folders_list is not None
        logging.user(request, "~FBFeed re-ordering: ~SB%s folders/feeds" % (len(folders_list)))
        user_sub_folders = UserSubscriptionFolders.objects.get(user=request.user)

        # Guard against a stale or truncated client blindly overwriting the whole tree.
        # Re-ordering must preserve feeds; deletions go through delete_feed, not here. If
        # the incoming tree is missing a large share of the feeds the user still
        # subscribes to, reject it rather than silently drop that organization.
        # apps/reader/views.py
        def _feed_ids_in_tree(items):
            ids = set()
            for item in items:
                if isinstance(item, int):
                    ids.add(item)
                elif isinstance(item, dict):
                    for _, children in item.items():
                        ids |= _feed_ids_in_tree(children)
            return ids

        incoming_ids = _feed_ids_in_tree(folders_list)
        subscribed_ids = set(
            UserSubscription.objects.filter(user=request.user).values_list("feed_id", flat=True)
        )
        missing = subscribed_ids - incoming_ids
        threshold = max(5, int(len(subscribed_ids) * 0.15))
        if subscribed_ids and len(missing) > threshold:
            logging.user(
                request,
                "~FR~SBRejected feed re-order: incoming tree missing ~SB%s~SN of %s subscribed feeds"
                % (len(missing), len(subscribed_ids)),
            )
            return dict(
                code=-1,
                message="Feed order not saved: the update was missing %s of your %s feeds. "
                "Please reload the page and try again." % (len(missing), len(subscribed_ids)),
            )

        user_sub_folders.folders = folders
        user_sub_folders.save()

    return {}


@json.json_view
def feeds_trainer(request):
    classifiers = []
    feed_id = request.GET.get("feed_id")
    user = get_user(request)
    usersubs = UserSubscription.objects.filter(user=user, active=True)

    if feed_id:
        feed = get_object_or_404(Feed, pk=feed_id)
        usersubs = usersubs.filter(feed=feed)
    usersubs = usersubs.select_related("feed").order_by("-feed__stories_last_month")

    # Load scoped classifiers once for archive users with folder/global classifiers
    has_scoped = user.profile.is_archive and user.profile.has_scoped_classifiers
    scoped = None
    folder_feed_ids = None
    if has_scoped:
        scoped = load_scoped_classifiers(user.pk)
        try:
            usf = UserSubscriptionFolders.objects.get(user=user)
            flat_folders = usf.flatten_folders()
            folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}
        except UserSubscriptionFolders.DoesNotExist:
            folder_feed_ids = {}
    # Hide Text patterns load once, not once per site (apps/analyzer/hidden_text.py).
    hidden_text_filters = HiddenTextFilters.for_user(user)

    for us in usersubs:
        if (not us.is_trained and us.feed.stories_last_month > 0) or feed_id:
            classifier = dict()
            if scoped:
                classifier_titles = list(MClassifierTitle.objects(user_id=user.pk, feed_id=us.feed.pk))
                classifier_titles.extend(scoped["titles"])
                classifier_texts = list(MClassifierText.objects(user_id=user.pk, feed_id=us.feed.pk))
                classifier_texts.extend(scoped["texts"])
                classifier_urls = list(MClassifierUrl.objects(user_id=user.pk, feed_id=us.feed.pk))
                classifier_urls.extend(scoped["urls"])
                classifier_authors = list(MClassifierAuthor.objects(user_id=user.pk, feed_id=us.feed.pk))
                classifier_authors.extend(scoped["authors"])
                classifier_tags = list(MClassifierTag.objects(user_id=user.pk, feed_id=us.feed.pk))
                classifier_tags.extend(scoped["tags"])
                classifier["classifiers"] = get_classifiers_for_user(
                    user,
                    feed_id=us.feed.pk,
                    classifier_authors=classifier_authors,
                    classifier_titles=classifier_titles,
                    classifier_tags=classifier_tags,
                    classifier_texts=classifier_texts,
                    classifier_urls=classifier_urls,
                    folder_feed_ids=folder_feed_ids,
                    classifier_hidden_texts=hidden_text_filters.classifiers_for_feed(us.feed.pk),
                )
            else:
                classifier["classifiers"] = get_classifiers_for_user(
                    user,
                    feed_id=us.feed.pk,
                    classifier_hidden_texts=hidden_text_filters.classifiers_for_feed(us.feed.pk),
                )
            classifier["feed_id"] = us.feed_id
            classifier["stories_last_month"] = us.feed.stories_last_month
            classifier["num_subscribers"] = us.feed.num_subscribers
            classifier["feed_tags"] = (
                json.decode(us.feed.data.popular_tags) if us.feed.data.popular_tags else []
            )
            classifier["feed_authors"] = (
                json.decode(us.feed.data.popular_authors) if us.feed.data.popular_authors else []
            )
            classifiers.append(classifier)

    user.profile.has_trained_intelligence = True
    user.profile.save()

    logging.user(user, "~FGLoading Trainer: ~SB%s feeds" % (len(classifiers)))

    return classifiers


@json.json_view
def all_classifiers(request):
    """
    Return all trained classifiers for a user, organized by feed and folder structure.
    Only returns classifiers with non-zero scores (trained items).
    """
    user = get_user(request)
    if not user.is_authenticated:
        return {"folders": [], "total_classifiers": 0}

    # Get folder structure for organizing output
    try:
        usf = UserSubscriptionFolders.objects.get(user=user)
        flat_folders = usf.flatten_folders()
    except UserSubscriptionFolders.DoesNotExist:
        flat_folders = {" ": []}

    # Get all classifiers for user with non-zero scores
    classifier_titles = list(MClassifierTitle.objects.filter(user_id=user.pk, score__ne=0))
    classifier_authors = list(MClassifierAuthor.objects.filter(user_id=user.pk, score__ne=0))
    classifier_tags = list(MClassifierTag.objects.filter(user_id=user.pk, score__ne=0))
    classifier_texts = list(MClassifierText.objects.filter(user_id=user.pk, score__ne=0))
    classifier_feeds = list(MClassifierFeed.objects.filter(user_id=user.pk, score__ne=0))
    classifier_urls = list(MClassifierUrl.objects.filter(user_id=user.pk, score__ne=0))
    classifier_prompts = list(MClassifierPrompt.objects.filter(user_id=user.pk))
    classifier_hidden_texts = list(MClassifierHiddenText.objects.filter(user_id=user.pk))

    # Group classifiers by feed_id
    from collections import defaultdict

    classifiers_by_feed = defaultdict(
        lambda: {
            "titles": [],
            "authors": [],
            "tags": [],
            "texts": [],
            "feeds": [],
            "urls": [],
            "prompts": [],
            "image_prompts": [],
            "hidden_texts": [],
        }
    )

    # Separate scoped classifiers (global/folder) from feed-scoped ones
    scoped_classifiers = {
        "titles": [],
        "authors": [],
        "tags": [],
        "texts": [],
        "urls": [],
        "hidden_texts": [],
    }

    for c in classifier_titles:
        entry = {
            "title": c.title,
            "score": c.score,
            "is_regex": getattr(c, "is_regex", False),
            "scope": getattr(c, "scope", "feed"),
            "folder_name": getattr(c, "folder_name", ""),
        }
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["titles"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["titles"].append(entry)
    for c in classifier_authors:
        entry = {
            "author": c.author,
            "score": c.score,
            "is_regex": getattr(c, "is_regex", False),
            "scope": getattr(c, "scope", "feed"),
            "folder_name": getattr(c, "folder_name", ""),
        }
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["authors"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["authors"].append(entry)
    for c in classifier_tags:
        entry = {
            "tag": c.tag,
            "score": c.score,
            "scope": getattr(c, "scope", "feed"),
            "folder_name": getattr(c, "folder_name", ""),
        }
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["tags"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["tags"].append(entry)
    for c in classifier_texts:
        entry = {
            "text": c.text,
            "score": c.score,
            "is_regex": getattr(c, "is_regex", False),
            "scope": getattr(c, "scope", "feed"),
            "folder_name": getattr(c, "folder_name", ""),
        }
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["texts"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["texts"].append(entry)
    for c in classifier_feeds:
        classifiers_by_feed[c.feed_id]["feeds"].append({"feed_id": c.feed_id, "score": c.score})
    for c in classifier_urls:
        entry = {
            "url": c.url,
            "score": c.score,
            "is_regex": getattr(c, "is_regex", False),
            "scope": getattr(c, "scope", "feed"),
            "folder_name": getattr(c, "folder_name", ""),
        }
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["urls"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["urls"].append(entry)
    # Hide Text patterns (apps/analyzer/hidden_text.py) are on while they exist, score 1.
    for c in classifier_hidden_texts:
        entry = {
            "text": c.text,
            "score": 1,
            "is_regex": c.is_regex,
            "scope": c.scope,
            "folder_name": c.folder_name,
        }
        if c.scope != "feed":
            scoped_classifiers["hidden_texts"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["hidden_texts"].append(entry)
    for c in classifier_prompts:
        score = 1 if c.classifier_type == "focus" else -1
        key = "image_prompts" if c.include_images else "prompts"
        entry = {
            "prompt": c.prompt,
            "score": score,
        }
        classifiers_by_feed[c.feed_id][key].append(entry)

    # Batch fetch all feeds with classifiers to avoid N+1 queries
    all_classifier_feed_ids = set(classifiers_by_feed.keys())
    feeds_by_id = {f.pk: f for f in Feed.objects.filter(pk__in=all_classifier_feed_ids)}

    # Fetch user-renamed feed titles so the training UI shows custom names
    user_titles = dict(
        UserSubscription.objects.filter(user=user, feed_id__in=all_classifier_feed_ids)
        .exclude(user_title__isnull=True)
        .exclude(user_title="")
        .values_list("feed_id", "user_title")
    )

    # Build response organized by folder structure
    folders_with_classifiers = []
    all_folder_feed_ids = set()

    for folder_name, feed_ids in flat_folders.items():
        all_folder_feed_ids.update(feed_ids)
        folder_feeds = []
        for feed_id in feed_ids:
            if feed_id in classifiers_by_feed:
                feed = feeds_by_id.get(feed_id)
                if feed:
                    folder_feeds.append(
                        {
                            "feed_id": feed_id,
                            "feed_title": user_titles.get(feed_id, feed.feed_title),
                            "favicon_url": feed.favicon_url,
                            "favicon_color": feed.favicon_color,
                            "favicon_fetching": feed.favicon_fetching,
                            "classifiers": classifiers_by_feed[feed_id],
                        }
                    )

        if folder_feeds:
            folders_with_classifiers.append({"folder_name": folder_name, "feeds": folder_feeds})

    # Check for feeds with classifiers not in any folder
    orphan_feeds = []
    for feed_id, classifiers in classifiers_by_feed.items():
        if feed_id not in all_folder_feed_ids:
            feed = feeds_by_id.get(feed_id)
            if feed:
                orphan_feeds.append(
                    {
                        "feed_id": feed_id,
                        "feed_title": user_titles.get(feed_id, feed.feed_title),
                        "favicon_url": feed.favicon_url,
                        "favicon_color": feed.favicon_color,
                        "favicon_fetching": feed.favicon_fetching,
                        "classifiers": classifiers,
                    }
                )

    if orphan_feeds:
        folders_with_classifiers.append({"folder_name": "Uncategorized", "feeds": orphan_feeds})

    total_classifiers = sum(
        len(c["titles"])
        + len(c["authors"])
        + len(c["tags"])
        + len(c["texts"])
        + len(c["feeds"])
        + len(c["urls"])
        + len(c["prompts"])
        + len(c["image_prompts"])
        for c in classifiers_by_feed.values()
    )

    logging.user(
        user,
        "~FGLoading All Classifiers: ~SB%s classifiers across %s feeds"
        % (total_classifiers, len(classifiers_by_feed)),
    )

    # Count scoped classifiers too
    total_scoped = sum(len(v) for v in scoped_classifiers.values())
    total_classifiers += total_scoped

    result = {"folders": folders_with_classifiers, "total_classifiers": total_classifiers}

    # Add scoped classifiers as a separate section
    has_scoped = any(len(v) > 0 for v in scoped_classifiers.values())
    if has_scoped:
        result["scoped_classifiers"] = scoped_classifiers

    return result


@ajax_login_required
@require_POST
@json.json_view
def save_feed_chooser(request):
    """
    Batch update feed mute status. Used by the feed chooser dialog.

    Muting every site requires mute_all=true and no approved feed IDs.
    For individual changes use /reader/set_feed_mute instead.
    """
    from utils.twitter_fetcher import is_x_user_address, user_can_use_x

    approve_all = request.POST.get("approve_all", "").lower() in ("true", "1", "yes")
    mute_all = request.POST.getlist("mute_all") == ["true"]
    feed_ids = request.POST.getlist("approved_feeds") + request.POST.getlist("approved_feeds[]")
    usersubs = UserSubscription.objects.filter(user=request.user)

    def reject_selection():
        return {"code": -1, "activated": usersubs.filter(active=True).count(), "muted": 0}

    try:
        approved_feeds = [int(feed_id) for feed_id in feed_ids if feed_id]
    except ValueError:
        return reject_selection()

    # Older reader.js sent approved_feeds= automatically when a cached list had no active sites.
    if mute_all and (approved_feeds or approve_all):
        return reject_selection()
    if not mute_all and (not approved_feeds or any(feed_id <= 0 for feed_id in approved_feeds)):
        return reject_selection()

    with transaction.atomic():
        User.objects.select_for_update().get(pk=request.user.pk)
        locked_subs = list(usersubs.select_related("feed"))
        approved_set = set(approved_feeds[: request.user.profile.max_feed_limit])
        x_allowed = bool(getattr(settings, "X_API_BEARER_TOKEN", None)) and user_can_use_x(
            request.user, refresh_profile=True
        )
        activated = 0
        to_activate = []
        to_mute = []
        for sub in locked_subs:
            if sub.feed_id in approved_set:
                if sub.active:
                    activated += 1
                elif x_allowed or not is_x_user_address(sub.feed.feed_address):
                    to_activate.append(sub)
            elif sub.active:
                to_mute.append(sub)

        # apps/reader/views.py: stale IDs or unavailable X feeds can leave no eligible selection.
        if not mute_all and not activated and not to_activate:
            return reject_selection()

        total_subs = len(locked_subs)
        muted = len(to_mute)
        if not mute_all and not approve_all and request.user.profile.is_premium:
            if muted > 10 and len(approved_set) < total_subs * 0.5:
                logging.user(
                    request,
                    "~BR~FW~SB[SAFETY WARNING]~SN Feed chooser would mute ~FC%s~SN feeds "
                    "(approved: ~FC%s~SN, total: ~FC%s~SN, currently active: ~FC%s~SN)"
                    % (muted, len(approved_set), total_subs, activated + muted),
                )

        for sub in to_mute:
            sub.active = False
            sub.save()
        for sub in to_activate:
            sub.active = True
            sub.mute_expires_at = None
            sub.save()
            activated += 1
            if sub.feed.active_subscribers <= 0:
                sub.feed.count_subscribers()

    UserSubscription.queue_new_feeds(request.user)
    UserSubscription.refresh_stale_feeds(request.user, exclude_new=True)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    logging.user(
        request,
        "~BB~FW~SBFeed chooser: ~FC%s~SN active, ~FC%s~SN muted /~SB%s~SN total"
        % (activated, muted, total_subs),
    )

    return {"activated": activated, "muted": muted}


@ajax_login_required
@json.json_view
def set_feed_mute(request):
    """
    Safely mute or unmute a single feed without requiring the full list of feeds.
    This prevents accidental mass-muting that can occur with save_feed_chooser
    when the client has an incomplete feed list.
    """
    feed_id = request.POST.get("feed_id")
    mute = request.POST.get("mute", "true").lower() in ("true", "1", "yes")
    mute_duration_days = request.POST.get("mute_duration_days")

    if not feed_id:
        return {"code": -1, "message": gettext("feed_id is required")}

    try:
        feed_id = int(feed_id)
    except (ValueError, TypeError):
        return {"code": -1, "message": gettext("Invalid feed_id")}

    try:
        sub = UserSubscription.objects.get(user=request.user, feed_id=feed_id)
    except UserSubscription.DoesNotExist:
        return {"code": -1, "message": gettext("You are not subscribed to this feed")}

    if mute_duration_days:
        try:
            mute_duration_days = int(mute_duration_days)
        except (ValueError, TypeError):
            return {"code": -1, "message": gettext("Invalid mute_duration_days")}

    is_premium = request.user.profile.is_premium
    if not mute and not is_premium and not sub.active:
        active_count = UserSubscription.objects.filter(user=request.user, active=True).count()
        if active_count >= 64:
            return {"code": -1, "message": gettext("Free accounts are limited to 64 active sites.")}

    if mute:
        sub.active = False
        if mute_duration_days and mute_duration_days > 0:
            sub.mute_expires_at = datetime.datetime.now() + datetime.timedelta(days=mute_duration_days)
        else:
            sub.mute_expires_at = None
        sub.save()
        duration_text = (
            "%s days" % mute_duration_days if mute_duration_days and mute_duration_days > 0 else "forever"
        )
        logging.user(request, "~BB~FW~SBMuted feed ~FC%s~FB for %s" % (feed_id, duration_text))
    else:
        from django.db import transaction

        from utils.twitter_fetcher import is_x_user_address, x_url_access_error

        if not sub.active:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=request.user.pk)
                sub = UserSubscription.objects.select_related("feed").get(pk=sub.pk)
                if not sub.active:
                    if is_x_user_address(sub.feed.feed_address):
                        x_error = x_url_access_error(
                            request.user, sub.feed.feed_address, refresh_profile=True
                        )
                        if x_error:
                            return {"code": -1, "message": x_error}
                    sub.active = True
                    sub.mute_expires_at = None
                    sub.save()
                    if sub.feed.active_subscribers <= 0:
                        sub.feed.count_subscribers()
                    logging.user(request, "~BB~FW~SBUnmuted feed: ~FC%s" % feed_id)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    response = {"code": 1, "feed_id": feed_id, "muted": mute}
    if sub.mute_expires_at:
        response["mute_expires_at"] = sub.mute_expires_at.isoformat()
    return response


@ajax_login_required
def retrain_all_sites(request):
    for sub in UserSubscription.objects.filter(user=request.user):
        sub.is_trained = False
        sub.save()

    return feeds_trainer(request)


@login_required
def activate_premium_account(request):
    try:
        usersubs = UserSubscription.objects.select_related("feed").filter(user=request.user)
        for sub in usersubs:
            sub.active = True
            sub.save()
            if sub.feed.premium_subscribers <= 0:
                sub.feed.count_subscribers()
                sub.feed.schedule_feed_fetch_immediately()
    except Exception as e:
        logging.user(request, "~BR~FWPremium activation failed: {e} {usersubs}")

    request.user.profile.is_premium = True
    request.user.profile.save()

    return HttpResponseRedirect(reverse("index"))


@login_required
def login_as(request):
    if not request.user.is_staff:
        logging.user(request, "~SKNON-STAFF LOGGING IN AS ANOTHER USER!")
        assert False
        return HttpResponseForbidden()
    username = request.GET["user"]
    user = get_object_or_404(User, username__iexact=username)
    user.backend = settings.AUTHENTICATION_BACKENDS[0]
    login_user(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return HttpResponseRedirect(reverse("index"))


def iframe_buster(request):
    logging.user(request, "~FB~SBiFrame bust!")
    return HttpResponse(status=204)


@required_params("story_id", feed_id=int)
@ajax_login_required
@json.json_view
def mark_story_as_starred(request):
    return _mark_story_as_starred(request)


@required_params("story_hash")
@ajax_login_required
@json.json_view
def mark_story_hash_as_starred(request):
    return _mark_story_as_starred(request)


def _mark_story_as_starred(request):
    code = 1
    feed_id = int(request.POST.get("feed_id", 0))
    story_id = request.POST.get("story_id", None)
    user_tags = request.POST.getlist("user_tags") or request.POST.getlist("user_tags[]")
    user_notes = request.POST.get("user_notes", None)
    highlights = [
        h for h in (request.POST.getlist("highlights") or request.POST.getlist("highlights[]") or []) if h
    ]
    message = ""
    story_hashes = request.POST.getlist("story_hash") or request.POST.getlist("story_hash[]")
    is_list = len(story_hashes) > 1
    datas = []
    if not len(story_hashes):
        story, _ = MStory.find_story(story_feed_id=feed_id, story_id=story_id)
        if story:
            story_hashes = [story.story_hash]

    if not len(story_hashes):
        return {"code": -1, "message": gettext("Could not find story to save.")}

    # apps/reader/views.py: edits belong to the reader's saved copy even after login
    # removal. The full hash includes the feed ID, unlike a GUID reused by another feed.
    saved_copies = (
        MStarredStory.objects(user_id=request.user.pk, story_hash__in=story_hashes)
        .only(
            "user_id",
            "story_hash",
            "story_feed_id",
            "story_guid",
            "story_title",
            "user_tags",
            "highlights",
            "user_notes",
        )
        .order_by()
    )
    saved = {copy.story_hash: copy for copy in saved_copies}
    for story_hash in story_hashes:
        starred_story = saved.get(story_hash)
        story = starred_story
        if not starred_story:
            story, _ = MStory.find_story(story_hash=story_hash)
        if not starred_story and not FeedCredential.can_read_story(story, request.user):
            logging.user(request, "~FCStarring ~FRfailed~FC: %s not found" % (story_hash))
            datas.append(
                {"code": -1, "message": gettext("Could not save story, not found"), "story_hash": story_hash}
            )
            continue

        feed_id = story.story_feed_id
        created = False
        changed_user_notes = False
        removed_user_tags = []
        removed_highlights = []
        had_highlights = False
        if not starred_story:
            # apps/rss_feeds/models.py: find_story can return another reader's saved or
            # shared copy. Set the personal fields from this request only.
            params = {k: v for k, v in story._data.items() if k is not None and v is not None}
            params.pop("id", None)
            params.pop("story_latest_content_z", None)
            params.update(
                user_id=request.user.pk,
                starred_date=datetime.datetime.now(),
                user_tags=user_tags,
                highlights=highlights,
                user_notes=user_notes,
            )
            try:
                starred_story = MStarredStory.objects.create(**params)
            except NotUniqueError:
                # apps/rss_feeds/models.py: another feed may reuse a GUID already in Saved Stories.
                datas.append(
                    {
                        "code": -1,
                        "message": gettext("You already saved this story."),
                        "story_hash": story_hash,
                    }
                )
                continue
            except OperationError as e:
                logging.user(
                    request, "~FCStarring ~FRfailed~FC: ~SB%s (~FM~SB%s~FC~SN)" % (story.story_title[:32], e)
                )
                datas.append(
                    {"code": -1, "message": gettext("Something went wrong..."), "story_hash": story_hash}
                )
                continue

            created = True
            saved[story_hash] = starred_story
            RTrendingStory.record_quality_action(story.story_hash, request.user.pk)
            MActivity.new_starred_story(
                user_id=request.user.pk,
                story_title=story.story_title,
                story_feed_id=feed_id,
                story_id=starred_story.story_guid,
            )
            new_user_tags = user_tags
            new_highlights = highlights
            changed_user_notes = bool(user_notes)
            MStarredStoryCounts.adjust_count(request.user.pk, feed_id=feed_id, amount=1)
        else:
            had_highlights = bool(starred_story.highlights)
            new_user_tags = list(set(user_tags) - set(starred_story.user_tags or []))
            removed_user_tags = list(set(starred_story.user_tags or []) - set(user_tags))
            new_highlights = list(set(highlights) - set(starred_story.highlights or []))
            removed_highlights = list(set(starred_story.highlights or []) - set(highlights))
            changed_user_notes = bool(user_notes != starred_story.user_notes)
            starred_story.user_tags = user_tags
            starred_story.highlights = highlights
            starred_story.user_notes = user_notes
            try:
                # apps/reader/views.py: a concurrent unsave must not turn an edit into a new save.
                starred_story.save(save_condition={"user_id": request.user.pk, "story_hash": story_hash})
            except (NotUniqueError, SaveConditionError):
                datas.append(
                    {
                        "code": -1,
                        "message": gettext("Could not save story, not found"),
                        "story_hash": story_hash,
                    }
                )
                continue

        has_highlights = bool(highlights)
        if not had_highlights and has_highlights:
            MStarredStoryCounts.adjust_count(request.user.pk, highlights=True, amount=1)
        elif had_highlights and not has_highlights:
            MStarredStoryCounts.adjust_count(request.user.pk, highlights=True, amount=-1)

        for tag in new_user_tags:
            MStarredStoryCounts.adjust_count(request.user.pk, tag=tag, amount=1)
        for tag in removed_user_tags:
            MStarredStoryCounts.adjust_count(request.user.pk, tag=tag, amount=-1)

        if random.random() < 0.01:
            MStarredStoryCounts.schedule_count_tags_for_user(request.user.pk)
        MStarredStoryCounts.count_for_user(request.user.pk, total_only=True)
        starred_counts, starred_count = MStarredStoryCounts.user_counts(request.user.pk, include_total=True)
        if not starred_count and len(starred_counts):
            starred_count = MStarredStory.objects(user_id=request.user.pk).count()

        if not changed_user_notes:
            r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
            r.publish(request.user.username, "story:starred:%s" % story.story_hash)

        if created:
            logging.user(
                request,
                "~FCStarring: ~SB%s (~FM~SB%s~FC~SN)" % (story.story_title[:32], starred_story.user_tags),
            )
        else:
            logging.user(
                request,
                "~FCUpdating starred:~SN~FC ~SB%s~SN (~FM~SB%s~FC~SN/~FM%s~FC)"
                % (story.story_title[:32], starred_story.user_tags, starred_story.user_notes),
            )

        datas.append(
            {
                "code": code,
                "message": message,
                "starred_count": starred_count,
                "starred_counts": starred_counts,
            }
        )

    if len(datas) >= 2:
        return datas
    elif len(datas) == 1:
        return datas[0]
    return datas


@required_params("story_id")
@ajax_login_required
@json.json_view
def mark_story_as_unstarred(request):
    return _mark_story_as_unstarred(request)


@required_params("story_hash")
@ajax_login_required
@json.json_view
def mark_story_hash_as_unstarred(request):
    return _mark_story_as_unstarred(request)


def _mark_story_as_unstarred(request):
    code = 1
    story_id = request.POST.get("story_id", None)
    story_hashes = request.POST.getlist("story_hash") or request.POST.getlist("story_hash[]")
    starred_counts = None
    starred_story = None
    if story_id:
        starred_story = MStarredStory.objects(user_id=request.user.pk, story_guid=story_id)
        if starred_story:
            starred_story = starred_story[0]
            story_hashes = [starred_story.story_hash]
        else:
            story_hashes = [story_id]

    datas = []
    for story_hash in story_hashes:
        starred_story = MStarredStory.objects(user_id=request.user.pk, story_hash=story_hash)
        if not starred_story:
            logging.user(request, "~FCUnstarring ~FRfailed~FC: %s not found" % (story_hash))
            datas.append(
                {
                    "code": -1,
                    "message": gettext("Could not unsave story, not found"),
                    "story_hash": story_hash,
                }
            )
            continue

        try:
            starred_story = starred_story[0]
        except IndexError:
            # Two unsaves racing each other (double click, retried request) can delete the
            # story between the check above and this fetch, leaving an empty cursor.
            logging.user(request, "~FCUnstarring ~FRfailed~FC: %s not found" % (story_hash))
            datas.append(
                {
                    "code": -1,
                    "message": gettext("Could not unsave story, not found"),
                    "story_hash": story_hash,
                }
            )
            continue

        logging.user(request, "~FCUnstarring: ~SB%s" % (starred_story.story_title[:50]))
        user_tags = starred_story.user_tags
        had_highlights = bool(starred_story.highlights)
        feed_id = starred_story.story_feed_id
        MActivity.remove_starred_story(
            user_id=request.user.pk,
            story_feed_id=starred_story.story_feed_id,
            story_id=starred_story.story_guid,
        )
        starred_story.user_id = 0
        try:
            starred_story.save()
        except NotUniqueError:
            starred_story.delete()

        MStarredStoryCounts.adjust_count(request.user.pk, feed_id=feed_id, amount=-1)
        if had_highlights:
            MStarredStoryCounts.adjust_count(request.user.pk, highlights=True, amount=-1)

        for tag in user_tags:
            try:
                MStarredStoryCounts.adjust_count(request.user.pk, tag=tag, amount=-1)
            except MStarredStoryCounts.DoesNotExist:
                pass
        MStarredStoryCounts.schedule_count_tags_for_user(request.user.pk)
        MStarredStoryCounts.count_for_user(request.user.pk, total_only=True)
        starred_counts = MStarredStoryCounts.user_counts(request.user.pk)

        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(request.user.username, "story:unstarred:%s" % starred_story.story_hash)

    if not story_hashes:
        datas.append(dict(code=-1, message=f"Failed to find {story_hashes}"))

    return {"code": code, "starred_counts": starred_counts, "messages": datas}


@ajax_login_required
@json.json_view
def starred_counts(request):
    starred_counts, starred_count = MStarredStoryCounts.user_counts(request.user.pk, include_total=True)
    logging.user(
        request,
        "~FCRequesting starred counts: ~SB%s stories (%s tags)"
        % (starred_count, len([s for s in starred_counts if s["tag"]])),
    )

    return {"starred_count": starred_count, "starred_counts": starred_counts}


@ajax_login_required
@json.json_view
def rename_starred_tag(request):
    """Rename a user's saved story tag across all their starred stories."""
    old_tag = request.POST.get("old_tag_name", "").strip()
    new_tag = request.POST.get("new_tag_name", "").strip()

    if not old_tag:
        return {"code": -1, "message": gettext("Original tag name is required.")}

    if not new_tag:
        return {"code": -1, "message": gettext("New tag name is required.")}

    if len(new_tag) > 128:
        return {"code": -1, "message": gettext("Tag name must be 128 characters or less.")}

    logging.user(request, "~FCRenaming starred tag: ~SB%s~SN to ~SB%s" % (old_tag, new_tag))

    starred_counts = MStarredStoryCounts.rename_tag(request.user.pk, old_tag, new_tag)

    if starred_counts is None:
        return {"code": -1, "message": gettext("Failed to rename tag.")}

    return {"code": 1, "starred_counts": starred_counts}


@ajax_login_required
@json.json_view
def delete_starred_tag(request):
    """Remove a tag from all user's starred stories (stories remain saved)."""
    tag_name = request.POST.get("tag_name", "").strip()

    if not tag_name:
        return {"code": -1, "message": gettext("Tag name is required.")}

    logging.user(request, "~FCDeleting starred tag: ~SB%s" % tag_name)

    starred_counts = MStarredStoryCounts.delete_tag(request.user.pk, tag_name)

    if starred_counts is None:
        return {"code": -1, "message": gettext("Failed to delete tag.")}

    return {"code": 1, "starred_counts": starred_counts}


@ajax_login_required
@json.json_view
def send_story_email(request):
    def validate_email_as_bool(email):
        try:
            validate_email(email)
            return True
        except:
            return False

    code = 1
    message = "OK"
    user = get_user(request)
    story_id = request.POST["story_id"]
    feed_id = request.POST["feed_id"]
    to_addresses = request.POST.get("to", "").replace(",", " ").replace("  ", " ").strip().split(" ")
    from_name = request.POST["from_name"]
    from_email = request.POST["from_email"]
    email_cc = is_true(request.POST.get("email_cc", "true"))
    comments = request.POST["comments"]
    comments = comments[:2048]  # Separated due to PyLint
    from_address = "share@newsblur.com"
    share_user_profile = MSocialProfile.get_user(request.user.pk)

    quota = 32 if user.profile.is_premium else 1
    if share_user_profile.over_story_email_quota(quota=quota):
        code = -1
        if user.profile.is_premium:
            message = ngettext(
                "You can only send %(count)s story per day by email.",
                "You can only send %(count)s stories per day by email.",
                quota,
            ) % {"count": quota}
        else:
            message = gettext(
                "Upgrade to a premium subscription to send more than one story per day by email."
            )
        logging.user(
            request,
            "~BRNOT ~BMSharing story by email to %s recipient, over quota: %s/%s"
            % (len(to_addresses), story_id, feed_id),
        )
    elif not to_addresses:
        code = -1
        message = gettext("Please provide at least one email address.")
    elif not all(validate_email_as_bool(to_address) for to_address in to_addresses if to_addresses):
        code = -1
        message = gettext("You need to send the email to a valid email address.")
    elif not validate_email_as_bool(from_email):
        code = -1
        message = gettext("You need to provide your email address.")
    elif not from_name:
        code = -1
        message = gettext("You need to provide your name.")
    else:
        story, _ = MStory.find_story(feed_id, story_id)
        if not FeedCredential.can_read_story(story, request.user):
            return dict(code=-1, message=gettext("Story not found."))
        story = Feed.format_story(story, feed_id, text=True)
        feed = Feed.get_by_id(story["story_feed_id"])
        params = {
            "to_addresses": to_addresses,
            "from_name": from_name,
            "from_email": from_email,
            "email_cc": email_cc,
            "comments": comments,
            "from_address": from_address,
            "story": story,
            "feed": feed,
            "share_user_profile": share_user_profile,
        }
        text = render_to_string("mail/email_story.txt", params)
        html = render_to_string("mail/email_story.xhtml", params)
        subject = "%s" % (story["story_title"])
        cc = None
        if email_cc:
            cc = ["%s <%s>" % (from_name, from_email)]
        subject = subject.replace("\n", " ")
        msg = EmailMultiAlternatives(
            subject,
            text,
            from_email="NewsBlur <%s>" % from_address,
            to=to_addresses,
            cc=cc,
            headers={"Reply-To": "%s <%s>" % (from_name, from_email)},
        )
        msg.attach_alternative(html, "text/html")
        # try:
        msg.send()
        # except boto.ses.connection.BotoServerError as e:
        #     code = -1
        #     message = "Email error: %s" % str(e)

        share_user_profile.save_sent_email()

        logging.user(
            request,
            "~BMSharing story by email to %s recipient%s (%s): ~FY~SB%s~SN~BM~FY/~SB%s"
            % (
                len(to_addresses),
                "" if len(to_addresses) == 1 else "s",
                to_addresses,
                story["story_title"][:50],
                feed and feed.feed_title[:50],
            ),
        )

    return {"code": code, "message": message}


@json.json_view
def load_tutorial(request):
    if request.GET.get("finished"):
        logging.user(request, "~BY~FW~SBFinishing Tutorial")
        return {}
    else:
        newsblur_feed = Feed.objects.filter(feed_address__icontains="blog.newsblur.com").order_by("-pk")[0]
        logging.user(request, "~BY~FW~SBLoading Tutorial")
        return {"newsblur_feed": newsblur_feed.canonical()}


@required_params("query", "feed_id")
@json.json_view
def save_search(request):
    feed_id = request.POST["feed_id"]
    query = request.POST["query"]

    MSavedSearch.save_search(user_id=request.user.pk, feed_id=feed_id, query=query)

    saved_searches = MSavedSearch.user_searches(request.user.pk)

    return {
        "saved_searches": saved_searches,
    }


@required_params("query", "feed_id")
@json.json_view
def delete_search(request):
    feed_id = request.POST["feed_id"]
    query = request.POST["query"]

    MSavedSearch.delete_search(user_id=request.user.pk, feed_id=feed_id, query=query)

    saved_searches = MSavedSearch.user_searches(request.user.pk)

    return {
        "saved_searches": saved_searches,
    }


@required_params("river_id", "river_side", "river_order")
@json.json_view
def save_dashboard_river(request):
    river_id = request.POST["river_id"]
    river_side = request.POST["river_side"]
    river_order = int(request.POST["river_order"])

    logging.user(request, "~FCSaving dashboard river: ~SB%s~SN (%s %s)" % (river_id, river_side, river_order))

    MDashboardRiver.save_user(request.user.pk, river_id, river_side, river_order)
    dashboard_rivers = MDashboardRiver.get_user_rivers(request.user.pk)

    return {
        "dashboard_rivers": dashboard_rivers,
    }


@required_params("river_id", "river_side", "river_order")
@json.json_view
def remove_dashboard_river(request):
    river_id = request.POST["river_id"]
    river_side = request.POST["river_side"]
    river_order = int(request.POST["river_order"])

    logging.user(
        request, "~FRRemoving~FC dashboard river: ~SB%s~SN (%s %s)" % (river_id, river_side, river_order)
    )

    MDashboardRiver.remove_river(request.user.pk, river_side, river_order)
    dashboard_rivers = MDashboardRiver.get_user_rivers(request.user.pk)

    return {
        "dashboard_rivers": dashboard_rivers,
    }


def print_story(request):
    story_hash = request.GET.get("story_hash")
    if not story_hash:
        raise Http404
    text_view = request.GET.get("text", False)
    # apps/reader/views.py: get_user falls back to the homepage user, so logged out
    # readers hitting a print link still get a sane timezone instead of an AttributeError.
    user = get_user(request)
    timezone = user.profile.timezone
    try:
        story = MStory.objects.get(story_hash=story_hash)
    except MStory.DoesNotExist:
        # apps/reader/views.py: Only fall back to public active Timeless Reads essays so this
        # unauthenticated print endpoint never exposes private MStarredStory/MSharedStory rows.
        from apps.timeless.models import MTimelessStory

        timeless_story = MTimelessStory.objects(story_hash=story_hash, is_active=True).limit(1).first()
        if not timeless_story:
            raise Http404
        story = timeless_story.as_mstory()

    if not FeedCredential.can_read_story(story, request.user):
        raise Http404
    story_date = story.story_date

    if text_view:
        original_text = story.fetch_original_text(request=request)
        story = Feed.format_story(story, story.story_feed_id, text=text_view)
        if original_text:
            story["story_content"] = (
                original_text.decode("utf-8") if isinstance(original_text, bytes) else original_text
            )
    else:
        story = Feed.format_story(story, story.story_feed_id)
    return render(
        request,
        "reader/print.xhtml",
        {"story": story, "local_datetime": localtime_for_timezone(story_date, timezone)},
    )


@json.json_view
def save_dashboard_rivers(request):
    try:
        data = json.decode(request.body)
        dashboard_rivers = data["dashboard_rivers"]
    except KeyError:
        return {"code": -1, "message": gettext("Invalid JSON data")}

    if not isinstance(dashboard_rivers, list):
        return {"code": -1, "message": gettext("dashboard_rivers must be a list")}

    # Validate all rivers first
    for river_data in dashboard_rivers:
        if not all(k in river_data for k in ["river_id", "river_side", "river_order"]):
            return {
                "code": -1,
                "message": gettext("Each river must have river_id, river_side, and river_order"),
            }

        try:
            river_order = int(river_data["river_order"])
            if river_order < 0:
                return {"code": -1, "message": gettext("river_order must be non-negative")}
        except ValueError:
            return {"code": -1, "message": gettext("river_order must be an integer")}

    logging.user(request, "~FCSaving dashboard rivers: ~SB%s~SN" % dashboard_rivers)

    # Delete all existing rivers for this user
    MDashboardRiver.objects(user_id=request.user.pk).delete()

    # Save new rivers in order
    for river_data in dashboard_rivers:
        MDashboardRiver.objects.create(
            user_id=request.user.pk,
            river_id=river_data["river_id"],
            river_side=river_data["river_side"],
            river_order=int(river_data["river_order"]),
        )

    # Get updated rivers
    dashboard_rivers = MDashboardRiver.get_user_rivers(request.user.pk)

    return {
        "dashboard_rivers": dashboard_rivers,
    }


@json.json_view
def trending_feeds(request):
    """
    Get trending feeds based on accumulated reader engagement (read time).

    GET Parameters:
        days: Number of days to aggregate (default 7, max 30)
        limit: Maximum feeds to return (default 50, max 200)

    Returns:
        trending_feeds: List of feeds with read time data
    """
    days = min(int(request.GET.get("days", 7)), 30)
    limit = min(int(request.GET.get("limit", 50)), 200)

    trending = RTrendingStory.get_trending_feeds(days=days, limit=limit)

    # Enrich with feed details, excluding stale feeds
    one_year_ago = datetime.datetime.now() - datetime.timedelta(days=365)
    feed_ids = [feed_id for feed_id, _ in trending]
    feeds = Feed.objects.filter(
        pk__in=feed_ids, last_story_date__gte=one_year_ago, branch_from_feed__isnull=True
    ).values("pk", "feed_title", "feed_address", "feed_link", "num_subscribers", "active_subscribers")
    feeds_dict = {f["pk"]: f for f in feeds}

    result = []
    for feed_id, read_seconds in trending:
        if feed_id in feeds_dict:
            feed_data = dict(feeds_dict[feed_id])
            feed_data["trending_read_seconds"] = read_seconds
            result.append(feed_data)

    logging.user(request, "~FBFetched ~SB%s~SN trending feeds" % len(result))

    return {"trending_feeds": result}


@json.json_view
def load_trending_stories(request):
    """
    Load stories from the permanent trending lists.

    GET Parameters:
        trending_type: "well_read", "long_reads", "good_reads", or "timeless_reads"
        page: Page number (default 1)
        limit: Stories per page (default 12)
        order: "newest" or "oldest" (default "newest")
        read_filter: "all" or "unread" (default "all")
    """
    user = get_user(request)
    trending_type = request.GET.get("trending_type", "well_read")
    if trending_type == "timeless_reads":
        from apps.timeless.views import load_timeless_stories_payload

        return load_timeless_stories_payload(request)
    if trending_type not in ("well_read", "long_reads", "good_reads"):
        trending_type = "well_read"
    page = max(int(request.GET.get("page", 1)), 1)
    limit = min(int(request.GET.get("limit", 12)), 100)
    order = request.GET.get("order", "newest")
    read_filter = request.GET.get("read_filter", "all")
    widget = is_true(request.GET.get("widget", False))
    if widget:
        limit = min(limit, 6)
    offset = (page - 1) * limit
    now = localtime_for_timezone(datetime.datetime.now(), user.profile.timezone)
    nowtz = now

    user_id = user.pk if user.is_authenticated else None

    if trending_type == "good_reads":
        story_hashes = RTrendingStory.get_good_read_story_hashes(
            offset=offset, limit=limit, order=order, read_filter=read_filter, user_id=user_id
        )
    elif trending_type == "long_reads":
        story_hashes = RTrendingStory.get_long_read_story_hashes(
            offset=offset, limit=limit, order=order, read_filter=read_filter, user_id=user_id
        )
    else:
        story_hashes = RTrendingStory.get_well_read_story_hashes(
            offset=offset, limit=limit, order=order, read_filter=read_filter, user_id=user_id
        )

    mstories = MStory.objects(story_hash__in=story_hashes).order_by()
    stories = Feed.format_stories(FeedCredential.visible_stories(mstories, request.user))

    # Sort stories to match the order from the sorted set
    story_hash_order = {h: i for i, h in enumerate(story_hashes)}
    stories.sort(key=lambda s: story_hash_order.get(s["story_hash"], 999))

    # Look up read state from Redis
    r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    read_key = "RS:%s" % user.pk if user.is_authenticated else None
    read_hashes = set()
    if read_key and stories:
        pipe = r2.pipeline()
        for s in stories:
            pipe.sismember(read_key, s["story_hash"])
        results = pipe.execute()
        read_hashes = {s["story_hash"] for s, is_read in zip(stories, results) if is_read}

    stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(
        stories, user.pk if user.is_authenticated else 0, check_all=True
    )

    # Get feed metadata for stories
    story_feed_ids = list(set(s["story_feed_id"] for s in stories))
    usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=story_feed_ids)
    usersub_ids = [sub.feed_id for sub in usersubs]
    unsub_feed_ids = list(set(story_feed_ids).difference(set(usersub_ids)))
    unsub_feeds = Feed.objects.filter(pk__in=unsub_feed_ids)
    unsub_feeds = [feed.canonical(include_favicon=False) for feed in unsub_feeds]

    # apps/reader/views.py: Load classifiers for every returned feed, including unsubscribed feeds.
    classic_classifier_feed_ids = story_feed_ids
    has_scoped = user.profile.is_archive and user.profile.has_scoped_classifiers
    folder_feed_ids = None

    if classic_classifier_feed_ids or has_scoped:
        if classic_classifier_feed_ids:
            classifier_feeds = list(
                MClassifierFeed.objects(
                    user_id=user.pk, feed_id__in=classic_classifier_feed_ids, social_user_id=0
                )
            )
            classifier_authors = list(
                MClassifierAuthor.objects(user_id=user.pk, feed_id__in=classic_classifier_feed_ids)
            )
            classifier_titles = list(
                MClassifierTitle.objects(user_id=user.pk, feed_id__in=classic_classifier_feed_ids)
            )
            classifier_tags = list(
                MClassifierTag.objects(user_id=user.pk, feed_id__in=classic_classifier_feed_ids)
            )
            classifier_texts = list(
                MClassifierText.objects(user_id=user.pk, feed_id__in=classic_classifier_feed_ids)
            )
            classifier_urls = list(
                MClassifierUrl.objects(user_id=user.pk, feed_id__in=classic_classifier_feed_ids)
            )
        else:
            classifier_feeds = []
            classifier_authors = []
            classifier_titles = []
            classifier_tags = []
            classifier_texts = []
            classifier_urls = []

        if has_scoped:
            scoped = load_scoped_classifiers(user.pk)
            classifier_titles.extend(scoped["titles"])
            classifier_texts.extend(scoped["texts"])
            classifier_urls.extend(scoped["urls"])
            classifier_authors.extend(scoped["authors"])
            classifier_tags.extend(scoped["tags"])
            try:
                usf = UserSubscriptionFolders.objects.get(user=user)
                flat_folders = usf.flatten_folders()
                folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}
            except UserSubscriptionFolders.DoesNotExist:
                folder_feed_ids = {}
    else:
        classifier_feeds = []
        classifier_authors = []
        classifier_titles = []
        classifier_tags = []
        classifier_texts = []
        classifier_urls = []

    hidden_text_filters = HiddenTextFilters.for_user(user)
    classifiers = sort_classifiers_by_feed(
        user=user,
        feed_ids=story_feed_ids,
        classifier_feeds=classifier_feeds,
        classifier_authors=classifier_authors,
        classifier_titles=classifier_titles,
        classifier_tags=classifier_tags,
        classifier_texts=classifier_texts,
        classifier_urls=classifier_urls,
        folder_feed_ids=folder_feed_ids,
        hidden_text_filters=hidden_text_filters,
    )

    user_is_pro = user.profile.is_pro
    prompt_data = get_prompt_scores_or_queue(
        user, stories, feed_ids=story_feed_ids, folder_feed_ids=folder_feed_ids
    )

    # Look up starred stories
    story_hash_list = [s["story_hash"] for s in stories]
    starred_stories = {}
    shared_stories = {}
    if user.is_authenticated:
        starred_stories = dict(
            [
                (story.story_hash, story)
                for story in MStarredStory.objects(user_id=user.pk, story_hash__in=story_hash_list).hint(
                    [("user_id", 1), ("story_hash", 1)]
                )
            ]
        )
        shared_stories = dict(
            [
                (
                    story.story_hash,
                    dict(shared_date=story.shared_date, comments=story.comments, quote=story.quote),
                )
                for story in MSharedStory.objects(user_id=user.pk, story_hash__in=story_hash_list)
                .hint([("story_hash", 1)])
                .only("story_hash", "shared_date", "comments", "quote")
            ]
        )

    for story in stories:
        story["read_status"] = 1 if story["story_hash"] in read_hashes else 0
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, nowtz)
        story["long_parsed_date"] = format_story_link_date__long(story_date, nowtz)
        if story["story_hash"] in starred_stories:
            story["starred"] = True
            starred_story = Feed.format_story(starred_stories[story["story_hash"]])
            starred_date = localtime_for_timezone(starred_story["starred_date"], user.profile.timezone)
            story["starred_date"] = format_story_link_date__long(starred_date, now)
            story["starred_timestamp"] = int(starred_date.timestamp())
        if story["story_hash"] in shared_stories:
            story["shared"] = True
            story["shared_comments"] = strip_tags_preserve_blockquote(
                shared_stories[story["story_hash"]]["comments"]
            )
            story["shared_quote"] = extract_shared_quote(
                shared_stories[story["story_hash"]]["quote"],
                shared_stories[story["story_hash"]]["comments"],
            )
        story["intelligence"] = {
            "feed": apply_classifier_feeds(classifier_feeds, story["story_feed_id"]),
            "author": apply_classifier_authors(classifier_authors, story, folder_feed_ids=folder_feed_ids),
            "author_regex": (
                apply_classifier_author_regex(classifier_authors, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "tags": apply_classifier_tags(classifier_tags, story, folder_feed_ids=folder_feed_ids),
            "title": apply_classifier_titles(classifier_titles, story, folder_feed_ids=folder_feed_ids),
            "title_regex": (
                apply_classifier_title_regex(classifier_titles, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "text": (
                apply_classifier_texts(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user.profile.premium_available_text_classifiers
                else 0
            ),
            "text_regex": (
                apply_classifier_text_regex(classifier_texts, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro and user.profile.premium_available_text_classifiers
                else 0
            ),
            "url": apply_classifier_urls(
                classifier_urls,
                story,
                user_is_premium=user.profile.is_premium,
                folder_feed_ids=folder_feed_ids,
            ),
            "url_regex": (
                apply_classifier_url_regex(classifier_urls, story, folder_feed_ids=folder_feed_ids)
                if user_is_pro
                else 0
            ),
            "prompt": prompt_data["scores"].get(story["story_hash"], 0),
        }
        story["prompt_classifiers"] = prompt_data["details"].get(story["story_hash"], [])
        story["score"] = UserSubscription.score_story(story["intelligence"])
    # Hide Text patterns run after scoring (apps/analyzer/hidden_text.py).
    hidden_text_filters.apply_to_stories(stories)

    type_labels = {
        "well_read": "widely-read",
        "long_reads": "long reads",
        "good_reads": "good reads",
    }
    type_label = type_labels[trending_type]
    logging.user(request, "~FCLoading ~SB%s~SN %s stories (p. %s)" % (len(stories), type_label, page))

    if widget:
        visible = [story for story in stories if story["score"] >= 0]
        add_widget_thumbnails(request, visible)
        return {
            "stories": visible,
            "feeds": unsub_feeds,
            "hidden_stories_removed": len(stories) - len(visible),
        }

    return {
        "stories": stories,
        "user_profiles": user_profiles,
        "feeds": unsub_feeds,
        "classifiers": classifiers,
    }


@ajax_login_required
@json.json_view
def save_feed_auto_mark_read(request):
    """
    Save the auto-mark-read setting for a feed.

    POST Parameters:
        feed_id: The feed ID to update
        auto_mark_read_days: Number of days (1-365), 0 for never, or null/empty for inherit
    """
    user = request.user
    feed_id = request.POST.get("feed_id")
    days = request.POST.get("auto_mark_read_days")

    if not feed_id:
        return {"code": -1, "message": gettext("Feed ID required")}

    # Check if user is archive tier (required for this feature)
    if not user.profile.is_archive:
        return {"code": -1, "message": gettext("This feature requires the Archive subscription")}

    try:
        feed_id = int(feed_id)
    except (ValueError, TypeError):
        return {"code": -1, "message": gettext("Invalid feed ID")}

    # Get the user subscription
    try:
        sub = UserSubscription.objects.get(user=user, feed_id=feed_id)
    except UserSubscription.DoesNotExist:
        return {"code": -1, "message": gettext("Feed not found in subscriptions")}

    # Parse days value
    if days is None or days == "" or days == "null":
        sub.auto_mark_read_days = None  # Inherit from folder/site-wide
    else:
        try:
            days = int(days)
            if days < 0 or days > 365:
                return {"code": -1, "message": gettext("Days must be between 0 and 365")}
            sub.auto_mark_read_days = days
        except (ValueError, TypeError):
            return {"code": -1, "message": gettext("Invalid days value")}

    sub.needs_unread_recalc = True
    sub.save()

    # Calculate effective setting for response
    effective_days, source = sub.get_effective_auto_mark_read_days()

    logging.user(
        request,
        "~FBSaving feed auto-mark-read: ~SB%s~SN days=%s (effective: %s from %s)"
        % (feed_id, sub.auto_mark_read_days, effective_days, source),
    )

    return {
        "code": 1,
        "feed_id": feed_id,
        "auto_mark_read_days": sub.auto_mark_read_days,
        "effective_days": effective_days,
        "source": source,
    }


@ajax_login_required
@json.json_view
def save_folder_auto_mark_read(request):
    """
    Save the auto-mark-read setting for a folder.

    POST Parameters:
        folder_title: The folder title to update
        auto_mark_read_days: Number of days (1-365), 0 for never, or null/empty for inherit
    """
    user = request.user
    folder_title = request.POST.get("folder_title", "").replace("river:", "")
    days = request.POST.get("auto_mark_read_days")

    if not folder_title:
        return {"code": -1, "message": gettext("Folder title required")}

    # Check if user is archive tier (required for this feature)
    if not user.profile.is_archive:
        return {"code": -1, "message": gettext("This feature requires the Archive subscription")}

    # Parse days value
    if days is None or days == "" or days == "null":
        # Delete the setting to inherit from parent
        MFolderAutoMarkRead.delete_folder_setting(user.pk, folder_title)
        effective_days = None
        source = "inherited"
    else:
        try:
            days = int(days)
            if days < 0 or days > 365:
                return {"code": -1, "message": gettext("Days must be between 0 and 365")}
            MFolderAutoMarkRead.save_folder_setting(user.pk, folder_title, days)
            effective_days = days if days > 0 else None
            source = f"folder:{folder_title}"
        except (ValueError, TypeError):
            return {"code": -1, "message": gettext("Invalid days value")}

    # Trigger recalc for all feeds in this folder
    try:
        usf = UserSubscriptionFolders.objects.get(user=user)
        flat_folders = usf.flatten_folders()
        affected_feeds = []

        # Collect all feeds that might be affected (this folder and nested folders). The
        # setting applies to the folder at this full path and to every folder with this own
        # name, as UserSubscription._resolve_folder_auto_mark_read in apps/reader/models.py
        # resolves it.
        for ft, feed_ids in flat_folders.items():
            if ft == folder_title or ft.startswith(folder_title + " - ") or folder_title in ft.split(" - "):
                affected_feeds.extend(feed_ids)

        if affected_feeds:
            UserSubscription.objects.filter(user=user, feed_id__in=affected_feeds).update(
                needs_unread_recalc=True
            )
    except UserSubscriptionFolders.DoesNotExist:
        pass

    logging.user(
        request,
        "~FBSaving folder auto-mark-read: ~SB%s~SN days=%s" % (folder_title, days),
    )

    # Return all folder settings
    folder_settings = MFolderAutoMarkRead.get_folder_settings_for_user(user.pk)
    return {
        "code": 1,
        "folder_title": folder_title,
        "auto_mark_read_days": days if days != "" and days is not None else None,
        "folder_auto_mark_read": {fs.folder_title: fs.to_json() for fs in folder_settings},
    }


@ajax_login_required
@json.json_view
def get_auto_mark_read_settings(request):
    """
    Get all auto-mark-read settings for the user (folders and feeds).

    Returns folder settings and site-wide setting.
    """
    user = request.user

    # Get all folder settings
    folder_settings = MFolderAutoMarkRead.get_folder_settings_for_user(user.pk)

    # Get site-wide setting
    site_wide_days = user.profile.days_of_unread if user.profile.is_archive else None

    return {
        "code": 1,
        "folder_auto_mark_read": {fs.folder_title: fs.to_json() for fs in folder_settings},
        "site_wide_days": site_wide_days,
        "is_archive": user.profile.is_archive,
    }


@json.json_view
def load_cluster_stories(request):
    """Load full story data for all members of a story cluster.

    Deprecated: cluster data is now included inline in the feed/page response.
    This endpoint returns early with empty data. Kept for backwards compatibility
    with clients that haven't updated yet.
    """
    user = get_user(request)
    cluster_id = request.GET.get("cluster_id") or request.POST.get("cluster_id")

    logging.user(
        request,
        "~FRDeprecated cluster_stories call~FR for %s (should be inline)" % cluster_id,
    )

    return {"code": 1, "stories": [], "feeds": {}}
