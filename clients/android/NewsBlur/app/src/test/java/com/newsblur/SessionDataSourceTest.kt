package com.newsblur

import com.newsblur.domain.Feed
import com.newsblur.util.FeedSet
import com.newsblur.util.Session
import com.newsblur.util.SessionDataSource
import com.newsblur.util.StateFilter
import org.junit.Assert
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.ObjectOutputStream

class SessionDataSourceTest {
    private val folders =
        listOf(
            "F1",
            "F2",
            "F3",
            "F4",
            "F5",
        )

    private val folderChildren =
        listOf(
            emptyList(),
            listOf(
                createFeed("20"),
                createFeed("21"),
                createFeed("22"),
            ),
            listOf(
                createFeed("30"),
            ),
            emptyList(),
            listOf(
                createFeed("50"),
                createFeed("51"),
            ),
        )

    @Test
    fun `session constructor test`() {
        val feedSet = FeedSet.singleFeed("1")
        val session = Session(feedSet)
        Assert.assertEquals(feedSet, session.feedSet)
        Assert.assertNull(session.feed)
        Assert.assertNull(session.folderName)
    }

    @Test
    fun `session full constructor test`() {
        val feedSet = FeedSet.singleFeed("10")
        val feed = createFeed("10")
        val session = Session(feedSet, "folderName", feed)
        Assert.assertEquals(feedSet, session.feedSet)
        Assert.assertEquals("folderName", session.folderName)
        Assert.assertEquals(feed, session.feed)
    }

    @Test
    fun `next session for unknown feedId`() {
        val session = Session(FeedSet.singleFeed("123"))
        val sessionDs = SessionDataSource(session, folders, folderChildren)
        Assert.assertNull(sessionDs.getNextSession())
    }

    @Test
    fun `next session for empty folder`() {
        val feedSet = FeedSet.singleFeed("123")
        val feed = createFeed("123")
        val session = Session(feedSet, "F1", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        Assert.assertNull(sessionDs.getNextSession())
    }

    /**
     * Expected to return the next [Session] containing feed id 11
     * as the second feed in folder F2 after feed id 10
     */
    @Test
    fun `next session for F2 feedSet`() {
        val feedSet = FeedSet.singleFeed("20")
        val feed = createFeed("20")
        val session = Session(feedSet, "F2", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        sessionDs.getNextSession()?.let {
            Assert.assertEquals("F2", it.folderName)
            Assert.assertEquals("21", it.feed?.feedId)
            with(it.feedSet) {
                Assert.assertNotNull(this)
                Assert.assertTrue(it.feedSet.flatFeedIds.size == 1)
                Assert.assertEquals("21", it.feedSet.flatFeedIds.first())
            }
        } ?: Assert.fail("Next session was null")
    }

    @Test
    fun `peek next session does not advance current session`() {
        val feedSet = FeedSet.singleFeed("20")
        val feed = createFeed("20")
        val session = Session(feedSet, "F2", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        Assert.assertEquals("21", sessionDs.peekNextSession()?.feed?.feedId)
        Assert.assertEquals("21", sessionDs.peekNextSession()?.feed?.feedId)
        Assert.assertEquals("21", sessionDs.getNextSession()?.feed?.feedId)
        Assert.assertEquals("22", sessionDs.peekNextSession()?.feed?.feedId)
    }

    @Test
    fun `next unread session in all mode skips read feeds`() {
        val feed20 = createFeed("20")
        val feed21 = createFeed("21")
        val feed22 = createFeed("22", neutralCount = 2)
        val session = Session(FeedSet.singleFeed("20"), "F2", feed20)
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(feed20, feed21, feed22),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        sessionDs.peekNextSession()?.let {
            Assert.assertEquals("22", it.feed?.feedId)
        } ?: Assert.fail("Next unread session was null")
    }

    @Test
    fun `next unread folder in all mode skips folders without unread feeds`() {
        val session = Session(FeedSet.folder("F2", setOf("20")), "F2")
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(createFeed("20")),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50", positiveCount = 1), createFeed("51")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        sessionDs.peekNextSession()?.let {
            Assert.assertNull(it.feed)
            Assert.assertEquals("F5", it.folderName)
            Assert.assertEquals(setOf("50", "51"), it.feedSet.flatFeedIds)
            Assert.assertFalse(it.feedSet.isFilterSaved)
        } ?: Assert.fail("Next unread folder session was null")
    }

    @Test
    fun `next unread folder returns null when no folder has unread feeds`() {
        // Forum #13826: with nothing unread anywhere, walking to the next folder wrapped past
        // the end forever and crashed with a StackOverflowError.
        val session = Session(FeedSet.folder("F2", setOf("20")), "F2")
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(createFeed("20")),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50"), createFeed("51")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        Assert.assertNull(sessionDs.peekNextSession())
    }

    @Test
    fun `next unread feed with no unread anywhere returns null instead of crashing`() {
        val feed20 = createFeed("20")
        val session = Session(FeedSet.singleFeed("20"), "F2", feed20)
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(feed20, createFeed("21")),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        Assert.assertNull(sessionDs.peekNextSession())
    }

    @Test
    fun `next unread folder wraps around to an earlier folder`() {
        val session = Session(FeedSet.folder("F5", setOf("50")), "F5")
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(createFeed("20", neutralCount = 2)),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        sessionDs.peekNextSession()?.let {
            Assert.assertEquals("F2", it.folderName)
            Assert.assertEquals(setOf("20"), it.feedSet.flatFeedIds)
        } ?: Assert.fail("Next unread folder session was null")
    }

    @Test
    fun `next unread feed session falls through to next unread folder`() {
        val feed20 = createFeed("20", neutralCount = 1)
        val session = Session(FeedSet.singleFeed("20"), "F2", feed20)
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(feed20, createFeed("21"), createFeed("22")),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50", neutralCount = 1), createFeed("51")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        sessionDs.peekNextSession()?.let {
            Assert.assertNull(it.feed)
            Assert.assertEquals("F5", it.folderName)
            Assert.assertEquals(setOf("50", "51"), it.feedSet.flatFeedIds)
        } ?: Assert.fail("Next unread folder session was null")
    }

    @Test
    fun `next unread feed session recovers from stale folder name`() {
        val feed20 = createFeed("20", neutralCount = 1)
        val session = Session(FeedSet.singleFeed("20"), "Stale Folder", feed20)
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                listOf(
                    emptyList(),
                    listOf(feed20, createFeed("21", neutralCount = 1), createFeed("22")),
                    listOf(createFeed("30")),
                    emptyList(),
                    listOf(createFeed("50")),
                ),
                StateFilter.ALL,
                emptySet(),
            )

        sessionDs.peekNextSession()?.let {
            Assert.assertEquals("F2", it.folderName)
            Assert.assertEquals("21", it.feed?.feedId)
        } ?: Assert.fail("Next unread feed session was null")
    }

    @Test
    fun test_next_saved_folder_keeps_saved_filter_across_hops() {
        val start = FeedSet.folder("F2", setOf("20")).apply { isFilterSaved = true }
        val sessions =
            SessionDataSource(Session(start, "F2"), folders, folderChildren, StateFilter.SAVED, setOf("20", "30", "50"))

        val next = requireNotNull(sessions.getNextSession())
        Assert.assertEquals("F3", next.folderName)
        Assert.assertFalse("A folder with one saved site must still show the site name", next.feedSet.isSingleNormal)
        Assert.assertTrue(next.feedSet.isFilterSaved)

        val after = requireNotNull(sessions.getNextSession())
        Assert.assertEquals("F5", after.folderName)
        Assert.assertTrue(after.feedSet.isFilterSaved)
    }

    @Test
    fun test_next_saved_feed_and_fallback_folder_keep_saved_filter() {
        val start = FeedSet.singleFeed("20").apply { isFilterSaved = true }
        val session = Session(start, "F2", createFeed("20"))
        val sessions = SessionDataSource(session, folders, folderChildren, StateFilter.SAVED, setOf("20", "22", "30"))

        val next = requireNotNull(sessions.getNextSession())
        Assert.assertEquals("22", next.feed?.feedId)
        Assert.assertTrue(next.feedSet.isSingleNormal)
        Assert.assertTrue(next.feedSet.isFilterSaved)

        val loneFeed = SessionDataSource(session, folders, folderChildren, StateFilter.SAVED, setOf("20", "30"))
        val folder = requireNotNull(loneFeed.getNextSession())
        Assert.assertEquals("F3", folder.folderName)
        Assert.assertTrue(folder.feedSet.isFilterSaved)
    }

    @Test
    fun `next unread data source snapshots serializable saved feed ids`() {
        val session = Session(FeedSet.singleFeed("20"), "F2", createFeed("20"))
        val savedFeedIds = linkedMapOf("21" to true).keys
        val sessionDs =
            SessionDataSource(
                session,
                folders,
                folderChildren,
                StateFilter.SAVED,
                savedFeedIds,
            )

        ObjectOutputStream(ByteArrayOutputStream()).use { stream ->
            stream.writeObject(sessionDs)
        }
    }

    /**
     * Expected to return a null [Session] because feed id 12
     * is the last feed id in folder F2
     */
    @Test
    fun `next session for end of F2 feedSet`() {
        val feedSet = FeedSet.singleFeed("22")
        val feed = createFeed("22")
        val session = Session(feedSet, "F2", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        Assert.assertNull(sessionDs.getNextSession())
    }

    @Test
    fun `next session for F2 feedSetFolder`() {
        val feedSet = FeedSet.folder("F2", setOf("21"))
        val feed = createFeed("21")
        val session = Session(feedSet, "F2", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        sessionDs.getNextSession()?.let {
            Assert.assertNull(it.feed)
            Assert.assertEquals("F3", it.folderName)
            Assert.assertEquals("F3", it.feedSet.folderName)
            Assert.assertEquals("30", it.feedSet.flatFeedIds.firstOrNull())
        } ?: Assert.fail("Next session is null for F2 feedSetFolder")
    }

    /**
     * Expected to return folder "F5" because folder "F3"
     * doesn't have any feeds
     */
    @Test
    fun `next session for F3 feedSetFolder`() {
        val feedSet = FeedSet.folder("F3", setOf("30"))
        val feed = createFeed("30")
        val session = Session(feedSet, "F3", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        sessionDs.getNextSession()?.let {
            Assert.assertNull(it.feed)
            Assert.assertEquals("F5", it.folderName)
            Assert.assertEquals("F5", it.feedSet.folderName)
            Assert.assertEquals("50", it.feedSet.flatFeedIds.firstOrNull())
        } ?: Assert.fail("Next session is null for F5 feedSetFolder")
    }

    /**
     * Expected to return session for F1 feedSetFolder
     */
    @Test
    fun `next session for F5 feedSetFolder`() {
        val feedSet = FeedSet.folder("F5", setOf("50"))
        val feed = createFeed("50")
        val session = Session(feedSet, "F5", feed)
        val sessionDs = SessionDataSource(session, folders, folderChildren)

        sessionDs.getNextSession()?.let {
            Assert.assertNull(it.feed)
            Assert.assertEquals("F2", it.folderName)
            Assert.assertEquals("F2", it.feedSet.folderName)
            Assert.assertEquals(setOf("20", "21", "22"), it.feedSet.flatFeedIds)
        } ?: Assert.fail("Next session is null for F5 feedSetFolder")
    }

    @Test
    fun `next unread folder stops when a filtered session contains only read feeds`() {
        val feed = createFeed("20")
        val sessionDs =
            SessionDataSource(
                Session(FeedSet.singleFeed("20"), "F2", feed),
                listOf("F1", "F2"),
                listOf(emptyList(), listOf(feed)),
                StateFilter.ALL,
                emptySet(),
            )

        Assert.assertNull(sessionDs.peekNextSession())
        Assert.assertNull(sessionDs.getNextSession())
    }

    @Test
    fun `next folder stops for zero folders or a single empty folder`() {
        for (names in listOf(emptyList(), listOf("F1"))) {
            val sessionDs =
                SessionDataSource(
                    Session(FeedSet.folder("F1", emptySet())),
                    names,
                    names.map { emptyList<Feed>() },
                )
            Assert.assertNull(sessionDs.peekNextSession())
            Assert.assertNull(sessionDs.getNextSession())
        }
    }

    @Test
    fun `next folder stops after visiting an entirely empty folder list`() {
        val sessionDs =
            SessionDataSource(
                Session(FeedSet.folder("F2", emptySet())),
                folders,
                folders.map { emptyList<Feed>() },
            )
        Assert.assertNull(sessionDs.peekNextSession())
        Assert.assertNull(sessionDs.getNextSession())
    }

    @Test
    fun `next folder stops when every feed is excluded by the state filter`() {
        for (filter in listOf(StateFilter.BEST, StateFilter.SAVED)) {
            val sessionDs =
                SessionDataSource(
                    Session(FeedSet.folder("F1", setOf("10"))),
                    listOf("F1", "F2"),
                    listOf(listOf(createFeed("10", neutralCount = 2)), listOf(createFeed("20", neutralCount = 1))),
                    filter,
                    emptySet(),
                )
            Assert.assertNull(sessionDs.peekNextSession())
        }
    }

    @Test
    fun `next unread folder wraps past empty and ineligible folders`() {
        val sessionDs =
            SessionDataSource(
                Session(FeedSet.folder("F5", setOf("50"))),
                folders,
                listOf(
                    emptyList(),
                    listOf(createFeed("20", positiveCount = 1), createFeed("21")),
                    emptyList(),
                    emptyList(),
                    listOf(createFeed("50")),
                ),
                StateFilter.ALL,
                emptySet(),
            )
        Assert.assertEquals("F2", sessionDs.peekNextSession()?.folderName)
        Assert.assertEquals(setOf("20", "21"), sessionDs.getNextSession()?.feedSet?.flatFeedIds)
    }

    @Test
    fun `eligible origin remains the wrap target when all other folders are empty`() {
        val feed = createFeed("20", neutralCount = 1)
        val sessionDs =
            SessionDataSource(
                Session(FeedSet.folder("F2", setOf("20"))),
                listOf("F1", "F2", "F3"),
                listOf(emptyList(), listOf(feed), emptyList()),
                StateFilter.ALL,
                emptySet(),
            )
        Assert.assertEquals("F2", sessionDs.peekNextSession()?.folderName)
        Assert.assertEquals(setOf("20"), sessionDs.getNextSession()?.feedSet?.flatFeedIds)
    }

    @Test
    fun `single eligible folder and unknown folder still have no next folder`() {
        for ((activeFolder, names) in listOf("F1" to listOf("F1"), "Missing Folder" to listOf("F1", "F2"))) {
            val sessionDs =
                SessionDataSource(
                    Session(FeedSet.folder(activeFolder, setOf("10"))),
                    names,
                    names.map { listOf(createFeed("10", positiveCount = 1)) },
                    StateFilter.ALL,
                    emptySet(),
                )
            Assert.assertNull(sessionDs.peekNextSession())
        }
    }

    @Test
    fun `next folder tolerates missing children for some folder names`() {
        val sessionDs =
            SessionDataSource(
                Session(FeedSet.folder("F1", emptySet())),
                folders,
                listOf(emptyList()),
                StateFilter.ALL,
                emptySet(),
            )
        Assert.assertNull(sessionDs.peekNextSession())
    }

    private fun createFeed(
        id: String,
        positiveCount: Int = 0,
        neutralCount: Int = 0,
        negativeCount: Int = 0,
    ) = Feed().apply {
        feedId = id
        title = "Feed #$id"
        this.positiveCount = positiveCount
        this.neutralCount = neutralCount
        this.negativeCount = negativeCount
    }
}
