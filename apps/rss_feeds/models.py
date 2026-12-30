"""RSS feed and story models: Feed (PostgreSQL), MStory (MongoDB), and feed page/icon storage.

Feed stores feed metadata and scheduling in PostgreSQL. MStory stores story
content in MongoDB. Additional models handle feed pages, favicons, fetch
history, and duplicate feed detection.
"""

import base64
import contextlib
import csv
import datetime
import difflib
import hashlib
import html
import math
import os
import pickle
import random
import re
import threading
import time
import urllib.parse
import uuid
import zlib
from collections import defaultdict
from operator import itemgetter

import bson
import mongoengine as mongo
import numpy as np
import pymongo
import redis
import requests
from bs4 import BeautifulSoup
from bson.objectid import ObjectId
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.sites.models import Site
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, models, transaction
from django.db.models.query import QuerySet
from django.db.utils import DatabaseError
from django.template.defaultfilters import slugify
from django.urls import reverse
from django.utils.encoding import DjangoUnicodeDecodeError, smart_bytes, smart_str
from mongoengine.errors import ValidationError
from mongoengine.queryset import NotUniqueError, OperationError, Q
from redis.exceptions import LockError, RedisError

from apps.reader import feed_auth
from apps.rss_feeds.tasks import (
    MERGE_FEEDS_QUEUED_TOKEN_HEADER,
    MERGE_FEEDS_TIME_LIMIT_SECONDS,
    IndexDiscoverStories,
    MergeFeeds,
    PushFeeds,
    ScheduleCountTagsForUser,
    UpdateFeeds,
)
from apps.rss_feeds.text_importer import TextImporter, is_google_consent_text, is_google_news_url
from apps.search.models import DiscoverStory, SearchFeed, SearchStory
from apps.statistics.rstats import RStats
from utils import feedfinder_forman, feedfinder_pilgrim
from utils import json_functions as json
from utils import log as logging
from utils import urlnorm
from utils.analytics_degradation import skip_when_analytics_down
from utils.db_functions import mongo_max_replication_lag
from utils.feed_functions import (
    TimeoutError,
    is_openrss_feed_address,
    is_youtube_feed_address,
    levenshtein_distance,
    relative_timesince,
    rewrite_openrss_to_feed_address,
    seconds_timesince,
    strip_underscore_from_feed_address,
    timelimit,
)
from utils.feedfinder_forman import FeedAuthenticationRequired, check_feed_auth
from utils.fields import AutoOneToOneField
from utils.reddit_fetcher import (
    KIND_PERSONAL_RSS,
    RedditFetcher,
    canonical_reddit_feed_url,
    is_reddit_address,
    reddit_fetch_floor_minutes,
    reddit_listing_case_variant_url,
)
from utils.story_functions import (
    create_imageproxy_signed_url,
    flatten_tumblr_reblogs,
    htmldiff,
    prep_for_search,
    strip_comments,
    strip_comments__lxml,
    strip_tags,
)
from utils.twitter_fetcher import (
    canonical_x_user_url,
    extract_x_username,
    is_x_host,
    legacy_x_user_urls,
    twitter_fetch_floor_minutes,
)
from utils.url_safety import UnsafeUrlError, safe_requests_get, validate_public_url
from vendor.timezones.utilities import localtime_for_timezone

ENTRY_NEW, ENTRY_UPDATED, ENTRY_SAME, ENTRY_ERR = list(range(4))
# Mongo rejects any document over 16MB, and a single story carries up to five of these
# text blobs, so no one of them may exceed 2MB. A multi-megabyte story is broken scraped
# content and not an article, so cutting it down is safe. apps/rss_feeds/models.py
MAX_STORY_CONTENT_BYTES = 2 * 1024 * 1024
# Feed.task_feeds marks and publishes feeds this many at a time, which caps how many feeds a
# failed publish can leave counted as tasked without a fetch. apps/rss_feeds/models.py
TASK_FEEDS_CHUNK_SIZE = 100
# Feed.story_retention never keeps fewer stories than this (its no-reads cap), so a feed holding
# no more than this has nothing to trim. apps/rss_feeds/models.py
FEWEST_STORIES_KEPT = 10


def truncate_story_content(content_bytes, max_bytes=MAX_STORY_CONTENT_BYTES):
    """
    Cut UTF-8 encoded `content_bytes` down to at most `max_bytes` and decode it.

    The character straddling the cut is kept whole rather than left half-encoded, so
    the result can run a byte or two short of the cap. apps/rss_feeds/models.py
    """
    if len(content_bytes) <= max_bytes:
        return smart_str(content_bytes)

    truncated_bytes = content_bytes[:max_bytes]
    try:
        return truncated_bytes.decode("utf-8")
    except UnicodeDecodeError as error:
        boundary_end = max_bytes
        while boundary_end < len(content_bytes) and content_bytes[boundary_end] & 0xC0 == 0x80:
            boundary_end += 1
        boundary_character = content_bytes[error.start : boundary_end]
        prefix_bytes = content_bytes[: max_bytes - len(boundary_character)]

        return prefix_bytes.decode("utf-8", errors="ignore") + boundary_character.decode("utf-8")


class Feed(models.Model):
    # The original page stops being fetched, and the stored copy is deleted, this long after
    # the Original view was last opened.
    ORIGINAL_PAGE_UNUSED_DAYS = 30

    feed_address = models.URLField(max_length=764, db_index=True)
    feed_address_locked = models.BooleanField(default=False, blank=True, null=True)
    feed_link = models.URLField(max_length=1000, default="", blank=True, null=True)
    feed_link_locked = models.BooleanField(default=False)
    hash_address_and_link = models.CharField(max_length=64, unique=True)
    feed_title = models.CharField(max_length=255, default="[Untitled]", blank=True, null=True)
    is_push = models.BooleanField(default=False, blank=True, null=True)
    active = models.BooleanField(default=True, db_index=True)
    num_subscribers = models.IntegerField(default=-1)
    active_subscribers = models.IntegerField(default=-1, db_index=True)
    premium_subscribers = models.IntegerField(default=-1)
    archive_subscribers = models.IntegerField(default=0, null=True, blank=True)
    pro_subscribers = models.IntegerField(default=0, null=True, blank=True)
    active_premium_subscribers = models.IntegerField(default=-1)
    # PROTECT, not CASCADE: deleting a feed must never delete the feeds branched from it.
    # With CASCADE, merge_feeds deleting a stale parent took its live https branches and
    # every subscription on them (forum #13830). Not SET_NULL either: a null parent is what
    # marks a feed as public in discovery (apps/discover/views.py), and a branch can be a
    # reader's private URL. A parent with branches must be merged (merge_feeds re-parents
    # them) rather than deleted outright. apps/rss_feeds/models.py
    branch_from_feed = models.ForeignKey(
        "Feed", blank=True, null=True, db_index=True, on_delete=models.PROTECT
    )
    last_update = models.DateTimeField(db_index=True)
    next_scheduled_update = models.DateTimeField()
    last_story_date = models.DateTimeField(null=True, blank=True)
    fetched_once = models.BooleanField(default=False)
    known_good = models.BooleanField(default=False)
    has_feed_exception = models.BooleanField(default=False, db_index=True)
    has_page_exception = models.BooleanField(default=False, db_index=True)
    has_page = models.BooleanField(default=True)
    # When the Original view was last opened. The fetcher only fetches and stores the
    # original page while this is recent, see is_original_page_in_use.
    page_last_read_date = models.DateTimeField(null=True, blank=True)
    exception_code = models.IntegerField(default=0)
    errors_since_good = models.IntegerField(default=0)
    min_to_decay = models.IntegerField(default=0)
    days_to_trim = models.IntegerField(default=90)
    creation = models.DateField(auto_now_add=True)
    etag = models.CharField(max_length=255, blank=True, null=True)
    last_modified = models.DateTimeField(null=True, blank=True)
    stories_last_month = models.IntegerField(default=0)
    average_stories_per_month = models.IntegerField(default=0)
    last_load_time = models.IntegerField(default=0)
    favicon_color = models.CharField(max_length=6, null=True, blank=True)
    favicon_not_found = models.BooleanField(default=False)
    s3_page = models.BooleanField(default=False, blank=True, null=True)
    s3_icon = models.BooleanField(default=False, blank=True, null=True)
    search_indexed = models.BooleanField(default=None, null=True, blank=True)
    discover_indexed = models.BooleanField(default=None, null=True, blank=True)
    fs_size_bytes = models.BigIntegerField(null=True, blank=True)
    archive_count = models.IntegerField(null=True, blank=True)
    similar_feeds = models.ManyToManyField(
        "self", related_name="feeds_by_similarity", symmetrical=False, blank=True
    )
    is_forbidden = models.BooleanField(blank=True, null=True)
    date_forbidden = models.DateTimeField(blank=True, null=True)

    class Meta:
        db_table = "feeds"
        ordering = ["feed_title"]
        indexes = [
            models.Index(fields=["is_forbidden"], name="feeds_is_forbidden_idx"),
            models.Index(fields=["feed_link"], name="feeds_feed_link_idx"),
        ]
        # unique_together=[('feed_address', 'feed_link')]

    def __str__(self):
        if not self.feed_title:
            self.feed_title = "[Untitled]"
            self.save()
        return "%s%s: %s - %s/%s/%s/%s/%s %s stories (%s bytes)" % (
            self.pk,
            (" [B: %s]" % self.branch_from_feed_id if self.branch_from_feed_id else ""),
            self.feed_title,
            self.num_subscribers,
            self.active_subscribers,
            self.active_premium_subscribers,
            self.archive_subscribers,
            self.pro_subscribers,
            self.archive_count,
            self.fs_size_bytes,
        )

    @property
    def title(self):
        title = self.feed_title or "[Untitled]"
        if self.active_premium_subscribers >= 1:
            title = "%s*" % title[:29]
        return title

    @property
    def log_title(self):
        return self.__str__()

    @property
    def permalink(self):
        return "%s/site/%s/%s" % (settings.NEWSBLUR_URL, self.pk, slugify(self.feed_title.lower()[:50]))

    @property
    def favicon_url(self):
        if settings.BACKED_BY_AWS["icons_on_s3"] and self.s3_icon and not self.is_youtube_feed:
            return "https://s3.amazonaws.com/%s/%s.png" % (settings.S3_ICONS_BUCKET_NAME, self.pk)
        return reverse("feed-favicon", kwargs={"feed_id": self.pk})

    @property
    def favicon_url_fqdn(self):
        if settings.BACKED_BY_AWS["icons_on_s3"] and self.s3_icon and not self.is_youtube_feed:
            return self.favicon_url
        return "https://%s%s" % (Site.objects.get_current().domain, self.favicon_url)

    @property
    def s3_pages_key(self):
        return "%s.gz.html" % self.pk

    @property
    def s3_icons_key(self):
        return "%s.png" % self.pk

    @property
    def unread_cutoff(self):
        if self.archive_subscribers and self.archive_subscribers > 0:
            return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD_ARCHIVE)
        if self.premium_subscribers > 0:
            return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD)

        return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD_FREE)

    @classmethod
    def days_of_story_hashes_for_feed(cls, feed_id):
        try:
            feed = cls.objects.only("archive_subscribers").get(pk=feed_id)
            return feed.days_of_story_hashes
        except cls.DoesNotExist:
            return settings.DAYS_OF_STORY_HASHES

    @property
    def days_of_story_hashes(self):
        if self.archive_subscribers and self.archive_subscribers > 0:
            return settings.DAYS_OF_STORY_HASHES_ARCHIVE
        return settings.DAYS_OF_STORY_HASHES

    @property
    def story_hashes_in_unread_cutoff(self):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        current_time = int(time.time() + 60 * 60 * 24)
        unread_cutoff = self.unread_cutoff.strftime("%s")
        story_hashes = r.zrevrangebyscore("zF:%s" % self.pk, current_time, unread_cutoff)

        return story_hashes

    @classmethod
    def generate_hash_address_and_link(cls, feed_address, feed_link):
        if not feed_address:
            feed_address = ""
        if not feed_link:
            feed_link = ""
        return hashlib.sha1((feed_address + feed_link).encode(encoding="utf-8")).hexdigest()

    @property
    def is_newsletter(self):
        return self.feed_address.startswith("newsletter:") or self.feed_address.startswith(
            "http://newsletter:"
        )

    @property
    def is_webfeed(self):
        return self.feed_address.startswith("webfeed:")

    @property
    def is_page_watcher(self):
        return bool(self.feed_address) and self.feed_address.startswith("pagewatch://")

    @property
    def is_authenticated_feed(self):
        return self.feed_address.startswith(feed_auth.PREFIX)

    @property
    def is_youtube_feed(self):
        return is_youtube_feed_address(self.feed_address)

    @property
    def is_google_news_feed(self):
        return "news.google.com" in self.feed_address

    @property
    def is_private_branch(self):
        """A feed branched from another is a reader's own copy and can carry a personal URL
        (an access token in the address, a private page as the link), so logs name it by id
        and the merge inventory keeps its address out of the task log.
        apps/rss_feeds/models.py"""
        return bool(self.branch_from_feed_id)

    @property
    def is_branch_of_another_feed(self):
        """False for the old feeds whose branch_from_feed is themselves: nothing stands above
        them, so a merge treats them as unbranched. is_private_branch still counts them, which
        keeps their addresses out of the logs. apps/rss_feeds/models.py"""
        return bool(self.branch_from_feed_id) and self.branch_from_feed_id != self.pk

    @property
    def loggable_address(self):
        return "private feed %s address" % self.pk if self.is_private_branch else self.feed_address

    @property
    def loggable_link(self):
        return "private feed %s link" % self.pk if self.is_private_branch else self.feed_link

    @property
    def is_bluesky_feed(self):
        return "bsky.app/profile/" in self.feed_address

    @property
    def is_daily_briefing(self):
        return self.feed_address.startswith("daily-briefing:")

    @property
    def is_timeless(self):
        return self.feed_address.startswith("timeless:")

    def canonical(self, full=False, include_favicon=True, include_similar=True):
        feed = {
            "id": self.pk,
            "feed_title": self.feed_title,
            "feed_address": self.feed_address,
            "feed_link": self.feed_link,
            "num_subscribers": self.num_subscribers,
            "updated": relative_timesince(self.last_update),
            "updated_seconds_ago": seconds_timesince(self.last_update),
            "fs_size_bytes": self.fs_size_bytes,
            "archive_count": self.archive_count,
            "last_story_date": self.last_story_date.isoformat() if self.last_story_date else None,
            "last_story_seconds_ago": seconds_timesince(self.last_story_date),
            "stories_last_month": self.stories_last_month,
            "average_stories_per_month": self.average_stories_per_month,
            "min_to_decay": self.min_to_decay,
            "subs": self.num_subscribers,
            "is_push": self.is_push,
            "is_newsletter": self.is_newsletter,
            "is_authenticated_feed": self.is_authenticated_feed,
            "is_webfeed": self.is_webfeed,
            "is_daily_briefing": self.is_daily_briefing,
            "fetched_once": self.fetched_once,
            "search_indexed": self.search_indexed,
            "discover_indexed": self.discover_indexed,
            "not_yet_fetched": not self.fetched_once,  # Legacy. Doh.
            "favicon_color": self.favicon_color,
            "favicon_fade": self.favicon_fade(),
            "favicon_border": self.favicon_border(),
            "favicon_text_color": self.favicon_text_color(),
            "favicon_fetching": self.favicon_fetching,
            "favicon_url": self.favicon_url,
            "s3_page": self.s3_page,
            "s3_icon": self.s3_icon,
            "disabled_page": not self.has_page,
        }
        # apps/rss_feeds/models.py: one query per feed, so a caller serializing a list it never shows
        # similar feeds for (apps/describe/models.py hydrate_results) can leave it out.
        if include_similar:
            feed["similar_feeds"] = [f["pk"] for f in self.similar_feeds.values("pk")]

        if include_favicon:
            try:
                feed_icon = MFeedIcon.objects.get(feed_id=self.pk)
                feed["favicon"] = feed_icon.data
            except MFeedIcon.DoesNotExist:
                pass
        if self.has_page_exception or self.has_feed_exception:
            feed["has_exception"] = True
            feed["exception_type"] = "feed" if self.has_feed_exception else "page"
            feed["exception_code"] = self.exception_code
        elif full:
            feed["has_exception"] = False
            feed["exception_type"] = None
            feed["exception_code"] = self.exception_code

        if full:
            feed["average_stories_per_month"] = self.average_stories_per_month
            feed["tagline"] = self.data.feed_tagline
            feed["feed_tags"] = json.decode(self.data.popular_tags) if self.data.popular_tags else []
            feed["feed_authors"] = json.decode(self.data.popular_authors) if self.data.popular_authors else []

        return feed

    def save(self, *args, **kwargs):
        if kwargs.get("force_update") and not self.pk:
            logging.debug(" ---> ~FRFeed.save(force_update=True) with no pk, skipping")
            return
        if not self.last_update:
            self.last_update = datetime.datetime.utcnow()
        if not self.next_scheduled_update:
            self.next_scheduled_update = datetime.datetime.utcnow()
        self.fix_google_alerts_urls()

        feed_address = self.feed_address or ""
        feed_link = self.feed_link or ""
        self.hash_address_and_link = self.generate_hash_address_and_link(feed_address, feed_link)

        max_feed_title = Feed._meta.get_field("feed_title").max_length
        if len(self.feed_title) > max_feed_title:
            self.feed_title = self.feed_title[:max_feed_title]
        max_feed_address = Feed._meta.get_field("feed_address").max_length
        if len(feed_address) > max_feed_address:
            self.feed_address = feed_address[:max_feed_address]
        max_feed_link = Feed._meta.get_field("feed_link").max_length
        if len(feed_link) > max_feed_link:
            self.feed_link = feed_link[:max_feed_link]

        parking_hash = None
        try:
            # The parking-marker lookup and the row write are one transaction, and the lookup
            # locks the row: restore_merged_feed's parking UPDATE waits for a save that read
            # the row before the marker was there, and a save that starts after the marker is
            # committed sees it. Either way the marker survives the save.
            with transaction.atomic():
                exists, parking_hash, parked_parent_id = self.row_on_disk(kwargs.get("update_fields"))
                if not exists:
                    # The row went away while this instance was held: a merge folded the feed
                    # into another one (restore_merged_feed folding in a parked feed, say). A
                    # plain save would insert the deleted id again, and the next fetch would
                    # find that row instead of the survivor and write stories to a feed whose
                    # readers have moved on. Follow the merge's redirect instead.
                    survivor = Feed.get_by_id(self.pk)
                    logging.debug(
                        " ***> Feed %s was deleted while a save was pending, %s"
                        % (
                            self.pk,
                            "following its redirect to %s" % survivor.pk if survivor else "no redirect",
                        )
                    )
                    return survivor
                if parking_hash:
                    # restore_merged_feed parked this row while it brings the original feed
                    # back. The marker stays through every save, an address change included
                    # (a redirect or the Open RSS migration the fetcher saves from outside the
                    # merge lock): recomputed from a new address nobody holds, the hash would
                    # save cleanly and the fold-in would delete this feed's stories instead of
                    # moving them. The row is folded into its restore target below.
                    self.hash_address_and_link = parking_hash
                    # The parent restore_merged_feed gave the parked copy is what keeps its
                    # address out of the merge logs; an instance loaded before the parking
                    # still carries the old (empty) one and must not write it back.
                    self.branch_from_feed_id = parked_parent_id
                    self._state.fields_cache.pop("branch_from_feed", None)
                super(Feed, self).save(*args, **kwargs)
        except IntegrityError as e:
            logging.debug(" ---> ~FRFeed save collision (%s), checking dupe hash..." % e)
            feed_address = self.feed_address or ""
            feed_link = self.feed_link or ""
            hash_address_and_link = self.generate_hash_address_and_link(feed_address, feed_link)
            logging.debug(" ---> ~FRNo dupes, checking hash collision: %s" % hash_address_and_link)
            duplicate_feeds = Feed.objects.filter(hash_address_and_link=hash_address_and_link)

            if not duplicate_feeds:
                duplicate_feeds = Feed.objects.filter(
                    feed_address=self.feed_address, feed_link=self.feed_link
                )
            if not duplicate_feeds:
                # Feed has been deleted. Just ignore it.
                logging.debug(
                    " ***> Changed to: %s - %s: %s" % (self.feed_address, self.feed_link, duplicate_feeds)
                )
                logging.debug(" ***> [%-30s] Feed deleted (%s)." % (self.log_title[:30], self.pk))
                return

            for duplicate_feed in duplicate_feeds:
                if duplicate_feed.pk != self.pk:
                    logging.debug(
                        " ---> ~FRFound different feed (%s), merging %s in..." % (duplicate_feeds[0], self.pk)
                    )
                    feed = Feed.get_by_id(merge_feeds(duplicate_feeds[0].pk, self.pk))
                    return feed
            else:
                logging.debug(" ---> ~FRFeed is its own dupe? %s == %s" % (self, duplicate_feeds))
        except DatabaseError as e:
            logging.debug(
                " ---> ~FBFeed update failed, no change: %s / %s..." % (kwargs.get("update_fields", None), e)
            )
            pass

        if parking_hash:
            return self.fold_parked_feed_into_its_restore_target(parking_hash)

        return self

    def row_on_disk(self, update_fields=None):
        """Whether this feed's row still exists (True as well for a new instance that is
        about to be inserted), the restore-parked- placeholder it carries while
        restore_merged_feed brings the original feed back (or None), and the parent stored
        with that placeholder. Only
        looked up by a save that would write the hash column, since one with update_fields
        leaves it alone and fails harmlessly on a missing row. Locks the row for the rest of
        the save's transaction, whether or not it is parked, so a parking UPDATE cannot slip
        in between this lookup and the write. apps/rss_feeds/models.py"""
        if not self.pk or (update_fields is not None and "hash_address_and_link" not in update_fields):
            return True, None, None
        rows = list(
            Feed.objects.select_for_update()
            .filter(pk=self.pk)
            .values_list("hash_address_and_link", "branch_from_feed_id")
        )
        if not rows:
            # A new instance built with a chosen id (fixtures do this) is meant to be
            # inserted; only a row this instance was loaded from can have vanished.
            return self._state.adding, None, None
        stored_hash, stored_parent_id = rows[0]
        if stored_hash and stored_hash.startswith(RESTORE_PARKED_HASH_PREFIX):
            return True, stored_hash, stored_parent_id
        return True, None, None

    def fold_parked_feed_into_its_restore_target(self, parking_hash):
        """After a save of a parked row: fold it into the feed restore_merged_feed parked it
        for, named in the marker (restore-parked-<this id>-for-<target id>), the way the
        collision on the target's hash used to. The target is what this row's readers
        subscribed to, whatever address the row has redirected to since, so the holder of
        its current address is never the destination. When the target row is not there (a
        restore interrupted before it was recreated) the row stays parked for the rerun,
        which finds it by the same marker. apps/rss_feeds/models.py"""
        target_id = restore_target_from_parking_hash(parking_hash)
        if target_id and Feed.objects.filter(pk=target_id).exists():
            logging.debug(
                " ---> ~FRParked feed %s saved, folding it into restored feed %s..." % (self.pk, target_id)
            )
            return Feed.get_by_id(merge_feeds(target_id, self.pk))
        logging.debug(
            " ---> ~FRParked feed %s saved but restored feed %s is not back yet, leaving it parked"
            % (self.pk, target_id)
        )
        return self

    @classmethod
    def feed_holding_address(cls, feed_address, feed_link, exclude_ids=()):
        """The feed a save with this address and link collides with, looked up the way
        Feed.save does on its IntegrityError: the holder of the canonical hash first, and only
        when no row has it a feed carrying the exact address and link under a stale hash (a
        save with update_fields does not recompute the hash). Parking or merging the stale
        twin while another row still owns the hash would leave the collision in place.
        apps/rss_feeds/models.py"""
        holders = cls.feeds_holding_address(feed_address, feed_link, exclude_ids=exclude_ids)
        return holders[0] if holders else None

    @classmethod
    def feeds_holding_address(cls, feed_address, feed_link, exclude_ids=()):
        """Every feed a save with this address and link would collide with, the holder of the
        canonical hash first and then the feeds carrying the exact address and link under a
        stale hash, by id. A restore parks and folds in all of them: a stale twin left at
        the restored address would collide with the restored feed on its own next full save
        and, with more readers, merge the restored feed away. apps/rss_feeds/models.py"""
        canonical_hash = cls.generate_hash_address_and_link(feed_address or "", feed_link or "")
        by_hash = list(
            cls.objects.filter(hash_address_and_link=canonical_hash)
            .exclude(pk__in=exclude_ids)
            .order_by("pk")
        )
        seen = [feed.pk for feed in by_hash] + list(exclude_ids)
        by_address = list(
            cls.objects.filter(feed_address=feed_address, feed_link=feed_link)
            .exclude(pk__in=seen)
            .order_by("pk")
        )
        return by_hash + by_address

    @classmethod
    def index_all_for_search(cls, offset=0, subscribers=2):
        if not offset:
            SearchFeed.create_elasticsearch_mapping(delete=True)

        last_pk = cls.objects.latest("pk").pk
        for f in range(offset, last_pk, 10):
            print(
                " ---> {f} / {last_pk} ({pct}%)".format(
                    f=f, last_pk=last_pk, pct=str(float(f) / last_pk * 100)[:2]
                )
            )
            feeds = Feed.objects.filter(
                pk__in=range(f, f + 10), active=True, active_subscribers__gte=subscribers
            ).values_list("pk")
            for (feed_id,) in feeds:
                Feed.objects.get(pk=feed_id).index_feed_for_search()

    def index_feed_for_search(self):
        min_subscribers = 1
        if settings.DEBUG:
            min_subscribers = 0
        if (
            self.num_subscribers > min_subscribers
            and not self.is_authenticated_feed
            and not self.branch_from_feed_id
            and not self.is_newsletter
            and not self.is_webfeed
        ):
            SearchFeed.index(
                feed_id=self.pk,
                title=self.feed_title,
                address=self.feed_address,
                link=self.feed_link,
                num_subscribers=self.num_subscribers,
                content_vector=SearchFeed.generate_feed_content_vector(self.pk),
            )

    def index_stories_for_search(self, force=False):
        if self.search_indexed and not force:
            return

        # no_cache: an Archive feed's stories, content and all, must not accumulate in the
        # cursor's result cache while they are walked.
        stories = MStory.objects(story_feed_id=self.pk).no_cache()
        for story in stories:
            # Under a restore's locks this can walk a large feed; keep the leases, or stop.
            renew_merge_feeds_locks()
            story.index_story_for_search()

        self.search_indexed = True
        self.save()

    def index_stories_for_discover(self, force=False):
        if self.is_authenticated_feed:
            return False
        if self.discover_indexed and not force:
            return True

        if (self.archive_subscribers or 0) <= 0:
            # Repair a stale count once so new stories also pass the queue and worker
            # checks in apps/rss_feeds/models.py and apps/rss_feeds/tasks.py.
            archive_count = self.active_archive_subscriptions().count()
            if not archive_count:
                logging.debug(f" ---> ~FBNo premium archive subscribers, skipping discover index for {self}")
                return False
            Feed.objects.filter(pk=self.pk, archive_subscribers=self.archive_subscribers).update(
                archive_subscribers=archive_count
            )
            self.archive_subscribers = archive_count

        stories = MStory.objects(story_feed_id=self.pk).order_by("-story_date").no_cache()[:1000]
        for index, story in enumerate(stories):
            if index % 100 == 0:
                logging.debug(f" ---> ~FBIndexing discover story {index} in {self}")
            story.index_story_for_discover()

        self.discover_indexed = bool(Feed.objects.filter(pk=self.pk).update(discover_indexed=True))
        return self.discover_indexed

    def sync_redis(self, allow_skip_resync=False):
        return MStory.sync_feed_redis(self.pk, allow_skip_resync=allow_skip_resync)

    def expire_redis(self, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        r.expire("F:%s" % self.pk, self.days_of_story_hashes * 24 * 60 * 60)
        r.expire("zF:%s" % self.pk, self.days_of_story_hashes * 24 * 60 * 60)

    @classmethod
    def low_volume_feeds(cls, feed_ids, stories_per_month=30):
        try:
            stories_per_month = int(stories_per_month)
        except ValueError:
            stories_per_month = 30
        feeds = (
            Feed.objects.filter(pk__in=feed_ids, average_stories_per_month__lte=stories_per_month)
            .exclude(feed_address__startswith="daily-briefing:")
            .exclude(feed_address__startswith="timeless:")
            .only("pk")
        )

        return [f.pk for f in feeds]

    @classmethod
    def exclude_briefing_feeds(cls, feed_ids):
        """Exclude daily briefing feeds from a list of feed IDs."""
        if not feed_ids:
            return feed_ids
        briefing_ids = set(
            cls.objects.filter(pk__in=feed_ids, feed_address__startswith="daily-briefing:").values_list(
                "pk", flat=True
            )
        )
        if not briefing_ids:
            return feed_ids
        return [f for f in feed_ids if f not in briefing_ids]

    @classmethod
    def autocomplete(cls, prefix, limit=10, semantic=True):
        # Use hybrid search to combine text matching with semantic similarity
        # This returns both exact matches (e.g., "cooking" in title) and
        # semantically related feeds (e.g., "smitten kitchen" for "cooking").
        # A hostname lookup (see apps/discover/views.py) only needs the text
        # half, so semantic=False skips the embedding call.
        if semantic:
            results = SearchFeed.hybrid_query(prefix, max_results=limit)
        else:
            results = SearchFeed.query(prefix, max_results=limit)

        feed_ids = [result["_source"]["feed_id"] for result in results[:limit]]
        return feed_ids

    @classmethod
    def find_or_create(cls, feed_address, feed_link, defaults=None, **kwargs):
        feeds = cls.objects.filter(feed_address=feed_address, feed_link=feed_link)
        if feeds:
            return feeds[0], False

        if feed_link and feed_link.endswith("/"):
            feeds = cls.objects.filter(feed_address=feed_address, feed_link=feed_link[:-1])
            if feeds:
                return feeds[0], False

        try:
            feed = cls.objects.get(feed_address=feed_address, feed_link=feed_link)
            return feed, False
        except cls.DoesNotExist:
            feed = cls(**defaults)
            feed = feed.save()
            return feed, True

    @classmethod
    def merge_feeds(cls, *args, **kwargs):
        return merge_feeds(*args, **kwargs)

    def fix_google_alerts_urls(self):
        if self.feed_address.startswith("http://user/") and "/state/com.google/alerts/" in self.feed_address:
            match = re.match(r"http://user/(\d+)/state/com.google/alerts/(\d+)", self.feed_address)
            if match:
                user_id, alert_id = match.groups()
                self.feed_address = "http://www.google.com/alerts/feeds/%s/%s" % (user_id, alert_id)

    def set_is_forbidden(self):
        self.is_forbidden = True
        self.date_forbidden = datetime.datetime.now()

        return self.save()

    @classmethod
    def schedule_feed_fetches_immediately(cls, feed_ids, user_id=None):
        if settings.DEBUG:
            logging.info(
                " ---> ~SN~FMSkipping the scheduling immediate fetch of ~SB%s~SN feeds (in DEBUG)..."
                % len(feed_ids)
            )
            return

        if user_id:
            user = User.objects.get(pk=user_id)
            logging.user(user, "~SN~FMScheduling immediate fetch of ~SB%s~SN feeds..." % len(feed_ids))
        else:
            logging.debug(" ---> ~SN~FMScheduling immediate fetch of ~SB%s~SN feeds..." % len(feed_ids))

        if len(feed_ids) > 100:
            logging.debug(" ---> ~SN~FMFeeds scheduled: %s" % feed_ids)
        day_ago = datetime.datetime.now() - datetime.timedelta(days=1)
        feeds = Feed.objects.filter(pk__in=feed_ids)
        for feed in feeds:
            if feed.is_page_watcher:
                continue
            if feed.active_subscribers <= 0:
                feed.count_subscribers()
            if not feed.active or feed.next_scheduled_update < day_ago:
                feed.schedule_feed_fetch_immediately(verbose=False)

    @property
    def favicon_fetching(self):
        return bool(not (self.favicon_not_found or self.favicon_color))

    @classmethod
    def get_feed_by_url(self, *args, **kwargs):
        return self.get_feed_from_url(*args, **kwargs)

    @classmethod
    def get_feed_from_url(
        cls,
        url,
        create=True,
        aggressive=False,
        fetch=True,
        offset=0,
        user=None,
        interactive=False,
        max_stories=None,
    ):
        feed = None
        without_rss = False
        original_url = url

        if url and url.startswith("newsletter:"):
            try:
                return cls.objects.get(feed_address=url)
            except cls.MultipleObjectsReturned:
                return cls.objects.filter(feed_address=url)[0]
        if url and url.startswith("webfeed:"):
            try:
                return cls.objects.get(feed_address=url)
            except cls.MultipleObjectsReturned:
                return cls.objects.filter(feed_address=url)[0]
            except cls.DoesNotExist:
                return None
        x_username = extract_x_username(url) if url else None
        skip_feedfinder = False
        if x_username:
            url = canonical_x_user_url(x_username)
            without_rss = True
            skip_feedfinder = True
        elif url and is_x_host(url):
            return None
        if url and re.match(r"(https?://)?(www\.)?facebook.com/\w+/?$", url):
            without_rss = True
        # Turn url @username@domain.com into domain.com/users/username.rss
        if url and url.startswith("@") and "@" in url[1:]:
            username, domain = url[1:].split("@")
            url = f"https://{domain}/users/{username}.rss"
        # Only rewrite when YouTube actually serves the URL. Privacy proxies like
        # openrss.org embed the channel URL in their path, so guard on the host to
        # avoid hijacking https://openrss.org/www.youtube.com/@user/videos.
        if url and is_youtube_feed_address(url):
            if "youtube.com/user/" in url:
                username = re.search("youtube.com/user/(\w+)", url).group(1)
                url = "http://gdata.youtube.com/feeds/base/users/%s/uploads" % username
                without_rss = True
            # A channel tab or share parameter must resolve to the same feed as /@handle.
            path = urllib.parse.urlsplit(url if "://" in url else "//" + url).path
            handle = re.match(r"/@([^/]+)", path)
            if handle:
                url = "http://gdata.youtube.com/feeds/base/users/%s/uploads" % handle.group(1)
                without_rss = True
            if "youtube.com/channel/" in url:
                channel_id = re.search("youtube.com/channel/([-_\w]+)", url).group(1)
                url = "https://www.youtube.com/feeds/videos.xml?channel_id=%s" % channel_id
                without_rss = True
            if "youtube.com/feeds" in url:
                without_rss = True
            if "youtube.com/playlist" in url:
                without_rss = True
        # Open RSS (openrss.org) proxies a site's feed under /feed/ and serves a
        # human-readable preview at the bare path. Rewrite previews to the /feed/
        # address so we never cache the preview page as the feed. Guarded on host
        # like is_youtube_feed_address above. See utils/feed_functions.py.
        openrss_preview_url = None
        if url and is_openrss_feed_address(url):
            rewritten = rewrite_openrss_to_feed_address(url)
            if rewritten != url:
                openrss_preview_url = url
                url = rewritten
                without_rss = True
        reddit_feed_url = canonical_reddit_feed_url(url) if url else None
        unsupported_reddit = False
        if reddit_feed_url:
            url = reddit_feed_url
            without_rss = True
            skip_feedfinder = True
        elif (
            url and is_reddit_address(url) and RedditFetcher.for_address(url).feed_kind() != KIND_PERSONAL_RSS
        ):
            # Unsupported Reddit URLs (front page, r/all, r/popular, /about, etc.) cannot
            # be discovered because Reddit blocks feedfinder and ScrapingBee.
            unsupported_reddit = True
            skip_feedfinder = True
        if url and "/wp-json/wp/v2/posts" in url:
            if "_embed" not in url:
                separator = "&" if "?" in url else "?"
                url = f"{url}{separator}_embed=true"
            without_rss = True

        def criteria(key, value):
            if aggressive:
                return {"%s__icontains" % key: value}
            else:
                return {"%s" % key: value}

        def by_url(address):
            feed = (
                cls.objects.filter(branch_from_feed=None)
                .filter(**criteria("feed_address", address))
                .order_by("-num_subscribers")
            )
            logging.debug(f" ---> Feeds found by address: {feed}")
            if not feed:
                duplicate_feed = DuplicateFeed.objects.filter(**criteria("duplicate_address", address))
                if duplicate_feed and len(duplicate_feed) > offset:
                    feed = [duplicate_feed[offset].feed]
                logging.debug(
                    f" ---> Feeds found by duplicate address: {duplicate_feed} {feed} (offset: {offset})"
                )
            if not feed and aggressive:
                feed = (
                    cls.objects.filter(branch_from_feed=None)
                    .filter(**criteria("feed_link", address))
                    .order_by("-num_subscribers")
                )
                logging.debug(f" ---> Feeds found by link: {feed}")

            return feed

        @timelimit(10)
        def _feedfinder_forman(url):
            found_feed_urls = feedfinder_forman.find_feeds(url)
            logging.debug(f" ---> Feeds found by forman: {found_feed_urls}")
            return found_feed_urls

        @timelimit(10)
        def _feedfinder_pilgrim(url):
            found_feed_urls = feedfinder_pilgrim.feeds(url)
            logging.debug(f" ---> Feeds found by pilgrim: {found_feed_urls}")
            return found_feed_urls

        # Normalize and check for feed_address, dupes, and feed_link
        url = urlnorm.normalize(url)
        if not url:
            logging.debug(" ---> ~FRCouldn't normalize url: ~SB%s" % url)
            return
        try:
            validate_public_url(url)
        except UnsafeUrlError as e:
            logging.debug(" ---> ~FRUnsafe feed URL rejected: ~SB%s~SN (%s)" % (url, e))
            return

        feed = by_url(url)
        if not feed and x_username:
            # Reuse an existing legacy twitter.com/<user> or alternate-cased Feed row so
            # subscribers share one X API v2 timeline fetch (utils/twitter_fetcher.py).
            for candidate_url in legacy_x_user_urls(x_username):
                if candidate_url != url:
                    feed = by_url(candidate_url)
                    if feed:
                        break
        if not feed and reddit_feed_url and original_url and original_url != reddit_feed_url:
            # Check an existing mixed-case /.rss row (e.g. r/DMAcademy/.rss) and the
            # original URL via indexed lookups before creating a new row.
            for candidate in (
                reddit_listing_case_variant_url(original_url),
                urlnorm.normalize(original_url),
            ):
                if candidate and candidate != url:
                    feed = by_url(candidate)
                    if feed:
                        break
        if not feed and unsupported_reddit:
            return None
        if not feed and openrss_preview_url:
            # A pre-change feed may still be stored at the preview address; reuse it
            # (it migrates to /feed/ on its next fetch) rather than create a duplicate.
            feed = by_url(urlnorm.normalize(openrss_preview_url))
        found_feed_urls = []

        if interactive:
            import pdb

            pdb.set_trace()

        # Create if it looks good
        if feed and len(feed) > offset:
            feed = feed[offset]
        else:
            if not skip_feedfinder:
                for finder in (_feedfinder_forman, _feedfinder_pilgrim):
                    try:
                        found_feed_urls = finder(url)
                    except FeedAuthenticationRequired:
                        if user:
                            raise
                        return None
                    except TimeoutError:
                        logging.debug("   ---> Feed finder timed out...")
                    if found_feed_urls:
                        break

            if len(found_feed_urls):
                feed_finder_url = found_feed_urls[0]
                logging.debug(" ---> Found feed URLs for %s: %s" % (url, found_feed_urls))
                feed = by_url(feed_finder_url)
                if feed and len(feed) > offset:
                    feed = feed[offset]
                    logging.debug(" ---> Feed exists (%s), updating..." % (feed))
                    feed = feed.update(max_stories=max_stories)
                elif create:
                    logging.debug(" ---> Feed doesn't exist, creating: %s" % (feed_finder_url))
                    try:
                        feed = cls.objects.create(feed_address=feed_finder_url)
                        if not feed.pk:
                            feed = by_url(feed_finder_url)
                            feed = feed[offset] if feed and len(feed) > offset else None
                        else:
                            feed = feed.update(max_stories=max_stories)
                    except IntegrityError:
                        feed = by_url(feed_finder_url)
                        feed = feed[offset] if feed and len(feed) > offset else None
            elif without_rss and create:
                logging.debug(" ---> Found without_rss feed: %s / %s" % (url, original_url))
                try:
                    feed = cls.objects.create(
                        feed_address=url,
                        feed_link=url if x_username else original_url,
                    )
                    if not feed.pk:
                        feed = by_url(url)
                        feed = feed[offset] if feed and len(feed) > offset else None
                    elif fetch:
                        feed = feed.update(
                            requesting_user_id=user.pk if user else None,
                            reader_requested=bool(user and (x_username or reddit_feed_url)),
                            max_stories=max_stories,
                        )
                except IntegrityError:
                    feed = by_url(url)
                    feed = feed[offset] if feed and len(feed) > offset else None

        # Check for JSON feed
        direct_status = None
        if not feed and fetch and create:
            try:
                r = safe_requests_get(url, timeout=10)
                check_feed_auth(r)
                direct_status = r.status_code
            except FeedAuthenticationRequired:
                if user:
                    raise
                return None
            except (UnsafeUrlError, requests.RequestException):
                # RequestException covers everything a hostile or broken site can throw
                # at a URL the user is trying to add (redirect loops, undecodable
                # content-encoding, bad schemes, timeouts). None of it makes this a
                # feed, so fall through and let the caller report "not a feed".
                r = None
            if r and "application/json" in (r.headers.get("Content-Type") or ""):
                try:
                    feed = cls.objects.create(feed_address=url)
                    if not feed.pk:
                        feed = by_url(url)
                        feed = feed[offset] if feed and len(feed) > offset else None
                    else:
                        feed = feed.update(max_stories=max_stories)
                except IntegrityError:
                    feed = by_url(url)
                    feed = feed[offset] if feed and len(feed) > offset else None

        # Paid proxy fallback for blocked feeds on manual adds. utils/feed_fetcher.py
        if not feed and fetch and create and user:
            try:
                from utils.feed_fetcher import fetch_url_with_scrapingbee

                logging.debug(" ---> Trying paid proxies for feed discovery")
                status_code, body = fetch_url_with_scrapingbee(url, direct_status=direct_status)
                if status_code == 200 and body:
                    import feedparser as fp

                    parsed = fp.parse(body)
                    if parsed.entries or parsed.feed.get("title") or parsed.version:
                        logging.debug(" ---> Proxy found a valid feed")
                        try:
                            feed = cls.objects.create(feed_address=url)
                            if not feed.pk:
                                feed = by_url(url)
                                feed = feed[offset] if feed and len(feed) > offset else None
                            else:
                                feed.is_forbidden = True
                                feed.date_forbidden = datetime.datetime.now()
                                feed.save(update_fields=["is_forbidden", "date_forbidden"])
                                feed = feed.update(fpf=parsed)
                        except IntegrityError:
                            feed = by_url(url)
                            feed = feed[offset] if feed and len(feed) > offset else None
            except Exception as e:
                logging.debug(" ---> Proxy feed discovery fallback error: %s" % type(e).__name__)

        # Still nothing? Maybe the URL has some clues.
        if not feed and fetch and len(found_feed_urls):
            feed_finder_url = found_feed_urls[0]
            feed = by_url(feed_finder_url)
            if not feed and create:
                try:
                    feed = cls.objects.create(feed_address=feed_finder_url)
                    if not feed.pk:
                        feed = by_url(feed_finder_url)
                        feed = feed[offset] if feed and len(feed) > offset else None
                    else:
                        feed = feed.update(max_stories=max_stories)
                except IntegrityError:
                    feed = by_url(feed_finder_url)
                    feed = feed[offset] if feed and len(feed) > offset else None
            elif feed and len(feed) > offset:
                feed = feed[offset]

        # Not created and not within bounds, so toss results.
        if isinstance(feed, QuerySet):
            logging.debug(" ---> ~FRNot created and not within bounds, tossing: ~SB%s" % feed)
            return

        return feed

    @classmethod
    def task_feeds(cls, feeds, queue_size=12, verbose=True):
        if not feeds:
            return
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)

        if isinstance(feeds, Feed):
            if verbose:
                logging.debug(" ---> ~SN~FBTasking feed: ~SB%s" % feeds)
            feeds = [feeds.pk]
        elif verbose:
            logging.debug(" ---> ~SN~FBTasking ~SB~FC%s~FB~SN feeds..." % len(feeds))

        if isinstance(feeds, QuerySet):
            feeds = [f.pk for f in feeds]

        # A feed leaves queued_feeds only after its fetch task is published. Publishing gives up
        # after about a second of broker connection errors (newsblur_web/settings.py
        # CELERY_BROKER_TRANSPORT_OPTIONS), and the broker shares its Redis with these keys, so
        # nothing could put an unpublished feed back. A feed taken off the queue without a fetch
        # waited for TaskBrokenFeeds, every 6 hours, and enough of them stopped TaskFeeds tasking.
        # Feeds are marked tasked before their fetches go out, so a fetch that finishes first
        # can't have its tasked entry written back after it; chunks keep a failed publish to at
        # most TASK_FEEDS_CHUNK_SIZE feeds counted as tasked, all still queued to be tasked again.
        for start in range(0, len(feeds), TASK_FEEDS_CHUNK_SIZE):
            chunk = feeds[start : start + TASK_FEEDS_CHUNK_SIZE]
            now = datetime.datetime.now().strftime("%s")
            r.zadd("tasked_feeds", {feed_id: now for feed_id in chunk})
            for feed_id in chunk:
                UpdateFeeds.apply_async(args=(feed_id,), queue="update_feeds")
            r.srem("queued_feeds", *chunk)

    @classmethod
    def drain_task_feeds(cls):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)

        tasked_feeds = r.zrange("tasked_feeds", 0, -1)
        if tasked_feeds:
            logging.debug(" ---> ~FRDraining %s tasked feeds..." % len(tasked_feeds))
            r.sadd("queued_feeds", *tasked_feeds)
            r.zremrangebyrank("tasked_feeds", 0, -1)
        else:
            logging.debug(" ---> No tasked feeds to drain")

        errored_feeds = r.zrange("error_feeds", 0, -1)
        if errored_feeds:
            logging.debug(" ---> ~FRDraining %s errored feeds..." % len(errored_feeds))
            r.sadd("queued_feeds", *errored_feeds)
            r.zremrangebyrank("error_feeds", 0, -1)
        else:
            logging.debug(" ---> No errored feeds to drain")

    def update_all_statistics(self, has_new_stories=False, force=False, delay_fetch_sec=None):
        recount = not self.counts_converted_to_redis
        count_extra = False
        if random.random() < 0.01 or not self.data.popular_tags or not self.data.popular_authors:
            count_extra = True

        self.count_subscribers(recount=recount)
        self.calculate_last_story_date()

        # if force or count_extra:
        #     self.count_similar_feeds()

        if force or has_new_stories or count_extra:
            self.save_feed_stories_last_month()

        if not self.fs_size_bytes or not self.archive_count:
            self.count_fs_size_bytes()

        if force or (has_new_stories and count_extra):
            self.save_popular_authors()
            self.save_popular_tags()
            self.save_feed_story_history_statistics()

        if force or count_extra:
            self.sync_redis()

        self.set_next_scheduled_update(delay_fetch_sec=delay_fetch_sec)

    def calculate_last_story_date(self):
        last_story_date = None

        try:
            latest_story = (
                MStory.objects(story_feed_id=self.pk)
                .limit(1)
                .order_by("-story_date")
                .only("story_date")
                .first()
            )
            if latest_story:
                last_story_date = latest_story.story_date
        except MStory.DoesNotExist:
            pass

        if not last_story_date or seconds_timesince(last_story_date) < 0:
            last_story_date = datetime.datetime.now()

        if last_story_date != self.last_story_date:
            self.last_story_date = last_story_date
            self.save(update_fields=["last_story_date"])

    @classmethod
    def setup_feeds_for_premium_subscribers(cls, feed_ids, allow_skip_resync=False):
        logging.info(f" ---> ~SN~FMScheduling immediate premium setup of ~SB{len(feed_ids)}~SN feeds...")

        feeds = Feed.objects.filter(pk__in=feed_ids)
        for feed in feeds:
            feed.setup_feed_for_premium_subscribers(allow_skip_resync=allow_skip_resync)

    def setup_feed_for_premium_subscribers(self, allow_skip_resync=False):
        self.count_subscribers()
        self.count_similar_feeds()
        self.set_next_scheduled_update()
        self.sync_redis(allow_skip_resync=allow_skip_resync)

    def schedule_fetch_archive_feed(self):
        # X/Twitter feeds all route through TwitterFetcher (since_id pagination for users, 410
        # for non-profiles), never RSS RFC 5005 / ?page= / ?paged= archive walks
        # (apps/rss_feeds/models.py, utils/twitter_fetcher.py).
        if is_x_host(self.feed_address):
            logging.debug(f"~FC~SBSkipping fetch of archive feed for X feed ~SB{self.log_title}")
            return

        from apps.profile.tasks import FetchArchiveFeedsChunk

        logging.debug(f"~FC~SBScheduling fetch of archive feed ~SB{self.log_title}")
        # models.py: A walk that outlasts the hard limit is SIGKILLed mid-page. The soft limit
        # lets FeedFetcherWorker.process_feed_wrapper (utils/feed_fetcher.py) end it cleanly.
        FetchArchiveFeedsChunk.apply_async(
            kwargs=dict(feed_ids=[self.pk]),
            queue="search_indexer",
            time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
            soft_time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED - 30,
        )

    def check_feed_link_for_feed_address(self):
        # Skip checking test fixtures with placeholder paths
        if "%(NEWSBLUR_DIR)s" in self.feed_address:
            return False, self

        # Only the network lookup runs under the time limit. The save below can merge this
        # feed into another one that already holds the discovered address, and a merge run
        # inside the timelimit thread was abandoned when the limit passed and died partway
        # through moving a popular feed's readers (forum #13860). apps/rss_feeds/models.py
        @timelimit(10)
        def _1():
            feed_address = None
            found_feed_urls = []
            try:
                logging.debug(" ---> Checking: %s" % self.feed_address)
                validate_public_url(self.feed_address)
                found_feed_urls = feedfinder_forman.find_feeds(self.feed_address)
                if found_feed_urls:
                    feed_address = found_feed_urls[0]
            except (KeyError, UnsafeUrlError):
                pass
            if not len(found_feed_urls) and self.feed_link:
                try:
                    validate_public_url(self.feed_link)
                    found_feed_urls = feedfinder_forman.find_feeds(self.feed_link)
                except UnsafeUrlError:
                    found_feed_urls = []
                if len(found_feed_urls) and found_feed_urls[0] != self.feed_address:
                    feed_address = found_feed_urls[0]
            return feed_address

        if self.feed_address_locked:
            return False, self

        try:
            feed_address = _1()
        except FeedAuthenticationRequired:
            return False, self
        except TimeoutError as e:
            logging.debug("   ---> [%-30s] Feed address check timed out..." % (self.log_title[:30]))
            self.save_feed_history(505, "Timeout", e)
            return False, self

        if not feed_address:
            return False, self
        if any(
            ignored_domain in feed_address
            for ignored_domain in [
                "feedburner.com/atom.xml",
                "feedburner.com/feed/",
                "feedsportal.com",
            ]
        ):
            logging.debug("  ---> Feed points to 'Wierdo' or 'feedsportal', ignoring.")
            return False, self

        feed_address = strip_underscore_from_feed_address(feed_address)
        # Feed.save merges into a feed that already holds this address rather than raising.
        # A merge that would move MERGE_FEEDS_LARGE_MOVE_SUBSCRIPTIONS or more readers goes to
        # its own task instead, so it gets a time limit it can finish in and this fetch batch
        # moves on; this feed keeps its old address until the merge settles which feed
        # survives. A smaller merge cut short leaves this feed's row with its old address too,
        # so its next failing fetch lands here again and the merge carries on.
        holder = Feed.feed_holding_address(feed_address, self.feed_link, exclude_ids=[self.pk])
        if holder:
            from apps.reader.models import UserSubscription

            _, losing_feed, _, _, _, _ = merge_feeds_orientation(holder, self)
            moving = UserSubscription.objects.filter(feed_id=losing_feed.pk).count()
            if moving >= MERGE_FEEDS_LARGE_MOVE_SUBSCRIPTIONS:
                if queue_merge_feeds_once(holder.pk, self.pk, feed_address):
                    logging.debug(
                        "   ---> [%-30s] ~FRAddress belongs to feed %s, queued a merge that moves %s "
                        "subscriptions" % (self.log_title[:30], holder.pk, moving)
                    )
                return False, self
        self.feed_address = feed_address
        feed = self.save()
        if not feed:
            # The row was deleted while this check ran and nothing took its place.
            return False, self
        return settle_address_check_merge(feed, feed_address)

    def save_feed_history(self, status_code, message, exception=None, date=None):
        fetch_history = MFetchHistory.add(
            feed_id=self.pk,
            fetch_type="feed",
            code=int(status_code),
            date=date,
            message=message,
            exception=exception,
        )

        if status_code not in (200, 304):
            self.errors_since_good += 1
            self.count_errors_in_history("feed", status_code, fetch_history=fetch_history)
            self.set_next_scheduled_update()
        elif self.has_feed_exception or self.errors_since_good:
            self.errors_since_good = 0
            self.has_feed_exception = False
            self.active = True
            self.save()

    def save_page_history(self, status_code, message, exception=None, date=None):
        fetch_history = MFetchHistory.add(
            feed_id=self.pk,
            fetch_type="page",
            code=int(status_code),
            date=date,
            message=message,
            exception=exception,
        )

        if status_code not in (200, 304):
            self.count_errors_in_history("page", status_code, fetch_history=fetch_history)
        elif self.has_page_exception or not self.has_page:
            self.has_page_exception = False
            self.has_page = True
            self.active = True
            self.save()

    @property
    def is_original_page_in_use(self):
        """Whether somebody opened the Original view recently enough to keep fetching the page."""
        if not self.page_last_read_date:
            return False
        cutoff = datetime.datetime.utcnow() - datetime.timedelta(days=self.ORIGINAL_PAGE_UNUSED_DAYS)
        return self.page_last_read_date > cutoff

    def mark_original_page_read(self):
        """Called when the Original view is opened (apps/reader/views.py load_feed_page).
        Stamped at most once a day so a busy feed's readers aren't each a write."""
        now = datetime.datetime.utcnow()
        if self.page_last_read_date and self.page_last_read_date > now - datetime.timedelta(days=1):
            return
        self.page_last_read_date = now
        self.save(update_fields=["page_last_read_date"])

    def expire_original_page(self):
        """Delete the stored page of a feed whose Original view hasn't been opened in
        ORIGINAL_PAGE_UNUSED_DAYS, and forget the date. Called on every fetch by
        utils/feed_fetcher.py fetch_original_page. The date stays if the delete fails, so
        the next fetch tries again."""
        from apps.rss_feeds.page_importer import PageImporter

        if not self.page_last_read_date or self.is_original_page_in_use:
            return
        if not PageImporter(self).delete_page():
            return
        logging.debug(
            "   ---> [%-30s] ~FYDeleted original page, last opened %s"
            % (self.log_title[:30], self.page_last_read_date)
        )
        self.page_last_read_date = None
        self.save(update_fields=["page_last_read_date"])

    def save_raw_feed(self, raw_feed, fetch_date):
        MFetchHistory.add(feed_id=self.pk, fetch_type="raw_feed", code=200, message=raw_feed, date=fetch_date)

    def count_errors_in_history(self, exception_type="feed", status_code=None, fetch_history=None):
        if not fetch_history:
            fetch_history = MFetchHistory.feed(self.pk)
        fh = fetch_history[exception_type + "_fetch_history"]
        non_errors = [h for h in fh if h["status_code"] and int(h["status_code"]) in (200, 304)]
        errors = [h for h in fh if h["status_code"] and int(h["status_code"]) not in (200, 304)]

        if len(non_errors) == 0 and len(errors) > 1:
            self.active = True
            if exception_type == "feed":
                self.has_feed_exception = True
                # self.active = False # No longer, just geometrically fetch
            elif exception_type == "page":
                self.has_page_exception = True
            self.exception_code = status_code or int(errors[0])
            self.save()
        elif self.exception_code > 0:
            self.active = True
            self.exception_code = 0
            if exception_type == "feed":
                self.has_feed_exception = False
            elif exception_type == "page":
                self.has_page_exception = False
            self.save()

        logging.debug(
            "   ---> [%-30s] ~FBCounting any errors in history: %s (%s non errors)"
            % (self.log_title[:30], len(errors), len(non_errors))
        )

        return errors, non_errors

    def count_redirects_in_history(self, fetch_type="feed", fetch_history=None):
        logging.debug("   ---> [%-30s] Counting redirects in history..." % (self.log_title[:30]))
        if not fetch_history:
            fetch_history = MFetchHistory.feed(self.pk)
        fh = fetch_history[fetch_type + "_fetch_history"]
        redirects = [h for h in fh if h["status_code"] and int(h["status_code"]) in (301, 302)]
        non_redirects = [h for h in fh if h["status_code"] and int(h["status_code"]) not in (301, 302)]

        return redirects, non_redirects

    @property
    def original_feed_id(self):
        if self.branch_from_feed:
            return self.branch_from_feed.pk
        else:
            return self.pk

    @property
    def counts_converted_to_redis(self):
        SUBSCRIBER_EXPIRE_DATE = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE)
        subscriber_expire = int(SUBSCRIBER_EXPIRE_DATE.strftime("%s"))
        r = redis.Redis(connection_pool=settings.REDIS_FEED_SUB_POOL)
        total_key = "s:%s" % self.original_feed_id
        premium_key = "sp:%s" % self.original_feed_id
        last_recount = r.zscore(total_key, -1)  # Need to subtract this extra when counting subs

        # Check for expired feeds with no active users who would have triggered a cleanup
        if last_recount and last_recount > subscriber_expire:
            return True
        elif last_recount:
            logging.info(
                "   ---> [%-30s] ~SN~FBFeed has expired redis subscriber counts (%s < %s), clearing..."
                % (self.log_title[:30], last_recount, subscriber_expire)
            )
            r.delete(total_key, -1)
            r.delete(premium_key, -1)

        return False

    def count_subscribers(self, recount=True, verbose=False):
        if recount or not self.counts_converted_to_redis:
            from apps.profile.models import Profile

            Profile.count_feed_subscribers(feed_id=self.pk)
        SUBSCRIBER_EXPIRE_DATE = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE)
        subscriber_expire = int(SUBSCRIBER_EXPIRE_DATE.strftime("%s"))
        now = int(datetime.datetime.now().strftime("%s"))
        r = redis.Redis(connection_pool=settings.REDIS_FEED_SUB_POOL)
        total = 0
        active = 0
        premium = 0
        archive = 0
        pro = 0
        active_premium = 0

        # Include all branched feeds in counts
        feed_ids = [f["id"] for f in Feed.objects.filter(branch_from_feed=self.original_feed_id).values("id")]
        feed_ids.append(self.original_feed_id)
        feed_ids = list(set(feed_ids))

        if self.counts_converted_to_redis:
            # For each branched feed, count different subscribers
            for feed_id in feed_ids:
                pipeline = r.pipeline()

                # now+1 ensures `-1` flag will be corrected for later with - 1
                total_key = "s:%s" % feed_id
                premium_key = "sp:%s" % feed_id
                archive_key = "sarchive:%s" % feed_id
                pro_key = "spro:%s" % feed_id
                pipeline.zcard(total_key)
                pipeline.zcount(total_key, subscriber_expire, now + 1)
                pipeline.zcard(premium_key)
                pipeline.zcount(premium_key, subscriber_expire, now + 1)
                pipeline.zcard(archive_key)
                pipeline.zcard(pro_key)

                results = pipeline.execute()

                # -1 due to counts_converted_to_redis using key=-1 for last_recount date
                total += max(0, results[0] - 1)
                active += max(0, results[1] - 1)
                premium += max(0, results[2] - 1)
                active_premium += max(0, results[3] - 1)
                archive += max(0, results[4] - 1)
                pro += max(0, results[5] - 1)

            original_num_subscribers = self.num_subscribers
            original_active_subs = self.active_subscribers
            original_premium_subscribers = self.premium_subscribers
            original_active_premium_subscribers = self.active_premium_subscribers
            original_archive_subscribers = self.archive_subscribers
            original_pro_subscribers = self.pro_subscribers
            logging.info(
                "   ---> [%-30s] ~SN~FBCounting subscribers from ~FCredis~FB: ~FMt:~SB~FM%s~SN a:~SB%s~SN p:~SB%s~SN ap:~SB%s~SN archive:~SB%s~SN pro:~SB%s ~SN~FC%s"
                % (
                    self.log_title[:30],
                    total,
                    active,
                    premium,
                    active_premium,
                    archive,
                    pro,
                    "(%s branches)" % (len(feed_ids) - 1) if len(feed_ids) > 1 else "",
                )
            )
        else:
            from apps.reader.models import UserSubscription

            subs = UserSubscription.objects.filter(feed__in=feed_ids)
            original_num_subscribers = self.num_subscribers
            total = subs.count()

            active_subs = UserSubscription.objects.filter(
                feed__in=feed_ids, active=True, user__profile__last_seen_on__gte=SUBSCRIBER_EXPIRE_DATE
            )
            original_active_subs = self.active_subscribers
            active = active_subs.count()

            premium_subs = UserSubscription.objects.filter(
                feed__in=feed_ids, active=True, user__profile__is_premium=True
            )
            original_premium_subscribers = self.premium_subscribers
            premium = premium_subs.count()

            archive_subs = UserSubscription.objects.filter(
                feed__in=feed_ids, active=True, user__profile__is_archive=True
            )
            original_archive_subscribers = self.archive_subscribers
            archive = archive_subs.count()

            pro_subs = UserSubscription.objects.filter(
                feed__in=feed_ids, active=True, user__profile__is_pro=True
            )
            original_pro_subscribers = self.pro_subscribers
            pro = pro_subs.count()

            active_premium_subscribers = UserSubscription.objects.filter(
                feed__in=feed_ids,
                active=True,
                user__profile__is_premium=True,
                user__profile__last_seen_on__gte=SUBSCRIBER_EXPIRE_DATE,
            )
            original_active_premium_subscribers = self.active_premium_subscribers
            active_premium = active_premium_subscribers.count()
            logging.debug(
                "   ---> [%-30s] ~SN~FBCounting subscribers from ~FYpostgres~FB: ~FMt:~SB~FM%s~SN a:~SB%s~SN p:~SB%s~SN ap:~SB%s~SN archive:~SB%s~SN pro:~SB%s"
                % (self.log_title[:30], total, active, premium, active_premium, archive, pro)
            )

        if settings.DOCKERBUILD:
            # Local installs enjoy 100% active feeds
            active = total

        # If any counts have changed, save them
        self.num_subscribers = total
        self.active_subscribers = active
        self.premium_subscribers = premium
        self.active_premium_subscribers = active_premium
        self.archive_subscribers = archive
        self.pro_subscribers = pro
        if (
            self.num_subscribers != original_num_subscribers
            or self.active_subscribers != original_active_subs
            or self.premium_subscribers != original_premium_subscribers
            or self.active_premium_subscribers != original_active_premium_subscribers
            or self.archive_subscribers != original_archive_subscribers
            or self.pro_subscribers != original_pro_subscribers
        ):
            if original_premium_subscribers == -1 or original_active_premium_subscribers == -1:
                self.save()
            else:
                self.save(
                    update_fields=[
                        "num_subscribers",
                        "active_subscribers",
                        "premium_subscribers",
                        "active_premium_subscribers",
                        "archive_subscribers",
                        "pro_subscribers",
                    ]
                )

        if verbose:
            if self.num_subscribers <= 1:
                print(".", end=" ")
            else:
                print(
                    "\n %s> %s subscriber%s: %s"
                    % (
                        "-" * min(self.num_subscribers, 20),
                        self.num_subscribers,
                        "" if self.num_subscribers == 1 else "s",
                        self.feed_title,
                    ),
                    end=" ",
                )

    def count_similar_feeds(self, feed_ids=None, force=False, offset=0, limit=5):
        if not force and self.similar_feeds.count() and offset == 0:
            logging.debug(f"Found {self.similar_feeds.count()} cached similar feeds for {self}")
            return self.similar_feeds.all()[:limit]

        if not feed_ids:
            feed_ids = [self.pk]
        if self.pk not in feed_ids:
            feed_ids.append(self.pk)

        results = self.find_similar_feeds(feed_ids=feed_ids, offset=offset, limit=limit)

        similar_feeds = []
        if offset == 0:
            feed_ids = [result["_source"]["feed_id"] for result in results]
            similar_feeds = Feed.objects.filter(pk__in=feed_ids).distinct("feed_title")
            try:
                self.similar_feeds.set(similar_feeds)
            except IntegrityError:
                logging.debug(f" ---> ~FRIntegrity error adding similar feed: {feed_ids}")
                pass
        else:
            feed_ids = [result["_source"]["feed_id"] for result in results]
            similar_feeds = Feed.objects.filter(pk__in=feed_ids).distinct("feed_title")
            if self.similar_feeds.count() < 5:
                self.similar_feeds.add(*similar_feeds[: 5 - self.similar_feeds.count()])
        return similar_feeds

    @classmethod
    def find_similar_feeds(cls, feed_ids=None, offset=0, limit=5):
        combined_content_vector = SearchFeed.generate_combined_feed_content_vector(feed_ids)
        results = SearchFeed.vector_query(
            combined_content_vector, feed_ids_to_exclude=feed_ids, offset=offset, max_results=limit
        )
        logging.debug(
            f"Found {len(results)} recommendations for feeds {feed_ids}: {[r['_id'] for r in results]}"
        )

        return results

    def _split_favicon_color(self, color=None):
        if not color:
            color = self.favicon_color
        if not color:
            return None, None, None
        splitter = lambda s, p: [s[i : i + p] for i in range(0, len(s), p)]
        red, green, blue = splitter(color[:6], 2)
        return red, green, blue

    def favicon_fade(self):
        return self.adjust_color(adjust=30)

    def adjust_color(self, color=None, adjust=0):
        red, green, blue = self._split_favicon_color(color=color)
        if red and green and blue:
            fade_red = hex(min(int(red, 16) + adjust, 255))[2:].zfill(2)
            fade_green = hex(min(int(green, 16) + adjust, 255))[2:].zfill(2)
            fade_blue = hex(min(int(blue, 16) + adjust, 255))[2:].zfill(2)
            return "%s%s%s" % (fade_red, fade_green, fade_blue)

    def favicon_border(self):
        red, green, blue = self._split_favicon_color()
        if red and green and blue:
            fade_red = hex(min(int(int(red, 16) * 0.75), 255))[2:].zfill(2)
            fade_green = hex(min(int(int(green, 16) * 0.75), 255))[2:].zfill(2)
            fade_blue = hex(min(int(int(blue, 16) * 0.75), 255))[2:].zfill(2)
            return "%s%s%s" % (fade_red, fade_green, fade_blue)

    def favicon_text_color(self):
        # Color format: {r: 1, g: .5, b: 0}
        def contrast(color1, color2):
            lum1 = luminosity(color1)
            lum2 = luminosity(color2)
            if lum1 > lum2:
                return (lum1 + 0.05) / (lum2 + 0.05)
            else:
                return (lum2 + 0.05) / (lum1 + 0.05)

        def luminosity(color):
            r = color["red"]
            g = color["green"]
            b = color["blue"]
            val = lambda c: c / 12.92 if c <= 0.02928 else math.pow(((c + 0.055) / 1.055), 2.4)
            red = val(r)
            green = val(g)
            blue = val(b)
            return 0.2126 * red + 0.7152 * green + 0.0722 * blue

        red, green, blue = self._split_favicon_color()
        if red and green and blue:
            color = {
                "red": int(red, 16) / 256.0,
                "green": int(green, 16) / 256.0,
                "blue": int(blue, 16) / 256.0,
            }
            white = {
                "red": 1,
                "green": 1,
                "blue": 1,
            }
            grey = {
                "red": 0.5,
                "green": 0.5,
                "blue": 0.5,
            }

            if contrast(color, white) > contrast(color, grey):
                return "white"
            else:
                return "black"

    def fill_out_archive_stories(self, force=False, starting_page=1):
        """
        Starting from page 1 and iterating through N pages, determine whether
        page(i) matches page(i-1) and if there are any new stories.
        """
        before_story_count = MStory.objects(story_feed_id=self.pk).count()

        if not force and not self.archive_subscribers:
            logging.debug(
                "   ---> [%-30s] ~FBNot filling out archive stories, no archive subscribers"
                % (self.log_title[:30])
            )
            return before_story_count, before_story_count

        # One walk per feed at a time. Copies of the same walk that run together only fight over
        # the feed's lock, wait on it, and queue the walk again (utils/feed_fetcher.py
        # process_archive_page). The lock lasts as long as the backfill task's time limit, so a
        # walk killed at that limit frees the feed for the next one.
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        walk_lock = r.lock(
            "archive_walk:%s" % self.pk,
            timeout=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
            blocking=False,
        )
        if not walk_lock.acquire():
            logging.debug(
                "   ---> [%-30s] ~FBNot filling out archive stories, another walk of this feed is running"
                % (self.log_title[:30])
            )
            return before_story_count, before_story_count

        try:
            self.update(archive_page=starting_page)
        finally:
            try:
                walk_lock.release()
            except LockError:
                # The walk outlasted the lock, which has already expired.
                pass

        after_story_count = MStory.objects(story_feed_id=self.pk).count()
        logging.debug(
            "   ---> [%-30s] ~FCFilled out archive, ~FM~SB%s~SN new stories~FC, total of ~SB%s~SN stories"
            % (self.log_title[:30], after_story_count - before_story_count, after_story_count)
        )

    def save_feed_stories_last_month(self, verbose=False):
        month_ago = datetime.datetime.utcnow() - datetime.timedelta(days=30)
        stories_last_month = MStory.objects(story_feed_id=self.pk, story_date__gte=month_ago).count()
        if self.stories_last_month != stories_last_month:
            self.stories_last_month = stories_last_month
            self.save(update_fields=["stories_last_month"])

        if verbose:
            print(f"  ---> {self.feed} [{self.pk}]: {self.stories_last_month} stories last month")

    def save_feed_story_history_statistics(self, current_counts=None):
        """
        Fills in missing months between earlier occurances and now.

        Save format: [('YYYY-MM, #), ...]
        Example output: [(2010-12, 123), (2011-01, 146)]
        """
        now = datetime.datetime.utcnow()
        min_year = now.year
        total = 0
        month_count = 0
        if not current_counts:
            current_counts = self.data.story_count_history and json.decode(self.data.story_count_history)

        if isinstance(current_counts, dict):
            current_counts = current_counts["months"]

        if not current_counts:
            current_counts = []

        # Count stories grouped by year/month/hour/day using aggregation pipeline
        # (replaces MapReduce to avoid MongoDB's server-side JS lock contention)
        dates = defaultdict(int)
        hours = defaultdict(int)
        days = defaultdict(int)
        pipeline = [
            {"$match": {"story_feed_id": self.pk}},
            {
                "$group": {
                    "_id": {
                        "year": {"$year": "$story_date"},
                        "month": {"$month": "$story_date"},
                        "hour": {"$hour": "$story_date"},
                        "day": {"$dayOfWeek": "$story_date"},
                    },
                    "count": {"$sum": 1},
                }
            },
        ]
        for result in MStory._get_collection().aggregate(pipeline):
            year = result["_id"]["year"]
            month = result["_id"]["month"]
            hour = result["_id"]["hour"]
            # $dayOfWeek: 1=Sun..7=Sat -> JS getDay(): 0=Sun..6=Sat
            day = result["_id"]["day"] - 1
            count = result["count"]
            key = "%s-%s" % (year, month)
            dates[key] += count
            hours[hour] += count
            days[day] += count
            if year < min_year and year > 2000:
                min_year = year

        # Add on to existing months, always amending up, never down. (Current month
        # is guaranteed to be accurate, since trim_feeds won't delete it until after
        # a month. Hacker News can have 1,000+ and still be counted.)
        for current_month, current_count in current_counts:
            year = int(re.findall(r"(\d{4})-\d{1,2}", current_month)[0])
            if current_month not in dates or dates[current_month] < current_count:
                dates[current_month] = current_count
            if year < min_year and year > 2000:
                min_year = year

        # Assemble a list with 0's filled in for missing months,
        # trimming left and right 0's.
        months = []
        start = False
        for year in range(min_year, now.year + 1):
            for month in range(1, 12 + 1):
                if datetime.datetime(year, month, 1) < now:
                    key = "%s-%s" % (year, month)
                    if dates.get(key) or start:
                        start = True
                        months.append((key, dates.get(key, 0)))
                        total += dates.get(key, 0)
                        if dates.get(key, 0) > 0:
                            month_count += 1  # Only count months that have stories for the average
        original_story_count_history = self.data.story_count_history
        self.data.story_count_history = json.encode({"months": months, "hours": hours, "days": days})
        if self.data.story_count_history != original_story_count_history:
            self.data.save(update_fields=["story_count_history"])

        original_average_stories_per_month = self.average_stories_per_month
        if not total or not month_count:
            self.average_stories_per_month = 0
        else:
            self.average_stories_per_month = int(round(total / float(month_count)))
        if self.average_stories_per_month != original_average_stories_per_month:
            self.save(update_fields=["average_stories_per_month"])

    def save_classifier_counts(self):
        from apps.analyzer.models import (
            MClassifierAuthor,
            MClassifierFeed,
            MClassifierTag,
            MClassifierText,
            MClassifierTitle,
        )

        def calculate_scores(cls, facet):
            pipeline = [
                {"$match": {"feed_id": self.pk}},
                {
                    "$group": {
                        "_id": "$" + facet,
                        "pos": {"$sum": {"$cond": [{"$gt": ["$score", 0]}, "$score", 0]}},
                        "neg": {"$sum": {"$cond": [{"$lt": ["$score", 0]}, {"$abs": "$score"}, 0]}},
                    }
                },
            ]
            scores = []
            for r in cls._get_collection().aggregate(pipeline):
                pos = int(r["pos"])
                neg = int(r["neg"])
                if pos + neg >= 1:
                    scores.append({"pos": pos, "neg": neg, facet: r["_id"]})
            scores = sorted(scores, key=lambda v: v["neg"] - v["pos"])

            return scores

        scores = {}
        for cls, facet in [
            (MClassifierTitle, "title"),
            (MClassifierText, "text"),
            (MClassifierAuthor, "author"),
            (MClassifierTag, "tag"),
            (MClassifierFeed, "feed_id"),
        ]:
            scores[facet] = calculate_scores(cls, facet)
            if facet == "feed_id" and scores[facet]:
                scores["feed"] = scores[facet]
                del scores["feed_id"]
            elif not scores[facet]:
                del scores[facet]

        if scores:
            self.data.feed_classifier_counts = json.encode(scores)
            self.data.save()

        return scores

    @property
    def user_agent(self):
        feed_parts = urllib.parse.urlparse(self.feed_address)
        if feed_parts.netloc.find(".tumblr.com") != -1:
            # Certain tumblr feeds will redirect to tumblr's login page when fetching.
            # A known workaround is using facebook's user agent.
            return "facebookexternalhit/1.0 (+http://www.facebook.com/externalhit_uatext.php)"

        ua = "NewsBlur Feed Fetcher - %s subscriber%s - %s %s" % (
            self.num_subscribers,
            "s" if self.num_subscribers != 1 else "",
            self.permalink,
            self.fake_user_agent,
        )

        return ua

    @property
    def fake_user_agent(self):
        ua = (
            '("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            'Chrome/147.0.0.0 Safari/537.36 Edg/147.0.0.0")'
        )

        return ua

    @property
    def plain_user_agent(self):
        """NewsBlur Feed Fetcher UA without the fake browser suffix.
        Used as a fallback when the browser UA triggers bot challenges (e.g. Anubis)."""
        ua = "NewsBlur Feed Fetcher - %s subscriber%s - %s" % (
            self.num_subscribers,
            "s" if self.num_subscribers != 1 else "",
            self.permalink,
        )
        return ua

    def fetch_headers(self, fake=False, plain=False):
        if plain:
            ua = self.plain_user_agent
        elif fake:
            ua = self.fake_user_agent
        else:
            ua = self.user_agent
        headers = {
            "User-Agent": ua,
            "Accept": "application/atom+xml, application/rss+xml, application/xml;q=0.8, text/xml;q=0.6, */*;q=0.2",
            "Accept-Encoding": "gzip, deflate",
        }

        return headers

    def update(self, **kwargs):
        if self.pk is None:
            logging.info(" ---> ~FRFeed.update() called with pk=None, skipping")
            return None
        try:
            from utils import feed_fetcher
        except ImportError as e:
            logging.info(" ***> ~BR~FRImportError: %s" % e)
            return
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        original_feed_id = int(self.pk)

        options = {
            "verbose": kwargs.get("verbose"),
            "timeout": 10,
            "single_threaded": kwargs.get("single_threaded", True),
            "force": kwargs.get("force"),
            # Who asked: utils/feed_fetcher.py also forces a random 1% of scheduled fetches,
            # and Reddit feeds only spend RedListen's reserved one-off budget on fetches a
            # reader asked for (utils/reddit_fetcher.py).
            "reader_requested": kwargs.get("reader_requested", bool(kwargs.get("force"))),
            "force_fp": kwargs.get("force_fp"),
            "compute_scores": kwargs.get("compute_scores", True),
            "mongodb_replication_lag": kwargs.get("mongodb_replication_lag", None),
            "fake": kwargs.get("fake"),
            "quick": kwargs.get("quick"),
            "updates_off": kwargs.get("updates_off"),
            "debug": kwargs.get("debug"),
            "fpf": kwargs.get("fpf"),
            "feed_xml": kwargs.get("feed_xml"),
            "requesting_user_id": kwargs.get("requesting_user_id", None),
            "archive_page": kwargs.get("archive_page", None),
            "max_stories": kwargs.get("max_stories"),
        }

        if getattr(settings, "TEST_DEBUG", False) and "NEWSBLUR_DIR" in self.feed_address:
            print(" ---> Testing feed fetch: %s" % self.log_title)
            # options['force_fp'] = True # No, why would this be needed?
            original_feed_address = self.feed_address
            original_feed_link = self.feed_link
            self.feed_address = self.feed_address.replace("%(NEWSBLUR_DIR)s", settings.NEWSBLUR_DIR)
            if self.feed_link:
                self.feed_link = self.feed_link.replace("%(NEWSBLUR_DIR)s", settings.NEWSBLUR_DIR)
            if self.feed_address != original_feed_address or self.feed_link != original_feed_link:
                self.save(update_fields=["feed_address", "feed_link"])

        # Per-domain fetch budget shared across all task servers, modeled on the
        # RedListen minute window in utils/redlisten.py. When a domain's per-minute
        # budget is spent, silently defer this fetch (no fetch history, no exception)
        # instead of hammering the site: one Pro user's 1,100 abebooks.com web feeds
        # at Pro speed added up to ~175,000 fetches/day against a single domain.
        # Forced fetches (user-initiated refresh) still count against the budget but
        # are never deferred. See utils/domain_fetch_limiter.py.
        if self.is_page_watcher:
            if not self.fetched_once:
                self.fetched_once = True
                self.save(update_fields=["fetched_once"])
            r.zrem("scheduled_updates", original_feed_id)
            r.zrem("tasked_feeds", original_feed_id)
            r.zrem("error_feeds", original_feed_id)
            r.srem("queued_feeds", original_feed_id)
            return self

        if not self.is_newsletter:
            from utils import domain_fetch_limiter

            # apps/reader/feed_auth.py locks feed_link to the publisher's origin. Count the
            # sign-in request too, but always import the result it has already fetched.
            budget_address = self.feed_link if self.is_authenticated_feed else self.feed_address
            allowed, defer_sec = domain_fetch_limiter.reserve_fetch_slot(budget_address)
            prefetched_login = self.is_authenticated_feed and options.get("fpf")
            if not allowed and not options.get("force") and not prefetched_login:
                logging.debug(
                    "   ---> [%-30s] ~FY~SBDomain fetch budget spent~SN~FY, deferring %s min: %s"
                    % (self.log_title[:30], defer_sec // 60, self.feed_address)
                )
                self.set_next_scheduled_update(delay_fetch_sec=defer_sec)
                r.zrem("tasked_feeds", original_feed_id)
                r.zrem("error_feeds", original_feed_id)
                return self

        if self.is_newsletter:
            feed = self.update_newsletter_icon()
            if not feed.fetched_once:
                feed.fetched_once = True
                feed.save(update_fields=["fetched_once"])
        elif self.is_webfeed:
            feed = self.update_webfeed()
        else:
            disp = feed_fetcher.Dispatcher(options, 1)
            disp.add_jobs([[self.pk]])
            feed = disp.run_jobs()

        if options.get("_x_skip_schedule"):
            r.zrem("tasked_feeds", original_feed_id)
            return feed or self

        if feed:
            feed = Feed.get_by_id(feed.pk)
        if feed:
            feed.last_update = datetime.datetime.utcnow()
            feed.set_next_scheduled_update()
            r.zadd("fetched_feeds_last_hour", {feed.pk: int(datetime.datetime.now().strftime("%s"))})

        if not feed or original_feed_id != feed.pk:
            logging.info(
                " ---> ~FRFeed changed id, removing %s from tasked_feeds queue..." % original_feed_id
            )
            r.zrem("tasked_feeds", original_feed_id)
            r.zrem("error_feeds", original_feed_id)
        if feed:
            r.zrem("tasked_feeds", feed.pk)
            r.zrem("error_feeds", feed.pk)

        return feed

    def update_newsletter_icon(self):
        from apps.rss_feeds.icon_importer import IconImporter

        icon_importer = IconImporter(self)
        icon_importer.save()

        return self

    def update_webfeed(self):
        from utils.webfeed_fetcher import WebFeedFetcher

        # Only fetch if at least one archive subscriber exists
        if not self.archive_subscribers or self.archive_subscribers <= 0:
            logging.debug(
                "   ---> [%-30s] ~FYWeb Feed: Skipping fetch, no archive subscribers" % (self.log_title[:30],)
            )
            return self

        fetcher = WebFeedFetcher(self)
        fpf = fetcher.fetch()

        if fpf:
            from utils.feed_fetcher import FeedFetcherWorker, ProcessFeed
            from utils.feed_functions import TimeoutError

            options = {"verbose": False, "updates_off": False, "force": True, "compute_scores": True}
            processor = ProcessFeed(self.pk, fpf, options)
            ret_feed, ret_entries = processor.process()

            # The regular fetch pipeline notifies subscribers after processing
            # (process_feed_wrapper in utils/feed_fetcher.py); web feeds bypass that
            # dispatcher, so without these calls new webfeed stories never set
            # needs_unread_recalc (sidebar counts stay stale until the user opens
            # the feed by hand) and never publish to the real-time pubsub.
            if ret_entries and ret_entries.get("new"):
                worker = FeedFetcherWorker(options)
                worker.publish_to_subscribers(self, ret_entries["new"])
                try:
                    worker.count_unreads_for_subscribers(self, new_story_count=ret_entries["new"])
                except TimeoutError:
                    logging.debug(
                        "   ---> [%-30s] ~FRWeb Feed: unread count took too long" % (self.log_title[:30],)
                    )

        return self

    @classmethod
    def get_by_id(cls, feed_id, feed_address=None):
        try:
            feed = Feed.objects.get(pk=feed_id)
            return feed
        except Feed.DoesNotExist:
            # Feed has been merged after updating. Find the right feed.
            duplicate_feeds = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
            if duplicate_feeds:
                return duplicate_feeds[0].feed
            if feed_address:
                duplicate_feeds = DuplicateFeed.objects.filter(duplicate_address=feed_address)
                if duplicate_feeds:
                    return duplicate_feeds[0].feed

    @classmethod
    def get_by_name(cls, query, limit=1):
        results = SearchFeed.query(query)
        feed_ids = [result.feed_id for result in results]

        if limit == 1:
            return Feed.get_by_id(feed_ids[0])
        else:
            return [Feed.get_by_id(f) for f in feed_ids][:limit]

    def add_update_stories(self, stories, existing_stories, verbose=False, updates_off=False):
        ret_values = dict(new=0, updated=0, same=0, error=0)
        error_count = self.error_count
        new_story_hashes = [s.get("story_hash") for s in stories]
        discover_story_ids = []

        if settings.DEBUG or verbose:
            logging.debug(
                "   ---> [%-30s] ~FBChecking ~SB%s~SN new/updated against ~SB%s~SN stories"
                % (self.log_title[:30], len(stories), len(list(existing_stories.keys())))
            )

        @timelimit(5)
        def _1(story, story_content, existing_stories, new_story_hashes):
            existing_story, story_has_changed = self._exists_story(
                story, story_content, existing_stories, new_story_hashes
            )
            return existing_story, story_has_changed

        for story in stories:
            # Under ProcessFeed's short lease on the feed's merge lock: a story can take a
            # while (a Google News story's image lookup), so the lease is checked before
            # each one. A no-op outside a lock.
            try:
                renew_merge_feeds_locks()
            except LockError as e:
                # The lease is gone. The stories stored so far stay counted, so their unread
                # counts and notifications still go out; the rest wait for the next fetch,
                # which ProcessFeed brings forward and for which it leaves the validators
                # unsaved.
                logging.debug(
                    "   ---> [%-30s] ~FRLease lost after %s new stories, leaving the rest to the next fetch: %s"
                    % (self.log_title[:30], ret_values["new"], e)
                )
                ret_values["lease_lost"] = True
                break
            if verbose:
                logging.debug(
                    "   ---> [%-30s] ~FBChecking ~SB%s~SN / ~SB%s"
                    % (self.log_title[:30], story.get("title"), story.get("guid"))
                )

            story_content = story.get("story_content")
            if error_count:
                story_content = strip_comments__lxml(story_content)
            else:
                story_content = strip_comments(story_content)
            story_tags = self.get_tags(story)
            story_link = self.get_permalink(story)
            replace_story_date = False

            try:
                existing_story, story_has_changed = _1(
                    story, story_content, existing_stories, new_story_hashes
                )
            except TimeoutError:
                logging.debug(
                    "   ---> [%-30s] ~SB~FRExisting story check timed out..." % (self.log_title[:30])
                )
                existing_story = None
                story_has_changed = False

            if existing_story is None:
                if settings.DEBUG and verbose:
                    logging.debug(
                        "   ---> New story in feed (%s - %s): %s"
                        % (self.feed_title, story.get("title"), len(story_content))
                    )

                s = MStory(
                    story_feed_id=self.pk,
                    story_date=story.get("published"),
                    story_title=story.get("title"),
                    story_content=story_content,
                    story_author_name=story.get("author"),
                    story_permalink=story_link,
                    story_guid=story.get("guid"),
                    story_tags=story_tags,
                )
                try:
                    s.save()
                    ret_values["new"] += 1
                    s.publish_to_subscribers()
                except NotUniqueError:
                    ret_values["same"] += 1
                    continue
                except (IntegrityError, OperationError) as e:
                    ret_values["error"] += 1
                    if settings.DEBUG:
                        logging.info(
                            "   ---> [%-30s] ~SN~FRIntegrityError on new story: %s - %s"
                            % (self.feed_title[:30], story.get("guid"), e)
                        )
                    continue
                if self.is_google_news_feed and s:
                    s.fetch_og_image()
                    if s.image_urls:
                        try:
                            s.save()
                        except NotUniqueError as e:
                            # A racing fetcher won this story_hash between the save above
                            # and here. The story is already stored and counted as new, so
                            # only the og:image URLs are lost.
                            logging.debug(
                                "   ---> [%-30s] ~SN~FRNotUniqueError on og:image save: %s - %s"
                                % (self.feed_title[:30], story.get("guid"), e)
                            )
                if self.search_indexed and s:
                    s.index_story_for_search()
                if s and s.story_hash:
                    discover_story_ids.append(s.story_hash)
            elif existing_story and story_has_changed and not updates_off and ret_values["updated"] < 3:
                # update story
                original_content = None
                try:
                    if existing_story and existing_story.id:
                        try:
                            existing_story = MStory.objects.get(id=existing_story.id)
                        except ValidationError:
                            existing_story, _ = MStory.find_story(
                                existing_story.story_feed_id, existing_story.id, original_only=True
                            )
                    elif existing_story and existing_story.story_hash:
                        existing_story, _ = MStory.find_story(
                            existing_story.story_feed_id, existing_story.story_hash, original_only=True
                        )
                    else:
                        raise MStory.DoesNotExist
                except (MStory.DoesNotExist, OperationError) as e:
                    ret_values["error"] += 1
                    if verbose:
                        logging.info(
                            "   ---> [%-30s] ~SN~FROperation on existing story: %s - %s"
                            % (self.feed_title[:30], story.get("guid"), e)
                        )
                    continue
                if existing_story.story_original_content_z:
                    original_content = zlib.decompress(existing_story.story_original_content_z)
                elif existing_story.story_content_z:
                    original_content = zlib.decompress(existing_story.story_content_z)
                if story_content and len(story_content) > 10:
                    if "<code" in story_content:
                        # Don't mangle stories with code, just use new
                        story_content_diff = story_content
                    else:
                        story_content_diff = htmldiff(smart_str(original_content), smart_str(story_content))
                else:
                    story_content_diff = original_content
                # logging.debug("\t\tDiff: %s %s %s" % diff.getStats())
                # logging.debug("\t\tDiff content: %s" % diff.getDiff())
                # if existing_story.story_title != story.get('title'):
                #    logging.debug('\tExisting title / New: : \n\t\t- %s\n\t\t- %s' % (existing_story.story_title, story.get('title')))
                if existing_story.story_hash != story.get("story_hash"):
                    try:
                        self.update_story_with_new_guid(existing_story, story.get("guid"))
                        # The migration walked every recent reader; the lease is checked
                        # again before this story's own write.
                        renew_merge_feeds_locks()
                    except LockError as e:
                        logging.debug(
                            "   ---> [%-30s] ~FRLease lost while migrating a story's identifier, leaving the rest "
                            "to the next fetch: %s" % (self.log_title[:30], e)
                        )
                        ret_values["lease_lost"] = True
                        break

                if verbose:
                    logging.debug(
                        "- Updated story in feed (%s - %s): %s / %s"
                        % (self.feed_title, story.get("title"), len(story_content_diff), len(story_content))
                    )

                existing_story.story_feed = self.pk
                existing_story.story_title = story.get("title")
                existing_story.story_content = story_content_diff
                existing_story.story_latest_content = story_content
                existing_story.story_original_content = original_content
                existing_story.story_author_name = story.get("author")
                existing_story.story_permalink = story_link
                existing_story.story_guid = story.get("guid")
                existing_story.story_tags = story_tags
                existing_story.original_text_z = None  # Reset Text view cache
                # Do not allow publishers to change the story date once a story is published.
                # Leads to incorrect unread story counts.
                if replace_story_date:
                    existing_story.story_date = story.get("published")  # Really shouldn't do this.
                existing_story.extract_image_urls(force=True)
                try:
                    existing_story.save()
                    ret_values["updated"] += 1
                except (IntegrityError, OperationError):
                    ret_values["error"] += 1
                    if verbose:
                        logging.info(
                            "   ---> [%-30s] ~SN~FRIntegrityError on updated story: %s"
                            % (self.feed_title[:30], story.get("title")[:30])
                        )
                except ValidationError:
                    ret_values["error"] += 1
                    if verbose:
                        logging.info(
                            "   ---> [%-30s] ~SN~FRValidationError on updated story: %s"
                            % (self.feed_title[:30], story.get("title")[:30])
                        )
                if self.search_indexed:
                    existing_story.index_story_for_search()
            else:
                ret_values["same"] += 1
                if verbose:
                    logging.debug(
                        "Unchanged story (%s): %s / %s "
                        % (story.get("story_hash"), story.get("guid"), story.get("title"))
                    )

        # Only index new stories for discover on feeds that have already been bulk-indexed
        # (i.e., a user has used the Discover feature, triggering index_stories_for_discover).
        if discover_story_ids and not self.is_authenticated_feed:
            if self.discover_indexed and self.archive_subscribers and self.archive_subscribers > 0:
                from apps.relevance.tasks import ScoreFetchedStories

                IndexDiscoverStories.apply_async(
                    kwargs=dict(story_ids=discover_story_ids),
                    queue="discover_indexer",
                    time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
                    link=ScoreFetchedStories.si(feed_id=self.pk, story_hashes=discover_story_ids),
                )
            elif not self.discover_indexed:
                logging.debug(f" ---> ~FBSkipping discover queue for {self}: not discover-indexed")
            elif not self.archive_subscribers or self.archive_subscribers <= 0:
                logging.debug(f" ---> ~FBSkipping discover queue for {self}: no archive subscribers")

        # Schedule story clustering for feeds with archive subscribers
        if discover_story_ids and not self.is_authenticated_feed and (self.archive_subscribers or 0) > 0:
            from apps.statistics.models import MStatistics

            clustering_writes_disabled = MStatistics.get("clustering_writes_disabled")
            if not clustering_writes_disabled:
                from apps.clustering.tasks import ComputeStoryClusters

                r_update = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
                if r_update.set("cluster_queued:%s" % self.pk, 1, nx=True, ex=60 * 60 * 6):
                    ComputeStoryClusters.apply_async(
                        kwargs=dict(feed_id=self.pk),
                        queue="update_feeds",
                    )

        # Hand back the hashes of the stories actually created this run. AI prompt
        # classifiers need to know precisely which stories are new: inferring them
        # by taking the newest N by date silently picks the wrong stories whenever
        # a feed publishes out of order. See utils/feed_fetcher.py.
        ret_values["new_story_hashes"] = discover_story_ids

        return ret_values

    def update_story_with_new_guid(self, existing_story, new_story_guid):
        from apps.reader.models import RUserStory
        from apps.social.models import MSharedStory

        old_hash = existing_story.story_hash
        new_hash = MStory.ensure_story_hash(new_story_guid, self.pk)
        # Walks every recent reader of the feed, renewing the fetch lease as it goes. The
        # story's old Redis and search entries go only after that walk and one more lease
        # check: a lease lost in the walk leaves the story exactly as it was, findable by
        # its old hash, so the next fetch matches it again and redoes the migration (the
        # read-state copies the walk already made are idempotent) instead of inserting a
        # duplicate with no read state.
        RUserStory.switch_hash(feed=self, old_hash=old_hash, new_hash=new_hash)
        renew_merge_feeds_locks()
        existing_story.remove_from_redis()
        existing_story.remove_from_search_index()

        shared_stories = MSharedStory.objects.filter(story_feed_id=self.pk, story_hash=old_hash)
        for story in shared_stories:
            story.story_guid = new_story_guid
            story.story_hash = new_hash
            try:
                story.save()
            except NotUniqueError:
                # Story is already shared, skip.
                pass

    def save_popular_tags(self, feed_tags=None, verbose=False):
        if not feed_tags:
            # Use aggregation pipeline instead of item_frequencies (which uses MapReduce)
            pipeline = [
                {"$match": {"story_feed_id": self.pk, "story_tags": {"$exists": True}}},
                {"$unwind": "$story_tags"},
                {"$group": {"_id": "$story_tags", "count": {"$sum": 1}}},
                {"$match": {"count": {"$gt": 0}}},
                {"$sort": {"count": -1}},
                {"$limit": 25},
            ]
            feed_tags = [(r["_id"], r["count"]) for r in MStory._get_collection().aggregate(pipeline)]
        popular_tags = json.encode(feed_tags)
        if verbose:
            print("Found %s tags: %s" % (len(feed_tags), popular_tags))

        # TODO: This len() bullshit will be gone when feeds move to mongo
        #       On second thought, it might stay, because we don't want
        #       popular tags the size of a small planet. I'm looking at you
        #       Tumblr writers.
        if len(popular_tags) < 1024:
            if self.data.popular_tags != popular_tags:
                self.data.popular_tags = popular_tags
                self.data.save(update_fields=["popular_tags"])
            return

        tags_list = []
        if feed_tags and isinstance(feed_tags, str):
            tags_list = json.decode(feed_tags)
        if len(tags_list) >= 1:
            self.save_popular_tags(tags_list[:-1])

    def save_popular_authors(self, feed_authors=None):
        if not feed_authors:
            # Use aggregation pipeline instead of iterating all stories in Python
            pipeline = [
                {"$match": {"story_feed_id": self.pk, "story_author_name": {"$nin": [None, ""]}}},
                {"$group": {"_id": "$story_author_name", "count": {"$sum": 1}}},
                {"$sort": {"count": -1}},
                {"$limit": 20},
            ]
            feed_authors = [(r["_id"], r["count"]) for r in MStory._get_collection().aggregate(pipeline)]

        popular_authors = json.encode(feed_authors)
        if len(popular_authors) < 1023:
            if self.data.popular_authors != popular_authors:
                self.data.popular_authors = popular_authors
                self.data.save(update_fields=["popular_authors"])
            return

        if len(feed_authors) > 1:
            self.save_popular_authors(feed_authors=feed_authors[:-1])

    @classmethod
    def trim_old_stories(cls, start=0, verbose=True, dryrun=False, total=0, end=None):
        now = datetime.datetime.now()
        month_ago = now - datetime.timedelta(days=settings.DAYS_OF_STORY_HASHES)
        feed_count = end or Feed.objects.latest("pk").pk

        for feed_id in range(start, feed_count):
            if feed_id % 1000 == 0:
                print(
                    "\n\n -------------------------- %s (%s deleted so far) --------------------------\n\n"
                    % (feed_id, total)
                )
            try:
                feed = Feed.objects.get(pk=feed_id)
            except Feed.DoesNotExist:
                continue
            # Ensure only feeds with no active subscribers are being trimmed
            if (
                feed.active_subscribers <= 0
                and (not feed.archive_subscribers or feed.archive_subscribers <= 0)
                and (not feed.last_story_date or feed.last_story_date < month_ago)
            ):
                # 1 month since last story = keep 5 stories, >6 months since, only keep 1 story
                months_ago = 6
                if feed.last_story_date:
                    months_ago = int((now - feed.last_story_date).days / 30.0)
                cutoff = max(1, 6 - months_ago)
                if dryrun:
                    print(" DRYRUN: %s cutoff - %s" % (cutoff, feed))
                else:
                    total += MStory.trim_feed(feed=feed, cutoff=cutoff, verbose=verbose)
            else:
                if dryrun:
                    print(" DRYRUN: %s/%s cutoff - %s" % (cutoff, feed.story_cutoff, feed))
                else:
                    total += feed.trim_feed(verbose=verbose)

        print(" ---> Deleted %s stories in total." % total)

    @property
    def story_cutoff(self):
        return self.number_of_stories_to_store()

    def number_of_stories_to_store(self, pre_archive=False, published_count=0):
        cutoff, _ = self.story_retention(pre_archive=pre_archive, published_count=published_count)
        return cutoff

    def story_retention(self, pre_archive=False, published_count=0):
        """How many stories this feed keeps, and whether the no-reads cap set that number.
        published_count is the number of stories in the feed's current response.
        apps/rss_feeds/models.py"""
        if self.archive_subscribers and self.archive_subscribers > 0 and not pre_archive:
            return 10000, False

        cutoff = 500
        if self.active_subscribers <= 0:
            cutoff = 25
        elif self.active_premium_subscribers < 1:
            cutoff = 100
        elif self.active_premium_subscribers <= 2:
            cutoff = 200
        elif self.active_premium_subscribers <= 5:
            cutoff = 300
        elif self.active_premium_subscribers <= 10:
            cutoff = 350
        elif self.active_premium_subscribers <= 15:
            cutoff = 400
        elif self.active_premium_subscribers <= 20:
            cutoff = 450

        if self.active_subscribers and self.average_stories_per_month < 5 and self.stories_last_month < 5:
            cutoff /= 2
        if (
            self.active_premium_subscribers <= 1
            and self.average_stories_per_month <= 1
            and self.stories_last_month <= 1
        ):
            cutoff /= 2

        r = redis.Redis(connection_pool=settings.REDIS_FEED_READ_POOL)
        pipeline = r.pipeline()
        read_stories_per_week = []
        now = datetime.datetime.now()

        # Check to see how many stories have been read each week since the feed's days of story hashes
        for weeks_back in range(2 * int(math.floor(settings.DAYS_OF_STORY_HASHES / 7))):
            weeks_ago = now - datetime.timedelta(days=7 * weeks_back)
            week_of_year = weeks_ago.strftime("%Y-%U")
            feed_read_key = "fR:%s:%s" % (self.pk, week_of_year)
            pipeline.get(feed_read_key)
        read_stories_per_week = pipeline.execute()
        read_stories_last_month = sum([int(rs) for rs in read_stories_per_week if rs])
        unread_capped = False
        if not pre_archive and read_stories_last_month == 0:
            unread_capped = True
            original_cutoff = cutoff
            # apps/rss_feeds/models.py still keeps every story in the feed's current response, so a feed that
            # posts a whole issue at once (forum #13884) isn't cut to its newest 10 the moment it arrives, and
            # stories it trimmed aren't re-added as new on every fetch.
            cutoff = min(cutoff, max(FEWEST_STORIES_KEPT, published_count))
            try:
                logging.debug(
                    "   ---> [%-30s] ~FBTrimming down to ~SB%s (instead of %s)~SN stories (~FM%s~FB)"
                    % (
                        self.log_title[:30],
                        cutoff,
                        original_cutoff,
                        (
                            self.last_story_date.strftime("%Y-%m-%d")
                            if self.last_story_date
                            else "No last story date"
                        ),
                    )
                )
            except ValueError as e:
                logging.debug("   ***> [%-30s] Error trimming: %s" % (self.log_title[:30], e))
                pass

        if getattr(settings, "OVERRIDE_STORY_COUNT_MAX", None):
            cutoff = settings.OVERRIDE_STORY_COUNT_MAX

        return int(cutoff), unread_capped

    def trim_feed(self, verbose=False, cutoff=None, fetched_story_hashes=None):
        if not cutoff and self.active_subscribers <= 0 and self.has_reader_within_unread_window():
            # The fetch that finds every reader away SUBSCRIBER_EXPIRE days is the feed's last until
            # one comes back, but they keep DAYS_OF_UNREAD days of unread stories, which story_retention's
            # no-readers cutoff of 25 would delete. Feed.trim_if_abandoned trims it once that has passed.
            return 0

        fetched_story_hashes = fetched_story_hashes or []
        keep_story_hashes = None
        if not cutoff:
            cutoff, unread_capped = self.story_retention(published_count=len(fetched_story_hashes))
            if unread_capped:
                # apps/rss_feeds/models.py ranks the current response first only under the no-reads cap;
                # read and archive feeds keep trimming purely by date.
                keep_story_hashes = fetched_story_hashes

        stories_removed = MStory.trim_feed(
            feed=self, cutoff=cutoff, verbose=verbose, keep_story_hashes=keep_story_hashes
        )

        if not self.fs_size_bytes:
            self.count_fs_size_bytes()

        return stories_removed

    def subscriber_feed_ids(self):
        """The original feed and its branches, which count_subscribers counts subscribers across.
        apps/rss_feeds/models.py"""
        feed_ids = list(
            Feed.objects.filter(branch_from_feed=self.original_feed_id).values_list("pk", flat=True)
        )
        feed_ids.append(self.original_feed_id)
        return feed_ids

    def has_reader_within_unread_window(self):
        """Whether anyone subscribed has been seen in the last DAYS_OF_UNREAD days and so may still
        have unread stories here. apps/rss_feeds/models.py"""
        from apps.reader.models import UserSubscription

        unread_window_start = datetime.datetime.now() - datetime.timedelta(days=settings.DAYS_OF_UNREAD)
        return UserSubscription.objects.filter(
            feed__in=self.subscriber_feed_ids(),
            active=True,
            user__profile__last_seen_on__gte=unread_window_start,
        ).exists()

    def active_archive_subscriptions(self):
        """Active Archive subscriptions across the original feed and its branches (apps/rss_feeds/models.py)."""
        from apps.reader.models import UserSubscription

        return UserSubscription.objects.filter(
            feed__in=self.subscriber_feed_ids(), active=True, user__profile__is_archive=True
        )

    @classmethod
    def abandoned_feed_candidates(cls):
        """Feeds that may be abandoned: no active or Archive subscribers, and no fetch in
        DAYS_OF_UNREAD - SUBSCRIBER_EXPIRE days. A feed stops being fetched once its last reader
        has been away SUBSCRIBER_EXPIRE days, so a last fetch that old means nobody has been seen
        in DAYS_OF_UNREAD days. Feed.trim_if_abandoned confirms that before deleting anything.
        apps/rss_feeds/models.py"""
        unfetched_since = datetime.datetime.now() - datetime.timedelta(
            days=settings.DAYS_OF_UNREAD - settings.SUBSCRIBER_EXPIRE
        )
        return cls.objects.filter(active_subscribers__lte=0, last_update__lte=unfetched_since).exclude(
            archive_subscribers__gt=0
        )

    @classmethod
    def trim_if_abandoned(cls, feed_id, dryrun=False):
        """Trims a feed nobody can still read and returns how many stories went, or in a dry run,
        about how many would. Nothing fetches a feed without active subscribers, so the trim after
        each fetch (utils/feed_fetcher.py) stops once its last reader leaves, and a feed an Archive
        subscriber left kept up to 10,000 stories. Readers keep DAYS_OF_UNREAD days of unread
        stories and Archive subscribers keep everything, so a feed is abandoned only once it has no
        Archive subscriber and no subscriber has been seen in that long.
        apps/rss_feeds/models.py"""
        stored = MStory.objects(story_feed_id=feed_id).count()
        if stored <= FEWEST_STORIES_KEPT:
            return 0
        feed = cls.objects.filter(pk=feed_id).first()
        if not feed:
            return 0
        # A feed trimmed on an earlier day sits at its cutoff, often above the floor when its last
        # reader read it recently. trim_feed would delete nothing, so skip the recount and the
        # reader lookup. That only holds while the stored counts show no readers and no Archive
        # subscriber, as every daily candidate's do: a recount can then only raise the cutoff. A
        # feed named to trim_feeds --feed can carry a stale Archive count, so it's recounted first.
        cutoff = feed.story_cutoff
        stored_counts_are_quiet = feed.active_subscribers <= 0 and not (feed.archive_subscribers or 0) > 0
        if stored_counts_are_quiet and stored <= cutoff:
            return 0

        if dryrun:
            # A dry run writes nothing, so instead of recounting it asks what a recount would find,
            # then estimates with the counts that recount would store for an abandoned feed.
            if feed.active_archive_subscriptions().exists() or feed.has_reader_within_unread_window():
                return 0
            feed.active_subscribers = 0
            feed.active_premium_subscribers = 0
            feed.archive_subscribers = 0
            return max(0, stored - feed.story_cutoff)

        # Stored counts go stale, and an Archive subscriber they missed still needs every story.
        feed.count_subscribers()
        if (feed.archive_subscribers or 0) > 0:
            return 0
        if feed.has_reader_within_unread_window():
            return 0
        return feed.trim_feed()

    def count_fs_size_bytes(self):
        stories = MStory.objects.filter(story_feed_id=self.pk)
        sum_bytes = 0
        count = 0

        for story in stories:
            count += 1
            story_with_content = story.to_mongo()
            if story_with_content.get("story_content_z", None):
                story_with_content["story_content"] = zlib.decompress(story_with_content["story_content_z"])
                del story_with_content["story_content_z"]
            if story_with_content.get("original_page_z", None):
                story_with_content["original_page"] = zlib.decompress(story_with_content["original_page_z"])
                del story_with_content["original_page_z"]
            if story_with_content.get("original_text_z", None):
                story_with_content["original_text"] = zlib.decompress(story_with_content["original_text_z"])
                del story_with_content["original_text_z"]
            if story_with_content.get("story_latest_content_z", None):
                story_with_content["story_latest_content"] = zlib.decompress(
                    story_with_content["story_latest_content_z"]
                )
                del story_with_content["story_latest_content_z"]
            if story_with_content.get("story_original_content_z", None):
                story_with_content["story_original_content"] = zlib.decompress(
                    story_with_content["story_original_content_z"]
                )
                del story_with_content["story_original_content_z"]
            sum_bytes += len(bson.BSON.encode(story_with_content))

        self.fs_size_bytes = sum_bytes
        self.archive_count = count
        self.save()

        return sum_bytes

    # @staticmethod
    # def clean_invalid_ids():
    #     history = MFeedFetchHistory.objects(status_code=500, exception__contains='InvalidId:')
    #     urls = set()
    #     for h in history:
    #         u = re.split('InvalidId: (.*?) is not a valid ObjectId\\n$', h.exception)[1]
    #         urls.add((h.feed_id, u))
    #
    #     for f, u in urls:
    #         print "db.stories.remove({\"story_feed_id\": %s, \"_id\": \"%s\"})" % (f, u)

    def get_stories(
        self,
        offset=0,
        limit=25,
        order="newest",
        force=False,
        date_filter_start=None,
        date_filter_end=None,
    ):
        if order == "oldest":
            stories_db = MStory.objects(story_feed_id=self.pk).order_by("story_date")
        else:
            stories_db = MStory.objects(story_feed_id=self.pk)

        if date_filter_start:
            stories_db = stories_db.filter(story_date__gte=date_filter_start)

        if date_filter_end:
            stories_db = stories_db.filter(story_date__lt=date_filter_end)

        if date_filter_start or date_filter_end:
            start_log = date_filter_start.isoformat() if date_filter_start else ""
            end_log = date_filter_end.isoformat() if date_filter_end else ""
            logging.debug(f" ---> ~FBDate filter: start={start_log} end_exclusive={end_log}")

        stories_db = stories_db[offset : offset + limit]
        stories = self.format_stories(stories_db, self.pk)

        return stories

    @classmethod
    def find_feed_stories(cls, feed_ids, query, order="newest", offset=0, limit=25):
        story_ids = SearchStory.query(feed_ids=feed_ids, query=query, order=order, offset=offset, limit=limit)
        stories_db = MStory.objects(story_hash__in=story_ids).order_by(
            "-story_date" if order == "newest" else "story_date"
        )
        stories = cls.format_stories(stories_db)

        return stories

    @classmethod
    def query_popularity(cls, query, limit, order="newest"):
        popularity = {}
        seen_feeds = set()
        feed_title_to_id = dict()

        # Collect stories, sort by feed
        story_ids = SearchStory.global_query(query, order=order, offset=0, limit=limit)
        for story_hash in story_ids:
            feed_id, story_id = MStory.split_story_hash(story_hash)
            feed = Feed.get_by_id(feed_id)
            if not feed:
                continue
            if feed.feed_title in seen_feeds:
                feed_id = feed_title_to_id[feed.feed_title]
            else:
                feed_title_to_id[feed.feed_title] = feed_id
            seen_feeds.add(feed.feed_title)
            if feed_id not in popularity:
                # feed.update_all_statistics()
                # classifiers = feed.save_classifier_counts()
                well_read_score = feed.well_read_score()
                popularity[feed_id] = {
                    "feed_title": feed.feed_title,
                    "feed_url": feed.feed_link,
                    "num_subscribers": feed.num_subscribers,
                    "feed_id": feed.pk,
                    "story_ids": [],
                    "authors": {},
                    "read_pct": well_read_score["read_pct"],
                    "reader_count": well_read_score["reader_count"],
                    "story_count": well_read_score["story_count"],
                    "reach_score": well_read_score["reach_score"],
                    "share_count": well_read_score["share_count"],
                    "ps": 0,
                    "ng": 0,
                    "classifiers": json.decode(feed.data.feed_classifier_counts),
                }
                if popularity[feed_id]["classifiers"]:
                    for classifier in popularity[feed_id]["classifiers"].get("feed", []):
                        if int(classifier["feed_id"]) == int(feed_id):
                            popularity[feed_id]["ps"] = classifier["pos"]
                            popularity[feed_id]["ng"] = -1 * classifier["neg"]
            popularity[feed_id]["story_ids"].append(story_hash)

        sorted_popularity = sorted(list(popularity.values()), key=lambda x: x["reach_score"], reverse=True)

        # Extract story authors from feeds
        for feed in sorted_popularity:
            story_ids = feed["story_ids"]
            stories_db = MStory.objects(story_hash__in=story_ids).order_by()
            stories = cls.format_stories(stories_db)
            for story in stories:
                story["story_permalink"] = story["story_permalink"][:250]
                if story["story_authors"] not in feed["authors"]:
                    feed["authors"][story["story_authors"]] = {
                        "name": story["story_authors"],
                        "count": 0,
                        "ps": 0,
                        "ng": 0,
                        "tags": {},
                        "stories": [],
                    }
                author = feed["authors"][story["story_authors"]]
                seen = False
                for seen_story in author["stories"]:
                    if seen_story["url"] == story["story_permalink"]:
                        seen = True
                        break
                else:
                    author["stories"].append(
                        {
                            "title": story["story_title"],
                            "url": story["story_permalink"],
                            "date": story["story_date"],
                        }
                    )
                    author["count"] += 1
                if seen:
                    continue  # Don't recount tags

                if feed["classifiers"]:
                    for classifier in feed["classifiers"].get("author", []):
                        if classifier["author"] == author["name"]:
                            author["ps"] = classifier["pos"]
                            author["ng"] = -1 * classifier["neg"]

                for tag in story["story_tags"]:
                    if tag not in author["tags"]:
                        author["tags"][tag] = {"name": tag, "count": 0, "ps": 0, "ng": 0}
                    author["tags"][tag]["count"] += 1
                    if feed["classifiers"]:
                        for classifier in feed["classifiers"].get("tag", []):
                            if classifier["tag"] == tag:
                                author["tags"][tag]["ps"] = classifier["pos"]
                                author["tags"][tag]["ng"] = -1 * classifier["neg"]

            sorted_authors = sorted(list(feed["authors"].values()), key=lambda x: x["count"])
            feed["authors"] = sorted_authors

        # pprint(sorted_popularity)
        return sorted_popularity

    def well_read_score(self, user_id=None):
        """Average percentage of stories read vs published across recently active subscribers"""
        from apps.reader.models import UserSubscription
        from apps.social.models import MSharedStory

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        p = r.pipeline()

        shared_stories = MSharedStory.objects(story_feed_id=self.pk).count()

        subscribing_users = UserSubscription.objects.filter(feed_id=self.pk).values("user_id")
        subscribing_user_ids = [sub["user_id"] for sub in subscribing_users]

        for sub_user_id in subscribing_user_ids:
            if user_id and sub_user_id != user_id:
                continue
            user_rs = "RS:%s:%s" % (user_id, self.pk)
            p.scard(user_rs)

        counts = p.execute()
        counts = [c for c in counts if c > 0]
        reader_count = len(counts)

        now = datetime.datetime.now().strftime("%s")
        unread_cutoff = self.unread_cutoff.strftime("%s")
        story_count = len(r.zrangebyscore("zF:%s" % self.pk, max=now, min=unread_cutoff))
        if reader_count and story_count:
            average_pct = (sum(counts) / float(reader_count)) / float(story_count)
        else:
            average_pct = 0

        reach_score = round(average_pct * reader_count * story_count)

        return {
            "read_pct": average_pct,
            "reader_count": reader_count,
            "reach_score": reach_score,
            "story_count": story_count,
            "share_count": shared_stories,
        }

    @classmethod
    def xls_query_popularity(cls, queries, limit):
        import xlsxwriter
        from xlsxwriter.utility import xl_rowcol_to_cell

        if isinstance(queries, str):
            queries = [q.strip() for q in queries.split(",")]

        title = "NewsBlur-%s.xlsx" % slugify("-".join(queries))
        workbook = xlsxwriter.Workbook(title)
        bold = workbook.add_format({"bold": 1})
        date_format = workbook.add_format({"num_format": "mmm d yyyy"})
        unread_format = workbook.add_format({"font_color": "#E0E0E0"})

        for query in queries:
            worksheet = workbook.add_worksheet(query)
            row = 1
            col = 0
            worksheet.write(0, col, "Publisher", bold)
            worksheet.set_column(col, col, 15)
            col += 1
            worksheet.write(0, col, "Feed URL", bold)
            worksheet.set_column(col, col, 20)
            col += 1
            worksheet.write(0, col, "Reach score", bold)
            worksheet.write_comment(
                0,
                col,
                "Feeds are sorted based on this score. It's simply the # of readers * # of stories in the past 30 days * the percentage of stories that are actually read.",
            )
            worksheet.set_column(col, col, 9)
            col += 1
            worksheet.write(0, col, "# subs", bold)
            worksheet.write_comment(0, col, "Total number of subscribers on NewsBlur, not necessarily active")
            worksheet.set_column(col, col, 5)
            col += 1
            worksheet.write(0, col, "# readers", bold)
            worksheet.write_comment(
                0,
                col,
                "Total number of active subscribers who have read a story from the feed in the past 30 days.",
            )
            worksheet.set_column(col, col, 8)
            col += 1
            worksheet.write(0, col, "read pct", bold)
            worksheet.write_comment(
                0,
                col,
                "Of the active subscribers reading this feed in the past 30 days, this is the percentage of stories the average subscriber reads. Values over 100 pct signify that the feed has many shared stories, which throws off the number slightly but not significantly.",
            )
            worksheet.set_column(col, col, 8)
            col += 1
            worksheet.write(0, col, "# stories 30d", bold)
            worksheet.write_comment(
                0,
                col,
                "It's important to ignore feeds that haven't published anything in the last 30 days, which is why this is part of the Reach Score.",
            )
            worksheet.set_column(col, col, 10)
            col += 1
            worksheet.write(0, col, "# shared", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of stories from this feed that were shared on NewsBlur. This is a strong signal of interest although it is not included in the Reach Score.",
            )
            worksheet.set_column(col, col, 7)
            col += 1
            worksheet.write(0, col, "# feed pos", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this feed was trained with a thumbs up. Users use training to hide stories they don't want to see while highlighting those that they do.",
            )
            worksheet.set_column(col, col, 8)
            col += 1
            worksheet.write(0, col, "# feed neg", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this feed was trained with a thumbs down. Users use training to hide stories they don't want to see while highlighting those that they do.",
            )
            worksheet.set_column(col, col, 8)
            col += 1
            worksheet.write(0, col, "Author", bold)
            worksheet.set_column(col, col, 15)
            col += 1
            worksheet.write(0, col, "# author pos", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this author was trained with a thumbs up. Users use training to hide stories they don't want to see while highlighting those that they do.",
            )
            worksheet.set_column(col, col, 10)
            col += 1
            worksheet.write(0, col, "# author neg", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this author was trained with a thumbs down. Users use training to hide stories they don't want to see while highlighting those that they do.",
            )
            worksheet.set_column(col, col, 10)
            col += 1
            worksheet.write(0, col, "Story title", bold)
            worksheet.set_column(col, col, 30)
            col += 1
            worksheet.write(0, col, "Story URL", bold)
            worksheet.set_column(col, col, 20)
            col += 1
            worksheet.write(0, col, "Story date", bold)
            worksheet.set_column(col, col, 10)
            col += 1
            worksheet.write(0, col, "Tag", bold)
            worksheet.set_column(col, col, 15)
            col += 1
            worksheet.write(0, col, "Tag count", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this tag is used in other stories that also contain the search query.",
            )
            worksheet.set_column(col, col, 8)
            col += 1
            worksheet.write(0, col, "# tag pos", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this tag was trained with a thumbs up. Users use training to hide stories they don't want to see while highlighting those that they do.",
            )
            worksheet.set_column(col, col, 7)
            col += 1
            worksheet.write(0, col, "# tag neg", bold)
            worksheet.write_comment(
                0,
                col,
                "Number of times this tag was trained with a thumbs down. Users use training to hide stories they don't want to see while highlighting those that they do.",
            )
            worksheet.set_column(col, col, 7)
            col += 1
            popularity = cls.query_popularity(query, limit=limit)

            for feed in popularity:
                col = 0
                worksheet.write(row, col, feed["feed_title"])
                col += 1
                worksheet.write_url(row, col, feed.get("feed_url") or "")
                col += 1
                worksheet.conditional_format(
                    row,
                    col,
                    row,
                    col + 8,
                    {"type": "cell", "criteria": "==", "value": 0, "format": unread_format},
                )
                worksheet.write(
                    row,
                    col,
                    "=%s*%s*%s"
                    % (
                        xl_rowcol_to_cell(row, col + 2),
                        xl_rowcol_to_cell(row, col + 3),
                        xl_rowcol_to_cell(row, col + 4),
                    ),
                )
                col += 1
                worksheet.write(row, col, feed["num_subscribers"])
                col += 1
                worksheet.write(row, col, feed["reader_count"])
                col += 1
                worksheet.write(row, col, feed["read_pct"])
                col += 1
                worksheet.write(row, col, feed["story_count"])
                col += 1
                worksheet.write(row, col, feed["share_count"])
                col += 1
                worksheet.write(row, col, feed["ps"])
                col += 1
                worksheet.write(row, col, feed["ng"])
                col += 1
                for author in feed["authors"]:
                    row += 1
                    worksheet.conditional_format(
                        row,
                        col,
                        row,
                        col + 2,
                        {"type": "cell", "criteria": "==", "value": 0, "format": unread_format},
                    )
                    worksheet.write(row, col, author["name"])
                    worksheet.write(row, col + 1, author["ps"])
                    worksheet.write(row, col + 2, author["ng"])
                    for story in author["stories"]:
                        worksheet.write(row, col + 3, story["title"])
                        worksheet.write_url(row, col + 4, story["url"])
                        worksheet.write_datetime(row, col + 5, story["date"], date_format)
                        row += 1
                    for tag in list(author["tags"].values()):
                        worksheet.conditional_format(
                            row,
                            col + 7,
                            row,
                            col + 9,
                            {"type": "cell", "criteria": "==", "value": 0, "format": unread_format},
                        )
                        worksheet.write(row, col + 6, tag["name"])
                        worksheet.write(row, col + 7, tag["count"])
                        worksheet.write(row, col + 8, tag["ps"])
                        worksheet.write(row, col + 9, tag["ng"])
                        row += 1
        workbook.close()
        return title

    def find_stories(self, query, order="newest", offset=0, limit=25):
        story_ids = SearchStory.query(
            feed_ids=[self.pk], query=query, order=order, offset=offset, limit=limit
        )
        stories_db = MStory.objects(story_hash__in=story_ids).order_by(
            "-story_date" if order == "newest" else "story_date"
        )

        stories = self.format_stories(stories_db, self.pk)

        return stories

    @classmethod
    def format_stories(cls, stories_db, feed_id=None, include_permalinks=False):
        stories = []
        for story_db in stories_db:
            story = cls.format_story(story_db, feed_id, include_permalinks=include_permalinks)
            stories.append(story)

        return stories

    @classmethod
    def format_story(cls, story_db, feed_id=None, text=False, include_permalinks=False, show_changes=False):
        if isinstance(story_db.story_content_z, str):
            story_db.story_content_z = base64.b64decode(story_db.story_content_z)

        story_content = ""
        latest_story_content = None
        has_changes = False
        if (
            not show_changes
            and hasattr(story_db, "story_latest_content_z")
            and story_db.story_latest_content_z
        ):
            try:
                latest_story_content = smart_str(zlib.decompress(story_db.story_latest_content_z))
            except DjangoUnicodeDecodeError:
                latest_story_content = zlib.decompress(story_db.story_latest_content_z)
        if story_db.story_content_z:
            story_content = smart_str(zlib.decompress(story_db.story_content_z))

        if "<ins" in story_content or "<del" in story_content:
            has_changes = True
        if not show_changes and latest_story_content:
            story_content = latest_story_content
        story_title = story_db.story_title
        blank_story_title = False
        if not story_title:
            blank_story_title = True
            if story_content:
                story_title = strip_tags(story_content)
            if not story_title and story_db.story_permalink:
                story_title = story_db.story_permalink
            if story_title and len(story_title) > 80:
                story_title = story_title[:80] + "..."
            if not story_title:
                story_title = "Untitled"

        story = {}
        story["story_hash"] = getattr(story_db, "story_hash", None)
        story["story_tags"] = story_db.story_tags or []
        story_date = story_db.story_date or datetime.datetime.now()
        story["story_date"] = story_date.replace(tzinfo=None)
        story["story_timestamp"] = story_date.strftime("%s")
        story["story_authors"] = story_db.story_author_name or ""
        story["story_title"] = story_title
        if blank_story_title:
            story["story_title_blank"] = True
        if "tumblr_blog" in story_content and not show_changes:
            # apps/rss_feeds/models.py: Tumblr reblog chains go to clients as a flat thread.
            # Only this copy changes, the stored story keeps Tumblr's markup. The story
            # changes view is left alone because its <ins> and <del> tags mark up that markup.
            story_content = flatten_tumblr_reblogs(story_content, story_db.story_permalink)
        story["story_content"] = story_content
        story["story_permalink"] = story_db.story_permalink
        story["image_urls"] = story_db.image_urls
        story["secure_image_urls"] = cls.secure_image_urls(story_db.image_urls)
        story["secure_image_thumbnails"] = cls.secure_image_thumbnails(story_db.image_urls)
        story["story_feed_id"] = feed_id or story_db.story_feed_id
        story["has_modifications"] = has_changes
        story["comment_count"] = story_db.comment_count if hasattr(story_db, "comment_count") else 0
        story["comment_user_ids"] = story_db.comment_user_ids if hasattr(story_db, "comment_user_ids") else []
        story["share_count"] = story_db.share_count if hasattr(story_db, "share_count") else 0
        story["share_user_ids"] = story_db.share_user_ids if hasattr(story_db, "share_user_ids") else []
        story["guid_hash"] = story_db.guid_hash if hasattr(story_db, "guid_hash") else None
        if hasattr(story_db, "source_user_id"):
            story["source_user_id"] = story_db.source_user_id
        story["id"] = story_db.story_guid or story_db.story_date
        if hasattr(story_db, "starred_date"):
            story["starred_date"] = story_db.starred_date
        if hasattr(story_db, "user_tags"):
            story["user_tags"] = story_db.user_tags
        if hasattr(story_db, "user_notes"):
            story["user_notes"] = story_db.user_notes
        if hasattr(story_db, "highlights"):
            story["highlights"] = story_db.highlights
        if hasattr(story_db, "shared_date"):
            story["shared_date"] = story_db.shared_date
        if hasattr(story_db, "comments"):
            story["comments"] = story_db.comments
        if hasattr(story_db, "user_id"):
            story["user_id"] = story_db.user_id
        if include_permalinks and hasattr(story_db, "blurblog_permalink"):
            story["blurblog_permalink"] = story_db.blurblog_permalink()
        if text:
            soup = BeautifulSoup(story["story_content"], features="lxml")
            text = "".join(soup.findAll(text=True))
            text = re.sub(r"\n+", "\n\n", text)
            text = re.sub(r"\t+", "\t", text)
            story["text"] = text

        return story

    # Compiled regex for YouTube embed URL matching (used by apply_youtube_captions)
    YOUTUBE_EMBED_RE = re.compile(
        r'src=["\']https?://(?:www\.)?(?:youtube\.com|youtube-nocookie\.com)/embed/[^"\']*["\']'
    )

    @staticmethod
    def apply_youtube_captions(story_content):
        """
        Transform YouTube embed URLs to enable captions by adding cc_load_policy=1.
        This makes captions show by default when videos are played.
        """
        if not story_content:
            return story_content

        def add_captions_param(match):
            url = match.group(0)
            if "cc_load_policy" in url:
                return url
            if "?" in url:
                if url.endswith('"') or url.endswith("'"):
                    quote = url[-1]
                    return url[:-1] + "&cc_load_policy=1" + quote
                return url + "&cc_load_policy=1"
            else:
                if url.endswith('"') or url.endswith("'"):
                    quote = url[-1]
                    return url[:-1] + "?cc_load_policy=1" + quote
                return url + "?cc_load_policy=1"

        return Feed.YOUTUBE_EMBED_RE.sub(add_captions_param, story_content)

    @classmethod
    def secure_image_urls(cls, urls):
        signed_urls = [
            create_imageproxy_signed_url(settings.IMAGES_URL, settings.IMAGES_SECRET_KEY, url) for url in urls
        ]
        return dict(zip(urls, signed_urls))

    @classmethod
    def secure_image_thumbnails(cls, urls, size=192):
        signed_urls = [
            create_imageproxy_signed_url(settings.IMAGES_URL, settings.IMAGES_SECRET_KEY, url, size)
            for url in urls
        ]
        return dict(zip(urls, signed_urls))

    def get_tags(self, entry):
        fcat = []
        if "tags" in entry:
            for tcat in entry.tags:
                term = None
                if hasattr(tcat, "label") and tcat.label:
                    term = tcat.label
                elif hasattr(tcat, "term") and tcat.term:
                    term = tcat.term
                if not term or "CDATA" in term:
                    continue
                qcat = term.strip()
                if "," in qcat or "/" in qcat:
                    qcat = qcat.replace(",", "/").split("/")
                else:
                    qcat = [qcat]
                for zcat in qcat:
                    tagname = zcat.lower()
                    while "  " in tagname:
                        tagname = tagname.replace("  ", " ")
                    tagname = tagname.strip()
                    if not tagname or tagname == " ":
                        continue
                    fcat.append(tagname)
        fcat = [strip_tags(t)[:250] for t in fcat[:12]]
        return fcat

    @classmethod
    def get_permalink(cls, entry):
        link = entry.get("link")
        # feedparser flattens RBC's nested related links into the alternates.
        # The article's own URL ends with its news ID in either link order.
        article_id = entry.get("rbc_news_news_id")
        if article_id:
            for alternate in entry.get("links") or []:
                href = alternate.get("href")
                if alternate.get("rel") != "alternate" or not isinstance(href, str):
                    continue
                try:
                    parsed = urllib.parse.urlsplit(href)
                except ValueError:
                    continue
                if (
                    parsed.scheme in ("http", "https")
                    and parsed.hostname
                    and parsed.path.rstrip("/").rsplit("/", 1)[-1] == article_id
                ):
                    link = href
                    break
        if not link:
            links = entry.get("links")
            if links:
                link = links[0].get("href")
        if not link:
            link = entry.get("id")
        if link:
            link = cls.resolve_google_redirect_url(link)
        return link

    @staticmethod
    def resolve_google_redirect_url(url):
        """Extract the actual URL from Google redirect URLs.

        Google Alerts (and other Google services) wrap article links in redirect
        URLs like: https://www.google.com/url?rct=j&sa=t&url=ACTUAL_URL&...
        These return a JavaScript redirect page rather than an HTTP redirect,
        so requests/Mercury parser can't follow them. Extract the real URL from
        the 'url' query parameter instead.

        This runs for every entry on every fetch (get_permalink), so it must never make a
        network request. Google News article tokens, which need one, are decoded only when
        a story's text is fetched: see resolve_google_news_article_url.
        """
        try:
            parsed = urllib.parse.urlparse(url)
            if parsed.hostname in ("www.google.com", "google.com") and parsed.path == "/url":
                qs = urllib.parse.parse_qs(parsed.query)
                actual_url = qs.get("url", [None])[0]
                if actual_url:
                    return actual_url
        except Exception:
            pass
        return url

    @staticmethod
    def resolve_google_news_article_url(url):
        """Decode a Google News story link to the article it points at.

        Google News feeds link every story through
        https://news.google.com/rss/articles/<token>. Following that from NewsBlur's
        servers in the EU lands on Google's cookie consent wall rather than the article,
        and the consent boilerplate was being shown as the story text (forum #13827).
        Decoding costs up to two HTTP requests (MStory._decode_google_news_url), so only
        TextImporter calls this, once per original-text fetch; never get_permalink, which
        runs for every entry on every feed fetch. When the decode endpoint fails, the link
        is returned untouched and TextImporter refuses the consent page instead
        (apps/rss_feeds/text_importer.py).
        """
        if not is_google_news_url(url):
            return url
        try:
            decoded_url = MStory._decode_google_news_url(url)
        except Exception:
            decoded_url = None
        return decoded_url or url

    def _exists_story(self, story, story_content, existing_stories, new_story_hashes, lightweight=False):
        story_in_system = None
        story_has_changed = False
        story_link = self.get_permalink(story)
        existing_stories_hashes = list(existing_stories.keys())
        story_pub_date = story.get("published")
        # story_published_now = story.get('published_now', False)
        # start_date = story_pub_date - datetime.timedelta(hours=8)
        # end_date = story_pub_date + datetime.timedelta(hours=8)

        for existing_story in list(existing_stories.values()):
            content_ratio = 0
            # existing_story_pub_date = existing_story.story_date

            if isinstance(existing_story.id, str):
                # Correcting a MongoDB bug
                existing_story.story_guid = existing_story.id

            if story.get("story_hash") == existing_story.story_hash:
                story_in_system = existing_story
            elif (
                story.get("story_hash") in existing_stories_hashes
                and story.get("story_hash") != existing_story.story_hash
            ):
                # Story already exists but is not this one
                continue
            elif (
                existing_story.story_hash in new_story_hashes
                and story.get("story_hash") != existing_story.story_hash
            ):
                # Story coming up later
                continue

            if "story_latest_content_z" in existing_story:
                existing_story_content = smart_str(zlib.decompress(existing_story.story_latest_content_z))
            elif "story_latest_content" in existing_story:
                existing_story_content = existing_story.story_latest_content
            elif "story_content_z" in existing_story:
                existing_story_content = smart_str(zlib.decompress(existing_story.story_content_z))
            elif "story_content" in existing_story:
                existing_story_content = existing_story.story_content
            else:
                existing_story_content = ""

            # Title similarity + content distance, checking if story changed
            title_ratio = difflib.SequenceMatcher(
                None, story.get("title", ""), existing_story.story_title
            ).ratio()
            if title_ratio < 0.75:
                continue

            story_timedelta = existing_story.story_date - story_pub_date
            # logging.debug('Story pub date: %s %s (%s, %s)' % (existing_story.story_date, story_pub_date, title_ratio, story_timedelta))
            if abs(story_timedelta.days) >= 2:
                continue

            seq = difflib.SequenceMatcher(None, story_content, existing_story_content)

            similar_length_min = 1000
            if existing_story.story_permalink == story_link and existing_story.story_title == story.get(
                "title"
            ):
                similar_length_min = 20

            # Skip content check if already failed due to a timeout. This way we catch titles
            if lightweight:
                continue

            if (
                seq
                and story_content
                and len(story_content) > similar_length_min
                and existing_story_content
                and seq.real_quick_ratio() > 0.9
                and seq.quick_ratio() > 0.95
            ):
                content_ratio = seq.ratio()

            if content_ratio > 0.98:
                # Defer pure-Python O(N*M) levenshtein_distance until content matches so rejected
                # pairs skip quadratic DP (apps/rss_feeds/models.py _exists_story).
                story_title_difference = abs(
                    levenshtein_distance(story.get("title"), existing_story.story_title)
                )

                if story_title_difference > 0:
                    story_in_system = existing_story
                    if settings.DEBUG:
                        logging.debug(
                            "   ---> Title difference - %s/%s (%s): %s"
                            % (
                                story.get("title"),
                                existing_story.story_title,
                                story_title_difference,
                                content_ratio,
                            )
                        )
                    story_has_changed = True
                    break

                # More restrictive content distance, still no story match
                if not story_in_system:
                    if settings.DEBUG:
                        logging.debug(
                            "   ---> Content difference - %s/%s (%s): %s"
                            % (
                                story.get("title"),
                                existing_story.story_title,
                                story_title_difference,
                                content_ratio,
                            )
                        )
                    story_in_system = existing_story
                    story_has_changed = True
                    break

            if story_in_system and not story_has_changed:
                if story_content != existing_story_content:
                    if settings.DEBUG:
                        logging.debug(
                            "   ---> Content difference - %s (%s)/%s (%s)"
                            % (
                                story.get("title"),
                                len(story_content),
                                existing_story.story_title,
                                len(existing_story_content),
                            )
                        )
                    story_has_changed = True
                if story_link != existing_story.story_permalink:
                    if settings.DEBUG:
                        logging.debug(
                            "   ---> Permalink difference - %s/%s"
                            % (story_link, existing_story.story_permalink)
                        )
                    story_has_changed = True
                # if story_pub_date != existing_story.story_date:
                #     story_has_changed = True
                break

        # if story_has_changed or not story_in_system:
        #     print 'New/updated story: %s' % (story),
        return story_in_system, story_has_changed

    def has_solo_mega_subscriber(self):
        """True when this feed's single active subscriber carries more feeds than the
        Premium limit.

        A mega subscriber (a Pro/Archive user with thousands of feeds) shouldn't put
        feeds only they read on the fastest fetch schedule: one Pro user importing
        thousands of YouTube channels can burn the shared YouTube API quota for everyone.
        Feeds with 2+ active subscribers are never penalized. See
        apps/rss_feeds/models.py get_next_scheduled_update.
        """
        from apps.profile.models import Profile
        from apps.reader.models import UserSubscription

        if self.active_subscribers != 1:
            return False

        user_ids = list(
            UserSubscription.objects.filter(feed=self, active=True).values_list("user_id", flat=True)[:2]
        )
        if len(user_ids) != 1:
            return False

        # Count only active subscriptions, matching how the Premium feed limit is
        # enforced: muted/inactive rows don't count against a user's limit
        subscription_count = UserSubscription.objects.filter(user_id=user_ids[0], active=True).count()
        return subscription_count > Profile.PREMIUM_FEED_LIMIT

    def proxy_budget_subscriber_ids(self, limit=20):
        """The readers a proxied (ScrapingBee) fetch of this feed is charged to, capped at
        `limit` so a popular feed doesn't cost a pipeline of thousands of Redis writes. See
        RScrapingBee.users_over_budget in apps/statistics/rscrapingbee.py.
        """
        from apps.reader.models import UserSubscription

        return list(
            UserSubscription.objects.filter(feed=self)
            .order_by("pk")
            .values_list("user_id", flat=True)[:limit]
        )

    def has_dormant_sole_subscriber(self, days=None):
        """True when nobody who is still around reads this feed: it has at most one
        subscriber and that subscriber hasn't been seen in `days` (default
        settings.SCRAPINGBEE_DORMANT_SUBSCRIBER_DAYS), or it has no subscription at all.

        Forbidden feeds are fetched through ScrapingBee at a credit apiece
        (utils/feed_fetcher.py), and half of the 237K single-subscriber forbidden feeds
        belong to accounts idle for over a year (September 2026 audit), so the paid proxy
        is skipped for them. The check runs on every fetch, so the proxy resumes as soon
        as the reader is seen again; loading the feed list also schedules their stale
        feeds right away (apps/reader/views.py). Feeds with 2+ subscribers are never
        affected, and the real subscription rows win over a stale num_subscribers.
        """
        from apps.profile.models import Profile
        from apps.reader.models import UserSubscription

        if self.num_subscribers is not None and self.num_subscribers > 1:
            return False
        if days is None:
            days = getattr(settings, "SCRAPINGBEE_DORMANT_SUBSCRIBER_DAYS", 365)

        user_ids = list(UserSubscription.objects.filter(feed=self).values_list("user_id", flat=True)[:2])
        if len(user_ids) > 1:
            return False
        if not user_ids:
            return True

        last_seen = Profile.objects.filter(user_id=user_ids[0]).values_list("last_seen_on", flat=True).first()
        if not last_seen:
            return True
        return last_seen < datetime.datetime.now() - datetime.timedelta(days=days)

    def has_multiple_active_subscribers(self):
        """True when at least two readers of this feed have been seen inside
        settings.SUBSCRIBER_EXPIRE days, the same window count_subscribers uses for
        active_subscribers.

        The per-reader ScrapingBee budget (RScrapingBee.users_over_budget in
        apps/statistics/rscrapingbee.py) is meant to stop one reader's pile of
        single-subscriber forbidden feeds from draining the plan. A feed shared by several
        active readers is the opposite case: one proxied fetch serves all of them, so
        FetchFeed.should_skip_paid_proxy (utils/feed_fetcher.py) never rations it by its
        readers' budgets. Forum #13832: TMZ, with dozens of active readers, stopped
        updating because its 20 oldest subscribers had each spent their one-credit share.

        The cached active_subscribers count answers when it is 2 or more. When it says 0
        or 1 it may just be stale, so the real subscription rows decide, unless
        num_subscribers already says there is at most one reader in total.
        """
        from apps.reader.models import UserSubscription

        if self.active_subscribers is not None and self.active_subscribers > 1:
            return True
        if self.num_subscribers is not None and self.num_subscribers <= 1:
            return False

        seen_since = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE)
        active_readers = UserSubscription.objects.filter(
            feed=self, user__profile__last_seen_on__gte=seen_since
        ).values_list("user_id", flat=True)[:2]
        return len(active_readers) > 1

    def get_next_scheduled_update(self, force=False, verbose=True, premium_speed=False, pro_speed=False):
        if self.min_to_decay and not force and not premium_speed:
            if verbose:
                logging.debug(
                    "   ---> [%-30s] Using cached min_to_decay: %s min"
                    % (self.log_title[:30], self.min_to_decay)
                )
            return self.min_to_decay

        from apps.notifications.models import MUserFeedNotification

        if premium_speed:
            self.active_premium_subscribers += 1
        if pro_speed:
            self.pro_subscribers += 1

        spd = self.stories_last_month / 30.0
        # Weighted subscriber calculation: premium users count fully, regular users count as 1/10
        subs = self.active_premium_subscribers + (
            (self.active_subscribers - self.active_premium_subscribers) / 10.0
        )
        notification_count = MUserFeedNotification.objects.filter(feed_id=self.pk).count()

        if verbose:
            logging.debug(
                "   ---> [%-30s] ~FBWeighted subscriber calculation:~SN %.1f = %s premium + (%s-%s)/10 regular"
                % (
                    self.log_title[:30],
                    subs,
                    self.active_premium_subscribers,
                    self.active_subscribers,
                    self.active_premium_subscribers,
                )
            )
        # Calculate sub counts:
        #   SELECT COUNT(*) FROM feeds WHERE active_premium_subscribers > 10 AND stories_last_month >= 30;
        #   SELECT COUNT(*) FROM feeds WHERE active_premium_subscribers > 1 AND active_premium_subscribers < 10 AND stories_last_month >= 30;
        #   SELECT COUNT(*) FROM feeds WHERE active_premium_subscribers = 1 AND stories_last_month >= 30;
        # SpD > 1  Subs > 10: t = 6         # 4267   * 1440/6  =      1024080
        # SpD > 1  Subs > 1:  t = 15        # 18973  * 1440/15 =      1821408
        # SpD > 1  Subs = 1:  t = 60        # 65503  * 1440/60 =      1572072
        #   SELECT COUNT(*) FROM feeds WHERE active_premium_subscribers > 1 AND stories_last_month < 30 AND stories_last_month > 0;
        #   SELECT COUNT(*) FROM feeds WHERE active_premium_subscribers = 1 AND stories_last_month < 30 AND stories_last_month > 0;
        # SpD < 1  Subs > 1:  t = 60        # 77618  * 1440/60 =      1862832
        # SpD < 1  Subs = 1:  t = 60 * 12   # 282186 * 1440/(60*12) = 564372
        #   SELECT COUNT(*) FROM feeds WHERE active_premium_subscribers > 1 AND stories_last_month = 0;
        #   SELECT COUNT(*) FROM feeds WHERE active_subscribers > 0 AND active_premium_subscribers <= 1 AND stories_last_month = 0;
        # SpD = 0  Subs > 1:  t = 60 * 3    # 30158  * 1440/(60*3) =  241264
        # SpD = 0  Subs = 1:  t = 60 * 24   # 514131 * 1440/(60*24) = 514131
        if spd >= 1:
            if subs >= 10:
                total = 6
                decay_reason = "High activity: >=1 story/day, >=10 weighted subs"
            elif subs > 1:
                total = 15
                decay_reason = "Good activity: >=1 story/day, >1 weighted subs"
            else:
                total = 45
                decay_reason = "Moderate activity: >=1 story/day, <=1 weighted subs"
        elif spd > 0:
            if subs > 1:
                total = 60 - (spd * 60)
                decay_reason = (
                    "Low activity: <1 story/day (%.2f), >1 weighted subs, formula: 60-(%.2f*60)=%.1f"
                    % (spd, spd, total)
                )
            else:
                total = 60 * 6 - (spd * 60 * 6)
                decay_reason = (
                    "Very low activity: <1 story/day (%.2f), <=1 weighted subs, formula: 360-(%.2f*360)=%.1f"
                    % (spd, spd, total)
                )
        elif spd == 0:
            if subs > 1:
                total = 60 * 6
                decay_reason = "No stories: 0 stories/month, >1 weighted subs"
            elif subs == 1:
                total = 60 * 12
                decay_reason = "No stories: 0 stories/month, =1 weighted subs"
            else:
                total = 60 * 24
                decay_reason = "No stories: 0 stories/month, <1 weighted subs"
            months_since_last_story = seconds_timesince(self.last_story_date) / (60 * 60 * 24 * 30)
            total *= max(1, months_since_last_story)
            if months_since_last_story > 1:
                decay_reason += ", multiplied by %.1f months since last story" % months_since_last_story

        if verbose:
            logging.debug(
                "   ---> [%-30s] ~FBBase decay calculation:~SN %s min - %s"
                % (self.log_title[:30], total, decay_reason)
            )
        # updates_per_day_delay = 3 * 60 / max(.25, ((max(0, self.active_subscribers)**.2)
        #                                             * (self.stories_last_month**0.25)))
        # if self.active_premium_subscribers > 0:
        #     updates_per_day_delay /= min(self.active_subscribers+self.active_premium_subscribers, 4)
        # updates_per_day_delay = int(updates_per_day_delay)

        # Lots of subscribers = lots of updates
        # 24 hours for 0 subscribers.
        # 4 hours for 1 subscriber.
        # .5 hours for 2 subscribers.
        # .25 hours for 3 subscribers.
        # 1 min for 10 subscribers.
        # subscriber_bonus = 6 * 60 / max(.167, max(0, self.active_subscribers)**3)
        # if self.premium_subscribers > 0:
        #     subscriber_bonus /= min(self.active_subscribers+self.premium_subscribers, 5)
        # subscriber_bonus = int(subscriber_bonus)

        original_total = total
        adjustments = []

        if self.is_push:
            fetch_history = MFetchHistory.feed(self.pk)
            if len(fetch_history["push_history"]):
                before_push = total
                total = total * 12
                adjustments.append("Push feed penalty: %s min -> %s min (x12)" % (before_push, total))

        # Any notifications means a 30 min minumum
        if notification_count > 0:
            before_notif = total
            total = min(total, 30)
            if before_notif != total:
                adjustments.append(
                    "Notification boost: %s min -> %s min (30 min max for %s notifications)"
                    % (before_notif, total, notification_count)
                )

        # 4 hour max for premiums, 48 hour max for free
        if subs >= 1:
            before_cap = total
            total = min(total, 60 * 4 * 1)
            if before_cap != total:
                adjustments.append(
                    "Premium cap: %s min -> %s min (4 hour max with %.1f weighted subs)"
                    % (before_cap, total, subs)
                )
        else:
            before_cap = total
            total = min(total, 60 * 24 * 2)
            if before_cap != total:
                adjustments.append("Free cap: %s min -> %s min (48 hour max)" % (before_cap, total))

        # Craigslist feeds get 6 hours minimum
        if "craigslist" in self.feed_address:
            before_cl = total
            total = max(total, 60 * 6)
            if before_cl != total:
                adjustments.append("Craigslist minimum: %s min -> %s min (6 hour min)" % (before_cl, total))

        # Pro subscribers get absolute minimum
        if self.pro_subscribers and self.pro_subscribers >= 1:
            before_pro = total
            if self.stories_last_month == 0:
                total = min(total, 60 * 3)
                if before_pro != total:
                    adjustments.append(
                        "Pro boost (no stories): %s min -> %s min (180 min max for %s pro subs)"
                        % (before_pro, total, self.pro_subscribers)
                    )
            else:
                total = min(total, settings.PRO_MINUTES_BETWEEN_FETCHES)
                if before_pro != total:
                    adjustments.append(
                        "Pro boost: %s min -> %s min (%s min max for %s pro subs)"
                        % (before_pro, total, settings.PRO_MINUTES_BETWEEN_FETCHES, self.pro_subscribers)
                    )

        # YouTube feeds whose single subscriber is a mega subscriber (more feeds
        # than the Premium limit) get 4 fetches/day max, overriding the Pro boost:
        # bulk YouTube imports would otherwise burn the shared YouTube API quota
        # for everyone. Feeds with 2+ subscribers are never penalized.
        if total < 60 * 6 and is_youtube_feed_address(self.feed_address) and self.has_solo_mega_subscriber():
            before_mega = total
            total = 60 * 6
            adjustments.append(
                "Solo mega subscriber YouTube floor: %s min -> %s min (4 fetches/day max)"
                % (before_mega, total)
            )

        # Forbidden feeds are fetched through ScrapingBee (utils/feed_fetcher.py), which
        # bills a credit per fetch, so they get a minimum interval scaled by audience.
        if self.is_forbidden:
            before_forbidden = total
            # A direct retry in utils/feed_fetcher.py can still get a 403 on a healthy
            # proxied feed. Keep the shorter interval until failures repeat.
            shared_pro_feed = (
                (self.pro_subscribers or 0) > 0
                and self.active_subscribers >= 2
                and self.stories_last_month > 0
                and not self.has_feed_exception
                and self.errors_since_good <= 1
            )
            if self.num_subscribers > 1000 or shared_pro_feed:
                hours = 3
            elif self.num_subscribers > 100:
                hours = 6
            elif self.num_subscribers > 1:
                hours = 12
            else:
                # Most forbidden feeds have exactly one subscriber; a single reader isn't
                # worth a proxy credit more than once a day.
                hours = 24
            total = max(total, hours * 60)
            if before_forbidden != total:
                adjustments.append(
                    "Forbidden penalty: %s min -> %s min (%s hour min for %s subs)"
                    % (before_forbidden, total, hours, self.num_subscribers)
                )

        # Reddit feeds come from RedListen on a monthly budget (utils/reddit_fetcher.py).
        # Subreddit and user feeds read the hourly poller's cache, which schedules them as
        # soon as new posts land, so fetching them faster than the poll only re-reads it.
        # Comment-thread and search feeds spend their own requests, so they fetch at most
        # twice a day, overriding the Pro boost above, and back off further while quiet.
        reddit_floor = reddit_fetch_floor_minutes(self.feed_address, self.pk)
        if reddit_floor and total < reddit_floor:
            adjustments.append("Reddit via RedListen minimum: %s min -> %s min" % (total, reddit_floor))
            total = reddit_floor

        # X/Twitter feeds run on X API v2 pay-per-use (utils/twitter_fetcher.py); override
        # Pro boosts with a 2-hour floor and back off quiet/dormant feeds up to 24 hours.
        x_floor = twitter_fetch_floor_minutes(self.feed_address, self.pk)
        if x_floor and total < x_floor:
            adjustments.append("X API minimum: %s min -> %s min" % (total, x_floor))
            total = x_floor

        if verbose and adjustments:
            logging.debug(
                "   ---> [%-30s] ~FBDecay adjustments applied:~SN\n         %s"
                % (self.log_title[:30], "\n         ".join(adjustments))
            )

        if verbose:
            logging.debug(
                "   ---> [%-30s] Fetched every %s min - Subs: %s/%s/%s/%s/%s Stories/day: %s"
                % (
                    self.log_title[:30],
                    total,
                    self.num_subscribers,
                    self.active_subscribers,
                    self.active_premium_subscribers,
                    self.archive_subscribers,
                    self.pro_subscribers,
                    spd,
                )
            )
        return total

    def defer_next_fetch(self, delay_sec=None):
        """Bring the next fetch forward by delay_sec and keep it there through the scheduling
        calls that follow this fetch (update_all_statistics, and Feed.update's own
        set_next_scheduled_update after the dispatcher returns), which would otherwise put
        the feed back on its normal interval. Used when a batch could not be stored under
        the feed's lock, or only partly. The marker lives exactly as long as the deferral,
        so the deferred fetch itself schedules normally. apps/rss_feeds/models.py"""
        if delay_sec is None:
            delay_sec = FETCH_LOCK_DEFERRAL_SECONDS
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        r.setex(FETCH_DEFERRAL_KEY % self.pk, delay_sec, delay_sec)
        self.set_next_scheduled_update(delay_fetch_sec=delay_sec)

    def pending_fetch_deferral(self, r):
        """The deferral defer_next_fetch left for this feed, in seconds, or None."""
        try:
            return int(r.get(FETCH_DEFERRAL_KEY % self.pk))
        except (TypeError, ValueError):
            return None

    def set_next_scheduled_update(self, verbose=False, skip_scheduling=False, delay_fetch_sec=None):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        if self.is_page_watcher:
            r.zrem("scheduled_updates", self.pk)
            r.zrem("tasked_feeds", self.pk)
            r.srem("queued_feeds", self.pk)
            return
        if delay_fetch_sec is None:
            # A fetch deferred for the feed's lock must stay deferred through every
            # scheduling call that follows it in the same run (see defer_next_fetch).
            delay_fetch_sec = self.pending_fetch_deferral(r)

        # Use Cache-Control max-age or Retry-After if provided
        if delay_fetch_sec is not None:
            minutes_until_next_fetch = delay_fetch_sec / 60
            base_total = minutes_until_next_fetch
            if verbose:
                logging.debug(
                    "   ---> [%-30s] ~FBScheduling feed fetch using cache-control: "
                    "~SB%s minutes" % (self.log_title[:30], minutes_until_next_fetch)
                )
        else:
            # Log subscriber counts for debugging
            if verbose:
                from apps.notifications.models import MUserFeedNotification

                notification_count = MUserFeedNotification.objects.filter(feed_id=self.pk).count()
                spd = self.stories_last_month / 30.0
                months_since_last_story = (
                    seconds_timesince(self.last_story_date) / (60 * 60 * 24 * 30)
                    if self.last_story_date
                    else 999
                )

                logging.debug(
                    "   ---> [%-30s] ~FBCalculating decay time with:~SN\n"
                    "         Subscribers: total=%s, active=%s, active_premium=%s, pro=%s, archive=%s\n"
                    "         Stories: last_month=%s (%.2f/day), last_story_date=%s (%.1f months ago)\n"
                    "         State: is_push=%s, is_forbidden=%s, notifications=%s, errors_since_good=%s"
                    % (
                        self.log_title[:30],
                        self.num_subscribers,
                        self.active_subscribers,
                        self.active_premium_subscribers,
                        self.pro_subscribers,
                        self.archive_subscribers,
                        self.stories_last_month,
                        spd,
                        self.last_story_date,
                        months_since_last_story,
                        self.is_push,
                        self.is_forbidden,
                        notification_count,
                        self.errors_since_good,
                    )
                )

            minutes_until_next_fetch = self.get_next_scheduled_update(force=True, verbose=verbose)
            base_total = minutes_until_next_fetch
            error_count = self.error_count

            # Handle 429 rate limiting - enforce minimum 60 minute backoff
            if self.exception_code == 429:
                minutes_until_next_fetch = max(minutes_until_next_fetch, 60)
                if verbose:
                    logging.debug(
                        "   ---> [%-30s] ~FY429 Rate Limited - enforcing minimum 60 min backoff"
                        % (self.log_title[:30])
                    )
            elif error_count:
                original_total = minutes_until_next_fetch
                minutes_until_next_fetch = minutes_until_next_fetch * error_count
                minutes_until_next_fetch = min(minutes_until_next_fetch, 60 * 24 * 7)
                if verbose:
                    logging.debug(
                        "   ---> [%-30s] ~FBScheduling feed fetch geometrically: "
                        "~SB%s errors (errors_since_good=%s + redis_errors). Time adjusted from %s to %s min"
                        % (
                            self.log_title[:30],
                            error_count,
                            self.errors_since_good,
                            original_total,
                            minutes_until_next_fetch,
                        )
                    )

        random_factor = random.randint(0, int(minutes_until_next_fetch)) / 4
        if minutes_until_next_fetch <= 5:
            # 5 min fetches should be between 5 and 10 minutes
            random_factor = random.randint(0, int(minutes_until_next_fetch))

        if verbose and delay_fetch_sec is None:
            logging.debug(
                "   ---> [%-30s] ~FBFinal decay calculation:~SN base=%s min, with_errors=%s min, random_factor=%.1f min"
                % (self.log_title[:30], base_total, minutes_until_next_fetch, random_factor)
            )

            # Explain why this specific time was chosen
            reasons = []
            if self.active_premium_subscribers >= 1:
                reasons.append("has %s active premium subscriber(s)" % self.active_premium_subscribers)
            if self.pro_subscribers >= 1:
                reasons.append("has %s pro subscriber(s)" % self.pro_subscribers)
            if self.is_push:
                reasons.append("is push feed")
            if self.is_forbidden:
                reasons.append("is forbidden (rate limited)")
            if error_count > 0:
                reasons.append("has %s error(s)" % error_count)
            if self.stories_last_month == 0:
                reasons.append("no stories in last month")

            if reasons:
                logging.debug(
                    "   ---> [%-30s] ~FBReasons for %s min decay:~SN %s"
                    % (self.log_title[:30], minutes_until_next_fetch, ", ".join(reasons))
                )

        next_scheduled_update = datetime.datetime.utcnow() + datetime.timedelta(
            minutes=minutes_until_next_fetch + random_factor
        )
        original_min_to_decay = self.min_to_decay
        self.min_to_decay = minutes_until_next_fetch

        delta = self.next_scheduled_update - datetime.datetime.now()
        minutes_to_next_fetch_current = (delta.seconds + (delta.days * 24 * 3600)) / 60
        if minutes_to_next_fetch_current > self.min_to_decay or not skip_scheduling:
            self.next_scheduled_update = next_scheduled_update
            if self.active_subscribers >= 1:
                r.zadd("scheduled_updates", {self.pk: self.next_scheduled_update.strftime("%s")})
            r.zrem("tasked_feeds", self.pk)
            r.srem("queued_feeds", self.pk)

            if verbose:
                logging.debug(
                    "   ---> [%-30s] ~FBScheduled next update for:~SN %s (in %.1f min)"
                    % (self.log_title[:30], next_scheduled_update, minutes_until_next_fetch + random_factor)
                )

        updated_fields = ["last_update", "next_scheduled_update"]
        if self.min_to_decay != original_min_to_decay:
            updated_fields.append("min_to_decay")
        self.save(update_fields=updated_fields)

    @property
    def error_count(self):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        fetch_errors = int(r.zscore("error_feeds", self.pk) or 0)

        return fetch_errors + self.errors_since_good

    def schedule_feed_fetch_immediately(self, verbose=True):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        if self.is_page_watcher:
            r.zrem("scheduled_updates", self.pk)
            return self
        if not self.num_subscribers:
            logging.debug(
                "   ---> [%-30s] Not scheduling feed fetch immediately, no subs." % (self.log_title[:30])
            )
            return self

        if verbose:
            logging.debug("   ---> [%-30s] Scheduling feed fetch immediately..." % (self.log_title[:30]))

        self.next_scheduled_update = datetime.datetime.utcnow()
        r.zadd("scheduled_updates", {self.pk: self.next_scheduled_update.strftime("%s")})

        return self.save()

    def setup_push(self):
        from apps.push.models import PushSubscription

        try:
            push = self.push
        except PushSubscription.DoesNotExist:
            self.is_push = False
        else:
            self.is_push = push.verified
        self.save()

    def queue_pushed_feed_xml(self, xml, latest_push_date_delta=None):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        queue_size = r.llen("push_feeds")

        if latest_push_date_delta:
            latest_push_date_delta = "%s" % str(latest_push_date_delta).split(".", 2)[0]

        if queue_size > 1000:
            self.schedule_feed_fetch_immediately()
        else:
            logging.debug(
                "   ---> [%-30s] [%s] ~FB~SBQueuing pushed stories, last pushed %s..."
                % (self.log_title[:30], self.pk, latest_push_date_delta)
            )
            self.set_next_scheduled_update()
            PushFeeds.apply_async(args=(self.pk, xml), queue="push_feeds")

    # def calculate_collocations_story_content(self,
    #                                          collocation_measures=TrigramAssocMeasures,
    #                                          collocation_finder=TrigramCollocationFinder):
    #     stories = MStory.objects.filter(story_feed_id=self.pk)
    #     story_content = ' '.join([s.story_content for s in stories if s.story_content])
    #     return self.calculate_collocations(story_content, collocation_measures, collocation_finder)
    #
    # def calculate_collocations_story_title(self,
    #                                        collocation_measures=BigramAssocMeasures,
    #                                        collocation_finder=BigramCollocationFinder):
    #     stories = MStory.objects.filter(story_feed_id=self.pk)
    #     story_titles = ' '.join([s.story_title for s in stories if s.story_title])
    #     return self.calculate_collocations(story_titles, collocation_measures, collocation_finder)
    #
    # def calculate_collocations(self, content,
    #                            collocation_measures=TrigramAssocMeasures,
    #                            collocation_finder=TrigramCollocationFinder):
    #     content = re.sub(r'&#8217;', '\'', content)
    #     content = re.sub(r'&amp;', '&', content)
    #     try:
    #         content = unicode(BeautifulStoneSoup(content,
    #                           convertEntities=BeautifulStoneSoup.HTML_ENTITIES))
    #     except ValueError, e:
    #         print "ValueError, ignoring: %s" % e
    #     content = re.sub(r'</?\w+\s+[^>]*>', '', content)
    #     content = re.split(r"[^A-Za-z-'&]+", content)
    #
    #     finder = collocation_finder.from_words(content)
    #     finder.apply_freq_filter(3)
    #     best = finder.nbest(collocation_measures.pmi, 10)
    #     phrases = [' '.join(phrase) for phrase in best]
    #
    #     return phrases


# class FeedCollocations(models.Model):
#     feed = models.ForeignKey(Feed)
#     phrase = models.CharField(max_length=500)


class FeedData(models.Model):
    feed = AutoOneToOneField(Feed, related_name="data", on_delete=models.CASCADE)
    feed_tagline = models.CharField(max_length=1024, blank=True, null=True)
    story_count_history = models.TextField(blank=True, null=True)
    feed_classifier_counts = models.TextField(blank=True, null=True)
    popular_tags = models.CharField(max_length=1024, blank=True, null=True)
    popular_authors = models.CharField(max_length=2048, blank=True, null=True)

    def save(self, *args, **kwargs):
        if self.feed_tagline and len(self.feed_tagline) >= 1000:
            self.feed_tagline = self.feed_tagline[:1000]

        try:
            super(FeedData, self).save(*args, **kwargs)
        except (IntegrityError, OperationError):
            if hasattr(self, "id") and self.id:
                self.delete()
        except DatabaseError as e:
            # Nothing updated
            logging.debug(" ---> ~FRNothing updated in FeedData (%s): %s" % (self.feed, e))
            pass


class MFeedIcon(mongo.Document):
    feed_id = mongo.IntField(primary_key=True)
    color = mongo.StringField(max_length=6)
    data = mongo.StringField()
    icon_url = mongo.StringField()
    not_found = mongo.BooleanField(default=False)
    # The feed's self-declared <icon> URL that apps/rss_feeds/icon_importer.py last
    # resolved or attempted, so a broken/undecodable declared icon is not refetched
    # on every poll. Mongo is schemaless, so adding this needs no migration.
    declared_source_url = mongo.StringField()

    meta = {
        "collection": "feed_icons",
        "allow_inheritance": False,
    }

    @classmethod
    def get_feed(cls, feed_id, create=True):
        try:
            feed_icon = cls.objects.read_preference(pymongo.ReadPreference.PRIMARY).get(feed_id=feed_id)
        except cls.DoesNotExist:
            if create:
                feed_icon = cls.objects.create(feed_id=feed_id)
            else:
                feed_icon = None

        return feed_icon

    def save(self, *args, **kwargs):
        if self.icon_url:
            self.icon_url = str(self.icon_url)
        try:
            return super(MFeedIcon, self).save(*args, **kwargs)
        except (IntegrityError, OperationError):
            # print "Error on Icon: %s" % e
            if hasattr(self, "_id"):
                self.delete()


class MFeedPage(mongo.Document):
    feed_id = mongo.IntField(primary_key=True)
    page_data = mongo.BinaryField()

    meta = {
        "collection": "feed_pages",
        "allow_inheritance": False,
    }

    def page(self):
        try:
            return zlib.decompress(self.page_data)
        except zlib.error as e:
            logging.debug(" ***> Zlib decompress error: %s" % e)
            self.page_data = None
            self.save()
            return

    @classmethod
    def get_data(cls, feed_id):
        data = None
        feed_page = cls.objects(feed_id=feed_id)
        if feed_page:
            page_data_z = feed_page[0].page_data
            if page_data_z:
                try:
                    data = zlib.decompress(page_data_z)
                except zlib.error as e:
                    logging.debug(" ***> Zlib decompress error: %s" % e)
                    feed_page.page_data = None
                    feed_page.save()
                    return

        if not data:
            dupe_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
            if dupe_feed:
                feed = dupe_feed[0].feed
                feed_page = MFeedPage.objects.filter(feed_id=feed.pk)
                if feed_page:
                    page_data_z = feed_page[0].page_data
                    if page_data_z:
                        data = zlib.decompress(feed_page[0].page_data)

        return data


class MStory(mongo.Document):
    """A feed item"""

    story_feed_id = mongo.IntField()
    story_date = mongo.DateTimeField()
    story_title = mongo.StringField(max_length=1024)
    story_content = mongo.StringField()
    story_content_z = mongo.BinaryField()
    story_original_content = mongo.StringField()
    story_original_content_z = mongo.BinaryField()
    story_latest_content = mongo.StringField()
    story_latest_content_z = mongo.BinaryField()
    original_text_z = mongo.BinaryField()
    original_page_z = mongo.BinaryField()
    story_content_type = mongo.StringField(max_length=255)
    story_author_name = mongo.StringField()
    story_permalink = mongo.StringField()
    story_guid = mongo.StringField()
    story_hash = mongo.StringField()
    newsletter_headers = mongo.DictField()
    newsletter_identity = mongo.StringField()
    newsletter_identity_source = mongo.StringField(max_length=64)
    image_urls = mongo.ListField(mongo.StringField(max_length=1024))
    story_tags = mongo.ListField(mongo.StringField(max_length=250))
    comment_count = mongo.IntField()
    comment_user_ids = mongo.ListField(mongo.IntField())
    share_count = mongo.IntField()
    share_user_ids = mongo.ListField(mongo.IntField())
    cluster_checked = mongo.BooleanField(default=False)

    meta = {
        "collection": "stories",
        "indexes": [
            ("story_feed_id", "-story_date"),
            {
                "fields": ["story_hash"],
                "unique": True,
            },
        ],
        "ordering": ["-story_date"],
        "allow_inheritance": False,
        "cascade": False,
        "strict": False,
    }

    RE_STORY_HASH = re.compile(r"^(\d{1,10}):(\w{6})$")
    RE_RS_KEY = re.compile(r"^RS:(\d+):(\d+)$")

    def __str__(self):
        content = self.story_content_z if self.story_content_z else ""
        return f"{self.story_hash}: {self.story_title[:20]} ({len(self.story_content_z) if self.story_content_z else 0} bytes)"

    @property
    def guid_hash(self):
        return hashlib.sha1((self.story_guid).encode(encoding="utf-8")).hexdigest()[:6]

    @classmethod
    def guid_hash_unsaved(self, guid):
        return hashlib.sha1(guid.encode(encoding="utf-8")).hexdigest()[:6]

    @property
    def feed_guid_hash(self):
        return "%s:%s" % (self.story_feed_id, self.guid_hash)

    @classmethod
    def feed_guid_hash_unsaved(cls, feed_id, guid):
        return "%s:%s" % (feed_id, cls.guid_hash_unsaved(guid))

    @property
    def decoded_story_title(self):
        return html.unescape(self.story_title)

    @property
    def story_content_str(self):
        story_content = self.story_content
        if not story_content and self.story_content_z:
            story_content = smart_str(zlib.decompress(self.story_content_z))
        else:
            story_content = smart_str(story_content)

        return story_content

    @property
    def original_text_str(self):
        """
        Returns cached original/full text if available, otherwise falls back to story content.
        Unlike fetch_original_text(), this does NOT fetch if not cached.
        """
        if self.original_text_z:
            return smart_str(zlib.decompress(self.original_text_z))
        return self.story_content_str

    def truncate_oversized_content(self):
        """
        Cap every large text field at MAX_STORY_CONTENT_BYTES so the story can't grow
        past Mongo's 16MB document limit.

        The plain fields are capped here, before save() compresses them. The page and
        text importers hand their fields over already compressed, so those are only
        unpacked when the stored blob is itself over the cap — a page that compresses
        down small is left alone no matter how large it started.
        """
        for field_name in ("story_content", "story_original_content", "story_latest_content"):
            content = getattr(self, field_name)
            if not content:
                continue
            content_bytes = smart_bytes(content)
            if len(content_bytes) <= MAX_STORY_CONTENT_BYTES:
                continue
            logging.debug(
                "   ---> ~SN~FRTruncating oversized %s on story %s: %s bytes"
                % (field_name, self.story_hash, len(content_bytes))
            )
            setattr(self, field_name, truncate_story_content(content_bytes))

        for field_name in ("original_text_z", "original_page_z"):
            compressed = getattr(self, field_name)
            if not compressed or len(compressed) <= MAX_STORY_CONTENT_BYTES:
                continue
            logging.debug(
                "   ---> ~SN~FRTruncating oversized %s on story %s: %s compressed bytes"
                % (field_name, self.story_hash, len(compressed))
            )
            truncated = truncate_story_content(zlib.decompress(compressed))
            setattr(self, field_name, zlib.compress(smart_bytes(truncated)))

    def save(self, *args, **kwargs):
        if getattr(self, "_timeless_projection", False):
            # apps/rss_feeds/models.py: MTimelessStory.as_mstory() projections must never
            # be persisted into the real stories collection or synced into feed Redis sets.
            return self
        story_title_max = MStory._fields["story_title"].max_length
        story_content_type_max = MStory._fields["story_content_type"].max_length
        self.story_hash = self.feed_guid_hash

        self.truncate_oversized_content()

        self.extract_image_urls()

        if self.story_content:
            self.story_content_z = zlib.compress(smart_bytes(self.story_content))
            self.story_content = None
        if self.story_original_content:
            self.story_original_content_z = zlib.compress(smart_bytes(self.story_original_content))
            self.story_original_content = None
        if self.story_latest_content:
            self.story_latest_content_z = zlib.compress(smart_bytes(self.story_latest_content))
            self.story_latest_content = None
        if self.story_title and len(self.story_title) > story_title_max:
            self.story_title = self.story_title[:story_title_max]
        if self.story_content_type and len(self.story_content_type) > story_content_type_max:
            self.story_content_type = self.story_content_type[:story_content_type_max]

        super(MStory, self).save(*args, **kwargs)

        self.sync_redis()

        return self

    def delete(self, *args, **kwargs):
        self.remove_from_redis()
        self.remove_from_search_index()

        super(MStory, self).delete(*args, **kwargs)

    def delete_if_still_in_feed(self, feed_id):
        """Delete this story only while it still belongs to feed_id. A merge or restore moving
        a feed's stories keeps each document's id and changes its feed and hash, so a trim
        that loaded the story before the move would otherwise delete the moved copy by id
        and leave its new Redis and search entries behind. Returns whether it was deleted.
        apps/rss_feeds/models.py"""
        deleted = MStory.objects(id=self.id, story_feed_id=feed_id).delete()
        if deleted:
            # The loaded copy still carries the old hash, which is what the entries are under.
            self.remove_from_redis()
            self.remove_from_search_index()
        return bool(deleted)

    def publish_to_subscribers(self):
        try:
            r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
            r.publish(
                "%s:story" % (self.story_feed_id), "%s,%s" % (self.story_hash, self.story_date.strftime("%s"))
            )
        except redis.ConnectionError:
            logging.debug(
                "   ***> [%-30s] ~BMRedis is unavailable for real-time."
                % (Feed.get_by_id(self.story_feed_id).title[:30],)
            )

    @classmethod
    def index_all_for_search(cls, offset=0, search=False, discover=False):
        if not offset:
            if search:
                logging.debug("Re-creating search index")
                SearchStory.create_elasticsearch_mapping(delete=True)
            if discover:
                logging.debug("Re-creating discover index")
                DiscoverStory.create_elasticsearch_mapping(delete=True)

        last_pk = Feed.objects.latest("pk").pk
        for f in range(offset, last_pk, 1000):
            logging.debug(" ---> %s / %s (%.2s%%)" % (f, last_pk, float(f) / last_pk * 100))
            feeds = Feed.objects.filter(
                pk__in=list(range(f, f + 1000)), active=True, active_subscribers__gte=1
            ).values_list("pk", "feed_address")
            for f, address in feeds:
                include_in_discover = discover and not address.startswith(feed_auth.PREFIX)
                if not search and not include_in_discover:
                    continue
                stories = cls.objects.filter(story_feed_id=f)
                if not len(stories):
                    continue
                logging.debug(
                    f"Indexing {len(stories)} stories in feed {f} for {'search' if search else 'discover' if discover else 'both search and discover'}"
                )
                for s, story in enumerate(stories):
                    if s % 100 == 0:
                        logging.debug(f" ---> Indexing story {s} of {len(stories)} in feed {f}")
                    if search:
                        story.index_story_for_search()
                    if include_in_discover:
                        story.index_story_for_discover()

    def index_story_for_search(self):
        story_content = self.story_content or ""
        if self.story_content_z:
            story_content = zlib.decompress(self.story_content_z)
        SearchStory.index(
            story_hash=self.story_hash,
            story_title=self.story_title,
            story_content=prep_for_search(story_content),
            story_tags=self.story_tags,
            story_author=self.story_author_name,
            story_feed_id=self.story_feed_id,
            story_date=self.story_date,
        )

    @classmethod
    def index_stories_for_discover(cls, story_hashes, verbose=False):
        logging.debug(f" ---> ~FBIndexing {len(story_hashes)} stories for ~FC~SBdiscover")
        for story_hash in story_hashes:
            try:
                story = cls.objects.get(story_hash=story_hash)
                story.index_story_for_discover(verbose=verbose)
            except cls.DoesNotExist:
                logging.debug(f" ---> ~FBStory not found for discover indexing: {story_hash}")

    def index_story_for_discover(self, verbose=False):
        DiscoverStory.index(
            story_hash=self.story_hash,
            story_feed_id=self.story_feed_id,
            story_date=self.story_date,
            verbose=verbose,
        )

    def remove_from_search_index(self):
        try:
            SearchStory.remove(self.story_hash)
            DiscoverStory.remove(self.story_hash)
        except Exception:
            pass

    @classmethod
    def trim_feed(cls, cutoff, feed_id=None, feed=None, verbose=True, keep_story_hashes=None):
        extra_stories_count = 0
        cutoff = int(cutoff)
        if not feed_id and not feed:
            return extra_stories_count

        if not feed_id:
            feed_id = feed.pk
        if not feed:
            feed = feed_id

        stories = cls.objects(story_feed_id=feed_id).only("story_date").order_by("-story_date")

        if stories.count() > cutoff:
            logging.debug(
                "   ---> [%-30s] ~FMFound %s stories. Trimming to ~SB%s~SN..."
                % (str(feed)[:30], stories.count(), cutoff)
            )
            if keep_story_hashes:
                # apps/rss_feeds/models.py ranks the stories in the feed's current response ahead of older stored
                # ones, so an issue whose articles are dated before the previous issue survives the cutoff
                # (forum #13884). Both date-ordered lookups load only the stories past the cutoff.
                keep_story_hashes = list(set(keep_story_hashes))
                current = cls.objects(story_feed_id=feed_id, story_hash__in=keep_story_hashes).order_by(
                    "-story_date"
                )
                older = cls.objects(story_feed_id=feed_id, story_hash__nin=keep_story_hashes).order_by(
                    "-story_date"
                )
                current_count = current.count()
                extra_stories = list(current.skip(cutoff)) + list(older.skip(max(0, cutoff - current_count)))
                extra_stories_count = len(extra_stories)
            else:
                try:
                    story_trim_date = stories[cutoff].story_date
                    if story_trim_date == stories[0].story_date:
                        # Handle case where every story is the same time
                        story_trim_date = story_trim_date - datetime.timedelta(seconds=1)
                except IndexError as e:
                    logging.debug(" ***> [%-30s] ~BRError trimming feed: %s" % (str(feed)[:30], e))
                    return extra_stories_count

                extra_stories = cls.objects(story_feed_id=feed_id, story_date__lte=story_trim_date)
                extra_stories_count = extra_stories.count()
            shared_story_count = 0
            for story in extra_stories:
                if story.share_count:
                    shared_story_count += 1
                    extra_stories_count -= 1
                    continue
                # Conditional on the story still being this feed's: the trim runs outside the
                # merge lock, and a restore can have moved the story to another feed since it
                # was loaded here.
                if not story.delete_if_still_in_feed(feed_id):
                    extra_stories_count -= 1
            if verbose:
                existing_story_count = cls.objects(story_feed_id=feed_id).count()
                logging.debug(
                    "   ---> Deleted %s stories, %s (%s shared) left."
                    % (extra_stories_count, existing_story_count, shared_story_count)
                )

        return extra_stories_count

    @classmethod
    def find_story(cls, story_feed_id=None, story_id=None, story_hash=None, original_only=False):
        from apps.social.models import MSharedStory

        original_found = False
        if story_hash:
            story_id = story_hash
        story_hash = cls.ensure_story_hash(story_id, story_feed_id)
        if not story_hash:
            return None, False
        if not story_feed_id:
            story_feed_id, _ = cls.split_story_hash(story_hash)
        if isinstance(story_id, ObjectId):
            story = cls.objects(id=story_id).limit(1).first()
        else:
            story = cls.objects(story_hash=story_hash).limit(1).first()

        if story:
            original_found = True
        if not story and not original_only:
            story = (
                MSharedStory.objects.filter(story_feed_id=story_feed_id, story_hash=story_hash)
                .limit(1)
                .first()
            )
        if not story and not original_only:
            story = (
                MStarredStory.objects.filter(story_feed_id=story_feed_id, story_hash=story_hash)
                .limit(1)
                .first()
            )
        if not story and not original_only:
            from apps.timeless.models import MTimelessStory

            timeless_story = (
                MTimelessStory.objects.filter(story_hash=story_hash, is_active=True).limit(1).first()
            )
            if timeless_story:
                story = timeless_story.as_mstory()

        return story, original_found

    @classmethod
    def find_by_id(cls, story_ids):
        from apps.social.models import MSharedStory

        count = len(story_ids)
        multiple = isinstance(story_ids, list) or isinstance(story_ids, tuple)

        stories = list(cls.objects(id__in=story_ids))
        if len(stories) < count:
            shared_stories = list(MSharedStory.objects(id__in=story_ids))
            stories.extend(shared_stories)

        if not multiple:
            stories = stories[0]

        return stories

    @classmethod
    def find_by_story_hashes(cls, story_hashes, include_shared=True):
        from apps.social.models import MSharedStory

        multiple = isinstance(story_hashes, list) or isinstance(story_hashes, tuple)
        requested_hashes = set(story_hashes) if multiple else {story_hashes}

        stories = list(cls.objects(story_hash__in=story_hashes))
        hashes_found = {s.story_hash for s in stories}
        remaining_hashes = list(requested_hashes - hashes_found)
        if remaining_hashes and include_shared:
            story_feed_ids = [h.split(":")[0] for h in remaining_hashes]
            shared_stories = list(
                MSharedStory.objects(story_feed_id__in=story_feed_ids, story_hash__in=remaining_hashes)
            )
            for shared in shared_stories:
                if shared.story_hash not in hashes_found:
                    stories.append(shared)
                    hashes_found.add(shared.story_hash)
            remaining_hashes = list(requested_hashes - hashes_found)
        if remaining_hashes:
            from apps.timeless.models import MTimelessStory

            timeless_stories = MTimelessStory.objects(story_hash__in=remaining_hashes, is_active=True)
            stories.extend([ts.as_mstory() for ts in timeless_stories])

        if not multiple:
            stories = stories[0]

        return stories

    @classmethod
    def ensure_story_hash(cls, story_id, story_feed_id):
        if not story_id:
            return None
        if not isinstance(story_id, str):
            story_id = str(story_id)
        if not cls.RE_STORY_HASH.match(story_id):
            story_id = "%s:%s" % (
                story_feed_id,
                hashlib.sha1(story_id.encode(encoding="utf-8")).hexdigest()[:6],
            )

        return story_id

    @classmethod
    def split_story_hash(cls, story_hash):
        if not story_hash:
            return None, None
        matches = cls.RE_STORY_HASH.match(story_hash)
        if matches:
            groups = matches.groups()
            return groups[0], groups[1]
        return None, None

    @classmethod
    def split_rs_key(cls, rs_key):
        matches = cls.RE_RS_KEY.match(rs_key)
        if matches:
            groups = matches.groups()
            return groups[0], groups[1]
        return None, None

    @classmethod
    def story_hashes(cls, story_ids):
        story_hashes = []
        for story_id in story_ids:
            story_hash = cls.ensure_story_hash(story_id)
            if not story_hash:
                continue
            story_hashes.append(story_hash)

        return story_hashes

    def sync_redis(self, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        feed = Feed.get_by_id(self.story_feed_id)
        if not feed:
            return

        if self.id and self.story_date > feed.unread_cutoff:
            feed_key = "F:%s" % self.story_feed_id
            r.sadd(feed_key, self.story_hash)
            r.expire(feed_key, feed.days_of_story_hashes * 24 * 60 * 60)

            r.zadd("z" + feed_key, {self.story_hash: time.mktime(self.story_date.timetuple())})
            r.expire("z" + feed_key, feed.days_of_story_hashes * 24 * 60 * 60)

    def remove_from_redis(self, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        if self.id:
            r.srem("F:%s" % self.story_feed_id, self.story_hash)
            r.zrem("zF:%s" % self.story_feed_id, self.story_hash)

    @classmethod
    def sync_feed_redis(cls, story_feed_id, allow_skip_resync=False):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        feed = Feed.get_by_id(story_feed_id)
        if not feed:
            return
        stories = cls.objects.filter(story_feed_id=story_feed_id, story_date__gte=feed.unread_cutoff)

        if allow_skip_resync and stories.count() > 1000:
            logging.debug(
                f" ---> [{feed.log_title[:30]}] ~FYSkipping resync of ~SB{stories.count()}~SN stories because it already had archive subscribers"
            )
            return

        # Get all story hashes currently in Redis
        set_key = "F:%s" % story_feed_id
        zset_key = "zF:%s" % story_feed_id
        redis_hashes = r.smembers(set_key)

        # Get all story hashes that should be in Redis from MongoDB
        mongo_stories = list(stories.only("story_hash", "story_date"))
        mongo_hashes = set(story.story_hash for story in mongo_stories)

        # Find differences
        to_remove = redis_hashes - mongo_hashes
        to_add = [story for story in mongo_stories if story.story_hash not in redis_hashes]

        logging.info(
            "   ---> [%-30s] ~FMSyncing ~SB%s~SN stories to redis (-%s/+%s)"
            % (feed and feed.log_title[:30] or story_feed_id, len(mongo_hashes), len(to_remove), len(to_add))
        )

        # Remove stories that don't exist in MongoDB
        if to_remove:
            p = r.pipeline()
            for story_hash in to_remove:
                p.srem(set_key, story_hash)
                p.zrem(zset_key, story_hash)
            p.execute()

        # Add stories that are missing in Redis
        if to_add:
            p = r.pipeline()
            for story in to_add:
                p.sadd(set_key, story.story_hash)
                p.zadd(zset_key, {story.story_hash: time.mktime(story.story_date.timetuple())})
            p.expire(set_key, feed.days_of_story_hashes * 24 * 60 * 60)
            p.expire(zset_key, feed.days_of_story_hashes * 24 * 60 * 60)
            p.execute()

    def count_comments(self):
        from apps.social.models import MSharedStory

        params = {
            "story_guid": self.story_guid,
            "story_feed_id": self.story_feed_id,
        }
        comments = MSharedStory.objects.filter(has_comments=True, **params).only("user_id")
        shares = MSharedStory.objects.filter(**params).only("user_id")
        self.comment_count = comments.count()
        self.comment_user_ids = [c["user_id"] for c in comments]
        self.share_count = shares.count()
        self.share_user_ids = [s["user_id"] for s in shares]
        self.save()

    def extract_image_urls(self, force=False, text=False):
        if self.image_urls and not force and not text:
            return self.image_urls

        story_content = None
        if not text:
            story_content = self.story_content_str
        elif text:
            if self.original_text_z:
                story_content = smart_str(zlib.decompress(self.original_text_z))
        if not story_content:
            return

        try:
            soup = BeautifulSoup(story_content, features="lxml")
        except UserWarning as e:
            logging.debug(" ---> ~FBWarning on BS4: ~SB%s" % str(e)[:100])
            return
        except ValueError:
            if not text:
                return self.extract_image_urls(force=force, text=True)
            else:
                return

        images = soup.findAll("img")

        # Add youtube thumbnail and insert appropriately before/after images.
        # Give the Youtube a bit of an edge.
        video_thumbnails = soup.findAll(
            "iframe", src=lambda x: x and any(y in x for y in ["youtube.com", "ytimg.com"])
        )
        for video_thumbnail in video_thumbnails:
            video_src = video_thumbnail.get("src")
            video_id = re.search(".*?youtube.com/embed/([A-Za-z0-9\-_]+)", video_src)
            if not video_id:
                video_id = re.search(".*?youtube.com/v/([A-Za-z0-9\-_]+)", video_src)
            if not video_id:
                video_id = re.search(".*?ytimg.com/vi/([A-Za-z0-9\-_]+)", video_src)
            if not video_id:
                video_id = re.search(".*?youtube.com/watch\?v=([A-Za-z0-9\-_]+)", video_src)
            if not video_id:
                logging.debug(f" ***> Couldn't find youtube url in {video_thumbnail}: {video_src}")
                continue
            video_img_url = f"https://img.youtube.com/vi/{video_id.groups()[0]}/0.jpg"
            iframe_index = story_content.index("<iframe")
            try:
                img_index = story_content.index("<img") * 3
            except ValueError:
                img_index = None
            if not img_index or iframe_index < img_index:
                images.insert(0, video_img_url)
            else:
                images.append(video_img_url)

        if not images:
            if not text:
                return self.extract_image_urls(force=force, text=True)
            else:
                return

        image_urls = self.image_urls
        if not image_urls:
            image_urls = []

        for image in images:
            if isinstance(image, str):
                image_url = image
            else:
                image_url = image.get("src")
            if not image_url:
                continue
            if image_url and len(image_url) >= 1024:
                continue
            if "feedburner.com" in image_url:
                continue
            try:
                image_url = urllib.parse.urljoin(self.story_permalink, image_url)
            except ValueError:
                continue
            image_urls.append(image_url)

        if not image_urls:
            if not text:
                return self.extract_image_urls(force=force, text=True)
            else:
                return

        if text:
            urls = []
            for url in image_urls:
                if "http://" in url[1:] or "https://" in url[1:]:
                    continue
                urls.append(url)
            image_urls = urls

        ordered_image_urls = []
        for image_url in list(set(image_urls)):
            if "feedburner" in image_url:
                ordered_image_urls.append(image_url)
            else:
                ordered_image_urls.insert(0, image_url)
        image_urls = ordered_image_urls

        if len(image_urls):
            self.image_urls = [u for u in image_urls if u]
        else:
            return

        max_length = MStory.image_urls.field.max_length
        while len("".join(self.image_urls)) > max_length:
            if len(self.image_urls) <= 1:
                self.image_urls[0] = self.image_urls[0][: max_length - 1]
                break
            else:
                self.image_urls.pop()

        return self.image_urls

    def fetch_og_image(self):
        """Fetch og:image meta tag from story permalink. Used for Google News
        feeds where RSS content has no images. Decodes Google News redirect
        URLs to get the actual article URL first."""
        import json
        from urllib.parse import quote

        from utils.feed_functions import TimeoutError, timelimit

        url = self.story_permalink
        if not url:
            return

        @timelimit(15)
        def _fetch_og(url):
            article_url = url
            # Decode Google News redirect URL to actual article URL
            if "news.google.com" in url and "/articles/" in url:
                decoded = self._decode_google_news_url(url)
                if decoded:
                    article_url = decoded
                else:
                    return None

            try:
                resp = safe_requests_get(
                    article_url,
                    headers={"User-Agent": "NewsBlur OG Image Fetcher"},
                    timeout=8,
                    allow_redirects=True,
                )
            except requests.RequestException:
                return None
            if resp.status_code != 200:
                return None
            # Only parse the first 50KB to find meta tags quickly
            try:
                soup = BeautifulSoup(resp.text[:50000], features="lxml")
            except Exception:
                return None
            og_image = soup.find("meta", attrs={"property": "og:image"})
            if og_image and og_image.get("content"):
                return og_image["content"]
            og_image = soup.find("meta", attrs={"name": "og:image"})
            if og_image and og_image.get("content"):
                return og_image["content"]
            return None

        try:
            image_url = _fetch_og(url)
        except TimeoutError:
            return

        if not image_url or len(image_url) >= 1024:
            return

        # Check for broken double-protocol URLs
        if "http://" in image_url[1:] or "https://" in image_url[1:]:
            return

        if not self.image_urls:
            self.image_urls = []
        if image_url not in self.image_urls:
            self.image_urls.insert(0, image_url)
            logging.debug("   ---> Fetched og:image for Google News story: %s" % image_url[:80])

        self.prepend_image_to_content(image_url)

    def prepend_image_to_content(self, image_url):
        """Prepend an image tag to the story content, replacing any previously prepended image."""
        img_tag = f'<img src="{image_url}">'
        story_content = ""
        if self.story_content_z:
            story_content = smart_str(zlib.decompress(self.story_content_z))

        # Strip any previously prepended image tag
        if story_content.startswith("<img"):
            newline_idx = story_content.find("\n")
            if newline_idx != -1:
                story_content = story_content[newline_idx + 1 :]

        story_content = f"{img_tag}\n{story_content}"
        self.story_content_z = zlib.compress(smart_bytes(story_content))

    @staticmethod
    def _decode_google_news_url(source_url):
        """Decode a Google News redirect URL to the actual article URL.
        Uses Google's batchexecute API with signature/timestamp from the article page."""
        import json
        from urllib.parse import quote, urlparse

        try:
            parsed = urlparse(source_url)
            path_parts = parsed.path.split("/")
            base64_str = path_parts[-1]
        except Exception:
            return None

        # Step 1: Fetch the Google News article page to get signature and timestamp.
        # safe_requests_get validates every redirect hop, since this now runs for
        # user-supplied story links (TextImporter) and must never reach an internal address.
        try:
            resp = safe_requests_get(
                f"https://news.google.com/articles/{base64_str}",
                timeout=8,
            )
            if not resp or resp.status_code != 200:
                return None
        except (requests.RequestException, UnsafeUrlError):
            return None

        soup = BeautifulSoup(resp.text, features="lxml")
        data_element = soup.select_one("c-wiz > div[jscontroller]")
        if not data_element:
            return None
        signature = data_element.get("data-n-a-sg")
        timestamp = data_element.get("data-n-a-ts")
        if not signature or not timestamp:
            return None

        # Step 2: Call batchexecute API to decode the URL
        try:
            req_params = (
                '["garturlreq",[["X","X",["X","X"],null,null,1,1,"US:en"'
                ',null,1,null,null,null,null,null,0,1],"X","X",1,[1,1,1]'
                f',1,1,null,0,0,null,0],"{base64_str}",{timestamp}'
                f',"{signature}"]'
            )
            payload = ["Fbv4je", req_params]
            resp = requests.post(
                "https://news.google.com/_/DotsSplashUi/data/batchexecute",
                headers={
                    "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                },
                data=f"f.req={quote(json.dumps([[payload]]))}",
                timeout=8,
                allow_redirects=False,
            )
            if resp.status_code != 200:
                return None
            parsed_data = json.loads(resp.text.split("\n\n")[1])[:-2]
            decoded_url = json.loads(parsed_data[0][2])[1]
            return decoded_url
        except (requests.RequestException, json.JSONDecodeError, IndexError, TypeError, KeyError):
            return None

    def drop_cached_google_consent_text(self, original_text_z, force=False, request=None):
        """Clear a cached copy of Google's cookie consent wall so the real article is fetched
        (forum #13827). Only the exact stale bytes are unset, in one conditional update, so
        a concurrent request that already cached the real article is never undone; when the
        update matches nothing the fresh stored text is returned instead. Returns the text to
        use and whether this call dropped the cache. Shared by MStory and MStarredStory.
        apps/rss_feeds/models.py
        """
        if (
            not original_text_z
            or force
            or not is_google_news_url(self.story_permalink)
            or not is_google_consent_text(zlib.decompress(original_text_z))
        ):
            return original_text_z, False
        logging.user(request, "~FYCached original text is Google's consent wall, refetching")
        if not self.id:
            # Never stored, so there is no shared copy to protect: just drop it in memory.
            self.original_text_z = None
            return None, True
        cleared = self.__class__.objects(id=self.id, original_text_z=original_text_z).update(
            unset__original_text_z=1
        )
        if cleared:
            self.original_text_z = None
            return None, True
        # Another request cleared this cache first. If it has already stored the article,
        # serve that; if its refetch is still in flight, behave as if this call dropped the
        # cache so a failed refetch here never saves an empty text over its result.
        fresh = self.__class__.objects(id=self.id).only("original_text_z").first()
        self.original_text_z = fresh.original_text_z if fresh else None
        return self.original_text_z, self.original_text_z is None

    def fetch_original_text(self, force=False, request=None, debug=False):
        original_text_z = self.original_text_z
        # Google News stories fetched before forum #13827 was fixed cached Google's cookie
        # consent wall as their text. Drop that cache so the real article is fetched; a failed
        # refetch then leaves the story with no text rather than the consent boilerplate. Only
        # Google News links qualify, so an article that merely quotes the wording is kept.
        original_text_z, dropped_consent_cache = self.drop_cached_google_consent_text(
            original_text_z, force=force, request=request
        )

        if not original_text_z or force:
            feed = Feed.get_by_id(self.story_feed_id)
            self.extract_image_urls(force=force, text=False)
            ti = TextImporter(self, feed=feed, request=request, debug=debug)
            original_doc = ti.fetch(return_document=True)
            original_text = original_doc.get("content") if original_doc else None
            self.extract_image_urls(force=force, text=True)
            # Use Mercury's lead_image_url (og:image) if story still has no images
            lead_image = original_doc.get("image") if original_doc else None
            if lead_image and not self.image_urls:
                has_broken_proto = "http://" in lead_image[1:] or "https://" in lead_image[1:]
                if len(lead_image) < 1024 and not has_broken_proto:
                    self.image_urls = [lead_image]
            if dropped_consent_cache and not original_doc:
                # The refetch after dropping a consent-wall cache failed. Saving now would
                # write this copy's empty original_text_z over a concurrent request's
                # successful refetch, so leave the stored document alone.
                logging.user(request, "~FRConsent wall refetch failed, leaving the stored story untouched")
                return original_text
            if getattr(self, "_timeless_projection", False):
                # apps/rss_feeds/models.py: Cache extracted original_text_z on MTimelessStory
                # (never inserting a projection into the polled feed's MStory collection).
                # When TextImporter succeeded with longer text, cache that; when it fetched
                # the page and confirmed story_content_z is already at least as long, cache
                # story_content_z so full-content essays don't re-fetch on every Text open.
                # Genuine fetch failures leave original_text_z unset so the next open retries.
                if original_doc:
                    cached_z = self.original_text_z or (
                        zlib.compress(smart_bytes(original_text)) if original_text else None
                    )
                elif getattr(ti, "fetched_not_longer", False):
                    cached_z = self.story_content_z
                    if cached_z and not original_text:
                        original_text = zlib.decompress(cached_z)
                else:
                    cached_z = None
                if cached_z:
                    from apps.timeless.models import MTimelessStory

                    self.original_text_z = cached_z
                    MTimelessStory.objects(story_hash=self.story_hash).update_one(
                        set__original_text_z=cached_z
                    )
                return original_text
            try:
                self.save()
            except NotUniqueError:
                # A racing fetcher re-created this story between the lookup that loaded it
                # and this save, so the story_hash now belongs to the copy that won. The
                # text we just fetched is still good, so hand it back rather than 500ing;
                # only the cached copy is lost. apps/rss_feeds/models.py
                logging.debug("   ---> ~SN~FRNotUniqueError caching original text: %s" % (self.story_hash,))
        else:
            logging.user(request, "~FYFetching ~FGoriginal~FY story text, ~SBfound.")
            original_text = zlib.decompress(original_text_z)

        return original_text

    def fetch_original_page(self, force=False, request=None, debug=False):
        from apps.rss_feeds.page_importer import PageImporter

        if not self.original_page_z or force:
            feed = Feed.get_by_id(self.story_feed_id)
            importer = PageImporter(request=request, feed=feed, story=self)
            original_page = importer.fetch_story()
        else:
            logging.user(request, "~FYFetching ~FGoriginal~FY story page, ~SBfound.")
            original_page = zlib.decompress(self.original_page_z)

        return original_page

    def fetch_similar_stories(self, feed_ids=None, offset=0, limit=5):
        combined_content_vector = DiscoverStory.generate_combined_story_content_vector([self.story_hash])
        results = DiscoverStory.vector_query(
            combined_content_vector,
            feed_ids_to_include=feed_ids,
            story_hashes_to_exclude=[self.story_hash],
            offset=offset,
            max_results=limit,
        )
        logging.debug(
            f"Found {len(results)} recommendations for stories related to {self}: {[r['_id'] for r in results]}"
        )

        return results


class MStarredStory(mongo.DynamicDocument):
    """Like MStory, but not inherited due to large overhead of _cls and _type in
    mongoengine's inheritance model on every single row."""

    user_id = mongo.IntField(unique_with=("story_guid",))
    starred_date = mongo.DateTimeField()
    starred_updated = mongo.DateTimeField()
    story_feed_id = mongo.IntField()
    story_date = mongo.DateTimeField()
    story_title = mongo.StringField(max_length=1024)
    story_content = mongo.StringField()
    story_content_z = mongo.BinaryField()
    story_original_content = mongo.StringField()
    story_original_content_z = mongo.BinaryField()
    original_text_z = mongo.BinaryField()
    story_content_type = mongo.StringField(max_length=255)
    story_author_name = mongo.StringField()
    story_permalink = mongo.StringField()
    story_guid = mongo.StringField()
    story_hash = mongo.StringField()
    story_tags = mongo.ListField(mongo.StringField(max_length=250))
    user_notes = mongo.StringField()
    user_tags = mongo.ListField(mongo.StringField(max_length=128))
    highlights = mongo.ListField(mongo.StringField(max_length=16384))
    image_urls = mongo.ListField(mongo.StringField(max_length=1024))
    # models.py: a story saved for a team (apps/team/saves.py) is kept on the team owner's account, user_id, with
    # the team it was saved for and the teammate who saved it. A save without team_id is its account's own.
    team_id = mongo.IntField()
    saved_by = mongo.IntField()
    # models.py: on a team's save, {key of a highlight's text: the user id of the teammate who made it}
    # (apps/team/saves.py highlight_makers). No default, so a save that names no maker, every save of a person's own
    # among them, stores none.
    highlighted_by = mongo.DictField(mongo.IntField(), default=None)
    # models.py: on a team's save, who last edited user_notes and when (apps/team/saves.py). No default, so a save
    # with no note or a person's own save stores neither.
    notes_by = mongo.IntField()
    notes_date = mongo.DateTimeField()
    # models.py: True when this team save came from a teammate's private site explicitly added to the team board (Q10),
    # visible on the team board to every active teammate without exposing any other story of that private site.
    team_board_private = mongo.BooleanField()

    meta = {
        "collection": "starred_stories",
        "indexes": [
            ("user_id", "-starred_date"),
            ("user_id", "story_feed_id"),
            ("user_id", "story_hash"),
            "story_feed_id",
        ],
        "ordering": ["-starred_date"],
        "allow_inheritance": False,
        "strict": False,
    }

    def __unicode__(self):
        try:
            user = User.objects.get(pk=self.user_id)
            username = user.username
        except User.DoesNotExist:
            username = "[deleted]"
        return "%s: %s (%s)" % (username, self.story_title[:20], self.story_feed_id)

    def save(self, *args, **kwargs):
        if self.story_content:
            self.story_content_z = zlib.compress(smart_bytes(self.story_content))
            self.story_content = None
        if self.story_original_content:
            self.story_original_content_z = zlib.compress(smart_bytes(self.story_original_content))
            self.story_original_content = None
        self.story_hash = self.feed_guid_hash
        self.starred_updated = datetime.datetime.now()

        return super(MStarredStory, self).save(*args, **kwargs)

    @classmethod
    def find_stories(
        cls,
        query,
        user_id,
        tag=None,
        highlights=False,
        offset=0,
        limit=25,
        order="newest",
        date_filter_start=None,
        date_filter_end=None,
        whose=None,
    ):
        # models.py: whose, when given, is a Q naming the saves searched in place of user_id's own, a teammate's own
        # and their team's (apps/team/saves.py SavedStories.whose).
        stories_db = cls.objects(
            (Q(user_id=user_id) if whose is None else whose)
            & (
                Q(story_title__icontains=query)
                | Q(story_author_name__icontains=query)
                | Q(story_tags__icontains=query)
            )
        )
        if tag:
            stories_db = stories_db.filter(user_tags__contains=tag)
        if highlights:
            stories_db = stories_db.filter(__raw__={"highlights.0": {"$exists": True}})

        if date_filter_start:
            stories_db = stories_db.filter(starred_date__gte=date_filter_start)
        if date_filter_end:
            stories_db = stories_db.filter(starred_date__lt=date_filter_end)

        if date_filter_start or date_filter_end:
            start_log = date_filter_start.isoformat() if date_filter_start else ""
            end_log = date_filter_end.isoformat() if date_filter_end else ""
            logging.debug(f" ---> ~FBDate filter: start={start_log} end_exclusive={end_log}")

        stories_db = stories_db.order_by("%sstarred_date" % ("-" if order == "newest" else ""))[
            offset : offset + limit
        ]
        stories = Feed.format_stories(stories_db)

        return stories

    @classmethod
    def find_stories_by_user_tag(cls, user_tag, user_id, offset=0, limit=25):
        stories_db = cls.objects(Q(user_id=user_id), Q(user_tags__icontains=user_tag)).order_by(
            "-starred_date"
        )[offset : offset + limit]
        stories = Feed.format_stories(stories_db)

        return stories

    @classmethod
    def trim_old_stories(cls, days=730, min_stories=10, batch_size=1000, max_lag_seconds=10, dryrun=False):
        """Deletes the saved stories nobody can come back for and returns how many went, or in a
        dry run, about how many would:
        - the copies unsaving leaves behind under user_id 0 (apps/reader/views.py reassigns an
          unsaved story to user 0 instead of deleting it),
        - the saves of accounts that no longer exist, and
        - the saves of a free account that never had premium and hasn't been seen in `days` days,
          when it has at least `min_stories` of them.
        An account that paid, or had premium any other way, keeps its saves, since it may come back.
        Each account is checked again before every batch of its saves goes, and only saves made
        before the trim started are deleted, so one that comes back mid-trim keeps the rest. Deletes
        go `batch_size` at a time and wait while the secondaries are more than `max_lag_seconds`
        behind, and a trimmed account's saved story counts are recounted. manage.py
        trim_saved_stories runs it. apps/rss_feeds/models.py"""
        if batch_size < 1:
            # pymongo reads a limit of 0 as no limit, which would delete everything in one request.
            raise ValueError("batch_size must be at least 1, not %s" % batch_size)

        started = datetime.datetime.now()
        saved_by_user = cls.saved_story_counts_by_user()
        user_ids = [user_id for user_id in saved_by_user if user_id]
        existing_user_ids = set()
        for start in range(0, len(user_ids), 5000):
            existing_user_ids.update(
                User.objects.filter(pk__in=user_ids[start : start + 5000]).values_list("pk", flat=True)
            )
        ownerless_ids = [user_id for user_id in saved_by_user if user_id not in existing_user_ids]
        candidate_ids = [
            user_id
            for user_id in user_ids
            if user_id in existing_user_ids and saved_by_user[user_id] >= min_stories
        ]
        logging.debug(
            " ---> ~FBSaved stories: ~SB%s~SN users, ~SB%s~SN unsaved copies, ~SB%s~SN deleted accounts, "
            "~SB%s~SN accounts to check"
            % (
                len(saved_by_user),
                saved_by_user.get(0, 0),
                len([user_id for user_id in ownerless_ids if user_id]),
                len(candidate_ids),
            )
        )

        trimmed = 0
        for user_id in ownerless_ids:
            trimmed += cls.delete_saved_stories(
                user_id, saved_by_user[user_id], batch_size, max_lag_seconds, dryrun
            )
        ownerless_trimmed = trimmed

        seen_since = started - datetime.timedelta(days=days)
        trimmed_accounts = 0
        for user_id in candidate_ids:
            if not cls.saves_are_abandoned(user_id, seen_since):
                continue
            trimmed += cls.delete_saved_stories(
                user_id,
                saved_by_user[user_id],
                batch_size,
                max_lag_seconds,
                dryrun,
                saved_before=started,
                still_abandoned=lambda: cls.saves_are_abandoned(user_id, seen_since),
            )
            trimmed_accounts += 1
            if not dryrun:
                # Recounted rather than cleared, in case the account kept saves by coming back.
                MStarredStoryCounts.count_for_user(user_id)

        logging.debug(
            " ---> ~FB%s ~SB%s~SN saved stories, ~SB%s~SN of them from %s abandoned accounts"
            % (
                "Would delete" if dryrun else "Deleted",
                trimmed,
                trimmed - ownerless_trimmed,
                trimmed_accounts,
            )
        )
        return trimmed

    @classmethod
    def saved_story_counts_by_user(cls):
        """How many saved stories each user_id has, read off the (user_id, -starred_date) index on
        a secondary instead of scanning every saved story on the primary. apps/rss_feeds/models.py"""
        collection = cls._get_collection().with_options(
            read_preference=pymongo.ReadPreference.SECONDARY_PREFERRED
        )
        pipeline = [
            # Sorting on the index's leading field lets $group read user_ids from the index alone.
            {"$sort": {"user_id": 1}},
            {"$group": {"_id": "$user_id", "stories": {"$sum": 1}}},
        ]
        return {row["_id"]: row["stories"] for row in collection.aggregate(pipeline, allowDiskUse=True)}

    @classmethod
    def saves_are_abandoned(cls, user_id, seen_since):
        """Whether a still existing account's saves can go: it's free, hasn't been seen since
        seen_since, never paid, and never had premium any other way (a grant, an extension or a
        trial all set premium_expire), so it has nothing to come back to. apps/rss_feeds/models.py"""
        from apps.profile.models import PaymentHistory, Profile

        profile = (
            Profile.objects.filter(user_id=user_id)
            .values("is_premium", "premium_expire", "last_seen_on")
            .first()
        )
        if not profile or profile["is_premium"] or profile["premium_expire"]:
            return False
        if not profile["last_seen_on"] or profile["last_seen_on"] > seen_since:
            return False
        return not PaymentHistory.objects.filter(user_id=user_id).exists()

    @classmethod
    def delete_saved_stories(
        cls,
        user_id,
        saved_count,
        batch_size,
        max_lag_seconds,
        dryrun,
        saved_before=None,
        still_abandoned=None,
    ):
        """Deletes the saved stories of user_id in batches, waiting after each one while the
        secondaries catch up, and returns how many went, or in a dry run, saved_count. With
        saved_before, only saves made before then go; with still_abandoned, it stops as soon as that
        says the account came back. apps/rss_feeds/models.py"""
        if dryrun:
            return saved_count
        query = {"user_id": user_id}
        if saved_before:
            # $not keeps old saves that never got a starred_date in the trim.
            query["starred_date"] = {"$not": {"$gte": saved_before}}
        collection = cls._get_collection()
        deleted = 0
        while True:
            if still_abandoned and not still_abandoned():
                return deleted
            batch = [doc["_id"] for doc in collection.find(query, {"_id": 1}).limit(batch_size)]
            if not batch:
                return deleted
            # By _id alone: the ids came from the filtered find above, and adding user_id lets Mongo plan
            # the delete on the (user_id, -starred_date) index, which for user 0's 6.9 million unsaved
            # copies walked all of them on every batch.
            deleted += collection.delete_many({"_id": {"$in": batch}}).deleted_count
            cls.wait_for_replication(max_lag_seconds)

    @classmethod
    def wait_for_replication(cls, max_lag_seconds):
        """Waits while any secondary is more than max_lag_seconds behind the primary, so a big trim
        can't leave the secondaries serving stale reads. apps/rss_feeds/models.py"""
        while mongo_max_replication_lag(settings.MONGODB) > max_lag_seconds:
            time.sleep(5)

    @property
    def guid_hash(self):
        return hashlib.sha1(self.story_guid.encode(encoding="utf-8")).hexdigest()[:6]

    @property
    def feed_guid_hash(self):
        return "%s:%s" % (self.story_feed_id or "0", self.guid_hash)

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """Update starred stories to point to the new feed after a merge."""
        starred_stories = cls.objects.filter(story_feed_id=duplicate_feed_id)
        count = starred_stories.count()
        if count:
            logging.info(
                " ---> Switching %s starred stories from feed %s to %s"
                % (count, duplicate_feed_id, original_feed_id)
            )
            # order_by() drops the model's default newest-first order: no index covers it for one
            # feed, and Mongo gives up sorting over 32MB of stories saved with their full text.
            # no_cache keeps those stories from piling up in the worker while they are walked.
            for story in starred_stories.order_by().no_cache():
                # A popular feed's saved stories take a while; keep the merge's locks alive.
                renew_merge_feeds_locks()
                story.story_feed_id = original_feed_id
                # Update story_hash to reflect new feed_id
                story.story_hash = story.feed_guid_hash
                story.save()
        return count

    drop_cached_google_consent_text = MStory.drop_cached_google_consent_text

    def fetch_original_text(self, force=False, request=None, debug=False):
        original_text_z = self.original_text_z
        # Same consent-wall cache cleanup as MStory.fetch_original_text (forum #13827).
        original_text_z, dropped_consent_cache = self.drop_cached_google_consent_text(
            original_text_z, force=force, request=request
        )
        feed = Feed.get_by_id(self.story_feed_id)

        if not original_text_z or force:
            ti = TextImporter(self, feed=feed, request=request, debug=debug)
            original_text = ti.fetch()
        else:
            logging.user(request, "~FYFetching ~FGoriginal~FY story text, ~SBfound.")
            original_text = zlib.decompress(original_text_z)

        return original_text

    def fetch_original_page(self, force=False, request=None, debug=False):
        return None


class MStarredStoryCounts(mongo.Document):
    user_id = mongo.IntField()
    tag = mongo.StringField(max_length=128)
    feed_id = mongo.IntField()
    is_highlights = mongo.BooleanField()
    slug = mongo.StringField(max_length=128)
    count = mongo.IntField(default=0)

    meta = {
        "collection": "starred_stories_counts",
        "indexes": ["user_id"],
        "ordering": ["tag"],
        "allow_inheritance": False,
    }

    def __unicode__(self):
        if self.tag:
            return "Tag: %s (%s)" % (self.tag, self.count)
        elif self.feed_id:
            return "Feed: %s (%s)" % (self.feed_id, self.count)
        elif self.is_highlights:
            return "Highlights: %s (%s)" % (self.is_highlights, self.count)

        return "%s/%s/%s" % (self.tag, self.feed_id, self.is_highlights)

    @property
    def rss_url(self, secret_token=None):
        if self.feed_id:
            return

        if not secret_token:
            user = User.objects.select_related("profile").get(pk=self.user_id)
            secret_token = user.profile.secret_token

        slug = self.slug if self.slug else ""
        if not self.slug and self.tag:
            slug = slugify(self.tag)
            self.slug = slug
            self.save()
        elif self.is_highlights and self.slug != "_highlights":
            slug = "_highlights"
            self.slug = slug
            self.save()

        return "%s/reader/starred_rss/%s/%s/%s" % (settings.NEWSBLUR_URL, self.user_id, secret_token, slug)

    @classmethod
    def user_counts(cls, user_id, include_total=False, try_counting=True):
        counts = cls.objects.filter(user_id=user_id)
        counts = sorted(
            [
                {
                    "tag": c.tag,
                    "count": c.count,
                    "is_highlights": c.is_highlights,
                    "feed_address": c.rss_url,
                    "active": True,
                    "feed_id": c.feed_id,
                }
                for c in counts
            ],
            key=lambda x: (0 if x.get("is_highlights") else 1, (x.get("tag", "") or "").lower()),
        )

        total = 0
        feed_total = 0
        for c in counts:
            if not c["tag"] and not c["feed_id"] and not c["is_highlights"]:
                total = c["count"]
            if c["feed_id"]:
                feed_total += c["count"]

        if try_counting and (total != feed_total or not len(counts)):
            user = User.objects.get(pk=user_id)
            logging.user(
                user, "~FC~SBCounting~SN saved stories (%s total vs. %s counted)..." % (total, feed_total)
            )
            cls.count_for_user(user_id)
            return cls.user_counts(user_id, include_total=include_total, try_counting=False)

        if include_total:
            return counts, total
        return counts

    @classmethod
    def schedule_count_tags_for_user(cls, user_id):
        ScheduleCountTagsForUser.apply_async(kwargs=dict(user_id=user_id))

    @classmethod
    def count_for_user(cls, user_id, total_only=False):
        user_tags = []
        user_feeds = []
        highlights = 0

        if not total_only:
            cls.objects(user_id=user_id).delete()
            try:
                user_tags = cls.count_tags_for_user(user_id)
                highlights = cls.count_highlights_for_user(user_id)
                user_feeds = cls.count_feeds_for_user(user_id)
            except pymongo.errors.OperationFailure as e:
                logging.debug(" ---> ~FBOperationError on mongo: ~SB%s" % e)

        total_stories_count = MStarredStory.objects(user_id=user_id).count()
        cls.objects(user_id=user_id, tag=None, feed_id=None, is_highlights=None).update_one(
            set__count=total_stories_count, upsert=True
        )

        return dict(total=total_stories_count, tags=user_tags, feeds=user_feeds, highlights=highlights)

    @classmethod
    def count_tags_for_user(cls, user_id):
        pipeline = [
            {"$match": {"user_id": user_id, "user_tags": {"$exists": True}}},
            {"$unwind": "$user_tags"},
            {"$group": {"_id": "$user_tags", "_count": {"$sum": 1}}},
        ]
        all_tags = {doc["_id"]: doc["_count"] for doc in MStarredStory.objects.aggregate(pipeline)}
        user_tags = sorted(
            [(k, v) for k, v in list(all_tags.items()) if int(v) > 0 and k],
            key=lambda x: x[0].lower(),
            reverse=True,
        )

        for tag, count in list(dict(user_tags).items()):
            cls.objects(user_id=user_id, tag=tag, slug=slugify(tag)).update_one(set__count=count, upsert=True)

        return user_tags

    @classmethod
    def count_highlights_for_user(cls, user_id):
        highlighted_count = MStarredStory.objects(
            user_id=user_id, highlights__exists=True, __raw__={"$where": "this.highlights.length > 0"}
        ).count()
        if highlighted_count > 0:
            cls.objects(user_id=user_id, is_highlights=True).update_one(
                set__count=highlighted_count, set__slug="_highlights", upsert=True
            )
        else:
            cls.objects(user_id=user_id, is_highlights=True).delete()

        return highlighted_count

    @classmethod
    def count_feeds_for_user(cls, user_id):
        pipeline = [
            {"$match": {"user_id": user_id}},
            {"$group": {"_id": "$story_feed_id", "_count": {"$sum": 1}}},
        ]
        all_feeds = {doc["_id"]: doc["_count"] for doc in MStarredStory.objects.aggregate(pipeline)}
        user_feeds = dict([(k, v) for k, v in list(all_feeds.items()) if v])

        # Clean up None'd and 0'd feed_ids, so they can be counted against the total
        if user_feeds.get(None, False):
            user_feeds[0] = user_feeds.get(0, 0)
            user_feeds[0] += user_feeds.get(None)
            del user_feeds[None]
        if user_feeds.get(0, False):
            user_feeds[-1] = user_feeds.get(0, 0)
            del user_feeds[0]

        too_many_feeds = False if len(user_feeds) < 1000 else True
        for feed_id, count in list(user_feeds.items()):
            if too_many_feeds and count <= 1:
                continue
            cls.objects(user_id=user_id, feed_id=feed_id, slug="feed:%s" % feed_id).update_one(
                set__count=count, upsert=True
            )

        return user_feeds

    @classmethod
    def adjust_count(cls, user_id, feed_id=None, tag=None, highlights=None, amount=0):
        params = dict(user_id=user_id)
        update = dict(inc__count=amount)
        if feed_id:
            params["feed_id"] = feed_id
        if tag:
            params["tag"] = tag
        if highlights:
            params["is_highlights"] = True
            update["set__slug"] = "_highlights"

        cls.objects(**params).update_one(upsert=True, **update)
        try:
            story_count = cls.objects.get(**params)
        except cls.MultipleObjectsReturned:
            story_count = cls.objects(**params).first()
        except cls.DoesNotExist:
            return
        if story_count and story_count.count <= 0:
            story_count.delete()

    @classmethod
    def adjust_highlights_count(cls, user_id, highlights_before, highlights):
        """Keep the count of an account's saves that have highlights, the Highlights count, as one save's
        highlights go from highlights_before ([] for a new save) to highlights: one more when a save with none
        gains any, however many at once, one fewer when its last ones go, and no change while it keeps some, as
        when one highlight is replaced by another. A person's own saves (apps/reader/views.py) and a team's
        (apps/team/saves.py) are both counted this way."""
        if bool(highlights) != bool(highlights_before):
            cls.adjust_count(user_id, highlights=True, amount=1 if highlights else -1)

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """Merge starred story counts from duplicate feed into original feed."""
        # Get all counts for the duplicate feed
        duplicate_counts = cls.objects.filter(feed_id=duplicate_feed_id)
        count = duplicate_counts.count()
        if count:
            logging.info(
                " ---> Switching %s starred story count records from feed %s to %s"
                % (count, duplicate_feed_id, original_feed_id)
            )
            for dup_count in duplicate_counts:
                renew_merge_feeds_locks()
                # Find or create matching count for original feed
                try:
                    orig_count = cls.objects.get(
                        user_id=dup_count.user_id,
                        feed_id=original_feed_id,
                        tag=dup_count.tag,
                        is_highlights=dup_count.is_highlights,
                    )
                    # Merge counts
                    orig_count.count += dup_count.count
                    orig_count.save()
                    dup_count.delete()
                except cls.DoesNotExist:
                    # Just update the feed_id
                    dup_count.feed_id = original_feed_id
                    dup_count.slug = "feed:%s" % original_feed_id if dup_count.feed_id else dup_count.slug
                    dup_count.save()
        return count

    @classmethod
    def rename_tag(cls, user_id, old_tag, new_tag):
        """
        Rename a tag for a user: update all starred stories and recalculate counts.
        If new_tag already exists, merges the stories (case-insensitive).
        Returns the updated starred counts.
        """
        from django.template.defaultfilters import slugify

        if not old_tag or not new_tag:
            return None

        old_tag = old_tag.strip()
        new_tag = new_tag.strip()

        if not old_tag or not new_tag:
            return None

        # Case-insensitive comparison: if old and new are the same (ignoring case), just normalize
        if old_tag.lower() == new_tag.lower():
            # Just update the tag name to the new casing if different
            if old_tag != new_tag:
                MStarredStory.objects(user_id=user_id, user_tags=old_tag).update(set__user_tags__S=new_tag)
                cls.objects(user_id=user_id, tag=old_tag).update(set__tag=new_tag, set__slug=slugify(new_tag))
            return cls.user_counts(user_id)

        # Update all stories: for each story that has old_tag, add new_tag (if not present) and remove old_tag
        # Use MongoDB's atomic operators for efficiency
        stories_with_old_tag = MStarredStory.objects(user_id=user_id, user_tags=old_tag)
        for story in stories_with_old_tag:
            user_tags = story.user_tags or []
            # Remove old_tag and add new_tag if not already present (case-insensitive check)
            new_tags = [t for t in user_tags if t.lower() != old_tag.lower()]
            # Check if new_tag (case-insensitive) is already present
            has_new_tag = any(t.lower() == new_tag.lower() for t in new_tags)
            if not has_new_tag:
                new_tags.append(new_tag)
            story.user_tags = new_tags
            story.save()

        # Delete the old tag count entry
        cls.objects(user_id=user_id, tag=old_tag).delete()

        # Recalculate counts for the user (this will create/update the new tag count)
        cls.count_tags_for_user(user_id)

        return cls.user_counts(user_id)

    @classmethod
    def delete_tag(cls, user_id, tag):
        """
        Delete a tag from all user's starred stories (stories remain saved, just without the tag).
        Returns the updated starred counts.
        """
        if not tag:
            return None

        tag = tag.strip()
        if not tag:
            return None

        # Remove the tag from all stories that have it
        MStarredStory.objects(user_id=user_id, user_tags=tag).update(pull__user_tags=tag)

        # Delete the tag count entry
        cls.objects(user_id=user_id, tag=tag).delete()

        return cls.user_counts(user_id)


class MSavedSearch(mongo.Document):
    user_id = mongo.IntField()
    query = mongo.StringField(max_length=1024)
    feed_id = mongo.StringField()
    slug = mongo.StringField(max_length=128)

    meta = {
        "collection": "saved_searches",
        "indexes": [
            "user_id",
            {
                "fields": ["user_id", "feed_id", "query"],
                "unique": True,
            },
        ],
        "ordering": ["query"],
        "allow_inheritance": False,
    }

    @property
    def rss_url(self, secret_token=None):
        if not secret_token:
            user = User.objects.select_related("profile").get(pk=self.user_id)
            secret_token = user.profile.secret_token

        slug = self.slug if self.slug else ""
        return "%s/reader/saved_search/%s/%s/%s" % (settings.NEWSBLUR_URL, self.user_id, secret_token, slug)

    @classmethod
    def user_searches(cls, user_id):
        searches = cls.objects.filter(user_id=user_id)
        searches = sorted(
            [
                {
                    "query": s.query,
                    "feed_address": s.rss_url,
                    "feed_id": s.feed_id,
                    "active": True,
                }
                for s in searches
            ],
            key=lambda x: (x.get("query", "") or "").lower(),
        )
        return searches

    @classmethod
    def save_search(cls, user_id, feed_id, query):
        user = User.objects.get(pk=user_id)
        params = dict(user_id=user_id, feed_id=feed_id, query=query, slug=slugify(query))
        try:
            saved_search = cls.objects.get(**params)
            logging.user(user, "~FRSaved search already exists: ~SB%s" % query)
        except cls.DoesNotExist:
            logging.user(user, "~FCCreating a saved search: ~SB%s~SN/~SB%s" % (feed_id, query))
            saved_search = cls.objects.create(**params)

        return saved_search

    @classmethod
    def delete_search(cls, user_id, feed_id, query):
        user = User.objects.get(pk=user_id)
        params = dict(user_id=user_id, feed_id=feed_id, query=query)
        try:
            saved_search = cls.objects.get(**params)
            logging.user(user, "~FCDeleting saved search: ~SB%s" % query)
            saved_search.delete()
        except cls.DoesNotExist:
            logging.user(user, "~FRCan't delete saved search, missing: ~SB%s~SN/~SB%s" % (feed_id, query))
        except cls.MultipleObjectsReturned:
            logging.user(
                user, "~FRFound multiple saved searches, deleting: ~SB%s~SN/~SB%s" % (feed_id, query)
            )
            cls.objects(**params).delete()


def empty_fetch_history():
    """Fetch history shaped like MFetchHistory.feed() returns, but with no entries.

    Used when the analytics DB is unavailable: callers index these keys
    directly, so they need every key present rather than an empty dict.
    """
    return {
        "feed_fetch_history": [],
        "page_fetch_history": [],
        "push_history": [],
    }


class MFetchHistory(mongo.Document):
    feed_id = mongo.IntField(unique=True)
    feed_fetch_history = mongo.DynamicField()
    page_fetch_history = mongo.DynamicField()
    push_history = mongo.DynamicField()
    raw_feed_history = mongo.DynamicField()

    meta = {
        "db_alias": "nbanalytics",
        "collection": "fetch_history",
        "allow_inheritance": False,
    }

    @classmethod
    @skip_when_analytics_down(default=empty_fetch_history)
    def feed(cls, feed_id, timezone=None, fetch_history=None):
        if not fetch_history:
            try:
                fetch_history = cls.objects.read_preference(pymongo.ReadPreference.PRIMARY).get(
                    feed_id=feed_id
                )
            except cls.DoesNotExist:
                fetch_history = cls.objects.create(feed_id=feed_id)
        history = {}

        for fetch_type in ["feed_fetch_history", "page_fetch_history", "push_history"]:
            history[fetch_type] = getattr(fetch_history, fetch_type)
            if not history[fetch_type]:
                history[fetch_type] = []
            for f, fetch in enumerate(history[fetch_type]):
                date_key = "push_date" if fetch_type == "push_history" else "fetch_date"
                history[fetch_type][f] = {
                    date_key: localtime_for_timezone(fetch[0], timezone).strftime("%Y-%m-%d %H:%M:%S"),
                    "status_code": fetch[1],
                    "message": fetch[2],
                }
        return history

    @classmethod
    @skip_when_analytics_down(default=0)
    def delete_for_feed(cls, feed_id):
        """Drop a merged-away feed's fetch history. Analytics is optional: an outage must
        never abort merge_feeds partway through (apps/rss_feeds/models.py)."""
        return cls.objects(feed_id=feed_id).delete()

    @classmethod
    @skip_when_analytics_down(default=empty_fetch_history)
    def add(cls, feed_id, fetch_type, date=None, message=None, code=None, exception=None):
        if not date:
            date = datetime.datetime.now()
        if message is not None:
            message = smart_str(message)[:4096]
        primary_objects = cls.objects.read_preference(pymongo.ReadPreference.PRIMARY)
        try:
            fetch_history = primary_objects.get(feed_id=feed_id)
        except cls.DoesNotExist:
            try:
                fetch_history = cls.objects.create(feed_id=feed_id)
            except NotUniqueError:
                fetch_history = primary_objects.get(feed_id=feed_id)

        if fetch_type == "feed":
            history = fetch_history.feed_fetch_history or []
        elif fetch_type == "page":
            history = fetch_history.page_fetch_history or []
        elif fetch_type == "push":
            history = fetch_history.push_history or []
        elif fetch_type == "raw_feed":
            history = fetch_history.raw_feed_history or []

        history = [[date, code, message]] + history
        any_exceptions = any([c for d, c, m in history if c not in [200, 304]])
        if any_exceptions:
            history = history[:25]
        elif fetch_type == "raw_feed":
            history = history[:10]
        else:
            history = history[:5]

        if fetch_type == "feed":
            fetch_history.feed_fetch_history = history
        elif fetch_type == "page":
            fetch_history.page_fetch_history = history
        elif fetch_type == "push":
            fetch_history.push_history = history
        elif fetch_type == "raw_feed":
            fetch_history.raw_feed_history = history

        fetch_history.save()

        if fetch_type == "feed":
            RStats.add("feed_fetch")

        return cls.feed(feed_id, fetch_history=fetch_history)


class DuplicateFeed(models.Model):
    duplicate_address = models.CharField(max_length=764, db_index=True)
    duplicate_link = models.CharField(max_length=764, null=True, db_index=True)
    duplicate_feed_id = models.CharField(max_length=255, null=True, db_index=True)
    feed = models.ForeignKey(Feed, related_name="duplicate_addresses", on_delete=models.CASCADE)

    def __str__(self):
        return "%s: %s / %s" % (self.feed, self.duplicate_address, self.duplicate_link)

    def canonical(self):
        return {
            "duplicate_address": self.duplicate_address,
            "duplicate_link": self.duplicate_link,
            "duplicate_feed_id": self.duplicate_feed_id,
            "feed_id": self.feed_id,
        }

    def save(self, *args, **kwargs):
        max_address = DuplicateFeed._meta.get_field("duplicate_address").max_length
        if len(self.duplicate_address) > max_address:
            self.duplicate_address = self.duplicate_address[:max_address]
        max_link = DuplicateFeed._meta.get_field("duplicate_link").max_length
        if self.duplicate_link and len(self.duplicate_link) > max_link:
            self.duplicate_link = self.duplicate_link[:max_link]

        super(DuplicateFeed, self).save(*args, **kwargs)


MERGE_FEEDS_INVENTORY_PREFIX = "MERGE_FEEDS_INVENTORY"
MERGE_FEEDS_INVENTORY_BATCH = 500


PRIVATE_FEED_ADDRESS_PLACEHOLDER = "private-feed-address:%s"
PRIVATE_FEED_LINK_PLACEHOLDER = "private-feed-link:%s"


class MMergeFeedsPrivateInventory(mongo.Document):
    """The address and link of a private branch (a feed with a parent) as they were when a
    merge inventoried it. The inventory line in the task log carries placeholders for them,
    since a private branch's address can hold a reader's access token and the logs travel
    further than the database; restore_merged_feed reads the real values from here by feed
    id and the inventory's logged_at. apps/rss_feeds/models.py"""

    feed_id = mongo.IntField()
    logged_at = mongo.StringField()
    feed_address = mongo.StringField()
    feed_link = mongo.StringField()

    meta = {
        "collection": "merge_feeds_private_inventory",
        "indexes": [("feed_id", "logged_at")],
        "allow_inheritance": False,
    }

    @classmethod
    def keep(cls, feed, logged_at):
        return cls.objects.create(
            feed_id=feed.pk, logged_at=logged_at, feed_address=feed.feed_address, feed_link=feed.feed_link
        )

    @classmethod
    def lookup(cls, feed_id, logged_at):
        return cls.objects(feed_id=feed_id, logged_at=logged_at).first()


def merge_feeds_inventory_record(record):
    """Write one merge inventory record as a single JSON line. It goes through the raw
    "newsblur" logger rather than utils.log.info, whose colorizer rewrites "[" and "]" and
    would corrupt the JSON. Read back with `manage.py restore_merged_feed`.
    apps/rss_feeds/models.py
    """
    logging.getlogger().info("%s %s" % (MERGE_FEEDS_INVENTORY_PREFIX, json.encode(record)))


def folder_names_holding_feed(folders, feed_id, parent=()):
    """Every folder path whose direct children include feed_id, as a list of names from the
    top ([] for the root), walking a UserSubscriptionFolders tree (ints are feeds,
    {name: [...]} dicts are folders). Full paths, so Work/News and Personal/News stay apart."""
    paths = []
    for item in folders:
        if isinstance(item, int) and item == feed_id:
            paths.append(list(parent))
        elif isinstance(item, dict):
            for name, children in item.items():
                paths.extend(folder_names_holding_feed(children, feed_id, tuple(parent) + (name,)))
    return paths


def log_merge_feeds_inventory(original_feed, duplicate_feed, recovery=False):
    """Log everything merge_feeds is about to touch, as JSON records, so a bad merge can be
    undone from the task logs alone with `manage.py restore_merged_feed` (forum #13830: a
    merge cascade-deleted two feeds and 700 subscriptions with no record of what they were).

    For both feeds: the full Feed row and FeedData rows as Django serializer objects, and
    every subscription as a serializer object plus the folder names that hold the feed in
    that reader's tree. That is exactly what a restore needs: the feed row with its original
    id (folder trees and starred stories point at ids), the subscription rows with their
    read state, and where in each reader's sidebar the feed belongs. Feeds branched from the
    duplicate are listed by id only, and a private branch among the two feeds themselves has
    its address and link replaced by placeholders in the log and kept in
    MMergeFeedsPrivateInventory instead, since a branch can be a reader's private URL
    carrying an access token. apps/rss_feeds/models.py
    """
    from django.core import serializers

    from apps.reader.models import UserSubscription, UserSubscriptionFolders

    merge = {
        "original_feed_id": original_feed.pk,
        "duplicate_feed_id": duplicate_feed.pk,
        "logged_at": datetime.datetime.utcnow().isoformat(),
        # A merge that folds a parked feed into a feed being restored is part of a recovery,
        # not a merge to undo; restore_merged_feed skips these when picking a snapshot.
        "recovery": recovery,
    }
    emitted_subscriptions = {}
    for role, feed in (("original", original_feed), ("duplicate", duplicate_feed)):
        emitted_subscriptions[role] = 0
        feed_object = json.decode(serializers.serialize("json", [feed]))[0]
        if feed.is_private_branch:
            MMergeFeedsPrivateInventory.keep(feed, merge["logged_at"])
            feed_object["fields"]["feed_address"] = PRIVATE_FEED_ADDRESS_PLACEHOLDER % feed.pk
            feed_object["fields"]["feed_link"] = PRIVATE_FEED_LINK_PLACEHOLDER % feed.pk
        merge_feeds_inventory_record(
            {
                "type": "feed",
                "role": role,
                "merge": merge,
                "object": feed_object,
                "private": feed.is_private_branch,
                "stories": MStory.objects(story_feed_id=feed.pk).count(),
                "starred": MStarredStory.objects(story_feed_id=feed.pk).count(),
            }
        )
        for feed_data in json.decode(serializers.serialize("json", FeedData.objects.filter(feed=feed))):
            merge_feeds_inventory_record(
                {"type": "feeddata", "role": role, "merge": merge, "object": feed_data}
            )
        # Batched by subscription id so a popular survivor never has every reader's sidebar
        # in memory at once inside the fetching worker.
        last_pk = 0
        while True:
            batch = list(
                UserSubscription.objects.filter(feed=feed, pk__gt=last_pk).order_by("pk")[
                    :MERGE_FEEDS_INVENTORY_BATCH
                ]
            )
            if not batch:
                break
            last_pk = batch[-1].pk
            # A popular feed's inventory takes a while; keep the merge's locks alive.
            renew_merge_feeds_locks()
            folder_rows = dict(
                UserSubscriptionFolders.objects.filter(
                    user_id__in=[sub.user_id for sub in batch]
                ).values_list("user_id", "folders")
            )
            for subscription in json.decode(serializers.serialize("json", batch)):
                user_id = subscription["fields"]["user"]
                folders_json = folder_rows.get(user_id)
                placements = []
                if folders_json:
                    placements = folder_names_holding_feed(json.decode(folders_json), feed.pk)
                merge_feeds_inventory_record(
                    {
                        "type": "subscription",
                        "role": role,
                        "merge": merge,
                        "object": subscription,
                        "folders": placements,
                        "has_folder_row": user_id in folder_rows,
                    }
                )
                emitted_subscriptions[role] += 1
    merge_feeds_inventory_record(
        {
            "type": "summary",
            "merge": merge,
            # Counts of the records written above, not live queries: a reader subscribing
            # between the batches and this summary must not make a complete inventory look cut short.
            "original_subscriptions": emitted_subscriptions["original"],
            "duplicate_subscriptions": emitted_subscriptions["duplicate"],
            "branches_of_duplicate": list(
                Feed.objects.filter(branch_from_feed=duplicate_feed).values_list("pk", flat=True)
            ),
            "duplicate_rows": DuplicateFeed.objects.filter(feed=duplicate_feed).count(),
        }
    )


def move_one_story(story, from_feed_id, to_feed_id, to_feed):
    """Move one loaded story to to_feed_id, or drop it when the target already has that
    story. Every write is conditional on the document still belonging to from_feed_id, so
    two merges of the same parked feed running at once (the restore command and a fetch
    worker's save) can never delete a story the other one just moved. Returns "moved",
    "dropped", or "gone". apps/rss_feeds/models.py
    """
    guid_hash = story.story_hash.split(":", 1)[1] if story.story_hash and ":" in story.story_hash else None
    if not guid_hash:
        return "gone"
    still_here = MStory.objects(id=story.id, story_feed_id=from_feed_id)
    new_hash = "%s:%s" % (to_feed_id, guid_hash)
    if MStory.objects(story_hash=new_hash).count():
        if still_here.delete():
            story.remove_from_redis()
            story.remove_from_search_index()
            return "dropped"
        return "gone"
    # Search and discovery index by the old hash and feed id; drop those entries and
    # index again under the new feed according to its own indexing settings.
    changes = dict(set__story_feed_id=to_feed_id, set__story_hash=new_hash)
    if story.story_permalink and story.story_hash in story.story_permalink:
        # A newsletter's permalink is its own story hash on this site (the newsletter-story
        # view, see apps/newsletters/models.py); it has to name the new hash, or the link in
        # the reader's email opens a 404.
        changes["set__story_permalink"] = story.story_permalink.replace(story.story_hash, new_hash)
    try:
        updated = still_here.update(**changes)
    except NotUniqueError:
        # A fetch of the target feed stored this story between the lookup above and the
        # update; the target copy wins and only the source copy goes.
        if still_here.delete():
            story.remove_from_redis()
            story.remove_from_search_index()
            return "dropped"
        return "gone"
    if not updated:
        return "gone"
    # The loaded story still carries the old feed id and hash, so these clear the old
    # Redis and search entries; the reload below picks up the new ones.
    story.remove_from_redis()
    story.remove_from_search_index()
    story.reload()
    story.sync_redis()
    if to_feed and to_feed.search_indexed:
        story.index_story_for_search()
    # Discovery indexing embeds the story's content through an outside model, far too slow
    # to do per story under the merge locks; move_stories_between_feeds queues it.
    return "moved"


def move_stories_between_feeds(from_feed_id, to_feed_id):
    """Re-home every story of from_feed_id under to_feed_id, dropping a copy whose story the
    target already has. MStory.save recomputes story_hash from the new feed id and re-syncs
    Redis, and RUserStory.switch_feed has already moved readers' read state to the new id.
    Used by merge_feeds for a feed parked by restore_merged_feed, whose stories were fetched
    while the original row was gone and would otherwise be deleted. apps/rss_feeds/models.py
    """
    moved = dropped = 0
    to_feed = Feed.get_by_id(to_feed_id)
    to_discover = []
    # no_cache: a large Archive feed's stories, content and all, must not pile up in the
    # cursor's result cache inside the worker while they are walked.
    for story in MStory.objects(story_feed_id=from_feed_id).no_cache():
        # An Archive feed can take longer than the lease; keep the locks, or stop.
        renew_merge_feeds_locks()
        outcome = move_one_story(story, from_feed_id, to_feed_id, to_feed)
        moved += outcome == "moved"
        dropped += outcome == "dropped"
        if outcome == "moved" and to_feed and to_feed.discover_indexed:
            to_discover.append(story.story_hash)
            if len(to_discover) >= 1000:
                queue_discover_indexing(to_discover)
                to_discover = []
    if to_discover:
        queue_discover_indexing(to_discover)
    logging.info(
        " ---> merge_feeds moved %s stories from %s to %s (%s duplicates dropped)"
        % (moved, from_feed_id, to_feed_id, dropped)
    )
    return moved, dropped


def queue_discover_indexing(story_hashes):
    """Index moved stories for discovery on the discover_indexer queue, the way a fetch does
    for new stories, so the embedding requests run in their own task and not under the
    merge locks. apps/rss_feeds/models.py"""
    IndexDiscoverStories.apply_async(
        kwargs=dict(story_ids=list(story_hashes)),
        queue="discover_indexer",
        time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
    )


# The lease is renewed inside a merge's loops (renew_merge_feeds_locks), so it only has to
# cover the longest single step, deleting a big duplicate's stories, and it bounds how long a
# process killed mid-merge keeps its feeds locked. A lease that expired mid-merge would let
# a second merge of the same feeds start, which is why renewal stops a merge whose lease is
# gone. apps/rss_feeds/models.py
MERGE_FEEDS_LOCK_TIMEOUT_SECONDS = 10 * 60
# The hash restore_merged_feed gives a feed re-added at a lost feed's address while the lost
# row comes back; Feed.save keeps it and merge_feeds moves such a feed's stories rather than
# deleting them. apps/rss_feeds/models.py
RESTORE_PARKED_HASH_PREFIX = "restore-parked-"
# A held lock is renewed once this much of its lease has passed since it was taken or last
# renewed. The check runs before every story, subscription or inventory record a locked loop
# handles and costs a clock read; the renewal itself is one Redis call. What is left of the
# lease is the margin one slow step (a Google News story's image lookup, a big delete) has to
# finish in. apps/rss_feeds/models.py
MERGE_FEEDS_RENEW_AFTER_FRACTION = 1 / 3
# Tests swap this for a clock they advance by hand.
_merge_lock_clock = time.monotonic
# How many times a writer follows a feed merged away while it waited for the feed's lock
# before it gives up on the write. apps/rss_feeds/models.py
FEED_WRITE_LOCK_ATTEMPTS = 5


def restore_target_from_parking_hash(parking_hash):
    """The id of the feed a restore-parked-<parked>-for-<target> hash names, or None."""
    try:
        return int(parking_hash.rsplit("-for-", 1)[1])
    except (AttributeError, IndexError, ValueError):
        return None


MERGE_FEEDS_LOCK_BLOCKING_SECONDS = 120
# A fetch holds its feed's lock only while the batch is written, and a fetch worker killed
# by its hard time limit never releases it, so the fetch lease is short and renewed before
# every story add_update_stories handles; a fetch that cannot get the lock quickly (a merge
# or restore of the feed is running) gives up and comes back on its next schedule rather
# than holding a worker slot. apps/rss_feeds/models.py
FETCH_LOCK_TIMEOUT_SECONDS = 2 * 60
FETCH_LOCK_BLOCKING_SECONDS = 30
# A fetch that could not get its feed's lock in time comes back this much later; nothing was
# written and the validators are untouched, so the same response is fetched again, and the
# wait is not a publisher failure. apps/rss_feeds/models.py
FETCH_LOCK_DEFERRAL_SECONDS = 5 * 60
# The Redis key (feed-update pool) that carries a deferral through the scheduling calls
# that follow a fetch; see Feed.defer_next_fetch. apps/rss_feeds/models.py
FETCH_DEFERRAL_KEY = "fetch_deferred:%s"
# A merge that keeps finding yet another feed for the survivor's final save to collide with
# stops widening its lock set here. apps/rss_feeds/models.py
MERGE_FEEDS_MAX_LOCKS = 6
# A branch needs at least this many subscriptions before it can outlive the feed it is branched
# from in a merge (merge_feeds_inverted_branch). Surviving clears its parent and makes its
# address public, and a reader's private URL (a token in the address) is read by one account,
# maybe a few; 12,170 branches on production had exactly one reader in September 2026. A feed wrongly
# re-parented under a copy has hundreds or thousands. apps/rss_feeds/models.py
MERGE_FEEDS_INVERTED_BRANCH_MIN_READERS = 10
# A merge that would move at least this many subscriptions is too big for a fetch task: the
# address check queues it as its own task (apps/rss_feeds/tasks.py MergeFeeds), and
# merge_feeds_locked logs the call that finishes it if it is cut short. apps/rss_feeds/models.py
MERGE_FEEDS_LARGE_MOVE_SUBSCRIPTIONS = 1000
# Set while a MergeFeeds for a pair of feeds is queued or running, so each failing fetch of the
# feed during a long merge does not queue another one (queue_merge_feeds_once). Its value says
# which task owns the pair and whether that task is still waiting in the queue
# ("queued:<token>") or merging ("running:<token>"). A task that starts takes the pair unless
# another task is already merging it, then re-arms the key with a full lifetime, so a wait in
# the queue does not use up that lifetime; only the owner's token clears it when it ends. It
# lives exactly as long as Celery lets the task run, so a task killed before it could clear it
# frees the pair when the kill would have landed. apps/rss_feeds/models.py
MERGE_FEEDS_QUEUED_KEY = "merge_feeds_queued:%s:%s"
MERGE_FEEDS_QUEUED_SECONDS = MERGE_FEEDS_TIME_LIMIT_SECONDS
MERGE_FEEDS_QUEUED_PREFIX = "queued:"
MERGE_FEEDS_RUNNING_PREFIX = "running:"
# A starting task takes the pair's key ("running:<its token>", fresh lifetime) unless any
# execution is already running the merge, and says whether it did. Rejecting every "running:"
# holder (even one with the same token) keeps a Celery redelivery after Kombu's 1-hour
# visibility timeout from entering finally and deleting the live worker's key. A queued task
# that has not started yet gives way: whichever task starts first does the merge, so a queue
# that stays behind can never keep handing the pair to a newer task that is still waiting.
# apps/rss_feeds/models.py
MERGE_FEEDS_CLAIM_SCRIPT = """
local holder = redis.call('get', KEYS[1])
if holder and string.sub(holder, 1, 8) == 'running:' then
    return 0
end
redis.call('set', KEYS[1], 'running:' .. ARGV[1], 'EX', ARGV[2])
return 1
"""
# Clears the pair's key only while it still holds one of the given values (this task's token,
# waiting or running), so a task never frees a pair another task owns. apps/rss_feeds/models.py
MERGE_FEEDS_RELEASE_SCRIPT = """
local holder = redis.call('get', KEYS[1])
for _, value in ipairs(ARGV) do
    if holder == value then
        return redis.call('del', KEYS[1])
    end
end
return 0
"""
# What the key held before tasks carried tokens; a task queued then carries no token and
# clears this value when it ends. apps/rss_feeds/models.py
MERGE_FEEDS_LEGACY_QUEUED_VALUE = "1"
# The merge locks this thread holds, by feed id. merge_feeds_locked ends with a full
# Feed.save of the survivor, which merges again on a hash collision; that nested merge must
# not wait on locks its own caller holds, and a long merge renews the leases of all of them.
# apps/rss_feeds/models.py
_merge_feeds_locks_held = threading.local()


def _merge_locks_held():
    if not hasattr(_merge_feeds_locks_held, "locks"):
        _merge_feeds_locks_held.locks = {}
    return _merge_feeds_locks_held.locks


def renew_merge_feeds_locks():
    """Extend the lease of every merge lock this thread holds back to the full timeout.
    Called from inside a merge's long loops (a parked feed's stories moving, a popular feed's
    subscriptions switching, the inventory being logged), so a merge that outlasts a lease
    keeps its locks; when a lease was already lost, the merge stops here instead of going on
    unlocked next to another merge of the same feeds. apps/rss_feeds/models.py"""
    now = _merge_lock_clock()
    for feed_id, held in list(_merge_locks_held().items()):
        lock, lease, renewed_at = held
        if now - renewed_at < lease * MERGE_FEEDS_RENEW_AFTER_FRACTION:
            continue
        try:
            lock.extend(lease, replace_ttl=True)
        except LockError as e:
            raise LockError("merge_feeds:%s lease was lost while the merge was running: %s" % (feed_id, e))
        held[2] = _merge_lock_clock()


@contextlib.contextmanager
def feed_write_lock(feed_id, timeout=None, blocking_timeout=None):
    """Hold the merge lock of the feed that feed_id resolves to, and yield that feed, or None
    when it is gone. Once a lock is held the feed is looked up again: a feed merged away
    while the caller waited resolves to its survivor (Feed.get_by_id follows DuplicateFeed),
    and the survivor's own lock is what protects its stories, so the stale lock is released
    and the survivor's taken and checked the same way. ProcessFeed writes a fetch's stories
    under it and EmailNewsletter stores a delivered newsletter under it, both on the short
    fetch lease. apps/rss_feeds/models.py"""
    locked_feed_id = feed_id
    for attempt in range(FEED_WRITE_LOCK_ATTEMPTS):
        with merge_feeds_lock(locked_feed_id, timeout=timeout, blocking_timeout=blocking_timeout):
            feed = Feed.get_by_id(locked_feed_id)
            if feed is None:
                logging.debug(" ***> Feed %s was deleted while it was being written to" % locked_feed_id)
                yield None
                return
            if feed.pk != locked_feed_id:
                logging.debug(
                    " ***> Feed %s was merged into %s while it was being written to, locking the survivor"
                    % (locked_feed_id, feed.pk)
                )
                locked_feed_id = feed.pk
                continue
            yield feed
            return
    logging.debug(
        " ***> Feed %s was merged away %s times while it was being written to, giving up"
        % (locked_feed_id, FEED_WRITE_LOCK_ATTEMPTS)
    )
    yield None


class merge_feeds_lock:
    """Per-feed Redis locks taken in id order, reentrant within a thread, released in reverse
    even when a later acquisition fails. merge_feeds holds them for both feeds (and for a
    third feed the survivor's final save would merge with), and ProcessFeed holds the one for
    the feed it is writing stories to, so a fetch in flight and a merge of the same feed take
    turns instead of stranding stories under a deleted id.

    Every thread acquires ids in increasing order, nested requests included: a request for an
    id below one this thread already holds is tried without waiting and fails at once when
    another worker has it. Waiting there is the one way two workers can each hold a lock the
    other needs, with both stalled until a blocking timeout fails one of them.
    apps/rss_feeds/models.py
    """

    def __init__(self, *feed_ids, timeout=None, blocking_timeout=None):
        self.feed_ids = [feed_id for feed_id in feed_ids if feed_id]
        # The lease and how long to wait for it: a merge's by default, a fetch's shorter ones
        # when ProcessFeed asks. Renewals keep each lock on the lease it was taken with.
        self.timeout = timeout or MERGE_FEEDS_LOCK_TIMEOUT_SECONDS
        self.blocking_timeout = blocking_timeout or MERGE_FEEDS_LOCK_BLOCKING_SECONDS
        self.locks = []
        self.entered = []
        self.taken = []

    def __enter__(self):
        held = _merge_locks_held()
        self.taken = [feed_id for feed_id in sorted(set(self.feed_ids)) if feed_id not in held]
        highest_held = max(held) if held else None
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        self.locks = [
            r.lock("merge_feeds:%s" % feed_id, timeout=self.timeout, blocking_timeout=self.blocking_timeout)
            for feed_id in self.taken
        ]
        try:
            for feed_id, lock in zip(self.taken, self.locks):
                # The locks already held (the caller's and the ones taken above) are renewed
                # while the next one is waited for: several waits of nearly the blocking
                # timeout would otherwise eat most of the first lease before the body ran.
                renew_merge_feeds_locks()
                out_of_order = highest_held is not None and feed_id < highest_held
                if not lock.acquire(blocking=not out_of_order):
                    if out_of_order:
                        raise LockError(
                            "merge_feeds:%s is held by another worker and this worker already holds "
                            "merge_feeds:%s; not waiting out of id order" % (feed_id, highest_held)
                        )
                    raise LockError(
                        "merge_feeds:%s was not released within %s seconds" % (feed_id, self.blocking_timeout)
                    )
                self.entered.append(lock)
                # Registered as it is taken, so its lease is tracked from its own acquisition.
                held[feed_id] = [lock, self.timeout, _merge_lock_clock()]
            # Every lease is still ours before the body runs.
            renew_merge_feeds_locks()
        except BaseException:
            self._release()
            raise
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self._release()

    def _release(self):
        # Also after a failed acquisition: a first lock taken before a second timed out must
        # not stay held until its lease runs out.
        held = _merge_locks_held()
        for feed_id in self.taken:
            held.pop(feed_id, None)
        for lock in reversed(self.entered):
            try:
                lock.release()
            except LockError as e:
                # A lease that ran out was already released by Redis; the others still go.
                logging.debug(" ***> merge_feeds lock %s already released: %s" % (lock.name, e))
        self.entered = []


def merge_feeds_orientation(original_feed, duplicate_feed, force=False, preserve_branch_from_feed=False):
    """Which of the two feeds survives a merge, the address it will carry, and the flags the
    merge runs with. A feed parked by restore_merged_feed always folds into the other one
    with the other one's parent kept; otherwise the feed with more readers survives, and a
    feed branched from another gives way to the unbranched one and lends it its address
    without the underscore, unless the unbranched feed is the branch's own parent and the
    branch has more subscriptions and at least MERGE_FEEDS_INVERTED_BRANCH_MIN_READERS of
    them (see merge_feeds_inverted_branch). A feed that is its own parent counts as
    unbranched. merge_feeds_locked applies the result; merge_feeds uses it to find the third
    feed the survivor's final save would merge with. apps/rss_feeds/models.py
    """
    # A feed parked by restore_merged_feed carries a placeholder hash while the original row
    # comes back; Feed.save keeps that hash and folds the row into the restored feed on any
    # save (a fetch worker's included), so whoever gets here first must have it fold into the
    # restored feed, never the other way round, with the parent kept.
    parked_duplicate = (duplicate_feed.hash_address_and_link or "").startswith(RESTORE_PARKED_HASH_PREFIX)
    if parked_duplicate:
        force = True
        preserve_branch_from_feed = True

    heavier_dupe = original_feed.num_subscribers < duplicate_feed.num_subscribers
    branched_original = (
        original_feed.is_branch_of_another_feed and not duplicate_feed.is_branch_of_another_feed
    )
    survivor_address = original_feed.feed_address
    inverted_branch = None if force else merge_feeds_inverted_branch(original_feed, duplicate_feed)
    if inverted_branch:
        # The branch is the feed people actually read, so it survives with its own address;
        # merge_feeds_locked clears its parent, which is the other feed being folded in.
        if inverted_branch.pk == duplicate_feed.pk:
            original_feed, duplicate_feed = duplicate_feed, original_feed
        survivor_address = original_feed.feed_address
    elif (heavier_dupe or branched_original) and not force:
        original_feed, duplicate_feed = duplicate_feed, original_feed
        survivor_address = original_feed.feed_address
        if branched_original:
            survivor_address = strip_underscore_from_feed_address(duplicate_feed.feed_address)
    return original_feed, duplicate_feed, survivor_address, force, preserve_branch_from_feed, parked_duplicate


def merge_feeds_queued_key(original_feed_id, duplicate_feed_id):
    """The pair's MERGE_FEEDS_QUEUED_KEY, the same whichever way round the pair is given.
    apps/rss_feeds/models.py"""
    return MERGE_FEEDS_QUEUED_KEY % tuple(sorted([int(original_feed_id), int(duplicate_feed_id)]))


def queue_merge_feeds_once(original_feed_id, duplicate_feed_id, feed_address=None):
    """Queue MergeFeeds for this pair unless one is already queued or running, and say whether
    this call queued it. The pair's key gets a fresh token that only the queued task carries.
    apps/rss_feeds/models.py
    """
    r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    key = merge_feeds_queued_key(original_feed_id, duplicate_feed_id)
    token = uuid.uuid4().hex
    if not r.set(key, MERGE_FEEDS_QUEUED_PREFIX + token, nx=True, ex=MERGE_FEEDS_QUEUED_SECONDS):
        return False
    try:
        MergeFeeds.apply_async(
            args=(original_feed_id, duplicate_feed_id, feed_address),
            headers={MERGE_FEEDS_QUEUED_TOKEN_HEADER: token},
        )
    except Exception:
        # The task never reached the broker, so nothing would ever clear the key and the pair
        # would sit blocked for its whole lifetime. Free it for the next collision and let the
        # fetch fail the way it would have without the key. If Redis is down too, the broker
        # error is still the one that surfaces.
        try:
            release_merge_feeds_queued(original_feed_id, duplicate_feed_id, token)
        except RedisError as e:
            logging.debug(
                " ***> Could not free merge_feeds_queued for %s/%s after a failed publish: %s"
                % (original_feed_id, duplicate_feed_id, e)
            )
        raise
    return True


def claim_merge_feeds_queued(original_feed_id, duplicate_feed_id, token):
    """A MergeFeeds starting: take the pair's key for this task's token with a full lifetime
    from now, unless another task is already running the merge. A task that is only queued
    gives way to this one. Says whether this task owns the pair. apps/rss_feeds/models.py
    """
    r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    key = merge_feeds_queued_key(original_feed_id, duplicate_feed_id)
    return bool(r.eval(MERGE_FEEDS_CLAIM_SCRIPT, 1, key, token, MERGE_FEEDS_QUEUED_SECONDS))


def release_merge_feeds_queued(original_feed_id, duplicate_feed_id, token):
    """Let the next collision of this pair queue a merge again, if this token still owns the
    pair (MergeFeeds calls this when it ends, however it ends). A task queued before tokens
    existed passes None and clears the old "1" value it was queued with.
    apps/rss_feeds/models.py"""
    r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
    key = merge_feeds_queued_key(original_feed_id, duplicate_feed_id)
    if token:
        values = [MERGE_FEEDS_QUEUED_PREFIX + token, MERGE_FEEDS_RUNNING_PREFIX + token]
    else:
        values = [MERGE_FEEDS_LEGACY_QUEUED_VALUE]
    r.eval(MERGE_FEEDS_RELEASE_SCRIPT, 1, key, *values)


def settle_address_check_merge(feed, feed_address):
    """Finish check_feed_link_for_feed_address once its save, and any merge that save set off
    inline or through MergeFeeds, is done: the surviving feed takes the discovered address
    when it does not already have it (a merge keeps the heavier feed's own address, and the
    feed that held the discovered one is gone now) and is marked healthy only if it did.
    Returns (fixed, feed) for the fetcher, which records an error when nothing was fixed.
    apps/rss_feeds/models.py
    """
    if feed.is_authenticated_feed or feed_address.startswith(feed_auth.PREFIX):
        return False, feed
    if feed.feed_address != feed_address:
        if Feed.feed_holding_address(feed_address, feed.feed_link, exclude_ids=[feed.pk]):
            # A merge cut short left the other feed in place; the next collision resumes it.
            return False, feed
        feed.feed_address = feed_address
        feed = feed.save() or feed
    feed.count_subscribers()
    # feed.schedule_feed_fetch_immediately() # Don't fetch as it can get stuck in a loop
    feed.has_feed_exception = False
    feed.active = True
    feed = feed.save() or feed
    return True, feed


def merge_feeds_inverted_branch(original_feed, duplicate_feed):
    """The branched one of the two feeds when it is branched from the other one, the other one
    is unbranched or its own parent, and the branch has more subscriptions than it does and at least
    MERGE_FEEDS_INVERTED_BRANCH_MIN_READERS of them, or None. A reader's private branch
    normally gives way in a merge, but Change Feed Address used to re-parent an existing feed
    under the reader's copy, which left popular feeds branched from small or empty ones;
    Hacker News was one, and it lost a merge to an empty RSSHub copy (forum #13860). Which of
    the two was created first says nothing either way (a merge re-parents branches onto a
    newer survivor, and the bug re-parented feeds under older copies too), so the readers
    decide. num_subscribers is summed over the whole branch family, so it reads the same on
    both feeds; the subscription rows tell them apart. apps/rss_feeds/models.py
    """
    from apps.reader.models import UserSubscription

    if original_feed.branch_from_feed_id == duplicate_feed.pk:
        branch, trunk = original_feed, duplicate_feed
    elif duplicate_feed.branch_from_feed_id == original_feed.pk:
        branch, trunk = duplicate_feed, original_feed
    else:
        return None
    if trunk.is_branch_of_another_feed:
        return None
    branch_readers = UserSubscription.objects.filter(feed_id=branch.pk).count()
    if branch_readers < MERGE_FEEDS_INVERTED_BRANCH_MIN_READERS:
        return None
    trunk_readers = UserSubscription.objects.filter(feed_id=trunk.pk).count()
    if branch_readers > trunk_readers:
        return branch
    return None


def merge_feeds_collision_id(
    original_feed_id, duplicate_feed_id, force=False, preserve_branch_from_feed=False
):
    """The id of a third feed already holding the address and link the survivor is saved
    with at the end of the merge, or None. Looked up the way Feed.save does on its
    IntegrityError: by the hash, then by the exact address and link, since the stored hash
    of either feed can be stale after a save with update_fields. apps/rss_feeds/models.py
    """
    try:
        original_feed = Feed.objects.get(pk=original_feed_id)
        duplicate_feed = Feed.objects.get(pk=duplicate_feed_id)
    except Feed.DoesNotExist:
        return None
    original_feed, duplicate_feed, survivor_address, _, _, _ = merge_feeds_orientation(
        original_feed, duplicate_feed, force, preserve_branch_from_feed
    )
    third_feed = Feed.feed_holding_address(
        survivor_address, original_feed.feed_link, exclude_ids=[original_feed.pk, duplicate_feed.pk]
    )
    return third_feed.pk if third_feed else None


def merge_feeds(original_feed_id, duplicate_feed_id, force=False, preserve_branch_from_feed=False):
    """Fold duplicate_feed into original_feed and delete it. With preserve_branch_from_feed
    the survivor keeps its own parent (unless that parent is the duplicate being deleted),
    which restore_merged_feed relies on so a restored private branch never turns public
    partway through the merge.

    Merges of the same duplicate are serialized on a Redis lock: restore_merged_feed and a
    fetch worker saving a parked feed can both arrive here, and two interleaved runs could
    each load a subscription before the other moved it and then delete it as a duplicate.

    The survivor's final save merges again when its address and link already belong to a
    third feed (see merge_feeds_collision_id), so that feed's lock is taken up front with the
    other two, in one ordered acquisition: a nested merge that waited for it out of id order
    could sit in a cycle with another worker merging the same feeds the other way round.
    apps/rss_feeds/models.py
    """
    if original_feed_id == duplicate_feed_id:
        logging.info(" ***> Merging the same feed. Ignoring...")
        return original_feed_id
    if not original_feed_id or not duplicate_feed_id:
        # Feed.save reaches here with self.pk None when a brand-new feed collides on insert;
        # there is nothing to lock and the body's missing-feed guard answers.
        return merge_feeds_locked(original_feed_id, duplicate_feed_id, force, preserve_branch_from_feed)
    # One lock per feed, taken in id order so two merges never wait on each other in a
    # cycle: merge_feeds(a, b) may swap the two when b has more readers, and merge_feeds(c, a)
    # touching a at the same time must wait for a's lock as well.
    lock_ids = {original_feed_id, duplicate_feed_id}
    while True:
        with merge_feeds_lock(*lock_ids):
            collision_id = merge_feeds_collision_id(
                original_feed_id, duplicate_feed_id, force, preserve_branch_from_feed
            )
            if collision_id and collision_id not in lock_ids and len(lock_ids) < MERGE_FEEDS_MAX_LOCKS:
                # Checked under the locks, so neither feed's address can move underneath the
                # answer. The wider set is taken again from scratch, in id order, rather than
                # adding the new id below the ones already held.
                logging.info(
                    " ---> merge_feeds(%s, %s): the survivor's address already belongs to feed %s, "
                    "locking it too" % (original_feed_id, duplicate_feed_id, collision_id)
                )
                lock_ids.add(collision_id)
                continue
            return merge_feeds_locked(original_feed_id, duplicate_feed_id, force, preserve_branch_from_feed)


def merge_feeds_locked(original_feed_id, duplicate_feed_id, force=False, preserve_branch_from_feed=False):
    """The body of merge_feeds; call merge_feeds, which holds the per-duplicate lock."""
    from apps.notifications.models import MUserFeedNotification
    from apps.reader.models import MCustomFeedIcon, UserSubscription
    from apps.social.models import MSharedStory
    from apps.team.models import TeamFeed
    from apps.team.story_comments import MTeamComment
    from apps.team.story_state import MTeamStory

    if original_feed_id == duplicate_feed_id:
        logging.info(" ***> Merging the same feed. Ignoring...")
        return original_feed_id
    try:
        original_feed = Feed.objects.get(pk=original_feed_id)
        duplicate_feed = Feed.objects.get(pk=duplicate_feed_id)
    except Feed.DoesNotExist:
        logging.info(" ***> Already deleted feed: %s" % duplicate_feed_id)
        return original_feed_id

    # apps/rss_feeds/models.py: never move a reader or stories across a login boundary.
    # Feed.save passes its own id second and follows the returned id after a collision.
    if original_feed.is_authenticated_feed or duplicate_feed.is_authenticated_feed:
        return duplicate_feed_id

    # merge_feeds took the locks for the orientation this decides (and for a third feed the
    # survivor's final save collides with); it is decided again here from the rows as they
    # are under the locks.
    (
        original_feed,
        duplicate_feed,
        survivor_address,
        force,
        preserve_branch_from_feed,
        parked_duplicate,
    ) = merge_feeds_orientation(original_feed, duplicate_feed, force, preserve_branch_from_feed)
    original_feed_id, duplicate_feed_id = original_feed.pk, duplicate_feed.pk
    original_feed.feed_address = survivor_address

    logging.info(
        " ---> Feed: [%s - %s] %s - %s"
        % (original_feed_id, duplicate_feed_id, original_feed, original_feed.loggable_link)
    )
    logging.info(
        "            Orig ++> %s: (%s subs) %s / %s %s"
        % (
            original_feed.pk,
            original_feed.num_subscribers,
            original_feed.loggable_address,
            original_feed.loggable_link,
            " [B: %s]" % original_feed.branch_from_feed.pk if original_feed.branch_from_feed else "",
        )
    )
    logging.info(
        "            Dupe --> %s: (%s subs) %s / %s %s"
        % (
            duplicate_feed.pk,
            duplicate_feed.num_subscribers,
            duplicate_feed.loggable_address,
            duplicate_feed.loggable_link,
            " [B: %s]" % duplicate_feed.branch_from_feed.pk if duplicate_feed.branch_from_feed else "",
        )
    )

    log_merge_feeds_inventory(original_feed, duplicate_feed, recovery=parked_duplicate)

    keep_parent = preserve_branch_from_feed and original_feed.branch_from_feed_id not in (
        None,
        duplicate_feed.pk,
    )
    if not keep_parent:
        original_feed.branch_from_feed = None

    user_subs = UserSubscription.objects.filter(feed=duplicate_feed).order_by("-pk")
    moving_subscriptions = user_subs.count()
    if moving_subscriptions >= MERGE_FEEDS_LARGE_MOVE_SUBSCRIPTIONS:
        logging.info(
            " ---> merge_feeds is moving %s subscriptions from %s to %s; if it is stopped partway, "
            "rerun merge_feeds(%s, %s, force=%s) to finish it"
            % (
                moving_subscriptions,
                duplicate_feed.pk,
                original_feed.pk,
                original_feed.pk,
                duplicate_feed.pk,
                force,
            )
        )
    for user_sub in user_subs:
        renew_merge_feeds_locks()
        user_sub.switch_feed(original_feed, duplicate_feed)

    # Switch starred stories and their counts to the new feed. Each of these walks renews
    # the merge's locks per record; the lease is checked again before every phase that
    # deletes or rewrites something, so nothing is written under a lease that ran out.
    MStarredStory.switch_feed(original_feed.pk, duplicate_feed.pk)
    MStarredStoryCounts.switch_feed(original_feed.pk, duplicate_feed.pk)

    # Switch notification settings to the new feed
    MUserFeedNotification.switch_feed(original_feed.pk, duplicate_feed.pk)

    # Switch custom feed icons to the new feed
    MCustomFeedIcon.switch_feed(original_feed.pk, duplicate_feed.pk)

    # Switch the sites in team folders to the new feed, before deleting the duplicate would take them along
    TeamFeed.switch_feed(original_feed.pk, duplicate_feed.pk)

    # Switch each team's state of the duplicate's stories, claims, statuses, must reads and reactions, to the same
    # stories on the new feed (apps/team/story_state.py)
    MTeamStory.switch_feed(original_feed.pk, duplicate_feed.pk)

    # Switch each team's comments on the duplicate's stories to the same stories on the new feed, once their state
    # moved, so each story's comment count is counted on the new feed (apps/team/story_comments.py)
    MTeamComment.switch_feed(original_feed.pk, duplicate_feed.pk)

    # Switch adopted Timeless Reads stories, ES entries, and votes to the new feed
    from apps.timeless.models import MTimelessStory

    MTimelessStory.switch_feed(original_feed.pk, duplicate_feed.pk)

    def delete_story_feed(model, feed_field="feed_id"):
        duplicate_stories = model.objects(**{feed_field: duplicate_feed.pk})
        # if duplicate_stories.count():
        #     logging.info(" ---> Deleting %s %s" % (duplicate_stories.count(), model))
        duplicate_stories.delete()

    if parked_duplicate:
        # A parked feed collected its stories while the original row was gone; they move to
        # the restored feed rather than being deleted, whatever a fetch worker adds meanwhile.
        move_stories_between_feeds(duplicate_feed.pk, original_feed.pk)

    renew_merge_feeds_locks()
    # Clear Redis story hashes before bulk-deleting stories, since queryset
    # .delete() bypasses the instance MStory.delete() / remove_from_redis().
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    r.delete("F:%s" % duplicate_feed.pk)
    r.delete("zF:%s" % duplicate_feed.pk)
    if not parked_duplicate:
        # A parked feed's stories were moved above and are moved once more right before the
        # row goes, so a story a fetch worker adds in between is carried across, never deleted.
        delete_story_feed(MStory, "story_feed_id")
    delete_story_feed(MFeedPage, "feed_id")
    delete_story_feed(MFeedIcon, "feed_id")
    MFetchHistory.delete_for_feed(duplicate_feed.pk)

    redirect_address, redirect_link = duplicate_feed.feed_address, duplicate_feed.feed_link
    if parked_duplicate:
        # A parked feed can have followed a publisher's redirect onto an address another live
        # feed holds. The redirect by id must still resolve (a fetch of the parked feed in
        # flight lands on the survivor), but that address has to keep resolving to its owner,
        # so the row carries the survivor's own address instead.
        address_owner = Feed.feed_holding_address(
            redirect_address, redirect_link, exclude_ids=[duplicate_feed.pk, original_feed.pk]
        )
        if address_owner:
            logging.info(
                " ---> merge_feeds: parked feed %s sits at an address feed %s owns; its redirect keeps "
                "only the id" % (duplicate_feed.pk, address_owner.pk)
            )
            redirect_address, redirect_link = original_feed.feed_address, original_feed.feed_link
    try:
        DuplicateFeed.objects.create(
            duplicate_address=redirect_address,
            duplicate_link=redirect_link,
            duplicate_feed_id=duplicate_feed.pk,
            feed=original_feed,
        )
    except (IntegrityError, OperationError) as e:
        logging.info(" ***> Could not save DuplicateFeed: %s" % e)

    # Switch this dupe feed's dupe feeds over to the new original.
    duplicate_feeds_duplicate_feeds = DuplicateFeed.objects.filter(feed=duplicate_feed)
    for dupe_feed in duplicate_feeds_duplicate_feeds:
        dupe_feed.feed = original_feed
        dupe_feed.duplicate_feed_id = duplicate_feed.pk
        dupe_feed.save()

    logging.debug(
        " ---> Dupe subscribers (%s): %s, Original subscribers (%s): %s"
        % (duplicate_feed.pk, duplicate_feed.num_subscribers, original_feed.pk, original_feed.num_subscribers)
    )
    # Until migration 0014 made branch_from_feed PROTECT, deleting the duplicate cascaded to
    # every feed branched from it, including the survivor when it was one of them (forum
    # #13830). Re-parent those feeds to the survivor and persist the survivor's cleared parent
    # before the delete: that keeps them (and their private-branch status) and is also what
    # lets the protected delete go through.
    branched_feeds = Feed.objects.filter(branch_from_feed=duplicate_feed).exclude(pk=original_feed.pk)
    for branched_id in branched_feeds.values_list("pk", flat=True):
        logging.info(
            " ---> merge_feeds re-parenting feed %s from %s to %s"
            % (branched_id, duplicate_feed.pk, original_feed.pk)
        )
    branched_feeds.update(branch_from_feed=original_feed)
    if not keep_parent:
        Feed.objects.filter(pk=original_feed.pk).update(branch_from_feed=None)
    if parked_duplicate:
        move_stories_between_feeds(duplicate_feed.pk, original_feed.pk)
    renew_merge_feeds_locks()
    if duplicate_feed.pk != original_feed.pk:
        duplicate_feed.delete()
    else:
        logging.debug(" ***> Duplicate feed is the same as original feed. Panic!")
    logging.debug(" ---> Deleted duplicate feed: %s/%s" % (duplicate_feed, duplicate_feed_id))
    if not keep_parent:
        original_feed.branch_from_feed = None
    renew_merge_feeds_locks()
    original_feed.count_subscribers()
    try:
        original_feed.save()
    except LockError as e:
        # The save collided with a feed merge_feeds did not lock up front (it took the
        # address in the moment between the collision lookup and now) and that feed's lock
        # is held elsewhere. This merge's bookkeeping is done; the collision is merged by
        # the survivor's next save, which every fetch performs.
        logging.info(
            " ***> merge_feeds(%s, %s): the survivor's save collided with a feed whose lock is held, "
            "leaving that merge to the next save: %s" % (original_feed_id, duplicate_feed_id, e)
        )
    logging.debug(" ---> Now original subscribers: %s" % (original_feed.num_subscribers))

    renew_merge_feeds_locks()
    MSharedStory.switch_feed(original_feed_id, duplicate_feed_id)

    return original_feed_id


def rewrite_folders(folders, original_feed, duplicate_feed):
    new_folders = []

    for k, folder in enumerate(folders):
        if isinstance(folder, int):
            if folder == duplicate_feed.pk:
                # logging.info("              ===> Rewrote %s'th item: %s" % (k+1, folders))
                new_folders.append(original_feed.pk)
            else:
                new_folders.append(folder)
        elif isinstance(folder, dict):
            for f_k, f_v in list(folder.items()):
                new_folders.append({f_k: rewrite_folders(f_v, original_feed, duplicate_feed)})

    return new_folders
