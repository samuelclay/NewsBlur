package com.newsblur.relevance

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/**
 * RelevanceLearnedHolder.kt: what "What relevance has learned" (RelevanceLearnedActivity.kt) keeps while the device
 * turns and the screen is made again: the model, and with it all of the screen's state (the tab and side, every list
 * read, the open editors and what is typed in them, the add field, an edit or change still waiting, the lines under
 * rows, the Removed group open, Reset's confirmation), its requests, which run in the holder's own scope and end only
 * when the screen closes for good, and the names of the sites the rows name. Each screen made attaches its drawing,
 * and one gone detaches it, so a change is drawn on the screen showing now.
 */
class RelevanceLearnedHolder : ViewModel() {
    private var model: RelevanceLearnedModel? = null
    private var titles: SiteTitles? = null
    private var screen: (() -> Unit)? = null

    /**
     * The model, made with make (given its scope and what to call on a change) and opened the first time only. The
     * screen draws on redraw from then on; it draws the model itself once this returns.
     */
    fun attach(
        redraw: () -> Unit,
        make: (CoroutineScope, () -> Unit) -> RelevanceLearnedModel,
    ): RelevanceLearnedModel {
        val kept =
            model ?: make(viewModelScope) { screen?.invoke() }.also {
                model = it
                it.open()
            }
        screen = redraw
        return kept
    }

    /** The site names, read with read the first time only. */
    fun siteTitles(read: suspend (List<String>) -> Map<String, String?>): SiteTitles =
        titles ?: SiteTitles(viewModelScope, read) { screen?.invoke() }.also { titles = it }

    /** A screen gone: it draws nothing more, unless a newer one attached already. */
    fun detach(redraw: () -> Unit) {
        if (screen === redraw) screen = null
    }
}

/**
 * The name of each site the rows name, from the reader's own feed list, null for a site the person doesn't follow.
 * Drawing a page notes every name it lacks (title), and askMissing then reads all of them together off the main thread
 * and draws the screen once they are known, however many sites the page names.
 */
class SiteTitles(
    private val scope: CoroutineScope,
    private val read: suspend (List<String>) -> Map<String, String?>,
    private val drawn: () -> Unit,
) {
    private val titles = mutableMapOf<String, String?>()
    private val asked = mutableSetOf<String>()
    private val missing = linkedSetOf<String>()

    fun title(feedId: String?): String? {
        if (feedId.isNullOrEmpty()) return null
        if (titles.containsKey(feedId)) return titles[feedId]
        if (feedId !in asked) missing += feedId
        return null
    }

    /** Whether the person follows the site: one not read yet counts as followed until it is. */
    fun followed(feedId: String?): Boolean = feedId != null && (!titles.containsKey(feedId) || titles[feedId] != null)

    /** Whether the site's name was read from the person's feed list. */
    fun known(feedId: String?): Boolean = feedId != null && titles[feedId] != null

    /** Reads every name the last drawing lacked, in one go, and draws once. */
    fun askMissing() {
        if (missing.isEmpty()) return
        val ids = missing.toList()
        missing.clear()
        asked += ids
        scope.launch {
            val found = read(ids)
            ids.forEach { titles[it] = found[it] }
            drawn()
        }
    }
}
