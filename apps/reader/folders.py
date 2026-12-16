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


def iter_tree_paths(tree, parent=()):
    """Every folder's titles from the top level down, as lists, each folder before the folders inside it."""
    for item in tree:
        if isinstance(item, dict):
            for title, children in item.items():
                path = [*parent, title]
                yield path
                yield from iter_tree_paths(children, path)


def retitled_path(flat_path, root_title, new_root_title):
    """A flat path under the top level folder root_title, with that first title new_root_title: a team folder's path
    on one teammate's account as another's feed list names it, since each may see the team's top level folder under
    a title of their own (apps/team/folders.py settled_root_title). Any other path is as it was."""
    if root_title == new_root_title:
        return flat_path
    if flat_path == root_title:
        return new_root_title
    if flat_path.startswith(root_title + " - "):
        return new_root_title + flat_path[len(root_title) :]
    return flat_path


# folders.py: team_folder_matches given no parent title, so any folder with the title matches wherever it is.
ANY_PARENT = object()


def names_own_folder(personal_tree, folder):
    """Whether a folder a request names, by its titles from the top level down or by one title, is the top level or
    one of the person's own folders, personal_tree. The team's top level folder never takes the title of one of their
    own top level folders (apps/team/folders.py settled_root_title), so a folder that is names none of the team's.
    """
    if not folder or (isinstance(folder, str) and not folder.strip()):
        return True
    if isinstance(folder, list):
        return folder[0].lower() in {
            title.lower() for item in personal_tree if isinstance(item, dict) for title in item
        }
    return any(_names(path, folder, ANY_PARENT) for path in iter_tree_paths(personal_tree))


def _names(path, title, parent):
    """Whether a folder at path is the one an older call names by title, its leaf or its whole flat path, and by its
    parent's title when parent is given, "" for the top level."""
    if " - ".join(path).lower() != title.lower() and path[-1].lower() != title.lower():
        return False
    if parent is ANY_PARENT or parent is None:
        return True
    if not parent.strip():
        return len(path) == 1
    return len(path) > 1 and path[-2].lower() == parent.lower()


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
        """UserSubscriptionFolders.flatten_folders over the merged tree. feeds and inactive_feeds filter the team's
        folders as they filter the person's own: a feed list's feeds hold a teammate's team sites too, as the team
        owner's subscriptions (apps/team/accounts.py), so a site the team muted is listed only with the inactive
        ones."""
        flat_folders = flatten_tree(self.personal_tree, feeds=feeds, inactive_feeds=inactive_feeds)
        if self.team:
            team_flat_folders = flatten_tree(
                [{self.team.root_title: self.team.tree}], feeds=feeds, inactive_feeds=inactive_feeds
            )
            del team_flat_folders[" "]
            flat_folders.update(team_flat_folders)
        return flat_folders

    def team_flatten_folders(self):
        """flatten_folders of the team's folders alone, the team's top level folder by its title here: the folders
        whose training scores the team's sites (apps/analyzer/models.py ClassifierContext). {} on no team."""
        if not self.team:
            return {}
        team_flat_folders = flatten_tree([{self.team.root_title: self.team.tree}])
        del team_flat_folders[" "]
        return team_flat_folders

    @property
    def team_root(self):
        """The flat path of the team's top level folder in the merged tree, or None when it holds no team folder.
        Every team folder's flat path is it or starts with it and " - " (apps/reader/models.py
        UserSubscription._resolve_folder_auto_mark_read)."""
        return self.team.root_title if self.team else None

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

    def with_personal_tree(self, personal_tree):
        """The merged folders once the person's own folders have become personal_tree, with the team's top level
        folder as this already holds it: what an edit of their own folders answers with, at no cost."""
        return ResolvedFolders(self.personal, personal_tree, self.team).tree

    def team_folder_matches(self, folder, parent=ANY_PARENT):
        """The team_folders entries (TeamOverlay.folders) a folder named by a personal folder endpoint names, or None
        when it names one of the person's own folders or none of the team's.

        A list is an explicit path, which is the team's when it starts with the title of the team's top level folder,
        a title none of the person's own top level folders has (apps/team/folders.py settled_root_title): its entry,
        or no entry when no folder the person sees is there now. A string is a leaf title, or a full flat path, and
        names the team's folders only when it names none of the person's own, so an older call made for one of their
        own folders keeps meaning it. parent is the leaf title of the folder's parent, "" for the top level, for the
        older calls that name a folder by its title and its parent's (rename_folder, delete_folder,
        move_folder_to_folder). Titles are compared without case, as utils/feed_functions.py add_object_to_folder
        compares them. More than one entry means a leaf title several team folders share."""
        if not self.team:
            return None
        if isinstance(folder, list):
            if not folder or folder[0] != self.team.root_title:
                return None
            entry = self.team.folders.get(" - ".join(folder))
            return [entry] if entry else []
        title = (folder or "").strip()
        if not title:
            return None
        if any(_names(path, title, parent) for path in iter_tree_paths(self.personal_tree)):
            return None
        matches = [entry for entry in self.team.folders.values() if _names(entry["path"], title, parent)]
        return matches or None

    def team_folder_for(self, path_or_leaf):
        """The team_folders entry (TeamOverlay.folders) a folder names, or None when it names none: a folder
        team_folder_matches finds exactly one of."""
        matches = self.team_folder_matches(path_or_leaf)
        return matches[0] if matches and len(matches) == 1 else None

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


class RecountFolders:
    """One account's folder auto mark read settings and folders, each read at most once however many steps of one
    recount ask for them (apps/reader/models.py UserSubscription.calculate_feed_scores: the auto mark read cutoff,
    the unread story hashes and folder scoped training). user is a User or a user id, as resolve_folders takes it.
    The team is looked up only for a path none of the account's own folders has, as resolve_folders gates it, and
    then once."""

    def __init__(self, user):
        self.user = user
        self._settings = None
        self._resolved = None
        self._own_paths = None
        self._team_asked = False

    def settings(self):
        """{folder title: auto mark read days} of the account's folder settings (MFolderAutoMarkRead)."""
        # folders.py: apps.reader.models imports this module.
        from apps.reader.models import MFolderAutoMarkRead

        if self._settings is None:
            user_id = self.user if isinstance(self.user, int) else self.user.pk
            self._settings = {
                setting.folder_title: setting.auto_mark_read_days
                for setting in MFolderAutoMarkRead.get_folder_settings_for_user(user_id)
            }
        return self._settings

    def resolved(self, folder_paths):
        """The account's folders (ResolvedFolders) for a step that looks up only these flat paths."""
        folder_paths = set(folder_paths)
        if self._resolved is None:
            self._resolved = resolve_folders(self.user, folder_paths=folder_paths)
            self._own_paths = set(flatten_tree(self._resolved.personal_tree))
            self._team_asked = not folder_paths <= self._own_paths
        elif not self._team_asked and not folder_paths <= self._own_paths:
            # folders.py: a User's own folders are kept; a user id reads them again with its profile, so telling
            # whether it has Pro still costs no query of its own.
            usf = None if isinstance(self.user, int) else (self._resolved.personal or False)
            self._resolved = resolve_folders(self.user, usf=usf, folder_paths=folder_paths)
            self._team_asked = True
        return self._resolved


def own_folder_leaf(user, personal_tree, folder):
    """For an older call that files a site in a folder named by its title (the bookmarklet, the API and IFTTT adds,
    newsletters, web feeds), the title to file it under among this User's own folders, personal_tree, which this may
    add a folder to. Their team's folders are never in personal_tree, so a title that names one of the team's folders
    and none of their own would file the site nowhere (utils/feed_functions.py add_object_to_folder): it becomes a
    top level folder of their own instead, and the title of the team's top level folder, which none of their own top
    level folders may take, files the site at their own top level. Any other title is left as it is."""
    if not isinstance(folder, str) or not folder.strip():
        return folder
    if any(_names(path, folder, ANY_PARENT) for path in iter_tree_paths(personal_tree)):
        return folder
    team = _team_overlay(user, personal_tree)
    if not team:
        return folder
    matches = [entry for entry in team.folders.values() if _names(entry["path"], folder, ANY_PARENT)]
    if not matches:
        return folder
    # folders.py: the team folder's own title, also when the call named it by its flat path, whose " - " would make
    # a top level folder of theirs share that flat path.
    title = matches[0]["path"][-1]
    if title.lower() == team.root_title.lower():
        return ""
    if not any(path[-1].lower() == title.lower() for path in iter_tree_paths(personal_tree)):
        personal_tree.append({title: []})
    return title


def team_root_title(user, personal_tree=None):
    """The title of the team's top level folder in this User's feed list, or None when they hold no seat on an active
    team. Nothing is read for an account without Premium Pro, and personal_tree, their own folders, is read only for
    an account with it when the caller doesn't give it."""
    if not user.profile.is_pro:
        return None
    if personal_tree is None:
        personal_tree = resolve_folders(user).personal_tree
    team = _team_overlay(user, personal_tree)
    return team.root_title if team else None


def own_top_level_title(title, root_title):
    """The title for a top level folder of a person's own that an older call makes (newsletters, categories, an OPML
    import, the bookmarklet's new folder): title, numbered when it is root_title, the title of their team's top level
    folder (team_root_title), which none of their own top level folders may take, so the two never share a flat
    path."""
    if not root_title or title.strip().lower() != root_title.lower():
        return title
    return "%s 2" % title


def _team_overlay(user, personal_tree):
    """The TeamOverlay of a User, read the way resolve_folders reads it: nothing for an account without Pro."""
    from apps.team.folders import team_overlay

    return team_overlay(user, personal_tree)


def move_folder_path(user_id, old_path, new_path, profile=None, tree=None):
    """Move what one account keeps under a folder's place from old_path to new_path, each a list of titles from the
    top level down, once the folder is at new_path: a rename or a move of one of their own folders, or of one of their
    team's (apps/team/tasks.py MoveTeamFolderPaths), each account under its own title for the team's top level folder.

    Kept under the folder's flat path, and moved for every folder inside it too:
    - folder scoped training and AI prompts, under the account's classifier lock (apps/analyzer/models.py)
    - folder auto mark read settings (MFolderAutoMarkRead), where the folder's own setting replaces one an old folder
      left at the new path
    - classifier notifications scoped to the folder (MUserClassifierNotification)
    Kept under the folder's title, which the web names folders by, or its flat path, which the apps can:
    - folder icons (MFolderIcon), collapsed folders (Profile.collapsed_folders), the web's view settings for the
      folder's river (Profile.view_settings), dashboard rivers (MDashboardRiver), saved searches (MSavedSearch) and
      the briefing's folder source (MBriefingPreferences)
    A title follows a rename only while no other folder the account sees still has it, since it names that folder
    too, and a move leaves it as it is. Where the new place already has one of these, the one there stays.

    profile is the account's Profile when the caller has it loaded, and tree the account's merged folders after the
    change (ResolvedFolders.tree) when the caller has them, so neither is read here."""
    # folders.py: apps.reader.models imports this module, and these import apps.reader.models.
    from mongoengine.errors import NotUniqueError
    from pymongo import ReadPreference

    from apps.analyzer.models import (
        SCOPED_CLASSIFIER_CLASSES,
        MClassifierHiddenText,
        MClassifierPrompt,
        classifier_write_lock,
        move_classifier,
    )
    from apps.briefing.models import MBriefingPreferences
    from apps.notifications.models import MUserClassifierNotification
    from apps.profile.models import MDashboardRiver, Profile
    from apps.reader.models import MFolderAutoMarkRead, MFolderIcon
    from apps.rss_feeds.models import MSavedSearch

    old_path, new_path = list(old_path), list(new_path)
    if old_path == new_path:
        return
    old_flat, new_flat = " - ".join(old_path), " - ".join(new_path)
    title_renamed = old_path[-1] != new_path[-1]
    title_still_used = []

    def moved_path(name):
        """Where a flat path at or below the folder's goes, or None."""
        if name == old_flat or name.startswith(old_flat + " - "):
            return new_flat + name[len(old_flat) :]
        return None

    def moved_name(name):
        """Where a name that is a folder's title or its flat path goes, or None."""
        if len(old_path) > 1 or name != old_flat:
            moved = moved_path(name)
            if moved is not None:
                return moved
        if not title_renamed or name != old_path[-1]:
            return None
        if not title_still_used:
            folders = tree if tree is not None else resolve_folders(user_id).tree
            title_still_used.append(old_path[-1] in tree_folder_titles(folders))
        return None if title_still_used[0] else new_path[-1]

    def move_documents(documents, field, mover, replace=False):
        """Give each document its new name, deepest first so a folder moved below its old place doesn't meet itself.
        A document already at the new name stays, or with replace gives way to the one moving. Older documents can
        have no name, and keep it."""
        moves = []
        for document in documents:
            old_name = getattr(document, field)
            name = mover(old_name) if isinstance(old_name, str) else None
            if name is not None:
                moves.append((len(old_name), document, name))
        for _, document, name in sorted(moves, key=lambda move: -move[0]):
            setattr(document, field, name)
            try:
                document.save()
            except NotUniqueError:
                if not replace:
                    type(document).objects(pk=document.pk).delete()
                    continue
                type(document).objects(user_id=user_id, **{field: name}).delete()
                document.save()

    with classifier_write_lock(user_id):
        for model in [*SCOPED_CLASSIFIER_CLASSES, MClassifierHiddenText, MClassifierPrompt]:
            field = "folder_id" if model is MClassifierPrompt else "folder_name"
            lookup = {"user_id": user_id, field + "__startswith": old_flat}
            if model is not MClassifierPrompt:
                lookup["scope"] = "folder"
            rules = model.objects(**lookup).read_preference(ReadPreference.PRIMARY)
            for rule in list(rules):
                moved = moved_path(getattr(rule, field))
                if moved is not None:
                    move_classifier(rule, field, moved)

    move_documents(MFolderAutoMarkRead.objects(user_id=user_id), "folder_title", moved_path, replace=True)
    move_documents(
        MUserClassifierNotification.objects(user_id=user_id, scope="folder"), "folder_name", moved_path
    )
    move_documents(MFolderIcon.objects(user_id=user_id), "folder_title", moved_name)

    def moved_river(river_id):
        """Where a river named "river:<folder>", or a search of one, "search:river:<folder>:<query>", goes."""
        prefix, rest = (
            ("search:", river_id[len("search:") :]) if river_id.startswith("search:") else ("", river_id)
        )
        query = ""
        if prefix:
            rest, separator, query = rest.rpartition(":")
            query = separator + query
        if not rest.startswith("river:"):
            return None
        moved = moved_name(rest[len("river:") :])
        return None if moved is None else "%sriver:%s%s" % (prefix, moved, query)

    move_documents(MDashboardRiver.objects(user_id=user_id), "river_id", moved_river)
    move_documents(MSavedSearch.objects(user_id=user_id), "feed_id", moved_river)

    briefing = MBriefingPreferences.objects(user_id=user_id).first()
    if briefing and (briefing.story_sources or "").startswith("folder:"):
        moved = moved_name(briefing.story_sources[len("folder:") :])
        if moved is not None:
            briefing.story_sources = "folder:%s" % moved
            briefing.save()

    if profile is None:
        profile = Profile.objects.filter(user_id=user_id).only("collapsed_folders", "view_settings").first()
    if not profile:
        return
    changed = {}
    collapsed_folders = json.decode(profile.collapsed_folders or "[]")
    moved_collapsed = []
    for name in collapsed_folders:
        moved = moved_name(name) if isinstance(name, str) else None
        name = name if moved is None else moved
        if name not in moved_collapsed:
            moved_collapsed.append(name)
    if moved_collapsed != collapsed_folders:
        changed["collapsed_folders"] = json.encode(moved_collapsed)
    view_settings = json.decode(profile.view_settings or "{}")
    moved_settings = {}
    # folders.py: a setting already at the new place stays, and the moving one goes with its old key, so a folder
    # made at the old place later starts without it.
    for key, setting in view_settings.items():
        moved = moved_river(key)
        if moved is None:
            moved_settings.setdefault(key, setting)
        elif moved not in view_settings:
            moved_settings[moved] = setting
    if moved_settings != view_settings:
        changed["view_settings"] = json.encode(moved_settings)
    if changed:
        # folders.py: only these columns, so a profile loaded before a payment or a seat change writes nothing back.
        Profile.objects.filter(pk=profile.pk).update(**changed)
        for field, value in changed.items():
            setattr(profile, field, value)
