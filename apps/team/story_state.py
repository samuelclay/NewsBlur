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
from django.contrib.auth.models import User
from mongoengine.errors import NotUniqueError

from apps.team.models import Team
from utils import log as logging

STATUS_IN_REVIEW = "in_review"
STATUS_DONE = "done"
STATUS_IGNORED = "ignored"
# story_state.py: a story with no status is New.
STATUSES = (STATUS_IN_REVIEW, STATUS_DONE, STATUS_IGNORED)

# story_state.py: a story assigned to a teammate with a due date and a note, or handed to them from the share menu.
ASSIGN_ASSIGNED = "assigned"
ASSIGN_HANDED = "handed"
ASSIGN_KINDS = (ASSIGN_ASSIGNED, ASSIGN_HANDED)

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
    # story_state.py: {"<reaction>": [user ids]}, each reaction a word every client draws the same way.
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
)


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
    return _with_values(payload)


def site_team_story(accounts, document):
    """team_story_payload of a document of a story of a team site the person sees, as a write reads it back, with its
    site (story_feed_id): a must read's audience is counted on that site."""
    return team_story_payload(document, lambda: _audience(accounts, document))


def announce_story_state(accounts, story_hash, team_story):
    """Tell everyone who sees the story's site in a team folder (apps/team/accounts.py state_channels) the story's
    team_story after a change, as team:story:<story hash>:<team_story as JSON>, {} once nothing of it shows, so each
    client holding the story sets or clears it. A client that doesn't know the message passes over it."""
    accounts.announce_state(
        [story_hash], "team:story:%s:%s" % (story_hash, json.dumps(team_story, separators=(",", ":")))
    )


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
