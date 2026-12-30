"""What the learned dialog says of a profile in its header and its first run states (GET /relevance/profile): whether
the profile exists and has learned anything, where its rebuilds stand, how many presses and examples it has, and the
numbers of the sentence that says what it learned from, "Learned from 412 stories the team read, 38 saves and shares,
and 21 presses".

On a team's profile every number counts only the team sites in folders the person sees, so nothing of a folder hidden
from them shows, even as a count, and none of them says who did what. On a person's own profile they count their own.

What it costs, whatever the profile's size: one Mongo find of the profile, and when it exists one count of its presses
and one aggregation of its signals. The team sites a teammate sees are known from their site accounts already.
Nothing is written."""

from collections import Counter

from apps.relevance.builder import rebuild_state
from apps.relevance.habits import ranks_for_person
from apps.relevance.models import (
    SIGNAL_OPEN,
    SIGNAL_READ,
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    STATE_BUILDING,
    MRelevanceFeedback,
    MRelevanceProfile,
    MRelevanceSignal,
    is_team_scope,
)
from apps.team.accounts import feed_id_of

PROFILE_FIELDS = (
    "revision",
    "examples",
    "affinity",
    "state",
    "state_date",
    "failure",
    "created_date",
    "built_date",
    "used_date",
    "reset_date",
)


def profile_summary(user, key, accounts):
    """What the learned dialog shows of the profile key for this person, whose SiteAccounts accounts are, as a dict:
    - exists, and learned: whether it has any example or site habit to rank with;
    - revision, state (building, built, failed, or None before its first rebuild, as apps/relevance/builder.py
      rebuild_state reads it), failure, and rebuilding, whether a rebuild is under way;
    - created_date, built_date, used_date and reset_date, as UTC strings;
    - presses, examples ({"total", "more", "less", "save", "share", "read", "open", "trained"}) and sites, how many
      sites it has a habit for;
    - totals: stories_read (stories opened for 3 seconds or more), saves_and_shares, presses, and people, how many
      people it learns from."""
    team = is_team_scope(key.scope)
    people = len(accounts.member_ids) if team else 1
    profile = (
        MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope).only(*PROFILE_FIELDS).first()
    )
    if not profile:
        return {
            "exists": False,
            "learned": False,
            "revision": 0,
            "state": None,
            "failure": None,
            "rebuilding": False,
            "created_date": None,
            "built_date": None,
            "used_date": None,
            "reset_date": None,
            "presses": 0,
            "examples": {"total": 0},
            "sites": 0,
            "totals": {"stories_read": 0, "saves_and_shares": 0, "presses": 0, "people": people},
        }

    seen = sorted(accounts.team_feed_ids) if team else None
    examples = [
        example
        for example in profile.examples or []
        if seen is None or accounts.is_team_site(feed_id_of(example.story_hash))
    ]
    sites = [feed_id for feed_id in (profile.affinity or {}) if ranks_for_person(key, accounts, int(feed_id))]
    presses = MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope)
    if seen is not None:
        presses = presses.filter(story_feed_id__in=seen)
    presses = presses.count()
    stories_read, saves_and_shares = _signal_totals(key, seen)
    state, failure = rebuild_state(profile)
    return {
        "exists": True,
        "learned": bool(examples or sites),
        "revision": profile.revision or 0,
        "state": state,
        "failure": failure,
        "rebuilding": state == STATE_BUILDING,
        "created_date": _utc_string(profile.created_date),
        "built_date": _utc_string(profile.built_date),
        "used_date": _utc_string(profile.used_date),
        "reset_date": _utc_string(profile.reset_date),
        "presses": presses,
        "examples": dict(Counter(example.kind for example in examples), total=len(examples)),
        "sites": len(sites),
        "totals": {
            "stories_read": stories_read,
            "saves_and_shares": saves_and_shares,
            "presses": presses,
            "people": people,
        },
    }


def _signal_totals(key, seen):
    """(how many stories the profile's people opened or read, how many saves and shares), leaving out what they
    removed, on the sites seen only when seen names them, in one aggregation."""
    stages = [{"$match": {"account_id": key.account_id, "scope": key.scope, "excluded": {"$ne": True}}}]
    if seen is not None:
        stages.append(
            {
                "$match": {
                    "$expr": {
                        "$in": [
                            {"$arrayElemAt": [{"$split": ["$story_hash", ":"]}, 0]},
                            [str(feed_id) for feed_id in seen],
                        ]
                    }
                }
            }
        )
    stages.append(
        {
            "$facet": {
                "read": [
                    {"$match": {"kind": {"$in": [SIGNAL_OPEN, SIGNAL_READ]}}},
                    {"$group": {"_id": "$story_hash"}},
                    {"$count": "count"},
                ],
                "kept": [
                    {"$match": {"kind": {"$in": [SIGNAL_SAVE, SIGNAL_SHARE]}}},
                    {"$count": "count"},
                ],
            }
        }
    )
    counted = list(MRelevanceSignal._get_collection().aggregate(stages))[0]
    return tuple((counted[part] or [{"count": 0}])[0]["count"] for part in ("read", "kept"))


def _utc_string(date):
    return date.isoformat() + "Z" if date else None
