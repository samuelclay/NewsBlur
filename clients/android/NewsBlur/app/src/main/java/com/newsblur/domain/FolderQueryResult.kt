package com.newsblur.domain

import com.newsblur.team.TeamState

/** FolderQueryResult.kt: the feed list's folders, with the person's team (TeamState.kt), or null on no team. */
data class FolderQueryResult(
    val folders: LinkedHashMap<String, Folder>,
    val flatFolders: LinkedHashMap<String, Folder>,
    val team: TeamState? = null,
)
