"""Every call NewsBlur makes to Slack's Web API for a team's Slack channels, and the check of a request Slack sends to
NewsBlur (apps/team/views.py channel_slack_events, channel_slack_interact).

Slack is offered only while the NewsBlur Slack app's four values, SLACK_APP_ID, SLACK_CLIENT_ID, SLACK_CLIENT_SECRET
and SLACK_SIGNING_SECRET, are set (configured) and team channels have a key (apps/team/channel_secrets.py available).
They are read with a default, so a server without them offers no Slack and every Slack endpoint refuses.

A call goes through utils/url_safety.py public_session, with CONNECT_SECONDS to connect and TOTAL_SECONDS in all, and
never raises: it answers an Answer whose error is Slack's own error string, or one of NewsBlur's own (UNREACHABLE,
UNREADABLE, INVALID_ANSWER), which begin with an underscore so no string of Slack's is ever one of them. A bot token is
passed sealed and opened inside call alone, and a token Slack answers with (oauth.v2.access) is sealed before the
answer leaves call, so no other frame ever holds one in the clear. A failure is logged and reported by the method, its
class and Slack's error string, never with a traceback whose frames would hold the token."""

import collections
import hashlib
import hmac
import json
import time

import requests
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from sentry_sdk import capture_message

from apps.team import channel_secrets
from utils import log as logging
from utils.url_safety import public_session

API_URL = "https://slack.com/api/%s"
AUTHORIZE_URL = "https://slack.com/oauth/v2/authorize"
# slack_api.py: the four bot scopes the app asks for and an install must grant, each used: posting as the bot
# (chat:write), posting to any public channel without joining it (chat:write.public), and listing the public channels
# and the private channels the bot was invited to for the picker (channels:read, groups:read).
SCOPES = ("chat:write", "chat:write.public", "channels:read", "groups:read")
SETTINGS = ("SLACK_APP_ID", "SLACK_CLIENT_ID", "SLACK_CLIENT_SECRET", "SLACK_SIGNING_SECRET")
CONNECT_SECONDS = 3
TOTAL_SECONDS = 10
USER_AGENT = "NewsBlur-Team-Channels/1.0"
# slack_api.py: how far a signed request's timestamp may be from now, as Slack's request signing asks.
SIGNATURE_SECONDS = 5 * 60
# slack_api.py: how long a 429 asks to wait when its Retry-After can't be read, and the longest wait taken from one.
RETRY_AFTER_DEFAULT = 30
RETRY_AFTER_MOST = 60 * 60

# slack_api.py: NewsBlur's own failures of a call, never one of Slack's error strings.
UNREACHABLE = "_unreachable"
UNREADABLE = "_unreadable"
INVALID_ANSWER = "_invalid_answer"
# slack_api.py: Slack's errors that say the bot token is gone (chat.postMessage, conversations.list).
TOKEN_GONE = ("invalid_auth", "token_revoked", "account_inactive")

Answer = collections.namedtuple("Answer", "ok data error retry_after")


def setting(name):
    return getattr(settings, name, "") or ""


def configured():
    """Whether the NewsBlur Slack app's four values are all set on this server."""
    return all(setting(name) for name in SETTINGS)


def available():
    """Whether Slack is offered: the app's four values and a key for team channels."""
    return configured() and channel_secrets.available()


def call(method, sealed_token=None, params=None, form=None, json_body=None):
    """Call Slack's Web API method: a GET with params, or a POST of form or of json_body, with the bot token
    sealed_token opens as its bearer. Returns an Answer: ok with Slack's answer as data, or not ok with the error,
    and for a 429 the seconds its Retry-After asks to wait. An access_token in the answer is sealed in data.
    """
    session = public_session(_adapter())
    try:
        headers = {"User-Agent": USER_AGENT}
        if sealed_token is not None:
            token = channel_secrets.open_sealed(sealed_token)
            if not token:
                logging.error(
                    " ***> ~FRSlack %s: the token could not be opened with TEAM_CHANNEL_KEYS" % method
                )
                return Answer(False, {}, UNREADABLE, None)
            headers["Authorization"] = "Bearer %s" % token
        timeout = (CONNECT_SECONDS, TOTAL_SECONDS - CONNECT_SECONDS)
        if json_body is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            response = session.post(API_URL % method, data=body, headers=headers, timeout=timeout)
        elif form is not None:
            response = session.post(API_URL % method, data=form, headers=headers, timeout=timeout)
        else:
            response = session.get(API_URL % method, params=params, headers=headers, timeout=timeout)
        status = response.status_code
        retry_after = _retry_after(response.headers.get("Retry-After")) if status == 429 else None
        try:
            data = response.json()
        except ValueError:
            data = None
        response.close()
        if isinstance(data, dict) and data.get("access_token"):
            data["access_token"] = channel_secrets.seal(data["access_token"])
            data.pop("refresh_token", None)
    except (requests.RequestException, SoftTimeLimitExceeded) as e:
        logging.info(" ---> ~FRSlack %s unreachable: %s" % (method, type(e).__name__))
        return Answer(False, {}, UNREACHABLE, None)
    except Exception as e:
        logging.error(" ***> ~FRSlack %s failed: %s" % (method, type(e).__name__))
        capture_message("Slack %s failed: %s" % (method, type(e).__name__))
        return Answer(False, {}, UNREACHABLE, None)
    finally:
        session.close()
    if status == 429:
        return Answer(False, data if isinstance(data, dict) else {}, "ratelimited", retry_after)
    if status >= 500:
        return Answer(False, {}, UNREACHABLE, None)
    if not isinstance(data, dict):
        return Answer(False, {}, INVALID_ANSWER, None)
    if data.get("ok") is True:
        return Answer(True, data, None, None)
    return Answer(False, data, _error_string(data.get("error")), None)


def revoke(sealed_token):
    """auth.revoke with a bot token NewsBlur is letting go of. A failure is logged and changes nothing: NewsBlur no
    longer holds the token either way."""
    answer = call("auth.revoke", sealed_token, form={})
    if not answer.ok:
        logging.info(" ---> ~FRSlack auth.revoke answered %s" % answer.error)
    return answer.ok


def request_verified(timestamp, signature, body):
    """Whether a request Slack sent is Slack's: X-Slack-Request-Timestamp (timestamp) within SIGNATURE_SECONDS of now,
    and X-Slack-Signature (signature) equal to v0= and the hex HMAC SHA256 of "v0:<timestamp>:<raw body>" keyed with
    SLACK_SIGNING_SECRET, compared in constant time. body is the raw bytes, read before anything parses them.
    """
    secret = setting("SLACK_SIGNING_SECRET")
    if not secret or not timestamp or not signature or not isinstance(body, bytes):
        return False
    if not (timestamp.isascii() and timestamp.isdigit()):
        return False
    if abs(time.time() - int(timestamp)) > SIGNATURE_SECONDS:
        return False
    signed = b"v0:" + timestamp.encode("ascii") + b":" + body
    expected = "v0=" + hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode("ascii"), signature.encode("utf-8", "replace"))


def _error_string(value):
    """Slack's error string as NewsBlur keeps and logs it: lowercase letters, digits and underscores, at most 64."""
    text = value if isinstance(value, str) else ""
    text = "".join(ch for ch in text.lower() if ch.isascii() and (ch.isalnum() or ch == "_"))[:64]
    return text or "unknown_error"


def _retry_after(value):
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return RETRY_AFTER_DEFAULT
    return min(max(seconds, 1), RETRY_AFTER_MOST)


def _adapter():
    """The transport public_session mounts: None for its own PublicAddressAdapter. A test stands in for Slack here."""
    return None
