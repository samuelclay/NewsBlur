package com.newsblur.network

import android.content.ContentValues
import android.net.Uri
import androidx.core.net.toUri
import com.google.gson.Gson
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.domain.CommentResponse
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.network.domain.StarredStoryHashesResponse
import com.newsblur.network.domain.StoriesResponse
import com.newsblur.network.domain.StoryChangesResponse
import com.newsblur.network.domain.StoryTextResponse
import com.newsblur.network.domain.UnreadStoryHashesResponse
import com.newsblur.team.TeamStateStore
import com.newsblur.util.FeedSet
import com.newsblur.util.ReadFilter
import com.newsblur.util.StoryOrder
import com.newsblur.util.TimelessReadsState
import com.newsblur.widget.WidgetUtils
import java.lang.Boolean
import kotlin.IllegalStateException
import kotlin.Int
import kotlin.String
import kotlin.apply

class StoryApiImpl(
    private val gson: Gson,
    private val networkClient: NetworkClient,
) : StoryApi {
    companion object {
        private const val MAX_TIMELESS_UNREAD_CONTINUATIONS = 5
    }

    private fun buildTimelessStoryParams(
        fs: FeedSet,
        pageNumber: Int,
        order: StoryOrder,
        filter: ReadFilter,
        scanOffsetOverride: Int?,
    ): ValueMultimap {
        val params = ValueMultimap()
        val filters = TimelessReadsState.snapshotFilters(fs.timelessThemeSlug)
        if (filters.theme.isNotEmpty()) {
            params.put("theme", filters.theme)
        }
        if (filters.sort.isNotEmpty()) {
            params.put("sort", filters.sort)
        }
        if (filters.readingTime.isNotEmpty() && filters.readingTime != "all") {
            params.put("reading_time", filters.readingTime)
        }
        for (tag in filters.tags) {
            params.put("tags[]", tag)
        }
        if (pageNumber > 1) {
            for (hash in TimelessReadsState.snapshotLoadedHashes()) {
                params.put("exclude_hashes[]", hash)
            }
        }
        val effectiveScanOffset =
            scanOffsetOverride ?: if (pageNumber > 1) TimelessReadsState.snapshotNextScanOffset() else 0
        if (effectiveScanOffset > 0) {
            params.put("scan_offset", effectiveScanOffset.toString())
        }
        params.put(APIConstants.PARAMETER_PAGE_NUMBER, pageNumber.toString())
        params.put(APIConstants.PARAMETER_READ_FILTER, filter.parameterValue)
        params.put(APIConstants.PARAMETER_ORDER, order.parameterValue)
        // StoryApiImpl.kt: fs.searchQuery is the single canonical query synchronized across both
        // TimelessFilterBar and ItemsList.checkSearchQuery(); never fall back to a cleared query.
        val canonicalQuery = fs.searchQuery?.trim()
        if (!canonicalQuery.isNullOrEmpty()) {
            params.put(APIConstants.PARAMETER_QUERY, canonicalQuery)
        }
        return params
    }
    override suspend fun getTryFeedStories(
        feedId: String,
        order: StoryOrder,
        filter: ReadFilter,
        forceRefresh: kotlin.Boolean,
    ): StoriesResponse? {
        val path = if (forceRefresh) APIConstants.PATH_REFRESH_FEED else APIConstants.PATH_FEED_STORIES
        val url = APIConstants.buildUrl(path).toUri().buildUpon().appendPath(feedId).build().toString()
        val values = ValueMultimap().apply {
            put(APIConstants.PARAMETER_PAGE_NUMBER, "1")
            put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
            put(APIConstants.PARAMETER_READ_FILTER, filter.parameterValue)
            put(APIConstants.PARAMETER_ORDER, order.parameterValue)
            if (!forceRefresh) put("insta_fetch", APIConstants.VALUE_TRUE)
        }
        return networkClient.getCancellable(url, values).getResponse(gson, StoriesResponse::class.java)
    }

    override suspend fun getStories(
        fs: FeedSet,
        pageNumber: Int,
        order: StoryOrder,
        filter: ReadFilter,
        infrequentCutoff: Int,
        relevance: List<Pair<String, String>>,
    ): StoriesResponse? {
        val uri: Uri
        val values = ValueMultimap()

        // create the URI and populate request params depending on what kind of stories we want
        if (fs.isForWidget) {
            uri = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES).toUri()
            for (feedId in fs.allFeeds) values.put(APIConstants.PARAMETER_FEEDS, feedId)
            values.put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_FALSE)
            values.put(APIConstants.PARAMETER_INFREQUENT, APIConstants.VALUE_FALSE)
            values.put(APIConstants.PARAMETER_LIMIT, WidgetUtils.STORIES_LIMIT.toString())
        } else if (fs.getSingleFeed() != null) {
            uri =
                APIConstants
                    .buildUrl(APIConstants.PATH_FEED_STORIES)
                    .toUri()
                    .buildUpon()
                    .appendPath(fs.getSingleFeed())
                    .build()
            values.put(APIConstants.PARAMETER_FEEDS, fs.getSingleFeed())
            values.put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
            if (fs.isFilterSaved) values.put(APIConstants.PARAMETER_READ_FILTER, APIConstants.VALUE_STARRED)
        } else if (fs.multipleFeeds != null) {
            uri = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES).toUri()
            for (feedId in fs.multipleFeeds) values.put(APIConstants.PARAMETER_FEEDS, feedId)
            values.put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
            if (fs.isFilterSaved) values.put(APIConstants.PARAMETER_READ_FILTER, APIConstants.VALUE_STARRED)
        } else if (fs.singleSocialFeed != null) {
            val feedId = fs.singleSocialFeed.key
            val username = fs.singleSocialFeed.value
            uri =
                APIConstants
                    .buildUrl(
                        APIConstants.PATH_SOCIALFEED_STORIES,
                    ).toUri()
                    .buildUpon()
                    .appendPath(feedId)
                    .appendPath(username)
                    .build()
            values.put(APIConstants.PARAMETER_USER_ID, feedId)
            values.put(APIConstants.PARAMETER_USERNAME, username)
        } else if (fs.multipleSocialFeeds != null) {
            uri = APIConstants.buildUrl(APIConstants.PATH_SHARED_RIVER_STORIES).toUri()
            for (entry in fs.multipleSocialFeeds.entries) {
                values.put(APIConstants.PARAMETER_FEEDS, entry.key)
            }
        } else if (fs.isInfrequent) {
            uri = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES).toUri()
            values.put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
            values.put(APIConstants.PARAMETER_INFREQUENT, infrequentCutoff.toString())
        } else if (fs.isTimelessReads) {
            // StoryApiImpl.kt routes Timeless Reads directly to /timeless/stories with theme, sort, reading time, and tag filters.
            // Follow bounded empty unread continuations (has_more=true + advancing next_scan_offset)
            // before returning so SyncService.kt does not mark the feed set prematurely exhausted.
            val requestGeneration = TimelessReadsState.currentAccountGeneration()
            val timelessUrl = APIConstants.buildUrl(APIConstants.PATH_TIMELESS_STORIES)
            if (pageNumber <= 1) {
                TimelessReadsState.clearLoadedHashes()
            }
            var currentCursor = if (pageNumber > 1) TimelessReadsState.snapshotNextScanOffset() else 0
            var response: APIResponse =
                networkClient.get(
                    timelessUrl,
                    buildTimelessStoryParams(fs, pageNumber, order, filter, currentCursor),
                )
            if (TimelessReadsState.currentAccountGeneration() != requestGeneration) {
                return null
            }
            var parsed =
                TimelessReadsState.withStoriesResponseGeneration(requestGeneration) {
                    response.getResponse<StoriesResponse?>(gson, StoriesResponse::class.java)
                }
            var continuations = 0
            while (
                TimelessReadsState.currentAccountGeneration() == requestGeneration &&
                !response.isError &&
                parsed != null &&
                parsed.stories.isNullOrEmpty() &&
                TimelessReadsState.snapshotHasMore() &&
                continuations < MAX_TIMELESS_UNREAD_CONTINUATIONS
            ) {
                val nextCursor = TimelessReadsState.snapshotNextScanOffset()
                if (nextCursor <= 0 || nextCursor == currentCursor) break
                currentCursor = nextCursor
                continuations++
                response =
                    networkClient.get(
                        timelessUrl,
                        buildTimelessStoryParams(fs, pageNumber, order, filter, currentCursor),
                    )
                if (TimelessReadsState.currentAccountGeneration() != requestGeneration) {
                    return null
                }
                parsed =
                    TimelessReadsState.withStoriesResponseGeneration(requestGeneration) {
                        response.getResponse<StoriesResponse?>(gson, StoriesResponse::class.java)
                    }
            }
            if (TimelessReadsState.currentAccountGeneration() != requestGeneration) {
                return null
            }
            if (parsed?.stories != null) {
                val hashes = parsed.stories.mapNotNull { it?.storyHash }
                TimelessReadsState.recordLoadedHashes(pageNumber, hashes)
            }
            return parsed
        } else if (fs.isTrending) {
            uri = APIConstants.buildUrl(APIConstants.PATH_TRENDING_STORIES).toUri()
            values.put(APIConstants.PARAMETER_TRENDING_TYPE, fs.trendingType)
        } else if (fs.isAllNormal) {
            uri = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES).toUri()
            values.put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
        } else if (fs.isAllSocial) {
            uri = APIConstants.buildUrl(APIConstants.PATH_SHARED_RIVER_STORIES).toUri()
        } else if (fs.isAllRead) {
            uri = APIConstants.buildUrl(APIConstants.PATH_READ_STORIES).toUri()
        } else if (fs.isAllSaved) {
            uri = APIConstants.buildUrl(APIConstants.PATH_STARRED_STORIES).toUri()
        } else if (fs.isAllHighlights) {
            uri = APIConstants.buildUrl(APIConstants.PATH_STARRED_STORIES).toUri()
            values.put(APIConstants.PARAMETER_HIGHLIGHTS, APIConstants.VALUE_TRUE)
        } else if (fs.getSingleSavedTag() != null) {
            uri = APIConstants.buildUrl(APIConstants.PATH_STARRED_STORIES).toUri()
            values.put(APIConstants.PARAMETER_TAG, fs.getSingleSavedTag())
        } else if (fs.isGlobalShared) {
            uri = APIConstants.buildUrl(APIConstants.PATH_SHARED_RIVER_STORIES).toUri()
            values.put(APIConstants.PARAMETER_GLOBAL_FEED, Boolean.TRUE.toString())
        } else {
            throw IllegalStateException("Asked to get stories for FeedSet of unknown type.")
        }

        // request params common to most story sets
        values.put(APIConstants.PARAMETER_PAGE_NUMBER, pageNumber.toString())
        if (!(fs.isAllRead || fs.isAllSaved || fs.isAllHighlights || fs.isFilterSaved)) {
            values.put(APIConstants.PARAMETER_READ_FILTER, filter.parameterValue)
        }
        if (!fs.isAllRead) {
            values.put(APIConstants.PARAMETER_ORDER, order.parameterValue)
        }
        if (fs.searchQuery != null) {
            values.put(APIConstants.PARAMETER_QUERY, fs.searchQuery)
        }
        if (pageNumber == 1 && !fs.isFilterSaved && !fs.isAllRead && !fs.isAllSaved && !fs.isForWidget) {
            val folderPath = fs.folderName?.takeIf { fs.isFolder }?.let { FolderPath.parts(it) }
            val feedId = fs.singleFeed?.takeIf { fs.isSingleNormal }
            TeamStateStore.teamPlaceFor(feedId, folderPath)?.let { values.put("team_place", it) }
        }
        for ((name, value) in relevance) values.put(name, value)

        val response: APIResponse = networkClient.get(uri.toString(), values)
        return response.getResponse<StoriesResponse?>(gson, StoriesResponse::class.java)
    }

    override suspend fun getLatestStoriesForCatchUp(
        fs: FeedSet,
        filter: ReadFilter,
        infrequentCutoff: Int,
        limit: Int,
    ): StoriesResponse? {
        if (fs.searchQuery != null || fs.isFilterSaved || fs.isForWidget) return null
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_PAGE_NUMBER, "1")
                put(APIConstants.PARAMETER_ORDER, StoryOrder.NEWEST.parameterValue)
                put(APIConstants.PARAMETER_READ_FILTER, filter.parameterValue)
                put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
                put(APIConstants.PARAMETER_LIMIT, limit.toString())
            }
        val singleFeed = fs.getSingleFeed()
        val multipleFeeds = fs.multipleFeeds
        val response: APIResponse =
            when {
                singleFeed != null -> {
                    // StoryApiImpl.kt uses /reader/feed/<id> for single feeds so both free and premium accounts work.
                    val url =
                        APIConstants
                            .buildUrl(APIConstants.PATH_FEED_STORIES)
                            .toUri()
                            .buildUpon()
                            .appendPath(singleFeed)
                            .build()
                            .toString()
                    networkClient.get(url, values)
                }

                multipleFeeds != null -> {
                    if (multipleFeeds.isEmpty()) return null
                    for (feedId in multipleFeeds) values.put(APIConstants.PARAMETER_FEEDS, feedId)
                    // StoryApiImpl.kt sets dashboard=true so apps/reader/views.py uses the dashboard cache prefix
                    // instead of overwriting the open river's Redis pagination state.
                    values.put("dashboard", APIConstants.VALUE_TRUE)
                    val url = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES)
                    if (multipleFeeds.size > 100) networkClient.post(url, values) else networkClient.get(url, values)
                }

                fs.isAllNormal -> {
                    // StoryApiImpl.kt omits f so apps/reader/views.py resolves all active subscriptions server-side.
                    values.put("dashboard", APIConstants.VALUE_TRUE)
                    val url = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES)
                    networkClient.get(url, values)
                }

                else -> return null
            }
        return response.getResponse<StoriesResponse?>(gson, StoriesResponse::class.java)
    }

    override suspend fun getStoryText(
        feedId: String?,
        storyId: String,
        showHiddenText: kotlin.Boolean,
    ): StoryTextResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_FEEDID, feedId)
                put(APIConstants.PARAMETER_STORYID, storyId)
                if (showHiddenText) put(APIConstants.PARAMETER_SHOW_HIDDEN_TEXT, APIConstants.VALUE_TRUE)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_STORY_TEXT)
        val response: APIResponse = networkClient.get(urlString, values)
        return if (!response.isError) {
            response.getResponse(gson, StoryTextResponse::class.java)
        } else {
            null
        }
    }

    override suspend fun getStoryChanges(
        storyHash: String?,
        showChanges: kotlin.Boolean,
        showHiddenText: kotlin.Boolean,
    ): StoryChangesResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_STORY_HASH, storyHash)
                put(APIConstants.PARAMETER_SHOW_CHANGES, if (showChanges) APIConstants.VALUE_TRUE else APIConstants.VALUE_FALSE)
                put(APIConstants.PARAMETER_SHOW_HIDDEN_TEXT, if (showHiddenText) APIConstants.VALUE_TRUE else APIConstants.VALUE_FALSE)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_STORY_CHANGES)
        val response: APIResponse = networkClient.get(urlString, values)
        return response.getResponse(gson, StoryChangesResponse::class.java)
    }

    override suspend fun markStoryHashUnread(hash: String?): NewsBlurResponse? {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_STORY_HASH, hash)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_STORY_HASH_UNREAD)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun markStoryAsUnstarred(storyHash: String?): NewsBlurResponse? {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_STORY_HASH, storyHash)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_STORY_AS_UNSTARRED)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun getUnreadStoryHashes(
        feedIds: Collection<String>?,
        cancellable: kotlin.Boolean,
    ): UnreadStoryHashesResponse {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_INCLUDE_TIMESTAMPS, "1")
                // StoryApiImpl.kt repeats feed_id, which apps/reader/views.py unread_story_hashes reads as a list.
                feedIds?.forEach { put(APIConstants.PARAMETER_FEEDID, it) }
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_UNREAD_HASHES)
        val response: APIResponse = get(urlString, values, cancellable)
        return response.getResponse(gson, UnreadStoryHashesResponse::class.java)
    }

    private suspend fun get(
        urlString: String,
        values: ValueMultimap,
        cancellable: kotlin.Boolean,
    ): APIResponse = if (cancellable) networkClient.getCancellable(urlString, values) else networkClient.get(urlString, values)

    override suspend fun getStarredStoryHashes(): StarredStoryHashesResponse {
        val urlString = APIConstants.buildUrl(APIConstants.PATH_STARRED_STORY_HASHES)
        val response: APIResponse = networkClient.get(urlString)
        return response.getResponse(gson, StarredStoryHashesResponse::class.java)
    }

    override suspend fun getStoriesByHash(
        storyHashes: List<String>,
        cancellable: kotlin.Boolean,
        relevance: List<Pair<String, String>>,
    ): StoriesResponse? {
        val values =
            ValueMultimap().apply {
                for (hash in storyHashes) {
                    put(APIConstants.PARAMETER_H, hash)
                }
                put(APIConstants.PARAMETER_INCLUDE_HIDDEN, APIConstants.VALUE_TRUE)
                for ((name, value) in relevance) put(name, value)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_RIVER_STORIES)
        // StoryApiImpl.kt: new stories of a list in relevance order are a POST with every parameter in its body, since
        // the list's sites can be too many for an address; every other fetch by hash is asked as it always was.
        val response: APIResponse = if (relevance.isEmpty()) get(urlString, values, cancellable) else networkClient.post(urlString, values)
        return response.getResponse(gson, StoriesResponse::class.java)?.apply {
            // StoryApiImpl.kt hash lookups return placeholder top-level unread flags from the server.
            readStatusAuthoritative = false
        }
    }

    override suspend fun markStoryAsRead(
        storyHash: String,
        readTimesJson: String?,
    ): NewsBlurResponse? {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_STORY_HASH, storyHash)
                if (!readTimesJson.isNullOrBlank()) {
                    put(APIConstants.PARAMETER_READ_TIMES, readTimesJson)
                }
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_STORIES_READ)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun submitReadTimes(readTimesJson: String): NewsBlurResponse? {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_READ_TIMES, readTimesJson)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_STORIES_READ)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun markStoryAsStarred(
        storyHash: String,
        highlights: List<String>,
        userTags: List<String>,
    ): NewsBlurResponse? {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_STORY_HASH, storyHash)
                for (tag in userTags) {
                    put(APIConstants.PARAMETER_USER_TAGS, tag)
                }
                for (highlight in highlights) {
                    put(APIConstants.PARAMETER_HIGHLIGHTS, highlight)
                }
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_STORY_AS_STARRED)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun saveExternalStory(
        storyTitle: String,
        storyUrl: String,
    ): APIResponse {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_TITLE, storyTitle)
                put(APIConstants.PARAMETER_STORY_URL, storyUrl)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SAVE_EXTERNAL_STORY)
        return networkClient.post(urlString, values)
    }

    override suspend fun shareExternalStory(
        storyTitle: String,
        storyUrl: String,
        shareComments: String,
    ): APIResponse {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_TITLE, storyTitle)
                put(APIConstants.PARAMETER_STORY_URL, storyUrl)
                put(APIConstants.PARAMETER_SHARE_COMMENT, shareComments)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SHARE_EXTERNAL_STORY)
        return networkClient.post(urlString, values)
    }

    override suspend fun shareStory(
        storyId: String?,
        feedId: String?,
        comment: String?,
        sourceUserId: String?,
        quote: String?,
    ): StoriesResponse? {
        val values =
            ValueMultimap().apply {
                if (!comment.isNullOrEmpty()) {
                    put(APIConstants.PARAMETER_SHARE_COMMENT, comment)
                }
                if (quote != null) {
                    // StoryApiImpl.kt sends quote="" explicitly when cleared so mark_story_as_shared clears any prior quote.
                    put(APIConstants.PARAMETER_SHARE_QUOTE, quote)
                }
                if (!sourceUserId.isNullOrEmpty()) {
                    put(APIConstants.PARAMETER_SHARE_SOURCEID, sourceUserId)
                }

                put(APIConstants.PARAMETER_FEEDID, feedId.orEmpty())
                put(APIConstants.PARAMETER_STORYID, storyId.orEmpty())
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SHARE_STORY)
        val response: APIResponse = networkClient.post(urlString, values)
        // this call returns a new copy of the story with all fields updated and some metadata
        return response.getResponse(gson, StoriesResponse::class.java)
    }

    override suspend fun unshareStory(
        storyId: String?,
        feedId: String?,
    ): StoriesResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_FEEDID, feedId)
                put(APIConstants.PARAMETER_STORYID, storyId)
            }

        val urlString = APIConstants.buildUrl(APIConstants.PATH_UNSHARE_STORY)
        val response: APIResponse = networkClient.post(urlString, values)
        // this call returns a new copy of the story with all fields updated and some metadata
        return response.getResponse<StoriesResponse?>(gson, StoriesResponse::class.java)
    }

    override suspend fun favouriteComment(
        storyId: String?,
        commentUserId: String?,
        feedId: String?,
    ): NewsBlurResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_STORYID, storyId)
                put(APIConstants.PARAMETER_STORY_FEEDID, feedId)
                put(APIConstants.PARAMETER_COMMENT_USERID, commentUserId)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_LIKE_COMMENT)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse<NewsBlurResponse?>(gson, NewsBlurResponse::class.java)
    }

    override suspend fun unFavouriteComment(
        storyId: String?,
        commentUserId: String?,
        feedId: String?,
    ): NewsBlurResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_STORYID, storyId)
                put(APIConstants.PARAMETER_STORY_FEEDID, feedId)
                put(APIConstants.PARAMETER_COMMENT_USERID, commentUserId)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_UNLIKE_COMMENT)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun replyToComment(
        storyId: String?,
        storyFeedId: String?,
        commentUserId: String?,
        reply: String?,
    ): CommentResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_STORYID, storyId)
                put(APIConstants.PARAMETER_STORY_FEEDID, storyFeedId)
                put(APIConstants.PARAMETER_COMMENT_USERID, commentUserId)
                put(APIConstants.PARAMETER_REPLY_TEXT, reply)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_REPLY_TO)
        val response: APIResponse = networkClient.post(urlString, values)
        // this call returns a new copy of the comment with all fields updated
        return response.getResponse(gson, CommentResponse::class.java)
    }

    override suspend fun editReply(
        storyId: String?,
        storyFeedId: String?,
        commentUserId: String?,
        replyId: String?,
        reply: String?,
    ): CommentResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_STORYID, storyId)
                put(APIConstants.PARAMETER_STORY_FEEDID, storyFeedId)
                put(APIConstants.PARAMETER_COMMENT_USERID, commentUserId)
                put(APIConstants.PARAMETER_REPLY_ID, replyId)
                put(APIConstants.PARAMETER_REPLY_TEXT, reply)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_EDIT_REPLY)
        val response: APIResponse = networkClient.post(urlString, values)
        // this call returns a new copy of the comment with all fields updated
        return response.getResponse(gson, CommentResponse::class.java)
    }

    override suspend fun deleteReply(
        storyId: String?,
        storyFeedId: String?,
        commentUserId: String?,
        replyId: String?,
    ): CommentResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_STORYID, storyId)
                put(APIConstants.PARAMETER_STORY_FEEDID, storyFeedId)
                put(APIConstants.PARAMETER_COMMENT_USERID, commentUserId)
                put(APIConstants.PARAMETER_REPLY_ID, replyId)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_DELETE_REPLY)
        val response: APIResponse = networkClient.post(urlString, values)
        // this call returns a new copy of the comment with all fields updated
        return response.getResponse(gson, CommentResponse::class.java)
    }
}
