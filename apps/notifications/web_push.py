"""Web Push: browser notifications that arrive while NewsBlur is not open.

web_push.py says whether Web Push is set up on this server. It is, once the application server's public key is in
settings as WEB_PUSH_VAPID_PUBLIC_KEY; without it browsers are offered no subscription, and a device report that
carries one is refused (apps/notifications/devices.py). The key is read with a default, so a server, a development
checkout and the tests all run without one."""

from django.conf import settings

# web_push.py: the outcome of a browser push this server does not send.
WEB_PUSH_UNAVAILABLE = "skipped:web_push_unavailable"


def available():
    """Whether browsers can subscribe to Web Push on this server."""
    return bool(getattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY", None))


def send(device, payload):
    """Push payload, a dict, to a browser's subscription, `device` as MNotificationDevice keeps it (push_token the
    endpoint, web_keys its keys), and answer the delivery's outcome as the native senders do (models.py push_apns):
    "accepted", "refused:<reason>" or "skipped:<reason>". No browser push is sent by this server yet, so every call
    answers "skipped:web_push_unavailable"."""
    return WEB_PUSH_UNAVAILABLE
