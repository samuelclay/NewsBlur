package com.newsblur.preference

import android.content.SharedPreferences
import com.newsblur.util.ListTextSize
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.FeedListLayout
import com.newsblur.util.FeedSet
import com.newsblur.util.MarkStoryReadBehavior
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryButton
import com.newsblur.util.StoryButtonLayout
import com.newsblur.util.StoryGridCardLayout
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StorySharingService
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** Test_ReaderAppearance.kt covers the rules in ReaderAppearance.kt that a reader would notice breaking. */
class Test_ReaderAppearance {
    private val values = mutableMapOf<String, Any>()
    private val editor =
        mockk<SharedPreferences.Editor>(relaxed = true).apply {
            every { putString(any(), any()) } answers {
                values[firstArg()] = secondArg<String>()
                this@apply
            }
            every { putFloat(any(), any()) } answers {
                values[firstArg()] = secondArg<Float>()
                this@apply
            }
        }
    private val preferences =
        mockk<SharedPreferences> {
            every { getString(any(), any()) } answers { values[firstArg()] as? String ?: secondArg() }
            every { getFloat(any(), any()) } answers { values[firstArg()] as? Float ?: secondArg() }
            every { contains(any()) } answers { values.containsKey(firstArg()) }
            every { edit() } returns editor
        }
    private val appearance = ReaderAppearance(preferences)

    @Test
    fun test_story_list_follows_the_feed_list_size_only_until_the_feed_list_changes() {
        values["list_text_size"] = ListTextSize.L.size
        assertEquals(ListTextSize.L.size, appearance.titleTextSize)

        appearance.setFeedTextSize(ListTextSize.XS.size)

        assertEquals("xs", appearance.value(ReaderAppearance.FEED_SIZE))
        assertEquals(ListTextSize.L.size, appearance.titleTextSize)
    }

    @Test
    fun test_story_list_spacing_set_on_its_own_leaves_the_feed_list_alone() {
        appearance.setTitleSpacingStyle(SpacingStyle.COMPACT)

        assertEquals(SpacingStyle.COMPACT, appearance.titleSpacingStyle)
        assertEquals("comfortable", appearance.value(ReaderAppearance.FEED_SPACING))
    }

    @Test
    fun test_a_single_change_leaves_the_preset_and_applying_it_returns() {
        assertEquals("standard", appearance.currentPreset(ReaderAppearanceArea.FEEDS)?.name)

        appearance.set("fl_counts", "plain")
        assertNull(appearance.currentPreset(ReaderAppearanceArea.FEEDS))

        appearance.applyPreset("standard", ReaderAppearanceArea.FEEDS)
        assertEquals("standard", appearance.currentPreset(ReaderAppearanceArea.FEEDS)?.name)
        assertEquals("square", appearance.value("fl_counts"))
    }

    @Test
    fun test_every_preset_is_recognized_after_it_is_applied_and_stays_in_its_own_area() {
        ReaderAppearanceArea.entries.forEach { area ->
            ReaderAppearance.presets(area).forEach { preset ->
                appearance.applyPreset(preset.name, area)
                assertEquals(preset.name, appearance.currentPreset(area)?.name)
            }
            appearance.applyPreset("standard", area)
        }
        ReaderAppearanceArea.entries.forEach { area ->
            assertEquals("standard", appearance.currentPreset(area)?.name)
        }
    }

    @Test
    fun test_every_preset_of_an_area_with_families_is_listed_in_one_of_them() {
        // The Style screen draws a grouped area family by family, so a preset outside every family is never drawn.
        ReaderAppearanceArea.entries.forEach { area ->
            val families = ReaderAppearance.presetFamilies(area)
            if (families.isEmpty()) return@forEach
            val listed = families.flatMap { ReaderAppearance.presets(area, it.name) }.map { it.name }
            assertEquals(ReaderAppearance.presets(area).map { it.name }.sorted(), listed.sorted())
        }
    }

    @Test
    fun test_the_newsblur_family_leads_with_the_presets_that_keep_the_standard_header() {
        val row = ReaderAppearance.presets(ReaderAppearanceArea.DETAIL, "newsblur").map { it.name }

        assertEquals(listOf("standard", "bold", "magazine", "minimal", "band"), row)
    }

    @Test
    fun test_every_header_layout_a_reader_can_choose_is_one_the_story_can_draw() {
        // A choice with no layout behind it would light up on the Style screen and draw the Standard header.
        val setting = ReaderAppearance.groups(ReaderAppearanceArea.DETAIL).flatMap { it.settings }.first { it.key == "sd_header" }

        setting.options.forEach { option ->
            assertEquals(option.value, StoryHeaderLayout.of(option.value).value)
        }
        assertEquals(StoryHeaderLayout.entries.size, setting.options.size)
    }

    @Test
    fun test_a_header_layout_this_build_does_not_know_draws_as_standard() {
        values["sd_header"] = "broadsheet"

        assertEquals(StoryHeaderLayout.STANDARD, StoryHeaderLayout.of(appearance.value("sd_header")))
    }

    @Test
    fun test_a_header_preset_changes_the_layout_and_standard_takes_it_back() {
        appearance.applyPreset("cover", ReaderAppearanceArea.DETAIL)
        assertEquals("cover", appearance.value("sd_header"))
        assertEquals(true, "NB-sd-header-cover" in appearance.storyBodyClasses().split(" "))

        appearance.applyPreset("bold", ReaderAppearanceArea.DETAIL)
        assertEquals("standard", appearance.value("sd_header"))
    }

    @Test
    fun test_every_row_and_feed_list_layout_a_reader_can_choose_is_one_the_lists_can_draw() {
        // A choice with no layout behind it would light up on the Style screen and draw the Standard list.
        val rows = ReaderAppearance.groups(ReaderAppearanceArea.TITLES).flatMap { it.settings }.first { it.key == "st_row" }
        rows.options.forEach { assertEquals(it.value, StoryRowLayout.of(it.value).value) }
        assertEquals(StoryRowLayout.entries.size, rows.options.size)

        val lists = ReaderAppearance.groups(ReaderAppearanceArea.FEEDS).flatMap { it.settings }.first { it.key == "fl_list" }
        lists.options.forEach { assertEquals(it.value, FeedListLayout.of(it.value).value) }
        assertEquals(FeedListLayout.entries.size, lists.options.size)
    }

    @Test
    fun test_a_row_or_feed_list_layout_this_build_does_not_know_draws_as_standard() {
        values["st_row"] = "broadsheet"
        values["fl_list"] = "rolodex"

        assertEquals(StoryRowLayout.STANDARD, StoryRowLayout.of(appearance.value("st_row")))
        assertEquals(FeedListLayout.STANDARD, FeedListLayout.of(appearance.value("fl_list")))
    }

    @Test
    fun test_a_row_layout_preset_changes_the_layout_and_an_older_preset_takes_it_back() {
        appearance.applyPreset("compact", ReaderAppearanceArea.TITLES)
        appearance.applyPreset("cover", ReaderAppearanceArea.TITLES)
        assertEquals("cover", appearance.value("st_row"))
        // Every layout preset is comfortable, so it undoes the spacing the preset before it set.
        assertEquals(SpacingStyle.COMFORTABLE, appearance.titleSpacingStyle)

        appearance.applyPreset("minimal", ReaderAppearanceArea.TITLES)
        assertEquals("standard", appearance.value("st_row"))
    }

    @Test
    fun test_every_stacked_story_title_preset_shows_an_image_preview() {
        // Test_ReaderAppearance.kt: switching out of text-only minimal restores an image preview on every other story-title preset.
        ReaderAppearance.presets(ReaderAppearanceArea.TITLES).forEach { preset ->
            appearance.applyPreset("minimal", ReaderAppearanceArea.TITLES)
            assertEquals("none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))

            appearance.applyPreset(preset.name, ReaderAppearanceArea.TITLES)
            if (preset.name == "minimal") {
                assertEquals("none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
            } else {
                assertNotEquals("${preset.name} should show an image preview", "none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
            }
        }
    }

    @Test
    fun test_a_feed_list_layout_preset_changes_the_layout_and_rounded_takes_it_back() {
        appearance.applyPreset("ledger", ReaderAppearanceArea.FEEDS)
        assertEquals("ledger", appearance.value("fl_list"))
        assertEquals("off", appearance.value("fl_favicons"))

        appearance.applyPreset("rounded", ReaderAppearanceArea.FEEDS)
        assertEquals("standard", appearance.value("fl_list"))
        assertEquals("on", appearance.value("fl_favicons"))
    }

    @Test
    fun test_choosing_a_feed_layout_corrects_only_the_choices_that_hide_its_features() {
        appearance.applyPreset("rounded", ReaderAppearanceArea.FEEDS)
        appearance.set("fl_ssize", "xl")
        appearance.set("fl_list", "dots")
        assertEquals("square", appearance.value("fl_counts"))
        appearance.set("fl_counts", "round")
        appearance.set("fl_list", "mail")
        assertEquals("round", appearance.value("fl_counts"))

        appearance.set("fl_list", "large")
        assertEquals("hidden", appearance.value("fl_counts"))
        appearance.set("fl_list", "mail")
        assertEquals("plain", appearance.value("fl_counts"))
        assertEquals("xl", appearance.value("fl_ssize"))
    }

    @Test
    fun test_mail_uses_the_legacy_unread_weight_without_overwriting_the_regular_site_weight() {
        values["fl_list"] = "mail"
        values["fl_sweight"] = "regular"
        val weights =
            appearance
                .groups(ReaderAppearanceArea.FEEDS)
                .flatMap { it.settings }
                .single { it.key == "fl_sweight" }

        assertEquals("semibold", weights.selectedValue(appearance.value("fl_sweight")))
        assertEquals(false, weights.options.any { it.value == "regular" })
        appearance.set("fl_list", "standard")
        assertEquals("regular", appearance.value("fl_sweight"))

        appearance.set("fl_list", "mail")
        appearance.set("fl_sweight", "medium")
        assertEquals("medium", weights.selectedValue(appearance.value("fl_sweight")))
        appearance.set("fl_list", "standard")
        assertEquals("medium", appearance.value("fl_sweight"))
    }

    @Test
    fun test_color_layouts_reveal_the_affected_element_and_allow_hiding_it_again() {
        appearance.set("fl_counts", "hidden")
        appearance.set("fl_favicons", "off")
        appearance.set("fl_list", "colordots")
        assertEquals("on", appearance.value("fl_favicons"))
        assertEquals("hidden", appearance.value("fl_counts"))
        appearance.set("fl_favicons", "off")
        appearance.set("fl_list", "tintcounts")
        assertEquals("off", appearance.value("fl_favicons"))
        assertEquals("round", appearance.value("fl_counts"))
        appearance.set("fl_counts", "hidden")
        assertEquals("hidden", appearance.value("fl_counts"))
    }

    @Test
    fun test_a_family_row_lists_the_older_presets_in_the_order_they_have_always_had() {
        assertEquals(
            listOf("standard", "headline", "magazine", "large", "soft", "compact", "minimal"),
            ReaderAppearance.presets(ReaderAppearanceArea.TITLES, "newsblur").map { it.name },
        )
        assertEquals(listOf("standard", "rounded", "quiet"), ReaderAppearance.presets(ReaderAppearanceArea.FEEDS, "newsblur").map { it.name })
    }

    @Test
    fun test_a_story_titles_preset_sets_spacing_without_moving_the_feed_list() {
        appearance.applyPreset("compact", ReaderAppearanceArea.TITLES)
        assertEquals(SpacingStyle.COMPACT, appearance.titleSpacingStyle)
        assertEquals("comfortable", appearance.value(ReaderAppearance.FEED_SPACING))

        appearance.applyPreset("headline", ReaderAppearanceArea.TITLES)
        assertEquals(SpacingStyle.COMFORTABLE, appearance.titleSpacingStyle)
    }

    @Test
    fun test_a_folder_style_saved_before_folders_had_a_color_reads_as_written() {
        values["fl_folders"] = "quiet"

        assertEquals("regular", appearance.value("fl_folders"))
        assertEquals("gray", appearance.value("fl_fcolor"))

        // Changing only the capitalization replaces the stored "quiet", and the color it stood for stays.
        appearance.set("fl_folders", "caps")
        assertEquals("caps", appearance.value("fl_folders"))
        assertEquals("gray", appearance.value("fl_fcolor"))
        assertEquals("regular", appearance.value("fl_fweight"))
    }

    @Test
    fun test_a_folder_color_chosen_over_the_old_quiet_style_wins() {
        values["fl_folders"] = "quiet"
        appearance.set("fl_fcolor", "black")
        appearance.set("fl_folders", "caps")

        assertEquals("black", appearance.value("fl_fcolor"))
    }

    @Test
    fun test_a_preview_style_saved_before_previews_had_a_size_and_color_still_reads() {
        values["st_preview"] = "light"
        assertEquals("lighter", appearance.value("st_pcolor"))
        values["st_preview"] = "dark"
        assertEquals("dark", appearance.value("st_pcolor"))
        values["st_preview"] = "small"
        assertEquals("s", appearance.value("st_psize"))
        assertEquals("gray", appearance.value("st_pcolor"))

        values["st_preview"] = "dark"
        appearance.set("st_pcolor", "light")
        appearance.set("st_psize", "xl")
        assertEquals("light", appearance.value("st_pcolor"))
        assertEquals("xl", appearance.value("st_psize"))
    }

    @Test
    fun test_a_larger_title_saved_before_titles_had_a_size_reads_bold_and_extra_large() {
        values["st_title"] = "larger"
        assertEquals("bold", appearance.value("st_title"))
        assertEquals("xl", appearance.value("st_size"))

        // Changing only the weight replaces the stored "larger", and the size it stood for stays.
        appearance.set("st_title", "medium")
        assertEquals("medium", appearance.value("st_title"))
        assertEquals("xl", appearance.value("st_size"))

        appearance.set("st_size", "s")
        assertEquals("s", appearance.value("st_size"))
    }

    @Test
    fun test_a_title_size_chosen_before_the_weight_changes_is_not_replaced() {
        values["st_title"] = "larger"
        appearance.set("st_size", "s")
        appearance.set("st_title", "regular")

        assertEquals("s", appearance.value("st_size"))
    }

    @Test
    fun test_a_story_title_saved_as_one_choice_reads_as_its_size_and_weight() {
        mapOf("medium" to ("l" to "medium"), "large" to ("l" to "semibold"), "bold" to ("l" to "bold"), "heavy" to ("xl" to "bold")).forEach { (old, now) ->
            values["sd_title"] = old
            assertEquals(now.first, appearance.value("sd_tsize"))
            assertEquals(now.second, appearance.value("sd_tweight"))
        }

        appearance.set("sd_tsize", "xs")
        appearance.set("sd_tweight", "regular")
        assertEquals("xs", appearance.value("sd_tsize"))
        assertEquals("regular", appearance.value("sd_tweight"))
    }

    @Test
    fun test_an_untouched_reader_is_on_the_standard_story_titles_preset() {
        assertEquals("s", appearance.value("st_psize"))
        assertEquals("standard", appearance.currentPreset(ReaderAppearanceArea.TITLES)?.name)
    }

    @Test
    fun test_listeners_hear_the_changed_key_and_null_for_a_preset() {
        val heard = mutableListOf<String?>()
        val listener = ReaderAppearance.Listener { heard += it }
        ReaderAppearance.addListener(listener)
        try {
            appearance.set("sd_lede", "on")
            appearance.applyPreset("standard", ReaderAppearanceArea.DETAIL)
        } finally {
            ReaderAppearance.removeListener(listener)
        }
        assertEquals(listOf("sd_lede", null), heard)
    }

    @Test
    fun test_every_grid_card_and_magazine_layout_choice_is_drawable() {
        val gridCards = ReaderAppearance.groups(ReaderAppearanceArea.GRID).flatMap { it.settings }.first { it.key == "sg_card" }
        gridCards.options.forEach { assertEquals(it.value, StoryGridCardLayout.of(it.value).value) }
        assertEquals(16, gridCards.options.size)
        assertEquals(StoryGridCardLayout.entries.size, gridCards.options.size)

        val magLayouts = ReaderAppearance.groups(ReaderAppearanceArea.MAGAZINE).flatMap { it.settings }.first { it.key == "sm_layout" }
        magLayouts.options.forEach { assertEquals(it.value, StoryMagazineLayout.of(it.value).value) }
        assertEquals(16, magLayouts.options.size)
        assertEquals(StoryMagazineLayout.entries.size, magLayouts.options.size)

        values["sg_card"] = "unknown_future_card"
        values["sm_layout"] = "unknown_future_spread"
        assertEquals(StoryGridCardLayout.STANDARD, StoryGridCardLayout.of(appearance.value("sg_card")))
        assertEquals(StoryMagazineLayout.STANDARD, StoryMagazineLayout.of(appearance.value("sm_layout")))
    }

    @Test
    fun test_compact_cards_can_use_comfortable_spacing_without_changing_the_layout() {
        appearance.applyPreset("compact", ReaderAppearanceArea.GRID)
        val layout = StoryGridCardLayout.of(appearance.value("sg_card"))
        val initial = appearance.value("sg_spacing")
        appearance.set("sg_spacing", "comfortable")

        for (phone in listOf(true, false)) {
            val before = StoryGridCardLayout.gutterDp(layout, initial, phone)
            val after = StoryGridCardLayout.gutterDp(layout, appearance.value("sg_spacing"), phone)
            assertEquals(true, after.first > before.first && after.second > before.second)
        }
        assertEquals(layout.value, appearance.value("sg_card"))
    }

    @Test
    fun test_card_byline_controls_follow_visible_text_and_keep_the_saved_style() {
        for (area in listOf(ReaderAppearanceArea.GRID, ReaderAppearanceArea.MAGAZINE)) {
            val prefix = area.prefix
            val byline = setOf(prefix + "msize", prefix + "mcolor")
            val grid = area == ReaderAppearanceArea.GRID
            val layout = if (grid) "sg_card" else "sm_layout"

            fun controls(singleFeed: Boolean = false) =
                appearance
                    .groups(area, singleFeed)
                    .flatMap { it.settings }
                    .map { it.key }
                    .intersect(byline)

            appearance.applyPreset("standard", area)
            appearance.set(prefix + "msize", "xl")
            appearance.set(prefix + "mcolor", "dark")
            for (key in listOf("author", "time", "tag")) appearance.set(prefix + key, "off")
            appearance.set(prefix + "site", "on")
            assertEquals(byline, controls())
            assertEquals(emptySet<String>(), controls(singleFeed = true))
            appearance.set(prefix + "site", "off")
            assertEquals(emptySet<String>(), controls())
            appearance.set(prefix + "tag", "on")
            assertEquals(emptySet<String>(), controls(singleFeed = true))
            appearance.set(layout, if (grid) "gazette" else "quiet")
            assertEquals(byline, controls(singleFeed = true))
            assertEquals("xl", appearance.value(prefix + "msize"))
            assertEquals("dark", appearance.value(prefix + "mcolor"))
            appearance.set(prefix + "tag", "off")
            appearance.set(layout, if (grid) "folio" else "index")
            assertEquals(setOf(prefix + "msize"), controls())
        }
    }

    @Test
    fun test_grid_presets_preserve_columns_and_card_height() {
        appearance.set("sg_cols", "3")
        appearance.set("sg_height", "tall")

        ReaderAppearance.presets(ReaderAppearanceArea.GRID).forEach { preset ->
            appearance.applyPreset(preset.name, ReaderAppearanceArea.GRID)
            assertEquals("sg_cols must survive ${preset.name}", "3", appearance.value("sg_cols"))
            assertEquals("sg_height must survive ${preset.name}", "tall", appearance.value("sg_height"))
            assertEquals(preset.name, appearance.currentPreset(ReaderAppearanceArea.GRID)?.name)
        }
    }

    @Test
    fun test_list_magazine_and_grid_presets_stay_independent() {
        appearance.applyPreset("headline", ReaderAppearanceArea.TITLES)
        appearance.applyPreset("broadsheet", ReaderAppearanceArea.MAGAZINE)
        appearance.applyPreset("glass", ReaderAppearanceArea.GRID)

        appearance.set("sg_aspect", "square")

        assertNull(appearance.currentPreset(ReaderAppearanceArea.GRID))
        assertEquals("headline", appearance.currentPreset(ReaderAppearanceArea.TITLES)?.name)
        assertEquals("broadsheet", appearance.currentPreset(ReaderAppearanceArea.MAGAZINE)?.name)
    }

    @Test
    fun test_top_tabs_stay_three_and_map_every_story_list_style() {
        assertEquals(
            listOf(ReaderAppearanceArea.FEEDS, ReaderAppearanceArea.TITLES, ReaderAppearanceArea.DETAIL),
            ReaderAppearanceArea.topTabs,
        )
        assertEquals(ReaderAppearanceArea.TITLES, ReaderAppearanceArea.forStoryListStyle(StoryListStyle.LIST))
        assertEquals(ReaderAppearanceArea.MAGAZINE, ReaderAppearanceArea.forStoryListStyle(StoryListStyle.MAGAZINE))
        assertEquals(ReaderAppearanceArea.GRID, ReaderAppearanceArea.forStoryListStyle(StoryListStyle.GRID))
        assertEquals(ReaderAppearanceArea.GRID, ReaderAppearanceArea.forStoryListStyle(StoryListStyle.GRID_C))
        assertEquals(ReaderAppearanceArea.GRID, ReaderAppearanceArea.forStoryListStyle(StoryListStyle.GRID_M))
        assertEquals(ReaderAppearanceArea.GRID, ReaderAppearanceArea.forStoryListStyle(StoryListStyle.GRID_F))
    }

    @Test
    fun test_moving_the_date_out_of_the_byline_suspends_the_saved_order() {
        fun offersOrder(singleFeed: Boolean = false) =
            appearance.groups(ReaderAppearanceArea.DETAIL, singleFeed).any { group -> group.settings.any { it.key == "sd_meta" } }

        appearance.set("sd_meta", "author")
        appearance.set("sd_header", "front")
        assertEquals(false, offersOrder())
        appearance.set("sd_header", "band")
        assertEquals(false, offersOrder())
        assertEquals(true, offersOrder(singleFeed = true))
        appearance.set("sd_header", "standard")
        assertEquals(true, offersOrder())
        assertEquals("author", appearance.value("sd_meta"))
        appearance.set("sd_date", "off")
        assertEquals(false, offersOrder())
        appearance.set("sd_date", "on")
        appearance.set("sd_author", "off")
        assertEquals(false, offersOrder())
    }

    @Test
    fun test_margin_keeps_the_saved_byline_order_when_the_column_forces_stacking() {
        fun order(widthDp: Int) =
            appearance
                .groups(ReaderAppearanceArea.DETAIL, widthDp = widthDp)
                .flatMap { it.settings }
                .single { it.key == "sd_meta" }

        appearance.set("sd_header", "margin")
        appearance.set("sd_meta", "stacked")
        val column = order(800)
        assertEquals(false, column.options.any { it.value == "stacked" })
        assertEquals("author", column.selectedValue(appearance.value("sd_meta")))
        assertEquals("stacked", order(390).selectedValue(appearance.value("sd_meta")))
        appearance.set("sd_header", "standard")
        assertEquals("stacked", order(800).selectedValue(appearance.value("sd_meta")))
    }

    @Test
    fun test_header_byline_styles_follow_the_remaining_site_or_reading_time() {
        val styles = setOf("sd_msize", "sd_mcolor", "sd_mweight")

        fun controls() =
            appearance
                .groups(ReaderAppearanceArea.DETAIL)
                .flatMap { it.settings }
                .map { it.key }
                .intersect(styles)

        appearance.set("sd_author", "off")
        appearance.set("sd_date", "off")
        assertEquals(emptySet<String>(), controls())
        appearance.set("sd_header", "section")
        assertEquals(setOf("sd_msize"), controls())
        appearance.set("sd_date", "on")
        assertEquals(styles, controls())
        appearance.set("sd_date", "off")
        appearance.set("sd_header", "quiet")
        assertEquals(styles, controls())
        appearance.set("sd_header", "reader")
        assertEquals(styles, controls())
    }

    @Test
    fun test_band_order_remains_configurable_before_a_feed_is_selected() {
        appearance.set("sd_header", "band")
        val settings = appearance.groups(ReaderAppearanceArea.DETAIL).flatMap { it.settings }
        assertEquals(true, settings.any { it.key == "sd_meta" })
    }

    @Test
    fun test_fixed_story_rows_keep_the_readers_byline_and_thumbnail_choices_for_other_rows() {
        fun settings() = appearance.groups(ReaderAppearanceArea.TITLES).flatMap { it.settings }.map { it.key }

        appearance.set("st_place", "between")
        appearance.set("st_image", "wide")
        appearance.set("st_row", "timeline")
        assertEquals(false, "st_place" in settings())
        assertEquals(false, "st_image" in settings())
        appearance.set("st_row", "standard")
        assertEquals(true, "st_place" in settings())
        assertEquals(true, "st_image" in settings())
        assertEquals("between", appearance.value("st_place"))
        assertEquals("wide", appearance.value("st_image"))
        appearance.set(ReaderAppearance.PREVIEW_IMAGE, "none")
        assertEquals(false, "st_image" in settings())
    }

    @Test
    fun test_site_only_rows_leave_their_label_adjustable_without_offering_fixed_choices() {
        fun controls(hasWidget: Boolean = false) =
            appearance.groups(ReaderAppearanceArea.TITLES, hasWidget = hasWidget).flatMap { it.settings }.map { it.key }

        appearance.set("st_time", "off")
        appearance.set("st_author", "off")
        appearance.set("st_site", "on")
        appearance.set("st_row", "front")
        assertEquals(true, "st_msize" in controls())
        assertEquals(false, "st_meta" in controls())
        appearance.set("st_mcolor", "lighter")
        for (row in listOf("front", "terminal", "tinted")) {
            appearance.set("st_row", row)
            assertEquals(false, "st_mcolor" in controls())
            assertEquals(true, "st_mcolor" in controls(hasWidget = true))
            appearance.set("st_author", "on")
            assertEquals(true, "st_mcolor" in controls())
            assertEquals("lighter", appearance.value("st_mcolor"))
            appearance.set("st_author", "off")
        }
        appearance.set("st_row", "inbox")
        assertEquals(true, "st_mcolor" in controls())
        appearance.set("st_row", "chip")
        assertEquals(true, "st_msize" in controls())
        assertEquals(false, "st_mweight" in controls())
        assertEquals(false, "st_mcolor" in controls())
        appearance.set("st_time", "on")
        assertEquals(true, "st_mweight" in controls())
        assertEquals(true, "st_mcolor" in controls())
    }

    @Test
    fun test_widget_keeps_byline_options_when_the_list_places_the_site_or_time_elsewhere() {
        fun choices(hasWidget: Boolean) =
            appearance
                .groups(ReaderAppearanceArea.TITLES, hasWidget = hasWidget)
                .flatMap { it.settings }
                .filter { it.key == "st_meta" }
                .flatMap { it.options }
                .map { it.value }
                .sorted()

        val standard = choices(hasWidget = false)
        for (row in listOf("front", "dateline", "terminal")) {
            appearance.set("st_row", row)
            assertNotEquals(standard, choices(hasWidget = false))
            assertEquals(standard, choices(hasWidget = true))
        }
        appearance.set("st_row", "standard")
        appearance.set("st_author", "off")
        appearance.set("st_time", "off")
        assertEquals(false, "site" in choices(hasWidget = false))
        assertEquals(true, "site" in choices(hasWidget = true))
        appearance.set("st_site", "off")
        assertEquals(false, "site" in choices(hasWidget = true))
    }

    @Test
    fun test_cover_keeps_widget_preview_controls_available_without_changing_the_list_layout() {
        fun controls(hasWidget: Boolean) =
            appearance
                .groups(ReaderAppearanceArea.TITLES, hasWidget = hasWidget)
                .flatMap { it.settings }
                .map { it.key }

        appearance.applyPreset("cover", ReaderAppearanceArea.TITLES)
        assertEquals(false, ReaderAppearance.PREVIEW_TEXT in controls(hasWidget = false))
        assertEquals(true, ReaderAppearance.PREVIEW_TEXT in controls(hasWidget = true))
        appearance.set(ReaderAppearance.PREVIEW_TEXT, "medium")
        assertEquals(true, "st_psize" in controls(hasWidget = true))
        appearance.set(ReaderAppearance.PREVIEW_TEXT, "title")
        assertEquals(false, "st_psize" in controls(hasWidget = true))
        assertEquals("cover", appearance.value("st_row"))
    }

    @Test
    fun test_switching_to_a_two_weight_font_preserves_the_readers_intermediate_weight() {
        fun titleWeight() =
            appearance
                .groups(ReaderAppearanceArea.TITLES)
                .flatMap { it.settings }
                .single { it.key == "st_title" }

        appearance.set("st_title", "semibold")
        appearance.set("st_row", "gazette")
        assertEquals(listOf("regular", "bold"), titleWeight().options.map { it.value })
        assertEquals("bold", titleWeight().selectedValue(appearance.value("st_title")))
        appearance.set("st_row", "standard")
        assertEquals(true, titleWeight().options.any { it.value == "semibold" })
        assertEquals("semibold", appearance.value("st_title"))
    }

    @Test
    fun test_narrow_magazine_cards_keep_saved_side_placement_for_wider_screens() {
        for (layout in listOf(StoryMagazineLayout.DIGEST, StoryMagazineLayout.MASTHEAD)) {
            appearance.set("sm_layout", layout.value)
            appearance.set("sm_image", "right")
            val menu =
                appearance
                    .groups(ReaderAppearanceArea.MAGAZINE, widthDp = 360)
                    .flatMap { it.settings }
                    .single { it.key == "sm_image" }
            assertEquals(2, menu.options.size)
            assertEquals("top", appearance.magazineImagePosition(layout, wide = false))
            assertEquals("right", appearance.magazineImagePosition(layout, wide = true))
            appearance.set("sm_image", "none")
            assertEquals("none", appearance.magazineImagePosition(layout, wide = false))
        }
    }

    @Test
    fun test_image_choices_follow_the_available_positions_without_overwriting_the_saved_side() {
        fun images() =
            appearance
                .groups(
                    ReaderAppearanceArea.TITLES,
                ).flatMap { it.settings }
                .single { it.key == ReaderAppearance.PREVIEW_IMAGE }
                .options

        appearance.set(ReaderAppearance.PREVIEW_IMAGE, "large_left")
        appearance.set("st_row", "timeline")
        assertEquals(2, images().size)
        assertEquals(true, images().any { it.value == "none" })
        appearance.set("st_row", "block")
        assertEquals(3, images().size)
        appearance.set("st_row", "standard")
        assertEquals("large_left", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
        assertEquals(true, images().any { it.value == "large_left" })
    }

    @Test
    fun test_site_emphasis_returns_when_there_is_lighter_text_in_the_byline() {
        fun selectedStyle() =
            appearance
                .groups(ReaderAppearanceArea.TITLES)
                .flatMap { it.settings }
                .single { it.key == "st_meta" }
                .selectedValue(appearance.value("st_meta"))

        appearance.set("st_author", "on")
        appearance.set("st_meta", "site")
        appearance.set("st_mweight", "bold")
        assertEquals("quiet", selectedStyle())
        appearance.set("st_mweight", "regular")
        assertEquals("site", selectedStyle())
        appearance.set("st_author", "off")
        appearance.set("st_time", "off")
        assertEquals("quiet", selectedStyle())
        appearance.set("st_time", "on")
        appearance.set("st_row", "dateline")
        assertEquals("quiet", selectedStyle())
        appearance.set("st_row", "standard")
        assertEquals("site", selectedStyle())
    }

    @Test
    fun test_time_on_the_right_requires_a_time_and_other_byline_text() {
        fun offersTimeOnRight() =
            appearance
                .groups(ReaderAppearanceArea.TITLES)
                .flatMap { it.settings }
                .any { setting -> setting.key == "st_meta" && setting.options.any { it.value == "time" } }

        appearance.set("st_meta", "time")
        appearance.set("st_row", "dateline")
        assertEquals(false, offersTimeOnRight())
        appearance.set("st_row", "standard")
        appearance.set("st_site", "off")
        appearance.set("st_author", "off")
        assertEquals(false, offersTimeOnRight())
        appearance.set("st_author", "on")
        assertEquals(true, offersTimeOnRight())
        assertEquals("time", appearance.value("st_meta"))
    }

    @Test
    fun test_turning_tags_back_on_restores_their_style_without_an_empty_menu_group() {
        fun groups() = appearance.groups(ReaderAppearanceArea.DETAIL)

        appearance.set("sd_tags", "hash")
        appearance.set("sd_showtags", "off")
        assertEquals(false, groups().any { group -> group.settings.isEmpty() || group.settings.any { it.key == "sd_tags" } })
        appearance.set("sd_showtags", "on")
        assertEquals(true, groups().any { group -> group.settings.any { it.key == "sd_tags" } })
        assertEquals("hash", appearance.value("sd_tags"))
    }

    @Test
    fun test_action_styles_return_when_a_story_has_a_button_to_style() {
        val enabled = mutableSetOf<String>()

        fun controls(
            behavior: MarkStoryReadBehavior = MarkStoryReadBehavior.IMMEDIATELY,
            feeds: FeedSet? = FeedSet.allFeeds(),
            feedId: String? = null,
        ): Set<String> {
            val available = StoryButtonLayout.hasActions(behavior, feeds, feedId, enabled::contains)
            return appearance
                .groups(ReaderAppearanceArea.DETAIL, hasStoryActions = available)
                .flatMap { it.settings }
                .map { it.key }
                .toSet()
        }

        appearance.set("sd_actions", "ios")
        val empty = controls()
        assertEquals(true, ReaderAppearance.STORY_BUTTONS in empty && ReaderAppearance.STORY_SHARING in empty)
        assertEquals(false, empty.any { it.startsWith("sd_action") || it == "sd_labels" })
        val manual = controls(MarkStoryReadBehavior.MANUALLY)
        assertEquals(setOf("sd_actions", "sd_actionsize", "sd_actionrest", "sd_labels"), manual - empty)
        assertEquals(manual, controls(MarkStoryReadBehavior.MANUALLY, feeds = null))
        assertEquals(empty, controls(MarkStoryReadBehavior.MANUALLY, FeedSet.allSaved()))
        enabled.add(StoryButton.TRAIN.prefKey)
        assertEquals(empty, controls(feedId = "0"))
        assertEquals(manual, controls(feedId = "42"))
        enabled.clear()
        enabled.add(StorySharingService.COPY_URL.prefKey)
        assertEquals(manual, controls())
        assertEquals("ios", appearance.value("sd_actions"))
    }

    @Test
    fun test_sticky_feed_bar_survives_story_presets_and_only_shows_for_bar_headers() {
        assertEquals("on", appearance.value("sd_sticky"))
        assertEquals(true, appearance.isFeedBarSticky)

        appearance.applyPreset("band", ReaderAppearanceArea.DETAIL)
        appearance.set("sd_sticky", "off")
        assertEquals("band", appearance.currentPreset(ReaderAppearanceArea.DETAIL)?.name)
        assertEquals(false, appearance.isFeedBarSticky)
        assertEquals(true, "NB-sd-sticky-off" in appearance.storyBodyClasses().split(" "))

        ReaderAppearance.presets(ReaderAppearanceArea.DETAIL).forEach { preset ->
            appearance.applyPreset(preset.name, ReaderAppearanceArea.DETAIL)
            assertEquals("sd_sticky must survive ${preset.name}", "off", appearance.value("sd_sticky"))
            assertEquals(preset.name, appearance.currentPreset(ReaderAppearanceArea.DETAIL)?.name)
        }

        StoryHeaderLayout.entries.forEach { layout ->
            appearance.set("sd_header", layout.value)
            val headerSettings = appearance.groups(ReaderAppearanceArea.DETAIL).first().settings
            val hasSticky = headerSettings.any { it.key == "sd_sticky" }
            val expected = layout == StoryHeaderLayout.STANDARD || layout == StoryHeaderLayout.BAND
            assertEquals("sd_sticky visibility mismatch for ${layout.value}", expected, hasSticky)
        }
    }
}
