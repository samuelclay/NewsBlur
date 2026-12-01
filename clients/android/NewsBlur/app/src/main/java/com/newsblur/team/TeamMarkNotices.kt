package com.newsblur.team

import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.util.ReadingAction
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * TeamMarkNotices.kt: the notice after a bulk mark as read that reached teammates, with its Undo, the web's
 * mark_notice (media/js/newsblur/common/team_read_status.js). The app queues a mark as an offline action, so the server's
 * answer, with the mark's undo record (team_undo_id) and how many teammates it reached, arrives in SyncService.kt when
 * the action runs, now or once the device is online again. The notice waits here for whichever screen is in front
 * (NbActivity.kt), so a mark that also left the story list still shows it on the feed list. A mark that reached no
 * teammate, failed, or changed no team story leaves nothing here, nor does any mark of an account on no team.
 *
 * The notice belongs to the moment the mark reaches teammates. A mark queued offline carries its team and account
 * (ReadingAction.kt), so when it reaches the server in a later run of the app, its notice waits here for the first screen
 * of that run. The notice lives only in memory: if the app ends before any screen shows it, the team's Activity tab keeps
 * the Undo for 7 days. Signing out wipes it, and a notice is only ever shown to, or undone by, the account that marked.
 * A mark that records no account (queued by an older build of the app) shows no notice: its Undo is in Activity.
 */
object TeamMarkNotices {
    data class Pending(
        val teamId: Long,
        // TeamMarkNotices.kt: the user id of the account that marked.
        val userId: String,
        val notice: TeamReadStatus.Notice,
    )

    private val pending = MutableStateFlow<Pending?>(null)
    val notices: StateFlow<Pending?> = pending.asStateFlow()

    /** A mark action's answer (SyncService.kt): keeps its notice when it has one. */
    @JvmStatic
    fun offer(
        action: ReadingAction,
        response: NewsBlurResponse,
    ) {
        if (action !is ReadingAction.MarkFeedRead || action.teamScope == null) return
        // TeamMarkNotices.kt: the team and the account the mark was asked for. Without them nothing says whose it is.
        val teamId = action.teamId ?: return
        val userId = action.teamUserId ?: return
        val scope = TeamReadStatus.Scope.entries.firstOrNull { it.name == action.teamScope } ?: TeamReadStatus.Scope.ALL
        val notice =
            TeamReadStatus.markNotice(response.code, response.teamUndoId, response.teammates, scope, action.teamTitle)
                ?: return
        pending.value = Pending(teamId, userId, notice)
    }

    /** Whether the account signed in now (its user id) made the mark, so its notice may show and undo. */
    @JvmStatic
    fun isFor(
        shown: Pending,
        userId: String?,
    ): Boolean = shown.userId == userId

    /** The account's data was wiped (BlurDatabaseHelper.java dropAndRecreateTables): no notice outlives it. */
    @JvmStatic
    fun clear() {
        pending.value = null
    }

    /** The notice was closed, by Undo, by being swiped away or by its time running out. */
    @JvmStatic
    fun dismiss(shown: Pending) {
        pending.compareAndSet(shown, null)
    }
}
