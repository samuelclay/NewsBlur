package com.newsblur.relevance

import com.newsblur.domain.Story
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedSet

/**
 * RelevanceLists.kt: the lists open in relevance order in this run of the app, each by the list it is (a site, a
 * folder, All Site Stories, Infrequent), with the person's collapsed groups kept per list in the app's preferences as
 * the web keeps them. Also every story's More like this or Less like this as the latest page or press said, which the
 * story pages carry in any order (relevance_vote), and the presses still out (RelevancePress.Store).
 */
object RelevanceLists {
    private const val COLLAPSED_PREFIX = "relevance_collapsed:"

    private val lists = mutableMapOf<String, RelevanceList>()
    private val votes = mutableMapOf<String, RelevancePress.Store.Held>()
    val presses = RelevancePress.Store()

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

    /** A page SyncService.kt stored: its answer for a list in relevance order, and every story's press. */
    @Synchronized
    fun takePage(
        list: RelevanceList?,
        page: StoriesResponse,
    ): Boolean {
        val stories = page.stories.orEmpty()
        for (story in stories) {
            val hash = story.storyHash ?: continue
            votes[hash] = RelevancePress.Store.Held(story.relevanceVote ?: RelevancePress.NONE, story.relevanceVotedBy)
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
                ),
            )
        if (served) list.noteStories(stories.mapNotNull(::pageStory))
        return served
    }

    private fun pageStory(story: Story): RelevanceList.PageStory? {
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
        votes[storyHash] = held
    }

    /** The value every copy of a story shows: a press still out, else what the server holds. */
    @Synchronized
    fun shownVote(storyHash: String): Int = presses.shown(storyHash) ?: held(storyHash).value
}
