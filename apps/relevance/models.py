"""Where relevance keeps what it learns, each document in a collection of its own.

Everything is kept per profile, (account, scope): a person's own account with scope "personal" for their own sites,
and a team owner's account with the team's own scope, "team:<team id>", for the team's sites
(apps/relevance/access.py relevance_profile_for). The scope keeps a team's taste apart from its owner's own, as a team
site's training is kept apart from the owner's global training, and each team's apart from any other team the same
account owns before or after it. Clients name a team's scope "team", meaning the person's current team, and never see
its id (public_scope).

MRelevanceProfile: one per profile, made by its first press. What relevance learns for the profile is kept on it.
MRelevanceFeedback: the More like this (1) or Less like this (-1) on a story under a profile, one per story, with who
pressed it and enough of the story to list it and change it after the story itself expires. Clearing a press removes
it, and a later press on the same story replaces it, whoever on the team makes it.
MRelevanceSignal: what one person did with one story under a profile (opened it, read it, saved it, shared it) and for
how long, kept for 180 days. A contribution its person removes stays, marked excluded, so it is not recorded again.

The accounts that use relevance (RLVa) are kept in Redis, so asking whether a story list's accounts have anything
to show costs one Redis command and, for an account that never pressed anything, no query. So are the reads waiting
to become signals: a list per profile (RLVe), the list a drain is working through (RLVd), the drain's lease (RLVl),
the set of profiles with reads, saves or shares waiting (RLVw), and the set of profiles being collected (RLVc), all
made and drained by apps/relevance/signals.py."""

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


class MRelevanceProfile(mongo.Document):
    account_id = mongo.IntField(required=True)
    scope = mongo.StringField(required=True, regex=STORED_SCOPE_PATTERN)
    created_date = mongo.DateTimeField()

    meta = {
        "collection": "relevance_profile",
        "indexes": [{"fields": ["account_id", "scope"], "unique": True, "name": "account_scope"}],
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
    account_ids = sorted(set(account_ids))
    if not account_ids:
        return set()
    scores = relevance_redis().zmscore(RELEVANCE_ACCOUNTS_KEY, account_ids)
    return {account_id for account_id, score in zip(account_ids, scores) if score is not None}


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


def delete_team_reading(team_id, user_id):
    """Remove what a person taught a team by reading, saving and sharing on its sites, their signals in the team's
    scope on whichever account keeps it, once their seat ends (apps/team/models.py TeamMember.mark_removed). Their
    presses stay with the team, like their training on its sites, and their reads still waiting in the team's list are
    dropped by its next drain (apps/relevance/signals.py). A collection of the team's profile that chose its people
    before the seat ended may write theirs after this runs, so every collection also removes the signals of anyone
    without a seat on the team before it lets the profile go. Returns how many signals were removed."""
    return MRelevanceSignal.objects(scope=team_scope(team_id), user_id=user_id).delete()


def delete_account_relevance(user_id):
    """Remove what relevance keeps for an account being deleted (apps/profile/models.py Profile.delete_user): its
    profiles and the presses and signals kept on it, its own and, for a team owner, the team's; the signals it gave on
    a team owner's account; its reads waiting to become signals in each of its profiles' lists, and those profiles'
    places among the profiles waiting and being collected; and its place among the accounts that use relevance. The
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
    for document in (MRelevanceProfile, MRelevanceFeedback, MRelevanceSignal):
        scopes.update(document.objects(account_id=user_id).distinct("scope"))

    MRelevanceProfile.objects(account_id=user_id).delete()
    presses = MRelevanceFeedback.objects(account_id=user_id).delete()
    signals = MRelevanceSignal.objects(Q(account_id=user_id) | Q(user_id=user_id)).delete()
    r.delete(
        *[
            key(user_id, scope)
            for scope in sorted(scopes)
            for key in (waiting_reads_key, draining_reads_key, drain_lease_key)
        ]
    )
    for key in (WAITING_PROFILES_KEY, COLLECTING_PROFILES_KEY):
        r.srem(key, *[profile_member(user_id, scope) for scope in sorted(scopes)])
    r.zrem(RELEVANCE_ACCOUNTS_KEY, user_id)
    return presses, signals
