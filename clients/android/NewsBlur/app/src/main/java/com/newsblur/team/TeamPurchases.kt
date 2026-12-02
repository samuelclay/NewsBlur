package com.newsblur.team

import com.google.gson.JsonObject
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * TeamPurchases.kt: buying a team plan in the store, the premium screen's "For teams" row (SubscriptionActivity.kt in
 * the Play build). The store is reached through TeamStore (PlayTeamStore.kt on Google Play) and the server through
 * TeamPurchaseServer, so every branch runs in a unit test with stand-ins.
 *
 * A purchase is bought only after the server says this account may buy one (POST /team/play_purchase, which answers
 * with the obfuscated account id the store keeps on the subscription), then sent to the server, which reads it from
 * Google before it starts anything (POST /profile/save_android_receipt, apps/team/play_billing.py). The store's
 * record of the purchase is finished (acknowledged) only once the server has applied it: with no answer, or a "verify
 * later", it stays unfinished and is sent again, from Try again, at every feed list load and when the premium screen
 * opens, and every buy and switch button stays off while it waits. So a purchase is never lost and never bought twice.
 * One the server says belongs to another NewsBlur account stays unfinished too, for that account to send.
 *
 * A purchase the server refuses for good started nothing, so it is never finished: Google Play refunds and revokes a
 * purchase nobody acknowledges within three days. Its token is remembered (TeamRefusals, kept with the account's
 * preferences, so it outlasts a restart), and it is never sent again while Play still lists it.
 */
class TeamPurchases(
    private val store: TeamStore,
    private val server: TeamPurchaseServer,
    private val scope: CoroutineScope,
    private val account: () -> String?,
    private val refusals: TeamRefusals,
    private val listener: Listener,
) {
    interface Listener {
        /** Something the row draws changed. */
        fun changed()

        /** The server applied a purchase and answered with the account's profile; pressedHere for a Start a team press. */
        fun applied(
            profile: JsonObject,
            pressedHere: Boolean,
        )
    }

    enum class Step { IDLE, CHECKING, BUYING, CONFIRMING }

    /** What the row says after a press. plan is the card it is said under, or null for the whole row. */
    sealed interface Note {
        val plan: String?

        /**
         * The server's words, or null for the app's own "That didn't work". refunds: the purchase was refused for good
         * and is left for Google Play to refund, which is said too.
         */
        data class Refused(
            override val plan: String?,
            val message: String?,
            val refunds: Boolean = false,
        ) : Note

        /** Google Play still holds a purchase of this plan that was refused for good, until it refunds it. */
        data class Refunding(
            override val plan: String?,
        ) : Note

        /** This store account already has the plan, which was sent to the server again. */
        data class AlreadyOwned(
            override val plan: String?,
        ) : Note

        data class Pending(
            override val plan: String?,
        ) : Note

        data class Failed(
            override val plan: String?,
        ) : Note

        /** A purchase the store made and the server hasn't confirmed yet. */
        data object Waiting : Note {
            override val plan: String? = null
        }
    }

    var step = Step.IDLE
        private set

    /** The plan of the press under way, whose card says so. */
    var buying: String? = null
        private set
    var products: TeamStoreProducts? = null
        private set
    var note: Note? = null
        private set

    /** The team purchases this store account holds, as last read, for a switch and for what the cards offer. */
    var held: List<TeamStorePurchase> = emptyList()
        private set
    var ownPlan: TeamStoreOwnPlan? = null
        private set

    /** The purchase the server hasn't confirmed, which every buy button waits on. */
    var waiting: TeamStorePurchase? = null
        private set

    private val sending = mutableSetOf<String>()
    private val otherAccount = mutableMapOf<String, String?>()

    /** Whether a buy or switch button may be pressed: not while one is under way or a purchase waits for the server. */
    val canBuy: Boolean get() = step == Step.IDLE && waiting == null && sending.isEmpty()

    /** Reads the products and what this store account holds; a store that doesn't answer in time can't be reached. */
    fun load() {
        products = null
        listener.changed()
        scope.launch {
            products = withTimeoutOrNull(STORE_TIMEOUT_MILLIS) { store.products() } ?: TeamStoreProducts.Unreachable
            ownPlan = store.ownPlan()
            store.purchases()?.let { held = it }
            listener.changed()
        }
    }

    /**
     * Buys a plan: the server is asked first, then the store sells it with the account id the server gave. replacing
     * is the subscription it takes the place of, the team's own for a switch or a plan of the account's own.
     */
    fun buy(
        plan: String,
        replacing: TeamStoreReplacement? = null,
    ) {
        if (!canBuy) return
        step = Step.CHECKING
        buying = plan
        note = null
        listener.changed()
        scope.launch {
            val check = server.check()
            val accountId =
                check.body
                    ?.get("obfuscated_account_id")
                    ?.takeIf { it.isJsonPrimitive }
                    ?.asString
                    ?.takeIf { check.ok }
            if (accountId == null) {
                finish(Note.Refused(plan, check.message?.takeIf { check.code != null && it.isNotBlank() }))
                return@launch
            }
            step = Step.BUYING
            listener.changed()
            when (val result = store.buy(plan, accountId, replacing)) {
                is TeamStoreResult.Purchased -> send(result.purchase, pressedHere = true, plan = plan)
                TeamStoreResult.Pending -> finish(Note.Pending(plan))
                TeamStoreResult.Cancelled -> finish(null)
                TeamStoreResult.Failed -> finish(Note.Failed(plan))
                TeamStoreResult.NotForSale -> {
                    products = TeamStoreProducts.NotForSale
                    finish(null)
                }
                // TeamPurchases.kt: Play sells a plan once while this store account holds it, a purchase being refunded
                // included; one that isn't being refunded is sent to the server again.
                TeamStoreResult.AlreadyOwned -> {
                    val refused = refusals.refused()
                    val refunding = store.purchases().orEmpty().any { it.plan == plan && it.token in refused }
                    finish(if (refunding) Note.Refunding(plan) else Note.AlreadyOwned(plan))
                    if (!refunding) resume()
                }
            }
        }
    }

    /** Sends the purchase waiting for the server again. */
    fun tryAgain() {
        val purchase = waiting ?: return
        scope.launch { send(purchase, pressedHere = false, plan = null) }
    }

    /**
     * Sends every team purchase this store account holds that isn't finished (a feed list load, the premium screen
     * opening, a purchase the store finished later, such as one it held for approval). Sent again, a purchase never
     * opens the team dialog.
     */
    fun resume() {
        scope.launch {
            val purchases = store.purchases() ?: return@launch
            held = purchases
            val refused = forgetRefunded(purchases)
            for (purchase in purchases) {
                if (purchase.acknowledged || purchase.pending || purchase.plan == null || purchase.token in refused) continue
                if (otherAccount.containsKey(purchase.token) && otherAccount[purchase.token] == account()) continue
                send(purchase, pressedHere = false, plan = null)
            }
            listener.changed()
        }
    }

    /**
     * Restore: an account on no team sends the team subscriptions this store account holds, finished or not, so a
     * plan bought on another device or before a reinstall comes back here.
     */
    fun restore(viewer: TeamPlanViewer) {
        if (viewer.onTeam) {
            resume()
            return
        }
        scope.launch {
            val purchases = store.purchases() ?: return@launch
            held = purchases
            val refused = forgetRefunded(purchases)
            for (purchase in purchases) {
                if (purchase.pending || purchase.plan == null || purchase.token in refused) continue
                if (otherAccount.containsKey(purchase.token) && otherAccount[purchase.token] == account()) continue
                send(purchase, pressedHere = false, plan = null)
            }
            listener.changed()
        }
    }

    // TeamPurchases.kt: a refused purchase Play no longer lists was refunded, so its token needn't be kept.
    private fun forgetRefunded(purchases: List<TeamStorePurchase>): Set<String> {
        val listed = purchases.map { it.token }.toSet()
        val refused = refusals.refused()
        val kept = refused.filter { it in listed }.toSet()
        if (kept != refused) refusals.remember(kept)
        return kept
    }

    private suspend fun send(
        purchase: TeamStorePurchase,
        pressedHere: Boolean,
        plan: String?,
    ) {
        if (!sending.add(purchase.token)) return
        if (pressedHere) step = Step.CONFIRMING
        listener.changed()
        val answer = server.send(purchase)
        sending.remove(purchase.token)
        when (verdict(answer)) {
            Verdict.APPLIED -> {
                if (!purchase.acknowledged) store.acknowledge(purchase)
                if (waiting?.token == purchase.token) waiting = null
                if (pressedHere) {
                    step = Step.IDLE
                    buying = null
                }
                answer.body?.let { listener.applied(it, pressedHere) }
                listener.changed()
            }
            Verdict.REFUSED -> {
                // TeamPurchases.kt: the purchase started nothing, so it is left unfinished for Google Play to refund,
                // and never sent again. One the server reads as ended has nothing left to refund.
                refusals.remember(refusals.refused() + purchase.token)
                if (waiting?.token == purchase.token) waiting = null
                val refunds = !purchase.acknowledged && answer.reason != "ended"
                settle(pressedHere, Note.Refused(plan, answer.message, refunds), shown = true)
            }
            Verdict.OTHER_ACCOUNT -> {
                otherAccount[purchase.token] = account()
                if (waiting?.token == purchase.token) waiting = null
                settle(pressedHere, Note.Refused(plan, answer.message))
            }
            Verdict.LATER -> {
                waiting = purchase
                settle(pressedHere, Note.Waiting)
            }
        }
    }

    // TeamPurchases.kt: what a purchase sent again says shows only when it answers what the row says now (a waiting
    // purchase), or always, for a refusal that refunds it.
    private fun settle(
        pressedHere: Boolean,
        said: Note,
        shown: Boolean = false,
    ) {
        if (pressedHere) {
            step = Step.IDLE
            buying = null
        }
        if (pressedHere || shown || said is Note.Waiting || note is Note.Waiting) note = said
        listener.changed()
    }

    private fun finish(said: Note?) {
        step = Step.IDLE
        buying = null
        note = said
        listener.changed()
    }

    enum class Verdict { APPLIED, REFUSED, OTHER_ACCOUNT, LATER }

    companion object {
        // TeamPurchases.kt: how long the store has to say what it sells before the row says it can't be reached.
        const val STORE_TIMEOUT_MILLIS = 20_000L

        /**
         * What the server's answer to a purchase means (apps/profile/views.py save_android_receipt): applied, with the
         * account's profile; refused for good (ended, on_team, comped, not_verified, unknown_product), which the server
         * tells NewsBlur of and which Google Play refunds; refused because
         * the purchase belongs to another NewsBlur account; or to be sent again, for "verify later" and no answer.
         */
        fun verdict(answer: TeamApi.Answer): Verdict =
            when {
                answer.code == null || answer.reason == "verify_later" -> Verdict.LATER
                answer.ok -> Verdict.APPLIED
                answer.reason == "other_account" -> Verdict.OTHER_ACCOUNT
                else -> Verdict.REFUSED
            }
    }
}

/**
 * The tokens of purchases the server refused for good (TeamPurchases.kt), kept with the account's preferences
 * (PrefsRepo.kt), so they outlast a restart and go with a sign out.
 */
interface TeamRefusals {
    fun refused(): Set<String>

    fun remember(tokens: Set<String>)
}

/** The store as TeamPurchases.kt uses it (PlayTeamStore.kt on Google Play). */
interface TeamStore {
    /** The two team plans as the store sells them. */
    suspend fun products(): TeamStoreProducts

    /** Sells a plan, with the server's account id, replacing another subscription when one is named. */
    suspend fun buy(
        plan: String,
        accountId: String,
        replacing: TeamStoreReplacement?,
    ): TeamStoreResult

    /** The team plan purchases this store account holds, or null when the store can't be asked. */
    suspend fun purchases(): List<TeamStorePurchase>?

    /** Finishes the store's record of a purchase; false when the store didn't take it, so it is done next time. */
    suspend fun acknowledge(purchase: TeamStorePurchase): Boolean

    /** The plan of the account's own this store account pays for, or null. */
    suspend fun ownPlan(): TeamStoreOwnPlan?
}

sealed interface TeamStoreProducts {
    /** The monthly price of each plan as the store words it, in the reader's currency. */
    data class Found(
        val prices: Map<String, String>,
    ) : TeamStoreProducts

    /** The store has no such products: the plans aren't for sale here yet. */
    data object NotForSale : TeamStoreProducts

    data object Unreachable : TeamStoreProducts
}

data class TeamStorePurchase(
    val token: String,
    val productId: String,
    val orderId: String?,
    val acknowledged: Boolean,
    // TeamPurchases.kt: a purchase the store holds until it is paid or approved, which is not sent yet.
    val pending: Boolean = false,
) {
    val plan: String? get() = TeamPlans.planOfProduct(productId)
}

/** A subscription a purchase takes the place of: at once and prorated, or when the paid month ends. */
data class TeamStoreReplacement(
    val token: String,
    val atOnce: Boolean,
)

data class TeamStoreOwnPlan(
    val token: String,
    val renews: Boolean,
)

sealed interface TeamStoreResult {
    data class Purchased(
        val purchase: TeamStorePurchase,
    ) : TeamStoreResult

    data object Pending : TeamStoreResult

    data object Cancelled : TeamStoreResult

    data object Failed : TeamStoreResult

    data object NotForSale : TeamStoreResult

    /** The store account already has this plan, so the store sold nothing. */
    data object AlreadyOwned : TeamStoreResult
}

/** The two requests a purchase makes of the server. */
interface TeamPurchaseServer {
    /** POST /team/play_purchase: whether this account may buy a team plan, with the account id to buy it with. */
    suspend fun check(): TeamApi.Answer

    /** POST /profile/save_android_receipt with the purchase token, which the server reads from Google. */
    suspend fun send(purchase: TeamStorePurchase): TeamApi.Answer
}

/** TeamPurchases.kt: the server as the app reaches it. */
class TeamPurchaseServerApi(
    private val teamApi: TeamApi,
) : TeamPurchaseServer {
    override suspend fun check(): TeamApi.Answer = teamApi.send(TeamRequests.playPurchase())

    override suspend fun send(purchase: TeamStorePurchase): TeamApi.Answer = teamApi.send(TeamRequests.savePlayPurchase(purchase))
}
