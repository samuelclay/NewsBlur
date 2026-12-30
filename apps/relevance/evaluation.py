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
- unread: a sample of up to unread_sample of those days' stories the person did none of the above with and that are
  unread for them as the reader decides it (apps/reader/models.py UserSubscription.unread_story_hashes_for_story_hashes:
  a site or folder marked read, the unread cutoff and auto mark read count, and a story marked unread by hand is
  unread), drawn from each site's newest UNREAD_PER_SITE of those days, the same stories for the same history (by a
  checksum of each story hash).
Reading comes from the reads relevance collected for the person (apps/relevance/models.py MRelevanceSignal) and, for
the last 8 days, the read times every account's reading keeps (apps/statistics/rtrending.py); saves and shares from
the saved and shared stories themselves, so an account that never used relevance has them too. A story the person did
something with is looked up by its own hash, however many stories its site published, and counted when it was
published in those days; only the unread sample keeps to each site's newest.

No story is placed by what it taught. Each profile is learned as it would have been at the start of those days
(apps/relevance/builder.py learn, until): from presses, reading, saves and shares before then and the stories
published before then, so a story's own opening, saving or press never pulls it up or down, and a story the profile
learned from anyway is left out. Training is today's, and decides its stories' groups as it does in a list. A press
in those days nudges the other stories like its story, as pressing it in a list does, by the setting's thresholds,
but only a story it could have nudged when it was made, and only where the story was then: each kind of story is
placed as it stood at its own moment, when it was opened, read, saved, shared or pressed (its first such moment), with
the presses made after the story was published and before that moment, since a press nudges only the stories already
in a list and nothing after the moment could have placed it there; a story left unread is placed as it stood at the end
of those days, through which it stayed unread, so every press made between its publishing and then counts.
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

from apps.reader.models import UserSubscription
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
# (apps/relevance/training.py StoryTraining), its calibrated similarity or None, its embedding or None, when it was
# published (a Unix time), and {kind: the Unix time of its moment} of the kinds it is counted under.
Measured = namedtuple(
    "Measured", ["profile", "feed_id", "training", "similarity", "vector", "published", "moments"]
)
# evaluation.py: a press made in the measured days, for the stories it nudges: its profile's place, its story, its
# value, its story's embedding and when it was made (a Unix time).
Pressed = namedtuple("Pressed", ["profile", "story_hash", "value", "vector", "made"])
# evaluation.py: how many unread candidates one ask of the reader's unread decision takes, four Redis commands each.
UNREAD_BATCH = 500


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
        learned_from = {example.story_hash for example in learned.examples}
        engaged = {
            story_hash: moments
            for story_hash, moments in _engaged(user, key, seen, since, until).items()
            if story_hash not in learned_from
        }
        stories = _stories(sorted(engaged))
        gone += len(engaged) - len(stories)
        stories = [story for story in stories if _published_between(story, since, until)]
        unread = _unread(user, accounts, seen, since, until, set(engaged) | learned_from, unread_sample)
        unread_stories = _stories(unread)
        gone += len(unread) - len(unread_stories)
        moments = {
            story_hash: engaged[story_hash] for story_hash in (story["story_hash"] for story in stories)
        }
        moments.update((story["story_hash"], {UNREAD: _unix(until)}) for story in unread_stories)
        stories += unread_stories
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
            published = int(story["story_timestamp"])
            # evaluation.py: nothing happens to a story before it is published, so each moment is at least its
            # publishing; a read known only by its day (_recent_read_times) and published later that day is placed
            # as of its publishing, where no press made in that day can be shown to have come before the read.
            story_moments = {kind: max(when, published) for kind, when in moments[story_hash].items()}
            measured[story_hash] = Measured(
                place,
                story["story_feed_id"],
                training.get(story_hash, UNTRAINED),
                similarities.get(story_hash),
                found.get(story_hash),
                published,
                story_moments,
            )
            for value, kind in ((PRESS_MORE, MORE), (PRESS_LESS, LESS)):
                if kind in story_moments and story_hash in found:
                    pressed.append(Pressed(place, story_hash, value, found[story_hash], story_moments[kind]))

    report = {
        "username": user.username,
        "days": days,
        "since": since.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "until": until.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "profiles": profiles,
        "stories": {kind: sum(1 for entry in measured.values() if kind in entry.moments) for kind in KINDS},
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


def _unix(date):
    """A UTC datetime as a Unix time."""
    return date.replace(tzinfo=datetime.timezone.utc).timestamp()


def _day_began(date):
    """The Unix time the UTC day of a date, or of a UTC datetime, began."""
    return _unix(datetime.datetime(date.year, date.month, date.day))


def _engaged(user, key, seen, since, until):
    """{story hash: {kind: the Unix time of its first moment of that kind}} of what the person did between since and
    until with stories of the sites seen, under the profile key: what they opened, read, saved, shared and pressed.
    A read is timed by its signal, and by the beginning of its day (_recent_read_times) on a day no signal of that kind
    times it; the first of these moments is the read's. Read only."""
    moments = defaultdict(dict)

    def happened(story_hash, kind, when):
        if story_hash and feed_id_of(story_hash) in seen:
            moments[story_hash][kind] = min(moments[story_hash].get(kind, when), when)

    for press in MRelevanceFeedback.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id=user.pk,
        updated_date__gte=since,
        updated_date__lt=until,
    ).only("story_hash", "value", "updated_date"):
        happened(press.story_hash, MORE if press.value == PRESS_MORE else LESS, _unix(press.updated_date))
    timed = []
    for signal in MRelevanceSignal.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id=user.pk,
        date__gte=since,
        date__lt=until,
        excluded__ne=True,
    ).only("story_hash", "kind", "seconds", "date"):
        if signal.kind in (SIGNAL_OPEN, SIGNAL_READ):
            timed.append(
                (signal.story_hash, signal.seconds or 0, _unix(signal.date), _day_began(signal.date))
            )
        elif signal.kind == SIGNAL_SAVE:
            happened(signal.story_hash, SAVED, _unix(signal.date))
        elif signal.kind == SIGNAL_SHARE:
            happened(signal.story_hash, SHARED, _unix(signal.date))
    dated = [
        (story_hash, seconds, day)
        for story_hash, seconds, day in _recent_read_times(user.pk)
        if _unix(since) <= day < _unix(until)
    ]
    # evaluation.py: for each story and each kind of read, every moment known of it counts and the first is the
    # read's: a signal's own time, and a day's record of the read, which knows only its day, on a day no signal of
    # that kind times the story, since that signal places the day's read more exactly.
    for kind, least in (
        (OPENED, RTrendingStory.MIN_READ_TIME_SECONDS),
        (READ_30S, RTrendingStory.GOOD_READ_TIME_SECONDS),
    ):
        timed_days = set()
        for story_hash, seconds, when, day in timed:
            if seconds >= least:
                happened(story_hash, kind, when)
                timed_days.add((story_hash, day))
        for story_hash, seconds, day in dated:
            if seconds >= least and (story_hash, day) not in timed_days:
                happened(story_hash, kind, day)
    for document, field, kind in (
        (MStarredStory, "starred_date", SAVED),
        (MSharedStory, "shared_date", SHARED),
    ):
        for saved in document.objects(
            user_id=user.pk, **{"%s__gte" % field: since, "%s__lt" % field: until}
        ).only("story_hash", field):
            happened(saved.story_hash, kind, _unix(getattr(saved, field)))
    return dict(moments)


def _recent_read_times(user_id):
    """[(story hash, seconds, the Unix time its day began)] of the read times kept for the person's last reads, each day
    a story was read on (apps/statistics/rtrending.py keeps the longest read of a day for 8 days), read as the
    measuring command reads them (relevance_measure.py read_times) but keeping the day: one ZMSCORE per day and shard
    key, READ_TIME_BATCH a round trip outside a transaction. A read these records alone know of on a day is dated by the
    beginning of that day, or by its story's publishing when that came later in the day (evaluate), the earliest
    moment it can have happened, so it is never placed after a press made later that day."""
    # evaluation.py: the measuring command's own constants and key, imported here since the command imports this module.
    from apps.relevance.management.commands.relevance_measure import (
        READ_TIME_BATCH,
        RECENT_READS,
    )

    story_hashes = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL).lrange(
        "lRS:%s" % user_id, 0, RECENT_READS - 1
    )
    if not story_hashes:
        return []
    by_shard = defaultdict(list)
    for story_hash in dict.fromkeys(story_hashes):
        by_shard[RTrendingStory._story_shard(story_hash)].append(story_hash)
    today = datetime.datetime.utcnow().date()
    lookups = [
        (day, "%s:%s:%s" % (RTrendingStory.USER_DURATION_PREFIX, day.strftime("%Y-%m-%d"), shard), hashes)
        for day in (today - datetime.timedelta(days=back) for back in range(RTrendingStory.TTL_DAYS))
        for shard, hashes in sorted(by_shard.items())
    ]
    stats = redis.Redis(connection_pool=settings.REDIS_STATISTICS_POOL)
    reads = []
    for batch in chunks(lookups, READ_TIME_BATCH):
        pipeline = stats.pipeline(transaction=False)
        for _, key, hashes in batch:
            pipeline.zmscore(
                key, [RTrendingStory._story_user_member(story_hash, user_id) for story_hash in hashes]
            )
        for (day, _, hashes), scores in zip(batch, pipeline.execute()):
            began = _day_began(day)
            reads.extend(
                (story_hash, int(seconds), began) for story_hash, seconds in zip(hashes, scores) if seconds
            )
    return reads


def _published_between(story, since, until):
    """Whether a story (as Feed.format_stories makes it) was published between since and until."""
    return _unix(since) <= int(story["story_timestamp"]) < _unix(until)


def _unread(user, accounts, seen, since, until, left_out, unread_sample):
    """Up to unread_sample story hashes of the sites seen, published between since and until, that are unread for the
    person as the reader decides it and that are not left_out, the stories they did something with and those the
    profile learned from: drawn from each site's newest UNREAD_PER_SITE of those days (one round trip of the sites'
    story indexes), in the order of a checksum of each story hash, and asked of the reader's unread decision
    (UserSubscription.unread_story_hashes_for_story_hashes, read only) UNREAD_BATCH at a time until the sample is full:
    each ask is one query of the person, one find of their folders' auto mark read settings for Premium Archive, and
    one Redis round trip of four commands a story."""
    published = _published(seen, since, until)
    candidates = sorted(
        (story_hash for story_hash in published if story_hash not in left_out),
        key=lambda story_hash: (zlib.crc32(story_hash.encode("utf-8")), story_hash),
    )
    if not candidates:
        return []
    usersubs = accounts.subscriptions(feed_ids=sorted(seen))
    unread = []
    for batch in chunks(candidates, UNREAD_BATCH):
        found = set(
            UserSubscription.unread_story_hashes_for_story_hashes(
                user.pk, batch, usersubs=usersubs, cutoff_date=user.profile.unread_cutoff, accounts=accounts
            )
        )
        unread.extend(story_hash for story_hash in batch if story_hash in found)
        if len(unread) >= unread_sample:
            break
    return unread[:unread_sample]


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
    """What one setting does with the measured stories: each kind's stories by group, each placed as it stood at its
    moment of that kind, the score, and the stories pressed Less that it puts in the top two groups and pressed More
    in the bottom two."""
    groups = {kind: Counter() for kind in KINDS}
    less_in_top, more_in_bottom = [], []
    for story_hash, entry in sorted(measured.items()):
        for kind, moment in entry.moments.items():
            tier = _tier(setting, story_hash, entry, moment, pressed, profiles[entry.profile])
            groups[kind][tier] += 1
            if kind == LESS and tier in TOP_GROUPS:
                less_in_top.append(story_hash)
            if kind == MORE and tier in BOTTOM_GROUPS:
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


def _tier(setting, story_hash, entry, moment, pressed, profile):
    """A story's group under a setting at its moment, decided as apps/relevance/scorer.py decides it, without a press
    of its own: its own training first, then its score with the setting's weights, scale and cuts, nudged within
    NUDGE_LIMIT by the other stories' presses like it made after it was published and before moment."""
    if entry.training.score:
        return 2 if entry.training.score > 0 else -2
    # evaluation.py: the measure reads none of what AI matching answered for a profile's interests
    # (apps/relevance/scorer.py interest_part), so their weight is never counted; it stays in a setting for when it
    # does.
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
        for press in pressed:
            if (
                press.profile == entry.profile
                and press.story_hash != story_hash
                and entry.published <= press.made < moment
            ):
                nudged += nudge_with(setting.nudge, _cosine(entry.vector, press.vector), press.value)
    nudged = max(-NUDGE_LIMIT, min(NUDGE_LIMIT, nudged))
    return tier_with(setting.cuts, round(score + nudged, SCORE_PLACES))


def _cosine(first, second):
    first, second = np.asarray(first, dtype=np.float64), np.asarray(second, dtype=np.float64)
    norms = np.linalg.norm(first) * np.linalg.norm(second)
    return float(first @ second / norms) if norms else 0.0
