package com.newsblur.team

import android.view.View
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.google.android.material.color.MaterialColors
import com.google.android.material.snackbar.BaseTransientBottomBar
import com.google.android.material.snackbar.Snackbar
import com.newsblur.R
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SyncServiceState
import com.newsblur.util.FeedUtils
import kotlinx.coroutines.launch

/**
 * TeamMarkNoticeBar.kt: shows TeamMarkNotices.kt's notice on whichever screen is in front, "Marked City Hall read for
 * you and 4 teammates", with Undo. Undo posts the mark's undo record (TeamApi.kt) and says what it put back; the feed
 * list and the stories follow on the sync it starts. The notice stays NOTICE_MILLIS, then the team's Activity tab
 * keeps the Undo for 7 days, as its second line says.
 */
class TeamMarkNoticeBar(
    private val activity: AppCompatActivity,
    private val teamApi: TeamApi,
    private val syncServiceState: SyncServiceState,
    private val prefsRepo: PrefsRepo,
) {
    private var shown: Snackbar? = null

    fun start() {
        activity.lifecycleScope.launch {
            activity.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                try {
                    TeamMarkNotices.notices.collect { pending -> if (pending == null) hide() else show(pending) }
                } finally {
                    // TeamMarkNoticeBar.kt: a screen leaving the front takes its bar down, and the notice waits for
                    // the next screen.
                    hide()
                }
            }
        }
    }

    private fun hide() {
        shown?.dismiss()
        shown = null
    }

    private fun show(pending: TeamMarkNotices.Pending) {
        hide()
        // TeamMarkNoticeBar.kt: a notice another account's mark left behind is dropped unseen.
        if (!TeamMarkNotices.isFor(pending, prefsRepo.getUserId())) {
            TeamMarkNotices.dismiss(pending)
            return
        }
        val bar = Snackbar.make(content(), TeamText(activity).markNotice(pending.notice), NOTICE_MILLIS)
        bar.setAction(R.string.team_undo) { undo(pending) }
        bar.setActionTextColor(MaterialColors.getColor(activity, R.attr.teamAccentTextColor, 0))
        bar.view.findViewById<TextView>(com.google.android.material.R.id.snackbar_text)?.apply {
            maxLines = MAX_LINES
            // TeamMarkNoticeBar.kt: the notice's second line names the team's Activity tab, which a press on it opens.
            setOnClickListener {
                TeamMarkNotices.dismiss(pending)
                bar.dismiss()
                TeamDialogActivity.open(activity, TeamDialogActivity.Tab.ACTIVITY)
            }
        }
        bar.addCallback(
            object : BaseTransientBottomBar.BaseCallback<Snackbar>() {
                override fun onDismissed(
                    transientBottomBar: Snackbar,
                    event: Int,
                ) {
                    // TeamMarkNoticeBar.kt: only a bar this class took down keeps the notice for the next screen.
                    if (event != DISMISS_EVENT_MANUAL && event != DISMISS_EVENT_CONSECUTIVE) TeamMarkNotices.dismiss(pending)
                    if (shown === transientBottomBar) shown = null
                }
            },
        )
        shown = bar
        bar.show()
    }

    private fun undo(pending: TeamMarkNotices.Pending) {
        TeamMarkNotices.dismiss(pending)
        if (!TeamMarkNotices.isFor(pending, prefsRepo.getUserId())) return
        activity.lifecycleScope.launch {
            val result = teamApi.undoMarkRead(pending.teamId, pending.notice.undoId)
            if (result is TeamReadStatus.UndoResult.Undone || result is TeamReadStatus.UndoResult.UndoneExcept) {
                // TeamMarkNoticeBar.kt: the next sync brings back the counts and the unread stories Undo restored.
                syncServiceState.forceFeedsFolders()
                FeedUtils.triggerSync(activity)
            }
            val bar = Snackbar.make(content(), TeamText(activity).undoResult(result), Snackbar.LENGTH_LONG)
            if (result == TeamReadStatus.UndoResult.NoAnswer) {
                bar.setAction(R.string.team_undo_try_again) { undo(pending) }
                bar.setActionTextColor(MaterialColors.getColor(activity, R.attr.teamAccentTextColor, 0))
            }
            bar.view.findViewById<TextView>(com.google.android.material.R.id.snackbar_text)?.maxLines = MAX_LINES
            bar.show()
        }
    }

    private fun content(): View = activity.findViewById(android.R.id.content)

    private companion object {
        const val NOTICE_MILLIS = 12_000
        const val MAX_LINES = 5
    }
}
