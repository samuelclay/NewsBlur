package com.newsblur.util

/** Visual role of a single story item inside an adaptive Magazine layout (StoryMagazineCardBinder.kt). */
enum class StoryMagazineSlotRole {
    SINGLE,
    LEAD_HERO,
    LEAD_STREAM,
    BROADSHEET_LEAD,
    BROADSHEET_PAIR,
    BROADSHEET_LOWER,
    SUNDAY_SINGLE,
    SUNDAY_PAIR,
    TINTED_HERO,
    TINTED_PAIR,
    COVER_HERO,
    COVER_PAIR,
    MOSAIC_HERO,
    MOSAIC_PAIR,
    MOSAIC_TRIPLE,
    MOSAIC_PHONE_ROW,
}

/**
 * StoryMagazineLayout.kt defines the 16 Magazine layouts (`sm_layout`) shared across web, iOS, and Android,
 * centered column max widths (`sm_width`), and deterministic 6-span adaptive spread assignments for
 * `StoryGridLayoutManager` so 1-item-per-position indexing stays intact for mark-read-on-scroll and DiffUtil.
 */
enum class StoryMagazineLayout(
    val ground: StoryCardGround = StoryCardGround.CANVAS,
    val isAdaptiveSpread: Boolean = false,
) {
    STANDARD,
    LEAD(isAdaptiveSpread = true),
    ALTERNATING,
    SHOWCASE,
    QUIET,
    DIGEST(ground = StoryCardGround.GRID_CANVAS),
    BROADSHEET(isAdaptiveSpread = true),
    REVIEW,
    SUNDAY(isAdaptiveSpread = true),
    INDEX,
    MASTHEAD,
    TINTED(isAdaptiveSpread = true),
    PULLCARD(ground = StoryCardGround.GRID_CANVAS),
    COVER(isAdaptiveSpread = true),
    MOSAIC(ground = StoryCardGround.GRID_CANVAS, isAdaptiveSpread = true),
    OVERLAP(ground = StoryCardGround.GRID_CANVAS),
    ;

    val value: String = name.lowercase()

    val hasSerifTitle: Boolean
        get() = this == BROADSHEET || this == REVIEW || this == SUNDAY || this == OVERLAP

    /** StoryMagazineCardBinder.kt stacks the image above the text on narrow screens in these layouts. */
    val stacksCompactImage: Boolean
        get() = this == ALTERNATING || this == SUNDAY || this == DIGEST || this == MASTHEAD

    companion object {
        const val SPAN_COUNT = 6
        const val WIDE_SPREAD_MIN_DP = 600

        @JvmStatic
        fun of(value: String?): StoryMagazineLayout =
            entries.firstOrNull { it.value == value } ?: STANDARD

        /** Maximum centered reading column width in dp (`sm_width`). */
        @JvmStatic
        fun maxColumnWidthDp(smWidth: String?): Int =
            when (smWidth) {
                "narrow" -> 660
                "wide" -> 960
                else -> 800
            }

        /** Span size (out of [SPAN_COUNT] = 6) for the 0-based non-cluster [storyIndex]. */
        @JvmStatic
        fun spanSize(
            layout: StoryMagazineLayout,
            storyIndex: Int,
            isWide: Boolean,
        ): Int {
            val safeIndex = storyIndex.coerceAtLeast(0)
            return when (layout) {
                BROADSHEET ->
                    if (!isWide) {
                        SPAN_COUNT
                    } else {
                        when (safeIndex % 6) {
                            0 -> 6
                            1, 2 -> 3
                            else -> 2
                        }
                    }
                SUNDAY -> if (isWide && safeIndex % 3 != 0) 3 else SPAN_COUNT
                TINTED -> if (isWide && safeIndex % 5 != 0) 3 else SPAN_COUNT
                COVER -> if (isWide && safeIndex % 5 != 0) 3 else SPAN_COUNT
                MOSAIC ->
                    when (safeIndex % 6) {
                        0 -> SPAN_COUNT
                        1, 2 -> 3 // Phone also pairs slots 1 & 2 side by side as a visual pair.
                        else -> if (isWide) 2 else SPAN_COUNT
                    }
                else -> SPAN_COUNT
            }
        }

        /** Visual slot role for [storyIndex] inside [layout] at the current viewport width. */
        @JvmStatic
        fun slotRole(
            layout: StoryMagazineLayout,
            storyIndex: Int,
            isWide: Boolean,
        ): StoryMagazineSlotRole {
            val safeIndex = storyIndex.coerceAtLeast(0)
            return when (layout) {
                LEAD -> if (safeIndex == 0) StoryMagazineSlotRole.LEAD_HERO else StoryMagazineSlotRole.LEAD_STREAM
                BROADSHEET ->
                    when (safeIndex % 6) {
                        0 -> StoryMagazineSlotRole.BROADSHEET_LEAD
                        1, 2 -> StoryMagazineSlotRole.BROADSHEET_PAIR
                        else -> StoryMagazineSlotRole.BROADSHEET_LOWER
                    }
                SUNDAY -> if (safeIndex % 3 == 0) StoryMagazineSlotRole.SUNDAY_SINGLE else StoryMagazineSlotRole.SUNDAY_PAIR
                TINTED -> if (safeIndex % 5 == 0) StoryMagazineSlotRole.TINTED_HERO else StoryMagazineSlotRole.TINTED_PAIR
                COVER -> if (safeIndex % 5 == 0) StoryMagazineSlotRole.COVER_HERO else StoryMagazineSlotRole.COVER_PAIR
                MOSAIC ->
                    when (safeIndex % 6) {
                        0 -> StoryMagazineSlotRole.MOSAIC_HERO
                        1, 2 -> StoryMagazineSlotRole.MOSAIC_PAIR
                        else -> if (isWide) StoryMagazineSlotRole.MOSAIC_TRIPLE else StoryMagazineSlotRole.MOSAIC_PHONE_ROW
                    }
                else -> StoryMagazineSlotRole.SINGLE
            }
        }

        /** Horizontal and vertical item gap in dp and base horizontal padding in dp for [layout]. */
        @JvmStatic
        fun gutterDp(
            layout: StoryMagazineLayout,
            smSpacing: String?,
            isWide: Boolean,
        ): Triple<Int, Int, Int> {
            val isCompact = smSpacing == "compact"
            return when (layout) {
                BROADSHEET ->
                    Triple(0, 0, if (isWide) 18 else 12)
                DIGEST, TINTED, COVER, MOSAIC, PULLCARD -> {
                    val gap = if (isCompact) (if (isWide) 10 else 8) else (if (isWide) 14 else 10)
                    Triple(gap, gap, if (isWide) 18 else 10)
                }
                OVERLAP -> {
                    val vGap = if (isCompact) 12 else if (isWide) 24 else 16
                    Triple(0, vGap, if (isWide) 18 else 10)
                }
                SUNDAY -> {
                    val hGap = if (isWide) 22 else 0
                    val vGap = if (isCompact) 12 else if (isWide) 20 else 14
                    Triple(hGap, vGap, if (isWide) 18 else 12)
                }
                else -> {
                    val vGap = if (isCompact) 0 else if (layout == MASTHEAD) 18 else 0
                    Triple(0, vGap, if (isWide) 18 else 12)
                }
            }
        }
    }
}
