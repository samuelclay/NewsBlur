package com.newsblur.organize.ai

import android.content.res.Resources
import android.icu.text.ListFormatter
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalContext
import com.newsblur.R
import java.text.NumberFormat
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.util.Locale

/**
 * ReorganizeText.kt: every code the server answers with, turned into the app's own words. The server sends no English
 * (apps/reorganize/views.py), so each sentence here is the web's (reader_organizer_ai.js) as an Android string or
 * plural, with the names and counts the code came with. A [UiText] is resolved against the app's resources only when
 * it is drawn, so the mapping itself runs in plain JVM tests.
 */
sealed interface UiText {
    data class Res(
        @StringRes val id: Int,
        val args: List<Any> = emptyList(),
    ) : UiText

    data class Plural(
        @PluralsRes val id: Int,
        val count: Int,
        val args: List<Any> = emptyList(),
    ) : UiText

    /** Words that are already the reader's or the model's own: a folder or site name, the AI's reason. */
    data class Raw(
        val text: String,
    ) : UiText

    /** Names joined the way the reader's language joins a list ("Top level and Boston"). */
    data class Names(
        val names: List<UiText>,
    ) : UiText
}

fun UiText.resolve(resources: Resources): String =
    when (this) {
        is UiText.Res -> resources.getString(id, *args.map { it.resolveArg(resources) }.toTypedArray())
        is UiText.Plural -> resources.getQuantityString(id, count, *args.map { it.resolveArg(resources) }.toTypedArray())
        is UiText.Raw -> text
        is UiText.Names -> {
            val parts = names.map { it.resolve(resources) }
            if (parts.size < 2) parts.firstOrNull().orEmpty() else ListFormatter.getInstance(resources.configuration.locales[0]).format(parts)
        }
    }

private fun Any.resolveArg(resources: Resources): Any = if (this is UiText) resolve(resources) else this

@Composable
fun UiText.text(): String = resolve(LocalContext.current.resources)

/** Several sentences or parts as one line, joined by [separator] as the web writes them side by side. */
@Composable
fun List<UiText>.joinedText(separator: String = " "): String {
    val resources = LocalContext.current.resources
    return joinToString(separator) { it.resolve(resources) }
}

object ReorganizeText {
    const val UNDO_DAYS = 30

    /** A count as the web's Inflector.commas writes it, with the reader's thousands separator. */
    fun count(value: Int): String = NumberFormat.getIntegerInstance().format(value)

    // =========
    // = Names =
    // =========

    /** A review folder by its name after the changes: the top level is "" and is said as "Top level". */
    fun folderName(folder: ReviewFolder?): UiText =
        when {
            folder == null -> UiText.Raw("")
            folder.isTop -> UiText.Res(R.string.organize_ai_top_level)
            else -> UiText.Raw(folder.name)
        }

    /** A chooser option's or preview node's name: "" is the top level. */
    fun placeName(name: String): UiText = if (name.isEmpty()) UiText.Res(R.string.organize_ai_top_level) else UiText.Raw(name)

    /** A folder name in an applied screen's skipped item: null is the top level, "" a folder the proposal doesn't know. */
    fun skippedFolderName(name: String?): UiText =
        when (name) {
            null -> UiText.Res(R.string.organize_ai_top_level)
            "" -> UiText.Res(R.string.organize_ai_a_folder)
            else -> UiText.Raw(name)
        }

    /** A site title in a skipped item: null is a site the reader no longer follows. */
    fun skippedSiteName(name: String?): UiText = if (name == null) UiText.Res(R.string.organize_ai_gone_site) else UiText.Raw(name)

    // ==========
    // = Errors =
    // ==========

    /** A refusal or run error code in words, never the code itself (error_message). */
    fun errorMessage(code: String?): UiText =
        when (code) {
            "archive_required" -> UiText.Res(R.string.organize_ai_error_archive_required)
            "apply_not_ready" -> UiText.Res(R.string.organize_ai_error_apply_not_ready)
            "apply_failed" -> UiText.Res(R.string.organize_ai_error_apply_failed)
            "not_applied" -> UiText.Res(R.string.organize_ai_error_not_applied)
            "expired" -> UiText.Plural(R.plurals.organize_ai_error_expired, UNDO_DAYS, listOf(count(UNDO_DAYS)))
            "superseded" -> UiText.Res(R.string.organize_ai_error_superseded)
            "undo_failed" -> UiText.Res(R.string.organize_ai_error_undo_failed)
            "no_api_key" -> UiText.Res(R.string.organize_ai_error_no_api_key)
            "nothing_to_organize" -> UiText.Res(R.string.organize_ai_error_nothing_to_organize)
            "model_declined" -> UiText.Res(R.string.organize_ai_error_model_declined)
            "model_failed" -> UiText.Res(R.string.organize_ai_error_model_failed)
            "run_failed" -> UiText.Res(R.string.organize_ai_error_run_failed)
            "unchanged" -> UiText.Res(R.string.organize_ai_error_unchanged)
            "stalled" -> UiText.Res(R.string.organize_ai_error_stalled)
            "already_applied" -> UiText.Res(R.string.organize_ai_error_already_applied)
            "already_running" -> UiText.Res(R.string.organize_ai_error_already_running)
            "monthly_limit" -> UiText.Res(R.string.organize_ai_month_used)
            "daily_cap" -> UiText.Res(R.string.organize_ai_error_daily_cap)
            "unknown_level" -> UiText.Res(R.string.organize_ai_error_unknown_level)
            "unknown_site_amount" -> UiText.Res(R.string.organize_ai_error_unknown_site_amount)
            "unknown_folder_size" -> UiText.Res(R.string.organize_ai_error_unknown_folder_size)
            "invalid_locks", "locks_failed" -> UiText.Res(R.string.organize_ai_error_locks_failed)
            "decisions_failed" -> UiText.Res(R.string.organize_ai_error_decisions_failed)
            "replaced" -> UiText.Res(R.string.organize_ai_error_replaced)
            "not_ready" -> UiText.Res(R.string.organize_ai_error_not_ready)
            "not_found" -> UiText.Res(R.string.organize_ai_error_not_found)
            "empty_request" -> UiText.Res(R.string.organize_ai_error_empty_request)
            else -> UiText.Res(R.string.organize_ai_error_generic)
        }

    /**
     * The revise box's error (revise_error_text): the ceiling on revisions counts the last 24 hours, so its sentence
     * names how many there have been and, when the refusal had one, when the next can be made.
     */
    fun reviseError(
        code: String,
        limit: Int?,
        date: String?,
    ): UiText {
        if (code != "daily_revisions" || limit == null) return errorMessage(code)
        return if (date != null) {
            UiText.Plural(R.plurals.organize_ai_revisions_day_date, limit, listOf(count(limit), date))
        } else {
            UiText.Plural(R.plurals.organize_ai_revisions_day, limit, listOf(count(limit)))
        }
    }

    /** Why a proposal can't be started now, or null (propose_refusal). [date] is limits.next_date in words. */
    fun proposeRefusal(
        limits: ReorganizeLimits?,
        sitesSent: Int,
        date: String?,
    ): UiText? {
        if (limits == null) return UiText.Res(R.string.organize_ai_loading)
        if (limits.running) return errorMessage("already_running")
        if (limits.remaining <= 0) {
            if (limits.period == "month") {
                return if (date != null) UiText.Res(R.string.organize_ai_month_used_date, listOf(date)) else UiText.Res(R.string.organize_ai_month_used)
            }
            return if (date != null) {
                UiText.Plural(R.plurals.organize_ai_day_used_date, limits.limit, listOf(count(limits.limit), date))
            } else {
                UiText.Plural(R.plurals.organize_ai_day_used, limits.limit, listOf(count(limits.limit)))
            }
        }
        if (sitesSent == 0) return UiText.Res(R.string.organize_ai_nothing_sent)
        return null
    }

    fun monthlyLimit(limit: Int): UiText =
        if (limit == 1) UiText.Res(R.string.organize_ai_one_a_month) else UiText.Plural(R.plurals.organize_ai_n_a_month, limit, listOf(count(limit)))

    // =========
    // = Setup =
    // =========

    fun levelTitle(level: String): UiText =
        UiText.Res(
            when (level) {
                "tidy" -> R.string.organize_ai_level_tidy
                "fresh" -> R.string.organize_ai_level_fresh
                else -> R.string.organize_ai_level_reorganize
            },
        )

    fun levelText(level: String): UiText =
        UiText.Res(
            when (level) {
                "tidy" -> R.string.organize_ai_level_tidy_text
                "fresh" -> R.string.organize_ai_level_fresh_text
                else -> R.string.organize_ai_level_reorganize_text
            },
        )

    fun amountLabel(amount: String): UiText =
        UiText.Res(
            when (amount) {
                "none" -> R.string.organize_ai_amount_none
                "few" -> R.string.organize_ai_amount_few
                "many" -> R.string.organize_ai_amount_many
                else -> R.string.organize_ai_amount_some
            },
        )

    /** How many sites each folder gets at an amount ("3 per folder" for Some), or null for none. */
    fun amountTitle(amount: String): UiText? {
        val sites = SITES_PER_FOLDER[amount] ?: return null
        return UiText.Plural(R.plurals.organize_ai_amount_per_folder, sites, listOf(count(sites)))
    }

    val SITES_PER_FOLDER = mapOf("few" to 1, "some" to 3, "many" to 5)

    /** The folder size slider's choice in words (folder_size_words); 0 is no limit. */
    fun folderSizeWords(sites: Int): UiText =
        if (sites == 0) UiText.Res(R.string.organize_ai_no_split) else UiText.Plural(R.plurals.organize_ai_split_over, sites, listOf(count(sites)))

    /**
     * The line under the folder size slider (folder_size_context): the reader's open folders over the size now,
     * largest first, naming up to [shown], or the largest folder when there is no limit. Folders the reader locked, or
     * inside a locked folder, are left out, since the AI won't touch them; so are a team's folders a run leaves out,
     * which the team's setup lists locked. On Team folders ([team]) the folders are the team's. Null when there's
     * nothing to say.
     */
    fun folderSizeContext(
        folders: List<SetupFolder>,
        sites: Int,
        shown: Int = 3,
        team: Boolean = false,
    ): UiText? {
        val open = folders.filter { it.lock == null }.sortedByDescending { it.sites }
        if (open.isEmpty()) return null
        if (sites == 0) {
            if (open[0].sites == 0) return null
            val largest = if (team) R.string.organize_ai_team_largest_folder else R.string.organize_ai_largest_folder
            return UiText.Res(largest, listOf(folderWithCount(open[0])))
        }
        val over = open.filter { it.sites > sites }
        val noneOver = if (team) R.string.organize_ai_team_none_over else R.string.organize_ai_none_over
        if (over.isEmpty()) return UiText.Res(noneOver, listOf(count(sites)))
        val head = UiText.Plural(R.plurals.organize_ai_folders_over, over.size, listOf(count(over.size), count(sites)))
        val items = over.take(shown).map(::folderWithCount).toMutableList<UiText>()
        val more = over.size - items.size
        if (more > 0) items += UiText.Plural(R.plurals.organize_ai_more, more, listOf(count(more)))
        return sentence(listOf(head, UiText.Names(items)))
    }

    private fun folderWithCount(folder: SetupFolder): UiText =
        UiText.Res(R.string.organize_ai_folder_with_count, listOf(folder.path.joinToString(" › "), count(folder.sites)))

    // ReorganizeText.kt: a heading followed by its list, joined by a space as the web writes the line.
    private fun sentence(parts: List<UiText>): UiText = UiText.Res(R.string.organize_ai_two_parts, parts)

    fun sendsNote(sites: Int): UiText = UiText.Plural(R.plurals.organize_ai_sends, sites, listOf(count(sites)))

    // ============
    // = Progress =
    // ============

    /** A step of the run in words. On the team's proposal ([team]) the reviser may be a teammate. */
    fun progressStep(
        step: ProgressStep,
        team: Boolean = false,
    ): UiText =
        when (step.step) {
            "reading" -> UiText.Plural(R.plurals.organize_ai_step_reading, step.count ?: 0, listOf(count(step.count ?: 0)))
            "making_change" ->
                UiText.Res(if (team) R.string.organize_ai_team_step_making_change else R.string.organize_ai_step_making_change)
            "sketching" -> UiText.Res(R.string.organize_ai_step_sketching)
            "sorting" -> UiText.Res(R.string.organize_ai_step_sorting)
            "dead" -> UiText.Res(R.string.organize_ai_step_dead)
            "finding_sites" -> UiText.Res(R.string.organize_ai_step_finding_sites)
            "choosing_sites" -> UiText.Res(R.string.organize_ai_step_choosing_sites)
            "icons" -> UiText.Res(R.string.organize_ai_step_icons)
            else -> UiText.Res(R.string.organize_ai_step_assembling)
        }

    // ==========
    // = Review =
    // ==========

    /** The words a move row's folder link stands for, with the folder at the other end (Side.label). */
    fun sideLabel(
        label: String,
        folder: UiText,
    ): UiText =
        UiText.Res(
            when (label) {
                "from" -> R.string.organize_ai_from
                "copy_from" -> R.string.organize_ai_copy_from
                "copy_offered_to" -> R.string.organize_ai_copy_offered_to
                else -> R.string.organize_ai_to
            },
            listOf(folder),
        )

    /** A move row's pill, with the folder it names when it names one. */
    fun pill(
        pill: MovePill,
        folder: UiText?,
    ): UiText? =
        when (pill.code) {
            "both" -> UiText.Res(R.string.organize_ai_pill_both)
            "chosen" -> UiText.Res(R.string.organize_ai_pill_chosen)
            "also_in" -> folder?.let { UiText.Res(R.string.organize_ai_also_in, listOf(it)) }
            "copy_undecided" -> UiText.Res(R.string.organize_ai_copy_undecided)
            "no_copy" -> UiText.Res(R.string.organize_ai_no_copy)
            else -> null
        }

    fun opTag(type: String): UiText =
        UiText.Res(
            when (type) {
                "rename" -> R.string.organize_ai_op_rename
                "nest" -> R.string.organize_ai_op_nest
                "merge" -> R.string.organize_ai_op_merge
                "remove" -> R.string.organize_ai_op_remove
                else -> R.string.organize_ai_new_folder
            },
        )

    /** A folder change's detail (op_detail): where a new folder goes, what a rename becomes, where a nest or merge goes. */
    fun opDetail(
        detail: OpDetail,
        folder: UiText,
    ): UiText? =
        when (detail.code) {
            "inside" -> UiText.Res(R.string.organize_ai_inside, listOf(folder))
            "rename" -> UiText.Res(R.string.organize_ai_rename_detail, listOf(detail.old.orEmpty(), detail.new.orEmpty()))
            "nest" -> UiText.Res(R.string.organize_ai_goes_inside, listOf(folder))
            "merge" -> UiText.Res(R.string.organize_ai_merge_into, listOf(folder))
            else -> null
        }

    /** The model's reason for a folder change, or for a remove without one, ours. */
    fun opReason(op: ReviewOp): UiText? =
        op.reason?.takeIf { it.isNotBlank() }?.let(UiText::Raw)
            ?: if (op.type == "remove") UiText.Res(R.string.organize_ai_remove_reason) else null

    /** Why an approved folder change won't happen with the reader's other choices (op_blocked_sentence). */
    fun opBlocked(blocked: OpBlocked): UiText =
        when (blocked.code) {
            "not_empty" -> {
                val sites = blocked.count ?: 0
                if (sites == 0) UiText.Res(R.string.organize_ai_blocked_child) else UiText.Plural(R.plurals.organize_ai_blocked_sites, sites, listOf(count(sites)))
            }
            "empty" -> UiText.Res(R.string.organize_ai_blocked_empty)
            "name_taken" -> UiText.Res(R.string.organize_ai_blocked_name)
            "folder_rejected" -> UiText.Res(R.string.organize_ai_blocked_rejected)
            else -> UiText.Res(R.string.organize_ai_blocked_other)
        }

    /** Why a suggested site can't be added (add_blocked_sentence), in the applied screen's words. */
    fun addBlocked(code: String): UiText = if (code == "folder_rejected") UiText.Res(R.string.organize_ai_blocked_rejected) else skipReason(code)

    fun cardNote(note: CardNote): UiText? {
        val sites = note.count ?: 0
        return when (note.code) {
            "skip_locked" -> UiText.Res(R.string.organize_ai_note_skip_locked)
            "keep_locked" -> UiText.Res(R.string.organize_ai_note_keep_locked)
            "others" -> UiText.Plural(R.plurals.organize_ai_note_others, sites, listOf(count(sites)))
            "none_changed" -> UiText.Plural(R.plurals.organize_ai_note_none, sites, listOf(count(sites)))
            else -> null
        }
    }

    /** A card's count: "28 sites", or "38 → 28 sites" when it changes. */
    fun cardCount(
        before: Int,
        after: Int,
    ): UiText =
        if (before == after) {
            UiText.Plural(R.plurals.organize_ai_sites, after, listOf(count(after)))
        } else {
            UiText.Plural(R.plurals.organize_ai_count_change, after, listOf(count(before), count(after)))
        }

    fun sectionTitle(
        mode: String,
        rows: Int,
    ): UiText =
        UiText.Plural(
            when (mode) {
                "arriving" -> R.plurals.organize_ai_arriving
                "suggested" -> R.plurals.organize_ai_section_suggested
                "copies" -> R.plurals.organize_ai_copies
                else -> R.plurals.organize_ai_leaving
            },
            rows,
            listOf(count(rows)),
        )

    /** A section's bulk link; the links that let go, add or skip sites say how many rows they cover. */
    fun bulkLabel(
        choice: String,
        rows: Int,
    ): UiText =
        when (choice) {
            "accept" -> UiText.Res(R.string.organize_ai_bulk_accept)
            "reject" -> UiText.Res(R.string.organize_ai_bulk_reject)
            "keep" -> UiText.Res(R.string.organize_ai_bulk_keep)
            "decline" -> UiText.Res(R.string.organize_ai_bulk_decline)
            "add_all" -> UiText.Plural(R.plurals.organize_ai_bulk_add_all, rows, listOf(count(rows)))
            "skip_all" -> UiText.Plural(R.plurals.organize_ai_bulk_skip_all, rows, listOf(count(rows)))
            else -> UiText.Plural(R.plurals.organize_ai_bulk_let_go, rows, listOf(count(rows)))
        }

    fun deadAction(action: String): UiText =
        UiText.Res(
            when (action) {
                "mute" -> R.string.organize_ai_mute
                "unsubscribe" -> R.string.organize_ai_unsubscribe
                else -> R.string.organize_ai_keep
            },
        )

    /** A dead site's fate badge after its stale mark: Muted, or Unsubscribe. */
    fun fateBadge(fate: String): UiText = if (fate == "mute") UiText.Res(R.string.organize_ai_muted) else deadAction(fate)

    fun deadGroupLabel(group: String): UiText =
        UiText.Res(if (group == "failing") R.string.organize_ai_group_failing else R.string.organize_ai_group_quiet)

    fun deadSectionTitle(
        group: String,
        rows: Int,
    ): UiText =
        UiText.Plural(if (group == "failing") R.plurals.organize_ai_failing_count else R.plurals.organize_ai_quiet_count, rows, listOf(count(rows)))

    /** How a group's sites split when they don't all share one action: "1 set to keep", "5 set to unsubscribe". */
    fun split(
        action: String,
        sites: Int,
    ): UiText =
        UiText.Plural(
            when (action) {
                "keep" -> R.plurals.organize_ai_set_keep
                "mute" -> R.plurals.organize_ai_set_mute
                "unsubscribe" -> R.plurals.organize_ai_set_unsubscribe
                "add" -> R.plurals.organize_ai_set_add
                else -> R.plurals.organize_ai_set_skip
            },
            sites,
            listOf(count(sites)),
        )

    /** One plain line when the reader's plan can't take every site set to be added, or null (suggest_room_sentence). */
    fun suggestRoom(
        room: Int?,
        adding: Int,
    ): List<UiText>? {
        if (room == null || adding <= room) return null
        if (room == 0) return listOf(UiText.Res(R.string.organize_ai_no_room))
        return listOf(
            UiText.Plural(R.plurals.organize_ai_room, room, listOf(count(room))),
            UiText.Plural(R.plurals.organize_ai_left_out, adding - room, listOf(count(adding - room))),
        )
    }

    /** How many follow a suggested site and how often it publishes, or an empty list when unknown (add_stats). */
    fun addStats(feed: SuggestedFeed?): List<UiText> {
        if (feed == null) return emptyList()
        val stats = mutableListOf<UiText>()
        val subscribers = feed.subscribers ?: 0
        val monthly = Math.round(feed.storiesPerMonth ?: 0.0).toInt()
        if (subscribers > 0) stats += UiText.Plural(R.plurals.organize_ai_subscribers, subscribers, listOf(count(subscribers)))
        if (monthly > 0) stats += UiText.Plural(R.plurals.organize_ai_stories_month, monthly, listOf(count(monthly)))
        return stats
    }

    fun previewDeclined(kind: String): UiText =
        UiText.Res(
            when (kind) {
                "add" -> R.string.organize_ai_declined_add
                "dead" -> R.string.organize_ai_declined_dead
                else -> R.string.organize_ai_declined_move
            },
        )

    // ===========
    // = Confirm =
    // ===========

    /**
     * What applying does, one line for each kind with anything in it (make_confirm_screen). On the team's proposal
     * ([team]) the team follows sites for everyone on it, not the reader alone.
     */
    fun confirmLines(
        tally: ReviewTally,
        team: Boolean = false,
    ): List<UiText> =
        listOf(
            R.plurals.organize_ai_will_move to tally.moved,
            R.plurals.organize_ai_will_copy to tally.copied,
            R.plurals.organize_ai_will_create to tally.created,
            R.plurals.organize_ai_will_rename to tally.renamed,
            R.plurals.organize_ai_will_nest to tally.nested,
            R.plurals.organize_ai_will_merge to tally.merged,
            R.plurals.organize_ai_will_remove to tally.removed,
            R.plurals.organize_ai_will_mute to tally.muted,
            (if (team) R.plurals.organize_ai_team_will_unsubscribe else R.plurals.organize_ai_will_unsubscribe) to tally.unsubscribed,
            (if (team) R.plurals.organize_ai_team_will_add else R.plurals.organize_ai_will_add) to tally.added,
            R.plurals.organize_ai_will_icons to tally.icons,
        ).filter { it.second > 0 }.map { (id, sites) -> UiText.Plural(id, sites, listOf(count(sites))) }

    /** The Final preview's foot: what leaves the tree. */
    fun previewFoot(foot: PreviewFoot): List<UiText> =
        listOf(
            R.plurals.organize_ai_will_unsubscribe to foot.unsubscribed,
            R.plurals.organize_ai_will_merge to foot.merged,
            R.plurals.organize_ai_will_remove to foot.removed,
        ).filter { it.second > 0 }.map { (id, sites) -> UiText.Plural(id, sites, listOf(count(sites))) }

    // ===========
    // = Applied =
    // ===========

    /**
     * What the apply did (result_lines), then the suggested sites it couldn't add, counted by why. On the team's
     * proposal ([team], the team's name) the team started following them, and the room that ran out is the team's.
     */
    fun appliedLines(
        applied: AppliedResult,
        team: String? = null,
    ): List<UiText> {
        val lines =
            listOf(
                "moved" to R.plurals.organize_ai_did_move,
                "copied" to R.plurals.organize_ai_did_copy,
                "folders_created" to R.plurals.organize_ai_did_create,
                "folders_changed" to R.plurals.organize_ai_did_change,
                "folders_merged" to R.plurals.organize_ai_did_merge,
                "folders_removed" to R.plurals.organize_ai_did_remove,
                "muted" to R.plurals.organize_ai_did_mute,
                "unsubscribed" to R.plurals.organize_ai_did_unsubscribe,
                "added" to if (team != null) R.plurals.organize_ai_team_did_add else R.plurals.organize_ai_did_add,
                "icons" to R.plurals.organize_ai_did_icons,
            ).map { (key, id) -> id to (applied.lines[key] ?: 0) }
        val siteLimit = if (team != null) R.plurals.organize_ai_team_skipped_site_limit else R.plurals.organize_ai_skipped_site_limit
        val followed =
            if (team != null) R.plurals.organize_ai_team_skipped_already_subscribed else R.plurals.organize_ai_skipped_already_subscribed
        val skipped =
            listOf(
                "site_limit" to siteLimit,
                "already_subscribed" to followed,
                "unavailable" to R.plurals.organize_ai_skipped_unavailable,
                "locked" to R.plurals.organize_ai_skipped_locked,
                "folder_changed" to R.plurals.organize_ai_skipped_folder_changed,
            ).map { (key, id) -> id to (applied.skippedAdds[key] ?: 0) }
        return (lines + skipped).filter { it.second > 0 }.map { (id, sites) ->
            // ReorganizeText.kt: the team's line names the team whose room ran out.
            val named = id == R.plurals.organize_ai_team_skipped_site_limit
            UiText.Plural(id, sites, if (named) listOf(count(sites), team.orEmpty()) else listOf(count(sites)))
        }
    }

    /**
     * A skipped item in words (skipped_title), from its `what` and the names it came with. On the team's proposal
     * ([team]) a site named null is one the team no longer follows.
     */
    fun skippedTitle(
        item: SkippedItem,
        team: Boolean = false,
    ): UiText {
        val folder = { key: String -> skippedFolderName(item.names[key]) }
        val site = {
            val name = item.names["site"]
            if (team && name == null) UiText.Res(R.string.organize_ai_team_gone_site) else skippedSiteName(name)
        }
        return when (item.what) {
            "move" -> UiText.Res(R.string.organize_ai_skipped_move, listOf(site(), folder("folder")))
            "create" -> UiText.Res(R.string.organize_ai_skipped_create, listOf(folder("folder")))
            "rename" -> UiText.Res(R.string.organize_ai_skipped_rename, listOf(folder("old"), item.names["new"].orEmpty()))
            "nest" -> UiText.Res(R.string.organize_ai_skipped_nest, listOf(folder("folder"), folder("parent")))
            "merge" -> UiText.Res(R.string.organize_ai_skipped_merge, listOf(folder("folder"), folder("into")))
            "remove" -> UiText.Res(R.string.organize_ai_skipped_remove, listOf(folder("folder")))
            "unsubscribe" -> UiText.Res(R.string.organize_ai_skipped_unsubscribe, listOf(site()))
            "mute" -> UiText.Res(R.string.organize_ai_skipped_mute, listOf(site()))
            "add" -> UiText.Res(R.string.organize_ai_skipped_add, listOf(site(), folder("folder")))
            else -> UiText.Res(R.string.organize_ai_skipped_other)
        }
    }

    /** Why plan.py skipped an item, from its reason code (skip_reason). */
    fun skipReason(reason: String?): UiText =
        UiText.Res(
            when (reason) {
                "invalid" -> R.string.organize_ai_reason_invalid
                "folder_changed" -> R.string.organize_ai_reason_folder_changed
                "feed_not_in_folder" -> R.string.organize_ai_reason_feed_not_in_folder
                "locked" -> R.string.organize_ai_reason_locked
                "name_taken" -> R.string.organize_ai_reason_name_taken
                "would_cycle" -> R.string.organize_ai_reason_would_cycle
                "not_empty" -> R.string.organize_ai_reason_not_empty
                "folder_rejected" -> R.string.organize_ai_reason_folder_rejected
                "already_subscribed" -> R.string.organize_ai_reason_already_subscribed
                else -> R.string.organize_ai_reason_other
            },
        )

    /** What an undo does (make_undo_question). Without a result, as after an apply that stopped partway, every line that could. */
    fun undoLines(applied: AppliedResult?): List<UiText> {
        val lines = mutableListOf<UiText>(UiText.Res(R.string.organize_ai_undo_folders_back), UiText.Res(R.string.organize_ai_undo_new_sites_stay))
        val muted = applied?.lines?.get("muted") ?: 0
        val unsubscribed = applied?.lines?.get("unsubscribed") ?: 0
        if (applied == null || muted > 0) lines += UiText.Res(R.string.organize_ai_undo_unmuted)
        if (applied == null) {
            lines += UiText.Res(R.string.organize_ai_undo_not_back)
        } else if (unsubscribed > 0) {
            lines += UiText.Plural(R.plurals.organize_ai_undo_not_back_count, unsubscribed, listOf(count(unsubscribed)))
        }
        return lines
    }

    // =========
    // = Dates =
    // =========

    /** An ISO date from the server ("...Z") in the reader's language and time zone, with the time when asked. */
    fun formatDate(
        iso: String?,
        withTime: Boolean,
        locale: Locale = Locale.getDefault(),
        zone: ZoneId = ZoneId.systemDefault(),
    ): String? {
        if (iso.isNullOrBlank()) return null
        val instant = runCatching { Instant.parse(iso) }.getOrNull() ?: return null
        val formatter =
            if (withTime) {
                DateTimeFormatter.ofLocalizedDateTime(FormatStyle.LONG, FormatStyle.SHORT)
            } else {
                DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG)
            }
        return runCatching { formatter.withLocale(locale).format(instant.atZone(zone)) }.getOrNull()
            ?: DateTimeFormatter.ofLocalizedDate(FormatStyle.LONG).withLocale(locale).format(instant.atZone(zone))
    }

    /** "YYYY-MM" as a month and year (format_month), short for a stale mark ("Jun 2019"), long for its sentence. */
    fun formatMonth(
        since: String?,
        short: Boolean,
        locale: Locale = Locale.getDefault(),
    ): String? {
        val match = Regex("""^(\d{4})-(\d{2})$""").find(since ?: return null) ?: return null
        val date = LocalDate.of(match.groupValues[1].toInt(), match.groupValues[2].toInt(), 1)
        val pattern = android.text.format.DateFormat.getBestDateTimePattern(locale, if (short) "MMMyyyy" else "MMMMyyyy")
        return DateTimeFormatter.ofPattern(pattern, locale).format(date)
    }
}
