package com.newsblur.push

import android.content.Context
import androidx.core.app.NotificationManagerCompat
import com.newsblur.network.DeviceReport
import com.newsblur.network.NotificationApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.DeviceNotifications
import com.newsblur.util.NotificationUtils
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkStatic
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

// Test_NotificationDevice.kt: this install's device report (NotificationDevice.kt, POST /notifications/device) and its
// forget on sign out. The server and Android are stood in for; nothing is sent.
//
// The ways it can fail, listed before its code: a permission state reported in the wrong word, or in one the server
// refuses; app_on not following the app's own switch as DeviceNotifications.kt reads it; a device id that changes, or
// goes with a sign out; a report on every return to the foreground with nothing changed; a change of token,
// permission, switch or account not reported; a report with an empty push while the token can't be read, which drops
// the token the server holds; a report with no one signed in; an older server's 404 asked again on every return, or
// a report that got no answer never sent again; a forget built after the login is gone, or never sent, or sent before
// a report already on its way, which would recreate the device for the account signing out.
@OptIn(ExperimentalCoroutinesApi::class)
class Test_NotificationDevice {
    private val context = mockk<Context>(relaxed = true)
    private val prefsRepo = mockk<PrefsRepo>(relaxed = true)
    private val api = mockk<NotificationApi>()

    // Test_NotificationDevice.kt: the account's own preferences, which a sign out clears (PrefsRepo.kt logout), and the
    // install's, which it leaves.
    private val accountPrefs = mutableMapOf<String, Any>()
    private val install =
        object : NotificationDevice.InstallStore {
            override var deviceId: String? = null
            override var permissionAsked: Boolean = false
        }
    private var userId: String? = "13"
    private var token: String? = "fcm:token-1"
    private var facts = NotificationDevice.Facts("allowed", true, "Google Pixel 8", "14.3 (300)")
    private var now = 1_000L
    private var status: Int? = 200
    private val sent = mutableListOf<DeviceReport>()
    private val hour = 60 * 60 * 1000L

    private fun device(): NotificationDevice =
        NotificationDevice(context, prefsRepo, api).also {
            it.clock = { now }
            it.install = install
            it.readFacts = { facts }
            it.readToken = { token }
            it.inBackground = { work -> runBlocking { work() } }
        }

    @Before fun setUp() {
        every { prefsRepo.getUserId() } answers { userId }
        every { prefsRepo.getString(any(), any()) } answers { accountPrefs[firstArg()] as String? ?: secondArg() }
        every { prefsRepo.putString(any(), any()) } answers { accountPrefs[firstArg()] = secondArg<String>() }
        every { prefsRepo.getLong(any(), any()) } answers { accountPrefs[firstArg()] as Long? ?: secondArg() }
        every { prefsRepo.putLong(any(), any()) } answers { accountPrefs[firstArg()] = secondArg<Long>() }
        coEvery { api.reportDevice(any()) } answers {
            sent += firstArg<DeviceReport>()
            status
        }
    }

    @Test fun test_each_permission_state_is_reported_in_the_word_the_server_takes() {
        fun word(
            sdk: Int,
            granted: Boolean,
            asked: Boolean,
            appEnabled: Boolean = true,
            channelBlocked: Boolean = false,
        ) = NotificationDevice.permissionWord(sdk, granted, asked, appEnabled, channelBlocked)

        // Test_NotificationDevice.kt: Android 13 and later, where the app asks for POST_NOTIFICATIONS.
        assertEquals("allowed", word(33, granted = true, asked = true))
        assertEquals("not_asked", word(33, granted = false, asked = false))
        assertEquals("denied", word(33, granted = false, asked = true))
        assertEquals("denied", word(34, granted = true, asked = true, appEnabled = false))
        assertEquals("denied", word(34, granted = true, asked = true, channelBlocked = true))
        // Test_NotificationDevice.kt: before Android 13 there is nothing to ask; Android's own settings decide.
        assertEquals("allowed", word(32, granted = true, asked = false))
        assertEquals("denied", word(32, granted = true, asked = false, appEnabled = false))
        assertEquals("denied", word(26, granted = true, asked = false, channelBlocked = true))
    }

    @Test fun test_a_report_carries_the_apps_own_switch_as_DeviceNotifications_reads_it_and_one_device_id_for_the_install() =
        runTest {
            mockkStatic(DeviceNotifications::class, NotificationUtils::class, NotificationManagerCompat::class)
            try {
                val manager = mockk<NotificationManagerCompat>()
                every { NotificationManagerCompat.from(any()) } returns manager
                every { manager.areNotificationsEnabled() } returns true
                every { NotificationUtils.hasPermissions(any()) } returns true
                every { NotificationUtils.isStoryChannelBlocked(any()) } returns false
                // Test_NotificationDevice.kt: the switch is on in the settings, but Android took the permission away, so
                // DeviceNotifications.kt reads notifications as off on this device.
                every { prefsRepo.isEnableNotifications() } returns true
                every { DeviceNotifications.isOn(any(), any()) } returns false
                val reading = NotificationDevice(context, prefsRepo, api).also { it.install = install }
                reading.readToken = { token }

                assertTrue(reading.reportNow())
                every { DeviceNotifications.isOn(any(), any()) } returns true
                assertTrue(reading.reportNow())

                assertEquals(listOf(false, true), sent.map { it.appOn })
                assertEquals("android", sent.first().platform)
                // Test_NotificationDevice.kt: one device id for the install, kept through a sign out, which clears only
                // the account's preferences.
                accountPrefs.clear()
                val again = NotificationDevice(context, prefsRepo, api).also { it.install = install }
                assertEquals(sent.first().deviceId, again.deviceId())
                assertEquals(1, sent.map { it.deviceId }.toSet().size)
            } finally {
                unmockkStatic(DeviceNotifications::class, NotificationUtils::class, NotificationManagerCompat::class)
            }
        }

    @Test fun test_a_report_is_not_sent_again_within_a_day_when_nothing_it_says_changed() =
        runTest {
            val device = device()
            assertTrue(device.reportNow())
            // Test_NotificationDevice.kt: every return to the foreground asks; nothing changed, so nothing goes.
            assertFalse(device.reportNow())
            now += 23 * hour
            assertFalse(device.reportNow())
            assertEquals(1, sent.size)
            // Test_NotificationDevice.kt: a new token, a new permission, another account, and a day passing each send it.
            token = "fcm:token-2"
            assertTrue(device.reportNow())
            facts = facts.copy(permission = "denied")
            assertTrue(device.reportNow())
            userId = "14"
            assertTrue(device.reportNow())
            now += 25 * hour
            assertTrue(device.reportNow())
            assertEquals(listOf("fcm:token-1", "fcm:token-2", "fcm:token-2", "fcm:token-2", "fcm:token-2"), sent.map { it.push })
            assertEquals("denied", sent.last().permission)
        }

    @Test fun test_nothing_is_reported_with_no_one_signed_in_or_while_the_token_cant_be_read() =
        runTest {
            val device = device()
            userId = null
            assertFalse(device.reportNow())
            userId = "13"
            // Test_NotificationDevice.kt: Firebase can't say yet; an empty push now would drop the token the server holds.
            token = null
            assertFalse(device.reportNow())
            assertTrue(sent.isEmpty())
            // Test_NotificationDevice.kt: no push now at all (notifications off, or an F-Droid build) is reported empty.
            token = ""
            assertTrue(device.reportNow())
            assertEquals("", sent.single().push)
        }

    @Test fun test_an_older_servers_404_settles_the_report_for_the_day_and_no_answer_leaves_it_to_the_next() =
        runTest {
            val device = device()
            status = 404
            assertTrue(device.reportNow())
            assertFalse(device.reportNow())
            // Test_NotificationDevice.kt: no answer, or a refusal of the request itself, is sent again at the next report.
            token = "fcm:token-2"
            for (unanswered in listOf(null, 403, 500)) {
                status = unanswered
                assertTrue("$unanswered", device.reportNow())
            }
            status = 200
            assertTrue(device.reportNow())
            assertFalse(device.reportNow())
            assertEquals(5, sent.size)
        }

    @Test fun test_sign_out_forgets_the_device_as_the_account_signing_out_after_any_report_on_its_way() =
        runTest {
            val events = mutableListOf<String>()
            var builtFor: String? = null
            val answered = CompletableDeferred<Int?>()
            coEvery { api.reportDevice(any()) } coAnswers {
                events += "report"
                answered.await()
            }
            every { api.prepareForget(any()) } answers {
                builtFor = userId
                val deviceId = firstArg<String>()
                val forget: suspend () -> Int? = {
                    events += "forget $deviceId"
                    200
                }
                forget
            }
            val device = device()
            device.inBackground = { work -> launch { work() } }

            // Test_NotificationDevice.kt: a report is on its way when the account signs out (PrefsRepo.kt logout).
            launch { device.reportNow() }
            runCurrent()
            device.forgetOnSignOut()
            userId = null
            accountPrefs.clear()
            runCurrent()
            assertEquals(listOf("report"), events)
            answered.complete(200)
            advanceUntilIdle()

            assertEquals("The forget is built with the login of the account signing out", "13", builtFor)
            assertEquals(listOf("report", "forget ${device.deviceId()}"), events)
            // Test_NotificationDevice.kt: nothing more is reported until someone signs in again.
            device.report()
            advanceUntilIdle()
            assertEquals(2, events.size)
        }
}
