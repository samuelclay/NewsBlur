package com.newsblur.database

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.os.CancellationSignal
import com.newsblur.relevance.RelevancePress
import com.newsblur.util.CursorFilters
import com.newsblur.util.CustomIconRenderer
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadFilter
import com.newsblur.util.StateFilter
import com.newsblur.util.StoryOrder
import io.mockk.Runs
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.slot
import io.mockk.unmockkConstructor
import io.mockk.unmockkStatic
import io.mockk.verify
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.sql.DriverManager

// Test_RelevanceSession.kt: the reading session in relevance order (DatabaseConstants.java getStorySortOrder,
// BlurDatabaseHelper.java placeRelevanceMoves): the list's order reads each story's rank through the session's index, and
// a press's moves land only in the session the press was made in.
class Test_RelevanceSession {
    private val database = mockk<SQLiteDatabase>(relaxed = true)
    private lateinit var helper: BlurDatabaseHelper

    @Before fun setUp() {
        mockkConstructor(BlurDatabase::class)
        every { anyConstructed<BlurDatabase>().ro } returns database
        every { anyConstructed<BlurDatabase>().rw } returns database
        every { database.query(any(), any(), any(), any(), any(), any(), any()) } returns mockk(relaxed = true)
        helper = BlurDatabaseHelper(mockk<Context>())
    }

    @After fun tearDown() {
        unmockkConstructor(BlurDatabase::class, ContentValues::class)
        unmockkStatic(android.util.Log::class, CustomIconRenderer::class)
    }

    @Test fun test_the_relevance_order_reads_each_storys_rank_through_the_session_index() {
        val sql = slot<String>()
        val cursor = mockk<Cursor>(relaxed = true)
        every { cursor.moveToFirst() } returns true
        every { database.rawQuery(capture(sql), any(), any<CancellationSignal>()) } returns cursor
        helper
            .getStoryListCursor(
                FeedSet.folder("Reading", setOf("1")),
                CursorFilters(StateFilter.ALL, ReadFilter.ALL, StoryOrder.RELEVANCE),
                mockk(),
            ).close()
        DriverManager.getConnection("jdbc:sqlite::memory:").use { db ->
            db.createStatement().use { statement ->
                statement.execute(DatabaseConstants.FEED_SQL)
                statement.execute(DatabaseConstants.STORY_SQL)
                statement.execute(DatabaseConstants.READING_SESSION_SQL)
                statement.execute(DatabaseConstants.READING_SESSION_INDEX_SQL)
                val plan = mutableListOf<String>()
                // Test_RelevanceSession.kt: the list's own query, with its arguments as placeholders bound to nothing.
                statement.executeQuery("EXPLAIN QUERY PLAN " + sql.captured.replace("?", "'1'")).use { rows ->
                    while (rows.next()) plan += rows.getString("detail")
                }
                // Test_RelevanceSession.kt: each story's rank is one search of the index by hash, not a scan of the session.
                val lookup = "SEARCH reading_session USING COVERING INDEX reading_session_story_rank (session_story_hash=?)"
                assertTrue("the rank is read through the index: $plan", plan.any { it == lookup })
            }
        }
    }

    // Test_RelevanceSession.kt: one press's write, recording whether the fetched stories were stored and the list placed.
    private inner class Write(
        val session: Long,
        val current: () -> Boolean = { true },
    ) {
        var stored = false
        var placed = false

        fun run(
            ranks: Map<String, Long> = mapOf("1:a" to 5L),
            adding: Map<String, Long> = mapOf("1:b" to 6L),
            leaving: List<String> = listOf("1:c"),
        ): Boolean = helper.placeRelevanceMoves(session, { current() }, { stored = true }, ranks, adding, leaving, { placed = true })
    }

    private fun stubWrites() {
        mockkConstructor(ContentValues::class)
        every { anyConstructed<ContentValues>().put(any<String>(), any<String>()) } returns Unit
        every { anyConstructed<ContentValues>().put(any<String>(), any<Long>()) } returns Unit
        mockkStatic(android.util.Log::class, CustomIconRenderer::class)
        every { android.util.Log.i(any(), any()) } returns 0
        every { CustomIconRenderer.clearCache() } just Runs
        every { anyConstructed<BlurDatabase>().dropAndRecreateTables() } just Runs
    }

    @Test fun test_a_press_answered_after_the_list_was_switched_or_reloaded_writes_nothing() {
        stubWrites()
        val session = helper.readingSessionVersion
        val first = Write(session)
        assertTrue(first.run())
        assertTrue(first.stored && first.placed)
        verify(exactly = 1) { database.update(DatabaseConstants.READING_SESSION_TABLE, any<ContentValues>(), any(), arrayOf("1:a")) }
        verify(exactly = 1) { database.insert(DatabaseConstants.READING_SESSION_TABLE, null, any<ContentValues>()) }
        verify(exactly = 1) { database.delete(DatabaseConstants.READING_SESSION_TABLE, any(), arrayOf("1:c")) }
        // Test_RelevanceSession.kt: switching lists (or reloading one) starts another session.
        helper.clearStorySession()
        val late = Write(session)
        assertFalse(late.run(ranks = mapOf("1:a" to 9L), adding = emptyMap(), leaving = listOf("1:d")))
        assertFalse(late.stored || late.placed)
        verify(exactly = 1) { database.update(DatabaseConstants.READING_SESSION_TABLE, any<ContentValues>(), any(), arrayOf("1:a")) }
        verify(exactly = 0) { database.delete(DatabaseConstants.READING_SESSION_TABLE, any(), arrayOf("1:d")) }
        assertEquals(session + 1, helper.readingSessionVersion)
    }

    @Test fun test_signing_out_while_a_promoted_story_is_fetched_stores_nothing_of_it() {
        stubWrites()
        val session = helper.readingSessionVersion
        // Test_RelevanceSession.kt: the fetch is under way when the account signs out (PrefsRepo.kt logout).
        helper.dropAndRecreateTables()
        val answered = Write(session)
        assertFalse(answered.run())
        assertFalse(answered.stored || answered.placed)
        verify(exactly = 0) { database.insert(DatabaseConstants.READING_SESSION_TABLE, null, any<ContentValues>()) }
    }

    @Test fun test_an_older_press_whose_fetch_ends_after_a_newer_press_writes_nothing() {
        stubWrites()
        val store = RelevancePress.Store()
        val older = store.send("1:x", 1, inList = true, held = RelevancePress.Store.Held(0, null))!!
        // Test_RelevanceSession.kt: the older press's fetch is still out when the newer press is made in the same list.
        store.send("1:y", -1, inList = true, held = RelevancePress.Store.Held(0, null))
        val late = Write(helper.readingSessionVersion) { store.moves(older, "snap1", "snap1") }
        assertFalse(late.run())
        assertFalse(late.stored || late.placed)
        verify(exactly = 0) { database.update(DatabaseConstants.READING_SESSION_TABLE, any<ContentValues>(), any(), any()) }
    }
}
