"""A site's notification frequency, honored as a summary per window (MUserFeedNotification.frequency).

`immediately`, and a setting with no frequency stored, send every story at once as they always have, and nothing here
runs for them. Any other frequency opens a window of its length with the first story of a quiet window, which is sent
at once. Every story that passes the same test while the window is open is held instead of sent, and when the window
ends FlushHeldNotifications (tasks.py, every 5 minutes) sends each channel one summary of what is held: "5 new stories"
under the site's title, one email listing them, or the story itself when only one is left. A summary that was sent
opens the next window.

The rules, each kept here:
- Each person has their own window and held stories for each setting that reaches them, a team site's teammates
  included (apps/team/notifications.py team_deliveries), so a pair is (recipient, site, the account holding the
  setting).
- The count is every story held, kept apart from the newest HELD_KEPT hashes the summary is made from.
- When the window ends, a held story the recipient has read is left out, by the reader's own read check of their
  read state of the site (apps/reader/models.py UserSubscription.unread_story_hashes_for_story_hashes, which serves
  a team site's shared and personal read modes). The stories past the kept ones are counted only beside a kept
  story still to send, since nothing can tell whether they were read.
- Holding a story claims nothing, so a classifier notification of it still goes out at once
  (MUserClassifierNotification.push_classifier_notifications). A held story already sent on a channel by then is
  left out of that channel's summary, read from the claims both share (story_notified keys).
- When the window ends, what changed since a story was held is honored: a channel turned off, the setting or the
  subscription removed, or the site gone from the team for that teammate. Then nothing is sent and what was held is
  dropped.
- A due pair is taken by one run of the task only (TAKE_SCRIPT leases it), however many runs overlap. A run that dies
  after taking a pair leaves the lease to run out: the pair is then due again, and the next run sends the channels
  the dead one had not finished (each finished channel is recorded as it is sent). A channel sent in the moment
  between its send and that record is sent a second time; that is the price of never losing a summary silently.
- A team source past its hour's budget (apps/notifications/budget.py) holds a story for each recipient until the
  clock hour ends (hold_until): the pair is due no sooner than that and no sooner than its own window's end, and is
  never taken before the hour ends, whatever else made it due. Its summary is then sent as any other.

Redis (REDIS_STORY_HASH_POOL, beside the story claims), each per pair "<recipient>:<site>:<holder>":
- notify_window:<pair>, the end of the open window, living as long as the window;
- notify_held:<pair>, the newest HELD_KEPT held story hashes, scored by story date;
- notify_held_count:<pair>, how many stories were held in all;
- notify_flush_done:<pair>, the channels a run has finished, while a summary is being sent;
- notify_held_until:<pair>, the end of the clock hour a team's budget held a story for, which no run takes the pair
  before, living as long as the held stories;
- FLUSH_KEY, every pair with something held, scored by when it is due: its window's end, or the end of the lease of
  the run sending it."""

import html
import time

import redis
from django.conf import settings
from django.contrib.auth.models import User

from apps.notifications import budget
from apps.notifications.models import (
    MUserClassifierNotification,
    MUserFeedNotification,
    NotificationFrequency,
)
from apps.reader.models import UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import site_accounts
from apps.team.notifications import team_deliveries, team_recipients
from utils import log as logging

WINDOW_SECONDS = {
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
# frequency.py: the most pairs one run takes; the rest wait for the next run, 5 minutes later.
FLUSH_BATCH = 500
FLUSH_KEY = "notify_flush"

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

# frequency.py: a due pair is leased to this run, and what is held is read, not removed, so a run that dies leaves it
# for the next. Nothing for a pair that is not due, that another run has leased, or that a team's budget holds until
# a later hour's end, which it is made due at.
TAKE_SCRIPT = """
local due = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not due or tonumber(due) > tonumber(ARGV[2]) then
    return false
end
local held_until = redis.call('GET', KEYS[5])
if held_until and tonumber(held_until) > tonumber(ARGV[2]) then
    redis.call('ZADD', KEYS[1], held_until, ARGV[1])
    return false
end
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[1])
local hashes = redis.call('ZREVRANGE', KEYS[2], 0, -1)
local count = redis.call('GET', KEYS[3]) or '0'
local done = redis.call('SMEMBERS', KEYS[4])
return {count, hashes, done}
"""

# frequency.py: the stories this run took are gone, and the next window opens when something was sent. Stories held
# while it was sending stay, due when that window ends, or at once when nothing was sent.
FINISH_SCRIPT = """
for i = 6, #ARGV do
    redis.call('ZREM', KEYS[2], ARGV[i])
end
local left = redis.call('DECRBY', KEYS[3], ARGV[3])
redis.call('DEL', KEYS[4])
local now = tonumber(ARGV[2])
local length = tonumber(ARGV[4])
local opened = ARGV[5] == '1' and length > 0
if opened then
    redis.call('SET', KEYS[5], now + length, 'EX', length)
end
if left <= 0 or redis.call('ZCARD', KEYS[2]) == 0 then
    redis.call('DEL', KEYS[2], KEYS[3])
    redis.call('ZREM', KEYS[1], ARGV[1])
    return 0
end
if opened then
    redis.call('ZADD', KEYS[1], now + length, ARGV[1])
else
    redis.call('ZADD', KEYS[1], now, ARGV[1])
end
return left
"""


def now():
    """The time windows are measured in, as a Unix time."""
    return time.time()


def window_seconds(setting):
    """How long a window of this setting's frequency lasts: 0 for immediately and for no frequency stored."""
    return WINDOW_SECONDS.get(setting.frequency, 0)


def holds_story(setting, story, holder_id):
    """Whether a story that passed the setting's test is held for the window's summary rather than sent now. setting
    is the one reaching its recipient (a teammate's copy for a team site, apps/team/notifications.py), and holder_id the
    account holding it. A story that opens a quiet window is not held: it is sent at once, as every story of a setting
    sent immediately is."""
    length = window_seconds(setting)
    if not length:
        return False
    pair = pair_name(setting.user_id, setting.feed_id, holder_id)
    r = _redis()
    held = r.register_script(HOLD_SCRIPT)(
        keys=[window_key(pair), held_key(pair), count_key(pair), FLUSH_KEY],
        args=[
            pair,
            story["story_hash"],
            int(time.mktime(story["story_date"].timetuple())),
            int(now()),
            length,
            HELD_KEPT,
            length + HELD_GRACE_SECONDS,
        ],
    )
    return bool(int(held))


def hold_until(setting, story, holder_id, until):
    """Hold a story that passed the setting's test for its recipient until `until`, the end of the clock hour a team's
    budget is spent for (apps/notifications/budget.py), however the setting's frequency would send it. setting and
    holder_id are as holds_story takes them."""
    pair = pair_name(setting.user_id, setting.feed_id, holder_id)
    _redis().register_script(BUDGET_HOLD_SCRIPT)(
        keys=[held_key(pair), count_key(pair), FLUSH_KEY, held_until_key(pair), window_key(pair)],
        args=[
            pair,
            story["story_hash"],
            int(time.mktime(story["story_date"].timetuple())),
            int(until),
            HELD_KEPT,
            window_seconds(setting) + HELD_GRACE_SECONDS,
        ],
    )


def flush_held():
    """Send the summary of every pair whose window has ended, at most FLUSH_BATCH of them. Returns how many were
    taken."""
    r = _redis()
    at = int(now())
    taken = 0
    for pair in r.zrangebyscore(FLUSH_KEY, "-inf", at, start=0, num=FLUSH_BATCH):
        if _flush_pair(r, _text(pair), at):
            taken += 1
    return taken


def pair_name(recipient_id, feed_id, holder_id):
    return "%s:%s:%s" % (recipient_id, feed_id, holder_id)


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


def _redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def _text(value):
    return value.decode() if isinstance(value, bytes) else value


def _flush_pair(r, pair, at):
    """Lease one due pair and send its channels. Returns whether this run took it."""
    taken = r.register_script(TAKE_SCRIPT)(
        keys=[FLUSH_KEY, held_key(pair), count_key(pair), done_key(pair), held_until_key(pair)],
        args=[pair, at, at + LEASE_SECONDS],
    )
    if not taken:
        return False
    hashes = [_text(story_hash) for story_hash in taken[1]]
    count = max(int(taken[0]), len(hashes))
    done = {_text(channel) for channel in taken[2]}
    recipient_id, feed_id, holder_id = (int(part) for part in pair.split(":"))

    delivery = _delivery(recipient_id, feed_id, holder_id)
    sent = False
    length = 0
    if delivery:
        setting, usersub, recipient, team_source = delivery
        sent = _send(r, pair, setting, usersub, recipient, hashes, count, done, team_source)
        length = window_seconds(setting)
    r.register_script(FINISH_SCRIPT)(
        keys=[FLUSH_KEY, held_key(pair), count_key(pair), done_key(pair), window_key(pair)],
        args=[pair, at, count, length, "1" if sent else "0"] + hashes,
    )
    return True


def _delivery(recipient_id, feed_id, holder_id):
    """(the setting as it reaches the recipient now, the subscription to send it on, the recipient, the team source it
    sends as or None for a person's own setting), or None when the setting, the subscription or the recipient is gone,
    or the setting reaches the recipient no more: the site is no team site of theirs now, or another setting holds it
    for them."""
    recipient = User.objects.select_related("profile").filter(pk=recipient_id).first()
    if not recipient:
        return None
    if site_accounts(recipient).state_user_id(feed_id) != holder_id:
        return None
    setting = MUserFeedNotification.objects(user_id=holder_id, feed_id=feed_id).first()
    if not setting:
        return None
    holder = recipient if holder_id == recipient_id else User.objects.filter(pk=holder_id).first()
    if not holder:
        return None
    readers = team_recipients(holder, feed_id)
    if readers is not None and recipient_id not in {reader.pk for reader in readers}:
        return None
    usersub = (
        UserSubscription.objects.filter(user_id=holder_id, feed_id=feed_id).select_related("feed").first()
    )
    if not usersub:
        return None
    if readers is None:
        return setting, usersub, recipient, None
    setting, usersub = team_deliveries(setting, usersub, [recipient])[0]
    return setting, usersub, recipient, budget.team_source(site_accounts(holder).team_id, "site", feed_id)


def _send(r, pair, setting, usersub, recipient, hashes, count, done, team_source):
    """Send each channel of the setting that this pair has not finished: the one story left on it as itself, two or
    more as a summary, or nothing when none is left. Returns whether anything was sent."""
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
    already_sent = _already_sent(r, recipient.pk, stories, channels)
    sent = False
    for channel in channels:
        left = [story for story in stories if (story["story_hash"], channel) not in already_sent]
        if left:
            total = len(left) + beyond_kept
            if total == 1:
                sent = _send_story(recipient, usersub, setting.feed_id, left[0], channel, team_source) or sent
            else:
                _send_summary(recipient, usersub, setting.feed_id, left, total, channel, team_source)
                sent = True
        r.sadd(done_key(pair), channel)
        r.expire(done_key(pair), 2 * LEASE_SECONDS)
    if sent:
        logging.user(
            recipient,
            "~FCSent held notifications: ~SB%s~SN of ~SB%s~SN on %s"
            % (count, usersub.feed, ",".join(channels)),
        )
    return sent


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


def _already_sent(r, user_id, stories, channels):
    """{(story hash, channel)} of these stories already sent, or being sent, on these channels, by a classifier
    notification or the first story of a window (the story_notified claims of MUserClassifierNotification)."""
    asked = [(story["story_hash"], channel) for story in stories for channel in channels]
    pipeline = r.pipeline()
    for story_hash, channel in asked:
        pipeline.exists(MUserClassifierNotification.story_sent_key(user_id, story_hash, channel))
    return {pair for pair, exists in zip(asked, pipeline.execute()) if exists}


def _sender(recipient, feed_id, channel):
    """A setting that is never saved, with only this channel on, to send through."""
    return MUserFeedNotification(user_id=recipient.pk, feed_id=feed_id, **{"is_%s" % channel: True})


def _send_story(recipient, usersub, feed_id, story, channel, team_source):
    """The one story left on a channel, sent as an ordinary notification of it and claimed as one, as the first story
    of a window is, within a team source's budget. Returns whether it was sent."""
    flags = {"is_%s" % channel: True}
    claimed = MUserClassifierNotification.claim_story_channels(recipient.pk, story["story_hash"], **flags)
    if not claimed.get(channel):
        return False
    sender = _sender(recipient, feed_id, channel)
    sender.send_web(story, recipient)
    sender.send_ios(story, recipient, usersub, team_source=team_source)
    sender.send_android(story, recipient, team_source=team_source)
    sender.send_email(story, usersub, team_source=team_source)
    MUserClassifierNotification.mark_story_sent(recipient.pk, story["story_hash"], **flags)
    return True


def _send_summary(recipient, usersub, feed_id, stories, count, channel, team_source):
    """One summary of count stories on a channel, made from these, the newest first, within a team source's budget."""
    sender = _sender(recipient, feed_id, channel)
    sender.send_summary_web(stories, count, recipient, usersub)
    sender.send_summary_ios(stories, count, recipient, usersub, team_source=team_source)
    sender.send_summary_android(stories, count, recipient, team_source=team_source)
    sender.send_summary_email(stories, count, usersub, team_source=team_source)
