package com.newsblur.team

import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.async
import kotlinx.coroutines.launch

/**
 * TeamNotifySummary.kt: what the story list's team folder banners read of the team's rules (the web's
 * views/story_titles_view.js team_notify_slot and common/assetmodel.js team_notify_summary): the listing and the
 * checkup, asked at most once for a team and account, the first time a team folder's banner draws, and kept ten
 * minutes. A rule saved or removed in the team dialog drops it (forget), and a banner on screen then asks again and
 * draws its line once the answer comes, keeping its old line meanwhile. A failed listing is kept, as no line, like an
 * answer. An account on no team never asks: only a team folder's banner does (StoryViewAdapter.kt).
 */
object TeamNotifySummary {
    const val KEEP_MILLIS = 10 * 60 * 1000L

    data class Kept(
        val teamId: Long,
        val account: String?,
        val listing: NotifyListing?,
        val checkup: NotifyCheckup?,
        val at: Long,
    )

    var kept: Kept? = null
        private set
    private var asking: Pair<Long, String?>? = null
    private var stale = false
    var clock: () -> Long = System::currentTimeMillis

    // TeamNotifySummary.kt: the banners on screen, told when an answer came in or the kept one was dropped.
    private val listeners = linkedSetOf<() -> Unit>()

    fun listen(listener: () -> Unit) {
        listeners += listener
    }

    fun unlisten(listener: () -> Unit) {
        listeners -= listener
    }

    private fun changed() = listeners.toList().forEach { it() }

    /**
     * What a banner of this team draws now: the kept answer, asked again once it is past ten minutes or dropped, or
     * null while the first answer is out. send reads one request in scope.
     */
    fun summary(
        teamId: Long,
        account: String?,
        scope: CoroutineScope,
        send: suspend (TeamRequests.Request) -> TeamApi.Answer,
    ): Kept? {
        val mine = kept?.takeIf { it.teamId == teamId && it.account == account }
        val fresh = mine != null && !stale && clock() - mine.at < KEEP_MILLIS
        if (!fresh) ask(teamId, account, scope, send)
        return mine
    }

    /** A rule changed in the team dialog: the next banner, or the one on screen, asks again. */
    fun forget() {
        if (kept == null) return
        stale = true
        changed()
    }

    private fun ask(
        teamId: Long,
        account: String?,
        scope: CoroutineScope,
        send: suspend (TeamRequests.Request) -> TeamApi.Answer,
    ) {
        val asked = teamId to account
        if (asking == asked) return
        asking = asked
        scope.launch {
            try {
                val listed = async { send(TeamNotifyRequests.listing(teamId)) }
                val checked = async { send(TeamNotifyRequests.checkup(teamId)) }
                val listing = listed.await().let { answer -> NotifyListing.from(answer.body)?.takeIf { answer.ok } }
                val checkup = checked.await().let { answer -> NotifyCheckup.from(answer.body)?.takeIf { answer.ok } }
                if (asking != asked) return@launch
                stale = false
                kept = Kept(teamId, account, listing, checkup, clock())
            } finally {
                // TeamNotifySummary.kt: a story list gone before the answer came leaves the next banner free to ask.
                if (asking == asked) asking = null
            }
            changed()
        }
    }

    /** Forgets everything, as a sign out does, and for tests. */
    fun reset() {
        kept = null
        asking = null
        stale = false
        listeners.clear()
    }
}
