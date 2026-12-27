"""A story's state on a team, beside who read it (apps/team/reads.py) and who saved it (apps/team/saves.py): who
claimed it, who it is assigned or handed to and by when, its triage status, a must read with who acknowledged it,
reactions, how many comments it has and who shared it. One document per team and story (MTeamStory), keyed by the
team's id rather than its owner's, so a hand over moves none of it and a lapse rests it. A document is made by the
first act on a story, so a story nobody acted on has none.

A story list reads the documents of its page in one query (attach), and gives each story of a team site the person
sees (apps/team/accounts.py team_feed_ids) its team_story, in every read mode, since these are acts, not reading, with
the newest comments of each story that has any in one more query for each (apps/team/story_comments.py). A team that
never acted on a story reads nothing (Team.story_state_since). Each change is told to everyone who sees the site
(announce_story_state).

What happens to them:
- A teammate who leaves, is removed or deletes their account: the stories they claimed are free and those assigned to
  them nobody's (release_teammate). Their acknowledgments, reactions, comments and shares, and the assignments they
  made, stay the team's, and story lists name them as a former teammate (team_former_readers).
- The team ends with its owner's account: every document of the team goes (delete_team_story_state).
- A site merged into another: its stories' documents move to the site it was merged into (MTeamStory.switch_feed).
- A site that leaves the team, a lapse, a narrowed folder and a hand over change nothing: a story of a site the person
  doesn't see shows nothing, and shows its state again once they see the site."""

import datetime
import json
import time

import mongoengine as mongo
import redis
import regex
from django.conf import settings
from django.contrib.auth.models import User
from mongoengine.errors import NotUniqueError
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from apps.team.models import Team, TeamActivity
from utils import log as logging

STATUS_NEW = "new"
STATUS_IN_REVIEW = "in_review"
STATUS_DONE = "done"
STATUS_IGNORED = "ignored"
# story_state.py: a story with no status is New.
STATUSES = (STATUS_IN_REVIEW, STATUS_DONE, STATUS_IGNORED)
ALLOWED_STATUSES = (STATUS_NEW,) + STATUSES
DONE_STATUSES = (STATUS_DONE, STATUS_IGNORED)

# story_state.py: the only story actions written to the Activity tab (apps/team/views.py activity).
MUST_READ_ACTION = "story_must_read"
MUST_READ_CLEARED_ACTION = "story_must_read_cleared"
MUST_READ_ACTIONS = (MUST_READ_ACTION, MUST_READ_CLEARED_ACTION)

# story_state.py: reactions accept any single Unicode emoji grapheme cluster, bounded in length and distinct keys.
MAX_REACTION_LENGTH = 32
MAX_REACTIONS = 30
EMOJI_RE = regex.compile(
    r"^(?:"
    r"(?:\p{Extended_Pictographic}|\p{Emoji_Presentation})"
    r"(?:\uFE0F|\uFE0E|\p{Emoji_Modifier})?"
    r"(?:\u200D(?:\p{Extended_Pictographic}|\p{Emoji_Presentation}|\u2640|\u2642|\u2695|\u2696|\u2708)"
    r"(?:\uFE0F|\uFE0E|\p{Emoji_Modifier})?){0,4}"
    r"|\p{Regional_Indicator}{2}"
    r"|[0-9#*]\uFE0F?\u20E3"
    r"|\U0001F3F4[\U000E0061-\U000E007A]+\U000E007F"
    r")$"
)

# story_state.py: page size for must read and other team story lists.
LIST_PAGE_SIZE = 25

# story_state.py: a story assigned to a teammate with a due date and a note, or handed to them from the share menu.
ASSIGN_ASSIGNED = "assigned"
ASSIGN_HANDED = "handed"
ASSIGN_KINDS = (ASSIGN_ASSIGNED, ASSIGN_HANDED)
ASSIGN_NOTE_LIMIT = 500

# story_state.py: the index a page of stories is read on (attach), the team's documents by story.
PAGE_INDEX = [("team_id", 1), ("story_hash", 1)]


class MTeamStory(mongo.Document):
    team_id = mongo.IntField(required=True)
    story_hash = mongo.StringField(required=True)
    story_feed_id = mongo.IntField(required=True)
    # story_state.py: copied once when the document is made, so the lists of a team's stories (assigned to someone,
    # must read, while they were away) name a story without reading it.
    story_date = mongo.DateTimeField()
    story_title = mongo.StringField(max_length=1024)
    # story_state.py: the last change to anything below.
    updated_date = mongo.DateTimeField()
    # story_state.py: who holds the story now, and since when. Absent when nobody does.
    claimed_by = mongo.IntField()
    claimed_date = mongo.DateTimeField()
    # story_state.py: who the story is assigned or handed to (assign_kind), by whom, when, by what day, with what
    # note, and when they marked it done. Absent when nobody is assigned.
    assignee_id = mongo.IntField()
    assigned_by = mongo.IntField()
    assigned_date = mongo.DateTimeField()
    due_date = mongo.DateTimeField()
    assign_note = mongo.StringField(max_length=500)
    assign_kind = mongo.StringField(choices=ASSIGN_KINDS)
    assign_done_date = mongo.DateTimeField()
    # story_state.py: True when this story came from a teammate's private site (not a team site), explicitly sent
    # to a teammate or added to the team's board (Q10). Never exposes any other story of that private site.
    private_story = mongo.BooleanField()
    # story_state.py: the story's triage status, who set it and when. Absent means New.
    status = mongo.StringField(choices=STATUSES)
    status_by = mongo.IntField()
    status_date = mongo.DateTimeField()
    # story_state.py: who flagged the story as a must read, and when. Absent when it isn't one.
    must_read_by = mongo.IntField()
    must_read_date = mongo.DateTimeField()
    # story_state.py: {"<user id>": Unix time} of who acknowledged the must read, kept when the flag is cleared, so a
    # flag set again keeps them.
    acks = mongo.DictField()
    # story_state.py: {"<emoji>": [user ids]}, any single emoji the teammates reacted with.
    reactions = mongo.DictField()
    # story_state.py: how many of the team's comments the story has, and the newest one's moment and writer.
    comment_count = mongo.IntField()
    last_comment_date = mongo.DateTimeField()
    last_comment_by = mongo.IntField()
    # story_state.py: {"<user id>": Unix time} of the teammates who shared the story to their blurblog, and the newest.
    shares = mongo.DictField()
    last_shared_date = mongo.DateTimeField()

    meta = {
        "collection": "team_stories",
        "indexes": [
            # story_state.py: a page of stories (attach), and every write to a story's state.
            {"fields": PAGE_INDEX, "unique": True, "name": "team_story"},
            # story_state.py: what changed while a teammate was away.
            {"fields": ["team_id", "-updated_date"], "name": "team_updated"},
            # story_state.py: the stories assigned to a teammate. It holds only documents with an assignee, so the server
            # uses it only for a query that names the assignee (assignee_id equal to a user id) or asks for
            # assignee_id $exists: true.
            {
                "fields": ["team_id", "assignee_id", "-assigned_date"],
                "partialFilterExpression": {"assignee_id": {"$exists": True}},
                "name": "team_assigned",
            },
            # story_state.py: the team's must reads. It holds only documents with a must_read_date, so a must read list
            # asks for must_read_date $exists: true (or a range of it) beside team_id for the server to use it.
            {
                "fields": ["team_id", "-must_read_date"],
                "partialFilterExpression": {"must_read_date": {"$exists": True}},
                "name": "team_must_read",
            },
            # story_state.py: the stories the team shared. It holds only documents with a last_shared_date, so a list of
            # shares asks for last_shared_date $exists: true (or a range of it) beside team_id for the server to use it.
            {
                "fields": ["team_id", "-last_shared_date"],
                "partialFilterExpression": {"last_shared_date": {"$exists": True}},
                "name": "team_shared",
            },
            # story_state.py: a team's documents of one site, for cleaning up and for feed merges.
            {"fields": ["team_id", "story_feed_id"], "name": "team_site"},
        ],
        "allow_inheritance": False,
        # story_state.py: so a field added later can be written in the deploy that adds it.
        "strict": False,
    }

    def __str__(self):
        return "%s:%s" % (self.team_id, self.story_hash)

    @classmethod
    def switch_feed(cls, original_feed_id, duplicate_feed_id):
        """merge_feeds (apps/rss_feeds/models.py) folds a duplicate feed into its original and deletes it. Each team's
        state of a story of the duplicate moves to the same story on the original, its site and the site part of its
        hash rewritten as a saved story's are (MStarredStory.switch_feed). Where the team keeps a document for that
        story on the original already, the original's stays as it is and the duplicate's goes, as a team's other
        records of a merged site do (apps/team/models.py TeamFeed.switch_feed). A team's documents are moved whether
        or not the site is in its folders now, since one that left keeps its state for when it comes back. The teams
        that ever acted on a story are read first (Team.story_state_since), one query, and their documents of the
        duplicate in one more, on the team and site index; a merge when no team ever acted on one reads nothing in
        Mongo. Returns how many documents moved or went."""
        # story_state.py: apps/rss_feeds/models.py imports this module inside merge_feeds_locked.
        from apps.rss_feeds.models import renew_merge_feeds_locks

        team_ids = list(Team.objects.filter(story_state_since__isnull=False).values_list("pk", flat=True))
        if not team_ids:
            return 0
        documents = list(
            cls.objects(team_id__in=team_ids, story_feed_id=duplicate_feed_id).only("story_hash").as_pymongo()
        )
        for document in documents:
            renew_merge_feeds_locks()
            story_hash = "%s:%s" % (original_feed_id, document["story_hash"].split(":", 1)[-1])
            try:
                cls.objects(pk=document["_id"]).update_one(
                    set__story_feed_id=original_feed_id, set__story_hash=story_hash
                )
            except NotUniqueError:
                cls.objects(pk=document["_id"]).delete()
        if documents:
            logging.info(
                " ---> Switched %s team story states from feed %s to %s"
                % (len(documents), duplicate_feed_id, original_feed_id)
            )
        return len(documents)


# story_state.py: what a story list reads of each document (attach), and no more.
PAYLOAD_FIELDS = (
    "story_hash",
    "claimed_by",
    "claimed_date",
    "assignee_id",
    "assigned_by",
    "assigned_date",
    "due_date",
    "assign_note",
    "assign_kind",
    "assign_done_date",
    "status",
    "status_by",
    "status_date",
    "must_read_by",
    "must_read_date",
    "acks",
    "reactions",
    "comment_count",
    "shares",
    "private_story",
)
# story_state.py: what a write reads back of an MTeamStory (site_team_story needs story_feed_id for audience).
STORY_PROJECTION = dict.fromkeys(PAYLOAD_FIELDS + ("story_feed_id",), 1)


def start_story_state(team):
    """Record on the team's row when it first acted on a story, for each write that makes or changes a document of
    it, so story lists read the team's story state from then on (attach). One UPDATE, only while the row the request
    loaded says the team hasn't started; it sets the moment only where none is set yet, so a write a moment later
    from a request that loaded the row before keeps the first moment."""
    if team.story_state_since is not None:
        return
    now = datetime.datetime.now()
    Team.objects.filter(pk=team.pk, story_state_since__isnull=True).update(story_state_since=now)
    team.story_state_since = now


def attach(accounts, stories, former_names):
    """Give each story payload of a team site the person sees, whose team keeps a document for it, team_story
    (team_story_payload), and return former_names, the names of former teammates the story list gives
    (apps/team/accounts.py attach_team_reads), with anyone a team_story names who has left the team added, as
    {user id: username}. accounts is the person's TeamAccounts. Nothing is read for a team that never acted on a
    story, which the team row the seat lookup loaded says, nor for a page with no story of a team site the person
    sees. Otherwise one query for the page, on the team and story index with a projection; the team's site map, which
    the request's cache keeps, only when a story on the page is a must read; one more query for each story on the page
    that has comments, up to a limit a page, reading at most a thread page of its newest, and a story past the limit
    keeps its comments count with no comment_thread (apps/team/story_comments.py attach_threads); and
    one query for names, only when a team_story or a comment names someone who has left. A story is seen only when the
    site its payload names and the site of its hash are both team sites the person sees, so no hash reaches a folder
    they don't see."""
    if accounts.team.story_state_since is None:
        return former_names
    seen = [
        story
        for story in stories
        if accounts.is_team_site(story["story_feed_id"]) and accounts.is_team_site(story["story_hash"])
    ]
    if not seen:
        return former_names
    story_hashes = list(dict.fromkeys(story["story_hash"] for story in seen))
    documents = (
        MTeamStory.objects(team_id=accounts.team_id, story_hash__in=story_hashes)
        .only(*PAYLOAD_FIELDS)
        .hint(PAGE_INDEX)
        .as_pymongo()
    )
    by_hash = {document["story_hash"]: document for document in documents}
    named = set()
    for story in seen:
        document = by_hash.get(story["story_hash"])
        if not document:
            continue
        team_story = team_story_payload(document, lambda story=story: _audience(accounts, story))
        if team_story:
            story["team_story"] = team_story
            named.update(_people(team_story))
    # story_state.py: the newest comments of each story that has any, in one bounded query for each such story up to
    # a limit a page, and none for a page where no story has (apps/team/story_comments.py imports this module).
    commented = [story for story in seen if story.get("team_story", {}).get("comments")]
    if commented:
        from apps.team.story_comments import attach_threads

        named.update(attach_threads(accounts.team_id, commented))
    return name_former_teammates(accounts, named, former_names)


def name_former_teammates(accounts, user_ids, former_names):
    """former_names, {user id: username} of former teammates a story list names, with those of user_ids who are no
    longer on the team added, in one query and only when there are any: an account since deleted has no name and is
    left out."""
    left = {
        user_id for user_id in user_ids if user_id not in accounts.member_ids and user_id not in former_names
    }
    if not left:
        return former_names
    former_names = dict(former_names)
    former_names.update(User.objects.filter(pk__in=sorted(left)).values_list("pk", "username"))
    return former_names


def team_story_payload(document, audience=None):
    """A document, as attach reads it, as a story payload's team_story: who claimed the story, its assignment, its
    status, its must read with who acknowledged it, first first, its reactions and how many comments it has. Each
    moment is a Unix time and the due date a day, YYYY-MM-DD. A key with no value is left out, and audience, a call
    that says how many teammates see the story's site, is asked only for a must read. Empty for a document that shows
    nothing, such as one whose must read was cleared after someone acknowledged it."""
    payload = {}
    if document.get("claimed_by"):
        payload["claimed_by"] = document["claimed_by"]
        payload["claimed_at"] = _unix(document.get("claimed_date"))
    if document.get("assignee_id"):
        payload.update(
            assignee=document["assignee_id"],
            assigned_by=document.get("assigned_by"),
            assigned_at=_unix(document.get("assigned_date")),
            due=_day(document.get("due_date")),
            note=document.get("assign_note"),
            handed=document.get("assign_kind") == ASSIGN_HANDED,
            assign_done_at=_unix(document.get("assign_done_date")),
        )
    if document.get("status"):
        payload.update(
            status=document["status"],
            status_by=document.get("status_by"),
            status_at=_unix(document.get("status_date")),
        )
    if document.get("must_read_by"):
        acks = sorted(
            ([int(user_id), at] for user_id, at in (document.get("acks") or {}).items()),
            key=lambda ack: (ack[1], ack[0]),
        )
        payload["must_read"] = _with_values(
            {
                "by": document["must_read_by"],
                "at": _unix(document.get("must_read_date")),
                "acks": acks,
                "audience": audience() if audience else None,
            }
        )
    payload["reactions"] = {
        reaction: list(user_ids)
        for reaction, user_ids in (document.get("reactions") or {}).items()
        if user_ids
    }
    if document.get("comment_count"):
        payload["comments"] = document["comment_count"]
    if document.get("shares"):
        payload["shares"] = sorted(
            ([int(user_id), at] for user_id, at in document["shares"].items()),
            key=lambda share: (-share[1], share[0]),
        )
    if document.get("private_story"):
        payload["private_story"] = True
    return _with_values(payload)


def site_team_story(accounts, document):
    """team_story_payload of a document of a story of a team site the person sees, as a write reads it back, with its
    site (story_feed_id): a must read's audience is counted on that site."""
    return team_story_payload(document, lambda: _audience(accounts, document))


def announce_story_state(accounts, story_hash, team_story, private_story=False):
    """Tell everyone who sees the story's site in a team folder (apps/team/accounts.py state_channels) the story's
    team_story after a change, as team:story:<story hash>:<team_story as JSON>, {} once nothing of it shows, so each
    client holding the story sets or clears it. For a private_story explicitly sent to the team (Q10), announces to
    active teammates. A client that doesn't know the message passes over it."""
    message = "team:story:%s:%s" % (story_hash, json.dumps(team_story, separators=(",", ":")))
    if private_story:
        ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
        for username in accounts.member_names.values():
            ps.publish(username, message)
        return
    accounts.announce_state([story_hash], message)


def release_teammate(team_id, user_id):
    """Someone no longer on the team, whose seat ended (apps/team/lifecycle.py clear_team_from_account) or whose
    account was deleted (end_seat_with_account): the stories they claimed are free to claim, and the stories assigned
    or handed to them are nobody's, in two updates, each on an index that starts with the team. What they did stays the
    team's: their acknowledgments, reactions, comments and shares, and the assignments they made. Returns how many
    claims and how many assignments went."""
    claims = MTeamStory.objects(team_id=team_id, claimed_by=user_id).update(
        unset__claimed_by=True, unset__claimed_date=True
    )
    assignments = MTeamStory.objects(team_id=team_id, assignee_id=user_id).update(
        unset__assignee_id=True,
        unset__assigned_by=True,
        unset__assigned_date=True,
        unset__due_date=True,
        unset__assign_note=True,
        unset__assign_kind=True,
        unset__assign_done_date=True,
    )
    if claims or assignments:
        logging.info(
            " ---> Released %s claims and %s assignments of %s on team %s"
            % (claims, assignments, user_id, team_id)
        )
    return claims, assignments


def delete_team_story_state(team_id):
    """Every document of a team that has ended with its owner's account (apps/team/lifecycle.py end_team_with_owner).
    Returns how many went."""
    deleted = MTeamStory.objects(team_id=team_id).delete()
    if deleted:
        logging.info(" ---> Deleted %s team story states of team %s" % (deleted, team_id))
    return deleted


def _audience(accounts, story):
    """How many teammates see the story's site in a team folder (apps/team/folders.py team_site_map viewers)."""
    return len(accounts.site_map()["viewers"].get(story["story_feed_id"], ()))


def _people(team_story):
    """The user ids a team_story names."""
    people = {team_story.get(field) for field in ("claimed_by", "assignee", "assigned_by", "status_by")}
    must_read = team_story.get("must_read", {})
    people.add(must_read.get("by"))
    people.update(user_id for user_id, _ in must_read.get("acks", ()))
    for user_ids in team_story.get("reactions", {}).values():
        people.update(user_ids)
    people.update(user_id for user_id, _ in team_story.get("shares", ()))
    people.discard(None)
    return people


def _unix(moment):
    """A moment the server's clock wrote (datetime.datetime.now()) as a Unix time, as apps/team/folders.py reads its
    moments, or None."""
    return int(time.mktime(moment.timetuple())) if moment else None


def _day(moment):
    return moment.strftime("%Y-%m-%d") if moment else None


def _with_values(payload):
    """The payload without the keys that hold no value: None, an empty string, list or dict."""
    return {key: value for key, value in payload.items() if value is not None and value not in ("", [], {})}


def _story_insert(story):
    """Fields copied once onto a new MTeamStory document on upsert."""
    return {
        "story_feed_id": story.story_feed_id,
        "story_date": story.story_date,
        "story_title": (story.story_title or "")[:1024],
    }


def _upsert_story(team_id, story, update):
    """Upsert an MTeamStory for (team_id, story) with $setOnInsert for its copied fields, retrying once on a
    concurrent first-insert DuplicateKeyError (Mongo 4.0 does not retry unique upserts automatically)."""
    query = {"team_id": team_id, "story_hash": story.story_hash}
    full_update = dict(update)
    full_update.setdefault("$setOnInsert", {}).update(_story_insert(story))
    collection = MTeamStory._get_collection()
    try:
        return collection.find_one_and_update(
            query, full_update, projection=STORY_PROJECTION, upsert=True, return_document=ReturnDocument.AFTER
        )
    except DuplicateKeyError:
        return collection.find_one_and_update(
            query, full_update, projection=STORY_PROJECTION, upsert=True, return_document=ReturnDocument.AFTER
        )


def clean_reaction(value):
    """Validate a single emoji reaction string (any Unicode emoji grapheme cluster, safe as a Mongo field name).
    Returns (cleaned, None) or (None, 'bad_reaction')."""
    text = (value or "").strip()
    if (
        not text
        or len(text) > MAX_REACTION_LENGTH
        or "." in text
        or text.startswith("$")
        or "\x00" in text
        or not EMOJI_RE.match(text)
        or len(regex.findall(r"\X", text)) != 1
    ):
        return None, "bad_reaction"
    return text, None


def claim_story(accounts, story, take=False):
    """Claim a team story for accounts.user_id. Unless take is True, refuses with ('claimed', holder_id) if another
    teammate currently holds it. Returns (team_story, None) or (None, ('claimed', holder_id))."""
    now = datetime.datetime.now()
    collection = MTeamStory._get_collection()
    update = {
        "$set": {
            "claimed_by": accounts.user_id,
            "claimed_date": now,
            "updated_date": now,
        }
    }
    if take:
        document = _upsert_story(accounts.team_id, story, update)
    else:
        open_query = {
            "team_id": accounts.team_id,
            "story_hash": story.story_hash,
            "$or": [
                {"claimed_by": {"$exists": False}},
                {"claimed_by": None},
                {"claimed_by": accounts.user_id},
            ],
        }
        full_update = dict(update, **{"$setOnInsert": _story_insert(story)})
        try:
            document = collection.find_one_and_update(
                open_query,
                full_update,
                projection=STORY_PROJECTION,
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            document = collection.find_one_and_update(
                open_query,
                update,
                projection=STORY_PROJECTION,
                return_document=ReturnDocument.AFTER,
            )
        if document is None:
            existing = collection.find_one(
                {"team_id": accounts.team_id, "story_hash": story.story_hash}, {"claimed_by": 1}
            )
            if existing and existing.get("claimed_by") and existing["claimed_by"] != accounts.user_id:
                return None, ("claimed", existing["claimed_by"])
            document = _upsert_story(accounts.team_id, story, update)
    start_story_state(accounts.team)
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story.story_hash, team_story)
    from apps.team.api_keys import queue_automation_hooks
    from apps.team.models import TeamAutomationHook

    queue_automation_hooks(
        accounts.team_id,
        TeamAutomationHook.EVENT_STORY_CLAIMED,
        {
            "story_hash": story.story_hash,
            "feed_id": story.story_feed_id,
            "story_title": (story.story_title or "")[:300],
            "claimed_by": accounts.user_id,
            "claimed_by_username": accounts.user.username,
        },
        dedup_key="claimed:%s:%s" % (story.story_hash, accounts.user_id),
    )
    return team_story, None


def release_story(accounts, story_hash):
    """Release the claim on story_hash. A teammate may release their own claim; the owner and managers may release
    anyone's. Returns (team_story, None) or (None, reason) ('not_claimed' or 'not_yours')."""
    collection = MTeamStory._get_collection()
    existing = collection.find_one({"team_id": accounts.team_id, "story_hash": story_hash}, {"claimed_by": 1})
    if not existing or not existing.get("claimed_by"):
        return None, "not_claimed"
    if existing["claimed_by"] != accounts.user_id and not accounts.seat.is_manager:
        return None, "not_yours"
    query = {"team_id": accounts.team_id, "story_hash": story_hash, "claimed_by": {"$exists": True}}
    if not accounts.seat.is_manager:
        query["claimed_by"] = accounts.user_id
    document = collection.find_one_and_update(
        query,
        {
            "$unset": {"claimed_by": True, "claimed_date": True},
            "$set": {"updated_date": datetime.datetime.now()},
        },
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        return None, "not_claimed"
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story_hash, team_story)
    return team_story, None


def mark_team_story_read(accounts, story_hash):
    """Mark one team story read for accounts, following the story's folder read mode (apps/reader/views.py
    mark_story_hashes_as_read): shared marks it read for the whole team on the owner's read state and records the
    reader's receipt; read receipts marks it read for this teammate only and records their receipt; personal marks it
    read for this teammate only and tells nobody else."""
    from apps.reader.models import RUserStory, RUserUnreadStory
    from apps.social.models import MSocialSubscription

    feed_id = story_hash.split(":")[0]
    read_user_id = accounts.read_user_id(story_hash)
    rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = rsh.pipeline()
    pipeline.sismember("RS:%s" % read_user_id, story_hash)
    pipeline.sismember("RS:%s:%s" % (read_user_id, feed_id), story_hash)
    in_global, in_feed = pipeline.execute()

    if in_global and in_feed:
        if accounts.records_reads(story_hash):
            accounts.note_reading([story_hash])
        accounts.record_reads([story_hash], last_read=False)
        return False

    accounts.note_reading()
    feed_ids, friend_ids = RUserStory.mark_story_hashes_read(
        accounts.user_id, [story_hash], username=accounts.user.username, accounts=accounts
    )
    read_profile = accounts.user.profile if read_user_id == accounts.user_id else accounts.owner.profile
    if read_profile.is_archive:
        RUserUnreadStory.mark_read(read_user_id, [story_hash])

    ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
    if friend_ids:
        for socialsub in MSocialSubscription.objects.filter(
            user_id=accounts.user_id, subscription_user_id__in=friend_ids
        ):
            if not socialsub.needs_unread_recalc:
                socialsub.needs_unread_recalc = True
                socialsub.save()
            ps.publish(accounts.user.username, "social:%s" % socialsub.subscription_user_id)

    for marked_feed_id in feed_ids:
        usersub = accounts.marking_subscription(marked_feed_id)
        if usersub:
            usersub.last_read_date = datetime.datetime.now()
            if not usersub.needs_unread_recalc:
                usersub.needs_unread_recalc = True
                usersub.save(update_fields=["needs_unread_recalc", "last_read_date"])
            else:
                usersub.save(update_fields=["last_read_date"])
            for channel in accounts.read_channels([marked_feed_id]):
                ps.publish(channel, "feed:%s" % marked_feed_id)

    for channel in accounts.read_channels([story_hash]):
        ps.publish(channel, "story:invalidate:%s" % story_hash)
    return True


def set_status(accounts, story, status):
    """Set a team story's triage status (new, in_review, done, ignored). Setting 'new' clears status without creating
    a document for an untouched story. Setting 'done' or 'ignored' also marks the story read per the folder's read
    mode (mark_team_story_read). Returns team_story."""
    now = datetime.datetime.now()
    if status == STATUS_NEW:
        document = MTeamStory._get_collection().find_one_and_update(
            {"team_id": accounts.team_id, "story_hash": story.story_hash},
            {
                "$unset": {"status": True, "status_by": True, "status_date": True},
                "$set": {"updated_date": now},
            },
            projection=STORY_PROJECTION,
            return_document=ReturnDocument.AFTER,
        )
        if document is None:
            return {}
        team_story = site_team_story(accounts, document)
        announce_story_state(accounts, story.story_hash, team_story)
        return team_story

    document = _upsert_story(
        accounts.team_id,
        story,
        {
            "$set": {
                "status": status,
                "status_by": accounts.user_id,
                "status_date": now,
                "updated_date": now,
            }
        },
    )
    start_story_state(accounts.team)
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story.story_hash, team_story)
    if status in DONE_STATUSES:
        mark_team_story_read(accounts, story.story_hash)
    return team_story


def set_must_read(accounts, story, on):
    """Flag or clear a story as must read (owner and managers only, checked by the caller). Flagging auto-acknowledges
    the flagger (keeping any earlier acknowledgment timestamp) and logs TeamActivity story_must_read once on the
    transition; clearing unsets must_read_by/must_read_date, keeps existing acks, and logs story_must_read_cleared.
    Returns (team_story, changed)."""
    from apps.rss_feeds.models import Feed

    now = datetime.datetime.now()
    collection = MTeamStory._get_collection()
    if on:
        unflagged_query = {
            "team_id": accounts.team_id,
            "story_hash": story.story_hash,
            "must_read_by": {"$exists": False},
        }
        update = {
            "$set": {
                "must_read_by": accounts.user_id,
                "must_read_date": now,
                "updated_date": now,
            }
        }
        full_update = dict(update, **{"$setOnInsert": _story_insert(story)})
        try:
            document = collection.find_one_and_update(
                unflagged_query,
                full_update,
                projection=STORY_PROJECTION,
                upsert=True,
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError:
            document = collection.find_one_and_update(
                unflagged_query,
                update,
                projection=STORY_PROJECTION,
                return_document=ReturnDocument.AFTER,
            )
        if document is None:
            existing = collection.find_one(
                {"team_id": accounts.team_id, "story_hash": story.story_hash}, STORY_PROJECTION
            )
            return (site_team_story(accounts, existing) if existing else {}), False
        # story_state.py: the flagger counts as having got it, keeping an earlier timestamp if they acked before.
        if str(accounts.user_id) not in (document.get("acks") or {}):
            document = collection.find_one_and_update(
                {"team_id": accounts.team_id, "story_hash": story.story_hash},
                {"$set": {"acks.%s" % accounts.user_id: _unix(now)}},
                projection=STORY_PROJECTION,
                return_document=ReturnDocument.AFTER,
            )
        start_story_state(accounts.team)
        feed_title = (
            Feed.objects.filter(pk=story.story_feed_id).values_list("feed_title", flat=True).first() or ""
        )
        TeamActivity.log(
            accounts.team,
            accounts.user,
            MUST_READ_ACTION,
            story_hash=story.story_hash,
            feed_id=story.story_feed_id,
            story_title=(story.story_title or "")[:200],
            feed_title=feed_title[:200],
        )
        team_story = site_team_story(accounts, document)
        announce_story_state(accounts, story.story_hash, team_story)
        from apps.team.notices import queue_must_read_notices

        queue_must_read_notices(accounts, story, flagged_at=_unix(now))
        from apps.team.api_keys import queue_automation_hooks
        from apps.team.models import TeamAutomationHook

        queue_automation_hooks(
            accounts.team_id,
            TeamAutomationHook.EVENT_STORY_FLAGGED,
            {
                "story_hash": story.story_hash,
                "feed_id": story.story_feed_id,
                "story_title": (story.story_title or "")[:300],
                "flagged_by": accounts.user_id,
                "flagged_by_username": accounts.user.username,
            },
            dedup_key="flagged:%s" % story.story_hash,
        )
        return team_story, True

    document = collection.find_one_and_update(
        {"team_id": accounts.team_id, "story_hash": story.story_hash, "must_read_by": {"$exists": True}},
        {
            "$unset": {"must_read_by": True, "must_read_date": True},
            "$set": {"updated_date": now},
        },
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        existing = collection.find_one(
            {"team_id": accounts.team_id, "story_hash": story.story_hash}, STORY_PROJECTION
        )
        return (site_team_story(accounts, existing) if existing else {}), False
    feed_title = (
        Feed.objects.filter(pk=story.story_feed_id).values_list("feed_title", flat=True).first() or ""
    )
    TeamActivity.log(
        accounts.team,
        accounts.user,
        MUST_READ_CLEARED_ACTION,
        story_hash=story.story_hash,
        feed_id=story.story_feed_id,
        story_title=(story.story_title or "")[:200],
        feed_title=feed_title[:200],
    )
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story.story_hash, team_story)
    return team_story, True


def acknowledge_story(accounts, story_hash):
    """Record the person's explicit acknowledgment ("Got it") on a must read story, preserving any earlier
    acknowledgment timestamp. Returns (team_story, None) or (None, 'not_must_read')."""
    now = datetime.datetime.now()
    ack_field = "acks.%s" % accounts.user_id
    collection = MTeamStory._get_collection()
    document = collection.find_one_and_update(
        {
            "team_id": accounts.team_id,
            "story_hash": story_hash,
            "must_read_by": {"$exists": True},
            ack_field: {"$exists": False},
        },
        {"$set": {ack_field: _unix(now), "updated_date": now}},
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is not None:
        team_story = site_team_story(accounts, document)
        announce_story_state(accounts, story_hash, team_story)
        return team_story, None

    existing = collection.find_one({"team_id": accounts.team_id, "story_hash": story_hash}, STORY_PROJECTION)
    if not existing or not existing.get("must_read_by"):
        return None, "not_must_read"
    return site_team_story(accounts, existing), None


def react_story(accounts, story, reaction, on):
    """Add or remove the person's emoji reaction on a team story. Enforces at most MAX_REACTIONS distinct emojis per
    story when adding a new reaction key, and cleans up empty keys on removal. Returns (team_story, None) or
    (None, 'too_many_reactions')."""
    now = datetime.datetime.now()
    field = "reactions.%s" % reaction
    collection = MTeamStory._get_collection()
    if on:
        existing = collection.find_one(
            {"team_id": accounts.team_id, "story_hash": story.story_hash}, {"reactions": 1}
        )
        if existing:
            active = {key for key, users in (existing.get("reactions") or {}).items() if users}
            if reaction not in active and len(active) >= MAX_REACTIONS:
                return None, "too_many_reactions"
        document = _upsert_story(
            accounts.team_id,
            story,
            {"$addToSet": {field: accounts.user_id}, "$set": {"updated_date": now}},
        )
        start_story_state(accounts.team)
        team_story = site_team_story(accounts, document)
        announce_story_state(accounts, story.story_hash, team_story)
        return team_story, None

    document = collection.find_one_and_update(
        {"team_id": accounts.team_id, "story_hash": story.story_hash},
        {"$pull": {field: accounts.user_id}, "$set": {"updated_date": now}},
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        return {}, None
    if not (document.get("reactions") or {}).get(reaction):
        collection.update_one(
            {"team_id": accounts.team_id, "story_hash": story.story_hash, field: []},
            {"$unset": {field: True}},
        )
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story.story_hash, team_story)
    return team_story, None


def folder_feed_ids(accounts, folder_id):
    """The feed ids inside a visible team folder (including its visible subfolders) from accounts.overlay_data, or
    None when folder_id does not name a team folder the person sees."""
    from apps.team.folders import tree_feed_ids

    data = accounts.overlay_data
    entry = next((folder for folder in data["folders"] if folder["id"] == folder_id), None)
    if entry is None:
        return None
    subtree = data["tree"]
    for part in entry["path"]:
        next_tree = None
        for item in subtree:
            if isinstance(item, dict) and part in item:
                next_tree = item[part]
                break
        if next_tree is None:
            return set()
        subtree = next_tree
    return set(tree_feed_ids(subtree))


def format_team_stories(accounts, story_hashes):
    """Format a page of stories on team sites the person sees as NewsBlur story payloads, preserving the order of
    story_hashes, with read_status, starred metadata, team_reads, team_story and former_names."""
    from apps.rss_feeds.models import Feed, MStory
    from apps.team.saves import saved_stories
    from utils.story_functions import format_story_link_date__long, format_story_link_date__short
    from vendor.timezones.utilities import localtime_for_timezone

    ordered_hashes = list(dict.fromkeys(story_hashes))
    if not ordered_hashes:
        return [], {}
    mstories = list(MStory.objects(story_hash__in=ordered_hashes))
    by_hash = {story.story_hash: story for story in mstories}
    ordered_mstories = [by_hash[story_hash] for story_hash in ordered_hashes if story_hash in by_hash]
    if not ordered_mstories:
        return [], {}
    stories = Feed.format_stories(ordered_mstories)

    user = accounts.user
    now = datetime.datetime.now()
    nowtz = localtime_for_timezone(now, user.profile.timezone)

    # story_state.py: read_status for each story from its site's read state in one Redis round trip.
    rsh = redis.Redis(connection_pool=settings.REDIS_STORY_HASH_POOL)
    pipeline = rsh.pipeline()
    page_hashes = [story["story_hash"] for story in stories]
    for story_hash in page_hashes:
        pipeline.sismember("RS:%s" % accounts.read_user_id(story_hash), story_hash)
    read_hashes = {story_hash for story_hash, is_read in zip(page_hashes, pipeline.execute()) if is_read}

    saves = saved_stories(user)
    starred_docs = list(saves.objects(story_hash__in=page_hashes))
    starred_by_hash = {doc.story_hash: doc for doc in starred_docs}
    saved_by = saves.saved_by([doc for doc in starred_docs if getattr(doc, "team_id", None)])
    highlighted_by = saves.highlighted_by([doc for doc in starred_docs if getattr(doc, "team_id", None)])
    notes_by = saves.notes_by([doc for doc in starred_docs if getattr(doc, "team_id", None)])

    for story in stories:
        story_hash = story["story_hash"]
        story["read_status"] = 1 if story_hash in read_hashes else 0
        story_date = localtime_for_timezone(story["story_date"], user.profile.timezone)
        story["short_parsed_date"] = format_story_link_date__short(story_date, nowtz)
        story["long_parsed_date"] = format_story_link_date__long(story_date, nowtz)
        story["intelligence"] = {"feed": 0, "author": 0, "tags": 0, "title": 0}
        story["score"] = 0
        starred = starred_by_hash.get(story_hash)
        if starred:
            story["starred"] = True
            starred_date = localtime_for_timezone(starred.starred_date, user.profile.timezone)
            story["starred_date"] = format_story_link_date__long(starred_date, now)
            story["starred_timestamp"] = int(starred_date.timestamp())
            story["user_tags"] = starred.user_tags
            story["user_notes"] = starred.user_notes
            story["highlights"] = starred.highlights

    saves.attach_saved_by(stories, saved_by)
    former_names = saves.attach_highlighted_by(stories, highlighted_by, {})
    former_names = saves.attach_notes_by(stories, notes_by, former_names)
    read_former = accounts.attach_team_reads(stories)
    if read_former:
        former_names = dict(former_names, **read_former)
    former_names = accounts.attach_team_stories(stories, former_names)
    return stories, former_names


def must_read_stories(accounts, folder_id=None, page=1, limit=LIST_PAGE_SIZE):
    """The must read stories of the sites the person sees (narrowed to folder_id when given), unacknowledged first
    (newest must_read_date first within each group). Returns (stories, former_names, unacknowledged_count,
    total_count, has_more), or None when folder_id is not a team folder the person sees."""
    if folder_id is not None:
        feed_ids = folder_feed_ids(accounts, folder_id)
        if feed_ids is None:
            return None
    else:
        feed_ids = set(accounts.team_feed_ids)
    if not feed_ids or accounts.team.story_state_since is None:
        return [], {}, 0, 0, False

    docs = list(
        MTeamStory._get_collection()
        .find(
            {
                "team_id": accounts.team_id,
                "must_read_date": {"$exists": True},
                "story_feed_id": {"$in": sorted(feed_ids)},
            },
            {"story_hash": 1, "must_read_date": 1, "acks": 1},
        )
        .sort([("must_read_date", -1)])
    )
    user_key = str(accounts.user_id)
    unacked = [doc for doc in docs if user_key not in (doc.get("acks") or {})]
    acked = [doc for doc in docs if user_key in (doc.get("acks") or {})]
    ordered = unacked + acked

    page = max(int(page or 1), 1)
    offset = (page - 1) * limit
    page_docs = ordered[offset : offset + limit]
    has_more = len(ordered) > offset + limit
    stories, former_names = format_team_stories(accounts, [doc["story_hash"] for doc in page_docs])
    return stories, former_names, len(unacked), len(ordered), has_more


def clean_due(value):
    """Parse an optional YYYY-MM-DD due date string. Returns (datetime or None, None) or (None, 'bad_due')."""
    text = (value or "").strip()
    if not text:
        return None, None
    try:
        parsed = datetime.datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        return None, "bad_due"
    return parsed, None


def clean_assign_note(value):
    """Trim and bound an optional assignment/send note. Returns (str or None, None) or (None, 'note_too_long')."""
    text = (value or "").strip()
    if len(text) > ASSIGN_NOTE_LIMIT:
        return None, "note_too_long"
    return text or None, None


def assign_story(accounts, story, assignee_id, due=None, note=None, handed=False, private_story=False):
    """Assign or hand a story (team site or caller's private site per Q10) to an active teammate. On a team site the
    assignee must see the site; on a private site any active teammate is allowed. Replaces any prior assignment and
    clears assign_done_date. Queues a team notice for the assignee. Returns (team_story, None) or (None, reason).
    """
    if private_story:
        if assignee_id not in accounts.member_ids:
            return None, "not_viewer"
    else:
        viewers = set(accounts.site_map()["viewers"].get(story.story_feed_id, ()))
        if assignee_id not in viewers:
            return None, "not_viewer"

    now = datetime.datetime.now()
    kind = ASSIGN_HANDED if handed else ASSIGN_ASSIGNED
    to_set = {
        "assignee_id": assignee_id,
        "assigned_by": accounts.user_id,
        "assigned_date": now,
        "assign_kind": kind,
        "updated_date": now,
    }
    to_unset = {"assign_done_date": True}
    if due is not None:
        to_set["due_date"] = due
    else:
        to_unset["due_date"] = True
    if note:
        to_set["assign_note"] = note
    else:
        to_unset["assign_note"] = True
    if private_story:
        to_set["private_story"] = True

    document = _upsert_story(accounts.team_id, story, {"$set": to_set, "$unset": to_unset})
    start_story_state(accounts.team)
    team_story = team_story_payload(document) if private_story else site_team_story(accounts, document)
    announce_story_state(accounts, story.story_hash, team_story, private_story=private_story)

    from apps.team.notices import KIND_ASSIGNED, KIND_HANDED, queue_assignment_notice

    queue_assignment_notice(
        accounts,
        story.story_hash,
        story.story_feed_id,
        assignee_id,
        kind=KIND_HANDED if handed else KIND_ASSIGNED,
        note=note or "",
        due=_day(due),
        private_story=private_story,
    )
    return team_story, None


def unassign_story(accounts, story_hash, private_story=False):
    """Clear the assignment on story_hash. Returns (team_story, None) or (None, 'not_assigned')."""
    document = MTeamStory._get_collection().find_one_and_update(
        {"team_id": accounts.team_id, "story_hash": story_hash, "assignee_id": {"$exists": True}},
        {
            "$unset": {
                "assignee_id": True,
                "assigned_by": True,
                "assigned_date": True,
                "due_date": True,
                "assign_note": True,
                "assign_kind": True,
                "assign_done_date": True,
            },
            "$set": {"updated_date": datetime.datetime.now()},
        },
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        return None, "not_assigned"
    is_private = bool(private_story or document.get("private_story"))
    team_story = team_story_payload(document) if is_private else site_team_story(accounts, document)
    announce_story_state(accounts, story_hash, team_story, private_story=is_private)
    return team_story, None


def set_assignment_done(accounts, story_hash, done=True, private_story=False):
    """Mark an assigned/handed story done (or reopen it when done=False). Returns (team_story, None) or
    (None, 'not_assigned')."""
    now = datetime.datetime.now()
    update = {"$set": {"updated_date": now}}
    if done:
        update["$set"]["assign_done_date"] = now
    else:
        update["$unset"] = {"assign_done_date": True}
    document = MTeamStory._get_collection().find_one_and_update(
        {"team_id": accounts.team_id, "story_hash": story_hash, "assignee_id": {"$exists": True}},
        update,
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        return None, "not_assigned"
    is_private = bool(private_story or document.get("private_story"))
    team_story = team_story_payload(document) if is_private else site_team_story(accounts, document)
    announce_story_state(accounts, story_hash, team_story, private_story=is_private)
    return team_story, None


def assigned_stories(accounts, page=1, include_done=False, limit=LIST_PAGE_SIZE):
    """Stories assigned or handed to accounts.user_id on sites they see OR private stories explicitly sent to them
    (Q10), newest assigned first. Open (assign_done_date absent) by default unless include_done=True. Returns
    (stories, former_names, feeds, total_count, has_more)."""
    from apps.rss_feeds.models import Feed

    if accounts.team.story_state_since is None:
        return [], {}, {}, 0, False

    query = {"team_id": accounts.team_id, "assignee_id": accounts.user_id}
    if not include_done:
        query["assign_done_date"] = {"$exists": False}

    docs = list(MTeamStory._get_collection().find(query, STORY_PROJECTION).sort([("assigned_date", -1)]))
    visible_docs = [
        doc for doc in docs if doc.get("private_story") or doc["story_feed_id"] in accounts.team_feed_ids
    ]

    page = max(int(page or 1), 1)
    offset = (page - 1) * limit
    page_docs = visible_docs[offset : offset + limit]
    has_more = len(visible_docs) > offset + limit
    stories, former_names = format_team_stories(accounts, [doc["story_hash"] for doc in page_docs])

    # story_state.py: attach team_story and canonical feed info for any private_story (not in accounts.team_feed_ids).
    private_by_hash = {doc["story_hash"]: doc for doc in page_docs if doc.get("private_story")}
    extra_feed_ids = set()
    named = set()
    for story in stories:
        private_doc = private_by_hash.get(story["story_hash"])
        if private_doc and "team_story" not in story:
            team_story = team_story_payload(private_doc)
            if team_story:
                story["team_story"] = team_story
                named.update(_people(team_story))
        if story["story_feed_id"] not in accounts.team_feed_ids:
            extra_feed_ids.add(story["story_feed_id"])
    if named:
        former_names = name_former_teammates(accounts, named, former_names)
    feeds = {}
    if extra_feed_ids:
        feeds = {
            str(feed.pk): feed.canonical(include_favicon=False)
            for feed in Feed.objects.filter(pk__in=sorted(extra_feed_ids))
        }
    return stories, former_names, feeds, len(visible_docs), has_more


def record_team_share(user, story):
    """Record that a teammate shared a story of a team site they see to their blurblog (apps/social/views.py
    mark_story_as_shared, apps/api/views.py share_story). Zero cost for accounts on no team or private sites.
    """
    from apps.team.accounts import site_accounts

    accounts = site_accounts(user)
    if accounts.team_id is None or not accounts.is_team_site(story.story_feed_id):
        return
    if not accounts.is_team_site(story.story_hash):
        return
    now = datetime.datetime.now()
    document = _upsert_story(
        accounts.team_id,
        story,
        {
            "$set": {
                "shares.%s" % accounts.user_id: _unix(now),
                "last_shared_date": now,
                "updated_date": now,
            }
        },
    )
    start_story_state(accounts.team)
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story.story_hash, team_story)


def remove_team_share(user, story_hash, feed_id=None):
    """Remove a teammate's share record when they unshare a story (apps/social/views.py mark_story_as_unshared).
    Unsets last_shared_date when no sharers remain so the story leaves the team_shared list and index."""
    from apps.team.accounts import site_accounts

    accounts = site_accounts(user)
    if accounts.team_id is None:
        return
    target_feed = feed_id if feed_id is not None else story_hash
    if not accounts.is_team_site(target_feed) or not accounts.is_team_site(story_hash):
        return
    collection = MTeamStory._get_collection()
    now = datetime.datetime.now()
    document = collection.find_one_and_update(
        {"team_id": accounts.team_id, "story_hash": story_hash},
        {
            "$unset": {"shares.%s" % accounts.user_id: True},
            "$set": {"updated_date": now},
        },
        projection=STORY_PROJECTION,
        return_document=ReturnDocument.AFTER,
    )
    if document is None:
        return
    remaining = document.get("shares") or {}
    if remaining:
        latest_ts = max(remaining.values())
        collection.update_one(
            {"team_id": accounts.team_id, "story_hash": story_hash},
            {"$set": {"last_shared_date": datetime.datetime.fromtimestamp(latest_ts)}},
        )
    else:
        collection.update_one(
            {"team_id": accounts.team_id, "story_hash": story_hash},
            {"$unset": {"shares": True, "last_shared_date": True}},
        )
        document.pop("shares", None)
    team_story = site_team_story(accounts, document)
    announce_story_state(accounts, story_hash, team_story)


def team_shared_stories(accounts, page=1, limit=LIST_PAGE_SIZE):
    """The team blurblog ("Shared by the team", Q11 A): private in-app list for teammates only of stories on visible
    team sites that teammates shared, newest shared first. Includes each sharer's blurblog comment and blurblog link
    ONLY when their MSocialProfile is public (not private). Returns (stories, former_names, total_count, has_more).
    """
    from apps.social.models import MSharedStory, MSocialProfile

    if accounts.team.story_state_since is None or not accounts.team_feed_ids:
        return [], {}, 0, False

    docs = list(
        MTeamStory._get_collection()
        .find(
            {
                "team_id": accounts.team_id,
                "last_shared_date": {"$exists": True},
                "story_feed_id": {"$in": sorted(accounts.team_feed_ids)},
            },
            {"story_hash": 1, "shares": 1, "last_shared_date": 1},
        )
        .sort([("last_shared_date", -1)])
    )
    docs = [doc for doc in docs if doc.get("shares")]

    page = max(int(page or 1), 1)
    offset = (page - 1) * limit
    page_docs = docs[offset : offset + limit]
    has_more = len(docs) > offset + limit
    if not page_docs:
        return [], {}, len(docs), has_more

    page_hashes = [doc["story_hash"] for doc in page_docs]
    stories, former_names = format_team_stories(accounts, page_hashes)

    # story_state.py: fetch sharers' MSocialProfile and MSharedStory comments in two bulk queries for the page.
    sharer_ids = sorted({int(uid) for doc in page_docs for uid in (doc.get("shares") or {}).keys()})
    profiles = {profile.user_id: profile for profile in MSocialProfile.objects(user_id__in=sharer_ids)}
    shared_by_key = {
        (shared.story_hash, shared.user_id): shared
        for shared in MSharedStory.objects(user_id__in=sharer_ids, story_hash__in=page_hashes).only(
            "story_hash", "user_id", "comments", "shared_date"
        )
    }
    shares_by_hash = {doc["story_hash"]: doc.get("shares") or {} for doc in page_docs}

    for story in stories:
        raw_shares = shares_by_hash.get(story["story_hash"], {})
        entries = []
        for uid_str, at in sorted(raw_shares.items(), key=lambda item: (-item[1], int(item[0]))):
            uid = int(uid_str)
            profile = profiles.get(uid)
            is_private_blurblog = bool(profile and profile.private)
            entry = {"user_id": uid, "at": at}
            if not is_private_blurblog:
                shared = shared_by_key.get((story["story_hash"], uid))
                if shared and (shared.comments or "").strip():
                    entry["comments"] = shared.comments
                if profile and profile.blurblog_url:
                    entry["blurblog_url"] = profile.blurblog_url
            entries.append(entry)
        story["team_shares"] = entries

    return stories, former_names, len(docs), has_more
