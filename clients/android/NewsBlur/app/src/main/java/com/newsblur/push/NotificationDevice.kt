package com.newsblur.push

import android.content.Context
import android.os.Build
import androidx.core.app.NotificationManagerCompat
import com.newsblur.BuildConfig
import com.newsblur.network.DeviceReport
import com.newsblur.network.NotificationApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.util.DeviceNotifications
import com.newsblur.util.NBScope
import com.newsblur.util.NotificationUtils
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withTimeoutOrNull
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * NotificationDevice.kt: this install as NewsBlur's notifications know it (apps/notifications, POST
 * /notifications/device). It reports how notifications reach it: whether Android lets the app post them
 * (permission), whether the app's own switch is on (app_on, DeviceNotifications.kt), its Firebase token (push,
 * PushMessaging.kt, empty on F-Droid), a short name and the app's version. It reports once signed in, at launch
 * (PushMessaging.sync), on every return to the foreground (NbApplication.kt), whenever the token, the permission or
 * the switch changes, and with the daily token sync; but not again within a day when nothing it would send has
 * changed. One report is out at a time. A failed report, and an older server's 404, change nothing the reader sees.
 * On sign out it forgets the device (forgetOnSignOut), before the login is cleared.
 */
@Singleton
class NotificationDevice
    @Inject
    constructor(
        @param:ApplicationContext private val context: Context,
        private val prefsRepo: PrefsRepo,
        private val api: NotificationApi,
    ) {
        // Test_NotificationDevice.kt replaces these: the clock, the install's own store, the device as it is now, its
        // push token, and where background work runs.
        internal var clock: () -> Long = { System.currentTimeMillis() }
        internal var install: InstallStore = InstallStore.of(context)
        internal var readFacts: () -> Facts = { Facts.read(context, prefsRepo, install) }
        internal var readToken: suspend () -> String? = { PushMessaging.currentToken(context) }
        internal var inBackground: (suspend () -> Unit) -> Unit = { work -> NBScope.launch(Dispatchers.IO) { work() } }

        private val sending = Mutex()

        /** What a report says of the device besides its id and token. */
        data class Facts(
            val permission: String,
            val appOn: Boolean,
            val name: String,
            val appVersion: String,
        ) {
            companion object {
                fun read(
                    context: Context,
                    prefsRepo: PrefsRepo,
                    install: InstallStore,
                ): Facts =
                    Facts(
                        permission = readPermission(context, install),
                        appOn = DeviceNotifications.isOn(context, prefsRepo),
                        name = deviceName(Build.MANUFACTURER, Build.MODEL),
                        appVersion = "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})",
                    )

                // NotificationDevice.kt: a state Android would not give is unknown, never a guess.
                private fun readPermission(
                    context: Context,
                    install: InstallStore,
                ): String =
                    try {
                        permissionWord(
                            sdk = Build.VERSION.SDK_INT,
                            granted = NotificationUtils.hasPermissions(context),
                            asked = install.permissionAsked,
                            appEnabled = NotificationManagerCompat.from(context).areNotificationsEnabled(),
                            channelBlocked = NotificationUtils.isStoryChannelBlocked(context),
                        )
                    } catch (_: RuntimeException) {
                        PERMISSION_UNKNOWN
                    }
            }
        }

        /** The device's id, made once for the install and kept for its life, sign outs included. */
        fun deviceId(): String = install.deviceId ?: UUID.randomUUID().toString().also { install.deviceId = it }

        /** Reports the device in the background (reportNow). */
        fun report() {
            inBackground { reportNow() }
        }

        /**
         * Sends the device report, unless no one is signed in, the token can't be read now (an empty push would drop
         * the token the server holds), or the same report was answered within the last day. An answer, a refusal or an
         * older server's 404 included, settles it for the day; no answer leaves it to the next report. Returns whether
         * it was sent.
         */
        suspend fun reportNow(): Boolean =
            sending.withLock {
                val userId = prefsRepo.getUserId() ?: return@withLock false
                val push = readToken() ?: return@withLock false
                val facts = readFacts()
                val report = DeviceReport(deviceId(), facts.permission, push, facts.appOn, facts.name, facts.appVersion)
                val said = (listOf("user_id" to userId) + report.fields()).joinToString("\n") { "${it.first}=${it.second}" }
                val lastSaid = prefsRepo.getString(PREF_REPORTED, "")
                if (said == lastSaid && clock() - prefsRepo.getLong(PREF_REPORTED_AT, 0L) < SAME_REPORT_MILLIS) {
                    return@withLock false
                }
                val status = api.reportDevice(report)
                // NotificationDevice.kt: signed out meanwhile, and the sign out cleared what the next account reads.
                if (prefsRepo.getUserId() != userId) return@withLock true
                if (status == HTTP_OK || status == HTTP_NOT_FOUND) {
                    prefsRepo.putString(PREF_REPORTED, said)
                    prefsRepo.putLong(PREF_REPORTED_AT, clock())
                }
                true
            }

        /**
         * PrefsRepo.kt calls this on sign out, before it clears the login: the forget is built with the login now and
         * goes out after any report already on its way, so no report recreates the device for the account signing out.
         * Reports wait for the next sign in, since nothing is reported with no one signed in.
         */
        fun forgetOnSignOut() {
            if (prefsRepo.getUserId() == null) return
            val forget = api.prepareForget(deviceId())
            inBackground {
                sending.withLock { withTimeoutOrNull(FORGET_DEADLINE_MILLIS) { forget() } }
            }
        }

        /** The install's own store, which a sign out leaves alone (PrefsRepo.kt clears the account's). */
        interface InstallStore {
            var deviceId: String?
            var permissionAsked: Boolean

            companion object {
                private const val FILE = "notification_device"
                private const val KEY_DEVICE_ID = "device_id"
                private const val KEY_PERMISSION_ASKED = "permission_asked"

                fun of(context: Context): InstallStore {
                    val prefs = context.getSharedPreferences(FILE, Context.MODE_PRIVATE)
                    return object : InstallStore {
                        override var deviceId: String?
                            get() = prefs.getString(KEY_DEVICE_ID, null)
                            set(value) {
                                prefs.edit().putString(KEY_DEVICE_ID, value).apply()
                            }
                        override var permissionAsked: Boolean
                            get() = prefs.getBoolean(KEY_PERMISSION_ASKED, false)
                            set(value) {
                                prefs.edit().putBoolean(KEY_PERMISSION_ASKED, value).apply()
                            }
                    }
                }
            }
        }

        @EntryPoint
        @InstallIn(SingletonComponent::class)
        interface NotificationDeviceEntryPoint {
            fun notificationDevice(): NotificationDevice
        }

        companion object {
            const val PERMISSION_ALLOWED = "allowed"
            const val PERMISSION_DENIED = "denied"
            const val PERMISSION_NOT_ASKED = "not_asked"
            const val PERMISSION_UNKNOWN = "unknown"

            private const val PREF_REPORTED = "notification_device_reported"
            private const val PREF_REPORTED_AT = "notification_device_reported_at"
            private const val SAME_REPORT_MILLIS = 24 * 60 * 60 * 1000L
            private const val FORGET_DEADLINE_MILLIS = 15_000L
            private const val HTTP_OK = 200
            private const val HTTP_NOT_FOUND = 404
            private const val NAME_LENGTH = 80

            /**
             * The permission as the server words it. From Android 13 the app needs POST_NOTIFICATIONS: without it, the
             * permission is not_asked until the app has asked, and denied once it has. With it, or before Android 13,
             * notifications turned off for the app in Android's settings, or its story channel blocked, read denied; anything
             * else allowed. Android has no provisional permission.
             */
            fun permissionWord(
                sdk: Int,
                granted: Boolean,
                asked: Boolean,
                appEnabled: Boolean,
                channelBlocked: Boolean,
            ): String =
                when {
                    sdk >= Build.VERSION_CODES.TIRAMISU && !granted -> if (asked) PERMISSION_DENIED else PERMISSION_NOT_ASKED
                    !appEnabled || channelBlocked -> PERMISSION_DENIED
                    else -> PERMISSION_ALLOWED
                }

            /** A short name for the device, such as "Google Pixel 8", as its maker and model give it. */
            fun deviceName(
                manufacturer: String?,
                model: String?,
            ): String {
                val maker = manufacturer?.trim().orEmpty()
                val made = model?.trim().orEmpty()
                val name =
                    when {
                        made.isEmpty() -> maker
                        maker.isEmpty() || made.startsWith(maker, ignoreCase = true) -> made
                        else -> "${maker.replaceFirstChar { it.titlecase() }} $made"
                    }
                return name.take(NAME_LENGTH)
            }

            /** DeviceNotifications.kt and SettingsFragment.kt mark that Android's permission question was answered. */
            @JvmStatic
            fun markPermissionAsked(context: Context) {
                InstallStore.of(context.applicationContext).permissionAsked = true
            }

            @JvmStatic
            fun from(context: Context): NotificationDevice =
                EntryPointAccessors
                    .fromApplication(context.applicationContext, NotificationDeviceEntryPoint::class.java)
                    .notificationDevice()
        }
    }
