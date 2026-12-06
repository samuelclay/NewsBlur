package com.newsblur.push

import android.content.Context
import com.newsblur.network.DeviceReport
import com.newsblur.network.NotificationApi
import com.newsblur.preference.PrefsRepo
import io.mockk.coEvery
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

// Test_FdroidNotificationDevice.kt: run only with the F-Droid build (app/build.gradle.kts), whose PushMessaging.kt has
// no push service. Its device is still reported, with no push destination, so the server knows it gets no pushes.
class Test_FdroidNotificationDevice {
    @Test fun test_an_fdroid_build_reports_its_device_with_no_push_destination() =
        runTest {
            val prefsRepo = mockk<PrefsRepo>(relaxed = true)
            every { prefsRepo.getUserId() } returns "13"
            every { prefsRepo.getString(any(), any()) } answers { secondArg() }
            val sent = mutableListOf<DeviceReport>()
            val api = mockk<NotificationApi>()
            coEvery { api.reportDevice(any()) } answers {
                sent += firstArg<DeviceReport>()
                200
            }
            val device =
                NotificationDevice(mockk<Context>(relaxed = true), prefsRepo, api).also {
                    it.install =
                        object : NotificationDevice.InstallStore {
                            override var deviceId: String? = null
                            override var permissionAsked: Boolean = true
                        }
                    it.readFacts = { NotificationDevice.Facts("allowed", true, "Fairphone 5", "14.3 (300)") }
                }

            // Test_FdroidNotificationDevice.kt: the token comes from this build's own PushMessaging.kt.
            assertTrue(device.reportNow())
            assertEquals("", sent.single().push)
        }
}
