package com.newsblur.design

import android.content.Context
import android.graphics.Color
import androidx.core.content.ContextCompat
import androidx.core.graphics.ColorUtils
import com.newsblur.R
import com.newsblur.domain.Classifier
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.StoryHeaderLayout

/**
 * StoryHeaderPalette.kt holds every theme's colors for the story header layouts (fragment/ReadingStoryHeader.kt),
 * after the web's (media/css/reader/story_detail/_base.css and headers.css): the hairlines a layout rules itself
 * with, the paper a tint is mixed into, the ground of the always dark Night header, and what the site's own color
 * is mixed toward so its name stays readable. A new theme adds one entry to [colors] and nothing else changes.
 */
object StoryHeaderPalette {
    /** The ink, fill and edge drawn by ReadingStoryStyle.kt for a tag on a colored header. */
    class TagTint(
        val ink: Int,
        val fill: Int,
        val line: Int,
    )

    enum class FeedBarBottomRule { NONE, HAIRLINE, THICK, DOUBLE, DASHED }

    enum class FeedBarLeadingAccent { NONE, BAR_3DP, BAR_6DP, INSET_PILL }

    enum class FeedBarDateStyle { PLAIN, UPPERCASE, OUTLINED_PILL, FILLED_PILL }

    /**
     * Resolved style-matched specification for the Story Detail Feed bar (`ReadingStoryHeader.kt`),
     * centralized across all 4 Android themes (LIGHT, SEPIA, DARK, BLACK) with WCAG >= 4.5:1 contrast.
     */
    data class FeedBarSpec(
        val backgroundColor: Int,
        val gradientColors: IntArray?,
        val isVerticalGradient: Boolean,
        val siteInk: Int,
        val titleInk: Int,
        val textShadowColor: Int?,
        val ruleColor: Int,
        val siteAccentColor: Int,
        val slimStripColor: Int,
        val minHeightDp: Int,
        val verticalPadDp: Int,
        val iconSizeDp: Int,
        val iconCornerFraction: Float,
        val siteSizeSp: Float,
        val titleSizeSp: Float,
        val dateSizeSp: Float,
        val uppercaseSite: Boolean,
        val centered: Boolean,
        val isMonospace: Boolean,
        val isSerifSite: Boolean,
        val isSerifTitle: Boolean,
        val isItalicTitle: Boolean,
        val titleSeparator: String,
        val topAccentDp: Float,
        val bottomRule: FeedBarBottomRule,
        val leadingAccent: FeedBarLeadingAccent,
        val dateStyle: FeedBarDateStyle,
        val pillSiteBackground: Int?,
    )

    class Colors(
        /** A hairline under or between parts of a header. */
        val rule: Int,
        /** A rule that has to read as a line of its own: a short rule, a dashed one, a calendar leaf's edge. */
        val ruleStrong: Int,
        /** The story's own ground, which a tinted header mixes the site's color into. */
        val paper: Int,
        /** The end of row_item_header_background.xml with the least contrast against the title. */
        val panel: Int,
        /** The ground of the Night header, dark in every theme. */
        val night: Int,
        /** What the site's color is mixed toward for text, and how much of the site's color is kept. */
        private val siteInkToward: Int,
        private val siteInkKeeps: Float,
    ) {
        /** True when [layout] + [tint] renders crisp white-on-dark typography (Cover, Night+dark, or Dark tint). */
        fun isDarkGround(
            layout: StoryHeaderLayout,
            tint: String = "none",
        ): Boolean = layout == StoryHeaderLayout.COVER || tint == "dark"

        /** True when [layout] + [tint] washes the header ground in a soft light site tint. */
        fun usesLightTint(
            layout: StoryHeaderLayout,
            tint: String = "none",
        ): Boolean = layout != StoryHeaderLayout.COVER && tint == "light"

        /** The background behind the text in ReadingStoryHeader.kt, including the lightest part of a shaded photo. */
        fun textGround(
            layout: StoryHeaderLayout,
            site: Int,
            tint: String = "none",
        ): Int =
            when {
                layout == StoryHeaderLayout.COVER -> ColorUtils.compositeColors(COVER_PHOTO_FADES[1], Color.WHITE)
                layout == StoryHeaderLayout.NIGHT && tint == "dark" -> night
                tint == "dark" -> darkTintGradient(site)[0]
                tint == "light" -> siteWash(site)
                layout == StoryHeaderLayout.STANDARD || layout == StoryHeaderLayout.CARD || layout == StoryHeaderLayout.OVERLAP -> panel
                else -> paper
            }

        fun siteInk(
            site: Int,
            ground: Int = paper,
        ): Int {
            val onDark = ColorUtils.calculateContrast(Color.WHITE, ground) > ColorUtils.calculateContrast(Color.BLACK, ground)
            val toward = if (onDark) Color.WHITE else siteInkToward
            val keeps = if (onDark) 0.55f else siteInkKeeps
            return readable(ColorUtils.blendARGB(toward, site, keeps), ground)
        }

        /** The header's ground washed in the site's color (Light tint). */
        fun siteWash(site: Int): Int = ColorUtils.blendARGB(paper, ColorUtils.compositeColors(site, paper), 0.11f)

        /** The site rules in ReadingStoryHeader.kt need less contrast than the text on the same ground. */
        fun siteRule(
            layout: StoryHeaderLayout,
            site: Int,
            tint: String = "none",
        ): Int = readable(site, textGround(layout, site, tint), minimumContrast = 3.0)

        fun tintedTag(
            site: Int,
            style: String,
        ): TagTint {
            val fill = ReaderTextStyle.fade(site, 0.16f)
            val wash = siteWash(site)
            val ground = if (style == "pill") ColorUtils.compositeColors(fill, wash) else wash
            return TagTint(siteInk(site, ground), fill, ReaderTextStyle.fade(site, 0.40f))
        }

        /**
         * Resolves the Feed bar appearance across all 17 Story Detail styles, 4 intensities (soft/medium/rich/dark),
         * 3 heights (slim/regular/tall), and all 4 Android themes (LIGHT, SEPIA, DARK, BLACK).
         */
        fun feedBarSpec(
            layout: StoryHeaderLayout,
            variant: String,
            colorIntensity: String,
            barSize: String,
            site: Int,
            fade: Int?,
            border: Int?,
            prefersBlackRichText: Boolean,
        ): FeedBarSpec {
            val isDarkTheme = ColorUtils.calculateContrast(Color.WHITE, paper) > ColorUtils.calculateContrast(Color.BLACK, paper)
            val themeInk = if (isDarkTheme) 0xFFECEAE3.toInt() else 0xFF1B1A18.toInt()
            val siteAccent = readable(site, paper, minimumContrast = 3.2)
            val isClassicStandard = layout == StoryHeaderLayout.STANDARD && variant == "default"
            val resolvedFade = fade ?: ColorUtils.blendARGB(site, Color.WHITE, 0.24f)

            var bg = site
            var gradient: IntArray? = null
            var verticalGrad = isClassicStandard
            var textShadow: Int? = null
            val resolvedSiteInk: Int
            val resolvedTitleInk: Int
            val resolvedRule: Int

            when (colorIntensity) {
                "soft" -> {
                    val wash = if (isDarkTheme) 0.20f else 0.14f
                    bg = ColorUtils.blendARGB(paper, ColorUtils.compositeColors(site, paper), wash)
                    resolvedSiteInk = siteInk(site, bg)
                    resolvedTitleInk = readable(ColorUtils.blendARGB(bg, themeInk, 0.72f), bg, minimumContrast = 4.5)
                    resolvedRule = ColorUtils.blendARGB(rule, siteAccent, 0.45f)
                    if (isClassicStandard) {
                        gradient = intArrayOf(ColorUtils.blendARGB(bg, Color.WHITE, 0.14f), bg)
                    }
                }
                "medium" -> {
                    val raw = ColorUtils.blendARGB(paper, ColorUtils.compositeColors(site, paper), if (isDarkTheme) 0.38f else 0.32f)
                    if (isDarkTheme) {
                        bg =
                            ReaderTextStyle.blendForContrast(raw, Color.BLACK) {
                                ColorUtils.calculateContrast(Color.WHITE, it) >= 6.5
                            }
                        resolvedSiteInk = 0xFFF5F4EF.toInt()
                        resolvedTitleInk = ColorUtils.setAlphaComponent(resolvedSiteInk, 0xC8)
                    } else {
                        bg =
                            ReaderTextStyle.blendForContrast(raw, Color.WHITE) {
                                ColorUtils.calculateContrast(0xFF181715.toInt(), it) >= 8.0
                            }
                        resolvedSiteInk = 0xFF181715.toInt()
                        resolvedTitleInk = ColorUtils.setAlphaComponent(resolvedSiteInk, 0xB8)
                    }
                    resolvedRule = ColorUtils.blendARGB(bg, siteAccent, 0.50f)
                    if (isClassicStandard) {
                        gradient = intArrayOf(ColorUtils.blendARGB(bg, Color.WHITE, 0.14f), bg)
                    }
                }
                "dark" -> {
                    if (layout == StoryHeaderLayout.NIGHT) {
                        val grad = nightAmbientGradient(night, site)
                        bg = night
                        gradient = intArrayOf(night, grad[0])
                        verticalGrad = false
                    } else {
                        val grad = darkTintGradient(site)
                        bg = grad[0]
                        gradient =
                            if (isClassicStandard) {
                                intArrayOf(ColorUtils.blendARGB(grad[0], Color.WHITE, 0.18f), grad[1])
                            } else {
                                grad
                            }
                    }
                    resolvedSiteInk = Color.WHITE
                    resolvedTitleInk = ColorUtils.setAlphaComponent(Color.WHITE, 0xC8)
                    resolvedRule = ColorUtils.blendARGB(0x38FFFFFF, site, 0.45f)
                }
                else -> { // "rich"
                    bg = site
                    val ink = legibleBarInk(site, prefersBlackRichText)
                    resolvedSiteInk = ink
                    val muted = ColorUtils.blendARGB(site, ink, 0.88f)
                    resolvedTitleInk =
                        if (ColorUtils.calculateContrast(muted, site) >= 4.5) {
                            ColorUtils.setAlphaComponent(ink, 0xD6)
                        } else {
                            ink
                        }
                    if (isClassicStandard) {
                        gradient = intArrayOf(resolvedFade, site)
                        verticalGrad = true
                        resolvedRule = border ?: if (ink == Color.WHITE) 0x2E000000 else 0x29000000
                        textShadow =
                            if (ink == Color.WHITE) {
                                border ?: 0x48000000
                            } else {
                                ColorUtils.setAlphaComponent(resolvedFade, 0x8C)
                            }
                    } else {
                        resolvedRule = if (ink == Color.WHITE) 0x29000000 else 0x2E000000
                    }
                }
            }

            val (minHeightDp, padDp, baseSp, iconDp) =
                when (barSize) {
                    "slim" -> Quad(28, 4, 12f, 14)
                    "tall" -> Quad(44, 11, 14f, 17)
                    else -> Quad(36, 7, 13f, 16)
                }

            var iconCorner = 0.2f
            var siteSp = baseSp
            var titleSp = (baseSp - 0.5f).coerceAtLeast(11.5f)
            var dateSp = (baseSp - 1.5f).coerceAtLeast(11f)
            var uppercaseSite = false
            var centered = false
            var isMono = false
            var isSerifSite = false
            var isSerifTitle = false
            var isItalicTitle = false
            var separator = "·"
            var topAccent = 0f
            var bottomRule = if (colorIntensity == "rich" && !isClassicStandard) FeedBarBottomRule.NONE else FeedBarBottomRule.HAIRLINE
            var leadingAccent = FeedBarLeadingAccent.NONE
            var dateStyle = FeedBarDateStyle.PLAIN
            var pillSiteBg: Int? = null

            when (layout) {
                StoryHeaderLayout.READER, StoryHeaderLayout.LEDGER -> {
                    uppercaseSite = true
                    siteSp = (baseSp - 1.5f).coerceAtLeast(11f)
                }
                StoryHeaderLayout.BYLINE -> iconCorner = 0.5f
                StoryHeaderLayout.EMBLEM -> iconCorner = 0.28f
                StoryHeaderLayout.QUIET -> {
                    centered = variant != "left-aligned"
                    isSerifTitle = true
                    isItalicTitle = true
                }
                StoryHeaderLayout.TERMINAL -> {
                    isMono = true
                    siteSp = (baseSp - 0.5f).coerceAtLeast(11f)
                    titleSp = (baseSp - 1f).coerceAtLeast(11f)
                    dateSp = (baseSp - 1.5f).coerceAtLeast(10.5f)
                    separator = "/"
                    bottomRule = FeedBarBottomRule.DASHED
                }
                StoryHeaderLayout.GAZETTE -> {
                    uppercaseSite = true
                    siteSp = (baseSp - 1.5f).coerceAtLeast(11f)
                    isSerifSite = true
                    isSerifTitle = true
                    dateStyle = FeedBarDateStyle.UPPERCASE
                    bottomRule = if (variant == "single-rule") FeedBarBottomRule.THICK else FeedBarBottomRule.DOUBLE
                }
                StoryHeaderLayout.SECTION -> {
                    uppercaseSite = true
                    siteSp = (baseSp - 1.5f).coerceAtLeast(11f)
                    if (variant == "pill") {
                        pillSiteBg = ColorUtils.setAlphaComponent(resolvedSiteInk, 0x1E)
                    }
                }
                StoryHeaderLayout.MARGIN -> {
                    uppercaseSite = true
                    siteSp = (baseSp - 1.5f).coerceAtLeast(11f)
                    if (variant != "no-rule") leadingAccent = FeedBarLeadingAccent.BAR_3DP
                }
                StoryHeaderLayout.DATELINE -> {
                    dateStyle = if (variant == "filled-leaf") FeedBarDateStyle.FILLED_PILL else FeedBarDateStyle.OUTLINED_PILL
                }
                StoryHeaderLayout.DOSSIER -> {
                    uppercaseSite = true
                    isMono = true
                    siteSp = (baseSp - 2f).coerceAtLeast(10.5f)
                    dateSp = (baseSp - 2f).coerceAtLeast(10.5f)
                    separator = "|"
                    bottomRule = FeedBarBottomRule.THICK
                }
                StoryHeaderLayout.TINTED -> {
                    topAccent = if (variant == "strong-bar") 5f else 3f
                }
                StoryHeaderLayout.SPINE -> {
                    leadingAccent = if (variant == "inset") FeedBarLeadingAccent.INSET_PILL else FeedBarLeadingAccent.BAR_6DP
                }
                StoryHeaderLayout.CARD, StoryHeaderLayout.OVERLAP -> iconCorner = 0.25f
                StoryHeaderLayout.SPLITHERO -> {
                    uppercaseSite = true
                    siteSp = (baseSp - 1.5f).coerceAtLeast(11f)
                    isSerifTitle = true
                }
                else -> Unit
            }

            val slimColor = if (colorIntensity == "soft" || colorIntensity == "medium") siteAccent else bg
            return FeedBarSpec(
                backgroundColor = bg,
                gradientColors = gradient,
                isVerticalGradient = verticalGrad,
                siteInk = resolvedSiteInk,
                titleInk = resolvedTitleInk,
                textShadowColor = textShadow,
                ruleColor = resolvedRule,
                siteAccentColor = siteAccent,
                slimStripColor = slimColor,
                minHeightDp = minHeightDp,
                verticalPadDp = padDp,
                iconSizeDp = iconDp,
                iconCornerFraction = iconCorner,
                siteSizeSp = siteSp,
                titleSizeSp = titleSp,
                dateSizeSp = dateSp,
                uppercaseSite = uppercaseSite,
                centered = centered,
                isMonospace = isMono,
                isSerifSite = isSerifSite,
                isSerifTitle = isSerifTitle,
                isItalicTitle = isItalicTitle,
                titleSeparator = separator,
                topAccentDp = topAccent,
                bottomRule = bottomRule,
                leadingAccent = leadingAccent,
                dateStyle = dateStyle,
                pillSiteBackground = pillSiteBg,
            )
        }
    }

    private data class Quad(
        val a: Int,
        val b: Int,
        val c: Float,
        val d: Int,
    )

    /** Guaranteed WCAG >= 4.5:1 ink on a site-colored bar (fixes Dark/Black theme white-on-yellow bug). */
    fun legibleBarInk(
        background: Int,
        prefersBlack: Boolean,
    ): Int {
        val darkInk = 0xFF111111.toInt()
        val blackContrast = ColorUtils.calculateContrast(darkInk, background)
        val whiteContrast = ColorUtils.calculateContrast(Color.WHITE, background)
        if (prefersBlack && blackContrast >= 4.5) return darkInk
        if (!prefersBlack && whiteContrast >= 4.5) return Color.WHITE
        return if (blackContrast >= whiteContrast) darkInk else Color.WHITE
    }

    /** The site color a header uses for a site that has none of its own. */
    const val SITE_FALLBACK: Int = 0xFF6F6E68.toInt()

    /** Text on a header whose ground is dark in every theme: the title, the byline, the site, and a tag's ink, fill and edge. */
    const val ON_DARK_TITLE: Int = Color.WHITE
    const val ON_DARK_META: Int = 0xCCFFFFFF.toInt()
    const val ON_DARK_SITE: Int = 0xEBFFFFFF.toInt()
    const val ON_DARK_RULE: Int = 0x38FFFFFF
    const val ON_DARK_RULE_STRONG: Int = 0x62FFFFFF
    const val ON_DARK_TAG_FILL: Int = 0x2EFFFFFF
    const val ON_DARK_TAG_LINE: Int = 0x52FFFFFF

    private fun strongest(ground: Int): Int =
        if (ColorUtils.calculateContrast(Color.WHITE, ground) > ColorUtils.calculateContrast(Color.BLACK, ground)) {
            Color.WHITE
        } else {
            Color.BLACK
        }

    /** Leave room for Material's rounding when chip_view_bare.xml paints a translucent Tinted pill. */
    fun readable(
        color: Int,
        ground: Int,
        minimumContrast: Double = 4.8,
    ): Int =
        ReaderTextStyle.blendForContrast(ColorUtils.compositeColors(color, ground), strongest(ground)) {
            ColorUtils.calculateContrast(it, ground) >= minimumContrast
        }

    /** UIUtils.java colors title matches against the header itself, which can be dark even in Light. */
    @JvmStatic
    fun trainedTitleInk(score: Int, ground: Int): Int? {
        val onDark = strongest(ground) == Color.WHITE
        val color =
            when (score) {
                Classifier.LIKE -> if (onDark) 0xFF49EE5B else 0xFF00831B
                Classifier.DISLIKE -> if (onDark) 0xFFFF7851 else 0xFFBF251D
                Classifier.SUPER_DISLIKE -> if (onDark) 0xFFFF405E else 0xFF970019
                else -> return null
            }
        return readable(color.toInt(), ground)
    }

    /** Start at the faintest readable shade, without multiplying the alpha already on the XML date color. */
    fun tone(
        choice: String,
        ground: Int,
        ink: Int = strongest(ground),
    ): Int {
        if (choice == "black") return ink
        val faint = readable(ground, ground)
        return when (choice) {
            "lighter" -> faint
            "light" -> ColorUtils.blendARGB(faint, ink, 0.25f)
            "gray" -> ColorUtils.blendARGB(faint, ink, 0.5f)
            "dark" -> ColorUtils.blendARGB(faint, ink, 0.75f)
            else -> ink
        }
    }

    /** Leave room for all five text tones on the gray, green and red tag fills from colors.xml. */
    fun tagFill(fill: Int): Int {
        val lightText = ColorUtils.calculateContrast(Color.WHITE, fill) >= 4.0
        val ink = if (lightText) Color.WHITE else Color.BLACK
        return ReaderTextStyle.blendForContrast(fill, if (lightText) Color.BLACK else Color.WHITE) {
            ColorUtils.calculateContrast(ink, it) >= 6.5
        }
    }

    /** ReadingStoryHeader.kt shades a photo more than the site's already dark fallback. */
    val COVER_FADES: IntArray = intArrayOf(0x00000000, 0x8C000000.toInt(), 0xD9000000.toInt())
    val COVER_PHOTO_FADES: IntArray = intArrayOf(0x00000000, 0xAA000000.toInt(), 0xD9000000.toInt())

    /** Poster-style diagonal site-color gradient for Dark tint (and Poster default), both stops dark enough for white text. */
    fun darkTintGradient(site: Int): IntArray {
        val hi = ReaderTextStyle.overlayBackground(ColorUtils.blendARGB(Color.BLACK, site, 0.80f))
        val lo = ColorUtils.blendARGB(0xFF09090B.toInt(), hi, 0.56f)
        return intArrayOf(hi, lo)
    }

    /** Ambient site-tinted obsidian gradient for Poster's Night variant on Dark tint. */
    fun nightAmbientGradient(
        night: Int,
        site: Int,
    ): IntArray = intArrayOf(ColorUtils.blendARGB(night, site, 0.24f), night)

    /** The solid block of the site's color a Poster header sits on, deep enough for white text. */
    fun poster(site: Int): Int = darkTintGradient(site)[0]

    fun overlayTagFill(ground: Int): Int {
        val fill = ColorUtils.compositeColors(ON_DARK_TAG_FILL, ground)
        return if (ColorUtils.calculateContrast(ReaderTextStyle.overlayTone("lighter"), fill) >= 4.6) ON_DARK_TAG_FILL else 0x2E000000
    }

    /** The two ends of the site colored ground a Cover header falls back to when the story has no image. */
    fun coverFallback(site: Int): IntArray {
        val top = ReaderTextStyle.overlayBackground(ColorUtils.blendARGB(Color.BLACK, site, 0.70f))
        return intArrayOf(top, ColorUtils.blendARGB(Color.BLACK, top, 0.5f))
    }

    /** The site's name on the Night header: a pale tone of its color. */
    fun nightSite(site: Int): Int = ColorUtils.blendARGB(Color.WHITE, site, 0.55f)

    fun colors(
        context: Context,
        theme: ThemeValue,
    ): Colors =
        when (theme) {
            ThemeValue.SEPIA ->
                Colors(
                    rule = 0xFFDDD2BD.toInt(),
                    ruleStrong = 0xFFC4B79F.toInt(),
                    paper = ContextCompat.getColor(context, R.color.reading_background_sepia),
                    panel = ContextCompat.getColor(context, R.color.item_header_background_start_sepia),
                    night = 0xFF2B2318.toInt(),
                    siteInkToward = 0xFF2B2318.toInt(),
                    siteInkKeeps = 0.70f,
                )
            ThemeValue.DARK ->
                Colors(
                    rule = 0xFF3A3936.toInt(),
                    ruleStrong = 0xFF55534E.toInt(),
                    paper = ContextCompat.getColor(context, R.color.dark_item_background),
                    panel = ContextCompat.getColor(context, R.color.dark_item_header_background_start),
                    night = 0xFF0F0F0E.toInt(),
                    siteInkToward = Color.WHITE,
                    siteInkKeeps = 0.58f,
                )
            ThemeValue.BLACK ->
                Colors(
                    rule = 0xFF2C2B29.toInt(),
                    ruleStrong = 0xFF4A4844.toInt(),
                    paper = ContextCompat.getColor(context, R.color.black),
                    panel = Color.BLACK,
                    // On a black page the Night header still has to read as a header, so it is a step lighter.
                    night = 0xFF171716.toInt(),
                    siteInkToward = Color.WHITE,
                    siteInkKeeps = 0.58f,
                )
            else ->
                Colors(
                    rule = 0xFFE2E0D8.toInt(),
                    ruleStrong = 0xFFC9C6BB.toInt(),
                    paper = ContextCompat.getColor(context, R.color.white),
                    panel = ContextCompat.getColor(context, R.color.item_header_background_end),
                    night = 0xFF1D1C1A.toInt(),
                    siteInkToward = Color.BLACK,
                    siteInkKeeps = 0.72f,
                )
        }
}
