package com.newsblur.database

import com.newsblur.design.StoryCardPalette
import com.newsblur.design.StoryRowLayoutPalette
import com.newsblur.domain.Story
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryRowLayout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_StoryRowStyle.kt verifies Cover read fades in StoryRowStyle.kt and StoryCardChrome.kt and
 * Terminal mixed-feed domain prefetch scoping in StoryViewAdapter.kt.
 */
class Test_StoryRowStyle {
    @Test
    fun test_cover_read_opacity_scales_by_fade_choice_and_keeps_unread_opaque() {
        val base = StoryRowLayoutPalette.COVER_READ_ALPHA
        for (choice in listOf("fade", "soft", "weight", "dim", "ghost")) {
            assertEquals(1f, StoryRowStyle.readOpacity(base, isRead = false, blend = StoryRowStyle.readBlendFor(choice)), 0.0001f)
        }
        val weight = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("weight"))
        val soft = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("soft"))
        val fade = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("fade"))
        val dim = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("dim"))
        val ghost = StoryRowStyle.readOpacity(base, isRead = true, blend = StoryRowStyle.readBlendFor("ghost"))

        assertEquals(base, fade, 0.0001f)
        assertTrue(weight > soft && soft > fade && fade > dim && dim > ghost && ghost > 0f)
    }

    @Test
    fun test_cover_cards_keep_dimmer_between_faded_and_faintest_in_each_theme() {
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val base = StoryCardPalette.colors(theme).readOpacity
            val minimum = 0.30f

            fun opacity(choice: String) = StoryCardChrome.readContentAlpha(choice, base, isRead = true, minimumOpacity = minimum)

            assertTrue("$theme", opacity("fade") > opacity("dim") && opacity("dim") > opacity("ghost"))
            assertTrue(opacity("ghost") >= minimum)
        }
    }

    @Test
    fun test_terminal_domain_prefetch_runs_only_for_mixed_feed_row_lists_and_deduplicates() {
        val stories =
            listOf(
                Story().apply { feedId = "10" },
                Story().apply { feedId = "10" },
                Story().apply { feedId = "20" },
                Story().apply { feedId = "30" },
                Story().apply {
                    feedId = "40"
                    isBriefingSummary = true
                },
                Story().apply { feedId = "" },
            )
        val cached = setOf("20")

        assertEquals(
            setOf("10", "30"),
            uncachedTerminalFeedIds(StoryListStyle.LIST, singleFeed = false, StoryRowLayout.TERMINAL, stories, cached),
        )
        assertTrue(uncachedTerminalFeedIds(StoryListStyle.LIST, singleFeed = true, StoryRowLayout.TERMINAL, stories, cached).isEmpty())
        assertTrue(uncachedTerminalFeedIds(StoryListStyle.GRID_M, singleFeed = false, StoryRowLayout.TERMINAL, stories, cached).isEmpty())
        assertTrue(uncachedTerminalFeedIds(StoryListStyle.LIST, singleFeed = false, StoryRowLayout.STANDARD, stories, cached).isEmpty())
    }
}
