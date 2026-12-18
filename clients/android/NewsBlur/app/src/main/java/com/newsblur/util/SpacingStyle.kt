package com.newsblur.util

import android.content.Context

/**
 * SpacingStyle.kt: 5-step balanced density spectrum (Tight, Compact, Comfortable, Roomy, Airy)
 * shared across Feeds, Story titles, Magazine, Grid, and Story detail (ReaderAppearance.kt).
 */
enum class SpacingStyle {
    TIGHT,
    COMPACT,
    COMFORTABLE, // default
    ROOMY,
    AIRY,
    ;

    val prefValue: String get() = name.lowercase()

    val isCompactOrTighter: Boolean get() = this == TIGHT || this == COMPACT

    /** Balanced 5-step multiplier centered at 1.0f for Comfortable, matching Web & iOS. */
    fun densityScale(): Float =
        when (this) {
            TIGHT -> 0.52f
            COMPACT -> 0.74f
            COMFORTABLE -> 1.0f
            ROOMY -> 1.28f
            AIRY -> 1.58f
        }

    fun getGroupTitleVerticalPadding(context: Context): Int =
        when (this) {
            TIGHT -> UIUtils.dp2px(context, 6)
            COMPACT -> UIUtils.dp2px(context, 7)
            COMFORTABLE -> UIUtils.dp2px(context, 9)
            ROOMY -> UIUtils.dp2px(context, 11)
            AIRY -> UIUtils.dp2px(context, 14)
        }

    fun getChildTitleVerticalPadding(context: Context): Int =
        when (this) {
            TIGHT -> UIUtils.dp2px(context, 1)
            COMPACT -> UIUtils.dp2px(context, 3)
            COMFORTABLE -> UIUtils.dp2px(context, 7)
            ROOMY -> UIUtils.dp2px(context, 10)
            AIRY -> UIUtils.dp2px(context, 14)
        }

    fun getStoryTitleVerticalPadding(context: Context): Int =
        when (this) {
            TIGHT -> UIUtils.dp2px(context, 1)
            COMPACT -> UIUtils.dp2px(context, 3)
            COMFORTABLE -> UIUtils.dp2px(context, 9)
            ROOMY -> UIUtils.dp2px(context, 13)
            AIRY -> UIUtils.dp2px(context, 18)
        }

    fun getStoryContentVerticalPadding(context: Context): Int =
        when (this) {
            TIGHT -> UIUtils.dp2px(context, 1)
            COMPACT -> UIUtils.dp2px(context, 2)
            COMFORTABLE -> UIUtils.dp2px(context, 8)
            ROOMY -> UIUtils.dp2px(context, 11)
            AIRY -> UIUtils.dp2px(context, 15)
        }

    fun getStoryContainerMargin(context: Context): Int =
        when (this) {
            TIGHT -> UIUtils.dp2px(context, 1)
            COMPACT -> UIUtils.dp2px(context, 4)
            COMFORTABLE -> UIUtils.dp2px(context, 11)
            ROOMY -> UIUtils.dp2px(context, 16)
            AIRY -> UIUtils.dp2px(context, 23)
        }

    fun getStoryContentRightPadding(
        context: Context,
        thumbnailStyle: ThumbnailStyle,
    ): Int =
        if (thumbnailStyle.isRight()) {
            UIUtils.dp2px(context, 4)
        } else {
            UIUtils.dp2px(context, 16)
        }

    companion object {
        @JvmStatic
        fun fromStored(value: String?): SpacingStyle =
            when (value?.lowercase()) {
                "tight" -> TIGHT
                "compact" -> COMPACT
                "roomy" -> ROOMY
                "airy" -> AIRY
                else -> COMFORTABLE
            }

        @JvmStatic
        fun densityScaleFor(value: String?): Float = fromStored(value).densityScale()
    }
}
