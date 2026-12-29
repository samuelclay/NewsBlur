package com.newsblur.network

import android.content.ContentValues
import com.newsblur.domain.ValueMultimap
import okhttp3.FormBody
import okhttp3.Request
import okhttp3.RequestBody

interface NetworkClient {
    suspend fun get(urlString: String): APIResponse

    suspend fun get(
        urlString: String,
        values: ContentValues,
    ): APIResponse

    suspend fun get(
        urlString: String,
        valueMap: ValueMultimap,
    ): APIResponse

    suspend fun getCancellable(urlString: String, valueMap: ValueMultimap): APIResponse

    suspend fun postSensitive(urlString: String, formBody: FormBody): APIResponse

    suspend fun post(
        urlString: String,
        formBody: RequestBody,
    ): APIResponse

    suspend fun post(
        urlString: String,
        values: ContentValues,
    ): APIResponse

    suspend fun post(
        urlString: String,
        valueMap: ValueMultimap,
    ): APIResponse

    suspend fun postWithoutRetry(
        urlString: String,
        valueMap: ValueMultimap,
        readTimeoutSeconds: Long,
    ): APIResponse

    fun updateCustomUserAgent(customUserAgent: String)

    fun addCookieHeader(requestBuilder: Request.Builder)

    fun builderGetParametersString(values: ContentValues): String
}
