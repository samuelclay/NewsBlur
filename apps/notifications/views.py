"""Notification views: manage push notification settings and device token registration."""

import os

import redis
from django.conf import settings
from django.contrib.admin.views.decorators import staff_member_required
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.utils.translation import gettext
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from apps.notifications import checkups, devices, web_push
from apps.notifications.models import (
    MUserAndroidTokens,
    MUserClassifierNotification,
    MUserFeedNotification,
    MUserNotificationTokens,
    NotificationFrequency,
)
from apps.notifications.origins import from_this_site
from apps.rss_feeds.models import Feed
from apps.team.bells import bells_changed
from apps.team.notify_feedlist import (
    feed_notifications,
    released_app_change,
    rule_sends,
)
from utils import json_functions as json
from utils import log as logging
from utils.ratelimit import ratelimit
from utils.user_functions import ajax_login_required, get_user
from utils.view_functions import is_true, render_to, required_params


@ajax_login_required
@json.json_view
def notifications_by_feed(request):
    user = get_user(request)
    # views.py: every setting is its holder's own, on a team site too (apps/team/notifications.py), and a team site
    # also says what the team's rules send them there (apps/team/notify_feedlist.py).
    notifications_by_feed = feed_notifications(user)

    return notifications_by_feed


@ajax_login_required
@json.json_view
def set_notifications_for_feed(request):
    user = get_user(request)
    feed_id = request.POST["feed_id"]
    notification_types = request.POST.getlist("notification_types") or request.POST.getlist(
        "notification_types[]"
    )
    notification_filter = request.POST.get("notification_filter")
    # views.py: a request without notification_frequency leaves the stored one, so an app that never sends it never
    # resets it, and an unknown one changes nothing (apps/notifications/frequency.py).
    frequency = request.POST.get("notification_frequency")
    if frequency is not None and frequency not in NotificationFrequency.__members__:
        return {"code": -1, "reason": "invalid_frequency"}
    # views.py: the setting is the asker's own on any site, a team site included, and changes nobody else's
    # (apps/team/notifications.py). It never changes a team's rule.
    created = False
    try:
        notification = MUserFeedNotification.objects.get(user_id=user.pk, feed_id=feed_id)
    except MUserFeedNotification.DoesNotExist:
        params = {
            "user_id": user.pk,
            "feed_id": feed_id,
        }
        notification = MUserFeedNotification.objects.create(**params)
        created = True

    # views.py: an app released before team rules sends back the whole list the feed list showed it, the rules'
    # channels among them, so on a site where rules send the asker anything only what it changed is stored, as a
    # change of their own setting (apps/team/notify_feedlist.py released_app_change). A client that sends own=1
    # sends their own setting as it is.
    if not is_true(request.POST.get("own")) and str(feed_id).isdigit():
        sent_by_rules = rule_sends(user, int(feed_id))
        if sent_by_rules:
            notification_types, notification_filter = released_app_change(
                None if created else notification, sent_by_rules, notification_types, notification_filter
            )

    web_was_off = not notification.is_web
    notification.is_focus = bool(notification_filter == "focus")
    notification.is_email = bool("email" in notification_types)
    notification.is_ios = bool("ios" in notification_types)
    notification.is_android = bool("android" in notification_types)
    notification.is_web = bool("web" in notification_types)
    if frequency is not None:
        notification.frequency = NotificationFrequency[frequency]
    notification.save()

    if (
        not notification.is_email
        and not notification.is_ios
        and not notification.is_android
        and not notification.is_web
    ):
        notification.delete()

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    if web_was_off and notification.is_web:
        r.publish(user.username, "notification:setup:%s" % feed_id)

    notifications_by_feed = feed_notifications(user)

    return {"notifications_by_feed": notifications_by_feed}


@ajax_login_required
@json.json_view
def get_classifier_notifications(request):
    """Get all classifier notifications for the current user."""
    user = get_user(request)
    return {"classifier_notifications": MUserClassifierNotification.for_user(user.pk)}


@ajax_login_required
@json.json_view
def set_classifier_notification(request):
    """Set notification channels for a specific classifier. Premium Archive only."""
    user = get_user(request)

    if not user.profile.is_archive:
        return {"code": -1, "message": gettext("Premium Archive required for classifier notifications")}

    classifier_type = request.POST.get("classifier_type", "")
    classifier_value = request.POST.get("classifier_value", "")
    scope = request.POST.get("scope", "feed")
    feed_id = int(request.POST.get("feed_id", 0))
    folder_name = request.POST.get("folder_name", "")
    is_regex = request.POST.get("is_regex", "") in ("true", "1", "True")
    notification_types = request.POST.getlist("notification_types") or request.POST.getlist(
        "notification_types[]"
    )

    if not classifier_type or not classifier_value:
        return {"code": -1, "message": gettext("classifier_type and classifier_value are required")}

    if classifier_type not in ("title", "author", "tag", "text", "url", "prompt", "image_prompt"):
        return {"code": -1, "message": gettext("Invalid classifier_type")}

    # is_regex only applies to title, text, url, author classifiers
    if is_regex and classifier_type not in ("title", "text", "url", "author"):
        is_regex = False

    try:
        notif = MUserClassifierNotification.objects.get(
            user_id=user.pk,
            classifier_type=classifier_type,
            classifier_value=classifier_value,
            is_regex=is_regex,
            scope=scope,
            feed_id=feed_id,
            folder_name=folder_name,
        )
    except MUserClassifierNotification.DoesNotExist:
        notif = MUserClassifierNotification.objects.create(
            user_id=user.pk,
            classifier_type=classifier_type,
            classifier_value=classifier_value,
            is_regex=is_regex,
            scope=scope,
            feed_id=feed_id,
            folder_name=folder_name,
        )

    notif.is_email = bool("email" in notification_types)
    notif.is_web = bool("web" in notification_types)
    notif.is_ios = bool("ios" in notification_types)
    notif.is_android = bool("android" in notification_types)
    notif.save()

    # Delete if all channels cleared
    if not any([notif.is_email, notif.is_web, notif.is_ios, notif.is_android]):
        notif.delete()

    # views.py: a teammate's bells ring on the team sites they see, which the team's markers tell the fetch
    # (apps/team/bells.py).
    bells_changed(user)

    logging.user(
        user,
        "~FCSet classifier notification: %s/%s (%s) -> %s"
        % (classifier_type, classifier_value[:30], scope, notification_types),
    )

    return {"classifier_notifications": MUserClassifierNotification.for_user(user.pk)}


@ajax_login_required
@json.json_view
def set_apns_token(request):
    """
    Apple Push Notification Service, token is sent by the iOS app. Used to send
    push notifications to iOS.
    """
    user = get_user(request)
    tokens = MUserNotificationTokens.get_tokens_for_user(user.pk)
    apns_token = request.POST.get("apns_token")
    if not apns_token:
        return {"code": -1, "message": gettext("Missing apns_token.")}

    logging.user(user, "~FCUpdating APNS push token")
    if apns_token not in tokens.ios_tokens:
        tokens.ios_tokens.append(apns_token)
        tokens.save()
        return {"message": gettext("Token saved.")}

    return {"message": gettext("Token already saved.")}


@ajax_login_required
@json.json_view
def set_android_token(request):
    """
    Android's push notification tokens. Not sure why I can't find this function in
    the Android code.
    """
    user = get_user(request)
    token = request.POST.get("token")
    if not token:
        return {"code": -1, "message": gettext("Missing token.")}

    logging.user(user, "~FCUpdating Android push token")
    # views.py: the app sends its token again every day. A token the server already has moves to the end, so
    # the cap in MUserAndroidTokens.register_token trims the devices that stopped checking in.
    if MUserAndroidTokens.register_token(user.pk, token):
        return {"message": gettext("Token saved.")}

    return {"message": gettext("Token already saved.")}


@ajax_login_required
@require_http_methods(["POST"])
@json.json_view
def device(request):
    """This app install or browser reports itself, as apps/notifications/devices.py describes: on launch, on coming
    back to the foreground, after asking for permission and on any change, with `push` on every report. Answers
    {code: 1, device} with the device as stored, or {code: -1, reason}, and 403 to another site's page
    (apps/notifications/origins.py)."""
    if not from_this_site(request):
        return HttpResponseForbidden()
    stored, refusal = devices.report_device(get_user(request), request.POST)
    if refusal:
        return {"code": -1, "reason": refusal}
    return {"code": 1, "device": stored}


@ajax_login_required
@require_http_methods(["POST"])
@json.json_view
def forget_device(request):
    """This app install or browser stops being one of the account's devices, as on signing out. Answers {code: 1}
    whether or not it was, {code: -1, reason} for a malformed device_id, and 403 to another site's page
    (apps/notifications/origins.py)."""
    if not from_this_site(request):
        return HttpResponseForbidden()
    refusal = devices.forget_device(get_user(request), request.POST.get("device_id"))
    if refusal:
        return {"code": -1, "reason": refusal}
    return {"code": 1}


@ajax_login_required
@require_http_methods(["POST"])
@json.json_view
def send_test_notification(request):
    """Send a test notification to the asker's own devices and email (apps/notifications/checkups.py), at most one
    every 5 minutes, a clock shared with the tests they send teammates (apps/team/notify_test_send.py). Answers
    {code: 1, test_id}, {code: -1, reason: "too_soon"}, and 403 to another site's page
    (apps/notifications/origins.py)."""
    if not from_this_site(request):
        return HttpResponseForbidden()
    user = get_user(request)
    if not checkups.take_test_start(user):
        return {"code": -1, "reason": checkups.TOO_SOON}
    return {"code": 1, "test_id": checkups.send_test(user, user)}


# views.py: the iOS extension that acknowledges a test has no login, so the signed ack is the only proof, and the
# limit is per address (utils/ratelimit.py).
@csrf_exempt
@ratelimit(minutes=1, requests=30, use_path=True)
@require_http_methods(["POST"])
@json.json_view
def test_ack(request):
    """A device acknowledges a test's push: test_id, device_id, ack and shown ("true" or "false"). Answers {code: 1},
    also when it was acknowledged before, or {code: -1, reason: "unknown_test" | "bad_ack" | "expired"}."""
    shown = request.POST.get("shown")
    refusal = checkups.acknowledge(
        request.POST.get("test_id"),
        request.POST.get("device_id"),
        request.POST.get("ack"),
        True if shown in ("true", "1") else False if shown in ("false", "0") else None,
    )
    if refusal:
        return {"code": -1, "reason": refusal}
    return {"code": 1}


@ajax_login_required
@require_http_methods(["GET"])
@json.json_view
def test_status(request, test_id):
    """A test and how each of its deliveries went, for its sender or its recipient. Anyone else is answered as for a
    test that does not exist: {code: -1, reason: "unknown_test"}."""
    found = checkups.test_status(get_user(request), test_id)
    if not found:
        return {"code": -1, "reason": checkups.UNKNOWN_TEST}
    return {"code": 1, "test": found}


# views.py: the page a test email's "I got it" link opens needs no login, since the signed token in its address is the
# proof (checkups.py email_confirm_url). Opening it records nothing, so a mail scanner that follows the link confirms
# nothing; only pressing its button, a POST, does.
@csrf_exempt
@require_http_methods(["GET", "POST"])
@render_to("notifications/test_email_received.xhtml")
def test_email_received(request, token):
    pressed = request.method == "POST"
    refusal = checkups.confirm_email(token, record=pressed)
    return {
        "valid": refusal is None,
        "expired": refusal == checkups.EXPIRED,
        "confirmed": pressed and refusal is None,
    }


@ajax_login_required
@require_http_methods(["GET"])
@json.json_view
def health(request):
    """How notifications reach the asker, and only the asker (apps/notifications/checkups.py notification_health):
    {code: 1, health: {channels, devices}}."""
    return {"code": 1, "health": checkups.notification_health(get_user(request))}


@ajax_login_required
@require_http_methods(["GET"])
@json.json_view
def web_push_key(request):
    """Whether browsers can subscribe to Web Push here (apps/notifications/web_push.py available), and the key to
    subscribe with: {code: 1, available: false}, or {code: 1, available: true, public_key}, public_key as
    PushManager.subscribe takes it as applicationServerKey."""
    if not web_push.available():
        return {"code": 1, "available": False}
    return {"code": 1, "available": True, "public_key": web_push.public_key()}


# views.py: the service worker the web client registers for Web Push, written beside the reader's other scripts.
PUSH_WORKER_PATH = os.path.join(settings.MEDIA_ROOT, "js", "newsblur", "push_worker.js")


@require_http_methods(["GET"])
def push_worker(request):
    """GET /push_worker.js: the service worker served from the site's own origin, as a worker must be, to anyone, with
    no login and nothing set: no cookie, and checked again on every registration (no-cache). 404 until the file is
    there."""
    try:
        with open(PUSH_WORKER_PATH, "rb") as worker:
            script = worker.read()
    except FileNotFoundError:
        raise Http404
    response = HttpResponse(script, content_type="application/javascript")
    response["Cache-Control"] = "no-cache"
    return response


@required_params(feed_id=int)
@staff_member_required
@json.json_view
def force_push(request):
    """
    Intended to force a push notification for a feed for testing. Handier than the console.
    """
    user = get_user(request)
    feed_id = request.GET["feed_id"]
    count = int(request.GET.get("count", 1))

    logging.user(user, "~BM~FWForce pushing %s stories: ~SB%s" % (count, Feed.get_by_id(feed_id)))
    sent_count, user_count = MUserFeedNotification.push_feed_notifications(
        feed_id, new_stories=count, force=True
    )

    return {"message": "Pushed %s notifications to %s users" % (sent_count, user_count)}
