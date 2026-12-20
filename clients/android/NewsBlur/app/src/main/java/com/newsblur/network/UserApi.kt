package com.newsblur.network

import com.newsblur.network.domain.ActivitiesResponse
import com.newsblur.network.domain.InteractionsResponse
import com.newsblur.network.domain.NewsBlurResponse
import com.newsblur.network.domain.ProfileResponse
import okhttp3.RequestBody

interface UserApi {
    suspend fun updateUserProfile(): ProfileResponse?

    suspend fun getUser(userId: String?): ProfileResponse?

    suspend fun followUser(userId: String?): Boolean

    suspend fun unfollowUser(userId: String?): Boolean

    suspend fun getActivities(
        userId: String,
        pageNumber: Int,
    ): ActivitiesResponse?

    suspend fun getInteractions(
        userId: String,
        pageNumber: Int,
    ): InteractionsResponse?

    suspend fun saveReceipt(
        orderId: String?,
        productId: String?,
    ): NewsBlurResponse?

    suspend fun setBooleanPreference(
        key: String,
        value: Boolean,
    ): Boolean

    suspend fun setPreference(
        key: String,
        value: String,
    ): Boolean

    /** UserApi.kt saves several server preferences in one /profile/set_preference request. */
    suspend fun setPreferences(values: Map<String, String>): Boolean

    /** UserApi.kt persists per-feed/folder layout and style overrides via /profile/set_view_setting. */
    suspend fun setViewSetting(
        feedId: String,
        values: Map<String, String>,
    ): Boolean

    /** UserApi.kt clears a per-feed/folder (or all) view/style override via /profile/clear_view_setting. */
    suspend fun clearViewSetting(
        viewSettingType: String,
        feedId: String? = null,
    ): Boolean

    suspend fun importOpml(requestBody: RequestBody): NewsBlurResponse?
}
