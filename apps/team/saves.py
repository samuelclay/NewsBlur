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

An account on no team, and the owner reading their own account, run exactly the queries they ran before."""

import random

from django.conf import settings
from django.contrib.auth.models import User
from django.template.defaultfilters import slugify
from django.utils.translation import gettext
from mongoengine.queryset import NotUniqueError
from mongoengine.queryset.visitor import Q

from apps.rss_feeds.models import MStarredStory, MStarredStoryCounts
from apps.social.models import MActivity
from apps.statistics.rtrending import RTrendingStory
from apps.team.accounts import feed_id_of, site_accounts
from apps.team.models import TeamStateMove
from utils import log as logging

# saves.py: where a User's request keeps its SavedStories (saved_stories).
SAVES_MEMO = "_saved_stories"
# saves.py: how many highlights a save has, as an aggregation expression; a save from before highlights has none.
HIGHLIGHT_COUNT = {"$size": {"$ifNull": ["$highlights", []]}}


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

    def saved_by_for(self, stories):
        """saved_by of the team's saves of these story payloads, read for them: for the saved story list, whose
        payloads are made before anything asks who saved them. One query for an account on a team, none otherwise.
        """
        if not self.team_id or not stories:
            return {}
        story_hashes = [story["story_hash"] for story in stories]
        team_sites = sorted(self.accounts.team_feed_ids)
        if not team_sites:
            return {}
        team = self.team_saves(team_sites, distinct=self.through_team)
        return self.saved_by(MStarredStory.objects(team, story_hash__in=story_hashes))

    @staticmethod
    def attach_saved_by(stories, saved_by):
        """Give each story payload the team saved team_saved_by, who saved it ({"user_id", "username"})."""
        for story in stories:
            if story["story_hash"] in saved_by:
                story["team_saved_by"] = saved_by[story["story_hash"]]

    def counts(self, own_counts, own_total):
        """(starred_counts, starred_count) the person sees, from their own (MStarredStoryCounts.user_counts): for a
        teammate the team's saves on the team sites they see added to the total, each tag, each site and the
        highlights, each of the team's saves counted once and never a story they saved on their own account as well.
        One Mongo aggregation, with the own saves on team sites read once a request; nothing for anyone else.
        """
        if not self.through_team:
            return own_counts, own_total
        team_sites = sorted(self.accounts.team_feed_ids)
        match = {"user_id": self.owner_id, "team_id": self.team_id, "story_feed_id": {"$in": team_sites}}
        own = self.own_hashes_on(team_sites)
        if own:
            match["story_hash"] = {"$nin": own}
        facets = list(
            MStarredStory._get_collection().aggregate(
                [
                    {"$match": match},
                    {
                        "$facet": {
                            "total": [{"$count": "count"}],
                            "feeds": [{"$group": {"_id": "$story_feed_id", "count": {"$sum": 1}}}],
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
        team_total = facets["total"][0]["count"] if facets["total"] else 0
        if not team_total:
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

        add(("total",), team_total, feed_address=self._feed_address(""))
        for feed in facets["feeds"]:
            add(("feed", feed["_id"]), feed["count"], feed_id=feed["_id"])
        for tag in facets["tags"]:
            if tag["_id"]:
                add(
                    ("tag", tag["_id"]),
                    tag["count"],
                    tag=tag["_id"],
                    feed_address=self._feed_address(tag["_id"]),
                )
        if facets["highlights"] and facets["highlights"][0]["count"]:
            add(
                ("highlights",),
                facets["highlights"][0]["count"],
                is_highlights=True,
                feed_address=self._feed_address("highlights"),
            )
        counts = sorted(merged.values(), key=lambda count: (count.get("tag", "") or "").lower())
        return counts, (own_total or 0) + team_total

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
        team site they see, unless they saved the story on their own account already, or the owner did before the
        site joined the team: the owner's account holds one save of a story, and that one stays the owner's own, so a
        teammate's save of it is kept on the teammate's own account instead."""
        if not self.team_id or not self.accounts.is_team_site(story.story_feed_id):
            return None
        if (
            self.user_id != self.owner_id
            and MStarredStory.objects(user_id=self.user_id, story_guid=story.story_guid).first()
        ):
            return None
        held = MStarredStory.objects(user_id=self.owner_id, story_guid=story.story_guid).first()
        if held is None:
            return (None,)
        if held.team_id == self.team_id:
            return (held,)
        return None

    def save_for_team(self, request, story, story_values, user_tags, user_notes, highlights, team_save):
        """Save this story of a team site for the team, on the owner's account, as the person who asked
        (request.user): a new save names them, and one the team has already is updated with these tags, highlights
        and notes, which are the team's. Two teammates saving one story at the same moment end with one save, and both
        are answered that it is saved. The owner's counts are kept as the owner's own saves keep them, and everyone who
        sees the site is told it is saved. Returns (what apps/reader/views.py mark_story_as_starred answers for it,
        whether this request made the team's save), the second for the view to tell relevance of a new save.
        """
        actor = request.user
        feed_id = story.story_feed_id
        created = False
        removed_user_tags = []
        removed_highlights = []
        if team_save is None:
            params = dict(story_values, story_guid=story.story_guid, user_id=self.owner_id)
            params.update(team_id=self.team_id, saved_by=actor.pk)
            params.pop("story_latest_content_z", None)
            try:
                team_save = MStarredStory.objects.create(**params)
                created = True
            except NotUniqueError:
                # saves.py: a teammate saved it a moment ago; this save updates theirs.
                team_save = MStarredStory.objects(user_id=self.owner_id, story_guid=story.story_guid).first()
                if not team_save or team_save.team_id != self.team_id:
                    return {
                        "code": -1,
                        "message": gettext("Could not save story."),
                        "story_hash": story.story_hash,
                    }, False
        if created:
            RTrendingStory.record_quality_action(story.story_hash, actor.pk)
            MActivity.new_starred_story(
                user_id=actor.pk,
                story_title=story.story_title,
                story_feed_id=feed_id,
                story_id=team_save.story_guid,
            )
            new_user_tags = user_tags
            new_highlights = highlights
            changed_user_notes = bool(user_notes)
            MStarredStoryCounts.adjust_count(self.owner_id, feed_id=feed_id, amount=1)
        else:
            new_user_tags = list(set(user_tags) - set(team_save.user_tags or []))
            removed_user_tags = list(set(team_save.user_tags or []) - set(user_tags))
            new_highlights = list(set(highlights) - set(team_save.highlights or []))
            removed_highlights = list(set(team_save.highlights or []) - set(highlights))
            changed_user_notes = bool(user_notes != team_save.user_notes)
            team_save.user_tags = user_tags
            team_save.highlights = highlights
            team_save.user_notes = user_notes
            try:
                team_save.save()
            except NotUniqueError:
                return {
                    "code": -1,
                    "message": gettext("Could not save story."),
                    "story_hash": story.story_hash,
                }, False

        if len(highlights) == 1 and len(new_highlights) == 1:
            MStarredStoryCounts.adjust_count(self.owner_id, highlights=True, amount=1)
        elif len(highlights) == 0 and len(removed_highlights):
            MStarredStoryCounts.adjust_count(self.owner_id, highlights=True, amount=-1)
        for tag in new_user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=1)
        for tag in removed_user_tags:
            MStarredStoryCounts.adjust_count(self.owner_id, tag=tag, amount=-1)
        if random.random() < 0.01:
            MStarredStoryCounts.schedule_count_tags_for_user(self.owner_id)
        MStarredStoryCounts.count_for_user(self.owner_id, total_only=True)

        if not changed_user_notes:
            self.accounts.announce_state([feed_id], "story:starred:%s" % story.story_hash)
        logging.user(
            request,
            "~FCStarring for the team: ~SB%s (~FM~SB%s~FC~SN)"
            % (story.story_title[:32], team_save.user_tags),
        )
        starred_counts, starred_count = self.counts(
            *MStarredStoryCounts.user_counts(self.user_id, include_total=True)
        )
        answer = {"code": 1, "message": "", "starred_count": starred_count, "starred_counts": starred_counts}
        return answer, created

    def unsave_for_team(self, request, story_hash):
        """Unsave the team's save of this story of a team site the person sees, whoever on the team saved it, as an
        unsave of a person's own save goes: the save is kept under no account, the saver's activity and the owner's
        counts lose it, and everyone who sees the site is told. Whether there was one."""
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
        or None. Whether the person sees its site is unsave_for_team's to ask. Nothing is read for an account on no
        team."""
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
    """The saves a person deletes as their own in bulk (apps/profile/views.py delete_starred_stories), as
    MStarredStory.objects(user_id=<the person>, **filters) finds them, less the saves of their team that their
    account keeps for it (team_saves_kept_on). Only unsaving the team's save takes one of those away. An account on no
    team runs exactly that query, a Premium Pro one after its seat lookup (apps/team/accounts.py site_accounts), which
    the relevance hook of the same request shares (apps/relevance/signals.py note_saves_and_shares)."""
    saves = MStarredStory.objects(user_id=user.pk, **filters)
    team_id = team_saves_kept_on(user)
    if team_id:
        saves = saves.filter(team_id__ne=team_id)
    return saves


def team_saves_kept_on(user):
    """The id of the team whose saves this account keeps for it, or None. A team's saves are kept on the account that
    holds its sites: its owner's, and while a hand over moves the team's state to a new owner, the previous owner's
    until the move has carried them across (apps/team/state_move.py), one query to ask for a teammate who holds none.
    """
    accounts = site_accounts(user)
    if not accounts.team_id:
        return None
    if accounts.is_owner:
        return accounts.team_id
    if TeamStateMove.objects.filter(team_id=accounts.team_id, from_user_id=accounts.user_id).exists():
        return accounts.team_id
    return None
