"""Relevance tasks: turning the reads waiting for each profile into signals and mirroring its people's saves and
shares (apps/relevance/signals.py collect_signals), for the profiles that have reads, saves or shares waiting, and
those whose last collection never finished; rebuilding what a profile has learned (apps/relevance/builder.py
refresh_profile) when a press or a collection asked for it (apps/relevance/refresh.py) and every night for the
profiles used lately; scoring a fetch's new stories for the profiles that rank their site
(apps/relevance/fetched.py); for a list opened in relevance order, ranking the stories its opening couldn't and
starting what relevance needs on a person's sites (apps/relevance/order.py); scoring again what a change to
training forgot, telling the open lists it reaches (apps/relevance/rescoring.py); learning a profile's interests from
its presses (apps/relevance/interests.py) and asking AI matching about an opened list's stories
(apps/relevance/matching.py); and finishing what a team's hand over left of carrying its relevance to the new owner's
account (apps/relevance/handover.py)."""

import datetime

from django.contrib.auth.models import User

from apps.relevance.access import RelevanceProfileKey
from apps.relevance.builder import refresh_profile
from apps.relevance.fetched import (
    FETCH_SCORING_SECONDS,
    FETCH_SCORING_SOFT_SECONDS,
    score_fetched_stories,
    start_relevance,
)
from apps.relevance.handover import carry_left_over
from apps.relevance.interests import learn_interests
from apps.relevance.matching import MATCHING_SECONDS, MATCHING_SOFT_SECONDS, match_list
from apps.relevance.models import (
    COLLECTING_PROFILES_KEY,
    WAITING_PROFILES_KEY,
    is_stored_scope,
    relevance_redis,
)
from apps.relevance.order import RANKING_SECONDS, RANKING_SOFT_SECONDS, rank_list
from apps.relevance.refresh import (
    USED_DAYS,
    mark_profile_used,
    profiles_used_since,
    queue_due_refreshes,
    request_refresh,
)
from apps.relevance.rescoring import queue_due_rescores, rescore_profile
from apps.relevance.signals import collect_signals
from newsblur_web.celeryapp import app
from utils import log as logging

# tasks.py: what a collection counts that changes nothing a profile learns from: the notes it read, and those it
# dropped for someone who doesn't read the site.
NOT_LEARNED = {"notes", "dropped"}


# tasks.py: hourly (newsblur_web/settings.py), which keeps every waiting list far below its cap of 2,000 reads and
# brings a person's reads, saves and shares to their contributions within the hour, while each run touches only the
# profiles waiting, read from their set rather than found by scanning, and those a collection began and never
# finished. Each profile is collected by a task of its own, so one that fails leaves only itself waiting for the next
# run, and two runs at once share the work through its lease: a profile whose collection is still running is skipped
# by the task this run queues for it.
@app.task(name="relevance-collect-signals")
def CollectRelevanceSignals():
    r = relevance_redis()
    for member in sorted(r.sunion(WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY)):
        account_id, _, scope = member.partition(":")
        if not account_id.isdigit() or not is_stored_scope(scope):
            # tasks.py: no code writes such a member, and nothing would ever take it out again.
            r.srem(WAITING_PROFILES_KEY, member)
            r.srem(COLLECTING_PROFILES_KEY, member)
            continue
        CollectProfileSignals.delay(account_id=int(account_id), scope=scope)


# tasks.py: a collection that changed what the profile learns from counts as the profile's use by whoever
# contributed, and asks for a rebuild.
@app.task(name="relevance-collect-profile-signals")
def CollectProfileSignals(account_id, scope):
    key = RelevanceProfileKey(account_id, scope)
    changes = collect_signals(key)
    if changes:
        logging.debug(
            " ---> ~FBRelevance signals for ~SB%s:%s~SN: %s"
            % (
                account_id,
                scope,
                ", ".join("%s %s" % (count, name) for name, count in sorted(changes.items())),
            )
        )
    if changes and set(changes) - NOT_LEARNED:
        mark_profile_used(key)
        request_refresh(key)


# tasks.py: queued by RefreshRequestedProfiles and RefreshUsedProfiles, never from a web request. Two at once for one
# profile share it through its lease: the second asks again for later.
@app.task(name="relevance-refresh-profile")
def RefreshRelevanceProfile(account_id, scope):
    outcome = refresh_profile(RelevanceProfileKey(account_id, scope))
    logging.debug(" ---> ~FBRelevance profile ~SB%s:%s~SN: %s" % (account_id, scope, outcome))


# tasks.py: every minute, the rebuilds asked for by presses and collections that are due, each asked for once
# however many times it was asked in its 30 seconds. A request leaves only once its rebuild is queued, and one that
# couldn't be queued waits, with those after it, for the next minute (apps/relevance/refresh.py).
@app.task(name="relevance-refresh-requested")
def RefreshRequestedProfiles():
    queue_due_refreshes(lambda key: RefreshRelevanceProfile.delay(account_id=key.account_id, scope=key.scope))


# tasks.py: nightly, every profile used in the last 30 days, read from the profiles by when they were last used, so
# their calibration and site habits follow the stories that arrive and the reading that goes on without a press.
@app.task(name="relevance-refresh-used")
def RefreshUsedProfiles():
    since = datetime.datetime.utcnow() - datetime.timedelta(days=USED_DAYS)
    for key in profiles_used_since(since):
        RefreshRelevanceProfile.delay(account_id=key.account_id, scope=key.scope)


# tasks.py: linked to the embeddings task a fetch queues for its new stories (apps/rss_feeds/models.py
# Feed.add_update_stories), so it runs once they are written. It goes to the default queue, the work servers' that
# run the other relevance tasks, rather than the fetch servers' queue that embeds, so it never takes a fetch's place.
@app.task(
    name="relevance-score-fetched-stories",
    soft_time_limit=FETCH_SCORING_SOFT_SECONDS,
    time_limit=FETCH_SCORING_SECONDS,
)
def ScoreFetchedStories(feed_id, story_hashes):
    outcome = score_fetched_stories(feed_id, story_hashes)
    if outcome["profiles"] or outcome["failed"]:
        logging.debug(
            " ---> ~FBRelevance scored ~SB%s~SN new stories on site ~SB%s~SN: %s"
            % (
                outcome["stories"],
                feed_id,
                ", ".join(
                    "%s %s" % (count, name) for name, count in sorted(outcome.items()) if name != "stories"
                ),
            )
        )
    return outcome


# tasks.py: queued by a list opened in relevance order whose opening left stories it couldn't rank, at most one at a
# time for a list (apps/relevance/order.py, its lease), on the default queue with the other relevance tasks. It tells
# the list's newest snapshot when it is done.
@app.task(
    name="relevance-rank-list",
    soft_time_limit=RANKING_SOFT_SECONDS,
    time_limit=RANKING_SECONDS,
)
def RankRelevanceList(user_id, signature, snapshot, profiles):
    scored = rank_list(user_id, signature, snapshot, profiles)
    logging.debug(" ---> ~FBRelevance ranked ~SB%s~SN stories of a list of %s" % (scored, user_id))
    return scored


# tasks.py: queued by a person's first list opened in relevance order in a day, so the request that opens it only
# makes the profiles it ranks with and counts them used, and the discovery indexing of their sites runs here.
@app.task(name="relevance-start")
def StartRelevance(user_id, account_id, scope):
    user = User.objects.select_related("profile").filter(pk=user_id).first()
    if not user:
        return []
    queued = start_relevance(user, RelevanceProfileKey(account_id, scope))
    if queued:
        logging.debug(" ---> ~FBRelevance queued ~SB%s~SN sites of %s for discovery" % (len(queued), user_id))
    return queued


# tasks.py: every minute, the rescorings that changes to training asked for and that are due, each asked for once
# however many changes came in its seconds of waiting. A request leaves only once its rescoring is queued, as a rebuild
# request does (apps/relevance/rescoring.py).
@app.task(name="relevance-rescore-requested")
def RescoreRequestedProfiles():
    queue_due_rescores(lambda key: RescoreTrainedProfile.delay(account_id=key.account_id, scope=key.scope))


# tasks.py: queued by RescoreRequestedProfiles, never from a web request, on the default queue with the other relevance
# tasks, with a list ranking's time limits since it scores as many stories as one.
@app.task(
    name="relevance-rescore-trained",
    soft_time_limit=RANKING_SOFT_SECONDS,
    time_limit=RANKING_SECONDS,
)
def RescoreTrainedProfile(account_id, scope):
    outcome = rescore_profile(RelevanceProfileKey(account_id, scope))
    if outcome["sites"]:
        logging.debug(
            " ---> ~FBRelevance rescored ~SB%s:%s~SN after its training changed: %s"
            % (
                account_id,
                scope,
                ", ".join("%s %s" % (count, name) for name, count in sorted(outcome.items())),
            )
        )
    return outcome


# tasks.py: queued by a profile's rebuild once enough presses were made since its interests were last learned, no more
# than once a day (apps/relevance/interests.py settle_after_rebuild), never from a web request, on the default queue with
# the other relevance tasks. One chat model request, under the profile's own lease.
@app.task(name="relevance-learn-interests")
def LearnRelevanceInterests(account_id, scope):
    outcome = learn_interests(RelevanceProfileKey(account_id, scope))
    logging.debug(" ---> ~FBRelevance interests of ~SB%s:%s~SN: %s" % (account_id, scope, outcome))
    return outcome


# tasks.py: queued by a list opened in relevance order with stories AI matching should ask about
# (apps/relevance/order.py), on the default queue with the other relevance tasks. It tells the list's snapshot once
# anything was answered.
@app.task(
    name="relevance-match-list",
    soft_time_limit=MATCHING_SOFT_SECONDS,
    time_limit=MATCHING_SECONDS,
)
def MatchRelevanceList(user_id, snapshot, profiles):
    answered = match_list(user_id, snapshot, profiles)
    if answered:
        logging.debug(" ---> ~FBRelevance matched ~SB%s~SN stories of a list of %s" % (answered, user_id))
    return answered


# tasks.py: asked for by a hand over's final pass over the team's relevance when it left something, a collection still
# holding the previous profile's lease, a profile not carried, or a store that failed, and by itself while it still
# leaves something, each attempt later than the last (apps/relevance/handover.py CARRY_RETRY_SECONDS), never from a web
# request, on the default queue with the other relevance tasks. It works from the ids alone, the move's row being gone,
# and never raises: what it can't do it asks for again, and after its last attempt it reports what is left. written,
# the accounts an earlier attempt may have written to, is empty for the first attempt, so a task asked for before it
# was added runs as the first attempt does.
@app.task(name="relevance-carry-team")
def CarryTeamRelevance(team_id, from_user_id, to_user_id, attempt=1, written=None):
    return carry_left_over(team_id, from_user_id, to_user_id, attempt, written)
