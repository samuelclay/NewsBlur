package com.newsblur.network

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.newsblur.domain.Story
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadFilter
import com.newsblur.util.StoryOrder
import com.newsblur.util.TimelessReadsState
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_StoryApiTimelessContinuations.kt verifies StoryApiImpl follows bounded empty unread
 * continuations (has_more=true + advancing next_scan_offset) before returning to SyncService.
 */
class Test_StoryApiTimelessContinuations {
    @Test
    fun test_get_stories_follows_empty_unread_continuation_with_single_scan_offset() =
        runTest {
            TimelessReadsState.clearLoadedHashes()
            val networkClient = mockk<NetworkClient>()
            val capturedValues = mutableListOf<ValueMultimap>()

            val emptyPageJson =
                """
                {
                  "is_archive": true,
                  "archive_required": false,
                  "has_more": true,
                  "next_scan_offset": 4800,
                  "stories": []
                }
                """.trimIndent()
            val secondPageJson =
                """
                {
                  "is_archive": true,
                  "archive_required": false,
                  "has_more": false,
                  "next_scan_offset": null,
                  "stories": [
                    {
                      "story_hash": "777:abc123",
                      "story_feed_id": "777"
                    }
                  ]
                }
                """.trimIndent()

            val firstResponse =
                mockk<APIResponse> {
                    every { isError } returns false
                    every { getResponse(any(), StoriesResponse::class.java) } answers {
                        TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(emptyPageJson).asJsonObject)
                        StoriesResponse().apply { stories = emptyArray() }
                    }
                }
            val secondResponse =
                mockk<APIResponse> {
                    every { isError } returns false
                    every { getResponse(any(), StoriesResponse::class.java) } answers {
                        TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(secondPageJson).asJsonObject)
                        StoriesResponse().apply {
                            stories =
                                arrayOf(
                                    Story().apply {
                                        storyHash = "777:abc123"
                                        feedId = "777"
                                    },
                                )
                        }
                    }
                }

            var callIndex = 0
            coEvery { networkClient.get(any(), capture(capturedValues)) } answers {
                if (callIndex++ == 0) firstResponse else secondResponse
            }

            val result =
                StoryApiImpl(Gson(), networkClient).getStories(
                    fs = FeedSet.timelessReads(),
                    pageNumber = 1,
                    order = StoryOrder.NEWEST,
                    filter = ReadFilter.UNREAD,
                    infrequentCutoff = 0,
                )

            assertNotNull(result)
            assertEquals(1, result?.stories?.size)
            assertEquals("777:abc123", result?.stories?.first()?.storyHash)
            assertEquals(2, capturedValues.size)

            val firstParams = capturedValues[0].asFormEncodedRequestBody().utf8()
            val secondParams = capturedValues[1].asFormEncodedRequestBody().utf8().split("&")
            assertFalse(firstParams.contains("scan_offset="))
            assertEquals(listOf("scan_offset=4800"), secondParams.filter { it.startsWith("scan_offset=") })
            assertTrue(TimelessReadsState.snapshotLoadedHashes().contains("777:abc123"))
        }

    @Test
    fun test_cleared_feedset_search_query_does_not_fallback_to_stale_timeless_query() =
        runTest {
            TimelessReadsState.initializeForFeedSet(null, isArchive = true)
            TimelessReadsState.setQuery("stale-query-A")
            val networkClient = mockk<NetworkClient>()
            val capturedValues = mutableListOf<ValueMultimap>()
            val okResponse =
                mockk<APIResponse> {
                    every { isError } returns false
                    every { getResponse(any(), StoriesResponse::class.java) } returns
                        StoriesResponse().apply { stories = emptyArray() }
                }
            coEvery { networkClient.get(any(), capture(capturedValues)) } returns okResponse

            val fs = FeedSet.timelessReads().apply { searchQuery = null }
            StoryApiImpl(Gson(), networkClient).getStories(
                fs = fs,
                pageNumber = 1,
                order = StoryOrder.NEWEST,
                filter = ReadFilter.ALL,
                infrequentCutoff = 0,
            )

            assertEquals(1, capturedValues.size)
            val encoded = capturedValues[0].asFormEncodedRequestBody().utf8()
            assertFalse(encoded.contains("query="))
        }

    @Test
    fun test_get_stories_drops_stale_timeless_response_after_account_reset() =
        runTest {
            TimelessReadsState.resetForAccountChange()
            try {
                val networkClient = mockk<NetworkClient>()
                val staleJson =
                    """
                    {
                      "is_archive": true,
                      "archive_required": false,
                      "recent_searches": [{"query": "private old search"}],
                      "profile": {"custom_interests": ["old secret interest"]},
                      "stories": [
                        {
                          "story_hash": "888:stale1",
                          "story_feed_id": "888",
                          "timeless": {"theme": "ai", "theme_name": "AI & Machine Learning", "reading_minutes": 10}
                        }
                      ]
                    }
                    """.trimIndent()
                val staleResponse =
                    mockk<APIResponse> {
                        every { isError } returns false
                        every { getResponse(any(), StoriesResponse::class.java) } answers {
                            TimelessReadsState.captureFromStoriesResponse(JsonParser.parseString(staleJson).asJsonObject)
                            StoriesResponse().apply {
                                stories =
                                    arrayOf(
                                        Story().apply {
                                            storyHash = "888:stale1"
                                            feedId = "888"
                                        },
                                    )
                            }
                        }
                    }
                coEvery { networkClient.get(any<String>(), any<ValueMultimap>()) } answers {
                    // Simulate logout / Login As while the /timeless/stories request is in flight.
                    TimelessReadsState.resetForAccountChange()
                    staleResponse
                }

                val result =
                    StoryApiImpl(Gson(), networkClient).getStories(
                        fs = FeedSet.timelessReads(),
                        pageNumber = 1,
                        order = StoryOrder.NEWEST,
                        filter = ReadFilter.UNREAD,
                        infrequentCutoff = 0,
                    )

                assertNull(result)
                assertTrue(TimelessReadsState.profile.value.recentSearches.isEmpty())
                assertTrue(TimelessReadsState.profile.value.customInterests.isEmpty())
                assertNull(TimelessReadsState.getStoryMeta("888:stale1"))
                assertTrue(TimelessReadsState.snapshotLoadedHashes().isEmpty())
            } finally {
                TimelessReadsState.resetForAccountChange()
            }
        }

    private fun okhttp3.RequestBody.utf8(): String =
        Buffer().also { writeTo(it) }.readUtf8()
}
