package com.newsblur.push

import android.content.Context
import android.os.Build
import androidx.core.app.NotificationManagerCompat
import com.newsblur.BuildConfig
import com.newsblur.network.DeviceReport
import com.newsblur.network.NotificationApi
import com.newsblur.preference.PrefsRepo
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
import java.io.File
import java.io.IOException
import java.util.Properties
import java.util.UUID
import javax.inject.Inject
import javax.inject.Singleton

/**
 * NotificationDevice.kt: this install as NewsBlur's notifications know it (apps/notifications, POST
 * /notifications/device). It reports how notifications reach it: whether Android lets the app post them
 * (permission), whether the app's own switch is on (app_on, PrefsRepo.isEnableNotifications, the switch alone), its
 * Firebase token (push, PushMessaging.kt, empty on F-Droid), a short name and the app's version. It reports once signed
 * in, at launch (PushMessaging.sync), on every return to the foreground (NbApplication.kt), whenever the token, the
 * permission or the switch changes, and with the daily token sync; but not again within a day when nothing it would
 * send has changed. One report, or token registration (inTurn), is out at a time, and none waits past its deadline.
 * A failed report, and an older server's 404, change nothing the reader sees. On sign out it forgets the device
 * (forgetOnSignOut), before the login is cleared; the app sends the server nothing else when it signs out. The
 * install's own store, its id included, lives where Android's backup and device transfer never take it (InstallStore).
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

        // NotificationDevice.kt: made on first use, off the main thread NbApplication.kt makes this on.
        private var installStore: InstallStore? = null
        internal var install: InstallStore
            get() = installStore ?: InstallStore.of(context).also { installStore = it }
            set(value) {
                installStore = value
            }
        internal var readFacts: () -> Facts = { Facts.read(context, prefsRepo, install) }
        internal var readToken: suspend () -> String? = { PushMessaging.currentToken(context) }
        internal var inBackground: (suspend () -> Unit) -> Unit = { work -> NBScope.launch(Dispatchers.IO) { work() } }

        // NotificationDevice.kt: whose turn it is (inTurn, forgetOnSignOut). Test_NotificationDevice.kt stands in a lock
        // that times a forget's wait out right after the forget takes its turn.
        internal var sending: Mutex = Mutex()

        // NotificationDevice.kt: how many sign outs have started (forgetOnSignOut). A report reads it as it begins and
        // records itself only if it is unchanged, so the record a sign out clears stays cleared whatever answers after.
        // The count and the clear, and the check and the record, each happen as one step under signOutLock.
        private val signOutLock = Any()

        @Volatile private var signOuts = 0

        /** What a report says of the device besides its id and token. */
        data class Facts(
            val permission: String,
            val appOn: Boolean,
            val name: String,
            val appVersion: String,
        ) {
            companion object {
                // NotificationDevice.kt: app_on is the app's own switch alone, so a reader whose switch is on is never told to
                // turn it on; whether Android lets the app post is the permission's to say. Whether a push is shown still
                // goes by both (DeviceNotifications.isOn, StoryPush.kt).
                fun read(
                    context: Context,
                    prefsRepo: PrefsRepo,
                    install: InstallStore,
                    sdk: Int = Build.VERSION.SDK_INT,
                ): Facts =
                    Facts(
                        permission = readPermission(context, install, sdk),
                        appOn = prefsRepo.isEnableNotifications(),
                        name = deviceName(Build.MANUFACTURER, Build.MODEL),
                        appVersion = "${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})",
                    )

                // NotificationDevice.kt: a state Android would not give is unknown, never a guess.
                private fun readPermission(
                    context: Context,
                    install: InstallStore,
                    sdk: Int,
                ): String =
                    try {
                        permissionWord(
                            sdk = sdk,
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
         * older server's 404 included, settles it for the day; no answer, or none within REPORT_DEADLINE_MILLIS, leaves
         * it to the next report, and so does a sign out started after it began, whose cleared record it never puts back.
         * Returns whether it was sent.
         */
        suspend fun reportNow(): Boolean {
            val signOutsBefore = signOuts
            return inTurn { withTimeoutOrNull(REPORT_DEADLINE_MILLIS) { send(signOutsBefore) } ?: false }
        }

        /**
         * Runs a request of this device's in its turn, one at a time, before a forget asked for since: the report, and
         * the token registration (PushMessaging.kt), either of which arriving after the forget would put the device or
         * its token back for the account signing out.
         */
        suspend fun <T> inTurn(work: suspend () -> T): T = sending.withLock { work() }

        private suspend fun send(signOutsBefore: Int): Boolean {
            val userId = prefsRepo.getUserId() ?: return false
            val push = readToken() ?: return false
            val facts = readFacts()
            val report = DeviceReport(deviceId(), facts.permission, push, facts.appOn, facts.name, facts.appVersion)
            val said = (listOf("user_id" to userId) + report.fields()).joinToString("\n") { "${it.first}=${it.second}" }
            if (said == install.reported && clock() - install.reportedAt < SAME_REPORT_MILLIS) return false
            val status = api.reportDevice(report)
            // NotificationDevice.kt: signed out meanwhile, and the sign out cleared what the next account reads.
            if (prefsRepo.getUserId() != userId) return true
            if (status == HTTP_OK || status == HTTP_NOT_FOUND) {
                synchronized(signOutLock) {
                    if (signOuts == signOutsBefore) install.recordReport(said, clock())
                }
            }
            return true
        }

        /**
         * PrefsRepo.kt calls this on sign out, before it clears the login. The last report is forgotten, and a report
         * already begun records nothing when it answers, so the next sign in reports, the same account's too. The forget
         * is built with the login now and goes out after any report or token registration already on its way, so neither
         * puts the device back for the account signing out; it waits for them at most FORGET_WAIT_MILLIS, then goes
         * anyway, since nothing else tells the server. Reports wait for the next sign in, since nothing is reported with
         * no one signed in.
         */
        fun forgetOnSignOut() {
            synchronized(signOutLock) {
                signOuts++
                install.recordReport(null, 0L)
            }
            if (prefsRepo.getUserId() == null) return
            val forget = api.prepareForget(deviceId())
            inBackground {
                // NotificationDevice.kt: the turn is marked taken in the statement after lock(), with no suspension
                // between them, so a wait that ends just as the lock is taken still releases it below. A lock() the
                // wait cancels takes nothing (Mutex.lock releases a lock handed to it as it is cancelled).
                var inTurn = false
                try {
                    withTimeoutOrNull(FORGET_WAIT_MILLIS) {
                        sending.lock()
                        inTurn = true
                    }
                    withTimeoutOrNull(FORGET_DEADLINE_MILLIS) { forget() }
                } finally {
                    if (inTurn) sending.unlock()
                }
            }
        }

        /**
         * The install's own store: its id, whether Android's permission question was answered, and the last report the
         * server took with its time. A sign out leaves it (PrefsRepo.kt clears the account's preferences), and Android's
         * backup and device transfer never take it (InstallFile), so a phone restored from another's backup makes its own
         * id and reports its own token.
         */
        interface InstallStore {
            var deviceId: String?
            var permissionAsked: Boolean
            val reported: String?
            val reportedAt: Long

            /** The report the server took, and when; null forgets it. */
            fun recordReport(
                said: String?,
                at: Long,
            )

            companion object {
                // NotificationDevice.kt: the preferences file an earlier build of this piece kept the id in. No released
                // build wrote it; it is removed and never read, so an install with no id of its own makes one.
                private const val OLD_PREFERENCES = "notification_device"

                fun of(context: Context): InstallStore {
                    context.deleteSharedPreferences(OLD_PREFERENCES)
                    return InstallFile(File(context.noBackupFilesDir, InstallFile.NAME))
                }
            }
        }

        /**
         * InstallStore in a file of the app's no backup folder (Context.getNoBackupFilesDir), which Android's backup and
         * device transfer never copy, whatever app/src/main/res/xml/backupscheme.xml and data_extraction_rules.xml say;
         * those include every shared preferences file. A file that can't be read or written reads as empty.
         */
        class InstallFile(
            private val file: File,
        ) : InstallStore {
            override var deviceId: String?
                get() = read().getProperty(KEY_DEVICE_ID)
                set(value) = change { it.setOrRemove(KEY_DEVICE_ID, value) }
            override var permissionAsked: Boolean
                get() = read().getProperty(KEY_PERMISSION_ASKED) == "true"
                set(value) = change { it.setOrRemove(KEY_PERMISSION_ASKED, value.toString()) }
            override val reported: String? get() = read().getProperty(KEY_REPORTED)
            override val reportedAt: Long get() = read().getProperty(KEY_REPORTED_AT)?.toLongOrNull() ?: 0L

            override fun recordReport(
                said: String?,
                at: Long,
            ) = change {
                it.setOrRemove(KEY_REPORTED, said)
                it.setOrRemove(KEY_REPORTED_AT, said?.let { _ -> at.toString() })
            }

            // NotificationDevice.kt: named so no member of Properties hides it. A member wins over an extension of the
            // same name, and the member Properties.put throws on a null.
            private fun Properties.setOrRemove(
                key: String,
                value: String?,
            ) {
                if (value == null) remove(key) else setProperty(key, value)
            }

            private fun read(): Properties =
                synchronized(LOCK) {
                    Properties().also { properties ->
                        try {
                            if (file.exists()) file.inputStream().use(properties::load)
                        } catch (_: IOException) {
                        } catch (_: IllegalArgumentException) {
                        }
                    }
                }

            // NotificationDevice.kt: written whole to a file beside it, then put in its place.
            private fun change(edit: (Properties) -> Unit) {
                synchronized(LOCK) {
                    val properties = read()
                    edit(properties)
                    try {
                        file.parentFile?.mkdirs()
                        val written = File(file.path + ".new")
                        written.outputStream().use { properties.store(it, null) }
                        if (!written.renameTo(file)) written.delete()
                    } catch (_: IOException) {
                    } catch (_: SecurityException) {
                    }
                }
            }

            companion object {
                const val NAME = "notification_device.properties"

                // NotificationDevice.kt: one lock for the file, since markPermissionAsked writes it through a store of its own.
                private val LOCK = Any()
                private const val KEY_DEVICE_ID = "device_id"
                private const val KEY_PERMISSION_ASKED = "permission_asked"
                private const val KEY_REPORTED = "reported"
                private const val KEY_REPORTED_AT = "reported_at"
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

            private const val SAME_REPORT_MILLIS = 24 * 60 * 60 * 1000L
            private const val REPORT_DEADLINE_MILLIS = 20_000L
            private const val FORGET_WAIT_MILLIS = 60_000L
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
