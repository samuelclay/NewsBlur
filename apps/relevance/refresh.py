"""When a relevance profile is rebuilt (apps/relevance/builder.py refresh_profile), always by a task and never inside a
web request.

A press asks for a rebuild with one Redis command (request_refresh), and so does a collection of reads, saves and
shares that changed what a profile learns from. A request waits in a sorted set (RLVr) scored with when it is due,
REFRESH_DEBOUNCE_SECONDS after the first request of a burst: a later request while one waits leaves it as it is, so
however many presses come in that time they end as one rebuild. A task every minute takes the requests that are due
and queues a rebuild for each (apps/relevance/tasks.py). A request made while that rebuild runs waits again for the
next one, so nothing pressed is left out.

Every night each profile used in the last USED_DAYS days is rebuilt too, found in pages of the profiles by when they
were last used (profiles_used_since), never by going through accounts. A profile is used by a press, by a
contribution reaching it, and by a list opened in relevance order (mark_profile_used)."""

import datetime
import time

from mongoengine.errors import NotUniqueError
from mongoengine.queryset.visitor import Q

from apps.relevance.access import RelevanceProfileKey
from apps.relevance.models import (
    REFRESH_REQUESTS_KEY,
    MRelevanceProfile,
    is_stored_scope,
    profile_member,
    relevance_redis,
)

REFRESH_DEBOUNCE_SECONDS = 30
# refresh.py: how many due requests one run of the minute's task takes. The rest are due on the next run.
DUE_REFRESHES_BATCH = 1000
# refresh.py: a profile used within this many days is rebuilt every night.
USED_DAYS = 30
# refresh.py: how many profiles the nightly task reads from Mongo at a time.
USED_PROFILES_BATCH = 500


def request_refresh(key, now=None):
    """Ask for a rebuild of the profile key, due REFRESH_DEBOUNCE_SECONDS from now, unless one is already waiting, in
    one Redis command."""
    now = time.time() if now is None else now
    relevance_redis().zadd(
        REFRESH_REQUESTS_KEY, {profile_member(*key): now + REFRESH_DEBOUNCE_SECONDS}, nx=True
    )


def take_due_refreshes(now=None, limit=DUE_REFRESHES_BATCH):
    """The profiles whose rebuild is due, as RelevanceProfileKeys, each taken out of the requests as it is returned,
    so two runs at once never both return one."""
    now = time.time() if now is None else now
    r = relevance_redis()
    keys = []
    for member in r.zrangebyscore(REFRESH_REQUESTS_KEY, "-inf", now, start=0, num=limit):
        if not r.zrem(REFRESH_REQUESTS_KEY, member):
            continue
        account_id, _, scope = member.partition(":")
        if account_id.isdigit() and is_stored_scope(scope):
            keys.append(RelevanceProfileKey(int(account_id), scope))
    return keys


def mark_profile_used(key, now=None):
    """Count the profile key as used now, making it if it doesn't exist yet. Its nightly rebuilds go on for USED_DAYS
    days from now."""
    now = now or datetime.datetime.utcnow()
    profiles = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
    try:
        profiles.update_one(upsert=True, set__used_date=now, set_on_insert__created_date=now)
    except NotUniqueError:
        # refresh.py: another use made the profile a moment ago, so this one only updates it.
        profiles.update_one(set__used_date=now)


def profiles_used_since(since, until=None, batch=None):
    """The profiles last used between since and until (now when not given), as RelevanceProfileKeys, in the order they
    were used, read batch (USED_PROFILES_BATCH unless given) at a time from the index on when they were used.
    """
    until = until or datetime.datetime.utcnow()
    batch = batch or USED_PROFILES_BATCH
    used = MRelevanceProfile.objects(used_date__gte=since, used_date__lte=until)
    after = None
    while True:
        page = used
        if after:
            page = page.filter(Q(used_date__gt=after[0]) | Q(used_date=after[0], id__gt=after[1]))
        rows = list(page.order_by("used_date", "id").only("id", "account_id", "scope", "used_date")[:batch])
        for row in rows:
            yield RelevanceProfileKey(row.account_id, row.scope)
        if len(rows) < batch:
            return
        after = (rows[-1].used_date, rows[-1].id)
