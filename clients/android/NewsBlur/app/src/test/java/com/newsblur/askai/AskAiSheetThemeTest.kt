package com.newsblur.askai

import androidx.compose.ui.graphics.toArgb
import com.newsblur.design.ReaderSheetPalette
import com.newsblur.util.PrefConstants.ThemeValue
import org.junit.Assert.assertEquals
import org.junit.Test

// AskAiSheetThemeTest.kt verifies Ask AI inherits the Window Light sheet surface for every theme.
class AskAiSheetThemeTest {
    @Test
    fun askAiSheetBackgroundMatchesReaderThemeSurface() {
        assertEquals(0xFFF3F4F0.toInt(), askAiSheetBackgroundColor(ThemeValue.LIGHT).toArgb())
        assertEquals(0xFFF1E3CE.toInt(), askAiSheetBackgroundColor(ThemeValue.SEPIA).toArgb())
        assertEquals(0xFF2C2D30.toInt(), askAiSheetBackgroundColor(ThemeValue.DARK).toArgb())
        assertEquals(0xFF141416.toInt(), askAiSheetBackgroundColor(ThemeValue.BLACK).toArgb())
        for (theme in listOf(ThemeValue.LIGHT, ThemeValue.SEPIA, ThemeValue.DARK, ThemeValue.BLACK)) {
            assertEquals(ReaderSheetPalette.backgroundArgb(theme), askAiSheetBackgroundColor(theme).toArgb())
        }
    }
}
