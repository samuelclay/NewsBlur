package com.newsblur.network.domain

import com.google.gson.annotations.SerializedName

// AiClassifierResponses.kt: response bodies for the natural language classifier and usage credit
// endpoints in apps/analyzer/views.py and apps/profile/views.py. Each credit response carries the
// month twice, as usage_credits and as ai_credits for older app builds, and its credits property
// reads them through AiCredits.kt.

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

/**
 * GET /analyzer/ai_classifier_usage?feed_id=N. The estimates are what a text or an image classifier
 * on that site spends a month, from the stories it published last month: in credits as
 * text_usage_credits_per_month, or from an older server in its own credits as text_credits_per_month.
 */
data class AiClassifierUsageResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("can_use_ai")
    val canUseAi: Boolean = false,
    @SerializedName("usage_credits")
    val usageCredits: CreditsPayload? = null,
    @SerializedName("ai_credits")
    val aiCredits: CreditsPayload? = null,
    @SerializedName("stories_per_month")
    val storiesPerMonth: Int = 0,
    @SerializedName("text_usage_credits_per_month")
    val textUsageCreditsPerMonth: Double? = null,
    @SerializedName("image_usage_credits_per_month")
    val imageUsageCreditsPerMonth: Double? = null,
    @SerializedName("text_credits_per_month")
    val textCreditsPerMonth: Double? = null,
    @SerializedName("image_credits_per_month")
    val imageCreditsPerMonth: Double? = null,
) {
    val isSuccess: Boolean
        get() = code == 0

    val creditsPayload: CreditsEnvelope
        get() = CreditsEnvelope(usageCredits, aiCredits)

    val credits: AiCredits?
        get() = creditsPayload.resolve()

    /**
     * Credits a classifier of each kind spends on the site a month, or null when the server didn't
     * estimate it. An older server's estimate converts with its own credit's worth, like its month.
     */
    fun creditsPerMonth(image: Boolean): Double? {
        if (AiCredits.fromUsageCredits(usageCredits) != null) {
            return if (image) imageUsageCreditsPerMonth else textUsageCreditsPerMonth
        }
        val legacyCreditUsd = aiCredits?.creditUsd?.takeIf { it > 0 } ?: return null
        return AiCredits.amount(if (image) imageCreditsPerMonth else textCreditsPerMonth, AiCredits.legacyScale(legacyCreditUsd))
    }
}

data class UsageLineItem(
    @SerializedName("description")
    val description: String? = null,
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
    // The credits a charge paid for, or null for a charge from before credits were cents, whose
    // line items show instead.
    @SerializedName("usage_credits")
    val usageCredits: Double? = null,
)

/**
 * GET /profile/usage_billing_history: this month's credits, with each X feed's, and the usage
 * billing charges. The server charges overage itself now, so upcoming_invoice is null and the
 * month's unbilled_usd says what's waiting.
 */
data class UsageBillingHistoryResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("usage_credits")
    val usageCredits: CreditsPayload? = null,
    @SerializedName("ai_credits")
    val aiCredits: CreditsPayload? = null,
    @SerializedName("invoices")
    val invoices: List<UsageInvoice>? = null,
    @SerializedName("upcoming_invoice")
    val upcomingInvoice: UsageInvoice? = null,
) {
    val creditsPayload: CreditsEnvelope
        get() = CreditsEnvelope(usageCredits, aiCredits)

    val credits: AiCredits?
        get() = creditsPayload.resolve()
}

/** POST /profile/cancel_usage_billing turns usage billing off and answers code 0 with the credits. */
data class UsageBillingCancelResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("message")
    val message: String? = null,
    @SerializedName("usage_credits")
    val usageCredits: CreditsPayload? = null,
    @SerializedName("ai_credits")
    val aiCredits: CreditsPayload? = null,
) {
    val isSuccess: Boolean
        get() = code == 0

    val creditsPayload: CreditsEnvelope
        get() = CreditsEnvelope(usageCredits, aiCredits)

    val credits: AiCredits?
        get() = creditsPayload.resolve()
}

/** POST /profile/save_usage_billing_limit answers code 1 on success and -1 with a message. */
data class UsageBillingLimitResponse(
    @SerializedName("code")
    val code: Int = -1,
    @SerializedName("limit")
    val limit: Double? = null,
    @SerializedName("message")
    val message: String? = null,
    @SerializedName("usage_credits")
    val usageCredits: CreditsPayload? = null,
    @SerializedName("ai_credits")
    val aiCredits: CreditsPayload? = null,
) {
    val isSaved: Boolean
        get() = code == 1

    val creditsPayload: CreditsEnvelope
        get() = CreditsEnvelope(usageCredits, aiCredits)

    val credits: AiCredits?
        get() = creditsPayload.resolve()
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
