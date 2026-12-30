"""Test notifications and their acknowledgements, and notification health: POST /notifications/test, POST
/notifications/test_ack, GET /notifications/test/<test_id> and GET /notifications/health (views.py), a test kept as
MNotificationTest (models.py).

A test (send_test) goes to every device a person reported (MNotificationDevice, apps/notifications/devices.py) and to
their email:
- Each device with a push destination gets one push that names it (device_id) and carries an `ack` of its own and the
  absolute address to post it to (ack_url). A native push goes to that device's token through the story senders' APNs
  and FCM code (models.py push_apns, push_fcm); a browser's goes through web_push.send. A device with none is recorded
  "skipped:no_push", and an account with no device at all still gets the email.
- Each delivery is tried on its own (deliver_test): a failure while trying one is recorded on it as "refused:error" and
  the others are still tried, and a task that runs again tries only the deliveries never claimed.
- The email goes at most once an hour to a person (EMAIL_SECONDS) and is not counted against the day's notification
  emails. It reads "accepted" once handed to the mailer, "skipped:no_address" or "skipped:limit". It carries a link
  to a page whose "I got it" button records on its delivery that it arrived (confirm_email), only when pressed, so a
  mail scanner that follows the link confirms nothing. That changes nobody's health: the email channel reads as it
  did.
- An `ack` is Django's signing of the test and the device with a salt of its own (ACK_SALT), good for the TEST_SECONDS
  the test lives. It is the only proof an acknowledgement needs, since the iOS extension that sends it has no login.
  An ack of one device or test acknowledges no other, and a second acknowledgement changes nothing. The email's link
  is signed the same way with a salt of its own (EMAIL_ACK_SALT).
- A person starts at most one test every 5 minutes (START_SECONDS), their own test or a team's test to teammates
  (apps/team/notify_test_send.py) alike: one clock for both.
- A team's test names its TeamNotificationTest row on each recipient's test (team_test_id), so the sender's results
  read every recipient's test in one query (team_test_tests), and an acknowledgement of it tells the sender's open
  pages to read them again (team:test:<row id> on the sender's own channel, which node/unread_counts.js gives their
  pages as user:update).

Health (notification_health, notification_health_many) reads the devices' reports, what the senders recorded on them
(models.py record_device_sends), their test acknowledgements and the email counters.

Every date is UTC and answered as a device's reported_date is (DATE_FORMAT).

Redis (REDIS_STORY_HASH_POOL, beside the other notification keys): notify_test_started:<user id> for START_SECONDS, and
notify_test_email:<user id> for EMAIL_SECONDS."""

import datetime
from collections import defaultdict

import redis
from bson import ObjectId
from bson.errors import InvalidId
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core import signing
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.translation import pgettext
from pyapns_client import IOSPayload, IOSPayloadAlert
from sentry_sdk import capture_exception

from apps.notifications import models as notification_models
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
# checkups.py: one test every 5 minutes for each person who starts them, of their own or to teammates.
START_SECONDS = 5 * 60
# checkups.py: one test email an hour for each person, outside the day's notification email limit.
EMAIL_SECONDS = 60 * 60
ACK_SALT = "apps.notifications.checkups.test_ack"
EMAIL_ACK_SALT = "apps.notifications.checkups.test_email_ack"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# checkups.py: the Redis keys of a person's last test started and last test email, by user id.
START_KEY = "notify_test_started:%s"
EMAIL_KEY = "notify_test_email:%s"

# checkups.py: health (notification_health). A push channel is ok when a send was accepted or a test acknowledged
# within HEALTHY_DAYS; a device report older than STALE_REPORT_DAYS is read as unknown; an account not seen in
# NOT_SEEN_DAYS is sent nothing.
HEALTHY_DAYS = 7
STALE_REPORT_DAYS = 14
NOT_SEEN_DAYS = 90
OK = "ok"
WARNING = "warning"
PROBLEM = "problem"
SEVERITY = {OK: 0, WARNING: 1, PROBLEM: 2}
CHANNEL_PLATFORMS = (("ios", ("ios", "mac")), ("android", ("android",)), ("web", ("web",)))

# checkups.py: the refusals of the endpoints.
UNKNOWN_TEST = "unknown_test"
BAD_ACK = "bad_ack"
EXPIRED = "expired"
TOO_SOON = "too_soon"

PENDING = "pending"
SENDING = "sending"
ACCEPTED = PUSH_ACCEPTED
TRIED_AND_FAILED = "refused:error"
NO_PUSH = "skipped:no_push"
PUSH_UNAVAILABLE = "skipped:push_unavailable"
NO_ADDRESS = "skipped:no_address"
EMAIL_LIMIT = "skipped:limit"


def take_test_start(user):
    """Whether `user` may start a test now, counting this one: at most one each START_SECONDS."""
    return bool(_redis().set(START_KEY % user.pk, 1, nx=True, ex=START_SECONDS))


def test_start_wait(user):
    """How many seconds are left before `user` may start another test, 0 when they may now."""
    return max(_redis().ttl(START_KEY % user.pk), 0)


def send_test(recipient, sent_by, team=None, team_test_id=None):
    """Make a test notification from sent_by to recipient, for team when one sends it, and queue its sending
    (tasks.py SendTestNotification). Returns its test_id. A team's test (apps/team/notify_test_send.py) gives its
    TeamNotificationTest row's id, kept on the test with the sender's username, the channel an acknowledgement tells
    (acknowledge); a person's own test keeps neither."""
    # checkups.py: tasks.py imports this module when its task runs.
    from apps.notifications.tasks import SendTestNotification

    test = MNotificationTest(
        sent_by=sent_by.pk,
        recipient=recipient.pk,
        team_id=team.pk if team else None,
        created_date=datetime.datetime.utcnow(),
        deliveries=[],
    )
    if team_test_id:
        test.team_test_id = team_test_id
        test.sender_username = sent_by.username
    test.save()
    SendTestNotification.delay(str(test.id))
    return str(test.id)


def deliver_test(test_id):
    """SendTestNotification: send a test to each of its recipient's devices and their email. The deliveries are
    written once, all `pending`, before any is tried, so an acknowledgement that comes back at once finds its
    delivery. Each is then claimed on its own just before it is tried (`sending`), and a failure while trying it is
    recorded on it as `refused:error` while the others are still tried. A task that runs again, after one that died,
    tries the deliveries never claimed and repeats none."""
    collection = MNotificationTest._get_collection()
    test_oid = _object_id(test_id)
    if test_oid is None:
        return
    test = collection.find_one({"_id": test_oid})
    if not test:
        return
    recipient = User.objects.select_related("profile").filter(pk=test["recipient"]).first()
    if not recipient:
        return
    sender = recipient if test["sent_by"] == recipient.pk else User.objects.filter(pk=test["sent_by"]).first()
    devices = {
        device["device_id"]: device
        for device in MNotificationDevice._get_collection()
        .find({"user_id": recipient.pk})
        .sort("device_id", 1)
    }
    if not test.get("delivery_started"):
        collection.update_one(
            {"_id": test_oid, "delivery_started": {"$exists": False}},
            {
                "$set": {
                    "delivery_started": datetime.datetime.utcnow(),
                    "deliveries": _deliveries(devices.values()),
                }
            },
        )
        test = collection.find_one({"_id": test_oid})

    title, body, email_line = test_words(recipient, sender)
    tried = 0
    for delivery in test.get("deliveries") or []:
        if delivery.get("outcome") != PENDING:
            continue
        which = (
            {"device_id": delivery["device_id"], "channel": "push"}
            if delivery["channel"] == "push"
            else {"channel": "email"}
        )
        claimed = collection.update_one(
            {"_id": test_oid, "deliveries": {"$elemMatch": dict(which, outcome=PENDING)}},
            {"$set": {"deliveries.$.outcome": SENDING}},
        )
        if not claimed.modified_count:
            continue
        try:
            if delivery["channel"] == "email":
                outcome = _email(recipient, email_line, test_id)
            elif delivery["device_id"] in devices and _has_push(devices[delivery["device_id"]]):
                outcome = _push(test_id, devices[delivery["device_id"]], recipient, title, body)
            else:
                outcome = NO_PUSH
        except Exception as e:
            # checkups.py: the log names the test, the delivery and the failure's class only, since a mail or push
            # library may put an address or a token in its message; the error monitor gets the failure itself.
            logging.error(
                " ***> ~FRTest notification %s failed on %s: %s"
                % (
                    test_id,
                    " ".join(filter(None, (which["channel"], which.get("device_id")))),
                    type(e).__name__,
                )
            )
            capture_exception(e)
            outcome = TRIED_AND_FAILED
        _record(test_oid, which, outcome)
        tried += 1
    logging.user(recipient, "~FCSent a test notification: ~SB%s~SN deliveries tried" % tried)


def _deliveries(devices):
    """The deliveries of a test to these devices and the email, none tried yet: a device without a push destination
    is skipped at once."""
    deliveries = [
        {
            "device_id": device["device_id"],
            "name": device.get("name"),
            "platform": device.get("platform"),
            "channel": "push",
            "outcome": PENDING if _has_push(device) else NO_PUSH,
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
            "outcome": PENDING,
            "sent_date": None,
            "acked_date": None,
            "shown": None,
        }
    )
    return deliveries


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


def ack_url():
    """The absolute address of this server's POST /notifications/test_ack, which every test push carries, built from
    the site's own domain as the notification emails build their links: the iOS extension shares no setting with the
    app, so it cannot know which server sent a push."""
    return "https://%s/notifications/test_ack" % Site.objects.get_current().domain


def acknowledge(test_id, device_id, ack, shown):
    """Record a device's acknowledgement of a test's push: acked_date and shown on its delivery, the first time only,
    and, when the push was shown, last_ack_date on the device while it is still the recipient's, since health reads
    that date as proof notifications appear there. Returns a refusal, or None, also for an acknowledgement that
    changed nothing."""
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
    test = (
        collection.find_one({"_id": test_oid}, {"recipient": 1, "team_test_id": 1, "sender_username": 1})
        if test_oid
        else None
    )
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
    if acked.modified_count and shown:
        MNotificationDevice._get_collection().update_one(
            {"device_id": device_id, "user_id": test["recipient"]}, {"$set": {"last_ack_date": acked_date}}
        )
    if acked.modified_count:
        _tell_sender(test)
    return None


def confirm_email(token, record):
    """The email's "I got it" link (email_confirm_url): whether its token is good, and, when `record` (the button was
    pressed), acked_date on the test's email delivery, the first time only, telling a team test's sender. Nothing
    else changes: the email channel's health reads as it did. Returns a refusal, or None."""
    try:
        test_id = signing.loads(token or "", salt=EMAIL_ACK_SALT, max_age=TEST_SECONDS)
    except signing.SignatureExpired:
        return EXPIRED
    except signing.BadSignature:
        return BAD_ACK
    test_oid = _object_id(test_id)
    collection = MNotificationTest._get_collection()
    test = (
        collection.find_one({"_id": test_oid}, {"team_test_id": 1, "sender_username": 1})
        if test_oid
        else None
    )
    if not test:
        return UNKNOWN_TEST
    if not record:
        return None
    confirmed = collection.update_one(
        {"_id": test_oid, "deliveries": {"$elemMatch": {"channel": "email", "acked_date": None}}},
        {"$set": {"deliveries.$.acked_date": datetime.datetime.utcnow(), "deliveries.$.shown": True}},
    )
    if confirmed.modified_count:
        _tell_sender(test)
    return None


def email_confirm_url(test_id):
    """The absolute address of the page a test email's "I got it" link opens (views.py test_email_received), built
    from the site's own domain as ack_url is."""
    token = signing.dumps(str(test_id), salt=EMAIL_ACK_SALT)
    return "https://%s/notifications/test_email/%s" % (Site.objects.get_current().domain, token)


def _tell_sender(test):
    """Tell a team test's sender that one of its deliveries was acknowledged, so their open pages read its results
    again (GET /team/notifications/test). A person's own test carries no sender_username and tells nobody."""
    if test.get("team_test_id") and test.get("sender_username"):
        redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(
            test["sender_username"], "team:test:%s" % test["team_test_id"]
        )


def team_test_tests(team_test_id, recipient_ids):
    """Every recipient's test of one team test (apps/team/notify_test_send.py), by recipient id, in one query."""
    if not recipient_ids:
        return {}
    tests = MNotificationTest._get_collection().find(
        {"recipient": {"$in": list(recipient_ids)}, "team_test_id": team_test_id}
    )
    return {test["recipient"]: test for test in tests}


def test_status(user, test_id):
    """The test as its sender or its recipient may read it, or None for anyone else and for a test that does not
    exist, alike. A test a teammate sent through the team is answered to its recipient alone."""
    test_oid = _object_id(test_id)
    test = MNotificationTest._get_collection().find_one({"_id": test_oid}) if test_oid else None
    if not test or user.pk not in (test.get("sent_by"), test.get("recipient")):
        return None
    # checkups.py: a test a teammate sent is read here by its recipient alone. Its sender reads it with the team's
    # (apps/team/notify_test_send.py team_test_results), which names devices only to the team's owner and managers.
    if test.get("team_test_id") and user.pk != test.get("recipient"):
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


def notification_health(user):
    """How notifications reach this person, as the checkup shows it: {"channels": {channel: {state, reason, as_of}},
    "devices": [each reported device with its own state]}, for the channels ios (iOS and macOS), android, web and email.

    A push channel is decided by its best device, so one working phone makes it ok. A device is:
    - a problem, in this order: permission_denied, app_off (Android's own switch), push_unregistered (its last send
      was refused as gone and nothing was accepted since), push_unavailable (no push destination, an F-Droid build or a
      browser with no subscription);
    - ok when a send to it was accepted, or it acknowledged a test, within HEALTHY_DAYS;
    - otherwise a warning: permission_not_asked, or nothing_delivered_yet.
    A device whose report is older than STALE_REPORT_DAYS is read as unknown: a problem if its token is gone, ok if
    something reached it within HEALTHY_DAYS, and otherwise the warning not_reported_since. A channel with no device
    is the problem no_device. Email is a problem with no_email_address, or with email_limit_reached at the person's own
    day's limit, the one bound on their notification emails, and ok otherwise. An account not seen in NOT_SEEN_DAYS is
    the problem not_seen_90_days on every channel. `as_of` is the date the state rests on, in UTC. No token or key is
    ever in it."""
    return notification_health_many([user])[user.pk]


def notification_health_many(users):
    """notification_health of each of these people, by user id, at the cost of one: one read of all their devices
    and one of all their email counts, however many they are. Each person's profile is read from their user, so a
    caller asking for many selects it with them (apps/team/notify_checkup.py)."""
    now = datetime.datetime.utcnow()
    rows_of = defaultdict(list)
    if users:
        devices = (
            MNotificationDevice._get_collection()
            .find({"user_id": {"$in": [user.pk for user in users]}})
            .sort("device_id", 1)
        )
        for device in devices:
            rows_of[device["user_id"]].append(_device_health(device, now))
    emails = _email_health_many(users)
    healths = {}
    for user in users:
        rows = rows_of[user.pk]
        channels = {
            channel: _channel_health([row for row in rows if row["platform"] in platforms])
            for channel, platforms in CHANNEL_PLATFORMS
        }
        channels["email"] = emails[user.pk]
        last_seen = user.profile.last_seen_on
        if not last_seen or last_seen < datetime.datetime.now() - datetime.timedelta(days=NOT_SEEN_DAYS):
            for channel in channels:
                channels[channel] = {
                    "state": PROBLEM,
                    "reason": "not_seen_90_days",
                    "as_of": _date(last_seen),
                }
        healths[user.pk] = {"channels": channels, "devices": [_shown(row) for row in rows]}
    return healths


def best_channel(*channels):
    """The better of several channels' health as notification_health answers them (the iOS and Android channels make
    a person's phone): the least severe, then one not read as unknown, then the newest."""
    return min(
        channels,
        key=lambda channel: (
            SEVERITY[channel["state"]],
            channel["reason"] == "not_reported_since",
            # checkups.py: a channel's as_of is written in DATE_FORMAT; one without a date sorts last.
            -(
                datetime.datetime.strptime(channel["as_of"], DATE_FORMAT).timestamp()
                if channel["as_of"]
                else float("-inf")
            ),
        ),
    )


def _device_health(device, now):
    """One device as the checkup shows it, with its state, reason and as_of, and the dates kept for choosing the best
    device of a channel."""
    reported, sent, acked = (
        device.get("reported_date"),
        device.get("last_sent_date"),
        device.get("last_ack_date"),
    )
    failure = device.get("last_failure") or {}
    reached = max(date for date in (sent, acked) if date) if (sent or acked) else None
    delivered = bool(reached and reached >= now - datetime.timedelta(days=HEALTHY_DAYS))
    unregistered = failure.get("reason") == "unregistered" and (
        not sent or bool(failure.get("date") and sent < failure["date"])
    )
    stale = not reported or reported < now - datetime.timedelta(days=STALE_REPORT_DAYS)
    if stale:
        if unregistered:
            state = (PROBLEM, "push_unregistered", failure.get("date"))
        elif delivered:
            state = (OK, None, reached)
        else:
            state = (WARNING, "not_reported_since", reported)
    elif device.get("permission") == "denied":
        state = (PROBLEM, "permission_denied", reported)
    elif device.get("app_on") is False:
        state = (PROBLEM, "app_off", reported)
    elif unregistered:
        state = (PROBLEM, "push_unregistered", failure.get("date"))
    elif not _has_push(device):
        state = (PROBLEM, "push_unavailable", reported)
    elif delivered:
        state = (OK, None, reached)
    elif device.get("permission") == "not_asked":
        state = (WARNING, "permission_not_asked", reported)
    else:
        state = (WARNING, "nothing_delivered_yet", reported)
    return {
        "device_id": device["device_id"],
        "platform": device.get("platform"),
        "name": device.get("name"),
        "permission": device.get("permission"),
        "app_on": device.get("app_on"),
        "push_kind": device.get("push_kind"),
        "reported_date": reported,
        "last_sent_date": sent,
        "last_failure": {"date": failure.get("date"), "reason": failure.get("reason")} if failure else None,
        "last_ack_date": acked,
        "state": state[0],
        "reason": state[1],
        "as_of": state[2],
    }


def _channel_health(rows):
    """A push channel's state: its best device's, a device in a fresh report before one read as unknown, and the newest
    of equals. no_device when it has none."""
    if not rows:
        return {"state": PROBLEM, "reason": "no_device", "as_of": None}
    best = min(
        rows,
        key=lambda row: (
            SEVERITY[row["state"]],
            row["reason"] == "not_reported_since",
            -(row["as_of"] or datetime.datetime.min).timestamp(),
        ),
    )
    return {"state": best["state"], "reason": best["reason"], "as_of": _date(best["as_of"])}


def _email_health_many(users):
    """Each person's email channel, by user id: a problem with no address or at the person's own day's limit, or ok.
    The counts of everyone with an address are read in one round trip."""
    with_address = [user for user in users if user.email]
    counts = {}
    if with_address:
        statistics = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
        sent = statistics.hmget(notification_models.emails_sent_key(), [user.pk for user in with_address])
        counts = {user.pk: int(count or 0) for user, count in zip(with_address, sent)}
    healths = {}
    for user in users:
        if not user.email:
            healths[user.pk] = {"state": PROBLEM, "reason": "no_email_address", "as_of": None}
        elif counts[user.pk] >= settings.MAX_EMAILS_SENT_PER_DAY_PER_USER:
            healths[user.pk] = {"state": PROBLEM, "reason": "email_limit_reached", "as_of": None}
        else:
            healths[user.pk] = {"state": OK, "reason": None, "as_of": None}
    return healths


def _shown(row):
    """A device row with its dates written as answers write them."""
    shown = dict(row)
    for field in ("reported_date", "last_sent_date", "last_ack_date", "as_of"):
        shown[field] = _date(shown[field])
    if shown["last_failure"]:
        shown["last_failure"] = dict(shown["last_failure"], date=_date(shown["last_failure"]["date"]))
    return shown


def _has_push(device):
    return device.get("push_kind") in ("apns", "fcm", "web") and bool(device.get("push_token"))


def _push(test_id, device, recipient, title, body):
    """One test push to one device, naming it and carrying its own ack. Returns the outcome."""
    device_id = device["device_id"]
    token = device["push_token"]
    fields = {
        "type": "test",
        "test_id": test_id,
        "device_id": device_id,
        "ack": make_ack(test_id, device_id),
        "ack_url": ack_url(),
    }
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


def _email(recipient, line, test_id):
    """The test email, at most once an hour and outside the day's notification email limit, with its "I got it"
    link. Returns the outcome."""
    if not recipient.email:
        return NO_ADDRESS
    if not _redis().set(EMAIL_KEY % recipient.pk, 1, nx=True, ex=EMAIL_SECONDS):
        return EMAIL_LIMIT
    with account_translation(recipient.profile):
        subject = pgettext("notification test email", "Test notification from NewsBlur")
        params = {
            "line": line,
            "confirm_url": email_confirm_url(test_id),
            "confirm_line": pgettext(
                "notification test email",
                "To show that this email arrived, open this link and press I got it.",
            ),
            "confirm_button": pgettext("notification test email", "I got it"),
        }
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
    """Set the outcome of the delivery `which` names and when it went, leaving any acknowledgement it already has."""
    MNotificationTest._get_collection().update_one(
        {"_id": test_oid, "deliveries": {"$elemMatch": which}},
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
