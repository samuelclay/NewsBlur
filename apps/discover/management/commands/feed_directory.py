"""Manage the directory credential and check a bounded batch of publisher homepages."""

import hashlib
import secrets
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Exists, OuterRef
from django.utils import timezone

from apps.describe.web_preview import read_response
from apps.discover.feed_directory import (
    catalog,
    directory_url,
    eligible_feeds,
    public_host,
)
from apps.discover.models import FeedDirectoryAccess, VerifiedFeed


def advertised_feeds(host):
    # feed_directory.py: only the publisher's own public homepage can vouch
    # for an address. Never request a subscriber URL or send reader cookies.
    homepage = f"https://{host}/"
    response, body = read_response(
        homepage, time.monotonic() + 10, headers={"User-Agent": "NewsBlur Feed Finder"}, max_bytes=512 * 1024
    )
    if not body or response.status_code != 200 or response.url != homepage:
        return set()
    head = BeautifulSoup(body, "lxml").head
    if not head:
        return set()
    base = head.find("base", href=True)
    try:
        origin = urljoin(homepage, base["href"]) if base else homepage
        return {
            urljoin(origin, link["href"])
            for link in head.find_all("link", rel="alternate", href=True)
            if link.get("type", "").lower() in ("application/atom+xml", "application/rss+xml")
        }
    except ValueError:
        return set()


class Command(BaseCommand):
    help = "Issue a new directory link (invalidates the old one), revoke access, or verify a batch of non-catalog feeds."

    def add_arguments(self, parser):
        parser.add_argument("action", choices=("issue", "revoke", "verify"))
        parser.add_argument("--after-id", type=int, default=0, help="Resume verification after this feed ID.")
        parser.add_argument("--limit", type=int, default=100, help="Maximum candidate feeds to check.")

    def handle(self, *args, **options):
        if options["action"] == "issue":
            token = secrets.token_urlsafe(32)
            FeedDirectoryAccess.objects.update_or_create(
                pk=1, defaults={"token_digest": hashlib.sha256(token.encode()).hexdigest()}
            )
            self.stdout.write(directory_url(token))
        elif options["action"] == "revoke":
            FeedDirectoryAccess.objects.filter(pk=1).delete()
        else:
            self.verify(options["after_id"], options["limit"])

    def verify(self, after_id, limit):
        if after_id < 0 or not 1 <= limit <= 1000:
            raise CommandError("Use a nonnegative --after-id and a --limit from 1 to 1000.")
        candidates = (
            eligible_feeds()
            .filter(pk__gt=after_id)
            .exclude(Exists(catalog().filter(feed_url=OuterRef("feed_address"))))
            .order_by("pk")
            .values_list("pk", "feed_address")[:limit]
        )
        checked = verified = 0
        by_host = {}
        for feed_id, address in candidates:
            checked += 1
            after_id = feed_id
            host = public_host(address)
            if not host:
                continue
            if host not in by_host:
                by_host[host] = advertised_feeds(host)
            if address in by_host[host]:
                VerifiedFeed.objects.update_or_create(
                    feed_url=address, defaults={"verified_at": timezone.now()}
                )
                verified += 1
            else:
                VerifiedFeed.objects.filter(feed_url=address).delete()
        self.stdout.write(
            f"Scanned {checked} candidates, verified {verified}. Resume with --after-id={after_id}"
        )
