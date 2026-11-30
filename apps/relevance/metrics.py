"""Counters of how the relevance order is used, for the Relevance row of the NewsBlur Grafana dashboard
(docker/grafana/dashboards/newsblur_dashboard.json), exported as the reader's own load counters are
(apps/reader/metrics.py): Prometheus counters kept by each web process, which the app servers' /metrics serves
(django_prometheus, multiprocess under Gunicorn) and Prometheus scrapes, so a day's count is the counter's increase
over the day.

No label carries a story, a site or an account: a story's group (+2 to -2), what happened, and an order, nothing else.

What each counts, and where it is counted, each where the reader already knows it happened:
- RELEVANCE_STORIES, event "shown": each story served with its group in an answer of a list in relevance order, a
  page or new arrivals (apps/relevance/order.py RelevanceList.respond). Nothing is asked of any store for it.
- RELEVANCE_STORIES, events "opened" and "read_long": each story opened for 3 seconds or more, and read for 30 seconds
  or more, out of a list in relevance order the person opened in the last hour, in the group that list gave it, once
  each per list (apps/relevance/signals.py note_reads). It rides the round trip that notes the read for relevance, as
  one command (OPENED_SCRIPT), only for a profile whose account uses relevance.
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

# metrics.py: the groups of the stories a person just read out of their lists open in relevance order, and whether
# each opening and long read is new for those lists. KEYS[1] is the person's set of snapshots (apps/relevance/models.py
# snapshots_key); ARGV[1] the person's user id, which names each snapshot's order, RLVs:<user id>:<snapshot>, and what
# it holds, RLVi:<user id>:<snapshot> (snapshot_key, snapshot_info_key); ARGV[2] the span of a tier's ranks
# (apps/relevance/order.py TIER_SPAN); ARGV[3] the seconds of a long read; then each story hash and the seconds it was
# read. A story held by one of the snapshots answers {its group in the one ranking it highest, 1 when it was not
# counted opened in any of them yet, 1 when it is a long read not counted in any yet}, and is marked counted in each
# that holds it, o<story hash> and l<story hash> in its info, which lives and goes with the snapshot. A story held by
# none answers nothing. Reads only one person's snapshots of the last hour.
OPENED_SCRIPT = """
local snapshots = redis.call('SMEMBERS', KEYS[1])
local found = {}
if #snapshots == 0 then
  return found
end
local span = tonumber(ARGV[2])
local long_read = tonumber(ARGV[3])
for place = 4, #ARGV, 2 do
  local story = ARGV[place]
  local seconds = tonumber(ARGV[place + 1])
  local best = nil
  local infos = {}
  for _, snapshot in ipairs(snapshots) do
    local info = 'RLVi:' .. ARGV[1] .. ':' .. snapshot
    local rank = redis.call('ZSCORE', 'RLVs:' .. ARGV[1] .. ':' .. snapshot, story)
    if rank and redis.call('EXISTS', info) == 1 then
      local tier = math.floor(tonumber(rank) / span) - 2
      if best == nil or tier > best then
        best = tier
      end
      infos[#infos + 1] = info
    end
  end
  if best ~= nil then
    local opened = 0
    local long = 0
    for _, info in ipairs(infos) do
      if redis.call('HSETNX', info, 'o' .. story, 1) == 1 then
        opened = 1
      end
      if seconds >= long_read and redis.call('HSETNX', info, 'l' .. story, 1) == 1 then
        long = 1
      end
    end
    found[#found + 1] = {best, opened, long}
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


def ask_opened(pipeline, user_id, seconds_read, tier_span, long_read_seconds):
    """Into a pipeline the person's request already sends: the one command (OPENED_SCRIPT) that finds which of the
    stories they just read, {story hash: seconds}, they opened out of a list in relevance order, and in which group.
    Returns its place in the pipeline, for count_opened."""
    place = len(pipeline)
    args = [user_id, tier_span, long_read_seconds]
    for story_hash, seconds in sorted(seconds_read.items()):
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
