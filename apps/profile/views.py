"""User profile views: account settings, premium billing, login/signup, and preferences.

Manages user authentication (login, signup, logout), profile settings,
premium subscription management (Stripe/PayPal), notification preferences,
and account import/export (OPML).
"""

import calendar
import datetime
import functools
import json as python_json
import numbers
import re
from urllib.parse import urlencode

import dateutil
import paypalrestsdk
import requests
import stripe
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth import logout as logout_user
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.cache import cache
from django.core.mail import mail_admins
from django.db import transaction
from django.db.models import Q
from django.db.models.aggregates import Sum
from django.http import Http404, HttpResponse, HttpResponseForbidden, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.translation import gettext, gettext_lazy
from django.views.decorators.csrf import csrf_exempt, csrf_protect, ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST
from kombu.exceptions import OperationalError
from paypal.standard.forms import PayPalPaymentsForm
from paypal.standard.ipn.views import ipn as paypal_standard_ipn

from apps.analyzer import ai_credits
from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
)
from apps.api.social_auth import APP_SCHEMES, AppRedirect
from apps.profile.forms import (
    PLANS,
    AccountSettingsForm,
    DeleteAccountForm,
    ForgotPasswordForm,
    ForgotPasswordReturnForm,
    RedeemCodeForm,
    StripePlusPaymentForm,
)
from apps.profile.keyboard_shortcuts import normalize_keyboard_shortcuts, normalize_preset
from apps.profile.models import (
    GooglePlayIds,
    MDeletedUser,
    MGiftCode,
    MRedeemedCode,
    MReferral,
    PaymentHistory,
    PaypalIds,
    Profile,
    RNewUserQueue,
)
from apps.profile.session_index import sign_in
from apps.profile.tasks import TIER_NAMES, EmailStaffNotification
from apps.reader.forms import LoginForm, SignupForm
from apps.reader.models import RUserStory, UserSubscription, UserSubscriptionFolders
from apps.relevance import forgetting
from apps.relevance.signals import note_saves_and_shares
from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.social.models import MActivity, MSharedStory, MSocialProfile, MSocialServices, MSocialSubscription
from apps.team import sso_policy, sso_recovery
from apps.team.client_billing import next_invoice_terms
from apps.team.lifecycle import account_deletion_refusal, kept_account_refusal
from apps.team.models import Team, TeamAccountLock, TeamCharge
from apps.team.payments import receipt_amount, team_receipt
from apps.team.renewals import refunded_sale_user
from apps.team.saves import own_saves, saved_stories
from apps.team.sites import owned_team_site
from apps.team.stripe_billing import TEAM_PLANS, switch_team_plan, team_checkout, team_purchase_refusal
from apps.team.view_settings import team_view_settings
from utils import json_functions as json
from utils import log as logging
from utils.languages import normalize_language
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import is_true, render_to
from vendor.paypalapi.exceptions import PayPalAPIResponseError

INTEGER_FIELD_PREFS = ("feed_pane_size", "days_of_unread")
SINGLE_FIELD_PREFS = (
    "timezone",
    "hide_mobile",
    "send_emails",
    "hide_getting_started",
    "has_setup_feeds",
    "has_found_friends",
    "has_trained_intelligence",
)
SPECIAL_PREFERENCES = (
    "invoice_text",
    "old_password",
    "new_password",
    "autofollow_friends",
    "dashboard_date",
)
PREMIUM_KEYBOARD_PREFS = (
    "keyboard_shortcut_preset",
    "keyboard_shortcuts",
    "keyboard_horizontalarrows",
    "keyboard_verticalarrows",
    "arrow_scroll_spacing",
    "space_scroll_spacing",
)


@ajax_login_required
@require_POST
@json.json_view
def set_preference(request):
    code = 1
    message = ""
    new_preferences = request.POST
    if "language" in new_preferences and normalize_language(new_preferences["language"]) is None:
        return dict(code=-1, message=gettext("Unsupported language"))
    if (
        any(pref in new_preferences for pref in PREMIUM_KEYBOARD_PREFS)
        and not request.user.profile.is_premium
    ):
        return dict(
            code=-1,
            message=gettext("You must have a premium account to customize keyboard shortcuts."),
        )
    if (
        "keyboard_shortcut_preset" in new_preferences
        and normalize_preset(new_preferences["keyboard_shortcut_preset"]) is None
    ):
        return dict(code=-1, message=gettext("Unsupported keyboard shortcut preset"))

    normalized_keyboard_shortcuts = None
    if "keyboard_shortcuts" in new_preferences:
        try:
            normalized_keyboard_shortcuts = normalize_keyboard_shortcuts(
                new_preferences["keyboard_shortcuts"]
            )
        except ValueError as exc:
            return dict(code=-1, message=str(exc))

    preferences = json.decode(request.user.profile.preferences)
    for preference_name, preference_value in list(new_preferences.items()):
        if preference_name == "language":
            preference_value = normalize_language(preference_value)
        elif preference_name == "keyboard_shortcut_preset":
            preference_value = normalize_preset(preference_value)
        elif preference_name == "keyboard_shortcuts":
            preference_value = normalized_keyboard_shortcuts
        if preference_value in ["true", "false"]:
            preference_value = True if preference_value == "true" else False
        if preference_name in SINGLE_FIELD_PREFS:
            setattr(request.user.profile, preference_name, preference_value)
        elif preference_name in INTEGER_FIELD_PREFS:
            if (
                preference_name == "days_of_unread"
                and int(preference_value) != request.user.profile.days_of_unread
            ):
                UserSubscription.all_subs_needs_unread_recalc(request.user.pk)
            setattr(request.user.profile, preference_name, int(preference_value))
            if preference_name in preferences:
                del preferences[preference_name]
        elif preference_name in SPECIAL_PREFERENCES:
            if preference_name == "autofollow_friends":
                social_services = MSocialServices.get_user(request.user.pk)
                social_services.autofollow = preference_value
                social_services.save()
            elif preference_name == "dashboard_date":
                request.user.profile.dashboard_date = datetime.datetime.utcnow()
        else:
            if preference_value in ["true", "false"]:
                preference_value = True if preference_value == "true" else False
            preferences[preference_name] = preference_value
            if preference_name == "briefing_enabled":
                from apps.briefing.models import MBriefingPreferences

                briefing_prefs = MBriefingPreferences.get_or_create(request.user.pk)
                briefing_prefs.enabled = bool(preference_value)
                briefing_prefs.save()
        if preference_name == "intro_page":
            logging.user(request, "~FBAdvancing intro to page ~FM~SB%s" % preference_value)

    request.user.profile.preferences = json.encode(preferences)
    request.user.profile.save()

    logging.user(request, "~FMSaving preference: %s" % new_preferences)
    response = dict(code=code, message=message, new_preferences=new_preferences)
    return response


@ajax_login_required
@json.json_view
def get_preference(request):
    code = 1
    preference_name = request.POST.get("preference")
    preferences = json.decode(request.user.profile.preferences)

    payload = preferences
    if preference_name:
        if preference_name in SINGLE_FIELD_PREFS:
            # These live on the Profile model, not in the preferences JSON blob
            # (see set_preference above), so read the field for a fresh value.
            payload = getattr(request.user.profile, preference_name)
            if not isinstance(payload, (bool, int, str, type(None))):
                payload = str(payload)
        else:
            payload = preferences.get(preference_name)

    response = dict(code=code, payload=payload)
    return response


@csrf_protect
def login(request):
    form = LoginForm()

    if request.method == "POST":
        form = LoginForm(data=request.POST, request=request)
        if form.is_valid():
            sign_in(request, form.get_user(), "password")
            logging.user(form.get_user(), "~FG~BBOAuth Login~FW")
            return HttpResponseRedirect(request.POST["next"] or reverse("index"))
        # views.py: the right password of an account a team's single sign-on closed reads its own page, with the way
        # to ask for its sites (apps/team/sso_recovery.py); every other refusal reads this form again as before.
        if form.closed_user is not None:
            return sso_recovery.closed_page(request, form.closed_user, form.non_field_errors()[0])

    return render(
        request,
        "accounts/login.html",
        {"form": form, "next": request.POST.get("next", "") or request.GET.get("next", "")},
    )


@csrf_exempt
@ensure_csrf_cookie
def signup(request):
    form = SignupForm(prefix="signup")
    recaptcha = request.POST.get("g-recaptcha-response", None)
    recaptcha_error = None

    if settings.ENFORCE_SIGNUP_CAPTCHA:
        if not recaptcha:
            recaptcha_error = 'Please hit the "I\'m not a robot" button.'
        else:
            response = requests.post(
                "https://www.google.com/recaptcha/api/siteverify",
                {
                    "secret": settings.RECAPTCHA_SECRET_KEY,
                    "response": recaptcha,
                },
            )
            result = response.json()
            if not result["success"]:
                recaptcha_error = 'Really, please hit the "I\'m not a robot" button.'

    if request.method == "POST":
        form = SignupForm(data=request.POST, prefix="signup")
        if form.is_valid() and not recaptcha_error:
            new_user = form.save(request=request)
            sign_in(request, new_user, form.sign_in_method)
            logging.user(new_user, "~FG~SB~BBNEW SIGNUP: ~FW%s" % new_user.email)
            new_user.profile.activate_free()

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

            response = HttpResponseRedirect(request.POST["next"] or reverse("index"))
            response.delete_cookie("nb_referrer")
            response.delete_cookie("nb_gift_code")
            clear_acquisition_cookie(response)
            return response

    referrer = request.COOKIES.get("nb_referrer") or request.GET.get("ref", "")
    gift_code = request.COOKIES.get("nb_gift_code") or request.GET.get("gift", "")

    return render(
        request,
        "accounts/signup.html",
        {
            "form": form,
            "recaptcha_error": recaptcha_error,
            "next": request.POST.get("next", ""),
            "referrer": referrer,
            "gift_code": gift_code,
        },
    )


@login_required
@csrf_protect
def redeem_code(request):
    code = request.GET.get("code", None)
    form = RedeemCodeForm(initial={"gift_code": code})

    if request.method == "POST":
        form = RedeemCodeForm(data=request.POST)
        if form.is_valid():
            gift_code = request.POST["gift_code"]
            MRedeemedCode.redeem(user=request.user, gift_code=gift_code)
            return render_payment_return(request)

    return render(
        request,
        "accounts/redeem_code.html",
        {"form": form, "code": request.POST.get("code", ""), "next": request.POST.get("next", "")},
    )


@ajax_login_required
@require_POST
@json.json_view
def set_account_settings(request):
    code = -1
    message = "OK"

    form = AccountSettingsForm(user=request.user, data=request.POST)
    if form.is_valid():
        form.save()
        code = 1
    else:
        message = form.errors[list(form.errors.keys())[0]][0]

    if "invoice_text" in form.errors:
        code = -4
        message = form.errors["invoice_text"][0]

    preferences = json.decode(request.user.profile.preferences)
    payload = {
        "username": request.user.username,
        "email": request.user.email,
        "social_profile": MSocialProfile.profile(request.user.pk),
        "invoice_text": preferences.get("invoice_text", ""),
        "send_emails": request.user.profile.send_emails,
        "notify_before_renewal": preferences.get("notify_before_renewal", False),
    }
    return dict(code=code, message=message, payload=payload)


# views.py: the relevance order's five groups, highest first, as set_view_setting keeps which of them a person has
# collapsed in a site or folder, and the word it keeps for every group open.
RELEVANCE_TIERS = ("2", "1", "0", "-1", "-2")
RELEVANCE_ALL_OPEN = "none"


def relevance_collapsed_setting(value):
    """What set_view_setting keeps as a place's "t" view setting from feed_relevance_collapsed_setting: the relevance
    groups the person keeps collapsed there, their tiers among 2 to -2 comma separated, highest first, or "none" when
    every group is open, as media/js/newsblur/common/relevance_order.js reads it. None for anything else: a tier outside
    the five, one given twice, or no tier at all."""
    if value == RELEVANCE_ALL_OPEN:
        return value
    parts = value.split(",")
    if len(set(parts)) != len(parts) or not all(part in RELEVANCE_TIERS for part in parts):
        return None
    return ",".join(tier for tier in RELEVANCE_TIERS if tier in parts)


# apps/profile/views.py: per-feed/folder style + variant override keys stored inside Profile.view_settings.
STYLE_VIEW_SETTING_FIELDS = (
    ("feed_style_split_setting", "sp"),
    ("feed_style_split_variant_setting", "spv"),
    ("feed_style_titles_setting", "st"),
    ("feed_style_titles_variant_setting", "stv"),
    ("feed_style_magazine_setting", "sm"),
    ("feed_style_magazine_variant_setting", "smv"),
    ("feed_style_grid_setting", "sg"),
    ("feed_style_grid_variant_setting", "sgv"),
    ("feed_style_detail_setting", "sd"),
    ("feed_style_detail_variant_setting", "sdv"),
)

STYLE_VIEW_SETTING_AREAS = {
    "style_split": ("sp", "spv"),
    "style_titles": ("st", "stv"),
    "style_magazine": ("sm", "smv"),
    "style_grid": ("sg", "sgv"),
    "style_detail": ("sd", "sdv"),
}


DASHBOARD_DATE_FILTER_PRESETS = frozenset({"1d", "1w", "1m", "1y"})


def _normalize_dashboard_date_filter_value(raw_value):
    # apps/profile/views.py: accept rolling presets (1d/1w/1m/1y), YYYY-MM-DD dates, or empty string to clear.
    if raw_value is None:
        return None
    val = str(raw_value).strip()
    if val == "":
        return ""
    if val in DASHBOARD_DATE_FILTER_PRESETS:
        return val
    if re.match(r"^\d{4}-\d{2}-\d{2}$", val):
        try:
            datetime.datetime.strptime(val, "%Y-%m-%d")
            return val
        except ValueError:
            return None
    return None


@ajax_login_required
@require_POST
@json.json_view
def set_view_setting(request):
    code = 1
    feed_id = request.POST["feed_id"]
    feed_view_setting = request.POST.get("feed_view_setting")
    feed_order_setting = request.POST.get("feed_order_setting")
    feed_read_filter_setting = request.POST.get("feed_read_filter_setting")
    feed_layout_setting = request.POST.get("feed_layout_setting")
    feed_dashboard_count_setting = request.POST.get("feed_dashboard_count_setting")
    feed_stories_discover_setting = request.POST.get("feed_stories_discover_setting")
    feed_relevance_collapsed_setting = request.POST.get("feed_relevance_collapsed_setting")
    relevance_collapsed = None
    if feed_relevance_collapsed_setting:
        relevance_collapsed = relevance_collapsed_setting(feed_relevance_collapsed_setting)
        if relevance_collapsed is None:
            return dict(
                code=-1,
                message=gettext("Choose which relevance groups to collapse, from 2 to -2, or none."),
            )
    view_settings = json.decode(request.user.profile.view_settings or "{}")
    # views.py: a team site's or team folder's setting is the team's, kept for the team and changed by anyone who sees
    # it (apps/team/view_settings.py), so only the kinds of setting asked for are set on it.
    team_views = team_view_settings(request.user)
    team_key = team_views.team_key(feed_id)

    setting = {} if team_key else view_settings.get(feed_id, {})
    if isinstance(setting, str):
        setting = {"v": setting}
    if feed_view_setting:
        setting["v"] = feed_view_setting
    if feed_order_setting:
        setting["o"] = feed_order_setting
    if feed_read_filter_setting:
        setting["r"] = feed_read_filter_setting
    if feed_dashboard_count_setting:
        setting["d"] = feed_dashboard_count_setting
    if feed_layout_setting:
        setting["l"] = feed_layout_setting
    if feed_stories_discover_setting:
        setting["s"] = feed_stories_discover_setting
    for post_key, short_key in STYLE_VIEW_SETTING_FIELDS:
        val = request.POST.get(post_key)
        if val:
            setting[short_key] = val
    dashboard_date_requested = False
    dashboard_date_updates = {}
    for post_key, short_key in (
        ("feed_dashboard_date_filter_start_setting", "dfs"),
        ("feed_dashboard_date_filter_end_setting", "dfe"),
    ):
        if post_key in request.POST:
            dashboard_date_requested = True
            normalized = _normalize_dashboard_date_filter_value(request.POST.get(post_key))
            if normalized == "":
                dashboard_date_updates[short_key] = ""
            elif normalized and request.user.profile.is_archive:
                dashboard_date_updates[short_key] = normalized

    if team_key:
        # views.py: which relevance groups a person keeps collapsed and their personal Dashboard date filter
        # stay theirs on a team site or team folder too, kept in their own setting under the team's so a request
        # changing only those leaves the team's setting alone and can clear date filters cleanly.
        if setting or (relevance_collapsed is None and not dashboard_date_requested):
            team_views.save(team_key, setting, request.user)
        if relevance_collapsed is not None or dashboard_date_updates:
            own_setting = team_views.own(view_settings, feed_id)
            if relevance_collapsed is not None:
                own_setting["t"] = relevance_collapsed
            for short_key, val in dashboard_date_updates.items():
                if val == "":
                    own_setting.pop(short_key, None)
                else:
                    own_setting[short_key] = val
            view_settings[feed_id] = own_setting
            request.user.profile.view_settings = json.encode(view_settings)
            request.user.profile.save()
    else:
        for short_key, val in dashboard_date_updates.items():
            if val == "":
                setting.pop(short_key, None)
            else:
                setting[short_key] = val
        if relevance_collapsed is not None:
            setting["t"] = relevance_collapsed
        view_settings[feed_id] = setting
        request.user.profile.view_settings = json.encode(view_settings)
        request.user.profile.save()

    logging.user(
        request,
        "~FMView settings: %s/%s/%s/%s"
        % (feed_view_setting, feed_order_setting, feed_read_filter_setting, feed_layout_setting),
    )
    response = dict(code=code, view_settings=team_views.merged(view_settings))
    return response


@ajax_login_required
@require_POST
@json.json_view
def clear_view_setting(request):
    code = 1
    view_setting_type = request.POST.get("view_setting_type")
    target_feed_id = request.POST.get("feed_id")
    view_settings = json.decode(request.user.profile.view_settings or "{}")
    new_view_settings = {}
    removed = 0
    for feed_id, view_setting in list(view_settings.items()):
        if isinstance(view_setting, str):
            view_setting = {"v": view_setting}
        if target_feed_id and feed_id != target_feed_id:
            new_view_settings[feed_id] = view_setting
            continue
        if view_setting_type == "layout" and "l" in view_setting:
            del view_setting["l"]
            removed += 1
        elif view_setting_type == "layout_feed" and target_feed_id and "l" in view_setting:
            # views.py: mobile/web clients send layout_feed when clearing one feed/folder so older
            # production servers that ignore feed_id treat it as a no-op instead of clearing all feeds.
            del view_setting["l"]
            removed += 1
        if view_setting_type == "view" and "v" in view_setting:
            del view_setting["v"]
            removed += 1
        if view_setting_type == "order" and "o" in view_setting:
            del view_setting["o"]
            removed += 1
        if view_setting_type == "order" and "r" in view_setting:
            del view_setting["r"]
            removed += 1
        if view_setting_type in STYLE_VIEW_SETTING_AREAS:
            area_keys = STYLE_VIEW_SETTING_AREAS[view_setting_type]
            if any(k in view_setting for k in area_keys):
                for k in area_keys:
                    view_setting.pop(k, None)
                removed += 1
        elif view_setting_type == "style":
            for area_keys in STYLE_VIEW_SETTING_AREAS.values():
                if any(k in view_setting for k in area_keys):
                    for k in area_keys:
                        view_setting.pop(k, None)
                    removed += 1
        new_view_settings[feed_id] = view_setting

    request.user.profile.view_settings = json.encode(new_view_settings)
    request.user.profile.save()

    logging.user(
        request,
        "~FMClearing view settings: %s%s (found %s)"
        % (view_setting_type, f" for {target_feed_id}" if target_feed_id else "", removed),
    )
    # views.py: only the person's own are cleared; the team's for its sites and folders stay
    # (apps/team/view_settings.py).
    response = dict(
        code=code, view_settings=team_view_settings(request.user).merged(new_view_settings), removed=removed
    )
    return response


@ajax_login_required
@json.json_view
def get_view_setting(request):
    code = 1
    feed_id = request.POST["feed_id"]
    view_settings = json.decode(request.user.profile.view_settings or "{}")
    # views.py: a team site's or team folder's is the team's over the person's own (apps/team/view_settings.py).
    view_settings = team_view_settings(request.user).merged(view_settings)

    response = dict(code=code, payload=view_settings.get(feed_id))
    return response


@ajax_login_required
@require_POST
@json.json_view
def set_collapsed_folders(request):
    code = 1
    collapsed_folders = request.POST.get("collapsed_folders", "[]")

    request.user.profile.collapsed_folders = collapsed_folders
    request.user.profile.save()

    logging.user(request, "~FMCollapsing folder: %s" % collapsed_folders)
    response = dict(code=code)
    return response


def paypal_ipn(request):
    try:
        return paypal_standard_ipn(request)
    except UnicodeDecodeError as e:
        # PayPal may have returned an error page with non-ASCII characters instead of a proper IPN response
        # Log comprehensive debugging info to diagnose the encoding issue
        body = request.body
        content_type = request.META.get("CONTENT_TYPE", "unknown")

        # Try various encodings to see what works
        encodings_tried = {}
        for encoding in ["utf-8", "latin-1", "iso-8859-1", "windows-1252"]:
            try:
                decoded = body.decode(encoding)
                encodings_tried[encoding] = f"SUCCESS (len={len(decoded)})"
            except Exception as decode_error:
                encodings_tried[encoding] = f"FAILED: {decode_error}"

        # Get context around the problematic byte
        error_pos = e.start if hasattr(e, "start") else 0
        context_start = max(0, error_pos - 50)
        context_end = min(len(body), error_pos + 50)
        context_bytes = body[context_start:context_end]

        logging.error(
            f"PayPal IPN UnicodeDecodeError: {e}\n"
            f"Content-Type: {content_type}\n"
            f"Body length: {len(body)} bytes\n"
            f"Error position: {error_pos}\n"
            f"Context bytes (pos {context_start}-{context_end}): {context_bytes!r}\n"
            f"Hex dump: {context_bytes.hex()}\n"
            f"Encoding attempts: {encodings_tried}\n"
            f"Full body (latin-1): {body.decode('latin-1', errors='replace')!r}"
        )
        return HttpResponse("Invalid PayPal IPN response encoding", status=400)
    except AssertionError:
        # Paypal may have sent webhooks to ipn, so redirect
        logging.user(request, f" ---> Paypal IPN to webhooks redirect: {request.body}")
        return paypal_webhooks(request)


def find_paypal_user(data, custom_field="custom_id"):
    """Find user from PayPal webhook data with fallbacks.

    Tries multiple methods to find the user:
    1. custom_id or custom field (set during subscription creation)
    2. PaypalIds lookup by subscription ID
    3. User lookup by subscriber email

    Returns None silently for non-NewsBlur webhooks (e.g., Crabigator).
    """
    resource = data.get("resource", {})

    # Try custom field first (custom_id or custom)
    custom_value = resource.get(custom_field)
    if custom_value:
        try:
            return User.objects.get(pk=int(custom_value))
        except (User.DoesNotExist, ValueError):
            pass

    # Fallback 1: Look up by subscription ID in PaypalIds.
    # Use filter() rather than get() because duplicate PaypalIds rows can share
    # a paypal_sub_id (e.g. retried webhooks). If duplicates all belong to the
    # same user we can safely return that user; if they span multiple users the
    # match is ambiguous and we fall through rather than risk applying a webhook
    # to the wrong account.
    sub_id = resource.get("id") or resource.get("billing_agreement_id")
    if sub_id:
        paypal_ids = list(PaypalIds.objects.filter(paypal_sub_id=sub_id).select_related("user"))
        distinct_user_ids = {p.user_id for p in paypal_ids if p.user_id}
        if len(distinct_user_ids) > 1:
            logging.user(
                None,
                f" ~FR~SBPayPal webhook: multiple users share paypal_sub_id={sub_id} "
                f"users={sorted(distinct_user_ids)} - skipping PaypalIds lookup",
            )
        elif paypal_ids:
            paypal_id = max(paypal_ids, key=lambda p: p.id)
            if paypal_id.user:
                return paypal_id.user

    # Fallback 2: Look up by subscriber email
    subscriber = resource.get("subscriber", {})
    email = subscriber.get("email_address")
    if email:
        try:
            return User.objects.get(email__iexact=email)
        except User.DoesNotExist:
            pass

    # Only log error if there was a custom field (indicating an intended NewsBlur webhook)
    # If no custom field, this is likely a non-NewsBlur webhook (e.g., Crabigator) - ignore silently
    if custom_value:
        logging.user(
            None,
            f" ~FR~SBPayPal webhook user not found - "
            f"event_type={data.get('event_type')} "
            f"resource_id={resource.get('id')} "
            f"billing_agreement_id={resource.get('billing_agreement_id')} "
            f"subscriber_email={email} "
            f"payer_id={subscriber.get('payer_id')} "
            f"custom_field={custom_field}={custom_value}",
        )
    else:
        logging.debug(f" ---> PayPal webhook for non-NewsBlur product, ignoring: {data.get('event_type')}")

    return None


def _sent_by_paypal(request, data):
    """views.py: with settings.PAYPAL_WEBHOOK_ID set, a notification is acted on only once PayPal's
    verify-webhook-signature API confirms, from its transmission headers, that PayPal sent this event to that
    webhook. Without it the notification is acted on as sent, and outside development and tests each one reports an
    error, so a missing id is noticed."""
    webhook_id = getattr(settings, "PAYPAL_WEBHOOK_ID", "")
    if not webhook_id:
        if not (settings.DEBUG or getattr(settings, "TEST_DEBUG", False)):
            # views.py: one fixed message, without the notification, so Sentry keeps every report in one issue.
            logging.error("PayPal webhook id is not configured, so a PayPal notification was not verified")
        return True
    headers = request.META
    try:
        response = Profile.paypal_app_api().post(
            "/v1/notifications/verify-webhook-signature",
            {
                "auth_algo": headers.get("HTTP_PAYPAL_AUTH_ALGO", ""),
                "cert_url": headers.get("HTTP_PAYPAL_CERT_URL", ""),
                "transmission_id": headers.get("HTTP_PAYPAL_TRANSMISSION_ID", ""),
                "transmission_sig": headers.get("HTTP_PAYPAL_TRANSMISSION_SIG", ""),
                "transmission_time": headers.get("HTTP_PAYPAL_TRANSMISSION_TIME", ""),
                "webhook_id": webhook_id,
                "webhook_event": data,
            },
        )
    except (paypalrestsdk.exceptions.ConnectionError, requests.exceptions.RequestException) as e:
        logging.user(request, f" ---> Paypal webhook not verified, PayPal couldn't be asked: {e}")
        return False
    return response.get("verification_status") == "SUCCESS"


def paypal_webhooks(request):
    try:
        data = json.decode(request.body)
    except python_json.decoder.JSONDecodeError:
        # Kick it over to paypal ipn
        return paypal_standard_ipn(request)

    # json.decode hands an empty body straight back, and a well-formed JSON body can
    # still be a list or a string, so anything but a dict has no webhook to dispatch.
    if not isinstance(data, dict):
        logging.user(request, f" ---> Paypal webhooks unparseable body, ignoring: {request.body[:200]}")
        return HttpResponse("OK")

    if not data.get("event_type"):
        logging.user(request, f" ---> Paypal webhooks missing event_type, ignoring: {data}")
        return HttpResponse("OK")

    if not _sent_by_paypal(request, data):
        logging.user(request, f" ---> Paypal webhook refused, PayPal didn't verify it: {data['event_type']}")
        return HttpResponse("Invalid signature.", status=400)

    logging.user(request, f" ---> Paypal webhooks {data['event_type']} data: {data}")

    if data["event_type"] == "BILLING.SUBSCRIPTION.CREATED":
        # Don't start a subscription but save it in case the payment comes before the subscription activation
        user = find_paypal_user(data, custom_field="custom_id")
        if user:
            user.profile.store_paypal_sub_id(data["resource"]["id"], skip_save_primary=True)
    elif data["event_type"] in ["BILLING.SUBSCRIPTION.ACTIVATED", "BILLING.SUBSCRIPTION.UPDATED"]:
        user = find_paypal_user(data, custom_field="custom_id")
        if user:
            # Don't promote a SUSPENDED/CANCELLED sub to primary. When upgrading
            # (e.g. premium -> archive), suspending the old sub fires UPDATED for it,
            # which would otherwise overwrite paypal_sub_id with the now-dead old sub.
            resource_status = data["resource"].get("status")
            is_active_status = resource_status in ["ACTIVE", "APPROVED", "APPROVAL_PENDING"]
            # A switch to a lower plan replaces the primary subscription, so this reads it before
            # store_paypal_sub_id makes the new one primary (apps/profile/models.py).
            lower_plan_switch = None
            if data["event_type"] == "BILLING.SUBSCRIPTION.ACTIVATED" and is_active_status:
                lower_plan_switch = user.profile.lower_plan_from_paypal_activation(data["resource"])
            user.profile.store_paypal_sub_id(data["resource"]["id"], skip_save_primary=not is_active_status)
            # plan_id = data['resource']['plan_id']
            # if plan_id == Profile.plan_to_paypal_plan_id('premium'):
            #     user.profile.activate_premium()
            # elif plan_id == Profile.plan_to_paypal_plan_id('archive'):
            #     user.profile.activate_archive()
            # elif plan_id == Profile.plan_to_paypal_plan_id('pro'):
            #     user.profile.activate_pro()
            # Only cancel Stripe when a new PayPal sub is freshly activated. UPDATED
            # events also fire for SUSPENDED/CANCELLED subs and for the old sub when
            # swapping plans; those must not nuke a fresh Stripe sub. The previous
            # guard (active_provider != "stripe") backfired for long-term Stripe
            # users switching to PayPal — their active_provider was already "stripe",
            # so the cancel was skipped and the old Stripe sub kept auto-renewing.
            is_fresh_activation = data["event_type"] == "BILLING.SUBSCRIPTION.ACTIVATED" and is_active_status
            # views.py: while the account owns a team that is paid for, a plan bought meanwhile is recorded beneath
            # the team's (apps/team/grants.py), so the team's Stripe subscription and the account's older
            # subscriptions are left as they are, without the refunds and cancellations here.
            owns_paid_team = Team.paid_for(datetime.datetime.now()).filter(owner_id=user.pk).exists()
            if is_fresh_activation and not owns_paid_team:
                if user.profile.stripe_id:
                    user.profile.refund_prorated_stripe_payment()
                user.profile.cancel_premium_stripe()
            user.profile.setup_premium_history()
            if data["event_type"] == "BILLING.SUBSCRIPTION.ACTIVATED" and not owns_paid_team:
                user.profile.cancel_and_prorate_existing_paypal_subscriptions(data)
            if lower_plan_switch:
                # Last, once the older subscription is suspended: the history sync above can still read it
                # as live and raise the account straight back to its plan.
                user.profile.finish_paypal_switch_to_lower_plan(lower_plan_switch)
    elif data["event_type"] == "PAYMENT.SALE.COMPLETED":
        user = find_paypal_user(data, custom_field="custom")
        if user:
            user.profile.setup_premium_history()
    elif data["event_type"] == "PAYMENT.CAPTURE.REFUNDED":
        user = find_paypal_user(data, custom_field="custom_id")
        if user:
            user.profile.setup_premium_history()
    elif data["event_type"] in ["PAYMENT.SALE.REFUNDED", "PAYMENT.SALE.REVERSED"]:
        # views.py: these name only the sale, so whose it is comes from PayPal's record of the sale.
        user = refunded_sale_user(data["resource"])
        if user:
            user.profile.setup_premium_history()
    elif data["event_type"] in ["BILLING.SUBSCRIPTION.CANCELLED", "BILLING.SUBSCRIPTION.SUSPENDED"]:
        user = find_paypal_user(data, custom_field="custom_id")
        if user:
            user.profile.setup_premium_history()

    return HttpResponse("OK")


def find_google_play_user(purchase_token):
    try:
        gp_id = GooglePlayIds.objects.get(purchase_token=purchase_token)
        return gp_id.user
    except GooglePlayIds.DoesNotExist:
        return None


# views.py: every product NewsBlur sells on Google Play, the plans of an account's own. Team plans are sold through
# Stripe on the web alone (apps/team/stripe_billing.py), so a purchase or notification of any other product starts
# nothing.
GOOGLE_PLAY_PRODUCTS = (
    "nb.premium.36",
    "nb.premium.archive.99",
    "nb.premium.archive.extra.159",
    "nb.premium.pro.299",
)
# views.py: the notices from Google Play after which the plan runs on: RECOVERED, RENEWED, PURCHASED and RESTARTED.
GOOGLE_PLAY_PAID_NOTIFICATIONS = (1, 2, 4, 7)
# views.py: those that take a payment. RESTARTED turns renewal back on before the paid period ends and charges nothing.
GOOGLE_PLAY_CHARGE_NOTIFICATIONS = (1, 2, 4)


def google_play_order_accounts(order_id):
    """The ids of the accounts an order from Google Play is on record for, from every Android plan's payments.
    Google numbers a subscription's renewals GPA.1234..0, GPA.1234..1 and so on after the purchase GPA.1234, so a
    renewal is on record for an account that has the purchase it renews, or an earlier renewal of it."""
    if not order_id:
        return []
    purchase_order_id = order_id.split("..")[0]
    payments = PaymentHistory.objects.filter(
        payment_provider__startswith="android-", user__isnull=False
    ).filter(
        Q(payment_identifier=order_id)
        | Q(payment_identifier=purchase_order_id)
        | Q(payment_identifier__startswith=purchase_order_id + "..")
    )
    return sorted(set(payments.values_list("user_id", flat=True)))


def find_google_play_user_by_order(order_id):
    """The one account an order from Google Play is on record for. None when no account has it, and also when two
    do, as when one purchase was filed from two accounts: whose subscription it is isn't guessed at."""
    user_ids = google_play_order_accounts(order_id)
    if len(user_ids) != 1:
        return None
    return User.objects.filter(pk=user_ids[0]).first()


def get_google_play_subscription(purchase_token):
    if not getattr(settings, "GOOGLE_PLAY_SERVICE_ACCOUNT_INFO", None):
        logging.debug(" ---> Google Play service account not configured")
        return None

    try:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build

        credentials = service_account.Credentials.from_service_account_info(
            settings.GOOGLE_PLAY_SERVICE_ACCOUNT_INFO,
            scopes=["https://www.googleapis.com/auth/androidpublisher"],
        )
        service = build("androidpublisher", "v3", credentials=credentials)
        result = (
            service.purchases()
            .subscriptionsv2()
            .get(
                packageName=settings.GOOGLE_PLAY_PACKAGE_NAME,
                token=purchase_token,
            )
            .execute()
        )
        return result
    except Exception as e:
        logging.debug(" ---> Google Play API error: %s" % e)
        return None


def google_play_confirms_plain_archive(subscription_info, product_id):
    """Whether Google's subscriptionsv2 record says this purchase token is live on plain Archive now."""
    if not subscription_info or not product_id:
        return False
    if "premium.archive" not in product_id or "premium.archive.extra" in product_id:
        return False
    live_states = ("SUBSCRIPTION_STATE_ACTIVE", "SUBSCRIPTION_STATE_IN_GRACE_PERIOD")
    if subscription_info.get("subscriptionState") not in live_states:
        return False
    return any(item.get("productId") == product_id for item in subscription_info.get("lineItems", []))


def handle_google_play_notification(user, notification_type, purchase_token, subscription_id):
    """Returns False when Google has to send the notification again."""
    from apps.profile.store_receipts import live_google_product

    NOTIFICATION_NAMES = {
        1: "RECOVERED",
        2: "RENEWED",
        3: "CANCELED",
        4: "PURCHASED",
        5: "ON_HOLD",
        6: "IN_GRACE_PERIOD",
        7: "RESTARTED",
        9: "DEFERRED",
        10: "PAUSED",
        12: "REVOKED",
        13: "EXPIRED",
    }
    type_name = NOTIFICATION_NAMES.get(notification_type, "UNKNOWN(%s)" % notification_type)
    logging.user(user, "~BM~FBGoogle Play RTDN: %s for %s" % (type_name, subscription_id))

    if notification_type in GOOGLE_PLAY_PAID_NOTIFICATIONS:
        # RECOVERED, RENEWED, PURCHASED, RESTARTED -> activate/record payment
        # Anyone can post to google_play_rtdn, so the plan comes from Google's record of the subscription
        # and never from the notification.
        subscription_info = get_google_play_subscription(purchase_token)
        if not subscription_info:
            return False
        product_id = live_google_product(subscription_info)
        if not product_id:
            logging.user(user, "~BM~FBGoogle Play subscription isn't live, ignoring: %s" % subscription_id)
            return True

        user.profile.activate_android_premium(
            order_id=subscription_info.get("latestOrderId"),
            product_id=product_id,
        )
        billed_elsewhere = user.profile.active_provider not in (None, "", "google-play")
        if google_play_confirms_plain_archive(subscription_info, product_id) and not billed_elsewhere:
            # A crossgrade from Archive Extra back to Archive. Checked even when the app's receipt already
            # recorded this order, and only on Google's word, since a late notification can name an old product.
            # Extra that Stripe or PayPal bills for stays, even while an old Play Archive keeps renewing.
            user.profile.activate_archive(downgrade_extra=True)
        if not (billed_elsewhere and user.profile.is_archive_extra):
            # Leaving the other store's claim in place keeps the guard above working when Google retries this
            # notification, since a duplicate order skips the history sync that set it.
            user.profile.active_provider = "google-play"
        user.profile.premium_renewal = True
        user.profile.save()

    elif notification_type == 3:
        # CANCELED -> keep premium until expiry but mark renewal off
        user.profile.premium_renewal = False
        user.profile.save()

    elif notification_type in (12, 13):
        # REVOKED, EXPIRED -> deactivate
        user.profile.setup_premium_history()
        if user.profile.active_provider == "google-play":
            user.profile.deactivate_premium()

    elif notification_type in (5, 6):
        # ON_HOLD, IN_GRACE_PERIOD -> keep premium active for now
        pass

    return True


@csrf_exempt
def google_play_rtdn(request):
    import base64

    try:
        envelope = json.decode(request.body)
        message_data = base64.b64decode(envelope["message"]["data"])
        notification = json.decode(message_data)
    except Exception as e:
        logging.debug(" ---> Google Play RTDN parse error: %s" % e)
        return HttpResponse("Bad Request", status=400)

    logging.debug(" ---> Google Play RTDN received: %s" % notification)

    sub_notification = notification.get("subscriptionNotification")
    if not sub_notification:
        if notification.get("testNotification"):
            logging.debug(" ---> Google Play RTDN test notification received")
        return HttpResponse("OK")

    purchase_token = sub_notification["purchaseToken"]
    notification_type = sub_notification["notificationType"]
    subscription_id = sub_notification.get("subscriptionId", "")

    logging.debug(
        " ---> Google Play RTDN type=%s subscription=%s token=%s..."
        % (notification_type, subscription_id, purchase_token[:20])
    )

    if subscription_id and subscription_id not in GOOGLE_PLAY_PRODUCTS:
        logging.debug(" ---> Google Play RTDN for a product NewsBlur doesn't sell: %s" % subscription_id)
        return HttpResponse("OK")

    # Look up user by purchase token
    user = find_google_play_user(purchase_token)

    # Fallback: call Google Play API to get order ID and match against PaymentHistory. The token is stored once the
    # account is found, so its later notifications find it directly.
    latest_order_id = ""
    if not user:
        subscription_info = get_google_play_subscription(purchase_token)
        if subscription_info:
            latest_order_id = subscription_info.get("latestOrderId", "")
            user = find_google_play_user_by_order(latest_order_id)
            if user:
                user.profile.store_google_play_ids(
                    purchase_token=purchase_token,
                    product_id=subscription_id,
                    order_id=latest_order_id,
                )

    if not user:
        logging.debug(" ---> Google Play RTDN user not found for token=%s..." % purchase_token[:20])
        # views.py: Google took a payment for an order that no one account here has on record, so staff hear of it,
        # once an order, and can find whose it is in the Play Console.
        unmatched_key = "google_play_order_unmatched:%s" % latest_order_id
        if (
            latest_order_id
            and notification_type in GOOGLE_PLAY_CHARGE_NOTIFICATIONS
            and cache.add(unmatched_key, True, 60 * 60 * 24 * 30)
        ):
            account_ids = google_play_order_accounts(latest_order_id)
            if account_ids:
                on_record = "%s accounts have it on record (ids %s), so it isn't known whose it is" % (
                    len(account_ids),
                    ", ".join(str(account_id) for account_id in account_ids),
                )
            else:
                on_record = "no account has that order or the purchase it renews on record"
            try:
                EmailStaffNotification.delay(
                    event_type="google_play_order_unmatched",
                    subject="Google Play payment with no one account: %s" % latest_order_id,
                    body="Google Play reports a payment for %s, order %s, and %s. No plan was extended. The Play "
                    "Console shows who the order belongs to."
                    % (subscription_id or "a subscription", latest_order_id, on_record),
                )
            except OperationalError:
                # views.py: the message never left, so the next delivery of this notice tries again.
                cache.delete(unmatched_key)
                raise
        return HttpResponse("OK")

    if not handle_google_play_notification(user, notification_type, purchase_token, subscription_id):
        return HttpResponse(status=503)

    return HttpResponse("OK")


def paypal_form(request):
    domain = Site.objects.get_current().domain
    if settings.DEBUG:
        domain = "73ee-71-233-245-159.ngrok.io"

    paypal_dict = {
        "cmd": "_xclick-subscriptions",
        "business": "samuel@ofbrooklyn.com",
        "a3": "12.00",  # price
        "p3": 1,  # duration of each unit (depends on unit)
        "t3": "Y",  # duration unit ("M for Month")
        "src": "1",  # make payments recur
        "sra": "1",  # reattempt payment on payment error
        "no_note": "1",  # remove extra notes (optional)
        "item_name": "NewsBlur Premium Account",
        "notify_url": "https://%s%s" % (domain, reverse("paypal-ipn")),
        "return_url": "https://%s%s" % (domain, reverse("paypal-return")),
        "cancel_return": "https://%s%s" % (domain, reverse("index")),
        "custom": request.user.username,
    }

    # Create the instance.
    form = PayPalPaymentsForm(initial=paypal_dict, button_type="subscribe")

    logging.user(request, "~FBLoading paypal/feedchooser")

    # Output the button.
    return HttpResponse(form.render(), content_type="text/html")


# The plans a payment return page can wait for. "trial" is the premium trial, and a team plan's page waits for
# the team (apps/team/billing.py record_team_payment starts it).
PAYMENT_RETURN_PLANS = ("trial", "premium", "archive", "archive_extra", "pro") + TEAM_PLANS
# How many of the account's sites the return page shows.
PAYMENT_RETURN_SITES = 100
# The poll on which the return page reads the account's subscriptions from the payment provider, and
# the poll on which it stops waiting.
PAYMENT_RETURN_SYNC_RETRY = 8
PAYMENT_RETURN_LAST_RETRY = 30


def payment_return_sites(user):
    """The account's most opened sites. The return page lights each one up once it is turned on."""
    subs = UserSubscription.objects.filter(user=user).order_by("-feed_opens", "feed_id")
    rows = subs.values("feed_id", "active", "user_title", "feed__feed_title")[:PAYMENT_RETURN_SITES]
    return [
        {
            "feed_id": row["feed_id"],
            "active": row["active"],
            "title": row["user_title"] or row["feed__feed_title"] or "",
        }
        for row in rows
    ]


def render_payment_return(request, plan=None):
    """The page shown after a checkout, a plan switch, a redeemed code or a new trial
    (templates/reader/payment_return.xhtml). It polls profile_is_premium until the plan is on."""
    if plan not in PAYMENT_RETURN_PLANS:
        plan = None
    switched = is_true(request.GET.get("switched"))
    return render(
        request,
        "reader/payment_return.xhtml",
        {
            "user_profile": request.user.profile,
            "plan": plan,
            "switched": switched,
            "team_plan": plan in TEAM_PLANS,
            "sites": payment_return_sites(request.user),
        },
    )


@login_required
def paypal_return(request):
    # Stripe checkouts and plan switches land here too and name their plan in the query string.
    return render_payment_return(request, plan=request.GET.get("plan"))


@login_required
def paypal_archive_return(request):
    plan = request.GET.get("plan")
    return render_payment_return(request, plan=plan if plan == "archive_extra" else "archive")


@login_required
def paypal_pro_return(request):
    return render_payment_return(request, plan="pro")


@login_required
def activate_premium(request):
    return HttpResponseRedirect(reverse("index"))


@login_required
def activate_premium_trial(request):
    """Page that activates a premium trial and shows progress like payment returns."""
    profile = request.user.profile
    success = profile.start_premium_trial()

    if not success:
        return HttpResponseRedirect(reverse("index"))

    return render_payment_return(request, plan="trial")


def payment_return_plan_active(profile, plan):
    """Whether the account holds at least the plan its return page is waiting for."""
    if plan in TEAM_PLANS:
        # views.py: a team plan is on once the account owns an active team on it, and Enterprise covers Team.
        team = Team.objects.filter(owner_id=profile.user_id, status=Team.STATUS_ACTIVE).first()
        return bool(team) and (plan == Team.PLAN_TEAM or team.plan == Team.PLAN_TEAM_ENTERPRISE)
    if plan == "pro":
        return bool(profile.is_pro)
    if plan == "archive_extra":
        return bool(profile.is_archive_extra or profile.is_pro)
    if plan == "archive":
        return bool(profile.is_archive)
    if plan == "trial":
        return bool(profile.is_premium)
    # Premium, or a return page that names no plan: paid Premium or anything above it. An account still
    # on its trial has is_premium set as well, so the trial flag has to be gone.
    return bool(profile.is_premium and not profile.is_premium_trial)


@ajax_login_required
@json.json_view
def profile_is_premium(request):
    """What the return page polls (media/js/newsblur/payments/payment_return.js). `ready` tells it to
    leave: the plan is on, and the account's sites are either all on or their count stopped changing
    since the last poll. Muted sites and sites past the plan's limit stay off, so the count of sites
    turned on may never reach the total."""
    plan = request.GET.get("plan")
    if plan not in PAYMENT_RETURN_PLANS:
        plan = None
    try:
        retries = int(request.GET.get("retries", 0))
    except ValueError:
        retries = 0

    profile = Profile.objects.get(user=request.user)
    plan_active = payment_return_plan_active(profile, plan)
    last_poll = retries >= PAYMENT_RETURN_LAST_RETRY
    # The early read and the last one each get their own minute-long hold, so open tabs and repeated polls
    # share a read while the last poll still gets a fresh one.
    sync_key = "payment_return_sync:%s:%s" % (request.user.pk, "last" if last_poll else "early")
    sync_due = retries == PAYMENT_RETURN_SYNC_RETRY or last_poll
    if not plan_active and sync_due and cache.add(sync_key, True, 60):
        # The provider's notification is late, so read the account's subscriptions from Stripe and
        # PayPal now (apps/profile/models.py setup_premium_history).
        try:
            profile.setup_premium_history()
        except (stripe.error.StripeError, paypalrestsdk.exceptions.ConnectionError) as e:
            logging.user(request, "~FRPayment return couldn't read the account's subscriptions: %s" % e)
        profile = Profile.objects.get(user=request.user)
        plan_active = payment_return_plan_active(profile, plan)

    subs = UserSubscription.objects.filter(user=request.user)
    total_subs = subs.count()
    activated_subs = subs.filter(active=True).count()

    code = 0
    if last_poll:
        code = -1
        if not plan_active:
            plan_names = {
                "trial": "Premium trial",
                "archive": "Premium archive",
                "archive_extra": "Premium archive extra",
                "pro": "Premium pro",
                "team": "Premium team",
                "team_enterprise": "Premium team enterprise",
            }
            subject = "%s activation failed: %s (%s/%s)" % (
                plan_names.get(plan, "Premium"),
                request.user,
                activated_subs,
                total_subs,
            )
            message = """User: %s (%s) -- Email: %s""" % (
                request.user.username,
                request.user.pk,
                request.user.email,
            )
            mail_admins(subject, message)
            # views.py: a team plan's payment starts a team, never a plan of the account's own.
            if plan not in TEAM_PLANS and not profile.is_premium:
                profile.activate_premium()
                profile = Profile.objects.get(user=request.user)
                plan_active = payment_return_plan_active(profile, plan)
                activated_subs = subs.filter(active=True).count()

    sites_settled = activated_subs >= total_subs or request.GET.get("activated") == str(activated_subs)
    return {
        "code": code,
        "ready": plan_active and sites_settled,
        "plan_active": plan_active,
        # Return pages loaded before payment_return.js read these two.
        "is_premium": profile.is_premium,
        "is_premium_archive": profile.is_archive,
        "activated_subs": activated_subs,
        "total_subs": total_subs,
        "active_feed_ids": [site["feed_id"] for site in payment_return_sites(request.user) if site["active"]],
    }


# views.py: the products an app may post as a product id and a transaction id, and what starts each. Any other product
# starts nothing.
IOS_RECEIPT_ACTIVATIONS = {
    "newsblur_premium_auto_renew_24": "activate_ios_premium",
    "newsblur_premium_auto_renew_36": "activate_ios_premium",
    "newsblur_premium_archive": "activate_ios_archive",
    "newsblur_premium_archive_extra": "activate_ios_archive_extra",
    "newsblur_premium_pro": "activate_ios_pro",
}
# views.py: why an App Store purchase the app posted didn't change the account's plan (save_ios_receipt).
IOS_PURCHASE_MESSAGES = {
    "unknown_product": gettext_lazy("That isn't a NewsBlur plan, so your plan hasn't changed."),
    "not_verified": gettext_lazy(
        "The App Store couldn't confirm this purchase, so your plan hasn't changed."
    ),
    "verify_later": gettext_lazy(
        "The App Store couldn't be reached to confirm this purchase. Try again shortly."
    ),
    "other_account": gettext_lazy("This purchase belongs to another NewsBlur account."),
    "ended": gettext_lazy("This purchase has ended or was refunded, so your plan hasn't changed."),
}


def _ios_purchase_response(user, reason=None):
    """views.py: the account's plan, as the iOS and Android apps read it after a purchase, with code -1 and why when
    the purchase didn't change it."""
    response = dict(Profile.objects.get(user=user).canonical(), code=1)
    if reason:
        response.update(code=-1, reason=reason, message=str(IOS_PURCHASE_MESSAGES[reason]))
    return response


@ajax_login_required
@json.json_view
def save_ios_receipt(request):
    signed_transaction = request.POST.get("signed_transaction")
    if signed_transaction:
        return _save_signed_ios_purchase(request, signed_transaction)

    from apps.profile.apple_notifications import AppleRestoreUnavailable
    from apps.profile.store_receipts import REFUSED, save_apple_receipt

    product_identifier = request.POST.get("product_identifier")
    transaction_identifier = request.POST.get("transaction_identifier")

    logging.user(request, "~BM~FBSaving iOS Receipt: %s %s" % (product_identifier, transaction_identifier))

    if product_identifier not in IOS_RECEIPT_ACTIVATIONS:
        logging.user(request, "~BM~FRNot saving iOS Receipt for an unknown product: %s" % product_identifier)
        return _ios_purchase_response(request.user, "unknown_product")

    try:
        outcome = save_apple_receipt(request.user, product_identifier, transaction_identifier)
    except AppleRestoreUnavailable:
        logging.user(request, "~FRUnable to verify iOS restore with Apple")
        return HttpResponse(status=503)
    logging.user(
        request, "~BM~FBiOS Receipt %s: %s %s" % (outcome, product_identifier, transaction_identifier)
    )
    if outcome == REFUSED:
        return HttpResponseForbidden()

    return request.user.profile


def _save_signed_ios_purchase(request, signed_transaction):
    """views.py: a purchase posted as the transaction StoreKit signed, verified as Apple's before it changes anything
    (apps/profile/apple_notifications.py process_apple_purchase)."""
    from appstoreserverlibrary.signed_data_verifier import VerificationException, VerificationStatus

    from apps.profile.apple_notifications import process_apple_purchase

    try:
        reason = process_apple_purchase(request.user, signed_transaction)
    except VerificationException as exc:
        # Never log signed receipts or secrets from requests in apps/profile/views.py.
        retryable = exc.status == VerificationStatus.RETRYABLE_VERIFICATION_FAILURE
        reason = "verify_later" if retryable else "not_verified"
    except ValueError:
        reason = "not_verified"
    logging.user(request, "~BM~FBSaving signed iOS purchase: %s" % (reason or "applied"))
    return _ios_purchase_response(request.user, reason)


@ajax_login_required
@json.json_view
def save_android_receipt(request):
    from apps.profile.store_receipts import REFUSED, save_google_receipt

    order_id = request.POST.get("order_id")
    product_id = request.POST.get("product_id")

    logging.user(request, "~BM~FBSaving Android Receipt: %s %s" % (product_id, order_id))

    # views.py: a product NewsBlur doesn't sell on Google Play starts nothing.
    if product_id and product_id not in GOOGLE_PLAY_PRODUCTS:
        logging.user(request, "~BM~FRNot saving Android Receipt for an unknown product: %s" % product_id)
        return _ios_purchase_response(request.user, "unknown_product")

    outcome = save_google_receipt(request.user, product_id, order_id)
    logging.user(request, "~BM~FBAndroid Receipt %s: %s %s" % (outcome, product_id, order_id))
    if outcome == REFUSED:
        return HttpResponseForbidden()

    return request.user.profile


@login_required
def stripe_form(request):
    user = request.user
    success_updating = False
    stripe.api_key = settings.STRIPE_SECRET
    plan = PLANS[0][0]
    renew = is_true(request.GET.get("renew", False))
    error = None

    if request.method == "POST":
        zebra_form = StripePlusPaymentForm(request.POST, email=user.email)
        if zebra_form.is_valid():
            user.email = zebra_form.cleaned_data["email"]
            user.save()
            customer = None
            current_premium = (
                user.profile.is_premium
                and user.profile.premium_expire
                and user.profile.premium_expire > datetime.datetime.now()
            )

            # Are they changing their existing card?
            if user.profile.stripe_id:
                customer = stripe.Customer.retrieve(user.profile.stripe_id)
                try:
                    card = customer.sources.create(source=zebra_form.cleaned_data["stripe_token"])
                except stripe.error.CardError:
                    error = "This card was declined."
                else:
                    customer.default_card = card.id
                    customer.save()
                    user.profile.strip_4_digits = zebra_form.cleaned_data["last_4_digits"]
                    user.profile.save()
                    user.profile.activate_premium()  # TODO: Remove, because webhooks are slow
                    success_updating = True
            else:
                try:
                    customer = stripe.Customer.create(
                        **{
                            "source": zebra_form.cleaned_data["stripe_token"],
                            "plan": zebra_form.cleaned_data["plan"],
                            "email": user.email,
                            "description": user.username,
                        }
                    )
                except stripe.error.CardError:
                    error = "This card was declined."
                else:
                    user.profile.strip_4_digits = zebra_form.cleaned_data["last_4_digits"]
                    user.profile.stripe_id = customer.id
                    user.profile.save()
                    user.profile.activate_premium()  # TODO: Remove, because webhooks are slow
                    success_updating = True

            # Check subscription to ensure latest plan, otherwise cancel it and subscribe
            if success_updating and customer and customer.subscriptions.total_count == 1:
                subscription = customer.subscriptions.data[0]
                if subscription["plan"]["id"] != "newsblur-premium-36":
                    for sub in customer.subscriptions:
                        sub.delete()
                    customer = stripe.Customer.retrieve(user.profile.stripe_id)

            if success_updating and customer and customer.subscriptions.total_count == 0:
                params = dict(
                    customer=customer.id,
                    items=[
                        {
                            "plan": "newsblur-premium-36",
                        },
                    ],
                )
                premium_expire = user.profile.premium_expire
                if current_premium and premium_expire:
                    if premium_expire < (datetime.datetime.now() + datetime.timedelta(days=365)):
                        params["billing_cycle_anchor"] = premium_expire.strftime("%s")
                        params["trial_end"] = premium_expire.strftime("%s")
                stripe.Subscription.create(**params)

    else:
        zebra_form = StripePlusPaymentForm(email=user.email, plan=plan)

    if success_updating:
        return render_payment_return(request)

    new_user_queue_count = RNewUserQueue.user_count()
    new_user_queue_position = RNewUserQueue.user_position(request.user.pk)
    new_user_queue_behind = 0
    if new_user_queue_position >= 0:
        new_user_queue_behind = new_user_queue_count - new_user_queue_position
        new_user_queue_position -= 1

    immediate_charge = True
    if user.profile.premium_expire and user.profile.premium_expire > datetime.datetime.now():
        immediate_charge = False

    logging.user(request, "~BM~FBLoading Stripe form")

    return render(
        request,
        "profile/stripe_form.xhtml",
        {
            "zebra_form": zebra_form,
            "publishable": settings.STRIPE_PUBLISHABLE,
            "success_updating": success_updating,
            "new_user_queue_count": new_user_queue_count - 1,
            "new_user_queue_position": new_user_queue_position,
            "new_user_queue_behind": new_user_queue_behind,
            "renew": renew,
            "immediate_charge": immediate_charge,
            "error": error,
        },
    )


@login_required
def switch_stripe_subscription(request):
    plan = request.POST.get("plan")
    if not plan:
        return HttpResponseRedirect(reverse("index"))
    if plan == "change_stripe":
        return stripe_checkout(request)
    elif plan == "change_paypal":
        paypal_url = request.user.profile.paypal_change_billing_details_url()
        return HttpResponseRedirect(paypal_url)
    if plan in TEAM_PLANS:
        # views.py: flat-team principle — any active teammate on a Stripe-billed team may switch its team plan
        # between Team and Team Enterprise on the team's Stripe subscription.
        from apps.team.models import Team, TeamMember

        membership = TeamMember.active_membership(request.user)
        if (
            membership
            and membership.team.status == Team.STATUS_ACTIVE
            and membership.team.billing_provider == Team.PROVIDER_STRIPE
            and membership.team.owner_id
        ):
            billing_profile = (
                request.user.profile
                if membership.team.owner_id == request.user.pk
                else Profile.objects.select_related("user").get(user_id=membership.team.owner_id)
            )
            switch = switch_team_plan(billing_profile, plan, request.POST.get("agreed_rate_version"))
            if switch.refusal:
                return _team_purchase_refused(request, switch.refusal)
            if switch.switched:
                logging.user(request, "~FCSwitching team plan to ~SB%s~SN~FC at once" % plan)
                return HttpResponseRedirect("%s?%s" % (reverse("stripe-return"), urlencode({"plan": plan})))
        refusal = team_purchase_refusal(request.user)
        if refusal:
            return _team_purchase_refused(request, refusal)
        # views.py: with no team of theirs billed by Stripe, a team plan is a new subscription from Stripe Checkout,
        # anchored to the 1st (apps/team/stripe_billing.py team_checkout).
        return stripe_checkout(request)

    # The plan before the switch, so the return page can say when the account moved down to a lower plan.
    profile = request.user.profile
    previous_plan = profile.paid_plan
    switch_successful = profile.switch_stripe_subscription(plan)

    logging.user(
        request,
        "~FCSwitching subscription to ~SB%s~SN~FC (%s)"
        % (plan, "~FGsucceeded~FC" if switch_successful else "~FRfailed~FC"),
    )

    if switch_successful:
        return_params = {"plan": plan}
        # The account stays where it is when something other than this subscription holds its plan.
        if Profile.is_lower_plan(profile.paid_plan, previous_plan):
            return_params["switched"] = 1
        return HttpResponseRedirect("%s?%s" % (reverse("stripe-return"), urlencode(return_params)))

    # No subscription to switch, so this is a new checkout, which stripe_checkout refuses for a plan below
    # the account's own.
    return stripe_checkout(request)


def _team_purchase_refused(request, reason, retry_at=None):
    """views.py: the reader opens the team dialog with the reason (apps/team/stripe_billing.py
    team_purchase_refusal, team_checkout and switch_team_plan), and for "month_turning" the Unix time to try again
    from. The page it lands on says why in the server's words (apps/team/templatetags/team_tags.py
    team_purchase_refusal)."""
    logging.user(request, "~BR~FRTeam purchase refused: %s" % reason)
    domain = Site.objects.get_current().domain
    params = {"next": "team", "team_purchase": reason}
    if retry_at:
        params["retry_at"] = retry_at
    return HttpResponseRedirect("https://%s%s?%s" % (domain, reverse("index"), urlencode(params)))


def _refuse_lower_plan_sale(request, plan):
    """A redirect to the upgrade dialog when plan sits below the account's paid plan, else None.

    A lower plan only comes from switching the subscription that carries the account's plan
    (Profile.switch_stripe_subscription, and lower_plan_from_paypal_activation for PayPal, in
    apps/profile/models.py), never from a new subscription. A trial counts as no plan.
    """
    profile = request.user.profile
    if not Profile.is_lower_plan(plan, profile.paid_plan):
        return None
    logging.user(
        request, "~FRNot selling ~SB%s~SN below the account's ~SB%s~SN plan" % (plan, profile.paid_plan)
    )
    return HttpResponseRedirect(reverse("index") + "?next=premium")


def switch_paypal_subscription(request):
    plan = request.POST.get("plan")
    if not plan:
        return HttpResponseRedirect(reverse("index"))
    if plan == "change_stripe":
        return stripe_checkout(request)
    elif plan == "change_paypal":
        paypal_url = request.user.profile.paypal_change_billing_details_url()
        return HttpResponseRedirect(paypal_url)
    if plan in TEAM_PLANS:
        # views.py: team plans are sold through Stripe alone (stripe_checkout), so PayPal isn't asked for one and the
        # upgrade dialog opens again.
        logging.user(request, "~FRNot selling ~SB%s~SN through PayPal" % plan)
        return HttpResponseRedirect(reverse("index") + "?next=premium")

    profile = request.user.profile
    # Only a PayPal subscription that carries the account's plan can be replaced by a lower one
    # (paypal_webhooks lowers the account once PayPal activates the new subscription).
    if not (profile.can_switch_to_lower_plan and profile.active_provider == "paypal"):
        refusal = _refuse_lower_plan_sale(request, plan)
        if refusal:
            return refusal

    approve_url = profile.switch_paypal_subscription_approval_url(plan)

    logging.user(
        request,
        "~FCSwitching subscription to ~SB%s~SN~FC (%s)"
        % (plan, "~FGsucceeded~FC" if approve_url else "~FRfailed~FC"),
    )

    if approve_url:
        return HttpResponseRedirect(approve_url)

    # PayPal gave no approval link, so nothing was paid: back to the upgrade dialog.
    return HttpResponseRedirect(reverse("index") + "?next=premium")


@login_required
def stripe_checkout(request):
    stripe.api_key = settings.STRIPE_SECRET
    domain = Site.objects.get_current().domain
    plan = request.POST.get("plan")
    if not plan:
        return HttpResponseRedirect(reverse("index"))

    if plan == "change_stripe":
        stripe_customer_id = request.user.profile.stripe_id
        portal_kwargs = {
            "return_url": "https://%s%s?next=payments" % (domain, reverse("index")),
        }
        if is_true(request.POST.get("team_billing", False)):
            from apps.team.models import Team, TeamActivity, TeamMember

            membership = TeamMember.active_membership(request.user)
            if (
                not membership
                or membership.team.status != Team.STATUS_ACTIVE
                or membership.team.billing_provider != Team.PROVIDER_STRIPE
                or not membership.team.owner_id
            ):
                return HttpResponseRedirect(reverse("index") + "?next=payments")
            owner_stripe_id = (
                Profile.objects.filter(user_id=membership.team.owner_id)
                .values_list("stripe_id", flat=True)
                .first()
            )
            if not owner_stripe_id:
                return HttpResponseRedirect(reverse("index") + "?next=payments")
            stripe_customer_id = owner_stripe_id
            # views.py: scope non-owner teammate portal sessions to the team subscription alone so
            # teammates cannot view or modify the owner's personal subscriptions, cards, or invoices.
            if membership.team.owner_id != request.user.pk:
                team_sub_id = (membership.team.billing_reference or "").strip()
                if not team_sub_id.startswith("sub_"):
                    return HttpResponseRedirect(reverse("index") + "?next=payments")
                portal_kwargs["flow_data"] = {
                    "type": "subscription_update",
                    "subscription_update": {"subscription": team_sub_id},
                }
                TeamActivity.log(
                    membership.team,
                    request.user,
                    "billing_portal_opened",
                    subscription_id=team_sub_id,
                )
        if not stripe_customer_id:
            return HttpResponseRedirect(reverse("index") + "?next=payments")
        checkout_session = stripe.billing_portal.Session.create(
            customer=stripe_customer_id,
            **portal_kwargs,
        )
        return HttpResponseRedirect(checkout_session.url, status=303)

    if plan in TEAM_PLANS:
        # views.py: the team dialog posts the rates its owner agreed to and the maximum team size they chose.
        checkout = team_checkout(
            request.user,
            plan,
            agreed_plan=request.POST.get("agreed_plan"),
            agreed_rate_version=request.POST.get("agreed_rate_version"),
            seat_limit=request.POST.get("seat_limit"),
            success_url="https://%s%s?%s" % (domain, reverse("stripe-return"), urlencode({"plan": plan})),
            cancel_url="https://%s%s" % (domain, reverse("index")),
        )
        if checkout.refusal:
            return _team_purchase_refused(request, checkout.refusal, checkout.retry_at)
        return HttpResponseRedirect(checkout.url, status=303)

    refusal = _refuse_lower_plan_sale(request, plan)
    if refusal:
        return refusal

    price = Profile.plan_to_stripe_price(plan)

    session_dict = {
        "line_items": [
            {
                "price": price,
                "quantity": 1,
            },
        ],
        "mode": "subscription",
        "metadata": {"newsblur_user_id": request.user.pk},
        "success_url": "https://%s%s?%s" % (domain, reverse("stripe-return"), urlencode({"plan": plan})),
        "cancel_url": "https://%s%s" % (domain, reverse("index")),
    }
    if request.user.profile.stripe_id:
        session_dict["customer"] = request.user.profile.stripe_id
    else:
        session_dict["customer_email"] = request.user.email

    checkout_session = stripe.checkout.Session.create(**session_dict)

    logging.user(request, "~BM~FBLoading Stripe checkout")

    return HttpResponseRedirect(checkout_session.url, status=303)


# views.py: Usage billing lets natural language classifiers keep running past the usage credits
# a reader's plan includes each month, and pays for X feeds, at 1 cent a credit, charged to a card
# the reader saves on Stripe Checkout (apps/analyzer/ai_credits.py).
# The iOS and Android apps post a platform to setup_usage_billing and manage_usage_billing
# and get JSON with the Stripe URL back, since they open it in an in-app browser
# (ASWebAuthenticationSession on iOS, a Custom Tab on Android) instead of following a
# redirect. Stripe then returns that browser to usage_billing_app_return, which hands off
# to the app's fixed scheme from apps/api/social_auth.py APP_SCHEMES.
USAGE_BILLING_APP_RETURN_STATUSES = ("setup_complete", "cancelled", "portal_return")


def _usage_billing_app_platform(request):
    """views.py: The app platform a usage billing request came from, or None for the web."""
    platform = request.POST.get("platform")
    if platform in APP_SCHEMES:
        return platform
    return None


def _usage_billing_app_return_url(domain, platform, status):
    return "https://%s%s?%s" % (
        domain,
        reverse("usage-billing-app-return"),
        urlencode({"platform": platform, "status": status}),
    )


def _usage_billing_app_error(message, status=200):
    # views.py: Errors stay HTTP 200 with code -1, like json_view, because the Android
    # client drops the body of any non-200 response and would lose the message.
    return JsonResponse({"code": -1, "message": message}, status=status)


def _team_billing_refusal(request):
    """views.py: flat-team principle — every active teammate may manage their team's AI credit usage billing."""
    return None


def _refuse_team_billing_change(request, app_platform, domain):
    """views.py: _team_billing_refusal for the requests the web posts as a form and the apps post with a platform:
    JSON for the apps, and for the web a redirect to the credits tab, which says who manages usage billing."""
    refusal = _team_billing_refusal(request)
    if not refusal:
        return None
    if app_platform:
        return JsonResponse(refusal)
    return HttpResponseRedirect(
        "https://%s%s?next=ai_credits&usage_billing=team_owner_only" % (domain, reverse("index"))
    )


def _usage_billing_login_required(view_func):
    """views.py: login_required for the web. The apps get a JSON 403 instead of a
    redirect to the login page, which their HTTP clients can't follow."""
    web_view = login_required(view_func)

    @functools.wraps(view_func)
    def _view(request, *args, **kwargs):
        if not request.user.is_authenticated and _usage_billing_app_platform(request):
            return _usage_billing_app_error(gettext("Please log in to NewsBlur again."), status=403)
        return web_view(request, *args, **kwargs)

    return _view


@_usage_billing_login_required
@require_POST
def setup_usage_billing(request):
    stripe.api_key = settings.STRIPE_SECRET
    domain = Site.objects.get_current().domain
    app_platform = _usage_billing_app_platform(request)

    if not ai_credits.is_billing_available():
        logging.user(request, "~BR~FRStripe AI credit price not configured")
        if app_platform:
            return _usage_billing_app_error(gettext("Usage-based billing isn't available right now."))
        return HttpResponseRedirect(reverse("index"))

    refused = _refuse_team_billing_change(request, app_platform, domain)
    if refused:
        return refused

    profile = request.user.profile.credits_profile
    if ai_credits.has_usage_billing(profile):
        logging.user(request, "~BR~FRUsage billing already on")
        if app_platform:
            return JsonResponse({"code": 0, "already_active": True})
        return HttpResponseRedirect(
            "https://%s%s?next=ai_credits&usage_billing=already_active" % (domain, reverse("index"))
        )

    # Checkout saves a card in setup mode; nothing is charged until there are AI credits past
    # the plan's to charge (apps/analyzer/ai_credits.py charge_unbilled). Setup mode needs a
    # customer to save the card to.
    if not profile.stripe_id:
        try:
            customer = stripe.Customer.create(
                email=profile.user.email, metadata={"newsblur_user_id": profile.user_id}
            )
        except stripe.error.StripeError as e:
            logging.user(request, f"~BR~FRStripe customer for usage billing failed: {e}")
            if app_platform:
                return _usage_billing_app_error(gettext("Couldn't reach Stripe. Please try again."))
            return HttpResponseRedirect("https://%s%s?next=ai_credits" % (domain, reverse("index")))
        profile.stripe_id = customer.id
        profile.save()

    if app_platform:
        success_url = _usage_billing_app_return_url(domain, app_platform, "setup_complete")
        cancel_url = _usage_billing_app_return_url(domain, app_platform, "cancelled")
    else:
        success_url = "https://%s%s?next=ai_credits&usage_billing=setup_complete" % (domain, reverse("index"))
        cancel_url = "https://%s%s?next=ai_credits" % (domain, reverse("index"))

    session_dict = {
        "mode": "setup",
        "currency": "usd",
        "customer": profile.stripe_id,
        "metadata": {"newsblur_user_id": profile.user_id, "purpose": "usage_billing"},
        "success_url": success_url,
        "cancel_url": cancel_url,
    }

    try:
        checkout_session = stripe.checkout.Session.create(**session_dict)
    except stripe.error.StripeError as e:
        logging.user(request, f"~BR~FRStripe usage billing checkout failed: {e}")
        if app_platform:
            return _usage_billing_app_error(gettext("Couldn't reach Stripe. Please try again."))
        return HttpResponseRedirect("https://%s%s?next=ai_credits" % (domain, reverse("index")))

    logging.user(request, "~BM~FBLoading Stripe usage billing checkout")

    if app_platform:
        return JsonResponse({"code": 0, "url": checkout_session.url})
    return HttpResponseRedirect(checkout_session.url, status=303)


@_usage_billing_login_required
@require_POST
def manage_usage_billing(request):
    stripe.api_key = settings.STRIPE_SECRET
    domain = Site.objects.get_current().domain
    app_platform = _usage_billing_app_platform(request)

    refused = _refuse_team_billing_change(request, app_platform, domain)
    if refused:
        return refused

    credits_profile = request.user.profile.credits_profile
    if not credits_profile.stripe_id:
        if app_platform:
            return _usage_billing_app_error(gettext("No usage billing set up."))
        return HttpResponseRedirect(reverse("index"))

    if app_platform:
        return_url = _usage_billing_app_return_url(domain, app_platform, "portal_return")
    else:
        return_url = "https://%s%s?next=ai_credits" % (domain, reverse("index"))

    try:
        portal_session = stripe.billing_portal.Session.create(
            customer=credits_profile.stripe_id,
            return_url=return_url,
        )
    except stripe.error.StripeError as e:
        logging.user(request, f"~BR~FRStripe billing portal failed: {e}")
        if app_platform:
            return _usage_billing_app_error(gettext("Couldn't reach Stripe. Please try again."))
        return HttpResponseRedirect("https://%s%s?next=ai_credits" % (domain, reverse("index")))

    if app_platform:
        return JsonResponse({"code": 0, "url": portal_session.url})
    return HttpResponseRedirect(portal_session.url, status=303)


@ajax_login_required
@require_POST
@json.json_view
def cancel_usage_billing(request):
    """Turn usage billing off. Credits already past the plan's are charged now if they come to
    the $5 minimum, the way every charge is, and anything under $5 waits. Filters pause once
    the plan's credits are used and X feeds stop fetching (apps/analyzer/ai_credits.py). If
    Stripe can't take a charge that's due, or can't say yet what became of an invoice a failed
    charge left pending, usage billing stays on so the monthly charge still collects or settles it.
    """
    refused = _team_billing_refusal(request)
    if refused:
        return refused
    profile = request.user.profile.credits_profile
    if profile.is_usage_billing:
        ai_credits.charge_unbilled(profile, ai_credits.MINIMUM_CHARGE_MILLICENTS)
        profile.refresh_from_db()
        if profile.is_usage_billing and (
            ai_credits.unbilled_millicents(profile) >= ai_credits.MINIMUM_CHARGE_MILLICENTS
            or ai_credits.has_pending_invoices(profile)
        ):
            logging.user(request, "~BR~FRCouldn't charge usage credits before turning off usage billing")
            return {
                "code": -1,
                "message": gettext("Couldn't reach Stripe to charge what's due. Please try again."),
                **request.user.profile.credits_payloads(profile, include_x_feeds=True),
            }
        from django.db import transaction

        with transaction.atomic():
            User.objects.select_for_update().get(pk=profile.user_id)
            Profile.objects.filter(pk=profile.pk).update(is_usage_billing=False)
            profile.is_usage_billing = False
        logging.user(request, "~BC~FBTurned off usage billing")
    return {"code": 0, **request.user.profile.credits_payloads(profile, include_x_feeds=True)}


@require_GET
def usage_billing_app_return(request):
    """views.py: Where Stripe sends the in-app browser after checkout or the billing
    portal. Redirecting to the app's scheme closes ASWebAuthenticationSession on iOS and
    reopens the app from its Custom Tab on Android. This needs no login, since the in-app
    browser has no NewsBlur session, and the destination is only ever a fixed scheme from
    apps/api/social_auth.py APP_SCHEMES plus a whitelisted status."""
    platform = request.GET.get("platform")
    status = request.GET.get("status")
    if platform not in APP_SCHEMES or status not in USAGE_BILLING_APP_RETURN_STATUSES:
        logging.user(request, "~BR~FRUnknown usage billing app return: %s / %s" % (platform, status))
        return HttpResponseRedirect(reverse("index"))

    return AppRedirect("%s://usage-billing?%s" % (APP_SCHEMES[platform], urlencode({"status": status})))


def _usage_invoice_lines(invoice, usage_price_ids):
    """The lines of an AI credits invoice (apps/analyzer/ai_credits.py charge_unbilled), or of an
    invoice from the per-classification prices before credits."""
    is_ai_credits = (invoice.metadata or {}).get("purpose") == ai_credits.INVOICE_PURPOSE
    lines = []
    for line in invoice.lines.data:
        price_id = line.price.id if getattr(line, "price", None) else None
        if is_ai_credits or price_id in usage_price_ids:
            lines.append(
                {
                    "description": gettext("Credits"),
                    "quantity": line.quantity,
                    "amount": line.amount / 100.0,
                }
            )
    return lines


def _invoice_usage_credits(invoice):
    """The whole credits (cents) a usage credits invoice charged, from the millicents its
    metadata keeps (apps/analyzer/ai_credits.py charge_unbilled), or None for an invoice from
    the per-classification prices before credits."""
    millicents = (invoice.metadata or {}).get("credits")
    try:
        return float(int(millicents) // ai_credits.MILLICENTS_PER_CREDIT)
    except (TypeError, ValueError):
        return None


@ajax_login_required
@json.json_view
def usage_billing_history(request):
    """This month's usage credits (apps/analyzer/ai_credits.py payloads) and the reader's charges
    for credits past their plan's.

    views.py: a teammate on an active team gets the team's credits, which are the owner's
    (Profile.credits_profile), and no charges: those are the owner's own invoices.
    """
    profile = request.user.profile
    credits_profile = profile.credits_profile
    response = {
        "code": 0,
        **profile.credits_payloads(credits_profile, include_x_feeds=True),
        "invoices": [],
        # Charges come from invoices now, so there's no subscription invoice coming;
        # ai_credits["unbilled_usd"] is what's waiting. Kept for app builds that read it.
        "upcoming_invoice": None,
    }
    if not credits_profile.stripe_id or not ai_credits.is_billing_available():
        return response

    stripe.api_key = settings.STRIPE_SECRET
    usage_price_ids = Profile.usage_billing_price_ids()
    try:
        for inv in stripe.Invoice.list(customer=credits_profile.stripe_id, limit=24).data:
            line_items = _usage_invoice_lines(inv, usage_price_ids)
            if line_items:
                response["invoices"].append(
                    {
                        "date": datetime.datetime.fromtimestamp(inv.created).strftime("%Y-%m-%d"),
                        "amount": inv.amount_due / 100.0,
                        "amount_paid": inv.amount_paid / 100.0,
                        "status": inv.status,
                        "hosted_invoice_url": inv.hosted_invoice_url,
                        "invoice_number": inv.number,
                        "line_items": line_items,
                        "usage_credits": _invoice_usage_credits(inv),
                    }
                )
    except stripe.error.StripeError as e:
        logging.user(request, f"~BR~FRStripe invoice list failed: {e}")

    return response


@ajax_login_required
@require_POST
@json.json_view
def save_usage_billing_limit(request):
    """Save or clear the reader's monthly limit on usage billing for AI credits.

    views.py: The limit caps what's billed past the plan's included credits; filters pause
    when it's reached (apps/analyzer/ai_credits.py).
    """
    from decimal import Decimal, InvalidOperation

    refused = _team_billing_refusal(request)
    if refused:
        return refused
    profile = request.user.profile.credits_profile
    limit_str = request.POST.get("limit", "").strip().lstrip("$")

    if not limit_str:
        profile.usage_billing_limit = None
        profile.save(update_fields=["usage_billing_limit"])
        logging.user(request, "~BC~FBCleared AI credit monthly limit")
        return {
            "code": 1,
            "limit": None,
            **request.user.profile.credits_payloads(profile, include_x_feeds=True),
        }

    try:
        limit = Decimal(limit_str)
    except (InvalidOperation, ValueError):
        return {"code": -1, "message": gettext("Invalid amount")}
    if not limit.is_finite() or limit <= 0:
        return {"code": -1, "message": gettext("Limit must be a positive amount")}
    if limit > 10000:
        return {"code": -1, "message": gettext("Limit cannot exceed $10,000")}

    profile.usage_billing_limit = limit.quantize(Decimal("0.01"))
    profile.save(update_fields=["usage_billing_limit"])
    logging.user(request, "~BC~FBSet AI credit monthly limit to $%.2f" % limit)
    return {
        "code": 1,
        "limit": float(profile.usage_billing_limit),
        **request.user.profile.credits_payloads(profile, include_x_feeds=True),
    }


@render_to("reader/activities_module.xhtml")
def load_activities(request):
    user = get_user(request)
    page = max(1, int(request.GET.get("page", 1)))
    activities, has_next_page = MActivity.user(user.pk, page=page)

    return {
        "activities": activities,
        "page": page,
        "has_next_page": has_next_page,
        "username": "You",
    }


@ajax_login_required
@json.json_view
def payment_history(request):
    user = request.user
    if request.user.is_staff:
        user_id = request.GET.get("user_id", request.user.pk)
        user = User.objects.get(pk=user_id)

    history = PaymentHistory.objects.filter(user=user)
    statistics = {
        "created_date": user.date_joined,
        "last_seen_date": user.profile.last_seen_on,
        "last_seen_ip": user.profile.last_seen_ip,
        "timezone": str(user.profile.timezone),
        "stripe_id": user.profile.stripe_id,
        "paypal_email": user.profile.latest_paypal_email,
        "profile": user.profile,
        "feeds": UserSubscription.objects.filter(user=user).count(),
        "email": user.email,
        "read_story_count": RUserStory.read_story_count(user.pk),
        "feed_opens": UserSubscription.objects.filter(user=user).aggregate(sum=Sum("feed_opens"))["sum"],
        "training": {
            "title_ps": MClassifierTitle.objects.filter(user_id=user.pk, score__gt=0).count(),
            "title_ng": MClassifierTitle.objects.filter(user_id=user.pk, score__lt=0).count(),
            "tag_ps": MClassifierTag.objects.filter(user_id=user.pk, score__gt=0).count(),
            "tag_ng": MClassifierTag.objects.filter(user_id=user.pk, score__lt=0).count(),
            "text_ps": MClassifierText.objects.filter(user_id=user.pk, score__gt=0).count(),
            "text_ng": MClassifierText.objects.filter(user_id=user.pk, score__lt=0).count(),
            "author_ps": MClassifierAuthor.objects.filter(user_id=user.pk, score__gt=0).count(),
            "author_ng": MClassifierAuthor.objects.filter(user_id=user.pk, score__lt=0).count(),
            "feed_ps": MClassifierFeed.objects.filter(user_id=user.pk, score__gt=0).count(),
            "feed_ng": MClassifierFeed.objects.filter(user_id=user.pk, score__lt=0).count(),
        },
    }

    next_invoice = None
    stripe_customer = user.profile.stripe_customer()
    paypal_api = user.profile.paypal_api()
    if stripe_customer:
        try:
            invoice = stripe.Invoice.upcoming(customer=stripe_customer.id)
            for lines in invoice.lines.data:
                next_invoice = dict(
                    payment_date=datetime.datetime.fromtimestamp(lines.period.start),
                    payment_amount=invoice.amount_due / 100.0,
                    # views.py: the same amount in cents, as the team's figures beside it are.
                    payment_amount_cents=invoice.amount_due,
                    payment_provider="(scheduled)",
                    scheduled=True,
                )
                break
        except stripe.error.InvalidRequestError:
            pass
        if next_invoice:
            # views.py: a team owner's next invoice is the team's base, and the 1st adds this month's teammates, which
            # are an estimate until the month ends (apps/team/client_billing.py next_invoice_terms).
            next_invoice.update(next_invoice_terms(user) or {})

    if paypal_api and not next_invoice and user.profile.premium_renewal and len(history):
        # views.py: when PayPal says it bills next, which a payment's amount can't tell for a monthly plan or a
        # prorated charge. A year after the last payment for a subscription PayPal can't read.
        next_billing = Profile._parse_paypal_next_billing(user.profile.paypal_subscription_detail())
        next_invoice = dict(
            payment_date=next_billing
            or history[0].payment_date + dateutil.relativedelta.relativedelta(years=1),
            payment_amount=history[0].payment_amount,
            payment_amount_cents=history[0].payment_amount * 100,
            payment_provider="(scheduled)",
            scheduled=True,
        )

    return {
        "is_premium": user.profile.is_premium,
        "is_archive": user.profile.is_archive,
        "is_archive_extra": bool(user.profile.is_archive_extra),
        "is_pro": user.profile.is_pro,
        "premium_expire": user.profile.premium_expire,
        "premium_renewal": user.profile.premium_renewal,
        "active_provider": user.profile.active_provider,
        "payments": history,
        "statistics": statistics,
        "next_invoice": next_invoice,
    }


@login_required
def invoice(request, payment_id):
    """
    Generate a printable invoice for a specific payment.
    Staff can view any invoice; regular users can view their own, and any active teammate can view/print
    their team's invoices (with company billing details, PO number, and Tax IDs).
    """
    from apps.team import billing_invoices

    if request.user.is_staff:
        payment = get_object_or_404(PaymentHistory, id=payment_id)
        team = billing_invoices.team_for_invoice_payment(payment, request.user)
    else:
        payment = PaymentHistory.objects.filter(id=payment_id).first()
        if not payment:
            raise Http404
        team = billing_invoices.team_for_invoice_payment(payment, request.user)
        if payment.user_id != request.user.pk and not team:
            raise Http404

    # A payment outlives its account (apps/profile/models.py), whose name and email are then in MDeletedUser.
    if payment.user:
        payer = payment.user
        invoice_text = json.decode(payment.user.profile.preferences).get("invoice_text", "")
    else:
        payer = MDeletedUser.objects.filter(user_id=payment.deleted_user_id).first()
        invoice_text = ""

    invoice_number = f"NB-{payment.id:08d}"

    # Calculate coverage period (1 year from payment date)
    coverage_start = payment.payment_date
    coverage_end = coverage_start + dateutil.relativedelta.relativedelta(years=1)
    # views.py: what Stripe or PayPal said the payment was for, where the history sync recorded it
    # (Profile.setup_premium_history). A payment it couldn't say names no plan.
    plan_name = TIER_NAMES.get(payment.plan)
    if payment.period_end:
        coverage_end = payment.period_end
    # views.py: a team's Stripe charge lists its invoice's lines in cents, its base, its teammates and any account
    # credit, which add up to what Stripe charged (apps/team/payments.py team_receipt).
    team_charge = TeamCharge.objects.filter(payment=payment).first()
    receipt_lines = None
    total = "$%s.00" % payment.payment_amount
    # views.py: a team's charge staff refunded the unused share of says how much of it went back, while a payment
    # refunded whole keeps the plain sentence (apps/team/stripe_billing.py refund_unused_share).
    refunded_part = None
    if team_charge:
        receipt_lines = [
            dict(line, plan_name=TIER_NAMES.get(line.get("plan"))) for line in team_receipt(team_charge)
        ]
        total = receipt_amount(team_charge.charged_cents)
        if payment.refunded and 0 < (team_charge.refunded_cents or 0) < team_charge.charged_cents:
            refunded_part = receipt_amount(team_charge.refunded_cents)

    team_billing = None
    if team and (team_charge or payment.plan in ("team", "team_enterprise")):
        team_billing = {
            "team_name": team.name,
            "company_name": team.billing_company_name or "",
            "billing_email": team.billing_email or "",
            "billing_address": team.billing_address or "",
            "po_number": team.billing_po_number or "",
            "net_days": team.billing_net_days or 30,
            "billing_method": team.billing_method or "card",
            "notes": team.billing_notes or "",
            "tax_ids": billing_invoices.list_tax_ids(team),
        }

    return render(
        request,
        "profile/invoice.xhtml",
        {
            "payment": payment,
            "invoice_number": invoice_number,
            "invoice_text": invoice_text,
            "user": payer,
            "coverage_start": coverage_start,
            "coverage_end": coverage_end,
            "plan_name": plan_name,
            "receipt_lines": receipt_lines,
            "total": total,
            "refunded_part": refunded_part,
            "team_billing": team_billing,
        },
    )


@ajax_login_required
@json.json_view
def cancel_premium(request):
    canceled = request.user.profile.cancel_premium()

    return {
        "code": 1 if canceled else -1,
    }


@staff_member_required
@ajax_login_required
@json.json_view
def refund_premium(request):
    user_id = request.POST.get("user_id")
    partial = request.POST.get("partial", False)
    provider = request.POST.get("provider", None)
    user = User.objects.get(pk=user_id)
    try:
        refunded = user.profile.refund_premium(partial=partial, provider=provider)
    except stripe.error.InvalidRequestError as e:
        refunded = e
    except PayPalAPIResponseError as e:
        refunded = e

    # views.py: the dollars refunded are a success whatever their type, as the cents of a team charge's unused share
    # make them a fraction (apps/team/stripe_billing.py refund_unused_share), and 0 when nothing was left to refund.
    # False, None and an error are not.
    succeeded = isinstance(refunded, numbers.Real) and not isinstance(refunded, bool)
    return {"code": 1 if succeeded else -1, "refunded": refunded}


@staff_member_required
@ajax_login_required
@json.json_view
def upgrade_premium(request):
    user_id = request.POST.get("user_id")
    user = User.objects.get(pk=user_id)

    gift = MGiftCode.add(gifting_user_id=User.objects.get(username="samuel").pk, receiving_user_id=user.pk)
    MRedeemedCode.redeem(user, gift.gift_code)

    return {"code": user.profile.is_premium}


@staff_member_required
@ajax_login_required
@json.json_view
def never_expire_premium(request):
    user_id = request.POST.get("user_id")
    years = int(request.POST.get("years", 0))
    user = User.objects.get(pk=user_id)
    if user.profile.is_premium:
        if years:
            user.profile.premium_expire = datetime.datetime.now() + datetime.timedelta(days=365 * years)
        else:
            user.profile.premium_expire = None
        user.profile.save()
        return {"code": 1}

    return {"code": -1}


@staff_member_required
@ajax_login_required
@json.json_view
def update_payment_history(request):
    user_id = request.POST.get("user_id")
    user = User.objects.get(pk=user_id)
    user.profile.setup_premium_history(set_premium_expire=False)

    return {"code": 1}


@login_required
@render_to("profile/delete_account.xhtml")
def delete_account(request):
    if request.method == "POST":
        form = DeleteAccountForm(request.POST, user=request.user)
        if form.is_valid():
            logging.user(request.user, "~SK~BC~FRDeleting ~SB%s~SN's account." % request.user.username)
            # views.py: the owner of a team others are on keeps their account (apps/team/lifecycle.py), and is told why,
            # also when a teammate joined or a hand over began between this check and the deletion.
            refusal = account_deletion_refusal(request.user)
            if refusal:
                form.add_error(None, refusal["message"])
            elif request.user.profile.delete_user(confirm=True) is False:
                form.add_error(None, kept_account_refusal(request.user)["message"])
            else:
                logout_user(request)
                return HttpResponseRedirect(reverse("index"))
        else:
            logging.user(
                request.user, "~BC~FRFailed attempt to delete ~SB%s~SN's account." % request.user.username
            )
    else:
        logging.user(request.user, "~BC~FRAttempting to delete ~SB%s~SN's account." % request.user.username)
        form = DeleteAccountForm(user=request.user)

    return {
        "delete_form": form,
    }


@render_to("profile/forgot_password.xhtml")
def forgot_password(request):
    if request.method == "POST":
        form = ForgotPasswordForm(request.POST)
        if form.is_valid():
            # Use the cleaned email, since the form strips the surrounding whitespace
            # that the raw POST value still carries. Looking the raw value up instead
            # misses the account the form just validated.
            email = form.cleaned_data["email"]
            # views.py: the account whose own email this is, else the one whose confirmed personal email it is
            # (apps/team/sso_recovery.py), which is logged by its username and never by that address.
            user = sso_recovery.account_for_address(email)
            if user is None:
                # The account went away between form validation and this lookup.
                logging.user(request.user, "~BC~FRFailed forgot password: ~SB%s~SN" % email)
                form.add_error("email", "No user has that email address.")
            elif (user.email or "").lower() != email.lower():
                logging.user(
                    request.user, "~BC~FRForgot password: ~SBthe personal email of %s" % user.username
                )
            else:
                logging.user(request.user, "~BC~FRForgot password: ~SB%s" % email)
            if user:
                # views.py: a teammate whose team requires single sign-on is sent no reset, whose link would sign
                # them in (apps/team/sso_policy.py). The answer is the one every account's email gets, so this page
                # tells nobody which accounts those are; it says to everyone that such teams get no reset.
                # views.py: an account a team's single sign-on closed is sent none either, since only a seat on that
                # team opens it (apps/team/sso_accounts.py); the answer is the same one.
                # views.py: any other account's reset goes to its confirmed personal email instead of its own,
                # whichever of the two was typed (apps/team/sso_recovery.py reset_address).
                if TeamAccountLock.closed_lock(user) is not None:
                    logging.user(user, "~BC~FRNo password reset: the account is closed~SN")
                elif sso_policy.requiring_team(user) is None:
                    user.profile.send_forgot_password_email(to=sso_recovery.reset_address(user))
                else:
                    logging.user(user, "~BC~FRNo password reset: the team requires single sign-on~SN")
                return HttpResponseRedirect(reverse("index"))
        else:
            logging.user(request.user, "~BC~FRFailed forgot password: ~SB%s~SN" % request.POST.get("email"))
    else:
        logging.user(request.user, "~BC~FRAttempting to retrieve forgotton password.")
        form = ForgotPasswordForm()

    return {
        "forgot_password_form": form,
    }


@login_required
@render_to("profile/forgot_password_return.xhtml")
def forgot_password_return(request):
    if request.method == "POST":
        logging.user(request.user, "~BC~FRReseting ~SB%s~SN's password." % request.user.username)
        new_password = request.POST.get("password", "")
        # views.py: with no seat on any team, a confirmed personal email becomes the account's email with the
        # password, or neither happens (apps/team/sso_recovery.py take_personal_email). When another account took
        # that address meanwhile, the person reads why their email stayed.
        with transaction.atomic():
            request.user.set_password(new_password)
            request.user.save()
            notice = sso_recovery.take_personal_email(request.user)
        if notice:
            return {"notice": notice}
        return HttpResponseRedirect(reverse("index"))
    else:
        logging.user(request.user, "~BC~FRAttempting to reset ~SB%s~SN's password." % request.user.username)
        form = ForgotPasswordReturnForm()

    return {
        "forgot_password_return_form": form,
    }


@ajax_login_required
@json.json_view
def delete_starred_stories(request):
    timestamp = request.POST.get("timestamp", None)
    if timestamp:
        delete_date = datetime.datetime.fromtimestamp(int(timestamp))
    else:
        delete_date = datetime.datetime.now()
    # views.py: the person's own saves, never one made for a team, which their account may keep (apps/team/saves.py).
    starred_stories = own_saves(request.user, starred_date__lte=delete_date)
    stories_deleted = starred_stories.count()
    starred_stories.delete()
    if stories_deleted:
        # views.py: the person's own saves are gone, some of them of stories their team saved too, so the counts
        # teammates keep of the team's saves are counted again (apps/team/saves.py own_saves_removed). First, so the
        # relevance hook below shares the seat lookup a Pro account makes here.
        saved_stories(request.user).own_saves_removed()
        # views.py: unsaved stories stop teaching relevance at the next hourly collection of every profile the
        # person teaches (apps/relevance/signals.py note_saves_and_shares). An account without relevance is asked
        # nothing.
        note_saves_and_shares(request.user)

    MStarredStoryCounts.count_for_user(request.user.pk, total_only=True)
    starred_counts, starred_count = MStarredStoryCounts.user_counts(request.user.pk, include_total=True)
    # views.py: a teammate's hold the team's saves on the team sites they see, which stay (apps/team/saves.py).
    starred_counts, starred_count = saved_stories(request.user).counts(starred_counts, starred_count)

    logging.user(
        request.user,
        "~BC~FRDeleting %s/%s starred stories (%s)"
        % (stories_deleted, stories_deleted + starred_count, delete_date),
    )

    return dict(
        code=1, stories_deleted=stories_deleted, starred_counts=starred_counts, starred_count=starred_count
    )


@ajax_login_required
@json.json_view
def count_starred_stories(request):
    timestamp = request.POST.get("timestamp", None)
    if timestamp:
        delete_date = datetime.datetime.fromtimestamp(int(timestamp))
    else:
        delete_date = datetime.datetime.now()
    # views.py: what delete_starred_stories would delete, the person's own saves alone, none made for a team.
    count = own_saves(request.user, starred_date__lte=delete_date).count()
    return dict(code=1, count=count)


@ajax_login_required
@json.json_view
def count_shared_stories(request):
    timestamp = request.POST.get("timestamp", None)
    if timestamp:
        delete_date = datetime.datetime.fromtimestamp(int(timestamp))
    else:
        delete_date = datetime.datetime.now()
    count = MSharedStory.objects.filter(user_id=request.user.pk, shared_date__lte=delete_date).count()
    return dict(code=1, count=count)


@ajax_login_required
@json.json_view
def delete_shared_stories(request):
    timestamp = request.POST.get("timestamp", None)
    if timestamp:
        delete_date = datetime.datetime.fromtimestamp(int(timestamp))
    else:
        delete_date = datetime.datetime.now()

    shared_stories = MSharedStory.objects.filter(user_id=request.user.pk, shared_date__lte=delete_date)
    stories_deleted = shared_stories.count()

    # Mark social subscriptions for unread recalculation
    socialsubs = MSocialSubscription.objects.filter(
        subscription_user_id=request.user.pk, needs_unread_recalc=False
    )
    for socialsub in socialsubs:
        socialsub.needs_unread_recalc = True
        socialsub.save()

    # Delete each story (triggers cleanup: removes from Redis, removes activity)
    unshared_hashes = []
    for story in shared_stories:
        unshared_hashes.append(story.story_hash)
        story.delete()
    # views.py: unshared stories stop teaching relevance at the next hourly collection (apps/relevance/signals.py
    # note_saves_and_shares). An account without relevance is asked nothing.
    if unshared_hashes:
        note_saves_and_shares(request.user, unshared_hashes)

    # Update shared stories count in profile
    try:
        profile = MSocialProfile.objects.get(user_id=request.user.pk)
        profile.count_follows()
        shared_stories_count = profile.shared_stories_count
    except MSocialProfile.DoesNotExist:
        shared_stories_count = 0

    logging.user(
        request.user,
        "~BC~FRDeleting %s/%s shared stories (%s)"
        % (stories_deleted, stories_deleted + shared_stories_count, delete_date),
    )

    return dict(code=1, stories_deleted=stories_deleted, shared_stories_count=shared_stories_count)


@ajax_login_required
@json.json_view
def count_classifiers(request):
    user_id = request.user.pk
    counts = {
        "title": MClassifierTitle.objects.filter(user_id=user_id, is_regex__ne=True).count(),
        "title_regex": MClassifierTitle.objects.filter(user_id=user_id, is_regex=True).count(),
        "author": MClassifierAuthor.objects.filter(user_id=user_id, is_regex__ne=True).count(),
        "author_regex": MClassifierAuthor.objects.filter(user_id=user_id, is_regex=True).count(),
        "tag": MClassifierTag.objects.filter(user_id=user_id).count(),
        "text": MClassifierText.objects.filter(user_id=user_id, is_regex__ne=True).count(),
        "text_regex": MClassifierText.objects.filter(user_id=user_id, is_regex=True).count(),
        "feed": MClassifierFeed.objects.filter(user_id=user_id).count(),
        "url": MClassifierUrl.objects.filter(user_id=user_id, is_regex__ne=True).count(),
        "url_regex": MClassifierUrl.objects.filter(user_id=user_id, is_regex=True).count(),
    }
    total = sum(counts.values())
    return dict(code=1, counts=counts, total=total)


@ajax_login_required
@json.json_view
def delete_classifiers(request):
    user_id = request.user.pk
    categories = request.POST.getlist("categories")

    classifier_map = {
        "title": (MClassifierTitle, {"is_regex__ne": True}),
        "title_regex": (MClassifierTitle, {"is_regex": True}),
        "author": (MClassifierAuthor, {"is_regex__ne": True}),
        "author_regex": (MClassifierAuthor, {"is_regex": True}),
        "tag": (MClassifierTag, {}),
        "text": (MClassifierText, {"is_regex__ne": True}),
        "text_regex": (MClassifierText, {"is_regex": True}),
        "feed": (MClassifierFeed, {}),
        "url": (MClassifierUrl, {"is_regex__ne": True}),
        "url_regex": (MClassifierUrl, {"is_regex": True}),
    }

    total_deleted = 0
    deleted_counts = {}
    for category in categories:
        if category in classifier_map:
            model, extra_filters = classifier_map[category]
            qs = model.objects.filter(user_id=user_id, **extra_filters)
            count = qs.count()
            qs.delete()
            deleted_counts[category] = count
            total_deleted += count

    logging.user(
        request.user,
        "~BC~FRDeleting %s classifiers (%s)"
        % (total_deleted, ", ".join("%s: %s" % (k, v) for k, v in deleted_counts.items())),
    )

    # views.py: every rule of these kinds the account held is gone, its own and, for a team owner, the team's, so
    # the relevance scores kept from them are forgotten (apps/relevance/forgetting.py), decided first from the
    # profile the line above has read.
    if total_deleted:
        forgetting.forget_trained_scores(request.user, everything=True)

    return dict(code=1, total_deleted=total_deleted, deleted_counts=deleted_counts)


@ajax_login_required
@json.json_view
def delete_all_sites(request):
    request.user.profile.send_opml_export_email(
        reason=gettext_lazy(
            "You have deleted all of your sites, so here's a backup of all of your subscriptions just in case."
        )
    )

    # views.py: the sites of a team this person owns are the team's, not theirs to delete (apps/team/sites.py).
    subs = UserSubscription.objects.filter(user=request.user).exclude(owned_team_site(request.user.pk))
    sub_count = subs.count()
    subs.delete()

    usf = UserSubscriptionFolders.objects.get(user=request.user)
    usf.folders = "[]"
    usf.save()

    logging.user(request.user, "~BC~FRDeleting %s sites" % sub_count)

    return dict(code=1)


@login_required
@render_to("profile/email_optout.xhtml")
def email_optout(request):
    """Unsubscribe from all NewsBlur emails. GET shows a confirmation button so that
    mail clients pre-loading links don't unsubscribe anybody; only the POST from the
    button on templates/profile/email_optout.xhtml actually unsubscribes."""
    user = request.user
    unsubscribed = False

    if request.method == "POST":
        user.profile.send_emails = False
        user.profile.save()
        unsubscribed = True
        logging.user(user, "~BB~FM~SBUnsubscribed from all NewsBlur emails")

    return {
        "user": user,
        "unsubscribed": unsubscribed,
    }


@csrf_exempt
@render_to("profile/email_optout.xhtml")
def email_optout_token(request, username, secret):
    """Tokened unsubscribe link used in email footers (templates/mail/email_base.xhtml).
    Validates the same secret_token as the autologin links in emails and logs the user
    in, so no login is required to unsubscribe. GET shows a confirmation button; POST
    unsubscribes. POST also serves RFC 8058 List-Unsubscribe one-click requests from
    mail providers, which is why this view is csrf_exempt: the secret token in the URL
    authorizes the action."""
    profile = Profile.objects.filter(user__username=username, secret_token=secret).first()
    if not profile:
        return HttpResponseForbidden()

    user = profile.user
    # views.py: a teammate whose team requires single sign-on is signed in by nothing but it
    # (apps/team/sso_policy.py), so the link still unsubscribes them and signs nobody in.
    if request.user.pk != user.pk and sso_policy.sign_in_refusal(user, "autologin") is None:
        user.backend = settings.AUTHENTICATION_BACKENDS[0]
        sign_in(request, user, "autologin")
        logging.user(user, "~FG~BB~SKAuto-Login via email unsubscribe link~FW")

    unsubscribed = False
    if request.method == "POST":
        profile.send_emails = False
        profile.save()
        unsubscribed = True
        logging.user(user, "~BB~FM~SBUnsubscribed from all NewsBlur emails via email link")

    return {
        "user": user,
        "unsubscribed": unsubscribed,
    }


@csrf_exempt
@require_POST
@json.json_view
def ios_subscription_status(request):
    from appstoreserverlibrary.signed_data_verifier import VerificationException, VerificationStatus

    from apps.profile.apple_notifications import process_apple_notification

    try:
        if len(request.body) > 128 * 1024:
            raise ValueError("Oversized notification")
        data = json.decode(request.body)
        if not isinstance(data, dict) or not isinstance(data.get("signedPayload"), str):
            raise ValueError("Missing signed payload")
        result = process_apple_notification(data["signedPayload"])
    except VerificationException as exc:
        # Never log signed receipts or secrets from requests in apps/profile/views.py.
        logging.debug(" ---> Apple notification verification failed: %s" % exc.status.name)
        status = 503 if exc.status == VerificationStatus.RETRYABLE_VERIFICATION_FAILURE else 400
        return HttpResponse(status=status)
    except (ValueError, TypeError, UnicodeDecodeError):
        return HttpResponse(status=400)

    logging.debug(" ---> Apple notification processed: %s" % result)
    if result["status"] in ("unmatched", "ambiguous"):
        # Apple retries while a newly purchased subscription reaches save_ios_receipt.
        return HttpResponse(status=503)
    return {"code": 1}


@staff_member_required
def trigger_error(request):
    logging.user(request.user, "~BR~FW~SBTriggering divison by zero")
    division_by_zero = 1 / 0
    return HttpResponseRedirect(reverse("index"))


# = Referral & Gift Views ====================================================


def referral_landing(request, username):
    try:
        referrer = User.objects.get(username__iexact=username)
    except User.DoesNotExist:
        return HttpResponseRedirect(reverse("index"))

    # Don't allow self-referral
    if request.user.is_authenticated and request.user.pk == referrer.pk:
        return HttpResponseRedirect(reverse("index"))

    response = HttpResponseRedirect("%s?ref=%s" % (reverse("welcome-signup"), referrer.username))
    response.set_cookie("nb_referrer", referrer.username, max_age=30 * 24 * 60 * 60)
    return response


@login_required
@require_POST
@json.json_view
def gift_checkout(request):
    stripe.api_key = settings.STRIPE_SECRET
    domain = Site.objects.get_current().domain
    gift_tier = request.POST.get("gift_tier", "premium")
    gift_duration = request.POST.get("gift_duration", "year")

    if gift_tier not in ("premium", "archive", "pro"):
        return {"code": -1, "message": gettext("Invalid gift tier.")}

    tier_prices = {"premium": 36, "archive": 99, "pro": 299}
    payment_amount = tier_prices[gift_tier]
    if gift_tier == "pro" and gift_duration == "month":
        payment_amount = 25
    duration_days = 365 if gift_duration == "year" else 30

    # Staff can gift for free
    if request.user.is_staff:
        gift = MGiftCode.add(
            gifting_user_id=request.user.pk,
            duration=duration_days,
            payment=0,
            gift_tier=gift_tier,
            is_staff_gift=True,
        )
        gift_url = "https://%s/gift/%s/%s/%s" % (domain, gift_tier, request.user.username, gift.gift_code)
        logging.user(
            request.user,
            "~FG~BBStaff gift created: %s tier=%s code=%s"
            % (request.user.username, gift_tier, gift.gift_code),
        )
        return {"code": 1, "gift_url": gift_url, "gift_code": gift.gift_code}

    # Create Stripe Checkout Session for one-time payment
    checkout_session = stripe.checkout.Session.create(
        line_items=[
            {
                "price_data": {
                    "currency": "usd",
                    "product_data": {
                        "name": "NewsBlur %s Gift (%s)"
                        % (gift_tier.title(), "1 year" if gift_duration == "year" else "1 month"),
                    },
                    "unit_amount": payment_amount * 100,  # Stripe uses cents
                },
                "quantity": 1,
            }
        ],
        mode="payment",
        metadata={
            "newsblur_user_id": request.user.pk,
            "purpose": "gift",
            "gift_tier": gift_tier,
            "gift_duration": gift_duration,
        },
        success_url="https://%s/?next=gift" % domain,
        cancel_url="https://%s%s" % (domain, reverse("index")),
        customer_email=request.user.email,
    )

    logging.user(request, "~BM~FBLoading Stripe gift checkout for %s" % gift_tier)

    return {"code": 1, "stripe_url": checkout_session.url}


@login_required
def gift_checkout_complete(request):
    gift_tier = request.GET.get("gift_tier", "premium")
    # The gift code is created by the stripe_checkout_session_completed webhook.
    # Find the most recent gift code for this user.
    recent_gift = (
        MGiftCode.objects.filter(gifting_user_id=request.user.pk, gift_tier=gift_tier)
        .order_by("-created_date")
        .first()
    )

    domain = Site.objects.get_current().domain
    gift_url = None
    gift_code = None
    if recent_gift:
        gift_url = "https://%s/gift/%s/%s/%s" % (
            domain,
            gift_tier,
            request.user.username,
            recent_gift.gift_code,
        )
        gift_code = recent_gift.gift_code

    return render(
        request,
        "profile/gift_checkout_complete.html",
        {
            "gift_url": gift_url,
            "gift_code": gift_code,
            "gift_tier": gift_tier,
        },
    )


def gift_redeem(request, gift_tier, username, gift_code):
    gift = MGiftCode.objects.filter(gift_code__iexact=gift_code).first()
    if not gift:
        return render(request, "profile/gift_redeem.html", {"error": "Invalid gift code."})

    # Resolve gifter username for display
    gifter_username = username
    if not gifter_username:
        try:
            gifter = User.objects.get(pk=gift.gifting_user_id)
            gifter_username = gifter.username
        except User.DoesNotExist:
            gifter_username = None

    tier_names = {"premium": "Premium", "archive": "Premium Archive", "pro": "Premium Pro"}
    tier_display = tier_names.get(gift.gift_tier, "Premium")

    if gift.redeemed_date:
        # If the current user already redeemed this gift, show them the banner again
        if request.user.is_authenticated:
            already_redeemed = MRedeemedCode.objects.filter(
                user_id=request.user.pk, gift_code__iexact=gift_code
            ).first()
            if already_redeemed:
                # Skip actual redemption, just show the banner
                pass
            else:
                return render(
                    request, "profile/gift_redeem.html", {"error": "This gift has already been redeemed."}
                )
        else:
            return render(
                request, "profile/gift_redeem.html", {"error": "This gift has already been redeemed."}
            )
    elif gift.expires_date and gift.expires_date < datetime.datetime.now():
        return render(request, "profile/gift_redeem.html", {"error": "This gift has expired."})
    elif request.user.is_authenticated:
        MRedeemedCode.redeem(user=request.user, gift_code=gift_code)

    if request.user.is_authenticated:
        duration_days = gift.duration_days or 365
        if duration_days >= 365:
            duration_label = "%d year" % (duration_days // 365)
            if duration_days // 365 > 1:
                duration_label += "s"
        elif duration_days >= 30:
            duration_label = "%d month" % (duration_days // 30)
            if duration_days // 30 > 1:
                duration_label += "s"
        else:
            duration_label = "%d days" % duration_days
        params = urlencode(
            {
                "gift_redeemed": tier_display,
                "gift_duration": duration_label,
                "gift_from": gifter_username or "",
            }
        )
        return HttpResponseRedirect("%s?%s" % (reverse("index"), params))

    # Not logged in: redirect to signup with gift code and gifter context
    response = HttpResponseRedirect("%s?gift=%s" % (reverse("welcome-signup"), gift_code))
    response.set_cookie("nb_gift_code", gift_code, max_age=24 * 60 * 60)
    return response


@ajax_login_required
@json.json_view
def referral_data(request):
    stats = MReferral.get_referral_stats(request.user.pk)
    stats["referral_url"] = "https://%s/refer/%s" % (
        Site.objects.get_current().domain,
        request.user.username,
    )
    stats["username"] = request.user.username
    profile = request.user.profile
    if profile.is_pro:
        stats["referrer_tier"] = "pro"
    elif profile.is_archive:
        stats["referrer_tier"] = "archive"
    else:
        stats["referrer_tier"] = "premium"
    return stats


@ajax_login_required
@json.json_view
def gift_data(request):
    domain = Site.objects.get_current().domain
    gifts_sent = MGiftCode.objects.filter(gifting_user_id=request.user.pk).order_by("-created_date")
    gifts_received = MRedeemedCode.objects.filter(user_id=request.user.pk).order_by("-redeemed_date")

    return {
        "gifts_sent": [
            {
                "gift_code": g.gift_code,
                "gift_tier": getattr(g, "gift_tier", "premium"),
                "gift_url": "https://%s/gift/%s/%s/%s"
                % (domain, getattr(g, "gift_tier", "premium"), request.user.username, g.gift_code),
                "created_date": g.created_date.strftime("%Y-%m-%d") if g.created_date else None,
                "redeemed": bool(getattr(g, "redeemed_date", None)),
                "is_staff_gift": getattr(g, "is_staff_gift", False),
                "refunded": bool(getattr(g, "stripe_refund_id", None)),
            }
            for g in gifts_sent
        ],
        "gifts_received": [
            {
                "gift_code": g.gift_code,
                "redeemed_date": g.redeemed_date.strftime("%Y-%m-%d") if g.redeemed_date else None,
            }
            for g in gifts_received
        ],
    }
