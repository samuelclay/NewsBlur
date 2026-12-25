package com.newsblur.network

import android.os.Handler
import android.os.Looper
import com.newsblur.preference.PrefsRepo
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkConstructor
import io.mockk.mockkStatic
import io.mockk.slot
import io.mockk.unmockkConstructor
import io.mockk.unmockkStatic
import io.mockk.verify
import okhttp3.OkHttpClient
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

class Test_NewsBlurSocketClientSubscriptions {
    private val prefsRepo = mockk<PrefsRepo>(relaxed = true)
    private val okHttpClient = mockk<OkHttpClient>()
    private val webSocket = mockk<WebSocket>(relaxed = true)
    private val listener = slot<WebSocketListener>()
    private val sent = mutableListOf<String>()

    @Before
    fun setUp() {
        mockkStatic(Looper::class)
        every { Looper.getMainLooper() } returns mockk()
        mockkConstructor(Handler::class)
        every { anyConstructed<Handler>().post(any()) } answers {
            firstArg<Runnable>().run()
            true
        }
        every { prefsRepo.getCustomServer() } returns null
        every { okHttpClient.newWebSocket(any(), capture(listener)) } returns webSocket
        every { webSocket.send(any<String>()) } answers {
            sent += firstArg<String>()
            true
        }
    }

    @After
    fun tearDown() {
        unmockkConstructor(Handler::class)
        unmockkStatic(Looper::class)
    }

    private fun openConnection(client: NewsBlurSocketClient) {
        listener.captured.onMessage(webSocket, """0{"sid":"abc","pingInterval":30000,"pingTimeout":120000}""")
        listener.captured.onMessage(webSocket, "40")
    }

    @Test
    fun test_ask_ai_connect_keeps_the_feeds_realtime_subscribed() {
        val client = NewsBlurSocketClient(prefsRepo, okHttpClient)
        client.connect("sam", listOf("1", "social:7"))
        openConnection(client)

        // AskAiViewModel.kt only makes sure the socket is up.
        client.connect("sam")
        client.connect("sam", listOf("1", "2", "social:7"))

        verify(exactly = 1) { okHttpClient.newWebSocket(any(), any()) }
        assertEquals(
            listOf(
                """42["subscribe:feeds",["1","social:7"],"sam"]""",
                """42["subscribe:feeds",["1","2","social:7"],"sam"]""",
            ),
            sent.filter { it.startsWith("42") },
        )
    }

    @Test
    fun test_feed_and_user_events_reach_handlers_with_channel_and_message() {
        val client = NewsBlurSocketClient(prefsRepo, okHttpClient)
        val received = mutableListOf<List<Any?>>()
        val firstArguments = mutableListOf<Any?>()
        client.subscribeArguments("user:update") { received += it }
        client.subscribe("user:update") { firstArguments += it }
        client.connect("sam", listOf("1"))
        openConnection(client)

        listener.captured.onMessage(webSocket, """42["user:update","sam","story:read:1:abc"]""")

        assertEquals(listOf(listOf("sam", "story:read:1:abc")), received)
        assertEquals(listOf<Any?>("sam"), firstArguments)
    }

    @Test
    fun test_reconnect_if_stale_keeps_fresh_socket_and_replaces_stale_socket() {
        var nowMs = 1_000_000L
        val firstSocket = mockk<WebSocket>(relaxed = true)
        val secondSocket = mockk<WebSocket>(relaxed = true)
        every { firstSocket.send(any<String>()) } answers {
            sent += firstArg<String>()
            true
        }
        every { secondSocket.send(any<String>()) } returns true
        every { okHttpClient.newWebSocket(any(), capture(listener)) } returnsMany listOf(firstSocket, secondSocket)

        val client = NewsBlurSocketClient(prefsRepo, okHttpClient, clock = { nowMs })
        client.connect("sam", listOf("1"))
        listener.captured.onMessage(firstSocket, """0{"sid":"abc","pingInterval":30000,"pingTimeout":120000}""")
        listener.captured.onMessage(firstSocket, "40")
        assertTrue(client.subscribed.value)

        // Test_NewsBlurSocketClientSubscriptions.kt: an Engine.IO ping refreshes wall-clock activity.
        nowMs += 25_000L
        listener.captured.onMessage(firstSocket, "2")
        nowMs += 40_000L // 40s since ping <= 30s interval + 15s grace
        client.reconnectIfStale()
        verify(exactly = 1) { okHttpClient.newWebSocket(any(), any()) }
        assertTrue(client.subscribed.value)

        // Past serverPingIntervalMs + STALE_ACTIVITY_GRACE_MS (45s): tears down, clears subscribed, reconnects immediately.
        nowMs += 6_000L
        client.reconnectIfStale()
        verify(exactly = 1) { firstSocket.cancel() }
        assertFalse(client.subscribed.value)
        verify(exactly = 2) { okHttpClient.newWebSocket(any(), any()) }
    }

    @Test
    fun test_stuck_connecting_and_failed_send_trigger_reconnect() {
        var nowMs = 2_000_000L
        val firstSocket = mockk<WebSocket>(relaxed = true)
        val secondSocket = mockk<WebSocket>(relaxed = true)
        val thirdSocket = mockk<WebSocket>(relaxed = true)
        every { secondSocket.send("3") } returns false
        every { secondSocket.send(neq("3")) } returns true
        every { thirdSocket.send(any<String>()) } returns true
        every { okHttpClient.newWebSocket(any(), capture(listener)) } returnsMany listOf(firstSocket, secondSocket, thirdSocket)

        val client = NewsBlurSocketClient(prefsRepo, okHttpClient, clock = { nowMs })
        client.connect("sam", listOf("1"))
        nowMs += 10_000L
        client.reconnectIfStale()
        verify(exactly = 1) { okHttpClient.newWebSocket(any(), any()) }

        // Handshake stuck past STUCK_CONNECTING_MS (15s) is replaced immediately by connect().
        nowMs += 6_000L
        client.connect("sam", listOf("1"))
        verify(exactly = 1) { firstSocket.cancel() }
        verify(exactly = 2) { okHttpClient.newWebSocket(any(), any()) }

        // Open second socket, then fail pong send -> handleDisconnect clears subscribed and schedules backoff;
        // reconnectIfStale() cuts through the backoff immediately.
        listener.captured.onMessage(secondSocket, """0{"sid":"def","pingInterval":30000,"pingTimeout":120000}""")
        listener.captured.onMessage(secondSocket, "40")
        assertTrue(client.subscribed.value)
        listener.captured.onMessage(secondSocket, "2")
        assertFalse(client.subscribed.value)
        client.reconnectIfStale()
        verify(exactly = 3) { okHttpClient.newWebSocket(any(), any()) }
    }
}
