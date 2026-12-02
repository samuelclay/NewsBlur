package com.newsblur.relevance

import android.view.View
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.google.android.material.snackbar.Snackbar
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.NbSyncManager
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamRequests
import com.newsblur.util.FeedSet
import com.newsblur.util.StoryOrder
import kotlinx.coroutines.launch

/**
 * RelevancePresser.kt: sends a More like this or Less like this (POST /relevance/feedback) from a story row's menu or
 * the open story's menu, shows it on every copy of the story at once, and says what happened in a notice with Undo, in
 * the web's words. Made in a list open in relevance order, the press names the list's snapshot and the pressed story,
 * so the server moves the similar unread stories below it; they take their new places here (placeMoves).
 */
class RelevancePresser(
    private val activity: AppCompatActivity,
    private val teamApi: TeamApi,
    private val dbHelper: BlurDatabaseHelper,
    private val prefs: PrefsRepo,
) {
    /** A press of More (1) or Less (-1) on a story of the list fs. */
    fun press(
        storyHash: String,
        fs: FeedSet?,
        pressed: Int,
    ) {
        val current = RelevanceLists.shownVote(storyHash)
        val list = fs?.takeIf { prefs.getStoryOrder(it) == StoryOrder.RELEVANCE }?.let { RelevanceLists.peek(it) }
        val snapshot = list?.snapshot
        send(
            RelevancePress.Press(
                storyHash = storyHash,
                before = current,
                after = RelevancePress.nextValue(current, pressed),
                snapshot = snapshot,
                afterStoryHash = storyHash.takeIf { snapshot != null },
            ),
            list,
        )
    }

    private fun send(
        press: RelevancePress.Press,
        list: RelevanceList?,
    ) {
        val sent = RelevanceLists.presses.send(press.storyHash, press.after) { RelevanceLists.held(press.storyHash) }
        NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
        activity.lifecycleScope.launch {
            val answer = teamApi.send(TeamRequests.Request(PATH, RelevancePress.params(press), retry = false))
            val body = answer.body
            if (!answer.ok || body == null) {
                // RelevancePresser.kt: the latest press failing puts every copy back to what the server holds.
                RelevanceLists.presses.failed(press.storyHash, sent)?.let { RelevanceLists.setHeld(press.storyHash, it) }
                NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
                failed(answer, press, list)
                return@launch
            }
            val value = body.get("value")?.takeIf { it.isJsonPrimitive }?.asInt ?: press.after
            val before = RelevanceLists.held(press.storyHash)
            // RelevancePresser.kt: a More or Less is the presser's now; a clear leaves who chose it before, to say what was cleared.
            val held =
                if (value ==
                    RelevancePress.NONE
                ) {
                    before.copy(value = value)
                } else {
                    RelevancePress.Store.Held(value, prefs.getUserName())
                }
            val latest = RelevanceLists.presses.saved(press.storyHash, sent, held)
            RelevanceLists.setHeld(press.storyHash, held)
            val moved = (body.get("moved") as? JsonArray) ?: JsonArray()
            list?.let { placeMoves(it, body, moved, press.storyHash) }
            NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
            if (latest) saved(press, moved, list)
        }
    }

    // RelevancePresser.kt: each moved story the list holds goes to its new place; one whose place is past the paging,
    // or in a collapsed group, leaves the list until a page or the group's opening brings it.
    private fun placeMoves(
        list: RelevanceList,
        body: JsonObject,
        moved: JsonArray,
        pressedHash: String,
    ) {
        val moves =
            moved.mapNotNull { element ->
                val entry = element as? JsonObject ?: return@mapNotNull null
                val hash = entry.get("story_hash")?.asString?.takeIf { it != pressedHash } ?: return@mapNotNull null
                val tier = entry.get("tier")?.asInt ?: return@mapNotNull null
                val rank = entry.get("rank")?.asDouble?.toLong() ?: return@mapNotNull null
                val move = RelevanceList.Moved(hash, tier, rank)
                move to list.place(move)
            }
        val counts =
            (body.get("relevance_counts") as? JsonObject)?.entrySet()?.associate { (tier, count) -> tier to count.asInt }
        list.takeMoves(counts, body.get("relevance_hidden")?.takeIf { it.isJsonPrimitive }?.asInt, moves)
        dbHelper.placeRelevanceMoves(
            moves.filter { it.second == RelevanceList.Place.MOVE }.associate { it.first.hash to it.first.rank },
            moves.filter { it.second == RelevanceList.Place.LEAVE || it.second == RelevanceList.Place.COLLAPSED }.map { it.first.hash },
        )
    }

    private fun saved(
        press: RelevancePress.Press,
        moved: JsonArray,
        list: RelevanceList?,
    ) {
        val count = moved.count { (it as? JsonObject)?.get("story_hash")?.asString != press.storyHash }
        val notice = RelevancePress.savedNotice(press, count)
        val text =
            notice.count?.let { activity.resources.getQuantityString(notice.text, it, it) } ?: activity.getString(notice.text)
        val bar = Snackbar.make(root(), text, if (notice.undo) RelevancePress.UNDO_MILLIS else Snackbar.LENGTH_SHORT)
        if (notice.undo) {
            bar.setAction(R.string.relevance_undo) { send(RelevancePress.undo(press, moved.toString()), list) }
            bar.setActionTextColor(
                androidx.core.content.ContextCompat
                    .getColor(activity, R.color.positive),
            )
        }
        bar.show()
    }

    private fun failed(
        answer: TeamApi.Answer,
        press: RelevancePress.Press,
        list: RelevanceList?,
    ) {
        // RelevancePresser.kt: a refusal says the server's words and isn't offered again; no answer offers Retry.
        val refused = answer.code != null && !answer.message.isNullOrBlank()
        val bar =
            Snackbar.make(
                root(),
                if (refused) answer.message.orEmpty() else activity.getString(R.string.relevance_not_saved),
                RelevancePress.UNDO_MILLIS,
            )
        if (!refused) bar.setAction(R.string.relevance_retry) { send(press, list) }
        bar.show()
    }

    private fun root(): View = activity.findViewById(android.R.id.content)

    private companion object {
        const val PATH = "/relevance/feedback"
    }
}
