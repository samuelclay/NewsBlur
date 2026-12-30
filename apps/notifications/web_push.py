"""Web Push: browser notifications that arrive while NewsBlur is not open, sent to each browser's subscription
(MNotificationDevice push_kind "web", reported through apps/notifications/devices.py) with pywebpush: signed with
the server's key (VAPID, RFC 8292) and encrypted for the subscription (aes128gcm, RFC 8291), so only that browser
can read it.

Web Push is available only when all of it is there (available): the pywebpush package imports, and settings has
WEB_PUSH_VAPID_PUBLIC_KEY (the server's P-256 public key, base64url of its uncompressed point, as a browser's
applicationServerKey takes it), WEB_PUSH_VAPID_PRIVATE_KEY (its private key, base64url of the raw 32 bytes or of
its DER) and WEB_PUSH_CONTACT (a mailto: or https: address the push services may write to). Each is read with a
default and the package is imported only where it is used, so a server, a checkout or an image without any of it
runs as before: browsers are offered no subscription, a device report carrying one is refused, and every send answers
"skipped:web_push_unavailable".

A push goes to the subscription's endpoint only. It follows no redirect, and its connection is refused unless the
address it is made to is public at that moment (utils/url_safety.py PublicAddressAdapter), whatever the endpoint's
name resolved to when the subscription was reported. The push service's answer is the push's outcome, as the native
senders answer theirs (models.py push_apns):
- 201, 202: "accepted";
- 404, 410: "refused:expired": the device loses its subscription (push_kind "none", no token and no keys) and is
  marked last_failure "unregistered", but stays;
- 400, 413: "refused:request", and nothing is pruned;
- 401, 403: "refused:key", logged as an error and reported, and nothing is pruned: the server's key or contact is
  wrong for every browser;
- 429, a 3xx or 5xx, a timeout, an address that is not public, or a failed connection: "refused:unreachable";
- any other status: "refused:<status>", and anything else that fails: "refused:error".

A payload is compact JSON of at most MAX_PAYLOAD_BYTES (fit): a longer one has its body cut, then its title. Nothing
beyond the subscription is stored, and nothing logged or reported names more of an endpoint than its host, or any key
or signed header."""

import datetime
import functools
import json
import time
import urllib.parse

import requests
from django.conf import settings
from pymongo.errors import PyMongoError
from sentry_sdk import capture_message

from apps.notifications import budget
from apps.notifications.models import (
    PUSH_ACCEPTED,
    MNotificationDevice,
    record_device_sends,
)
from utils import log as logging
from utils.url_safety import PublicAddressAdapter, public_session

# web_push.py: the outcomes of a browser push beside PUSH_ACCEPTED.
WEB_PUSH_UNAVAILABLE = "skipped:web_push_unavailable"
EXPIRED = "refused:expired"
BAD_REQUEST = "refused:request"
BAD_KEY = "refused:key"
UNREACHABLE = "refused:unreachable"
FAILED = "refused:error"

SETTING_NAMES = ("WEB_PUSH_VAPID_PUBLIC_KEY", "WEB_PUSH_VAPID_PRIVATE_KEY", "WEB_PUSH_CONTACT")
# web_push.py: how long a push service keeps a push for a browser that is offline, as FCM's Android pushes are kept.
TTL_SECONDS = 2 * 24 * 60 * 60
TIMEOUT_SECONDS = 10
# web_push.py: a push service takes 4,096 bytes of encrypted payload; this leaves room for the encryption's own.
MAX_PAYLOAD_BYTES = 3000
# web_push.py: how long a signature stays good; RFC 8292 allows at most a day.
SIGNATURE_SECONDS = 12 * 60 * 60


def available():
    """Whether browsers can subscribe to Web Push on this server, and pushes are sent to them: the package is there and
    the key pair and the contact are set."""
    return _library() is not None and all(getattr(settings, name, None) for name in SETTING_NAMES)


def public_key():
    """The server's public key as a browser's PushManager.subscribe takes it as applicationServerKey: base64url, no
    padding. None while Web Push is not available."""
    if not available():
        return None
    return getattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY").strip().rstrip("=")


def subscribed_devices(user):
    """The account's browsers with a subscription, each as the collection keeps it ({_id, push_token, web_keys}), in
    device_id order. None at all while Web Push is not available."""
    if not available():
        return []
    return list(
        MNotificationDevice._get_collection()
        .find(
            {"user_id": user.pk, "push_kind": "web", "push_token": {"$exists": True}},
            {"push_token": 1, "web_keys": 1},
        )
        .sort("device_id", 1)
    )


def subscribed_devices_of(user_ids):
    """subscribed_devices of each of these accounts, in one query, each with its user_id, in device_id order: for a
    sender of one story to many accounts (models.py SendBatch). None at all while Web Push is not available.
    """
    if not available() or not user_ids:
        return []
    return list(
        MNotificationDevice._get_collection()
        .find(
            {"user_id": {"$in": sorted(user_ids)}, "push_kind": "web", "push_token": {"$exists": True}},
            {"user_id": 1, "push_token": 1, "web_keys": 1},
        )
        .sort("device_id", 1)
    )


def send_to_devices(user, devices, payload, log_line, team_source=None, stamps=None):
    """Push payload to each of `devices` (subscribed_devices) over one session, logging log_line for each. A team
    source's push skips a browser past its day's budget (apps/notifications/budget.py), as a phone's token is skipped.
    Then what each push service did is recorded on the devices in one write (models.py record_device_sends), or added
    to stamps when given, for the sender to write with others; an expired subscription was already marked as it was
    pruned (send). Returns whether any push service took it.
    """
    outcomes = {}
    session = _session()
    try:
        for device in devices:
            endpoint = device["push_token"]
            if team_source and not budget.take_destination_push(endpoint, user):
                continue
            logging.user(user, "%s (%s)" % (log_line, _host(endpoint)))
            outcomes[endpoint] = send(device, payload, session=session)
    finally:
        session.close()
    record_device_sends(
        user.pk,
        "web",
        {
            endpoint: outcome
            for endpoint, outcome in outcomes.items()
            if outcome not in (EXPIRED, WEB_PUSH_UNAVAILABLE)
        },
        stamps=stamps,
    )
    return PUSH_ACCEPTED in outcomes.values()


def send(device, payload, session=None):
    """Push payload, a dict, to one browser's subscription, `device` as the collection keeps it ({_id, push_token the
    endpoint, web_keys}), and answer the outcome (the module's list). An expired subscription is pruned from its
    device here, only while the device still holds it; nothing else is written. It never raises: a failure of any
    kind is an outcome, so one browser never stops the account's other pushes, emails or phones."""
    library = _library()
    if library is None or not available():
        return WEB_PUSH_UNAVAILABLE
    pywebpush, py_vapid = library
    endpoint = device.get("push_token") or ""
    host = _host(endpoint)
    data = fit(payload)
    if data is None:
        return BAD_REQUEST
    own_session = session is None
    session = session or _session()
    try:
        # web_push.py: the private key is read into no variable of its own, and no failure here is reported with its
        # traceback, whose variables would carry the signed header.
        headers = py_vapid.Vapid.from_string(
            private_key=getattr(settings, "WEB_PUSH_VAPID_PRIVATE_KEY")
        ).sign(
            {
                "sub": getattr(settings, "WEB_PUSH_CONTACT"),
                "aud": _audience(endpoint),
                "exp": int(time.time()) + SIGNATURE_SECONDS,
            }
        )
        response = pywebpush.WebPusher(
            {"endpoint": endpoint, "keys": device.get("web_keys") or {}}, requests_session=session
        ).send(data, headers, ttl=TTL_SECONDS, content_encoding="aes128gcm", timeout=TIMEOUT_SECONDS)
    except requests.RequestException as e:
        logging.info(" ---> ~FRWeb Push to ~SB%s~SN unreachable: %s" % (host, type(e).__name__))
        return UNREACHABLE
    except Exception as e:
        logging.error(" ***> ~FRWeb Push to ~SB%s~SN failed: %s" % (host, type(e).__name__))
        capture_message("Web Push to %s failed: %s" % (host, type(e).__name__))
        return FAILED
    finally:
        if own_session:
            session.close()

    outcome = _outcome(response.status_code)
    if outcome == EXPIRED:
        # web_push.py: dropping the subscription is a note beside the push, as the send records are: a database
        # failure here is logged and reported, the push is still answered, and the next push drops it again.
        try:
            MNotificationDevice._get_collection().update_one(
                {"_id": device["_id"], "push_kind": "web", "push_token": endpoint},
                {
                    "$set": {
                        "push_kind": "none",
                        "last_failure": {"date": datetime.datetime.utcnow(), "reason": "unregistered"},
                    },
                    "$unset": {"push_token": "", "web_keys": ""},
                },
            )
            logging.info(" ---> ~FRWeb Push subscription at ~SB%s~SN expired, dropped" % host)
        except PyMongoError as e:
            logging.error(
                " ***> ~FRWeb Push subscription at ~SB%s~SN not dropped: %s" % (host, type(e).__name__)
            )
            capture_message("Web Push subscription at %s not dropped: %s" % (host, type(e).__name__))
    elif outcome == BAD_KEY:
        logging.error(
            " ***> ~FRWeb Push at ~SB%s~SN refused this server's key or contact: %s"
            % (host, response.status_code)
        )
        capture_message(
            "Web Push at %s refused this server's key or contact: %s" % (host, response.status_code)
        )
    elif outcome != PUSH_ACCEPTED:
        logging.info(" ---> ~FRWeb Push to ~SB%s~SN refused: %s" % (host, response.status_code))
    return outcome


def fit(payload):
    """payload as compact JSON in UTF-8 of at most MAX_PAYLOAD_BYTES: a longer one has its body cut, then its title,
    by as many characters as it is bytes too long, until it fits. None when it cannot fit even with both empty.
    """
    payload = dict(payload)
    for field in ("body", "title"):
        while True:
            data = _encoded(payload)
            over = len(data) - MAX_PAYLOAD_BYTES
            text = payload.get(field)
            if over <= 0 or not isinstance(text, str) or not text:
                break
            payload[field] = text[: max(0, len(text) - over)]
    data = _encoded(payload)
    return data if len(data) <= MAX_PAYLOAD_BYTES else None


def _outcome(status):
    if status in (201, 202):
        return PUSH_ACCEPTED
    if status in (404, 410):
        return EXPIRED
    if status in (400, 413):
        return BAD_REQUEST
    if status in (401, 403):
        return BAD_KEY
    if status == 429 or 300 <= status < 400 or status >= 500:
        return UNREACHABLE
    return "refused:%s" % status


@functools.lru_cache(maxsize=None)
def _library():
    """(pywebpush, py_vapid), or None when the image lacks them, looked for once a process, since every device report
    and every browser story asks."""
    try:
        import py_vapid
        import pywebpush
    except ImportError:
        return None
    return pywebpush, py_vapid


def _session():
    """A session for pushes (utils/url_safety.py public_session): it follows no redirect, ignores the environment's
    proxies, and connects only to public addresses, through _adapter."""
    return public_session(_adapter())


def _adapter():
    return PublicAddressAdapter()


def _encoded(payload):
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _audience(endpoint):
    """The push service's origin, which a signature names (RFC 8292 aud)."""
    parts = urllib.parse.urlsplit(endpoint)
    return "%s://%s" % (parts.scheme, parts.netloc)


def _host(endpoint):
    """All that a log line names of an endpoint."""
    try:
        return urllib.parse.urlsplit(endpoint or "").hostname or "?"
    except ValueError:
        return "?"
