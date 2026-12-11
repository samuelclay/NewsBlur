package com.newsblur.util

import com.newsblur.network.domain.AiCredits
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.roundToLong

/**
 * How the month's meter measures spending, as make_meter in media/js/newsblur/reader/reader_ai_credits.js:
 * against the plan's credits alone without usage billing (QUOTA), where classifiers really pause;
 * against the monthly limit with one (BUDGET); and with usage billing but no limit (OPEN), a
 * billing stretch with no far end that fades out past the reader's pace.
 */
enum class AiCreditsMeterMode {
    QUOTA,
    BUDGET,
    OPEN,
}

/** The meter's color: green while credits last, amber near the end, red when classifiers are paused. */
enum class AiCreditsTone {
    OK,
    WARN,
    OUT,
}

enum class AiCreditsZoneKind {
    // The plan's credits.
    PLAN,

    // Credits past the plan's that usage billing charges.
    BILLING,
}

/**
 * One stretch of the meter. [share] is its part of the bar's width; [fill] and [forecast] are
 * parts of the zone itself, what's used so far and where the reader's pace lands by month's end.
 */
data class AiCreditsMeterZone(
    val kind: AiCreditsZoneKind,
    val share: Double,
    val fill: Double,
    val forecast: Double,
)

/** The plan's caption under a budget or open meter. */
sealed interface AiCreditsPlanCaption {
    data class AllUsed(
        val included: Double,
    ) : AiCreditsPlanCaption

    data class Partial(
        val used: Double,
        val included: Double,
    ) : AiCreditsPlanCaption
}

/** The caption that says in words what the meter draws, which screen readers read instead of the bar. */
sealed interface AiCreditsBudgetCaption {
    // The plan's credits are used or classifiers are paused: "None left until Jan 1".
    data object NoneLeft : AiCreditsBudgetCaption

    data class Left(
        val remaining: Double,
    ) : AiCreditsBudgetCaption

    data class OfLimit(
        val billedUsd: Double,
        val limitUsd: Double,
    ) : AiCreditsBudgetCaption

    data class Billed(
        val billedUsd: Double,
    ) : AiCreditsBudgetCaption

    data class BilledWithPace(
        val billedUsd: Double,
        val forecastUsd: Double,
    ) : AiCreditsBudgetCaption
}

data class AiCreditsMeterLayout(
    val mode: AiCreditsMeterMode,
    val tone: AiCreditsTone,
    val zones: List<AiCreditsMeterZone>,
    val planCaption: AiCreditsPlanCaption?,
    val budgetCaption: AiCreditsBudgetCaption,
) {
    // The open meter's billing stretch fades out, so it never looks like it ends somewhere.
    val fadesOut: Boolean
        get() = mode == AiCreditsMeterMode.OPEN
}

/**
 * AiCreditsMeter.kt: the month's spending against the reader's own budget, never a quota that
 * fills the moment they follow one X feed. view/AiCreditsMeterView.kt draws the zones and
 * view/AiCreditsMonthView.kt writes the captions; both read the numbers from here so the plain
 * JVM tests cover every mode.
 */
object AiCreditsMeter {
    // The plan's stretch keeps a visible width however large the limit is, and never more than half.
    private const val MIN_PLAN_SHARE = 0.08
    private const val MAX_PLAN_SHARE = 0.5

    // An open meter's span reaches this far past the larger of the pace, what's billed, half the
    // plan or twenty credits, so its fill never reaches the end.
    private const val OPEN_HEADROOM = 1.35
    private const val OPEN_MIN_CREDITS = 20.0

    @JvmStatic
    fun tone(credits: AiCredits): AiCreditsTone =
        when {
            credits.isPaused -> AiCreditsTone.OUT
            credits.isWarning -> AiCreditsTone.WARN
            else -> AiCreditsTone.OK
        }

    @JvmStatic
    fun mode(credits: AiCredits): AiCreditsMeterMode =
        when {
            !credits.isUsageBilling -> AiCreditsMeterMode.QUOTA
            AiCreditsStatus.limitCredits(credits) != null -> AiCreditsMeterMode.BUDGET
            else -> AiCreditsMeterMode.OPEN
        }

    /** The meter for a month, or null when there's nothing to measure: no plan credits and no usage billing. */
    @JvmStatic
    fun layout(credits: AiCredits?): AiCreditsMeterLayout? {
        if (credits == null || credits.isUnlimited) return null
        val included = credits.included.coerceAtLeast(0.0)
        val used = credits.used
        val billed = credits.billedCredits
        val forecast = AiCreditsStatus.forecastCredits(credits)
        val mode = mode(credits)
        if (mode == AiCreditsMeterMode.QUOTA && included <= 0) return null

        val span =
            when (mode) {
                AiCreditsMeterMode.QUOTA -> 0.0
                AiCreditsMeterMode.BUDGET -> AiCreditsStatus.limitCredits(credits) ?: 0.0
                AiCreditsMeterMode.OPEN -> maxOf(forecast - included, billed, included * 0.5, OPEN_MIN_CREDITS) * OPEN_HEADROOM
            }
        val planShare =
            when {
                included <= 0 -> 0.0
                span > 0 -> (included / (included + span)).coerceIn(MIN_PLAN_SHARE, MAX_PLAN_SHARE)
                else -> 1.0
            }
        val showsForecast = forecast > used
        val zones =
            buildList {
                if (included > 0) {
                    add(
                        AiCreditsMeterZone(
                            kind = AiCreditsZoneKind.PLAN,
                            share = planShare,
                            fill = part(minOf(used, included), included),
                            forecast = if (showsForecast) part(minOf(forecast, included), included) else 0.0,
                        ),
                    )
                }
                if (span > 0) {
                    add(
                        AiCreditsMeterZone(
                            kind = AiCreditsZoneKind.BILLING,
                            share = 1 - planShare,
                            fill = part(billed, span),
                            forecast = if (showsForecast) part(forecast - included, span) else 0.0,
                        ),
                    )
                }
            }

        val planCaption =
            if (included > 0 && mode != AiCreditsMeterMode.QUOTA) {
                if (used >= included) AiCreditsPlanCaption.AllUsed(included) else AiCreditsPlanCaption.Partial(used, included)
            } else {
                null
            }
        val budgetCaption =
            when (mode) {
                AiCreditsMeterMode.QUOTA -> {
                    val remaining = (included - used).coerceAtLeast(0.0)
                    if (credits.isPaused || remaining <= 0) AiCreditsBudgetCaption.NoneLeft else AiCreditsBudgetCaption.Left(remaining)
                }
                AiCreditsMeterMode.BUDGET ->
                    AiCreditsBudgetCaption.OfLimit(billedUsd = credits.usd(billed), limitUsd = credits.monthlyLimit ?: 0.0)
                AiCreditsMeterMode.OPEN -> {
                    val byMonthEnd = (forecast - included).coerceAtLeast(0.0)
                    if (byMonthEnd > billed) {
                        AiCreditsBudgetCaption.BilledWithPace(billedUsd = credits.usd(billed), forecastUsd = credits.usd(byMonthEnd))
                    } else {
                        AiCreditsBudgetCaption.Billed(credits.usd(billed))
                    }
                }
            }
        return AiCreditsMeterLayout(mode, tone(credits), zones, planCaption, budgetCaption)
    }

    private fun part(
        value: Double,
        whole: Double,
    ): Double = if (whole <= 0) 0.0 else (value / whole).coerceIn(0.0, 1.0)
}

/** Where one argument landed in [AiCreditsPlacedText.text], from [start] up to [end]. */
data class AiCreditsTextRange(
    val start: Int,
    val end: Int,
)

/** A formatted sentence with each argument in place, and each argument's range, or null where a translation left it out. */
data class AiCreditsPlacedText(
    val text: String,
    val ranges: List<AiCreditsTextRange?>,
)

/**
 * AiCreditsMeter.kt: credit amounts in words. Credits are whole numbers, grouped: "12,340".
 * Classifiers spend a fraction of a credit a story, so a month can hold less than one, which
 * util/AiCreditsText.kt writes as "Less than 1" instead of "0".
 */
object AiCreditsFormat {
    // AiCreditsMeter.kt: the Unicode private use area, which no translation contains.
    private const val MARKER = 0xE000

    /** One marker per argument, to format a sentence with before [place] puts the arguments in. */
    @JvmStatic
    fun markers(count: Int): Array<String> = Array(count) { (MARKER + it).toChar().toString() }

    /**
     * Puts each of [values] where [formatted] has its marker, so util/AiCreditsText.kt can style
     * each argument wherever a translation put it. Markers are replaced left to right, so a longer
     * value placed early never shifts the range of one already placed.
     */
    @JvmStatic
    fun place(
        formatted: String,
        values: List<String>,
    ): AiCreditsPlacedText {
        val markers = markers(values.size)
        val text = StringBuilder(formatted)
        val ranges = MutableList<AiCreditsTextRange?>(values.size) { null }
        val order = values.indices.filter { formatted.contains(markers[it]) }.sortedBy { formatted.indexOf(markers[it]) }
        for (index in order) {
            val at = text.indexOf(markers[index])
            text.replace(at, at + 1, values[index])
            ranges[index] = AiCreditsTextRange(at, at + values[index].length)
        }
        return AiCreditsPlacedText(text.toString(), ranges)
    }

    /** Whether an amount is a fraction of one credit, which reads "Less than 1". */
    @JvmStatic
    fun isUnderOne(value: Double): Boolean = value > 0 && value < 1

    /** A whole, grouped number of credits, or [lessThanOne] for a fraction of one. */
    @JvmStatic
    fun credits(
        value: Double,
        locale: Locale,
        lessThanOne: String,
    ): String = if (isUnderOne(value)) lessThanOne else NumberFormat.getIntegerInstance(locale).format(value.roundToLong())

    /** The count that picks a credit amount's plural form: "Less than 1" reads as one credit. */
    @JvmStatic
    fun pluralCount(value: Double): Int = if (isUnderOne(value)) 1 else value.roundToLong().coerceIn(0, Int.MAX_VALUE.toLong()).toInt()

    /** A whole percent the server sends, such as 80, as [locale] writes a percent: "80%" in English, "80 %" in French. */
    @JvmStatic
    fun percent(
        value: Double,
        locale: Locale,
    ): String = NumberFormat.getPercentInstance(locale).format(value / 100)

    /** Credits as a number of cents for "1¢" prices, to at most two decimals. */
    @JvmStatic
    fun cents(
        credits: Double,
        creditUsd: Double,
        locale: Locale,
    ): String {
        val cents = (credits * creditUsd * 100 * 100).roundToLong() / 100.0
        val format = NumberFormat.getNumberInstance(locale)
        format.maximumFractionDigits = 2
        return format.format(cents)
    }
}
