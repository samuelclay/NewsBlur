package com.newsblur.team

import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R

/**
 * TeamActivityText.kt: one entry of the team's Activity log as a sentence in the reader's language, the web's
 * reader_team.js activity_message for every action the server logs (apps/team, TeamActivity.log and
 * Team._end_transfer). A sentence is a string or plural resource and its arguments in order (%1$s, %2$s...), the
 * names set in bold where TeamText.kt draws it. Changes staff make are NewsBlur staff's, whoever on staff made them. A
 * member's log counts only the sites they see (apps/team/reads.py as_seen_by_member).
 */
object TeamActivityText {
    sealed interface Arg {
        /** A name or other value as the server sent it. */
        data class Text(
            val value: String,
            val bold: Boolean = true,
        ) : Arg

        /** Words of the app's own, such as "a site" where the server sent no title. */
        data class Res(
            @StringRes val id: Int,
            val bold: Boolean = true,
        ) : Arg

        /** A count with its noun, such as "3 stories", inside a longer sentence. */
        data class Plural(
            @PluralsRes val id: Int,
            val quantity: Int,
        ) : Arg

        /** A number alone, written the way the reader's language writes numbers, such as the 3 in "the 3 teammates". */
        data class Number(
            val value: Int,
            val bold: Boolean = false,
        ) : Arg

        /** Usernames joined the way the reader's language joins a list, such as "maya, devon and priya". */
        data class Names(
            val names: List<String>,
            val bold: Boolean = true,
        ) : Arg

        /**
         * Counts with their words, joined the way the reader's language lists units, such as "3 sites moved, 1 folder
         * added" (the web's Intl.ListFormat of type unit, common/team_reorganize.js list_changes).
         */
        data class Units(
            val counts: List<Plural>,
        ) : Arg
    }

    /**
     * A string resource, or a plural resource with its quantity, and its arguments in order. following are whole
     * sentences said after it, each with its own resource and arguments, so a translator never sees a sentence glued
     * from parts.
     */
    data class Sentence(
        @StringRes val text: Int = 0,
        @PluralsRes val plural: Int = 0,
        val quantity: Int = 0,
        val args: List<Arg> = emptyList(),
        val following: List<Sentence> = emptyList(),
    )

    // TeamActivityText.kt: the team's AI reorganization of its folders and its undo (apps/team/reorganize.py ACTION and
    // UNDO_ACTION), which the server lists to the owner and managers only.
    const val REORGANIZED = "folders_reorganized"
    const val REORGANIZATION_UNDONE = "folders_reorganization_undone"

    // TeamActivityText.kt: an apply's counts, in the order the web lists them (common/team_reorganize.js CHANGE_COUNTS),
    // each with its words.
    private val REORGANIZE_CHANGES =
        listOf(
            "moved" to R.plurals.team_activity_reorganize_moved,
            "copied" to R.plurals.team_activity_reorganize_copied,
            "folders_created" to R.plurals.team_activity_reorganize_folders_created,
            "folders_changed" to R.plurals.team_activity_reorganize_folders_changed,
            "folders_merged" to R.plurals.team_activity_reorganize_folders_merged,
            "folders_removed" to R.plurals.team_activity_reorganize_folders_removed,
            "muted" to R.plurals.team_activity_reorganize_muted,
            "unsubscribed" to R.plurals.team_activity_reorganize_unsubscribed,
            "added" to R.plurals.team_activity_reorganize_added,
            "icons" to R.plurals.team_activity_reorganize_icons,
        )

    // TeamActivityText.kt: why an undo of the team's reorganization left something as it was (left_items in
    // apps/team/reorganize.py, common/team_reorganize.js UNDO_LEFT_REASONS), each with its sentence.
    private val REORGANIZE_LEFT_REASONS =
        listOf(
            "not_covered" to R.plurals.team_activity_reorganize_left_not_covered,
            "left_team" to R.plurals.team_activity_reorganize_left_left_team,
            "folder_gone" to R.plurals.team_activity_reorganize_left_folder_gone,
            "site_limit" to R.plurals.team_activity_reorganize_left_site_limit,
            "kept_for_teammates" to R.plurals.team_activity_reorganize_left_kept_for_teammates,
            "would_cycle" to R.plurals.team_activity_reorganize_left_would_cycle,
        )

    /** The team's reorganization an entry's Undo would undo (details.reorganization_id), or null for any other entry. */
    fun reorganizationId(entry: TeamActivityEntry): Long? =
        if (entry.action == REORGANIZED) entry.details?.long("reorganization_id")?.takeIf { it > 0 } else null

    /**
     * Whether an entry offers Undo of the team's reorganization (reader_team.js reorganize_undo_offered): only while the
     * server says it can be undone, which it says of one entry at most, and only to the owner and managers, whatever an
     * entry says, since a member may never undo it.
     */
    fun offersReorganizeUndo(
        entry: TeamActivityEntry,
        team: TeamPayload,
    ): Boolean = reorganizationId(entry) != null && entry.undoable == true && TeamDialogRules.sections(team).fullActivity

    /**
     * Whether entries hold the undo of that reorganization (a folders_reorganization_undone entry whose
     * details.reorganization_id is it), which tells an Undo whose answer was lost that it went through.
     */
    fun showsReorganizationUndone(
        entries: List<TeamActivityEntry>,
        reorganizationId: Long,
    ): Boolean = entries.any { it.action == REORGANIZATION_UNDONE && it.details?.long("reorganization_id") == reorganizationId }

    /** The last moment that entry can be undone, from undo_until, an Activity date read as UTC; null when it has none. */
    fun reorganizeUndoUntil(entry: TeamActivityEntry): Long? = TeamDialogRules.parseDate(entry.undoUntil)

    /** What Undo of the team's reorganization asks first, in the web's two sentences (team_reorganize.js undo_question). */
    fun reorganizeUndoQuestion(team: TeamPayload): Sentence =
        Sentence(
            text = R.string.team_activity_reorganize_undo_question,
            args = listOf(Arg.Text(team.name, bold = false)),
            following = listOf(Sentence(text = R.string.team_activity_reorganize_undo_question_text)),
        )

    /**
     * What an undo of the team's reorganization answered, a line for each count that isn't 0 (team_reorganize.js
     * undo_lines): how much went back, how much of that went back over a teammate's later change, what was left for each
     * reason, and what was left for a reason the app doesn't know; then each folder that came back under a numbered
     * title, its title in bold.
     */
    fun reorganizeUndoLines(outcome: TeamReorganizeOutcome): List<Sentence> {
        val lines = mutableListOf<Sentence>()

        fun count(
            @PluralsRes id: Int,
            count: Int,
        ) {
            if (count > 0) lines += Sentence(plural = id, quantity = count, args = listOf(Arg.Number(count)))
        }
        count(R.plurals.team_activity_reorganize_put_back, outcome.putBack)
        count(R.plurals.team_activity_reorganize_put_back_replaced, outcome.replaced)
        var known = 0
        for ((reason, id) in REORGANIZE_LEFT_REASONS) {
            val left = outcome.leftFor[reason] ?: 0
            known += left
            count(id, left)
        }
        count(R.plurals.team_activity_reorganize_left_other, outcome.left - known)
        for (title in outcome.renamed) lines += Sentence(text = R.string.team_activity_reorganize_renamed, args = listOf(Arg.Text(title)))
        return lines
    }

    // TeamActivityText.kt: the bulk reads that can be undone from Activity (apps/team/reads.py UNDOABLE_ACTIONS).
    val UNDOABLE_ACTIONS = setOf("sites_marked_read", "sites_marked_unread", "stories_marked_read")

    /** Whether an entry offers Undo: a bulk read whose undo record lasts (team_read_status.js activity_offers_undo). */
    fun offersUndo(entry: TeamActivityEntry): Boolean = undoId(entry) != null && entry.undoable == true

    /** The undo record of a bulk read entry, or null for any other entry. */
    fun undoId(entry: TeamActivityEntry): Long? =
        if (entry.action in UNDOABLE_ACTIONS) entry.details?.long("undo_id")?.takeIf { it > 0 } else null

    /** What Activity asks before it undoes a bulk read (reader_team.js activity_undo_question). */
    @StringRes
    fun undoQuestion(entry: TeamActivityEntry): Int =
        if (entry.action ==
            "sites_marked_unread"
        ) {
            R.string.team_activity_undo_question_unread
        } else {
            R.string.team_activity_undo_question_read
        }

    fun sentence(
        entry: TeamActivityEntry,
        members: List<TeamPayloadMember>,
        viewerRole: String,
    ): Sentence {
        val details = entry.details ?: JsonObject()
        val actor: Arg = entry.actor?.takeIf { it.isNotBlank() }?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_someone)
        val path = details.strings("folder_path")
        val parentPath = path.dropLast(1)
        val folder = folderArg(path)
        val site: Arg = details.string("feed_title")?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_site)
        val named = named(details, members)
        val teammate: Arg = named?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_a_teammate)
        val plan = Arg.Res(TeamDialogRules.planName(details.string("plan")))

        fun text(
            @StringRes id: Int,
            vararg args: Arg,
        ) = Sentence(text = id, args = args.toList())

        fun plural(
            @PluralsRes id: Int,
            quantity: Int,
            vararg args: Arg,
        ) = Sentence(plural = id, quantity = quantity, args = args.toList())

        return when (entry.action) {
            "folder_created" ->
                if (parentPath.isNotEmpty()) {
                    text(R.string.team_activity_folder_created_inside, actor, folder, folderArg(parentPath))
                } else {
                    text(R.string.team_activity_folder_created, actor, folder)
                }
            "folder_renamed" -> text(R.string.team_activity_folder_renamed, actor, folderArg(details.strings("old_path")), folder)
            "folder_moved" ->
                if (parentPath.isNotEmpty()) {
                    text(R.string.team_activity_folder_moved_into, actor, folder, folderArg(parentPath))
                } else {
                    text(R.string.team_activity_folder_moved_top, actor, folder)
                }
            "folder_deleted" -> text(R.string.team_activity_folder_deleted, actor, folder)
            "folder_audience_changed" ->
                if (details.string("audience") == "chosen") {
                    text(
                        R.string.team_activity_folder_shared_with,
                        actor,
                        folder,
                        Arg.Text(details.strings("usernames").joinToString(", ")),
                    )
                } else {
                    text(R.string.team_activity_folder_shared_everyone, actor, folder)
                }
            "folder_assignees_changed" -> {
                val usernames = details.strings("usernames")
                if (usernames.isNotEmpty()) {
                    text(R.string.team_activity_folder_assigned, actor, folder, Arg.Text(usernames.joinToString(", ")))
                } else {
                    text(R.string.team_activity_folder_unassigned, actor, folder)
                }
            }
            "folder_icon_changed" ->
                if (details.string("icon_type") == "none") {
                    text(R.string.team_activity_folder_icon_removed, actor, folder)
                } else {
                    text(R.string.team_activity_folder_icon_changed, actor, folder)
                }
            "folder_read_mode_changed" ->
                when (details.string("read_mode")) {
                    "receipts" -> text(R.string.team_activity_folder_mode_receipts, actor, folder)
                    "personal" -> text(R.string.team_activity_folder_mode_personal, actor, folder)
                    else -> text(R.string.team_activity_folder_mode_shared, actor, folder)
                }
            "site_added" -> text(R.string.team_activity_site_added, actor, site, folder)
            "site_removed" -> text(R.string.team_activity_site_removed, actor, site, folder)
            "site_moved" -> text(R.string.team_activity_site_moved, actor, site, folderArg(details.strings("from_path")), folder)
            "site_muted" -> {
                val days = details.int("days")
                if (days != null && days > 0) {
                    plural(R.plurals.team_activity_site_muted_days, days, actor, site, Arg.Text(days.toString(), bold = false))
                } else {
                    text(R.string.team_activity_site_muted, actor, site)
                }
            }
            "site_unmuted" -> text(R.string.team_activity_site_unmuted, actor, site)
            "site_renamed" ->
                details.string("title")?.let { text(R.string.team_activity_site_renamed_to, actor, site, Arg.Text(it)) }
                    ?: text(R.string.team_activity_site_renamed, actor, site)
            "moved_to_team" ->
                when {
                    details.string("kind") == "site" -> text(R.string.team_activity_moved_site_to_team, actor, site, folder)
                    details.bool("joined") -> text(R.string.team_activity_moved_folder_into, actor, folder)
                    else -> text(R.string.team_activity_moved_folder_to_team, actor, folder)
                }
            "team_created" -> text(R.string.team_activity_team_created, actor, Arg.Text(details.string("name").orEmpty()), plan)
            "team_renamed" ->
                text(
                    R.string.team_activity_team_renamed,
                    actor,
                    Arg.Text(details.string("old_name").orEmpty()),
                    Arg.Text(details.string("name").orEmpty()),
                )
            "invite_sent" ->
                text(
                    if (details.string("role") ==
                        TeamDialogRules.ROLE_MANAGER
                    ) {
                        R.string.team_activity_invited_manager
                    } else {
                        R.string.team_activity_invited_member
                    },
                    actor,
                    Arg.Text(details.string("email").orEmpty()),
                )
            "invite_revoked" -> text(R.string.team_activity_invite_revoked, actor, Arg.Text(details.string("email").orEmpty()))
            "join_link_created" ->
                text(
                    if (details.bool("replaced")) R.string.team_activity_join_link_replaced else R.string.team_activity_join_link_created,
                    actor,
                )
            "join_link_revoked" -> text(R.string.team_activity_join_link_revoked, actor)
            "member_joined" ->
                when {
                    details.string("via") == "link" -> text(R.string.team_activity_joined_link, actor)
                    details.string("role") == TeamDialogRules.ROLE_MANAGER -> text(R.string.team_activity_joined_email_manager, actor)
                    else -> text(R.string.team_activity_joined_email, actor)
                }
            "member_left" -> text(R.string.team_activity_member_left, actor)
            "member_removed" -> text(R.string.team_activity_member_removed, actor, teammate)
            "role_changed" ->
                text(
                    if (details.string("role") ==
                        TeamDialogRules.ROLE_MANAGER
                    ) {
                        R.string.team_activity_made_manager
                    } else {
                        R.string.team_activity_made_member
                    },
                    actor,
                    teammate,
                )
            "transfer_requested" -> text(R.string.team_activity_transfer_requested, actor, teammate)
            "transfer_cancelled" ->
                if (named != null) {
                    text(R.string.team_activity_transfer_cancelled_named, actor, Arg.Text(named))
                } else {
                    text(R.string.team_activity_transfer_cancelled, actor)
                }
            "transfer_declined" -> text(R.string.team_activity_transfer_declined, actor)
            "transfer_expired" ->
                if (named !=
                    null
                ) {
                    text(R.string.team_activity_transfer_expired_named, Arg.Text(named))
                } else {
                    text(R.string.team_activity_transfer_expired)
                }
            "ownership_transferred" -> text(R.string.team_activity_ownership_transferred, actor, teammate)
            // TeamActivityText.kt: the team's owner sets its maximum size, and so can staff (apps/team/models.py
            // Team.set_seat_limit). Someone on the team is named; staff, or an owner who has since left, are not
            // (reader_team.js).
            "seat_limit_changed" -> {
                val limit = details.int("seat_limit") ?: 0
                val lowered = limit < (details.int("old_seat_limit") ?: 0)
                val size = Arg.Text(limit.toString(), bold = false)
                val byTeammate = entry.actor != null && members.any { it.userId == entry.actorId }
                when {
                    byTeammate && lowered -> text(R.string.team_activity_size_lowered_by, actor, size)
                    byTeammate -> text(R.string.team_activity_size_raised_by, actor, size)
                    lowered -> text(R.string.team_activity_size_lowered, size)
                    else -> text(R.string.team_activity_size_raised, size)
                }
            }
            "plan_changed" -> text(R.string.team_activity_plan_changed, plan)
            "comp_started" -> text(R.string.team_activity_comp_started, plan)
            "comp_ended" -> text(R.string.team_activity_comp_ended)
            "team_deactivated" -> text(R.string.team_activity_team_deactivated)
            "team_activated" -> text(R.string.team_activity_team_activated)
            "sites_marked_read" ->
                if (details.string("feed_title") != null) {
                    text(R.string.team_activity_marked_site_read, actor, site)
                } else {
                    val sites = details.int("sites") ?: 0
                    plural(R.plurals.team_activity_marked_sites_read, sites, actor, Arg.Text(sites.toString(), bold = false))
                }
            "sites_marked_unread" ->
                if (details.string("feed_title") != null) {
                    text(R.string.team_activity_marked_site_unread, actor, site)
                } else {
                    val sites = details.int("sites") ?: 0
                    plural(R.plurals.team_activity_marked_sites_unread, sites, actor, Arg.Text(sites.toString(), bold = false))
                }
            "stories_marked_read" -> {
                val stories = details.int("stories") ?: 0
                val sites = details.int("sites") ?: 0
                when {
                    details.string("feed_title") != null ->
                        plural(
                            R.plurals.team_activity_marked_stories_in_site,
                            stories,
                            actor,
                            site,
                            Arg.Text(stories.toString(), bold = false),
                        )
                    sites > 0 ->
                        text(
                            R.string.team_activity_marked_stories_in_sites,
                            actor,
                            Arg.Plural(R.plurals.team_activity_story_count, stories),
                            Arg.Plural(R.plurals.team_activity_site_count, sites),
                        )
                    else -> text(R.string.team_activity_marked_chosen_stories, actor)
                }
            }
            "sites_read_undone" -> undone(details, actor, site, viewerRole)
            "coverage_stale_days_changed" -> {
                val days = details.int("days")
                if (days != null && days > 0) {
                    plural(R.plurals.team_activity_coverage_days, days, actor, Arg.Text(days.toString(), bold = false))
                } else {
                    text(R.string.team_activity_coverage_changed, actor)
                }
            }
            "relevance_reset" -> text(R.string.team_activity_relevance_reset, actor)
            "members_edit_folders_changed" ->
                text(
                    if (details.bool("allowed")) R.string.team_activity_members_edit_on else R.string.team_activity_members_edit_off,
                    actor,
                )
            REORGANIZED -> reorganized(entry, details, actor)
            REORGANIZATION_UNDONE -> reorganizationUndone(entry, details, actor)
            else ->
                if (entry.actor.isNullOrBlank()) {
                    text(
                        R.string.team_activity_changed_unnamed,
                    )
                } else {
                    text(R.string.team_activity_changed, actor)
                }
        }
    }

    // TeamActivityText.kt: an undo of a bulk read (apps/team/reads.py sites_read_undone), by the kind it undid.
    private fun undone(
        details: JsonObject,
        actor: Arg,
        site: Arg,
        viewerRole: String,
    ): Sentence {
        val kind = details.string("kind")
        val unread = kind == "unread_days"
        val stories = kind == "read_stories"
        val sites = details.int("sites") ?: 0
        val left = details.int("left") ?: 0
        return when {
            details.string("feed_title") != null ->
                Sentence(
                    text =
                        when {
                            unread -> R.string.team_activity_undid_site_unread
                            stories -> R.string.team_activity_undid_site_stories
                            else -> R.string.team_activity_undid_site_read
                        },
                    args = listOf(actor, site),
                )
            sites > 0 ->
                Sentence(
                    plural =
                        when {
                            unread -> R.plurals.team_activity_undid_sites_unread
                            stories -> R.plurals.team_activity_undid_sites_stories
                            else -> R.plurals.team_activity_undid_sites_read
                        },
                    quantity = sites,
                    args = listOf(actor, Arg.Text(sites.toString(), bold = false)),
                )
            // TeamActivityText.kt: for a member, sites and left count only the sites they see, so an undo that put back
            // only sites they don't see says what it did to theirs: nothing, since each had changed again since.
            viewerRole == TeamDialogRules.ROLE_MEMBER && left > 0 ->
                Sentence(
                    plural = if (unread) R.plurals.team_activity_undid_member_unread else R.plurals.team_activity_undid_member_read,
                    quantity = left,
                    args = listOf(actor, Arg.Text(left.toString(), bold = false)),
                )
            else -> Sentence(text = R.string.team_activity_undid_nothing, args = listOf(actor))
        }
    }

    // TeamActivityText.kt: an apply of the team's reorganization (reader_team.js activity_message): what it changed, from
    // its counts that aren't 0 in the web's order, and whose proposal it was when someone other than the applier made
    // it. made_by is null for an account deleted since, which names nobody.
    private fun reorganized(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        val changes =
            REORGANIZE_CHANGES.mapNotNull { (key, id) ->
                details.int(key)?.takeIf { it > 0 }?.let { Arg.Plural(id, it) }
            }
        val madeBy = details.obj("made_by")
        val maker = madeBy?.string("username")?.takeIf { madeBy.long("user_id") != entry.actorId }
        return when {
            changes.isEmpty() && maker != null ->
                Sentence(text = R.string.team_activity_reorganized_nothing_from, args = listOf(actor, Arg.Text(maker)))
            changes.isEmpty() -> Sentence(text = R.string.team_activity_reorganized_nothing, args = listOf(actor))
            maker != null ->
                Sentence(text = R.string.team_activity_reorganized_from, args = listOf(actor, Arg.Text(maker), Arg.Units(changes)))
            else -> Sentence(text = R.string.team_activity_reorganized, args = listOf(actor, Arg.Units(changes)))
        }
    }

    // TeamActivityText.kt: an undo of the team's reorganization: whose apply it undid, the undoer's own, someone else's,
    // or an account deleted since (applied_by null), then, each a sentence of its own and only when its count isn't 0,
    // how many changes teammates made since it replaced and how many it couldn't put back.
    private fun reorganizationUndone(
        entry: TeamActivityEntry,
        details: JsonObject,
        actor: Arg,
    ): Sentence {
        val appliedBy = details.obj("applied_by")
        val own = appliedBy != null && appliedBy.long("user_id") == entry.actorId
        val applier = appliedBy?.string("username")
        val following =
            listOfNotNull(
                details.int("replaced")?.takeIf { it > 0 }?.let {
                    Sentence(plural = R.plurals.team_activity_reorganization_replaced, quantity = it, args = listOf(Arg.Number(it)))
                },
                details.int("left")?.takeIf { it > 0 }?.let {
                    Sentence(plural = R.plurals.team_activity_reorganization_left, quantity = it, args = listOf(Arg.Number(it)))
                },
            )
        return when {
            own -> Sentence(text = R.string.team_activity_reorganization_undone_own, args = listOf(actor), following = following)
            applier != null ->
                Sentence(
                    text = R.string.team_activity_reorganization_undone_other,
                    args = listOf(actor, Arg.Text(applier)),
                    following = following,
                )
            else -> Sentence(text = R.string.team_activity_reorganization_undone_unnamed, args = listOf(actor), following = following)
        }
    }

    // TeamActivityText.kt: a team folder is logged by its titles below the team's top level folder
    // (apps/team/folder_edits.py) and named by its own title.
    private fun folderArg(path: List<String>): Arg = path.lastOrNull()?.let { Arg.Text(it) } ?: Arg.Res(R.string.team_activity_top_folder)

    private fun named(
        details: JsonObject,
        members: List<TeamPayloadMember>,
    ): String? {
        details.string("username")?.let { return it }
        val userId = details.long("user_id") ?: return null
        return members.firstOrNull { it.userId == userId }?.username
    }

    private fun JsonObject.string(key: String): String? = get(key)?.takeIf { it.isJsonPrimitive }?.asString?.takeIf { it.isNotEmpty() }

    private fun JsonObject.int(key: String): Int? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt

    private fun JsonObject.long(key: String): Long? = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

    private fun JsonObject.obj(key: String): JsonObject? = get(key)?.takeIf { it.isJsonObject }?.asJsonObject

    private fun JsonObject.bool(key: String): Boolean =
        get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean == true

    private fun JsonObject.strings(key: String): List<String> =
        (get(key) as? JsonArray)?.mapNotNull { element -> element.takeIf { it.isJsonPrimitive }?.asString } ?: emptyList()
}
