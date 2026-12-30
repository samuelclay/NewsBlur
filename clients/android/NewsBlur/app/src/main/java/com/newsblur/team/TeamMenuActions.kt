package com.newsblur.team

import android.content.Context
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.RelativeSizeSpan
import android.view.Menu
import androidx.fragment.app.FragmentManager
import com.newsblur.R
import com.newsblur.activity.NotificationsActivity
import com.newsblur.delegate.FeedMenuPopover
import com.newsblur.domain.Feed
import com.newsblur.domain.Folder
import com.newsblur.service.SyncServiceState
import com.newsblur.util.FeedExt.isAndroidNotifyFocus
import com.newsblur.util.FeedExt.isAndroidNotifyUnread
import com.newsblur.util.FeedUtils

/**
 * TeamMenuActions.kt: puts TeamMenus.kt's menus into the feed list's menus (FolderListFragment.java) and does what
 * their team items do. A team row's menu is rebuilt from its entries, in the web's order, with the web's second lines;
 * the person's own folders and sites gain Move to team for an editor; on no team, a person's own folder gains the
 * callout to the team plans instead (addCallout); every other row keeps the app's own menu exactly. Items the app
 * already has (mark as read, Insta-fetch, statistics, notifications, the trainer, the person's own Change folders and
 * Delete) keep their own ids, so FolderListFragment.java does them as before, and the server acts for the team on a
 * team site.
 */
object TeamMenuActions {
    /** The team menu put into a row's menu: whether it replaced the app's own, and its entries in order. */
    class Built(
        val replaced: Boolean,
        val entries: List<TeamMenus.Entry>,
    ) {
        /** The order and groups the feed list's popover draws them in (FeedMenuPopover.kt). */
        fun popoverActions(): List<FeedMenuPopover.Action> = entries.map { FeedMenuPopover.Action(itemId(it.key, it), it.icon, it.group) }
    }

    /**
     * Puts the team's menu for a feed list row into menu, which holds the app's own menu for that row, or leaves it.
     * folder is the row's folder, or for a site row the folder it is placed in (null at the top of the list).
     */
    @JvmStatic
    fun decorate(
        context: Context,
        menu: Menu,
        team: TeamState?,
        folder: Folder?,
        feed: Feed?,
    ): Built? {
        if (team == null) return null
        val kind = if (feed == null) TeamMenus.Kind.FOLDER else TeamMenus.Kind.SITE
        val teamFolder = TeamFeedList.teamFolder(team, folder)
        val place =
            TeamMenus.Place(
                team = team,
                folder = teamFolder,
                teamSite = feed != null && (team.isTeamSite(feed.feedId) || teamFolder != null),
            )
        val shape = TeamMenus.menu(kind, place) ?: return null
        val shared =
            if (feed == null) teamFolder?.readMode == TeamState.MODE_SHARED else team.sites[feed.feedId] == TeamState.MODE_SHARED
        return when (shape) {
            is TeamMenus.Menu.Items -> {
                val entries =
                    TeamMenus.entries(
                        shape.keys,
                        kind,
                        place,
                        shared,
                        feed?.active ?: true,
                        feed?.let { team.mutedBy[it.feedId] },
                    )
                menu.clear()
                entries.forEachIndexed { order, entry -> add(context, menu, entry, order, feed) }
                Built(replaced = true, entries = entries)
            }
            is TeamMenus.Menu.Extra -> {
                val entries = TeamMenus.entries(shape.keys, kind, place, shared, feed?.active ?: true, null)
                entries.forEach { add(context, menu, it.copy(group = EXTRA_GROUP), menu.size(), feed) }
                Built(replaced = false, entries = entries)
            }
        }
    }

    /**
     * Puts "Share this folder with a team", with "See Premium Team" under it, into the menu of a person's own folder
     * for an account on no team (TeamCallouts.kt), where an editor on a team has Move to team. folder is the row's
     * folder, or null for a row that is no folder. Returns whether it did.
     */
    @JvmStatic
    fun addCallout(
        context: Context,
        menu: Menu,
        viewer: TeamPlanViewer,
        team: TeamState?,
        folder: Folder?,
    ): Boolean {
        if (!TeamCallouts.inFolderMenu(viewer, team, folder)) return false
        val place = TeamMenus.Place(team = null, folder = null)
        TeamMenus
            .entries(listOf(TeamMenus.Key.TEAM_CALLOUT), TeamMenus.Kind.FOLDER, place, false, true, null)
            .forEach { add(context, menu, it.copy(group = EXTRA_GROUP), menu.size(), null) }
        return true
    }

    private fun add(
        context: Context,
        menu: Menu,
        entry: TeamMenus.Entry,
        order: Int,
        feed: Feed?,
    ) {
        val title = title(context, entry)
        val id = itemId(entry.key, entry)
        // TeamMenuActions.kt: on a team site the team's rules reach the person on, "Your notifications" opens the
        // Notifications screen on the site (activity/NotificationsActivity.kt), where the rules, their own setting and
        // what reaches them show together; a menu has no room for them.
        if (entry.key == TeamMenus.Key.NOTIFICATIONS && feed != null && TeamNotifyYours.entries(feed).isNotEmpty()) {
            menu.add(entry.group, R.id.menu_your_notifications, order, title).setIcon(entry.icon)
            return
        }
        if (entry.key == TeamMenus.Key.NOTIFICATIONS && feed != null) {
            val submenu = menu.addSubMenu(entry.group, id, order, title)
            submenu.add(0, R.id.menu_notifications_disable, 0, R.string.menu_notifications_disable)
            submenu.add(0, R.id.menu_notifications_focus, 1, R.string.menu_notifications_focus)
            submenu.add(0, R.id.menu_notifications_unread, 2, R.string.menu_notifications_unread)
            submenu.setGroupCheckable(0, true, true)
            val checked =
                when {
                    feed.isAndroidNotifyUnread() -> R.id.menu_notifications_unread
                    feed.isAndroidNotifyFocus() -> R.id.menu_notifications_focus
                    else -> R.id.menu_notifications_disable
                }
            submenu.findItem(checked)?.isChecked = true
            return
        }
        menu.add(entry.group, id, order, title).apply {
            isEnabled = entry.enabled
            setIcon(entry.icon)
        }
    }

    // TeamMenuActions.kt: the title, and under it the web's second line in a smaller size, as one text so the
    // popover's rows and TalkBack read both.
    private fun title(
        context: Context,
        entry: TeamMenus.Entry,
    ): CharSequence {
        val title = context.getString(entry.title, *entry.titleArgs.toTypedArray())
        val subtitle = entry.subtitle ?: return title
        val text = SpannableStringBuilder(title).append('\n')
        val start = text.length
        text.append(context.getString(subtitle, *entry.subtitleArgs.toTypedArray()))
        text.setSpan(RelativeSizeSpan(SUBTITLE_SIZE), start, text.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        return text
    }

    private fun itemId(
        key: TeamMenus.Key,
        entry: TeamMenus.Entry,
    ): Int =
        when (key) {
            TeamMenus.Key.MARK_READ ->
                if (entry.title == R.string.team_menu_mark_folder_read_team || entry.title == R.string.menu_mark_folder_as_read) {
                    R.id.menu_mark_folder_as_read
                } else {
                    R.id.menu_mark_feed_as_read
                }
            TeamMenus.Key.TEAM_ADD_SITE -> R.id.menu_team_add_site
            TeamMenus.Key.TEAM_ADD_FOLDER -> R.id.menu_team_add_folder
            TeamMenus.Key.TEAM_SETTINGS -> R.id.menu_team_folder_settings
            TeamMenus.Key.TEAM_MOVE -> R.id.menu_team_move_folder
            TeamMenus.Key.TEAM_RENAME -> R.id.menu_team_rename_folder
            TeamMenus.Key.TEAM_DELETE -> R.id.menu_team_delete_folder
            TeamMenus.Key.MANAGED -> R.id.menu_team_managed
            TeamMenus.Key.RELOAD -> R.id.menu_instafetch_feed
            TeamMenus.Key.STATS -> R.id.menu_statistics
            TeamMenus.Key.NOTIFICATIONS -> R.id.menu_notifications
            TeamMenus.Key.TEAM_NOTIFICATIONS -> R.id.menu_team_notifications
            TeamMenus.Key.TEAM_NOTE -> R.id.menu_team_note
            TeamMenus.Key.TRAIN -> R.id.menu_intel
            TeamMenus.Key.MUTE -> if (entry.title == R.string.team_menu_mute) R.id.menu_team_mute else R.id.menu_team_unmute
            TeamMenus.Key.RENAME -> R.id.menu_team_rename_site
            TeamMenus.Key.CHANGE_FOLDERS -> R.id.menu_choose_folders
            TeamMenus.Key.DELETE -> R.id.menu_delete_feed
            TeamMenus.Key.TEAM_CHANGE_FOLDERS -> R.id.menu_team_change_folders
            TeamMenus.Key.TEAM_REMOVE -> R.id.menu_team_remove_site
            TeamMenus.Key.MOVE_TO_TEAM -> R.id.menu_move_to_team
            TeamMenus.Key.TEAM_CALLOUT -> R.id.menu_team_callout
            TeamMenus.Key.FOLDER_SETTINGS, TeamMenus.Key.SITE_SETTINGS, TeamMenus.Key.EXCEPTION, TeamMenus.Key.SEPARATOR -> 0
        }

    /** Whether a menu item is one of the team's own, which perform does. */
    @JvmStatic
    fun handles(itemId: Int): Boolean = itemId in TEAM_ITEMS

    /**
     * Does a team item for a feed list row. folder is the row's folder, or the folder a site row is placed in. The
     * team is read again here, so an item pressed on a row that a change made elsewhere just took away does nothing.
     */
    @JvmStatic
    fun perform(
        context: Context,
        manager: FragmentManager,
        itemId: Int,
        folder: Folder?,
        feed: Feed?,
        feedUtils: FeedUtils,
        syncServiceState: SyncServiceState,
    ) {
        // TeamMenuActions.kt: the callout is for an account on no team, so it is done before the team is read.
        if (itemId == R.id.menu_team_callout) {
            TeamCallouts.openTeamPlans(context)
            return
        }
        val team = TeamStateStore.peek() ?: return
        val teamPath = TeamFeedList.teamFolder(team, folder)?.path
        when (itemId) {
            R.id.menu_team_add_site ->
                teamPath?.let {
                    TeamActionDialogFragment.show(
                        manager,
                        TeamActionDialogFragment.Action.ADD_SITE,
                        team.teamId,
                        it,
                    )
                }
            R.id.menu_team_add_folder ->
                teamPath?.let {
                    TeamActionDialogFragment.show(
                        manager,
                        TeamActionDialogFragment.Action.ADD_FOLDER,
                        team.teamId,
                        it,
                    )
                }
            // TeamMenuActions.kt: a team folder's settings, and who manages the team's folders, are the team dialog's.
            R.id.menu_team_folder_settings, R.id.menu_team_managed -> {
                val teamFolder = TeamFeedList.teamFolder(team, folder)
                if (teamFolder != null) {
                    TeamDialogActivity.openFolder(context, teamFolder.id)
                } else {
                    TeamDialogActivity.open(context, TeamDialogActivity.Tab.FOLDERS)
                }
            }
            R.id.menu_team_notifications -> openNotifications(context, team, TeamFeedList.teamFolder(team, folder), feed?.feedId)
            R.id.menu_your_notifications -> feed?.feedId?.let { NotificationsActivity.openForSite(context, it) }
            R.id.menu_team_move_folder ->
                teamPath?.let {
                    TeamActionDialogFragment.show(
                        manager,
                        TeamActionDialogFragment.Action.MOVE_FOLDER,
                        team.teamId,
                        it,
                    )
                }
            R.id.menu_team_rename_folder ->
                teamPath?.let { TeamActionDialogFragment.show(manager, TeamActionDialogFragment.Action.RENAME_FOLDER, team.teamId, it) }
            R.id.menu_team_delete_folder ->
                teamPath?.let { TeamActionDialogFragment.show(manager, TeamActionDialogFragment.Action.DELETE_FOLDER, team.teamId, it) }
            R.id.menu_team_change_folders ->
                if (teamPath != null && feed != null) {
                    TeamActionDialogFragment.show(
                        manager,
                        TeamActionDialogFragment.Action.MOVE_SITE,
                        team.teamId,
                        teamPath,
                        feed.feedId,
                        feed.title,
                    )
                }
            R.id.menu_team_remove_site ->
                if (teamPath != null && feed != null) {
                    TeamActionDialogFragment.show(
                        manager,
                        TeamActionDialogFragment.Action.REMOVE_SITE,
                        team.teamId,
                        teamPath,
                        feed.feedId,
                        feed.title,
                    )
                }
            R.id.menu_team_rename_site ->
                feed?.let {
                    com.newsblur.fragment.RenameDialogFragment
                        .newFeedInstance(it.feedId, it.title)
                        .show(manager, "dialog")
                }
            R.id.menu_team_mute, R.id.menu_team_unmute ->
                feed?.let {
                    // TeamMenuActions.kt: a team site is muted for the team (apps/reader/views.py set_feed_mute); the
                    // feed list read afterwards says who muted it.
                    if (itemId ==
                        R.id.menu_team_mute
                    ) {
                        feedUtils.muteFeeds(context, setOf(it.feedId))
                    } else {
                        feedUtils.unmuteFeeds(context, setOf(it.feedId))
                    }
                    syncServiceState.forceFeedsFolders()
                }
            R.id.menu_move_to_team ->
                if (feed != null) {
                    MoveToTeamDialogFragment.showForSite(manager, team.teamId, feed.feedId, feed.title)
                } else if (folder != null) {
                    MoveToTeamDialogFragment.showForFolder(manager, team.teamId, TeamFeedList.path(folder))
                }
        }
    }

    /** "Notifications for the team": the team dialog on the place's rule (TeamMenus.notificationsPlace). */
    @JvmStatic
    fun openNotifications(
        context: Context,
        team: TeamState?,
        teamFolder: TeamFolder?,
        feedId: String?,
    ) {
        val (folderId, siteId) = TeamMenus.notificationsPlace(team, teamFolder, feedId) ?: return
        TeamDialogActivity.openNotifications(context, folderId, siteId)
    }

    private const val EXTRA_GROUP = 3
    private const val SUBTITLE_SIZE = 0.82f

    private val TEAM_ITEMS =
        setOf(
            R.id.menu_team_add_site,
            R.id.menu_team_add_folder,
            R.id.menu_team_folder_settings,
            R.id.menu_team_move_folder,
            R.id.menu_team_rename_folder,
            R.id.menu_team_delete_folder,
            R.id.menu_team_managed,
            R.id.menu_team_notifications,
            R.id.menu_your_notifications,
            R.id.menu_team_note,
            R.id.menu_team_mute,
            R.id.menu_team_unmute,
            R.id.menu_team_rename_site,
            R.id.menu_team_change_folders,
            R.id.menu_team_remove_site,
            R.id.menu_move_to_team,
            R.id.menu_team_callout,
        )
}
