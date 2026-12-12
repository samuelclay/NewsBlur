"""What the personal folder endpoints (apps/reader/views.py) do with a folder of the team's. Every released iOS and
Android app, and the web until its team screens arrive, edits folders through those endpoints, and they all see the
team's folders as ordinary folders (apps/reader/folders.py resolve_folders).

A member's change to a team folder, or to a site's place in one, is refused while the team doesn't let its members
change its folders (apps/team/models.py TeamMember.can_edit_folders, asked through TeamOverlay.can_edit), and acts only
on the folders they see when it does. A change by someone who may that stays inside the team's folders is made on the
team's tables, through the same functions the team dialog's endpoints call (apps/team/folder_edits.py,
apps/team/sites.py), so it reaches every teammate and is in the activity log. Nothing
moves between someone's own folders and the team's, the team's top level folder is renamed only as the team, and none
of a person's own top level folders takes the title the team's has for them."""

from django.db import transaction
from django.utils.translation import gettext, gettext_lazy

from apps.reader.folders import ANY_PARENT, names_own_folder, resolve_folders
from apps.reader.models import UserSubscriptionFolders
from apps.reader.subscription_batch import team_site_refusals
from apps.rss_feeds.models import Feed
from apps.team.accounts import forget_site_accounts
from apps.team.folder_edits import (
    create_team_folder,
    delete_team_folder,
    folder_failure,
    move_team_folder,
    rename_team_folder,
)
from apps.team.folders import seat_of
from apps.team.models import TeamFolder, TeamMember
from apps.team.sites import add_team_site, move_team_site, remove_team_site
from utils import json_functions as json
from utils.folder_paths import FOLDER_PATH_CHANGED

MANAGED_BY_TEAM = gettext_lazy("Managed by your team")
TOP_LEVEL_FOLDER = gettext_lazy(
    "Your team's top level folder takes the team's name, so it can't be renamed, moved or deleted here. "
    "Rename the team in the team dialog."
)
ACROSS_FOLDERS = gettext_lazy(
    "Your own folders and your team's folders are kept apart, so this can't move between them. Use Move to team to "
    "give the team one of your own folders or sites, or add the site inside the team folder."
)
SHARED_TITLE = gettext_lazy(
    "More than one of your team's folders is called %(title)s, so it isn't clear which one this means. "
    "Make the change in the team dialog."
)
TEAM_TITLE = gettext_lazy("Your team's folder is called %(title)s. Give this folder another name.")
TEAM_ARRANGED = gettext_lazy("Team folders are arranged in your team's folder settings.")


def refusal(message, **extra):
    """A refused request in the shape the personal folder endpoints answer with, plus what an endpoint's refusals
    also carry."""
    response = {"code": -1, "message": str(message)}
    response.update(extra)
    return response


def is_top_level(folder):
    """Whether a folder a request names is the top level: an empty path, or no title."""
    return not folder or (isinstance(folder, str) and not folder.strip())


def _arrangement(tree):
    """A folder tree's sites and folders without their order, which clients may change and team folders don't keep
    (every client sorts folders by title). None for anything but a list."""
    if not isinstance(tree, list):
        return None
    feeds = sorted(item for item in tree if isinstance(item, int))
    folders = sorted(
        (title, _arrangement(children))
        for item in tree
        if isinstance(item, dict)
        for title, children in item.items()
    )
    return feeds, folders


class TeamFolderRequest:
    """A personal folder endpoint's request from someone holding a seat on an active team: which of the folders it
    names are the team's, and the team's change it becomes. Each change returns a refusal (refusal) or None once it
    is made."""

    @classmethod
    def of(cls, user, usf=None, names=None):
        """For a request from this User, or None when they hold no seat on an active team. Nothing is read for an
        account without Premium Pro, which every teammate holds (apps/team/grants.py), and a Pro account on no team
        pays one indexed lookup. usf is their UserSubscriptionFolders row when the endpoint has read it, False when
        they have none, or None to read it here once they turn out to hold a seat.

        names, given with usf, are every folder the request names, for a request that makes no top level folder:
        when each is one of the person's own (apps/reader/folders.py names_own_folder), it names none of the team's,
        and nothing is looked up."""
        if not user.profile.is_pro:
            return None
        if names is not None and usf:
            personal_tree = json.decode(usf.folders)
            if all(names_own_folder(personal_tree, folder) for folder in names):
                return None
        if usf is None:
            if not seat_of(user):
                return None
            usf = UserSubscriptionFolders.objects.filter(user=user).first() or False
        resolved = resolve_folders(user, usf=usf)
        if not resolved.team:
            return None
        return cls(user, resolved)

    def __init__(self, user, resolved):
        self.user = user
        self.resolved = resolved
        self.team = resolved.team

    def matches(self, folder, parent=ANY_PARENT):
        """The team folders a folder named by the request names, or None when it is one of the person's own
        (apps/reader/folders.py ResolvedFolders.team_folder_matches)."""
        return self.resolved.team_folder_matches(folder, parent)

    def refused(self, matches, top_level_allowed=True):
        """Why a change naming these team folders can't be made, or None. Someone who may not change the team's
        folders changes none of them (TeamOverlay.can_edit). Whoever may changes one team folder, named so it can be
        told from the others, which is the team's top level folder only for changes to what is inside it."""
        if not self.team.can_edit:
            return refusal(MANAGED_BY_TEAM)
        if not matches:
            return refusal(FOLDER_PATH_CHANGED)
        if len(matches) > 1:
            return refusal(SHARED_TITLE % {"title": matches[0]["path"][-1]})
        if matches[0].get("root") and not top_level_allowed:
            return refusal(TOP_LEVEL_FOLDER)
        return None

    def across(self):
        """The refusal of a move between the person's own folders and the team's."""
        return refusal(MANAGED_BY_TEAM if not self.team.can_edit else ACROSS_FOLDERS)

    def own_title_refused(self, title, **extra):
        """The refusal of a top level folder of the person's own titled as their team's top level folder, or
        None."""
        if title and title.strip().lower() == self.team.root_title.lower():
            return refusal(TEAM_TITLE % {"title": self.team.root_title}, **extra)
        return None

    def tree(self, usf=None):
        """The person's folders after a change to the team's, for the response's folders: the team's top level
        folder as it is now, since the change raised the team's folders_version. The seat and team folders the
        request kept from before the change are dropped first (apps/team/accounts.py forget_site_accounts). usf is
        their UserSubscriptionFolders row when the request also changed their own folders, so the answer has them
        as they are now."""
        forget_site_accounts(self.user)
        return resolve_folders(self.user, usf=usf or self.resolved.personal or False).tree

    def tree_with(self, usf):
        """The person's folders after a change to their own, for the response's folders, at no cost."""
        return self.resolved.with_personal_tree(json.decode(usf.folders))

    def _seat(self):
        """The person's seat, which every team change reads again under the team row lock (apps/team/sites.py
        lock_folder_change)."""
        return (
            TeamMember.objects.select_related("team")
            .filter(user=self.user, team_id=self.team.team_id, status=TeamMember.STATUS_ACTIVE)
            .first()
        )

    def _folder(self, entry):
        """(the TeamFolder of a team_folders entry, None), or (None, "not_found") when the team has no such folder.
        The TeamFolder is None for the team's top level folder while the team has none: the change reads that as its
        top level folder once it holds the team row lock and has checked the change may be made, and makes it the
        first time a site or folder goes in it (apps/team/sites.py, apps/team/folder_edits.py), as the team dialog
        leaves it to the change (apps/team/views.py _team_folder)."""
        if entry["id"] is None:
            return None, None
        folder = TeamFolder.objects.filter(pk=entry["id"], team_id=self.team.team_id).first()
        return (folder, None) if folder else (None, "not_found")

    def _change(self, change):
        """Make a change with the person's seat, as change(seat), and answer with its failure, if any. The change is
        one transaction, so one that fails partway, such as a list of sites whose last can't move, leaves everything
        as it was, and what the team functions queued for after the commit is dropped with it."""
        seat = self._seat()
        if not seat:
            return folder_failure("not_allowed", self.team.team_id)
        with transaction.atomic():
            reason = change(seat)
            if reason:
                transaction.set_rollback(True)
        return folder_failure(reason, self.team.team_id) if reason else None

    def _site(self, seat, entry, feed, change):
        """change(seat, team_folder, feed) for one site in one team folder."""
        team_folder, reason = self._folder(entry)
        if reason or not feed:
            return "not_found"
        return change(seat, team_folder, feed)

    def _seen_folder_ids(self):
        """The ids of the team folders in the person's feed list, the ones they see."""
        return {entry["id"] for entry in self.team.folders.values()}

    def _folder_named(self, seat, parent_entry, title):
        """The team folder titled title inside parent_entry's, made when there is none yet, so a request sent again
        files its sites in the same folder: (folder, None) or (None, failure reason)."""
        parent, reason = self._folder(parent_entry)
        if reason:
            return None, reason
        parent = parent or TeamFolder.objects.filter(team_id=self.team.team_id, parent=None).first()
        existing = parent and (
            TeamFolder.objects.filter(
                team_id=self.team.team_id, parent_id=parent.pk, title__iexact=(title or "").strip()
            ).first()
        )
        if existing and not seat.is_manager and existing.pk not in self._seen_folder_ids():
            # folder_requests.py: a member's sites never go into a team folder they don't see, and the refusal names
            # nothing of it, as a new folder with its title is refused (apps/team/folders.py FolderReach).
            return None, "managed_by_team"
        if existing:
            return existing, None
        return create_team_folder(seat, parent.pk if parent else None, title)

    def create_folder(self, parent_entry, title):
        def change(seat):
            _, reason = create_team_folder(seat, parent_entry["id"], title)
            return reason

        return self._change(change)

    def rename_folder(self, entry, title):
        return self._change(lambda seat: rename_team_folder(seat, entry["id"], title))

    def delete_folder(self, entry):
        return self._change(lambda seat: delete_team_folder(seat, entry["id"]))

    def move_folder(self, entry, parent_entry):
        return self._change(lambda seat: move_team_folder(seat, entry["id"], parent_entry["id"]))

    def add_sites(self, entry, new_folder, feeds):
        """Put each of these sites in the team folder of entry, or in its subfolder titled new_folder, made when
        there is none: a list of each site's failure reason or None, or a refusal of them all."""
        reasons = []

        def change(seat):
            if new_folder:
                folder, reason = self._folder_named(seat, entry, new_folder)
            else:
                folder, reason = self._folder(entry)
            if reason:
                return reason
            reasons.extend(add_team_site(seat, folder, feed) for feed in feeds)
            return None

        refused = self._change(change)
        return refused, [folder_failure(reason, self.team.team_id) if reason else None for reason in reasons]

    def add_site_by_address(self, entry, new_folder, url):
        """add_url for a team folder: the site found at url the way add_url finds one, the address already checked
        as add_url checks it."""
        feed = Feed.get_feed_from_url(url, user=self.user)
        if not feed:
            return folder_failure("site_not_found"), None
        refused, site_refusals = self.add_sites(entry, new_folder, [feed])
        return refused or site_refusals[0], feed

    def remove_site(self, entry, feed):
        return self._change(lambda seat: self._site(seat, entry, feed, remove_team_site))

    def move_sites(self, moves, to_entry, new_folder=None):
        """Move each (feed, from_entry) of moves into the team folder of to_entry, or into its subfolder titled
        new_folder, made when there is none, stopping at the first that can't move."""

        def change(seat):
            if new_folder:
                to_folder, reason = self._folder_named(seat, to_entry, new_folder)
            else:
                to_folder, reason = self._folder(to_entry)
            for feed, from_entry in moves:
                if reason:
                    break
                from_folder, reason = self._folder(from_entry)
                if not reason:
                    reason = move_team_site(seat, from_folder, to_folder, feed) if feed else "not_found"
            return reason

        return self._change(change)

    def move_site(self, feed, from_entries, to_entries, banned_urls=()):
        """Move a site from the team folders of from_entries to those of to_entries. One folder to one is a move,
        and otherwise the site goes into each new folder before it leaves the old ones, so it stays the team's
        throughout (apps/team/sites.py end_unplaced_sites). A site going into a team folder this way is put there by
        its id, so unless it is already in a team folder the person sees, it passes the checks for that first
        (apps/reader/subscription_batch.py team_site_refusals), as one filed from no folder (Android's save to
        folders) must."""
        if len(from_entries) == 1 and len(to_entries) == 1:
            return self.move_sites([(feed, from_entries[0])], to_entries[0])
        refusals = feed and team_site_refusals(self.user, self.team.feed_ids, {feed.pk: feed}, banned_urls)
        if refusals:
            return refusal(refusals[feed.pk])

        def change(seat):
            if not feed:
                return "not_found"
            to_ids = {entry["id"] for entry in to_entries}
            for entry in to_entries:
                reason = self._site(seat, entry, feed, add_team_site)
                if reason:
                    return reason
            for entry in from_entries:
                if entry["id"] not in to_ids:
                    reason = self._site(seat, entry, feed, remove_team_site)
                    if reason:
                        return reason
            return None

        return self._change(change)

    def site_moves_refused(self, from_matches, to_matches):
        """Why moving a site out of the folders of from_matches into those of to_matches can't be made, each the
        result of matches, when any of them is the team's, or None. A site moves between team folders, and goes
        into a team folder from nowhere, which is adding it there."""
        named = from_matches + to_matches
        if any(matches is None for matches in named):
            return self.across()
        for matches in named:
            refused = self.refused(matches)
            if refused:
                return refused
        return None

    def without_team_folders(self, tree):
        """A tree a client posted to save as the person's own folders (save_feed_order), with the team's top level
        folder taken out, since the team's folders are kept in the team's tables and in nobody's own. (tree, None),
        or (None, refusal) when the team's folders in it are not the ones the person sees, which the team's managers
        arrange."""
        root_title = self.team.root_title.lower()
        kept = []
        posted = []
        for item in tree:
            if not isinstance(item, dict):
                kept.append(item)
                continue
            own = {title: children for title, children in item.items() if title.lower() != root_title}
            posted.extend(children for title, children in item.items() if title.lower() == root_title)
            if own:
                kept.append(own)
        arrangement = _arrangement(self.team.tree)
        if any(_arrangement(children) != arrangement for children in posted):
            return None, refusal(TEAM_ARRANGED)
        return kept, None

    def removed_message(self, feed, entry):
        return gettext("Removed %(site)s from %(folder)s.") % {
            "site": feed.feed_title,
            "folder": " - ".join(entry["path"]),
        }
