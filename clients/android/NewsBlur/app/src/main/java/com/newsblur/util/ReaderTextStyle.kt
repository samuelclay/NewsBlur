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

    private var semibold: Typeface? = null
    private var bold: Typeface? = null

    fun scale(size: String): Float = SIZE_SCALES[size] ?: 1f

    /** Whitney in the chosen weight. Bold is drawn from semibold, the heaviest weight the app carries. */
    fun typeface(
        context: Context,
        weight: String,
    ): Typeface? =
        when (weight) {
            "regular" -> ResourcesCompat.getFont(context, R.font.whitney_ssm_book_bas)
            "medium" -> ResourcesCompat.getFont(context, R.font.whitney_ssm_medium_bas)
            "bold" -> bold ?: Typeface.create(semiboldFace(context), Typeface.BOLD).also { bold = it }
            else -> semiboldFace(context)
        }

    private fun semiboldFace(context: Context): Typeface? =
        semibold ?: ResourcesCompat.getFont(context, R.font.whitney_ssm_semi_bold_bas).also { semibold = it }

    fun isHeavy(weight: String): Boolean = weight == "semibold" || weight == "bold"

    /** ReaderTextStyle.kt reserves slightly more of the visible range for read state than for the Color setting. */
    internal fun storyFade(
        color: String,
        read: String?,
    ): Float {
        val tone =
            when (color) {
                "lighter" -> 4
                "light" -> 3
                "gray" -> 2
                "dark" -> 1
                else -> 0
            }
        val strength =
            when (read) {
                null, "weight" -> 0
                "soft" -> 1
                "dim" -> 3
                "ghost" -> 4
                else -> 2
            }
        return (4 * tone + 5 * strength) / 36f
    }

    /** How much of a story's unread ink remains after reading across all five Read stories choices. */
    internal fun readKeep(read: String?): Float =
        when (read) {
            null, "weight" -> 1.0f
            "soft" -> 0.70f
            "dim" -> 0.34f
            "ghost" -> 0.22f
            else -> 0.50f
        }

    /** StoryRowLayoutPalette.kt and StoryCardPalette.kt compute this range once for each paper color. */
    class StoryInk(
        private val strong: Int,
        private val paper: Int,
    ) {
        private val faint = blendForContrast(paper, strong) { ColorUtils.calculateContrast(it, paper) >= 4.8 }

        private fun unreadTone(color: String): Int {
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

        fun tone(
            color: String,
            read: String?,
        ): Int {
            val unread = unreadTone(color)
            val keep = readKeep(read)
            return if (keep >= 1f) unread else ColorUtils.blendARGB(paper, unread, keep)
        }

        fun site(
            color: Int,
            read: String?,
        ): Int {
            val ink = blendForContrast(color, strong) { ColorUtils.calculateContrast(it, paper) >= 6.5 }
            val keep = readKeep(read)
            return if (keep >= 1f) ink else ColorUtils.blendARGB(paper, ink, keep)
        }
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

    /** Dim white/dark overlay text gently on read Cover rows alongside the shaded photo. */
    fun overlayReadTone(
        color: String,
        read: String?,
        ink: Int = Color.WHITE,
    ): Int {
        val base = overlayTone(color, ink)
        val keep = readKeep(read)
        if (keep >= 1f) return base
        return fade(base, 0.40f + 0.60f * keep)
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
