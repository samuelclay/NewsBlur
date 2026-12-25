package com.newsblur.util

import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.util.TypedValue
import android.widget.TextView
import androidx.core.content.res.ResourcesCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import kotlin.math.roundToInt

/**
 * ReaderTextStyle.kt turns the Size, Color and Weight choices that every piece of styled text has
 * (ReaderAppearance.kt) into a scale, a color and a typeface. FeedListStyle.kt, StoryRowStyle.kt,
 * ReadingStoryStyle.kt and WidgetStoryRow.kt all draw from it, so a size or a weight means the same everywhere.
 */
object ReaderTextStyle {
    /** How much larger or smaller than its own base size a text is drawn; the web's list is the same. */
    private val SIZE_SCALES = mapOf("xs" to 0.82f, "s" to 0.91f, "m" to 1f, "l" to 1.1f, "xl" to 1.22f)

    /** How much of the strongest text color each color lets through, as feed_list_options.css has it. */
    private val STRENGTHS = mapOf("lighter" to 0.40f, "light" to 0.52f, "gray" to 0.61f, "dark" to 0.72f, "black" to 0.92f)

    private var bold: Typeface? = null

    fun scale(size: String): Float = SIZE_SCALES[size] ?: 1f

    /** Whitney in the chosen weight using the three bundled OTF faces directly without synthetic bolding. */
    fun typeface(
        context: Context,
        weight: String,
    ): Typeface? =
        when (weight) {
            "regular" -> ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas)
            "medium" -> ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas)
            else -> boldFace(context)
        }

    private fun boldFace(context: Context): Typeface? =
        bold ?: ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas).also { bold = it }

    fun isHeavy(weight: String): Boolean = weight == "semibold" || weight == "bold"

    /**
     * ReaderTextStyle.kt maps the five Read stories choices onto the single unified whole-story
     * alpha scale (0.88 / 0.68 / 0.48 / 0.30 / 0.12, default Dim 0.30; unread stays 1.0f).
     */
    fun readOpacity(
        choice: String?,
        isRead: Boolean = true,
    ): Float {
        if (!isRead) return 1.0f
        return when (choice) {
            "weight" -> 0.88f
            "soft" -> 0.68f
            "fade" -> 0.48f
            "dim" -> 0.30f
            "ghost" -> 0.12f
            else -> 0.30f
        }
    }

    /** StoryRowLayoutPalette.kt and StoryCardPalette.kt compute this unread range once for each paper color. */
    class StoryInk(
        private val strong: Int,
        private val paper: Int,
    ) {
        private val faint = blendForContrast(paper, strong) { ColorUtils.calculateContrast(it, paper) >= 4.8 }

        /** Unread ink tone for the chosen color step; read dimming is applied once to the whole story. */
        fun tone(color: String): Int {
            val step =
                when (color) {
                    "lighter" -> 4
                    "light" -> 3
                    "gray" -> 2
                    "dark" -> 1
                    else -> 0
                }
            return ColorUtils.blendARGB(strong, faint, step / 4f)
        }

        /** Unread site-colored ink guaranteed readable on [paper]. */
        fun site(color: Int): Int = blendForContrast(color, strong) { ColorUtils.calculateContrast(it, paper) >= 6.5 }
    }

    /** Preserve the contrast of light text on a shaded image or dark text on a bright site color. */
    fun overlayTone(
        color: String,
        ink: Int = Color.WHITE,
    ): Int =
        when (color) {
            "lighter" -> fade(ink, 0.72f)
            "light" -> fade(ink, 0.80f)
            "gray" -> fade(ink, 0.88f)
            "dark" -> fade(ink, 0.95f)
            else -> ink
        }

    /** ReaderTextStyle.kt keeps all five tones legible on a site's color, even when the feed supplies an alpha channel. */
    fun overlayBackground(
        color: Int,
        ink: Int = Color.WHITE,
    ): Int {
        val ground = if (ink == Color.WHITE) Color.BLACK else Color.WHITE
        val solid = ColorUtils.compositeColors(color, ground)
        val faint = overlayTone("lighter", ink)
        // Leave a margin above 4.5 for the shades between stops in StoryCardPalette.kt.
        return blendForContrast(solid, ground) { ColorUtils.calculateContrast(faint, it) >= 4.7 }
    }

    /** FeedListLayoutPalette.kt adjusts the ink, while Poster adjusts the site color behind the ink. */
    internal inline fun blendForContrast(
        color: Int,
        toward: Int,
        readable: (Int) -> Boolean,
    ): Int {
        if (readable(color)) return color
        var low = 0f
        var high = 1f
        repeat(8) {
            val mid = (low + high) / 2
            if (readable(ColorUtils.blendARGB(color, toward, mid))) high = mid else low = mid
        }
        return ColorUtils.blendARGB(color, toward, high)
    }

    /**
     * One of the five colors of a story's header, mixed from its byline color [meta] and its title color [ink]
     * the way the web's story_detail/header.css mixes them.
     */
    fun headerTone(
        color: String,
        meta: Int,
        ink: Int,
    ): Int =
        when (color) {
            "lighter" -> fade(meta, 0.7f)
            "light" -> meta
            "gray" -> ColorUtils.blendARGB(meta, ink, 0.45f)
            "dark" -> ColorUtils.blendARGB(meta, ink, 0.78f)
            else -> ink
        }

    /**
     * One of the five colors for a text whose own color [own] is the one named [usual], stepped the same way
     * for any text: the lighter colors let less of [own] through, the darker ones move it toward [ink], the
     * strongest text color beside it. The home screen widget uses this (WidgetStoryRow.kt), because its three
     * colors do not run from lightest to darkest the way a story row's do.
     */
    fun steppedTone(
        color: String,
        usual: String,
        own: Int,
        ink: Int,
    ): Int {
        val chosen = STRENGTHS[color] ?: return own
        val base = STRENGTHS[usual] ?: return own
        val strongest = STRENGTHS.getValue("black")
        return when {
            chosen < base -> fade(own, chosen / base)
            chosen > base -> ColorUtils.blendARGB(own, ink, (chosen - base) / (strongest - base))
            else -> own
        }
    }

    /**
     * How strongly a color shows beside the one that draws the text as it has always been drawn ([usual]):
     * 1 for that one, less for the lighter ones and more for the darker.
     */
    fun strength(
        color: String,
        usual: String,
    ): Float = (STRENGTHS[color] ?: 1f) / (STRENGTHS[usual] ?: 1f)

    fun fade(
        color: Int,
        by: Float,
    ): Int = ColorUtils.setAlphaComponent(color, (Color.alpha(color) * by).roundToInt().coerceIn(0, 255))

    private class ScaledSize(
        val base: Float,
        val applied: Float,
    )

    /**
     * Scales a text's size from the size its row gave it. A row that is recycled without being given its
     * size again is scaled from that same size, not from the one already scaled.
     */
    fun scaleTextSize(
        view: TextView,
        scale: Float,
    ) {
        val last = view.getTag(R.id.reader_style_scaled_size) as? ScaledSize
        val base = if (last != null && last.applied == view.textSize) last.base else view.textSize
        val applied = base * scale
        view.setTextSize(TypedValue.COMPLEX_UNIT_PX, applied)
        view.setTag(R.id.reader_style_scaled_size, ScaledSize(base, view.textSize))
    }

    /** The typeface a view had before any weight was chosen for it. */
    fun originalTypeface(view: TextView): Typeface? {
        val kept = view.getTag(R.id.reader_style_original_typeface) as? Array<*>
        if (kept != null) return kept[0] as? Typeface
        return view.typeface.also { view.setTag(R.id.reader_style_original_typeface, arrayOf(it)) }
    }

    /** The text color a view had before any color was chosen for it. */
    fun originalColor(view: TextView): Int =
        (view.getTag(R.id.reader_style_original_color) as? Int) ?: view.currentTextColor.also { view.setTag(R.id.reader_style_original_color, it) }
}
