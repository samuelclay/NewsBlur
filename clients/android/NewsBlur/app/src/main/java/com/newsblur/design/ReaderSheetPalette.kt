package com.newsblur.design

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import com.newsblur.util.PrefConstants.ThemeValue

/**
 * ReaderSheetPalette.kt centralizes the Window Light (Variation C) dialog and bottom-sheet
 * palette across Light, Sepia, Dark, and Black so every Compose and XML sheet stays aligned.
 */
object ReaderSheetPalette {
    data class SemanticTint(
        val foreground: Color,
        val background: Color,
    )

    data class ShortcutTints(
        val describe: SemanticTint,
        val webFeed: SemanticTint,
        val popular: SemanticTint,
        val youtube: SemanticTint,
        val reddit: SemanticTint,
        val newsletters: SemanticTint,
        val podcasts: SemanticTint,
        val googleNews: SemanticTint,
        val trending: SemanticTint,
    )

    private val lightShortcutTints =
        ShortcutTints(
            describe = SemanticTint(Color(0xFF5B5BD6), Color(0x1C5B5BD6)),
            webFeed = SemanticTint(Color(0xFF468630), Color(0x1F468630)),
            popular = SemanticTint(Color(0xFFD9621C), Color(0x1FD9621C)),
            youtube = SemanticTint(Color(0xFFD12C2C), Color(0x1CD12C2C)),
            reddit = SemanticTint(Color(0xFFDC4C14), Color(0x1CDC4C14)),
            newsletters = SemanticTint(Color(0xFF2B6CB0), Color(0x1C2B6CB0)),
            podcasts = SemanticTint(Color(0xFF7C3AED), Color(0x1C7C3AED)),
            googleNews = SemanticTint(Color(0xFF0F766E), Color(0x1C0F766E)),
            trending = SemanticTint(Color(0xFFB45309), Color(0x1CB45309)),
        )

    private val darkShortcutTints =
        ShortcutTints(
            describe = SemanticTint(Color(0xFF9E9EFF), Color(0x269E9EFF)),
            webFeed = SemanticTint(Color(0xFF86CA6D), Color(0x2686CA6D)),
            popular = SemanticTint(Color(0xFFFB923C), Color(0x26FB923C)),
            youtube = SemanticTint(Color(0xFFF87171), Color(0x26F87171)),
            reddit = SemanticTint(Color(0xFFFB8152), Color(0x26FB8152)),
            newsletters = SemanticTint(Color(0xFF60A5FA), Color(0x2660A5FA)),
            podcasts = SemanticTint(Color(0xFFC084FC), Color(0x26C084FC)),
            googleNews = SemanticTint(Color(0xFF5EEAD4), Color(0x245EEAD4)),
            trending = SemanticTint(Color(0xFFFBBF24), Color(0x26FBBF24)),
        )

    @JvmStatic fun destructiveArgb(theme: ThemeValue): Int =
        when (theme) {
            ThemeValue.DARK, ThemeValue.BLACK -> 0xFFF08A80.toInt()
            ThemeValue.SEPIA -> 0xFFAE3F37.toInt()
            else -> 0xFFB74444.toInt()
        }

    @JvmStatic fun menuRowHighlightArgb(theme: ThemeValue): Int =
        when (theme) {
            ThemeValue.DARK -> 0x26FFFFFF
            ThemeValue.BLACK -> 0x30FFFFFF
            ThemeValue.SEPIA -> 0x387D5637
            else -> 0x307A6438
        }

    @JvmStatic fun loadingLowArgb(theme: ThemeValue): Int =
        when (theme) {
            ThemeValue.DARK -> 0xFF243650.toInt()
            ThemeValue.BLACK -> 0xFF15243A.toInt()
            else -> 0xFFE1EBFF.toInt()
        }

    @JvmStatic fun loadingHighArgb(theme: ThemeValue): Int =
        when (theme) {
            ThemeValue.BLACK -> 0xFF456DA6.toInt()
            else -> 0xFF5C89C9.toInt()
        }

    data class Colors(
        val background: Color,
        val cardBackground: Color,
        val border: Color,
        val textPrimary: Color,
        val textSecondary: Color,
        val inputBackground: Color,
        val primaryAction: Color = Color(0xFF588B43),
        val selectionAccent: Color = Color(0xFF3B6FB8),
        val accent: Color = primaryAction,
        val siteFormBackground: Color = background,
        val siteButton: Color = primaryAction,
        val siteLink: Color = selectionAccent,
        val fresh: Color = Color(0xFF3B8C40),
        val stale: Color = Color(0xFFC96F16),
        val recessed: Color = Color(0xFFECEEE9),
        val separator: Color = Color(0x1420221C),
        val textTertiary: Color = Color(0xFF969991),
        val grabber: Color = Color(0x382A2C29),
        val closeFill: Color = Color(0x142A2C29),
        val disabledActionBackground: Color = Color(0x172A2C29),
        val disabledActionForeground: Color = Color(0x5C2A2C29),
        val errorForeground: Color = Color(0xFFB91C1C),
        val errorBackground: Color = Color(0x17CC2626),
        val shadow: Color = Color(0x0E141812),
        val isDark: Boolean = false,
        val tints: ShortcutTints = lightShortcutTints,
        // ReaderSheetPalette.kt: the Style screen's pills (fragment/ReaderStyleSheet.kt), after the web's style
        // menu (media/css/reader/appearance_popover.css): a faint fill at rest, NewsBlur blue when chosen, and a
        // hairline between groups. A new theme sets these beside its other colors below.
        val chip: Color = Color(0x12000000),
        val chipSelected: Color = if (isDark) Color(0xFF4677BC) else selectionAccent,
        val onChipSelected: Color = Color.White,
        val offSwitchLabelAlpha: Float = 0.72f,
        // ReaderSheetPalette.kt: blue text on the sheet itself, such as the Style sheet's Done. Lighter than
        // the selected pill in dark themes, where the pill's blue is too dim to read as text.
        val action: Color = selectionAccent,
        val rule: Color = separator,
        // ReaderSheetPalette.kt: centralized tokens for the redesigned Style sheet (ReaderStyleSheet.kt):
        // subtle amber dot for modified Styles, inline Reset chip, per-style Variant tray, and evenly-weighted
        // spectrum tracks. A new theme (e.g. Sapia) only adds one entry in colors().
        val modifiedAmber: Color = if (isDark) Color(0xFFF5A64B) else Color(0xFFD9822B),
        val resetBackground: Color = if (isDark) Color(0x1EFFFFFF) else Color(0x0E000000),
        val resetBorder: Color = if (isDark) Color(0x2EFFFFFF) else Color(0x22000000),
        val variantBarBackground: Color = if (isDark) Color(0x12FFFFFF) else Color(0x08000000),
        val spectrumTrack: Color = chip,
        val spectrumPill: Color = cardBackground,
        val spectrumDefaultDot: Color = if (isDark) Color(0x70FFFFFF) else Color(0x4D000000),
        // ReaderSheetPalette.kt: H4 parallel View & Style scope bar tokens across Light, Sepia, Dark, and Black.
        val scopeNeutralBarBackground: Color = if (isDark) Color(0x12FFFFFF) else Color(0x0A2A2C29),
        val scopeOverriddenFillAlpha: Float = if (isDark) 0.16f else 0.11f,
        val scopeOverriddenBorderAlpha: Float = 0.36f,
        val scopePromotePillBackground: Color = if (isDark) cardBackground.copy(alpha = 0.88f) else cardBackground.copy(alpha = 0.94f),
        // ReaderSheetPalette.kt: shared quote block surface, straight left bar, and italic ink across all 4 themes.
        val quoteBackground: Color = Color(0xFFE9EEE7),
        val quoteAccent: Color = primaryAction,
        val quoteText: Color = Color(0xFF3F443D),
    )

    private const val DEFAULT_SCOPE_ACCENT_RGB = 0x4C73D6

    /**
     * Parses a feed/folder/view accent hex into a Compose [Color] tuned for crisp legibility on
     * [isDark] (DARK/BLACK) vs light (LIGHT/SEPIA) sheets while keeping feed brand hues recognizable.
     */
    fun scopeAccentColor(
        hex: String?,
        isDark: Boolean,
    ): Color {
        val cleaned = hex?.trim()?.removePrefix("#")
        val rgb =
            cleaned
                ?.takeIf { it.length == 6 && !it.equals("null", ignoreCase = true) }
                ?.toIntOrNull(16)
                ?.takeIf { it >= 0 }
                ?: DEFAULT_SCOPE_ACCENT_RGB
        val r = ((rgb shr 16) and 0xFF) / 255f
        val g = ((rgb shr 8) and 0xFF) / 255f
        val b = (rgb and 0xFF) / 255f
        val max = maxOf(r, g, b)
        val min = minOf(r, g, b)
        val delta = max - min
        val l = (max + min) / 2f
        val s =
            if (delta == 0f) {
                0f
            } else {
                delta / (1f - kotlin.math.abs(2f * l - 1f))
            }
        val h =
            when {
                delta == 0f -> 0f
                max == r -> ((g - b) / delta + (if (g < b) 6f else 0f)) / 6f
                max == g -> ((b - r) / delta + 2f) / 6f
                else -> ((r - g) / delta + 4f) / 6f
            }
        val adjustedL =
            if (isDark) {
                l.coerceIn(0.60f, 0.78f)
            } else {
                l.coerceIn(0.28f, 0.50f)
            }
        val c = (1f - kotlin.math.abs(2f * adjustedL - 1f)) * s
        val h6 = h * 6f
        val x = c * (1f - kotlin.math.abs(h6 % 2f - 1f))
        val m = adjustedL - c / 2f
        val (r1, g1, b1) =
            when {
                h6 < 1f -> Triple(c, x, 0f)
                h6 < 2f -> Triple(x, c, 0f)
                h6 < 3f -> Triple(0f, c, x)
                h6 < 4f -> Triple(0f, x, c)
                h6 < 5f -> Triple(x, 0f, c)
                else -> Triple(c, 0f, x)
            }
        return Color(
            red = (r1 + m).coerceIn(0f, 1f),
            green = (g1 + m).coerceIn(0f, 1f),
            blue = (b1 + m).coerceIn(0f, 1f),
            alpha = 1f,
        )
    }

    fun semanticTints(theme: ThemeValue): ShortcutTints =
        when (theme) {
            ThemeValue.DARK, ThemeValue.BLACK -> darkShortcutTints
            else -> lightShortcutTints
        }

    fun colors(theme: ThemeValue): Colors =
        when (theme) {
            ThemeValue.SEPIA ->
                Colors(
                    background = Color(0xFFF1E3CE),
                    cardBackground = Color(0xFFFBF6EE),
                    recessed = Color(0xFFE7D6BE),
                    border = Color(0x1F523E2A),
                    separator = Color(0x1C523E2A),
                    textPrimary = Color(0xFF3F3124),
                    textSecondary = Color(0xFF7B6957),
                    textTertiary = Color(0xFF9E8C79),
                    grabber = Color(0x3D3F3124),
                    closeFill = Color(0x173F3124),
                    inputBackground = Color(0xFFFBF6EE),
                    primaryAction = Color(0xFF54833F),
                    selectionAccent = Color(0xFF3F629A),
                    disabledActionBackground = Color(0x1A3F3124),
                    disabledActionForeground = Color(0x5C3F3124),
                    errorForeground = Color(0xFFA61B1B),
                    errorBackground = Color(0x1AB91C1C),
                    fresh = Color(0xFF407C38),
                    stale = Color(0xFFB45D0E),
                    shadow = Color(0x113F3124),
                    isDark = false,
                    tints = lightShortcutTints,
                    chip = Color(0x173F3124),
                    offSwitchLabelAlpha = 0.76f,
                    rule = Color(0x1C523E2A),
                    modifiedAmber = Color(0xFFC6761E),
                    resetBackground = Color(0x143F3124),
                    resetBorder = Color(0x293F3124),
                    variantBarBackground = Color(0x0F3F3124),
                    spectrumDefaultDot = Color(0x5A3F3124),
                    scopeNeutralBarBackground = Color(0x0F3F3124),
                    scopeOverriddenFillAlpha = 0.11f,
                    scopeOverriddenBorderAlpha = 0.36f,
                    scopePromotePillBackground = Color(0xF0FBF6EE),
                    quoteBackground = Color(0xFFE7D8C3),
                    quoteAccent = Color(0xFF54833F),
                    quoteText = Color(0xFF4B3B2C),
                )

            ThemeValue.DARK ->
                Colors(
                    background = Color(0xFF2C2D30),
                    cardBackground = Color(0xFF3B3C40),
                    recessed = Color(0xFF242528),
                    border = Color(0x1AFFFFFF),
                    separator = Color(0x14FFFFFF),
                    textPrimary = Color(0xFFECEEF0),
                    textSecondary = Color(0xFFA5A8B0),
                    textTertiary = Color(0xFF7F838C),
                    grabber = Color(0x42FFFFFF),
                    closeFill = Color(0x1CFFFFFF),
                    inputBackground = Color(0xFF3B3C40),
                    primaryAction = Color(0xFF6AA84F),
                    selectionAccent = Color(0xFF4F86D4),
                    disabledActionBackground = Color(0x1AFFFFFF),
                    disabledActionForeground = Color(0x5CFFFFFF),
                    errorForeground = Color(0xFFFCA5A5),
                    errorBackground = Color(0x26F87171),
                    fresh = Color(0xFF6FD374),
                    stale = Color(0xFFF5A64B),
                    shadow = Color(0x47000000),
                    isDark = true,
                    tints = darkShortcutTints,
                    chip = Color(0x14FFFFFF),
                    action = Color(0xFF6E9FE6),
                    rule = Color(0x14FFFFFF),
                    modifiedAmber = Color(0xFFF5A64B),
                    resetBackground = Color(0x1CFFFFFF),
                    resetBorder = Color(0x2EFFFFFF),
                    variantBarBackground = Color(0x12FFFFFF),
                    spectrumDefaultDot = Color(0x75FFFFFF),
                    scopeNeutralBarBackground = Color(0x12FFFFFF),
                    scopeOverriddenFillAlpha = 0.16f,
                    scopeOverriddenBorderAlpha = 0.36f,
                    scopePromotePillBackground = Color(0xE03B3C40),
                    quoteBackground = Color(0xFF36383C),
                    quoteAccent = Color(0xFF6AA84F),
                    quoteText = Color(0xFFD6D9DF),
                )

            ThemeValue.BLACK ->
                Colors(
                    background = Color(0xFF141416),
                    cardBackground = Color(0xFF222226),
                    recessed = Color(0xFF0D0D0F),
                    border = Color(0x1CFFFFFF),
                    separator = Color(0x1AFFFFFF),
                    textPrimary = Color(0xFFF2F2F5),
                    textSecondary = Color(0xFF9B9DA6),
                    textTertiary = Color(0xFF6E7078),
                    grabber = Color(0x47FFFFFF),
                    closeFill = Color(0x1FFFFFFF),
                    inputBackground = Color(0xFF222226),
                    primaryAction = Color(0xFF6AA84F),
                    selectionAccent = Color(0xFF4F86D4),
                    disabledActionBackground = Color(0x1AFFFFFF),
                    disabledActionForeground = Color(0x57FFFFFF),
                    errorForeground = Color(0xFFFCA5A5),
                    errorBackground = Color(0x29F87171),
                    fresh = Color(0xFF6FD374),
                    stale = Color(0xFFF5A64B),
                    shadow = Color(0x73000000),
                    isDark = true,
                    tints = darkShortcutTints,
                    chip = Color(0x1FFFFFFF),
                    action = Color(0xFF6E9FE6),
                    rule = Color(0x1AFFFFFF),
                    modifiedAmber = Color(0xFFF6AE58),
                    resetBackground = Color(0x22FFFFFF),
                    resetBorder = Color(0x33FFFFFF),
                    variantBarBackground = Color(0x14FFFFFF),
                    spectrumDefaultDot = Color(0x80FFFFFF),
                    scopeNeutralBarBackground = Color(0x14FFFFFF),
                    scopeOverriddenFillAlpha = 0.16f,
                    scopeOverriddenBorderAlpha = 0.36f,
                    scopePromotePillBackground = Color(0xE6222226),
                    quoteBackground = Color(0xFF1E2024),
                    quoteAccent = Color(0xFF6AA84F),
                    quoteText = Color(0xFFD8DAE0),
                )

            else ->
                Colors(
                    background = Color(0xFFF3F4F0),
                    cardBackground = Color(0xFFFFFFFF),
                    recessed = Color(0xFFECEEE9),
                    border = Color(0x1720221C),
                    separator = Color(0x1420221C),
                    textPrimary = Color(0xFF2A2C29),
                    textSecondary = Color(0xFF6F726A),
                    textTertiary = Color(0xFF969991),
                    grabber = Color(0x382A2C29),
                    closeFill = Color(0x142A2C29),
                    inputBackground = Color(0xFFFFFFFF),
                    primaryAction = Color(0xFF588B43),
                    selectionAccent = Color(0xFF3B6FB8),
                    disabledActionBackground = Color(0x172A2C29),
                    disabledActionForeground = Color(0x5C2A2C29),
                    errorForeground = Color(0xFFB91C1C),
                    errorBackground = Color(0x17CC2626),
                    fresh = Color(0xFF3B8C40),
                    stale = Color(0xFFC96F16),
                    shadow = Color(0x0E141812),
                    isDark = false,
                    tints = lightShortcutTints,
                    chip = Color(0x122A2C29),
                    rule = Color(0x1420221C),
                    modifiedAmber = Color(0xFFD9822B),
                    resetBackground = Color(0x0F2A2C29),
                    resetBorder = Color(0x242A2C29),
                    variantBarBackground = Color(0x0A2A2C29),
                    spectrumDefaultDot = Color(0x522A2C29),
                    scopeNeutralBarBackground = Color(0x0A2A2C29),
                    scopeOverriddenFillAlpha = 0.11f,
                    scopeOverriddenBorderAlpha = 0.36f,
                    scopePromotePillBackground = Color(0xF0FFFFFF),
                    quoteBackground = Color(0xFFE9EEE7),
                    quoteAccent = Color(0xFF588B43),
                    quoteText = Color(0xFF3F443D),
                )
        }

    @JvmStatic
    fun backgroundArgb(theme: ThemeValue): Int = colors(theme).background.toArgb()

    @JvmStatic
    fun cardBackgroundArgb(theme: ThemeValue): Int = colors(theme).cardBackground.toArgb()

    @JvmStatic
    fun recessedArgb(theme: ThemeValue): Int = colors(theme).recessed.toArgb()

    @JvmStatic
    fun borderArgb(theme: ThemeValue): Int = colors(theme).border.toArgb()

    @JvmStatic
    fun separatorArgb(theme: ThemeValue): Int = colors(theme).separator.toArgb()

    @JvmStatic
    fun textPrimaryArgb(theme: ThemeValue): Int = colors(theme).textPrimary.toArgb()

    @JvmStatic
    fun textSecondaryArgb(theme: ThemeValue): Int = colors(theme).textSecondary.toArgb()

    @JvmStatic
    fun textTertiaryArgb(theme: ThemeValue): Int = colors(theme).textTertiary.toArgb()

    @JvmStatic
    fun grabberArgb(theme: ThemeValue): Int = colors(theme).grabber.toArgb()

    @JvmStatic
    fun closeFillArgb(theme: ThemeValue): Int = colors(theme).closeFill.toArgb()

    @JvmStatic
    fun inputBackgroundArgb(theme: ThemeValue): Int = colors(theme).inputBackground.toArgb()

    @JvmStatic
    fun primaryActionArgb(theme: ThemeValue): Int = colors(theme).primaryAction.toArgb()

    @JvmStatic
    fun selectionAccentArgb(theme: ThemeValue): Int = colors(theme).selectionAccent.toArgb()

    @JvmStatic
    fun accentArgb(theme: ThemeValue): Int = colors(theme).accent.toArgb()

    @JvmStatic
    fun chipArgb(theme: ThemeValue): Int = colors(theme).chip.toArgb()

    @JvmStatic
    fun quoteBackgroundArgb(theme: ThemeValue): Int = colors(theme).quoteBackground.toArgb()

    @JvmStatic
    fun quoteAccentArgb(theme: ThemeValue): Int = colors(theme).quoteAccent.toArgb()

    @JvmStatic
    fun quoteTextArgb(theme: ThemeValue): Int = colors(theme).quoteText.toArgb()
}
