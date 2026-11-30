"""What relevance learns from reading, saving and sharing: each person's signals (apps/relevance/models.py
MRelevanceSignal) under the profile that ranks the story's site for them (apps/relevance/access.py
relevance_profile_for), their own for their own sites and their team's for a team site in a folder they see.

Reading arrives with the reading times clients send to mark_story_hashes_as_read (apps/reader/views.py). note_reads
notes each read of MIN_READ_TIME_SECONDS or more for the profile that ranks its site, when that profile's account uses
relevance, in a Redis list per profile (RLVe), written in one pipeline for the whole request, with the profile added
to the set of profiles with reads waiting (RLVw). The request asks no database anything for it: whether the person
reads each site is asked when the list is drained.

collect_signals turns a profile's waiting reads into signals and mirrors its people's saves and shares, under a lease
so only one collection of a profile runs at a time. A story opened for MIN_READ_TIME_SECONDS or more is an open and
one read for GOOD_READ_TIME_SECONDS or more a read, and each person and story counts once under a profile, as the
longest of their reads: a longer read raises the signal, turning an open into a read, and a shorter one changes
nothing, so going through the same reads again changes nothing either. A drain renames the waiting list before it
reads it, so reads noted meanwhile wait in a new list, and deletes the renamed list only once its signals are written,
so a drain stopped half way leaves that list for the next one to finish. A drain keeps only the reads on sites their
person reads as it runs: one they follow, for their own profile, and for a team's, a site in a team folder they see
while they hold a seat on it. Saves and shares of the last SIGNAL_DAYS days are mirrored as save and share signals and
removed when the save or share goes. A signal its person removed stays removed (excluded) whatever is read, saved or
mirrored again."""

import contextlib
import datetime
import time
from collections import Counter, defaultdict

import redis
from django.contrib.auth.models import User
from pymongo import DeleteOne, UpdateOne
from redis.exceptions import LockError

from apps.reader.models import UserSubscription
from apps.relevance.access import has_relevance, relevance_profile_for
from apps.relevance.models import (
    SCOPE_PERSONAL,
    SIGNAL_DAYS,
    SIGNAL_OPEN,
    SIGNAL_READ,
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    WAITING_PROFILES_KEY,
    MRelevanceSignal,
    drain_lease_key,
    draining_reads_key,
    profile_member,
    relevance_accounts_among,
    relevance_redis,
    team_id_of_scope,
    waiting_reads_key,
)
from apps.rss_feeds.models import MStarredStory, MStory
from apps.social.models import MSharedStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import feed_id_of
from apps.team.folders import team_site_map
from apps.team.models import Team, TeamMember

# signals.py: the most reads a profile keeps waiting, newest first, and how long a list nobody drains is kept.
WAITING_READS_CAP = 2000
WAITING_READS_SECONDS = 30 * 24 * 60 * 60
# signals.py: how long a collection's lease lasts if the collection dies holding it. A collection writes a few
# thousand signals at most, in two Mongo round trips per person.
LEASE_SECONDS = 10 * 60
# signals.py: how many lists one drain goes through: one a stopped drain left, the one waiting, and one more that
# filled while those were written. Whatever arrives after waits for the next drain.
DRAIN_ROUNDS = 3

READING_KINDS = (SIGNAL_OPEN, SIGNAL_READ)
MIRRORED = ((SIGNAL_SAVE, MStarredStory, "starred_date"), (SIGNAL_SHARE, MSharedStory, "shared_date"))
MIRRORED_KINDS = tuple(kind for kind, _, _ in MIRRORED)
STORY_FIELDS = ("story_hash", "story_title", "story_permalink", "story_date")


def reading_kind(seconds):
    return SIGNAL_READ if seconds >= RTrendingStory.GOOD_READ_TIME_SECONDS else SIGNAL_OPEN


def note_reads(user, read_times):
    """Note the reads among read_times, {story hash: seconds} as the clients send them, of MIN_READ_TIME_SECONDS or
    more, each for the profile that ranks its site for this person, when that profile's account uses relevance. An
    account without relevance is asked nothing; an account with it pays one Redis command, whether those profiles'
    accounts use relevance, and only when one does, one pipeline that writes every note, and never a query. Whether
    the person reads each site is asked when the notes are drained (_sites_read). Returns whether anything was
    noted."""
    if not read_times or not isinstance(read_times, dict) or not has_relevance(user):
        return False
    seconds_read = {}
    for story_hash, seconds in read_times.items():
        try:
            seconds = int(seconds)
        except (TypeError, ValueError):
            continue
        if seconds >= RTrendingStory.MIN_READ_TIME_SECONDS and MStory.RE_STORY_HASH.fullmatch(
            str(story_hash)
        ):
            seconds_read[story_hash] = min(seconds, RTrendingStory.MAX_READ_TIME_SECONDS)
    if not seconds_read:
        return False

    profiles = {story_hash: relevance_profile_for(user, story_hash) for story_hash in seconds_read}
    using = relevance_accounts_among(key.account_id for key in profiles.values())
    profiles = {story_hash: key for story_hash, key in profiles.items() if key.account_id in using}
    if not profiles:
        return False

    now = int(time.time())
    pipeline = relevance_redis().pipeline()
    for key in sorted(set(profiles.values())):
        waiting = waiting_reads_key(*key)
        pipeline.lpush(
            waiting,
            *[
                "%s|%s|%s|%s" % (story_hash, seconds_read[story_hash], user.pk, now)
                for story_hash in sorted(profiles)
                if profiles[story_hash] == key
            ],
        )
        pipeline.ltrim(waiting, 0, WAITING_READS_CAP - 1)
        pipeline.expire(waiting, WAITING_READS_SECONDS)
        pipeline.sadd(WAITING_PROFILES_KEY, profile_member(*key))
    pipeline.execute()
    return True


@contextlib.contextmanager
def profile_lease(key):
    """Yields whether this collection holds the profile's lease, which only one holds at a time, and gives it back
    after."""
    lease = relevance_redis().lock(drain_lease_key(*key), timeout=LEASE_SECONDS)
    held = lease.acquire(blocking=False)
    try:
        yield held
    finally:
        if held:
            try:
                lease.release()
            except LockError:
                # signals.py: the lease ran out first, and another collection may hold it by now.
                pass


def collect_signals(key):
    """Turn the reads waiting for a profile into signals and mirror its people's saves and shares
    (drain_reads, mirror_saves_and_shares), as one collection. Returns a Counter of what changed, with only the
    counts above zero: notes read, reads dropped (from people no longer on the team), reads added and raised, saves
    and shares added and removed, and empty when nothing did. None when another collection of the profile holds its
    lease, which does the same work."""
    with profile_lease(key) as held:
        if not held:
            return None
        return +(_drain(key) + _mirror(key))


def drain_reads(key):
    """Turn the reads waiting for a profile into signals. Returns a Counter of what changed, or None when another
    collection of the profile holds its lease."""
    with profile_lease(key) as held:
        if not held:
            return None
        return +_drain(key)


def mirror_saves_and_shares(key):
    """Mirror the saves and shares of a profile's people into signals. Returns a Counter of what changed, or None when
    another collection of the profile holds its lease."""
    with profile_lease(key) as held:
        if not held:
            return None
        return +_mirror(key)


def _drain(key):
    r = relevance_redis()
    waiting, draining = waiting_reads_key(*key), draining_reads_key(*key)
    changes = Counter()
    for _ in range(DRAIN_ROUNDS):
        if not r.exists(draining):
            try:
                r.rename(waiting, draining)
            except redis.ResponseError:
                # signals.py: nothing is waiting.
                break
        changes.update(_write_reads(key, r.lrange(draining, 0, -1)))
        r.delete(draining)

    # signals.py: the profile leaves the set of profiles with reads waiting unless a read was noted since, which put
    # it back or finds its list here.
    member = profile_member(*key)
    r.srem(WAITING_PROFILES_KEY, member)
    if r.exists(waiting, draining):
        r.sadd(WAITING_PROFILES_KEY, member)
    return changes


def _parse_note(note):
    """(story hash, seconds, user id, Unix time) of a noted read, or None for one this code didn't write."""
    try:
        story_hash, seconds, user_id, when = note.split("|")
        return story_hash, int(seconds), int(user_id), int(when)
    except ValueError:
        return None


def _sites_read(key, feed_ids):
    """{user id: the ones of these sites that person reads now} for the people whose reads teach this profile. For a
    person's own profile, the sites they follow, in one query. For a team's, each site's teammates who see it in a
    team folder while they hold a seat (apps/team/folders.py team_site_map), kept under the team's folders_version, so
    a teammate who left, or a folder hidden from them since, keeps nothing."""
    if key.scope == SCOPE_PERSONAL:
        followed = UserSubscription.objects.filter(
            user_id=key.account_id, feed_id__in=sorted(feed_ids)
        ).values_list("feed_id", flat=True)
        return {key.account_id: set(followed)}
    team = Team.objects.filter(pk=team_id_of_scope(key.scope)).first()
    if not team:
        return {}
    viewers = team_site_map(team)["viewers"]
    sites_read = defaultdict(set)
    for feed_id in feed_ids:
        for user_id in viewers.get(feed_id, ()):
            sites_read[user_id].add(feed_id)
    return sites_read


def _stronger(signal, other):
    """Whether one reading signal counts for more than another: a read over an open, then the longer."""
    return (signal.kind == SIGNAL_READ, signal.seconds or 0) > (other.kind == SIGNAL_READ, other.seconds or 0)


def _story_fields(story):
    """What a signal keeps of its story to list it after the story expires, or nothing for a story already gone."""
    if not story:
        return {}
    return {
        "story_title": story.story_title or "",
        "story_permalink": story.story_permalink or "",
        "story_date": story.story_date,
    }


def _write_reads(key, notes):
    changes = Counter(notes=len(notes))
    longest = {}
    for note in notes:
        parsed = _parse_note(note)
        if not parsed or parsed[1] < RTrendingStory.MIN_READ_TIME_SECONDS:
            continue
        story_hash, seconds, user_id, when = parsed
        if (seconds, when) > longest.get((user_id, story_hash), (0, 0)):
            longest[(user_id, story_hash)] = (seconds, when)
    if longest:
        sites_read = _sites_read(key, {feed_id_of(story_hash) for _, story_hash in longest})
        read_now = {
            read: seconds
            for read, seconds in longest.items()
            if feed_id_of(read[1]) in sites_read.get(read[0], ())
        }
        changes["dropped"] += len(longest) - len(read_now)
        longest = read_now
    if not longest:
        return changes

    user_ids = sorted({user_id for user_id, _ in longest})
    story_hashes = sorted({story_hash for _, story_hash in longest})
    signals = {}
    for signal in MRelevanceSignal.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id__in=user_ids,
        story_hash__in=story_hashes,
        kind__in=READING_KINDS,
    ).only("id", "user_id", "story_hash", "kind", "seconds"):
        current = signals.get((signal.user_id, signal.story_hash))
        if not current or _stronger(signal, current):
            signals[(signal.user_id, signal.story_hash)] = signal
    stories = {
        story.story_hash: story for story in MStory.objects(story_hash__in=story_hashes).only(*STORY_FIELDS)
    }

    operations = []
    for (user_id, story_hash), (seconds, when) in sorted(longest.items()):
        date = datetime.datetime.utcfromtimestamp(when)
        kind = reading_kind(seconds)
        signal = signals.get((user_id, story_hash))
        if signal is None:
            operations.append(
                UpdateOne(
                    {
                        "account_id": key.account_id,
                        "scope": key.scope,
                        "user_id": user_id,
                        "story_hash": story_hash,
                        "kind": kind,
                    },
                    {
                        "$setOnInsert": dict(
                            seconds=seconds,
                            date=date,
                            excluded=False,
                            **_story_fields(stories.get(story_hash)),
                        )
                    },
                    upsert=True,
                )
            )
            changes["reads_added"] += 1
        elif seconds > (signal.seconds or 0):
            # signals.py: raised in place, so a signal its person removed stays removed.
            stronger_kind = SIGNAL_READ if SIGNAL_READ in (kind, signal.kind) else SIGNAL_OPEN
            operations.append(
                UpdateOne(
                    {"_id": signal.id},
                    {
                        "$set": dict(
                            kind=stronger_kind,
                            seconds=seconds,
                            date=date,
                            **_story_fields(stories.get(story_hash)),
                        )
                    },
                )
            )
            changes["reads_raised"] += 1
    if operations:
        MRelevanceSignal._get_collection().bulk_write(operations, ordered=False)
    return changes


def _people(key):
    """The people whose saves and shares teach this profile: its own account for a personal profile, and for a team's,
    everyone who holds a seat on that team while it is active."""
    if key.scope == SCOPE_PERSONAL:
        return list(User.objects.filter(pk=key.account_id).select_related("profile"))
    return list(
        User.objects.filter(
            team_memberships__team_id=team_id_of_scope(key.scope),
            team_memberships__team__status=Team.STATUS_ACTIVE,
            team_memberships__status=TeamMember.STATUS_ACTIVE,
        )
        .select_related("profile")
        .order_by("pk")
    )


def _mirror(key):
    changes = Counter()
    since = datetime.datetime.now() - datetime.timedelta(days=SIGNAL_DAYS)
    for user in _people(key):
        # signals.py: an account that left the plan keeps what it taught, untouched, as it keeps its presses.
        if not has_relevance(user):
            continue
        wanted = {}
        for kind, document, date_field in MIRRORED:
            rows = document.objects(user_id=user.pk, **{"%s__gte" % date_field: since}).only(
                date_field, *STORY_FIELDS
            )
            for row in rows:
                # signals.py: a save is the person's own say about their taste, so a save of a site they no longer
                # read, a team site among them, counts for their own profile.
                if row.story_hash and relevance_profile_for(user, row.story_hash) == key:
                    wanted[(row.story_hash, kind)] = (getattr(row, date_field), row)
        kept = {
            (signal.story_hash, signal.kind): signal
            for signal in MRelevanceSignal.objects(
                account_id=key.account_id, scope=key.scope, user_id=user.pk, kind__in=MIRRORED_KINDS
            ).only("id", "story_hash", "kind", "excluded")
        }

        operations = []
        for (story_hash, kind), (date, row) in sorted(wanted.items(), key=lambda item: item[0]):
            if (story_hash, kind) in kept:
                continue
            operations.append(
                UpdateOne(
                    {
                        "account_id": key.account_id,
                        "scope": key.scope,
                        "user_id": user.pk,
                        "story_hash": story_hash,
                        "kind": kind,
                    },
                    {"$setOnInsert": dict(date=date, excluded=False, **_story_fields(row))},
                    upsert=True,
                )
            )
            changes["%ss_added" % kind] += 1
        for (story_hash, kind), signal in sorted(kept.items(), key=lambda item: item[0]):
            # signals.py: a removed save or share stays removed, as long as it lasts, even once the save is gone.
            if (story_hash, kind) not in wanted and not signal.excluded:
                operations.append(DeleteOne({"_id": signal.id, "excluded": {"$ne": True}}))
                changes["%ss_removed" % kind] += 1
        if operations:
            MRelevanceSignal._get_collection().bulk_write(operations, ordered=False)
    return changes
