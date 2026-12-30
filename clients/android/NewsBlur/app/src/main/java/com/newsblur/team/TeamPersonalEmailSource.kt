package com.newsblur.team

import android.content.Context
import com.newsblur.preference.PrefsRepo
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * TeamPersonalEmailSource.kt: the personal email line's state for the signed in account (TeamPersonalEmail.kt), held
 * once for both places that draw it, the team dialog's Members tab and Settings' Account section (shared), so a change
 * made in one is what the other shows the next time it is drawn. A place reads GET /team/sso/personal_email when it
 * opens for an account on a team (shownIn), never at launch; a failed read draws nothing. Add, Send again and Remove go
 * through send, which draws only the newest request's answer, so an answer that comes after a later request (another
 * change, or the other place opening) is never drawn over it. Remove asks first, in place. The holder outlives the
 * screens, in its own scope, so a rotation keeps what was typed and the answer a request still waits for.
 */
class TeamPersonalEmailSource(
    private val scope: CoroutineScope,
    private val send: suspend (TeamRequests.Request) -> TeamApi.Answer,
) {
    enum class Sending { ADD, AGAIN, REMOVE }

    /** A change's refusal, in the server's words, or null when no answer came, which the app words (team_menu_refused). */
    data class Refusal(
        val message: String?,
    )

    /** What a place draws: the line, the change out, the question asked in place, the refusal, and what was typed. */
    data class View(
        val shown: TeamPersonalEmail.Shown,
        val sending: Sending?,
        val askingRemove: Boolean,
        val refusal: Refusal?,
        val draft: String,
    )

    var state: TeamPersonalEmail.State? = null
        private set
    private var editing = false
    private var notice: TeamPersonalEmail.Notice? = null
    private var refusal: Refusal? = null
    private var sending: Sending? = null
    private var askingRemove = false

    // TeamPersonalEmailSource.kt: the read out, by its request number, or 0 for none.
    private var reading = 0

    /** What the field holds. A place sets it as it is typed, which redraws nothing. */
    var draft = ""

    // TeamPersonalEmailSource.kt: moves on with every request, so only the newest one's answer is drawn.
    private var newest = 0
    private val watchers = mutableListOf<() -> Unit>()

    /** A place drawing the line: told after every change it didn't make itself, until the returned function is called. */
    fun watch(watcher: () -> Unit): () -> Unit {
        watchers += watcher
        return { watchers -= watcher }
    }

    private fun changed() = watchers.toList().forEach { it() }

    /**
     * A place showing the line for an account on a team, or on none (onTeam false: nothing is sent and nothing drawn).
     * opening is a place that opened: what the line was doing is let go and the server is read again. A place made again
     * (a rotation, any configuration change, the process coming back) keeps what was typed and what was read, and reads
     * only when nothing was. It draws nothing itself: the place draws after it, from view.
     */
    fun shownIn(
        onTeam: Boolean,
        opening: Boolean,
    ) {
        if (!onTeam) return
        if (opening) {
            state = null
            editing = false
            notice = null
            refusal = null
            sending = null
            askingRemove = false
            draft = ""
        } else if (state != null || reading != 0) {
            return
        }
        newest += 1
        val read = newest
        reading = read
        scope.launch {
            val answer = send(TeamPersonalEmail.read())
            if (reading == read) reading = 0
            if (read != newest) return@launch
            state = TeamPersonalEmail.readAnswer(answer) ?: return@launch
            changed()
        }
    }

    /** What a place draws, or null for nothing: an account on no team, a read that failed or hasn't come, or nothing to show. */
    fun view(onTeam: Boolean): View? {
        if (!onTeam) return null
        val shown = TeamPersonalEmail.shown(state, editing, notice) ?: return null
        return View(shown, sending, askingRemove, refusal, draft)
    }

    /** What was typed, put back into a holder made again after the process ended, unless something is typed already. */
    fun restoreDraft(typed: String) {
        if (draft.isEmpty()) draft = typed
    }

    fun add() {
        TeamPersonalEmail.add(draft)?.let { send(Sending.ADD, it) }
    }

    fun sendAgain() {
        TeamPersonalEmail.sendAgain(state)?.let { send(Sending.AGAIN, it) }
    }

    /** Remove asks first, in place. */
    fun askRemove() {
        if (TeamPersonalEmail.shown(state, editing, notice)?.remove != true || sending != null) return
        askingRemove = true
        refusal = null
        changed()
    }

    fun cancelRemove() {
        askingRemove = false
        changed()
    }

    fun confirmRemove() {
        if (!askingRemove) return
        askingRemove = false
        send(Sending.REMOVE, TeamPersonalEmail.remove())
    }

    /** Change and "Use a different address" open the field; Cancel closes it. */
    fun edit(open: Boolean) {
        editing = open
        refusal = null
        askingRemove = false
        changed()
    }

    private fun send(
        kind: Sending,
        request: TeamRequests.Request,
    ) {
        if (state == null || sending != null) return
        newest += 1
        val asked = newest
        sending = kind
        refusal = null
        changed()
        scope.launch {
            val answer = send(request)
            if (asked != newest) return@launch
            sending = null
            when (val said = TeamPersonalEmail.answer(answer)) {
                is TeamPersonalEmail.Answer.Done -> {
                    state = said.state
                    editing = false
                    notice = said.notice
                    // TeamPersonalEmailSource.kt: what was typed while the address was out stays, unless it is the
                    // address sent.
                    if (kind == Sending.ADD && TeamPersonalEmail.add(draft) == request) draft = ""
                }
                is TeamPersonalEmail.Answer.Refused -> {
                    refusal = Refusal(said.message)
                    notice = null
                }
            }
            changed()
        }
    }

    companion object {
        // TeamPersonalEmailSource.kt: the holder of the account last asked for, which every place drawing the line takes.
        // Read and changed on the main thread only.
        private var current: Pair<String, TeamPersonalEmailSource>? = null

        /** The one holder for an account: the same for every place while that account is signed in, a new one for another. */
        fun shared(
            account: String,
            make: () -> TeamPersonalEmailSource,
        ): TeamPersonalEmailSource {
            current?.takeIf { it.first == account }?.let { return it.second }
            return make().also { current = account to it }
        }

        /**
         * The signed in account's holder, sending through the team endpoints, or, in a debug build with a team fixture
         * on, through the fixture, which answers the personal email itself (TeamSecurityFixtures.kt) or sends no change
         * (TeamBillingFixtures.kt), as the team dialog does.
         */
        fun signedIn(
            context: Context,
            prefsRepo: PrefsRepo,
            teamApi: TeamApi,
        ): TeamPersonalEmailSource {
            val app = context.applicationContext
            return shared(prefsRepo.getUserId().orEmpty()) {
                TeamPersonalEmailSource(CoroutineScope(SupervisorJob() + Dispatchers.Main)) { request -> sendFrom(app, teamApi, request) }
            }
        }

        private suspend fun sendFrom(
            context: Context,
            teamApi: TeamApi,
            request: TeamRequests.Request,
        ): TeamApi.Answer {
            TeamSecurityFixtures.state(context)?.let { return TeamSecurityFixtures.answer(request, it, null) }
            val fixture = TeamBillingFixtures.state(context) != null || TeamBillingFixtures.foldersState(context) != null
            if (request.post && fixture) return TeamApi.Answer(null, null, null, null)
            return teamApi.send(request)
        }
    }
}
