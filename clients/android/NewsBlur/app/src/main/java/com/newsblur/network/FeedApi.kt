package com.newsblur.network

import com.newsblur.domain.Classifier
import com.newsblur.domain.FeedLogin
import com.newsblur.domain.FeedResult
import com.newsblur.network.domain.AddFeedResponse
import com.newsblur.network.domain.DiscoverFeedsResponse
import com.newsblur.network.domain.FeedFolderResponse
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.network.domain.StarredCountsResponse
import com.newsblur.network.domain.UnreadCountResponse
import com.newsblur.util.FeedSet

interface FeedApi {
    suspend fun markFeedsAsRead(
        fs: FeedSet,
        includeOlder: Long?,
        includeNewer: Long?,
    ): NewsBlurResponse?

    suspend fun getFeedUnreadCounts(apiIds: MutableSet<String>): UnreadCountResponse?

    /** Unread counts for every subscription, without the folder list (/reader/refresh_feeds). */
    suspend fun refreshFeedCounts(): UnreadCountResponse?

    suspend fun getStarredCounts(): StarredCountsResponse?

    suspend fun getFolderFeedMapping(doUpdateCounts: Boolean): FeedFolderResponse?

    suspend fun updateFeedIntel(
        feedId: String?,
        classifier: Classifier?,
    ): NewsBlurResponse?

    suspend fun addFeed(
        feedUrl: String?,
        folderName: String?,
        login: FeedLogin? = null,
        existingFeedId: String? = null,
    ): AddFeedResponse?

    suspend fun feedLoginMethod(feedId: String): FeedLogin.Method?

    suspend fun searchForFeed(searchTerm: String?): Array<FeedResult>?

    suspend fun getDiscoverFeeds(
        feedId: String,
        pageNumber: Int,
    ): DiscoverFeedsResponse?

    suspend fun getDiscoverFeeds(
        feedIds: Collection<String>,
        pageNumber: Int,
    ): DiscoverFeedsResponse?

    suspend fun deleteFeed(
        feedId: String?,
        folderName: String?,
    ): NewsBlurResponse?

    suspend fun deleteSearch(
        feedId: String?,
        query: String?,
    ): NewsBlurResponse?

    suspend fun saveSearch(
        feedId: String?,
        query: String?,
    ): NewsBlurResponse?

    suspend fun saveFeedChooser(feeds: Set<String>): NewsBlurResponse?

    suspend fun setFeedMute(feedId: String, mute: Boolean): NewsBlurResponse?

    /** notifyFrequency is sent only when it isn't null, so the server keeps the frequency it has otherwise. */
    suspend fun updateFeedNotifications(
        feedId: String?,
        notifyTypes: List<String>,
        notifyFilter: String?,
        notifyFrequency: String? = null,
    ): NewsBlurResponse?

    /** StoryPush.kt registers this install's Firebase Cloud Messaging token so the server can push stories to it. */
    suspend fun registerPushToken(token: String): NewsBlurResponse?

    suspend fun instaFetch(feedId: String?): NewsBlurResponse?

    suspend fun renameFeed(
        feedId: String?,
        newFeedName: String?,
    ): NewsBlurResponse?
}
