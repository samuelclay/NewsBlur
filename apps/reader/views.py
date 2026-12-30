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
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext, gettext_lazy, ngettext
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_POST
from mongoengine.queryset import NotUniqueError, OperationError
from pymongo.errors import PyMongoError

from apps.analyzer.hidden_text import HiddenTextFilters
from apps.analyzer.models import (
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
    get_classifiers_for_user,
    load_scoped_classifiers,
    sort_classifiers_by_feed,
)
from apps.notifications.devices import forget_at_sign_out
from apps.notifications.models import MUserFeedNotification
from apps.profile.models import MCustomStyling, MDashboardRiver, MGiftCode, MRedeemedCode, MReferral, Profile
from apps.profile.session_index import sign_in
from apps.reader import feed_auth
from apps.reader.folders import (
    ANY_PARENT,
    flatten_tree,
    iter_tree_paths,
    move_folder_path,
    resolve_folders,
    tree_feed_ids,
)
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
    team_window_user,
)
from apps.recommendations.models import RecommendedFeed
from apps.relevance.feedback import attach_relevance_votes
from apps.relevance.order import relevance_list
from apps.relevance.signals import note_reads, note_saves_and_shares
from apps.reorganize import rollout
from apps.rss_feeds.models import MFeedIcon, MSavedSearch, MStarredStoryCounts
from apps.search.models import MUserSearch, SearchStory
from apps.statistics.models import MAnalyticsLoader, MStatistics
from apps.statistics.rstats import RStats
from apps.statistics.rtrending import RTrendingStory
from apps.team import sso_policy, sso_recovery
from apps.team.accounts import site_accounts
from apps.team.folder_requests import TeamFolderRequest, is_top_level
from apps.team.folders import team_folders_stamp, visible_team_site_ids
from apps.team.models import TeamReadUndo, TeamSiteMute
from apps.team.notify_feedlist import feed_notifications
from apps.team.read_rows import team_row_of
from apps.team.reads import TeamBulkRead
from apps.team.saves import SaveChanges, save_values, saved_stories
from apps.team.site_settings import mute_team_site, rename_team_site, unmute_team_site, unmute_team_sites
from apps.team.sites import TeamSites, owned_team_site
from apps.team.training import FocusRules, TeamTraining, team_site_names, trainers_by_feed
from apps.team.view_settings import team_view_settings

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
    # views.py: a teammate's count takes in the team sites they see (apps/team/accounts.py).
    feed_count = site_accounts(request.user).site_count()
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
    from apps.static.views import _team_pricing_context

    faq_catalog = build_faq_catalog()

    return {
        "user_profile": hasattr(user, "profile") and user.profile,
        "login_form": login_form,
        "signup_form": signup_form,
        "statistics": statistics,
        "social_profile": social_profile,
        "post_request": request.method == "POST",
        **_team_pricing_context(),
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
        # views.py: the apps post api, and a refusal from Require single sign-on tells them where to find it.
        form = LoginForm(
            request.POST, prefix="login", from_app=bool(request.POST.get("api")), request=request
        )
        if form.is_valid():
            sign_in(request, form.get_user(), "password")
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
            # views.py: the right password of an account a team's single sign-on closed reads its own page, with the
            # way to ask for its sites (apps/team/sso_recovery.py); every other refusal reads the welcome page as
            # before. An app's answer carries the way to ask as closed_sites_key.
            if form.closed_user is not None:
                if request.POST.get("api"):
                    key = sso_recovery.closed_sites_key(request, form.closed_user.pk, bound=False)
                    return HttpResponse(
                        json.encode(dict(code=code, message=message, closed_sites_key=key)),
                        content_type="application/json",
                    )
                return sso_recovery.closed_page(request, form.closed_user, message)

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

        form = SignupForm(prefix="signup", data=request.POST, request=request)
        if form.is_valid():
            new_user = form.save(request=request)
            sign_in(request, new_user, form.sign_in_method)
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

            # views.py: the welcome page's form names where to go next, as its login form does, so someone who
            # signs up from a team invite lands back on the join screen. Only a page of this site is followed.
            next_url = request.POST.get("next", "")
            if not new_user.is_active:
                url = "https://%s%s" % (Site.objects.get_current().domain, reverse("stripe-form"))
                response = HttpResponseRedirect(url)
            elif url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                response = HttpResponseRedirect(next_url)
            else:
                response = HttpResponseRedirect(reverse("index"))
            clear_acquisition_cookie(response)
            return response

    # GET: show signup form, with referrer/gift context if present
    referrer_username = request.GET.get("ref") or request.COOKIES.get("nb_referrer")
    gift_code = request.GET.get("gift") or request.COOKIES.get("nb_gift_code")
    # views.py: a refused POST shows its own form again with why, a team that requires single sign-on among the
    # reasons (apps/team/sso_policy.py), as /account/signup does.
    if request.method != "POST":
        form = SignupForm(prefix="signup")

    return {
        "form": form,
        "referrer": referrer_username,
        "gift_code": gift_code,
    }


@never_cache
def logout(request):
    logging.user(request, "~FG~BBLogout~FW")
    # views.py: the device a client names as device_id is forgotten while the login still holds
    # (apps/notifications/devices.py forget_at_sign_out); the sign out goes on whatever happens there.
    forget_at_sign_out(request)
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
    if sso_policy.sign_in_refusal(user, "autologin") is not None:
        # views.py: a teammate whose team requires single sign-on is signed in by nothing but it, so the link signs
        # nobody in and sends them to it, keeping where the link was going (apps/team/sso_find.py keeps only a page
        # of this site). A browser already signed in to the account just goes there.
        destination = ("/?next=" + next if not next.startswith("/") else next) if next else ""
        logging.user(user, "~FG~BB~SKAuto-Login refused: the team requires single sign-on~FW")
        if request.user.is_authenticated and request.user.pk == user.pk:
            return HttpResponseRedirect(destination or reverse("index"))
        if destination:
            return HttpResponseRedirect(
                "%s?%s" % (reverse("sso"), urllib.parse.urlencode({"next": destination}))
            )
        return HttpResponseRedirect(reverse("sso"))
    user.backend = settings.AUTHENTICATION_BACKENDS[0]
    sign_in(request, user, "autologin")
    logging.user(user, "~FG~BB~SKAuto-Login. Next stop: %s~FW" % (next if next else "Homepage",))

    if next and not next.startswith("/"):
        next = "?next=" + next
        return HttpResponseRedirect(reverse("index") + next)
    elif next:
        return HttpResponseRedirect(next)
    else:
        return HttpResponseRedirect(reverse("index"))


def dev_only_refusal():
    """views.py: what a page made only for local development answers anywhere else (settings.DEBUG off, or a
    NEWSBLUR_URL that isn't on localhost), or None in local development. dev_autologin and the page of single sign-on
    pages (apps/team/sso_preview.py) ask it before anything else runs, so both answer the same."""
    if settings.DEBUG and "localhost" in getattr(settings, "NEWSBLUR_URL", ""):
        return None
    return HttpResponseForbidden("Dev autologin only available in local development")


def dev_autologin(request, username=None):
    """
    Development-only autologin endpoint. ONLY works in local dev environment.
    Requires both DEBUG=True AND 'localhost' in NEWSBLUR_URL.

    Usage:
        /reader/dev/autologin/           - Login as DEV_AUTOLOGIN_USERNAME
        /reader/dev/autologin/<username>/ - Login as specific user
    """
    refusal = dev_only_refusal()
    if refusal is not None:
        return refusal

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
    sign_in(request, user, "staff")
    logging.user(user, "~FG~BB~SK[DEV] Auto-Login. Next: %s~FW" % (next_url or "Homepage"))

    if next_url and not next_url.startswith("/"):
        return HttpResponseRedirect(reverse("index") + "?next=" + next_url)
    elif next_url:
        return HttpResponseRedirect(next_url)
    return HttpResponseRedirect(reverse("index"))


def _unmute_expired_mutes(request, user, user_subs, now):
    """Timed mutes that have run out come back on as far as the account's own site limit allows, and for a
    teammate the team's shared limit (apps/team/sites.py). A site the team has no room for stays muted for good, so
    it isn't tried again on every load. user_subs are the subscriptions the feed list shows, a teammate's team sites
    among them as their team owner's (apps/team/accounts.py), so the team's own timed mutes run out on whichever
    teammate's load comes first. Run before the feed list is built, and leaves user_subs as it saved them, so the
    list shows and schedules only the sites that came back. A teammate's own read state of a team site shows the team's
    mute, which runs out on the team's subscription (apps/team/read_rows.py team_row_of)."""
    expired_subs = {}
    listed = {}
    for sub in user_subs:
        held = team_row_of(sub)
        if not held.active and held.mute_expires_at and held.mute_expires_at <= now:
            expired_subs[held.pk] = held
            listed.setdefault(held.pk, []).append(sub)
    unmuted_pks = _auto_unmute_expired_subs(user, list(expired_subs.values()), listed)
    if unmuted_pks:
        logging.user(request, "~BB~FWAuto-unmuted ~SB%s~SN expired feeds" % len(unmuted_pks))


def _auto_unmute_expired_subs(user, expired_subs, listed=None):
    """Atomically unmute expired timed mutes while honoring free feed caps and X usage billing.

    Re-checks active=False and mute_expires_at<=now under row locks so a mute extended
    concurrently is never undone and never consumes a slot. Serializes X activations on
    User.objects.select_for_update() (the same lock used by add_subscription,
    subscription_batch, set_feed_mute, save_feed_chooser, and auto_activate). Returns the
    exact set of UserSubscription PKs activated. See apps/reader/views.py.

    views.py: for someone on a team the team's shared site limit applies too (apps/team/sites.py), with the team row
    locked before the user row. A site the team has no room for stays muted for good, and a team site that comes back
    is no longer muted for the team (TeamSiteMute). listed is {pk: the subscriptions the feed list shows for that row}
    (_unmute_expired_mutes), which are left as the row was saved too.
    """
    if not expired_subs:
        return set()
    from django.db import transaction

    from utils.twitter_fetcher import is_x_user_address, user_can_use_x

    candidate_pks = [sub.pk for sub in expired_subs]
    order = {pk: idx for idx, pk in enumerate(candidate_pks)}
    has_x = any(is_x_user_address(sub.feed.feed_address) for sub in expired_subs)

    with transaction.atomic():
        team_sites = TeamSites.lock_for(user)
        if has_x:
            User.objects.select_for_update().get(pk=user.pk)
        now = datetime.datetime.now()
        # views.py: a teammate's team sites are rows the team holds, not the teammate's own (apps/team/accounts.py).
        holder_ids = {user.pk} | ({sub.user_id for sub in expired_subs} if team_sites else set())
        still_expired = list(
            UserSubscription.objects.select_for_update(of=("self",))
            .filter(
                pk__in=candidate_pks,
                user_id__in=holder_ids,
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
        if team_sites and allowed_ids:
            feed_ids = {sub.pk: sub.feed_id for sub in still_expired}
            expired = {feed_ids[pk]: pk for pk in allowed_ids}
            fitting = [expired[feed_id] for feed_id in team_sites.fitting(list(expired))]
            muted_for_good = set(allowed_ids) - set(fitting)
            UserSubscription.objects.filter(pk__in=muted_for_good).update(mute_expires_at=None)
            allowed_ids = fitting
            if fitting:
                # views.py: a team site whose timed mute ran out is back for the team, so nobody muted it now.
                TeamSiteMute.objects.filter(
                    team_id=team_sites.team_id, feed_id__in=[feed_ids[pk] for pk in fitting]
                ).delete()
        if allowed_ids:
            UserSubscription.objects.filter(
                pk__in=allowed_ids,
                user_id__in=holder_ids,
                active=False,
                mute_expires_at__isnull=False,
                mute_expires_at__lte=now,
            ).update(active=True, mute_expires_at=None)
        refreshed = {
            row["pk"]: row
            for row in UserSubscription.objects.filter(pk__in=candidate_pks, user_id__in=holder_ids).values(
                "pk", "active", "mute_expires_at"
            )
        }
        for sub in expired_subs:
            row = refreshed.get(sub.pk)
            if row is not None:
                sub.active = row["active"]
                sub.mute_expires_at = row["mute_expires_at"]
        for pk, subs in (listed or {}).items():
            row = refreshed.get(pk)
            if row is not None:
                for sub in subs:
                    sub.active = row["active"]
                    sub.mute_expires_at = row["mute_expires_at"]
        return set(allowed_ids)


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
        folders = None
    except UserSubscriptionFolders.MultipleObjectsReturned:
        UserSubscriptionFolders.objects.filter(user=user)[1:].delete()
        folders = UserSubscriptionFolders.objects.get(user=user)
    # views.py: the team's folders are merged in at read time (apps/reader/folders.py), so a teammate who has
    # no folders of their own still gets the team's.
    resolved_folders = resolve_folders(user, usf=folders or False)
    if not folders and not resolved_folders.team:
        data = dict(feeds=[], folders=[])
        return data

    # views.py: a teammate's team sites are their team owner's subscriptions, with the owner's counts, title and mute
    # (apps/team/accounts.py).
    accounts = site_accounts(user)
    user_subs = accounts.subscriptions(select_feed=True)
    # views.py: a teammate's team sites also say what the team's rules send them (apps/team/notify_feedlist.py).
    notifications = feed_notifications(user)

    now = datetime.datetime.now()
    day_ago = now - datetime.timedelta(days=1)
    scheduled_feeds = []
    _unmute_expired_mutes(request, user, user_subs, now)
    for sub in user_subs:
        pk = sub.feed_id
        if update_counts and sub.needs_unread_recalc:
            _recount(user, sub)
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
    # views.py: a teammate's count holds the team's saves on the team sites they see (apps/team/saves.py).
    starred_counts, starred_count = saved_stories(user).counts(starred_counts, starred_count)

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
    folder_icons_dict = resolved_folders.folder_icons({fi.folder_title: fi.to_json() for fi in folder_icons})

    # views.py: a team site's icon and a team folder's auto mark read setting are the team's (apps/team/accounts.py).
    feed_icons_dict = accounts.feed_icons()
    folder_auto_mark_read_dict = accounts.folder_auto_mark_read(resolved_folders)
    _add_team_mutes(accounts, feeds, user_subs)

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
        "folders": resolved_folders.tree,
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
    data.update(_team_folder_keys(resolved_folders))
    if resolved_folders.team:
        # views.py: how the team opens its sites and folders, over the person's own (apps/team/view_settings.py).
        data["team_view_settings"] = team_view_settings(user, resolved_folders).payload(
            json.decode(user.profile.view_settings)
        )
        data["team_saved"] = saved_stories(user).team_saved_payload()
        from apps.team import presence as team_presence
        from apps.team.story_state import _unix as _team_unix
        from apps.team.while_away import away_hours_for

        data["team_presence"] = team_presence.active_presence(accounts)
        data["team_presence_hidden"] = bool(accounts.seat.presence_hidden)
        data["team_away_since"] = _team_unix(accounts.seat.away_since)
        data["team_away_hours"] = away_hours_for(accounts.seat)
        if accounts.seat.team.schedules_since is not None:
            from apps.team.handoffs import active_handoffs_for_viewer

            visible_folder_ids = [
                info["id"] for info in resolved_folders.team.folders.values() if info.get("id") is not None
            ]
            data["team_handoffs"] = active_handoffs_for_viewer(accounts.seat.team, visible_folder_ids)
            if resolved_folders.team.time_off:
                data["team_time_off"] = resolved_folders.team.time_off
    return data


def _add_team_mutes(accounts, feeds, user_subs):
    """Give each muted team site in a feed list's feeds team_muted_by, who muted it for the team and when
    ({"user_id", "username", "date"}), when a teammate did (apps/team/site_settings.py). One query, made only when a
    team site in the list is muted."""
    muted_team_sites = [
        sub.feed_id for sub in user_subs if not sub.active and accounts.is_team_site(sub.feed_id)
    ]
    if not muted_team_sites:
        return
    for feed_id, muted_by in accounts.site_mutes(muted_team_sites).items():
        if feed_id in feeds:
            feeds[feed_id]["team_muted_by"] = muted_by


def _recount(user, sub):
    """Count a subscription listed for this User again. A team site's subscription is its team owner's
    (apps/team/accounts.py), counted as the owner even when the owner hasn't been seen for longer than their unread
    window, since teammates read it."""
    sub.calculate_feed_scores(silent=True, force=sub.user_id != user.pk)


def _team_folder_keys(resolved_folders):
    """The feed list's team keys for a teammate, each team folder by flat path, the team sites this person can see
    with their most shared read mode, for each of those in a shared folder everyone whose read state of it is the
    team's, through folders this person can't see too, so a client can say how many teammates a mark as read
    reaches, and for each in a read receipts folder everyone whose reads of it the team records, so a story list can
    say how many of them read a story, "3 of 5 read" (apps/team/folders.py TeamOverlay). A site in a personal folder
    alone is in none of them. team_site_modes names every team site this person sees in any mode, a site in personal
    folders alone among them, with its mode, for whatever asks whether a site is the team's for its training, mutes,
    settings and relevance. An account on no team gets none of them."""
    if not resolved_folders.team:
        return {}
    return {
        "team_folders": resolved_folders.team.folders,
        "team_sites": resolved_folders.team.site_modes,
        "team_site_readers": resolved_folders.team.site_readers,
        "team_site_receivers": resolved_folders.team.site_receivers,
        "team_site_modes": resolved_folders.team.every_site_mode(),
    }


@json.json_view
def load_feed_favicons(request):
    user = get_user(request)
    feed_ids = request.GET.getlist("feed_ids") or request.GET.getlist("feed_ids[]")

    if not feed_ids:
        feed_ids = site_accounts(user).subscribed_feed_ids(active=True)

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
    resolved_folders = resolve_folders(user, usf=folders or False)
    # views.py: a teammate's team sites are their team owner's subscriptions (apps/team/accounts.py).
    accounts = site_accounts(user)

    # Include expired muted feeds alongside active feeds so they get auto-unmuted
    expired_mutes = Q(active=False, mute_expires_at__isnull=False, mute_expires_at__lte=now)
    active_or_expired = Q(active=True) | expired_mutes
    user_subs = accounts.subscriptions(active_or_expired, select_feed=True)
    notifications = feed_notifications(user)
    # views.py: only the person's own sites come back on when none of theirs are active, whatever their team
    # follows. The team's rows are read again with their expired mutes, which are still muted here.
    if folders and not any(sub.user_id == user.pk and team_row_of(sub) is sub for sub in user_subs):
        folders.auto_activate()
        user_subs = accounts.subscriptions(active_or_expired, select_feed=True)

    _unmute_expired_mutes(request, user, user_subs, now)
    # views.py: read once the expired mutes are lifted, so a site that came back on is listed only as active.
    if include_inactive:
        inactive_subs = accounts.subscriptions(select_feed=True, active=False)
    for sub in user_subs:
        # views.py: an expired mute the limit had no room for stays muted, so it isn't listed with the active sites.
        if not sub.active:
            continue

        pk = sub.feed_id
        if update_counts and sub.needs_unread_recalc:
            _recount(user, sub)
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
    if folders or resolved_folders.team:
        flat_folders = resolved_folders.flatten_folders(feeds=feeds)
        flat_folders_with_inactive = resolved_folders.flatten_folders(
            feeds=feeds, inactive_feeds=inactive_feeds
        )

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
    # views.py: a teammate's count holds the team's saves on the team sites they see (apps/team/saves.py).
    starred_counts, starred_count = saved_stories(user).counts(starred_counts, starred_count)

    categories = None
    if not user_subs:
        categories = MCategory.serialize()

    saved_searches = MSavedSearch.user_searches(user.pk)
    dashboard_rivers = MDashboardRiver.get_user_rivers(user.pk)

    folder_icons = MFolderIcon.get_folder_icons_for_user(user.pk)
    folder_icons_dict = resolved_folders.folder_icons({fi.folder_title: fi.to_json() for fi in folder_icons})

    # views.py: a team site's icon and a team folder's auto mark read setting are the team's (apps/team/accounts.py).
    feed_icons_dict = accounts.feed_icons()
    folder_auto_mark_read_dict = accounts.folder_auto_mark_read(resolved_folders)
    if include_inactive:
        _add_team_mutes(accounts, inactive_feeds, inactive_subs)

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
    data.update(_team_folder_keys(resolved_folders))
    if resolved_folders.team:
        data["team_saved"] = saved_stories(user).team_saved_payload()
        from apps.team import presence as team_presence
        from apps.team.story_state import _unix as _team_unix
        from apps.team.while_away import away_hours_for

        data["team_presence"] = team_presence.active_presence(accounts)
        data["team_presence_hidden"] = bool(accounts.seat.presence_hidden)
        data["team_away_since"] = _team_unix(accounts.seat.away_since)
        data["team_away_hours"] = away_hours_for(accounts.seat)
        if accounts.seat.team.schedules_since is not None:
            from apps.team.handoffs import active_handoffs_for_viewer

            visible_folder_ids = [
                info["id"] for info in resolved_folders.team.folders.values() if info.get("id") is not None
            ]
            data["team_handoffs"] = active_handoffs_for_viewer(accounts.seat.team, visible_folder_ids)
            if resolved_folders.team.time_off:
                data["team_time_off"] = resolved_folders.team.time_off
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
        # views.py: a teammate's team sites too, counted on their team owner's subscriptions (apps/team/accounts.py).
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

    sub_feed_ids = site_accounts(user).subscribed_feed_ids(active=True)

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


def refresh_feed(request, feed_id):
    start = time.time()
    user = get_user(request)
    feed = get_object_or_404(Feed, pk=feed_id)
    if not FeedCredential.can_read(feed, request.user):
        raise Http404

    from utils.twitter_fetcher import is_x_host, x_refresh_caller_check

    if is_x_host(feed.feed_address):
        x_error, x_caller_id = x_refresh_caller_check(request, feed)
        if not x_error:
            feed = feed.update(force=True, compute_scores=False, requesting_user_id=x_caller_id)
    else:
        feed = feed.update(force=True, compute_scores=False)
    # An unsubscribed user can still refresh a feed, there are just no scores to
    # recalculate. load_single_feed below already handles a missing subscription.
    # views.py: a team site's subscription is the team owner's (apps/team/accounts.py), counted as the owner, or the
    # person's own read state of it in a read receipts or personal folder, counted with the team's training.
    usersub = site_accounts(user).read_subscription(feed)
    if usersub:
        usersub.calculate_feed_scores(silent=False, force=usersub.user_id != user.pk)

    logging.user(request, "~FBRefreshing feed: %s" % feed)
    MAnalyticsLoader.add(page_load=time.time() - start)

    return load_single_feed(request, feed_id)


def get_prompt_scores_or_queue(
    user, stories, feed_ids, folder_feed_ids=None, include_global=True, sent_folder_paths=None
):
    """Read cached AI prompt classifier scores (cache-read-only).

    user is the account whose prompts score these stories: for a team's sites the team owner, whose global prompts
    score none of them (include_global=False, apps/analyzer/models.py ClassifierContext). sent_folder_paths are then
    the team folders the reader sees, the only folders a story's details may name: a folder prompt on another of the
    team's folders still scores the story, so its score agrees with the site's count, and is left out of its details,
    as the classifiers payload leaves it out (get_classifiers_for_user).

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
        user.pk, list(stories_by_feed.keys()), folder_feed_ids=folder_feed_ids, include_global=include_global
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
            sent = sent_folder_paths is None or prompt.feed_id or prompt.folder_id in sent_folder_paths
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
                        if sent:
                            prompt_details[sh].append(
                                {
                                    "prompt": prompt.prompt,
                                    "score": effective_score,
                                    "include_images": prompt.include_images,
                                }
                            )

    return {"scores": prompt_scores, "details": dict(prompt_details)}


def prompt_scores_by_context(contexts, stories, feed_ids):
    """get_prompt_scores_or_queue for a river's stories, each read with the prompts of the training that scores it
    (apps/team/accounts.py ClassifierContexts): the person's own, or for team sites the team owner's."""
    prompt_data = {"scores": {}, "details": {}}
    for context, context_feed_ids in contexts.groups(feed_ids):
        context_stories = [story for story in stories if contexts.for_feed(story["story_feed_id"]) is context]
        context_data = get_prompt_scores_or_queue(
            context.user,
            context_stories,
            feed_ids=context_feed_ids,
            folder_feed_ids=context.folder_feed_ids,
            include_global=not context.team,
            sent_folder_paths=context.sent_folder_paths,
        )
        prompt_data["scores"].update(context_data["scores"])
        prompt_data["details"].update(context_data["details"])
    return prompt_data


def read_window_profile(user, usersub):
    """The profile whose unread window a site is read with for user: that of the account its subscription belongs
    to, the team owner's for a teammate's team site (apps/team/accounts.py), the team's for a teammate's own read state
    of one (apps/reader/models.py team_window_user), or user's own."""
    window_user = team_window_user(usersub, user.pk) if usersub else None
    return window_user.profile if window_user is not None else user.profile


def single_feed_unread_hashes(user, usersub):
    # views.py: a team site's unread stories are the team owner's, read with the owner's unread window.
    default_cutoff = read_window_profile(user, usersub).unread_cutoff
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
def load_single_feed(request, feed_id):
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
        raise Http404

    # views.py: a team site in a team folder the person sees is read through the team owner's subscription
    # (apps/team/accounts.py), with the owner's read state, unread window and training. Any other site is the
    # person's own, followed or not.
    accounts = site_accounts(user)
    if page == 1 and accounts.team_id is not None and request.GET.get("team_place"):
        from apps.team import presence as team_presence

        team_presence.note_place(accounts, request.GET.get("team_place"))
    usersub = accounts.read_subscription(feed)
    # views.py: the account whose unread window this site is read with.
    window_profile = read_window_profile(user, usersub)
    # views.py: order=relevance (apps/relevance/order.py) for an account with the plan, on a site it reads. Anyone
    # else, a search, saved stories and a filter view are served the order they would be without it, Newest first.
    relevance = relevance_list(
        user,
        order,
        request.GET,
        [feed.pk],
        "feed",
        ignored=bool(
            not usersub
            or query
            or read_filter == "starred"
            or (classifier_filter_type and classifier_filter_value)
        ),
    )
    order = relevance.order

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

    # Synchronous insta-fetch for try-feed mode, triggered by the frontend poll.
    # First request returns fast (showing banners / "fetching" indicator), then
    # poll_for_fetch_completion sends insta_fetch=1 to trigger the actual fetch.
    insta_fetch = is_true(request.GET.get("insta_fetch", False))
    if (
        insta_fetch
        and not usersub
        and (
            not feed.fetched_once
            or feed.last_update < datetime.datetime.utcnow() - datetime.timedelta(days=1)
        )
    ):
        original_title = feed.feed_title
        from utils.twitter_fetcher import is_x_host, x_refresh_caller_check

        if is_x_host(feed.feed_address):
            x_error, x_caller_id = x_refresh_caller_check(request, feed)
            if not x_error:
                feed = feed.update(
                    force=True,
                    compute_scores=False,
                    verbose=True,
                    requesting_user_id=x_caller_id,
                )
        else:
            feed = feed.update(force=True, compute_scores=False, verbose=True)
        feed = Feed.get_by_id(feed.pk if feed else feed_id)
        # RSS fetch may overwrite a good title (from PopularFeed) with a generic
        # one like "search results". Restore from PopularFeed if available.
        if feed and feed.feed_title != original_title:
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
            read_filter, date_filter_start_utc, date_filter_end_start_utc, window_profile.unread_cutoff
        )

        # Calculate cutoff date based on auto_mark_read_days setting (for archive users)
        default_cutoff = window_profile.unread_cutoff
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
            # views.py: on a team site, the team's saves beside the person's own (apps/team/saves.py).
            mstories = (
                saved_stories(user)
                .objects(distinct=True, story_feed_id=feed_id)
                .order_by("%sstarred_date" % ("-" if order == "newest" else ""))[
                    offset : offset + effective_limit
                ]
            )
            stories = Feed.format_stories(mstories)
            has_more = len(stories) >= effective_limit
        elif relevance.served:
            _, _, mstories, has_more = relevance.page(
                [usersub],
                [usersub.feed_id],
                read_filter,
                date_filter_start_utc,
                date_filter_end_utc,
                limit,
                accounts,
                "feed_request",
                read_states=False,
            )
            stories = Feed.format_stories(mstories)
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
                accounts=accounts,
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

    # Get intelligence classifier for user. views.py: a team site's is the team's, read on the team owner's account
    # (apps/team/accounts.py classifier_contexts), the training its count is scored with. The site training and,
    # with folder or global training, the scoped classifiers and the folders they need (Premium Archive).
    contexts = accounts.classifier_contexts(
        [], [feed.pk], feed_id=feed_id if usersub and usersub.is_trained else None
    )
    context = contexts.for_feed(feed.pk)
    folder_feed_ids = context.folder_feed_ids
    hidden_text_filters = HiddenTextFilters.for_user(user)
    classifiers = context.classifiers_for_feed(
        feed_id, classifier_hidden_texts=hidden_text_filters.classifiers_for_feed(feed.pk)
    )
    checkpoint3 = time.time()

    story_read_filter = "all" if query else read_filter
    unread_story_hashes = []
    team_highlighted_by = {}
    team_notes_by = {}
    if stories:
        if story_read_filter == "all" and usersub:
            unread_story_hashes = single_feed_unread_hashes(user, usersub)
        story_hashes = [story["story_hash"] for story in stories if story["story_hash"]]
        starred_stories = (
            saved_stories(user)
            .objects(story_feed_id=feed.pk, story_hash__in=story_hashes)
            .hint([("user_id", 1), ("story_hash", 1)])
        )
        shared_story_hashes = MSharedStory.check_shared_story_hashes(user.pk, story_hashes)
        shared_stories = []
        if shared_story_hashes:
            shared_stories = (
                MSharedStory.objects(user_id=user.pk, story_hash__in=shared_story_hashes)
                .hint([("story_hash", 1)])
                .only("story_hash", "shared_date", "comments", "quote")
            )
        starred_stories = saved_stories(user).by_hash(starred_stories)
        shared_stories = dict(
            [
                (
                    story.story_hash,
                    dict(shared_date=story.shared_date, comments=story.comments, quote=story.quote),
                )
                for story in shared_stories
            ]
        )
        saved_stories(user).attach_saved_by(stories, saved_stories(user).saved_by(starred_stories.values()))
        team_highlighted_by = saved_stories(user).highlighted_by(starred_stories.values())
        team_notes_by = saved_stories(user).notes_by(starred_stories.values())

    checkpoint4 = time.time()

    # Check if user wants YouTube captions enabled
    user_preferences = json.decode(user.profile.preferences)
    youtube_captions_enabled = user_preferences.get("youtube_captions", False)

    # AI prompt classifiers (cached in Redis, async classification for uncached)
    prompt_data = get_prompt_scores_or_queue(
        context.user,
        stories,
        feed_ids=[feed_id],
        folder_feed_ids=folder_feed_ids,
        include_global=not context.team,
        sent_folder_paths=context.sent_folder_paths,
    )

    for story in stories:
        # Calculate intelligence BEFORE deleting story content (text classifier needs it)
        story["intelligence"] = context.intelligence(
            story, prompt_score=prompt_data["scores"].get(story["story_hash"], 0), feed=feed
        )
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
            if not window_profile.is_archive and story["story_date"] < window_profile.unread_cutoff:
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

    # views.py: who on the team read each story of a team site and when (apps/team/reads.py), for a teammate, and
    # the names of those readers who have left the team, whom the feed list no longer names.
    former_readers = accounts.attach_team_reads(stories)
    # views.py: the team's state of each story of a team site the person sees, its claim, assignment, status, must
    # read and reactions (apps/team/story_state.py), and the names of anyone in it who has left the team.
    former_readers = accounts.attach_team_stories(stories, former_readers)
    # views.py: who on the team made each highlight of the team's saves on the page (apps/team/saves.py), and the
    # names of those makers who have left the team.
    former_readers = saved_stories(user).attach_highlighted_by(stories, team_highlighted_by, former_readers)
    former_readers = saved_stories(user).attach_notes_by(stories, team_notes_by, former_readers)
    # views.py: the More like this or Less like this on each story, under the taste that ranks its site
    # (apps/relevance/feedback.py), for an account with relevance, and in relevance order the page's stories marked
    # served in their groups, in the same round trip (apps/relevance/order.py RelevanceList.shown_marks).
    attach_relevance_votes(user, stories, also=relevance.shown_marks(stories))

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
            # views.py: relevance order hides nothing; a story training hides is in its bottom tier.
            if story["score"] >= 0 or relevance.served:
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

                classifiers_context = dict(
                    unread_feed_story_hashes=unread_story_hashes,
                    read_filter=read_filter,
                )
                include_expanded = user_prefs.get("cluster_preview_style") == "expanded"
                cluster_mode = user_prefs.get("cluster_mode", "related")
                # views.py: a story of another site in a cluster with one on the page is scored with the training of
                # its own site, as in the river: the team's for a team site, the person's own for any other.
                stories = apply_clustering_to_stories(
                    stories,
                    user,
                    classifiers_context=classifiers_context,
                    include_expanded_data=include_expanded,
                    cluster_mode=cluster_mode,
                    member_classifiers=lambda site_id: contexts.serving(site_id).clustering_context(),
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
    if former_readers:
        data["team_former_readers"] = former_readers
    relevance.respond(data)
    if dupe_feed_id:
        data["dupe_feed_id"] = dupe_feed_id
    if not usersub:
        data.update(feed.canonical())
        # Override bad DB title with PopularFeed title for try-feeds
        if not data.get("feed_title") or data["feed_title"] in ("[Untitled]", "Untitled"):
            from apps.discover.models import PopularFeed as PopularFeedModel

            pf = PopularFeedModel.objects.filter(feed_id=feed.pk).first()
            if pf and pf.title:
                data["feed_title"] = pf.title
                if feed.feed_title != pf.title:
                    feed.feed_title = pf.title
                    feed.save(update_fields=["feed_title"])
    # Signal frontend to poll for fetch completion on stale/unfetched try-feeds
    if not usersub and (
        not feed.fetched_once or feed.last_update < datetime.datetime.utcnow() - datetime.timedelta(days=1)
    ):
        data["not_yet_fetched"] = True
        data["fetched_once"] = False
        data["stories"] = []
    # Always include fetched_once when insta_fetch is requested so the frontend
    # poll_for_fetch_completion can terminate for subscribed feeds too
    elif insta_fetch:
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
    team_board = is_true(request.GET.get("team", False))
    untagged = is_true(request.GET.get("untagged", False))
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
    # views.py: a teammate's saved stories hold the team's saves on the team sites they see (apps/team/saves.py).
    saves = saved_stories(user)
    if team_board and not saves.team_id:
        return dict(code=-1, reason="not_found", stories=[], user_profiles=[], feeds={})

    # Normalize date filters from user timezone to UTC
    date_filter_start_utc, date_filter_end_utc, date_filter_end_start_utc = normalize_date_filters(
        date_filter_start, date_filter_end, user.profile.timezone
    )

    # Auto-switch from unread to all if date filter extends beyond unread cutoff
    read_filter = adjust_read_filter_for_date_range(
        read_filter, date_filter_start_utc, date_filter_end_start_utc, user.profile.unread_cutoff
    )

    saves_qs = (
        (lambda **f: saves.board_objects(**f))
        if team_board
        else (lambda **f: saves.objects(distinct=True, **f))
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
                whose=saves.board_query() if team_board else saves.whose(),
            )
        else:
            stories = []
            message = "You must be a premium subscriber to search."
    elif highlights:
        if user.profile.is_premium:
            mstories_query = saves_qs(
                highlights__exists=True, __raw__={"$where": "this.highlights.length > 0"}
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
            mstories_query = saves_qs(user_tags__contains=tag)
            if date_filter_start_utc:
                mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
            if date_filter_end_utc:
                mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
            mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
            stories = Feed.format_stories(mstories)
        else:
            stories = []
            message = "You must be a premium subscriber to read saved stories by tag."
    elif untagged and team_board:
        mstories_query = saves_qs(
            __raw__={"$or": [{"user_tags": {"$exists": False}}, {"user_tags": []}, {"user_tags": None}]}
        )
        if date_filter_start_utc:
            mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
        if date_filter_end_utc:
            mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
        mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
        stories = Feed.format_stories(mstories)
    elif story_hashes:
        limit = 100
        mstories_query = saves_qs(story_hash__in=story_hashes)
        if date_filter_start_utc:
            mstories_query = mstories_query.filter(starred_date__gte=date_filter_start_utc)
        if date_filter_end_utc:
            mstories_query = mstories_query.filter(starred_date__lt=date_filter_end_utc)
        mstories = mstories_query.order_by("%sstarred_date" % order_by)[offset : offset + limit]
        stories = Feed.format_stories(mstories)
    else:
        mstories_query = saves_qs()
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
    team_saves = saves.team_saves_for(stories, board_only=team_board)
    saves.attach_saved_by(stories, saves.saved_by(team_saves))
    # views.py: who on the team made each highlight of the team's saves listed (apps/team/saves.py), and the names of
    # those makers who have left the team.
    former_readers = saves.attach_highlighted_by(stories, saves.highlighted_by(team_saves), {})
    former_readers = saves.attach_notes_by(stories, saves.notes_by(team_saves), former_readers)

    # views.py: the team sites in team folders the person sees are theirs to read, through the team owner's
    # subscriptions and read state (apps/team/accounts.py).
    accounts = site_accounts(user)
    story_hashes = [story["story_hash"] for story in stories]
    story_feed_ids = list(set(s["story_feed_id"] for s in stories))
    usersub_ids = accounts.subscribed_feed_ids(feed__pk__in=story_feed_ids)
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

    # views.py: the team's state of each saved story of a team site the person sees (apps/team/story_state.py), read
    # once a merged site's saves name the site they were merged into, and the names of anyone in it who has left the
    # team, as the other story lists give them.
    former_readers = accounts.attach_team_stories(stories, former_readers)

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

    # Look up actual read status for starred stories from Redis, a team site's in the team's read state
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    story_hash_list = [s["story_hash"] for s in stories]
    if story_hash_list:
        pipeline = r.pipeline()
        for sh in story_hash_list:
            pipeline.sismember("RS:%s" % accounts.read_user_id(sh), sh)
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

    data = {
        "stories": stories,
        "user_profiles": user_profiles,
        "feeds": list(unsub_feeds.values()) if version == 2 else unsub_feeds,
        "message": message,
    }
    if former_readers:
        data["team_former_readers"] = former_readers
    if team_board:
        data["team_saved"] = saves.team_saved_payload()
    return data


@json.json_view
def starred_story_hashes(request):
    user = get_user(request)
    include_timestamps = is_true(request.GET.get("include_timestamps", False))

    # views.py: a teammate's hold the team's saves on the team sites they see (apps/team/saves.py).
    mstories = (
        saved_stories(user)
        .objects(distinct=True)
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
        user = User.objects.select_related("profile").get(pk=user_id)
        owner_token = user.profile.secret_token
    except (User.DoesNotExist, Profile.DoesNotExist):
        return None
    if not owner_token or not constant_time_compare(secret_token or "", owner_token):
        return None
    return user


def starred_stories_rss_feed(request, user_id, secret_token):
    return starred_stories_rss_feed_tag(request, user_id, secret_token, tag_slug=None)


def starred_stories_rss_feed_tag(request, user_id, secret_token, tag_slug):
    user = get_private_feed_owner(user_id, secret_token)
    if not user:
        return HttpResponseForbidden()
    # views.py: a teammate's feeds list the saves they see when the feed is fetched, their own and the team's on the
    # team sites they see, as their saved list does, and a tag's feed is the one at the address their counts give
    # that tag, the team's tags among them (apps/team/saves.py). Every other account's list its own saves.
    saves = saved_stories(user)

    if saves.through_team:
        starred_counts, starred_count = saves.counts(
            *MStarredStoryCounts.user_counts(user.pk, include_total=True)
        )
        if tag_slug:
            tag_counts = saves.feed_count(starred_counts, tag_slug)
            if tag_counts is None:
                raise Http404
    elif tag_slug == "_highlights":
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

    if saves.through_team:
        if tag_slug and tag_counts.is_highlights:
            filters = dict(highlights__exists=True, __raw__={"$where": "this.highlights.length > 0"})
        elif tag_slug:
            filters = dict(user_tags__contains=tag_counts.tag)
        else:
            filters = {}
        starred_stories = saves.objects(distinct=True, **filters).order_by("-starred_date").limit(25)
    elif tag_slug and tag_counts.is_highlights:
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
    # Before the cache, since the cached feed links to itself with the owner's token.
    # The profile comes with the account, so the team folder checks below cost no query of their own.
    user = get_private_feed_owner(user_id, secret_token)
    if not user:
        return HttpResponseForbidden()

    # Check cache first (60 second TTL). The key carries the team folders the account sees now
    # (apps/team/folders.py), so a copy made from a team folder is not served once it is no longer theirs to see.
    cache_key = f"folder_rss:{user_id}:{folder_slug}:{unread_filter}:{team_folders_stamp(user)}"
    cached_response = cache.get(cache_key)
    if cached_response:
        return HttpResponse(cached_response, content_type="application/rss+xml")

    domain = Site.objects.get_current().domain
    date_hack_2023 = datetime.datetime.now() > datetime.datetime(2023, 7, 1)
    resolved_folders = resolve_folders(user)
    if not resolved_folders.personal and not resolved_folders.team:
        raise Http404
    feed_ids, folder_title = resolved_folders.feed_ids_under_folder_slug(folder_slug)
    if not folder_title:
        raise Http404

    # views.py: the sites of a team folder are read through the team owner's subscriptions, with the team's read
    # state and training (apps/team/accounts.py).
    accounts = site_accounts(user)
    usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=feed_ids, accounts=accounts)
    if feed_ids and ((user.profile.is_archive and date_hack_2023) or (not date_hack_2023)):
        params = {
            "user_id": user.pk,
            "feed_ids": feed_ids,
            "offset": 0,
            "limit": 20,
            "order": "newest",
            "read_filter": "all",
            "cache_prefix": "RSS:",
            "accounts": accounts,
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
    contexts = accounts.classifier_contexts(
        found_trained_feed_ids, found_feed_ids, resolved_folders=resolved_folders
    )
    for story in stories:
        story["intelligence"] = contexts.for_feed(story["story_feed_id"]).intelligence(story)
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
        # views.py: a team site carries the title the team gave it, on the team owner's subscription.
        usersub = accounts.subscription(feed)
        if usersub and usersub.user_title:
            feed_title = usersub.user_title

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
    # views.py: the person's own read stories, which include stories of the team sites they read, held on the team
    # owner's account (apps/team/accounts.py).
    accounts = site_accounts(user)

    if query:
        if user.profile.is_premium:
            user_search = MUserSearch.get_user(user.pk)
            user_search.touch_search_date()
            # Search ES for matching stories across the user's subscribed feeds
            search_feed_ids = feed_ids
            if not search_feed_ids:
                search_feed_ids = accounts.subscribed_feed_ids()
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
    usersub_ids = accounts.subscribed_feed_ids(feed__pk__in=story_feed_ids)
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
    saves = saved_stories(user)
    starred_stories = saves.objects(story_hash__in=story_hashes).hint([("user_id", 1), ("story_hash", 1)])
    starred_stories = saves.by_hash(starred_stories)
    saves.attach_saved_by(stories, saves.saved_by(starred_stories.values()))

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


def prune_missing_river_story_hashes(user_id, story_hashes, accounts=None):
    """Drop story hashes whose stories are gone from the site's indexes and from the unread caches they were read
    from: user_id's, or for a team site the team owner's, whose subscription the river read it through (accounts,
    the request's apps/team/accounts.py SiteAccounts)."""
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
        # views.py: the account whose subscription holds the site, and the person's own read state of it where they
        # keep one in a read receipts or personal folder, whichever the river read (apps/team/accounts.py).
        if accounts is None:
            read_user_ids = [user_id]
        else:
            read_user_ids = list(
                dict.fromkeys([accounts.state_user_id(story_hash), accounts.read_user_id(story_hash)])
            )
        for read_user_id in read_user_ids:
            pipeline.zrem(f"zU:{read_user_id}:{feed_id}", story_hash)
            pipeline.zrem(f"uU:{read_user_id}:{feed_id}", story_hash)
            pipeline.zrem(f"uU:{read_user_id}", story_hash)

    pipeline.execute()


def load_existing_mstories(
    user_id, story_hashes, unread_feed_story_hashes, story_date_order, limit, fetch_more=None, accounts=None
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
            prune_missing_river_story_hashes(user_id, missing_story_hashes, accounts=accounts)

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
    # views.py: the team sites among the river's sites, those in team folders the person sees, are read through the
    # team owner's subscriptions (apps/team/accounts.py), with the owner's read state, window and training.
    accounts = site_accounts(user)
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
    if page == 1 and accounts.team_id is not None and get_post.get("team_place"):
        from apps.team import presence as team_presence

        team_presence.note_place(accounts, get_post.get("team_place"))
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
    # views.py: order=relevance (apps/relevance/order.py) for an account with the plan. Anyone else, a search, saved
    # stories and a filter view are served the order they would be without it, Newest first for relevance. Stories
    # asked for by hash with a snapshot are new arrivals in it.
    relevance = relevance_list(
        user,
        order,
        get_post,
        feed_ids,
        "river",
        ignored=bool(
            query or read_filter == "starred" or (classifier_filter_type and classifier_filter_value)
        ),
        by_hash=bool(story_hashes),
    )
    order = relevance.order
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
            relevance.respond(data)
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
            usersubs = UserSubscription.subs_for_feeds(
                user.pk, feed_ids=feed_ids, read_filter="all", accounts=accounts
            )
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
                accounts=accounts,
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
                # views.py: on team sites, the team's saves beside the person's own (apps/team/saves.py).
                mstories = saved_stories(user).objects(
                    distinct=True,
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
                mstories = (
                    saved_stories(user)
                    .objects(distinct=True, story_feed_id__in=feed_ids)
                    .order_by("%sstarred_date" % ("-" if order == "newest" else ""))[
                        offset : offset + effective_limit
                    ]
                )
                has_more = len(mstories) >= effective_limit
            stories = Feed.format_stories(mstories)
            unread_feed_story_hashes = None
        else:
            requested_feed_ids = list(feed_ids)
            if read_filter == "unread":
                cache_usersubs = UserSubscription.subs_for_feeds(
                    user.pk, feed_ids=requested_feed_ids, read_filter="all", accounts=accounts
                )
                cache_feed_ids = [sub.feed_id for sub in cache_usersubs]
            else:
                cache_feed_ids = []
            usersubs = UserSubscription.subs_for_feeds(
                user.pk,
                feed_ids=feed_ids,
                read_filter=read_filter,
                accounts=accounts,
                hidden_unread=relevance.served,
            )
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
                    accounts=accounts,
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
            elif relevance.served:
                story_hashes, unread_feed_story_hashes, mstories, has_more = relevance.page(
                    usersubs,
                    feed_ids,
                    read_filter,
                    date_filter_start_utc,
                    date_filter_end_utc,
                    limit,
                    accounts,
                    "river_request",
                    readable=cache_feed_ids,
                )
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
                    "accounts": accounts,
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
                    accounts=accounts,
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
        usersubs = UserSubscription.subs_for_feeds(
            user.pk, feed_ids=found_feed_ids, read_filter=read_filter, accounts=accounts
        )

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
            starred_stories = saved_stories(user).objects(story_hash__in=story_hashes)
        # views.py: one save a story, the person's own ahead of the team's, and who on the team saved it.
        starred_stories = saved_stories(user).by_hash(starred_stories).values()
        team_saved_by = saved_stories(user).saved_by(starred_stories)
        team_highlighted_by = saved_stories(user).highlighted_by(starred_stories)
        team_notes_by = saved_stories(user).notes_by(starred_stories)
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
        team_saved_by = {}
        team_highlighted_by = {}
        team_notes_by = {}
    saved_stories(user).attach_saved_by(stories, team_saved_by)

    # Intelligence classifiers for all feeds involved. views.py: the person's own for their sites, and for team sites
    # the team's, read on the team owner's account (apps/team/accounts.py classifier_contexts), the training their
    # counts are scored with.
    contexts = accounts.classifier_contexts(found_trained_feed_ids, found_feed_ids)
    hidden_text_filters = HiddenTextFilters.for_user(user)
    classifiers = {}
    for context, context_feed_ids in contexts.groups(found_feed_ids):
        classifiers.update(
            context.classifiers_by_feed(context_feed_ids, hidden_text_filters=hidden_text_filters)
        )
    checkpoint3 = time.time()

    # Just need to format stories
    nowtz = localtime_for_timezone(now, user.profile.timezone)

    # Check if user wants YouTube captions enabled
    user_preferences = json.decode(user.profile.preferences)
    youtube_captions_enabled = user_preferences.get("youtube_captions", False)

    # AI prompt classifiers (cached in Redis, async classification for uncached)
    prompt_data = prompt_scores_by_context(contexts, stories, found_feed_ids)

    # Look up actual read status for starred stories from Redis. views.py: a team site's read state is the team
    # owner's (apps/team/accounts.py read_user_id).
    if read_filter == "starred":
        r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        story_hash_list = [s["story_hash"] for s in stories]
        if story_hash_list:
            pipeline = r2.pipeline()
            for sh in story_hash_list:
                pipeline.sismember("RS:%s" % accounts.read_user_id(sh), sh)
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
        story["intelligence"] = contexts.for_feed(story["story_feed_id"]).intelligence(
            story, prompt_score=prompt_data["scores"].get(story["story_hash"], 0)
        )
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
            # views.py: relevance order hides nothing; a story training hides is in its bottom tier.
            if story["score"] >= 0 or relevance.served:
                new_stories.append(story)
            else:
                hidden_stories_removed += 1
        stories = new_stories

    # views.py: who on the team read each story of a team site and when (apps/team/reads.py), for a teammate, and
    # the names of those readers who have left the team, whom the feed list no longer names.
    former_readers = accounts.attach_team_reads(stories)
    # views.py: the team's state of each story of a team site the person sees, its claim, assignment, status, must
    # read and reactions (apps/team/story_state.py), and the names of anyone in it who has left the team.
    former_readers = accounts.attach_team_stories(stories, former_readers)
    # views.py: who on the team made each highlight of the team's saves on the page (apps/team/saves.py), and the
    # names of those makers who have left the team.
    former_readers = saved_stories(user).attach_highlighted_by(stories, team_highlighted_by, former_readers)
    former_readers = saved_stories(user).attach_notes_by(stories, team_notes_by, former_readers)
    # views.py: the More like this or Less like this on each story, under the taste that ranks its site
    # (apps/relevance/feedback.py), for an account with relevance, and in relevance order the page's stories marked
    # served in their groups, in the same round trip (apps/relevance/order.py RelevanceList.shown_marks).
    attach_relevance_votes(user, stories, also=relevance.shown_marks(stories))

    # Apply story clustering for authenticated users who have it enabled
    if request.user.is_authenticated:
        if user_preferences.get("story_clustering", True):
            from apps.statistics.models import MStatistics

            clustering_reads_disabled = MStatistics.get("clustering_reads_disabled")
            if not clustering_reads_disabled:
                from apps.clustering.models import apply_clustering_to_stories

                classifiers_context = dict(
                    unread_feed_story_hashes=unread_feed_story_hashes,
                    read_filter=read_filter,
                )
                include_expanded = user_preferences.get("cluster_preview_style") == "expanded"
                cluster_mode = user_preferences.get("cluster_mode", "related")
                # views.py: a story in a cluster with one on the page is scored with the training of its own site,
                # as the page's stories are: the team's for a team site, the person's own for any other.
                stories = apply_clustering_to_stories(
                    stories,
                    user,
                    classifiers_context=classifiers_context,
                    include_expanded_data=include_expanded,
                    cluster_mode=cluster_mode,
                    member_classifiers=lambda feed_id: contexts.serving(feed_id).clustering_context(),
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

    # views.py: new stories asked for by hash in a relevance order join it while they still hold their text, which the
    # relevance scorer's text training reads, and only on sites the person reads now (apps/relevance/order.py).
    relevance.arrive(stories, usersubs)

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
    if former_readers:
        data["team_former_readers"] = former_readers
    relevance.respond(data)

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

    # views.py: the same sites the river read, team sites included (apps/team/accounts.py), so its page caches,
    # which are the person's own, are the ones truncated.
    usersubs = UserSubscription.subs_for_feeds(
        user.pk, feed_ids=feed_ids, read_filter=read_filter, accounts=site_accounts(user)
    )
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

    # views.py: the apps' offline sync, team sites included with the team's read state and the team owner's unread
    # window (apps/team/accounts.py).
    story_hashes = UserSubscription.story_hashes(
        user.pk,
        feed_ids=feed_ids,
        order=order,
        read_filter=read_filter,
        include_timestamps=include_timestamps,
        group_by_feed=True,
        cutoff_date=user.profile.unread_cutoff,
        accounts=site_accounts(user),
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
    """Read back the originating view's state. Single-feed and Blurblog contexts use the all-stories list.

    A team site's read state is the team owner's (apps/team/accounts.py read_user_id), so a teammate's story of one is
    read back where the team reads it, on the owner's read markers and subscription with the owner's unread window,
    as the views that listed it read it. A blurblog's read state is the reader's own."""
    story_hash = request.GET.get("story_hash", "")
    if not MStory.RE_STORY_HASH.fullmatch(story_hash):
        raise Http404
    context = request.GET.get("read_context", "feed")
    accounts = site_accounts(request.user)
    if context == "explicit":
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        read = r.sismember(f"RS:{accounts.read_user_id(story_hash)}", story_hash)
    elif context == "feed":
        read = not UserSubscription.unread_story_hashes_for_story_hashes(
            request.user.pk, [story_hash], accounts=accounts
        )
    elif context == "single_feed":
        feed_id, _ = MStory.split_story_hash(story_hash)
        usersub = accounts.read_subscription(feed_id)
        if not usersub:
            read = True
        else:
            read = story_hash not in single_feed_unread_hashes(request.user, usersub)
            window_profile = read_window_profile(request.user, usersub)
            if not read and not window_profile.is_archive:
                # views.py: load_single_feed always marks stories outside this account's unread window read.
                read = (
                    MStory.objects(story_hash=story_hash, story_date__lt=window_profile.unread_cutoff)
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

    # views.py: for a teammate, the team sites they see in shared folders too, held on the team owner's subscriptions
    # (apps/team/accounts.py). Those are marked read forward only, and the team keeps what changed to undo and is
    # told (apps/team/reads.py TeamBulkRead).
    accounts = site_accounts(request.user)
    bulk = TeamBulkRead(accounts, TeamReadUndo.KIND_READ, days=days)
    infrequent = is_true(request.POST.get("infrequent", False))
    if accounts.team_id is None:
        feeds = UserSubscription.objects.filter(user=request.user)
        if infrequent:
            infrequent = request.POST.get("infrequent")
            feed_ids = Feed.low_volume_feeds(
                [usersub.feed.pk for usersub in feeds], stories_per_month=infrequent
            )
            feeds = UserSubscription.objects.filter(user=request.user, feed_id__in=feed_ids)
    else:
        # views.py: a team site whose read state the person keeps on their own is marked on theirs, started from the
        # team's first if it hasn't started (apps/team/read_rows.py).
        accounts.ensure_read_rows(accounts.own_read_feed_ids)
        feeds = [
            usersub
            for usersub in accounts.subscriptions()
            if usersub.user_id == request.user.pk or accounts.reads_with_team(usersub.feed_id)
        ]
        if infrequent:
            infrequent = request.POST.get("infrequent")
            feed_ids = set(
                Feed.low_volume_feeds([usersub.feed_id for usersub in feeds], stories_per_month=infrequent)
            )
            feeds = [usersub for usersub in feeds if usersub.feed_id in feed_ids]

    socialsubs = MSocialSubscription.objects.filter(user_id=request.user.pk)
    updated_feed_ids = []
    for subtype in [feeds, socialsubs]:
        for sub in subtype:
            if isinstance(sub, UserSubscription) and accounts.reads_with_team(sub.feed_id):
                if days == 0:
                    bulk.mark_read(sub)
                else:
                    bulk.mark_read_since(sub, read_date)
            elif days == 0:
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
        # views.py: a team owner's account also holds the manual unreads of team sites, which only the sites above
        # lose, so the owner's own sites are cleared one by one too.
        if infrequent or accounts.owner_id == request.user.pk:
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
    return dict(code=code, **bulk.finish())


@ajax_login_required
@json.json_view
def mark_story_as_read(request):
    story_ids = request.POST.getlist("story_id") or request.POST.getlist("story_id[]")
    try:
        feed_id = int(get_argument_or_404(request, "feed_id"))
    except ValueError:
        return dict(code=-1, errors=["You must pass a valid feed_id: %s" % request.POST.get("feed_id")])

    # views.py: a team site's stories are marked on the team owner's subscription, or on the person's own read state
    # of it in a read receipts or personal folder (apps/team/accounts.py).
    accounts = site_accounts(request.user)
    try:
        if accounts.serves_marks(feed_id):
            usersub = accounts.marking_subscription(feed_id)
        else:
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
        data = usersub.mark_story_ids_as_read(story_ids, request=request, accounts=accounts)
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
    # views.py: a team site's read state is the team owner's (apps/team/accounts.py read_user_id), so its stories are
    # checked, marked and announced there.
    accounts = site_accounts(request.user)
    # views.py: team_bulk makes a mark of many stories, such as a group of a list in relevance order, one bulk read
    # for the team: the team stories it turns from unread to read are kept to undo for 7 days, as a mark of whole
    # sites is (apps/team/reads.py TeamBulkRead.chosen_stories). An account on no team reads only the parameter.
    team_bulk = is_true(request.POST.get("team_bulk", False)) and accounts.team_id is not None
    if story_hashes:
        rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        p = rsh.pipeline()
        for story_hash in story_hashes:
            feed_id = story_hash.split(":")[0]
            read_user_id = accounts.read_user_id(story_hash)
            p.sismember("RS:%s" % read_user_id, story_hash)
            p.sismember("RS:%s:%s" % (read_user_id, feed_id), story_hash)
        results = p.execute()
        original_count = len(story_hashes)
        # Only skip if read in BOTH global and feed-specific sets
        already_read = [sh for i, sh in enumerate(story_hashes) if results[i * 2] and results[i * 2 + 1]]
        story_hashes = [
            sh for i, sh in enumerate(story_hashes) if not (results[i * 2] and results[i * 2 + 1])
        ]
        # views.py: a teammate reading a story the team has read already is one more of the people who read it. A bulk
        # read is nobody's reading of each story, so in one a team story read already records no reader.
        if team_bulk:
            already_read = [
                story_hash for story_hash in already_read if not accounts.reads_with_team(story_hash)
            ]
        # views.py: a story the person hadn't read, or a team story the team read before them, is their reading, which a
        # team bills a teammate for (apps/team/accounts.py note_reading). It is recorded before anything is marked, so
        # a failure leaves the stories unread for the client to send again. Of the stories read already, only those
        # whose readers the team records can be new to the person. A bulk read is nobody's reading.
        if not team_bulk and story_hashes:
            accounts.note_reading()
        elif not team_bulk:
            accounts.note_reading(
                story_hash for story_hash in already_read if accounts.records_reads(story_hash)
            )
        accounts.record_reads(already_read, last_read=False)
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
    read_times = {}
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
    # views.py: reads of a few seconds or more teach relevance the taste of whoever ranks each story's site
    # (apps/relevance/signals.py note_reads). An account without relevance is asked nothing.
    note_reads(request.user, read_times)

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

    # views.py: in a bulk read the team stories are marked as one (apps/team/reads.py TeamBulkRead.mark_stories_read),
    # and the rest of the stories as always.
    bulk = TeamBulkRead.chosen_stories(accounts, story_hashes) if team_bulk else None
    marked_alone = bulk.others if bulk else story_hashes
    if accounts.team_id:
        feed_ids, friend_ids = RUserStory.mark_story_hashes_read(
            request.user.pk, marked_alone, username=request.user.username, accounts=accounts
        )
        if bulk:
            # views.py: each site as a story hash names it, as RUserStory.mark_story_hashes_read gives the rest.
            bulk_feed_ids = [str(feed_id) for feed_id in bulk.mark_stories_read()]
            feed_ids += [feed_id for feed_id in bulk_feed_ids if feed_id not in feed_ids]
            # views.py: and the person's blurblogs that shared one of its stories are recounted below, as always.
            friend_ids += [friend_id for friend_id in bulk.friend_ids if friend_id not in friend_ids]
    else:
        # views.py: an account on no team marks its stories exactly as it always has.
        feed_ids, friend_ids = RUserStory.mark_story_hashes_read(
            request.user.pk, story_hashes, username=request.user.username
        )
    for read_user_id, read_hashes in accounts.split(marked_alone).items():
        read_profile = request.user.profile if read_user_id == request.user.pk else accounts.owner.profile
        if read_profile.is_archive:
            RUserUnreadStory.mark_read(read_user_id, read_hashes)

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
        if accounts.serves_marks(feed_id):
            usersubs = [usersub for usersub in [accounts.marking_subscription(feed_id)] if usersub]
        else:
            usersubs = UserSubscription.objects.filter(user=request.user.pk, feed=feed_id)
        if usersubs:
            usersub = usersubs[0]
            usersub.last_read_date = datetime.datetime.now()
            if not usersub.needs_unread_recalc:
                usersub.needs_unread_recalc = True
                usersub.save(update_fields=["needs_unread_recalc", "last_read_date"])
            else:
                usersub.save(update_fields=["last_read_date"])
            for channel in accounts.read_channels([feed_id]):
                r.publish(channel, "feed:%s" % feed_id)

    hash_count = len(story_hashes)
    # views.py: A reader rechecking now sees the committed marks and rebuilds any affected unread cache. Everyone told
    # a team story was read (read_channels) is told this of the stories they were told of, so a teammate's client
    # rechecks too, where the team reads the story: on the owner's subscription, flagged above.
    invalidated = {}
    for story_hash in story_hashes:
        for channel in accounts.read_channels([story_hash]):
            invalidated.setdefault(channel, []).append(story_hash)
    for channel, channel_hashes in invalidated.items():
        r.publish(channel, "story:invalidate:" + ",".join(channel_hashes))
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

    # views.py: a bulk read keeps its undo and tells the team once its stories are marked, and answers team_undo_id
    # and teammates as a mark of whole sites does (apps/team/reads.py TeamBulkRead.finish).
    undo = bulk.finish() if bulk else {}
    return dict(code=1, story_hashes=story_hashes, feed_ids=feed_ids, friend_user_ids=friend_ids, **undo)


@ajax_login_required
@json.json_view
def mark_feed_stories_as_read(request):
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    feeds_stories = request.POST.get("feeds_stories", "{}")
    feeds_stories = json.decode(feeds_stories)
    data = {"code": -1, "message": gettext("Nothing was marked as read")}
    # views.py: a team site's stories are marked on the team owner's subscription (apps/team/accounts.py).
    accounts = site_accounts(request.user)

    for feed_id, story_ids in list(feeds_stories.items()):
        try:
            feed_id = int(feed_id)
        except ValueError:
            continue
        try:
            if accounts.serves_marks(feed_id):
                usersub = accounts.marking_subscription(feed_id)
                if not usersub:
                    raise UserSubscription.DoesNotExist
            else:
                usersub = UserSubscription.objects.select_related("feed").get(user=request.user, feed=feed_id)
            data = usersub.mark_story_ids_as_read(story_ids, request=request, accounts=accounts)
        except UserSubscription.DoesNotExist:
            return dict(code=-1, error="You are not subscribed to this feed_id: %d" % feed_id)
        except Feed.DoesNotExist:
            duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
            try:
                if not duplicate_feed:
                    raise Feed.DoesNotExist
                usersub = UserSubscription.objects.get(user=request.user, feed=duplicate_feed[0].feed)
                data = usersub.mark_story_ids_as_read(story_ids, request=request, accounts=accounts)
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
    # views.py: a team site's story read through a blurblog is read for the team (apps/team/accounts.py).
    accounts = site_accounts(request.user)

    for social_user_id, feeds in list(users_feeds_stories.items()):
        for feed_id, story_ids in list(feeds.items()):
            feed_id = int(feed_id)
            try:
                socialsub = MSocialSubscription.objects.get(
                    user_id=request.user.pk, subscription_user_id=social_user_id
                )
                data = socialsub.mark_story_ids_as_read(
                    story_ids, feed_id, request=request, accounts=accounts
                )
            except OperationError as e:
                code = -1
                errors.append("Already read story: %s" % e)
            except MSocialSubscription.DoesNotExist:
                MSocialSubscription.mark_unsub_story_ids_as_read(
                    request.user.pk, social_user_id, story_ids, feed_id, request=request, accounts=accounts
                )
            except Feed.DoesNotExist:
                duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
                if duplicate_feed:
                    try:
                        socialsub = MSocialSubscription.objects.get(
                            user_id=request.user.pk, subscription_user_id=social_user_id
                        )
                        data = socialsub.mark_story_ids_as_read(
                            story_ids, duplicate_feed[0].feed.pk, request=request, accounts=accounts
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
    # views.py: a team site's story is marked unread on the team owner's subscription (apps/team/accounts.py).
    accounts = site_accounts(request.user)

    try:
        if accounts.serves_marks(feed_id):
            usersub = accounts.marking_subscription(feed_id)
            if not usersub:
                raise UserSubscription.DoesNotExist
        else:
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
    # views.py: a hash of another site finds that site's story, which is not this site's to mark unread on the
    # account it is read through (apps/team/accounts.py site_story_ids).
    if story and not accounts.site_story_ids(feed_id, [story.story_hash]):
        story = None

    if not story:
        logging.user(request, "~FY~SBUnread~SN story in feed: %s (NOT FOUND)" % (feed))
        return dict(code=-1, message=gettext("Story not found."))

    message = RUserStory.story_can_be_marked_unread_by_user(story, request.user)
    if message:
        data["code"] = -1
        data["message"] = message
        return data

    if usersub:
        data = usersub.invert_read_stories_after_unread_story(story, request, accounts=accounts)

    social_subs = MSocialSubscription.mark_dirty_sharing_story(
        user_id=request.user.pk, story_feed_id=feed_id, story_guid_hash=story.guid_hash
    )
    dirty_count = social_subs and social_subs.count()
    dirty_count = ("(%s social_subs)" % dirty_count) if dirty_count else ""
    RUserStory.mark_story_hash_unread(request.user, story_hash=story.story_hash, accounts=accounts)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    for channel in accounts.read_channels([feed_id]):
        r.publish(channel, "feed:%s" % feed_id)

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
    # views.py: a team site's story is marked unread on the team owner's subscription (apps/team/accounts.py).
    accounts = site_accounts(request.user)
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
        if accounts.serves_marks(feed_id):
            usersubs = [usersub for usersub in [accounts.marking_subscription(feed_id)] if usersub]
        else:
            usersubs = UserSubscription.objects.filter(user=request.user.pk, feed=feed_id)
        if usersubs:
            usersub = usersubs[0]
            if not usersub.needs_unread_recalc:
                usersub.needs_unread_recalc = True
                usersub.save(update_fields=["needs_unread_recalc"])
            data = usersub.invert_read_stories_after_unread_story(story, request, accounts=accounts)
            for channel in accounts.read_channels([feed_id]):
                r.publish(channel, "feed:%s" % feed_id)

        feed_id, friend_ids = RUserStory.mark_story_hash_unread(request.user, story_hash, accounts=accounts)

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
    # views.py: a team site's stories are marked unread on the team owner's account, and the team keeps what changed
    # to undo (apps/team/reads.py TeamBulkRead).
    accounts = site_accounts(request.user)
    team = {}

    is_async = False
    if feed_id:
        try:
            feed_id = int(feed_id)
        except ValueError:
            return dict(code=-1, message=gettext("Invalid feed_id."))
        feed_ids = [feed_id]
        bulk = TeamBulkRead.unread_days(accounts, days) if accounts.reads_with_team(feed_id) else None
        total = UserSubscription.mark_stories_as_unread(
            request.user.pk, feed_ids, days, accounts=accounts, team_bulk=bulk
        )
        if bulk:
            team = bulk.finish()
        logging.user(request, "~FY~SBUnread~SN %s stories in feed %s (%s days)" % (total, feed_id, days))
    elif folder:
        feed_ids = resolve_folders(request.user).flatten_folders().get(folder, [])
        if not feed_ids:
            return dict(code=-1, message="No feeds found in folder '%s'." % folder)
        MarkStoriesAsUnread.delay(request.user.pk, feed_ids, days)
        is_async = True
        logging.user(
            request,
            "~FY~SBUnread~SN stories in folder %s (%s feeds, %s days)" % (folder, len(feed_ids), days),
        )
    else:
        feed_ids = accounts.subscribed_feed_ids()
        if not feed_ids:
            return dict(code=-1, message=gettext("No feeds found."))
        MarkStoriesAsUnread.delay(request.user.pk, feed_ids, days)
        is_async = True
        logging.user(request, "~FY~SBUnread~SN stories in all %s feeds (%s days)" % (len(feed_ids), days))

    return dict(code=1, **{"async": is_async}, **team)


@ajax_login_required
@json.json_view
def mark_feed_as_read(request):
    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    feed_ids = request.POST.getlist("feed_id") or request.POST.getlist("feed_id[]")
    cutoff_timestamp = int(request.POST.get("cutoff_timestamp", 0))
    # views.py: with no direction, a mark as read reads the site through the cutoff, or all of it with no cutoff,
    # and an empty direction is read as no direction. Only a named other direction reads the stories after it.
    direction = request.POST.get("direction") or "older"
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

    # views.py: a team site is marked read on the team owner's subscription, forward only, and the team keeps what
    # changed to undo and is told (apps/team/reads.py TeamBulkRead).
    accounts = site_accounts(request.user)
    bulk = TeamBulkRead(
        accounts, TeamReadUndo.KIND_READ if direction == "older" else TeamReadUndo.KIND_READ_NEWER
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
                if accounts.serves_marks(feed.pk):
                    sub = accounts.marking_subscription(feed)
                    if not sub:
                        raise UserSubscription.DoesNotExist(feed.pk)
                else:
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

        team_site = isinstance(sub, UserSubscription) and accounts.reads_with_team(sub.feed_id)
        try:
            if team_site and direction == "older":
                marked_read = bulk.mark_read(sub, cutoff_date=cutoff_date)
            elif team_site:
                marked_read = bulk.mark_newer_read(sub, cutoff_date=cutoff_date)
            elif direction == "older":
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

    return dict(code=code, errors=errors, cutoff_date=cutoff_date, direction=direction, **bulk.finish())


def _parse_user_info(user):
    return {
        "user_info": {
            "is_anonymous": json.encode(user.is_anonymous),
            "is_authenticated": json.encode(user.is_authenticated),
            "username": json.encode(user.username if user.is_authenticated else "Anonymous"),
        }
    }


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
    named_folder = folder_path if folder_path is not None else folder
    # views.py: a request that names a folder, or makes one, may name the team's (apps/team/folder_requests.py).
    team_request = TeamFolderRequest.of(request.user) if named_folder or new_folder else None
    team_folders = team_request.matches(named_folder) if team_request else None
    if team_folders is not None:
        refused = team_request.refused(team_folders)
        if refused:
            return refused
    elif folder_path is not None:
        subscription_folders, _ = UserSubscriptionFolders.objects.get_or_create(user=request.user)
        resolve_folder_path(json.decode(subscription_folders.folders or "[]"), folder_path)
        folder = folder_path
    if team_request and team_folders is None and new_folder and is_top_level(named_folder):
        refused = team_request.own_title_refused(new_folder)
        if refused:
            return refused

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

    if team_folders is not None:
        refused, feed = team_request.add_site_by_address(team_folders[0], new_folder, url)
        return refused or dict(code=1, message="", feed=feed)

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

    from apps.reader.subscription_batch import add_feed_ids, add_feed_ids_to_team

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
    folder_path = parse_folder_path(request, "folder_path")
    folder = request.POST.get("folder", "").replace("river:", "")
    new_folder = request.POST.get("new_folder", "").strip()
    named_folder = folder_path if folder_path is not None else folder
    # views.py: a request that names a folder, or makes one, may name the team's (apps/team/folder_requests.py).
    team_request = TeamFolderRequest.of(request.user) if named_folder or new_folder else None
    team_folders = team_request.matches(named_folder) if team_request else None
    if team_folders is not None:
        response = add_feed_ids_to_team(
            team_request, team_folders, feed_ids, new_folder, banned_urls=BANNED_URLS
        )
        return dict(response, folders=team_request.tree())
    if team_request and new_folder and is_top_level(named_folder):
        refused = team_request.own_title_refused(new_folder, results=[])
        if refused:
            return refused
    response = add_feed_ids(
        request.user,
        feed_ids,
        folder_path=folder_path,
        folder=folder,
        new_folder=new_folder,
        auto_active=is_true(request.POST.get("auto_active", 1)),
        banned_urls=BANNED_URLS,
    )
    if team_request:
        response["folders"] = team_request.resolved.with_personal_tree(response["folders"])
    return response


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
        # views.py: the parent may be the team's (apps/team/folder_requests.py), and a teammate with no folders of
        # their own is given none for a folder made there.
        team_request = TeamFolderRequest.of(request.user)
        team_folders = team_request.matches(parent_folder) if team_request else None
        if team_folders is not None:
            refused = team_request.refused(team_folders) or team_request.create_folder(
                team_folders[0], folder
            )
            if refused:
                return dict(refused, folders=None)
            return dict(code=code, message=message, folders=team_request.tree())
        if team_request and is_top_level(parent_folder):
            refused = team_request.own_title_refused(folder, folders=None)
            if refused:
                return refused
        user_sub_folders_object, _ = UserSubscriptionFolders.objects.get_or_create(user=request.user)
        user_sub_folders_object.add_folder(parent_folder, folder)
        folders = json.decode(user_sub_folders_object.folders)
        if team_request:
            folders = team_request.tree_with(user_sub_folders_object)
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

    user_sub_folders = UserSubscriptionFolders.objects.filter(user=request.user).first()
    # views.py: a teammate with no folders of their own still has the team's (apps/team/folder_requests.py).
    team_request = TeamFolderRequest.of(request.user, user_sub_folders or False, names=[in_folder])
    team_folders = team_request.matches(in_folder) if team_request else None
    if team_folders is not None:
        feed = Feed.get_by_id(feed_id)
        refused = team_request.refused(team_folders) or team_request.remove_site(team_folders[0], feed)
        return refused or dict(code=1, message=team_request.removed_message(feed, team_folders[0]))
    if not user_sub_folders:
        raise Http404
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
        user_sub_folders = UserSubscriptionFolders.objects.filter(user=request.user).first()
        # views.py: a teammate with no folders of their own still has the team's (apps/team/folder_requests.py).
        team_request = TeamFolderRequest.of(request.user, user_sub_folders or False, names=[in_folder])
        team_folders = team_request.matches(in_folder) if team_request else None
        if team_folders is not None:
            refused = team_request.refused(team_folders) or team_request.remove_site(team_folders[0], feed)
            return refused or dict(code=1, message="")
        if not user_sub_folders:
            raise Http404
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
    if folder_path is not None and not folder_path:
        raise InvalidFolderPath("Choose a folder, not Top Level.")
    # views.py: the folder may be the team's (apps/team/folder_requests.py), named by its path or by its title and
    # its parent's, where no parent means any.
    team_request = TeamFolderRequest.of(request.user)
    team_folders = None
    if team_request and folder_path is not None:
        team_folders = team_request.matches(folder_path)
    elif team_request:
        team_folders = team_request.matches(folder_to_delete, ANY_PARENT if in_folder is None else in_folder)
    if team_folders is not None:
        refused = team_request.refused(team_folders, top_level_allowed=False)
        refused = refused or team_request.delete_folder(team_folders[0])
        return refused or dict(code=1, folders=team_request.tree())
    if folder_path is not None:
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
    if team_request:
        folders = team_request.tree_with(user_sub_folders)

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
    # views.py: each site's folder may be the team's (apps/team/folder_requests.py). Every one of those is checked
    # before anything is deleted, and they are taken out of the team's folders, the rest out of the person's own.
    team_request = TeamFolderRequest.of(request.user)
    team_sites = []
    if team_request:
        own_sites = []
        for feed_id, in_folder in feeds_by_folder:
            team_folders = team_request.matches(in_folder)
            if team_folders is None:
                own_sites.append([feed_id, in_folder])
                continue
            refused = team_request.refused(team_folders)
            if refused:
                return refused
            team_sites.append((feed_id, team_folders[0]))
        feeds_by_folder = own_sites

    if feeds_by_folder or not team_sites:
        request.user.profile.send_opml_export_email(
            reason=gettext_lazy(
                "You have deleted a number of feeds at once, so here's a backup of all of your subscriptions just in case."
            )
        )

    # Works piss poor with duplicate folder titles, if they are both in the same folder.
    # Deletes all, but only in the same folder parent. But nobody should be doing that, right?
    # views.py: a teammate's folder row is read only for sites of their own, since one with no folders of their own
    # still has the team's.
    user_sub_folders = None
    if feeds_by_folder or not team_sites:
        user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
        user_sub_folders.delete_feeds_by_folder(feeds_by_folder)
        folders = json.decode(user_sub_folders.folders)
    if team_request:
        refusals = [
            team_request.remove_site(entry, Feed.get_by_id(int(feed_id))) for feed_id, entry in team_sites
        ]
        refused = next((refused for refused in refusals if refused), None)
        if team_sites:
            folders = team_request.tree(usf=user_sub_folders)
        else:
            folders = team_request.tree_with(user_sub_folders)
        if refused:
            return dict(refused, folders=folders)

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
    # views.py: a team site is renamed for the whole team, on the team owner's subscription to it, by any teammate who
    # sees it (apps/team/site_settings.py).
    accounts = site_accounts(request.user)
    user_sub = accounts.subscription(feed)
    if not user_sub:
        return dict(code=-1, message=f"You are not subscribed to {feed.feed_title}")

    logging.user(request, "~FRRenaming feed '~SB%s~SN' to: ~SB%s" % (feed.feed_title, feed_title))

    if accounts.is_team_site(feed.pk):
        rename_team_site(accounts, user_sub, request.user, feed_title)
    else:
        user_sub.user_title = feed_title
        user_sub.save()

    return dict(code=1)


def _renamed_folder_titles(tree, folder_to_rename, in_folder):
    """The titles, from the top level down, of the folder UserSubscriptionFolders.rename_folder renames: titled
    folder_to_rename in the folder in_folder names, by its titles, or by its title alone, "" for the top level. None
    when there is no such folder."""
    for path in iter_tree_paths(tree):
        if path[-1] != folder_to_rename:
            continue
        if isinstance(in_folder, list):
            in_parent = path[:-1] == in_folder
        elif not in_folder:
            in_parent = len(path) == 1
        else:
            in_parent = len(path) > 1 and path[-2] == in_folder
        if in_parent:
            return path
    return None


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
    if folder_path is not None and not folder_path:
        raise InvalidFolderPath("Choose a folder, not Top Level.")
    # views.py: the folder may be the team's (apps/team/folder_requests.py), named by its path or by its title and
    # its parent's.
    team_request = TeamFolderRequest.of(request.user)
    if team_request:
        if folder_path is not None:
            team_folders = team_request.matches(folder_path)
        else:
            team_folders = team_request.matches(folder_to_rename or "", in_folder)
        if team_folders is not None:
            refused = team_request.refused(team_folders, top_level_allowed=False)
            refused = refused or team_request.rename_folder(team_folders[0], new_folder_name)
            return refused or dict(code=1)
        top_level = len(folder_path) == 1 if folder_path is not None else not in_folder
        if top_level:
            refused = team_request.own_title_refused(new_folder_name)
            if refused:
                return refused
    if folder_path is not None:
        folder_to_rename = folder_path[-1]
        in_folder = folder_path[:-1]
        folder_tree = UserSubscriptionFolders.objects.get(user=request.user)
        resolve_folder_path(json.decode(folder_tree.folders), folder_path)
    code = 0

    # Works piss poor with duplicate folder titles, if they are both in the same folder.
    # renames all, but only in the same folder parent. But nobody should be doing that, right?
    if folder_to_rename and new_folder_name:
        user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
        # Find the folder's titles before renaming so what is kept under its place can follow it
        old_titles = _renamed_folder_titles(
            json.decode(user_sub_folders.folders), folder_to_rename, in_folder
        )

        user_sub_folders.rename_folder(folder_to_rename, new_folder_name, in_folder)
        # Move its training, icon, folder settings and the rest kept under its place (apps/reader/folders.py)
        if old_titles:
            tree = json.decode(user_sub_folders.folders)
            move_folder_path(
                request.user.pk,
                old_titles,
                old_titles[:-1] + [new_folder_name],
                profile=request.user.profile,
                tree=team_request.resolved.with_personal_tree(tree) if team_request else tree,
            )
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

    # views.py: a site moves between team folders on the team's tables, and never between them and the person's
    # own folders (apps/team/folder_requests.py).
    team_request = TeamFolderRequest.of(request.user)
    if team_request:
        refused = _team_site_move(team_request, feed_id, in_folders, to_folders)
        if refused is not None:
            return refused
    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders = user_sub_folders.move_feed_to_folders(
        feed_id, in_folders=in_folders, to_folders=to_folders
    )

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    folders = json.decode(user_sub_folders.folders)
    if team_request:
        folders = team_request.tree_with(user_sub_folders)
    return dict(code=1, folders=folders)


def _team_site_move(team_request, feed_id, in_folders, to_folders):
    """views.py: the answer to moving a site out of in_folders into to_folders when any of them is a folder of the
    team's (apps/team/folder_requests.py): the team's change, or its refusal. None when every one of them is the
    person's own, for the move to be made in their own folders."""

    def named(folder):
        return team_request.matches(folder.removeprefix("river:") if isinstance(folder, str) else folder)

    from_matches = [named(folder) for folder in in_folders]
    to_matches = [named(folder) for folder in to_folders]
    if all(matches is None for matches in from_matches + to_matches):
        return None
    refused = team_request.site_moves_refused(from_matches, to_matches)
    refused = refused or team_request.move_site(
        Feed.get_by_id(feed_id),
        [matches[0] for matches in from_matches],
        [matches[0] for matches in to_matches],
        banned_urls=BANNED_URLS,
    )
    return refused or dict(code=1, folders=team_request.tree())


@ajax_login_required
@json.json_view
def move_feed_to_folder(request):
    feed_id = int(request.POST["feed_id"])
    in_folder = request.POST.get("in_folder", "")
    to_folder = request.POST.get("to_folder", "")

    team_request = TeamFolderRequest.of(request.user)
    if team_request:
        refused = _team_site_move(team_request, feed_id, [in_folder], [to_folder])
        if refused is not None:
            return refused
    user_sub_folders = get_object_or_404(UserSubscriptionFolders, user=request.user)
    user_sub_folders = user_sub_folders.move_feed_to_folder(feed_id, in_folder=in_folder, to_folder=to_folder)

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(request.user.username, "reload:feeds")

    folders = json.decode(user_sub_folders.folders)
    if team_request:
        folders = team_request.tree_with(user_sub_folders)
    return dict(code=1, folders=folders)


@ajax_login_required
@json.json_view
def move_folder_to_folder(request):
    folder_name = request.POST.get("folder_name", "")
    # views.py: a folder moves inside the team's folders on the team's tables, and never between them and the
    # person's own (apps/team/folder_requests.py). That is settled before the person's own folders are locked, since
    # a team change takes the team row lock, which comes before theirs (apps/reader/subscription_batch.py).
    team_request = TeamFolderRequest.of(request.user)
    if team_request:
        team_response = _team_folder_move(request, team_request, folder_name)
        if team_response:
            return team_response
    with transaction.atomic():
        user_sub_folders = get_object_or_404(
            UserSubscriptionFolders.objects.select_for_update(), user=request.user
        )

        def folders():
            if team_request:
                return team_request.tree_with(user_sub_folders)
            return json.decode(user_sub_folders.folders)

        try:
            in_folder = parse_folder_path(request, "in_folder_path")
            to_folder = parse_folder_path(request, "to_folder_path")
            moved = user_sub_folders.move_folder_to_folder(
                folder_name,
                in_folder=in_folder if in_folder is not None else request.POST.get("in_folder", ""),
                to_folder=to_folder if to_folder is not None else request.POST.get("to_folder", ""),
            )
        except InvalidFolderPath as exc:
            return dict(code=-1, message=str(exc), folders=folders())

        response = dict(code=1, folders=folders())
        if moved:
            old_path, new_path = moved
            try:
                move_folder_path(
                    request.user.pk,
                    old_path,
                    new_path,
                    profile=request.user.profile,
                    tree=response["folders"],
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


def _team_folder_move(request, team_request, folder_name):
    """views.py: the answer to move_folder_to_folder when the folder it moves, or the folder it moves it into, is the
    team's: the team's change, or its refusal. A folder of the person's own moved to their top level under the title
    of the team's top level folder is refused too. None when the move is one for the person's own folders, or names
    folders that aren't there, which their own move reports."""
    try:
        in_path = parse_folder_path(request, "in_folder_path")
        to_path = parse_folder_path(request, "to_folder_path")
    except InvalidFolderPath:
        return None
    if in_path is not None:
        from_matches = team_request.matches(in_path + [folder_name])
    else:
        from_matches = team_request.matches(folder_name, request.POST.get("in_folder", ""))
    to_folder = to_path if to_path is not None else request.POST.get("to_folder", "").removeprefix("river:")
    to_matches = team_request.matches(to_folder)
    if from_matches is None and to_matches is None:
        if is_top_level(to_folder):
            return team_request.own_title_refused(folder_name, folders=team_request.resolved.tree)
        return None
    if from_matches is None or to_matches is None:
        return dict(team_request.across(), folders=team_request.resolved.tree)
    refused = team_request.refused(from_matches, top_level_allowed=False) or team_request.refused(to_matches)
    refused = refused or team_request.move_folder(from_matches[0], to_matches[0])
    if refused:
        return dict(refused, folders=team_request.resolved.tree)
    return dict(code=1, folders=team_request.tree())


@required_params("feeds_by_folder", "to_folder")
@ajax_login_required
@json.json_view
def move_feeds_by_folder_to_folder(request):
    feeds_by_folder = json.decode(request.POST["feeds_by_folder"])
    to_folder = request.POST["to_folder"]
    new_folder = request.POST.get("new_folder", None)
    # views.py: sites move between team folders on the team's tables, every one checked before any moves, and never
    # between them and the person's own folders (apps/team/folder_requests.py).
    team_request = TeamFolderRequest.of(request.user)
    if team_request:
        team_response = _team_sites_move(team_request, feeds_by_folder, to_folder, new_folder)
        if team_response:
            return team_response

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

    folders = json.decode(user_sub_folders.folders)
    if team_request:
        folders = team_request.tree_with(user_sub_folders)
    return dict(code=1, folders=folders)


def _team_sites_move(team_request, feeds_by_folder, to_folder, new_folder):
    """views.py: the answer to move_feeds_by_folder_to_folder when the folder it moves sites into, or one they leave,
    is the team's: the team's change, or its refusal. A new folder of the person's own made at their top level under
    the title of the team's top level folder is refused too. None when the move is one for their own folders.
    """
    to_matches = team_request.matches(to_folder.removeprefix("river:"))
    from_matches = [team_request.matches(in_folder) for _, in_folder in feeds_by_folder]
    if to_matches is None and all(matches is None for matches in from_matches):
        if new_folder and is_top_level(to_folder):
            return team_request.own_title_refused(new_folder)
        return None
    refused = team_request.site_moves_refused(from_matches, [to_matches])
    if refused:
        return refused
    moves = [
        (Feed.get_by_id(int(feed_id)), matches[0])
        for (feed_id, _), matches in zip(feeds_by_folder, from_matches)
    ]
    refused = team_request.move_sites(moves, to_matches[0], new_folder)
    if refused:
        return dict(refused, folders=team_request.tree())
    return dict(code=1, folders=team_request.tree())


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

    # views.py: a team site's custom icon is the team's, kept on the team owner's account, and set by any teammate
    # who sees the site (apps/team/accounts.py).
    accounts = site_accounts(request.user)
    icon_user_id = accounts.state_user_id(feed_id)
    if icon_type == "none":
        MCustomFeedIcon.delete_feed_icon(icon_user_id, feed_id)
        logging.user(request, "~FRRemoving feed icon: ~SB%s" % feed_id)
    else:
        MCustomFeedIcon.save_feed_icon(
            icon_user_id,
            feed_id,
            icon_type,
            icon_data,
            icon_color,
            icon_set,
        )
        logging.user(request, "~FBSaving feed icon: ~SB%s (%s)" % (feed_id, icon_type))
    if accounts.is_team_site(feed_id):
        accounts.announce_state([feed_id], "reload:feeds")

    return {
        "code": 1,
        "feed_icons": accounts.feed_icons(),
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

        # views.py: a team site's custom icon is the team's, as in save_feed_icon.
        accounts = site_accounts(request.user)
        MCustomFeedIcon.save_feed_icon(
            accounts.state_user_id(feed_id),
            feed_id,
            icon_type="upload",
            icon_data=icon_data,
            icon_color=None,
        )

        logging.user(request, "~FC~BM~SBUploading feed icon: %s" % feed_id)
        if accounts.is_team_site(feed_id):
            accounts.announce_state([feed_id], "reload:feeds")

        return {
            "code": 1,
            "icon_data": icon_data,
            "feed_icons": accounts.feed_icons(),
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
        # views.py: the team's folders come back in a client's whole tree, and are kept in the team's tables, never
        # in anyone's own folders (apps/team/folder_requests.py).
        top_level_titles = [[title] for item in folders_list if isinstance(item, dict) for title in item]
        team_request = TeamFolderRequest.of(request.user, user_sub_folders, names=top_level_titles)
        if team_request:
            folders_list, refused = team_request.without_team_folders(folders_list)
            if refused:
                return refused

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
        # views.py: the sites of a team this person owns are subscribed for the team and placed in the team's folders,
        # so one is expected in their own folders only while one of their own folders files it too
        # (apps/team/sites.py).
        subscriptions = list(
            UserSubscription.objects.filter(user=request.user)
            .annotate(team_site=owned_team_site(request.user.pk))
            .values_list("feed_id", "team_site")
        )
        team_site_ids = {feed_id for feed_id, team_site in subscriptions if team_site}
        if team_site_ids:
            team_site_ids -= set(tree_feed_ids(json.decode(user_sub_folders.folders)))
        subscribed_ids = {feed_id for feed_id, _ in subscriptions} - team_site_ids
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

        user_sub_folders.folders = json.encode(folders_list)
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
    # views.py: a team site's training is the team's, read on the owner's account the way its stories are scored
    # (apps/team/accounts.py classifier_contexts), and marked as the team's.
    accounts = site_accounts(user)
    if accounts.through_owner:
        usersubs = sorted(
            accounts.subscriptions(active=True, select_feed=True, feed_ids=[feed.pk] if feed_id else None),
            key=lambda sub: -sub.feed.stories_last_month,
        )
    listed = [us for us in usersubs if (not us.is_trained and us.feed.stories_last_month > 0) or feed_id]
    team_sites = [us.feed_id for us in listed if accounts.is_team_site(us.feed_id)]
    team_classifiers = {}
    # views.py: who on the team set each of a team site's rules, and the Focus rule its training sends
    # (apps/team/training.py), read only for team sites.
    team_trainers = {}
    focus_rules = {}
    # Hide Text patterns load once, not once per site (apps/analyzer/hidden_text.py).
    hidden_text_filters = HiddenTextFilters.for_user(user)
    if team_sites:
        team_context = accounts.classifier_contexts(team_sites, team_sites).team
        team_classifiers = team_context.classifiers_by_feed(
            team_sites, hidden_text_filters=hidden_text_filters
        )
        team_trainers = trainers_by_feed(accounts, team_context, team_sites)
        listed_names = {
            us.feed_id: (us.feed.feed_title, us.user_title or us.feed.feed_title)
            for us in listed
            if us.feed_id in team_classifiers
        }
        focus_rules = FocusRules(accounts, team_sites).answers(
            lambda site_ids: {
                site_id: listed_names[site_id] for site_id in site_ids if site_id in listed_names
            }
        )

    # Load scoped classifiers once for archive users with folder/global classifiers
    has_scoped = user.profile.is_archive and user.profile.has_scoped_classifiers
    scoped = None
    folder_feed_ids = None
    if has_scoped:
        scoped = load_scoped_classifiers(user.pk)
        flat_folders = resolve_folders(user).flatten_folders()
        folder_feed_ids = {name: set(fids) for name, fids in flat_folders.items()}

    for us in listed:
        classifier = dict()
        if us.feed_id in team_classifiers:
            classifier["classifiers"] = team_classifiers[us.feed_id]
            classifier["team"] = True
            if us.feed_id in team_trainers:
                classifier["trained_by"] = team_trainers[us.feed_id]
            if us.feed_id in focus_rules:
                classifier["focus_rule"] = focus_rules[us.feed_id]
        elif scoped:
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
        classifier["feed_tags"] = json.decode(us.feed.data.popular_tags) if us.feed.data.popular_tags else []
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

    # Get folder structure for organizing output, the team's folders included. By user id, so the folder row
    # brings the profile the team check needs (apps/reader/folders.py resolve_folders).
    resolved_folders = resolve_folders(user.pk)
    flat_folders = resolved_folders.flatten_folders()

    # Get all classifiers for user with non-zero scores
    classifier_titles = list(MClassifierTitle.objects.filter(user_id=user.pk, score__ne=0))
    classifier_authors = list(MClassifierAuthor.objects.filter(user_id=user.pk, score__ne=0))
    classifier_tags = list(MClassifierTag.objects.filter(user_id=user.pk, score__ne=0))
    classifier_texts = list(MClassifierText.objects.filter(user_id=user.pk, score__ne=0))
    classifier_feeds = list(MClassifierFeed.objects.filter(user_id=user.pk, score__ne=0))
    classifier_urls = list(MClassifierUrl.objects.filter(user_id=user.pk, score__ne=0))
    classifier_prompts = list(MClassifierPrompt.objects.filter(user_id=user.pk))
    classifier_hidden_texts = list(MClassifierHiddenText.objects.filter(user_id=user.pk))

    # views.py: training on team sites and team folders is the team's, kept on the owner's account, and listed with
    # each folder under the title the person's feed list gives it and marked as the team's (TeamTraining).
    team_training = TeamTraining(user, resolved_folders)
    (
        classifier_titles,
        classifier_authors,
        classifier_tags,
        classifier_texts,
        classifier_feeds,
        classifier_urls,
        classifier_prompts,
    ) = team_training.listed(
        classifier_titles,
        classifier_authors,
        classifier_tags,
        classifier_texts,
        classifier_feeds,
        classifier_urls,
        classifier_prompts,
    )
    entry_of = team_training.entry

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
        entry = entry_of(
            c,
            {
                "title": c.title,
                "score": c.score,
                "is_regex": getattr(c, "is_regex", False),
                "scope": getattr(c, "scope", "feed"),
                "folder_name": getattr(c, "folder_name", ""),
            },
        )
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["titles"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["titles"].append(entry)
    for c in classifier_authors:
        entry = entry_of(
            c,
            {
                "author": c.author,
                "score": c.score,
                "is_regex": getattr(c, "is_regex", False),
                "scope": getattr(c, "scope", "feed"),
                "folder_name": getattr(c, "folder_name", ""),
            },
        )
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["authors"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["authors"].append(entry)
    for c in classifier_tags:
        entry = entry_of(
            c,
            {
                "tag": c.tag,
                "score": c.score,
                "scope": getattr(c, "scope", "feed"),
                "folder_name": getattr(c, "folder_name", ""),
            },
        )
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["tags"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["tags"].append(entry)
    for c in classifier_texts:
        entry = entry_of(
            c,
            {
                "text": c.text,
                "score": c.score,
                "is_regex": getattr(c, "is_regex", False),
                "scope": getattr(c, "scope", "feed"),
                "folder_name": getattr(c, "folder_name", ""),
            },
        )
        scope = getattr(c, "scope", "feed")
        if scope != "feed":
            scoped_classifiers["texts"].append(entry)
        else:
            classifiers_by_feed[c.feed_id]["texts"].append(entry)
    for c in classifier_feeds:
        classifiers_by_feed[c.feed_id]["feeds"].append(entry_of(c, {"feed_id": c.feed_id, "score": c.score}))
    for c in classifier_urls:
        entry = entry_of(
            c,
            {
                "url": c.url,
                "score": c.score,
                "is_regex": getattr(c, "is_regex", False),
                "scope": getattr(c, "scope", "feed"),
                "folder_name": getattr(c, "folder_name", ""),
            },
        )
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
        entry = entry_of(
            c,
            {
                "prompt": c.prompt,
                "score": score,
            },
        )
        classifiers_by_feed[c.feed_id][key].append(entry)

    # Batch fetch all feeds with classifiers to avoid N+1 queries
    all_classifier_feed_ids = set(classifiers_by_feed.keys())
    feeds_by_id = {f.pk: f for f in Feed.objects.filter(pk__in=all_classifier_feed_ids)}

    # Fetch user-renamed feed titles so the training UI shows custom names, the team's for a team site
    user_titles = dict(
        UserSubscription.objects.filter(user=user, feed_id__in=all_classifier_feed_ids)
        .exclude(user_title__isnull=True)
        .exclude(user_title="")
        .values_list("feed_id", "user_title")
    )
    user_titles = team_training.site_titles(user_titles, all_classifier_feed_ids)

    # views.py: the Focus rule each team site's training sends, and those over each team folder rule's sites
    # (apps/team/training.py), named from what is read above, or else in one query.
    def site_names(site_ids):
        named = {
            site_id: (
                feeds_by_id[site_id].feed_title,
                user_titles.get(site_id, feeds_by_id[site_id].feed_title),
            )
            for site_id in site_ids
            if site_id in feeds_by_id
        }
        unread = [site_id for site_id in site_ids if site_id not in named]
        if unread:
            named.update(team_site_names(team_training.accounts, unread))
        return named

    team_training.read_focus_rules(flat_folders, all_classifier_feed_ids, site_names)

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
                        team_training.site_entry(
                            feed_id,
                            {
                                "feed_id": feed_id,
                                "feed_title": user_titles.get(feed_id, feed.feed_title),
                                "favicon_url": feed.favicon_url,
                                "favicon_color": feed.favicon_color,
                                "favicon_fetching": feed.favicon_fetching,
                                "classifiers": classifiers_by_feed[feed_id],
                            },
                        )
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

    def reject_selection(message=None):
        response = {"code": -1, "activated": usersubs.filter(active=True).count(), "muted": 0}
        if message:
            response["message"] = message
        return response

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
        # views.py: a teammate's choice replaces all of their active sites, so it has to fit beside everyone
        # else's on the team, checked with the team row locked (apps/team/sites.py), before the user row.
        team_sites = TeamSites.lock_for(request.user)
        User.objects.select_for_update().get(pk=request.user.pk)
        left_muted = []
        team_unmuted = []
        team_x_refusal = None
        activated = 0
        if team_sites:
            accounts = site_accounts(request.user)
            active_by_feed = dict(usersubs.values_list("feed_id", "active"))
            visible = visible_team_site_ids(request.user)
            # views.py: a team site is muted only from its own menu, for the whole team, so an active one the choice
            # leaves out stays active: every one of the owner's, and a teammate's own copy of one in a team folder they
            # see. Those take their room before the sites chosen.
            kept = sorted(feed_id for feed_id in visible if active_by_feed.get(feed_id))
            # views.py: a muted team site the choice names comes back for the whole team, on the owner's subscription
            # to it (apps/team/site_settings.py).
            chosen_team_sites = [feed_id for feed_id in approved_feeds if feed_id in visible]
            muted_team_subs = {
                sub.feed_id: sub
                for sub in (
                    accounts.subscriptions(
                        active=False, select_feed=True, feed_ids=chosen_team_sites, state_rows=True
                    )
                    if chosen_team_sites
                    else []
                )
            }
            # views.py: a muted team X site comes back only while the team can pay for X feeds, asked of the person
            # choosing, whose X feeds the team pays for (apps/team/x_feeds.py), under the user row lock taken above.
            muted_team_x = [
                feed_id
                for feed_id, sub in muted_team_subs.items()
                if is_x_user_address(sub.feed.feed_address)
            ]
            if muted_team_x:
                from utils.twitter_fetcher import x_access_error

                team_x_refusal = x_access_error(request.user, refresh_profile=True)
                if team_x_refusal:
                    for feed_id in muted_team_x:
                        del muted_team_subs[feed_id]
            chosen = [
                feed_id
                for feed_id in approved_feeds
                if feed_id in active_by_feed or feed_id in muted_team_subs
            ]
            # views.py: kept active team sites cannot satisfy the stale-list guard on their own; if none of
            # the client's chosen IDs matched a subscription, reject before muting the teammate's personal sites.
            if not mute_all and not chosen:
                return reject_selection(team_x_refusal)
            chosen_set = set(chosen)
            fitted = team_sites.fitting(kept + chosen, without_user_id=request.user.pk)
            approved_feeds = list(dict.fromkeys(kept + fitted))
            left_muted = set(chosen) - set(approved_feeds)
            team_unmuted = [
                muted_team_subs[feed_id] for feed_id in approved_feeds if feed_id in muted_team_subs
            ]
            approved_set = set(approved_feeds)
        else:
            chosen_set = None
            approved_set = set(approved_feeds[: request.user.profile.max_feed_limit])

        team_unmuted_rows = {sub.pk for sub in team_unmuted}
        # views.py: the sites of a team this person owns stay as they are after the team has lapsed too, once the team
        # is gone from team_sites (apps/team/sites.py owned_team_site).
        locked_subs = list(
            usersubs.select_related("feed").annotate(owned_team_site=owned_team_site(request.user.pk))
        )
        x_allowed = bool(getattr(settings, "X_API_BEARER_TOKEN", None)) and user_can_use_x(
            request.user, refresh_profile=True
        )
        to_activate = []
        to_mute = []
        chosen_activated = 0
        for sub in locked_subs:
            try:
                is_x_user = is_x_user_address(sub.feed.feed_address)
            except Feed.DoesNotExist:
                continue
            if sub.feed_id in approved_set:
                if sub.active or sub.pk in team_unmuted_rows:
                    activated += 1
                    if chosen_set is None or sub.feed_id in chosen_set:
                        chosen_activated += 1
                elif x_allowed or not is_x_user:
                    to_activate.append(sub)
            elif sub.active and not sub.owned_team_site:
                to_mute.append(sub)

        if team_unmuted:
            activated += len([sub for sub in team_unmuted if sub.user_id != request.user.pk])

        # apps/reader/views.py: stale IDs or unavailable X feeds can leave no eligible selection.
        if not mute_all and not chosen_activated and not to_activate and not team_unmuted:
            refusal = team_sites.refusal_message() if left_muted else team_x_refusal
            return reject_selection(refusal)

        if team_unmuted:
            unmute_team_sites(accounts, team_unmuted, request.user)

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

    if team_unmuted:
        accounts.announce_state([sub.feed_id for sub in team_unmuted], "reload:feeds")
    else:
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(request.user.username, "reload:feeds")

    logging.user(
        request,
        "~BB~FW~SBFeed chooser: ~FC%s~SN active, ~FC%s~SN muted /~SB%s~SN total"
        % (activated, muted, total_subs),
    )

    response = {"activated": activated, "muted": muted}
    if left_muted:
        response["message"] = team_sites.refusal_message()
    elif team_x_refusal:
        response["message"] = team_x_refusal
    return response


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

    # views.py: a team site is muted for the whole team, on the team owner's subscription to it, by any teammate who
    # sees it (apps/team/site_settings.py).
    accounts = site_accounts(request.user)
    sub = accounts.subscription(feed_id)
    if not sub:
        return {"code": -1, "message": gettext("You are not subscribed to this feed")}
    team_site = accounts.is_team_site(feed_id)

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

    told_team = False
    if mute:
        if mute_duration_days and mute_duration_days > 0:
            mute_expires_at = datetime.datetime.now() + datetime.timedelta(days=mute_duration_days)
        else:
            mute_expires_at = None
        if team_site:
            mute_team_site(accounts, sub, request.user, mute_expires_at, days=mute_duration_days)
            told_team = True
        else:
            sub.active = False
            sub.mute_expires_at = mute_expires_at
            sub.save()
        duration_text = (
            "%s days" % mute_duration_days if mute_duration_days and mute_duration_days > 0 else "forever"
        )
        logging.user(request, "~BB~FW~SBMuted feed ~FC%s~FB for %s" % (feed_id, duration_text))
    else:
        from django.db import transaction

        from utils.twitter_fetcher import is_x_user_address, x_url_access_error

        if not sub.active and team_site:
            refusal = unmute_team_site(accounts, sub, request.user)
            if refusal:
                return {"code": -1, "message": refusal}
            told_team = True
            logging.user(request, "~BB~FW~SBUnmuted team feed: ~FC%s" % feed_id)
        elif not sub.active:
            with transaction.atomic():
                # views.py: an unmuted site counts against a teammate's shared team limit (apps/team/sites.py), with
                # the team row locked before the user row.
                team_sites = TeamSites.lock_for(request.user)
                User.objects.select_for_update().get(pk=request.user.pk)
                sub = UserSubscription.objects.select_related("feed").get(pk=sub.pk)
                if not sub.active:
                    if is_x_user_address(sub.feed.feed_address):
                        x_error = x_url_access_error(
                            request.user, sub.feed.feed_address, refresh_profile=True
                        )
                        if x_error:
                            return {"code": -1, "message": x_error}
                    if team_sites and not team_sites.fitting([feed_id]):
                        return {"code": -1, "message": team_sites.refusal_message()}
                    sub.active = True
                    sub.mute_expires_at = None
                    sub.save()
                    if sub.feed.active_subscribers <= 0:
                        sub.feed.count_subscribers()
                    logging.user(request, "~BB~FW~SBUnmuted feed: ~FC%s" % feed_id)

    # views.py: a team site's mute or unmute was told to everyone who sees it as it was made.
    if not told_team:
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
    sign_in(request, user, "staff")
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
    # views.py: a save may name the highlights and tags it adds and removes in place of whole lists, so teammates
    # changing one save of the team's at the same moment keep each other's changes (apps/team/saves.py SaveChanges).
    # The changes are made to whichever save the story's is, the team's or the person's own.
    changes = SaveChanges.from_request(request.POST)
    message = ""
    story_hashes = request.POST.getlist("story_hash") or request.POST.getlist("story_hash[]")
    is_list = len(story_hashes) > 1
    datas = []
    saved_hashes = []
    if not len(story_hashes):
        story, _ = MStory.find_story(story_feed_id=feed_id, story_id=story_id)
        if story:
            story_hashes = [story.story_hash]

    if not len(story_hashes):
        return {"code": -1, "message": gettext("Could not find story to save.")}

    saves = saved_stories(request.user)
    for story_hash in story_hashes:
        story, _ = MStory.find_story(story_hash=story_hash)
        if not FeedCredential.can_read_story(story, request.user):
            logging.user(request, "~FCStarring ~FRfailed~FC: %s not found" % (story_hash))
            datas.append(
                {"code": -1, "message": gettext("Could not save story, not found"), "story_hash": story_hash}
            )
            continue

        feed_id = story and story.story_feed_id

        story_values = save_values(story, user_tags, highlights, user_notes)
        # views.py: a story of a team site the person sees is saved for the team (apps/team/saves.py), unless the
        # owner's account turns out to hold another save of its guid, when it is saved below as theirs.
        team_save = saves.save_to_team(story)
        if team_save:
            data, created, _ = saves.save_for_team(
                request, story, story_values, user_tags, user_notes, highlights, team_save[0], changes=changes
            )
            if data is not None:
                datas.append(data)
                if created:
                    saved_hashes.append(story.story_hash)
                continue
        params = dict(story_guid=story.story_guid, user_id=request.user.pk)
        starred_story = MStarredStory.objects(**params).limit(1)
        created = False
        changed_user_notes = False
        removed_user_tags = []
        highlights_before = []
        # views.py: what the person's own save holds once this request is made: the whole lists and note it sent, or
        # with changes named, the save as stored changed by them (apps/team/saves.py SaveChanges.values_for).
        own_tags, own_highlights, own_notes = user_tags, highlights, user_notes
        if not starred_story:
            if changes is not None:
                own_tags, own_highlights, own_notes = changes.values_for(None)
                story_values = save_values(story, own_tags, own_highlights, own_notes)
            params.update(story_values)
            if "story_latest_content_z" in params:
                params.pop("story_latest_content_z")
            try:
                starred_story = MStarredStory.objects.create(**params)
            except OperationError as e:
                logging.user(
                    request, "~FCStarring ~FRfailed~FC: ~SB%s (~FM~SB%s~FC~SN)" % (story.story_title[:32], e)
                )
                datas.append(
                    {"code": -1, "message": "Could not save story due to: %s" % e, "story_hash": story_hash}
                )
                continue

            created = True
            saved_hashes.append(starred_story.story_hash)
            RTrendingStory.record_quality_action(story.story_hash, request.user.pk)
            MActivity.new_starred_story(
                user_id=request.user.pk,
                story_title=story.story_title,
                story_feed_id=feed_id,
                story_id=starred_story.story_guid,
            )
            new_user_tags = own_tags
            changed_user_notes = bool(own_notes)
            MStarredStoryCounts.adjust_count(request.user.pk, feed_id=feed_id, amount=1)
        else:
            starred_story = starred_story[0]
            # views.py: the account's one save of this guid is the save it keeps for a team of another site's story
            # (apps/team/saves.py), which stays that story's, so this story can't be saved beside it.
            if starred_story.team_id and starred_story.story_hash != story.story_hash:
                logging.user(
                    request,
                    "~FCStarring ~FRfailed~FC: ~SB%s~SN, its guid is saved for the team"
                    % story.story_title[:32],
                )
                datas.append(
                    {
                        "code": -1,
                        "message": gettext(
                            "Could not save story. Your team has saved a story from another site with the same id."
                        ),
                        "story_hash": story_hash,
                    }
                )
                continue
            if changes is not None:
                own_tags, own_highlights, own_notes = changes.values_for(starred_story)
            new_user_tags = list(set(own_tags) - set(starred_story.user_tags or []))
            removed_user_tags = list(set(starred_story.user_tags or []) - set(own_tags))
            highlights_before = starred_story.highlights or []
            changed_user_notes = bool(own_notes != starred_story.user_notes)
            starred_story.user_tags = own_tags
            starred_story.highlights = own_highlights
            starred_story.user_notes = own_notes
            try:
                starred_story.save()
            except NotUniqueError as e:
                # A double click or a retried request can unsave the story between the
                # lookup above and this save, which turns the update into an upsert that
                # collides on the unique user_id/story_guid index.
                logging.user(
                    request, "~FCStarring ~FRfailed~FC: ~SB%s (~FM~SB%s~FC~SN)" % (story.story_title[:32], e)
                )
                datas.append(
                    {"code": -1, "message": "Could not save story due to: %s" % e, "story_hash": story_hash}
                )
                continue

        MStarredStoryCounts.adjust_highlights_count(request.user.pk, highlights_before, own_highlights)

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
        starred_counts, starred_count = saves.counts(starred_counts, starred_count)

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

    # views.py: a new save, the person's own or one they made for the team, teaches relevance at the next hourly
    # collection (apps/relevance/signals.py note_saves_and_shares). An account without relevance is asked nothing.
    if saved_hashes:
        note_saves_and_shares(request.user, saved_hashes)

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
    saves = saved_stories(request.user)
    if story_id:
        starred_story = MStarredStory.objects(user_id=request.user.pk, story_guid=story_id)
        if starred_story:
            starred_story = starred_story[0]
            story_hashes = [starred_story.story_hash]
        else:
            story_hashes = [saves.team_story_hash(story_id) or story_id]

    datas = []
    unsaved_for_team = False
    unsaved_hashes = []
    # views.py: the sites of the person's own saves this unsaves, for the team's kept counts (apps/team/saves.py).
    unsaved_feed_ids = []
    for story_hash in story_hashes:
        # views.py: the team's save of a story of a team site is unsaved for the team, whoever saved it, and the
        # person's own save of it, from before the site joined the team, goes too (apps/team/saves.py).
        unsaved_team_save = saves.unsave_for_team(request, story_hash)
        unsaved_for_team = unsaved_for_team or unsaved_team_save
        if unsaved_team_save:
            unsaved_hashes.append(story_hash)
        starred_story = MStarredStory.objects(user_id=request.user.pk, story_hash=story_hash)
        if unsaved_team_save and not starred_story:
            continue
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
        unsaved_hashes.append(starred_story.story_hash)
        unsaved_feed_ids.append(feed_id)

    # views.py: once every save it unsaves is gone, a teammate's kept counts of the team's saves are retired when this
    # unsaved the team's save or one of the person's own on a team site (apps/team/saves.py unsaves_done). Nothing is
    # written for an account on no team.
    saves.unsaves_done(unsaved_for_team, unsaved_feed_ids)

    # views.py: an unsave, of the person's own save or of the team's whoever made it, stops teaching relevance at the
    # next hourly collection (apps/relevance/signals.py note_saves_and_shares). An account without relevance is asked
    # nothing.
    if unsaved_hashes:
        note_saves_and_shares(request.user, unsaved_hashes)

    if not story_hashes:
        datas.append(dict(code=-1, message=f"Failed to find {story_hashes}"))
    if unsaved_for_team or starred_counts is not None:
        starred_counts = saves.unsaved_counts(starred_counts)

    response = {"code": code, "starred_counts": starred_counts, "messages": datas}
    if saves.team_id:
        response["team_saved"] = saves.team_saved_payload()
    return response


@ajax_login_required
@json.json_view
def starred_counts(request):
    starred_counts, starred_count = MStarredStoryCounts.user_counts(request.user.pk, include_total=True)
    # views.py: a teammate's hold the team's saves on the team sites they see (apps/team/saves.py).
    saves = saved_stories(request.user)
    starred_counts, starred_count = saves.counts(starred_counts, starred_count)
    logging.user(
        request,
        "~FCRequesting starred counts: ~SB%s stories (%s tags)"
        % (starred_count, len([s for s in starred_counts if s["tag"]])),
    )

    response = {"starred_count": starred_count, "starred_counts": starred_counts}
    if saves.team_id:
        response["team_saved"] = saves.team_saved_payload()
    return response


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
    # views.py: a team's owner renames the tag on the team's saves too, which their account holds (apps/team/saves.py).
    saved_stories(request.user).account_saves_changed()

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
    # views.py: a team's owner removes the tag from the team's saves too, which their account holds
    # (apps/team/saves.py).
    saved_stories(request.user).account_saves_changed()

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
    # views.py: a story of a team site the person sees is read with the team's read state and scored with the team's
    # training, read on the team owner's account (apps/team/accounts.py), and every other story as the person's own.
    accounts = site_accounts(user)
    list_params = dict(
        offset=offset,
        limit=limit,
        order=order,
        read_filter=read_filter,
        user_id=user_id,
        read_user_id=accounts.read_user_id,
    )

    if trending_type == "good_reads":
        story_hashes = RTrendingStory.get_good_read_story_hashes(**list_params)
    elif trending_type == "long_reads":
        story_hashes = RTrendingStory.get_long_read_story_hashes(**list_params)
    else:
        story_hashes = RTrendingStory.get_well_read_story_hashes(**list_params)

    mstories = MStory.objects(story_hash__in=story_hashes).order_by()
    stories = Feed.format_stories(FeedCredential.visible_stories(mstories, request.user))

    # Sort stories to match the order from the sorted set
    story_hash_order = {h: i for i, h in enumerate(story_hashes)}
    stories.sort(key=lambda s: story_hash_order.get(s["story_hash"], 999))

    # Look up read state from Redis
    r2 = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    read_hashes = set()
    if user.is_authenticated and stories:
        pipe = r2.pipeline()
        for s in stories:
            pipe.sismember("RS:%s" % accounts.read_user_id(s["story_hash"]), s["story_hash"])
        results = pipe.execute()
        read_hashes = {s["story_hash"] for s, is_read in zip(stories, results) if is_read}

    stories, user_profiles = MSharedStory.stories_with_comments_and_profiles(
        stories, user.pk if user.is_authenticated else 0, check_all=True
    )

    # Get feed metadata for stories
    story_feed_ids = list(set(s["story_feed_id"] for s in stories))
    usersubs = UserSubscription.subs_for_feeds(user.pk, feed_ids=story_feed_ids, accounts=accounts)
    usersub_ids = [sub.feed_id for sub in usersubs]
    unsub_feed_ids = list(set(story_feed_ids).difference(set(usersub_ids)))
    unsub_feeds = Feed.objects.filter(pk__in=unsub_feed_ids)
    unsub_feeds = [feed.canonical(include_favicon=False) for feed in unsub_feeds]

    # apps/reader/views.py: Load classifiers for every returned feed, including unsubscribed feeds. views.py: the
    # person's own for their own sites and every other site, and the team's for the team sites they see
    # (apps/team/accounts.py classifier_contexts).
    contexts = accounts.classifier_contexts(story_feed_ids, story_feed_ids)
    hidden_text_filters = HiddenTextFilters.for_user(user)
    classifiers = {}
    for context, context_feed_ids in contexts.groups(story_feed_ids):
        classifiers.update(
            context.classifiers_by_feed(context_feed_ids, hidden_text_filters=hidden_text_filters)
        )

    prompt_data = prompt_scores_by_context(contexts, stories, story_feed_ids)

    # Look up starred stories
    story_hash_list = [s["story_hash"] for s in stories]
    starred_stories = {}
    shared_stories = {}
    if user.is_authenticated:
        # views.py: the person's saves and, on the team sites they see, the team's (apps/team/saves.py), one a story.
        saves = saved_stories(user)
        starred_stories = saves.by_hash(
            saves.objects(story_hash__in=story_hash_list).hint([("user_id", 1), ("story_hash", 1)])
        )
        saves.attach_saved_by(stories, saves.saved_by(starred_stories.values()))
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
        story["intelligence"] = contexts.for_feed(story["story_feed_id"]).intelligence(
            story, prompt_score=prompt_data["scores"].get(story["story_hash"], 0)
        )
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

    # Get the user subscription, the team owner's for a team site (apps/team/accounts.py), whose setting is the team's
    accounts = site_accounts(user)
    sub = accounts.subscription(feed_id)
    if not sub:
        return {"code": -1, "message": gettext("Feed not found in subscriptions")}
    team_site = accounts.is_team_site(feed_id)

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
    if team_site:
        sub.save(update_fields=["auto_mark_read_days", "needs_unread_recalc"])
        # views.py: and every teammate's own read state of the site counts with it (apps/team/read_rows.py).
        accounts.dirty_read_rows([feed_id])
    else:
        sub.save()

    # Calculate effective setting for response
    effective_days, source = sub.get_effective_auto_mark_read_days()
    if team_site:
        source = _team_setting_source(accounts, source)
        accounts.announce_state([feed_id], "reload:feeds")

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


def _team_setting_source(accounts, source):
    """Where a team site's auto mark read setting comes from, as get_effective_auto_mark_read_days names it on the
    team owner's subscription, said to the person asking: a team folder under the title their feed list gives it, and
    any other folder of the owner's unnamed."""
    if accounts.is_owner or not source.startswith("folder:"):
        return source
    folder_name = source[len("folder:") :]
    if folder_name not in accounts.owner_team_paths():
        return "folder"
    return "folder:%s" % accounts.sent_folder_name(folder_name)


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

    # views.py: a team folder's setting is the team's, kept on the team owner's account under the owner's path for
    # the folder, whatever title this person's feed list gives the team's top level folder (apps/team/accounts.py).
    accounts = site_accounts(user)
    resolved_folders = resolve_folders(user)
    team_folder = accounts.team_folder(folder_title, resolved_folders)
    if team_folder:
        setting_user_id, setting_title, folder_path = accounts.owner_id, team_folder.owner, team_folder.reader
    else:
        setting_user_id, setting_title, folder_path = user.pk, folder_title, folder_title

    # Parse days value
    if days is None or days == "" or days == "null":
        # Delete the setting to inherit from parent
        MFolderAutoMarkRead.delete_folder_setting(setting_user_id, setting_title)
        effective_days = None
        source = "inherited"
    else:
        try:
            days = int(days)
            if days < 0 or days > 365:
                return {"code": -1, "message": gettext("Days must be between 0 and 365")}
            MFolderAutoMarkRead.save_folder_setting(setting_user_id, setting_title, days)
            effective_days = days if days > 0 else None
            source = f"folder:{folder_title}"
        except (ValueError, TypeError):
            return {"code": -1, "message": gettext("Invalid days value")}

    # Trigger recalc for all feeds in this folder, a team folder included
    flat_folders = resolved_folders.flatten_folders()
    affected_feeds = []

    # Collect all feeds that might be affected (this folder and nested folders). The
    # setting applies to the folder at this full path and to every folder with this own
    # name, as UserSubscription._resolve_folder_auto_mark_read in apps/reader/models.py
    # resolves it. views.py: a team folder's setting is kept under its full path alone, and a setting on a folder of
    # the person's own reaches only their own folders, even under a team titled "News - Desk" for one named "News".
    own_paths = None if team_folder else set(flatten_tree(resolved_folders.personal_tree))
    for ft, feed_ids in flat_folders.items():
        in_folder = ft == folder_path or ft.startswith(folder_path + " - ")
        if own_paths is None:
            reached = in_folder
        else:
            reached = ft in own_paths and (in_folder or folder_path in ft.split(" - "))
        if reached:
            affected_feeds.extend(feed_ids)

    if affected_feeds:
        UserSubscription.objects.filter(user_id=setting_user_id, feed_id__in=affected_feeds).update(
            needs_unread_recalc=True
        )
    if team_folder:
        # views.py: every teammate's own read state of the folder's sites counts with it too (apps/team/read_rows.py).
        accounts.dirty_read_rows(affected_feeds)
        accounts.announce_state(affected_feeds, "reload:feeds")

    logging.user(
        request,
        "~FBSaving folder auto-mark-read: ~SB%s~SN days=%s" % (folder_title, days),
    )

    # Return all folder settings
    return {
        "code": 1,
        "folder_title": folder_title,
        "auto_mark_read_days": days if days != "" and days is not None else None,
        "folder_auto_mark_read": accounts.folder_auto_mark_read(resolved_folders),
    }


@ajax_login_required
@json.json_view
def get_auto_mark_read_settings(request):
    """
    Get all auto-mark-read settings for the user (folders and feeds).

    Returns folder settings and site-wide setting.
    """
    user = request.user

    # Get all folder settings, a team folder's the team's (apps/team/accounts.py)
    accounts = site_accounts(user)
    folder_settings = accounts.folder_auto_mark_read(resolve_folders(user) if accounts.team_id else None)

    # Get site-wide setting
    site_wide_days = user.profile.days_of_unread if user.profile.is_archive else None

    return {
        "code": 1,
        "folder_auto_mark_read": folder_settings,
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
