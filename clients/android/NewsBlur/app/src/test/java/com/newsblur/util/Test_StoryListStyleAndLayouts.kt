package com.newsblur.util

import android.content.SharedPreferences
import com.newsblur.database.StoryCardChrome
import com.newsblur.design.StoryCardPalette
import com.newsblur.preference.PrefsRepo
import com.newsblur.service.SyncServiceState
import com.newsblur.util.PrefConstants.ThemeValue
import io.mockk.every
import io.mockk.mockk
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_StoryListStyleAndLayouts.kt protects legacy StoryListStyle migration (PrefsRepo.kt),
 * responsive Grid column clamping (StoryGridCardLayout.kt), 6-span Magazine row packing
 * (StoryMagazineLayout.kt), and OLED Black card/canvas separation (StoryCardPalette.kt).
 */
class Test_StoryListStyleAndLayouts {
    private fun fakePrefs(initial: Map<String, String> = emptyMap()): Pair<MutableMap<String, String>, SharedPreferences> {
        val store = initial.toMutableMap()
        val editor =
            mockk<SharedPreferences.Editor>(relaxed = true).apply {
                every { putString(any(), any()) } answers {
                    val value = secondArg<String?>()
                    if (value == null) store.remove(firstArg()) else store[firstArg()] = value
                    this@apply
                }
            }
        val prefs =
            mockk<SharedPreferences> {
                every { getString(any(), any()) } answers { store[firstArg()] ?: secondArg() }
                every { contains(any()) } answers { store.containsKey(firstArg()) }
                every { edit() } returns editor
            }
        return store to prefs
    }

    @Test
    fun test_safeValueOf_parses_enum_names_parameter_values_and_invalid_inputs() {
        assertEquals(StoryListStyle.MAGAZINE, StoryListStyle.safeValueOf("MAGAZINE"))
        assertEquals(StoryListStyle.MAGAZINE, StoryListStyle.safeValueOf("magazine"))
        assertEquals(StoryListStyle.GRID, StoryListStyle.safeValueOf("grid"))
        assertEquals(StoryListStyle.GRID_F, StoryListStyle.safeValueOf("grid_f"))
        assertEquals(StoryListStyle.GRID_M, StoryListStyle.safeValueOf("GRID_M"))
        assertEquals(StoryListStyle.GRID_C, StoryListStyle.safeValueOf("grid_c"))
        assertEquals(StoryListStyle.LIST, StoryListStyle.safeValueOf(null))
        assertEquals(StoryListStyle.LIST, StoryListStyle.safeValueOf("unknown_mode"))
        assertTrue(StoryListStyle.GRID_F.isGrid)
        assertEquals(StoryListStyle.GRID, StoryListStyle.GRID_C.canonical())
    }

    @Test
    fun test_legacy_grid_styles_migrate_to_grid_and_seed_sg_cols_only_once() {
        val cases = listOf("GRID_C" to "2", "GRID_M" to "auto", "GRID_F" to "3", "grid_f" to "3")
        for ((legacy, expectedCols) in cases) {
            val (store, prefs) = fakePrefs(mapOf(PrefConstants.FEED_STORY_LIST_STYLE_PREFIX + "42" to legacy))
            val repo = PrefsRepo(prefs, mockk<SyncServiceState>(relaxed = true))

            assertEquals(StoryListStyle.GRID, repo.getStoryListStyleForFeed("42"))
            assertEquals("legacy $legacy should seed sg_cols=$expectedCols", expectedCols, store["sg_cols"])
        }

        // An existing explicit sg_cols choice must never be overwritten when reading another legacy feed.
        val (store, prefs) =
            fakePrefs(
                mapOf(
                    PrefConstants.FOLDER_STORY_LIST_STYLE_PREFIX + "Tech" to "GRID_C",
                    "sg_cols" to "4",
                ),
            )
        val repo = PrefsRepo(prefs, mockk<SyncServiceState>(relaxed = true))
        assertEquals(StoryListStyle.GRID, repo.getStoryListStyleForFolder("Tech"))
        assertEquals("4", store["sg_cols"])
    }

    @Test
    fun test_longer_card_previews_make_room_for_more_lines_with_or_without_a_photo() {
        val choices =
            ReaderAppearance
                .groups(ReaderAppearanceArea.GRID)
                .flatMap { it.settings }
                .first { it.key == "sg_preview" }
                .options
        for (hasImage in listOf(true, false)) {
            val defaults = if (hasImage) 1..4 else 3..7
            for (base in defaults) {
                val lines = choices.map { StoryCardChrome.previewMaxLines(it.value, base, base, hasImage) }
                assertTrue("Photo $hasImage, base $base gave $lines", lines.zipWithNext().all { (shorter, longer) -> shorter < longer })
            }
        }
    }

    @Test
    fun test_grid_column_resolution_scales_by_viewport_and_clamps_narrow_phones() {
        assertEquals(2, StoryGridCardLayout.resolveColumns("auto", 390))
        assertEquals(3, StoryGridCardLayout.resolveColumns("auto", 600))
        assertEquals(4, StoryGridCardLayout.resolveColumns("auto", 900))

        // Sidecar uses 1 column on phones and caps at 2 columns in its 2-col variant.
        assertEquals(1, StoryGridCardLayout.resolveColumns("auto", 390, StoryGridCardLayout.SIDECAR))
        assertEquals(3, StoryGridCardLayout.resolveColumns("auto", 900, StoryGridCardLayout.SIDECAR, "default"))
        assertEquals(2, StoryGridCardLayout.resolveColumns("auto", 900, StoryGridCardLayout.SIDECAR, "2-col"))

        assertEquals(1, StoryGridCardLayout.resolveColumns("1", 390))
        assertEquals(2, StoryGridCardLayout.resolveColumns("2", 390))
        // Explicit 3/4 from tablet or legacy GRID_F is clamped to 2 on narrow phones (<540dp).
        assertEquals(2, StoryGridCardLayout.resolveColumns("3", 390))
        assertEquals(2, StoryGridCardLayout.resolveColumns("4", 390))
        assertEquals(3, StoryGridCardLayout.resolveColumns("3", 600))
        assertEquals(4, StoryGridCardLayout.resolveColumns("4", 900))
    }

    @Test
    fun test_magazine_adaptive_spread_rows_pack_cleanly_into_six_spans() {
        val cycleCounts =
            mapOf(
                StoryMagazineLayout.BROADSHEET to 6,
                StoryMagazineLayout.SUNDAY to 3,
                StoryMagazineLayout.SWISS to 3,
                StoryMagazineLayout.TINTED to 5,
                StoryMagazineLayout.COVER to 5,
                StoryMagazineLayout.MOSAIC to 6,
            )
        for (layout in StoryMagazineLayout.entries) {
            val cycle = cycleCounts[layout] ?: 1
            for (isWide in listOf(false, true)) {
                var rowSum = 0
                for (i in 0 until cycle * 3) {
                    val span = StoryMagazineLayout.spanSize(layout, i, isWide)
                    assertTrue("$layout span must be 1..6 (got $span)", span in 1..StoryMagazineLayout.SPAN_COUNT)
                    rowSum += span
                    assertTrue(
                        "$layout (isWide=$isWide) overflowed 6-span row at index $i (sum=$rowSum)",
                        rowSum <= StoryMagazineLayout.SPAN_COUNT,
                    )
                    if (rowSum == StoryMagazineLayout.SPAN_COUNT) rowSum = 0
                }
                assertEquals("$layout (isWide=$isWide) left incomplete row after 3 cycles", 0, rowSum)
            }
        }
        // Broadsheet's Sunday variant packs as 3-story spreads (6, 3, 3) on wide screens.
        assertEquals(listOf(6, 3, 3), (0..2).map { StoryMagazineLayout.spanSize(StoryMagazineLayout.BROADSHEET, it, true, "sunday") })
    }

    @Test
    fun test_oled_black_cards_never_collapse_onto_black_canvas() {
        val black = StoryCardPalette.colors(ThemeValue.BLACK)
        assertEquals(0xFF000000.toInt(), black.canvas)
        assertEquals(0xFF000000.toInt(), black.gridCanvas)
        assertEquals(0xFF121214.toInt(), black.surface)
        assertNotEquals(black.gridCanvas, black.surface)

        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val colors = StoryCardPalette.colors(theme)
            assertTrue("theme $theme needs visible border alpha", (colors.border ushr 24) > 0)
            assertTrue("theme $theme needs visible image outline alpha", (colors.imgOutline ushr 24) > 0)
        }
    }

    @Test
    fun test_card_site_presentation_covers_all_four_states_across_single_feed_and_river() {
        // River: both on
        val riverBoth = StoryCardChrome.resolveCardSitePresentation(siteIconOn = true, siteNameOn = true, singleFeed = false, siteTitle = "The Verge")
        assertTrue(riverBoth.showSiteIcon)
        assertTrue(riverBoth.showSiteName)
        assertTrue(riverBoth.showSiteChip)
        assertFalse(riverBoth.isChipIconOnly)
        assertFalse(riverBoth.isChipNameOnly)

        // River: icon only (Cover & Borderless default)
        val riverIconOnly = StoryCardChrome.resolveCardSitePresentation(siteIconOn = true, siteNameOn = false, singleFeed = false, siteTitle = "The Verge")
        assertTrue(riverIconOnly.showSiteIcon)
        assertFalse(riverIconOnly.showSiteName)
        assertTrue(riverIconOnly.showSiteChip)
        assertTrue(riverIconOnly.isChipIconOnly)
        assertFalse(riverIconOnly.isChipNameOnly)

        // River: name only
        val riverNameOnly = StoryCardChrome.resolveCardSitePresentation(siteIconOn = false, siteNameOn = true, singleFeed = false, siteTitle = "The Verge")
        assertFalse(riverNameOnly.showSiteIcon)
        assertTrue(riverNameOnly.showSiteName)
        assertTrue(riverNameOnly.showSiteChip)
        assertFalse(riverNameOnly.isChipIconOnly)
        assertTrue(riverNameOnly.isChipNameOnly)

        // River: both off
        val riverNeither = StoryCardChrome.resolveCardSitePresentation(siteIconOn = false, siteNameOn = false, singleFeed = false, siteTitle = "The Verge")
        assertFalse(riverNeither.showSiteIcon)
        assertFalse(riverNeither.showSiteName)
        assertFalse(riverNeither.showSiteChip)
        assertFalse(riverNeither.isChipIconOnly)
        assertFalse(riverNeither.isChipNameOnly)

        // Single-feed: icon on still displays favicon/chip without site name, icon off hides both.
        val singleIconOn = StoryCardChrome.resolveCardSitePresentation(siteIconOn = true, siteNameOn = true, singleFeed = true, siteTitle = "The Verge")
        assertTrue(singleIconOn.showSiteIcon)
        assertFalse(singleIconOn.showSiteName)
        assertTrue(singleIconOn.showSiteChip)
        assertTrue(singleIconOn.isChipIconOnly)

        val singleIconOff = StoryCardChrome.resolveCardSitePresentation(siteIconOn = false, siteNameOn = true, singleFeed = true, siteTitle = "The Verge")
        assertFalse(singleIconOff.showSiteIcon)
        assertFalse(singleIconOff.showSiteName)
        assertFalse(singleIconOff.showSiteChip)

        // Blank site title in river collapses cleanly to icon-only or neither without orphan site name.
        val blankTitleIconOn = StoryCardChrome.resolveCardSitePresentation(siteIconOn = true, siteNameOn = true, singleFeed = false, siteTitle = "   ")
        assertTrue(blankTitleIconOn.showSiteIcon)
        assertFalse(blankTitleIconOn.showSiteName)
        assertTrue(blankTitleIconOn.isChipIconOnly)

        val blankTitleIconOff = StoryCardChrome.resolveCardSitePresentation(siteIconOn = false, siteNameOn = true, singleFeed = false, siteTitle = "")
        assertFalse(blankTitleIconOff.showSiteChip)
    }
}
