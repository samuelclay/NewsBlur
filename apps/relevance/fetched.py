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
their own, or for the owner of an active team that holds the site in its folders, the team's, kept on the owner's
account in the team's scope, once however many teammates read it and never under the owner's own profile. A teammate
who also follows a site their team holds is not scored for it: the team's profile ranks it for them, and when it sits
only in a team folder hidden from them, their own list scores it when it opens. Finding them costs one query of the
site's active Premium Archive subscriptions, one ZMSCORE of RLVa for all of them, and only when one of those that use
relevance has Premium Pro, which every team seat has, one query of their seats on active teams holding the site.

How. Each profile is scored once for all the new stories with score_stories, so the scores land in its cache, in the
order its account last used relevance, most recent first, and at most FETCH_PROFILES_CAP of them a fetch: the rest
are left for their lists, which score what has no score when they open, and those are the profiles least likely to
open one soon. The profiles share a SiteBatch, so the site's training is read for all of them with six finds and the
stories' embeddings with one request. A story whose embedding still isn't there, because making it failed, is scored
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
from apps.relevance.models import (
    SCOPE_PERSONAL,
    add_relevance_account,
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
    docstring lays out, in the order they are scored, then those past FETCH_PROFILES_CAP. With everyone, every
    subscriber to the site, each with why they are or aren't scored, the scored ones first, for the measuring command
    (apps/relevance/management/commands/relevance_measure.py). Reads only."""
    rows = UserSubscription.objects.filter(feed_id=feed_id)
    if not everyone:
        rows = rows.filter(active=True, user__profile__is_archive=True)
    rows = list(
        rows.order_by("user_id").values_list(
            "user_id",
            "active",
            "is_trained",
            "user__profile__is_archive",
            "user__profile__is_pro",
            named=True,
        )
    )
    archive = [row for row in rows if row.active and row.user__profile__is_archive]
    uses = relevance_account_uses(row.user_id for row in archive) if archive else {}
    seats = _team_seats(
        feed_id, [row.user_id for row in archive if row.user__profile__is_pro and row.user_id in uses]
    )

    ranked, others = [], []
    for row in rows:
        team_id, owner_id = seats.get(row.user_id, (None, None))
        candidate = FetchCandidate(row.user_id, None, None, uses.get(row.user_id), row.is_trained, team_id)
        if not row.user__profile__is_archive:
            others.append(candidate._replace(reason=NO_RELEVANCE))
        elif not row.active:
            others.append(candidate._replace(reason=MUTED))
        elif candidate.last_used is None:
            others.append(candidate._replace(reason=NOT_USED))
        elif team_id is None:
            ranked.append(candidate._replace(key=RelevanceProfileKey(row.user_id, SCOPE_PERSONAL)))
        elif owner_id == row.user_id:
            ranked.append(candidate._replace(key=RelevanceProfileKey(row.user_id, team_scope(team_id))))
        else:
            others.append(candidate._replace(reason=TEAM_SITE))
    ranked.sort(key=lambda candidate: (-candidate.last_used, candidate.user_id))
    ranked = [
        candidate._replace(reason=SCORED if place < FETCH_PROFILES_CAP else PAST_CAP)
        for place, candidate in enumerate(ranked)
    ]
    return ranked + others


def _team_seats(feed_id, user_ids):
    """{user id: (team id, the team's owner id)} of these accounts' seats on active teams that hold the site in their
    folders, in one query, and none without accounts to ask about."""
    if not user_ids:
        return {}
    return {
        user_id: (team_id, owner_id)
        for user_id, team_id, owner_id in TeamMember.objects.filter(
            user_id__in=sorted(user_ids),
            status=TeamMember.STATUS_ACTIVE,
            team__status=Team.STATUS_ACTIVE,
            team__owner__isnull=False,
            team__team_feeds__feed_id=feed_id,
        )
        .values_list("user_id", "team_id", "team__owner_id")
        .distinct()
    }


def score_fetched_stories(feed_id, story_hashes):
    """Score a site's new stories, story_hashes, for the profiles that rank the site and use relevance
    (fetch_candidates), each profile once for all of them, keeping the scores. Returns how it went: {"profiles": how
    many were scored, "past_cap": how many were left past FETCH_PROFILES_CAP or the time limit, "failed": how many
    failed, "stories": how many stories were scored, "pending": how many story scores wait for an embedding}.
    """
    outcome = {"profiles": 0, "past_cap": 0, "failed": 0, "stories": 0, "pending": 0}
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
        feed_id, stories, [candidate.key.account_id for candidate in chosen if candidate.trained]
    )
    for place, candidate in enumerate(chosen):
        try:
            scores = score_stories(candidate.key, stories, batch=batch)
        except SoftTimeLimitExceeded:
            logging.debug(
                " ---> ~FBRelevance scoring of site ~SB%s~SN ran out of time, %s profiles left to their lists"
                % (feed_id, len(chosen) - place)
            )
            outcome["past_cap"] += len(chosen) - place
            break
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
