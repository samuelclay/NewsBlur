"""Each app install and browser profile reports itself: POST /notifications/device and POST
/notifications/device/forget (views.py), kept as MNotificationDevice (models.py).

A client reports on launch, on coming back to the foreground, right after asking for permission and whenever any of
it changes, and sends `push` on every report: a report without it says the device receives no push now, and the token
or subscription it held is dropped. The rules, each kept here:
- One document per device_id, held by the account that reported it last. A device that reports signed in as another
  account starts clean: nothing of the earlier account stays on it, not its token, subscription, name or records. Only
  what the report carries is stored, so one account's notifications never go to a device that now belongs to another.
- A push token is held by one document at most, so nothing is sent to a token twice. A token or subscription names
  one install, so a report naming one that another document of the same account holds is that install under an
  earlier device_id (installed again, restored from a backup, or a browser whose storage was cleared): that document
  becomes the reported one, and the account lists the install once. A report naming one that another account's
  document holds takes it from that one, which stays as that account's own record. An Apple token is bytes in hex
  and is kept in lower case, so one token is one value whatever case the app wrote it in.
- An APNs or FCM token a device takes anew is also taken out of every other account's lists that the iOS and Android
  senders read (models.py MUserNotificationTokens and MUserAndroidTokens). The device records that this cleanup is
  owed in the same write that stores it, until the cleanup is done, so a report after a failed cleanup does it again.
  A forget takes the device's token out of the forgetting account's own lists before it deletes the device, so a
  retried forget finishes, and deletes it only while it holds the token it took out, so a token a report gave it
  meanwhile is taken out too. So the senders stop sending a phone the notifications of an account it no longer reports
  as.
- At most MAX_DEVICES per account. A report past it drops the account's device reported longest ago.
- A Web Push subscription is checked before it is stored (_web_subscription), so the sender never has to refuse one on
  its shape alone: its endpoint is an https address on the standard port that resolves to public addresses only.
- An answer names only the asker's own device, and no refusal says whether a device_id is another account's.
- Only a request from one of the site's own pages or from an app is taken (origins.py, views.py).
- A sign out that names its device_id forgets it before the login is cleared (forget_at_sign_out), so a client that
  signs out never depends on a separate forget arriving first."""

import base64
import binascii
import datetime
import re
import urllib.parse

from cryptography.hazmat.primitives.asymmetric import ec
from pymongo.errors import DuplicateKeyError
from sentry_sdk import capture_exception

from apps.notifications import web_push
from apps.notifications.models import (
    MNotificationDevice,
    MUserAndroidTokens,
    MUserNotificationTokens,
)
from apps.notifications.origins import from_this_site
from utils import json_functions as json
from utils import log as logging
from utils.url_safety import UnsafeUrlError, validate_public_url

# devices.py: the refusals of a report and a forget.
INVALID_DEVICE = "invalid_device"
INVALID_PLATFORM = "invalid_platform"
INVALID_PERMISSION = "invalid_permission"
INVALID_PUSH = "invalid_push"
WEB_PUSH_UNAVAILABLE = "web_push_unavailable"

MAX_DEVICES = 20
NAME_LENGTH = 80
APP_VERSION_LENGTH = 40
# devices.py: an APNs or FCM token longer than this is refused rather than cut, since a cut token reaches nobody.
TOKEN_LENGTH = 4096
ENDPOINT_LENGTH = 2000
REPORT_ATTEMPTS = 5
# devices.py: a client makes its device_id once per install, as a UUID.
DEVICE_ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,64}")
# devices.py: an APNs token is whole bytes in hex; an FCM token is letters, digits and "._:-", its case kept.
APNS_TOKEN_PATTERN = re.compile(r"(?:[0-9A-Fa-f]{2})+")
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9._:-]+")
BASE64URL_PATTERN = re.compile(r"[A-Za-z0-9_-]+={0,2}")
PUSH_KINDS = {"ios": "apns", "mac": "apns", "android": "fcm", "web": "web"}
# devices.py: set on a device that took a native token anew until the other accounts' sender lists are cleaned of it.
CLEANUP_OWED = "token_cleanup_owed"
# devices.py: what the senders and test acknowledgements record on a device (models.py MNotificationDevice), all of it
# about the token or subscription it holds, so a device that holds another, or none, starts without them.
SEND_RECORDS = ("last_sent_date", "last_failure", "last_ack_date")


def report_device(user, values):
    """Store the report `values`, the POST of /notifications/device, as `user`'s device. Returns (the device as an
    answer gives it, None), or (None, a refusal) storing nothing."""
    device_id = values.get("device_id") or ""
    if not DEVICE_ID_PATTERN.fullmatch(device_id):
        return None, INVALID_DEVICE
    platform = values.get("platform")
    if platform not in MNotificationDevice.PLATFORMS:
        return None, INVALID_PLATFORM
    permission = values.get("permission")
    if permission not in MNotificationDevice.PERMISSIONS:
        return None, INVALID_PERMISSION
    push, refusal = _push(platform, values.get("push") or "")
    if refusal:
        return None, refusal

    document = {
        "user_id": user.pk,
        "platform": platform,
        "name": (values.get("name") or "")[:NAME_LENGTH],
        "app_version": (values.get("app_version") or "")[:APP_VERSION_LENGTH],
        "permission": permission,
        "app_on": _app_on(values.get("app_on")),
        "push_kind": push["kind"],
        # devices.py: in UTC, as every date step 10 stores, which the answer writes with a Z.
        "reported_date": datetime.datetime.utcnow(),
    }
    if push.get("token"):
        document["push_token"] = push["token"]
    if push.get("keys"):
        document["web_keys"] = push["keys"]
    cleanup_owed = _store(device_id, document)
    # devices.py: the other accounts' lists have no index on their tokens, so they are read only while the device owes
    # their cleanup (_store), never for a report that repeats what a cleaned device already held.
    if cleanup_owed:
        _pull_native_token(push["kind"], push["token"], {"user_id": {"$ne": user.pk}})
        MNotificationDevice._get_collection().update_one(
            {"device_id": device_id, "user_id": user.pk, "push_token": push["token"]},
            {"$unset": {CLEANUP_OWED: ""}},
        )
    drop_chosen(choose_over_ceiling(user.pk, device_id))
    return _answer(device_id, document), None


def forget_device(user, device_id):
    """Delete `user`'s device `device_id`, as on signing out, after taking its token out of `user`'s own lists the
    senders read, so a forget that fails between the two finds the device again when it is retried. The device is
    deleted only as it was read, with the same token and push kind, so a report that changed its token meanwhile makes
    the forget read it again and take that token out too; a device that keeps changing raises, as a fault. Returns a
    refusal, or None, the same whether the device was `user`'s, another account's or none at all."""
    if not DEVICE_ID_PATTERN.fullmatch(device_id or ""):
        return INVALID_DEVICE
    collection = MNotificationDevice._get_collection()
    for _ in range(REPORT_ATTEMPTS):
        forgotten = collection.find_one(
            {"device_id": device_id, "user_id": user.pk}, {"push_kind": 1, "push_token": 1}
        )
        if not forgotten:
            return None
        if forgotten.get("push_token") and forgotten.get("push_kind") in ("apns", "fcm"):
            _pull_native_token(forgotten["push_kind"], forgotten["push_token"], {"user_id": user.pk})
        # devices.py: a missing token or kind is matched as missing, so a token reported meanwhile is noticed too.
        deleted = collection.delete_one(
            {
                "_id": forgotten["_id"],
                "user_id": user.pk,
                "push_kind": forgotten.get("push_kind"),
                "push_token": forgotten.get("push_token"),
            }
        )
        if deleted.deleted_count:
            return None
    raise RuntimeError("Device %s could not be forgotten after %s attempts" % (device_id, REPORT_ATTEMPTS))


def forget_at_sign_out(request):
    """The sign out's own forget (apps/reader/views.py logout, apps/api/views.py logout), called before the login is
    cleared: the device the client names as device_id, in the query string or a form body, stops being one of the
    signed in account's devices, as POST /notifications/device/forget does (forget_device). Only that account's own
    device is forgotten, and only for a request from one of the site's own pages or from an app (origins.py), so a link
    from elsewhere signs out as a sign out always has and forgets nothing. A missing, malformed or unknown id changes
    nothing, and a failure is logged and reported: the sign out goes on either way."""
    device_id = request.POST.get("device_id") or request.GET.get("device_id")
    user = request.user
    if not device_id or not user.is_authenticated or not from_this_site(request):
        return
    try:
        forget_device(user, device_id)
    except Exception as e:
        # devices.py: the sign out must never fail because its forget did; the log names the failure's class only.
        logging.user(user, "~FRSign out did not forget its device: %s" % type(e).__name__)
        capture_exception(e)


def _push(platform, value):
    """({"kind", "token", "keys"}, None) of a report's `push`, the kind "none" for an empty one, or (None, a
    refusal)."""
    if not value:
        return {"kind": "none"}, None
    if platform == "web":
        if not web_push.available():
            return None, WEB_PUSH_UNAVAILABLE
        return _web_subscription(value)
    kind = PUSH_KINDS[platform]
    if len(value) > TOKEN_LENGTH:
        return None, INVALID_PUSH
    if kind == "apns":
        if not APNS_TOKEN_PATTERN.fullmatch(value):
            return None, INVALID_PUSH
        return {"kind": kind, "token": value.lower()}, None
    if not TOKEN_PATTERN.fullmatch(value):
        return None, INVALID_PUSH
    return {"kind": kind, "token": value}, None


def _web_subscription(value):
    """A browser's Web Push subscription, PushSubscription.toJSON() as JSON, checked: an https endpoint with a host, no
    credentials and no port but 443, at most ENDPOINT_LENGTH characters, a `p256dh` that is an uncompressed P-256 point
    and an `auth` of 16 bytes, both base64url, and last an endpoint whose host resolves to public addresses only
    (utils/url_safety.py validate_public_url). ({"kind": "web", "token": the endpoint, "keys"}, None), or (None,
    INVALID_PUSH)."""
    try:
        subscription = json.decode(value)
    except ValueError:
        return None, INVALID_PUSH
    if not isinstance(subscription, dict):
        return None, INVALID_PUSH
    endpoint, keys = subscription.get("endpoint"), subscription.get("keys")
    if not isinstance(endpoint, str) or not isinstance(keys, dict) or len(endpoint) > ENDPOINT_LENGTH:
        return None, INVALID_PUSH
    try:
        parts = urllib.parse.urlsplit(endpoint)
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None, INVALID_PUSH
    if parts.scheme != "https" or not host or parts.username or parts.password or port not in (None, 443):
        return None, INVALID_PUSH
    p256dh, auth = keys.get("p256dh"), keys.get("auth")
    point, secret = _base64url(p256dh), _base64url(auth)
    if point is None or secret is None or len(secret) != 16 or not _is_p256_point(point):
        return None, INVALID_PUSH
    try:
        validate_public_url(endpoint)
    except UnsafeUrlError:
        return None, INVALID_PUSH
    return {"kind": "web", "token": endpoint, "keys": {"p256dh": p256dh, "auth": auth}}, None


def _base64url(value):
    """The bytes `value` encodes in base64url, padded or not, or None."""
    if not isinstance(value, str) or not BASE64URL_PATTERN.fullmatch(value):
        return None
    unpadded = value.rstrip("=")
    try:
        return base64.urlsafe_b64decode(unpadded + "=" * (-len(unpadded) % 4))
    except (binascii.Error, ValueError):
        return None


def _is_p256_point(data):
    """Whether `data` is an uncompressed point on the P-256 curve, as a browser's p256dh key is."""
    if len(data) != 65 or data[0] != 4:
        return False
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), data)
    except ValueError:
        return False
    return True


def _app_on(value):
    """Android's own notifications switch as a report sends it, "true" or "false", or None when it sends none."""
    if value in ("true", "1"):
        return True
    if value in ("false", "0"):
        return False
    return None


def _store(device_id, document):
    """Write `document` as the device `device_id`: over the same account's own, keeping what the senders recorded on
    it (SEND_RECORDS) only while it holds the same token or subscription, or in place of another account's, keeping
    nothing of it. A token it names is taken from any other account's device first, and that device loses its records
    with it. Another device of the same account holding it is this install under an earlier device_id, which becomes
    this one (_move_earlier), so the account lists the install once.
    Each write names what it read, the token included, so a report from another account meanwhile, another device
    taking the same token, or another report changing this one's, makes it read again. A device that keeps losing
    raises, as a fault.

    A device that takes an APNs or FCM token anew (it is new, it moved from another account, or it holds a token it did
    not hold before) owes the cleanup of the other accounts' sender lists, and records that in the same write that
    stores it (CLEANUP_OWED), until report_device clears it after the cleanup. Returns whether the cleanup is owed now:
    taken anew by this report, or still owed from an earlier one whose cleanup failed."""
    collection = MNotificationDevice._get_collection()
    token = document.get("push_token")
    native = bool(token) and document["push_kind"] in ("apns", "fcm")
    for _ in range(REPORT_ATTEMPTS):
        earlier = None
        if token:
            collection.update_many(
                {
                    "push_token": token,
                    "device_id": {"$ne": device_id},
                    "user_id": {"$ne": document["user_id"]},
                },
                {
                    "$set": {"push_kind": "none"},
                    "$unset": dict(
                        {"push_token": "", "web_keys": "", CLEANUP_OWED: ""},
                        **{field: "" for field in SEND_RECORDS},
                    ),
                },
            )
            earlier = collection.find_one(
                {"push_token": token, "device_id": {"$ne": device_id}, "user_id": document["user_id"]},
                {"device_id": 1, CLEANUP_OWED: 1},
            )
        held = collection.find_one({"device_id": device_id}, {"user_id": 1, "push_token": 1, CLEANUP_OWED: 1})
        if earlier is not None:
            owed = _move_earlier(collection, earlier, held, device_id, document, native)
            if owed is None:
                continue
            return owed
        owed = native and (
            held is None
            or held.get("user_id") != document["user_id"]
            or held.get("push_token") != token
            or bool(held.get(CLEANUP_OWED))
        )
        written = dict(document, **{CLEANUP_OWED: True}) if owed else document
        try:
            if held is None:
                collection.insert_one(dict(written, device_id=device_id))
                return owed
            if held.get("user_id") == document["user_id"]:
                unset = {
                    field: "" for field in ("push_token", "web_keys", CLEANUP_OWED) if field not in written
                }
                if held.get("push_token") != token:
                    # devices.py: what the senders recorded belongs to the destination it was recorded for.
                    unset.update({field: "" for field in SEND_RECORDS})
                update = {"$set": written}
                if unset:
                    update["$unset"] = unset
                result = collection.update_one(
                    {
                        "_id": held["_id"],
                        "user_id": document["user_id"],
                        "push_token": held.get("push_token"),
                    },
                    update,
                )
            else:
                result = collection.replace_one(
                    {"_id": held["_id"], "user_id": held.get("user_id")}, dict(written, device_id=device_id)
                )
        except DuplicateKeyError:
            continue
        if result.matched_count:
            return owed
    raise RuntimeError("Device %s could not be stored after %s attempts" % (device_id, REPORT_ATTEMPTS))


def _move_earlier(collection, earlier, held, device_id, document, native):
    """_store for a report whose token or subscription another device of the same account holds, `earlier` as it was
    read: that device is the same install under an earlier device_id, so it becomes this report's device in one write,
    the token never leaving it, and keeps what the senders recorded for the token. A document already under device_id,
    `held` as it was read, is deleted first, so a failure between the two leaves the earlier device holding the token.
    Each write names what it read. Returns whether the cleanup of other accounts' sender lists is owed (still owed from
    the earlier device), or None when what it read changed, and the report reads again."""
    if held is not None:
        removed = collection.delete_one(
            {"_id": held["_id"], "user_id": held.get("user_id"), "push_token": held.get("push_token")}
        )
        if not removed.deleted_count:
            return None
    owed = native and bool(earlier.get(CLEANUP_OWED))
    written = dict(document, device_id=device_id, **({CLEANUP_OWED: True} if owed else {}))
    update = {"$set": written}
    unset = {field: "" for field in ("web_keys", CLEANUP_OWED) if field not in written}
    if unset:
        update["$unset"] = unset
    try:
        result = collection.update_one(
            {
                "_id": earlier["_id"],
                "device_id": earlier["device_id"],
                "user_id": document["user_id"],
                "push_token": document["push_token"],
            },
            update,
        )
    except DuplicateKeyError:
        return None
    return owed if result.matched_count else None


def _pull_native_token(kind, token, accounts):
    """Take an APNs or FCM token out of the lists the iOS and Android senders read (models.py MUserNotificationTokens
    and MUserAndroidTokens) of the accounts the filter `accounts` names. Those lists keep an Apple token as the app sent
    it, in any case, so it is matched without regard to case. Only the values of the lists change."""
    if kind == "apns":
        same_token = {"$regex": "^%s$" % re.escape(token), "$options": "i"}
        MUserNotificationTokens._get_collection().update_many(
            dict(accounts, ios_tokens=same_token), {"$pull": {"ios_tokens": same_token}}
        )
    else:
        MUserAndroidTokens._get_collection().update_many(
            dict(accounts, android_tokens=token), {"$pull": {"android_tokens": token}}
        )


def choose_over_ceiling(user_id, device_id):
    """The account's devices past MAX_DEVICES, those reported longest ago and never `device_id`, each as it was read:
    [{"_id", "user_id", "reported_date"}] (drop_chosen)."""
    collection = MNotificationDevice._get_collection()
    extra = collection.count_documents({"user_id": user_id}) - MAX_DEVICES
    if extra <= 0:
        return []
    return list(
        collection.find(
            {"user_id": user_id, "device_id": {"$ne": device_id}},
            {"_id": 1, "user_id": 1, "reported_date": 1},
        )
        .sort([("reported_date", 1), ("_id", 1)])
        .limit(extra)
    )


def drop_chosen(chosen):
    """Delete each device choose_over_ceiling chose, only while it is still as it was read: held by the same account
    and not reported since. One that moved to another account or reported again in between stays, and its account
    stays one over the ceiling until its next report."""
    collection = MNotificationDevice._get_collection()
    for device in chosen:
        collection.delete_one(
            {"_id": device["_id"], "user_id": device["user_id"], "reported_date": device.get("reported_date")}
        )


def _answer(device_id, document):
    """The device as an answer gives it: only what its own report stored."""
    return {
        "device_id": device_id,
        "platform": document["platform"],
        "name": document["name"],
        "app_version": document["app_version"],
        "permission": document["permission"],
        "app_on": document["app_on"],
        "push_kind": document["push_kind"],
        "reported_date": document["reported_date"].strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
