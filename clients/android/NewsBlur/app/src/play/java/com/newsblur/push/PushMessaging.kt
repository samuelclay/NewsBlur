package com.newsblur.push

import android.content.Context
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.newsblur.util.NBScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlin.coroutines.resume

/**
 * PushMessaging.kt keeps NewsBlur's copy of this install's Firebase Cloud Messaging token in step with whether the
 * device wants pushes (StoryPush.kt). The token is only created once notifications are on, and is deleted when
 * they are turned off or the account signs out, so the server stops sending here. Each sync also reports the device
 * (NotificationDevice.kt), with the token it has then.
 */
object PushMessaging {
    private const val TOKEN_DEADLINE_MILLIS = 10_000L

    /** False in a build made without google-services.json (app/src/play/dependencies.gradle): Firebase never starts. */
    private fun isAvailable(context: Context): Boolean = FirebaseApp.getApps(context).isNotEmpty()

    @JvmStatic
    fun sync(context: Context) {
        val appContext = context.applicationContext
        val device = NotificationDevice.from(appContext)
        if (!isAvailable(appContext)) {
            device.report()
            return
        }
        val storyPush = StoryPush.from(appContext)
        if (storyPush.wantsPushes()) {
            NBScope.launch(Dispatchers.IO) {
                val token = firebaseToken() ?: return@launch
                // PushMessaging.kt: in its turn, so a sign out's forget goes after it (NotificationDevice.inTurn), and
                // registerToken sends nothing once the account has signed out.
                device.inTurn { storyPush.registerToken(token) }
                device.reportNow()
            }
        } else {
            forgetDevice(appContext)
            device.report()
        }
    }

    /**
     * The token the device report sends (NotificationDevice.kt): Firebase's while this device wants pushes, empty when
     * it receives none, and null when Firebase can't say now, which holds the report back rather than drop the token
     * the server has.
     */
    suspend fun currentToken(context: Context): String? {
        val appContext = context.applicationContext
        if (!isAvailable(appContext) || !StoryPush.from(appContext).wantsPushes()) return ""
        return withTimeoutOrNull(TOKEN_DEADLINE_MILLIS) { firebaseToken() }
    }

    // PushMessaging.kt: Firebase's token for this install, made if it has none yet, or null when Firebase fails to.
    private suspend fun firebaseToken(): String? =
        suspendCancellableCoroutine { continuation ->
            FirebaseMessaging
                .getInstance()
                .token
                .addOnSuccessListener { token -> if (continuation.isActive) continuation.resume(token) }
                .addOnFailureListener { if (continuation.isActive) continuation.resume(null) }
        }

    /** PrefsRepo.kt calls this on sign-out, before it clears the stored token. */
    @JvmStatic
    fun forgetDevice(context: Context) {
        val appContext = context.applicationContext
        if (!isAvailable(appContext)) return
        val storyPush = StoryPush.from(appContext)
        if (!storyPush.hasRegisteredToken()) return
        // The server drops the token the first time Firebase reports it unregistered (apps/notifications/models.py).
        FirebaseMessaging.getInstance().deleteToken()
        storyPush.clearRegisteredToken()
    }
}
