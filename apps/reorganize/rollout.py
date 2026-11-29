"""How many readers the growth prompt that invites them into Reorganize with AI reaches each day.

media/js/newsblur/reader/reader_growth_prompts.js shows the prompt to a reader whose id ends in two
digits below NEWSBLUR.Globals.organize_prompt_percent, which templates/base.html fills from
page_percent(). The share is FIRST_DAY_PERCENT on the day the rollout starts and DAILY_STEP more on
each day after, up to 100. Until a start is recorded it is 0, so nobody sees the prompt.

The rollout starts on the first UTC day a page is served with this code. That date is recorded once
in MStatistics (apps/statistics/models.py) and never moved. Staging shares production's databases,
so a staging server reads the recorded start but never records one. Local development has its own
databases and records its own.
"""

import datetime

from django.conf import settings
from mongoengine.errors import NotUniqueError
from pymongo import ReadPreference

from apps.reorganize import usage
from apps.statistics.models import MStatistics

START_KEY = "reorganize_prompt_rollout_start"
FIRST_DAY_PERCENT = 1
DAILY_STEP = 2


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
    staging server, which only reads it."""
    day = today()
    start = recorded_start()
    if start is None and "staging" not in settings.SERVER_NAME:
        start = record_start(day)
    return percent_on(start, day)


def current_percent():
    """Today's share without recording a start, for /monitor/reorganize, which a scrape reaches
    before any page may have been served."""
    return percent_on(recorded_start(), today())


def recorded_start():
    """The recorded start, or None before there is one. It is kept as "YYYY-MM-DD", which
    MStatistics.get() returns as it was stored."""
    value = MStatistics.get(START_KEY)
    return datetime.date.fromisoformat(value) if value else None


def record_start(day):
    """Record `day` as the start unless one is recorded already, and return the start recorded. Of
    two pages that both found none, the first to insert its day keeps it."""
    try:
        MStatistics.objects(key=START_KEY).update_one(set_on_insert__value=day.isoformat(), upsert=True)
    except NotUniqueError:
        # The other page inserted the start between this one finding none and inserting its own.
        pass
    stored = MStatistics.objects(key=START_KEY).read_preference(ReadPreference.PRIMARY).first()
    return datetime.date.fromisoformat(stored.value)
