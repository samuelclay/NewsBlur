"""The profile builder: turns what a relevance profile has learned from into what the scorer reads
(apps/relevance/learned.py), and writes it on the profile (apps/relevance/models.py MRelevanceProfile) in one update.

refresh_profile(key) rebuilds one profile, under a lease of its own, always from a task (apps/relevance/tasks.py):

1. It collects the profile's waiting reads, saves and shares first (apps/relevance/signals.py collect_signals). A
   collection another task holds is not an error: the rebuild learns from what is already there.
2. Examples, from the last EXAMPLE_DAYS days. A press is worth PRESS_WEIGHT, More as a positive and Less as a
   negative, and beats everything else on its story. Otherwise a story counts as the strongest of what the profile's
   people did with it (SIGNAL_WEIGHTS: a save or a share, a read of 30 seconds or more, an open of 3 seconds or more)
   and what its training says of it (a story level like is a positive of TRAINED_LIKE_WEIGHT, a dislike or a Hide a
   negative of TRAINED_DISLIKE_WEIGHT). A signal its person removed counts for nothing. Nothing passive is ever a
   negative: a story scrolled past, marked read in bulk or never opened is no example at all. At most MAX_POSITIVES
   and MAX_NEGATIVES are kept, the strongest, then the newest.
3. Each example's story embedding (apps/relevance/vectors.py), asked for with the calibration sample in as few
   requests as they fit. A story without one stays an example for its site and joins no centroid.
4. Centroids: up to MAX_POSITIVE_CENTROIDS and MAX_NEGATIVE_CENTROIDS weighted centroids of the examples' embeddings,
   by spherical k-means seeded with KMEANS_SEED, so the same examples always give the same centroids. One or two
   examples are their own centroids, and none leave the side without any.
5. Calibration: the mean and spread of the raw similarity over a sample of the profile's own recent stories, on its
   sites that are indexed for discovery (_calibration_sample).
6. Site affinity: for each of the profile's sites, from the last HABIT_DAYS days, how much more or less of it gets
   read than of the profile's other sites, how many of its stories were read long, saved or shared, and the site's
   own training as a nudge (_affinity), capped at AFFINITY_CAP either way.

Whose reading, saves and training teach a profile: a person's own profile, theirs on their own sites; a team's, the
team's on its sites, from each teammate who holds a seat now, with the team's training kept on its owner's account
and none of the owner's global training. A team's profile learns from reading only in shared and read receipts
folders: a site its people get only in personal folders has no reading measured (team_readers), and each read state
of a site that read it only in personal folders for a time counts only on stories published since it began to teach
(apps/team/models.py TeamSiteTaught, _recent_reading). Presses stay with the profile whoever made them.

The rebuild writes only when what it learned differs from what the profile holds (its fingerprint), and then raises
the revision by one, in one update that also checks the revision it started from, so two rebuilds of the same inputs
end as one revision. A failure anywhere, the search index or Mongo away, its last write included, leaves the last
profile written as it was and records the failure and when. Only the rebuild that began last reports on the profile
(Attempt): one that a newer rebuild, or a reset, has replaced while it worked changes nothing. A profile someone reset
(apps/relevance/reset.py) learns its presses, signals and sites' habits only from its reset on (measured_since)."""

import contextlib
import datetime
import hashlib
import json
import math
import time
import uuid
import zlib
from collections import defaultdict, namedtuple
from itertools import chain

import numpy as np
from django.contrib.auth.models import User
from django.db import DatabaseError
from pymongo.errors import PyMongoError
from redis.exceptions import LockError, RedisError

from apps.analyzer.models import ClassifierContext, MClassifierPrompt
from apps.reader.models import UserSubscription
from apps.relevance import vectors
from apps.relevance.access import has_relevance
from apps.relevance.interests import settle_after_rebuild
from apps.relevance.learned import pack_vectors, raw_similarity, unpack_vectors
from apps.relevance.models import (
    EXAMPLE_LESS,
    EXAMPLE_MORE,
    EXAMPLE_TRAINED,
    SIGNAL_DAYS,
    SIGNAL_OPEN,
    SIGNAL_READ,
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    STATE_BUILDING,
    STATE_BUILT,
    STATE_FAILED,
    MRelevanceExample,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    is_team_scope,
    refresh_lease_key,
    relevance_redis,
    team_id_of_scope,
)
from apps.relevance.refresh import request_refresh
from apps.relevance.signals import collect_signals
from apps.relevance.training import story_training
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts
from apps.team.folders import team_site_map
from apps.team.models import TeamMember
from utils import log as logging
from utils.feed_functions import chunks

EXAMPLE_DAYS = SIGNAL_DAYS
HABIT_DAYS = 30

PRESS_WEIGHT = 1.0
SIGNAL_WEIGHTS = {SIGNAL_SAVE: 0.8, SIGNAL_SHARE: 0.8, SIGNAL_READ: 0.4, SIGNAL_OPEN: 0.15}
TRAINED_LIKE_WEIGHT = 0.6
TRAINED_DISLIKE_WEIGHT = 0.4
MAX_POSITIVES = 200
MAX_NEGATIVES = 100

MAX_POSITIVE_CENTROIDS = 8
MAX_NEGATIVE_CENTROIDS = 4
KMEANS_SEED = 2611
KMEANS_ROUNDS = 25

# builder.py: the stories looked at for what the profile's training marks: the newest of the last EXAMPLE_DAYS days on
# the sites its training covers, those trained site by site first, between TRAINING_MIN_PER_SITE and
# TRAINING_MAX_PER_SITE a site and TRAINING_STORIES in all, so at most TRAINING_STORIES // TRAINING_MIN_PER_SITE sites.
TRAINING_STORIES = 1000
TRAINING_MIN_PER_SITE = 10
TRAINING_MAX_PER_SITE = 100

# builder.py: the newest stories of each site in the last HABIT_DAYS days that its read share is measured over, and
# that the calibration sample is drawn from.
HABIT_STORIES_PER_SITE = 50
# builder.py: a site with fewer recent stories than this says nothing yet about how much of it gets read.
READ_SHARE_MIN_STORIES = 5
READ_SHARE_WEIGHT = 0.4
ENGAGED_WEIGHT = 0.4
# builder.py: how many long reads, saves and shares of a site's stories make its engagement about two thirds of full.
ENGAGED_SCALE = 3.0
SITE_TRAINING_NUDGE = 0.6
# builder.py: the most a site's affinity lifts or lowers its stories. Below the design's cut for Highly relevant
# (0.55), so a site on its own places a story in Likely relevant at most and Less relevant at least.
AFFINITY_CAP = 0.5
# builder.py: the most sites a profile keeps an affinity for, the strongest.
AFFINITY_SITES = 2000

CALIBRATION_STORIES = 400
CALIBRATION_MIN_STORIES = 20
MIN_SPREAD = 0.01

# builder.py: how long a rebuild's lease lasts if the rebuild dies holding it.
LEASE_SECONDS = 10 * 60
# builder.py: how many Redis commands go in one round trip, outside a transaction.
REDIS_BATCH = 500

# builder.py: what refresh_profile answers.
REBUILT = "rebuilt"
UNCHANGED = "unchanged"
BUSY = "busy"
FAILED = "failed"
SUPERSEDED = "superseded"
NO_PROFILE = "no_profile"
NOT_SERVED = "not_served"
# builder.py: the failures recorded: the discovery index couldn't be read; something unexpected was raised, which is
# raised on for Sentry; and, as a reader takes it (rebuild_state), a rebuild whose worker stopped before it finished.
# A database that was away is recorded by its error's class name.
SEARCH_UNAVAILABLE = "search_unavailable"
ERROR = "error"
STOPPED = "stopped"

Example = namedtuple("Example", ["story_hash", "sign", "weight", "kind", "date"])
# builder.py: the sites a profile ranks and what teaches it about them. readers is {feed id: [the accounts whose read
# state of the site is the profile's reading]}, people the user ids whose signals count, context the training that
# scores the sites' stories (apps/analyzer/models.py ClassifierContext), or None without sites, and taught_since
# {(reader account id, feed id): the Unix time that reader's read state of the site began to teach the profile after a
# time read only in personal folders} (team_taught_since), or None when no read state has one.
ProfileSites = namedtuple(
    "ProfileSites",
    ["account", "feed_ids", "trained", "context", "readers", "people", "taught_since"],
    defaults=(None,),
)
Learned = namedtuple(
    "Learned",
    [
        "examples",
        "positive",
        "positive_weights",
        "negative",
        "negative_weights",
        "calibration",
        "affinity",
        "fingerprint",
    ],
)

ENGAGED_KINDS = (SIGNAL_READ, SIGNAL_SAVE, SIGNAL_SHARE)
NO_DATE = datetime.datetime.min


@contextlib.contextmanager
def rebuild_lease(key, wait=None):
    """Yields whether this rebuild holds the profile's lease, which only one holds at a time, and gives it back
    after. With wait, it waits at most that many seconds for the rebuild holding it to let it go, as a reset does
    (apps/relevance/reset.py)."""
    lease = relevance_redis().lock(refresh_lease_key(*key), timeout=LEASE_SECONDS)
    held = lease.acquire(blocking=wait is not None, blocking_timeout=wait)
    try:
        yield held
    finally:
        if held:
            try:
                lease.release()
            except LockError:
                # builder.py: the lease ran out first, and another rebuild may hold it by now.
                pass


def refresh_profile(key):
    """Rebuild the profile key (apps/relevance/access.py RelevanceProfileKey), as the module docstring lays out.
    Returns what happened: REBUILT with a new revision, UNCHANGED when it learned what the profile already holds,
    BUSY when another rebuild holds the profile (this one asks again for later), FAILED when the search index or a
    database was away, its last write included (recorded on the profile, which keeps what it held), SUPERSEDED when
    another rebuild wrote the profile or began after this one read it, so this one changed nothing,
    NO_PROFILE for a profile never made, and NOT_SERVED for one whose account has no relevance now or, for a team's,
    no longer owns that team.

    Each rebuild is an attempt with a token of its own, written with its building state (MRelevanceProfile.attempt).
    Every later write of its own, its failure or its result, applies only while the profile still holds that token,
    so a rebuild whose lease ran out while it worked, and that a newer rebuild has since replaced, never reports on
    the profile. A building state whose rebuild stopped without a word, its worker gone, is read as failed once it is
    older than the lease (rebuild_state), and the first request after that rebuilds the profile, since the lease
    went with it."""
    with rebuild_lease(key) as held:
        if not held:
            # builder.py: what this rebuild was asked for may have come after the running one read its inputs.
            request_refresh(key)
            return BUSY
        profile = (
            MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
            .only(
                "id",
                "account_id",
                "scope",
                "revision",
                "fingerprint",
                "attempt",
                "reset_date",
                "interests",
                "interests_revision",
                "interests_presses",
                "interests_learned_date",
            )
            .first()
        )
        if not profile:
            return NO_PROFILE
        attempt = Attempt(profile, uuid.uuid4().hex)
        try:
            sites = profile_sites(key)
            if sites is None:
                return NOT_SERVED
            if not attempt.begin():
                return SUPERSEDED
            collect_signals(key)
            learned = learn(key, sites, reset_date=profile.reset_date)
            if learned is None:
                return attempt.failed(SEARCH_UNAVAILABLE)
            outcome = attempt.write(learned)
        except (PyMongoError, RedisError, DatabaseError) as e:
            return attempt.failed(type(e).__name__)
        except Exception:
            attempt.failed(ERROR)
            raise
    if outcome in (REBUILT, UNCHANGED):
        # builder.py: a rebuild is what every press asks for, so it is where a profile's interests are kept in step
        # with its presses (apps/relevance/interests.py), from the document read above, asking nothing more of a
        # profile without learned interests or presses since its interests were learned.
        try:
            settle_after_rebuild(key, profile)
        except (PyMongoError, RedisError) as e:
            logging.debug(" ***> ~FRRelevance interests of %s:%s weren't settled: %s" % (key + (e,)))
    return outcome


def rebuild_state(profile, now=None):
    """(state, failure) of a profile's rebuilds as a reader should take them (the measuring command, and anything
    that shows a profile): as written, except that a building state older than LEASE_SECONDS is a rebuild whose worker
    stopped before it finished, read as failed with the reason STOPPED. Its lease has run out by then, so the next
    rebuild asked for runs."""
    now = now or datetime.datetime.utcnow()
    if (
        profile.state == STATE_BUILDING
        and profile.state_date
        and now - profile.state_date > datetime.timedelta(seconds=LEASE_SECONDS)
    ):
        return STATE_FAILED, STOPPED
    return profile.state, profile.failure


class Attempt:
    """One rebuild of a profile, known by its token. begin writes the building state with the token, which makes this
    the profile's current attempt, and every later write of the attempt (failed, write) changes the profile only while
    the token is still the profile's, answering SUPERSEDED when another attempt has replaced it. Before it begins,
    its writes (begin, and failed for a failure before it began) apply only while the profile still holds the token it
    held when this attempt read it, so an attempt that stalled after reading the profile, while another began, changes
    nothing. A reset replaces the profile with a token of its own (apps/relevance/reset.py), so an attempt that read
    the profile before the reset, begun or not, changes nothing either."""

    def __init__(self, profile, token):
        self.profile = profile
        self.token = token
        self.began = False

    def begin(self):
        """Write the building state with this attempt's token, while the profile is still as this attempt read it.
        Returns whether it began: not when another attempt has begun since."""
        self.began = bool(
            self._current().update_one(
                set__state=STATE_BUILDING, set__state_date=datetime.datetime.utcnow(), set__attempt=self.token
            )
        )
        return self.began

    def _current(self, **filters):
        """The profile, while this is its current attempt, or before this attempt began, while the profile holds the
        token it held when this attempt read it. An attempt that failed before it began, while it already held the
        lease, becomes the current one as it records its failure."""
        filters["attempt"] = self.token if self.began else self.profile.attempt
        return MRelevanceProfile.objects(id=self.profile.id, **filters)

    def failed(self, reason):
        """Record a failure, keeping what the profile holds. FAILED, or SUPERSEDED when another attempt has replaced
        this one, which then has the profile to report on."""
        try:
            recorded = self._current().update_one(
                set__state=STATE_FAILED,
                set__state_date=datetime.datetime.utcnow(),
                set__failure=reason,
                set__attempt=self.token,
            )
        except PyMongoError as e:
            logging.debug(
                " ***> ~FRRelevance profile %s failed (%s) and could not record it: %s"
                % (self.profile, reason, e)
            )
            return FAILED
        return FAILED if recorded else SUPERSEDED

    def write(self, learned):
        """Write what the rebuild learned, in one update that checks this is still the current attempt and that the
        profile's revision is the one it began from. UNCHANGED when it learned what the profile holds, and only the
        state is written."""
        now = datetime.datetime.utcnow()
        if learned.fingerprint == self.profile.fingerprint:
            written = self._current().update_one(
                set__state=STATE_BUILT, set__state_date=now, set__built_date=now, unset__failure=True
            )
            return UNCHANGED if written else SUPERSEDED
        written = self._current(revision=self.profile.revision).update_one(
            set__examples=learned.examples,
            set__positive_centroids=pack_vectors(learned.positive),
            set__positive_weights=list(learned.positive_weights),
            set__negative_centroids=pack_vectors(learned.negative),
            set__negative_weights=list(learned.negative_weights),
            set__calibration=learned.calibration,
            set__affinity=learned.affinity,
            set__fingerprint=learned.fingerprint,
            set__revision=(self.profile.revision or 0) + 1,
            set__state=STATE_BUILT,
            set__state_date=now,
            set__built_date=now,
            unset__failure=True,
        )
        return REBUILT if written else SUPERSEDED


def profile_sites(key):
    """The sites the profile key ranks and what teaches it about them (ProfileSites), or None when its account has no
    relevance now or, for a team's profile, isn't that team's owner now. A person's own profile ranks the sites they
    follow, leaving out the team sites they see. A team's ranks the sites in its folders, held on its owner's
    account."""
    account = User.objects.select_related("profile").filter(pk=key.account_id).first()
    if not account or not has_relevance(account):
        return None
    accounts = site_accounts(account)
    if not is_team_scope(key.scope):
        rows = [
            (feed_id, is_trained)
            for feed_id, is_trained in UserSubscription.objects.filter(
                user_id=account.pk, active=True
            ).values_list("feed_id", "is_trained")
            if not accounts.is_team_site(feed_id)
        ]
        feed_ids = sorted(feed_id for feed_id, _ in rows)
        trained = sorted(feed_id for feed_id, is_trained in rows if is_trained)
        return ProfileSites(
            account=account,
            feed_ids=feed_ids,
            trained=trained,
            context=ClassifierContext(account, trained_feed_ids=trained) if feed_ids else None,
            readers={feed_id: [account.pk] for feed_id in feed_ids},
            people={account.pk},
        )

    team_id = team_id_of_scope(key.scope)
    if accounts.team_id != team_id or not accounts.is_owner:
        return None
    rows = list(
        UserSubscription.objects.filter(
            user_id=account.pk, feed_id__in=sorted(accounts.team_feed_ids), active=True
        ).values_list("feed_id", "is_trained")
    )
    feed_ids = sorted(feed_id for feed_id, _ in rows)
    trained = sorted(feed_id for feed_id, is_trained in rows if is_trained)
    site_map = team_site_map(accounts.team)
    return ProfileSites(
        account=account,
        feed_ids=feed_ids,
        trained=trained,
        context=accounts.classifier_contexts(trained, feed_ids).team if feed_ids else None,
        readers=team_readers(site_map, account.pk, feed_ids),
        people=set(
            TeamMember.objects.filter(team_id=team_id, status=TeamMember.STATUS_ACTIVE).values_list(
                "user_id", flat=True
            )
        ),
        taught_since=team_taught_since(site_map, account.pk),
    )


def team_taught_since(site_map, holder_id):
    """{(reader account id, feed id): Unix time} of the moments each read state of a team's sites began to teach the
    team's profile after a time read only in personal folders, from the team's site map (apps/team/folders.py
    taught_since): the team's own read state's under the account holding the team's sites, which reads that read state
    in every mode, and each teammate's own under theirs, leaving out any of the holding account's from before it held
    them."""
    since = {}
    for (user_id, feed_id), when in site_map["taught_since"].items():
        if user_id is None:
            since[(holder_id, feed_id)] = when
        elif user_id != holder_id:
            since[(user_id, feed_id)] = when
    return since


def team_readers(site_map, holder_id, feed_ids):
    """{feed id: [the accounts whose read state is a team's profile's reading of it]}, from the team's site map
    (apps/team/folders.py team_site_map) and the account holding the team's sites: that account's, the team's own read
    state, for a site some teammates read in a shared folder, and the own read state of each teammate who reads it in
    a read receipts folder and in no shared one, the holding account's own reading in such a folder among them.
    Nobody's for a site held only in personal folders: reading there teaches the team nothing
    (apps/relevance/access.py reading_teaches), so such a site has no readers and its reading is not measured.
    """
    readers = {}
    for feed_id in feed_ids:
        sharing = set(site_map["readers"].get(feed_id, ()))
        own = set(site_map["receivers"].get(feed_id, ())) - sharing
        readers[feed_id] = sorted(({holder_id} if sharing else set()) | own)
    return readers


def measured_since(now, days, reset_date=None):
    """When what a profile learns from over the last days days begins: that many days before now, or when someone
    last reset the profile (reset_date, apps/relevance/reset.py) when that is later, since a profile reset learns
    nothing of what came before. The builder measures presses, signals and a site's habits from it, and the Sites
    tab and Why read a site's habits from the same moment (apps/relevance/habits.py site_facts)."""
    since = now - datetime.timedelta(days=days)
    return max(since, reset_date) if reset_date else since


def learn(key, sites, now=None, reset_date=None, until=None):
    """What the profile key learns from its presses, signals, training and reading on sites (ProfileSites), as
    Learned, or None when the discovery index can't be read. reset_date is when someone last reset the profile
    (apps/relevance/reset.py): its presses, signals and sites' habits count only from then (measured_since), even a
    press or signal from before that the reset has not deleted yet, while its training and its calibration sample
    still take the sites' stories of the whole window. until, given only by the measuring command
    (apps/relevance/evaluation.py), learns as the profile would have then, with now at it: nothing pressed, read,
    saved or shared from then on, and no story published from then on, counts. A rebuild gives none and bounds
    nothing."""
    now = now or datetime.datetime.utcnow()
    since = measured_since(now, EXAMPLE_DAYS, reset_date)
    habit_window = now - datetime.timedelta(days=HABIT_DAYS)
    habit_since = measured_since(now, HABIT_DAYS, reset_date)

    passive, engaged = _signals(key, sites.people, since, habit_since, until)
    examples = _examples(
        _presses(key, since, until),
        passive,
        _trained_stories(sites, now - datetime.timedelta(days=EXAMPLE_DAYS), until),
    )
    recent, habits_read = _recent_reading(sites, habit_window, until)
    sample = _calibration_sample(sites, recent, examples) if examples else []

    asked = [example.story_hash for example in examples] + sample
    found = vectors.story_vectors(asked, wait=vectors.TASK_WAIT_SECONDS) if asked else {}
    if found is None:
        return None

    stored = []
    centroids = {}
    for sign, limit in ((1, MAX_POSITIVE_CENTROIDS), (-1, MAX_NEGATIVE_CENTROIDS)):
        members = sorted(
            (example for example in examples if example.sign == sign and example.story_hash in found),
            key=lambda example: example.story_hash,
        )
        centroids[sign] = _centroids(members, found, limit)
    for example in examples:
        stored.append(
            MRelevanceExample(
                story_hash=example.story_hash,
                sign=example.sign,
                weight=example.weight,
                kind=example.kind,
                date=example.date,
                has_vector=example.story_hash in found,
                centroid=centroids[example.sign][2].get(example.story_hash),
            )
        )
    positive, positive_weights, _ = centroids[1]
    negative, negative_weights, _ = centroids[-1]
    calibration = _calibrate(
        positive, negative, [found[story_hash] for story_hash in sample if story_hash in found]
    )
    if habit_since > habit_window:
        # builder.py: a profile someone reset learns its sites' habits only from the stories published since, while
        # its calibration still takes the sites' recent stories.
        _, habits_read = _recent_reading(sites, habit_since, until)
    affinity = _affinity(sites, habits_read, engaged)
    return Learned(
        examples=stored,
        positive=positive,
        positive_weights=positive_weights,
        negative=negative,
        negative_weights=negative_weights,
        calibration=calibration,
        affinity=affinity,
        fingerprint=_fingerprint(
            stored, positive, positive_weights, negative, negative_weights, calibration, affinity
        ),
    )


def _presses(key, since, until=None):
    pressed = MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope, updated_date__gte=since)
    if until:
        pressed = pressed.filter(updated_date__lt=until)
    return {
        press.story_hash: Example(
            press.story_hash,
            press.value,
            PRESS_WEIGHT,
            EXAMPLE_MORE if press.value > 0 else EXAMPLE_LESS,
            press.updated_date,
        )
        for press in pressed.only("story_hash", "value", "updated_date")
    }


def _signals(key, people, since, habit_since, until=None):
    """({story hash: the strongest Example of the profile's people's signals on it}, {feed id: {story hashes read
    long, saved or shared since habit_since}}), leaving out removed signals, anyone not among people and, with until,
    anything from then on."""
    strongest = {}
    engaged = defaultdict(set)
    signals = MRelevanceSignal.objects(
        account_id=key.account_id, scope=key.scope, date__gte=since, excluded__ne=True
    )
    if until:
        signals = signals.filter(date__lt=until)
    for signal in signals.only("story_hash", "kind", "user_id", "date"):
        if signal.user_id not in people:
            continue
        example = Example(signal.story_hash, 1, SIGNAL_WEIGHTS[signal.kind], signal.kind, signal.date)
        if _stronger(example, strongest.get(signal.story_hash)):
            strongest[signal.story_hash] = example
        if signal.kind in ENGAGED_KINDS and signal.date >= habit_since:
            engaged[feed_id_of(signal.story_hash)].add(signal.story_hash)
    return strongest, engaged


def _stronger(example, other):
    """Whether an example counts for more than another on the same story: the heavier, then a positive over a
    negative, then the newer."""
    if other is None:
        return True
    return (example.weight, example.sign, example.date or NO_DATE) > (
        other.weight,
        other.sign,
        other.date or NO_DATE,
    )


def _examples(pressed, passive, trained):
    """The profile's examples: each story's press, or else the stronger of its signals and its training, the
    strongest and newest MAX_POSITIVES positive and MAX_NEGATIVES negative, positives first."""
    merged = dict(passive)
    for story_hash, example in trained.items():
        if _stronger(example, merged.get(story_hash)):
            merged[story_hash] = example
    merged.update(pressed)

    examples = []
    for sign, limit in ((1, MAX_POSITIVES), (-1, MAX_NEGATIVES)):
        examples.extend(
            sorted(
                (example for example in merged.values() if example.sign == sign),
                key=lambda example: (example.weight, example.date or NO_DATE, example.story_hash),
                reverse=True,
            )[:limit]
        )
    return examples


def _training_sites(sites):
    """The profile's sites its story level training covers: those trained site by site first, then those its folder
    and global training and AI filters cover, each in feed id order."""
    context = sites.context
    profile_sites = set(sites.feed_ids)
    direct = set(sites.trained)
    covered = set()
    for classifier in chain(context.titles, context.authors, context.tags, context.texts, context.urls):
        scope = getattr(classifier, "scope", "feed") or "feed"
        if scope == "global":
            covered |= profile_sites
        elif scope == "folder":
            covered |= set((context.folder_feed_ids or {}).get(classifier.folder_name, ()))
    if context.user.profile.can_use_ai_classifiers:
        prompts_by_feed = MClassifierPrompt.get_prompts_by_feed(
            context.user.pk,
            sites.feed_ids,
            folder_feed_ids=context.folder_feed_ids,
            include_global=not context.team,
        )
        for feed_id, prompts in prompts_by_feed.items():
            (direct if any(prompt.feed_id for prompt in prompts) else covered).add(feed_id)
    direct &= profile_sites
    covered = (covered & profile_sites) - direct
    return sorted(direct) + sorted(covered)


def _trained_stories(sites, since, until=None):
    """{story hash: Example} of the stories the profile's story level training marks, among the newest on the sites
    it covers (TRAINING_STORIES and the limits beside it), published before until when it is given: a like as a
    positive, a dislike or a Hide as a negative. Training on a whole site marks no story, and AI filters count with
    the verdicts they already have cached.
    """
    if sites.context is None:
        return {}
    training_sites = _training_sites(sites)[: TRAINING_STORIES // TRAINING_MIN_PER_SITE]
    if not training_sites:
        return {}
    per_site = max(TRAINING_MIN_PER_SITE, min(TRAINING_MAX_PER_SITE, TRAINING_STORIES // len(training_sites)))
    newest = _newest_story_hashes(training_sites, since, per_site, until)
    story_hashes = [story_hash for feed_id in training_sites for story_hash in newest.get(feed_id, ())]
    if not story_hashes:
        return {}
    context = sites.context
    fields = [
        "story_hash",
        "story_feed_id",
        "story_title",
        "story_author_name",
        "story_tags",
        "story_permalink",
    ]
    fields.append("story_date")
    if context.texts:
        fields.extend(["story_content_z", "story_latest_content_z"])
    stories = Feed.format_stories(MStory.objects(story_hash__in=story_hashes).only(*fields))
    dates = {story["story_hash"]: story["story_date"] for story in stories}

    trained = {}
    # builder.py: the story's own training, without what the site's training gives every story of it
    # (apps/relevance/training.py).
    for story_hash, training in story_training(context, stories, training_sites).items():
        if training.score > 0:
            trained[story_hash] = Example(
                story_hash, 1, TRAINED_LIKE_WEIGHT, EXAMPLE_TRAINED, dates[story_hash]
            )
        elif training.score < 0:
            trained[story_hash] = Example(
                story_hash, -1, TRAINED_DISLIKE_WEIGHT, EXAMPLE_TRAINED, dates[story_hash]
            )
    return trained


def _newest_story_hashes(feed_ids, since, per_site, until=None, dated=False):
    """{feed id: the story hashes of up to per_site of its newest stories since since, and before until when it is
    given}, newest first, each as (story hash, its score in the index) when dated, from each site's story index,
    REDIS_BATCH sites a round trip."""
    r = relevance_redis()
    newest = {}
    # builder.py: a site's story index is scored by each story's date as apps/rss_feeds/models.py MStory writes it.
    lowest = time.mktime(since.timetuple())
    highest = "(%s" % time.mktime(until.timetuple()) if until else "+inf"
    for batch in chunks(list(feed_ids), REDIS_BATCH):
        pipeline = r.pipeline(transaction=False)
        for feed_id in batch:
            pipeline.zrevrangebyscore(
                "zF:%s" % feed_id, highest, lowest, start=0, num=per_site, withscores=dated
            )
        for feed_id, story_hashes in zip(batch, pipeline.execute()):
            if story_hashes:
                newest[feed_id] = story_hashes
    return newest


def _recent_reading(sites, habit_since, until=None):
    """({feed id: its newest HABIT_STORIES_PER_SITE story hashes since habit_since, and before until when it is
    given}, {feed id: (how many of them its reading is measured on, how many of those its readers read)}). A story
    counts as read when any account whose read state is the profile's reading of the site holds it, a story opened or
    scrolled past alike. Reading is measured only where it teaches the profile: not at all on a site without readers,
    one a team's people get only in personal folders, and for each reader with a moment in sites.taught_since, when
    its read state began to teach after a time read only in personal folders, only on stories published since, which
    it cannot have read while it was personal, and on none while that moment waits for the task to stamp it
    (apps/team/folders.py TAUGHT_WAITING). A site is measured on its stories from the earliest moment any of its
    readers teaches from, so a reader that has taught all along measures every story."""
    dated = _newest_story_hashes(sites.feed_ids, habit_since, HABIT_STORIES_PER_SITE, until, dated=True)
    recent = {feed_id: [story_hash for story_hash, _ in stories] for feed_id, stories in dated.items()}
    taught_since = sites.taught_since or {}
    measured = {}
    asked = []
    for feed_id, stories in dated.items():
        readers = sites.readers.get(feed_id)
        if not readers:
            continue
        since = {user_id: taught_since.get((user_id, feed_id)) for user_id in readers}
        floor = None if None in since.values() else min(since.values())
        measured[feed_id] = [story_hash for story_hash, score in stories if floor is None or score >= floor]
        for user_id in readers:
            own = [
                story_hash
                for story_hash, score in stories
                if since[user_id] is None or score >= since[user_id]
            ]
            if own:
                asked.append((feed_id, user_id, own))
    read_by_any = defaultdict(set)
    r = relevance_redis()
    for batch in chunks(sorted(asked), REDIS_BATCH):
        pipeline = r.pipeline(transaction=False)
        for feed_id, user_id, own in batch:
            pipeline.smismember("RS:%s:%s" % (user_id, feed_id), own)
        for (feed_id, _, own), flags in zip(batch, pipeline.execute()):
            read_by_any[feed_id].update(story_hash for story_hash, is_read in zip(own, flags) if is_read)
    return recent, {
        feed_id: (len(story_hashes), len(read_by_any[feed_id])) for feed_id, story_hashes in measured.items()
    }


def _calibration_sample(sites, recent, examples):
    """Up to CALIBRATION_STORIES of the profile's recent stories (_recent_reading) on its sites indexed for discovery,
    which are the ones with embeddings, leaving out its examples: the same stories for the same inputs, spread over
    the sites as their recent stories are, by the order of a checksum of each story hash."""
    if not recent:
        return []
    indexed = Feed.objects.filter(pk__in=sorted(recent), discover_indexed=True).values_list("pk", flat=True)
    examples = {example.story_hash for example in examples}
    candidates = [
        story_hash
        for feed_id in sorted(indexed)
        for story_hash in recent[feed_id]
        if story_hash not in examples
    ]
    candidates.sort(key=lambda story_hash: (zlib.crc32(story_hash.encode()), story_hash))
    return candidates[:CALIBRATION_STORIES]


def _centroids(members, found, limit):
    """(k x 256 float32 centroids or None, their weights, {story hash: its centroid}) of members, Examples of one
    sign with embeddings in found, by weighted spherical k-means: k is the square root of how many there are, rounded
    up, at most limit, so one or two examples are their own centroids. The heaviest centroid comes first."""
    if not members:
        return None, (), {}
    points = np.array([found[member.story_hash] for member in members], dtype=np.float64)
    weights = np.array([member.weight for member in members], dtype=np.float64)
    count = min(limit, math.ceil(math.sqrt(len(members))))
    centers, labels = weighted_kmeans(points, weights, count)

    clusters = sorted(
        (
            (-float(weights[labels == cluster].sum()), min(np.flatnonzero(labels == cluster)), cluster)
            for cluster in set(labels.tolist())
        )
    )
    order = {cluster: place for place, (_, _, cluster) in enumerate(clusters)}
    centroids = np.array([centers[cluster] for _, _, cluster in clusters], dtype=np.float32)
    # builder.py: the centroids as the scorer will read them back, so the calibration describes what it scores with.
    centroids = unpack_vectors(pack_vectors(centroids))
    return (
        centroids,
        tuple(round(-weight, 4) for weight, _, _ in clusters),
        {member.story_hash: order[int(label)] for member, label in zip(members, labels)},
    )


def weighted_kmeans(points, weights, count):
    """(centers, labels): count clusters of unit vectors (rows of points) with weights, by spherical k-means, started
    by weighted k-means++ from a generator seeded with KMEANS_SEED, so the same points in the same order always give
    the same clusters. With count at least as many as the points, each point is its own center."""
    if count >= len(points):
        return points.copy(), np.arange(len(points))
    rng = np.random.default_rng(KMEANS_SEED)
    chosen = [int(np.argmax(weights))]
    distance = np.clip(1 - points @ points[chosen[0]], 0, None)
    while len(chosen) < count:
        odds = weights * distance**2
        if odds.sum() <= 0:
            break
        chosen.append(int(rng.choice(len(points), p=odds / odds.sum())))
        distance = np.minimum(distance, np.clip(1 - points @ points[chosen[-1]], 0, None))
    centers = points[chosen].copy()
    labels = np.argmax(points @ centers.T, axis=1)
    for _ in range(KMEANS_ROUNDS):
        for cluster in range(len(centers)):
            members = labels == cluster
            if members.any():
                center = (weights[members, None] * points[members]).sum(axis=0)
                centers[cluster] = center / np.linalg.norm(center)
        assigned = np.argmax(points @ centers.T, axis=1)
        if np.array_equal(assigned, labels):
            break
        labels = assigned
    return centers, labels


def _calibrate(positive, negative, sample_vectors):
    """The calibration (MRelevanceProfile.calibration) of these centroids over the sample's embeddings: empty with no
    centroid, only how many stories there were when too few to calibrate with."""
    if positive is None and negative is None:
        return {}
    stories = len(sample_vectors)
    if stories < CALIBRATION_MIN_STORIES:
        return {"stories": stories}
    raw = raw_similarity(positive, negative, np.array(sample_vectors))
    return {
        "mean": round(float(raw.mean()), 4),
        "spread": round(max(float(raw.std()), MIN_SPREAD), 4),
        "stories": stories,
    }


def _affinity(sites, read, engaged):
    """{feed id as a string: affinity} for the profile's sites, without those at 0, at most AFFINITY_SITES, the
    strongest. read is how much of each site's recent stories its readers read (_recent_reading). A site's affinity
    is AFFINITY_CAP times, held between -1 and 1:
    - READ_SHARE_WEIGHT times twice how much more of its recent stories are read than of all the profile's sites
      together, between -1 and 1, for a site whose reading is measured on READ_SHARE_MIN_STORIES recent stories or
      more;
    - ENGAGED_WEIGHT times how close its stories read long, saved or shared come to many (ENGAGED_SCALE);
    - SITE_TRAINING_NUDGE for a site trained as liked, less it for one trained as disliked."""
    measured = {
        feed_id: (stories, read_count)
        for feed_id, (stories, read_count) in read.items()
        if stories >= READ_SHARE_MIN_STORIES
    }
    published = sum(stories for stories, _ in measured.values())
    baseline = sum(read_count for _, read_count in measured.values()) / published if published else 0
    site_training = {}
    if sites.context:
        site_training = {
            classifier.feed_id: classifier.score
            for classifier in sites.context.feeds
            if classifier.feed_id and not classifier.social_user_id
        }

    affinity = {}
    for feed_id in sites.feed_ids:
        read_part = 0.0
        if feed_id in measured:
            stories, read_count = measured[feed_id]
            read_part = max(-1.0, min(1.0, 2 * (read_count / stories - baseline)))
        engaged_part = 1 - math.exp(-len(engaged.get(feed_id, ())) / ENGAGED_SCALE)
        training = site_training.get(feed_id, 0)
        nudge = SITE_TRAINING_NUDGE if training > 0 else -SITE_TRAINING_NUDGE if training < 0 else 0.0
        raw = READ_SHARE_WEIGHT * read_part + ENGAGED_WEIGHT * engaged_part + nudge
        value = round(AFFINITY_CAP * max(-1.0, min(1.0, raw)), 3)
        if value:
            affinity[feed_id] = value
    strongest = sorted(affinity.items(), key=lambda site: (-abs(site[1]), site[0]))[:AFFINITY_SITES]
    return {str(feed_id): value for feed_id, value in sorted(strongest)}


def _fingerprint(examples, positive, positive_weights, negative, negative_weights, calibration, affinity):
    """A digest of everything a rebuild writes, the same for the same inputs."""
    learned = {
        "examples": [
            [
                example.story_hash,
                example.sign,
                example.weight,
                example.kind,
                example.date.isoformat() if example.date else None,
                example.has_vector,
                example.centroid,
            ]
            for example in examples
        ],
        "positive": hashlib.sha1(pack_vectors(positive) or b"").hexdigest(),
        "positive_weights": list(positive_weights),
        "negative": hashlib.sha1(pack_vectors(negative) or b"").hexdigest(),
        "negative_weights": list(negative_weights),
        "calibration": calibration,
        "affinity": affinity,
    }
    return hashlib.sha1(json.dumps(learned, sort_keys=True).encode()).hexdigest()
