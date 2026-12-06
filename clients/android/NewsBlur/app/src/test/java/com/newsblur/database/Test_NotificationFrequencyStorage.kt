package com.newsblur.database

import android.content.ContentValues
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import com.google.gson.Gson
import com.newsblur.domain.Feed
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.unmockkAll
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import java.sql.Connection
import java.sql.DriverManager

// Test_NotificationFrequencyStorage.kt: how often a site's notifications come arrives with the feed list, survives the
// trip through the feeds table so the Notifications screen shows it offline, and gets its column on upgrade without
// losing cached feeds or queued offline actions.
class Test_NotificationFrequencyStorage {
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
            // Test_NotificationFrequencyStorage.kt executes production migration SQL in real SQLite.
            val columns = secondArg<Array<String>?>()?.joinToString(", ") ?: "*"
            val selection = thirdArg<String?>()?.let { " WHERE $it" } ?: ""
            val statement = connection.prepareStatement("SELECT $columns FROM ${firstArg<String>()}$selection")
            val result = statement.executeQuery()
            mockk<Cursor>().also { cursor ->
                every { cursor.moveToNext() } answers { result.next() }
                every { cursor.getString(any()) } answers { result.getString(firstArg<Int>() + 1) }
                every { cursor.close() } answers {
                    result.close()
                    statement.close()
                }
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
    fun test_version_sixteen_gains_the_notification_frequency_and_keeps_cached_feeds_and_queued_actions() {
        database.execSQL("ALTER TABLE feeds DROP COLUMN notification_frequency")
        database.execSQL("INSERT INTO feeds (_id, feed_name, notification_types) VALUES ('42', 'Bayport Ledger', '[\"android\"]')")
        database.execSQL("INSERT INTO story_actions (_id, time, action_params) VALUES (7, 1234, 'pending offline read')")

        helper.onUpgrade(database, 16, BlurDatabase.VERSION)

        assertEquals("Bayport Ledger", value("SELECT feed_name FROM feeds WHERE _id = '42'"))
        assertEquals("pending offline read", value("SELECT action_params FROM story_actions WHERE _id = 7"))
        assertNull(
            "A cached feed has no frequency until the next feed list",
            value("SELECT notification_frequency FROM feeds WHERE _id = '42'"),
        )
        database.execSQL("UPDATE feeds SET notification_frequency = 'hour_6' WHERE _id = '42'")
        assertEquals("hour_6", value("SELECT notification_frequency FROM feeds WHERE _id = '42'"))
    }

    @Test
    fun test_a_feeds_frequency_round_trips_through_the_feeds_table_and_a_feed_without_one_stays_without() {
        val listed =
            Gson().fromJson(
                """{"id": 42, "feed_title": "Bayport Ledger", "active": true, "notification_types": ["android"],
                "notification_filter": "unread", "notification_frequency": "hour_12"}""",
                Feed::class.java,
            )
        val plain = Gson().fromJson("""{"id": 43, "feed_title": "Courts", "active": true}""", Feed::class.java)

        assertEquals("hour_12", saveAndRead(listed).notificationFrequency)
        assertNull(saveAndRead(plain).notificationFrequency)
    }

    private fun saveAndRead(feed: Feed): Feed {
        val saved = linkedMapOf<String, Any?>()
        mockkConstructor(ContentValues::class)
        every { anyConstructed<ContentValues>().put(any<String>(), any<String>()) } answers { saved[firstArg()] = secondArg<String?>() }
        every { anyConstructed<ContentValues>().put(any<String>(), any<Int>()) } answers { saved[firstArg()] = secondArg<Int?>() }
        every { anyConstructed<ContentValues>().put(any<String>(), any<Long>()) } answers { saved[firstArg()] = secondArg<Long?>() }
        every { anyConstructed<ContentValues>().put(any<String>(), any<Boolean>()) } answers {
            saved[firstArg()] = if (secondArg<Boolean?>() == true) 1 else 0
        }

        feed.getValues()
        val columns = saved.keys.toList()
        connection
            .prepareStatement(
                "INSERT INTO feeds (${columns.joinToString(", ")}) VALUES (${columns.joinToString(", ") { "?" }})",
            ).use { insert ->
                columns.forEachIndexed { index, column -> insert.setObject(index + 1, saved[column]) }
                insert.executeUpdate()
            }
        val statement = connection.prepareStatement("SELECT * FROM feeds WHERE _id = ?")
        statement.setString(1, feed.feedId)
        val result = statement.executeQuery()
        assertTrue(result.next())
        val columnNames = (1..result.metaData.columnCount).map { result.metaData.getColumnName(it) }
        val cursor = mockk<Cursor>()
        every { cursor.isBeforeFirst } returns false
        every { cursor.getColumnIndex(any()) } answers { columnNames.indexOf(firstArg<String>()) }
        every { cursor.getString(any()) } answers { result.getString(firstArg<Int>() + 1) }
        every { cursor.getInt(any()) } answers { result.getInt(firstArg<Int>() + 1) }
        return Feed.fromCursor(cursor).also {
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
