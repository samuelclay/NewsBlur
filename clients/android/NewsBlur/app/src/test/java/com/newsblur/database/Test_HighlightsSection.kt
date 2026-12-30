package com.newsblur.database

import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import com.google.gson.Gson
import com.newsblur.R
import com.newsblur.domain.SavedSearch
import com.newsblur.domain.StarredCount
import com.newsblur.domain.Story
import com.newsblur.util.FeedSet
import io.mockk.every
import io.mockk.mockk
import java.sql.DriverManager
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class Test_HighlightsSection {
    @Test
    fun test_starred_count_parses_is_highlights_and_pins_before_tags() {
        val gson = Gson()
        val highlights = gson.fromJson("""{"tag":null,"count":4,"is_highlights":true,"feed_id":null}""", StarredCount::class.java)
        val alphaTag = gson.fromJson("""{"tag":"AAA","count":9,"is_highlights":false,"feed_id":null}""", StarredCount::class.java)
        val zebraTag = gson.fromJson("""{"tag":"zebra","count":2,"is_highlights":false,"feed_id":null}""", StarredCount::class.java)

        assertTrue(highlights.isHighlights)
        assertFalse(alphaTag.isHighlights)

        val sorted = listOf(zebraTag, alphaTag, highlights).sortedWith(StarredCount.StarredCountComparatorByTag)
        assertTrue(sorted[0].isHighlights)
        assertEquals("AAA", sorted[1].tag)
        assertEquals("zebra", sorted[2].tag)
    }

    @Test
    fun test_story_highlights_preserve_commas_and_decode_legacy_values() {
        val original = arrayOf("Hello, world, this has commas", "Second passage")
        val encoded = Story.encodeHighlights(original)
        assertArrayEquals(original, Story.decodeHighlights(encoded))

        // Empty lists encode to empty string so SQLite highlights filters stay consistent.
        assertEquals("", Story.encodeHighlights(emptyList()))
        assertArrayEquals(emptyArray<String>(), Story.decodeHighlights(""))
        assertArrayEquals(emptyArray<String>(), Story.decodeHighlights(null))

        // Legacy comma-joined rows written before JSON encoding still decode.
        assertArrayEquals(arrayOf("first", "second"), Story.decodeHighlights("first,second"))
    }

    @Test
    fun test_highlights_feedset_is_distinct_from_saved_and_tags_and_roundtrips() {
        val highlights = FeedSet.allHighlights()
        assertTrue(highlights.isAllHighlights)
        assertFalse(highlights.isAllSaved)
        assertFalse(highlights.isSingleSavedTag)
        assertFalse(highlights.canMarkStoryRead())
        assertNotEquals(FeedSet.allSaved(), highlights)
        assertNotEquals(FeedSet.singleSavedTag("highlights"), highlights)

        val restored = FeedSet.fromCompactSerial(highlights.toCompactSerial())
        assertEquals(highlights, restored)
        assertTrue(restored.isAllHighlights)
    }

    @Test
    fun test_database_upgrade_from_14_to_15_adds_is_highlights_column() {
        val connection = DriverManager.getConnection("jdbc:sqlite::memory:")
        try {
            val database = mockk<SQLiteDatabase>()
            val helper = mockk<BlurDatabase>()
            every { helper.onCreate(any()) } answers { callOriginal() }
            every { helper.onUpgrade(any(), any(), any()) } answers { callOriginal() }
            every { database.execSQL(any()) } answers {
                connection.createStatement().use { it.execute(firstArg<String>()) }
                Unit
            }
            every { database.query(any(), any(), any(), any(), any(), any(), any()) } answers {
                val columns = secondArg<Array<String>?>()?.joinToString(", ") ?: "*"
                val selection = thirdArg<String?>()?.let { " WHERE $it" } ?: ""
                val statement = connection.prepareStatement("SELECT $columns FROM ${firstArg<String>()}$selection")
                arg<Array<String>?>(3)?.forEachIndexed { index, value -> statement.setString(index + 1, value) }
                val result = statement.executeQuery()
                mockk<Cursor>().also { cursor ->
                    every { cursor.moveToNext() } answers { result.next() }
                    every { cursor.getString(any()) } answers { result.getString(firstArg<Int>() + 1) }
                    every { cursor.close() } answers { result.close(); statement.close() }
                }
            }

            helper.onCreate(database)
            database.execSQL("ALTER TABLE starred_counts DROP COLUMN is_highlights")
            database.execSQL("INSERT INTO starred_counts (count, tag, feed_id) VALUES (5, 'reading', NULL)")

            helper.onUpgrade(database, 14, BlurDatabase.VERSION)

            database.execSQL("INSERT INTO starred_counts (count, tag, feed_id, is_highlights) VALUES (3, NULL, NULL, 1)")
            connection.createStatement().use { st ->
                st.executeQuery("SELECT count FROM starred_counts WHERE is_highlights = 1").use { rs ->
                    assertTrue(rs.next())
                    assertEquals(3, rs.getInt(1))
                }
                st.executeQuery("SELECT count, is_highlights FROM starred_counts WHERE tag = 'reading'").use { rs ->
                    assertTrue(rs.next())
                    assertEquals(5, rs.getInt(1))
                    assertEquals(0, rs.getInt(2))
                }
            }
        } finally {
            connection.close()
        }
    }

    @Test
    fun test_database_upgrade_reconciles_main_v15_v16_and_team_v20_to_latest() {
        fun withMemoryDb(block: (java.sql.Connection, SQLiteDatabase, BlurDatabase) -> Unit) {
            val connection = DriverManager.getConnection("jdbc:sqlite::memory:")
            try {
                val database = mockk<SQLiteDatabase>()
                val helper = mockk<BlurDatabase>()
                every { helper.onCreate(any()) } answers { callOriginal() }
                every { helper.onUpgrade(any(), any(), any()) } answers { callOriginal() }
                every { database.execSQL(any()) } answers {
                    connection.createStatement().use { it.execute(firstArg<String>()) }
                    Unit
                }
                every { database.query(any(), any(), any(), any(), any(), any(), any()) } answers {
                    val columns = secondArg<Array<String>?>()?.joinToString(", ") ?: "*"
                    val selection = thirdArg<String?>()?.let { " WHERE $it" } ?: ""
                    val statement = connection.prepareStatement("SELECT $columns FROM ${firstArg<String>()}$selection")
                    arg<Array<String>?>(3)?.forEachIndexed { index, value -> statement.setString(index + 1, value) }
                    val result = statement.executeQuery()
                    mockk<Cursor>().also { cursor ->
                        every { cursor.moveToNext() } answers { result.next() }
                        every { cursor.getString(any()) } answers { result.getString(firstArg<Int>() + 1) }
                        every { cursor.close() } answers { result.close(); statement.close() }
                    }
                }
                helper.onCreate(database)
                block(connection, database, helper)
            } finally {
                connection.close()
            }
        }

        // Upgrade from origin/main v15 and v16 (has is_highlights + optional legacy hash index, lacks team & relevance schema).
        for (previousVersion in listOf(15, 16)) {
            withMemoryDb { connection, database, helper ->
                database.execSQL("DROP INDEX reading_session_story_rank")
                database.execSQL("ALTER TABLE reading_session DROP COLUMN session_relevance_rank")
                database.execSQL("ALTER TABLE feeds DROP COLUMN notification_frequency")
                database.execSQL("ALTER TABLE feeds DROP COLUMN team_notifications")
                database.execSQL("ALTER TABLE feeds DROP COLUMN notification_own")
                database.execSQL("ALTER TABLE stories DROP COLUMN team_reads")
                database.execSQL("ALTER TABLE stories DROP COLUMN team_story")
                database.execSQL("ALTER TABLE stories DROP COLUMN team_notes_by")
                database.execSQL("ALTER TABLE stories DROP COLUMN user_notes")
                if (previousVersion == 16) {
                    database.execSQL("CREATE INDEX reading_session_story_hash_idx ON reading_session (session_story_hash)")
                }
                database.execSQL("INSERT INTO stories (story_hash, title) VALUES ('1:main', 'Main cached')")

                helper.onUpgrade(database, previousVersion, BlurDatabase.VERSION)

                database.execSQL("INSERT INTO reading_session (session_story_hash, session_relevance_rank) VALUES ('1:main', 7)")
                database.execSQL("UPDATE stories SET team_reads = '[]', team_story = '{}', team_notes_by = 'sam', user_notes = 'check' WHERE story_hash = '1:main'")
                database.execSQL("INSERT INTO feeds (_id, notification_frequency, team_notifications, notification_own) VALUES (1, 'immediately', '[]', '{}')")
                connection.createStatement().use { st ->
                    st.executeQuery("SELECT count(*) FROM sqlite_master WHERE type = 'index' AND name = 'reading_session_story_rank'").use { rs ->
                        assertTrue(rs.next())
                        assertEquals(1, rs.getInt(1))
                    }
                    st.executeQuery("SELECT count(*) FROM sqlite_master WHERE type = 'index' AND name = 'reading_session_story_hash_idx'").use { rs ->
                        assertTrue(rs.next())
                        assertEquals(0, rs.getInt(1))
                    }
                }
            }
        }

        // Upgrade from team v20 (has all team & relevance schema, lacks starred_counts.is_highlights).
        withMemoryDb { connection, database, helper ->
            database.execSQL("ALTER TABLE starred_counts DROP COLUMN is_highlights")
            database.execSQL("INSERT INTO starred_counts (count, tag, feed_id) VALUES (4, 'team', NULL)")

            helper.onUpgrade(database, 20, BlurDatabase.VERSION)

            database.execSQL("INSERT INTO starred_counts (count, tag, feed_id, is_highlights) VALUES (2, NULL, NULL, 1)")
            connection.createStatement().use { st ->
                st.executeQuery("SELECT count, is_highlights FROM starred_counts WHERE tag = 'team'").use { rs ->
                    assertTrue(rs.next())
                    assertEquals(4, rs.getInt(1))
                    assertEquals(0, rs.getInt(2))
                }
                st.executeQuery("SELECT count FROM starred_counts WHERE is_highlights = 1").use { rs ->
                    assertTrue(rs.next())
                    assertEquals(2, rs.getInt(1))
                }
            }
        }
    }

    @Test
    fun test_saved_search_localizes_highlights_title_via_resources() {
        val dbHelper = mockk<BlurDatabaseHelper>()
        every { dbHelper.getString(R.string.saved_stories_title) } returns "Artículos guardados"
        every { dbHelper.getString(R.string.highlights_title) } returns "Destacados"
        every { dbHelper.getStarredFeedByTag("highlights") } returns null

        val search = SavedSearch().apply {
            feedId = "starred-highlights"
            query = "rust"
        }
        val legacySearch = SavedSearch().apply {
            feedId = "starred:highlights"
            query = "rust"
        }

        // Invoke private getFeedTitle via reflection on unit-test JVM (ContentValues is an Android stub).
        val method = SavedSearch::class.java.getDeclaredMethod("getFeedTitle", BlurDatabaseHelper::class.java)
        method.isAccessible = true
        assertEquals("Artículos guardados - Destacados", method.invoke(search, dbHelper))
        assertEquals("Artículos guardados - Destacados", method.invoke(legacySearch, dbHelper))
    }
}
