package com.newsblur.network

import android.content.ContentValues
import android.text.TextUtils
import com.google.gson.Gson
import com.newsblur.domain.Classifier
import com.newsblur.domain.ClassifierScope
import com.newsblur.domain.FeedLogin
import com.newsblur.domain.FeedResult
import com.newsblur.domain.ScopeMoveRequests
import com.newsblur.domain.ScopedClassifierRequest
import com.newsblur.domain.ValueMultimap
import com.newsblur.network.domain.AddFeedResponse
import com.newsblur.network.domain.DiscoverFeedsResponse
import com.newsblur.network.domain.FeedFolderResponse
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.network.domain.StarredCountsResponse
import com.newsblur.network.domain.UnreadCountResponse
import com.newsblur.util.AppConstants
import com.newsblur.util.FeedSet
import okhttp3.FormBody

class FeedApiImpl(
    private val gson: Gson,
    private val networkClient: NetworkClient,
) : FeedApi {
    override suspend fun markFeedsAsRead(
        fs: FeedSet,
        includeOlder: Long?,
        includeNewer: Long?,
    ): NewsBlurResponse? {
        val values = ValueMultimap()

        if (fs.getSingleFeed() != null) {
            values.put(APIConstants.PARAMETER_FEEDID, fs.getSingleFeed())
        } else if (fs.multipleFeeds != null) {
            for (feedId in fs.multipleFeeds) {
                // the API isn't supposed to care if the zero-id pseudo feed gets mentioned, but it seems to
                // error out for some users
                if (feedId != "0") {
                    values.put(APIConstants.PARAMETER_FEEDID, feedId)
                }
            }
        } else if (fs.singleSocialFeed != null) {
            values.put(APIConstants.PARAMETER_FEEDID, APIConstants.VALUE_PREFIX_SOCIAL + fs.singleSocialFeed.key)
        } else if (fs.multipleSocialFeeds != null) {
            for (entry in fs.multipleSocialFeeds.entries) {
                values.put(APIConstants.PARAMETER_FEEDID, APIConstants.VALUE_PREFIX_SOCIAL + entry.key)
            }
        } else if (fs.isAllNormal) {
            // all stories uses a special API call
            return markAllAsRead()
        } else if (fs.isAllSocial) {
            values.put(APIConstants.PARAMETER_FEEDID, APIConstants.VALUE_ALLSOCIAL)
        } else {
            throw IllegalStateException("Asked to get stories for FeedSet of unknown type.")
        }

        if (includeOlder != null) {
            // the app uses  milliseconds but the API wants seconds
            val cut = includeOlder
            values.put(APIConstants.PARAMETER_CUTOFF_TIME, (cut / 1000L).toString())
            values.put(APIConstants.PARAMETER_DIRECTION, APIConstants.VALUE_OLDER)
        }
        if (includeNewer != null) {
            // the app uses  milliseconds but the API wants seconds
            val cut = includeNewer
            values.put(APIConstants.PARAMETER_CUTOFF_TIME, (cut / 1000L).toString())
            values.put(APIConstants.PARAMETER_DIRECTION, APIConstants.VALUE_NEWER)
        }

        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_FEED_AS_READ)
        val response: APIResponse =
            networkClient.postWithoutRetry(
                urlString,
                values,
                BULK_MARK_READ_TIMEOUT_SECONDS,
            )
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun getFeedUnreadCounts(apiIds: MutableSet<String>): UnreadCountResponse? {
        val values =
            ValueMultimap().apply {
                for (id in apiIds) {
                    put(APIConstants.PARAMETER_FEEDID, id)
                }
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_FEED_UNREAD_COUNT)
        val response: APIResponse = networkClient.get(urlString, values)
        return response.getResponse(gson, UnreadCountResponse::class.java)
    }

    override suspend fun refreshFeedCounts(): UnreadCountResponse? {
        val urlString = APIConstants.buildUrl(APIConstants.PATH_REFRESH_FEEDS)
        val response: APIResponse = networkClient.get(urlString)
        return response.getResponse(gson, UnreadCountResponse::class.java)
    }

    override suspend fun getStarredCounts(): StarredCountsResponse? {
        val urlString = APIConstants.buildUrl(APIConstants.PATH_STARRED_COUNTS)
        val response: APIResponse = networkClient.get(urlString)
        return response.getResponse(gson, StarredCountsResponse::class.java)
    }

    /**
     * Fetch the list of feeds/folders/socials from the backend.
     *
     * @param doUpdateCounts forces a refresh of unread counts.  This has a high latency
     * cost and should not be set if the call is being used to display the UI for
     * the first time, in which case it is more appropriate to make a separate,
     * additional call to refreshFeedCounts().
     */
    override suspend fun getFolderFeedMapping(doUpdateCounts: Boolean): FeedFolderResponse? {
        val params =
            ContentValues().apply {
                put(APIConstants.PARAMETER_UPDATE_COUNTS, (if (doUpdateCounts) APIConstants.VALUE_TRUE else APIConstants.VALUE_FALSE))
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_FEEDS)
        val response: APIResponse = networkClient.get(urlString, params)

        if (response.isError) {
            // we can't use the magic polymorphism of NewsBlurResponse because this result uses
            // a custom parser below. let the caller know the action failed.
            return null
        }

        // note: this response is complex enough, we have to do a custom parse in the FFR
        val result = FeedFolderResponse(response.responseBody, gson)
        // bind a little extra instrumentation to this response, since it powers the feedback link
        result.connTime = response.connectTime
        result.readTime = response.readTime
        return result
    }

    override suspend fun updateFeedIntel(
        feedId: String?,
        classifier: Classifier?,
    ): NewsBlurResponse? {
        val values = classifier?.getAPITuples() ?: return null
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        val urlString = APIConstants.buildUrl(APIConstants.PATH_CLASSIFIER_SAVE)
        val response: APIResponse = networkClient.post(urlString, values)
        val result = response.getResponse(gson, NewsBlurResponse::class.java)
        // A failed feed save sends nothing else, so no scoped change goes out on its own.
        if (isFailure(result)) return result

        // apps/analyzer/views.py save_classifier takes one scope per request, so folder and global
        // classifier changes follow the feed-scoped save as their own requests. Every one is tried
        // even when another fails. Each save sets a classifier to a fixed state, so when
        // SyncService.kt retries the whole action after a network error, the saves that already
        // landed repeat without changing anything.
        val failures = mutableListOf<NewsBlurResponse?>()
        val savedScopes = mutableSetOf(ClassifierScope.FEED_SCOPE)
        for (scoped in classifier.getScopedRequests()) {
            val scopedResult = postScoped(urlString, feedId, scoped)
            if (isFailure(scopedResult)) failures.add(scopedResult) else savedScopes.add(scoped.scope)
        }
        for (move in classifier.getScopeMoves()) {
            failures.addAll(moveBetweenFolderAndGlobal(urlString, feedId, move))
        }
        for (removal in classifier.getMoveRemovalRequests(savedScopes)) {
            val removalResult = postScoped(urlString, feedId, removal)
            if (isFailure(removalResult)) failures.add(removalResult)
        }
        if (failures.isEmpty()) return result
        // A network error outranks a server message, since SyncService.kt keeps the action queued
        // for a retry only for the former.
        return failures.firstOrNull { it?.isProtocolError == true } ?: failures.first()
    }

    /**
     * Moves one classifier between folder and global scopes, which apps/analyzer/views.py both
     * saves at feed_id 0, where a tag or author can exist only once. The old copy goes first, then
     * the new one saves. A move that doesn't finish puts the original back at its old scope with
     * its old score, unless the server refused the removal and nothing changed. Returns the
     * failures, for updateFeedIntel to report.
     */
    private suspend fun moveBetweenFolderAndGlobal(
        urlString: String,
        feedId: String?,
        move: ScopeMoveRequests,
    ): List<NewsBlurResponse?> {
        val removal = postScoped(urlString, feedId, move.removal)
        val failure: NewsBlurResponse?
        if (isFailure(removal)) {
            // A server message means the removal was refused and the old copy is untouched, while
            // a network error can hide a removal that landed.
            if (removal?.isProtocolError != true) return listOf(removal)
            failure = removal
        } else {
            val save = postScoped(urlString, feedId, move.save)
            if (!isFailure(save)) return emptyList()
            failure = save
        }
        // When a network error hid a save that landed, this restore is refused as a scope conflict
        // or, for a title, text or URL, adds a second copy. Either way that network error keeps the
        // action queued, and SyncService.kt's retry removes the old copy again before the new
        // one's save repeats without changing anything, which leaves one copy.
        val restore = postScoped(urlString, feedId, move.restore)
        return if (isFailure(restore)) listOf(failure, restore) else listOf(failure)
    }

    private fun isFailure(response: NewsBlurResponse?): Boolean = response == null || response.isError

    private suspend fun postScoped(
        urlString: String,
        feedId: String?,
        scoped: ScopedClassifierRequest,
    ): NewsBlurResponse? {
        scoped.values.put(APIConstants.PARAMETER_FEEDID, feedId)
        scoped.values.put(APIConstants.PARAMETER_SCOPE, scoped.scope.scope)
        scoped.values.put(APIConstants.PARAMETER_FOLDER_NAME, scoped.scope.folderName)
        return networkClient.post(urlString, scoped.values).getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun addFeed(
        feedUrl: String?,
        folderName: String?,
        login: FeedLogin?,
        existingFeedId: String?,
    ): AddFeedResponse? {
        val address = feedUrl.orEmpty()
        if (FeedLogin.hasUserInfo(address)) return null
        if (existingFeedId == null && FolderPath.unavailable(folderName)) {
            return AddFeedResponse().apply {
                message = FolderPath.AMBIGUOUS_FOLDER
                code = -1
            }
        }
        val form = FormBody.Builder().add(APIConstants.PARAMETER_URL, address)
        if (existingFeedId != null) {
            if (login == null) return null
            form.add("feed_auth_feed_id", existingFeedId)
        } else {
            if (!folderName.isNullOrEmpty() && folderName != AppConstants.ROOT_FOLDER) {
                form.add(APIConstants.PARAMETER_FOLDER, FolderPath.leaf(folderName))
            }
            if (FolderPath.supported) form.add("folder_path", FolderPath.json(folderName))
        }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_ADD_FEED)
        val response = if (login == null) {
            networkClient.post(urlString, form.build())
        } else {
            // apps/reader/feed_auth.py recovers an existing private feed's original URL on the server.
            val updatingPrivate = existingFeedId != null && address.isEmpty()
            if (!login.complete || (!updatingPrivate && !FeedLogin.supports(address))) return null
            form.add("feed_auth_type", login.method.wireValue)
            form.add("feed_auth_secret", login.secret)
            when (login.method) {
                FeedLogin.Method.Basic -> form.add("feed_auth_username", login.name)
                FeedLogin.Method.Header -> form.add("feed_auth_header", login.name)
                else -> Unit
            }
            networkClient.postSensitive(urlString, form.build())
        }
        return response.getResponse(gson, AddFeedResponse::class.java)
    }

    override suspend fun feedLoginMethod(feedId: String): FeedLogin.Method? {
        val endpoint = APIConstants.buildUrl(APIConstants.PATH_FEED_SETTINGS + feedId)
        if (!endpoint.startsWith("https://", ignoreCase = true)) return null
        val response = networkClient.getCancellable(endpoint, ValueMultimap())
        if (response.isError) return null
        val settings = gson.fromJson(response.responseBody, com.google.gson.JsonObject::class.java)
        val method = settings?.get("feed_auth_type")?.asString
        return FeedLogin.Method.entries.find { it.wireValue == method }
    }

    override suspend fun searchForFeed(searchTerm: String?): Array<FeedResult>? {
        val values = ValueMultimap()
        values.put(APIConstants.PARAMETER_FEED_SEARCH_TERM, searchTerm)
        values.put("format", "full")
        values.put("limit", "10")
        val urlString = APIConstants.buildUrl(APIConstants.PATH_FEED_AUTOCOMPLETE)
        val response: APIResponse = networkClient.get(urlString, values)

        return if (!response.isError) {
            gson.fromJson(response.responseBody, Array<FeedResult>::class.java)
        } else {
            null
        }
    }

    override suspend fun getDiscoverFeeds(
        feedId: String,
        pageNumber: Int,
    ): DiscoverFeedsResponse? {
        val values =
            ContentValues().apply {
                put(APIConstants.PARAMETER_PAGE_NUMBER, pageNumber)
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_DISCOVER_SIMILAR + feedId + "/")
        val response: APIResponse = networkClient.get(urlString, values)
        return response.getResponse(gson, DiscoverFeedsResponse::class.java)
    }

    override suspend fun getDiscoverFeeds(
        feedIds: Collection<String>,
        pageNumber: Int,
    ): DiscoverFeedsResponse? {
        val values =
            ValueMultimap().apply {
                for (feedId in feedIds) {
                    put(APIConstants.PARAMETER_FEED_IDS, feedId)
                }
                put(APIConstants.PARAMETER_PAGE_NUMBER, pageNumber.toString())
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_DISCOVER_SIMILAR_FEEDS)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, DiscoverFeedsResponse::class.java)
    }

    override suspend fun deleteFeed(
        feedId: String?,
        folderName: String?,
    ): NewsBlurResponse? {
        val values = ContentValues()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        if ((!TextUtils.isEmpty(folderName)) && (folderName != AppConstants.ROOT_FOLDER)) {
            values.put(APIConstants.PARAMETER_IN_FOLDER, FolderPath.leaf(folderName))
        }
        if (FolderPath.unavailable(folderName)) {
            return NewsBlurResponse().apply {
                message = FolderPath.AMBIGUOUS_FOLDER
                code = -1
            }
        }
        if (FolderPath.supported && folderName != null) values.put("folder_path", FolderPath.json(folderName))
        val urlString = APIConstants.buildUrl(APIConstants.PATH_DELETE_FEED)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun deleteSearch(
        feedId: String?,
        query: String?,
    ): NewsBlurResponse? {
        val values = ContentValues()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        values.put(APIConstants.PARAMETER_QUERY, query)
        val urlString = APIConstants.buildUrl(APIConstants.PATH_DELETE_SEARCH)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun saveSearch(
        feedId: String?,
        query: String?,
    ): NewsBlurResponse? {
        val values = ContentValues()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        values.put(APIConstants.PARAMETER_QUERY, query)
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SAVE_SEARCH)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun saveFeedChooser(feeds: Set<String>): NewsBlurResponse? {
        val values = ValueMultimap()
        for (feed in feeds) {
            values.put(APIConstants.PARAMETER_APPROVED_FEEDS, feed)
        }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SAVE_FEED_CHOOSER)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun setFeedMute(
        feedId: String,
        mute: Boolean,
    ): NewsBlurResponse? {
        val values = ContentValues()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        values.put(APIConstants.PARAMETER_MUTE, if (mute) "true" else "false")
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SET_FEED_MUTE)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun updateFeedNotifications(
        feedId: String?,
        notifyTypes: List<String>,
        notifyFilter: String?,
        notifyFrequency: String?,
    ): NewsBlurResponse? {
        val values = ValueMultimap()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        for (type in notifyTypes) {
            values.put(APIConstants.PARAMETER_NOTIFICATION_TYPES, type)
        }
        if (notifyFilter != null) values.put(APIConstants.PARAMETER_NOTIFICATION_FILTER, notifyFilter)
        // FeedApiImpl.kt: sent only when the reader chose it; without it the server keeps the frequency it has.
        if (notifyFrequency != null) values.put(APIConstants.PARAMETER_NOTIFICATION_FREQUENCY, notifyFrequency)
        // FeedApiImpl.kt: what is sent is the person's own setting, on any site of any account (team/TeamNotifyYours.kt
        // shows a team site's own setting apart from what its rules send).
        values.put(APIConstants.PARAMETER_OWN, "1")
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SET_NOTIFICATIONS)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun registerPushToken(token: String): NewsBlurResponse? {
        val values = ValueMultimap()
        values.put(APIConstants.PARAMETER_TOKEN, token)
        val urlString = APIConstants.buildUrl(APIConstants.PATH_SET_ANDROID_TOKEN)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun instaFetch(feedId: String?): NewsBlurResponse? {
        val values = ValueMultimap()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        // this param appears fixed and mandatory for the call to succeed
        values.put(APIConstants.PARAMETER_RESET_FETCH, APIConstants.VALUE_FALSE)
        val urlString = APIConstants.buildUrl(APIConstants.PATH_INSTA_FETCH)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    override suspend fun renameFeed(
        feedId: String?,
        newFeedName: String?,
    ): NewsBlurResponse? {
        val values = ValueMultimap()
        values.put(APIConstants.PARAMETER_FEEDID, feedId)
        values.put(APIConstants.PARAMETER_FEEDTITLE, newFeedName)
        val urlString = APIConstants.buildUrl(APIConstants.PATH_RENAME_FEED)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    private suspend fun markAllAsRead(): NewsBlurResponse? {
        val values =
            ValueMultimap().apply {
                put(APIConstants.PARAMETER_DAYS, "0")
            }
        val urlString = APIConstants.buildUrl(APIConstants.PATH_MARK_ALL_AS_READ)
        val response: APIResponse = networkClient.post(urlString, values)
        return response.getResponse(gson, NewsBlurResponse::class.java)
    }

    private companion object {
        const val BULK_MARK_READ_TIMEOUT_SECONDS = 120L
    }
}
