package com.newsblur.onboarding

import android.content.Context
import com.google.gson.JsonObject
import com.google.gson.JsonParseException
import com.google.gson.JsonParser
import com.newsblur.di.ApiOkHttpClient
import com.newsblur.discover.number
import com.newsblur.discover.string
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.LanguageSettings
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.HttpUrl
import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody
import okhttp3.Response
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import javax.inject.Inject

// OnboardingApi.kt captures the account and server before work is queued, so a later login cannot receive it.
data class SetupAccount(
    val server: String,
    val cookie: String?,
    val generation: String?,
)

data class SetupResponse(
    val json: JsonObject,
    val cookie: String?,
)

class OnboardingApi
    @Inject
    constructor(
        @ApiOkHttpClient client: OkHttpClient,
        private val prefs: PrefsRepo,
        @ApplicationContext private val context: Context,
    ) {
        private val client = client.newBuilder().retryOnConnectionFailure(false).build()

        fun account() =
            SetupAccount(
                prefs.getCustomServer()?.takeIf {
                    it.isNotBlank()
                } ?: "https://newsblur.com",
                prefs.getCookie(),
                prefs.getUniqueLoginKey(),
            )

        fun isCurrent(account: SetupAccount) = account == account()

        suspend fun request(
            path: String,
            values: Map<String, String> = emptyMap(),
            post: Boolean = false,
            account: SetupAccount = account(),
            body: RequestBody? = null,
            allowMissing: Boolean = false,
        ): SetupResponse? =
            withContext(Dispatchers.IO) {
                check(isCurrent(account)) { "Your account changed. Reopen setup to continue." }
                val url = (account.server.trimEnd('/') + path).toHttpUrl().newBuilder()
                if (!post) values.forEach { (key, value) -> url.addQueryParameter(key, value) }
                val request = builder(account, url.build())
                if (post) request.post(body ?: FormBody.Builder().apply { values.forEach { (k, v) -> add(k, v) } }.build())
                client.newCall(request.build()).execute().use { response ->
                    if (allowMissing &&
                        (
                            response.code == 404 ||
                                (
                                    !post &&
                                        response.isSuccessful &&
                                        response
                                            .header(
                                                "Content-Type",
                                            ).orEmpty()
                                            .contains("text/html")
                                )
                        )
                    ) {
                        return@withContext null
                    }
                    val json =
                        try {
                            JsonParser.parseString(response.body?.string()).asJsonObject
                        } catch (_: Exception) {
                            if (response.code == 404 && path == "/api/social/start") {
                                throw IOException(
                                    "Apple and Google sign-in are not available on this server yet. " +
                                        "Please sign in with your NewsBlur username and password.",
                                )
                            }
                            throw IOException("The server returned an unreadable response. Please try again.")
                        }
                    val continuation = json.string("link_required") == "true" || json.string("username_required") == "true"
                    if ((!response.isSuccessful || json.number("code") < 0) && !continuation) {
                        throw IOException(
                            json.string("message").ifBlank {
                                json.get("errors")?.toString()?.filter { it != '[' && it != ']' && it != '"' }
                                    ?: "The request failed. Please try again."
                            },
                        )
                    }
                    check(isCurrent(account)) { "Your account changed. Reopen setup to continue." }
                    SetupResponse(json, cookie(response))
                }
            }

        /**
         * Posts form fields from the app's own client, as /api/social/complete is posted, and answers with the JSON
         * whatever the HTTP status, so a refusal's reason and keys are read (single sign-on's /api/sso/start,
         * /api/sso/complete and /team/sso/closed_sites, SingleSignOn.kt), with the session cookie a success set; null
         * when no readable answer came.
         */
        suspend fun answer(
            path: String,
            values: Map<String, String>,
        ): SetupResponse? =
            withContext(Dispatchers.IO) {
                val account = account()
                val form = FormBody.Builder().apply { values.forEach { (k, v) -> add(k, v) } }.build()
                val request = builder(account, (account.server.trimEnd('/') + path).toHttpUrl()).post(form).build()
                try {
                    client.newCall(request).execute().use { response ->
                        val json = JsonParser.parseString(response.body?.string().orEmpty())
                        if (json.isJsonObject) SetupResponse(json.asJsonObject, cookie(response)) else null
                    }
                } catch (_: IOException) {
                    null
                } catch (_: JsonParseException) {
                    null
                }
            }

        // OnboardingApi.kt: every request names the app, asks for no cache, carries the app's language and the
        // account's own cookie, and nothing else.
        private fun builder(
            account: SetupAccount,
            url: HttpUrl,
        ): Request.Builder {
            val request =
                Request
                    .Builder()
                    .url(url)
                    .header("User-Agent", "NewsBlur Android")
                    .header("Cache-Control", "no-cache")
            LanguageSettings.addLanguageHeader(request, context)
            account.cookie?.let { request.header("Cookie", it) }
            return request
        }

        private fun cookie(response: Response): String? =
            response
                .headers("Set-Cookie")
                .map { it.substringBefore(';') }
                .joinToString("; ")
                .takeIf { it.isNotBlank() }

        suspend fun thumbnail(address: String): android.graphics.Bitmap? =
            withContext(Dispatchers.IO) {
                val url = address.takeIf { it.startsWith("https://") || it.startsWith("http://") } ?: return@withContext null
                // OnboardingApi.kt never sends account cookies to external artwork hosts.
                client.newCall(Request.Builder().url(url).build()).execute().use { response ->
                    if (!response.isSuccessful) return@withContext null
                    val body = response.body ?: return@withContext null
                    if (body.contentLength() > 2_000_000) return@withContext null
                    val output = java.io.ByteArrayOutputStream()
                    val input = body.byteStream()
                    val buffer = ByteArray(8192)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        if (output.size() + count > 2_000_000) return@withContext null
                        output.write(buffer, 0, count)
                    }
                    val data = output.toByteArray()
                    OnboardingCatalog.bitmap(android.util.Base64.encodeToString(data, android.util.Base64.NO_WRAP))
                }
            }

        suspend fun import(
            data: ByteArray,
            account: SetupAccount,
        ): JsonObject {
            val body =
                MultipartBody
                    .Builder()
                    .setType(MultipartBody.FORM)
                    .addFormDataPart("file", "subscriptions.opml", data.toRequestBody())
                    .build()
            return request("/import/opml_upload", post = true, body = body, account = account)!!.json
        }
    }
