"""What a team channel keeps sealed (apps/team/models.py TeamChannel): its address and a webhook's signing secret, each
a Fernet token made with the keys in settings.TEAM_CHANNEL_KEYS.

TEAM_CHANNEL_KEYS is a list of Fernet keys, read with a default. The first seals; every one opens, so a new key goes
first and the old one stays after it until nothing sealed with it is left. Without a key team channels are unavailable
(available): every channel endpoint refuses with channels_unavailable (apps/team/views.py) and nothing is posted
(apps/team/channel_posts.py). Nothing here logs or raises what it seals or opens."""

import base64
import secrets

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

# channel_secrets.py: how a webhook's signing secret begins, as the Standard Webhooks scheme writes one, before the
# base64 of its random bytes.
WEBHOOK_SECRET_PREFIX = "whsec_"
WEBHOOK_SECRET_BYTES = 32


def available():
    """Whether team channels can be used on this server: TEAM_CHANNEL_KEYS holds at least one good key."""
    return _fernet() is not None


def seal(text):
    """text sealed with the first key, as text for a TextField, or None while channels are unavailable."""
    fernet = _fernet()
    if fernet is None:
        return None
    return fernet.encrypt(text.encode("utf-8")).decode("ascii")


def open_sealed(token):
    """What seal(text) sealed, opened with whichever key sealed it, or None when no key in TEAM_CHANNEL_KEYS opens it
    or there is nothing to open."""
    fernet = _fernet()
    if fernet is None or not token:
        return None
    try:
        return fernet.decrypt(token.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError):
        return None


def new_webhook_secret():
    """A new signing secret for a webhook: whsec_ and the base64 of 32 random bytes."""
    return WEBHOOK_SECRET_PREFIX + base64.b64encode(secrets.token_bytes(WEBHOOK_SECRET_BYTES)).decode("ascii")


def webhook_secret_key(secret):
    """The bytes a webhook's signature is keyed with: the secret's base64 decoded, without its prefix."""
    return base64.b64decode(secret[len(WEBHOOK_SECRET_PREFIX) :])


def _fernet():
    keys = getattr(settings, "TEAM_CHANNEL_KEYS", None)
    if isinstance(keys, (str, bytes)):
        keys = [keys]
    try:
        fernets = [Fernet(key) for key in keys or [] if key]
    except (ValueError, TypeError):
        # channel_secrets.py: a key that isn't a Fernet key leaves channels unavailable rather than half working.
        return None
    return MultiFernet(fernets) if fernets else None
