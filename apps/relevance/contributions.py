"""Each person's own contributions to a profile's relevance: the stories they opened and read, saved and shared, as
signals (apps/relevance/models.py MRelevanceSignal, made by apps/relevance/signals.py), listed a page at a time, and
each one removable from what relevance learns and restorable.

A person lists, removes and restores only their own signals, on their own profile and on their team's alike, whatever
their role. On the team's profile everyone else's signals reach them only as one count, the stories the team has
taught it, so nobody's reading is shown to anyone else."""

import datetime

from bson import ObjectId
from bson.errors import InvalidId
from django.core import signing
from mongoengine.queryset.visitor import Q

from apps.relevance.feedback import press_counts
from apps.relevance.models import (
    SIGNAL_SAVE,
    SIGNAL_SHARE,
    MRelevanceSignal,
    is_team_scope,
)
from apps.relevance.signals import READING_KINDS
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts

CONTRIBUTIONS_PAGE_SIZE = 20
CONTRIBUTIONS_CURSOR_SALT = "relevance-contributions"
# contributions.py: how long a page of the contributions list leads on to the next.
CONTRIBUTIONS_CURSOR_SECONDS = 60 * 60


def contribution_list(user, key, cursor=None):
    """A page of this person's own signals under key, an (account, scope) profile, newest first: up to
    CONTRIBUTIONS_PAGE_SIZE after the one cursor ends at, each with its story's title, link and date from the story
    while it lasts and from what the signal kept after, and on the team's profile team_total, how many stories the
    team has taught it, and team_totals (team_totals), counted for the first page only (no cursor): they group every
    signal on the profile, so later pages leave them out and the list keeps the first page's numbers. Returns
    (reason, page), reason None and page a dict of contributions, their sites, the next page's cursor and, on the first
    page of a team's, the team's totals, or reason "cursor_expired" for a cursor this person wasn't given for this
    list, or one over an hour old."""
    signals = MRelevanceSignal.objects(account_id=key.account_id, scope=key.scope, user_id=user.pk)
    if cursor:
        boundary = _read_cursor(cursor, user, key)
        if not boundary:
            return "cursor_expired", None
        date, signal_id = boundary
        signals = signals.filter(Q(date__lt=date) | Q(date=date, id__lt=signal_id))
    rows = list(signals.order_by("-date", "-id")[: CONTRIBUTIONS_PAGE_SIZE + 1])

    next_cursor = None
    if len(rows) > CONTRIBUTIONS_PAGE_SIZE:
        rows = rows[:CONTRIBUTIONS_PAGE_SIZE]
        next_cursor = signing.dumps(
            {
                "u": user.pk,
                "a": key.account_id,
                "s": key.scope,
                "d": rows[-1].date.isoformat(),
                "i": str(rows[-1].pk),
            },
            salt=CONTRIBUTIONS_CURSOR_SALT,
        )
    stories = {
        story.story_hash: story
        for story in MStory.objects(story_hash__in=sorted({row.story_hash for row in rows})).only(
            "story_hash", "story_title", "story_permalink", "story_date"
        )
    }
    feed_ids = {feed_id_of(row.story_hash) for row in rows}
    page = {
        "contributions": [_contribution(row, stories.get(row.story_hash)) for row in rows],
        "feeds": {
            feed.pk: {"id": feed.pk, "feed_title": feed.feed_title}
            for feed in Feed.objects.filter(pk__in=feed_ids).only("pk", "feed_title")
        },
        "next_cursor": next_cursor,
    }
    if is_team_scope(key.scope) and not cursor:
        page.update(team_totals(user, key))
    return None, page


def _contribution(row, story):
    kept = story or row
    return {
        "story_hash": row.story_hash,
        "story_feed_id": feed_id_of(row.story_hash),
        "story_title": kept.story_title,
        "story_permalink": kept.story_permalink,
        "story_date": _utc_string(kept.story_date),
        "kind": row.kind,
        "seconds": row.seconds if row.kind in READING_KINDS else None,
        "date": _utc_string(row.date),
        "excluded": bool(row.excluded),
    }


def team_story_count(key):
    """How many stories a team's profile has learned from, read, saved or shared by anyone on the team, leaving out
    contributions their people removed. A count only: it says nothing of who taught what."""
    return team_signal_counts(key)["stories"]


def team_signal_counts(key):
    """{"stories": the stories a team's profile has learned from, "read": those read or opened, "saves_and_shares":
    the stories saved plus those shared}, by anyone on the team, leaving out contributions their people removed, so a
    story another teammate also taught stays counted when one removes theirs. One aggregate whatever their number;
    counts only, saying nothing of who taught what."""
    counted = list(
        MRelevanceSignal._get_collection().aggregate(
            [
                {"$match": {"account_id": key.account_id, "scope": key.scope, "excluded": {"$ne": True}}},
                {"$group": {"_id": "$story_hash", "kinds": {"$addToSet": "$kind"}}},
                {
                    "$group": {
                        "_id": None,
                        "stories": {"$sum": 1},
                        "read": {
                            "$sum": {
                                "$cond": [
                                    {
                                        "$gt": [
                                            {"$size": {"$setIntersection": ["$kinds", list(READING_KINDS)]}},
                                            0,
                                        ]
                                    },
                                    1,
                                    0,
                                ]
                            }
                        },
                        "saves_and_shares": {
                            "$sum": {"$size": {"$setIntersection": ["$kinds", [SIGNAL_SAVE, SIGNAL_SHARE]]}}
                        },
                    }
                },
            ]
        )
    )
    if not counted:
        return {"stories": 0, "read": 0, "saves_and_shares": 0}
    return {name: counted[0][name] for name in ("stories", "read", "saves_and_shares")}


def team_totals(user, key):
    """What the person's view of a team's profile says it learned from: {"team_total": its stories (team_story_count),
    "team_totals": {"read", "saves_and_shares", "presses"}}, the presses as the person's own list of the team's shows
    them, on the team sites they see (apps/relevance/feedback.py press_counts). Two queries, the signals' aggregate and
    the presses' count, whatever their number."""
    counts = team_signal_counts(key)
    presses = press_counts(user, key, site_accounts(user).team_feed_ids)["press_count"]
    return {
        "team_total": counts["stories"],
        "team_totals": {
            "read": counts["read"],
            "saves_and_shares": counts["saves_and_shares"],
            "presses": presses,
        },
    }


def set_contribution_excluded(user, key, story_hash, kind, excluded):
    """Remove this person's own signal on a story under key from what relevance learns (excluded True), or put it
    back (False). An open and a read of one story are one contribution, the read once it was read for long enough,
    so either kind names it. Returns (found, changed): whether the person has such a signal, and whether it was not
    already so."""
    kinds = READING_KINDS if kind in READING_KINDS else (kind,)
    result = MRelevanceSignal.objects(
        account_id=key.account_id,
        scope=key.scope,
        user_id=user.pk,
        story_hash=story_hash,
        kind__in=kinds,
    ).update(set__excluded=excluded, full_result=True)
    return bool(result.matched_count), bool(result.modified_count)


def _read_cursor(cursor, user, key):
    """(date, signal id) a contributions cursor ends at, or None unless this person was given it for this profile
    within the hour."""
    try:
        boundary = signing.loads(cursor, salt=CONTRIBUTIONS_CURSOR_SALT, max_age=CONTRIBUTIONS_CURSOR_SECONDS)
        if (boundary["u"], boundary["a"], boundary["s"]) != (user.pk, key.account_id, key.scope):
            return None
        return datetime.datetime.fromisoformat(boundary["d"]), ObjectId(boundary["i"])
    except (signing.BadSignature, InvalidId, KeyError, TypeError, ValueError):
        return None


def _utc_string(date):
    return date.isoformat() + "Z" if date else None
