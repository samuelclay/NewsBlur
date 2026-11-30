"""Where relevance keeps what it learns, each document in a collection of its own.

Everything is kept per profile, (account, scope): a person's own account with scope "personal" for their own sites,
and a team owner's account with scope "team" for the team's sites (apps/relevance/access.py relevance_profile_for).
The scope keeps a team's taste apart from its owner's own, as a team site's training is kept apart from the owner's
global training.

MRelevanceProfile: one per profile, made by its first press. What relevance learns for the profile is kept on it.
MRelevanceFeedback: the More like this (1) or Less like this (-1) on a story under a profile, one per story, with who
pressed it and enough of the story to list it and change it after the story itself expires. Clearing a press removes
it, and a later press on the same story replaces it, whoever on the team makes it.
MRelevanceSignal: what one person did with one story under a profile (opened it, read it, saved it, shared it) and for
how long, kept for 180 days. A contribution its person removes stays, marked excluded, so it is not recorded again.

The accounts that use relevance (RLVa) are kept in Redis, so asking whether a story list's accounts have anything
to show costs one Redis command and, for an account that never pressed anything, no query."""

import time

import mongoengine as mongo
import redis
from django.conf import settings
from mongoengine.queryset.visitor import Q

SCOPE_PERSONAL = "personal"
SCOPE_TEAM = "team"
SCOPES = (SCOPE_PERSONAL, SCOPE_TEAM)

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


class MRelevanceProfile(mongo.Document):
    account_id = mongo.IntField(required=True)
    scope = mongo.StringField(required=True, choices=SCOPES)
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
    scope = mongo.StringField(required=True, choices=SCOPES)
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
    scope = mongo.StringField(required=True, choices=SCOPES)
    user_id = mongo.IntField(required=True)
    story_hash = mongo.StringField(required=True)
    kind = mongo.StringField(required=True, choices=SIGNAL_KINDS)
    seconds = mongo.IntField()
    date = mongo.DateTimeField(required=True)
    excluded = mongo.BooleanField(default=False)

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
            {"fields": ["date"], "expireAfterSeconds": SIGNAL_DAYS * 24 * 60 * 60, "name": "expiry"},
        ],
        "allow_inheritance": False,
        "strict": False,
    }

    def __str__(self):
        return "%s:%s %s %s by %s" % (self.account_id, self.scope, self.story_hash, self.kind, self.user_id)


def _relevance_redis():
    return redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)


def add_relevance_account(account_id):
    """Count an account among those that use relevance, as of now."""
    _relevance_redis().zadd(RELEVANCE_ACCOUNTS_KEY, {account_id: time.time()})


def relevance_accounts_among(account_ids):
    """The ones among these account ids that use relevance, as a set, in one Redis command."""
    account_ids = sorted(set(account_ids))
    if not account_ids:
        return set()
    scores = _relevance_redis().zmscore(RELEVANCE_ACCOUNTS_KEY, account_ids)
    return {account_id for account_id, score in zip(account_ids, scores) if score is not None}


def delete_account_relevance(user_id):
    """Remove what relevance keeps for an account being deleted (apps/profile/models.py Profile.delete_user): its
    profiles and the presses and signals kept on it, its own and, for a team owner, the team's; the signals it gave on
    a team owner's account; and its place among the accounts that use relevance. The presses it made on a team's
    sites stay with the team, like its training on them, with its user id. Returns (presses, signals) removed.
    """
    MRelevanceProfile.objects(account_id=user_id).delete()
    presses = MRelevanceFeedback.objects(account_id=user_id).delete()
    signals = MRelevanceSignal.objects(Q(account_id=user_id) | Q(user_id=user_id)).delete()
    _relevance_redis().zrem(RELEVANCE_ACCOUNTS_KEY, user_id)
    return presses, signals
