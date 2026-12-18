package com.newsblur.design

import android.content.Context
import android.graphics.Color
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderTextStyle

/**
 * StoryRowLayoutPalette.kt holds every theme's colors for the story row layouts
 * (database/StoryRowLayoutStyle.kt), after the web's media/css/reader/story_titles_rows.css: the stronger rule a
 * layout divides its rows with, the paper a row is drawn on and the darker ground a card is raised from, and what
 * the site's own color is mixed toward so it can be read as text. A new theme adds one entry to [colors] and
 * nothing else changes.
 */
object StoryRowLayoutPalette {
    class Colors(
        /** A rule that has to read as a line of its own: Terminal's dashes, Gazette's double rule, Dateline's rail, Banner's edge. */
        val ruleStrong: Int,
        /** The row's own color in this theme, which a block is filled with or tinted from. */
        val paper: Int,
        /** The block a Card row is raised on, and the ground behind every card. */
        val cardPaper: Int,
        val cardGround: Int,
        /** The hairline around a card, which stands in for its shadow where a shadow cannot be seen. */
        val cardEdge: Int,
        /** What a pressed block is washed with. */
        val pressed: Int,
        /** What the site's color is mixed toward for text, and how much of the site's color is kept. */
        private val siteInkToward: Int,
        private val siteInkKeeps: Float,
        /** How much of the site's color a read Chip's pill keeps over the row's fill. */
        private val fill: Int,
    ) {
        // StoryRowLayoutStyle.kt can wash the paper with a very light or dark favicon.
        val ink = ReaderTextStyle.StoryInk(siteInkToward, wash(siteInkToward, TINT_UNREAD))

        fun siteInk(
            site: Int,
            read: String?,
        ): Int = ink.site(ColorUtils.blendARGB(siteInkToward, site, siteInkKeeps), read)

        /**
         * StoryRowLayoutStyle.kt washes Tinted rows less after reading, which can make faded ink look stronger.
         * Fit both controls into the available contrast range together so a strong fade never merges adjacent tones.
         * The site label keeps its own hue instead of a selectable tone.
         */
        fun textOnTint(
            site: Int,
            read: String?,
            tone: String? = null,
        ): Int {
            if (read == null || read == "weight") return if (tone == null) siteInk(site, null) else ink.tone(tone, null)
            val strong = if (tone == null) siteInk(site, null) else ink.tone("black", null)
            val before = ColorUtils.compositeColors(wash(site, TINT_UNREAD), paper)
            val after = ColorUtils.compositeColors(wash(site, TINT_READ), paper)
            val peak = minOf(ColorUtils.calculateContrast(strong, before), ColorUtils.calculateContrast(strong, after))
            val target = peak - (peak - 4.75) * ReaderTextStyle.storyFade(tone ?: "black", read)
            return ReaderTextStyle.blendForContrast(after, strong) { ColorUtils.calculateContrast(it, after) >= target }
        }

        /** The paper washed with [amount] of the site's color (Tinted's block, Timeline's avatar). */
        fun wash(
            site: Int,
            amount: Float,
        ): Int = ColorUtils.blendARGB(paper, site, amount)

        /** A read Chip's pill: a pale tone of the site's color. */
        fun chipRead(site: Int): Int =
            ColorUtils.blendARGB(ColorUtils.compositeColors(fill, paper), ColorUtils.setAlphaComponent(site, 255), 0.34f)
    }

    /** The site color a row uses for a site that has none of its own. */
    const val SITE_FALLBACK: Int = 0xFF6F6E68.toInt()

    // Inbox marks an unread story with a blue dot that is the same in every theme: drawable/ic_indicator_inbox_unread.xml.

    /** How much of the site's color washes a Tinted block: unread, read and pressed. */
    const val TINT_UNREAD: Float = 0.11f
    const val TINT_READ: Float = 0.04f

    /** How much of the site's color fills Timeline's round avatar. */
    const val AVATAR_WASH: Float = 0.16f

    /** The white tile Block stands the site's icon on, in every theme. */
    const val BLOCK_TILE: Int = Color.WHITE

    /** StoryRowCanvas.kt darkens Cover's photo by the first line of text, including long titles. */
    val COVER_FADES: IntArray = intArrayOf(Color.TRANSPARENT, 0xB4000000.toInt(), 0xCC000000.toInt())

    /** The two ends of the site colored ground a Cover row has when its story has no image. */
    fun coverFallbackStart(site: Int): Int = ColorUtils.blendARGB(Color.BLACK, site, 0.75f)

    fun coverFallbackEnd(site: Int): Int = ColorUtils.blendARGB(Color.BLACK, site, 0.40f)

    /** An unread Chip's pill, deep enough for white text. */
    fun chip(site: Int): Int = ColorUtils.blendARGB(Color.BLACK, ColorUtils.setAlphaComponent(site, 255), 0.86f)

    fun chipText(
        background: Int,
        preferred: Int,
    ): Int {
        val target = if (ColorUtils.calculateContrast(Color.WHITE, background) >= 4.5) Color.WHITE else Color.BLACK
        return ReaderTextStyle.blendForContrast(preferred, target) { ColorUtils.calculateContrast(it, background) >= 4.5 }
    }

    fun colors(
        context: Context,
        theme: ThemeValue,
    ): Colors =
        when (theme) {
            ThemeValue.SEPIA -> {
                val paper = ContextCompat.getColor(context, R.color.story_background_sepia)
                Colors(
                    ruleStrong = 0x425A4628,
                    paper = paper,
                    cardPaper = paper,
                    cardGround = ColorUtils.compositeColors(0x1A5A4628, paper),
                    cardEdge = 0x245A4628,
                    pressed = 0x1F5A4628,
                    siteInkToward = 0xFF2B2318.toInt(),
                    siteInkKeeps = 0.70f,
                    fill = 0x145A4628,
                )
            }
            ThemeValue.DARK -> {
                val paper = ContextCompat.getColor(context, R.color.dark_story_background)
                Colors(
                    ruleStrong = 0x2BFFFFFF,
                    paper = paper,
                    cardPaper = paper,
                    cardGround = ColorUtils.compositeColors(0x47000000, paper),
                    cardEdge = 0x18FFFFFF,
                    pressed = 0x24FFFFFF,
                    siteInkToward = Color.WHITE,
                    siteInkKeeps = 0.58f,
                    fill = 0x0FFFFFFF,
                )
            }
            ThemeValue.BLACK ->
                Colors(
                    ruleStrong = 0x2BFFFFFF,
                    paper = Color.BLACK,
                    // Nothing is darker than a black list, so on it a card is a step lighter than its ground.
                    cardPaper = 0xFF171716.toInt(),
                    cardGround = Color.BLACK,
                    cardEdge = 0x18FFFFFF,
                    pressed = 0x24FFFFFF,
                    siteInkToward = Color.WHITE,
                    siteInkKeeps = 0.58f,
                    fill = 0x0FFFFFFF,
                )
            else -> {
                val paper = ContextCompat.getColor(context, R.color.story_background)
                Colors(
                    ruleStrong = 0xFFD3D0C6.toInt(),
                    paper = paper,
                    cardPaper = paper,
                    cardGround = ColorUtils.compositeColors(0x12282414, paper),
                    cardEdge = 0x8CD3D0C6.toInt(),
                    pressed = 0x14000000,
                    siteInkToward = Color.BLACK,
                    siteInkKeeps = 0.72f,
                    fill = 0xFFF1F0EA.toInt(),
                )
            }
        }
}
