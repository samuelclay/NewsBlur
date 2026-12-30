package com.newsblur.team

import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParser

/** TeamState.kt: one teammate on the team, as the feed list's team folders name them (apps/team/folders.py overlay_data). */
data class TeamMember(
    val userId: Long,
    val username: String,
    val photoUrl: String?,
)

/**
 * TeamState.kt: one team folder this person sees, from the feed list's team_folders. path is the folder's titles from
 * the team's top level folder down, the top level folder's own title first, as the feed list shows them. audience is
 * null when the folder goes to everyone on the team, or the user ids it narrows to.
 */
data class TeamFolder(
    val id: Long?,
    val path: List<String>,
    val readMode: String,
    val audience: List<Long>?,
    val assignees: List<Long>,
    val root: Boolean,
    val schedule: TeamSchedule? = null,
    val onDuty: List<Long> = emptyList(),
    val scheduleFallback: Boolean = false,
    val nextChange: Long? = null,
    val nextOnDuty: List<Long> = emptyList(),
    val effectiveAssignees: List<Long> = emptyList(),
) {
    val title: String get() = path.lastOrNull().orEmpty()
    val flatPath: String get() = path.joinToString(TeamState.PATH_SEPARATOR)
}

/**
 * TeamState.kt: what the feed list says about this person's team (apps/reader/views.py _team_folder_keys), kept with
 * the feed list so the app can read offline:
 *  - folders: team_folders, each team folder this person sees by its flat path; the top level one carries the team's
 *    id, name, this person's role, whether they may edit the team's folders, and the members
 *  - sites: team_sites, each team site this person reads with the team, with its most shared mode (shared or receipts)
 *  - siteModes: team_site_modes, every team site this person gets in any mode, personal ones among them, or null from
 *    a server that doesn't send it, when sites answers instead
 *  - siteReaders: team_site_readers, for each shared site everyone whose read state of it is the team's
 *  - siteReceivers: team_site_receivers, for each read receipts site everyone whose reads of it the team records
 *  - mutedBy: the username of the teammate who muted each muted team site (team_muted_by on the feed list's feeds)
 *  - folderFeeds: the sites placed directly in each team folder, from the feed list's folder tree
 * An account on no team has none of these keys, and parse answers null: every caller then leaves the app as it was.
 */
class TeamState(
    val teamId: Long,
    val teamName: String,
    val role: String,
    val canEdit: Boolean,
    val members: List<TeamMember>,
    val rootTitle: String,
    val folders: Map<String, TeamFolder>,
    val sites: Map<String, String>,
    val siteModes: Map<String, String>?,
    val siteReaders: Map<String, List<Long>>,
    val siteReceivers: Map<String, List<Long>>,
    val mutedBy: Map<String, String>,
    val folderFeeds: Map<String, List<String>>,
    val teamSaved: TeamSavedSummary = TeamSavedSummary(),
    val teamPresence: Map<Long, TeamPresenceEntry> = emptyMap(),
    val teamPresenceHidden: Boolean = false,
    val teamAwaySince: Long? = null,
    val teamAwayHours: Int = 8,
    val teamNoticesUnread: Int = 0,
    val teamHandoffs: Map<Long, TeamHandoffNote> = emptyMap(),
    val teamTimeOff: List<TeamTimeOff> = emptyList(),
    private val stored: JsonObject,
) {
    val root: TeamFolder? get() = folders[rootTitle]
    // TeamState.kt: flat-team principle — every active teammate has full collaborative permissions.
    val isManagerOrOwner: Boolean get() = teamId != null || role != null

    fun siteViewers(
        feedId: String?,
        isPrivate: Boolean = false,
    ): List<TeamMember> {
        if (isPrivate || !isTeamSite(feedId) || feedId == null) return members
        val receivers = siteReceivers[feedId]
        if (!receivers.isNullOrEmpty()) {
            val set = receivers.toSet()
            return members.filter { it.userId in set }
        }
        val readers = siteReaders[feedId]
        if (!readers.isNullOrEmpty()) {
            val set = readers.toSet()
            return members.filter { it.userId in set }
        }
        return members
    }

    /** The site's read mode for this person, personal included, or null for a site that isn't the team's. */
    fun siteMode(feedId: String?): String? = feedId?.let { (siteModes ?: sites)[it] }

    /** Whether the site is the team's in any read mode: its training, mutes, settings and saves are the team's. */
    fun isTeamSite(feedId: String?): Boolean = siteMode(feedId) != null

    fun member(userId: Long): TeamMember? = members.firstOrNull { it.userId == userId }

    /** The team folder at this path of titles from the top level down, or null for one of the person's own. */
    fun folderAtPath(path: List<String>): TeamFolder? {
        if (path.isEmpty() || path[0] != rootTitle) return null
        return folders[path.joinToString(PATH_SEPARATOR)]
    }

    /** Every site in a team folder and the folders inside it, each once. */
    fun subtreeFeeds(folder: TeamFolder): List<String> =
        folderFeeds
            .filterKeys { it == folder.flatPath || it.startsWith(folder.flatPath + PATH_SEPARATOR) }
            .values
            .flatten()
            .distinct()

    /** The team folders a site is placed in, top level first then alphabetically by path. */
    fun foldersHolding(feedId: String): List<TeamFolder> =
        folderFeeds
            .filterValues { feedId in it }
            .keys
            .mapNotNull { folders[it] }
            .sortedWith(compareBy<TeamFolder> { it.path.size }.thenBy { it.flatPath.lowercase() })

    /** The team's keys as this class keeps them in the local database (TeamStateStore.kt). */
    fun toStoredJson(): String = stored.toString()

    companion object {
        /** TeamState.kt: apps/reader/folders.py joins a folder's titles with this to name its flat path. */
        const val PATH_SEPARATOR = " - "
        const val MODE_SHARED = "shared"
        const val MODE_RECEIPTS = "receipts"
        const val MODE_PERSONAL = "personal"

        private const val KEY_FOLDERS = "team_folders"
        private const val KEY_SITES = "team_sites"
        private const val KEY_SITE_MODES = "team_site_modes"
        private const val KEY_SITE_READERS = "team_site_readers"
        private const val KEY_SITE_RECEIVERS = "team_site_receivers"
        private const val KEY_MUTED_BY = "team_muted_by"
        private const val KEY_FOLDER_FEEDS = "team_folder_feeds"
        private const val KEY_TEAM_SAVED = "team_saved"
        private const val KEY_TEAM_PRESENCE = "team_presence"
        private const val KEY_TEAM_PRESENCE_HIDDEN = "team_presence_hidden"
        private const val KEY_TEAM_AWAY_SINCE = "team_away_since"
        private const val KEY_TEAM_AWAY_HOURS = "team_away_hours"
        private const val KEY_TEAM_NOTICES_UNREAD = "team_notices_unread"
        private const val KEY_TEAM_HANDOFFS = "team_handoffs"
        private const val KEY_TEAM_TIME_OFF = "team_time_off"

        /**
         * The team in a feed list answer (/reader/feeds), or null for an account on no team, an inactive team, or an
         * answer from a server without team folders. A key the answer leaves out reads as empty, and a value of an
         * unexpected type is skipped, so an older or newer server never stops the feed list from loading.
         */
        @JvmStatic
        fun fromFeedList(answer: JsonObject): TeamState? {
            val teamFolders = answer.objectOrNull(KEY_FOLDERS) ?: return null
            val rootTitle = rootTitle(teamFolders) ?: return null
            val stored = JsonObject()
            stored.add(KEY_FOLDERS, teamFolders)
            for (key in listOf(KEY_SITES, KEY_SITE_MODES, KEY_SITE_READERS, KEY_SITE_RECEIVERS, KEY_TEAM_SAVED, KEY_TEAM_PRESENCE, KEY_TEAM_HANDOFFS)) {
                answer.objectOrNull(key)?.let { stored.add(key, it) }
            }
            for (key in listOf(KEY_TEAM_PRESENCE_HIDDEN, KEY_TEAM_AWAY_SINCE, KEY_TEAM_AWAY_HOURS, KEY_TEAM_NOTICES_UNREAD, KEY_TEAM_TIME_OFF)) {
                answer.get(key)?.takeIf { !it.isJsonNull }?.let { stored.add(key, it) }
            }
            val mutedBy = JsonObject()
            answer.objectOrNull("feeds")?.entrySet()?.forEach { (feedId, feed) ->
                val username = (feed as? JsonObject)?.objectOrNull("team_muted_by")?.stringOrNull("username")
                if (username != null) mutedBy.addProperty(feedId, username)
            }
            stored.add(KEY_MUTED_BY, mutedBy)
            val folderFeeds = JsonObject()
            (answer.get("folders") as? JsonArray)?.let { collectFolderFeeds(it, emptyList(), rootTitle, folderFeeds) }
            stored.add(KEY_FOLDER_FEEDS, folderFeeds)
            return fromStored(stored)
        }

        /** A TeamState kept by toStoredJson, or null when there is none or it can't be read. */
        @JvmStatic
        fun fromStoredJson(json: String?): TeamState? {
            if (json.isNullOrBlank()) return null
            return try {
                (JsonParser.parseString(json) as? JsonObject)?.let(::fromStored)
            } catch (e: com.google.gson.JsonParseException) {
                null
            }
        }

        private fun fromStored(stored: JsonObject): TeamState? {
            val teamFolders = stored.objectOrNull(KEY_FOLDERS) ?: return null
            val rootTitle = rootTitle(teamFolders) ?: return null
            val rootEntry = teamFolders.getAsJsonObject(rootTitle)
            val folders = LinkedHashMap<String, TeamFolder>()
            teamFolders.entrySet().forEach { (flatPath, element) ->
                val entry = element as? JsonObject ?: return@forEach
                val path = entry.stringList("path").ifEmpty { flatPath.split(PATH_SEPARATOR) }
                val audience = entry.get("audience")
                folders[flatPath] =
                    TeamFolder(
                        id = entry.longOrNull("id"),
                        path = path,
                        readMode = entry.stringOrNull("read_mode") ?: MODE_SHARED,
                        audience = if (audience is JsonArray) audience.longs() else null,
                        assignees = entry.longList("assignees"),
                        root = entry.booleanOrFalse("root"),
                        schedule = TeamSchedule.fromJson(entry.objectOrNull("schedule")),
                        onDuty = entry.longList("on_duty"),
                        scheduleFallback = entry.booleanOrFalse("schedule_fallback"),
                        nextChange = entry.longOrNull("next_change"),
                        nextOnDuty = entry.longList("next_on_duty"),
                        effectiveAssignees = entry.longList("effective_assignees"),
                    )
            }
            val members =
                (rootEntry.get("members") as? JsonArray)
                    ?.mapNotNull { element ->
                        val member = element as? JsonObject ?: return@mapNotNull null
                        val userId = member.longOrNull("user_id") ?: return@mapNotNull null
                        TeamMember(userId, member.stringOrNull("username").orEmpty(), member.stringOrNull("photo_url"))
                    }.orEmpty()
            return TeamState(
                teamId = rootEntry.longOrNull("team_id") ?: 0L,
                teamName = rootEntry.stringOrNull("team_name") ?: rootTitle,
                role = rootEntry.stringOrNull("role").orEmpty(),
                canEdit = rootEntry.booleanOrFalse("can_edit"),
                members = members,
                rootTitle = rootTitle,
                folders = folders,
                sites = stored.stringMap(KEY_SITES),
                siteModes = if (stored.objectOrNull(KEY_SITE_MODES) != null) stored.stringMap(KEY_SITE_MODES) else null,
                siteReaders = stored.longListMap(KEY_SITE_READERS),
                siteReceivers = stored.longListMap(KEY_SITE_RECEIVERS),
                mutedBy = stored.stringMap(KEY_MUTED_BY),
                folderFeeds =
                    stored
                        .objectOrNull(KEY_FOLDER_FEEDS)
                        ?.entrySet()
                        ?.associate { (path, feeds) -> path to ((feeds as? JsonArray)?.mapNotNull { it.asStringOrNull() }.orEmpty()) }
                        .orEmpty(),
                teamSaved = TeamSavedSummary.fromJson(stored.objectOrNull(KEY_TEAM_SAVED)) ?: TeamSavedSummary(),
                teamPresence = presenceMap(stored.objectOrNull(KEY_TEAM_PRESENCE)),
                teamPresenceHidden = stored.booleanOrFalse(KEY_TEAM_PRESENCE_HIDDEN),
                teamAwaySince = stored.longOrNull(KEY_TEAM_AWAY_SINCE),
                teamAwayHours = stored.longOrNull(KEY_TEAM_AWAY_HOURS)?.toInt()?.takeIf { it > 0 } ?: 8,
                teamNoticesUnread = stored.longOrNull(KEY_TEAM_NOTICES_UNREAD)?.toInt()?.coerceAtLeast(0) ?: 0,
                teamHandoffs = handoffsMap(stored.objectOrNull(KEY_TEAM_HANDOFFS)),
                teamTimeOff = TeamTimeOff.listFromJson(stored.get(KEY_TEAM_TIME_OFF) as? JsonArray),
                stored = stored,
            )
        }

        private fun handoffsMap(obj: JsonObject?): Map<Long, TeamHandoffNote> {
            if (obj == null) return emptyMap()
            val result = LinkedHashMap<Long, TeamHandoffNote>()
            obj.entrySet().forEach { (key, el) ->
                val folderId = key.toLongOrNull() ?: return@forEach
                val note = TeamHandoffNote.fromJson(el as? JsonObject) ?: return@forEach
                result[folderId] = note
            }
            return result
        }

        private fun presenceMap(obj: JsonObject?): Map<Long, TeamPresenceEntry> {
            if (obj == null) return emptyMap()
            val result = LinkedHashMap<Long, TeamPresenceEntry>()
            obj.entrySet().forEach { (key, el) ->
                val uid = key.toLongOrNull() ?: return@forEach
                val item = el as? JsonObject ?: return@forEach
                val place = item.stringOrNull("place") ?: return@forEach
                val since = item.longOrNull("since") ?: return@forEach
                result[uid] = TeamPresenceEntry(place, since)
            }
            return result
        }

        private fun rootTitle(teamFolders: JsonObject): String? =
            teamFolders.entrySet().firstOrNull { (_, entry) -> (entry as? JsonObject)?.booleanOrFalse("root") == true }?.key

        // TeamState.kt: the feed list's folder tree is a list of site ids and {title: [...]} folders. Only the team's
        // top level folder and what is inside it are kept, by flat path.
        private fun collectFolderFeeds(
            items: JsonArray,
            path: List<String>,
            rootTitle: String,
            into: JsonObject,
        ) {
            val feeds = JsonArray()
            for (item in items) {
                if (item is JsonObject) {
                    item.entrySet().forEach { (title, children) ->
                        val childPath = path + title
                        if (childPath[0] == rootTitle && children is JsonArray) {
                            collectFolderFeeds(children, childPath, rootTitle, into)
                        }
                    }
                } else if (path.isNotEmpty()) {
                    item.asStringOrNull()?.let(feeds::add)
                }
            }
            if (path.isNotEmpty()) into.add(path.joinToString(PATH_SEPARATOR), feeds)
        }

        private fun JsonObject.objectOrNull(key: String): JsonObject? = get(key) as? JsonObject

        private fun JsonObject.stringOrNull(key: String): String? = get(key)?.asStringOrNull()

        private fun JsonObject.longOrNull(key: String): Long? =
            get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

        private fun JsonObject.booleanOrFalse(key: String): Boolean =
            get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: false

        private fun JsonObject.stringList(key: String): List<String> =
            (get(key) as? JsonArray)?.mapNotNull { it.asStringOrNull() }.orEmpty()

        private fun JsonObject.longList(key: String): List<Long> = (get(key) as? JsonArray)?.longs().orEmpty()

        private fun JsonObject.stringMap(key: String): Map<String, String> =
            objectOrNull(key)
                ?.entrySet()
                ?.mapNotNull { (k, v) -> v.asStringOrNull()?.let { k to it } }
                ?.toMap()
                .orEmpty()

        private fun JsonObject.longListMap(key: String): Map<String, List<Long>> =
            objectOrNull(key)?.entrySet()?.associate { (k, v) -> k to ((v as? JsonArray)?.longs().orEmpty()) }.orEmpty()

        private fun JsonArray.longs(): List<Long> =
            mapNotNull { element -> element.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong }

        private fun JsonElement.asStringOrNull(): String? =
            if (isJsonPrimitive && (asJsonPrimitive.isString || asJsonPrimitive.isNumber)) asString else null
    }
}
