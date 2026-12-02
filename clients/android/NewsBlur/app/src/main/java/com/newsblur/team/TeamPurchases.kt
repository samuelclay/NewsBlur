package com.newsblur.team

import com.google.gson.JsonObject
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

/**
 * TeamPurchases.kt: buying a team plan in the store, the premium screen's "For teams" row (SubscriptionActivity.kt in
 * the Play build). The store is reached through TeamStore (PlayTeamStore.kt on Google Play) and the server through
 * TeamPurchaseServer, so every branch runs in a unit test with stand-ins.
 *
 * A purchase is bought only after the server says this account may buy one (POST /team/play_purchase, which answers
 * with the obfuscated account id of this account on this server), and with that id, which Google keeps on the
 * subscription. The id is the server's keyed hash of the account (apps/team/play_billing.py play_account_id), so it
 * names one account on one server, and a purchase is only ever sent for the account and server whose id it carries
 * (TeamPurchaseLedger.accountId). The server reads it from Google before it starts anything (POST
 * /profile/save_android_receipt).
 *
 * Each purchase token has one send at a time: whoever starts sending it (a press, a feed list load, Try again) does the
 * work, anyone else asking meanwhile joins that send, and a press that joins still finishes as a press. A purchase the
 * server applied is acknowledged; when Google Play doesn't take the acknowledgement, the token is remembered and only
 * the acknowledgement is tried again (at every feed list load and when the premium screen opens), never the purchase,
 * so the server is told once. With no answer, or a "verify later", the purchase stays unfinished and is sent again,
 * and every buy and switch button stays off while it waits.
 *
 * A purchase the server refuses for good started nothing, so it is never finished: Google Play refunds and revokes a
 * purchase nobody acknowledges within three days. Its token is remembered, and it is never sent again while Play still
 * lists it. What is remembered is kept with the account's preferences (PrefsRepo.kt), so it outlasts a restart.
 */
class TeamPurchases(
    private val store: TeamStore,
    private val server: TeamPurchaseServer,
    private val scope: CoroutineScope,
    private val ledger: TeamPurchaseLedger,
    private val listener: Listener,
) {
    interface Listener {
        /** Something the row draws changed. */
        fun changed()

        /** The server applied a purchase and answered with the account's profile: once for each purchase. */
        fun applied(profile: JsonObject)

        /** The purchase a press made was applied, whoever sent it, with the account's profile. */
        fun pressApplied(profile: JsonObject)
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

        /** The store couldn't say which subscriptions it holds, so it wasn't asked to sell anything. */
        data class StoreUnknown(
            override val plan: String?,
        ) : Note

        /** A switch needs the team's subscription, which this store account doesn't hold for this NewsBlur account. */
        data class SwitchElsewhere(
            override val plan: String?,
        ) : Note

        /**
         * This Google account also pays for a plan of one's own the server says is another NewsBlur account's, which the
         * team plan is bought beside and leaves as it is. Said before Google Play opens.
         */
        data class OwnPlanKept(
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

    /** A switch between the two team plans: the plan the team is on, and whether the new one starts at once. */
    data class Switch(
        val from: String,
        val atOnce: Boolean,
    )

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
    var ownPlan: TeamStoreOwnLookup? = null
        private set

    /** The purchase the server hasn't confirmed, which every buy button waits on. */
    var waiting: TeamStorePurchase? = null
        private set

    // TeamPurchases.kt: each token's send, kept once it has a final answer so a press arriving later joins it.
    private val sends = mutableMapOf<String, CompletableDeferred<Outcome>>()

    private data class Outcome(
        val verdict: Verdict,
        val answer: TeamApi.Answer,
        val refunds: Boolean,
    )

    /** Whether a buy or switch button may be pressed: not while one is under way or a purchase waits for the server. */
    val canBuy: Boolean get() = step == Step.IDLE && waiting == null && sends.values.all { it.isCompleted }

    /** Whether the server applied a purchase that Google Play hasn't taken the acknowledgement of yet. */
    val acknowledgementOwed: Boolean get() = ledger.unacknowledged().isNotEmpty()

    /** This account's team subscription on this store account, which a switch replaces, or null. */
    fun teamPurchase(plan: String?): TeamStorePurchase? {
        val mine = ledger.accountId() ?: return null
        val refused = ledger.refused()
        return held.firstOrNull { it.plan == plan && it.accountId == mine && !it.pending && it.token !in refused }
    }

    /** The plan of the account's own that buying a team plan replaces, or null for none or one of another account. */
    fun ownPlanToReplace(): TeamStoreOwnPlan? = (ownPlan as? TeamStoreOwnLookup.Found)?.plan?.takeIf { ownedHere(it) }

    // TeamPurchases.kt: the existing plans of one's own are bought without an account id, so the card takes one without
    // an id as this account's, as the app's own plan sync does (SubscriptionManager.kt); one with another id isn't. The
    // purchase itself asks the server first (ownReplacement).
    private fun ownedHere(plan: TeamStoreOwnPlan): Boolean = plan.accountId == null || plan.accountId == ledger.accountId()

    private sealed interface OwnReplacement {
        data class Decided(
            val replacement: TeamStoreReplacement?,
        ) : OwnReplacement

        /** A plan of one's own the server says is another account's: nothing is replaced. */
        data object Elsewhere : OwnReplacement

        data class Unknown(
            val answer: TeamApi.Answer,
        ) : OwnReplacement
    }

    // TeamPurchases.kt: the plan of one's own a team purchase replaces. One with an account id is replaced only for that
    // account. One bought before plans carried an account id names none, so the server, which keeps each account's
    // Google Play purchases, is asked whether it is this account's (replace_token, apps/team/views.py play_purchase).
    // replace_token_owned false: it stays as it is and the team plan is bought beside it, since replacing it would end
    // another NewsBlur account's plan, and the card says so before Google Play opens. A server that doesn't say, as one
    // from before this question, leaves it taken as this account's, as before. A refusal or no answer stops the purchase.
    private suspend fun ownReplacement(): OwnReplacement {
        val plan = (ownPlan as? TeamStoreOwnLookup.Found)?.plan ?: return OwnReplacement.Decided(null)
        val replacement = TeamStoreReplacement(plan.token, atOnce = true)
        if (plan.accountId != null) return OwnReplacement.Decided(replacement.takeIf { plan.accountId == ledger.accountId() })
        val answer = server.check(replaceToken = plan.token)
        if (!answer.ok) return OwnReplacement.Unknown(answer)
        val owned =
            answer.body
                ?.get("replace_token_owned")
                ?.takeIf { it.isJsonPrimitive && it.asJsonPrimitive.isBoolean }
                ?.asBoolean
        return if (owned == false) OwnReplacement.Elsewhere else OwnReplacement.Decided(replacement)
    }

    /** Reads the products and what this store account holds; a store that doesn't answer in time can't be reached. */
    fun load() {
        products = null
        listener.changed()
        scope.launch {
            products = withTimeoutOrNull(STORE_TIMEOUT_MILLIS) { store.products() } ?: TeamStoreProducts.Unreachable
            ownPlan = store.ownPlan()
            store.purchases()?.let { purchases ->
                held = purchases
                // TeamPurchases.kt: whose purchases these are is known before the cards offer a switch.
                if (purchases.any { it.plan != null }) account()
            }
            listener.changed()
        }
    }

    /**
     * Buys a plan: the server is asked first, then the store sells it with the account id the server gave. A switch
     * replaces this account's team subscription; anything else replaces a plan of the account's own, prorated, once
     * the store has said whether it holds one.
     */
    fun buy(
        plan: String,
        switch: Switch? = null,
    ) {
        if (!canBuy) return
        step = Step.CHECKING
        buying = plan
        note = null
        listener.changed()
        scope.launch {
            val check = server.check()
            val accountId = accountIdOf(check)
            if (accountId == null) {
                finish(Note.Refused(plan, check.message?.takeIf { check.code != null && it.isNotBlank() }))
                return@launch
            }
            ledger.rememberAccountId(accountId)
            val replacing =
                if (switch != null) {
                    val purchases = store.purchases()
                    if (purchases == null) {
                        finish(Note.StoreUnknown(plan))
                        return@launch
                    }
                    held = purchases
                    val team = teamPurchase(switch.from)
                    if (team == null) {
                        finish(Note.SwitchElsewhere(plan))
                        return@launch
                    }
                    TeamStoreReplacement(team.token, switch.atOnce)
                } else {
                    // TeamPurchases.kt: a lookup that failed is not "no plan of one's own", which would charge for both.
                    val own = store.ownPlan()
                    ownPlan = own
                    if (own == TeamStoreOwnLookup.Failed) {
                        finish(Note.StoreUnknown(plan))
                        return@launch
                    }
                    when (val replacing = ownReplacement()) {
                        is OwnReplacement.Decided -> replacing.replacement
                        OwnReplacement.Elsewhere -> {
                            note = Note.OwnPlanKept(plan)
                            null
                        }
                        is OwnReplacement.Unknown -> {
                            finish(
                                Note.Refused(plan, replacing.answer.message?.takeIf { replacing.answer.code != null && it.isNotBlank() }),
                            )
                            return@launch
                        }
                    }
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
                    val refused = ledger.refused()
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
     * Sends every team purchase of this account that this store account holds and that isn't finished (a feed list
     * load, the premium screen opening, a purchase the store finished later, such as one it held for approval), and
     * tries again the acknowledgements Google Play didn't take. Sent again, a purchase never opens the team dialog.
     */
    fun resume() {
        scope.launch { sendHeld(includeFinished = false) }
    }

    /**
     * Restore: an account on no team sends this account's team subscriptions this store account holds, finished or
     * not, so a plan bought on another device or before a reinstall comes back here.
     */
    fun restore(viewer: TeamPlanViewer) {
        scope.launch { sendHeld(includeFinished = !viewer.onTeam) }
    }

    private suspend fun sendHeld(includeFinished: Boolean) {
        val purchases = store.purchases() ?: return
        held = purchases
        val refused = forgetRefunded(purchases)
        // TeamPurchases.kt: an applied purchase is only acknowledged again, even in the list read before it was.
        val owed = ledger.unacknowledged()
        acknowledgeOwed(purchases)
        val unsent =
            purchases.filter {
                (includeFinished || !it.acknowledged) && !it.pending && it.plan != null && it.token !in refused && it.token !in owed
            }
        if (unsent.isNotEmpty()) {
            // TeamPurchases.kt: only purchases made for this account on this server are this account's to send.
            val mine = account()
            for (purchase in unsent) {
                if (mine != null && purchase.accountId == mine) send(purchase, pressedHere = false, plan = null)
            }
        }
        listener.changed()
    }

    // TeamPurchases.kt: this account's id on this server, as remembered, or asked of the server once when unknown.
    private suspend fun account(): String? {
        ledger.accountId()?.let { return it }
        val id = accountIdOf(server.check()) ?: return null
        ledger.rememberAccountId(id)
        return id
    }

    private fun accountIdOf(check: TeamApi.Answer): String? =
        check.body
            ?.get("obfuscated_account_id")
            ?.takeIf { it.isJsonPrimitive }
            ?.asString
            ?.takeIf { check.ok && it.isNotBlank() }

    // TeamPurchases.kt: a refused purchase Play no longer lists was refunded, so its token needn't be kept.
    private fun forgetRefunded(purchases: List<TeamStorePurchase>): Set<String> {
        val listed = purchases.map { it.token }.toSet()
        val refused = ledger.refused()
        val kept = refused.filter { it in listed }.toSet()
        if (kept != refused) ledger.rememberRefused(kept)
        return kept
    }

    // TeamPurchases.kt: an applied purchase whose acknowledgement Google Play didn't take is acknowledged again,
    // without sending it to the server or telling the app again, until Play takes it or no longer lists it.
    private suspend fun acknowledgeOwed(purchases: List<TeamStorePurchase>) {
        val owed = ledger.unacknowledged()
        if (owed.isEmpty()) return
        val stillOwed =
            owed
                .filter { token ->
                    val purchase = purchases.firstOrNull { it.token == token } ?: return@filter false
                    !purchase.acknowledged && !store.acknowledge(purchase)
                }.toSet()
        if (stillOwed != owed) ledger.rememberUnacknowledged(stillOwed)
    }

    private suspend fun send(
        purchase: TeamStorePurchase,
        pressedHere: Boolean,
        plan: String?,
    ) {
        if (pressedHere) {
            step = Step.CONFIRMING
            listener.changed()
        }
        val outcome = sends[purchase.token]?.await() ?: deliver(purchase)
        if (!pressedHere) return
        step = Step.IDLE
        buying = null
        note =
            when (outcome.verdict) {
                Verdict.APPLIED -> null
                Verdict.REFUSED -> Note.Refused(plan, outcome.answer.message, outcome.refunds)
                Verdict.OTHER_ACCOUNT -> Note.Refused(plan, outcome.answer.message)
                Verdict.LATER -> Note.Waiting
            }
        if (outcome.verdict == Verdict.APPLIED) outcome.answer.body?.let { listener.pressApplied(it) }
        listener.changed()
    }

    // TeamPurchases.kt: the one send of a token, whose answer everyone asking for that token shares.
    private suspend fun deliver(purchase: TeamStorePurchase): Outcome {
        val shared = CompletableDeferred<Outcome>()
        sends[purchase.token] = shared
        listener.changed()
        val answer = server.send(purchase)
        val verdict = verdict(answer)
        var refunds = false
        when (verdict) {
            Verdict.APPLIED -> {
                if (waiting?.token == purchase.token) waiting = null
                if (!purchase.acknowledged && !store.acknowledge(purchase)) {
                    ledger.rememberUnacknowledged(ledger.unacknowledged() + purchase.token)
                }
                answer.body?.let { listener.applied(it) }
            }
            Verdict.REFUSED -> {
                // TeamPurchases.kt: the purchase started nothing, so it is left unfinished for Google Play to refund,
                // and never sent again. One the server reads as ended has nothing left to refund.
                ledger.rememberRefused(ledger.refused() + purchase.token)
                if (waiting?.token == purchase.token) waiting = null
                refunds = !purchase.acknowledged && answer.reason != "ended"
                note = Note.Refused(null, answer.message, refunds)
            }
            Verdict.OTHER_ACCOUNT -> {
                if (waiting?.token == purchase.token) waiting = null
                if (note == Note.Waiting) note = Note.Refused(null, answer.message)
            }
            Verdict.LATER -> {
                waiting = purchase
                if (note == null || note == Note.Waiting) note = Note.Waiting
            }
        }
        val outcome = Outcome(verdict, answer, refunds)
        // TeamPurchases.kt: a purchase to send again is free to be sent again; any other answer is final for it.
        if (verdict == Verdict.LATER) sends.remove(purchase.token)
        shared.complete(outcome)
        listener.changed()
        return outcome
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
         * tells NewsBlur of and which Google Play refunds; refused because the purchase belongs to another NewsBlur
         * account; or to be sent again, for "verify later" and no answer.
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
 * What TeamPurchases.kt remembers between runs, kept with the account's preferences (PrefsRepo.kt), so it outlasts a
 * restart and goes with a sign out: this account's id on this server, the tokens the server refused for good, and the
 * tokens the server applied whose acknowledgement Google Play hasn't taken.
 */
interface TeamPurchaseLedger {
    /** The obfuscated account id the server gave the signed in account, for the server the app uses now, or null. */
    fun accountId(): String?

    fun rememberAccountId(id: String)

    fun refused(): Set<String>

    fun rememberRefused(tokens: Set<String>)

    fun unacknowledged(): Set<String>

    fun rememberUnacknowledged(tokens: Set<String>)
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

    /** The plan of the account's own this store account pays for, none, or that the store couldn't be asked. */
    suspend fun ownPlan(): TeamStoreOwnLookup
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
    // TeamPurchases.kt: the obfuscated account id it was bought with, which names one account on one server.
    val accountId: String? = null,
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
    val accountId: String? = null,
)

sealed interface TeamStoreOwnLookup {
    data class Found(
        val plan: TeamStoreOwnPlan,
    ) : TeamStoreOwnLookup

    data object None : TeamStoreOwnLookup

    /** The store couldn't be asked, which says nothing about whether a plan of one's own renews. */
    data object Failed : TeamStoreOwnLookup
}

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
    /**
     * POST /team/play_purchase: whether this account may buy a team plan, with the account id to buy it with; with
     * replaceToken, also whether that plan of one's own is this account's.
     */
    suspend fun check(replaceToken: String? = null): TeamApi.Answer

    /** POST /profile/save_android_receipt with the purchase token, which the server reads from Google. */
    suspend fun send(purchase: TeamStorePurchase): TeamApi.Answer
}

/** TeamPurchases.kt: the server as the app reaches it. */
class TeamPurchaseServerApi(
    private val teamApi: TeamApi,
) : TeamPurchaseServer {
    override suspend fun check(replaceToken: String?): TeamApi.Answer = teamApi.send(TeamRequests.playPurchase(replaceToken))

    override suspend fun send(purchase: TeamStorePurchase): TeamApi.Answer = teamApi.send(TeamRequests.savePlayPurchase(purchase))
}
