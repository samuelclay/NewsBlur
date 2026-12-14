package com.newsblur.fragment

import android.content.Context
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.InsetDrawable
import android.util.TypedValue
import android.view.Gravity
import android.widget.GridLayout
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import androidx.appcompat.app.AlertDialog
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.design.TrainerPalette
import com.newsblur.util.NewsBlurBottomSheet
import com.newsblur.util.PrefConstants.ThemeValue
import kotlin.math.roundToInt

/**
 * The regex help behind the (i) beside a trainer's Regex toggle, from
 * clients/ios/Classes/TrainerRegexInput.swift regexHelpContent: four Window Light cards of example patterns
 * with a circular close button.
 * TrainerPhraseInput.kt and TrainerHiddenTextSection.kt open it.
 */
object TrainerRegexHelp {
    /** Shows the help over the trainer. */
    @JvmStatic
    fun show(
        context: Context,
        theme: ThemeValue,
        colors: TrainerPalette.Colors,
    ) {
        val density = context.resources.displayMetrics.density

        fun dp(value: Int): Int = (value * density).roundToInt()

        fun rounded(
            fill: Int,
            radius: Float,
            stroke: Int? = null,
        ) = GradientDrawable().apply {
            shape = GradientDrawable.RECTANGLE
            cornerRadius = radius
            setColor(fill)
            if (stroke != null) setStroke(dp(1), stroke)
        }

        val content = LinearLayout(context)
        content.orientation = LinearLayout.VERTICAL
        content.setPadding(0, dp(10), 0, dp(12))
        val headerRow =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPaddingRelative(dp(20), 0, dp(7), dp(8))
            }
        headerRow.addView(
            TextView(context).apply {
                setText(R.string.trainer_regex_help_title)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 19f)
                setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                letterSpacing = -0.02f
                setTextColor(colors.textPrimary)
            },
            LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f),
        )
        val closeButton =
            ImageButton(context).apply {
                NewsBlurBottomSheet.styleCloseButton(this, theme)
            }
        headerRow.addView(closeButton, LinearLayout.LayoutParams(dp(48), dp(48)))
        content.addView(headerRow)
        val grid = GridLayout(context)
        grid.columnCount = 2
        grid.setPadding(dp(16), 0, dp(16), 0)
        val cards =
            listOf(
                R.string.trainer_regex_help_word_matching to
                    listOf(
                        "\\bcat\\b" to R.string.trainer_regex_help_whole_word,
                        "cat|dog" to R.string.trainer_regex_help_either_word,
                        "\\bthe cat\\b" to R.string.trainer_exact_phrase,
                    ),
                R.string.trainer_regex_help_position to
                    listOf(
                        "^Breaking" to R.string.trainer_regex_help_starts_with,
                        "update$" to R.string.trainer_regex_help_ends_with,
                        "breaking.*news" to R.string.trainer_regex_help_words_in_order,
                    ),
                R.string.trainer_regex_help_patterns to
                    listOf(
                        "\\d+" to R.string.trainer_regex_help_numbers,
                        "\\$\\d+" to R.string.trainer_regex_help_dollar_amounts,
                        "#\\w+" to R.string.trainer_regex_help_hashtags,
                    ),
                R.string.trainer_regex_help_advanced to
                    listOf(
                        "^(?!.*sponsor)" to R.string.trainer_regex_help_exclude_word,
                        "\\d{4}" to R.string.trainer_regex_help_four_digits,
                        "[A-Z]{2,}" to R.string.trainer_regex_help_acronyms,
                    ),
            )
        cards.forEachIndexed { index, (title, examples) ->
            val card = LinearLayout(context)
            card.orientation = LinearLayout.VERTICAL
            card.setPadding(dp(12), dp(12), dp(12), dp(12))
            card.background = rounded(colors.cardBackground, dp(13).toFloat(), colors.cardBorder)
            card.addView(
                TextView(context).apply {
                    text = context.getString(title).uppercase()
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 10f)
                    setTypeface(Typeface.DEFAULT, Typeface.BOLD)
                    letterSpacing = 0.08f
                    setTextColor(colors.regexAccent)
                },
            )
            examples.forEach { (example, description) ->
                card.addView(
                    TextView(context).apply {
                        text = example
                        typeface = Typeface.MONOSPACE
                        setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                        setTextColor(colors.regexAccent)
                        setPadding(dp(5), dp(2), dp(5), dp(2))
                        background = rounded(ColorUtils.setAlphaComponent(colors.regexAccent, 26), dp(4).toFloat())
                    },
                    LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT).apply {
                        topMargin =
                            dp(6)
                    },
                )
                card.addView(
                    TextView(context).apply {
                        setText(description)
                        setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
                        setTextColor(colors.textSecondary)
                        setPadding(dp(2), dp(1), 0, 0)
                    },
                )
            }
            grid.addView(
                card,
                GridLayout.LayoutParams(GridLayout.spec(index / 2), GridLayout.spec(index % 2, 1f)).apply {
                    width = 0
                    setMargins(if (index % 2 == 0) 0 else dp(4), if (index < 2) 0 else dp(8), if (index % 2 == 0) dp(4) else 0, 0)
                },
            )
        }
        content.addView(grid)
        content.addView(
            TextView(context).apply {
                setText(R.string.trainer_regex_help_footer)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 12f)
                setTextColor(colors.textSecondary)
                gravity = Gravity.CENTER
                setPadding(dp(16), dp(14), dp(16), 0)
            },
        )
        val scroll = ScrollView(context)
        scroll.addView(content)
        val dialog =
            AlertDialog
                .Builder(context)
                .setView(scroll)
                .setPositiveButton(android.R.string.ok, null)
                .create()
        closeButton.setOnClickListener { dialog.dismiss() }
        dialog.setOnShowListener {
            val inset = dp(16)
            dialog.window?.setBackgroundDrawable(
                InsetDrawable(rounded(colors.sheetBackground, dp(18).toFloat(), colors.cardBorder), inset),
            )
            dialog.getButton(AlertDialog.BUTTON_POSITIVE)?.setTextColor(ReaderSheetPalette.primaryActionArgb(theme))
        }
        dialog.show()
    }
}
