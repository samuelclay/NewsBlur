"""Reader models: UserSubscription, UserSubscriptionFolders, and starred/read story tracking.

UserSubscription links a user to a feed with per-user unread counts and scores.
UserSubscriptionFolders stores the user's folder hierarchy as nested JSON.
Additional MongoDB models track read stories (RUserStory) and starred stories.
"""

import datetime
import hashlib
import heapq
import re
import time
import uuid
from operator import itemgetter
from pprint import pprint

import mongoengine as mongo
import pymongo
import redis
from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import IntegrityError, models, transaction
from django.db.models import Count, Q
from django.template.defaultfilters import slugify
from django.utils.translation import gettext
from redis.exceptions import LockError

from apps.analyzer.models import (
    MClassifierAuthor,
    MClassifierFeed,
    MClassifierTag,
    MClassifierText,
    MClassifierTitle,
    MClassifierUrl,
    apply_classifier_author_regex,
    apply_classifier_authors,
    apply_classifier_feeds,
    apply_classifier_tags,
    apply_classifier_text_regex,
    apply_classifier_texts,
    apply_classifier_title_regex,
    apply_classifier_titles,
    apply_classifier_url_regex,
    apply_classifier_urls,
    move_feed_classifiers,
)
from apps.analyzer.tfidf import tfidf
from apps.reader import feed_auth
from apps.reader import folders as folder_trees
from apps.reader.managers import UserSubscriptionManager
from apps.reader.metrics import (
    STORY_HASHES_DURATION,
    UNREAD_CACHE_FAST_PATH,
    UNREAD_CACHE_FEED_STATE,
    UNREAD_CACHE_REBUILD_CALLS,
    UNREAD_CACHE_REBUILD_FEEDS_PER_CALL,
    UNREAD_CACHE_REBUILT_FEEDS,
    normalize_reader_metrics_read_filter,
    normalize_reader_metrics_source,
)
from apps.rss_feeds.models import DuplicateFeed, Feed, MStory, renew_merge_feeds_locks
from apps.rss_feeds.tasks import NewFeeds
from utils import json_functions as json
from utils import log as logging
from utils.feed_functions import add_object_to_folder, chunks
from utils.feedfinder_forman import FeedAuthenticationRequired
from utils.folder_paths import (
    INVALID_FOLDER_PATH,
    InvalidFolderPath,
    iter_folder_paths,
    resolve_folder_path,
    unique_folder_path,
)

# apps/reader/models.py: An archive backfill starts one feed's walk this many seconds apart, queuing
# a batch at a time so no countdown waits anywhere near the broker's one hour visibility timeout
# (dispatch_archive_backfill).
ARCHIVE_BACKFILL_STAGGER_SECONDS = 10
ARCHIVE_BACKFILL_BATCH_SIZE = 60
# A backfill's state, its list of feeds, and the user's claim last this long past the last dispatch,
# well beyond any delay a dispatch can see, so a slow backfill is never mistaken for an abandoned one.
ARCHIVE_BACKFILL_STATE_SECONDS = 2 * 24 * 60 * 60
# The finish checks this often for walks still going, this many times, before it runs anyway.
ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS = 5 * 60
ARCHIVE_BACKFILL_FINISH_MAX_RECHECKS = 12


def unread_cutoff_default():
    return datetime.datetime.utcnow() - datetime.timedelta(days=settings.DAYS_OF_UNREAD)


# models.py: the fields UserSubscription.subs_for_feeds reads, all that reading a site's stories needs.
SUBS_FOR_FEEDS_FIELDS = (
    "user",
    "feed",
    "mark_read_date",
    "is_trained",
    "needs_unread_recalc",
    "auto_mark_read_days",
    "unread_count_neutral",
    "unread_count_positive",
)
# models.py: where a User instance keeps its UnreadWindow for the rest of its request (UnreadWindow.of).
UNREAD_WINDOW_MEMO = "_unread_window"
# models.py: what a teammate's own read state of a team site carries while a request reads it (apps/team/read_rows.py
# lay_over): the subscription holding the site for the team, whose training scores it; that account's User, whose
# unread window it is read with; and the names of the columns that are the team's, laid over it, which a save never
# writes.
TEAM_ROW_ATTR = "_team_row"
TEAM_USER_ATTR = "_team_user"
TEAM_COLUMNS_ATTR = "_team_columns"


def team_window_user(usersub, user_id):
    """The account whose unread window, folder settings and folders a subscription is read with when it isn't simply
    user_id's own: a team owner's subscription a teammate reads through, read as the owner, or a teammate's own read
    state of a team site, read with the team's (apps/team/read_rows.py). None for user_id's own subscription.
    """
    team_user = getattr(usersub, TEAM_USER_ATTR, None)
    if team_user is not None:
        return team_user
    if usersub.user_id != user_id:
        return usersub.user
    return None


def unread_filter(count_fields):
    """The filter for a subscription with an unread story in any of these counts."""
    unread = Q(**{"%s__gt" % count_fields[0]: 0})
    for field in count_fields[1:]:
        unread |= Q(**{"%s__gt" % field: 0})
    return unread


def has_unread(usersub, count_fields):
    """unread_filter, asked of a subscription already read."""
    return any(getattr(usersub, field) > 0 for field in count_fields)


# models.py: the counts an unread story list asks for (UserSubscription.subs_for_feeds), and with the ones training
# hides for a list that shows them too.
UNREAD_COUNTS = ("unread_count_neutral", "unread_count_positive")
UNREAD_COUNTS_WITH_HIDDEN = UNREAD_COUNTS + ("unread_count_negative",)


class UnreadWindow:
    """How far back one account's unread stories reach on its subscriptions: its unread window (Profile.unread_cutoff),
    and for Premium Archive its folder auto mark read settings and folders, read once (apps/reader/folders.py
    RecountFolders). A team site always reads with the team owner's window, whoever reads it, so a teammate's settings
    never trim what the team's unread cache holds."""

    @classmethod
    def of(cls, user):
        """The window of an account whose subscriptions a request reads through, a team owner's, kept by that User
        instance for the rest of the request (apps/team/folders.py seat_of hands out one owner User a request), so
        however many times the request reads the owner's sites their settings and folders are read once."""
        window = getattr(user, UNREAD_WINDOW_MEMO, None)
        if window is None:
            window = cls(user)
            setattr(user, UNREAD_WINDOW_MEMO, window)
        return window

    def __init__(self, user):
        self.profile = user.profile
        self.cutoff_date = self.profile.unread_cutoff
        self.is_archive = self.profile.is_archive
        self.folder_settings = None
        self.feed_folder_mapping = None
        self.team_root = None
        if self.is_archive:
            folders = folder_trees.RecountFolders(user)
            self.folder_settings = folders.settings()
            resolved = folders.resolved(self.folder_settings)
            self.feed_folder_mapping = resolved.feed_folder_mapping()
            self.team_root = resolved.team_root

    def read_date(self, usersub):
        """The Unix time a subscription's unread stories start at."""
        effective_cutoff = self.cutoff_date
        if self.is_archive:
            auto_mark_read_cutoff = usersub.get_auto_mark_read_cutoff(
                self.folder_settings,
                self.feed_folder_mapping,
                user_profile=self.profile,
                team_root=self.team_root,
            )
            if auto_mark_read_cutoff:
                effective_cutoff = max(auto_mark_read_cutoff, self.cutoff_date)
        return int(max(usersub.mark_read_date, effective_cutoff).strftime("%s"))


class FeedCredential(models.Model):
    subscription = models.OneToOneField("UserSubscription", primary_key=True, on_delete=models.CASCADE)
    encrypted_credentials = models.BinaryField()

    @classmethod
    def can_read(cls, feed, user):
        # apps/reader/models.py: only the credential's owner can open or refresh a private feed.
        if not feed.is_authenticated_feed:
            return True
        return (
            user.is_authenticated
            and cls.objects.filter(subscription__feed=feed, subscription__user=user).exists()
        )

    @classmethod
    def can_read_story(cls, story, user):
        return bool(story and cls.visible_stories([story], user))

    @classmethod
    def visible_stories(cls, stories, user):
        # apps/reader/views.py accepts story hashes independently of the user's subscriptions.
        # Use the resolved feed on both Mongo documents and formatted search results.
        stories = list(stories)
        feed_ids = {story["story_feed_id"] for story in stories}
        private = Feed.objects.filter(pk__in=feed_ids, feed_address__startswith=feed_auth.PREFIX)
        owned = cls.objects.filter(subscription__user_id=user.pk).values("subscription__feed_id")
        hidden = set(private.exclude(pk__in=owned).values_list("pk", flat=True))
        return [story for story in stories if story["story_feed_id"] not in hidden]


class UserSubscription(models.Model):
    """
    A feed which a user has subscribed to. Carries all of the cached information
    about the subscription, including unread counts of the three primary scores.

    Also has a dirty flag (needs_unread_recalc) which means that the unread counts
    are not accurate and need to be calculated with `self.calculate_feed_scores()`.
    """

    FEED_AUTH_REQUIRED = -2

    user = models.ForeignKey(User, related_name="subscriptions", on_delete=models.CASCADE)
    feed = models.ForeignKey(Feed, related_name="subscribers", on_delete=models.CASCADE)
    user_title = models.CharField(max_length=255, null=True, blank=True)
    active = models.BooleanField(default=False)
    last_read_date = models.DateTimeField(default=unread_cutoff_default)
    mark_read_date = models.DateTimeField(default=unread_cutoff_default)
    unread_count_neutral = models.IntegerField(default=0)
    unread_count_positive = models.IntegerField(default=0)
    unread_count_negative = models.IntegerField(default=0)
    unread_count_updated = models.DateTimeField(default=datetime.datetime.now)
    oldest_unread_story_date = models.DateTimeField(default=datetime.datetime.now)
    needs_unread_recalc = models.BooleanField(default=False)
    feed_opens = models.IntegerField(default=0)
    is_trained = models.BooleanField(default=False)
    auto_mark_read_days = models.IntegerField(null=True, blank=True, default=None)
    # None = inherit from folder/site-wide
    # 0 = never auto-mark (explicit override to disable aging)
    # 1-365 = days until auto-mark
    mute_expires_at = models.DateTimeField(null=True, blank=True, default=None)
    # None = permanent mute (or not muted if active=True)
    # datetime = auto-unmute after this time

    objects = UserSubscriptionManager()

    def __str__(self):
        return "[%s (%s): %s (%s)] " % (self.user.username, self.user.pk, self.feed.feed_title, self.feed.pk)

    class Meta:
        unique_together = ("user", "feed")

    def canonical(self, full=False, include_favicon=True, classifiers=None):
        feed = self.feed.canonical(full=full, include_favicon=include_favicon)
        feed["feed_title"] = self.user_title or feed["feed_title"]
        feed["ps"] = self.unread_count_positive
        feed["nt"] = self.unread_count_neutral
        feed["ng"] = self.unread_count_negative
        feed["active"] = self.active
        feed["feed_opens"] = self.feed_opens
        feed["subscribed"] = True
        if self.auto_mark_read_days is not None:
            feed["auto_mark_read_days"] = self.auto_mark_read_days
        if self.mute_expires_at is not None:
            feed["mute_expires_at"] = self.mute_expires_at.isoformat()
        if classifiers:
            feed["classifiers"] = classifiers

        return feed

    def save(self, *args, **kwargs):
        # models.py: a teammate's own read state of a team site carries the team's title, mute, auto mark read days and
        # training while a request reads it (apps/team/read_rows.py lay_over), so a save writes only its other columns
        # and the ones it keeps for itself stay as they were.
        team_columns = getattr(self, TEAM_COLUMNS_ATTR, None)
        if team_columns:
            update_fields = kwargs.get("update_fields")
            if update_fields is None:
                deferred = self.get_deferred_fields()
                update_fields = [
                    field.attname
                    for field in self._meta.concrete_fields
                    if not field.primary_key and field.attname not in deferred
                ]
            kwargs["update_fields"] = [field for field in update_fields if field not in team_columns]
            if not kwargs["update_fields"]:
                return
        user_title_max = self._meta.get_field("user_title").max_length
        if self.user_title and len(self.user_title) > user_title_max:
            self.user_title = self.user_title[:user_title_max]
        try:
            with transaction.atomic():
                super(UserSubscription, self).save(*args, **kwargs)
        except IntegrityError:
            duplicate_feeds = DuplicateFeed.objects.filter(duplicate_feed_id=self.feed_id)
            for duplicate_feed in duplicate_feeds:
                already_subscribed = UserSubscription.objects.filter(user=self.user, feed=duplicate_feed.feed)
                if not already_subscribed:
                    self.feed = duplicate_feed.feed
                    super(UserSubscription, self).save(*args, **kwargs)
                    break
            else:
                if self and self.id:
                    from apps.team.sites import owned_team_site

                    # models.py: a row its owner's team holds a site on is the team's (apps/team/sites.py), so it is
                    # kept as it was stored rather than deleted.
                    stored = UserSubscription.objects.filter(pk=self.id)
                    if stored.filter(owned_team_site(self.user_id)).exists():
                        logging.user(self.user, "~FRKept the team's site %s after a failed save" % self.id)
                    else:
                        self.delete()

    @classmethod
    def subs_for_feeds(cls, user_id, feed_ids=None, read_filter="unread", accounts=None, hidden_unread=False):
        """The active subscriptions to these sites, or to all of the account's sites, that may hold unread stories
        when read_filter is "unread". accounts is the request's apps/team/accounts.py SiteAccounts: for a teammate,
        the team sites among them are the team owner's subscriptions, carrying the owner's User, as a list. Anyone
        else gets the one query this has always made. hidden_unread counts the unread stories training hides as
        unread stories too, for a list that shows them (apps/relevance/order.py), and reads that count with the rest.
        """
        if hidden_unread and read_filter == "unread":
            unread_counts = UNREAD_COUNTS_WITH_HIDDEN
            only = SUBS_FOR_FEEDS_FIELDS + ("unread_count_negative",)
        else:
            unread_counts = UNREAD_COUNTS
            only = SUBS_FOR_FEEDS_FIELDS
        unread = unread_filter(unread_counts)
        if accounts is not None and accounts.through_owner:
            # models.py: the counts a teammate's list asks for are of the subscription that holds their read state
            # of each site, which for a team site in a read receipts or personal folder is their own
            # (apps/team/accounts.py subscriptions).
            return accounts.subscriptions(
                feed_ids=feed_ids,
                only=only,
                unread_counts=unread_counts if read_filter == "unread" else None,
                active=True,
            )
        usersubs = cls.objects
        if hidden_unread:
            if read_filter == "unread":
                usersubs = usersubs.filter(unread)
            usersubs = usersubs.filter(user=user_id, active=True).only(*only)
            return usersubs.filter(feed__in=feed_ids) if feed_ids else usersubs
        if read_filter == "unread":
            usersubs = usersubs.filter(Q(unread_count_neutral__gt=0) | Q(unread_count_positive__gt=0))
        if not feed_ids:
            usersubs = usersubs.filter(user=user_id, active=True).only(
                "user",
                "feed",
                "mark_read_date",
                "is_trained",
                "needs_unread_recalc",
                "auto_mark_read_days",
                "unread_count_neutral",
                "unread_count_positive",
            )
        else:
            usersubs = usersubs.filter(user=user_id, active=True, feed__in=feed_ids).only(
                "user",
                "feed",
                "mark_read_date",
                "is_trained",
                "needs_unread_recalc",
                "auto_mark_read_days",
                "unread_count_neutral",
                "unread_count_positive",
            )

        return usersubs

    @classmethod
    def story_hashes(
        cls,
        user_id,
        feed_ids=None,
        usersubs=None,
        read_filter="unread",
        order="newest",
        include_timestamps=False,
        group_by_feed=False,
        cutoff_date=None,
        date_filter_start=None,
        date_filter_end=None,
        across_all_feeds=True,
        store_stories_key=None,
        offset=0,
        limit=500,
        metrics_source="other",
        recount_folders=None,
        accounts=None,
        hidden_unread=False,
        prepared_keys=None,
        date_copy_key=None,
    ):
        """The story hashes of these subscriptions, read for user_id. Each subscription's read state (RS, zU, uU) is
        that of the account the subscription belongs to: for a teammate, the team owner's on a team site
        (apps/team/accounts.py, which accounts is the request's SiteAccounts for, to find the subscriptions when
        usersubs aren't given, and to tell the team owner's team sites). Such a subscription reads with its own
        account's unread window and folder auto mark read settings whatever cutoff_date says. A date filter trims a
        copy of the unread cache of a site the team reads, never the cache itself, which everyone reading the site
        shares, the owner's own requests included. Temporary keys are user_id's. hidden_unread keeps the sites whose
        unread stories training all hides, for a list that shows them (subs_for_feeds); usersubs given then carry
        unread_count_negative. prepared_keys, a list, gets each site's key as it is prepared for reading (its unread
        cache, a date filtered copy or the site's own stories), and nothing is read, for a caller that reads them its
        own way (apps/relevance/order.py list_candidates). date_copy_key, a function of a feed id, names each date
        filtered copy for such a caller, which reads it in a later step, so no other request's copy takes its place,
        and deletes it."""
        metrics_source = normalize_reader_metrics_source(metrics_source)
        metrics_read_filter = normalize_reader_metrics_read_filter(read_filter)
        story_hashes_start = time.time()
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        pipeline = r.pipeline()
        user = User.objects.get(pk=user_id)
        story_hashes = {} if group_by_feed else []
        is_archive = user.profile.is_archive

        if not feed_ids and not across_all_feeds:
            return story_hashes

        if not usersubs:
            usersubs = cls.subs_for_feeds(
                user_id,
                feed_ids=feed_ids,
                read_filter=read_filter,
                accounts=accounts,
                hidden_unread=hidden_unread,
            )
            if not usersubs:
                usersubs = cls.subs_for_feeds(
                    user_id, feed_ids=feed_ids, read_filter="all", accounts=accounts
                )
            feed_ids = [sub.feed_id for sub in usersubs]
            if not feed_ids:
                return story_hashes
        elif read_filter == "unread":
            usersubs = [
                sub
                for sub in usersubs
                if sub.needs_unread_recalc
                or sub.unread_count_neutral > 0
                or sub.unread_count_positive > 0
                or (hidden_unread and sub.unread_count_negative > 0)
            ]
            feed_ids = [sub.feed_id for sub in usersubs]
            if not feed_ids:
                return story_hashes

        current_time = int(time.time() + 60 * 60 * 24)
        if not cutoff_date:
            cutoff_date = user.profile.unread_cutoff
        feed_counter = 0
        unread_ranked_stories_keys = []

        read_dates = dict()
        needs_unread_recalc = dict()
        unread_cache_state_counts = {
            "cached": 0,
            "dirty": 0,
            "missing": 0,
            "dirty_missing": 0,
        }
        manual_unread_pipeline = r.pipeline()
        manual_unread_feed_oldest_date = dict()
        oldest_manual_unread = None

        # models.py: the account whose read state each site is read with, and whether that account is Premium
        # Archive. Only another account's subscription, a team owner's, makes these differ from user_id's.
        read_user_ids = {us.feed_id: us.user_id for us in usersubs}
        archive_feeds = set()

        # Pre-fetch folder settings and feed-to-folder mapping for auto_mark_read calculation
        folder_settings = None
        feed_folder_mapping = None
        team_root = None
        if is_archive and any(team_window_user(us, user_id) is None for us in usersubs):
            # A recount hands in the folder settings and folders it has read already (apps/reader/folders.py
            # RecountFolders).
            folders = recount_folders or folder_trees.RecountFolders(user)
            folder_settings = folders.settings()
            # Pre-compute feed-to-folder mapping to avoid N+1 queries
            resolved = folders.resolved(folder_settings)
            feed_folder_mapping = resolved.feed_folder_mapping()
            team_root = resolved.team_root

        # usersub_count = len(usersubs)
        for us in usersubs:
            read_user_id = us.user_id
            window_user = team_window_user(us, user_id)
            if window_user is not None:
                # models.py: a team owner's subscription, read with the owner's window, settings and folders, as a
                # teammate's own read state of a team site is (apps/team/read_rows.py).
                window = UnreadWindow.of(window_user)
                read_dates[us.feed_id] = window.read_date(us)
                if window.is_archive:
                    archive_feeds.add(us.feed_id)
            else:
                # Calculate effective cutoff for this feed based on auto_mark_read settings
                effective_cutoff = cutoff_date
                if is_archive:
                    archive_feeds.add(us.feed_id)
                    auto_mark_read_cutoff = us.get_auto_mark_read_cutoff(
                        folder_settings, feed_folder_mapping, user_profile=user.profile, team_root=team_root
                    )
                    if auto_mark_read_cutoff:
                        effective_cutoff = max(auto_mark_read_cutoff, cutoff_date)
                read_dates[us.feed_id] = int(max(us.mark_read_date, effective_cutoff).strftime("%s"))
            if read_filter == "unread":
                needs_unread_recalc[us.feed_id] = us.needs_unread_recalc  # or usersub_count == 1
                user_manual_unread_stories_feed_key = f"uU:{read_user_id}:{us.feed_id}"
                manual_unread_pipeline.exists(user_manual_unread_stories_feed_key)
                user_unread_ranked_stories_key = f"zU:{read_user_id}:{us.feed_id}"
                manual_unread_pipeline.exists(user_unread_ranked_stories_key)
        if read_filter == "unread":
            results = manual_unread_pipeline.execute()
            for i, us in enumerate(usersubs):
                cache_exists = bool(results[i * 2 + 1])
                cache_dirty = bool(us.needs_unread_recalc)
                if results[i * 2]:  # user_manual_unread_stories_feed_key
                    user_manual_unread_stories_feed_key = f"uU:{us.user_id}:{us.feed_id}"
                    oldest_manual_unread = r.zrevrange(
                        user_manual_unread_stories_feed_key, -1, -1, withscores=True
                    )
                    manual_unread_feed_oldest_date[us.feed_id] = int(oldest_manual_unread[0][1])
                if cache_dirty and cache_exists:
                    unread_cache_state_counts["dirty"] += 1
                elif cache_dirty and not cache_exists:
                    unread_cache_state_counts["dirty_missing"] += 1
                elif not cache_exists:
                    unread_cache_state_counts["missing"] += 1
                else:
                    unread_cache_state_counts["cached"] += 1

                if not cache_exists:
                    needs_unread_recalc[us.feed_id] = True

        def trim_to_dates(pipeline, ranked_stories_key):
            """Remove the stories outside the date filter from ranked_stories_key, and return the (min_score,
            max_score) that read all that is left, in the order byscorefunc takes them."""
            # Remove stories outside the date range from temp copy
            if date_filter_start:
                start_score = int(date_filter_start.replace(tzinfo=datetime.timezone.utc).timestamp())
                pipeline.zremrangebyscore(ranked_stories_key, "-inf", start_score - 1)

            if date_filter_end:
                end_score = int(date_filter_end.replace(tzinfo=datetime.timezone.utc).timestamp())
                pipeline.zremrangebyscore(ranked_stories_key, end_score, "+inf")

            # After filtering, retrieve all remaining stories (don't filter by score again)
            if order == "oldest":
                return "-inf", "+inf"
            return "+inf", "-inf"

        for feed_id_group in chunks(feed_ids, 50):
            pipeline = r.pipeline()
            for feed_id in feed_id_group:
                read_user_id = read_user_ids.get(feed_id, user_id)
                stories_key = "F:%s" % feed_id
                sorted_stories_key = "zF:%s" % feed_id
                read_stories_key = "RS:%s:%s" % (read_user_id, feed_id)
                unread_stories_key = "U:%s:%s" % (read_user_id, feed_id)
                unread_ranked_stories_key = "zU:%s:%s" % (read_user_id, feed_id)
                user_manual_unread_stories_feed_key = f"uU:{read_user_id}:{feed_id}"

                max_score = current_time
                if read_filter == "unread":
                    min_score = read_dates[feed_id]
                    # if needs_unread_recalc[feed_id]:
                    #     pipeline.sdiffstore(unread_stories_key, stories_key, read_stories_key)
                    #     # pipeline.expire(unread_stories_key, unread_cutoff_diff.days*24*60*60)
                    #     pipeline.expire(unread_stories_key, 1*60*60) # 1 hour
                else:
                    min_score = 0

                if order == "oldest":
                    byscorefunc = pipeline.zrangebyscore
                else:
                    byscorefunc = pipeline.zrevrangebyscore
                    min_score, max_score = max_score, min_score

                ranked_stories_key = unread_ranked_stories_key
                if read_filter == "unread":
                    if needs_unread_recalc[feed_id]:
                        pipeline.zdiffstore(unread_ranked_stories_key, [sorted_stories_key, read_stories_key])
                        # pipeline.expire(unread_ranked_stories_key, unread_cutoff_diff.days*24*60*60)
                        pipeline.expire(unread_ranked_stories_key, 1 * 60 * 60)  # 1 hours
                    # Always apply score filtering to ensure per-feed auto_mark_read cutoffs are enforced
                    # even when reading from existing cache. This is safe because zremrangebyscore is idempotent.
                    if order == "oldest":
                        pipeline.zremrangebyscore(ranked_stories_key, 0, min_score - 1)
                        pipeline.zremrangebyscore(ranked_stories_key, max_score + 1, 2 * max_score)
                    else:
                        pipeline.zremrangebyscore(ranked_stories_key, 0, max_score - 1)
                        pipeline.zremrangebyscore(ranked_stories_key, min_score + 1, 2 * min_score)
                else:
                    ranked_stories_key = sorted_stories_key

                # If there's a date filter, we need to filter the stories by date
                date_filtered = bool(date_filter_start or date_filter_end)
                # models.py: whether someone else reads this unread cache too: another account's subscription, a
                # team owner's, or the team owner's own subscription to a team site, which the teammates read
                # through (apps/team/accounts.py). A date filter trims a copy of such a cache, and only once the
                # manual unreads have joined the copy, so none outside the dates comes back with them. A cache
                # nobody else reads is trimmed in place, as it always has been.
                shared_unread = read_filter == "unread" and (
                    read_user_id != user_id or (accounts is not None and accounts.is_team_site(feed_id))
                )
                # models.py: the caller's own date filtered copy of this site (date_copy_key), if it has one.
                own_copy = None
                if date_filtered:
                    logging.debug(f"Applying date filter: {date_filter_start} - {date_filter_end}")
                    # Create temp key for date filtering when using persistent sorted_stories_key
                    # to avoid corrupting the shared feed data for all users.
                    if read_filter != "unread" or shared_unread:
                        own_copy = date_copy_key(feed_id) if date_copy_key else None
                        temp_ranked_stories_key = own_copy or f"zT:{user_id}:{feed_id}"
                        pipeline.zunionstore(temp_ranked_stories_key, [ranked_stories_key])
                        if not own_copy:
                            pipeline.expire(temp_ranked_stories_key, 1 * 60 * 60)  # 1 hour
                        ranked_stories_key = temp_ranked_stories_key
                    if not shared_unread:
                        min_score, max_score = trim_to_dates(pipeline, ranked_stories_key)

                # If archive premium user has manually marked an older story as unread. models.py: the stories are
                # read from ranked_stories_key, the unread cache itself or the date filter's copy of a shared one,
                # so the manual unreads join that.
                if (
                    feed_id in archive_feeds
                    and feed_id in manual_unread_feed_oldest_date
                    and read_filter == "unread"
                ):
                    if order == "oldest":
                        min_score = manual_unread_feed_oldest_date[feed_id]
                    else:
                        max_score = manual_unread_feed_oldest_date[feed_id]

                    pipeline.zunionstore(
                        ranked_stories_key,
                        [ranked_stories_key, user_manual_unread_stories_feed_key],
                        aggregate="MAX",
                    )

                if date_filtered and shared_unread:
                    min_score, max_score = trim_to_dates(pipeline, ranked_stories_key)

                if own_copy:
                    # models.py: the caller's own copy gets its lifetime after its last write, as the union
                    # with the manual unreads stores over it, and a key stored over has none.
                    pipeline.expire(own_copy, 1 * 60 * 60)

                if settings.DEBUG and False:
                    debug_stories = r.zrevrange(unread_ranked_stories_key, 0, -1, withscores=True)
                    print(
                        (
                            " ---> Story hashes (%s/%s - %s/%s) %s stories: %s"
                            % (
                                min_score,
                                datetime.datetime.fromtimestamp(min_score).strftime("%Y-%m-%d %T"),
                                max_score,
                                datetime.datetime.fromtimestamp(max_score).strftime("%Y-%m-%d %T"),
                                len(debug_stories),
                                debug_stories,
                            )
                        )
                    )

                if prepared_keys is not None:
                    prepared_keys.append(ranked_stories_key)
                elif not store_stories_key:
                    byscorefunc(
                        ranked_stories_key,
                        min_score,
                        max_score,
                        withscores=include_timestamps,
                        start=offset,
                        num=limit,
                    )
                unread_ranked_stories_keys.append(ranked_stories_key)

            results = pipeline.execute()

            if not store_stories_key:
                for hashes in results:
                    if not isinstance(hashes, list):
                        continue
                    if group_by_feed:
                        story_hashes[feed_ids[feed_counter]] = hashes
                        feed_counter += 1
                    else:
                        story_hashes.extend(hashes)

        if not store_stories_key:
            story_hashes_duration = time.time() - story_hashes_start
            STORY_HASHES_DURATION.labels(source=metrics_source, read_filter=metrics_read_filter).observe(
                story_hashes_duration
            )
            if read_filter == "unread" and usersubs:
                for state, count in unread_cache_state_counts.items():
                    if count:
                        UNREAD_CACHE_FEED_STATE.labels(source=metrics_source, state=state).inc(count)

                rebuild_count = (
                    unread_cache_state_counts["dirty"]
                    + unread_cache_state_counts["missing"]
                    + unread_cache_state_counts["dirty_missing"]
                )
                if rebuild_count:
                    UNREAD_CACHE_REBUILD_CALLS.labels(source=metrics_source).inc()
                    UNREAD_CACHE_REBUILD_FEEDS_PER_CALL.labels(source=metrics_source).observe(rebuild_count)
                    for reason in ("dirty", "missing", "dirty_missing"):
                        if unread_cache_state_counts[reason]:
                            UNREAD_CACHE_REBUILT_FEEDS.labels(source=metrics_source, reason=reason).inc(
                                unread_cache_state_counts[reason]
                            )

                if rebuild_count >= 25 or story_hashes_duration >= 0.25:
                    logging.info(
                        "reader_story_hashes "
                        f"source={metrics_source} read_filter={metrics_read_filter} "
                        f"feeds={len(feed_ids or [])} rebuild={rebuild_count} "
                        f"cached={unread_cache_state_counts['cached']} "
                        f"dirty={unread_cache_state_counts['dirty']} "
                        f"missing={unread_cache_state_counts['missing']} "
                        f"dirty_missing={unread_cache_state_counts['dirty_missing']} "
                        f"duration_ms={int(story_hashes_duration * 1000)}"
                    )
            return story_hashes

        chunk_count = 0
        chunk_size = 100  # Keep chunks small to reduce Redis blocking time per ZUNIONSTORE
        if len(unread_ranked_stories_keys) < chunk_size:
            r.zunionstore(store_stories_key, unread_ranked_stories_keys)
        else:
            pipeline = r.pipeline()
            for unread_ranked_stories_keys_group in chunks(unread_ranked_stories_keys, chunk_size):
                pipeline.zunionstore(
                    f"{store_stories_key}-chunk{chunk_count}",
                    unread_ranked_stories_keys_group,
                    aggregate="MAX",
                )
                chunk_count += 1
            pipeline.execute()
            r.zunionstore(
                store_stories_key,
                [f"{store_stories_key}-chunk{i}" for i in range(chunk_count)],
                aggregate="MAX",
            )
            pipeline = r.pipeline()
            for i in range(chunk_count):
                pipeline.delete(f"{store_stories_key}-chunk{i}")
            pipeline.execute()

    def get_stories(
        self,
        offset=0,
        limit=6,
        order="newest",
        read_filter="all",
        cutoff_date=None,
        date_filter_start=None,
        date_filter_end=None,
        metrics_source="other",
        accounts=None,
    ):
        """A page of this subscription's stories. accounts is the request's apps/team/accounts.py SiteAccounts, whose
        person may be reading another account's subscription, a team owner's: the site's unread cache stays that
        account's, and the page cache is the reader's own, so two teammates paging one site never share one.
        """
        metrics_source = normalize_reader_metrics_source(metrics_source)
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        reader_id = accounts.user_id if accounts is not None else self.user_id
        unread_ranked_stories_key = "zU:%s:%s" % (self.user_id, self.feed_id)
        unread_page_cache_key = "zUP:%s:%s" % (reader_id, self.feed_id)
        # models.py: whether the team reads this site's unread cache too, another account's subscription or the team
        # owner's own to a team site (apps/team/accounts.py). A date filter then trims only a copy of it
        # (story_hashes), so a later page is read through story_hashes again rather than from the cache itself.
        shared_unread = reader_id != self.user_id or (
            accounts is not None and accounts.is_team_site(self.feed_id)
        )
        dated_copy = shared_unread and bool(date_filter_start or date_filter_end)

        def story_hashes_of_site(**kwargs):
            if not shared_unread:
                return UserSubscription.story_hashes(self.user.pk, feed_ids=[self.feed.pk], **kwargs)
            # models.py: read for the reader, through whom story_hashes finds this account's subscription and reads
            # it with this account's window, and knows the team reads it.
            return UserSubscription.story_hashes(
                reader_id, feed_ids=[self.feed.pk], accounts=accounts, **kwargs
            )

        def story_hash_cache_member(story_hash):
            if isinstance(story_hash, bytes):
                return story_hash.decode("utf-8")
            return story_hash

        def split_story_hash_scores(story_hashes):
            hashes = []
            scores = {}
            for story_hash in story_hashes:
                if isinstance(story_hash, (list, tuple)) and len(story_hash) == 2:
                    story_hash, score = story_hash
                    scores[story_hash_cache_member(story_hash)] = score
                hashes.append(story_hash)
            return hashes, scores

        def cache_story_hash_scores(story_hashes, known_scores=None):
            if not story_hashes:
                return

            known_scores = known_scores or {}
            missing_story_hashes = [
                story_hash
                for story_hash in story_hashes
                if story_hash_cache_member(story_hash) not in known_scores
            ]
            scores = []
            if missing_story_hashes:
                pipeline = r.pipeline()
                for story_hash in missing_story_hashes:
                    pipeline.zscore(unread_ranked_stories_key, story_hash)
                scores = pipeline.execute()

            cache_scores = {}
            for story_hash in story_hashes:
                score = known_scores.get(story_hash_cache_member(story_hash))
                if score is not None:
                    cache_scores[story_hash] = score
            for story_hash, score in zip(missing_story_hashes, scores):
                if score is not None:
                    cache_scores[story_hash] = score

            if cache_scores:
                r.zadd(unread_page_cache_key, cache_scores)
                r.expire(unread_page_cache_key, 1 * 60 * 60)

        if read_filter == "unread" and offset and r.exists(unread_page_cache_key):
            page_end = offset + limit
            cached_count = r.zcard(unread_page_cache_key)

            if cached_count < page_end:
                cached_hashes = {story_hash_cache_member(h) for h in r.zrange(unread_page_cache_key, 0, -1)}
                needed_count = page_end - cached_count
                candidate_limit = page_end
                candidate_hashes = []
                candidate_scores = {}
                byscorefunc = r.zrevrange
                if order == "oldest":
                    byscorefunc = r.zrange
                unread_ranked_exists = not dated_copy and r.exists(unread_ranked_stories_key)
                while len(candidate_hashes) < candidate_limit:
                    if unread_ranked_exists:
                        candidate_rows = byscorefunc(
                            unread_ranked_stories_key,
                            start=0,
                            end=candidate_limit - 1,
                            withscores=True,
                        )
                    else:
                        candidate_rows = story_hashes_of_site(
                            order=order,
                            read_filter=read_filter,
                            offset=0,
                            limit=candidate_limit,
                            include_timestamps=True,
                            cutoff_date=cutoff_date,
                            date_filter_start=date_filter_start,
                            date_filter_end=date_filter_end,
                            metrics_source=metrics_source,
                        )
                    candidate_hashes, candidate_scores = split_story_hash_scores(candidate_rows)
                    if len(candidate_hashes) < candidate_limit or candidate_limit >= max(page_end * 4, 400):
                        break
                    candidate_limit = min(candidate_limit * 2, max(page_end * 4, 400))

                new_hashes = []
                for story_hash in candidate_hashes:
                    if story_hash_cache_member(story_hash) in cached_hashes:
                        continue
                    new_hashes.append(story_hash)
                    if len(new_hashes) >= needed_count:
                        break
                cache_story_hash_scores(new_hashes, candidate_scores)

            if order == "oldest":
                story_hashes = r.zrange(unread_page_cache_key, start=offset, end=offset + limit - 1)
            else:
                story_hashes = r.zrevrange(unread_page_cache_key, start=offset, end=offset + limit - 1)
        elif offset and not dated_copy and r.exists(unread_ranked_stories_key):
            fast_path_dirty = "dirty" if self.needs_unread_recalc else "clean"
            UNREAD_CACHE_FAST_PATH.labels(source=metrics_source, dirty=fast_path_dirty).inc()
            if self.needs_unread_recalc:
                logging.info(
                    "reader_unread_fast_path_dirty "
                    f"source={metrics_source} feed_id={self.feed_id} "
                    f"offset={offset} order={order}"
                )
            byscorefunc = r.zrevrange
            if order == "oldest":
                byscorefunc = r.zrange
            story_hashes = byscorefunc(unread_ranked_stories_key, start=offset, end=offset + limit)[:limit]
            if read_filter == "unread":
                cache_rows = byscorefunc(
                    unread_ranked_stories_key,
                    start=0,
                    end=offset + limit - 1,
                    withscores=True,
                )
                cache_hashes, cache_scores = split_story_hash_scores(cache_rows)
                cache_story_hash_scores(cache_hashes, cache_scores)
        else:
            story_hash_rows = story_hashes_of_site(
                order=order,
                read_filter=read_filter,
                offset=offset,
                limit=limit,
                include_timestamps=read_filter == "unread",
                cutoff_date=cutoff_date,
                date_filter_start=date_filter_start,
                date_filter_end=date_filter_end,
                metrics_source=metrics_source,
            )
            story_hashes, story_scores = split_story_hash_scores(story_hash_rows)
            if read_filter == "unread":
                if offset == 0:
                    r.delete(unread_page_cache_key)
                cache_story_hash_scores(story_hashes, story_scores)

        story_date_order = "%sstory_date" % ("" if order == "oldest" else "-")
        mstories = MStory.objects(story_hash__in=story_hashes).order_by(story_date_order)
        stories = Feed.format_stories(mstories)
        return stories

    @classmethod
    def get_river_cache_keys(cls, user_id, feed_ids, cache_prefix=""):
        """Generate consistent cache key names for river stories.

        This helper ensures cache creation and deletion use identical keys.

        Args:
            user_id: User ID
            feed_ids: List of feed IDs (must be validated/filtered)
            cache_prefix: Optional prefix for cache keys (e.g., "dashboard:")

        Returns:
            Tuple of (ranked_stories_key, unread_ranked_stories_key)
        """
        feeds_string = ",".join(str(f) for f in sorted(feed_ids))
        feeds_digest = hashlib.sha1(feeds_string.encode("utf-8")).hexdigest()
        feeds_key = f"{len(feed_ids)}:{feeds_digest}"
        ranked_stories_key = "%szU:%s:feeds:%s" % (cache_prefix, user_id, feeds_key)
        unread_ranked_stories_key = "%szhU:%s:feeds:%s" % (cache_prefix, user_id, feeds_key)
        return ranked_stories_key, unread_ranked_stories_key

    @classmethod
    def unread_story_hashes_for_story_hashes(
        cls, user_id, story_hashes, usersubs=None, cutoff_date=None, accounts=None
    ):
        """
        Return the subset of provided story hashes that are currently unread.

        This is used by all-story river pages, where read status is needed only
        for the returned page. Avoid building a full unread companion river.

        models.py: each story is read in the read state of the account its site's subscription belongs to, a team
        owner's for a teammate's team site, with that account's unread window (story_hashes). accounts is the
        request's apps/team/accounts.py SiteAccounts, to find the subscriptions when usersubs aren't given.
        """
        if not story_hashes:
            return []

        story_hash_feed_ids = []
        feed_ids = set()
        for story_hash in story_hashes:
            if isinstance(story_hash, bytes):
                story_hash = story_hash.decode()
            if not story_hash:
                continue
            feed_id, _ = MStory.split_story_hash(story_hash)
            if feed_id is None:
                continue
            feed_id = int(feed_id)
            story_hash_feed_ids.append((story_hash, feed_id))
            feed_ids.add(feed_id)

        if not story_hash_feed_ids:
            return []

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        user = User.objects.get(pk=user_id)
        if not cutoff_date:
            cutoff_date = user.profile.unread_cutoff
        if not usersubs:
            usersubs = cls.subs_for_feeds(user_id, feed_ids=feed_ids, read_filter="all", accounts=accounts)

        usersubs_by_feed = {sub.feed_id: sub for sub in usersubs if sub.feed_id in feed_ids}
        folder_settings = None
        feed_folder_mapping = None
        team_root = None
        if user.profile.is_archive and any(
            team_window_user(us, user_id) is None for us in usersubs_by_feed.values()
        ):
            folder_settings = {}
            for setting in MFolderAutoMarkRead.get_folder_settings_for_user(user_id):
                folder_settings[setting.folder_title] = setting.auto_mark_read_days
            resolved = folder_trees.resolve_folders(user, folder_paths=folder_settings)
            feed_folder_mapping = resolved.feed_folder_mapping()
            team_root = resolved.team_root

        read_dates = {}
        for feed_id, us in usersubs_by_feed.items():
            window_user = team_window_user(us, user_id)
            if window_user is not None:
                # models.py: a team owner's subscription, read with the owner's window, settings and folders, as a
                # teammate's own read state of a team site is (apps/team/read_rows.py).
                read_dates[feed_id] = UnreadWindow.of(window_user).read_date(us)
                continue
            effective_cutoff = cutoff_date
            if user.profile.is_archive:
                auto_mark_read_cutoff = us.get_auto_mark_read_cutoff(
                    folder_settings, feed_folder_mapping, user_profile=user.profile, team_root=team_root
                )
                if auto_mark_read_cutoff:
                    effective_cutoff = max(auto_mark_read_cutoff, cutoff_date)
            read_dates[feed_id] = int(max(us.mark_read_date, effective_cutoff).strftime("%s"))

        pipeline = r.pipeline()
        for story_hash, feed_id in story_hash_feed_ids:
            read_user_id = usersubs_by_feed[feed_id].user_id if feed_id in usersubs_by_feed else user_id
            pipeline.sismember(f"RS:{read_user_id}", story_hash)
            pipeline.sismember(f"RS:{read_user_id}:{feed_id}", story_hash)
            pipeline.zscore(f"uU:{read_user_id}:{feed_id}", story_hash)
            pipeline.zscore(f"zF:{feed_id}", story_hash)
        results = pipeline.execute()

        unread_story_hashes = []
        for i, (story_hash, feed_id) in enumerate(story_hash_feed_ids):
            read_in_global = results[i * 4]
            read_in_feed = results[i * 4 + 1]
            manual_unread_score = results[i * 4 + 2]
            story_score = results[i * 4 + 3]

            if manual_unread_score is not None:
                unread_story_hashes.append(story_hash)
                continue
            if read_in_global or read_in_feed:
                continue
            if story_score is None or feed_id not in read_dates:
                continue
            if story_score >= read_dates[feed_id]:
                unread_story_hashes.append(story_hash)

        return unread_story_hashes

    @classmethod
    def feed_stories(
        cls,
        user_id,
        feed_ids=None,
        offset=0,
        limit=6,
        order="newest",
        read_filter="all",
        usersubs=None,
        cutoff_date=None,
        all_feed_ids=None,
        cache_prefix="",
        date_filter_start=None,
        date_filter_end=None,
        use_lazy_merge=False,  # Deprecated: lazy merge is now always used
        metrics_source="other",
        accounts=None,
    ):
        """A page of a river's story hashes and the unread ones among them. Each site's stories are read with the
        account its subscription belongs to (story_hashes), and accounts, the request's apps/team/accounts.py
        SiteAccounts, finds the subscriptions when usersubs aren't given. The merged page caches are user_id's.
        """
        metrics_source = normalize_reader_metrics_source(metrics_source)
        rt = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        across_all_feeds = False

        if order == "oldest":
            range_func = rt.zrange
        else:
            range_func = rt.zrevrange

        if feed_ids is None:
            across_all_feeds = True
            feed_ids = []
        # Keep page caches keyed to the stable requested feed set while merging
        # only the feeds that can currently contribute stories.
        if not all_feed_ids:
            all_feed_ids = [f for f in feed_ids]
        cache_feed_ids = [f for f in all_feed_ids]

        # Use helper method to generate consistent cache keys
        ranked_stories_keys, unread_ranked_stories_keys = cls.get_river_cache_keys(
            user_id, cache_feed_ids, cache_prefix
        )
        stories_cached = rt.exists(ranked_stories_keys)
        if offset and stories_cached:
            story_hashes = range_func(ranked_stories_keys, offset, offset + limit)
            if story_hashes:
                if read_filter == "unread":
                    unread_story_hashes = story_hashes
                else:
                    unread_story_hashes = cls.unread_story_hashes_for_story_hashes(
                        user_id,
                        story_hashes,
                        usersubs=usersubs,
                        cutoff_date=cutoff_date,
                        accounts=accounts,
                    )
                return story_hashes, unread_story_hashes
            # Cache exists but doesn't cover this offset — fall through to
            # extend via lazy merge (don't delete, it has valid earlier pages)
        else:
            rt.delete(ranked_stories_keys)
            rt.delete(unread_ranked_stories_keys)

        def lazy_merge_story_hashes(target_read_filter, target_offset, target_limit, cache_key=None):
            """K-way merge of per-feed story streams using a heap, avoiding ZUNIONSTORE.

            When cache_key is provided, writes merged results to Redis so that
            page 2+ can reuse the cache instead of re-merging from scratch.
            """
            # When extending an existing cache (page 2+), skip already-cached
            # stories instead of using target_offset. This prevents pagination
            # drift when stories marked as read cause zdiffstore to recompute
            # the per-feed unread sets, shifting the merged list and causing
            # the offset to skip stories the user hasn't seen yet.
            extending_cache = False
            if cache_key:
                extending_cache = bool(rt.zcard(cache_key))

            per_feed_chunk = 25
            per_feed_offsets = {feed_id: per_feed_chunk for feed_id in feed_ids}
            per_feed_indices = {feed_id: 0 for feed_id in feed_ids}

            per_feed_batches = cls.story_hashes(
                user_id,
                feed_ids=feed_ids,
                read_filter=target_read_filter,
                order=order,
                include_timestamps=True,
                usersubs=usersubs,
                cutoff_date=cutoff_date,
                across_all_feeds=across_all_feeds,
                store_stories_key=None,
                group_by_feed=True,
                offset=0,
                limit=per_feed_chunk,
                date_filter_start=date_filter_start,
                date_filter_end=date_filter_end,
                metrics_source=metrics_source,
                accounts=accounts,
            )

            per_feed_has_more = {
                feed_id: len(per_feed_batches.get(feed_id, [])) == per_feed_chunk for feed_id in feed_ids
            }
            per_feed_buffers = {feed_id: per_feed_batches.get(feed_id, []) for feed_id in feed_ids}

            heap = []
            score_transform = (lambda score: -score) if order == "newest" else (lambda score: score)

            def push_next_from_feed(feed_id):
                buffer = per_feed_buffers.get(feed_id, [])
                idx = per_feed_indices.get(feed_id, 0)

                # Refill buffer when exhausted and more stories might exist for this feed
                while idx >= len(buffer) and per_feed_has_more.get(feed_id):
                    next_chunk = cls.story_hashes(
                        user_id,
                        feed_ids=[feed_id],
                        read_filter=target_read_filter,
                        order=order,
                        include_timestamps=True,
                        usersubs=usersubs,
                        cutoff_date=cutoff_date,
                        across_all_feeds=across_all_feeds,
                        store_stories_key=None,
                        group_by_feed=True,
                        offset=per_feed_offsets[feed_id],
                        limit=per_feed_chunk,
                        date_filter_start=date_filter_start,
                        date_filter_end=date_filter_end,
                        metrics_source=metrics_source,
                        accounts=accounts,
                    )
                    buffer = next_chunk.get(feed_id, [])
                    per_feed_buffers[feed_id] = buffer
                    per_feed_indices[feed_id] = 0
                    per_feed_offsets[feed_id] += per_feed_chunk
                    per_feed_has_more[feed_id] = len(buffer) == per_feed_chunk
                    idx = per_feed_indices[feed_id]

                if idx < len(buffer):
                    story_hash, score = buffer[idx]
                    per_feed_indices[feed_id] = idx + 1
                    heapq.heappush(heap, (score_transform(score), feed_id, story_hash))

            for feed_id in feed_ids:
                push_next_from_feed(feed_id)

            merged_story_hashes = []
            merged_with_scores = []
            total_seen = 0
            merge_target = target_limit if extending_cache else target_offset + target_limit
            if extending_cache:
                membership_batch_size = max(per_feed_chunk, target_limit * 3)
                while heap and len(merged_story_hashes) < merge_target:
                    candidates = []
                    while heap and len(candidates) < membership_batch_size:
                        transformed_score, feed_id, story_hash = heapq.heappop(heap)
                        original_score = -transformed_score if order == "newest" else transformed_score
                        candidates.append((story_hash, original_score))
                        push_next_from_feed(feed_id)

                    cached_scores = rt.zmscore(cache_key, [story_hash for story_hash, _ in candidates])
                    for (story_hash, original_score), cached_score in zip(candidates, cached_scores):
                        if cached_score is not None:
                            continue
                        if len(merged_story_hashes) < merge_target:
                            merged_story_hashes.append(story_hash)
                        elif target_read_filter == "unread":
                            # A mark in apps/reader/views.py can change what's unread before the
                            # next page. Only All rechecks read status on a cache hit.
                            break
                        merged_with_scores.append((story_hash, original_score))
            else:
                while heap and len(merged_story_hashes) < merge_target:
                    transformed_score, feed_id, story_hash = heapq.heappop(heap)
                    original_score = -transformed_score if order == "newest" else transformed_score
                    if total_seen < target_offset:
                        # Fresh merge (page 1 or expired cache): traditional offset skip,
                        # but still cache skipped stories for future page extensions.
                        if cache_key:
                            merged_with_scores.append((story_hash, original_score))
                        total_seen += 1
                        push_next_from_feed(feed_id)
                        continue
                    merged_story_hashes.append(story_hash)
                    if cache_key:
                        merged_with_scores.append((story_hash, original_score))
                    total_seen += 1
                    push_next_from_feed(feed_id)

            # Cache merged results in Redis so page 2+ can reuse them.
            # Use ZADD without DELETE so pagination extends the cache
            # incrementally (page 1 caches 12, page 2 adds 12 more, etc.)
            if cache_key and merged_with_scores:
                pipe = rt.pipeline()
                pipe.zadd(cache_key, {h: s for h, s in merged_with_scores})
                pipe.expire(cache_key, 60 * 60)
                pipe.execute()

            return merged_story_hashes

        # Always use lazy merge (k-way heap) instead of ZUNIONSTORE to avoid
        # blocking Redis. Works for any feed count — overhead is negligible for
        # small feed lists and eliminates slowlog entries for large ones.
        story_hashes = lazy_merge_story_hashes(
            read_filter,
            offset,
            limit,
            cache_key=ranked_stories_keys,
        )

        if read_filter == "unread":
            unread_feed_story_hashes = story_hashes
            # Copy ranked key to unread key (small ZUNIONSTORE on cached results only)
            pipe = rt.pipeline()
            pipe.delete(unread_ranked_stories_keys)
            pipe.zunionstore(unread_ranked_stories_keys, [ranked_stories_keys])
            pipe.expire(unread_ranked_stories_keys, 60 * 60)
            pipe.execute()
        else:
            unread_feed_story_hashes = cls.unread_story_hashes_for_story_hashes(
                user_id,
                story_hashes,
                usersubs=usersubs,
                cutoff_date=cutoff_date,
                accounts=accounts,
            )

        rt.expire(ranked_stories_keys, 60 * 60)
        rt.expire(unread_ranked_stories_keys, 60 * 60)

        return story_hashes, unread_feed_story_hashes

    def oldest_manual_unread_story_date(self, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        user_manual_unread_stories_feed_key = f"uU:{self.user_id}:{self.feed_id}"
        oldest_manual_unread = r.zrevrange(user_manual_unread_stories_feed_key, -1, -1, withscores=True)

        return oldest_manual_unread

    @classmethod
    def truncate_river(cls, user_id, feed_ids, read_filter, cache_prefix=""):
        rt = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        # Use helper method to generate consistent cache keys
        ranked_stories_keys, unread_ranked_stories_keys = cls.get_river_cache_keys(
            user_id, feed_ids, cache_prefix
        )
        stories_cached = rt.exists(ranked_stories_keys)
        unreads_cached = rt.exists(unread_ranked_stories_keys)
        truncated = 0
        if stories_cached:
            truncated += rt.zcard(ranked_stories_keys)
            rt.delete(ranked_stories_keys)
        # else:
        #     logging.debug(" ***> ~FRNo stories cached, can't truncate: %s / %s" % (User.objects.get(pk=user_id), feed_ids))

        if unreads_cached:
            truncated += rt.zcard(unread_ranked_stories_keys)
            rt.delete(unread_ranked_stories_keys)
        # else:
        #     logging.debug(" ***> ~FRNo unread stories cached, can't truncate: %s / %s" % (User.objects.get(pk=user_id), feed_ids))

        return truncated

    @classmethod
    def add_subscription(
        cls,
        user,
        feed_address,
        folder=None,
        bookmarklet=False,
        auto_active=True,
        skip_fetch=False,
        credentials=None,
    ):
        feed = None
        us = None

        try:
            feed_address, credentials = feed_auth.subscription_input(feed_address, credentials)
        except FeedAuthenticationRequired:
            return cls.FEED_AUTH_REQUIRED, gettext("Check the feed URL and login details."), None

        if credentials and not feed_auth.allowed(user):
            return (
                cls.FEED_AUTH_REQUIRED,
                gettext("Feed login requires Premium Archive or Premium Pro."),
                None,
            )

        logging.user(
            user,
            "~FRAdding URL: ~SB%s (in %s) %s"
            % (
                "private feed" if credentials else feed_address,
                folder,
                "~FCAUTO-ADD" if not auto_active else "",
            ),
        )

        from utils.twitter_fetcher import is_x_user_address, mark_x_feed_enabled, x_url_access_error

        x_error = x_url_access_error(user, feed_address)
        if x_error:
            return -1, x_error, None

        try:
            if credentials:
                us, subscription_created = feed_auth.subscribe(user, feed_address, credentials, auto_active)
                feed = us.feed
            else:
                feed = Feed.get_feed_from_url(feed_address, user=user)
        except feed_auth.FeedFetchError:
            return (
                cls.FEED_AUTH_REQUIRED,
                gettext("Could not load this feed. Check the URL and try again."),
                None,
            )
        except FeedAuthenticationRequired:
            if credentials:
                message = gettext("Check the feed URL and login details.")
            elif not feed_auth.feed_url(feed_address):
                message = gettext("Feed login requires an HTTPS URL.")
            elif not feed_auth.allowed(user):
                message = gettext("Feed login requires Premium Archive or Premium Pro.")
            else:
                message = gettext("Enter your login details for this feed.")
            return cls.FEED_AUTH_REQUIRED, message, None

        if not feed:
            code = -1
            if bookmarklet:
                message = "This site does not have an RSS feed. Nothing is linked to from this page."
            else:
                message = "This address does not point to an RSS feed or a website with an RSS feed."
        else:
            from apps.team.sites import TeamSites

            allow_skip_resync = False
            if user.profile.is_archive and feed.active_premium_subscribers != 0:
                # Skip resync if there are already active archive subscribers
                allow_skip_resync = True

            is_x_feed = is_x_user_address(feed.feed_address)
            will_activate = bool(auto_active or user.profile.is_premium)
            with transaction.atomic():
                # models.py: a teammate's new site counts against their team's shared site limit, checked and
                # made active with the team row locked (apps/team/sites.py).
                team_sites = will_activate and TeamSites.lock_for(user)
                if team_sites:
                    without_ids = (us.pk,) if us and subscription_created else ()
                    if not team_sites.room_for([feed.pk], without_ids=without_ids).admits(feed.pk):
                        if us and subscription_created:
                            us.delete()
                        return -1, team_sites.refusal_message(), None
                if is_x_feed:
                    # Serialize the final X quota check and activation on the user row lock
                    # (same lock as apps/reader/subscription_batch.py) while keeping outbound
                    # feed discovery above outside the transaction. apps/reader/models.py
                    User.objects.select_for_update().get(pk=user.pk)
                    if will_activate:
                        locked_error = x_url_access_error(user, feed.feed_address, refresh_profile=True)
                        if locked_error:
                            return -1, locked_error, None
                    us, subscription_created = cls.objects.get_or_create(
                        feed=feed,
                        user=user,
                        defaults={
                            "needs_unread_recalc": True,
                            "active": will_activate,
                        },
                    )
                    was_active = us.active
                    if will_activate and not us.active:
                        us.active = True
                        us.save()
                elif not us:
                    us, subscription_created = cls.objects.get_or_create(
                        feed=feed,
                        user=user,
                        defaults={
                            "needs_unread_recalc": True,
                            "active": auto_active,
                        },
                    )
                    was_active = us.active
                    if will_activate and not us.active:
                        us.active = True
                        us.save()
                else:
                    was_active = us.active
                    if will_activate and not us.active:
                        us.active = True
                        us.save()
                # models.py: filed in the transaction that holds the team row lock, so a manager taking a team site
                # out of the team's last folder that holds it (apps/team/sites.py end_unplaced_sites) either sees
                # it filed here and keeps the subscription, or ends it first and this makes it again.
                user_sub_folders_object, created = UserSubscriptionFolders.objects.get_or_create(
                    user=user, defaults={"folders": "[]"}
                )
                if created:
                    user_sub_folders = []
                else:
                    user_sub_folders = json.decode(user_sub_folders_object.folders)
                # models.py: a folder named by its title is one of the person's own, never their team's
                # (apps/reader/folders.py).
                folder = folder_trees.own_folder_leaf(user, user_sub_folders, folder)
                user_sub_folders = add_object_to_folder(feed.pk, folder, user_sub_folders)
                user_sub_folders_object.folders = json.encode(user_sub_folders)
                user_sub_folders_object.save()
            code = 1
            message = ""

        if us:
            if is_x_feed and us.active and (subscription_created or not was_active):
                mark_x_feed_enabled(feed.pk)

            now_utc = datetime.datetime.utcnow()
            needs_refresh = feed.last_update < now_utc - datetime.timedelta(days=1)
            if (
                is_x_feed
                and feed.has_feed_exception
                and feed.last_update < now_utc - datetime.timedelta(minutes=5)
            ):
                needs_refresh = True
            if not skip_fetch and needs_refresh:
                if is_x_feed:
                    feed = feed.update(
                        verbose=True,
                        requesting_user_id=user.pk,
                        reader_requested=True,
                    )
                else:
                    feed = feed.update(verbose=True)

            from apps.social.models import MActivity

            if not credentials:
                MActivity.new_feed_subscription(user_id=user.pk, feed_id=feed.pk, feed_title=feed.title)

            if subscription_created:
                from apps.static.acquisition import MUserAcquisition
                from apps.statistics.rtrending_subscriptions import RTrendingSubscription

                if not credentials:
                    RTrendingSubscription.add_subscription(feed_id=feed.pk)
                MUserAcquisition.record_activation(user.pk, method="add_feed")

            feed.setup_feed_for_premium_subscribers(allow_skip_resync=allow_skip_resync)
            feed.count_subscribers()

            if feed.archive_count:
                feed.schedule_fetch_archive_feed()

            r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
            r.publish(user.username, "reload:feeds")

        return code, message, us

    @classmethod
    def feeds_with_updated_counts(cls, user, feed_ids=None, check_fetch_status=False, force=False):
        # models.py: apps/team/accounts.py imports this module.
        from apps.team.accounts import site_accounts

        feeds = {}
        silent = not getattr(settings, "TEST_DEBUG", False)

        feed_ids = [
            f for f in feed_ids if f and not any(f.startswith(prefix) for prefix in ["river", "saved"])
        ]
        # Get subscriptions for user. A teammate's team sites are their team owner's subscriptions, each counted
        # as the owner, in the owner's unread window and even while the owner is away (apps/team/accounts.py).
        user_subs = site_accounts(user).subscriptions(select_feed=True, active=True, feed_ids=feed_ids)

        for i, sub in enumerate(user_subs):
            profile = user.profile if sub.user_id == user.pk else sub.user.profile
            # Count unreads if subscription is stale.
            if (
                force
                or sub.needs_unread_recalc
                or sub.unread_count_updated < profile.unread_cutoff
                or sub.oldest_unread_story_date < profile.unread_cutoff
            ):
                sub = sub.calculate_feed_scores(silent=silent, force=force or sub.user_id != user.pk)
            if not sub:
                continue  # TODO: Figure out the correct sub and give it a new feed_id

            feed_id = sub.feed_id
            feeds[feed_id] = {
                "ps": sub.unread_count_positive,
                "nt": sub.unread_count_neutral,
                "ng": sub.unread_count_negative,
                "id": feed_id,
            }
            if not sub.feed.fetched_once or check_fetch_status:
                feeds[feed_id]["fetched_once"] = sub.feed.fetched_once
                feeds[feed_id]["not_yet_fetched"] = not sub.feed.fetched_once  # Legacy. Dammit.
            if sub.feed.favicon_fetching:
                feeds[feed_id]["favicon_fetching"] = True
            if sub.feed.has_feed_exception or sub.feed.has_page_exception:
                feeds[feed_id]["has_exception"] = True
                feeds[feed_id]["exception_type"] = "feed" if sub.feed.has_feed_exception else "page"
                feeds[feed_id]["feed_address"] = sub.feed.feed_address
                feeds[feed_id]["exception_code"] = sub.feed.exception_code

        return feeds

    @classmethod
    def queue_new_feeds(cls, user, new_feeds=None):
        if not isinstance(user, User):
            user = User.objects.get(pk=user)

        if not new_feeds:
            new_feeds = cls.objects.filter(user=user, feed__fetched_once=False, active=True).values("feed_id")
            new_feeds = list(set([f["feed_id"] for f in new_feeds]))

        if not new_feeds:
            return

        logging.user(user, "~BB~FW~SBQueueing NewFeeds: ~FC(%s) %s" % (len(new_feeds), new_feeds))
        size = 4
        for t in (new_feeds[pos : pos + size] for pos in range(0, len(new_feeds), size)):
            NewFeeds.apply_async(args=(t,), queue="new_feeds")

    @classmethod
    def refresh_stale_feeds(cls, user, exclude_new=False):
        if not isinstance(user, User):
            user = User.objects.get(pk=user)

        stale_cutoff = datetime.datetime.now() - datetime.timedelta(days=settings.SUBSCRIBER_EXPIRE)

        # TODO: Refactor below using last_update from REDIS_FEED_UPDATE_POOL
        stale_feeds = UserSubscription.objects.filter(
            user=user, active=True, feed__last_update__lte=stale_cutoff
        )
        if exclude_new:
            stale_feeds = stale_feeds.filter(feed__fetched_once=True)
        all_feeds = UserSubscription.objects.filter(user=user, active=True)

        logging.user(
            user, "~FG~BBRefreshing stale feeds: ~SB%s/%s" % (stale_feeds.count(), all_feeds.count())
        )

        for sub in stale_feeds:
            sub.feed.fetched_once = False
            sub.feed.save()

        if stale_feeds:
            stale_feeds = list(set([f.feed_id for f in stale_feeds]))
            cls.queue_new_feeds(user, new_feeds=stale_feeds)

    @classmethod
    def schedule_fetch_archive_feeds_for_user(cls, user_id):
        from apps.profile.tasks import FetchArchiveFeedsForUser

        # One backfill per user at a time. Several payment webhooks for the same upgrade can
        # reach activate_archive together, and on 2026-10-10 four of them each started a
        # backfill of the same 3,910 feeds. Each dispatch renews the claim, so it lasts as long
        # as the backfill keeps going (apps/reader/models.py dispatch_archive_backfill).
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        if not r.set(cls.archive_backfill_claim_key(user_id), 1, nx=True, ex=ARCHIVE_BACKFILL_STATE_SECONDS):
            logging.debug(" ---> ~FCArchive backfill already scheduled for user %s, skipping" % user_id)
            return

        try:
            FetchArchiveFeedsForUser.apply_async(
                kwargs=dict(user_id=user_id),
                queue="search_indexer",
                time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
            )
        except Exception:
            # Nothing was queued, so the next upgrade event for this user can start the backfill.
            cls.release_archive_backfill_claim(user_id)
            raise

    @classmethod
    def archive_backfill_claim_key(cls, user_id):
        return "archive_fetch_scheduled:%s" % user_id

    @classmethod
    def archive_backfill_feeds_key(cls, user_id):
        return "archive_backfill_feeds:%s" % user_id

    @classmethod
    def archive_backfill_state_key(cls, user_id):
        return "archive_backfill_state:%s" % user_id

    @classmethod
    def archive_backfill_pending_key(cls, user_id, backfill_id):
        # Scoped to one backfill run, identified by its start time, so a late walk from an
        # earlier backfill of the same feeds can't end a walk of the current one.
        return "archive_backfill_pending:%s:%r" % (user_id, backfill_id)

    @classmethod
    def archive_backfill_dispatch_lock_key(cls, user_id):
        return "archive_backfill_dispatch:%s" % user_id

    @classmethod
    def archive_backfill_finished_key(cls, user_id, start_time):
        return "archive_backfill_finished:%s:%r" % (user_id, start_time)

    @classmethod
    def release_archive_backfill_claim(cls, user_id):
        """Let a new archive backfill start for this user, after one failed before it began
        (apps/reader/models.py schedule_fetch_archive_feeds_for_user)."""
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        r.delete(cls.archive_backfill_claim_key(user_id))

    @classmethod
    def store_archive_backfill(cls, user_id, feed_ids):
        """Record a user's backfill: the feeds whose walks are still to be queued, and its state.
        The state exists from here until the finish runs, so a dispatch can tell a backfill whose
        feeds have all been queued from one that was abandoned (apps/reader/models.py
        dispatch_archive_backfill)."""
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        feeds_key = cls.archive_backfill_feeds_key(user_id)
        p = r.pipeline()
        p.delete(feeds_key)
        if feed_ids:
            p.rpush(feeds_key, *feed_ids)
            p.expire(feeds_key, ARCHIVE_BACKFILL_STATE_SECONDS)
        p.set(cls.archive_backfill_state_key(user_id), 1, ex=ARCHIVE_BACKFILL_STATE_SECONDS)
        p.execute()

    @classmethod
    def track_archive_backfill_walks(cls, user_id, backfill_id, feed_ids):
        """Note walks of a backfill as queued and not yet ended. Walks are tracked by feed, so a
        walk delivered twice ends once (apps/reader/models.py end_archive_backfill_walks)."""
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        pending_key = cls.archive_backfill_pending_key(user_id, backfill_id)
        p = r.pipeline()
        p.sadd(pending_key, *feed_ids)
        p.expire(pending_key, ARCHIVE_BACKFILL_STATE_SECONDS)
        p.execute()

    @classmethod
    def end_archive_backfill_walks(cls, user_id, backfill_id, feed_ids):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        r.srem(cls.archive_backfill_pending_key(user_id, backfill_id), *feed_ids)

    @classmethod
    def archive_backfill_walks_pending(cls, user_id, backfill_id):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        return r.scard(cls.archive_backfill_pending_key(user_id, backfill_id))

    @classmethod
    def abandon_archive_backfill(cls, user_id, backfill_id):
        """Drop a backfill whose dispatcher gave up, so a later upgrade event can start a new one
        instead of being skipped while the claim lasts (apps/profile/tasks.py DispatchArchiveBackfill)."""
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        r.delete(
            cls.archive_backfill_claim_key(user_id),
            cls.archive_backfill_feeds_key(user_id),
            cls.archive_backfill_state_key(user_id),
            cls.archive_backfill_pending_key(user_id, backfill_id),
        )

    # Should be run as a background task
    @classmethod
    def fetch_archive_feeds_for_user(cls, user_id):
        from apps.profile.tasks import DispatchArchiveBackfill

        try:
            feed_ids, start_time, starting_story_count = cls.build_archive_backfill(user_id)
            cls.store_archive_backfill(user_id, feed_ids)
            DispatchArchiveBackfill.apply_async(
                kwargs=dict(
                    user_id=user_id, start_time=start_time, starting_story_count=starting_story_count
                ),
                queue="search_indexer",
            )
        except Exception:
            # No feed's walk is queued until the dispatcher runs, so free the claim for the next
            # upgrade event without any risk of walking a feed twice.
            cls.release_archive_backfill_claim(user_id)
            raise

    @classmethod
    def build_archive_backfill(cls, user_id):
        """The feeds of a user's archive backfill and its starting point, gathered without
        queuing anything (apps/reader/models.py fetch_archive_feeds_for_user)."""
        start_time = time.time()
        user = User.objects.get(pk=user_id)
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(user.username, "fetch_archive:start")

        subscriptions = UserSubscription.objects.filter(user=user).only("feed")

        feed_ids = []
        starting_story_count = 0
        for sub in subscriptions:
            try:
                feed_ids.append(sub.feed.pk)
            except Feed.DoesNotExist:
                continue
            starting_story_count += MStory.objects(story_feed_id=sub.feed.pk).count()

        logging.user(
            user,
            "~FCFetching archive stories from ~SB%s feeds~SN, %s every %s seconds..."
            % (
                len(feed_ids),
                ARCHIVE_BACKFILL_BATCH_SIZE,
                ARCHIVE_BACKFILL_BATCH_SIZE * ARCHIVE_BACKFILL_STAGGER_SECONDS,
            ),
        )
        return feed_ids, start_time, starting_story_count

    @classmethod
    def dispatch_archive_backfill(cls, user_id, start_time, starting_story_count):
        """Queue the next batch of a user's archive backfill, one feed's walk every
        ARCHIVE_BACKFILL_STAGGER_SECONDS, then queue this dispatch again for when the batch's
        spacing runs out, or the finish once the user's feeds are all queued.

        Queuing every walk up front left countdown tasks waiting in a worker for hours. The
        broker hands out any task unacknowledged past its one hour visibility timeout again,
        so on 2026-10-10 every feed of a 3,910 feed backfill was walked once per hour it had
        waited. Batches keep every countdown here well under that hour.

        A feed comes off the list only after its walk is queued, and by value, so a broker
        error leaves the rest for the retry (apps/profile/tasks.py DispatchArchiveBackfill)
        and a second delivery of the same dispatch can't take off feeds nobody queued. The
        lock keeps two deliveries from dispatching at once."""
        from apps.profile.tasks import (
            DispatchArchiveBackfill,
            FetchArchiveFeedsChunk,
            FinishFetchArchiveFeeds,
        )

        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        feeds_key = cls.archive_backfill_feeds_key(user_id)
        state_key = cls.archive_backfill_state_key(user_id)
        if not r.exists(state_key):
            logging.debug(
                " ---> ~FCNo archive backfill to dispatch for user %s, it ended or expired" % user_id
            )
            return

        dispatch_lock = r.lock(
            cls.archive_backfill_dispatch_lock_key(user_id),
            timeout=ARCHIVE_BACKFILL_BATCH_SIZE * ARCHIVE_BACKFILL_STAGGER_SECONDS,
            blocking=False,
        )
        if not dispatch_lock.acquire():
            logging.debug(" ---> ~FCArchive backfill for user %s is already being dispatched" % user_id)
            return

        try:
            for key in (
                cls.archive_backfill_claim_key(user_id),
                feeds_key,
                state_key,
                cls.archive_backfill_pending_key(user_id, start_time),
            ):
                r.expire(key, ARCHIVE_BACKFILL_STATE_SECONDS)

            batch = [int(feed_id) for feed_id in r.lrange(feeds_key, 0, ARCHIVE_BACKFILL_BATCH_SIZE - 1)]
            for i, feed_id in enumerate(batch):
                # Tracked before it is queued, so a walk that ends at once is already there to end;
                # a failed publish takes it back off.
                cls.track_archive_backfill_walks(user_id, start_time, [feed_id])
                try:
                    FetchArchiveFeedsChunk.apply_async(
                        kwargs=dict(feed_ids=[feed_id], user_id=user_id, backfill_id=start_time),
                        queue="search_indexer",
                        countdown=i * ARCHIVE_BACKFILL_STAGGER_SECONDS,
                        time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED,
                        soft_time_limit=settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED - 30,
                    )
                except Exception:
                    cls.end_archive_backfill_walks(user_id, start_time, [feed_id])
                    raise
                r.lrem(feeds_key, 1, feed_id)

            backfill_kwargs = dict(
                user_id=user_id, start_time=start_time, starting_story_count=starting_story_count
            )
            if r.llen(feeds_key):
                DispatchArchiveBackfill.apply_async(
                    kwargs=backfill_kwargs,
                    queue="search_indexer",
                    countdown=len(batch) * ARCHIVE_BACKFILL_STAGGER_SECONDS,
                )
                return

            # Every feed is queued. The finish first checks once the last walk could have had its
            # full time limit, then waits for any walk still going (archive_backfill_ready_to_finish).
            last_walk_countdown = max(len(batch) - 1, 0) * ARCHIVE_BACKFILL_STAGGER_SECONDS
            FinishFetchArchiveFeeds.apply_async(
                args=(None,),
                kwargs=backfill_kwargs,
                queue="search_indexer",
                countdown=last_walk_countdown + settings.MAX_SECONDS_ARCHIVE_FETCH_SINGLE_FEED
                if batch
                else 0,
                time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
            )
        finally:
            try:
                dispatch_lock.release()
            except LockError:
                # The dispatch outlasted the lock, which has already expired.
                pass

    @classmethod
    def archive_backfill_ready_to_finish(cls, user_id, start_time, starting_story_count, rechecks):
        """Whether a backfill's finish should run now. While walks are still going it queues
        itself to check again, for up to ARCHIVE_BACKFILL_FINISH_MAX_RECHECKS times, since a
        walk killed at its hard time limit never ends its tracking. If the check can't be
        queued it runs now: the finish is acknowledged when it starts, so nothing else would
        ever run it. Only one finish runs per backfill, however many copies of it arrive
        (apps/profile/tasks.py FinishFetchArchiveFeeds)."""
        from apps.profile.tasks import FinishFetchArchiveFeeds

        pending_walks = cls.archive_backfill_walks_pending(user_id, start_time)
        if pending_walks > 0 and rechecks < ARCHIVE_BACKFILL_FINISH_MAX_RECHECKS:
            logging.debug(
                " ---> ~FCArchive backfill for user %s still has %s walks going, checking again in %s seconds"
                % (user_id, pending_walks, ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS)
            )
            try:
                FinishFetchArchiveFeeds.apply_async(
                    args=(None,),
                    kwargs=dict(
                        user_id=user_id,
                        start_time=start_time,
                        starting_story_count=starting_story_count,
                        rechecks=rechecks + 1,
                    ),
                    queue="search_indexer",
                    countdown=ARCHIVE_BACKFILL_FINISH_RECHECK_SECONDS,
                    time_limit=settings.MAX_SECONDS_COMPLETE_ARCHIVE_FETCH,
                )
                return False
            except Exception as e:
                logging.debug(
                    " ---> ~FRCouldn't queue the archive backfill check for user %s, finishing now: %s"
                    % (user_id, e)
                )

        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        if not r.set(
            cls.archive_backfill_finished_key(user_id, start_time),
            1,
            nx=True,
            ex=ARCHIVE_BACKFILL_STATE_SECONDS,
        ):
            logging.debug(" ---> ~FCArchive backfill for user %s already finished" % user_id)
            return False
        # The claim goes too, so a user who downgrades and upgrades again gets a new backfill.
        r.delete(
            cls.archive_backfill_claim_key(user_id),
            cls.archive_backfill_feeds_key(user_id),
            cls.archive_backfill_state_key(user_id),
            cls.archive_backfill_pending_key(user_id, start_time),
        )
        return True

    @classmethod
    def fetch_archive_feeds_chunk(cls, feed_ids, user_id=None, backfill_id=None):
        from apps.rss_feeds.models import Feed

        try:
            r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
            if user_id:
                user = User.objects.get(pk=user_id)
                logging.user(user, "~FCFetching archive stories from %s feeds..." % len(feed_ids))
            else:
                logging.debug("~FCFetching archive stories from %s feeds..." % len(feed_ids))

            for feed_id in feed_ids:
                feed = Feed.get_by_id(feed_id)
                if not feed:
                    continue

                feed.fill_out_archive_stories()

            if user_id:
                r.publish(user.username, "fetch_archive:feeds:%s" % ",".join([str(f) for f in feed_ids]))
        finally:
            if user_id and backfill_id is not None:
                # The backfill's finish waits for this walk (archive_backfill_ready_to_finish).
                cls.end_archive_backfill_walks(user_id, backfill_id, feed_ids)

    @classmethod
    def finish_fetch_archive_feeds(cls, user_id, start_time, starting_story_count):
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        user = User.objects.get(pk=user_id)
        subscriptions = UserSubscription.objects.filter(user=user).only("feed")
        total = subscriptions.count()
        duration = time.time() - start_time

        ending_story_count = 0
        pre_archive_count = 0
        for sub in subscriptions:
            try:
                ending_story_count += MStory.objects(story_feed_id=sub.feed.pk).count()
                pre_archive_count += Feed.get_by_id(sub.feed.pk).number_of_stories_to_store(pre_archive=True)
            except Feed.DoesNotExist:
                continue

        new_story_count = ending_story_count - starting_story_count
        logging.user(
            user,
            f"~FCFinished archive feed fetches for ~SB~FG{subscriptions.count()} feeds~FC~SN: ~FG~SB{new_story_count:,} new~SB~FC, ~FG{ending_story_count:,} total (pre-archive: {pre_archive_count:,} stories)",
        )

        logging.user(
            user,
            "~FCFetched archive stories from ~SB%s feeds~SN in ~FM~SB%s~FC~SN sec."
            % (total, round(duration, 2)),
        )
        r.publish(user.username, "fetch_archive:done")

        # Sync Redis story hashes now that archive fetch is done, staggered to avoid Redis spike.
        # This is needed because sync_redis was skipped during SchedulePremiumSetup to avoid
        # concurrent Redis storms with the archive fetch.
        logging.user(
            user, "~FC~SBSyncing Redis story hashes for ~SB%s feeds~SN after archive fetch..." % total
        )
        for i, sub in enumerate(subscriptions):
            try:
                feed = Feed.get_by_id(sub.feed.pk)
                if feed:
                    feed.sync_redis()
                    if i < total - 1:
                        time.sleep(0.5)
            except Feed.DoesNotExist:
                continue

        return ending_story_count, min(pre_archive_count, starting_story_count)

    @classmethod
    def identify_deleted_feed_users(cls, old_feed_id):
        users = UserSubscriptionFolders.objects.filter(folders__contains=old_feed_id).only("user")
        user_ids = [usf.user_id for usf in users]
        f = open("utils/backups/users.txt", "w")
        f.write("\n".join([str(u) for u in user_ids]))

        return user_ids

    @classmethod
    def recreate_deleted_feed(cls, new_feed_id, old_feed_id=None, skip=0):
        user_ids = sorted([int(u) for u in open("utils/backups/users.txt").read().split("\n") if u])

        count = len(user_ids)

        for i, user_id in enumerate(user_ids):
            if i < skip:
                continue
            if i % 1000 == 0:
                print("\n\n ------------------------------------------------")
                print("\n ---> %s/%s (%s%%)" % (i, count, round(float(i) / count)))
                print("\n ------------------------------------------------\n")
            try:
                user = User.objects.get(pk=user_id)
            except User.DoesNotExist:
                print(" ***> %s has no account" % user_id)
                continue
            us, created = UserSubscription.objects.get_or_create(
                user_id=user_id,
                feed_id=new_feed_id,
                defaults={"needs_unread_recalc": True, "active": True, "is_trained": True},
            )
            if not created:
                print(" ***> %s already subscribed" % user.username)
            try:
                usf = UserSubscriptionFolders.objects.get(user_id=user_id)
                usf.add_missing_feeds()
            except UserSubscriptionFolders.DoesNotExist:
                print(" ***> %s has no USF" % user.username)

            # Move classifiers
            if old_feed_id:
                move_feed_classifiers(user_id, old_feed_id, new_feed_id)

    def trim_read_stories(self, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        read_stories_key = "RS:%s:%s" % (self.user_id, self.feed_id)
        stale_story_hashes = r.sdiff(read_stories_key, "F:%s" % self.feed_id)
        if not stale_story_hashes:
            return

        # apps/reader/models.py: Preserve read state for Timeless Reads essays (which are absent
        # from F:<feed_id> or aged out of the normal feed window) in the durable TLRS:<user_id>
        # set before trimming RS:<user_id>:<feed_id> and RS:<user_id>. Prefilter via the cached
        # Timeless feed-id set so ordinary RSS feeds never incur a MongoDB lookup.
        try:
            from apps.timeless.models import MTimelessStory, persist_timeless_read_hashes

            stale_list = [h.decode("utf-8") if isinstance(h, bytes) else h for h in stale_story_hashes]
            candidate_hashes = MTimelessStory.filter_hashes_in_timeless_feeds(stale_list)
            if candidate_hashes:
                timeless_stale = MTimelessStory.objects(
                    story_feed_id=self.feed_id, story_hash__in=candidate_hashes
                ).distinct("story_hash")
                if timeless_stale:
                    persist_timeless_read_hashes(self.user_id, timeless_stale, r=r)
        except Exception as exc:
            logging.debug(
                f" ***> Timeless read preservation failed during trim_read_stories ({self.feed_id}): {exc}"
            )

        logging.user(
            self.user,
            "~FBTrimming ~FR%s~FB read stories (~SB%s~SN)..." % (len(stale_story_hashes), self.feed_id),
        )
        r.srem(read_stories_key, *stale_story_hashes)
        r.srem("RS:%s" % self.user_id, *stale_story_hashes)

    @classmethod
    def trim_user_read_stories(self, user_id):
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            # The cleanup task can run after the user has been deleted
            logging.debug(" ---> ~FRCan't trim read stories, no user for user_id: ~SB%s" % user_id)
            return

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        subs = UserSubscription.objects.filter(user_id=user_id).only("feed")
        if not subs:
            return

        key = "RS:%s" % user_id
        feeds = set(f.feed_id for f in subs)
        old_rs = r.smembers(key)
        old_count = len(old_rs)
        if not old_count:
            logging.user(user, "~FBTrimming all read stories, ~SBnone found~SN.")
            return

        # Batch the SUNIONSTORE to avoid blocking Redis for 1+ seconds
        # when users have 1000+ feeds. Each batch blocks for ~80ms max.
        feed_keys = ["%s:%s" % (key, f) for f in sorted(feeds)]
        batch_size = 100
        if len(feed_keys) <= batch_size:
            r.sunionstore(key, *feed_keys)
        else:
            temp_key = "%s:trim_temp:%s" % (key, uuid.uuid4().hex)
            for i in range(0, len(feed_keys), batch_size):
                batch = feed_keys[i : i + batch_size]
                if i == 0:
                    r.sunionstore(temp_key, *batch)
                else:
                    r.sunionstore(temp_key, temp_key, *batch)
            if r.exists(temp_key):
                r.rename(temp_key, key)
            else:
                r.delete(key)
        new_count = r.scard(key)

        missing_rs = []
        missing_count = 0
        feed_re = re.compile(r"(\d+):.*?")
        for i, rs in enumerate(old_rs):
            if i and i % 1000 == 0:
                if missing_rs:
                    r.sadd(key, *missing_rs)
                missing_count += len(missing_rs)
                missing_rs = []
            found = feed_re.search(rs)
            if not found:
                print(" ---> Not found: %s" % rs)
                continue
            rs_feed_id = found.groups()[0]
            if int(rs_feed_id) not in feeds:
                missing_rs.append(rs)

        if missing_rs:
            r.sadd(key, *missing_rs)
        missing_count += len(missing_rs)
        new_total = new_count + missing_count
        # apps/reader/models.py: Preserve any subscribed-feed Timeless story hashes dropped from
        # RS:<user_id> during the SUNIONSTORE rebuild in the durable TLRS:<user_id> set.
        if old_count > new_total:
            try:
                from apps.timeless.models import MTimelessStory, persist_timeless_read_hashes

                current_rs = r.smembers(key)
                dropped_list = [
                    h.decode("utf-8") if isinstance(h, bytes) else h for h in (old_rs - current_rs)
                ]
                for start in range(0, len(dropped_list), 500):
                    chunk = dropped_list[start : start + 500]
                    timeless_dropped = MTimelessStory.objects(story_hash__in=chunk).distinct("story_hash")
                    if timeless_dropped:
                        persist_timeless_read_hashes(user_id, timeless_dropped, r=r)
            except Exception as exc:
                logging.debug(
                    f" ***> Timeless read preservation failed during trim_user_read_stories ({user_id}): {exc}"
                )
        logging.user(
            user,
            "~FBTrimming ~FR%s~FB/%s (~SB%s sub'ed ~SN+ ~SB%s unsub'ed~SN saved)"
            % (old_count - new_total, old_count, new_count, missing_count),
        )

    # models.py: the dates a mark as read moves, in the order apps/team/reads.py keeps them to undo.
    READ_DATES = ("mark_read_date", "oldest_unread_story_date", "last_read_date")

    def replace_read_dates(self, still_applies, **values):
        """Write values on this subscription's row only while its READ_DATES are the ones this instance holds. When
        another write changed them first, they are read again, and values are written over the new ones while
        still_applies(self) says the change still applies to them. Returns the READ_DATES the write replaced, or
        None when it wrote nothing, so a bulk change of a team site keeps to undo exactly what it replaced
        (apps/team/reads.py TeamBulkRead)."""
        while still_applies(self):
            held = {read_date: getattr(self, read_date) for read_date in self.READ_DATES}
            if UserSubscription.objects.filter(pk=self.pk, **held).update(**values):
                for field, value in values.items():
                    setattr(self, field, value)
                return [held[read_date] for read_date in self.READ_DATES]
            current = UserSubscription.objects.filter(pk=self.pk).values(*self.READ_DATES).first()
            if current is None:
                return None
            for read_date, value in current.items():
                setattr(self, read_date, value)
        return None

    def mark_feed_read(
        self, cutoff_date=None, force=False, forward_only=False, removed_unreads=None, replaced_dates=None
    ):
        """Mark the site read up to cutoff_date, or to its latest story. It saves only the columns it changes, so a
        rename, a mute or a recount written at the same moment by someone else on the same subscription, a teammate
        on a team site (apps/team/accounts.py), stays. With forward_only, as for a team site, the read date moves only
        forward, from whatever dates the row holds when it is written (replace_read_dates), so another teammate's
        read is never moved back. removed_unreads and replaced_dates, when given, collect the [story_hash, score] of
        each manual unread it clears and the READ_DATES its write replaced (apps/team/reads.py TeamBulkRead, to
        undo)."""
        # Zero badge counts can't always be trusted: they go stale whenever a
        # recount is missed (the webfeed notify bug left thousands of subs with
        # zero badges over weeks of unread stories), and skipping on stale zeros
        # makes an explicit mark-read a silent no-op -- the un-advanced cutoff
        # then resurfaces all those stories as unread at the next recount. User
        # actions (mark_all_as_read, mark_feed_as_read in apps/reader/views.py)
        # pass force=True to advance the cutoff regardless of what the badges
        # claim. Internal recount-driven calls (calculate_feed_scores) keep the
        # skip: they run right after computing a zero, and forcing there would
        # cement a wrong zero from a racing recount by marking everything read.
        if (
            not force
            and self.unread_count_negative == 0
            and self.unread_count_neutral == 0
            and self.unread_count_positive == 0
            and not self.needs_unread_recalc
        ):
            return

        recount = True
        # Use the latest story to get last read time.
        if cutoff_date:
            cutoff_date = cutoff_date + datetime.timedelta(seconds=1)
        else:
            now = datetime.datetime.now()
            latest_story = (
                MStory.objects(story_feed_id=self.feed.pk, story_date__lte=now)
                .order_by("-story_date")
                .only("story_date")
                .limit(1)
            )
            if latest_story and len(latest_story) >= 1:
                cutoff_date = latest_story[0]["story_date"] + datetime.timedelta(seconds=1)
            else:
                cutoff_date = datetime.datetime.utcnow()
                recount = False

        read_dates = ("last_read_date", "mark_read_date", "oldest_unread_story_date")
        if forward_only:
            moves_forward = cutoff_date > self.mark_read_date
        else:
            moves_forward = cutoff_date > self.mark_read_date or cutoff_date > self.oldest_unread_story_date
        if moves_forward and not forward_only:
            self.last_read_date = cutoff_date
            self.mark_read_date = cutoff_date
            self.oldest_unread_story_date = cutoff_date
        elif not moves_forward:
            logging.user(
                self.user,
                "Not marking %s as read: %s > %s/%s"
                % (self, cutoff_date, self.mark_read_date, self.oldest_unread_story_date),
            )

        # Clean up manual unread entries (uU keys) for archive users
        if self.user.profile.is_archive and removed_unreads is not None:
            # models.py: exactly the manual unreads read here are cleared and kept to undo.
            removed_unreads.extend(
                RUserUnreadStory.clear_until(self.user_id, self.feed_id, int(cutoff_date.strftime("%s")))
            )
        elif self.user.profile.is_archive:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            cutoff_ts = int(cutoff_date.strftime("%s"))
            # Get story hashes being removed from per-feed key before clearing
            old_hashes = r.zrangebyscore(f"uU:{self.user_id}:{self.feed_id}", 0, cutoff_ts)
            if old_hashes:
                pipeline = r.pipeline()
                pipeline.zremrangebyscore(f"uU:{self.user_id}:{self.feed_id}", 0, cutoff_ts)
                for h in old_hashes:
                    pipeline.zrem(f"uU:{self.user_id}", h)
                pipeline.execute()

        if not recount:
            self.unread_count_negative = 0
            self.unread_count_positive = 0
            self.unread_count_neutral = 0
            self.unread_count_updated = datetime.datetime.utcnow()
            self.needs_unread_recalc = False
            changed = [
                "unread_count_neutral",
                "unread_count_positive",
                "unread_count_negative",
                "unread_count_updated",
                "needs_unread_recalc",
            ]
        else:
            self.needs_unread_recalc = True
            changed = ["needs_unread_recalc"]

        if forward_only and moves_forward:
            # models.py: the read date moves only while it is still behind the cutoff, so a read that moved it
            # further meanwhile, by another teammate on a team site, is never moved back.
            replaced = self.replace_read_dates(
                lambda sub: sub.mark_read_date < cutoff_date,
                **{read_date: cutoff_date for read_date in read_dates},
            )
            if replaced and replaced_dates is not None:
                replaced_dates.extend(replaced)
        elif moves_forward:
            changed = list(read_dates) + changed

        self.save(update_fields=changed)

        # apps/reader/models.py: Mirror explicit user bulk mark-read actions (force=True from
        # mark_feed_as_read / mark_all_as_read) into durable TLRS; recount-driven calls
        # (calculate_feed_scores with force=False) must never mark older Timeless essays read.
        if force:
            try:
                from apps.timeless.models import persist_timeless_feed_cutoff_read

                persist_timeless_feed_cutoff_read(self.user_id, [self.feed_id], cutoff_date)
            except Exception as exc:
                logging.debug(
                    f" ***> Timeless mark_feed_read sync failed (user={self.user_id}, feed={self.feed_id}): {exc}"
                )

        return True

    def mark_newer_stories_read(self, cutoff_date, accounts=None):
        """Mark read, one by one, the site's unread stories newer than cutoff_date, as mark_story_ids_as_read does for
        the person accounts is for."""
        if (
            self.unread_count_negative == 0
            and self.unread_count_neutral == 0
            and self.unread_count_positive == 0
            and not self.needs_unread_recalc
        ):
            return

        cutoff_date = cutoff_date - datetime.timedelta(seconds=1)
        story_hashes = UserSubscription.story_hashes(
            self.user.pk,
            feed_ids=[self.feed.pk],
            order="newest",
            read_filter="unread",
            cutoff_date=cutoff_date,
        )
        data = self.mark_story_ids_as_read(story_hashes, aggregated=True, accounts=accounts)
        return data

    def mark_story_ids_as_read(self, story_hashes, request=None, aggregated=False, accounts=None):
        """Mark these stories of the site read on this subscription's account. accounts is the SiteAccounts
        (apps/team/accounts.py) of the person marking them, who may be a teammate reading a team site through its
        owner's subscription: the stories go in their own "Read stories" list, everyone who reads the site's read
        state is told, and unless aggregated, a bulk read, the team records that they read them. Through another
        account's subscription only the site's own stories are marked (apps/team/accounts.py site_story_ids).
        Without accounts, the subscription's own account marks them."""
        if accounts:
            story_hashes = accounts.site_story_ids(self.feed_id, story_hashes)
        # models.py: a story marked read one by one that the person hadn't read is their reading, which a team bills a
        # teammate for (apps/team/accounts.py note_reading), recorded before any is marked.
        if accounts and not aggregated:
            accounts.note_reading(
                MStory.ensure_story_hash(story_hash, story_feed_id=self.feed_id)
                for story_hash in story_hashes
            )
        data = dict(code=0, payload=story_hashes)
        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)

        if not request:
            request = self.user
        actor_id = accounts.user_id if accounts else self.user_id
        channels = accounts.read_channels([self.feed_id]) if accounts else [self.user.username]
        # models.py: a team's record of who read each story rides in one pipeline with the read state.
        story_pipeline = None
        if accounts and not aggregated and accounts.records_reads(self.feed_id):
            story_pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline()

        if not self.needs_unread_recalc:
            self.needs_unread_recalc = True
            UserSubscription.objects.filter(pk=self.pk).update(needs_unread_recalc=True)

        if len(story_hashes) > 1:
            logging.user(request, "~FYRead %s stories in feed: %s" % (len(story_hashes), self.feed))
        else:
            logging.user(request, "~FYRead story (%s) in feed: %s" % (story_hashes, self.feed))
            RUserStory.aggregate_mark_read(self.feed_id)

        normalized_hashes = []
        for story_hash in set(story_hashes):
            # logging.user(request, "~FYRead story: %s" % (story_hash))
            ensured_hash = MStory.ensure_story_hash(story_hash, story_feed_id=self.feed_id)
            if ensured_hash:
                normalized_hashes.append(ensured_hash)
            RUserStory.mark_read(
                actor_id,
                self.feed_id,
                story_hash,
                aggregated=aggregated,
                r=story_pipeline,
                read_user_id=self.user_id,
            )
            for channel in channels:
                r.publish(channel, "story:read:%s" % story_hash)

            if self.user.profile.is_archive:
                RUserUnreadStory.mark_read(self.user_id, story_hash)

        if story_pipeline is not None:
            accounts.write_reads(story_pipeline, sorted(set(normalized_hashes)))
            story_pipeline.execute()

        if normalized_hashes:
            RUserStory._persist_timeless_reads(actor_id, normalized_hashes)

        for channel in channels:
            r.publish(channel, "feed:%s" % self.feed_id)

        self.last_read_date = datetime.datetime.now()
        UserSubscription.objects.filter(pk=self.pk).update(last_read_date=self.last_read_date)

        return data

    @classmethod
    def mark_stories_as_unread(cls, user_id, feed_ids, days, accounts=None, team_bulk=None):
        """Mark unread the stories of these sites from the last days days. A site whose read state is the team's
        (apps/team/accounts.py reads_with_team, for the request's accounts or else this account's) is marked unread on
        the team owner's account through team_bulk (apps/team/reads.py TeamBulkRead), which keeps what it changed to
        undo, or through one made and finished here when the caller gives none."""
        cutoff_date = datetime.datetime.utcnow() - datetime.timedelta(days=days)
        now = datetime.datetime.utcnow()
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        user = User.objects.get(pk=user_id)
        unread_cutoff = user.profile.unread_cutoff
        total_stories = 0
        if accounts is None:
            from apps.team.accounts import site_accounts

            accounts = site_accounts(user)
        bulk = team_bulk
        # models.py: a team site whose read state the person keeps on their own starts from the team's before a story
        # of it is marked unread, so starting it later can't read the story again (apps/team/read_rows.py).
        accounts.ensure_read_rows(feed_ids)

        for feed_id in feed_ids:
            if accounts.reads_with_team(feed_id):
                if bulk is None:
                    from apps.team.reads import TeamBulkRead

                    bulk = TeamBulkRead.unread_days(accounts, days)
                total_stories += bulk.mark_days_unread(feed_id, cutoff_date, now)
                continue

            stories = MStory.objects(
                story_feed_id=feed_id,
                story_date__gte=cutoff_date,
                story_date__lte=now,
            ).only("story_hash", "story_date")

            story_list = list(stories)
            if not story_list:
                continue

            expiry = Feed.days_of_story_hashes_for_feed(feed_id) * 24 * 60 * 60
            all_read_key = "RS:%s" % user_id
            feed_read_key = "RS:%s:%s" % (user_id, feed_id)
            timeless_read_key = "TLRS:%s" % user_id
            list_key = "lRS:%s" % user_id

            pipeline = r.pipeline()
            for story in story_list:
                pipeline.srem(all_read_key, story.story_hash)
                pipeline.srem(feed_read_key, story.story_hash)
                pipeline.srem(timeless_read_key, story.story_hash)
                pipeline.lrem(list_key, 1, story.story_hash)
                if user.profile.is_archive and story.story_date < unread_cutoff:
                    RUserUnreadStory.mark_unread(user_id, story.story_hash, story.story_date)
            pipeline.expire(all_read_key, expiry)
            pipeline.expire(feed_read_key, expiry)
            pipeline.execute()

            total_stories += len(story_list)

            try:
                usersub = cls.objects.get(user_id=user_id, feed_id=feed_id)
                if usersub.mark_read_date > cutoff_date:
                    usersub.mark_read_date = cutoff_date
                usersub.needs_unread_recalc = True
                usersub.save()
            except cls.DoesNotExist:
                continue

        if bulk is not None and team_bulk is None:
            bulk.finish()
        ps.publish(user.username, "reload:feeds")
        return total_stories

    def invert_read_stories_after_unread_story(self, story, request=None, accounts=None):
        """Mark one story unread that is older than the site's read date: the read date moves back to it and the
        stories after it are marked read one by one, for the person accounts is for (mark_story_ids_as_read). It
        saves only the columns it changes."""
        data = dict(code=1)
        unread_cutoff = self.user.profile.unread_cutoff
        if self.mark_read_date > unread_cutoff:
            unread_cutoff = self.mark_read_date
        if story.story_date > unread_cutoff:
            return data

        # Check if user is archive and story is outside unread cutoff
        if self.user.profile.is_archive and story.story_date < self.user.profile.unread_cutoff:
            RUserUnreadStory.mark_unread(
                user_id=self.user_id,
                story_hash=story.story_hash,
                story_date=story.story_date,
            )
            data["story_hashes"] = [story.story_hash]
            return data

        # Story is outside the mark as read range, so invert all stories before.
        newer_stories = MStory.objects(
            story_feed_id=story.story_feed_id, story_date__gte=story.story_date, story_date__lte=unread_cutoff
        ).only("story_hash")
        newer_stories = [s.story_hash for s in newer_stories]
        self.mark_read_date = story.story_date - datetime.timedelta(minutes=1)
        self.needs_unread_recalc = True
        self.save(update_fields=["mark_read_date", "needs_unread_recalc"])

        # Mark stories as read only after the mark_read_date has been moved, otherwise
        # these would be ignored.
        data = self.mark_story_ids_as_read(newer_stories, request=request, aggregated=True, accounts=accounts)

        return data

    def get_effective_auto_mark_read_days(
        self,
        folder_settings=None,
        feed_folder_mapping=None,
        user_profile=None,
        recount_folders=None,
        team_root=None,
    ):
        """
        Returns the effective auto_mark_read_days setting following inheritance:
        feed -> folder (walking up nested hierarchy) -> site-wide

        Returns tuple of (days, source) where source is 'feed', 'folder:FolderName', or 'site-wide'

        Args:
            folder_settings: Pre-fetched dict of folder_title -> auto_mark_read_days
            feed_folder_mapping: Pre-fetched dict of feed_id -> list of folder titles
                                 (use apps/reader/folders.py resolve_folders().feed_folder_mapping())
            user_profile: Pre-fetched Profile to avoid N+1 queries on self.user.profile
            recount_folders: The recount's apps/reader/folders.py RecountFolders, which reads the folder settings
                             and folders once for every step of a recount
            team_root: With feed_folder_mapping, the flat path of the team's top level folder among those folders
                       (apps/reader/folders.py ResolvedFolders.team_root), or None when it holds no team folder
        """
        # First check if feed has explicit setting
        if self.auto_mark_read_days is not None:
            if self.auto_mark_read_days == 0:
                return (None, "feed")  # Explicit "never auto-mark"
            return (self.auto_mark_read_days, "feed")

        folders = recount_folders or folder_trees.RecountFolders(self.user_id)
        # Get all folder settings for this user if not provided
        if folder_settings is None:
            folder_settings = folders.settings()

        # Find folders containing this feed, the team's folders included (apps/reader/folders.py)
        if feed_folder_mapping is not None:
            feed_folders = feed_folder_mapping.get(self.feed_id, [])
        else:
            resolved = folders.resolved(folder_settings)
            feed_folders = resolved.find_feed_folders(self.feed_id)
            team_root = resolved.team_root

        # Walk up the folder hierarchy for each folder containing the feed
        for folder_title in feed_folders:
            days, source = self._resolve_folder_auto_mark_read(folder_title, folder_settings, team_root)
            if days is not None or source.startswith("folder:"):
                return (days, source)

        # Fall back to site-wide setting (only for archive users)
        profile = user_profile or self.user.profile
        if profile.is_archive and profile.days_of_unread:
            return (profile.days_of_unread, "site-wide")

        return (None, "default")

    def _resolve_folder_auto_mark_read(self, folder_title, folder_settings, team_root=None):
        """
        Walk up folder hierarchy to find auto_mark_read_days setting.
        Folder titles use " - " as hierarchy separator (e.g., "Parent - Child - Grandchild").
        At each level a setting saved under the folder's full path wins over one saved under
        its own name, which is how the web client saves it, so folders that share an own name
        share that setting. A team folder, team_root or a folder under it, takes only the setting
        the team keeps under its full path (apps/team/accounts.py), never one of the person's own
        saved under an own name, and its walk ends at team_root, whose title may hold " - " too.
        Returns tuple of (days, source).
        """
        if not folder_title:
            return (None, "default")

        # Check this folder's setting
        own_name = folder_title.split(" - ")[-1]
        in_team = bool(team_root) and (
            folder_title == team_root or folder_title.startswith(team_root + " - ")
        )
        for setting_title in (folder_title,) if in_team else (folder_title, own_name):
            if setting_title in folder_settings:
                days = folder_settings[setting_title]
                if days == 0:
                    return (None, f"folder:{setting_title}")  # Explicit "never auto-mark"
                return (days, f"folder:{setting_title}")

        # models.py: the team's top level folder is the last a team folder's walk checks, so a team titled
        # "News - Desk" never takes the setting of a folder of the person's own named "News".
        if in_team and folder_title == team_root:
            return (None, "default")

        # Walk up to parent folder (split on " - ")
        if " - " in folder_title:
            parent_folder = " - ".join(folder_title.split(" - ")[:-1])
            return self._resolve_folder_auto_mark_read(parent_folder, folder_settings, team_root)

        return (None, "default")

    def get_auto_mark_read_cutoff(
        self,
        folder_settings=None,
        feed_folder_mapping=None,
        user_profile=None,
        recount_folders=None,
        team_root=None,
    ):
        """
        Returns the unread cutoff date based on auto_mark_read_days setting.
        Takes into account feed, folder, and site-wide settings.
        Returns None if no aging should be applied.

        Args:
            folder_settings: Pre-fetched dict of folder_title -> auto_mark_read_days
            feed_folder_mapping: Pre-fetched dict of feed_id -> list of folder titles
            user_profile: Pre-fetched Profile to avoid N+1 queries on self.user.profile
            recount_folders: The recount's apps/reader/folders.py RecountFolders
            team_root: As get_effective_auto_mark_read_days takes it
        """
        days, source = self.get_effective_auto_mark_read_days(
            folder_settings,
            feed_folder_mapping,
            user_profile=user_profile,
            recount_folders=recount_folders,
            team_root=team_root,
        )
        if days is None:
            return None
        return datetime.datetime.utcnow() - datetime.timedelta(days=days)

    def held_for_team(self):
        """Whether this is a team owner's subscription to one of their team's sites, which only the team's training
        scores. Nothing is read for an account without Premium Pro, which every team owner holds, and otherwise the
        seat lookup the account's request or recount shares (apps/team/accounts.py site_accounts). A teammate's own
        read state of a team site is scored with the team's training too (apps/team/read_rows.py), and asks nothing.
        """
        if getattr(self, TEAM_ROW_ATTR, None) is not None:
            return True
        if not self.user.profile.is_pro:
            return False
        # models.py: apps/team/accounts.py imports this module.
        from apps.team.accounts import site_accounts

        accounts = site_accounts(self.user)
        return accounts.owner_id == self.user_id and accounts.is_team_site(self.feed_id)

    def calculate_feed_scores(self, silent=False, stories=None, stories_cutoff=None, force=False):
        # now = datetime.datetime.strptime("2009-07-06 22:30:03", "%Y-%m-%d %H:%M:%S")
        now = datetime.datetime.now()
        oldest_unread_story_date = now

        if self.user.profile.last_seen_on < self.user.profile.unread_cutoff and not force:
            if not silent and settings.DEBUG:
                logging.info(" ---> [%s] SKIPPING Computing scores: %s (1 week+)" % (self.user, self.feed))
            return self
        ong = self.unread_count_negative
        ont = self.unread_count_neutral
        ops = self.unread_count_positive
        oousd = self.oldest_unread_story_date
        ucu = self.unread_count_updated
        onur = self.needs_unread_recalc
        oit = self.is_trained
        # Snapshot last_read_date before sampling unread stories below, so the
        # write-back can detect a story marked read mid-recompute and avoid
        # clobbering the recalc flag (see the conditional clear at the end).
        olrd = self.last_read_date

        # if not self.feed.fetched_once:
        #     if not silent:
        #         logging.info(' ---> [%s] NOT Computing scores: %s' % (self.user, self.feed))
        #     self.needs_unread_recalc = False
        #     self.save()
        #     return

        feed_scores = dict(negative=0, neutral=0, positive=0)

        # models.py: a teammate's own read state of a team site is counted with everything else the team's
        # (apps/team/read_rows.py): the team's training, auto mark read settings and unread window, kept on the account
        # holding the team's sites, whose subscription it carries. Any other subscription is counted as its account's.
        team_row = getattr(self, TEAM_ROW_ATTR, None)
        scoring_user = getattr(self, TEAM_USER_ATTR) if team_row is not None else self.user
        scoring_user_id = scoring_user.pk
        scoring_profile = scoring_user.profile

        # models.py: the account's folder settings and folders, read once for every step of the recount below
        # (apps/reader/folders.py RecountFolders), so a team site's recount looks its team up once.
        recount_folders = folder_trees.RecountFolders(scoring_user)

        # Determine the unread cutoff. Per-feed/folder settings take priority over site-wide.
        # Check for per-feed or per-folder auto_mark_read_days setting first
        if team_row is not None:
            auto_mark_cutoff = self.get_auto_mark_read_cutoff(
                user_profile=scoring_profile, recount_folders=recount_folders
            )
        else:
            auto_mark_cutoff = self.get_auto_mark_read_cutoff(recount_folders=recount_folders)
        if auto_mark_cutoff is not None:
            date_delta = auto_mark_cutoff
        else:
            date_delta = scoring_profile.unread_cutoff

        if date_delta < self.mark_read_date:
            date_delta = self.mark_read_date
        else:
            self.mark_read_date = date_delta

        has_scoped = scoring_profile.is_archive and scoring_profile.has_scoped_classifiers
        if self.is_trained or has_scoped:
            if not stories:
                # The fetch-time prefetch is cached as {"stories": [...], "cutoff": dt}.
                # The cutoff records how far back the prefetch reaches (see
                # utils/feed_fetcher.py: it is bounded to DAYS_OF_UNREAD rather than
                # the feed's archive-wide unread_cutoff).
                cached_stories = cache.get("S:v4:%s" % self.feed_id)
                if isinstance(cached_stories, dict):
                    stories = cached_stories.get("stories")
                    stories_cutoff = cached_stories.get("cutoff")

            if stories and stories_cutoff and date_delta < stories_cutoff:
                # This subscriber's unread window reaches further back than the
                # prefetch covers (an archive user with a long days_of_unread and an
                # old mark_read_date). Using the truncated list would undercount, so
                # discard it and fall through to the targeted per-user query below.
                stories = None
                stories_cutoff = None

            unread_story_hashes = self.story_hashes(
                user_id=self.user_id,
                feed_ids=[self.feed_id],
                usersubs=[self],
                read_filter="unread",
                cutoff_date=date_delta,
                metrics_source="score_recalc",
                recount_folders=recount_folders,
            )

            if not stories:
                try:
                    stories_db = MStory.objects(story_hash__in=unread_story_hashes).order_by()
                    stories = Feed.format_stories(stories_db, self.feed_id)
                except pymongo.errors.OperationFailure:
                    try:
                        stories_db = MStory.objects(story_hash__in=unread_story_hashes).order_by()[:100]
                        stories = Feed.format_stories(stories_db, self.feed_id)
                    except pymongo.errors.OperationFailure:
                        stories_db = MStory.objects(story_hash__in=unread_story_hashes).order_by()[:25]
                        stories = Feed.format_stories(stories_db, self.feed_id)

            unread_stories = []
            for story in stories:
                # if story['story_date'] < date_delta:
                #     continue
                if story["story_hash"] in unread_story_hashes:
                    unread_stories.append(story)
                    if story["story_date"] < oldest_unread_story_date:
                        oldest_unread_story_date = story["story_date"]

            # if not silent:
            #     logging.info(' ---> [%s]    Format stories: %s' % (self.user, datetime.datetime.now() - now))

            # Include global/folder-scoped classifiers (feed_id=0) when user has scoped classifiers
            folder_feed_map = None
            feed_ids = [self.feed_id, 0] if has_scoped else [self.feed_id]

            classifier_feeds = list(
                MClassifierFeed.objects(user_id=scoring_user_id, feed_id=self.feed_id, social_user_id=0)
            )
            classifier_authors = list(
                MClassifierAuthor.objects(user_id=scoring_user_id, feed_id__in=feed_ids)
            )
            classifier_titles = list(MClassifierTitle.objects(user_id=scoring_user_id, feed_id__in=feed_ids))
            classifier_tags = list(MClassifierTag.objects(user_id=scoring_user_id, feed_id__in=feed_ids))
            classifier_texts = list(MClassifierText.objects(user_id=scoring_user_id, feed_id__in=feed_ids))
            classifier_urls = list(MClassifierUrl.objects(user_id=scoring_user_id, feed_id__in=feed_ids))

            # Filter folder-scoped classifiers to only include those for folders containing this feed
            if has_scoped:
                folder_feed_map = None
                folder_names = {
                    classifier.folder_name
                    for classifier in classifier_authors
                    + classifier_titles
                    + classifier_tags
                    + classifier_texts
                    + classifier_urls
                    if getattr(classifier, "scope", "feed") == "folder"
                }
                # models.py: a team's site is scored by its own training and its team folders' alone, never by
                # global training or the owner's own folders (apps/analyzer/models.py ClassifierContext). Asked
                # only once a classifier of either kind turns up.
                held_for_team = None

                def _in_folder(classifier):
                    nonlocal folder_feed_map, held_for_team
                    scope = getattr(classifier, "scope", "feed")
                    if scope == "feed":
                        return True
                    if held_for_team is None:
                        held_for_team = self.held_for_team()
                    if scope != "folder":
                        return not held_for_team
                    if folder_feed_map is None:
                        resolved = recount_folders.resolved(folder_names)
                        folder_feed_map = (
                            resolved.team_flatten_folders() if held_for_team else resolved.flatten_folders()
                        )
                    return self.feed_id in folder_feed_map.get(classifier.folder_name, [])

                classifier_authors = [c for c in classifier_authors if _in_folder(c)]
                classifier_titles = [c for c in classifier_titles if _in_folder(c)]
                classifier_tags = [c for c in classifier_tags if _in_folder(c)]
                classifier_texts = [c for c in classifier_texts if _in_folder(c)]
                classifier_urls = [c for c in classifier_urls if _in_folder(c)]

            if (
                not len(classifier_feeds)
                and not len(classifier_authors)
                and not len(classifier_titles)
                and not len(classifier_tags)
                and not len(classifier_texts)
                and not len(classifier_urls)
            ):
                if self.is_trained:
                    logging.user(self.user, "~FB~BMTurning off is_trained, no classifiers")
                    self.is_trained = False

            # if not silent:
            #     logging.info(' ---> [%s]    Classifiers: %s (%s)' % (self.user, datetime.datetime.now() - now, classifier_feeds.count() + classifier_authors.count() + classifier_tags.count() + classifier_titles.count()))

            scores = {
                "feed": apply_classifier_feeds(classifier_feeds, self.feed),
            }

            user_is_pro = scoring_profile.is_pro
            user_is_premium = scoring_profile.is_premium

            for story in unread_stories:
                scores.update(
                    {
                        "author": apply_classifier_authors(
                            classifier_authors, story, folder_feed_ids=folder_feed_map
                        ),
                        "author_regex": (
                            apply_classifier_author_regex(
                                classifier_authors, story, folder_feed_ids=folder_feed_map
                            )
                            if user_is_pro
                            else 0
                        ),
                        "tags": apply_classifier_tags(
                            classifier_tags, story, folder_feed_ids=folder_feed_map
                        ),
                        "title": apply_classifier_titles(
                            classifier_titles, story, folder_feed_ids=folder_feed_map
                        ),
                        "title_regex": (
                            apply_classifier_title_regex(
                                classifier_titles, story, folder_feed_ids=folder_feed_map
                            )
                            if user_is_pro
                            else 0
                        ),
                        "text": apply_classifier_texts(
                            classifier_texts, story, folder_feed_ids=folder_feed_map
                        ),
                        "text_regex": (
                            apply_classifier_text_regex(
                                classifier_texts, story, folder_feed_ids=folder_feed_map
                            )
                            if user_is_pro
                            else 0
                        ),
                        "url": apply_classifier_urls(
                            classifier_urls,
                            story,
                            user_is_premium=user_is_premium,
                            folder_feed_ids=folder_feed_map,
                        ),
                        "url_regex": (
                            apply_classifier_url_regex(
                                classifier_urls, story, folder_feed_ids=folder_feed_map
                            )
                            if user_is_pro
                            else 0
                        ),
                    }
                )

                max_score = max(
                    scores["author"],
                    scores["author_regex"],
                    scores["tags"],
                    scores["title"],
                    scores["title_regex"],
                    scores["text"],
                    scores["text_regex"],
                    scores["url"],
                    scores["url_regex"],
                )
                min_score = min(
                    scores["author"],
                    scores["author_regex"],
                    scores["tags"],
                    scores["title"],
                    scores["title_regex"],
                    scores["text"],
                    scores["text_regex"],
                    scores["url"],
                    scores["url_regex"],
                )
                if min_score <= -2:
                    feed_scores["negative"] += 1  # super downvote
                elif max_score > 0:
                    feed_scores["positive"] += 1
                elif min_score < 0:
                    feed_scores["negative"] += 1
                else:
                    if scores["feed"] > 0:
                        feed_scores["positive"] += 1
                    elif scores["feed"] < 0:
                        feed_scores["negative"] += 1
                    else:
                        feed_scores["neutral"] += 1
        else:
            unread_story_hashes = self.story_hashes(
                user_id=self.user_id,
                feed_ids=[self.feed_id],
                usersubs=[self],
                read_filter="unread",
                include_timestamps=True,
                cutoff_date=date_delta,
                metrics_source="score_recalc",
                recount_folders=recount_folders,
            )

            feed_scores["neutral"] = len(unread_story_hashes)
            if feed_scores["neutral"]:
                oldest_unread_story_date = datetime.datetime.fromtimestamp(unread_story_hashes[-1][1])

        if not silent or settings.DEBUG:
            logging.user(
                self.user,
                "~FBUnread count (~SB%s~SN%s): ~SN(~FC%s~FB/~FC%s~FB/~FC%s~FB) ~SBto~SN (~FC%s~FB/~FC%s~FB/~FC%s~FB)"
                % (
                    self.feed_id,
                    "/~FMtrained~FB" if self.is_trained else "",
                    ong,
                    ont,
                    ops,
                    feed_scores["negative"],
                    feed_scores["neutral"],
                    feed_scores["positive"],
                ),
            )

        self.unread_count_positive = feed_scores["positive"]
        self.unread_count_neutral = feed_scores["neutral"]
        self.unread_count_negative = feed_scores["negative"]
        self.unread_count_updated = datetime.datetime.now()
        self.oldest_unread_story_date = oldest_unread_story_date
        self.needs_unread_recalc = False

        update_fields = []
        if self.unread_count_positive != ops:
            update_fields.append("unread_count_positive")
        if self.unread_count_neutral != ont:
            update_fields.append("unread_count_neutral")
        if self.unread_count_negative != ong:
            update_fields.append("unread_count_negative")
        if self.unread_count_updated != ucu:
            update_fields.append("unread_count_updated")
        if self.oldest_unread_story_date != oousd:
            update_fields.append("oldest_unread_story_date")
        # models.py: a teammate's own read state carries the team's is_trained, which is the team's to change.
        if self.is_trained != oit and team_row is None:
            update_fields.append("is_trained")
        if len(update_fields):
            update_dict = {field: getattr(self, field) for field in update_fields}
            # Write the counts only if no story was marked read while we were
            # recomputing: mark_story_ids_as_read and mark_feed_read both advance
            # last_read_date, and counts computed against the pre-read snapshot
            # would overwrite the mark-read's zeros with stale numbers -- a badge
            # with no unread stories behind it. When the write is rejected, leave
            # the recalc flag set so the next recount runs from fresh state.
            if not UserSubscription.objects.filter(pk=self.pk, last_read_date=olrd).update(**update_dict):
                UserSubscription.objects.filter(pk=self.pk).update(needs_unread_recalc=True)
                self.needs_unread_recalc = True
                return self

        # Clear needs_unread_recalc only if no story was marked read while we were
        # recomputing. mark_story_ids_as_read advances last_read_date (and sets the
        # flag); if it moved since our snapshot, a read raced the count above, which
        # is now stale. Leave the flag set so the next recount produces the correct
        # number instead of clobbering the flag with a stale count (a lost-update
        # race that otherwise leaves a permanently wrong, "clean" unread count).
        if onur and not self.needs_unread_recalc:
            cleared = UserSubscription.objects.filter(pk=self.pk, last_read_date=olrd).update(
                needs_unread_recalc=False
            )
            if not cleared:
                self.needs_unread_recalc = True

        if self.unread_count_positive == 0 and self.unread_count_neutral == 0:
            self.mark_feed_read()

        if not silent:
            logging.user(
                self.user,
                "~FC~SNComputing scores: %s (~SB%s~SN/~SB%s~SN/~SB%s~SN)"
                % (self.feed, feed_scores["negative"], feed_scores["neutral"], feed_scores["positive"]),
            )

        self.trim_read_stories()

        return self

    @staticmethod
    def score_story(scores):
        # models.py: Same order as apps/analyzer/models.py compute_story_score. The AI
        # prompt score is a classifier like any other (+1 focus match, -1 hidden match,
        # 0 when it didn't match), so a manual Hide (-2) beats everything, then the
        # strongest like, then the strongest dislike, then the feed.
        classifier_scores = [
            scores["author"],
            scores.get("author_regex", 0),
            scores["tags"],
            scores["title"],
            scores.get("title_regex", 0),
            scores.get("text", 0),
            scores.get("text_regex", 0),
            scores.get("url", 0),
            scores.get("url_regex", 0),
            scores.get("prompt") or 0,
        ]
        max_score = max(classifier_scores)
        min_score = min(classifier_scores)

        if min_score <= -2:
            return min_score  # super downvote wins; keep -2 so clients can tell it from a -1 dislike

        if max_score > 0:
            return 1
        elif min_score < 0:
            return -1

        return scores["feed"]

    def switch_feed(self, new_feed, old_feed):
        # A reader with no folder row still has a subscription to move. Returning early here
        # left the subscription on the old feed, and merge_feeds then deleted it along with
        # that feed (forum #13830). The folder rewrite below is skipped for them instead.
        user_sub_folders = UserSubscriptionFolders.objects.filter(user=self.user).first()
        if user_sub_folders is None:
            logging.info(
                " ***> %s has no folder row, moving the subscription without a folder rewrite" % self.user
            )

        logging.info("      ===> %s " % self.user)

        # Switch read stories
        RUserStory.switch_feed(user_id=self.user_id, old_feed_id=old_feed.pk, new_feed_id=new_feed.pk)
        RUserUnreadStory.switch_feed(user_id=self.user_id, old_feed_id=old_feed.pk, new_feed_id=new_feed.pk)

        move_feed_classifiers(self.user_id, old_feed.pk, new_feed.pk)

        # Folders first, then the subscription row: if the merge stops between the two, the
        # reader is still found under the old feed on the next run and the rewrite repeats
        # harmlessly; the other order would strand a moved subscription without a sidebar entry.
        if user_sub_folders is not None:
            user_sub_folders.rewrite_feed(new_feed, old_feed)

        # Switch to original feed for the user subscription
        self.feed = new_feed
        self.needs_unread_recalc = True
        try:
            existing_sub = UserSubscription.objects.get(user=self.user, feed=new_feed)
        except UserSubscription.DoesNotExist:
            self.save()
        else:
            # User is subscribed to both feeds - merge metadata before deleting duplicate
            logging.info("      !!!!> %s already subscribed, merging metadata" % self.user)

            # Preserve active status: if either subscription is active, keep it active
            if self.active and not existing_sub.active:
                existing_sub.active = True

            if self.user_title and not existing_sub.user_title:
                existing_sub.user_title = self.user_title

            # Sum feed_opens to preserve engagement history
            existing_sub.feed_opens += self.feed_opens

            # Use the more recent read dates
            if self.last_read_date and (
                not existing_sub.last_read_date or self.last_read_date > existing_sub.last_read_date
            ):
                existing_sub.last_read_date = self.last_read_date
            if self.mark_read_date and (
                not existing_sub.mark_read_date or self.mark_read_date > existing_sub.mark_read_date
            ):
                existing_sub.mark_read_date = self.mark_read_date

            # Preserve training status
            if self.is_trained:
                existing_sub.is_trained = True

            existing_sub.needs_unread_recalc = True
            existing_sub.save()
            self.delete()

    @classmethod
    def collect_orphan_feeds(cls, user):
        from apps.team.sites import owned_team_site

        us = cls.objects.filter(user=user).annotate(team_site=owned_team_site(user.pk))
        try:
            usf = UserSubscriptionFolders.objects.get(user=user)
        except UserSubscriptionFolders.DoesNotExist:
            return
        us_feed_ids = set([sub.feed_id for sub in us])
        # models.py: the sites of a team this person owns are held here for the team and placed in none of their
        # folders on purpose (apps/team/sites.py), so they are no orphans.
        team_site_ids = set([sub.feed_id for sub in us if sub.team_site])
        folders = json.decode(usf.folders)

        def collect_ids(folders, found_ids):
            for item in folders:
                # print ' --> %s' % item
                if isinstance(item, int):
                    # print ' --> Adding feed: %s' % item
                    found_ids.add(item)
                elif isinstance(item, dict):
                    # print ' --> Descending folder dict: %s' % item.values()
                    found_ids.update(collect_ids(list(item.values()), found_ids))
                elif isinstance(item, list):
                    # print ' --> Descending folder list: %s' % len(item)
                    found_ids.update(collect_ids(item, found_ids))
            # print ' --> Returning: %s' % found_ids
            return found_ids

        found_ids = collect_ids(folders, set())
        diff = len(us_feed_ids) - len(found_ids)
        orphan_ids = us_feed_ids - found_ids - team_site_ids
        if diff > 0 and orphan_ids:
            logging.info(
                " ---> Collecting orphans on %s. %s feeds with %s orphans"
                % (user.username, len(us_feed_ids), len(orphan_ids))
            )
            folders.extend(list(orphan_ids))
            usf.folders = json.encode(folders)
            usf.save()

    @classmethod
    def all_subs_needs_unread_recalc(cls, user_id):
        subs = cls.objects.filter(user=user_id)
        total = len(subs)
        needed_recalc = 0
        for sub in subs:
            if not sub.needs_unread_recalc:
                sub.needs_unread_recalc = True
                sub.save()
                needed_recalc += 1

        logging.debug(f" ---> Relcaculated {needed_recalc} of {total} subscriptions for user_id: {user_id}")

    @classmethod
    def verify_feeds_scheduled(cls, user_id):
        r = redis.Redis(connection_pool=settings.REDIS_FEED_UPDATE_POOL)
        user = User.objects.get(pk=user_id)
        # Only active subscriptions belong in the fetch scheduler: inactive/muted feeds
        # intentionally stay out of scheduled_updates and would otherwise loop on every
        # CleanupUser run, draining RedListen and fetcher quotas. apps/reader/models.py
        feed_ids = list(cls.objects.filter(user=user, active=True).values_list("feed_id", flat=True))
        if not feed_ids:
            return

        p = r.pipeline()
        for feed_id in feed_ids:
            p.zscore("scheduled_updates", feed_id)
            p.zscore("error_feeds", feed_id)
            p.zscore("tasked_feeds", feed_id)
            p.sismember("queued_feeds", feed_id)
        results = p.execute()

        safety_net = []
        for f, feed_id in enumerate(feed_ids):
            scheduled_updates = results[f * 4]
            error_feeds = results[f * 4 + 1]
            tasked_feeds = results[f * 4 + 2]
            queued_feeds = results[f * 4 + 3]
            if not scheduled_updates and not queued_feeds and not tasked_feeds and not error_feeds:
                safety_net.append(feed_id)

        if not safety_net:
            return

        logging.user(user, "~FBFound ~FR%s unscheduled feeds~FB, scheduling..." % len(safety_net))
        now = datetime.datetime.utcnow()
        for feed_id in safety_net:
            feed = Feed.get_by_id(feed_id)
            if not feed:
                continue
            if feed.active_subscribers <= 0:
                feed.count_subscribers()
            if feed.active_subscribers <= 0:
                continue
            if feed.next_scheduled_update and feed.next_scheduled_update > now:
                r.zadd("scheduled_updates", {feed.pk: feed.next_scheduled_update.strftime("%s")})
            else:
                feed.schedule_feed_fetch_immediately()

    @classmethod
    def count_subscribers_to_other_subscriptions(cls, feed_id):
        # feeds = defaultdict(int)
        subscribing_users = (
            cls.objects.filter(feed=feed_id).values("user", "feed_opens").order_by("-feed_opens")[:25]
        )
        print("Got subscribing users")
        subscribing_user_ids = [sub["user"] for sub in subscribing_users]
        print("Got subscribing user ids")
        cofeeds = (
            cls.objects.filter(user__in=subscribing_user_ids)
            .values("feed")
            .annotate(user_count=Count("user"))
            .order_by("-user_count")[:200]
        )
        print("Got cofeeds: %s" % len(cofeeds))
        # feed_subscribers = Feed.objects.filter(pk__in=[f['feed'] for f in cofeeds]).values('pk', 'num_subscribers')
        # max_local_subscribers = float(max([f['user_count'] for f in cofeeds]))
        # max_total_subscribers = float(max([f['num_subscribers'] for f in feed_subscribers]))
        # feed_subscribers = dict([(s['pk'], float(s['num_subscribers'])) for s in feed_subscribers])
        # pctfeeds = [(f['feed'],
        #              f['user_count'],
        #              feed_subscribers[f['feed']],
        #              f['user_count']/max_total_subscribers,
        #              f['user_count']/max_local_subscribers,
        #              max_local_subscribers,
        #              max_total_subscribers) for f in cofeeds]
        # print pctfeeds[:5]
        # orderedpctfeeds = sorted(pctfeeds, key=lambda f: .5*f[3]+.5*f[4], reverse=True)[:8]
        # pprint([(Feed.get_by_id(o[0]), o[1], o[2], o[3], o[4]) for o in orderedpctfeeds])

        users_by_feeds = {}
        for feed in [f["feed"] for f in cofeeds]:
            users_by_feeds[feed] = [
                u["user"] for u in cls.objects.filter(feed=feed, user__in=subscribing_user_ids).values("user")
            ]
        print("Got users_by_feeds")

        table = tfidf()
        for feed in list(users_by_feeds.keys()):
            table.addDocument(feed, users_by_feeds[feed])
        print("Got table")

        sorted_table = sorted(table.similarities(subscribing_user_ids), key=itemgetter(1), reverse=True)[:8]
        pprint([(Feed.get_by_id(o[0]), o[1]) for o in sorted_table])

        return table
        # return cofeeds


def pubsub_channels(username):
    """models.py: the channels a read state change goes to, one username or a list of them."""
    return [username] if isinstance(username, str) else list(username)


class RUserStory:
    @classmethod
    def mark_story_hashes_read(cls, user_id, story_hashes, username=None, r=None, s=None, accounts=None):
        """Mark these story hashes read for user_id, who read them: their social read state and "Read stories" list
        are theirs. With accounts, user_id's SiteAccounts (apps/team/accounts.py), each story is marked on the account
        whose read state of its site user_id reads, a team owner's for a team site, everyone who reads that read state
        is told, and the team records who read it, all in the one pipeline. Without, every story is user_id's and
        username is told."""
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        if not s:
            s = redis.Redis(connection_pool=settings.REDIS_POOL)
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        if not username:
            username = User.objects.get(pk=user_id).username

        p = r.pipeline()
        feed_ids = set()
        friend_ids = set()

        if not isinstance(story_hashes, list):
            story_hashes = [story_hashes]

        single_story = len(story_hashes) == 1
        if accounts:
            # models.py: a team site whose read state user_id keeps on their own starts from the team's before its
            # stories are marked there (apps/team/read_rows.py).
            accounts.ensure_read_rows(story_hashes)
        normalized_hashes = []

        for story_hash in story_hashes:
            feed_id, _ = MStory.split_story_hash(story_hash)
            feed_ids.add(feed_id)
            ensured_hash = MStory.ensure_story_hash(story_hash, story_feed_id=feed_id)
            if ensured_hash:
                normalized_hashes.append(ensured_hash)

            if single_story:
                cls.aggregate_mark_read(feed_id)

            # Find other social feeds with this story to update their counts
            friend_key = "F:%s:F" % (user_id)
            share_key = "S:%s" % (story_hash)
            friends_with_shares = [int(f) for f in s.sinter(share_key, friend_key)]
            friend_ids.update(friends_with_shares)
            cls.mark_read(
                user_id,
                feed_id,
                story_hash,
                social_user_ids=friends_with_shares,
                r=p,
                username=accounts.read_channels([feed_id]) if accounts else username,
                ps=ps,
                read_user_id=accounts.read_user_id(feed_id) if accounts else None,
            )

        if accounts:
            accounts.write_reads(p, story_hashes)
        if normalized_hashes:
            cls._persist_timeless_reads(user_id, normalized_hashes, r=p)
        p.execute()

        return list(feed_ids), list(friend_ids)

    @classmethod
    def mark_story_hash_unread(cls, user, story_hash, r=None, s=None, ps=None, accounts=None):
        """Mark a story unread for user, as mark_story_hashes_read marks one read: with accounts, user's SiteAccounts,
        on the account whose read state of its site they read, telling everyone who reads it, and on a site whose
        reads the team sees, that user marked it unread (apps/team/accounts.py announce_readers)."""
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        if not s:
            s = redis.Redis(connection_pool=settings.REDIS_POOL)
        if not ps:
            ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)

        friend_ids = set()
        feed_id, _ = MStory.split_story_hash(story_hash)
        if accounts:
            # models.py: a team site whose read state user keeps on their own starts from the team's before one of its
            # stories is marked unread, so starting it later can't read the story again (apps/team/read_rows.py).
            accounts.ensure_read_rows([story_hash])

        # Find other social feeds with this story to update their counts
        friend_key = "F:%s:F" % (user.pk)
        share_key = "S:%s" % (story_hash)
        friends_with_shares = [int(f) for f in s.sinter(share_key, friend_key)]
        friend_ids.update(friends_with_shares)
        cls.mark_unread(
            user.pk,
            feed_id,
            story_hash,
            social_user_ids=friends_with_shares,
            r=r,
            username=accounts.read_channels([feed_id]) if accounts else user.username,
            ps=ps,
            read_user_id=accounts.read_user_id(feed_id) if accounts else None,
        )
        unread_hash = MStory.ensure_story_hash(story_hash, story_feed_id=feed_id)
        if accounts and unread_hash:
            accounts.announce_readers([unread_hash], unread=True)

        return feed_id, list(friend_ids)

    @classmethod
    def aggregate_mark_read(cls, feed_id):
        if not feed_id:
            logging.debug(" ***> ~BR~FWNo feed_id on aggregate mark read. Ignoring.")
            return

        r = redis.Redis(connection_pool=settings.REDIS_FEED_READ_POOL)
        week_of_year = datetime.datetime.now().strftime("%Y-%U")
        feed_read_key = "fR:%s:%s" % (feed_id, week_of_year)

        r.incr(feed_read_key)
        # This settings.DAYS_OF_STORY_HASHES doesn't need to consider potential pro subscribers
        # because the feed_read_key is really only used for statistics and not unreads
        r.expire(feed_read_key, 2 * settings.DAYS_OF_STORY_HASHES * 24 * 60 * 60)

    @classmethod
    def _persist_timeless_reads(cls, user_id, story_hashes, r=None):
        """Persist durable TLRS:<user_id> read flags for any Timeless essays in `story_hashes`."""
        unique_hashes = list(dict.fromkeys(h for h in (story_hashes or []) if h))
        if not user_id or not unique_hashes:
            return
        try:
            from apps.timeless.models import MTimelessStory, persist_timeless_read_hashes

            # apps/reader/models.py: Prefilter against the Redis-cached set of Timeless feed IDs
            # so normal RSS mark-reads pay zero MongoDB round trips.
            candidate_hashes = MTimelessStory.filter_hashes_in_timeless_feeds(unique_hashes)
            if not candidate_hashes:
                return

            coll = MTimelessStory._get_collection()
            timeless_hashes = []
            for start in range(0, len(candidate_hashes), 500):
                chunk = candidate_hashes[start : start + 500]
                timeless_hashes.extend(
                    doc["story_hash"]
                    for doc in coll.find({"story_hash": {"$in": chunk}}, {"story_hash": 1, "_id": 0})
                    if doc.get("story_hash")
                )
            if timeless_hashes:
                persist_timeless_read_hashes(user_id, timeless_hashes, r=r)
        except Exception as exc:
            logging.debug(f" ***> Timeless read persistence lookup failed ({user_id}): {exc}")

    @classmethod
    def mark_read(
        cls,
        user_id,
        story_feed_id,
        story_hash,
        social_user_ids=None,
        aggregated=False,
        r=None,
        username=None,
        ps=None,
        read_user_id=None,
        check_timeless=False,
    ):
        """user_id read the story: its social read state and "Read stories" list (lRS) are theirs. The read state of
        its site that changes is read_user_id's, a team owner's for a team site (apps/team/accounts.py read_user_id),
        or else user_id's. username, told when ps is given, is one channel or a list of them."""
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        story_hash = MStory.ensure_story_hash(story_hash, story_feed_id=story_feed_id)

        if not story_hash:
            return

        def redis_commands(key):
            r.sadd(key, story_hash)
            r.expire(key, Feed.days_of_story_hashes_for_feed(story_feed_id) * 24 * 60 * 60)

        all_read_stories_key = "RS:%s" % (read_user_id or user_id)
        redis_commands(all_read_stories_key)

        read_story_key = "RS:%s:%s" % (read_user_id or user_id, story_feed_id)
        redis_commands(read_story_key)

        if check_timeless:
            cls._persist_timeless_reads(user_id, [story_hash], r=r)

        if ps and username:
            for channel in pubsub_channels(username):
                ps.publish(channel, "story:read:%s" % story_hash)

        if social_user_ids:
            for social_user_id in social_user_ids:
                social_read_story_key = "RS:%s:B:%s" % (user_id, social_user_id)
                redis_commands(social_read_story_key)

        feed_id, _ = MStory.split_story_hash(story_hash)

        # Don't remove unread stories from zU because users are actively paging through
        # unread_stories_key = f"U:{user_id}:{story_feed_id}"
        # unread_ranked_stories_key = f"zU:{user_id}:{story_feed_id}"
        # r.srem(unread_stories_key, story_hash)
        # r.zrem(unread_ranked_stories_key, story_hash)

        if not aggregated:
            key = "lRS:%s" % user_id
            r.lpush(key, story_hash)
            r.ltrim(key, 0, 1000)
            r.expire(key, Feed.days_of_story_hashes_for_feed(story_feed_id) * 24 * 60 * 60)

    @staticmethod
    def story_can_be_marked_unread_by_user(story, user):
        message = None
        if story.story_date < user.profile.unread_cutoff and not user.profile.is_archive:
            # if user.profile.is_archive:
            #     message = "Story is more than %s days old, change your days of unreads under Preferences." % (
            #               user.profile.days_of_unread)
            if user.profile.is_premium:
                message = (
                    "Story is more than %s days old. Premium Archive accounts can mark any story as unread."
                    % (settings.DAYS_OF_UNREAD)
                )
            elif story.story_date > user.profile.unread_cutoff_premium:
                message = (
                    "Story is older than %s days. Premium has %s days, and Premium Archive can mark anything unread."
                    % (settings.DAYS_OF_UNREAD_FREE, settings.DAYS_OF_UNREAD)
                )
            else:
                message = (
                    "Story is more than %s days old, only Premium Archive can mark older stories unread."
                    % (settings.DAYS_OF_UNREAD_FREE)
                )
        return message

    @staticmethod
    def mark_unread(
        user_id,
        story_feed_id,
        story_hash,
        social_user_ids=None,
        r=None,
        username=None,
        ps=None,
        read_user_id=None,
    ):
        """user_id marked the story unread, on read_user_id's read state of its site or else their own, as
        mark_read marks one read."""
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        story_hash = MStory.ensure_story_hash(story_hash, story_feed_id=story_feed_id)

        if not story_hash:
            return

        def redis_commands(key):
            r.srem(key, story_hash)
            r.expire(key, Feed.days_of_story_hashes_for_feed(story_feed_id) * 24 * 60 * 60)

        all_read_stories_key = "RS:%s" % (read_user_id or user_id)
        redis_commands(all_read_stories_key)

        r.srem("TLRS:%s" % user_id, story_hash)

        read_story_key = "RS:%s:%s" % (read_user_id or user_id, story_feed_id)
        redis_commands(read_story_key)

        read_stories_list_key = "lRS:%s" % user_id
        r.lrem(read_stories_list_key, 1, story_hash)

        if ps and username:
            for channel in pubsub_channels(username):
                ps.publish(channel, "story:unread:%s" % story_hash)

        if social_user_ids:
            for social_user_id in social_user_ids:
                social_read_story_key = "RS:%s:B:%s" % (user_id, social_user_id)
                redis_commands(social_read_story_key)

    @staticmethod
    def get_stories(user_id, feed_id, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        story_hashes = r.smembers("RS:%s:%s" % (user_id, feed_id))
        return story_hashes

    @staticmethod
    def get_read_stories(
        user_id, offset=0, limit=12, order="newest", date_filter_start=None, date_filter_end=None
    ):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        key = "lRS:%s" % user_id

        # If date filtering is required, create a temporary sorted set and use zremrangebyscore
        if date_filter_start or date_filter_end:
            logging.debug(f"Applying date filter: {date_filter_start} - {date_filter_end}")

            import time

            from apps.rss_feeds.models import MStory

            # Get all story hashes from the list
            all_hashes = r.lrange(key, 0, -1)

            if not all_hashes:
                return []

            # Fetch story dates from MongoDB
            mstories = MStory.objects(story_hash__in=all_hashes).only("story_hash", "story_date").order_by()
            story_dates = {}
            for story in mstories:
                if story.story_date:
                    story_date = story.story_date
                    # Ensure story_date is naive for timestamp conversion
                    if story_date.tzinfo:
                        story_date = story_date.replace(tzinfo=None)
                    story_dates[story.story_hash] = int(time.mktime(story_date.timetuple()))

            # Resolve dates for Timeless-only read stories that do not have an MStory row.
            missing_hashes = [h for h in all_hashes if h not in story_dates]
            if missing_hashes:
                from apps.timeless.models import MTimelessStory

                timeless_stories = (
                    MTimelessStory.objects(story_hash__in=missing_hashes, is_active=True)
                    .only("story_hash", "story_date", "created_at")
                    .order_by()
                )
                for story in timeless_stories:
                    story_date = story.story_date or story.created_at
                    if story_date:
                        if story_date.tzinfo:
                            story_date = story_date.replace(tzinfo=None)
                        story_dates[story.story_hash] = int(time.mktime(story_date.timetuple()))

            # Create temporary sorted set with story_date as score
            temp_key = "zT:RS:%s" % user_id
            pipeline = r.pipeline()

            # Add stories to sorted set with their dates as scores
            for story_hash in all_hashes:
                if story_hash in story_dates:
                    pipeline.zadd(temp_key, {story_hash: story_dates[story_hash]})

            pipeline.expire(temp_key, 60 * 60)  # 1 hour TTL
            pipeline.execute()

            # Apply date filtering with zremrangebyscore
            if date_filter_start:
                start_score = int(time.mktime(date_filter_start.timetuple()))
                r.zremrangebyscore(temp_key, "-inf", start_score - 1)

            if date_filter_end:
                end_score = int(time.mktime(date_filter_end.timetuple()))
                r.zremrangebyscore(temp_key, end_score, "+inf")

            # Retrieve filtered results
            if order == "oldest":
                story_hashes = r.zrange(temp_key, offset, offset + limit - 1)
            else:  # newest
                story_hashes = r.zrevrange(temp_key, offset, offset + limit - 1)

            # Clean up temp key
            r.delete(temp_key)

            return story_hashes
        else:
            # Original behavior without date filtering. lrange's stop index is inclusive, and
            # the list is newest first, so oldest-first pages count back from its end.
            if order == "oldest":
                story_hashes = r.lrange(key, -(offset + limit), -(offset + 1))
            elif order == "newest":
                story_hashes = r.lrange(key, offset, offset + limit - 1)

        return story_hashes

    @classmethod
    def switch_feed(cls, user_id, old_feed_id, new_feed_id):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        p = r.pipeline()

        # The reader's actual read set for the old feed. UserSubscription.story_hashes with
        # its default read_filter="unread" listed the *unread* stories here, which marked
        # them read on the new feed and dropped the real read state (merge_feeds, #2133).
        story_hashes = [
            story_hash.decode() if isinstance(story_hash, bytes) else story_hash
            for story_hash in cls.get_stories(user_id, old_feed_id, r=r)
        ]

        # One expiry lookup (it queries Postgres) for the whole set, and the pipeline flushed
        # in bounded batches: a long-time reader can have tens of thousands of read hashes.
        expire_seconds = Feed.days_of_story_hashes_for_feed(new_feed_id) * 24 * 60 * 60
        read_feed_key = "RS:%s:%s" % (user_id, new_feed_id)
        read_user_key = "RS:%s" % (user_id)
        for index, story_hash in enumerate(story_hashes, 1):
            _, hash_story = MStory.split_story_hash(story_hash)
            if not hash_story:
                continue
            new_story_hash = "%s:%s" % (new_feed_id, hash_story)
            p.sadd(read_feed_key, new_story_hash)
            p.sadd(read_user_key, new_story_hash)
            if index % 1000 == 0:
                # Expiry rides with every batch so a set created by an early batch never
                # outlives its feed if the worker stops before the last one.
                p.expire(read_feed_key, expire_seconds)
                p.expire(read_user_key, expire_seconds)
                p.execute()
        if story_hashes:
            p.expire(read_feed_key, expire_seconds)
            p.expire(read_user_key, expire_seconds)
        p.execute()

        if len(story_hashes) > 0:
            logging.info(" ---> %s read stories" % len(story_hashes))

    @classmethod
    def switch_hash(cls, feed, old_hash, new_hash):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        p = r.pipeline()

        usersubs = UserSubscription.objects.filter(feed_id=feed.pk, last_read_date__gte=feed.unread_cutoff)
        logging.info(" ---> ~SB%s usersubs~SN to switch read story hashes..." % len(usersubs))
        for sub in usersubs:
            # One story of a popular feed can outlast the fetch lease in here; keep the lock
            # the fetch holds on the feed, or stop before writing under a lost one. A no-op
            # outside a lock. apps/reader/models.py
            renew_merge_feeds_locks()
            rs_key = "RS:%s:%s" % (sub.user.pk, feed.pk)
            read = r.sismember(rs_key, old_hash)
            if read:
                p.sadd(rs_key, new_hash)
                p.expire(rs_key, feed.days_of_story_hashes * 24 * 60 * 60)

                read_user_key = "RS:%s" % sub.user.pk
                p.sadd(read_user_key, new_hash)
                p.expire(read_user_key, feed.days_of_story_hashes * 24 * 60 * 60)

        p.execute()

    @classmethod
    def read_story_count(cls, user_id):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        key = "RS:%s" % user_id
        count = r.scard(key)
        return count


class UserSubscriptionFolders(models.Model):
    """
    A JSON list of folders and feeds for while a user has subscribed. The list
    is a recursive descent of feeds and folders in folders. Used to layout
    the feeds and folders in the Reader's feed navigation pane.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    folders = models.TextField(default="[]")

    def __str__(self):
        return "[%s]: %s" % (
            self.user,
            len(self.folders),
        )

    class Meta:
        verbose_name_plural = "folders"
        verbose_name = "folder"

    @classmethod
    def compact_for_user(cls, user_id):
        user = User.objects.get(pk=user_id)
        try:
            usf = UserSubscriptionFolders.objects.get(user=user)
        except UserSubscriptionFolders.DoesNotExist:
            return

        usf.compact()

    def compact(self):
        folders = json.decode(self.folders)

        def _compact(folder):
            new_folder = []
            for item in folder:
                if isinstance(item, int) and item not in new_folder:
                    new_folder.append(item)
                elif isinstance(item, dict):
                    for f_k, f_v in list(item.items()):
                        # Check every existing folder at that level to see if it already exists
                        for ef, existing_folder in enumerate(new_folder):
                            if type(existing_folder) == dict and list(existing_folder.keys())[0] == f_k:
                                existing_folder_feed_ids = [
                                    f for f in list(existing_folder.values())[0] if type(f) == int
                                ]
                                merged = []
                                for merge_val in existing_folder_feed_ids:
                                    merged.append(merge_val)
                                for merge_val in f_v:
                                    if type(merge_val) == int:
                                        if merge_val not in existing_folder_feed_ids:
                                            merged.append(merge_val)
                                    else:
                                        merged.append(merge_val)
                                if f_v != existing_folder_feed_ids:
                                    logging.info(
                                        f" ---> ~FRFound repeat folder: {f_k} \n\t"
                                        f"~FBExisting: {f_v}\n\t"
                                        f"~FCMerging: {list(existing_folder.values())[0]}\n\t"
                                        f"~FYBecomes: {merged}"
                                    )
                                    new_folder[ef] = {f_k: _compact(merged)}
                                else:
                                    logging.info(
                                        f" ---> ~FRFound repeat folder ~FY{f_k}~FR, no difference in feeds"
                                    )
                                break
                        else:
                            # If no match, then finally we can add the folder
                            new_folder.append({f_k: _compact(f_v)})
            return new_folder

        new_folders = _compact(folders)
        compact_msg = " ---> Compacting from %s to %s" % (folders, new_folders)
        new_folders = json.encode(new_folders)
        if json.encode(self.folders) != json.encode(new_folders):
            logging.info(compact_msg)
            logging.info(" ---> Compacting from %s bytes to %s bytes" % (len(self.folders), len(new_folders)))
            self.folders = new_folders
            self.save()

    def add_folder(self, parent_folder, folder):
        if self.folders:
            user_sub_folders = json.decode(self.folders)
        else:
            user_sub_folders = []
        obj = {folder: []}
        user_sub_folders = add_object_to_folder(obj, parent_folder, user_sub_folders)
        self.folders = json.encode(user_sub_folders)
        self.save()

    def arranged_folders(self):
        user_sub_folders = json.decode(self.folders)

        def _arrange_folder(folder):
            folder_feeds = []
            folder_folders = []
            for item in folder:
                if isinstance(item, int):
                    folder_feeds.append(item)
                elif isinstance(item, dict):
                    for f_k, f_v in list(item.items()):
                        arranged_folder = _arrange_folder(f_v)
                        folder_folders.append({f_k: arranged_folder})

            arranged_folder = folder_feeds + folder_folders
            return arranged_folder

        return _arrange_folder(user_sub_folders)

    def flatten_folders(self, feeds=None, inactive_feeds=None):
        """This person's own folders only. apps/reader/folders.py resolve_folders merges in their team's."""
        return folder_trees.flatten_tree(
            json.decode(self.folders), feeds=feeds, inactive_feeds=inactive_feeds
        )

    def find_feed_folders(self, feed_id):
        """Find the folder(s) containing a feed. Returns a list of folder paths.

        Note: flatten_folders() returns full nested paths like "Parent - Child - Grandchild".
        This method returns the full path so that _resolve_folder_auto_mark_read can walk up
        the hierarchy to find inherited folder settings.
        """
        return folder_trees.tree_feed_folders(json.decode(self.folders), feed_id)

    def delete_feed(self, feed_id, in_folder, commit_delete=True):
        feed_id = int(feed_id)
        explicit_path = isinstance(in_folder, list)
        if explicit_path:
            resolve_folder_path(json.decode(self.folders), in_folder)

        # apps/reader/models.py
        # Count every placement of the feed and note whether any sits directly in the
        # folder the client asked us to delete from. A stale, renamed, or duplicated
        # in_folder used to make this a silent no-op: the feed was neither removed from
        # the tree nor unsubscribed, so it "came back" on the next load. Instead we
        # always remove exactly one placement (falling back to the first one found when
        # the requested folder doesn't match), and only unsubscribe when that was the
        # feed's last remaining placement.
        def _count_feed(old_folders, folder_name=""):
            total = 0
            in_requested = False
            for folder in old_folders:
                if isinstance(folder, int):
                    if folder == feed_id:
                        total += 1
                        if in_folder is not None and in_folder == folder_name:
                            in_requested = True
                elif isinstance(folder, dict):
                    for f_k, f_v in list(folder.items()):
                        sub_total, sub_in = _count_feed(f_v, folder_name + [f_k] if explicit_path else f_k)
                        total += sub_total
                        in_requested = in_requested or sub_in
            return total, in_requested

        arranged = self.arranged_folders()
        total_occurrences, occurrence_in_requested = _count_feed(arranged, [] if explicit_path else "")

        # Honor the requested folder only when the feed actually lives there; otherwise
        # remove the first placement anywhere so a mismatched in_folder can't leave the
        # feed stuck and subscribed.
        if explicit_path and not occurrence_in_requested:
            raise InvalidFolderPath("That feed is no longer in the selected folder. Refresh and try again.")
        target_folder = in_folder if (in_folder is not None and occurrence_in_requested) else None
        removal = {"deleted": False}

        def _remove_one(old_folders, folder_name=""):
            new_folders = []
            for folder in old_folders:
                if isinstance(folder, int):
                    if (
                        folder == feed_id
                        and not removal["deleted"]
                        and (target_folder is None or target_folder == folder_name)
                    ):
                        removal["deleted"] = True
                        logging.user(
                            self.user, "~FBDelete feed: %s from folder '%s'" % (feed_id, folder_name)
                        )
                        continue
                    new_folders.append(folder)
                elif isinstance(folder, dict):
                    for f_k, f_v in list(folder.items()):
                        new_folders.append(
                            {f_k: _remove_one(f_v, folder_name + [f_k] if explicit_path else f_k)}
                        )
            return new_folders

        user_sub_folders = _remove_one(arranged, [] if explicit_path else "")
        self.folders = json.encode(user_sub_folders)
        self.save()

        deleted = removal["deleted"]
        multiples_found = total_occurrences > 1

        if not multiples_found and deleted and commit_delete:
            from apps.team.sites import owned_team_site

            # models.py: the subscription to a site of a team this person owns is the team's, and stays when its last
            # placement in their own folders goes (apps/team/sites.py).
            subscriptions = UserSubscription.objects.annotate(team_site=owned_team_site(self.user_id))
            user_sub = None
            try:
                user_sub = subscriptions.get(user=self.user, feed=feed_id)
            except (Feed.DoesNotExist, UserSubscription.DoesNotExist):
                duplicate_feed = DuplicateFeed.objects.filter(duplicate_feed_id=feed_id)
                if duplicate_feed:
                    try:
                        user_sub = subscriptions.get(user=self.user, feed=duplicate_feed[0].feed)
                    except (Feed.DoesNotExist, UserSubscription.DoesNotExist):
                        return
            if user_sub and user_sub.team_site:
                logging.user(self.user, "~FBKept feed %s for the team it is in" % user_sub.feed_id)
            elif user_sub:
                user_sub.delete()

    def delete_folder(self, folder_to_delete, in_folder, feed_ids_in_folder, commit_delete=True):
        explicit_path = isinstance(in_folder, list)
        if explicit_path:
            destination = resolve_folder_path(json.decode(self.folders), in_folder)
            target_name = folder_to_delete
            if not any(isinstance(item, dict) and target_name in item for item in destination):
                raise InvalidFolderPath("That folder has changed. Refresh and try again.")

        def _find_folder_in_folders(old_folders, folder_name, feeds_to_delete, deleted_folder=None):
            new_folders = []
            for k, folder in enumerate(old_folders):
                if isinstance(folder, int):
                    new_folders.append(folder)
                    if folder in feeds_to_delete:
                        feeds_to_delete.remove(folder)
                elif isinstance(folder, dict):
                    for f_k, f_v in list(folder.items()):
                        if f_k == folder_to_delete and (in_folder == folder_name or in_folder is None):
                            logging.user(
                                self.user,
                                "~FBDeleting folder '~SB%s~SN' in '%s': %s" % (f_k, folder_name, folder),
                            )
                            deleted_folder = folder
                        else:
                            nf, feeds_to_delete, deleted_folder = _find_folder_in_folders(
                                f_v,
                                folder_name + [f_k] if explicit_path else f_k,
                                feeds_to_delete,
                                deleted_folder,
                            )
                            new_folders.append({f_k: nf})

            return new_folders, feeds_to_delete, deleted_folder

        user_sub_folders = json.decode(self.folders)
        user_sub_folders, feeds_to_delete, deleted_folder = _find_folder_in_folders(
            user_sub_folders, [] if explicit_path else "", feed_ids_in_folder
        )
        self.folders = json.encode(user_sub_folders)
        self.save()

        if commit_delete:
            from apps.team.sites import owned_team_site

            # models.py: the sites of a team this person owns stay subscribed for the team (apps/team/sites.py).
            UserSubscription.objects.filter(user=self.user, feed__in=feeds_to_delete).exclude(
                owned_team_site(self.user_id)
            ).delete()

        return deleted_folder

    def delete_feeds_by_folder(self, feeds_by_folder):
        logging.user(
            self.user, "~FBDeleting ~FR~SB%s~SN feeds~FB: ~SB%s" % (len(feeds_by_folder), feeds_by_folder)
        )
        for feed_id, in_folder in feeds_by_folder:
            self.delete_feed(feed_id, in_folder)

        return self

    def rename_folder(self, folder_to_rename, new_folder_name, in_folder):
        explicit_path = isinstance(in_folder, list)
        if explicit_path:
            destination = resolve_folder_path(json.decode(self.folders), in_folder)
            target_name = folder_to_rename
            if not any(isinstance(item, dict) and target_name in item for item in destination):
                raise InvalidFolderPath("That folder has changed. Refresh and try again.")

        def _find_folder_in_folders(old_folders, folder_name):
            new_folders = []
            for k, folder in enumerate(old_folders):
                if isinstance(folder, int):
                    new_folders.append(folder)
                elif isinstance(folder, dict):
                    for f_k, f_v in list(folder.items()):
                        nf = _find_folder_in_folders(f_v, folder_name + [f_k] if explicit_path else f_k)
                        if f_k == folder_to_rename and in_folder == folder_name:
                            logging.user(
                                self.user,
                                "~FBRenaming folder '~SB%s~SN' in '%s' to: ~SB%s"
                                % (f_k, folder_name, new_folder_name),
                            )
                            f_k = new_folder_name
                        new_folders.append({f_k: nf})

            return new_folders

        user_sub_folders = json.decode(self.folders)
        user_sub_folders = _find_folder_in_folders(user_sub_folders, [] if explicit_path else "")
        self.folders = json.encode(user_sub_folders)
        self.save()

    def move_feed_to_folders(self, feed_id, in_folders=None, to_folders=None):
        logging.user(
            self.user, "~FBMoving feed '~SB%s~SN' in '%s' to: ~SB%s" % (feed_id, in_folders, to_folders)
        )
        user_sub_folders = json.decode(self.folders)
        for path in to_folders:
            if isinstance(path, list):
                resolve_folder_path(user_sub_folders, path)
        for path in in_folders:
            if isinstance(path, list) and int(feed_id) not in resolve_folder_path(user_sub_folders, path):
                raise InvalidFolderPath("That feed has moved. Refresh and try again.")
        for in_folder in in_folders:
            self.delete_feed(feed_id, in_folder, commit_delete=False)
        user_sub_folders = json.decode(self.folders)
        for to_folder in to_folders:
            user_sub_folders = add_object_to_folder(int(feed_id), to_folder, user_sub_folders)
        self.folders = json.encode(user_sub_folders)
        self.save()

        return self

    def move_feed_to_folder(self, feed_id, in_folder=None, to_folder=None):
        logging.user(
            self.user, "~FBMoving feed '~SB%s~SN' in '%s' to: ~SB%s" % (feed_id, in_folder, to_folder)
        )
        user_sub_folders = json.decode(self.folders)
        self.delete_feed(feed_id, in_folder, commit_delete=False)
        user_sub_folders = json.decode(self.folders)
        user_sub_folders = add_object_to_folder(int(feed_id), to_folder, user_sub_folders)
        self.folders = json.encode(user_sub_folders)
        self.save()

        return self

    def move_folder_to_folder(self, folder_name, in_folder=None, to_folder=None):
        """Return the old and new paths for updating classifiers, or None for a same-parent move."""
        logging.user(
            self.user, "~FBMoving folder '~SB%s~SN' in '%s' to: ~SB%s" % (folder_name, in_folder, to_folder)
        )
        user_sub_folders = json.decode(self.folders)
        if isinstance(in_folder, list):
            source_path = in_folder + [folder_name]
        else:
            source_path = unique_folder_path(
                path
                for path in iter_folder_paths(user_sub_folders)
                if path[-1] == folder_name
                and (in_folder is None or (path[-2] if len(path) > 1 else "") == in_folder)
            )

        if isinstance(to_folder, list):
            destination_path = to_folder
        else:
            destination_name = (to_folder or "").removeprefix("river:")
            destination_path = []
            if destination_name not in ("", " "):
                destination_path = unique_folder_path(
                    path
                    for path in iter_folder_paths(user_sub_folders)
                    if path[-1].lower() == destination_name.lower()
                )

        source = resolve_folder_path(user_sub_folders, source_path)
        destination = resolve_folder_path(user_sub_folders, destination_path)
        if destination_path == source_path[:-1]:
            return None
        if destination_path[: len(source_path)] == source_path or any(
            isinstance(item, dict) and any(name.lower() == folder_name.lower() for name in item)
            for item in destination
        ):
            raise InvalidFolderPath(INVALID_FOLDER_PATH)

        parent = resolve_folder_path(user_sub_folders, source_path[:-1])
        for index, item in enumerate(parent):
            if isinstance(item, dict) and folder_name in item:
                del item[folder_name]
                if not item:
                    parent.pop(index)
                break
        destination.append({folder_name: source})
        self.folders = json.encode(user_sub_folders)
        self.save(update_fields=["folders"])
        return source_path, destination_path + [folder_name]

    def move_feeds_by_folder_to_folder(self, feeds_by_folder, to_folder):
        logging.user(
            self.user, "~FBMoving ~SB%s~SN feeds to folder: ~SB%s" % (len(feeds_by_folder), to_folder)
        )
        for feed_id, in_folder in feeds_by_folder:
            feed_id = int(feed_id)
            self.move_feed_to_folder(feed_id, in_folder, to_folder)

        return self

    def rewrite_feed(self, original_feed, duplicate_feed):
        def rewrite_folders(folders, original_feed, duplicate_feed):
            new_folders = []
            # A reader subscribed to both feeds in the same folder would otherwise end up
            # with the survivor listed twice there after the rewrite (merge_feeds).
            feeds_in_this_folder = set()

            for k, folder in enumerate(folders):
                if isinstance(folder, int):
                    rewritten = original_feed.pk if folder == duplicate_feed.pk else folder
                    if rewritten in feeds_in_this_folder:
                        continue
                    feeds_in_this_folder.add(rewritten)
                    new_folders.append(rewritten)
                elif isinstance(folder, dict):
                    for f_k, f_v in list(folder.items()):
                        new_folders.append({f_k: rewrite_folders(f_v, original_feed, duplicate_feed)})

            return new_folders

        folders = json.decode(self.folders)
        folders = rewrite_folders(folders, original_feed, duplicate_feed)
        self.folders = json.encode(folders)
        self.save()

    def flat(self):
        return folder_trees.tree_feed_ids(json.decode(self.folders))

    def feed_ids_under_folder_slug(self, slug):
        return folder_trees.tree_feed_ids_under_folder_slug(json.decode(self.folders), slug)

    @classmethod
    def add_all_missing_feeds(cls):
        usf = cls.objects.all().order_by("pk")
        total = usf.count()

        for i, f in enumerate(usf):
            print("%s/%s: %s" % (i, total, f))
            f.add_missing_feeds()

    @classmethod
    def add_missing_feeds_for_user(cls, user_id):
        user = User.objects.get(pk=user_id)
        try:
            usf = UserSubscriptionFolders.objects.get(user=user)
        except UserSubscriptionFolders.DoesNotExist:
            return

        usf.add_missing_feeds()

    def add_missing_feeds(self):
        from apps.team.sites import owned_team_site

        all_feeds = self.flat()
        subscriptions = (
            UserSubscription.objects.filter(user=self.user)
            .annotate(team_site=owned_team_site(self.user_id))
            .values_list("feed_id", "team_site")
        )
        subs = []
        team_sites = set()
        for feed_id, team_site in subscriptions:
            subs.append(feed_id)
            if team_site:
                team_sites.add(feed_id)

        missing_subs = set(all_feeds) - set(subs)
        if missing_subs:
            logging.debug(
                " ---> %s is missing %s subs. Adding %s..." % (self.user, len(missing_subs), missing_subs)
            )
            for feed_id in missing_subs:
                feed = Feed.get_by_id(feed_id)
                if feed:
                    if feed_id != feed.pk:
                        logging.debug(
                            " ---> %s doesn't match %s, rewriting to remove %s..."
                            % (feed_id, feed.pk, feed_id)
                        )
                        # Clear out duplicate sub in folders before subscribing to feed
                        duplicate_feed = Feed.get_by_id(feed_id)
                        duplicate_feed.pk = feed_id
                        self.rewrite_feed(feed, duplicate_feed)
                    us, _ = UserSubscription.objects.get_or_create(
                        user=self.user, feed=feed, defaults={"needs_unread_recalc": True}
                    )
                    if not us.needs_unread_recalc:
                        us.needs_unread_recalc = True
                        us.save()
                elif feed_id and not feed:
                    # No feed found for subscription, remove subscription
                    logging.debug(" ---> %s: No feed found, removing subscription: %s" % (self.user, feed_id))
                    self.delete_feed(feed_id, None, commit_delete=False)

        # models.py: the sites of a team this person owns are held here for the team and are placed in none of their
        # folders on purpose (apps/team/sites.py).
        missing_folder_feeds = set(subs) - set(all_feeds) - team_sites
        if missing_folder_feeds:
            user_sub_folders = json.decode(self.folders)
            logging.debug(
                " ---> %s is missing %s folder feeds. Adding %s..."
                % (self.user, len(missing_folder_feeds), missing_folder_feeds)
            )
            for feed_id in missing_folder_feeds:
                feed = Feed.get_by_id(feed_id)
                if feed and feed.pk == feed_id:
                    if feed.is_daily_briefing:
                        continue
                    user_sub_folders = add_object_to_folder(feed_id, "", user_sub_folders)
            self.folders = json.encode(user_sub_folders)
            self.save()

    def auto_activate(self):
        from django.db import transaction

        from utils.twitter_fetcher import is_x_user_address, user_can_use_x

        all_feeds = self.flat()
        if not all_feeds:
            return

        from apps.team.sites import TeamSites

        feeds_to_recount = []
        with transaction.atomic():
            # models.py: a teammate's sites come back only as far as their team's shared site limit allows
            # (apps/team/sites.py). The team row lock comes before the user row lock below.
            team_sites = TeamSites.lock_for(self.user)
            # Serialize auto-activation on the user row lock (same lock as add_subscription,
            # subscription_batch, set_feed_mute, save_feed_chooser, and _auto_unmute_expired_subs)
            # so overlapping feed loads cannot both pass active_count == 0 and overshoot limits.
            # apps/reader/models.py
            User.objects.select_for_update().get(pk=self.user_id)
            if UserSubscription.objects.filter(user=self.user, active=True).exists():
                return

            max_feed_limit = self.user.profile.max_feed_limit
            x_allowed = bool(getattr(settings, "X_API_BEARER_TOKEN", None)) and user_can_use_x(
                self.user, refresh_profile=True
            )
            activated = 0
            subs_by_feed_id = {
                sub.feed_id: sub
                for sub in UserSubscription.objects.select_related("feed").filter(
                    user=self.user, feed_id__in=all_feeds
                )
            }
            if any(sub.active for sub in subs_by_feed_id.values()):
                return
            team_room = None
            if team_sites:
                # models.py: on a team the shared site limit stands in for the plan's, site by site in order.
                team_room = team_sites.room_for(list(subs_by_feed_id))
                max_feed_limit = None
            seen = set()
            sub_ids_to_activate = []
            for feed_id in all_feeds:
                if max_feed_limit is not None and activated >= max_feed_limit:
                    break
                if feed_id in seen:
                    continue
                seen.add(feed_id)
                sub = subs_by_feed_id.get(feed_id)
                if not sub:
                    continue
                is_x_sub = is_x_user_address(sub.feed.feed_address)
                if is_x_sub and not x_allowed:
                    continue
                if team_room and not team_room.admits(feed_id):
                    continue
                sub_ids_to_activate.append(sub.pk)
                activated += 1
                if sub.feed.active_subscribers <= 0:
                    feeds_to_recount.append(sub.feed)

            # Activate in bounded bulk batches so grandfathered unlimited accounts do not
            # issue thousands of per-row UPDATEs while holding the user row lock.
            batch_size = 500
            for start in range(0, len(sub_ids_to_activate), batch_size):
                batch_ids = sub_ids_to_activate[start : start + batch_size]
                UserSubscription.objects.filter(pk__in=batch_ids, user=self.user, active=False).update(
                    active=True
                )

        for feed in feeds_to_recount:
            try:
                feed.count_subscribers()
            except Exception as exc:
                logging.error(
                    " ---> Failed to recount subscribers for feed %s during auto_activate for user %s: %s"
                    % (feed.pk, self.user_id, exc)
                )


class Feature(models.Model):
    """
    Simple blog-like feature board shown to all users on the home page.
    """

    description = models.TextField(default="")
    date = models.DateTimeField(default=datetime.datetime.now)

    def __str__(self):
        return "[%s] %s" % (self.date, self.description[:50])

    class Meta:
        ordering = ["-date"]


class RUserUnreadStory:
    """Model to store manually unread stories that are older than a user's unread_cutoff
    (same as days_of_unread). This is built for Premium Archive purposes.

    If a story is marked as unread but is within the unread_cutoff, no need to add a
    UserUnreadStory instance as it will be automatically marked as read according to
    the user's days_of_unread preference.
    """

    @classmethod
    def mark_unread(cls, user_id, story_hash, story_date, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        if isinstance(story_date, float):
            story_date = int(story_date)
        if not isinstance(story_date, int):
            story_date = int(time.mktime(story_date.timetuple()))

        feed_id, _ = MStory.split_story_hash(story_hash)
        user_manual_unread_stories_key = f"uU:{user_id}"
        user_manual_unread_stories_feed_key = f"uU:{user_id}:{feed_id}"

        r.zadd(user_manual_unread_stories_key, {story_hash: story_date})
        r.zadd(user_manual_unread_stories_feed_key, {story_hash: story_date})

    @classmethod
    def clear_until(cls, user_id, feed_id, cutoff_ts):
        """Clear a site's manual unreads up to cutoff_ts from its own key and the account's: exactly the ones read
        here, so one marked unread in between stays in both. [[story_hash, score], ...] of each one cleared, for a
        bulk read of a team site to put back (apps/team/reads.py TeamBulkRead)."""
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        feed_key = f"uU:{user_id}:{feed_id}"
        cleared = r.zrangebyscore(feed_key, 0, cutoff_ts, withscores=True)
        if cleared:
            story_hashes = [story_hash for story_hash, _ in cleared]
            pipeline = r.pipeline()
            pipeline.zrem(feed_key, *story_hashes)
            pipeline.zrem(f"uU:{user_id}", *story_hashes)
            pipeline.execute()
        return [[story_hash, score] for story_hash, score in cleared]

    @classmethod
    def mark_read(cls, user_id, story_hashes, r=None):
        if not isinstance(story_hashes, list):
            story_hashes = [story_hashes]
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        pipeline = r.pipeline()
        for story_hash in story_hashes:
            feed_id, _ = MStory.split_story_hash(story_hash)

            user_manual_unread_stories_key = f"uU:{user_id}"
            user_manual_unread_stories_feed_key = f"uU:{user_id}:{feed_id}"

            pipeline.zrem(user_manual_unread_stories_key, story_hash)
            pipeline.zrem(user_manual_unread_stories_feed_key, story_hash)
        pipeline.execute()

    @classmethod
    def unreads(cls, user_id, story_hash):
        if not isinstance(story_hash, list):
            story_hash = [story_hash]

        user_unread_stories = cls.objects.filter(user_id=user_id, story_hash__in=story_hash)

        return user_unread_stories

    @staticmethod
    def get_stories_and_dates(user_id, feed_id, r=None):
        if not r:
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)

        user_manual_unread_stories_feed_key = f"uU:{user_id}:{feed_id}"
        story_hashes = r.zrange(user_manual_unread_stories_feed_key, 0, -1, withscores=True)

        return story_hashes

    @classmethod
    def switch_feed(cls, user_id, old_feed_id, new_feed_id):
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        p = r.pipeline()
        story_hashes = cls.get_stories_and_dates(user_id, old_feed_id, r=r)

        for story_hash, story_timestamp in story_hashes:
            _, hash_story = MStory.split_story_hash(story_hash)
            new_story_hash = "%s:%s" % (new_feed_id, hash_story)
            # read_feed_key = "RS:%s:%s" % (user_id, new_feed_id)
            # user_manual_unread_stories_feed_key = f"uU:{user_id}:{new_feed_id}"
            cls.mark_unread(user_id, new_story_hash, story_timestamp, r=p)

        p.execute()

        if len(story_hashes) > 0:
            logging.info(" ---> %s archived unread stories" % len(story_hashes))


class MFolderIcon(mongo.Document):
    """
    Custom folder icons for users. Supports:
    - Custom uploaded images (base64 PNG)
    - Preset icons from Lucide or Heroicons library (icon name)
    - Emoji icons (Unicode character)
    """

    user_id = mongo.IntField()
    folder_title = mongo.StringField(max_length=256)
    icon_type = mongo.StringField(max_length=20, default="none")  # upload, preset, emoji, none
    icon_data = mongo.StringField()  # base64 PNG, icon name, or emoji char
    icon_color = mongo.StringField(max_length=20)  # hex color like "#ff5722"
    icon_set = mongo.StringField(max_length=30, default="lucide")  # lucide, heroicons-solid
    created_at = mongo.DateTimeField(default=datetime.datetime.now)
    updated_at = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "folder_icons",
        "indexes": [
            {"fields": ["user_id", "folder_title"], "unique": True},
            "user_id",
        ],
        "allow_inheritance": False,
    }

    def __str__(self):
        return f"[{self.user_id}] {self.folder_title}: {self.icon_type}"

    @classmethod
    def get_folder_icon(cls, user_id, folder_title):
        try:
            return cls.objects.get(user_id=user_id, folder_title=folder_title)
        except cls.DoesNotExist:
            return None

    @classmethod
    def get_folder_icons_for_user(cls, user_id):
        return cls.objects.filter(user_id=user_id)

    @classmethod
    def save_folder_icon(
        cls, user_id, folder_title, icon_type, icon_data=None, icon_color=None, icon_set=None
    ):
        try:
            folder_icon = cls.objects.get(user_id=user_id, folder_title=folder_title)
            folder_icon.icon_type = icon_type
            folder_icon.icon_data = icon_data
            folder_icon.icon_color = icon_color
            folder_icon.icon_set = icon_set or "lucide"
            folder_icon.updated_at = datetime.datetime.now()
            folder_icon.save()
        except cls.DoesNotExist:
            folder_icon = cls.objects.create(
                user_id=user_id,
                folder_title=folder_title,
                icon_type=icon_type,
                icon_data=icon_data,
                icon_color=icon_color,
                icon_set=icon_set or "lucide",
            )
        return folder_icon

    @classmethod
    def delete_folder_icon(cls, user_id, folder_title):
        cls.objects.filter(user_id=user_id, folder_title=folder_title).delete()

    @classmethod
    def rename_folder_icon(cls, user_id, old_folder_title, new_folder_title):
        """Update folder_title when folder is renamed"""
        folder_icon = cls.get_folder_icon(user_id, old_folder_title)
        if folder_icon:
            folder_icon.folder_title = new_folder_title
            folder_icon.updated_at = datetime.datetime.now()
            folder_icon.save()
        return folder_icon

    def to_json(self):
        return {
            "folder_title": self.folder_title,
            "icon_type": self.icon_type,
            "icon_data": self.icon_data,
            "icon_color": self.icon_color,
            "icon_set": self.icon_set or "lucide",
        }


class MCustomFeedIcon(mongo.Document):
    """
    Custom feed icons for users. Overrides the default favicon.
    Supports:
    - Custom uploaded images (base64 PNG)
    - Preset icons from Lucide or Heroicons library (icon name)
    - Emoji icons (Unicode character)
    """

    user_id = mongo.IntField()
    feed_id = mongo.IntField()
    icon_type = mongo.StringField(max_length=20, default="none")  # upload, preset, emoji, none
    icon_data = mongo.StringField()  # base64 PNG, icon name, or emoji char
    icon_color = mongo.StringField(max_length=20)  # hex color like "#ff5722"
    icon_set = mongo.StringField(max_length=30, default="lucide")  # lucide, heroicons-solid
    created_at = mongo.DateTimeField(default=datetime.datetime.now)
    updated_at = mongo.DateTimeField(default=datetime.datetime.now)

    meta = {
        "collection": "custom_feed_icons",
        "indexes": [
            {"fields": ["user_id", "feed_id"], "unique": True},
            "user_id",
        ],
        "allow_inheritance": False,
    }

    def __str__(self):
        return f"[{self.user_id}] feed:{self.feed_id}: {self.icon_type}"

    @classmethod
    def get_feed_icon(cls, user_id, feed_id):
        try:
            return cls.objects.get(user_id=user_id, feed_id=feed_id)
        except cls.DoesNotExist:
            return None

    @classmethod
    def get_feed_icons_for_user(cls, user_id):
        return cls.objects.filter(user_id=user_id)

    @classmethod
    def save_feed_icon(cls, user_id, feed_id, icon_type, icon_data=None, icon_color=None, icon_set=None):
        try:
            feed_icon = cls.objects.get(user_id=user_id, feed_id=feed_id)
            feed_icon.icon_type = icon_type
            feed_icon.icon_data = icon_data
            feed_icon.icon_color = icon_color
            feed_icon.icon_set = icon_set or "lucide"
            feed_icon.updated_at = datetime.datetime.now()
            feed_icon.save()
        except cls.DoesNotExist:
            feed_icon = cls.objects.create(
                user_id=user_id,
                feed_id=feed_id,
                icon_type=icon_type,
                icon_data=icon_data,
                icon_color=icon_color,
                icon_set=icon_set or "lucide",
            )
        return feed_icon

    @classmethod
    def delete_feed_icon(cls, user_id, feed_id):
        cls.objects.filter(user_id=user_id, feed_id=feed_id).delete()

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """Migrate custom feed icons from duplicate feed to original feed."""
        duplicate_icons = cls.objects.filter(feed_id=duplicate_feed_id)
        count = duplicate_icons.count()
        if count:
            logging.info(
                " ---> Switching %s custom feed icons from feed %s to %s"
                % (count, duplicate_feed_id, original_feed_id)
            )
            for icon in duplicate_icons:
                renew_merge_feeds_locks()
                # Check if user already has a custom icon for the original feed
                try:
                    cls.objects.get(user_id=icon.user_id, feed_id=original_feed_id)
                    # User already has icon for original feed, delete the duplicate
                    icon.delete()
                except cls.DoesNotExist:
                    # No existing icon, migrate this one
                    icon.feed_id = original_feed_id
                    icon.updated_at = datetime.datetime.now()
                    icon.save()
        return count

    def to_json(self):
        return {
            "feed_id": self.feed_id,
            "icon_type": self.icon_type,
            "icon_data": self.icon_data,
            "icon_color": self.icon_color,
            "icon_set": self.icon_set or "lucide",
        }


class MFolderAutoMarkRead(mongo.Document):
    """
    Auto-mark-read settings for folders. Allows users to automatically mark
    stories as read after a certain number of days on a per-folder basis.

    This works with inheritance:
    - Site-wide setting (Profile.days_of_unread) is the default
    - Folder settings can override the site-wide setting
    - Nested folders inherit from parent unless overridden
    - Feed settings (UserSubscription.auto_mark_read_days) override folder settings
    """

    user_id = mongo.IntField()
    folder_title = mongo.StringField(max_length=256)
    auto_mark_read_days = mongo.IntField()
    # None = inherit from parent folder or site-wide
    # 0 = never auto-mark (explicit override to disable aging)
    # 1-365 = days until auto-mark

    meta = {
        "collection": "folder_auto_mark_read",
        "indexes": [
            {"fields": ["user_id", "folder_title"], "unique": True},
            "user_id",
        ],
        "allow_inheritance": False,
    }

    def __str__(self):
        return f"[{self.user_id}] {self.folder_title}: {self.auto_mark_read_days} days"

    @classmethod
    def get_folder_setting(cls, user_id, folder_title):
        """Get the auto-mark-read setting for a specific folder."""
        try:
            return cls.objects.get(user_id=user_id, folder_title=folder_title)
        except cls.DoesNotExist:
            return None

    @classmethod
    def get_folder_settings_for_user(cls, user_id):
        """Get all auto-mark-read settings for a user."""
        return cls.objects.filter(user_id=user_id)

    @classmethod
    def save_folder_setting(cls, user_id, folder_title, auto_mark_read_days):
        """Save or update an auto-mark-read setting for a folder."""
        try:
            setting = cls.objects.get(user_id=user_id, folder_title=folder_title)
            if auto_mark_read_days is None:
                # Delete the setting if set to None (inherit)
                setting.delete()
                return None
            setting.auto_mark_read_days = auto_mark_read_days
            setting.save()
        except cls.DoesNotExist:
            if auto_mark_read_days is None:
                return None
            setting = cls.objects.create(
                user_id=user_id,
                folder_title=folder_title,
                auto_mark_read_days=auto_mark_read_days,
            )
        return setting

    @classmethod
    def delete_folder_setting(cls, user_id, folder_title):
        """Delete an auto-mark-read setting for a folder."""
        cls.objects.filter(user_id=user_id, folder_title=folder_title).delete()

    @classmethod
    def rename_folder_setting(cls, user_id, old_folder_title, new_folder_title):
        """Update folder_title when folder is renamed."""
        setting = cls.get_folder_setting(user_id, old_folder_title)
        if setting:
            setting.folder_title = new_folder_title
            setting.save()
        return setting

    def to_json(self):
        return {
            "folder_title": self.folder_title,
            "auto_mark_read_days": self.auto_mark_read_days,
        }
