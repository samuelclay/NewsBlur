package com.newsblur.network

import com.google.gson.Gson
import com.newsblur.domain.FeedLogin
import com.newsblur.domain.FeedLogin.Method
import com.newsblur.network.domain.AddFeedResponse
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import okhttp3.FormBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

class Test_FeedLogin {
    @Test fun test_credentials_are_not_posted_for_http_or_a_mixed_url_and_login() =
        runTest {
            val client = mockk<NetworkClient>()
            val api = FeedApiImpl(Gson(), client)
            val login = FeedLogin(Method.Basic, "reader", "")
            assertNull(api.addFeed("http://publisher.example/feed", null, login))
            assertNull(api.addFeed("https://username:password@publisher.example/feed", null, login))
            assertNull(api.addFeed("", null, login))
            coVerify(exactly = 0) { client.postSensitive(any(), any()) }
        }

    @Test fun test_contact_fields_and_empty_password_stay_in_the_post_body() =
        runTest {
            val client = mockk<NetworkClient>()
            val response = mockk<APIResponse>()
            val posts = mutableListOf<FormBody>()
            val urls = mutableListOf<String>()
            coEvery { client.postSensitive(capture(urls), capture(posts)) } returns response
            every { response.getResponse(any(), AddFeedResponse::class.java) } returns AddFeedResponse()
            val api = FeedApiImpl(Gson(), client)
            val url = "https://publisher.example/feed?list=1&format=atom"
            api.addFeed(url, "Books", FeedLogin(Method.Basic, "reader+rss@example.org", ""))
            api.addFeed(url, null, FeedLogin(Method.Header, "X-Key", "key&value"), "22")
            api.addFeed("", null, FeedLogin(Method.Cookie, "", "session=a+b"), "33")
            api.addFeed("", null, FeedLogin(Method.Bearer, "", "token"), "33")
            val fields = posts.map { body -> (0 until body.size).associate { body.name(it) to body.value(it) } }
            assertEquals(setOf("https://newsblur.com/reader/add_url"), urls.toSet())
            assertEquals(url, fields[0]["url"])
            assertEquals("Books", fields[0]["folder"])
            assertEquals("reader+rss@example.org", fields[0]["feed_auth_username"])
            assertEquals("", fields[0]["feed_auth_secret"])
            assertEquals("X-Key", fields[1]["feed_auth_header"])
            assertEquals("key&value", fields[1]["feed_auth_secret"])
            assertEquals("22", fields[1]["feed_auth_feed_id"])
            assertEquals(url, fields[1]["url"])
            assertEquals("", fields[2]["url"])
            assertEquals("session=a+b", fields[2]["feed_auth_secret"])
            assertFalse(fields.drop(1).any { "folder" in it || "folder_path" in it || "feed_auth_username" in it })
            assertEquals(listOf("basic", "header", "cookie", "bearer"), fields.map { it["feed_auth_type"] })
        }
}
