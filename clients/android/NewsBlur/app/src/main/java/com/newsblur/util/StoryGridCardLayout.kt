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
    COVER,
    GLASS,
    GALLERY,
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
         * Auto: 2 columns on phone portrait (<540dp), 3 on landscape / small tablet (540..839dp),
         * 4 on large tablet (>=840dp). Explicit 1..4 is honored, clamped to 2 on narrow phones (<540dp).
         */
        @JvmStatic
        fun resolveColumns(
            sgCols: String?,
            widthDp: Int,
        ): Int {
            val safeWidth = if (widthDp > 0) widthDp else 390
            val explicit = sgCols?.toIntOrNull()
            if (explicit != null && explicit in 1..4) {
                return if (safeWidth < WIDE_SCREEN_MIN_DP) explicit.coerceAtMost(2) else explicit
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
        fun imageAspectRatio(
            sgAspect: String?,
            card: StoryGridCardLayout,
        ): Float =
            when (sgAspect) {
                "none" -> 0f
                "16x9" -> if (card == COMPACT) 16f / 8.5f else 16f / 9f
                "4x3" -> if (card == GALLERY) 4f / 3.2f else if (card == FOLIO) 4f / 2.7f else 4f / 3f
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

        /** Horizontal and vertical gutter in dp between cards, plus outer edge padding in dp. */
        @JvmStatic
        fun gutterDp(
            card: StoryGridCardLayout,
            sgSpacing: String?,
            isPhone: Boolean,
        ): Triple<Int, Int, Int> {
            // Triple(horizontalGapDp, verticalGapDp, outerPadDp)
            if (card == FOLIO) return Triple(0, 0, if (isPhone) 0 else 12)
            val isCompact = sgSpacing == "compact"
            if (isPhone) {
                return when {
                    card == COMPACT || isCompact -> Triple(8, 8, 8)
                    card == BORDERLESS || card == GAZETTE -> Triple(12, 14, 10)
                    else -> Triple(10, 10, 10)
                }
            }
            return when {
                card == COMPACT || isCompact -> Triple(11, 11, 14)
                card == BORDERLESS -> Triple(18, 22, 18)
                card == GAZETTE -> Triple(22, 22, 18)
                card == TERMINAL -> Triple(12, 12, 16)
                else -> Triple(16, 16, 18)
            }
        }
    }
}
