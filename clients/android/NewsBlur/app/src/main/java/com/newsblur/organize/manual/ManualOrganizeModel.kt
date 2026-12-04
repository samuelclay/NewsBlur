package com.newsblur.organize.manual

/*
 * ManualOrganizeModel.kt: the Manually Organize tab's logic in plain Kotlin, so Test_ManualOrganize*.kt can run it
 * on the JVM. It follows the web dialog (media/js/newsblur/reader/reader_organizer.js) and the feed list it embeds
 * in organizer mode: the selection of views/folder_view.js and views/feed_title_view.js, and the sort comparator of
 * models/folders.js.
 */

/** ManualOrganizeModel.kt: one subscribed site, with the stats the sorts read. */
data class OrganizerSite(
    val id: String,
    val title: String,
    val faviconUrl: String?,
    val subscribers: Int,
    val storiesPerMonth: Int,
    // ManualOrganizeModel.kt: 0 when the site has no story yet, as the web's last_story_seconds_ago is.
    val lastStorySecondsAgo: Long,
    val opens: Int,
)

/**
 * ManualOrganizeModel.kt: a folder of the reader's tree. [path] runs from the top level down, so the top level is
 * the empty path and "Tech" inside "News" is ["News", "Tech"]. [siteIds] keeps the server's order; the list sorts.
 */
data class OrganizerFolder(
    val path: List<String>,
    val siteIds: List<String>,
    val folders: List<OrganizerFolder>,
) {
    val name: String get() = path.lastOrNull().orEmpty()

    /** ManualOrganizeModel.kt: every site in this folder and the folders inside it, one per folder it sits in. */
    fun placements(): List<Placement> = siteIds.map { Placement(it, path) } + folders.flatMap { it.placements() }

    /** ManualOrganizeModel.kt: the folders inside this one at every depth, each before its own subfolders. */
    fun descendants(): List<OrganizerFolder> = sortedFolders().flatMap { listOf(it) + it.descendants() }

    fun find(target: List<String>): OrganizerFolder? {
        if (target == path) return this
        return folders.firstNotNullOfOrNull { child -> if (target.take(child.path.size) == child.path) child.find(target) else null }
    }

    // ManualOrganizeModel.kt: folders are alphabetical whatever the sort, as models/folders.js's comparator keeps them.
    fun sortedFolders(): List<OrganizerFolder> = folders.sortedWith(compareBy<OrganizerFolder> { it.name.lowercase() }.thenBy { it.name })

    companion object {
        val EMPTY = OrganizerFolder(emptyList(), emptyList(), emptyList())
    }
}

/** ManualOrganizeModel.kt: a site in one folder. A site kept in two folders has two placements. */
data class Placement(
    val siteId: String,
    val folder: List<String>,
) {
    // ManualOrganizeModel.kt: the folder name the endpoints take, as the web sends a feed's folder_title ("" is the
    // top level).
    val folderName: String get() = folder.lastOrNull().orEmpty()
}

enum class OrganizerHierarchy { NESTED, FLAT }

enum class OrganizerSort { NAME, SUBSCRIBERS, FREQUENCY, RECENCY, OPENS }

/** ManualOrganizeModel.kt: the sort and its direction, as reader_organizer.js's change_sort keeps them. */
data class OrganizerSorting(
    val sort: OrganizerSort = OrganizerSort.NAME,
    val inverse: Boolean = false,
) {
    // ManualOrganizeModel.kt: tapping the sort in use turns it around; another sort starts the right way up.
    fun tap(next: OrganizerSort): OrganizerSorting = if (next == sort) copy(inverse = !inverse) else OrganizerSorting(next)

    /**
     * ManualOrganizeModel.kt: models/folders.js's comparator. Name runs A to Z, ignoring a leading "The"; every other
     * sort puts the biggest number first and breaks ties by name. Inverse turns the whole order around. Recency reads
     * the seconds since the last story, so the longest silent sites come first and sites with no story come last, as
     * they do on the web. Sites without a title go last either way.
     */
    fun comparator(): Comparator<OrganizerSite> {
        val byName = compareBy<OrganizerSite> { nameSortKey(it.title) }
        val base =
            when (sort) {
                OrganizerSort.NAME -> byName
                OrganizerSort.SUBSCRIBERS -> compareByDescending<OrganizerSite> { it.subscribers }.then(byName)
                OrganizerSort.FREQUENCY -> compareByDescending<OrganizerSite> { it.storiesPerMonth }.then(byName)
                OrganizerSort.RECENCY -> compareByDescending<OrganizerSite> { it.lastStorySecondsAgo }.then(byName)
                OrganizerSort.OPENS -> compareByDescending<OrganizerSite> { it.opens }.then(byName)
            }.thenBy { it.id }
        val untitledLast = compareBy<OrganizerSite> { it.title.isBlank() }
        return untitledLast.then(if (inverse) base.reversed() else base)
    }
}

// ManualOrganizeModel.kt: models/folders.js's remove_articles, which drops a leading "the" from titles of two or
// more words.
internal fun nameSortKey(title: String): String {
    val lower = title.lowercase()
    val words = lower.split(" ")
    if (words.size <= 1) return lower
    return if (words[0] == "the") words.drop(1).joinToString(" ") else lower
}

/** ManualOrganizeModel.kt: a row of the site list. */
sealed interface OrganizerRow {
    val key: String

    data class FolderRow(
        val folder: OrganizerFolder,
        val depth: Int,
    ) : OrganizerRow {
        override val key: String get() = "folder:" + folder.path.joinToString("\u001F")
    }

    data class SiteRow(
        val site: OrganizerSite,
        val placement: Placement,
        val depth: Int,
        val flat: Boolean,
    ) : OrganizerRow {
        override val key: String
            get() = if (flat) "site:${site.id}" else "site:${site.id}:" + placement.folder.joinToString("\u001F")
    }
}

/**
 * ManualOrganizeModel.kt: the rows the list shows. Nested lists each folder's sites above its subfolders, as
 * models/folders.js puts feeds above folders, with the top level's sites first and no row of its own. Flat lists
 * every site once with no folders.
 */
fun organizerRows(
    tree: OrganizerFolder,
    sites: Map<String, OrganizerSite>,
    hierarchy: OrganizerHierarchy,
    sorting: OrganizerSorting,
): List<OrganizerRow> {
    val comparator = sorting.comparator()
    if (hierarchy == OrganizerHierarchy.FLAT) {
        val firstPlacements = tree.placements().filter { it.siteId in sites }.distinctBy { it.siteId }
        return firstPlacements
            .sortedWith(compareBy(comparator) { sites.getValue(it.siteId) })
            .map { OrganizerRow.SiteRow(sites.getValue(it.siteId), it, depth = 0, flat = true) }
    }
    val rows = mutableListOf<OrganizerRow>()

    fun addFolder(
        folder: OrganizerFolder,
        depth: Int,
    ) {
        folder.siteIds
            .mapNotNull { sites[it] }
            .sortedWith(comparator)
            .forEach { rows += OrganizerRow.SiteRow(it, Placement(it.id, folder.path), depth, flat = false) }
        folder.sortedFolders().forEach { child ->
            rows += OrganizerRow.FolderRow(child, depth)
            addFolder(child, depth + 1)
        }
    }
    addFolder(tree, 0)
    return rows
}

enum class FolderCheck { ALL, SOME, NONE }

/**
 * ManualOrganizeModel.kt: which sites are picked, one entry per folder a site is picked in, as the web's
 * highlighted_in_folders is. In Nested a row picks the site in its own folder only; in Flat a row picks or drops the
 * site in every folder it sits in (feed_title_view.js highlight).
 */
data class OrganizerSelection(
    val placements: Set<Placement> = emptySet(),
) {
    fun isPicked(row: OrganizerRow.SiteRow): Boolean =
        if (row.flat) placements.any { it.siteId == row.site.id } else row.placement in placements

    fun toggleSite(
        row: OrganizerRow.SiteRow,
        tree: OrganizerFolder,
    ): OrganizerSelection {
        if (!row.flat) {
            return OrganizerSelection(if (row.placement in placements) placements - row.placement else placements + row.placement)
        }
        val everywhere = tree.placements().filter { it.siteId == row.site.id }.toSet()
        return OrganizerSelection(if (isPicked(row)) placements - everywhere else placements + everywhere)
    }

    /**
     * ManualOrganizeModel.kt: folder_view.js's highlight_feeds. A folder whose sites are all picked, in it and in
     * every folder inside it, drops them all; otherwise it picks them all.
     */
    fun toggleFolder(
        folder: OrganizerFolder,
        sites: Map<String, OrganizerSite>,
    ): OrganizerSelection {
        val inside = folder.placements().filter { it.siteId in sites }.toSet()
        return OrganizerSelection(if (placements.containsAll(inside)) placements - inside else placements + inside)
    }

    fun folderCheck(
        folder: OrganizerFolder,
        sites: Map<String, OrganizerSite>,
    ): FolderCheck {
        val inside = folder.placements().filter { it.siteId in sites }
        val picked = inside.count { it in placements }
        return when {
            picked == 0 -> FolderCheck.NONE
            picked == inside.size -> FolderCheck.ALL
            else -> FolderCheck.SOME
        }
    }

    /**
     * ManualOrganizeModel.kt: the "N selected" count. Nested counts a site once for each folder it is picked in, as
     * folder_view.js's highlighted_count_unique_folders does; Flat counts each site once.
     */
    fun count(hierarchy: OrganizerHierarchy): Int =
        if (hierarchy == OrganizerHierarchy.FLAT) placements.map { it.siteId }.toSet().size else placements.size

    /**
     * ManualOrganizeModel.kt: the feeds_by_folder pairs a move or a delete sends, in list order. Nested sends each
     * picked placement. Flat sends every folder a picked site sits in, so a delete takes the site out of all of
     * them and unsubscribes it, and a move leaves it only in the folder it moves to. (The server removes one
     * placement per pair, so one pair with no folder, as the web sends, would leave the site in its other folders.)
     */
    fun feedsByFolder(
        tree: OrganizerFolder,
        hierarchy: OrganizerHierarchy,
    ): List<Placement> {
        val all = tree.placements()
        if (hierarchy == OrganizerHierarchy.NESTED) return all.filter { it in placements }.distinct()
        val pickedSites = placements.map { it.siteId }.toSet()
        return all.filter { it.siteId in pickedSites }.distinct()
    }

    /** ManualOrganizeModel.kt: drops picks whose site or folder is gone after the folders load again. */
    fun within(
        tree: OrganizerFolder,
        sites: Map<String, OrganizerSite>,
    ): OrganizerSelection {
        val present = tree.placements().filter { it.siteId in sites }.toSet()
        return if (present.containsAll(placements)) this else OrganizerSelection(placements.intersect(present))
    }

    /** ManualOrganizeModel.kt: Select All picks every site in every folder. */
    companion object {
        fun all(
            tree: OrganizerFolder,
            sites: Map<String, OrganizerSite>,
        ): OrganizerSelection = OrganizerSelection(tree.placements().filter { it.siteId in sites }.toSet())
    }
}

/** ManualOrganizeModel.kt: feed.relative_last_story_date in models/feeds.js, as a value the screen words. */
sealed interface StoryAge {
    data object Never : StoryAge

    data class Minutes(
        val count: Long,
    ) : StoryAge

    data class Hours(
        val count: Long,
    ) : StoryAge

    data class Days(
        val count: Long,
    ) : StoryAge
}

fun storyAge(secondsAgo: Long): StoryAge =
    when {
        secondsAgo <= 0 -> StoryAge.Never
        secondsAgo < 60 * 60 -> StoryAge.Minutes(secondsAgo / 60)
        secondsAgo < 24 * 60 * 60 -> StoryAge.Hours(secondsAgo / 60 / 60)
        else -> StoryAge.Days(secondsAgo / 60 / 60 / 24)
    }
