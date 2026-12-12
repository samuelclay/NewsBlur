package com.newsblur.team

import com.google.gson.JsonArray
import com.google.gson.JsonObject

/**
 * TeamActivityLog.kt: the team dialog's Activity tab as it was read (apps/team/views.py activity), the pages shown,
 * and which read is the newest. What the log holds depends on who reads it: the owner and managers get every entry, a
 * member only the bulk marks (apps/team/reads.py as_seen_by_member). So the entries are kept for one team and role.
 * When GET /team/ answers with another team or role, everything read before is dropped, and so is any page still on its
 * way, and the log is read again. Every other answer of GET /team/ marks the log to be read again (a teammate's mark,
 * a pull to refresh, the dialog coming back), and so does showing the tab. A read that fails is offered again for its
 * own page, so a failed refresh of the first page is tried again as the first page, never skipped past.
 *
 * What the last Undo of the team's reorganization answered belongs to the team and role it was asked for: once it was
 * undone, what that undo put back and left shows over the entries (reorganizeOutcome) and its entry offers Undo no more;
 * once it was refused, or its answer was lost, a note says so under its entry (reorganizeNotes, one for each
 * reorganization, since a read can show a newer one while an older one's Undo is out). The outcome lasts until another
 * Undo is sent, a note until another Undo of its own reorganization is sent, and both go with everything else for
 * another team or role. The question Undo asks first (reorganizeAsking) opens and closes without touching either, so a
 * read that shows a lost Undo went through still settles it; an answer closes only its own reorganization's question.
 */
data class TeamActivityLog(
    val entries: List<TeamActivityEntry> = emptyList(),
    val page: Int = 0,
    val hasMore: Boolean = false,
    val loading: Boolean = false,
    val error: String? = null,
    // TeamActivityLog.kt: the page whose read failed, offered again under the entries.
    val failedPage: Int? = null,
    val stale: Boolean = true,
    // TeamActivityLog.kt: the team and role the entries were read for, and the newest read's number.
    val readFor: Pair<Long, String>? = null,
    val read: Int = 0,
    val reorganizeOutcome: TeamReorganizeOutcome? = null,
    val reorganizeNotes: Map<Long, TeamReorganizeNote> = emptyMap(),
    // TeamActivityLog.kt: the reorganization whose Undo question is open, asked in place under its entry.
    val reorganizeAsking: Long? = null,
    // TeamActivityLog.kt: the feed list is to be read again, once, since a read showed that an Undo whose answer was
    // lost went through and changed the team's folders (feedsRead).
    val feedsToRead: Boolean = false,
) {
    /** The log after GET /team/ answered with this team. */
    fun afterTeam(team: TeamPayload): TeamActivityLog {
        val reader = team.id to team.role
        if (readFor != null && readFor != reader) return TeamActivityLog(readFor = reader, read = read + 1)
        return copy(stale = true, readFor = reader)
    }

    /** The log when the tab is shown again: read anew, as a teammate may have marked sites since. */
    fun shown(): TeamActivityLog = copy(stale = true)

    /**
     * Starts reading a page, or null when nothing should be sent: Show more while a read is out. Page 1 always starts
     * a read of its own, and an older read still out is dropped when it answers (answered).
     */
    fun begin(page: Int): TeamActivityLog? {
        if (loading && page != 1) return null
        return copy(loading = true, error = null, failedPage = null, stale = if (page == 1) false else stale, read = read + 1)
    }

    /**
     * The log after a read answered: loaded is the page, or null with the error to show. An answer to a read that a
     * newer one, or a change of team or role, has replaced since is dropped. Show more leaves out entries already shown.
     * Entries that show the undo of a reorganization whose Undo lost its answer settle it (lostUndoSettled).
     */
    fun answered(
        read: Int,
        page: Int,
        loaded: TeamActivityPage?,
        error: String?,
    ): TeamActivityLog {
        if (read != this.read) return this
        if (loaded == null) return copy(loading = false, error = error, failedPage = page)
        val shown = entries.map { it.id }.toSet()
        return copy(
            loading = false,
            page = page,
            entries = if (page == 1) loaded.activities else entries + loaded.activities.filter { it.id !in shown },
            hasMore = loaded.hasMore,
        ).lostUndoSettled()
    }

    /**
     * Undo of that reorganization was pressed: its question opens. What the last answer said stays, under the entry and
     * in the question, until another Undo is sent (reorganizeSent).
     */
    fun reorganizeAsked(reorganizationId: Long): TeamActivityLog = copy(reorganizeAsking = reorganizationId)

    /** The question closed without sending (Cancel, back, another tab or question): what the last answer said stays. */
    fun reorganizeAskClosed(): TeamActivityLog = copy(reorganizeAsking = null)

    /** The note under that reorganization's entry: its last Undo refused, or its answer lost; null when there is none. */
    fun reorganizeNote(reorganizationId: Long): TeamReorganizeNote? = reorganizeNotes[reorganizationId]

    /**
     * Undo of that reorganization is sent: what the last Undo answered over the log goes, and so does that
     * reorganization's own note; another's stays. The question stays while it is out.
     */
    fun reorganizeSent(reorganizationId: Long): TeamActivityLog =
        copy(reorganizeOutcome = null, reorganizeNotes = reorganizeNotes - reorganizationId)

    /**
     * The log after Undo of the team's reorganization answered, asked by the team and role in askedFor. An answer for
     * another team or role than the log's now changes nothing, and the log itself is given back. Undone: what it put back
     * and left shows, and its entry offers Undo no more, even before the log is read again or when that read fails.
     * Refused or lost: a note says so under its entry. Either way its question closes. What belongs to another
     * reorganization, such as a newer one a read showed while this Undo was out, stays as it is: its open question, its
     * note and its entry.
     */
    fun reorganizeAnswered(
        askedFor: Pair<Long, String>,
        reorganizationId: Long,
        undo: TeamReorganizeUndo,
    ): TeamActivityLog {
        if (askedFor != readFor) return this
        val closed = if (reorganizeAsking == reorganizationId) copy(reorganizeAsking = null) else this
        val others = reorganizeNotes - reorganizationId
        return when (undo) {
            is TeamReorganizeUndo.Undone ->
                closed.copy(
                    reorganizeOutcome = undo.outcome,
                    reorganizeNotes = others,
                    entries =
                        entries.map { entry ->
                            if (TeamActivityText.reorganizationId(entry) == reorganizationId) {
                                entry.copy(undoable = false, undoUntil = null)
                            } else {
                                entry
                            }
                        },
                )
            is TeamReorganizeUndo.Refused -> {
                val note = TeamReorganizeNote(reorganizationId, undo.message, lost = false)
                closed.copy(reorganizeNotes = others + (reorganizationId to note))
            }
            TeamReorganizeUndo.NoAnswer -> {
                val note = TeamReorganizeNote(reorganizationId, null, lost = true)
                closed.copy(reorganizeNotes = others + (reorganizationId to note))
            }
        }
    }

    /** The feed list was asked to be read again (feedsToRead). */
    fun feedsRead(): TeamActivityLog = copy(feedsToRead = false)

    // TeamActivityLog.kt: an Undo whose answer was lost went through once the entries show that reorganization undone
    // (TeamActivityText.showsReorganizationUndone): its note goes and the feed list is read again, as after an answer
    // that came. A refusal stays as the server said it.
    private fun lostUndoSettled(): TeamActivityLog {
        val settled =
            reorganizeNotes.values
                .filter { it.lost && TeamActivityText.showsReorganizationUndone(entries, it.reorganizationId) }
                .map { it.reorganizationId }
        if (settled.isEmpty()) return this
        return copy(reorganizeNotes = reorganizeNotes - settled.toSet(), feedsToRead = true)
    }

    /** The page the button under the entries reads: the one whose read failed, again, or the next while there is one. */
    data class NextRead(
        val page: Int,
        val retry: Boolean,
    )

    fun nextRead(): NextRead? =
        when {
            failedPage != null -> NextRead(failedPage, retry = true)
            hasMore -> NextRead(page + 1, retry = false)
            else -> null
        }
}

/**
 * TeamActivityLog.kt: what an undo of the team's reorganization put back and left (POST /team/undo_reorganize,
 * apps/team/reorganize.py): how many folders and sites went back, how many of those went back over a teammate's later
 * change, how many were left, how many were left for each reason (left_items), and the titles of folders that came back
 * numbered because their old title is taken now (renamed).
 */
data class TeamReorganizeOutcome(
    val putBack: Int = 0,
    val replaced: Int = 0,
    val left: Int = 0,
    val leftFor: Map<String, Int> = emptyMap(),
    val renamed: List<String> = emptyList(),
) {
    companion object {
        fun from(body: JsonObject?): TeamReorganizeOutcome {
            fun count(key: String) = body?.get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isNumber }?.asInt ?: 0

            fun objects(key: String) =
                (body?.get(key) as? JsonArray)
                    ?.mapNotNull { it.takeIf { item -> item.isJsonObject }?.asJsonObject }
                    .orEmpty()

            fun JsonObject.text(key: String) = get(key)?.takeIf { it.isJsonPrimitive }?.asString
            return TeamReorganizeOutcome(
                putBack = count("put_back"),
                replaced = count("replaced"),
                left = count("left"),
                leftFor = objects("left_items").mapNotNull { it.text("reason") }.groupingBy { it }.eachCount(),
                renamed = objects("renamed").mapNotNull { it.text("title")?.takeIf { title -> title.isNotEmpty() } },
            )
        }
    }
}

/**
 * TeamActivityLog.kt: what Undo of the team's reorganization says under its entry when it wasn't known to be undone:
 * refused, with the server's sentence (message, null when it sent none), or lost, when no answer came.
 */
data class TeamReorganizeNote(
    val reorganizationId: Long,
    val message: String?,
    val lost: Boolean,
)

/** TeamActivityLog.kt: what Undo of the team's reorganization came to (POST /team/undo_reorganize). */
sealed interface TeamReorganizeUndo {
    data class Undone(
        val outcome: TeamReorganizeOutcome,
    ) : TeamReorganizeUndo

    /** Refused, with the server's sentence in the reader's language (every team undo refusal carries one), or null. */
    data class Refused(
        val message: String?,
    ) : TeamReorganizeUndo

    /**
     * No answer came, so nothing is known to have changed and Undo stays to be pressed again, until a read of the log
     * shows it went through (TeamActivityLog.answered).
     */
    data object NoAnswer : TeamReorganizeUndo

    companion object {
        fun from(answer: TeamApi.Answer): TeamReorganizeUndo =
            when {
                answer.code == null -> NoAnswer
                answer.ok -> Undone(TeamReorganizeOutcome.from(answer.body))
                else -> Refused(answer.message?.takeIf { it.isNotBlank() })
            }
    }
}
