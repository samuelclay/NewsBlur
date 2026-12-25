"""A team's comments on a story, private to the team and to the folder the story's site is in: a flat thread per team
and story, kept apart from everything public. A comment is never an MSharedStory comment (the blurblog's, shown on
its page, its feed and to everyone who reads the story's public comments), an MActivity or an MInteraction (each kept
on one person's account), and is never indexed for search.

Each comment is plain text of at most TEXT_LIMIT characters, with the teammates it mentions (mentions, only teammates
who see the story's site and not its writer) and, optionally, the highlighted passage it is about. Every write keeps
the story's comment count, and its newest comment's moment and writer, on the team's MTeamStory
(apps/team/story_state.py), and tells everyone who sees the site (team:comment and team:story). A story list gives each
story with comments the newest THREAD_PAGE of them inline as team_story's comment_thread (attach_threads), for up to
PAGE_THREAD_LIMIT such stories, and GET /team/stories/comments pages back through the rest (thread_page), so no client
asks for a thread per story. A story whose comments count is above 0 and that has no comment_thread, one past that
limit, has its thread asked for through GET /team/stories/comments when the story is opened.

What happens to them:
- A comment deleted by its writer, a manager or the owner keeps its place in the thread with its text, mentions and
  highlight emptied and removed set, and no longer counts (remove_comment).
- A teammate who leaves keeps their comments in the team's threads, named through the story list's
  team_former_readers. A deleted account's comments are removed as a deletion removes one (remove_comments_of).
- The team ends with its owner's account: every comment of the team goes (delete_team_comments).
- A site merged into another: its stories' comments move to the site it was merged into (MTeamComment.switch_feed)."""

import datetime
import json as stdlib_json

import mongoengine as mongo
from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from apps.team.models import Team
from apps.team.story_state import (
    PAYLOAD_FIELDS,
    MTeamStory,
    _unix,
    _with_values,
    announce_story_state,
    site_team_story,
    start_story_state,
)
from utils import log as logging

# story_comments.py: the longest comment, and the longest highlighted passage a comment may be about.
TEXT_LIMIT = 4000
HIGHLIGHT_LIMIT = 4000
# story_comments.py: how many of a story's newest comments a story list carries, and how many each page of older ones
# holds (thread_page).
THREAD_PAGE = 20
# story_comments.py: the most threads one story list reads (attach_threads), the most stories a page of a site or
# the river holds, so none of their pages is cut short. A commented story past it is read when it is opened.
PAGE_THREAD_LIMIT = 100
# story_comments.py: the index a thread is read on, a team's comments of a story by when they were written.
THREAD_INDEX = "team_thread"

# story_comments.py: the comment fields a thread reads (comment_payload), and no more.
COMMENT_FIELDS = ("user_id", "text", "mentions", "highlight", "created_date", "edited_date", "removed")
# story_comments.py: a removed comment keeps its writer and its place, and nothing it said.
REMOVAL = {"$set": {"removed": True, "text": "", "mentions": []}, "$unset": {"highlight": True}}
# story_comments.py: what a write answers of the story's MTeamStory: team_story's fields and the site its must read's
# audience is counted on (apps/team/story_state.py site_team_story).
STORY_PROJECTION = dict.fromkeys(PAYLOAD_FIELDS + ("story_feed_id",), 1)


class MTeamComment(mongo.Document):
    team_id = mongo.IntField(required=True)
    story_hash = mongo.StringField(required=True)
    story_feed_id = mongo.IntField(required=True)
    # story_comments.py: who wrote it.
    user_id = mongo.IntField(required=True)
    # story_comments.py: plain text, never drawn as HTML; a mention is written @username in it.
    text = mongo.StringField(max_length=TEXT_LIMIT)
    # story_comments.py: the teammates it mentions, each one who saw the story's site when it was written or edited.
    mentions = mongo.ListField(mongo.IntField())
    # story_comments.py: the highlighted passage of the story the comment is about, if any.
    highlight = mongo.StringField(max_length=HIGHLIGHT_LIMIT)
    created_date = mongo.DateTimeField(required=True)
    edited_date = mongo.DateTimeField()
    # story_comments.py: True once its writer, a manager or the owner deleted it, or its writer's account was deleted.
    removed = mongo.BooleanField()

    meta = {
        "collection": "team_comments",
        "indexes": [
            # story_comments.py: a story's thread (attach_threads, thread_page), and the comments of a merged site. Its
            # id last, so the index gives a thread newest first in the order every read of one takes (_newest).
            {"fields": ["team_id", "story_hash", "created_date", "id"], "name": THREAD_INDEX},
            # story_comments.py: the comments that mention a teammate.
            {"fields": ["team_id", "mentions", "-created_date"], "name": "team_mentions"},
            # story_comments.py: the team's comments, newest first.
            {"fields": ["team_id", "-created_date"], "name": "team_comments"},
        ],
        "allow_inheritance": False,
        # story_comments.py: so a field added later can be written in the deploy that adds it.
        "strict": False,
    }

    def __str__(self):
        return "%s:%s:%s" % (self.team_id, self.story_hash, self.pk)

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """merge_feeds (apps/rss_feeds/models.py) folds a duplicate feed into its original, after each team's state of
        its stories moved (MTeamStory.switch_feed). Each team's comments on a story of the duplicate move to the same
        story on the original, its site and the site part of its hash rewritten, and the story's counts on the original
        are counted again from its comments there, so a story the team kept state of on both sites counts both
        threads. The teams that ever acted on a story are read first (Team.story_state_since), one query, and their
        comments of the duplicate on the thread index; a merge when no team ever acted on one reads nothing in Mongo.
        Returns how many comments moved."""
        # story_comments.py: apps/rss_feeds/models.py imports this module inside merge_feeds_locked.
        from apps.rss_feeds.models import renew_merge_feeds_locks

        team_ids = list(Team.objects.filter(story_state_since__isnull=False).values_list("pk", flat=True))
        if not team_ids:
            return 0
        collection = cls._get_collection()
        threads = {}
        for document in collection.find(
            {"team_id": {"$in": team_ids}, "story_hash": {"$regex": "^%s:" % int(duplicate_feed_id)}},
            {"team_id": 1, "story_hash": 1},
        ):
            thread = (document["team_id"], document["story_hash"])
            threads[thread] = threads.get(thread, 0) + 1
        for team_id, story_hash in sorted(threads):
            renew_merge_feeds_locks()
            moved_hash = "%s:%s" % (original_feed_id, story_hash.split(":", 1)[-1])
            collection.update_many(
                {"team_id": team_id, "story_hash": story_hash},
                {"$set": {"story_hash": moved_hash, "story_feed_id": original_feed_id}},
            )
            _recount(team_id, moved_hash)
        moved = sum(threads.values())
        if moved:
            logging.info(
                " ---> Switched %s team comments from feed %s to %s"
                % (moved, duplicate_feed_id, original_feed_id)
            )
        return moved


def clean_text(text):
    """(the comment's text without the space around it, None), or (None, the reason it can't be written): empty or
    longer than TEXT_LIMIT."""
    text = (text or "").strip()
    if not text:
        return None, "empty_comment"
    if len(text) > TEXT_LIMIT:
        return None, "comment_too_long"
    return text, None


def clean_highlight(highlight):
    """(the highlighted passage a comment is about, or None for none, None), or (None, highlight_too_long)."""
    highlight = (highlight or "").strip()
    if len(highlight) > HIGHLIGHT_LIMIT:
        return None, "highlight_too_long"
    return highlight or None, None


def allowed_mentions(accounts, feed_id, author_id, mentioned):
    """The user ids among mentioned that a comment on this site may mention, each once, in the order given: teammates
    who see the site in a team folder (apps/team/folders.py team_site_map viewers), never the comment's writer. Any
    other id is dropped. The team's site map, which the request's cache keeps, is read only when someone is mentioned.
    """
    if not mentioned:
        return []
    viewers = set(accounts.site_map()["viewers"].get(feed_id, ()))
    kept = []
    for user_id in mentioned:
        if user_id in viewers and user_id != author_id and user_id not in kept:
            kept.append(user_id)
    return kept


def comment_payload(document):
    """A comment as a client draws it: its id, writer, text, mentions, highlight, and when it was written and last
    edited, as Unix times. A key with no value is left out. A removed comment gives only its id, writer, moment and
    removed, so the thread keeps its shape and nothing it said."""
    if document.get("removed"):
        return {
            "id": str(document["_id"]),
            "user_id": document["user_id"],
            "at": _unix(document.get("created_date")),
            "removed": True,
        }
    return _with_values(
        {
            "id": str(document["_id"]),
            "user_id": document["user_id"],
            "text": document.get("text"),
            "mentions": document.get("mentions"),
            "highlight": document.get("highlight"),
            "at": _unix(document.get("created_date")),
            "edited_at": _unix(document.get("edited_date")),
        }
    )


def seen_comment(accounts, comment_id):
    """The comment comment_id names, as stored, when it is a comment of the person's team on a story of a team site
    they see, or None, as for a comment that doesn't exist. One query, none for an account on no team."""
    if accounts.team_id is None:
        return None
    try:
        object_id = ObjectId(comment_id)
    except (InvalidId, TypeError):
        return None
    document = MTeamComment._get_collection().find_one({"_id": object_id, "team_id": accounts.team_id})
    if not document:
        return None
    if not accounts.is_team_site(document["story_hash"]) or not accounts.is_team_site(
        document["story_feed_id"]
    ):
        return None
    return document


def add_comment(accounts, story, text, mentioned, highlight=None):
    """The person's comment on an MStory of a team site they see, text and highlight cleaned (clean_text,
    clean_highlight), mentioning those of mentioned it may (allowed_mentions). The story's counts go up by one in the
    same atomic update that makes its MTeamStory if the team has none for it, so two comments at the same moment both
    count, and the team is marked as keeping story state (apps/team/story_state.py start_story_state). Everyone who
    sees the site is told. Returns (the comment, the story's team_story)."""
    now = datetime.datetime.now()
    comment = MTeamComment(
        team_id=accounts.team_id,
        story_hash=story.story_hash,
        story_feed_id=story.story_feed_id,
        user_id=accounts.user_id,
        text=text,
        mentions=allowed_mentions(accounts, story.story_feed_id, accounts.user_id, mentioned),
        highlight=highlight,
        created_date=now,
    )
    comment.save(force_insert=True)
    story_document = _count_comment(accounts, story, now)
    start_story_state(accounts.team)
    payload = comment_payload(comment.to_mongo().to_dict())
    team_story = site_team_story(accounts, story_document)
    announce_comment(accounts, story.story_hash, payload, team_story)
    if comment.mentions:
        from apps.team.notices import queue_mention_notices

        queue_mention_notices(
            accounts, story.story_hash, story.story_feed_id, comment.pk, comment.mentions, text
        )
    return payload, team_story


def edit_comment(accounts, document, text, mentioned):
    """The person's own comment, as seen_comment found it, given new text and mentions (allowed_mentions), in one
    update that finds it only while it is theirs and not removed. Everyone who sees the site is told. Returns (the
    comment, the story's team_story), or None when it was removed since it was found."""
    previous_mentions = set(document.get("mentions") or [])
    new_mentions = allowed_mentions(accounts, document["story_feed_id"], accounts.user_id, mentioned)
    edited = MTeamComment._get_collection().find_one_and_update(
        {"_id": document["_id"], "user_id": accounts.user_id, "removed": {"$ne": True}},
        {
            "$set": {
                "text": text,
                "mentions": new_mentions,
                "edited_date": datetime.datetime.now(),
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    if not edited:
        return None
    story_document = MTeamStory._get_collection().find_one(
        {"team_id": accounts.team_id, "story_hash": edited["story_hash"]}, STORY_PROJECTION
    )
    payload = comment_payload(edited)
    team_story = site_team_story(accounts, story_document) if story_document else {}
    announce_comment(accounts, edited["story_hash"], payload, team_story)
    added_mentions = [user_id for user_id in new_mentions if user_id not in previous_mentions]
    if added_mentions:
        from apps.team.notices import queue_mention_notices

        queue_mention_notices(
            accounts,
            edited["story_hash"],
            edited["story_feed_id"],
            edited["_id"],
            added_mentions,
            text,
        )
    return payload, team_story


def remove_comment(accounts, document):
    """A comment, as seen_comment found it, removed (REMOVAL) in one update that finds it only while it isn't, so two
    deletions at once take one off the story's count. The story's count goes down by one. Everyone who sees the site
    is told. Whether the person may remove it is the caller's to decide. Returns (the comment, the story's
    team_story), or None when it was removed already."""
    removed = MTeamComment._get_collection().find_one_and_update(
        {"_id": document["_id"], "removed": {"$ne": True}}, REMOVAL, return_document=ReturnDocument.AFTER
    )
    if not removed:
        return None
    story_document = _uncount_comments(accounts.team_id, removed["story_hash"], 1)
    payload = comment_payload(removed)
    team_story = site_team_story(accounts, story_document) if story_document else {}
    announce_comment(accounts, removed["story_hash"], payload, team_story)
    return payload, team_story


def announce_comment(accounts, story_hash, comment, team_story):
    """Tell everyone who sees the story's site in a team folder (apps/team/accounts.py state_channels) of a comment
    written, edited or removed, as team:comment:<story hash>:<the comment as JSON>, which a client holding the story
    adds to its thread or puts in place of the comment with the same id, and then of the story's team_story
    (apps/team/story_state.py announce_story_state). Nobody who doesn't see the site hears either."""
    accounts.announce_state(
        [story_hash], "team:comment:%s:%s" % (story_hash, stdlib_json.dumps(comment, separators=(",", ":")))
    )
    announce_story_state(accounts, story_hash, team_story)


def attach_threads(team_id, stories):
    """Give each story payload, of a story of a team site the person sees whose team_story counts comments, its newest
    THREAD_PAGE comments, oldest first, as team_story's comment_thread, and comment_thread_more when it has older ones,
    removed comments in their places. One query for each such story on the page, each reading at most a thread page
    and one more of its comments on the thread index (_newest), however long the thread, for the first
    PAGE_THREAD_LIMIT such stories in the page's order, so no page asks for more queries than that. A story past them
    keeps its comments count and has no comment_thread: a client asks for its thread through GET
    /team/stories/comments (thread_page) when the story is opened. Returns the user ids of the comments' writers, for
    naming those who have left the team."""
    threads = {}
    writers = set()
    for story in stories:
        story_hash = story["story_hash"]
        if story_hash not in threads:
            if len(threads) >= PAGE_THREAD_LIMIT:
                continue
            threads[story_hash] = _oldest_first(_newest(team_id, story_hash))
        thread, more = threads[story_hash]
        if not thread:
            continue
        story["team_story"]["comment_thread"] = thread
        if more:
            story["team_story"]["comment_thread_more"] = True
        writers.update(comment["user_id"] for comment in thread)
    return writers


def thread_page(accounts, story_hash, before=None):
    """(up to THREAD_PAGE comments of the team's thread of a story, oldest first, whether it has older ones) written
    before the comment before names, or its newest without before, in the order story lists give them
    (attach_threads), removed comments in their places, in one query (_newest). None when before names no comment of
    that thread. Whether the person sees the story's site is the caller's to decide."""
    anchor = None
    if before:
        anchor = seen_comment(accounts, before)
        if not anchor or anchor["story_hash"] != story_hash:
            return None
    return _oldest_first(_newest(accounts.team_id, story_hash, anchor))


def _newest(team_id, story_hash, anchor=None):
    """Up to THREAD_PAGE and one more comments of the team's thread of a story, newest first, those written before
    anchor, a comment of the thread as stored, when one is given. One query on the thread index, which holds a thread
    in this order, so it reads no more of a thread however long it is."""
    query = {"team_id": team_id, "story_hash": story_hash}
    if anchor:
        query["$or"] = [
            {"created_date": {"$lt": anchor["created_date"]}},
            {"created_date": anchor["created_date"], "_id": {"$lt": anchor["_id"]}},
        ]
    return list(
        MTeamComment._get_collection()
        .find(query, dict.fromkeys(COMMENT_FIELDS, 1))
        .sort([("created_date", -1), ("_id", -1)])
        .limit(THREAD_PAGE + 1)
        .hint(THREAD_INDEX)
    )


def _oldest_first(newest):
    """(the comments as clients draw them, oldest first, up to THREAD_PAGE of them, whether the thread has older ones)
    of what _newest read."""
    thread = [comment_payload(document) for document in reversed(newest[:THREAD_PAGE])]
    return thread, len(newest) > THREAD_PAGE


def remove_comments_of(team_id, user_id):
    """Someone whose account was deleted (apps/team/lifecycle.py end_seat_with_account): each of their comments on the
    team is removed as a deletion removes one (REMOVAL), keeping its place in its thread, and no longer counts. Each
    comment is removed in an update that finds it only while it isn't, so a deletion at the same moment counts it
    once. Returns how many were removed."""
    collection = MTeamComment._get_collection()
    removed_on = {}
    for document in collection.find(
        {"team_id": team_id, "user_id": user_id, "removed": {"$ne": True}}, {"story_hash": 1}
    ):
        if collection.update_one({"_id": document["_id"], "removed": {"$ne": True}}, REMOVAL).modified_count:
            removed_on[document["story_hash"]] = removed_on.get(document["story_hash"], 0) + 1
    for story_hash, count in removed_on.items():
        _uncount_comments(team_id, story_hash, count)
    removed = sum(removed_on.values())
    if removed:
        logging.info(
            " ---> Removed %s team comments of deleted account %s on team %s" % (removed, user_id, team_id)
        )
    return removed


def delete_team_comments(team_id):
    """Every comment of a team that has ended with its owner's account (apps/team/lifecycle.py end_team_with_owner).
    Returns how many went."""
    deleted = MTeamComment.objects(team_id=team_id).delete()
    if deleted:
        logging.info(" ---> Deleted %s team comments of team %s" % (deleted, team_id))
    return deleted


def _count_comment(accounts, story, now):
    """One more comment on the story, written now by the person: its MTeamStory made with the story's site, date and
    title if the team has none for it, its count raised and its newest comment set, in one update. Returns the
    document as STORY_PROJECTION reads it."""
    query = {"team_id": accounts.team_id, "story_hash": story.story_hash}
    update = {
        "$inc": {"comment_count": 1},
        "$set": {"last_comment_date": now, "last_comment_by": accounts.user_id, "updated_date": now},
        "$setOnInsert": {
            "story_feed_id": story.story_feed_id,
            "story_date": story.story_date,
            "story_title": (story.story_title or "")[:1024],
        },
    }
    collection = MTeamStory._get_collection()
    try:
        return collection.find_one_and_update(
            query, update, projection=STORY_PROJECTION, upsert=True, return_document=ReturnDocument.AFTER
        )
    except DuplicateKeyError:
        # story_comments.py: another first comment made the document between this update's look and its insert,
        # which Mongo 4.0 doesn't try again on its own. The document is there now, so the update finds it.
        return collection.find_one_and_update(
            query, update, projection=STORY_PROJECTION, upsert=True, return_document=ReturnDocument.AFTER
        )


def _uncount_comments(team_id, story_hash, count):
    """count fewer comments on the story, and its newest comment set again from the thread's newest that isn't
    removed, or taken away when there is none. Returns the story's MTeamStory as STORY_PROJECTION reads it, or None
    when the team keeps none for it."""
    newest = next(
        iter(
            MTeamComment._get_collection()
            .find(
                {"team_id": team_id, "story_hash": story_hash, "removed": {"$ne": True}},
                {"created_date": 1, "user_id": 1},
            )
            .sort([("created_date", -1), ("_id", -1)])
            .limit(1)
        ),
        None,
    )
    update = {"$inc": {"comment_count": -count}, "$set": {"updated_date": datetime.datetime.now()}}
    if newest:
        update["$set"].update(last_comment_date=newest["created_date"], last_comment_by=newest["user_id"])
    else:
        update["$unset"] = {"last_comment_date": True, "last_comment_by": True}
    return MTeamStory._get_collection().find_one_and_update(
        {"team_id": team_id, "story_hash": story_hash},
        update,
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )


def _recount(team_id, story_hash):
    """The story's counts set from its thread as it is: how many comments aren't removed, and the newest of them.
    Nothing when the team keeps no MTeamStory for it."""
    live = list(
        MTeamComment._get_collection()
        .find(
            {"team_id": team_id, "story_hash": story_hash, "removed": {"$ne": True}},
            {"created_date": 1, "user_id": 1},
        )
        .sort([("created_date", -1), ("_id", -1)])
    )
    update = {"$set": {"comment_count": len(live)}}
    if live:
        update["$set"].update(last_comment_date=live[0]["created_date"], last_comment_by=live[0]["user_id"])
    else:
        update["$unset"] = {"last_comment_date": True, "last_comment_by": True}
    MTeamStory._get_collection().update_one({"team_id": team_id, "story_hash": story_hash}, update)
