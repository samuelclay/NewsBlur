"""Counters of how the relevance order is used, for the Relevance row of the NewsBlur Grafana dashboard
(docker/grafana/dashboards/newsblur_dashboard.json), exported as the reader's own load counters are
(apps/reader/metrics.py): Prometheus counters kept by each web process, which the app servers' /metrics serves
(django_prometheus, multiprocess under Gunicorn) and Prometheus scrapes, so a day's count is the counter's increase
over the day.

No label carries a story, a site or an account: a story's group (+2 to -2), what happened, and an order, nothing else.

What each counts, and where it is counted, each where the reader already knows it happened:
- RELEVANCE_STORIES, event "shown": each story a list in relevance order serves the person for the first time, on a
  page or as a new arrival, in its group, marked served in that list's info as it is counted (SHOWN_SCRIPT). A page
  marks its stories in the round trip that reads the presses on them anyway (apps/relevance/feedback.py
  attach_relevance_votes, RelevanceList.shown_marks), and new arrivals in the transaction that places them
  (apps/relevance/order.py RelevanceList._change): one command each.
- RELEVANCE_STORIES, events "opened" and "read_long": each story opened for 3 seconds or more, and read for 30 seconds
  or more, out of one of the person's OPENED_LISTS newest lists in relevance order that served it to them, in the
  group it was served in, once each per list (apps/relevance/signals.py note_reads), so a list never counts more
  opened than it counted shown. The read doesn't say which list it came from, which the clients would have to send,
  so the served mark is the rule. It rides the round trip that notes the read for relevance, as one command
  (OPENED_SCRIPT) that reads at most OPENED_LISTS lists for at most OPENED_STORIES stories, only for a profile whose
  account uses relevance.
- RELEVANCE_ACTIONS: More like this, Less like this, a press cleared, an Undo (apps/relevance/views.py save_feedback),
  Why opened (why) and Reset (reset).
- RELEVANCE_LISTS: lists opened, their first page, by an account with relevance, in relevance order (its snapshot
  made, apps/relevance/order.py) or in date order, Newest or Oldest (RelevanceList, from the profile the request has
  already read). A search, saved stories, a filter view and a site the person doesn't follow are left out, as they
  are never served in relevance order."""

from prometheus_client import Counter

from apps.relevance.models import PRESS_LESS, PRESS_MORE, snapshots_key

EVENT_SHOWN = "shown"
EVENT_OPENED = "opened"
EVENT_READ_LONG = "read_long"
ACTION_MORE = "more"
ACTION_LESS = "less"
ACTION_CLEAR = "clear"
ACTION_UNDO = "undo"
ACTION_WHY = "why"
ACTION_RESET = "reset"
ORDER_RELEVANCE = "relevance"
ORDER_DATE = "date"
PRESS_ACTIONS = {PRESS_MORE: ACTION_MORE, PRESS_LESS: ACTION_LESS, 0: ACTION_CLEAR}

# metrics.py: how many of a person's lists in relevance order, the newest opened, a read is looked for in. A person
# reads out of the list they opened last or one of the few before it; a read out of a list opened earlier than these is
# not counted (a count lost, never the read itself).
OPENED_LISTS = 8
# metrics.py: how many of one request's reads are looked for, the first by story hash. Clients send the reads of a few
# stories at a time; reads past these in one request are not counted.
OPENED_STORIES = 100

# metrics.py: mark the stories a list in relevance order serves a person as served in it. KEYS[1] is the list's info
# (apps/relevance/models.py snapshot_info_key), ARGV pairs of a story hash and its tier there. Each story not marked
# yet is marked s<story hash> = its tier, and the tiers of those newly marked are answered; nothing is written, and
# nothing answered, once the info has ended. The marks live and go with the info.
SHOWN_SCRIPT = """
if redis.call('EXISTS', KEYS[1]) == 0 then
  return {}
end
local shown = {}
for place = 1, #ARGV, 2 do
  if redis.call('HSETNX', KEYS[1], 's' .. ARGV[place], ARGV[place + 1]) == 1 then
    shown[#shown + 1] = tonumber(ARGV[place + 1])
  end
end
return shown
"""
# metrics.py: which of the stories a person just read they opened out of a list in relevance order that served it to
# them, and in which group. KEYS[1] is the person's sorted set of snapshots by when each was opened (models.py
# snapshots_key); ARGV[1] the person's user id, which names each list's info, RLVi:<user id>:<snapshot>
# (snapshot_info_key); ARGV[2] how many of the newest lists to look in; ARGV[3] the seconds of a long read; then each
# story hash and the seconds it was read. A story is looked for in those lists, newest first, and counted in the
# first that served it (its s<story hash> mark, SHOWN_SCRIPT), in the tier it was served in: opened when that list
# hasn't counted it opened (o<story hash>), and read long when it was read long and that list hasn't counted that
# (l<story hash>), each marked as it is counted. A story no such list served answers nothing, so a list counts a story
# opened only once it counted it shown. Reads at most ARGV[2] lists of one person.
OPENED_SCRIPT = """
local snapshots = redis.call('ZREVRANGE', KEYS[1], 0, tonumber(ARGV[2]) - 1)
local found = {}
if #snapshots == 0 then
  return found
end
local long_read = tonumber(ARGV[3])
for place = 4, #ARGV, 2 do
  local story = ARGV[place]
  local seconds = tonumber(ARGV[place + 1])
  for _, snapshot in ipairs(snapshots) do
    local info = 'RLVi:' .. ARGV[1] .. ':' .. snapshot
    local tier = redis.call('HGET', info, 's' .. story)
    if tier then
      local opened = redis.call('HSETNX', info, 'o' .. story, 1)
      local long = 0
      if seconds >= long_read then
        long = redis.call('HSETNX', info, 'l' .. story, 1)
      end
      found[#found + 1] = {tonumber(tier), opened, long}
      break
    end
  end
end
return found
"""

RELEVANCE_STORIES = Counter(
    "newsblur_relevance_stories_total",
    "Stories of lists in relevance order, by group: shown, opened for 3 seconds or more, read for 30 or more",
    ["event", "group"],
)
RELEVANCE_ACTIONS = Counter(
    "newsblur_relevance_actions_total",
    "More like this, Less like this, cleared presses, Undo, Why opened and Reset",
    ["action"],
)
RELEVANCE_LISTS = Counter(
    "newsblur_relevance_lists_opened_total",
    "Lists opened by accounts with relevance, in relevance order or in date order",
    ["order"],
)


def count_stories(event, tiers):
    """Count one event for each of these stories' groups, a tier from 2 to -2 each."""
    for tier in tiers:
        RELEVANCE_STORIES.labels(event=event, group=str(int(tier))).inc()


def count_action(action):
    RELEVANCE_ACTIONS.labels(action=action).inc()


def count_list_opened(order):
    RELEVANCE_LISTS.labels(order=order).inc()


def ask_shown(pipeline, info_key, shown):
    """Into a pipeline the request already sends: the one command (SHOWN_SCRIPT) that marks these stories, [(story
    hash, tier)], served in the list whose info is info_key. Returns its place in the pipeline, for count_shown.
    """
    place = len(pipeline)
    args = []
    for story_hash, tier in shown:
        args.extend([story_hash, int(tier)])
    pipeline.eval(SHOWN_SCRIPT, 1, info_key, *args)
    return place


def count_shown(tiers):
    """Count what SHOWN_SCRIPT answered: each story served in a list for the first time, in its group."""
    count_stories(EVENT_SHOWN, tiers or ())


def ask_opened(pipeline, user_id, seconds_read, long_read_seconds):
    """Into a pipeline the person's request already sends: the one command (OPENED_SCRIPT) that finds which of the
    stories they just read, {story hash: seconds}, the first OPENED_STORIES by story hash, they opened out of a list
    in relevance order that served it to them, and in which group. Returns its place in the pipeline, for
    count_opened."""
    place = len(pipeline)
    args = [user_id, OPENED_LISTS, long_read_seconds]
    for story_hash, seconds in sorted(seconds_read.items())[:OPENED_STORIES]:
        args.extend([story_hash, int(seconds)])
    pipeline.eval(OPENED_SCRIPT, 1, snapshots_key(user_id), *args)
    return place


def count_opened(found):
    """Count what OPENED_SCRIPT answered: each new opening, and each new long read, in its story's group."""
    for tier, opened, long_read in found or ():
        if int(opened):
            count_stories(EVENT_OPENED, [tier])
        if int(long_read):
            count_stories(EVENT_READ_LONG, [tier])
