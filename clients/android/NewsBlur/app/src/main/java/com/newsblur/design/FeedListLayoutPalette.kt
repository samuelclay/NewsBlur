package com.newsblur.design

import android.content.Context
import android.graphics.Color
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.util.PrefConstants.ThemeValue

/**
 * FeedListLayoutPalette.kt holds every theme's colors for the feed list layouts (util/FeedListLayoutStyle.kt),
 * after the web's media/css/reader/feed_list_layouts.css: the paper a folder's card is cut from and the ground
 * it lies on, the accent a pressed Sidebar row takes, the gray a site with no color of its own is drawn in, and
 * how a site's color is made readable on the list. A new theme adds one entry to [colors] and nothing else changes.
 */
object FeedListLayoutPalette {
    class Colors(
        /** A folder's card, and the ground between cards (Cards). */
        val paper: Int,
        val ground: Int,
        /** The inset highlight of a pressed row (Sidebar). */
        val accent: Int,
        /** The color of a site that has none of its own, and of Dots' dot for unread stories. */
        val neutral: Int,
        val isDark: Boolean,
    ) {
        /** A hairline in the list's own text color [ink]: a card's edge, Tree's guide lines. */
        fun rule(ink: Int): Int = ColorUtils.setAlphaComponent(ink, 36)

        /**
         * The site's color as a text color on the list, pulled toward the list's text color [ink]. A pale color
         * on a light list, or a deep one on a dark list, needs more of the text color.
         */
        fun siteInk(
            site: Int,
            ink: Int,
        ): Int = ColorUtils.blendARGB(ink, site, if (isLight(site) != isDark) 0.48f else 0.72f)

        /** The site's color as a mark on the list: a dot, a spine, a count's fill. A deep color would vanish into a dark list. */
        fun siteMark(site: Int): Int = if (isDark) ColorUtils.blendARGB(Color.WHITE, site, 0.72f) else site

        fun countFill(
            color: Int,
            strength: Float,
        ): Int {
            val opaque = if (Color.alpha(color) == 255) color else ColorUtils.compositeColors(color, neutral)
            return ColorUtils.blendARGB(ground, opaque, strength)
        }

        /** FeedListLayoutStyle.kt uses the lightest ten percent of each tint on the blue Sidebar highlight. */
        fun highlightedCount(
            tint: Int,
            strength: Float,
        ): Int = ColorUtils.blendARGB(accent, tint, 0.8f + 0.2f * strength)

        /** FeedListStyle.kt uses the same five tones for plain numbers on cards and directly on the list. */
        fun plainCount(
            color: Int,
            strength: Float,
        ): Int {
            val background = if (isDark) paper else ground
            val ink = if (isDark) Color.WHITE else Color.BLACK
            val tint = ColorUtils.blendARGB(background, ColorUtils.compositeColors(color, background), strength)
            // Keep the tones distinct even when the site's color needs extra contrast at every step.
            val target = 4.5 + 4 * (strength - 0.5)
            if (ColorUtils.calculateContrast(tint, background) >= target) return tint
            var low = 0f
            var high = 1f
            repeat(8) {
                val mid = (low + high) / 2
                val candidate = ColorUtils.blendARGB(tint, ink, mid)
                if (ColorUtils.calculateContrast(candidate, background) < target) low = mid else high = mid
            }
            return ColorUtils.blendARGB(tint, ink, high)
        }

        /** What a pressed row of a card is washed with. */
        val pressed: Int = if (isDark) 0x1FFFFFFF else 0x12000000
    }

    /** Dots' dot for focus stories, the same green in every theme. */
    const val DOT_FOCUS: Int = 0xFF6EA74A.toInt()

    const val HIGHLIGHT_FOCUS: Int = 0xFFDFFFD0.toInt()
    const val HIGHLIGHT_SAVED: Int = 0xFFDFEFFF.toInt()

    fun countText(fill: Int): Int =
        if (ColorUtils.calculateContrast(Color.BLACK, fill) > ColorUtils.calculateContrast(Color.WHITE, fill)) Color.BLACK else Color.WHITE

    /** How much of the site's color fills the tile behind its icon (Large). */
    const val TILE_WASH: Float = 0.16f

    /** How strongly Spine's bar shows beside a site with nothing to read. */
    const val SPINE_READ_ALPHA: Float = 0.22f

    fun isLight(color: Int): Boolean = ColorUtils.calculateLuminance(color) > 0.5

    fun colors(
        context: Context,
        theme: ThemeValue,
    ): Colors =
        when (theme) {
            ThemeValue.SEPIA ->
                Colors(
                    paper = 0xFFFBF4E8.toInt(),
                    ground = ContextCompat.getColor(context, R.color.folder_background_sepia),
                    accent = 0xFF2760B4.toInt(),
                    neutral = 0xFF8B8E86.toInt(),
                    isDark = false,
                )
            ThemeValue.DARK ->
                Colors(
                    paper = ContextCompat.getColor(context, R.color.feed_background_dark),
                    ground = 0xFF39393B.toInt(),
                    accent = 0xFF2D60A8.toInt(),
                    neutral = 0xFFA5A39C.toInt(),
                    isDark = true,
                )
            ThemeValue.BLACK ->
                Colors(
                    paper = 0xFF1A1A1C.toInt(),
                    ground = Color.BLACK,
                    accent = 0xFF2D60A8.toInt(),
                    neutral = 0xFFA5A39C.toInt(),
                    isDark = true,
                )
            else ->
                Colors(
                    paper = Color.WHITE,
                    ground = ContextCompat.getColor(context, R.color.feed_list_row_background),
                    accent = 0xFF2760B4.toInt(),
                    neutral = 0xFF8B8E86.toInt(),
                    isDark = false,
                )
        }
}
