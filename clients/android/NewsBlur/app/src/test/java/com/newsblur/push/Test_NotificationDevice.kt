package com.newsblur.push

import android.content.Context
import androidx.core.app.NotificationManagerCompat
import com.newsblur.network.DeviceReport
import com.newsblur.network.NotificationApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.NotificationUtils
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkStatic
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitCancellation
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.job
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

// Test_NotificationDevice.kt: this install's device report (NotificationDevice.kt, POST /notifications/device) and its
// forget on sign out. The server and Android are stood in for; nothing is sent.
//
// The ways it can fail, listed before its code: a permission state reported in the wrong word, or in one the server
// refuses; app_on not the app's own switch alone, so a reader whose switch is on is told to turn it on; a device id
// that changes, or goes with a sign out; a report on every return to the foreground with nothing changed; a change of
// token, permission, switch or account not reported; a report with an empty push while the token can't be read, which
// drops the token the server holds; a report with no one signed in; an older server's 404 asked again on every
// return, or a report that got no answer never sent again; a forget built after the login is gone, or never sent, or
// sent before a report already on its way, which would recreate the device for the account signing out; a report
// that hangs holding the forget back; a sign out that leaves the last report recorded, so the same account signing in
// again is not reported; the install's id, its permission answer or its last report going with a backup to another
// phone, or carried over from the preferences file an earlier build of this piece used; the install's own file failing
// where a store kept in memory does not, such as a sign out writing its forgotten report as a null that throws, or
// reading back other than what was written; a report begun before a sign out recording itself after the sign out
// cleared the record, so the same account signing in again within the day is not reported; and a forget whose wait
// ends as its turn comes leaving the turn taken, so no report or token registration is ever sent again, or a forget
// that went without its turn giving back the turn another holds.
@OptIn(ExperimentalCoroutinesApi::class)
class Test_NotificationDevice {
    private val context = mockk<Context>(relaxed = true)
    private val prefsRepo = mockk<PrefsRepo>(relaxed = true)
    private val api = mockk<NotificationApi>()

    @get:Rule
    val folder = TemporaryFolder()

    // Test_NotificationDevice.kt: the account's own preferences, which a sign out clears (PrefsRepo.kt logout), and the
    // install's own store, which it leaves.
    private val accountPrefs = mutableMapOf<String, Any>()
    private val install = MemoryStore()

    class MemoryStore : NotificationDevice.InstallStore {
        override var deviceId: String? = null
        override var permissionAsked: Boolean = false
        override var reported: String? = null
        override var reportedAt: Long = 0L

        override fun recordReport(
            said: String?,
            at: Long,
        ) {
            reported = said
            reportedAt = at
        }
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

    @Test fun test_a_report_carries_the_apps_own_switch_alone_with_the_permission_apart_and_one_device_id_for_the_install() =
        runTest {
            mockkStatic(NotificationUtils::class, NotificationManagerCompat::class)
            try {
                val manager = mockk<NotificationManagerCompat>()
                every { NotificationManagerCompat.from(any()) } returns manager
                every { manager.areNotificationsEnabled() } returns true
                every { NotificationUtils.isStoryChannelBlocked(any()) } returns false
                // Test_NotificationDevice.kt: on Android 13, the switch on and the permission never asked: the switch is
                // on, and the permission says it was not asked, so the checkup never asks for a switch that is on.
                every { prefsRepo.isEnableNotifications() } returns true
                every { NotificationUtils.hasPermissions(any()) } returns false
                val reading = NotificationDevice(context, prefsRepo, api).also { it.install = install }
                reading.readToken = { token }
                reading.readFacts = { NotificationDevice.Facts.read(context, prefsRepo, install, sdk = 33) }

                assertTrue(reading.reportNow())
                // Test_NotificationDevice.kt: the switch off with the permission granted.
                every { prefsRepo.isEnableNotifications() } returns false
                every { NotificationUtils.hasPermissions(any()) } returns true
                assertTrue(reading.reportNow())

                assertEquals(listOf(true to "not_asked", false to "allowed"), sent.map { it.appOn to it.permission })
                assertEquals("android", sent.first().platform)
                // Test_NotificationDevice.kt: one device id for the install, kept through a sign out, which clears only
                // the account's preferences.
                accountPrefs.clear()
                val again = NotificationDevice(context, prefsRepo, api).also { it.install = install }
                assertEquals(sent.first().deviceId, again.deviceId())
                assertEquals(1, sent.map { it.deviceId }.toSet().size)
            } finally {
                unmockkStatic(NotificationUtils::class, NotificationManagerCompat::class)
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

    @Test fun test_a_sign_out_forgets_the_last_report_so_the_same_account_signing_in_again_is_reported() =
        runTest {
            val forget: suspend () -> Int? = { 200 }
            every { api.prepareForget(any()) } returns forget
            val device = device()
            assertTrue(device.reportNow())
            assertFalse(device.reportNow())

            device.forgetOnSignOut()
            userId = null
            accountPrefs.clear()
            // Test_NotificationDevice.kt: the same account signs in again within the hour; the server forgot the device.
            userId = "13"
            now += hour
            assertTrue(device.reportNow())
            assertEquals(2, sent.size)
        }

    @Test fun test_a_report_that_hangs_does_not_hold_the_forget_back_and_is_sent_again_later() =
        runTest {
            val events = mutableListOf<String>()
            coEvery { api.reportDevice(any()) } coAnswers {
                events += "report"
                awaitCancellation()
            }
            every { api.prepareForget(any()) } answers {
                val forget: suspend () -> Int? = {
                    events += "forget"
                    200
                }
                forget
            }
            val device = device()
            device.inBackground = { work -> launch { work() } }

            backgroundScope.launch { device.reportNow() }
            runCurrent()
            device.forgetOnSignOut()
            runCurrent()
            assertEquals(listOf("report"), events)
            // Test_NotificationDevice.kt: the report gives up at its deadline, and the forget goes then.
            advanceTimeBy(21_000)
            runCurrent()
            assertEquals(listOf("report", "forget"), events)

            // Test_NotificationDevice.kt: that report was never answered, so the next one is sent.
            coEvery { api.reportDevice(any()) } answers {
                sent += firstArg<DeviceReport>()
                200
            }
            assertTrue(device.reportNow())
            assertEquals(1, sent.size)
        }

    @Test fun test_two_installs_started_from_copies_of_the_same_preferences_make_ids_of_their_own() {
        // Test_NotificationDevice.kt: a phone restored from another's backup has the same preferences, the file an earlier
        // build of this piece kept its id in included; each install has its own no backup folder, which no backup copies.
        val copied = mockk<android.content.SharedPreferences>(relaxed = true)
        every { copied.getString("device_id", any()) } returns "id-of-the-other-phone"
        val removed = mutableListOf<String>()

        fun install(noBackup: File): Context =
            mockk(relaxed = true) {
                every { noBackupFilesDir } returns noBackup
                every { getSharedPreferences(any(), any()) } returns copied
                every { deleteSharedPreferences(any()) } answers {
                    removed += firstArg<String>()
                    true
                }
            }
        val phone = install(folder.newFolder("phone"))
        val restored = install(folder.newFolder("restored"))

        val phoneId = NotificationDevice(phone, prefsRepo, api).deviceId()
        val restoredId = NotificationDevice(restored, prefsRepo, api).deviceId()

        assertNotEquals(phoneId, restoredId)
        assertFalse(phoneId == "id-of-the-other-phone" || restoredId == "id-of-the-other-phone")
        // Test_NotificationDevice.kt: each keeps its own id for the install's life, and the old file is removed.
        assertEquals(phoneId, NotificationDevice(phone, prefsRepo, api).deviceId())
        assertTrue(removed.isNotEmpty() && removed.all { it == "notification_device" })
    }

    @Test fun test_a_sign_out_with_the_install_file_forgets_the_report_sends_the_forget_and_keeps_the_id() =
        runTest {
            // Test_NotificationDevice.kt: the install's own file, as the app keeps it (NotificationDevice.InstallFile).
            val file = File(folder.newFolder("no_backup"), NotificationDevice.InstallFile.NAME)
            val forgot = mutableListOf<String>()
            every { api.prepareForget(any()) } answers {
                val deviceId = firstArg<String>()
                val forget: suspend () -> Int? = {
                    forgot += deviceId
                    200
                }
                forget
            }
            val device = device().also { it.install = NotificationDevice.InstallFile(file) }
            device.install.permissionAsked = true
            assertTrue(device.reportNow())
            val id = device.deviceId()

            // Test_NotificationDevice.kt: the file read back holds what was written.
            val written = NotificationDevice.InstallFile(file)
            assertEquals(id, written.deviceId)
            assertTrue(written.permissionAsked)
            assertTrue(written.reported.orEmpty().contains("device_id=$id"))
            assertEquals(now, written.reportedAt)

            device.forgetOnSignOut()
            userId = null

            val signedOut = NotificationDevice.InstallFile(file)
            assertNull("The sign out forgets the last report", signedOut.reported)
            assertEquals(0L, signedOut.reportedAt)
            assertEquals("and keeps the install's id", id, signedOut.deviceId)
            assertTrue(signedOut.permissionAsked)
            assertEquals(listOf(id), forgot)
        }

    @Test fun test_a_report_out_when_the_sign_out_starts_records_nothing_so_the_same_account_signing_in_again_is_reported() =
        runTest {
            val answered = CompletableDeferred<Int?>()
            coEvery { api.reportDevice(any()) } coAnswers {
                sent += firstArg<DeviceReport>()
                answered.await()
            }
            val forget: suspend () -> Int? = { 200 }
            every { api.prepareForget(any()) } returns forget
            val device = device()
            device.inBackground = { work -> launch { work() } }

            launch { device.reportNow() }
            runCurrent()
            device.forgetOnSignOut()
            // Test_NotificationDevice.kt: the report answers before PrefsRepo.kt logout clears the login, and the forget
            // goes after it.
            answered.complete(200)
            runCurrent()
            userId = null
            accountPrefs.clear()
            advanceUntilIdle()

            // Test_NotificationDevice.kt: the same account signs in again an hour later; the server forgot the device.
            coEvery { api.reportDevice(any()) } answers {
                sent += firstArg<DeviceReport>()
                200
            }
            userId = "13"
            now += hour
            assertTrue(device.reportNow())
            assertEquals(2, sent.size)
        }

    @Test fun test_a_forget_that_waited_out_its_bound_takes_nothing_back_and_a_later_report_is_sent() =
        runTest {
            val events = mutableListOf<String>()
            every { api.prepareForget(any()) } answers {
                val forget: suspend () -> Int? = {
                    events += "forget"
                    200
                }
                forget
            }
            val device = device()
            device.inBackground = { work -> launch { work() } }

            // Test_NotificationDevice.kt: something holds the turn past the forget's wait, such as a token registration
            // (PushMessaging.kt), and gives it back after the forget went without it.
            launch { device.inTurn { delay(61_000) } }
            runCurrent()
            device.forgetOnSignOut()
            userId = null
            advanceTimeBy(60_000)
            runCurrent()
            assertEquals(listOf("forget"), events)
            advanceUntilIdle()

            // Test_NotificationDevice.kt: the later report waits in the background, so a turn never given back shows as a
            // report not done rather than a test that never ends.
            userId = "13"
            now += hour
            val later = backgroundScope.async { device.reportNow() }
            runCurrent()
            assertTrue("A later report is sent", later.isCompleted && later.getCompleted())
            assertEquals(1, sent.size)
        }

    // Test_NotificationDevice.kt: a lock that hands everything to a real one, except that once, right after a lock()
    // returns holding the lock and before its caller's next statement, it runs what the test gives it. It records whether
    // that lock() had to wait, and whether its caller was cancelled by then with the lock still held.
    class LockThenRun(
        private val real: Mutex,
    ) : Mutex by real {
        var afterNextLock: (() -> Unit)? = null
        var waited = false
        var cancelledHoldingTheLock = false

        override suspend fun lock(owner: Any?) {
            val held = real.isLocked
            real.lock(owner)
            val run = afterNextLock ?: return
            afterNextLock = null
            run()
            waited = held
            cancelledHoldingTheLock = currentCoroutineContext().job.isCancelled && real.isLocked
        }
    }

    @Test fun test_a_forget_whose_wait_runs_out_after_it_took_the_turn_gives_it_back_so_a_later_report_is_sent() =
        runTest {
            val events = mutableListOf<String>()
            every { api.prepareForget(any()) } answers {
                val forget: suspend () -> Int? = {
                    events += "forget"
                    200
                }
                forget
            }
            val lock = LockThenRun(Mutex())
            val device = device().also { it.sending = lock }
            device.inBackground = { work -> launch { work() } }

            // Test_NotificationDevice.kt: something holds the turn when the account signs out, so the forget waits.
            val heldUntil = CompletableDeferred<Unit>()
            launch { device.inTurn { heldUntil.await() } }
            runCurrent()
            // Test_NotificationDevice.kt: the moment the forget takes the turn, the clock passes the end of its wait, so
            // the wait's timeout fires after the lock is taken and before the timed block returns.
            lock.afterNextLock = { advanceTimeBy(60_001) }
            device.forgetOnSignOut()
            userId = null
            runCurrent()
            assertTrue(events.isEmpty())
            heldUntil.complete(Unit)
            runCurrent()

            assertTrue("The forget's lock() waited for the holder", lock.waited)
            assertTrue("Its wait was cancelled with the turn taken", lock.cancelledHoldingTheLock)
            assertEquals(listOf("forget"), events)

            // Test_NotificationDevice.kt: the later report waits in the background, so a turn never given back shows as
            // a report not done rather than a test that never ends.
            userId = "13"
            val later = backgroundScope.async { device.reportNow() }
            runCurrent()
            assertTrue("A later report is sent", later.isCompleted && later.getCompleted())
            assertEquals(1, sent.size)
        }

    @Test fun test_a_forget_that_got_its_turn_gives_it_back_so_a_later_report_is_sent() =
        runTest {
            val forget: suspend () -> Int? = { 200 }
            every { api.prepareForget(any()) } returns forget
            val device = device()
            device.inBackground = { work -> launch { work() } }

            device.forgetOnSignOut()
            userId = null
            advanceUntilIdle()

            // Test_NotificationDevice.kt: the same account signs in again; its report waits for no one.
            userId = "13"
            val later = backgroundScope.async { device.reportNow() }
            runCurrent()
            assertTrue("A later report is sent", later.isCompleted && later.getCompleted())
            assertEquals(1, sent.size)
        }
}
