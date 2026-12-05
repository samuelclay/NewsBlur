"""Icons for the folders a reorganization leaves without one.

A proposal's "icons" section (apps/reorganize/plan.py) gives a folder that would show no icon one of
the icon picker's preset icons (media/js/newsblur/common/icon_picker.js): a Lucide outline icon
("lucide") or a Heroicons solid one ("heroicons-solid"), never an emoji, in a color from the
picker's palette. apps/reorganize/generate.py asks the model for one for each of bare_folders(), or
for a run on a team's folders bare_team_folders(), and chosen_icons() keeps only what a reader could
have picked by hand. apps/reorganize/apply.py gives a
folder its approved icon under the folder's own name, as the web saves one, only while the folder
still shows none.

The names and colors come from the picker's own source, read once per process, so the model is never
offered an icon the picker doesn't have.
"""

import os
import re
from collections import Counter
from functools import lru_cache

from django.conf import settings

from apps.reader.models import MFolderIcon
from apps.reorganize import prompts
from apps.reorganize.derive import final_folders
from apps.reorganize.plan import (
    ICON_SETS,
    RESERVED_FOLDER_NAMES,
    FolderTree,
    is_icon,
    team_names,
)
from apps.reorganize.sites import folder_label
from apps.reorganize.state import PATH_SEPARATOR, carried_keys
from utils import log as logging

ICON_PICKER = os.path.join("js", "newsblur", "common", "icon_picker.js")
# The picker's list of categories for each set, every category's "icons" a list of names.
SET_LISTS = {"lucide": "PRESET_ICON_CATEGORIES", "heroicons-solid": "FILLED_ICON_CATEGORIES"}
# An icon is drawn in its color on the feed list, light or dark by theme, so only the palette's colors
# with at least MIN_CONTRAST against both are offered: white, and the darkest theme's sidebar
# (--nb-dark-surface in media/css/reader/graymode.css). Contrast is measured as WCAG measures it.
LIGHT_BACKGROUND = "#ffffff"
DARK_BACKGROUND = "#282828"
MIN_CONTRAST = 2.5
# How many of a folder's site titles the model judges its subject by.
SITES_SHOWN = 8


@lru_cache(maxsize=1)
def choices():
    """{"icons": {set: frozenset of names}, "colors": tuple of "#rrggbb"}, what the model is offered,
    from the icon picker's source. Both are empty when it can't be read or no longer lists them the
    way this reads it, so no icon is asked for, and that is logged."""
    try:
        with open(os.path.join(settings.MEDIA_ROOT, ICON_PICKER), encoding="utf-8") as picker:
            source = picker.read()
    except OSError as error:
        logging.error(" ---> ~FRReorganize could not read the icon picker: %s" % type(error).__name__)
        return {"icons": {}, "colors": ()}
    icons = {icon_set: _listed_icons(source, SET_LISTS[icon_set]) for icon_set in ICON_SETS}
    colors = tuple(
        color
        for color in _palette(source)
        if _contrast(color, LIGHT_BACKGROUND) >= MIN_CONTRAST
        and _contrast(color, DARK_BACKGROUND) >= MIN_CONTRAST
    )
    if not all(icons.values()) or not colors:
        logging.error(" ---> ~FRReorganize found no icons or colors in the icon picker")
        return {"icons": {}, "colors": ()}
    return {"icons": icons, "colors": colors}


def _listed_icons(source, list_name):
    block = re.search(r"\b%s\s*:\s*\[(.*?)\n\s*\]" % list_name, source, re.S)
    names = []
    for icons in re.findall(r"\bicons\s*:\s*\[([^\]]*)\]", block.group(1) if block else ""):
        names += re.findall(r"['\"]([a-z0-9-]+)['\"]", icons)
    return frozenset(names)


def _palette(source):
    block = re.search(r"\bCOLOR_PALETTE\s*:\s*\[(.*?)\]", source, re.S)
    colors = re.findall(r"['\"](#[0-9a-fA-F]{6})['\"]", block.group(1) if block else "")
    return list(dict.fromkeys(color.lower() for color in colors))


def _contrast(color, background):
    lighter, darker = sorted((_luminance(color), _luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def _luminance(color):
    def channel(value):
        value /= 255
        return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (int(color[index : index + 2], 16) for index in (1, 3, 5))
    return 0.2126 * channel(red) + 0.7152 * channel(green) + 0.0722 * channel(blue)


def is_allowed(entry):
    """Whether an icon entry names a folder and an icon and color choices() offers."""
    offered = choices()
    return (
        is_icon(entry)
        and entry["icon"] in offered["icons"].get(entry["set"], ())
        and entry["color"] in offered["colors"]
    )


def icon_titles(user_id):
    """The folder titles the user's folder icons are saved under, leaving out any set to show none.
    Only the titles are read, not an uploaded icon's image."""
    return {
        title
        for title in MFolderIcon.objects(user_id=user_id, icon_type__nin=["none", None]).scalar(
            "folder_title"
        )
        if isinstance(title, str)
    }


def shows_icon(path, titles):
    """Whether the folder at `path` shows one of the icons saved under `titles`: by its own name, as
    the web saves one, or by its full path, as a mobile app may."""
    return path[-1] in titles or PATH_SEPARATOR.join(path) in titles


def shared_names(folders, team_names=()):
    """The folder names more than one folder of the stored list `folders` has, and `team_names`, the
    own names of the person's team folders (plan.team_names()). The web finds a folder's icon by its
    own name alone, a team folder's too (apps/reader/folders.py ResolvedFolders.folder_icons), so an
    icon saved for one of them would show on every one."""
    counts = Counter(path[-1] for path in FolderTree.from_list(folders).folder_keys().values())
    return {name for name, count in counts.items() if count > 1} | set(team_names)


def needs_icon(path, titles, shared):
    """Whether the folder at `path` shows none of the icons saved under `titles` and can be given one
    of its own: its name is neither one of `shared` (shared_names()) nor one of RESERVED_FOLDER_NAMES,
    which the web saves a built-in river's settings under, and is short enough to save an icon under
    (MFolderIcon.folder_title in apps/reader/models.py), which a folder's name need not be."""
    return (
        not shows_icon(path, titles)
        and path[-1] not in shared
        and path[-1] not in RESERVED_FOLDER_NAMES
        and len(path[-1]) <= MFolderIcon.folder_title.max_length
    )


def bare_folders(user_id, folders, proposal, locks):
    """The open folders `proposal` leaves the user (derive.final_folders()) that need an icon
    (needs_icon()), in the new tree's order. An icon the user has follows its folder through a
    rename or move, as apps/reorganize/state.py carries it, so that folder has one, and a new folder
    whose name already has an icon shows that one. Reads the user's folder icons from MongoDB."""
    after = final_folders(folders, proposal, locks)
    titles = carried_keys(
        icon_titles(user_id), after["path_changes"], folders, after["tree"], team_names(locks)
    )
    shared = shared_names(after["tree"], team_names(locks))
    return [folder for folder in after["folders"] if needs_icon(folder["path"], titles, shared)]


def bare_team_folders(folders, proposal, locks, icon_paths):
    """bare_folders() for a run on a team's folders (apps/reorganize/team_scope.py), whose stored list
    is `folders`: the open folders `proposal` leaves the team that show no icon, in the new tree's
    order. A team folder shows the icon kept on its own TeamFolder row, which stays with the folder
    through a rename or a move, so an existing folder needs one when its path now is not among
    `icon_paths` (TeamRunScope.icon_paths), and every new folder does. A person's own folder icons
    and the names folders share play no part. Reads nothing."""
    after = final_folders(folders, proposal, locks)
    shown = {
        key for key, path in FolderTree.from_list(folders).folder_keys().items() if tuple(path) in icon_paths
    }
    return [folder for folder in after["folders"] if folder["key"] not in shown]


def request(folders, sites):
    """The (system, content, schema) of the call that picks an icon for each of `folders`, as
    bare_folders() lists them, each shown by its key, its path and the titles of up to SITES_SHOWN of
    the `sites` (apps/reorganize/sites.py) it will hold."""
    titles = {site.feed_id: site.title for site in sites}
    lines = []
    for folder in folders:
        shown = [titles[feed_id] for feed_id in folder["feed_ids"] if feed_id in titles][:SITES_SHOWN]
        lines.append({"id": folder["key"], "name": folder_label(folder["path"]), "sites": shown})
    offered = choices()
    return (
        prompts.icon_system(offered["icons"], offered["colors"]),
        prompts.icon_content(lines),
        prompts.ICON_SCHEMA,
    )


def chosen_icons(entries, keys):
    """The model's `entries` as icon entries, {"folder", "set", "icon", "color"}, for the folders
    whose `keys` it was asked about, the first for each folder only. One that names another folder,
    or an icon or color choices() doesn't offer, as an emoji is not, is dropped. Names and colors
    are taken in lower case, the way the picker writes them."""
    chosen, seen = [], set()
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        icon = {
            "folder": entry.get("folder"),
            "set": entry.get("set"),
            "icon": entry["icon"].strip().lower() if isinstance(entry.get("icon"), str) else None,
            "color": entry["color"].strip().lower() if isinstance(entry.get("color"), str) else None,
        }
        if icon["folder"] in keys and icon["folder"] not in seen and is_allowed(icon):
            seen.add(icon["folder"])
            chosen.append(icon)
    return chosen


def with_icons(proposal, icons, folders):
    """`proposal` with `icons`, entries as chosen_icons() gives them, as its "icons", numbered "i1",
    "i2", ... in their order. A proposal built from an answer with nothing usable has no folder
    entries, and an icon names its folder by one, so each existing folder an icon names gets its
    entry from the stored list `folders`."""
    paths = FolderTree.from_list(folders).folder_keys()
    proposal = dict(proposal, folders=dict(proposal.get("folders") or {}))
    numbered = []
    for index, icon in enumerate(icons, 1):
        numbered.append(
            {"id": "i%d" % index, **{name: icon[name] for name in ("folder", "set", "icon", "color")}}
        )
        if icon["folder"] in paths and icon["folder"] not in proposal["folders"]:
            proposal["folders"][icon["folder"]] = {"path": paths[icon["folder"]]}
    proposal["icons"] = numbered
    return proposal
