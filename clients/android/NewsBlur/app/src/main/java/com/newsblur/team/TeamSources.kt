package com.newsblur.team

import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.annotations.SerializedName
import com.newsblur.R
import com.newsblur.team.TeamRequests.Request
import java.net.URI
import java.util.Locale

/**
 * TeamSources.kt: Step 21 (Sources, Section 15) Android models, JSON parsers, pure validation and
 * formatting rules (TeamSourceRules), and request builders (TeamSourceRequests) matching
 * apps/team/library.py, apps/team/newsletters.py, apps/team/page_watchers.py, apps/team/imports.py,
 * apps/team/starter_folders.py, apps/team/media_sources.py, and apps/team/views.py.
 * Rendered by TeamSourcesViews.kt.
 */

// ===== Shared Folder Reference =====

data class TeamSourceFolderRef(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("title") val title: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSourceFolderRef? {
            if (obj == null) return null
            val fid = obj.sourceLong("folder_id") ?: return null
            return TeamSourceFolderRef(
                folderId = fid,
                title = obj.sourceString("title").orEmpty(),
            )
        }

        fun listFrom(array: JsonArray?): List<TeamSourceFolderRef> =
            array?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

// ===== 1. Team Library & Flat-Team Site Suggestions =====

data class TeamLibraryItem(
    @SerializedName("entry_id") val entryId: Long? = null,
    @SerializedName("feed_id") val feedId: Long? = null,
    @SerializedName("feed_address") val feedAddress: String = "",
    @SerializedName("feed_link") val feedLink: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("description") val description: String = "",
    @SerializedName("category") val category: String = "",
    @SerializedName("source_kind") val sourceKind: String = TeamSourceRules.KIND_RSS,
    @SerializedName("in_team_folders") val inTeamFolders: List<TeamSourceFolderRef> = emptyList(),
    @SerializedName("submitted_by") val submittedBy: String? = null,
    @SerializedName("can_remove") val canRemove: Boolean = false,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamLibraryItem? {
            if (obj == null) return null
            val addr = obj.sourceString("feed_address") ?: return null
            val title = obj.sourceString("title") ?: addr
            return TeamLibraryItem(
                entryId = obj.sourceLong("entry_id"),
                feedId = obj.sourceLong("feed_id"),
                feedAddress = addr,
                feedLink = obj.sourceString("feed_link").orEmpty(),
                title = title,
                description = obj.sourceString("description").orEmpty(),
                category = obj.sourceString("category").orEmpty(),
                sourceKind = obj.sourceString("source_kind") ?: TeamSourceRules.detectSourceKind(addr, title),
                inTeamFolders = TeamSourceFolderRef.listFrom(obj.get("in_team_folders") as? JsonArray),
                submittedBy = obj.sourceString("submitted_by"),
                canRemove = obj.sourceBool("can_remove", false),
            )
        }
    }
}

data class TeamLibraryData(
    @SerializedName("items") val items: List<TeamLibraryItem> = emptyList(),
    @SerializedName("categories") val categories: List<String> = emptyList(),
    @SerializedName("can_edit") val canEdit: Boolean = true,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamLibraryData? {
            if (obj == null) return null
            if (!obj.has("items") && !obj.has("categories") && !obj.has("can_edit")) return null
            return TeamLibraryData(
                items =
                    (obj.get("items") as? JsonArray)
                        ?.mapNotNull { TeamLibraryItem.fromJson(it as? JsonObject) }
                        .orEmpty(),
                categories = obj.sourceStrings("categories"),
                canEdit = obj.sourceBool("can_edit", true),
            )
        }

        fun fromBody(body: JsonObject?): TeamLibraryData? = fromJson(body?.get("library") as? JsonObject)
    }
}

data class TeamSiteSuggestion(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("url") val url: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("note") val note: String = "",
    @SerializedName("status") val status: String = TeamSourceRules.STATUS_PENDING,
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String? = null,
    @SerializedName("feed_id") val feedId: Long? = null,
    @SerializedName("source_kind") val sourceKind: String = TeamSourceRules.KIND_RSS,
    @SerializedName("suggested_by") val suggestedBy: String? = null,
    @SerializedName("resolved_by") val resolvedBy: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
    @SerializedName("resolved_at") val resolvedAt: Long? = null,
) {
    val isPending: Boolean get() = status == TeamSourceRules.STATUS_PENDING
    val isApproved: Boolean get() = status == TeamSourceRules.STATUS_APPROVED
    val isDismissed: Boolean get() = status == TeamSourceRules.STATUS_DISMISSED

    companion object {
        fun fromJson(obj: JsonObject?): TeamSiteSuggestion? {
            if (obj == null) return null
            val id = obj.sourceLong("id") ?: return null
            val url = obj.sourceString("url") ?: return null
            val title = obj.sourceString("title") ?: url
            return TeamSiteSuggestion(
                id = id,
                url = url,
                title = title,
                note = obj.sourceString("note").orEmpty(),
                status = obj.sourceString("status") ?: TeamSourceRules.STATUS_PENDING,
                folderId = obj.sourceLong("folder_id"),
                folderTitle = obj.sourceString("folder_title"),
                feedId = obj.sourceLong("feed_id"),
                sourceKind = obj.sourceString("source_kind") ?: TeamSourceRules.detectSourceKind(url, title),
                suggestedBy = obj.sourceString("suggested_by"),
                resolvedBy = obj.sourceString("resolved_by"),
                createdAt = obj.sourceLong("created_at"),
                resolvedAt = obj.sourceLong("resolved_at"),
            )
        }

        fun listFrom(body: JsonObject?): List<TeamSiteSuggestion> =
            (body?.get("suggestions") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamLibraryPayload(
    val library: TeamLibraryData,
    val suggestions: List<TeamSiteSuggestion>,
) {
    companion object {
        fun from(body: JsonObject?): TeamLibraryPayload? {
            if (body == null) return null
            if (!body.has("library") && !body.has("suggestions")) return null
            return TeamLibraryPayload(
                library = TeamLibraryData.fromBody(body) ?: TeamLibraryData(),
                suggestions = TeamSiteSuggestion.listFrom(body),
            )
        }
    }
}

// ===== 2. Team Newsletter Addresses =====

data class TeamNewsletterAddress(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("is_default") val isDefault: Boolean = false,
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("default_folder_id") val defaultFolderId: Long? = null,
    @SerializedName("target_folder_id") val targetFolderId: Long? = null,
    @SerializedName("target_folder_title") val targetFolderTitle: String = "",
    @SerializedName("email") val email: String = "",
    @SerializedName("label") val label: String = "",
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("received_count") val receivedCount: Int = 0,
    @SerializedName("last_received_at") val lastReceivedAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamNewsletterAddress? {
            if (obj == null) return null
            val id = obj.sourceLong("id") ?: return null
            val email = obj.sourceString("email") ?: return null
            return TeamNewsletterAddress(
                id = id,
                isDefault = obj.sourceBool("is_default", false),
                folderId = obj.sourceLong("folder_id"),
                defaultFolderId = obj.sourceLong("default_folder_id"),
                targetFolderId = obj.sourceLong("target_folder_id"),
                targetFolderTitle = obj.sourceString("target_folder_title").orEmpty(),
                email = email,
                label = obj.sourceString("label").orEmpty(),
                enabled = obj.sourceBool("enabled", true),
                receivedCount = obj.sourceInt("received_count") ?: 0,
                lastReceivedAt = obj.sourceLong("last_received_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamNewsletterAddress? = fromJson(body?.get("address") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamNewsletterAddress> =
            (body?.get("addresses") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

// ===== 3. Page Change Watchers & Shared Web Feeds =====

data class TeamPageWatcher(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("name") val name: String = "",
    @SerializedName("url") val url: String = "",
    @SerializedName("css_selector") val cssSelector: String = "",
    @SerializedName("folder_id") val folderId: Long? = null,
    @SerializedName("folder_title") val folderTitle: String? = null,
    @SerializedName("feed_id") val feedId: Long? = null,
    @SerializedName("check_interval_minutes") val checkIntervalMinutes: Int = TeamSourceRules.INTERVAL_SIX_HOURS,
    @SerializedName("min_change_chars") val minChangeChars: Int = TeamSourceRules.DEFAULT_MIN_CHANGE_CHARS,
    @SerializedName("enabled") val enabled: Boolean = true,
    @SerializedName("has_baseline") val hasBaseline: Boolean = false,
    @SerializedName("change_count") val changeCount: Int = 0,
    @SerializedName("last_checked_at") val lastCheckedAt: Long? = null,
    @SerializedName("last_changed_at") val lastChangedAt: Long? = null,
    @SerializedName("last_error") val lastError: String = "",
) {
    fun toDraft(): TeamPageWatcherDraft =
        TeamPageWatcherDraft(
            watcherId = id.takeIf { it > 0L },
            name = name,
            url = url,
            cssSelector = cssSelector,
            folderId = folderId,
            checkIntervalMinutes = checkIntervalMinutes,
            minChangeChars = minChangeChars,
            enabled = enabled,
        )

    companion object {
        fun fromJson(obj: JsonObject?): TeamPageWatcher? {
            if (obj == null) return null
            val id = obj.sourceLong("id") ?: return null
            return TeamPageWatcher(
                id = id,
                name = obj.sourceString("name").orEmpty(),
                url = obj.sourceString("url").orEmpty(),
                cssSelector = obj.sourceString("css_selector").orEmpty(),
                folderId = obj.sourceLong("folder_id"),
                folderTitle = obj.sourceString("folder_title"),
                feedId = obj.sourceLong("feed_id"),
                checkIntervalMinutes = obj.sourceInt("check_interval_minutes") ?: TeamSourceRules.INTERVAL_SIX_HOURS,
                minChangeChars = obj.sourceInt("min_change_chars") ?: TeamSourceRules.DEFAULT_MIN_CHANGE_CHARS,
                enabled = obj.sourceBool("enabled", true),
                hasBaseline = obj.sourceBool("has_baseline", false),
                changeCount = obj.sourceInt("change_count") ?: 0,
                lastCheckedAt = obj.sourceLong("last_checked_at"),
                lastChangedAt = obj.sourceLong("last_changed_at"),
                lastError = obj.sourceString("last_error").orEmpty(),
            )
        }

        fun fromBody(body: JsonObject?): TeamPageWatcher? = fromJson(body?.get("watcher") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamPageWatcher> =
            (body?.get("watchers") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamPageWatcherDraft(
    val watcherId: Long? = null,
    val name: String = "",
    val url: String = "",
    val cssSelector: String = "",
    val folderId: Long? = null,
    val checkIntervalMinutes: Int = TeamSourceRules.INTERVAL_SIX_HOURS,
    val minChangeChars: Int = TeamSourceRules.DEFAULT_MIN_CHANGE_CHARS,
    val enabled: Boolean = true,
)

data class TeamPageWatcherCheckResult(
    @SerializedName("checked") val checked: Boolean = false,
    @SerializedName("changed") val changed: Boolean = false,
    @SerializedName("baseline_set") val baselineSet: Boolean = false,
    @SerializedName("story_hash") val storyHash: String? = null,
    @SerializedName("error") val error: String = "",
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamPageWatcherCheckResult? {
            val obj = body?.get("result") as? JsonObject ?: return null
            return TeamPageWatcherCheckResult(
                checked = obj.sourceBool("checked", false),
                changed = obj.sourceBool("changed", false),
                baselineSet = obj.sourceBool("baseline_set", false),
                storyHash = obj.sourceString("story_hash"),
                error = obj.sourceString("error").orEmpty(),
            )
        }
    }
}

data class TeamSharedWebFeed(
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("title") val title: String = "",
    @SerializedName("url") val url: String = "",
    @SerializedName("feed_address") val feedAddress: String = "",
    @SerializedName("mark_unread_on_change") val markUnreadOnChange: Boolean = false,
    @SerializedName("staleness_days") val stalenessDays: Int = 30,
    @SerializedName("folders") val folders: List<TeamSourceFolderRef> = emptyList(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSharedWebFeed? {
            if (obj == null) return null
            val fid = obj.sourceLong("feed_id") ?: return null
            val url = obj.sourceString("url").orEmpty()
            return TeamSharedWebFeed(
                feedId = fid,
                title = obj.sourceString("title") ?: url,
                url = url,
                feedAddress = obj.sourceString("feed_address") ?: "webfeed:$url",
                markUnreadOnChange = obj.sourceBool("mark_unread_on_change", false),
                stalenessDays = obj.sourceInt("staleness_days") ?: 30,
                folders = TeamSourceFolderRef.listFrom(obj.get("folders") as? JsonArray),
            )
        }

        fun listFrom(body: JsonObject?): List<TeamSharedWebFeed> =
            (body?.get("webfeeds") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamWatchersPayload(
    val watchers: List<TeamPageWatcher>,
    val webfeeds: List<TeamSharedWebFeed>,
) {
    companion object {
        fun from(body: JsonObject?): TeamWatchersPayload? {
            if (body == null) return null
            if (!body.has("watchers") && !body.has("webfeeds")) return null
            return TeamWatchersPayload(
                watchers = TeamPageWatcher.listFrom(body),
                webfeeds = TeamSharedWebFeed.listFrom(body),
            )
        }
    }
}

// ===== 4. Google Alerts & OPML Import Results =====

data class TeamGoogleAlertsImportResult(
    @SerializedName("added_count") val addedCount: Int = 0,
    @SerializedName("existing_count") val existingCount: Int = 0,
    @SerializedName("invalid_count") val invalidCount: Int = 0,
    @SerializedName("invalid") val invalid: List<String> = emptyList(),
    @SerializedName("folder_id") val folderId: Long? = null,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamGoogleAlertsImportResult? {
            val obj = body?.get("result") as? JsonObject ?: return null
            return TeamGoogleAlertsImportResult(
                addedCount = obj.sourceInt("added_count") ?: 0,
                existingCount = obj.sourceInt("existing_count") ?: 0,
                invalidCount = obj.sourceInt("invalid_count") ?: 0,
                invalid = obj.sourceStrings("invalid"),
                folderId = obj.sourceLong("folder_id"),
            )
        }
    }
}

data class TeamOpmlImportResult(
    @SerializedName("folders_created") val foldersCreated: Int = 0,
    @SerializedName("feeds_added") val feedsAdded: Int = 0,
    @SerializedName("feeds_existing") val feedsExisting: Int = 0,
    @SerializedName("errors") val errors: Int = 0,
    @SerializedName("folder_id") val folderId: Long? = null,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamOpmlImportResult? {
            val obj = body?.get("result") as? JsonObject ?: return null
            return TeamOpmlImportResult(
                foldersCreated = obj.sourceInt("folders_created") ?: 0,
                feedsAdded = obj.sourceInt("feeds_added") ?: 0,
                feedsExisting = obj.sourceInt("feeds_existing") ?: 0,
                errors = obj.sourceInt("errors") ?: 0,
                folderId = obj.sourceLong("folder_id"),
            )
        }
    }
}

// ===== 5. Starter Folders & Folder Suggestions =====

data class TeamStarterSite(
    @SerializedName("title") val title: String = "",
    @SerializedName("url") val url: String = "",
    @SerializedName("description") val description: String = "",
    @SerializedName("source_kind") val sourceKind: String = TeamSourceRules.KIND_RSS,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamStarterSite? {
            if (obj == null) return null
            val url = obj.sourceString("url") ?: return null
            val title = obj.sourceString("title") ?: url
            return TeamStarterSite(
                title = title,
                url = url,
                description = obj.sourceString("description").orEmpty(),
                sourceKind = obj.sourceString("source_kind") ?: TeamSourceRules.detectSourceKind(url, title),
            )
        }
    }
}

data class TeamStarterPack(
    @SerializedName("slug") val slug: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("description") val description: String = "",
    @SerializedName("category") val category: String = "",
    @SerializedName("site_count") val siteCount: Int = 0,
    @SerializedName("sites") val sites: List<TeamStarterSite> = emptyList(),
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamStarterPack? {
            if (obj == null) return null
            val slug = obj.sourceString("slug") ?: return null
            val sites =
                (obj.get("sites") as? JsonArray)
                    ?.mapNotNull { TeamStarterSite.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamStarterPack(
                slug = slug,
                title = obj.sourceString("title") ?: slug,
                description = obj.sourceString("description").orEmpty(),
                category = obj.sourceString("category").orEmpty(),
                siteCount = obj.sourceInt("site_count") ?: sites.size,
                sites = sites,
            )
        }

        fun listFrom(body: JsonObject?): List<TeamStarterPack> =
            (body?.get("packs") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamStarterInstallResult(
    @SerializedName("pack_slug") val packSlug: String = "",
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("added_count") val addedCount: Int = 0,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamStarterInstallResult? {
            val obj = body?.get("installed") as? JsonObject ?: return null
            val slug = obj.sourceString("pack_slug") ?: return null
            return TeamStarterInstallResult(
                packSlug = slug,
                folderId = obj.sourceLong("folder_id") ?: 0L,
                folderTitle = obj.sourceString("folder_title").orEmpty(),
                addedCount = obj.sourceInt("added_count") ?: 0,
            )
        }
    }
}

data class TeamFolderSiteSuggestion(
    @SerializedName("title") val title: String = "",
    @SerializedName("url") val url: String = "",
    @SerializedName("description") val description: String = "",
    @SerializedName("category") val category: String = "",
    @SerializedName("source_kind") val sourceKind: String = TeamSourceRules.KIND_RSS,
    @SerializedName("reason") val reason: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamFolderSiteSuggestion? {
            if (obj == null) return null
            val url = obj.sourceString("url") ?: return null
            val title = obj.sourceString("title") ?: url
            return TeamFolderSiteSuggestion(
                title = title,
                url = url,
                description = obj.sourceString("description").orEmpty(),
                category = obj.sourceString("category").orEmpty(),
                sourceKind = obj.sourceString("source_kind") ?: TeamSourceRules.detectSourceKind(url, title),
                reason = obj.sourceString("reason").orEmpty(),
            )
        }
    }
}

data class TeamFolderSuggestionsPayload(
    @SerializedName("folder_id") val folderId: Long = 0L,
    @SerializedName("folder_title") val folderTitle: String = "",
    @SerializedName("suggestions") val suggestions: List<TeamFolderSiteSuggestion> = emptyList(),
) {
    companion object {
        fun from(body: JsonObject?): TeamFolderSuggestionsPayload? {
            if (body == null) return null
            val fid = body.sourceLong("folder_id") ?: return null
            return TeamFolderSuggestionsPayload(
                folderId = fid,
                folderTitle = body.sourceString("folder_title").orEmpty(),
                suggestions =
                    (body.get("suggestions") as? JsonArray)
                        ?.mapNotNull { TeamFolderSiteSuggestion.fromJson(it as? JsonObject) }
                        .orEmpty(),
            )
        }
    }
}

// ===== 6. Media Sources & Team-Searchable Transcripts =====

data class TeamMediaSourceResult(
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("feed_address") val feedAddress: String = "",
    @SerializedName("title") val title: String = "",
    @SerializedName("source_kind") val sourceKind: String = TeamSourceRules.KIND_RSS,
    @SerializedName("folder_id") val folderId: Long? = null,
) {
    companion object {
        fun fromBody(body: JsonObject?): TeamMediaSourceResult? {
            val obj = body?.get("source") as? JsonObject ?: return null
            val fid = obj.sourceLong("feed_id") ?: return null
            val addr = obj.sourceString("feed_address").orEmpty()
            val title = obj.sourceString("title") ?: addr
            return TeamMediaSourceResult(
                feedId = fid,
                feedAddress = addr,
                title = title,
                sourceKind = obj.sourceString("source_kind") ?: TeamSourceRules.detectSourceKind(addr, title),
                folderId = obj.sourceLong("folder_id"),
            )
        }
    }
}

data class TeamTranscriptSegment(
    @SerializedName("start") val start: Double = 0.0,
    @SerializedName("text") val text: String = "",
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamTranscriptSegment? {
            if (obj == null) return null
            val text = obj.sourceString("text") ?: return null
            return TeamTranscriptSegment(
                start = (obj.sourceDouble("start") ?: 0.0).coerceAtLeast(0.0),
                text = text,
            )
        }
    }
}

data class TeamStoryTranscript(
    @SerializedName("id") val id: Long = 0L,
    @SerializedName("feed_id") val feedId: Long = 0L,
    @SerializedName("feed_title") val feedTitle: String = "",
    @SerializedName("story_hash") val storyHash: String = "",
    @SerializedName("story_title") val storyTitle: String = "",
    @SerializedName("story_permalink") val storyPermalink: String = "",
    @SerializedName("media_kind") val mediaKind: String = TeamSourceRules.MEDIA_PODCAST,
    @SerializedName("media_url") val mediaUrl: String = "",
    @SerializedName("transcript_text") val transcriptText: String = "",
    @SerializedName("segments") val segments: List<TeamTranscriptSegment> = emptyList(),
    @SerializedName("duration_seconds") val durationSeconds: Int = 0,
    @SerializedName("duration_label") val durationLabel: String = "00:00",
    @SerializedName("model") val model: String = "",
    @SerializedName("snippet") val snippet: String = "",
    @SerializedName("matched_start") val matchedStart: Double? = null,
    @SerializedName("matched_timestamp") val matchedTimestamp: String? = null,
    @SerializedName("created_at") val createdAt: Long? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamStoryTranscript? {
            if (obj == null) return null
            val id = obj.sourceLong("id") ?: return null
            val duration = obj.sourceInt("duration_seconds") ?: 0
            val matchedStart = obj.sourceDouble("matched_start")
            return TeamStoryTranscript(
                id = id,
                feedId = obj.sourceLong("feed_id") ?: 0L,
                feedTitle = obj.sourceString("feed_title").orEmpty(),
                storyHash = obj.sourceString("story_hash").orEmpty(),
                storyTitle = obj.sourceString("story_title").orEmpty(),
                storyPermalink = obj.sourceString("story_permalink").orEmpty(),
                mediaKind = obj.sourceString("media_kind") ?: TeamSourceRules.MEDIA_PODCAST,
                mediaUrl = obj.sourceString("media_url").orEmpty(),
                transcriptText = obj.sourceStringAllowEmpty("transcript_text").orEmpty(),
                segments =
                    (obj.get("segments") as? JsonArray)
                        ?.mapNotNull { TeamTranscriptSegment.fromJson(it as? JsonObject) }
                        .orEmpty(),
                durationSeconds = duration,
                durationLabel = obj.sourceString("duration_label") ?: TeamSourceRules.formatTimestamp(duration),
                model = obj.sourceString("model").orEmpty(),
                snippet = obj.sourceStringAllowEmpty("snippet").orEmpty(),
                matchedStart = matchedStart,
                matchedTimestamp =
                    obj.sourceString("matched_timestamp")
                        ?: matchedStart?.let { TeamSourceRules.formatTimestamp(it) },
                createdAt = obj.sourceLong("created_at"),
            )
        }

        fun fromBody(body: JsonObject?): TeamStoryTranscript? = fromJson(body?.get("transcript") as? JsonObject)

        fun listFrom(body: JsonObject?): List<TeamStoryTranscript> =
            (body?.get("results") as? JsonArray)?.mapNotNull { fromJson(it as? JsonObject) }.orEmpty()
    }
}

data class TeamTranscriptSearchPayload(
    @SerializedName("query") val query: String = "",
    @SerializedName("results") val results: List<TeamStoryTranscript> = emptyList(),
) {
    companion object {
        fun from(body: JsonObject?): TeamTranscriptSearchPayload? {
            if (body == null || !body.has("results")) return null
            return TeamTranscriptSearchPayload(
                query = body.sourceStringAllowEmpty("query").orEmpty(),
                results = TeamStoryTranscript.listFrom(body),
            )
        }
    }
}

// ===== Rules, Classification, Validation & Formatting =====

object TeamSourceRules {
    const val KIND_RSS = "rss"
    const val KIND_REDDIT = "reddit"
    const val KIND_YOUTUBE = "youtube"
    const val KIND_PODCAST = "podcast"
    const val KIND_NEWSLETTER = "newsletter"
    const val KIND_WEBFEED = "webfeed"
    const val KIND_PAGE_WATCHER = "page_watcher"

    const val MEDIA_PODCAST = "podcast"
    const val MEDIA_VIDEO = "video"

    const val STATUS_ALL = "all"
    const val STATUS_PENDING = "pending"
    const val STATUS_APPROVED = "approved"
    const val STATUS_DISMISSED = "dismissed"

    const val DECISION_APPROVE = "approve"
    const val DECISION_DISMISS = "dismiss"

    const val INTERVAL_HOURLY = 60
    const val INTERVAL_SIX_HOURS = 360
    const val INTERVAL_DAILY = 1440
    const val INTERVAL_WEEKLY = 10080

    val WATCHER_INTERVALS = listOf(INTERVAL_HOURLY, INTERVAL_SIX_HOURS, INTERVAL_DAILY, INTERVAL_WEEKLY)
    val MEDIA_KINDS = listOf(MEDIA_PODCAST, MEDIA_VIDEO)

    const val DEFAULT_MIN_CHANGE_CHARS = 20
    const val MAX_MIN_CHANGE_CHARS = 5000
    const val MAX_WATCHER_NAME_LENGTH = 160
    const val MAX_URL_LENGTH = 764
    const val MAX_CSS_SELECTOR_LENGTH = 255
    const val MAX_TITLE_LENGTH = 200
    const val MAX_DESCRIPTION_LENGTH = 500
    const val MAX_CATEGORY_LENGTH = 80
    const val MAX_NOTE_LENGTH = 1000
    const val MAX_NEWSLETTER_LABEL_LENGTH = 120
    const val MAX_STARTER_FOLDER_TITLE_LENGTH = 64

    private val SCHEME_RE = Regex("^https?://", RegexOption.IGNORE_CASE)
    private val ANY_SCHEME_RE = Regex("^[a-zA-Z][a-zA-Z0-9+.-]*:")
    private val REDDIT_SHORT_RE = Regex("^/?r/([A-Za-z0-9_]{2,40})/?$", RegexOption.IGNORE_CASE)
    private val REDDIT_URL_RE =
        Regex(
            "^https?://(?:www\\.|old\\.|new\\.|np\\.)?reddit\\.com/r/([A-Za-z0-9_]{2,40})(?:/(?:hot|new|top|rising))?/?(?:\\.rss)?$",
            RegexOption.IGNORE_CASE,
        )
    private val YOUTUBE_CHANNEL_RE =
        Regex("^https?://(?:www\\.|m\\.)?youtube\\.com/channel/(UC[A-Za-z0-9_-]{10,40})", RegexOption.IGNORE_CASE)
    private val YOUTUBE_PLAYLIST_RE =
        Regex("^https?://(?:www\\.|m\\.)?youtube\\.com/(?:playlist|watch)\\?.*list=([A-Za-z0-9_-]{8,64})", RegexOption.IGNORE_CASE)
    private val YOUTUBE_HANDLE_RE =
        Regex("^https?://(?:www\\.|m\\.)?youtube\\.com/@([A-Za-z0-9._-]{2,60})", RegexOption.IGNORE_CASE)
    private val APPLE_PODCAST_RE =
        Regex("^https?://podcasts\\.apple\\.com/.+/id(\\d+)", RegexOption.IGNORE_CASE)
    private val GOOGLE_ALERTS_HOST_RE = Regex("^(?:www\\.)?google\\.[a-z.]{2,12}$", RegexOption.IGNORE_CASE)
    private val INLINE_URL_RE = Regex("https?://[^\\s<>\"']+")
    private val OPML_XML_URL_RE = Regex("xmlurl\\s*=\\s*[\"']([^\"']+)[\"']", RegexOption.IGNORE_CASE)
    private val IPV4_RE = Regex("^(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})\\.(\\d{1,3})$")

    private val PODCAST_URL_TOKENS =
        listOf(
            "podcasts.apple.com",
            "feeds.transistor.fm",
            "feeds.simplecast.com",
            "feeds.megaphone.fm",
            "anchor.fm/s/",
            "feeds.buzzsprout.com",
            "feeds.captivate.fm",
            "feeds.libsyn.com",
            "feeds.fireside.fm",
            "feeds.acast.com",
            "feeds.podbean.com",
            "podcast",
        )

    enum class ValidationError(
        @param:StringRes val messageRes: Int,
    ) {
        URL_REQUIRED(R.string.team_sources_error_url_required),
        INVALID_URL(R.string.team_sources_error_invalid_url),
        UNSAFE_URL(R.string.team_sources_error_unsafe_url),
        WATCHER_NAME_REQUIRED(R.string.team_sources_error_watcher_name),
        INVALID_WATCHER_INTERVAL(R.string.team_sources_error_watcher_interval),
        INVALID_CSS_SELECTOR(R.string.team_sources_error_watcher_selector),
        INVALID_MIN_CHANGE_CHARS(R.string.team_sources_error_watcher_min_chars),
        GOOGLE_ALERTS_REQUIRED(R.string.team_sources_error_google_alerts),
        OPML_REQUIRED(R.string.team_sources_error_opml_required),
        INVALID_OPML(R.string.team_sources_error_invalid_opml),
        INVALID_TRANSCRIPT(R.string.team_sources_error_transcript),
    }

    data class ValidationResult(
        val ok: Boolean,
        val error: ValidationError? = null,
    ) {
        companion object {
            val VALID = ValidationResult(true, null)

            fun fail(error: ValidationError) = ValidationResult(false, error)
        }
    }

    data class SourcePreview(
        val normalizedUrl: String,
        val sourceKind: String,
        val defaultTitle: String,
    )

    data class GoogleAlertsSummary(
        val validCount: Int,
        val invalidCount: Int,
        val isOpml: Boolean,
    ) {
        val totalCount: Int get() = validCount + invalidCount
    }

    // ---- Source-Kind Detection & Normalization Preview ----

    /** Matches apps/team/media_sources.py detect_source_kind. */
    fun detectSourceKind(
        feedAddress: String?,
        feedTitle: String? = "",
    ): String {
        val addr = feedAddress?.trim()?.lowercase(Locale.US).orEmpty()
        if (addr.startsWith("newsletter:")) return KIND_NEWSLETTER
        if (addr.startsWith("webfeed:")) return KIND_WEBFEED
        if (addr.startsWith("pagewatch:")) return KIND_PAGE_WATCHER
        if (addr.contains("reddit.com/r/") || addr.startsWith("r/") || addr.startsWith("/r/")) return KIND_REDDIT
        if (addr.contains("youtube.com/") || addr.contains("youtu.be/")) return KIND_YOUTUBE
        if (PODCAST_URL_TOKENS.any { addr.contains(it) }) return KIND_PODCAST
        if (feedTitle?.lowercase(Locale.US)?.contains("podcast") == true) return KIND_PODCAST
        return KIND_RSS
    }

    /**
     * Client-side preview matching apps/team/media_sources.py classify_and_normalize_source.
     * Returns null when the input is blank, uses a non-http(s) scheme, or targets a private/local address.
     */
    fun classifyAndNormalizePreview(rawUrl: String?): SourcePreview? {
        val text = rawUrl?.trim().orEmpty()
        if (text.isEmpty() || text.contains(Regex("\\s"))) return null

        REDDIT_SHORT_RE.matchEntire(text)?.let { match ->
            val sub = match.groupValues[1]
            return SourcePreview(
                normalizedUrl = "https://www.reddit.com/r/$sub/.rss",
                sourceKind = KIND_REDDIT,
                defaultTitle = "r/$sub",
            )
        }

        if (ANY_SCHEME_RE.containsMatchIn(text) && !SCHEME_RE.containsMatchIn(text)) {
            return null
        }
        val candidate = if (SCHEME_RE.containsMatchIn(text)) text else "https://$text"

        REDDIT_URL_RE.matchEntire(candidate)?.let { match ->
            val sub = match.groupValues[1]
            return SourcePreview(
                normalizedUrl = "https://www.reddit.com/r/$sub/.rss",
                sourceKind = KIND_REDDIT,
                defaultTitle = "r/$sub",
            )
        }
        YOUTUBE_CHANNEL_RE.find(candidate)?.let { match ->
            val cid = match.groupValues[1]
            return SourcePreview(
                normalizedUrl = "https://www.youtube.com/feeds/videos.xml?channel_id=$cid",
                sourceKind = KIND_YOUTUBE,
                defaultTitle = "YouTube ($cid)",
            )
        }
        YOUTUBE_PLAYLIST_RE.find(candidate)?.let { match ->
            val pid = match.groupValues[1]
            return SourcePreview(
                normalizedUrl = "https://www.youtube.com/feeds/videos.xml?playlist_id=$pid",
                sourceKind = KIND_YOUTUBE,
                defaultTitle = "YouTube Playlist",
            )
        }
        YOUTUBE_HANDLE_RE.find(candidate)?.let { match ->
            val handle = match.groupValues[1]
            return SourcePreview(
                normalizedUrl = "https://www.youtube.com/@$handle",
                sourceKind = KIND_YOUTUBE,
                defaultTitle = "@$handle",
            )
        }
        APPLE_PODCAST_RE.find(candidate)?.let { match ->
            val pid = match.groupValues[1]
            return SourcePreview(
                normalizedUrl = candidate,
                sourceKind = KIND_PODCAST,
                defaultTitle = "Podcast #$pid",
            )
        }

        val uri = parseHttpUri(candidate) ?: return null
        val host = uri.host?.lowercase(Locale.US) ?: return null
        if (isUnsafeLocalHost(host) || !host.contains('.')) return null
        val kind = detectSourceKind(candidate)
        return SourcePreview(
            normalizedUrl = candidate,
            sourceKind = kind,
            defaultTitle = host.removePrefix("www."),
        )
    }

    fun validateSourceUrl(rawUrl: String?): ValidationResult {
        val text = rawUrl?.trim().orEmpty()
        if (text.isEmpty()) return ValidationResult.fail(ValidationError.URL_REQUIRED)
        if (text.length > MAX_URL_LENGTH || text.contains(Regex("\\s"))) {
            return ValidationResult.fail(ValidationError.INVALID_URL)
        }
        if (REDDIT_SHORT_RE.matches(text)) return ValidationResult.VALID
        if (ANY_SCHEME_RE.containsMatchIn(text) && !SCHEME_RE.containsMatchIn(text)) {
            return ValidationResult.fail(ValidationError.INVALID_URL)
        }
        val candidate = if (SCHEME_RE.containsMatchIn(text)) text else "https://$text"
        val uri = parseHttpUri(candidate) ?: return ValidationResult.fail(ValidationError.INVALID_URL)
        val host = uri.host?.lowercase(Locale.US) ?: return ValidationResult.fail(ValidationError.INVALID_URL)
        if (isUnsafeLocalHost(host)) return ValidationResult.fail(ValidationError.UNSAFE_URL)
        if (!host.contains('.')) return ValidationResult.fail(ValidationError.INVALID_URL)
        return ValidationResult.VALID
    }

    fun isPublicHttpUrl(rawUrl: String?): Boolean {
        val text = rawUrl?.trim().orEmpty()
        if (text.isEmpty() || text.length > MAX_URL_LENGTH) return false
        if (ANY_SCHEME_RE.containsMatchIn(text) && !SCHEME_RE.containsMatchIn(text)) return false
        val candidate = if (SCHEME_RE.containsMatchIn(text)) text else "https://$text"
        val uri = parseHttpUri(candidate) ?: return false
        val host = uri.host?.lowercase(Locale.US) ?: return false
        return !isUnsafeLocalHost(host) && host.contains('.')
    }

    fun isUnsafeLocalHost(rawHost: String): Boolean {
        val host = rawHost.trim().trim('[', ']').lowercase(Locale.US)
        if (host.isEmpty()) return true
        if (
            host == "localhost" ||
            host.endsWith(".localhost") ||
            host.endsWith(".local") ||
            host.endsWith(".internal") ||
            host == "::1" ||
            host == "0:0:0:0:0:0:0:1" ||
            host.startsWith("fe80:") ||
            host.startsWith("fc") && host.contains(':') ||
            host.startsWith("fd") && host.contains(':')
        ) {
            return true
        }
        val ipv4 = IPV4_RE.matchEntire(host)
        if (ipv4 != null) {
            val a = ipv4.groupValues[1].toIntOrNull() ?: return true
            val b = ipv4.groupValues[2].toIntOrNull() ?: return true
            val c = ipv4.groupValues[3].toIntOrNull() ?: return true
            val d = ipv4.groupValues[4].toIntOrNull() ?: return true
            if (a !in 0..255 || b !in 0..255 || c !in 0..255 || d !in 0..255) return true
            return a == 0 ||
                a == 10 ||
                a == 127 ||
                (a == 169 && b == 254) ||
                (a == 172 && b in 16..31) ||
                (a == 192 && b == 168) ||
                (a == 100 && b in 64..127)
        }
        return false
    }

    private fun parseHttpUri(candidate: String): URI? =
        try {
            val uri = URI(candidate)
            val scheme = uri.scheme?.lowercase(Locale.US)
            if ((scheme == "http" || scheme == "https") && !uri.host.isNullOrBlank()) uri else null
        } catch (_: Exception) {
            null
        }

    // ---- Page Change Watcher Validation ----

    /** Lightweight client-side CSS selector validator matching server checks before POST /team/watchers/save. */
    fun isValidCssSelector(selector: String?): Boolean {
        val trimmed = selector?.trim().orEmpty()
        if (trimmed.isEmpty()) return true
        if (trimmed.length > MAX_CSS_SELECTOR_LENGTH) return false
        if (trimmed.any { it == '{' || it == '}' || it == ';' || it == '<' || it == '\n' || it == '\r' }) {
            return false
        }
        var bracketDepth = 0
        var parenDepth = 0
        var quote: Char? = null
        var escaped = false
        for (ch in trimmed) {
            if (escaped) {
                escaped = false
                continue
            }
            if (quote != null) {
                when (ch) {
                    '\\' -> escaped = true
                    quote -> quote = null
                }
                continue
            }
            when (ch) {
                '\'', '"' -> quote = ch
                '[' -> bracketDepth++
                ']' -> {
                    bracketDepth--
                    if (bracketDepth < 0) return false
                }
                '(' -> parenDepth++
                ')' -> {
                    parenDepth--
                    if (parenDepth < 0) return false
                }
            }
        }
        if (bracketDepth != 0 || parenDepth != 0 || quote != null) return false

        val parts = trimmed.split(',')
        for (part in parts) {
            val p = part.trim()
            if (p.isEmpty()) return false
            val first = p.first()
            val last = p.last()
            if (first == '>' || first == '+' || first == '~' || last == '>' || last == '+' || last == '~') {
                return false
            }
            if (p == "." || p == "#" || p.endsWith(".") || p.endsWith("#") || p.endsWith(":")) {
                return false
            }
        }
        return true
    }

    fun validatePageWatcher(draft: TeamPageWatcherDraft): ValidationResult {
        val name = draft.name.trim().replace(Regex("\\s+"), " ")
        if (name.isEmpty() || name.length > MAX_WATCHER_NAME_LENGTH) {
            return ValidationResult.fail(ValidationError.WATCHER_NAME_REQUIRED)
        }
        val urlCheck = validateSourceUrl(draft.url)
        if (!urlCheck.ok) return urlCheck
        if (!isValidCssSelector(draft.cssSelector)) {
            return ValidationResult.fail(ValidationError.INVALID_CSS_SELECTOR)
        }
        if (draft.checkIntervalMinutes !in WATCHER_INTERVALS) {
            return ValidationResult.fail(ValidationError.INVALID_WATCHER_INTERVAL)
        }
        if (draft.minChangeChars !in 0..MAX_MIN_CHANGE_CHARS) {
            return ValidationResult.fail(ValidationError.INVALID_MIN_CHANGE_CHARS)
        }
        return ValidationResult.VALID
    }

    // ---- Google Alerts Counter & OPML Validation / Export ----

    /** Matches apps/team/imports.py _is_google_alerts_url. */
    fun isGoogleAlertsUrl(url: String?): Boolean {
        val text = url?.trim().orEmpty()
        if (text.isEmpty()) return false
        val uri = parseHttpUri(text) ?: return false
        val host = uri.host?.lowercase(Locale.US) ?: return false
        val path = uri.rawPath.orEmpty()
        return GOOGLE_ALERTS_HOST_RE.matches(host) && path.startsWith("/alerts/feeds/")
    }

    /** Counts valid vs invalid Google Alerts RSS URLs in pasted lines or Google Alerts OPML XML. */
    fun countGoogleAlertsInput(rawInput: String?): GoogleAlertsSummary {
        val text = rawInput?.trim().orEmpty()
        if (text.isEmpty()) return GoogleAlertsSummary(0, 0, isOpml = false)
        val isOpml = text.startsWith("<") && text.lowercase(Locale.US).contains("<opml")
        val seen = linkedSetOf<String>()
        var valid = 0
        var invalid = 0
        if (isOpml) {
            val upper = text.uppercase(Locale.US)
            if (upper.contains("<!DOCTYPE") || upper.contains("<!ENTITY")) {
                return GoogleAlertsSummary(0, 1, isOpml = true)
            }
            for (match in OPML_XML_URL_RE.findAll(text)) {
                val url = match.groupValues[1].trim()
                if (url.isEmpty() || !seen.add(url)) continue
                if (isGoogleAlertsUrl(url)) valid++ else invalid++
            }
            return GoogleAlertsSummary(valid, invalid, isOpml = true)
        }
        for (chunk in text.split(Regex("[\\r\\n,]+"))) {
            val part = chunk.trim()
            if (part.isEmpty()) continue
            val extracted =
                INLINE_URL_RE.find(part)?.value?.trimEnd(')', '.', ';', ',') ?: part
            if (!seen.add(extracted)) continue
            if (isGoogleAlertsUrl(extracted)) valid++ else invalid++
        }
        return GoogleAlertsSummary(valid, invalid, isOpml = false)
    }

    fun validateOpmlInput(rawXml: String?): ValidationResult {
        val text = rawXml?.trim().orEmpty()
        if (text.isEmpty()) return ValidationResult.fail(ValidationError.OPML_REQUIRED)
        val upper = text.uppercase(Locale.US)
        if (upper.contains("<!DOCTYPE") || upper.contains("<!ENTITY")) {
            return ValidationResult.fail(ValidationError.INVALID_OPML)
        }
        if (!upper.contains("<OPML") || !upper.contains("<BODY")) {
            return ValidationResult.fail(ValidationError.INVALID_OPML)
        }
        return ValidationResult.VALID
    }

    fun opmlExportPath(
        teamId: Long,
        folderId: Long? = null,
    ): String =
        if (folderId != null) {
            "/team/opml/export?team_id=$teamId&folder_id=$folderId"
        } else {
            "/team/opml/export?team_id=$teamId"
        }

    fun opmlExportUrl(
        baseUrl: String,
        teamId: Long,
        folderId: Long? = null,
    ): String = baseUrl.trimEnd('/') + opmlExportPath(teamId, folderId)

    /** Matches apps/team/imports.py export_team_opml filename slugging. */
    fun opmlExportFilename(
        teamName: String,
        folderTitle: String? = null,
    ): String {
        val source = folderTitle?.takeIf { it.isNotBlank() } ?: teamName
        val slug =
            source
                .replace(Regex("[^a-zA-Z0-9_-]+"), "-")
                .trim('-')
                .lowercase(Locale.US)
                .ifEmpty { "team" }
        return "$slug-team-feeds.opml"
    }

    // ---- Timestamp & Label Helpers ----

    /** Matches apps/team/media_sources.py format_timestamp. */
    fun formatTimestamp(seconds: Int): String {
        val total = seconds.coerceAtLeast(0)
        val hours = total / 3600
        val mins = (total % 3600) / 60
        val secs = total % 60
        return if (hours > 0) {
            String.format(Locale.US, "%d:%02d:%02d", hours, mins, secs)
        } else {
            String.format(Locale.US, "%02d:%02d", mins, secs)
        }
    }

    fun formatTimestamp(seconds: Double?): String = formatTimestamp((seconds ?: 0.0).toInt())

    @StringRes
    fun sourceKindLabelRes(kind: String?): Int =
        when (kind?.trim()?.lowercase(Locale.US)) {
            KIND_REDDIT -> R.string.team_sources_kind_reddit
            KIND_YOUTUBE -> R.string.team_sources_kind_youtube
            KIND_PODCAST -> R.string.team_sources_kind_podcast
            KIND_NEWSLETTER -> R.string.team_sources_kind_newsletter
            KIND_WEBFEED -> R.string.team_sources_kind_webfeed
            KIND_PAGE_WATCHER -> R.string.team_sources_kind_page_watcher
            MEDIA_VIDEO -> R.string.team_sources_kind_video
            else -> R.string.team_sources_kind_rss
        }

    @StringRes
    fun watcherIntervalLabelRes(minutes: Int): Int =
        when (minutes) {
            INTERVAL_HOURLY -> R.string.team_sources_watchers_interval_hourly
            INTERVAL_DAILY -> R.string.team_sources_watchers_interval_daily
            INTERVAL_WEEKLY -> R.string.team_sources_watchers_interval_weekly
            else -> R.string.team_sources_watchers_interval_6h
        }

    @StringRes
    fun suggestionStatusLabelRes(status: String?): Int =
        when (status?.trim()?.lowercase(Locale.US)) {
            STATUS_APPROVED -> R.string.team_sources_suggestions_status_approved
            STATUS_DISMISSED -> R.string.team_sources_suggestions_status_dismissed
            else -> R.string.team_sources_suggestions_status_pending
        }
}

// ===== Request Builders =====

object TeamSourceRequests {
    private fun base(teamId: Long) = listOf("team_id" to teamId.toString())

    // ---- 1. Team Library & Flat-Team Suggestions ----

    fun getLibrary(
        teamId: Long,
        query: String = "",
        category: String = "",
        status: String = TeamSourceRules.STATUS_ALL,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        query.trim().takeIf { it.isNotEmpty() }?.let { params += "q" to it }
        category.trim().takeIf { it.isNotEmpty() }?.let { params += "category" to it }
        status.trim().takeIf { it.isNotEmpty() }?.let { params += "status" to it }
        return Request("/team/library", params, post = false)
    }

    fun submitToLibrary(
        teamId: Long,
        url: String,
        title: String = "",
        description: String = "",
        category: String = "",
    ): Request {
        val params =
            base(teamId) +
                listOf(
                    "url" to url.trim(),
                    "title" to title.trim().take(TeamSourceRules.MAX_TITLE_LENGTH),
                    "description" to description.trim().take(TeamSourceRules.MAX_DESCRIPTION_LENGTH),
                    "category" to category.trim().take(TeamSourceRules.MAX_CATEGORY_LENGTH),
                )
        return Request("/team/library/submit", params, post = true, retry = true)
    }

    fun removeFromLibrary(
        teamId: Long,
        entryId: Long,
    ) = Request(
        "/team/library/remove",
        base(teamId) + ("entry_id" to entryId.toString()),
        post = true,
    )

    fun addLibrarySiteToFolder(
        teamId: Long,
        folderId: Long?,
        feedId: Long? = null,
        feedAddress: String = "",
        entryId: Long? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        entryId?.let { params += "entry_id" to it.toString() }
        feedId?.let { params += "feed_id" to it.toString() }
        feedAddress.trim().takeIf { it.isNotEmpty() }?.let { params += "feed_address" to it }
        return Request("/team/library/add_to_folder", params, post = true)
    }

    fun listSuggestions(
        teamId: Long,
        status: String = TeamSourceRules.STATUS_ALL,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        status.trim().takeIf { it.isNotEmpty() }?.let { params += "status" to it }
        return Request("/team/suggestions", params, post = false)
    }

    fun createSuggestion(
        teamId: Long,
        url: String,
        folderId: Long? = null,
        title: String = "",
        note: String = "",
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "url" to url.trim()
        folderId?.let { params += "folder_id" to it.toString() }
        params += "title" to title.trim().take(TeamSourceRules.MAX_TITLE_LENGTH)
        params += "note" to note.trim().take(TeamSourceRules.MAX_NOTE_LENGTH)
        return Request("/team/suggestions/create", params, post = true, retry = false)
    }

    fun resolveSuggestion(
        teamId: Long,
        suggestionId: Long,
        decision: String,
        folderId: Long? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "suggestion_id" to suggestionId.toString()
        params += "decision" to decision.trim().lowercase(Locale.US)
        folderId?.let { params += "folder_id" to it.toString() }
        return Request("/team/suggestions/resolve", params, post = true)
    }

    // ---- 2. Team Newsletter Addresses ----

    fun listNewsletters(teamId: Long) = Request("/team/newsletters", base(teamId), post = false)

    fun saveNewsletter(
        teamId: Long,
        folderId: Long? = null,
        defaultFolderId: Long? = null,
        clearDefaultFolder: Boolean = false,
        label: String? = null,
        enabled: Boolean = true,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        if (folderId == null) {
            if (defaultFolderId != null) {
                params += "default_folder_id" to defaultFolderId.toString()
            } else if (clearDefaultFolder) {
                params += "default_folder_id" to ""
            }
        }
        label?.let { params += "label" to it.trim().take(TeamSourceRules.MAX_NEWSLETTER_LABEL_LENGTH) }
        params += "enabled" to if (enabled) "1" else "0"
        return Request("/team/newsletters/save", params, post = true)
    }

    fun rotateNewsletter(
        teamId: Long,
        addressId: Long,
    ) = Request(
        "/team/newsletters/rotate",
        base(teamId) + ("address_id" to addressId.toString()),
        post = true,
        retry = false,
    )

    fun deleteNewsletter(
        teamId: Long,
        addressId: Long,
    ) = Request(
        "/team/newsletters/delete",
        base(teamId) + ("address_id" to addressId.toString()),
        post = true,
    )

    // ---- 3. Page Change Watchers & Shared Web Feeds ----

    fun listWatchers(teamId: Long) = Request("/team/watchers", base(teamId), post = false)

    fun saveWatcher(
        teamId: Long,
        draft: TeamPageWatcherDraft,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        draft.watcherId?.let { params += "watcher_id" to it.toString() }
        params += "name" to draft.name.trim().take(TeamSourceRules.MAX_WATCHER_NAME_LENGTH)
        params += "url" to draft.url.trim()
        params += "css_selector" to draft.cssSelector.trim().take(TeamSourceRules.MAX_CSS_SELECTOR_LENGTH)
        params += "folder_id" to (draft.folderId?.toString() ?: "")
        params += "check_interval_minutes" to draft.checkIntervalMinutes.toString()
        params += "min_change_chars" to draft.minChangeChars.toString()
        params += "enabled" to if (draft.enabled) "1" else "0"
        return Request("/team/watchers/save", params, post = true, retry = draft.watcherId != null)
    }

    fun deleteWatcher(
        teamId: Long,
        watcherId: Long,
    ) = Request(
        "/team/watchers/delete",
        base(teamId) + ("watcher_id" to watcherId.toString()),
        post = true,
    )

    fun checkWatcher(
        teamId: Long,
        watcherId: Long,
    ) = Request(
        "/team/watchers/check",
        base(teamId) + ("watcher_id" to watcherId.toString()),
        post = true,
        retry = false,
    )

    fun listWebFeeds(teamId: Long) = Request("/team/webfeeds", base(teamId), post = false)

    fun shareWebFeed(
        teamId: Long,
        feedId: Long,
        folderId: Long? = null,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "feed_id" to feedId.toString()
        folderId?.let { params += "folder_id" to it.toString() }
        return Request("/team/webfeeds/share", params, post = true)
    }

    // ---- 4. Google Alerts & Team Folder OPML Import ----

    fun importGoogleAlerts(
        teamId: Long,
        folderId: Long?,
        urls: String,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        params += "urls" to urls.trim()
        return Request("/team/imports/google_alerts", params, post = true, retry = false)
    }

    fun importOpml(
        teamId: Long,
        folderId: Long?,
        opmlXml: String,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        params += "opml_xml" to opmlXml.trim()
        return Request("/team/opml/import", params, post = true, retry = false)
    }

    // ---- 5. Starter Folders & Folder-Based Suggestions ----

    fun listStarterFolders(teamId: Long) = Request("/team/starter_folders", base(teamId), post = false)

    fun installStarterFolder(
        teamId: Long,
        packSlug: String,
        parentFolderId: Long? = null,
        folderTitle: String = "",
        feedUrls: List<String> = emptyList(),
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "pack_slug" to packSlug.trim().lowercase(Locale.US)
        parentFolderId?.let { params += "parent_folder_id" to it.toString() }
        folderTitle.trim().take(TeamSourceRules.MAX_STARTER_FOLDER_TITLE_LENGTH).takeIf { it.isNotEmpty() }?.let {
            params += "folder_title" to it
        }
        feedUrls.filter { it.isNotBlank() }.distinct().forEach { url ->
            params += "feed_urls[]" to url.trim()
        }
        return Request("/team/starter_folders/install", params, post = true, retry = false)
    }

    fun getFolderSuggestions(
        teamId: Long,
        folderId: Long,
        limit: Int = 12,
    ) = Request(
        "/team/folders/suggestions",
        base(teamId) + listOf("folder_id" to folderId.toString(), "limit" to limit.coerceIn(1, 25).toString()),
        post = false,
    )

    // ---- 6. Reddit/YouTube/Podcast Sources & Team-Searchable Transcripts ----

    fun addMediaSource(
        teamId: Long,
        folderId: Long?,
        url: String,
        title: String = "",
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        folderId?.let { params += "folder_id" to it.toString() }
        params += "url" to url.trim()
        title.trim().take(TeamSourceRules.MAX_TITLE_LENGTH).takeIf { it.isNotEmpty() }?.let {
            params += "title" to it
        }
        return Request("/team/sources/add_media", params, post = true, retry = false)
    }

    fun transcribeStory(
        teamId: Long,
        storyHash: String,
        feedId: Long? = null,
        storyTitle: String = "",
        storyPermalink: String = "",
        mediaKind: String = "",
        mediaUrl: String = "",
        transcriptText: String = "",
        segmentsJson: String = "",
        durationSeconds: Int = 0,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "story_hash" to storyHash.trim()
        feedId?.let { params += "feed_id" to it.toString() }
        storyTitle.trim().takeIf { it.isNotEmpty() }?.let { params += "story_title" to it }
        storyPermalink.trim().takeIf { it.isNotEmpty() }?.let { params += "story_permalink" to it }
        mediaKind.trim().lowercase(Locale.US).takeIf { it.isNotEmpty() }?.let { params += "media_kind" to it }
        mediaUrl.trim().takeIf { it.isNotEmpty() }?.let { params += "media_url" to it }
        transcriptText.trim().takeIf { it.isNotEmpty() }?.let { params += "transcript_text" to it }
        segmentsJson.trim().takeIf { it.isNotEmpty() }?.let { params += "segments_json" to it }
        if (durationSeconds > 0) params += "duration_seconds" to durationSeconds.toString()
        return Request("/team/transcripts/transcribe", params, post = true, retry = false)
    }

    fun searchTranscripts(
        teamId: Long,
        query: String = "",
        folderId: Long? = null,
        mediaKind: String = "",
        limit: Int = 30,
    ): Request {
        val params = mutableListOf<Pair<String, String>>()
        params += base(teamId)
        params += "q" to query.trim()
        folderId?.let { params += "folder_id" to it.toString() }
        mediaKind.trim().lowercase(Locale.US).takeIf { it.isNotEmpty() }?.let { params += "media_kind" to it }
        params += "limit" to limit.coerceIn(1, 100).toString()
        return Request("/team/transcripts/search", params, post = false)
    }
}

// ===== Internal JSON Helpers =====

internal fun JsonObject.sourceString(key: String): String? =
    get(key)
        ?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }
        ?.asString
        ?.takeIf { it.isNotEmpty() }

internal fun JsonObject.sourceStringAllowEmpty(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString

internal fun JsonObject.sourceLong(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

internal fun JsonObject.sourceInt(key: String): Int? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

internal fun JsonObject.sourceDouble(key: String): Double? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asDouble

internal fun JsonObject.sourceBool(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

internal fun JsonObject.sourceStrings(key: String): List<String> =
    (get(key) as? JsonArray)
        ?.mapNotNull { el: JsonElement -> el.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString }
        .orEmpty()
