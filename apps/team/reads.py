"""Marking team sites read and unread: who on the team read each story and when, the team's last read of each site,
and the undo record of a bulk read or unread of team sites.

A team site's read state is its owner's (apps/team/accounts.py read_user_id), so whoever on the team marks one of its
stories read or unread marks it for everyone who reads the site there. On a site whose reads the team sees, one in a
shared or read receipts folder, each story read records who read it and when: TR:{team}:{story hash} holds
{user id: when they first read it} for RECEIPT_SECONDS, and TL:{team} holds {feed id: "<user id>:<when>"}, the last
read of each site, for the coverage view. Both are written in the pipeline that writes the read state.

A bulk read or unread of team sites (TeamBulkRead) changes the owner's subscriptions. A mark as read moves each
site's read date forward only. What it changed is kept in a TeamReadUndo for TeamReadUndo.KEEP_DAYS, so the person
who made it, the owner or a manager can put it back (undo_bulk_read), and each is a TeamActivity entry the Activity
tab can offer Undo from. Every teammate who reads the sites is told, whether or not their app could ask first."""

import datetime
import time

import redis
from django.conf import settings

from apps.reader.models import RUserUnreadStory, UserSubscription
from apps.rss_feeds.models import Feed, MStory
from apps.team.folders import team_site_map
from apps.team.models import TeamActivity, TeamReadUndo

RECEIPT_SECONDS = 30 * 24 * 60 * 60
# reads.py: past this many sites a teammate is told to reload their feed list rather than to refresh each site.
REFRESH_LIMIT = 100

# reads.py: the activities of bulk changes, which the Activity tab can offer Undo from (apps/team/views.py activity).
# Each has its sentence in media/js/newsblur/reader/reader_team.js activity_message.
UNDOABLE_ACTIONS = ("sites_marked_read", "sites_marked_unread")


def receipts_key(team_id, story_hash):
    return "TR:%s:%s" % (team_id, story_hash)


def last_reads_key(team_id):
    return "TL:%s" % team_id


def write_team_reads(pipeline, team_id, user_id, story_hashes, last_read=True, now=None):
    """Into a pipeline: user_id read these stories now. A story keeps each teammate's first read, and unless last_read
    is false each site's last read becomes this one."""
    now = int(now if now is not None else time.time())
    feed_ids = []
    for story_hash in story_hashes:
        key = receipts_key(team_id, story_hash)
        pipeline.hsetnx(key, user_id, now)
        pipeline.expire(key, RECEIPT_SECONDS)
        feed_id = story_hash.split(":")[0]
        if feed_id not in feed_ids:
            feed_ids.append(feed_id)
    if last_read:
        for feed_id in feed_ids:
            pipeline.hset(last_reads_key(team_id), feed_id, "%s:%s" % (user_id, now))


def team_reads(team_id, story_hashes):
    """{story hash: [[user id, Unix time], ...]}: who on the team read each story and when, first reader first. One
    Redis round trip."""
    pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline()
    for story_hash in story_hashes:
        pipeline.hgetall(receipts_key(team_id, story_hash))
    return {
        story_hash: sorted(
            ([int(user_id), int(when)] for user_id, when in receipts.items()),
            key=lambda read: (read[1], read[0]),
        )
        for story_hash, receipts in zip(story_hashes, pipeline.execute())
    }


def last_reads(team_id):
    """{feed id: (user id, Unix time)}: who last read each team site and when."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    return {
        int(feed_id): tuple(int(part) for part in value.split(":"))
        for feed_id, value in r.hgetall(last_reads_key(team_id)).items()
    }


def _date(value):
    return datetime.datetime.fromisoformat(value)


class TeamBulkRead:
    """One request's bulk read or unread of team sites, made on the owner's subscriptions for the person accounts
    (apps/team/accounts.py TeamAccounts) is for. Each site it changes is kept with what it takes to put it back, and
    finish() writes the undo record and the activity entry and tells every teammate who reads those sites."""

    def __init__(self, accounts, kind, days=None):
        self.accounts = accounts
        self.kind = kind
        self.days = days
        self.changes = {}
        self.titles = {}

    @classmethod
    def unread_days(cls, accounts, days):
        return cls(accounts, TeamReadUndo.KIND_UNREAD_DAYS, days=days)

    @staticmethod
    def dates(sub):
        return [
            sub.mark_read_date.isoformat(),
            sub.oldest_unread_story_date.isoformat(),
            sub.last_read_date.isoformat(),
        ]

    def mark_read(self, sub, cutoff_date=None):
        """The site marked read up to cutoff_date or its latest story, its read date moved forward only
        (UserSubscription.mark_feed_read)."""
        before = self.dates(sub)
        removed_unreads = []
        marked_read = sub.mark_feed_read(
            cutoff_date=cutoff_date, force=True, forward_only=True, removed_unreads=removed_unreads
        )
        self.record(sub, before, unreads=removed_unreads)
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
        if not sub.mark_read_date < read_date:
            return False
        before = self.dates(sub)
        moved = UserSubscription.objects.filter(pk=sub.pk, mark_read_date__lt=read_date).update(
            mark_read_date=read_date, needs_unread_recalc=True
        )
        if not moved:
            return False
        sub.mark_read_date = read_date
        removed_unreads = []
        if sub.user.profile.is_archive:
            removed_unreads = self.clear_manual_unreads(sub, int(read_date.strftime("%s")))
        self.record(sub, before, unreads=removed_unreads)
        return True

    @staticmethod
    def clear_manual_unreads(sub, cutoff_ts):
        """Clear the site's manual unreads up to cutoff_ts on its own key and the account's, giving back
        [[story hash, score], ...] of each."""
        r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
        feed_key = "uU:%s:%s" % (sub.user_id, sub.feed_id)
        removed = r.zrangebyscore(feed_key, 0, cutoff_ts, withscores=True)
        if removed:
            pipeline = r.pipeline()
            pipeline.zremrangebyscore(feed_key, 0, cutoff_ts)
            for story_hash, _ in removed:
                pipeline.zrem("uU:%s" % sub.user_id, story_hash)
            pipeline.execute()
        return [[story_hash, score] for story_hash, score in removed]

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

        before = self.dates(sub)
        UserSubscription.objects.filter(pk=sub.pk).update(needs_unread_recalc=True)
        if sub.mark_read_date > cutoff_date and UserSubscription.objects.filter(
            pk=sub.pk, mark_read_date__gt=cutoff_date
        ).update(mark_read_date=cutoff_date):
            sub.mark_read_date = cutoff_date
        self.record(
            sub,
            before,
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
        {"team_undo_id", "teammates": how many were told} for the response, or {} when no site changed."""
        if not self.changes:
            return {}
        accounts = self.accounts
        now = datetime.datetime.now()
        feed_ids = [int(feed_id) for feed_id in self.changes]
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


def undo_refusal(undo, membership, now):
    """Why this member can't undo this bulk change, or None. The person who made it, the owner and managers can,
    until it is undone or KEEP_DAYS have passed."""
    if undo.actor_id != membership.user_id and not membership.is_manager:
        return "not_allowed"
    if undo.undone_date:
        return "already_undone"
    if undo.expire_date <= now:
        return "undo_expired"
    return None


def undo_bulk_read(undo, membership, user):
    """Put back what a bulk read or unread of team sites changed, on the owner's subscriptions, for the sites whose
    read date nothing has moved since. A story read since stays read, and a manual unread comes back only if its
    story wasn't read since. Everyone who reads a site put back is told. (None, [feed ids put back], [feed ids left
    as they are]), or (refusal reason, [], [])."""
    now = datetime.datetime.now()
    refusal = undo_refusal(undo, membership, now)
    if refusal:
        return refusal, [], []
    # reads.py: claimed in one conditional update, so the same change is never put back twice.
    claimed = TeamReadUndo.objects.filter(pk=undo.pk, undone_date__isnull=True, expire_date__gt=now).update(
        undone_date=now, undone_by_id=user.pk
    )
    if not claimed:
        return "already_undone", [], []

    team = membership.team
    restored, left = [], []
    for feed_id, change in undo.changes.items():
        (restored if _put_back(undo, team.owner_id, int(feed_id), change, now) else left).append(int(feed_id))

    if restored:
        site_map = team_site_map(team)
        usernames_sites = {}
        for feed_id in restored:
            for user_id in site_map["readers"].get(feed_id, ()):
                if user_id in site_map["usernames"]:
                    usernames_sites.setdefault(site_map["usernames"][user_id], []).append(feed_id)
        usernames_sites.setdefault(user.username, list(restored))
        publish_sites_changed(usernames_sites)
    details = {"undo_id": undo.pk, "kind": undo.kind, "sites": len(restored), "left": len(left)}
    if len(restored) == 1:
        sub = UserSubscription.objects.filter(user_id=team.owner_id, feed_id=restored[0]).first()
        if sub:
            details["feed_title"] = sub.user_title or sub.feed.feed_title
    TeamActivity.log(team, user, "sites_read_undone", **details)
    return None, restored, left


def _put_back(undo, owner_id, feed_id, change, now):
    """One site of an undo, if nothing has moved its read date since the change: its dates back as they were, the
    stories the change marked read unread again and those it marked unread read again, and its manual unreads as they
    were, but for stories read since: one in the read state now that a manual unread named, or one the change marked
    read that a teammate has read since (a read of a story already read is kept only as who read it)."""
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
            pipeline.hgetall(receipts_key(undo.team_id, story_hash))
        results = pipeline.execute()
        unread_read_since = results[: len(unreads)]
        made_at = int(undo.created_date.strftime("%s"))
        marked_read_since = [
            any(int(when) >= made_at for when in receipts.values()) for receipts in results[len(unreads) :]
        ]
    pipeline = r.pipeline()
    for (story_hash, score), was_read in zip(unreads, unread_read_since):
        if not was_read:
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
    pipeline.execute()
    return True
