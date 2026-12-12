package com.newsblur.relevance

import com.newsblur.R
import com.newsblur.domain.Story
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.FeedSet
import com.newsblur.util.StoryOrder
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

// Test_Relevance.kt: Sort by relevance (RelevanceRules.kt, RelevanceList.kt, RelevancePress.kt, the web's
// common/relevance_order.js and relevance_press.js): who gets the order, the groups from a page, paging by cursor,
// collapse, a group's mark, the three states of a press and what each sends, Undo, the latest press deciding, moves, and
// a team site's press.
class Test_Relevance {
    private val span = RelevanceRules.TIER_SPAN

    private fun rank(
        tier: Int,
        part: Long,
    ) = (tier + 2) * span + part

    private fun story(
        hash: String,
        tier: Int,
        part: Long,
        read: Boolean = false,
        hidden: Boolean = false,
    ) = RelevanceList.PageStory(hash, tier, rank(tier, part), read, hidden)

    private fun answer(
        cursor: String?,
        counts: Map<String, Int> = mapOf("2" to 3, "1" to 0, "0" to 10, "-1" to 0, "-2" to 4),
        hidden: Int = 2,
        snapshot: String = "snap1",
    ) = RelevanceList.Answer("relevance", snapshot, cursor, counts, hidden, older = false, refused = null)

    @Test
    fun test_only_an_account_with_the_plan_gets_relevance_and_others_are_offered_the_plan_with_nothing_asked() {
        assertTrue(RelevanceRules.hasPlan(isArchive = true, isPro = false))
        assertTrue(RelevanceRules.hasPlan(isArchive = false, isPro = true))
        assertFalse(RelevanceRules.hasPlan(isArchive = false, isPro = false))
        // Test_Relevance.kt: a saved Relevance is asked for only with the plan, on a list that offers it.
        assertEquals(StoryOrder.RELEVANCE, RelevanceRules.activeOrder(StoryOrder.RELEVANCE, hasPlan = true, offered = true))
        assertEquals(StoryOrder.NEWEST, RelevanceRules.activeOrder(StoryOrder.RELEVANCE, hasPlan = false, offered = true))
        assertEquals(StoryOrder.NEWEST, RelevanceRules.activeOrder(StoryOrder.RELEVANCE, hasPlan = true, offered = false))
        assertEquals(StoryOrder.OLDEST, RelevanceRules.activeOrder(StoryOrder.OLDEST, hasPlan = false, offered = true))
        // Test_Relevance.kt: choosing it without the plan saves nothing and offers the plan.
        assertEquals(RelevanceRules.Choice(null, offer = true), RelevanceRules.choose(StoryOrder.RELEVANCE, hasPlan = false))
        assertEquals(
            RelevanceRules.Choice(StoryOrder.RELEVANCE, offer = false),
            RelevanceRules.choose(StoryOrder.RELEVANCE, hasPlan = true),
        )
        assertEquals(listOf(StoryOrder.NEWEST, StoryOrder.OLDEST), RelevanceRules.defaultOrders(hasPlan = false))
        // Test_Relevance.kt: sites, folders, All Site Stories and Infrequent offer it; saved and read stories don't.
        assertTrue(RelevanceRules.offers(FeedSet.singleFeed("373")))
        assertTrue(RelevanceRules.offers(FeedSet.folder("Reading", setOf("373", "627"))))
        assertTrue(RelevanceRules.offers(FeedSet.allFeeds()))
        assertTrue(RelevanceRules.offers(FeedSet.infrequentFeeds()))
        assertFalse(RelevanceRules.offers(FeedSet.allSaved()))
        assertFalse(RelevanceRules.offers(FeedSet.allRead()))
        assertFalse(RelevanceRules.offers(FeedSet.globalShared()))
        assertFalse(RelevanceRules.offers(FeedSet.singleSavedSearch("373", "query")))
    }

    @Test
    fun test_the_groups_come_from_the_pages_answer() {
        val list = RelevanceList("folder:Reading")
        assertTrue(list.takeAnswer(answer(cursor = "${rank(0, 50)}:373:abc")))
        list.noteStories(listOf(story("a", 2, 90), story("b", 0, 80), story("c", 0, 70)))
        val shown = listOf(RelevanceList.Shown("a", false), RelevanceList.Shown("b", false), RelevanceList.Shown("c", false))
        // Test_Relevance.kt: a group with nothing loaded has no header; the bottom group isn't reached yet.
        assertEquals(
            listOf(RelevanceList.Group(2, 3, 0, false), RelevanceList.Group(0, 10, 0, false)),
            list.groups(shown),
        )
        assertEquals(R.string.relevance_highly, RelevanceRules.tierLabel(2))
        assertEquals(R.string.relevance_not_at_all, RelevanceRules.tierLabel(-2))
        assertEquals(0, RelevanceRules.tierOf(rank(0, 1)))
        assertEquals(-2, RelevanceRules.tierOf(rank(-2, 99)))
        // Test_Relevance.kt: the bottom group says how many of its stories training hides.
        list.takeAnswer(answer(cursor = null))
        list.noteStories(listOf(story("z", -2, 10, hidden = true)))
        assertEquals(RelevanceList.Group(-2, 4, 2, false), list.groups(shown + RelevanceList.Shown("z", false)).last())
        // Test_Relevance.kt: a page served by date (an account without the plan) changes nothing here.
        assertFalse(RelevanceList("x").takeAnswer(RelevanceList.Answer("newest", null, null, null, null, null, null)))
        // Test_Relevance.kt: a refused page ends the list.
        val refused = RelevanceList("y")
        refused.takeAnswer(RelevanceList.Answer(null, null, null, null, null, null, "snapshot_expired"))
        assertTrue(refused.done)
    }

    @Test
    fun test_paging_follows_the_cursor_so_no_story_shows_twice_or_goes_missing() {
        val list = RelevanceList("feed:373")
        assertEquals(emptyList<Pair<String, String>>(), list.pageParams(firstPage = true))
        list.takeAnswer(answer(cursor = "c1", snapshot = "snap1"))
        assertEquals(listOf("relevance_snapshot" to "snap1", "relevance_cursor" to "c1"), list.pageParams(firstPage = false))
        // Test_Relevance.kt: a page that brings nothing with more to come is followed at once, three times, then waits.
        list.takeAnswer(answer(cursor = "c2", snapshot = "snap1"))
        assertEquals(RelevanceList.Follow.NEXT, list.follow(0))
        assertEquals(RelevanceList.Follow.NEXT, list.follow(0))
        assertEquals(RelevanceList.Follow.NEXT, list.follow(0))
        assertEquals(RelevanceList.Follow.WAIT, list.follow(0))
        assertNull(list.follow(4))
        // Test_Relevance.kt: only a page without a cursor ends the list.
        list.takeAnswer(answer(cursor = null, snapshot = "snap1"))
        assertTrue(list.done)
        assertNull(list.follow(0))
        // Test_Relevance.kt: a story a later page brings again keeps what it was when it first loaded.
        list.noteStories(listOf(story("a", 0, 5)))
        list.noteStories(listOf(story("a", 0, 5, read = true)))
        assertEquals(10, list.counts(listOf(RelevanceList.Shown("a", false))).first[0])
    }

    @Test
    fun test_a_collapsed_group_is_asked_for_no_more_kept_as_the_web_keeps_it_and_shows_its_header_once_passed() {
        assertEquals(setOf(0, -2), RelevanceRules.collapsedFrom("0,-2"))
        assertEquals("0,-2", RelevanceRules.collapsedValue(setOf(-2, 0)))
        assertEquals("none", RelevanceRules.collapsedValue(emptySet()))
        assertEquals(emptySet<Int>(), RelevanceRules.collapsedFrom("none"))
        assertNull(RelevanceRules.tiersParam(emptySet()))
        assertEquals("none", RelevanceRules.tiersParam(RelevanceRules.TIERS.toSet()))
        val list = RelevanceList("folder:Reading", collapsed = setOf(0))
        assertEquals(listOf("relevance_tiers" to "2,1,-1,-2"), list.pageParams(firstPage = true))
        // Test_Relevance.kt: paging hasn't passed the collapsed group yet, so it has no header.
        list.takeAnswer(answer(cursor = "${rank(1, 5)}:1:a"))
        assertTrue(list.groups(emptyList()).none { it.tier == 0 })
        list.takeAnswer(answer(cursor = null))
        assertEquals(RelevanceList.Group(0, 10, 0, true), list.groups(emptyList()).single { it.tier == 0 })
        assertEquals(setOf(0, 2), list.toggle(2))
        assertEquals(setOf(0), list.toggle(2))
    }

    @Test
    fun test_counts_follow_reading_and_a_groups_mark_as_read_marks_only_its_unread_stories() {
        val list = RelevanceList("feed:373")
        list.takeAnswer(answer(cursor = null))
        list.noteStories(listOf(story("a", 0, 3), story("b", 0, 2), story("c", 0, 1, read = true), story("d", 2, 9)))
        val shown =
            listOf(
                RelevanceList.Shown("d", false),
                RelevanceList.Shown("a", true),
                RelevanceList.Shown("b", false),
                RelevanceList.Shown("c", true),
            )
        assertEquals(9, list.counts(shown).first[0])
        assertEquals(listOf("b"), list.groupMarks(0, shown))
        assertEquals(listOf("d"), list.groupMarks(2, shown))
    }

    @Test
    fun test_the_three_states_of_a_press_and_what_each_sends_with_undo() {
        assertEquals(RelevancePress.MORE, RelevancePress.nextValue(RelevancePress.NONE, RelevancePress.MORE))
        assertEquals(RelevancePress.LESS, RelevancePress.nextValue(RelevancePress.MORE, RelevancePress.LESS))
        assertEquals(RelevancePress.NONE, RelevancePress.nextValue(RelevancePress.LESS, RelevancePress.LESS))
        val press = RelevancePress.Press("373:abc", before = 0, after = 1, snapshot = "snap1", afterStoryHash = "373:abc")
        assertEquals(
            listOf("story_hash" to "373:abc", "value" to "1", "snapshot" to "snap1", "after_story_hash" to "373:abc"),
            RelevancePress.params(press),
        )
        // Test_Relevance.kt: Undo sends the value from before, with what the press moved, in that list.
        val undo = RelevancePress.undo(press, "[]")
        assertEquals(
            listOf("story_hash" to "373:abc", "value" to "0", "snapshot" to "snap1", "undo_moved" to "[]"),
            RelevancePress.params(undo),
        )
        assertEquals(RelevancePress.Notice(R.string.relevance_undone, null, undo = false), RelevancePress.savedNotice(undo, 0))
        assertEquals(RelevancePress.Notice(R.plurals.relevance_moved_up, 3, undo = true), RelevancePress.savedNotice(press, 3))
        assertEquals(RelevancePress.Notice(R.string.relevance_got_more, null, undo = true), RelevancePress.savedNotice(press, 0))
        val cleared = RelevancePress.Press("373:abc", before = -1, after = 0)
        assertEquals(R.string.relevance_cleared_less, RelevancePress.savedNotice(cleared, 0).text)
        // Test_Relevance.kt: a press made outside a list in relevance order names no snapshot.
        assertEquals(listOf("story_hash" to "373:abc", "value" to "0"), RelevancePress.params(cleared))
    }

    @Test
    fun test_a_press_on_a_team_site_is_the_teams_and_says_who_chose_it() {
        assertEquals(R.string.relevance_more_team, RelevancePress.words(1, 0, onTeam = true, votedBy = null, viewer = "maya").title)
        val mine = RelevancePress.words(-1, -1, onTeam = true, votedBy = "maya", viewer = "maya")
        assertEquals(RelevancePress.Words(R.string.relevance_clear_less_team, R.string.relevance_you_chose_team, null), mine)
        val theirs = RelevancePress.words(-1, -1, onTeam = true, votedBy = "devon", viewer = "maya")
        assertEquals(RelevancePress.Words(R.string.relevance_clear_less_team, R.string.relevance_teammate_chose_team, "devon"), theirs)
        assertEquals(
            RelevancePress.Words(R.string.relevance_clear_more, R.string.relevance_chosen, null),
            RelevancePress.words(1, 1, false, null, "maya"),
        )
        // Test_Relevance.kt: a teammate's press heard live, whose username may hold a colon.
        assertEquals(
            RelevancePress.Vote("459:14f8ad", -1, 24, "dev:on"),
            RelevancePress.voteMessage("relevance:vote:459:14f8ad:-1:24:dev:on"),
        )
        assertNull(RelevancePress.voteMessage("relevance:vote:459:14f8ad:5:24:devon"))
        assertNull(RelevancePress.voteMessage("story:read:459:14f8ad"))
    }

    @Test
    fun test_a_failed_press_goes_back_to_what_the_server_holds_and_a_teammates_press_waits_behind_ours() {
        val store = RelevancePress.Store()
        assertEquals(1, store.send("s", -1, held = RelevancePress.Store.Held(0, null)))
        assertEquals(-1, store.shown("s"))
        // Test_Relevance.kt: a teammate's press heard now is what a failure goes back to.
        assertTrue(store.heard("s", RelevancePress.Store.Held(1, "devon")))
        assertEquals(-1, store.shown("s"))
        assertEquals(RelevancePress.Store.Answered(latest = true, held = RelevancePress.Store.Held(1, "devon"), next = null), store.failed("s"))
        assertNull(store.shown("s"))
        assertFalse(store.heard("s", RelevancePress.Store.Held(0, null)))
    }

    @Test
    fun test_stories_a_press_moved_go_to_their_new_group_below_the_reader_only() {
        val list = RelevanceList("folder:Reading", collapsed = setOf(-2))
        list.takeAnswer(answer(cursor = "${rank(0, 50)}:373:abc"))
        list.noteStories(listOf(story("near", 0, 60), story("far", 0, 55)))
        // Test_Relevance.kt: a loaded story placed above the paging moves; one placed below it leaves until a page brings
        // it; one not loaded is fetched or paged to; a collapsed group only changes the counts.
        val up = RelevanceList.Moved("near", 1, rank(1, 60))
        val down = RelevanceList.Moved("far", -1, rank(-1, 55))
        assertEquals(RelevanceList.Place.MOVE, list.place(up))
        assertEquals(RelevanceList.Place.LEAVE, list.place(down))
        assertEquals(RelevanceList.Place.FETCH, list.place(RelevanceList.Moved("other", 1, rank(1, 1))))
        assertEquals(RelevanceList.Place.NONE, list.place(RelevanceList.Moved("other", -1, rank(-1, 1))))
        assertEquals(RelevanceList.Place.COLLAPSED, list.place(RelevanceList.Moved("far", -2, rank(-2, 1))))
        val promoted = RelevanceList.Moved("fetched", 0, rank(0, 58))
        assertTrue(
            list.takeMoves(
                "snap1",
                mapOf("1" to 1, "0" to 9),
                null,
                listOf(up to RelevanceList.Place.MOVE, down to RelevanceList.Place.LEAVE, promoted to RelevanceList.Place.FETCH),
            ),
        )
        assertEquals(1, list.tierOf("near"))
        assertFalse(list.isLoaded("far"))
        assertEquals(1, list.counts(listOf(RelevanceList.Shown("near", false))).first[1])
        // Test_Relevance.kt: a story fetched into the list after a press counts in its group as an unread story there.
        assertEquals(0, list.tierOf("fetched"))
        assertEquals(8, list.counts(listOf(RelevanceList.Shown("fetched", true))).first[0])
    }

    @Test
    fun test_an_answer_for_a_snapshot_the_list_no_longer_holds_moves_nothing() {
        val list = RelevanceList("folder:Reading")
        list.takeAnswer(answer(cursor = null, snapshot = "snap2"))
        list.noteStories(listOf(story("a", 0, 5)))
        val moved = RelevanceList.Moved("a", 2, rank(2, 5))
        assertFalse(list.takeMoves("snap1", mapOf("2" to 7), 0, listOf(moved to RelevanceList.Place.MOVE)))
        assertFalse(list.takeMoves(null, mapOf("2" to 7), 0, listOf(moved to RelevanceList.Place.MOVE)))
        assertEquals(0, list.tierOf("a"))
        assertEquals(3, list.counts(emptyList()).first[2])
    }

    @Test
    fun test_only_the_newest_press_in_a_list_moves_stories_while_its_snapshot_is_open() {
        val store = RelevancePress.Store()
        val first = store.send("a", 1, inList = true, held = RelevancePress.Store.Held(0, null))!!
        val second = store.send("b", -1, inList = true, held = RelevancePress.Store.Held(0, null))!!
        // Test_Relevance.kt: the first press answered after the second was made moves nothing, and still saves.
        assertFalse(store.moves(first, "snap1", "snap1"))
        assertTrue(store.saved("a", RelevancePress.Store.Held(1, "maya"))!!.latest)
        assertTrue(store.moves(second, "snap1", "snap1"))
        // Test_Relevance.kt: the list was opened again since (a new snapshot), or the press named none.
        assertFalse(store.moves(second, "snap1", "snap2"))
        assertFalse(store.moves(second, null, null))
        // Test_Relevance.kt: a press outside a list in relevance order leaves the newest list press as it was.
        store.send("c", 1, inList = false, held = RelevancePress.Store.Held(0, null))
        assertTrue(store.moves(second, "snap1", "snap1"))
    }

    @Test
    fun test_one_press_per_story_goes_at_a_time_and_the_latest_choice_goes_after_its_answer_when_it_still_differs() {
        val store = RelevancePress.Store()
        val started = mutableListOf<String>()
        assertEquals(1, store.send("s", 1, held = RelevancePress.Store.Held(0, null)))
        // Test_Relevance.kt: Less, then a clear, made while More is out wait, the latest replacing the earlier, and
        // every copy shows the latest.
        assertNull(store.send("s", -1, held = RelevancePress.Store.Held(0, null)) { started += "less $it" })
        assertNull(store.send("s", 0, held = RelevancePress.Store.Held(0, null)) { started += "clear $it" })
        assertEquals(0, store.shown("s"))
        // Test_Relevance.kt: a press of another story goes at once.
        assertEquals(2, store.send("t", 1, held = RelevancePress.Store.Held(0, null)))
        val more = store.saved("s", RelevancePress.Store.Held(1, "maya"))!!
        assertFalse(more.latest)
        assertTrue(started.isEmpty())
        more.next!!.invoke()
        assertEquals(listOf("clear 3"), started)
        assertEquals(0, store.shown("s"))
        assertEquals(RelevancePress.Store.Answered(latest = true, held = RelevancePress.Store.Held(0, "maya"), next = null), store.saved("s", RelevancePress.Store.Held(0, "maya")))
        assertNull(store.shown("s"))
        // Test_Relevance.kt: a choice back at what the server holds once the answer comes is never sent.
        assertNull(store.send("t", 0, held = RelevancePress.Store.Held(0, null)) { started += "clear t" })
        assertNull(store.send("t", 1, held = RelevancePress.Store.Held(0, null)) { started += "more t" })
        val settled = store.saved("t", RelevancePress.Store.Held(1, "maya"))!!
        assertNull(settled.next)
        assertFalse(settled.latest)
        assertNull(store.shown("t"))
        assertEquals(listOf("clear 3"), started)
    }

    @Test
    fun test_a_list_paged_to_its_end_says_why_it_ends_as_the_web_does() {
        // Test_Relevance.kt: a snapshot the server no longer keeps ends the list with a refresh, and nothing else.
        val expired = RelevanceList("feed:373")
        expired.takeAnswer(answer(cursor = "c1"))
        assertEquals(emptyList<RelevanceList.EndLine>(), expired.endLines(emptyList()))
        expired.takeAnswer(RelevanceList.Answer(null, null, null, null, null, true, "snapshot_expired"))
        assertEquals(listOf(RelevanceList.EndLine(RelevanceList.EndLine.Kind.REFUSED)), expired.endLines(emptyList()))
        // Test_Relevance.kt: with only collapsed groups left unread, the line counts them and offers to show them.
        val collapsed = RelevanceList("feed:373", collapsed = setOf(0, -2))
        collapsed.takeAnswer(
            RelevanceList.Answer("relevance", "s", null, mapOf("2" to 0, "0" to 1200, "-2" to 4), 0, older = true, refused = null),
        )
        assertEquals(
            listOf(
                RelevanceList.EndLine(RelevanceList.EndLine.Kind.COLLAPSED, 1204, 2),
                RelevanceList.EndLine(RelevanceList.EndLine.Kind.OLDER),
            ),
            collapsed.endLines(emptyList()),
        )
        // Test_Relevance.kt: an open group with unread stories says nothing of the collapsed ones.
        val open = RelevanceList("feed:373", collapsed = setOf(-2))
        open.takeAnswer(RelevanceList.Answer("relevance", "s", null, mapOf("0" to 3, "-2" to 4), 0, older = false, refused = null))
        assertEquals(emptyList<RelevanceList.EndLine>(), open.endLines(emptyList()))
    }

    private fun page(vararg votes: Pair<String, Int>) =
        StoriesResponse().apply {
            stories =
                votes
                    .map { (hash, vote) ->
                        Story().apply {
                            storyHash = hash
                            relevanceVote = vote
                            relevanceVotedBy = if (vote == 0) null else "maya"
                        }
                    }.toTypedArray()
        }

    @Test
    fun test_what_is_kept_about_relevance_belongs_to_the_account_and_stays_small() {
        RelevanceLists.clear()
        val prefs = mockk<PrefsRepo>(relaxed = true)
        every { prefs.getString("relevance_collapsed:folder:Reading", any()) } returns "0"
        val asked = RelevanceLists.generation
        // Test_Relevance.kt: a page of stories without a press keeps nothing; a press is kept until it is cleared.
        RelevanceLists.takePage(asked, null, page("1:a" to 0, "1:b" to 0, "1:c" to 1))
        assertEquals(1, RelevanceLists.keptVotes())
        assertEquals(1, RelevanceLists.held("1:c").value)
        RelevanceLists.setHeld("1:c", RelevancePress.Store.Held(0, "maya"))
        assertEquals(0, RelevanceLists.keptVotes())
        // Test_Relevance.kt: only the most recent presses are kept.
        RelevanceLists.takePage(asked, null, page(*(0..RelevanceLists.MAX_VOTES).map { "2:$it" to -1 }.toTypedArray()))
        assertEquals(RelevanceLists.MAX_VOTES, RelevanceLists.keptVotes())
        assertEquals(0, RelevanceLists.held("2:0").value)
        // Test_Relevance.kt: signing out forgets the account's lists, presses and collapsed groups as read.
        val reading = RelevanceLists.list(FeedSet.folder("Reading", setOf("1")), prefs)!!
        reading.toggle(2)
        RelevanceLists.presses.send("1:d", 1, held = RelevancePress.Store.Held(0, null))
        RelevanceLists.clear()
        assertEquals(0, RelevanceLists.keptVotes())
        assertNull(RelevanceLists.peek(FeedSet.folder("Reading", setOf("1"))))
        assertNull(RelevanceLists.presses.shown("1:d"))
        assertNull(RelevanceLists.presses.saved("1:d", RelevancePress.Store.Held(1, "maya")))
        assertEquals(setOf(0), RelevanceLists.list(FeedSet.folder("Reading", setOf("1")), prefs)!!.collapsed)
        // Test_Relevance.kt: a page asked for before signing out leaves the next account's state alone.
        assertFalse(RelevanceLists.takePage(asked, null, page("3:a" to 1)))
        assertEquals(0, RelevanceLists.keptVotes())
        // Test_Relevance.kt: only the most recent lists are kept.
        val first = RelevanceLists.list(FeedSet.singleFeed("100"), prefs)
        (101..100 + RelevanceLists.MAX_LISTS).forEach { RelevanceLists.list(FeedSet.singleFeed(it.toString()), prefs) }
        assertNull(RelevanceLists.peek(FeedSet.singleFeed("100")))
        assertTrue(first != null)
        RelevanceLists.clear()
    }

    @Test
    fun test_a_story_moved_into_a_collapsed_group_leaves_the_list_and_undo_brings_it_back_by_fetching_it() {
        val list = RelevanceList("folder:Reading", collapsed = setOf(-2))
        list.takeAnswer(answer(cursor = "${rank(0, 50)}:373:abc"))
        list.noteStories(listOf(story("a", 0, 60)))
        val down = RelevanceList.Moved("a", -2, rank(-2, 60))
        assertEquals(RelevanceList.Place.COLLAPSED, list.place(down))
        assertTrue(list.takeMoves("snap1", null, null, listOf(down to RelevanceList.Place.COLLAPSED)))
        // Test_Relevance.kt: its session row was deleted with it, so the list no longer counts it as loaded.
        assertFalse(list.isLoaded("a"))
        // Test_Relevance.kt: Undo puts it back above the paging, which a fetch does, since no row is left to move.
        assertEquals(RelevanceList.Place.FETCH, list.place(RelevanceList.Moved("a", 0, rank(0, 60))))
    }

    @Test
    fun test_a_press_going_out_never_waits_on_the_lists_lock() {
        RelevanceLists.clear()
        val held = RelevanceLists.held("1:a")
        val sent = CountDownLatch(1)
        val pressing =
            Thread {
                RelevanceLists.presses.send("1:a", 1, held = held)
                sent.countDown()
            }
        // Test_Relevance.kt: the story list drawing a row holds the lists' lock while it reads the press store
        // (RelevanceLists.shownVote), so a press, which holds the store's lock, must not need the lists' lock too.
        synchronized(RelevanceLists) {
            pressing.start()
            assertTrue("a press waited on the lists' lock", sent.await(5, TimeUnit.SECONDS))
        }
        pressing.join()
        RelevanceLists.clear()
    }
}
