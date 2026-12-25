package com.newsblur.view

import com.newsblur.util.PrefConstants.ThemeValue
import com.newsblur.util.StateFilter
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.pow

// Test_FilterSwitchCallout.kt protects theme contrast across Light, Sepia, Dark, and Black palettes
// and edge clamping for narrow screens so the Liquid Ink Stamp and stem dot never clip off-screen.
class Test_FilterSwitchCallout {
    @Test fun test_all_four_themes_have_distinct_accents_and_readable_ink_contrast() {
        val states = listOf(StateFilter.ALL, StateFilter.SOME, StateFilter.BEST, StateFilter.SAVED)
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            val accents = states.map { FilterSwitchCalloutView.paletteFor(it, theme).accent }.toSet()
            assertEquals("Each filter needs a distinct accent in $theme", 4, accents.size)
            for (state in states) {
                val p = FilterSwitchCalloutView.paletteFor(state, theme)
                val ratio = contrastRatio(p.accent, p.ink)
                assertTrue("Low contrast ($ratio) for $state in $theme", ratio >= 3.2)
            }
            val unread = FilterSwitchCalloutView.paletteFor(StateFilter.SOME, theme)
            assertNotEquals("Active Unread tint should differ from inactive ring in $theme", unread.accent, unread.unreadInactiveRing)
        }
    }

    @Test fun test_pill_and_stem_dot_clamp_inside_narrow_viewport_margins() {
        val left = FilterSwitchCalloutView.computePillLayout(
            hostWidth = 320f, pillWidth = 180f, targetX = 36f, margin = 10f, dotInset = 14f,
        )
        assertEquals(10f, left.left, 0.01f)
        assertEquals(36f, left.stemCenterX, 0.01f)

        val right = FilterSwitchCalloutView.computePillLayout(
            hostWidth = 320f, pillWidth = 180f, targetX = 304f, margin = 10f, dotInset = 14f,
        )
        assertEquals(130f, right.left, 0.01f)
        assertEquals(296f, right.stemCenterX, 0.01f)
    }

    private fun contrastRatio(argb1: Int, argb2: Int): Double {
        val l1 = relativeLuminance(argb1)
        val l2 = relativeLuminance(argb2)
        val lighter = maxOf(l1, l2)
        val darker = minOf(l1, l2)
        return (lighter + 0.05) / (darker + 0.05)
    }

    private fun relativeLuminance(argb: Int): Double {
        fun channel(v: Int): Double {
            val s = (v and 0xFF) / 255.0
            return if (s <= 0.03928) s / 12.92 else ((s + 0.055) / 1.055).pow(2.4)
        }
        return 0.2126 * channel(argb shr 16) + 0.7152 * channel(argb shr 8) + 0.0722 * channel(argb)
    }
}
