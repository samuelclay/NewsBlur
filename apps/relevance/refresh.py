"""When a relevance profile is rebuilt (apps/relevance/builder.py refresh_profile), always by a task and never inside a
web request.

A press asks for a rebuild with one Redis command (request_refresh), and so does a collection of reads, saves and
shares that changed what a profile learns from. A request waits in a sorted set (RLVr) scored with when it is due,
REFRESH_DEBOUNCE_SECONDS after the first request of a burst: a later request while one waits leaves it as it is, so
however many presses come in that time they end as one rebuild. A task every minute takes the requests that are due
and queues a rebuild for each (apps/relevance/tasks.py, queue_due_refreshes). A request made while that rebuild runs
waits again for the next one, so nothing pressed is left out.

A request leaves for good only once its rebuild is queued. The minute's run moves the due requests, in one step, to
a second sorted set (RLVq) scored with when it took them, queues their rebuilds one by one, and then, in one more
step, drops the ones it queued and puts back as due the one whose queuing failed and every one after it, for the next
minute's run. A request made again meanwhile is a new request in RLVr and stays there. Two runs at once never take the
same request, since taking one moves it; a run that stops between taking requests and settling them leaves them in
RLVq, and the first run QUEUING_SECONDS later takes them again, so a rebuild queued just before such a stop is queued
once more, which its lease and its fingerprint make a rebuild that changes nothing (apps/relevance/builder.py).

Every night each profile used in the last USED_DAYS days is rebuilt too, found in pages of the profiles by when they
were last used (profiles_used_since), never by going through accounts. A profile is used by a press, by a
contribution reaching it, and by a list opened in relevance order (mark_profile_used)."""

import datetime
import time

from mongoengine.errors import NotUniqueError
from mongoengine.queryset.visitor import Q

from apps.relevance.access import RelevanceProfileKey
from apps.relevance.models import (
    QUEUING_REFRESHES_KEY,
    REFRESH_REQUESTS_KEY,
    MRelevanceProfile,
    is_stored_scope,
    profile_member,
    relevance_redis,
)
from utils import log as logging

REFRESH_DEBOUNCE_SECONDS = 30
# refresh.py: how many due requests one run of the minute's task takes. The rest are due on the next run.
DUE_REFRESHES_BATCH = 1000
# refresh.py: how long a request taken to be queued waits in RLVq before a later run takes it again, for a run that
# stopped before it settled what it took. Queuing a full batch takes seconds.
QUEUING_SECONDS = 5 * 60

# refresh.py: take up to ARGV[2] requests at ARGV[1], now: first those a run took before ARGV[3] and never settled,
# then the due requests of RLVr (KEYS[1]) that no run is queuing, each moved to RLVq (KEYS[2]) scored with now.
TAKE_SCRIPT = """
local taken = {}
local limit = tonumber(ARGV[2])
for _, member in ipairs(redis.call('ZRANGEBYSCORE', KEYS[2], '-inf', ARGV[3], 'LIMIT', 0, limit)) do
  redis.call('ZADD', KEYS[2], ARGV[1], member)
  taken[#taken + 1] = member
end
if #taken < limit then
  for _, member in ipairs(redis.call('ZRANGEBYSCORE', KEYS[1], '-inf', ARGV[1], 'LIMIT', 0, limit - #taken)) do
    if not redis.call('ZSCORE', KEYS[2], member) then
      redis.call('ZREM', KEYS[1], member)
      redis.call('ZADD', KEYS[2], ARGV[1], member)
      taken[#taken + 1] = member
    end
  end
end
return taken
"""
# refresh.py: settle what a run took at ARGV[1]: the first ARGV[2] members after them were queued and leave RLVq
# (KEYS[2]), the rest leave it and go back to RLVr (KEYS[1]) due at ARGV[1], unless a request there is due sooner.
# A member a later run has taken since is that run's to settle.
SETTLE_SCRIPT = """
local taken_at = tonumber(ARGV[1])
local queued = tonumber(ARGV[2])
for place = 3, #ARGV do
  local member = ARGV[place]
  local taken = redis.call('ZSCORE', KEYS[2], member)
  if taken and tonumber(taken) == taken_at then
    redis.call('ZREM', KEYS[2], member)
    if place > queued + 2 then
      local due = redis.call('ZSCORE', KEYS[1], member)
      if not due or tonumber(due) > taken_at then
        redis.call('ZADD', KEYS[1], ARGV[1], member)
      end
    end
  end
end
return 1
"""
# refresh.py: a profile used within this many days is rebuilt every night.
USED_DAYS = 30
# refresh.py: how many profiles the nightly task reads from Mongo at a time.
USED_PROFILES_BATCH = 500
# refresh.py: the sorted sets of rebuild requests, waiting and being queued. Rescorings (apps/relevance/rescoring.py)
# wait and are queued the same way, in sets of their own.
REFRESH_KEYS = (REFRESH_REQUESTS_KEY, QUEUING_REFRESHES_KEY)


def request_refresh(key, now=None, pipeline=None):
    """Ask for a rebuild of the profile key, due REFRESH_DEBOUNCE_SECONDS from now, unless one is already waiting, in
    one Redis command, sent at once or, with pipeline, in that pipeline's round trip (apps/relevance/moves.py).
    """
    now = time.time() if now is None else now
    (pipeline if pipeline is not None else relevance_redis()).zadd(
        REFRESH_REQUESTS_KEY, {profile_member(*key): now + REFRESH_DEBOUNCE_SECONDS}, nx=True
    )


def take_due_refreshes(now=None, limit=DUE_REFRESHES_BATCH, keys=REFRESH_KEYS):
    """(when they were taken, [(member, its RelevanceProfileKey, or None for a member no code writes)]) of the
    requests whose rebuild is due and those a run took QUEUING_SECONDS ago and never settled, at most limit, moved to
    RLVq in one step, so two runs at once never take one request. Each must be settled (settle_refreshes). keys are
    the sorted sets of requests waiting and being queued, a rebuild's unless a caller names another kind's."""
    now = time.time() if now is None else now
    r = relevance_redis()
    take = r.register_script(TAKE_SCRIPT)
    members = take(keys=list(keys), args=[now, limit, now - QUEUING_SECONDS])
    taken = []
    for member in members:
        account_id, _, scope = member.partition(":")
        key = (
            RelevanceProfileKey(int(account_id), scope)
            if account_id.isdigit() and is_stored_scope(scope)
            else None
        )
        taken.append((member, key))
    return now, taken


def settle_refreshes(taken_at, queued, left, keys=REFRESH_KEYS):
    """Settle the requests taken at taken_at, in one step: those whose rebuild was queued, and the members no code
    writes, which nothing would ever queue, leave RLVq for good, and those left go back to RLVr due at taken_at,
    unless a request made since is due sooner. keys as take_due_refreshes takes them."""
    if not (queued or left):
        return
    settle = relevance_redis().register_script(SETTLE_SCRIPT)
    settle(
        keys=list(keys),
        args=[taken_at, len(queued)] + list(queued) + list(left),
    )


def queue_due_refreshes(queue, now=None, limit=DUE_REFRESHES_BATCH, keys=REFRESH_KEYS):
    """Queue a rebuild with queue(key) for each profile whose rebuild is due (take_due_refreshes), in the order they
    fell due, and return their RelevanceProfileKeys. When queue raises, the broker away or the like, that request and
    every one after it go back to the requests for the next run (settle_refreshes), and what was raised is logged and
    not raised, so the beat that runs this goes on. keys as take_due_refreshes takes them: a rescoring's are queued
    the same way (apps/relevance/rescoring.py)."""
    taken_at, taken = take_due_refreshes(now, limit, keys)
    queued_members, queued_keys, left = [], [], []
    for place, (member, key) in enumerate(taken):
        if key is None:
            queued_members.append(member)
            continue
        try:
            queue(key)
        except Exception as e:
            # refresh.py: whatever queuing raises depends on the broker, and every failure is the same here: this
            # request and the ones after it wait for the next run.
            logging.debug(
                " ***> ~FRRelevance rebuilds not queued, %s left for the next run: %r"
                % (len(taken) - place, e)
            )
            left = [member for member, _ in taken[place:]]
            break
        queued_members.append(member)
        queued_keys.append(key)
    settle_refreshes(taken_at, queued_members, left, keys)
    return queued_keys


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
