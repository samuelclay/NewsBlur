package com.newsblur.util

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.content.ContextCompat
import com.newsblur.R
import kotlin.math.roundToInt

/**
 * FeedListStyle.kt draws the feed list's rows from the Feeds style choices in ReaderAppearance.kt: the shape of
 * unread counts, one or two line site names, site icons, how folder names are set, and the size, color and weight
 * of site names, folder names and unread counts (ReaderTextStyle.kt). FolderListAdapter.java
 * calls it at the end of binding each row, so every call sets every property it owns and recycled rows stay right.
 */
object FeedListStyle {
    enum class Count(
        val background: Int,
        val color: Int,
        val shadow: Int,
    ) {
        NEUTRAL(R.drawable.neutral_count_rect, R.color.neutral, R.color.neutral_drop_shadow),
        POSITIVE(R.drawable.positive_count_rect, R.color.positive, R.color.positive_drop_shadow),
        SAVED(R.drawable.saved_count_rect, R.color.saved, R.color.saved_drop_shadow),
    }

    @JvmStatic
    fun styleCount(
        view: TextView?,
        count: Count,
        appearance: ReaderAppearance,
        isDark: Boolean,
    ) {
        view ?: return
        val context = view.context
        // The layout's own text color (white, or the theme's neutral count color) is kept for the filled styles.
        val filledTextColor =
            (view.getTag(R.id.feed_list_style_original) as? Int) ?: view.currentTextColor.also { view.setTag(R.id.feed_list_style_original, it) }
        // A count is a badge, so its size scales the whole badge and its color is how strongly it shows.
        val scale = ReaderTextStyle.scale(appearance.value("fl_csize"))
        val side = (UIUtils.dp2px(context, 3) * scale).roundToInt()
        ReaderTextStyle.scaleTextSize(view, scale)
        val weight = appearance.value("fl_cweight")
        val ownTypeface = ReaderTextStyle.originalTypeface(view)
        view.typeface = if (weight == "bold") ownTypeface else ReaderTextStyle.typeface(context, weight)
        view.alpha = COUNT_STRENGTHS[appearance.value("fl_ccolor")] ?: 1f
        when (appearance.value("fl_counts")) {
            "hidden" -> view.visibility = View.GONE
            "plain" -> {
                view.background = null
                view.setTextColor(plainColor(context, count, isDark))
                view.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
                view.setPaddingRelative(side, 0, side, 0)
            }
            "round" -> {
                view.background =
                    GradientDrawable().apply {
                        shape = GradientDrawable.RECTANGLE
                        cornerRadius = UIUtils.dp2px(context, 20f)
                        setColor(ContextCompat.getColor(context, count.color))
                    }
                view.setTextColor(filledTextColor)
                view.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
                val roundSide = (UIUtils.dp2px(context, 7) * scale).roundToInt()
                view.setPaddingRelative(roundSide, 0, roundSide, 0)
            }
            else -> {
                view.setBackgroundResource(count.background)
                view.setTextColor(filledTextColor)
                view.setShadowLayer(1f, 0f, 1f, ContextCompat.getColor(context, count.shadow))
                view.setPaddingRelative(side, 0, side, 0)
            }
        }
    }

    /** A bare number takes the count's own color, lifted where the saved blue would sink into a dark list. */
    private fun plainColor(
        context: Context,
        count: Count,
        isDark: Boolean,
    ): Int =
        when (count) {
            Count.POSITIVE -> ContextCompat.getColor(context, R.color.positive)
            Count.SAVED -> if (isDark) 0xFF6F9BE0.toInt() else ContextCompat.getColor(context, R.color.saved)
            Count.NEUTRAL -> if (isDark) 0xFFA0A39B.toInt() else 0xFF7F827A.toInt()
        }

    private val COUNT_STRENGTHS = mapOf("lighter" to 0.5f, "light" to 0.64f, "gray" to 0.76f, "dark" to 0.88f, "black" to 1f)

    /**
     * A feed row: site icon on or off, the name on one line or two, and the name's size, color and weight.
     * The row has just set the name's size and how far it fades with no unread stories, so both are scaled from there.
     */
    @JvmStatic
    fun styleFeedRow(
        nameView: TextView,
        iconView: View,
        appearance: ReaderAppearance,
    ) {
        val context = nameView.context
        val showIcon = appearance.isOn("fl_favicons")
        iconView.visibility = if (showIcon) View.VISIBLE else View.GONE
        (nameView.layoutParams as? ViewGroup.MarginLayoutParams)?.let { params ->
            val start = UIUtils.dp2px(context, if (showIcon) 43 else 14)
            if (params.marginStart != start) {
                params.marginStart = start
                nameView.layoutParams = params
            }
        }
        val twoLines = appearance.value("fl_lines") == "two"
        nameView.isSingleLine = !twoLines
        nameView.maxLines = if (twoLines) 2 else 1

        ReaderTextStyle.scaleTextSize(nameView, ReaderTextStyle.scale(appearance.value("fl_ssize")))
        nameView.alpha = (nameView.alpha * ReaderTextStyle.strength(appearance.value("fl_scolor"), "dark")).coerceAtMost(1f)
        val weight = appearance.value("fl_sweight")
        val ownTypeface = ReaderTextStyle.originalTypeface(nameView)
        nameView.typeface = if (weight == "regular") ownTypeface else ReaderTextStyle.typeface(context, weight)
    }

    /** A folder name: as it is written or in small capitals, in its own size, color and weight. */
    @JvmStatic
    fun styleFolderName(
        nameView: TextView,
        baseTextSize: Float,
        appearance: ReaderAppearance,
    ) {
        val style = appearance.value("fl_folders")
        val baseSpacing =
            (nameView.getTag(R.id.feed_list_style_original) as? Float) ?: nameView.letterSpacing.also { nameView.setTag(R.id.feed_list_style_original, it) }
        val scale = ReaderTextStyle.scale(appearance.value("fl_fsize"))
        nameView.isAllCaps = style == "caps"
        nameView.textSize = (if (style == "caps") baseTextSize * 0.82f else baseTextSize) * scale
        nameView.letterSpacing = if (style == "caps") 0.12f else baseSpacing
        // A folder name is drawn in the list's strongest color, so every other color lets less of it through.
        nameView.alpha = ReaderTextStyle.strength(appearance.value("fl_fcolor"), "black").coerceAtMost(1f)
        val weight = appearance.value("fl_fweight")
        val ownTypeface = ReaderTextStyle.originalTypeface(nameView)
        nameView.typeface = if (weight == "regular") ownTypeface else ReaderTextStyle.typeface(nameView.context, weight)
    }
}
