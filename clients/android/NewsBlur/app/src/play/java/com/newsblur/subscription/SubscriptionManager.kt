package com.newsblur.subscription

import android.app.Activity
import android.content.Context
import com.android.billingclient.api.AcknowledgePurchaseParams
import com.android.billingclient.api.AcknowledgePurchaseResponseListener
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
import com.newsblur.R
import com.newsblur.network.UserApi
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SyncServiceState
import com.newsblur.util.AppConstants
import com.newsblur.util.FeedUtils
import com.newsblur.util.Log
import com.newsblur.util.NBScope
import com.newsblur.util.executeAsyncTask
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.DateFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

interface SubscriptionManager {
    /**
     * Open connection to Play Store to retrieve
     * purchases and subscriptions.
     */
    fun startBillingConnection(listener: SubscriptionsListener? = null)

    /**
     * Generated subscription state by retrieve all available subscriptions
     * and checking whether the user has an active subscription.
     *
     * Subscriptions are configured via the Play Store console.
     */
    fun syncSubscriptionState()

    /**
     * Launch the billing flow overlay for a specific subscription.
     * @param activity Activity on which the billing overlay will be displayed.
     * @param productDetails Product details for the intended purchases.
     * @param offerDetails Offer details for subscription.
     */
    fun purchaseSubscription(
        activity: Activity,
        productDetails: ProductDetails,
        offerDetails: ProductDetails.SubscriptionOfferDetails,
    )

    /**
     * Sync subscription state between NewsBlur and Play Store.
     */
    suspend fun syncActiveSubscription(): Job

    /**
     * Notify backend of active Play Store subscription.
     */
    fun saveReceipt(purchase: Purchase)

    suspend fun hasActiveSubscription(): Boolean

    /**
     * SubscriptionManager.kt: whether this Google account's own NewsBlur subscription in Google Play renews, read
     * only, for the premium screen's team row (TeamPlansSection.kt): null when Play holds none or doesn't answer.
     */
    suspend fun activeSubscriptionRenews(): Boolean? = null
}

interface SubscriptionsListener {
    fun onActiveSubscription(
        renewalMessage: String?,
        isPremium: Boolean,
        isArchive: Boolean,
        isArchiveExtra: Boolean,
        isPro: Boolean,
    ) {}

    fun onAvailableSubscriptions(productDetails: List<ProductDetails>) {}

    fun onBillingConnectionReady() {}

    fun onBillingConnectionError(message: String? = null) {}
}

class SubscriptionManagerImpl(
    private val context: Context,
    private val userApi: UserApi,
    private val prefRepository: PrefsRepo,
    private val syncServiceState: SyncServiceState,
    private val scope: CoroutineScope = NBScope,
) : SubscriptionManager {
    private var listener: SubscriptionsListener? = null

    private val acknowledgePurchaseListener =
        AcknowledgePurchaseResponseListener { billingResult: BillingResult ->
            when (billingResult.responseCode) {
                BillingClient.BillingResponseCode.OK -> {
                    Log.d(this, "acknowledgePurchaseResponseListener OK")
                    scope.launch(Dispatchers.Default) {
                        syncActiveSubscription()
                    }
                }

                BillingClient.BillingResponseCode.BILLING_UNAVAILABLE -> {
                    // Billing API version is not supported for the type requested.
                    Log.d(this, "acknowledgePurchaseResponseListener BILLING_UNAVAILABLE")
                }

                BillingClient.BillingResponseCode.SERVICE_UNAVAILABLE -> {
                    // Network connection is down.
                    Log.d(this, "acknowledgePurchaseResponseListener SERVICE_UNAVAILABLE")
                }

                else -> {
                    // Handle any other error codes.
                    Log.d(this, "acknowledgePurchaseResponseListener ERROR - message: " + billingResult.debugMessage)
                }
            }
        }

    /**
     * Billing client listener triggered after every user purchase intent.
     */
    private val purchaseUpdateListener =
        PurchasesUpdatedListener { billingResult: BillingResult, purchases: List<Purchase>? ->
            if (billingResult.responseCode == BillingClient.BillingResponseCode.OK && purchases != null) {
                Log.d(this, "purchaseUpdateListener OK")
                for (purchase in purchases) {
                    handlePurchase(purchase)
                }
            } else if (billingResult.responseCode == BillingClient.BillingResponseCode.USER_CANCELED) {
                // Handle an error caused by a user cancelling the purchase flow.
                Log.d(this, "purchaseUpdateListener USER_CANCELLED")
            } else if (billingResult.responseCode == BillingClient.BillingResponseCode.BILLING_UNAVAILABLE) {
                // Billing API version is not supported for the type requested.
                Log.d(this, "purchaseUpdateListener BILLING_UNAVAILABLE")
            } else if (billingResult.responseCode == BillingClient.BillingResponseCode.SERVICE_UNAVAILABLE) {
                // Network connection is down.
                Log.d(this, "purchaseUpdateListener SERVICE_UNAVAILABLE")
            } else {
                // Handle any other error codes.
                Log.d(this, "purchaseUpdateListener ERROR - message: " + billingResult.debugMessage)
            }
        }

    private val billingClientStateListener: BillingClientStateListener =
        object : BillingClientStateListener {
            override fun onBillingSetupFinished(billingResult: BillingResult) {
                if (billingResult.responseCode == BillingClient.BillingResponseCode.OK) {
                    Log.d(this, "onBillingSetupFinished OK")
                    listener?.onBillingConnectionReady()
                } else {
                    listener?.onBillingConnectionError("Error connecting to Play Store.")
                }
            }

            override fun onBillingServiceDisconnected() {
                Log.d(this, "onBillingServiceDisconnected")
                // Try to restart the connection on the next request to
                // Google Play by calling the startConnection() method.
                listener?.onBillingConnectionError("Error connecting to Play Store.")
            }
        }

    private val billingClient: BillingClient =
        BillingClient
            .newBuilder(context)
            .setListener(purchaseUpdateListener)
            .enablePendingPurchases(
                PendingPurchasesParams.newBuilder().enableOneTimeProducts().build(),
            ).build()

    override fun startBillingConnection(listener: SubscriptionsListener?) {
        this.listener = listener
        billingClient.startConnection(billingClientStateListener)
    }

    override fun syncSubscriptionState() {
        scope.launch(Dispatchers.Default) {
            val productDetails = getAvailableSubscriptionAsync().await()
            withContext(Dispatchers.Main) {
                if (productDetails.isNotEmpty()) {
                    listener?.onAvailableSubscriptions(productDetails)
                } else {
                    listener?.onBillingConnectionError()
                }
            }

            syncActiveSubscription()
        }
    }

    override fun purchaseSubscription(
        activity: Activity,
        productDetails: ProductDetails,
        offerDetails: ProductDetails.SubscriptionOfferDetails,
    ) {
        Log.d(this, "launchBillingFlow for productId: ${productDetails.productId}")
        scope.launch(Dispatchers.Default) {
            val productDetailsParamsList =
                listOf(
                    BillingFlowParams.ProductDetailsParams
                        .newBuilder()
                        .setProductDetails(productDetails)
                        .setOfferToken(offerDetails.offerToken)
                        .build(),
                )
            val billingFlowParamsBuilder =
                BillingFlowParams
                    .newBuilder()
                    .setProductDetailsParamsList(productDetailsParamsList)

            // check if there is an active subscription
            val activeSubscription = getActiveSubscriptionAsync().await()
            activeSubscription?.let {
                // check if it's gonna be a subscription upgrade or downgrade
                // this should be the case if there is an active subscription
                if (it.products.firstOrNull() != productDetails.productId) {
                    billingFlowParamsBuilder.setSubscriptionUpdateParams(
                        BillingFlowParams.SubscriptionUpdateParams
                            .newBuilder()
                            .setOldPurchaseToken(it.purchaseToken)
                            .setSubscriptionReplacementMode(ReplacementMode.CHARGE_PRORATED_PRICE)
                            .build(),
                    )
                }
            }
            withContext(Dispatchers.Main) {
                billingClient.launchBillingFlow(activity, billingFlowParamsBuilder.build())
            }
        }
    }

    override suspend fun syncActiveSubscription() =
        scope.launch(Dispatchers.Default) {
            val isPremium = prefRepository.getIsPremium()
            val isArchive = prefRepository.getIsArchive()
            val isArchiveExtra = prefRepository.getIsArchiveExtra()
            val isPro = prefRepository.getIsPro()
            val activePlayStoreSubscription = getActiveSubscriptionAsync().await()
            val activeProductId = activePlayStoreSubscription?.products?.firstOrNull()
            val hasPremiumProduct = activeProductId == AppConstants.PREMIUM_SUB_ID
            val hasArchiveProduct = activeProductId == AppConstants.PREMIUM_ARCHIVE_SUB_ID
            val hasArchiveExtraProduct = activeProductId == AppConstants.PREMIUM_ARCHIVE_EXTRA_SUB_ID
            val hasProProduct = activeProductId == AppConstants.PREMIUM_PRO_SUB_ID
            val activeIsPro = isPro || hasProProduct
            val activeIsArchiveExtra = !activeIsPro && (isArchiveExtra || hasArchiveExtraProduct)
            val activeIsArchive = isArchive || hasArchiveProduct || activeIsArchiveExtra || activeIsPro
            val activeIsPremium = isPremium || hasPremiumProduct || activeIsArchive

            if (activeIsPremium || activeIsArchive || activeIsPro || activePlayStoreSubscription != null) {
                listener?.let {
                    val renewalString: String? = getRenewalMessage(activePlayStoreSubscription)
                    withContext(Dispatchers.Main) {
                        it.onActiveSubscription(
                            renewalMessage = renewalString,
                            isPremium = activeIsPremium,
                            isArchive = activeIsArchive,
                            isArchiveExtra = activeIsArchiveExtra,
                            isPro = activeIsPro,
                        )
                    }
                }
            }

            activePlayStoreSubscription?.let { purchase ->
                if (purchase.isPremiumSub() && !isPremium) {
                    saveReceipt(purchase)
                } else if (purchase.isArchiveSub() && !isArchive) {
                    saveReceipt(purchase)
                } else if (purchase.isArchiveExtraSub() && !isArchiveExtra) {
                    // An Archive account that upgraded is already is_archive, so only the Extra flag shows the server missed it.
                    saveReceipt(purchase)
                } else if (purchase.isProSub() && !isPro) {
                    saveReceipt(purchase)
                }
            }
        }

    override suspend fun hasActiveSubscription(): Boolean = prefRepository.hasSubscription() || getActiveSubscriptionAsync().await() != null

    override suspend fun activeSubscriptionRenews(): Boolean? = getActiveSubscriptionAsync().await()?.isAutoRenewing

    override fun saveReceipt(purchase: Purchase) {
        Log.d(this, "saveReceipt: ${purchase.orderId}")
        scope.executeAsyncTask(
            doInBackground = {
                userApi.saveReceipt(purchase.orderId, purchase.products.first())
            },
            onPostExecute = {
                if (it != null && !it.isError) {
                    syncServiceState.forceFeedsFolders()
                    FeedUtils.triggerSync(context)
                }
            },
        )
    }

    private fun getAvailableSubscriptionAsync(): Deferred<List<ProductDetails>> {
        val deferred = CompletableDeferred<List<ProductDetails>>()
        val params =
            QueryProductDetailsParams
                .newBuilder()
                .apply {
                    // add subscription SKUs from Play Store
                    setProductList(
                        SUBSCRIPTION_PRODUCT_IDS.map { productId ->
                            QueryProductDetailsParams.Product
                                .newBuilder()
                                .setProductId(productId)
                                .setProductType(BillingClient.ProductType.SUBS)
                                .build()
                        },
                    )
                }.build()

        // A product Play doesn't offer yet is left out of the list, and SubscriptionActivity.kt hides what needs it.
        billingClient.queryProductDetailsAsync(params) { _, productDetails ->
            val productDetailsList = productDetails.productDetailsList
            Log.d(this, "ProductDetailsResponse $productDetailsList")
            deferred.complete(productDetailsList.filter { it.productId in SUBSCRIPTION_PRODUCT_IDS })
        }

        return deferred
    }

    private fun getActiveSubscriptionAsync(): Deferred<Purchase?> {
        val deferred = CompletableDeferred<Purchase?>()
        billingClient.queryPurchasesAsync(
            QueryPurchasesParams
                .newBuilder()
                .setProductType(BillingClient.ProductType.SUBS)
                .build(),
        ) { _, purchasesList ->
            val purchases =
                purchasesList.filter { purchase ->
                    purchase.products.any { it in SUBSCRIPTION_PRODUCT_IDS }
                }
            deferred.complete(purchases.firstOrNull())
        }

        return deferred
    }

    private fun handlePurchase(purchase: Purchase) {
        Log.d(this, "handlePurchase: ${purchase.orderId}")
        if (purchase.purchaseState == Purchase.PurchaseState.PURCHASED && purchase.isAcknowledged) {
            scope.launch(Dispatchers.Default) {
                syncActiveSubscription()
            }
        } else if (purchase.purchaseState == Purchase.PurchaseState.PURCHASED && !purchase.isAcknowledged) {
            // need to acknowledge first time sub otherwise it will void
            Log.d(this, "acknowledge purchase: ${purchase.orderId}")
            AcknowledgePurchaseParams
                .newBuilder()
                .setPurchaseToken(purchase.purchaseToken)
                .build()
                .also {
                    billingClient.acknowledgePurchase(it, acknowledgePurchaseListener)
                }
        }
    }

    /**
     * Generate subscription renewal message.
     */
    private fun getRenewalMessage(purchase: Purchase?): String? {
        val expirationTimeMs = prefRepository.getSubscriptionExpire()
        return when {
            // lifetime subscription
            expirationTimeMs == 0L -> {
                context.getString(R.string.premium_subscription_no_expiration)
            }

            expirationTimeMs > 0 -> {
                // date constructor expects ms
                val expirationDate = Date(expirationTimeMs * 1000)
                val dateFormat: DateFormat = SimpleDateFormat("EEE, MMMM d, yyyy", Locale.getDefault())
                dateFormat.timeZone = TimeZone.getDefault()
                if (purchase != null && !purchase.isAutoRenewing) {
                    context.getString(R.string.premium_subscription_expiration, dateFormat.format(expirationDate))
                } else {
                    context.getString(R.string.premium_subscription_renewal, dateFormat.format(expirationDate))
                }
            }

            else -> null
        }
    }

    private fun Purchase.isPremiumSub() = this.products.firstOrNull() == AppConstants.PREMIUM_SUB_ID

    private fun Purchase.isArchiveSub() = this.products.firstOrNull() == AppConstants.PREMIUM_ARCHIVE_SUB_ID

    private fun Purchase.isArchiveExtraSub() = this.products.firstOrNull() == AppConstants.PREMIUM_ARCHIVE_EXTRA_SUB_ID

    private fun Purchase.isProSub() = this.products.firstOrNull() == AppConstants.PREMIUM_PRO_SUB_ID

    private companion object {
        val SUBSCRIPTION_PRODUCT_IDS =
            listOf(
                AppConstants.PREMIUM_SUB_ID,
                AppConstants.PREMIUM_ARCHIVE_SUB_ID,
                AppConstants.PREMIUM_ARCHIVE_EXTRA_SUB_ID,
                AppConstants.PREMIUM_PRO_SUB_ID,
            )
    }
}
