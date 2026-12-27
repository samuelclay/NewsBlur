package com.newsblur.fragment

import androidx.annotation.DrawableRes
import com.newsblur.R
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea

/**
 * ReaderStyleIcons.kt names the glyph of every row and choice on the Style screen (ReaderStyleSheet.kt). They
 * are the web style menu's own glyphs (the `icon:` names in media/js/newsblur/views/appearance_popover.js),
 * redrawn as the ic_reader_style_* vector drawables, so a setting carries the same picture on both.
 */
object ReaderStyleIcons {
    @DrawableRes val preset: Int = R.drawable.ic_reader_style_preset

    /** The eye beside a row of on and off pills, the web's "Show" row. */
    @DrawableRes val show: Int = R.drawable.ic_reader_style_show

    @DrawableRes
    fun area(area: ReaderAppearanceArea): Int =
        when (area) {
            ReaderAppearanceArea.FEEDS -> R.drawable.ic_reader_style_list
            ReaderAppearanceArea.TITLES -> R.drawable.ic_reader_style_list_stacked
            ReaderAppearanceArea.MAGAZINE -> R.drawable.ic_magazine
            ReaderAppearanceArea.GRID -> R.drawable.ic_discover_view_grid
            ReaderAppearanceArea.DETAIL -> R.drawable.ic_reader_style_lede
        }

    /** The glyph beside a setting's name, or 0 when it has none. */
    @DrawableRes
    fun setting(key: String): Int =
        SETTINGS[key] ?: when {
            // Every piece of text has a size, a color and a weight (ReaderAppearance.kt textControls).
            key.endsWith("size") -> R.drawable.ic_reader_style_size
            key.endsWith("color") -> R.drawable.ic_reader_style_color
            key.endsWith("weight") -> R.drawable.ic_reader_style_weight
            else -> 0
        }

    /** The glyph inside one choice's pill, or 0 when the choice is only a word. */
    @DrawableRes
    fun option(
        key: String,
        value: String,
    ): Int = OPTIONS[key]?.get(value) ?: 0

    /** The glyph inside an on and off pill, or 0 when it has none. */
    @DrawableRes
    fun toggle(key: String): Int = TOGGLES[key] ?: 0

    /** A choice the web draws as its glyph alone: the four image placements, which read as pictures. */
    fun isGlyphOnly(
        key: String,
        value: String,
    ): Boolean = key == ReaderAppearance.PREVIEW_IMAGE && value != "none"

    private val SETTINGS =
        mapOf(
            "fl_list" to R.drawable.ic_reader_style_list,
            "fl_show" to R.drawable.ic_reader_style_show,
            "fl_lines" to R.drawable.ic_reader_style_title,
            "fl_folders" to R.drawable.ic_reader_style_folder,
            "fl_counts" to R.drawable.ic_reader_style_counts,
            ReaderAppearance.FEED_SPACING to R.drawable.ic_reader_style_density_comfortable,
            "st_row" to R.drawable.ic_reader_style_list_stacked,
            "st_show" to R.drawable.ic_reader_style_show,
            "st_image_tier" to R.drawable.ic_reader_style_image,
            "st_image_side" to R.drawable.ic_reader_style_image,
            // The story titles' weight keeps the name it had before every text had one.
            "st_title" to R.drawable.ic_reader_style_weight,
            "st_place" to R.drawable.ic_reader_style_place_below,
            "st_order" to R.drawable.ic_reader_style_byline,
            "st_meta" to R.drawable.ic_reader_style_byline,
            ReaderAppearance.PREVIEW_TEXT to R.drawable.ic_reader_style_preview,
            ReaderAppearance.PREVIEW_IMAGE to R.drawable.ic_reader_style_image,
            "st_image" to R.drawable.ic_reader_style_image,
            "st_bar" to R.drawable.ic_reader_style_bar,
            "st_read" to R.drawable.ic_reader_style_read,
            ReaderAppearance.TITLE_SPACING to R.drawable.ic_reader_style_density_comfortable,
            "sg_card" to R.drawable.ic_discover_view_grid,
            "sg_show" to R.drawable.ic_reader_style_show,
            "sg_cols" to R.drawable.ic_discover_view_grid,
            "sg_height" to R.drawable.ic_reader_style_image_tall,
            "sg_aspect" to R.drawable.ic_reader_style_image,
            "sg_preview" to R.drawable.ic_reader_style_preview,
            "sg_bar" to R.drawable.ic_reader_style_bar,
            "sg_title" to R.drawable.ic_reader_style_weight,
            "sg_read" to R.drawable.ic_reader_style_read,
            "sg_spacing" to R.drawable.ic_reader_style_density_comfortable,
            "sm_layout" to R.drawable.ic_magazine,
            "sm_show" to R.drawable.ic_reader_style_show,
            "sm_image_toggle" to R.drawable.ic_reader_style_image,
            "sm_width" to R.drawable.ic_reader_style_image_wide,
            "sm_image" to R.drawable.ic_reader_style_image,
            "sm_preview" to R.drawable.ic_reader_style_preview,
            "sm_bar" to R.drawable.ic_reader_style_bar,
            "sm_title" to R.drawable.ic_reader_style_weight,
            "sm_read" to R.drawable.ic_reader_style_read,
            "sm_spacing" to R.drawable.ic_reader_style_density_comfortable,
            "sd_header" to R.drawable.ic_reader_style_title,
            "sd_show" to R.drawable.ic_reader_style_show,
            "sd_story_show" to R.drawable.ic_reader_style_show,
            "sd_bar" to R.drawable.ic_reader_style_sticky,
            "sd_bar_color" to R.drawable.ic_reader_style_color,
            "sd_bar_size" to R.drawable.ic_reader_style_size,
            "sd_bar_show" to R.drawable.ic_reader_style_show,
            "sd_tags_tier" to R.drawable.ic_reader_style_tags,
            "sd_spacing" to R.drawable.ic_reader_style_density_comfortable,
            "sd_tint" to R.drawable.ic_reader_style_tint,
            ReaderAppearance.READING_TEXT_SIZE to R.drawable.ic_reader_style_size,
            ReaderAppearance.STORY_LINE_SPACING to R.drawable.ic_reader_style_density_comfortable,
            ReaderAppearance.READING_FONT to R.drawable.ic_reader_style_font,
            "sd_meta" to R.drawable.ic_reader_style_byline,
            "sd_tags" to R.drawable.ic_reader_style_tags,
            "sd_actions" to R.drawable.ic_reader_style_actions,
            "sd_actionrest" to R.drawable.ic_reader_style_read_fade,
            ReaderAppearance.STORY_BUTTONS to R.drawable.ic_reader_style_actions,
            ReaderAppearance.STORY_SHARING to R.drawable.ic_reader_style_arrow,
        )

    private val SPACING =
        mapOf(
            "compact" to R.drawable.ic_reader_style_density_compact,
            "comfortable" to R.drawable.ic_reader_style_density_comfortable,
        )

    private val OPTIONS =
        mapOf(
            "fl_lines" to mapOf("one" to R.drawable.ic_reader_style_lines_0, "two" to R.drawable.ic_reader_style_lines_1),
            "fl_counts" to
                mapOf(
                    "square" to R.drawable.ic_reader_style_counts_square,
                    "round" to R.drawable.ic_reader_style_counts_round,
                ),
            ReaderAppearance.FEED_SPACING to SPACING,
            ReaderAppearance.TITLE_SPACING to SPACING,
            "sg_spacing" to SPACING,
            "sm_spacing" to SPACING,
            "sg_preview" to
                mapOf(
                    "title" to R.drawable.ic_reader_style_lines_0,
                    "small" to R.drawable.ic_reader_style_lines_1,
                    "medium" to R.drawable.ic_reader_style_lines_2,
                    "large" to R.drawable.ic_reader_style_lines_3,
                ),
            "sm_preview" to
                mapOf(
                    "title" to R.drawable.ic_reader_style_lines_0,
                    "small" to R.drawable.ic_reader_style_lines_1,
                    "medium" to R.drawable.ic_reader_style_lines_2,
                    "large" to R.drawable.ic_reader_style_lines_3,
                ),
            "sg_bar" to
                mapOf(
                    "inset" to R.drawable.ic_reader_style_bar_inset,
                    "rail" to R.drawable.ic_reader_style_place_above,
                    "spine" to R.drawable.ic_reader_style_bar_bar,
                    "none" to R.drawable.ic_reader_style_bar_none,
                ),
            "sm_bar" to
                mapOf(
                    "inset" to R.drawable.ic_reader_style_bar_inset,
                    "rule" to R.drawable.ic_reader_style_place_above,
                    "spine" to R.drawable.ic_reader_style_bar_bar,
                    "none" to R.drawable.ic_reader_style_bar_none,
                ),
            "sg_read" to
                mapOf(
                    "fade" to R.drawable.ic_reader_style_read_fade,
                    "soft" to R.drawable.ic_reader_style_read_soft,
                    "dim" to R.drawable.ic_reader_style_read_dim,
                    "ghost" to R.drawable.ic_reader_style_read_ghost,
                    "weight" to R.drawable.ic_reader_style_read_weight,
                ),
            "sm_read" to
                mapOf(
                    "fade" to R.drawable.ic_reader_style_read_fade,
                    "soft" to R.drawable.ic_reader_style_read_soft,
                    "dim" to R.drawable.ic_reader_style_read_dim,
                    "ghost" to R.drawable.ic_reader_style_read_ghost,
                    "weight" to R.drawable.ic_reader_style_read_weight,
                ),
            "sg_aspect" to
                mapOf(
                    "none" to R.drawable.ic_reader_style_image_none,
                    "square" to R.drawable.ic_reader_style_image_square,
                ),
            "sm_image" to
                mapOf(
                    "none" to R.drawable.ic_reader_style_image_none,
                    "top" to R.drawable.ic_reader_style_place_above,
                    "left" to R.drawable.ic_reader_style_image_large_left,
                    "right" to R.drawable.ic_reader_style_image_large_right,
                ),
            "st_place" to
                mapOf(
                    "below" to R.drawable.ic_reader_style_place_below,
                    "between" to R.drawable.ic_reader_style_place_between,
                    "above" to R.drawable.ic_reader_style_place_above,
                    "split" to R.drawable.ic_reader_style_place_split,
                ),
            ReaderAppearance.PREVIEW_TEXT to
                mapOf(
                    "title" to R.drawable.ic_reader_style_lines_0,
                    "short" to R.drawable.ic_reader_style_lines_1,
                    "medium" to R.drawable.ic_reader_style_lines_2,
                    "long" to R.drawable.ic_reader_style_lines_3,
                ),
            ReaderAppearance.PREVIEW_IMAGE to
                mapOf(
                    "none" to R.drawable.ic_reader_style_image_none,
                    "small_left" to R.drawable.ic_reader_style_image_small_left,
                    "large_left" to R.drawable.ic_reader_style_image_large_left,
                    "large_right" to R.drawable.ic_reader_style_image_large_right,
                    "small_right" to R.drawable.ic_reader_style_image_small_right,
                ),
            "st_image" to
                mapOf(
                    "tall" to R.drawable.ic_reader_style_image_tall,
                    "square" to R.drawable.ic_reader_style_image_square,
                    "wide" to R.drawable.ic_reader_style_image_wide,
                ),
            "st_bar" to
                mapOf(
                    "inset" to R.drawable.ic_reader_style_bar_inset,
                    "bar" to R.drawable.ic_reader_style_bar_bar,
                    "hair" to R.drawable.ic_reader_style_bar_hair,
                    "none" to R.drawable.ic_reader_style_bar_none,
                ),
            "st_read" to
                mapOf(
                    "fade" to R.drawable.ic_reader_style_read_fade,
                    "soft" to R.drawable.ic_reader_style_read_soft,
                    "dim" to R.drawable.ic_reader_style_read_dim,
                    "ghost" to R.drawable.ic_reader_style_read_ghost,
                    "weight" to R.drawable.ic_reader_style_read_weight,
                ),
        )

    private val TOGGLES =
        mapOf(
            "fl_favicons" to R.drawable.ic_reader_style_favicon,
            "fl_foldericons" to R.drawable.ic_reader_style_folder,
            "fl_lines" to R.drawable.ic_reader_style_title,
            "st_siteicon" to R.drawable.ic_reader_style_favicon,
            "st_site" to R.drawable.ic_reader_style_title,
            "st_author" to R.drawable.ic_reader_style_author,
            "st_time" to R.drawable.ic_reader_style_clock,
            "st_dot" to R.drawable.ic_reader_style_dot,
            "sg_siteicon" to R.drawable.ic_reader_style_favicon,
            "sg_site" to R.drawable.ic_reader_style_title,
            "sg_author" to R.drawable.ic_reader_style_author,
            "sg_time" to R.drawable.ic_reader_style_clock,
            "sg_dot" to R.drawable.ic_reader_style_dot,
            "sg_tag" to R.drawable.ic_reader_style_tags,
            "sm_siteicon" to R.drawable.ic_reader_style_favicon,
            "sm_site" to R.drawable.ic_reader_style_title,
            "sm_author" to R.drawable.ic_reader_style_author,
            "sm_time" to R.drawable.ic_reader_style_clock,
            "sm_dot" to R.drawable.ic_reader_style_dot,
            "sm_tag" to R.drawable.ic_reader_style_tags,
            "sd_sticky" to R.drawable.ic_reader_style_sticky,
            "sd_bar_icon" to R.drawable.ic_reader_style_favicon,
            "sd_bar_site" to R.drawable.ic_reader_style_title,
            "sd_bar_title" to R.drawable.ic_reader_style_lede,
            "sd_bar_date" to R.drawable.ic_reader_style_clock,
            "sd_lede" to R.drawable.ic_reader_style_lede,
            "sd_date" to R.drawable.ic_reader_style_clock,
            "sd_author" to R.drawable.ic_reader_style_author,
            "sd_showtags" to R.drawable.ic_reader_style_tags,
            "sd_labels" to R.drawable.ic_reader_style_labels,
        )
}
