package com.newsblur.domain

import com.newsblur.util.AppConstants

/**
 * FolderHierarchy.kt shares path ordering and subtree rules between lists and pickers. pinnedTopLevel names the team's
 * top level folder (TeamState.kt rootTitle), which the feed list draws above every folder of the person's own,
 * whatever its name; null, as on no team, keeps the reader's own order.
 */
class FolderHierarchy(
    folders: Collection<Folder>,
    pinnedTopLevel: String?,
) {
    constructor(folders: Collection<Folder>) : this(folders, null)

    private val byPath = folders.associateBy { it.flatName() }
    val ordered: List<Folder> =
        if (pinnedTopLevel == null) {
            folders.sortedWith(Folder.FolderComparator)
        } else {
            folders.sortedWith(compareBy<Folder> { pinnedRank(it, pinnedTopLevel) }.then(Folder.FolderComparator))
        }

    // FolderHierarchy.kt: the root folder first, then the pinned folder and everything in it, then the person's own.
    private fun pinnedRank(
        folder: Folder,
        pinnedTopLevel: String,
    ): Int {
        if (folder.name == AppConstants.ROOT_FOLDER) return 0
        val topLevel = folder.parents.firstOrNull { it != AppConstants.ROOT_FOLDER } ?: folder.name
        return if (topLevel == pinnedTopLevel) 1 else 2
    }

    private val subtreeFeeds = mutableMapOf<String, Set<String>>()

    fun feedIds(path: String): Set<String> =
        subtreeFeeds.getOrPut(path) {
            val folder = byPath[path]
            if (folder == null) {
                emptySet()
            } else {
                buildSet {
                    addAll(folder.feedIds)
                    folder.children.forEach { addAll(feedIds(folder.childPath(it))) }
                }
            }
        }

    fun visibleFolders(matchingPaths: Set<String>, closedPaths: Set<String>): List<Folder> {
        val included = mutableSetOf(AppConstants.ROOT_FOLDER)
        for (path in matchingPaths) {
            var folder = byPath[path]
            while (folder != null && included.add(folder.flatName())) {
                folder = byPath[folder.parentPath()]
            }
        }
        return ordered.filter { folder ->
            if (folder.flatName() !in included) return@filter false
            var parent = byPath[folder.parentPath()]
            while (parent != null && parent.name != AppConstants.ROOT_FOLDER) {
                if (parent.flatName() in closedPaths) return@filter false
                parent = byPath[parent.parentPath()]
            }
            true
        }
    }
}
