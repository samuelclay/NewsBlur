"""A site's notification frequency, honored as a summary per window (MUserFeedNotification.frequency).

`immediately`, and a setting with no frequency stored, send every story at once as they always have, and nothing here
runs for them. Any other frequency opens a window of its length with the first story of a quiet window, which is sent
at once. Every story that passes the same test while the window is open is held instead of sent, and when the window
ends FlushHeldNotifications (tasks.py, every 5 minutes) sends each channel one summary of what is held: "5 new stories"
under the site's title, one email listing them, or the story itself when only one is left. A summary that some channel
handed over, to a push service that took it, to the open tabs or to the mailer, opens the next window, measured from
when its pair was finished; a pair where nothing could be handed over keeps no window, so its next story comes at
once.

The rules, each kept here:
- Each person has their own window and held stories for each setting that reaches them, so a pair is (recipient,
  site, the source of the setting). A setting is its holder's own and reaches only them, so its source is the
  recipient's own user id, on a team site too (apps/team/notifications.py). A team's notification rule is a source of
  its own for each person it reaches, r<rule id> (rule_source), with the rule's "how often" as its frequency and the
  channels it sends that person after their choices as its channels (apps/team/notify_send.py). A team channel a rule
  posts to has a pair of its own, c<channel id>:<site>:r<rule id> (channel_recipient), whose window's stories are
  posted to the channel in one summary (_post_channel_summary). A pair whose source is anything else reaches nobody, and is dropped with what it held when it is taken (_pair_parts, _delivery), so a
  source this release does not know never stops the run.
- The count is every story held, kept apart from the newest HELD_KEPT hashes the summary is made from.
- When the window ends, a held story the recipient has read is left out, by the reader's own read check of their
  read state of the site (apps/reader/models.py UserSubscription.unread_story_hashes_for_story_hashes, which serves
  a team site's shared and personal read modes). The stories past the kept ones are counted only beside a kept
  story still to send, since nothing can tell whether they were read.
- Holding a story claims nothing, so a classifier notification of it still goes out at once
  (MUserClassifierNotification.push_classifier_notifications). A summary claims each of its stories on its channel
  before it is sent, through the claims both share (story_notified keys), so a story already sent or being sent on
  that channel is left out; the stories it handed over are marked sent, and kept marked through SENT_MARK_SECONDS, so
  no notification of one goes on that channel again, and a summary that handed nothing over releases its claims.
- When the window ends, what changed since a story was held is honored: a channel turned off, the setting removed,
  or nothing holding the site for the recipient any more, their own subscription gone or a team site no longer one they
  see. For a rule's pair: the rule removed or no longer reaching them, their choices, or their team lapsed
  (apps/team/notify_send.py rule_delivery). Then nothing is sent and what was held is dropped.
- A due pair is taken by one run of the task only (TAKE_SCRIPT leases it under a token, for LEASE_SECONDS from when
  that pair is taken), however many runs overlap, and only the run that still holds the lease finishes it. Its batch
  is frozen when it is first leased, so stories that arrive afterwards wait for the next batch. A run that dies
  after taking a pair leaves the lease to run out: the pair is then due again, and the next run sends the frozen
  batch to the channels the dead one had not finished (each finished channel is recorded as it is sent, only while
  the run still holds the lease, so a slow run never marks a later batch's channel finished). A channel sent in the
  moment between its send and that record is sent a second time; that is the price of never losing a summary
  silently. A channel's claims, and then its marks, each take one round trip, however many stories it has. A pair
  whose sending fails is reported and left leased, and the run goes on with the next pair.
- A summary an email limit refused is dropped with its batch, as every channel tried is: the day's limit is the
  reader's protection, and the stories are still unread in the reader.
- A team source past its hour's budget (apps/notifications/budget.py) holds a story for each recipient until the
  clock hour ends (hold_until): the pair is due no sooner than that and no sooner than its own window's end, and is
  never taken before the hour ends, whatever else made it due. Its summary is then sent as any other.

Redis (REDIS_STORY_HASH_POOL, beside the story claims), each per pair "<recipient>:<site>:<source>":
- notify_window:<pair>, the end of the open window, living as long as the window;
- notify_held:<pair>, the newest HELD_KEPT held story hashes, scored by story date;
- notify_held_count:<pair>, how many stories were held in all;
- notify_flush_done:<pair>, the channels a run has finished, while a summary is being sent;
- notify_taking:<pair> and notify_taking_count:<pair>, the batch frozen when the pair was first leased, until a run
  finishes it, and notify_lease:<pair>, the token of the run that holds the lease, living as long as the lease;
- notify_held_until:<pair>, the end of the clock hour a team's budget held a story for, which no run takes the pair
  before, living as long as the held stories;
- FLUSH_KEY, every pair with something held, scored by when it is due: its window's end, or the end of the lease of
  the run sending it."""

import html
import time
import uuid

import redis
from django.conf import settings
from django.contrib.auth.models import User
from sentry_sdk import capture_exception

from apps.notifications.models import (
    MUserClassifierNotification,
    MUserFeedNotification,
    NotificationFrequency,
)
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import site_accounts
from apps.team.notifications import holding_subscription, sending_subscription
from utils import log as logging

WINDOW_SECONDS = {
    NotificationFrequency.min_15: 15 * 60,
    NotificationFrequency.hour_1: 60 * 60,
    NotificationFrequency.hour_6: 6 * 60 * 60,
    NotificationFrequency.hour_12: 12 * 60 * 60,
    NotificationFrequency.hour_24: 24 * 60 * 60,
}
# frequency.py: the newest held stories a summary is made from, and the most an email lists.
HELD_KEPT = 20
# frequency.py: how long held stories outlive their window when no run of the task comes to send them.
HELD_GRACE_SECONDS = 2 * 24 * 60 * 60
# frequency.py: how long a run has to send a pair before the pair is due again for another run.
LEASE_SECONDS = 30 * 60
# frequency.py: how long a story stays marked sent on a channel (models.py MUserClassifierNotification.story_sent_ttl):
# through the longest window and the time a late run may still take its summary, so a story a classifier notification
# sent early in a daily window is still known as sent when that window's summary is made.
SENT_MARK_SECONDS = max(WINDOW_SECONDS.values()) + HELD_GRACE_SECONDS + LEASE_SECONDS
# frequency.py: the most pairs one run takes; the rest wait for the next run, 5 minutes later.
FLUSH_BATCH = 500
FLUSH_KEY = "notify_flush"
# frequency.py: what a team rule's source starts with, before the rule's id (rule_source).
RULE_SOURCE_PREFIX = "r"
# frequency.py: what a team channel's place as a pair's recipient starts with, before the channel's id
# (channel_recipient). A channel's pair is c<channel id>:<site>:r<rule id>, its stories held for the rule's window or
# the clock hour and posted in one summary (apps/team/notify_send.py); its "channel" in a run's finished set is
# CHANNEL_POST.
CHANNEL_PREFIX = "c"
CHANNEL_POST = "post"

# frequency.py: a story either opens a quiet window, to be sent at once (0), or is held in the open one (1). A pair
# waiting for its summary holds whatever arrives until its summary is sent, so nothing slips between a window's end
# and the run that sends it.
HOLD_SCRIPT = """
local due = redis.call('ZSCORE', KEYS[4], ARGV[1])
local window_end = redis.call('GET', KEYS[1])
local now = tonumber(ARGV[4])
if not due and not (window_end and tonumber(window_end) > now) then
    redis.call('SET', KEYS[1], now + tonumber(ARGV[5]), 'EX', ARGV[5])
    return 0
end
if redis.call('ZADD', KEYS[2], 'NX', ARGV[3], ARGV[2]) == 1 then
    redis.call('INCR', KEYS[3])
end
redis.call('ZREMRANGEBYRANK', KEYS[2], 0, -(tonumber(ARGV[6]) + 1))
redis.call('EXPIRE', KEYS[2], ARGV[7])
redis.call('EXPIRE', KEYS[3], ARGV[7])
if not due then
    redis.call('ZADD', KEYS[4], window_end, ARGV[1])
end
return 1
"""

# frequency.py: a story a team's budget holds until the clock hour ends (ARGV[4]), whatever the pair's window: the pair
# is due no sooner than the hour's end, its own window's end or when it was due already, and is not taken before the
# hour's end.
BUDGET_HOLD_SCRIPT = """
local hour_end = tonumber(ARGV[4])
local due = hour_end
local window_end = redis.call('GET', KEYS[5])
if window_end and tonumber(window_end) > due then
    due = tonumber(window_end)
end
local pending = redis.call('ZSCORE', KEYS[3], ARGV[1])
if pending and tonumber(pending) > due then
    due = tonumber(pending)
end
if redis.call('ZADD', KEYS[1], 'NX', ARGV[3], ARGV[2]) == 1 then
    redis.call('INCR', KEYS[2])
end
redis.call('ZREMRANGEBYRANK', KEYS[1], 0, -(tonumber(ARGV[5]) + 1))
redis.call('EXPIRE', KEYS[1], ARGV[6])
redis.call('EXPIRE', KEYS[2], ARGV[6])
redis.call('ZADD', KEYS[3], due, ARGV[1])
local held_until = redis.call('GET', KEYS[4])
if not held_until or tonumber(held_until) < hour_end then
    redis.call('SET', KEYS[4], hour_end, 'EX', ARGV[6])
end
return 1
"""

# frequency.py: a due pair is leased to this run under its own token, measured from now, and its batch is frozen the
# first time it is leased: what is held and its count move aside, so stories that arrive afterwards are held for the
# next batch, and a run that takes the pair after a dead one finds the same batch. Nothing for a pair that is not due,
# that another run has leased, or that a team's budget holds until a later hour's end, which it is made due at.
TAKE_SCRIPT = """
local now = tonumber(ARGV[2])
local due = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not due or tonumber(due) > now then
    return false
end
local held_until = redis.call('GET', KEYS[5])
if held_until and tonumber(held_until) > now then
    redis.call('ZADD', KEYS[1], held_until, ARGV[1])
    return false
end
redis.call('ZADD', KEYS[1], now + tonumber(ARGV[3]), ARGV[1])
redis.call('SET', KEYS[8], ARGV[4], 'EX', ARGV[3])
if redis.call('EXISTS', KEYS[6]) == 0 then
    if redis.call('EXISTS', KEYS[2]) == 1 then
        redis.call('RENAME', KEYS[2], KEYS[6])
    end
    if redis.call('EXISTS', KEYS[3]) == 1 then
        redis.call('RENAME', KEYS[3], KEYS[7])
    end
    redis.call('EXPIRE', KEYS[6], ARGV[5])
    redis.call('EXPIRE', KEYS[7], ARGV[5])
end
local hashes = redis.call('ZREVRANGE', KEYS[6], 0, -1)
local count = redis.call('GET', KEYS[7]) or '0'
local done = redis.call('SMEMBERS', KEYS[4])
return {count, hashes, done}
"""

# frequency.py: only the run that still holds the pair's lease finishes it: its batch is gone, and the next window
# opens from now when something was handed over. Stories held since the batch was frozen stay, due when that window
# ends, or at once when nothing was handed over. -1 for a run whose lease another run holds now.
FINISH_SCRIPT = """
if redis.call('GET', KEYS[8]) ~= ARGV[5] then
    return -1
end
redis.call('DEL', KEYS[6], KEYS[7], KEYS[4], KEYS[8])
local now = tonumber(ARGV[2])
local length = tonumber(ARGV[3])
local opened = ARGV[4] == '1' and length > 0
if opened then
    redis.call('SET', KEYS[5], now + length, 'EX', length)
end
if redis.call('ZCARD', KEYS[2]) == 0 then
    redis.call('DEL', KEYS[2], KEYS[3])
    redis.call('ZREM', KEYS[1], ARGV[1])
    return 0
end
if opened then
    redis.call('ZADD', KEYS[1], now + length, ARGV[1])
else
    redis.call('ZADD', KEYS[1], now, ARGV[1])
end
return 1
"""

# frequency.py: a channel a run sent is recorded finished (ARGV[2] into KEYS[2]) only while the run, its token ARGV[1],
# still holds the pair's lease (KEYS[1]). 0 for a run whose lease another run holds now, or that ran out.
RECORD_DONE_SCRIPT = """
if redis.call('GET', KEYS[1]) ~= ARGV[1] then
    return 0
end
redis.call('SADD', KEYS[2], ARGV[2])
redis.call('EXPIRE', KEYS[2], ARGV[3])
return 1
"""


class ChannelSendFailed(Exception):
    """frequency.py: sending one channel of a pair failed (_send); the failure itself is its __cause__."""

    def __init__(self, channel):
        super().__init__(channel)
        self.channel = channel


def now():
    """The time windows are measured in, as a Unix time."""
    return time.time()


def window_seconds(setting):
    """How long a window of this setting's frequency lasts: 0 for immediately and for no frequency stored."""
    return WINDOW_SECONDS.get(setting.frequency, 0)


def holds_story(setting, story, source):
    """Whether a story that passed the setting's test is held for the window's summary rather than sent now. setting
    is the one reaching its recipient, setting.user_id, and source the source of its pair (pair_name). A story that
    opens a quiet window is not held: it is sent at once, as every story of a setting sent immediately is."""
    length = window_seconds(setting)
    if not length:
        return False
    held = _redis().register_script(HOLD_SCRIPT)(**_window_hold(setting, story, source, length))
    return bool(int(held))


def hold_until(setting, story, source, until):
    """Hold a story that passed the setting's test for its recipient until `until`, the end of the clock hour a team's
    budget is spent for (apps/notifications/budget.py), however the setting's frequency would send it. setting and
    source are as holds_story takes them."""
    _redis().register_script(BUDGET_HOLD_SCRIPT)(**_hour_hold(setting, story, source, until))


def hold_stories(window_holds=(), hour_holds=(), until=None, timed_holds=()):
    """holds_story for each (setting, story, source) of window_holds, hold_until `until` for each of hour_holds, and
    hold_until per-item `item_until` for each (setting, story, source, item_until) of timed_holds, all in one round
    trip to Redis, for a sender of a story to many people (apps/team/notify_send.py). Returns whether each of
    window_holds is held, in their order."""
    r = _redis()
    pipe = r.pipeline(transaction=False)
    hold = r.register_script(HOLD_SCRIPT)
    hold_for_hour = r.register_script(BUDGET_HOLD_SCRIPT)
    lengths = [window_seconds(setting) for setting, _, _ in window_holds]
    for (setting, story, source), length in zip(window_holds, lengths):
        if length:
            hold(**_window_hold(setting, story, source, length), client=pipe)
    for setting, story, source in hour_holds:
        hold_for_hour(**_hour_hold(setting, story, source, until), client=pipe)
    for setting, story, source, item_until in timed_holds:
        hold_for_hour(**_hour_hold(setting, story, source, item_until), client=pipe)
    results = iter(pipe.execute() if any(lengths) or hour_holds or timed_holds else [])
    return [bool(int(next(results))) if length else False for length in lengths]


def _window_hold(setting, story, source, length):
    """HOLD_SCRIPT's keys and args for a story of a setting whose window lasts length."""
    pair = pair_name(setting.user_id, setting.feed_id, source)
    return {
        "keys": [window_key(pair), held_key(pair), count_key(pair), FLUSH_KEY],
        "args": [
            pair,
            story["story_hash"],
            int(time.mktime(story["story_date"].timetuple())),
            int(now()),
            length,
            HELD_KEPT,
            length + HELD_GRACE_SECONDS,
        ],
    }


def _hour_hold(setting, story, source, until):
    """BUDGET_HOLD_SCRIPT's keys and args for a story of a setting held until `until` (for hourly budgets, quiet hours,
    or rule active-hours windows)."""
    pair = pair_name(setting.user_id, setting.feed_id, source)
    wait_seconds = max(0, int(until) - int(now()))
    return {
        "keys": [held_key(pair), count_key(pair), FLUSH_KEY, held_until_key(pair), window_key(pair)],
        "args": [
            pair,
            story["story_hash"],
            int(time.mktime(story["story_date"].timetuple())),
            int(until),
            HELD_KEPT,
            max(window_seconds(setting), wait_seconds) + HELD_GRACE_SECONDS,
        ],
    }


def flush_held():
    """Send the summary of every pair whose window has ended, at most FLUSH_BATCH of them. A pair whose sending fails
    is logged and reported, stays leased to be tried again once its lease ends, and the run goes on with the next.
    Returns how many were taken."""
    r = _redis()
    taken = 0
    for pair in r.zrangebyscore(FLUSH_KEY, "-inf", int(now()), start=0, num=FLUSH_BATCH):
        pair = _text(pair)
        try:
            if _flush_pair(r, pair):
                taken += 1
        except Exception as e:
            # frequency.py: the log names the pair, the channel and the failure's class only, since a mail or push
            # library may put an address or a token in its message; the error monitor gets the failure itself.
            failure = e.__cause__ if isinstance(e, ChannelSendFailed) else e
            where = " on %s" % e.channel if isinstance(e, ChannelSendFailed) else ""
            logging.error(
                " ***> ~FRHeld notifications of pair ~SB%s~SN failed%s, tried again later: %s"
                % (pair, where, type(failure).__name__)
            )
            capture_exception(failure)
    return taken


def pair_name(recipient_id, feed_id, source):
    """The pair of a recipient, a site and the source of the setting reaching them: the user id of the account
    holding the setting, the recipient's own, or a team rule's rule_source."""
    return "%s:%s:%s" % (recipient_id, feed_id, source)


def rule_source(rule_id):
    """The source of a pair a team's notification rule holds stories in for one person."""
    return "%s%s" % (RULE_SOURCE_PREFIX, rule_id)


def channel_recipient(channel_id):
    """The recipient of a pair a team rule holds a team channel's stories in."""
    return "%s%s" % (CHANNEL_PREFIX, channel_id)


def _pair_parts(pair):
    """(recipient, site id, source) of a pair whose source is a user id, an int, or a rule's rule_source, kept as it
    is, the recipient a user id, or a channel_recipient, kept as it is, for a rule's source alone; None for any other
    pair."""
    parts = pair.split(":")
    if len(parts) != 3 or not parts[1].isdigit():
        return None
    recipient, source = parts[0], parts[2]
    is_rule = source.startswith(RULE_SOURCE_PREFIX) and source[len(RULE_SOURCE_PREFIX) :].isdigit()
    if recipient.isdigit():
        recipient = int(recipient)
    elif not (
        is_rule and recipient.startswith(CHANNEL_PREFIX) and recipient[len(CHANNEL_PREFIX) :].isdigit()
    ):
        return None
    if source.isdigit():
        source = int(source)
    elif not is_rule:
        return None
    return recipient, int(parts[1]), source


def window_key(pair):
    return "notify_window:%s" % pair


def held_key(pair):
    return "notify_held:%s" % pair


def count_key(pair):
    return "notify_held_count:%s" % pair


def done_key(pair):
    return "notify_flush_done:%s" % pair


def held_until_key(pair):
    return "notify_held_until:%s" % pair


def taking_key(pair):
    return "notify_taking:%s" % pair


def taking_count_key(pair):
    return "notify_taking_count:%s" % pair


def lease_key(pair):
    return "notify_lease:%s" % pair


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def _text(value):
    return value.decode() if isinstance(value, bytes) else value


def _pair_keys(pair):
    """The keys TAKE_SCRIPT and FINISH_SCRIPT share, in their order."""
    return [
        FLUSH_KEY,
        held_key(pair),
        count_key(pair),
        done_key(pair),
        window_key(pair),
        taking_key(pair),
        taking_count_key(pair),
        lease_key(pair),
    ]


def _flush_pair(r, pair):
    """Lease one due pair, send its channels and finish it. Returns whether this run took it."""
    taken = take_pair(r, pair)
    if not taken:
        return False
    token, hashes, count, done = taken
    parts = _pair_parts(pair)
    if parts and isinstance(parts[0], str):
        sent, length = _post_channel_summary(r, pair, token, parts, hashes, count, done)
        finish_pair(r, pair, token, sent, length)
        return True
    # frequency.py: a pair of a source this release does not send for is dropped with what it held.
    delivery = _delivery(*parts) if parts else None
    sent = False
    length = 0
    if delivery:
        setting, usersub, recipient, team_source = delivery
        sent = _send(r, pair, token, setting, usersub, recipient, hashes, count, done, team_source)
        length = window_seconds(setting)
    finish_pair(r, pair, token, sent, length)
    return True


def take_pair(r, pair):
    """Lease a due pair to this run, its clock read now, and freeze its batch. Returns (the lease's token, the batch's
    hashes newest first, how many stories it holds in all, the channels a dead run finished), or None."""
    keys = _pair_keys(pair)
    token = uuid.uuid4().hex
    taken = r.register_script(TAKE_SCRIPT)(
        keys=[keys[0], keys[1], keys[2], keys[3], held_until_key(pair), keys[5], keys[6], keys[7]],
        args=[pair, int(now()), LEASE_SECONDS, token, SENT_MARK_SECONDS],
    )
    if not taken:
        return None
    hashes = [_text(story_hash) for story_hash in taken[1]]
    return token, hashes, max(int(taken[0]), len(hashes)), {_text(channel) for channel in taken[2]}


def finish_pair(r, pair, token, sent, length):
    """Finish a pair this run took, only while its lease is still this run's, the next window measured from now.
    Returns False for a run that lost its lease to another."""
    finished = r.register_script(FINISH_SCRIPT)(
        keys=_pair_keys(pair), args=[pair, int(now()), length, "1" if sent else "0", token]
    )
    return int(finished) != -1


def _delivery(recipient_id, feed_id, source):
    """(the recipient's setting as it is now, the subscription to send it on, the recipient, the team source it sends
    as, None for a person's own setting), or None when the setting or the recipient is gone, nothing holds the site
    for the recipient now (apps/team/notifications.py holding_subscription), or the pair's source is not the
    recipient's own setting, which reaches nobody else. A team rule's pair is resolved by the rule as it is now
    (apps/team/notify_send.py rule_delivery)."""
    if isinstance(source, str):
        # frequency.py: apps/team/notify_send.py imports this module.
        from apps.team.notify_send import rule_delivery

        return rule_delivery(recipient_id, feed_id, int(source[len(RULE_SOURCE_PREFIX) :]))
    if source != recipient_id:
        return None
    recipient = User.objects.select_related("profile").filter(pk=recipient_id).first()
    if not recipient:
        return None
    setting = MUserFeedNotification.objects(user_id=recipient_id, feed_id=feed_id).first()
    if not setting:
        return None
    holding = holding_subscription(recipient, feed_id)
    if not holding:
        return None
    return setting, sending_subscription(holding, recipient), recipient, None


def _post_channel_summary(r, pair, token, parts, hashes, count, done):
    """A team channel's pair: one summary of the stories its window held, queued as a post to the channel
    (apps/team/channel_posts.py queue_summary_post), which leaves out any of them already posted there. Nothing is
    queued for a window that held nothing, or once the rule no longer posts the site's stories to the channel or the
    team has lapsed (apps/team/notify_send.py channel_delivery): what was held is dropped. A run that took the pair
    over from one that died after queueing it queues nothing again. Returns (whether a summary was queued, the rule's
    window, for the next one)."""
    recipient, feed_id, source = parts
    channel_id = int(recipient[len(CHANNEL_PREFIX) :])
    rule_id = int(source[len(RULE_SOURCE_PREFIX) :])
    # frequency.py: apps/team/notify_send.py imports this module.
    from apps.team.channel_posts import queue_summary_post
    from apps.team.notify_send import channel_delivery

    length = channel_delivery(channel_id, feed_id, rule_id)
    if length is None or not hashes:
        return False, 0
    if CHANNEL_POST in done:
        return True, length
    queue_summary_post(channel_id, rule_id, feed_id, hashes, count)
    r.register_script(RECORD_DONE_SCRIPT)(
        keys=[lease_key(pair), done_key(pair)], args=[token, CHANNEL_POST, 2 * LEASE_SECONDS]
    )
    logging.info(
        " ---> ~FCHeld team channel posts: ~SB%s~SN of site %s queued as a summary to channel %s"
        % (count, feed_id, channel_id)
    )
    return True, length


def _send(r, pair, token, setting, usersub, recipient, hashes, count, done, team_source):
    """Send each channel of the setting that this pair has not finished: the one story left on it as itself, two or
    more as a summary, or nothing when none is left. A channel's stories are claimed on it first, all in one round trip,
    as any notification of them is (models.py MUserClassifierNotification.claim_stories_on_channel), so one already
    sent or being sent on it is left out; the stories a send handed over are then marked sent on it, also in one, and a
    send that handed nothing over releases them. Each channel is recorded finished only while this run, `token`, still
    holds the pair's lease (RECORD_DONE_SCRIPT); a run that lost it stops there and records nothing, so the run that
    took the pair over decides what is left. Returns whether any channel handed something over."""
    stories = _unread_stories(recipient, hashes)
    # frequency.py: the stories held past the kept ones, unread and unsent as far as anything can tell.
    beyond_kept = count - len(hashes)
    channels = [
        channel
        for channel in MUserClassifierNotification.active_channels(
            setting.is_email, setting.is_web, setting.is_ios, setting.is_android
        )
        if channel not in done
    ]
    sent = False
    record_done = r.register_script(RECORD_DONE_SCRIPT)
    for channel in channels:
        try:
            sent = (
                _send_channel(recipient, usersub, setting, stories, beyond_kept, channel, team_source) or sent
            )
        except Exception as e:
            raise ChannelSendFailed(channel) from e
        if not int(
            record_done(keys=[lease_key(pair), done_key(pair)], args=[token, channel, 2 * LEASE_SECONDS])
        ):
            logging.user(
                recipient, "~FCHeld notifications: ~FRanother run took pair ~SB%s~SN, this one stops" % pair
            )
            break
    if sent:
        logging.user(
            recipient,
            "~FCSent held notifications: ~SB%s~SN of ~SB%s~SN on %s"
            % (count, usersub.feed, ",".join(channels)),
        )
    return sent


def _send_channel(recipient, usersub, setting, stories, beyond_kept, channel, team_source):
    """One channel of _send: claim its stories, send them as one story or a summary, then mark them sent or release
    them. Returns whether it handed something over."""
    claimed_hashes = set(
        MUserClassifierNotification.claim_stories_on_channel(
            recipient.pk, [story["story_hash"] for story in stories], channel
        )
    )
    claimed = [story for story in stories if story["story_hash"] in claimed_hashes]
    if not claimed:
        return False
    total = len(claimed) + beyond_kept
    if total == 1:
        delivered = _send_story(recipient, usersub, setting.feed_id, claimed[0], channel, team_source)
    else:
        delivered = _send_summary(recipient, usersub, setting.feed_id, claimed, total, channel, team_source)
    claimed_hashes = [story["story_hash"] for story in claimed]
    if delivered:
        MUserClassifierNotification.mark_stories_sent_on_channel(recipient.pk, claimed_hashes, channel)
    else:
        MUserClassifierNotification.release_story_claims(recipient.pk, claimed_hashes, channel)
    return delivered


def _unread_stories(recipient, hashes):
    """The held stories, newest first, that the recipient has not read and that still exist, each as the senders
    take a story (push_feed_notifications)."""
    if not hashes:
        return []
    unread = set(
        UserSubscription.unread_story_hashes_for_story_hashes(
            recipient.pk, hashes, accounts=site_accounts(recipient)
        )
    )
    found = {story.story_hash: story for story in MStory.objects(story_hash__in=sorted(unread))}
    stories = Feed.format_stories([found[story_hash] for story_hash in hashes if story_hash in found])
    for story in stories:
        story["story_content"] = html.unescape(story["story_content"])
    return stories


def _sender(recipient, feed_id, channel):
    """A setting that is never saved, with only this channel on, to send through."""
    return MUserFeedNotification(user_id=recipient.pk, feed_id=feed_id, **{"is_%s" % channel: True})


def _send_story(recipient, usersub, feed_id, story, channel, team_source):
    """The one story left on a channel, sent as an ordinary notification of it within a team source's budget. Returns
    whether it was handed over."""
    sender = _sender(recipient, feed_id, channel)
    return any(
        [
            sender.send_web(story, recipient, usersub, team_source=team_source),
            sender.send_ios(story, recipient, usersub, team_source=team_source),
            sender.send_android(story, recipient, team_source=team_source),
            sender.send_email(story, usersub),
        ]
    )


def _send_summary(recipient, usersub, feed_id, stories, count, channel, team_source):
    """One summary of count stories on a channel, made from these, the newest first, within a team source's budget.
    Returns whether it was handed over."""
    sender = _sender(recipient, feed_id, channel)
    return any(
        [
            sender.send_summary_web(stories, count, recipient, usersub, team_source=team_source),
            sender.send_summary_ios(stories, count, recipient, usersub, team_source=team_source),
            sender.send_summary_android(stories, count, recipient, team_source=team_source),
            sender.send_summary_email(stories, count, usersub),
        ]
    )
