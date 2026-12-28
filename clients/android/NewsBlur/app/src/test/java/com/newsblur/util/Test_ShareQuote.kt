package com.newsblur.util

import com.google.gson.Gson
import com.newsblur.database.BlurDatabaseHelper
import com.newsblur.domain.Story
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.APIConstants
import com.newsblur.network.APIResponse
import com.newsblur.network.FeedApi
import com.newsblur.network.NetworkClient
import com.newsblur.network.StoryApi
import com.newsblur.network.StoryApiImpl
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.service.SyncServiceState
import io.mockk.coEvery
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

@Suppress("ktlint:standard:class-naming")
class Test_ShareQuote {
    @Test
    fun test_extractQuoteAndComment_splitsLeadingBlockquoteAndUnescapesOnce() {
        val raw =
            "<blockquote>Tenting traps steam &amp; turns &lt;b&gt;crisp&lt;/b&gt; soft &amp;lt;literal&amp;gt;.</blockquote>" +
                "\nBest cooking tip."
        val (quote, comment) = ShareQuoteHelper.extractQuoteAndComment(raw)

        assertEquals("Tenting traps steam & turns <b>crisp</b> soft &lt;literal&gt;.", quote)
        assertEquals("Best cooking tip.", comment)
    }

    @Test
    fun test_extractQuoteAndComment_handlesQuoteOnlyCommentOnlyAndEmpty() {
        assertEquals("Only a quote" to "", ShareQuoteHelper.extractQuoteAndComment("<blockquote>Only a quote</blockquote>"))
        assertEquals("" to "Just a comment", ShareQuoteHelper.extractQuoteAndComment("Just a comment"))
        assertEquals("" to "", ShareQuoteHelper.extractQuoteAndComment(null))
        assertEquals("" to "", ShareQuoteHelper.extractQuoteAndComment("   "))
    }

    @Test
    fun test_extractQuoteAndComment_stripsInlineTagsAndDecodesNumericEntities() {
        val raw = "<blockquote><em>Wire</em> rack &mdash; 100&#37; &#x201C;crisp&#x201D;</blockquote>\nLine 1\nLine 2"
        val (quote, comment) = ShareQuoteHelper.extractQuoteAndComment(raw)

        assertEquals("Wire rack \u2014 100% \u201Ccrisp\u201D", quote)
        assertEquals("Line 1\nLine 2", comment)
    }

    @Test
    fun test_buildCommentsWithQuote_escapesCleanlyAndRoundTripsWithoutDoubleEscaping() {
        val originalQuote = "Salt & pepper < 2 tsp > pinch"
        val originalComment = "Great ratio"

        val encoded = ShareQuoteHelper.buildCommentsWithQuote(originalQuote, originalComment)
        assertEquals("<blockquote>Salt &amp; pepper &lt; 2 tsp &gt; pinch</blockquote>\nGreat ratio", encoded)

        val (roundTrippedQuote, roundTrippedComment) = ShareQuoteHelper.extractQuoteAndComment(encoded)
        assertEquals(originalQuote, roundTrippedQuote)
        assertEquals(originalComment, roundTrippedComment)

        // Re-encoding after edit must produce identical HTML without double-escaping &amp; -> &amp;amp;.
        assertEquals(encoded, ShareQuoteHelper.buildCommentsWithQuote(roundTrippedQuote, roundTrippedComment))
    }

    @Test
    fun test_buildCommentsWithQuote_handlesQuoteOnlyCommentOnlyAndBlank() {
        assertEquals("<blockquote>Quoted text</blockquote>", ShareQuoteHelper.buildCommentsWithQuote("Quoted text", "   "))
        assertEquals("Just a note", ShareQuoteHelper.buildCommentsWithQuote("", "Just a note"))
        assertEquals("", ShareQuoteHelper.buildCommentsWithQuote("  ", null))
    }

    @Test
    fun test_plainCommentForEditing_stripsLinkTagsWhilePreservingNewlinesAndComparisons() {
        val html = "Check <a href=\"https://newsblur.com\">https://newsblur.com</a>\n1 < 2 &amp; 3 > 1"
        assertEquals("Check https://newsblur.com\n1 < 2 & 3 > 1", ShareQuoteHelper.plainCommentForEditing(html))
    }

    @Test
    fun test_formatSendQuoteText_matchesExactAttributionAndPermalinkFormat() {
        assertEquals(
            "\u201CQuoted passage\u201D \u2014 Story Title\nhttps://example.com/post",
            ShareQuoteHelper.formatSendQuoteText("  Quoted passage  ", "Story Title", "https://example.com/post"),
        )
        assertEquals(
            "\u201CQuoted passage\u201D \u2014 Tom & Jerry\nhttps://example.com/post",
            ShareQuoteHelper.formatSendQuoteText("Quoted passage", "<em>Tom &amp; Jerry</em>", "https://example.com/post"),
        )
        assertEquals(
            "\u201CQuoted passage\u201D\nhttps://example.com/post",
            ShareQuoteHelper.formatSendQuoteText("Quoted passage", null, "https://example.com/post"),
        )
        assertEquals(
            "\u201CQuoted passage\u201D \u2014 Story Title",
            ShareQuoteHelper.formatSendQuoteText("Quoted passage", "Story Title", ""),
        )
    }

    @Test
    fun test_shareStoryAction_extractsQuoteAcrossOfflineJsonRoundTripAndSendsEmptyQuoteWhenCleared() =
        runTest {
            val combined = ShareQuoteHelper.buildCommentsWithQuote("Racks & grates", "Worth trying")
            val queued = ReadingAction.ShareStory("12:abc", "abc", "12", "99", combined)
            val restored = ReadingAction.fromJson(ReadingAction.toJson(queued)) as ReadingAction.ShareStory

            assertEquals("Racks & grates", restored.extractedQuote())

            val storyApi = mockk<StoryApi>()
            val okResponse = StoriesResponse().apply { story = Story() }
            coEvery { storyApi.shareStory(any(), any(), any(), any(), any()) } returns okResponse

            restored.doRemote(
                mockk<SyncServiceState>(relaxed = true),
                mockk<FeedApi>(),
                storyApi,
                mockk<BlurDatabaseHelper>(relaxed = true),
                StateFilter.ALL,
            )

            coVerify(exactly = 1) {
                storyApi.shareStory("abc", "12", combined, "99", "Racks & grates")
            }

            // Clearing the quote must still send quote="" explicitly to remove any prior quote server-side.
            val cleared = ReadingAction.ShareStory("12:abc", "abc", "12", null, "Comment without quote")
            assertEquals("", cleared.extractedQuote())

            cleared.doRemote(
                mockk<SyncServiceState>(relaxed = true),
                mockk<FeedApi>(),
                storyApi,
                mockk<BlurDatabaseHelper>(relaxed = true),
                StateFilter.ALL,
            )

            coVerify(exactly = 1) {
                storyApi.shareStory("abc", "12", "Comment without quote", null, "")
            }
        }

    @Test
    fun test_storyApiShareStory_postsQuoteParamIncludingExplicitEmptyQuote() =
        runTest {
            val networkClient = mockk<NetworkClient>()
            val apiResponse = mockk<APIResponse>()
            every { apiResponse.getResponse(any(), StoriesResponse::class.java) } returns StoriesResponse()
            val postedBodies = mutableListOf<String>()
            coEvery { networkClient.post(any(), any<ValueMultimap>()) } answers {
                val map = secondArg<ValueMultimap>()
                postedBodies.add(Buffer().also { map.asFormEncodedRequestBody().writeTo(it) }.readUtf8())
                apiResponse
            }

            val api = StoryApiImpl(Gson(), networkClient)
            api.shareStory("story-1", "feed-2", "<blockquote>A &amp; B</blockquote>\nNice", null, "A & B")
            api.shareStory("story-1", "feed-2", "Only comment", null, "")

            assertTrue(postedBodies[0].contains("${APIConstants.PARAMETER_SHARE_QUOTE}=A+%26+B"))
            assertTrue(postedBodies[0].contains("${APIConstants.PARAMETER_SHARE_COMMENT}="))
            assertTrue(postedBodies[1].contains("${APIConstants.PARAMETER_SHARE_QUOTE}="))
            assertFalse(postedBodies[1].contains("${APIConstants.PARAMETER_SHARE_QUOTE}=A"))
        }
}
