"""A budget for a team's notifications. A team source is a team site's setting today (apps/team/notifications.py),
and a step 11 rule later; a person's own setting on a site outside any team is no source, and nothing here counts,
holds or cuts it.

- A team source sends at most STORIES_PER_HOUR stories at once in a clock hour (UTC). A story counts once when it is
  sent at once to anyone, however many it reaches. Past that, every story of the source is held for each recipient
  until the clock hour ends, then summarized through apps/notifications/frequency.py, which also keeps a recipient's
  own longer window.
- A push destination (an APNs or FCM token, later a Web Push endpoint) is sent at most PUSHES_PER_DESTINATION_PER_DAY
  pushes a day from team sources. Pushes past that are not sent; anything else about the send goes on.
- A team sends at most TEAM_EMAILS_PER_PERSON_PER_DAY emails a day for each person on it now, the owner included, in
  one pool for the team. A team email also counts against its recipient's own daily email limit
  (settings.MAX_EMAILS_SENT_PER_DAY_PER_USER, models.py count_email), first, so a person at their own limit takes
  nothing from the team's pool.
- A team source with more than TEAM_SEND_BATCH recipients sends a story in sub tasks of at most that many.

Redis (REDIS_STORY_HASH_POOL, beside the story claims), each with a time to live:
- notify_budget:<source>:<hour>, the stories a source sent at once in a clock hour, for 2 hours;
- notify_destination_pushes:<digest of the destination>:<day>, its pushes from team sources that day, for 2 days, and
  notify_destination_cut:<digest>:<day>, set once its pushes are cut, so that is logged once;
- notify_team_emails:<team id>:<day>, the team's emails that day, for 2 days, and notify_team_emails_cut:<team id>:<day>
  likewise.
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
# budget.py: a team's emails in a day, for each person on the team now, in one pool for the team.
TEAM_EMAILS_PER_PERSON_PER_DAY = 10
# budget.py: the most recipients one task sends a team source's story to; more are spread over sub tasks.
TEAM_SEND_BATCH = 50

HOUR_SECONDS = 60 * 60
DAY_SECONDS = 24 * HOUR_SECONDS

# budget.py: a team source: the team whose pool its emails come from, and a name of its own for its hourly count.
TeamSource = collections.namedtuple("TeamSource", ["team_id", "name"])

# budget.py: one more of a count with a limit (ARGV[1]), a story this hour or a team's email today, taken only while
# there is room; a refusal counts nothing.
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
    """The one place a team source is named: a team site's setting is team_source(team_id, "site", feed_id), and a
    step 11 rule team_source(team_id, "rule", rule_id)."""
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


def take_team_email(source):
    """Count one more email from the source's team today, only when the team's pool, as large as the team is now, has
    room for it, in one step as the story slots are taken. A refusal counts nothing, so a person who joins later in the
    day brings their whole share. Past the pool team emails stop for the day, which is logged once for the team and
    day."""
    # budget.py: apps/team/models.py is read only when a team email is sent.
    from apps.team.models import TeamMember

    day = today()
    r = _redis()
    people = TeamMember.objects.filter(team_id=source.team_id, status=TeamMember.STATUS_ACTIVE).count()
    pool = TEAM_EMAILS_PER_PERSON_PER_DAY * people
    taken = r.register_script(TAKE_SLOT_SCRIPT)(
        keys=[team_emails_key(source.team_id, day)], args=[pool, 2 * DAY_SECONDS]
    )
    if int(taken):
        return True
    if r.set(team_emails_cut_key(source.team_id, day), 1, nx=True, ex=2 * DAY_SECONDS):
        logging.info(
            " ---> ~FRTeam %s notification emails stop for today: ~SB%s~SN, %s for each of %s people"
            % (source.team_id, pool, TEAM_EMAILS_PER_PERSON_PER_DAY, people)
        )
    return False


def team_emails_spent(team_id):
    """Whether the team's email pool for today is spent: as many emails granted as the team as it is now allows."""
    # budget.py: apps/team/models.py is read only when a team's pool is asked about.
    from apps.team.models import TeamMember

    people = TeamMember.objects.filter(team_id=team_id, status=TeamMember.STATUS_ACTIVE).count()
    granted = int(_redis().get(team_emails_key(team_id, today())) or 0)
    return granted >= TEAM_EMAILS_PER_PERSON_PER_DAY * people


def destination_digest(destination, apple=False):
    """The digest a push destination is counted under."""
    return hashlib.sha256((destination.lower() if apple else destination).encode()).hexdigest()


def destination_pushes_key(digest, day):
    return "notify_destination_pushes:%s:%s" % (digest, day)


def team_emails_key(team_id, day):
    return "notify_team_emails:%s:%s" % (team_id, day)


def team_emails_cut_key(team_id, day):
    return "notify_team_emails_cut:%s:%s" % (team_id, day)


def today():
    """The day (UTC) the daily budgets count, as YYYYMMDD."""
    return time.strftime("%Y%m%d", time.gmtime(now()))


def _story_key(source, hour):
    return "notify_budget:%s:%s" % (source.name, hour)


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
