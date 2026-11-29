package com.newsblur.util

import com.google.gson.Gson
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Classifier
import com.newsblur.network.FeedApi
import com.newsblur.network.StoryApi
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.service.NbSyncManager.UPDATE_STORY_CONTENT
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import io.mockk.verify
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_HiddenTextRefresh.kt: the server removes Hide Text matches from the story bodies it sends,
// so once a trainer save that changed a pattern lands, ReadingAction.kt fetches the loaded stories
// again (the trainer's story first), forgets their cached Text views and tells the reader to read
// them again, like media/js/newsblur/common/assetmodel.js refresh_hidden_text.
class Test_HiddenTextRefresh {
    private val feedApi = mockk<FeedApi>()
    private val storyApi = mockk<StoryApi>()
    private val db = mockk<BlurDatabaseHelper>(relaxed = true)
    private val refreshed = StoriesResponse()
    private val saved = Gson().fromJson("""{"code": 1}""", NewsBlurResponse::class.java)

    init {
        every { db.getReadingSessionStoryHashes() } returns listOf("610:a", "610:trained", "610:b")
        coEvery { storyApi.getStoriesByHash(any(), any()) } returns refreshed
    }

    private suspend fun save(
        response: NewsBlurResponse,
        change: Classifier.() -> Unit,
    ): NewsBlurResponse? {
        val classifier = Classifier()
        val original = classifier.snapshot()
        classifier.change()
        classifier.recordChanges(original)
        coEvery { feedApi.updateFeedIntel(any(), any()) } returns response
        val action = ReadingAction.UpdateIntel("610", classifier, FeedSet.singleFeed("610"), "610:trained")
        return action.doRemote(mockk(relaxed = true), feedApi, storyApi, db, StateFilter.SOME)
    }

    @Test
    fun test_a_hide_text_change_refetches_the_loaded_stories_trainer_story_first() =
        runTest {
            val result = save(saved) { hiddenTexts["The post * appeared first on *"] = Classifier.LIKE }

            val hashes = listOf("610:trained", "610:a", "610:b")
            coVerify { storyApi.getStoriesByHash(hashes, any()) }
            verify { db.insertStories(refreshed, StateFilter.SOME, false) }
            verify { db.clearStoryText(hashes) }
            assertTrue(result!!.impactCode and UPDATE_STORY_CONTENT != 0)
        }

    @Test
    fun test_other_classifier_changes_and_refused_saves_fetch_nothing() =
        runTest {
            save(saved) { title["Sponsor"] = Classifier.DISLIKE }
            val refused = Gson().fromJson("""{"code": -1, "message": "Hide Text requires Premium Archive"}""", NewsBlurResponse::class.java)
            save(refused) { hiddenTexts["Sponsored by *"] = Classifier.LIKE }

            coVerify(exactly = 0) { storyApi.getStoriesByHash(any(), any()) }
            verify(exactly = 0) { db.clearStoryText(any()) }
        }
}
