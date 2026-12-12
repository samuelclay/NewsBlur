package com.newsblur.relevance

import com.newsblur.domain.Story
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedSet
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob

/**
 * RelevanceLists.kt: the lists open in relevance order in this run of the app, each by the list it is (a site, a
 * folder, All Site Stories, Infrequent), with the person's collapsed groups kept per list in the app's preferences as
 * the web keeps them. Also the More like this or Less like this of the stories that have one, as the latest page or
 * press said, which the story pages carry in any order (relevance_vote), and the presses still out
 * (RelevancePress.Store). All of it belongs to the account signed in: clear() forgets it with the account
 * (BlurDatabaseHelper.java dropAndRecreateTables), and an answer asked for before then is dropped (generation).
 */
object RelevanceLists {
    private const val COLLAPSED_PREFIX = "relevance_collapsed:"

    // RelevanceLists.kt: the most recent lists kept; one opened again after more than these starts afresh, as any
    // first page does, with its collapsed groups read from the preferences.
    const val MAX_LISTS = 8

    // RelevanceLists.kt: the most recent stories with a press kept; a story past these shows no press until a page
    // brings it again, which every page of it does.
    const val MAX_VOTES = 1_000

    private val lists =
        object : LinkedHashMap<String, RelevanceList>(16, 0.75f, true) {
            override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, RelevanceList>?): Boolean = size > MAX_LISTS
        }
    private val votes =
        object : LinkedHashMap<String, RelevancePress.Store.Held>(64, 0.75f, true) {
            override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, RelevancePress.Store.Held>?): Boolean = size > MAX_VOTES
        }

    @Volatile
    var presses = RelevancePress.Store()
        private set

    /**
     * Where a relevance request runs that must finish after the screen it was made on closes, for as long as the app
     * runs: a press's request and the store's step after its answer (RelevancePresser.kt, RelevanceLearnedModel.kt), so
     * closing or turning that screen never leaves a press waiting in the store with no answer to settle it, and the
     * first run card's Got it (RelevanceIntroPreference.kt). Only drawing an answer follows the screen.
     */
    val appScope: CoroutineScope by lazy { CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate) }

    /** Which account's state this is: it changes with clear(), so an answer asked for before then can be told apart. */
    @Volatile
    var generation = 0L
        private set

    /** The key a list's relevance state and collapsed groups are kept under, or null for a list without relevance. */
    fun keyOf(fs: FeedSet?): String? {
        if (fs == null || !RelevanceRules.offers(fs)) return null
        return when {
            fs.singleFeed != null -> "feed:${fs.singleFeed}"
            fs.isFolder -> "folder:${fs.folderName}"
            fs.isInfrequent -> "infrequent"
            else -> "all"
        }
    }

    /** The list's state, made with its collapsed groups as kept. */
    @Synchronized
    fun list(
        fs: FeedSet,
        prefs: PrefsRepo,
    ): RelevanceList? {
        val key = keyOf(fs) ?: return null
        return lists.getOrPut(key) { RelevanceList(key, RelevanceRules.collapsedFrom(prefs.getString(COLLAPSED_PREFIX + key, "none"))) }
    }

    @Synchronized
    fun peek(fs: FeedSet?): RelevanceList? = keyOf(fs)?.let { lists[it] }

    /** Keeps a list's collapsed groups after a press of its header (the list then loads again). */
    fun keepCollapsed(
        list: RelevanceList,
        prefs: PrefsRepo,
    ) {
        prefs.putString(COLLAPSED_PREFIX + list.key, RelevanceRules.collapsedValue(list.collapsed))
    }

    /**
     * A page SyncService.kt stored, asked for in generation: its answer for a list in relevance order, and every
     * story's press. A page asked for before the account changed changes nothing.
     */
    @Synchronized
    fun takePage(
        asked: Long,
        list: RelevanceList?,
        page: StoriesResponse,
    ): Boolean {
        if (asked != generation) return false
        val stories = page.stories.orEmpty()
        for (story in stories) {
            val hash = story.storyHash ?: continue
            remember(hash, RelevancePress.Store.Held(story.relevanceVote ?: RelevancePress.NONE, story.relevanceVotedBy))
        }
        if (list == null) return false
        val served =
            list.takeAnswer(
                RelevanceList.Answer(
                    page.order,
                    page.relevanceSnapshot,
                    page.relevanceCursor,
                    page.relevanceCounts,
                    page.relevanceHidden,
                    page.relevanceOlder,
                    page.relevanceReason,
                    page.relevanceRanking,
                    page.relevanceUnranked,
                ),
            )
        if (served) list.noteStories(stories.mapNotNull(::pageStory))
        return served
    }

    /** A story of a page, or a new story fetched with the snapshot, as a list in relevance order notes it. */
    fun pageStory(story: Story): RelevanceList.PageStory? {
        val hash = story.storyHash ?: return null
        val hidden = story.intelligence.calcTotalIntel() < 0
        return RelevanceList.PageStory(hash, story.relevanceTier, story.relevanceRank, story.read, hidden)
    }

    /** What the server holds for a story, as the latest page or press said. */
    @Synchronized
    fun held(storyHash: String): RelevancePress.Store.Held = votes[storyHash] ?: RelevancePress.Store.Held(RelevancePress.NONE, null)

    @Synchronized
    fun setHeld(
        storyHash: String,
        held: RelevancePress.Store.Held,
    ) {
        remember(storyHash, held)
    }

    // RelevanceLists.kt: only a story with a press is kept, so pages of stories without one, in any order, add nothing.
    private fun remember(
        storyHash: String,
        held: RelevancePress.Store.Held,
    ) {
        if (held.value == RelevancePress.NONE) votes.remove(storyHash) else votes[storyHash] = held
    }

    /**
     * A reset profile's presses are gone: the stories it ranks (where) show none until a page or a press says otherwise
     * (RelevanceLearnedModel.kt resetDone).
     */
    @Synchronized
    fun forgetVotes(where: (String) -> Boolean) {
        votes.keys.filter(where).forEach(votes::remove)
    }

    /** How many stories with a press are kept. */
    @Synchronized
    fun keptVotes(): Int = votes.size

    /** The value every copy of a story shows: a press still out, else what the server holds. */
    @Synchronized
    fun shownVote(storyHash: String): Int = presses.shown(storyHash) ?: held(storyHash).value

    /** Forgets everything kept for the account signed in: its lists, its stories' presses and its presses still out. */
    @JvmStatic
    @Synchronized
    fun clear() {
        lists.clear()
        votes.clear()
        presses = RelevancePress.Store()
        generation += 1
    }
}
