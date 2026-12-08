package com.newsblur.network.domain

import com.google.gson.annotations.SerializedName

// AiClassifierResponses.kt: response bodies for the AI prompt classifier and AI credit endpoints in
// apps/analyzer/views.py and apps/profile/views.py.

/** POST /classifier/test_prompt. image_results has one 1 (match) or 0 entry per story image. */
data class PromptTestResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("message")
    val message: String? = null,
    @SerializedName("classification")
    val classification: Int = 0,
    @SerializedName("image_results")
    val imageResults: List<Int>? = null,
) {
    val isSuccess: Boolean
        get() = code == 0

    val matched: Boolean
        get() = classification != 0

    fun imageMatched(index: Int): Boolean = imageResults?.getOrNull(index) == 1

    val imageMatchCount: Int
        get() = imageResults?.count { it == 1 } ?: 0
}

/** ai_credits.forecast: this month at the last week's pace, null until there's usage this week. */
data class AiCreditsForecast(
    @SerializedName("credits")
    val credits: Double = 0.0,
    @SerializedName("credits_per_day")
    val creditsPerDay: Double = 0.0,
    // YYYY-MM-DD when the credits run out at this pace, if that's before the month ends.
    @SerializedName("runs_out_on")
    val runsOutOn: String? = null,
    // What the month would cost with usage billing, before any monthly limit.
    @SerializedName("overage_usd")
    val overageUsd: Double = 0.0,
)

/** Per-feed X API usage for the current month from /profile/usage_billing_history. */
data class XFeedUsage(
    @SerializedName("feed_id")
    val feedId: Int = 0,
    @SerializedName("feed_title")
    val feedTitle: String? = null,
    @SerializedName("feed_address")
    val feedAddress: String? = null,
    @SerializedName("posts")
    val posts: Int = 0,
    @SerializedName("credits")
    val credits: Double = 0.0,
    @SerializedName("usd")
    val usd: Double = 0.0,
)

/** X feed monthly totals and 1.5x per-unit pricing from apps/analyzer/ai_credits.py state(). */
data class XFeedsUsage(
    @SerializedName("enabled")
    val enabled: Boolean = false,
    @SerializedName("can_use")
    val canUse: Boolean = false,
    @SerializedName("pause_reason")
    val pauseReason: String? = null,
    @SerializedName("used")
    val used: Double = 0.0,
    @SerializedName("used_usd")
    val usedUsd: Double = 0.0,
    @SerializedName("posts")
    val posts: Int = 0,
    @SerializedName("lookups")
    val lookups: Int = 0,
    @SerializedName("post_credits")
    val postCredits: Double = 750.0,
    @SerializedName("post_usd")
    val postUsd: Double = 0.0075,
    @SerializedName("lookup_credits")
    val lookupCredits: Double = 1500.0,
    @SerializedName("lookup_usd")
    val lookupUsd: Double = 0.015,
    @SerializedName("markup")
    val markup: Double = 1.5,
    @SerializedName("feeds")
    val feeds: List<XFeedUsage>? = null,
)

/**
 * This month's usage credits for natural language classifiers and X feeds, from
 * apps/analyzer/ai_credits.py state(). It comes with user_profile in /reader/feeds and with every
 * credit endpoint below. 1 cent buys 1,000 credits ($0.00001/credit).
 */
data class AiCredits(
    // Credits the plan includes each month: 0 free, 100 Premium, 10,000 Archive, 100,000 Pro.
    @SerializedName("included")
    val included: Int = 0,
    @SerializedName("used")
    val used: Double = 0.0,
    @SerializedName("remaining")
    val remaining: Double = 0.0,
    @SerializedName("month")
    val month: String? = null,
    // YYYY-MM-DD, the 1st of next month.
    @SerializedName("resets_on")
    val resetsOn: String? = null,
    // A self-hosted server counts no credits, and the app shows nothing about them.
    @SerializedName("is_unlimited")
    val isUnlimited: Boolean = false,
    @SerializedName("is_billing_available")
    val isBillingAvailable: Boolean = false,
    @SerializedName("is_usage_billing")
    val isUsageBilling: Boolean = false,
    // USD cap on what usage billing charges past the included credits, or null for none.
    @SerializedName("monthly_limit")
    val monthlyLimit: Double? = null,
    @SerializedName("overage_credits")
    val overageCredits: Long = 0,
    @SerializedName("overage_usd")
    val overageUsd: Double = 0.0,
    // Overage not charged yet. NewsBlur charges it at the start of a month once it's at least
    // minimum_charge_usd ($5), or right away once it reaches immediate_charge_usd ($5 first, $10 after).
    @SerializedName("unbilled_usd")
    val unbilledUsd: Double = 0.0,
    @SerializedName("minimum_charge_usd")
    val minimumChargeUsd: Double = 5.0,
    @SerializedName("immediate_charge_usd")
    val immediateChargeUsd: Double = 10.0,
    @SerializedName("is_paused")
    val isPaused: Boolean = false,
    // null while filters run, "plan" on a free account, "credits" once they're used, "limit" at the monthly limit.
    @SerializedName("pause_reason")
    val pauseReason: String? = null,
    // 80% of the credits are used, or 80% of the monthly limit.
    @SerializedName("is_warning")
    val isWarning: Boolean = false,
    // What one credit costs: $0.00001, so a cent buys 1,000.
    @SerializedName("credit_usd")
    val creditUsd: Double = 0.00001,
    @SerializedName("forecast")
    val forecast: AiCreditsForecast? = null,
    // Premium Archive's monthly credits, 10,000, while the plan is Premium alone, for the line that
    // offers the upgrade. null on a free, Archive or Pro account, and from a server that predates it.
    @SerializedName("upgrade_credits")
    val upgradeCredits: Int? = null,
    // On a team these are the team owner's credits (apps/profile/models.py ai_credits_state), and only the owner turns
    // usage billing on or off, changes its card or sets its limit: the server refuses a teammate with
    // reason team_owner_only. False on no team, for the owner, and from a server that predates it.
    @SerializedName("is_managed_by_team_owner")
    val isManagedByTeamOwner: Boolean = false,
    @SerializedName("ai_used")
    val aiUsed: Double? = null,
    @SerializedName("x_used")
    val xUsed: Double = 0.0,
    @SerializedName("first_immediate_charge_usd")
    val firstImmediateChargeUsd: Double = 5.0,
    @SerializedName("subsequent_immediate_charge_usd")
    val subsequentImmediateChargeUsd: Double = 10.0,
    @SerializedName("has_completed_charge")
    val hasCompletedCharge: Boolean = false,
    @SerializedName("x_feeds")
    val xFeeds: XFeedsUsage? = null,
) {
    fun resolvedAiUsed(): Double = aiUsed ?: (used - xUsed).coerceAtLeast(0.0)
}

/**
 * GET /analyzer/ai_classifier_usage?feed_id=N. The two estimates are what a text or an image filter
 * on that site spends a month, from the stories it published last month.
 */
data class AiClassifierUsageResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("can_use_ai")
    val canUseAi: Boolean = false,
    @SerializedName("ai_credits")
    val aiCredits: AiCredits? = null,
    @SerializedName("stories_per_month")
    val storiesPerMonth: Int = 0,
    @SerializedName("text_credits_per_month")
    val textCreditsPerMonth: Double = 0.0,
    @SerializedName("image_credits_per_month")
    val imageCreditsPerMonth: Double = 0.0,
) {
    val isSuccess: Boolean
        get() = code == 0
}

data class UsageLineItem(
    @SerializedName("description")
    val description: String? = null,
    // How many AI credits the line bills.
    @SerializedName("quantity")
    val quantity: Long = 0,
    @SerializedName("amount")
    val amount: Double = 0.0,
)

data class UsageInvoice(
    // AiClassifierResponses.kt: dates arrive as YYYY-MM-DD.
    @SerializedName("date")
    val date: String? = null,
    @SerializedName("amount")
    val amount: Double = 0.0,
    @SerializedName("amount_paid")
    val amountPaid: Double = 0.0,
    @SerializedName("status")
    val status: String? = null,
    @SerializedName("hosted_invoice_url")
    val hostedInvoiceUrl: String? = null,
    @SerializedName("invoice_number")
    val invoiceNumber: String? = null,
    @SerializedName("line_items")
    val lineItems: List<UsageLineItem>? = null,
)

/**
 * GET /profile/usage_billing_history: this month's credits and the usage billing invoices. The
 * server charges overage itself now, so upcoming_invoice is null and ai_credits.unbilled_usd
 * says what's waiting.
 */
data class UsageBillingHistoryResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("ai_credits")
    val aiCredits: AiCredits? = null,
    @SerializedName("invoices")
    val invoices: List<UsageInvoice>? = null,
    @SerializedName("upcoming_invoice")
    val upcomingInvoice: UsageInvoice? = null,
)

/** POST /profile/cancel_usage_billing turns usage billing off and answers code 0 with the credits. */
data class UsageBillingCancelResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("message")
    val message: String? = null,
    @SerializedName("ai_credits")
    val aiCredits: AiCredits? = null,
) {
    val isSuccess: Boolean
        get() = code == 0
}

/** POST /profile/save_usage_billing_limit answers code 1 on success and -1 with a message. */
data class UsageBillingLimitResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("limit")
    val limit: Double? = null,
    @SerializedName("message")
    val message: String? = null,
    @SerializedName("ai_credits")
    val aiCredits: AiCredits? = null,
) {
    val isSaved: Boolean
        get() = code == 1
}

/**
 * POST /profile/setup_usage_billing/ and /profile/manage_usage_billing/ with a platform: either a
 * Stripe url to open, already_active when billing is already set up, or code -1 with a message.
 */
data class UsageBillingSessionResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("url")
    val url: String? = null,
    @SerializedName("already_active")
    val alreadyActive: Boolean = false,
    @SerializedName("message")
    val message: String? = null,
) {
    val stripeUrl: String?
        get() = url?.takeIf { code == 0 && it.startsWith("https://") }
}
