"""Scoring again, in the background, the kept relevance scores a change to training forgot, and telling the lists open
in relevance order that the change can reach to sort again.

A change to training forgets the kept scores it can reach (apps/relevance/forgetting.py), so nothing is ever answered
from training that has changed. Forgetting alone leaves those stories to be scored when a list holding them opens: at
most SCORED_IN_REQUEST of them in that request, the rest placed in Neutral until the list's background ranking places
them (apps/relevance/order.py), and a list already open keeps the order it opened with. So the forgetting also asks
for a rescoring of each profile it forgot scores of, in the round trip it makes anyway (ask_rescore): the sites go into
the profile's set of sites waiting (RLVp, rescore_sites_key), or "*" for every site it ranks, and the profile into the
profiles waiting (RLVx), due RESCORE_DEBOUNCE_SECONDS later unless it is waiting already, so however many changes come
in that time they end as one rescoring, as presses end as one rebuild (apps/relevance/refresh.py). A task every
minute queues the rescorings that are due, taken and settled as rebuild requests are (RLVy holds those being queued),
and each runs rescore_profile, never inside a request:

1. It claims the profile's waiting sites in one step (CLAIM_SCRIPT): they move from the waiting set to the profile's
   claim (RLVj, rescore_claim_key), which names the run and when it began, so a change made while it runs gathers in
   the waiting set again for the run after, and nothing is scored twice. A claim another run holds and began less
   than RESCORE_CLAIM_STALE_SECONDS ago (longer than any run lasts) is that run's: this one leaves everything as it is.
   An older claim belongs to a run that stopped without finishing, a worker killed by its hard time limit or lost:
   its sites join this run's claim and are scored now. Claiming also asks for one more rescoring of the profile, due
   when its claim would be that old, unless one is already asked for, so a run that stops is always taken over.
2. It reads the newest RESCORE_STORIES unread stories of those sites on the account the profile is kept on, its
   person's own sites, or the team's sites on the account holding them, as an opening reads its candidates
   (apps/relevance/order.py list_candidates), and scores them RANKING_BATCH at a time, keeping them as a list's
   request keeps its own (apps/relevance/scorer.py score_list), waiting for the search index as a task can. A score
   kept since the forgetting, by an opening or a fetch, is read and not computed again. Running out of time stops it
   where it is.
3. It tells every list open in relevance order that the change can reach, once each,
   relevance:ranked:<snapshot id> on its person's own channel, the message a background ranking ends with
   (apps/relevance/order.py rank_list), so the list offers to sort again: for a person's own profile, their lists
   holding one of the sites; for a team's, each teammate's lists holding one of the sites that they see. A list
   holding none of them is told nothing. The open list keeps its order until its person sorts again, and its next
   opening reads the scores kept here.
4. Only then does it let the claim go (FINISH_SCRIPT), while it is still its own: when changes gathered meanwhile, the
   profile's next rescoring is asked for RESCORE_DEBOUNCE_SECONDS from then (or sooner when it already was);
   otherwise the rescoring the claim asked for as its safeguard is dropped. A run that fails gives its claim back
   (RELEASE_SCRIPT) before the failure is raised: its sites rejoin the waiting ones and the rescoring is asked again,
   so the next run scores them and tells the lists.

Nothing here runs for an account that doesn't use relevance: the forgetting stops before asking for anything when no
profile it could reach is used (forgetting.py). An account that uses relevance pays three more Redis commands, in the
round trip that forgets (SADD and EXPIRE of its waiting sites, ZADD NX of its place among the profiles waiting), and
nothing more in the request."""

import secrets
import time
import uuid

import redis
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User

from apps.relevance import vectors
from apps.relevance.access import has_relevance
from apps.relevance.models import (
    QUEUING_RESCORES_KEY,
    RESCORE_REQUESTS_KEY,
    is_team_scope,
    profile_member,
    relevance_redis,
    rescore_claim_key,
    rescore_sites_key,
    snapshot_info_key,
    snapshots_key,
    team_id_of_scope,
)
from apps.relevance.order import (
    ALL_SITES,
    CANDIDATES_CAP,
    RANKING_BATCH,
    list_candidates,
)
from apps.relevance.refresh import queue_due_refreshes
from apps.relevance.scorer import EVERY_SITE, ranks_site, score_list
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts
from apps.team.folders import team_site_map
from utils import log as logging
from utils.feed_functions import chunks

# rescoring.py: how long after a change to training its rescoring is due, unless one is waiting already. Changes from
# the trainer come seconds apart, and the minute's task that queues the rescorings adds up to a minute.
RESCORE_DEBOUNCE_SECONDS = 10
# rescoring.py: how long a profile's waiting sites are kept if no rescoring ever takes them: far longer than a
# rescoring waits to be queued, and short enough that a set nothing takes leaves no trace.
RESCORE_SITES_SECONDS = 24 * 60 * 60
# rescoring.py: the most unread stories one rescoring scores, the newest, as many as an opening ranks.
RESCORE_STORIES = CANDIDATES_CAP
# rescoring.py: the sorted sets of rescorings waiting and being queued, which apps/relevance/refresh.py takes and
# settles as it does rebuild requests.
RESCORE_KEYS = (RESCORE_REQUESTS_KEY, QUEUING_RESCORES_KEY)
# rescoring.py: the source a rescoring's reading of unread stories is counted under (apps/reader/metrics.py).
RESCORE_SOURCE = "other"
# rescoring.py: how long after a run claims its sites the claim counts as abandoned, by a run that stopped without
# finishing or giving it back: far longer than a run may last (apps/relevance/tasks.py RescoreTrainedProfile's hard
# limit, order.py RANKING_SECONDS) with the wait for a worker, as a rebuild request's QUEUING_SECONDS is.
RESCORE_CLAIM_STALE_SECONDS = 5 * 60
# rescoring.py: what claiming answers.
CLAIMED = "claimed"
BUSY = "busy"
NOTHING = "nothing"

# rescoring.py: claim a profile's waiting sites for one run. KEYS[1] is its waiting set (rescore_sites_key), KEYS[2] its
# claim (rescore_claim_key, a hash of run, at and sites, the sites comma joined) and KEYS[3] the rescorings waiting
# (RLVx). ARGV[1] is the run's token, ARGV[2] now, ARGV[3] how old a claim is when abandoned, ARGV[4] how long a claim
# and a waiting set live, ARGV[5] the profile's member in KEYS[3] and ARGV[6] when the safeguard rescoring is due. A
# claim younger than ARGV[3] is another run's at work: nothing changes and {"busy"} is answered. Otherwise the
# waiting sites and an abandoned claim's are claimed together for this run, the safeguard is asked for (ZADD NX), and
# {"claimed", site...} is answered, or {"nothing"} with no site to claim.
CLAIM_SCRIPT = """
local held = redis.call('HMGET', KEYS[2], 'run', 'at', 'sites')
if held[1] and tonumber(held[2]) > tonumber(ARGV[2]) - tonumber(ARGV[3]) then
  return {'busy'}
end
local seen, sites = {}, {}
local function claim(site)
  if not seen[site] then
    seen[site] = true
    sites[#sites + 1] = site
  end
end
for _, site in ipairs(redis.call('SMEMBERS', KEYS[1])) do
  claim(site)
end
if held[3] then
  for site in string.gmatch(held[3], '[^,]+') do
    claim(site)
  end
end
redis.call('DEL', KEYS[1])
if #sites == 0 then
  redis.call('DEL', KEYS[2])
  return {'nothing'}
end
redis.call('HSET', KEYS[2], 'run', ARGV[1], 'at', ARGV[2], 'sites', table.concat(sites, ','))
redis.call('EXPIRE', KEYS[2], ARGV[4])
redis.call('ZADD', KEYS[3], 'NX', ARGV[6], ARGV[5])
local answer = {'claimed'}
for _, site in ipairs(sites) do
  answer[#answer + 1] = site
end
return answer
"""
# rescoring.py: let a run's claim go once it is done. KEYS and the member as CLAIM_SCRIPT's; ARGV[1] the run's token,
# ARGV[2] the member and ARGV[3] when a rescoring of changes gathered meanwhile is due. Only while the claim is the
# run's own: it is deleted, and the profile's waiting rescoring is due at ARGV[3] or sooner when sites gathered
# meanwhile (ZADD LT, which adds one missing), or dropped when none did. Returns 1 when it was the run's own.
FINISH_SCRIPT = """
if redis.call('HGET', KEYS[2], 'run') ~= ARGV[1] then
  return 0
end
redis.call('DEL', KEYS[2])
if redis.call('EXISTS', KEYS[1]) == 1 then
  redis.call('ZADD', KEYS[3], 'LT', ARGV[3], ARGV[2])
else
  redis.call('ZREM', KEYS[3], ARGV[2])
end
return 1
"""
# rescoring.py: give a failed run's claim back. KEYS as CLAIM_SCRIPT's; ARGV[1] the run's token, ARGV[2] the member,
# ARGV[3] when its rescoring is due again and ARGV[4] how long the waiting set lives. Only while the claim is the run's
# own: its sites rejoin the waiting ones, the claim goes, and the rescoring is due at ARGV[3] or sooner (ZADD LT).
# Returns 1 when it was the run's own.
RELEASE_SCRIPT = """
if redis.call('HGET', KEYS[2], 'run') ~= ARGV[1] then
  return 0
end
local sites = redis.call('HGET', KEYS[2], 'sites') or ''
for site in string.gmatch(sites, '[^,]+') do
  redis.call('SADD', KEYS[1], site)
end
redis.call('EXPIRE', KEYS[1], ARGV[4])
redis.call('DEL', KEYS[2])
redis.call('ZADD', KEYS[3], 'LT', ARGV[3], ARGV[2])
return 1
"""


def ask_rescore(key, feed_ids=None, now=None):
    """A function that adds to a pipeline the request to score again the profile key's kept scores of these sites, or
    of every site it ranks when feed_ids is None: the sites into its waiting set (rescore_sites_key), which lives
    RESCORE_SITES_SECONDS from its last request, and the profile among those waiting, due RESCORE_DEBOUNCE_SECONDS
    from now unless it is waiting already. Three commands, for apps/relevance/scorer.py forget_scores to send in its
    own round trip."""
    now = time.time() if now is None else now
    fields = [EVERY_SITE] if feed_ids is None else sorted({str(int(feed_id)) for feed_id in feed_ids})

    def asking(pipeline):
        waiting = rescore_sites_key(*key)
        pipeline.sadd(waiting, *fields)
        pipeline.expire(waiting, RESCORE_SITES_SECONDS)
        pipeline.zadd(RESCORE_REQUESTS_KEY, {profile_member(*key): now + RESCORE_DEBOUNCE_SECONDS}, nx=True)

    return asking


def queue_due_rescores(queue, now=None):
    """Queue a rescoring with queue(key) for each profile whose rescoring is due, taken and settled as rebuild
    requests are (apps/relevance/refresh.py queue_due_refreshes), and return their RelevanceProfileKeys."""
    return queue_due_refreshes(queue, now=now, keys=RESCORE_KEYS)


def rescore_profile(key):
    """Score again the profile key's unread stories on the sites waiting for it, and tell the open lists those sites
    reach to sort again, as the module docstring lays out. Returns {"claim", "sites", "stories", "scored", "lists"}:
    what claiming answered (CLAIMED, BUSY or NOTHING), how many sites were claimed ("*" counts as every site it ranks),
    how many unread stories were found, how many were scored with their embedding, and how many open lists were told.
    A failure gives the claim back and is raised."""
    outcome = {"claim": NOTHING, "sites": 0, "stories": 0, "scored": 0, "lists": 0}
    token = uuid.uuid4().hex
    claimed, waiting = _claim(key, token)
    outcome["claim"] = claimed
    if claimed != CLAIMED:
        return outcome
    try:
        _rescore(key, waiting, outcome)
    except Exception:
        # rescoring.py: whatever a run raises, the store or the index away or a bug, its sites must not be lost: the
        # claim goes back to the waiting sites with the rescoring asked again, and the failure is raised as it was.
        _settle(RELEASE_SCRIPT, key, token, RESCORE_SITES_SECONDS)
        raise
    _settle(FINISH_SCRIPT, key, token)
    return outcome


def _claim(key, token):
    """(what CLAIM_SCRIPT answered, the claimed sites) for this run of the profile key's rescoring, one round trip."""
    now = time.time()
    answer = relevance_redis().eval(
        CLAIM_SCRIPT,
        3,
        rescore_sites_key(*key),
        rescore_claim_key(*key),
        RESCORE_REQUESTS_KEY,
        token,
        now,
        RESCORE_CLAIM_STALE_SECONDS,
        RESCORE_SITES_SECONDS,
        profile_member(*key),
        now + RESCORE_CLAIM_STALE_SECONDS,
    )
    return answer[0], set(answer[1:])


def _settle(script, key, token, *extra):
    """Run FINISH_SCRIPT or RELEASE_SCRIPT for this run's claim, one round trip."""
    relevance_redis().eval(
        script,
        3,
        rescore_sites_key(*key),
        rescore_claim_key(*key),
        RESCORE_REQUESTS_KEY,
        token,
        profile_member(*key),
        time.time() + RESCORE_DEBOUNCE_SECONDS,
        *extra,
    )


def _rescore(key, waiting, outcome):
    """Score the profile key's unread stories on the claimed sites and tell the lists they reach, into outcome."""
    account = User.objects.select_related("profile").filter(pk=key.account_id).first()
    if not account or not has_relevance(account):
        return
    accounts = site_accounts(account)
    if is_team_scope(key.scope) and not (
        accounts.team_id == team_id_of_scope(key.scope) and accounts.is_owner
    ):
        # rescoring.py: a team's profile whose account no longer holds that team ranks nothing there.
        return
    sites = None if EVERY_SITE in waiting else {int(field) for field in waiting if field.isdigit()}
    usersubs = [
        sub
        for sub in accounts.subscriptions(active=True)
        if ranks_site(key, accounts, sub.feed_id) and (sites is None or sub.feed_id in sites)
    ]
    outcome["sites"] = len(usersubs) if sites is None else len(sites)
    try:
        candidates, _ = list_candidates(
            account, usersubs, "unread", None, None, accounts, RESCORE_SOURCE, secrets.token_hex(5)
        )
        story_hashes = [story_hash for story_hash, _ in candidates][:RESCORE_STORIES]
        outcome["stories"] = len(story_hashes)
        for batch in chunks(story_hashes, RANKING_BATCH):
            answer, _ = score_list(
                key,
                [{"story_hash": story_hash, "story_feed_id": feed_id_of(story_hash)} for story_hash in batch],
                load=lambda asked: Feed.format_stories(MStory.objects(story_hash__in=asked)),
                limit=len(batch),
                account=account,
                wait=vectors.TASK_WAIT_SECONDS,
            )
            outcome["scored"] += sum(1 for entry in answer.values() if not entry.pending)
    except SoftTimeLimitExceeded:
        logging.debug(" ---> ~FBRelevance rescoring of %s:%s ran out of time" % key)
    outcome["lists"] = tell_lists(key, accounts, account, sites)


def tell_lists(key, accounts, user, sites=None):
    """Tell each list open in relevance order that the profile key ranks a story of (ranked_lists), among the lists
    holding one of these sites when sites are given, to sort again: relevance:ranked:<snapshot id> once on its
    person's own channel. accounts are the SiteAccounts of user, the person whose profile it is or, for a team's, any
    teammate. Returns how many lists were told."""
    lists, names = ranked_lists(relevance_redis(), key, accounts, user, sites)
    if lists:
        announce = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).pipeline(transaction=False)
        for person, snapshot in lists:
            announce.publish(names[person], "relevance:ranked:%s" % snapshot)
        announce.execute()
    return len(lists)


def ranked_lists(r, key, accounts, user, sites=None):
    """([(person id, snapshot)], {person id: username}) of the lists open in relevance order that the profile key
    ranks a story of: for a person's own profile, user's lists holding a site of their own; for a team's, every
    teammate's lists holding a team site they see. With sites, only the lists holding one of these sites, for a
    team's one that teammate sees. A list naming no sites (apps/relevance/order.py ALL_SITES) holds every site its
    person reads. accounts are user's SiteAccounts; for a team's, user is any teammate. Two round trips at most: the
    people's snapshots, and what each holds."""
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
        pipeline.zrange(snapshots_key(person), 0, -1)
    snapshots = [
        (person, snapshot) for person, held in zip(people, pipeline.execute()) for snapshot in sorted(held)
    ]
    if not snapshots:
        return [], names
    pipeline = r.pipeline(transaction=False)
    for person, snapshot in snapshots:
        pipeline.hget(snapshot_info_key(person, snapshot), "feeds")
    lists = []
    for (person, snapshot), feeds in zip(snapshots, pipeline.execute()):
        if ranked is None:
            reached = None if sites is None else set(sites) - accounts.team_feed_ids
        else:
            reached = ranked[person] if sites is None else ranked[person] & set(sites)
        if feeds == ALL_SITES:
            # rescoring.py: a list naming no sites holds every site its person reads, their own and the team sites
            # they see, so their own profile ranks it, and the team's does when they see any team site.
            ranks = True if reached is None else bool(reached)
        else:
            held = {int(feed_id) for feed_id in (feeds or "").split(",") if feed_id}
            if reached is None:
                ranks = bool(held - accounts.team_feed_ids)
            else:
                ranks = bool(held & reached)
        if ranks:
            lists.append((person, snapshot))
    return lists, names
