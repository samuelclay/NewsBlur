"""More like this and Less like this: one press per profile and story (apps/relevance/models.py MRelevanceFeedback),
which a later press on the same story replaces or clears, whoever on a team makes it; the list of a profile's
presses; and each story's press in the reader's story payloads.

A press goes to the profile whose taste ranks the story's site for the person (apps/relevance/access.py
relevance_profile_for), and only on a site they read: one they follow themselves, or a team site in a team folder they
see. A press listed in one of their histories is switched or cleared in that history's profile, named by its scope,
even once its site is ranked by another. It changes nothing else: no training, read state or save comes of it.

A press outlives its story: what it kept of the story (title, link, author, date) lists it, and it is switched or
cleared like any other. Cleared once its story is gone, what it kept is held for CLEARED_PRESS_SECONDS
(apps/relevance/models.py cleared_presses_key), so pressing the story again in that time, the undo of the clear,
makes the press again from it. A press so made is a press like any other: the profile's rebuild counts it as an
example, with its embedding when the discovery index still holds one and without when not, and the scorer puts it on
top of its story's tier whenever that story is asked for."""

import datetime
import json
from types import SimpleNamespace

from bson import ObjectId
from bson.errors import InvalidId
from django.contrib.auth.models import User
from django.core import signing
from mongoengine.errors import NotUniqueError
from mongoengine.queryset.visitor import Q

from apps.relevance.access import has_relevance, relevance_profile_for
from apps.relevance.models import (
    RELEVANCE_ACCOUNTS_KEY,
    SCOPE_PERSONAL,
    MRelevanceFeedback,
    MRelevanceProfile,
    add_relevance_account,
    cleared_presses_key,
    is_team_scope,
    relevance_accounts_among,
    relevance_redis,
)
from apps.rss_feeds.models import Feed, MStory
from apps.team.accounts import feed_id_of, site_accounts

HISTORY_PAGE_SIZE = 20
HISTORY_CURSOR_SALT = "relevance-history"
# feedback.py: how long a page of the press list leads on to the next.
HISTORY_CURSOR_SECONDS = 60 * 60
# feedback.py: how long what a press kept of a story since gone is held after the press is cleared, for its undo: as
# long as the list it was cleared from stays open.
CLEARED_PRESS_SECONDS = HISTORY_CURSOR_SECONDS
# feedback.py: takes a story's entry out of what a profile's cleared presses kept (cleared_presses_key) only while it
# is still the entry given, in one step on the server, so an entry a newer clear wrote stays. KEYS[1] is the hash,
# ARGV[1] the story hash and ARGV[2] the entry. Returns how many were taken out.
FORGET_CLEARED_SCRIPT = """
if redis.call('HGET', KEYS[1], ARGV[1]) == ARGV[2] then
  return redis.call('HDEL', KEYS[1], ARGV[1])
end
return 0
"""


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
        # only a press of theirs already there, or one just cleared on a story since gone.
        if is_team_scope(key.scope) or not _held(key, story_hash, presses):
            return "not_readable", key
    elif not can_press(user, key, feed_id):
        # feedback.py: a press of the person's own on a site they no longer follow stays theirs to switch or clear.
        if key.scope != SCOPE_PERSONAL or not _held(key, story_hash, presses):
            return "not_readable", key

    if value == 0:
        cleared = presses.modify(remove=True)
        stored = MStory.objects(story_hash=story_hash).only("id").first()
        if cleared and not stored:
            _keep_cleared(key, cleared)
        if cleared or stored:
            return None, key
        return "not_found", key

    story = MStory.objects(story_hash=story_hash).first()
    if not story:
        # feedback.py: a story that has expired keeps its press, and what the press kept of it, to switch or clear,
        # and a press cleared on it in the last CLEARED_PRESS_SECONDS is made again from what it kept.
        switched = presses.update_one(
            set__value=value, set__user_id=user.pk, set__updated_date=datetime.datetime.utcnow()
        )
        if not switched:
            kept, entry = _cleared_story(key, story_hash)
            if not kept:
                return "not_found", key
            _start_profile(key)
            _save_press(key, story_hash, value, user.pk, kept)
            # feedback.py: what the press kept leaves only once the press is made again from it.
            _forget_cleared(key, story_hash, entry)
            return None, key
        _start_profile(key)
        return None, key

    _start_profile(key)
    _save_press(key, story_hash, value, user.pk, story)
    return None, key


def _held(key, story_hash, presses):
    """Whether the profile holds a press on the story, or what one cleared on it since its story was gone kept."""
    if presses.first():
        return True
    return bool(relevance_redis().hexists(cleared_presses_key(key.account_id, key.scope), story_hash))


def _keep_cleared(key, press):
    """Hold what a press cleared on a story since gone kept of it, for its undo (_cleared_story), with when it was
    cleared, in one round trip that gives the profile's hash its lifetime again."""
    kept = cleared_presses_key(key.account_id, key.scope)
    pipeline = relevance_redis().pipeline(transaction=True)
    pipeline.hset(
        kept,
        press.story_hash,
        json.dumps(
            {
                "title": press.story_title,
                "permalink": press.story_permalink,
                "author": press.story_author,
                "date": press.story_date.isoformat() if press.story_date else None,
                "cleared": datetime.datetime.utcnow().isoformat(),
            }
        ),
    )
    pipeline.expire(kept, CLEARED_PRESS_SECONDS)
    pipeline.execute()


def _cleared_story(key, story_hash):
    """(story, entry): what a press cleared on this story in the last CLEARED_PRESS_SECONDS kept of it, as
    _save_press reads a story, and the entry of the hash it was read from, which stays there until the press made
    again from it is saved (_forget_cleared); or (None, None). An entry older than that is taken out."""
    entry = relevance_redis().hget(cleared_presses_key(key.account_id, key.scope), story_hash)
    if not entry:
        return None, None
    held = json.loads(entry)
    cleared = datetime.datetime.fromisoformat(held["cleared"])
    if datetime.datetime.utcnow() - cleared > datetime.timedelta(seconds=CLEARED_PRESS_SECONDS):
        _forget_cleared(key, story_hash, entry)
        return None, None
    story = SimpleNamespace(
        story_title=held["title"],
        story_permalink=held["permalink"],
        story_author_name=held["author"],
        story_date=datetime.datetime.fromisoformat(held["date"]) if held["date"] else None,
    )
    return story, entry


def _forget_cleared(key, story_hash, entry):
    """Take the story's entry out of what the profile's cleared presses kept, only while it is still entry
    (FORGET_CLEARED_SCRIPT), so an entry a newer clear wrote since it was read stays."""
    relevance_redis().eval(
        FORGET_CLEARED_SCRIPT, 1, cleared_presses_key(key.account_id, key.scope), story_hash, entry
    )


def _start_profile(key):
    """Make the profile on its first press, count it as used now (apps/relevance/refresh.py mark_profile_used) and
    count the press among those its interests are learned from next (apps/relevance/interests.py) in the same write,
    and count its account among those that use relevance."""
    now = datetime.datetime.utcnow()
    profiles = MRelevanceProfile.objects(account_id=key.account_id, scope=key.scope)
    try:
        profiles.update_one(
            upsert=True, set__used_date=now, set_on_insert__created_date=now, inc__interests_presses=1
        )
    except NotUniqueError:
        # feedback.py: a press on the same profile made it a moment ago, so this one only marks it used.
        profiles.update_one(set__used_date=now, inc__interests_presses=1)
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


def press_history(user, key, cursor=None, feed_ids=None, mine=False):
    """A page of the presses under key, an (account, scope) profile, newest first, for this person: up to
    HISTORY_PAGE_SIZE presses after the one cursor ends at, only those on feed_ids when given, and only the person's
    own when mine. Each says whether its story is gone (story_gone), found for the page in one query. The first page
    (no cursor) also counts the presses the list holds without mine and the person's own among them (press_counts).
    Returns (reason, page), reason None and page a dict of presses, the users who made them, their sites and the next
    page's cursor, or reason "cursor_expired" for a cursor this person wasn't given for this list, or one over an hour
    old."""
    presses = MRelevanceFeedback.objects(account_id=key.account_id, scope=key.scope)
    if feed_ids is not None:
        presses = presses.filter(story_feed_id__in=sorted(feed_ids))
    if mine:
        presses = presses.filter(user_id=user.pk)
    if cursor:
        boundary = _read_cursor(cursor, user, key, mine)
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
                "m": 1 if mine else 0,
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
    stored = (
        {
            story.story_hash
            for story in MStory.objects(story_hash__in=[row.story_hash for row in rows]).only("story_hash")
        }
        if rows
        else set()
    )
    page = {
        "presses": [
            {
                "story_hash": row.story_hash,
                "story_feed_id": row.story_feed_id,
                "story_title": row.story_title,
                "story_permalink": row.story_permalink,
                "story_author": row.story_author,
                "story_date": _utc_string(row.story_date),
                "story_gone": row.story_hash not in stored,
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
    if not cursor:
        page.update(press_counts(user, key, feed_ids))
    return None, page


def press_counts(user, key, feed_ids=None):
    """{"press_count": the presses under key, an (account, scope) profile, only those on feed_ids when given, as its
    press list holds them, "own_press_count": the person's own among them}, in one aggregate whatever their number.
    On a person's own profile every press is theirs, so the two are equal; on a team's, other people's presses are
    counted only where the person's list shows them."""
    match = {"account_id": key.account_id, "scope": key.scope}
    if feed_ids is not None:
        match["story_feed_id"] = {"$in": sorted(feed_ids)}
    counted = list(
        MRelevanceFeedback._get_collection().aggregate(
            [
                {"$match": match},
                {
                    "$group": {
                        "_id": None,
                        "presses": {"$sum": 1},
                        "own": {"$sum": {"$cond": [{"$eq": ["$user_id", user.pk]}, 1, 0]}},
                    }
                },
            ]
        )
    )
    presses, own = (counted[0]["presses"], counted[0]["own"]) if counted else (0, 0)
    return {"press_count": presses, "own_press_count": own}


def _read_cursor(cursor, user, key, mine=False):
    """(date, press id) a press list cursor ends at, or None unless this person was given it for this profile and
    this list, every press or only their own (mine), within the hour."""
    try:
        boundary = signing.loads(cursor, salt=HISTORY_CURSOR_SALT, max_age=HISTORY_CURSOR_SECONDS)
        if (boundary["u"], boundary["a"], boundary["s"]) != (user.pk, key.account_id, key.scope):
            return None
        if boundary.get("m", 0) != (1 if mine else 0):
            return None
        return datetime.datetime.fromisoformat(boundary["d"]), ObjectId(boundary["i"])
    except (signing.BadSignature, InvalidId, KeyError, TypeError, ValueError):
        return None


def _utc_string(date):
    return date.isoformat() + "Z" if date else None


def attach_relevance_votes(user, stories, also=None):
    """Give each story payload this person pressed More like this or Less like this on, under the profile that ranks
    its site for them, relevance_vote: 1 or -1, and on a team site relevance_voted_by, the username of who pressed it,
    the person's own included. An account without relevance is asked nothing. Any other pays one Redis command,
    whether the accounts of those profiles use relevance, and only when one does, one query for the presses on these
    stories, its own and its team's together. The pressers' names come from the team the request has already read,
    with one query more only for a presser who has left it. also, a page of a list in relevance order's
    (apps/relevance/order.py RelevanceList.shown_marks), adds its commands to that round trip and is answered with
    what they returned."""
    if not stories or not has_relevance(user):
        return
    profiles = {
        story["story_hash"]: relevance_profile_for(user, story["story_hash"])
        for story in stories
        if story.get("story_hash")
    }
    account_ids = sorted({key.account_id for key in profiles.values()})
    if also is None or not account_ids:
        using = relevance_accounts_among(account_ids)
    else:
        pipeline = relevance_redis().pipeline(transaction=False)
        pipeline.zmscore(RELEVANCE_ACCOUNTS_KEY, account_ids)
        answered = also(pipeline)
        results = pipeline.execute()
        answered(results)
        using = {account_id for account_id, used in zip(account_ids, results[0]) if used is not None}
    if not using:
        return
    votes = {}
    pressers = {}
    pressed = MRelevanceFeedback.objects(
        account_id__in=sorted(using),
        story_hash__in=[story_hash for story_hash, key in profiles.items() if key.account_id in using],
    ).only("account_id", "scope", "story_hash", "value", "user_id")
    for press in pressed:
        # feedback.py: only the press under the profile that ranks the story's site for this person, so a team's
        # presses reach only who sees its sites and an owner's own presses never show on the team's.
        if profiles.get(press.story_hash) == (press.account_id, press.scope):
            votes[press.story_hash] = press.value
            if is_team_scope(press.scope):
                pressers[press.story_hash] = press.user_id
    names = _presser_names(user, set(pressers.values())) if pressers else {}
    for story in stories:
        if story.get("story_hash") in votes:
            story["relevance_vote"] = votes[story["story_hash"]]
            if names.get(pressers.get(story["story_hash"])):
                story["relevance_voted_by"] = names[pressers[story["story_hash"]]]


def _presser_names(user, user_ids):
    """{user id: username} of who pressed a team's stories: the person, their teammates as the team the request read
    names them (apps/team/accounts.py TeamAccounts.member_names), and in one query those who have left the team. An
    account since deleted has no name."""
    names = {user.pk: user.username}
    names.update(getattr(site_accounts(user), "member_names", {}))
    missing = sorted(user_ids - set(names))
    if missing:
        names.update(User.objects.filter(pk__in=missing).values_list("pk", "username"))
    return names
