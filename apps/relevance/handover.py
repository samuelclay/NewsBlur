"""What a team taught Sort by relevance goes with the team when its owner hands it to a teammate (apps/team/state_move.py,
the background move of the team's state to the new owner's account).

A team's relevance is kept on the account that holds the team's sites, in the team's own scope (apps/relevance/models.py
team_scope): its presses with who made each, its people's signals and contributions, removed ones among them, the reads
still waiting to be collected, the learned profile with its reset date and revision, and what the Undo of a cleared
press and of a moved press kept. Every reader and writer of it asks apps/team/accounts.py site_accounts which account
that is, and so do the fetches that score the team's new stories (apps/relevance/fetched.py): Team.state_holder_id, the
previous owner's account until the move's flip and the new owner's from the flip on. So nothing is copied before the
flip, when nobody reads the new account's scope and a copy would only have to be caught up, and two moments carry it:

- Right after the flip (team_relevance_flipped), the new owner's account joins the accounts that use relevance (RLVa),
  with the previous owner's last use, so fetches score the team where it now is, and everything the team's scope holds
  on the previous account moves to the new one (carry). From then on the previous account receives only what requests
  in flight at the flip write to it.
- At the move's finish, a couple of minutes later (team_relevance_finished), what those requests wrote moves too, what
  is left of the team's scope on the previous account is cleared, the scores kept on both accounts are forgotten, every
  teammate's open list of a team site is told once to sort again, the new account's profile asks for a rebuild, and the
  previous owner's account leaves RLVa unless it uses relevance for itself.

A person's own profile, personal in scope, never moves, the previous owner's and the new owner's included.

Where both accounts hold the same thing, a unique key decides which stands. A press on a story present on both sides
was made on the new account since the flip, and the new account's later press stands, with who made it. A signal of
the same person, story and kind on both sides keeps the longer read, and stays removed when either side's was removed,
as a collection keeps it (apps/relevance/signals.py); an open and a read of one story by one person are one
contribution, the stronger, as a collection makes them. Of two learned profiles, the one made first stands: it holds
what the team learned before the flip, while one made since holds only its use and at most what a rebuild learned from
the presses made since, which the rebuild this asks for learns again. Its attempt token is replaced as it moves, so a
rebuild that was working on it publishes nothing (apps/relevance/builder.py Attempt), as a reset replaces it. A press
or signal dated before the profile's reset is not carried, since the reset forgot it (apps/relevance/reset.py).

Kept scores, score generations and open lists are derived, and are forgotten rather than moved: the previous account's
scores are reached by nothing once the flip has passed, the new account's were computed before the profile and the
team's training arrived, and each list is told to sort again, as a reset tells them. The next opening or fetch scores
again on the new account. So is a rescoring a change to the team's training asked for on the previous account
(apps/relevance/rescoring.py): its waiting sites and its place among the rescorings waiting or being queued are
forgotten with the previous profile's rebuild request, right after the flip and again at the finish, since a rescoring
there would run on an account that no longer holds the team's sites, and every site it waited for is scored again on
the new account once the finish has forgotten the team's kept scores.

The previous owner's departure from the team during the move changes nothing here: the team's scope holds the team's
alone. Their presses as a teammate stay the team's, as a leaver's presses stay, their reading signals go with their seat
(apps/relevance/models.py delete_team_reading, on whichever account holds them), and whatever they do on their own after
leaving goes to their own profile, since no site of the team is ranked by the team's taste for them any more
(apps/relevance/access.py relevance_profile_for).

Every step works a page at a time, can stop and run again, and holds no lock across a loop: what has moved is gone from
the previous account, so a run again finds only what is left. The collection lease of the previous account's profile is
held only for the one script that moves its waiting reads.

What it costs a team that never used relevance: one Redis command at each of the two moments, whether the previous
owner's account uses relevance at all (RLVa), since a team's press and a list of it opened in relevance order count that
account there, and a read is noted for the team only once it is there. The finish has to ask again: a teammate's first
press, or first list opened, in flight at the flip can land on the previous account after the flip asked. When the previous owner's account uses
relevance for itself, the same moment asks one more pipeline and at most two finds whether the team's scope holds
anything, and stops there when it doesn't."""

import uuid
from collections import Counter, defaultdict
from types import SimpleNamespace

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError, DuplicateKeyError

from apps.relevance import models
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    REFRESH_REQUESTS_KEY,
    SIGNAL_READ,
    WAITING_PROFILES_KEY,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    cleared_presses_key,
    draining_reads_key,
    is_team_scope,
    press_moves_key,
    profile_member,
    relevance_account_uses,
    relevance_redis,
    score_generations_key,
    scored_sites_key,
    scores_key,
    team_scope,
    waiting_reads_key,
)
from apps.relevance.refresh import request_refresh
from apps.relevance.reset import _forget_lists
from apps.relevance.scorer import EVERY_SITE, GENERATION_SECONDS
from apps.relevance.signals import (
    READING_KINDS,
    WAITING_READS_CAP,
    WAITING_READS_SECONDS,
    profile_lease,
)
from apps.team.folders import team_site_map
from apps.team.models import Team
from apps.team.sites import team_moving
from utils import log as logging

# handover.py: how many documents, keys or hash entries one step reads and moves at a time.
HANDOVER_PAGE_SIZE = 500
# handover.py: how long moving the waiting reads waits for a collection of the previous account's profile to let its
# lease go. A collection takes a second or two; one still running after this keeps the list it is draining, and the
# finish moves what it leaves.
COLLECTION_WAIT_SECONDS = 2
# handover.py: what Mongo answers for a write that would give an account a second document under a unique key.
DUPLICATE_KEY = 11000
# handover.py: the sorted set of profiles waiting for their kept scores to be computed again after a change to their
# training, the twin of apps/relevance/models.py RESCORE_REQUESTS_KEY, and the sorted set of those a run of the
# minute's task is queuing, the twin of apps/relevance/models.py QUEUING_RESCORES_KEY (apps/relevance/rescoring.py).
RESCORE_REQUESTS_KEY = "RLVx"
QUEUING_RESCORES_KEY = "RLVy"

# handover.py: the reads waiting for the previous account's profile of the team moved to the new account's, in one step.
# KEYS: the previous profile's waiting list and the list a drain is working through, the new profile's waiting list,
# the profiles waiting (RLVw) and being collected (RLVc). ARGV: the most notes a list keeps, how long it is kept, the
# previous and the new profile's members, "1" when this holds the previous profile's collection lease, so no drain is
# working through its list, and "1" to put the new profile among those waiting whatever moved. The previous notes go
# after the new list's, which are newer, and the list is cut to its cap, newest first, as note_reads keeps it
# (apps/relevance/signals.py). The previous profile leaves the waiting set, and the collecting set too while no
# collection holds its lease, and the new one joins the waiting set when anything waited. Returns {notes moved, whether
# the previous profile was waiting}.
CARRY_WAITING_SCRIPT = """
local moved = 0
local function take(key)
  local notes = redis.call('LRANGE', key, 0, -1)
  for i = 1, #notes, 1000 do
    redis.call('RPUSH', KEYS[3], unpack(notes, i, math.min(i + 999, #notes)))
  end
  moved = moved + #notes
  redis.call('DEL', key)
end
take(KEYS[1])
if ARGV[5] == '1' then take(KEYS[2]) end
if moved > 0 then
  redis.call('LTRIM', KEYS[3], 0, tonumber(ARGV[1]) - 1)
  redis.call('EXPIRE', KEYS[3], ARGV[2])
end
local waiting = redis.call('SREM', KEYS[4], ARGV[3])
if ARGV[5] == '1' then waiting = waiting + redis.call('SREM', KEYS[5], ARGV[3]) end
if moved > 0 or waiting > 0 or ARGV[6] == '1' then redis.call('SADD', KEYS[4], ARGV[4]) end
return {moved, waiting}
"""
# handover.py: the previous owner's account taken out of the accounts that use relevance (KEYS[1], RLVa), unless it has
# used relevance since ARGV[2], its last use as the finish read it, or its own profile (ARGV[3]) has reads, saves or
# shares waiting or being collected (KEYS[2], KEYS[3]). ARGV[1] is the account. Returns 1 when it was taken out.
LEAVE_SCRIPT = """
local used = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not used or tonumber(used) > tonumber(ARGV[2]) then return 0 end
if redis.call('SISMEMBER', KEYS[2], ARGV[3]) == 1 or redis.call('SISMEMBER', KEYS[3], ARGV[3]) == 1 then return 0 end
return redis.call('ZREM', KEYS[1], ARGV[1])
"""


def team_relevance_flipped(move):
    """Right after a hand over's flip (apps/team/state_move.py run_state_move), for its TeamStateMove: the new owner's
    account joins the accounts that use relevance with the previous owner's last use, everything the team's scope holds
    on the previous account moves to the new one (carry), and the new account's profile asks for a rebuild. A team that
    never used relevance costs one Redis command. Returns a Counter of what moved, or None for such a team."""
    r = relevance_redis()
    used = _team_relevance_use(r, move)
    if used is None:
        return None
    _join(r, move, used)
    carried = carry(r, move)
    request_refresh(_new_key(move))
    _log(move, "moved at the flip", carried)
    return carried


def team_relevance_finished(move):
    """At a hand over's finish, once its sites are all settled (apps/team/state_move.py run_state_move): what requests
    in flight at the flip wrote to the team's scope on the previous account moves to the new one (carry), what is left
    of the scope there is cleared, the scores kept on both accounts are forgotten, every teammate's open list of a team
    site is told to sort again, the new account's profile asks for a rebuild, and the previous owner's account leaves
    the accounts that use relevance unless it uses relevance for itself. A team that never used relevance costs one
    Redis command. Returns a Counter of what it did, or None for such a team."""
    r = relevance_redis()
    used = _team_relevance_use(r, move)
    if used is None:
        return None
    _join(r, move, used)
    done = carry(r, move, finishing=True)
    old, new = _old_key(move), _new_key(move)
    done["previous_scores_forgotten"] = _forget_kept_scores(r, old, every_site=False)
    pipeline = r.pipeline(transaction=False)
    pipeline.delete(score_generations_key(*old))
    pipeline.srem(WAITING_PROFILES_KEY, profile_member(*old))
    pipeline.srem(COLLECTING_PROFILES_KEY, profile_member(*old))
    pipeline.execute()
    done["scores_forgotten"] = _forget_kept_scores(r, new, every_site=True)
    done["lists_told"] = _tell_lists(r, move)
    request_refresh(new)
    done["previous_owner_left_relevance"] = _leave_unless_own_use(r, move, used)
    _log(move, "finished moving", done)
    return done


def reset_refusal(key, accounts):
    """Why the profile key can't be reset now (POST /relevance/reset, apps/relevance/views.py), or None. A team's isn't
    while a hand over moves the team's state (apps/team/sites.py team_moving): the move carries what the team's scope
    holds on the previous account, and a reset made meanwhile on either account would have what the move carries
    afterwards put back. It is refused until the move is done, a few minutes, as changes to the team's folders are.
    accounts is the person's apps/team/accounts.py SiteAccounts. One query, for a team's profile only."""
    if (
        is_team_scope(key.scope)
        and getattr(accounts, "team", None) is not None
        and team_moving(accounts.team)
    ):
        return "team_moving"
    return None


def carry(r, move, finishing=False):
    """Everything the team's scope holds on the previous account moved to the new one, as the module docstring lays
    out: the reads waiting, the learned profile, the presses, the signals and what the Undo of a cleared and of a moved
    press kept, with the previous profile's rebuild request and rescoring forgotten (_forget_requests). Each
    can run again and finds only what is left. With finishing the new profile joins the profiles waiting only when
    anything waited, since the flip's carry put it there already. Returns a Counter of what moved."""
    carried = Counter()
    notes, waiting = _carry_waiting(r, move, always=not finishing)
    carried.update(notes=notes, waiting=waiting)
    reset_date, profile = _carry_profile(move)
    if profile:
        carried[profile] += 1
    carried.update(_carry_presses(move, reset_date))
    carried.update(_carry_signals(move, reset_date))
    carried.update(_carry_undo(r, move))
    carried["rescoring_forgotten"] = _forget_requests(r, move)
    return +carried


def _forget_requests(r, move):
    """The previous profile's rebuild request and its rescoring, the sites a change to the team's training left waiting
    to be scored again there and its place among the profiles waiting for a rescoring or being queued for one
    (apps/relevance/rescoring.py), forgotten in one round trip. A rebuild or a rescoring of a team's profile on an
    account that no longer holds the team serves nothing, and the rescoring is not lost: the finish forgets every score
    kept for the team on either account, so the next opening or fetch scores each site again on the new account, with
    the training the settle moved there. A rescoring a minute's run has already queued finds nothing waiting, and one
    that took the profile before this finds the team no longer held. Returns whether a rescoring was waiting.
    """
    old = _old_key(move)
    pipeline = r.pipeline(transaction=False)
    pipeline.zrem(REFRESH_REQUESTS_KEY, profile_member(*old))
    pipeline.delete(_rescore_sites_key(*old))
    pipeline.zrem(RESCORE_REQUESTS_KEY, _rescore_member(*old))
    pipeline.zrem(QUEUING_RESCORES_KEY, _rescore_member(*old))
    _, sites, waiting, queuing = pipeline.execute()
    return int(bool(sites or waiting or queuing))


def _rescore_sites_key(account_id, scope):
    """The set of a profile's sites whose kept scores a change to training forgot and that wait to be scored again,
    the twin of apps/relevance/models.py rescore_sites_key (apps/relevance/rescoring.py)."""
    return "RLVp:%s:%s" % (account_id, scope)


def _rescore_member(account_id, scope):
    """How a profile is named among those waiting for a rescoring (RESCORE_REQUESTS_KEY) and being queued for one
    (QUEUING_RESCORES_KEY), the twin of apps/relevance/models.py profile_member as apps/relevance/rescoring.py
    ask_rescore uses it."""
    return "%s:%s" % (account_id, scope)


def _old_key(move):
    return RelevanceProfileKey(move.from_user_id, team_scope(move.team_id))


def _new_key(move):
    return RelevanceProfileKey(move.to_user_id, team_scope(move.team_id))


def _team_relevance_use(r, move):
    """The previous owner's last use of relevance, a Unix time, when the team's scope holds anything on either account,
    or None for a team that never used relevance. One Redis command when the previous owner's account isn't among the
    accounts that use relevance: every press and every list opened in relevance order puts it there, and a read is
    noted for the team only once it is there, so it holds nothing in any scope. When it is, perhaps for its own use
    alone, one pipeline asks whether the
    scope has reads waiting, kept scores or Undo records on the previous account, and then at most two finds whether
    it has a profile on either account or a signal on the previous one."""
    used = relevance_account_uses([move.from_user_id]).get(move.from_user_id)
    if used is None:
        return None
    old = _old_key(move)
    pipeline = r.pipeline(transaction=False)
    pipeline.sismember(WAITING_PROFILES_KEY, profile_member(*old))
    pipeline.sismember(COLLECTING_PROFILES_KEY, profile_member(*old))
    pipeline.exists(
        waiting_reads_key(*old),
        draining_reads_key(*old),
        scored_sites_key(*old),
        cleared_presses_key(*old),
        press_moves_key(*old),
    )
    if any(pipeline.execute()):
        return used
    scope = old.scope
    accounts = [move.from_user_id, move.to_user_id]
    if MRelevanceProfile.objects(account_id__in=accounts, scope=scope).only("id").first():
        return used
    if MRelevanceSignal.objects(account_id=move.from_user_id, scope=scope).only("id").first():
        return used
    return None


def _join(r, move, used):
    """The new owner's account among those that use relevance, as recently as the previous owner's last use or its
    own, whichever is later, so a fetch of the team's sites scores the team's profile where it now is
    (apps/relevance/fetched.py) and orders it among the profiles it scores as before."""
    r.zadd(models.RELEVANCE_ACCOUNTS_KEY, {move.to_user_id: used}, gt=True)


def _carry_waiting(r, move, always):
    """(notes moved, whether the previous profile was waiting) of the reads waiting for the previous account's profile
    of the team, moved to the new account's (CARRY_WAITING_SCRIPT). The previous profile's collection lease is held for
    the script alone when no collection holds it, so the list a stopped drain left moves too; a collection still
    running keeps its list and writes its signals to the previous account, which the finish carries."""
    old, new = _old_key(move), _new_key(move)
    script = r.register_script(CARRY_WAITING_SCRIPT)
    with profile_lease(old, wait=COLLECTION_WAIT_SECONDS) as held:
        notes, waiting = script(
            keys=[
                waiting_reads_key(*old),
                draining_reads_key(*old),
                waiting_reads_key(*new),
                WAITING_PROFILES_KEY,
                COLLECTING_PROFILES_KEY,
            ],
            args=[
                WAITING_READS_CAP,
                WAITING_READS_SECONDS,
                profile_member(*old),
                profile_member(*new),
                "1" if held else "0",
                "1" if always else "0",
            ],
        )
    return int(notes), int(waiting)


def _made_first(profile, other):
    """Whether one profile document was made before another, by when each was made. One without a date was made
    before dates were kept."""
    made, other_made = profile.get("created_date"), other.get("created_date")
    if made is None:
        return True
    return other_made is not None and made <= other_made


def _carry_profile(move):
    """(the reset date of the profile that stands on the new account, what happened, or None when nothing was there to
    move) of the learned profile: moved to the new account in place, keeping its id, revision, what it learned and its
    reset date, with a new attempt token, when the new account has none or one made after it, which goes; or left for
    the new account's, made first, which stands, the previous one going. The later use of the two is kept either way.
    A press that makes the new account's profile between the two writes makes it try again."""
    profiles = MRelevanceProfile._get_collection()
    old, new = _old_key(move), _new_key(move)
    fields = {"created_date": 1, "used_date": 1, "reset_date": 1}
    for _ in range(3):
        previous = profiles.find_one({"account_id": old.account_id, "scope": old.scope}, fields)
        current = profiles.find_one({"account_id": new.account_id, "scope": new.scope}, fields)
        if not previous:
            return (current or {}).get("reset_date"), None
        if current and not _made_first(previous, current):
            if previous.get("used_date"):
                profiles.update_one({"_id": current["_id"]}, {"$max": {"used_date": previous["used_date"]}})
            profiles.delete_one({"_id": previous["_id"], "account_id": old.account_id})
            return current.get("reset_date"), "profile_kept_on_new_account"
        update = {"$set": {"account_id": new.account_id, "attempt": uuid.uuid4().hex}}
        if current and current.get("used_date"):
            update["$max"] = {"used_date": current["used_date"]}
        if current:
            profiles.delete_one({"_id": current["_id"]})
        try:
            profiles.update_one({"_id": previous["_id"], "account_id": old.account_id}, update)
        except DuplicateKeyError:
            continue
        return previous.get("reset_date"), "profile_moved"
    return None, "profile_left"


def _move_each(collection, ids, previous, new_account_id):
    """Each of these documents, still the previous profile's (previous, its filter), given the new account, in one
    round trip. Returns the ids the new account already holds the same thing for, under the collection's unique key,
    which stay where they are."""
    if not ids:
        return []
    try:
        collection.bulk_write(
            [UpdateOne({"_id": _id, **previous}, {"$set": {"account_id": new_account_id}}) for _id in ids],
            ordered=False,
        )
    except BulkWriteError as e:
        errors = e.details.get("writeErrors", [])
        if any(error.get("code") != DUPLICATE_KEY for error in errors):
            raise
        return [ids[error["index"]] for error in errors]
    return []


def _carry_presses(move, reset_date):
    """The team's presses on the previous account moved to the new one, HANDOVER_PAGE_SIZE at a time, each keeping who
    made it and when. A press the new account holds on the same story was made since the flip and stands, and the
    previous one goes; one made before the profile's reset goes too. Returns a Counter."""
    presses = MRelevanceFeedback._get_collection()
    old, new = _old_key(move), _new_key(move)
    previous = {"account_id": old.account_id, "scope": old.scope}
    counted = Counter()
    while True:
        page = list(presses.find(previous, {"_id": 1, "updated_date": 1}).limit(HANDOVER_PAGE_SIZE))
        if not page:
            return counted
        forgotten = {
            press["_id"]
            for press in page
            if reset_date and press.get("updated_date") and press["updated_date"] < reset_date
        }
        moving = [press["_id"] for press in page if press["_id"] not in forgotten]
        standing = _move_each(presses, moving, previous, new.account_id)
        if forgotten or standing:
            presses.delete_many({"_id": {"$in": sorted(forgotten) + standing}, **previous})
        counted.update(
            presses_moved=len(moving) - len(standing),
            presses_kept_on_new_account=len(standing),
            presses_forgotten=len(forgotten),
        )
        if len(page) < HANDOVER_PAGE_SIZE:
            return counted


def _stronger_reading(signal):
    """The order of two reading signals of one person and story: a read over an open, then the longer, as a
    collection keeps the stronger (apps/relevance/signals.py)."""
    return (signal["kind"] == SIGNAL_READ, signal.get("seconds") or 0)


def _carry_signals(move, reset_date):
    """The team's signals on the previous account, its people's reading, saves and shares, removed ones among them,
    moved to the new one, HANDOVER_PAGE_SIZE at a time, each keeping whose it is. Where the new account holds the same
    signal it stays, taking the longer read and staying removed when either was; a signal dated before the profile's
    reset goes. Then, for the reading signals moved, a person's open and read of one story on the new account become
    one, the stronger (_one_reading_each). Nothing is ever inserted, only moved or deleted, so a signal its person's
    seat took away while this ran stays gone. Returns a Counter."""
    signals = MRelevanceSignal._get_collection()
    old, new = _old_key(move), _new_key(move)
    previous = {"account_id": old.account_id, "scope": old.scope}
    fields = {"_id": 1, "user_id": 1, "story_hash": 1, "kind": 1, "seconds": 1, "date": 1, "excluded": 1}
    counted = Counter()
    while True:
        page = list(signals.find(previous, fields).limit(HANDOVER_PAGE_SIZE))
        if not page:
            return counted
        forgotten = {signal["_id"] for signal in page if reset_date and signal["date"] < reset_date}
        moving = [signal for signal in page if signal["_id"] not in forgotten]
        standing = set(_move_each(signals, [signal["_id"] for signal in moving], previous, new.account_id))
        for signal in moving:
            if signal["_id"] in standing:
                _merge_signal(signals, signal, new)
        if forgotten or standing:
            signals.delete_many({"_id": {"$in": sorted(forgotten | standing)}, **previous})
        merged = _one_reading_each(
            signals,
            new,
            {
                (signal["user_id"], signal["story_hash"])
                for signal in moving
                if signal["kind"] in READING_KINDS
            },
        )
        counted.update(
            signals_moved=len(moving) - len(standing),
            signals_merged=len(standing) + merged,
            signals_forgotten=len(forgotten),
        )
        if len(page) < HANDOVER_PAGE_SIZE:
            return counted


def _merge_signal(signals, signal, new):
    """The new account's signal of the same person, story and kind as one of the previous account's, given the longer
    read and removed when the previous one was."""
    current = signals.find_one(
        {
            "account_id": new.account_id,
            "scope": new.scope,
            "user_id": signal["user_id"],
            "story_hash": signal["story_hash"],
            "kind": signal["kind"],
        },
        {"_id": 1, "seconds": 1, "excluded": 1},
    )
    if not current:
        return
    changes = {}
    if signal.get("excluded") and not current.get("excluded"):
        changes["excluded"] = True
    if signal["kind"] in READING_KINDS and (signal.get("seconds") or 0) > (current.get("seconds") or 0):
        changes.update(seconds=signal["seconds"], date=signal["date"])
    if changes:
        signals.update_one({"_id": current["_id"]}, {"$set": changes})


def _one_reading_each(signals, new, pairs):
    """For each (person, story) of pairs, an open and a read on the new account's profile made one, the stronger, and
    removed when either was, as a collection holds one reading signal a person and story (apps/relevance/signals.py
    _write_reads). One find. Returns how many went."""
    if not pairs:
        return 0
    found = defaultdict(list)
    for signal in signals.find(
        {
            "account_id": new.account_id,
            "scope": new.scope,
            "user_id": {"$in": sorted({user_id for user_id, _ in pairs})},
            "story_hash": {"$in": sorted({story_hash for _, story_hash in pairs})},
            "kind": {"$in": list(READING_KINDS)},
        },
        {"_id": 1, "user_id": 1, "story_hash": 1, "kind": 1, "seconds": 1, "excluded": 1},
    ):
        if (signal["user_id"], signal["story_hash"]) in pairs:
            found[(signal["user_id"], signal["story_hash"])].append(signal)
    gone = []
    for both in found.values():
        if len(both) < 2:
            continue
        both.sort(key=_stronger_reading, reverse=True)
        stronger, weaker = both[0], both[1:]
        if any(signal.get("excluded") for signal in weaker) and not stronger.get("excluded"):
            signals.update_one({"_id": stronger["_id"]}, {"$set": {"excluded": True}})
        gone.extend(signal["_id"] for signal in weaker)
    if gone:
        signals.delete_many({"_id": {"$in": gone}})
    return len(gone)


def _carry_undo(r, move):
    """What the previous profile's cleared presses kept of stories since gone (cleared_presses_key) and the record of
    what its presses moved (press_moves_key), each moved to the new profile's hash entry by entry, HSCAN a page at a
    time, an entry the new hash holds for the same story staying as it is, written since the flip. The new hash lives
    at least as long as the previous one had left. Returns a Counter."""
    old, new = _old_key(move), _new_key(move)
    counted = Counter()
    for key_of, name in ((cleared_presses_key, "cleared_presses"), (press_moves_key, "press_records")):
        previous, current = key_of(*old), key_of(*new)
        lifetime = r.pttl(previous)
        if lifetime == -2:
            continue
        cursor = 0
        while True:
            cursor, entries = r.hscan(previous, cursor, count=HANDOVER_PAGE_SIZE)
            if entries:
                pipeline = r.pipeline(transaction=False)
                for story_hash, entry in entries.items():
                    pipeline.hsetnx(current, story_hash, entry)
                pipeline.hdel(previous, *entries)
                pipeline.execute()
                counted[name] += len(entries)
            if not int(cursor):
                break
        left = r.pttl(current)
        if lifetime > 0 and (left < 0 or left < lifetime):
            r.pexpire(current, lifetime)
    return counted


def _forget_kept_scores(r, key, every_site):
    """Forget the profile key's kept scores of every site, a page of its set of sites with scores (scored_sites_key)
    at a time. With every_site, first a new score generation for every site (apps/relevance/scorer.py), so a scoring
    that read its generations before keeps nothing it computed. Returns how many sites had scores."""
    if every_site:
        generations = score_generations_key(*key)
        pipeline = r.pipeline(transaction=False)
        pipeline.hset(generations, EVERY_SITE, uuid.uuid4().hex)
        pipeline.expire(generations, GENERATION_SECONDS)
        pipeline.execute()
    index = scored_sites_key(*key)
    forgotten = 0
    cursor = 0
    while True:
        cursor, feed_ids = r.sscan(index, cursor, count=HANDOVER_PAGE_SIZE)
        if feed_ids:
            pipeline = r.pipeline(transaction=False)
            pipeline.delete(*[scores_key(key.account_id, key.scope, feed_id) for feed_id in sorted(feed_ids)])
            pipeline.srem(index, *feed_ids)
            pipeline.execute()
            forgotten += len(feed_ids)
        if not int(cursor):
            return forgotten


def _tell_lists(r, move):
    """Every teammate's open list of a team site they see, forgotten and told relevance:ranked:<snapshot id> on their
    own channel, as a reset of the team's profile tells them (apps/relevance/reset.py), so each sorts again with the
    team's relevance where it now is. Returns how many lists."""
    team = Team.objects.filter(pk=move.team_id).first()
    if not team:
        return 0
    accounts = SimpleNamespace(team=team, member_names=team_site_map(team)["usernames"])
    return _forget_lists(r, None, _new_key(move), accounts)


def _leave_unless_own_use(r, move, used):
    """The previous owner's account out of the accounts that use relevance once the team's has moved off it, unless it
    uses relevance for itself: a profile of its own under any other scope, its own reads, saves or shares waiting to be
    collected, or a use since this finish read its last (LEAVE_SCRIPT). Returns whether it left."""
    if (
        MRelevanceProfile.objects(account_id=move.from_user_id, scope__ne=_old_key(move).scope)
        .only("id")
        .first()
    ):
        return False
    script = r.register_script(LEAVE_SCRIPT)
    own = profile_member(move.from_user_id, models.SCOPE_PERSONAL)
    left = script(
        keys=[models.RELEVANCE_ACCOUNTS_KEY, WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY],
        args=[move.from_user_id, repr(float(used)), own],
    )
    return bool(left)


def _log(move, what, counted):
    if counted:
        logging.info(
            " ---> Team %s's relevance %s from %s to %s: %s"
            % (
                move.team_id,
                what,
                move.from_user_id,
                move.to_user_id,
                ", ".join("%s %s" % (count, name) for name, count in sorted(counted.items())),
            )
        )
