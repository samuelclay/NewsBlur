"""What a More like this or Less like this press does to a list open in relevance order, within the second (POST
/relevance/feedback with snapshot and after_story_hash, apps/relevance/views.py save_feedback): the unread stories
below the reader that are like the pressed story move in the press's direction, in the reader's snapshot at once and in
the profile's kept scores until the profile learns the press, and the answer lists each story that moved. Undo puts
back exactly what the press moved, from the server's own record of it.

What moves. The press is saved first, as any press is (apps/relevance/feedback.py record_press). Then, only for a
snapshot of the person's own (apps/relevance/order.py, RLVs:<user id>:<snapshot id>) that is still open and holds both
the pressed story and the story the reader is on, the candidates are the stories the snapshot ranks below the reader,
at most CANDIDATES_CAP, less those its info flags (read when the list opened, or hidden by training) and those ranked
by another profile than the press's: a team press moves only team stories, and a press on the person's own site only
theirs. The pressed story's embedding is asked of the discovery index, then one search scores the candidates against
it on the server (apps/relevance/vectors.py similar_stories), answering only those at least
apps/relevance/scorer.py NUDGE_SIMILARITY_CUT alike. Of those, a story with a press of its own never moves (one find),
and the NUDGE_STORIES_CAP most similar of the rest are nudged by nudge_amount, in one script atomic on the server
(MOVE_SCRIPT) that skips, at the moment it writes, any story read since (its site's read set), any above the reader,
any its info flags, any without a kept score, and any whose own training decides its tier (a floor), which a nudge
never moves. A story whose tier changes takes its natural place in its new tier, the same date part of its rank, but
never at or above the reader: one that would land there, in a tier the reader has passed or newer than the reader in
the reader's own, goes just below the reader instead, the most similar first, so a press never puts a story where the
reader has already been and mark read on scroll would take it unseen. Each tier's count follows its stories.

Where a nudge lives. In the snapshot, as the moved story's new rank, which every later page reads at once. And in the
profile's kept score of the story (apps/relevance/scorer.py), as a reason M<amount>@<pressed story hash> beside the
score without it, the tier cut from the score and every such nudge together, at most NUDGE_LIMIT, so two presses never
move a story further than one can. The next opening, a teammate's too on a team's sites, ranks the story there, and a
nudge never needs a command of its own when a list is read. Nothing computed again keeps a nudge: once the profile is
rebuilt with the press among its examples (apps/relevance/builder.py), its kept scores are older than its revision
and are ranked again in the background (order.py rank_list), from the profile alone, so the press counts once, either
as a nudge or as what the profile learned. A training change that forgets a kept score forgets its nudge with it. A
nudge writes into the kept scores through the scorer's own rule: in the script that writes it, each site it touches
gets a new score generation (scorer.py forget_scores), so a scoring that read its generations before the press keeps
nothing over it, and it edits only a kept score present at that moment, keeping its revision, so it never brings back
a score forgotten since or makes an older one look current.

The record. Each press that nudged or moved anything is kept in RLVm:<account>:<scope> (apps/relevance/models.py
press_moves_key) under the pressed story's hash, for PRESS_RECORD_SECONDS from the profile's last such press: who
pressed, the value, when, the snapshot, each story nudged and by how much, where it moved each story in that snapshot
(before and after), and the record of the press it replaced. A switch or a clear on the story, made from a list in
relevance order, first takes back the press before it, its nudges, and each story of the list whose tier that changes
goes back to where a press first found it, or, held in another tier by another press's nudge, into that tier below
the reader as it is now; then it makes its own, so a switch from More to Less moves down what the More moved up.

Undo is a press of the value before with undo_moved: when the record is the person's own press, made in the last
UNDO_SECONDS, of the snapshot named or the one it was made in, it takes back that press's nudges and puts the nudges
of the press before it back, and every story it moved goes back to the exact place it had while it is still where the
press put it, with the counts, unless another press's nudge holds its kept score in the tier it moved to, so a later
press's moves stand. The snapshot's info keeps where a press first found each story it moved (a field m<story hash>),
so a story whose nudges a later Undo or switch takes back goes back there too. Otherwise the Undo saves the value
before as any press does, takes the record's nudges out, since the press they came from has changed, and moves
nothing, which the answer says (undone false). What the client sends back only says which press to undo: nothing in it
is read.

Teammates. A press on a team site is the team's, and moves only the presser's own snapshot. Everyone who sees the
site's folder, the presser's own other pages among them, hears relevance:vote:<story hash>:<value>:<user id>:<username>
once for each press, switch, clear and Undo (announce_press), and the next opening of their lists ranks with the
team's nudged kept scores. A press on a person's own site is told to nobody.

What it costs, whatever the list's size. A press with no snapshot costs what it always has. One with a snapshot adds,
to the round trip that asks for the profile's rebuild, a read-only script reading the snapshot (READ_SCRIPT) and a
check of the record; then, when it is a list's and some candidates are left, the index's two requests, the embedding
of the pressed story and the one search, and one find of the presses among the similar stories; then, when anything
is to be nudged or taken back, one script. Undo makes the one script. Nothing is locked or leased across the index's
requests: the script decides everything it writes from what is there when it runs."""

import time
import uuid
from collections import namedtuple

import redis
from django.conf import settings

from apps.relevance import vectors
from apps.relevance.access import relevance_profile_for
from apps.relevance.models import (
    MRelevanceFeedback,
    is_team_scope,
    press_moves_key,
    relevance_redis,
    score_generations_key,
    scores_key,
    snapshot_info_key,
    snapshot_key,
    snapshots_key,
)
from apps.relevance.order import (
    CANDIDATES_CAP,
    SNAPSHOT_ID,
    SNAPSHOT_SECONDS,
    TIER_SPAN,
    TIERS,
    tier_of,
)
from apps.relevance.refresh import request_refresh
from apps.relevance.scorer import (
    GENERATION_SECONDS,
    HIGHLY_RELEVANT_CUT,
    LESS_RELEVANT_CUT,
    LIKELY_RELEVANT_CUT,
    NOT_RELEVANT_CUT,
    NUDGE_LIMIT,
    NUDGE_SIMILARITY_CUT,
    NUDGE_STORIES_CAP,
    SCORE_PLACES,
    nudge_amount,
)
from apps.rss_feeds.models import MStory
from apps.team.accounts import feed_id_of, site_accounts

# moves.py: how long a profile's record of what its presses moved is kept from its last such press. The record takes
# back a press's nudges when it is switched or cleared from a list, and its kept nudges last until the profile is
# rebuilt with the press, which comes within a couple of minutes, so an hour leaves room for a rebuild that waits.
PRESS_RECORD_SECONDS = 60 * 60
# moves.py: how long a press's Undo puts back what it moved: the toast offers Undo for 8 seconds
# (media/js/newsblur/common/relevance_press.js UNDO_SECONDS), and its request may wait behind earlier presses on the
# presses' own queue.
UNDO_SECONDS = 60
# moves.py: what a team site's press is told as, to everyone who sees its folder.
VOTE_MESSAGE = "relevance:vote"
# moves.py: the counts a snapshot's info keeps, as a page answers them (order.py INFO_FIELDS), and how many of the
# bottom tier's stories training hides.
COUNT_FIELDS = tuple("c%d" % tier for tier in TIERS) + ("hidden",)

# moves.py: read what a press needs of the person's snapshot, in one read-only step (EVAL_RO). KEYS[1] is the snapshot
# and KEYS[2] its info; ARGV[1] the story the reader is on, ARGV[2] the pressed story and ARGV[3] the most stories to
# read below the reader. nil when the snapshot is gone or holds either story not; otherwise {the reader's rank, {the
# stories below the reader its info flags nothing of, highest first}, {each tier's count, top first, and the hidden
# count}}.
READ_SCRIPT = """
if redis.call('EXISTS', KEYS[2]) == 0 then
  return nil
end
local reader = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not reader or not redis.call('ZSCORE', KEYS[1], ARGV[2]) then
  return nil
end
local below = redis.call('ZREVRANGEBYSCORE', KEYS[1], '(' .. reader, '-inf', 'LIMIT', 0, tonumber(ARGV[3]))
local unflagged = {}
if #below > 0 then
  local flags = redis.call('HMGET', KEYS[2], unpack(below))
  for place, story in ipairs(below) do
    if not flags[place] then
      unflagged[#unflagged + 1] = story
    end
  end
end
return {reader, unflagged, redis.call('HMGET', KEYS[2], 'c2', 'c1', 'c0', 'c-1', 'c-2', 'hidden')}
"""

# moves.py: make what a press, or an Undo, moves, in one step atomic on the server, as the module docstring lays out.
# KEYS[1] is the profile's record of what its presses moved, KEYS[2] its score generations and KEYS[3] the person's set
# of snapshots. ARGV: 1 "press" or "undo"; 2 "1" to write nothing and answer what would change, run read-only; 3 the
# pressed story; 4 the person's user id; 5 the value now saved (1, -1, or 0 for none); 6 now, a Unix time; 7 the
# snapshot named, "<user id>:<snapshot id>", or ""; 8 the story the reader is on, or ""; 9, 10 and 11 the beginnings of
# a kept score hash's key (before the feed id), a snapshot's and a snapshot info's (before "<user id>:<snapshot id>");
# 12 the new score generation for the sites it changes; 13 the press's id; 14 to 17 how long a record, a generation, an
# Undo and a snapshot live, in seconds; 18 order.py TIER_SPAN; 19 NUDGE_LIMIT and 20 NUDGE_STORIES_CAP; 21 to 24 the
# four cuts, top first, the limit and cuts in ten thousandths of a score; then four values for each story to nudge, the
# most similar first: its hash, its feed id, the signed amount and the key of the read set holding its read state.
# The first time a press moves a story in a snapshot, the snapshot's info keeps where it was as a field m<story hash>,
# so a story whose nudges are all taken back, by an Undo or a switch of whichever press made them, goes back exactly
# there. Returns {1 when an Undo put back what its press moved, else 0; {story, rank before, rank after, ...} of each
# story whose place changed; {story, feed id, kept score before, after, ...} of each kept score changed; the snapshot's
# counts after it as READ_SCRIPT gives them, or {} without a snapshot}.
MOVE_SCRIPT = """
local mode, dry = ARGV[1], ARGV[2] == '1'
local pressed, presser, value, now = ARGV[3], ARGV[4], tonumber(ARGV[5]), tonumber(ARGV[6])
local asked, reader = ARGV[7], ARGV[8]
local kept_prefix, snapshot_prefix, info_prefix = ARGV[9], ARGV[10], ARGV[11]
local generation, press_id = ARGV[12], ARGV[13]
local record_seconds, generation_seconds = tonumber(ARGV[14]), tonumber(ARGV[15])
local undo_seconds, snapshot_seconds = tonumber(ARGV[16]), tonumber(ARGV[17])
local span, limit, cap = tonumber(ARGV[18]), tonumber(ARGV[19]), tonumber(ARGV[20])
local cuts = {tonumber(ARGV[21]), tonumber(ARGV[22]), tonumber(ARGV[23]), tonumber(ARGV[24])}

local kept, ranks, originals, counts, sites, tiers, settled = {}, {}, {}, {}, {}, {}, {}
local changed, changed_order, moved, moved_order = {}, {}, {}, {}
local snapshot_key, info_key, alive = nil, nil, false
local clamped = 0

local function ten_thousandths(text)
  local number = tonumber(text) * 10000
  if number < 0 then
    return -math.floor(-number + 0.5)
  end
  return math.floor(number + 0.5)
end

local function tier_of_score(score)
  if score >= cuts[1] then
    return 2
  elseif score >= cuts[2] then
    return 1
  elseif score > cuts[3] then
    return 0
  elseif score > cuts[4] then
    return -1
  end
  return -2
end

local function tier_of_rank(rank)
  return math.floor(rank / span) - 2
end

-- a kept score with drop's nudge taken out and, unless the story's own training decides its tier, add's nudge of
-- amount put in, ahead of the other reasons; with the tier it had, the tier it has now, and whether add's went in. nil
-- when nothing changes.
local function edited(value, drop, add, amount)
  local tier, score, reasons, revision = string.match(value, '^([^|]*)|([^|]*)|([^|]*)|([^|]*)$')
  if not tier then
    return nil
  end
  local codes, others, floored, total, changes = {}, {}, false, 0, false
  for reason in string.gmatch(reasons, '[^,]+') do
    local nudge, story = string.match(reason, '^M([+-]%d+)@(.+)$')
    if nudge then
      if story == drop or story == add then
        changes = true
      else
        codes[#codes + 1] = reason
        total = total + tonumber(nudge)
      end
    else
      others[#others + 1] = reason
      local kind = string.sub(reason, 1, 2)
      if kind == 'T+' or kind == 'T-' or kind == 'H-' or kind == 'A+' or kind == 'A-' then
        floored = true
      end
    end
  end
  local added = false
  if add and not floored then
    codes[#codes + 1] = string.format('M%+d@%s', amount, add)
    total = total + amount
    changes, added = true, true
  end
  if not changes then
    return nil
  end
  local before = tonumber(tier)
  local after = before
  if not floored then
    after = tier_of_score(ten_thousandths(score) + math.max(-limit, math.min(limit, total)))
  end
  for _, reason in ipairs(others) do
    codes[#codes + 1] = reason
  end
  return string.format('%d', after) .. '|' .. score .. '|' .. table.concat(codes, ',') .. '|' .. revision,
    before, after, added
end

local function story_kept(feed, story)
  local field = feed .. '|' .. story
  if kept[field] == nil then
    kept[field] = redis.call('HGET', kept_prefix .. feed, story) or false
  end
  return kept[field]
end

-- edit a story's kept score as edited does, and note how its kept tier changed over the whole step
local function edit(feed, story, drop, add, amount)
  local value = story_kept(feed, story)
  if not value then
    return nil
  end
  local new, before, after, added = edited(value, drop, add, amount)
  if not new then
    return nil
  end
  kept[feed .. '|' .. story] = new
  sites[feed] = true
  if changed[story] then
    changed[story][3] = new
    tiers[story][2] = after
  else
    changed[story] = {feed, value, new}
    changed_order[#changed_order + 1] = story
    tiers[story] = {before, after}
  end
  if not dry then
    redis.call('HSET', kept_prefix .. feed, story, new)
  end
  return before, after, added
end

local function open(snapshot)
  if not snapshot or snapshot == '' then
    return false
  end
  snapshot_key, info_key = snapshot_prefix .. snapshot, info_prefix .. snapshot
  return redis.call('EXISTS', info_key) == 1
end

local function rank_of(story)
  if ranks[story] == nil then
    local rank = redis.call('ZSCORE', snapshot_key, story)
    ranks[story] = rank and tonumber(rank) or false
  end
  return ranks[story]
end

-- where a press first found a story in this snapshot, kept in its info as m<story hash> the first time one moves it
local function original_of(story)
  if originals[story] == nil then
    local original = redis.call('HGET', info_key, 'm' .. story)
    originals[story] = original and tonumber(original) or false
  end
  return originals[story]
end

local function place(story, rank)
  local before = rank_of(story)
  if not before or before == rank then
    return
  end
  if not original_of(story) then
    originals[story] = before
    if not dry then
      redis.call('HSET', info_key, 'm' .. story, string.format('%.0f', before))
    end
  end
  ranks[story] = rank
  if moved[story] then
    moved[story][2] = rank
  else
    moved[story] = {before, rank}
    moved_order[#moved_order + 1] = story
  end
  local from, to = tier_of_rank(before), tier_of_rank(rank)
  if from ~= to then
    counts[from] = (counts[from] or 0) - 1
    counts[to] = (counts[to] or 0) + 1
  end
  if not dry then
    redis.call('ZADD', snapshot_key, string.format('%.0f', rank), story)
    if from ~= to then
      redis.call('HINCRBY', info_key, 'c' .. from, -1)
      redis.call('HINCRBY', info_key, 'c' .. to, 1)
    end
  end
end

-- a story whose kept tier is now tier goes back to where a press first found it when that is its tier, otherwise to
-- the same date part in that tier, unless it is in that tier already, and never at or above the reader's rank when
-- there is one: then just below the reader, each such story below the one before
local function settle(story, tier, reader_rank)
  local rank = rank_of(story)
  if not rank then
    return
  end
  settled[story] = true
  local original = original_of(story) or rank
  local target = original
  if tier ~= tier_of_rank(original) then
    if tier_of_rank(rank) == tier then
      return
    end
    target = (tier + 2) * span + original % span
    if reader_rank and target >= reader_rank then
      clamped = clamped + 1
      target = reader_rank - clamped
    end
  end
  place(story, target)
end

-- every story a record's press moved in its snapshot back where it was, while it is where the press put it, unless
-- its kept tier stayed as it was in this step, held there by another press's nudge
local function put_back(record)
  for story, places in pairs(record.r) do
    local changes = tiers[story]
    if rank_of(story) == tonumber(places[2]) and (not changes or changes[1] ~= changes[2]) then
      place(story, tonumber(places[1]))
      settled[story] = true
    end
  end
end

-- every other story whose kept tier this step changed and that a press moved in this snapshot before, settled anew
local function settle_rest(reader_rank)
  for story, changes in pairs(tiers) do
    if not settled[story] and changes[1] ~= changes[2] and rank_of(story) and original_of(story) then
      settle(story, changes[2], reader_rank)
    end
  end
end

local text = redis.call('HGET', KEYS[1], pressed)
local record = text and cjson.decode(text) or nil
local undone = 0

if mode == 'undo' then
  if record then
    local valid = tostring(record.u) == presser and now - tonumber(record.t) <= undo_seconds and record.s ~= ''
      and (asked == '' or asked == record.s) and ((record.o and tonumber(record.o.x)) or 0) == value
    for story, entry in pairs(record.d) do
      edit(entry[1], story, pressed, nil, 0)
    end
    if valid then
      if record.o then
        for story, entry in pairs(record.o.d) do
          edit(entry[1], story, nil, pressed, tonumber(entry[2]))
        end
      end
      alive = open(record.s)
      if alive then
        put_back(record)
        settle_rest(false)
      end
      undone = 1
    end
    if not dry then
      if valid and record.o then
        redis.call('HSET', KEYS[1], pressed, cjson.encode(record.o))
      else
        redis.call('HDEL', KEYS[1], pressed)
      end
    end
  end
else
  alive = open(asked)
  local reader_rank = alive and reader ~= '' and rank_of(reader)
  if record then
    for story, entry in pairs(record.d) do
      edit(entry[1], story, pressed, nil, 0)
    end
  end
  local nudged = {}
  if value ~= 0 and reader_rank then
    local count = 0
    for at = 25, #ARGV, 4 do
      if count >= cap then
        break
      end
      local story, feed, amount, read_key = ARGV[at], ARGV[at + 1], tonumber(ARGV[at + 2]), ARGV[at + 3]
      local rank = rank_of(story)
      if rank and rank < reader_rank and not redis.call('HGET', info_key, story)
          and redis.call('SISMEMBER', read_key, story) == 0 then
        local before, after, added = edit(feed, story, nil, pressed, amount)
        if added then
          count = count + 1
          nudged[story] = {feed, amount}
          if after ~= before then
            settle(story, after, reader_rank)
          end
        end
      end
    end
  end
  if alive then
    settle_rest(reader_rank)
  end
  if not dry and (next(nudged) or next(moved) or record) then
    local places = {}
    for story, entry in pairs(moved) do
      places[story] = {string.format('%.0f', entry[1]), string.format('%.0f', entry[2])}
    end
    if record then
      record.o = nil
    end
    redis.call('HSET', KEYS[1], pressed, cjson.encode({i = press_id, u = tonumber(presser), x = value, t = now,
      s = (alive and asked) or '', d = nudged, r = places, o = record}))
    redis.call('EXPIRE', KEYS[1], record_seconds)
  end
end

if not dry then
  local generations = {}
  for feed in pairs(sites) do
    generations[#generations + 1] = feed
    generations[#generations + 1] = generation
  end
  if #generations > 0 then
    redis.call('HSET', KEYS[2], unpack(generations))
    redis.call('EXPIRE', KEYS[2], generation_seconds)
  end
  if alive and #moved_order > 0 then
    redis.call('EXPIRE', snapshot_key, snapshot_seconds)
    redis.call('EXPIRE', info_key, snapshot_seconds)
    redis.call('EXPIRE', KEYS[3], snapshot_seconds)
  end
end

local moves = {}
for _, story in ipairs(moved_order) do
  local entry = moved[story]
  if entry[1] ~= entry[2] then
    moves[#moves + 1] = story
    moves[#moves + 1] = string.format('%.0f', entry[1])
    moves[#moves + 1] = string.format('%.0f', entry[2])
  end
end
local edits = {}
for _, story in ipairs(changed_order) do
  local entry = changed[story]
  if entry[2] ~= entry[3] then
    edits[#edits + 1] = story
    edits[#edits + 1] = entry[1]
    edits[#edits + 1] = entry[2]
    edits[#edits + 1] = entry[3]
  end
end
local totals = {}
if alive then
  local fields = {'c2', 'c1', 'c0', 'c-1', 'c-2', 'hidden'}
  local held = redis.call('HMGET', info_key, unpack(fields))
  for place, _ in ipairs(fields) do
    local count = tonumber(held[place] or '0')
    if dry and place <= 5 then
      count = count + (counts[3 - place] or 0)
    end
    totals[place] = string.format('%d', count)
  end
end
return {undone, moves, edits, totals}
"""

# moves.py: what a press moved: moved, [{"story_hash", "tier", "rank"}] of each story whose place in the snapshot
# changed, as the list answers a story's (order.py RelevanceList.respond), top first; counts, the snapshot's
# {"<tier>": unread stories} after it, and hidden, how many of the bottom tier training hides, both None without a
# snapshot; undone, for an Undo whether it put back what its press moved, else None; and for the measuring command,
# changes, [(story hash, feed id, kept score before, after)], places, {story hash: (rank before, rank after)}, and
# similar, {story hash: cosine similarity} of the stories the index found alike.
PressMoves = namedtuple("PressMoves", ["moved", "counts", "hidden", "undone", "changes", "places", "similar"])
NOTHING_MOVED = PressMoves([], None, None, None, [], {}, {})


def answer_keys(moves):
    """What a press's answer gains (apps/relevance/views.py save_feedback): moved and moved_count, the snapshot's counts
    as relevance_counts and relevance_hidden when it has one, and undone for an Undo."""
    answer = {"moved": moves.moved, "moved_count": len(moves.moved)}
    if moves.counts is not None:
        answer.update(relevance_counts=moves.counts, relevance_hidden=moves.hidden)
    if moves.undone is not None:
        answer["undone"] = moves.undone
    return answer


def press_moves(user, key, story_hash, value, snapshot=None, after_story_hash=None, undo=False, dry=False):
    """Move what the person's press of value (1, -1, or 0 for a clear) on story_hash, under the profile key, moves in
    their list open in relevance order, snapshot, with the reader on after_story_hash, or with undo what the press
    being undone moved, as the module docstring lays out, and ask for the profile's rebuild in the same round trip as
    the snapshot's read. The press itself is already saved. Returns PressMoves. dry writes nothing at all, the rebuild's
    request included, and answers what would move (apps/relevance/management/commands/relevance_measure.py).
    """
    snapshot = snapshot if snapshot and SNAPSHOT_ID.match(snapshot) else None
    if undo:
        if not dry:
            request_refresh(key)
        return _move(user, key, story_hash, value, "undo", snapshot, None, [], dry, {})
    reader = (
        after_story_hash if after_story_hash and MStory.RE_STORY_HASH.fullmatch(after_story_hash) else None
    )
    if not snapshot or not reader:
        if not dry:
            request_refresh(key)
        return NOTHING_MOVED

    pipeline = relevance_redis().pipeline(transaction=False)
    if not dry:
        request_refresh(key, pipeline=pipeline)
    pipeline.execute_command(
        "EVAL_RO",
        READ_SCRIPT,
        2,
        snapshot_key(user.pk, snapshot),
        snapshot_info_key(user.pk, snapshot),
        reader,
        story_hash,
        CANDIDATES_CAP,
    )
    pipeline.hexists(press_moves_key(*key), story_hash)
    read, recorded = pipeline.execute()[-2:]
    if read is None:
        return NOTHING_MOVED
    _, below, held = read
    nudges, similar = _nudges(user, key, story_hash, value, below) if value else ([], {})
    if not nudges and not recorded:
        counts, hidden = _counts(held)
        return PressMoves([], counts, hidden, None, [], {}, similar)
    return _move(user, key, story_hash, value, "press", snapshot, reader, nudges, dry, similar)


def _nudges(user, key, story_hash, value, below):
    """([(story hash, feed id, signed amount, its read set's key)] of the stories below the reader, ranked by the
    press's profile, to nudge, the most similar first, {story hash: similarity} of those the index found alike): the
    pressed story's embedding, one search of the candidates against it, and one find of their own presses."""
    accounts = site_accounts(user)
    candidates = [
        candidate
        for candidate in below
        if candidate != story_hash and relevance_profile_for(user, feed_id_of(candidate)) == key
    ]
    if not candidates:
        return [], {}
    found = vectors.story_vectors([story_hash], wait=vectors.PRESS_WAIT_SECONDS)
    if not found or story_hash not in found:
        # moves.py: the index is away, slow, or has no embedding of the pressed story yet: the press is saved, and
        # nothing moves.
        return [], {}
    similar = vectors.similar_stories(
        found[story_hash], candidates, NUDGE_SIMILARITY_CUT, vectors.PRESS_WAIT_SECONDS
    )
    listed = set(candidates)
    similar = {
        candidate: similarity
        for candidate, similarity in (similar or {}).items()
        if candidate in listed and nudge_amount(similarity, value)
    }
    if not similar:
        return [], similar
    pressed = {
        press.story_hash
        for press in MRelevanceFeedback.objects(
            account_id=key.account_id, scope=key.scope, story_hash__in=sorted(similar)
        ).only("story_hash")
    }
    ordered = sorted(
        (candidate for candidate in similar if candidate not in pressed),
        key=lambda candidate: (-similar[candidate], candidate),
    )
    return [
        (
            candidate,
            feed_id_of(candidate),
            nudge_amount(similar[candidate], value),
            # moves.py: the read set the story views read the story's read state from, the team owner's for a site
            # whose reads are the team's (apps/reader/models.py RUserStory).
            "RS:%s:%s" % (accounts.read_user_id(feed_id_of(candidate)), feed_id_of(candidate)),
        )
        for candidate in ordered
    ], similar


def _move(user, key, story_hash, value, mode, snapshot, reader, nudges, dry, similar):
    """Run MOVE_SCRIPT for the press or the Undo, and read what it answers as PressMoves."""
    keys = [press_moves_key(*key), score_generations_key(*key), snapshots_key(user.pk)]
    args = [
        mode,
        "1" if dry else "0",
        story_hash,
        user.pk,
        value,
        int(time.time()),
        "%s:%s" % (user.pk, snapshot) if snapshot else "",
        reader or "",
        scores_key(key.account_id, key.scope, ""),
        _key_beginning(snapshot_key),
        _key_beginning(snapshot_info_key),
        uuid.uuid4().hex,
        uuid.uuid4().hex[:10],
        PRESS_RECORD_SECONDS,
        GENERATION_SECONDS,
        UNDO_SECONDS,
        SNAPSHOT_SECONDS,
        TIER_SPAN,
        _ten_thousandths(NUDGE_LIMIT),
        NUDGE_STORIES_CAP,
        *[
            _ten_thousandths(cut)
            for cut in (HIGHLY_RELEVANT_CUT, LIKELY_RELEVANT_CUT, LESS_RELEVANT_CUT, NOT_RELEVANT_CUT)
        ],
    ]
    for nudge in nudges:
        args.extend(nudge)
    undone, moves, edits, totals = relevance_redis().execute_command(
        "EVAL_RO" if dry else "EVAL", MOVE_SCRIPT, len(keys), *keys, *args
    )
    places = {
        moves[at]: (int(float(moves[at + 1])), int(float(moves[at + 2]))) for at in range(0, len(moves), 3)
    }
    moved = sorted(
        (
            {"story_hash": moved_hash, "tier": tier_of(after), "rank": after}
            for moved_hash, (_, after) in places.items()
        ),
        key=lambda entry: (-entry["rank"], entry["story_hash"]),
    )
    changes = [
        (edits[at], int(edits[at + 1]), edits[at + 2], edits[at + 3]) for at in range(0, len(edits), 4)
    ]
    counts, hidden = _counts(totals) if totals else (None, None)
    return PressMoves(
        moved, counts, hidden, bool(undone) if mode == "undo" else None, changes, places, similar
    )


def _counts(held):
    """({"<tier>": count}, hidden) of a snapshot's counts as the scripts read them, top tier first, then hidden."""
    values = [int(value or 0) for value in held]
    return {str(tier): count for tier, count in zip(TIERS, values)}, values[len(TIERS)]


def _key_beginning(key_function):
    """The beginning of a person's snapshot key or snapshot info key, before "<user id>:<snapshot id>", so the script
    names the snapshot a record names (apps/relevance/models.py snapshot_key, snapshot_info_key)."""
    return key_function(0, "s")[: -len("0:s")]


def _ten_thousandths(score):
    return int(round(score * 10**SCORE_PLACES))


def announce_press(user, key, story_hash, value):
    """Tell everyone who sees a team site's folder, the presser's own open pages among them, of a press, a switch, a
    clear or an Undo on one of its stories, value being what the story holds now (1, -1 or 0), in one message each
    (apps/team/accounts.py state_channels, the channels a mute or training on the site is told on): VOTE_MESSAGE,
    "relevance:vote:<story hash>:<value>:<user id>:<username>". A press on a person's own site is told to nobody.
    """
    if not is_team_scope(key.scope):
        return
    channels = site_accounts(user).state_channels([feed_id_of(story_hash)])
    message = "%s:%s:%d:%d:%s" % (VOTE_MESSAGE, story_hash, value, user.pk, user.username)
    pipeline = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pipeline(transaction=False)
    for channel in channels:
        pipeline.publish(channel, message)
    pipeline.execute()
