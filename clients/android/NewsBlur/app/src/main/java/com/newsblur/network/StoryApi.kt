package com.newsblur.network

import com.newsblur.network.domain.CommentResponse
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.network.domain.StarredStoryHashesResponse
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.network.domain.StoryChangesResponse
import com.newsblur.network.domain.StoryTextResponse
import com.newsblur.network.domain.UnreadStoryHashesResponse
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadFilter
import com.newsblur.util.StoryOrder

interface StoryApi {
    suspend fun getStories(
        fs: FeedSet,
        pageNumber: Int,
        order: StoryOrder,
        filter: ReadFilter,
        infrequentCutoff: Int,
        // StoryApi.kt: what a page of a list in relevance order adds (relevance/RelevanceList.kt pageParams).
        relevance: List<Pair<String, String>> = emptyList(),
    ): StoriesResponse?

    // StoryApi.kt fetches page-1 stories for RealtimeUpdates.kt reconnect catch-up without
    // clobbering the open river's Redis pagination cache (dashboard=true on river_stories).
    suspend fun getLatestStoriesForCatchUp(
        fs: FeedSet,
        filter: ReadFilter,
        infrequentCutoff: Int,
        limit: Int,
    ): StoriesResponse?

    suspend fun getTryFeedStories(
        feedId: String,
        order: StoryOrder,
        filter: ReadFilter,
        forceRefresh: Boolean,
    ): StoriesResponse?

    // StoryApi.kt: showHiddenText marks the text the reader's Hide Text patterns removed instead
    // of leaving it out (apps/analyzer/hidden_text.py), for ReadingItemFragment.kt's header link.
    suspend fun getStoryText(
        feedId: String?,
        storyId: String,
        showHiddenText: Boolean = false,
    ): StoryTextResponse?

    suspend fun getStoryChanges(
        storyHash: String?,
        showChanges: Boolean,
        showHiddenText: Boolean = false,
    ): StoryChangesResponse?

    suspend fun markStoryHashUnread(hash: String?): NewsBlurResponse?

    suspend fun markStoryAsUnstarred(storyHash: String?): NewsBlurResponse?

    // StoryApi.kt asks for every feed when feedIds is null. apps/reader/views.py unread_story_hashes
    // treats an empty list the same way, so a caller that wants no feeds must not call this.
    // StoryApi.kt: a cancellable request is a single attempt that a coroutine timeout really aborts. StoryPush.kt
    // needs that inside Firebase's short delivery window; every other caller keeps the retrying request.
    suspend fun getUnreadStoryHashes(
        feedIds: Collection<String>? = null,
        cancellable: Boolean = false,
    ): UnreadStoryHashesResponse

    suspend fun getStarredStoryHashes(): StarredStoryHashesResponse

    // StoryApi.kt: relevance, for new stories of a list in relevance order, names the list's snapshot so the server
    // places each in its group (relevance/RelevanceRules.kt arrivalParams); empty for every other fetch.
    suspend fun getStoriesByHash(
        storyHashes: List<String>,
        cancellable: Boolean = false,
        relevance: List<Pair<String, String>> = emptyList(),
    ): StoriesResponse?

    suspend fun markStoryAsRead(
        storyHash: String,
        readTimesJson: String? = null,
    ): NewsBlurResponse?

    suspend fun submitReadTimes(readTimesJson: String): NewsBlurResponse?

    suspend fun markStoryAsStarred(
        storyHash: String,
        highlights: List<String>,
        userTags: List<String>,
    ): NewsBlurResponse?

    suspend fun shareStory(
        storyId: String?,
        feedId: String?,
        comment: String?,
        sourceUserId: String?,
        quote: String? = null,
    ): StoriesResponse?

    suspend fun unshareStory(
        storyId: String?,
        feedId: String?,
    ): StoriesResponse?

    suspend fun favouriteComment(
        storyId: String?,
        commentUserId: String?,
        feedId: String?,
    ): NewsBlurResponse?

    suspend fun unFavouriteComment(
        storyId: String?,
        commentUserId: String?,
        feedId: String?,
    ): NewsBlurResponse?

    suspend fun replyToComment(
        storyId: String?,
        storyFeedId: String?,
        commentUserId: String?,
        reply: String?,
    ): CommentResponse?

    suspend fun editReply(
        storyId: String?,
        storyFeedId: String?,
        commentUserId: String?,
        replyId: String?,
        reply: String?,
    ): CommentResponse?

    suspend fun deleteReply(
        storyId: String?,
        storyFeedId: String?,
        commentUserId: String?,
        replyId: String?,
    ): CommentResponse?

    suspend fun saveExternalStory(
        storyTitle: String,
        storyUrl: String,
    ): APIResponse

    suspend fun shareExternalStory(
        storyTitle: String,
        storyUrl: String,
        shareComments: String,
    ): APIResponse
}
