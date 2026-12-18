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
    SWISS(isAdaptiveSpread = true),
    MASTHEAD,
    TINTED(isAdaptiveSpread = true),
    PULLCARD(ground = StoryCardGround.GRID_CANVAS),
    COVER(isAdaptiveSpread = true),
    MOSAIC(ground = StoryCardGround.GRID_CANVAS, isAdaptiveSpread = true),
    OVERLAP(ground = StoryCardGround.GRID_CANVAS),
    LOOKBOOK(ground = StoryCardGround.GRID_CANVAS),
    ;

    val value: String = name.lowercase()

    val hasSerifTitle: Boolean
        get() = this == BROADSHEET || this == REVIEW || this == SUNDAY || this == OVERLAP || this == QUIET

    /** StoryMagazineCardBinder.kt stacks the image above the text on narrow screens in these layouts. */
    val stacksCompactImage: Boolean
        get() = this == ALTERNATING || this == SUNDAY || this == DIGEST || this == MASTHEAD || this == LOOKBOOK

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
        @JvmOverloads
        fun spanSize(
            layout: StoryMagazineLayout,
            storyIndex: Int,
            isWide: Boolean,
            variant: String = "default",
        ): Int {
            val safeIndex = storyIndex.coerceAtLeast(0)
            return when {
                layout == BROADSHEET && variant == "sunday" ->
                    if (isWide && safeIndex % 3 != 0) 3 else SPAN_COUNT
                layout == BROADSHEET ->
                    if (!isWide) {
                        SPAN_COUNT
                    } else {
                        when (safeIndex % 6) {
                            0 -> 6
                            1, 2 -> 3
                            else -> 2
                        }
                    }
                layout == SUNDAY -> if (isWide && safeIndex % 3 != 0) 3 else SPAN_COUNT
                layout == SWISS -> if (isWide && safeIndex % 3 != 0) 3 else SPAN_COUNT
                layout == TINTED && variant == "even-2" -> if (isWide) 3 else SPAN_COUNT
                layout == TINTED -> if (isWide && safeIndex % 5 != 0) 3 else SPAN_COUNT
                layout == COVER && variant == "even-cinema" -> SPAN_COUNT
                layout == COVER -> if (isWide && safeIndex % 5 != 0) 3 else SPAN_COUNT
                layout == MOSAIC && variant == "stack-hero" ->
                    if (isWide && safeIndex % 3 != 0) 3 else SPAN_COUNT
                layout == MOSAIC ->
                    when (safeIndex % 6) {
                        0 -> SPAN_COUNT
                        1, 2 -> 3
                        else -> if (isWide) 2 else SPAN_COUNT
                    }
                else -> SPAN_COUNT
            }
        }

        /** Visual slot role for [storyIndex] inside [layout] at the current viewport width. */
        @JvmStatic
        @JvmOverloads
        fun slotRole(
            layout: StoryMagazineLayout,
            storyIndex: Int,
            isWide: Boolean,
            variant: String = "default",
        ): StoryMagazineSlotRole {
            val safeIndex = storyIndex.coerceAtLeast(0)
            return when {
                layout == LEAD -> if (safeIndex == 0 || variant == "full-hero") StoryMagazineSlotRole.LEAD_HERO else StoryMagazineSlotRole.LEAD_STREAM
                layout == BROADSHEET && variant == "sunday" ->
                    if (safeIndex % 3 == 0) StoryMagazineSlotRole.SUNDAY_SINGLE else StoryMagazineSlotRole.SUNDAY_PAIR
                layout == BROADSHEET ->
                    when (safeIndex % 6) {
                        0 -> StoryMagazineSlotRole.BROADSHEET_LEAD
                        1, 2 -> StoryMagazineSlotRole.BROADSHEET_PAIR
                        else -> StoryMagazineSlotRole.BROADSHEET_LOWER
                    }
                layout == SUNDAY -> if (safeIndex % 3 == 0) StoryMagazineSlotRole.SUNDAY_SINGLE else StoryMagazineSlotRole.SUNDAY_PAIR
                layout == SWISS -> if (safeIndex % 3 == 0) StoryMagazineSlotRole.LEAD_HERO else StoryMagazineSlotRole.TINTED_PAIR
                layout == TINTED && variant == "even-2" -> StoryMagazineSlotRole.TINTED_PAIR
                layout == TINTED -> if (safeIndex % 5 == 0) StoryMagazineSlotRole.TINTED_HERO else StoryMagazineSlotRole.TINTED_PAIR
                layout == COVER && variant == "even-cinema" -> StoryMagazineSlotRole.COVER_HERO
                layout == COVER -> if (safeIndex % 5 == 0) StoryMagazineSlotRole.COVER_HERO else StoryMagazineSlotRole.COVER_PAIR
                layout == MOSAIC && variant == "stack-hero" ->
                    if (safeIndex % 3 == 0) StoryMagazineSlotRole.MOSAIC_HERO else StoryMagazineSlotRole.MOSAIC_PAIR
                layout == MOSAIC ->
                    when (safeIndex % 6) {
                        0 -> StoryMagazineSlotRole.MOSAIC_HERO
                        1, 2 -> StoryMagazineSlotRole.MOSAIC_PAIR
                        else -> if (isWide) StoryMagazineSlotRole.MOSAIC_TRIPLE else StoryMagazineSlotRole.MOSAIC_PHONE_ROW
                    }
                else -> StoryMagazineSlotRole.SINGLE
            }
        }

        /** Horizontal and vertical item gap in dp and base horizontal padding in dp for [layout] across 5 densities. */
        @JvmStatic
        @JvmOverloads
        fun gutterDp(
            layout: StoryMagazineLayout,
            smSpacing: String?,
            isWide: Boolean,
            variant: String = "default",
        ): Triple<Int, Int, Int> {
            val scale = SpacingStyle.densityScaleFor(smSpacing)
            fun scaled(base: Int): Int = (base * scale).toInt().coerceAtLeast(if (base == 0) 0 else 4)
            return when {
                layout == BROADSHEET && variant == "sunday" ->
                    Triple(if (isWide) scaled(22) else 0, scaled(if (isWide) 20 else 14), if (isWide) 18 else 12)
                layout == BROADSHEET ->
                    Triple(0, 0, if (isWide) 18 else 12)
                layout == SWISS ->
                    Triple(scaled(if (isWide) 12 else 0), scaled(if (isWide) 12 else 10), if (isWide) 18 else 10)
                layout == DIGEST || layout == TINTED || layout == COVER || layout == MOSAIC || layout == PULLCARD || layout == LOOKBOOK -> {
                    val gap = scaled(if (isWide) 14 else 10)
                    Triple(gap, gap, if (isWide) 18 else 10)
                }
                layout == OVERLAP ->
                    Triple(0, scaled(if (isWide) 24 else 16), if (isWide) 18 else 10)
                layout == SUNDAY ->
                    Triple(if (isWide) scaled(22) else 0, scaled(if (isWide) 20 else 14), if (isWide) 18 else 12)
                else -> {
                    val vGap = if (layout == MASTHEAD) scaled(16) else 0
                    Triple(0, vGap, if (isWide) 18 else 12)
                }
            }
        }
    }
}
