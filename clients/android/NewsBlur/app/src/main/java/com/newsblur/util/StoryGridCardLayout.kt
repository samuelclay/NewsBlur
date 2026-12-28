package com.newsblur.util

/** Which theme ground surface a Grid or Magazine preset sits on (design/StoryCardPalette.kt). */
enum class StoryCardGround {
    CANVAS,
    GRID_CANVAS,
    SURFACE,
}

/**
 * StoryGridCardLayout.kt defines the 16 Grid card presets (`sg_card`) shared across web, iOS, and Android,
 * along with viewport-responsive column calculation (`sg_cols`), aspect ratios (`sg_aspect`), and sizing
 * helpers used by fragment/ItemSetFragment.java and database/StoryGridCardBinder.kt.
 */
enum class StoryGridCardLayout(
    val ground: StoryCardGround = StoryCardGround.GRID_CANVAS,
) {
    STANDARD,
    SIDECAR,
    TOP_RAIL,
    COMPACT,
    FRAMED,
    BORDERLESS(ground = StoryCardGround.CANVAS),
    BENTO,
    GAZETTE(ground = StoryCardGround.CANVAS),
    FOLIO(ground = StoryCardGround.SURFACE),
    LEDGER,
    TERMINAL(ground = StoryCardGround.CANVAS),
    TINTED(ground = StoryCardGround.CANVAS),
    SPINE,
    POSTER,
    COLORHEAD,
    COVER,
    GLASS,
    GALLERY,
    POLAROID,
    ;

    val value: String = name.lowercase()

    companion object {
        const val WIDE_SCREEN_MIN_DP = 540
        const val EXTRA_WIDE_SCREEN_MIN_DP = 840

        @JvmStatic
        fun of(value: String?): StoryGridCardLayout =
            entries.firstOrNull { it.value == value } ?: STANDARD

        /**
         * Resolves the number of grid columns for `sg_cols` and container width in dp.
         * Sidecar defaults to 1 column on phones and caps at 2 columns in its `2-col` variant.
         */
        @JvmStatic
        @JvmOverloads
        fun resolveColumns(
            sgCols: String?,
            widthDp: Int,
            card: StoryGridCardLayout = STANDARD,
            variant: String = "default",
        ): Int {
            val safeWidth = if (widthDp > 0) widthDp else 390
            val explicit = sgCols?.toIntOrNull()
            if (explicit != null && explicit in 1..4) {
                return if (safeWidth < WIDE_SCREEN_MIN_DP) explicit.coerceAtMost(2) else explicit
            }
            if (card == SIDECAR) {
                return if (safeWidth < WIDE_SCREEN_MIN_DP) {
                    1
                } else if (variant == "2-col") {
                    2
                } else {
                    if (safeWidth >= EXTRA_WIDE_SCREEN_MIN_DP) 3 else 2
                }
            }
            return when {
                safeWidth >= EXTRA_WIDE_SCREEN_MIN_DP -> 4
                safeWidth >= WIDE_SCREEN_MIN_DP -> 3
                else -> 2
            }
        }

        /** True when the Style sheet should expose 3- and 4-column choices beside Auto, 1, 2. */
        @JvmStatic
        fun showsWideColumnChoices(screenWidthDp: Int): Boolean = screenWidthDp >= WIDE_SCREEN_MIN_DP

        /** Width-over-height ratio for the card's thumbnail slot, or 0f when `sg_aspect == "none"`. */
        @JvmStatic
        fun imageAspectRatio(sgAspect: String?): Float =
            when (sgAspect) {
                "none" -> 0f
                "16x9" -> 16f / 9f
                "4x3" -> 4f / 3f
                "square" -> 1f
                else -> 16f / 10f
            }

        /** Outer card minimum height in dp for `sg_height`, or 0 when `auto`. */
        @JvmStatic
        fun cardMinHeightDp(
            sgHeight: String?,
            isPhone: Boolean,
        ): Int =
            when (sgHeight) {
                "short" -> if (isPhone) 196 else 228
                "medium" -> if (isPhone) 248 else 292
                "tall" -> if (isPhone) 304 else 360
                else -> 0
            }

        /** Horizontal and vertical gutter in dp between cards, plus outer edge padding in dp across 5 densities. */
        @JvmStatic
        fun gutterDp(
            card: StoryGridCardLayout,
            sgSpacing: String?,
            isPhone: Boolean,
        ): Triple<Int, Int, Int> {
            if (card == FOLIO) return Triple(0, 0, if (isPhone) 0 else 12)
            val scale = SpacingStyle.densityScaleFor(sgSpacing)
            fun s(base: Int): Int = (base * scale).toInt().coerceAtLeast(4)
            if (isPhone) {
                return when (card) {
                    BORDERLESS, GAZETTE -> Triple(s(12), s(14), s(10))
                    POLAROID -> Triple(s(12), s(14), s(10))
                    else -> Triple(s(10), s(10), s(10))
                }
            }
            return when (card) {
                BORDERLESS -> Triple(s(18), s(22), s(18))
                GAZETTE -> Triple(s(22), s(22), s(18))
                TERMINAL -> Triple(s(12), s(12), s(16))
                POLAROID -> Triple(s(18), s(20), s(18))
                else -> Triple(s(16), s(16), s(18))
            }
        }
    }
}
