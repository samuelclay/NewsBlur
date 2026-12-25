package com.newsblur.realtime

import android.content.ContentValues
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.text.TextUtils
import com.newsblur.database.BlurDatabase
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.database.DatabaseConstants
import com.newsblur.domain.Feed
import com.newsblur.domain.Story
import com.newsblur.network.FeedApi
import com.newsblur.network.NewsBlurSocketClient
import com.newsblur.network.StoryApi
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.network.domain.UnreadCountResponse
import com.newsblur.network.domain.UnreadStoryHashesResponse
import com.newsblur.preference.PrefsRepo
import com.newsblur.relevance.RelevanceList
import com.newsblur.relevance.RelevanceLists
import com.newsblur.realtime.RealtimeUpdates.NewStories
import com.newsblur.service.NbSyncManager.UPDATE_METADATA
import com.newsblur.service.DefaultSyncServiceState
import com.newsblur.service.NbSyncManager.UPDATE_STORY
import com.newsblur.service.SyncServiceState
import com.newsblur.team.TeamFixture
import com.newsblur.team.TeamState
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadingAction
import com.newsblur.util.doLocal
import com.newsblur.util.ReadFilter
import com.newsblur.util.StateFilter
import com.newsblur.util.StoryOrder
import io.mockk.Runs
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.unmockkConstructor
import io.mockk.unmockkStatic
import io.mockk.verify
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.currentTime
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.sql.DriverManager
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import kotlin.random.Random

@OptIn(ExperimentalCoroutinesApi::class)
class Test_RealtimeUpdates {
    private val socket = mockk<NewsBlurSocketClient>(relaxed = true)
    private val prefs = mockk<PrefsRepo>(relaxed = true)
    private val db = mockk<BlurDatabaseHelper>(relaxed = true)
    private val feedApi = mockk<FeedApi>()
    private val storyApi = mockk<StoryApi>()
    private val syncState = mockk<SyncServiceState>(relaxed = true)

    // The longest jitter the subscriber count allows, so delays are deterministic.
    private val random =
        mockk<Random> {
            every { nextLong(any<Long>()) } answers { firstArg<Long>() - 1 }
        }
    private val updates = mutableListOf<Int>()
    private val countRequests = mutableListOf<Pair<Long, Set<String>>>()

    init {
        // RealtimeUpdates.kt logs connection changes through util/Log.java to android.util.Log.
        mockkStatic(android.util.Log::class)
        every { android.util.Log.i(any(), any()) } returns 0
        every { android.util.Log.w(any(), any<String>()) } returns 0
        every { android.util.Log.d(any(), any()) } returns 0
        every { db.getUntriedActionCount() } returns 0
        every { db.isStoryInReadingSession(any()) } returns false
        every { db.getReadingSessionStoryHashes(any()) } returns emptySet()
        every { db.isStoryRead(any()) } returns false
        every { db.getFeed(any()) } returns null
        every { prefs.getStateFilter() } returns StateFilter.SOME
        every { prefs.getReadFilter(any()) } returns ReadFilter.UNREAD
        every { prefs.getStoryOrder(any()) } returns StoryOrder.NEWEST
        every { prefs.isNewStoriesPillEnabled() } returns true
        every { db.storyHashesWithoutLocalCopy(any()) } returns emptySet()
        coEvery { feedApi.getFeedUnreadCounts(any()) } returns UnreadCountResponse()
    }

    private fun TestScope.realtime(
        dbHelper: BlurDatabaseHelper = db,
        state: SyncServiceState = syncState,
        team: TeamState? = null,
    ): RealtimeUpdates {
        val clock = { EPOCH + currentTime }
        every { prefs.getLastSyncTime() } answers { clock() }
        coEvery { feedApi.getFeedUnreadCounts(any()) } answers {
            countRequests += currentTime to firstArg<MutableSet<String>>().toSet()
            UnreadCountResponse()
        }
        return RealtimeUpdates(
            socketClient = socket,
            prefsRepo = prefs,
            dbHelper = dbHelper,
            feedApi = feedApi,
            storyApi = storyApi,
            syncServiceState = state,
            scope = backgroundScope,
            clock = clock,
            random = random,
            requestSync = {},
            submitUpdate = { updates += it },
            team = { team },
        ).also { it.onLiveChanged(true) }
    }

    // RealtimeUpdates.kt runs in backgroundScope, which TestScope.advanceUntilIdle() doesn't wait for.
    private fun TestScope.settle() {
        advanceTimeBy(2 * 60 * 1000L)
        runCurrent()
    }

    private fun RealtimeUpdates.send(
        event: String,
        channel: String,
        message: String,
    ) = handle(RealtimeMessage.parse(event, listOf(channel, message))!!)

    private fun story(
        hash: String,
        score: Int = 0,
        read: Boolean = false,
        secondsAgo: Long = 60,
    ) = Story().apply {
        storyHash = hash
        feedId = hash.substringBefore(':')
        // StoryTypeAdapter.java parses story_timestamp into milliseconds.
        timestamp = (EPOCH / 1000 - secondsAgo) * 1000
        intelligence.intelligenceFeed = score
        this.read = read
    }

    @Test
    fun test_sort_again_is_offered_only_for_the_open_lists_snapshot() =
        runTest {
            every { prefs.getString(any(), any()) } returns "none"
            RelevanceLists.clear()
            try {
                val open = FeedSet.singleFeed("69")
                val other = FeedSet.singleFeed("70")
                val openList = RelevanceLists.list(open, prefs)!!
                val otherList = RelevanceLists.list(other, prefs)!!
                openList.takeAnswer(RelevanceList.Answer("relevance", "snapA", "cursor", null, null, null, null, ranking = 3))
                otherList.takeAnswer(RelevanceList.Answer("relevance", "snapB", "cursor", null, null, null, null, ranking = 2))
                val realtime = realtime()
                realtime.setOpenStoryList(open)
                updates.clear()
                // Test_RealtimeUpdates.kt: a list not open, or another snapshot, hears nothing and nothing redraws.
                realtime.send("user:update", "sam", "relevance:ranked:snapB")
                realtime.send("user:update", "sam", "relevance:ranked:snapZ")
                assertFalse(otherList.ranked)
                assertEquals(RelevanceList.Intro.Line(RelevanceList.Intro.LineKind.RANKING, 3), openList.intro(emptyList(), dismissed = true).line)
                assertTrue(updates.isEmpty())
                realtime.send("user:update", "sam", "relevance:ranked:snapA")
                assertEquals(RelevanceList.Intro.Line(RelevanceList.Intro.LineKind.RANKED, 3), openList.intro(emptyList(), dismissed = true).line)
                assertEquals(listOf(UPDATE_STORY), updates)
                // Test_RealtimeUpdates.kt: Sort again opens the list afresh, with a new snapshot not yet ranked.
                openList.restart()
                assertEquals(null, openList.intro(emptyList(), dismissed = true).line)
            } finally {
                RelevanceLists.clear()
            }
        }

    private fun rank(
        tier: Int,
        offset: Long,
    ) = (tier + 2) * com.newsblur.relevance.RelevanceRules.TIER_SPAN + offset

    private fun Story.placed(
        tier: Int,
        offset: Long,
    ) = apply {
        relevanceTier = tier
        relevanceRank = rank(tier, offset)
    }

    // Test_RealtimeUpdates.kt: a folder open in relevance order, paged to a story of the Neutral group (offset 50).
    private fun relevanceFolder(): Pair<FeedSet, RelevanceList> {
        every { prefs.getString(any(), any()) } returns "none"
        val folder = FeedSet.folder("Reading", linkedSetOf("1", "2"))
        val list = RelevanceLists.list(folder, prefs)!!
        list.takeAnswer(RelevanceList.Answer("relevance", "snap1", "${rank(0, 50)}:1:last", mapOf("0" to 5), 0, false, null))
        return folder to list
    }

    private fun RealtimeUpdates.announce(vararg hashes: String) {
        val now = EPOCH / 1000
        for (hash in hashes) send("feed:story:new", "${hash.substringBefore(':')}:story", "$hash,$now")
    }

    @Test
    fun test_new_stories_of_a_list_in_relevance_order_are_asked_with_its_snapshot_and_any_other_order_asks_as_before() =
        runTest {
            RelevanceLists.clear()
            try {
                val (folder, list) = relevanceFolder()
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                val asked = mutableListOf<List<Pair<String, String>>>()
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    asked += thirdArg<List<Pair<String, String>>>()
                    StoriesResponse().apply {
                        relevanceCounts = mapOf("0" to 7)
                        stories = arrayOf(story("1:above").placed(0, 60), story("2:below").placed(0, 40), story("1:unplaced"))
                    }
                }
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:above", "2:below", "1:unplaced")
                settle()
                assertEquals(listOf(listOf("order" to "relevance", "relevance_snapshot" to "snap1", "f" to "1", "f" to "2")), asked)
                // Test_RealtimeUpdates.kt: only a story placed above where paging has reached waits for the pill; the
                // one below it is left for paging, and the counts hold them both.
                assertEquals(listOf("1:above"), realtime.newStories.value.storyHashes)
                assertEquals(7, list.counts(emptyList()).first[0])
                // Test_RealtimeUpdates.kt: the same list in Newest first asks exactly as it always has.
                every { prefs.getStoryOrder(any()) } returns StoryOrder.NEWEST
                realtime.clearOpenStoryList(folder)
                realtime.setOpenStoryList(folder)
                realtime.announce("2:newest")
                settle()
                assertEquals(emptyList<Pair<String, String>>(), asked.last())
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_an_order_out_of_date_places_no_new_story_and_says_so_with_refresh() =
        runTest {
            RelevanceLists.clear()
            try {
                val (folder, list) = relevanceFolder()
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    StoriesResponse().apply {
                        message = "Refresh to see the latest order."
                        relevanceReason = "snapshot_expired"
                        stories = arrayOf(story("1:late"))
                    }
                }
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:late")
                settle()
                assertEquals(0, realtime.newStories.value.count)
                assertEquals(RelevanceList.Intro.Line(RelevanceList.Intro.LineKind.STALE), list.intro(emptyList(), dismissed = true).line)
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_the_pills_tap_puts_each_new_story_at_its_place_in_its_group_once() =
        runTest {
            RelevanceLists.clear()
            try {
                val (folder, list) = relevanceFolder()
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    StoriesResponse().apply { stories = arrayOf(story("1:above").placed(1, 70), story("2:top").placed(2, 80)) }
                }
                val added = mutableListOf<Map<String, Long>>()
                every { db.placeRelevanceMoves(7L, any(), any(), any(), any(), any(), any()) } answers {
                    if (!secondArg<java.util.function.BooleanSupplier>().asBoolean) return@answers false
                    added += arg<Map<String, Long>>(4)
                    arg<Runnable>(6).run()
                    true
                }
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:above", "2:top")
                settle()
                assertEquals(listOf("2:top", "1:above").sorted(), realtime.newStories.value.storyHashes.sorted())
                assertEquals(listOf("2:top", "1:above").sorted(), realtime.placeNewStoriesForTap(folder, 7L)?.sorted())
                assertEquals(listOf(mapOf("1:above" to rank(1, 70), "2:top" to rank(2, 80))), added)
                assertEquals(1, list.tierOf("1:above"))
                assertEquals(0, realtime.newStories.value.count)
                // Test_RealtimeUpdates.kt: each is placed once; a second tap has nothing left to place.
                assertEquals(emptyList<String>(), realtime.placeNewStoriesForTap(folder, 7L))
            } finally {
                RelevanceLists.clear()
            }
        }

    // Test_RealtimeUpdates.kt: the tap's write to the reading session (session 7), recording each story placed.
    private fun placesInSession(added: MutableList<Map<String, Long>>) {
        every { db.placeRelevanceMoves(7L, any(), any(), any(), any(), any(), any()) } answers {
            if (!secondArg<java.util.function.BooleanSupplier>().asBoolean) return@answers false
            added += arg<Map<String, Long>>(4)
            arg<Runnable>(6).run()
            true
        }
    }

    @Test
    fun test_a_new_story_waits_for_the_first_pages_snapshot_and_is_then_placed_by_the_tap() =
        runTest {
            RelevanceLists.clear()
            try {
                every { prefs.getString(any(), any()) } returns "none"
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                val folder = FeedSet.folder("Reading", linkedSetOf("1", "2"))
                // Test_RealtimeUpdates.kt: the list's first page is on its way (SyncService.kt restarts the list).
                val list = RelevanceLists.list(folder, prefs)!!
                val asked = mutableListOf<List<Pair<String, String>>>()
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    asked += thirdArg<List<Pair<String, String>>>()
                    StoriesResponse().apply { stories = arrayOf(story("1:early").placed(0, 60)) }
                }
                val added = mutableListOf<Map<String, Long>>()
                placesInSession(added)
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:early")
                settle()
                assertTrue(asked.isEmpty())
                assertEquals(0, realtime.newStories.value.count)
                list.takeAnswer(RelevanceList.Answer("relevance", "snap1", "${rank(0, 50)}:1:last", mapOf("0" to 5), 0, false, null))
                settle()
                assertEquals(listOf(listOf("order" to "relevance", "relevance_snapshot" to "snap1", "f" to "1", "f" to "2")), asked)
                assertEquals(listOf("1:early"), realtime.newStories.value.storyHashes)
                assertEquals(listOf("1:early"), realtime.placeNewStoriesForTap(folder, 7L))
                assertEquals(listOf(mapOf("1:early" to rank(0, 60))), added)
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_new_stories_waiting_on_a_first_page_that_fails_are_counted_and_the_tap_opens_the_list_afresh_with_nothing_running_meanwhile() =
        runTest {
            RelevanceLists.clear()
            try {
                every { prefs.getString(any(), any()) } returns "none"
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                // Test_RealtimeUpdates.kt: every look at the waiting stories asks this first, so it counts them.
                var looks = 0
                every { prefs.isNewStoriesPillEnabled() } answers {
                    looks += 1
                    true
                }
                val folder = FeedSet.folder("Reading", linkedSetOf("1", "2"))
                val list = RelevanceLists.list(folder, prefs)!!
                val asked = mutableListOf<List<String>>()
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    asked += firstArg<List<String>>()
                    StoriesResponse().apply { stories = emptyArray() }
                }
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:early")
                settle()
                val waiting = looks
                settle()
                settle()
                assertEquals(waiting, looks)
                assertEquals(0, realtime.newStories.value.count)
                // Test_RealtimeUpdates.kt: the first page doesn't come (SyncService.kt), so the story is counted unplaced.
                list.firstPageFailed()
                settle()
                assertEquals(1, realtime.newStories.value.count)
                assertTrue(asked.isEmpty())
                val counted = looks
                settle()
                settle()
                assertEquals(counted, looks)
                assertEquals(null, realtime.placeNewStoriesForTap(folder, 7L))
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_new_stories_counted_after_a_failed_first_page_are_fetched_with_the_snapshot_a_refresh_brings() =
        runTest {
            RelevanceLists.clear()
            try {
                every { prefs.getString(any(), any()) } returns "none"
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                val folder = FeedSet.folder("Reading", linkedSetOf("1", "2"))
                val list = RelevanceLists.list(folder, prefs)!!
                val asked = mutableListOf<List<Pair<String, String>>>()
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    asked += thirdArg<List<Pair<String, String>>>()
                    StoriesResponse().apply { stories = arrayOf(story("1:early").placed(0, 60)) }
                }
                val added = mutableListOf<Map<String, Long>>()
                placesInSession(added)
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:early")
                settle()
                list.firstPageFailed()
                settle()
                assertEquals(1, realtime.newStories.value.unfetchedCount)
                // Test_RealtimeUpdates.kt: the reader refreshes, and the first page asked again answers.
                list.restart()
                list.takeAnswer(RelevanceList.Answer("relevance", "snap1", "${rank(0, 50)}:1:last", mapOf("0" to 5), 0, false, null))
                settle()
                assertEquals(listOf(listOf("order" to "relevance", "relevance_snapshot" to "snap1", "f" to "1", "f" to "2")), asked)
                assertEquals(NewStories(folder, listOf("1:early"), NewStories.Placement.TOP), realtime.newStories.value)
                assertEquals(listOf("1:early"), realtime.placeNewStoriesForTap(folder, 7L))
                assertEquals(listOf(mapOf("1:early" to rank(0, 60))), added)
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_stories_counted_after_a_failed_first_page_stay_counted_while_their_placement_is_asked_and_a_tap_meanwhile_opens_the_list_afresh() =
        runTest {
            RelevanceLists.clear()
            try {
                every { prefs.getString(any(), any()) } returns "none"
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                val folder = FeedSet.folder("Reading", linkedSetOf("1", "2"))
                val list = RelevanceLists.list(folder, prefs)!!
                // Test_RealtimeUpdates.kt: the placement's answer is held until the test lets it go.
                val placement = CompletableDeferred<StoriesResponse>()
                val asked = mutableListOf<List<String>>()
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } coAnswers {
                    asked += firstArg<List<String>>()
                    placement.await()
                }
                val added = mutableListOf<Map<String, Long>>()
                placesInSession(added)
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:early")
                settle()
                list.firstPageFailed()
                settle()
                assertEquals(1, realtime.newStories.value.count)
                // Test_RealtimeUpdates.kt: a refresh brings the snapshot, and the story's placement is asked.
                list.restart()
                list.takeAnswer(RelevanceList.Answer("relevance", "snap1", "${rank(0, 50)}:1:last", mapOf("0" to 5), 0, false, null))
                settle()
                assertEquals(listOf(listOf("1:early")), asked)
                // Test_RealtimeUpdates.kt: while it is out the pill still counts the story, and a tap opens the list afresh.
                assertEquals(1, realtime.newStories.value.count)
                assertEquals(null, realtime.placeNewStoriesForTap(folder, 7L))
                // Test_RealtimeUpdates.kt: the list opens afresh (ItemsList.java restartReadingSession, then SyncService.kt's
                // first page), and the placement answers after: it places nothing and the pill stays down.
                realtime.resetNewStories(folder)
                list.restart()
                placement.complete(StoriesResponse().apply { stories = arrayOf(story("1:early").placed(0, 60)) })
                settle()
                assertEquals(0, realtime.newStories.value.count)
                assertTrue(added.isEmpty())
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_a_new_story_fetched_before_the_list_started_again_has_the_tap_open_the_list_afresh() =
        runTest {
            RelevanceLists.clear()
            try {
                val (folder, list) = relevanceFolder()
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    StoriesResponse().apply { stories = arrayOf(story("1:arrived").placed(0, 60)) }
                }
                val added = mutableListOf<Map<String, Long>>()
                placesInSession(added)
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:arrived")
                settle()
                assertEquals(listOf("1:arrived"), realtime.newStories.value.storyHashes)
                // Test_RealtimeUpdates.kt: the list's first page comes again, with another snapshot, before the tap.
                list.restart()
                list.takeAnswer(RelevanceList.Answer("relevance", "snap2", "${rank(0, 50)}:1:last", mapOf("0" to 6), 0, false, null))
                assertEquals(null, realtime.placeNewStoriesForTap(folder, 7L))
                assertTrue(added.isEmpty())
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_a_new_story_of_a_collapsed_group_only_counts_there_and_one_of_an_open_group_is_placed() =
        runTest {
            RelevanceLists.clear()
            try {
                every { prefs.getString(any(), any()) } returns "-1"
                every { prefs.getStoryOrder(any()) } returns StoryOrder.RELEVANCE
                val folder = FeedSet.folder("Reading", linkedSetOf("1", "2"))
                val list = RelevanceLists.list(folder, prefs)!!
                // Test_RealtimeUpdates.kt: paged to its end, Less relevant collapsed.
                list.takeAnswer(RelevanceList.Answer("relevance", "snap1", null, mapOf("0" to 5, "-1" to 2), 0, false, null))
                coEvery { storyApi.getStoriesByHash(any(), any(), any()) } answers {
                    StoriesResponse().apply {
                        relevanceCounts = mapOf("0" to 6, "-1" to 3)
                        stories = arrayOf(story("1:open").placed(0, 60), story("2:collapsed").placed(-1, 60))
                    }
                }
                val added = mutableListOf<Map<String, Long>>()
                placesInSession(added)
                val realtime = realtime()
                realtime.setOpenStoryList(folder)
                realtime.announce("1:open", "2:collapsed")
                settle()
                assertEquals(listOf("1:open"), realtime.newStories.value.storyHashes)
                assertEquals(3, list.counts(emptyList()).first[-1])
                assertEquals(listOf("1:open"), realtime.placeNewStoriesForTap(folder, 7L))
                assertEquals(listOf(mapOf("1:open" to rank(0, 60))), added)
                assertFalse(list.isLoaded("2:collapsed"))
            } finally {
                RelevanceLists.clear()
            }
        }

    @Test
    fun test_count_messages_in_a_burst_share_one_request() =
        runTest {
            val realtime = realtime()
            realtime.send("user:update", "sam", "feed:1")
            advanceTimeBy(500)
            realtime.send("user:update", "sam", "feed:2,3")
            settle()

            assertEquals(listOf(setOf("1", "2", "3")), countRequests.map { it.second })
        }

    @Test
    fun test_popular_feed_fetch_waits_its_jitter_without_holding_back_earlier_counts() =
        runTest {
            every { db.getFeed("1") } returns Feed().apply { subscribers = "6000" }
            val realtime = realtime()
            realtime.send("feed:update", "1", "story:new_count:2")
            realtime.send("user:update", "sam", "feed:2")
            settle()

            // reader.js waits up to num_subscribers * 10ms, so 6,000 subscribers spread over a minute.
            assertEquals(listOf(1_000L to setOf("2"), 60_000L to setOf("1")), countRequests)
        }

    @Test
    fun test_open_list_counts_wait_until_the_list_closes() =
        runTest {
            val realtime = realtime()
            val folder = FeedSet.folder("Tech", setOf("1", "2"))
            realtime.setOpenStoryList(folder)
            realtime.send("user:update", "sam", "feed:1,3")
            settle()
            assertEquals(listOf(setOf("3")), countRequests.map { it.second })

            realtime.clearOpenStoryList(folder)
            settle()
            assertEquals(listOf(setOf("3"), setOf("1")), countRequests.map { it.second })
        }

    @Test
    fun test_counts_wait_for_queued_actions_to_reach_the_server() =
        runTest {
            every { db.getUntriedActionCount() } returnsMany listOf(1, 0)
            val realtime = realtime()
            realtime.send("user:update", "sam", "feed:3")
            advanceTimeBy(1_500)
            assertTrue(countRequests.isEmpty())

            settle()
            assertEquals(listOf(setOf("3")), countRequests.map { it.second })
        }

    @Test
    fun test_remote_reads_apply_once_and_ignore_echoes_of_our_own() =
        runTest {
            every { db.isStoryRead("1:mine") } returns true
            every { db.isStoryRead("1:restored") } returns true
            val realtime = realtime()
            realtime.send("user:update", "sam", "story:read:1:mine")
            settle()
            verify(exactly = 0) { db.applyRemoteStoryReadHashes(any(), any()) }
            assertTrue(updates.isEmpty())

            realtime.send("user:update", "sam", "story:read:1:mine")
            realtime.send("user:update", "sam", "story:read:1:elsewhere")
            realtime.send("user:update", "sam", "story:unread:1:restored")
            settle()
            verify(exactly = 1) { db.applyRemoteStoryReadHashes(listOf("1:elsewhere"), true) }
            verify(exactly = 1) { db.applyRemoteStoryReadHashes(listOf("1:restored"), false) }
            assertEquals(listOf(UPDATE_STORY or UPDATE_METADATA), updates)
        }

    // ===== Team sites changed as a whole (TeamSiteFollow.kt) =====

    // Test_RealtimeUpdates.kt: the demo team's feed list (TeamFixture.kt): City Hall's 84 and 113 are shared team sites,
    // 373 is maya's own. Every follow below runs with the City Hall river and maya's own site open.
    private val team = TeamFixture.team()
    private val openRiver = FeedSet.folder("City Hall", setOf("84", "113", "373"))
    private val unreadAsked = mutableListOf<List<String>>()

    private fun answerUnread(vararg sites: Pair<String, List<Array<String>>>) {
        coEvery { storyApi.getUnreadStoryHashes(any(), any()) } answers {
            unreadAsked += firstArg<Collection<String>>().toList()
            UnreadStoryHashesResponse().apply {
                authenticated = true
                unreadHashes = mapOf(*sites)
            }
        }
    }

    private fun unreadAnswer(vararg sites: Pair<String, List<Array<String>>>) =
        UnreadStoryHashesResponse().apply {
            authenticated = true
            unreadHashes = mapOf(*sites)
        }

    private fun seconds(secondsAgo: Long) = (EPOCH / 1000 - secondsAgo).toString()

    private fun millis(secondsAgo: Long) = EPOCH - secondsAgo * 1000

    @Test
    fun test_a_teammates_whole_site_mark_reads_the_open_lists_stories_the_server_no_longer_lists() =
        runTest {
            answerUnread("84" to listOf(arrayOf("84:kept", seconds(30))), "113" to listOf(arrayOf("113:other", seconds(30))))
            every { db.getUnreadStoryTimestamps() } returns
                mapOf("84:marked" to millis(60), "84:kept" to millis(30), "113:other" to millis(30), "373:own" to millis(60))
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(openRiver)

            // A whole-site mark sends feed: with no story message before it (apps/team/reads.py publish_sites_changed).
            realtime.send("user:update", "maya", "feed:84")
            settle()

            assertEquals(listOf(listOf("84")), unreadAsked)
            verify { db.reconcileServerUnreadHashes(setOf("84:kept"), any(), any(), any()) }
            verify { db.markStoryHashesRead(setOf("84:marked"), any()) }
            assertTrue(UPDATE_STORY or UPDATE_METADATA in updates)
            // The open list's own count waits for story messages, which a whole-site mark never sends.
            assertTrue(countRequests.any { "84" in it.second })
        }

    @Test
    fun test_a_single_reads_own_feed_message_ones_own_sites_and_no_team_ask_nothing() =
        runTest {
            answerUnread("84" to emptyList())
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(openRiver)
            realtime.send("user:update", "maya", "story:read:84:one")
            realtime.send("user:update", "maya", "feed:84")
            realtime.send("user:update", "maya", "feed:373")
            realtime.send("user:update", "maya", "refresh:373")
            settle()
            assertTrue(unreadAsked.isEmpty())

            // Test_RealtimeUpdates.kt: the next feed: pairs with no story message, so it is a change to the whole site.
            realtime.send("user:update", "maya", "feed:84")
            settle()
            assertEquals(listOf(listOf("84")), unreadAsked)

            val casey = realtime(team = null)
            casey.setOpenStoryList(openRiver)
            casey.send("user:update", "casey", "refresh:84,113")
            casey.send("user:update", "casey", "reload:feeds")
            settle()
            assertEquals(listOf(listOf("84")), unreadAsked)
        }

    @Test
    fun test_an_undo_or_reload_follows_every_open_team_site_and_a_full_answer_speaks_only_inside_its_edge() =
        runTest {
            // Test_RealtimeUpdates.kt: 113's answer is full (500 stories, the newest 2 minutes old down to the oldest
            // listed), so a stored unread story older than its oldest listed one may simply have been cut off.
            val full = (0 until TeamSiteFollow.UNREAD_HASHES_PER_SITE).map { arrayOf("113:listed$it", seconds(120L + it)) }
            answerUnread("84" to listOf(arrayOf("84:restored", seconds(60))), "113" to full)
            every { db.getUnreadStoryTimestamps() } returns
                mapOf("113:newer" to millis(30), "113:beyond" to millis(5_000), "84:read-elsewhere" to millis(90))
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(openRiver)
            realtime.send("user:update", "maya", "reload:feeds")
            settle()

            assertEquals(setOf("84", "113"), unreadAsked.single().toSet())
            verify { db.markStoryHashesRead(setOf("113:newer", "84:read-elsewhere"), any()) }
            verify {
                db.reconcileServerUnreadHashes(
                    match { "84:restored" in it && it.size == 1 + TeamSiteFollow.UNREAD_HASHES_PER_SITE },
                    any(),
                    any(),
                    match { it.test("113", millis(30)) && !it.test("113", millis(5_000)) && it.test("84", millis(5_000)) },
                )
            }
        }

    @Test
    fun test_a_whole_site_change_waits_for_this_devices_queued_reads_to_reach_the_server() =
        runTest {
            every { db.getUntriedActionCount() } returnsMany listOf(1, 0)
            answerUnread("84" to emptyList())
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(openRiver)
            realtime.send("user:update", "maya", "feed:84")
            advanceTimeBy(1_500)
            assertTrue(unreadAsked.isEmpty())

            settle()
            assertEquals(listOf(listOf("84")), unreadAsked)
        }

    @Test
    fun test_the_sites_an_answer_leaves_out_are_asked_about_together_once_and_kept_as_they_are_while_still_left_out() =
        runTest {
            // Test_RealtimeUpdates.kt: asked with 84, the server leaves 113 and 295 out, as it does sites whose unread
            // stories training all hides or that have none (UserSubscription.subs_for_feeds). Asked without 84, it lists
            // every site asked, as it does when none of them has anything unread to list.
            var listsThem = true
            coEvery { storyApi.getUnreadStoryHashes(any(), any()) } answers {
                val asked = firstArg<Collection<String>>().toList()
                unreadAsked += asked
                when {
                    "84" in asked -> unreadAnswer("84" to listOf(arrayOf("84:kept", seconds(30))))
                    listsThem -> unreadAnswer(*asked.map { it to emptyList<Array<String>>() }.toTypedArray())
                    else -> unreadAnswer()
                }
            }
            every { db.getUnreadStoryTimestamps() } returns
                mapOf("84:kept" to millis(30), "113:quiet" to millis(60), "295:quiet" to millis(60))
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(FeedSet.folder("Harbor Dispatch", setOf("84", "113", "295", "373")))
            realtime.send("user:update", "maya", "refresh:84,113,295")
            settle()

            assertEquals(listOf(listOf("84", "113", "295"), listOf("113", "295")), unreadAsked)
            verify(exactly = 1) { db.markStoryHashesRead(setOf("113:quiet", "295:quiet"), any()) }

            // Test_RealtimeUpdates.kt: left out of the second answer too, the sites say nothing, so their stories stay.
            listsThem = false
            realtime.send("user:update", "maya", "refresh:84,113,295")
            settle()
            assertEquals(4, unreadAsked.size)
            verify(exactly = 1) { db.markStoryHashesRead(setOf("113:quiet", "295:quiet"), any()) }
            verify(exactly = 0) { db.markStoryHashesRead(match { "113:quiet" in it && it.size == 1 }, any()) }
        }

    @Test
    fun test_an_answer_that_waits_for_the_write_never_stores_over_a_newer_request() {
        // Test_RealtimeUpdates.kt: real threads, as in the app (Dispatchers.IO). The mark's answer comes back and waits
        // for the write while the Undo's request goes out; whichever writes first, the mark's answer must not store.
        val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
        try {
            every { prefs.getLastSyncTime() } answers { System.currentTimeMillis() }
            every { db.getUnreadStoryTimestamps() } returns mapOf("84:restored" to millis(60))
            val requested = CountDownLatch(1)
            val lockHeld = CountDownLatch(1)
            val asked = AtomicInteger()
            val writes = AtomicInteger()
            coEvery { storyApi.getUnreadStoryHashes(any(), any()) } answers {
                if (asked.incrementAndGet() == 1) {
                    // Test_RealtimeUpdates.kt: the mark's answer comes back once the write lock is taken elsewhere.
                    requested.countDown()
                    lockHeld.await(10, TimeUnit.SECONDS)
                    unreadAnswer("84" to emptyList())
                } else {
                    unreadAnswer("84" to listOf(arrayOf("84:restored", seconds(60))))
                }
            }
            every { db.markStoryHashesRead(any(), any()) } answers {
                writes.incrementAndGet()
                Unit
            }
            val realtime =
                RealtimeUpdates(
                    socketClient = socket,
                    prefsRepo = prefs,
                    dbHelper = db,
                    feedApi = feedApi,
                    storyApi = storyApi,
                    syncServiceState = syncState,
                    scope = scope,
                    clock = System::currentTimeMillis,
                    random = random,
                    requestSync = {},
                    submitUpdate = {},
                    team = { team },
                ).also { it.onLiveChanged(true) }
            realtime.setOpenStoryList(openRiver)
            val accountLock =
                RealtimeUpdates::class.java
                    .getDeclaredField("accountLock")
                    .apply { isAccessible = true }
                    .get(realtime)
            realtime.send("user:update", "maya", "feed:84")
            assertTrue(requested.await(10, TimeUnit.SECONDS))
            synchronized(accountLock) {
                lockHeld.countDown()
                // Test_RealtimeUpdates.kt: the mark's follow is back from its request and waits for the write.
                Thread.sleep(300)
                // Test_RealtimeUpdates.kt: the Undo's follow goes out past its pause and waits for the account.
                realtime.send("user:update", "maya", "feed:84")
                Thread.sleep(1_800)
            }
            waitFor { writes.get() >= 2 }
            verify(exactly = 0) { db.markStoryHashesRead(setOf("84:restored"), any()) }
        } finally {
            scope.cancel()
        }
    }

    @Test
    fun test_an_older_answer_never_overwrites_a_newer_one() =
        runTest {
            // Test_RealtimeUpdates.kt: devon marks MakeUseOf (84) read for the team, then presses Undo. The mark's
            // answer (nothing unread) is held on its way until after the Undo's answer (84:restored unread) is stored.
            every { db.getUnreadStoryTimestamps() } returns mapOf("84:restored" to millis(60))
            val markAnswer = CompletableDeferred<UnreadStoryHashesResponse>()
            coEvery { storyApi.getUnreadStoryHashes(any(), any()) } coAnswers {
                unreadAsked += firstArg<Collection<String>>().toList()
                if (unreadAsked.size == 1) markAnswer.await() else unreadAnswer("84" to listOf(arrayOf("84:restored", seconds(60))))
            }
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(openRiver)
            realtime.send("user:update", "maya", "feed:84")
            advanceTimeBy(1_500)
            runCurrent()
            realtime.send("user:update", "maya", "feed:84")
            advanceTimeBy(1_500)
            runCurrent()
            markAnswer.complete(unreadAnswer("84" to emptyList()))
            settle()

            assertEquals(listOf(listOf("84"), listOf("84")), unreadAsked)
            verify(exactly = 0) { db.markStoryHashesRead(setOf("84:restored"), any()) }
        }

    @Test
    fun test_a_story_message_heard_while_an_answer_is_on_its_way_asks_about_its_site_again() =
        runTest {
            // Test_RealtimeUpdates.kt: while the answer to a whole-site change is on its way, a teammate reads one of
            // 84's stories. The held answer may not hold that read, so 84 is asked about again and the new answer stores.
            every { db.getUnreadStoryTimestamps() } returns mapOf("84:restored" to millis(60))
            val firstAnswer = CompletableDeferred<UnreadStoryHashesResponse>()
            coEvery { storyApi.getUnreadStoryHashes(any(), any()) } coAnswers {
                unreadAsked += firstArg<Collection<String>>().toList()
                if (unreadAsked.size == 1) firstAnswer.await() else unreadAnswer("84" to listOf(arrayOf("84:restored", seconds(60))))
            }
            val realtime = realtime(team = team)
            realtime.setOpenStoryList(openRiver)
            realtime.send("user:update", "maya", "feed:84")
            advanceTimeBy(1_500)
            runCurrent()
            realtime.send("user:update", "maya", "story:read:84:other")
            runCurrent()
            firstAnswer.complete(unreadAnswer("84" to emptyList()))
            settle()

            assertEquals(listOf(listOf("84"), listOf("84")), unreadAsked)
            verify(exactly = 0) { db.markStoryHashesRead(setOf("84:restored"), any()) }
        }

    @Test
    fun test_focus_pill_keeps_only_unread_focus_stories_for_the_open_feed() =
        runTest {
            every { prefs.getStateFilter() } returns StateFilter.BEST
            every { db.isStoryInReadingSession("1:listed") } returns true
            val fetched = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                fetched += firstArg<List<String>>()
                StoriesResponse().apply {
                    stories =
                        arrayOf(
                            story("1:focus", score = 1, secondsAgo = 120),
                            story("1:newer-focus", score = 1, secondsAgo = 30),
                            story("1:neutral", score = 0),
                            story("1:read-elsewhere", score = 1, read = true),
                        )
                }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            for (hash in listOf("1:focus", "1:focus", "1:newer-focus", "1:neutral", "1:read-elsewhere", "1:listed")) {
                realtime.send("feed:story:new", "1:story", "$hash,$now")
            }
            realtime.send("feed:story:new", "1:story", "1:future,${now + 2 * 60 * 60}")
            realtime.send("feed:story:new", "2:story", "2:other-feed,$now")
            settle()

            assertEquals(listOf(listOf("1:focus", "1:newer-focus", "1:neutral", "1:read-elsewhere")), fetched)
            assertEquals(NewStories(feed, listOf("1:newer-focus", "1:focus"), NewStories.Placement.TOP), realtime.newStories.value)

            // Read on another device before the tap: an unread-only list no longer offers it.
            realtime.send("user:update", "sam", "story:read:1:focus")
            settle()
            assertEquals(listOf("1:newer-focus"), realtime.newStories.value.storyHashes)
        }

    // A story the reader's classifiers hide (a disliked tag, author or title) must never arrive through the pill,
    // even when the list is in the All state, which lists hidden stories too: Sam's S22 offered two Hoodline
    // stories his tag filters hide.
    @Test
    fun test_pill_never_offers_hidden_stories_even_in_the_all_state() =
        runTest {
            every { prefs.getStateFilter() } returns StateFilter.ALL
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                StoriesResponse().apply {
                    stories =
                        arrayOf(
                            story("1:hidden-by-tag", score = -1),
                            story("1:neutral", score = 0, secondsAgo = 30),
                        )
                }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            for (hash in listOf("1:hidden-by-tag", "1:neutral")) {
                realtime.send("feed:story:new", "1:story", "$hash,$now")
            }
            settle()

            assertEquals(listOf("1:neutral"), realtime.newStories.value.storyHashes)
        }

    // A list left open overnight once loaded every story announced since. Past the cap the pill keeps 20 loaded and
    // only counts announcements older than those, and a counted story read elsewhere leaves that count too.
    @Test
    fun test_pill_loads_up_to_its_cap_and_counts_older_arrivals() =
        runTest {
            val fetched = mutableListOf<String>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                fetched += firstArg<List<String>>()
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            val announced = (1..30).map { "1:story$it" }
            announced.take(25).forEach { realtime.send("feed:story:new", "1:story", "$it,$now") }
            settle()
            announced.drop(25).forEach { realtime.send("feed:story:new", "1:story", "$it,${now - 3_600}") }
            settle()

            assertEquals(RealtimeUpdates.NEW_STORIES_CAP, fetched.size)
            assertEquals(30, realtime.newStories.value.count)
            assertTrue(realtime.newStories.value.overCap)

            val unfetched = announced.first { it !in fetched }
            realtime.send("user:update", "sam", "story:read:$unfetched")
            settle()
            assertEquals(29, realtime.newStories.value.count)
            assertEquals(RealtimeUpdates.NEW_STORIES_CAP, fetched.size)
        }

    // "Show new stories as they arrive" off means no pill and no fetching of announced stories, and turning it
    // off while the pill shows drops what it held, fetched or only counted.
    @Test
    fun test_turning_off_new_stories_stops_buffering_and_fetching() =
        runTest {
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            (1..25).forEach { realtime.send("feed:story:new", "1:story", "1:shown$it,$now") }
            settle()
            assertEquals(25, realtime.newStories.value.count)

            every { prefs.isNewStoriesPillEnabled() } returns false
            realtime.newStoriesSettingChanged()
            assertEquals(NewStories.NONE, realtime.newStories.value)

            realtime.send("feed:story:new", "1:story", "1:while-off,$now")
            settle()
            assertEquals(NewStories.NONE, realtime.newStories.value)
            coVerify(exactly = 0) { storyApi.getStoriesByHash(match { "1:while-off" in it }) }
        }

    // Logout cancels nothing already in flight: a story or count response that arrives after PrefsRepo.logout() wiped
    // the database must not write the previous account's stories, saved state or counts back into it.
    @Test
    fun test_a_response_held_across_sign_out_never_writes() =
        runTest {
            val storyResponse = CompletableDeferred<StoriesResponse>()
            coEvery { storyApi.getStoriesByHash(any()) } coAnswers { storyResponse.await() }
            val realtime = realtime()
            val countResponse = CompletableDeferred<UnreadCountResponse>()
            coEvery { feedApi.getFeedUnreadCounts(any()) } coAnswers { countResponse.await() }
            realtime.setOpenStoryList(FeedSet.singleFeed("1"))
            realtime.send("feed:story:new", "1:story", "1:late,${EPOCH / 1000}")
            realtime.send("user:update", "sam", "feed:5")
            settle()
            coVerify { storyApi.getStoriesByHash(any()) }
            coVerify { feedApi.getFeedUnreadCounts(any()) }

            realtime.stopForAccountChange()
            storyResponse.complete(StoriesResponse().apply { stories = arrayOf(story("1:late")) })
            countResponse.complete(UnreadCountResponse().apply { feeds = mapOf("5" to UnreadCountResponse.UnreadMD()) })
            runCurrent()

            verify(exactly = 0) { db.insertStories(any(), any(), any()) }
            verify(exactly = 0) { db.updateFeedCounts(any(), any()) }
        }

    // A count refresh after reconnecting can write hundreds of feeds. Opening or reloading a list on the main thread
    // must not wait on that write, or the reader sees the app freeze.
    @Test
    fun test_the_pill_and_the_list_never_wait_on_a_database_write() =
        runTest {
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                StoriesResponse().apply { stories = arrayOf(story("1:late")) }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            var mainThreadFinished = false
            every { db.insertStories(any(), any(), any()) } answers {
                val mainThread =
                    Thread {
                        realtime.resetNewStories(FeedSet.singleFeed("2"))
                        realtime.setOpenStoryList(feed)
                    }
                mainThread.start()
                mainThread.join(2_000)
                mainThreadFinished = !mainThread.isAlive
            }
            realtime.send("feed:story:new", "1:story", "1:late,${EPOCH / 1000}")
            settle()

            verify { db.insertStories(any(), any(), any()) }
            assertTrue(mainThreadFinished)
        }

    // With All Site Stories open, every feed's feed:<id> count update waits for the list to close. A read on another
    // device of a story this device never stored can't adjust that count locally, so the server must recount it.
    @Test
    fun test_remote_read_of_a_story_this_device_lacks_recounts_its_feed_under_the_open_river() =
        runTest {
            every { db.storyHashesWithoutLocalCopy(any()) } answers { firstArg<Collection<String>>().filter { it == "9:uncached" }.toSet() }
            val realtime = realtime()
            realtime.setOpenStoryList(FeedSet.allFeeds())
            realtime.send("user:update", "sam", "story:read:9:uncached")
            realtime.send("user:update", "sam", "feed:9")
            settle()

            assertTrue(countRequests.any { (_, feeds) -> "9" in feeds })
        }

    // Sam: the pill always holds the 20 it would show, fully loaded: the 20 newest by date of everything announced, as
    // if the list loaded right then, whatever order they were announced in. The rest are only counted.
    @Test
    fun test_the_pill_loads_the_twenty_newest_of_a_burst_and_counts_the_rest() =
        runTest {
            val requests = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                requests += firstArg<List<String>>()
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it, secondsAgo = 100L - it.substringAfter(":s").toLong()) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            // Announced oldest first, so the newest arrive last.
            (1..25).forEach { realtime.send("feed:story:new", "1:story", "1:s$it,${now - 100 + it}") }
            settle()

            val newest = (25 downTo 6).map { "1:s$it" }
            assertEquals(newest, realtime.newStories.value.storyHashes)
            assertEquals(5, realtime.newStories.value.unfetchedCount)
            assertEquals(newest.toSet(), requests.flatten().toSet())
        }

    // Past the cap an arrival newer than the oldest of the 20 is loaded right away and that oldest one drops to the
    // count; an older arrival is only counted. Either way the pill says one more.
    @Test
    fun test_a_newer_arrival_past_the_cap_is_loaded_and_the_oldest_drops_to_the_count() =
        runTest {
            val ages = HashMap<String, Long>()
            val requests = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                requests += firstArg<List<String>>()
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it, secondsAgo = ages.getValue(it)) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            (1..20).forEach {
                ages["1:old$it"] = 600L + it
                realtime.send("feed:story:new", "1:story", "1:old$it,${now - 600 - it}")
            }
            settle()
            requests.clear()

            ages["1:newer"] = 1L
            realtime.send("feed:story:new", "1:story", "1:newer,${now - 1}")
            realtime.send("feed:story:new", "1:story", "1:older,${now - 10_000}")
            settle()

            assertEquals(listOf(listOf("1:newer")), requests)
            assertEquals(listOf("1:newer") + (1..19).map { "1:old$it" }, realtime.newStories.value.storyHashes)
            assertEquals(2, realtime.newStories.value.unfetchedCount)
            assertEquals(22, realtime.newStories.value.count)
        }

    // A loaded story read on another device leaves an unread-only list's pill, and the newest counted story is loaded
    // in its place, so a tap still needs no fetch.
    @Test
    fun test_a_loaded_story_read_elsewhere_is_replaced_from_the_count() =
        runTest {
            val requests = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                requests += firstArg<List<String>>()
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it, secondsAgo = 100L - it.substringAfter(":s").toLong()) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            (1..25).forEach { realtime.send("feed:story:new", "1:story", "1:s$it,${now - 100 + it}") }
            settle()
            requests.clear()

            realtime.send("user:update", "sam", "story:read:1:s10")
            settle()

            assertEquals(listOf(listOf("1:s5")), requests)
            assertEquals((25 downTo 5).map { "1:s$it" } - "1:s10", realtime.newStories.value.storyHashes)
            assertEquals(4, realtime.newStories.value.unfetchedCount)
            assertEquals(24, realtime.newStories.value.count)
        }

    // A list left open overnight still loads only 20 stories. A tap past the cap then shows exactly the 20 newest
    // waiting, already loaded, with no story fetch: the list's reading session restarts with just those and paging
    // resets.
    @Test
    fun test_tap_past_the_cap_shows_exactly_the_twenty_newest_and_resets_paging() =
        runTest {
            val ages = HashMap<String, Long>()
            val requests = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                requests += firstArg<List<String>>()
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it, secondsAgo = ages.getValue(it)) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            (1..20).forEach {
                ages["1:old$it"] = 600L + it
                realtime.send("feed:story:new", "1:story", "1:old$it,${now - 600 - it}")
            }
            settle()
            (1..5).forEach {
                ages["1:new$it"] = it.toLong()
                realtime.send("feed:story:new", "1:story", "1:new$it,${now - it}")
            }
            realtime.send("feed:story:new", "1:story", "1:new1,${now - 1}")
            settle()
            assertEquals("a story announced twice counts once", 25, realtime.newStories.value.count)
            requests.clear()

            val result = realtime.takeNewStoriesForTap(feed)

            val newest = (1..5).map { "1:new$it" } + (1..15).map { "1:old$it" }
            assertEquals(RealtimeUpdates.TapResult.Replace(newest), result)
            assertEquals(emptyList<List<String>>(), requests)
            assertEquals(NewStories.NONE, realtime.newStories.value)

            assertTrue(realtime.showOnly(feed, newest, realtime.readingSession()))
            verify { db.prepareOrderedReadingSession(feed, newest) }
            verify { syncState.restartPaging(feed) }
        }

    // An oldest-first list isn't reloaded: a tap past the cap adds the 20 oldest-dated waiting stories at its end and
    // keeps the rest waiting for the next tap.
    @Test
    fun test_oldest_first_tap_past_the_cap_adds_the_oldest_twenty_and_keeps_the_rest() =
        runTest {
            every { prefs.getStoryOrder(any()) } returns StoryOrder.OLDEST
            every { syncState.isFeedSetExhausted(any()) } returns true
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it) }.toTypedArray() }
            }
            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            val now = EPOCH / 1000
            (1..23).forEach { realtime.send("feed:story:new", "1:story", "1:s$it,${now - 100 + it}") }
            settle()

            val result = realtime.takeNewStoriesForTap(feed)

            assertTrue(result is RealtimeUpdates.TapResult.Insert)
            result as RealtimeUpdates.TapResult.Insert
            assertEquals(NewStories.Placement.BOTTOM, result.placement)
            assertEquals(20, result.storyHashes.size)
            assertEquals(3, realtime.newStories.value.count)
        }

    // PrefsRepo.logout() stops realtime before it clears the credentials and the database. A subscription task that
    // already read the old account's feeds, or one started in that window, must not reconnect it: events would show
    // the signed-out account's activity.
    @Test
    fun test_logout_in_the_foreground_never_reconnects_the_signed_out_account() =
        runTest {
            val connects = mutableListOf<String>()
            every { socket.subscribed } returns MutableStateFlow(false)
            every { socket.connect(any(), any()) } answers { connects += firstArg<String>() }
            every { prefs.getUserName() } returns "old"
            every { prefs.hasCookie() } returns true
            every { db.getAllActiveFeeds() } returns setOf("1")
            every { db.getAllSocialFeeds() } returns emptyList()
            val realtime = realtime()
            realtime.onAppForeground()
            runCurrent()
            assertEquals(listOf("old"), connects)
            connects.clear()

            // Logout lands while a subscription task holds the old account's feeds, before it connects.
            every { db.getAllSocialFeeds() } answers {
                realtime.stopForAccountChange()
                emptyList()
            }
            realtime.refreshSubscription()
            every { db.getAllSocialFeeds() } returns emptyList()
            settle()

            assertEquals(emptyList<String>(), connects)
        }

    // Once PrefsRepo.kt has wiped the previous account, the next one's feed list connects as usual.
    @Test
    fun test_the_next_account_connects_once_the_previous_one_is_wiped() =
        runTest {
            val connects = mutableListOf<String>()
            every { socket.subscribed } returns MutableStateFlow(false)
            every { socket.connect(any(), any()) } answers { connects += firstArg<String>() }
            every { prefs.hasCookie() } returns true
            every { db.getAllActiveFeeds() } returns setOf("1")
            every { db.getAllSocialFeeds() } returns emptyList()
            every { prefs.getUserName() } returns "old"
            val realtime = realtime()
            realtime.onAppForeground()
            runCurrent()
            realtime.stopForAccountChange()

            every { prefs.getUserName() } returns "next"
            realtime.accountChangeComplete()
            settle()

            assertEquals(listOf("old", "next"), connects)
        }

    // On a tablet the story list switches feeds in place, and a reload restarts the same feed's session; a tap whose
    // fetch outlasts either must not replace or add to the new session's stories.
    @Test
    fun test_a_tap_held_across_a_list_switch_or_reload_never_changes_the_new_session() =
        runTest {
            withSessionDatabase { helper, sqlite ->
                val state = DefaultSyncServiceState()
                val realtime = realtime(dbHelper = helper, state = state)
                val first = FeedSet.singleFeed("1")
                val second = FeedSet.singleFeed("2")
                openList(helper, first)
                val beforeSwitch = realtime.readingSession()

                openList(helper, second)
                assertFalse(realtime.showOnly(first, listOf("1:new"), beforeSwitch))
                assertFalse(realtime.addToOpenList(listOf("1:new"), beforeSwitch))

                val beforeReload = realtime.readingSession()
                // ItemsList.java's restartReadingSession
                state.resetFetchState(second)
                state.resetReadingSession(helper)
                assertFalse(realtime.showOnly(second, listOf("2:new"), beforeReload))
                assertFalse(realtime.addToOpenList(listOf("2:new"), beforeReload))

                verify(exactly = 0) { sqlite.insert(DatabaseConstants.READING_SESSION_TABLE, any(), any()) }
                assertEquals(emptySet<String>(), helper.pinnedSessionStoryHashes)
            }
        }

    // A page loop starting or finishing during the tap's fetch moves SyncServiceState.kt's pendingFeed (feed, then
    // null, then feed again). That's still the same session, so the tapped stories land.
    @Test
    fun test_a_tap_held_while_the_open_list_pages_still_lands() =
        runTest {
            withSessionDatabase { helper, sqlite ->
                val state = DefaultSyncServiceState()
                val realtime = realtime(dbHelper = helper, state = state)
                val feed = FeedSet.singleFeed("1")
                openList(helper, feed)
                state.pendingFeed = feed
                val tap = realtime.readingSession()

                state.pendingFeed = null
                state.pendingFeed = feed
                assertTrue(realtime.addToOpenList(listOf("1:new1"), tap))
                assertEquals(setOf("1:new1"), helper.pinnedSessionStoryHashes)

                val tapPastCap = realtime.readingSession()
                state.pendingFeed = null
                assertTrue(realtime.showOnly(feed, listOf("1:new2", "1:new1"), tapPastCap))
                verify(exactly = 3) { sqlite.insert(DatabaseConstants.READING_SESSION_TABLE, any(), any()) }
            }
        }

    @Test
    fun test_offline_save_and_realtime_save_sort_by_save_time_even_after_replay() = runTest {
        withSessionDatabase { helper, sqlite ->
            DriverManager.getConnection("jdbc:sqlite::memory:").use { db ->
                db.createStatement().use { sql ->
                    sql.execute("CREATE TABLE stories (story_hash TEXT, starred INTEGER, starred_date INTEGER, highlights TEXT, user_tags TEXT)")
                    sql.execute("INSERT INTO stories VALUES ('1:old',1,10,'',''),('1:local',0,0,'',''),('1:remote',0,0,'','')")
                }
                // Exercise ReadingAction.kt and RealtimeUpdates.kt against the same saved rows and SQLite ordering.
                val values = mutableMapOf<String, Any>()
                every { anyConstructed<ContentValues>().put(any<String>(), any<String>()) } answers { values[firstArg()] = secondArg<String>() }
                every { anyConstructed<ContentValues>().put(any<String>(), any<Boolean>()) } answers { values[firstArg()] = secondArg<Boolean>() }
                every { anyConstructed<ContentValues>().put(any<String>(), any<Long>()) } answers { values[firstArg()] = secondArg<Long>() }
                every { TextUtils.join(any(), any<Iterable<*>>()) } answers { secondArg<Iterable<*>>().joinToString(",") }
                every { sqlite.update("stories", any(), any(), any()) } answers {
                    db.prepareStatement("UPDATE stories SET ${values.keys.joinToString { "$it=?" }} WHERE ${thirdArg<String>()}").use { update ->
                        (values.values + arg<Array<String>>(3).toList()).forEachIndexed { i, v -> update.setObject(i + 1, v) }
                        values.clear()
                        update.executeUpdate()
                    }
                }
                every { sqlite.query("stories", any(), any(), any(), any(), any(), any()) } answers {
                    db.prepareStatement("SELECT starred FROM stories WHERE story_hash=?").use { query ->
                        query.setString(1, arg<Array<String>>(3).single())
                        query.executeQuery().use { rows ->
                            check(rows.next())
                            val starred = rows.getInt(1)
                            mockk<Cursor>(relaxed = true) {
                                every { moveToFirst() } returns true
                                every { getInt(0) } returns starred
                            }
                        }
                    }
                }
                fun hashesInSavedOrder(savedOnly: Boolean = true): List<String> =
                    db.createStatement().use { query ->
                        val order = DatabaseConstants.getSavedStoriesSortOrder(StoryOrder.NEWEST)
                        val filter = if (savedOnly) " WHERE starred=1" else ""
                        query.executeQuery("SELECT story_hash FROM stories$filter ORDER BY $order").use { rows ->
                            buildList { while (rows.next()) add(rows.getString(1)) }
                        }
                    }

                val realtime = realtime(dbHelper = helper)
                val localSave = ReadingAction.SaveStory("1:local", emptyList(), emptyList(), time = EPOCH - 1_000)
                localSave.doLocal(helper, prefs)
                assertEquals(listOf("1:local", "1:old"), hashesInSavedOrder())
                realtime.send("user:update", "sam", "story:starred:1:remote")
                assertEquals(listOf("1:remote", "1:local", "1:old"), hashesInSavedOrder())

                // A sync replay and socket echo of the first save must keep its original place.
                localSave.doLocal(helper, prefs, isFollowup = true)
                realtime.send("user:update", "sam", "story:starred:1:local")
                assertEquals(listOf("1:remote", "1:local", "1:old"), hashesInSavedOrder())

                ReadingAction.UnsaveStory("1:local").doLocal(helper, prefs)
                assertEquals(listOf("1:remote", "1:old"), hashesInSavedOrder())
                realtime.send("user:update", "sam", "story:unstarred:1:local")
                // The reader's existing session still has this article; its neighbours must keep their positions.
                assertEquals(listOf("1:remote", "1:local", "1:old"), hashesInSavedOrder(savedOnly = false))
                ReadingAction.SaveStory("1:local", emptyList(), emptyList(), time = EPOCH + 1_000).doLocal(helper, prefs)
                assertEquals(listOf("1:local", "1:remote", "1:old"), hashesInSavedOrder())
            }
        }
    }

    private fun waitFor(condition: () -> Boolean) {
        val deadline = System.currentTimeMillis() + 15_000
        while (!condition() && System.currentTimeMillis() < deadline) Thread.sleep(10)
        assertTrue("timed out", condition())
    }

    // FeedUtils.kt's new reading session for a list it wasn't showing.
    private fun openList(
        helper: BlurDatabaseHelper,
        fs: FeedSet,
    ) {
        helper.clearStorySession()
        helper.sessionFeedSet = fs
    }

    // A real BlurDatabaseHelper.java over a stand-in SQLite, so the reading session changes the way the app changes it.
    private inline fun <T> withSessionDatabase(block: (BlurDatabaseHelper, SQLiteDatabase) -> T): T {
        val sqlite = mockk<SQLiteDatabase>(relaxed = true)
        mockkConstructor(BlurDatabase::class, ContentValues::class)
        mockkStatic(TextUtils::class)
        try {
            every { anyConstructed<BlurDatabase>().ro } returns sqlite
            every { anyConstructed<BlurDatabase>().rw } returns sqlite
            every { anyConstructed<ContentValues>().put(any<String>(), any<String>()) } just Runs
            every { TextUtils.isEmpty(any()) } answers { firstArg<CharSequence?>().isNullOrEmpty() }
            return block(BlurDatabaseHelper(mockk(relaxed = true)), sqlite)
        } finally {
            unmockkConstructor(BlurDatabase::class, ContentValues::class)
            unmockkStatic(TextUtils::class)
        }
    }

    @Test
    fun test_oldest_first_pill_waits_for_the_last_page() =
        runTest {
            every { prefs.getStoryOrder(any()) } returns StoryOrder.OLDEST
            every { prefs.getReadFilter(any()) } returns ReadFilter.ALL
            every { syncState.isFeedSetExhausted(any()) } returns false
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                StoriesResponse().apply { stories = firstArg<List<String>>().map { story(it) }.toTypedArray() }
            }
            every { prefs.getUserName() } returns "sam"
            every { prefs.hasCookie() } returns true
            every { db.getAllActiveFeeds() } returns setOf("1")
            val realtime = realtime()
            val allStories = FeedSet.allFeeds()
            realtime.setOpenStoryList(allStories)
            realtime.refreshSubscription()
            val now = EPOCH / 1000
            realtime.send("feed:story:new", "1:story", "1:early,$now")
            settle()
            coVerify(exactly = 0) { storyApi.getStoriesByHash(any()) }

            every { syncState.isFeedSetExhausted(allStories) } returns true
            realtime.send("feed:story:new", "1:story", "1:late,$now")
            settle()
            assertEquals(NewStories(allStories, listOf("1:late"), NewStories.Placement.BOTTOM), realtime.newStories.value)
        }

    @Test
    fun test_reconnecting_after_a_gap_refreshes_every_count_once() =
        runTest {
            coEvery { feedApi.refreshFeedCounts() } returns UnreadCountResponse()
            val realtime = realtime()
            coVerify(exactly = 0) { feedApi.refreshFeedCounts() }
            val lastSync = EPOCH + currentTime
            every { prefs.getLastSyncTime() } returns lastSync

            realtime.onLiveChanged(false)
            assertFalse(realtime.keepsCountsCurrent(lastSync))
            advanceTimeBy(5 * 60 * 1000L)
            realtime.onLiveChanged(true)
            runCurrent()
            coVerify(exactly = 1) { feedApi.refreshFeedCounts() }
            assertTrue(realtime.keepsCountsCurrent(lastSync))

            // SyncService.kt still reloads the feed list every hour in case publishing silently stopped.
            advanceTimeBy(60 * 60 * 1000L)
            assertFalse(realtime.keepsCountsCurrent(lastSync))
        }

    @Test
    fun test_reconnecting_after_a_gap_catches_up_unread_stories_for_open_folder_and_prunes_read() =
        runTest {
            // Test_RealtimeUpdates.kt: returning after a disconnect queries unread hashes for the open folder,
            // prunes previously buffered stories read elsewhere, fetches unseen edge stories, and shows the pill.
            coEvery { feedApi.refreshFeedCounts() } returns UnreadCountResponse()
            every { prefs.getUserName() } returns "sam"
            every { prefs.hasCookie() } returns true
            every { db.getAllActiveFeeds() } returns setOf("1", "2")
            val nowSec = EPOCH / 1000
            coEvery { storyApi.getStoriesByHash(listOf("1:buffered_read")) } returns
                StoriesResponse().apply { stories = arrayOf(story("1:buffered_read", secondsAgo = 30)) }
            coEvery { storyApi.getStoriesByHash(listOf("2:missed")) } returns
                StoriesResponse().apply { stories = arrayOf(story("2:missed", secondsAgo = 5)) }
            coEvery { storyApi.getUnreadStoryHashes(listOf("1", "2"), any()) } returns
                com.newsblur.network.domain.UnreadStoryHashesResponse().apply {
                    unreadHashes =
                        mapOf(
                            "1" to emptyList(),
                            "2" to listOf(arrayOf("2:missed", (nowSec + 55).toString())),
                        )
                }

            val realtime = realtime()
            val folder = FeedSet.folder("Tech", setOf("1", "2"))
            realtime.setOpenStoryList(folder)
            realtime.refreshSubscription()
            realtime.send("feed:story:new", "1:story", "1:buffered_read,${nowSec - 30}")
            settle()
            assertEquals(listOf("1:buffered_read"), realtime.newStories.value.storyHashes)

            realtime.onLiveChanged(false)
            advanceTimeBy(60_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            assertEquals(NewStories(folder, listOf("2:missed"), NewStories.Placement.TOP), realtime.newStories.value)
        }

    @Test
    fun test_catch_up_skips_older_page_two_unread_stories_below_session_bounds() =
        runTest {
            // Test_RealtimeUpdates.kt: unread stories older than the loaded reading session belong to later pages, not the pill.
            val nowSec = EPOCH / 1000
            every { db.getReadingSessionTimestampBounds() } returns
                longArrayOf((nowSec - 600) * 1000L, (nowSec - 60) * 1000L)
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply {
                    unreadHashes =
                        mapOf(
                            "1" to
                                listOf(
                                    arrayOf("1:page2", (nowSec - 900).toString()),
                                    arrayOf("1:in_window", (nowSec - 300).toString()),
                                    arrayOf("1:newer", (nowSec - 10).toString()),
                                ),
                        )
                }
            val fetched = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                val hashes = firstArg<List<String>>()
                fetched += hashes
                StoriesResponse().apply {
                    stories =
                        hashes
                            .map { hash ->
                                val ago = if (hash == "1:newer") 10L else 300L
                                story(hash, secondsAgo = ago)
                            }.toTypedArray()
                }
            }

            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            assertEquals(listOf(listOf("1:newer", "1:in_window")), fetched)
            assertEquals(NewStories(feed, listOf("1:newer", "1:in_window"), NewStories.Placement.TOP), realtime.newStories.value)
        }

    @Test
    fun test_catch_up_single_feed_with_no_new_stories_skips_story_fetch() =
        runTest {
            val nowSec = EPOCH / 1000
            every { db.getReadingSessionStoryHashes(any()) } answers {
                firstArg<Collection<String>>().filterTo(HashSet()) { it == "1:already" }
            }
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply {
                    unreadHashes = mapOf("1" to listOf(arrayOf("1:already", (nowSec - 20).toString())))
                }

            val realtime = realtime()
            realtime.setOpenStoryList(FeedSet.singleFeed("1"))
            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            coVerify(exactly = 1) { storyApi.getUnreadStoryHashes(listOf("1"), any()) }
            coVerify(exactly = 0) { storyApi.getStoriesByHash(any()) }
            assertEquals(NewStories.NONE, realtime.newStories.value)
        }

    @Test
    fun test_catch_up_does_not_false_prune_buffered_story_older_than_or_tied_with_500_hash_limit() =
        runTest {
            // Test_RealtimeUpdates.kt: unread_story_hashes caps each feed at 500 newest hashes, so buffered items
            // strictly older than or tied at minSec remain buffered while strictly newer omitted hashes are pruned.
            val nowSec = EPOCH / 1000
            val boundaryAgo = RealtimeUpdates.UNREAD_HASHES_FEED_LIMIT.toLong()
            coEvery { storyApi.getStoriesByHash(any()) } returns
                StoriesResponse().apply {
                    stories =
                        arrayOf(
                            story("1:older_unread", secondsAgo = 2_000),
                            story("1:tied_at_min", secondsAgo = boundaryAgo),
                            story("1:in_window_read", secondsAgo = 10),
                        )
                }
            val serverWindow =
                (1..RealtimeUpdates.UNREAD_HASHES_FEED_LIMIT).map { i ->
                    arrayOf("1:win$i", (nowSec - i).toString())
                }
            val windowHashes = serverWindow.mapTo(HashSet()) { it[0] }
            every { db.getReadingSessionStoryHashes(any()) } answers {
                firstArg<Collection<String>>().filterTo(HashSet()) { it in windowHashes }
            }
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply {
                    unreadHashes = mapOf("1" to serverWindow)
                }

            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            realtime.send("feed:story:new", "1:story", "1:older_unread,${nowSec - 2_000}")
            realtime.send("feed:story:new", "1:story", "1:tied_at_min,${nowSec - boundaryAgo}")
            realtime.send("feed:story:new", "1:story", "1:in_window_read,${nowSec - 10}")
            settle()
            assertEquals(
                listOf("1:in_window_read", "1:tied_at_min", "1:older_unread"),
                realtime.newStories.value.storyHashes,
            )

            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            assertEquals(
                NewStories(feed, listOf("1:tied_at_min", "1:older_unread"), NewStories.Placement.TOP),
                realtime.newStories.value,
            )
            verify(exactly = 1) { db.getReadingSessionStoryHashes(windowHashes) }
        }

    @Test
    fun test_catch_up_queries_reading_session_only_for_eligible_and_fetched_hashes() =
        runTest {
            // Test_RealtimeUpdates.kt: catch-up must batch membership checks for eligible candidates and re-check
            // only the returned hashes after getStoriesByHash, instead of querying per hash or loading the whole session.
            val nowSec = EPOCH / 1000
            val queriedBatches = mutableListOf<Set<String>>()
            var requestedHashes = emptyList<String>()
            var returnedHashes = emptyList<String>()
            every { db.getReadingSessionTimestampBounds() } returns null
            every { db.getReadingSessionStoryHashes(any()) } answers {
                val batch = firstArg<Collection<String>>().toSet()
                queriedBatches += batch
                if (queriedBatches.size == 2) setOf("1:u1") else emptySet()
            }
            val manyHashes = (1..120).map { i -> arrayOf("1:u$i", (nowSec - i).toString()) }
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply {
                    unreadHashes = mapOf("1" to manyHashes)
                }
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                requestedHashes = firstArg<List<String>>()
                // Omit the last requested story to prove the post-fetch session check queries only returned hashes.
                returnedHashes = requestedHashes.dropLast(1)
                StoriesResponse().apply {
                    stories = returnedHashes.map { hash -> story(hash, secondsAgo = 10) }.toTypedArray()
                }
            }

            val realtime = realtime()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            assertEquals(RealtimeUpdates.NEW_STORIES_CAP, requestedHashes.size)
            assertEquals(2, queriedBatches.size)
            assertEquals(manyHashes.mapTo(HashSet()) { it[0] }, queriedBatches[0])
            assertEquals(returnedHashes.toSet(), queriedBatches[1])
            assertEquals(false, requestedHashes.last() in queriedBatches[1])
            val pillHashes = realtime.newStories.value.storyHashes
            assertEquals(false, "1:u1" in pillHashes)
            assertEquals(true, "1:u2" in pillHashes)
            assertEquals(returnedHashes.filter { it != "1:u1" }.toSet(), pillHashes.toSet())
            verify(exactly = 0) { db.isStoryInReadingSession(any()) }
        }

    @Test
    fun test_catch_up_focus_with_25_neutral_unread_stories_shows_none_and_zero_overflow() =
        runTest {
            every { prefs.getStateFilter() } returns StateFilter.BEST
            val nowSec = EPOCH / 1000
            every { db.getReadingSessionTimestampBounds() } returns
                longArrayOf((nowSec - 1_000) * 1000L, (nowSec - 500) * 1000L)
            val neutralHashes = (1..25).map { i -> arrayOf("1:n$i", (nowSec - 100 + i).toString()) }
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply {
                    unreadHashes = mapOf("1" to neutralHashes)
                }
            val fetchedBatches = mutableListOf<List<String>>()
            coEvery { storyApi.getStoriesByHash(any()) } answers {
                val hashes = firstArg<List<String>>()
                fetchedBatches += hashes
                StoriesResponse().apply {
                    stories = hashes.map { story(it, score = 0) }.toTypedArray()
                }
            }

            val realtime = realtime()
            realtime.setOpenStoryList(FeedSet.singleFeed("1"))
            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            assertEquals(listOf(RealtimeUpdates.NEW_STORIES_CAP), fetchedBatches.map { it.size })
            assertEquals(NewStories.NONE, realtime.newStories.value)
            assertEquals(0, realtime.newStories.value.unfetchedCount)

            // Rejected hashes are remembered for this session, so the next catch-up does not re-fetch those 20.
            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            assertEquals(listOf(20, 5), fetchedBatches.map { it.size })
            assertEquals(NewStories.NONE, realtime.newStories.value)
        }

    @Test
    fun test_catch_up_all_filter_accepts_new_read_stories_and_rejects_hidden() =
        runTest {
            every { prefs.getReadFilter(any()) } returns ReadFilter.ALL
            every { prefs.getInfrequentCutoff() } returns 30
            val feed = FeedSet.singleFeed("1")
            coEvery {
                storyApi.getLatestStoriesForCatchUp(feed, ReadFilter.ALL, 30, RealtimeUpdates.NEW_STORIES_CAP)
            } returns
                StoriesResponse().apply {
                    stories =
                        arrayOf(
                            story("1:read_ok", score = 0, read = true, secondsAgo = 15),
                            story("1:hidden", score = -1, read = false, secondsAgo = 5),
                        )
                }

            val realtime = realtime()
            realtime.setOpenStoryList(feed)
            realtime.onLiveChanged(false)
            advanceTimeBy(45_000L)
            realtime.onLiveChanged(true)
            runCurrent()

            coVerify(exactly = 0) { storyApi.getUnreadStoryHashes(any(), any()) }
            verify(exactly = 1) { db.insertStories(any(), StateFilter.SOME, false) }
            assertEquals(NewStories(feed, listOf("1:read_ok"), NewStories.Placement.TOP), realtime.newStories.value)
        }

    @Test
    fun test_catch_up_respects_cooldown_and_pill_enabled_setting() =
        runTest {
            val subscribed = MutableStateFlow(true)
            every { socket.subscribed } returns subscribed
            val nowSec = EPOCH / 1000
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply { unreadHashes = mapOf("1" to emptyList()) }
            coEvery { storyApi.getStoriesByHash(listOf("1:pending")) } returns
                StoriesResponse().apply { stories = arrayOf(story("1:pending", secondsAgo = 10)) }

            val realtime = realtime()
            realtime.onAppForeground()
            runCurrent()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)

            // Queue a live announcement and drop before its 1s throttle fires; reconnect inside 30s cooldown skips
            // unread_story_hashes but resumes the interrupted pending fetch.
            realtime.send("feed:story:new", "1:story", "1:pending,$nowSec")
            realtime.onAppBackground()
            advanceTimeBy(10_000L)
            realtime.onLiveChanged(true)
            runCurrent()
            coVerify(exactly = 0) { storyApi.getUnreadStoryHashes(any(), any()) }
            assertEquals(listOf("1:pending"), realtime.newStories.value.storyHashes)

            // Past 30s from setOpenStoryList: catch-up runs once.
            realtime.onLiveChanged(false)
            advanceTimeBy(25_000L)
            realtime.onLiveChanged(true)
            runCurrent()
            coVerify(exactly = 1) { storyApi.getUnreadStoryHashes(listOf("1"), any()) }

            // Inside 30s of the previous catch-up: suppressed.
            realtime.onLiveChanged(false)
            advanceTimeBy(15_000L)
            realtime.onLiveChanged(true)
            runCurrent()
            coVerify(exactly = 1) { storyApi.getUnreadStoryHashes(listOf("1"), any()) }

            // Past 30s, but pill disabled: suppressed.
            every { prefs.isNewStoriesPillEnabled() } returns false
            realtime.onLiveChanged(false)
            advanceTimeBy(35_000L)
            realtime.onLiveChanged(true)
            runCurrent()
            coVerify(exactly = 1) { storyApi.getUnreadStoryHashes(listOf("1"), any()) }
        }

    @Test
    fun test_background_preserves_buffered_stories_and_foreground_reconnect_reconciles_despite_fresh_sync() =
        runTest {
            val subscribed = MutableStateFlow(true)
            every { socket.subscribed } returns subscribed
            every { socket.disconnect() } answers { subscribed.value = false }
            every { prefs.getUserName() } returns "sam"
            every { prefs.hasCookie() } returns true
            every { db.getAllActiveFeeds() } returns setOf("1")
            every { db.getAllSocialFeeds() } returns emptyList()
            val nowSec = EPOCH / 1000
            coEvery { storyApi.getStoriesByHash(listOf("1:still_unread", "1:read_away")) } returns
                StoriesResponse().apply {
                    stories =
                        arrayOf(
                            story("1:still_unread", secondsAgo = 40),
                            story("1:read_away", secondsAgo = 20),
                        )
                }
            coEvery { storyApi.getStoriesByHash(listOf("1:missed")) } returns
                StoriesResponse().apply { stories = arrayOf(story("1:missed", secondsAgo = 5)) }
            coEvery { storyApi.getUnreadStoryHashes(listOf("1"), any()) } returns
                UnreadStoryHashesResponse().apply {
                    unreadHashes =
                        mapOf(
                            "1" to
                                listOf(
                                    arrayOf("1:still_unread", (nowSec - 40).toString()),
                                    arrayOf("1:missed", (nowSec + 10).toString()),
                                ),
                        )
                }

            val realtime = realtime()
            realtime.onAppForeground()
            runCurrent()
            val feed = FeedSet.singleFeed("1")
            realtime.setOpenStoryList(feed)
            realtime.send("feed:story:new", "1:story", "1:still_unread,${nowSec - 40}")
            realtime.send("feed:story:new", "1:story", "1:read_away,${nowSec - 20}")
            settle()
            assertEquals(listOf("1:read_away", "1:still_unread"), realtime.newStories.value.storyHashes)

            realtime.onAppBackground()
            assertEquals(listOf("1:read_away", "1:still_unread"), realtime.newStories.value.storyHashes)

            advanceTimeBy(45_000L)
            realtime.onAppForeground()
            runCurrent()
            subscribed.value = true
            runCurrent()

            // realtime() keeps prefs.getLastSyncTime() == clock(), so counts stay fresh while the open list still catches up.
            coVerify(exactly = 0) { feedApi.refreshFeedCounts() }
            assertEquals(NewStories(feed, listOf("1:missed", "1:still_unread"), NewStories.Placement.TOP), realtime.newStories.value)
        }

    private companion object {
        const val EPOCH = 1_700_000_000_000L
    }
}
