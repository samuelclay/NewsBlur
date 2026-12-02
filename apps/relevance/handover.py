"""What a team taught Sort by relevance goes with the team when its owner hands it to a teammate
(apps/team/state_move.py, the background move of the team's state to the new owner's account).

A team's relevance is kept on the account that holds the team's sites, in the team's own scope
(apps/relevance/models.py team_scope): its presses with who made each, its people's signals and contributions,
removed ones among them, the reads still waiting to be collected, the learned profile with its reset date and
revision, and what the Undo of a cleared press and of a moved press kept. Every reader and writer of it asks
apps/team/accounts.py site_accounts which account that is, and so do the fetches that score the team's new
stories (apps/relevance/fetched.py): Team.state_holder_id, the previous owner's account until the move's flip
and the new owner's from the flip on. So nothing is copied before the flip, when nobody reads the new
account's scope and a copy would only have to be caught up, and two moments carry it:

- Right after the flip (team_relevance_flipped), the new owner's account joins the accounts that use relevance
  (RLVa), with the previous owner's last use, so fetches score the team where it now is, and everything the
  team's scope holds on the previous account moves to the new one (carry). From then on the previous account
  receives only what requests in flight at the flip write to it.
- At the move's finish, a couple of minutes later (team_relevance_finished), the final pass: under the
  previous profile's collection lease, what those requests wrote moves too and what is left of the team's
  scope on the previous account is cleared; then the scores kept on both accounts are forgotten, every
  teammate's open list of a team site is told once to sort again, the new account's profile asks for a
  rebuild, and the previous owner's account leaves RLVa unless it uses relevance for itself.

The hand over of a team never waits on its relevance nor fails because of it: neither moment raises, and the
move finishes whatever they leave. What the final pass cannot do now, because a collection still holds the
previous profile's lease, because the profile could not be carried, because a store failed (reported with the
team and the step), or because a request still under way at the flip wrote an Undo entry again while the pass
moved it, a carry of its own does later from the ids alone (carry_left_over, apps/relevance/tasks.py
CarryTeamRelevance): the same moves again from each account that still holds something of the team, then the
account holding the team settled once, asked for again while it still leaves something, CARRY_RETRY_SECONDS
apart, and given up visibly after the last. Until it has run, nothing the remaining carry needs on the
previous account is cleared, and nothing that depends on the profile moves before the profile; the team's
relevance on the new account is what has arrived, so a team whose profile has not arrived ranks as a new
team's would, then catches up and its lists are told to sort again. A reset of the team's relevance is refused
while the move runs (reset_refusal) and allowed once it is done, whether or not a carry of its own is still to
come: that reset stands, its profile over the previous one, and nothing dated before it moves, an Undo entry
from before it included. The final pass and a reset of the new account's profile never interleave: the pass
holds the new profile's collection lease, which a reset takes while it replaces the profile, from choosing the
profile through its last write; a reset that meets it waits as for any lease, a pass that meets a reset leaves
everything for later, and a reset that goes ahead after its wait is read again at the pass's end and followed.
A carry of its own carries only to a team whose hand overs are settled, and when a hand over moves the team on
while it writes, what it wrote follows the team in another carry of its own.

A person's own profile, personal in scope, never moves, the previous owner's and the new owner's included.

Where both accounts hold the same thing, a unique key decides which stands. A press on a story present on both
sides was made on the new account since the flip, and the new account's later press stands, with who made it.
A signal of the same person, story and kind on both sides keeps the longer read, and stays removed when either
side's was removed, as a collection keeps it (apps/relevance/signals.py); an open and a read of one story by
one person are one contribution, the stronger, as a collection makes them. Of two learned profiles, the one
reset later stands, and with no reset between them the one made first: it holds what the team learned before
the flip, while one made since holds only its use and at most what a rebuild learned from the presses made
since, which the rebuild this asks for learns again. Its attempt token is replaced as it moves, so a rebuild
that was working on it publishes nothing (apps/relevance/builder.py Attempt), as a reset replaces it. The team's
interests, learned and set by hand, with who set each, are kept on the profile (apps/relevance/interests.py), so
they move with it, and what AI matching keeps for them, the sites it asks about and what it answered, is named by the
profile's document (apps/relevance/verdicts.py), which moves in place, so it holds for the new account as it is.
A press or signal dated before the profile's reset is not carried, since the reset forgot it
(apps/relevance/reset.py).

Kept scores, score generations and open lists are derived, and are forgotten rather than moved: the previous
account's scores are reached by nothing once the flip has passed, the new account's were computed before the
profile and the team's training arrived, and each list is told to sort again, as a reset tells them. The next
opening or fetch scores again on the new account. So is a rescoring a change to the team's training asked for
on the previous account (apps/relevance/rescoring.py): its waiting sites and its place among the rescorings
waiting or being queued are forgotten with the previous profile's rebuild request, right after the flip and
again at the finish, since a rescoring there would run on an account that no longer holds the team's sites,
and every site it waited for is scored again on the new account once the finish has forgotten the team's kept
scores.

The previous owner's departure from the team during the move changes nothing here: the team's scope holds the
team's alone. Their presses as a teammate stay the team's, as a leaver's presses stay, their reading signals
go with their seat (apps/relevance/models.py delete_team_reading, on whichever account holds them), and
whatever they do on their own after leaving goes to their own profile, since no site of the team is ranked by
the team's taste for them any more (apps/relevance/access.py relevance_profile_for).

Every step works a page at a time, can stop and run again, and holds no lock across a loop: what has moved is
gone from the previous account, so a run again finds only what is left. The collection lease of the previous
account's profile is held at the flip only for the one script that moves its waiting reads, and by the final
pass through its carry, a lease no request waits on, since a collection that finds it held leaves the profile
to the one holding it.

What it costs a team that never used relevance: one Redis command at each of the two moments, whether the
previous owner's account uses relevance at all (RLVa), since a team's press and a list of it opened in
relevance order count that account there, and a read is noted for the team only once it is there. The finish
has to ask again: a teammate's first press, or first list opened, in flight at the flip can land on the
previous account after the flip asked. When the previous owner's account uses relevance for itself, the same
moment asks one more pipeline and at most two finds whether the team's scope holds anything, and stops there
when it doesn't."""

import calendar
import json
import re
import time
import uuid
from collections import Counter, defaultdict, namedtuple
from types import SimpleNamespace

from pymongo import UpdateOne
from pymongo.errors import BulkWriteError, DuplicateKeyError
from sentry_sdk import capture_message

from apps.relevance import models
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    QUEUING_RESCORES_KEY,
    REFRESH_REQUESTS_KEY,
    RESCORE_REQUESTS_KEY,
    SIGNAL_READ,
    WAITING_PROFILES_KEY,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    cleared_presses_key,
    drain_lease_key,
    draining_reads_key,
    is_team_scope,
    press_moves_key,
    profile_member,
    relevance_account_uses,
    relevance_redis,
    rescore_claim_key,
    rescore_sites_key,
    score_generations_key,
    scored_sites_key,
    scores_key,
    team_scope,
    waiting_reads_key,
)
from apps.relevance.refresh import mark_profile_used, request_refresh
from apps.relevance.reset import _forget_before, _forget_cleared_presses, _forget_lists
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
# handover.py: how long a pass waits for a collection of the previous account's profile to let its lease go. A
# collection takes a second or two. At the flip, one still running after this keeps the list it is draining,
# which the final pass moves; the final pass, which needs the lease, leaves everything to a carry of its own
# (carry_left_over).
COLLECTION_WAIT_SECONDS = 2
# handover.py: what Mongo answers for a write that would give an account a second document under a unique key.
DUPLICATE_KEY = 11000
# handover.py: how long a hand over's carry of its own waits before each attempt (apps/relevance/tasks.py
# CarryTeamRelevance), the first a minute after the move's finish left something, each twice the one before:
# eight attempts over about four and a quarter hours. A collection's lease lasts at most ten minutes and a
# profile's carry collides only with a press made in the same moment, so the first attempts finish what a
# lease or a collision left, and the later ones give a store that was away time to come back.
CARRY_RETRY_SECONDS = (60, 120, 240, 480, 960, 1920, 3840, 7680)

# handover.py: how a pass over a team's relevance ended (finish_carry, carry_left_over): everything carried,
# or nothing to carry; left because a collection still holds the previous profile's lease; left because a
# reset or a collection holds the new profile's; left because the profile could not be carried; left because a
# store failed; left because another hand over of the team is under way; carried, to an account a hand over
# has since moved the team from, which a carry of its own takes on to the account holding the team now;
# carried, all but the Undo entries a press wrote again on the account carried from while the pass moved them
# (UNDO_PAGE_SCRIPT), which the next pass carries.
DONE = "done"
WAITING_FOR_COLLECTION = "waiting_for_collection"
NEW_PROFILE_BUSY = "new_profile_busy"
PROFILE_NOT_CARRIED = "profile_not_carried"
STORE_FAILED = "store_failed"
MOVE_UNDER_WAY = "move_under_way"
HANDED_ON = "handed_on"
UNDO_WRITTEN_AGAIN = "undo_written_again"
# handover.py: what _carry_profile answers when a press on the new account made its profile again each time it
# tried.
PROFILE_LEFT = "profile_left"
# handover.py: what the Undo of a cleared press keeps as the moment it was cleared (apps/relevance/feedback.py
# _keep_cleared), as Python's isoformat writes a UTC time, the form apps/relevance/reset.py judges it by.
CLEARED_FORM = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{6})?$")

# handover.py: the ids a carry works from: the team, the account its relevance moves from and the one it moves
# to. A TeamStateMove has the same three, and the carry of its own builds one from them once the move's row is
# gone.
HandOver = namedtuple("HandOver", ["team_id", "from_user_id", "to_user_id"])

# handover.py: the reads waiting for the previous account's profile of the team moved to the new account's, in
# one step. KEYS: the previous profile's waiting list and the list a drain is working through, the new
# profile's waiting list, the profiles waiting (RLVw) and being collected (RLVc). ARGV: the most notes a list
# keeps, how long it is kept, the previous and the new profile's members, "1" when this holds the previous
# profile's collection lease, so no drain is working through its list, and "1" to put the new profile among
# those waiting whatever moved. The previous notes go after the new list's, which are newer, and the list is
# cut to its cap, newest first, as note_reads keeps it (apps/relevance/signals.py). The previous profile
# leaves the waiting set, and the collecting set too while no collection holds its lease, and the new one
# joins the waiting set when anything waited. Returns {notes moved, whether the previous profile was waiting}.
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
# handover.py: a page of Undo entries (cleared_presses_key, press_moves_key) a scan read, each moved or
# dropped in one step only while it still holds what was read. KEYS: the hash they were read from, and the
# hash an entry moves to. ARGV: for each entry its story hash, what was read of it, and "1" to move it, or "0"
# to drop it. An entry a press wrote again since it was read stays where it is, for the next pass, one gone
# since stays gone, and one the target holds for the same story already stays there. Returns {how many it took
# to move, how many it dropped, how many it left because a press wrote them again}.
UNDO_PAGE_SCRIPT = """
local moved, dropped, written_again = 0, 0, 0
for i = 1, #ARGV, 3 do
  local held = redis.call('HGET', KEYS[1], ARGV[i])
  if held == ARGV[i + 1] then
    if ARGV[i + 2] == '1' then
      redis.call('HSETNX', KEYS[2], ARGV[i], ARGV[i + 1])
      moved = moved + 1
    else
      dropped = dropped + 1
    end
    redis.call('HDEL', KEYS[1], ARGV[i])
  elseif held then
    written_again = written_again + 1
  end
end
return {moved, dropped, written_again}
"""
# handover.py: the previous owner's account taken out of the accounts that use relevance (KEYS[1], RLVa),
# unless it has used relevance since ARGV[2], its last use as the finish read it, or its own profile (ARGV[3])
# has reads, saves or shares waiting or being collected (KEYS[2], KEYS[3]). ARGV[1] is the account. Returns 1
# when it was taken out.
LEAVE_SCRIPT = """
local used = redis.call('ZSCORE', KEYS[1], ARGV[1])
if not used or tonumber(used) > tonumber(ARGV[2]) then return 0 end
if redis.call('SISMEMBER', KEYS[2], ARGV[3]) == 1 or redis.call('SISMEMBER', KEYS[3], ARGV[3]) == 1 then return 0 end
return redis.call('ZREM', KEYS[1], ARGV[1])
"""


class _Step:
    """The step a pass is at, named in what it reports when a store fails under it (_report)."""

    def __init__(self):
        self.name = "checking"


def team_relevance_flipped(move):
    """Right after a hand over's flip (apps/team/state_move.py run_state_move), for its TeamStateMove: the new owner's
    account joins the accounts that use relevance with the previous owner's last use, everything the team's scope holds
    on the previous account moves to the new one (carry), and the new account's profile asks for a rebuild. A team that
    never used relevance costs one Redis command. Returns a Counter of what moved, or None for such a team or when it
    stopped.

    It never raises, and waits on nothing but the previous profile's collection lease, at most COLLECTION_WAIT_SECONDS:
    the hand over of a team never waits on its relevance nor fails because of it. What it leaves, the list a collection
    still holds, the presses and signals of a profile it could not carry, or everything after a store failed, which it
    reports (_report), the move's finish carries, since the finish always comes after the flip."""
    step = _Step()
    try:
        r = relevance_redis()
        used = _team_relevance_use(r, move)
        if used is None:
            return None
        step.name = "accounts that use relevance"
        _join(r, move, used)
        carried, _ = carry(r, move, step)
        step.name = "rebuild request"
        request_refresh(_new_key(move))
    except Exception as error:
        # handover.py: any failure, a store away or a bulk write refused, is reported and left to the finish's
        # pass, which goes through every step again.
        _report(move, step.name, error, "at the flip")
        return None
    _log(move, "moved at the flip", carried)
    return carried


def team_relevance_finished(move):
    """At a hand over's finish, once its sites are all settled (apps/team/state_move.py run_state_move), the final
    pass (finish_carry). It never raises and never makes the move wait: whatever it leaves, because a collection still
    holds the previous profile's lease, the profile could not be carried, a store failed or a press wrote an Undo entry
    again while the pass moved it, a carry of its own finishes later (carry_left_over), asked for here. A hand over
    whose pass left nothing asks for nothing. Returns how the pass ended (DONE and the others)."""
    handover = HandOver(move.team_id, move.from_user_id, move.to_user_id)
    outcome = finish_carry(handover, "at the finish")
    if outcome != DONE:
        _ask_carry(handover, 1)
    return outcome


def carry_left_over(team_id, from_user_id, to_user_id, attempt, written=None):
    """A hand over's carry of its own (apps/relevance/tasks.py CarryTeamRelevance), attempt number attempt: the final
    pass again, from the ids alone, the move's row being gone. It carries to the account that holds the team's sites
    now, the new owner's, or another's when the team has been handed on since, so nothing is left on an account that no
    longer holds the team; and nothing when the team is back on the previous account, whose scope is the team's own
    again, or gone. While the pass still leaves something it asks for itself again, CARRY_RETRY_SECONDS later, and
    after the last attempt gives up visibly (_give_up). Returns how it ended.

    Each account it carries from has the moving part of the pass (finish_carry with own), which passes over one that
    holds nothing of the team, and the attempt then settles the holder once (settle_carry): what the holder holds from
    before the reset that stands is forgotten, its kept scores too, every teammate's open list is told to sort again
    and a rebuild is asked for, once however many accounts it carried from. An Undo entry a press wrote again on an
    account while the attempt moved it stays there and the attempt answers UNDO_WRITTEN_AGAIN and asks again. Only a
    request that read the holder before a hand over's flip writes to the account it flipped from, and such a request
    ends within seconds, while the next attempt comes a minute or more later and finds the entry as it is.

    It carries only to a holder that is settled. While another hand over of the team is under way (apps/team/sites.py
    team_moving) it leaves everything and tries again later, MOVE_UNDER_WAY, since that move carries the team's scope
    from the account it starts from, and that account changes only as the move ends. After its last move it reads
    who holds the team again: when a hand over has moved the team on since it read the holder, what it wrote follows
    the team, in a carry of its own on to the one holding the team now, which settles there, HANDED_ON. So the carry
    and any later hand over agree, and nothing stays on an account in the middle.

    written lists the accounts an earlier attempt may have written the team's relevance to, in the order written: each
    holder a pass was run toward, whether it ended, stopped on a store or met a hand over afterwards. Each attempt
    carries from the previous account and from each of them to the holder now (_sources), so what a pass left on an
    account the team has since moved on from is carried on, and asks again with the holder it carried to added to the
    list. One account is added an attempt at most, and only one that held the team, so the list stays as short as the
    attempts and the team's hand overs."""
    written = [account for account in dict.fromkeys(written or ()) if account != from_user_id]
    when = "in its own carry, attempt %s" % attempt
    asked = HandOver(team_id, from_user_id, to_user_id)
    try:
        team = Team.objects.filter(pk=team_id).first()
        sources = _sources(from_user_id, written, team.state_holder_id) if team else []
        moving = bool(sources) and team_moving(team)
    except Exception as error:
        # handover.py: the database away, reported and asked for again as any failed pass is.
        _report(asked, "team", error, when)
        _ask_carry(asked, attempt + 1, written)
        return STORE_FAILED
    if not sources:
        logging.info(
            " ---> Team %s's relevance needs no carry from %s any more: %s"
            % (team_id, from_user_id, "the team is gone" if not team else "the team is held there again")
        )
        return DONE
    if moving:
        logging.info(
            " ---> Team %s's relevance carry from %s waits for the team's hand over under way"
            % (team_id, from_user_id)
        )
        _ask_carry(asked, attempt + 1, written)
        return MOVE_UNDER_WAY
    holder_id = team.state_holder_id
    # handover.py: from here on a pass may write to the holder, which every later attempt carries from too.
    reached = list(dict.fromkeys(written + [holder_id]))
    handover = HandOver(team_id, from_user_id, holder_id)
    written_again = False
    for source in sources:
        outcome = finish_carry(HandOver(team_id, source, holder_id), when, own=True)
        if outcome == UNDO_WRITTEN_AGAIN:
            # handover.py: everything else moved; the entries a press wrote again wait for the next attempt.
            written_again = True
        elif outcome != DONE:
            _ask_carry(handover, attempt + 1, reached)
            return outcome
    try:
        holder = Team.objects.filter(pk=team_id).values_list("owner_id", "state_user_id").first()
    except Exception as error:
        # handover.py: the carry is done, and a run again finds what is left, if a hand over moved the team on
        # since.
        _report(handover, "holder after the carry", error, when)
        _ask_carry(handover, attempt + 1, reached)
        return STORE_FAILED
    holder_now = (holder[1] or holder[0]) if holder else None
    if holder_now and holder_now != holder_id:
        logging.info(
            " ---> Team %s was handed on to %s while its relevance was carried to %s, which it follows"
            % (team_id, holder_now, holder_id)
        )
        _ask_carry(HandOver(team_id, from_user_id, holder_now), 1, reached)
        return HANDED_ON
    outcome = settle_carry(handover, when)
    if outcome == DONE and written_again:
        outcome = UNDO_WRITTEN_AGAIN
    if outcome != DONE:
        _ask_carry(handover, attempt + 1, reached)
    return outcome


def _sources(from_user_id, written, holder_id):
    """The accounts a carry of its own carries from, the previous account first and then each one written to in the
    order written, but for the account holding the team now, whose scope is the team's own."""
    return [account for account in dict.fromkeys([from_user_id] + list(written)) if account != holder_id]


def finish_carry(handover, when, own=False):
    """The final pass over a hand over's team relevance (_final_pass), which never raises: a store that fails is
    reported, with the team and the step, and the pass answers STORE_FAILED. when says where it ran, for the report
    and the log, and own that it runs for one of the accounts a carry of its own carries from, moving only what that
    account holds (_final_pass). Returns how it ended."""
    step = _Step()
    try:
        outcome, done = _final_pass(relevance_redis(), handover, step, own)
    except Exception as error:
        # handover.py: any failure, a store away or a bulk write refused, is reported and left for the carry
        # of its own, which goes through every step again.
        _report(handover, step.name, error, when)
        return STORE_FAILED
    if outcome in (DONE, UNDO_WRITTEN_AGAIN):
        _log(handover, "finished moving %s" % when, done)
    else:
        logging.info(
            " ---> Team %s's relevance from %s to %s left for a carry of its own %s: %s"
            % (handover.team_id, handover.from_user_id, handover.to_user_id, when, outcome)
        )
    return outcome


def _final_pass(r, handover, step, own=False):
    """(how it ended, Counter of what it did): the last pass over what the team's scope holds on the previous account.
    It takes the previous profile's collection lease and holds it through the carry, so no collection writes there
    while it copies and none has a list or a place among the profiles waiting once it is done; a collection still
    holding the lease after COLLECTION_WAIT_SECONDS leaves everything as it is, the lists, the markers and the lease
    included, for a carry of its own. It takes the new profile's collection lease too, the one a reset of the team's
    relevance takes while it replaces the profile (apps/relevance/reset.py), and holds it from choosing the profile
    through the last write of what depends on it: a reset that meets the carry waits for it as for any lease, and a
    carry that meets a reset, or a collection of the new profile, leaves everything as it is and answers
    NEW_PROFILE_BUSY, for a carry of its own. Under both leases everything moves (carry) and what the new account holds
    from before the reset that stands is forgotten (_forget_before_standing_reset), unless the profile could not be
    carried, when nothing that depends on it moves either; then the previous account's kept scores and generations
    are cleared. Then the new account's kept scores are forgotten, every teammate's open list of a team site is told to
    sort again and the new account's profile asks for a rebuild (_settle_holder), and the previous owner's account
    leaves the accounts that use relevance unless it uses relevance for itself. A team that never used relevance costs
    one Redis command. A pass that left an Undo entry a press wrote again while it moved it answers UNDO_WRITTEN_AGAIN
    once everything else is done, so a carry of its own carries it.

    With own, it is one of the accounts a carry of its own carries from (carry_left_over), and moves only what that
    account holds: one that holds nothing of the team (_team_relevance_use) takes no lease and writes nothing, and
    only leaves the accounts that use relevance unless it uses relevance for itself (_leave_if_unused). The forgetting
    and the new account's steps are left to the carry of its own, which runs them once for all its accounts
    (_settle_carry)."""
    used = _team_relevance_use(r, handover, own=own)
    if used is None:
        if not own:
            return DONE, Counter()
        step.name = "accounts that use relevance"
        return DONE, _leave_if_unused(r, handover)
    step.name = "accounts that use relevance"
    _join(r, handover, used)
    old, new = _old_key(handover), _new_key(handover)
    step.name = "collection lease"
    with profile_lease(old, wait=COLLECTION_WAIT_SECONDS) as held:
        if not held:
            return WAITING_FOR_COLLECTION, Counter()
        step.name = "new profile's lease"
        with profile_lease(new, wait=COLLECTION_WAIT_SECONDS) as held_new:
            if not held_new:
                return NEW_PROFILE_BUSY, Counter()
            done, carried_all = carry(r, handover, step, final=True)
            if carried_all and not own:
                step.name = "forgetting before the reset that stands"
                done.update(_forget_before_standing_reset(r, handover))
        if not carried_all:
            return PROFILE_NOT_CARRIED, done
        step.name = "previous account's kept scores"
        done["previous_scores_forgotten"] = _forget_kept_scores(r, old, every_site=False)
        r.delete(score_generations_key(*old))
    if not own:
        done.update(_settle_holder(r, handover, step))
    step.name = "accounts that use relevance"
    done["previous_owner_left_relevance"] = _leave_unless_own_use(r, handover, used)
    return (UNDO_WRITTEN_AGAIN if done["undo_written_again"] else DONE), done


def _settle_holder(r, handover, step):
    """What the account holding the team needs once the team's relevance has arrived there: its kept scores forgotten,
    computed before the profile and the team's training arrived, every teammate's open list of a team site told to
    sort again, and a rebuild of its profile asked for. Returns a Counter."""
    new = _new_key(handover)
    settled = Counter()
    step.name = "new account's kept scores"
    settled["scores_forgotten"] = _forget_kept_scores(r, new, every_site=True)
    step.name = "open lists"
    settled["lists_told"] = _tell_lists(r, handover)
    step.name = "rebuild request"
    request_refresh(new)
    return settled


def _leave_if_unused(r, handover):
    """For an account a carry of its own finds holding nothing of the team: the account out of the accounts that use
    relevance unless it uses relevance for itself (_leave_unless_own_use), as the pass that emptied it would have done
    had it ended. One Redis command when it is not among them. Returns a Counter."""
    used = relevance_account_uses([handover.from_user_id]).get(handover.from_user_id)
    if used is None:
        return Counter()
    return Counter(previous_owner_left_relevance=_leave_unless_own_use(r, handover, used))


def settle_carry(handover, when):
    """The end of an attempt of a carry of its own, once every account it carries from is done and the team is still
    held where it carried to (_settle_carry), which never raises: a store that fails is reported, with the team and the
    step, and it answers STORE_FAILED. Returns how it ended."""
    step = _Step()
    try:
        settled = _settle_carry(relevance_redis(), handover, step)
    except Exception as error:
        # handover.py: reported and left for the next attempt, which settles again.
        _report(handover, step.name, error, when)
        return STORE_FAILED
    _log(handover, "settled %s" % when, settled)
    return DONE


def _settle_carry(r, handover, step):
    """Once for an attempt of a carry of its own, whatever it carried from how many accounts: what the account
    holding the team holds from before the reset that stands is forgotten (_forget_before_standing_reset), and the
    holder's steps follow (_settle_holder). Each can run again, and an attempt runs them whatever it moved itself,
    since the attempt before may have stopped among them.

    The holder's steps run when the holder has the team's profile, or has signals of the team without one. Signals
    arrive where no profile of the team exists when the collection that wrote them stopped before it counted the
    profile used, and a settle that stops before making it leaves them so for the next attempt: the profile is made
    then, as that collection makes it (apps/relevance/refresh.py mark_profile_used), so the rebuild asked for learns
    from them. Presses never arrive without one, since a press makes its profile before it is saved
    (apps/relevance/feedback.py record_press) and a carry moves the profile before the presses. A holder with neither
    costs one find more than the one of its profile. Returns a Counter."""
    step.name = "forgetting before the reset that stands"
    standing = _standing_profile(handover)
    settled = Counter()
    if standing:
        settled.update(_forget_before_standing_reset(r, handover, standing))
    else:
        new = _new_key(handover)
        if not MRelevanceSignal.objects(account_id=new.account_id, scope=new.scope).only("id").first():
            return settled
        step.name = "new account's profile"
        mark_profile_used(new)
        settled["profile_made"] = 1
    settled.update(_settle_holder(r, handover, step))
    return settled


def _ask_carry(handover, attempt, written=()):
    """Ask for a hand over's carry of its own, attempt number attempt, CARRY_RETRY_SECONDS later, with written, the
    accounts a pass may have written the team's relevance to (carry_left_over); past the last attempt, give up visibly
    instead (_give_up). Asking that fails is reported. Returns whether it was asked for."""
    if attempt > len(CARRY_RETRY_SECONDS):
        _give_up(handover, attempt - 1, written)
        return False
    # handover.py: apps/relevance/tasks.py imports this module.
    from apps.relevance.tasks import CarryTeamRelevance

    try:
        CarryTeamRelevance.apply_async(
            kwargs=dict(
                team_id=handover.team_id,
                from_user_id=handover.from_user_id,
                to_user_id=handover.to_user_id,
                attempt=attempt,
                written=list(written),
            ),
            countdown=CARRY_RETRY_SECONDS[attempt - 1],
        )
    except Exception as error:
        # handover.py: the broker away. Reported, as a carry that gave up is.
        _report(handover, "asking for its own carry", error, "attempt %s" % attempt)
        return False
    return True


def _report(handover, step, error, when):
    """A failed pass, logged and sent to Sentry once, naming the team, both accounts, where it ran, the step and the
    kind of error, and nothing a story, a title or an address holds."""
    message = "Team %s's relevance carry from %s to %s failed %s, at its %s: %s" % (
        handover.team_id,
        handover.from_user_id,
        handover.to_user_id,
        when,
        step,
        type(error).__name__,
    )
    logging.info(" ***> %s" % message)
    capture_message(message, level="error")


def _give_up(handover, attempts, written=()):
    """The carry of its own stopping after its last attempt, logged and sent to Sentry with what is left of the team's
    scope on the previous account, and on each account it may have written to that does not hold the team, where it
    stays until a carry is asked for by hand (apps/relevance/tasks.py CarryTeamRelevance)."""
    left = "; ".join(
        "on %s: %s" % (source, _left_on_previous_account(handover._replace(from_user_id=source)))
        for source in _sources(handover.from_user_id, written, handover.to_user_id)
    )
    message = (
        "Team %s's relevance was not all carried from %s to %s after %s attempts of its own carry; left %s"
        % (
            handover.team_id,
            handover.from_user_id,
            handover.to_user_id,
            attempts,
            left,
        )
    )
    logging.info(" ***> %s" % message)
    capture_message(message, level="error")


def _left_on_previous_account(handover):
    """What the team's scope holds on the previous account, as counts, for the report of a carry that gave up, or why
    it could not be counted."""
    old = _old_key(handover)
    try:
        r = relevance_redis()
        return (
            "%s profile, %s presses, %s signals, %s waiting reads, %s undo entries, collection lease %s"
            % (
                MRelevanceProfile.objects(account_id=old.account_id, scope=old.scope).count(),
                MRelevanceFeedback.objects(account_id=old.account_id, scope=old.scope).count(),
                MRelevanceSignal.objects(account_id=old.account_id, scope=old.scope).count(),
                r.llen(waiting_reads_key(*old)) + r.llen(draining_reads_key(*old)),
                r.hlen(cleared_presses_key(*old)) + r.hlen(press_moves_key(*old)),
                "held" if r.exists(drain_lease_key(*old)) else "free",
            )
        )
    except Exception as error:
        # handover.py: the report goes out whether or not the stores answer.
        return "not counted (%s)" % type(error).__name__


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


def carry(r, move, step, final=False):
    """Everything the team's scope holds on the previous account moved to the new one, as the module docstring lays
    out: the reads waiting, with the previous profile's rebuild request and rescoring forgotten (_forget_requests), the
    learned profile, then the presses, the signals and what the Undo of a cleared and of a moved press kept. Each step
    can run again and finds only what is left, and names itself in step, for what a failure reports.

    The profile comes first, with its reset date, and nothing that depends on it moves until it is on the new account:
    when a press made the new account's profile again each time it tried (_carry_profile), the presses, signals and
    Undo records stay where they are for a later pass, which judges them by the reset of the profile that stands.

    With final the caller holds the previous profile's collection lease, so the list a drain left moves too and the
    previous profile leaves the profiles being collected, and the new profile's, so no reset replaces it but one that
    went ahead after waiting, which the caller follows once the carry is done by forgetting what the new account holds
    from before the reset that stands (_forget_before_standing_reset). Without it, at the flip, while a reset of the
    team's relevance is refused (reset_refusal), the previous lease is taken for the waiting reads' one script when no
    collection holds it, and the new profile joins the profiles waiting whatever moved. Returns (Counter of what moved,
    whether the profile and everything after it were carried)."""
    carried = Counter()
    step.name = "waiting reads"
    if final:
        notes, waiting = _carry_waiting(r, move, held=True, always=False)
    else:
        with profile_lease(_old_key(move), wait=COLLECTION_WAIT_SECONDS) as held:
            notes, waiting = _carry_waiting(r, move, held=held, always=True)
    carried.update(notes=notes, waiting=waiting)
    step.name = "rebuild and rescoring requests"
    carried["rescoring_forgotten"] = _forget_requests(r, move)
    step.name = "profile"
    reset_date, profile = _carry_profile(move)
    if profile == PROFILE_LEFT:
        carried[PROFILE_LEFT] += 1
        return +carried, False
    if profile:
        carried[profile] += 1
    step.name = "presses"
    carried.update(_carry_presses(move, reset_date))
    step.name = "signals"
    carried.update(_carry_signals(move, reset_date))
    step.name = "undo records"
    carried.update(_carry_undo(r, move, reset_date))
    return +carried, True


def _standing_profile(move):
    """The new account's profile of the team, as {"_id", "reset_date"}, or None when it has none. One find."""
    new = _new_key(move)
    return (
        MRelevanceProfile.objects(account_id=new.account_id, scope=new.scope)
        .only("reset_date")
        .as_pymongo()
        .first()
    )


def _forget_before_standing_reset(r, move, standing=None):
    """The last of the writes a pass makes to the new account, once everything has moved: when a reset stands on the
    new account's profile (standing, or read again here), what the new account holds of the team from before that
    reset is forgotten as the reset forgets it: presses and signals dated before it, cleared presses' entries cleared
    before it, and the records of what presses moved made before it. Whatever date the pass judged by, so it forgets
    what this pass moved before a reset that went ahead after waiting for its lease (apps/relevance/reset.py), and what
    an earlier pass moved before one and then stopped on a store before it could forget it: the step can run again,
    and finds nothing more to forget once it has. A reset whose profile is replaced after this read forgets all of that
    itself, since its forgetting comes after its replacing. When no reset stands on the new profile it costs the one
    find. Returns a Counter."""
    new = _new_key(move)
    if standing is None:
        standing = _standing_profile(move)
    reset_date = (standing or {}).get("reset_date")
    if not reset_date:
        return Counter()
    presses, signals = _forget_before(new, reset_date)
    cleared = _forget_cleared_presses(r, new, reset_date)
    records = _drop_records_before(r, press_moves_key(*new), reset_date)
    return Counter(
        presses_forgotten=presses,
        signals_forgotten=signals,
        cleared_presses_forgotten=cleared,
        press_records_forgotten=records,
    )


def _forget_requests(r, move):
    """The previous profile's rebuild request and its rescoring, the sites a change to the team's training left waiting
    to be scored again there or claimed by a rescoring and its place among the profiles waiting for a rescoring or
    being queued for one (apps/relevance/rescoring.py), forgotten in one round trip. A rebuild or a rescoring of a
    team's profile on an account that no longer holds the team serves nothing, and the rescoring is not lost: the
    finish forgets every score kept for the team on either account, so the next opening or fetch scores each site
    again on the new account, with the training the settle moved there. A rescoring a minute's run has already queued
    finds nothing waiting, and one that took the profile before this finds the team no longer held. Returns whether a
    rescoring was waiting.
    """
    old = _old_key(move)
    pipeline = r.pipeline(transaction=False)
    pipeline.zrem(REFRESH_REQUESTS_KEY, profile_member(*old))
    pipeline.delete(rescore_sites_key(*old), rescore_claim_key(*old))
    pipeline.zrem(RESCORE_REQUESTS_KEY, profile_member(*old))
    pipeline.zrem(QUEUING_RESCORES_KEY, profile_member(*old))
    _, sites, waiting, queuing = pipeline.execute()
    return int(bool(sites or waiting or queuing))


def _old_key(move):
    return RelevanceProfileKey(move.from_user_id, team_scope(move.team_id))


def _new_key(move):
    return RelevanceProfileKey(move.to_user_id, team_scope(move.team_id))


def _team_relevance_use(r, move, own=False):
    """The previous owner's last use of relevance, a Unix time, when the team's scope holds anything on either account,
    or None for a team that never used relevance. One Redis command when the previous owner's account isn't among the
    accounts that use relevance: every press and every list opened in relevance order puts it there, and a read is
    noted for the team only once it is there, so it holds nothing in any scope. When it is, perhaps for its own use
    alone, one pipeline asks whether the
    scope has reads waiting, kept scores or Undo records on the previous account, and then at most two finds whether
    it has a profile on either account or a signal on the previous one.

    With own, for one of the accounts a carry of its own carries from, the question is whether that account alone
    holds anything of the team, since the carry settles the account holding the team once for all of them
    (_settle_carry): the same pipeline, then at most three finds whether it has a profile, a press or a signal of the
    team. The account may have left the accounts that use relevance since, at the end of a later hand over's move from
    it, with what a carry wrote to it after that move read it still there: the pipeline and the finds decide, and the
    use is the new account's, or now."""
    accounts = [move.from_user_id, move.to_user_id] if own else [move.from_user_id]
    uses = relevance_account_uses(accounts)
    used = uses.get(move.from_user_id)
    if used is None:
        if not own:
            return None
        used = uses.get(move.to_user_id) or time.time()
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
    either = [move.from_user_id, move.to_user_id]
    if not own and MRelevanceProfile.objects(account_id__in=either, scope=scope).only("id").first():
        return used
    held = (MRelevanceProfile, MRelevanceFeedback, MRelevanceSignal) if own else (MRelevanceSignal,)
    for document in held:
        if document.objects(account_id=move.from_user_id, scope=scope).only("id").first():
            return used
    return None


def _join(r, move, used):
    """The new owner's account among those that use relevance, as recently as the previous owner's last use or its
    own, whichever is later, so a fetch of the team's sites scores the team's profile where it now is
    (apps/relevance/fetched.py) and orders it among the profiles it scores as before."""
    r.zadd(models.RELEVANCE_ACCOUNTS_KEY, {move.to_user_id: used}, gt=True)


def _carry_waiting(r, move, held, always):
    """(notes moved, whether the previous profile was waiting) of the reads waiting for the previous account's profile
    of the team, moved to the new account's (CARRY_WAITING_SCRIPT). held says the caller holds the previous profile's
    collection lease, so the list a stopped drain left moves too; without it a collection still running keeps its
    list and writes its signals to the previous account, which the final pass carries under the lease."""
    old, new = _old_key(move), _new_key(move)
    script = r.register_script(CARRY_WAITING_SCRIPT)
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


def _previous_stands(previous, current):
    """Whether the previous account's profile stands over the new account's: the one reset later stands, a reset being
    someone's choice to start the team's relevance again (apps/relevance/reset.py), which a reset made on the new
    account while a carry of its own was still to come is; with no reset on either, or the same, the one made first,
    which holds what the team learned before the flip."""
    previous_reset, current_reset = previous.get("reset_date"), current.get("reset_date")
    if previous_reset != current_reset and (previous_reset or current_reset):
        return bool(previous_reset) and (not current_reset or previous_reset > current_reset)
    return _made_first(previous, current)


def _carry_profile(move):
    """(the reset date of the profile that stands on the new account, what happened, or None when nothing was there to
    move) of the learned profile: moved to the new account in place, keeping its id, revision, what it learned and its
    reset date, with a new attempt token, when the new account has none or one the previous stands over
    (_previous_stands), which goes; or left for the new account's, which stands, the previous one going. The later use
    of the two is kept either way. The new account's profile goes only while it is still as read. A press that makes
    the new account's profile between the two writes, or a reset that replaces it, makes it try again, and after three
    such tries it answers PROFILE_LEFT, the previous profile still where it was, so that nothing depending on it moves
    until a later pass carries it."""
    profiles = MRelevanceProfile._get_collection()
    old, new = _old_key(move), _new_key(move)
    fields = {"created_date": 1, "used_date": 1, "reset_date": 1}
    for _ in range(3):
        previous = profiles.find_one({"account_id": old.account_id, "scope": old.scope}, fields)
        current = profiles.find_one({"account_id": new.account_id, "scope": new.scope}, fields)
        if not previous:
            return (current or {}).get("reset_date"), None
        if current and not _previous_stands(previous, current):
            if previous.get("used_date"):
                profiles.update_one({"_id": current["_id"]}, {"$max": {"used_date": previous["used_date"]}})
            profiles.delete_one({"_id": previous["_id"], "account_id": old.account_id})
            return current.get("reset_date"), "profile_kept_on_new_account"
        update = {"$set": {"account_id": new.account_id, "attempt": uuid.uuid4().hex}}
        if current and current.get("used_date"):
            update["$max"] = {"used_date": current["used_date"]}
        if current:
            # handover.py: only while it is still the profile as read, so a reset that replaced it since,
            # keeping its id (apps/relevance/reset.py), is never taken away; the next try reads it and lets it
            # stand.
            replaced = profiles.delete_one({"_id": current["_id"], "reset_date": current.get("reset_date")})
            if not replaced.deleted_count:
                continue
        try:
            profiles.update_one({"_id": previous["_id"], "account_id": old.account_id}, update)
        except DuplicateKeyError:
            continue
        return previous.get("reset_date"), "profile_moved"
    return None, PROFILE_LEFT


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


def _carry_undo(r, move, reset_date):
    """What the previous profile's cleared presses kept of stories since gone (cleared_presses_key) and the record of
    what its presses moved (press_moves_key), each moved to the new profile's hash entry by entry, HSCAN a page at a
    time, an entry the new hash holds for the same story staying as it is, written since the flip. An entry from
    before reset_date, the reset of the profile that stands, goes instead, as that reset forgot it
    (apps/relevance/reset.py): a cleared press's entry cleared before it, or whose time is not one a clear writes, and a
    record of what a press moved made before it, so no Undo puts back what the reset forgot. Each page moves or drops
    its entries in one script, each only while it still holds what the scan read (UNDO_PAGE_SCRIPT), so an entry a
    press wrote again meanwhile is left where it is rather than lost, and counted as undo_written_again, for which the
    pass asks for another (_final_pass). The counts are of what the script took. The new hash lives at least as long
    as the previous one had left. Returns a Counter."""
    old, new = _old_key(move), _new_key(move)
    counted = Counter()
    page_script = r.register_script(UNDO_PAGE_SCRIPT)
    for key_of, name in ((cleared_presses_key, "cleared_presses"), (press_moves_key, "press_records")):
        previous, current = key_of(*old), key_of(*new)
        lifetime = r.pttl(previous)
        if lifetime == -2:
            continue
        cursor = 0
        moved = 0
        while True:
            cursor, entries = r.hscan(previous, cursor, count=HANDOVER_PAGE_SIZE)
            if entries:
                args = []
                for story_hash, entry in entries.items():
                    forgotten = bool(reset_date) and _from_before(name, entry, reset_date)
                    args.extend([story_hash, entry, "0" if forgotten else "1"])
                taken, dropped, written_again = page_script(keys=[previous, current], args=args)
                moved += int(taken)
                counted["%s_forgotten" % name] += int(dropped)
                counted["undo_written_again"] += int(written_again)
            if not int(cursor):
                break
        counted[name] += moved
        left = r.pttl(current)
        if moved and lifetime > 0 and (left < 0 or left < lifetime):
            r.pexpire(current, lifetime)
    return counted


def _from_before(name, entry, reset_date):
    """Whether an Undo entry was written before reset_date, by what it holds: a cleared press's (name
    "cleared_presses") by when it was cleared, in the form apps/relevance/feedback.py _keep_cleared writes and
    apps/relevance/reset.py judges, and a record of what a press moved (apps/relevance/moves.py) by when it was
    pressed (t, a Unix time). One whose time can't be read counts as before, as a reset forgets it."""
    try:
        held = json.loads(entry)
    except (TypeError, ValueError):
        return True
    if not isinstance(held, dict):
        return True
    if name == "cleared_presses":
        cleared = held.get("cleared")
        return (
            not (isinstance(cleared, str) and CLEARED_FORM.match(cleared)) or cleared < reset_date.isoformat()
        )
    try:
        return float(held.get("t")) < calendar.timegm(reset_date.timetuple())
    except (TypeError, ValueError):
        return True


def _drop_records_before(r, key, reset_date):
    """The records of what presses moved (press_moves_key) made before reset_date taken out of a profile's hash, HSCAN
    a page at a time, as a reset made then would have taken them, each in one script only while it still holds what
    the scan read (UNDO_PAGE_SCRIPT), so a press that writes the record of its story again meanwhile keeps its new
    record, which is the one to keep. Returns how many went."""
    page_script = r.register_script(UNDO_PAGE_SCRIPT)
    dropped = 0
    cursor = 0
    while True:
        cursor, entries = r.hscan(key, cursor, count=HANDOVER_PAGE_SIZE)
        args = []
        for story_hash, entry in entries.items():
            if _from_before("press_records", entry, reset_date):
                args.extend([story_hash, entry, "0"])
        if args:
            dropped += int(page_script(keys=[key, key], args=args)[1])
        if not int(cursor):
            return dropped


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
