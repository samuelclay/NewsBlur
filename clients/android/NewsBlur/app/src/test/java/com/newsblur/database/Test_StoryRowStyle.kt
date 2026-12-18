package com.newsblur.database

import android.graphics.Color
import com.newsblur.design.StoryCardPalette
import com.newsblur.domain.Story
import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.ReaderTextStyle
import com.newsblur.util.StoryListStyle
import com.newsblur.util.StoryRowLayout
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_StoryRowStyle.kt verifies read fades in StoryRowStyle.kt and StoryCardPalette.kt and
 * Terminal mixed-feed domain prefetch scoping in StoryViewAdapter.kt.
 */
class Test_StoryRowStyle {
    @Test
    fun test_story_text_preserves_tone_and_read_order_even_at_the_faintest_settings() {
        val tones = listOf("black", "dark", "gray", "light", "lighter")
        val reads = listOf("weight", "soft", "fade", "dim", "ghost")
        for (tone in tones) {
            val fades = reads.map { ReaderTextStyle.storyFade(tone, it) }
            assertEquals(ReaderTextStyle.storyFade(tone, null), fades.first(), 0f)
            assertTrue("$tone $fades", fades.all { it in 0f..1f } && fades.zipWithNext().all { (a, b) -> a < b })
        }
        for (read in reads) {
            val fades = tones.map { ReaderTextStyle.storyFade(it, read) }
            assertTrue("$read $fades", fades.zipWithNext().all { (a, b) -> a < b })
        }
    }

    @Test
    fun test_read_opacity_scales_by_fade_choice_and_keeps_unread_opaque() {
        val base = StoryCardPalette.colors(ThemeValue.LIGHT).readOpacity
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
    fun test_cover_and_glass_fades_progressively_darken_read_photos_and_leave_unread_photos_untinted() {
        val choices = listOf("weight", "soft", "fade", "dim", "ghost")
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val palette = StoryCardPalette.colors(theme)
            val strengths = choices.map { palette.photoReadTint(it, isRead = true) ushr 24 }
            assertEquals(0, strengths.first())
            assertTrue("$theme $strengths", strengths.zipWithNext().all { (a, b) -> a < b })
            assertTrue(strengths.last() < 255)
            for (choice in choices) {
                assertEquals(0, palette.photoReadTint(choice, isRead = false) ushr 24)
            }
            val opacity = choices.map { StoryCardChrome.readContentAlpha(it, palette.readOpacity, isRead = true) }
            assertTrue("$theme $opacity", opacity.zipWithNext().all { (a, b) -> a > b })
        }
    }

    @Test
    fun test_poster_fade_preserves_the_same_strength_but_changes_direction_with_the_ink() {
        val palette = StoryCardPalette.colors(ThemeValue.LIGHT)
        for (choice in listOf("soft", "fade", "dim", "ghost")) {
            val dark = palette.photoReadTint(choice, isRead = true, ink = Color.WHITE)
            val light = palette.photoReadTint(choice, isRead = true, ink = Color.BLACK)
            assertEquals(dark ushr 24, light ushr 24)
            for (shift in listOf(0, 8, 16)) {
                assertTrue((dark ushr shift and 255) < 128)
                assertTrue((light ushr shift and 255) > 128)
            }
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
