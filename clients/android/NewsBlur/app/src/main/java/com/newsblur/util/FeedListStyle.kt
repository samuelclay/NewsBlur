package com.newsblur.util

import android.content.Context
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.LayerDrawable
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.design.FeedListLayoutPalette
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
        palette: FeedListLayoutPalette.Colors,
    ) {
        view ?: return
        val context = view.context
        val scale = ReaderTextStyle.scale(appearance.value("fl_csize"))
        val side = (UIUtils.dp2px(context, 4) * scale).roundToInt()
        ReaderTextStyle.scaleTextSize(view, scale)
        view.typeface = ReaderTextStyle.typeface(context, appearance.value("fl_cweight"))
        val shape = appearance.value("fl_counts")
        val strength = countStrength(appearance)
        view.alpha = 1f
        view.setShadowLayer(0f, 0f, 0f, Color.TRANSPARENT)
        when (shape) {
            "hidden" -> {
                view.visibility = View.GONE
                return
            }
            "plain" -> {
                view.background = null
                view.minWidth = 0
                view.setTextColor(palette.plainCount(plainColor(context, count, palette.isDark), strength))
                view.setPaddingRelative(side, 0, side, 0)
                return
            }
        }

        // FeedListStyle.kt keeps NewsBlur's crisp white/light unread count digits and subtle square drop shadow
        // at full strength, and switches to legible contrast-checked ink when the badge is faded toward the row.
        val baseFill = if (count == Count.NEUTRAL) palette.neutralBadgeFill else ContextCompat.getColor(context, count.color)
        val baseShadow = if (count == Count.NEUTRAL) palette.neutralBadgeShadow else ContextCompat.getColor(context, count.shadow)
        val fullStrengthTextColor = if (count == Count.NEUTRAL) palette.neutralBadgeText else Color.WHITE
        val fill = palette.countFill(baseFill, strength)
        val fullStrength = strength >= 0.99f
        val textColor = badgeTextColor(fill, fullStrengthTextColor, strength)
        val bevelColor = if (fullStrength) baseShadow else palette.countFill(baseShadow, strength)
        view.setTextColor(textColor)
        view.minWidth = (UIUtils.dp2px(context, 19) * scale).roundToInt()
        if (shape == "round") {
            view.background =
                GradientDrawable().apply {
                    cornerRadius = UIUtils.dp2px(context, 20f)
                    setColor(fill)
                }
            val roundSide = (UIUtils.dp2px(context, 6) * scale).roundToInt()
            view.setPaddingRelative(roundSide, 0, roundSide, 0)
        } else {
            view.setBackgroundResource(count.background)
            val badge = view.background.mutate() as LayerDrawable
            if (badge.numberOfLayers >= 2) {
                (badge.getDrawable(0) as? GradientDrawable)?.setColor(bevelColor)
            }
            (badge.getDrawable(badge.numberOfLayers - 1) as GradientDrawable).setColor(fill)
            if (fullStrength) {
                view.setShadowLayer(1f, 0f, 1f, baseShadow)
            }
            view.setPaddingRelative(side, 0, side, 0)
        }
    }

    /** Full-strength badges keep NewsBlur's white/light digits; faded badges pick whichever ink has higher contrast. */
    internal fun badgeTextColor(
        fill: Int,
        fullStrengthTextColor: Int,
        strength: Float,
    ): Int {
        if (strength >= 0.99f) return fullStrengthTextColor
        val darkInk = 0xC7000000.toInt()
        val whiteContrast = ColorUtils.calculateContrast(Color.WHITE, fill)
        val darkContrast = ColorUtils.calculateContrast(ColorUtils.compositeColors(darkInk, fill), fill)
        return if (whiteContrast >= darkContrast) Color.WHITE else darkInk
    }

    /** A bare number takes the count's own color, lifted where the saved blue would sink into a dark list. */
    private fun plainColor(
        context: Context,
        count: Count,
        isDark: Boolean,
    ): Int =
        when (count) {
            Count.POSITIVE -> if (isDark) 0xFF7FC75A.toInt() else 0xFF4F8A2C.toInt()
            Count.SAVED -> if (isDark) 0xFF7FA6E0.toInt() else ContextCompat.getColor(context, R.color.saved)
            Count.NEUTRAL -> if (isDark) 0xFFA5A39C.toInt() else 0xFF7B7E76.toInt()
        }

    private val COUNT_STRENGTHS = mapOf("lighter" to 0.5f, "light" to 0.64f, "gray" to 0.76f, "dark" to 0.88f, "black" to 1f)

    internal fun countStrength(appearance: ReaderAppearance): Float = COUNT_STRENGTHS[appearance.value("fl_ccolor")] ?: 1f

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
