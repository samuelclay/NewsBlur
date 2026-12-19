"""Sort by relevance, the story order beside Newest and Oldest: a list opened with order=relevance comes back in five
groups, Highly relevant (+2) down to Not at all relevant (-2), newest first inside each, paged so that nothing shifts
or repeats while stories arrive. The story views (apps/reader/views.py load_river_stories__redis and load_single_feed)
ask it through RelevanceList and format each page exactly as they format a page in date order.

Who gets it. An account with relevance (apps/relevance/access.py has_relevance, Premium Archive and up). Anyone else
who asks for it is served Newest first, as if they had asked for that, and the answer says so (order). A search, the
saved stories filter, a classifier filter view and a site the person doesn't follow are served in their own order
too, without groups.

The candidates. The list's unread stories, or all of them by the read filter, with the date filters applied, read with
the keys the river's own UserSubscription.story_hashes prepares for each site, newest first: the newest
CANDIDATES_CAP, merged by a read-only script on the server that reads a few stories of a site at a time
(list_candidates), so the server reads about CANDIDATES_CHUNK stories a site and the request gets the cap and
one more, however many sites the list has. Sites whose unread stories training all hides are read too, since
nothing is hidden here. When older stories were left out the answer says so (relevance_older), and they are
still in Newest first. The copies a date filter cuts of a site's stories are the opening's own,
RLVf:<user id>:<snapshot id>:<feed id>, deleted in the transaction that merges them.

Tiers. Each story's tier comes from the profile that ranks its site (apps/relevance/access.py relevance_profile_for):
the person's own for their own sites, the team's, on the team owner's account in the team's scope, for a team site
they see. Each profile's kept scores are read with one Redis round trip for all its sites
(apps/relevance/scorer.py score_list), at most SCORED_IN_REQUEST missing ones in all are scored in the request, the
newest first, and the rest are placed in Neutral for now (relevance_unranked). Presses go on top of every story.

The snapshot. The order of one opening of a list is kept for its session in a sorted set,
RLVs:<user id>:<snapshot id>, each story scored with its rank (rank_of): its tier first, then its date, then a part
of crc32 of its hash, so ranks sort tier by tier, newest first, and two stories never depend on Redis's own order.
Beside it RLVi:<user id>:<snapshot id> holds what the answer says about the whole list: the list it was made
for, its sites (every site of it the person read at the opening, or ALL_SITES for a list naming none) and its
dates, the count of unread stories in each tier, how many of the bottom tier's training hides, whether older
stories were left out, how many are unranked and how many the background ranking is placing, the date of the
newest story it holds, which arrivals raise and every page answers (relevance_newest), and a flag for each
story read at the opening or hidden by training, so a story taken off the snapshot takes its counts with it, and
for the relevance counters (apps/relevance/metrics.py) each story served to the person in the list (s<story hash>,
its tier) and each opened and read long (o<story hash>, l<story hash>). RLVn:<user id> lists the person's
snapshots, a sorted set scored by when each was opened, so deleting an account, a reset, a change to training and
the counters find them. All three live SNAPSHOT_SECONDS from their last use: each page read sets their lifetime
again. RLVn holds only live snapshots, SNAPSHOTS_KEPT at most: each opening drops from it the snapshots that have
ended, and deletes the oldest beyond SNAPSHOTS_KEPT, which then asks for a refresh like one that ended
(KEEP_SNAPSHOTS_SCRIPT), so what walks it walks a bounded set.

What the person may read. Every later page is checked against the sites of the list the person reads now, as
the story view resolved them for the request: a story of a site they no longer read (a team folder they no
longer see, a seat that ended, a site unfollowed or muted) is not served, and is taken off the snapshot with
its counts, as a story gone from the site's stories is. Such stories are left out before the page is cut, and
when too few others are left for the page, the request reads on in the snapshot, in at most FURTHER_READS more
round trips, so a page past a lost team folder still serves what follows it.

Paging by cursor. Each page answers relevance_cursor, the rank and hash of its last story, and the next page reads
the stories ranked below it, never by offset, so a story that arrives above the cursor neither shifts nor repeats
anything below it. Two stories with one rank are ordered by hash, as Redis orders them, and the cursor names both, so
a tie never skips or repeats a story. The open tiers (relevance_tiers) are walked in order and the others skipped, and
one collapsed tier can be paged on its own with the same snapshot. A snapshot that has expired, is unknown, or was
made for another list answers code -1 and asks for a refresh (relevance_reason), never reordering silently.

New arrivals. Stories asked for by hash with the snapshot (the new stories the reader is told of) come back with
their tier and rank, and those of the list's sites the person reads now, inside the list's dates, that the
snapshot doesn't hold yet join it at the top of their tier, above every story already there, which keep their
places. The tier counts count them. They are scored from the stories as stored, text included, whatever the
client asked to be sent, and checked, placed and counted in one script on the server, so a story two requests
bring at once joins once.

Nothing is hidden. A story training hides is kept, in the bottom tier when its own training hides it or wherever a
press put it, and still carries its training score for the row's colour. Stories read during the session stay
listed, as the date order's own page cache keeps them.

In the background. Stories the request couldn't rank (past SCORED_IN_REQUEST, waiting for their embedding, or scored
under an older revision of their profile) are ranked by a task (rank_list), at most one at a time for a list: its
lease, RLVg:<user id>:<list>, is taken by the opening that queues it and holds the list's newest snapshot, which is
told relevance:ranked:<snapshot id> over the person's own channel once the ranking is done, so the list can offer to
sort again. For a profile with interests, the opening also notes the list's sites as hot for it (RLVh,
apps/relevance/verdicts.py) in the snapshot's own round trip, and queues AI matching of the stories whose group an
answer can change, up to apps/relevance/matching.py MATCHED_PER_OPENING, the newest first (MatchRelevanceList), which
tells the snapshot the same way once anything was answered. A snapshot is never reordered under the reader. A
person's first opening in a day (RLVo:<user id>) queues
what relevance needs on their sites (apps/relevance/fetched.py start_relevance): their sites indexed for discovery,
which turns similarity on. The request itself only makes the profiles it ranks with and counts their accounts as
using relevance.

What a page costs, Redis round trips, Mongo and SQL, for a list of any size: the river's own preparing of each
site's stories (one pipeline per 50 sites), then one round trip merging the newest on the server; per profile
one SQL query for the team owner's account and its seat (none for the person's own), one find of the profile's
revision, one round trip of kept scores and one find of presses; when scores are missing, the scorer's own
reads for at most SCORED_IN_REQUEST stories, one story find and one Elasticsearch request at most; one round
trip writing the snapshot; one update a profile marking it used; a task queued when some stories wait for the
background or it is the day's first opening; then the page formatted as the river formats it. A later page
reads the snapshot in one round trip and formats the page, and scores nothing; it checks its stories against
the subscriptions the view read for the request anyway, reads on in at most FURTHER_READS more round trips
only when stories it read were of a site the person no longer reads and too few others were left, and takes
stories off in one more round trip only when some are gone or of a site the person no longer reads."""

import datetime
import hashlib
import re
import secrets
import time
import zlib
from collections import defaultdict, namedtuple

import redis
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User
from django.utils.translation import gettext

from apps.analyzer.models import apply_classifier_feeds
from apps.reader.models import UserSubscription
from apps.relevance import metrics, vectors
from apps.relevance.access import (
    RelevanceProfileKey,
    has_relevance,
    relevance_profile_for,
)
from apps.relevance.matching import MATCHED_PER_OPENING, match_later, unplaced
from apps.relevance.models import (
    RELEVANCE_ACCOUNTS_KEY,
    date_copy_key,
    opened_key,
    ranking_lease_key,
    relevance_redis,
    snapshot_info_key,
    snapshot_key,
    snapshots_key,
)
from apps.relevance.refresh import mark_profile_used
from apps.relevance.scorer import (
    NEUTRAL,
    NOT_RELEVANT,
    REASON_NOTHING,
    StoryScore,
    forget_scores,
    score_list,
)
from apps.relevance.verdicts import note_hot_sites
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts
from utils import log as logging
from utils.feed_functions import chunks
from utils.view_functions import is_true

RELEVANCE = "relevance"
NEWEST = "newest"
# order.py: the date orders a list is opened in otherwise, counted beside relevance's for accounts with it.
DATE_ORDERS = (NEWEST, "oldest")
# order.py: the tiers, top to bottom, the order a list walks them in.
TIERS = (2, 1, 0, -1, -2)
# order.py: the most stories one opening of a list ranks, the newest. Older ones are in Newest first.
CANDIDATES_CAP = 2000
# order.py: the most stories without a kept score that a request scores itself, in all its profiles. The scorer makes
# no model call, so these cost the training's finds and one embeddings request at most.
SCORED_IN_REQUEST = 300
# order.py: how long a snapshot lives from its last use.
SNAPSHOT_SECONDS = 60 * 60
# order.py: how many more round trips a later page reads the snapshot in, each below the last, when the
# stories it read were of sites the person no longer reads and too few others were left for the page
# (RelevanceList._read_snapshot).
FURTHER_READS = 4
# order.py: how long a list's background ranking holds its lease, longer than the task may run (RANKING_SECONDS) and
# wait for a worker, so two openings of a list queue one ranking.
RANKING_LEASE_SECONDS = 5 * 60
RANKING_SOFT_SECONDS = 60
RANKING_SECONDS = 90
# order.py: how many stories the background ranking scores at a time, one embeddings request each.
RANKING_BATCH = 500
# order.py: how long a person's first opening in a day marks the day, so what relevance needs on their sites is
# queued at most once a day, which also reaches sites they followed since.
OPENED_SECONDS = 24 * 60 * 60
# order.py: a rank is (tier + 2) * TIER_SPAN + story timestamp * TIE_SPAN + crc32(story hash) % TIE_SPAN. A
# timestamp is below 2**31, so the date part stays below TIER_SPAN, and the largest rank, about 4.2 * 10**14, is an
# integer a Redis score (a double) holds exactly.
TIER_SPAN = 10**14
TIE_SPAN = 10**4
SNAPSHOT_ID = re.compile(r"^[0-9a-f]{10}$")
# order.py: what a page reads of a snapshot's info, all but the list's sites and dates, which only arrivals
# need. newest is the Unix time of the newest story the snapshot holds, missing for a snapshot that holds
# none.
INFO_FIELDS = ("list", "older", "hidden", "unranked", "ranking", "newest") + tuple(
    "c%d" % tier for tier in TIERS
)
# order.py: what an arrival reads of a snapshot's info: the list's sites, and the first and the end of its
# dates as Unix times, each blank for none.
LIST_FIELDS = ("feeds", "since", "until")
# order.py: the list's sites as a snapshot's info keeps them for a list that named none, every site the person
# reads, which an arrival is checked against as the person reads them when it arrives.
ALL_SITES = "*"
# order.py: how many stories of one site the merge of a list's candidates reads at a time (NEWEST_SCRIPT), so
# an opening reads about this many stories a site, and more only of the sites whose stories are the newest.
CANDIDATES_CHUNK = 20
# order.py: the newest stories of a list, merged on the server over each site's key as
# UserSubscription.story_hashes prepares it (list_candidates), run read-only (EVAL_RO), so it writes nothing.
# KEYS are the sites' keys, ARGV[1] the newest date to read, ARGV[2] how many stories of a site to read at a
# time and ARGV[3] how many to answer. Each site's newest stories are read a chunk at a time into a heap
# ordered by date, the newest first, and by story hash, the greatest first, for stories of one date, as Redis
# orders one site's; a site is read again only when the merge has taken every story read of it so far. A
# site's first read is by date, from ARGV[1] down; each later one is by rank, from where the last stopped,
# counted from the rank of the first story the first read found (ZREVRANK, once a site), so no read walks
# again what the merge already took. Ranks keep the order the dates give, stories of one date by story hash,
# the greatest first, and the range has no lower bound to stop at. Returns [story hash, date, ...], the newest
# first.
NEWEST_SCRIPT = """
local latest, chunk, wanted = ARGV[1], tonumber(ARGV[2]), tonumber(ARGV[3])
local rows, at, read, done, heap, top = {}, {}, {}, {}, {}, {}
local function before(a, b)
  if a[1] ~= b[1] then
    return a[1] > b[1]
  end
  return a[2] > b[2]
end
local function push(item)
  heap[#heap + 1] = item
  local child = #heap
  while child > 1 do
    local parent = math.floor(child / 2)
    if not before(heap[child], heap[parent]) then
      break
    end
    heap[child], heap[parent] = heap[parent], heap[child]
    child = parent
  end
end
local function pop()
  local top = heap[1]
  local last = table.remove(heap)
  if #heap > 0 then
    heap[1] = last
    local parent = 1
    while true do
      local first, left, right = parent, 2 * parent, 2 * parent + 1
      if left <= #heap and before(heap[left], heap[first]) then
        first = left
      end
      if right <= #heap and before(heap[right], heap[first]) then
        first = right
      end
      if first == parent then
        break
      end
      heap[parent], heap[first] = heap[first], heap[parent]
      parent = first
    end
  end
  return top
end
local function take_next(site)
  if at[site] > #rows[site] and not done[site] then
    if read[site] == 0 then
      rows[site] = redis.call('ZREVRANGEBYSCORE', KEYS[site], latest, '-inf', 'WITHSCORES', 'LIMIT', 0, chunk)
    else
      top[site] = top[site] or redis.call('ZREVRANK', KEYS[site], rows[site][1])
      local first = top[site] + read[site]
      rows[site] = redis.call('ZREVRANGE', KEYS[site], first, first + chunk - 1, 'WITHSCORES')
    end
    at[site] = 1
    read[site] = read[site] + chunk
    done[site] = #rows[site] < 2 * chunk
  end
  if at[site] <= #rows[site] then
    local story_hash, date = rows[site][at[site]], rows[site][at[site] + 1]
    at[site] = at[site] + 2
    push({tonumber(date), story_hash, site, date})
  end
end
for site = 1, #KEYS do
  rows[site], at[site], read[site], done[site] = {}, 1, 0, false
  take_next(site)
end
local newest = {}
while #newest < 2 * wanted and #heap > 0 do
  local item = pop()
  newest[#newest + 1] = item[2]
  newest[#newest + 1] = item[4]
  take_next(item[3])
end
return newest
"""
# order.py: a story's flag in its snapshot's info, field the story hash, for a story not counted as a plain
# unread one: read when the list opened, so in no tier's count, or unread and hidden by training, so in the
# hidden count too. A story without a flag is in its tier's count only. Every other field of the info is named
# without a colon.
FLAG_READ = "r"
FLAG_HIDDEN = "h"
# order.py: the most snapshots of lists in relevance order one person keeps at once, the newest opened: at an
# opening of one more, the oldest beyond it is deleted and its list asks for a refresh at its next page.
SNAPSHOTS_KEPT = 50
# order.py: add a person's new snapshot to their sorted set of snapshots (KEYS[1], snapshots_key), scored ARGV[3], when
# it was opened, and keep in the set only snapshots that live, at most ARGV[4], the newest: a member whose info
# (RLVi:<ARGV[1], user id>:<snapshot>, snapshot_info_key) has ended is dropped, and one beyond ARGV[4] is dropped with
# its order and info deleted. ARGV[2] is the new snapshot, whose info the same transaction has just written. A set of
# an earlier release, a plain set, is replaced. Returns how many it keeps. The set holds at most ARGV[4] + 1 members
# as it runs, since every opening keeps it so.
KEEP_SNAPSHOTS_SCRIPT = """
if redis.call('TYPE', KEYS[1]).ok == 'set' then
  redis.call('DEL', KEYS[1])
end
redis.call('ZADD', KEYS[1], ARGV[3], ARGV[2])
local kept = 0
for _, snapshot in ipairs(redis.call('ZREVRANGE', KEYS[1], 0, -1)) do
  local info = 'RLVi:' .. ARGV[1] .. ':' .. snapshot
  if snapshot ~= ARGV[2] and redis.call('EXISTS', info) == 0 then
    redis.call('ZREM', KEYS[1], snapshot)
  elseif kept >= tonumber(ARGV[4]) then
    redis.call('DEL', 'RLVs:' .. ARGV[1] .. ':' .. snapshot, info)
    redis.call('ZREM', KEYS[1], snapshot)
  else
    kept = kept + 1
  end
end
return kept
"""
# order.py: one atomic change to a snapshot (RelevanceList._change). KEYS[1] is the snapshot, KEYS[2] its info
# and KEYS[3] the person's set of snapshots. ARGV[1] is their lifetime, ARGV[2] TIER_SPAN, ARGV[3] how many
# stories to take off, then those story hashes, then five values for each arrival, the lowest first: its story
# hash, its tier, the rank its date gives it, "1" when training hides it or "0", and its date as a Unix time.
# Nothing is written when the info is gone, and nil returned. A story taken off that is still there lowers its
# tier's count unless it is flagged read, and the hidden count when it is flagged hidden, so a story is taken
# off and uncounted once however many requests take it off. An arrival the snapshot holds keeps its rank, and
# any other joins at the top of its tier, above every story there, counted there, in the hidden count and
# flagged when training hides it, and raises the info's newest when it is newer, so a story arrives and is
# counted once however many requests bring it, and two arrivals at once leave the later date. Returns the
# arrivals' ranks, in the order given.
SNAPSHOT_SCRIPT = """
if redis.call('EXISTS', KEYS[2]) == 0 then
  return nil
end
local span = tonumber(ARGV[2])
local arrivals = 4 + tonumber(ARGV[3])
for place = 4, arrivals - 1 do
  local story_hash = ARGV[place]
  local rank = redis.call('ZSCORE', KEYS[1], story_hash)
  if rank then
    redis.call('ZREM', KEYS[1], story_hash)
    local flag = redis.call('HGET', KEYS[2], story_hash)
    if flag ~= 'r' then
      redis.call('HINCRBY', KEYS[2], 'c' .. (math.floor(tonumber(rank) / span) - 2), -1)
    end
    if flag == 'h' then
      redis.call('HINCRBY', KEYS[2], 'hidden', -1)
    end
    redis.call('HDEL', KEYS[2], story_hash)
  end
end
local ranks = {}
for place = arrivals, #ARGV, 5 do
  local story_hash, tier = ARGV[place], tonumber(ARGV[place + 1])
  local rank = redis.call('ZSCORE', KEYS[1], story_hash)
  if rank then
    rank = tonumber(rank)
  else
    local bottom = (tier + 2) * span
    local top = redis.call(
      'ZREVRANGEBYSCORE', KEYS[1], '(' .. string.format('%.0f', bottom + span), string.format('%.0f', bottom),
      'WITHSCORES', 'LIMIT', 0, 1
    )
    rank = tonumber(ARGV[place + 2])
    if top[2] and tonumber(top[2]) + 1 > rank then
      rank = tonumber(top[2]) + 1
    end
    redis.call('ZADD', KEYS[1], string.format('%.0f', rank), story_hash)
    redis.call('HINCRBY', KEYS[2], 'c' .. ARGV[place + 1], 1)
    if ARGV[place + 3] == '1' then
      redis.call('HINCRBY', KEYS[2], 'hidden', 1)
      redis.call('HSET', KEYS[2], story_hash, 'h')
    end
    local newest = tonumber(redis.call('HGET', KEYS[2], 'newest') or '')
    if not newest or tonumber(ARGV[place + 4]) > newest then
      redis.call('HSET', KEYS[2], 'newest', ARGV[place + 4])
    end
  end
  ranks[#ranks + 1] = rank
end
for key = 1, 3 do
  redis.call('EXPIRE', KEYS[key], ARGV[1])
end
return ranks
"""

REASON_EXPIRED = "snapshot_expired"
REASON_CURSOR = "invalid_cursor"

# order.py: a story no profile answered for, placed in Neutral.
UNRANKED = StoryScore(
    tier=NEUTRAL, score=0.0, reasons=(REASON_NOTHING,), revision=0, stale=False, cached=False, pending=True
)

# order.py: where the next page starts, the rank and hash of the last story of a page.
Cursor = namedtuple("Cursor", ["rank", "story_hash"])


def rank_of(tier, timestamp, story_hash):
    """A story's place in a snapshot: higher is earlier."""
    return (
        (tier + 2) * TIER_SPAN + int(timestamp) * TIE_SPAN + zlib.crc32(story_hash.encode("utf-8")) % TIE_SPAN
    )


def tier_of(rank):
    return int(rank // TIER_SPAN) - 2


def relevance_list(user, order, params, feed_ids, kind, ignored=False, by_hash=False, measuring=False):
    """What a story list asks of the relevance order (RelevanceList), from its order and request parameters. kind and
    feed_ids name the list, so a snapshot is never paged for another. ignored is true for a list relevance leaves in
    its own order: a search, saved stories, a classifier filter view, a site the person doesn't follow. by_hash is true
    for stories asked for by hash, which are new arrivals when they name a snapshot and otherwise are served as
    asked. measuring makes the snapshot and writes nothing else (apps/relevance/management/commands/
    relevance_measure.py)."""
    return RelevanceList(user, order, params, feed_ids, kind, ignored, by_hash, measuring)


class RelevanceList:
    """One story request's part in the relevance order. order is the order to serve: relevance when served, newest
    for one that asked for relevance and isn't served it, and otherwise the order asked for. A request that didn't ask
    for relevance reads nothing here and its answer gains nothing."""

    def __init__(self, user, order, params, feed_ids, kind, ignored, by_hash=False, measuring=False):
        self.user = user
        self.asked = order == RELEVANCE
        self.snapshot = (params.get("relevance_snapshot") or "").strip() or None if self.asked else None
        self.arrivals = by_hash and self.snapshot is not None
        self.served = self.asked and not ignored and (self.arrivals or not by_hash) and has_relevance(user)
        self.order = RELEVANCE if self.served else NEWEST if self.asked else order
        self.measuring = measuring
        self.refusal = None
        self.page_entries = []
        self.next_cursor = None
        self.info = {}
        self.scores = {}
        if not self.served:
            if order in DATE_ORDERS and not (ignored or by_hash or measuring) and first_page(params):
                # order.py: a list opened in date order by an account that could have it in relevance order, beside
                # those opened in relevance order (_make_snapshot), from the profile the request has already read.
                if has_relevance(user):
                    metrics.count_list_opened(metrics.ORDER_DATE)
            return
        self.cursor_text = (params.get("relevance_cursor") or "").strip() or None
        self.tiers = open_tiers(params)
        self.feed_ids = sorted({int(feed_id) for feed_id in feed_ids or []})
        self.signature = list_signature(kind, self.feed_ids, params)
        # order.py: a list that names no sites, All Site Stories asked without feed ids, is every site the
        # person reads, whichever they are when a story arrives. The infrequent list chooses among them, so
        # its sites are named at its opening.
        self.every_site = not self.feed_ids and not is_true(params.get("infrequent"))
        # order.py: the stories a later page read from the snapshot on sites the person no longer reads.
        self.unreadable = []

    def page(
        self,
        usersubs,
        feed_ids,
        read_filter,
        date_filter_start,
        date_filter_end,
        limit,
        accounts,
        source,
        read_states=True,
        readable=None,
    ):
        """(story hashes, unread story hashes, MStories, has_more) of this page in relevance order, as the river's own
        reading answers them: the stories in rank order, the unread ones among them, which are all of them for an
        unread list, as its date order's are. On the first page, with no snapshot named, the list is ranked and its
        snapshot made; on any other the snapshot is read. usersubs, feed_ids, read_filter and the date filters are the
        list's as the view resolved them, source the view's metrics source. read_states false leaves the unread
        stories to the view, which finds them its own way, and answers None for them. readable are the feed
        ids of every site of the list the person reads now, those with nothing unread too, as the view
        resolved them for this request, or feed_ids when the view gives none: the opening keeps them as the
        list's sites, and a later page serves no story of any other site and takes it off the snapshot."""
        readable = set(feed_ids if readable is None else readable)
        if self.snapshot is None:
            entries = self._make_snapshot(
                usersubs,
                feed_ids,
                readable,
                read_filter,
                date_filter_start,
                date_filter_end,
                accounts,
                source,
            )
            page_entries, has_more = cut_page(entries, self.tiers, None, limit)
            follows = page_entries[-1] if has_more else None
        else:
            page_entries, follows = self._read_snapshot(limit, readable)
            if self.refusal:
                return [], [], [], False
            has_more = follows is not None
        self.next_cursor = "%d:%s" % (follows[1], follows[0]) if has_more else None
        self.page_entries = page_entries
        story_hashes = [story_hash for story_hash, _ in page_entries]
        mstories = self._page_stories(story_hashes, accounts)
        if self.refusal:
            return [], [], [], False
        if not read_states:
            unread_story_hashes = None
        elif read_filter == "unread":
            unread_story_hashes = story_hashes
        else:
            unread_story_hashes = UserSubscription.unread_story_hashes_for_story_hashes(
                self.user.pk,
                story_hashes,
                usersubs=usersubs,
                cutoff_date=self.user.profile.unread_cutoff,
                accounts=accounts,
            )
        return story_hashes, unread_story_hashes, mstories, has_more

    def arrive(self, stories, usersubs):
        """Place new arrivals, stories (as the view formats and scores them) asked for by hash with the
        snapshot, while they still hold their text, which the scorer's text training reads whatever the client
        asked to be sent. usersubs are the view's subscriptions to their sites, those the person reads now.
        Nothing for any other request."""
        if self.served and self.arrivals:
            self._arrive(stories, {sub.feed_id for sub in usersubs})

    def shown_marks(self, stories):
        """For a page of this list served the person, a function for apps/relevance/feedback.py
        attach_relevance_votes to add to the round trip it makes anyway: it marks each story of the page, as the
        view formatted them, served to the person in this list in its tier (apps/relevance/metrics.py ask_shown), and
        answers a function that counts those served for the first time. None for any other answer: a list not
        served in relevance order, a refusal, the measuring command, or new arrivals, which _arrive marks itself.
        """
        if not self.served or self.refusal or self.measuring or self.arrivals:
            return None
        ranks = dict(self.page_entries)
        shown = [
            (story["story_hash"], tier_of(ranks[story["story_hash"]]))
            for story in stories
            if story.get("story_hash") in ranks
        ]
        if not shown:
            return None
        info_key = snapshot_info_key(self.user.pk, self.snapshot)

        def marking(pipeline):
            place = metrics.ask_shown(pipeline, info_key, shown)
            return lambda results: metrics.count_shown(results[place])

        return marking

    def respond(self, data):
        """Say in a story list's answer which order it was served in, and for relevance where each story of the page
        sits and what the whole list holds, new arrivals placed (arrive) included."""
        if not self.asked:
            return
        data["order"] = self.order
        if not self.served:
            return
        if self.refusal:
            data.update(
                code=-1,
                message=gettext("Refresh to see the latest order."),
                relevance_reason=self.refusal,
            )
            # order.py: new arrivals are still answered, without a place, for the reader to see after refreshing.
            if not self.arrivals:
                data.update(stories=[], has_more=False)
            return
        ranks = dict(self.page_entries)
        for story in data["stories"]:
            rank = ranks.get(story["story_hash"])
            if rank is not None:
                story["relevance_tier"] = tier_of(rank)
                story["relevance_rank"] = rank
        data.update(
            relevance_snapshot=self.snapshot,
            relevance_counts={str(tier): int(self.info.get("c%d" % tier) or 0) for tier in TIERS},
            relevance_hidden=int(self.info.get("hidden") or 0),
            relevance_older=self.info.get("older") == "1",
            relevance_unranked=int(self.info.get("unranked") or 0),
            relevance_ranking=int(self.info.get("ranking") or 0),
        )
        # order.py: a snapshot ranked before it kept its newest date, or holding no story, answers none.
        if self.info.get("newest"):
            data["relevance_newest"] = int(self.info["newest"])
        if not self.arrivals:
            data["relevance_cursor"] = self.next_cursor

    def _make_snapshot(
        self, usersubs, feed_ids, readable, read_filter, date_filter_start, date_filter_end, accounts, source
    ):
        """Rank the list's candidates and keep their order as a new snapshot, returning its entries, [(story hash,
        rank)], first to last. The stories it couldn't rank are queued for the background ranking, and a person's
        first opening of the day queues what relevance needs on their sites. The info keeps the list's sites,
        readable (or ALL_SITES for a list naming none), and its dates, which an arrival must be of to join,
        and flags each story its tier's count leaves out or the hidden count holds, so taking it off counts
        right."""
        self.snapshot = secrets.token_hex(5)
        listed = set(feed_ids)
        usersubs = [sub for sub in usersubs if sub.feed_id in listed]
        candidates, older = list_candidates(
            self.user,
            usersubs,
            read_filter,
            date_filter_start,
            date_filter_end,
            accounts,
            source,
            self.snapshot,
        )
        if read_filter == "unread":
            unread = {story_hash for story_hash, _ in candidates}
        else:
            unread = set(
                UserSubscription.unread_story_hashes_for_story_hashes(
                    self.user.pk,
                    [story_hash for story_hash, _ in candidates],
                    usersubs=usersubs,
                    cutoff_date=self.user.profile.unread_cutoff,
                    accounts=accounts,
                )
            )
        learned = {}
        scores, unranked, profiles = rank_candidates(
            self.user, candidates, keep=not self.measuring, learned=learned
        )
        self.scores = scores
        timestamps = dict(candidates)
        entries = sorted(
            (
                (story_hash, rank_of(scores[story_hash].tier, timestamps[story_hash], story_hash))
                for story_hash in scores
            ),
            key=lambda entry: (entry[1], entry[0]),
            reverse=True,
        )
        ranked_by = sorted({profiles[story_hash] for story_hash in scores if story_hash in profiles})
        waiting = defaultdict(list)
        for story_hash, _ in candidates:
            entry = scores.get(story_hash)
            if entry and story_hash in profiles and (entry.pending or entry.stale):
                waiting[profiles[story_hash]].append(story_hash)

        counts = defaultdict(int)
        for story_hash, entry in scores.items():
            if story_hash in unread:
                counts[entry.tier] += 1
        hidden = stories_hidden_by_training(
            {story_hash: entry for story_hash, entry in scores.items() if story_hash in unread},
            usersubs,
            accounts,
        )
        flags = {story_hash: FLAG_READ for story_hash in scores if story_hash not in unread}
        flags.update((story_hash, FLAG_HIDDEN) for story_hash in hidden)
        self.info = {
            "list": self.signature,
            "feeds": (
                ALL_SITES if self.every_site else ",".join(str(feed_id) for feed_id in sorted(readable))
            ),
            "since": unix_time(date_filter_start),
            "until": unix_time(date_filter_end),
            "older": "1" if older else "0",
            "hidden": str(len(hidden)),
            "unranked": str(len(unranked)),
            "ranking": str(
                sum(len(story_hashes) for story_hashes in waiting.values()) if not self.measuring else 0
            ),
        }
        self.info.update(("c%d" % tier, str(counts[tier])) for tier in TIERS)
        if scores:
            # order.py: the date of the newest story the snapshot holds, wherever it ranks, which arrivals
            # raise (SNAPSHOT_SCRIPT) and every page answers (relevance_newest).
            self.info["newest"] = str(max(timestamps[story_hash] for story_hash in scores))

        now = time.time()
        pipeline = relevance_redis().pipeline(transaction=True)
        key = snapshot_key(self.user.pk, self.snapshot)
        if entries:
            pipeline.zadd(key, {story_hash: rank for story_hash, rank in entries})
            pipeline.expire(key, SNAPSHOT_SECONDS)
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        pipeline.hset(info_key, mapping={**self.info, **flags})
        pipeline.expire(info_key, SNAPSHOT_SECONDS)
        pipeline.eval(
            KEEP_SNAPSHOTS_SCRIPT,
            1,
            snapshots_key(self.user.pk),
            self.user.pk,
            self.snapshot,
            now,
            SNAPSHOTS_KEPT,
        )
        pipeline.expire(snapshots_key(self.user.pk), SNAPSHOT_SECONDS)
        if self.measuring:
            pipeline.execute()
            return entries
        first_opening = ranking_lease = None
        if ranked_by:
            # order.py: an opening counts each ranking profile's account as using relevance now, so the sites it ranks
            # keep being scored as they are fetched (apps/relevance/fetched.py).
            pipeline.zadd(RELEVANCE_ACCOUNTS_KEY, {profile_key.account_id: now for profile_key in ranked_by})
            first_opening = len(pipeline)
            pipeline.set(opened_key(self.user.pk), "1", nx=True, ex=OPENED_SECONDS)
        if waiting:
            # order.py: the list's ranking lease, taken only when no ranking of the list is under way, and then holding
            # this snapshot either way, which is the one to tell when the ranking under way is done.
            lease = ranking_lease_key(self.user.pk, self.signature)
            ranking_lease = len(pipeline)
            pipeline.set(lease, self.snapshot, nx=True, ex=RANKING_LEASE_SECONDS)
            pipeline.set(lease, self.snapshot, xx=True, keepttl=True)
        interested = {key: profile for key, profile in learned.items() if profile.interests}
        if interested:
            # order.py: the list's sites, hot now for each profile with interests that ranks them, so AI matching asks
            # about their stories (apps/relevance/verdicts.py), noted in the snapshot's own round trip.
            hot = defaultdict(set)
            for feed_id in readable:
                ranking = relevance_profile_for(self.user, feed_id)
                if ranking in interested:
                    hot[ranking].add(feed_id)
            for profile_key, feed_ids in sorted(hot.items()):
                note_hot_sites(pipeline, interested[profile_key].profile_id, feed_ids, now)
        results = pipeline.execute()
        metrics.count_list_opened(metrics.ORDER_RELEVANCE)
        for profile_key in ranked_by:
            mark_profile_used(profile_key)
        if first_opening is not None and results[first_opening]:
            start_relevance_later(self.user, ranked_by[0])
        if ranking_lease is not None and results[ranking_lease]:
            rank_later(self.user, self.signature, self.snapshot, waiting)
        if interested:
            asking = set(unplaced(scores))
            to_match = defaultdict(list)
            for story_hash, _ in candidates:
                if story_hash in asking and profiles.get(story_hash) in interested:
                    to_match[profiles[story_hash]].append(story_hash)
                    if sum(len(story_hashes) for story_hashes in to_match.values()) >= MATCHED_PER_OPENING:
                        break
            if to_match:
                match_later(self.user, self.snapshot, to_match)
        return entries

    def _read_snapshot(self, limit, readable):
        """(page entries, the entry the next page follows, or None at the end of the list) read from the named
        snapshot after the cursor, or ([], None) with refusal set when it can't be read for this list. A story
        of a site not in readable, one the person no longer reads, is left out before the page is cut, and
        noted in unreadable, which _page_stories takes off the snapshot. When too few others are left for the
        page while the snapshot holds more, it reads on below what it has read, in at most FURTHER_READS more
        round trips, and a page still short then follows the last story it read."""
        if not SNAPSHOT_ID.match(self.snapshot):
            self.refusal = REASON_EXPIRED
            return [], None
        cursor = None
        if self.cursor_text:
            cursor = parse_cursor(self.cursor_text)
            if cursor is None:
                self.refusal = REASON_CURSOR
                return [], None
        key = snapshot_key(self.user.pk, self.snapshot)
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        page_entries = []
        unreadable = set()
        for further in range(FURTHER_READS + 1):
            pipeline = relevance_redis().pipeline(transaction=False)
            if not further:
                pipeline.hmget(info_key, INFO_FIELDS)
            reads, limited = [], []
            for tier in self.tiers:
                bottom = (tier + 2) * TIER_SPAN
                top = "(%d" % ((tier + 3) * TIER_SPAN)
                if cursor and tier > tier_of(cursor.rank):
                    continue
                if cursor and tier == tier_of(cursor.rank):
                    # order.py: every story sharing the cursor's rank, of which those ordered after it come
                    # next.
                    reads.append(len(pipeline))
                    pipeline.zrevrangebyscore(key, cursor.rank, cursor.rank, withscores=True)
                    top = "(%d" % cursor.rank
                reads.append(len(pipeline))
                limited.append(len(pipeline))
                pipeline.zrevrangebyscore(key, top, bottom, start=0, num=limit + 1, withscores=True)
            if not further:
                for kept in (key, info_key, snapshots_key(self.user.pk)):
                    pipeline.expire(kept, SNAPSHOT_SECONDS)
            results = pipeline.execute()
            if not further:
                self.info = dict(zip(INFO_FIELDS, results[0]))
                if self.info.get("list") != self.signature:
                    self.refusal = REASON_EXPIRED
                    return [], None
            entries = {(story_hash, int(rank)) for index in reads for story_hash, rank in results[index]}
            # order.py: a site the person lost since the opening, a team folder they no longer see, a seat
            # that ended, a site unfollowed or muted, serves nothing from the snapshot.
            unreadable.update(
                story_hash for story_hash, _ in entries if feed_id_of(story_hash) not in readable
            )
            # order.py: a tier read to its limit may hold more below its last story, which then comes before
            # every story read of a lower tier, so only the stories down to it are known to come next.
            full = [results[index][-1] for index in limited if len(results[index]) == limit + 1]
            last_read = (full[0][0], int(full[0][1])) if full else None
            following, _ = cut_page(
                sorted(entries, key=lambda entry: (entry[1], entry[0]), reverse=True),
                self.tiers,
                cursor,
                len(entries),
            )
            page_entries.extend(
                entry
                for entry in following
                if feed_id_of(entry[0]) in readable
                and (last_read is None or (entry[1], entry[0]) >= (last_read[1], last_read[0]))
            )
            if len(page_entries) > limit or last_read is None:
                break
            cursor = Cursor(last_read[1], last_read[0])
        self.unreadable = sorted(unreadable)
        if len(page_entries) > limit:
            return page_entries[:limit], page_entries[limit - 1]
        return page_entries, last_read

    def _arrive(self, stories, readable):
        """Place new arrivals, stories (as the view formats them, with their text) asked for by hash with the
        snapshot: each one the snapshot holds keeps its rank, and each other one joins at the top of its tier,
        the newest highest, counted in its tier's count and, when training hides it in the bottom tier, in the
        hidden count, when it is of the list: on a site of the list's (ALL_SITES: any but a daily briefing,
        which no list names) that the person reads now (readable), and inside the list's dates. A story the
        snapshot holds of a site the person no longer reads gets no place and is taken off it. One round trip
        reads the snapshot, and one script checks, places and counts every story at once on the server
        (_change), so a story two requests bring at once is counted once and both give it the same place."""
        if not SNAPSHOT_ID.match(self.snapshot):
            self.refusal = REASON_EXPIRED
            return
        key = snapshot_key(self.user.pk, self.snapshot)
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        stories = list({story["story_hash"]: story for story in stories}.values())
        story_hashes = [story["story_hash"] for story in stories]
        pipeline = relevance_redis().pipeline(transaction=False)
        pipeline.hmget(info_key, LIST_FIELDS)
        if story_hashes:
            pipeline.zmscore(key, story_hashes)
        results = pipeline.execute()
        listed_sites, since, until = results[0]
        if listed_sites is None:
            self.refusal = REASON_EXPIRED
            return
        held = dict(zip(story_hashes, results[1])) if story_hashes else {}
        listed = (
            None
            if listed_sites == ALL_SITES
            else {int(feed_id) for feed_id in listed_sites.split(",") if feed_id}
        )
        lost = [
            story_hash
            for story_hash, rank in held.items()
            if rank is not None and feed_id_of(story_hash) not in readable
        ]

        def of_the_list(story):
            timestamp = int(story["story_timestamp"])
            return (
                story["story_feed_id"] in readable
                and (listed is None or story["story_feed_id"] in listed)
                and (not since or timestamp >= int(since))
                and (not until or timestamp < int(until))
            )

        arriving = [
            story for story in stories if held.get(story["story_hash"]) is None and of_the_list(story)
        ]
        if listed is None and arriving:
            sites = sorted({story["story_feed_id"] for story in arriving})
            briefings = set(sites) - set(Feed.exclude_briefing_feeds(sites))
            arriving = [story for story in arriving if story["story_feed_id"] not in briefings]
        by_hash = {story["story_hash"]: story for story in arriving}
        scores, _, _ = rank_candidates(
            self.user,
            [(story["story_hash"], story["story_timestamp"]) for story in arriving],
            load=lambda asked: [by_hash[story_hash] for story_hash in asked if story_hash in by_hash],
        )
        joining = sorted(
            (
                (
                    story["story_hash"],
                    scores[story["story_hash"]].tier,
                    rank_of(scores[story["story_hash"]].tier, story["story_timestamp"], story["story_hash"]),
                    scores[story["story_hash"]].tier == NOT_RELEVANT and story.get("score", 0) < 0,
                    int(story["story_timestamp"]),
                )
                for story in arriving
            ),
            key=lambda arrival: (arrival[2], arrival[0]),
        )
        # order.py: the stories this answer serves the person with their places, for the counters: those held and of a
        # site the person reads, and the arrivals that join.
        shown = [
            (story_hash, tier_of(rank))
            for story_hash, rank in held.items()
            if rank is not None and story_hash not in lost
        ] + [(arrival[0], arrival[1]) for arrival in joining]
        ranks = self._change(lost, joining, shown)
        if ranks is None:
            return
        placed = {
            story_hash: int(rank)
            for story_hash, rank in held.items()
            if rank is not None and story_hash not in lost
        }
        placed.update((arrival[0], rank) for arrival, rank in zip(joining, ranks))
        self.page_entries = sorted(placed.items(), key=lambda entry: (entry[1], entry[0]), reverse=True)

    def _page_stories(self, story_hashes, accounts):
        """The page's MStories in rank order. A story gone from the site's stories is left out, and taken off the
        snapshot and the river's caches, as the river does with one it meets (apps/reader/views.py
        prune_missing_river_story_hashes), and so is every story read of a site the person no longer reads
        (_read_snapshot), from the snapshot only. Each leaves its tier's count and the hidden count as it
        leaves the snapshot (_change)."""
        found = (
            {story.story_hash: story for story in MStory.objects(story_hash__in=story_hashes)}
            if story_hashes
            else {}
        )
        missing = [story_hash for story_hash in story_hashes if story_hash not in found]
        taken_off = missing + self.unreadable
        if taken_off:
            self._change(sorted(set(taken_off)), [])
        if missing:
            # order.py: the river's own pruning, from a module of views, so imported only when it is needed.
            from apps.reader.views import prune_missing_river_story_hashes

            prune_missing_river_story_hashes(self.user.pk, missing, accounts=accounts)
        return [found[story_hash] for story_hash in story_hashes if story_hash in found]

    def _change(self, taken_off, arrivals, shown=()):
        """Take these story hashes off the snapshot and place these arrivals, [(story hash, tier, the rank its
        date gives it, whether training hides it, its date)] lowest first, in one atomic step on the server
        (SNAPSHOT_SCRIPT), then read the info the answer gives, in the same transaction, with the stories shown,
        [(story hash, tier)], marked served for the counters (apps/relevance/metrics.py ask_shown). Returns the
        arrivals' ranks, or None with refusal set when the snapshot has expired meanwhile."""
        args = [SNAPSHOT_SECONDS, TIER_SPAN, len(taken_off), *taken_off]
        for story_hash, tier, rank, hidden, timestamp in arrivals:
            args.extend([story_hash, tier, rank, 1 if hidden else 0, timestamp])
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        pipeline = relevance_redis().pipeline(transaction=True)
        pipeline.eval(
            SNAPSHOT_SCRIPT,
            3,
            snapshot_key(self.user.pk, self.snapshot),
            info_key,
            snapshots_key(self.user.pk),
            *args,
        )
        pipeline.hmget(info_key, INFO_FIELDS)
        marked = metrics.ask_shown(pipeline, info_key, shown) if shown and not self.measuring else None
        results = pipeline.execute()
        ranks, info = results[0], results[1]
        if marked is not None:
            metrics.count_shown(results[marked])
        if ranks is None:
            self.refusal = REASON_EXPIRED
            return None
        self.info = dict(zip(INFO_FIELDS, info))
        return [int(rank) for rank in ranks]


def first_page(params):
    """Whether a story request asks for a list's first page: no page named, or page 1."""
    try:
        return int(params.get("page") or 1) <= 1
    except (TypeError, ValueError):
        return False


def open_tiers(params):
    """The tiers a request walks, top to bottom: those named in relevance_tiers (commas, or the parameter repeated),
    or all five when it names none."""
    named = params.getlist("relevance_tiers") or params.getlist("relevance_tiers[]")
    values = [value.strip() for text in named for value in str(text).split(",") if value.strip()]
    if not values:
        return TIERS
    wanted = {int(value) for value in values if re.fullmatch(r"-?\d", value)}
    return tuple(tier for tier in TIERS if tier in wanted)


def list_signature(kind, feed_ids, params):
    """A digest naming one list as its requests ask for it, the same on every page of it."""
    named = "|".join(
        [kind, ",".join(str(feed_id) for feed_id in sorted(set(feed_ids or [])))]
        + [str(params.get(name) or "") for name in ("read_filter", "date_filter_start", "date_filter_end")]
        + [str(params.get("infrequent") or "")]
    )
    return hashlib.sha1(named.encode("utf-8")).hexdigest()[:16]


def parse_cursor(text):
    """The Cursor a client sent back, or None for one this module never made."""
    rank, _, story_hash = text.partition(":")
    if not rank.isdigit() or not MStory.RE_STORY_HASH.match(story_hash) or tier_of(int(rank)) not in TIERS:
        return None
    return Cursor(int(rank), story_hash)


def cut_page(entries, tiers, cursor, limit):
    """(page, has_more): the first limit of entries, [(story hash, rank)] ordered first to last, in the open tiers
    and after the cursor, and whether any open one comes after them."""
    open_tiers_set = set(tiers)
    following = [
        (story_hash, rank)
        for story_hash, rank in entries
        if tier_of(rank) in open_tiers_set
        and (cursor is None or rank < cursor.rank or (rank == cursor.rank and story_hash < cursor.story_hash))
    ]
    return following[:limit], len(following) > limit


def list_candidates(
    user, usersubs, read_filter, date_filter_start, date_filter_end, accounts, source, snapshot
):
    """([(story hash, timestamp)], older): the list's newest CANDIDATES_CAP unread stories, or all stories by the
    read filter, with the date filters applied, newest first, and whether older ones were left out. Each
    site's key is prepared as the river prepares it to read it (UserSubscription.story_hashes with
    prepared_keys: its unread cache with manual unreads, the copy a date filter cuts, or the site's own
    stories, read with the state of the account that holds the site), and one read-only script (NEWEST_SCRIPT)
    merges them newest first on the server, reading CANDIDATES_CHUNK stories of a site at a time, and answers
    the newest CANDIDATES_CAP and one more with their dates. Nothing is merged or stored whole: the server
    reads about CANDIDATES_CHUNK stories a site and the cap, and the request gets the cap and one more.
    Stories of one date are ordered by story hash, the greatest first, every time. The copies a date filter
    cuts are this opening's own, named by its snapshot (date_copy_key), so another opening by the person, with
    other dates, never replaces one between its making and its reading, and they are deleted in the
    transaction that reads them."""
    if not usersubs:
        return [], False
    prepared = []
    copies = []

    def copy_key(feed_id):
        copies.append(date_copy_key(user.pk, snapshot, feed_id))
        return copies[-1]

    UserSubscription.story_hashes(
        user.pk,
        feed_ids=[sub.feed_id for sub in usersubs],
        usersubs=usersubs,
        read_filter=read_filter,
        order=NEWEST,
        cutoff_date=user.profile.unread_cutoff,
        date_filter_start=date_filter_start,
        date_filter_end=date_filter_end,
        metrics_source=source,
        accounts=accounts,
        hidden_unread=True,
        prepared_keys=prepared,
        date_copy_key=copy_key,
    )
    if not prepared:
        return [], False
    # order.py: the newest date story_hashes reads a site up to, a day ahead of now without a date filter, and
    # any with one, whose dates have cut each site's stories already.
    latest = "+inf" if date_filter_start or date_filter_end else int(time.time() + 24 * 60 * 60)
    newest_read = (
        "EVAL_RO",
        NEWEST_SCRIPT,
        len(prepared),
        *prepared,
        latest,
        CANDIDATES_CHUNK,
        CANDIDATES_CAP + 1,
    )
    if copies:
        pipeline = relevance_redis().pipeline(transaction=True)
        pipeline.execute_command(*newest_read)
        pipeline.delete(*copies)
        rows = pipeline.execute()[0]
    else:
        rows = relevance_redis().execute_command(*newest_read)
    newest = [
        (story_hash.decode("utf-8") if isinstance(story_hash, bytes) else story_hash, int(float(timestamp)))
        for story_hash, timestamp in zip(rows[::2], rows[1::2])
    ]
    return newest[:CANDIDATES_CAP], len(newest) > CANDIDATES_CAP


def rank_candidates(user, candidates, load=None, keep=True, learned=None):
    """({story hash: StoryScore}, [story hashes left unranked], {story hash: the profile key that ranks it}) of the
    candidates, [(story hash, timestamp)], each by the profile that ranks its site for the person. The profiles are
    asked in the order of their newest story, and SCORED_IN_REQUEST missing scores are shared out in that order,
    loaded with load (story hashes to formatted stories), or from Mongo when none is given. A story gone from the
    site's stories is left out. A story no profile answers for is placed in Neutral, unranked. keep false keeps no
    score it computes. learned, a dict, is given what each profile asked has learned, by its key."""
    keys = {}
    by_key = defaultdict(list)
    profiles = {}
    for story_hash, _ in candidates:
        feed_id = feed_id_of(story_hash)
        if feed_id not in keys:
            keys[feed_id] = relevance_profile_for(user, feed_id)
        profiles[story_hash] = keys[feed_id]
        by_key[keys[feed_id]].append({"story_hash": story_hash, "story_feed_id": feed_id})

    gone = set()

    def loaded(story_hashes):
        stories = (
            load(story_hashes) if load else Feed.format_stories(MStory.objects(story_hash__in=story_hashes))
        )
        gone.update(set(story_hashes) - {story["story_hash"] for story in stories})
        return stories

    # order.py: the team owner's User the request read with its seat, for a team's profile.
    owner = getattr(site_accounts(user), "owner", None)
    scores = {}
    unranked = []
    budget = SCORED_IN_REQUEST
    for key, stories in by_key.items():
        account = user if key.account_id == user.pk else owner
        answer, left = score_list(
            key, stories, load=loaded, limit=budget, account=account, keep=keep, learned_into=learned
        )
        left = set(left)
        budget -= sum(
            1 for story_hash, entry in answer.items() if not entry.cached and story_hash not in left
        )
        unranked.extend(story_hash for story_hash, _ in candidates if story_hash in left)
        scores.update(answer)
    for story_hash, _ in candidates:
        if story_hash not in scores and story_hash not in gone:
            scores[story_hash] = UNRANKED
            unranked.append(story_hash)
            del profiles[story_hash]
    return scores, unranked, profiles


def hidden_by_training(scores, usersubs, accounts):
    """How many of the bottom tier's stories ({story hash: StoryScore}) the story views would hide by training
    (stories_hidden_by_training)."""
    return len(stories_hidden_by_training(scores, usersubs, accounts))


def stories_hidden_by_training(scores, usersubs, accounts):
    """The story hashes of the bottom tier's stories ({story hash: StoryScore}) the story views would hide by
    training (apps/reader/models.py UserSubscription.score_story): those whose own training dislikes or hides
    them, read from their reasons, and those whose own training says nothing on a site its training dislikes.
    The site training is read only for sites with such a story, the river's own way (apps/team/accounts.py
    classifier_contexts)."""
    bottom = {story_hash: entry for story_hash, entry in scores.items() if entry.tier == NOT_RELEVANT}
    hidden = set()
    untrained_sites = defaultdict(list)
    for story_hash, entry in bottom.items():
        training = story_training_of(entry.reasons)
        if training < 0:
            hidden.add(story_hash)
        elif training == 0:
            untrained_sites[feed_id_of(story_hash)].append(story_hash)
    if untrained_sites:
        feed_ids = sorted(untrained_sites)
        trained = [sub.feed_id for sub in usersubs if sub.is_trained and sub.feed_id in untrained_sites]
        contexts = accounts.classifier_contexts(trained, feed_ids)
        for feed_id in feed_ids:
            if apply_classifier_feeds(contexts.for_feed(feed_id).feeds, feed_id) < 0:
                hidden.update(untrained_sites[feed_id])
    return hidden


def unix_time(utc_datetime):
    """A date filter's UTC datetime as the Unix time story_hashes cuts a list's stories at, or "" for none."""
    if not utc_datetime:
        return ""
    return str(int(utc_datetime.replace(tzinfo=datetime.timezone.utc).timestamp()))


def story_training_of(reasons):
    """A story's own training as its kept reasons tell it (apps/relevance/scorer.py): -2 for a Hide, -1 for a dislike,
    1 for a like and 0 for none."""
    for reason in reasons:
        if reason.startswith("H-"):
            return -2
        if reason.startswith(("T-", "A-")):
            return -1
        if reason.startswith(("T+", "A+")):
            return 1
    return 0


def start_relevance_later(user, key):
    """Queue what relevance needs on a person's sites for their first opening of the day (apps/relevance/tasks.py
    StartRelevance)."""
    # order.py: apps/relevance/tasks.py imports this module.
    from apps.relevance.tasks import StartRelevance

    StartRelevance.apply_async(kwargs={"user_id": user.pk, "account_id": key.account_id, "scope": key.scope})


def rank_later(user, signature, snapshot, waiting):
    """Queue the background ranking of a list's waiting stories ({profile key: [story hashes]}), at most
    CANDIDATES_CAP of them (apps/relevance/tasks.py RankRelevanceList)."""
    from apps.relevance.tasks import RankRelevanceList

    RankRelevanceList.apply_async(
        kwargs={
            "user_id": user.pk,
            "signature": signature,
            "snapshot": snapshot,
            "profiles": [
                [key.account_id, key.scope, story_hashes] for key, story_hashes in sorted(waiting.items())
            ],
        }
    )


def rank_list(user_id, signature, snapshot, profiles):
    """The background ranking of a list's stories that its opening couldn't rank, [[account id, scope, [story
    hashes]]] by the profile that ranks them, RANKING_BATCH at a time, each scored and kept as a list's request scores
    its own (apps/relevance/scorer.py score_list), waiting for the index as a task can. A story kept under an older
    revision of its profile is forgotten first, so it is scored again. Then the list's lease is let go, and the
    newest snapshot of the list it holds, or this one, is told relevance:ranked:<snapshot id> on the person's own
    channel. Running out of time stops it where it is, and tells all the same. Returns how many stories were
    scored."""
    user = User.objects.select_related("profile").filter(pk=user_id).first()
    scored = 0
    try:
        for account_id, scope, story_hashes in profiles if user and has_relevance(user) else []:
            key = RelevanceProfileKey(account_id, scope)
            forget_scores(key, story_hashes=story_hashes)
            for batch in chunks(story_hashes[:CANDIDATES_CAP], RANKING_BATCH):
                answer, _ = score_list(
                    key,
                    [
                        {"story_hash": story_hash, "story_feed_id": feed_id_of(story_hash)}
                        for story_hash in batch
                    ],
                    load=lambda asked: Feed.format_stories(MStory.objects(story_hash__in=asked)),
                    limit=len(batch),
                    account=user if account_id == user_id else None,
                    wait=vectors.TASK_WAIT_SECONDS,
                )
                scored += sum(1 for entry in answer.values() if not entry.pending)
    except SoftTimeLimitExceeded:
        logging.debug(" ---> ~FBRelevance ranking of a list of %s ran out of time" % user_id)
    r = relevance_redis()
    lease = ranking_lease_key(user_id, signature)
    newest = r.get(lease)
    r.delete(lease)
    if user:
        redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(
            user.username, "relevance:ranked:%s" % (newest or snapshot)
        )
    return scored
