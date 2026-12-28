"""How many readers the growth prompt that invites them into Reorganize with AI reaches each day.

media/js/newsblur/reader/reader_growth_prompts.js shows the prompt to a reader whose id ends in two
digits below NEWSBLUR.Globals.organize_prompt_percent, which templates/base.html fills from
page_percent(). The share is FIRST_DAY_PERCENT on the day the rollout starts and DAILY_STEP more on
each day after, up to 100. Until a start is recorded it is 0, so nobody sees the prompt.

The rollout starts on the first UTC day a page is served with this code. That date is recorded once
in MStatistics (apps/statistics/models.py) and never moved. Staging shares production's databases,
so a staging server reads the recorded start but never records one. Local development has its own
databases and records its own.

Every page asks for the share, so a process keeps the start once it has read or recorded it, and
asks MongoDB again only while there is none. The prompt is optional and the page is not: a page
that cannot read or record the start carries 0, so nobody is shown the prompt.
"""

import datetime

from django.conf import settings
from mongoengine.errors import NotUniqueError, OperationError
from pymongo import ReadPreference
from pymongo.errors import PyMongoError

from apps.reorganize import usage
from apps.statistics.models import MStatistics
from utils import json_functions as json
from utils import log as logging

START_KEY = "reorganize_prompt_rollout_start"
FIRST_DAY_PERCENT = 1
DAILY_STEP = 2

# The start, once this process has read or recorded it. A recorded start never moves, so it is kept
# for good. A missing one is never kept, so a staging server picks up production's start once it
# is recorded.
_known_start = None


def today():
    """The UTC date now, by the clock apps/reorganize/usage.py dates runs with."""
    return usage.clock().date()


def percent_on(start, day):
    """The share of readers the prompt reaches on `day`, for a rollout that started on `start`."""
    if start is None or day < start:
        return 0
    return min(100, FIRST_DAY_PERCENT + DAILY_STEP * (day - start).days)


def page_percent():
    """Today's share, for a page. The first page served records today as the start, except on a
    staging server, which only reads it. A page that cannot read or record the start gets 0."""
    day = today()
    try:
        start = recorded_start()
        if start is None and "staging" not in settings.SERVER_NAME:
            start = record_start(day)
    except (PyMongoError, OperationError) as error:
        logging.error(" ---> Organize prompt rollout: could not read or record the start: %r" % error)
        return 0
    return percent_on(start, day)


def current_percent():
    """Today's share without recording a start, for /monitor/reorganize, which a scrape reaches
    before any page may have been served. A failure to read the start fails the scrape."""
    return percent_on(recorded_start(), today())


def recorded_start():
    """The recorded start, or None before there is one. It is kept as "YYYY-MM-DD", which
    MStatistics.get() returns as it was stored."""
    global _known_start
    if _known_start is None:
        value = MStatistics.get(START_KEY)
        if value:
            _known_start = datetime.date.fromisoformat(value)
    return _known_start


def record_start(day):
    """Record `day` as the start unless one is recorded already, and return the start recorded. Of
    two pages that both found none, the first to insert its day keeps it."""
    global _known_start
    try:
        MStatistics.objects(key=START_KEY).update_one(set_on_insert__value=day.isoformat(), upsert=True)
    except NotUniqueError:
        # The other page inserted the start between this one finding none and inserting its own.
        pass
    stored = MStatistics.objects(key=START_KEY).read_preference(ReadPreference.PRIMARY).first()
    _known_start = datetime.date.fromisoformat(stored.value)
    return _known_start


def forget_start():
    """Forget the start this process keeps, so the next read asks MongoDB again. Tests call it
    between cases, since each case removes the recorded start from the test MongoDB."""
    global _known_start
    _known_start = None


# The profile preference that says when the prompt was shown, or made moot by the reader opening
# Reorganize with AI, as the web's record_organize_seen in
# media/js/newsblur/reader/reader_growth_prompts.js saves it: Date.now() as a string, as
# set_preference in apps/profile/views.py stores whatever it is posted.
PROMPT_PREFERENCE = "growth_prompt_organize_shown"
# Sites a reader follows, muted ones left out, before the prompt shows (MIN_FEEDS_FOR_ORGANIZE in
# reader_growth_prompts.js).
MIN_FEEDS_FOR_PROMPT = 20

# How many times record_prompt_seen() reads and writes the preferences again when another request
# wrote them in between. The prompt is only shown again if every attempt loses a race.
PREFERENCE_WRITE_ATTEMPTS = 5


def prompt_due(user, feed_count=None):
    """Whether the iOS and Android apps should show the prompt, as the web's organize_prompt_due()
    decides it: the reader's id ends in two digits below today's share (page_percent()), the prompt
    was never shown nor made moot (PROMPT_PREFERENCE), and they follow MIN_FEEDS_FOR_PROMPT sites or
    more, muted ones left out. `feed_count` is how many active subscriptions they have, counted here
    when the caller doesn't know (active_count())."""
    if user.pk % 100 >= page_percent():
        return False
    if _preferences(user).get(PROMPT_PREFERENCE):
        return False
    if feed_count is None:
        from apps.reader.models import UserSubscription

        feed_count = UserSubscription.objects.filter(user=user, active=True).count()
    return feed_count >= MIN_FEEDS_FOR_PROMPT


def active_count(feeds):
    """How many of the sites in a /reader/feeds answer (apps/reader/views.py load_feeds and
    load_feeds_flat), {feed id: canonical subscription}, are active, the count prompt_due() takes.
    The flat form leaves muted sites out of `feeds` and the other form keeps them, marked inactive."""
    return sum(1 for feed in feeds.values() if feed.get("active"))


def record_prompt_seen(user):
    """Save PROMPT_PREFERENCE, unless it is saved already, once the prompt is on screen in an app or
    the reader opens Reorganize with AI on any client, which makes the prompt moot."""
    from apps.profile.models import Profile

    profile = user.profile
    if _preferences(user).get(PROMPT_PREFERENCE):
        return
    now = usage.clock().replace(tzinfo=datetime.timezone.utc)
    seen = str(int(now.timestamp() * 1000))
    # rollout.py adds its one key to the preferences as stored, and writes them only if nothing else
    # wrote them since they were read, so a setting the reader saves meanwhile (/profile/set_preference
    # writes the whole field too) is kept rather than replaced by an older copy.
    for _ in range(PREFERENCE_WRITE_ATTEMPTS):
        stored = Profile.objects.filter(pk=profile.pk).values_list("preferences", flat=True).first()
        preferences = _decode_preferences(stored)
        if not preferences.get(PROMPT_PREFERENCE):
            preferences[PROMPT_PREFERENCE] = seen
            if not Profile.objects.filter(pk=profile.pk, preferences=stored).update(
                preferences=json.encode(preferences)
            ):
                continue
        profile.preferences = json.encode(preferences)
        return


def _preferences(user):
    return _decode_preferences(user.profile.preferences)


def _decode_preferences(encoded):
    try:
        preferences = json.decode(encoded or "{}")
    except ValueError:
        return {}
    return preferences if isinstance(preferences, dict) else {}
