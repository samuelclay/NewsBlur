package com.newsblur.widget

import android.content.Context
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.domain.Folder
import com.newsblur.domain.FolderHierarchy
import com.newsblur.team.TeamFeedList
import com.newsblur.team.TeamFolder
import com.newsblur.team.TeamState
import com.newsblur.util.FeedSet
import com.newsblur.viewModel.FeedFolderData

/**
 * TeamWidgetHelper.kt: models and pure helpers for configuring and routing a home screen widget
 * pinned to a team folder (root or nested subfolder), kept free of Android UI so unit tests cover
 * folder extraction, subtree feed aggregation, stale-selection fallback, and FeedSet routing.
 */
data class TeamWidgetFolderOption(
    val folderId: Long,
    val flatPath: String,
    val displayTitle: String,
    val teamName: String,
    val readMode: String,
    val feedIds: Set<String>,
) {
    fun toSelection(): TeamWidgetSelection =
        TeamWidgetSelection(
            folderPath = flatPath,
            displayTitle = displayTitle,
            teamName = teamName,
            readMode = readMode,
        )
}

data class TeamWidgetSelection(
    val folderPath: String,
    val displayTitle: String,
    val teamName: String,
    val readMode: String,
)

object TeamWidgetHelper {
    // TeamWidgetHelper.kt: matches Folder.flatName() and FolderPath.parts() so FeedSet.folder() and
    // FolderItemsList resolve team banners, icons, and presence cleanly.
    const val FOLDER_PATH_SEPARATOR = " ▸ "

    /**
     * Extracts every visible team folder (root and nested subfolders) in hierarchy order,
     * aggregating all active descendant feeds for each folder's full subtree.
     */
    fun buildTeamFolderOptions(
        team: TeamState?,
        data: FeedFolderData,
    ): List<TeamWidgetFolderOption> {
        if (team == null || team.folders.isEmpty()) return emptyList()

        val knownFeeds = data.feeds.associateBy { it.feedId }
        val options = ArrayList<TeamWidgetFolderOption>()
        val seenPaths = HashSet<String>()

        if (data.folders.isNotEmpty()) {
            val hierarchy = FolderHierarchy(data.folders, team.rootTitle)
            for (folder in hierarchy.ordered) {
                val teamFolder = TeamFeedList.teamFolder(team, folder) ?: continue
                val flatPath = folder.flatName()
                if (!seenPaths.add(flatPath)) continue
                val feedIds = collectActiveSubtreeFeeds(flatPath, teamFolder, team, data.folders, knownFeeds)
                options.add(
                    TeamWidgetFolderOption(
                        folderId = teamFolder.id ?: 0L,
                        flatPath = flatPath,
                        displayTitle = displayTitle(teamFolder.path, teamFolder.title),
                        teamName = team.teamName,
                        readMode = teamFolder.readMode,
                        feedIds = feedIds,
                    ),
                )
            }
        }

        // TeamWidgetHelper.kt: include any visible team folders present in TeamState that aren't
        // in FeedFolderData yet (for example before a folder cursor load or for empty folders).
        val remaining =
            team.folders.values
                .sortedWith(compareBy<TeamFolder> { !it.root }.thenBy { it.path.size }.thenBy { it.flatPath.lowercase() })
        for (teamFolder in remaining) {
            val flatPath = canonicalFlatPath(teamFolder)
            if (!seenPaths.add(flatPath)) continue
            val feedIds = collectActiveSubtreeFeeds(flatPath, teamFolder, team, data.folders, knownFeeds)
            options.add(
                TeamWidgetFolderOption(
                    folderId = teamFolder.id ?: 0L,
                    flatPath = flatPath,
                    displayTitle = displayTitle(teamFolder.path, teamFolder.title),
                    teamName = team.teamName,
                    readMode = teamFolder.readMode,
                    feedIds = feedIds,
                ),
            )
        }

        return options
    }

    /**
     * Matches stored widget team-folder metadata against active team folder options, returning
     * null when the user left the team or the folder is no longer visible so callers can clear it.
     */
    fun resolveTeamSelection(
        stored: TeamWidgetSelection?,
        options: List<TeamWidgetFolderOption>,
    ): TeamWidgetFolderOption? {
        if (stored == null || stored.folderPath.isBlank() || options.isEmpty()) return null
        val exact = options.firstOrNull { it.flatPath == stored.folderPath }
        if (exact != null) return exact
        if (stored.folderPath.contains(TeamState.PATH_SEPARATOR) && !stored.folderPath.contains(FOLDER_PATH_SEPARATOR)) {
            val normalized = stored.folderPath.replace(TeamState.PATH_SEPARATOR, FOLDER_PATH_SEPARATOR)
            return options.firstOrNull { it.flatPath == normalized }
        }
        return null
    }

    /**
     * Matches stored widget team-folder metadata directly against TeamState (used by WidgetProvider
     * when updating or routing taps outside an activity), refreshing metadata or returning null
     * when the team or folder is gone.
     */
    fun resolveTeamSelection(
        stored: TeamWidgetSelection?,
        team: TeamState?,
    ): TeamWidgetSelection? {
        if (stored == null || stored.folderPath.isBlank() || team == null) return null
        val options = buildTeamFolderOptions(team, FeedFolderData(emptyList(), emptyList()))
        return resolveTeamSelection(stored, options)?.toSelection()
    }

    /**
     * Builds the FeedSet used when opening a story or folder from the widget: a team folder FeedSet
     * when a team folder selection is active with feeds, or FeedSet.allFeeds() otherwise.
     */
    fun buildWidgetFeedSet(
        selection: TeamWidgetSelection?,
        feedIds: Set<String>?,
    ): FeedSet {
        if (selection == null || selection.folderPath.isBlank() || feedIds.isNullOrEmpty()) {
            return FeedSet.allFeeds()
        }
        return FeedSet.folder(selection.folderPath, feedIds.toSet())
    }

    fun readModeLabel(readMode: String): String =
        when (readMode) {
            TeamState.MODE_RECEIPTS -> "Read receipts"
            TeamState.MODE_PERSONAL -> "Personal"
            else -> "Shared"
        }

    @StringRes
    fun readModeLabelRes(readMode: String): Int =
        when (readMode) {
            TeamState.MODE_RECEIPTS -> R.string.team_read_mode_receipts
            TeamState.MODE_PERSONAL -> R.string.team_read_mode_personal
            else -> R.string.team_read_mode_shared
        }

    /** Formats concise team context for the widget header (e.g., "Harbor Dispatch · Shared"). */
    fun headerSubtitle(selection: TeamWidgetSelection): String {
        val mode = readModeLabel(selection.readMode)
        return if (selection.teamName.isNotBlank()) {
            "${selection.teamName} · $mode"
        } else {
            mode
        }
    }

    fun headerSubtitle(
        context: Context,
        selection: TeamWidgetSelection,
    ): String {
        val mode = context.getString(readModeLabelRes(selection.readMode))
        return if (selection.teamName.isNotBlank()) {
            context.getString(R.string.team_widget_header_subtitle, selection.teamName, mode)
        } else {
            mode
        }
    }

    private fun canonicalFlatPath(teamFolder: TeamFolder): String =
        if (teamFolder.path.isNotEmpty()) {
            teamFolder.path.joinToString(FOLDER_PATH_SEPARATOR)
        } else {
            teamFolder.flatPath.replace(TeamState.PATH_SEPARATOR, FOLDER_PATH_SEPARATOR)
        }

    private fun displayTitle(
        path: List<String>,
        fallbackTitle: String,
    ): String =
        when {
            path.isEmpty() -> fallbackTitle
            path.size == 1 -> path[0]
            else -> path.drop(1).joinToString(FOLDER_PATH_SEPARATOR)
        }

    private fun collectActiveSubtreeFeeds(
        targetFlatPath: String,
        teamFolder: TeamFolder,
        team: TeamState,
        folders: List<Folder>,
        knownFeeds: Map<String, com.newsblur.domain.Feed>,
    ): Set<String> {
        val prefix = targetFlatPath + FOLDER_PATH_SEPARATOR
        val result = LinkedHashSet<String>()
        for (folder in folders) {
            val candidatePath = folder.flatName()
            if (candidatePath == targetFlatPath || candidatePath.startsWith(prefix)) {
                for (feedId in folder.feedIds) {
                    if (knownFeeds[feedId]?.active != false) {
                        result.add(feedId)
                    }
                }
            }
        }
        for (feedId in team.subtreeFeeds(teamFolder)) {
            if (knownFeeds[feedId]?.active != false) {
                result.add(feedId)
            }
        }
        return result
    }
}
