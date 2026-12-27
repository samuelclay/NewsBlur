"""Marking team sites read and unread: who on the team read each story and when, the team's last read of each site,
and the undo record of a bulk read or unread of team sites.

A team site's read state is its owner's (apps/team/accounts.py read_user_id), so whoever on the team marks one of its
stories read or unread marks it for everyone who reads the site there. On a site whose reads the team sees, one in a
shared or read receipts folder, each story read records who read it and when: TR:{team}:{story hash} holds
{user id: when they first read it}, and under LATEST_READ_FIELD when anyone last read it, for RECEIPT_SECONDS,
TL:{team} holds {feed id: "<user id>:<when>"}, the last read of each site, and TLR:{team} holds
{"<user id>:<feed id>": when}, each teammate's last read of each site, both for the coverage view
(apps/team/coverage.py). They are written in the pipeline that writes the read state. Marking a story unread leaves
its readers listed. Everyone told of a read or an unread there also hears who made it and when (reader_message).

A bulk read or unread of team sites (TeamBulkRead) changes the owner's subscriptions. A mark as read moves each
site's read date forward only, and is the last read of each site it changed, by the person who made it. A mark of
chosen stories by their hashes can be one bulk read too (TeamBulkRead.chosen_stories), keeping the stories it turned
from unread to read. What it changed is kept in a TeamReadUndo for TeamReadUndo.KEEP_DAYS, so anyone on the team can
put it back (undo_bulk_read), the last reads it replaced included, and each is a TeamActivity entry the Activity tab
can offer Undo from. Every teammate who reads the sites is told, whether or not their app could ask first."""

import datetime
import time

import redis
from django.conf import settings
from django.db import transaction
from django.db.models.expressions import RawSQL

from apps.reader.models import RUserUnreadStory, UnreadWindow, UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team.folders import team_site_map
from apps.team.models import Team, TeamActivity, TeamFeed, TeamReadUndo

RECEIPT_SECONDS = 30 * 24 * 60 * 60
# reads.py: the field of a story's TR hash that holds when anyone on the team last read it. Every other field is a
# user id, so this one is a word.
LATEST_READ_FIELD = "latest"
# reads.py: past this many sites a teammate is told to reload their feed list rather than to refresh each site.
REFRESH_LIMIT = 100
# reads.py: the most team stories one mark of chosen stories marks as a bulk read and keeps to undo
# (TeamBulkRead.chosen_stories): as many as one list in relevance order ranks (apps/relevance/order.py
# CANDIDATES_CAP), so a group's Mark as read always fits. A mark of more is made as a mark of stories always is, and
# keeps no undo.
CHOSEN_STORIES_LIMIT = 2000

# reads.py: the activities of bulk changes, which the Activity tab can offer Undo from (apps/team/views.py activity).
# Each has its sentence in media/js/newsblur/reader/reader_team.js activity_message.
UNDOABLE_ACTIONS = ("sites_marked_read", "sites_marked_unread", "stories_marked_read")

# reads.py: the messages that tell an open list who read, or marked unread, stories of a team site and when
# (reader_message). They are messages of their own beside story:read and story:unread, whose shape the released apps
# and older web tabs parse, and every one of those passes over a message it doesn't know.
READ_MESSAGE = "team:read"
UNREAD_MESSAGE = "team:unread"

# reads.py: puts back a bulk read's last read of one site (put_back_last_read): on the team's last reads (KEYS[1])
# and the reader's own (KEYS[2]), each only while it is still the one the bulk read wrote, so a read made since stays.
PUT_BACK_LAST_READ = """
local function put_back(key, field, written, previous)
    if redis.call('HGET', key, field) == written then
        if previous == '' then
            redis.call('HDEL', key, field)
        else
            redis.call('HSET', key, field, previous)
        end
    end
end
put_back(KEYS[1], ARGV[1], ARGV[2], ARGV[3])
put_back(KEYS[2], ARGV[4], ARGV[5], ARGV[6])
return 1
"""

# reads.py: marks chosen stories of one site read on the owner's account in one step (TeamBulkRead.mark_stories_read).
# Each story (ARGV[3] on) joins the site's read set (KEYS[1]) and the account's (KEYS[2]), and for a Premium Archive
# owner (ARGV[2] is "1") leaves the site's manual unreads (KEYS[3]) and the account's (KEYS[4]). For each story it
# answers whether it joined the site's read set, its date among the site's stories (KEYS[5]), and the score of the
# site's manual unread it took out, "" for none or a date it doesn't have, read and taken out together so nothing comes
# or goes in between. Both read sets then expire after ARGV[1] seconds, as a read of each story sets them.
MARK_STORIES_READ = """
local marked = {}
for index = 3, #ARGV do
    local story_hash = ARGV[index]
    marked[#marked + 1] = redis.call('SADD', KEYS[1], story_hash)
    redis.call('SADD', KEYS[2], story_hash)
    marked[#marked + 1] = redis.call('ZSCORE', KEYS[5], story_hash) or ''
    local unread_date = ''
    if ARGV[2] == '1' then
        unread_date = redis.call('ZSCORE', KEYS[3], story_hash) or ''
        redis.call('ZREM', KEYS[3], story_hash)
        redis.call('ZREM', KEYS[4], story_hash)
    end
    marked[#marked + 1] = unread_date
end
redis.call('EXPIRE', KEYS[1], ARGV[1])
redis.call('EXPIRE', KEYS[2], ARGV[1])
return marked
"""


def receipts_key(team_id, story_hash):
    return "TR:%s:%s" % (team_id, story_hash)


def last_reads_key(team_id):
    return "TL:%s" % team_id


def reader_reads_key(team_id):
    return "TLR:%s" % team_id


def reader_field(user_id, feed_id):
    return "%s:%s" % (user_id, feed_id)


# reads.py: how long hourly read counters for "While you were out" live in Redis (apps/team/while_away.py).
HOURLY_READS_SECONDS = 8 * 24 * 60 * 60
HOUR_SECONDS = 60 * 60

# reads.py: set user_id's first read on TR:{team}:{hash} and, only when it is their first read of the story, count it
# once in TRH:{team}:{hour} under "<user id>:<feed id>" and set its TTL. Returns 1 on first read, 0 if already read.
FIRST_READ_AND_COUNT_SCRIPT = """
if redis.call('HSETNX', KEYS[1], ARGV[1], ARGV[2]) == 1 then
    redis.call('HINCRBY', KEYS[2], ARGV[3], 1)
    redis.call('EXPIRE', KEYS[2], tonumber(ARGV[4]))
    return 1
end
return 0
"""


def hourly_reads_key(team_id, hour_unix):
    return "TRH:%s:%s" % (team_id, int(hour_unix))


def hour_bucket(now_unix):
    return int(now_unix) // HOUR_SECONDS * HOUR_SECONDS


def read_time():
    """Now, as the team's records of reads keep it: whole seconds since the epoch."""
    return int(time.time())


def reader_message(user_id, when, story_hashes, unread=False):
    """What tells an open list that user_id read these stories of one site, or marked them unread, at when:
    "team:read:<user id>:<Unix time>:<story hash>,<story hash>", or "team:unread:..." for an unread. A story hash holds
    a colon, so the hashes come last."""
    return "%s:%s:%s:%s" % (UNREAD_MESSAGE if unread else READ_MESSAGE, user_id, when, ",".join(story_hashes))


def write_team_reads(pipeline, team_id, user_id, story_hashes, last_read=True, now=None):
    """Into a pipeline: user_id read these stories now. A story keeps each teammate's first read and the latest read
    by anyone, and unless last_read is false each site's last read, the team's and user_id's own, becomes this one.
    (now, [(story hash, the index in the pipeline of the command that answers whether this is user_id's first read of
    it)])."""
    now = int(now if now is not None else read_time())
    hour_key = hourly_reads_key(team_id, hour_bucket(now))
    feed_ids = []
    first_reads = []
    for story_hash in story_hashes:
        key = receipts_key(team_id, story_hash)
        feed_id = story_hash.split(":")[0]
        first_reads.append((story_hash, len(pipeline)))
        pipeline.eval(
            FIRST_READ_AND_COUNT_SCRIPT,
            2,
            key,
            hour_key,
            user_id,
            now,
            reader_field(user_id, feed_id),
            HOURLY_READS_SECONDS,
        )
        # reads.py: every read moves the latest one, a story already read too. An app that sends its read stories
        # again on each sync (apps/reader/views.py mark_story_hashes_as_read) reads them again here, which errs toward
        # keeping a story read when a bulk read is undone (_put_back).
        pipeline.hset(key, LATEST_READ_FIELD, now)
        pipeline.expire(key, RECEIPT_SECONDS)
        if feed_id not in feed_ids:
            feed_ids.append(feed_id)
    if last_read:
        for feed_id in feed_ids:
            pipeline.hset(last_reads_key(team_id), feed_id, "%s:%s" % (user_id, now))
            pipeline.hset(reader_reads_key(team_id), reader_field(user_id, feed_id), now)
    return now, first_reads


def team_reads(team_id, story_hashes):
    """{story hash: [[user id, Unix time], ...]}: who on the team read each story and when, first reader first. One
    Redis round trip."""
    pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline()
    for story_hash in story_hashes:
        pipeline.hgetall(receipts_key(team_id, story_hash))
    return {
        story_hash: sorted(
            ([int(user_id), int(when)] for user_id, when in receipts.items() if user_id != LATEST_READ_FIELD),
            key=lambda read: (read[1], read[0]),
        )
        for story_hash, receipts in zip(story_hashes, pipeline.execute())
    }


def last_reads(team_id):
    """{feed id: (user id, Unix time)}: who last read each team site and when."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    return _parsed_last_reads(r.hgetall(last_reads_key(team_id)))


def coverage_reads(team_id):
    """(last_reads, {(user id, feed id): Unix time}): who last read each team site and when, and when each teammate,
    those who have left included, last read each site. One Redis round trip."""
    pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline()
    pipeline.hgetall(last_reads_key(team_id))
    pipeline.hgetall(reader_reads_key(team_id))
    sites, readers = pipeline.execute()
    return _parsed_last_reads(sites), {
        tuple(int(part) for part in field.split(":")): int(when) for field, when in readers.items()
    }


def _parsed_last_reads(values):
    return {int(feed_id): tuple(int(part) for part in value.split(":")) for feed_id, value in values.items()}


def replace_last_reads(team_id, user_id, feed_ids, now):
    """user_id's read now becomes the last read of each of these sites, the team's and their own, as a bulk read of
    them is. {feed id: {"by": user_id, "at": now, "site": the team's last read it replaced, "reader": user_id's own}},
    each replaced value as the hashes held it or None, for an undo to put back (put_back_last_read)."""
    feed_ids = [str(feed_id) for feed_id in feed_ids]
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = r.pipeline()
    pipeline.hmget(last_reads_key(team_id), feed_ids)
    pipeline.hmget(reader_reads_key(team_id), [reader_field(user_id, feed_id) for feed_id in feed_ids])
    sites, readers = pipeline.execute()
    pipeline = r.pipeline()
    pipeline.hset(
        last_reads_key(team_id), mapping={feed_id: "%s:%s" % (user_id, now) for feed_id in feed_ids}
    )
    pipeline.hset(
        reader_reads_key(team_id), mapping={reader_field(user_id, feed_id): now for feed_id in feed_ids}
    )
    pipeline.execute()
    return {
        feed_id: {"by": user_id, "at": now, "site": site, "reader": reader}
        for feed_id, site, reader in zip(feed_ids, sites, readers)
    }


def put_back_last_read(pipeline, team_id, feed_id, last_read):
    """Into a pipeline: the last reads of one site that a bulk read replaced (replace_last_reads) come back, each while
    nobody has read the site since."""
    by, at = last_read["by"], last_read["at"]
    script = pipeline.register_script(PUT_BACK_LAST_READ)
    script(
        keys=[last_reads_key(team_id), reader_reads_key(team_id)],
        args=[
            feed_id,
            "%s:%s" % (by, at),
            last_read["site"] or "",
            reader_field(by, feed_id),
            at,
            last_read["reader"] or "",
        ],
        client=pipeline,
    )


def _date(value):
    return datetime.datetime.fromisoformat(value)


def _iso_dates(dates):
    return [value.isoformat() for value in dates]


def _feed_id(story_hash):
    """The site of a story hash, "<feed id>:<hash>", as an int."""
    return int(story_hash.split(":")[0])


class TeamBulkRead:
    """One request's bulk read or unread of team sites, made on the owner's subscriptions for the person accounts
    (apps/team/accounts.py TeamAccounts) is for. Each site it changes is kept with what it takes to put it back, and
    finish() writes the undo record and the activity entry and tells every teammate who reads those sites.

    The dates kept to put back are the ones its own write replaced (UserSubscription.replace_read_dates). Another
    teammate's change can land between this request reading a row and writing it, and undoing this change then puts
    back the dates that change left, never the older ones this request read."""

    def __init__(self, accounts, kind, days=None):
        self.accounts = accounts
        self.kind = kind
        self.days = days
        self.changes = {}
        self.titles = {}
        # reads.py: a mark of chosen stories (chosen_stories): the team stories mark_stories_read marks, the owner's
        # subscription to each of their sites, the rest of the stories, why it keeps no undo, if it keeps none, and
        # the friends whose blurblogs shared a story it marked.
        self.stories = []
        self.subs = {}
        self.others = []
        self.refusal = None
        self.friend_ids = []

    @classmethod
    def unread_days(cls, accounts, days):
        return cls(accounts, TeamReadUndo.KIND_UNREAD_DAYS, days=days)

    @classmethod
    def chosen_stories(cls, accounts, story_hashes):
        """A mark of chosen stories by their hashes as one bulk read for the team (apps/reader/views.py
        mark_story_hashes_as_read with team_bulk), or None, having read nothing, when none of them is a story of a
        site whose read state is the team's for the person (accounts.reads_with_team). Its team stories are for
        mark_stories_read, and the rest, in others, are marked as a mark of stories always marks them. A mark of more
        than CHOSEN_STORIES_LIMIT team stories is not a bulk read: all of its stories are in others, and finish()
        answers why it keeps no undo. The owner's subscriptions to the sites are read in one query, two for a
        teammate."""
        team_hashes = list(
            dict.fromkeys(story_hash for story_hash in story_hashes if accounts.reads_with_team(story_hash))
        )
        if not team_hashes:
            return None
        bulk = cls(accounts, TeamReadUndo.KIND_READ_STORIES)
        if len(team_hashes) > CHOSEN_STORIES_LIMIT:
            bulk.refusal = "too_many_stories"
            bulk.others = list(story_hashes)
            return bulk
        sites = list(dict.fromkeys(map(_feed_id, team_hashes)))
        bulk.subs = {sub.feed_id: sub for sub in accounts.subscriptions(feed_ids=sites, select_feed=True)}
        bulk.stories = [story_hash for story_hash in team_hashes if _feed_id(story_hash) in bulk.subs]
        chosen = set(bulk.stories)
        bulk.others = [story_hash for story_hash in story_hashes if story_hash not in chosen]
        return bulk

    def mark_stories_read(self):
        """The team stories of a mark of chosen stories (chosen_stories) marked read on the owner's account as one bulk
        read: each site's stories in one step (MARK_STORIES_READ), which adds them to the site's read sets, takes out
        a Premium Archive owner's manual unreads of them and answers what it took out, and then everyone who reads the
        site is told of each. A bulk read is nobody's reading of each story, as a mark of a whole site is, so it
        records no reader of any and adds none to anyone's "Read stories" list; finish() makes it the person's last
        read of each site it changed. A story a friend of the person shared is read under that friend's blurblog for
        the person, on their own account, as apps/reader/models.py RUserStory.mark_story_hashes_read reads it, and
        friend_ids names those friends for the view to recount the person's subscriptions to their blurblogs.

        Kept to undo, site by site, are the stories it turned from unread to read: one it added to the site's read set
        that is no older than where the owner's unread stories of the site start (apps/reader/models.py
        UnreadWindow.read_date, the start UserSubscription.story_hashes reads unread stories from), and one whose
        manual unread it took out, with the score it took out. A story read before, in the read set, older than that
        start or no longer among the site's stories, isn't. Four round trips, however many stories and sites: the
        friends' shares, the check that the step's script is loaded (and its load, once for each Redis server), the
        read state, and the messages. The feed ids of the sites marked."""
        if not self.stories:
            return []
        user_id, owner_id = self.accounts.user_id, self.accounts.owner_id
        by_site = {}
        for story_hash in self.stories:
            by_site.setdefault(_feed_id(story_hash), []).append(story_hash)

        social = redis.Redis(connection_pool=settings.REDIS_POOL).pipeline(transaction=False)
        for story_hash in self.stories:
            social.sinter("S:%s" % story_hash, "F:%s:F" % user_id)
        friend_reads = {}
        for story_hash, friend_ids in zip(self.stories, social.execute()):
            for friend_id in friend_ids:
                friend_reads.setdefault(int(friend_id), []).append(story_hash)

        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        pipeline = r.pipeline()
        mark = pipeline.register_script(MARK_STORIES_READ)
        expiries = {}
        for feed_id, story_hashes in by_site.items():
            sub = self.subs[feed_id]
            expiries[feed_id] = sub.feed.days_of_story_hashes * 24 * 60 * 60
            mark(
                keys=[
                    "RS:%s:%s" % (owner_id, feed_id),
                    "RS:%s" % owner_id,
                    "uU:%s:%s" % (owner_id, feed_id),
                    "uU:%s" % owner_id,
                    "zF:%s" % feed_id,
                ],
                args=[expiries[feed_id], "1" if UnreadWindow.of(sub.user).is_archive else "0", *story_hashes],
                client=pipeline,
            )
        for friend_id, story_hashes in friend_reads.items():
            friend_read_key = "RS:%s:B:%s" % (user_id, friend_id)
            pipeline.sadd(friend_read_key, *story_hashes)
            pipeline.expire(
                friend_read_key, max(expiries[_feed_id(story_hash)] for story_hash in story_hashes)
            )
        marked_sites = pipeline.execute()[: len(by_site)]
        self.friend_ids = sorted(friend_reads)

        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pipeline(transaction=False)
        for feed_id, story_hashes in by_site.items():
            for channel in self.accounts.read_channels([feed_id]):
                for story_hash in story_hashes:
                    ps.publish(channel, "story:read:%s" % story_hash)
        ps.execute()

        for (feed_id, story_hashes), marked in zip(by_site.items(), marked_sites):
            sub = self.subs[feed_id]
            unread_from = UnreadWindow.of(sub.user).read_date(sub)
            read, unreads = [], []
            for index, story_hash in enumerate(story_hashes):
                added, story_date, unread_date = marked[index * 3 : index * 3 + 3]
                if unread_date:
                    read.append(story_hash)
                    unreads.append([story_hash, float(unread_date)])
                elif added and story_date and float(story_date) >= unread_from:
                    read.append(story_hash)
            if read:
                self.record(sub, self.dates(sub), read=read, unreads=unreads)
        return list(by_site)

    @staticmethod
    def dates(sub):
        """The subscription's read dates (UserSubscription.READ_DATES) as an undo keeps them."""
        return _iso_dates(getattr(sub, read_date) for read_date in UserSubscription.READ_DATES)

    def mark_read(self, sub, cutoff_date=None):
        """The site marked read up to cutoff_date or its latest story, its read date moved forward only
        (UserSubscription.mark_feed_read)."""
        removed_unreads, replaced = [], []
        marked_read = sub.mark_feed_read(
            cutoff_date=cutoff_date,
            force=True,
            forward_only=True,
            removed_unreads=removed_unreads,
            replaced_dates=replaced,
        )
        # reads.py: when the dates didn't move, sub holds them as the row has them now.
        self.record(sub, _iso_dates(replaced) if replaced else self.dates(sub), unreads=removed_unreads)
        return marked_read

    def mark_newer_read(self, sub, cutoff_date):
        """The site's unread stories newer than cutoff_date marked read one by one."""
        before = self.dates(sub)
        data = sub.mark_newer_stories_read(cutoff_date=cutoff_date, accounts=self.accounts)
        if data:
            self.record(sub, before, read=data["payload"])
        return data

    def mark_read_since(self, sub, read_date):
        """mark_all_as_read with days: the site's read date moved forward to read_date, never back, and the manual
        unreads older than it of a Premium Archive owner cleared, as apps/reader/views.py does for a site of one's
        own."""
        replaced = sub.replace_read_dates(
            lambda row: row.mark_read_date < read_date, mark_read_date=read_date, needs_unread_recalc=True
        )
        if not replaced:
            return False
        removed_unreads = []
        if sub.user.profile.is_archive:
            removed_unreads = RUserUnreadStory.clear_until(
                sub.user_id, sub.feed_id, int(read_date.strftime("%s"))
            )
        self.record(sub, _iso_dates(replaced), unreads=removed_unreads)
        return True

    def mark_days_unread(self, feed_id, cutoff_date, now):
        """UserSubscription.mark_stories_as_unread for a team site: its stories since cutoff_date unread on the
        owner's account, and its read date moved back to cutoff_date. The person's own "Read stories" list loses
        them, as anyone's does. How many stories it marked."""
        sub = self.accounts.subscription(feed_id)
        stories = list(
            MStory.objects(story_feed_id=feed_id, story_date__gte=cutoff_date, story_date__lte=now).only(
                "story_hash", "story_date"
            )
        )
        if not sub or not stories:
            return 0
        owner_id, profile = sub.user_id, sub.user.profile
        expiry = Feed.days_of_story_hashes_for_feed(feed_id) * 24 * 60 * 60
        all_read_key, feed_read_key = "RS:%s" % owner_id, "RS:%s:%s" % (owner_id, feed_id)
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        pipeline = r.pipeline()
        # reads.py: which pipeline result says whether a story was read, and whether its manual unread is new.
        unmarked, manual = [], []
        for story in stories:
            pipeline.srem(all_read_key, story.story_hash)
            unmarked.append((len(pipeline), story.story_hash))
            pipeline.srem(feed_read_key, story.story_hash)
            pipeline.lrem("lRS:%s" % self.accounts.user_id, 1, story.story_hash)
            if profile.is_archive and story.story_date < profile.unread_cutoff:
                RUserUnreadStory.mark_unread(owner_id, story.story_hash, story.story_date, r=pipeline)
                manual.append((len(pipeline) - 1, story.story_hash))
        pipeline.expire(all_read_key, expiry)
        pipeline.expire(feed_read_key, expiry)
        results = pipeline.execute()

        UserSubscription.objects.filter(pk=sub.pk).update(needs_unread_recalc=True)
        replaced = sub.replace_read_dates(
            lambda row: row.mark_read_date > cutoff_date, mark_read_date=cutoff_date
        )
        self.record(
            sub,
            _iso_dates(replaced) if replaced else self.dates(sub),
            unread=[story_hash for index, story_hash in unmarked if results[index]],
            added_unreads=[story_hash for index, story_hash in manual if results[index]],
        )
        return len(stories)

    def record(self, sub, before, unreads=(), read=(), unread=(), added_unreads=()):
        """Keep what changed on one site, if anything did."""
        after = sub.mark_read_date.isoformat()
        if after == before[0] and not (unreads or read or unread or added_unreads):
            return
        change = {"from": before, "to": after}
        for name, values in (
            ("unreads", unreads),
            ("read", read),
            ("unread", unread),
            ("added_unreads", added_unreads),
        ):
            if values:
                change[name] = list(values)
        self.changes[str(sub.feed_id)] = change
        self.titles[sub.feed_id] = sub.user_title or sub.feed.feed_title

    def finish(self):
        """Write the undo record and the activity entry, and tell every teammate who reads the sites that changed.
        A mark as read is the last read of each site it changed whose reads the team sees, by the person who made it,
        as Coverage shows it, and the undo record keeps the last reads it replaced. {"team_undo_id", "teammates": how
        many were told} for the response, or {} when no site changed. A mark of chosen stories also counts the stories
        it keeps in its activity entry, and one of too many to keep answers {"team_undo_reason": "too_many_stories",
        "team_undo_limit": CHOSEN_STORIES_LIMIT} and writes nothing."""
        if self.refusal:
            return {"team_undo_reason": self.refusal, "team_undo_limit": CHOSEN_STORIES_LIMIT}
        if not self.changes:
            return {}
        accounts = self.accounts
        now = datetime.datetime.now()
        feed_ids = [int(feed_id) for feed_id in self.changes]
        read_feed_ids = [feed_id for feed_id in feed_ids if accounts.records_reads(feed_id)]
        if self.kind != TeamReadUndo.KIND_UNREAD_DAYS and read_feed_ids:
            replaced = replace_last_reads(accounts.team_id, accounts.user_id, read_feed_ids, read_time())
            for feed_id, last_read in replaced.items():
                self.changes[feed_id]["last_read"] = last_read
        undo = TeamReadUndo.objects.create(
            team_id=accounts.team_id,
            actor_id=accounts.user_id,
            kind=self.kind,
            changes=self.changes,
            expire_date=now + datetime.timedelta(days=TeamReadUndo.KEEP_DAYS),
        )
        teammates = accounts.teammates_reading(feed_ids)
        details = {"undo_id": undo.pk, "kind": self.kind, "sites": len(feed_ids), "teammates": len(teammates)}
        if len(feed_ids) == 1:
            details["feed_title"] = self.titles[feed_ids[0]]
        if self.days:
            details["days"] = self.days
        if self.kind == TeamReadUndo.KIND_UNREAD_DAYS:
            TeamActivity.log(accounts.team, accounts.user, "sites_marked_unread", **details)
        elif self.kind == TeamReadUndo.KIND_READ_STORIES:
            details["stories"] = sum(len(change["read"]) for change in self.changes.values())
            TeamActivity.log(accounts.team, accounts.user, "stories_marked_read", **details)
        else:
            TeamActivity.log(accounts.team, accounts.user, "sites_marked_read", **details)
        publish_sites_changed(teammates)
        return {"team_undo_id": undo.pk, "teammates": len(teammates)}


def publish_sites_changed(usernames_sites):
    """Tell each username that these sites' read state changed: feed:<id> for one site, refresh:<ids> for up to
    REFRESH_LIMIT, and reload:feeds past that, as every app already handles."""
    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    for username, feed_ids in usernames_sites.items():
        if len(feed_ids) == 1:
            message = "feed:%s" % feed_ids[0]
        elif len(feed_ids) <= REFRESH_LIMIT:
            message = "refresh:%s" % ",".join(str(feed_id) for feed_id in feed_ids)
        else:
            message = "reload:feeds"
        ps.publish(username, message)


def undo_refusal(undo, now):
    """Why this bulk change can't be undone, or None. Anyone holding a seat on the team can undo it, whoever made
    it, until it is undone or KEEP_DAYS have passed."""
    if undo.undone_date:
        return "already_undone"
    if undo.expire_date <= now:
        return "undo_expired"
    return None


def undo_bulk_read(undo, membership, user):
    """Put back what a bulk read or unread of team sites changed, on the owner's subscriptions, for the sites still in
    the team's folders whose read date nothing has moved since. A story read since stays read, and a manual unread
    comes back only if its story wasn't read since. Everyone who reads a site put back is told. (None, [feed ids put
    back], [feed ids left as they are]), or (refusal reason, [], []).

    Each site is finished in a transaction of its own (_undo_site), so an undo that fails partway, a Redis timeout on
    one site, keeps the sites it finished, and the next Undo finishes the rest. Only the undo that finishes the last
    site marks the change undone, writes the activity entry and tells the team, so when two people press Undo at the
    same moment each site is put back once and one of them is told it was already undone."""
    now = datetime.datetime.now()
    refusal = undo_refusal(undo, now)
    if refusal:
        return refusal, [], []
    team = membership.team
    for feed_id in sorted(undo.changes, key=int):
        refusal = _undo_site(undo, team.pk, feed_id, now)
        if refusal:
            return refusal, [], []

    with transaction.atomic():
        if not TeamReadUndo.objects.filter(pk=undo.pk, undone_date__isnull=True).update(
            undone_date=now, undone_by_id=user.pk
        ):
            return "already_undone", [], []
        undone_sites = TeamReadUndo.objects.values_list("undone_sites", flat=True).get(pk=undo.pk) or {}
        restored = sorted(int(feed_id) for feed_id, put_back in undone_sites.items() if put_back)
        left = sorted(int(feed_id) for feed_id, put_back in undone_sites.items() if not put_back)
        details = {"undo_id": undo.pk, "kind": undo.kind, "sites": len(restored), "left": len(left)}
        if len(restored) == 1:
            sub = UserSubscription.objects.filter(user_id=team.state_holder_id, feed_id=restored[0]).first()
            if sub:
                details["feed_title"] = sub.user_title or sub.feed.feed_title
        TeamActivity.log(team, user, "sites_read_undone", **details)

    if restored:
        site_map = team_site_map(team)
        usernames_sites = {}
        for feed_id in restored:
            for user_id in site_map["readers"].get(feed_id, ()):
                if user_id in site_map["usernames"]:
                    usernames_sites.setdefault(site_map["usernames"][user_id], []).append(feed_id)
        # reads.py: whoever pressed Undo is told of the sites put back that they see, those whose read state isn't
        # the team's for them included, and never of one in a folder they can't see.
        seen = [feed_id for feed_id in restored if user.pk in site_map["viewers"].get(feed_id, ())]
        if seen:
            usernames_sites.setdefault(user.username, seen)
        publish_sites_changed(usernames_sites)
    return None, restored, left


def _undo_site(undo, team_id, feed_id, now):
    """One site of an undo, feed_id as its changes name it, in a transaction of its own under the team row lock. A
    site leaves the team's folders under that lock (apps/team/sites.py lock_folder_change), and every step of every
    undo takes it, so nobody else changes whether the site is the team's or finishes this site meanwhile. Unless an
    undo finished it already, the site is put back if the team still holds it and _put_back finds nothing moved its
    read date since, or else left as it is, and the undo keeps which in undone_sites. A failure rolls back the
    site's dates and that record, so the next Undo does the whole site again, and _put_back's Redis writes, sent as
    one transaction, write the same thing when sent again. A refusal reason when the undo or the team is gone, else
    None.

    undo is the TeamReadUndo as undo_bulk_read read it. What a change did to each site is written once, when it is
    made, so the site's change comes from it, and under the lock only whether the undo still exists and the sites
    finished so far are read again, never every site's changes once a site."""
    with transaction.atomic():
        team = Team.objects.select_for_update().filter(pk=team_id).first()
        finished = list(TeamReadUndo.objects.filter(pk=undo.pk).values_list("undone_sites", flat=True)[:1])
        if not team or not finished:
            return "undo_not_found"
        undone_sites = finished[0] or {}
        if feed_id in undone_sites:
            return None
        still_the_teams = TeamFeed.objects.filter(team_id=team_id, feed_id=int(feed_id)).exists()
        undone_sites[feed_id] = still_the_teams and _put_back(
            undo, team.state_holder_id, int(feed_id), undo.changes[feed_id], now
        )
        TeamReadUndo.objects.filter(pk=undo.pk).update(undone_sites=undone_sites)
    return None


def _put_back(undo, owner_id, feed_id, change, now):
    """One site of an undo, if nothing has moved its read date since the change: its dates back as they were, the
    stories the change marked read unread again and those it marked unread read again, and its manual unreads as they
    were, but for stories read since: one in the read state now that a manual unread named, or one the change marked
    read whose latest read by anyone on the team (LATEST_READ_FIELD) is at or after the change was made, which a
    read of a story already read moves too. A manual unread the change cleared of a story it also marked read, as a
    mark of chosen stories clears one, goes by that story's latest read. The last reads a mark as read replaced come
    back unless someone has read the site since (put_back_last_read)."""
    mark_read_date, oldest_unread_story_date, _ = map(_date, change["from"])
    if not UserSubscription.objects.filter(
        user_id=owner_id, feed_id=feed_id, mark_read_date=_date(change["to"])
    ).update(
        mark_read_date=mark_read_date,
        oldest_unread_story_date=oldest_unread_story_date,
        # reads.py: a recount already under way then sees the row changed and leaves its counts unwritten
        # (UserSubscription.calculate_feed_scores).
        last_read_date=now,
        needs_unread_recalc=True,
    ):
        return False

    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    all_read_key, feed_read_key = "RS:%s" % owner_id, "RS:%s:%s" % (owner_id, feed_id)
    unreads, marked_read = change.get("unreads", []), change.get("read", [])
    unread_read_since, marked_read_since = [], []
    if unreads or marked_read:
        pipeline = r.pipeline()
        for story_hash, _ in unreads:
            pipeline.sismember(feed_read_key, story_hash)
        for story_hash in marked_read:
            pipeline.hget(receipts_key(undo.team_id, story_hash), LATEST_READ_FIELD)
        results = pipeline.execute()
        unread_read_since = results[: len(unreads)]
        made_at = int(undo.created_date.strftime("%s"))
        marked_read_since = [int(latest or 0) >= made_at for latest in results[len(unreads) :]]
    # reads.py: a manual unread of a story the change also marked read, as a mark of chosen stories clears it, is in
    # the read set because of the change, so it comes back with that story, unless the story was read since.
    read_again = dict(zip(marked_read, marked_read_since))
    pipeline = r.pipeline()
    for (story_hash, score), was_read in zip(unreads, unread_read_since):
        if not read_again.get(story_hash, was_read):
            pipeline.zadd("uU:%s:%s" % (owner_id, feed_id), {story_hash: score})
            pipeline.zadd("uU:%s" % owner_id, {story_hash: score})
    for story_hash, was_read in zip(marked_read, marked_read_since):
        if not was_read:
            pipeline.srem(all_read_key, story_hash)
            pipeline.srem(feed_read_key, story_hash)
    unread = change.get("unread", [])
    for story_hash in unread:
        pipeline.sadd(all_read_key, story_hash)
        pipeline.sadd(feed_read_key, story_hash)
    if unread:
        expiry = Feed.days_of_story_hashes_for_feed(feed_id) * 24 * 60 * 60
        pipeline.expire(all_read_key, expiry)
        pipeline.expire(feed_read_key, expiry)
    for story_hash in change.get("added_unreads", []):
        pipeline.zrem("uU:%s:%s" % (owner_id, feed_id), story_hash)
        pipeline.zrem("uU:%s" % owner_id, story_hash)
    if change.get("last_read"):
        put_back_last_read(pipeline, undo.team_id, feed_id, change["last_read"])
    pipeline.execute()
    return True


# reads.py: the activities of bulk changes and of their undoing, which are all a member's Activity tab lists
# (apps/team/views.py activity).
BULK_ACTIONS = UNDOABLE_ACTIONS + ("sites_read_undone",)
# reads.py: of the feed ids a teammate sees, how many a bulk change changed, and how many its undo put back ("true")
# or left as they were ("false"), counted by Postgres from the record's own keys, so nothing it changed is fetched.
SEEN_CHANGED_SQL = (
    'SELECT count(*) FROM unnest(%s::text[]) AS feed_id WHERE "team_teamreadundo"."changes" ? feed_id'
)
SEEN_UNDONE_SQL = (
    "SELECT count(*) FROM unnest(%s::text[]) AS feed_id "
    'WHERE ("team_teamreadundo"."undone_sites" ->> feed_id) = %s'
)
# reads.py: and how many stories it keeps for those sites ("read"), for a mark of chosen stories, which counts them.
SEEN_STORIES_SQL = (
    'SELECT coalesce(sum(jsonb_array_length("team_teamreadundo"."changes" -> feed_id -> \'read\')), 0) '
    'FROM unnest(%s::text[]) AS feed_id WHERE "team_teamreadundo"."changes" ? feed_id'
)


def sites_seen_by(membership):
    """The team's sites a teammate sees in the team's folders and those they don't, as two sets of feed ids
    (apps/team/folders.py team_site_map)."""
    viewers = team_site_map(membership.team)["viewers"]
    seen = {feed_id for feed_id, user_ids in viewers.items() if membership.user_id in user_ids}
    return seen, set(viewers) - seen


def bulk_changes_seen_by(membership):
    """{undo id: (sites it changed, sites its undo put back, sites its undo left as they were, stories it keeps)} for
    the team's bulk changes still kept that changed a site this teammate sees, each counting only the sites they see
    and their stories. A change of sites they can't see isn't listed, nor one that ran out and was deleted, since
    nothing else says which sites it changed."""
    seen = sorted(str(feed_id) for feed_id in sites_seen_by(membership)[0])
    if not seen:
        return {}
    undos = (
        TeamReadUndo.objects.filter(team_id=membership.team_id, changes__has_any_keys=seen)
        .annotate(
            seen_sites=RawSQL(SEEN_CHANGED_SQL, (seen,)),
            seen_put_back=RawSQL(SEEN_UNDONE_SQL, (seen, "true")),
            seen_left=RawSQL(SEEN_UNDONE_SQL, (seen, "false")),
            seen_stories=RawSQL(SEEN_STORIES_SQL, (seen,)),
        )
        .values_list("pk", "seen_sites", "seen_put_back", "seen_left", "seen_stories")
    )
    return {pk: (sites, put_back, left, stories) for pk, sites, put_back, left, stories in undos}


def as_seen_by_member(entry, seen_counts):
    """An Activity entry of a bulk change (BULK_ACTIONS) as a teammate who sees only some of the team's sites reads
    it, given the change's counts from bulk_changes_seen_by: it counts only the sites they see and, for a mark of
    chosen stories, only their stories, and names its one site only when that is one of them."""
    sites, put_back, left, stories = seen_counts
    details = dict(entry["details"])
    if entry["action"] == "sites_read_undone":
        shown, details["left"] = put_back, left
    else:
        shown = sites
    if "stories" in details:
        details["stories"] = stories
    if shown != details.get("sites"):
        details.pop("feed_title", None)
    details["sites"] = shown
    return dict(entry, details=details)
