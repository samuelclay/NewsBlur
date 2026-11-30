"""More like this and Less like this: one press per profile and story (apps/relevance/models.py MRelevanceFeedback),
which a later press on the same story replaces or clears, whoever on a team makes it; the list of a profile's
presses; and each story's press in the reader's story payloads.

A press goes to the profile whose taste ranks the story's site for the person (apps/relevance/access.py
relevance_profile_for), and only on a site they read: one they follow themselves, or a team site in a team folder they
see. A press listed in one of their histories is switched or cleared in that history's profile, named by its scope,
even once its site is ranked by another. It changes nothing else: no training, read state or save comes of it."""

import datetime

from bson import ObjectId
from bson.errors import InvalidId
from django.contrib.auth.models import User
from django.core import signing
from mongoengine.errors import NotUniqueError
from mongoengine.queryset.visitor import Q

from apps.relevance.access import has_relevance, relevance_profile_for
from apps.relevance.models import (
    SCOPE_PERSONAL,
    MRelevanceFeedback,
    MRelevanceProfile,
    add_relevance_account,
    is_team_scope,
    relevance_accounts_among,
)
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts

HISTORY_PAGE_SIZE = 20
HISTORY_CURSOR_SALT = "relevance-history"
# feedback.py: how long a page of the press list leads on to the next.
HISTORY_CURSOR_SECONDS = 60 * 60


def _presses(key, story_hash):
    return MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope, story_hash=story_hash)


def can_press(user, key, feed_id):
    """Whether the person reads this site: a team site in a team folder they see, which is all relevance_profile_for
    names the team for, or a site they follow themselves."""
    if is_team_scope(key.scope):
        return True
    return site_accounts(user).subscription(feed_id) is not None


def record_press(user, story_hash, value, key=None):
    """Save value, 1 for More like this or -1 for Less like this, as the person's press on a story under the profile
    that ranks its site for them, replacing any press on it, or clear the press with 0. key, one of the person's own
    profiles (their own, or their current team's), names the profile instead, for a press listed in its history: a
    profile that doesn't rank the site now only switches or clears a press already there, and a team's only on a site
    the person sees in a team folder. For an account with relevance and a well formed story hash. Returns (reason,
    key): reason None when it was done, or why it wasn't, and key the profile (apps/relevance/access.py
    RelevanceProfileKey)."""
    feed_id = feed_id_of(story_hash)
    ranking = relevance_profile_for(user, feed_id)
    key = key or ranking
    presses = _presses(key, story_hash)
    if key != ranking:
        # feedback.py: the team ranks every site a teammate sees in a team folder, so a team's profile that doesn't
        # rank this site is one for a site they don't see. Their own profile, on a site the team ranks now, reaches
        # only a press of theirs already there.
        if is_team_scope(key.scope) or not presses.first():
            return "not_readable", key
    elif not can_press(user, key, feed_id):
        # feedback.py: a press of the person's own on a site they no longer follow stays theirs to switch or clear.
        if key.scope != SCOPE_PERSONAL or not presses.first():
            return "not_readable", key

    if value == 0:
        if presses.delete() or MStory.objects(story_hash=story_hash).only("id").first():
            return None, key
        return "not_found", key

    story = MStory.objects(story_hash=story_hash).first()
    if not story:
        # feedback.py: a story that has expired keeps its press, and what the press kept of it, to switch or clear.
        switched = presses.update_one(
            set__value=value, set__user_id=user.pk, set__updated_date=datetime.datetime.utcnow()
        )
        if not switched:
            return "not_found", key
        _start_profile(key)
        return None, key

    _start_profile(key)
    _save_press(key, story_hash, value, user.pk, story)
    return None, key


def _start_profile(key):
    """Make the profile on its first press, count it as used now (apps/relevance/refresh.py mark_profile_used) in the
    same write, and count its account among those that use relevance."""
    now = datetime.datetime.utcnow()
    profiles = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
    try:
        profiles.update_one(upsert=True, set__used_date=now, set_on_insert__created_date=now)
    except NotUniqueError:
        # feedback.py: a press on the same profile made it a moment ago, so this one only marks it used.
        profiles.update_one(set__used_date=now)
    add_relevance_account(key.account_id)


def _save_press(key, story_hash, value, user_id, story):
    """Save value as the press on story_hash under key, replacing any press already there, in one atomic write, so
    presses made at the same moment end as one press, the last written, with who made it. The story's title, link,
    author and date are kept with it."""
    now = datetime.datetime.utcnow()
    update = dict(
        set__value=value,
        set__user_id=user_id,
        set__updated_date=now,
        set__story_feed_id=feed_id_of(story_hash),
        set__story_title=story.story_title or "",
        set__story_permalink=story.story_permalink or "",
        set__story_author=story.story_author_name or "",
        set__story_date=story.story_date,
        set_on_insert__created_date=now,
    )
    try:
        _presses(key, story_hash).update_one(upsert=True, **update)
    except NotUniqueError:
        # feedback.py: another press inserted the document between this upsert's lookup and its insert, so this one
        # now updates it. MongoEngine raises a duplicate key from the upsert as NotUniqueError.
        _presses(key, story_hash).update_one(upsert=True, **update)


def press_history(user, key, cursor=None, feed_ids=None):
    """A page of the presses under key, an (account, scope) profile, newest first, for this person: up to
    HISTORY_PAGE_SIZE presses after the one cursor ends at, only those on feed_ids when given. Returns (reason, page),
    reason None and page a dict of presses, the users who made them, their sites and the next page's cursor, or
    reason "cursor_expired" for a cursor this person wasn't given for this list, or one over an hour old."""
    presses = MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope)
    if feed_ids is not None:
        presses = presses.filter(story_feed_id__in=sorted(feed_ids))
    if cursor:
        boundary = _read_cursor(cursor, user, key)
        if not boundary:
            return "cursor_expired", None
        date, press_id = boundary
        presses = presses.filter(Q(updated_date__lt=date) | Q(updated_date=date, id__lt=press_id))
    rows = list(presses.order_by("-updated_date", "-id")[: HISTORY_PAGE_SIZE + 1])

    next_cursor = None
    if len(rows) > HISTORY_PAGE_SIZE:
        rows = rows[:HISTORY_PAGE_SIZE]
        next_cursor = signing.dumps(
            {
                "u": user.pk,
                "a": key.account_id,
                "s": key.scope,
                "d": rows[-1].updated_date.isoformat(),
                "i": str(rows[-1].pk),
            },
            salt=HISTORY_CURSOR_SALT,
        )
    usernames = dict(User.objects.filter(pk__in={row.user_id for row in rows}).values_list("pk", "username"))
    feeds = {
        feed.pk: {"id": feed.pk, "feed_title": feed.feed_title}
        for feed in Feed.objects.filter(pk__in={row.story_feed_id for row in rows}).only("pk", "feed_title")
    }
    return None, {
        "presses": [
            {
                "story_hash": row.story_hash,
                "story_feed_id": row.story_feed_id,
                "story_title": row.story_title,
                "story_permalink": row.story_permalink,
                "story_author": row.story_author,
                "story_date": _utc_string(row.story_date),
                "value": row.value,
                "user_id": row.user_id,
                "username": usernames.get(row.user_id),
                "date": _utc_string(row.updated_date),
            }
            for row in rows
        ],
        "feeds": feeds,
        "next_cursor": next_cursor,
    }


def _read_cursor(cursor, user, key):
    """(date, press id) a press list cursor ends at, or None unless this person was given it for this profile within
    the hour."""
    try:
        boundary = signing.loads(cursor, salt=HISTORY_CURSOR_SALT, max_age=HISTORY_CURSOR_SECONDS)
        if (boundary["u"], boundary["a"], boundary["s"]) != (user.pk, key.account_id, key.scope):
            return None
        return datetime.datetime.fromisoformat(boundary["d"]), ObjectId(boundary["i"])
    except (signing.BadSignature, InvalidId, KeyError, TypeError, ValueError):
        return None


def _utc_string(date):
    return date.isoformat() + "Z" if date else None


def attach_relevance_votes(user, stories):
    """Give each story payload this person pressed More like this or Less like this on, under the profile that ranks
    its site for them, relevance_vote: 1 or -1. An account without relevance is asked nothing. Any other pays one
    Redis command, whether the accounts of those profiles use relevance, and only when one does, one query for the
    presses on these stories, its own and its team's together."""
    if not stories or not has_relevance(user):
        return
    profiles = {
        story["story_hash"]: relevance_profile_for(user, story["story_hash"])
        for story in stories
        if story.get("story_hash")
    }
    using = relevance_accounts_among(key.account_id for key in profiles.values())
    if not using:
        return
    votes = {}
    pressed = MRelevanceFeedback.objects(
        account_id__in=sorted(using),
        story_hash__in=[story_hash for story_hash, key in profiles.items() if key.account_id in using],
    ).only("account_id", "scope", "story_hash", "value")
    for press in pressed:
        # feedback.py: only the press under the profile that ranks the story's site for this person, so a team's
        # presses reach only who sees its sites and an owner's own presses never show on the team's.
        if profiles.get(press.story_hash) == (press.account_id, press.scope):
            votes[press.story_hash] = press.value
    for story in stories:
        if story.get("story_hash") in votes:
            story["relevance_vote"] = votes[story["story_hash"]]
