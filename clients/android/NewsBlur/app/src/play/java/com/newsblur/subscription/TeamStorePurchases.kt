package com.newsblur.subscription

import android.app.Activity
import android.content.Context
import com.google.gson.JsonObject
import com.newsblur.network.APIConstants
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SyncServiceState
import com.newsblur.team.TeamApi
import com.newsblur.team.TeamPlanViewer
import com.newsblur.team.TeamPurchaseLedger
import com.newsblur.team.TeamPurchaseServerApi
import com.newsblur.team.TeamPurchases
import com.newsblur.util.FeedUtils
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

/**
 * TeamStorePurchases.kt: the one TeamPurchases.kt of the app process on Google Play, so a purchase the server hasn't
 * confirmed is sent again whatever screen is open: after every feed list load (SyncService.kt), which the app's launch
 * starts too, and when the premium screen opens (SubscriptionActivity.kt). A purchase the server applies brings its
 * answer's team fields into the app at once (PrefsRepo.kt) and reads the feed list again for the rest.
 */
object TeamStorePurchases {
    @EntryPoint
    @InstallIn(SingletonComponent::class)
    interface Dependencies {
        fun teamApi(): TeamApi

        fun prefsRepo(): PrefsRepo

        fun syncServiceState(): SyncServiceState
    }

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var purchases: TeamPurchases? = null
    private var store: PlayTeamStore? = null
    private val observers = mutableListOf<TeamPurchases.Listener>()

    /** The process's purchases; call on the main thread. */
    fun get(context: Context): TeamPurchases {
        purchases?.let { return it }
        val app = context.applicationContext
        val dependencies = EntryPointAccessors.fromApplication(app, Dependencies::class.java)
        val prefs = dependencies.prefsRepo()
        val playStore = PlayTeamStore.create(app) { scope.launch { purchases?.resume() } }
        val made =
            TeamPurchases(
                store = playStore,
                server = TeamPurchaseServerApi(dependencies.teamApi()),
                scope = scope,
                ledger = PrefsLedger(prefs),
                listener =
                    object : TeamPurchases.Listener {
                        override fun changed() {
                            observers.toList().forEach { it.changed() }
                        }

                        override fun applied(profile: JsonObject) {
                            prefs.setTeamPlanViewer(TeamPlanViewer.from(profile))
                            dependencies.syncServiceState().forceFeedsFolders()
                            FeedUtils.triggerSync(app)
                            observers.toList().forEach { it.applied(profile) }
                        }

                        override fun pressApplied(profile: JsonObject) {
                            observers.toList().forEach { it.pressApplied(profile) }
                        }
                    },
            )
        store = playStore
        purchases = made
        return made
    }

    /** The premium screen, shown while it is open: Play's sheet opens over it, and it hears of every change. */
    fun attach(
        activity: Activity,
        observer: TeamPurchases.Listener,
    ): TeamPurchases {
        val made = get(activity)
        store?.attach(activity)
        if (observer !in observers) observers += observer
        return made
    }

    fun detach(observer: TeamPurchases.Listener) {
        observers -= observer
        if (observers.isEmpty()) store?.attach(null)
    }

    /**
     * TeamPurchases.kt's memory in the account's preferences. The account id is kept with the server and account it was
     * given for (APIConstants.buildUrl names the server the app uses now), so it is never used for another.
     */
    private class PrefsLedger(
        private val prefs: PrefsRepo,
    ) : TeamPurchaseLedger {
        private fun owner(): String = APIConstants.buildUrl("") + "\n" + prefs.getUserId().orEmpty()

        override fun accountId(): String? = prefs.getTeamPlayAccount()?.takeIf { it.first == owner() }?.second

        override fun rememberAccountId(id: String) = prefs.setTeamPlayAccount(owner(), id)

        override fun refused(): Set<String> = prefs.getTeamRefusedPurchases()

        override fun rememberRefused(tokens: Set<String>) = prefs.setTeamRefusedPurchases(tokens)

        override fun unacknowledged(): Set<String> = prefs.getTeamUnacknowledgedPurchases()

        override fun rememberUnacknowledged(tokens: Set<String>) = prefs.setTeamUnacknowledgedPurchases(tokens)
    }

    /** A feed list loaded (SyncService.kt): any team purchase the server hasn't confirmed is sent again. */
    @JvmStatic
    fun feedListLoaded(context: Context) {
        val app = context.applicationContext
        scope.launch { get(app).resume() }
    }
}
