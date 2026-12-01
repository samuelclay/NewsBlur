"""Moving a team's state to its new owner's account when the team is handed to a teammate (apps/team/billing.py
_hand_over).

A team's sites are held on one account (apps/team/sites.py): each is that account's UserSubscription, with its read
state in Redis and its training, saved stories, notification setting and icon in Mongo, and teammates read them through
it (apps/team/accounts.py). Billing hands the plan, the roles and the grants over in one transaction. The state can't
move in it: it is up to 10,000 subscriptions with their Redis sets and Mongo documents. So the hand over leaves the
previous owner's account holding the state (Team.state_user) and writes a TeamStateMove, and a task moves it, a batch
of sites at a time (run_state_move):

- copy: the new owner's account gets the team's read state of each site, a copy that replaces whatever it had for
  the site, and the move keeps a record of that copy (its snapshot, beside the read state in Redis). Whatever the new
  account kept of its own for a site that is the team's (training, AI prompts, a notification setting, an icon,
  settings under the team's folders) goes, since the team's state wins for the team's sites. Teammates, the new owner
  among them, keep reading and writing through the previous owner's account meanwhile.
- flip: in one transaction under the team row lock the subscriptions change account and Team.state_user is cleared,
  so from then on everyone reads and writes the new owner's account. A site the new owner followed on their own keeps
  their subscription, which takes the team's columns, and stays in their folders. A site the previous owner also files
  in folders of their own stays theirs as their own, with a copy of the team's.
- settle: what was written to the previous account's read state of each site since its copy, the reads and unreads
  of requests that read the team there, is carried to the new one, and the training, prompts, notification settings,
  icons, folder settings and saved stories move. Where the new account already has one of these for the same thing,
  it was made since the flip and is the newer, so it stays.
- finish: a short while after the flip, what requests already under way at the flip wrote to the previous account is
  carried over once more, and the previous account's copy of the team's read state is cleared, with the snapshot.
  Last, the team's saves of sites that left the team before the hand over move too (_move_left_saves): they stay the
  team's on the account that holds its sites, to be the team's for everyone again if their site comes back
  (apps/team/saves.py), so the previous account keeps no save of the team's.

What the team taught Sort by relevance, kept on the same account in the team's scope, moves right after the flip, and
what requests in flight at the flip wrote to it moves at the finish (apps/relevance/handover.py).

The read state follows three rules. A change made on the new account since the flip always stands: a story the new
account holds otherwise than the move last wrote it there is the new account's for the rest of the move, and no pass
writes it again. What the previous account wrote late arrives: any other story the previous account changed since the
last pass over its site is carried. And the previous owner's own reading of a site they keep is never the team's:
nothing of a kept site moves once their seat has ended during the move, whatever seat they hold later, or without a
snapshot to compare against (previous_owner_leaving). No pass leaves a story both read and manually unread. Each site's
snapshot is one more copy of its read stories and manual unreads, as the move last wrote them to the new account, with
the stories the new account changed since: the copy takes it, each pass carries it on, the hourly sweep keeps it once
the move is old enough for it to near its end, and the finish clears it with the site (CATCH_UP_SITE, SNAPSHOT_KEPT).

In a read receipts or personal folder each teammate reads a site on a read state of their own, and the account holding
the team's sites reads the team's own (apps/team/read_rows.py), so a hand over changes whose read state is the team's.
Nobody's reading changes with it. The new owner's own read state of such a site, as it stands, becomes the team's on
their account at the flip: the copy leaves it alone, and the flip ends its record and gives their subscription the
team's title, mute, settings and training. The previous owner keeps the team's, which was their reading, as their own
from the flip on, their subscription recorded as it (TeamReadRow). A site whose own read state the new owner has not
started takes the team's as any other, carried until the flip's last step under the team row lock; a mark a request
that read the team before the flip writes to the previous account after that is the previous owner's own. After the
flip no pass carries, copies or clears the read state of a site read this way. Both owners see every folder, so a site is read this way by both or by neither.
A site the new owner reads with the team while an own read state of theirs is still recorded, a return to shared under
way, joins it to the team's at the copy, read by anyone being read, with the later read date (UNION_SITE). Everyone
else's own read state stays as it is, and the move starts any of them not yet started on a site whose read state
becomes the new owner's, so theirs doesn't change either (_new_owner_reading).

Every step finds what has already moved gone from where it was, or writes the same thing again, so a run that stops in
any batch is picked up from the batch it was in, by its task's retry or the hourly sweep (finish_left_state_moves), and
a move run again changes nothing. A run holds the team's move lock (a PostgreSQL advisory lock), so two never run at
once, and nothing holds a row lock across a long Mongo loop: the team row is locked only for the flip, which writes
Postgres and catches up once more those of the sites the previous owner reads on their own from then on whose read
state changed since the catch up before it, usually none (_flip), and the accounts' classifier locks only for one site's
training at a time, or for one batch's deletes of the new owner's own training. Redis is sent one script a site, at most MOVE_BATCH_SIZE of them in
one round trip, and saved stories are read SAVES_PAGE_SIZE at a time.

Until the move is done, changes to the team's folders and their sites, a second hand over and deleting either owner's
account are refused, and until the flip, the previous owner leaving or being removed, each with reason "team_moving"
(apps/team/sites.py lock_folder_change, apps/team/models.py, apps/team/lifecycle.py account_deletion_refusal), so
every phase works on the sites the team had when it was handed over. A lapse goes ahead: the sites it sets aside are
the previous account's, and the flip carries their records over (apps/team/lifecycle.py).

A team's view settings, read receipts and last reads, mutes' "who muted", undo records, activity, parked sites'
records and path moves are kept by team, not by account, and stay where they are.

A saved story the team saved, on a story the new owner had saved on their own, can't sit beside it: an account keeps
one save of a story. The new owner's own save stays theirs, and the team's goes to the teammate who saved it, as their
own save with their tags and notes, so neither is lost. When that teammate is the previous owner, it stays on their
account as their own."""

import datetime
import secrets
import time
from contextlib import contextmanager

import redis
from bson import ObjectId, json_util
from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.db.models import Exists, OuterRef, Q, Subquery
from mongoengine.errors import NotUniqueError
from pymongo import ReadPreference

from apps.analyzer.models import (
    SCOPED_CLASSIFIER_CLASSES,
    MClassifierPrompt,
    classifier_write_lock,
    matching_classifiers,
    move_classifier,
)
from apps.notifications.models import MUserClassifierNotification, MUserFeedNotification
from apps.profile.models import Profile
from apps.reader.models import MCustomFeedIcon, MFolderAutoMarkRead, UserSubscription
from apps.rss_feeds.models import Feed, MStarredStory, MStarredStoryCounts
from apps.team.folders import TeamFolderTree, publish_reload, team_seats
from apps.team.models import (
    Team,
    TeamFeed,
    TeamFolder,
    TeamFolderMember,
    TeamMember,
    TeamParkedSite,
    TeamReadRow,
    TeamSiteTaught,
    TeamStateMove,
)
from apps.team.move_to_team import SITE_TRAINING_CLASSES, _classifier_locks
from apps.team.read_rows import (
    OWN_READ_MODES,
    TEAM_COLUMNS,
    _record,
    settle_read_rows_on_commit,
    start_read_rows,
    wanted_read_rows,
)
from apps.team.saves import team_saves_changed
from apps.team.search_indexing import index_search_on_commit
from apps.team.sites import RECOUNT_BATCH_SIZE, _own_folder_feed_ids
from utils import log as logging

# state_move.py: how many sites one batch of a move takes, so each batch's Redis and Mongo work and its bookkeeping
# stay short however many sites the team has. It is also the most scripts one round trip to Redis carries.
MOVE_BATCH_SIZE = 500
# state_move.py: how many of the team's saved stories are read and moved at a time, so memory stays bounded however
# many saves one site holds.
SAVES_PAGE_SIZE = 200
# state_move.py: how long a site's snapshot is kept from the last time the move kept it: the copy starts it, each pass
# and the hourly sweep of a move older than SNAPSHOTS_RENEWED_AFTER keep it this long again (_keep_snapshots), and the
# finish deletes it as it clears the site. So a move keeps its snapshots for as long as it lasts, and what a move that
# is gone left lapses.
SNAPSHOT_KEPT = 7 * 24 * 60 * 60
# state_move.py: how old a move is when the hourly sweep starts keeping every one of its snapshots, moving or not:
# half their lifetime, so each is kept again long before it could lapse (finish_left_state_moves).
SNAPSHOTS_RENEWED_AFTER = datetime.timedelta(seconds=SNAPSHOT_KEPT // 2)
# state_move.py: how long the mark of the previous owner's leaving lasts (previous_owner_leaving). It only has to
# outlast the transaction that sets it and a batch already under way when that commits, after which the move's record
# carries the departure, and it bounds how long the move waits on a mark whose seat's end never committed.
LEAVING_MARK_KEPT = 10 * 60
# state_move.py: how long the move waits before it looks again at a mark of the previous owner's leaving that has no
# record behind it yet (_departure_deciding).
DEPARTURE_WAIT = 10
# state_move.py: what _departure answers while the mark of the previous owner's leaving is set with no record of it on
# the move: a seat's end not decided yet, which the move waits on rather than acts on.
DEPARTURE_DECIDING = "deciding"
# state_move.py: the mark of the previous owner's leaving, and the capture of the team's folder state taken with it,
# each deleted only while it still holds the token the seat's end that set it gave it, so an end that did not commit
# never takes away a later one's. KEYS: the mark, the capture. ARGV: the token, CAPTURE_TOKEN.
DELETE_IF_SAME = """
local deleted = 0
if redis.call('GET', KEYS[1]) == ARGV[1] then
  deleted = deleted + redis.call('DEL', KEYS[1])
end
if redis.call('HGET', KEYS[2], ARGV[2]) == ARGV[1] then
  deleted = deleted + redis.call('DEL', KEYS[2])
end
return deleted
"""
# state_move.py: how many documents of the team's folder state the capture at the previous owner's departure writes to
# Redis in one round trip, and about how many a folder pass after it moves under one hold of the classifier locks
# (_capture_folder_state, _move_captured_folder_state).
FOLDER_CAPTURE_PAGE_SIZE = 500
# state_move.py: the field of a capture that holds the token of the mark set with it, never a document's, whose fields
# are "<model>:<id>".
CAPTURE_TOKEN = "token"
# state_move.py: the member every snapshot of read stories holds, no story's hash, so a snapshot of a site with no read
# stories is still there to be told apart from none.
SNAPSHOT_MARK = "-"
# state_move.py: how CATCH_UP_SITE caught a site up: against its snapshot, without one by adding what the previous
# account holds of stories the new account holds neither way, or not at all, for a site the previous owner keeps that
# has no snapshot. A site they keep is also left, its snapshot kept, while only the mark of their leaving is set, and
# its batch is done again once the departure is decided (_settle). After the flip, a site read on a read state of one's
# own is left as it is: its read state is the new owner's own on the new account and the previous owner's on theirs.
CAUGHT_UP_WITH_SNAPSHOT = 1
CAUGHT_UP_WITHOUT_SNAPSHOT = 0
LEFT_WITHOUT_SNAPSHOT = -1
WAITING_ON_DEPARTURE = -2
LEFT_READ_ON_THEIR_OWN = -3
# state_move.py: how long after the flip the finish waits, so requests under way at the flip, which still write to the
# previous account, have ended.
CATCH_UP_AFTER = datetime.timedelta(minutes=2)
# state_move.py: a move no batch has moved on for this long lost its task, and the hourly sweep queues it again.
MOVE_LEFT_AFTER = datetime.timedelta(minutes=10)
# state_move.py: the first key of the advisory lock one run of a team's move holds, "TSMV", so it never meets another
# lock taken on a team's id.
STATE_MOVE_LOCK = 0x54534D56
# state_move.py: what a subscription keeps of its site, copied from the previous account's onto the new one's.
COPIED_COLUMNS = (
    "user_title",
    "active",
    "last_read_date",
    "mark_read_date",
    "unread_count_neutral",
    "unread_count_positive",
    "unread_count_negative",
    "unread_count_updated",
    "oldest_unread_story_date",
    "needs_unread_recalc",
    "feed_opens",
    "is_trained",
    "auto_mark_read_days",
    "mute_expires_at",
)
# state_move.py: Lua sends members of a set to a command this many at a time.
LUA_BATCH = 5000

# state_move.py: one site's read state copied from the previous account to the new one before the flip, and the record
# of the copy kept (the snapshot). The new account's site set becomes the previous account's, its account set losing
# the members only its site set had and gaining the copied ones, and the same for the manual unreads, each with its
# story's date. The snapshot holds what was copied, its read stories with SNAPSHOT_MARK, and the site starts with no
# story marked as the new account's own (CATCH_UP_SITE). Both accounts' stored unread story lists of the site go, to be
# listed again. KEYS: previous account's site read set, new account's site read set, new account's read set, read
# snapshot, previous account's site manual unreads, new account's site manual unreads, new account's manual unreads,
# manual unread snapshot, both accounts' zU and zUP of the site, then the site's stories the new account changed.
# ARGV: seconds the read sets are kept, seconds the snapshot is kept, SNAPSHOT_MARK.
COPY_SITE = """
local stale = redis.call('SDIFF', KEYS[2], KEYS[1])
for i = 1, #stale, %(batch)s do
  redis.call('SREM', KEYS[3], unpack(stale, i, math.min(i + %(batch)s - 1, #stale)))
end
redis.call('DEL', KEYS[2], KEYS[4], KEYS[13])
local members = redis.call('SMEMBERS', KEYS[1])
for i = 1, #members, %(batch)s do
  local last = math.min(i + %(batch)s - 1, #members)
  redis.call('SADD', KEYS[2], unpack(members, i, last))
  redis.call('SADD', KEYS[3], unpack(members, i, last))
  redis.call('SADD', KEYS[4], unpack(members, i, last))
end
if #members > 0 then
  redis.call('EXPIRE', KEYS[2], ARGV[1])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
redis.call('SADD', KEYS[4], ARGV[3])
redis.call('EXPIRE', KEYS[4], ARGV[2])
local stale_unreads = redis.call('ZRANGE', KEYS[6], 0, -1)
for _, member in ipairs(stale_unreads) do
  if not redis.call('ZSCORE', KEYS[5], member) then redis.call('ZREM', KEYS[7], member) end
end
redis.call('DEL', KEYS[6], KEYS[8])
local entries = redis.call('ZRANGE', KEYS[5], 0, -1, 'WITHSCORES')
for i = 1, #entries, 2 do
  redis.call('ZADD', KEYS[6], entries[i + 1], entries[i])
  redis.call('ZADD', KEYS[7], entries[i + 1], entries[i])
  redis.call('ZADD', KEYS[8], entries[i + 1], entries[i])
end
if #entries > 0 then
  redis.call('EXPIRE', KEYS[8], ARGV[2])
end
redis.call('DEL', KEYS[9], KEYS[10], KEYS[11], KEYS[12])
return #members
""" % {
    "batch": LUA_BATCH
}
# state_move.py: one site's read state copied from the previous account to the new one before the flip where the new
# owner's own read state of it, still recorded though they read the site with the team (a return to shared under way),
# joins the team's, as a return to shared joins its readers (apps/team/read_rows.py shared_state_on_return): read by
# anyone is read. The new account's site set keeps what it held and gains the previous account's, its manual unreads of
# stories now read go, and the previous account's manual unreads of stories not read join them. The snapshot holds the
# previous account's read state as COPY_SITE's does, so the first catch up finds what the new owner brought as changed on
# the new account, where it stands, and carries the previous account's later writes. KEYS and ARGV: those of COPY_SITE.
UNION_SITE = """
redis.call('DEL', KEYS[4], KEYS[8], KEYS[13])
local members = redis.call('SMEMBERS', KEYS[1])
for i = 1, #members, %(batch)s do
  local last = math.min(i + %(batch)s - 1, #members)
  redis.call('SADD', KEYS[2], unpack(members, i, last))
  redis.call('SADD', KEYS[3], unpack(members, i, last))
  redis.call('SADD', KEYS[4], unpack(members, i, last))
end
if redis.call('EXISTS', KEYS[2]) == 1 then
  redis.call('EXPIRE', KEYS[2], ARGV[1])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
redis.call('SADD', KEYS[4], ARGV[3])
redis.call('EXPIRE', KEYS[4], ARGV[2])
for _, member in ipairs(redis.call('ZRANGE', KEYS[6], 0, -1)) do
  if redis.call('SISMEMBER', KEYS[2], member) == 1 then
    redis.call('ZREM', KEYS[6], member)
    redis.call('ZREM', KEYS[7], member)
  end
end
local entries = redis.call('ZRANGE', KEYS[5], 0, -1, 'WITHSCORES')
for i = 1, #entries, 2 do
  redis.call('ZADD', KEYS[8], entries[i + 1], entries[i])
  if redis.call('SISMEMBER', KEYS[2], entries[i]) == 0 then
    redis.call('ZADD', KEYS[6], entries[i + 1], entries[i])
    redis.call('ZADD', KEYS[7], entries[i + 1], entries[i])
  end
end
if #entries > 0 then
  redis.call('EXPIRE', KEYS[8], ARGV[2])
end
redis.call('DEL', KEYS[9], KEYS[10], KEYS[11], KEYS[12])
return #members
""" % {
    "batch": LUA_BATCH
}
# state_move.py: what was written to the previous account's read state of one site since the last pass over it, carried
# to the new account, in one atomic step a pass runs per site (_catch_up_read_state).
#
# With a snapshot: the snapshot holds each story as the move last wrote it to the new account (the copy, or a pass that
# carried it). A story the new account holds otherwise than the snapshot was changed there since, by a teammate, so it
# goes into the site's set of stories the new account changed (KEYS[13]), where it stays for the rest of the move, and
# no pass writes it again: a change made on the new account always stands, also once a teammate sets it back or the
# previous account changes it again. Every other story the previous account holds otherwise than the snapshot, read or
# not, manually unread or not, was written there since the last pass and is carried, and the snapshot takes the
# carried value, so the next pass carries only what the previous account writes after this one.
#
# A site the previous owner keeps (ARGV[6]) is their own from the flip on. While they hold a seat they read it through
# the new account, as a team site, so what reaches it on the previous account is late, and is carried against the
# snapshot like any other site's. Once their seat has ended during the move, by leaving, by removal or by the team's
# lapse, what reaches it can be their own reading, so it is left as it is for the rest of the move, whatever seat they
# hold later, its snapshot going at the finish. The move knows it from its record (ARGV[7], from_user_left_date), and
# from the mark set before the seat's end commits (KEYS[16], previous_owner_leaving), which this script reads with
# everything it carries: a script that runs before the mark is set runs before the seat's end commits, so before any
# reading of theirs on their own account, and one that runs after it sees it. While only the mark is set, the seat's
# end may yet roll back, so the site is left with its snapshot, at the finish too, and its batch is done again once the
# departure is decided (_settle): one that commits leaves the site for good, one rolled back carries what it holds.
#
# Without a snapshot, which a move that still exists keeps (each pass and the hourly sweep keep it, _keep_snapshots),
# so only a site the copy never took, such as a feed merged into a team site's during the move, or a key Redis lost: a
# site the previous owner keeps is left as it is at every pass, since nothing on it can be told from their own reading.
# Any other site gets each read and each manual unread the previous account holds where the new account holds
# the story neither way and has not changed it, so nothing the new account holds is taken away or contradicted, and no
# story is left both read and manually unread. Unless the pass is the finish, the snapshot then starts again from what
# the previous account holds, so the next pass compares against it.
#
# A site read on a read state of one's own after the flip (ARGV[8]) is left as it is at every pass, before anything
# above: the new account's read state of it is the new owner's own, which became the team's, and the previous
# account's is the previous owner's own, so nothing of one is the other's.
#
# Before the finish, each pass keeps the snapshot and the changed stories SNAPSHOT_KEPT from then. With ARGV[3] they go
# instead, and with ARGV[4] the previous account's read state of the site is cleared after it was caught up, its account
# sets losing what it held. Both accounts' stored unread story lists of the site go. KEYS: those of COPY_SITE, then the
# previous account's read set and manual unreads, then the mark of the previous owner's leaving. ARGV: seconds the read
# sets are kept, SNAPSHOT_MARK, "1" to drop the snapshot, "1" to clear the previous account's site, seconds the
# snapshot is kept, "1" for a site the previous owner keeps, "1" once the move has recorded their seat's end, "1" for a
# site read on a read state of one's own. Returns {how, stories carried}, how being 1 for a site caught up against its
# snapshot, 0 for one caught up without, -1 for one left, -2 for one left with its snapshot while only the mark is set,
# -3 for one read on a read state of one's own. A site caught up (1 or 0) also answers the previous account's read state
# of it as the script leaves it, its signature: when its read set expires (PEXPIRETIME), how many stories it holds and
# how many manual unreads (_signature).
CATCH_UP_SITE = """
local has_snapshot = redis.call('SISMEMBER', KEYS[4], ARGV[2]) == 1
local read_on_their_own = ARGV[8] == '1'
if ARGV[6] == '1' and not read_on_their_own then
  if ARGV[7] == '1' or not has_snapshot then
    if ARGV[3] == '1' then
      redis.call('DEL', KEYS[4], KEYS[8], KEYS[13])
    end
    return {-1, 0}
  end
  if redis.call('EXISTS', KEYS[16]) == 1 then
    return {-2, 0}
  end
end
local carried = 0
if read_on_their_own then
  carried = 0
elseif has_snapshot then
  local changed_here = {}
  local function changed_on_new_account(member)
    if member ~= ARGV[2] then changed_here[#changed_here + 1] = member end
  end
  for _, member in ipairs(redis.call('SDIFF', KEYS[2], KEYS[4])) do changed_on_new_account(member) end
  for _, member in ipairs(redis.call('SDIFF', KEYS[4], KEYS[2])) do changed_on_new_account(member) end
  local new_unreads = {}
  for _, member in ipairs(redis.call('ZRANGE', KEYS[6], 0, -1)) do
    new_unreads[member] = true
    if not redis.call('ZSCORE', KEYS[8], member) then changed_on_new_account(member) end
  end
  for _, member in ipairs(redis.call('ZRANGE', KEYS[8], 0, -1)) do
    if not new_unreads[member] then changed_on_new_account(member) end
  end
  for i = 1, #changed_here, %(batch)s do
    redis.call('SADD', KEYS[13], unpack(changed_here, i, math.min(i + %(batch)s - 1, #changed_here)))
  end
  local listed = {}
  local changed = {}
  local function note(member)
    if member ~= ARGV[2] and not listed[member] then
      listed[member] = true
      changed[#changed + 1] = member
    end
  end
  for _, member in ipairs(redis.call('SDIFF', KEYS[1], KEYS[4])) do note(member) end
  for _, member in ipairs(redis.call('SDIFF', KEYS[4], KEYS[1])) do note(member) end
  local previous_unreads = {}
  local entries = redis.call('ZRANGE', KEYS[5], 0, -1, 'WITHSCORES')
  for i = 1, #entries, 2 do
    previous_unreads[entries[i]] = entries[i + 1]
    if not redis.call('ZSCORE', KEYS[8], entries[i]) then note(entries[i]) end
  end
  for _, member in ipairs(redis.call('ZRANGE', KEYS[8], 0, -1)) do
    if not previous_unreads[member] then note(member) end
  end
  for _, member in ipairs(changed) do
    if redis.call('SISMEMBER', KEYS[13], member) == 0 then
      if redis.call('SISMEMBER', KEYS[1], member) == 1 then
        redis.call('SADD', KEYS[2], member)
        redis.call('SADD', KEYS[3], member)
        redis.call('SADD', KEYS[4], member)
      else
        redis.call('SREM', KEYS[2], member)
        redis.call('SREM', KEYS[3], member)
        redis.call('SREM', KEYS[4], member)
      end
      local score = previous_unreads[member]
      if score then
        redis.call('ZADD', KEYS[6], score, member)
        redis.call('ZADD', KEYS[7], score, member)
        redis.call('ZADD', KEYS[8], score, member)
      else
        redis.call('ZREM', KEYS[6], member)
        redis.call('ZREM', KEYS[7], member)
        redis.call('ZREM', KEYS[8], member)
      end
      carried = carried + 1
    end
  end
else
  local reads = {}
  for _, member in ipairs(redis.call('SDIFF', KEYS[1], KEYS[2])) do
    if not redis.call('ZSCORE', KEYS[6], member) and redis.call('SISMEMBER', KEYS[13], member) == 0 then
      reads[#reads + 1] = member
    end
  end
  for i = 1, #reads, %(batch)s do
    local last = math.min(i + %(batch)s - 1, #reads)
    redis.call('SADD', KEYS[2], unpack(reads, i, last))
    redis.call('SADD', KEYS[3], unpack(reads, i, last))
  end
  carried = #reads
  local entries = redis.call('ZRANGE', KEYS[5], 0, -1, 'WITHSCORES')
  for i = 1, #entries, 2 do
    local member = entries[i]
    if not redis.call('ZSCORE', KEYS[6], member)
      and redis.call('SISMEMBER', KEYS[2], member) == 0
      and redis.call('SISMEMBER', KEYS[13], member) == 0 then
      redis.call('ZADD', KEYS[6], entries[i + 1], member)
      redis.call('ZADD', KEYS[7], entries[i + 1], member)
      carried = carried + 1
    end
  end
  if ARGV[3] ~= '1' then
    redis.call('DEL', KEYS[4], KEYS[8])
    local members = redis.call('SMEMBERS', KEYS[1])
    for i = 1, #members, %(batch)s do
      redis.call('SADD', KEYS[4], unpack(members, i, math.min(i + %(batch)s - 1, #members)))
    end
    redis.call('SADD', KEYS[4], ARGV[2])
    for i = 1, #entries, 2 do
      redis.call('ZADD', KEYS[8], entries[i + 1], entries[i])
    end
  end
end
if carried > 0 then
  redis.call('EXPIRE', KEYS[2], ARGV[1])
  redis.call('EXPIRE', KEYS[3], ARGV[1])
end
redis.call('DEL', KEYS[9], KEYS[10], KEYS[11], KEYS[12])
if ARGV[4] == '1' then
  local members = redis.call('SMEMBERS', KEYS[1])
  for i = 1, #members, %(batch)s do
    redis.call('SREM', KEYS[14], unpack(members, i, math.min(i + %(batch)s - 1, #members)))
  end
  local unreads = redis.call('ZRANGE', KEYS[5], 0, -1)
  for i = 1, #unreads, %(batch)s do
    redis.call('ZREM', KEYS[15], unpack(unreads, i, math.min(i + %(batch)s - 1, #unreads)))
  end
  redis.call('DEL', KEYS[1], KEYS[5])
end
if ARGV[3] == '1' then
  redis.call('DEL', KEYS[4], KEYS[8], KEYS[13])
else
  redis.call('EXPIRE', KEYS[4], ARGV[5])
  redis.call('EXPIRE', KEYS[8], ARGV[5])
  redis.call('EXPIRE', KEYS[13], ARGV[5])
end
if read_on_their_own then
  return {-3, 0}
end
return {
  has_snapshot and 1 or 0,
  carried,
  redis.call('PEXPIRETIME', KEYS[1]),
  redis.call('SCARD', KEYS[1]),
  redis.call('ZCARD', KEYS[5]),
}
""" % {
    "batch": LUA_BATCH
}


def start_state_move(team, from_user, to_user):
    """The team, under its row lock, was just handed from from_user to to_user (apps/team/billing.py _hand_over): call
    it in that transaction. from_user's account keeps holding the team's state (Team.state_user), which everyone reads
    through until the move flips it over, and once the hand over commits the move starts (run_state_move). A team whose
    state is still moving is never handed over again until the move is done (Team.request_transfer), so the account
    that holds it is always the one the move starts from. from_user, a manager now, is added to the audience of every
    folder shared with chosen teammates, so the team's folders they saw as its owner stay in their feed list.
    """
    # state_move.py: apps/team/tasks.py imports apps/team/billing.py's imports, which import this module.
    from apps.team.tasks import MoveTeamState

    if TeamStateMove.objects.filter(team_id=team.pk).exists():
        return
    # state_move.py: the previous owner saw every folder as the owner, and keeps each in their feed list as a manager,
    # so no folder shared with chosen teammates leaves it.
    shared_with = TeamFolderMember.objects.filter(user=from_user, kind=TeamFolderMember.KIND_AUDIENCE)
    chosen = TeamFolder.objects.filter(team_id=team.pk, audience=TeamFolder.AUDIENCE_CHOSEN).exclude(
        pk__in=shared_with.values("team_folder_id")
    )
    TeamFolderMember.objects.bulk_create(
        [
            TeamFolderMember(team_folder_id=folder_id, user=from_user, kind=TeamFolderMember.KIND_AUDIENCE)
            for folder_id in chosen.values_list("pk", flat=True)
        ],
        ignore_conflicts=True,
    )
    Team.objects.filter(pk=team.pk).update(state_user=from_user)
    team.state_user = from_user
    TeamStateMove.objects.create(team_id=team.pk, from_user=from_user, to_user=to_user)
    Team.bump_folders_version(team.pk)
    team_id = team.pk
    transaction.on_commit(lambda: MoveTeamState.delay(team_id=team_id))
    # state_move.py: the new owner sees every folder from now on, those that weren't shared with them included.
    index_search_on_commit(team_id)


def moving_team_refusal(user):
    """Whether this account's state is part of a team's move still running, as the move's reason, or None: an account
    whose subscriptions, training or saves a move has still to read can't be deleted until it is done
    (apps/team/lifecycle.py account_deletion_refusal)."""
    if TeamStateMove.objects.filter(Q(from_user=user) | Q(to_user=user)).exists():
        return "team_moving"
    return None


def _moves_left_by(team_id, user_id):
    """The team's move of which user_id is the previous owner, whose kept sites are theirs
    (TeamStateMove.kept_feed_ids), or with user_id None the team's move, for a lapse that ends every seat at once. Their
    seat can't end before the flip but by a lapse: leaving and removal are refused until then (apps/team/models.py).
    """
    moves = TeamStateMove.objects.filter(team_id=team_id)
    if user_id is not None:
        moves = moves.filter(from_user_id=user_id)
    return moves


@contextmanager
def previous_owner_leaving(team_id, user_id=None):
    """Around the transaction that may end user_id's seat on the team (apps/team/models.py TeamMember.leave,
    Team.remove_member), or every seat with user_id None (apps/team/grants.py deactivate_team). Yields mark(), which
    that transaction calls under the team row lock once every check that could refuse the end has passed, immediately
    before the seat ends: when a move of the team has that person as its previous owner, its mark of their leaving is
    set (_left_key), which the catch up reads in the same script as everything it carries (CATCH_UP_SITE), and unless
    the move has recorded a departure already, the team's folder state on the previous account is captured with it
    (_capture_folder_state), which every folder pass after the departure moves from.

    The mark and the capture are set before the seat's end commits, and the person reads the sites they keep and
    changes their own folders on their own account only once it has, so no catch up that misses the mark can carry
    their own reading, and no capture holds anything of their own. A refused end never sets them. An end that is set
    and then does not commit, an exception leaving the block, has its mark and capture taken away again, the move's
    record of it (previous_owner_left) being rolled back with it. What nothing here sees, a process that dies before
    the commit or a caller's own transaction rolled back after this block, leaves a mark and a capture with no record
    behind them: the mark lapses after LEAVING_MARK_KEPT, and the move waits on it meanwhile rather than act on it
    (_departure_deciding), and no folder pass acts on a capture while the move records no departure, the next
    departure replacing it and the finish deleting it. One query, and only during a move Redis commands and the
    capture."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    marks = []

    def mark():
        move = _moves_left_by(team_id, user_id).first()
        if not move:
            return
        token = secrets.token_hex(8)
        r.set(_left_key(team_id), token, ex=LEAVING_MARK_KEPT)
        marks.append(token)
        if move.from_user_left_date is None:
            _capture_folder_state(r, move, token)

    try:
        yield mark
    except BaseException:
        for token in marks:
            try:
                r.register_script(DELETE_IF_SAME)(
                    keys=[_left_key(team_id), _captured_key(team_id)], args=[token, CAPTURE_TOKEN]
                )
            except redis.RedisError as error:
                # state_move.py: the error that rolled the seat's end back is the one to report. A mark left behind
                # lapses after LEAVING_MARK_KEPT, and the move waits on it meanwhile (_departure_deciding); a capture
                # left behind is never acted on (_move_folder_state).
                logging.info(
                    " ---> Team %s's mark of a leaving that did not commit stays: %s" % (team_id, error)
                )
        raise


def _departure_deciding(r, move):
    """Whether the mark of the previous owner's leaving is set with no record of it on the move: a seat's end that has
    not committed yet, or one that never will and whose mark lapses after LEAVING_MARK_KEPT (previous_owner_leaving).
    A batch that holds a site the previous owner keeps waits until it is one or the other (run_state_move)."""
    if not r.exists(_left_key(move.team_id)):
        return False
    return not TeamStateMove.objects.filter(pk=move.pk, from_user_left_date__isnull=False).exists()


def _departure(r, move):
    """The previous owner's departure as the move stands now: when their seat ended (TeamStateMove.from_user_left_date),
    DEPARTURE_DECIDING while only the mark of it is set (a seat's end not committed yet, or one that never will), or
    None while neither is."""
    left_date = TeamStateMove.objects.filter(pk=move.pk).values_list("from_user_left_date", flat=True).first()
    if left_date:
        return left_date
    if r.exists(_left_key(move.team_id)):
        return DEPARTURE_DECIDING
    return None


def previous_owner_left(team_id, user_id=None):
    """In the transaction that ends user_id's seat, or every seat of the team with user_id None, under the team row lock
    (apps/team/lifecycle.py seat_ended, team_lapsed): the team's move records that its previous owner's seat ended, so
    the sites they keep move nothing more for the rest of the move, whatever seat they hold later (CATCH_UP_SITE). One
    update."""
    _moves_left_by(team_id, user_id).filter(from_user_left_date__isnull=True).update(
        from_user_left_date=datetime.datetime.now()
    )


@contextmanager
def _move_lock(team_id):
    """Hold the team's move lock for one run of its move, a PostgreSQL session level advisory lock on the team's id, or
    yield False when another run holds it, which carries the move on itself. It is let go when the block ends, or with
    the connection if the worker dies."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s, %s)", [STATE_MOVE_LOCK, team_id])
        held = cursor.fetchone()[0]
    try:
        yield held
    finally:
        if held:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s, %s)", [STATE_MOVE_LOCK, team_id])


def run_state_move(team_id):
    """Carry the team's move on from where it is, batch after batch, until it is done or waits for its finish
    (CATCH_UP_AFTER after the flip, when the task is queued again for then). Call it outside any transaction, as its
    task does. Returns whether the move is done."""
    # state_move.py: apps/team/tasks.py imports apps/team/billing.py's imports, which import this module, and
    # apps/relevance imports apps/team.
    from apps.relevance.handover import team_relevance_finished, team_relevance_flipped
    from apps.team.tasks import MoveTeamState

    with _move_lock(team_id) as held:
        if not held:
            return False
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        own_reading = _read_on_their_own(team_id)
        while True:
            move = TeamStateMove.objects.filter(team_id=team_id).first()
            if not move:
                return True
            if move.phase == TeamStateMove.PHASE_COPY:
                if move.cursor is None:
                    _drop_resting_folder_state(move)
                sites, done = _next_sites(move)
                _copy_read_state(r, move, sites, own_reading)
                _drop_resting_site_state(move.to_user_id, sites)
                _advance(move, sites, done, TeamStateMove.PHASE_FLIP)
            elif move.phase == TeamStateMove.PHASE_FLIP:
                if own_reading:
                    _catch_up_before_the_flip(r, move)
                _flip(move, own_reading)
                team_relevance_flipped(move)
            elif move.phase == TeamStateMove.PHASE_SETTLE:
                if _departure_deciding(r, move) or (move.cursor is None and not _move_folder_state(move, r)):
                    MoveTeamState.apply_async(kwargs=dict(team_id=team_id), countdown=DEPARTURE_WAIT)
                    return False
                sites, done = _next_sites(move)
                if not _settle(r, move, sites, own_reading=own_reading):
                    # state_move.py: a batch that met a departure not decided yet is done again, its cursor where it
                    # was, once it is (_departure).
                    MoveTeamState.apply_async(kwargs=dict(team_id=team_id), countdown=DEPARTURE_WAIT)
                    return False
                _advance(move, sites, done, TeamStateMove.PHASE_FINISH)
                if done:
                    _publish_to_seats(move.team_id)
            else:
                wait = (move.flipped_date + CATCH_UP_AFTER - datetime.datetime.now()).total_seconds()
                if wait > 0:
                    MoveTeamState.apply_async(kwargs=dict(team_id=team_id), countdown=int(wait) + 1)
                    return False
                if _departure_deciding(r, move) or (move.cursor is None and not _move_folder_state(move, r)):
                    MoveTeamState.apply_async(kwargs=dict(team_id=team_id), countdown=DEPARTURE_WAIT)
                    return False
                sites, done = _next_sites(move)
                if not _settle(r, move, sites, finishing=True, own_reading=own_reading):
                    # state_move.py: as at the settle, the batch is done again once the departure is decided.
                    MoveTeamState.apply_async(kwargs=dict(team_id=team_id), countdown=DEPARTURE_WAIT)
                    return False
                if done:
                    team_relevance_finished(move)
                    _move_left_saves(move)
                    if own_reading:
                        # state_move.py: an own read state a request under way at the flip started on the new
                        # owner's account, which holds the team's sites now, ends (apps/team/read_rows.py).
                        _settle_read_rows(move.team_id)
                    _finished(move)
                    return True
                _advance(move, sites, done, None)


def finish_left_state_moves(now=None):
    """The hourly sweep of moves. Every move older than SNAPSHOTS_RENEWED_AFTER, moving or standing still, has every
    snapshot kept SNAPSHOT_KEPT again (_keep_snapshots): its first snapshots were taken when it began, and a pass renews
    only the sites it visits, so a move that lasts keeps them all however long its batches take. A younger move's
    snapshots have more than SNAPSHOTS_RENEWED_AFTER left, more than the hour to the next sweep. Then the move of every
    team no batch has moved on for MOVE_LEFT_AFTER is queued again: its task was lost between the commit and the queue,
    or ran out of retries (apps/team/tasks.py MoveTeamState)."""
    from apps.team.tasks import MoveTeamState

    now = now or datetime.datetime.now()
    for team_id in list(
        TeamStateMove.objects.filter(created_date__lt=now - SNAPSHOTS_RENEWED_AFTER)
        .order_by("team_id")
        .values_list("team_id", flat=True)
    ):
        _keep_snapshots(team_id)
    for team_id in list(
        TeamStateMove.objects.filter(progress_date__lt=now - MOVE_LEFT_AFTER)
        .order_by("team_id")
        .values_list("team_id", flat=True)
    ):
        MoveTeamState.delay(team_id=team_id)


def _next_sites(move):
    """The next batch of the team's sites for the move's phase, after its cursor, and whether it is the last."""
    sites = TeamFeed.objects.filter(team_id=move.team_id)
    if move.cursor is not None:
        sites = sites.filter(feed_id__gt=move.cursor)
    batch = list(sites.order_by("feed_id").values_list("feed_id", flat=True).distinct()[:MOVE_BATCH_SIZE])
    return batch, len(batch) < MOVE_BATCH_SIZE


def _advance(move, sites, done, next_phase):
    """Commit a batch's place: the cursor at its last site, or the next phase from the start once it was the last. A
    run that stops before this does the batch again."""
    now = datetime.datetime.now()
    changes = {"progress_date": now}
    if done and next_phase:
        changes.update(phase=next_phase, cursor=None)
    elif sites:
        changes["cursor"] = sites[-1]
    TeamStateMove.objects.filter(pk=move.pk, phase=move.phase).update(**changes)


def _expires(sites):
    """{feed_id: seconds} each site's read stories are kept, as RUserStory.mark_read keeps them, in one query."""
    archived = dict(Feed.objects.filter(pk__in=sites).values_list("pk", "archive_subscribers"))
    return {
        feed_id: (
            settings.DAYS_OF_STORY_HASHES_ARCHIVE if archived.get(feed_id) else settings.DAYS_OF_STORY_HASHES
        )
        * 24
        * 60
        * 60
        for feed_id in sites
    }


def _site_keys(user_id, feed_id):
    return "RS:%s:%s" % (user_id, feed_id), "uU:%s:%s" % (user_id, feed_id)


def _snapshot_keys(team_id, feed_id):
    """The keys of a site's snapshot while the team's state moves: the read stories, and the manual unreads, as the move
    last wrote them to the new account (COPY_SITE, CATCH_UP_SITE), and the stories the new account changed since.
    """
    return (
        "tmR:%s:%s" % (team_id, feed_id),
        "tmU:%s:%s" % (team_id, feed_id),
        "tmC:%s:%s" % (team_id, feed_id),
    )


def _site_script_keys(move, feed_id):
    """The KEYS COPY_SITE and CATCH_UP_SITE take for one site."""
    old, new = move.from_user_id, move.to_user_id
    old_read, old_unread = _site_keys(old, feed_id)
    new_read, new_unread = _site_keys(new, feed_id)
    snapshot_read, snapshot_unread, changed_on_new_account = _snapshot_keys(move.team_id, feed_id)
    return [
        old_read,
        new_read,
        "RS:%s" % new,
        snapshot_read,
        old_unread,
        new_unread,
        "uU:%s" % new,
        snapshot_unread,
        "zU:%s:%s" % (old, feed_id),
        "zUP:%s:%s" % (old, feed_id),
        "zU:%s:%s" % (new, feed_id),
        "zUP:%s:%s" % (new, feed_id),
        changed_on_new_account,
    ]


def _left_key(team_id):
    """The mark that the previous owner's seat has ended during the team's move, which the catch up reads in the same
    script as everything it carries (CATCH_UP_SITE, previous_owner_leaving)."""
    return "tmL:%s" % team_id


def _captured_key(team_id):
    """The capture of the team's folder state on the previous account taken at its previous owner's departure, a hash
    of "<model>:<id>" to each document's place and values, with the token of the mark set with it
    (_capture_folder_state)."""
    return "tmF:%s" % team_id


def _signatures_key(team_id):
    """The signature of the previous account's read state of each site the catch up before the flip caught up, a hash
    of feed id to signature (_catch_up_before_the_flip, _signature)."""
    return "tmS:%s" % team_id


def _signature(expires_at, read_count, unread_count):
    """A site's read state on one account as one string: when its read set expires, in milliseconds (PEXPIRETIME, -1
    for none and -2 for no set), how many stories it holds, and how many manual unreads. A write to a site's read set
    either sets its lifetime again, which puts its expiry at that millisecond plus the lifetime (apps/reader/models.py
    RUserStory.mark_read, mark_unread, UserSubscription.mark_stories_as_unread), or only removes stories, which
    changes their count (UserSubscription.trim_read_stories), and a manual unread is added beside a write to the read
    set (RUserUnreadStory.mark_unread). So the signature moves with every change but one that leaves both counts where
    they were and the expiry where it was: writes all within the millisecond of the last one it saw, or manual unreads
    added while the site has no read set, or put back by a team Undo (apps/team/reads.py), as others go."""
    return "%s:%s:%s" % (expires_at, read_count, unread_count)


def _changed_since_the_catch_up(r, move, sites):
    """Of these sites, those whose signature of the previous account's read state (_signature) moved since the catch
    up before the flip recorded it (_catch_up_before_the_flip), and any it recorded none of: the signature read again,
    MOVE_BATCH_SIZE sites a round trip, three commands a site that each take the same time however many stories it
    holds, and no story compared."""
    sites = sorted(sites)
    changed = []
    old = move.from_user_id
    for start in range(0, len(sites), MOVE_BATCH_SIZE):
        batch = sites[start : start + MOVE_BATCH_SIZE]
        pipeline = r.pipeline(transaction=False)
        pipeline.hmget(_signatures_key(move.team_id), batch)
        for feed_id in batch:
            read_key, unread_key = _site_keys(old, feed_id)
            pipeline.execute_command("PEXPIRETIME", read_key)
            pipeline.scard(read_key)
            pipeline.zcard(unread_key)
        answers = pipeline.execute()
        recorded, sizes = answers[0], answers[1:]
        for index, feed_id in enumerate(batch):
            if recorded[index] != _signature(*sizes[index * 3 : index * 3 + 3]):
                changed.append(feed_id)
    return changed


def _keep_snapshots(team_id):
    """Every site's snapshot of a move that still exists, the capture of its folder state, and the signatures the catch
    up before the flip recorded (_signatures_key), kept SNAPSHOT_KEPT from now, MOVE_BATCH_SIZE sites a round trip in
    pipelines that are not transactions, with no lock held, for the hourly sweep to call on a move whose first
    snapshots near their end (finish_left_state_moves): a move keeps what its catch up compares against and what its
    folder pass moves from for as long as it lasts, and once it is gone what is left of a site it never finished
    lapses. The mark of the previous owner's leaving keeps its own short lifetime: once their seat's end has committed,
    the move's record carries it.
    """
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    r.expire(_captured_key(team_id), SNAPSHOT_KEPT)
    r.expire(_signatures_key(team_id), SNAPSHOT_KEPT)
    after = None
    while True:
        sites = TeamFeed.objects.filter(team_id=team_id)
        if after is not None:
            sites = sites.filter(feed_id__gt=after)
        batch = list(sites.order_by("feed_id").values_list("feed_id", flat=True).distinct()[:MOVE_BATCH_SIZE])
        if not batch:
            return
        pipeline = _site_pipeline(r)
        for feed_id in batch:
            for key in _snapshot_keys(team_id, feed_id):
                pipeline.expire(key, SNAPSHOT_KEPT)
        pipeline.execute()
        if len(batch) < MOVE_BATCH_SIZE:
            return
        after = batch[-1]


def _site_pipeline(r):
    """A pipeline that sends one batch's scripts in one round trip and is not a transaction: each site's script is
    atomic on its own, and no site's read state depends on another's, so Redis is never held for a whole batch.
    """
    return r.pipeline(transaction=False)


def _copy_read_state(r, move, sites, own_reading=False):
    """The previous account's read stories and manual unreads of these sites copied onto the new account's, replacing
    what the new account had for them, each with a snapshot of what was copied (COPY_SITE), so what is written to the
    previous account after its copy is carried later (_catch_up_read_state). With own_reading, where teammates may read
    the team's sites on read states of their own (_read_on_their_own), a site whose read state is the new owner's own
    is not copied, since it becomes the team's as it stands at the flip, and one whose own read state of theirs is still
    recorded though they read it with the team joins the team's (UNION_SITE) (_new_owner_reading). One round trip for
    the batch."""
    if not sites:
        return
    own, joined = _new_owner_reading(move, sites) if own_reading else (set(), set())
    copy_site = r.register_script(COPY_SITE)
    union_site = r.register_script(UNION_SITE)
    expires = _expires(sites)
    pipeline = _site_pipeline(r)
    for feed_id in sites:
        if feed_id in own:
            continue
        (union_site if feed_id in joined else copy_site)(
            keys=_site_script_keys(move, feed_id),
            args=[expires[feed_id], SNAPSHOT_KEPT, SNAPSHOT_MARK],
            client=pipeline,
        )
    pipeline.execute()


def _read_on_their_own(team_id):
    """Whether anyone may read a site of this team on a read state of their own (apps/team/read_rows.py): the team has a
    read receipts or personal folder, or someone's own read state is still recorded, as while a return to shared ends
    them. The team's folders don't change while its state moves (apps/team/sites.py lock_folder_change), so a run of
    the move asks once. One query."""
    return (
        Team.objects.filter(pk=team_id)
        .annotate(
            own_folders=Exists(
                TeamFolder.objects.filter(team_id=OuterRef("pk"), read_mode__in=OWN_READ_MODES)
            ),
            own_rows=Exists(TeamReadRow.objects.filter(team_id=OuterRef("pk"))),
        )
        .filter(Q(own_folders=True) | Q(own_rows=True))
        .exists()
    )


def _own_read_sites(tree, user_ids, feed_ids):
    """The sites among feed_ids any of these people reads in a read receipts or personal folder, as the team's folders
    have them (apps/team/folders.py site_modes): on a read state of their own whenever they don't hold the team's sites.
    """
    modes = tree.site_modes(user_ids, feed_ids=feed_ids)
    return {feed_id for (_, feed_id), mode in modes.items() if mode in OWN_READ_MODES}


def _new_owner_reading(move, sites):
    """Of these team sites before the flip: (those whose read state the new owner keeps on their own, started
    (TeamReadRow), which becomes the team's as it stands at the flip; those whose own read state of theirs is still
    recorded though they read the site with the team, a return to shared under way, which joins the team's). Anyone else
    who reads one of the first on a read state of their own that hasn't started yet starts it now from the team's
    (apps/team/read_rows.py start_read_rows), so their reading stays what it is once the new owner's becomes the team's.
    One query when the new owner keeps none."""
    new = move.to_user_id
    recorded = set(
        TeamReadRow.objects.filter(team_id=move.team_id, user_id=new, feed_id__in=list(sites)).values_list(
            "feed_id", flat=True
        )
    )
    if not recorded:
        return set(), set()
    team = Team.objects.filter(pk=move.team_id).first()
    tree = TeamFolderTree(team)
    own = recorded & _own_read_sites(tree, [new], recorded)
    if own and team.status == Team.STATUS_ACTIVE and team.owner_id:
        started = set(
            TeamReadRow.objects.filter(team_id=team.pk, feed_id__in=sorted(own)).values_list(
                "user_id", "feed_id"
            )
        )
        start_read_rows(
            team,
            team.state_holder_id,
            sorted(
                pair
                for pair, mode in wanted_read_rows(team, tree=tree, feed_ids=own).items()
                if mode in OWN_READ_MODES and pair not in started and pair[0] != new
            ),
        )
    return own, recorded - own


def _catch_up_before_the_flip(r, move):
    """What the previous account wrote since the copy, carried just before the flip, outside the team row lock, for
    each site the previous owner reads in a read receipts or personal folder and whose own read state the new owner
    hasn't started: from the flip on, the previous account's read state of such a site is the previous owner's own and
    no pass carries it (CATCH_UP_SITE), so the team's read state the new owner takes must have what the previous
    account took as the team's until then. Each site's script answers the signature of the previous account's read
    state of it as it leaves it (_signature), and the signatures are kept in one hash of the move's own
    (_signatures_key, SNAPSHOT_KEPT, cleared with the move), replacing what an earlier run kept. The flip's last step,
    under the lock, reads them again and catches up only the sites whose signature moved since (_flip). A run that
    stops before the flip does it again, which carries nothing more."""
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return
    team_sites = set(TeamFeed.objects.filter(team_id=team.pk).values_list("feed_id", flat=True))
    tree = TeamFolderTree(team)
    read_alone = _own_read_sites(tree, [move.from_user_id], team_sites)
    if not read_alone:
        return
    recorded = set(
        TeamReadRow.objects.filter(
            team_id=team.pk, user_id=move.to_user_id, feed_id__in=sorted(read_alone)
        ).values_list("feed_id", flat=True)
    )
    sites = sorted(read_alone - (recorded & _own_read_sites(tree, [move.to_user_id], recorded)))
    signatures = {}
    for start in range(0, len(sites), MOVE_BATCH_SIZE):
        _catch_up_read_state(r, move, sites[start : start + MOVE_BATCH_SIZE], signatures=signatures)
    key = _signatures_key(move.team_id)
    pipeline = r.pipeline()
    pipeline.delete(key)
    if signatures:
        pipeline.hset(key, mapping=signatures)
        pipeline.expire(key, SNAPSHOT_KEPT)
    pipeline.execute()


def _catch_up_until_the_flip(r, move, sites):
    """These sites caught up as any site is before the flip (_catch_up_read_state), MOVE_BATCH_SIZE a round trip."""
    sites = sorted(sites)
    for start in range(0, len(sites), MOVE_BATCH_SIZE):
        _catch_up_read_state(r, move, sites[start : start + MOVE_BATCH_SIZE])


def _settle_read_rows(team_id):
    """The teammates' own read states settled as the team holds its sites now (apps/team/read_rows.py
    settle_read_rows_on_commit): the new owner keeps none, and the previous owner starts any not started yet.
    """
    team = Team.objects.filter(pk=team_id).first()
    if team:
        settle_read_rows_on_commit(team)


def _catch_up_read_state(r, move, sites, finishing=False, own_reading=False, signatures=None):
    """What was written to the previous account's read state of these sites since the last pass over each carried to
    the new account, but for the stories the new account changed since the move last wrote them, which stay as the new
    account has them for the rest of the move, and each site's snapshot and changed stories kept SNAPSHOT_KEPT from now
    (CATCH_UP_SITE). A site with no snapshot gets what the previous account holds of stories the new account holds
    neither way, unless the previous owner keeps it as their own (TeamStateMove.kept_feed_ids), when nothing of it moves
    at any pass, as nothing of any site they keep moves once their seat has ended during the move
    (previous_owner_leaving). With finishing, each site's snapshot goes, and the previous account's read state of the
    site is cleared once caught up, but for the sites it keeps, whose read state is its own: a site is caught up,
    cleared and its snapshot dropped in one script, so a finish batch run again finds nothing to carry. With own_reading,
    after the flip, a site either owner reads in a read receipts or personal folder is left as it is, neither carried
    nor cleared: its read state on the new account is the new owner's own made the team's, or the team's carried until
    the flip (_catch_up_before_the_flip), and on the previous account the previous owner's own, which a seat's end leaves
    to the lifetime every read set has (apps/team/read_rows.py). Folders don't change during the move, so it is so at
    every pass. One round trip for the batch. Returns {feed_id: (how, stories carried)}, how as CATCH_UP_SITE answers
    it, puts the signature of each site caught up in signatures when given (_signature), and logs the sites caught up
    without a snapshot or left."""
    if not sites:
        return {}
    catch_up_site = r.register_script(CATCH_UP_SITE)
    expires = _expires(sites)
    kept = set(move.kept_feed_ids) & set(sites)
    read_alone = set()
    if own_reading:
        read_alone = _own_read_sites(
            TeamFolderTree(Team.objects.get(pk=move.team_id)), [move.to_user_id, move.from_user_id], sites
        )
    old = move.from_user_id
    pipeline = _site_pipeline(r)
    for feed_id in sites:
        clear = finishing and feed_id not in kept and feed_id not in read_alone
        catch_up_site(
            keys=_site_script_keys(move, feed_id) + ["RS:%s" % old, "uU:%s" % old, _left_key(move.team_id)],
            args=[
                expires[feed_id],
                SNAPSHOT_MARK,
                "1" if finishing else "0",
                "1" if clear else "0",
                SNAPSHOT_KEPT,
                "1" if feed_id in kept else "0",
                "1" if move.from_user_left_date else "0",
                "1" if feed_id in read_alone else "0",
            ],
            client=pipeline,
        )
    answers = {}
    for feed_id, answer in zip(sites, pipeline.execute()):
        answers[feed_id] = (int(answer[0]), int(answer[1]))
        if signatures is not None and len(answer) > 2:
            signatures[feed_id] = _signature(*answer[2:])
    without_snapshot = sorted(
        feed_id for feed_id, (how, _) in answers.items() if how == CAUGHT_UP_WITHOUT_SNAPSHOT
    )
    if without_snapshot:
        logging.info(
            " ---> Team %s's move found no snapshot of %s sites and added what the previous account held of stories"
            " the new account held neither way: %s" % (move.team_id, len(without_snapshot), without_snapshot)
        )
    left = sorted(feed_id for feed_id, (how, _) in answers.items() if how == LEFT_WITHOUT_SNAPSHOT)
    if left:
        logging.info(
            " ---> Team %s's move left %s sites the previous owner keeps as they are: %s"
            % (move.team_id, len(left), left)
        )
    return answers


def _drop_resting_site_state(user_id, sites):
    """What the new owner kept of their own for these sites, the team's, which rested while each was a team site of
    theirs and gives way to the team's: site training, AI prompts and their cached scores, notification settings,
    training notifications and custom icons."""
    if not sites:
        return
    with classifier_write_lock(user_id):
        for model in SITE_TRAINING_CLASSES:
            model.objects(user_id=user_id, feed_id__in=sites, social_user_id__in=[0, None]).delete()
        for prompt in MClassifierPrompt.objects(user_id=user_id, feed_id__in=sites).read_preference(
            ReadPreference.PRIMARY
        ):
            MClassifierPrompt.invalidate_cache(user_id, str(prompt.pk), [prompt.feed_id])
            prompt.delete()
    MUserClassifierNotification.objects(user_id=user_id, scope__in=["feed", None], feed_id__in=sites).delete()
    MUserFeedNotification.objects(user_id=user_id, feed_id__in=sites).delete()
    MCustomFeedIcon.objects(user_id=user_id, feed_id__in=sites).delete()


def _root_title(team_id, user_id, team_name):
    """The title of the team's top level folder in this account's feed list, the first title of every path the team
    keeps its folder training and settings under on the account holding them (apps/team/accounts.py
    owner_root_title)."""
    folder_title = (
        TeamMember.objects.filter(team_id=team_id, user_id=user_id)
        .values_list("folder_title", flat=True)
        .first()
    )
    return folder_title or team_name


def _team_path_of(path, root):
    """The titles below the team's top level folder of a flat path under root, or None for a path of anything else."""
    if not isinstance(path, str):
        return None
    if path == root:
        return ""
    if path.startswith(root + " - "):
        return path[len(root) :]
    return None


def _folder_documents():
    """(model, path field, extra lookup) of everything an account keeps under a folder's flat path for the team."""
    return [(model, "folder_name", {"scope": "folder"}) for model in SCOPED_CLASSIFIER_CLASSES] + [
        (MClassifierPrompt, "folder_id", {"folder_id__ne": ""}),
        (MFolderAutoMarkRead, "folder_title", {}),
        (MUserClassifierNotification, "folder_name", {"scope": "folder"}),
    ]


def _drop_resting_folder_state(move):
    """What the new owner kept of their own under the team's folders' paths, as a teammate before team folders kept
    theirs on the owner's account. It scores nothing while they hold a seat, and gives way to the team's."""
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return
    new = move.to_user_id
    root = _root_title(team.pk, new, team.name)
    with classifier_write_lock(new):
        for model, field, lookup in _folder_documents():
            for document in model.objects(user_id=new, **lookup).read_preference(ReadPreference.PRIMARY):
                if _team_path_of(getattr(document, field), root) is not None:
                    document.delete()


def _move_folder_state(move, r):
    """The team's folder training, folder prompts, folder auto mark read and folder training notifications moved from
    the previous account's paths for the team's folders to the new account's, each path under that account's title for
    the team's top level folder. Where the new account has one for the same place already, it was set since the flip
    and stays. A folder prompt's cached scores, kept by site, stay behind, and its stories are classified again.

    While the previous owner holds their seat, what the previous account holds under those paths is the team's, and all
    of it moves. It is looked at once everything is read, under both accounts' classifier locks, which a departure's
    capture waits on (_capture_folder_state), so a departure that begins while the pass reads stops it before it moves
    anything. Once their seat has ended during the move, the previous account can hold under those paths what they
    made, renamed or changed there on their own since, which stays theirs, so from then on every pass moves the team's
    folder state as the departure captured it, and looks at nothing else of the previous account
    (_move_captured_folder_state). While the departure is not decided (DEPARTURE_DECIDING), nothing moves and the pass
    answers False, to be run again once it is. A pass that is done leaves the new account marked as holding folder
    training whenever it holds some, the training an earlier pass moved before it stopped included. Returns whether the
    pass is done."""
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return True
    old, new = move.from_user_id, move.to_user_id
    new_root = _root_title(team.pk, new, team.name)
    moved_training = False
    departure = move.from_user_left_date
    if not departure:
        old_root = _root_title(team.pk, old, team.name)
        with _classifier_locks(old, new):
            found = []
            for model, field, lookup in _folder_documents():
                for document in list(
                    model.objects(user_id=old, **lookup).read_preference(ReadPreference.PRIMARY)
                ):
                    below = _team_path_of(getattr(document, field), old_root)
                    if below is not None:
                        found.append((model, field, document, below))
            departure = _departure(r, move)
            if departure is None:
                for model, field, document, below in found:
                    moved = _move_folder_document(model, field, document, new, new_root + below)
                    moved_training = moved_training or moved
    if departure == DEPARTURE_DECIDING:
        return False
    if departure:
        moved_training = _move_captured_folder_state(r, move, new_root)
    if moved_training or _folder_training_unmarked(new):
        # state_move.py: folder training is read only for an account that has some (apps/analyzer/views.py).
        Profile.objects.filter(user_id=new, has_scoped_classifiers__in=[False, None]).update(
            has_scoped_classifiers=True
        )
    return True


def _folder_training_unmarked(user_id):
    """Whether the account holds folder training but is not marked as holding some, as when a folder pass stopped once
    training had moved and before it marked the account: the training it moved has left the previous account, or the
    capture, so the pass run again does not move it, and finds it here instead. One query once the account is marked,
    and one a model of folder training until then."""
    if not Profile.objects.filter(user_id=user_id, has_scoped_classifiers__in=[False, None]).exists():
        return False
    return any(
        model.objects(user_id=user_id, scope="folder").only("id").first() is not None
        for model in SCOPED_CLASSIFIER_CLASSES
    )


def _same_place(model, field, document, user_id):
    """The lookup of what an account holds at the same place as a folder document: the same path, and for a training
    notification the same rule."""
    same_place = {"user_id": user_id, field: getattr(document, field)}
    if model is MUserClassifierNotification:
        same_place.update(
            classifier_type=document.classifier_type, classifier_value=document.classifier_value
        )
    return same_place


def _move_folder_document(model, field, document, user_id, path):
    """One document of the team's folder state moved to path on the new account, or deleted where that account holds
    one for the same place already, which was set since the flip and stays. Under both accounts' classifier locks.
    Returns whether it is folder training."""
    setattr(document, field, path)
    if model in SCOPED_CLASSIFIER_CLASSES or model is MClassifierPrompt:
        move_classifier(document, "user_id", user_id)
        return model is not MClassifierPrompt
    if model.objects(**_same_place(model, field, document, user_id)).first():
        model.objects(pk=document.pk).delete()
        return False
    document.user_id = user_id
    try:
        document.save()
    except NotUniqueError:
        model.objects(pk=document.pk).delete()
    return False


def _give_captured(model, field, captured, user_id, path):
    """A copy of a document of the team's folder state, with the values the departure captured, at path on the new
    account, unless that account holds one for the same place already, which stays. Under both accounts' classifier
    locks. Returns whether it is folder training."""
    setattr(captured, field, path)
    if model in SCOPED_CLASSIFIER_CLASSES or model is MClassifierPrompt:
        _copy_document(captured, user_id, unique=lambda copy: matching_classifiers(model, copy))
        return model is not MClassifierPrompt
    if model.objects(**_same_place(model, field, captured, user_id)).first():
        return False
    data = _identity(captured)
    data["user_id"] = user_id
    try:
        model(**data).save()
    except NotUniqueError:
        pass
    return False


def _stored(document):
    """A document's stored values as a capture keeps them (_capture_folder_state)."""
    return json_util.loads(json_util.dumps(document.to_mongo()))


def _capture_folder_state(r, move, token):
    """The team's folder state on the previous account as it is at its previous owner's departure, captured beside the
    move for every folder pass after it (_move_captured_folder_state): each document under the paths of the team's
    folders (_folder_documents), with its place below the team's top level folder and every value it has, and the
    token of the mark set with it, replacing any capture a departure that never committed left.

    It is taken under the team row lock, before the seat's end commits (previous_owner_leaving), so nothing the
    previous owner does on their own comes before it, and under the previous account's classifier lock, which training
    written there waits on, and which a folder pass holds while it reads and moves, so it holds everything the team
    wrote there before the departure, nothing written after, and nothing a pass has moved. Read with the team's paths
    in the query and written FOLDER_CAPTURE_PAGE_SIZE documents a round trip, kept SNAPSHOT_KEPT. A previous owner's
    leaving or removal comes after the flip, whose settle moves the team's folder state at once, so the capture
    usually holds only what requests under way at the flip wrote; it holds all of it at a lapse before the flip, or
    when the settle has not run yet."""
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return
    old = move.from_user_id
    root = _root_title(team.pk, old, team.name)
    key = _captured_key(move.team_id)
    pipeline = r.pipeline(transaction=False)
    pipeline.delete(key)
    pipeline.hset(key, CAPTURE_TOKEN, token)
    pipeline.expire(key, SNAPSHOT_KEPT)
    with classifier_write_lock(old):
        for model, field, lookup in _folder_documents():
            documents = model.objects(user_id=old, **{field + "__startswith": root}, **lookup)
            for document in documents.read_preference(ReadPreference.PRIMARY):
                below = _team_path_of(getattr(document, field), root)
                if below is None:
                    continue
                pipeline.hset(
                    key,
                    "%s:%s" % (model.__name__, document.pk),
                    json_util.dumps({"below": below, "document": document.to_mongo()}),
                )
                if len(pipeline) >= FOLDER_CAPTURE_PAGE_SIZE:
                    pipeline.execute()
        pipeline.execute()


def _move_captured_folder_state(r, move, new_root):
    """The team's folder state as its previous owner's departure captured it (_capture_folder_state) moved to the new
    account's paths, about FOLDER_CAPTURE_PAGE_SIZE documents at a time, each page read in one query a model and moved
    under both accounts' classifier locks. A document the previous account still holds as it was captured moves as the
    folder pass moves one (_move_folder_document). One the previous owner has changed or removed since is theirs as
    they left it, and the new account gets a copy of the captured one, with the team's values (_give_captured). Nothing
    else of the previous account is looked at, so whatever they made, renamed or changed there on their own stays
    theirs. Each page leaves the capture once moved, so a later pass moves only what is still to move, and what the team
    removed from the new account since stays removed; a pass that stops inside a page does that page again, and finds
    what it moved already on the new account, which stays. With no capture, which only a key Redis lost leaves, nothing
    more moves, since nothing on the previous account can be told from the previous owner's own. Returns whether any
    folder training moved."""
    key = _captured_key(move.team_id)
    if not r.exists(key):
        logging.info(
            " ---> Team %s's move found no capture of its folder state at its previous owner's departure, and moves"
            " nothing more of it" % move.team_id
        )
        return False
    old, new = move.from_user_id, move.to_user_id
    places = {model.__name__: (model, field) for model, field, _ in _folder_documents()}
    moved_training = False
    cursor = 0
    while True:
        cursor, page = r.hscan(key, cursor, count=FOLDER_CAPTURE_PAGE_SIZE)
        page.pop(CAPTURE_TOKEN, None)
        by_model = {}
        for name, value in sorted(page.items()):
            model_name, _, document_id = name.partition(":")
            by_model.setdefault(model_name, []).append((ObjectId(document_id), json_util.loads(value)))
        if by_model:
            with _classifier_locks(old, new):
                for model_name, entries in sorted(by_model.items()):
                    model, field = places[model_name]
                    held = model.objects(pk__in=[pk for pk, _ in entries], user_id=old)
                    held = {
                        document.pk: document for document in held.read_preference(ReadPreference.PRIMARY)
                    }
                    for pk, captured in entries:
                        path = new_root + captured["below"]
                        document = held.get(pk)
                        if document is not None and _stored(document) == captured["document"]:
                            moved = _move_folder_document(model, field, document, new, path)
                        else:
                            moved = _give_captured(
                                model, field, model._from_son(captured["document"]), new, path
                            )
                        moved_training = moved_training or moved
            r.hdel(key, *page)
        if cursor == 0:
            return moved_training


def _flip(move, own_reading=False):
    """The one moment the team's subscriptions change account, under the team row lock. For each site the previous
    account holds: a site the new owner already followed keeps their subscription, which takes the previous one's
    columns; any other moves to them as it is; a site the previous owner also files in folders of their own stays
    theirs, and the new owner gets a copy. Team.state_user is cleared and every member's cached team folders retired,
    so the next request of anyone on the team reads the new owner's account, and once it commits everyone is told to
    reload. A flip done already does nothing.

    With own_reading (_read_on_their_own), the new owner, who now holds the team's sites, keeps no own read state of
    them (apps/team/read_rows.py): their records end. A site whose own read state of theirs started keeps it as the
    team's, their subscription taking only the team's title, mute, settings and training (TEAM_COLUMNS), and one whose
    own read state joined the team's at the copy takes the later read date of the two; both are counted again. The
    previous owner, holding a seat on the active team, reads each site they see in a read receipts or personal folder
    on a read state of their own from now on: the subscription that held it for the team stays theirs with the read
    state it holds, recorded as their own, and the new owner gets a copy where they hold none. The moments those read
    states began to teach after a time read only in personal folders follow them (_move_taught). Once the flip commits,
    the teammates' own read states are settled as the new owner holds the team's sites (settle_read_rows_on_commit).

    The flip's last step, under the lock and just before the commit that sends everyone's reads and marks to the new
    owner's account, catches up once more the sites the previous owner reads on their own from now on and whose own
    read state the new owner hasn't started, where the previous account's read state changed since the catch up before
    the flip (_catch_up_before_the_flip), as its signature shows (_signature): what it took as the team's since then
    reaches the team's read state on the new account, whatever wrote it, a request built before the hand over or a
    task included. The step reads each such site's signature again (_changed_since_the_catch_up), MOVE_BATCH_SIZE
    sites a round trip and no story compared, catches up only the sites whose signature moved, usually none, and logs
    how many it caught up and how long it took.
    The lock holds back no mark, which takes none, so a mark that a request which read the team before the commit
    writes to the previous account after this step lands in what is the previous owner's own read state by then. It
    is a mark of theirs, the only account that marks such a site for the team, and no pass can tell it from what they
    read on their own after the flip, so it stays theirs, and none carries it (CATCH_UP_SITE).
    """
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=move.team_id).first()
        current = TeamStateMove.objects.filter(pk=move.pk, phase=TeamStateMove.PHASE_FLIP).first()
        if not team or not current:
            return
        old, new = move.from_user_id, move.to_user_id
        team_sites = Subquery(TeamFeed.objects.filter(team_id=team.pk).values("feed_id"))
        held = set(
            UserSubscription.objects.filter(user_id=old, feed_id__in=team_sites).values_list(
                "feed_id", flat=True
            )
        )
        followed = set(
            UserSubscription.objects.filter(user_id=new, feed_id__in=held).values_list("feed_id", flat=True)
        )
        kept = held & _own_folder_feed_ids(old)
        own_new, joined_new, own_old, read_alone = set(), set(), set(), set()
        if own_reading:
            own_new, joined_new, own_old, read_alone = _owners_reading_at_the_flip(team, move, held)
        keeping = kept | own_old
        both = sorted(held & followed)
        _take_columns(new, old, sorted(set(both) - own_new - joined_new), COPIED_COLUMNS)
        _take_columns(new, old, sorted(set(both) & own_new), TEAM_COLUMNS, recount=True)
        _take_columns(
            new,
            old,
            sorted(set(both) & joined_new),
            COPIED_COLUMNS,
            later=("last_read_date", "mark_read_date"),
            recount=True,
        )
        copies = sorted(keeping - followed)
        if copies:
            UserSubscription.objects.bulk_create(
                [
                    UserSubscription(
                        user_id=new, feed_id=row["feed_id"], **{c: row[c] for c in COPIED_COLUMNS}
                    )
                    for row in UserSubscription.objects.filter(user_id=old, feed_id__in=copies).values(
                        "feed_id", *COPIED_COLUMNS
                    )
                ]
            )
        moving = sorted(held - followed - keeping)
        if moving:
            UserSubscription.objects.filter(user_id=old, feed_id__in=moving).update(user_id=new)
        dropped = sorted(set(both) - keeping)
        if dropped:
            UserSubscription.objects.filter(user_id=old, feed_id__in=dropped).delete()
        if own_reading:
            TeamReadRow.objects.filter(team_id=team.pk, user_id=new).delete()
            if own_old:
                _record(team.pk, [(old, feed_id) for feed_id in sorted(own_old)])
                UserSubscription.objects.filter(user_id=old, feed_id__in=sorted(own_old)).update(
                    needs_unread_recalc=True
                )
            settle_read_rows_on_commit(team)
        _move_taught(team, move, own_new, joined_new, own_old)
        TeamParkedSite.objects.filter(team_id=team.pk, user_id=old).update(user_id=new)
        Team.objects.filter(pk=team.pk).update(state_user=None)
        Team.bump_folders_version(team.pk)
        now = datetime.datetime.now()
        TeamStateMove.objects.filter(pk=move.pk).update(
            phase=TeamStateMove.PHASE_SETTLE,
            cursor=None,
            kept_feed_ids=sorted(kept),
            dropped_feed_ids=dropped,
            flipped_date=now,
            progress_date=now,
        )
        logging.info(
            " ---> Team %s's state is on %s's account now: %s sites moved, %s merged, %s copied"
            % (team.pk, new, len(moving), len(both), len(copies))
        )
        team_id = team.pk
        transaction.on_commit(lambda: _publish_to_seats(team_id))
        if read_alone - own_new:
            started = time.monotonic()
            r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
            caught_up = _changed_since_the_catch_up(r, move, read_alone - own_new)
            _catch_up_until_the_flip(r, move, caught_up)
            logging.info(
                " ---> Team %s's flip caught up %s of %s sites the previous owner reads on their own, under the team"
                " row lock, in %.3fs"
                % (team.pk, len(caught_up), len(read_alone - own_new), time.monotonic() - started)
            )


def _move_taught(team, move, own_new, joined_new, own_old):
    """At the flip, under the team row lock: the moments read states of the team's sites began to teach the team's
    relevance after a time read only in personal folders (TeamSiteTaught, apps/team/read_rows.py) follow the read states
    the flip moves, as nobody's reading changes with it (_owners_reading_at_the_flip gives the sites):
    - a site whose own read state of the new owner's becomes the team's (own_new): the team's row takes theirs, moment
      or none, and goes where they have none, their reading having taught all along;
    - a site whose own read state of theirs joined the team's at the copy (joined_new): the team's moment becomes the
      later of its own and theirs, one with no moment counting as now, as a return to shared joins its readers;
    - a site the previous owner reads on their own from now on (own_old): their read state was the team's, so their
      row takes the team's as it was before the flip, moment or none, and they have none where the team had none;
    - the new owner, who holds the team's sites now, keeps no row of their own.
    A site whose own read state the new owner hadn't started keeps the team's row: the team's read state goes on. Every
    row is read before any is written, so the previous owner's takes the team's from before the flip. Nothing is asked
    of a team that keeps no rows (Team.keeps_taught_since, on the row the flip holds). One query to read, and a write
    for each row that changes; the flip raises the team's folders_version, which the site map follows."""
    if not team.keeps_taught_since:
        return
    new, old = move.to_user_id, move.from_user_id
    rows = {
        (user_id, feed_id): (row_id, since)
        for row_id, user_id, feed_id, since in TeamSiteTaught.objects.filter(team_id=team.pk)
        .filter(Q(user_id__isnull=True) | Q(user_id__in=[new, old]))
        .values_list("pk", "user_id", "feed_id", "taught_since")
    }
    teams = {feed_id: row for (user_id, feed_id), row in rows.items() if user_id is None}
    news = {feed_id: row for (user_id, feed_id), row in rows.items() if user_id == new}
    olds = {feed_id: row for (user_id, feed_id), row in rows.items() if user_id == old}
    now = datetime.datetime.now()
    gone = [row_id for row_id, _ in news.values()]
    moments, made = {}, []
    for feed_id in sorted(own_new):
        theirs, team_row = news.get(feed_id), teams.get(feed_id)
        if theirs is None:
            if team_row:
                gone.append(team_row[0])
        elif team_row:
            moments[team_row[0]] = theirs[1]
        else:
            made.append(
                TeamSiteTaught(team_id=team.pk, user_id=None, feed_id=feed_id, taught_since=theirs[1])
            )
    for feed_id in sorted(joined_new):
        theirs, team_row = news.get(feed_id), teams.get(feed_id)
        if theirs is None:
            continue
        latest = theirs[1] or now
        if team_row and team_row[1] is not None and team_row[1] >= latest:
            continue
        if team_row:
            moments[team_row[0]] = latest
        else:
            made.append(TeamSiteTaught(team_id=team.pk, user_id=None, feed_id=feed_id, taught_since=latest))
    for feed_id in sorted(own_old):
        team_row, own = teams.get(feed_id), olds.get(feed_id)
        if team_row is None:
            if own:
                gone.append(own[0])
        elif own:
            moments[own[0]] = team_row[1]
        else:
            made.append(
                TeamSiteTaught(team_id=team.pk, user_id=old, feed_id=feed_id, taught_since=team_row[1])
            )
    TeamSiteTaught.objects.filter(pk__in=gone).delete()
    for row_id, since in moments.items():
        TeamSiteTaught.objects.filter(pk=row_id).update(taught_since=since)
    TeamSiteTaught.objects.bulk_create(made, ignore_conflicts=True)


def _owners_reading_at_the_flip(team, move, held):
    """Of the sites the previous account holds for the team, under the team row lock at the flip: (those whose read state
    the new owner keeps on their own, started (TeamReadRow), which becomes the team's as it stands; those whose own read
    state of theirs is still recorded though they read the site with the team, which joined the team's at the copy;
    those the previous owner reads in a read receipts or personal folder, as a teammate holding a seat on the active
    team, on a read state of their own from now on; those they read in such a folder, seat or not, which no pass after
    the flip carries). The folders in three queries, the records and the seat in two."""
    new, old = move.to_user_id, move.from_user_id
    tree = TeamFolderTree(team)
    recorded = set(
        TeamReadRow.objects.filter(team_id=team.pk, user_id=new, feed_id__in=sorted(held)).values_list(
            "feed_id", flat=True
        )
    )
    own_new = recorded & _own_read_sites(tree, [new], recorded) if recorded else set()
    read_alone = _own_read_sites(tree, [old], held)
    own_old = set()
    if (
        team.status == Team.STATUS_ACTIVE
        and team.owner_id
        and TeamMember.objects.filter(team_id=team.pk, user_id=old, status=TeamMember.STATUS_ACTIVE).exists()
    ):
        own_old = read_alone
    return own_new, recorded - own_new, own_old, read_alone


def _take_columns(new, old, feed_ids, columns, later=(), recount=False):
    """The new account's subscriptions to these sites take these columns of the previous account's, the later of the
    two for those in later, and with recount are counted again. One update, none for no sites."""
    if not feed_ids:
        return
    assignments = [
        (
            '"%s" = GREATEST(moved_to."%s", moved_from."%s")' % (column, column, column)
            if column in later
            else '"%s" = moved_from."%s"' % (column, column)
        )
        for column in columns
        if not (recount and column == "needs_unread_recalc")
    ]
    if recount:
        assignments.append('"needs_unread_recalc" = true')
    with connection.cursor() as cursor:
        cursor.execute(
            'UPDATE "reader_usersubscription" AS moved_to SET %s '
            'FROM "reader_usersubscription" AS moved_from '
            "WHERE moved_to.user_id = %%s AND moved_from.user_id = %%s "
            "AND moved_to.feed_id = moved_from.feed_id AND moved_to.feed_id = ANY(%%s)"
            % ", ".join(assignments),
            [new, old, feed_ids],
        )


def _publish_to_seats(team_id):
    team = Team.objects.filter(pk=team_id).first()
    if team:
        publish_reload([username for _, username, _ in team_seats(team)])


def _settle(r, move, sites, finishing=False, own_reading=False):
    """One batch of sites settled on the new account: the reads and unreads written to the previous account since its
    copy carried over, and the site training, AI prompts, training notifications, notification settings, icons and
    saved stories moved. With finishing, the previous account's read state of each site is cleared after
    (_catch_up_read_state). A site the previous owner keeps as their own keeps its own, and the new account gets copies
    of its training and settings once, at the settle, unless the previous owner's seat has ended by then
    (_kept_sites_taken). Training moves a site at a time, each under both accounts' classifier locks, so a teammate's
    training waits on one site's documents at most. A subscription counted again since the flip, before its site's
    training reached the new account, is counted again, and with own_reading so is every teammate's own read state of
    a site whose training moved, since it is counted with the team's (apps/team/read_rows.py lay_over). Returns whether
    the batch is settled: False, with nothing of its training, settings or saves moved, when it holds a kept site and
    meets a departure not decided yet, in its scripts (WAITING_ON_DEPARTURE) or after them, to be done again once it is.
    """
    if not sites:
        return True
    caught_up = _catch_up_read_state(r, move, sites, finishing=finishing, own_reading=own_reading)
    if WAITING_ON_DEPARTURE in [how for how, _ in caught_up.values()]:
        return False
    old, new = move.from_user_id, move.to_user_id
    kept = set(move.kept_feed_ids) & set(sites)
    by_site = {}
    for model in SITE_TRAINING_CLASSES:
        rules = model.objects(user_id=old, feed_id__in=sites, social_user_id__in=[0, None])
        for rule in rules.read_preference(ReadPreference.PRIMARY):
            by_site.setdefault(rule.feed_id, []).append(rule)
    for prompt in MClassifierPrompt.objects(user_id=old, feed_id__in=sites).read_preference(
        ReadPreference.PRIMARY
    ):
        by_site.setdefault(prompt.feed_id, []).append(prompt)
    settings_of_sites = [
        (model, list(model.objects(user_id=old, feed_id__in=sites, **lookup)))
        for model, lookup in (
            (MUserClassifierNotification, {"scope__in": ["feed", None]}),
            (MUserFeedNotification, {}),
            (MCustomFeedIcon, {}),
        )
    ]
    # state_move.py: looked at once everything above is read, so nothing the previous owner writes on their own after
    # a departure this misses is among what was read (_kept_sites_taken).
    taken = _kept_sites_taken(r, move, finishing) if kept else True
    if taken is None:
        return False
    if not taken:
        by_site = {feed_id: documents for feed_id, documents in by_site.items() if feed_id not in kept}
        settings_of_sites = [
            (model, [document for document in documents if document.feed_id not in kept])
            for model, documents in settings_of_sites
        ]
    cache = redis.Redis(connection_pool=settings.REDIS_POOL)
    for feed_id, documents in sorted(by_site.items()):
        with _classifier_locks(old, new):
            for document in documents:
                _move_training(document, new, feed_id in kept, cache)
    for model, documents in settings_of_sites:
        for document in documents:
            _move_or_copy(model, document, new, keep=document.feed_id in kept)
    _move_saves(move, sites)
    if by_site:
        trained = UserSubscription.objects.filter(user_id=new, feed_id__in=sorted(by_site))
        trained.update(is_trained=True)
        trained.filter(unread_count_updated__gt=move.flipped_date).update(needs_unread_recalc=True)
        if own_reading:
            UserSubscription.objects.filter(feed_id__in=sorted(by_site)).filter(
                Exists(
                    TeamReadRow.objects.filter(
                        team_id=move.team_id, user_id=OuterRef("user_id"), feed_id=OuterRef("feed_id")
                    )
                )
            ).update(needs_unread_recalc=True)
    return True


def _kept_sites_taken(r, move, finishing):
    """Whether this pass copies the training, AI prompts, training notifications, notification settings and icons of
    the sites the previous owner keeps to the new account: at the settle, once, and only while the move has recorded no
    end of their seat (TeamStateMove.from_user_left_date) and holds no mark of one (_left_key).

    Once, because the previous owner's copy keeps all of these for good: a second copy at the finish would bring back
    whatever the team removed from the new account since the settle. And not once their seat has ended, because from
    then on what they change on their own copy is their own, so nothing more of a kept site is taken for the rest of
    the move: the team keeps the kept site's subscription, with its name, mute and auto mark read copied at the flip
    and its read state carried until the departure (CATCH_UP_SITE), and its training and settings when the settle
    copied them first. The caller reads the documents before asking, and the mark is set before the seat's end
    commits (previous_owner_leaving), so nothing the previous owner writes on their own after a departure this misses
    is among what it copies.

    None while only the mark is set (DEPARTURE_DECIDING): the departure may yet roll back, so the batch copies nothing
    and is done again once it is decided (_settle), a committed departure skipping the kept sites for good and one
    rolled back copying them."""
    if finishing:
        return False
    departure = _departure(r, move)
    if departure == DEPARTURE_DECIDING:
        return None
    return departure is None


def _move_training(document, user_id, keep, cache):
    """A rule or AI prompt of the team's site moved to the new account, its cached scores with it, or copied there
    with keep. Under both accounts' classifier locks (_settle)."""
    model = type(document)
    if keep:
        _copy_document(document, user_id, unique=lambda copy: matching_classifiers(model, copy))
        return
    if model is not MClassifierPrompt:
        move_classifier(document, "user_id", user_id)
        return
    cached_key = MClassifierPrompt._cache_key(document.user_id, str(document.pk), document.feed_id)
    move_classifier(document, "user_id", user_id)
    if MClassifierPrompt.objects(pk=document.pk, user_id=user_id).first() and cache.exists(cached_key):
        cache.rename(cached_key, MClassifierPrompt._cache_key(user_id, str(document.pk), document.feed_id))


def _identity(document):
    data = document.to_mongo().to_dict()
    data.pop("_id", None)
    return data


def _copy_document(document, user_id, unique):
    """A copy of a document on another account, unless that account has one for the same thing already."""
    data = _identity(document)
    data["user_id"] = user_id
    identity = {
        key: value for key, value in data.items() if key not in ("score", "creation_date", "classifier_type")
    }
    if unique(identity).only("id").first():
        return
    try:
        type(document)(**data).save()
    except NotUniqueError:
        return


def _move_or_copy(model, document, user_id, keep):
    """A notification setting, training notification or icon of the team's site, moved to the new account, or copied
    there with keep, unless the new account has one for the site already, set since the flip, which stays."""
    lookup = {"user_id": user_id, "feed_id": document.feed_id}
    if model is MUserClassifierNotification:
        lookup.update(classifier_type=document.classifier_type, classifier_value=document.classifier_value)
    if model.objects(**lookup).first():
        if not keep:
            document.delete()
        return
    if keep:
        data = _identity(document)
        data["user_id"] = user_id
        try:
            model(**data).save()
        except NotUniqueError:
            return
        return
    document.user_id = user_id
    try:
        document.save()
    except NotUniqueError:
        document.delete()


def _move_saves(move, sites):
    """The team's saved stories of these sites moved to the new account, still the team's, with who saved them, a site
    at a time and SAVES_PAGE_SIZE saves at a time, reading only what decides where each goes (_move_save). The
    teammates' kept counts of the team's saves are counted again once any has moved (apps/team/saves.py
    team_saves_changed). A save that has moved is no longer the team's on the previous account, so a run that stops
    and starts the batch again finds only the saves still to move."""
    team_saves = MStarredStory.objects(user_id=move.from_user_id, team_id=move.team_id).read_preference(
        ReadPreference.PRIMARY
    )
    moved = False
    for feed_id in sorted(team_saves.filter(story_feed_id__in=sites).distinct("story_feed_id")):
        for save in _each_team_save(team_saves, feed_id):
            _move_save(move, save)
            moved = True
    if moved:
        team_saves_changed(move.team_id)


def _move_left_saves(move):
    """The team's saves still on the previous account once every site the team holds has moved: saves of sites that
    left the team before the hand over, which stay the team's on the account that holds its sites (apps/team/saves.py).
    Each moves as _move_save moves a team save, so one the new account can't take beside a save of its own goes to its
    saver, as their own. Read SAVES_PAGE_SIZE at a time (_each_team_save), so a run that stops finds only the saves
    still to move."""
    team_saves = MStarredStory.objects(user_id=move.from_user_id, team_id=move.team_id).read_preference(
        ReadPreference.PRIMARY
    )
    moved = False
    for save in _each_team_save(team_saves, None):
        _move_save(move, save)
        moved = True
    if moved:
        team_saves_changed(move.team_id)


def _each_team_save(team_saves, feed_id):
    """Every save team_saves finds, of one site or with feed_id None of every site, SAVES_PAGE_SIZE at a time in story
    hash order on the account's (user_id, story_hash) index, each page read once the caller has handled the one before.
    Two saves of one site can share a story hash, which keeps six hex digits of the guid's digest, so each page starts
    at the last page's last story hash, that hash included, and leaves out the saves already read at it: no save is
    skipped and none is read twice, and the reading ends once each save has been read once, whether or not handling it
    took it out of team_saves."""
    after = None
    while True:
        page = _team_saves_page(team_saves, feed_id, after)
        for save in page:
            yield save
        if len(page) < SAVES_PAGE_SIZE:
            return
        last = page[-1].story_hash
        read_at_last = [save.pk for save in page if save.story_hash == last]
        if after and after[0] == last:
            read_at_last = after[1] + read_at_last
        after = (last, read_at_last)


def _team_saves_page(team_saves, feed_id, after):
    """The next SAVES_PAGE_SIZE of the team's saves on the previous account, of one site or with feed_id None of every
    site, from after on in story hash order: after is None for the first page, or (a story hash, the ids of the saves
    already read at it), and the page starts at that hash and leaves those saves out (_each_team_save). A site's saves
    sit together on the account's (user_id, story_hash) index, their story hashes all starting with the site's id.
    Only the fields a move decides by."""
    saves = team_saves
    start = ""
    if feed_id is not None:
        saves = saves.filter(story_feed_id=feed_id, story_hash__lt="%s;" % feed_id)
        start = "%s:" % feed_id
    last, read_at_last = after or (start, [])
    saves = saves.filter(story_hash__gte=last)
    if read_at_last:
        saves = saves.filter(id__nin=read_at_last)
    return list(
        saves.only("id", "story_hash", "story_guid", "saved_by").order_by("story_hash").limit(SAVES_PAGE_SIZE)
    )


def _move_save(move, save):
    """One team save moved where it goes: to the new account, still the team's, unless that account holds a save of
    its story already, the new owner's own, which stays theirs. Then to the teammate who saved it, as their own save
    with its tags, notes and highlights, which for the previous owner means it stays on their account as theirs. When
    that account is gone or holds another save of the story, it is kept under no account, as an unsave keeps it. Each
    change is one update of the save's account and team, made only while it is still the team's save on the previous
    account, so its stored content is never read or written again and no save moves twice."""
    old, new = move.from_user_id, move.to_user_id
    for account_id, still_the_teams in _save_destinations(move, save):
        held = MStarredStory.objects(user_id=account_id, story_guid=save.story_guid, id__ne=save.pk)
        if held.only("id").first():
            continue
        if account_id not in (old, new) and account_id not in move.saver_ids:
            # state_move.py: kept before the save moves, so a run that stops after it still counts them.
            move.saver_ids = sorted(set(move.saver_ids) | {account_id})
            TeamStateMove.objects.filter(pk=move.pk).update(saver_ids=move.saver_ids)
        changes = {"set__user_id": account_id, "set__starred_updated": datetime.datetime.now()}
        if not still_the_teams:
            changes["unset__team_id"] = True
        try:
            MStarredStory.objects(pk=save.pk, user_id=old, team_id=move.team_id).update_one(**changes)
            return
        except NotUniqueError:
            continue
    try:
        MStarredStory.objects(pk=save.pk, user_id=old, team_id=move.team_id).update_one(
            set__user_id=0, unset__team_id=True, set__starred_updated=datetime.datetime.now()
        )
    except NotUniqueError:
        MStarredStory.objects(pk=save.pk, user_id=old, team_id=move.team_id).delete()


def _save_destinations(move, save):
    """(account, whether the save stays the team's) of each place a team save can go, in order, the saver's account
    looked up only once the new account turned out to be taken."""
    yield move.to_user_id, True
    if save.saved_by and User.objects.filter(pk=save.saved_by).exists():
        yield save.saved_by, False


def _finished(move):
    """The move is done: the saved story counts of every account saves moved to or from are counted again, the
    followers of each site whose previous subscription the flip deleted are counted again off the worker, its record
    goes, and everyone on the team is told to reload."""
    from apps.team.tasks import RecountTeamSites

    for user_id in sorted({move.from_user_id, move.to_user_id} | set(move.saver_ids)):
        MStarredStoryCounts.count_for_user(user_id)
    dropped = move.dropped_feed_ids
    for start in range(0, len(dropped), RECOUNT_BATCH_SIZE):
        RecountTeamSites.delay(feed_ids=dropped[start : start + RECOUNT_BATCH_SIZE])
    redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).delete(
        _left_key(move.team_id), _captured_key(move.team_id), _signatures_key(move.team_id)
    )
    # state_move.py: last, so a run that stops before it does all of the above again, which counts the same.
    TeamStateMove.objects.filter(pk=move.pk).delete()
    _publish_to_seats(move.team_id)
    logging.info(" ---> Team %s's state finished moving to %s" % (move.team_id, move.to_user_id))
