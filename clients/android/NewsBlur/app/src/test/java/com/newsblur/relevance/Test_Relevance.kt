package com.newsblur.relevance

import com.newsblur.R
import com.newsblur.util.FeedSet
import com.newsblur.util.StoryOrder
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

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
    fun test_the_latest_press_decides_a_failed_one_goes_back_and_a_teammates_press_waits_behind_ours() {
        val store = RelevancePress.Store()
        val first = store.send("s", 1) { RelevancePress.Store.Held(0, null) }
        val second = store.send("s", -1) { RelevancePress.Store.Held(99, null) }
        assertEquals(-1, store.shown("s"))
        // Test_Relevance.kt: the first press answering never shows over the second.
        assertFalse(store.saved("s", first, RelevancePress.Store.Held(1, "maya")))
        assertEquals(-1, store.shown("s"))
        // Test_Relevance.kt: a teammate's press heard now is what a failure goes back to.
        assertTrue(store.heard("s", RelevancePress.Store.Held(1, "devon")))
        assertEquals(-1, store.shown("s"))
        assertEquals(RelevancePress.Store.Held(1, "devon"), store.failed("s", second))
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
        list.takeMoves(mapOf("1" to 1, "0" to 9), null, listOf(up to RelevanceList.Place.MOVE, down to RelevanceList.Place.LEAVE))
        assertEquals(1, list.tierOf("near"))
        assertFalse(list.isLoaded("far"))
        assertEquals(1, list.counts(listOf(RelevanceList.Shown("near", false))).first[1])
    }
}
