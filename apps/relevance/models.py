"""Where relevance keeps what it learns, each document in a collection of its own.

Everything is kept per profile, (account, scope): a person's own account with scope "personal" for their own sites,
and a team owner's account with the team's own scope, "team:<team id>", for the team's sites
(apps/relevance/access.py relevance_profile_for). The scope keeps a team's taste apart from its owner's own, as a team
site's training is kept apart from the owner's global training, and each team's apart from any other team the same
account owns before or after it. Clients name a team's scope "team", meaning the person's current team, and never see
its id (public_scope).

MRelevanceProfile: one per profile, made by its first press or its first use. What relevance learns for the profile is
kept on it, rebuilt by apps/relevance/builder.py and read for scoring through apps/relevance/learned.py.
MRelevanceFeedback: the More like this (1) or Less like this (-1) on a story under a profile, one per story, with who
pressed it and enough of the story to list it and change it after the story itself expires. Clearing a press removes
it, and a later press on the same story replaces it, whoever on the team makes it.
MRelevanceSignal: what one person did with one story under a profile (opened it, read it, saved it, shared it) and for
how long, kept for 180 days. A contribution its person removes stays, marked excluded, so it is not recorded again.

The accounts that use relevance (RLVa) are kept in Redis, so asking whether a story list's accounts have anything
to show costs one Redis command and, for an account that never pressed anything, no query. So are the reads waiting
to become signals: a list per profile (RLVe), the list a drain is working through (RLVd), the drain's lease (RLVl),
the set of profiles with reads, saves or shares waiting (RLVw), and the set of profiles being collected (RLVc), all
made and drained by apps/relevance/signals.py. So are the profiles waiting for a rebuild (RLVr), those whose rebuild
is being queued (RLVq), and the lease one rebuild of a profile holds (RLVb), apps/relevance/refresh.py and
apps/relevance/builder.py. So are each profile's
scores of a site's stories (RLV), the set of sites it has scores for (RLVk) and the generations each forgetting of
those scores replaces (RLVv), apps/relevance/scorer.py. So are the order of each list a person opened in relevance
order (RLVs), what it holds (RLVi), and the set of a person's snapshots (RLVn), apps/relevance/order.py, each living
an hour from its last use, the lease of a list's background ranking (RLVg) and the mark of a person's first opening
in a day (RLVo). So is what a profile's presses on stories since gone kept of them when cleared, for an hour (RLVu),
apps/relevance/feedback.py. So is the record of what each of a profile's presses made in a relevance list moved, and
nudged in its kept scores, for an hour from its last press (RLVm), apps/relevance/moves.py. So are the sites whose
training changed since a profile's scores were last computed again for it (RLVp), the sites a rescoring of it has
claimed (RLVj), the profiles waiting for that (RLVx) and those whose rescoring is being queued (RLVy),
apps/relevance/rescoring.py. And, named by each profile's document so they go with it when a hand over moves it, the
sites its lists in relevance order were opened with lately (RLVh), what AI matching answered about their stories for
its interests (RLVt) and how many stories it asked about in a day (RLVz), apps/relevance/verdicts.py and
apps/relevance/matching.py. A profile's interests are kept on it (MRelevanceInterest, apps/relevance/interests.py), and,
named by the account whose edits they were, how many typed interests were rewritten for it in a UTC day (RLVrw)."""

import datetime
import re
import time

import mongoengine as mongo
import redis
from django.conf import settings
from mongoengine.queryset.visitor import Q

SCOPE_PERSONAL = "personal"
SCOPE_TEAM = "team"
# models.py: the scopes a client names, its own or its current team's.
SCOPES = (SCOPE_PERSONAL, SCOPE_TEAM)
# models.py: the scopes a profile is stored under, its person's own or one team's (team_scope).
STORED_SCOPE_PATTERN = r"^(?:personal|team:\d+)$"

PRESS_MORE = 1
PRESS_LESS = -1

SIGNAL_OPEN = "open"
SIGNAL_READ = "read"
SIGNAL_SAVE = "save"
SIGNAL_SHARE = "share"
SIGNAL_KINDS = (SIGNAL_OPEN, SIGNAL_READ, SIGNAL_SAVE, SIGNAL_SHARE)
SIGNAL_DAYS = 180

# models.py: the sorted set of accounts that use relevance, each scored with the Unix time it last did. A score
# rather than plain membership, so accounts that stop using relevance can be dropped by how long ago that was.
RELEVANCE_ACCOUNTS_KEY = "RLVa"
# models.py: the set of profiles, "<account id>:<scope>", with something noted since their last collection began:
# reads waiting to become signals, or a save or share added or removed.
WAITING_PROFILES_KEY = "RLVw"
# models.py: the set of profiles whose collection has begun and not yet finished. A collection moves its profile here
# from WAITING_PROFILES_KEY as it starts, so whatever is noted meanwhile lands in the waiting set again, and takes it
# out only once its work is done, so a collection that never finishes leaves its profile for the next hourly run.
COLLECTING_PROFILES_KEY = "RLVc"
# models.py: the sorted set of profiles, "<account id>:<scope>", that asked for a rebuild, each scored with the Unix
# time it is due (apps/relevance/refresh.py request_refresh).
REFRESH_REQUESTS_KEY = "RLVr"
# models.py: the sorted set of rebuild requests a run of the minute's task has taken from REFRESH_REQUESTS_KEY and is
# queuing, each scored with the Unix time it was taken, so a request leaves for good only once its rebuild is queued
# (apps/relevance/refresh.py queue_due_refreshes).
QUEUING_REFRESHES_KEY = "RLVq"
# models.py: the sorted set of profiles, "<account id>:<scope>", whose training changed and whose kept scores of the
# sites it covers wait to be computed again, each scored with the Unix time it is due (apps/relevance/rescoring.py
# ask_rescore), and the sorted set of those a run of the minute's task has taken and is queuing, as
# REFRESH_REQUESTS_KEY and QUEUING_REFRESHES_KEY are for rebuilds.
RESCORE_REQUESTS_KEY = "RLVx"
QUEUING_RESCORES_KEY = "RLVy"
# models.py: every sorted set of profiles waiting for, or having queued, a rebuild or a rescoring.
REQUEST_KEYS = (REFRESH_REQUESTS_KEY, QUEUING_REFRESHES_KEY, RESCORE_REQUESTS_KEY, QUEUING_RESCORES_KEY)
# models.py: how many days an account's count of a UTC day's rewrites of typed interests (rewrites_key) is kept from
# its last count, as long as AI matching keeps its count of a day's stories asked (apps/relevance/matching.py
# ASKED_SECONDS).
REWRITES_KEPT_DAYS = 2

# models.py: the kinds of example a profile learns from (MRelevanceExample.kind): a press, a signal's kind, or a story
# its training marks.
EXAMPLE_MORE = "more"
EXAMPLE_LESS = "less"
EXAMPLE_TRAINED = "trained"
EXAMPLE_KINDS = (EXAMPLE_MORE, EXAMPLE_LESS, EXAMPLE_TRAINED) + SIGNAL_KINDS

# models.py: where a profile's rebuilds stand (MRelevanceProfile.state). A profile never built has none.
STATE_BUILDING = "building"
STATE_BUILT = "built"
STATE_FAILED = "failed"

# models.py: where an interest came from (MRelevanceInterest.source): learned from the profile's presses, or added by
# someone in their own words.
INTEREST_LEARNED = "learned"
INTEREST_ADDED = "added"


class MRelevanceExample(mongo.EmbeddedDocument):
    """One story a profile learned from (apps/relevance/builder.py): the strongest thing its people did with it, or
    the story's training when nobody did more."""

    story_hash = mongo.StringField(required=True)
    # models.py: 1 for a story like the ones wanted, -1 for one like the ones not wanted.
    sign = mongo.IntField(required=True, choices=(1, -1))
    # models.py: how much the example counts, from 0.15 for an open to 1.0 for a press.
    weight = mongo.FloatField(required=True)
    kind = mongo.StringField(required=True, choices=EXAMPLE_KINDS)
    # models.py: when it was pressed or done, or for a trained story when the story was published.
    date = mongo.DateTimeField()
    # models.py: whether the story has an embedding. One without counts for its site and for no centroid.
    has_vector = mongo.BooleanField(default=False)
    # models.py: the place in positive_centroids (sign 1) or negative_centroids (sign -1) of the centroid the story
    # belongs to, or None without a vector.
    centroid = mongo.IntField()

    meta = {"strict": False}


class MRelevanceInterest(mongo.EmbeddedDocument):
    """One interest of a profile (apps/relevance/interests.py): what stories about it are, which way it ranks them and
    how strongly, learned from the profile's presses or added by someone in their own words, and asked of stories by
    AI matching (apps/relevance/matching.py)."""

    # models.py: short and random, the interest's name in reasons ("I:<id>") and in edits, kept through every edit.
    interest_id = mongo.StringField(required=True)
    # models.py: the name of what matching asked of stories about description. A new description gets a new token, so
    # what was asked about the old one is never read again.
    token = mongo.StringField(required=True)
    label = mongo.StringField()
    # models.py: a neutral description of what stories it matches are about, the question matching asks.
    description = mongo.StringField()
    # models.py: 1 to rank stories it matches up, -1 to rank them down.
    direction = mongo.IntField(choices=(1, -1))
    # models.py: 1 to 3, how much a match counts.
    strength = mongo.IntField(min_value=1, max_value=3)
    source = mongo.StringField(choices=(INTEREST_LEARNED, INTEREST_ADDED))
    # models.py: someone changed it or added it, so learning again never changes, removes or brings it back, and a
    # match counts twice.
    set_by_hand = mongo.BooleanField(default=False)
    paused = mongo.BooleanField(default=False)
    # models.py: removed by someone, kept so it can be restored and so learning never brings it back.
    removed = mongo.BooleanField(default=False)
    # models.py: the stories whose presses a learned interest was learned from. It counts while one of them still
    # carries a press its way.
    evidence = mongo.ListField(mongo.StringField())
    # models.py: who added it by hand, and who changed it last, by user id.
    added_by = mongo.IntField()
    edited_by = mongo.IntField()
    created_date = mongo.DateTimeField()
    updated_date = mongo.DateTimeField()

    meta = {"strict": False}


class MRelevanceProfile(mongo.Document):
    account_id = mongo.IntField(required=True)
    scope = mongo.StringField(required=True, regex=STORED_SCOPE_PATTERN)
    created_date = mongo.DateTimeField()
    # models.py: what the last rebuild that changed anything learned (apps/relevance/builder.py), written together in
    # one update. The stories learned from, at most 200 positive and 100 negative.
    examples = mongo.ListField(mongo.EmbeddedDocumentField(MRelevanceExample))
    # models.py: up to 8 centroids of the positive examples' story embeddings, each 256 float32 little endian, packed
    # one after another (apps/relevance/learned.py pack_vectors), and each one's weight, the sum of its examples'.
    positive_centroids = mongo.BinaryField()
    positive_weights = mongo.ListField(mongo.FloatField())
    # models.py: up to 4 centroids of the negative examples, packed the same way, and their weights.
    negative_centroids = mongo.BinaryField()
    negative_weights = mongo.ListField(mongo.FloatField())
    # models.py: the mean and spread of the raw similarity (apps/relevance/learned.py raw_similarity) over a sample of
    # the profile's recent stories, and how many stories were in it: {"mean", "spread", "stories"}, or only
    # {"stories"} when too few had an embedding to calibrate, or empty with no centroid to calibrate.
    calibration = mongo.DictField()
    # models.py: {feed id as a string: how far the profile's habits on the site lift or lower its stories}, between
    # -0.5 and 0.5, sites at 0 left out.
    affinity = mongo.DictField()
    # models.py: goes up by one with every rebuild that changed what is learned. None before the first.
    revision = mongo.IntField()
    # models.py: a digest of what the last rebuild learned, which the same inputs always reproduce, so a rebuild that
    # learns the same writes nothing and keeps the revision.
    fingerprint = mongo.StringField()
    # models.py: building, built or failed (STATE_*), since state_date. None before the first rebuild. A building
    # state older than a rebuild's lease is read as failed (apps/relevance/builder.py rebuild_state).
    state = mongo.StringField(choices=(STATE_BUILDING, STATE_BUILT, STATE_FAILED))
    state_date = mongo.DateTimeField()
    # models.py: why the last rebuild failed, while state is failed.
    failure = mongo.StringField()
    # models.py: the token of the rebuild that began last, written with its building state. Each later write of that
    # rebuild applies only while this is still its token, so a rebuild another has replaced changes nothing. None
    # before the first rebuild. A reset writes a new one as it replaces the profile (apps/relevance/reset.py), so a
    # rebuild under way then changes nothing either.
    attempt = mongo.StringField()
    # models.py: when a rebuild last finished, whether or not it changed anything.
    built_date = mongo.DateTimeField()
    # models.py: when the profile was last used: a press, a contribution, or a list opened in relevance order
    # (apps/relevance/refresh.py mark_profile_used). The nightly rebuild takes the profiles used in the last 30 days.
    used_date = mongo.DateTimeField()
    # models.py: when someone last reset the profile (apps/relevance/reset.py), which made it again from nothing. It
    # learns only from what is done after: its collections mirror only saves and shares made after it and remove any
    # signal dated before it (apps/relevance/signals.py), and its rebuilds learn only from presses, signals and
    # reading dated from it on (apps/relevance/builder.py measured_since). None for a profile never reset. Optional,
    # like every field here.
    reset_date = mongo.DateTimeField()
    # models.py: the profile's interests (apps/relevance/interests.py), written whole, each write raising
    # interests_revision by one and applying only while the revision is the one its writer read, so no two writes
    # lose each other. A reset replaces them with none.
    interests = mongo.ListField(mongo.EmbeddedDocumentField(MRelevanceInterest))
    interests_revision = mongo.IntField()
    # models.py: how many presses were made on the profile since its interests were last learned, raised by each
    # press's own write of the profile (apps/relevance/feedback.py), and when they were last learned.
    interests_presses = mongo.IntField()
    interests_learned_date = mongo.DateTimeField()
    # models.py: until when one learning of the interests holds the profile, so two never run at once.
    interests_lease = mongo.DateTimeField()

    meta = {
        "collection": "relevance_profile",
        "indexes": [
            {"fields": ["account_id", "scope"], "unique": True, "name": "account_scope"},
            # models.py: the profiles used lately, a page at a time (apps/relevance/refresh.py profiles_used_since).
            {"fields": ["used_date", "id"], "name": "used_date"},
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        return "%s:%s" % (self.account_id, self.scope)


class MRelevanceFeedback(mongo.Document):
    account_id = mongo.IntField(required=True)
    scope = mongo.StringField(required=True, regex=STORED_SCOPE_PATTERN)
    story_hash = mongo.StringField(required=True)
    # models.py: the site of story_hash, which says whose taste it teaches and who on a team may list it.
    story_feed_id = mongo.IntField(required=True)
    value = mongo.IntField(required=True, choices=(PRESS_MORE, PRESS_LESS))
    # models.py: who pressed, the account itself or, on a team's sites, any teammate.
    user_id = mongo.IntField(required=True)
    story_title = mongo.StringField()
    story_permalink = mongo.StringField()
    story_author = mongo.StringField()
    story_date = mongo.DateTimeField()
    created_date = mongo.DateTimeField()
    updated_date = mongo.DateTimeField()

    meta = {
        "collection": "relevance_feedback",
        "indexes": [
            # models.py: one press per profile and story, found by story for a page of story payloads.
            {"fields": ["account_id", "story_hash", "scope"], "unique": True, "name": "account_story"},
            {"fields": ["account_id", "scope", "-updated_date", "-id"], "name": "account_history"},
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        return "%s:%s %s %+d by %s" % (self.account_id, self.scope, self.story_hash, self.value, self.user_id)


class MRelevanceSignal(mongo.Document):
    account_id = mongo.IntField(required=True)
    scope = mongo.StringField(required=True, regex=STORED_SCOPE_PATTERN)
    user_id = mongo.IntField(required=True)
    story_hash = mongo.StringField(required=True)
    kind = mongo.StringField(required=True, choices=SIGNAL_KINDS)
    seconds = mongo.IntField()
    date = mongo.DateTimeField(required=True)
    excluded = mongo.BooleanField(default=False)
    # models.py: enough of the story to list the contribution once the story itself has expired.
    story_title = mongo.StringField()
    story_permalink = mongo.StringField()
    story_date = mongo.DateTimeField()

    meta = {
        "collection": "relevance_signal",
        "indexes": [
            {
                "fields": ["account_id", "scope", "user_id", "story_hash", "kind"],
                "unique": True,
                "name": "account_signal",
            },
            # models.py: a person's own contributions, wherever they are kept.
            {"fields": ["user_id", "-date"], "name": "user_date"},
            # models.py: a person's own contributions under one profile, newest first (apps/relevance/contributions.py).
            {"fields": ["account_id", "scope", "user_id", "-date", "-id"], "name": "account_user_date"},
            {"fields": ["date"], "expireAfterSeconds": SIGNAL_DAYS * 24 * 60 * 60, "name": "expiry"},
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        return "%s:%s %s %s by %s" % (self.account_id, self.scope, self.story_hash, self.kind, self.user_id)


def team_scope(team_id):
    """The scope a team's profile is stored under, on its owner's account."""
    return "%s:%s" % (SCOPE_TEAM, team_id)


def is_team_scope(scope):
    """Whether a stored scope is a team's (team_scope) rather than a person's own."""
    return scope.startswith(SCOPE_TEAM + ":")


def team_id_of_scope(scope):
    """The team a stored team scope belongs to, or None for a person's own."""
    return int(scope.split(":", 1)[1]) if is_team_scope(scope) else None


def is_stored_scope(scope):
    return bool(re.match(STORED_SCOPE_PATTERN, scope))


def public_scope(scope):
    """How a client names a stored scope: "personal", or "team" for any team's."""
    return SCOPE_TEAM if is_team_scope(scope) else scope


def relevance_redis():
    """The Redis relevance keeps its accounts, waiting reads and leases in."""
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def add_relevance_account(account_id):
    """Count an account among those that use relevance, as of now."""
    relevance_redis().zadd(RELEVANCE_ACCOUNTS_KEY, {account_id: time.time()})


def relevance_accounts_among(account_ids):
    """The ones among these account ids that use relevance, as a set, in one Redis command."""
    return set(relevance_account_uses(account_ids))


def relevance_account_uses(account_ids):
    """{account id: the Unix time it last used relevance} of the ones among these account ids that use it, in one
    Redis command."""
    account_ids = sorted(set(account_ids))
    if not account_ids:
        return {}
    scores = relevance_redis().zmscore(RELEVANCE_ACCOUNTS_KEY, account_ids)
    return {account_id: score for account_id, score in zip(account_ids, scores) if score is not None}


def relevance_account_count():
    """How many accounts use relevance, in one ZCARD, which Redis answers from the count the sorted set keeps, so it
    costs the same however many there are."""
    return relevance_redis().zcard(RELEVANCE_ACCOUNTS_KEY)


def recent_relevance_accounts(start, count):
    """[(account id, the Unix time it last used relevance)] of up to count accounts that use relevance, from place
    start in the order of their last use, the most recent first, in one ZREVRANGE."""
    return [
        (int(account_id), last_used)
        for account_id, last_used in relevance_redis().zrevrange(
            RELEVANCE_ACCOUNTS_KEY, start, start + count - 1, withscores=True
        )
    ]


def profile_member(account_id, scope):
    """How a profile is named in the set of profiles with reads waiting."""
    return "%s:%s" % (account_id, scope)


def waiting_reads_key(account_id, scope):
    """The list of a profile's reads waiting to become signals."""
    return "RLVe:%s:%s" % (account_id, scope)


def draining_reads_key(account_id, scope):
    """The list of a profile's reads a drain took from waiting_reads_key and is turning into signals."""
    return "RLVd:%s:%s" % (account_id, scope)


def drain_lease_key(account_id, scope):
    """The lease one drain of a profile holds while it works, so no two drain it at once."""
    return "RLVl:%s:%s" % (account_id, scope)


def refresh_lease_key(account_id, scope):
    """The lease one rebuild of a profile holds while it works, so no two rebuild it at once
    (apps/relevance/builder.py refresh_profile)."""
    return "RLVb:%s:%s" % (account_id, scope)


def scores_key(account_id, scope, feed_id):
    """The hash of a profile's scores of one site's stories, by story hash (apps/relevance/scorer.py)."""
    return "RLV:%s:%s:%s" % (account_id, scope, feed_id)


def scored_sites_key(account_id, scope):
    """The set of the sites a profile has scores kept for (scores_key), so they can be found and forgotten without
    searching the keyspace."""
    return "RLVk:%s:%s" % (account_id, scope)


def score_generations_key(account_id, scope):
    """The hash of a profile's score generations (apps/relevance/scorer.py): for each site by feed id, and for every
    site at once, a token each forgetting of those scores replaces, so a scoring that read the token before the
    forgetting keeps nothing of what it computed."""
    return "RLVv:%s:%s" % (account_id, scope)


def cleared_presses_key(account_id, scope):
    """The hash of what a profile's presses kept of their stories when they were cleared after the story itself was
    gone, by story hash, so pressing the story again in the hour after, an undo, restores the press from it
    (apps/relevance/feedback.py record_press)."""
    return "RLVu:%s:%s" % (account_id, scope)


def press_moves_key(account_id, scope):
    """The hash of what a profile's presses made in a relevance list moved, by the pressed story's hash: the stories
    each one nudged in the profile's kept scores and by how much, where it moved them in its presser's snapshot, and
    what the press before it on the story had made, for its Undo (apps/relevance/moves.py)."""
    return "RLVm:%s:%s" % (account_id, scope)


def rescore_sites_key(account_id, scope):
    """The set of a profile's sites whose training changed since its kept scores of them were last computed again,
    by feed id, or "*" for every site it ranks (apps/relevance/rescoring.py)."""
    return "RLVp:%s:%s" % (account_id, scope)


def rescore_claim_key(account_id, scope):
    """The hash of the sites one rescoring of a profile has claimed from its waiting sites (rescore_sites_key), with the
    run that claimed them and when, until that run is done or another takes over an abandoned claim
    (apps/relevance/rescoring.py)."""
    return "RLVj:%s:%s" % (account_id, scope)


def hot_sites_key(profile_id):
    """The sorted set of the sites lists in relevance order ranked by a profile were opened with, each scored with
    when it last was, kept for apps/relevance/verdicts.py HOT_SITES_KEPT_DAYS: the sites AI matching asks about, and so
    every site it holds answers for (verdicts_key). Named by the profile's document, which a hand over moves whole to
    the team's new owner (apps/relevance/handover.py), so it goes with the profile."""
    return "RLVh:%s" % profile_id


def verdicts_key(profile_id, feed_id):
    """The hash of what AI matching answered for a profile's interests about one site's stories (apps/relevance/
    verdicts.py): field "<interest token>:<story hash>", "1" for a match, "0" for a miss, or a claim while a request
    asks it. Named by the profile's document, as hot_sites_key is."""
    return "RLVt:%s:%s" % (profile_id, feed_id)


def stories_asked_key(profile_id, day):
    """How many stories AI matching asked about for a profile on one UTC day ("YYYYMMDD"), held to
    apps/relevance/matching.py STORIES_ASKED_PER_DAY."""
    return "RLVz:%s:%s" % (profile_id, day)


def rewrites_key(account_id, day):
    """How many of the interests an account typed, on its own profile and a team's, were rewritten on one UTC day
    ("YYYYMMDD"), held to apps/relevance/interests.py REWRITES_PER_DAY and kept REWRITES_KEPT_DAYS from its last
    count."""
    return "RLVrw:%s:%s" % (account_id, day)


def rewrite_count_keys(account_id):
    """Every key that can still hold one of the account's counts of rewrites (rewrites_key): today's and those of the
    REWRITES_KEPT_DAYS days before it, each kept that long from its day's last count."""
    today = datetime.datetime.utcnow().date()
    return [
        rewrites_key(account_id, (today - datetime.timedelta(days=days)).strftime("%Y%m%d"))
        for days in range(REWRITES_KEPT_DAYS + 1)
    ]


def interest_keys(r, profile_ids):
    """Every key holding what AI matching keeps for these profile documents: their hot sites, what was answered for
    each of those sites, and the stories asked today and yesterday, read with one command a profile."""
    keys = []
    today = datetime.datetime.utcnow().date()
    for profile_id in profile_ids:
        keys.append(hot_sites_key(profile_id))
        keys.extend(
            verdicts_key(profile_id, feed_id)
            for feed_id in sorted(r.zrange(hot_sites_key(profile_id), 0, -1))
        )
        keys.extend(
            stories_asked_key(profile_id, (today - datetime.timedelta(days=days)).strftime("%Y%m%d"))
            for days in (0, 1)
        )
    return keys


def snapshot_key(user_id, snapshot):
    """The sorted set holding the order of one opening of a list in relevance order, each story scored with its rank
    (apps/relevance/order.py)."""
    return "RLVs:%s:%s" % (user_id, snapshot)


def snapshot_info_key(user_id, snapshot):
    """The hash of what one snapshot's list holds: the list it was made for, its counts and what is left to rank."""
    return "RLVi:%s:%s" % (user_id, snapshot)


def date_copy_key(user_id, snapshot, feed_id):
    """One site's stories cut to a list's dates for one opening of it in relevance order: a copy of the site's
    stories, or of an unread cache others read too, which a date filter cuts (apps/reader/models.py
    UserSubscription.story_hashes). The opening alone reads it, and deletes it in the step that reads it
    (apps/relevance/order.py list_candidates), so it outlives its request only when the request dies first, and then
    only for the lifetime story_hashes gives it."""
    return "RLVf:%s:%s:%s" % (user_id, snapshot, feed_id)


def snapshots_key(user_id):
    """The sorted set of a person's snapshots, each scored with when it was opened, so they can be found and forgotten
    without searching the keyspace. It holds only snapshots that live, at most apps/relevance/order.py SNAPSHOTS_KEPT
    (KEEP_SNAPSHOTS_SCRIPT)."""
    return "RLVn:%s" % user_id


def ranking_lease_key(user_id, list_signature):
    """The lease one background ranking of a person's list holds (apps/relevance/order.py), so two openings of the
    list queue one ranking. It holds the newest snapshot of the list, which hears when the ranking is done."""
    return "RLVg:%s:%s" % (user_id, list_signature)


def opened_key(user_id):
    """Set by a person's first list opened in relevance order in a day, which queues what relevance needs on their
    sites (apps/relevance/fetched.py start_relevance)."""
    return "RLVo:%s" % user_id


def scored_sites_keys(r, account_id, scope):
    """Every key holding a profile's scores, and the set that lists them, read with one command."""
    return [scored_sites_key(account_id, scope)] + [
        scores_key(account_id, scope, feed_id)
        for feed_id in sorted(r.smembers(scored_sites_key(account_id, scope)))
    ]


def delete_team_reading(team_id, user_id):
    """Remove what a person taught a team by reading, saving and sharing on its sites, their signals in the team's
    scope on whichever account keeps it, once their seat ends (apps/team/models.py TeamMember.mark_removed). Their
    presses stay with the team, like their training on its sites, and their reads still waiting in the team's list are
    dropped by its next drain (apps/relevance/signals.py). A collection of the team's profile that chose its people
    before the seat ended may write theirs after this runs, so every collection also removes the signals of anyone
    without a seat on the team before it lets the profile go. When any signal went, each profile kept in the team's
    scope asks for a rebuild (apps/relevance/refresh.py request_refresh), so it stops learning from them; a person who
    taught the team nothing this way costs nothing more. Returns how many signals were removed."""
    # models.py: apps/relevance/refresh.py imports this module.
    from apps.relevance.refresh import request_refresh

    scope = team_scope(team_id)
    removed = MRelevanceSignal.objects(scope=scope, user_id=user_id).delete()
    if removed:
        for account_id in sorted(MRelevanceProfile.objects(scope=scope).distinct("account_id")):
            request_refresh((account_id, scope))
    return removed


def delete_account_relevance(user_id):
    """Remove what relevance keeps for an account being deleted (apps/profile/models.py Profile.delete_user): its
    profiles and the presses and signals kept on it, its own and, for a team owner, the team's; the signals it gave on
    a team owner's account; its reads waiting to become signals in each of its profiles' lists, and those profiles'
    places among the profiles waiting, being collected, waiting for a rebuild or a rescoring and having one queued,
    their leases, their score generations (score_generations_key), what their cleared presses kept
    (cleared_presses_key), what their presses moved (press_moves_key), the sites waiting to be scored again and those
    a rescoring claimed (rescore_sites_key, rescore_claim_key) and their kept scores
    (scores_key), found through the set of sites each profile has scores for, one command a profile; the snapshots of
    the lists it opened in relevance order (snapshot_key, snapshot_info_key), found through its set of them, the
    leases of their background rankings and the mark of its day's first opening; what AI matching keeps for its
    profiles' documents, their hot sites, what was answered about those sites' stories and the stories asked lately
    (interest_keys); its counts of rewrites of the interests it typed (rewrite_count_keys); and its place among the
    accounts that use relevance. The
    presses it made on a team's sites stay with the team, like its training on them, with its user id, and its reads
    waiting in a team owner's list are dropped by that list's next drain, which keeps only teammates' reads. Returns
    (presses, signals) removed.
    """
    r = relevance_redis()
    # models.py: every scope kept on the account, its own and each team's it kept, from its documents and from the
    # profiles waiting or being collected, which a list that was never drained has.
    waiting = [
        member
        for key in (WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY)
        for member in r.sscan_iter(key, match=profile_member(user_id, "*"))
    ]
    scopes = {SCOPE_PERSONAL} | {member.split(":", 1)[1] for member in waiting}
    scopes.update(
        member.split(":", 1)[1]
        for key in REQUEST_KEYS
        for member, _ in r.zscan_iter(key, match=profile_member(user_id, "*"))
    )
    for document in (MRelevanceProfile, MRelevanceFeedback, MRelevanceSignal):
        scopes.update(document.objects(account_id=user_id).distinct("scope"))
    # models.py: what AI matching keeps for the account's profiles is named by their documents, read before they go.
    matching = interest_keys(
        r,
        sorted(str(profile_id) for profile_id in MRelevanceProfile.objects(account_id=user_id).scalar("id")),
    )

    MRelevanceProfile.objects(account_id=user_id).delete()
    presses = MRelevanceFeedback.objects(account_id=user_id).delete()
    signals = MRelevanceSignal.objects(Q(account_id=user_id) | Q(user_id=user_id)).delete()
    snapshots = sorted(r.zrange(snapshots_key(user_id), 0, -1))
    pipeline = r.pipeline(transaction=False)
    for snapshot in snapshots:
        pipeline.hget(snapshot_info_key(user_id, snapshot), "list")
    lists = sorted({signature for signature in pipeline.execute() if signature}) if snapshots else []
    r.delete(
        *[
            key(user_id, scope)
            for scope in sorted(scopes)
            for key in (
                waiting_reads_key,
                draining_reads_key,
                drain_lease_key,
                refresh_lease_key,
                score_generations_key,
                cleared_presses_key,
                press_moves_key,
                rescore_sites_key,
                rescore_claim_key,
            )
        ],
        *[key for scope in sorted(scopes) for key in scored_sites_keys(r, user_id, scope)],
        snapshots_key(user_id),
        *[key(user_id, snapshot) for snapshot in snapshots for key in (snapshot_key, snapshot_info_key)],
        *[ranking_lease_key(user_id, signature) for signature in lists],
        opened_key(user_id),
        *matching,
        *rewrite_count_keys(user_id),
    )
    members = [profile_member(user_id, scope) for scope in sorted(scopes)]
    for key in (WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY):
        r.srem(key, *members)
    for key in REQUEST_KEYS:
        r.zrem(key, *members)
    r.zrem(RELEVANCE_ACCOUNTS_KEY, user_id)
    return presses, signals
