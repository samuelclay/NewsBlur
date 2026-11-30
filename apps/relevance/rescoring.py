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

1. It takes the profile's waiting sites in one step, so a change made while it runs waits for the next rescoring.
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

Nothing here runs for an account that doesn't use relevance: the forgetting stops before asking for anything when no
profile it could reach is used (forgetting.py). An account that uses relevance pays three more Redis commands, in the
round trip that forgets (SADD and EXPIRE of its waiting sites, ZADD NX of its place among the profiles waiting), and
nothing more in the request."""

import secrets
import time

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
    reach to sort again, as the module docstring lays out. Returns {"sites", "stories", "scored", "lists"}: how many
    sites were waiting ("*" counts as every site it ranks), how many unread stories were found, how many were scored
    with their embedding, and how many open lists were told."""
    outcome = {"sites": 0, "stories": 0, "scored": 0, "lists": 0}
    r = relevance_redis()
    pipeline = r.pipeline(transaction=True)
    waiting_key = rescore_sites_key(*key)
    pipeline.smembers(waiting_key)
    pipeline.delete(waiting_key)
    waiting = pipeline.execute()[0]
    if not waiting:
        return outcome
    account = User.objects.select_related("profile").filter(pk=key.account_id).first()
    if not account or not has_relevance(account):
        return outcome
    accounts = site_accounts(account)
    if is_team_scope(key.scope) and not (
        accounts.team_id == team_id_of_scope(key.scope) and accounts.is_owner
    ):
        # rescoring.py: a team's profile whose account no longer holds that team ranks nothing there.
        return outcome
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
    return outcome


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
        pipeline.smembers(snapshots_key(person))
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
