"""Private Standard Ebooks feeds. Only the publisher gets the patron's email."""

import base64
import re
from io import BytesIO
from urllib.parse import unquote, urlsplit

import feedparser
import requests
from cryptography.fernet import Fernet, InvalidToken
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.utils.crypto import salted_hmac

from utils.feedfinder_forman import FeedAuthenticationRequired
from utils.url_safety import safe_requests_get

ORIGIN = "https://standardebooks.org"
PREFIX = "standardebooks:"


def feed_url(url):
    """Return a credential-free URL only for a Standard Ebooks feed endpoint."""
    try:
        parts = urlsplit(url if "://" in url else "https://" + url)
    except ValueError:
        return None
    if (
        parts.scheme == "https"
        and parts.netloc.rsplit("@", 1)[-1].lower() == "standardebooks.org"
        and not parts.query
        and not parts.fragment
        and re.fullmatch(r"/feeds/(?:atom|rss)/[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*/?", parts.path)
    ):
        return ORIGIN + parts.path
    return None


def subscription_input(url, email):
    """Accept an email as URL userinfo, including an explicit blank password."""
    if "standardebooks.org" not in (url or "").lower() and not email:
        return url, None
    address = feed_url(url)
    if not address:
        if not email and "@" not in url:
            return url, None
        raise FeedAuthenticationRequired
    parts = urlsplit(url if "://" in url else "https://" + url)
    if parts.username is not None or email:
        if parts.password:
            raise FeedAuthenticationRequired
        email = (email or unquote(parts.username or "")).strip()
        try:
            validate_email(email)
        except ValidationError:
            raise FeedAuthenticationRequired
        if not email.isascii() or ":" in email or len(email) > 254:
            raise FeedAuthenticationRequired
        return address, email
    return address, None


def fetch(url, email):
    # standard_ebooks.py: never forward Basic auth to a redirect, discovery link or proxy.
    if feed_url(url) != url:
        raise FeedAuthenticationRequired
    try:
        response = safe_requests_get(url, auth=(email, ""), allow_redirects=False, timeout=10)
    except requests.RequestException:
        return None
    if response.status_code in (401, 403):
        raise FeedAuthenticationRequired
    if response.status_code != 200:
        return None
    parsed = feedparser.parse(BytesIO(response.content))
    return parsed if parsed.version.startswith(("atom", "rss")) else None


def private_address(user_id, url):
    owner = salted_hmac("newsblur.standardebooks.owner", f"{user_id}:{url}", algorithm="sha256").hexdigest()
    return f"{PREFIX}{owner}:{url}"


def email_cipher(subscription):
    key = salted_hmac(
        "newsblur.standardebooks.email", f"{subscription.user_id}:{subscription.feed_id}", algorithm="sha256"
    )
    return Fernet(base64.urlsafe_b64encode(key.digest()))


def subscribe(user, url, email, active):
    from apps.reader.models import StandardEbooksAccess, UserSubscription
    from apps.rss_feeds.models import Feed

    address = private_address(user.pk, url)
    if len(address) > Feed._meta.get_field("feed_address").max_length:
        raise FeedAuthenticationRequired
    parsed = fetch(url, email)
    if not parsed:
        raise FeedAuthenticationRequired

    # standard_ebooks.py: keep private copies out of public discovery. Re-adding the
    # same collection updates that reader's credential without changing the feed id.
    with transaction.atomic():
        # Feed.save handles a concurrent insert collision itself and may return an
        # unsaved instance. Serialize competing adds for this account after the HTTP call.
        User.objects.select_for_update().get(pk=user.pk)
        feed, created = Feed.objects.get_or_create(
            feed_address=address,
            defaults=dict(feed_link=ORIGIN, feed_address_locked=True, feed_link_locked=True),
        )
        if created:
            feed.branch_from_feed = feed
            feed.save(update_fields=["branch_from_feed"])
        subscription, new = UserSubscription.objects.get_or_create(
            user=user, feed=feed, defaults=dict(needs_unread_recalc=True, active=active)
        )
        StandardEbooksAccess.objects.update_or_create(
            subscription=subscription,
            defaults={"encrypted_email": email_cipher(subscription).encrypt(email.encode())},
        )
    subscription.feed = feed.update(fpf=parsed) or feed
    return subscription, new


def refresh(feed):
    from apps.reader.models import StandardEbooksAccess

    access = (
        StandardEbooksAccess.objects.select_related("subscription").filter(subscription__feed=feed).first()
    )
    if not access:
        return None
    url = feed.feed_address.split(":", 2)[-1]
    if feed.feed_address != private_address(access.subscription.user_id, url):
        return None
    try:
        email = email_cipher(access.subscription).decrypt(bytes(access.encrypted_email)).decode()
        return fetch(url, email)
    except (InvalidToken, FeedAuthenticationRequired):
        return None
