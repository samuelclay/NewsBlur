package com.newsblur.team

import com.google.gson.JsonElement
import com.google.gson.JsonObject

/**
 * TeamPersonalEmail.kt: the personal email a team that requires single sign-on asks its teammates for, so a password
 * reset, or a closed account's sites, can reach them once they leave (the contract's "A personal email, and a closed
 * account's sites", apps/team/sso_recovery.py). The line that shows it follows the web's Account row
 * (media/js/newsblur/common/team_security.js personal_email_view, where 'row') and iOS's TeamPersonalEmail.swift, and
 * is drawn from GET /team/sso/personal_email alone, in two places that share one holder (TeamPersonalEmailSource.kt):
 * the team dialog's Members tab (TeamPersonalEmailViews.kt) and Settings' Account section (compose/SettingsScreen.kt).
 * The server's sentences are shown as it sent them: the ask, each answer's and each refusal's.
 */
object TeamPersonalEmail {
    const val READ_PATH = "/team/sso/personal_email"
    const val ADD_PATH = "/team/sso/personal_email/add"
    const val REMOVE_PATH = "/team/sso/personal_email/remove"

    /** What the read, and every answer to a change, says of the account's personal email. */
    data class State(
        // The account holds a seat on a team that requires single sign-on now and is asked for one.
        val asked: Boolean,
        // The server's sentence asking for one, null when not asked.
        val message: String?,
        // The confirmed address, null when none is confirmed.
        val email: String?,
        // An address waiting for its link, null when none is.
        val pending: String?,
    )

    /** The personal_email object of an answer, or null for anything else (a failed read draws nothing). */
    fun state(json: JsonElement?): State? {
        val state = json?.takeIf { it.isJsonObject }?.asJsonObject ?: return null
        val confirmed = state.flag("confirmed")
        return State(
            asked = state.flag("asked"),
            message = state.text("message"),
            email = if (confirmed) state.text("email") else null,
            pending = state.text("pending_email"),
        )
    }

    /** The server's sentence from the last answer to a change, with the waiting address that answer left, if any. */
    data class Notice(
        val message: String,
        val email: String?,
    )

    /** One line the personal email says: the server's sentence as sent, or one of the app's own about an address. */
    sealed interface Saying {
        data class Server(
            val message: String,
        ) : Saying

        /** The address waiting for its link (team_personal_email_waiting). */
        data class Waiting(
            val email: String,
        ) : Saying

        /** The confirmed address, which keeps working while a new one waits (team_personal_email_stays). */
        data class Stays(
            val email: String,
        ) : Saying
    }

    /**
     * What the line shows: the server's ask over the field while no address is confirmed, the lines it says now, the
     * confirmed address on its own, the email field with Add, the waiting address Send again sends, and whether "Use a
     * different address", Change, Remove and Cancel show.
     */
    data class Shown(
        val hint: String? = null,
        val lines: List<Saying> = emptyList(),
        val address: String? = null,
        val field: Boolean = false,
        val sendAgain: String? = null,
        val otherAddress: Boolean = false,
        val change: Boolean = false,
        val remove: Boolean = false,
        val cancel: Boolean = false,
    )

    /**
     * What the line shows (team_security.js personal_email_view, where 'row'), or null when nothing does: a read that
     * failed or hasn't come, or an account that isn't asked, holds no address and has had no answer to show. editing is
     * true once Change or "Use a different address" opened the field. Someone not asked can't add an address (the server
     * refuses it, not_asked), so they get Remove alone.
     */
    fun shown(
        state: State?,
        editing: Boolean,
        notice: Notice?,
    ): Shown? {
        state ?: return null
        val email = state.email
        val pending = state.pending
        if (!state.asked && email == null && pending == null && notice == null) return null
        val lines = mutableListOf<Saying>()
        // TeamPersonalEmail.kt: the server's sentence about the address now waiting says what the waiting line would, and
        // more exactly, so it takes that line's place; any other sentence (a removal) comes first.
        val aboutPending = notice != null && pending != null && notice.email == pending
        if (notice != null && !aboutPending) lines += Saying.Server(notice.message)
        if (pending != null && !editing) {
            lines += if (aboutPending && notice != null) Saying.Server(notice.message) else Saying.Waiting(pending)
            if (email != null) lines += Saying.Stays(email)
            return Shown(
                lines = lines,
                sendAgain = pending.takeIf { state.asked },
                otherAddress = state.asked,
                remove = !state.asked || email != null,
            )
        }
        if (email != null && !editing) return Shown(lines = lines, address = email, change = state.asked, remove = true)
        if (!state.asked) return Shown(lines = lines)
        if (email != null) lines += Saying.Stays(email)
        return Shown(
            hint = if (email == null) state.message else null,
            lines = lines,
            field = true,
            cancel = editing && (email != null || pending != null),
        )
    }

    fun read(): TeamRequests.Request = TeamRequests.Request(READ_PATH, emptyList(), post = false)

    /**
     * What Add sends: the address typed, trimmed, and nothing else, or null for an empty field, which sends nothing. The
     * server checks the address. Sent once: each send mails a link and counts toward the server's 3 a day.
     */
    fun add(typed: String): TeamRequests.Request? {
        val email = typed.trim()
        return if (email.isEmpty()) null else TeamRequests.Request(ADD_PATH, listOf("email" to email), retry = false)
    }

    /** What Send again sends: the waiting address exactly as the server sent it, never what the field holds. */
    fun sendAgain(state: State?): TeamRequests.Request? {
        val pending = state?.takeIf { it.asked }?.pending ?: return null
        return TeamRequests.Request(ADD_PATH, listOf("email" to pending), retry = false)
    }

    fun remove(): TeamRequests.Request = TeamRequests.Request(REMOVE_PATH, emptyList(), retry = false)

    /** What an answer to Add, Send again or Remove says. */
    sealed interface Answer {
        /** The personal email as it is now, with the server's sentence. */
        data class Done(
            val state: State,
            val notice: Notice?,
        ) : Answer

        /** The refusal's sentence as sent, or null when no answer came, which the app words (team_menu_refused). */
        data class Refused(
            val message: String?,
        ) : Answer
    }

    fun answer(answer: TeamApi.Answer): Answer {
        val body = answer.body
        val fresh = state(body?.get("personal_email"))
        if (answer.code == 1 && fresh != null) {
            val notice = body?.text("message")?.let { Notice(it, fresh.pending) }
            return Answer.Done(fresh, notice)
        }
        if (answer.code == -1) return Answer.Refused(body?.text("message"))
        return Answer.Refused(null)
    }

    /** The read's answer: the state, or null for a failed read, which draws nothing. */
    fun readAnswer(answer: TeamApi.Answer): State? = if (answer.code == 1) state(answer.body?.get("personal_email")) else null

    private fun JsonObject.text(key: String): String? =
        get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isString }?.asString?.takeIf { it.isNotBlank() }

    private fun JsonObject.flag(key: String): Boolean =
        get(key)?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }?.asBoolean == true
}
