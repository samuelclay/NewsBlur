"""What relevance learns from reading, saving and sharing: each person's signals (apps/relevance/models.py
MRelevanceSignal) under the profile that ranks the story's site for them (apps/relevance/access.py
relevance_profile_for), their own for their own sites and their team's for a team site in a folder they see.

Reading arrives with the reading times clients send to mark_story_hashes_as_read (apps/reader/views.py). note_reads
notes each read of MIN_READ_TIME_SECONDS or more for the profile that ranks its site, when that profile's account uses
relevance, in a Redis list per profile (RLVe), written in one pipeline for the whole request, with the profile added
to the set of profiles with reads waiting (RLVw). The request asks no database anything for it: whether the person
reads each site is asked when the list is drained. A team's profile learns from reading only in shared and read
receipts folders, where the team records who read what: a read of a site the person gets only in personal folders is
noted for nobody, so it never becomes a signal, now or once the folder stops being personal. Reads noted while a site
taught the team stay the team's when its folder turns personal later, since the drain asks only whether the person
still sees the site.

collect_signals turns a profile's waiting reads into signals and mirrors its people's saves and shares, under a lease
so only one collection of a profile runs at a time. A story opened for MIN_READ_TIME_SECONDS or more is an open and
one read for GOOD_READ_TIME_SECONDS or more a read, and each person and story counts once under a profile, as the
longest of their reads: a longer read raises the signal, turning an open into a read, and a shorter one changes
nothing, so going through the same reads again changes nothing either. A drain renames the waiting list before it
reads it, so reads noted meanwhile wait in a new list, and deletes the renamed list only once its signals are written,
so a drain stopped half way leaves that list for the next one to finish. A drain keeps only the reads on sites their
person reads as it runs: one they follow, for their own profile, and for a team's, a site in a team folder they see
while they hold a seat on it. Saves and shares of the last SIGNAL_DAYS days are mirrored as save and share signals and
removed when the save or share goes. A story saved for a team is kept on the team owner's account (apps/team/saves.py)
and is mirrored as a save of whoever on the team saved it, under the team's profile, never as the owner's own. A signal
its person removed stays removed (excluded) whatever is read, saved or mirrored again. A collection of a team's profile
ends by removing the signals of anyone who holds no seat on the team, so whatever it wrote for someone whose seat ended
while it ran is gone once it finishes.

A profile waits for its collection in RLVw, put there by a read as it is noted and by a save or share added or removed
(note_saves_and_shares). A collection moves it to the set of profiles being collected (RLVc) as it starts and takes
it out only once its drain, mirror and cleanup are done, so a note made meanwhile puts the profile back among those
waiting, and a collection that fails or never finishes leaves it for the next hourly run.

A profile someone reset (apps/relevance/reset.py) learns only from what is done after its reset_date, and a
collection judges everything by it, whatever order it and the reset's own steps run in: it reads reset_date once it
holds its lease, which the reset holds while it replaces the profile; it drops reads noted before it, and mirrors only
saves and shares made after it; a signal dated before it is not there, so it is removed in the same write as the one
that takes its place and never kept as the longer read; and the collection ends by removing any signal dated before
it, which only a collection running while the reset ran, or a reset stopped half way, can have left. That costs two
finds a collection, of the profile's reset_date, one as it begins and one as it ends."""

import contextlib
import datetime
import time
from collections import Counter, defaultdict

import redis
from django.contrib.auth.models import User
from pymongo import DeleteOne, UpdateOne
from redis.exceptions import LockError

from apps.reader.models import UserSubscription
from apps.relevance import metrics
from apps.relevance.access import (
    RelevanceProfileKey,
    has_relevance,
    reading_teaches,
    relevance_profile_for,
)
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    SCOPE_PERSONAL,
    SIGNAL_DAYS,
    SIGNAL_OPEN,
    SIGNAL_READ,
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    WAITING_PROFILES_KEY,
    MRelevanceProfile,
    MRelevanceSignal,
    drain_lease_key,
    draining_reads_key,
    is_team_scope,
    profile_member,
    relevance_accounts_among,
    relevance_redis,
    team_id_of_scope,
    team_scope,
    waiting_reads_key,
)
from apps.rss_feeds.models import MStarredStory, MStory
from apps.social.models import MSharedStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import feed_id_of, site_accounts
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
    more, each for the profile that ranks its site for this person, when that profile's account uses relevance and
    the read teaches it: a read of a team site the person reads only in personal folders teaches the team's profile
    nothing (apps/relevance/access.py reading_teaches), and is only counted, out of the person's own lists. An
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
    # signals.py: a read of a site the person reads only in personal folders is noted for no profile
    # (reading_teaches), and still counted below, out of the person's own lists, as every read is.
    teaching = {
        story_hash: key for story_hash, key in profiles.items() if reading_teaches(user, key, story_hash)
    }

    now = int(time.time())
    pipeline = relevance_redis().pipeline()
    for key in sorted(set(teaching.values())):
        waiting = waiting_reads_key(*key)
        pipeline.lpush(
            waiting,
            *[
                "%s|%s|%s|%s" % (story_hash, seconds_read[story_hash], user.pk, now)
                for story_hash in sorted(teaching)
                if teaching[story_hash] == key
            ],
        )
        pipeline.ltrim(waiting, 0, WAITING_READS_CAP - 1)
        pipeline.expire(waiting, WAITING_READS_SECONDS)
        pipeline.sadd(WAITING_PROFILES_KEY, profile_member(*key))
    # signals.py: which of these stories the person opened out of a list in relevance order, for its counters
    # (apps/relevance/metrics.py), one command in this round trip.
    opened = metrics.ask_opened(
        pipeline,
        user.pk,
        {story_hash: seconds_read[story_hash] for story_hash in profiles},
        RTrendingStory.GOOD_READ_TIME_SECONDS,
    )
    metrics.count_opened(pipeline.execute()[opened])
    return bool(teaching)


def note_saves_and_shares(user, story_hashes=None):
    """Put the profiles that a change in this person's saves or shares teaches among those waiting (RLVw), so the
    next hourly collection mirrors it whether or not they read anything meanwhile: for story_hashes, the stories whose
    save or share was added or removed, the profile that ranks each one's site for this person, and with no
    story_hashes, after many went at once, each profile they teach, their own and their current team's. Only profiles
    whose account uses relevance join. What it costs a request:
    - free and Premium: nothing.
    - Premium Archive that is not Pro: one Redis command (ZMSCORE RLVa), whether those profiles' accounts use
      relevance, and only when one does, one more (SADD RLVw). Never a query.
    - Premium Pro: the same, plus its one seat lookup, and for a teammate one cache read of the team folders they see,
      which finding the person's sites takes (apps/team/accounts.py site_accounts). A request that already found them
      shares that lookup: a save, an unsave and a removal of all saves, which find them to know whose saved stories
      the person sees (apps/team/saves.py saved_stories), the bookmarklet's and IFTTT's shares, which find them to
      mark the story read, and the bookmarklet's and IFTTT's saves, which find them to know whether the save is the
      team's (apps/team/saves.py save_by_address). So only a share, an unshare and a removal of all shares make the
      lookup here.
    Returns whether any profile joined."""
    if not has_relevance(user):
        return False
    if story_hashes is None:
        accounts = site_accounts(user)
        profiles = {RelevanceProfileKey(user.pk, SCOPE_PERSONAL)}
        if accounts.team_id:
            profiles.add(RelevanceProfileKey(accounts.owner_id, team_scope(accounts.team_id)))
    else:
        profiles = {
            relevance_profile_for(user, story_hash)
            for story_hash in story_hashes
            if story_hash and feed_id_of(story_hash) is not None
        }
    using = relevance_accounts_among(key.account_id for key in profiles)
    members = sorted(profile_member(*key) for key in profiles if key.account_id in using)
    if not members:
        return False
    relevance_redis().sadd(WAITING_PROFILES_KEY, *members)
    return True


@contextlib.contextmanager
def profile_lease(key, wait=None):
    """Yields whether this collection holds the profile's lease, which only one holds at a time, and gives it back
    after. With wait, it waits at most that many seconds for the collection holding it to let it go, as a reset does
    (apps/relevance/reset.py)."""
    lease = relevance_redis().lock(drain_lease_key(*key), timeout=LEASE_SECONDS)
    held = lease.acquire(blocking=wait is not None, blocking_timeout=wait)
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
    counts above zero: notes read, reads dropped (from people no longer on the team, or noted before the profile's
    reset), reads added and raised, saves and shares added and removed, signals of people who left the team removed,
    signals from before the profile's reset removed, and empty when nothing did. None when the profile's lease is
    held, by another collection of the profile, which does the same work, or by a reset replacing the profile, which
    leaves it waiting for the next. The profile stops waiting only once all of it is done."""
    return _collect(key, drain=True, mirror=True)


def drain_reads(key):
    """Turn the reads waiting for a profile into signals. Returns a Counter of what changed, or None when another
    collection of the profile holds its lease. A profile that was waiting still waits afterwards, for the mirror
    this skipped."""
    return _collect(key, drain=True, mirror=False)


def mirror_saves_and_shares(key):
    """Mirror the saves and shares of a profile's people into signals. Returns a Counter of what changed, or None when
    another collection of the profile holds its lease. A profile with reads waiting still waits afterwards, for its
    drain."""
    return _collect(key, drain=False, mirror=True)


def _collect(key, drain, mirror):
    """The work of a collection under the profile's lease: what was asked of drain and mirror, then the removal of
    signals of people who left the team, with the profile among those being collected while it runs."""
    with profile_lease(key) as held:
        if not held:
            return None
        r = relevance_redis()
        member = profile_member(*key)
        # signals.py: one step, so the profile is always in one set or the other. A note made from here on puts it
        # back among those waiting, whatever this collection has already read.
        claim = r.pipeline()
        claim.srem(WAITING_PROFILES_KEY, member)
        claim.sadd(COLLECTING_PROFILES_KEY, member)
        was_waiting = bool(claim.execute()[0])
        try:
            changes = Counter()
            # signals.py: read once the lease is held, which a reset holds while it replaces the profile, so a
            # collection reads the reset of any profile replaced before it began, and judges its notes and signals by
            # it as it compares and writes.
            reset = _reset_date(key)
            if drain:
                changes.update(_drain(key, reset))
            if mirror:
                changes.update(_mirror(key, reset))
            changes.update(_remove_former_teammates(key))
            changes.update(_remove_before_reset(key))
        except Exception:
            # signals.py: the next hourly run collects it again, and every step can be gone through twice.
            _end_collecting(r, member, waiting=True)
            raise
        reads_left = r.exists(waiting_reads_key(*key), draining_reads_key(*key))
        # signals.py: a profile keeps waiting for what this collection didn't do: reads it left, and a mirror it
        # wasn't asked for.
        _end_collecting(r, member, waiting=bool(reads_left) or (was_waiting and not mirror))
        return +changes


def _end_collecting(r, member, waiting):
    """Take a profile out of those being collected, among those waiting again when waiting is true, in one step."""
    pipeline = r.pipeline()
    pipeline.srem(COLLECTING_PROFILES_KEY, member)
    if waiting:
        pipeline.sadd(WAITING_PROFILES_KEY, member)
    pipeline.execute()


def _reset_date(key):
    """When the profile was last reset (apps/relevance/models.py MRelevanceProfile.reset_date), or None."""
    profile = (
        MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
        .only("reset_date")
        .as_pymongo()
        .first()
    )
    return (profile or {}).get("reset_date")


def _remove_before_reset(key):
    """Remove the profile's signals dated before its reset, which only a collection running while the reset ran, or a
    reset stopped half way, can have left, so the profile keeps nothing from before it."""
    reset = _reset_date(key)
    if not reset:
        return Counter()
    removed = MRelevanceSignal.objects(account_id=key.account_id, scope=key.scope, date__lt=reset).delete()
    return Counter(before_reset_removed=removed)


def _drain(key, reset=None):
    """Turn the profile's waiting reads into signals (_write_reads), judged by its reset (reset_date, or None)."""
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
        changes.update(_write_reads(key, r.lrange(draining, 0, -1), reset))
        r.delete(draining)
    return changes


def _remove_former_teammates(key):
    """For a team's profile, remove every signal of anyone who holds no seat on the team now, as their seat's end did
    (apps/relevance/models.py delete_team_reading). Run after a collection writes and before it lets the profile go,
    so a seat that ends while the collection runs, after it chose whose reads and saves count, leaves nothing of that
    person once the collection finishes, in whichever order the two ran. The seats are read from the database, which
    the seat's end commits before its cleanup runs."""
    if not is_team_scope(key.scope):
        return Counter()
    seated = sorted(
        TeamMember.objects.filter(
            team_id=team_id_of_scope(key.scope), status=TeamMember.STATUS_ACTIVE
        ).values_list("user_id", flat=True)
    )
    removed = MRelevanceSignal.objects(
        account_id=key.account_id, scope=key.scope, user_id__nin=seated
    ).delete()
    return Counter(departed_removed=removed)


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


def _write_reads(key, notes, reset=None):
    """Turn notes of reads into the profile's reading signals, each person and story counting once as its longest
    read. For a profile reset at reset (its reset_date), what came before is not there: a note from before is dropped,
    and a signal dated before is removed in the same write, ahead of the read that takes its place, rather than kept
    as the longer, so a read noted after the reset stays whichever runs first, this or the reset's own delete.
    """
    changes = Counter(notes=len(notes))
    longest = {}
    for note in notes:
        parsed = _parse_note(note)
        if not parsed or parsed[1] < RTrendingStory.MIN_READ_TIME_SECONDS:
            continue
        story_hash, seconds, user_id, when = parsed
        if reset and datetime.datetime.utcfromtimestamp(when) < reset:
            changes["dropped"] += 1
            continue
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
    operations = []
    for signal in MRelevanceSignal.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id__in=user_ids,
        story_hash__in=story_hashes,
        kind__in=READING_KINDS,
    ).only("id", "user_id", "story_hash", "kind", "seconds", "date"):
        if reset and signal.date < reset:
            # signals.py: from before the reset, which its own delete takes too: removed first, so the read that
            # takes its place is written even under the same kind.
            operations.append(DeleteOne({"_id": signal.id, "date": {"$lt": reset}}))
            continue
        current = signals.get((signal.user_id, signal.story_hash))
        if not current or _stronger(signal, current):
            signals[(signal.user_id, signal.story_hash)] = signal
    stories = {
        story.story_hash: story for story in MStory.objects(story_hash__in=story_hashes).only(*STORY_FIELDS)
    }
    removed = len(operations)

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
        # signals.py: in order, so a removal goes ahead of the write that takes its place.
        written = MRelevanceSignal._get_collection().bulk_write(operations, ordered=True)
        if removed:
            changes["before_reset_removed"] += written.deleted_count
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


def _team_saves(key, since):
    """{who saved it: [save]} of the saves kept for this profile's team on its owner's account since a date
    (apps/team/saves.py), in one query, for a team's profile; nothing for a person's own."""
    if not is_team_scope(key.scope):
        return {}
    saves = defaultdict(list)
    for save in MStarredStory.objects(
        user_id=key.account_id, team_id=team_id_of_scope(key.scope), starred_date__gte=since
    ).only("saved_by", "starred_date", *STORY_FIELDS):
        saves[save.saved_by].append(save)
    return saves


def _mirror(key, reset=None):
    """Mirror the saves and shares of the profile's people into its signals, for a profile reset at reset (its
    reset_date) only those made since, a save or share signal dated before it removed in a delete of its own ahead of
    the write that takes its place, and counted by what that delete removed."""
    changes = Counter()
    since = datetime.datetime.now() - datetime.timedelta(days=SIGNAL_DAYS)
    # signals.py: a save or share made before the profile's reset teaches nothing, while it lasts or after.
    if reset and reset > since:
        since = reset
    team_saves = _team_saves(key, since)
    for user in _people(key):
        # signals.py: an account that left the plan keeps what it taught, untouched, as it keeps its presses.
        if not has_relevance(user):
            continue
        wanted = {}
        for kind, document, date_field in MIRRORED:
            own = {"user_id": user.pk, "%s__gte" % date_field: since}
            if document is MStarredStory:
                # signals.py: a save kept on this account for a team is the team's, taught by whoever on the team
                # saved it, and never its account's own.
                own["team_id"] = None
            rows = list(document.objects(**own).only(date_field, *STORY_FIELDS))
            if kind == SIGNAL_SAVE:
                rows += team_saves.get(user.pk, [])
            for row in rows:
                # signals.py: a save is the person's own say about their taste, so a save of a site they no longer
                # read, a team site among them, counts for their own profile. One they made for the team is found
                # only under the team's profile, so it teaches the team while its site is a team site they see,
                # and nothing once it isn't.
                if row.story_hash and relevance_profile_for(user, row.story_hash) == key:
                    wanted[(row.story_hash, kind)] = (getattr(row, date_field), row)
        kept, operations, before_reset = {}, [], []
        for signal in MRelevanceSignal.objects(
            account_id=key.account_id, scope=key.scope, user_id=user.pk, kind__in=MIRRORED_KINDS
        ).only("id", "story_hash", "kind", "excluded", "date"):
            if reset and signal.date < reset:
                # signals.py: from before the reset, so not there: removed first, and mirrored again when it is
                # wanted, as a save or share made since.
                before_reset.append(signal.id)
                continue
            kept[(signal.story_hash, signal.kind)] = signal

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
        if before_reset:
            # signals.py: its own step, done before the write below is sent, so it is counted by what it removed,
            # which is none of those the reset's own delete removed first.
            changes["before_reset_removed"] += (
                MRelevanceSignal._get_collection()
                .delete_many({"_id": {"$in": before_reset}, "date": {"$lt": reset}})
                .deleted_count
            )
        if operations:
            MRelevanceSignal._get_collection().bulk_write(operations, ordered=False)
    return changes
