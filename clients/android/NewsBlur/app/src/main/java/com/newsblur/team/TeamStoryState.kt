package com.newsblur.team

import android.content.Context
import android.icu.text.ListFormatter
import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.google.gson.JsonParser
import com.newsblur.R
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale

/**
 * String lookup abstraction for TeamStoryRules and TeamScheduleRules so every UI label comes from
 * Android string/plural resources at runtime while JVM unit tests can run without an Android Context
 * (or pass a TeamStringsXml / custom non-English lookup).
 */
interface TeamStoryStrings {
    fun string(
        @StringRes id: Int,
        vararg args: Any,
    ): String

    fun plural(
        @PluralsRes id: Int,
        quantity: Int,
        vararg args: Any,
    ): String

    fun joinNames(names: List<String>): String =
        when (names.size) {
            0 -> ""
            1 -> names[0]
            2 -> string(R.string.team_story_list_two, names[0], names[1])
            else -> string(R.string.team_story_list_many, names.dropLast(1).joinToString(", "), names.last())
        }

    companion object {
        fun from(context: Context): TeamStoryStrings =
            object : TeamStoryStrings {
                override fun string(
                    @StringRes id: Int,
                    vararg args: Any,
                ): String = context.getString(id, *args)

                override fun plural(
                    @PluralsRes id: Int,
                    quantity: Int,
                    vararg args: Any,
                ): String = context.resources.getQuantityString(id, quantity, *args)

                override fun joinNames(names: List<String>): String {
                    if (names.isEmpty()) return ""
                    if (names.size == 1) return names[0]
                    val locale = context.resources.configuration.locales[0] ?: Locale.getDefault()
                    return ListFormatter.getInstance(locale).format(names)
                }
            }

        /** Default English resource lookup for JVM unit tests without an Android Context. */
        val ENGLISH: TeamStoryStrings =
            object : TeamStoryStrings {
                override fun string(
                    @StringRes id: Int,
                    vararg args: Any,
                ): String {
                    val template =
                        when (id) {
                            R.string.team_story_status_new -> "New"
                            R.string.team_story_status_in_review -> "In review"
                            R.string.team_story_status_done -> "Done"
                            R.string.team_story_status_ignored -> "Ignored"
                            R.string.team_story_status_hint_new -> "Nobody has looked yet"
                            R.string.team_story_status_hint_in_review -> "Someone is on it"
                            R.string.team_story_status_hint_done -> "Nothing more to do (marks read)"
                            R.string.team_story_status_hint_ignored -> "Not for us (marks read)"
                            R.string.team_story_former_teammate -> "a former teammate"
                            R.string.team_story_former_teammate_cap -> "A former teammate"
                            R.string.team_story_you -> "you"
                            R.string.team_story_you_cap -> "You"
                            R.string.team_story_due_word_today -> "today"
                            R.string.team_story_due_word_tomorrow -> "tomorrow"
                            R.string.team_story_release -> "You have this"
                            R.string.team_story_claimed_by -> "%1\$s has this"
                            R.string.team_story_done_by -> "Done by %1\$s"
                            R.string.team_story_sent_to_you -> "%1\$s sent you this"
                            R.string.team_story_sent_to_person -> "Sent to %1\$s"
                            R.string.team_story_sent_by_to -> "%1\$s sent it to %2\$s"
                            R.string.team_story_overdue_since -> "%1\$s, overdue since %2\$s"
                            R.string.team_story_due_overdue -> "%1\$s, due %2\$s, overdue"
                            R.string.team_story_due_on -> "%1\$s, due %2\$s"
                            R.string.team_story_assigned_to -> "Assigned to %1\$s"
                            R.string.team_story_must_read -> "Must read"
                            R.string.team_story_must_read_acked -> "Must read, you got it"
                            R.string.team_story_must_read_count -> "%1\$d of %2\$d got it"
                            R.string.team_story_emoji_group_work -> "Editorial"
                            R.string.team_story_emoji_group_faces -> "Faces"
                            R.string.team_story_emoji_group_hands -> "Hands"
                            R.string.team_story_emoji_group_symbols -> "Symbols"
                            R.string.team_story_presence_someone -> "Someone"
                            R.string.team_story_list_two -> "%1\$s and %2\$s"
                            R.string.team_story_list_many -> "%1\$s and %2\$s"
                            R.string.team_while_away_earlier -> "earlier"
                            R.string.team_while_away_empty_none -> "Nothing new for you since %1\$s."
                            R.string.team_duration_less_than_minute -> "<1 min"
                            R.string.team_duration_hours_decimal -> "%1\$sh"
                            R.string.team_duration_hours_minutes -> "%1\$dh %2\$dm"
                            R.string.team_duration_days_hours -> "%1\$dd %2\$dh"
                            else -> error("Unmapped string resource id $id in TeamStoryStrings.ENGLISH")
                        }
                    return if (args.isEmpty()) template else String.format(Locale.US, template, *args)
                }

                override fun plural(
                    @PluralsRes id: Int,
                    quantity: Int,
                    vararg args: Any,
                ): String {
                    val template =
                        when (id) {
                            R.plurals.team_story_presence_reading_folder ->
                                if (quantity == 1) "%1\$s is reading %2\$s now" else "%1\$s are reading %2\$s now"
                            R.plurals.team_story_presence_reading_this_folder ->
                                if (quantity == 1) "%1\$s is reading this folder now." else "%1\$s are reading this folder now."
                            R.plurals.team_while_away_empty_reads ->
                                if (quantity == 1) {
                                    "Nothing was sent to you or flagged for you since %1\$s. The team read %2\$d story meanwhile."
                                } else {
                                    "Nothing was sent to you or flagged for you since %1\$s. The team read %2\$d stories meanwhile."
                                }
                            R.plurals.team_duration_minutes -> "%1\$d min"
                            R.plurals.team_duration_hours -> "%1\$dh"
                            R.plurals.team_duration_days -> "%1\$dd"
                            else -> error("Unmapped plurals resource id $id in TeamStoryStrings.ENGLISH")
                        }
                    return if (args.isEmpty()) template else String.format(Locale.US, template, *args)
                }
            }
    }
}

/**
 * TeamStoryState.kt: pure Kotlin models and rules for Reading together (Step 17 A1–A3), matching the web's
 * media/js/newsblur/common/team_story_state.js and iOS's TeamStoryState.swift. Kept free of Android UI so
 * Test_TeamStoryState.kt tests every rule directly on the JVM.
 */
data class TeamStoryComment(
    val id: String,
    val userId: Long,
    val text: String,
    val mentions: List<Long> = emptyList(),
    val highlight: String? = null,
    val createdAt: Long = 0L,
    val editedAt: Long? = null,
    val removed: Boolean = false,
    val removedBy: Long? = null,
) {
    fun toJsonObject(): JsonObject =
        JsonObject().apply {
            addProperty("id", id)
            addProperty("user_id", userId)
            addProperty("text", text)
            addProperty("created_at", createdAt)
            if (mentions.isNotEmpty()) {
                val arr = JsonArray()
                mentions.forEach { arr.add(it) }
                add("mentions", arr)
            }
            if (!highlight.isNullOrEmpty()) addProperty("highlight", highlight)
            if (editedAt != null) addProperty("edited_at", editedAt)
            if (removed) addProperty("removed", true)
            if (removedBy != null) addProperty("removed_by", removedBy)
        }

    companion object {
        fun fromJson(obj: JsonObject?): TeamStoryComment? {
            if (obj == null) return null
            val id = obj.str("id") ?: return null
            val userId = obj.lng("user_id") ?: return null
            return TeamStoryComment(
                id = id,
                userId = userId,
                text = obj.str("text").orEmpty(),
                mentions = obj.longList("mentions"),
                highlight = obj.str("highlight"),
                createdAt = obj.lng("created_at") ?: 0L,
                editedAt = obj.lng("edited_at"),
                removed = obj.bool("removed"),
                removedBy = obj.lng("removed_by"),
            )
        }
    }
}

data class TeamMustReadAck(
    val userId: Long,
    val at: Long? = null,
)

data class TeamMustRead(
    val by: Long,
    val at: Long? = null,
    val acks: List<TeamMustReadAck> = emptyList(),
    val audience: Int? = null,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamMustRead? {
            if (obj == null) return null
            val by = obj.lng("by") ?: return null
            val acks = mutableListOf<TeamMustReadAck>()
            (obj.get("acks") as? JsonArray)?.forEach { entry ->
                when {
                    entry.isJsonArray -> {
                        val arr = entry.asJsonArray
                        val uid = arr.getOrNull(0)?.asLongOrNull() ?: return@forEach
                        val at = arr.getOrNull(1)?.asLongOrNull()
                        acks += TeamMustReadAck(uid, at)
                    }
                    entry.isJsonPrimitive && entry.asJsonPrimitive.isNumber -> {
                        acks += TeamMustReadAck(entry.asLong, null)
                    }
                }
            }
            return TeamMustRead(
                by = by,
                at = obj.lng("at"),
                acks = acks,
                audience = obj.lng("audience")?.toInt(),
            )
        }
    }
}

data class TeamStoryState(
    val claimedBy: Long? = null,
    val claimedAt: Long? = null,
    val assignee: Long? = null,
    val assignedBy: Long? = null,
    val assignedAt: Long? = null,
    val due: String? = null,
    val note: String? = null,
    val handed: Boolean = false,
    val assignDoneAt: Long? = null,
    val status: String? = null,
    val statusBy: Long? = null,
    val statusAt: Long? = null,
    val mustRead: TeamMustRead? = null,
    val reactions: Map<String, List<Long>> = emptyMap(),
    val comments: Int = 0,
    val commentThread: List<TeamStoryComment> = emptyList(),
    val commentThreadMore: Boolean = false,
    val privateStory: Boolean = false,
) {
    companion object {
        fun fromJsonString(json: String?): TeamStoryState? {
            if (json.isNullOrBlank()) return null
            val obj =
                try {
                    JsonParser.parseString(json) as? JsonObject
                } catch (_: Exception) {
                    null
                } ?: return null
            return fromJson(obj)
        }

        fun fromJson(obj: JsonObject?): TeamStoryState? {
            if (obj == null || obj.size() == 0) return null
            val reactions = LinkedHashMap<String, List<Long>>()
            (obj.get("reactions") as? JsonObject)?.entrySet()?.forEach { (emoji, el) ->
                val ids = (el as? JsonArray)?.mapNotNull { it.asLongOrNull() }.orEmpty()
                if (ids.isNotEmpty()) reactions[emoji] = ids
            }
            val thread =
                (obj.get("comment_thread") as? JsonArray)
                    ?.mapNotNull { TeamStoryComment.fromJson(it as? JsonObject) }
                    .orEmpty()
            return TeamStoryState(
                claimedBy = obj.lng("claimed_by"),
                claimedAt = obj.lng("claimed_at"),
                assignee = obj.lng("assignee"),
                assignedBy = obj.lng("assigned_by"),
                assignedAt = obj.lng("assigned_at"),
                due = obj.str("due"),
                note = obj.str("note"),
                handed = obj.bool("handed"),
                assignDoneAt = obj.lng("assign_done_at"),
                status = obj.str("status"),
                statusBy = obj.lng("status_by"),
                statusAt = obj.lng("status_at"),
                mustRead = TeamMustRead.fromJson(obj.get("must_read") as? JsonObject),
                reactions = reactions,
                comments = obj.lng("comments")?.toInt() ?: 0,
                commentThread = thread,
                commentThreadMore = obj.bool("comment_thread_more"),
                privateStory = obj.bool("private_story"),
            )
        }
    }
}

data class TeamSavedTag(
    val tag: String,
    val count: Int,
)

data class TeamSavedSummary(
    val total: Int = 0,
    val tags: List<TeamSavedTag> = emptyList(),
    val highlights: Int = 0,
) {
    companion object {
        fun fromJson(obj: JsonObject?): TeamSavedSummary? {
            if (obj == null) return null
            val tags =
                (obj.get("tags") as? JsonArray)
                    ?.mapNotNull { el ->
                        val item = el as? JsonObject ?: return@mapNotNull null
                        val tag = item.str("tag") ?: return@mapNotNull null
                        TeamSavedTag(tag, item.lng("count")?.toInt() ?: 0)
                    }.orEmpty()
            return TeamSavedSummary(
                total = obj.lng("total")?.toInt() ?: 0,
                tags = tags,
                highlights = obj.lng("highlights")?.toInt() ?: 0,
            )
        }
    }
}

data class TeamPresenceEntry(
    val place: String,
    val since: Long,
)

data class TeamNoticeChoices(
    val phone: Boolean = true,
    val browser: Boolean = true,
    val email: Boolean = true,
) {
    companion object {
        val DEFAULTS = TeamNoticeChoices(phone = true, browser = true, email = true)

        fun fromJson(obj: JsonObject?): TeamNoticeChoices {
            if (obj == null) return DEFAULTS
            return TeamNoticeChoices(
                phone = obj.boolOrDefault("phone", true),
                browser = obj.boolOrDefault("browser", true),
                email = obj.boolOrDefault("email", true),
            )
        }
    }
}

object TeamStoryRules {
    /** Matches apps/team/presence.py FADE_SECONDS. */
    const val PRESENCE_FADE_SECONDS = 300L

    val QUICK_REACTIONS = listOf("👍", "👀", "🔥", "✅", "❤️", "😂")

    data class EmojiGroup(
        val id: String,
        @StringRes val labelRes: Int,
        val emojis: List<String>,
    ) {
        fun label(strings: TeamStoryStrings = TeamStoryStrings.ENGLISH): String = strings.string(labelRes)
    }

    val EMOJI_GROUPS =
        listOf(
            EmojiGroup(
                "work",
                R.string.team_story_emoji_group_work,
                listOf("👍", "👎", "👀", "🔥", "✅", "❤️", "🎯", "📌", "⚡", "🚨", "💡", "🔍", "📝", "📰", "📣", "🙌", "👏", "🤔", "😮", "😂", "🙏", "💯", "🚀", "⏰"),
            ),
            EmojiGroup(
                "faces",
                R.string.team_story_emoji_group_faces,
                listOf("😀", "😃", "😄", "😊", "🙂", "😉", "😍", "🤩", "😎", "🤓", "🧐", "🤨", "😕", "😟", "😮", "😲", "😳", "🤯", "😬", "😅", "😢", "😭", "😤", "😴"),
            ),
            EmojiGroup(
                "hands",
                R.string.team_story_emoji_group_hands,
                listOf("👌", "✌️", "🤞", "🤟", "🤘", "🤙", "👈", "👉", "👆", "👇", "☝️", "✋", "🤚", "👋", "🤝", "💪", "✍️", "🫡", "🫶", "🫵"),
            ),
            EmojiGroup(
                "symbols",
                R.string.team_story_emoji_group_symbols,
                listOf("⭐", "🌟", "✨", "💥", "❗", "❓", "⚠️", "🛑", "🟢", "🟡", "🔴", "🔵", "✔️", "❌", "➕", "➖", "💬", "🏷️", "📎", "🔒"),
            ),
        )

    val STATUSES = listOf("new", "in_review", "done", "ignored")

    enum class DueState { DONE, OVERDUE, TODAY, TOMORROW, LATER }

    enum class WordTone { QUIET, ACCENT, FOR_YOU, MUST, OVERDUE, DONE }

    data class RowWord(
        val text: String,
        val tone: WordTone,
        val acked: Boolean = false,
    )

    data class RowCount(
        val emoji: String? = null,
        val isComments: Boolean = false,
        val mentioned: Boolean = false,
        val count: Int,
    )

    data class RowSummary(
        val words: List<RowWord>,
        val counts: List<RowCount>,
        val isIgnored: Boolean,
    )

    data class AssignmentWords(
        val tone: WordTone,
        val dueState: DueState?,
        val short: String,
        val long: String,
    )

    data class MustReadInfo(
        val acked: Boolean,
        val count: Int,
        val total: Int,
        val countWords: String,
        val byName: String,
        val waitingIds: List<Long>,
        val at: Long? = null,
    )

    data class ReactionEntry(
        val emoji: String,
        val userIds: List<Long>,
    )

    data class MentionSegment(
        val isMention: Boolean,
        val text: String,
        val userId: Long? = null,
        val isYou: Boolean = false,
        val isActive: Boolean = false,
    )

    data class MentionQuery(
        val query: String,
        val start: Int,
        val end: Int,
    )

    @StringRes
    fun statusLabelRes(status: String?): Int =
        when (status) {
            "in_review" -> R.string.team_story_status_in_review
            "done" -> R.string.team_story_status_done
            "ignored" -> R.string.team_story_status_ignored
            else -> R.string.team_story_status_new
        }

    @StringRes
    fun statusHintRes(status: String?): Int =
        when (status) {
            "in_review" -> R.string.team_story_status_hint_in_review
            "done" -> R.string.team_story_status_hint_done
            "ignored" -> R.string.team_story_status_hint_ignored
            else -> R.string.team_story_status_hint_new
        }

    fun statusLabel(
        status: String?,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String = strings.string(statusLabelRes(status))

    fun statusHint(
        status: String?,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String = strings.string(statusHintRes(status))

    fun personName(
        userId: Long?,
        members: List<TeamMember>,
        viewerId: Long?,
        formerNames: Map<String, String> = emptyMap(),
        capitalize: Boolean = false,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String {
        if (userId == null) {
            return strings.string(if (capitalize) R.string.team_story_former_teammate_cap else R.string.team_story_former_teammate)
        }
        if (viewerId != null && userId == viewerId) {
            return strings.string(if (capitalize) R.string.team_story_you_cap else R.string.team_story_you)
        }
        members.firstOrNull { it.userId == userId }?.let { return it.username }
        formerNames[userId.toString()]?.takeIf { it.isNotEmpty() }?.let { return it }
        return strings.string(if (capitalize) R.string.team_story_former_teammate_cap else R.string.team_story_former_teammate)
    }

    fun dueState(
        due: String?,
        assignDoneAt: Long?,
        todayYmd: String = LocalDate.now().toString(),
    ): DueState? {
        if (assignDoneAt != null) return DueState.DONE
        val dueDate = parseYmd(due) ?: return null
        val today = parseYmd(todayYmd) ?: return null
        val diff = ChronoUnit.DAYS.between(today, dueDate)
        return when {
            diff < 0 -> DueState.OVERDUE
            diff == 0L -> DueState.TODAY
            diff == 1L -> DueState.TOMORROW
            else -> DueState.LATER
        }
    }

    fun formatDue(
        due: String?,
        todayYmd: String = LocalDate.now().toString(),
        locale: Locale = Locale.getDefault(),
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String {
        if (due.isNullOrBlank()) return ""
        return when (dueState(due, null, todayYmd)) {
            DueState.TODAY -> strings.string(R.string.team_story_due_word_today)
            DueState.TOMORROW -> strings.string(R.string.team_story_due_word_tomorrow)
            else -> {
                val parsed = parseYmd(due) ?: return due
                parsed.format(DateTimeFormatter.ofPattern("MMM d", locale))
            }
        }
    }

    fun claimWords(
        state: TeamStoryState,
        members: List<TeamMember>,
        viewerId: Long?,
        formerNames: Map<String, String> = emptyMap(),
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String? {
        val claimer = state.claimedBy ?: return null
        if (viewerId != null && claimer == viewerId) return strings.string(R.string.team_story_release)
        val name = personName(claimer, members, viewerId, formerNames, strings = strings)
        return strings.string(R.string.team_story_claimed_by, name)
    }

    fun assignmentWords(
        state: TeamStoryState,
        members: List<TeamMember>,
        viewerId: Long?,
        formerNames: Map<String, String> = emptyMap(),
        todayYmd: String = LocalDate.now().toString(),
        locale: Locale = Locale.getDefault(),
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): AssignmentWords? {
        val assignee = state.assignee ?: return null
        val isViewer = viewerId != null && assignee == viewerId
        val byViewer = viewerId != null && state.assignedBy == viewerId
        val assigneeName = personName(assignee, members, viewerId, formerNames, strings = strings)
        val assigneeCap = personName(assignee, members, viewerId, formerNames, capitalize = true, strings = strings)
        val byName = personName(state.assignedBy, members, viewerId, formerNames, strings = strings)
        val ds = dueState(state.due, state.assignDoneAt, todayYmd)

        if (ds == DueState.DONE) {
            val text = strings.string(R.string.team_story_done_by, assigneeName)
            return AssignmentWords(WordTone.DONE, DueState.DONE, text, text)
        }

        if (state.handed) {
            if (isViewer) {
                val text = strings.string(R.string.team_story_sent_to_you, byName)
                return AssignmentWords(WordTone.FOR_YOU, ds, text, text)
            }
            if (byViewer) {
                val text = strings.string(R.string.team_story_sent_to_person, assigneeName)
                return AssignmentWords(WordTone.ACCENT, ds, text, text)
            }
            return AssignmentWords(
                WordTone.ACCENT,
                ds,
                strings.string(R.string.team_story_sent_to_person, assigneeName),
                strings.string(R.string.team_story_sent_by_to, byName, assigneeName),
            )
        }

        if (!state.due.isNullOrEmpty()) {
            val dueText = formatDue(state.due, todayYmd, locale, strings)
            if (ds == DueState.OVERDUE) {
                return AssignmentWords(
                    WordTone.OVERDUE,
                    DueState.OVERDUE,
                    strings.string(R.string.team_story_overdue_since, assigneeCap, dueText),
                    strings.string(R.string.team_story_due_overdue, assigneeCap, dueText),
                )
            }
            val tone =
                when {
                    ds == DueState.TODAY -> WordTone.MUST
                    isViewer -> WordTone.FOR_YOU
                    else -> WordTone.ACCENT
                }
            val text = strings.string(R.string.team_story_due_on, assigneeCap, dueText)
            return AssignmentWords(tone, ds, text, text)
        }

        val text = strings.string(R.string.team_story_assigned_to, assigneeName)
        return AssignmentWords(if (isViewer) WordTone.FOR_YOU else WordTone.ACCENT, null, text, text)
    }

    fun mustReadInfo(
        state: TeamStoryState,
        members: List<TeamMember>,
        viewerId: Long?,
        formerNames: Map<String, String> = emptyMap(),
        siteViewerIds: List<Long>? = null,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): MustReadInfo? {
        val mr = state.mustRead ?: return null
        val ackIds = mr.acks.map { it.userId }.toSet()
        val acked = viewerId != null && viewerId in ackIds
        val baseTotal = mr.audience ?: siteViewerIds?.size ?: members.size
        val total = maxOf(baseTotal, ackIds.size)
        val audience = siteViewerIds ?: members.map { it.userId }
        val waiting = audience.filter { it !in ackIds }
        val byName = personName(mr.by, members, viewerId, formerNames, strings = strings)
        return MustReadInfo(
            acked = acked,
            count = ackIds.size,
            total = total,
            countWords = strings.string(R.string.team_story_must_read_count, ackIds.size, total),
            byName = byName,
            waitingIds = waiting,
            at = mr.at,
        )
    }

    fun sortedReactions(state: TeamStoryState): List<ReactionEntry> =
        state.reactions
            .filterValues { it.isNotEmpty() }
            .map { (emoji, users) -> ReactionEntry(emoji, users) }
            .sortedWith(compareByDescending<ReactionEntry> { it.userIds.size }.thenBy { it.emoji })

    /** S10 Quiet Stream: collapses the comment thread + composer into one line when 0 comments exist. */
    fun hasCommentsToStream(state: TeamStoryState): Boolean =
        state.comments > 0 || state.commentThreadMore || state.commentThread.any { !it.removed }

    /** Folder (or team) label used in S10's collapsed "Comment for <folder>…" line. */
    fun commentFolderLabel(
        team: TeamState,
        feedId: String?,
    ): String? =
        feedId?.let { team.foldersHolding(it).firstOrNull()?.title?.takeIf(String::isNotBlank) }
            ?: team.teamName.takeIf(String::isNotBlank)

    fun threadMentionsViewer(
        state: TeamStoryState,
        viewerId: Long?,
    ): Boolean = viewerId != null && state.commentThread.any { !it.removed && viewerId in it.mentions }

    fun rowSummary(
        state: TeamStoryState?,
        members: List<TeamMember>,
        viewerId: Long?,
        formerNames: Map<String, String> = emptyMap(),
        todayYmd: String = LocalDate.now().toString(),
        inForYou: Boolean = false,
        locale: Locale = Locale.getDefault(),
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): RowSummary? {
        if (state == null) return null
        val words = mutableListOf<RowWord>()

        mustReadInfo(state, members, viewerId, formerNames, strings = strings)?.let { mr ->
            words +=
                RowWord(
                    text = strings.string(if (mr.acked) R.string.team_story_must_read_acked else R.string.team_story_must_read),
                    tone = if (mr.acked) WordTone.QUIET else WordTone.MUST,
                    acked = mr.acked,
                )
        }

        val assign = assignmentWords(state, members, viewerId, formerNames, todayYmd, locale, strings)
        if (assign != null && assign.tone == WordTone.FOR_YOU && !inForYou) {
            words += RowWord(assign.short, WordTone.FOR_YOU)
        }

        claimWords(state, members, viewerId, formerNames, strings)?.let { claim ->
            words += RowWord(claim, WordTone.ACCENT)
        }

        if (assign != null && assign.tone != WordTone.FOR_YOU) {
            words += RowWord(assign.short, assign.tone)
        }

        val doneTwice = assign?.dueState == DueState.DONE && state.status == "done"
        if (!state.status.isNullOrEmpty() && state.status != "new" && !doneTwice) {
            val tone =
                when (state.status) {
                    "done" -> WordTone.DONE
                    "in_review" -> WordTone.ACCENT
                    else -> WordTone.QUIET
                }
            words += RowWord(statusLabel(state.status, strings), tone)
        }

        val counts =
            sortedReactions(state)
                .map { RowCount(emoji = it.emoji, count = it.userIds.size) }
                .toMutableList()
        if (state.comments > 0) {
            counts +=
                RowCount(
                    isComments = true,
                    mentioned = threadMentionsViewer(state, viewerId),
                    count = state.comments,
                )
        }

        if (words.isEmpty() && counts.isEmpty() && state.status != "ignored") return null
        return RowSummary(words, counts, state.status == "ignored")
    }

    private val MENTION_REGEX = Regex("(^|[\\s(\\[{\".,;:!?])(@([A-Za-z0-9_.-]+))")
    private val ACTIVE_MENTION_REGEX = Regex("(^|[\\s(\\[{\"'])@([A-Za-z0-9_.-]*)$")

    fun parseMentions(
        text: String,
        members: List<TeamMember>,
        viewerId: Long?,
    ): List<MentionSegment> {
        if (text.isEmpty()) return emptyList()
        val byLower = members.associateBy { it.username.lowercase(Locale.ROOT) }
        val result = mutableListOf<MentionSegment>()
        var last = 0
        for (match in MENTION_REGEX.findAll(text)) {
            val prefixLen = match.groupValues[1].length
            val tokenStart = match.range.first + prefixLen
            val rawName = match.groupValues[3]
            val trimmed = rawName.trimEnd { it in ".,;:!?" }
            val trailing = rawName.substring(trimmed.length)

            if (tokenStart > last) {
                result += MentionSegment(isMention = false, text = text.substring(last, tokenStart))
            }
            if (trimmed.isEmpty()) {
                result += MentionSegment(isMention = false, text = match.groupValues[2])
            } else {
                val found = byLower[trimmed.lowercase(Locale.ROOT)]
                result +=
                    MentionSegment(
                        isMention = true,
                        text = "@$trimmed",
                        userId = found?.userId,
                        isYou = found != null && found.userId == viewerId,
                        isActive = found != null,
                    )
                if (trailing.isNotEmpty()) {
                    result += MentionSegment(isMention = false, text = trailing)
                }
            }
            last = match.range.last + 1
        }
        if (last < text.length) {
            result += MentionSegment(isMention = false, text = text.substring(last))
        }
        return result
    }

    fun extractMentionIds(
        text: String,
        offeredMembers: List<TeamMember>,
        viewerId: Long?,
    ): List<Long> =
        parseMentions(text, offeredMembers, viewerId)
            .filter { it.isMention && it.userId != null }
            .mapNotNull { it.userId }
            .distinct()

    fun activeMentionQuery(
        text: String,
        cursorOffset: Int = text.length,
    ): MentionQuery? {
        val pos = cursorOffset.coerceIn(0, text.length)
        val before = text.substring(0, pos)
        val match = ACTIVE_MENTION_REGEX.find(before) ?: return null
        val query = match.groupValues[2]
        return MentionQuery(query = query, start = pos - query.length - 1, end = pos)
    }

    fun mergeComment(
        comment: TeamStoryComment,
        thread: List<TeamStoryComment>,
    ): List<TeamStoryComment> {
        val list = thread.toMutableList()
        val existingIdx = list.indexOfFirst { it.id == comment.id }
        if (existingIdx >= 0) {
            list[existingIdx] = comment
            return list
        }
        list += comment
        list.sortWith(compareBy<TeamStoryComment> { it.createdAt }.thenBy { it.id })
        return list
    }

    /**
     * Merges an incoming team_story JSON update onto [existingJson], preserving the stored
     * comment_thread and comment_thread_more when the incoming payload omits comment_thread
     * (e.g. action responses and team:story realtime messages). Optionally merges a single
     * returned [commentJson] (for comment add/edit/delete endpoints) into the thread while
     * keeping the incoming payload's comments count when present.
     */
    fun mergeTeamStoryJson(
        existingJson: String?,
        incomingJson: String?,
        commentJson: String? = null,
    ): String? {
        val incomingObj =
            try {
                incomingJson?.takeIf { it.isNotBlank() }?.let { JsonParser.parseString(it) as? JsonObject }
            } catch (_: Exception) {
                null
            }
        if (incomingObj == null) {
            return if (!commentJson.isNullOrBlank()) {
                mergeCommentIntoJson(existingJson, commentJson)
            } else {
                incomingJson
            }
        }
        val existingObj =
            try {
                existingJson?.takeIf { it.isNotBlank() }?.let { JsonParser.parseString(it) as? JsonObject }
            } catch (_: Exception) {
                null
            }
        val incomingThread = incomingObj.get("comment_thread")
        if ((incomingThread == null || incomingThread.isJsonNull) && existingObj != null) {
            val existingThread = existingObj.get("comment_thread") as? JsonArray
            if (existingThread != null) {
                incomingObj.add("comment_thread", existingThread.deepCopy())
                if (!incomingObj.has("comment_thread_more") && existingObj.bool("comment_thread_more")) {
                    incomingObj.addProperty("comment_thread_more", true)
                }
            }
        }
        if (!commentJson.isNullOrBlank()) {
            val commentObj =
                try {
                    JsonParser.parseString(commentJson) as? JsonObject
                } catch (_: Exception) {
                    null
                }
            val comment = TeamStoryComment.fromJson(commentObj)
            if (comment != null) {
                val currentThread =
                    (incomingObj.get("comment_thread") as? JsonArray)
                        ?.mapNotNull { TeamStoryComment.fromJson(it as? JsonObject) }
                        .orEmpty()
                val hadIt = currentThread.any { it.id == comment.id }
                val merged = mergeComment(comment, currentThread)
                val newArr = JsonArray()
                merged.forEach { newArr.add(it.toJsonObject()) }
                incomingObj.add("comment_thread", newArr)
                if (!incomingObj.has("comments")) {
                    val prevCount = currentThread.count { !it.removed }
                    val nextCount =
                        when {
                            !hadIt && !comment.removed -> prevCount + 1
                            comment.removed && hadIt -> maxOf(0, prevCount - 1)
                            else -> prevCount
                        }
                    incomingObj.addProperty("comments", nextCount)
                }
            }
        }
        return incomingObj.toString()
    }

    /** Builds the GET /team/stories/comments request, passing `before` set to the oldest loaded comment id. */
    fun earlierCommentsRequest(
        storyHash: String,
        existingState: TeamStoryState?,
    ): TeamRequests.Request {
        val params = mutableListOf("story_hash" to storyHash)
        val oldestId = existingState?.commentThread?.firstOrNull()?.id?.takeIf { it.isNotBlank() }
        if (oldestId != null) {
            params += "before" to oldestId
        }
        return TeamRequests.Request("/team/stories/comments", params, post = false)
    }

    /**
     * Prepends a page of earlier comments onto the existing stored comment_thread (deduplicating by id),
     * updates comment_thread_more, and leaves the total `comments` count untouched.
     */
    fun prependCommentsIntoJson(
        existingJson: String?,
        olderPage: JsonArray,
        hasMore: Boolean,
    ): String {
        val root =
            try {
                existingJson?.takeIf { it.isNotBlank() }?.let { JsonParser.parseString(it) as? JsonObject }
            } catch (_: Exception) {
                null
            } ?: JsonObject()
        val existingThread =
            (root.get("comment_thread") as? JsonArray)
                ?.mapNotNull { TeamStoryComment.fromJson(it as? JsonObject) }
                .orEmpty()
        val olderComments =
            olderPage.mapNotNull { TeamStoryComment.fromJson(it as? JsonObject) }
        val seenIds = LinkedHashSet<String>()
        val combined = mutableListOf<TeamStoryComment>()
        olderComments.forEach { comment ->
            if (seenIds.add(comment.id)) combined += comment
        }
        existingThread.forEach { comment ->
            if (seenIds.add(comment.id)) combined += comment
        }
        val newArr = JsonArray()
        combined.forEach { newArr.add(it.toJsonObject()) }
        root.add("comment_thread", newArr)
        root.addProperty("comment_thread_more", hasMore)
        return root.toString()
    }

    /**
     * Builds the /reader/mark_story_as_starred request for editing a team note, preserving the story's
     * existing user_tags and highlights so saving a note never wipes them on the server.
     */
    fun saveNoteRequest(
        storyHash: String,
        feedId: String?,
        note: String,
        userTags: Array<String>?,
        highlights: Array<String>?,
    ): TeamRequests.Request {
        val params =
            mutableListOf(
                "story_id" to storyHash,
                "feed_id" to feedId.orEmpty(),
                "user_notes" to note,
            )
        userTags.orEmpty().forEach { tag ->
            if (tag.isNotEmpty()) params += "user_tags[]" to tag
        }
        highlights.orEmpty().forEach { highlight ->
            if (highlight.isNotEmpty()) params += "highlights[]" to highlight
        }
        return TeamRequests.Request(
            path = "/reader/mark_story_as_starred",
            params = params,
            post = true,
        )
    }

    /** Merges a single comment JSON into a stored team_story JSON string, updating comment_thread and comment count. */
    fun mergeCommentIntoJson(
        existingJson: String?,
        commentJson: String,
    ): String? {
        val commentObj =
            try {
                JsonParser.parseString(commentJson) as? JsonObject
            } catch (_: Exception) {
                null
            } ?: return null
        val comment = TeamStoryComment.fromJson(commentObj) ?: return null
        val root =
            try {
                existingJson?.takeIf { it.isNotBlank() }?.let { JsonParser.parseString(it) as? JsonObject }
            } catch (_: Exception) {
                null
            } ?: JsonObject()
        val currentThread =
            (root.get("comment_thread") as? JsonArray)
                ?.mapNotNull { TeamStoryComment.fromJson(it as? JsonObject) }
                .orEmpty()
        val hadIt = currentThread.any { it.id == comment.id }
        val merged = mergeComment(comment, currentThread)
        val newArr = JsonArray()
        merged.forEach { newArr.add(it.toJsonObject()) }
        root.add("comment_thread", newArr)
        val prevCount = root.lng("comments")?.toInt() ?: currentThread.count { !it.removed }
        val nextCount =
            when {
                !hadIt && !comment.removed -> prevCount + 1
                comment.removed && hadIt -> maxOf(0, prevCount - 1)
                else -> prevCount
            }
        root.addProperty("comments", nextCount)
        return root.toString()
    }

    fun presenceForFolder(
        folderId: Long?,
        presence: Map<Long, TeamPresenceEntry>,
        viewerId: Long?,
        nowSeconds: Long = System.currentTimeMillis() / 1000L,
        readMode: String? = null,
    ): List<Long> {
        if (folderId == null || readMode == TeamState.MODE_PERSONAL) return emptyList()
        val target = "folder:$folderId"
        val cutoff = nowSeconds - PRESENCE_FADE_SECONDS
        return presence.entries
            .filter { (uid, entry) -> uid != viewerId && entry.place == target && entry.since >= cutoff }
            .sortedWith(compareBy<Map.Entry<Long, TeamPresenceEntry>> { it.value.since }.thenBy { it.key })
            .map { it.key }
    }

    fun presenceLineText(
        userIds: List<Long>,
        members: List<TeamMember>,
        folderName: String? = null,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String {
        if (userIds.isEmpty()) return ""
        val fallback = strings.string(R.string.team_story_presence_someone)
        val names = userIds.map { uid -> members.firstOrNull { it.userId == uid }?.username ?: fallback }
        val joined = strings.joinNames(names)
        return if (!folderName.isNullOrEmpty()) {
            strings.plural(R.plurals.team_story_presence_reading_folder, names.size, joined, folderName)
        } else {
            strings.plural(R.plurals.team_story_presence_reading_this_folder, names.size, joined)
        }
    }

    fun whileAwayEmptyText(
        sinceLabel: String,
        totalReads: Int,
        strings: TeamStoryStrings = TeamStoryStrings.ENGLISH,
    ): String =
        if (totalReads > 0) {
            strings.plural(R.plurals.team_while_away_empty_reads, totalReads, sinceLabel, totalReads)
        } else {
            strings.string(R.string.team_while_away_empty_none, sinceLabel)
        }

    private fun parseYmd(ymd: String?): LocalDate? {
        if (ymd.isNullOrBlank()) return null
        return try {
            LocalDate.parse(ymd)
        } catch (_: Exception) {
            null
        }
    }
}

private fun JsonObject.str(key: String): String? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.takeIf { it.isNotEmpty() }

private fun JsonObject.lng(key: String): Long? =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asLong

private fun JsonObject.bool(key: String): Boolean =
    get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: false

private fun JsonObject.boolOrDefault(
    key: String,
    default: Boolean,
): Boolean = get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean ?: default

private fun JsonObject.longList(key: String): List<Long> =
    (get(key) as? JsonArray)?.mapNotNull { it.asLongOrNull() }.orEmpty()

private fun com.google.gson.JsonElement.asLongOrNull(): Long? =
    takeIf { isJsonPrimitive && asJsonPrimitive.isNumber }?.asLong

private fun JsonArray.getOrNull(index: Int) = if (index in 0 until size()) get(index) else null
