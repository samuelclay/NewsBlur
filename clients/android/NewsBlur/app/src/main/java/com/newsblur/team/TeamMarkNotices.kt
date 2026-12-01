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
 */
object TeamMarkNotices {
    data class Pending(
        val teamId: Long,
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
        val team = TeamStateStore.peek() ?: return
        val scope = TeamReadStatus.Scope.entries.firstOrNull { it.name == action.teamScope } ?: TeamReadStatus.Scope.ALL
        val notice =
            TeamReadStatus.markNotice(response.code, response.teamUndoId, response.teammates, scope, action.teamTitle)
                ?: return
        pending.value = Pending(team.teamId, notice)
    }

    /** The notice was closed, by Undo, by being swiped away or by its time running out. */
    @JvmStatic
    fun dismiss(shown: Pending) {
        pending.compareAndSet(shown, null)
    }
}
