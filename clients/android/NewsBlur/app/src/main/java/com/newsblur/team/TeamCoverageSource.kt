package com.newsblur.team

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/**
 * TeamCoverageSource.kt: Coverage as the team dialog last read or saved it (GET /team/coverage and POST
 * /team/stale_days, apps/team/views.py coverage and set_stale_days, which both answer with the whole of Coverage). A
 * new stale days setting is a change like any other in TeamChangeOrder.kt, so a read asked before it, or while it is
 * out, never draws the setting from before over the one saved, and Coverage is read again once every change is in.
 */
class TeamCoverageSource(
    private val order: TeamChangeOrder,
    private val scope: CoroutineScope,
    private val host: Host,
) {
    /** What the source needs from the dialog. */
    interface Host {
        fun teamId(): Long?

        suspend fun send(request: TeamRequests.Request): TeamApi.Answer

        /** The words for a refusal, the server's own when it gave some. */
        fun refusal(answer: TeamApi.Answer): String

        /** Something to draw changed; saved is true or false once a new setting was saved or refused. */
        fun changed(saved: Boolean?)

        /** A change is in; the dialog reads what waits for every change to be in (TeamFoldersPane.kt settle). */
        fun settle()
    }

    var coverage: TeamCoverage? = null
        private set
    var error: String? = null
        private set

    /** The stale days setting while it is saving, shown in place of the saved one. */
    var pendingDays: Int? = null
        private set
    var saveError: String? = null
        private set

    private var loading = false
    private var again = false

    /** Reads Coverage, now or, while a change is out, once every change is in. */
    fun load() {
        if (!order.readCoverageNow()) return
        val teamId = host.teamId() ?: return
        if (loading) {
            again = true
            return
        }
        loading = true
        again = false
        val read = order.read()
        scope.launch {
            val answer = host.send(TeamRequests.coverage(teamId))
            loading = false
            if (again || !order.coverageReadStands(read)) {
                load()
                return@launch
            }
            val loaded = TeamCoverage.from(answer.body)?.takeIf { answer.ok }
            if (loaded == null) {
                error = host.refusal(answer)
            } else {
                error = null
                coverage = loaded
            }
            host.changed(null)
        }
    }

    /** The days a folder can go unread before it is called out. False when nothing is sent. */
    fun saveStaleDays(days: Int): Boolean {
        val teamId = host.teamId() ?: return false
        val data = coverage ?: return false
        if (!TeamCoverageRules.controls(data).days || days == data.staleDays || pendingDays != null) return false
        pendingDays = days
        saveError = null
        val change = order.change()
        scope.launch {
            val answer = host.send(TeamRequests.staleDays(teamId, days))
            pendingDays = null
            val drawn = order.answered(change)
            if (drawn == TeamChangeOrder.Answer.DROPPED) {
                host.changed(null)
                return@launch
            }
            val updated = TeamCoverage.from(answer.body)?.takeIf { answer.ok }
            when {
                updated == null -> saveError = host.refusal(answer)
                drawn == TeamChangeOrder.Answer.NEWEST -> coverage = updated
                // TeamCoverageSource.kt: a newer change went out after this one, so Coverage is read once it is in.
                else -> order.readCoverageNow()
            }
            host.changed(updated != null)
            if (order.coverageDue()) load()
            host.settle()
        }
        return true
    }

    /** Coverage drawn again from an answer that holds part of it, such as the folders after an assignment. */
    fun update(transform: (TeamCoverage) -> TeamCoverage) {
        coverage = coverage?.let(transform)
    }

    /**
     * The team and role GET /team/ answered with (TeamChangeOrder.teamRead). When they changed, Coverage read for the
     * role before goes, and so does every answer still on its way. True when that happened.
     */
    fun teamRead(
        teamId: Long,
        role: String,
    ): Boolean {
        if (!order.teamRead(teamId, role)) return false
        coverage = null
        error = null
        pendingDays = null
        saveError = null
        return true
    }
}
