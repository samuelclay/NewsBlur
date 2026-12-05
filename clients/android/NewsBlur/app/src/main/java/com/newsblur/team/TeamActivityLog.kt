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
 * reorganizeOutcome is what the last Undo of the team's reorganization answered, shown over the entries until another
 * is sent, and dropped with everything else for another team or role.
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
        )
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

/** TeamActivityLog.kt: what Undo of the team's reorganization came to (POST /team/undo_reorganize). */
sealed interface TeamReorganizeUndo {
    data class Undone(
        val outcome: TeamReorganizeOutcome,
    ) : TeamReorganizeUndo

    /** Refused, with the server's sentence in the reader's language (every team undo refusal carries one), or null. */
    data class Refused(
        val message: String?,
    ) : TeamReorganizeUndo

    /** No answer came, so nothing is known to have changed and Undo stays to be pressed again. */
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
