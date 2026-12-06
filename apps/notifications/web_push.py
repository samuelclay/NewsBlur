"""Web Push: browser notifications that arrive while NewsBlur is not open.

web_push.py says whether Web Push is set up on this server. It is, once the application server's public key is in
settings as WEB_PUSH_VAPID_PUBLIC_KEY; without it browsers are offered no subscription, and a device report that
carries one is refused (apps/notifications/devices.py). The key is read with a default, so a server, a development
checkout and the tests all run without one."""

from django.conf import settings


def available():
    """Whether browsers can subscribe to Web Push on this server."""
    return bool(getattr(settings, "WEB_PUSH_VAPID_PUBLIC_KEY", None))
