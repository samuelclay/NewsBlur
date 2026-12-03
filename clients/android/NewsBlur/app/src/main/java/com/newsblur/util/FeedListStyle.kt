package com.newsblur.util

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.content.ContextCompat
import com.newsblur.R

/**
 * FeedListStyle.kt draws the feed list's rows from the Feeds style choices in ReaderAppearance.kt: the shape of
 * unread counts, one or two line site names, site icons, and how folder names are set. FolderListAdapter.java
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
        val side = UIUtils.dp2px(context, 3)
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
                val roundSide = UIUtils.dp2px(context, 7)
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

    /** A feed row: site icon on or off, and the name on one line or two. */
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
    }

    /** A folder name: as it has always been, quieter, or in small capitals. */
    @JvmStatic
    fun styleFolderName(
        nameView: TextView,
        baseTextSize: Float,
        appearance: ReaderAppearance,
    ) {
        val style = appearance.value("fl_folders")
        val baseSpacing =
            (nameView.getTag(R.id.feed_list_style_original) as? Float) ?: nameView.letterSpacing.also { nameView.setTag(R.id.feed_list_style_original, it) }
        nameView.isAllCaps = style == "caps"
        nameView.textSize = if (style == "caps") baseTextSize * 0.82f else baseTextSize
        nameView.letterSpacing = if (style == "caps") 0.12f else baseSpacing
        nameView.alpha = if (style == "regular") 1f else 0.68f
    }
}
