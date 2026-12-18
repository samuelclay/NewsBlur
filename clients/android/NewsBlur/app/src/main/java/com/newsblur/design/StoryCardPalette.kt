package com.newsblur.design

import android.graphics.Color
import androidx.core.graphics.ColorUtils
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.StoryCardGround
import com.newsblur.util.UIUtils
import kotlin.math.roundToInt

/**
 * StoryCardPalette.kt centralizes the four-theme palette (Light, Sepia, Dark, Black OLED) for all
 * 16 Grid presets and 16 Magazine presets (StoryGridCardBinder.kt, StoryMagazineCardBinder.kt),
 * matching the shared cross-platform contract tokens. In OLED Black, card surface is #121214 with
 * a subtle hairline border so cards never vanish against the #000000 canvas.
 */
object StoryCardPalette {
    const val DEFAULT_SITE_COLOR: Int = 0xFF548940.toInt()
    const val DEFAULT_SITE_COLOR_SECONDARY: Int = 0xFF3A632B.toInt()

    data class Colors(
        val canvas: Int,
        val gridCanvas: Int,
        val surface: Int,
        val surfaceSoft: Int,
        val tintBase: Int,
        val text: Int,
        val textSec: Int,
        val textMuted: Int,
        val textFaint: Int,
        val border: Int,
        val borderStrong: Int,
        val rule: Int,
        val ruleStrong: Int,
        val imgOutline: Int,
        val unreadDot: Int,
        val focusDot: Int,
        val hiddenDot: Int,
        val savedTint: Int,
        val sharedTint: Int,
        val glassBg: Int,
        val glassText: Int,
        val glassSub: Int,
        val glassBorder: Int,
        val pillBg: Int,
        val tintPct: Float,
        val tintBorderPct: Float,
        val siteInkMix: Int,
        val siteInkPct: Float,
        val readOpacity: Float,
        val cardElevationDp: Float,
        val floatElevationDp: Float,
        val isDark: Boolean,
    ) {
        /** The Spine fade in StoryGridCardBinder.kt is the strongest wash behind ordinary card text. */
        val ink by lazy {
            val site = if (isDark) Color.WHITE else Color.BLACK
            ReaderTextStyle.StoryInk(text, spineNoImgGradient(site).first())
        }

        /** StoryRowCanvas.kt and the card binders fade the artwork away from the text color, including Poster’s dark ink. */
        fun photoReadTint(
            choice: String?,
            isRead: Boolean,
            ink: Int = Color.WHITE,
        ): Int {
            if (!isRead || choice == "weight") return Color.TRANSPARENT
            val strength =
                when (choice) {
                    "soft" -> 0.28f
                    "dim" -> 0.68f
                    "ghost" -> 0.80f
                    else -> 1f - readOpacity
                }
            val tint = if (ink == Color.WHITE) 0xFF101012.toInt() else Color.WHITE
            return ColorUtils.setAlphaComponent(tint, (255f * strength).roundToInt())
        }

        fun groundColor(ground: StoryCardGround): Int =
            when (ground) {
                StoryCardGround.CANVAS -> canvas
                StoryCardGround.GRID_CANVAS -> gridCanvas
                StoryCardGround.SURFACE -> surface
            }

        /** Contrast-tuned version of the site's favicon hue for readable labels on this theme's paper. */
        fun siteInk(site: Int): Int = ColorUtils.blendARGB(siteInkMix, site, siteInkPct)

        /** Ensures near-white favicons stay visible on light paper and near-black ones on dark paper. */
        fun visibleBarColor(site: Int): Int {
            val lum = ColorUtils.calculateLuminance(site)
            return when {
                !isDark && lum > 0.85 -> ColorUtils.blendARGB(site, ruleStrong, 0.72f)
                isDark && lum < 0.04 -> ColorUtils.blendARGB(site, Color.WHITE, 0.30f)
                else -> site
            }
        }

        /** Low-saturation site-hue card background wash (Tinted grid / Tinted Spread magazine). */
        fun siteTint(site: Int): Int = ColorUtils.blendARGB(tintBase, site, tintPct)

        /** Hairline border tinted by the site's favicon hue. */
        fun siteTintBorder(site: Int): Int =
            ColorUtils.setAlphaComponent(site, (255f * tintBorderPct).roundToInt().coerceIn(0, 255))

        /** Placeholder tint behind a loading thumbnail. */
        fun imagePlaceholder(site: Int): Int = ColorUtils.blendARGB(surfaceSoft, site, 0.14f)

        /** Maps `lighter`, `light`, `gray`, `dark`, `black` choices onto this theme's text hierarchy. */
        fun textTone(choice: String?): Int =
            when (choice) {
                "lighter" -> textFaint
                "light" -> textMuted
                "gray" -> textSec
                "dark" -> ColorUtils.blendARGB(textSec, text, 0.55f)
                else -> text
            }

        private fun posterColor(site: Int): Int = ColorUtils.blendARGB(0xFF111111.toInt(), site, 0.88f)

        fun posterInk(
            site: Int,
            hasImage: Boolean,
        ): Int = foregroundOn(if (hasImage) posterColor(site) else site)

        fun posterUnreadDot(ink: Int): Int = if (ink == Color.WHITE) 0xFFFFD68A.toInt() else 0xFF885000.toInt()

        fun posterFocusDot(ink: Int): Int = if (ink == Color.WHITE) 0xFFA3F79A.toInt() else 0xFF256826.toInt()

        fun posterMasthead(
            site: Int,
            hasImage: Boolean,
        ): Int {
            val ink = posterInk(site, hasImage)
            if (hasImage) return ReaderTextStyle.overlayBackground(posterColor(site), ink)
            return if (ink == Color.WHITE) 0x38000000 else 0x38FFFFFF
        }

        fun posterGradient(
            site1: Int,
            site2: Int,
        ): IntArray {
            val ink = foregroundOn(site1)
            val start = ReaderTextStyle.overlayBackground(ColorUtils.blendARGB(0xFF181818.toInt(), site1, 0.92f), ink)
            val end = ReaderTextStyle.overlayBackground(ColorUtils.blendARGB(Color.BLACK, site2, 0.95f), ink)
            // In StoryCardPalette.kt two light hues can mix to a darker shade under the title.
            val middle = ReaderTextStyle.overlayBackground(ColorUtils.blendARGB(start, end, 0.5f), ink)
            return intArrayOf(start, middle, end)
        }

        fun coverGradient(site1: Int): IntArray =
            intArrayOf(
                ColorUtils.blendARGB(0xFF1A1A1E.toInt(), site1, 0.88f),
                0xFF121216.toInt(),
            )

        /** StoryGridCardBinder.kt draws the caption on translucent paper, even on pure white and black photos. */
        fun glassTone(choice: String): Int =
            if (choice == "lighter") ReaderTextStyle.fade(glassSub, 0.88f) else ReaderTextStyle.headerTone(choice, glassSub, glassText)

        fun glassGradient(
            site1: Int,
            site2: Int,
            hasImage: Boolean,
        ): IntArray {
            val start = ColorUtils.blendARGB(0xFF202226.toInt(), site1, 0.65f)
            val end = ColorUtils.blendARGB(0xFF0E1012.toInt(), site2, 0.85f)
            if (hasImage) return intArrayOf(start, end)
            return intArrayOf(ReaderTextStyle.overlayBackground(start), ReaderTextStyle.overlayBackground(end))
        }

        fun spineNoImgGradient(site1: Int): IntArray =
            intArrayOf(
                ColorUtils.blendARGB(surface, site1, 0.18f),
                surface,
            )
    }

    /** Crisp white or near-black ink for saturated site-colored badges and poster mastheads. */
    fun foregroundOn(background: Int): Int =
        if (ColorUtils.calculateLuminance(background) > 0.46) 0xEB18181A.toInt() else Color.WHITE

    fun decodeSiteColors(
        rawColor: String?,
        rawFade: String?,
    ): Pair<Int, Int> {
        val primary = UIUtils.decodeColourValue(rawColor, DEFAULT_SITE_COLOR)
        val decodedFade =
            if (!rawFade.isNullOrBlank()) UIUtils.decodeColourValue(rawFade, primary) else primary
        val secondary =
            if (decodedFade == primary) {
                ColorUtils.blendARGB(primary, Color.BLACK, 0.30f)
            } else {
                decodedFade
            }
        return primary to secondary
    }

    /** Eased dark bottom gradient scrim for full-bleed Cover cards (`G14`, `M14`). */
    val COVER_SCRIM_COLORS: IntArray =
        intArrayOf(
            0x47000000,
            0x08000000,
            0xB4000000.toInt(),
            0xE0000000.toInt(),
        )

    /** Frosted dark pill backing used atop full-bleed Cover photography (`G14`, `M14`). */
    const val COVER_PILL_BG: Int = 0xA30F0F12.toInt()
    const val COVER_PILL_BORDER: Int = 0x2EFFFFFF
    const val COVER_OUTLINE: Int = 0x24FFFFFF
    const val COVER_META_TEXT: Int = 0xBDFFFFFF.toInt()
    const val COVER_SAVED_TINT: Int = 0xFF8CE7F5.toInt()

    private val light =
        Colors(
            canvas = 0xFFF4F4F1.toInt(),
            gridCanvas = 0xFFECECE8.toInt(),
            surface = 0xFFFFFFFF.toInt(),
            surfaceSoft = 0xFFF7F7F4.toInt(),
            tintBase = 0xFFFFFFFF.toInt(),
            text = 0xFF1B1B1D.toInt(),
            textSec = 0xFF494843.toInt(),
            textMuted = 0xFF78766E.toInt(),
            textFaint = 0xFF9A988F.toInt(),
            border = 0x171B1B1D,
            borderStrong = 0x2E1B1B1D,
            rule = 0xFFDEDCD4.toInt(),
            ruleStrong = 0xFFC6C3B7.toInt(),
            imgOutline = 0x14000000,
            unreadDot = 0xFFD98E2B.toInt(),
            focusDot = 0xFF4C9440.toInt(),
            hiddenDot = 0xFFC0483E.toInt(),
            savedTint = 0xFF2B8A9C.toInt(),
            sharedTint = 0xFF528A3F.toInt(),
            glassBg = 0xD1FCFCFA.toInt(),
            glassText = 0xFF18181A.toInt(),
            glassSub = 0xFF44433E.toInt(),
            glassBorder = 0x8CFFFFFF.toInt(),
            pillBg = 0x0F1B1B1D,
            tintPct = 0.08f,
            tintBorderPct = 0.20f,
            siteInkMix = 0xFF000000.toInt(),
            siteInkPct = 0.74f,
            readOpacity = 0.52f,
            cardElevationDp = 1.5f,
            floatElevationDp = 3.5f,
            isDark = false,
        )

    private val sepia =
        Colors(
            canvas = 0xFFF3E2CB.toInt(),
            gridCanvas = 0xFFEAD5B8.toInt(),
            surface = 0xFFFAF2E6.toInt(),
            surfaceSoft = 0xFFF1E0C9.toInt(),
            tintBase = 0xFFFAF2E6.toInt(),
            text = 0xFF2D2318.toInt(),
            textSec = 0xFF564635.toInt(),
            textMuted = 0xFF826E58.toInt(),
            textFaint = 0xFF9E8A73.toInt(),
            border = 0x214A361C,
            borderStrong = 0x404A361C,
            rule = 0xFFDCC8AC.toInt(),
            ruleStrong = 0xFFC2A884.toInt(),
            imgOutline = 0x1F3A2812,
            unreadDot = 0xFFC67D20.toInt(),
            focusDot = 0xFF458238.toInt(),
            hiddenDot = 0xFFB04338.toInt(),
            savedTint = 0xFF257584.toInt(),
            sharedTint = 0xFF4C7C3B.toInt(),
            glassBg = 0xDEFAF1E4.toInt(),
            glassText = 0xFF2A2016.toInt(),
            glassSub = 0xFF544434.toInt(),
            glassBorder = 0x8CFFF8EE.toInt(),
            pillBg = 0x144A361C,
            tintPct = 0.09f,
            tintBorderPct = 0.22f,
            siteInkMix = 0xFF2B1F12.toInt(),
            siteInkPct = 0.70f,
            readOpacity = 0.54f,
            cardElevationDp = 1.5f,
            floatElevationDp = 3.5f,
            isDark = false,
        )

    private val dark =
        Colors(
            canvas = 0xFF252528.toInt(),
            gridCanvas = 0xFF1D1D20.toInt(),
            surface = 0xFF2F2F33.toInt(),
            surfaceSoft = 0xFF2A2A2E.toInt(),
            tintBase = 0xFF2D2D31.toInt(),
            text = 0xFFECECEE.toInt(),
            textSec = 0xFFB9B9C0.toInt(),
            textMuted = 0xFF8B8B93.toInt(),
            textFaint = 0xFF6B6B73.toInt(),
            border = 0x17FFFFFF,
            borderStrong = 0x2EFFFFFF,
            rule = 0x17FFFFFF,
            ruleStrong = 0x38FFFFFF,
            imgOutline = 0x1AFFFFFF,
            unreadDot = 0xFFE5A03D.toInt(),
            focusDot = 0xFF63B355.toInt(),
            hiddenDot = 0xFFE06C62.toInt(),
            savedTint = 0xFF40AEC2.toInt(),
            sharedTint = 0xFF72B35B.toInt(),
            glassBg = 0xDB222226.toInt(),
            glassText = 0xFFF2F2F4.toInt(),
            glassSub = 0xFFC4C4CB.toInt(),
            glassBorder = 0x24FFFFFF,
            pillBg = 0x14FFFFFF,
            tintPct = 0.12f,
            tintBorderPct = 0.28f,
            siteInkMix = 0xFFFFFFFF.toInt(),
            siteInkPct = 0.62f,
            readOpacity = 0.48f,
            cardElevationDp = 0f,
            floatElevationDp = 0f,
            isDark = true,
        )

    private val black =
        Colors(
            canvas = 0xFF000000.toInt(),
            gridCanvas = 0xFF000000.toInt(),
            surface = 0xFF121214.toInt(),
            surfaceSoft = 0xFF0C0C0E.toInt(),
            tintBase = 0xFF111113.toInt(),
            text = 0xFFF0F0F2.toInt(),
            textSec = 0xFFB2B2B8.toInt(),
            textMuted = 0xFF818189.toInt(),
            textFaint = 0xFF606068.toInt(),
            border = 0x1CFFFFFF,
            borderStrong = 0x38FFFFFF,
            rule = 0x1AFFFFFF,
            ruleStrong = 0x3DFFFFFF,
            imgOutline = 0x1AFFFFFF,
            unreadDot = 0xFFEAA644.toInt(),
            focusDot = 0xFF68BE5A.toInt(),
            hiddenDot = 0xFFE57368.toInt(),
            savedTint = 0xFF42B6CB.toInt(),
            sharedTint = 0xFF74BE5B.toInt(),
            glassBg = 0xD1101012.toInt(),
            glassText = 0xFFF4F4F6.toInt(),
            glassSub = 0xFFC2C2C9.toInt(),
            glassBorder = 0x26FFFFFF,
            pillBg = 0x17FFFFFF,
            tintPct = 0.14f,
            tintBorderPct = 0.32f,
            siteInkMix = 0xFFFFFFFF.toInt(),
            siteInkPct = 0.58f,
            readOpacity = 0.44f,
            cardElevationDp = 0f,
            floatElevationDp = 0f,
            isDark = true,
        )

    @JvmStatic
    fun colors(theme: ThemeValue): Colors =
        when (theme) {
            ThemeValue.SEPIA -> sepia
            ThemeValue.DARK -> dark
            ThemeValue.BLACK -> black
            else -> light
        }
}
