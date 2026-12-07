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

    @Test
    fun test_version_seventeen_gains_the_team_rules_and_the_own_setting_and_keeps_cached_feeds() {
        database.execSQL("ALTER TABLE feeds DROP COLUMN team_notifications")
        database.execSQL("ALTER TABLE feeds DROP COLUMN notification_own")
        database.execSQL("INSERT INTO feeds (_id, feed_name, notification_types) VALUES ('42', 'Bayport Ledger', '[\"android\"]')")

        helper.onUpgrade(database, 17, BlurDatabase.VERSION)

        assertEquals("Bayport Ledger", value("SELECT feed_name FROM feeds WHERE _id = '42'"))
        assertNull("A cached feed has no team rules until the next feed list", value("SELECT team_notifications FROM feeds WHERE _id = '42'"))
        database.execSQL("UPDATE feeds SET notification_own = '{\"notification_types\": [\"email\"]}' WHERE _id = '42'")
        assertEquals("{\"notification_types\": [\"email\"]}", value("SELECT notification_own FROM feeds WHERE _id = '42'"))
    }

    // Test_NotificationFrequencyStorage.kt: the app notifies by itself (the F-Droid build's sync, and any build's
    // notifications-only sync, BlurDatabaseHelper.java getNotifyFeeds and the NOTIFY_*_STORY_QUERY) from the feeds
    // table's notification_types and notification_filter, which on a team site the server gives as everything reaching
    // the person after their choices (contract section 3). So a rule they turned off, or dropped Phone from, sends
    // nothing to this device by itself, and a rule still sending Phone does.
    @Test
    fun test_a_team_rule_turned_off_or_with_phone_dropped_makes_this_device_notify_nothing_there() {
        fun entry(
            dropped: String,
            off: Boolean,
        ) = """[{"rule_id": 12, "place": {"kind": "folder", "folder_id": 31, "folder_path": ["Courts"]}, "trigger": "focus",
                 "frequency": "immediately", "channels": ["phone", "email"], "dropped": $dropped, "off": $off, "required": false,
                 "set_by": {"user_id": 7, "username": "devon"}, "changed_by": null, "required_by": null}]"""

        fun feed(json: String): Feed = Gson().fromJson(json, Feed::class.java)
        val sending =
            feed(
                """{"id": 1, "feed_title": "Bayport", "active": true, "notification_types": ["email", "ios", "android"],
                "notification_filter": "focus", "notification_frequency": "immediately", "team_notifications": ${entry("[]", false)}, "notification_own": null}""",
            )
        val phoneDropped =
            feed(
                """{"id": 2, "feed_title": "Harbor Court", "active": true, "notification_types": ["email"], "notification_filter": "focus",
                "notification_frequency": "immediately", "team_notifications": ${entry("[\"phone\"]", false)}, "notification_own": null}""",
            )
        val turnedOff =
            feed("""{"id": 3, "feed_title": "Appeals", "active": true, "team_notifications": ${entry("[]", true)}, "notification_own": null}""")

        val stored = listOf(sending, phoneDropped, turnedOff).map(::saveAndRead)
        assertEquals("The team's rules survive the feeds table", listOf(12L), com.newsblur.team.TeamNotifyYours.entries(stored[1]).map { it.ruleId })
        assertNull(stored[2].notificationTypes?.takeIf { it.isNotEmpty() })

        val notifying =
            connection.createStatement().use { statement ->
                statement
                    .executeQuery(
                        "SELECT _id FROM feeds WHERE (notification_filter = 'focus' OR notification_filter = 'unread') AND " +
                            DatabaseConstants.FEED_NOTIFIES_ANDROID,
                    ).use { result -> generateSequence { if (result.next()) result.getString(1) else null }.toList() }
            }
        assertEquals(listOf("1"), notifying)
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
