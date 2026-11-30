"""Measuring the relevance order on one consenting account's real reading before launch, to choose the scorer's
weights, the four cuts between its five groups and the similarity thresholds of a press's nudge
(apps/relevance/scorer.py), read only (apps/relevance/management/commands/relevance_measure.py --evaluate).

What it measures. The stories published on the account's sites in its last days days, in the groups the current
constants, and each alternative given, would put them in, for each of the person's profiles (their own, and their
team's on the team sites they see), counted by what the person did with them in that time:
- opened: opened for 3 seconds or more (read 30 seconds or more included);
- read_30s: read for 30 seconds or more;
- saved, shared: saved or shared in that time;
- more, less: pressed More like this or Less like this in that time, each placed without its own press;
- unread: a sample of up to unread_sample of those days' stories the person has not read and did none of the above
  with, the same stories for the same history (by a checksum of each story hash).
Reading comes from the reads relevance collected for the person (apps/relevance/models.py MRelevanceSignal) and, for
the last 8 days, the read times every account's reading keeps (apps/statistics/rtrending.py); saves and shares from
the saved and shared stories themselves, so an account that never used relevance has them too.

No story is placed by what it taught. Each profile is learned as it would have been at the start of those days
(apps/relevance/builder.py learn, until): from presses, reading, saves and shares before then and the stories
published before then, so a story's own opening, saving or press never pulls it up or down, and a story the profile
learned from anyway is left out. Training is today's, and decides its stories' groups as it does in a list. A press
in those days nudges the other stories like its story, as pressing it in a list does, by the setting's thresholds.
A site's read share is measured from the read state as it is now, so reading of its earlier stories in those days
counts in it.

The score of each setting. opened_top and unread_top are the shares of opened and of unread stories in the top two
groups, and lift is how many times as often opened stories sit there as unread ones (None with no unread story
there). less_in_top counts the pressed Less stories in the top two groups and more_in_bottom the pressed More stories
in the bottom two: the higher lift and the lower those two, the better the setting separates what the person wants
from what they leave.

It writes nothing: no score, profile, list or counter, in any store. It names stories by their hashes, and gives their
titles only when asked (titles)."""

import datetime
import math
import time
import zlib
from collections import Counter, defaultdict, namedtuple

import numpy as np
import redis
from django.conf import settings

from apps.relevance import vectors
from apps.relevance.access import RelevanceProfileKey, has_relevance
from apps.relevance.builder import learn, profile_sites
from apps.relevance.learned import Calibration, LearnedProfile
from apps.relevance.models import (
    PRESS_LESS,
    PRESS_MORE,
    SCOPE_PERSONAL,
    SIGNAL_OPEN,
    SIGNAL_READ,
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    MRelevanceFeedback,
    MRelevanceSignal,
    team_scope,
)
from apps.relevance.scorer import (
    AFFINITY_WEIGHT,
    HIGHLY_RELEVANT_CUT,
    INTEREST_WEIGHT,
    LESS_RELEVANT_CUT,
    LIKELY_RELEVANT_CUT,
    NOT_RELEVANT_CUT,
    NUDGE_FULL_SIMILARITY,
    NUDGE_LIMIT,
    NUDGE_SIMILARITY_CUT,
    SCORE_PLACES,
    SIMILARITY_SCALE,
    SIMILARITY_WEIGHT,
)
from apps.relevance.training import UNTRAINED, story_training
from apps.rss_feeds.models import Feed, MStarredStory, MStory
from apps.social.models import MSharedStory
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import feed_id_of, site_accounts
from utils.feed_functions import chunks

# evaluation.py: how many days of reading are measured unless the command says otherwise.
EVALUATED_DAYS = 30
# evaluation.py: the most unread stories measured, and the most of one site's newest stories looked at for them.
UNREAD_SAMPLE = 1000
UNREAD_PER_SITE = 200
# evaluation.py: how many stories one Mongo find loads.
STORY_BATCH = 500

OPENED = "opened"
READ_30S = "read_30s"
SAVED = "saved"
SHARED = "shared"
MORE = "more"
LESS = "less"
UNREAD = "unread"
KINDS = (OPENED, READ_30S, SAVED, SHARED, MORE, LESS, UNREAD)
GROUPS = (2, 1, 0, -1, -2)
TOP_GROUPS = (2, 1)
BOTTOM_GROUPS = (-1, -2)

# evaluation.py: one setting of the constants measured: its name, the four cuts from the top (Highly relevant's down
# to Not at all relevant's), the weights of similarity, interests and a site's affinity, the similarity scale, and
# the nudge's similarity cut and the similarity of its full amount.
Setting = namedtuple("Setting", ["name", "cuts", "weights", "scale", "nudge"])
CURRENT = Setting(
    "current",
    (HIGHLY_RELEVANT_CUT, LIKELY_RELEVANT_CUT, LESS_RELEVANT_CUT, NOT_RELEVANT_CUT),
    (SIMILARITY_WEIGHT, INTEREST_WEIGHT, AFFINITY_WEIGHT),
    SIMILARITY_SCALE,
    (NUDGE_SIMILARITY_CUT, NUDGE_FULL_SIMILARITY),
)
# evaluation.py: how many numbers each part of an alternative setting takes.
SETTING_PARTS = {"cuts": 4, "weights": 3, "scale": 1, "nudge": 2}

# evaluation.py: one measured story: its profile's place in the report, its site, its own training
# (apps/relevance/training.py StoryTraining), its calibrated similarity or None, its embedding or None, and the kinds
# it is counted under.
Measured = namedtuple("Measured", ["profile", "feed_id", "training", "similarity", "vector", "kinds"])


def parse_setting(text):
    """(Setting, None) of an alternative given as "cuts=0.5,0.15,-0.15,-0.5 weights=0.6,0.3,0.1 scale=2.5
    nudge=0.45,0.75", any of the four parts, the current constants for those left out, named by the text; or (None,
    why it can't be read)."""
    values = CURRENT._asdict()
    for part in text.split():
        name, _, numbers = part.partition("=")
        if name not in SETTING_PARTS:
            return None, "%s is not one of %s" % (name, ", ".join(SETTING_PARTS))
        try:
            parsed = tuple(float(number) for number in numbers.split(","))
        except ValueError:
            return None, "%s takes numbers: %s" % (name, numbers)
        if len(parsed) != SETTING_PARTS[name]:
            return None, "%s takes %s numbers" % (name, SETTING_PARTS[name])
        values[name] = parsed[0] if name == "scale" else parsed
    cuts, weights, scale, nudge = values["cuts"], values["weights"], values["scale"], values["nudge"]
    if any(higher <= lower for higher, lower in zip(cuts, cuts[1:])):
        return None, "cuts go from the highest to the lowest"
    if any(weight < 0 for weight in weights) or not sum(weights):
        return None, "weights are 0 or more, and not all 0"
    if scale <= 0:
        return None, "scale is more than 0"
    if not -1 <= nudge[0] < nudge[1] <= 1:
        return None, "nudge is a similarity cut below the similarity of the full nudge, both between -1 and 1"
    return Setting(" ".join(text.split()), tuple(cuts), tuple(weights), scale, tuple(nudge)), None


def evaluate(user, days=EVALUATED_DAYS, alternatives=(), unread_sample=UNREAD_SAMPLE, titles=False, now=None):
    """(None, the report) of the account's last days days, as the module docstring lays out, under the current
    constants and each alternative Setting; or (why not, None): not_allowed for an account without relevance, and
    search_unavailable when the search index couldn't be read. The report is a dict ready for JSON."""
    if not has_relevance(user):
        return "not_allowed", None
    until = now or datetime.datetime.utcnow()
    since = until - datetime.timedelta(days=days)
    accounts = site_accounts(user)
    keys = [RelevanceProfileKey(user.pk, SCOPE_PERSONAL)]
    if accounts.team_id:
        keys.append(RelevanceProfileKey(accounts.owner_id, team_scope(accounts.team_id)))

    profiles, learned_profiles, measured, pressed, gone = [], [], {}, [], 0
    for key in keys:
        sites = profile_sites(key)
        if sites is None or not sites.feed_ids:
            continue
        seen = set(sites.feed_ids)
        if key.scope != SCOPE_PERSONAL:
            # evaluation.py: of the team's sites, those the person sees.
            seen &= set(accounts.team_feed_ids)
        learned = learn(key, sites, now=since, until=since)
        if learned is None:
            return "search_unavailable", None
        profile = _as_scored(learned)
        history = _history(user, key, accounts, seen, since, until, unread_sample)
        learned_from = {example.story_hash for example in learned.examples}
        story_kinds = {
            story_hash: kinds for story_hash, kinds in history.items() if story_hash not in learned_from
        }
        stories = _stories(sorted(story_kinds))
        gone += len(story_kinds) - len(stories)
        if not stories:
            continue
        training = story_training(
            sites.context, stories, sorted({story["story_feed_id"] for story in stories})
        )
        found = vectors.story_vectors(
            [story["story_hash"] for story in stories], wait=vectors.TASK_WAIT_SECONDS
        )
        if found is None:
            return "search_unavailable", None
        similarities = _calibrated(profile, found)
        place = len(profiles)
        profiles.append(_described(key, seen, learned))
        learned_profiles.append(profile)
        for story in stories:
            story_hash = story["story_hash"]
            measured[story_hash] = Measured(
                place,
                story["story_feed_id"],
                training.get(story_hash, UNTRAINED),
                similarities.get(story_hash),
                found.get(story_hash),
                story_kinds[story_hash],
            )
            for value, kind in ((PRESS_MORE, MORE), (PRESS_LESS, LESS)):
                if kind in story_kinds[story_hash] and story_hash in found:
                    pressed.append((place, story_hash, value, found[story_hash]))

    report = {
        "username": user.username,
        "days": days,
        "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "until": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profiles": profiles,
        "stories": {kind: sum(1 for entry in measured.values() if kind in entry.kinds) for kind in KINDS},
        "gone": gone,
        "settings": [
            _measured_setting(setting, measured, pressed, learned_profiles)
            for setting in [CURRENT] + list(alternatives)
        ],
    }
    if titles:
        named = sorted(
            {
                story_hash
                for setting in report["settings"]
                for listed in ("less_in_top_stories", "more_in_bottom_stories")
                for story_hash in setting[listed]
            }
        )
        report["titles"] = {
            story.story_hash: story.story_title
            for story in MStory.objects(story_hash__in=named).only("story_hash", "story_title")
        }
    return None, report


def tier_with(cuts, score):
    """The group a score falls in by these four cuts, as apps/relevance/scorer.py tier_for cuts by its own: a score on
    a cut goes to the group further from Neutral."""
    highly, likely, less, not_at_all = cuts
    if score >= highly:
        return 2
    if score >= likely:
        return 1
    if score > less:
        return 0
    if score > not_at_all:
        return -1
    return -2


def nudge_with(nudge, similarity, value):
    """How far a press of value nudges a story whose embedding's cosine similarity to the pressed story's is
    similarity, by a setting's nudge thresholds, as apps/relevance/scorer.py nudge_amount does by its own."""
    cut, full = nudge
    if similarity < cut:
        return 0.0
    return value * min(1.0, (similarity - cut) / (full - cut)) * NUDGE_LIMIT


def _as_scored(learned):
    """The LearnedProfile the scorer would read from what learn answered, as a built profile."""
    calibration = learned.calibration or {}
    return LearnedProfile(
        revision=1,
        positive=learned.positive,
        positive_weights=tuple(learned.positive_weights),
        negative=learned.negative,
        negative_weights=tuple(learned.negative_weights),
        calibration=(
            Calibration(calibration["mean"], calibration["spread"], calibration.get("stories", 0))
            if calibration.get("mean") is not None and calibration.get("spread")
            else None
        ),
        affinity={int(feed_id): value for feed_id, value in learned.affinity.items()},
    )


def _described(key, seen, learned):
    """What the report says of one profile: its scope, the sites measured, and what it had learned at the start."""
    return {
        "scope": "team" if key.scope != SCOPE_PERSONAL else SCOPE_PERSONAL,
        "sites": len(seen),
        "examples": len(learned.examples),
        "positive_centroids": len(learned.positive_weights),
        "negative_centroids": len(learned.negative_weights),
        "calibrated": bool((learned.calibration or {}).get("mean") is not None),
        "sites_with_affinity": len(learned.affinity),
    }


def _history(user, key, accounts, seen, since, until, unread_sample):
    """{story hash: {kinds}} of the person's stories published between since and until on the sites seen, under the
    profile key: what they opened, read, saved, shared and pressed in that time, and a sample of what they left
    unread. Read only."""
    kinds = defaultdict(set)
    for press in MRelevanceFeedback.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id=user.pk,
        updated_date__gte=since,
        updated_date__lt=until,
    ).only("story_hash", "value"):
        kinds[press.story_hash].add(MORE if press.value == PRESS_MORE else LESS)
    seconds = defaultdict(int)
    for signal in MRelevanceSignal.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id=user.pk,
        date__gte=since,
        date__lt=until,
        excluded__ne=True,
    ).only("story_hash", "kind", "seconds"):
        if signal.kind in (SIGNAL_OPEN, SIGNAL_READ):
            seconds[signal.story_hash] = max(seconds[signal.story_hash], signal.seconds or 0)
        elif signal.kind == SIGNAL_SAVE:
            kinds[signal.story_hash].add(SAVED)
        elif signal.kind == SIGNAL_SHARE:
            kinds[signal.story_hash].add(SHARED)
    # evaluation.py: the read times kept for every account's last 8 days, read as the measuring command reads them.
    from apps.relevance.management.commands.relevance_measure import read_times

    for story_hash, read_seconds in read_times(user.pk).items():
        seconds[story_hash] = max(seconds[story_hash], read_seconds)
    for story_hash, read_seconds in seconds.items():
        if read_seconds >= RTrendingStory.MIN_READ_TIME_SECONDS:
            kinds[story_hash].add(OPENED)
        if read_seconds >= RTrendingStory.GOOD_READ_TIME_SECONDS:
            kinds[story_hash].add(READ_30S)
    for document, field, kind in (
        (MStarredStory, "starred_date", SAVED),
        (MSharedStory, "shared_date", SHARED),
    ):
        for saved in document.objects(
            user_id=user.pk, **{"%s__gte" % field: since, "%s__lt" % field: until}
        ).only("story_hash"):
            if saved.story_hash:
                kinds[saved.story_hash].add(kind)

    published = _published(seen, since, until)
    kinds = {
        story_hash: story_kinds
        for story_hash, story_kinds in kinds.items()
        if feed_id_of(story_hash) in seen and story_hash in published
    }
    for story_hash in _unread(accounts, user, published, set(kinds), unread_sample):
        kinds[story_hash] = {UNREAD}
    return kinds


def _published(seen, since, until):
    """{story hash: the site} of the newest UNREAD_PER_SITE stories of each site seen published between since and
    until, from each site's story index, one round trip."""
    r = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = r.pipeline(transaction=False)
    feed_ids = sorted(seen)
    # evaluation.py: a site's story index is scored by each story's date as apps/rss_feeds/models.py MStory writes it,
    # as apps/relevance/builder.py reads it.
    lowest, highest = _index_time(since), "(%s" % _index_time(until)
    for feed_id in feed_ids:
        pipeline.zrevrangebyscore("zF:%s" % feed_id, highest, lowest, start=0, num=UNREAD_PER_SITE)
    return {
        story_hash: feed_id
        for feed_id, story_hashes in zip(feed_ids, pipeline.execute())
        for story_hash in story_hashes
    }


def _unread(accounts, user, published, engaged, unread_sample):
    """Up to unread_sample of the published stories the person did nothing with (engaged) and whose site's read set,
    the one they read it with, doesn't hold, the same ones for the same history: in the order of a checksum of each
    story hash. One round trip of read sets."""
    candidates = sorted(
        (story_hash for story_hash in published if story_hash not in engaged),
        key=lambda story_hash: (zlib.crc32(story_hash.encode("utf-8")), story_hash),
    )
    by_site = defaultdict(list)
    for story_hash in candidates:
        by_site[published[story_hash]].append(story_hash)
    if not by_site:
        return []
    pipeline = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).pipeline(transaction=False)
    sites = sorted(by_site)
    for feed_id in sites:
        pipeline.smismember("RS:%s:%s" % (accounts.read_user_id(feed_id), feed_id), by_site[feed_id])
    read = {
        story_hash
        for feed_id, flags in zip(sites, pipeline.execute())
        for story_hash, is_read in zip(by_site[feed_id], flags)
        if is_read
    }
    return [story_hash for story_hash in candidates if story_hash not in read][:unread_sample]


def _index_time(date):
    return time.mktime(date.timetuple())


def _stories(story_hashes):
    """These stories as apps/rss_feeds/models.py Feed.format_stories makes them, those still stored."""
    stories = []
    for batch in chunks(story_hashes, STORY_BATCH):
        stories.extend(Feed.format_stories(MStory.objects(story_hash__in=batch)))
    return stories


def _calibrated(profile, found):
    """{story hash: calibrated similarity} of the stories with an embedding, for a profile with similarity."""
    if not found or not profile.has_similarity:
        return {}
    story_hashes = sorted(found)
    similarity = profile.similarity(
        np.array([found[story_hash] for story_hash in story_hashes], dtype=np.float32)
    )
    return {story_hash: float(value) for story_hash, value in zip(story_hashes, similarity)}


def _measured_setting(setting, measured, pressed, profiles):
    """What one setting does with the measured stories: each kind's stories by group, the score, and the stories
    pressed Less that it puts in the top two groups and pressed More in the bottom two."""
    groups = {kind: Counter() for kind in KINDS}
    less_in_top, more_in_bottom = [], []
    for story_hash, entry in sorted(measured.items()):
        tier = _tier(setting, story_hash, entry, pressed, profiles[entry.profile])
        for kind in entry.kinds:
            groups[kind][tier] += 1
        if LESS in entry.kinds and tier in TOP_GROUPS:
            less_in_top.append(story_hash)
        if MORE in entry.kinds and tier in BOTTOM_GROUPS:
            more_in_bottom.append(story_hash)
    opened_top, unread_top = _top_share(groups[OPENED]), _top_share(groups[UNREAD])
    return {
        "name": setting.name,
        "cuts": list(setting.cuts),
        "weights": list(setting.weights),
        "scale": setting.scale,
        "nudge": list(setting.nudge),
        "groups": {kind: {str(tier): groups[kind][tier] for tier in GROUPS} for kind in KINDS},
        "score": {
            "opened_top": opened_top,
            "unread_top": unread_top,
            "lift": round(opened_top / unread_top, 2) if opened_top is not None and unread_top else None,
            "less_in_top": len(less_in_top),
            "more_in_bottom": len(more_in_bottom),
        },
        "less_in_top_stories": less_in_top,
        "more_in_bottom_stories": more_in_bottom,
    }


def _top_share(counted):
    """The share, to 4 places, of a kind's stories in the top two groups, or None for a kind with none."""
    total = sum(counted.values())
    if not total:
        return None
    return round(sum(counted[tier] for tier in TOP_GROUPS) / total, 4)


def _tier(setting, story_hash, entry, pressed, profile):
    """A story's group under a setting, decided as apps/relevance/scorer.py decides it, without a press of its own:
    its own training first, then its score with the setting's weights, scale and cuts, nudged by the other stories'
    presses like it within NUDGE_LIMIT."""
    if entry.training.score:
        return 2 if entry.training.score > 0 else -2
    # evaluation.py: no profile has interests yet (apps/relevance/scorer.py interest_part), so their weight is never
    # counted; it stays in a setting for when they come.
    similarity_weight, _, affinity_weight = setting.weights
    parts = []
    if entry.similarity is not None:
        parts.append((similarity_weight, math.tanh(entry.similarity / setting.scale)))
    parts.append((affinity_weight, profile.affinity.get(entry.feed_id, 0.0)))
    weights = sum(weight for weight, _ in parts)
    score = sum(weight * value for weight, value in parts) / weights if weights else 0.0
    score = round(max(-1.0, min(1.0, score)), SCORE_PLACES)
    nudged = 0.0
    if entry.vector is not None:
        for place, pressed_hash, value, vector in pressed:
            if place == entry.profile and pressed_hash != story_hash:
                nudged += nudge_with(setting.nudge, _cosine(entry.vector, vector), value)
    nudged = max(-NUDGE_LIMIT, min(NUDGE_LIMIT, nudged))
    return tier_with(setting.cuts, round(score + nudged, SCORE_PLACES))


def _cosine(first, second):
    first, second = np.asarray(first, dtype=np.float64), np.asarray(second, dtype=np.float64)
    norms = np.linalg.norm(first) * np.linalg.norm(second)
    return float(first @ second / norms) if norms else 0.0
