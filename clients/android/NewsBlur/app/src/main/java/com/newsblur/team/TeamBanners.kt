package com.newsblur.team

import android.content.Context

/**
 * TeamBanners.kt: which banner a story list opens with, the web's team_banner_place
 * (media/js/newsblur/views/story_titles_view.js). A team folder's river gets one by how its sites are read for the
 * viewer, never promising more privacy than the least private site in it; a team site gets one by its own read mode,
 * naming the team folder it is in. Every other list, a folder of the person's own holding a team site included, gets
 * none: its team stories carry their own pills.
 */
object TeamBanners {
    /** A team folder's banner, or null when the folder is one of the person's own. path is its titles from the top. */
    fun forFolder(
        team: TeamState,
        path: List<String>,
        viewerId: Long?,
    ): TeamReadStatus.Banner? {
        val folder = team.folderAtPath(path) ?: return null
        val reading = TeamReadStatus.riverReading(folder, team.folders.values, team.subtreeFeeds(folder), team.sites, team.siteReaders)
        return TeamReadStatus.banner(false, folder, reading.mode, reading.people, reading.sharedSites, team, viewerId)
    }

    /** A team site's banner, or null for a site that isn't the team's. */
    fun forSite(
        team: TeamState,
        feedId: String,
        viewerId: Long?,
    ): TeamReadStatus.Banner? {
        val mode = team.siteMode(feedId) ?: return null
        // TeamBanners.kt: a site in two team folders is named by one read in the site's own mode, which is how the
        // viewer reads it, or else by the first.
        val holding = team.foldersHolding(feedId)
        val placedIn = holding.firstOrNull { it.readMode == mode } ?: holding.firstOrNull()
        val folder = placedIn ?: team.root ?: return null
        val people =
            when (mode) {
                TeamState.MODE_SHARED -> team.siteReaders[feedId].orEmpty().size
                TeamState.MODE_RECEIPTS -> team.siteReceivers[feedId].orEmpty().size
                else -> TeamReadStatus.audienceCount(folder, team.members)
            }
        return TeamReadStatus.banner(true, folder, mode, people, 0, team, viewerId)
    }

    /** What StoryViewAdapter.kt draws for a banner: its words in the reader's language, and the assigned faces. */
    data class Content(
        val title: String,
        val sentence: String,
        val assigned: String?,
        val assignees: List<TeamMember>,
        // TeamBanners.kt: a team folder's banner for someone who may edit the team's folders links to its settings in
        // the team dialog (TeamDialogActivity.kt), with the folder's title, or "" for the top level folder.
        val settingsFolder: String? = null,
    )

    fun content(
        context: Context,
        team: TeamState,
        banner: TeamReadStatus.Banner,
        folderPath: List<String>? = null,
    ): Content {
        val text = TeamText(context)
        val folder = folderPath?.let { team.folderAtPath(it) }?.takeIf { team.canEdit && it.id != null }
        return Content(
            title = text.bannerTitle(banner.title),
            sentence = text.bannerSentence(banner.sentence),
            assigned = text.bannerAssigned(banner.assigned),
            assignees = banner.assigneeIds.mapNotNull { team.member(it) },
            settingsFolder = folder?.let { if (it.root) "" else it.title },
        )
    }
}
