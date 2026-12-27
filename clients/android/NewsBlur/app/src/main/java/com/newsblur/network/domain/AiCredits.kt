package com.newsblur.network.domain

import com.google.gson.annotations.SerializedName
import kotlin.math.roundToLong

// AiCredits.kt: a month of usage credits from apps/analyzer/ai_credits.py, which natural language
// classifiers, X feeds and Sort by relevance's AI matching spend. A credit is worth credit_usd, a cent, and amounts can be
// fractional, since a text classifier spends a fiftieth of a credit a story.
//
// Servers send the month as usage_credits, in cents. A server from before it (a self-hosted
// NewsBlur on older code) sends only ai_credits, counted in thousandths of a cent, and
// AiCredits.from converts that to the same credits with the payload's own credit_usd. Prices and
// plan amounts the older payload doesn't carry stay null, so nothing shows them.

/** One credit payload as the server sends it, usage_credits or the older ai_credits, read field by field. */
data class CreditsPayload(
    @SerializedName("included")
    val included: Double? = null,
    @SerializedName("used")
    val used: Double? = null,
    @SerializedName("ai_used")
    val aiUsed: Double? = null,
    @SerializedName("x_used")
    val xUsed: Double? = null,
    // usage_credits only: what natural language classifiers took, which leaves out Sort by relevance's AI matching
    // (relevance_used), so classifier_used + relevance_used + x_used is used (apps/analyzer/ai_credits.py _usage_credits).
    @SerializedName("classifier_used")
    val classifierUsed: Double? = null,
    // usage_credits only: what Sort by relevance's AI matching took, 0 included, or null for an account without Sort by
    // relevance whose matching took nothing this month. On a team it is the team's.
    @SerializedName("relevance_used")
    val relevanceUsed: Double? = null,
    // Credits past the plan's that usage billing charges this month, capped at the monthly limit.
    @SerializedName("overage_credits")
    val overageCredits: Double? = null,
    // Premium Archive's monthly credits while the plan is Premium alone, or null.
    @SerializedName("upgrade_credits")
    val upgradeCredits: Double? = null,
    // Both payloads carry it (apps/profile/models.py credits_payloads); AiCredits.isManagedByTeamOwner says what it means.
    @SerializedName("is_managed_by_team_owner")
    val isManagedByTeamOwner: Boolean? = null,
    // Separate from is_managed_by_team_owner: whether this viewer may manage usage billing controls.
    // Absent on older servers, where clients fall back to !isManagedByTeamOwner.
    @SerializedName("can_manage_usage_billing")
    val canManageUsageBilling: Boolean? = null,
    @SerializedName("month")
    val month: String? = null,
    // YYYY-MM-DD, the 1st of next month.
    @SerializedName("resets_on")
    val resetsOn: String? = null,
    @SerializedName("is_unlimited")
    val isUnlimited: Boolean? = null,
    @SerializedName("is_billing_available")
    val isBillingAvailable: Boolean? = null,
    @SerializedName("is_usage_billing")
    val isUsageBilling: Boolean? = null,
    // USD cap on what usage billing charges past the plan's credits, or null for none.
    @SerializedName("monthly_limit")
    val monthlyLimit: Double? = null,
    // What usage billing hasn't charged yet, in USD.
    @SerializedName("unbilled_usd")
    val unbilledUsd: Double? = null,
    @SerializedName("minimum_charge_usd")
    val minimumChargeUsd: Double? = null,
    @SerializedName("immediate_charge_usd")
    val immediateChargeUsd: Double? = null,
    @SerializedName("first_immediate_charge_usd")
    val firstImmediateChargeUsd: Double? = null,
    @SerializedName("subsequent_immediate_charge_usd")
    val subsequentImmediateChargeUsd: Double? = null,
    @SerializedName("has_completed_charge")
    val hasCompletedCharge: Boolean? = null,
    @SerializedName("is_paused")
    val isPaused: Boolean? = null,
    // null while classifiers run, "plan" on a free account, "credits" once they're used, "limit" at the monthly limit.
    @SerializedName("pause_reason")
    val pauseReason: String? = null,
    // Near the end of the plan's credits, or with usage billing near the monthly limit.
    @SerializedName("is_warning")
    val isWarning: Boolean? = null,
    @SerializedName("credit_usd")
    val creditUsd: Double? = null,
    @SerializedName("forecast")
    val forecast: CreditsForecastPayload? = null,
    // usage_credits only.
    @SerializedName("prices")
    val prices: CreditPricesPayload? = null,
    // usage_credits only.
    @SerializedName("plan_credits")
    val planCredits: PlanCreditsPayload? = null,
    @SerializedName("x_feeds")
    val xFeeds: XFeedsPayload? = null,
)

/** forecast: this month at the last week's pace, null until there's usage this week. */
data class CreditsForecastPayload(
    @SerializedName("credits")
    val credits: Double? = null,
    @SerializedName("credits_per_day")
    val creditsPerDay: Double? = null,
    // YYYY-MM-DD when the plan's credits run out at this pace, if that's before the month ends.
    @SerializedName("runs_out_on")
    val runsOutOn: String? = null,
    // What the month would cost with usage billing, before any monthly limit.
    @SerializedName("overage_usd")
    val overageUsd: Double? = null,
)

/** usage_credits.prices, also sent alone by /reader/add_url as usage_credits_prices. */
data class CreditPricesPayload(
    @SerializedName("credit_usd")
    val creditUsd: Double? = null,
    @SerializedName("text_classifier_stories_per_credit")
    val textClassifierStoriesPerCredit: Double? = null,
    @SerializedName("image_classifier_stories_per_credit")
    val imageClassifierStoriesPerCredit: Double? = null,
    @SerializedName("x_post_credits")
    val xPostCredits: Double? = null,
    @SerializedName("x_media_post_credits")
    val xMediaPostCredits: Double? = null,
    @SerializedName("x_quoted_post_credits")
    val xQuotedPostCredits: Double? = null,
    // Sort by relevance's AI matching: stories a credit covers, and the share of the plan's credits, in percent such as 80,
    // used at which it pauses for the month.
    @SerializedName("relevance_stories_per_credit")
    val relevanceStoriesPerCredit: Double? = null,
    @SerializedName("relevance_included_percent")
    val relevanceIncludedPercent: Double? = null,
)

/** usage_credits.plan_credits: each plan's monthly credits. */
data class PlanCreditsPayload(
    @SerializedName("premium")
    val premium: Double? = null,
    @SerializedName("archive")
    val archive: Double? = null,
    @SerializedName("pro")
    val pro: Double? = null,
)

data class XFeedsPayload(
    @SerializedName("enabled")
    val enabled: Boolean? = null,
    @SerializedName("can_use")
    val canUse: Boolean? = null,
    @SerializedName("pause_reason")
    val pauseReason: String? = null,
    @SerializedName("used")
    val used: Double? = null,
    @SerializedName("posts")
    val posts: Int? = null,
    @SerializedName("media_posts")
    val mediaPosts: Int? = null,
    @SerializedName("quoted_posts")
    val quotedPosts: Int? = null,
    // ai_credits only: what one post costs in that payload's credits.
    @SerializedName("post_credits")
    val postCredits: Double? = null,
    // Only from the endpoints that list each X feed (apps/profile/views.py include_x_feeds).
    @SerializedName("feeds")
    val feeds: List<XFeedPayload>? = null,
    // The same endpoints, to the owner of an active team only, once a teammate's share exists (apps/team/x_feeds.py
    // x_teammate_shares): what each teammate's own X feeds cost the team this month, most first, never with a feed.
    @SerializedName("teammates")
    val teammates: List<XTeammateSharePayload?>? = null,
)

/** One teammate's share of x_feeds.teammates. A deleted account's username is null. */
data class XTeammateSharePayload(
    @SerializedName("username")
    val username: String? = null,
    @SerializedName("posts")
    val posts: Int? = null,
    @SerializedName("credits")
    val credits: Double? = null,
)

data class XFeedPayload(
    @SerializedName("feed_id")
    val feedId: Int? = null,
    @SerializedName("feed_title")
    val feedTitle: String? = null,
    @SerializedName("feed_address")
    val feedAddress: String? = null,
    @SerializedName("posts")
    val posts: Int? = null,
    @SerializedName("credits")
    val credits: Double? = null,
)

/**
 * The credit keys a response or user_profile carries: usage_credits, and ai_credits for older app
 * builds. preference/PrefsRepo.kt saves exactly these, so a server that only sends ai_credits
 * never leaves an older usage_credits in place.
 */
data class CreditsEnvelope(
    @SerializedName("usage_credits")
    val usageCredits: CreditsPayload? = null,
    @SerializedName("ai_credits")
    val aiCredits: CreditsPayload? = null,
) {
    /** The month these keys describe, or null when neither is one. */
    fun resolve(): AiCredits? = AiCredits.from(usageCredits, aiCredits)
}

/** This month at the last week's pace, in credits. */
data class AiCreditsForecast(
    val credits: Double = 0.0,
    val creditsPerDay: Double = 0.0,
    val runsOutOn: String? = null,
    val overageUsd: Double = 0.0,
)

/** What credits cost and buy. Every price the server left out is null, and the rate card leaves its row out. */
data class UsageCreditPrices(
    val creditUsd: Double = AiCredits.CENT_USD,
    val textStoriesPerCredit: Double? = null,
    val imageStoriesPerCredit: Double? = null,
    val xPostCredits: Double? = null,
    val xMediaPostCredits: Double? = null,
    val xQuotedPostCredits: Double? = null,
    val relevanceStoriesPerCredit: Double? = null,
    // A percent such as 80, or null when the server didn't send it.
    val relevanceIncludedPercent: Double? = null,
)

/** Each plan's monthly credits, for the plan lists. */
data class PlanCredits(
    val premium: Double,
    val archive: Double,
    val pro: Double,
)

/** One X feed's credits this month. */
data class XFeedUsage(
    val feedId: Int,
    val feedTitle: String?,
    val posts: Int = 0,
    val credits: Double = 0.0,
)

/** One teammate's share of what the team's X feeds cost this month, as the team's owner is sent it. */
data class XTeammateShare(
    // Null for a deleted account.
    val username: String?,
    val posts: Int = 0,
    val credits: Double = 0.0,
)

/** X feeds this month: whether the server has them, whether the reader can follow them, and what they spent. */
data class XFeedsUsage(
    val enabled: Boolean = false,
    val canUse: Boolean = false,
    val pauseReason: String? = null,
    val used: Double = 0.0,
    val posts: Int = 0,
    val mediaPosts: Int = 0,
    val quotedPosts: Int = 0,
    val feeds: List<XFeedUsage> = emptyList(),
    // AiCredits.kt: a team's owner's teammates' shares, in the server's order (most first), or empty: from usage_credits
    // alone (fromUsageCredits), and only to the owner once a share exists.
    val teammates: List<XTeammateShare> = emptyList(),
)

/** A month of usage credits, every amount in credits worth [creditUsd] each. */
data class AiCredits(
    val creditUsd: Double = CENT_USD,
    // Credits the plan includes this month: none on Free.
    val included: Double = 0.0,
    val used: Double = 0.0,
    val aiUsed: Double = 0.0,
    val xUsed: Double = 0.0,
    // AiCredits.kt: usage_credits only, null from ai_credits and from a server without them. Natural language classifiers
    // alone, and Sort by relevance's AI matching (0 included; null for an account without Sort by relevance whose matching
    // took nothing this month), which together are aiUsed.
    val classifierUsed: Double? = null,
    val relevanceUsed: Double? = null,
    // Credits past the plan's that usage billing charges this month, capped at the monthly limit.
    val billedCredits: Double = 0.0,
    // The server's "YYYY-MM".
    val month: String? = null,
    // YYYY-MM-DD, the 1st of next month.
    val resetsOn: String? = null,
    // A self-hosted server counts no credits, and the app shows nothing about them.
    val isUnlimited: Boolean = false,
    val isBillingAvailable: Boolean = false,
    val isUsageBilling: Boolean = false,
    val monthlyLimit: Double? = null,
    val unbilledUsd: Double = 0.0,
    // NewsBlur charges usage billing at the start of a month once it's at least this...
    val minimumChargeUsd: Double? = null,
    // ...or right away once what's waiting reaches this ($5 the first time, then $10).
    val immediateChargeUsd: Double? = null,
    val hasCompletedCharge: Boolean = false,
    val isPaused: Boolean = false,
    val pauseReason: String? = null,
    val isWarning: Boolean = false,
    val forecast: AiCreditsForecast? = null,
    val upgradeCredits: Double? = null,
    // On a team these are the team owner's credits (apps/profile/models.py credits_payloads), so the UI keeps team
    // wording ("your team's plan", "Your team pays once", billed to the team's owner). False on no team, for the owner,
    // and from a server that predates it.
    val isManagedByTeamOwner: Boolean = false,
    // Whether this viewer may manage usage billing controls (set up, update card, limit, cancel, invoices). Null when
    // omitted by an older server, in which case [allowsBillingManagement] falls back to !isManagedByTeamOwner.
    val canManageUsageBilling: Boolean? = null,
    val prices: UsageCreditPrices? = null,
    val planCredits: PlanCredits? = null,
    val xFeeds: XFeedsUsage = XFeedsUsage(),
) {
    /** Whether this viewer may manage usage billing controls; defaults to !isManagedByTeamOwner when absent. */
    val allowsBillingManagement: Boolean
        get() = canManageUsageBilling ?: !isManagedByTeamOwner

    /** Credits as dollars. */
    fun usd(credits: Double): Double = credits * creditUsd

    companion object {
        // A cent, the credit usage_credits counts and an older payload converts to.
        const val CENT_USD = 0.01

        /** usage_credits when the server sent a month there, otherwise an older server's ai_credits. */
        @JvmStatic
        fun from(
            usageCredits: CreditsPayload?,
            aiCredits: CreditsPayload?,
        ): AiCredits? = fromUsageCredits(usageCredits) ?: fromLegacy(aiCredits)

        /** usage_credits, whose amounts are credits already. */
        @JvmStatic
        fun fromUsageCredits(json: CreditsPayload?): AiCredits? {
            val payload = json?.takeIf(::isMonth) ?: return null
            val unlimited = payload.isUnlimited == true
            val prices = prices(payload.prices)
            // A server that counts no credits never shows a dollar amount, so it needs no credit price.
            val creditUsd = positive(payload.creditUsd) ?: prices?.creditUsd ?: if (unlimited) 0.0 else return null
            // AiCredits.kt: classifier_used, relevance_used and x_feeds.teammates are read here and not in month(), which
            // ai_credits shares, so the older payload alone never shows Sort by relevance or a teammate's share.
            val month = month(payload, scale = 1.0, creditUsd = creditUsd)
            return month.copy(
                prices = prices,
                planCredits = planCredits(payload.planCredits),
                classifierUsed = payload.classifierUsed,
                relevanceUsed = payload.relevanceUsed,
                xFeeds = month.xFeeds.copy(teammates = teammates(payload.xFeeds)),
            )
        }

        /**
         * ai_credits from a server that predates usage_credits, counted in its own credit_usd. Every
         * amount becomes cents, so both payloads describe the same dollars. Only the X post price
         * has a counterpart there; the plan amounts and the rest of the rate card stay unknown.
         */
        @JvmStatic
        fun fromLegacy(json: CreditsPayload?): AiCredits? {
            val payload = json?.takeIf(::isMonth) ?: return null
            val legacyCreditUsd = positive(payload.creditUsd)
            if (legacyCreditUsd == null) {
                // Without a credit's worth no amount converts; a server that counts no credits shows none anyway.
                return if (payload.isUnlimited == true) month(payload, scale = 0.0, creditUsd = 0.0) else null
            }
            val scale = legacyScale(legacyCreditUsd)
            val postCredits = amount(payload.xFeeds?.postCredits, scale)?.takeIf { it > 0 }
            return month(payload, scale, CENT_USD).copy(
                prices = postCredits?.let { UsageCreditPrices(creditUsd = CENT_USD, xPostCredits = it) },
            )
        }

        /** How many cents one of an older payload's credits is worth. */
        @JvmStatic
        fun legacyScale(legacyCreditUsd: Double): Double = legacyCreditUsd / CENT_USD

        /** A credit amount in a payload's own credits times [scale], to two decimals like usage_credits. */
        @JvmStatic
        fun amount(
            value: Double?,
            scale: Double,
        ): Double? = value?.let { (it * scale * 100).roundToLong() / 100.0 }

        private fun isMonth(payload: CreditsPayload): Boolean = payload.included != null || payload.isUnlimited != null

        private fun positive(value: Double?): Double? = value?.takeIf { it > 0 }

        private fun month(
            json: CreditsPayload,
            scale: Double,
            creditUsd: Double,
        ): AiCredits {
            val used = amount(json.used, scale) ?: 0.0
            val xUsed = amount(json.xUsed, scale) ?: 0.0
            val hasCompletedCharge = json.hasCompletedCharge == true
            val nextImmediate = if (hasCompletedCharge) json.subsequentImmediateChargeUsd else json.firstImmediateChargeUsd
            return AiCredits(
                creditUsd = creditUsd,
                included = amount(json.included, scale) ?: 0.0,
                used = used,
                xUsed = xUsed,
                aiUsed = amount(json.aiUsed, scale) ?: (used - xUsed).coerceAtLeast(0.0),
                billedCredits = amount(json.overageCredits, scale) ?: 0.0,
                month = json.month,
                resetsOn = json.resetsOn,
                isUnlimited = json.isUnlimited == true,
                isBillingAvailable = json.isBillingAvailable == true,
                isUsageBilling = json.isUsageBilling == true,
                monthlyLimit = positive(json.monthlyLimit),
                unbilledUsd = json.unbilledUsd ?: 0.0,
                minimumChargeUsd = positive(json.minimumChargeUsd),
                immediateChargeUsd = positive(json.immediateChargeUsd) ?: positive(nextImmediate),
                hasCompletedCharge = hasCompletedCharge,
                isPaused = json.isPaused == true,
                pauseReason = json.pauseReason,
                isWarning = json.isWarning == true,
                forecast =
                    json.forecast?.let {
                        AiCreditsForecast(
                            credits = amount(it.credits, scale) ?: 0.0,
                            creditsPerDay = amount(it.creditsPerDay, scale) ?: 0.0,
                            runsOutOn = it.runsOutOn,
                            overageUsd = it.overageUsd ?: 0.0,
                        )
                    },
                upgradeCredits = amount(json.upgradeCredits, scale)?.takeIf { it > 0 },
                isManagedByTeamOwner = json.isManagedByTeamOwner == true,
                canManageUsageBilling = json.canManageUsageBilling,
                xFeeds = xFeeds(json.xFeeds, scale, fallbackUsed = xUsed),
            )
        }

        private fun xFeeds(
            json: XFeedsPayload?,
            scale: Double,
            fallbackUsed: Double,
        ): XFeedsUsage {
            if (json == null) return XFeedsUsage(used = fallbackUsed)
            return XFeedsUsage(
                enabled = json.enabled == true,
                canUse = json.canUse == true,
                pauseReason = json.pauseReason,
                used = amount(json.used, scale) ?: fallbackUsed,
                posts = json.posts ?: 0,
                mediaPosts = json.mediaPosts ?: 0,
                quotedPosts = json.quotedPosts ?: 0,
                feeds =
                    json.feeds.orEmpty().mapNotNull { feed ->
                        val id = feed.feedId?.takeIf { it > 0 } ?: return@mapNotNull null
                        XFeedUsage(
                            feedId = id,
                            feedTitle = feed.feedTitle?.takeIf { it.isNotBlank() },
                            posts = feed.posts ?: 0,
                            credits = amount(feed.credits, scale) ?: 0.0,
                        )
                    },
            )
        }

        /** usage_credits.x_feeds.teammates as sent, in its order; a missing or null list is none, and a blank username none. */
        private fun teammates(json: XFeedsPayload?): List<XTeammateShare> =
            json?.teammates.orEmpty().filterNotNull().map { share ->
                XTeammateShare(
                    username = share.username?.takeIf { it.isNotBlank() },
                    posts = share.posts ?: 0,
                    credits = amount(share.credits, scale = 1.0) ?: 0.0,
                )
            }

        /** usage_credits.prices, or the prices /reader/add_url sends alone as usage_credits_prices. */
        @JvmStatic
        fun prices(json: CreditPricesPayload?): UsageCreditPrices? {
            val creditUsd = positive(json?.creditUsd) ?: return null
            return UsageCreditPrices(
                creditUsd = creditUsd,
                textStoriesPerCredit = positive(json?.textClassifierStoriesPerCredit),
                imageStoriesPerCredit = positive(json?.imageClassifierStoriesPerCredit),
                xPostCredits = positive(json?.xPostCredits),
                xMediaPostCredits = positive(json?.xMediaPostCredits),
                xQuotedPostCredits = positive(json?.xQuotedPostCredits),
                relevanceStoriesPerCredit = positive(json?.relevanceStoriesPerCredit),
                // A percent of 0 is still a percent the server sent.
                relevanceIncludedPercent = json?.relevanceIncludedPercent,
            )
        }

        private fun planCredits(json: PlanCreditsPayload?): PlanCredits? {
            val premium = json?.premium ?: return null
            val archive = json.archive ?: return null
            val pro = json.pro ?: return null
            return PlanCredits(premium = premium, archive = archive, pro = pro)
        }
    }
}
