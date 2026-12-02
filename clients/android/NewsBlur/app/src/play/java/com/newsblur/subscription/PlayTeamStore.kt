package com.newsblur.subscription

import android.app.Activity
import android.content.Context
import com.android.billingclient.api.AcknowledgePurchaseParams
import com.android.billingclient.api.BillingClient
import com.android.billingclient.api.BillingClientStateListener
import com.android.billingclient.api.BillingFlowParams
import com.android.billingclient.api.BillingFlowParams.SubscriptionUpdateParams.ReplacementMode
import com.android.billingclient.api.BillingResult
import com.android.billingclient.api.PendingPurchasesParams
import com.android.billingclient.api.ProductDetails
import com.android.billingclient.api.Purchase
import com.android.billingclient.api.PurchasesUpdatedListener
import com.android.billingclient.api.QueryProductDetailsParams
import com.android.billingclient.api.QueryPurchasesParams
import com.newsblur.team.TeamPlans
import com.newsblur.team.TeamStore
import com.newsblur.team.TeamStoreOwnPlan
import com.newsblur.team.TeamStoreProducts
import com.newsblur.team.TeamStorePurchase
import com.newsblur.team.TeamStoreReplacement
import com.newsblur.team.TeamStoreResult
import com.newsblur.util.AppConstants
import com.newsblur.util.Log
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withContext
import java.lang.ref.WeakReference
import kotlin.coroutines.resume

/**
 * PlayTeamStore.kt: Google Play as TeamPurchases.kt buys the team plans (apps/team/play_billing.py
 * PLAY_TEAM_PRODUCTS), with a billing client of its own. A purchase is bought with the obfuscated account id the server
 * gave, which Google keeps on the subscription and which names the NewsBlur account it is for. The flow is shown on the
 * activity attached last (the premium screen). Play tells this client of purchases it finishes later, such as one it
 * held until it was paid, and those go to onUpdate to be sent.
 */
class PlayTeamStore(
    context: Context,
    private val onUpdate: () -> Unit,
) : TeamStore {
    private var activity: WeakReference<Activity>? = null
    private var waiting: CompletableDeferred<TeamStoreResult>? = null
    private var details: Map<String, ProductDetails> = emptyMap()

    private val listener =
        PurchasesUpdatedListener { result, purchases ->
            val asked = waiting
            waiting = null
            val bought = purchases.orEmpty().firstOrNull { it.isTeamPurchase() }
            when {
                asked == null -> if (result.responseCode == BillingClient.BillingResponseCode.OK) onUpdate()
                result.responseCode == BillingClient.BillingResponseCode.USER_CANCELED -> asked.complete(TeamStoreResult.Cancelled)
                result.responseCode == BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED -> asked.complete(TeamStoreResult.AlreadyOwned)
                result.responseCode != BillingClient.BillingResponseCode.OK || bought == null -> {
                    Log.d(this, "team purchase not made: ${result.responseCode} ${result.debugMessage}")
                    asked.complete(TeamStoreResult.Failed)
                }
                bought.purchaseState == Purchase.PurchaseState.PENDING -> asked.complete(TeamStoreResult.Pending)
                else -> asked.complete(TeamStoreResult.Purchased(bought.toTeamPurchase()))
            }
        }

    private val client: BillingClient =
        BillingClient
            .newBuilder(context.applicationContext)
            .setListener(listener)
            .enablePendingPurchases(
                PendingPurchasesParams
                    .newBuilder()
                    .enableOneTimeProducts()
                    .enablePrepaidPlans()
                    .build(),
            ).build()

    /** The activity Play's purchase sheet opens over, or null when the screen that asked went away. */
    fun attach(activity: Activity?) {
        this.activity = activity?.let { WeakReference(it) }
    }

    private suspend fun connected(): Boolean {
        if (client.isReady) return true
        return suspendCancellableCoroutine { continuation ->
            client.startConnection(
                object : BillingClientStateListener {
                    override fun onBillingSetupFinished(result: BillingResult) {
                        if (continuation.isActive) continuation.resume(result.responseCode == BillingClient.BillingResponseCode.OK)
                    }

                    override fun onBillingServiceDisconnected() {
                        if (continuation.isActive) continuation.resume(false)
                    }
                },
            )
        }
    }

    override suspend fun products(): TeamStoreProducts {
        if (!connected()) return TeamStoreProducts.Unreachable
        val params =
            QueryProductDetailsParams
                .newBuilder()
                .setProductList(
                    TeamPlans.PLAY_PRODUCTS.values.map {
                        QueryProductDetailsParams.Product
                            .newBuilder()
                            .setProductId(it)
                            .setProductType(BillingClient.ProductType.SUBS)
                            .build()
                    },
                ).build()
        val (result, found) =
            suspendCancellableCoroutine { continuation ->
                client.queryProductDetailsAsync(params) { result, answer ->
                    if (continuation.isActive) continuation.resume(result to answer.productDetailsList)
                }
            }
        if (result.responseCode != BillingClient.BillingResponseCode.OK) return TeamStoreProducts.Unreachable
        // PlayTeamStore.kt: a product Play doesn't sell is left out of the list, so none at all is not for sale yet.
        details = found.filter { it.productId in TeamPlans.PLAY_PRODUCTS.values }.associateBy { it.productId }
        val prices =
            TeamPlans.PLAY_PRODUCTS
                .mapNotNull { (plan, productId) -> monthly(details[productId])?.let { plan to it } }
                .toMap()
        return if (prices.isEmpty()) TeamStoreProducts.NotForSale else TeamStoreProducts.Found(prices)
    }

    private fun monthly(product: ProductDetails?): String? {
        val phase =
            product
                ?.subscriptionOfferDetails
                ?.firstOrNull()
                ?.pricingPhases
                ?.pricingPhaseList
                ?.firstOrNull() ?: return null
        return phase.formattedPrice
    }

    override suspend fun buy(
        plan: String,
        accountId: String,
        replacing: TeamStoreReplacement?,
    ): TeamStoreResult {
        val shown = activity?.get() ?: return TeamStoreResult.Failed
        val productId = TeamPlans.PLAY_PRODUCTS[plan] ?: return TeamStoreResult.NotForSale
        if (details[productId] == null && products() !is TeamStoreProducts.Found) return TeamStoreResult.NotForSale
        val product = details[productId] ?: return TeamStoreResult.NotForSale
        val offer = product.subscriptionOfferDetails?.firstOrNull() ?: return TeamStoreResult.NotForSale
        val builder =
            BillingFlowParams
                .newBuilder()
                .setProductDetailsParamsList(
                    listOf(
                        BillingFlowParams.ProductDetailsParams
                            .newBuilder()
                            .setProductDetails(product)
                            .setOfferToken(offer.offerToken)
                            .build(),
                    ),
                ).setObfuscatedAccountId(accountId)
        replacing?.let {
            builder.setSubscriptionUpdateParams(
                BillingFlowParams.SubscriptionUpdateParams
                    .newBuilder()
                    .setOldPurchaseToken(it.token)
                    .setSubscriptionReplacementMode(if (it.atOnce) ReplacementMode.CHARGE_PRORATED_PRICE else ReplacementMode.DEFERRED)
                    .build(),
            )
        }
        val asked = CompletableDeferred<TeamStoreResult>()
        waiting = asked
        val launched = withContext(Dispatchers.Main) { client.launchBillingFlow(shown, builder.build()) }
        if (launched.responseCode != BillingClient.BillingResponseCode.OK) {
            waiting = null
            return when (launched.responseCode) {
                BillingClient.BillingResponseCode.USER_CANCELED -> TeamStoreResult.Cancelled
                BillingClient.BillingResponseCode.ITEM_UNAVAILABLE -> TeamStoreResult.NotForSale
                BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED -> TeamStoreResult.AlreadyOwned
                else -> TeamStoreResult.Failed
            }
        }
        return asked.await()
    }

    override suspend fun purchases(): List<TeamStorePurchase>? =
        subscriptions()?.filter { it.isTeamPurchase() }?.map { it.toTeamPurchase() }

    private suspend fun subscriptions(): List<Purchase>? {
        if (!connected()) return null
        return suspendCancellableCoroutine { continuation ->
            client.queryPurchasesAsync(
                QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.SUBS).build(),
            ) { result, purchases ->
                if (continuation.isActive) {
                    continuation.resume(purchases.takeIf { result.responseCode == BillingClient.BillingResponseCode.OK })
                }
            }
        }
    }

    override suspend fun acknowledge(purchase: TeamStorePurchase): Boolean {
        if (!connected()) return false
        return suspendCancellableCoroutine { continuation ->
            client.acknowledgePurchase(AcknowledgePurchaseParams.newBuilder().setPurchaseToken(purchase.token).build()) { result ->
                if (continuation.isActive) continuation.resume(result.responseCode == BillingClient.BillingResponseCode.OK)
            }
        }
    }

    override suspend fun ownPlan(): TeamStoreOwnPlan? =
        subscriptions()
            ?.firstOrNull { purchase ->
                purchase.products.any { it in OWN_PRODUCTS } &&
                    purchase.purchaseState == Purchase.PurchaseState.PURCHASED
            }?.let { TeamStoreOwnPlan(it.purchaseToken, it.isAutoRenewing) }

    private fun Purchase.isTeamPurchase(): Boolean = products.any { it in TeamPlans.PLAY_PRODUCTS.values }

    private fun Purchase.toTeamPurchase(): TeamStorePurchase =
        TeamStorePurchase(
            token = purchaseToken,
            productId = products.first { it in TeamPlans.PLAY_PRODUCTS.values },
            orderId = orderId,
            acknowledged = isAcknowledged,
            pending = purchaseState != Purchase.PurchaseState.PURCHASED,
        )

    private companion object {
        // PlayTeamStore.kt: the plans of one's own sold on Google Play, which a team purchase replaces, prorated.
        val OWN_PRODUCTS =
            setOf(
                AppConstants.PREMIUM_SUB_ID,
                AppConstants.PREMIUM_ARCHIVE_SUB_ID,
                AppConstants.PREMIUM_ARCHIVE_EXTRA_SUB_ID,
                AppConstants.PREMIUM_PRO_SUB_ID,
            )
    }
}
