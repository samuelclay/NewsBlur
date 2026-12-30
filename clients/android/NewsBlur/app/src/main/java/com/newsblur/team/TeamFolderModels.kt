package com.newsblur.team

import com.google.gson.Gson
import com.google.gson.JsonArray
import com.google.gson.JsonElement
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.newsblur.domain.CustomIcon

/**
 * TeamFolderModels.kt: the team's folders as GET /team/folders and every folder change answer them
 * (apps/team/folders.py team_folder_listing), and Coverage as GET /team/coverage and coverage/stale_days answer it
 * (apps/team/coverage.py team_coverage). The Folders and Coverage tabs of the team dialog (TeamFoldersPane.kt) draw
 * only from these. Every key may be missing, from an older server or a newer one that changed it: a missing key reads
 * as empty and a value of an unexpected type is skipped, so nothing here ever stops the dialog from drawing.
 *
 * Who gets a folder is null for everyone on the team, or the user ids it goes to, as TeamState.kt keeps audiences.
 */
data class TeamListingMember(
    val userId: Long,
    val username: String,
    val photoUrl: String?,
    // "owner", "manager" or "member".
    val role: String,
)

/** One site of a team folder, by the team's name for it. alsoIn names the other team folders holding it, by id. */
data class TeamListedSite(
    val feedId: Long,
    val title: String,
    val storiesPerMonth: Int,
    val alsoIn: List<Long>,
    val muted: Boolean,
    val mutedBy: String?,
)

/**
 * One team folder. parentId is null for the team's top level folder, whose id is null too while the team has no
 * folders yet. path is its titles under the top level folder, which it leaves out. effectiveAudience is who gets it
 * once the folders above it narrow it (apps/team/folders.py TeamFolderTree.effective_audience).
 */
data class TeamListedFolder(
    val id: Long?,
    val parentId: Long?,
    val title: String,
    val path: List<String>,
    val icon: CustomIcon?,
    val readMode: String,
    val audience: List<Long>?,
    val effectiveAudience: List<Long>?,
    val assignees: List<Long>,
    val sites: List<TeamListedSite>,
    val schedule: TeamSchedule? = null,
    val onDuty: List<Long> = emptyList(),
    val scheduleFallback: Boolean = false,
    val nextChange: Long? = null,
    val nextOnDuty: List<Long> = emptyList(),
    val gapsHours: Double = 0.0,
    val effectiveAssignees: List<Long> = emptyList(),
) {
    val root: Boolean get() = parentId == null

    /** The id a request names it by: none for the top level folder (apps/team/views.py _folder_id). */
    val requestId: Long? get() = if (root) null else id

    // TeamFolderModels.kt: CustomIcon has no equals of its own, so two listings compare their icons by value.
    private val iconKey: List<String?> get() = listOf(icon?.iconType, icon?.iconData, icon?.iconColor, icon?.iconSet)

    override fun equals(other: Any?): Boolean =
        other is TeamListedFolder &&
            id == other.id &&
            parentId == other.parentId &&
            title == other.title &&
            path == other.path &&
            iconKey == other.iconKey &&
            readMode == other.readMode &&
            audience == other.audience &&
            effectiveAudience == other.effectiveAudience &&
            assignees == other.assignees &&
            sites == other.sites &&
            schedule == other.schedule &&
            onDuty == other.onDuty &&
            scheduleFallback == other.scheduleFallback &&
            nextChange == other.nextChange &&
            nextOnDuty == other.nextOnDuty &&
            gapsHours == other.gapsHours &&
            effectiveAssignees == other.effectiveAssignees

    override fun hashCode(): Int =
        listOf(
            id,
            parentId,
            title,
            path,
            iconKey,
            readMode,
            audience,
            effectiveAudience,
            assignees,
            sites,
            schedule,
            onDuty,
            scheduleFallback,
            nextChange,
            nextOnDuty,
            gapsHours,
            effectiveAssignees,
        ).hashCode()
}

/** The team's folders as the viewer sees them, the top level folder first, then each folder before those inside it. */
data class TeamFolderListing(
    val teamId: Long,
    // Whether the viewer may change the folders: the owner and managers, and members while the team lets them.
    val canEdit: Boolean,
    val members: List<TeamListingMember>,
    val folders: List<TeamListedFolder>,
    val timeOff: List<TeamTimeOff> = emptyList(),
) {
    fun member(userId: Long): TeamListingMember? = members.firstOrNull { it.userId == userId }

    companion object {
        /** The listing in a folders answer, or null for one without folders (a refusal, a broken answer). */
        fun from(body: JsonObject?): TeamFolderListing? {
            val folders = body?.get("folders") as? JsonArray ?: return null
            return TeamFolderListing(
                teamId = body.long("team_id") ?: 0L,
                canEdit = body.bool("can_edit"),
                members = (body.get("members") as? JsonArray)?.mapNotNull(::member).orEmpty(),
                folders = folders.mapNotNull(::folder),
                timeOff = TeamTimeOff.listFromJson(body.get("time_off") as? JsonArray),
            )
        }

        /** The folder a create answers with (apps/team/views.py create_folder), or null. */
        fun createdFolderId(body: JsonObject?): Long? = body?.long("folder_id")

        private fun member(element: JsonElement): TeamListingMember? {
            val member = element as? JsonObject ?: return null
            return TeamListingMember(
                userId = member.long("user_id") ?: return null,
                username = member.string("username").orEmpty(),
                photoUrl = member.string("photo_url"),
                role = member.string("role").orEmpty(),
            )
        }

        private fun folder(element: JsonElement): TeamListedFolder? {
            val folder = element as? JsonObject ?: return null
            val icon =
                (folder.get("icon") as? JsonObject)?.let {
                    try {
                        Gson().fromJson(it, CustomIcon::class.java)
                    } catch (_: JsonParseException) {
                        null
                    }
                }
            return TeamListedFolder(
                id = folder.long("id"),
                parentId = folder.long("parent_id"),
                title = folder.string("title").orEmpty(),
                path = folder.strings("path"),
                icon = icon,
                readMode = folder.string("read_mode") ?: TeamState.MODE_SHARED,
                audience = folder.audience("audience"),
                effectiveAudience = folder.audience("effective_audience") ?: folder.audience("audience"),
                assignees = folder.longs("assignees"),
                sites = (folder.get("sites") as? JsonArray)?.mapNotNull(::site).orEmpty(),
                schedule = TeamSchedule.fromJson(folder.get("schedule") as? JsonObject),
                onDuty = folder.longs("on_duty"),
                scheduleFallback = folder.bool("schedule_fallback"),
                nextChange = folder.long("next_change"),
                nextOnDuty = folder.longs("next_on_duty"),
                gapsHours = folder.schedDouble("gaps_hours") ?: 0.0,
                effectiveAssignees = folder.longs("effective_assignees"),
            )
        }

        private fun site(element: JsonElement): TeamListedSite? {
            val site = element as? JsonObject ?: return null
            return TeamListedSite(
                feedId = site.long("feed_id") ?: return null,
                title = site.string("feed_title").orEmpty(),
                storiesPerMonth = site.long("stories_per_month")?.toInt() ?: 0,
                alsoIn = site.longs("also_in"),
                muted = site.bool("muted"),
                mutedBy = (site.get("muted_by") as? JsonObject)?.string("username"),
            )
        }
    }
}

// ===== Coverage =====

/** Unread counts by score: Focus (ps), unscored (nt) and hidden (ng) stories. */
data class CoverageCounts(
    val ps: Int,
    val nt: Int,
    val ng: Int,
)

/** Who last read a folder, when, in Unix seconds, and their username, which the server gives for one who left too. */
data class CoverageLastRead(
    val userId: Long,
    val date: Long,
    val username: String?,
)

/**
 * One assignee's own backlog of a read receipts folder. A count that waits for their next visit (recountPending) is
 * never caught up.
 */
data class CoverageBacklog(
    val userId: Long,
    val unread: CoverageCounts?,
    val recountPending: Boolean,
    val lastRead: Long?,
    val caughtUp: Boolean,
    val stale: Boolean,
)

/**
 * One team folder the viewer sees, with who gets it, who is assigned, and what Coverage shows of its reading: the
 * team's count and last read in a shared folder (showsReading), each assignee's own backlog in a read receipts folder
 * (backlogs), and nothing in a personal one. ownSites is null from a server that doesn't say.
 */
data class CoverageFolder(
    val id: Long?,
    val parentId: Long?,
    val title: String,
    val path: List<String>,
    val readMode: String,
    val audience: List<Long>?,
    val ownSites: Int?,
    val showsReading: Boolean,
    val assignees: List<Long>,
    val unread: CoverageCounts?,
    val lastRead: CoverageLastRead?,
    val unassigned: Boolean,
    val stale: Boolean,
    val backlogs: List<CoverageBacklog>?,
    val staleAssignees: List<Long>,
    val schedule: TeamSchedule? = null,
    val onDuty: List<Long> = emptyList(),
    val scheduleFallback: Boolean = false,
    val gapsHours: Double = 0.0,
    val firstRead: TeamFirstReadSummary? = null,
    val slow: Boolean = false,
)

data class CoveragePerson(
    val userId: Long,
    val username: String,
    val role: String,
    val photoUrl: String?,
    // The folders they are assigned to, by id.
    val assigned: List<Long>,
    // Their latest read of a shared folder the viewer sees, in Unix seconds.
    val lastRead: Long?,
    val onDutyIn: List<Long> = emptyList(),
    val timeOff: TeamTimeOff? = null,
)

/** Coverage for the viewer: asOf is the answer's own time in Unix seconds, which every "how long ago" counts from. */
data class TeamCoverage(
    val teamId: Long,
    val asOf: Long,
    val canEdit: Boolean,
    val staleDays: Int,
    val staleDaysEditors: List<Long>,
    val folders: List<CoverageFolder>,
    val people: List<CoveragePerson>,
    val timeOff: List<TeamTimeOff> = emptyList(),
) {
    companion object {
        /** Coverage in an answer, or null for one without folders (a refusal, a broken answer). */
        fun from(body: JsonObject?): TeamCoverage? {
            val folders = body?.get("folders") as? JsonArray ?: return null
            return TeamCoverage(
                teamId = body.long("team_id") ?: 0L,
                asOf = body.long("as_of") ?: System.currentTimeMillis() / 1000,
                canEdit = body.bool("can_edit"),
                staleDays = body.long("stale_days")?.toInt() ?: 7,
                staleDaysEditors = body.longs("stale_days_editors"),
                folders = folders.mapNotNull(::folder),
                people = (body.get("people") as? JsonArray)?.mapNotNull(::person).orEmpty(),
                timeOff = TeamTimeOff.listFromJson(body.get("time_off") as? JsonArray),
            )
        }

        private fun counts(element: JsonElement?): CoverageCounts? {
            val counts = element as? JsonObject ?: return null
            return CoverageCounts(
                counts.long("ps")?.toInt() ?: 0,
                counts.long("nt")?.toInt() ?: 0,
                counts.long("ng")?.toInt() ?: 0,
            )
        }

        private fun folder(element: JsonElement): CoverageFolder? {
            val folder = element as? JsonObject ?: return null
            val lastRead =
                (folder.get("last_read") as? JsonObject)?.let { read ->
                    val userId = read.long("user_id") ?: return@let null
                    CoverageLastRead(userId, read.long("date") ?: 0L, read.string("username"))
                }
            return CoverageFolder(
                id = folder.long("id"),
                parentId = folder.long("parent_id"),
                title = folder.string("title").orEmpty(),
                path = folder.strings("path"),
                readMode = folder.string("read_mode") ?: TeamState.MODE_SHARED,
                audience = folder.audience("audience"),
                ownSites = folder.long("own_sites")?.toInt(),
                showsReading = folder.bool("shows_reading"),
                assignees = folder.longs("assignees"),
                unread = counts(folder.get("unread")),
                lastRead = lastRead,
                unassigned = folder.bool("unassigned"),
                stale = folder.bool("stale"),
                backlogs = (folder.get("backlogs") as? JsonArray)?.mapNotNull(::backlog),
                staleAssignees = folder.longs("stale_assignees"),
                schedule = TeamSchedule.fromJson(folder.get("schedule") as? JsonObject),
                onDuty = folder.longs("on_duty"),
                scheduleFallback = folder.bool("schedule_fallback"),
                gapsHours = folder.schedDouble("gaps_hours") ?: 0.0,
                firstRead = TeamFirstReadSummary.fromJson(folder.get("first_read") as? JsonObject),
                slow = folder.bool("slow"),
            )
        }

        private fun backlog(element: JsonElement): CoverageBacklog? {
            val entry = element as? JsonObject ?: return null
            return CoverageBacklog(
                userId = entry.long("user_id") ?: return null,
                unread = counts(entry.get("unread")),
                recountPending = entry.bool("recount_pending"),
                lastRead = entry.long("last_read"),
                caughtUp = entry.bool("caught_up"),
                stale = entry.bool("stale"),
            )
        }

        private fun person(element: JsonElement): CoveragePerson? {
            val person = element as? JsonObject ?: return null
            return CoveragePerson(
                userId = person.long("user_id") ?: return null,
                username = person.string("username").orEmpty(),
                role = person.string("role").orEmpty(),
                photoUrl = person.string("photo_url"),
                assigned = person.longs("assigned"),
                lastRead = person.long("last_read"),
                onDutyIn = person.longs("on_duty_in"),
                timeOff = TeamTimeOff.fromJson(person.get("time_off") as? JsonObject),
            )
        }
    }
}

// TeamFolderModels.kt: the tolerant readers both payloads use.

private fun JsonObject.string(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && (it.asJsonPrimitive.isString || it.asJsonPrimitive.isNumber) }?.asString

private fun JsonObject.long(key: String): Long? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

private fun JsonObject.bool(key: String): Boolean =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: false

private fun JsonObject.strings(key: String): List<String> =
    (get(key) as? JsonArray)?.mapNotNull { it.takeIf { e -> e.isJsonPrimitive }?.asString }.orEmpty()

private fun JsonObject.longs(key: String): List<Long> =
    (get(key) as? JsonArray)?.mapNotNull { it.takeIf { e -> e.isJsonPrimitive && e.asJsonPrimitive.isNumber }?.asLong }.orEmpty()

// TeamFolderModels.kt: "everyone" (or anything that isn't a list) is everyone, a list the teammates it goes to.
private fun JsonObject.audience(key: String): List<Long>? = (get(key) as? JsonArray)?.let { longs(key) }
