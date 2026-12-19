"""AI matching: asking the decision model which of a profile's interests a story is about (apps/analyzer/jev.py),
only where the answer can change the story's group, and paying for it from the plan's included credits.

What is asked. A story is asked about only when all of these hold:
- its profile has an interest that counts (apps/relevance/learned.py counting_interests), learned or set by hand
  (apps/relevance/interests.py);
- its site is hot for the profile: a list in relevance order ranked by the profile was opened with it in the last
  apps/relevance/verdicts.py HOT_DAYS (the opening notes it, apps/relevance/order.py);
- its local score leaves it in the band: no press on it and no training of its own places it, and its tier with every
  interest not answered yet matched one way differs from its tier with them all matched the other, which the scorer
  marks with REASON_UNPLACED (apps/relevance/scorer.py _decide). The design started from a fixed band, a score
  between -0.45 and 0.45; the rule as built asks exactly the stories whose group an answer can change and no other,
  for the weights and cuts as they are.
Stories are grouped by the interests each has no answer for yet, and one request asks every one of those interests
about every story of a batch of apps/analyzer/jev.py TEXT_STORIES_PER_REQUEST, "Is story sN about any of these:
<description>?" with the story's title and its first 1,000 characters (jev.classify_text), as AI filters ask. An
interest added later is asked about alone: what was answered for the others is never asked or paid for again.

When. At fetch time, for a hot site's new stories, once ScoreFetchedStories has scored them for every profile
(apps/relevance/fetched.py, match_fetched), and for the unplaced stories of a list just opened in relevance order, up
to MATCHED_PER_OPENING of them, the newest first, in the background (MatchRelevanceList, apps/relevance/tasks.py),
never in a web request. An answer is kept per profile, interest and story for as long as the story can stay unread
(apps/relevance/verdicts.py); the stories answered are scored again at once with it, so their kept scores carry it,
and the list that asked is told relevance:ranked:<snapshot id> to sort again. An interest whose description changes
gets a new token, which lets go of what was asked about the old one.

Credits. Matching spends, as relevance_matching (apps/analyzer/ai_credits.py INCLUDED_ONLY_FEATURES), the credits of
the account the profile's account spends (apps/profile/models.py Profile.credits_profile): a person's own, or for a
teammate's own profile and for a team's, the team owner's. It spends a flat price for each story a request asks about
(ai_credits.RELEVANCE_STORIES_PER_CREDIT stories to a credit), whatever the request cost. It runs only while that plan
includes credits and its month is under ai_credits.INCLUDED_ONLY_FRACTION used. Before each request what its stories
will spend is reserved (ai_credits.reserve_included_only), so a batch that would take the month past the line is not
made rather than made past it, and requests made at the same moment count each other's reservations. So matching never
reaches credits past the plan, and never adds to a usage bill or causes a charge. From the line on, and on a plan
without credits, it rests until the month turns, and stories keep the groups their local score gives them.

Bounds. At most STORIES_ASKED_PER_DAY stories a profile in a UTC day (RLVz, apps/relevance/models.py
stories_asked_key): each request is sized by what is left of the day before its cost is reserved, and counted as it is
about to be made, whatever comes of it; past it the rest wait for the next day, which bounds a run that would otherwise
never stop.

Failure. A request that fails, times out or answers for some stories only leaves those stories unasked: their claims
are given back (apps/relevance/verdicts.py) and they keep REASON_UNPLACED, to be asked again later, never kept as a
miss. A server without the decision model configured asks nothing."""

import time
import uuid
from collections import defaultdict

import redis
from celery.exceptions import SoftTimeLimitExceeded
from django.conf import settings
from django.contrib.auth.models import User
from sentry_sdk import capture_exception

from apps.analyzer import ai_credits, jev
from apps.reader.models import UserSubscription
from apps.relevance import verdicts
from apps.relevance.access import RelevanceProfileKey, has_relevance
from apps.relevance.learned import learned_profile
from apps.relevance.models import relevance_redis, stories_asked_key
from apps.relevance.scorer import (
    REASON_LESS,
    REASON_MORE,
    REASON_UNPLACED,
    score_days,
    score_stories,
)
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of
from utils import log as logging
from utils.feed_functions import chunks

FEATURE = "relevance_matching"
# matching.py: the most stories one profile's interests are asked about in a UTC day. A typical reader's hot sites
# bring a few hundred unplaced stories a day; a heavy one's, past a thousand, wait for the next day.
STORIES_ASKED_PER_DAY = 1000
# matching.py: the most unplaced stories one opening of a list asks about in the background, the newest first. The
# rest are asked by the next opening, or as they arrive.
MATCHED_PER_OPENING = 200
# matching.py: a list's background matching asks at most MATCHED_PER_OPENING stories, ten requests, each answered in
# about a second; a request that hangs stops the task at its soft limit, and its stories are given back.
MATCHING_SOFT_SECONDS = 60
MATCHING_SECONDS = 90
DAY_SECONDS = 24 * 60 * 60
# matching.py: how long the count of a day's stories asked is kept, past the day it counts.
ASKED_SECONDS = 2 * DAY_SECONDS

# matching.py: why matching asked nothing, or stopped (match_stories' "resting"): the plan includes no credits; the
# month reached the line, or what the next request's stories spend would pass it; the day's stories asked are used;
# no decision model is configured.
RESTING_PLAN = "plan"
RESTING_CREDITS = "credits"
PAST_DAY = "past_day"
NO_MODEL = "no_model"


def unplaced(scores):
    """The story hashes of scores, {story hash: StoryScore}, that AI matching should ask about: marked REASON_UNPLACED,
    with no press of their own, and scored with their embedding, since a story still waiting for it has only part of
    its local score."""
    return [
        story_hash
        for story_hash, entry in scores.items()
        if REASON_UNPLACED in entry.reasons
        and entry.reasons[0] not in (REASON_MORE, REASON_LESS)
        and not entry.pending
    ]


def match_stories(key, learned, stories, account=None, outcome=None):
    """Ask the decision model about stories, dicts as Feed.format_stories makes them, for the profile key's counting
    interests (learned, its LearnedProfile), as the module docstring lays out: the interests each story has no answer
    for yet, claimed for this run, a request of TEXT_STORIES_PER_REQUEST stories at a time asking only those (_requests),
    each sized by what the day still allows, reserved against the credits for that size and counted against the day
    only then, its answers kept only over this run's claims and its stories scored again and kept at once. account is
    the User the profile is kept on when the caller holds it. outcome, when given, is the dict the run keeps its counts
    in as each batch is done, so a caller whose time runs out during a later batch still knows what the batches before
    it answered. Returns it: {"asked": stories sent in requests, "answered": stories answered and scored again,
    "matched": those matching an interest, "resting": None or why it asked nothing more (RESTING_PLAN,
    RESTING_CREDITS, PAST_DAY or NO_MODEL)}."""
    outcome = {} if outcome is None else outcome
    outcome.update(asked=0, answered=0, matched=0, resting=None)
    if not learned.interests or not stories:
        return outcome
    if not jev.is_configured():
        outcome["resting"] = NO_MODEL
        return outcome
    if account is None or account.pk != key.account_id:
        account = User.objects.select_related("profile").filter(pk=key.account_id).first()
    if not account or not has_relevance(account):
        return outcome
    credits = account.profile.credits_profile
    if not ai_credits.monthly_credits(credits):
        outcome["resting"] = RESTING_PLAN
        return outcome

    stories = {story["story_hash"]: story for story in stories}
    answered = verdicts.read_verdicts(learned, list(stories))
    tokens = [interest.token for interest in learned.interests]
    wanted = {}
    for story_hash in stories:
        missing = [token for token in tokens if token not in answered.get(story_hash, {})]
        if missing:
            wanted[story_hash] = missing
    if not wanted:
        return outcome
    run, now = uuid.uuid4().hex[:12], int(time.time())
    claim = verdicts.claim_value(run, now)
    lifetimes = _lifetimes(account, {feed_id_of(story_hash) for story_hash in wanted})
    claimed = verdicts.claim(learned.profile_id, wanted, lifetimes, run, now=now)
    held = {story_hash: wanted[story_hash] for story_hash in claimed}
    try:
        for filters, batch in _requests(learned, claimed, wanted):
            # matching.py: a request is sized by what the day still allows before its cost is reserved, so the day's
            # last stories are asked about when the credits cover them though not a whole batch.
            left = _left_today(learned.profile_id)
            if left < len(batch):
                outcome["resting"] = PAST_DAY
                batch = batch[:left]
                if not batch:
                    break
            batch_stories = [stories[story_hash] for story_hash in batch]
            # matching.py: what the batch's stories will spend, at the price ai_credits.spend counts them at.
            hold = ai_credits.reserve_included_only(
                credits, len(batch) * ai_credits.STORY_MICRODOLLARS[FEATURE]
            )
            if hold is None:
                outcome["resting"] = RESTING_CREDITS
                break
            try:
                # matching.py: a batch counts against the day only once its request is going out, and a request made
                # at the same moment may have taken what was left since.
                allowed = _count_asked(learned.profile_id, len(batch))
                if allowed < len(batch):
                    outcome["resting"] = PAST_DAY
                    batch, batch_stories = batch[:allowed], batch_stories[:allowed]
                probabilities = (
                    jev.classify_text(
                        filters, batch_stories, key.account_id, feature=FEATURE, metadata={"scope": key.scope}
                    )
                    if batch
                    else {}
                )
            finally:
                ai_credits.release_included_only(hold)
            outcome["asked"] += len(batch)
            batch_answers = {
                story_hash: {
                    token: probabilities[token][story_hash] >= jev.MATCH_THRESHOLD for token, _ in filters
                }
                for story_hash in batch
                if all(story_hash in probabilities.get(token, {}) for token, _ in filters)
            }
            kept = verdicts.write_answers(learned.profile_id, batch_answers, claim)
            for story_hash in batch_answers:
                held.pop(story_hash, None)
            if kept:
                # matching.py: each batch's stories are scored again as soon as its answers are kept, so a later
                # batch that fails or runs out of time leaves no kept answer behind a score that doesn't count it.
                score_stories(key, [stories[story_hash] for story_hash in sorted(kept)], recompute=True)
            outcome["answered"] += len(kept)
            outcome["matched"] += sum(1 for story_hash in kept if any(batch_answers[story_hash].values()))
            if outcome["resting"]:
                break
    finally:
        # matching.py: whatever stopped the run, a failure, its time running out or the day's or the month's limit,
        # what it claimed and didn't answer is given back, to be asked again.
        verdicts.release(learned.profile_id, held, claim)
    return outcome


def _requests(learned, claimed, wanted):
    """[(filters, story hashes)] of the requests that ask about the claimed stories: stories grouped by the interests
    each has no answer for, wanted {story hash: [interest tokens]}, and each group asked about only those interests,
    every one of them about every story of a batch of TEXT_STORIES_PER_REQUEST, so what was answered before is never
    asked or paid for again."""
    descriptions = {interest.token: interest.description for interest in learned.interests}
    groups = defaultdict(list)
    for story_hash in claimed:
        groups[tuple(wanted[story_hash])].append(story_hash)
    return [
        ([(token, descriptions[token]) for token in tokens], batch)
        for tokens, group in groups.items()
        for batch in chunks(group, jev.TEXT_STORIES_PER_REQUEST)
    ]


def _lifetimes(account, feed_ids):
    """{feed id: how long, in seconds, a site's answers hash lives from its first answer}: as long as the site's
    stories can stay unread for the account the profile is kept on (apps/relevance/scorer.py score_days), one SQL
    query."""
    windows = dict(
        UserSubscription.objects.filter(user_id=account.pk, feed_id__in=sorted(feed_ids)).values_list(
            "feed_id", "auto_mark_read_days"
        )
    )
    return {feed_id: score_days(account, windows.get(feed_id)) * DAY_SECONDS for feed_id in feed_ids}


def _asked_today_key(profile_id):
    return stories_asked_key(profile_id, time.strftime("%Y%m%d", time.gmtime()))


def _left_today(profile_id):
    """How many more stories the profile document may be asked about today, counting none."""
    return max(0, STORIES_ASKED_PER_DAY - int(relevance_redis().get(_asked_today_key(profile_id)) or 0))


def _count_asked(profile_id, count):
    """How many of count more stories the profile document may be asked about today, counted as asked now: all of
    them while the day stays within STORIES_ASKED_PER_DAY, and what is left of it otherwise, the rest given back to the
    count."""
    key = _asked_today_key(profile_id)
    pipeline = relevance_redis().pipeline()
    pipeline.incrby(key, count)
    pipeline.expire(key, ASKED_SECONDS)
    total = pipeline.execute()[0]
    over = min(count, max(0, total - STORIES_ASKED_PER_DAY))
    if over:
        relevance_redis().decrby(key, over)
    return count - over


def match_fetched(feed_id, stories, keys, scored, learned_by_key):
    """Ask about a fetch's new stories, stories as Feed.format_stories makes them, for each of the profiles keys that
    scored them (apps/relevance/fetched.py), in that order, scored {key: {story hash: StoryScore}} and learned_by_key
    {key: LearnedProfile}: only a profile with interests, only its unplaced stories, and only when the site is hot for
    it. A profile whose matching fails is logged and skipped. Its time running out stops it where it is and is raised.
    Returns {"profiles", "asked", "answered", "failed"}."""
    outcome = {"profiles": 0, "asked": 0, "answered": 0, "failed": 0}
    by_hash = {story["story_hash"]: story for story in stories}
    for key in keys:
        learned = learned_by_key.get(key)
        if not learned or not learned.interests:
            continue
        story_hashes = [story_hash for story_hash in unplaced(scored.get(key, {})) if story_hash in by_hash]
        if not story_hashes or not verdicts.hot_sites(learned.profile_id, [feed_id]):
            continue
        try:
            matched = match_stories(key, learned, [by_hash[story_hash] for story_hash in story_hashes])
        except SoftTimeLimitExceeded:
            raise
        except Exception as e:
            # matching.py: whatever one profile's matching raises, the others are asked all the same, and Sentry is
            # told, as fetched.py does with a profile's scoring.
            logging.debug(
                " ***> ~FRRelevance matching on site ~SB%s~SN failed for %s:%s: %s"
                % (feed_id, key.account_id, key.scope, e)
            )
            capture_exception(e)
            outcome["failed"] += 1
            continue
        outcome["profiles"] += 1
        outcome["asked"] += matched["asked"]
        outcome["answered"] += matched["answered"]
    return outcome


def match_later(user, snapshot, waiting):
    """Queue the background matching of a just opened list's unplaced stories, waiting {profile key: [story hashes]},
    the newest first (apps/relevance/tasks.py MatchRelevanceList)."""
    # matching.py: apps/relevance/tasks.py imports apps/relevance/order.py, which imports this module.
    from apps.relevance.tasks import MatchRelevanceList

    MatchRelevanceList.apply_async(
        kwargs={
            "user_id": user.pk,
            "snapshot": snapshot,
            "profiles": [
                [key.account_id, key.scope, story_hashes] for key, story_hashes in sorted(waiting.items())
            ],
        }
    )


def match_list(user_id, snapshot, profiles):
    """The background matching of a list's unplaced stories, [[account id, scope, [story hashes]]] by the profile that
    ranks them, each profile's stories asked about as match_stories asks, at most MATCHED_PER_OPENING in all. Once any
    story was answered, the list is told relevance:ranked:<snapshot id> on its person's own channel, so it offers to
    sort again. Running out of time stops it where it is, and tells all the same. Returns how many stories were
    answered."""
    user = User.objects.select_related("profile").filter(pk=user_id).first()
    runs = []
    left = MATCHED_PER_OPENING
    try:
        for account_id, scope, story_hashes in profiles if user and has_relevance(user) else []:
            key = RelevanceProfileKey(account_id, scope)
            asked = story_hashes[:left]
            if not asked:
                break
            left -= len(asked)
            stories = Feed.format_stories(MStory.objects(story_hash__in=asked))
            runs.append({})
            match_stories(
                key,
                learned_profile(key),
                stories,
                account=user if account_id == user_id else None,
                outcome=runs[-1],
            )
    except SoftTimeLimitExceeded:
        logging.debug(" ---> ~FBRelevance matching of a list of %s ran out of time" % user_id)
    # matching.py: a run whose time ran out during a later batch counts the batches before it, whose stories are
    # scored again already.
    answered = sum(run.get("answered", 0) for run in runs)
    if answered and user:
        redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL).publish(
            user.username, "relevance:ranked:%s" % snapshot
        )
    return answered
