package com.newsblur.view

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.style.ForegroundColorSpan
import android.text.style.ReplacementSpan
import android.text.style.StyleSpan
import android.util.AttributeSet
import android.view.LayoutInflater
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import androidx.core.view.isVisible
import androidx.core.view.updateLayoutParams
import com.newsblur.R
import com.newsblur.databinding.ViewAiCreditsMonthBinding
import com.newsblur.design.AiClassifierPalette
import com.newsblur.network.domain.AiCredits
import com.newsblur.team.TeamPlanViewer
import com.newsblur.util.AiCreditsAction
import com.newsblur.util.AiCreditsDescription
import com.newsblur.util.AiCreditsMeter
import com.newsblur.util.AiCreditsMeterMode
import com.newsblur.util.AiCreditsText
import kotlin.math.roundToInt

/**
 * AiCreditsMonthView.kt: the month's usage credits as make_month_figure, make_meter and
 * make_description in media/js/newsblur/reader/reader_ai_credits.js lay them out. The credits
 * screen (activity/AiCreditsActivity.kt) shows it full size; the trainer
 * (fragment/AiClassifierSections.kt) and the Premium screen show it compact, where the figure
 * opens the credits screen. Every number and sentence comes from util/AiCreditsText.kt.
 */
class AiCreditsMonthView
    @JvmOverloads
    constructor(
        context: Context,
        attrs: AttributeSet? = null,
    ) : LinearLayout(context, attrs) {
        /** What the month shows, and how large. */
        data class Options(
            val compact: Boolean,
            // The pause or warning to describe, or null for none.
            val description: AiCreditsDescription?,
            // The credits screen leaves the month's cost out of an offer, since its usage billing section says it.
            val onCreditsScreen: Boolean = false,
            val showsUpgrade: Boolean = true,
            // The account's plan, for "100 came with Premium Archive" when the payload can't tell.
            val isPro: Boolean = false,
            val isArchive: Boolean = false,
            // AiCreditsMonthView.kt: the profile's team fields, for "your team's plan" to a team's owner, whom the
            // payload doesn't name (AiCreditsStatus.isTeamCredits).
            val teamViewer: TeamPlanViewer = TeamPlanViewer(),
        )

        val binding: ViewAiCreditsMonthBinding

        /** Set to make the figure a link, with a chevron, as the trainer's does. */
        var onOpen: (() -> Unit)? = null
        var onAction: ((AiCreditsAction) -> Unit)? = null
        var onUpgrade: (() -> Unit)? = null

        private val density = resources.displayMetrics.density
        private val medium: Typeface? = ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas)

        init {
            orientation = VERTICAL
            binding = ViewAiCreditsMonthBinding.inflate(LayoutInflater.from(context), this)
        }

        fun bind(
            credits: AiCredits,
            colors: AiClassifierPalette.Colors,
            text: AiCreditsText,
            options: Options,
        ) {
            val compact = options.compact
            val meter = AiCreditsMeter.layout(credits)
            val tone = AiCreditsMeter.tone(credits)

            // The figure, and who pays for it.
            binding.monthFigure.text = text.figure(credits, numberScale = if (compact) COMPACT_NUMBER_SCALE else NUMBER_SCALE)
            binding.monthFigure.typeface = medium
            binding.monthFigure.setTextColor(colors.textPrimary)
            binding.monthFigure.textSize = if (compact) 13f else 15f
            binding.monthResets.text = text.resets(credits)
            binding.monthResets.setTextColor(colors.textSecondary)
            binding.monthResets.textSize = if (compact) 12f else 13f
            val opens = onOpen
            binding.monthChevron.isVisible = opens != null
            binding.monthChevron.imageTintList = ColorStateList.valueOf(colors.textSecondary)
            binding.monthChevron.drawable?.isAutoMirrored = true
            // AiCreditsMonthView.kt: setOnClickListener makes a view clickable even when clearing it, so clickable comes after.
            if (opens != null) binding.monthFigureRow.setOnClickListener { opens() } else binding.monthFigureRow.setOnClickListener(null)
            binding.monthFigureRow.isClickable = opens != null
            binding.monthFigureRow.background =
                opens?.let { RippleDrawable(ColorStateList.valueOf(colors.badgeBackground), null, rounded(colors.badgeBackground)) }
            // AiCreditsMonthView.kt: padding rather than a minimum height keeps a tappable row's text centered, since
            // the row aligns baselines from the top.
            val rowPadding = if (opens != null) dp(8) else 0
            binding.monthFigureRow.setPadding(0, rowPadding, 0, rowPadding)
            val explain = text.explain(credits, options.isPro, options.isArchive, options.teamViewer)
            show(binding.monthExplain, explain, colors.textPrimary, if (compact) 12f else 14f)

            // The meter and its captions.
            binding.monthMeter.isVisible = meter != null
            binding.monthCaptions.isVisible = meter != null
            if (meter != null) {
                binding.monthMeter.bind(meter, colors)
                binding.monthMeter.updateLayoutParams<LayoutParams> {
                    height = dp(if (compact) 8 else 12)
                    topMargin = dp(if (compact) 8 else 12)
                }
                val captionSize = if (compact) 11f else 12f
                val planCaption = meter.planCaption?.let { swatched(text.planCaption(it), colors.meterPlan) }
                show(binding.monthPlanCaption, planCaption, colors.textSecondary, captionSize)
                // AiCreditsMonthView.kt: the plan caption wraps past half the screen, so at a large font size the budget
                // caption beside it keeps room for whole words.
                binding.monthPlanCaption.maxWidth = resources.displayMetrics.widthPixels / 2
                val budget = emphasize(text.budgetCaption(meter.budgetCaption, credits), colors.textPrimary)
                val budgetCaption = if (meter.mode == AiCreditsMeterMode.QUOTA) budget else swatched(budget, colors.toneColor(tone))
                show(binding.monthBudgetCaption, budgetCaption, colors.textSecondary, captionSize)
            }

            // The pause or warning, and its one action.
            val described = options.description?.let { text.description(credits, it, options.onCreditsScreen) }
            show(binding.monthTitle, described?.title, colors.toneColor(tone), if (compact) 12f else 14f)
            binding.monthTitle.typeface = medium
            val lines = described?.lines?.takeIf { it.isNotEmpty() }?.joinToString("\n")
            show(binding.monthLines, lines, colors.textPrimary, if (compact) 12f else 14f)
            val action = options.description?.action
            val label = described?.actionLabel
            binding.monthAction.isVisible = action != null && label != null && onAction != null
            if (action != null && label != null) {
                binding.monthAction.text = label
                // The offer to keep classifiers running is the green button; changing a limit is quieter.
                val primary = action == AiCreditsAction.SET_UP_BILLING || action == AiCreditsAction.UPGRADE
                binding.monthAction.backgroundTintList = ColorStateList.valueOf(if (primary) colors.accent else colors.meterTrack)
                binding.monthAction.setTextColor(if (primary) colors.accentText else colors.textPrimary)
                binding.monthAction.setOnClickListener { onAction?.invoke(action) }
            }
            val note = described?.actionNote?.takeIf { binding.monthAction.isVisible }
            show(binding.monthActionNote, note, colors.textSecondary, if (compact) 11f else 12f)

            // Premium Archive's credits, for a reader on Premium alone.
            val upgrade = text.upgrade(credits)?.takeIf { options.showsUpgrade && onUpgrade != null }
            show(binding.monthUpgrade, upgrade, colors.accent, if (compact) 12f else 14f)
            binding.monthUpgrade.typeface = medium
            binding.monthUpgrade.setOnClickListener { onUpgrade?.invoke() }
        }

        private fun show(
            view: TextView,
            value: CharSequence?,
            color: Int,
            sizeSp: Float,
        ) {
            view.isVisible = value != null
            if (value == null) return
            view.text = value
            view.setTextColor(color)
            view.textSize = sizeSp
        }

        /** The caption's bold amount in the figure's ink, as the web's <b> in muted captions. */
        private fun emphasize(
            caption: CharSequence,
            ink: Int,
        ): CharSequence {
            if (caption !is Spanned) return caption
            val out = SpannableStringBuilder(caption)
            out.getSpans(0, out.length, StyleSpan::class.java).forEach {
                out.setSpan(ForegroundColorSpan(ink), out.getSpanStart(it), out.getSpanEnd(it), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
            }
            return out
        }

        /** A caption led by a small square in [color], the web's .NB-ai-credits-swatch. */
        private fun swatched(
            caption: CharSequence,
            color: Int,
        ): CharSequence =
            SpannableStringBuilder(SWATCH).apply {
                val swatch = SwatchSpan(color, size = 7 * density, gap = 5 * density, radius = 2 * density)
                setSpan(swatch, 0, 1, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
                append(caption)
            }

        private fun rounded(fill: Int) =
            GradientDrawable().apply {
                cornerRadius = dp(6).toFloat()
                setColor(fill)
            }

        private fun dp(value: Int): Int = (value * density).roundToInt()

        /** A rounded square the size of a caption's swatch, centered on the text, with a gap after it. */
        private class SwatchSpan(
            private val color: Int,
            private val size: Float,
            private val gap: Float,
            private val radius: Float,
        ) : ReplacementSpan() {
            private val rect = RectF()

            override fun getSize(
                paint: Paint,
                text: CharSequence?,
                start: Int,
                end: Int,
                fm: Paint.FontMetricsInt?,
            ): Int = (size + gap).roundToInt()

            override fun draw(
                canvas: Canvas,
                text: CharSequence?,
                start: Int,
                end: Int,
                x: Float,
                top: Int,
                y: Int,
                bottom: Int,
                paint: Paint,
            ) {
                val metrics = paint.fontMetrics
                val center = y + (metrics.ascent + metrics.descent) / 2
                val previous = paint.color
                paint.color = color
                rect.set(x, center - size / 2, x + size, center + size / 2)
                canvas.drawRoundRect(rect, radius, radius, paint)
                paint.color = previous
            }
        }

        private companion object {
            // view_ai_credits_month.xml: a replacement character the swatch span draws over.
            const val SWATCH = " "
            const val NUMBER_SCALE = 22f / 15f
            const val COMPACT_NUMBER_SCALE = 16f / 13f
        }
    }
