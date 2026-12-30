package com.newsblur.network

import com.newsblur.di.ApiOkHttpClient
import kotlinx.coroutines.suspendCancellableCoroutine
import okhttp3.Call
import okhttp3.Callback
import okhttp3.FormBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import java.io.IOException
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume

/**
 * NotificationApi.kt: what this install tells NewsBlur about itself for notifications (apps/notifications/views.py):
 * the device report, the forget on sign out, and a test push's acknowledgement. Each request is sent once and never
 * retried here, and nothing about it is shown to the reader. An older server answers 404 to all three, which is an
 * answer like any other. Native apps send neither Origin nor Referer, which the server requires of these requests.
 */
interface NotificationApi {
    /** POST /notifications/device. The HTTP status of the answer, or null when none came. */
    suspend fun reportDevice(report: DeviceReport): Int?

    /**
     * POST /notifications/device/forget, built now with the login the app holds now and sent when the returned
     * function is called, so it goes out as the account signing out even once the login is cleared (PrefsRepo.kt).
     */
    fun prepareForget(deviceId: String): suspend () -> Int?

    /** POST /notifications/test_ack on this app's own server, which needs no login. The HTTP status, or null. */
    suspend fun acknowledgeTest(
        testId: String,
        deviceId: String,
        ack: String,
        shown: Boolean,
    ): Int?
}

/** NotificationApi.kt: one device report, every field as the server takes it (push empty for no push now). */
data class DeviceReport(
    val deviceId: String,
    val permission: String,
    val push: String,
    val appOn: Boolean,
    val name: String,
    val appVersion: String,
) {
    val platform: String get() = PLATFORM

    fun fields(): List<Pair<String, String>> =
        listOf(
            "device_id" to deviceId,
            "platform" to platform,
            "permission" to permission,
            "push" to push,
            "app_on" to appOn.toString(),
            "name" to name,
            "app_version" to appVersion,
        )

    companion object {
        const val PLATFORM = "android"
    }
}

class NotificationApiImpl(
    private val networkClient: NetworkClient,
    @param:ApiOkHttpClient private val client: OkHttpClient,
) : NotificationApi {
    // NotificationApi.kt: sent once; a lost answer is tried again only at the next report, never here.
    private val onceClient: OkHttpClient by lazy {
        client
            .newBuilder()
            .retryOnConnectionFailure(false)
            .callTimeout(CALL_TIMEOUT_SECONDS, TimeUnit.SECONDS)
            .build()
    }

    override suspend fun reportDevice(report: DeviceReport): Int? = execute(request(PATH_DEVICE, report.fields(), signedIn = true))

    override fun prepareForget(deviceId: String): suspend () -> Int? {
        val request = request(PATH_DEVICE_FORGET, listOf("device_id" to deviceId), signedIn = true)
        return { execute(request) }
    }

    override suspend fun acknowledgeTest(
        testId: String,
        deviceId: String,
        ack: String,
        shown: Boolean,
    ): Int? {
        val fields = listOf("test_id" to testId, "device_id" to deviceId, "ack" to ack, "shown" to shown.toString())
        return execute(request(PATH_TEST_ACK, fields, signedIn = false))
    }

    // NotificationApi.kt: the address and the login are read when the request is built, not when it is sent.
    private fun request(
        path: String,
        fields: List<Pair<String, String>>,
        signedIn: Boolean,
    ): Request {
        val body = FormBody.Builder().apply { fields.forEach { (key, value) -> add(key, value) } }.build()
        val builder = Request.Builder().url(APIConstants.buildUrl(path)).post(body)
        if (signedIn) networkClient.addCookieHeader(builder)
        return builder.build()
    }

    // NotificationApi.kt: the call runs on OkHttp's own threads, and a coroutine that gives up on it (NotificationDevice.kt's
    // deadlines) cancels it.
    private suspend fun execute(request: Request): Int? =
        suspendCancellableCoroutine { continuation ->
            val call = onceClient.newCall(request)
            continuation.invokeOnCancellation { call.cancel() }
            call.enqueue(
                object : Callback {
                    override fun onFailure(
                        call: Call,
                        e: IOException,
                    ) {
                        if (continuation.isActive) continuation.resume(null)
                    }

                    override fun onResponse(
                        call: Call,
                        response: Response,
                    ) {
                        response.use { if (continuation.isActive) continuation.resume(it.code) }
                    }
                },
            )
        }

    companion object {
        const val PATH_DEVICE = "/notifications/device"
        const val PATH_DEVICE_FORGET = "/notifications/device/forget"
        const val PATH_TEST_ACK = "/notifications/test_ack"
        private const val CALL_TIMEOUT_SECONDS = 15L
    }
}
