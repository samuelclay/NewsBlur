package com.newsblur.network

import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import okhttp3.FormBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.io.IOException

// Test_NotificationApi.kt: what this install sends about notifications (NotificationApi.kt): the acknowledgement of a
// test push, the forget on sign out, and the device report, each once, with the fields the server reads.
class Test_NotificationApi {
    private val requests = mutableListOf<Request>()
    private var answer: Int? = 200
    private var cookie: String? = "newsblur_sessionid=maya"
    private val networkClient =
        mockk<NetworkClient> {
            every { addCookieHeader(any()) } answers {
                cookie?.let { firstArg<Request.Builder>().header("Cookie", it) }
                Unit
            }
        }
    private val client =
        OkHttpClient
            .Builder()
            .addInterceptor { chain ->
                requests += chain.request()
                val code = answer ?: throw IOException("no answer")
                Response
                    .Builder()
                    .request(chain.request())
                    .protocol(Protocol.HTTP_1_1)
                    .code(code)
                    .message("answer")
                    .body("{}".toResponseBody("application/json".toMediaType()))
                    .build()
            }.build()
    private val api = NotificationApiImpl(networkClient, client)

    private fun Request.fields(): Map<String, String> {
        val form = body as FormBody
        return (0 until form.size).associate { form.name(it) to form.value(it) }
    }

    @Test fun test_a_test_push_is_acknowledged_once_to_this_apps_own_server_with_the_fields_it_carried() =
        runTest {
            answer = 500
            assertEquals(500, api.acknowledgeTest("t-91", "device-1", "a1+b/c=", shown = true))
            assertEquals(1, requests.size)
            val sent = requests.single()
            assertEquals(APIConstants.buildUrl("/notifications/test_ack"), sent.url.toString())
            assertEquals(mapOf("test_id" to "t-91", "device_id" to "device-1", "ack" to "a1+b/c=", "shown" to "true"), sent.fields())
            // Test_NotificationApi.kt: the acknowledgement needs no login.
            assertNull(sent.header("Cookie"))
            answer = 200
            api.acknowledgeTest("t-92", "device-1", "x", shown = false)
            assertEquals("false", requests.last().fields()["shown"])
        }

    @Test fun test_the_forget_goes_with_the_login_the_app_had_when_it_was_built() =
        runTest {
            val forget = api.prepareForget("device-1")
            // Test_NotificationApi.kt: the sign out clears the login before the forget goes out (PrefsRepo.kt).
            cookie = null
            assertEquals(200, forget())
            val sent = requests.single()
            assertEquals(APIConstants.buildUrl("/notifications/device/forget"), sent.url.toString())
            assertEquals("newsblur_sessionid=maya", sent.header("Cookie"))
            assertEquals(mapOf("device_id" to "device-1"), sent.fields())
        }

    @Test fun test_a_device_report_tells_an_older_servers_404_from_no_answer() =
        runTest {
            val report = DeviceReport("device-1", "not_asked", "", appOn = false, name = "Google Pixel 8", appVersion = "14.3 (300)")
            answer = 404
            assertEquals(404, api.reportDevice(report))
            answer = null
            assertNull(api.reportDevice(report))
            assertEquals(2, requests.size)
            assertEquals(
                mapOf(
                    "device_id" to "device-1",
                    "platform" to "android",
                    "permission" to "not_asked",
                    "push" to "",
                    "app_on" to "false",
                    "name" to "Google Pixel 8",
                    "app_version" to "14.3 (300)",
                ),
                requests.first().fields(),
            )
        }
}
