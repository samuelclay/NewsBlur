package com.newsblur.fragment

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.DrawableRes
import androidx.appcompat.widget.TooltipCompat
import androidx.core.content.res.ResourcesCompat
import androidx.core.view.isVisible
import com.google.android.material.color.MaterialColors
import com.newsblur.R
import com.newsblur.design.AiClassifierPalette
import com.newsblur.team.TeamActivityText
import com.newsblur.team.TeamSheetViews
import com.newsblur.util.PrefConstants.ThemeValue
import kotlin.math.roundToInt

/**
 * TeamTrainingViews.kt: the team's lines and Focus marks in a team site's trainer (IntelTrainerSections.kt and
 * AiClassifierSections.kt), drawn from team/TeamTraining.kt's sentences like clients/ios/Classes/TeamTraining.swift
 * TeamTrainingLine and TeamFocusMark. Their colours are the team's own theme attributes (teamBandColor,
 * teamAccentTextColor, teamAccentColor in res/values/theme.xml), read from the trainer's context when it draws, so each
 * theme, Sapia included once it has its values, draws them in its own colours.
 */
class TeamTrainingViews(
    private val context: Context,
    theme: ThemeValue,
) {
    private val density = context.resources.displayMetrics.density
    private val sheetViews = TeamSheetViews(context, AiClassifierPalette.colors(theme))
    private val accentText = MaterialColors.getColor(context, R.attr.teamAccentTextColor, 0xFF3F6AA6.toInt())
    private val accent = MaterialColors.getColor(context, R.attr.teamAccentColor, accentText)
    private val band = MaterialColors.getColor(context, R.attr.teamBandColor, 0x1A5C89C9)

    /** A sentence of team/TeamTraining.kt as a reader sees it. */
    fun said(sentence: TeamActivityText.Sentence): CharSequence = sheetViews.sentence(sentence)

    /** One of the team's lines: the team's small mark (or the bell of a Focus rule) and the words, on the team's band. */
    fun line(
        text: CharSequence,
        @DrawableRes icon: Int,
    ): LinearLayout =
        LinearLayout(context).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.TOP
            setPadding(dp(10), dp(8), dp(10), dp(8))
            background =
                GradientDrawable().apply {
                    cornerRadius = dp(10).toFloat()
                    setColor(band)
                }
            addView(
                ImageView(context).apply {
                    setImageResource(icon)
                    imageTintList = ColorStateList.valueOf(accent)
                    importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
                },
                LinearLayout.LayoutParams(dp(15), dp(15)).apply { topMargin = dp(2) },
            )
            addView(
                TextView(context).apply {
                    this.text = text
                    typeface = ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas) ?: Typeface.DEFAULT
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 13f)
                    setTextColor(accentText)
                    textDirection = View.TEXT_DIRECTION_LOCALE
                },
                LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
                    weight = 1f
                    marginStart = dp(8)
                },
            )
        }

    /** The layout params of a line under another, as the trainer stacks them. */
    fun lineParams(topMargin: Int = 6): LinearLayout.LayoutParams =
        LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT).apply {
            this.topMargin = dp(topMargin)
        }

    /**
     * A rule's capsule with the Focus mark beside it, hidden until [showMark] gives it words, as TrainerView.swift puts
     * the bell after a liked rule. Its words are its TalkBack label and, on a long press or a pointer's hover, its tooltip.
     */
    fun marked(capsule: View): Pair<LinearLayout, ImageView> {
        val mark =
            ImageView(context).apply {
                setImageResource(R.drawable.ic_notifications)
                imageTintList = ColorStateList.valueOf(accent)
                setPadding(dp(2), dp(2), dp(2), dp(2))
                isVisible = false
            }
        val row =
            LinearLayout(context).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                addView(capsule, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT).apply { weight = 1f })
                addView(mark, LinearLayout.LayoutParams(dp(20), dp(20)).apply { marginStart = dp(5) })
            }
        // TeamTrainingViews.kt: the row takes the capsule's width and no more, so a capsule wraps as it did alone.
        row.layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        return row to mark
    }

    fun showMark(
        mark: ImageView,
        words: CharSequence?,
    ) {
        mark.isVisible = words != null
        mark.contentDescription = words
        TooltipCompat.setTooltipText(mark, words)
    }

    private fun dp(value: Int): Int = (value * density).roundToInt()
}
