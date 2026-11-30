"""Reset relevance (POST /relevance/reset): forget what one profile learned and start it again from nothing, the
person's own or their team's, which any teammate with a seat may reset, as any teammate may train.

What a reset forgets, of that one profile, everything recorded before its moment and nothing recorded after:
- every press on it (MRelevanceFeedback), whoever made it, and what a cleared press kept of a story since gone so
  that pressing it again within the hour restores it (RLVu, cleared_presses_key), so no Undo brings one back;
- every signal and contribution (MRelevanceSignal), those its people removed among them, and the reads still waiting
  to be collected (RLVe, and RLVd, the list a collection is working through);
- what it learned: its document is replaced by one holding only when it was made, reset and used, and a new attempt
  token, so no process answers from what it learned before (apps/relevance/learned.py keys its cache by the
  document's reset as well as its revision) and a rebuild that was working on it changes nothing
  (apps/relevance/builder.py Attempt writes only while the profile holds its token);
- every score kept for it (apps/relevance/scorer.py forget_scores), the nudges presses made in lists among them, and
  the record of what its presses moved (RLVm, press_moves_key), so no switch, clear or Undo of a press from before
  takes back or puts back a nudge (apps/relevance/moves.py);
- every open list it ranks (RLVs, RLVi), of the person, or for a team's of every teammate, each told
  relevance:ranked:<snapshot id> on its person's own channel, the message a background ranking ends with, so the list
  offers to sort again; a page asked of it afterwards asks for a refresh.
It leaves the person's training, saved stories, shares and read state, and their other profile, their own or their
team's, exactly as they are, and the account keeps using relevance (RLVa). A reset of the team's profile is recorded
in the team's Activity with who did it (apps/team/relevance.py).

Its moment. A reset's moment is the start of a whole second, reset_date: it waits for the next second to begin, at
most a second, before it replaces the profile. Presses are dated to the millisecond and reads waiting to the second,
so whatever was recorded before that second is dated before it and whatever is recorded after it is dated at it or
later, as far as the clocks of the servers recording them agree. A press made in the same second as the reset, before
the moment, is forgotten, and one made at the moment or after is kept. Each store is forgotten up to that moment:
- presses, by the date of their last press (a switch dates it again), and signals by the date of what they record,
  each in one delete that Mongo checks on every document as it deletes it, so a press switched or a signal raised
  while the delete runs carries its new date and stays;
- the reads waiting, by the second each was noted in, in one script over both lists, so a read noted after the script
  waits in the list as before, and one noted before it stays when it was noted at the moment or after;
- what cleared presses kept, by when each was cleared, walked CLEARED_BATCH entries a script, each judged by what it
  holds as its own script deletes it, so a press cleared at the moment or after, the person's own doing since the
  reset, keeps its Undo, whenever it was cleared; an entry whose time isn't exactly what a clear writes is forgotten,
  since nothing shows it came after;
- kept scores by order: forget_scores gives every site a new score generation before it forgets them, so a scoring
  that read the generations before it keeps nothing it computed, and a press's nudge written before that is
  forgotten with the score it was in;
- what presses moved by order, in one delete after the scores: a press made after it records its moves afresh;
- open lists by order: those the person or teammates hold when the reset reads them, once the profile is replaced.

Learning only from then on. The replaced document carries reset_date, which collections honour
(apps/relevance/signals.py): they drop reads noted before it, mirror only saves and shares made at or after it, and
treat a signal dated before it as gone, removing it ahead of the read, save or share that takes its place rather than
keeping it as the longer read, whether they run before the reset's own delete or after it. The builder learns only
from presses and signals dated at or after it, and measures sites' habits from it (apps/relevance/builder.py
measured_since), even from a press or signal from before that is still there. So a save made before the reset and
still saved teaches nothing again, and what is read, saved, shared and pressed afterwards teaches as always. The
profile's training stays, so it keeps teaching, as it does every profile.

Rebuilds. The reset takes the rebuild lease the builder takes (apps/relevance/builder.py rebuild_lease), waiting at
most RESET_LEASE_WAIT_SECONDS for a rebuild under way to finish, and holds it only while it replaces the profile, one
write. When a rebuild still holds it after that wait, the reset goes ahead: that rebuild read the profile before the
reset, and each of its writes applies only while the profile holds the token it read or began with, which the
replacement changed, so it publishes nothing; refusing would turn a slow rebuild into a reset the person can't make.
Nothing after the replacement needs the lease, since no rebuild after it learns from before reset_date. It takes the
collections' lease the same way (apps/relevance/signals.py profile_lease), so a collection either ended before the
moment, and so drained only reads noted before it, or begins after the replacement and reads reset_date once it holds
the lease. A collection still holding it after the wait read the profile before the reset, and only a read noted in
the moments it still runs, shorter than one from before on the same story, can go with that older one. A reset
stopped half way, its replacement made, teaches nothing of what it left, and asking again finishes it: every step
forgets only what is dated before its own moment, so it can run again. Two resets asked at once leave the later
moment on the profile: the replacement is made only while the profile holds no later reset.

What it costs: the plan check, the confirmation, the two leases (one SET each, and while a rebuild or a collection
holds one, one more a tenth of a second, for at most RESET_LEASE_WAIT_SECONDS each, then one script each giving it
back), the wait for the moment, one replacement of the profile, one delete of its presses and one of its signals, one
Redis script forgetting its waiting reads, one a CLEARED_BATCH entries forgetting what its cleared presses kept, two
round trips forgetting its scores, one deleting what its presses moved, three for the open lists (their snapshots,
what each holds, and deleting those it ranks), one publishing to those lists' people, one counting
the account among those using relevance, and for a team's one insert into the Activity, whatever the profile's
size."""

import datetime
import time
import uuid

import redis
from django.conf import settings
from pymongo.errors import DuplicateKeyError

from apps.relevance.builder import rebuild_lease
from apps.relevance.models import (
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    add_relevance_account,
    cleared_presses_key,
    draining_reads_key,
    is_team_scope,
    press_moves_key,
    relevance_redis,
    snapshot_info_key,
    snapshot_key,
    snapshots_key,
    waiting_reads_key,
)
from apps.relevance.order import ALL_SITES
from apps.relevance.scorer import forget_scores
from apps.relevance.signals import profile_lease
from apps.team.folders import team_site_map
from apps.team.relevance import log_relevance_reset

# reset.py: the word a person types to confirm a reset, in any case, as deleting an account asks for "delete"
# (apps/profile/forms.py DeleteAccountForm).
CONFIRMATION = "reset"
# reset.py: how long a reset waits for a rebuild, and then for a collection, under way to let its lease go. A rebuild
# usually takes a second or two and a collection less; one waiting on a slow search index or database takes longer,
# and the reset goes ahead without it.
RESET_LEASE_WAIT_SECONDS = 5
# reset.py: how many entries of what a profile's cleared presses kept one script asks Redis for (HSCAN's COUNT), so
# no one script holds Redis long, however many entries the hash holds.
CLEARED_BATCH = 100

# reset.py: drops, from each list named in KEYS, the reads noted before ARGV[1], a Unix time, keeping the others in
# their order and the list's lifetime. A note is "story hash|seconds|user id|Unix time" (apps/relevance/signals.py
# note_reads), and one this code didn't write is dropped, as a drain drops it. Returns how many were dropped.
FORGET_WAITING_SCRIPT = """
local dropped = 0
for _, key in ipairs(KEYS) do
    local notes = redis.call('LRANGE', key, 0, -1)
    local kept = {}
    for _, note in ipairs(notes) do
        local noted = tonumber(string.match(note, '|(%d+)$'))
        if noted and noted >= tonumber(ARGV[1]) then
            kept[#kept + 1] = note
        end
    end
    if #kept < #notes then
        local lifetime = redis.call('PTTL', key)
        redis.call('DEL', key)
        if #kept > 0 then
            redis.call('RPUSH', key, unpack(kept))
            if lifetime > 0 then
                redis.call('PEXPIRE', key, lifetime)
            end
        end
        dropped = dropped + #notes - #kept
    end
end
return dropped
"""
# reset.py: one step of the walk over the hash of what a profile's cleared presses kept (KEYS[1],
# apps/relevance/models.py cleared_presses_key): from cursor ARGV[1], HSCAN asks for about ARGV[3] entries and drops
# those cleared before ARGV[2], the reset's moment as a UTC time in ISO form, judging each by what it holds as it is
# dropped, and keeps the others and the hash's lifetime. An entry is JSON whose "cleared" is the UTC time it was
# cleared as Python's isoformat writes it (apps/relevance/feedback.py _keep_cleared), YYYY-MM-DDTHH:MM:SS.ffffff, or
# YYYY-MM-DDTHH:MM:SS when on a whole second, and two such times compare as their text does. An entry whose time is
# anything else is dropped. Returns {the next cursor, how many were dropped}.
FORGET_CLEARED_SCRIPT = """
local scanned = redis.call('HSCAN', KEYS[1], ARGV[1], 'COUNT', ARGV[3])
local entries = scanned[2]
local dropped = 0
for i = 1, #entries, 2 do
    local read, entry = pcall(cjson.decode, entries[i + 1])
    local cleared = read and type(entry) == 'table' and entry['cleared']
    local written = type(cleared) == 'string' and (
        string.match(cleared, '^%d%d%d%d%-%d%d%-%d%dT%d%d:%d%d:%d%d$')
        or string.match(cleared, '^%d%d%d%d%-%d%d%-%d%dT%d%d:%d%d:%d%d%.%d%d%d%d%d%d$'))
    if not written or cleared < ARGV[2] then
        redis.call('HDEL', KEYS[1], entries[i])
        dropped = dropped + 1
    end
end
return {scanned[1], dropped}
"""


def confirmed(typed):
    """Whether what the person typed confirms a reset."""
    return (typed or "").strip().lower() == CONFIRMATION


def reset_profile(user, key, accounts):
    """Reset the profile key for this person, whose SiteAccounts accounts are, as the module docstring lays it out.
    Returns {"presses", "signals", "reads", "sites", "lists"}: how many presses, signals and waiting reads were
    forgotten, how many sites had kept scores, and how many open lists were told to sort again."""
    with rebuild_lease(key, wait=RESET_LEASE_WAIT_SECONDS), profile_lease(key, wait=RESET_LEASE_WAIT_SECONDS):
        moment = _moment()
        reset_date = datetime.datetime.utcfromtimestamp(moment)
        _replace_profile(key, reset_date)
    r = relevance_redis()
    reads = _forget_waiting_reads(r, key, moment)
    _forget_cleared_presses(r, key, reset_date)
    sites = forget_scores(key)
    # reset.py: after the scores, so a nudge a press wrote before them went with them, and its record with it.
    r.delete(press_moves_key(*key))
    lists = _forget_lists(r, user, key, accounts)
    presses, signals = _forget_before(key, reset_date)
    add_relevance_account(key.account_id)
    if is_team_scope(key.scope):
        log_relevance_reset(accounts.team, user)
    return {"presses": presses, "signals": signals, "reads": reads, "sites": sites, "lists": lists}


def _moment():
    """The reset's moment as a Unix time: the start of the next whole second, once it has begun. The clock is read
    once a turn, and only what is left of the wait, when anything is, is slept."""
    moment = int(time.time()) + 1
    while True:
        left = moment - time.time()
        if left <= 0:
            return moment
        time.sleep(left)


def _replace_profile(key, reset_date):
    """Replace the profile's document, in one write that keeps its id, with one holding only when it was made, reset
    and used, reset_date, and a new attempt token, so a rebuild that read the profile before changes nothing
    (apps/relevance/builder.py Attempt). A profile never made is made so. One that a later reset has replaced already
    is left as it is. Returns whether this reset replaced it."""
    profiles = MRelevanceProfile._get_collection()
    replaced = {"account_id": key.account_id, "scope": key.scope, "reset_date": {"$not": {"$gt": reset_date}}}
    made = {
        "account_id": key.account_id,
        "scope": key.scope,
        "created_date": reset_date,
        "reset_date": reset_date,
        "used_date": reset_date,
        "attempt": uuid.uuid4().hex,
    }
    for _ in range(2):
        try:
            profiles.replace_one(replaced, made, upsert=True)
            return True
        except DuplicateKeyError:
            # reset.py: a press made the profile a moment ago, and the second try replaces it, or a later reset
            # replaced it, and the second try finds it so again.
            continue
    return False


def _forget_waiting_reads(r, key, moment):
    """Drop the profile's reads waiting to be collected that were noted before the moment, a Unix time, from the
    waiting list and the list a collection is working through, in one script, so a read noted after is kept. Returns
    how many were dropped."""
    return r.eval(FORGET_WAITING_SCRIPT, 2, waiting_reads_key(*key), draining_reads_key(*key), moment)


def _forget_cleared_presses(r, key, reset_date):
    """Drop what the profile's presses cleared before reset_date kept for their Undo, walking the hash a script of
    CLEARED_BATCH entries at a time (_forget_cleared_batch), so a press cleared at the moment or after, whenever it
    was, can still be pressed again. Returns how many were dropped."""
    kept, moment = cleared_presses_key(*key), reset_date.isoformat()
    cursor, dropped = 0, 0
    while True:
        cursor, batch = _forget_cleared_batch(r, kept, cursor, moment)
        dropped += batch
        if not int(cursor):
            return dropped


def _forget_cleared_batch(r, kept, cursor, moment):
    """(the next cursor, how many were dropped) of one step of the walk (FORGET_CLEARED_SCRIPT), one round trip."""
    cursor, dropped = r.eval(FORGET_CLEARED_SCRIPT, 1, kept, cursor, moment, CLEARED_BATCH)
    return cursor, dropped


def _forget_before(key, reset_date):
    """Delete the profile's presses last made before reset_date and its signals dated before it, removed ones
    among them, one delete each. (presses, signals) deleted."""
    presses = MRelevanceFeedback.objects(
        account_id=key.account_id, scope=key.scope, updated_date__lt=reset_date
    ).delete()
    signals = MRelevanceSignal.objects(
        account_id=key.account_id, scope=key.scope, date__lt=reset_date
    ).delete()
    return presses, signals


def _forget_lists(r, user, key, accounts):
    """Forget the open lists the profile ranks, and tell each one's person to sort it again: the person's own lists
    holding a site of their own for their own profile, and for a team's every teammate's lists holding a team site
    they see. Returns how many lists."""
    if is_team_scope(key.scope):
        viewers = team_site_map(accounts.team)["viewers"]
        names = dict(accounts.member_names)
        ranked = {
            person: {feed_id for feed_id, people in viewers.items() if person in people} for person in names
        }
    else:
        names = {user.pk: user.username}
        ranked = None
    people = sorted(names)
    pipeline = r.pipeline(transaction=False)
    for person in people:
        pipeline.smembers(snapshots_key(person))
    snapshots = [
        (person, snapshot) for person, held in zip(people, pipeline.execute()) for snapshot in sorted(held)
    ]
    if not snapshots:
        return 0
    pipeline = r.pipeline(transaction=False)
    for person, snapshot in snapshots:
        pipeline.hget(snapshot_info_key(person, snapshot), "feeds")
    forgotten = []
    for (person, snapshot), feeds in zip(snapshots, pipeline.execute()):
        if feeds == ALL_SITES:
            # reset.py: a list naming no sites holds every site its person reads, their own and the team sites they
            # see, so their own profile ranks it, and the team's does when they see any team site.
            ranks = True if ranked is None else bool(ranked[person])
        else:
            sites = {int(feed_id) for feed_id in (feeds or "").split(",") if feed_id}
            if ranked is None:
                ranks = bool(sites - accounts.team_feed_ids)
            else:
                ranks = bool(sites & ranked[person])
        if ranks:
            forgotten.append((person, snapshot))
    if not forgotten:
        return 0
    pipeline = r.pipeline()
    for person, snapshot in forgotten:
        pipeline.delete(snapshot_key(person, snapshot), snapshot_info_key(person, snapshot))
        pipeline.srem(snapshots_key(person), snapshot)
    pipeline.execute()
    announce = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pipeline(transaction=False)
    for person, snapshot in forgotten:
        announce.publish(names[person], "relevance:ranked:%s" % snapshot)
    announce.execute()
    return len(forgotten)
