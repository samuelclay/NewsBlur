"""Sort by relevance, the story order beside Newest and Oldest: a list opened with order=relevance comes back in five
groups, Highly relevant (+2) down to Not at all relevant (-2), newest first inside each, paged so that nothing shifts
or repeats while stories arrive. The story views (apps/reader/views.py load_river_stories__redis and load_single_feed)
ask it through RelevanceList and format each page exactly as they format a page in date order.

Who gets it. An account with relevance (apps/relevance/access.py has_relevance, Premium Archive and up). Anyone else
who asks for it is served Newest first, as if they had asked for that, and the answer says so (order). A search, the
saved stories filter, a classifier filter view and a site the person doesn't follow are served in their own order
too, without groups.

The candidates. The list's unread stories, or all of them by the read filter, with the date filters applied, read with
the river's own UserSubscription.story_hashes, newest first: the newest CANDIDATES_CAP. Sites whose unread stories
training all hides are read too, since nothing is hidden here. When older stories were left out the answer says so
(relevance_older), and they are still in Newest first.

Tiers. Each story's tier comes from the profile that ranks its site (apps/relevance/access.py relevance_profile_for):
the person's own for their own sites, the team's, on the team owner's account in the team's scope, for a team site
they see. Each profile's kept scores are read with one Redis round trip for all its sites
(apps/relevance/scorer.py score_list), at most SCORED_IN_REQUEST missing ones in all are scored in the request, the
newest first, and the rest are placed in Neutral for now (relevance_unranked). Presses go on top of every story.

The snapshot. The order of one opening of a list is kept for its session in a sorted set,
RLVs:<user id>:<snapshot id>, each story scored with its rank (rank_of): its tier first, then its date, then a part
of crc32 of its hash, so ranks sort tier by tier, newest first, and two stories never depend on Redis's own order.
Beside it RLVi:<user id>:<snapshot id> holds what the answer says about the whole list: the list it was made for and
its sites, the count of unread stories in each tier, how many of the bottom tier's training hides, whether older
stories were left out, how many are unranked and how many the background ranking is placing. RLVn:<user id> lists the
person's snapshots, so deleting an account forgets them. All three live SNAPSHOT_SECONDS from their last use: each
page read sets their lifetime again.

Paging by cursor. Each page answers relevance_cursor, the rank and hash of its last story, and the next page reads
the stories ranked below it, never by offset, so a story that arrives above the cursor neither shifts nor repeats
anything below it. Two stories with one rank are ordered by hash, as Redis orders them, and the cursor names both, so
a tie never skips or repeats a story. The open tiers (relevance_tiers) are walked in order and the others skipped, and
one collapsed tier can be paged on its own with the same snapshot. A snapshot that has expired, is unknown, or was
made for another list answers code -1 and asks for a refresh (relevance_reason), never reordering silently.

New arrivals. Stories asked for by hash with the snapshot (the new stories the reader is told of) come back with
their tier and rank, and those of the list's sites the snapshot doesn't hold yet join it at the top of their tier,
above every story already there, which keep their places. The tier counts count them.

Nothing is hidden. A story training hides is kept, in the bottom tier when its own training hides it or wherever a
press put it, and still carries its training score for the row's colour. Stories read during the session stay
listed, as the date order's own page cache keeps them.

In the background. Stories the request couldn't rank (past SCORED_IN_REQUEST, waiting for their embedding, or scored
under an older revision of their profile) are ranked by a task (rank_list), at most one at a time for a list: its
lease, RLVg:<user id>:<list>, is taken by the opening that queues it and holds the list's newest snapshot, which is
told relevance:ranked:<snapshot id> over the person's own channel once the ranking is done, so the list can offer to
sort again. A snapshot is never reordered under the reader. A person's first opening in a day (RLVo:<user id>) queues
what relevance needs on their sites (apps/relevance/fetched.py start_relevance): their sites indexed for discovery,
which turns similarity on. The request itself only makes the profiles it ranks with and counts their accounts as
using relevance.

What a page costs, Redis round trips, Mongo and SQL, for a list of any size: the river's own reading of the
candidates (one pipeline per 50 sites); per profile one SQL query for the team owner's account and its seat (none for
the person's own), one find of the profile's revision, one round trip of kept scores and one find of presses; when
scores are missing, the scorer's own reads for at most SCORED_IN_REQUEST stories, one story find and one Elasticsearch
request at most; one round trip writing the snapshot; one update a profile marking it used; a task queued when some
stories wait for the background or it is the day's first opening; then the page formatted as the river formats it. A
later page reads the snapshot in one round trip and formats the page, and scores nothing."""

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
from apps.relevance import vectors
from apps.relevance.access import (
    RelevanceProfileKey,
    has_relevance,
    relevance_profile_for,
)
from apps.relevance.models import (
    RELEVANCE_ACCOUNTS_KEY,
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
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts
from utils import log as logging
from utils.feed_functions import chunks

RELEVANCE = "relevance"
NEWEST = "newest"
# order.py: the tiers, top to bottom, the order a list walks them in.
TIERS = (2, 1, 0, -1, -2)
# order.py: the most stories one opening of a list ranks, the newest. Older ones are in Newest first.
CANDIDATES_CAP = 2000
# order.py: the most stories without a kept score that a request scores itself, in all its profiles. The scorer makes
# no model call, so these cost the training's finds and one embeddings request at most.
SCORED_IN_REQUEST = 300
# order.py: how long a snapshot lives from its last use.
SNAPSHOT_SECONDS = 60 * 60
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
# order.py: what a page reads of a snapshot's info, all but the list's sites, which only arrivals need.
INFO_FIELDS = ("list", "older", "hidden", "unranked", "ranking") + tuple("c%d" % tier for tier in TIERS)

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
            return
        self.cursor_text = (params.get("relevance_cursor") or "").strip() or None
        self.tiers = open_tiers(params)
        self.feed_ids = sorted({int(feed_id) for feed_id in feed_ids or []})
        self.signature = list_signature(kind, self.feed_ids, params)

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
    ):
        """(story hashes, unread story hashes, MStories, has_more) of this page in relevance order, as the river's own
        reading answers them: the stories in rank order, the unread ones among them, which are all of them for an
        unread list, as its date order's are. On the first page, with no snapshot named, the list is ranked and its
        snapshot made; on any other the snapshot is read. usersubs, feed_ids, read_filter and the date filters are the
        list's as the view resolved them, source the view's metrics source. read_states false leaves the unread
        stories to the view, which finds them its own way, and answers None for them."""
        if self.snapshot is None:
            entries = self._make_snapshot(
                usersubs, feed_ids, read_filter, date_filter_start, date_filter_end, accounts, source
            )
            page_entries, has_more = cut_page(entries, self.tiers, None, limit)
        else:
            page_entries, has_more = self._read_snapshot(limit)
            if self.refusal:
                return [], [], [], False
        self.page_entries = page_entries
        self.next_cursor = "%d:%s" % (page_entries[-1][1], page_entries[-1][0]) if has_more else None
        story_hashes = [story_hash for story_hash, _ in page_entries]
        mstories = self._page_stories(story_hashes, accounts)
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

    def respond(self, data):
        """Say in a story list's answer which order it was served in, and for relevance where each story of the page
        sits and what the whole list holds. New arrivals join the snapshot here, once the view has scored them.
        """
        if not self.asked:
            return
        data["order"] = self.order
        if not self.served:
            return
        if self.arrivals:
            self._arrive(data["stories"])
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
        if not self.arrivals:
            data["relevance_cursor"] = self.next_cursor

    def _make_snapshot(
        self, usersubs, feed_ids, read_filter, date_filter_start, date_filter_end, accounts, source
    ):
        """Rank the list's candidates and keep their order as a new snapshot, returning its entries, [(story hash,
        rank)], first to last. The stories it couldn't rank are queued for the background ranking, and a person's
        first opening of the day queues what relevance needs on their sites."""
        listed = set(feed_ids)
        usersubs = [sub for sub in usersubs if sub.feed_id in listed]
        candidates, older = list_candidates(
            self.user, usersubs, read_filter, date_filter_start, date_filter_end, accounts, source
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
        scores, unranked, profiles = rank_candidates(self.user, candidates, keep=not self.measuring)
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
        hidden = hidden_by_training(
            {story_hash: entry for story_hash, entry in scores.items() if story_hash in unread},
            usersubs,
            accounts,
        )
        self.snapshot = secrets.token_hex(5)
        self.info = {
            "list": self.signature,
            "feeds": ",".join(str(feed_id) for feed_id in self.feed_ids),
            "older": "1" if older else "0",
            "hidden": str(hidden),
            "unranked": str(len(unranked)),
            "ranking": str(
                sum(len(story_hashes) for story_hashes in waiting.values()) if not self.measuring else 0
            ),
        }
        self.info.update(("c%d" % tier, str(counts[tier])) for tier in TIERS)

        now = time.time()
        pipeline = relevance_redis().pipeline(transaction=True)
        key = snapshot_key(self.user.pk, self.snapshot)
        if entries:
            pipeline.zadd(key, {story_hash: rank for story_hash, rank in entries})
            pipeline.expire(key, SNAPSHOT_SECONDS)
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        pipeline.hset(info_key, mapping=self.info)
        pipeline.expire(info_key, SNAPSHOT_SECONDS)
        pipeline.sadd(snapshots_key(self.user.pk), self.snapshot)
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
        results = pipeline.execute()
        for profile_key in ranked_by:
            mark_profile_used(profile_key)
        if first_opening is not None and results[first_opening]:
            start_relevance_later(self.user, ranked_by[0])
        if ranking_lease is not None and results[ranking_lease]:
            rank_later(self.user, self.signature, self.snapshot, waiting)
        return entries

    def _read_snapshot(self, limit):
        """(page entries, has_more) read from the named snapshot after the cursor, or ([], False) with refusal set
        when it can't be read for this list."""
        if not SNAPSHOT_ID.match(self.snapshot):
            self.refusal = REASON_EXPIRED
            return [], False
        cursor = None
        if self.cursor_text:
            cursor = parse_cursor(self.cursor_text)
            if cursor is None:
                self.refusal = REASON_CURSOR
                return [], False
        key = snapshot_key(self.user.pk, self.snapshot)
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        pipeline = relevance_redis().pipeline(transaction=False)
        pipeline.hmget(info_key, INFO_FIELDS)
        for tier in self.tiers:
            bottom = (tier + 2) * TIER_SPAN
            if cursor and tier > tier_of(cursor.rank):
                continue
            if cursor and tier == tier_of(cursor.rank):
                # order.py: every story sharing the cursor's rank, of which those ordered after it come next.
                pipeline.zrevrangebyscore(key, cursor.rank, cursor.rank, withscores=True)
                pipeline.zrevrangebyscore(
                    key, "(%d" % cursor.rank, bottom, start=0, num=limit + 1, withscores=True
                )
            else:
                pipeline.zrevrangebyscore(
                    key, "(%d" % ((tier + 3) * TIER_SPAN), bottom, start=0, num=limit + 1, withscores=True
                )
        for kept in (key, info_key, snapshots_key(self.user.pk)):
            pipeline.expire(kept, SNAPSHOT_SECONDS)
        results = pipeline.execute()
        self.info = dict(zip(INFO_FIELDS, results[0]))
        if self.info.get("list") != self.signature:
            self.refusal = REASON_EXPIRED
            return [], False
        entries = []
        for rows in results[1 : len(results) - 3]:
            entries.extend((story_hash, int(rank)) for story_hash, rank in rows)
        return cut_page(
            sorted(set(entries), key=lambda e: (e[1], e[0]), reverse=True), self.tiers, cursor, limit
        )

    def _arrive(self, stories):
        """Place new arrivals, stories (as the view answers them) asked for by hash with the snapshot: each one the
        snapshot holds keeps its rank, and each other one of the list's sites joins at the top of its tier, the
        newest highest, counted in its tier's count and, when training hides it in the bottom tier, in the hidden
        count. One round trip reads the snapshot and one writes it."""
        if not SNAPSHOT_ID.match(self.snapshot):
            self.refusal = REASON_EXPIRED
            return
        r = relevance_redis()
        key = snapshot_key(self.user.pk, self.snapshot)
        info_key = snapshot_info_key(self.user.pk, self.snapshot)
        story_hashes = [story["story_hash"] for story in stories]
        pipeline = r.pipeline(transaction=False)
        pipeline.hget(info_key, "feeds")
        if story_hashes:
            pipeline.zmscore(key, story_hashes)
        for tier in TIERS:
            pipeline.zrevrangebyscore(
                key, "(%d" % ((tier + 3) * TIER_SPAN), (tier + 2) * TIER_SPAN, start=0, num=1, withscores=True
            )
        results = pipeline.execute()
        if results[0] is None:
            self.refusal = REASON_EXPIRED
            return
        listed = {int(feed_id) for feed_id in results[0].split(",") if feed_id}
        held = dict(zip(story_hashes, results[1])) if story_hashes else {}
        tops = {
            tier: int(rows[0][1]) if rows else (tier + 2) * TIER_SPAN
            for tier, rows in zip(TIERS, results[-len(TIERS) :])
        }

        arriving = [
            story
            for story in stories
            if story["story_feed_id"] in listed and held.get(story["story_hash"]) is None
        ]
        by_hash = {story["story_hash"]: story for story in arriving}
        scores, _, _ = rank_candidates(
            self.user,
            [(story["story_hash"], story["story_timestamp"]) for story in arriving],
            load=lambda asked: [by_hash[story_hash] for story_hash in asked if story_hash in by_hash],
        )
        placed = {story_hash: int(rank) for story_hash, rank in held.items() if rank is not None}
        joining = {}
        for story in sorted(
            arriving,
            key=lambda story: rank_of(
                scores[story["story_hash"]].tier, story["story_timestamp"], story["story_hash"]
            ),
        ):
            tier = scores[story["story_hash"]].tier
            rank = max(rank_of(tier, story["story_timestamp"], story["story_hash"]), tops[tier] + 1)
            tops[tier] = joining[story["story_hash"]] = rank
        placed.update(joining)
        self.page_entries = sorted(placed.items(), key=lambda entry: (entry[1], entry[0]), reverse=True)

        pipeline = r.pipeline(transaction=True)
        if joining:
            pipeline.zadd(key, joining)
            for story_hash in joining:
                tier = tier_of(joining[story_hash])
                pipeline.hincrby(info_key, "c%d" % tier, 1)
                if tier == NOT_RELEVANT and by_hash[story_hash].get("score", 0) < 0:
                    pipeline.hincrby(info_key, "hidden", 1)
        for kept in (key, info_key, snapshots_key(self.user.pk)):
            pipeline.expire(kept, SNAPSHOT_SECONDS)
        pipeline.hmget(info_key, INFO_FIELDS)
        self.info = dict(zip(INFO_FIELDS, pipeline.execute()[-1]))

    def _page_stories(self, story_hashes, accounts):
        """The page's MStories in rank order. A story gone from the site's stories is left out, and taken off the
        snapshot and the river's caches, as the river does with one it meets (apps/reader/views.py
        prune_missing_river_story_hashes)."""
        if not story_hashes:
            return []
        found = {story.story_hash: story for story in MStory.objects(story_hash__in=story_hashes)}
        missing = [story_hash for story_hash in story_hashes if story_hash not in found]
        if missing:
            # order.py: the river's own pruning, from a module of views, so imported only when it is needed.
            from apps.reader.views import prune_missing_river_story_hashes

            relevance_redis().zrem(snapshot_key(self.user.pk, self.snapshot), *missing)
            prune_missing_river_story_hashes(self.user.pk, missing, accounts=accounts)
        return [found[story_hash] for story_hash in story_hashes if story_hash in found]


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


def list_candidates(user, usersubs, read_filter, date_filter_start, date_filter_end, accounts, source):
    """([(story hash, timestamp)], older): the list's newest CANDIDATES_CAP unread stories, or all stories by the
    read filter, with the date filters applied, newest first, read as the river reads them, and whether older ones
    were left out."""
    if not usersubs:
        return [], False
    rows = UserSubscription.story_hashes(
        user.pk,
        feed_ids=[sub.feed_id for sub in usersubs],
        usersubs=usersubs,
        read_filter=read_filter,
        order=NEWEST,
        include_timestamps=True,
        cutoff_date=user.profile.unread_cutoff,
        date_filter_start=date_filter_start,
        date_filter_end=date_filter_end,
        limit=CANDIDATES_CAP + 1,
        metrics_source=source,
        accounts=accounts,
        hidden_unread=True,
    )
    timestamps = {}
    for story_hash, timestamp in rows:
        if isinstance(story_hash, bytes):
            story_hash = story_hash.decode("utf-8")
        timestamps[story_hash] = int(timestamp)
    newest = sorted(timestamps.items(), key=lambda row: (-row[1], row[0]))
    return newest[:CANDIDATES_CAP], len(newest) > CANDIDATES_CAP


def rank_candidates(user, candidates, load=None, keep=True):
    """({story hash: StoryScore}, [story hashes left unranked], {story hash: the profile key that ranks it}) of the
    candidates, [(story hash, timestamp)], each by the profile that ranks its site for the person. The profiles are
    asked in the order of their newest story, and SCORED_IN_REQUEST missing scores are shared out in that order,
    loaded with load (story hashes to formatted stories), or from Mongo when none is given. A story gone from the
    site's stories is left out. A story no profile answers for is placed in Neutral, unranked. keep false keeps no
    score it computes."""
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
        answer, left = score_list(key, stories, load=loaded, limit=budget, account=account, keep=keep)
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
    (apps/reader/models.py UserSubscription.score_story): those whose own training dislikes or hides them, read from
    their reasons, and those whose own training says nothing on a site its training dislikes. The site training is
    read only for sites with such a story, the river's own way (apps/team/accounts.py classifier_contexts)."""
    bottom = {story_hash: entry for story_hash, entry in scores.items() if entry.tier == NOT_RELEVANT}
    hidden = 0
    untrained_sites = defaultdict(int)
    for story_hash, entry in bottom.items():
        training = story_training_of(entry.reasons)
        if training < 0:
            hidden += 1
        elif training == 0:
            untrained_sites[feed_id_of(story_hash)] += 1
    if untrained_sites:
        feed_ids = sorted(untrained_sites)
        trained = [sub.feed_id for sub in usersubs if sub.is_trained and sub.feed_id in untrained_sites]
        contexts = accounts.classifier_contexts(trained, feed_ids)
        for feed_id in feed_ids:
            if apply_classifier_feeds(contexts.for_feed(feed_id).feeds, feed_id) < 0:
                hidden += untrained_sites[feed_id]
    return hidden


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
