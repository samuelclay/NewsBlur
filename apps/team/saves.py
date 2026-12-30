"""A story saved on a team site is saved for the team. A team is its owner's account (apps/team/accounts.py), so the
team's save of a story is one MStarredStory on the owner's account, marked with the team it was saved for (team_id)
and the teammate who saved it (saved_by), whoever on the team saves it. Its tags, highlights and notes are the team's,
and unsaving it unsaves it for the team, whoever saved it.

Why a field on the save rather than the date its site joined the team: the owner's account holds both the team's
saves and the owner's own, and only the field tells them apart. A save the owner made before the site joined the team
has none and stays the owner's alone; one made since by anyone on the team has it. A site can leave a team and join it
again, so no date of joining could say which saves were made while it was the team's.

A teammate sees their own saves and, on the team sites in the team folders they see, the team's. A save of their own
on a team site, made before the site joined the team, stays theirs alone, and where the team has also saved that
story they see their own. The owner sees every save on their account, the team's among them. A site that leaves the
team leaves its team saves on the owner's account, where the owner keeps them and nobody else sees them; they are the
team's again if the site comes back. Nothing of the team's saves is kept on a teammate's account, so a teammate who
leaves takes none with them.

A save of the team's is that story's alone. The owner's account holds one save of a story guid, and two sites can carry
stories with the same guid, so when the owner's account holds a save of a guid that is not the team's save of the
story being saved, the owner's own from before or another site's story the team saved, a teammate's save of it is
kept on their own account and the owner's is refused (apps/reader/views.py _mark_story_as_starred).

A teammate's saved counts, the team's saves they see added to their own, are kept between requests (team_counts), so a
feed list that comes after no change reads one cache entry where it would count the team's saves again.

A save may name the highlights and tags it adds and removes (SaveChanges) where a client that predates them sends whole
lists, so teammates changing one save of the team's at the same moment keep each other's changes (merge_changes); a
person's own save changes by them too. The team's save names who made each of its highlights (highlighted_by,
highlight_makers), and the story lists that carry its highlights carry their makers (attach_highlighted_by). A
person's own save names no maker.

An account on no team, and the owner reading their own account, run exactly the queries they ran before."""

import datetime
import hashlib
import random
import secrets

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.template.defaultfilters import slugify
from django.utils.translation import gettext
from mongoengine.queryset import NotUniqueError
from mongoengine.queryset.visitor import Q

from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts, MStory
from apps.social.models import MActivity
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import feed_id_of, site_accounts
from apps.team.story_state import _unix, name_former_teammates
from utils import log as logging

# saves.py: where a User's request keeps its SavedStories (saved_stories).
SAVES_MEMO = "_saved_stories"
# saves.py: how many highlights a save has, as an aggregation expression; a save from before highlights has none.
HIGHLIGHT_COUNT = {"$size": {"$ifNull": ["$highlights", []]}}
# saves.py: how long a teammate's count of the team's saves is kept (SavedStories.team_counts), and how long the
# version of the team's saves it was counted at is kept (team_saves_changed). A version outlives every count made at
# it, so a version that has lapsed is never taken for the one a kept count was made at.
TEAM_COUNTS_SECONDS = 60 * 60 * 24
SAVES_VERSION_SECONDS = 60 * 60 * 24 * 30
# saves.py: raised whenever what a kept count holds changes shape or meaning, so no copy an older release kept is read.
TEAM_COUNTS_FORMAT = 2
# saves.py: what a save by address keeps of a team save of its story made a moment before its own
# (SavedStories.save_for_team): all of it, as IFTTT leaves a story already saved, or its highlights, as the bookmarklet
# replaces only tags and notes.
KEEP_SAVE = "save"
KEEP_HIGHLIGHTS = "highlights"
# saves.py: how many of a site's newest stored stories a save by address reads to find the story whose permalink is
# its address (stored_story_at). The stories are found by the site and date index, so the lookup reads no more than
# these however many stories the site has kept, and a story older than them is saved by address as the person's own.
ADDRESS_LOOKUP_STORIES = 500
# saves.py: each list field of a save, with the arguments a save of the team's names what it adds to it and removes
# from it with (SaveChanges). A list argument arrives as its name or its name with [] (posted_list).
CHANGE_ARGUMENTS = (
    ("highlights", "add_highlights", "remove_highlights"),
    ("user_tags", "add_user_tags", "remove_user_tags"),
)
# saves.py: how many times a save that names its changes is written to the team's save, each from the save as it is
# then, when other requests keep changing its highlights or tags between this one reading it and writing it
# (SavedStories.merge_changes).
MERGE_ATTEMPTS = 5
# saves.py: how many characters of the SHA-1 of a highlight's text it is named by in highlighted_by (highlight_key).
HIGHLIGHT_KEY_LENGTH = 12


def saves_version_key(team_id):
    return "team:saves:version:%s" % team_id


def team_counts_key(team_id, owner_id, folders_version, user_id, own_on_team):
    """The key a teammate's count of the team's saves is kept under, naming what it was counted from: the team and its
    owner, whose account holds the team's saves; the version of the team's folders, which settles the team sites the
    person sees (apps/team/folders.py overlay_data is kept under the same version); the person; and own_on_team,
    their own saves on those sites, settled by how many each of the sites holds."""
    return "team:saves:counts:v%s:%s:%s:%s:%s:%s" % (
        TEAM_COUNTS_FORMAT,
        team_id,
        owner_id,
        folders_version or 0,
        user_id,
        own_on_team,
    )


def board_counts_key(team_id, owner_id, folders_version, user_id):
    """Cache key for the team board counts alone (used for the owner or a teammate whose counts() didn't run)."""
    return "team:saves:board:v%s:%s:%s:%s:%s" % (
        TEAM_COUNTS_FORMAT,
        team_id,
        owner_id,
        folders_version or 0,
        user_id,
    )


def team_saves_changed(team_id):
    """Retire every teammate's kept count of this team's saves after a change to them: one cache write, of a new
    version of the team's saves. Made once the change is written, so a count made before it is never served after.
    """
    cache.set(saves_version_key(team_id), secrets.token_hex(8), SAVES_VERSION_SECONDS)


def highlight_key(text):
    """The key a highlight's maker is kept under in a team save's highlighted_by: the first HIGHLIGHT_KEY_LENGTH
    characters of the SHA-1 of its text, so the same text always has the same key, and hexadecimal, which Mongo takes as
    a field name where the text itself may hold a dot or start with a dollar sign."""
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:HIGHLIGHT_KEY_LENGTH]


def highlight_makers(highlights_before, highlights, makers, maker_id):
    """A team save's highlighted_by once its highlights go from highlights_before to highlights: each highlight that
    stays keeps the maker makers names for it, each that appears is made by maker_id, who sent it, and each that goes
    takes its maker with it. None when no highlight it holds has a maker, so the save keeps no empty map."""
    before = set(highlights_before)
    named = {}
    for text in highlights:
        key = highlight_key(text)
        if text not in before:
            named[key] = maker_id
        elif key in makers:
            named[key] = makers[key]
    return named or None


def posted_list(post, name):
    """A list argument of a request, which arrives as its name or its name with []."""
    return post.getlist(name) or post.getlist("%s[]" % name)


class SaveChanges:
    """What a save changes when it names the highlights and tags it adds and removes with any of add_highlights[],
    remove_highlights[], add_user_tags[] and remove_user_tags[] (apps/reader/views.py _mark_story_as_starred), whichever
    save the server makes it, the team's or the person's own. A field it names additions or removals for changes by
    exactly those, from what the save holds (for the team's, when they are written, SavedStories.merge_changes; for a
    person's own, as the request reads it, values_for), and its whole list (highlights[], user_tags[]) is ignored. A
    field it names none for keeps what it holds, unless the request sends its whole list, which replaces it, and the
    note likewise: replaced when the request sends user_notes, kept when it doesn't. A save naming none of them sends
    whole lists, as every client did before these arguments, and they replace the save's."""

    def __init__(self, merges, replaces):
        # saves.py: {field: (added, removed)} of the fields the request names changes for, and {field: what replaces
        # it} of the whole lists and note it sends beside them.
        self.merges = merges
        self.replaces = replaces

    @classmethod
    def from_request(cls, post):
        """The changes a save request names, or None when it names none.

        A note-only request (sending `user_notes` without any `user_tags` or `highlights` parameters)
        is also treated as a partial update so editing a note never wipes existing tags or highlights."""
        merges = {}
        for field, add_argument, remove_argument in CHANGE_ARGUMENTS:
            added, removed = posted_list(post, add_argument), posted_list(post, remove_argument)
            if added or removed:
                merges[field] = (added, removed)
        replaces = {
            field: posted_list(post, field)
            for field, _, _ in CHANGE_ARGUMENTS
            if field not in merges and (field in post or "%s[]" % field in post)
        }
        if not merges:
            if "user_notes" in post and not replaces:
                return cls({}, {"user_notes": post.get("user_notes")})
            return None
        if "user_notes" in post:
            replaces["user_notes"] = post.get("user_notes")
        return cls(merges, replaces)

    def applied(self, held):
        """{field: what it holds once these changes are made} of each field they change, from held, {field: what the
        save holds}, where a list field holding nothing is []. Removals go first and additions follow in the order sent,
        each once: one the field holds already stays where it is, and one both removed and added stays."""
        after = dict(self.replaces)
        for field, (added, removed) in self.merges.items():
            kept = [value for value in held.get(field) or [] if value not in removed]
            after[field] = kept + [value for value in dict.fromkeys(added) if value not in kept]
        return after

    def values_for(self, save):
        """(tags, highlights, notes) of a save once these changes are made to it as it is stored, or of a first save
        made with them when save is None, as they change a save holding nothing. A field they name nothing for keeps
        what the save holds."""
        held = {"user_tags": [], "highlights": [], "user_notes": None}
        if save is not None:
            held = {
                "user_tags": list(save.user_tags or []),
                "highlights": list(save.highlights or []),
                "user_notes": save.user_notes,
            }
        made = dict(held, **self.applied(held))
        return made["user_tags"], made["highlights"], made["user_notes"]


def saved_stories(user):
    """The saved stories this User sees (SavedStories), kept by the instance for the rest of its request."""
    saves = getattr(user, SAVES_MEMO, None)
    if saves is None:
        saves = SavedStories(site_accounts(user))
        setattr(user, SAVES_MEMO, saves)
    return saves


class SavedStories:
    """One request's view of a person's saved stories: their own, and for a teammate the team's on the team sites
    they see (accounts, apps/team/accounts.py)."""

    def __init__(self, accounts):
        self.accounts = accounts
        self.user_id = accounts.user_id
        self.team_id = accounts.team_id
        self.owner_id = accounts.owner_id
        # saves.py: whether the person sees saves kept on another account, the team's on the owner's.
        self.through_team = accounts.through_owner
        self._own_on_team = {}
        self._board_counts = None

    def team_sites(self, filters):
        """The team sites the person sees that a query's story_feed_id or story_feed_id__in leaves, sorted, or every
        one they see when it names no site. None of them for a person who sees no saves but their own."""
        if not self.through_team:
            return []
        visible = self.accounts.team_feed_ids
        if "story_feed_id" in filters:
            site = feed_id_of(filters["story_feed_id"])
            return [site] if site in visible else []
        if "story_feed_id__in" in filters:
            return sorted({feed_id_of(site) for site in filters["story_feed_id__in"]} & visible)
        return sorted(visible)

    def own_hashes_on(self, team_sites):
        """The stories of these team sites the person saved on their own account, from before each site joined the
        team: one query, once a request for the same sites."""
        key = tuple(team_sites)
        if key not in self._own_on_team:
            self._own_on_team[key] = sorted(
                MStarredStory.objects(user_id=self.user_id, story_feed_id__in=team_sites).scalar("story_hash")
            )
        return self._own_on_team[key]

    def team_saves(self, team_sites, distinct=False):
        """A Q naming the team's saves on these team sites, and with distinct only those of stories the person has
        not saved on their own account as well, so each story is listed once, with the person's own save."""
        team = Q(user_id=self.owner_id, team_id=self.team_id, story_feed_id__in=team_sites)
        if distinct:
            own = self.own_hashes_on(team_sites)
            if own:
                team &= Q(story_hash__nin=own)
        return team

    def board_query(self):
        """A Q naming every save on the team's board that the person sees: team saves on team sites they see, plus
        private-site stories explicitly added to the team board (Q10). Never includes any personal save (team_id
        absent) or any team save on a site in a hidden folder."""
        team_sites = sorted(self.accounts.team_feed_ids)
        base = Q(user_id=self.owner_id, team_id=self.team_id)
        if team_sites:
            return base & (Q(story_feed_id__in=team_sites) | Q(team_board_private=True))
        return base & Q(team_board_private=True)

    def board_objects(self, **filters):
        """MStarredStory queryset for the team board alone (GET /reader/starred_stories?team=1)."""
        if not self.team_id:
            return MStarredStory.objects(user_id=-1)
        return MStarredStory.objects(self.board_query(), **filters)

    def whose(self, team_sites=None, distinct=True):
        """A Q naming every save the person sees on these team sites, or on all of them, and of their own, for a query
        that takes one, as MStarredStory.find_stories does. None for a person who sees only their own."""
        if not self.through_team:
            return None
        team_sites = sorted(self.accounts.team_feed_ids) if team_sites is None else team_sites
        return Q(user_id=self.user_id) | self.team_saves(team_sites, distinct)

    def objects(self, distinct=False, **filters):
        """MStarredStory.objects(user_id=<the person>, **filters), and for a teammate the team's saves on the team sites
        they see beside their own: exactly that query when the filters leave no team site. distinct leaves out the
        team's save of a story the person saved on their own account, for a list that pages."""
        team_sites = self.team_sites(filters)
        if not team_sites:
            return MStarredStory.objects(user_id=self.user_id, **filters)
        return MStarredStory.objects(self.whose(team_sites, distinct), **filters)

    def by_hash(self, saves):
        """{story hash: save} of saves, the person's own save of a story ahead of the team's."""
        found = {}
        for save in saves:
            if save.story_hash not in found or save.user_id == self.user_id:
                found[save.story_hash] = save
        return found

    def saved_by(self, saves):
        """{story hash: {"user_id", "username"}} of who saved each of these saves that is the team's, for story payloads
        to name them (team_saved_by). Nothing is read for an account on no team; a teammate who has since left is
        named with one query."""
        if not self.team_id:
            return {}
        saver_ids = {
            save.story_hash: save.saved_by
            for save in saves
            if getattr(save, "team_id", None) == self.team_id
            and save.saved_by
            and save.user_id == self.owner_id
        }
        if not saver_ids:
            return {}
        names = dict(self.accounts.member_names)
        former_ids = sorted(set(saver_ids.values()) - set(names))
        if former_ids:
            names.update(User.objects.filter(pk__in=former_ids).values_list("pk", "username"))
        return {
            story_hash: {"user_id": saver_id, "username": names[saver_id]}
            for story_hash, saver_id in saver_ids.items()
            if saver_id in names
        }

    def team_saves_for(self, stories, board_only=False):
        """The team's saves of these story payloads, read for them: for the saved story list, whose payloads are made
        before anything asks who saved them or made their highlights (saved_by, highlighted_by). One query for an
        account on a team, none otherwise."""
        if not self.team_id or not stories:
            return []
        story_hashes = [story["story_hash"] for story in stories]
        if board_only:
            return list(MStarredStory.objects(self.board_query(), story_hash__in=story_hashes))
        team_sites = sorted(self.accounts.team_feed_ids)
        if not team_sites:
            return []
        team = self.team_saves(team_sites, distinct=self.through_team)
        return list(MStarredStory.objects(team, story_hash__in=story_hashes))

    @staticmethod
    def attach_saved_by(stories, saved_by):
        """Give each story payload the team saved team_saved_by, who saved it ({"user_id", "username"})."""
        for story in stories:
            if story["story_hash"] in saved_by:
                story["team_saved_by"] = saved_by[story["story_hash"]]

    def highlighted_by(self, saves):
        """{story hash: the save's highlighted_by} of the team's saves among these that name who made any of their
        highlights, for story payloads (attach_highlighted_by), read from the saves the story list loaded. Nothing for
        an account on no team."""
        if not self.team_id:
            return {}
        return {
            save.story_hash: dict(save.highlighted_by)
            for save in saves
            if getattr(save, "team_id", None) == self.team_id
            and save.user_id == self.owner_id
            and getattr(save, "highlighted_by", None)
        }

    def attach_highlighted_by(self, stories, highlighted_by, former_names):
        """Give each story payload whose team save names who made its highlights (highlighted_by, {story hash: the
        save's highlighted_by}) a highlighted_by of its own, {highlight text: the user id of its maker} of each
        highlight the payload carries whose maker the save names, and return former_names, {user id: username} of the
        former teammates the story list names (team_former_readers), with each maker who has left the team added
        (apps/team/story_state.py name_former_teammates). Nothing is read for an account on no team or a page without
        such a save, and one query for names only when a maker has left."""
        if not highlighted_by:
            return former_names
        makers = set()
        for story in stories:
            named = highlighted_by.get(story["story_hash"])
            if not named:
                continue
            made_by = {
                text: named[highlight_key(text)]
                for text in story.get("highlights") or []
                if highlight_key(text) in named
            }
            if made_by:
                story["highlighted_by"] = made_by
                makers.update(made_by.values())
        return name_former_teammates(self.accounts, makers, former_names)

    def notes_by(self, saves):
        """{story hash: {"user_id", "at"}} of who last edited user_notes on each team save among these that has a
        non-empty note and a recorded editor. Nothing for an account on no team."""
        if not self.team_id:
            return {}
        named = {}
        for save in saves:
            if (
                getattr(save, "team_id", None) == self.team_id
                and save.user_id == self.owner_id
                and getattr(save, "notes_by", None)
                and (save.user_notes or "").strip()
            ):
                entry = {"user_id": save.notes_by}
                at = _unix(getattr(save, "notes_date", None))
                if at is not None:
                    entry["at"] = at
                named[save.story_hash] = entry
        return named

    def attach_notes_by(self, stories, notes_by, former_names):
        """Give each story payload whose team save names who last edited its note team_notes_by ({"user_id", "at"}),
        and fold any former teammate editor into former_names (team_former_readers). Zero queries when no note names
        a former teammate."""
        if not notes_by:
            return former_names
        editors = set()
        for story in stories:
            info = notes_by.get(story["story_hash"])
            if info and (story.get("user_notes") or "").strip():
                story["team_notes_by"] = info
                editors.add(info["user_id"])
        return name_former_teammates(self.accounts, editors, former_names)

    def counts(self, own_counts, own_total):
        """(starred_counts, starred_count) the person sees, from their own (MStarredStoryCounts.user_counts): for a
        teammate the team's saves on the team sites they see added to the total, each tag, each site and the
        highlights (team_counts); nothing for anyone else.
        """
        if not self.through_team:
            return own_counts, own_total
        team = self.team_counts(own_counts)
        if not team["total"]:
            return own_counts, own_total

        merged = {}
        for count in own_counts:
            merged[self._count_key(count)] = dict(count)

        def add(key, amount, **entry):
            if key in merged:
                merged[key]["count"] += amount
            else:
                merged[key] = dict(
                    {
                        "tag": None,
                        "is_highlights": None,
                        "feed_address": None,
                        "active": True,
                        "feed_id": None,
                    },
                    count=amount,
                    **entry,
                )

        add(("total",), team["total"], feed_address=self._feed_address(""))
        for feed_id, count in team["feeds"].items():
            add(("feed", feed_id), count, feed_id=feed_id)
        for tag, count in team["tags"].items():
            if tag:
                add(("tag", tag), count, tag=tag, feed_address=self._feed_address(tag))
        if team["highlights"]:
            add(
                ("highlights",),
                team["highlights"],
                is_highlights=True,
                feed_address=self._feed_address("_highlights"),
            )
        counts = sorted(
            merged.values(),
            key=lambda count: (0 if count.get("is_highlights") else 1, (count.get("tag", "") or "").lower()),
        )
        return counts, (own_total or 0) + team["total"]

    def team_counts(self, own_counts):
        """The team's saves on the team sites the person sees, {"total", "feeds", "tags", "highlights"} with each of
        those by site and by tag, each save counted once and never one of a story the person saved on their own account
        as well. own_counts are the person's own (MStarredStoryCounts.user_counts), which their request reads anyway.

        Kept in the cache under a key of what it was counted from (team_counts_key), the person's own saves on the
        team sites among it as their own counts of those sites give them, and beside it the version of the team's
        saves it was counted at, which every change to the team's saves replaces (team_saves_changed). Served while
        that version is the version now: one cache read of both, made before anything is counted, so a change
        written while counting retires what was counted. Counted again, with one Mongo query for the person's own
        saves on the team sites and one aggregation, when anything changed or the kept count has lapsed.

        The person's own saves going replace that version too (unsaves_done, own_saves_removed): their counts by site
        name which of the team's saves the count leaves out only by how many, so one of their own saves on a site
        going and another coming would leave the key as it was. A save of their own made on a team site is never of
        a story the team has saved, since it is made there only when the owner's account holds the story's guid
        otherwise (save_to_team) and the owner's account keeps one save of a guid, so their own saves coming change
        nothing the count leaves out, and write nothing."""
        team_sites = self.accounts.team_feed_ids
        own_on_team = sorted(
            (count["feed_id"], count["count"]) for count in own_counts if count["feed_id"] in team_sites
        )
        key = team_counts_key(
            self.team_id,
            self.owner_id,
            self.accounts.team.folders_version,
            self.user_id,
            hashlib.sha1(repr(own_on_team).encode("utf-8")).hexdigest()[:16] if own_on_team else "none",
        )
        version_key = saves_version_key(self.team_id)
        kept = cache.get_many([version_key, key])
        version = kept.get(version_key)
        counted = kept.get(key)
        if counted is not None and counted["version"] == version:
            self._board_counts = counted["board"]
            return counted["counts"]
        team, board = self._count_team_saves()
        self._board_counts = board
        cache.set(key, {"version": version, "counts": team, "board": board}, TEAM_COUNTS_SECONDS)
        return team

    def _board_match(self):
        team_sites = sorted(self.accounts.team_feed_ids)
        base = {"user_id": self.owner_id, "team_id": self.team_id}
        if team_sites:
            base["$or"] = [{"story_feed_id": {"$in": team_sites}}, {"team_board_private": True}]
        else:
            base["team_board_private"] = True
        return base

    def _count_team_saves(self):
        team_sites = sorted(self.accounts.team_feed_ids)
        own = self.own_hashes_on(team_sites) if team_sites else []
        merged_filter = {"story_feed_id": {"$in": team_sites}}
        if own:
            merged_filter["story_hash"] = {"$nin": own}
        facets = list(
            MStarredStory._get_collection().aggregate(
                [
                    {"$match": self._board_match()},
                    {
                        "$facet": {
                            "total": [{"$match": merged_filter}, {"$count": "count"}],
                            "feeds": [
                                {"$match": merged_filter},
                                {"$group": {"_id": "$story_feed_id", "count": {"$sum": 1}}},
                            ],
                            "tags": [
                                {"$match": merged_filter},
                                {"$unwind": "$user_tags"},
                                {"$group": {"_id": "$user_tags", "count": {"$sum": 1}}},
                            ],
                            "highlights": [
                                {"$match": merged_filter},
                                {
                                    "$group": {
                                        "_id": None,
                                        "count": {"$sum": {"$cond": [{"$gt": [HIGHLIGHT_COUNT, 0]}, 1, 0]}},
                                    }
                                },
                            ],
                            "board_total": [{"$count": "count"}],
                            "board_tags": [
                                {"$unwind": "$user_tags"},
                                {"$group": {"_id": "$user_tags", "count": {"$sum": 1}}},
                            ],
                            "board_highlights": [
                                {
                                    "$group": {
                                        "_id": None,
                                        "count": {"$sum": {"$cond": [{"$gt": [HIGHLIGHT_COUNT, 0]}, 1, 0]}},
                                    }
                                }
                            ],
                        }
                    },
                ]
            )
        )[0]
        merged = {
            "total": facets["total"][0]["count"] if facets["total"] else 0,
            "feeds": {feed["_id"]: feed["count"] for feed in facets["feeds"]},
            "tags": {tag["_id"]: tag["count"] for tag in facets["tags"]},
            "highlights": facets["highlights"][0]["count"] if facets["highlights"] else 0,
        }
        board = {
            "total": facets["board_total"][0]["count"] if facets["board_total"] else 0,
            "tags": {tag["_id"]: tag["count"] for tag in facets["board_tags"]},
            "highlights": facets["board_highlights"][0]["count"] if facets["board_highlights"] else 0,
        }
        return merged, board

    def _count_board_saves(self):
        facets = list(
            MStarredStory._get_collection().aggregate(
                [
                    {"$match": self._board_match()},
                    {
                        "$facet": {
                            "total": [{"$count": "count"}],
                            "tags": [
                                {"$unwind": "$user_tags"},
                                {"$group": {"_id": "$user_tags", "count": {"$sum": 1}}},
                            ],
                            "highlights": [
                                {
                                    "$group": {
                                        "_id": None,
                                        "count": {"$sum": {"$cond": [{"$gt": [HIGHLIGHT_COUNT, 0]}, 1, 0]}},
                                    }
                                }
                            ],
                        }
                    },
                ]
            )
        )[0]
        return {
            "total": facets["total"][0]["count"] if facets["total"] else 0,
            "tags": {tag["_id"]: tag["count"] for tag in facets["tags"]},
            "highlights": facets["highlights"][0]["count"] if facets["highlights"] else 0,
        }

    def board_counts(self):
        """Cached counts of the team board for this seat ({total, tags, highlights}), reusing _board_counts computed
        by team_counts() in the same request when available (zero extra queries for teammates)."""
        if not self.team_id:
            return {"total": 0, "tags": {}, "highlights": 0}
        if self._board_counts is not None:
            return self._board_counts
        key = board_counts_key(self.team_id, self.owner_id, self.accounts.team.folders_version, self.user_id)
        version_key = saves_version_key(self.team_id)
        kept = cache.get_many([version_key, key])
        version = kept.get(version_key)
        counted = kept.get(key)
        if counted is not None and counted["version"] == version:
            self._board_counts = counted["board"]
            return self._board_counts
        board = self._count_board_saves()
        self._board_counts = board
        cache.set(key, {"version": version, "board": board}, TEAM_COUNTS_SECONDS)
        return board

    def team_saved_payload(self):
        """Feed-list and board payload: {total, tags: [{tag, count}], highlights}, tags sorted by count desc then
        name. Returns None for an account on no team."""
        if not self.team_id:
            return None
        board = self.board_counts()
        return {
            "total": board["total"],
            "tags": [
                {"tag": tag, "count": count}
                for tag, count in sorted(board["tags"].items(), key=lambda item: (-item[1], item[0].lower()))
            ],
            "highlights": board["highlights"],
        }

    def _announce_board(self, feed_id, message, private_story=False):
        if private_story:
            import redis

            ps = redis.Redis(connection_pool=settings.REDIS_PUBSUB_POOL)
            for username in self.accounts.member_names.values():
                ps.publish(username, message)
            return
        self.accounts.announce_state([feed_id], message)

    def add_to_board(
        self, request, story, user_tags=None, user_notes=None, highlights=None, private_story=False
    ):
        """Add or update a story on the team's board, supporting both visible team sites and a teammate's private
        site (Q10, stored with team_board_private=True). Returns (answer_dict, reason_or_None)."""
        user_tags = [tag.strip() for tag in (user_tags or []) if tag and tag.strip()]
        highlights = list(highlights or [])
        user_notes = (user_notes or "").strip() or None
        if not private_story:
            target = self.save_to_team(story)
            if target is None:
                return None, "conflict"
            team_save = target[0]
            values = save_values(story, user_tags, highlights, user_notes)
            answer, _, _ = self.save_for_team(
                request, story, values, user_tags, user_notes, highlights, team_save
            )
            if answer is None or answer.get("code") != 1:
                return None, "conflict"
            return {"code": 1, "team_saved": self.team_saved_payload()}, None

        actor = self.accounts.user
        held = MStarredStory.objects(user_id=self.owner_id, story_guid=story.story_guid).first()
        if held is not None:
            if not self.is_team_save_of(held, story):
                return None, "conflict"
            changes = SaveChanges(
                {"user_tags": (user_tags, []), "highlights": (highlights, [])},
                {"user_notes": user_notes} if user_notes is not None else {},
            )
            merged = self.merge_changes(held, changes, actor.pk)
            if merged is None:
                return None, "conflict"
            before, after = merged
            MStarredStoryCounts.adjust_highlights_count(
                self.owner_id, before["highlights"], after["highlights"]
            )
            for tag in set(after["user_tags"]) - set(before["user_tags"]):
                MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=1)
            for tag in set(before["user_tags"]) - set(after["user_tags"]):
                MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=-1)
            team_saves_changed(self.team_id)
            self._board_counts = None
            self._announce_board(
                story.story_feed_id, "story:starred:%s" % story.story_hash, private_story=True
            )
            return {"code": 1, "team_saved": self.team_saved_payload()}, None

        values = save_values(story, user_tags, highlights, user_notes)
        params = dict(values, story_guid=story.story_guid, user_id=self.owner_id)
        params.update(
            team_id=self.team_id,
            saved_by=actor.pk,
            team_board_private=True,
            highlighted_by=highlight_makers([], highlights, {}, actor.pk),
        )
        if user_notes:
            params["notes_by"] = actor.pk
            params["notes_date"] = datetime.datetime.now()
        params.pop("story_latest_content_z", None)
        try:
            MStarredStory.objects.create(**params)
        except NotUniqueError:
            return None, "conflict"
        MStarredStoryCounts.adjust_highlights_count(self.owner_id, [], highlights)
        for tag in user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=1)
        MStarredStoryCounts.adjust_count(self.owner_id, feed_id=story.story_feed_id, amount=1)
        MStarredStoryCounts.count_for_user(self.owner_id, total_only=True)
        team_saves_changed(self.team_id)
        self._board_counts = None
        self._announce_board(story.story_feed_id, "story:starred:%s" % story.story_hash, private_story=True)
        return {"code": 1, "team_saved": self.team_saved_payload()}, None

    def remove_from_board(self, request, story_hash):
        """Remove a team save (team site or private board save) from the team's board. Returns True if removed."""
        if not self.team_id:
            return False
        if self.accounts.is_team_site(feed_id_of(story_hash)):
            removed = self.unsave_for_team(request, story_hash)
            if removed:
                team_saves_changed(self.team_id)
                self._board_counts = None
            return removed
        team_save = MStarredStory.objects(
            user_id=self.owner_id,
            team_id=self.team_id,
            story_hash=story_hash,
            team_board_private=True,
        ).first()
        if not team_save:
            return False
        user_tags = team_save.user_tags or []
        feed_id = team_save.story_feed_id
        team_save.user_id = 0
        try:
            team_save.save()
        except NotUniqueError:
            team_save.delete()
        MStarredStoryCounts.adjust_count(self.owner_id, feed_id=feed_id, amount=-1)
        for tag in user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=-1)
        MStarredStoryCounts.schedule_count_tags_for_user(self.owner_id)
        MStarredStoryCounts.count_for_user(self.owner_id, total_only=True)
        team_saves_changed(self.team_id)
        self._board_counts = None
        self._announce_board(feed_id, "story:unstarred:%s" % story_hash, private_story=True)
        return True

    def move_board_card(self, request, story_hash, from_tag=None, to_tag=None):
        """Move a story card between Kanban tag columns on the team board by removing from_tag and adding to_tag in
        one atomic merge_changes update. Returns (payload, None) or (None, 'not_found')."""
        if not self.team_id:
            return None, "not_found"
        team_save = MStarredStory.objects(self.board_query(), story_hash=story_hash).first()
        if not team_save:
            return None, "not_found"
        add_tags = [to_tag.strip()] if to_tag and to_tag.strip() else []
        remove_tags = [from_tag.strip()] if from_tag and from_tag.strip() else []
        changes = SaveChanges({"user_tags": (add_tags, remove_tags)}, {})
        merged = self.merge_changes(team_save, changes, self.user_id)
        if merged is None:
            return None, "not_found"
        before, after = merged
        for tag in set(after["user_tags"]) - set(before["user_tags"]):
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=1)
        for tag in set(before["user_tags"]) - set(after["user_tags"]):
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=-1)
        team_saves_changed(self.team_id)
        self._board_counts = None
        self._announce_board(
            team_save.story_feed_id,
            "story:starred:%s" % story_hash,
            private_story=bool(getattr(team_save, "team_board_private", False)),
        )
        return {"code": 1, "user_tags": after["user_tags"], "team_saved": self.team_saved_payload()}, None

    def feed_count(self, starred_counts, tag_slug):
        """The count among starred_counts (counts) whose feed address names this tag slug, a tag's or the
        Highlights', as the MStarredStoryCounts row the saved stories feed reads (apps/reader/views.py
        starred_stories_rss_feed_tag), or None when nothing the person sees has that address."""
        if tag_slug == "_highlights":
            for count in starred_counts:
                if count["is_highlights"]:
                    return MStarredStoryCounts(
                        user_id=self.user_id,
                        tag=count["tag"],
                        is_highlights=True,
                        slug="_highlights",
                        count=count["count"],
                    )
            return None
        highlights_fallback = None
        for count in starred_counts:
            address = count["feed_address"]
            if count["is_highlights"]:
                highlights_fallback = count
                continue
            if count["tag"] and address and address.rsplit("/", 1)[-1] == tag_slug:
                return MStarredStoryCounts(
                    user_id=self.user_id,
                    tag=count["tag"],
                    is_highlights=count["is_highlights"],
                    slug=tag_slug,
                    count=count["count"],
                )
        if tag_slug == "highlights" and highlights_fallback is not None:
            return MStarredStoryCounts(
                user_id=self.user_id,
                tag=highlights_fallback["tag"],
                is_highlights=True,
                slug="_highlights",
                count=highlights_fallback["count"],
            )
        return None

    def account_saves_changed(self):
        """After saves on the person's own account were changed many at once, a tag renamed or removed
        (apps/reader/views.py rename_starred_tag, delete_starred_tag): the team's owner holds the team's saves on their
        account, so the teammates' kept counts are retired, one cache write. Renaming or removing a tag changes no
        teammate's own saves, only their tags, which their kept count doesn't hold (team_counts), so nothing is
        written for anyone else."""
        if self.team_id and self.user_id == self.owner_id:
            team_saves_changed(self.team_id)

    def own_saves_removed(self):
        """After saves on the person's own account were removed many at once (apps/profile/views.py
        delete_starred_stories): the team's owner holds the team's saves on their account, and a teammate's kept count
        leaves out the team's saves of stories they had saved themselves, so for either every teammate's kept count is
        retired, one cache write (team_counts). Nothing is written for anyone else."""
        if self.team_id and (self.user_id == self.owner_id or self.through_team):
            team_saves_changed(self.team_id)

    def unsaves_done(self, team_saves_unsaved, own_feed_ids):
        """After an unsave request's saves are gone (apps/reader/views.py _mark_story_as_unstarred): every teammate's
        kept count of the team's saves is retired, one cache write made once every save it unsaved is gone, when it
        unsaved any of the team's saves, or any save of the person's own on a team site they see (team_counts).
        own_feed_ids are the sites of the person's own saves it unsaved. Nothing is written for anyone else.
        """
        if team_saves_unsaved or (
            self.through_team and any(self.accounts.is_team_site(feed_id) for feed_id in own_feed_ids)
        ):
            team_saves_changed(self.team_id)

    @staticmethod
    def _count_key(count):
        if count["tag"]:
            return ("tag", count["tag"])
        if count["feed_id"]:
            return ("feed", count["feed_id"])
        if count["is_highlights"]:
            return ("highlights",)
        return ("total",)

    def _feed_address(self, tag):
        """The address of the person's saved stories feed for a tag, as MStarredStoryCounts.rss_url makes it."""
        return "%s/reader/starred_rss/%s/%s/%s" % (
            settings.NEWSBLUR_URL,
            self.user_id,
            self.accounts.user.profile.secret_token,
            slugify(tag),
        )

    def save_to_team(self, story):
        """Where the person's save of this story goes: None for their own account, as every save has gone, or
        (the team's save of it, or None when there is none yet) when the save is the team's. A save is the team's on a
        team site they see, unless they saved this story on their own account already, or the owner's account holds
        a save of its guid that is not the team's save of this story: the owner's own from before the site joined the
        team, or the team's save of another site's story with the same guid. The owner's account holds one save of a
        guid, and that one stays what it is, so a teammate's save of the story is kept on the teammate's own account
        instead.

        The person's own save is looked up by the story's hash, its site and guid, so a save of theirs of another
        site's story with the same guid leaves this one the team's. The owner's is looked up by guid, the one place
        their account has for it, and is the team's save of this story only when it was saved for this team and
        names this story's site (is_team_save_of)."""
        if not self.team_id or not self.accounts.is_team_site(story.story_feed_id):
            return None
        if (
            self.user_id != self.owner_id
            and MStarredStory.objects(user_id=self.user_id, story_hash=story.story_hash).first()
        ):
            return None
        held = MStarredStory.objects(user_id=self.owner_id, story_guid=story.story_guid).first()
        if held is None:
            return (None,)
        if self.is_team_save_of(held, story):
            return (held,)
        return None

    def is_team_save_of(self, save, story):
        """Whether a save on the owner's account is the team's save of this story: saved for this team, of this
        story's site and guid."""
        return save.team_id == self.team_id and save.story_hash == story.story_hash

    def merge_changes(self, team_save, changes, maker_id):
        """Write changes (SaveChanges) to the team's save in one update, made only while the highlights and tags they
        change are still what they were worked out from, so a teammate's change written a moment before is never
        lost: when one was, they are worked out again from the save as it is now and written again, up to
        MERGE_ATTEMPTS times. The first attempt works from team_save as this request read it; each later one reads the
        save again. The same update names maker_id as the maker of each highlight the save gains (highlight_makers)
        and marks the save changed for the apps' sync (starred_updated). Returns (what the save held, what it holds
        now), each {"highlights", "user_tags", "user_notes"}, or None when the save is no longer the team's or kept
        changing."""
        collection = MStarredStory._get_collection()
        found = {"_id": team_save.pk, "user_id": self.owner_id, "team_id": self.team_id}
        held = {
            "highlights": list(team_save.highlights or []),
            "user_tags": list(team_save.user_tags or []),
            "user_notes": team_save.user_notes,
            "highlighted_by": dict(team_save.highlighted_by or {}),
        }
        for _ in range(MERGE_ATTEMPTS):
            after = changes.applied(held)
            unchanged = dict(found)
            written = {"starred_updated": datetime.datetime.now()}
            cleared = {}
            for field, _, _ in CHANGE_ARGUMENTS:
                if field not in after:
                    continue
                written[field] = after[field]
                # saves.py: a list holding nothing may be stored as [] or not at all, and neither has a first item.
                unchanged.update(
                    {field: held[field]} if held[field] else {"%s.0" % field: {"$exists": False}}
                )
            if "highlights" in after:
                makers = highlight_makers(
                    held["highlights"], after["highlights"], held["highlighted_by"], maker_id
                )
                if makers:
                    written["highlighted_by"] = makers
                else:
                    cleared["highlighted_by"] = True
            if "user_notes" in after:
                note_changed = after["user_notes"] != held["user_notes"]
                if after["user_notes"] is None:
                    cleared["user_notes"] = True
                    if note_changed:
                        cleared["notes_by"] = True
                        cleared["notes_date"] = True
                else:
                    written["user_notes"] = after["user_notes"]
                    if note_changed:
                        if after["user_notes"].strip():
                            written["notes_by"] = maker_id
                            written["notes_date"] = datetime.datetime.now()
                        else:
                            cleared["notes_by"] = True
                            cleared["notes_date"] = True
            update = {"$set": written}
            if cleared:
                update["$unset"] = cleared
            if collection.update_one(unchanged, update).matched_count:
                return (
                    {field: held[field] for field in ("highlights", "user_tags", "user_notes")},
                    {
                        field: after.get(field, held[field])
                        for field in ("highlights", "user_tags", "user_notes")
                    },
                )
            now = collection.find_one(found, {field: 1 for field in held})
            if now is None:
                return None
            held = {
                "highlights": now.get("highlights") or [],
                "user_tags": now.get("user_tags") or [],
                "user_notes": now.get("user_notes"),
                "highlighted_by": now.get("highlighted_by") or {},
            }
        return None

    def save_for_team(
        self,
        request,
        story,
        story_values,
        user_tags,
        user_notes,
        highlights,
        team_save,
        keeps=None,
        changes=None,
    ):
        """Save this story of a team site for the team, on the owner's account, as the person whose saved stories these
        are (accounts.user), who is the one asking even when a request names them by token (apps/api/views.py
        save_story): a new save names them, and one the team has already is updated with these tags, highlights and
        notes, which are the team's. Two teammates saving one story at the same moment end with one save, and both
        are answered that it is saved. The owner's counts are kept as the owner's own saves keep them, every teammate's
        kept count of the team's saves is retired, and everyone who sees the site is told it is saved. Returns (what
        apps/reader/views.py mark_story_as_starred answers for it, whether this request made the team's save, the
        team's save), the second for the view to tell relevance of a new save, or (None, False, None) when the owner's
        account turned out to hold another save of the story's guid a moment ago, for the view to save it as
        save_to_team would have.

        keeps is what a save by address keeps of a team save of the story that another request made between its look
        and its insert (save_by_address): KEEP_SAVE leaves that save as it is, KEEP_HIGHLIGHTS replaces its tags and
        notes and keeps its highlights, as each path treats a save the team has already. Everyone who sees the site
        was told of that save by the request that made it, and isn't told again. With no keeps, the reader's save
        updates that save with what it was sent.

        changes are the reader's SaveChanges when the request names the highlights and tags it adds and removes: a
        first save is made with them, and a save the team has already changes by them as merge_changes writes them,
        so teammates changing it at the same moment keep each other's changes. The team's save returned is then the
        one this request read before writing them. Without changes the whole lists replace what the save holds, as
        they always have. Either way the save names who made each highlight it holds (highlight_makers): the maker of
        one it held already stays, and the person asking made each it gains.
        """
        actor = self.accounts.user
        feed_id = story.story_feed_id
        created = False
        told_already = False
        removed_user_tags = []
        highlights_before = []
        if team_save is None:
            if changes is not None:
                user_tags, highlights, user_notes = changes.values_for(None)
                story_values = dict(
                    story_values, user_tags=user_tags, highlights=highlights, user_notes=user_notes
                )
            params = dict(story_values, story_guid=story.story_guid, user_id=self.owner_id)
            params.update(
                team_id=self.team_id,
                saved_by=actor.pk,
                highlighted_by=highlight_makers([], highlights, {}, actor.pk),
            )
            if (user_notes or "").strip():
                params["notes_by"] = actor.pk
                params["notes_date"] = datetime.datetime.now()
            params.pop("story_latest_content_z", None)
            try:
                team_save = MStarredStory.objects.create(**params)
                created = True
            except NotUniqueError:
                # saves.py: a teammate saved it a moment ago, and this save updates theirs. When what took the owner's
                # one place for its guid is any other save, this save is not the team's (save_to_team).
                team_save = MStarredStory.objects(user_id=self.owner_id, story_guid=story.story_guid).first()
                if not team_save:
                    return (
                        {
                            "code": -1,
                            "message": gettext("Could not save story."),
                            "story_hash": story.story_hash,
                        },
                        False,
                        None,
                    )
                if not self.is_team_save_of(team_save, story):
                    return None, False, None
                if keeps == KEEP_SAVE:
                    return {"code": 1, "message": ""}, False, team_save
                if keeps == KEEP_HIGHLIGHTS:
                    highlights = team_save.highlights or []
                    told_already = True
        if created:
            RTrendingStory.record_quality_action(story.story_hash, actor.pk)
            MActivity.new_starred_story(
                user_id=actor.pk,
                story_title=story.story_title,
                story_feed_id=feed_id,
                story_id=team_save.story_guid,
            )
            new_user_tags = user_tags
            changed_user_notes = bool(user_notes)
            MStarredStoryCounts.adjust_count(self.owner_id, feed_id=feed_id, amount=1)
        elif changes is not None:
            merged = self.merge_changes(team_save, changes, actor.pk)
            if merged is None:
                return (
                    {
                        "code": -1,
                        "message": gettext("Could not save story."),
                        "story_hash": story.story_hash,
                    },
                    False,
                    None,
                )
            before, after = merged
            highlights_before, highlights, user_tags = (
                before["highlights"],
                after["highlights"],
                after["user_tags"],
            )
            new_user_tags = list(set(user_tags) - set(before["user_tags"]))
            removed_user_tags = list(set(before["user_tags"]) - set(user_tags))
            changed_user_notes = bool(after["user_notes"] != before["user_notes"])
        else:
            new_user_tags = list(set(user_tags) - set(team_save.user_tags or []))
            removed_user_tags = list(set(team_save.user_tags or []) - set(user_tags))
            highlights_before = team_save.highlights or []
            changed_user_notes = bool(user_notes != team_save.user_notes)
            team_save.highlighted_by = highlight_makers(
                highlights_before, highlights, team_save.highlighted_by or {}, actor.pk
            )
            team_save.user_tags = user_tags
            team_save.highlights = highlights
            team_save.user_notes = user_notes
            if changed_user_notes:
                if (user_notes or "").strip():
                    team_save.notes_by = actor.pk
                    team_save.notes_date = datetime.datetime.now()
                else:
                    team_save.notes_by = None
                    team_save.notes_date = None
            try:
                team_save.save()
            except NotUniqueError:
                return (
                    {
                        "code": -1,
                        "message": gettext("Could not save story."),
                        "story_hash": story.story_hash,
                    },
                    False,
                    None,
                )

        MStarredStoryCounts.adjust_highlights_count(self.owner_id, highlights_before, highlights)
        for tag in new_user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=1)
        for tag in removed_user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=-1)
        if random.random() < 0.01:
            MStarredStoryCounts.schedule_count_tags_for_user(self.owner_id)
        MStarredStoryCounts.count_for_user(self.owner_id, total_only=True)
        team_saves_changed(self.team_id)

        if not changed_user_notes and not told_already:
            self.accounts.announce_state([feed_id], "story:starred:%s" % story.story_hash)
        if created:
            from apps.team.api_keys import queue_automation_hooks
            from apps.team.models import TeamAutomationHook

            queue_automation_hooks(
                self.team_id,
                TeamAutomationHook.EVENT_STORY_SAVED,
                {
                    "story_hash": story.story_hash,
                    "feed_id": feed_id,
                    "story_title": (story.story_title or "")[:300],
                    "story_permalink": story.story_permalink or "",
                    "saved_by": self.user_id,
                    "saved_by_username": self.accounts.user.username,
                },
                dedup_key="saved:%s" % story.story_hash,
            )
        logging.user(
            request,
            "~FCStarring for the team: ~SB%s (~FM~SB%s~FC~SN)" % (story.story_title[:32], user_tags),
        )
        starred_counts, starred_count = self.counts(
            *MStarredStoryCounts.user_counts(self.user_id, include_total=True)
        )
        answer = {
            "code": 1,
            "message": "",
            "starred_count": starred_count,
            "starred_counts": starred_counts,
            "team_saved": self.team_saved_payload(),
        }
        return answer, created, team_save

    def unsave_for_team(self, request, story_hash):
        """Unsave the team's save of this story of a team site the person sees, whoever on the team saved it, as an
        unsave of a person's own save goes: the save is kept under no account, the saver's activity and the owner's
        counts lose it, and everyone who sees the site is told. Whether there was one, for the request to retire every
        teammate's kept count of the team's saves once all it unsaves is gone (unsaves_done)."""
        if not self.team_id or not self.accounts.is_team_site(feed_id_of(story_hash)):
            return False
        team_save = MStarredStory.objects(
            user_id=self.owner_id, team_id=self.team_id, story_hash=story_hash
        ).first()
        if not team_save:
            return False
        logging.user(request, "~FCUnstarring for the team: ~SB%s" % (team_save.story_title[:50]))
        user_tags = team_save.user_tags or []
        feed_id = team_save.story_feed_id
        MActivity.remove_starred_story(
            user_id=team_save.saved_by or self.owner_id,
            story_feed_id=feed_id,
            story_id=team_save.story_guid,
        )
        team_save.user_id = 0
        try:
            team_save.save()
        except NotUniqueError:
            team_save.delete()
        MStarredStoryCounts.adjust_count(self.owner_id, feed_id=feed_id, amount=-1)
        for tag in user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=-1)
        MStarredStoryCounts.schedule_count_tags_for_user(self.owner_id)
        MStarredStoryCounts.count_for_user(self.owner_id, total_only=True)
        self.accounts.announce_state([feed_id], "story:unstarred:%s" % story_hash)
        return True

    def team_story_hash(self, story_guid):
        """The story hash of the team's save of a story named by its guid, for an unsave that names the story that way,
        or None. The owner's account holds one save of a guid, so the guid names that one save, whichever site's story
        it is; whether the person sees its site is unsave_for_team's to ask, of the save's own hash. The view asks only
        once the person holds no save of that guid on their own account. Nothing is read for an account on no team.
        """
        if not self.team_id or not self.accounts.team_feed_ids:
            return None
        team_save = (
            MStarredStory.objects(user_id=self.owner_id, team_id=self.team_id, story_guid=story_guid)
            .only("story_hash")
            .first()
        )
        return team_save and team_save.story_hash

    def unsaved_counts(self, starred_counts):
        """The starred_counts an unsave answers with: the person's own as it counted them, and for a teammate with the
        team's saves added, or both read now when only the team's save was unsaved."""
        if starred_counts is None:
            if not self.team_id:
                return None
            starred_counts = MStarredStoryCounts.user_counts(self.user_id)
        if not self.through_team:
            return starred_counts
        own_total = next(
            (
                count["count"]
                for count in starred_counts
                if not count["tag"] and not count["feed_id"] and not count["is_highlights"]
            ),
            0,
        )
        return self.counts(starred_counts, own_total)[0]


def own_saves(user, **filters):
    """The saves a person deletes as their own in bulk (apps/profile/views.py delete_starred_stories and its preview
    count), as MStarredStory.objects(user_id=<the person>, **filters) finds them, less every save made for a team
    (team_id), whichever team and whatever seat the person holds now. A team's saves are kept on the account holding
    its sites: its owner's, and after a hand over the previous owner's until the move has carried them across, even
    once that person has left the team (apps/team/state_move.py). Only unsaving the team's save takes one away. The
    saves are told apart by the documents themselves, so no account asks anything more to find them."""
    return MStarredStory.objects(user_id=user.pk, team_id=None, **filters)


def save_values(story, user_tags, highlights, user_notes):
    """The fields a save of this stored story is made with, by the reader (apps/reader/views.py
    _mark_story_as_starred) and by a save by address on a team site (save_by_address): the story's own fields, the
    save's tags, highlights and notes, and when it was saved."""
    story_db = dict([(k, v) for k, v in list(story._data.items()) if k is not None and v is not None])
    # Pop all existing user-specific fields because we don't want to reuse them from the found story
    # in case MStory.find_story uses somebody else's saved/shared story (because the original is deleted)
    for field in (
        "user_id",
        "starred_date",
        "id",
        "user_tags",
        "highlights",
        "user_notes",
        "team_id",
        "saved_by",
        "highlighted_by",
        "notes_by",
        "notes_date",
        "team_board_private",
    ):
        story_db.pop(field, None)
    return dict(
        starred_date=datetime.datetime.now(),
        user_tags=user_tags,
        highlights=highlights,
        user_notes=user_notes,
        **story_db,
    )


def stored_story_at(feed_id, address):
    """The site's stored story that an address names, for a save made by address (save_by_address): the story whose
    guid is the address, found by its story hash, or else the newest of the site's ADDRESS_LOOKUP_STORIES newest
    stories whose permalink is the address. None when the site holds neither. A story hash keeps only part of its
    guid's digest, so a story found by it is the one at the address only when its guid is the address."""
    story = MStory.objects(story_hash=MStory.feed_guid_hash_unsaved(feed_id, address)).first()
    if story and story.story_guid == address:
        return story
    newest = (
        MStory.objects(story_feed_id=feed_id)
        .order_by("-story_date")
        .only("story_hash", "story_permalink")
        .limit(ADDRESS_LOOKUP_STORIES)
    )
    story_hash = next((story.story_hash for story in newest if story.story_permalink == address), None)
    return story_hash and MStory.objects(story_hash=story_hash).first()


def save_by_address(request, user, feed, address, user_tags, user_notes=None, updates=False):
    """A save that names its story by address, from IFTTT's save action (apps/oauth/views.py api_save_new_story) or the
    bookmarklet (apps/api/views.py save_story), as user. It is the team's, saved as the reader saves a story for the
    team (SavedStories.save_to_team, save_for_team), when all of these hold: the address's site is a team site in a
    team folder the person sees, the site holds a stored story at the address (stored_story_at), and the reader would
    save that story for the team, since the person has not saved it on their own account and the owner's account holds
    no other save of its guid. Otherwise it is the person's own, as every save by address has been.

    Returns None for the person's own, or (the answer save_for_team gives, whether this request made the team's save,
    the team's save). A story the team has saved already is left as it is, or with updates its tags and notes are
    replaced and its highlights kept, as the bookmarklet updates a save of the person's own.

    A save by address has always been kept under the address as its guid, so a person who holds a save of their own
    under it saved this address before: the save stays theirs, and their path updates it or leaves it as it always has.
    That is one lookup by the account and guid index, made only on a team site the person sees. It holds for the
    owner's own save from before the team held the site too. A teammate who holds none saves the story for the team,
    beside the owner's own, as the reader saves it. A team save is made under its story's guid, and one made under the
    address is the team's save of the story whose guid is the address, which stored_story_at finds first, so a save by
    that address reaches it.

    Which sites are team sites the person sees comes from their seat lookup (apps/team/accounts.py site_accounts):
    nothing is read for an account without Premium Pro, which everyone on a team holds (apps/team/grants.py), and a
    Premium Pro account pays its one seat lookup, which the relevance hook of the same request shares
    (apps/relevance/signals.py note_saves_and_shares)."""
    if not feed or not site_accounts(user).is_team_site(feed.pk):
        return None
    if MStarredStory.objects(user_id=user.pk, story_guid=address, team_id=None).only("id").first():
        return None
    story = stored_story_at(feed.pk, address)
    if not story:
        return None
    saves = saved_stories(user)
    team_save = saves.save_to_team(story)
    if not team_save:
        return None
    team_save = team_save[0]
    if team_save and not updates:
        return {"code": 1, "message": ""}, False, team_save
    highlights = (team_save.highlights or []) if team_save else []
    answer, created, team_save = saves.save_for_team(
        request,
        story,
        save_values(story, user_tags, highlights, user_notes),
        user_tags,
        user_notes,
        highlights,
        team_save,
        keeps=KEEP_HIGHLIGHTS if updates else KEEP_SAVE,
    )
    if answer is None:
        return None
    return answer, created, team_save
