package com.newsblur.util

import com.google.gson.Gson
import com.newsblur.domain.Feed
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIResponse
import com.newsblur.network.FeedApiImpl
import com.newsblur.network.NetworkClient
import com.newsblur.network.domain.NewsBlurResponse
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import okhttp3.FormBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_NotificationFrequency.kt: How often (NotificationFrequency.kt) on the Notifications screen.
//
// The ways it can fail, listed before its code: it shows Immediately for a site the feed list says is hour_6, or
// shows with no channel on; choosing a frequency resets a channel or the filter; a channel change sends a frequency the
// reader did not choose, or choosing the option already shown sends one; a queued change loses its frequency.
class Test_NotificationFrequency {
    private fun feed(
        types: List<String>?,
        filter: String? = Feed.NOTIFY_FILTER_UNREAD,
        frequency: String? = null,
    ) = Feed().apply {
        feedId = "42"
        notificationTypes = types?.toMutableList()
        notificationFilter = filter
        notificationFrequency = frequency
    }

    @Test fun test_how_often_reads_the_feed_lists_frequency_and_shows_only_while_a_channel_is_on() {
        val listed =
            Gson().fromJson(
                """{"id": 42, "notification_types": ["ios"], "notification_filter": "focus", "notification_frequency": "hour_6"}""",
                Feed::class.java,
            )
        assertEquals(NotificationFrequency.HOUR_6, NotificationFrequency.of(listed))
        // Test_NotificationFrequency.kt: no frequency stored, or one this app doesn't know, reads Immediately.
        assertEquals(NotificationFrequency.IMMEDIATELY, NotificationFrequency.of(feed(listOf("email"))))
        assertEquals(NotificationFrequency.IMMEDIATELY, NotificationFrequency.of(feed(listOf("email"), frequency = "hour_48")))

        assertTrue(NotificationFrequency.shows(listed))
        assertFalse(NotificationFrequency.shows(feed(emptyList(), filter = null, frequency = "hour_6")))
        assertFalse(NotificationFrequency.shows(feed(null, filter = null)))
        // Test_NotificationFrequency.kt: every choice but Immediately says what it means in a sentence of its own.
        assertEquals(listOf(NotificationFrequency.IMMEDIATELY), NotificationFrequency.entries.filter { it.note == null })
    }

    @Test fun test_choosing_sends_the_chosen_frequency_with_the_channels_and_filter_as_they_are_and_nothing_else_sends_one() =
        runTest {
            val chosen = feed(listOf("email", "android"), frequency = "hour_6")
            assertNull("The option already shown sends nothing", NotificationFrequency.choose(chosen, NotificationFrequency.HOUR_6))
            assertEquals("hour_24", NotificationFrequency.choose(chosen, NotificationFrequency.HOUR_24))
            assertEquals(listOf("email", "android"), chosen.notificationTypes)
            assertEquals(Feed.NOTIFY_FILTER_UNREAD, chosen.notificationFilter)

            // Test_NotificationFrequency.kt: what POST /notifications/feed/ carries for a choice, and for a channel change.
            val posted = mutableListOf<ValueMultimap>()
            val networkClient = mockk<NetworkClient>()
            val answer = mockk<APIResponse> { every { getResponse(any(), NewsBlurResponse::class.java) } returns NewsBlurResponse() }
            coEvery { networkClient.post(any<String>(), capture(posted)) } returns answer
            val api = FeedApiImpl(Gson(), networkClient)
            api.updateFeedNotifications("42", chosen.notificationTypes, chosen.notificationFilter, "hour_24")
            api.updateFeedNotifications("42", chosen.notificationTypes, chosen.notificationFilter)

            fun fields(values: ValueMultimap): Set<Pair<String, String>> {
                val form = values.asFormEncodedRequestBody() as FormBody
                return (0 until form.size).map { form.name(it) to form.value(it) }.toSet()
            }
            val channels =
                setOf(
                    "feed_id" to "42",
                    "notification_types" to "email",
                    "notification_types" to "android",
                    "notification_filter" to "unread",
                    // Test_NotificationFrequency.kt: every save says the setting is the person's own, a site that is no
                    // team's included, and sends nothing else new.
                    "own" to "1",
                )
            assertEquals(channels + ("notification_frequency" to "hour_24"), fields(posted[0]))
            assertEquals(channels, fields(posted[1]))

            // Test_NotificationFrequency.kt: a change queued offline keeps its frequency, and one queued before this app
            // sent frequencies reads none, so it leaves the stored one as it is.
            val queued = ReadingAction.fromJson(ReadingAction.toJson(ReadingAction.SetNotify("42", listOf("email"), "unread", "hour_24")))
            assertEquals("hour_24", (queued as ReadingAction.SetNotify).notifyFrequency)
            val older =
                ReadingAction.fromJson(
                    """{"type": "SET_NOTIFY", "feedId": "42", "notifyTypes": ["email"], "notifyFilter": "unread", "time": 1, "tried": 0}""",
                )
            assertNull((older as ReadingAction.SetNotify).notifyFrequency)
        }
}
