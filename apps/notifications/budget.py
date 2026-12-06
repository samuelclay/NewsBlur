"""A budget for what a team sends from one source to everyone it reaches, a team's notification rule (team_source).
Every MUserFeedNotification is one person's own setting, on a team site too (apps/team/notifications.py), so no
setting is a source, and nothing here counts, holds or cuts one.

- A team source sends at most STORIES_PER_HOUR stories at once in a clock hour (UTC). A story counts once when it is
  sent at once to anyone, however many it reaches. Past that, every story of the source is held for each recipient
  until the clock hour ends (apps/notifications/frequency.py hold_until), then summarized, a recipient's own longer
  window kept.
- A push destination (an APNs or FCM token, or a Web Push endpoint) is sent at most PUSHES_PER_DESTINATION_PER_DAY
  pushes a day from team sources. Pushes past that are not sent; anything else about the send goes on.
- Nothing here bounds email: a person's notification emails, from a team or not, are bounded only by their own daily
  limit (settings.MAX_EMAILS_SENT_PER_DAY_PER_USER, models.py count_email).

Redis (REDIS_STORY_HASH_POOL, beside the story claims), each with a time to live:
- notify_budget:<source>:<hour>, the stories a source sent at once in a clock hour, for 2 hours;
- notify_destination_pushes:<digest of the destination>:<day>, its pushes from team sources that day, for 2 days, and
  notify_destination_cut:<digest>:<day>, set once its pushes are cut, so that is logged once.
A destination is never a key as it is: its digest is. A Redis failure raises in the sender, as the claims do, so
nothing is counted as sent that was not."""

import collections
import hashlib
import time

import redis
from django.conf import settings

from utils import log as logging

# budget.py: the stories one team source sends at once in a clock hour; the rest of the hour waits for one summary.
STORIES_PER_HOUR = 12
# budget.py: the pushes from team sources one push destination is sent in a day.
PUSHES_PER_DESTINATION_PER_DAY = 200

HOUR_SECONDS = 60 * 60
DAY_SECONDS = 24 * HOUR_SECONDS

# budget.py: a team source: the team it sends for, and a name of its own for its hourly count.
TeamSource = collections.namedtuple("TeamSource", ["team_id", "name"])

# budget.py: one more of a count with a limit (ARGV[1]), a story this hour, taken only while there is room; a refusal
# counts nothing.
TAKE_SLOT_SCRIPT = """
local used = tonumber(redis.call('GET', KEYS[1]) or '0')
if used >= tonumber(ARGV[1]) then
    return 0
end
redis.call('INCR', KEYS[1])
redis.call('EXPIRE', KEYS[1], ARGV[2])
return 1
"""


def now():
    """The time the budget's hours and days are measured in, as a Unix time."""
    return time.time()


def team_source(team_id, kind, key):
    """The one place a team source is named: a team's notification rule is team_source(team_id, "rule", rule_id)."""
    return TeamSource(team_id, "team:%s:%s:%s" % (team_id, kind, key))


def hour_start(at=None):
    """The start of the clock hour (UTC) `at` is in, now by default, as a Unix time."""
    at = now() if at is None else at
    return int(at // HOUR_SECONDS * HOUR_SECONDS)


def take_story_slot(source):
    """Count one more story sent at once this hour for the source, if the hour has room. Returns the hour it was
    counted in, to give it back with (give_back_story_slot), or None when the hour's budget is spent."""
    hour = hour_start()
    taken = _redis().register_script(TAKE_SLOT_SCRIPT)(
        keys=[_story_key(source, hour)], args=[STORIES_PER_HOUR, 2 * HOUR_SECONDS]
    )
    return hour if int(taken) else None


def give_back_story_slot(source, hour):
    """Give back a slot that a story took but did not use: it was sent at once to nobody."""
    r = _redis()
    if int(r.decr(_story_key(source, hour))) < 0:
        r.set(_story_key(source, hour), 0, ex=2 * HOUR_SECONDS)


def take_destination_push(destination, user, apple=False):
    """Count one more push from a team source to a push destination today, and whether it may still go. An Apple
    token is counted whatever its case. Past the day's budget the push is not sent, and that is logged once for the
    destination and day."""
    digest = destination_digest(destination, apple=apple)
    day = today()
    r = _redis()
    pushes = r.incr(destination_pushes_key(digest, day))
    r.expire(destination_pushes_key(digest, day), 2 * DAY_SECONDS)
    if pushes <= PUSHES_PER_DESTINATION_PER_DAY:
        return True
    if r.set("notify_destination_cut:%s:%s" % (digest, day), 1, nx=True, ex=2 * DAY_SECONDS):
        logging.user(
            user,
            "~BM~FRTeam notifications to a push destination stop for today: ~SB%s pushes~SN (%s)"
            % (PUSHES_PER_DESTINATION_PER_DAY, digest[:12]),
        )
    return False


def destination_digest(destination, apple=False):
    """The digest a push destination is counted under."""
    return hashlib.sha256((destination.lower() if apple else destination).encode()).hexdigest()


def destination_pushes_key(digest, day):
    return "notify_destination_pushes:%s:%s" % (digest, day)


def today():
    """The day (UTC) the daily budgets count, as YYYYMMDD."""
    return time.strftime("%Y%m%d", time.gmtime(now()))


def _story_key(source, hour):
    return "notify_budget:%s:%s" % (source.name, hour)


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
