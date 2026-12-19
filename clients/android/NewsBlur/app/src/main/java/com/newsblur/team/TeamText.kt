package com.newsblur.team

import android.content.Context
import android.icu.text.ListFormatter
import android.os.Build
import com.newsblur.R
import com.newsblur.team.TeamReadStatus.Ago
import com.newsblur.team.TeamReadStatus.Name
import com.newsblur.team.TeamReadStatus.Sentence
import com.newsblur.team.TeamReadStatus.Title
import com.newsblur.team.TeamReadStatus.UndoResult

/**
 * TeamText.kt: TeamReadStatus.kt's answers said in the reader's language, from res/values/strings.xml (the web's
 * wording in media/js/newsblur/common/team_read_status.js). Usernames, team names and folder titles are never
 * translated.
 */
class TeamText(
    private val context: Context,
) {
    private val resources = context.resources

    /** Names joined the way the reader's language joins a list ("maya and devon"). */
    fun names(names: List<String>): String = ListFormatter.getInstance(resources.configuration.locales[0]).format(names)

    /**
     * Counts with their words joined the way the reader's language lists units, "3 sites moved, 1 folder added", as the
     * web's Intl.ListFormat of type unit does (common/team_reorganize.js list_changes). Before Android 13, which has no
     * list of units, they are joined with commas, as the web joins them where its browser has none.
     */
    fun units(items: List<String>): String =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            ListFormatter
                .getInstance(resources.configuration.locales[0], ListFormatter.Type.UNITS, ListFormatter.Width.WIDE)
                .format(items)
        } else {
            items.joinToString(", ")
        }

    fun name(name: Name): String =
        when (name) {
            Name.You -> context.getString(R.string.team_reader_you)
            is Name.Username -> name.username
            Name.FormerTeammate -> context.getString(R.string.team_reader_former)
        }

    fun memberCount(count: Int): String = resources.getQuantityString(R.plurals.team_member_count, count, count)

    fun pill(pill: TeamReadStatus.Pill): String =
        when (pill) {
            is TeamReadStatus.Pill.ReadBy ->
                if (pill.others == 0) {
                    context.getString(R.string.team_read_by, name(pill.first))
                } else {
                    resources.getQuantityString(R.plurals.team_read_by_others, pill.others, name(pill.first), pill.others)
                }
            is TeamReadStatus.Pill.Receipts ->
                resources.getQuantityString(R.plurals.team_receipts_count, pill.total, pill.count, pill.total)
        }

    /** What the pill's TalkBack label says: everyone who read the story, people who left the team counted. */
    fun pillDescription(pill: TeamReadStatus.Pill): String {
        val named =
            pill.readers
                .filter { it.name != Name.FormerTeammate }
                .map { name(it.name) }
                .toMutableList()
        val former = pill.readers.size - named.size
        if (former > 1 || (former == 1 && named.isNotEmpty())) {
            named += resources.getQuantityString(R.plurals.team_former_teammates, former, former)
        } else if (former == 1) {
            named += context.getString(R.string.team_reader_former)
        }
        return context.getString(R.string.team_read_by, names(named))
    }

    fun ago(ago: Ago): String =
        when (ago) {
            Ago.JustNow -> context.getString(R.string.team_read_just_now)
            is Ago.Minutes -> resources.getQuantityString(R.plurals.team_read_minutes_ago, ago.count.toInt(), ago.count)
            is Ago.Hours -> resources.getQuantityString(R.plurals.team_read_hours_ago, ago.count.toInt(), ago.count)
            is Ago.Days -> resources.getQuantityString(R.plurals.team_read_days_ago, ago.count.toInt(), ago.count)
        }

    /** Compact relative timestamp ("52m ago", "3h ago", "2d ago") for S10 quiet stream metadata. */
    fun compactAgo(ago: Ago): String =
        when (ago) {
            Ago.JustNow -> context.getString(R.string.team_time_ago_just_now)
            is Ago.Minutes -> context.getString(R.string.team_time_ago_minutes, ago.count)
            is Ago.Hours -> context.getString(R.string.team_time_ago_hours, ago.count)
            is Ago.Days -> context.getString(R.string.team_time_ago_days, ago.count)
        }

    /** One reader on the open story's "Read by" line: "devon, 2 hours ago". */
    fun readByEntry(
        reader: TeamReadStatus.Reader,
        nowSeconds: Long,
    ): String = context.getString(R.string.team_read_by_entry, name(reader.name), ago(TeamReadStatus.ago(nowSeconds - reader.time)))

    fun bannerTitle(title: Title): String =
        when (title) {
            is Title.TopFolder -> context.getString(R.string.team_banner_top_folder, title.team)
            is Title.Folder -> context.getString(R.string.team_banner_folder, title.team)
            is Title.SiteIn -> context.getString(R.string.team_banner_site_in, title.team, title.folder)
            is Title.Site -> context.getString(R.string.team_banner_site, title.team)
        }

    fun bannerSentence(sentence: Sentence): String =
        when (sentence) {
            is Sentence.Shared ->
                when {
                    sentence.people <= 1 -> context.getString(R.string.team_banner_shared_alone)
                    sentence.people == 2 -> context.getString(R.string.team_banner_shared_two)
                    else -> resources.getQuantityString(R.plurals.team_banner_shared_many, sentence.people, sentence.people)
                }
            Sentence.SharedBySite -> context.getString(R.string.team_banner_shared_by_site)
            is Sentence.Receipts ->
                context.getString(if (sentence.people <= 1) R.string.team_banner_receipts_alone else R.string.team_banner_receipts)
            is Sentence.Personal ->
                context.getString(if (sentence.people <= 1) R.string.team_banner_personal_alone else R.string.team_banner_personal)
            is Sentence.Own -> context.getString(if (sentence.people <= 1) R.string.team_banner_own_alone else R.string.team_banner_own)
            is Sentence.Mixed -> resources.getQuantityString(R.plurals.team_banner_mixed, sentence.sharedSites, sentence.sharedSites)
            Sentence.MixedFolders -> context.getString(R.string.team_banner_mixed_folders)
        }

    fun compactReadMode(sentence: Sentence): String = context.getString(compactReadModeRes(sentence))

    fun bannerAssigned(assigned: List<Name>): String? =
        if (assigned.isEmpty()) null else context.getString(R.string.team_banner_assigned, names(assigned.map(::name)))

    fun assignedTo(usernames: List<String>): String = context.getString(R.string.team_assigned_to, names(usernames))

    fun modeMark(mark: TeamReadStatus.ModeMark): String =
        if (mark.mode == TeamState.MODE_RECEIPTS) {
            if (mark.moreShared > 0) {
                resources.getQuantityString(R.plurals.team_mode_receipts_except, mark.moreShared, mark.moreShared)
            } else {
                context.getString(R.string.team_mode_receipts)
            }
        } else {
            if (mark.moreShared > 0) {
                resources.getQuantityString(R.plurals.team_mode_personal_except, mark.moreShared, mark.moreShared)
            } else {
                context.getString(R.string.team_mode_personal)
            }
        }

    /** The badge on a private copy of a team site: which team folders hold it, and what doing things here means. */
    fun privateCopy(
        mode: String?,
        folders: List<String>,
    ): String {
        val count = folders.size.coerceAtLeast(1)
        val plural =
            when (mode) {
                TeamState.MODE_PERSONAL -> R.plurals.team_private_copy_personal
                TeamState.MODE_RECEIPTS -> R.plurals.team_private_copy_receipts
                else -> R.plurals.team_private_copy_shared
            }
        return resources.getQuantityString(plural, count, names(folders))
    }

    fun mutedBy(username: String): String = context.getString(R.string.team_muted_by, username)

    fun markQuestion(question: TeamReadStatus.Question): String {
        val days = TeamReadStatus.UNDO_DAYS
        val count = question.teammates
        return if (question.title != null) {
            val plural = if (question.mixed) R.plurals.team_mark_question_whole_mixed else R.plurals.team_mark_question_whole
            resources.getQuantityString(plural, count, question.title, count, days)
        } else {
            val plural = if (question.mixed) R.plurals.team_mark_question_some_mixed else R.plurals.team_mark_question_some
            resources.getQuantityString(plural, count, count, days)
        }
    }

    fun markNotice(notice: TeamReadStatus.Notice): String {
        val count = notice.teammates
        val done =
            when {
                notice.scope == TeamReadStatus.Scope.EVERYTHING || notice.title == null ->
                    resources.getQuantityString(R.plurals.team_marked_everything, count, count)
                notice.scope == TeamReadStatus.Scope.SOME ->
                    resources.getQuantityString(R.plurals.team_marked_some, count, notice.title, count)
                else -> resources.getQuantityString(R.plurals.team_marked_whole, count, notice.title, count)
            }
        val later = resources.getQuantityString(R.plurals.team_marked_later, TeamReadStatus.UNDO_DAYS, TeamReadStatus.UNDO_DAYS)
        return "$done\n$later"
    }

    fun undoResult(result: UndoResult): String =
        when (result) {
            UndoResult.Undone -> context.getString(R.string.team_undone)
            is UndoResult.UndoneExcept ->
                resources.getQuantityString(R.plurals.team_undone_except, result.unchangedSites, result.unchangedSites)
            UndoResult.NothingUndone -> context.getString(R.string.team_nothing_undone)
            is UndoResult.Refused -> result.message ?: context.getString(R.string.team_undo_refused)
            UndoResult.NoAnswer -> context.getString(R.string.team_undo_no_answer)
        }

    companion object {
        fun compactReadModeRes(sentence: Sentence): Int =
            when (TeamReadStatus.compactMode(sentence)) {
                TeamReadStatus.CompactMode.SHARED -> R.string.team_read_mode_shared
                TeamReadStatus.CompactMode.RECEIPTS -> R.string.team_read_mode_receipts
                TeamReadStatus.CompactMode.PERSONAL -> R.string.team_read_mode_personal
                TeamReadStatus.CompactMode.MIXED -> R.string.team_read_mode_mixed
                TeamReadStatus.CompactMode.OWN -> R.string.team_read_mode_own
            }
    }
}
