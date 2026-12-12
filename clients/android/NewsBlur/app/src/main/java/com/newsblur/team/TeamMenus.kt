package com.newsblur.team

import androidx.annotation.DrawableRes
import androidx.annotation.StringRes
import com.newsblur.R

/**
 * TeamMenus.kt: which menu a feed list row gets on a team, the rules of the web's
 * media/js/newsblur/common/team_feed_list.js menu and reader.js make_team_menu_item. Who may change the team's
 * folders is the server's answer, can_edit on the team's top level entry (the owner and managers always, members while
 * the team lets them), never the role. An account on no team gets null for every row: the app's own menus, unchanged.
 */
object TeamMenus {
    enum class Kind { FOLDER, SITE }

    /**
     * Where a row is. team: the person's team, or null on no team. folder: the team folder of a folder row, or of the
     * folder a site row is placed in, or null for one of the person's own. teamSite: the site row's site is the team's
     * in any read mode, wherever this row places it. exception: the site has a fetch problem to fix.
     */
    data class Place(
        val team: TeamState?,
        val folder: TeamFolder?,
        val teamSite: Boolean = false,
        val exception: Boolean = false,
    )

    enum class Key {
        MARK_READ,
        TEAM_ADD_SITE,
        TEAM_ADD_FOLDER,
        SEPARATOR,
        FOLDER_SETTINGS,
        TEAM_SETTINGS,
        TEAM_MOVE,
        TEAM_RENAME,
        TEAM_DELETE,
        MANAGED,
        EXCEPTION,
        RELOAD,
        STATS,
        SITE_SETTINGS,

        // TeamMenus.kt: "Notifications for the team", the team rule of the place (TeamRuleEditorViews.kt).
        TEAM_NOTIFICATIONS,
        NOTIFICATIONS,
        TEAM_NOTE,
        TRAIN,
        MUTE,
        RENAME,
        CHANGE_FOLDERS,
        DELETE,
        TEAM_CHANGE_FOLDERS,
        TEAM_REMOVE,
        MOVE_TO_TEAM,

        // TeamMenus.kt: on no team, a person's own folder's way to the team plans (TeamCallouts.kt).
        TEAM_CALLOUT,
    }

    sealed interface Menu {
        /** The app's own menu with these items added. */
        data class Extra(
            val keys: List<Key>,
        ) : Menu

        /** A team menu made of exactly these items, in this order. */
        data class Items(
            val keys: List<Key>,
        ) : Menu
    }

    /** The web's menu(kind, place), item for item. */
    fun menu(
        kind: Kind,
        place: Place,
    ): Menu? {
        val team = place.team ?: return null
        val editor = team.canEdit
        if (kind == Kind.FOLDER) {
            val folder = place.folder ?: return if (editor) Menu.Extra(listOf(Key.MOVE_TO_TEAM)) else null
            // TeamMenus.kt: everyone who gets a team folder sets its notifications, so every role has the item.
            if (!editor) {
                return Menu.Items(listOf(Key.MARK_READ, Key.SEPARATOR, Key.FOLDER_SETTINGS, Key.TEAM_NOTIFICATIONS, Key.SEPARATOR, Key.MANAGED))
            }
            val items =
                mutableListOf(
                    Key.MARK_READ,
                    Key.TEAM_ADD_SITE,
                    Key.TEAM_ADD_FOLDER,
                    Key.SEPARATOR,
                    Key.FOLDER_SETTINGS,
                    Key.TEAM_SETTINGS,
                    Key.TEAM_NOTIFICATIONS,
                )
            // TeamMenus.kt: the top level folder takes the team's name, so it is never moved, renamed or deleted
            // (apps/team/folder_edits.py top_level_folder).
            if (!folder.root) items += listOf(Key.SEPARATOR, Key.TEAM_MOVE, Key.TEAM_RENAME, Key.TEAM_DELETE)
            return Menu.Items(items)
        }

        if (!place.teamSite) return if (editor) Menu.Extra(listOf(Key.MOVE_TO_TEAM)) else null
        val items = mutableListOf<Key>()
        if (place.exception && editor) items += listOf(Key.EXCEPTION, Key.SEPARATOR)
        items +=
            listOf(
                Key.MARK_READ,
                Key.RELOAD,
                Key.SEPARATOR,
                Key.STATS,
                Key.SITE_SETTINGS,
                Key.TEAM_NOTIFICATIONS,
                Key.NOTIFICATIONS,
                Key.SEPARATOR,
                Key.TEAM_NOTE,
                Key.TRAIN,
                Key.MUTE,
                Key.RENAME,
                Key.SEPARATOR,
            )
        items +=
            when {
                // TeamMenus.kt: a private placement of a team site. Its folders are the person's own.
                place.folder == null -> listOf(Key.CHANGE_FOLDERS, Key.DELETE)
                editor -> listOf(Key.TEAM_CHANGE_FOLDERS, Key.TEAM_REMOVE)
                else -> listOf(Key.MANAGED)
            }
        return Menu.Items(items)
    }

    /**
     * One item of a team menu as the app shows it: its title, the web's second line where it has one, its glyph,
     * whether it can be pressed, and its visual group (separators start a new one). Text args are the folder's title,
     * the team's name or who muted the site.
     */
    data class Entry(
        val key: Key,
        @StringRes val title: Int,
        val titleArgs: List<String> = emptyList(),
        @StringRes val subtitle: Int? = null,
        val subtitleArgs: List<String> = emptyList(),
        @DrawableRes val icon: Int,
        val group: Int,
        val enabled: Boolean = true,
    )

    /**
     * The entries of a team menu (Menu.Items), or of the items it adds (Menu.Extra). Items the app has no screen for
     * (the reader's own folder and site settings, the misbehaving site fix) are left out here, on Android, where the
     * view settings live in the story list's options. shared: the row is read with the team in shared mode, so its mark
     * as read says "for the team". active: a site row's site is not muted. mutedBy: who muted it for the team.
     */
    fun entries(
        keys: List<Key>,
        kind: Kind,
        place: Place,
        shared: Boolean,
        active: Boolean,
        mutedBy: String?,
    ): List<Entry> {
        val entries = mutableListOf<Entry>()
        var group = 1
        for (key in keys) {
            if (key == Key.SEPARATOR) {
                group += 1
                continue
            }
            entry(key, kind, place, shared, active, mutedBy, group)?.let(entries::add)
        }
        return entries
    }

    private fun entry(
        key: Key,
        kind: Kind,
        place: Place,
        shared: Boolean,
        active: Boolean,
        mutedBy: String?,
        group: Int,
    ): Entry? {
        val folderTitle = place.folder?.title.orEmpty()
        return when (key) {
            Key.MARK_READ ->
                if (kind == Kind.FOLDER) {
                    Entry(
                        key,
                        if (shared) R.string.team_menu_mark_folder_read_team else R.string.menu_mark_folder_as_read,
                        icon = R.drawable.ic_mark_read,
                        group = group,
                    )
                } else {
                    Entry(
                        key,
                        if (shared) R.string.team_menu_mark_read_team else R.string.menu_mark_feed_as_read,
                        icon = R.drawable.ic_mark_read,
                        group = group,
                    )
                }
            Key.TEAM_ADD_SITE -> Entry(key, R.string.team_menu_add_site, icon = R.drawable.ic_add, group = group)
            Key.TEAM_ADD_FOLDER -> Entry(key, R.string.team_menu_add_folder, icon = R.drawable.ic_folder, group = group)
            Key.TEAM_SETTINGS -> Entry(key, R.string.team_menu_folder_settings, icon = R.drawable.ic_team_people, group = group)
            Key.TEAM_MOVE -> Entry(key, R.string.team_menu_move_folder, icon = R.drawable.ic_folder, group = group)
            Key.TEAM_RENAME -> Entry(key, R.string.team_menu_rename_folder, icon = R.drawable.ic_file_edit, group = group)
            Key.TEAM_DELETE -> Entry(key, R.string.team_menu_delete_folder, icon = R.drawable.ic_clear, group = group)
            Key.MANAGED ->
                Entry(
                    key,
                    R.string.team_menu_managed,
                    subtitle = if (kind == Kind.FOLDER) R.string.team_menu_managed_folders else R.string.team_menu_managed_sites,
                    icon = R.drawable.ic_team_people,
                    group = group,
                )
            Key.RELOAD -> Entry(key, R.string.menu_instafetch_feed, icon = R.drawable.ic_cloud_download, group = group)
            Key.STATS -> Entry(key, R.string.menu_statistics, icon = R.drawable.ic_burst, group = group)
            // TeamMenus.kt: on a team site the person's own item sits under the team's, so it says whose it is.
            Key.NOTIFICATIONS ->
                Entry(
                    key,
                    if (place.teamSite) R.string.team_menu_your_notifications else R.string.menu_notifications_choose,
                    icon = R.drawable.nb_menu_notifications,
                    group = group,
                )
            Key.TEAM_NOTIFICATIONS -> Entry(key, R.string.team_menu_notifications_team, icon = R.drawable.nb_menu_notifications, group = group)
            Key.TEAM_NOTE -> Entry(key, R.string.team_menu_note, icon = R.drawable.ic_team_people, group = group, enabled = false)
            Key.TRAIN ->
                Entry(
                    key,
                    R.string.menu_intel,
                    subtitle = R.string.team_menu_train_detail,
                    icon = R.drawable.ic_feed_train,
                    group = group,
                )
            Key.MUTE ->
                if (active) {
                    Entry(key, R.string.team_menu_mute, icon = R.drawable.mute_black, group = group)
                } else {
                    Entry(
                        key,
                        R.string.team_menu_unmute,
                        subtitle = mutedBy?.let { R.string.team_muted_by },
                        subtitleArgs = listOfNotNull(mutedBy),
                        icon = R.drawable.mute_black,
                        group = group,
                    )
                }
            Key.RENAME -> Entry(key, R.string.team_menu_rename_site, icon = R.drawable.ic_file_edit, group = group)
            Key.CHANGE_FOLDERS -> Entry(key, R.string.menu_choose_folders, icon = R.drawable.ic_folder, group = group)
            Key.DELETE -> Entry(key, R.string.menu_delete_feed, icon = R.drawable.ic_clear, group = group)
            Key.TEAM_CHANGE_FOLDERS ->
                Entry(
                    key,
                    R.string.menu_choose_folders,
                    subtitle = R.string.team_menu_between_team_folders,
                    icon = R.drawable.ic_folder,
                    group = group,
                )
            Key.TEAM_REMOVE ->
                Entry(
                    key,
                    R.string.team_menu_remove_from,
                    titleArgs = listOf(folderTitle),
                    subtitle = R.string.team_menu_for_everyone,
                    icon = R.drawable.ic_clear,
                    group = group,
                )
            Key.MOVE_TO_TEAM ->
                if (kind == Kind.FOLDER) {
                    Entry(
                        key,
                        R.string.team_menu_move_to_team,
                        subtitle = R.string.team_menu_move_folder_to_team_detail,
                        subtitleArgs = listOfNotNull(place.team?.teamName),
                        icon = R.drawable.ic_team_people,
                        group = group,
                    )
                } else {
                    Entry(
                        key,
                        R.string.team_menu_move_to_team,
                        subtitle = R.string.team_menu_move_site_to_team_detail,
                        icon = R.drawable.ic_team_people,
                        group = group,
                    )
                }
            Key.TEAM_CALLOUT ->
                Entry(
                    key,
                    R.string.team_callout_folder,
                    subtitle = R.string.team_callout_see_team,
                    icon = R.drawable.ic_team_people,
                    group = group,
                )
            Key.FOLDER_SETTINGS, Key.SITE_SETTINGS, Key.EXCEPTION, Key.SEPARATOR -> null
        }
    }

    /**
     * Where "Notifications for the team" opens the team dialog: a team folder's settings at its Notifications group, or
     * a site's own notifications in the team folder its row is placed in, or, for a team site kept in one of the
     * person's own folders, in the first team folder holding it. null for a place that is no team's, or a top level
     * folder with no id yet. folder is the row's team folder, or the one a site row is placed in.
     */
    fun notificationsPlace(
        team: TeamState?,
        folder: TeamFolder?,
        feedId: String?,
    ): Pair<Long, Long?>? {
        if (team == null) return null
        if (feedId == null) return folder?.id?.let { it to null }
        if (!team.isTeamSite(feedId) && folder == null) return null
        val folderId = folder?.id ?: team.foldersHolding(feedId).firstNotNullOfOrNull { it.id } ?: return null
        val siteId = feedId.toLongOrNull() ?: return null
        return folderId to siteId
    }

    /**
     * The team folders a folder can be moved under, or a site moved into, from the team's own tree only: the top
     * level folder first, then each folder followed by the folders inside it, alphabetically (the web's
     * move_destinations). Moving a folder leaves out the folder itself and everything inside it, and a folder can't
     * join a top level folder that has no id yet.
     */
    fun destinations(
        team: TeamState,
        moving: TeamFolder? = null,
        forFolder: Boolean = false,
    ): List<TeamFolder> =
        team.folders.values
            .filter { folder ->
                val inside =
                    moving != null && folder.path.size >= moving.path.size && moving.path.indices.all { folder.path[it] == moving.path[it] }
                !inside && !(forFolder && folder.id == null)
            }.sortedWith { a, b ->
                val length = minOf(a.path.size, b.path.size)
                for (i in 0 until length) {
                    val left = a.path[i].lowercase()
                    val right = b.path[i].lowercase()
                    if (left != right) return@sortedWith left.compareTo(right)
                }
                a.path.size - b.path.size
            }
}
