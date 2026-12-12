package com.newsblur.relevance

/**
 * RelevanceList.kt: one list open in relevance order (the web's relevance_order.js new_state and the rules on it): its
 * snapshot and the cursor of its next page, the groups' unread counts as the server last gave them, the person's
 * collapsed groups, and what each story was when it loaded, so a group's count follows what the reader does from then on.
 * SyncService.kt feeds it each page (takeAnswer, noteStories) on its own thread, while the story list draws its groups
 * from it (groups) and a press's answer moves its stories (takeMoves) on the main thread, so each step holds the list's
 * lock.
 */
class RelevanceList(
    val key: String,
    collapsed: Set<Int> = emptySet(),
) {
    /** A story as it loaded: its group, its place, whether it was unread, and whether training hides it. */
    data class Loaded(
        var tier: Int,
        var rank: Long,
        val unread: Boolean,
        val hidden: Boolean,
    )

    /** A story of a page as the list notes it. */
    data class PageStory(
        val hash: String,
        val tier: Int?,
        val rank: Long?,
        val read: Boolean,
        val hidden: Boolean,
    )

    /** A row of the list as drawn: the story, and whether it is read now. */
    data class Shown(
        val hash: String,
        val read: Boolean,
    )

    /**
     * The page's answer as the list reads it (StoriesResponse.java's relevance keys): ranking counts the stories still
     * being ranked in the background, unranked those the snapshot left unranked.
     */
    data class Answer(
        val order: String?,
        val snapshot: String?,
        val cursor: String?,
        val counts: Map<String, Int>?,
        val hidden: Int?,
        val older: Boolean?,
        val refused: String?,
        val ranking: Int? = null,
        val unranked: Int? = null,
    )

    /** A group's header: its tier, its unread count, how many of those training hides, and whether it is collapsed. */
    data class Group(
        val tier: Int,
        val count: Int,
        val hidden: Int,
        val collapsed: Boolean,
    )

    enum class Follow { NEXT, WAIT }

    @Volatile
    var collapsed: Set<Int> = collapsed
        private set

    @Volatile
    var snapshot: String? = null
        private set

    @Volatile
    var cursor: String? = null
        private set

    @Volatile
    var done = false
        private set

    @Volatile
    var refused: String? = null
        private set

    @Volatile
    var older = false
        private set

    @Volatile
    var ranking = 0
        private set

    @Volatile
    var unranked = 0
        private set

    // RelevanceList.kt: the background finished ranking what the snapshot left unranked (heardRanked).
    @Volatile
    var ranked = false
        private set

    // RelevanceList.kt: new stories were refused for an out of date snapshot (markStale); the list says so with Refresh.
    @Volatile
    var stale = false
        private set

    // RelevanceList.kt: this opening's first page has answered (takeAnswer), so the list holds the snapshot new stories
    // are asked for with, or never will (served in another order, or refused); or it didn't come (failed). Until one or
    // the other, new stories wait (realtime/RealtimeUpdates.kt fetchNewStories), told of each by pageOutcomes.
    @Volatile
    var answered = false
        private set

    @Volatile
    var failed = false
        private set
    private var counts: Map<Int, Int> = emptyMap()
    private var hidden = 0
    private var emptyRun = 0
    private val loaded = mutableMapOf<String, Loaded>()

    // RelevanceList.kt: new stories placed above where paging has reached, waiting for the pill's tap (takeArrivals).
    private val arrivals = linkedMapOf<String, PageStory>()

    /**
     * What a page adds to the list's usual parameters: the open groups when any is collapsed, and on every page after
     * the first the snapshot and the last page's cursor. The first page names no snapshot, so the server takes one.
     */
    @Synchronized
    fun pageParams(firstPage: Boolean): List<Pair<String, String>> {
        val params = mutableListOf<Pair<String, String>>()
        RelevanceRules.tiersParam(collapsed)?.let { params += "relevance_tiers" to it }
        val snapshot = snapshot
        if (firstPage || snapshot == null) return params
        params += "relevance_snapshot" to snapshot
        cursor?.let { params += "relevance_cursor" to it }
        return params
    }

    /** A first page starts the list again: a new snapshot, nothing loaded. */
    @Synchronized
    fun restart() {
        snapshot = null
        cursor = null
        done = false
        refused = null
        older = false
        ranking = 0
        unranked = 0
        ranked = false
        stale = false
        answered = false
        failed = false
        counts = emptyMap()
        hidden = 0
        emptyRun = 0
        loaded.clear()
        arrivals.clear()
    }

    /**
     * What a page's answer leaves the list with. Served in relevance order it carries the snapshot, the next page's
     * cursor (null at the end) and the counts; a refused page ends the list where it is. Returns whether the answer was
     * in relevance order. Whoever waits on the list's pages is told (pageOutcomes).
     */
    @Synchronized
    fun takeAnswer(answer: Answer): Boolean {
        answered = true
        val served = takeServed(answer)
        pageOutcomes?.invoke(key)
        return served
    }

    private fun takeServed(answer: Answer): Boolean {
        if (answer.refused != null) {
            refused = answer.refused
            done = true
            return true
        }
        if (answer.order != RELEVANCE) return false
        answer.snapshot?.let { snapshot = it }
        cursor = answer.cursor
        done = answer.cursor == null
        answer.counts?.let { given -> counts = given.mapNotNull { (tier, count) -> tier.toIntOrNull()?.let { it to count } }.toMap() }
        answer.hidden?.let { hidden = it }
        answer.older?.let { older = it }
        answer.ranking?.let { ranking = it }
        answer.unranked?.let { unranked = it }
        return true
    }

    /**
     * This opening's first page didn't come (SyncService.kt: offline, a timeout, a server error): it holds no snapshot
     * until a page asked again answers. Whoever waits on the list's pages is told (pageOutcomes).
     */
    @Synchronized
    fun firstPageFailed() {
        failed = true
        pageOutcomes?.invoke(key)
    }

    /**
     * A relevance:ranked:<snapshot> message (apps/relevance/tasks.py) is for this list only when it names the snapshot
     * the list holds (the web's heard_ranked). Returns whether it was: the list then offers Sort again, and never
     * reorders itself.
     */
    @Synchronized
    fun heardRanked(snapshot: String): Boolean {
        if (snapshot != this.snapshot) return false
        ranked = true
        return true
    }

    /** Where a new story fetched with the list's snapshot goes (the web's arrival_places). */
    enum class Arrival { INSERT, PAGE, COLLAPSED, NONE }

    /**
     * New stories fetched by hash with the list's snapshot (the web's take_arrivals and arrival_places). The answer
     * carries the list's counts with them in, taken only while the list still holds that snapshot. A story placed in a
     * collapsed group only counts there (COLLAPSED), as a moved story does (place): its row stays out of sight, so it is
     * neither offered nor put in the list. Otherwise a story placed above where paging has reached (anywhere, once the
     * list has paged to its end) waits for the pill's tap (INSERT); one placed below it is left for paging to bring
     * (PAGE); one with no place, or loaded already, goes nowhere (NONE). Returns each story's place, or null when the
     * list holds another snapshot now and takes nothing.
     */
    @Synchronized
    fun takeArrivals(
        snapshot: String,
        counts: Map<String, Int>?,
        hidden: Int?,
        stories: List<PageStory>,
    ): Map<String, Arrival>? {
        if (snapshot != this.snapshot) return null
        counts?.let { given -> this.counts = given.mapNotNull { (tier, count) -> tier.toIntOrNull()?.let { it to count } }.toMap() }
        hidden?.let { this.hidden = it }
        val edge = RelevanceRules.cursorRank(cursor)?.takeIf { !done }
        return stories.associate { story ->
            val rank = story.rank
            val place =
                when {
                    rank == null || story.tier == null || loaded.containsKey(story.hash) -> Arrival.NONE
                    story.tier in collapsed -> Arrival.COLLAPSED
                    edge == null || rank > edge -> Arrival.INSERT
                    else -> Arrival.PAGE
                }
            if (place == Arrival.INSERT) arrivals[story.hash] = story
            story.hash to place
        }
    }

    /**
     * The waiting arrivals among hashes, for the pill's tap to put in the list at their places; each is taken once, and
     * one a page has loaded since is left out. Null, taking none, when any of them has no place in this opening of the
     * list (it was fetched for an earlier one): the list then opens afresh, which sorts every one in.
     */
    @Synchronized
    fun arrivalsFor(hashes: List<String>): List<PageStory>? {
        if (hashes.any { it !in arrivals }) return null
        return hashes.mapNotNull { arrivals.remove(it) }.filter { !loaded.containsKey(it.hash) }
    }

    /** New stories asked for with snapshot were refused for an out of date snapshot, while the list still holds it. */
    @Synchronized
    fun markStale(snapshot: String) {
        if (snapshot == this.snapshot) stale = true
    }

    /** What sits above the list (the web's intro): the first run card until dismissed, and one line. */
    data class Intro(
        val card: Card?,
        val line: Line?,
    ) {
        enum class Card { FIRST, NOTHING }

        enum class LineKind { STALE, RANKED, RANKING, NOTHING }

        data class Line(
            val kind: LineKind,
            val count: Int = 0,
        )

        val empty: Boolean get() = card == null && line == null
    }

    /**
     * The first run card shows until the person dismisses it; with every story Neutral and nothing still being ranked
     * it says there is nothing to go on yet, and once dismissed a quiet line says so instead. Stories still being ranked
     * say how many, and become Sort again once the server says they are ranked. An order out of date for new stories
     * says so with Refresh before any other line.
     */
    @Synchronized
    fun intro(
        shown: List<Shown>,
        dismissed: Boolean,
    ): Intro {
        val (tallied, _) = counts(shown)
        val total = RelevanceRules.TIERS.sumOf { tallied[it] ?: 0 }
        val nothing = total > 0 && total == (tallied[0] ?: 0) && ranking == 0 && unranked == 0
        val card =
            when {
                dismissed -> null
                nothing -> Intro.Card.NOTHING
                else -> Intro.Card.FIRST
            }
        val line =
            when {
                stale -> Intro.Line(Intro.LineKind.STALE)
                ranked -> Intro.Line(Intro.LineKind.RANKED, ranking)
                ranking > 0 -> Intro.Line(Intro.LineKind.RANKING, ranking)
                nothing && dismissed -> Intro.Line(Intro.LineKind.NOTHING)
                else -> null
            }
        return Intro(card, line)
    }

    /**
     * A page can bring no story yet more to come (the server leaves out stories gone from their site): it asks for the
     * next at once up to EMPTY_PAGES_FOLLOWED times in a row, then waits for the reader to scroll. Null when nothing
     * is to be asked: the page added stories, or the list ended.
     */
    @Synchronized
    fun follow(brought: Int): Follow? {
        if (done || brought > 0) {
            emptyRun = 0
            return null
        }
        emptyRun += 1
        return if (emptyRun <= RelevanceRules.EMPTY_PAGES_FOLLOWED) Follow.NEXT else Follow.WAIT
    }

    /** What each story of a page was as it loaded. A story already noted keeps what it was then. */
    @Synchronized
    fun noteStories(stories: List<PageStory>) {
        for (story in stories) {
            if (story.tier == null || story.rank == null || loaded.containsKey(story.hash)) continue
            loaded[story.hash] = Loaded(story.tier, story.rank, unread = !story.read, hidden = story.hidden)
        }
    }

    @Synchronized
    fun tierOf(hash: String): Int? = loaded[hash]?.tier

    @Synchronized
    fun isLoaded(hash: String): Boolean = loaded.containsKey(hash)

    /**
     * Each group's unread count: the server's, then what the reader did to loaded stories since (a read lowers its
     * group, an unread raises it). Never below zero nor below the unread stories loaded in it. hidden is the bottom
     * group's stories training hides.
     */
    @Synchronized
    fun counts(shown: List<Shown>): Pair<Map<Int, Int>, Int> {
        val result = RelevanceRules.TIERS.associateWith { counts[it] ?: 0 }.toMutableMap()
        val loadedUnread = RelevanceRules.TIERS.associateWith { 0 }.toMutableMap()
        var hiddenNow = hidden
        for (row in shown) {
            val at = loaded[row.hash] ?: continue
            val now = if (row.read) 0 else 1
            val then = if (at.unread) 1 else 0
            result[at.tier] = (result[at.tier] ?: 0) + now - then
            if (at.hidden && at.tier == -2) hiddenNow += now - then
            loadedUnread[at.tier] = (loadedUnread[at.tier] ?: 0) + now
        }
        for (tier in RelevanceRules.TIERS) result[tier] = maxOf(result[tier] ?: 0, loadedUnread[tier] ?: 0, 0)
        return result to maxOf(hiddenNow, 0)
    }

    /**
     * The groups to draw, top to bottom: one for each group with a loaded story, and for a collapsed group with unread
     * stories once paging has passed where it sits (paging skips it). A group with nothing has no header.
     */
    @Synchronized
    fun groups(shown: List<Shown>): List<Group> {
        val (tallied, hiddenNow) = counts(shown)
        val present = shown.mapNotNull { loaded[it.hash]?.tier }.toSet()
        val edge = RelevanceRules.cursorRank(cursor)?.takeIf { !done }
        return RelevanceRules.TIERS.mapNotNull { tier ->
            val isCollapsed = tier in collapsed
            val passed = edge == null || RelevanceRules.tierOf(edge) < tier || (RelevanceRules.tierOf(edge) == tier && done)
            val count = tallied[tier] ?: 0
            if (tier !in present && !(isCollapsed && count > 0 && passed)) return@mapNotNull null
            Group(tier, count, if (tier == -2) hiddenNow else 0, isCollapsed)
        }
    }

    /** Collapses or opens a group. The list loads again asking only for the open groups. */
    @Synchronized
    fun toggle(tier: Int): Set<Int> {
        collapsed = if (tier in collapsed) collapsed - tier else collapsed + tier
        return collapsed
    }

    /** What a group's Mark as read marks: the group's unread stories loaded in the list. */
    @Synchronized
    fun groupMarks(
        tier: Int,
        shown: List<Shown>,
    ): List<String> = shown.filter { !it.read && loaded[it.hash]?.tier == tier }.map { it.hash }

    /** Where a story a press moved goes (the web's move_places), from its new group and place in the snapshot. */
    enum class Place { MOVE, LEAVE, FETCH, NONE, COLLAPSED }

    data class Moved(
        val hash: String,
        val tier: Int,
        val rank: Long,
    )

    /**
     * A loaded story whose new place is above where paging has got to moves there; one below it leaves until a page
     * brings it; one not loaded whose new place paging has passed is fetched by its hash and put there
     * (RelevancePresser.kt), since no later page will bring it; one whose new group is collapsed only changes the
     * counts. The server places none at or above the story the reader is on.
     */
    @Synchronized
    fun place(moved: Moved): Place {
        val isLoaded = loaded.containsKey(moved.hash)
        if (moved.tier in collapsed) return Place.COLLAPSED
        val edge = RelevanceRules.cursorRank(cursor)?.takeIf { !done }
        val above = edge == null || moved.rank >= edge
        return when {
            isLoaded && above -> Place.MOVE
            isLoaded -> Place.LEAVE
            above -> Place.FETCH
            else -> Place.NONE
        }
    }

    /**
     * A press's answer, or its Undo's, carries the snapshot's totals after it, which hold every moved story in its new
     * group. A loaded story that moved counts there from then on; one that left the list, past the paging or into a
     * collapsed group, is forgotten until a page, or the press's Undo, brings it again; one fetched into the list
     * (FETCH, unread, as every story a press moves is) counts from now. Only an answer for the snapshot the list still
     * holds changes it: returns whether it did.
     */
    @Synchronized
    fun takeMoves(
        snapshot: String?,
        counts: Map<String, Int>?,
        hidden: Int?,
        moves: List<Pair<Moved, Place>>,
    ): Boolean {
        if (snapshot == null || snapshot != this.snapshot) return false
        counts?.let { given -> this.counts = given.mapNotNull { (tier, count) -> tier.toIntOrNull()?.let { it to count } }.toMap() }
        hidden?.let { this.hidden = it }
        for ((moved, place) in moves) {
            if (place == Place.FETCH) {
                loaded[moved.hash] = Loaded(moved.tier, moved.rank, unread = true, hidden = false)
                continue
            }
            val at = loaded[moved.hash] ?: continue
            if (place == Place.LEAVE || place == Place.COLLAPSED) {
                loaded.remove(moved.hash)
            } else {
                at.tier = moved.tier
                at.rank = moved.rank
            }
        }
        return true
    }

    /**
     * The lines under a list that has paged to its end (the web's end_lines): a refused page asks for a refresh and
     * says nothing else; unread stories only in collapsed groups offer to show them; and older unread stories the
     * order leaves out are in Newest first.
     */
    @Synchronized
    fun endLines(shown: List<Shown>): List<EndLine> {
        if (!done) return emptyList()
        if (refused != null) return listOf(EndLine(EndLine.Kind.REFUSED))
        val (tallied, _) = counts(shown)
        val lines = mutableListOf<EndLine>()
        val collapsedUnread = collapsed.sumOf { tallied[it] ?: 0 }
        val openUnread = RelevanceRules.TIERS.filter { it !in collapsed }.sumOf { tallied[it] ?: 0 }
        if (collapsedUnread > 0 && openUnread == 0) {
            val groups = collapsed.count { (tallied[it] ?: 0) > 0 }
            lines += EndLine(EndLine.Kind.COLLAPSED, collapsedUnread, groups)
        }
        if (older) lines += EndLine(EndLine.Kind.OLDER)
        return lines
    }

    /** A line under the list: what it says, with the unread stories and groups a collapsed line counts. */
    data class EndLine(
        val kind: Kind,
        val count: Int = 0,
        val groups: Int = 0,
    ) {
        enum class Kind { REFUSED, COLLAPSED, OLDER }
    }

    companion object {
        const val RELEVANCE = "relevance"

        /**
         * Told a list's key each time one of its pages is taken or its first page fails (realtime/RealtimeUpdates.kt,
         * for the new stories that wait on it). It is called while the list's lock is held, so it only hands the key
         * on and takes no lock itself.
         */
        @Volatile
        var pageOutcomes: ((String) -> Unit)? = null

        private val RANKED = Regex("^relevance:ranked:(\\w+)$")

        /** The snapshot a relevance:ranked:<snapshot> user update names, or null for any other message. */
        fun rankedSnapshot(message: String): String? = RANKED.matchEntire(message)?.groupValues?.get(1)
    }
}
