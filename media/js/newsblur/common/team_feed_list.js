// team_feed_list.js: how the feed list treats the team's folders (apps/team). The server merges the team's folders
// into a teammate's feed list as one more top level folder, named for the team (apps/reader/folders.py
// resolve_folders), and describes each of them in the feed list's team_folders, keyed by flat path the way
// UserSubscriptionFolders.flatten_folders names a folder. These rules decide where that folder sits, which menu
// each kind of row gets for each role, and what the reader saves as its own folder order. They are kept free of
// the DOM and Backbone so node/tests/team_feed_list.test.js can check them directly. An account on no team has no
// team_folders, and every rule here then leaves the reader exactly as it is.
(function (root, factory) {
    var api = factory();

    root.NEWSBLUR = root.NEWSBLUR || {};
    root.NEWSBLUR.team_feed_list = api;

    if (typeof module !== 'undefined' && module.exports) {
        module.exports = api;
    }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    // team_feed_list.js: apps/reader/folders.py joins a folder's titles with this to name its flat path.
    var PATH_SEPARATOR = ' - ';

    function root_title(team_folders) {
        if (!team_folders) return null;
        var titles = Object.keys(team_folders);
        for (var i = 0; i < titles.length; i++) {
            if (team_folders[titles[i]].root) return titles[i];
        }
        return null;
    }

    function root_entry(team_folders) {
        var title = root_title(team_folders);
        return title === null ? null : team_folders[title];
    }

    // The team folder at this path of titles from the top level down, or null for one of the person's own.
    function entry_for_path(team_folders, path) {
        if (!team_folders || !path || !path.length) return null;
        if (path[0] !== root_title(team_folders)) return null;
        return team_folders[path.join(PATH_SEPARATOR)] || null;
    }

    // The team's folder sits above every row of the person's own at the top level, whatever order the server's
    // folder list has, so it can't be mistaken for one of theirs. Returns -1 or 1 when one of the two titles is
    // the team's, and 0 to leave the order to the reader's own rules.
    function pinned_first(title_a, title_b, team_root_title) {
        if (team_root_title === null || team_root_title === undefined) return 0;
        if (title_a === team_root_title && title_b !== team_root_title) return -1;
        if (title_b === team_root_title && title_a !== team_root_title) return 1;
        return 0;
    }

    // The menu a feed list row gets. kind is "folder" or "feed". place says where the row is:
    //   team: the team's top level entry (it carries this person's role and can_edit, which the server sets for the
    //     owner and managers, and for members while the team lets them edit its folders), or nothing on no team
    //   folder: the team folder entry of a folder row, or of the folder a site row is placed in, or nothing
    //   team_site: whether a site row's site is a team site, wherever this row places it
    //   exception: whether a site row's site has a fetch problem to fix
    // Returns null for the reader's own menu as it is, {extra: [...]} for the reader's own menu with those items
    // added, or {items: [...]} for a team menu made of exactly those items. Items that act on the team through the
    // team endpoints (apps/team/urls.py) start with team_; the rest are the reader's own items, sent to the
    // reader's own endpoints, which act on the team for a team site (apps/team/site_settings.py).
    function menu(kind, place) {
        place = place || {};
        var team = place.team;
        if (!team) return null;
        var manager = !!team.can_edit;

        // team_feed_list.js: anyone holding a seat makes, changes and removes the rule of a team folder they get or of
        // a site in one (apps/team/notify_edits.py), so every teammate's team folder and team site menus have
        // "Notifications for the team" (team_notifications), and on a team site it sits above the person's own.
        if (kind == 'folder') {
            if (!place.folder) return manager ? { extra: ['move_to_team'] } : null;
            if (!manager) {
                return { items: ['mark_read', 'separator', 'folder_settings', 'team_notifications', 'separator', 'managed'] };
            }
            // team_feed_list.js: the reader's own folder settings keep a team folder's auto mark read, mark unread
            // and RSS feed; the team's icon is set in its team folder settings (reader_team.js), so the reader's
            // dialog leaves out its icon tab there (reader_feed_exception.js team_folder).
            var items = ['mark_read', 'team_add_site', 'team_add_folder', 'separator', 'folder_settings', 'team_settings', 'team_notifications'];
            // team_feed_list.js: the top level folder takes the team's name, so it is renamed with the team and is
            // never moved or deleted (apps/team/folder_edits.py top_level_folder).
            if (!place.folder.root) {
                items = items.concat(['separator', 'team_move', 'team_rename', 'team_delete']);
            }
            return { items: items };
        }

        if (!place.team_site) return manager ? { extra: ['move_to_team'] } : null;
        var site_items = [];
        if (place.exception && manager) site_items.push('exception', 'separator');
        site_items = site_items.concat([
            'mark_read', 'reload', 'separator', 'stats', 'site_settings', 'team_notifications', 'notifications', 'separator',
            'team_note', 'train', 'mute', 'rename', 'separator'
        ]);
        if (!place.folder) {
            // team_feed_list.js: a private placement of a team site. Its folders are the person's own.
            site_items.push('change_folders', 'delete');
        } else if (manager) {
            site_items.push('team_change_folders', 'team_remove');
        } else {
            site_items.push('managed');
        }
        return { items: site_items };
    }

    // The folder order the reader saves for the person, from the tree it has drawn: everything but the team's
    // folder, which is the team's and arranged only through the team's own folder changes (apps/reader/views.py
    // save_feed_order).
    function saved_order(folders, team_folders) {
        var team_root_title = root_title(team_folders);
        if (team_root_title === null) return folders;
        return folders.filter(function (item) {
            return !(item && typeof item == 'object' && Object.keys(item).length == 1 &&
                Object.prototype.hasOwnProperty.call(item, team_root_title));
        });
    }

    // The team folders a person can choose to move one of their own folders or sites into: the ones the feed list
    // shows them, the top level folder first, then each folder followed by the folders inside it, alphabetically.
    function move_destinations(team_folders) {
        var team_root_title = root_title(team_folders);
        if (team_root_title === null) return [];
        var folders = Object.keys(team_folders).map(function (flat_path) {
            var entry = team_folders[flat_path];
            return {
                id: entry.id,
                root: !!entry.root,
                title: entry.path[entry.path.length - 1],
                path: entry.path,
                depth: entry.path.length - 1,
                read_mode: entry.read_mode
            };
        });
        folders.sort(function (a, b) {
            var length = Math.min(a.path.length, b.path.length);
            for (var i = 0; i < length; i++) {
                var title_a = a.path[i].toLowerCase();
                var title_b = b.path[i].toLowerCase();
                if (title_a != title_b) return title_a < title_b ? -1 : 1;
            }
            return a.path.length - b.path.length;
        });
        return folders;
    }

    // The value a team folder's option has in a folder picker (reader_utils.js make_folders with team_values). An
    // option of the person's own folder is "river:<title>", so a team folder is named by its id instead, which no
    // folder of theirs can have: a private folder and a team folder with one name stay two choices. The team's top
    // level folder of a team with no folders yet has no id.
    function option_value(entry) {
        return 'team:' + (entry.id === null || entry.id === undefined ? 'root' : entry.id);
    }

    // Whether a picked value names a team folder (option_value), whether or not the team still has that folder. One
    // that no longer finds its folder (entry_for_option_value) is a destination that changed, never one of the
    // person's own folders.
    function is_option_value(value) {
        return typeof value == 'string' && value.indexOf('team:') === 0;
    }

    // The team folder entry a picked option names, or null when it names one of the person's own folders.
    function entry_for_option_value(team_folders, value) {
        if (!team_folders || !is_option_value(value)) return null;
        var titles = Object.keys(team_folders);
        for (var i = 0; i < titles.length; i++) {
            if (option_value(team_folders[titles[i]]) === value) return team_folders[titles[i]];
        }
        return null;
    }

    // team_feed_list.js: the hue reader_team.js make_avatar gives a username, so a face is the same color here
    // as in the team dialog.
    function hue(username) {
        return (username || '').split('').reduce(function (sum, letter) {
            return (sum * 31 + letter.charCodeAt(0)) % 360;
        }, 0);
    }

    return {
        PATH_SEPARATOR: PATH_SEPARATOR,
        root_title: root_title,
        root_entry: root_entry,
        entry_for_path: entry_for_path,
        pinned_first: pinned_first,
        menu: menu,
        saved_order: saved_order,
        move_destinations: move_destinations,
        option_value: option_value,
        is_option_value: is_option_value,
        entry_for_option_value: entry_for_option_value,
        hue: hue
    };
});
