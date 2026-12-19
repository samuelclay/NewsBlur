"""Read receipts and personal folders: a teammate's own read state of a team site.

A team folder's read mode says whose read state its sites are read with (apps/team/models.py TeamFolder.read_mode). In
a shared folder it is the team's, held on the account that holds the team's sites (apps/team/accounts.py). In a read
receipts or a personal folder each teammate keeps their own, and everything else about the site stays the team's: its
title, mute, auto mark read setting, training, saved stories, notifications and view settings. A site in several
folders a person sees takes the most shared of their modes (apps/team/folders.py TeamFolderTree.site_modes), so
whether someone keeps their own read state of a site is a question of the person and the site, never of the folder
alone. The account holding the team's sites, the owner's, reads the team's own subscription in every mode.

A teammate's own read state is a subscription of theirs to the site, recorded as one (TeamReadRow). The team makes it,
placed in none of their folders, or takes the one they already have, and it starts as a copy of the team's at that
moment (start_read_rows): the stories read, the manual unreads and the read date, so nobody starts with thousands of
unread stories. The copy goes into the person's read set of the site and their set of every story they have read,
which the read status of a story is looked up in, and never into their Read stories list (lRS), which holds only what
they read themselves. Reading lays the team's title, mute, auto mark read days and training over it (lay_over), and it
is counted with the team's training, folder settings and unread window (apps/reader/models.py calculate_feed_scores).
Until a person's own read state of a site has started they read the team's, and a mark of theirs starts it first, so
no read is lost in between and none of theirs lands on the team's (apps/team/accounts.py ensure_read_rows).

Every copy of read stories, a start's from the team's and a return's into it, is staged and then published. Staging
does the long work COPY_STEP stories at a time, each step one script with nothing around it, so the story Redis serves
its other clients between steps however large a site's read set is, and writes only keys nobody reads: for a start,
the read stories and manual unreads the person's read state of the site begins with (copy_reads_key,
copy_unreads_key), and for a return, which of the person's read stories join the team's (returned_key). Publishing is
decided under the team row lock once the team's folders, people and holding account are read again, and the record
of the person's read state, by its own id for a return: a start is recorded and its staged sets renamed into the
person's own, one command each, and a return's join is let into the team's read state, then moved in a step at a
time. What is refused never reaches a set anyone reads, and its staging goes. Where each has got to is kept (copy_key,
return_key), so one that stops goes on from there, and anyone who needs a start whole, a person's mark among them,
finishes it.

What starts and ends them:
- Starting is a task, a page of sites at a time (settle_read_rows), after any change that can give someone a site in a
  read receipts or personal folder: a folder's read mode, a site added, moved or moved to the team, a folder moved or
  shared, someone joining, the team coming back. The change writes a TeamReadRowSettling in its own transaction and
  the hourly sweep restarts one whose task was lost.
- Ending is done in the transaction of the change that takes the reason away whenever the site may leave the person's
  team sites with it (end_read_rows): a site taken out, a folder deleted, moved or shared with fewer people, a seat
  that ends, a team that lapses. Whoever no longer gets the site gives the team nothing of their reading.
- A site whose most shared mode for someone keeping their own read state of it becomes shared again, whatever made it
  so (a folder's mode, a site moved into a shared folder, a second shared folder taking the site), is read by anyone,
  read for the team (shared_state_on_return): in the task, a page of sites at a time, everyone's own read state of the
  site who now reads it with the team joins the team's, and then ends. Meanwhile they read and mark the team's, and
  their own is hidden behind it.
A subscription the team made goes with its record, and so does what it held in Redis: its read set and manual unreads
of the site, and their stories in the person's sets of every read story and manual unread, cleared by the next run of
the task once the end commits (ended_key, _clean_ended), unless a new start of the same site is published by then.
One the person's own folders place stays theirs, with the reads it gathered, counted again.

Nothing of these subscriptions shows anywhere a person's own sites are listed: the feed list and every listing through
apps/team/accounts.py show the team's site in their place, and the paths that file, delete, mute or export a person's
subscriptions leave them out as they leave out the owner's team sites (apps/team/sites.py owned_team_site)."""

import datetime
import time

import redis
from django.conf import settings
from django.db import connection, transaction
from django.db.models import Exists, OuterRef, Q

from apps.reader.folders import tree_feed_ids
from apps.reader.models import (
    TEAM_COLUMNS_ATTR,
    TEAM_ROW_ATTR,
    TEAM_USER_ATTR,
    UserSubscription,
)
from apps.rss_feeds.models import Feed
from apps.team.folders import TeamFolderTree, _personal_tree
from apps.team.models import (
    Team,
    TeamFeed,
    TeamFolder,
    TeamMember,
    TeamReadRow,
    TeamReadRowSettling,
    TeamSiteTaught,
)
from utils import log as logging

# read_rows.py: the modes in which a teammate keeps their own read state of a site.
OWN_READ_MODES = (TeamFolder.MODE_RECEIPTS, TeamFolder.MODE_PERSONAL)
# read_rows.py: the columns of a teammate's own subscription that are the team's while it holds their own read state
# of a team site, laid over it from the team's subscription (lay_over) and never written by its saves.
TEAM_COLUMNS = ("user_title", "active", "mute_expires_at", "auto_mark_read_days", "is_trained")
# read_rows.py: how many people's sites one page of settle_read_rows starts, published in one transaction under the
# team row lock once staged, so the team's other changes wait on it a short while at a time.
SETTLE_PAGE_SIZE = 500
# read_rows.py: a TeamReadRowSettling that no page has moved on for this long lost its task, and the hourly sweep
# queues it again (finish_left_read_rows).
READ_ROWS_LEFT_AFTER = datetime.timedelta(minutes=10)
# read_rows.py: Lua sends members of a set to a command this many at a time.
LUA_BATCH = 5000
# read_rows.py: the most stories one step of staging, moving or clearing reads and writes (STAGE_STEP, FILL_STEP,
# RETURN_STEP, CLEAN_STEP), the count its SSCAN, ZSCAN or ZRANGEBYSCORE asks for: about a millisecond of the story
# Redis, the time one of its ordinary commands takes, so a step never holds up the readers of other sites for longer
# than that. A site with a large archive read set is copied in many steps, with the story Redis free between each.
COPY_STEP = 1000
# read_rows.py: how many copies' next steps one round trip carries, outside a transaction, so Redis runs each step on
# its own between other clients' commands.
COPY_ROUND = 100
# read_rows.py: how long a start's staged sets and where it has got to are kept (copy_reads_key, copy_unreads_key,
# copy_key), from its last step, so a staging nobody publishes or throws away lapses.
COPY_PROGRESS_SECONDS = 24 * 60 * 60
# read_rows.py: where a start has got to (copy_key): one of STAGING_PHASES and a cursor while it stages (STAGE_STEP),
# COPY_STAGED once staged whole, waiting to be published (PUBLISH_START), and one of FILLING_PHASES and a cursor once
# published, while the person's sets of every read story and manual unread take its sets of the site (FILL_STEP),
# after which it goes.
STAGING_PHASES = ("r:", "o:", "u:", "v:")
COPY_STAGED = "s"
FILLING_PHASES = ("f:", "g:")
# read_rows.py: how often a start stages and publishes again when its staging wasn't whole at the publish: another
# start threw it away meanwhile, or a read state of the same site that ended since left its fill there.
START_ATTEMPTS = 3
# read_rows.py: how many sites one page of a return to shared joins to the team's read state, with everyone's own read
# state of each.
RETURN_PAGE_SIZE = 200
# read_rows.py: how long after a person's own read state of a site has joined the team's whole the join is made again
# for what reached their own since, and the read state ends: long enough for a request already running when the site
# became shared for them, which still marks their own, to have ended (shared_state_on_return).
RETURN_CATCH_UP = datetime.timedelta(minutes=2)
# read_rows.py: how long a return's record of what it staged (returned_key) and where it has got to (return_key) are
# kept from its last step: far longer than RETURN_CATCH_UP, so the catch up finds them, and unlinked once the read
# state ends or no longer returns (FORGET_RETURN).
RETURNED_SECONDS = 24 * 60 * 60
# read_rows.py: the member every record of a return holds, no story's hash, so one of a site nobody read is still there.
RETURNED_MARK = "-"
# read_rows.py: where a return has got to (return_key), for one own read state by its record's id. A join is staged,
# "j" for the first and "c" for the catch up with a cursor, waits for its publish (RETURN_STAGED,
# RETURN_CATCH_UP_STAGED), is moved into the team's read state once published (RETURN_MOVING, then "m" or "n" with a
# cursor while the team's manual unreads of the stories now read go), and is then joined whole at the Unix time after
# RETURN_JOINED, from which the catch up waits, or caught up (RETURN_CAUGHT_UP), ready to end.
RETURN_STAGED = "J"
RETURN_CATCH_UP_STAGED = "C"
RETURN_MOVING = ("p", "q")
RETURN_JOINED = "w:"
RETURN_CAUGHT_UP = "e"
# read_rows.py: how long the list of ended read states whose Redis sets wait to be cleared is kept (ended_key).
ENDED_SECONDS = 7 * 24 * 60 * 60
# read_rows.py: what the scripts below are told of the names above.
SCRIPT_NAMES = {
    "batch": LUA_BATCH,
    "staging": "".join(phase[0] for phase in STAGING_PHASES),
    "staged": COPY_STAGED,
    "filling": "".join(phase[0] for phase in FILLING_PHASES),
    "return_staged": RETURN_STAGED,
    "catch_up_staged": RETURN_CATCH_UP_STAGED,
    "first_moving": RETURN_MOVING[0],
    "catch_up_moving": RETURN_MOVING[1],
    "joined": RETURN_JOINED,
    "joined_length": len(RETURN_JOINED),
    "caught_up": RETURN_CAUGHT_UP,
}

# read_rows.py: one step of staging a person's read state of a site as a copy of the team's (start_read_rows), into
# keys nobody reads. Its progress (copy_key) is "r:<cursor>" while the team's read stories of the site are staged,
# "o:<cursor>" while the person's own read stories of it join them, "u:<cursor>" while the team's manual unreads of
# stories the person hasn't read themselves are staged, "v:<cursor>" while the person's own manual unreads join them,
# then COPY_STAGED. So the staged sets are whole for the person, their own reading kept, and publishing renames them
# over the person's sets of the site, one command each (PUBLISH_START). A step copies at most about ARGV[1] stories,
# and one that finds the staging whole or published does nothing. KEYS: the team's site read set, the person's site
# read set, the team's site manual unreads, the person's site manual unreads, the staged read set, the staged manual
# unreads, the progress. ARGV: COPY_STEP, COPY_PROGRESS_SECONDS. Returns the progress after the step.
STAGE_STEP = (
    """
local progress = redis.call('GET', KEYS[7])
if not progress then
  redis.call('UNLINK', KEYS[5], KEYS[6])
  progress = 'r:0'
end
local phase, cursor = string.match(progress, '^([%(staging)s]):(%%d+)$')
if not phase then
  return progress
end
if phase == 'r' or phase == 'o' then
  local source = KEYS[1]
  if phase == 'o' then source = KEYS[2] end
  local reply = redis.call('SSCAN', source, cursor, 'COUNT', ARGV[1])
  local members = reply[2]
  for i = 1, #members, %(batch)s do
    redis.call('SADD', KEYS[5], unpack(members, i, math.min(i + %(batch)s - 1, #members)))
  end
  if reply[1] ~= '0' then
    progress = phase .. ':' .. reply[1]
  elseif phase == 'r' then
    progress = 'o:0'
  else
    progress = 'u:0'
  end
else
  local source = KEYS[3]
  if phase == 'v' then source = KEYS[4] end
  local reply = redis.call('ZSCAN', source, cursor, 'COUNT', ARGV[1])
  local entries = reply[2]
  for i = 1, #entries, 2 do
    if phase == 'v' or redis.call('SISMEMBER', KEYS[2], entries[i]) == 0 then
      redis.call('ZADD', KEYS[6], entries[i + 1], entries[i])
    end
  end
  if reply[1] ~= '0' then
    progress = phase .. ':' .. reply[1]
  elseif phase == 'u' then
    progress = 'v:0'
  else
    progress = '%(staged)s'
  end
end
redis.call('EXPIRE', KEYS[5], ARGV[2])
redis.call('EXPIRE', KEYS[6], ARGV[2])
redis.call('SET', KEYS[7], progress, 'EX', ARGV[2])
return progress
"""
    % SCRIPT_NAMES
)

# read_rows.py: publishing a staged start (start_read_rows), in the transaction that records it under the team row
# lock: the person's sets of the site and their stored unread story lists of it are unlinked, and the staged sets take
# their place, renamed, one command each however large, the read set kept as long as RUserStory.mark_read keeps one
# and the manual unreads for as long as any. An ended read state of the same site waiting to be cleared leaves the
# list (ended_key), as this takes its place, and the fill begins (FILL_STEP). KEYS: the staged read set, the staged
# manual unreads, the person's site read set, their site manual unreads, their zU and zUP of the site, the progress,
# the list of ended read states. ARGV: seconds the read set is kept, "<user id>:<feed id>", COPY_PROGRESS_SECONDS.
PUBLISH_START = """
redis.call('UNLINK', KEYS[3], KEYS[4], KEYS[5], KEYS[6])
if redis.call('EXISTS', KEYS[1]) == 1 then
  redis.call('RENAME', KEYS[1], KEYS[3])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
if redis.call('EXISTS', KEYS[2]) == 1 then
  redis.call('RENAME', KEYS[2], KEYS[4])
  redis.call('PERSIST', KEYS[4])
end
redis.call('SREM', KEYS[8], ARGV[2])
redis.call('SET', KEYS[7], 'f:0', 'EX', ARGV[3])
"""

# read_rows.py: one step of a published start's fill: the stories of the person's read set of the site join their set
# of every read story, which the read status of a story is looked up in, then those of their manual unreads of the
# site join their account's manual unreads, and the progress goes. A mark of theirs since the publish changes both
# sets, and the fill reads the site's sets as they are, so it never brings back a story they marked unread. One that
# finds no fill under way does nothing: it is done, or the read state ended and its clearing began (CLEAN_STEP). KEYS:
# the person's site read set, read set, site manual unreads, manual unreads, the progress. ARGV: COPY_STEP, seconds the
# read sets are kept, COPY_PROGRESS_SECONDS. Returns the progress after the step, or "" once there is none.
FILL_STEP = (
    """
local progress = redis.call('GET', KEYS[5])
local phase, cursor = string.match(progress or '', '^([%(filling)s]):(%%d+)$')
if not phase then
  return ''
end
if phase == 'f' then
  local reply = redis.call('SSCAN', KEYS[1], cursor, 'COUNT', ARGV[1])
  local members = reply[2]
  for i = 1, #members, %(batch)s do
    redis.call('SADD', KEYS[2], unpack(members, i, math.min(i + %(batch)s - 1, #members)))
  end
  if #members > 0 then
    redis.call('EXPIRE', KEYS[2], ARGV[2])
  end
  if reply[1] ~= '0' then progress = 'f:' .. reply[1] else progress = 'g:0' end
else
  local reply = redis.call('ZSCAN', KEYS[3], cursor, 'COUNT', ARGV[1])
  local entries = reply[2]
  for i = 1, #entries, 2 do
    redis.call('ZADD', KEYS[4], entries[i + 1], entries[i])
  end
  if reply[1] == '0' then
    redis.call('DEL', KEYS[5])
    return ''
  end
  progress = 'g:' .. reply[1]
end
redis.call('SET', KEYS[5], progress, 'EX', ARGV[3])
return progress
"""
    % SCRIPT_NAMES
)

# read_rows.py: a start's staging thrown away (_discard_copies): its staged sets are unlinked, and where it has got to
# goes unless that is a published read state's fill, which goes on. KEYS: the staged read set, the staged manual
# unreads, the progress.
DISCARD_COPY = (
    """
redis.call('UNLINK', KEYS[1], KEYS[2])
local progress = redis.call('GET', KEYS[3])
if progress and not string.match(progress, '^[%(filling)s]:') then
  redis.call('DEL', KEYS[3])
end
"""
    % SCRIPT_NAMES
)

# read_rows.py: one step of a return to shared for one own read state, by its record's id (shared_state_on_return).
# Its progress (return_key) is "j:<cursor>" while each of the person's read stories of the site that the record
# (returned_key) lacks is recorded, with 1 to join the team's unless the team's site read set holds it already, then
# RETURN_STAGED, waiting for its publish (PUBLISH_RETURN), which makes it RETURN_MOVING[0] while the stories to join
# join the team's site read set and read set, then "m:<cursor>" while the team's manual unreads of the stories now
# read go, then RETURN_JOINED and the Unix time ARGV[5], from which the catch up waits. The catch up, which ARGV[6]
# lets begin, goes "c:<cursor>", RETURN_CATCH_UP_STAGED, RETURN_MOVING[1] and "n:<cursor>" in the same way for what
# reached the person's read set since, then RETURN_CAUGHT_UP. The team's stored unread story lists of the site go
# after each. A step reads at most about ARGV[1] stories. KEYS: the team's site read set, its read set, its site manual
# unreads, its manual unreads, its zU and zUP of the site, the person's site read set, the record, the progress. ARGV:
# COPY_STEP, seconds the read sets are kept, RETURNED_SECONDS, RETURNED_MARK, the Unix time, "1" when the catch up is
# due. Returns the progress after the step.
RETURN_STEP = (
    """
local progress = redis.call('GET', KEYS[9])
if not progress then
  redis.call('UNLINK', KEYS[8])
  progress = 'j:0'
end
if progress == '%(return_staged)s' or progress == '%(catch_up_staged)s' or progress == '%(caught_up)s' then
  return progress
end
local phase, value = string.sub(progress, 1, 1), string.sub(progress, 3)
if string.sub(progress, 1, %(joined_length)s) == '%(joined)s' then
  if ARGV[6] ~= '1' then return progress end
  phase, value = 'c', '0'
end
if phase == 'j' or phase == 'c' then
  local reply = redis.call('SSCAN', KEYS[7], value, 'COUNT', ARGV[1])
  for _, member in ipairs(reply[2]) do
    if not redis.call('ZSCORE', KEYS[8], member) then
      redis.call('ZADD', KEYS[8], 1 - redis.call('SISMEMBER', KEYS[1], member), member)
    end
  end
  redis.call('ZADD', KEYS[8], 0, ARGV[4])
  redis.call('EXPIRE', KEYS[8], ARGV[3])
  if reply[1] ~= '0' then
    progress = phase .. ':' .. reply[1]
  elseif phase == 'j' then
    progress = '%(return_staged)s'
  else
    progress = '%(catch_up_staged)s'
  end
elseif progress == '%(first_moving)s' or progress == '%(catch_up_moving)s' then
  local joining = redis.call('ZRANGEBYSCORE', KEYS[8], 1, 1, 'LIMIT', 0, ARGV[1])
  for i = 1, #joining, %(batch)s do
    local last = math.min(i + %(batch)s - 1, #joining)
    redis.call('SADD', KEYS[1], unpack(joining, i, last))
    redis.call('SADD', KEYS[2], unpack(joining, i, last))
  end
  for _, member in ipairs(joining) do
    redis.call('ZADD', KEYS[8], 0, member)
  end
  if #joining > 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[2])
    redis.call('EXPIRE', KEYS[2], ARGV[2])
  elseif progress == '%(first_moving)s' then
    progress = 'm:0'
  else
    progress = 'n:0'
  end
else
  local reply = redis.call('ZSCAN', KEYS[3], value, 'COUNT', ARGV[1])
  local entries = reply[2]
  for i = 1, #entries, 2 do
    if redis.call('SISMEMBER', KEYS[1], entries[i]) == 1 then
      redis.call('ZREM', KEYS[3], entries[i])
      redis.call('ZREM', KEYS[4], entries[i])
    end
  end
  if reply[1] ~= '0' then
    progress = phase .. ':' .. reply[1]
  else
    redis.call('UNLINK', KEYS[5], KEYS[6])
    if phase == 'm' then progress = '%(joined)s' .. ARGV[5] else progress = '%(caught_up)s' end
  end
end
redis.call('SET', KEYS[9], progress, 'EX', ARGV[3])
return progress
"""
    % SCRIPT_NAMES
)

# read_rows.py: a staged join of a return published (_return_page), once decided under the team row lock: a first
# join's RETURN_STAGED becomes RETURN_MOVING[0] and a catch up's RETURN_CATCH_UP_STAGED RETURN_MOVING[1], and anything
# else, a join another run published already, stays as it is. KEYS: the progress. ARGV: RETURNED_SECONDS.
PUBLISH_RETURN = (
    """
local progress = redis.call('GET', KEYS[1])
if progress == '%(return_staged)s' then
  redis.call('SET', KEYS[1], '%(first_moving)s', 'EX', ARGV[1])
elseif progress == '%(catch_up_staged)s' then
  redis.call('SET', KEYS[1], '%(catch_up_moving)s', 'EX', ARGV[1])
end
"""
    % SCRIPT_NAMES
)

# read_rows.py: a return forgotten (_forget_returns): its record and where it has got to are unlinked, for an own read
# state that ended or no longer returns, unless a published join of it is still being moved into the team's read
# state, which goes on to its end. KEYS: the record, the progress.
FORGET_RETURN = (
    """
local progress = redis.call('GET', KEYS[2]) or ''
if progress == '%(first_moving)s' or progress == '%(catch_up_moving)s' or string.match(progress, '^[mn]:') then
  return 0
end
redis.call('UNLINK', KEYS[1], KEYS[2])
return 1
"""
    % SCRIPT_NAMES
)

# read_rows.py: one step of clearing what an ended read state of one site held in Redis (_clean_ended): the stories of
# its site read set leave the person's read set, then those of its site manual unreads leave the person's manual
# unreads, and once both are through, the site's sets and stored unread story lists are unlinked, which frees them off
# the story Redis's main thread however large they are. The first step stops the fill the read state had under way
# (FILL_STEP). A step stops at once, clearing nothing more, when a start of the same site has been published since,
# which takes it off the list of ended read states (PUBLISH_START). KEYS: the person's site read set, read set, site
# manual unreads, manual unreads, zU and zUP of the site, the start's progress, the list of ended read states. ARGV:
# "r:<cursor>" or "u:<cursor>", COPY_STEP, "<user id>:<feed id>". Returns the next "r:<cursor>" or "u:<cursor>", ""
# once cleared, or false when stopped.
CLEAN_STEP = (
    """
if redis.call('SISMEMBER', KEYS[8], ARGV[3]) == 0 then return false end
if ARGV[1] == 'r:0' then
  local progress = redis.call('GET', KEYS[7])
  if progress and string.match(progress, '^[%(filling)s]:') then redis.call('DEL', KEYS[7]) end
end
local phase, cursor = string.match(ARGV[1], '^(%%a):(%%d+)$')
if phase == 'r' then
  local reply = redis.call('SSCAN', KEYS[1], cursor, 'COUNT', ARGV[2])
  local members = reply[2]
  for i = 1, #members, %(batch)s do
    redis.call('SREM', KEYS[2], unpack(members, i, math.min(i + %(batch)s - 1, #members)))
  end
  if reply[1] ~= '0' then return 'r:' .. reply[1] end
  return 'u:0'
end
local reply = redis.call('ZSCAN', KEYS[3], cursor, 'COUNT', ARGV[2])
local entries = reply[2]
for i = 1, #entries, 2 do
  redis.call('ZREM', KEYS[4], entries[i])
end
if reply[1] ~= '0' then return 'u:' .. reply[1] end
redis.call('UNLINK', KEYS[1], KEYS[3], KEYS[5], KEYS[6])
return ''
"""
    % SCRIPT_NAMES
)


def lay_over(read_row, team_row, team_user, reader):
    """A teammate's own subscription to a team site, read by reader, made to show the site as the team keeps it: the
    columns of team_row, the subscription holding the site for the team, in TEAM_COLUMNS, as far as both were read with
    them. It carries team_row, whose training scores it, and team_user, that subscription's account, whose unread window
    it is read with (apps/reader/models.py calculate_feed_scores, story_hashes), and its saves never write those columns.
    """
    deferred = read_row.get_deferred_fields() | team_row.get_deferred_fields()
    for column in TEAM_COLUMNS:
        if column not in deferred:
            setattr(read_row, column, getattr(team_row, column))
    setattr(read_row, TEAM_COLUMNS_ATTR, frozenset(TEAM_COLUMNS))
    setattr(read_row, TEAM_ROW_ATTR, team_row)
    setattr(read_row, TEAM_USER_ATTR, team_user)
    read_row.user = reader
    return read_row


def team_row_of(subscription):
    """The subscription holding the site for the team that a teammate's own read state carries (lay_over), or the
    subscription itself."""
    return getattr(subscription, TEAM_ROW_ATTR, None) or subscription


def seat_ids(team):
    return list(
        TeamMember.objects.filter(team_id=team.pk, status=TeamMember.STATUS_ACTIVE).values_list(
            "user_id", flat=True
        )
    )


def wanted_read_rows(team, tree=None, feed_ids=None):
    """{(user_id, feed_id): mode} of everyone holding a seat on this active team, the account holding its sites aside,
    for each team site they see, or only those among feed_ids: the most shared mode of the folders holding it that they
    see. Those in OWN_READ_MODES keep their own read state of the site. Reads the team's folders (TeamFolderTree, three
    queries) unless tree is given, and its seats, one query."""
    holder_id = team.state_holder_id
    people = [user_id for user_id in seat_ids(team) if user_id != holder_id]
    if not people:
        return {}
    tree = tree or TeamFolderTree(team)
    return tree.site_modes(people, feed_ids=feed_ids)


def end_read_rows(team, feed_ids=None, user_ids=None, keep_shared=True):
    """End the teammates' own read states of these sites, or of every site, of these people, or of everyone, whose
    reason went: the person holds no seat, holds the team's sites, no longer sees the site in a team folder, or the
    team is not active. Call it in the transaction of the change that took the reason away, under the team row lock,
    once the change is made. With keep_shared, one whose site the person now sees in a shared folder is left for the
    task, which applies the rule for whose reads become the team's first (settle_read_rows): it is a team site of
    theirs still, so the team's read state is served in its place meanwhile. Returns how many ended. One query when
    there is nothing to end."""
    rows = TeamReadRow.objects.filter(team_id=team.pk)
    if feed_ids is not None:
        rows = rows.filter(feed_id__in=list(feed_ids))
    if user_ids is not None:
        rows = rows.filter(user_id__in=list(user_ids))
    existing = list(rows.values_list("pk", "user_id", "feed_id"))
    if not existing:
        return 0
    if team.status == Team.STATUS_ACTIVE and team.owner_id:
        modes = wanted_read_rows(team, feed_ids={feed_id for _, _, feed_id in existing})
    else:
        modes = {}
    return _end_unwanted(team.pk, existing, modes, keep_shared)


def _end_unwanted(team_id, existing, modes, keep_shared):
    """Of existing, (TeamReadRow id, user_id, feed_id) each, end those modes, wanted_read_rows's answer, no longer calls
    for (end_read_rows), whose caller settles the team once it commits. Returns how many ended."""
    ending = _unwanted(existing, modes, keep_shared)
    _end(team_id, ending)
    return len(ending)


def _unwanted(existing, modes, keep_shared):
    """The rows of existing, (TeamReadRow id, user_id, feed_id) each, that modes no longer calls for: whose person keeps
    no own read state of the site, or, without keep_shared, reads it with the team."""
    ending = []
    for row_id, user_id, feed_id in existing:
        mode = modes.get((user_id, feed_id))
        if mode in OWN_READ_MODES or (keep_shared and mode == TeamFolder.MODE_SHARED):
            continue
        ending.append((row_id, user_id, feed_id))
    return ending


def end_person_read_rows(team_id, user_id):
    """End every own read state this person keeps of the team's sites: their seat ended. Call it in that transaction.
    Settles the team once it commits when one ended with its subscription, so what that held in Redis is cleared. One
    query when they keep none."""
    rows = TeamReadRow.objects.filter(team_id=team_id, user_id=user_id).values_list(
        "pk", "user_id", "feed_id"
    )
    if _end(team_id, list(rows)):
        _settle_on_commit(team_id)


def end_team_read_rows(team_id, settling=False):
    """End every own read state anyone keeps of the team's sites: the team is no longer active. Call it in that
    transaction. Settles the team once it commits when one ended with its subscription, unless settling, a run of the
    task that clears them itself. One query when nobody keeps one."""
    rows = TeamReadRow.objects.filter(team_id=team_id).values_list("pk", "user_id", "feed_id")
    if _end(team_id, list(rows)) and not settling:
        _settle_on_commit(team_id)


def _end(team_id, rows):
    """Each of rows, (TeamReadRow id, user_id, feed_id), ends: the record goes, and the subscription with it unless the
    person's own folders place the site, where it stays theirs with the reads it gathered, counted again. What a
    subscription that goes held in Redis is listed for the next run of the task to clear (ended_key, _clean_ended), which
    its caller makes sure of. One query for each person's folders. Returns the (user_id, feed_id) of those listed.
    """
    if not rows:
        return []
    by_person = {}
    for _, user_id, feed_id in rows:
        by_person.setdefault(user_id, []).append(feed_id)
    dropped = Q(pk__in=[])
    kept = Q(pk__in=[])
    cleared = []
    for user_id, feed_ids in by_person.items():
        placed = set(tree_feed_ids(_personal_tree(user_id)))
        dropped_ids = [feed_id for feed_id in feed_ids if feed_id not in placed]
        kept_ids = [feed_id for feed_id in feed_ids if feed_id in placed]
        if dropped_ids:
            dropped |= Q(user_id=user_id, feed_id__in=dropped_ids)
            cleared += [(user_id, feed_id) for feed_id in dropped_ids]
        if kept_ids:
            kept |= Q(user_id=user_id, feed_id__in=kept_ids)
    TeamReadRow.objects.filter(pk__in=[row_id for row_id, _, _ in rows]).delete()
    # read_rows.py: a subscription that holds a team's site for the team stays, such as one whose person took the team
    # over and holds its sites now (apps/team/state_move.py).
    held_for_a_team = Exists(
        TeamFeed.objects.filter(
            Q(team__owner_id=OuterRef("user_id")) | Q(team__state_user_id=OuterRef("user_id")),
            feed_id=OuterRef("feed_id"),
        )
    )
    UserSubscription.objects.filter(dropped).exclude(held_for_a_team).delete()
    UserSubscription.objects.filter(kept).update(needs_unread_recalc=True)
    if cleared:
        _list_ended(team_id, cleared)
    logging.info(" ---> Ended %s own read states of team sites for %s people" % (len(rows), len(by_person)))
    return cleared


def copy_key(team_id, user_id, feed_id):
    """TRC:{team}:{user}:{feed}: where a start of a person's read state of a site has got to, staging (STAGE_STEP) and
    then filling (FILL_STEP), kept COPY_PROGRESS_SECONDS from its last step. It goes once the fill is done, with its
    staging when that is thrown away (DISCARD_COPY), and when the clearing of the read state begins (CLEAN_STEP).
    """
    return "TRC:%s:%s:%s" % (team_id, user_id, feed_id)


def copy_reads_key(team_id, user_id, feed_id):
    """TRCR:{team}:{user}:{feed}: the read stories a start stages for a person's read state of a site (STAGE_STEP),
    which nothing reads, kept COPY_PROGRESS_SECONDS from its last step, renamed over the person's read set of the site
    when published (PUBLISH_START) and unlinked when thrown away (DISCARD_COPY)."""
    return "TRCR:%s:%s:%s" % (team_id, user_id, feed_id)


def copy_unreads_key(team_id, user_id, feed_id):
    """TRCU:{team}:{user}:{feed}: the manual unreads a start stages for a person's read state of a site, kept, published
    and thrown away with copy_reads_key."""
    return "TRCU:%s:%s:%s" % (team_id, user_id, feed_id)


def returned_key(team_id, row_id):
    """TRS:{team}:{read row}: what a return to shared of an own read state, by its record's id, has staged of the
    person's read stories of the site (RETURN_STEP): a sorted set holding each with 1 while it waits to join the team's
    read state and 0 once joined or held by the team's already, kept RETURNED_SECONDS from its last step for the catch
    up, and unlinked once the read state ends or no longer returns (FORGET_RETURN)."""
    return "TRS:%s:%s" % (team_id, row_id)


def return_key(team_id, row_id):
    """TRP:{team}:{read row}: where a return to shared of an own read state, by its record's id, has got to, and when its
    first join was whole (RETURN_STEP), kept RETURNED_SECONDS from its last step and unlinked with returned_key. A
    record of the same person and site made since has its own, and with it its own join and interval."""
    return "TRP:%s:%s" % (team_id, row_id)


def _return_keys(team_id, row):
    """(returned_key, return_key) of the return of an own read state, (TeamReadRow id, user_id, feed_id): its record's
    id alone names them."""
    row_id = row[0]
    return returned_key(team_id, row_id), return_key(team_id, row_id)


def ended_key(team_id):
    """TRE:{team}: "<user id>:<feed id>" of each own read state that ended with its subscription, whose sets in Redis
    the task clears (_clean_ended), which removes each once cleared. Kept ENDED_SECONDS from the last one listed.
    """
    return "TRE:%s" % team_id


def _list_ended(team_id, pairs):
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = r.pipeline()
    pipeline.sadd(ended_key(team_id), *["%s:%s" % pair for pair in pairs])
    pipeline.expire(ended_key(team_id), ENDED_SECONDS)
    pipeline.execute()


def _settle_taught(team, tree, modes):
    """Keep when each read state of each team site began to teach the team's relevance after a time read only in
    personal folders (TeamSiteTaught): a teammate's own, from modes (wanted_read_rows), and the team's own, read by the
    account holding its sites in the most shared mode of every folder holding the site (TeamFolderTree.team_site_modes).
    One read that way only in personal folders keeps a row with no moment. One whose row has no moment and that teaches
    now takes this moment, whatever change made it teach: a folder's mode, a site added to or moved into a shared or
    read receipts folder, a folder shared with more people or moved under one that is. One that teaches with no row has
    taught all along and is never bounded. A row goes once its person no longer gets the site, or its moment is older
    than TeamSiteTaught.KEPT. Call it under the team row lock. Nothing is read or written for a team with no personal
    folder that keeps no rows (Team.keeps_taught_since). Returns whether a moment the site map reads changed, for the
    caller to raise the team's folders_version (apps/team/folders.py team_site_map)."""
    if not team.keeps_taught_since and not tree.has_personal_folder():
        return False
    now = datetime.datetime.now()
    cutoff = now - TeamSiteTaught.KEPT
    current = dict(modes)
    current.update({(None, feed_id): mode for feed_id, mode in tree.team_site_modes().items()})
    rows = {
        (user_id, feed_id): (row_id, since)
        for row_id, user_id, feed_id, since in TeamSiteTaught.objects.filter(team_id=team.pk).values_list(
            "pk", "user_id", "feed_id", "taught_since"
        )
    }
    gone, now_personal, taught = [], [], []
    for key, (row_id, since) in rows.items():
        mode = current.get(key)
        if mode is None:
            gone.append(row_id)
        elif mode == TeamFolder.MODE_PERSONAL:
            if since is not None:
                now_personal.append(row_id)
        elif since is None:
            taught.append(row_id)
        elif since < cutoff:
            gone.append(row_id)
    made = [
        TeamSiteTaught(team_id=team.pk, user_id=user_id, feed_id=feed_id)
        for (user_id, feed_id), mode in current.items()
        if mode == TeamFolder.MODE_PERSONAL and (user_id, feed_id) not in rows
    ]
    TeamSiteTaught.objects.filter(pk__in=gone).delete()
    TeamSiteTaught.objects.filter(pk__in=now_personal).update(taught_since=None)
    TeamSiteTaught.objects.filter(pk__in=taught).update(taught_since=now)
    TeamSiteTaught.objects.bulk_create(made, ignore_conflicts=True)
    _keeps_taught_since(team, bool(made) or len(rows) > len(gone))
    return bool(taught or now_personal)


def _keeps_taught_since(team, keeps):
    if bool(team.keeps_taught_since) != keeps:
        Team.objects.filter(pk=team.pk).update(keeps_taught_since=keeps or None)
        team.keeps_taught_since = keeps or None


def _note_started(team, recorded, modes):
    """For own read states just started (start_read_rows), as their person reads them now (modes): one in a personal
    folder keeps a row with no moment (TeamSiteTaught), so the moment it stops being personal is kept whatever change
    and whichever run comes first, and one in a read receipts folder, started as a copy of the team's read state, takes
    the team's own moment for the site when that is later than its own, since the copy holds what the team's read
    state held. Call it under the team row lock. Nothing is asked of a team that keeps no rows and has no read state in
    a personal folder among these. Returns whether a moment the site map reads was written or cleared, for the caller
    to raise the team's folders_version in the same transaction (apps/team/folders.py team_site_map)."""
    personal = [pair for pair in recorded if modes.get(pair) == TeamFolder.MODE_PERSONAL]
    if not recorded or (not personal and not team.keeps_taught_since):
        return False
    feeds = sorted({feed_id for _, feed_id in recorded})
    rows = {
        (user_id, feed_id): (row_id, since)
        for row_id, user_id, feed_id, since in TeamSiteTaught.objects.filter(
            team_id=team.pk, feed_id__in=feeds
        ).values_list("pk", "user_id", "feed_id", "taught_since")
    }
    cleared = [rows[pair][0] for pair in personal if pair in rows and rows[pair][1] is not None]
    TeamSiteTaught.objects.filter(pk__in=cleared).update(taught_since=None)
    made = [
        TeamSiteTaught(team_id=team.pk, user_id=user_id, feed_id=feed_id)
        for user_id, feed_id in personal
        if (user_id, feed_id) not in rows
    ]
    taught = []
    for user_id, feed_id in sorted(set(recorded) - set(personal)):
        team_since = rows.get((None, feed_id), (None, None))[1]
        own = rows.get((user_id, feed_id))
        if team_since is None or (own and (own[1] is None or own[1] >= team_since)):
            continue
        taught.append((user_id, feed_id))
        if own:
            TeamSiteTaught.objects.filter(pk=own[0]).update(taught_since=team_since)
        else:
            made.append(
                TeamSiteTaught(team_id=team.pk, user_id=user_id, feed_id=feed_id, taught_since=team_since)
            )
    TeamSiteTaught.objects.bulk_create(made, ignore_conflicts=True)
    if made:
        _keeps_taught_since(team, True)
    return bool(cleared or taught)


def _join_taught(team, rows):
    """Own read states returning to shared (rows, (TeamReadRow id, user_id, feed_id) each) join the team's read state
    (shared_state_on_return), so the team's own moment of each site becomes the latest of its own and theirs
    (TeamSiteTaught): what any of them read before their moment joins the team's read state too. One whose row has no
    moment yet, read only in personal folders until this return, counts as now. Call it under the team row lock.
    Nothing is asked of a team that keeps no rows. Returns whether the team's moment of a site moved."""
    if not team.keeps_taught_since:
        return False
    now = datetime.datetime.now()
    feeds = sorted({feed_id for _, _, feed_id in rows})
    stamps = {
        (user_id, feed_id): (row_id, since)
        for row_id, user_id, feed_id, since in TeamSiteTaught.objects.filter(
            team_id=team.pk, feed_id__in=feeds
        ).values_list("pk", "user_id", "feed_id", "taught_since")
    }
    moved = False
    for feed_id in feeds:
        theirs = [
            stamps[(user_id, feed)][1] or now
            for _, user_id, feed in rows
            if feed == feed_id and (user_id, feed) in stamps
        ]
        if not theirs:
            continue
        latest = max(theirs)
        team_row = stamps.get((None, feed_id))
        if team_row and team_row[1] is not None and team_row[1] >= latest:
            continue
        if team_row:
            TeamSiteTaught.objects.filter(pk=team_row[0]).update(taught_since=latest)
        else:
            TeamSiteTaught.objects.create(team_id=team.pk, user_id=None, feed_id=feed_id, taught_since=latest)
        moved = True
    return moved


def _join_read_dates(team, returning):
    """The team's read date of each site in returning, {feed_id: [user ids]}, becomes the latest of its own and of
    theirs, since in a shared folder a mark by anyone is a mark for all. The update moves it only forward, decided by
    the database, so a mark of the site by anyone made while this ran stands. One query to read the dates, and one
    update for each site a later date moves."""
    holder_id = team.state_holder_id
    sites = sorted(returning)
    dates = _read_dates(returning)
    for feed_id in sites:
        latest = max(
            [dates[(user_id, feed_id)] for user_id in returning[feed_id] if dates.get((user_id, feed_id))],
            default=None,
        )
        if latest:
            UserSubscription.objects.filter(
                user_id=holder_id, feed_id=feed_id, mark_read_date__lt=latest
            ).update(mark_read_date=latest)


def _read_dates(returning):
    """{(user_id, feed_id): mark_read_date} of the own read states of returning, {feed_id: [user ids]}, in one query."""
    return {
        (row["user_id"], row["feed_id"]): row["mark_read_date"]
        for row in UserSubscription.objects.filter(
            user_id__in=sorted({user_id for people in returning.values() for user_id in people}),
            feed_id__in=sorted(returning),
        ).values("user_id", "feed_id", "mark_read_date")
    }


def shared_state_on_return(team_id, holder_id, rows, due=()):
    """The rule for whose reads become the team's when sites that teammates read on their own are read with the team
    again, decided on 2026-11-30: read by anyone is read. rows are the own read states, (TeamReadRow id, user_id,
    feed_id) each, of people who read their site with the team now, and due those whose join has had RETURN_CATCH_UP.

    Each site's team read state becomes the union of theirs: a story any of them read is read for the team, and a manual
    unread of the team's of a story anyone read goes (RETURN_STEP). The team's read date of the site becomes the latest
    of theirs (_join_read_dates), and the team's subscription is counted again once its people's own read states end.
    Who read a story stays what the team recorded of it (apps/team/reads.py): from read receipts the readers it named,
    and from a personal folder nobody, since nothing of a personal folder's reading was ever recorded. A person's own
    read state of a site they also follow on their own is the subscription that held it, the reading they brought to it
    when it started included.

    The moment a site is shared for someone, their reads and marks of it are the team's (apps/team/accounts.py). Each
    join of their own read state is staged, published under the team row lock only while they still read the site with
    the team (_return_page), and then moved into the team's read state held by holder_id. The catch up, RETURN_CATCH_UP
    after the first join was whole, joins in the same way what reached their own since from a request already running
    when the site became shared, read stories and a later read date alike, and only then do their own read states end.
    So no read is lost, and a story the team held when a join was staged and marked unread later is never read again
    by it. Each step reads COPY_STEP stories at most, carrying on from where a step that stopped got to, holding no
    lock. Returns {row: where its return has got to} once each waits for its publish or its catch up, or is caught up.
    """
    if not rows:
        return {}
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    return_step = r.register_script(RETURN_STEP)
    expires = _expires({feed_id for _, _, feed_id in rows})
    due = set(due)

    def run_step(pipeline, row):
        _, user_id, feed_id = row
        return_step(
            keys=[
                "RS:%s:%s" % (holder_id, feed_id),
                "RS:%s" % holder_id,
                "uU:%s:%s" % (holder_id, feed_id),
                "uU:%s" % holder_id,
                "zU:%s:%s" % (holder_id, feed_id),
                "zUP:%s:%s" % (holder_id, feed_id),
                "RS:%s:%s" % (user_id, feed_id),
                *_return_keys(team_id, row),
            ],
            # read_rows.py: the time a step makes a join whole is its moment, which the catch up waits from.
            args=[
                COPY_STEP,
                expires[feed_id],
                RETURNED_SECONDS,
                RETURNED_MARK,
                int(time.time()),
                "1" if row in due else "",
            ],
            client=pipeline,
        )

    def step_done(row, progress):
        if progress in (RETURN_STAGED, RETURN_CATCH_UP_STAGED, RETURN_CAUGHT_UP):
            return True
        return progress.startswith(RETURN_JOINED) and row not in due

    return _run_steps(r, rows, run_step, step_done)


def _run_steps(r, items, run_step, step_done):
    """Run each item's next step (run_step) until step_done, given the item and its step's answer, says it is done,
    COPY_ROUND items' steps a round trip outside a transaction, so Redis serves its other clients between steps.
    Returns {item: its last answer}."""
    answers = {}
    waiting = list(items)
    while waiting:
        still = []
        for start in range(0, len(waiting), COPY_ROUND):
            batch = waiting[start : start + COPY_ROUND]
            pipeline = r.pipeline(transaction=False)
            for item in batch:
                run_step(pipeline, item)
            for item, answer in zip(batch, pipeline.execute()):
                answers[item] = answer
                if not step_done(item, answer):
                    still.append(item)
        waiting = still
    return answers


def settle_read_rows_on_commit(team):
    """Once the change being made to this team commits, start and end its teammates' own read states (settle_read_rows),
    in a task, so the change's request pays for one row and one queued task. Call it in the change's transaction.
    """
    _settle_on_commit(team.pk)


def _settle_on_commit(team_id):
    # read_rows.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py, which imports
    # this module.
    from apps.team.tasks import SettleTeamReadRows

    now = datetime.datetime.now()
    TeamReadRowSettling.objects.update_or_create(
        team_id=team_id, defaults={"created_date": now, "progress_date": now}
    )
    transaction.on_commit(lambda: SettleTeamReadRows.delay(team_id=team_id))


def settle_read_rows(team_id, catching_up=False):
    """Settle a team's own read states: keep when each read state of each site began to teach the team's relevance
    after a time read only in personal folders (_settle_taught), end every one whose reason went, join to the team's
    every one whose site its person now reads with the team and end it once the catch up has had RETURN_CATCH_UP
    (shared_state_on_return), start every one the team's folders call for that hasn't started, SETTLE_PAGE_SIZE at a
    time, carry on the fill of any start published whose fill stopped part way, and clear what ended ones held in Redis
    (_clean_ended). Whenever a join waits, this queues a run for the first moment one of the joins waiting has had the
    whole interval, catching_up naming such a run, and every run catches up each join that is due by then, whatever
    queued it. The team's TeamReadRowSettling is forgotten once nothing waits, unless a change wrote it again
    meanwhile, and the hourly sweep queues a run for one whose task was lost (finish_left_read_rows). Each decision is
    made in a short transaction under the team row lock that reads the team, its folders and its people again and does
    only what they still call for, and the staging and moving between are done a step at a time holding no lock, so a
    run can stop at any step and run again, and two runs at once each do part of the work. Returns (how many started,
    how many ended)."""
    # read_rows.py: apps/team/tasks.py imports apps/team/grants.py, which imports apps/team/sites.py, which imports
    # this module.
    from apps.team.tasks import SettleTeamReadRows

    run_started = datetime.datetime.now()
    started = ended = 0
    due = None
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team:
            return started, ended
        if team.status != Team.STATUS_ACTIVE or not team.owner_id:
            ended = TeamReadRow.objects.filter(team_id=team.pk).count()
            end_team_read_rows(team.pk, settling=True)
            missing, returning_sites, filling = [], [], []
        else:
            tree = TeamFolderTree(team)
            modes = wanted_read_rows(team, tree=tree)
            if _settle_taught(team, tree, modes):
                Team.bump_folders_version(team.pk)
            existing = list(
                TeamReadRow.objects.filter(team_id=team.pk).values_list("pk", "user_id", "feed_id")
            )
            # read_rows.py: whoever no longer gets the site, or holds the team's sites now, gives the team nothing.
            ending = _unwanted(existing, modes, keep_shared=True)
            _end(team.pk, ending)
            ended = len(ending)
            kept = {(user_id, feed_id) for _, user_id, feed_id in existing}
            returning_sites = sorted(
                {
                    feed_id
                    for user_id, feed_id in kept
                    if modes.get((user_id, feed_id)) == TeamFolder.MODE_SHARED
                }
            )
            missing = sorted(
                pair for pair, mode in modes.items() if mode in OWN_READ_MODES and pair not in kept
            )
            filling = _left_over(team.pk, sorted(set(existing) - set(ending)), modes)
        TeamReadRowSettling.objects.filter(team_id=team_id).update(progress_date=datetime.datetime.now())
    _fill_copies(team_id, filling)
    for start in range(0, len(returning_sites), RETURN_PAGE_SIZE):
        page_due, page_ended = _return_page(team_id, returning_sites[start : start + RETURN_PAGE_SIZE])
        if page_due is not None:
            due = page_due if due is None else min(due, page_due)
        ended += page_ended
    for start in range(0, len(missing), SETTLE_PAGE_SIZE):
        team = Team.objects.filter(pk=team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            break
        started += start_read_rows(team, team.state_holder_id, missing[start : start + SETTLE_PAGE_SIZE])
        TeamReadRowSettling.objects.filter(team_id=team_id).update(progress_date=datetime.datetime.now())
    _clean_ended(team_id)
    if due is not None:
        SettleTeamReadRows.apply_async(
            kwargs={"team_id": team_id, "catching_up": True}, countdown=max(0, due - int(time.time()))
        )
    else:
        TeamReadRowSettling.objects.filter(team_id=team_id, created_date__lte=run_started).delete()
    if started or ended:
        logging.info(
            " ---> Settled team %s's own read states: %s started, %s ended" % (team_id, started, ended)
        )
    return started, ended


def _left_over(team_id, rows, modes):
    """Of these recorded own read states, (TeamReadRow id, user_id, feed_id) each, as modes (wanted_read_rows) has them
    now: the (user_id, feed_id) of each whose start was published and whose fill stopped part way, for the caller to
    carry on (_fill_copies). The return of each that no longer returns is forgotten here (_forget_returns), so a return
    of it later has a join and an interval of its own. Call it under the team row lock. One round trip, and none for
    no rows."""
    if not rows:
        return []
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    stopped = [row for row in rows if modes.get((row[1], row[2])) != TeamFolder.MODE_SHARED]
    states = r.mget(
        [copy_key(team_id, user_id, feed_id) for _, user_id, feed_id in rows]
        + [_return_keys(team_id, row)[1] for row in stopped]
    )
    _forget_returns(r, team_id, [row for row, state in zip(stopped, states[len(rows) :]) if state])
    return [
        (user_id, feed_id)
        for (_, user_id, feed_id), state in zip(rows, states)
        if state and state.startswith(FILLING_PHASES)
    ]


def _return_page(team_id, feed_ids):
    """One page of sites returning to shared (shared_state_on_return). The own read states of these sites whose people
    read them with the team now are staged holding no lock: a first join for one that has none, and the catch up for
    one whose join has had RETURN_CATCH_UP, whichever run of the task comes first after its interval. Then, under the
    team row lock with the team's folders, people and records read again, each staged join of a read state that still
    returns, by its record's id, is published, with the team's read date of its site and its moment (_join_taught),
    and the return of one that no longer returns is forgotten, nothing of it joined. The published joins are moved into
    the team's read state holding no lock, and then, under the lock again, each caught up read state whose record still
    returns ends, the team's subscription marked to be counted again. Returns (the Unix time the earliest join left
    waiting has had the whole interval, or None when none waits, how many ended)."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    team = Team.objects.filter(pk=team_id).first()
    if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
        return None, 0
    rows = _returning_rows(team, feed_ids)
    if not rows:
        return None, 0
    _stage_returns(r, team_id, team.state_holder_id, rows)
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, 0
        still = set(_returning_rows(team, feed_ids))
        states = _return_states(r, team_id, rows)
        publishing = [
            row for row in rows if row in still and states[row] in (RETURN_STAGED, RETURN_CATCH_UP_STAGED)
        ]
        if publishing:
            returning = {}
            for _, user_id, feed_id in publishing:
                returning.setdefault(feed_id, []).append(user_id)
            _join_read_dates(team, returning)
            if _join_taught(team, [row for row in publishing if states[row] == RETURN_STAGED]):
                Team.bump_folders_version(team.pk)
        holder_id = team.state_holder_id
    _publish_returns(r, team_id, publishing)
    _forget_returns(r, team_id, [row for row in rows if row not in still])
    shared_state_on_return(team_id, holder_id, [row for row in rows if row in still])
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        if not team or team.status != Team.STATUS_ACTIVE or not team.owner_id:
            return None, 0
        still = set(_returning_rows(team, feed_ids))
        states = _return_states(r, team_id, rows)
        ending = [row for row in rows if row in still and states[row] == RETURN_CAUGHT_UP]
        if ending:
            _end(team.pk, ending)
            UserSubscription.objects.filter(
                user_id=team.state_holder_id, feed_id__in=sorted({feed_id for _, _, feed_id in ending})
            ).update(needs_unread_recalc=True)
        TeamReadRowSettling.objects.filter(team_id=team_id).update(progress_date=datetime.datetime.now())
    _forget_returns(r, team_id, ending + [row for row in rows if row not in still])
    interval = int(RETURN_CATCH_UP.total_seconds())
    joined = [_joined_at(states[row]) for row in rows if row in still and row not in ending]
    waiting = [joined_at + interval for joined_at in joined if joined_at is not None]
    return (min(waiting) if waiting else None), len(ending)


def _stage_returns(r, team_id, holder_id, rows):
    """Each of rows, returning own read states, staged as far as it goes before its publish (RETURN_STEP): its first
    join, or its catch up once the first has had RETURN_CATCH_UP. A join published already and still being moved goes
    on to its end."""
    now = int(time.time())
    interval = int(RETURN_CATCH_UP.total_seconds())
    due = [
        row
        for row, state in _return_states(r, team_id, rows).items()
        if _joined_at(state) is not None and _joined_at(state) + interval <= now
    ]
    shared_state_on_return(team_id, holder_id, rows, due=due)


def _return_states(r, team_id, rows):
    """{row: where its return has got to (return_key), or None} of these own read states, in one round trip."""
    return dict(zip(rows, r.mget([_return_keys(team_id, row)[1] for row in rows])))


def _publish_returns(r, team_id, rows):
    """Publish the staged join of each of these returning own read states (PUBLISH_RETURN), decided under the team row
    lock that committed just before, so it is moved into the team's read state from now on. One round trip."""
    if not rows:
        return
    publish = r.register_script(PUBLISH_RETURN)
    pipeline = r.pipeline(transaction=False)
    for row in rows:
        publish(keys=[_return_keys(team_id, row)[1]], args=[RETURNED_SECONDS], client=pipeline)
    pipeline.execute()


def _forget_returns(r, team_id, rows):
    """Forget the return of each of these own read states (FORGET_RETURN), ended or no longer returning: its record and
    progress are unlinked, unless a published join of it is still being moved. One round trip."""
    if not rows:
        return
    forget = r.register_script(FORGET_RETURN)
    pipeline = r.pipeline(transaction=False)
    for row in rows:
        forget(keys=list(_return_keys(team_id, row)), client=pipeline)
    pipeline.execute()


def _returning_rows(team, feed_ids):
    """[(TeamReadRow id, user_id, feed_id)] of the own read states of these sites whose people read them with the team
    now."""
    modes = wanted_read_rows(team, feed_ids=feed_ids)
    return [
        (row_id, user_id, feed_id)
        for row_id, user_id, feed_id in TeamReadRow.objects.filter(
            team_id=team.pk, feed_id__in=feed_ids
        ).values_list("pk", "user_id", "feed_id")
        if modes.get((user_id, feed_id)) == TeamFolder.MODE_SHARED
    ]


def _joined_at(state):
    """The Unix time a return's first join was whole, from where it has got to (return_key), or None while it isn't,
    or once its catch up has begun."""
    if state and state.startswith(RETURN_JOINED):
        return int(state[len(RETURN_JOINED) :])
    return None


def _clean_ended(team_id):
    """Clear what the own read states listed as ended (ended_key) held in Redis: the site's read set and manual unreads,
    and their stories in the person's read set and manual unreads, but not their Read stories list, which holds only
    what they read themselves. Which are cleared is decided under the team row lock: one whose person has a subscription
    to the site again, their own or a start's, keeps everything and leaves the list, and one still recorded stays
    listed for a later run, as its end may not have committed yet, or was undone, until the list's lifetime ends. The
    clearing runs COPY_STEP stories at a time holding no lock, stops the fill its read state had under way, and stops
    for any of them that a start publishes meanwhile, which takes it off the list. Returns how many were cleared.
    """
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    listed = sorted(r.smembers(ended_key(team_id)))
    if not listed:
        return 0
    pairs = [tuple(int(part) for part in member.split(":")) for member in listed]
    users = sorted({user_id for user_id, _ in pairs})
    feeds = sorted({feed_id for _, feed_id in pairs})
    with transaction.atomic():
        Team.objects.select_for_update().filter(pk=team_id).first()
        recorded = set(
            TeamReadRow.objects.filter(user_id__in=users, feed_id__in=feeds).values_list("user_id", "feed_id")
        )
        subscribed = set(
            UserSubscription.objects.filter(user_id__in=users, feed_id__in=feeds).values_list(
                "user_id", "feed_id"
            )
        )
    clearing = [pair for pair in pairs if pair not in recorded and pair not in subscribed]
    clean_step = r.register_script(CLEAN_STEP)
    cursors = {pair: "r:0" for pair in clearing}

    def run_step(pipeline, pair):
        user_id, feed_id = pair
        clean_step(
            keys=[
                "RS:%s:%s" % (user_id, feed_id),
                "RS:%s" % user_id,
                "uU:%s:%s" % (user_id, feed_id),
                "uU:%s" % user_id,
                "zU:%s:%s" % (user_id, feed_id),
                "zUP:%s:%s" % (user_id, feed_id),
                copy_key(team_id, user_id, feed_id),
                ended_key(team_id),
            ],
            args=[cursors[pair], COPY_STEP, "%s:%s" % pair],
            client=pipeline,
        )

    def step_done(pair, answer):
        # read_rows.py: "" once cleared, None once a start published since stopped it, or where to go on from.
        if answer:
            cursors[pair] = answer
        return not answer

    answers = _run_steps(r, clearing, run_step, step_done)
    cleared = [pair for pair in clearing if answers.get(pair) == ""]
    done_with = [member for member, pair in zip(listed, pairs) if pair not in recorded]
    if done_with:
        r.srem(ended_key(team_id), *done_with)
    if cleared:
        logging.info(" ---> Cleared %s ended own read states of team %s's sites" % (len(cleared), team_id))
    return len(cleared)


def finish_left_read_rows(now=None):
    """Queue the settling of every team whose TeamReadRowSettling no page has moved on for READ_ROWS_LEFT_AFTER: its
    task was lost between the commit and the queue, or ran out of retries (apps/team/tasks.py SettleTeamReadRows). Each
    is queued as a catch up, and catches up every join that has had RETURN_CATCH_UP, which READ_ROWS_LEFT_AFTER is well
    past."""
    from apps.team.tasks import SettleTeamReadRows

    cutoff = (now or datetime.datetime.now()) - READ_ROWS_LEFT_AFTER
    for team_id in list(
        TeamReadRowSettling.objects.filter(progress_date__lt=cutoff)
        .order_by("team_id")
        .values_list("team_id", flat=True)
    ):
        SettleTeamReadRows.delay(team_id=team_id, catching_up=True)


def start_read_rows(team, holder_id, pairs):
    """Start these people's own read states of these sites, (user_id, feed_id) each, as copies of the team's read state
    on holder_id's subscriptions: each pair's copy is staged a step at a time holding no lock the caller doesn't hold
    (_stage_copies), and then, under the team row lock with the team's folders and people read again, each pair whose
    person still keeps their own read state of the site and whose staging is whole is published: recorded, the
    person's subscription to the site made from the team's, placed in none of their folders, or their own taking the
    later of the two read dates, and the staged sets renamed over the person's sets of the site (_publish_copies).
    Every other staging is thrown away, so nothing of it reaches the person. Once the publish commits, the person's
    sets of every read story and manual unread take what was published (_fill_copies), before this returns, so a pair
    started here has a whole copy, a record and a subscription. A pair recorded meanwhile by another start is left to
    it. Returns how many this started."""
    return len(_start(team.pk, holder_id, pairs)[0])


def start_own_read_states(team, user_id, feed_ids):
    """A mark's start of the person's own read state of these sites (apps/team/accounts.py ensure_read_rows): as
    start_read_rows starts them, finishing a staging the task began, with the team's folders and people read again
    under the team row lock, so a site the person no longer keeps their own read state of is never started and nothing
    of the team's reaches their sets. Returns {feed_id: the mode the person reads it in now, or None when they don't
    get it in any team folder} of the sites not started: one shared for them now is read with the team, and one they
    don't get is the team's no longer."""
    _, refused = _start(team.pk, team.state_holder_id, [(user_id, feed_id) for feed_id in feed_ids])
    return {feed_id: mode for (_, feed_id), mode in refused.items()}


def _start(team_id, holder_id, pairs):
    """Start these pairs (start_read_rows). Returns (the pairs this started, {pair: the mode its person reads it in
    now, or None} of those not started because the person no longer keeps their own read state of the site). A pair
    whose staging wasn't whole at its publish is staged again, START_ATTEMPTS times at most; one still not whole then
    is left for the task, which its TeamReadRowSettling queues."""
    started, refused = [], {}
    pending = sorted(set(pairs))
    for _ in range(START_ATTEMPTS):
        if not pending:
            break
        _stage_copies(team_id, holder_id, pending)
        published = []
        with transaction.atomic():
            team = Team.objects.select_for_update().filter(pk=team_id).first()
            if not team:
                _discard_copies(team_id, pending)
                return started, {pair: None for pair in pending}
            modes = {}
            if team.status == Team.STATUS_ACTIVE and team.owner_id:
                modes = wanted_read_rows(team, feed_ids={feed_id for _, feed_id in pending})
            wanted = [pair for pair in pending if modes.get(pair) in OWN_READ_MODES]
            unwanted = [pair for pair in pending if modes.get(pair) not in OWN_READ_MODES]
            refused.update((pair, modes.get(pair)) for pair in unwanted)
            # read_rows.py: the staging for a site its person no longer keeps their own read state of goes, never
            # having reached a set of theirs.
            _discard_copies(team_id, unwanted)
            if team.state_holder_id != holder_id:
                # read_rows.py: the team's sites changed hands while this staged, from the account it staged from.
                _discard_copies(team_id, wanted)
                pending, holder_id = wanted, team.state_holder_id
                continue
            published, pending = _publish_copies(team, holder_id, wanted) if wanted else ([], [])
            if _note_started(team, published, modes):
                Team.bump_folders_version(team.pk)
            started += published
        _fill_copies(team_id, published)
    if pending:
        # read_rows.py: left for the task, as a run of it starts any read state that hasn't started.
        with transaction.atomic():
            _settle_on_commit(team_id)
    return started, refused


def _stage_copies(team_id, holder_id, pairs):
    """Each pair's staging of the team's read stories and manual unreads with the person's own (STAGE_STEP), carried on
    from where it got to, until it is whole or published."""
    if not pairs:
        return
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    stage_step = r.register_script(STAGE_STEP)

    def run_step(pipeline, pair):
        user_id, feed_id = pair
        stage_step(
            keys=[
                "RS:%s:%s" % (holder_id, feed_id),
                "RS:%s:%s" % (user_id, feed_id),
                "uU:%s:%s" % (holder_id, feed_id),
                "uU:%s:%s" % (user_id, feed_id),
                copy_reads_key(team_id, user_id, feed_id),
                copy_unreads_key(team_id, user_id, feed_id),
                copy_key(team_id, user_id, feed_id),
            ],
            args=[COPY_STEP, COPY_PROGRESS_SECONDS],
            client=pipeline,
        )

    _run_steps(r, pairs, run_step, lambda pair, progress: not progress.startswith(STAGING_PHASES))


def _discard_copies(team_id, pairs):
    """Throw these pairs' stagings away (DISCARD_COPY), the fill of a published one going on. One round trip."""
    if not pairs:
        return
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    discard = r.register_script(DISCARD_COPY)
    pipeline = r.pipeline(transaction=False)
    for user_id, feed_id in pairs:
        discard(
            keys=[
                copy_reads_key(team_id, user_id, feed_id),
                copy_unreads_key(team_id, user_id, feed_id),
                copy_key(team_id, user_id, feed_id),
            ],
            client=pipeline,
        )
    pipeline.execute()


def _publish_copies(team, holder_id, pairs):
    """Of these pairs, each wanted by the team's folders as just read again under the team row lock, publish those
    whose staging is whole (COPY_STAGED), in the caller's transaction: each is recorded, its subscription made or moved,
    and its staged sets renamed over the person's sets of the site (PUBLISH_START) just before that commits, one
    command each, so the person reads them from the moment the record does. Returns (the pairs published here, the
    pairs to stage again: one whose staging another start threw away, and one where a read state of the same site that
    ended since left its fill, forgotten here so the staging begins anew). A pair recorded already is neither, and
    neither is one whose site the holding account has no subscription to, with no read state of the team's to start
    from: their stagings go."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    progress = dict(zip(pairs, r.mget([copy_key(team.pk, *pair) for pair in pairs])))
    recorded_before = set(
        TeamReadRow.objects.filter(
            user_id__in=sorted({user_id for user_id, _ in pairs}),
            feed_id__in=sorted({feed_id for _, feed_id in pairs}),
        ).values_list("user_id", "feed_id")
    )
    pending = [pair for pair in pairs if pair not in recorded_before]
    staged = [pair for pair in pending if progress[pair] == COPY_STAGED]
    again = [pair for pair in pending if progress[pair] != COPY_STAGED]
    left = [pair for pair in again if (progress[pair] or "").startswith(FILLING_PHASES)]
    if left:
        r.delete(*[copy_key(team.pk, *pair) for pair in left])
    team_rows = {}
    if staged:
        team_rows = {
            row.feed_id: row
            for row in UserSubscription.objects.filter(
                user_id=holder_id, feed_id__in=sorted({feed_id for _, feed_id in staged})
            ).only(
                "feed_id",
                "mark_read_date",
                "last_read_date",
                "oldest_unread_story_date",
                "unread_count_neutral",
                "unread_count_positive",
                "unread_count_negative",
            )
        }
    recorded = _record(team.pk, [pair for pair in staged if pair[1] in team_rows])
    _discard_copies(team.pk, sorted((set(pairs) - set(pending)) | (set(staged) - set(recorded))))
    if not recorded:
        return [], again
    feed_ids = sorted({feed_id for _, feed_id in recorded})
    people = sorted({user_id for user_id, _ in recorded})
    own_rows = {
        (row.user_id, row.feed_id): row
        for row in UserSubscription.objects.filter(user_id__in=people, feed_id__in=feed_ids).only(
            "user_id", "feed_id", "mark_read_date"
        )
    }
    made, moved = [], []
    for user_id, feed_id in recorded:
        team_row = team_rows[feed_id]
        own_row = own_rows.get((user_id, feed_id))
        if own_row is None:
            made.append(
                UserSubscription(
                    user_id=user_id,
                    feed_id=feed_id,
                    active=True,
                    mark_read_date=team_row.mark_read_date,
                    last_read_date=team_row.last_read_date,
                    oldest_unread_story_date=team_row.oldest_unread_story_date,
                    unread_count_neutral=team_row.unread_count_neutral,
                    unread_count_positive=team_row.unread_count_positive,
                    unread_count_negative=team_row.unread_count_negative,
                    needs_unread_recalc=True,
                )
            )
        else:
            own_row.mark_read_date = max(own_row.mark_read_date, team_row.mark_read_date)
            own_row.needs_unread_recalc = True
            moved.append(own_row)
    UserSubscription.objects.bulk_create(made, ignore_conflicts=True)
    if moved:
        UserSubscription.objects.bulk_update(moved, ["mark_read_date", "needs_unread_recalc"])
    publish = r.register_script(PUBLISH_START)
    expires = _expires(feed_ids)
    pipeline = r.pipeline(transaction=False)
    for user_id, feed_id in recorded:
        publish(
            keys=[
                copy_reads_key(team.pk, user_id, feed_id),
                copy_unreads_key(team.pk, user_id, feed_id),
                "RS:%s:%s" % (user_id, feed_id),
                "uU:%s:%s" % (user_id, feed_id),
                "zU:%s:%s" % (user_id, feed_id),
                "zUP:%s:%s" % (user_id, feed_id),
                copy_key(team.pk, user_id, feed_id),
                ended_key(team.pk),
            ],
            args=[expires[feed_id], "%s:%s" % (user_id, feed_id), COPY_PROGRESS_SECONDS],
            client=pipeline,
        )
    pipeline.execute()
    return recorded, again


def _fill_copies(team_id, pairs):
    """Each published start's fill (FILL_STEP), carried on from where it got to, until it is done: the person's sets of
    every read story and manual unread take what their sets of the site hold."""
    if not pairs:
        return
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    fill_step = r.register_script(FILL_STEP)
    expires = _expires({feed_id for _, feed_id in pairs})

    def run_step(pipeline, pair):
        user_id, feed_id = pair
        fill_step(
            keys=[
                "RS:%s:%s" % (user_id, feed_id),
                "RS:%s" % user_id,
                "uU:%s:%s" % (user_id, feed_id),
                "uU:%s" % user_id,
                copy_key(team_id, user_id, feed_id),
            ],
            args=[COPY_STEP, expires[feed_id], COPY_PROGRESS_SECONDS],
            client=pipeline,
        )

    _run_steps(r, pairs, run_step, lambda pair, progress: not progress)


def _record(team_id, pairs):
    """Record these pairs as own read states of the team, each once whatever records it at the same moment: the pairs
    this insert recorded, in order, and nothing asked for no pairs. A pair a transaction not yet committed is
    recording waits for it."""
    if not pairs:
        return []
    now = datetime.datetime.now()
    values = []
    params = []
    for user_id, feed_id in pairs:
        values.append("(%s, %s, %s, %s)")
        params.extend([team_id, user_id, feed_id, now])
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO team_teamreadrow (team_id, user_id, feed_id, created_date) VALUES %s "
            "ON CONFLICT (user_id, feed_id) DO NOTHING RETURNING user_id, feed_id" % ", ".join(values),
            params,
        )
        return sorted(cursor.fetchall())


def _expires(feed_ids):
    """{feed_id: seconds} each site's read stories are kept, as RUserStory.mark_read keeps them, in one query."""
    archived = dict(Feed.objects.filter(pk__in=list(feed_ids)).values_list("pk", "archive_subscribers"))
    return {
        feed_id: (
            settings.DAYS_OF_STORY_HASHES_ARCHIVE if archived.get(feed_id) else settings.DAYS_OF_STORY_HASHES
        )
        * 24
        * 60
        * 60
        for feed_id in feed_ids
    }
