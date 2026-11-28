"""A person's folders as every server path that maps a folder to its sites should see them: their own folders
(UserSubscriptionFolders) with their team's folders merged in at read time as one more top level folder
(apps/team/folders.py). The functions over a folder tree are the one implementation behind both
UserSubscriptionFolders' methods and resolve_folders.

A tree is the decoded folders JSON: a list where an int is a feed id and a dict {title: [children]} is a folder."""

from django.template.defaultfilters import slugify

from utils import json_functions as json


def flatten_tree(tree, feeds=None, inactive_feeds=None):
    """{" ": [top level feed ids], "Tech": [3], "Tech - Swift": [4]}: each folder's own feeds under its path joined
    with " - ". With feeds, only ids in feeds or inactive_feeds are kept."""
    flat_folders = {" ": []}
    if feeds and not inactive_feeds:
        inactive_feeds = []

    def _flatten_folders(items, parent_folder="", depth=0):
        for item in items:
            if isinstance(item, int) and (not feeds or (item in feeds or item in inactive_feeds)):
                if not parent_folder:
                    parent_folder = " "
                if parent_folder in flat_folders:
                    flat_folders[parent_folder].append(item)
                else:
                    flat_folders[parent_folder] = [item]
            elif isinstance(item, dict):
                for folder_name in item:
                    folder = item[folder_name]
                    flat_folder_name = "%s%s%s" % (
                        parent_folder if parent_folder and parent_folder != " " else "",
                        " - " if parent_folder and parent_folder != " " else "",
                        folder_name,
                    )
                    flat_folders[flat_folder_name] = []
                    _flatten_folders(folder, flat_folder_name, depth + 1)

    _flatten_folders(tree)

    return flat_folders


def tree_feed_folders(tree, feed_id):
    """Find the folder(s) containing a feed. Returns a list of folder paths.

    Note: flatten_tree() returns full nested paths like "Parent - Child - Grandchild".
    This returns the full path so that _resolve_folder_auto_mark_read can walk up
    the hierarchy to find inherited folder settings.
    """
    flat_folders = flatten_tree(tree)
    folders_with_feed = []
    for folder_title, feed_ids in flat_folders.items():
        if feed_id in feed_ids:
            folder_title = folder_title.strip() if folder_title else ""
            folders_with_feed.append(folder_title)
    return folders_with_feed


def tree_feed_folder_mapping(tree):
    """Returns dict mapping feed_id -> list of folder titles for all feeds.

    This is used to avoid N+1 queries when calculating auto_mark_read cutoffs
    for multiple feeds in a loop.
    """
    flat_folders = flatten_tree(tree)
    feed_to_folders = {}
    for folder_title, feed_ids in flat_folders.items():
        folder_title = folder_title.strip() if folder_title else ""
        for feed_id in feed_ids:
            if feed_id not in feed_to_folders:
                feed_to_folders[feed_id] = []
            feed_to_folders[feed_id].append(folder_title)
    return feed_to_folders


def tree_feed_ids(tree):
    """Every feed id in the tree, in the order they appear. A feed in several folders can appear more than once."""

    def _flat(folder):
        feeds = []
        # folders.py: what feeds holds so far, so telling whether a site is already there doesn't walk the list.
        seen = set()
        for item in folder:
            if isinstance(item, int):
                if item not in seen:
                    feeds.append(item)
                    seen.add(item)
            elif isinstance(item, dict):
                for f_k, f_v in list(item.items()):
                    below = _flat(f_v)
                    feeds.extend(below)
                    seen.update(below)
        return feeds

    return _flat(tree)


def tree_feed_ids_under_folder_slug(tree, slug):
    """(feed ids, folder title) for the folder whose slugified title is slug, its subfolders included."""

    def _feeds(folder, found=False, folder_title=None):
        feeds = []
        local_found = False
        for item in folder:
            if isinstance(item, int) and item not in feeds and found:
                feeds.append(item)
            elif isinstance(item, dict):
                for f_k, f_v in list(item.items()):
                    if slugify(f_k) == slug:
                        found = True
                        local_found = True
                        folder_title = f_k
                    found_feeds, folder_title = _feeds(f_v, found, folder_title)
                    feeds.extend(found_feeds)
                    if local_found:
                        found = False
                        local_found = False
        return feeds, folder_title

    return _feeds(tree)


def tree_folder_titles(tree):
    """The title of every folder in the tree, at any depth."""
    titles = []
    for item in tree:
        if isinstance(item, dict):
            for title, children in item.items():
                titles.append(title)
                titles.extend(tree_folder_titles(children))
    return titles


class ResolvedFolders:
    """One person's folders: personal is their UserSubscriptionFolders row or None, personal_tree its folders, team
    their TeamOverlay (apps/team/folders.py) or None when they are on no active team, and tree the two merged, with
    the team's top level folder appended to their own top level."""

    def __init__(self, personal, personal_tree, team):
        self.personal = personal
        self.personal_tree = personal_tree
        self.team = team
        if team:
            self.tree = personal_tree + [{team.root_title: team.tree}]
        else:
            self.tree = personal_tree

    def flatten_folders(self, feeds=None, inactive_feeds=None):
        """UserSubscriptionFolders.flatten_folders over the merged tree. feeds and inactive_feeds filter only the
        person's own folders. A team folder lists every team site in it, since teammates read team sites through
        the team's owner rather than through subscriptions of their own."""
        flat_folders = flatten_tree(self.personal_tree, feeds=feeds, inactive_feeds=inactive_feeds)
        if self.team:
            team_flat_folders = flatten_tree([{self.team.root_title: self.team.tree}])
            del team_flat_folders[" "]
            flat_folders.update(team_flat_folders)
        return flat_folders

    def find_feed_folders(self, feed_id):
        return tree_feed_folders(self.tree, feed_id)

    def feed_folder_mapping(self):
        return tree_feed_folder_mapping(self.tree)

    def feed_ids_under_folder_slug(self, slug):
        """UserSubscriptionFolders.feed_ids_under_folder_slug, for the person's own folders first. A slug names a team
        folder only when none of their own folders has it, so an address made for one of their own folders keeps
        meaning that folder and nothing else after they join a team."""
        feed_ids, folder_title = tree_feed_ids_under_folder_slug(self.personal_tree, slug)
        if folder_title or not self.team:
            return feed_ids, folder_title
        return tree_feed_ids_under_folder_slug([{self.team.root_title: self.team.tree}], slug)

    def personal_feed_ids(self):
        """The feeds placed in the person's own folders, leaving out sites that are only in their team's folders."""
        return set(tree_feed_ids(self.personal_tree))

    def team_folder_for(self, path_or_leaf):
        """The team_folders entry (TeamOverlay.folders) a folder names, or None when it names none. A list is an
        explicit path. A string is a full flat path, or a leaf title, which names a team folder only when exactly
        one team folder has that leaf and none of the person's own folders does, compared without case as
        utils/feed_functions.py add_object_to_folder compares leaves."""
        if not self.team:
            return None
        if isinstance(path_or_leaf, list):
            return self.team.folders.get(" - ".join(path_or_leaf))
        if path_or_leaf in self.team.folders:
            return self.team.folders[path_or_leaf]
        leaf = path_or_leaf.lower()
        matches = [info for info in self.team.folders.values() if info["path"][-1].lower() == leaf]
        if len(matches) != 1:
            return None
        if leaf in {title.lower() for title in tree_folder_titles(self.personal_tree)}:
            return None
        return matches[0]

    def folder_icons(self, personal_icons):
        """The feed list's folder_icons: the person's own icons, plus each team folder's icon under the leaf title
        the web looks icons up by and under its full path, wherever the person hasn't set an icon of their own on
        that title."""
        if not self.team:
            return personal_icons
        merged = dict(personal_icons)
        for path, icon in self.team.icons.items():
            for title in (self.team.folders[path]["path"][-1], path):
                if title not in merged:
                    merged[title] = dict(icon, folder_title=title)
        return merged


def resolve_folders(user, usf=None, folder_paths=None):
    """A person's folders with their team's folders merged in (ResolvedFolders). user is a User or a user id. usf is
    their UserSubscriptionFolders row when the caller already has it, False when the caller looked and they have
    none, or None to look it up here.

    folder_paths is for a caller that looks folders up only by flat path, as folder scoped training and folder auto
    mark read do for every subscription and story: the paths it will look up. The team's top level folder never
    takes the title of one of the person's own (apps/team/folders.py settled_root_title), so only a path that names
    none of their own folders can name a team folder, and when every path names one of theirs the team is not
    looked up at all.

    Cost of the team part: nothing for an account without Premium Pro, which no teammate lacks
    (apps/team/grants.py), one indexed query for a Pro account on no team, and that query and one cache read for a
    teammate. Given a user id, the row is read with the account's profile joined, so telling whether the account
    has Pro costs no query of its own; only an id with no row to read makes the team query whatever the plan.
    """
    # folders.py: apps.reader.models imports this module, and apps/team/folders.py imports apps.reader.models.
    from apps.reader.models import UserSubscriptionFolders
    from apps.team.folders import team_overlay

    profile = None
    if isinstance(user, int):
        user_id = user
        if usf is None:
            usf = (
                UserSubscriptionFolders.objects.select_related("user__profile")
                .filter(user_id=user_id)
                .first()
            )
            if usf:
                profile = usf.user.profile
    else:
        user_id = user.pk
        if usf is None:
            usf = UserSubscriptionFolders.objects.filter(user_id=user_id).first()
    personal = usf or None
    personal_tree = json.decode(personal.folders) if personal else []
    team = None
    if folder_paths is None or not set(folder_paths) <= set(flatten_tree(personal_tree)):
        team = team_overlay(user, personal_tree, profile=profile)
    return ResolvedFolders(personal, personal_tree, team)
