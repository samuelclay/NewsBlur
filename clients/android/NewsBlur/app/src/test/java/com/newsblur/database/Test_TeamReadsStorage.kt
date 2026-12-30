package com.newsblur.database

import android.content.ContentValues
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.text.TextUtils
import com.google.gson.Gson
import com.newsblur.domain.Story
import com.newsblur.fragment.ReaderMetadataSnapshot
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.unmockkAll
import java.sql.Connection
import java.sql.DriverManager
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// Test_TeamReadsStorage.kt: who on the team read a story (team_reads) arrives on the story API, survives the trip
// through the stories table so rows and the reader say it offline, and gets its column on upgrade without losing
// cached stories or queued offline actions. A story that isn't a team story keeps no readers at all.
class Test_TeamReadsStorage {
    private lateinit var connection: Connection
    private lateinit var database: SQLiteDatabase
    private lateinit var helper: BlurDatabase

    @Before
    fun setUp() {
        connection = DriverManager.getConnection("jdbc:sqlite::memory:")
        database = mockk()
        helper = mockk()
        every { helper.onCreate(any()) } answers { callOriginal() }
        every { helper.onUpgrade(any(), any(), any()) } answers { callOriginal() }
        every { database.execSQL(any()) } answers {
            connection.createStatement().use { it.execute(firstArg<String>()) }
            Unit
        }
        every { database.query(any(), any(), any(), any(), any(), any(), any()) } answers {
            // Test_TeamReadsStorage.kt executes production migration SQL in real SQLite.
            val columns = secondArg<Array<String>?>()?.joinToString(", ") ?: "*"
            val selection = thirdArg<String?>()?.let { " WHERE $it" } ?: ""
            val statement = connection.prepareStatement("SELECT $columns FROM ${firstArg<String>()}$selection")
            val result = statement.executeQuery()
            mockk<Cursor>().also { cursor ->
                every { cursor.moveToNext() } answers { result.next() }
                every { cursor.getString(any()) } answers { result.getString(firstArg<Int>() + 1) }
                every { cursor.close() } answers { result.close(); statement.close() }
            }
        }
        helper.onCreate(database)
    }

    @After
    fun tearDown() {
        connection.close()
        unmockkAll()
    }

    @Test
    fun test_version_thirteen_gains_team_reads_and_keeps_cached_stories_and_queued_actions() {
        database.execSQL("ALTER TABLE stories DROP COLUMN team_reads")
        database.execSQL("INSERT INTO stories (story_hash, title) VALUES ('84:55cc21', 'Offline article')")
        database.execSQL("INSERT INTO story_actions (_id, time, action_params) VALUES (7, 1234, 'pending offline read')")

        helper.onUpgrade(database, 13, BlurDatabase.VERSION)

        assertEquals("Offline article", value("SELECT title FROM stories WHERE story_hash = '84:55cc21'"))
        assertEquals("pending offline read", value("SELECT action_params FROM story_actions WHERE _id = 7"))
        assertNull("A cached story has no readers until the next sync", value("SELECT team_reads FROM stories WHERE story_hash = '84:55cc21'"))
        database.execSQL("UPDATE stories SET team_reads = '[[24,100]]' WHERE story_hash = '84:55cc21'")
    }

    @Test
    fun test_a_table_already_at_the_latest_schema_upgrades_without_adding_the_column_twice() {
        helper.onUpgrade(database, 13, BlurDatabase.VERSION)
        database.execSQL("INSERT INTO stories (story_hash, team_reads) VALUES ('1:a', '[]')")
        assertEquals("[]", value("SELECT team_reads FROM stories WHERE story_hash = '1:a'"))
    }

    @Test
    fun test_team_reads_round_trip_through_story_values_and_cursor_and_a_story_without_them_stays_without() {
        val teamStory = Gson().fromJson("""{"story_hash": "84:55cc21", "team_reads": [[24, 1796075000], [25, 1796075100]]}""", Story::class.java)
        val ownStory = Gson().fromJson("""{"story_hash": "373:aaaaaa"}""", Story::class.java)
        assertNull(ownStory.teamReads)

        val restoredTeam = saveAndRead(teamStory)
        val restoredOwn = saveAndRead(ownStory)

        assertArrayEquals(longArrayOf(24, 1796075000), restoredTeam.teamReads!![0])
        assertEquals(2, restoredTeam.teamReads!!.size)
        assertNull("No readers is not the same as nobody having read it", restoredOwn.teamReads)
        assertEquals(
            "Reading the story back must not rebuild the header",
            ReaderMetadataSnapshot(teamStory).teamReads,
            ReaderMetadataSnapshot(restoredTeam).teamReads,
        )

        val before = ReaderMetadataSnapshot(restoredTeam)
        restoredTeam.teamReads = arrayOf(longArrayOf(24, 1796075000), longArrayOf(25, 1796075100), longArrayOf(26, 1796075200))
        assertNotEquals("A teammate's read redraws the Read by line", before, ReaderMetadataSnapshot(restoredTeam))
    }

    private fun saveAndRead(story: Story): Story {
        val saved = linkedMapOf<String, Any?>()
        mockkConstructor(ContentValues::class)
        every { anyConstructed<ContentValues>().put(any<String>(), any<String>()) } answers { saved[firstArg()] = secondArg<String?>() }
        every { anyConstructed<ContentValues>().put(any<String>(), any<Int>()) } answers { saved[firstArg()] = secondArg<Int?>() }
        every { anyConstructed<ContentValues>().put(any<String>(), any<Long>()) } answers { saved[firstArg()] = secondArg<Long?>() }
        every { anyConstructed<ContentValues>().put(any<String>(), any<Boolean>()) } answers {
            saved[firstArg()] = if (secondArg<Boolean?>() == true) 1 else 0
        }
        mockkStatic(TextUtils::class)
        every { TextUtils.split(any(), any<String>()) } answers { firstArg<String?>().orEmpty().split(",").filter { it.isNotEmpty() }.toTypedArray() }
        every { TextUtils.isEmpty(any()) } answers { firstArg<CharSequence?>().isNullOrEmpty() }
        every { TextUtils.join(any(), any<Array<Any?>>()) } answers { secondArg<Array<Any?>>().joinToString(firstArg<CharSequence>()) }

        story.getValues()
        val columns = saved.keys.toList()
        connection.prepareStatement(
            "INSERT INTO stories (${columns.joinToString(", ")}) VALUES (${columns.joinToString(", ") { "?" }})",
        ).use { insert ->
            columns.forEachIndexed { index, column -> insert.setObject(index + 1, saved[column]) }
            insert.executeUpdate()
        }
        val statement = connection.prepareStatement("SELECT * FROM stories WHERE story_hash = ?")
        statement.setString(1, story.storyHash)
        val result = statement.executeQuery()
        assertTrue(result.next())
        val columnNames = (1..result.metaData.columnCount).map { result.metaData.getColumnName(it) }
        val cursor = mockk<Cursor>()
        every { cursor.isBeforeFirst } returns false
        every { cursor.getColumnIndex(any()) } answers { columnNames.indexOf(firstArg<String>()) }
        every { cursor.getString(any()) } answers { result.getString(firstArg<Int>() + 1) }
        every { cursor.getInt(any()) } answers { result.getInt(firstArg<Int>() + 1) }
        every { cursor.getLong(any()) } answers { result.getLong(firstArg<Int>() + 1) }
        return Story.fromCursor(cursor).also {
            result.close()
            statement.close()
        }
    }

    private fun value(sql: String): String? =
        connection.createStatement().use { statement ->
            statement.executeQuery(sql).use { result ->
                assertTrue("Expected a preserved row: $sql", result.next())
                result.getString(1)
            }
        }
}
