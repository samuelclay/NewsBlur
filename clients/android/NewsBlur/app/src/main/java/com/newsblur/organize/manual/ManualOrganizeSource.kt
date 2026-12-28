package com.newsblur.organize.manual

import android.os.CancellationSignal
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Feed
import com.newsblur.domain.Folder
import com.newsblur.util.AppConstants
import java.time.Duration
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import javax.inject.Inject

/** ManualOrganizeSource.kt: the folders and sites the tab lists, with the ids of the sites it knows. */
data class OrganizerData(
    val tree: OrganizerFolder,
    val sites: Map<String, OrganizerSite>,
)

/**
 * ManualOrganizeSource.kt: reads the reader's folders and sites from the app's database, the copy SyncService keeps
 * of /reader/feeds (FeedFolderResponse.java), as the web dialog reads NEWSBLUR.assets.
 */
class ManualOrganizeSource
    @Inject
    constructor(
        private val dbHelper: BlurDatabaseHelper,
    ) {
        fun load(): OrganizerData {
            val signal = CancellationSignal()
            val now = Instant.now()
            val sites = LinkedHashMap<String, OrganizerSite>()
            dbHelper.getFeedsCursor(signal).use { cursor ->
                while (cursor.moveToNext()) {
                    val feed = Feed.fromCursor(cursor)
                    sites[feed.feedId] = organizerSite(feed, now)
                }
            }
            val folders = dbHelper.getFolders().associateBy { it.flatName() }
            val root = folders[AppConstants.ROOT_FOLDER]
            val tree = if (root == null) OrganizerFolder.EMPTY else organizerFolder(root, emptyList(), folders, sites)
            return OrganizerData(tree, sites)
        }

        // ManualOrganizeSource.kt: Folder.java names each child by its leaf; Folder.childPath() finds its row.
        private fun organizerFolder(
            folder: Folder,
            path: List<String>,
            folders: Map<String, Folder>,
            sites: Map<String, OrganizerSite>,
        ): OrganizerFolder {
            val children =
                folder.children.distinct().mapNotNull { childName ->
                    folders[folder.childPath(childName)]?.let { organizerFolder(it, path + childName, folders, sites) }
                }
            return OrganizerFolder(path, folder.feedIds.filter { it in sites }.distinct(), children)
        }

        private fun organizerSite(
            feed: Feed,
            now: Instant,
        ) = OrganizerSite(
            id = feed.feedId,
            title = feed.title.orEmpty(),
            faviconUrl = feed.faviconUrl,
            subscribers = feed.subscribers?.trim()?.toIntOrNull() ?: 0,
            storiesPerMonth = feed.storiesPerMonth,
            lastStorySecondsAgo = secondsSince(feed.lastStoryDate, now),
            opens = feed.feedOpens,
        )

        // ManualOrganizeSource.kt: last_story_date is UTC. /reader/feeds sends it as isoformat(), "2026-12-01T14:03:22.310775",
        // and older payloads as "2026-12-01 14:03:22"; the seconds are enough for "N days ago".
        private fun secondsSince(
            lastStoryDate: String?,
            now: Instant,
        ): Long {
            if (lastStoryDate.isNullOrBlank()) return 0
            return runCatching {
                val story = LocalDateTime.parse(lastStoryDate.take(19).replace('T', ' '), STORY_DATE).toInstant(ZoneOffset.UTC)
                Duration.between(story, now).seconds
            }.getOrDefault(0)
        }

        private companion object {
            val STORY_DATE: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
        }
    }
