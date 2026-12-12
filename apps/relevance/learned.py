"""What a profile has learned, ready for the scorer (part S5) to use: learned_profile(key) reads it, with the centroids
unpacked into arrays, and LearnedProfile.similarity turns story embeddings (apps/relevance/vectors.py) into similarity
scores calibrated for the profile, so the same fixed cuts mean the same thing for every reader.

The raw similarity of a story is how close it is to the nearest positive centroid less how close it is to the
nearest negative one (raw_similarity). The builder (apps/relevance/builder.py) calibrates it over a sample of the
profile's own recent stories, and similarity answers (raw - mean) / spread. Both use raw_similarity, so the
calibration always describes the score the scorer reads.

A profile that has learned nothing yet answers with no similarity (has_similarity false) and no site affinity: its
stories have nothing to rank them but presses and training.

It carries the profile's interests that count now too (apps/relevance/interests.py), neither paused nor removed, each
with the weight a match of it counts with, for the scorer's interests part and for AI matching
(apps/relevance/matching.py), and the profile document's id, which names what matching keeps for it
(apps/relevance/verdicts.py). A profile with interests counts even before its first rebuild."""

import threading
from collections import OrderedDict, namedtuple
from types import MappingProxyType

import numpy as np

from apps.relevance.models import MRelevanceProfile

VECTOR_DIMENSIONS = 256
# learned.py: how many profiles one process keeps unpacked. A full profile is under 100 KB unpacked.
CACHE_PROFILES = 256
# learned.py: a match of an interest someone set by hand counts this many times its strength.
HAND_SET_FACTOR = 2

Calibration = namedtuple("Calibration", ["mean", "spread", "stories"])
# learned.py: an interest that counts now: its id, the token what was asked about its description is kept under, its
# direction (1 or -1), the weight a match of it counts with (apps/relevance/interests.py interest_weight) and the
# description AI matching asks about.
Interest = namedtuple("Interest", ["interest_id", "token", "direction", "weight", "description"])


def pack_vectors(vectors):
    """Unit vectors (rows of a k x 256 array) as bytes: k x 256 float32, little endian, one after another. None for
    none."""
    if vectors is None or not len(vectors):
        return None
    return np.asarray(vectors, dtype="<f4").tobytes()


def unpack_vectors(data):
    """The k x 256 float32 array pack_vectors packed, read only, or None for none."""
    if not data:
        return None
    vectors = np.frombuffer(bytes(data), dtype="<f4").reshape(-1, VECTOR_DIMENSIONS).astype(np.float32)
    vectors.setflags(write=False)
    return vectors


def raw_similarity(positive, negative, vectors):
    """For each row of vectors (unit length story embeddings, n x 256), the cosine similarity to the nearest positive
    centroid less the one to the nearest negative centroid, as an array of n floats: only the first with no negative
    centroid, only minus the second with no positive one. None with neither."""
    if positive is None and negative is None:
        return None
    vectors = np.asarray(vectors, dtype=np.float64).reshape(-1, VECTOR_DIMENSIONS)
    raw = np.zeros(len(vectors))
    if positive is not None:
        raw += (vectors @ np.asarray(positive, dtype=np.float64).T).max(axis=1)
    if negative is not None:
        raw -= (vectors @ np.asarray(negative, dtype=np.float64).T).max(axis=1)
    return raw


class LearnedProfile(
    namedtuple(
        "LearnedProfile",
        [
            "revision",
            "positive",
            "positive_weights",
            "negative",
            "negative_weights",
            "calibration",
            "affinity",
            "reset_date",
            "profile_id",
            "interests",
        ],
        defaults=(None, None, ()),
    )
):
    """A profile's learned data. revision is 0 for a profile never built, and goes up with every rebuild that changed
    anything. positive and negative are k x 256 float32 arrays of centroids, or None; their weights are tuples, one
    per centroid. calibration is a Calibration, or None when there is no centroid or too few stories to calibrate
    with. affinity is {feed id: value between -0.5 and 0.5}, without the sites at 0. reset_date is when someone last
    reset the profile (apps/relevance/reset.py), from which alone it learned, or None. profile_id is the profile
    document's id as a string, None for none, and interests a tuple of the Interests that count now."""

    @property
    def has_similarity(self):
        """Whether stories can be scored by similarity: there is a centroid, and a calibration for it."""
        return (self.positive is not None or self.negative is not None) and self.calibration is not None

    def similarity(self, vectors):
        """The calibrated similarity of each row of vectors (n x 256), (raw - mean) / spread, as an array of n
        floats, or None when the profile has no similarity (has_similarity)."""
        if not self.has_similarity:
            return None
        raw = raw_similarity(self.positive, self.negative, vectors)
        return (raw - self.calibration.mean) / self.calibration.spread


NOTHING_LEARNED = LearnedProfile(0, None, (), None, (), None, MappingProxyType({}))

_cache = OrderedDict()
_cache_lock = threading.Lock()


def learned_profile(key):
    """What the profile key (apps/relevance/access.py RelevanceProfileKey) has learned, as a LearnedProfile, or
    NOTHING_LEARNED for a profile that doesn't exist, or was never built and never had interests. Asks Mongo for the
    profile's revision, and for the rest only when this process doesn't already hold that revision of that very
    document since its last reset, with those interests, so a profile deleted and made again, or reset (which starts
    its revisions again), is never answered from what it learned before, and an interest changed counts at once.
    """
    current = (
        MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
        .only("id", "revision", "reset_date", "interests_revision")
        .as_pymongo()
        .first()
    )
    if not current or not (current.get("revision") or current.get("interests_revision")):
        return NOTHING_LEARNED
    version = (
        current["_id"],
        current.get("revision"),
        current.get("reset_date"),
        current.get("interests_revision"),
    )
    cache_key = (key.account_id, key.scope)
    with _cache_lock:
        cached = _cache.get(cache_key)
        if cached and cached[0] == version:
            _cache.move_to_end(cache_key)
            return cached[1]

    profile = MRelevanceProfile.objects(id=current["_id"]).exclude("examples").first()
    if not profile or not (profile.revision or profile.interests_revision):
        return NOTHING_LEARNED
    learned = _unpacked(profile)
    with _cache_lock:
        _cache[cache_key] = (
            (profile.id, profile.revision, profile.reset_date, profile.interests_revision),
            learned,
        )
        _cache.move_to_end(cache_key)
        while len(_cache) > CACHE_PROFILES:
            _cache.popitem(last=False)
    return learned


def interest_weight(interest):
    """How much a match of an interest (apps/relevance/models.py MRelevanceInterest) counts: its strength, twice over
    when someone set it by hand."""
    return (interest.strength or 1) * (HAND_SET_FACTOR if interest.set_by_hand else 1)


def counting_interests(interests):
    """The Interests of these stored interests that count now: neither paused nor removed, with a description to ask
    about and a direction."""
    return tuple(
        Interest(
            interest.interest_id,
            interest.token,
            interest.direction,
            interest_weight(interest),
            interest.description,
        )
        for interest in interests or ()
        if not interest.paused
        and not interest.removed
        and interest.description
        and interest.direction in (1, -1)
    )


def _unpacked(profile):
    calibration = profile.calibration or {}
    return LearnedProfile(
        revision=profile.revision or 0,
        positive=unpack_vectors(profile.positive_centroids),
        positive_weights=tuple(profile.positive_weights or ()),
        negative=unpack_vectors(profile.negative_centroids),
        negative_weights=tuple(profile.negative_weights or ()),
        calibration=(
            Calibration(calibration["mean"], calibration["spread"], calibration.get("stories", 0))
            if calibration.get("mean") is not None and calibration.get("spread")
            else None
        ),
        # learned.py: read only, as the centroids are, since every caller of this process shares it.
        affinity=MappingProxyType(
            {int(feed_id): value for feed_id, value in (profile.affinity or {}).items()}
        ),
        reset_date=profile.reset_date,
        profile_id=str(profile.id),
        interests=counting_interests(profile.interests),
    )
