package com.newsblur.network

import com.google.gson.Gson
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.domain.StoriesResponse
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import io.mockk.slot
import kotlinx.coroutines.test.runTest
import okhttp3.FormBody
import org.junit.Assert.assertEquals
import org.junit.Test

// Test_StoryApiByHash.kt: how StoryApiImpl.kt asks /reader/river_stories for stories by hash: new stories of a list in
// relevance order as a POST with every parameter in its body, every other fetch as a GET as before.
class Test_StoryApiByHash {
    @Test
    fun test_new_stories_of_a_list_in_relevance_order_are_posted_with_every_parameter_in_the_body_and_others_asked_as_before() =
        runTest {
            val url = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES)
            val client = mockk<NetworkClient>()
            val answer = mockk<APIResponse>()
            every { answer.getResponse(any(), StoriesResponse::class.java) } returns StoriesResponse()
            val posted = slot<ValueMultimap>()
            coEvery { client.post(url, capture(posted)) } returns answer
            coEvery { client.get(url, any<ValueMultimap>()) } returns answer
            val api = StoryApiImpl(Gson(), client)

            api.getStoriesByHash(listOf("1:a"), relevance = listOf("order" to "relevance", "relevance_snapshot" to "snap1", "f" to "1", "f" to "2"))
            coVerify(exactly = 0) { client.get(any(), any<ValueMultimap>()) }
            val body = posted.captured.asFormEncodedRequestBody() as FormBody
            val sent = (0 until body.size).map { body.name(it) to body.value(it) }.sortedWith(compareBy({ it.first }, { it.second }))
            assertEquals(
                listOf("f" to "1", "f" to "2", "h" to "1:a", "include_hidden" to "true", "order" to "relevance", "relevance_snapshot" to "snap1"),
                sent,
            )

            api.getStoriesByHash(listOf("1:b"))
            coVerify(exactly = 1) { client.get(url, any<ValueMultimap>()) }
            coVerify(exactly = 1) { client.post(any(), any<ValueMultimap>()) }
        }
}
