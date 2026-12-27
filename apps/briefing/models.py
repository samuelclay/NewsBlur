"""Briefing models: user briefings with curated story collections and AI summaries."""

import datetime

import mongoengine as mongo
import redis
from django.conf import settings

from apps.rss_feeds.models import Feed, MStory
from utils import log as logging


class MBriefing(mongo.Document):
    """
    A single generated briefing for a user.

    Each briefing corresponds to one summary story plus
    a set of curated story hashes from the user's feeds.

    The (user_id, slot, local_date) fields act as an idempotency guard —
    the unique sparse index prevents duplicate generation of the same
    time slot on the same calendar date.
    """

    user_id = mongo.IntField()
    briefing_feed_id = mongo.IntField()
    summary_story_hash = mongo.StringField()
    curated_story_hashes = mongo.ListField(mongo.StringField())
    curated_sections = mongo.DictField(default=None)
    section_summaries = mongo.DictField(default=None)
    briefing_date = mongo.DateTimeField()
    period_start = mongo.DateTimeField()
    generated_at = mongo.DateTimeField()
    frequency = mongo.StringField(choices=["daily", "twice_daily", "thrice_daily", "weekly"], default="daily")
    status = mongo.StringField(choices=["pending", "generating", "complete", "failed"], default="pending")
    # models.py: Slot-based idempotency fields. The unique sparse index on
    # (user_id, slot, local_date) prevents duplicate generation regardless
    # of timing edge cases. Sparse so existing records without these fields
    # don't conflict.
    slot = mongo.StringField(choices=["morning", "afternoon", "evening"])
    local_date = mongo.StringField()  # "YYYY-MM-DD" in user's local timezone

    meta = {
        "collection": "briefings",
        "indexes": [
            ("user_id", "-briefing_date"),
            {"fields": ["summary_story_hash"], "unique": True, "sparse": True},
            {
                "fields": ["user_id", "slot", "local_date"],
                "unique": True,
                "partialFilterExpression": {
                    "slot": {"$type": "string"},
                    "local_date": {"$type": "string"},
                },
            },
        ],
        "ordering": ["-briefing_date"],
        "allow_inheritance": False,
    }

    def __str__(self):
        return "Briefing for user %s on %s (%s stories)" % (
            self.user_id,
            self.briefing_date,
            len(self.curated_story_hashes),
        )

    @classmethod
    def latest_for_user(cls, user_id, limit=10, offset=0):
        return cls.objects.filter(user_id=user_id, status="complete").order_by("-briefing_date")[
            offset : offset + limit
        ]

    @classmethod
    def exists_for_period(cls, user_id, period_start, period_end):
        return (
            cls.objects.filter(
                user_id=user_id,
                briefing_date__gte=period_start,
                briefing_date__lte=period_end,
            ).count()
            > 0
        )

    @classmethod
    def slot_exists(cls, user_id, slot, local_date):
        """Check if a briefing has already been generated for this user/slot/date."""
        return cls.objects.filter(user_id=user_id, slot=slot, local_date=local_date).count() > 0

    @classmethod
    def delete_latest_slot(cls, user_id):
        """
        Delete the most recent MBriefing slot guard for a user by clearing the
        slot/local_date fields. Used by on-demand regeneration to allow re-generation.
        """
        latest = (
            cls.objects.filter(user_id=user_id, slot__exists=True, local_date__exists=True)
            .order_by("-briefing_date")
            .first()
        )
        if latest:
            latest.slot = None
            latest.local_date = None
            latest.save()
            return True
        return False


BRIEFING_SECTION_DEFINITIONS = [
    {
        "key": "top_stories",
        "name": "Top stories",
        "subtitle": "The most important stories from your feeds",
        "default": True,
    },
    {
        "key": "infrequent",
        "name": "From infrequent sites",
        "subtitle": "Stories from feeds that rarely publish",
        "default": True,
    },
    {
        "key": "long_read",
        "name": "Long reads for later",
        "subtitle": "Longer articles worth setting time aside for",
        "default": True,
    },
    {
        "key": "classifier_match",
        "name": "Based on your interests",
        "subtitle": "Stories matching your trained topics and authors",
        "default": True,
    },
    {
        "key": "follow_up",
        "name": "Follow-ups",
        "subtitle": "New posts from feeds you recently read",
        "default": True,
    },
    {
        "key": "widely_covered",
        "name": "Widely covered",
        "subtitle": "Stories covered by 3+ feeds",
        "default": True,
    },
    # models.py: Global sections pull from site-wide curated rivers (apps/statistics/rtrending.py
    # and apps/social/rglobal.py) instead of the user's subscriptions, so their stories are
    # selected in apps/briefing/scoring.py:select_global_section_stories, not the personal scorer.
    {
        "key": "widely_read",
        "name": "Widely Read on NewsBlur",
        "subtitle": "What the NewsBlur community is reading",
        "default": True,
        "global": True,
    },
    {
        "key": "long_reads",
        "name": "Long Reads on NewsBlur",
        "subtitle": "Deep reads the community gave real time to",
        "default": True,
        "global": True,
    },
    {
        "key": "good_reads",
        "name": "Good Reads on NewsBlur",
        "subtitle": "Stories readers finished, saved, and shared",
        "default": True,
        "global": True,
    },
    {
        "key": "timeless_reads",
        "name": "Timeless Reads on NewsBlur",
        "subtitle": "Evergreen essays and writing that stand the test of time",
        "default": False,
        "global": True,
    },
    {
        "key": "global_shared",
        "name": "Global Shared Stories",
        "subtitle": "Hand-picked shares from across NewsBlur",
        "default": True,
        "global": True,
    },
]

GLOBAL_SECTION_KEYS = [s["key"] for s in BRIEFING_SECTION_DEFINITIONS if s.get("global")]

VALID_SECTION_KEYS = {s["key"] for s in BRIEFING_SECTION_DEFINITIONS}
# models.py: Custom sections use keys custom_1 through custom_5
VALID_SECTION_KEYS.update({"custom_%d" % i for i in range(1, 6)})

DEFAULT_SECTIONS = {s["key"]: s["default"] for s in BRIEFING_SECTION_DEFINITIONS}

DEFAULT_SECTION_ORDER = [s["key"] for s in BRIEFING_SECTION_DEFINITIONS]

MAX_CUSTOM_SECTIONS = 5


class MBriefingPreferences(mongo.Document):
    """Per-user briefing configuration stored in MongoDB."""

    user_id = mongo.IntField(unique=True)
    frequency = mongo.StringField(choices=["daily", "twice_daily", "thrice_daily", "weekly"], default="daily")
    preferred_time = mongo.StringField(default=None)  # "HH:MM" in user's timezone, null = auto-detect
    preferred_day = mongo.StringField(default=None)  # Day of week for weekly frequency (sun, mon, tue, etc.)
    enabled = mongo.BooleanField(default=True)
    briefing_feed_id = mongo.IntField(default=None)
    story_count = mongo.IntField(default=5)
    summary_length = mongo.StringField(choices=["short", "medium", "detailed"], default="medium")
    story_sources = mongo.StringField(default="all")  # "all" or "folder:FolderName"
    read_filter = mongo.StringField(choices=["unread", "focus"], default="unread")  # unread or focus stories
    summary_style = mongo.StringField(choices=["editorial", "bullets", "headlines"], default="bullets")
    briefing_model = mongo.StringField(default=None)  # Model key from BRIEFING_MODELS, None = server default
    include_read = mongo.BooleanField(default=False)  # False = unread only, True = include read stories
    sections = mongo.DictField(
        default=None
    )  # {"trending_unread": True, "custom_1": True, ...} or None for defaults
    custom_section_prompts = mongo.ListField(mongo.StringField(), default=None)  # Up to 5 custom prompts
    section_order = mongo.ListField(mongo.StringField(), default=None)  # Ordered section keys, None = default

    meta = {
        "collection": "briefing_preferences",
        "indexes": ["user_id"],
        "allow_inheritance": False,
    }

    def __str__(self):
        return "BriefingPrefs for user %s: %s at %s" % (
            self.user_id,
            self.frequency,
            self.preferred_time or "auto",
        )

    @classmethod
    def get_or_create(cls, user_id):
        try:
            return cls.objects.get(user_id=user_id)
        except cls.DoesNotExist:
            try:
                prefs = cls(user_id=user_id)
                prefs.save()
                return prefs
            except mongo.NotUniqueError:
                return cls.objects.get(user_id=user_id)


def ensure_briefing_feed(user):
    """
    Ensure a briefing feed exists for the user, creating one if needed.
    Returns the Feed instance.

    Follows the newsletter pattern from apps/newsletters/models.py:63-74.
    Does NOT add to UserSubscriptionFolders — the sidebar entry is fixed in the template.
    """
    from apps.reader.models import UserSubscription

    feed_address = "daily-briefing:%s" % user.pk

    try:
        feed = Feed.objects.get(feed_address=feed_address)
    except Feed.MultipleObjectsReturned:
        feed = Feed.objects.filter(feed_address=feed_address).first()
    except Feed.DoesNotExist:
        feed = Feed.objects.create(
            feed_address=feed_address,
            feed_link="",
            feed_title="Daily Briefing",
            fetched_once=True,
            known_good=True,
        )
        feed.update()
        logging.debug(" ---> Created briefing feed %s for user %s" % (feed.pk, user.pk))

        r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        r.publish(user.username, "reload:%s" % feed.pk)

    if not UserSubscription.objects.filter(user=user, feed=feed).exists():
        UserSubscription.objects.create(user=user, feed=feed)
        logging.debug(" ---> Created briefing subscription for user %s" % user.pk)

    prefs = MBriefingPreferences.get_or_create(user.pk)
    if prefs.briefing_feed_id != feed.pk:
        prefs.briefing_feed_id = feed.pk
        prefs.save()

    return feed


def create_briefing_story(
    feed,
    user,
    summary_html,
    briefing_date,
    curated_story_hashes,
    on_demand=False,
    curated_sections=None,
    section_summaries=None,
    frequency=None,
    period_start=None,
    slot=None,
    local_date_str=None,
):
    """
    Create or update an MStory in the briefing feed with the summary, and an MBriefing
    record linking the summary to the curated stories.

    Deduplication:
    - on_demand (regenerate): overwrites the most recent briefing for this user today.
    - scheduled: only overwrites a briefing in the same time-of-day window (morning/afternoon/evening).

    Returns (MBriefing, MStory) tuple.
    """
    import pytz

    from apps.notifications.models import MUserFeedNotification
    from apps.notifications.tasks import QueueNotifications
    from apps.reader.models import UserSubscription

    # models.py: Convert UTC briefing_date to user's local timezone for the title
    user_tz = pytz.timezone(str(user.profile.timezone))
    local_date = pytz.utc.localize(briefing_date).astimezone(user_tz)
    # models.py: Include time-of-day in briefing title based on user's local time
    local_hour = local_date.hour
    if local_hour < 12:
        time_of_day = "Morning"
    elif local_hour < 17:
        time_of_day = "Afternoon"
    else:
        time_of_day = "Evening"
    title = "%s Daily Briefing — %s" % (time_of_day, local_date.strftime("%B %-d, %Y"))

    # models.py: Compute local-time day boundaries in UTC for DB queries
    local_day_start = local_date.replace(hour=0, minute=0, second=0, microsecond=0)
    local_day_end = local_day_start + datetime.timedelta(days=1)
    day_start_utc = local_day_start.astimezone(pytz.utc).replace(tzinfo=None)
    day_end_utc = local_day_end.astimezone(pytz.utc).replace(tzinfo=None)
    if on_demand:
        # models.py: Regenerate overwrites the most recent briefing today
        existing_briefing = (
            MBriefing.objects.filter(
                user_id=user.pk,
                briefing_date__gte=day_start_utc,
                briefing_date__lte=day_end_utc,
            )
            .order_by("-briefing_date")
            .first()
        )
    else:
        # models.py: Scheduled generation only overwrites same time-of-day window
        if local_hour < 12:
            local_window_start = local_day_start
            local_window_end = local_date.replace(hour=12, minute=0, second=0, microsecond=0)
        elif local_hour < 17:
            local_window_start = local_date.replace(hour=12, minute=0, second=0, microsecond=0)
            local_window_end = local_date.replace(hour=17, minute=0, second=0, microsecond=0)
        else:
            local_window_start = local_date.replace(hour=17, minute=0, second=0, microsecond=0)
            local_window_end = local_day_end
        window_start_utc = local_window_start.astimezone(pytz.utc).replace(tzinfo=None)
        window_end_utc = local_window_end.astimezone(pytz.utc).replace(tzinfo=None)
        existing_briefing = MBriefing.objects.filter(
            user_id=user.pk,
            briefing_date__gte=window_start_utc,
            briefing_date__lte=window_end_utc,
        ).first()

    if existing_briefing and existing_briefing.summary_story_hash:
        try:
            story = MStory.objects.get(story_hash=existing_briefing.summary_story_hash)
            story.story_content = summary_html
            story.story_date = briefing_date
            story.story_title = title
            story.save()
        except MStory.DoesNotExist:
            existing_briefing = None

    if not existing_briefing or not existing_briefing.summary_story_hash:
        guid = "daily-briefing-%s-%s" % (user.pk, briefing_date.strftime("%Y-%m-%d-%H%M"))
        story = MStory(
            story_feed_id=feed.pk,
            story_date=briefing_date,
            story_title=title,
            story_content=summary_html,
            story_author_name="NewsBlur",
            story_permalink="https://newsblur.com/briefing/%s/%s"
            % (user.pk, briefing_date.strftime("%Y-%m-%d")),
            story_guid=guid,
        )
        story.save()

    try:
        usersub = UserSubscription.objects.get(user=user, feed=feed)
        usersub.needs_unread_recalc = True
        usersub.save(update_fields=["needs_unread_recalc"])
    except UserSubscription.DoesNotExist:
        pass

    is_new_briefing = not existing_briefing

    if existing_briefing:
        existing_briefing.curated_story_hashes = curated_story_hashes
        existing_briefing.curated_sections = curated_sections
        existing_briefing.section_summaries = section_summaries
        existing_briefing.briefing_date = briefing_date
        existing_briefing.generated_at = datetime.datetime.utcnow()
        existing_briefing.status = "complete"
        existing_briefing.save()
        briefing = existing_briefing
    else:
        briefing = MBriefing(
            user_id=user.pk,
            briefing_feed_id=feed.pk,
            summary_story_hash=story.story_hash,
            curated_story_hashes=curated_story_hashes,
            curated_sections=curated_sections,
            section_summaries=section_summaries,
            briefing_date=briefing_date,
            period_start=period_start or (briefing_date - datetime.timedelta(days=1)),
            frequency=frequency or "daily",
            generated_at=datetime.datetime.utcnow(),
            status="complete",
            slot=slot,
            local_date=local_date_str,
        )
        briefing.save()

    r = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    r.publish(user.username, "reload:%s" % feed.pk)

    # models.py: Only send notifications for new briefings, not updates.
    # Updates happen when a duplicate dispatch regenerates an existing slot,
    # and sending notifications again would cause duplicate emails.
    if is_new_briefing and MUserFeedNotification.feed_has_users(feed.pk) > 0:
        QueueNotifications.delay(feed.pk, 1)

    logging.debug(
        " ---> %s briefing for user %s: %s curated stories"
        % ("Updated" if existing_briefing else "Created", user.pk, len(curated_story_hashes))
    )

    return briefing, story
