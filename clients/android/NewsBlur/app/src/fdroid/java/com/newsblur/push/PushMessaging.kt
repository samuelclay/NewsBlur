package com.newsblur.push

import android.content.Context

/**
 * PushMessaging.kt: F-Droid ships no push service, so notifications come from the background sync in SyncService.kt.
 * The device is still reported (NotificationDevice.kt), with no push destination, so the server knows this install
 * gets no pushes; nothing is registered with Firebase and no message is expected.
 */
object PushMessaging {
    @JvmStatic
    fun sync(context: Context) {
        NotificationDevice.from(context).report()
    }

    /** No push destination, ever: the device report sends an empty push. */
    @Suppress("UNUSED_PARAMETER", "RedundantSuspendModifier")
    suspend fun currentToken(context: Context): String? = ""

    @JvmStatic
    @Suppress("UNUSED_PARAMETER")
    fun forgetDevice(context: Context) = Unit
}
