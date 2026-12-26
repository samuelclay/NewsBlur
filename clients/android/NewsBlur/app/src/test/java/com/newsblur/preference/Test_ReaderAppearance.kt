package com.newsblur.preference

import android.content.SharedPreferences
import com.google.gson.Gson
import com.google.gson.JsonParser
import com.newsblur.R
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.fragment.ReaderStyleIcons
import com.newsblur.network.domain.FeedFolderResponse
import com.newsblur.service.SyncServiceState
import com.newsblur.util.FeedListLayout
import com.newsblur.util.FeedSet
import com.newsblur.util.ListTextSize
import com.newsblur.util.MarkStoryReadBehavior
import com.newsblur.util.PrefConstants
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderAppearance
import com.newsblur.util.ReaderAppearanceArea
import com.newsblur.util.ReaderAppearanceScope
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.SpacingStyle
import com.newsblur.util.StoryButton
import com.newsblur.util.StoryButtonLayout
import com.newsblur.util.StoryContentPreviewStyle
import com.newsblur.util.StoryGridCardLayout
import com.newsblur.util.StoryHeaderLayout
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryMagazineLayout
import com.newsblur.util.StoryRowLayout
import com.newsblur.util.StorySharingService
import com.newsblur.util.ThumbnailStyle
import com.newsblur.widget.WidgetStoryRow
import io.mockk.every
import io.mockk.mockk
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.w3c.dom.Element
import java.io.File
import javax.xml.parsers.DocumentBuilderFactory

/**
 * Test_ReaderAppearance.kt covers the style system rules in ReaderAppearance.kt that a reader would
 * notice breaking: sticky Styles with inline reset, per-style Variants, legacy alias upgrades,
 * 5-step density, streamlined Customize controls, and area independence.
 */
class Test_ReaderAppearance {
    private val values = mutableMapOf<String, Any>()
    private val editor =
        mockk<SharedPreferences.Editor>(relaxed = true).apply {
            every { putString(any(), any()) } answers {
                val value = secondArg<String?>()
                if (value == null) values.remove(firstArg()) else values[firstArg()] = value
                this@apply
            }
            every { putFloat(any(), any()) } answers {
                values[firstArg()] = secondArg<Float>()
                this@apply
            }
            every { remove(any()) } answers {
                values.remove(firstArg())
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

    @Before
    fun setUp() {
        ReaderAppearance.clearActiveScopeSilent()
    }

    @After
    fun tearDown() {
        ReaderAppearance.clearActiveScopeSilent()
    }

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
    fun test_customizing_keeps_active_style_selected_marks_modified_and_reset_restores_defaults() {
        assertEquals("standard", appearance.currentStyle(ReaderAppearanceArea.FEEDS).name)
        assertFalse(appearance.isModified(ReaderAppearanceArea.FEEDS))

        appearance.set("fl_counts", "plain")
        assertEquals("standard", appearance.currentStyle(ReaderAppearanceArea.FEEDS).name)
        assertTrue(appearance.isModified(ReaderAppearanceArea.FEEDS))

        appearance.resetStyle(ReaderAppearanceArea.FEEDS)
        assertEquals("standard", appearance.currentStyle(ReaderAppearanceArea.FEEDS).name)
        assertFalse(appearance.isModified(ReaderAppearanceArea.FEEDS))
        assertEquals("square", appearance.value("fl_counts"))
    }

    @Test
    fun test_switching_variants_never_marks_style_as_modified_and_reset_keeps_active_variant() {
        appearance.applyStyle("standard", ReaderAppearanceArea.FEEDS)
        assertEquals("default", appearance.currentVariant(ReaderAppearanceArea.FEEDS).id)
        assertFalse(appearance.isModified(ReaderAppearanceArea.FEEDS))

        appearance.applyVariant("round", ReaderAppearanceArea.FEEDS)
        assertEquals("round", appearance.currentVariant(ReaderAppearanceArea.FEEDS).id)
        assertEquals("round", appearance.value("fl_counts"))
        assertFalse(appearance.isModified(ReaderAppearanceArea.FEEDS))

        appearance.set(ReaderAppearance.FEED_SPACING, "tight")
        assertTrue(appearance.isModified(ReaderAppearanceArea.FEEDS))

        appearance.resetStyle(ReaderAppearanceArea.FEEDS)
        assertFalse(appearance.isModified(ReaderAppearanceArea.FEEDS))
        assertEquals("round", appearance.currentVariant(ReaderAppearanceArea.FEEDS).id)
        assertEquals("round", appearance.value("fl_counts"))
        assertEquals("comfortable", appearance.value(ReaderAppearance.FEED_SPACING))
    }

    @Test
    fun test_every_style_is_recognized_drawable_and_stays_in_its_own_area() {
        ReaderAppearanceArea.entries.forEach { area ->
            ReaderAppearance.presets(area).forEach { style ->
                appearance.applyStyle(style.name, area)
                assertEquals(style.name, appearance.currentStyle(area).name)
                assertFalse("${area.name}/${style.name} should start unmodified", appearance.isModified(area))
                when (area) {
                    ReaderAppearanceArea.FEEDS -> assertEquals(style.name, FeedListLayout.of(appearance.value("fl_list")).value)
                    ReaderAppearanceArea.TITLES -> assertEquals(style.name, StoryRowLayout.of(appearance.value("st_row")).value)
                    ReaderAppearanceArea.MAGAZINE -> assertEquals(style.name, StoryMagazineLayout.of(appearance.value("sm_layout")).value)
                    ReaderAppearanceArea.GRID -> assertEquals(style.name, StoryGridCardLayout.of(appearance.value("sg_card")).value)
                    ReaderAppearanceArea.DETAIL -> assertEquals(style.name, StoryHeaderLayout.of(appearance.value("sd_header")).value)
                }
            }
            appearance.applyStyle("standard", area)
        }
        ReaderAppearanceArea.entries.forEach { area ->
            assertEquals("standard", appearance.currentStyle(area).name)
        }
    }

    @Test
    fun test_every_style_of_every_area_is_listed_in_a_family() {
        ReaderAppearanceArea.entries.forEach { area ->
            val families = ReaderAppearance.presetFamilies(area)
            val listed = families.flatMap { ReaderAppearance.presets(area, it.name) }.map { it.name }
            assertEquals(ReaderAppearance.presets(area).map { it.name }.sorted(), listed.sorted())
        }
    }

    @Test
    fun test_customize_menus_omit_duplicate_layout_selectors() {
        val duplicateKeys = setOf("fl_list", "st_row", "sm_layout", "sg_card", "sd_header")
        ReaderAppearanceArea.entries.forEach { area ->
            val keys =
                appearance
                    .groups(area)
                    .flatMap { it.settings }
                    .map { it.key }
                    .toSet()
            assertEquals("Area $area should not repeat its layout selector", emptySet<String>(), keys.intersect(duplicateKeys))
        }
    }

    @Test
    fun test_legacy_retired_style_names_map_cleanly_to_new_styles_and_variants() {
        values["sd_header"] = "band"
        assertEquals("standard", appearance.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("band", appearance.currentVariant(ReaderAppearanceArea.DETAIL).id)
        assertEquals(
            StoryHeaderLayout.BAND,
            StoryHeaderLayout.effective(
                appearance.currentStyle(ReaderAppearanceArea.DETAIL).name,
                appearance.currentVariant(ReaderAppearanceArea.DETAIL).id,
            ),
        )

        values["st_row"] = "minimal"
        assertEquals("wire", appearance.currentStyle(ReaderAppearanceArea.TITLES).name)

        values["sm_layout"] = "sunday"
        assertEquals("broadsheet", appearance.currentStyle(ReaderAppearanceArea.MAGAZINE).name)
        assertEquals("sunday", appearance.currentVariant(ReaderAppearanceArea.MAGAZINE).id)

        values["sg_card"] = "gallery"
        assertEquals("framed", appearance.currentStyle(ReaderAppearanceArea.GRID).name)
        assertEquals("gallery-mat", appearance.currentVariant(ReaderAppearanceArea.GRID).id)
    }

    @Test
    fun test_unknown_stored_layout_values_fall_back_to_standard() {
        values["sd_header"] = "unknown_header"
        values["st_row"] = "unknown_row"
        values["fl_list"] = "unknown_list"
        values["sg_card"] = "unknown_card"
        values["sm_layout"] = "unknown_spread"

        assertEquals(StoryHeaderLayout.STANDARD, StoryHeaderLayout.of(appearance.value("sd_header")))
        assertEquals(StoryRowLayout.STANDARD, StoryRowLayout.of(appearance.value("st_row")))
        assertEquals(FeedListLayout.STANDARD, FeedListLayout.of(appearance.value("fl_list")))
        assertEquals(StoryGridCardLayout.STANDARD, StoryGridCardLayout.of(appearance.value("sg_card")))
        assertEquals(StoryMagazineLayout.STANDARD, StoryMagazineLayout.of(appearance.value("sm_layout")))
    }

    @Test
    fun test_every_photo_story_title_style_restores_an_image_preview_after_wire() {
        val textOnly = setOf("wire", "pullquote")
        ReaderAppearance.presets(ReaderAppearanceArea.TITLES).forEach { style ->
            appearance.applyStyle("wire", ReaderAppearanceArea.TITLES)
            assertEquals("none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))

            appearance.applyStyle(style.name, ReaderAppearanceArea.TITLES)
            if (style.name in textOnly) {
                assertEquals("none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
            } else {
                assertNotEquals("${style.name} should show an image preview", "none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
            }
        }
    }

    @Test
    fun test_five_step_density_scales_monotonically_across_all_options() {
        val steps = listOf(SpacingStyle.TIGHT, SpacingStyle.COMPACT, SpacingStyle.COMFORTABLE, SpacingStyle.ROOMY, SpacingStyle.AIRY)
        val scales = steps.map { it.densityScale() }
        val gapScales = steps.map { it.headerGapScale() }
        val heroScales = steps.map { it.headerHeroScale() }
        assertTrue("Density scales must strictly increase: $scales", scales.zipWithNext().all { (a, b) -> a < b })
        assertTrue("Header gap scales must strictly increase: $gapScales", gapScales.zipWithNext().all { (a, b) -> a < b })
        assertTrue("Header hero scales must strictly increase: $heroScales", heroScales.zipWithNext().all { (a, b) -> a < b })

        // Grid gutters grow strictly from tight to airy.
        val gutters = steps.map { StoryGridCardLayout.gutterDp(StoryGridCardLayout.STANDARD, it.prefValue, false).first }
        assertTrue("Grid gutters must strictly increase: $gutters", gutters.zipWithNext().all { (a, b) -> a < b })
    }

    @Test
    fun test_virtual_spectrum_controls_update_underlying_prefs_cleanly() {
        // Story titles image tier preserves left/right side.
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES)
        appearance.set(ReaderAppearance.PREVIEW_IMAGE, "large_left")
        appearance.set("st_image_tier", "small")
        assertEquals("small_left", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
        assertEquals("square", appearance.value("st_image"))
        appearance.set("st_image_tier", "none")
        assertEquals("none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))

        // Magazine image toggle hides and restores style natural side.
        appearance.applyStyle("standard", ReaderAppearanceArea.MAGAZINE)
        appearance.set("sm_image_toggle", "none")
        assertEquals("none", appearance.value("sm_image"))
        appearance.set("sm_image_toggle", "show")
        assertEquals("right", appearance.value("sm_image"))

        // Story detail tags tier hides tags without losing saved style, then restores.
        appearance.set("sd_tags_tier", "hash")
        assertEquals("on", appearance.value("sd_showtags"))
        assertEquals("hash", appearance.value("sd_tags"))
        appearance.set("sd_tags_tier", "off")
        assertEquals("off", appearance.value("sd_showtags"))
        assertEquals("hash", appearance.value("sd_tags"))
    }

    @Test
    fun test_choosing_a_feed_layout_corrects_only_the_choices_that_hide_its_features() {
        appearance.applyStyle("standard", ReaderAppearanceArea.FEEDS, "round")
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
    fun test_a_folder_style_saved_before_folders_had_a_color_reads_as_written() {
        values["fl_folders"] = "quiet"

        assertEquals("regular", appearance.value("fl_folders"))
        assertEquals("gray", appearance.value("fl_fcolor"))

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
        mapOf(
            "medium" to ("l" to "medium"),
            "large" to ("l" to "bold"),
            "bold" to ("l" to "bold"),
            "heavy" to ("xl" to "bold"),
        ).forEach { (old, now) ->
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
    fun test_an_untouched_reader_is_on_the_standard_story_titles_style() {
        assertEquals("s", appearance.value("st_psize"))
        assertEquals("standard", appearance.currentStyle(ReaderAppearanceArea.TITLES).name)
        assertFalse(appearance.isModified(ReaderAppearanceArea.TITLES))
    }

    @Test
    fun test_listeners_hear_the_changed_key_and_null_for_a_style() {
        val heard = mutableListOf<String?>()
        val listener = ReaderAppearance.Listener { heard += it }
        ReaderAppearance.addListener(listener)
        try {
            appearance.set("sd_lede", "on")
            appearance.applyStyle("standard", ReaderAppearanceArea.DETAIL)
        } finally {
            ReaderAppearance.removeListener(listener)
        }
        assertEquals(listOf("sd_lede", null), heard)
    }

    @Test
    fun test_grid_styles_preserve_columns_and_card_height() {
        appearance.set("sg_cols", "3")
        appearance.set("sg_height", "tall")

        ReaderAppearance.presets(ReaderAppearanceArea.GRID).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.GRID)
            assertEquals("sg_cols must survive ${style.name}", "3", appearance.value("sg_cols"))
            assertEquals("sg_height must survive ${style.name}", "tall", appearance.value("sg_height"))
            assertEquals(style.name, appearance.currentStyle(ReaderAppearanceArea.GRID).name)
            assertFalse(appearance.isModified(ReaderAppearanceArea.GRID))
        }
    }

    @Test
    fun test_list_magazine_and_grid_styles_stay_independent() {
        appearance.applyStyle("duplex", ReaderAppearanceArea.TITLES)
        appearance.applyStyle("broadsheet", ReaderAppearanceArea.MAGAZINE)
        appearance.applyStyle("glass", ReaderAppearanceArea.GRID)

        appearance.set("sg_aspect", "square")

        assertEquals("glass", appearance.currentStyle(ReaderAppearanceArea.GRID).name)
        assertTrue(appearance.isModified(ReaderAppearanceArea.GRID))
        assertEquals("duplex", appearance.currentStyle(ReaderAppearanceArea.TITLES).name)
        assertFalse(appearance.isModified(ReaderAppearanceArea.TITLES))
        assertEquals("broadsheet", appearance.currentStyle(ReaderAppearanceArea.MAGAZINE).name)
        assertFalse(appearance.isModified(ReaderAppearanceArea.MAGAZINE))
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
        assertTrue(ReaderAppearance.STORY_BUTTONS in empty && ReaderAppearance.STORY_SHARING in empty)
        assertFalse(empty.any { it.startsWith("sd_action") || it == "sd_labels" })
        val manual = controls(MarkStoryReadBehavior.MANUALLY)
        assertEquals(setOf("sd_actions", "sd_actionrest", "sd_labels"), manual - empty)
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
    fun test_feed_bar_is_preset_owned_hides_on_scroll_for_standard_and_keeps_header_favicons() {
        assertEquals("top", appearance.feedBarMode)
        assertTrue(appearance.isFeedBarSticky)

        // Legacy sd_sticky=off migrates cleanly to sd_bar=off when sd_bar is unset.
        values.clear()
        values["sd_sticky"] = "off"
        assertEquals("off", appearance.feedBarMode)
        assertFalse(appearance.isFeedBarSticky)
        assertTrue("NB-sd-sticky-off" in appearance.storyBodyClasses().split(" "))
        values.clear()

        val expectedModes =
            mapOf(
                "standard" to "top", "reader" to "scroll", "byline" to "scroll", "quiet" to "scroll",
                "terminal" to "top", "gazette" to "scroll", "section" to "top", "margin" to "scroll",
                "dateline" to "top", "dossier" to "scroll", "tinted" to "top", "poster" to "scroll",
                "spine" to "top", "cover" to "scroll", "card" to "top", "splithero" to "scroll", "overlap" to "scroll",
            )
        ReaderAppearance.presets(ReaderAppearanceArea.DETAIL).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.DETAIL)
            assertEquals("style ${style.name} default sd_bar", expectedModes[style.name], appearance.feedBarMode)
            assertTrue("style ${style.name} must enable sd_bar_icon", appearance.feedBarShowsIcon)
            assertFalse("selecting ${style.name} must not mark modified", appearance.isModified(ReaderAppearanceArea.DETAIL))
        }

        // Every StoryHeaderLayout keeps its site favicon visible in the header.
        StoryHeaderLayout.entries.forEach { layout ->
            assertTrue("layout ${layout.name} must show site icon", layout.showsSiteIcon)
        }

        // Standard: Classic gradient vs Flat band variants.
        appearance.applyStyle("standard", ReaderAppearanceArea.DETAIL, "band")
        assertEquals("tall", appearance.feedBarSize)
        assertTrue(appearance.feedBarShowsDate)
        appearance.applyVariant("default", ReaderAppearanceArea.DETAIL)
        assertEquals("slim", appearance.feedBarSize)
        assertFalse(appearance.feedBarShowsDate)

        // Standard coerces On scroll -> Top and omits On scroll from the Sticky track.
        appearance.set("sd_bar", "scroll")
        assertEquals("top", appearance.feedBarMode)
        val standardBarGroup = appearance.groups(ReaderAppearanceArea.DETAIL).first { it.title == R.string.reader_style_group_feed_bar }
        val standardStickyOptions = standardBarGroup.settings.first { it.key == "sd_bar" }.options.map { it.value }
        assertEquals(listOf("off", "top"), standardStickyOptions)

        // Non-Standard styles collapse Color/Height/Show when Sticky is Off; Standard keeps them (hiding Story title).
        appearance.applyStyle("gazette", ReaderAppearanceArea.DETAIL)
        appearance.set("sd_bar", "off")
        val gazetteOffBar = appearance.groups(ReaderAppearanceArea.DETAIL).first { it.title == R.string.reader_style_group_feed_bar }
        assertEquals(listOf("sd_bar"), gazetteOffBar.settings.map { it.key })

        appearance.applyStyle("standard", ReaderAppearanceArea.DETAIL, "default")
        appearance.set("sd_bar", "off")
        val standardOffBar = appearance.groups(ReaderAppearanceArea.DETAIL).first { it.title == R.string.reader_style_group_feed_bar }
        assertEquals(listOf("sd_bar", "sd_bar_color", "sd_bar_size", "sd_bar_show"), standardOffBar.settings.map { it.key })
        val showKeys = standardOffBar.settings.first { it.key == "sd_bar_show" }.options.map { it.value }
        assertFalse("sd_bar_title" in showKeys)

        // Scoped preset switching unpins sd_bar* so every preset adopts its own Feed bar options.
        ReaderAppearance.setActiveScope(
            ReaderAppearanceScope("river:Hardware", "Hardware", ReaderAppearanceScope.KIND_FOLDER, "#4C73D6"),
        )
        try {
            appearance.applyStyle("gazette", ReaderAppearanceArea.DETAIL)
            assertEquals("scroll", appearance.feedBarMode)
            assertEquals("soft", appearance.feedBarColor)
            appearance.set("sd_bar_color", "dark")
            assertEquals("dark", appearance.feedBarColor)
            appearance.applyStyle("overlap", ReaderAppearanceArea.DETAIL)
            assertEquals("rich", appearance.feedBarColor)
            assertEquals("scroll", appearance.feedBarMode)
            appearance.applyStyle("standard", ReaderAppearanceArea.DETAIL)
            assertEquals("top", appearance.feedBarMode)
            assertEquals("rich", appearance.feedBarColor)
            assertEquals("slim", appearance.feedBarSize)
        } finally {
            ReaderAppearance.setActiveScope(null)
        }
    }

    @Test
    fun test_detail_tint_control_defaults_and_body_classes() {
        val detailGroups = appearance.groups(ReaderAppearanceArea.DETAIL)
        assertEquals(
            listOf(
                R.string.reader_style_customize_header,
                R.string.reader_style_customize_story,
                R.string.reader_style_group_feed_bar,
                R.string.reader_style_group_actions,
            ),
            detailGroups.map { it.title },
        )
        val headerKeys = detailGroups[0].settings.map { it.key }
        assertEquals(listOf("sd_show", "sd_tags_tier", "sd_tweight", "sd_spacing", "sd_tint"), headerKeys)
        assertEquals(
            listOf("sd_date", "sd_author"),
            detailGroups[0].settings.first { it.key == "sd_show" }.options.map { it.value },
        )
        assertEquals(R.string.reader_style_header_pad, detailGroups[0].settings.first { it.key == "sd_spacing" }.title)
        val storyKeys = detailGroups[1].settings.map { it.key }
        assertEquals(
            listOf(ReaderAppearance.READING_TEXT_SIZE, ReaderAppearance.STORY_LINE_SPACING, ReaderAppearance.READING_FONT, "sd_story_show"),
            storyKeys,
        )
        assertEquals(
            listOf("sd_lede"),
            detailGroups[1].settings.first { it.key == "sd_story_show" }.options.map { it.value },
        )
        val tintOptions = detailGroups[0].settings.first { it.key == "sd_tint" }.options.map { it.value }
        assertEquals(listOf("none", "light", "dark"), tintOptions)

        val expectedDefaults =
            mapOf(
                "tinted" to "light",
                "spine" to "light",
                "poster" to "dark",
                "terminal" to "dark",
                "standard" to "none",
                "reader" to "none",
                "gazette" to "none",
                "section" to "none",
                "margin" to "none",
                "dateline" to "none",
                "dossier" to "none",
                "cover" to "none",
                "card" to "none",
                "splithero" to "none",
                "overlap" to "none",
            )
        expectedDefaults.forEach { (style, expected) ->
            appearance.applyStyle(style, ReaderAppearanceArea.DETAIL)
            assertEquals("$style default sd_tint", expected, appearance.value("sd_tint"))
            assertTrue("NB-sd-tint-$expected" in appearance.storyBodyClasses().split(" "))
        }

        // Switching tint marks Modified without losing the active Style, and Reset restores it.
        appearance.applyStyle("dateline", ReaderAppearanceArea.DETAIL)
        assertFalse(appearance.isModified(ReaderAppearanceArea.DETAIL))
        appearance.set("sd_tint", "dark")
        assertEquals("dateline", appearance.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertTrue(appearance.isModified(ReaderAppearanceArea.DETAIL))
        assertTrue("NB-sd-tint-dark" in appearance.storyBodyClasses().split(" "))
        appearance.resetStyle(ReaderAppearanceArea.DETAIL)
        assertEquals("none", appearance.value("sd_tint"))
        assertFalse(appearance.isModified(ReaderAppearanceArea.DETAIL))

        // Pre-upgrade readers who already saved Poster/Night/Tinted/Spine/Terminal without sd_tint keep their header color.
        mapOf(
            "poster" to "dark",
            "night" to "dark",
            "terminal" to "dark",
            "tinted" to "light",
            "spine" to "light",
            "gazette" to "none",
        ).forEach { (savedHeader, expectedTint) ->
            values.remove("sd_tint")
            values.remove("sd_variant")
            values["sd_header"] = savedHeader
            assertEquals("unset sd_tint for $savedHeader", expectedTint, appearance.value("sd_tint"))
            assertTrue("NB-sd-tint-$expectedTint" in appearance.storyBodyClasses().split(" "))
        }
        // Explicit "none" overrides the style default.
        values["sd_header"] = "poster"
        appearance.set("sd_tint", "none")
        assertEquals("none", appearance.value("sd_tint"))
    }

    @Test
    fun test_standard_variants_switch_feed_bars_and_every_title_style_keeps_favicons() {
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES, "default")
        assertEquals("inset", appearance.value("st_bar"))
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES, "full-bar")
        assertEquals("bar", appearance.value("st_bar"))
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES, "two-tone")
        assertEquals("two-tone", appearance.value("st_bar"))

        // Every story title style either draws an emblem favicon or shows the site favicon in its byline/kicker.
        assertFalse(StoryRowLayout.BLOCK.effectiveShowsSiteIcon("default"))
        assertTrue(StoryRowLayout.BLOCK.effectiveShowsSiteIcon("slim-stripe"))
        assertTrue(StoryRowLayout.GAZETTE.effectiveShowsSiteIcon("front-page"))
        for (layout in StoryRowLayout.entries) {
            if (!layout.showsEmblem) {
                assertTrue("${layout.name} must keep site favicon visible", layout.effectiveShowsSiteIcon("default"))
            }
        }
    }

    @Test
    fun test_semibold_removed_and_detail_font_preserved_across_styles() {
        val weightKeys = setOf("fl_sweight", "st_title", "sm_title", "sg_title", "sd_tweight")
        for (area in ReaderAppearanceArea.entries) {
            appearance
                .groups(area)
                .flatMap { it.settings }
                .filter { it.key in weightKeys }
                .forEach { setting ->
                    assertEquals(
                        "$area.${setting.key} must only offer Regular, Medium, Bold",
                        listOf("regular", "medium", "bold"),
                        setting.options.map { it.value },
                    )
                }
        }

        // Legacy saved "semibold" normalizes cleanly to "bold".
        for (key in weightKeys) {
            values[key] = "semibold"
            assertEquals("$key must normalize legacy semibold to bold", "bold", appearance.value(key))
        }

        // Story Detail Customize Story group includes Text size, Line space, Font (all 8 Android reading fonts),
        // and Larger lede; changing Text size, Line space, or Font does not mark Modified and survives style switches.
        val storyGroup =
            appearance
                .groups(ReaderAppearanceArea.DETAIL)
                .first { it.title == R.string.reader_style_customize_story }
        val textSizeSetting = storyGroup.settings.firstOrNull { it.key == ReaderAppearance.READING_TEXT_SIZE }
        assertEquals(listOf("xs", "s", "m", "l", "xl", "xxl"), textSizeSetting?.options?.map { it.value })
        val lineSpaceSetting = storyGroup.settings.firstOrNull { it.key == ReaderAppearance.STORY_LINE_SPACING }
        assertEquals(listOf("xs", "s", "m", "l", "xl"), lineSpaceSetting?.options?.map { it.value })
        val fontSetting = storyGroup.settings.firstOrNull { it.key == ReaderAppearance.READING_FONT }
        assertNotNull("Story Detail Customize Story group must include Font", fontSetting)
        assertEquals(
            listOf("DEFAULT", "GOTHAM_NARROW", "CHRONICLE", "NOTO_SANS", "NOTO_SERIF", "OPEN_SANS_CONDENSED", "ROBOTO", "ANONYMOUS_PRO"),
            fontSetting!!.options.map { it.value },
        )

        appearance.applyStyle("standard", ReaderAppearanceArea.DETAIL)
        assertFalse(appearance.isModified(ReaderAppearanceArea.DETAIL))
        appearance.set(ReaderAppearance.READING_FONT, "CHRONICLE")
        appearance.set(ReaderAppearance.READING_TEXT_SIZE, "xl")
        appearance.set(ReaderAppearance.STORY_LINE_SPACING, "l")
        assertEquals("CHRONICLE", appearance.value(ReaderAppearance.READING_FONT))
        assertEquals("xl", appearance.value(ReaderAppearance.READING_TEXT_SIZE))
        assertEquals("l", appearance.value(ReaderAppearance.STORY_LINE_SPACING))
        assertTrue(appearance.storyBodyClasses().split(' ').contains("NB-sd-line-spacing-l"))
        assertFalse("Changing Font, Text size, or Line space must not mark Style as modified", appearance.isModified(ReaderAppearanceArea.DETAIL))

        appearance.applyStyle("gazette", ReaderAppearanceArea.DETAIL)
        assertEquals("CHRONICLE", appearance.value(ReaderAppearance.READING_FONT))
        assertEquals("xl", appearance.value(ReaderAppearance.READING_TEXT_SIZE))
        assertEquals("l", appearance.value(ReaderAppearance.STORY_LINE_SPACING))
        assertFalse(appearance.isModified(ReaderAppearanceArea.DETAIL))
    }

    @Test
    fun test_feed_list_folder_icons_default_on_every_preset_except_terminal_and_toggle_cleanly() {
        val expectedShowKeys = listOf("fl_favicons", "fl_foldericons", "fl_lines")
        val instanceShowKeys =
            appearance
                .groups(ReaderAppearanceArea.FEEDS)
                .first()
                .settings
                .first { it.key == "fl_show" }
                .options
                .map { it.value }
        val staticShowKeys =
            ReaderAppearance
                .groups(ReaderAppearanceArea.FEEDS)
                .first()
                .settings
                .first { it.key == "fl_show" }
                .options
                .map { it.value }
        assertEquals(expectedShowKeys, instanceShowKeys)
        assertEquals(expectedShowKeys, staticShowKeys)
        assertEquals(R.drawable.ic_reader_style_folder, ReaderStyleIcons.toggle("fl_foldericons"))

        // Every feed preset defaults fl_foldericons to "on" except terminal ("off").
        ReaderAppearance.presets(ReaderAppearanceArea.FEEDS).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.FEEDS)
            val expected = if (style.name == "terminal") "off" else "on"
            assertEquals("${style.name} default fl_foldericons", expected, appearance.value("fl_foldericons"))
            assertFalse("${style.name} should start unmodified", appearance.isModified(ReaderAppearanceArea.FEEDS))
        }

        // Terminal lets the reader turn both folder icons and favicons ON, marks modified, and resets cleanly.
        appearance.applyStyle("terminal", ReaderAppearanceArea.FEEDS)
        assertEquals("off", appearance.value("fl_foldericons"))
        assertEquals("off", appearance.value("fl_favicons"))

        appearance.set("fl_foldericons", "on")
        appearance.set("fl_favicons", "on")
        assertEquals("terminal", appearance.currentStyle(ReaderAppearanceArea.FEEDS).name)
        assertEquals("on", appearance.value("fl_foldericons"))
        assertEquals("on", appearance.value("fl_favicons"))
        assertTrue(appearance.isModified(ReaderAppearanceArea.FEEDS))

        appearance.resetStyle(ReaderAppearanceArea.FEEDS)
        assertEquals("off", appearance.value("fl_foldericons"))
        assertEquals("off", appearance.value("fl_favicons"))
        assertFalse(appearance.isModified(ReaderAppearanceArea.FEEDS))

        // Switching away from terminal restores folder icons to "on".
        appearance.applyStyle("ledger", ReaderAppearanceArea.FEEDS)
        assertEquals("on", appearance.value("fl_foldericons"))

        // Pre-upgrade Terminal users without a stored fl_foldericons key keep folder icons off and unmodified.
        appearance.applyStyle("terminal", ReaderAppearanceArea.FEEDS)
        values.remove("fl_foldericons")
        assertEquals("off", appearance.value("fl_foldericons"))
        assertFalse("Unset fl_foldericons on terminal must not mark Modified", appearance.isModified(ReaderAppearanceArea.FEEDS))
        appearance.set("fl_foldericons", "on")
        assertEquals("on", appearance.value("fl_foldericons"))
        assertTrue(appearance.isModified(ReaderAppearanceArea.FEEDS))
    }

    @Test
    fun test_story_title_show_rows_expose_site_icon_everywhere_and_site_name_only_in_rivers() {
        val cases =
            listOf(
                Triple(ReaderAppearanceArea.TITLES, "st_siteicon", "st_site"),
                Triple(ReaderAppearanceArea.MAGAZINE, "sm_siteicon", "sm_site"),
                Triple(ReaderAppearanceArea.GRID, "sg_siteicon", "sg_site"),
            )
        for ((area, iconKey, nameKey) in cases) {
            assertEquals(R.drawable.ic_reader_style_favicon, ReaderStyleIcons.toggle(iconKey))
            assertNotEquals(0, ReaderStyleIcons.toggle(nameKey))
            assertNotEquals(ReaderStyleIcons.toggle(iconKey), ReaderStyleIcons.toggle(nameKey))

            val staticShow =
                ReaderAppearance.groups(area).first().settings.first { it.isShowRow }.options
            assertEquals(iconKey, staticShow[0].value)
            assertEquals(R.string.reader_style_site_icon, staticShow[0].title)
            assertEquals(nameKey, staticShow[1].value)
            assertEquals(R.string.reader_style_site_name, staticShow[1].title)

            val riverShow =
                appearance.groups(area, singleFeed = false).first().settings.first { it.isShowRow }.options.map { it.value }
            assertTrue("$area river must include $iconKey", iconKey in riverShow)
            assertTrue("$area river must include $nameKey", nameKey in riverShow)

            val singleShow =
                appearance.groups(area, singleFeed = true).first().settings.first { it.isShowRow }.options.map { it.value }
            assertTrue("$area single-feed must include $iconKey", iconKey in singleShow)
            assertFalse("$area single-feed must omit $nameKey", nameKey in singleShow)
        }

        // Timeline and Block also omit Site name in single-feed while keeping Site icon.
        for (styleName in listOf("timeline", "block")) {
            appearance.applyStyle(styleName, ReaderAppearanceArea.TITLES)
            val singleShow =
                appearance.groups(ReaderAppearanceArea.TITLES, singleFeed = true).first().settings.first { it.isShowRow }.options.map { it.value }
            assertTrue("$styleName single-feed must expose st_siteicon", "st_siteicon" in singleShow)
            assertFalse("$styleName single-feed must omit st_site", "st_site" in singleShow)
        }
    }

    @Test
    fun test_site_icon_and_site_name_preset_defaults_and_unset_upgrade_fallbacks() {
        val iconOnlyList = setOf("wire", "block", "timeline")
        ReaderAppearance.presets(ReaderAppearanceArea.TITLES).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.TITLES)
            assertEquals("${style.name} st_siteicon", "on", appearance.value("st_siteicon"))
            val expectedName = if (style.name in iconOnlyList) "off" else "on"
            assertEquals("${style.name} st_site", expectedName, appearance.value("st_site"))
            assertFalse("${style.name} should start unmodified", appearance.isModified(ReaderAppearanceArea.TITLES))
        }

        val iconOnlyGrid = setOf("cover", "borderless")
        ReaderAppearance.presets(ReaderAppearanceArea.GRID).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.GRID)
            assertEquals("${style.name} sg_siteicon", "on", appearance.value("sg_siteicon"))
            val expectedName = if (style.name in iconOnlyGrid) "off" else "on"
            assertEquals("${style.name} sg_site", expectedName, appearance.value("sg_site"))
            assertFalse("${style.name} should start unmodified", appearance.isModified(ReaderAppearanceArea.GRID))
        }

        ReaderAppearance.presets(ReaderAppearanceArea.MAGAZINE).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.MAGAZINE)
            assertEquals("${style.name} sm_siteicon", "on", appearance.value("sm_siteicon"))
            assertEquals("${style.name} sm_site", "on", appearance.value("sm_site"))
            assertFalse("${style.name} should start unmodified", appearance.isModified(ReaderAppearanceArea.MAGAZINE))
        }

        // Toggling Site icon and Site name independently marks Modified and Reset restores the preset baseline.
        appearance.applyStyle("wire", ReaderAppearanceArea.TITLES)
        appearance.set("st_site", "on")
        assertEquals("on", appearance.value("st_site"))
        assertEquals("on", appearance.value("st_siteicon"))
        assertTrue(appearance.isModified(ReaderAppearanceArea.TITLES))
        appearance.set("st_siteicon", "off")
        assertEquals("off", appearance.value("st_siteicon"))
        appearance.resetStyle(ReaderAppearanceArea.TITLES)
        assertEquals("on", appearance.value("st_siteicon"))
        assertEquals("off", appearance.value("st_site"))
        assertFalse(appearance.isModified(ReaderAppearanceArea.TITLES))

        // Pre-upgrade users whose prefs omit st_site/sg_site inherit icon-only preset defaults without showing Modified.
        for (savedRow in listOf("wire", "block", "timeline", "minimal")) {
            appearance.applyStyle(savedRow, ReaderAppearanceArea.TITLES)
            values.remove("st_site")
            values["st_row"] = savedRow
            assertEquals("unset st_site on $savedRow", "off", appearance.value("st_site"))
            assertFalse("unset st_site on $savedRow must not mark Modified", appearance.isModified(ReaderAppearanceArea.TITLES))
        }
        values["st_row"] = "wire"
        appearance.set("st_site", "on")
        assertEquals("on", appearance.value("st_site"))

        for (savedCard in listOf("cover", "borderless")) {
            appearance.applyStyle(savedCard, ReaderAppearanceArea.GRID)
            values.remove("sg_site")
            values["sg_card"] = savedCard
            assertEquals("unset sg_site on $savedCard", "off", appearance.value("sg_site"))
            assertFalse("unset sg_site on $savedCard must not mark Modified", appearance.isModified(ReaderAppearanceArea.GRID))
        }
        values["sg_card"] = "cover"
        appearance.set("sg_site", "on")
        assertEquals("on", appearance.value("sg_site"))

        // Standard list/grid still fall back to "on" when unset.
        values.remove("st_site")
        values["st_row"] = "standard"
        assertEquals("on", appearance.value("st_site"))
        values.remove("sg_site")
        values["sg_card"] = "standard"
        assertEquals("on", appearance.value("sg_site"))

        // Pre-split readers who turned Site off keep site icons off while *_siteicon is unset,
        // while toggling Site name off via set() pins *_siteicon so site icons stay on.
        for ((siteKey, iconKey) in listOf("st_site" to "st_siteicon", "sm_site" to "sm_siteicon", "sg_site" to "sg_siteicon")) {
            values.remove(iconKey)
            values.remove(siteKey)
            appearance.set(siteKey, "off")
            assertEquals("off", appearance.value(siteKey))
            assertEquals("Toggling $siteKey off must keep $iconKey on", "on", appearance.value(iconKey))

            values.remove(iconKey)
            values[siteKey] = "off"
            assertEquals("$iconKey must inherit legacy $siteKey=off when unset", "off", appearance.value(iconKey))
            values[iconKey] = "on"
            assertEquals("explicit $iconKey=on must override $siteKey=off", "on", appearance.value(iconKey))
        }
    }

    @Test
    fun test_read_stories_default_to_dim_and_use_linear_five_step_labels() {
        // Untouched defaults across List, Magazine, and Grid are all "dim".
        assertEquals("dim", appearance.value("st_read"))
        assertEquals("dim", appearance.value("sm_read"))
        assertEquals("dim", appearance.value("sg_read"))

        // Resolve string labels from reader_style.xml so label text regressions are caught.
        val document = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(File("src/main/res/values/reader_style.xml"))
        val nodes = document.getElementsByTagName("string")
        val xmlStrings = (0 until nodes.length).map { nodes.item(it) as Element }.associate { it.getAttribute("name") to it.textContent }
        val resNames = R.string::class.java.fields.associate { it.getInt(null) to it.name }

        val expectedValues = listOf("weight", "soft", "fade", "dim", "ghost")
        val expectedLabels = listOf("Full", "Muted", "Faded", "Dim", "Ghost")
        val expectedOpacities = listOf(0.88f, 0.68f, 0.48f, 0.30f, 0.12f)
        assertEquals(expectedOpacities, expectedValues.map { ReaderTextStyle.readOpacity(it, isRead = true) })
        assertEquals(1.0f, ReaderTextStyle.readOpacity("dim", isRead = false), 0.0001f)
        for ((area, key) in listOf(
            ReaderAppearanceArea.TITLES to "st_read",
            ReaderAppearanceArea.MAGAZINE to "sm_read",
            ReaderAppearanceArea.GRID to "sg_read",
        )) {
            val instanceSetting = appearance.groups(area).flatMap { it.settings }.first { it.key == key }
            val staticSetting = ReaderAppearance.groups(area).flatMap { it.settings }.first { it.key == key }
            for (setting in listOf(instanceSetting, staticSetting)) {
                assertEquals("$area.$key option values", expectedValues, setting.options.map { it.value })
                val labels = setting.options.map { xmlStrings.getValue(resNames.getValue(it.title)) }
                assertEquals("$area.$key option labels", expectedLabels, labels)
            }
            assertEquals("$area.$key default dot", "dim", instanceSetting.defaultOptionValue)
        }

        // Every preset across List, Magazine, and Grid (including Wire and Quiet) defaults to "dim", never "weight" or "soft".
        ReaderAppearance.presets(ReaderAppearanceArea.TITLES).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.TITLES)
            assertEquals("TITLES/${style.name} st_read", "dim", appearance.value("st_read"))
            assertNotEquals("weight", style.values["st_read"])
            assertNotEquals("soft", style.values["st_read"])
            assertFalse("TITLES/${style.name} unmodified", appearance.isModified(ReaderAppearanceArea.TITLES))
        }
        ReaderAppearance.presets(ReaderAppearanceArea.MAGAZINE).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.MAGAZINE)
            assertEquals("MAGAZINE/${style.name} sm_read", "dim", appearance.value("sm_read"))
            assertNotEquals("weight", style.values["sm_read"])
            assertNotEquals("soft", style.values["sm_read"])
            assertFalse("MAGAZINE/${style.name} unmodified", appearance.isModified(ReaderAppearanceArea.MAGAZINE))
        }
        ReaderAppearance.presets(ReaderAppearanceArea.GRID).forEach { style ->
            appearance.applyStyle(style.name, ReaderAppearanceArea.GRID)
            assertEquals("GRID/${style.name} sg_read", "dim", appearance.value("sg_read"))
            assertNotEquals("weight", style.values["sg_read"])
            assertNotEquals("soft", style.values["sg_read"])
            assertFalse("GRID/${style.name} unmodified", appearance.isModified(ReaderAppearanceArea.GRID))
        }
    }

    @Test
    fun test_auto_override_on_style_and_variant_picks_and_auto_clear_back_to_global() {
        val savedCalls = mutableListOf<List<String>>()
        val clearedCalls = mutableListOf<Pair<String, ReaderAppearanceArea>>()
        val sync =
            object : ReaderAppearance.StyleOverrideSync {
                override fun onSaveStyleOverride(
                    feedId: String,
                    area: ReaderAppearanceArea,
                    styleName: String,
                    variantId: String,
                ) {
                    savedCalls += listOf(feedId, area.name, styleName, variantId)
                }

                override fun onClearStyleOverride(
                    feedId: String,
                    area: ReaderAppearanceArea,
                ) {
                    clearedCalls += feedId to area
                }
            }
        val scoped = ReaderAppearance(preferences, sync)
        val feed42 = ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED, "#E2127A")
        val cooking = ReaderAppearanceScope("river:Cooking", "Cooking", ReaderAppearanceScope.KIND_FOLDER)
        val feed99 = ReaderAppearanceScope("99", "Daring Fireball", ReaderAppearanceScope.KIND_FEED)

        // Start globally on Standard across all areas (unscoped edits global prefs directly).
        ReaderAppearanceArea.entries.forEach { scoped.applyStyle("standard", it) }

        // Scoped on Feed 42: picking any non-global Style or Variant automatically saves an override
        // across all 4 overridable areas without mutating global prefs, while FEEDS stays global.
        ReaderAppearance.setActiveScope(feed42)

        scoped.applyStyle("mail", ReaderAppearanceArea.FEEDS)
        assertFalse("FEEDS must never create a per-feed override", scoped.hasStyleOverride(ReaderAppearanceArea.FEEDS))
        assertEquals("mail", scoped.globalStyle(ReaderAppearanceArea.FEEDS).name)

        scoped.applyStyle("wire", ReaderAppearanceArea.TITLES, "titles-only")
        scoped.applyStyle("broadsheet", ReaderAppearanceArea.MAGAZINE)
        scoped.applyVariant("sunday", ReaderAppearanceArea.MAGAZINE)
        scoped.applyStyle("cover", ReaderAppearanceArea.GRID)
        scoped.applyVariant("duotone", ReaderAppearanceArea.GRID)
        scoped.applyStyle("poster", ReaderAppearanceArea.DETAIL)
        scoped.applyVariant("night", ReaderAppearanceArea.DETAIL)

        // Feed 42 sees all 4 overrides and their variants, while global stays Standard.
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.TITLES))
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.MAGAZINE))
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.GRID))
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.DETAIL))
        assertEquals("wire", scoped.currentStyle(ReaderAppearanceArea.TITLES).name)
        assertEquals("titles-only", scoped.currentVariant(ReaderAppearanceArea.TITLES).id)
        assertEquals("broadsheet", scoped.currentStyle(ReaderAppearanceArea.MAGAZINE).name)
        assertEquals("sunday", scoped.currentVariant(ReaderAppearanceArea.MAGAZINE).id)
        assertEquals("cover", scoped.currentStyle(ReaderAppearanceArea.GRID).name)
        assertEquals("duotone", scoped.currentVariant(ReaderAppearanceArea.GRID).id)
        assertEquals("poster", scoped.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("night", scoped.currentVariant(ReaderAppearanceArea.DETAIL).id)
        assertEquals("wire", scoped.value("st_row"))
        assertEquals("titles-only", scoped.value("st_variant"))
        assertEquals("broadsheet", scoped.value("sm_layout"))
        assertEquals("sunday", scoped.value("sm_variant"))
        assertEquals("cover", scoped.value("sg_card"))
        assertEquals("duotone", scoped.value("sg_variant"))
        assertEquals("poster", scoped.value("sd_header"))
        assertEquals("night", scoped.value("sd_variant"))

        // Folder Cooking gets its own independent override via applyVariant alone without touching Feed 42 or global.
        ReaderAppearance.setActiveScope(cooking)
        assertFalse(scoped.hasStyleOverride(ReaderAppearanceArea.TITLES))
        scoped.applyVariant("full-bar", ReaderAppearanceArea.TITLES)
        assertTrue("Picking a non-global variant must auto-override", scoped.hasStyleOverride(ReaderAppearanceArea.TITLES))
        assertEquals("standard", scoped.currentStyle(ReaderAppearanceArea.TITLES).name)
        assertEquals("full-bar", scoped.currentVariant(ReaderAppearanceArea.TITLES).id)
        assertEquals("default", scoped.globalVariant(ReaderAppearanceArea.TITLES).id)

        // Switching the variant back to global ("default") automatically clears the override!
        scoped.applyVariant("default", ReaderAppearanceArea.TITLES)
        assertFalse(
            "Returning to global (style, variant) via applyVariant must auto-clear override",
            scoped.hasStyleOverride(ReaderAppearanceArea.TITLES),
        )
        assertTrue(clearedCalls.contains("river:Cooking" to ReaderAppearanceArea.TITLES))

        // Cooking Detail override stays isolated from Feed 42 and global.
        scoped.applyStyle("tinted", ReaderAppearanceArea.DETAIL)
        assertEquals("tinted", scoped.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("light", scoped.value("sd_tint"))

        // Untouched Feed 99 still inherits global Standard cleanly.
        ReaderAppearance.setActiveScope(feed99)
        for (area in listOf(ReaderAppearanceArea.TITLES, ReaderAppearanceArea.MAGAZINE, ReaderAppearanceArea.GRID, ReaderAppearanceArea.DETAIL)) {
            assertFalse("$area should have no override on feed 99", scoped.hasStyleOverride(area))
            assertEquals("standard", scoped.currentStyle(area).name)
            assertEquals("standard", scoped.globalStyle(area).name)
            assertEquals("default", scoped.globalVariant(area).id)
        }
        assertEquals("none", scoped.value("sd_tint"))

        // Sync callback fired for each auto-override style/variant change.
        assertTrue(savedCalls.contains(listOf("42", "TITLES", "wire", "titles-only")))
        assertTrue(savedCalls.contains(listOf("42", "MAGAZINE", "broadsheet", "sunday")))
        assertTrue(savedCalls.contains(listOf("42", "GRID", "cover", "duotone")))
        assertTrue(savedCalls.contains(listOf("42", "DETAIL", "poster", "night")))
        assertTrue(savedCalls.contains(listOf("river:Cooking", "TITLES", "standard", "full-bar")))
        assertTrue(savedCalls.contains(listOf("river:Cooking", "DETAIL", "tinted", "default")))

        // Picking back the global (style, variant) on Feed 42 via applyStyle auto-clears the override!
        ReaderAppearance.setActiveScope(feed42)
        scoped.applyStyle("standard", ReaderAppearanceArea.DETAIL)
        assertFalse(
            "Returning to global style+variant via applyStyle must auto-clear",
            scoped.hasStyleOverride(ReaderAppearanceArea.DETAIL),
        )
        assertEquals("standard", scoped.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("none", scoped.value("sd_tint"))
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.GRID))
        assertEquals("cover", scoped.currentStyle(ReaderAppearanceArea.GRID).name)
        assertTrue(clearedCalls.contains("42" to ReaderAppearanceArea.DETAIL))

        // When global uses a non-default variant, applyStyle with default variant overrides, and applyVariant matching global clears.
        scoped.applyGlobalStyle("standard", ReaderAppearanceArea.TITLES, "full-bar")
        assertEquals("standard", scoped.globalStyle(ReaderAppearanceArea.TITLES).name)
        assertEquals("full-bar", scoped.globalVariant(ReaderAppearanceArea.TITLES).id)
        scoped.applyStyle("standard", ReaderAppearanceArea.TITLES)
        assertTrue("default variant differs from global full-bar", scoped.hasStyleOverride(ReaderAppearanceArea.TITLES))
        assertEquals("default", scoped.currentVariant(ReaderAppearanceArea.TITLES).id)
        scoped.applyVariant("full-bar", ReaderAppearanceArea.TITLES)
        assertFalse("Matching global full-bar must auto-clear", scoped.hasStyleOverride(ReaderAppearanceArea.TITLES))
    }

    @Test
    fun test_promote_style_to_global_default_updates_global_clears_active_override_and_keeps_other_feeds() {
        val clearedCalls = mutableListOf<Pair<String, ReaderAppearanceArea>>()
        val sync =
            object : ReaderAppearance.StyleOverrideSync {
                override fun onSaveStyleOverride(
                    feedId: String,
                    area: ReaderAppearanceArea,
                    styleName: String,
                    variantId: String,
                ) = Unit

                override fun onClearStyleOverride(
                    feedId: String,
                    area: ReaderAppearanceArea,
                ) {
                    clearedCalls += feedId to area
                }
            }
        val scoped = ReaderAppearance(preferences, sync)
        val feed42 = ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED, "#E2127A")
        val cooking = ReaderAppearanceScope("river:Cooking", "Cooking", ReaderAppearanceScope.KIND_FOLDER)
        val feed99 = ReaderAppearanceScope("99", "Daring Fireball", ReaderAppearanceScope.KIND_FEED)

        scoped.applyGlobalStyle("standard", ReaderAppearanceArea.DETAIL)
        scoped.applyGlobalStyle("standard", ReaderAppearanceArea.TITLES)

        // Feed 42 overrides both DETAIL (poster/night + pinned No tint) and TITLES (wire).
        ReaderAppearance.setActiveScope(feed42)
        scoped.applyStyle("poster", ReaderAppearanceArea.DETAIL, "night")
        scoped.set("sd_tint", "none")
        assertEquals("none", scoped.value("sd_tint"))
        scoped.applyStyle("wire", ReaderAppearanceArea.TITLES)

        // Folder Cooking has its own DETAIL override (tinted).
        ReaderAppearance.setActiveScope(cooking)
        scoped.applyStyle("tinted", ReaderAppearanceArea.DETAIL)

        // Promote Feed 42's DETAIL override ("poster" / "night") to global default.
        ReaderAppearance.setActiveScope(feed42)
        val listenerEvents = mutableListOf<String?>()
        val listener = ReaderAppearance.Listener { listenerEvents += it }
        ReaderAppearance.addListener(listener)
        try {
            scoped.promoteStyleToGlobalDefault(ReaderAppearanceArea.DETAIL)
        } finally {
            ReaderAppearance.removeListener(listener)
        }

        // Listener fired once; global DETAIL is now poster/night with its baseline dark tint (pinned keys cleared).
        assertEquals(listOf<String?>(null), listenerEvents)
        assertEquals("poster", scoped.globalStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("night", scoped.globalVariant(ReaderAppearanceArea.DETAIL).id)
        assertEquals("dark", scoped.value("sd_tint"))
        assertFalse(scoped.isModified(ReaderAppearanceArea.DETAIL))

        // Feed 42's DETAIL override is cleared locally and synced, while its TITLES override stays intact.
        assertFalse(scoped.hasStyleOverride(ReaderAppearanceArea.DETAIL))
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.TITLES))
        assertEquals("wire", scoped.currentStyle(ReaderAppearanceArea.TITLES).name)
        assertEquals(listOf("42" to ReaderAppearanceArea.DETAIL), clearedCalls)

        // Untouched Feed 99 now inherits the newly promoted Poster/Night default!
        ReaderAppearance.setActiveScope(feed99)
        assertFalse(scoped.hasStyleOverride(ReaderAppearanceArea.DETAIL))
        assertEquals("poster", scoped.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("night", scoped.currentVariant(ReaderAppearanceArea.DETAIL).id)
        assertEquals("dark", scoped.value("sd_tint"))

        // Folder Cooking's independent DETAIL override ("tinted") remains untouched!
        ReaderAppearance.setActiveScope(cooking)
        assertTrue(scoped.hasStyleOverride(ReaderAppearanceArea.DETAIL))
        assertEquals("tinted", scoped.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("light", scoped.value("sd_tint"))
    }

    @Test
    fun test_scope_accent_color_normalization_and_palette_theme_tokens() {
        assertEquals("#4C73D6", ReaderAppearanceScope("42", "Feed", ReaderAppearanceScope.KIND_FEED).resolvedAccentColorHex())
        assertEquals("#4C73D6", ReaderAppearanceScope("river:Tech", "Tech", ReaderAppearanceScope.KIND_FOLDER).resolvedAccentColorHex())
        assertEquals(
            "#3B8A66",
            ReaderAppearanceScope("river:", "All Site Stories", ReaderAppearanceScope.KIND_VIEW).resolvedAccentColorHex(),
        )
        assertEquals(
            "#E2127A",
            ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED, "e2127a").resolvedAccentColorHex(),
        )
        assertEquals(
            "#E2127A",
            ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED, "#e2127a").resolvedAccentColorHex(),
        )
        assertEquals("#4C73D6", ReaderAppearanceScope("42", "Bad", ReaderAppearanceScope.KIND_FEED, "null").resolvedAccentColorHex())
        assertEquals(
            "#3B8A66",
            ReaderAppearanceScope("starred", "Saved", ReaderAppearanceScope.KIND_VIEW, "nothex").resolvedAccentColorHex(),
        )

        // All 4 themes supply distinct neutral scope bar tokens and legible accent colors even for extreme hexes.
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val palette = ReaderSheetPalette.colors(theme)
            assertTrue("theme $theme neutral bar must have non-zero alpha", palette.scopeNeutralBarBackground.alpha > 0f)
            assertEquals(if (palette.isDark) 0.16f else 0.11f, palette.scopeOverriddenFillAlpha, 0.001f)
            assertEquals(0.36f, palette.scopeOverriddenBorderAlpha, 0.001f)
            val fromDarkHex = ReaderSheetPalette.scopeAccentColor("#101010", palette.isDark)
            val fromLightHex = ReaderSheetPalette.scopeAccentColor("#F5F5F5", palette.isDark)
            if (palette.isDark) {
                assertTrue("Dark theme must lift near-black feed accent", fromDarkHex.red >= 0.55f)
            } else {
                assertTrue("Light theme must darken near-white feed accent", fromLightHex.red <= 0.55f)
            }
        }
    }

    @Test
    fun test_baseline_delta_tint_and_magazine_image_overrides_and_reset_keep_feed_override() {
        val feed42 = ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED)
        val feed99 = ReaderAppearanceScope("99", "Daring Fireball", ReaderAppearanceScope.KIND_FEED)

        // Global DETAIL is Standard (sd_tint = "none").
        appearance.applyGlobalStyle("standard", ReaderAppearanceArea.DETAIL)
        assertEquals("none", appearance.value("sd_tint"))

        // Auto-override Feed 42 DETAIL to Poster -> automatically inherits Poster's dark tint while global stays none.
        ReaderAppearance.setActiveScope(feed42)
        appearance.applyStyle("poster", ReaderAppearanceArea.DETAIL)
        assertTrue(appearance.hasStyleOverride(ReaderAppearanceArea.DETAIL))
        assertEquals("dark", appearance.value("sd_tint"))
        assertTrue("NB-sd-tint-dark" in appearance.storyBodyClasses().split(" "))
        assertFalse("Fresh overridden Poster must not look Modified", appearance.isModified(ReaderAppearanceArea.DETAIL))

        // Global feed 99 stays unaffected with sd_tint = "none".
        ReaderAppearance.setActiveScope(feed99)
        assertEquals("none", appearance.value("sd_tint"))
        assertTrue("NB-sd-tint-none" in appearance.storyBodyClasses().split(" "))

        // Back on Feed 42: tapping "No tint" ("none") must take immediate effect without sticking on "dark"!
        ReaderAppearance.setActiveScope(feed42)
        appearance.set("sd_tint", "none")
        assertEquals("Tapping No tint on overridden Poster must take immediate effect", "none", appearance.value("sd_tint"))
        assertTrue("NB-sd-tint-none" in appearance.storyBodyClasses().split(" "))
        assertTrue("Diverging from Poster baseline marks Modified", appearance.isModified(ReaderAppearanceArea.DETAIL))

        // Tapping Reset on Feed 42 restores Customize (clears pinned keys) while preserving Feed 42's Poster override!
        appearance.resetStyle(ReaderAppearanceArea.DETAIL)
        assertTrue("Reset must keep the feed's Poster override", appearance.hasStyleOverride(ReaderAppearanceArea.DETAIL))
        assertEquals("poster", appearance.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("dark", appearance.value("sd_tint"))
        assertFalse(appearance.isModified(ReaderAppearanceArea.DETAIL))

        // Global remains cleanly Standard with no tint.
        ReaderAppearance.setActiveScope(feed99)
        assertEquals("standard", appearance.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("none", appearance.value("sd_tint"))

        // Magazine sm_image: auto-overridden Broadsheet uses "top" when global Standard shows image ("right"),
        // hides image when global sm_image_toggle is set to "none", and Quiet: Text only hides image until explicitly shown.
        ReaderAppearance.setActiveScope(feed42)
        appearance.applyGlobalStyle("standard", ReaderAppearanceArea.MAGAZINE)
        appearance.applyStyle("broadsheet", ReaderAppearanceArea.MAGAZINE)
        assertTrue(appearance.hasStyleOverride(ReaderAppearanceArea.MAGAZINE))
        assertEquals("top", appearance.value("sm_image"))
        appearance.set("sm_image_toggle", "none")
        assertEquals("none", appearance.value("sm_image"))
        appearance.resetStyle(ReaderAppearanceArea.MAGAZINE)
        assertEquals("top", appearance.value("sm_image"))

        appearance.applyStyle("quiet", ReaderAppearanceArea.MAGAZINE, "text-only")
        assertEquals("none", appearance.value("sm_image"))
        appearance.set("sm_image_toggle", "show")
        assertEquals("right", appearance.value("sm_image"))
    }

    @Test
    fun test_canonical_view_settings_keys_cover_every_feed_set_type() {
        assertNull(PrefsRepo.viewSettingsKey(null))
        assertEquals("42", PrefsRepo.viewSettingsKey(FeedSet.singleFeed("42")))
        assertEquals("river:Cooking", PrefsRepo.viewSettingsKey(FeedSet.folder("Cooking", setOf("1", "2"))))
        assertEquals("river:Empty", PrefsRepo.viewSettingsKey(FeedSet.folder("Empty", emptySet())))
        assertEquals("river:", PrefsRepo.viewSettingsKey(FeedSet.allFeeds()))
        assertEquals("river:infrequent", PrefsRepo.viewSettingsKey(FeedSet.infrequentFeeds()))
        assertEquals("river:blurblogs", PrefsRepo.viewSettingsKey(FeedSet.allSocialFeeds()))
        assertEquals("river:global", PrefsRepo.viewSettingsKey(FeedSet.globalShared()))
        assertEquals("social:123", PrefsRepo.viewSettingsKey(FeedSet.singleSocialFeed("123", "sam")))
        assertEquals("social:123", PrefsRepo.viewSettingsKey(FeedSet.singleSocialFeed("social:123", "sam")))
        assertEquals("read", PrefsRepo.viewSettingsKey(FeedSet.allRead()))
        assertEquals("starred", PrefsRepo.viewSettingsKey(FeedSet.allSaved()))
        assertEquals("starred:recipes", PrefsRepo.viewSettingsKey(FeedSet.singleSavedTag("recipes")))
        assertEquals("river:daily-briefing", PrefsRepo.viewSettingsKey(FeedSet.dailyBriefing()))
        assertEquals("trending:well_read", PrefsRepo.viewSettingsKey(FeedSet.widelyReadStories()))
        assertEquals("trending:long_reads", PrefsRepo.viewSettingsKey(FeedSet.longReads()))
        assertEquals("trending:good_reads", PrefsRepo.viewSettingsKey(FeedSet.goodReads()))
    }

    @Test
    fun test_sync_view_settings_adopts_backend_json_and_respects_mobile_layout_and_local_edits() {
        val repo = PrefsRepo(preferences, mockk<SyncServiceState>(relaxed = true))
        val feed42 = FeedSet.singleFeed("42")
        val cooking = FeedSet.folder("Cooking", setOf("1", "2"))
        val feed77 = FeedSet.singleFeed("77")
        val feed99 = FeedSet.singleFeed("99")

        // FeedFolderResponse parses user_profile.view_settings into viewSettings for SyncService -> PrefsRepo.syncViewSettings.
        val rawResponse =
            """
            {
              "authenticated": true,
              "folders": [],
              "feeds": {},
              "user_profile": {
                "is_premium": true,
                "premium_expire": 0,
                "preferences": {},
                "view_settings": {
                  "42": {"l": "magazine", "st": "wire", "stv": "titles-only"},
                  "river:Cooking": {"l": "grid", "sg": "cover", "sgv": "duotone", "sd": "poster", "sdv": "night"},
                  "77": {"l": "split"}
                }
              }
            }
            """.trimIndent()
        val parsedResponse = FeedFolderResponse(rawResponse, Gson())
        assertNotNull(parsedResponse.viewSettings)
        assertTrue(repo.syncViewSettings(parsedResponse.viewSettings))

        // Adopted layout overrides + global default fallback.
        assertEquals(StoryListStyle.LIST, repo.getDefaultStoryListStyle())
        assertEquals(StoryListStyle.MAGAZINE, repo.getStoryListStyle(feed42))
        assertTrue(repo.hasStoryListStyleOverride(feed42))
        assertEquals(StoryListStyle.GRID, repo.getStoryListStyle(cooking))
        assertTrue(repo.hasStoryListStyleOverride(cooking))
        assertEquals(StoryListStyle.LIST, repo.getStoryListStyle(feed77))
        assertFalse("split maps to LIST which equals global default LIST", repo.hasStoryListStyleOverride(feed77))
        assertEquals(StoryListStyle.LIST, repo.getStoryListStyle(feed99))
        assertFalse(repo.hasStoryListStyleOverride(feed99))

        // Web mobile_utils.should_save_mobile_layout rule: never clobber desktop "split" with mobile "list".
        assertFalse(repo.shouldSaveMobileLayout("77", StoryListStyle.LIST))
        assertTrue(repo.shouldSaveMobileLayout("77", StoryListStyle.MAGAZINE))
        assertTrue(repo.shouldSaveMobileLayout("42", StoryListStyle.LIST))
        assertFalse(repo.shouldSaveMobileLayout("99", StoryListStyle.LIST))
        assertTrue(repo.shouldSaveMobileLayout("99", StoryListStyle.GRID))

        // Adopted style overrides resolve immediately in ReaderAppearance.
        ReaderAppearance.setActiveScope(ReaderAppearanceScope("river:Cooking", "Cooking", ReaderAppearanceScope.KIND_FOLDER))
        assertEquals("cover", appearance.currentStyle(ReaderAppearanceArea.GRID).name)
        assertEquals("duotone", appearance.currentVariant(ReaderAppearanceArea.GRID).id)
        assertEquals("poster", appearance.currentStyle(ReaderAppearanceArea.DETAIL).name)
        assertEquals("night", appearance.currentVariant(ReaderAppearanceArea.DETAIL).id)
        assertEquals("dark", appearance.value("sd_tint"))

        // "Make default" promotes Magazine to global default and clears Feed 42's override.
        repo.setDefaultStoryListStyle(StoryListStyle.MAGAZINE)
        repo.clearStoryListStyleOverride(feed42)
        assertFalse(repo.hasStoryListStyleOverride(feed42))
        assertEquals(StoryListStyle.MAGAZINE, repo.getStoryListStyle(feed42))
        assertEquals(StoryListStyle.MAGAZINE, repo.getStoryListStyle(feed99))

        // Stale sync with an outdated generation counter does NOT clobber newer local edits.
        val staleGen = repo.currentViewSettingsGeneration()
        repo.markViewSettingsLocalWrite()
        val staleServer = JsonParser.parseString("""{"42": {"l": "grid", "sd": "terminal"}}""").asJsonObject
        assertFalse(repo.syncViewSettings(staleServer, expectedGeneration = staleGen))
        assertEquals(StoryListStyle.MAGAZINE, repo.getStoryListStyle(feed42))

        // Fresh sync where server cleared Cooking's layout override removes local key so Cooking inherits default.
        val clearedServer = JsonParser.parseString("""{"river:Cooking": {"sd": "poster"}}""").asJsonObject
        assertTrue(repo.syncViewSettings(clearedServer))
        assertFalse(repo.hasStoryListStyleOverride(cooking))
        assertEquals(StoryListStyle.MAGAZINE, repo.getStoryListStyle(cooking))
    }

    @Test
    fun test_byline_position_works_on_stacked_wire_and_pullquote_and_hides_on_fixed_or_empty_bylines() {
        fun placeSetting(singleFeed: Boolean = false) =
            appearance
                .groups(ReaderAppearanceArea.TITLES, singleFeed = singleFeed)
                .flatMap { it.settings }
                .firstOrNull { it.key == "st_place" }

        // Standard exposes Byline right under Show with Above, Middle, Below, Split and default dot on Below.
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES)
        val keys =
            appearance
                .groups(ReaderAppearanceArea.TITLES, singleFeed = false)
                .flatMap { it.settings }
                .map { it.key }
        assertEquals("st_place", keys[keys.indexOf("st_show") + 1])
        val standardPlace = placeSetting()
        assertNotNull(standardPlace)
        assertEquals(listOf("above", "between", "below", "split"), standardPlace!!.options.map { it.value })
        assertEquals("below", standardPlace.defaultOptionValue)

        // Standard with preview hidden collapses Middle while keeping Split.
        appearance.set(ReaderAppearance.PREVIEW_TEXT, "title")
        assertEquals(listOf("above", "below", "split"), placeSetting()!!.options.map { it.value })
        appearance.resetStyle(ReaderAppearanceArea.TITLES)

        // Wire and Pull Quote are no longer fixed-place layouts, so StoryRowLayout leaves st_place to the reader.
        assertNull(StoryRowLayout.WIRE.effectivePlace("default"))
        assertNull(StoryRowLayout.WIRE.effectivePlace("titles-only"))
        assertNull(StoryRowLayout.PULLQUOTE.effectivePlace("default"))

        // Wire omits Split and treats any stored "split" value as "below".
        appearance.applyStyle("wire", ReaderAppearanceArea.TITLES, "default")
        val wirePlace = placeSetting()!!
        assertEquals(listOf("above", "between", "below"), wirePlace.options.map { it.value })
        assertEquals("below", wirePlace.selectedValue("split"))
        appearance.set("st_place", "above")
        assertEquals("above", appearance.value("st_place"))
        assertTrue(appearance.isModified(ReaderAppearanceArea.TITLES))
        appearance.resetStyle(ReaderAppearanceArea.TITLES)
        assertEquals("below", appearance.value("st_place"))
        assertFalse(appearance.isModified(ReaderAppearanceArea.TITLES))

        // Wire: Titles only collapses Middle and omits Split (Above / Below).
        appearance.applyVariant("titles-only", ReaderAppearanceArea.TITLES)
        val wireTitlesOnlyPlace = placeSetting()!!
        assertEquals(listOf("above", "below"), wireTitlesOnlyPlace.options.map { it.value })
        assertEquals("below", wireTitlesOnlyPlace.selectedValue("split"))

        // Index defaults to preview=title and st_place=between: collapses Middle, keeps Split, selects Below, and restores between on Below.
        appearance.applyStyle("index", ReaderAppearanceArea.TITLES)
        assertFalse(appearance.isModified(ReaderAppearanceArea.TITLES))
        val indexPlace = placeSetting()!!
        assertEquals(listOf("above", "below", "split"), indexPlace.options.map { it.value })
        assertEquals("below", indexPlace.selectedValue(appearance.value("st_place")))
        assertEquals("below", indexPlace.defaultOptionValue)
        appearance.set("st_place", "split")
        assertEquals("split", appearance.value("st_place"))
        assertEquals("split", indexPlace.selectedValue(appearance.value("st_place")))
        assertTrue(appearance.isModified(ReaderAppearanceArea.TITLES))
        appearance.set("st_place", "below")
        assertEquals("between", appearance.value("st_place"))
        assertFalse("Returning Index to Below with preview hidden must restore unmodified between baseline", appearance.isModified(ReaderAppearanceArea.TITLES))

        // Fixed-geometry layouts hide the Byline position row completely.
        val fixedLayouts =
            listOf(
                "timeline" to "default",
                "dateline" to "default",
                "block" to "default",
                "cover" to "default",
                "duplex" to "default",
                "gazette" to "front-page",
                "card" to "banner",
            )
        for ((styleName, variantId) in fixedLayouts) {
            appearance.applyStyle(styleName, ReaderAppearanceArea.TITLES, variantId)
            assertNotNull("$styleName:$variantId must have a fixed effectivePlace", StoryRowLayout.of(styleName).effectivePlace(variantId))
            assertNull("$styleName:$variantId must hide Byline position", placeSetting())
        }

        // Hiding all visible byline pieces hides Byline position (including single-feed where st_site is not shown).
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES)
        appearance.set("st_siteicon", "off")
        appearance.set("st_author", "off")
        appearance.set("st_time", "off")
        assertNotNull("River with st_site=on still has a movable byline", placeSetting(singleFeed = false))
        assertNull("Single-feed with icon/author/time off has no movable byline", placeSetting(singleFeed = true))
        appearance.set("st_site", "off")
        assertNull("River with all byline parts off hides Byline position", placeSetting(singleFeed = false))

        // st_place is customizable across per-feed style overrides (not trapped in STRUCTURAL_KEYS).
        appearance.applyGlobalStyle("standard", ReaderAppearanceArea.TITLES)
        ReaderAppearance.setActiveScope(ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED))
        appearance.applyStyle("inbox", ReaderAppearanceArea.TITLES)
        assertEquals("above", appearance.value("st_place"))
        appearance.set("st_place", "below")
        assertEquals("below", appearance.value("st_place"))
        appearance.resetStyle(ReaderAppearanceArea.TITLES)
        assertEquals("above", appearance.value("st_place"))
    }

    @Test
    fun test_preview_and_thumbnail_setters_pin_across_per_feed_overrides_so_settings_always_take_effect() {
        appearance.applyGlobalStyle("pullquote", ReaderAppearanceArea.TITLES)
        assertEquals(ThumbnailStyle.OFF, appearance.titleThumbnailStyle)

        // Feed 42 overrides style to Standard (which wants RIGHT_LARGE thumbnails and MEDIUM previews).
        ReaderAppearance.setActiveScope(ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED))
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES)
        assertEquals(ThumbnailStyle.RIGHT_LARGE, appearance.titleThumbnailStyle)
        assertEquals(StoryContentPreviewStyle.MEDIUM, appearance.titlePreviewStyle)

        // Explicitly choosing Off / None via Settings/menu setters pins both keys so thumbnails and previews hide on Feed 42 too.
        appearance.setTitleThumbnailStyle(ThumbnailStyle.OFF)
        appearance.setTitlePreviewStyle(StoryContentPreviewStyle.NONE)
        assertEquals(ThumbnailStyle.OFF, appearance.titleThumbnailStyle)
        assertEquals(StoryContentPreviewStyle.NONE, appearance.titlePreviewStyle)
        assertEquals("none", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
        assertEquals("title", appearance.value(ReaderAppearance.PREVIEW_TEXT))
    }

    @Test
    fun test_byline_order_setting_visibility_defaults_overrides_and_icons() {
        fun titleSettings(singleFeed: Boolean = false) =
            appearance
                .groups(ReaderAppearanceArea.TITLES, singleFeed = singleFeed)
                .flatMap { it.settings }

        fun orderSetting(singleFeed: Boolean = false) =
            titleSettings(singleFeed).firstOrNull { it.key == "st_order" }

        // Default is author-date, included in TITLES preset keys and widget style keys, with icons mapped.
        appearance.applyStyle("standard", ReaderAppearanceArea.TITLES)
        assertEquals("author-date", appearance.value("st_order"))
        assertTrue("st_order" in ReaderAppearance.presetKeys(ReaderAppearanceArea.TITLES))
        assertTrue("st_order" in WidgetStoryRow.STYLE_KEYS)
        assertEquals(R.drawable.ic_reader_style_byline, ReaderStyleIcons.setting("st_order"))
        assertEquals(R.drawable.ic_reader_style_place_split, ReaderStyleIcons.option("st_place", "split"))

        // Placed directly under Byline (st_place) on Standard when both Author and Date are on.
        val keys = titleSettings().map { it.key }
        assertEquals("st_order", keys[keys.indexOf("st_place") + 1])
        val standardOrder = orderSetting()!!
        assertEquals(listOf("author-date", "date-author"), standardOrder.options.map { it.value })
        assertEquals("author-date", standardOrder.defaultOptionValue)

        // Turning off Author or Date hides Order immediately.
        appearance.set("st_author", "off")
        assertNull("Author off must hide Order", orderSetting())
        appearance.set("st_author", "on")
        assertNotNull(orderSetting())
        appearance.set("st_time", "off")
        assertNull("Date off must hide Order", orderSetting())
        appearance.set("st_time", "on")
        assertNotNull(orderSetting())

        // Fixed-place layouts with Author + Date on place Order directly under Show.
        for ((styleName, variantId) in listOf("timeline" to "default", "block" to "default", "gazette" to "front-page")) {
            appearance.applyStyle(styleName, ReaderAppearanceArea.TITLES, variantId)
            val fixedKeys = titleSettings().map { it.key }
            assertFalse("$styleName:$variantId hides st_place", "st_place" in fixedKeys)
            assertEquals("$styleName:$variantId places st_order right under st_show", "st_order", fixedKeys[fixedKeys.indexOf("st_show") + 1])
        }

        // Dateline hides Order even when both Author and Date are on (date lives in the clock column).
        appearance.applyStyle("dateline", ReaderAppearanceArea.TITLES)
        assertTrue(appearance.isOn("st_author") && appearance.isOn("st_time"))
        assertNull("Dateline must hide Order", orderSetting())

        // st_meta == "time" styles (Inbox, Chip) hide Order even after enabling Author (date is right-aligned).
        for (styleName in listOf("inbox", "chip")) {
            appearance.applyStyle(styleName, ReaderAppearanceArea.TITLES)
            appearance.set("st_author", "on")
            assertEquals("time", appearance.value("st_meta"))
            assertNull("$styleName (st_meta=time) must hide Order", orderSetting())
        }

        // st_order is customizable across per-feed style overrides (not trapped in STRUCTURAL_KEYS) and Reset restores author-date.
        appearance.applyGlobalStyle("standard", ReaderAppearanceArea.TITLES)
        val beforeSnapshot = WidgetStoryRow.styleSnapshot(appearance)
        appearance.set("st_order", "date-author")
        assertTrue(appearance.isModified(ReaderAppearanceArea.TITLES))
        assertNotEquals("Widget styleSnapshot must detect st_order change", beforeSnapshot, WidgetStoryRow.styleSnapshot(appearance))

        ReaderAppearance.setActiveScope(ReaderAppearanceScope("42", "The Verge", ReaderAppearanceScope.KIND_FEED))
        appearance.applyStyle("gazette", ReaderAppearanceArea.TITLES)
        assertEquals("Per-feed override must preserve customized st_order", "date-author", appearance.value("st_order"))
        appearance.resetStyle(ReaderAppearanceArea.TITLES)
        assertEquals("Reset must restore st_order to author-date", "author-date", appearance.value("st_order"))
    }

    @Test
    fun test_image_side_switches_left_right_and_legacy_settings_inherit_across_magazine_and_grid() {
        // Legacy Settings choices (NONE preview, OFF thumbnails, COMPACT spacing) inherit cleanly into Magazine and Grid.
        values[PrefConstants.STORIES_SHOW_PREVIEWS_STYLE] = StoryContentPreviewStyle.NONE.name
        values[PrefConstants.STORIES_THUMBNAIL_STYLE] = ThumbnailStyle.OFF.name
        values[PrefConstants.SPACING_STYLE] = SpacingStyle.COMPACT.name

        assertEquals("title", appearance.value("sm_preview"))
        assertEquals("title", appearance.value("sg_preview"))
        assertEquals("none", appearance.value("sm_image"))
        assertEquals("none", appearance.value("sg_aspect"))
        assertEquals("compact", appearance.value("sm_spacing"))
        assertEquals("compact", appearance.value("sg_spacing"))

        // Mutating List preview, image, or feed spacing pins Magazine & Grid inherited values first.
        appearance.set(ReaderAppearance.PREVIEW_TEXT, "medium")
        appearance.set("st_image_tier", "large")
        appearance.set(ReaderAppearance.FEED_SPACING, "airy")
        assertEquals("title", appearance.value("sm_preview"))
        assertEquals("title", appearance.value("sg_preview"))
        assertEquals("none", appearance.value("sm_image"))
        assertEquals("none", appearance.value("sg_aspect"))
        assertEquals("compact", appearance.value("sm_spacing"))
        assertEquals("compact", appearance.value("sg_spacing"))
        assertEquals("large_right", appearance.value(ReaderAppearance.PREVIEW_IMAGE))

        fun sideSetting() =
            appearance
                .groups(ReaderAppearanceArea.TITLES)
                .flatMap { it.settings }
                .firstOrNull { it.key == "st_image_side" }

        // Standard with visible image shows Image side right under Image and preserves size across Left/Right switches.
        val keys = appearance.groups(ReaderAppearanceArea.TITLES).flatMap { it.settings }.map { it.key }
        assertEquals("st_image_side", keys[keys.indexOf("st_image_tier") + 1])
        assertEquals("right", appearance.virtualValue("st_image_side"))
        appearance.set("st_image_side", "left")
        assertEquals("large_left", appearance.value(ReaderAppearance.PREVIEW_IMAGE))
        assertEquals("left", appearance.virtualValue("st_image_side"))

        // Hiding Image hides Image side.
        appearance.set("st_image_tier", "none")
        assertNull("Image=Hide must hide st_image_side", sideSetting())

        // Wire, fixed-frame layouts, Dateline, and Block hide Image side.
        for ((styleName, variantId) in listOf(
            "wire" to "default",
            "timeline" to "default",
            "cover" to "default",
            "duplex" to "default",
            "gazette" to "front-page",
            "card" to "banner",
            "dateline" to "default",
            "block" to "default",
        )) {
            appearance.applyStyle(styleName, ReaderAppearanceArea.TITLES, variantId)
            assertNull("$styleName:$variantId must hide st_image_side", sideSetting())
        }
    }
}
