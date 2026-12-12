package com.newsblur.relevance

import android.view.View
import androidx.appcompat.app.AppCompatActivity
import com.google.android.material.color.MaterialColors
import com.google.android.material.snackbar.Snackbar
import com.google.gson.JsonArray
import com.google.gson.JsonObject
import com.newsblur.R
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.network.StoryApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.NbSyncManager
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamRequests
import com.newsblur.util.CursorFilters
import com.newsblur.util.FeedSet
import com.newsblur.util.Log
import com.newsblur.util.StoryOrder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

/**
 * RelevancePresser.kt: sends a More like this or Less like this (POST /relevance/feedback) from a story row's menu or
 * the open story's menu, shows it on every copy of the story at once, and says what happened in a notice with Undo, in
 * the web's words. Made in a list open in relevance order, the press names the list's snapshot and the pressed story,
 * so the server moves the similar unread stories below it; they take their new places here (placeMoves) when the
 * answer is the newest press made in a list and that list is still the one open with the same snapshot.
 */
class RelevancePresser(
    private val activity: AppCompatActivity,
    private val teamApi: TeamApi,
    private val storyApi: StoryApi,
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
            fs,
        )
    }

    // RelevancePresser.kt: the press shows on every copy at once and goes when no other press of the story is out, or
    // after that one's answer (RelevancePress.Store). Its request and the store's step after the answer run for as long
    // as the app does (RelevanceLists.appScope), so closing this screen never leaves the press shown unconfirmed; only
    // the notice needs the screen.
    private fun send(
        press: RelevancePress.Press,
        list: RelevanceList?,
        fs: FeedSet?,
    ) {
        // RelevancePresser.kt: the account and the open list as they were at the press, for its answer to be checked against.
        val generation = RelevanceLists.generation
        val session = dbHelper.getReadingSessionVersion()
        val store = RelevanceLists.presses
        val heldNow = RelevanceLists.held(press.storyHash)
        val start = { sent: Int -> request(press, list, fs, sent, generation, session, store) }
        store.send(press.storyHash, press.after, inList = press.snapshot != null, held = heldNow, start = start)?.let(start)
        NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
    }

    private fun request(
        press: RelevancePress.Press,
        list: RelevanceList?,
        fs: FeedSet?,
        sent: Int,
        generation: Long,
        session: Long,
        store: RelevancePress.Store,
    ) {
        RelevanceLists.appScope.launch {
            val answer = teamApi.send(TeamRequests.Request(PATH, RelevancePress.params(press), retry = false))
            // RelevancePresser.kt: an answer for the account signed out since changes nothing kept for the next one.
            if (RelevanceLists.generation != generation) return@launch
            val body = answer.body
            if (!answer.ok || body == null) {
                val answered = store.failed(press.storyHash) ?: return@launch
                // RelevancePresser.kt: with no newer press going, every copy goes back to what the server holds.
                if (answered.next == null) RelevanceLists.setHeld(press.storyHash, answered.held)
                answered.next?.invoke()
                NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
                if (answered.latest) failed(answer, press, list, fs)
                return@launch
            }
            val value = body.get("value")?.takeIf { it.isJsonPrimitive }?.asInt ?: press.after
            val before = RelevanceLists.held(press.storyHash)
            // RelevancePresser.kt: a More or Less is the presser's now; a clear leaves who chose it before, to say what was cleared.
            val held =
                if (value == RelevancePress.NONE) before.copy(value = value) else RelevancePress.Store.Held(value, prefs.getUserName())
            val answered = store.saved(press.storyHash, held) ?: return@launch
            RelevanceLists.setHeld(press.storyHash, held)
            val moved = (body.get("moved") as? JsonArray) ?: JsonArray()
            if (list != null && fs != null && store.moves(sent, press.snapshot, list.snapshot)) {
                placeMoves(list, fs, press, sent, body, moved, session)
            }
            answered.next?.invoke()
            NbSyncManager.submitUpdate(NbSyncManager.UPDATE_STORY)
            if (answered.next == null) saved(press, moved, list, fs)
        }
    }

    // RelevancePresser.kt: a notice belongs to the screen the press was made on, and says nothing once it is gone.
    private fun screenGone(): Boolean = activity.isFinishing || activity.isDestroyed

    // RelevancePresser.kt: each moved story the list holds goes to its new place; one whose place is past the paging,
    // or in a collapsed group, leaves the list until a page or the group's opening brings it; one not loaded whose place
    // the paging has passed is fetched and put there. The fetch happens off the main thread and stores nothing by
    // itself: storing the fetched stories, the session's rows and the list's record are one step under the database
    // lock (BlurDatabaseHelper.java placeRelevanceMoves), taken only while the list is still the session the press was
    // made in and this press is still the newest made in a list, with the list's snapshot (sent). A sign out, a reload or
    // a newer press during the fetch leaves everything as it is.
    private suspend fun placeMoves(
        list: RelevanceList,
        fs: FeedSet,
        press: RelevancePress.Press,
        sent: Int,
        body: JsonObject,
        moved: JsonArray,
        session: Long,
    ) {
        val moves =
            moved.mapNotNull { element ->
                val entry = element as? JsonObject ?: return@mapNotNull null
                val hash = entry.get("story_hash")?.asString?.takeIf { it != press.storyHash } ?: return@mapNotNull null
                val tier = entry.get("tier")?.asInt ?: return@mapNotNull null
                val rank = entry.get("rank")?.asDouble?.toLong() ?: return@mapNotNull null
                val move = RelevanceList.Moved(hash, tier, rank)
                move to list.place(move)
            }
        val counts =
            (body.get("relevance_counts") as? JsonObject)?.entrySet()?.associate { (tier, count) -> tier to count.asInt }
        val hidden = body.get("relevance_hidden")?.takeIf { it.isJsonPrimitive }?.asInt
        val stateFilter = CursorFilters(prefs, fs).stateFilter
        val store = RelevanceLists.presses
        withContext(Dispatchers.IO) {
            val fetching = moves.filter { it.second == RelevanceList.Place.FETCH }.map { it.first.hash }
            val response = if (fetching.isEmpty()) null else fetch(fetching)
            val fetched =
                response
                    ?.stories
                    .orEmpty()
                    .mapNotNull { it.storyHash }
                    .filter { it in fetching }
                    .toSet()
            val kept =
                moves.map { (move, place) ->
                    if (place == RelevanceList.Place.FETCH && move.hash !in fetched) move to RelevanceList.Place.NONE else move to place
                }
            dbHelper.placeRelevanceMoves(
                session,
                { store.moves(sent, press.snapshot, list.snapshot) },
                { response?.let { dbHelper.insertStories(it, stateFilter, false) } },
                kept.filter { it.second == RelevanceList.Place.MOVE }.associate { it.first.hash to it.first.rank },
                kept.filter { it.second == RelevanceList.Place.FETCH }.associate { it.first.hash to it.first.rank },
                kept.filter { it.second == RelevanceList.Place.LEAVE || it.second == RelevanceList.Place.COLLAPSED }.map { it.first.hash },
                { list.takeMoves(press.snapshot, counts, hidden, kept) },
            )
        }
    }

    // RelevancePresser.kt: the stories a press promoted past where the list has paged, for placeMoves to store. Null when
    // the request fails, and those stories stay out of the list until it opens again.
    private suspend fun fetch(hashes: List<String>): com.newsblur.network.domain.StoriesResponse? {
        val response = storyApi.getStoriesByHash(hashes)
        if (response == null || response.isError || response.stories == null) {
            Log.w(this, "couldn't fetch ${hashes.size} stories a press moved")
            return null
        }
        return response
    }

    private fun saved(
        press: RelevancePress.Press,
        moved: JsonArray,
        list: RelevanceList?,
        fs: FeedSet?,
    ) {
        if (screenGone()) return
        val count = moved.count { (it as? JsonObject)?.get("story_hash")?.asString != press.storyHash }
        val notice = RelevancePress.savedNotice(press, count)
        val text =
            notice.count?.let { activity.resources.getQuantityString(notice.text, it, it) } ?: activity.getString(notice.text)
        val bar = Snackbar.make(root(), text, if (notice.undo) RelevancePress.UNDO_MILLIS else Snackbar.LENGTH_SHORT)
        if (notice.undo) {
            bar.setAction(R.string.relevance_undo) { send(RelevancePress.undo(press, moved.toString()), list, fs) }
            bar.setActionTextColor(actionColor())
        }
        bar.show()
    }

    private fun failed(
        answer: TeamApi.Answer,
        press: RelevancePress.Press,
        list: RelevanceList?,
        fs: FeedSet?,
    ) {
        if (screenGone()) return
        // RelevancePresser.kt: a refusal says the server's words and isn't offered again; no answer offers Retry.
        val refused = answer.code != null && !answer.message.isNullOrBlank()
        val bar =
            Snackbar.make(
                root(),
                if (refused) answer.message.orEmpty() else activity.getString(R.string.relevance_not_saved),
                RelevancePress.UNDO_MILLIS,
            )
        if (!refused) {
            bar.setAction(R.string.relevance_retry) { send(press, list, fs) }
            bar.setActionTextColor(actionColor())
        }
        bar.show()
    }

    // RelevancePresser.kt: Undo and Retry take the accent the app's other notices give their action
    // (team/TeamMarkNoticeBar.kt), which reads on the notice's background in every theme.
    private fun actionColor(): Int = MaterialColors.getColor(activity, R.attr.teamAccentTextColor, 0)

    private fun root(): View = activity.findViewById(android.R.id.content)

    private companion object {
        const val PATH = "/relevance/feedback"
    }
}
