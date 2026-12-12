package com.newsblur.relevance

import android.content.Context
import androidx.annotation.VisibleForTesting
import com.google.gson.JsonObject
import com.newsblur.network.UserApi
import com.newsblur.preference.PrefsRepo
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicInteger

/**
 * RelevanceIntroPreference.kt: whether the first run card of a list in relevance order was put away (Got it or its
 * close), kept in the account's preferences as the web keeps it (relevance_intro_dismissed, which
 * NEWSBLUR.assets.preference posts to /profile/set_preference), so a card put away on the web stays away in the app and
 * the other way round. Each feed list load brings the account's value (SyncService.kt accountLoaded). Got it keeps it at
 * once and posts it. A dismissal kept only on this device, from before the account kept it or from a post that didn't
 * go through, is posted with the next feed list load and then forgotten.
 */
object RelevanceIntroPreference {
    // RelevanceIntroPreference.kt: the account preference's name, the web's.
    const val KEY = "relevance_intro_dismissed"

    // RelevanceIntroPreference.kt: the account's value as the last feed list load or a Got it here left it.
    private const val ACCOUNT = "relevance_intro_dismissed_account"

    // RelevanceIntroPreference.kt: a dismissal on this device the account doesn't hold yet. The device kept the card's
    // dismissal under the preference's own name before the account kept it, so one kept then is sent the same way.
    private const val DEVICE = KEY

    // RelevanceIntroPreference.kt: feed list requests started in this run of the app, numbered, and the number of the
    // latest one started when a dismissal was last saved: an answer to a request started by then is older than it.
    private val feedListsAsked = AtomicInteger()

    @Volatile
    private var savedAt = 0

    // RelevanceIntroPreference.kt: held while a feed list answer is checked against savedAt and written, and while a
    // saved dismissal is written (sent), so a dismissal saved meanwhile can't fall between the check and the write.
    // Never held across a request.
    private val written = Any()

    /** Run between accountLoaded's check and its write, with the lock held: only Test_RelevanceLearned.kt sets it. */
    @VisibleForTesting
    @Volatile
    internal var betweenCheckAndWrite: (() -> Unit)? = null

    /** A feed list request starts (SyncService.kt): its number, which accountLoaded is given with its answer. */
    fun feedListAsked(): Int = feedListsAsked.incrementAndGet()

    /** Whether the card stays away: put away on the account, or on this device and not sent yet. */
    fun dismissed(prefs: PrefsRepo): Boolean = prefs.getBoolean(ACCOUNT, false) || prefs.getBoolean(DEVICE, false)

    /**
     * Got it or the card's close: the card goes away at once and the account's preference is posted (send, the key and
     * its value), in scope, which outlives the screen. A post that doesn't go through stays on this device for the
     * next feed list load.
     */
    fun dismiss(
        prefs: PrefsRepo,
        scope: CoroutineScope,
        send: suspend (String, String) -> Boolean,
    ) {
        prefs.putBoolean(DEVICE, true)
        scope.launch {
            if (send(KEY, true.toString())) sent(prefs)
        }
    }

    /**
     * A feed list load brought the account's preferences, for request number asked (feedListAsked): the account's value
     * is kept, unless the request was started before a dismissal was saved here and says the card is back, since that
     * answer is older than the dismissal; a request started after it decides. A dismissal on this device the account
     * doesn't hold yet is posted once, then forgotten.
     */
    suspend fun accountLoaded(
        prefs: PrefsRepo,
        preferences: JsonObject?,
        asked: Int,
        send: suspend (String, String) -> Boolean,
    ) {
        val onAccount = accountValue(preferences)
        synchronized(written) {
            if (onAccount || asked > savedAt) {
                betweenCheckAndWrite?.invoke()
                prefs.putBoolean(ACCOUNT, onAccount)
            }
        }
        if (!prefs.getBoolean(DEVICE, false)) return
        if (onAccount || send(KEY, true.toString())) sent(prefs)
    }

    /** The account's value: true, or "true" as /profile/set_preference keeps what it was sent; anything else is not. */
    fun accountValue(preferences: JsonObject?): Boolean {
        val value = preferences?.get(KEY)?.takeIf { it.isJsonPrimitive }?.asJsonPrimitive ?: return false
        return (value.isBoolean && value.asBoolean) || (value.isString && value.asString == true.toString())
    }

    private fun sent(prefs: PrefsRepo) {
        synchronized(written) {
            savedAt = feedListsAsked.get()
            prefs.putBoolean(ACCOUNT, true)
            prefs.putBoolean(DEVICE, false)
        }
    }

    /** The account's preferences request, for a screen that doesn't hold one (database/StoryViewAdapter.kt). */
    fun userApi(context: Context): UserApi = EntryPointAccessors.fromApplication(context.applicationContext, Requests::class.java).userApi()

    @EntryPoint
    @InstallIn(SingletonComponent::class)
    interface Requests {
        fun userApi(): UserApi
    }
}
