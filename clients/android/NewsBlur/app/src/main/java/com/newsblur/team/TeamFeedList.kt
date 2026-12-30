package com.newsblur.team

import com.newsblur.domain.Folder
import com.newsblur.util.AppConstants

/**
 * TeamFeedList.kt: how the feed list draws the team's folders, the rules of the web's
 * media/js/newsblur/common/team_feed_list.js and views/folder_view.js. The server merges the team's folders into the
 * feed list as one more top level folder named for the team (apps/reader/folders.py resolve_folders), so the app
 * already lists them as folders; these rules say which rows are the team's, what each team row shows, and which of
 * the person's own rows carries the team badge. With no team every answer is "not the team's".
 */
object TeamFeedList {
    /** A folder's titles from the top level down, as the team's folders are keyed. */
    fun path(folder: Folder): List<String> = folder.parents.filter { it != AppConstants.ROOT_FOLDER } + folder.name

    /** The team folder this feed list folder is, or null for one of the person's own (or the root of the list). */
    fun teamFolder(
        team: TeamState?,
        folder: Folder?,
    ): TeamFolder? {
        if (team == null || folder == null || folder.name == AppConstants.ROOT_FOLDER) return null
        return team.folderAtPath(path(folder))
    }

    /** Whether a row sits on the team's tinted band: the team's top level folder and everything inside it. */
    fun inBand(
        team: TeamState?,
        folder: Folder?,
    ): Boolean {
        if (team == null || folder == null || folder.name == AppConstants.ROOT_FOLDER) return false
        return path(folder).firstOrNull() == team.rootTitle
    }

    /** The teammates assigned to a team folder, in the order the server lists them, leaving out anyone who left. */
    fun assignees(
        team: TeamState,
        folder: TeamFolder,
    ): List<TeamMember> = folder.assignees.mapNotNull { team.member(it) }

    /**
     * Whether a site row carries the team badge: a team site, in any read mode, placed in one of the person's own
     * folders or at the top of their list. A team site inside the band is plainly the team's and carries none.
     */
    fun privateCopy(
        team: TeamState?,
        feedId: String,
        groupFolder: Folder?,
    ): Boolean = team != null && team.isTeamSite(feedId) && !inBand(team, groupFolder)

    /** The mark after a read receipts or personal team folder's name, counting the sites in it read more shared. */
    fun modeMark(
        team: TeamState,
        folder: TeamFolder,
    ): TeamReadStatus.ModeMark? {
        val ownSites = team.folderFeeds[folder.flatPath].orEmpty()
        return TeamReadStatus.modeMark(folder.readMode, TeamReadStatus.moreSharedCount(folder.readMode, ownSites, team.sites))
    }

    /** Who muted a team site for the team, for a muted site, or null. */
    fun mutedBy(
        team: TeamState?,
        feedId: String,
        active: Boolean,
    ): String? = if (team == null || active) null else team.mutedBy[feedId]
}
