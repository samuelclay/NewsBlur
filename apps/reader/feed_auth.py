"""Per-subscription authentication for private HTTPS feeds."""

import base64
import datetime
import hashlib
import json
import re
from functools import partial
from io import BytesIO
from urllib.parse import unquote, urlsplit

import feedparser
import redis
import requests
import sentry_sdk
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.utils.crypto import salted_hmac

from utils.feedfinder_forman import FeedAuthenticationRequired
from utils.json_fetcher import JSONFetcher
from utils.url_safety import safe_requests_get

PREFIX = "privatefeed:"


class FeedFetchError(FeedAuthenticationRequired):
    """The publisher failed to return a usable feed."""

    def __init__(self, status_code=502):
        self.status_code = status_code


def allowed(user):
    return bool(user.is_authenticated and (user.profile.is_archive or user.profile.is_pro))


def split_url(url):
    if url.startswith("//"):
        url = "https:" + url
    elif not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", url):
        url = "https://" + url
    return urlsplit(url)


def feed_url(url):
    """Return a credential-free HTTPS address, preserving the publisher's path and query."""
    if not url or not url.isprintable() or "\\" in url or any(c.isspace() for c in url):
        return None
    try:
        parts = split_url(url)
        if parts.scheme != "https" or not parts.hostname or "%" in parts.hostname or parts.port == 0:
            return None
    except ValueError:
        return None
    return parts._replace(netloc=parts.netloc.rsplit("@", 1)[-1], fragment="").geturl()


def subscription_input(url, credentials):
    """Keep ordinary feed and social handles on the existing discovery path."""
    if credentials is None and ("@" not in (url or "") or url.startswith(("@", "newsletter:"))):
        return url, None
    try:
        parts = split_url(url)
        if parts.username is not None:
            if credentials is not None:
                raise FeedAuthenticationRequired
            credentials = {
                "type": "basic",
                "username": unquote(parts.username, errors="strict"),
                "secret": unquote(parts.password or "", errors="strict"),
            }
    except ValueError:
        raise FeedAuthenticationRequired from None
    if credentials is None:
        return url, None
    address = feed_url(url)
    if not address:
        raise FeedAuthenticationRequired
    auth_headers(credentials)
    return address, credentials


# feed_auth.py: disallow routing, method overrides, hop-by-hop and framing fields,
# including the X-Forwarded-* and X-Original-* families.
RESERVED_HEADER_PARTS = set(
    "host connection length transfer encoding te trailer upgrade expect proxy keepalive keep "
    "forwarded forward origin via method override rewrite original url uri ip referer range sec "
    "content cookie agent accept".split()
)


def auth_headers(credentials):
    if not isinstance(credentials, dict):
        raise FeedAuthenticationRequired
    kind = credentials.get("type")
    username = credentials.get("username", "")
    secret = credentials.get("secret", "")
    name = credentials.get("header", "")
    if not all(isinstance(v, str) and v.isprintable() for v in (username, secret, name)):
        raise FeedAuthenticationRequired
    if kind == "basic" and username.strip() and ":" not in username:
        encoded = base64.b64encode(f"{username}:{secret}".encode()).decode("ascii")
        return {"Authorization": "Basic " + encoded}
    if not secret or not secret.isascii() or secret != secret.strip():
        raise FeedAuthenticationRequired
    if kind == "bearer" and re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", secret):
        return {"Authorization": "Bearer " + secret}
    if kind == "cookie" and re.match(r"[^=;\s]+=", secret):
        return {"Cookie": secret}
    if kind == "header" and re.fullmatch(r"[A-Za-z][A-Za-z0-9-]*", name):
        if RESERVED_HEADER_PARTS.isdisjoint(name.lower().split("-")):
            return {name: secret}
    raise FeedAuthenticationRequired


def fetch(url, credentials):
    if feed_url(url) != url:
        raise FeedAuthenticationRequired
    headers = auth_headers(credentials)
    # feed_auth.py: keep private URLs out of HTTP breadcrumbs. Explicit auth
    # prevents requests from loading server .netrc credentials over our headers.
    try:
        with sentry_sdk.Hub():
            response = safe_requests_get(
                url,
                headers=headers,
                auth=lambda request: request,
                allow_redirects=False,
                proxies={"https": "", "all": ""},
                timeout=10,
            )
    except requests.RequestException:
        raise FeedFetchError from None
    if response.status_code in (401, 403):
        raise FeedAuthenticationRequired
    if response.status_code != 200:
        raise FeedFetchError(429 if response.status_code == 429 else 502)
    body = response.content
    content_type = "application/xml"
    if body.lstrip().startswith(b"{"):
        # utils/json_fetcher.py converts JSON Feed locally. Never pass the private
        # URL as a fallback link or include it in a parser error.
        try:
            atom = JSONFetcher(None).fetch("https://" + urlsplit(url).netloc, response, require_feed=True)
        except (AttributeError, KeyError, OverflowError, TypeError, ValueError):
            raise FeedFetchError from None
        if not atom:
            raise FeedFetchError
        body = atom.encode()
        content_type += "; charset=utf-8"
    elif re.search(r";\s*charset\s*=", response.headers.get("Content-Type", ""), re.I):
        # feed_auth.py: let XML declare its encoding when the publisher omits the
        # charset. Requests otherwise assumes ISO-8859-1 for text/xml.
        charset = requests.utils.get_encoding_from_headers(response.headers)
        if charset and re.fullmatch(r"[A-Za-z0-9._-]+", charset):
            content_type += f"; charset={charset}"
    # feed_auth.py: resolve relative links without copying a private query or
    # response headers into the parsed feed.
    base = urlsplit(url)._replace(query="", fragment="").geturl()
    parsed = feedparser.parse(
        BytesIO(body), response_headers={"content-location": base, "content-type": content_type}
    )
    parsed.pop("headers", None)
    if not parsed.version.startswith(("atom", "rss")):
        raise FeedFetchError
    return parsed


def private_address(user_id, url):
    owner = salted_hmac("newsblur.feed_auth.owner", f"{user_id}:{url}", algorithm="sha256").hexdigest()
    return PREFIX + owner


def credential_cipher(subscription):
    key = salted_hmac(
        "newsblur.feed_auth.credentials", f"{subscription.user_id}:{subscription.feed_id}", algorithm="sha256"
    )
    return Fernet(base64.urlsafe_b64encode(key.digest()))


def decrypt_credentials(access, feed):
    if not access or access.subscription.feed_id != feed.pk:
        return None
    try:
        payload = json.loads(
            credential_cipher(access.subscription).decrypt(bytes(access.encrypted_credentials))
        )
    except (InvalidToken, ValueError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("credentials"), dict):
        return None
    url = payload.get("url")
    if not isinstance(url, str) or feed.feed_address != private_address(access.subscription.user_id, url):
        return None
    return payload


def _move_feed_settings(user_id, old_feed_id, new_feed_id):
    from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
    from apps.reader.models import MCustomFeedIcon

    MUserFeedNotification.switch_feed(new_feed_id, old_feed_id, user_id=user_id)
    MUserClassifierNotification.switch_feed(new_feed_id, old_feed_id, user_id=user_id)
    icon = MCustomFeedIcon.get_feed_icon(user_id, old_feed_id)
    if icon:
        if MCustomFeedIcon.get_feed_icon(user_id, new_feed_id):
            icon.delete()
        else:
            icon.update(set__feed_id=new_feed_id, set__updated_at=datetime.datetime.now())


def remove_login(user, feed_id):
    from apps.reader.models import FeedCredential, UserSubscription
    from apps.rss_feeds.models import MStory, feed_write_lock, renew_merge_feeds_locks
    from apps.search.models import SearchStory

    if not user.subscriptions.filter(feed_id=feed_id, feed__feed_address__startswith=PREFIX).exists():
        return False
    # feed_auth.py: a writer that finished downloading before removal must not put the
    # stories back. Hold the same lock as ProcessFeed until the credential deletion commits.
    with feed_write_lock(feed_id, blocking_timeout=5) as feed, transaction.atomic():
        if not feed or feed.pk != feed_id or not feed.is_authenticated_feed:
            return False
        subscription = UserSubscription.objects.select_for_update().filter(user=user, feed=feed).first()
        if not subscription or not FeedCredential.objects.filter(subscription=subscription).exists():
            return False
        # feed_auth.py: private feeds never enter Discover. Delete the search documents by
        # hash in batches, including documents that aren't visible to search yet. Saved
        # stories have their own collection and index.
        stories = MStory.objects(story_feed_id=feed_id)
        while True:
            hashes = list(stories.only("story_hash").scalar("story_hash").limit(500))
            if not hashes:
                break
            renew_merge_feeds_locks()
            result = SearchStory.ES().bulk(
                index=SearchStory.index_name(),
                body=[{"delete": {"_id": story_hash}} for story_hash in hashes],
                refresh=True,
            )
            if any(item["delete"].get("error") for item in result["items"]):
                return False
            renew_merge_feeds_locks()
            stories.filter(story_hash__in=hashes).delete()
        cache = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        manual_key = f"uU:{user.pk}:{feed_id}"
        manual = cache.zrange(manual_key, 0, -1)
        with cache.pipeline() as pipeline:
            if manual:
                pipeline.zrem(f"uU:{user.pk}", *manual)
            pipeline.delete(
                manual_key,
                f"zU:{user.pk}:{feed_id}",
                f"zUP:{user.pk}:{feed_id}",
                f"F:{feed_id}",
                f"zF:{feed_id}",
            )
            pipeline.execute()
        FeedCredential.objects.filter(subscription=subscription).delete()
        UserSubscription.objects.filter(pk=subscription.pk).update(
            unread_count_positive=0,
            unread_count_neutral=0,
            unread_count_negative=0,
            needs_unread_recalc=False,
        )
    return True


def _login_version(access):
    return hashlib.sha256(bytes(access.encrypted_credentials)).hexdigest() if access else None


def current_login(feed, parsed):
    from apps.reader.models import FeedCredential

    access = FeedCredential.objects.filter(subscription__feed=feed).first()
    return access is not None and parsed.get("_login_version") == _login_version(access)


def subscribe(user, url, credentials, active, existing=None):
    from apps.reader.models import FeedCredential, UserSubscription
    from apps.rss_feeds.models import Feed

    if not allowed(user):
        raise FeedAuthenticationRequired
    previous_access = None
    if existing is not None:
        if existing.user_id != user.pk:
            raise FeedAuthenticationRequired
        if existing.feed.is_authenticated_feed:
            previous_access = getattr(existing, "feedcredential", None)
            if previous_access:
                payload = decrypt_credentials(previous_access, existing.feed)
                if url or not payload:
                    raise FeedAuthenticationRequired
                url = payload["url"]
            else:
                url = feed_url(url)
                if not url or private_address(user.pk, url) != existing.feed.feed_address:
                    raise FeedAuthenticationRequired
        elif not url or url != existing.feed.feed_address:
            raise FeedAuthenticationRequired
    parsed = fetch(url, credentials)
    origin = "https://" + urlsplit(url).netloc

    # feed_auth.py: serialize concurrent adds after the HTTP call. Re-adding the
    # same address rotates the credentials without changing this reader's feed id.
    with transaction.atomic():
        User.objects.select_for_update().get(pk=user.pk)
        feed, created = Feed.objects.get_or_create(
            feed_address=private_address(user.pk, url),
            defaults=dict(feed_link=origin, feed_address_locked=True, feed_link_locked=True),
        )
        if created:
            feed.branch_from_feed = feed
            feed.save(update_fields=["branch_from_feed"])
        if existing is None:
            subscription, new = UserSubscription.objects.get_or_create(
                user=user, feed=feed, defaults=dict(needs_unread_recalc=True, active=active)
            )
        else:
            # feed_auth.py: don't resurrect or move a changed subscription after the HTTP request.
            subscription = (
                UserSubscription.objects.select_for_update()
                .filter(
                    pk=existing.pk,
                    user=user,
                    feed=existing.feed,
                    feed__feed_address=existing.feed.feed_address,
                )
                .first()
            )
            if not subscription:
                raise FeedAuthenticationRequired
            if existing.feed.is_authenticated_feed:
                current = getattr(subscription, "feedcredential", None)
                if _login_version(current) != _login_version(previous_access):
                    raise FeedAuthenticationRequired
            if subscription.feed_id != feed.pk:
                subscription.switch_feed(feed, existing.feed)
                subscription = UserSubscription.objects.get(user=user, feed=feed)
                transaction.on_commit(partial(_move_feed_settings, user.pk, existing.feed_id, feed.pk))
            new = False
        fields = {"type", "secret"}
        if credentials["type"] == "basic":
            fields.add("username")
        elif credentials["type"] == "header":
            fields.add("header")
        login = {key: credentials[key] for key in fields if key in credentials}
        payload = json.dumps({"url": url, "credentials": login}).encode()
        access, _ = FeedCredential.objects.update_or_create(
            subscription=subscription,
            defaults={"encrypted_credentials": credential_cipher(subscription).encrypt(payload)},
        )
    parsed["_login_version"] = _login_version(access)
    subscription.feed = feed.update(fpf=parsed) or feed
    return subscription, new


def refresh(feed):
    from apps.reader.models import FeedCredential

    access = (
        FeedCredential.objects.select_related("subscription__user__profile")
        .filter(subscription__feed=feed)
        .first()
    )
    if not access or not allowed(access.subscription.user):
        return None
    payload = decrypt_credentials(access, feed)
    if not payload:
        return None
    parsed = fetch(payload["url"], payload["credentials"])
    parsed["_login_version"] = _login_version(access)
    return parsed
