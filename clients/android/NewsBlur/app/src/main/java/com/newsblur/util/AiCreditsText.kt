package com.newsblur.util

import android.content.Context
import android.graphics.Typeface
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.format.DateFormat
import android.text.style.RelativeSizeSpan
import android.text.style.StyleSpan
import com.newsblur.R
import com.newsblur.network.domain.AiCredits
import java.text.NumberFormat
import java.text.ParseException
import java.text.SimpleDateFormat
import java.util.Locale

/** The words for one AiCreditsDescription: a title, lines, and the action's label and note. */
data class AiCreditsDescriptionText(
    val title: String? = null,
    val lines: List<String> = emptyList(),
    val actionLabel: String? = null,
    val actionNote: String? = null,
)

/**
 * AiCreditsText.kt: the usage credit wording from strings.xml, filled in with the reader's
 * numbers, dollars and dates in the app's language, for view/AiCreditsMonthView.kt,
 * activity/AiCreditsActivity.kt, fragment/AiClassifierSections.kt and the Premium screen. Which
 * sentence applies comes from util/AiCreditsStatus.kt and util/AiCreditsMeter.kt, and every
 * sentence matches media/js/newsblur/reader/reader_ai_credits.js.
 */
class AiCreditsText(
    private val context: Context,
) {
    private val resources = context.resources

    // The app's language, which the in-app language preference can set apart from the device's.
    val locale: Locale
        get() = resources.configuration.locales[0]

    /** "12,340", or "Less than 1" for a fraction of a credit. */
    fun credits(value: Double): String = AiCreditsFormat.credits(value, locale, context.getString(R.string.ai_credits_less_than_one))

    /** [credits] for the middle of a sentence: "less than 1". */
    fun creditsInSentence(value: Double): String =
        AiCreditsFormat.credits(value, locale, context.getString(R.string.ai_credits_less_than_one_in_sentence))

    /** "12 credits", "1 credit", "Less than 1 credit". */
    fun creditsCount(value: Double): String =
        resources.getQuantityString(R.plurals.ai_credits_value_credits, AiCreditsFormat.pluralCount(value), credits(value))

    fun dollars(amount: Double): String = UsageBilling.formatDollars(amount, locale)

    /** A credit amount as the number of cents it costs, "1" for "1¢". */
    fun cents(
        credits: Double,
        creditUsd: Double,
    ): String = AiCreditsFormat.cents(credits, creditUsd, locale)

    /** What one credit costs in cents. */
    fun creditCents(credits: AiCredits): String = cents(1.0, credits.creditUsd)

    /** A YYYY-MM-DD date as a short month and day, such as Dec 1. */
    fun shortDate(iso: String?): String = formatDate(iso, "MMMd")

    fun formatDate(
        iso: String?,
        skeleton: String,
    ): String {
        val date =
            try {
                iso?.takeIf { it.length >= 10 }?.let { SimpleDateFormat("yyyy-MM-dd", Locale.US).parse(it.substring(0, 10)) }
            } catch (_: ParseException) {
                null
            } ?: return ""
        return SimpleDateFormat(DateFormat.getBestDateTimePattern(locale, skeleton), locale).format(date)
    }

    fun planName(plan: AiCreditsPlan): String =
        context.getString(
            when (plan) {
                AiCreditsPlan.PREMIUM -> R.string.ai_credits_plan_premium
                AiCreditsPlan.ARCHIVE -> R.string.ai_credits_plan_archive
                AiCreditsPlan.PRO -> R.string.ai_credits_plan_pro
            },
        )

    // The month figure

    /**
     * "66 credits this month", or "85 of your plan's 100 credits used" without usage billing,
     * with the used credits [numberScale] times the sentence's size.
     */
    fun figure(
        credits: AiCredits,
        numberScale: Float,
    ): CharSequence {
        val number = Arg(credits(credits.used), RelativeSizeSpan(numberScale))
        return if (AiCreditsStatus.figureCountsPlan(credits)) {
            compose(listOf(number, Arg(credits(credits.included)))) { m ->
                resources.getQuantityString(R.plurals.ai_credits_figure_plan, AiCreditsFormat.pluralCount(credits.included), m[0], m[1])
            }
        } else {
            compose(listOf(number)) { m ->
                resources.getQuantityString(R.plurals.ai_credits_figure_month, AiCreditsFormat.pluralCount(credits.used), m[0])
            }
        }
    }

    /** "Resets Dec 1". */
    fun resets(credits: AiCredits): String = context.getString(R.string.ai_credits_resets, shortDate(credits.resetsOn))

    /** Who pays for the month's credits, with usage billing, or null without it. */
    fun explain(
        credits: AiCredits,
        isPro: Boolean,
        isArchive: Boolean,
    ): String? {
        val explain = AiCreditsStatus.explain(credits) ?: return null
        val cost = dollars(credits.usd(credits.billedCredits))
        val plan = AiCreditsStatus.planName(credits, isPro, isArchive)?.let(::planName).orEmpty()
        return when (explain) {
            AiCreditsExplain.BILLED_ONLY -> context.getString(R.string.ai_credits_explain_billed, creditCents(credits), cost)
            AiCreditsExplain.WITHIN_PLAN ->
                resources.getQuantityString(
                    R.plurals.ai_credits_explain_within,
                    AiCreditsFormat.pluralCount(credits.included),
                    credits(credits.included),
                    plan,
                )
            AiCreditsExplain.PAST_PLAN ->
                resources.getQuantityString(
                    R.plurals.ai_credits_explain_past,
                    AiCreditsFormat.pluralCount(credits.billedCredits),
                    credits(credits.included),
                    plan,
                    creditsInSentence(credits.billedCredits),
                    creditCents(credits),
                    cost,
                )
        }
    }

    // The meter's captions

    fun planCaption(caption: AiCreditsPlanCaption): String =
        when (caption) {
            is AiCreditsPlanCaption.AllUsed ->
                resources.getQuantityString(
                    R.plurals.ai_credits_meter_plan_all,
                    AiCreditsFormat.pluralCount(caption.included),
                    credits(caption.included),
                )
            is AiCreditsPlanCaption.Partial ->
                context.getString(R.string.ai_credits_meter_plan_partial, creditsInSentence(caption.used), credits(caption.included))
        }

    /** The budget's caption, with what's billed in bold, as the web's captions have it. */
    fun budgetCaption(
        caption: AiCreditsBudgetCaption,
        credits: AiCredits,
    ): CharSequence {
        val day = shortDate(credits.resetsOn)
        return when (caption) {
            AiCreditsBudgetCaption.NoneLeft -> context.getString(R.string.ai_credits_meter_none_left, day)
            is AiCreditsBudgetCaption.Left ->
                resources.getQuantityString(
                    R.plurals.ai_credits_meter_left,
                    AiCreditsFormat.pluralCount(caption.remaining),
                    credits(caption.remaining),
                    day,
                )
            is AiCreditsBudgetCaption.OfLimit ->
                compose(listOf(bold(dollars(caption.billedUsd)), Arg(dollars(caption.limitUsd)))) { m ->
                    context.getString(R.string.ai_credits_meter_of_limit, m[0], m[1])
                }
            is AiCreditsBudgetCaption.Billed ->
                compose(listOf(bold(dollars(caption.billedUsd)))) { m -> context.getString(R.string.ai_credits_meter_billed, m[0]) }
            is AiCreditsBudgetCaption.BilledWithPace ->
                compose(listOf(bold(dollars(caption.billedUsd)), Arg(dollars(caption.forecastUsd)), Arg(day))) { m ->
                    context.getString(R.string.ai_credits_meter_billed_pace, m[0], m[1], m[2])
                }
        }
    }

    // Pauses, warnings, pace

    /**
     * The words for the month's pause or warning. [onCreditsScreen] leaves the month's cost out
     * of the offer's note, since the usage billing section right below already says it, and a
     * teammate's team owner line for the same reason.
     */
    fun description(
        credits: AiCredits,
        description: AiCreditsDescription,
        onCreditsScreen: Boolean,
    ): AiCreditsDescriptionText {
        val day = shortDate(credits.resetsOn)
        val limit = dollars(credits.monthlyLimit ?: 0.0)
        val title =
            when (description.pause) {
                AiCreditsStage.PAUSED_CREDITS -> context.getString(R.string.ai_credits_paused_until, day)
                AiCreditsStage.PAUSED_LIMIT -> context.getString(R.string.ai_credits_paused_limit, limit, day)
                else -> null
            }
        val lines =
            buildList {
                if (description.closeToLimit) add(context.getString(R.string.ai_credits_close_to_limit, limit))
                description.forecast?.let { add(forecastLine(it)) }
                // AiCreditsText.kt: a teammate's line where the owner's button would be. The credits screen's usage
                // billing section says it already, so the month there leaves it out.
                if (description.teamOwnerManages && !onCreditsScreen) add(teamOwnerManages())
            }
        val cents = creditCents(credits)
        val (label, note) =
            when (description.action) {
                null -> null to null
                AiCreditsAction.CHANGE_LIMIT -> context.getString(R.string.ai_credits_change_limit) to null
                AiCreditsAction.UPGRADE -> context.getString(R.string.ai_credits_upgrade) to null
                AiCreditsAction.SET_UP_BILLING ->
                    if (description.keepsRunning) {
                        val cost = if (onCreditsScreen) null else forecastCost(credits)
                        context.getString(R.string.ai_credits_keep_running) to
                            listOfNotNull(context.getString(R.string.ai_credits_keep_running_note, cents), cost).joinToString(" ")
                    } else {
                        context.getString(R.string.ai_credits_turn_on_billing) to context.getString(R.string.ai_credits_turn_on_note, cents)
                    }
            }
        return AiCreditsDescriptionText(title, lines, label, note)
    }

    private fun forecastLine(line: AiCreditsForecastLine): String =
        when (line) {
            is AiCreditsForecastLine.RunsOut -> context.getString(R.string.ai_credits_runs_out, shortDate(line.date))
            is AiCreditsForecastLine.Pace ->
                resources.getQuantityString(
                    R.plurals.ai_credits_pace_month,
                    AiCreditsFormat.pluralCount(line.credits),
                    credits(line.credits),
                )
        }

    /** "About $0.62 this month at your pace.", or null when usage billing wouldn't add anything. */
    fun forecastCost(credits: AiCredits): String? =
        AiCreditsStatus.forecastOverCredits(credits)?.let {
            context.getString(R.string.ai_credits_billing_forecast, dollars(credits.usd(it)))
        }

    /** "Upgrade to Premium Archive for 100 credits a month." on Premium alone, or null on any other plan. */
    fun upgrade(credits: AiCredits?): String? =
        AiCreditsStatus.upgradeCredits(credits)?.let {
            resources.getQuantityString(R.plurals.ai_credits_upgrade_archive, AiCreditsFormat.pluralCount(it), credits(it))
        }

    // A free account

    /** "Premium includes 10 credits a month, ...", or null when the server didn't send each plan's credits. */
    fun planAmounts(credits: AiCredits?): String? {
        val plans = credits?.planCredits ?: return null
        return context.getString(R.string.ai_credits_plan_amounts, credits(plans.premium), credits(plans.archive), credits(plans.pro))
    }

    /**
     * A free account's line: classifiers wait for Premium, and, on the credits screen where usage
     * billing is offered, X feeds wait for usage billing.
     */
    fun freePlan(
        credits: AiCredits?,
        mentionsXFeeds: Boolean,
    ): String =
        listOfNotNull(
            context.getString(R.string.ai_credits_plan_only_premium),
            planAmounts(credits),
            context.getString(R.string.ai_credits_x_any_plan).takeIf { mentionsXFeeds },
        ).joinToString(" ")

    /** What a text or image classifier on this site spends a month, or null without stories to estimate from. */
    fun estimate(
        creditsPerMonth: Double,
        imagePrompt: Boolean,
    ): String? {
        if (AiCreditsFormat.isUnderOne(creditsPerMonth)) {
            return context.getString(
                if (imagePrompt) R.string.ai_credits_image_estimate_under_one else R.string.ai_credits_text_estimate_under_one,
            )
        }
        if (creditsPerMonth <= 0) return null
        val res = if (imagePrompt) R.plurals.ai_credits_image_estimate else R.plurals.ai_credits_text_estimate
        return resources.getQuantityString(res, AiCreditsFormat.pluralCount(creditsPerMonth), credits(creditsPerMonth))
    }

    // The rate card

    /** "1 credit = 1¢, so 100 credits = $1.", or null without a credit price. */
    fun rateEquals(credits: AiCredits): String? {
        val prices = credits.prices ?: return null
        val perDollar = AiCreditsStatus.creditsPerDollar(credits) ?: return null
        return context.getString(
            R.string.ai_credits_rate_equals,
            cents(1.0, prices.creditUsd),
            NumberFormat.getIntegerInstance(locale).format(perDollar),
            UsageBilling.formatWholeDollars(1.0, locale),
        )
    }

    fun rateLabel(kind: AiCreditsRateKind): String =
        context.getString(
            when (kind) {
                AiCreditsRateKind.X_POST -> R.string.ai_credits_rate_x_post_label
                AiCreditsRateKind.X_MEDIA_POST -> R.string.ai_credits_rate_x_media_label
                AiCreditsRateKind.X_QUOTED_POST -> R.string.ai_credits_rate_x_quoted_label
                AiCreditsRateKind.TEXT_CLASSIFIER -> R.string.ai_credits_rate_text_label
                AiCreditsRateKind.IMAGE_CLASSIFIER -> R.string.ai_credits_rate_image_label
                AiCreditsRateKind.SORT_BY_RELEVANCE -> R.string.ai_credits_sort_by_relevance
            },
        )

    fun rateValue(rate: AiCreditsRate): String =
        when (rate.kind) {
            AiCreditsRateKind.X_POST, AiCreditsRateKind.X_MEDIA_POST -> creditsCount(rate.amount)
            AiCreditsRateKind.X_QUOTED_POST ->
                resources.getQuantityString(R.plurals.ai_credits_rate_more, AiCreditsFormat.pluralCount(rate.amount), credits(rate.amount))
            AiCreditsRateKind.TEXT_CLASSIFIER, AiCreditsRateKind.IMAGE_CLASSIFIER, AiCreditsRateKind.SORT_BY_RELEVANCE ->
                resources.getQuantityString(
                    R.plurals.ai_credits_rate_stories,
                    AiCreditsFormat.pluralCount(rate.amount),
                    NumberFormat.getNumberInstance(locale).format(rate.amount),
                )
        }

    /** The line under the rate card for Sort by relevance (AiCreditsStatus.relevanceHelp), its percent in the app's language. */
    fun relevanceHelp(help: AiCreditsRelevanceHelp): String =
        help.pausePercent?.let { context.getString(help.text, AiCreditsFormat.percent(it, locale)) } ?: context.getString(help.text)

    // Usage billing

    /** On a team, in place of every usage billing control a teammate may not use (AiCredits.isManagedByTeamOwner). */
    fun teamOwnerManages(): String = context.getString(R.string.ai_credits_team_owner_manages)

    /** "Usage billing is on. Credits past your plan's 100 are billed at 1¢ each." */
    fun billingOn(credits: AiCredits): String =
        if (credits.included > 0) {
            resources.getQuantityString(
                R.plurals.usage_billing_on_rate,
                AiCreditsFormat.pluralCount(credits.included),
                credits(credits.included),
                creditCents(credits),
            )
        } else {
            context.getString(R.string.usage_billing_on_rate_no_plan, creditCents(credits))
        }

    fun monthCharge(
        amount: Double,
        date: String?,
    ): String = context.getString(R.string.usage_billing_month_charge, dollars(amount), shortDate(date))

    /** What usage billing hasn't charged yet, and when it will be, or null with nothing waiting or no charge amounts. */
    fun waiting(credits: AiCredits): String? {
        if (credits.unbilledUsd <= 0) return null
        val immediate = credits.immediateChargeUsd ?: return null
        val minimum = credits.minimumChargeUsd ?: return null
        return context.getString(R.string.usage_billing_waiting, dollars(credits.unbilledUsd), dollars(immediate), dollars(minimum))
    }

    /** When the card is charged, or null from a server that doesn't send the charge amounts. */
    fun cadence(credits: AiCredits): String? {
        val immediate = credits.immediateChargeUsd ?: return null
        val minimum = credits.minimumChargeUsd ?: return null
        return context.getString(R.string.usage_billing_cadence, dollars(immediate), dollars(minimum))
    }

    /** With a monthly limit, what the month comes to at the reader's pace, when that's more than what's billed. */
    fun pace(credits: AiCredits): String? =
        AiCreditsStatus.paceWithLimitCredits(credits)?.let { context.getString(R.string.usage_billing_pace, dollars(credits.usd(it))) }

    fun offer(credits: AiCredits): String = context.getString(R.string.usage_billing_offer, creditCents(credits))

    fun offNote(credits: AiCredits): String? =
        credits.minimumChargeUsd?.let { context.getString(R.string.usage_billing_off_note, dollars(it)) }

    fun limit(credits: AiCredits): String =
        credits.monthlyLimit?.let { context.getString(R.string.usage_billing_limit_read_only, dollars(it)) }
            ?: context.getString(R.string.usage_billing_no_limit)

    // Spans

    private class Arg(
        val value: String,
        vararg val spans: Any,
    )

    private fun bold(value: String) = Arg(value, StyleSpan(Typeface.BOLD))

    /**
     * Formats a string with a marker in place of each argument, then puts each argument in its
     * marker's place with its spans (AiCreditsFormat.place), so a translation can put the number anywhere.
     */
    private fun compose(
        args: List<Arg>,
        format: (Array<String>) -> String,
    ): CharSequence {
        val placed = AiCreditsFormat.place(format(AiCreditsFormat.markers(args.size)), args.map { it.value })
        val out = SpannableStringBuilder(placed.text)
        args.forEachIndexed { index, arg ->
            val range = placed.ranges[index] ?: return@forEachIndexed
            arg.spans.forEach { out.setSpan(it, range.start, range.end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE) }
        }
        return out
    }
}
