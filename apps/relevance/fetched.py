"""Scoring the new stories a fetch brings, for the relevance profiles that rank their site, so a list opened in
relevance order finds their scores already kept (apps/relevance/scorer.py).

When. A fetch that stores new stories on a site whose stories get embeddings, one indexed for discovery with Premium
Archive subscribers, queues those embeddings (apps/rss_feeds/tasks.py IndexDiscoverStories) and links the scoring task
to them (apps/rss_feeds/models.py Feed.add_update_stories): once the embeddings are written, the embeddings task's
worker queues ScoreFetchedStories (apps/relevance/tasks.py) with the site and the new stories' hashes. The fetch sends
nothing more than it sent before, and a site without a Premium Archive subscriber, decided from the subscriber count
the fetch has already loaded, queues neither task. A team site always has one, its owner. A site that isn't indexed
for discovery is left to its lists, which score what has no score when they open; a profile's first use queues its
sites to be indexed (start_relevance).

Who is scored (fetch_candidates). Each subscriber with Premium Archive or higher whose subscription to the site is
active (a muted one is not) and whose account uses relevance (RLVa), under the profile that ranks the site for them:
their own, or for the account holding the state of an active team that holds the site in its folders (its owner's,
or while a hand over moves the team's state, the previous owner's: apps/team/models.py Team.state_holder_id), the
team's, kept on that account in the team's scope, once however many teammates read it and never under that account's
own profile. A teammate who also follows a site their team holds is not scored for it: the team's profile ranks it
for them, and when it sits only in a team folder hidden from them, their own list scores it when it opens. Finding
them is bounded (_found_candidates): one ZCARD of RLVa, and nothing more when nobody uses relevance; otherwise one
query of the site's count of Premium Archive subscribers, then from the smaller side, in batches of at most
FETCH_FINDING_BATCH accounts, either the accounts that used relevance most recently checked against the site's
subscriptions, or the site's subscriptions checked against RLVa, stopping once FETCH_PROFILES_CAP profiles are found,
with one query of each batch's seats on active teams holding the site when one of them has Premium Pro, which every
team seat has.

How. Each profile is scored once for all the new stories with score_stories, so the scores land in its cache, in the
order its account last used relevance, most recent first, and at most FETCH_PROFILES_CAP of them a fetch: the rest
are left for their lists, which score what has no score when they open, and those are the profiles least likely to
open one soon. The profiles share a SiteBatch, so the site's training is read for all of them with six finds and the
stories' embeddings with one request, and every profile's score generations are read before that training, with the
first profile's kept scores, so a training change made while the batch runs keeps nothing computed from the training
read before it (apps/relevance/scorer.py). A story whose embedding still isn't there, because making it failed, is scored
without it and not kept (pending), so its list scores it when it opens; nothing waits or tries again, since the task
runs only after the embeddings task has finished.

It never hurts a fetch: it runs in a task of its own after the fetch and the embeddings have finished, on the
default queue, apart from the workers that fetch and embed. A profile whose scoring fails is logged and skipped and
the others are scored; past its soft time limit the task stops where it is.

Nothing here asks a model anything."""

from collections import namedtuple

import pymongo
from celery.exceptions import SoftTimeLimitExceeded
from django.db.models import Q
from sentry_sdk import capture_exception

from apps.reader.models import UserSubscription
from apps.relevance.access import RelevanceProfileKey
from apps.relevance.matching import match_fetched
from apps.relevance.models import (
    SCOPE_PERSONAL,
    add_relevance_account,
    recent_relevance_accounts,
    relevance_account_count,
    relevance_account_uses,
    team_scope,
)
from apps.relevance.refresh import mark_profile_used
from apps.relevance.scorer import SiteBatch, score_stories
from apps.rss_feeds.models import Feed, MStory
from apps.search.models import MUserSearch
from apps.team.accounts import site_accounts
from apps.team.models import Team, TeamMember
from utils import log as logging

# fetched.py: the most profiles one fetch's new stories are scored for. Each costs about ten round trips to the
# databases (apps/relevance/scorer.py), so a fetch's scoring stays near half a second, and the profiles past it are
# scored by their lists when they open.
FETCH_PROFILES_CAP = 50
# fetched.py: how long one fetch's scoring may run before it stops where it is, and before Celery ends it.
FETCH_SCORING_SOFT_SECONDS = 60
FETCH_SCORING_SECONDS = 90
# fetched.py: the most accounts finding who a fetch scores names in one query or one Redis command, and the most
# subscriptions one query reads (_found_candidates).
FETCH_FINDING_BATCH = 500
# fetched.py: what finding them reads of each subscription to the site.
ROW_FIELDS = ("user_id", "active", "is_trained", "user__profile__is_archive", "user__profile__is_pro")

# fetched.py: why a subscriber to a site is or isn't scored when its new stories arrive (FetchCandidate.reason).
SCORED = "scored"
PAST_CAP = "past_cap"
NO_RELEVANCE = "no_relevance"
MUTED = "muted"
NOT_USED = "not_used"
TEAM_SITE = "team_site"

# fetched.py: one subscriber to a site, the profile that ranks it for them (None when no profile of theirs does),
# why they are or aren't scored (one of the reasons above), when their account last used relevance (a Unix time, or
# None), whether their subscription to the site is trained, and the team holding the site when they hold a seat on it.
FetchCandidate = namedtuple("FetchCandidate", ["user_id", "key", "reason", "last_used", "trained", "team_id"])


def fetch_candidates(feed_id, everyone=False):
    """[FetchCandidate] of the site's subscribers whose profiles a fetch of its new stories scores, as the module
    docstring lays out, in the order they are scored, then those found past FETCH_PROFILES_CAP before the finding
    stopped (_found_candidates). With everyone, every subscriber to the site, each with why they are or aren't scored,
    the scored ones first, for the measuring command (apps/relevance/management/commands/relevance_measure.py), which
    is run by hand and so reads every subscription to the site and asks about every Premium Archive one at once. Reads
    only."""
    if not everyone:
        return _found_candidates(feed_id)
    rows = list(
        UserSubscription.objects.filter(feed_id=feed_id)
        .order_by("user_id")
        .values_list(*ROW_FIELDS, named=True)
    )
    archive = [row for row in rows if row.active and row.user__profile__is_archive]
    uses = relevance_account_uses(row.user_id for row in archive) if archive else {}
    seats = _team_seats(
        feed_id, [row.user_id for row in archive if row.user__profile__is_pro and row.user_id in uses]
    )
    return _in_order([_candidate(row, uses.get(row.user_id), seats) for row in rows])


def _found_candidates(feed_id):
    """fetch_candidates for a fetch, found in bounded steps from the smaller side, and stopped once
    FETCH_PROFILES_CAP profiles are found. With no account using relevance, one ZCARD says so and nothing more is
    asked. Otherwise, by the site's count of Premium Archive subscribers (Feed.archive_subscribers): when no more
    accounts use relevance than that, the accounts that used it most recently, FETCH_FINDING_BATCH at a time, each
    batch checked against the site's subscriptions in one query (_recently_used); when more do, the site's active
    Premium Archive subscriptions, FETCH_FINDING_BATCH at a time, each page checked against the accounts that use
    relevance in one ZMSCORE (_subscribed_and_using). Either way the accounts found come in batches, the most recent
    first, and each batch's seats on teams holding the site are asked in one query."""
    using = relevance_account_count()
    if not using:
        return []
    subscribers = Feed.objects.filter(pk=feed_id).values_list("archive_subscribers", flat=True).first() or 0
    batches = _recently_used(feed_id) if using <= subscribers else _subscribed_and_using(feed_id)
    candidates = []
    # fetched.py: the profiles found so far, each batch adding its own, so a site whose batches bring many accounts
    # without a profile (teammates reading a team site through the team's) never counts the whole list again.
    profiles = 0
    for batch in batches:
        seats = _team_seats(feed_id, [row.user_id for row, _ in batch if row.user__profile__is_pro])
        found = [_candidate(row, last_used, seats) for row, last_used in batch]
        candidates.extend(found)
        profiles += sum(1 for candidate in found if candidate.key)
        if profiles >= FETCH_PROFILES_CAP:
            break
    return _in_order(candidates)


def _archive_subscriptions(feed_id):
    """The site's active Premium Archive subscriptions, as rows of ROW_FIELDS."""
    return UserSubscription.objects.filter(
        feed_id=feed_id, active=True, user__profile__is_archive=True
    ).values_list(*ROW_FIELDS, named=True)


def _recently_used(feed_id):
    """Batches of [(subscription row, when its account last used relevance)], the most recent first: the accounts that
    use relevance, FETCH_FINDING_BATCH at a time in the order of their last use (one ZREVRANGE), each batch checked
    against the site's active Premium Archive subscriptions (one query naming only them). An account that moves up the
    order while this reads it is asked about once."""
    seen = set()
    start = 0
    while True:
        accounts = recent_relevance_accounts(start, FETCH_FINDING_BATCH)
        uses = {account_id: last_used for account_id, last_used in accounts if account_id not in seen}
        seen.update(uses)
        if uses:
            rows = _archive_subscriptions(feed_id).filter(user_id__in=sorted(uses))
            yield sorted(((row, uses[row.user_id]) for row in rows), key=_most_recent_first)
        if len(accounts) < FETCH_FINDING_BATCH:
            return
        start += FETCH_FINDING_BATCH


def _subscribed_and_using(feed_id):
    """Batches of [(subscription row, when its account last used relevance)], the most recent first: the site's
    active Premium Archive subscriptions, FETCH_FINDING_BATCH at a time by account (one query a page), each page
    checked against the accounts that use relevance (one ZMSCORE), and those that use it put in order of their last
    use, which takes every page."""
    found = []
    after = 0
    while True:
        page = list(
            _archive_subscriptions(feed_id)
            .filter(user_id__gt=after)
            .order_by("user_id")[:FETCH_FINDING_BATCH]
        )
        if not page:
            break
        uses = relevance_account_uses(row.user_id for row in page)
        found.extend((row, uses[row.user_id]) for row in page if row.user_id in uses)
        if len(page) < FETCH_FINDING_BATCH:
            break
        after = page[-1].user_id
    found.sort(key=_most_recent_first)
    for start in range(0, len(found), FETCH_FINDING_BATCH):
        yield found[start : start + FETCH_FINDING_BATCH]


def _most_recent_first(found):
    """The order of (subscription row, last use) pairs, as the profiles are ranked (_in_order)."""
    row, last_used = found
    return (-last_used, row.user_id)


def _candidate(row, last_used, seats):
    """The FetchCandidate of one subscription row (ROW_FIELDS) whose account last used relevance at last_used, or
    never (None), with seats from _team_seats: with the profile that ranks the site for them, its reason left for
    _in_order, or without one and why not."""
    team_id, holder_id = seats.get(row.user_id, (None, None))
    candidate = FetchCandidate(row.user_id, None, None, last_used, row.is_trained, team_id)
    if not row.user__profile__is_archive:
        return candidate._replace(reason=NO_RELEVANCE)
    if not row.active:
        return candidate._replace(reason=MUTED)
    if last_used is None:
        return candidate._replace(reason=NOT_USED)
    if team_id is None:
        return candidate._replace(key=RelevanceProfileKey(row.user_id, SCOPE_PERSONAL))
    if holder_id == row.user_id:
        return candidate._replace(key=RelevanceProfileKey(row.user_id, team_scope(team_id)))
    return candidate._replace(reason=TEAM_SITE)


def _in_order(candidates):
    """The candidates with a profile, the most recently used first, SCORED up to FETCH_PROFILES_CAP and PAST_CAP after
    it, then the others as they came."""
    ranked = sorted(
        (candidate for candidate in candidates if candidate.key),
        key=lambda candidate: (-candidate.last_used, candidate.user_id),
    )
    return [
        candidate._replace(reason=SCORED if place < FETCH_PROFILES_CAP else PAST_CAP)
        for place, candidate in enumerate(ranked)
    ] + [candidate for candidate in candidates if not candidate.key]


def _team_seats(feed_id, user_ids):
    """{user id: (team id, the account holding the team's state)} of these accounts' seats on active teams that hold
    the site in their folders, in one query, and none without accounts to ask about. The account holding a team's
    state (apps/team/models.py Team.state_holder_id) is its owner's, or while a hand over moves the team's sites,
    training and kept scores to the new owner's account, the previous owner's, which holds them until the move
    switches them over; the team's profile is kept and scored there, as apps/team/accounts.py site_accounts ranks it
    for every teammate."""
    if not user_ids:
        return {}
    return {
        user_id: (team_id, state_user_id or owner_id)
        for user_id, team_id, owner_id, state_user_id in TeamMember.objects.filter(
            user_id__in=sorted(user_ids),
            status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
            team__team_feeds__feed_id=feed_id,
        )
        .values_list("user_id", "team_id", "team__owner_id", "team__state_user_id")
        .distinct()
    }


def score_fetched_stories(feed_id, story_hashes):
    """Score a site's new stories, story_hashes, for the profiles that rank the site and use relevance
    (fetch_candidates), each profile once for all of them, keeping the scores. Returns how it went: {"profiles": how
    many were scored, "past_cap": how many of those found were left past FETCH_PROFILES_CAP or the time limit,
    "failed": how many failed, "stories": how many stories were scored, "pending": how many story scores wait for an
    embedding}.
    """
    outcome = {"profiles": 0, "past_cap": 0, "failed": 0, "stories": 0, "pending": 0, "matched": 0}
    if not story_hashes:
        return outcome
    candidates = fetch_candidates(feed_id)
    chosen = [candidate for candidate in candidates if candidate.reason == SCORED]
    outcome["past_cap"] = sum(1 for candidate in candidates if candidate.reason == PAST_CAP)
    if not chosen:
        return outcome
    # fetched.py: the stories were stored moments ago, so they are read where they were written.
    stories = Feed.format_stories(
        MStory.objects(story_feed_id=feed_id, story_hash__in=list(story_hashes)).read_preference(
            pymongo.ReadPreference.PRIMARY
        ),
        feed_id,
    )
    if not stories:
        return outcome
    outcome["stories"] = len(stories)
    batch = SiteBatch(
        feed_id,
        stories,
        [candidate.key.account_id for candidate in chosen if candidate.trained],
        keys=[candidate.key for candidate in chosen],
    )
    scored, learned = {}, {}
    for place, candidate in enumerate(chosen):
        try:
            scores = score_stories(candidate.key, stories, batch=batch, learned_into=learned)
        except SoftTimeLimitExceeded:
            logging.debug(
                " ---> ~FBRelevance scoring of site ~SB%s~SN ran out of time, %s profiles left to their lists"
                % (feed_id, len(chosen) - place)
            )
            outcome["past_cap"] += len(chosen) - place
            return outcome
        except Exception as e:
            # fetched.py: whatever one profile's scoring raises, the others are scored all the same, and Sentry is
            # told.
            logging.debug(
                " ***> ~FRRelevance scoring of site ~SB%s~SN failed for %s:%s: %s"
                % (feed_id, candidate.key.account_id, candidate.key.scope, e)
            )
            capture_exception(e)
            outcome["failed"] += 1
            continue
        outcome["profiles"] += 1
        outcome["pending"] += sum(1 for entry in scores.values() if entry.pending)
        scored[candidate.key] = scores
    # fetched.py: AI matching asks about the stories only once every profile is scored, so a slow answer never keeps a
    # profile from its scores (apps/relevance/matching.py).
    try:
        matched = match_fetched(feed_id, stories, [candidate.key for candidate in chosen], scored, learned)
        outcome["matched"] = matched["answered"]
        outcome["failed"] += matched["failed"]
    except SoftTimeLimitExceeded:
        logging.debug(" ---> ~FBRelevance matching on site ~SB%s~SN ran out of time" % feed_id)
    return outcome


def start_relevance(user, key):
    """What a person's first list opened in relevance order starts for the profile key that ranks it (part S7 calls
    this): the profile is made if need be and counted as used now (apps/relevance/refresh.py mark_profile_used), its
    account is counted among those that use relevance, so the new stories of the sites it ranks are scored as they are
    fetched, and the active sites the person reads, their own and the team's they see, that aren't indexed for
    discovery yet are queued to be (apps/search/models.py MUserSearch.schedule_remaining_discover_feeds), so their
    stories get the embeddings similarity is measured on. Returns the feed ids queued."""
    mark_profile_used(key)
    add_relevance_account(key.account_id)
    pending = sorted(site_accounts(user).subscribed_feed_ids(~Q(feed__discover_indexed=True), active=True))
    if pending:
        MUserSearch.get_user(user.pk).schedule_remaining_discover_feeds(pending)
    return pending
