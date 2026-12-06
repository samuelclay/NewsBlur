"""Test notifications and their acknowledgements: POST /notifications/test, POST /notifications/test_ack and GET
/notifications/test/<test_id> (views.py), kept as MNotificationTest (models.py).

A test (send_test) goes to every device a person reported (MNotificationDevice, apps/notifications/devices.py) and to
their email:
- Each device with a push destination gets one push that names it (device_id) and carries an `ack` of its own. A native
  push goes to that device's token through the story senders' APNs and FCM code (models.py push_apns, push_fcm); a
  browser's goes through web_push.send. A device with none is recorded "skipped:no_push", and an account with no
  device at all still gets the email.
- The email goes at most once an hour to a person (EMAIL_SECONDS) and is not counted against the day's notification
  emails. It cannot be acknowledged: it reads "accepted" once handed to the mailer, "skipped:no_address" or
  "skipped:limit".
- An `ack` is Django's signing of the test and the device with a salt of its own (ACK_SALT), good for the TEST_SECONDS
  the test lives. It is the only proof an acknowledgement needs, since the iOS extension that sends it has no login.
  An ack of one device or test acknowledges no other, and a second acknowledgement changes nothing.
- A person starts at most one test a minute (START_SECONDS).

Every date is UTC and answered as a device's reported_date is (DATE_FORMAT).

Redis (REDIS_STORY_HASH_POOL, beside the other notification keys): notify_test_started:<user id> for START_SECONDS, and
notify_test_email:<user id> for EMAIL_SECONDS."""

import datetime

import redis
from bson import ObjectId
from bson.errors import InvalidId
from django.conf import settings
from django.contrib.auth.models import User
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.translation import pgettext
from pyapns_client import IOSPayload, IOSPayloadAlert

from apps.notifications import web_push
from apps.notifications.models import (
    PUSH_ACCEPTED,
    MNotificationDevice,
    MNotificationTest,
    MUserFeedNotification,
    MUserNotificationTokens,
)
from utils import log as logging
from utils.languages import account_translation

# checkups.py: how long a test and the acks of its pushes last, as the TTL index on MNotificationTest does.
TEST_SECONDS = 7 * 24 * 60 * 60
# checkups.py: one test a minute for each person who starts them.
START_SECONDS = 60
# checkups.py: one test email an hour for each person, outside the day's notification email limit.
EMAIL_SECONDS = 60 * 60
ACK_SALT = "apps.notifications.checkups.test_ack"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# checkups.py: the refusals of the endpoints.
UNKNOWN_TEST = "unknown_test"
BAD_ACK = "bad_ack"
EXPIRED = "expired"
TOO_SOON = "too_soon"

SENDING = "sending"
ACCEPTED = PUSH_ACCEPTED
NO_PUSH = "skipped:no_push"
PUSH_UNAVAILABLE = "skipped:push_unavailable"
NO_ADDRESS = "skipped:no_address"
EMAIL_LIMIT = "skipped:limit"


def take_test_start(user):
    """Whether `user` may start a test now, counting this one: at most one each START_SECONDS."""
    return bool(_redis().set("notify_test_started:%s" % user.pk, 1, nx=True, ex=START_SECONDS))


def send_test(recipient, sent_by, team=None):
    """Make a test notification from sent_by to recipient, for team when one sends it (step 11), and queue its sending
    (tasks.py SendTestNotification). Returns its test_id."""
    # checkups.py: tasks.py imports this module when its task runs.
    from apps.notifications.tasks import SendTestNotification

    test = MNotificationTest(
        sent_by=sent_by.pk,
        recipient=recipient.pk,
        team_id=team.pk if team else None,
        created_date=datetime.datetime.utcnow(),
        deliveries=[],
    )
    test.save()
    SendTestNotification.delay(str(test.id))
    return str(test.id)


def deliver_test(test_id):
    """SendTestNotification: send a test to each of its recipient's devices and their email, once however often it
    runs, recording each delivery before it is sent and its outcome after, so an acknowledgement that comes back at
    once finds its delivery."""
    collection = MNotificationTest._get_collection()
    test_oid = _object_id(test_id)
    if test_oid is None:
        return
    test = collection.find_one_and_update(
        {"_id": test_oid, "delivery_started": {"$exists": False}},
        {"$set": {"delivery_started": datetime.datetime.utcnow()}},
    )
    if not test:
        return
    recipient = User.objects.select_related("profile").filter(pk=test["recipient"]).first()
    if not recipient:
        return
    sender = recipient if test["sent_by"] == recipient.pk else User.objects.filter(pk=test["sent_by"]).first()
    devices = list(MNotificationDevice._get_collection().find({"user_id": recipient.pk}).sort("device_id", 1))

    deliveries = [
        {
            "device_id": device["device_id"],
            "name": device.get("name"),
            "platform": device.get("platform"),
            "channel": "push",
            "outcome": SENDING if _has_push(device) else NO_PUSH,
            "sent_date": None,
            "acked_date": None,
            "shown": None,
        }
        for device in devices
    ]
    deliveries.append(
        {
            "device_id": None,
            "name": None,
            "platform": None,
            "channel": "email",
            "outcome": SENDING,
            "sent_date": None,
            "acked_date": None,
            "shown": None,
        }
    )
    collection.update_one({"_id": test_oid}, {"$set": {"deliveries": deliveries}})

    title, body, email_line = test_words(recipient, sender)
    for device in devices:
        if _has_push(device):
            outcome = _push(test_id, device, recipient, title, body)
            _record(test_oid, {"deliveries.device_id": device["device_id"]}, outcome)
    _record(test_oid, {"deliveries.channel": "email"}, _email(recipient, email_line))
    logging.user(recipient, "~FCSent a test notification to ~SB%s~SN devices and email" % len(devices))


def test_words(recipient, sender):
    """(the push's title, its body, the email's line) in the recipient's language, naming the sender when it is
    someone else."""
    with account_translation(recipient.profile):
        title = pgettext("notification test", "Test notification")
        if sender is not None and sender.pk != recipient.pk:
            name = {"name": sender.username}
            body = (
                pgettext(
                    "notification test",
                    "Sent by %(name)s. If you can read this, notifications reach this device.",
                )
                % name
            )
            email_line = (
                pgettext(
                    "notification test email",
                    "Sent by %(name)s. If you can read this, notification emails reach this address.",
                )
                % name
            )
        else:
            body = pgettext("notification test", "If you can read this, notifications reach this device.")
            email_line = pgettext(
                "notification test email", "If you can read this, notification emails reach this address."
            )
    return title, body, email_line


def make_ack(test_id, device_id):
    """The `ack` a test's push to a device carries."""
    return signing.dumps("%s:%s" % (test_id, device_id), salt=ACK_SALT)


def acknowledge(test_id, device_id, ack, shown):
    """Record a device's acknowledgement of a test's push: acked_date and shown on its delivery, the first time only,
    and last_ack_date on the device while it is still the recipient's. Returns a refusal, or None, also for an
    acknowledgement that changed nothing."""
    try:
        signed = signing.loads(ack or "", salt=ACK_SALT, max_age=TEST_SECONDS)
    except signing.SignatureExpired:
        return EXPIRED
    except signing.BadSignature:
        return BAD_ACK
    if signed != "%s:%s" % (test_id, device_id):
        return BAD_ACK
    test_oid = _object_id(test_id)
    collection = MNotificationTest._get_collection()
    test = collection.find_one({"_id": test_oid}, {"recipient": 1}) if test_oid else None
    if not test:
        return UNKNOWN_TEST
    acked_date = datetime.datetime.utcnow()
    acked = collection.update_one(
        {
            "_id": test_oid,
            "deliveries": {"$elemMatch": {"device_id": device_id, "channel": "push", "acked_date": None}},
        },
        {"$set": {"deliveries.$.acked_date": acked_date, "deliveries.$.shown": shown}},
    )
    if acked.modified_count:
        MNotificationDevice._get_collection().update_one(
            {"device_id": device_id, "user_id": test["recipient"]}, {"$set": {"last_ack_date": acked_date}}
        )
    return None


def test_status(user, test_id):
    """The test as its sender or its recipient may read it, or None for anyone else and for a test that does not
    exist, alike."""
    test_oid = _object_id(test_id)
    test = MNotificationTest._get_collection().find_one({"_id": test_oid}) if test_oid else None
    if not test or user.pk not in (test.get("sent_by"), test.get("recipient")):
        return None
    return {
        "test_id": str(test["_id"]),
        "created_date": _date(test.get("created_date")),
        "deliveries": [
            {
                "device_id": delivery.get("device_id"),
                "name": delivery.get("name"),
                "platform": delivery.get("platform"),
                "channel": delivery.get("channel"),
                "outcome": delivery.get("outcome"),
                "sent_date": _date(delivery.get("sent_date")),
                "acked_date": _date(delivery.get("acked_date")),
                "shown": delivery.get("shown"),
            }
            for delivery in test.get("deliveries") or []
        ],
    }


def _has_push(device):
    return device.get("push_kind") in ("apns", "fcm", "web") and bool(device.get("push_token"))


def _push(test_id, device, recipient, title, body):
    """One test push to one device, naming it and carrying its own ack. Returns the outcome."""
    device_id = device["device_id"]
    token = device["push_token"]
    fields = {"type": "test", "test_id": test_id, "device_id": device_id, "ack": make_ack(test_id, device_id)}
    log_line = "~BMTest notification to ~SB%s~SN (%s)" % (device_id, device.get("platform"))
    if device["push_kind"] == "apns":
        tokens = MUserNotificationTokens.objects(user_id=recipient.pk).first()
        payload = IOSPayload(
            alert=IOSPayloadAlert(title=title, body=body), custom=fields, mutable_content=True
        )
        outcomes = MUserFeedNotification.push_apns(
            recipient, [(token, payload)], log_line, use_sandbox=bool(tokens and tokens.use_sandbox)
        )
        return outcomes[token]
    if device["push_kind"] == "fcm":
        # checkups.py: FCM takes only string values, and every Android message names its account.
        data = dict(fields, user_id=str(recipient.pk), title=title, body=body)
        sent = MUserFeedNotification.push_fcm(recipient, [(token, data)], log_line)
        if sent is None:
            return PUSH_UNAVAILABLE
        return sent[0][token]
    return web_push.send(device, dict(fields, title=title, body=body))


def _email(recipient, line):
    """The test email, at most once an hour and outside the day's notification email limit. Returns the outcome."""
    if not recipient.email:
        return NO_ADDRESS
    if not _redis().set("notify_test_email:%s" % recipient.pk, 1, nx=True, ex=EMAIL_SECONDS):
        return EMAIL_LIMIT
    with account_translation(recipient.profile):
        subject = pgettext("notification test email", "Test notification from NewsBlur")
        params = {"line": line}
        text = render_to_string("mail/email_notification_test.txt", params)
        html = render_to_string("mail/email_notification_test.xhtml", params)
    message = EmailMultiAlternatives(
        subject,
        text,
        from_email="NewsBlur <notifications@newsblur.com>",
        to=["%s <%s>" % (recipient.username, recipient.email)],
    )
    message.attach_alternative(html, "text/html")
    message.send()
    return ACCEPTED


def _record(test_oid, which, outcome):
    """Set a delivery's outcome and when it went, leaving any acknowledgement it already has."""
    MNotificationTest._get_collection().update_one(
        dict(which, _id=test_oid),
        {"$set": {"deliveries.$.outcome": outcome, "deliveries.$.sent_date": datetime.datetime.utcnow()}},
    )


def _object_id(test_id):
    try:
        return ObjectId(test_id)
    except (InvalidId, TypeError):
        return None


def _date(value):
    return value.strftime(DATE_FORMAT) if value else None


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
