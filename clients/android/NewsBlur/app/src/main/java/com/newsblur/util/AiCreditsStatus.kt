package com.newsblur.util

import androidx.annotation.PluralsRes
import androidx.annotation.StringRes
import com.newsblur.R
import com.newsblur.network.domain.AiCredits
import com.newsblur.network.domain.UsageInvoice
import com.newsblur.team.TeamPlanViewer
import kotlin.math.roundToInt

/** Which usage credit state a reader is in this month. */
enum class AiCreditsStage {
    // No credits to show: a self-hosted server that counts none, or nothing synced yet.
    HIDDEN,

    // A free account without usage billing: classifiers save and test, but only run on Premium.
    FREE,
    RUNNING,

    // Near the end of the plan's credits, where classifiers will pause.
    WARNING,

    // Usage billing keeps classifiers and X feeds running past the plan's credits.
    USAGE_BILLING,

    // The month's credits are used and classifiers wait for the 1st.
    PAUSED_CREDITS,

    // Usage billing reached the reader's monthly limit.
    PAUSED_LIMIT,
}

/** Where a credit state's button leads. */
enum class AiCreditsAction {
    // The Premium upgrade screen, through Google Play.
    UPGRADE,

    // activity/AiCreditsActivity.kt's usage billing card, to set it up on Stripe.
    SET_UP_BILLING,

    // AiCreditsActivity.kt's monthly limit field.
    CHANGE_LIMIT,
}

/** The plan whose credits a month includes, named in "100 came with Premium Archive". */
enum class AiCreditsPlan {
    PREMIUM,
    ARCHIVE,
    PRO,
}

/** Who pays for the month's credits, for a reader with usage billing. */
enum class AiCreditsExplain {
    // A plan without credits: every credit is billed.
    BILLED_ONLY,

    // Everything so far came with the plan.
    WITHIN_PLAN,

    // The plan's credits are used and the rest are billed.
    PAST_PLAN,
}

/** Where the plan's credits end at the reader's pace, for a reader without usage billing. */
sealed interface AiCreditsForecastLine {
    data class RunsOut(
        val date: String,
    ) : AiCreditsForecastLine

    data class Pace(
        val credits: Double,
    ) : AiCreditsForecastLine
}

/**
 * The pause or warning for a month and its one action, as describe() in
 * media/js/newsblur/reader/reader_ai_credits.js decides it: a pause names when classifiers run
 * again, usage billing near its limit says so, and otherwise the plan's pace. [keepsRunning] marks
 * the warning's offer, worded "Keep classifiers running" rather than "Turn on usage billing".
 */
data class AiCreditsDescription(
    val pause: AiCreditsStage? = null,
    val closeToLimit: Boolean = false,
    val forecast: AiCreditsForecastLine? = null,
    val action: AiCreditsAction? = null,
    val keepsRunning: Boolean = false,
    // A teammate on a team, where the owner would have [action]: the team owner's line in its place (describe()).
    val teamOwnerManages: Boolean = false,
) {
    val isEmpty: Boolean
        get() = pause == null && !closeToLimit && forecast == null && action == null && !teamOwnerManages
}

/** A row of the rate card, in credits. */
enum class AiCreditsRateKind {
    X_POST,
    X_MEDIA_POST,
    X_QUOTED_POST,

    // The amount is stories per credit.
    TEXT_CLASSIFIER,
    IMAGE_CLASSIFIER,

    // Sort by relevance's AI matching, also in stories per credit.
    SORT_BY_RELEVANCE,
}

data class AiCreditsRate(
    val kind: AiCreditsRateKind,
    val amount: Double,
)

/** A row of the month's breakdown after X feeds: what it's called and the credits it took. */
data class AiCreditsBreakdownRow(
    @StringRes val label: Int,
    val credits: Double,
)

/**
 * A row of the X feeds group in the month's breakdown, a site or a teammate's share, both drawn alike as
 * make_x_usage_row in reader_ai_credits.js draws them: a name and the credits as the server sent them. [name] is shown
 * as sent; when it is null, [unnamed] is the words in its place.
 */
data class AiCreditsXUsageRow(
    val name: String?,
    @StringRes val unnamed: Int? = null,
    val credits: Double,
)

/** The line under the rate card while it prices Sort by relevance: one of four whole sentences. */
data class AiCreditsRelevanceHelp(
    @StringRes val text: Int,
    // The percent for the sentence's %1$s, such as 80, or null when the server didn't send one and [text] has no pause.
    val pausePercent: Double?,
)

/**
 * AiCreditsStatus.kt: reads network/domain/AiCredits.kt into what the trainer's natural language
 * classifier card (fragment/AiClassifierSections.kt), the usage credits screen
 * (activity/AiCreditsActivity.kt) and the Premium screen show, so every screen agrees on the state.
 * The words live in util/AiCreditsText.kt and the meter in util/AiCreditsMeter.kt. Every price and
 * plan amount comes from the server's payload: nothing here knows one of its own.
 */
object AiCreditsStatus {
    const val PAUSE_PLAN = "plan"
    const val PAUSE_CREDITS = "credits"
    const val PAUSE_LIMIT = "limit"

    @JvmStatic
    fun stage(credits: AiCredits?): AiCreditsStage =
        when {
            credits == null || credits.isUnlimited -> AiCreditsStage.HIDDEN
            credits.pauseReason == PAUSE_PLAN -> AiCreditsStage.FREE
            credits.pauseReason == PAUSE_LIMIT -> AiCreditsStage.PAUSED_LIMIT
            // A pause this build doesn't know yet still says classifiers are paused.
            credits.pauseReason == PAUSE_CREDITS || credits.isPaused -> AiCreditsStage.PAUSED_CREDITS
            credits.isUsageBilling -> AiCreditsStage.USAGE_BILLING
            credits.isWarning -> AiCreditsStage.WARNING
            else -> AiCreditsStage.RUNNING
        }

    /** Whether classifiers score stories this month, so a site's estimate is worth showing. */
    @JvmStatic
    fun isRunning(credits: AiCredits?): Boolean =
        when (stage(credits)) {
            AiCreditsStage.RUNNING, AiCreditsStage.WARNING, AiCreditsStage.USAGE_BILLING -> true
            else -> false
        }

    /**
     * Premium Archive's monthly credits, which the server sends only while the plan is Premium
     * alone (apps/analyzer/ai_credits.py upgrade_credits), or null for no upgrade line.
     */
    @JvmStatic
    fun upgradeCredits(credits: AiCredits?): Double? = credits?.takeUnless { it.isUnlimited }?.upgradeCredits?.takeIf { it > 0 }

    /** The month's credits at the last week's pace, never less than what's used. */
    @JvmStatic
    fun forecastCredits(credits: AiCredits): Double = maxOf(credits.forecast?.credits ?: credits.used, credits.used)

    /** The monthly limit in credits, or null without usage billing or a limit. */
    @JvmStatic
    fun limitCredits(credits: AiCredits): Double? {
        val limit = credits.monthlyLimit ?: return null
        if (!credits.isUsageBilling || credits.creditUsd <= 0) return null
        return limit / credits.creditUsd
    }

    /**
     * Whether the month's figure counts against the plan, "85 of your plan's 100 credits used",
     * rather than "66 credits this month". A batch of stories that crosses the plan's line is
     * charged whole, so a paused month can end a little past it, and then it reads as the month.
     */
    @JvmStatic
    fun figureCountsPlan(credits: AiCredits): Boolean = !credits.isUsageBilling && credits.included > 0 && credits.used <= credits.included

    /** Who pays for the month's credits with usage billing, or null without it. */
    @JvmStatic
    fun explain(credits: AiCredits): AiCreditsExplain? =
        when {
            !credits.isUsageBilling -> null
            credits.included <= 0 -> AiCreditsExplain.BILLED_ONLY
            credits.billedCredits <= 0 && credits.used <= credits.included -> AiCreditsExplain.WITHIN_PLAN
            else -> AiCreditsExplain.PAST_PLAN
        }

    /**
     * The plan whose credits the month includes. The payload's plan_credits decide it, so it
     * always agrees with included, as plan_name in media/js/newsblur/reader/reader_ai_credits.js
     * does, and the account's plan when the payload can't say.
     */
    @JvmStatic
    fun planName(
        credits: AiCredits,
        isPro: Boolean,
        isArchive: Boolean,
    ): AiCreditsPlan? {
        if (credits.included <= 0) return null
        credits.planCredits?.let {
            if (credits.included == it.pro) return AiCreditsPlan.PRO
            if (credits.included == it.archive) return AiCreditsPlan.ARCHIVE
        }
        return when {
            isPro -> AiCreditsPlan.PRO
            isArchive -> AiCreditsPlan.ARCHIVE
            else -> AiCreditsPlan.PREMIUM
        }
    }

    /**
     * Whether these are a team's credits, for a teammate (isManagedByTeamOwner) or for the team's owner, whom only the
     * profile names ([viewer]), as reader_ai_credits.js is_team_x_billing reads NEWSBLUR.Globals.team_role. The one rule
     * that picks the team's words on the credits screen, in the trainer and on the Premium screen: "your team's plan",
     * the X note's "Your team pays once", and Sort by relevance's help line. An account on no team is neither.
     */
    @JvmStatic
    fun isTeamCredits(
        credits: AiCredits,
        viewer: TeamPlanViewer,
    ): Boolean = credits.isManagedByTeamOwner || (viewer.onTeam && viewer.owner)

    /**
     * The plan the sentence under the month's figure names ("100 came with Premium Archive"), as a string resource, or
     * null for a plan without credits. On a team's credits it is "your team's plan", sized for the team's people, for
     * its owner and a teammate alike, as plan_name in reader_ai_credits.js says it.
     */
    @JvmStatic
    @StringRes
    fun explainPlan(
        credits: AiCredits,
        isPro: Boolean,
        isArchive: Boolean,
        viewer: TeamPlanViewer,
    ): Int? {
        val plan = planName(credits, isPro, isArchive) ?: return null
        if (isTeamCredits(credits, viewer)) return R.string.ai_credits_plan_team
        return when (plan) {
            AiCreditsPlan.PREMIUM -> R.string.ai_credits_plan_premium
            AiCreditsPlan.ARCHIVE -> R.string.ai_credits_plan_archive
            AiCreditsPlan.PRO -> R.string.ai_credits_plan_pro
        }
    }

    /**
     * The sentence for credits past the plan's (AiCreditsExplain.PAST_PLAN). A teammate's are billed to the team's owner,
     * never to them (figure_explain_text in reader_ai_credits.js); everyone else's, the team's owner's included, are
     * billed at a credit's price.
     */
    @JvmStatic
    @PluralsRes
    fun pastPlanSentence(credits: AiCredits): Int =
        if (credits.isManagedByTeamOwner) R.plurals.ai_credits_explain_past_team_owner else R.plurals.ai_credits_explain_past

    /** A plan's monthly credits as the server sent them, or null so the plan list names no number. */
    @JvmStatic
    fun planCredits(
        credits: AiCredits?,
        plan: AiCreditsPlan,
    ): Double? {
        val plans = credits?.planCredits ?: return null
        val amount =
            when (plan) {
                AiCreditsPlan.PREMIUM -> plans.premium
                AiCreditsPlan.ARCHIVE -> plans.archive
                AiCreditsPlan.PRO -> plans.pro
            }
        return amount.takeIf { it > 0 }
    }

    /** Where the plan's credits end at the reader's pace, or null when there's nothing to say. */
    @JvmStatic
    fun forecastLine(credits: AiCredits): AiCreditsForecastLine? {
        val forecast = credits.forecast ?: return null
        if (credits.isPaused) return null
        forecast.runsOutOn?.let { return AiCreditsForecastLine.RunsOut(it) }
        val projected = Math.round(forecastCredits(credits))
        return if (projected > Math.round(credits.used)) AiCreditsForecastLine.Pace(projected.toDouble()) else null
    }

    /** What usage billing would add this month at the reader's pace, in credits, or null for nothing. */
    @JvmStatic
    fun forecastOverCredits(credits: AiCredits): Double? {
        if (credits.forecast == null) return null
        return (forecastCredits(credits) - credits.included).takeIf { it > 0 }
    }

    /**
     * The pause or warning for the month and its one action. [offersBilling] is
     * util/UsageBillingFeature.kt's switch: while it's off a paused reader learns when classifiers
     * run again and nothing more, and nothing offers usage billing or its limit.
     */
    @JvmStatic
    fun describe(
        credits: AiCredits,
        offersBilling: Boolean = UsageBillingFeature.ENABLED,
    ): AiCreditsDescription {
        val description = describeMonth(credits, offersBilling)
        // AiCreditsStatus.kt: on a team only the owner manages usage billing. Where the owner would have the
        // description's button, a teammate has none and reads "Your team's owner manages usage billing for the
        // team's credits." instead (AiCreditsDescription.teamOwnerManages).
        if (!credits.isManagedByTeamOwner || description.action == null) return description
        return description.copy(action = null, keepsRunning = false, teamOwnerManages = true)
    }

    private fun describeMonth(
        credits: AiCredits,
        offersBilling: Boolean,
    ): AiCreditsDescription =
        when (stage(credits)) {
            AiCreditsStage.HIDDEN, AiCreditsStage.FREE -> AiCreditsDescription()
            AiCreditsStage.PAUSED_LIMIT ->
                AiCreditsDescription(
                    pause = AiCreditsStage.PAUSED_LIMIT,
                    action = AiCreditsAction.CHANGE_LIMIT.takeIf { offersBilling },
                )
            AiCreditsStage.PAUSED_CREDITS -> {
                val offers = offersBilling && credits.isBillingAvailable && !credits.isUsageBilling
                AiCreditsDescription(pause = AiCreditsStage.PAUSED_CREDITS, action = AiCreditsAction.SET_UP_BILLING.takeIf { offers })
            }
            AiCreditsStage.USAGE_BILLING ->
                if (credits.isWarning && credits.monthlyLimit != null) {
                    AiCreditsDescription(closeToLimit = true, action = AiCreditsAction.CHANGE_LIMIT.takeIf { offersBilling })
                } else {
                    AiCreditsDescription()
                }
            AiCreditsStage.RUNNING, AiCreditsStage.WARNING -> {
                val offers = credits.isWarning && offersBilling && credits.isBillingAvailable
                AiCreditsDescription(
                    forecast = forecastLine(credits),
                    action = AiCreditsAction.SET_UP_BILLING.takeIf { offers },
                    keepsRunning = offers,
                )
            }
        }

    /**
     * The rate card's rows, from the prices the server sent: X posts while the server has X feeds,
     * then each classifier, then Sort by relevance's AI matching while the month has a figure for it
     * (relevanceUsed, 0 included), as make_rates_preference in reader_ai_credits.js. A price the
     * payload left out has no row.
     */
    @JvmStatic
    fun rates(credits: AiCredits): List<AiCreditsRate> {
        val prices = credits.prices ?: return emptyList()
        return buildList {
            if (credits.xFeeds.enabled) {
                prices.xPostCredits?.let { add(AiCreditsRate(AiCreditsRateKind.X_POST, it)) }
                prices.xMediaPostCredits?.let { add(AiCreditsRate(AiCreditsRateKind.X_MEDIA_POST, it)) }
                prices.xQuotedPostCredits?.let { add(AiCreditsRate(AiCreditsRateKind.X_QUOTED_POST, it)) }
            }
            prices.textStoriesPerCredit?.let { add(AiCreditsRate(AiCreditsRateKind.TEXT_CLASSIFIER, it)) }
            prices.imageStoriesPerCredit?.let { add(AiCreditsRate(AiCreditsRateKind.IMAGE_CLASSIFIER, it)) }
            if (credits.relevanceUsed != null) {
                prices.relevanceStoriesPerCredit?.let { add(AiCreditsRate(AiCreditsRateKind.SORT_BY_RELEVANCE, it)) }
            }
        }
    }

    /**
     * The note under the rate card's X rows while the server has X feeds, as whole sentences, or none without X feeds.
     * On a team's credits (isTeamCredits) it goes on to say the team pays once for a feed's posts, however many
     * teammates follow it (utils/twitter_fetcher.py charge_x_feed_subscribers), as make_rates_preference in
     * reader_ai_credits.js says it.
     */
    @JvmStatic
    fun ratesXNote(
        credits: AiCredits,
        viewer: TeamPlanViewer,
    ): List<Int> =
        when {
            !credits.xFeeds.enabled -> emptyList()
            isTeamCredits(credits, viewer) -> listOf(R.string.ai_credits_rates_x_note, R.string.ai_credits_rates_x_note_team)
            else -> listOf(R.string.ai_credits_rates_x_note)
        }

    /**
     * The line under the rate card while it has Sort by relevance's row, or null: matching spends only the credits the
     * plan includes and is never billed (apps/analyzer/ai_credits.py INCLUDED_ONLY_FEATURES), and pauses for the month
     * once the share of them the server sends is used, a sentence left out when it sends none. On a team they are the
     * team's plan's credits, for a teammate (isManagedByTeamOwner) and for the team's owner, whom only the profile
     * names ([viewer]), as reader_ai_credits.js is_team_x_billing reads NEWSBLUR.Globals.team_role.
     */
    @JvmStatic
    fun relevanceHelp(
        credits: AiCredits,
        viewer: TeamPlanViewer,
    ): AiCreditsRelevanceHelp? {
        if (rates(credits).none { it.kind == AiCreditsRateKind.SORT_BY_RELEVANCE }) return null
        val team = isTeamCredits(credits, viewer)
        val percent = credits.prices?.relevanceIncludedPercent
        val text =
            when {
                percent == null && team -> R.string.ai_credits_relevance_help_team
                percent == null -> R.string.ai_credits_relevance_help
                team -> R.string.ai_credits_relevance_help_team_pauses
                else -> R.string.ai_credits_relevance_help_pauses
            }
        return AiCreditsRelevanceHelp(text, percent)
    }

    /**
     * The month's breakdown after X feeds: natural language classifiers, then Sort by relevance's AI matching while the
     * month has a figure for it (0 included), as make_breakdown in reader_ai_credits.js. The classifiers row reads
     * classifierUsed, which leaves matching out, so the rows add up to the month. A server without it sends aiUsed,
     * classifiers and matching together, under the classifiers alone.
     */
    @JvmStatic
    fun breakdown(credits: AiCredits): List<AiCreditsBreakdownRow> =
        listOfNotNull(
            AiCreditsBreakdownRow(R.string.ai_credits_breakdown_ai, credits.classifierUsed ?: credits.aiUsed),
            credits.relevanceUsed?.let { AiCreditsBreakdownRow(R.string.ai_credits_sort_by_relevance, it) },
        )

    /** The X feeds group's sites, as the answer lists them, each with its title and credits. */
    @JvmStatic
    fun xFeedRows(credits: AiCredits): List<AiCreditsXUsageRow> =
        credits.xFeeds.feeds.map { AiCreditsXUsageRow(name = it.feedTitle.orEmpty(), credits = it.credits) }

    /**
     * The rows under "Your teammates' own X feeds": what each teammate's own X feeds cost the team this month, in the
     * server's order (most first), without the feeds, which aren't named to the owner. A deleted account reads "A former
     * teammate". Empty, so neither the heading nor a row is drawn, for a teammate (who is sent no list) and while there is
     * no share, as make_x_teammates in reader_ai_credits.js.
     */
    @JvmStatic
    fun xTeammateRows(credits: AiCredits): List<AiCreditsXUsageRow> {
        if (credits.isManagedByTeamOwner) return emptyList()
        return credits.xFeeds.teammates.map {
            AiCreditsXUsageRow(name = it.username, unnamed = R.string.ai_credits_x_former_teammate, credits = it.credits)
        }
    }

    /**
     * The month card's subtitle: Sort by relevance is named among what spends the credits while its rows show
     * (relevanceUsed, 0 included), as make_month_preference in reader_ai_credits.js. Every other month, and the card
     * before the month has loaded, keeps the sentence it always had.
     */
    @JvmStatic
    @StringRes
    fun monthSubtitle(credits: AiCredits?): Int =
        if (credits?.relevanceUsed != null) R.string.ai_credits_month_subtitle_relevance else R.string.ai_credits_month_subtitle

    /** How many credits make a dollar, for "100 credits = $1", or null without a credit price. */
    @JvmStatic
    fun creditsPerDollar(credits: AiCredits): Int? {
        val creditUsd = credits.prices?.creditUsd ?: return null
        return if (creditUsd > 0) (1 / creditUsd).roundToInt() else null
    }

    /** With a limit the meter ends at the limit, so the month's pace in credits past the plan gets its own line. */
    @JvmStatic
    fun paceWithLimitCredits(credits: AiCredits): Double? {
        val limit = limitCredits(credits) ?: return null
        val paceOver = (forecastCredits(credits) - credits.included).coerceAtLeast(0.0).coerceAtMost(limit)
        return paceOver.takeIf { it > credits.billedCredits }
    }

    /** The most recent paid usage billing charge this month, from /profile/usage_billing_history. */
    @JvmStatic
    fun monthCharge(
        credits: AiCredits,
        invoices: List<UsageInvoice>?,
    ): UsageInvoice? {
        val month = credits.month?.takeIf { it.isNotEmpty() } ?: return null
        return invoices.orEmpty().firstOrNull { it.status == "paid" && it.date?.startsWith(month) == true }
    }

    /**
     * The trainer's and the Premium screen's credits: every counted month but a free account's,
     * whose card says so instead.
     */
    @JvmStatic
    fun showsMonth(credits: AiCredits?): Boolean {
        val stage = stage(credits)
        return stage != AiCreditsStage.HIDDEN && stage != AiCreditsStage.FREE
    }
}
