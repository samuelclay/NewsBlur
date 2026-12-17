package com.newsblur.view

import com.newsblur.util.PrefConstants.ThemeValue
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Test_ReaderToastCardView.kt verifies the 6F Top Band-Strip toast palette across all 4 NewsBlur
 * themes (light, sepia, dark, black), semantic band color overrides, and host subtitle formatting.
 */
class Test_ReaderToastCardView {

    @Test
    fun test_allFourThemePalettesHaveDistinctSurfacesAndCorrectDarkFlags() {
        val light = ReaderToastCardView.paletteFor(ThemeValue.LIGHT)
        val sepia = ReaderToastCardView.paletteFor(ThemeValue.SEPIA)
        val dark = ReaderToastCardView.paletteFor(ThemeValue.DARK)
        val black = ReaderToastCardView.paletteFor(ThemeValue.BLACK)

        assertFalse(light.isDark)
        assertFalse(sepia.isDark)
        assertTrue(dark.isDark)
        assertTrue(black.isDark)

        val surfaces = setOf(light.surfaceColor, sepia.surfaceColor, dark.surfaceColor, black.surfaceColor)
        assertEquals("Every NewsBlur theme needs its own distinct toast card surface", 4, surfaces.size)
        assertNotEquals(light.titleColor, dark.titleColor)
        assertNotEquals(sepia.borderColor, light.borderColor)

        assertEquals(dark, ReaderToastCardView.paletteFor(ThemeValue.AUTO, isSystemNightMode = true))
        assertEquals(light, ReaderToastCardView.paletteFor(ThemeValue.AUTO, isSystemNightMode = false))
    }

    @Test
    fun test_resolveBandColorHonorsSiteAccentOnLoadingAndForcesSemanticColors() {
        val siteOrange = 0xFFD9621F.toInt()

        assertEquals(siteOrange, ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.LOADING, siteOrange))
        assertEquals(
            ReaderToastCardView.COLOR_SUNRISE_GOLD,
            ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.LOADING, null),
        )
        assertEquals(
            ReaderToastCardView.COLOR_SUNRISE_GOLD,
            ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.SAVED, siteOrange),
        )
        assertEquals(
            ReaderToastCardView.COLOR_SUCCESS_GREEN,
            ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.SUCCESS, siteOrange),
        )
        assertEquals(
            ReaderToastCardView.COLOR_ERROR_CRIMSON,
            ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.ERROR, siteOrange),
        )
        assertEquals(siteOrange, ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.INFO, siteOrange))
        assertEquals(
            ReaderToastCardView.COLOR_INFO_STEEL,
            ReaderToastCardView.resolveBandColor(ReaderToastCardView.Style.INFO, null),
        )
    }

    @Test
    fun test_hostSubtitleStripsWwwAndHandlesMissingPermalinks() {
        assertEquals(
            "theverge.com · Text",
            ReaderToastCardView.hostSubtitle("https://www.theverge.com/2026/example", "Text"),
        )
        assertEquals(
            "daringfireball.net",
            ReaderToastCardView.hostSubtitle("https://daringfireball.net/linked/2026", null),
        )
        assertEquals(
            "Text",
            ReaderToastCardView.hostSubtitle("", "Text"),
        )
        assertNull(ReaderToastCardView.hostSubtitle(null, null))
    }
}
