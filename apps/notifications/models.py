"""Notification models: per-feed and per-classifier notification settings and device token storage.

MUserFeedNotification configures which feeds trigger push notifications and
at what frequency. MUserClassifierNotification configures which individual
classifiers (title, author, tag, text, url, and Natural Language AI prompts)
trigger push notifications. MUserNotificationTokens stores iOS APNS push tokens
and MUserAndroidTokens stores Android push tokens for delivering notifications.
MNotificationDevice is each app install or browser as it reports itself, and MNotificationTest one test notification
and how each of its deliveries went.
"""

import datetime
import enum
import functools
import html
import os
import re
import urllib.parse
from collections import defaultdict

import mongoengine as mongo
import redis
import requests
from bs4 import BeautifulSoup
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.text import format_lazy
from django.utils.translation import npgettext, pgettext_lazy
from google.auth import exceptions as google_auth_exceptions
from google.auth.transport.requests import AuthorizedSession
from google.oauth2 import service_account
from pyapns_client import (
    APNSClient,
    APNSDeviceException,
    APNSProgrammingException,
    APNSServerException,
    IOSNotification,
    IOSPayload,
    IOSPayloadAlert,
    UnregisteredException,
)
from pymongo import UpdateMany
from pymongo.errors import DuplicateKeyError, PyMongoError
from sentry_sdk import capture_exception

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierPrompt,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    compute_story_score,
)
from apps.notifications import budget
from apps.reader.folders import resolve_folders
from apps.reader.models import UserSubscription

# from django.utils.html import strip_tags
from apps.rss_feeds.models import Feed, MStory, renew_merge_feeds_locks
from utils import log as logging
from utils import mongoengine_fields
from utils.languages import account_translation
from utils.story_functions import truncate_chars
from utils.view_functions import is_true

# notifications/models.py names the classifier behind a notification email in the recipient's language, since
# the email renders after the match is described.
CLASSIFIER_MATCH_LABELS = {
    "title": pgettext_lazy("notification email classifier match", "Title"),
    "author": pgettext_lazy("notification email classifier match", "Author"),
    "tag": pgettext_lazy("notification email classifier match", "Tag"),
    "text": pgettext_lazy("notification email classifier match", "Text"),
    "url": pgettext_lazy("notification email classifier match", "URL"),
    "prompt": pgettext_lazy("notification email classifier match", "AI text filter"),
    "image_prompt": pgettext_lazy("notification email classifier match", "AI image filter"),
}

# notifications/models.py sends Android pushes through Firebase Cloud Messaging's HTTP v1 API, authorized by
# the service account key in settings.FCM_SERVICE_ACCOUNT_INFO.
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_SEND_URL = "https://fcm.googleapis.com/v1/projects/%s/messages:send"
FCM_ERROR_TYPE = "type.googleapis.com/google.firebase.fcm.v1.FcmError"
FCM_TIMEOUT_SECONDS = 10
# notifications/models.py drops an Android token only on these (HTTP status, FCM error code) answers, which
# mean the token can never work again. 400 INVALID_ARGUMENT is left out on purpose: FCM also answers it for a
# malformed request, so pruning on it could wipe every user's tokens after a payload bug.
FCM_DEAD_TOKEN_ERRORS = {(404, "UNREGISTERED"), (403, "SENDER_ID_MISMATCH")}
# notifications/models.py drops an Apple token only on these outcomes of push_apns, which say the token will never
# work again. A failure of APNs itself or on the way (apns_server, apns_programming, error) keeps it.
APNS_DEAD_TOKEN_OUTCOMES = {"refused:unregistered", "refused:invalid_token"}
# notifications/models.py: the outcome of a push APNs or FCM took (push_apns, push_fcm); any other is
# "refused:<reason>".
PUSH_ACCEPTED = "accepted"
# notifications/models.py: a claim that is still only a claim ("sending") is deleted; a mark of a sent story stays.
RELEASE_CLAIM_SCRIPT = """
for i = 1, #KEYS do
    if redis.call('GET', KEYS[i]) == 'sending' then
        redis.call('DEL', KEYS[i])
    end
end
return 1
"""


@functools.lru_cache(maxsize=None)
def fcm_session():
    """notifications/models.py: the authorized session that send_android posts through. It is built once per
    process and then reused, and it refreshes its own OAuth token."""
    credentials = service_account.Credentials.from_service_account_info(
        settings.FCM_SERVICE_ACCOUNT_INFO, scopes=[FCM_SCOPE]
    )
    return AuthorizedSession(credentials)


def emails_sent_key():
    """notifications/models.py: the Redis hash (REDIS_STATISTICS_POOL) of today's notification emails per account,
    which count_email counts against settings.MAX_EMAILS_SENT_PER_DAY_PER_USER."""
    return f"emails_sent:{datetime.datetime.now().strftime('%Y%m%d')}"


def record_device_sends(user_id, kind, outcomes, dropped=(), stamps=None):
    """notifications/models.py: what a send (MUserFeedNotification.send_apns, send_fcm) did to each token, recorded on
    the reported devices of this account that hold them (MNotificationDevice): `last_sent_date` (UTC) where the push
    service accepted it, and `last_failure` {date, reason} where it refused it, with the reason "unregistered" for a
    token the sender dropped. A token no device of this account holds changes nothing. An Apple token is compared in
    lower case, as devices.py stores it. One write for all of a send's devices, with one update for those accepted and
    one for each reason of refusal, or none here when stamps is a list: the updates are added to it, for a sender of
    one story to many accounts to write together (SendBatch.write_stamps). The record is a note beside the send, never
    part of it: a database failure while writing it is logged and reported, and the sender goes on as the push service
    answered."""
    same_token = (lambda token: token.lower()) if kind == "apns" else (lambda token: token)
    dropped = set(dropped)
    accepted = sorted({same_token(token) for token, outcome in outcomes.items() if outcome == PUSH_ACCEPTED})
    refused = defaultdict(set)
    for token, outcome in outcomes.items():
        if outcome != PUSH_ACCEPTED:
            reason = "unregistered" if token in dropped else outcome.split(":", 1)[-1]
            refused[reason].add(same_token(token))
    now = datetime.datetime.utcnow()
    devices = {"user_id": user_id, "push_kind": kind}
    updates = []
    if accepted:
        updates.append(
            UpdateMany(dict(devices, push_token={"$in": accepted}), {"$set": {"last_sent_date": now}})
        )
    for reason, tokens in sorted(refused.items()):
        updates.append(
            UpdateMany(
                dict(devices, push_token={"$in": sorted(tokens)}),
                {"$set": {"last_failure": {"date": now, "reason": reason}}},
            )
        )
    if stamps is not None:
        stamps.extend(updates)
        return
    write_device_stamps(updates, "%s for user %s" % (kind, user_id))


def write_device_stamps(updates, whose):
    """notifications/models.py: record_device_sends' updates written in one write, a failure logged, naming `whose`
    send it was, and reported."""
    if not updates:
        return
    try:
        MNotificationDevice._get_collection().bulk_write(updates, ordered=False)
    except PyMongoError as e:
        logging.error(" ***> ~FRSend records of %s not written: %s" % (whose, type(e).__name__))
        capture_exception(e)


def fcm_connection(user):
    """notifications/models.py: (the FCM session, the send URL), or None when Android pushes are off until the
    Firebase service account key is in settings, or when the key cannot be read, which is logged for user."""
    if not settings.FCM_SERVICE_ACCOUNT_INFO:
        return None
    try:
        return fcm_session(), FCM_SEND_URL % settings.FCM_SERVICE_ACCOUNT_INFO["project_id"]
    except (KeyError, ValueError) as e:
        # models.py: google-auth raises ValueError for a key it cannot read. It is logged, not raised, so
        # the email, web and iOS channels that push_story_notification sends alongside still go out.
        logging.user(user, "~BMAndroid notification key error: ~FR~SB%s" % e)
        return None


def fcm_error_code(response):
    """notifications/models.py: FCM's own code for a failed send, such as UNREGISTERED. It sits in an FcmError
    detail, next to a generic status (NOT_FOUND) that is returned when no detail carries a code."""
    try:
        body = response.json()
    except ValueError:
        # models.py: an error page from a gateway is not JSON, so it has no FCM code.
        return None

    error = body.get("error") if isinstance(body, dict) else None
    if not isinstance(error, dict):
        return None

    for detail in error.get("details") or []:
        if isinstance(detail, dict) and detail.get("@type") == FCM_ERROR_TYPE:
            return detail.get("errorCode")
    return error.get("status")


class NotificationFrequency(enum.Enum):
    immediately = 1
    hour_1 = 2
    hour_6 = 3
    hour_12 = 4
    hour_24 = 5
    min_15 = 6


class MUserNotificationTokens(mongo.Document):
    """A user's push notification tokens"""

    user_id = mongo.IntField()
    ios_tokens = mongo.ListField(mongo.StringField(max_length=1024))
    use_sandbox = mongo.BooleanField(default=False)

    meta = {
        "collection": "notification_tokens",
        "indexes": [
            {
                "fields": ["user_id"],
                "unique": True,
            }
        ],
        "allow_inheritance": False,
    }

    @classmethod
    def get_tokens_for_user(cls, user_id):
        try:
            tokens = cls.objects.get(user_id=user_id)
        except cls.DoesNotExist:
            tokens = cls.objects.create(user_id=user_id)

        return tokens


class MUserAndroidTokens(mongo.Document):
    """A user's Firebase Cloud Messaging tokens, one per Android install that has notifications on.

    notifications/models.py keeps these out of MUserNotificationTokens on purpose. That document loads
    strictly, so a new field on it makes the previous release raise FieldDoesNotExist while a deploy rolls
    out and after a rollback, which stops iOS pushes. The previous release never reads this collection.
    """

    # models.py: send_android posts to every token in turn, so a pile of stale ones slows each push. Only the
    # tokens seen most recently are kept (set_android_token in views.py); the app sends its token again every day.
    MAX_TOKENS_PER_USER = 10
    REGISTER_ATTEMPTS = 5

    user_id = mongo.IntField()
    android_tokens = mongo.ListField(mongo.StringField(max_length=1024))

    meta = {
        "collection": "notification_android_tokens",
        "indexes": [
            {
                "fields": ["user_id"],
                "unique": True,
            }
        ],
        "allow_inheritance": False,
    }

    @classmethod
    def register_token(cls, user_id, token):
        """Stores a device's token as the most recently seen one and returns whether it was new.

        notifications/models.py writes the reordered list only if the stored list is still the one it read, and
        reads again otherwise. A plain load, change and save would erase a token another of the user's devices
        registers at the same moment, and separate $pull and $push updates would store a token twice when the
        app sends it from two places at once.
        """
        collection = cls._get_collection()
        for _ in range(cls.REGISTER_ATTEMPTS):
            saved = collection.find_one({"user_id": user_id}, {"android_tokens": 1})
            if saved is None:
                try:
                    collection.insert_one({"user_id": user_id, "android_tokens": [token]})
                except DuplicateKeyError:
                    # models.py: another device created the user's document a moment earlier. Read it and go on.
                    continue
                return True

            saved_tokens = saved.get("android_tokens") or []
            most_recent_last = [t for t in saved_tokens if t != token] + [token]
            most_recent_last = most_recent_last[-cls.MAX_TOKENS_PER_USER :]
            if most_recent_last == saved_tokens:
                return False

            unchanged_since_read = {"_id": saved["_id"], "android_tokens": saved_tokens}
            result = collection.update_one(
                unchanged_since_read, {"$set": {"android_tokens": most_recent_last}}
            )
            if result.matched_count:
                return token not in saved_tokens

        # models.py: every attempt lost to another registration. Store the token wherever it lands; the app
        # sends it again within a day, which puts it back in order.
        collection.update_one({"user_id": user_id}, {"$addToSet": {"android_tokens": token}}, upsert=True)
        return True


class MNotificationDevice(mongo.Document):
    """One app install or browser profile that can receive notifications, as it last reported itself through POST
    /notifications/device (apps/notifications/devices.py): the account signed in on it, its platform, whether
    notifications are allowed on it, and the address pushes reach it at. It is the store of a browser's Web Push
    subscription, and the record of every platform's permission and deliveries that the checkup reads.

    notifications/models.py loads it without strict checking, unlike the other notification documents, so a later
    release can add a field to it in the deploy that starts writing it. `device_id` is made by the client once per
    install and is unique; `push_token` is held by one document at most (devices.py), so a token is never sent to
    twice. `last_sent_date` and `last_failure` are written by the senders and `last_ack_date` by a test notification's
    acknowledgement, never by a report."""

    PLATFORMS = ("ios", "mac", "android", "web")
    PERMISSIONS = ("allowed", "provisional", "denied", "not_asked", "unknown")
    PUSH_KINDS = ("apns", "fcm", "web", "none")

    device_id = mongo.StringField(max_length=64)
    user_id = mongo.IntField()
    platform = mongo.StringField(choices=PLATFORMS)
    name = mongo.StringField()
    app_version = mongo.StringField()
    permission = mongo.StringField(choices=PERMISSIONS)
    # models.py: Android's own notifications switch, None where the platform has none.
    app_on = mongo.BooleanField(null=True)
    push_kind = mongo.StringField(choices=PUSH_KINDS, default="none")
    # models.py: the APNs or FCM token, or the Web Push endpoint, absent when push_kind is "none".
    push_token = mongo.StringField()
    # models.py: a Web Push subscription's {"p256dh", "auth"}, each as the browser gave it (base64url).
    web_keys = mongo.DictField()
    reported_date = mongo.DateTimeField()
    last_sent_date = mongo.DateTimeField()
    # models.py: {"date", "reason"} of the last push its push service refused.
    last_failure = mongo.DictField()
    last_ack_date = mongo.DateTimeField()

    meta = {
        "collection": "notification_devices",
        "indexes": [
            {"fields": ["device_id"], "unique": True},
            "user_id",
            # models.py: only documents that hold a token are in it, so any number of devices can hold none.
            {
                "fields": ["push_token"],
                "unique": True,
                "partialFilterExpression": {"push_token": {"$exists": True}},
            },
        ],
        "allow_inheritance": False,
        "strict": False,
    }


class MNotificationTest(mongo.Document):
    """One test notification sent to one person's devices and email (apps/notifications/checkups.py): who sent it, to
    whom, for which team (None for a test sent to oneself; step 11 sends to teammates), when (UTC), and each delivery as
    it went: [{device_id, name, platform, channel ("push" or "email"), outcome, sent_date, acked_date, shown}]. An
    outcome is "sending", "accepted", "refused:<reason>" or "skipped:<reason>"; acked_date and shown are a device's
    acknowledgement, or on the email the recipient's "I got it". Nothing secret is kept on it.

    A test a teammate sent through the team (apps/team/notify_test_send.py) also keeps its TeamNotificationTest row's
    id (team_test_id) and its sender's username (sender_username), the pubsub channel its acknowledgements tell. A
    person's own test has neither.

    notifications/models.py loads it without strict checking, as MNotificationDevice, and a TTL index removes it 7 days
    after it was made."""

    sent_by = mongo.IntField()
    recipient = mongo.IntField()
    team_id = mongo.IntField(null=True)
    team_test_id = mongo.IntField()
    sender_username = mongo.StringField()
    created_date = mongo.DateTimeField()
    deliveries = mongo.ListField(mongo.DictField())

    meta = {
        "collection": "notification_tests",
        "indexes": [
            {"fields": ["created_date"], "expireAfterSeconds": 7 * 24 * 60 * 60},
            "recipient",
        ],
        "allow_inheritance": False,
        "strict": False,
    }


class SendBatch:
    """notifications/models.py: what a sender of one story to many accounts (apps/team/notify_send.py) reads for all of
    them at once, through the senders' `batch` argument: their iOS tokens, Android tokens and Web Push browsers, each
    kind read in one query and only when asked for, and what the senders record on devices (record_device_sends),
    kept for write_stamps to write in one write. An account with no document of a kind has no tokens here, and nothing
    is made for it."""

    def __init__(self, user_ids, ios=False, android=False, web=False):
        user_ids = sorted(user_ids)
        self.stamps = []
        self._ios = {}
        self._android = {}
        self._web = defaultdict(list)
        if ios and user_ids:
            self._ios = {
                tokens.user_id: tokens for tokens in MUserNotificationTokens.objects(user_id__in=user_ids)
            }
        # models.py: send_fcm reads no tokens while Android pushes are off, so neither does the batch.
        if android and user_ids and settings.FCM_SERVICE_ACCOUNT_INFO:
            self._android = {
                tokens.user_id: tokens for tokens in MUserAndroidTokens.objects(user_id__in=user_ids)
            }
        if web and user_ids:
            # models.py: web_push.py imports this module.
            from apps.notifications import web_push

            for device in web_push.subscribed_devices_of(user_ids):
                self._web[device["user_id"]].append(device)

    def ios_tokens(self, user_id):
        return self._ios.get(user_id) or MUserNotificationTokens(user_id=user_id)

    def android_tokens(self, user_id):
        return self._android.get(user_id)

    def web_devices(self, user_id):
        return self._web.get(user_id, [])

    def write_stamps(self):
        """Write what the senders recorded on devices since the last call, in one write."""
        stamps, self.stamps = self.stamps, []
        write_device_stamps(stamps, "a team's notifications")


def _merge_notification_delivery(existing, notification):
    existing.is_email = existing.is_email or notification.is_email
    existing.is_web = existing.is_web or notification.is_web
    existing.is_ios = existing.is_ios or notification.is_ios
    existing.is_android = existing.is_android or notification.is_android
    if notification.last_notification_date and (
        not existing.last_notification_date
        or notification.last_notification_date > existing.last_notification_date
    ):
        existing.last_notification_date = notification.last_notification_date


class MUserFeedNotification(mongo.Document):
    """A user's notifications of a single feed."""

    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    frequency = mongoengine_fields.IntEnumField(NotificationFrequency)
    is_focus = mongo.BooleanField()
    last_notification_date = mongo.DateTimeField(default=datetime.datetime.now)
    is_email = mongo.BooleanField()
    is_web = mongo.BooleanField()
    is_ios = mongo.BooleanField()
    is_android = mongo.BooleanField()
    ios_tokens = mongo.ListField(mongo.StringField(max_length=1024))

    meta = {
        "collection": "notifications",
        "indexes": [
            "feed_id",
            {
                "fields": ["user_id", "feed_id"],
                "unique": True,
            },
        ],
        "allow_inheritance": False,
    }

    def __str__(self):
        notification_types = []
        if self.is_email:
            notification_types.append("email")
        if self.is_web:
            notification_types.append("web")
        if self.is_ios:
            notification_types.append("ios")
        if self.is_android:
            notification_types.append("android")

        # models.py: a negative user id is a team's marker, the sign its rules cover the site
        # (apps/team/notify_rules.py), and no account.
        if self.user_id is not None and self.user_id < 0:
            holder = "team %s" % -self.user_id
        else:
            holder = User.objects.get(pk=self.user_id).username
        return "%s/%s: %s -> %s" % (
            holder,
            Feed.get_by_id(self.feed_id),
            ",".join(notification_types),
            self.last_notification_date,
        )

    @classmethod
    def feed_has_users(cls, feed_id):
        return cls.users_for_feed(feed_id).count()

    @classmethod
    def users_for_feed(cls, feed_id):
        notifications = cls.objects.filter(feed_id=feed_id)

        return notifications

    @classmethod
    def feeds_for_user(cls, user_id):
        return cls.settings_by_feed(cls.objects.filter(user_id=user_id))

    @classmethod
    def settings_by_feed(cls, notifications):
        """{feed id: {"notification_types", "notification_filter", "notification_frequency"}} of these settings, as the
        feed list gives them. A setting with no frequency stored is sent immediately."""
        notifications_by_feed = {}

        for feed in notifications:
            notifications_by_feed[feed.feed_id] = {
                "notification_types": [],
                "notification_filter": "focus" if feed.is_focus else "unread",
                "notification_frequency": (feed.frequency or NotificationFrequency.immediately).name,
            }
            if feed.is_email:
                notifications_by_feed[feed.feed_id]["notification_types"].append("email")
            if feed.is_web:
                notifications_by_feed[feed.feed_id]["notification_types"].append("web")
            if feed.is_ios:
                notifications_by_feed[feed.feed_id]["notification_types"].append("ios")
            if feed.is_android:
                notifications_by_feed[feed.feed_id]["notification_types"].append("android")

        return notifications_by_feed

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id, user_id=None):
        """Move one reader's notifications, or everyone's during a feed merge."""
        duplicate_notifications = cls.objects.filter(feed_id=duplicate_feed_id)
        if user_id is not None:
            duplicate_notifications = duplicate_notifications.filter(user_id=user_id)
        count = duplicate_notifications.count()
        if count:
            logging.info(
                " ---> Switching %s notification settings from feed %s to %s"
                % (count, duplicate_feed_id, original_feed_id)
            )
            for notification in duplicate_notifications:
                renew_merge_feeds_locks()
                # Check if user already has notifications for the original feed
                try:
                    existing = cls.objects.get(user_id=notification.user_id, feed_id=original_feed_id)
                    _merge_notification_delivery(existing, notification)
                    existing.is_focus = existing.is_focus or notification.is_focus
                    if notification.frequency and not existing.frequency:
                        existing.frequency = notification.frequency
                    # Merge iOS tokens
                    if notification.ios_tokens:
                        existing_tokens = set(existing.ios_tokens or [])
                        existing_tokens.update(notification.ios_tokens)
                        existing.ios_tokens = list(existing_tokens)
                    existing.save()
                    notification.delete()
                except cls.DoesNotExist:
                    # No existing notification, just update feed_id
                    notification.feed_id = original_feed_id
                    notification.save()
        return count

    @classmethod
    def push_feed_notifications(cls, feed_id, new_stories, force=False):
        # models.py: apps/team imports this module.
        from apps.team.notifications import holding_subscription, sending_subscription

        feed = Feed.get_by_id(feed_id)
        notifications = MUserFeedNotification.users_for_feed(feed.pk)
        logging.debug(
            "   ---> [%-30s] ~FCPushing out notifications to ~SB%s users~SN for ~FB~SB%s stories"
            % (feed, len(notifications), new_stories)
        )
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        latest_story_hashes = r.zrange("zF:%s" % feed.pk, -1 * new_stories, -1)
        mstories = MStory.objects.filter(story_hash__in=latest_story_hashes).order_by("-story_date")
        stories = Feed.format_stories(mstories)
        total_sent_count = 0

        # models.py: a negative user id is a team's marker, the sign its rules cover the site
        # (apps/team/notify_rules.py), and no account. Every person's own setting is sent here as it always has been,
        # and then the markers go to the team's own sender, which sends each teammate what the rules reaching them
        # send, on copies of the stories taken before anything here changed them. The claims both make keep a story
        # from going twice on one channel.
        markers = [row for row in notifications if (row.user_id or 0) < 0]
        team_stories = [dict(story) for story in stories] if markers else []

        for user_feed_notification in notifications:
            if (user_feed_notification.user_id or 0) < 0:
                continue
            sent_count = 0
            try:
                user = User.objects.get(pk=user_feed_notification.user_id)
            except User.DoesNotExist:
                continue
            months_ago = datetime.datetime.now() - datetime.timedelta(days=90)
            if user.profile.last_seen_on < months_ago:
                logging.user(user, f"~FBSkipping notifications, last seen: ~SB{user.profile.last_seen_on}")
                continue
            last_notification_date = user_feed_notification.last_notification_date
            # models.py: the setting is its holder's own, sent only to them. A team site they see is held on the team's
            # subscription, whose training scores its stories, and it is sent on that subscription read as theirs
            # (apps/team/notifications.py).
            holding = holding_subscription(user, user_feed_notification.feed_id)
            if not holding:
                continue
            classifiers = user_feed_notification.classifiers(holding)

            if classifiers is None:
                if settings.DEBUG:
                    logging.debug("Has no usersubs")
                continue
            usersub = sending_subscription(holding, user)

            for story in stories:
                if sent_count >= 3:
                    if settings.DEBUG:
                        logging.debug("Sent too many, ignoring...")
                    continue
                if story["story_date"] <= last_notification_date and not force:
                    if settings.DEBUG:
                        logging.debug(
                            "Story date older than last notification date: %s <= %s"
                            % (story["story_date"], last_notification_date)
                        )
                    continue

                if story["story_date"] > user_feed_notification.last_notification_date:
                    user_feed_notification.last_notification_date = story["story_date"]
                    user_feed_notification.save()

                story["story_content"] = html.unescape(story["story_content"])

                sent = user_feed_notification.push_story_notification(
                    story, classifiers, usersub, force=force
                )
                if sent:
                    sent_count += 1
                    total_sent_count += 1

        if markers:
            from apps.team.notify_send import send_team_rules

            total_sent_count += send_team_rules(feed, team_stories, markers, force=force)
        return total_sent_count, len(notifications)

    def classifiers(self, usersub):
        """The site training this setting's stories are scored with: the training of the account whose subscription
        usersub is, the setting's holder for a site of their own and the team owner for a team site
        (apps/team/notifications.py holding_subscription)."""
        classifiers = {}
        trained_by = usersub.user_id
        if usersub.is_trained:
            classifiers["feeds"] = list(
                MClassifierFeed.objects(user_id=trained_by, feed_id=self.feed_id, social_user_id=0)
            )
            classifiers["authors"] = list(MClassifierAuthor.objects(user_id=trained_by, feed_id=self.feed_id))
            classifiers["titles"] = list(MClassifierTitle.objects(user_id=trained_by, feed_id=self.feed_id))
            classifiers["tags"] = list(MClassifierTag.objects(user_id=trained_by, feed_id=self.feed_id))
            user = User.objects.get(pk=trained_by)
            if user.profile.premium_available_text_classifiers:
                classifiers["texts"] = list(MClassifierText.objects(user_id=trained_by, feed_id=self.feed_id))
            else:
                classifiers["texts"] = []

        return classifiers

    def title_and_body(self, story, usersub, notification_title_only=False):
        def replace_with_newlines(element):
            text = ""
            for elem in element.recursiveChildGenerator():
                if isinstance(elem, (str,)):
                    text += elem
                elif elem.name == "br":
                    text += "\n"
                elif elem.name == "p":
                    text += "\n\n"
            text = re.sub(r" +", " ", text).strip()
            return text

        feed_title = usersub.user_title or usersub.feed.feed_title
        # title = "%s: %s" % (feed_title, story['story_title'])
        title = feed_title
        soup = BeautifulSoup(story["story_content"].strip(), features="lxml")
        # if notification_title_only:
        subtitle = None
        body_title = html.unescape(story["story_title"]).strip()
        body_content = replace_with_newlines(soup)
        if body_content:
            if body_title == body_content[: len(body_title)] or body_content[:100] == body_title[:100]:
                body_content = ""
            else:
                body_content = f"\n※ {body_content}"
        body = f"{body_title}{body_content}"
        # else:
        #     subtitle = html.unescape(story['story_title'])
        #     body = replace_with_newlines(soup)
        body = truncate_chars(body.strip(), 3600)
        if not body:
            body = " "

        if not usersub.user.profile.is_premium:
            body = "Please upgrade to a premium subscription to receive full push notifications."

        return title, subtitle, body

    def push_story_notification(self, story, classifiers, usersub, force=False):
        """Send a story on this setting's channels. Returns whether it was sent now: a story held for its window's
        summary is not."""
        if not self.passes_score(story, classifiers):
            return False

        # models.py: a setting with a frequency other than immediately sends the first story of a quiet window and
        # holds the rest for one summary when the window ends (apps/notifications/frequency.py). frequency.py imports
        # this module. The setting is its holder's own, so it is the source of its pair.
        from apps.notifications import frequency

        if not force and frequency.holds_story(self, story, self.user_id):
            return False

        return self.send_story_now(story, usersub, force=force)

    def passes_score(self, story, classifiers):
        """Whether the story passes this setting's test: shown by the classifiers, and in Focus for a Focus setting."""
        story_score = self.story_score(story, classifiers)
        if self.is_focus and story_score <= 0:
            if settings.DEBUG:
                logging.debug("Is focus, but story is hidden")
            return False
        elif story_score < 0:
            if settings.DEBUG:
                logging.debug("Is unread, but story is hidden")
            return False
        return True

    def send_story_now(self, story, usersub, force=False, team_source=None):
        """Send a story on each of this setting's channels that claims it, at most once a channel for the account.
        team_source is the apps/notifications/budget.py source a team sends the story from, whose pushes its budget
        counts. Returns whether any channel handed it over: to a push service that took it, to the open tabs' channel
        or to the mailer. No token, no address, a limit reached or a budget cut hands nothing over."""
        user = User.objects.get(pk=self.user_id)
        channels_to_send = MUserClassifierNotification.claim_story_channels(
            self.user_id,
            story["story_hash"],
            is_email=self.is_email,
            is_web=self.is_web,
            is_ios=self.is_ios,
            is_android=self.is_android,
            force=force,
        )
        if not any(channels_to_send.values()):
            return False

        logging.user(
            user,
            "~FCSending push notification: %s/%s" % (story["story_title"][:40], story["story_hash"]),
        )

        original_channels = (self.is_email, self.is_web, self.is_ios, self.is_android)
        try:
            self.is_email = channels_to_send.get("email", False)
            self.is_web = channels_to_send.get("web", False)
            self.is_ios = channels_to_send.get("ios", False)
            self.is_android = channels_to_send.get("android", False)

            delivered = [
                self.send_web(story, user, usersub, team_source=team_source),
                self.send_ios(story, user, usersub, team_source=team_source),
                self.send_android(story, user, team_source=team_source),
                self.send_email(story, usersub),
            ]

            MUserClassifierNotification.mark_story_sent(
                self.user_id,
                story["story_hash"],
                is_email=channels_to_send.get("email", False),
                is_web=channels_to_send.get("web", False),
                is_ios=channels_to_send.get("ios", False),
                is_android=channels_to_send.get("android", False),
            )
        finally:
            self.is_email, self.is_web, self.is_ios, self.is_android = original_channels

        return any(delivered)

    def send_web(self, story, user, usersub, team_source=None, batch=None):
        """Publish a story to the account's open NewsBlur tabs, then push it to each of the account's browsers with a
        Web Push subscription (apps/notifications/web_push.py): {type: "story", story_hash, story_feed_id, user_id,
        title, body, icon}, with the title and body the iOS alert has and the site's icon. A team source's push skips
        a browser past its day's budget. A SendBatch gives the browsers and keeps what is recorded on them. Returns
        whether either handed it over."""
        if not self.is_web:
            return False

        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(user.username, "notification:%s,%s" % (story["story_hash"], story["story_title"]))
        # models.py: web_push.py imports this module.
        from apps.notifications import web_push

        devices = batch.web_devices(user.pk) if batch else web_push.subscribed_devices(user)
        if devices:
            title, _, body = self.title_and_body(story, usersub)
            web_push.send_to_devices(
                user,
                devices,
                {
                    "type": "story",
                    "story_hash": story["story_hash"],
                    "story_feed_id": story["story_feed_id"],
                    "user_id": self.user_id,
                    "title": title,
                    "body": body,
                    "icon": self.email_favicon_url(usersub.feed),
                },
                "~BMStory notification by Web Push: ~FY~SB%s~SN~BM~FY/~SB%s"
                % (story["story_title"][:50], usersub.feed.feed_title[:50]),
                team_source=team_source,
                stamps=batch.stamps if batch else None,
            )
        return True

    def send_ios(self, story, user, usersub, team_source=None, batch=None):
        """Push a story to the account's iPhones, iPads and Macs, their tokens from a SendBatch when given. Returns
        whether APNs took it for any of them."""
        if not self.is_ios:
            return False

        notification_title_only = is_true(user.profile.preference_value("notification_title_only"))
        title, subtitle, body = self.title_and_body(story, usersub, notification_title_only)
        image_url = None
        if len(story["image_urls"]):
            image_url = story["image_urls"][0]

        alert = IOSPayloadAlert(title=title, subtitle=subtitle, body=body)
        custom_data = {
            "story_hash": story["story_hash"],
            "story_feed_id": story["story_feed_id"],
        }
        if image_url:
            custom_data["image_url"] = image_url
        if usersub.feed.is_daily_briefing:
            custom_data["is_daily_briefing"] = True

        payload = IOSPayload(
            alert=alert,
            custom=custom_data,
            category="STORY_CATEGORY",
            mutable_content=True,
        )
        return self.send_apns(
            user,
            payload,
            "~BMStory notification by iOS: ~FY~SB%s~SN~BM~FY/~SB%s"
            % (story["story_title"][:50], usersub.feed.feed_title[:50]),
            team_source=team_source,
            batch=batch,
        )

    def send_apns(self, user, payload, log_line, team_source=None, batch=None):
        """Push an iOS payload to each of this setting's account's devices, logging log_line for each, and drop the
        tokens APNs says will never work again (APNS_DEAD_TOKEN_OUTCOMES); a failure of APNs or on the way keeps the
        token, and its device records that failure's own reason. A team source's push skips a device past its day's
        budget (apps/notifications/budget.py). A SendBatch gives the tokens and keeps what is recorded on the devices.
        Returns whether APNs took it for any device."""
        if batch:
            tokens = batch.ios_tokens(self.user_id)
        else:
            tokens = MUserNotificationTokens.get_tokens_for_user(self.user_id)
        pushes = []
        for token in tokens.ios_tokens:
            if team_source and not budget.take_destination_push(token, user, apple=True):
                # models.py: a push not sent says nothing of the token, so it is kept.
                continue
            pushes.append((token, payload))
        outcomes = self.push_apns(user, pushes, log_line, use_sandbox=tokens.use_sandbox)

        dead_tokens = sorted(
            token for token, outcome in outcomes.items() if outcome in APNS_DEAD_TOKEN_OUTCOMES
        )
        if dead_tokens:
            # models.py: pull only the dead tokens, so a token the app registered while this push was in flight
            # (set_apns_token in views.py) is not overwritten.
            MUserNotificationTokens.objects(user_id=self.user_id).update(pull_all__ios_tokens=dead_tokens)
        record_device_sends(
            self.user_id, "apns", outcomes, dropped=dead_tokens, stamps=batch.stamps if batch else None
        )
        return PUSH_ACCEPTED in outcomes.values()

    @staticmethod
    def push_apns(user, pushes, log_line, use_sandbox=False):
        """Push each (token, payload) of pushes through APNs, logging log_line for each, and answer {token: outcome}:
        PUSH_ACCEPTED, or "refused:<reason>" for a push APNs refused or that failed on the way, the client failing to
        be built included. The story senders and a test notification (apps/notifications/checkups.py) both push
        through here."""
        # Using APNS with Token-based authentication (recommended by Apple):
        # 1. Go to Apple Developer Portal -> Certificates, Identifiers & Profiles -> Keys
        # 2. Create a new key with APNS enabled
        # 3. Download the .p8 key file (only available once)
        # 4. Save the key file to secrets/certificates/ios/apns_key.p8
        # 5. Note your Team ID and Key ID
        # 6. Deploy: aps -l work -t apns,repo,celery

        # Legacy certificate method (kept for reference):
        # 0. Upgrade to latest openssl: brew install openssl
        # 1. Create certificate signing request in Keychain Access
        # 2. Upload to https://developer.apple.com/account/resources/certificates/list
        # 3. Download to secrets/certificates/ios/aps.cer
        # 4. Open in Keychain Access, Under "My Certificates":
        #    - export "Apple Push Service: com.newsblur.NewsBlur" as aps.p12 (or just use aps.cer in #5)
        #    - export private key as aps_key.p12 WITH A PASSPHRASE (removed later)
        # 5. openssl x509 -in aps.cer -inform DER -out aps.pem -outform PEM
        # 6. openssl pkcs12 -in aps_key.p12 -out aps_key.pem -nodes -legacy
        # 7. openssl rsa -out aps_key.noenc.pem -in aps_key.pem
        # 7. cat aps.pem aps_key.noenc.pem > aps.p12.pem
        # 8. Verify: openssl s_client -connect gateway.push.apple.com:2195 -cert aps.p12.pem
        # 9. Deploy: aps -l work -t apns,repo,celery

        # Using token-based authentication (modern method with pyapns-client)
        key_file_path = "/srv/newsblur/config/certificates/apns_key.p8"

        # Create APNS client
        try:
            apns = APNSClient(
                mode=APNSClient.MODE_DEV if use_sandbox else APNSClient.MODE_PROD,
                root_cert_path=None,
                auth_key_path=key_file_path,
                auth_key_id=settings.APNS_KEY_ID,
                team_id=settings.APNS_TEAM_ID,
            )
        except Exception as e:
            # models.py: a client that cannot be built, such as one whose key file cannot be read, refuses every push
            # of this call as "refused:error", which keeps each token (APNS_DEAD_TOKEN_OUTCOMES), so the story's
            # other channels still go. The log names the failure's class only; the error monitor gets the failure.
            logging.user(user, "~BMiOS notification client not built: ~FR%s" % type(e).__name__)
            capture_exception(e)
            return {token: "refused:error" for token, _ in pushes}

        outcomes = {}
        for token, payload in pushes:
            logging.user(user, log_line)

            notification = IOSNotification(payload=payload, topic="com.newsblur.NewsBlur")

            try:
                apns.push(notification=notification, device_token=token)
                outcomes[token] = PUSH_ACCEPTED
                if settings.DEBUG:
                    logging.user(user, "~BMiOS token good: ~FB~SB%s / %s" % (token[:50], len(outcomes)))
            except UnregisteredException as e:
                outcomes[token] = "refused:unregistered"
                logging.user(
                    user,
                    "~BMiOS token unregistered: ~FR~SB%s (since %s)" % (token[:50], e.timestamp_datetime),
                )
            except APNSDeviceException as e:
                outcomes[token] = "refused:invalid_token"
                logging.user(user, "~BMiOS token invalid: ~FR~SB%s" % (token[:50]))
            except APNSServerException as e:
                outcomes[token] = "refused:apns_server"
                logging.user(user, "~BMiOS notification server error: ~FR~SB%s - %s" % (token[:50], str(e)))
            except APNSProgrammingException as e:
                outcomes[token] = "refused:apns_programming"
                logging.user(
                    user, "~BMiOS notification programming error: ~FR~SB%s - %s" % (token[:50], str(e))
                )
            except Exception as e:
                outcomes[token] = "refused:error"
                logging.user(user, "~BMiOS notification error: ~FR~SB%s - %s" % (token[:50], str(e)))
            finally:
                apns.close()
        return outcomes

    def send_android(self, story, user, team_source=None, batch=None):
        """Send a story to the account's Android devices, their tokens from a SendBatch when given. Returns whether FCM
        took it for any of them."""
        if not self.is_android:
            return False

        # models.py: a data-only message, with no notification block, so the app wakes, fetches the story and draws
        # its own notification. FCM rejects data values that are not strings.
        return self.send_fcm(
            user,
            {
                "story_hash": story["story_hash"],
                "story_feed_id": str(story["story_feed_id"]),
                "user_id": str(self.user_id),
            },
            "~BMStory notification by Android: ~FY~SB%s~SN~BM~FY/~SB%s"
            % (story["story_title"][:50], story["story_hash"]),
            team_source=team_source,
            batch=batch,
        )

    def send_fcm(self, user, data, log_line, team_source=None, batch=None):
        """Send an FCM data message to each of this setting's account's Android devices, logging log_line for each,
        and drop the tokens FCM says can never work again. A team source's message skips a device past its day's
        budget (apps/notifications/budget.py). A SendBatch gives the tokens and keeps what is recorded on the devices.
        Returns whether FCM took it for any device."""
        # models.py: Android pushes stay off until the Firebase service account key is in settings.
        if not settings.FCM_SERVICE_ACCOUNT_INFO:
            return False

        # models.py: most users never register an Android device, so a missing document is not created here.
        if batch:
            tokens = batch.android_tokens(self.user_id)
        else:
            tokens = MUserAndroidTokens.objects(user_id=self.user_id).first()
        if not tokens or not tokens.android_tokens:
            return False

        connection = fcm_connection(user)
        if connection is None:
            return False
        pushes = [
            (token, data)
            for token in tokens.android_tokens
            if not (team_source and not budget.take_destination_push(token, user))
        ]
        outcomes, dead_tokens = self.push_fcm(user, pushes, log_line, connection=connection)
        record_device_sends(
            self.user_id, "fcm", outcomes, dropped=dead_tokens, stamps=batch.stamps if batch else None
        )

        if dead_tokens:
            # models.py: pull only the dead tokens, so a token the app registered while this push was in
            # flight (set_android_token in views.py) is not overwritten.
            MUserAndroidTokens.objects(user_id=self.user_id).update(pull_all__android_tokens=dead_tokens)
        return PUSH_ACCEPTED in outcomes.values()

    @staticmethod
    def push_fcm(user, pushes, log_line, connection=None):
        """Send each (token, data) of pushes as an FCM data message, logging log_line for each, and answer
        ({token: outcome}, [the tokens FCM says can never work again]): PUSH_ACCEPTED, or "refused:<reason>" for a
        message FCM refused or that failed on the way. None when Android pushes are off or their key cannot be read
        (fcm_connection). The story senders and a test notification (apps/notifications/checkups.py) both send
        through here."""
        connection = connection or fcm_connection(user)
        if connection is None:
            return None
        session, send_url = connection

        outcomes = {}
        dead_tokens = []
        for token, data in pushes:
            logging.user(user, log_line)

            message = {
                "token": token,
                "data": data,
                "android": {"priority": "HIGH", "ttl": "172800s"},
            }

            try:
                response = session.post(send_url, json={"message": message}, timeout=FCM_TIMEOUT_SECONDS)
            except (requests.RequestException, google_auth_exceptions.GoogleAuthError) as e:
                # models.py: a timeout, a dropped connection or a failed OAuth token refresh says nothing
                # about the token, so the token is kept for the next story.
                outcomes[token] = "refused:unreachable"
                logging.user(user, "~BMAndroid notification error: ~FR~SB%s - %s" % (token[:50], e))
                continue

            if response.status_code == 200:
                outcomes[token] = PUSH_ACCEPTED
                if settings.DEBUG:
                    logging.user(user, "~BMAndroid token good: ~FB~SB%s" % token[:50])
                continue

            error_code = fcm_error_code(response)
            outcomes[token] = "refused:%s" % str(error_code or response.status_code).lower()
            if (response.status_code, error_code) in FCM_DEAD_TOKEN_ERRORS:
                # models.py: FCM answers UNREGISTERED once the app is uninstalled, and SENDER_ID_MISMATCH for
                # a token that belongs to another Firebase project, so the token is dropped.
                dead_tokens.append(token)
                logging.user(user, "~BMAndroid token unregistered: ~FR~SB%s (%s)" % (token[:50], error_code))
            else:
                logging.user(
                    user,
                    "~BMAndroid notification failed: ~FR~SB%s - %s %s"
                    % (token[:50], response.status_code, error_code),
                )
        return outcomes, dead_tokens

    def send_email(self, story, usersub, classifier_match_desc=None):
        """Email a story to the account. Returns whether it was handed to the mailer."""
        if not self.is_email:
            return False

        # models.py: An account can have no email address (made through Sign in with Apple).
        # Mailing "username <>" raises and fails the whole QueueNotifications task for the feed.
        if not usersub.user.email:
            logging.user(usersub.user, "~BMSkipping Story notification by email: ~FRno email address")
            return False

        if not self.count_email(usersub):
            return False

        feed = usersub.feed
        story_content = self.sanitize_story(story["story_content"])

        params = {
            "story": story,
            "story_content": story_content,
            "feed": feed,
            "feed_title": usersub.user_title or feed.feed_title,
            "favicon_border": feed.favicon_color,
            "favicon_url": self.email_favicon_url(feed),
            "classifier_match_desc": classifier_match_desc,
        }
        from_address = "notifications@newsblur.com"
        to_address = "%s <%s>" % (usersub.user.username, usersub.user.email)
        with account_translation(usersub.user.profile):
            text = render_to_string("mail/email_story_notification.txt", params)
            html = render_to_string("mail/email_story_notification.xhtml", params)
        if feed.is_daily_briefing:
            subject = story["story_title"]
        else:
            subject = "%s: %s" % (usersub.user_title or feed.feed_title, story["story_title"])
        subject = subject.replace("\n", " ")
        msg = EmailMultiAlternatives(
            subject, text, from_email="NewsBlur <%s>" % from_address, to=[to_address]
        )
        msg.attach_alternative(html, "text/html")
        # try:
        msg.send()
        # except BotoServerError as e:
        #     logging.user(usersub.user, '~BMStory notification by email error: ~FR%s' % e)
        #     return
        logging.user(
            usersub.user,
            "~BMStory notification by email: ~FY~SB%s~SN~BM~FY/~SB%s"
            % (story["story_title"][:50], usersub.feed.feed_title[:50]),
        )
        return True

    def count_email(self, usersub):
        """Count one more notification email to usersub's account today, and whether it may still go out under
        settings.MAX_EMAILS_SENT_PER_DAY_PER_USER, the one bound on an account's notification emails, whichever
        setting or team they come from."""
        # Increment the daily email counter for this user
        r = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        emails_sent_date_key = emails_sent_key()
        r.hincrby(emails_sent_date_key, usersub.user_id, 1)
        r.expire(emails_sent_date_key, 60 * 60 * 24)  # Keep for a day
        count = int(r.hget(emails_sent_date_key, usersub.user_id) or 0)
        if count > settings.MAX_EMAILS_SENT_PER_DAY_PER_USER:
            logging.user(
                usersub.user,
                "~BMSent too many email Story notifications by email: ~FR~SB%s~SN~FR emails" % (count),
            )
            return False
        return True

    def email_favicon_url(self, feed):
        # models.py: Use briefing.svg icon for daily briefing feeds (no MFeedIcon data)
        if feed.is_daily_briefing:
            return "https://%s/media/img/icons/nouns/briefing.svg" % (Site.objects.get_current().domain,)
        return feed.favicon_url_fqdn

    def summary_text(self, usersub, count):
        """(title, body) of a summary of count held stories: the site's title as the reader named it, and how many
        new stories, in the language of the account it goes to (apps/notifications/frequency.py)."""
        with account_translation(usersub.user.profile):
            body = npgettext(
                "notification summary", "%(count)d new story", "%(count)d new stories", count
            ) % {"count": count}
        return usersub.user_title or usersub.feed.feed_title, body

    def send_summary_web(self, stories, count, user, usersub, team_source=None):
        """A summary for an open NewsBlur tab, which shows it as it shows a story's notification: the site's title
        over "5 new stories", opening the newest held story of the site when clicked (reader.js push_notification).
        Then the same to each of the account's browsers with a Web Push subscription (apps/notifications/web_push.py):
        {type: "summary", story_feed_id, story_hash, count, title, body, user_id}, story_hash the newest held story's.
        A team source's push skips a browser past its day's budget. Returns whether either handed it over."""
        if not self.is_web:
            return False

        title, body = self.summary_text(usersub, count)
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(user.username, "notification:%s,%s" % (stories[0]["story_hash"], body))
        # models.py: web_push.py imports this module.
        from apps.notifications import web_push

        devices = web_push.subscribed_devices(user)
        if devices:
            web_push.send_to_devices(
                user,
                devices,
                {
                    "type": "summary",
                    "story_feed_id": self.feed_id,
                    "story_hash": stories[0]["story_hash"],
                    "count": count,
                    "title": title,
                    "body": body,
                    "user_id": self.user_id,
                },
                "~BMSummary notification by Web Push: ~FY~SB%s~SN~BM~FY/~SB%s" % (count, title[:50]),
                team_source=team_source,
            )
        return True

    def send_summary_ios(self, stories, count, user, usersub, team_source=None):
        """A summary as an ordinary iOS alert: the site's title over "5 new stories". Opening it opens the site at its
        newest held story. It carries no story category, so it offers no story's actions. Returns whether APNs took it
        for any device."""
        if not self.is_ios:
            return False

        title, body = self.summary_text(usersub, count)
        custom_data = {
            "type": "summary",
            "story_feed_id": self.feed_id,
            "story_hash": stories[0]["story_hash"],
            "count": count,
        }
        if usersub.feed.is_daily_briefing:
            custom_data["is_daily_briefing"] = True
        payload = IOSPayload(
            alert=IOSPayloadAlert(title=title, body=body), custom=custom_data, mutable_content=True
        )
        return self.send_apns(
            user,
            payload,
            "~BMSummary notification by iOS: ~FY~SB%s~SN~BM~FY/~SB%s" % (count, title[:50]),
            team_source=team_source,
        )

    def send_summary_android(self, stories, count, user, team_source=None):
        """A summary as an Android data message of type "summary", with the newest held story's hash. FCM rejects
        data values that are not strings. Returns whether FCM took it for any device."""
        if not self.is_android:
            return False

        return self.send_fcm(
            user,
            {
                "type": "summary",
                "story_feed_id": str(self.feed_id),
                "count": str(count),
                "story_hash": stories[0]["story_hash"],
                "user_id": str(self.user_id),
            },
            "~BMSummary notification by Android: ~FY~SB%s~SN~BM~FY/~SB%s" % (count, self.feed_id),
            team_source=team_source,
        )

    def send_summary_email(self, stories, count, usersub):
        """One email of the held stories, these listed newest first and the rest counted, counted once against the
        day's email limit. Returns whether it was handed to the mailer."""
        if not self.is_email:
            return False

        # models.py: An account can have no email address (made through Sign in with Apple), as in send_email.
        if not usersub.user.email:
            logging.user(usersub.user, "~BMSkipping summary notification by email: ~FRno email address")
            return False

        if not self.count_email(usersub):
            return False

        feed = usersub.feed
        feed_title, headline = self.summary_text(usersub, count)
        more = count - len(stories)
        with account_translation(usersub.user.profile):
            more_line = (
                npgettext(
                    "notification summary email",
                    "And %(count)d more story.",
                    "And %(count)d more stories.",
                    more,
                )
                % {"count": more}
                if more > 0
                else ""
            )
            params = {
                "stories": stories,
                "headline": headline,
                "more_line": more_line,
                "feed": feed,
                "feed_title": feed_title,
                "favicon_border": feed.favicon_color,
                "favicon_url": self.email_favicon_url(feed),
            }
            text = render_to_string("mail/email_story_notification_summary.txt", params)
            html = render_to_string("mail/email_story_notification_summary.xhtml", params)
        subject = ("%s: %s" % (feed_title, headline)).replace("\n", " ")
        from_address = "notifications@newsblur.com"
        to_address = "%s <%s>" % (usersub.user.username, usersub.user.email)
        msg = EmailMultiAlternatives(
            subject, text, from_email="NewsBlur <%s>" % from_address, to=[to_address]
        )
        msg.attach_alternative(html, "text/html")
        msg.send()
        logging.user(
            usersub.user,
            "~BMSummary notification by email: ~FY~SB%s~SN~BM~FY/~SB%s" % (count, feed.feed_title[:50]),
        )
        return True

    def sanitize_story(self, story_content):
        soup = BeautifulSoup(story_content.strip(), features="lxml")
        fqdn = Site.objects.get_current().domain

        # Convert videos in newsletters to images
        for iframe in soup("iframe"):
            url = dict(iframe.attrs).get("src", "")
            youtube_id = self.extract_youtube_id(url)
            if youtube_id:
                a = soup.new_tag("a", href=url)
                img = soup.new_tag(
                    "img",
                    style="display: block; 'background-image': \"url(https://%s/img/reader/youtube_play.png), url(http://img.youtube.com/vi/%s/0.jpg)\""
                    % (fqdn, youtube_id),
                    src="http://img.youtube.com/vi/%s/0.jpg" % youtube_id,
                )
                a.insert(0, img)
                iframe.replaceWith(a)
            else:
                iframe.extract()

        return str(soup)

    def extract_youtube_id(self, url):
        youtube_id = None

        if "youtube.com" in url:
            youtube_parts = urllib.parse.urlparse(url)
            if "/embed/" in youtube_parts.path:
                youtube_id = youtube_parts.path.replace("/embed/", "")

        return youtube_id

    def story_score(self, story, classifiers):
        score = compute_story_score(
            story,
            classifier_titles=classifiers.get("titles", []),
            classifier_authors=classifiers.get("authors", []),
            classifier_tags=classifiers.get("tags", []),
            classifier_texts=classifiers.get("texts", []),
            classifier_feeds=classifiers.get("feeds", []),
            classifier_urls=classifiers.get("urls", []),
        )

        return score


class MUserClassifierNotification(mongo.Document):
    """A user's notification settings for a specific classifier.

    Covers the classic classifiers (title, author, tag, text, url) and the
    Natural Language AI prompt classifiers (prompt = text classifier,
    image_prompt = image classifier), where classifier_value holds the prompt
    text. When a new story matches this classifier, a notification is sent via
    the selected channels. Premium Archive only. Coexists with per-feed
    notifications and deduplicates per story+channel via Redis keys.
    """

    user_id = mongo.IntField()
    classifier_type = mongo.StringField()  # title, author, tag, text, url, prompt, image_prompt
    classifier_value = mongo.StringField(max_length=2048)
    scope = mongo.StringField(default="feed")  # feed, folder, global
    feed_id = mongo.IntField(default=0)  # non-zero for feed-scoped classifiers
    folder_name = mongo.StringField(default="")  # non-empty for folder-scoped
    is_regex = mongo.BooleanField(default=False)  # title, text, url, author only (Pro feature)
    is_email = mongo.BooleanField(default=False)
    is_web = mongo.BooleanField(default=False)
    is_ios = mongo.BooleanField(default=False)
    is_android = mongo.BooleanField(default=False)
    last_notification_date = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "classifier_notifications",
        "indexes": [
            "feed_id",
            "user_id",
            ("user_id", "scope"),
            {
                "fields": [
                    "user_id",
                    "classifier_type",
                    "classifier_value",
                    "is_regex",
                    "scope",
                    "feed_id",
                    "folder_name",
                ],
                "unique": True,
            },
        ],
        "allow_inheritance": False,
    }

    def __str__(self):
        types = []
        if self.is_email:
            types.append("email")
        if self.is_web:
            types.append("web")
        if self.is_ios:
            types.append("ios")
        if self.is_android:
            types.append("android")
        return "User %s: %s/%s (%s/%s) -> %s" % (
            self.user_id,
            self.classifier_type,
            self.classifier_value[:30],
            self.scope,
            self.feed_id or self.folder_name or "global",
            ",".join(types),
        )

    @property
    def notification_types(self):
        types = []
        if self.is_email:
            types.append("email")
        if self.is_web:
            types.append("web")
        if self.is_ios:
            types.append("ios")
        if self.is_android:
            types.append("android")
        return types

    # ------------------------------------------------------------------
    # Lookup helpers
    # ------------------------------------------------------------------

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id, user_id):
        """Move only this reader's feed-scoped alerts, merging identical rules."""
        alerts = cls.objects(user_id=user_id, scope="feed")
        for notification in alerts.filter(feed_id=duplicate_feed_id):
            existing = alerts.filter(
                feed_id=original_feed_id,
                classifier_type=notification.classifier_type,
                classifier_value=notification.classifier_value,
                is_regex=notification.is_regex,
                folder_name=notification.folder_name,
            ).first()
            if existing:
                _merge_notification_delivery(existing, notification)
                existing.save()
                notification.delete()
            else:
                notification.feed_id = original_feed_id
                notification.save()

    @classmethod
    def feed_has_users(cls, feed_id):
        """Check if any classifier notification could fire for stories in this feed.

        models.py: a team's marker on a site it holds for someone with a notification counts as a feed scoped one
        (apps/team/bells.py), so the team's sites they see are sent for with no query added here."""
        # Fast path: feed-scoped notifications with this exact feed_id
        if cls.objects.filter(scope="feed", feed_id=feed_id).limit(1).count():
            return True

        # Slower path: check if any user with folder/global scoped notifications
        # is subscribed to this feed. Since classifier notifications are Archive-only,
        # the count of scoped_user_ids is expected to be very small.
        scoped_user_ids = list(cls.objects.filter(scope__in=["folder", "global"]).distinct("user_id"))
        if not scoped_user_ids:
            return False

        return UserSubscription.objects.filter(feed_id=feed_id, user_id__in=scoped_user_ids).exists()

    @classmethod
    def for_user(cls, user_id):
        """Return all classifier notifications for a user, keyed for frontend consumption."""
        notifications = cls.objects.filter(user_id=user_id)
        result = {}
        for notif in notifications:
            key = "%s:%s:%s:%s:%s:%s" % (
                notif.classifier_type,
                notif.classifier_value,
                "regex" if notif.is_regex else "",
                notif.scope,
                notif.feed_id,
                notif.folder_name,
            )
            result[key] = {
                "classifier_type": notif.classifier_type,
                "classifier_value": notif.classifier_value,
                "is_regex": notif.is_regex,
                "scope": notif.scope,
                "feed_id": notif.feed_id,
                "folder_name": notif.folder_name,
                "notification_types": notif.notification_types,
            }
        return result

    # ------------------------------------------------------------------
    # Dedup helpers (shared between feed and classifier notifications)
    # ------------------------------------------------------------------

    @classmethod
    def mark_story_sent(
        cls, user_id, story_hash, is_email=False, is_web=False, is_ios=False, is_android=False
    ):
        """Mark channels as sent for a story so notification triggers don't re-send."""
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for channel in cls.active_channels(is_email, is_web, is_ios, is_android):
            r.setex(cls.story_sent_key(user_id, story_hash, channel), cls.story_sent_ttl(), 1)

    @classmethod
    def mark_stories_sent_on_channel(cls, user_id, story_hashes, channel):
        """mark_story_sent for many stories on one channel, in one round trip to Redis."""
        pipe = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
        for story_hash in story_hashes:
            pipe.setex(cls.story_sent_key(user_id, story_hash, channel), cls.story_sent_ttl(), 1)
        pipe.execute()

    @classmethod
    def claim_stories_on_channel(cls, user_id, story_hashes, channel):
        """claim_story_channels for many stories on one channel, in one round trip to Redis: the hashes claimed, in
        their order. A story already sent or being sent on the channel is not claimed."""
        pipe = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
        for story_hash in story_hashes:
            pipe.set(
                cls.story_sent_key(user_id, story_hash, channel), "sending", nx=True, ex=cls.story_claim_ttl()
            )
        return [story_hash for story_hash, claimed in zip(story_hashes, pipe.execute()) if claimed]

    @classmethod
    def claim_story_for_people(cls, story_hash, channels_by_user, force=False):
        """claim_story_channels of one story for many accounts, {user_id: [channel]}, in one round trip to Redis:
        {user_id: [the channels claimed]}, in their order. With force every channel is claimed, as claim_story_channels
        claims them."""
        wanted = [
            (user_id, channel) for user_id, channels in channels_by_user.items() for channel in channels
        ]
        if force:
            claimed = [True] * len(wanted)
        else:
            pipe = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
            for user_id, channel in wanted:
                pipe.set(
                    cls.story_sent_key(user_id, story_hash, channel),
                    "sending",
                    nx=True,
                    ex=cls.story_claim_ttl(),
                )
            claimed = pipe.execute() if wanted else []
        claims = {user_id: [] for user_id in channels_by_user}
        for (user_id, channel), is_claimed in zip(wanted, claimed):
            if is_claimed:
                claims[user_id].append(channel)
        return claims

    @classmethod
    def mark_story_sent_for_people(cls, story_hash, channels_by_user):
        """mark_story_sent of one story for many accounts, {user_id: [channel]}, in one round trip to Redis."""
        marks = [(user_id, channel) for user_id, channels in channels_by_user.items() for channel in channels]
        if not marks:
            return
        pipe = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
        for user_id, channel in marks:
            pipe.setex(cls.story_sent_key(user_id, story_hash, channel), cls.story_sent_ttl(), 1)
        pipe.execute()

    @classmethod
    def active_channels(cls, is_email=False, is_web=False, is_ios=False, is_android=False):
        channels = []
        if is_email:
            channels.append("email")
        if is_web:
            channels.append("web")
        if is_ios:
            channels.append("ios")
        if is_android:
            channels.append("android")
        return channels

    @classmethod
    def story_sent_key(cls, user_id, story_hash, channel):
        return "story_notified:%s:%s:%s" % (user_id, story_hash, channel)

    @classmethod
    def story_sent_ttl(cls):
        """How long a story stays marked sent on a channel (mark_story_sent, the one writer of the mark): as long as a
        summary may still be made of it, the longest frequency window and the time a late run may still take it
        (apps/notifications/frequency.py SENT_MARK_SECONDS). The claims (claim_story_channels) and the summaries'
        claims read it."""
        # models.py: frequency.py imports this module.
        from apps.notifications import frequency

        return frequency.SENT_MARK_SECONDS

    @classmethod
    def story_claim_ttl(cls):
        return 60 * 15

    @classmethod
    def release_story_claims(cls, user_id, story_hashes, channel):
        """Release this channel's claims of these stories (claim_story_channels) for a send that did not happen, so a
        later notification of them may still go. A claim already marked sent is left."""
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        r.register_script(RELEASE_CLAIM_SCRIPT)(
            keys=[cls.story_sent_key(user_id, story_hash, channel) for story_hash in story_hashes]
        )

    @classmethod
    def claim_story_channels(
        cls, user_id, story_hash, is_email=False, is_web=False, is_ios=False, is_android=False, force=False
    ):
        """Atomically claim story+channel notifications before sending."""
        channels_to_send = {}
        for channel in cls.active_channels(is_email, is_web, is_ios, is_android):
            channels_to_send[channel] = False

        if force:
            for channel in channels_to_send:
                channels_to_send[channel] = True
            return channels_to_send

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        for channel in channels_to_send:
            key = cls.story_sent_key(user_id, story_hash, channel)
            channels_to_send[channel] = bool(r.set(key, "sending", nx=True, ex=cls.story_claim_ttl()))

        return channels_to_send

    @classmethod
    def check_story_sent(cls, user_id, story_hash, channel):
        """Check if a notification was already sent for this story+channel."""
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        key = cls.story_sent_key(user_id, story_hash, channel)
        return r.exists(key)

    # ------------------------------------------------------------------
    # Classifier matching
    # ------------------------------------------------------------------

    def applies_to_feed(self, story_feed_id, folder_feed_ids=None):
        """Whether this notification's scope covers the given feed.

        Args:
            story_feed_id: The feed_id to test against this notification's scope.
            folder_feed_ids: Dict of {folder_name: set(feed_ids)} for folder scope.
        """
        if self.scope == "feed":
            return self.feed_id == story_feed_id
        if self.scope == "folder":
            if not folder_feed_ids:
                return False
            return story_feed_id in folder_feed_ids.get(self.folder_name, set())
        # scope == "global" always applies
        return True

    def resolve_prompt_classifier(self, account_id=None, folder_id=None):
        """Resolve the focus MClassifierPrompt this prompt notification refers to.

        Prompt notifications store the prompt text in classifier_value. Only
        focus prompts can be notified on (notifying about a story that matches a
        hide prompt is contradictory), so hidden prompts never resolve.
        Returns the matching MClassifierPrompt, or None.

        models.py: account_id and folder_id look it up on another account, under another folder path: the team's
        classifier that a teammate's notification on a team site or team folder names, kept on the account holding
        the team's sites under that account's path for the folder (apps/team/bells.py).
        """
        if self.classifier_type not in ("prompt", "image_prompt"):
            return None

        query = {
            "user_id": account_id or self.user_id,
            "prompt": self.classifier_value,
            "include_images": self.classifier_type == "image_prompt",
            "classifier_type": "focus",
        }
        if self.scope == "feed":
            query["feed_id"] = self.feed_id
            query["folder_id"] = ""
        elif self.scope == "folder":
            query["feed_id"] = 0
            query["folder_id"] = folder_id or self.folder_name
        else:  # global
            query["feed_id"] = 0
            query["folder_id"] = ""

        return MClassifierPrompt.objects(**query).first()

    def matches_story(self, story, story_feed_id, folder_feed_ids=None, prompt_scores=None):
        """Check if this classifier notification matches a story.

        Args:
            story: Story dict with standard fields
            story_feed_id: The feed_id of the story
            folder_feed_ids: Dict of {folder_name: set(feed_ids)} for scope resolution
            prompt_scores: Dict of {notification.pk: {story_hash: ai_score}} with
                cached AI prompt-classifier scores, used to match prompt and
                image_prompt notifications.
        """
        # Check scope applicability
        if not self.applies_to_feed(story_feed_id, folder_feed_ids):
            return False

        # Natural Language AI classifiers match via cached LLM scores rather
        # than text. A focus prompt matches when the AI scored the story a 1.
        if self.classifier_type in ("prompt", "image_prompt"):
            if not prompt_scores:
                return False
            notif_scores = prompt_scores.get(self.pk) or {}
            return notif_scores.get(story.get("story_hash")) == 1

        # Check classifier value match
        if self.is_regex:
            from apps.analyzer.models import safe_regex_match

        if self.classifier_type == "title":
            story_title = story.get("story_title", "")
            if not story_title:
                return False
            if self.is_regex:
                return safe_regex_match(self.classifier_value, story_title)
            return self.classifier_value.lower() in story_title.lower()
        elif self.classifier_type == "author":
            story_authors = story.get("story_authors", "") or ""
            if self.is_regex:
                if not story_authors:
                    return False
                return safe_regex_match(self.classifier_value, story_authors)
            return story_authors == self.classifier_value
        elif self.classifier_type == "tag":
            return self.classifier_value in (story.get("story_tags") or [])
        elif self.classifier_type == "text":
            story_content = story.get("story_content", "")
            original_text = story.get("original_text", "")
            combined = story_content + " " + original_text
            if not combined.strip():
                return False
            if self.is_regex:
                return safe_regex_match(self.classifier_value, combined)
            return self.classifier_value.lower() in combined.lower()
        elif self.classifier_type == "url":
            story_permalink = story.get("story_permalink", "")
            if not story_permalink:
                return False
            if self.is_regex:
                return safe_regex_match(self.classifier_value, story_permalink)
            return self.classifier_value.lower() in story_permalink.lower()
        return False

    # ------------------------------------------------------------------
    # Notification processing
    # ------------------------------------------------------------------

    @classmethod
    def push_classifier_notifications(cls, feed_id, new_stories, force=False):
        """Process classifier notifications for new stories in a feed.

        models.py: a person's notifications on a team site they see ring on the team's subscription, read as theirs,
        and their natural language ones only from the verdicts the fetch cached (apps/team/bells.py). A team's marker
        on the site says a team holds it for someone with a notification; a site without one is sent for as it always
        has been."""
        # models.py: apps/team imports this module.
        from apps.team import bells as team_bells
        from apps.team.notifications import holding_subscription, sending_subscription

        feed = Feed.get_by_id(feed_id)
        if not feed:
            return 0, 0

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        # Get new stories
        latest_story_hashes = r.zrange("zF:%s" % feed.pk, -1 * new_stories, -1)
        mstories = MStory.objects.filter(story_hash__in=latest_story_hashes).order_by("-story_date")
        stories = Feed.format_stories(mstories)
        if not stories:
            return 0, 0

        # Collect applicable classifier notifications for this feed
        # 1. Feed-scoped: direct index lookup
        feed_scoped = list(cls.objects.filter(scope="feed", feed_id=feed_id))
        # models.py: a negative user id is a team's marker (apps/team/bells.py), and no account.
        markers = [notif for notif in feed_scoped if (notif.user_id or 0) < 0]
        if markers:
            feed_scoped = [notif for notif in feed_scoped if (notif.user_id or 0) >= 0]

        # 2. Folder/global-scoped: find users subscribed to this feed who have
        #    folder or global classifier notifications
        subscriber_user_ids = list(
            UserSubscription.objects.filter(feed_id=feed_id).values_list("user_id", flat=True)
        )
        scoped_notifs = []
        if subscriber_user_ids:
            scoped_notifs = list(
                cls.objects.filter(
                    scope__in=["folder", "global"],
                    user_id__in=subscriber_user_ids,
                )
            )

        # 3. models.py: and of those who see the site in a team folder, who hold no subscription to it.
        if markers:
            scoped_notifs += team_bells.seeing_site_bells(feed_id, markers, subscriber_user_ids)

        all_notifs = feed_scoped + scoped_notifs
        if not all_notifs:
            return 0, 0

        # Group by user
        by_user = defaultdict(list)
        for notif in all_notifs:
            by_user[notif.user_id].append(notif)

        logging.debug(
            "   ---> [%-30s] ~FCPushing classifier notifications to ~SB%s users~SN "
            "for ~FB~SB%s stories" % (feed, len(by_user), new_stories)
        )

        total_sent_count = 0

        for user_id, user_notifs in by_user.items():
            try:
                user = User.objects.get(pk=user_id)
            except User.DoesNotExist:
                continue

            # Archive gating
            if not user.profile.is_archive:
                continue

            # Skip inactive users
            months_ago = datetime.datetime.now() - datetime.timedelta(days=90)
            if user.profile.last_seen_on < months_ago:
                continue

            # Resolve folder scope, the team's folders included (apps/reader/folders.py)
            folder_feed_ids = None
            resolved_folders = None
            folder_names = {n.folder_name for n in user_notifs if n.scope == "folder"}
            if folder_names:
                resolved_folders = resolve_folders(user, folder_paths=folder_names)
                if resolved_folders.personal or resolved_folders.team:
                    folder_feed_ids = resolved_folders.flatten_folders()

            # Get usersub for notification formatting
            # models.py: on a site a team holds for someone with a notification, the subscription holding it for each
            # person: the team's for a team site they see, sent on read as theirs (apps/team/notifications.py).
            if markers:
                holding = holding_subscription(user, feed_id)
                if not holding:
                    continue
                usersub = sending_subscription(holding, user)
            else:
                try:
                    usersub = UserSubscription.objects.get(user=user_id, feed=feed_id)
                except UserSubscription.DoesNotExist:
                    continue
                holding = usersub

            # Warm AI prompt-classifier score caches and resolve per-notification
            # scores for any Natural Language (prompt/image_prompt) notifications.
            # Only consider prompt notifications whose scope covers this feed —
            # a folder-scoped notification is collected for every feed the user
            # subscribes to, and warming it elsewhere would run billable AI
            # scoring for feeds it can never notify on.
            prompt_scores = {}
            prompt_notifs = [
                notif
                for notif in user_notifs
                if notif.classifier_type in ("prompt", "image_prompt")
                and notif.applies_to_feed(feed_id, folder_feed_ids)
            ]
            if prompt_notifs and holding.user_id != user_id:
                # models.py: on a team site, only the verdicts the fetch cached are read, and nothing is classified
                # for a notification, so none spends a credit (apps/team/bells.py).
                prompt_scores = team_bells.held_prompt_scores(
                    user,
                    holding,
                    prompt_notifs,
                    feed_id,
                    folder_feed_ids,
                    resolved_folders,
                    [story["story_hash"] for story in stories],
                )
            elif prompt_notifs:
                story_hashes = [story["story_hash"] for story in stories]
                try:
                    # classify_stories is cache-aware: cheap cache reads when the
                    # feed fetch already classified these stories, real AI work
                    # only if that step was skipped or raced ahead of this task.
                    # It skips folder prompts whose folder doesn't hold this feed.
                    MClassifierPrompt.classify_stories(
                        user_id, stories, feed_ids=[feed_id], folder_feed_ids=folder_feed_ids
                    )
                    for notif in prompt_notifs:
                        prompt = notif.resolve_prompt_classifier()
                        if not prompt or not prompt.applies_to_feed(feed_id, folder_feed_ids):
                            continue
                        prompt_scores[notif.pk] = MClassifierPrompt.get_cached_scores(
                            user_id, str(prompt.id), feed_id, story_hashes
                        )
                except Exception:
                    logging.debug(
                        "   ---> [%-30s] ~FRError scoring prompt notifications for user %s" % (feed, user_id)
                    )

            # Track per-classifier send counts: cap at 3 stories per classifier per update
            classifier_send_counts = {notif.pk: 0 for notif in user_notifs}

            for story in stories:
                story["story_content"] = html.unescape(story.get("story_content", ""))

                # Find all matching classifiers for this story (skip classifiers that hit their cap)
                matched = []
                for notif in user_notifs:
                    if classifier_send_counts[notif.pk] >= 3:
                        continue
                    if notif.matches_story(story, feed_id, folder_feed_ids, prompt_scores=prompt_scores):
                        matched.append(notif)

                if not matched:
                    continue

                # Aggregate channels across all matched classifiers
                channels = {
                    "email": any(n.is_email for n in matched),
                    "web": any(n.is_web for n in matched),
                    "ios": any(n.is_ios for n in matched),
                    "android": any(n.is_android for n in matched),
                }

                # models.py: Claim channels before sending so feed and classifier
                # notifications cannot race each other into duplicate emails.
                story_hash = story["story_hash"]
                channels_to_send = cls.claim_story_channels(
                    user_id,
                    story_hash,
                    is_email=channels["email"],
                    is_web=channels["web"],
                    is_ios=channels["ios"],
                    is_android=channels["android"],
                    force=force,
                )

                if not any(channels_to_send.values()):
                    continue

                # Build match description for notification body
                match_parts = []
                for notif in matched:
                    label = CLASSIFIER_MATCH_LABELS.get(notif.classifier_type, notif.classifier_type)
                    if notif.classifier_type in ("prompt", "image_prompt"):
                        value = truncate_chars(notif.classifier_value, 80)
                    else:
                        value = notif.classifier_value
                    match_parts.append(format_lazy("{}: {}", label, value))
                # Lazy, so send_email's template writes the labels in the recipient's language.
                match_desc = format_lazy(", ".join(["{}"] * len(match_parts)), *match_parts)

                logging.user(
                    user,
                    "~FCSending classifier notification: %s/%s (matched: %s)"
                    % (story["story_title"][:40], story_hash, str(match_desc)[:60]),
                )

                # Send notifications using a temporary MUserFeedNotification-like sender
                # We create a transient instance to reuse the send_* methods
                sender = MUserFeedNotification(
                    user_id=user_id,
                    feed_id=feed_id,
                    is_email=channels_to_send.get("email", False),
                    is_web=channels_to_send.get("web", False),
                    is_ios=channels_to_send.get("ios", False),
                    is_android=channels_to_send.get("android", False),
                )
                sender.send_web(story, user, usersub)
                sender.send_ios(story, user, usersub)
                sender.send_android(story, user)
                sender.send_email(story, usersub, classifier_match_desc=match_desc)

                cls.mark_story_sent(
                    user_id,
                    story_hash,
                    is_email=channels_to_send.get("email", False),
                    is_web=channels_to_send.get("web", False),
                    is_ios=channels_to_send.get("ios", False),
                    is_android=channels_to_send.get("android", False),
                )
                total_sent_count += 1
                for notif in matched:
                    classifier_send_counts[notif.pk] += 1

                # Update last_notification_date on matched notifications
                for notif in matched:
                    if story["story_date"] > notif.last_notification_date:
                        notif.last_notification_date = story["story_date"]
                        notif.save()

        return total_sent_count, len(by_user)
