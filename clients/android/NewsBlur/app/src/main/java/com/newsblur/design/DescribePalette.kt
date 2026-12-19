package com.newsblur.design

import androidx.compose.ui.graphics.Color
import com.newsblur.util.PrefConstants.ThemeValue

/**
 * DescribePalette.kt holds every color the Describe tab adds on top of ReaderSheetPalette (score pills, source
 * badges, the connected phase stepper, sub-query chips, the recessed prompt well, active history highlight,
 * and topic starter card icon tints) per theme, including Sepia alongside Light, Dark, and Black.
 */
object DescribePalette {
    enum class TopicTone {
        BLUE,
        INDIGO,
        PURPLE,
        GREEN,
        TEAL,
        AMBER,
        SLATE,
        RED,
        ORANGE,
    }

    data class Colors(
        val scoreHigh: Color,
        val onScoreHigh: Color,
        val scoreMedium: Color,
        val onScoreMedium: Color,
        val scoreLow: Color,
        val onScoreLow: Color,
        val pending: Color,
        val onPending: Color,
        val sourceWeb: Color,
        val onSourceWeb: Color,
        val sourceIndex: Color,
        val onSourceIndex: Color,
        val stepDone: Color,
        val stepCurrent: Color,
        val stepCurrentHalo: Color,
        val stepPending: Color,
        val chip: Color,
        val onChip: Color,
        val promptWell: Color,
        val accentSoft: Color,
        val historyActive: Color,
        val historyActiveBorder: Color,
        val sparkle: Color,
        val upgradeButton: Color,
        val onUpgradeButton: Color,
        val isDark: Boolean,
    ) {
        fun topicTint(
            tone: TopicTone,
            sheetColors: ReaderSheetPalette.Colors,
        ): ReaderSheetPalette.SemanticTint =
            when (tone) {
                TopicTone.BLUE -> sheetColors.tints.newsletters
                TopicTone.INDIGO -> sheetColors.tints.describe
                TopicTone.PURPLE -> sheetColors.tints.podcasts
                TopicTone.GREEN -> sheetColors.tints.webFeed
                TopicTone.TEAL -> sheetColors.tints.googleNews
                TopicTone.AMBER ->
                    if (isDark) {
                        ReaderSheetPalette.SemanticTint(Color(0xFFF5A64B), Color(0x26F5A64B))
                    } else {
                        ReaderSheetPalette.SemanticTint(Color(0xFFB45D0E), Color(0x1FB45D0E))
                    }
                TopicTone.SLATE ->
                    if (isDark) {
                        ReaderSheetPalette.SemanticTint(Color(0xFFB3BECB), Color(0x24B3BECB))
                    } else {
                        ReaderSheetPalette.SemanticTint(Color(0xFF4F5D6B), Color(0x1C4F5D6B))
                    }
                TopicTone.RED -> sheetColors.tints.youtube
                TopicTone.ORANGE -> sheetColors.tints.popular
            }
    }

    fun colors(theme: ThemeValue): Colors =
        when (theme) {
            ThemeValue.SEPIA ->
                Colors(
                    scoreHigh = Color(0xFFDCEBD0),
                    onScoreHigh = Color(0xFF2E6B2A),
                    scoreMedium = Color(0xFFF6E3B8),
                    onScoreMedium = Color(0xFF8A5A10),
                    scoreLow = Color(0xFFE7D6BE),
                    onScoreLow = Color(0xFF7B6957),
                    pending = Color(0xFFE8E1D5),
                    onPending = Color(0xFF4B6A9C),
                    sourceWeb = Color(0xFFE0E6EE),
                    onSourceWeb = Color(0xFF3F5E86),
                    sourceIndex = Color(0xFFE7D6BE),
                    onSourceIndex = Color(0xFF7B6957),
                    stepDone = Color(0xFF54833F),
                    stepCurrent = Color(0xFF5B5BD6),
                    stepCurrentHalo = Color(0x1F5B5BD6),
                    stepPending = Color(0x33523E2A),
                    chip = Color(0xFFE7D6BE),
                    onChip = Color(0xFF6B5948),
                    promptWell = Color(0xFFF1E5D3),
                    accentSoft = Color(0x2154833F),
                    historyActive = Color(0x1754833F),
                    historyActiveBorder = Color(0xFF54833F),
                    sparkle = Color(0xFF54833F),
                    upgradeButton = Color(0xFF54833F),
                    onUpgradeButton = Color.White,
                    isDark = false,
                )

            ThemeValue.DARK ->
                Colors(
                    scoreHigh = Color(0xFF2B4A31),
                    onScoreHigh = Color(0xFF9FD67F),
                    scoreMedium = Color(0xFF4E3F16),
                    onScoreMedium = Color(0xFFF0C56B),
                    scoreLow = Color(0xFF242528),
                    onScoreLow = Color(0xFFA5A8B0),
                    pending = Color(0xFF2A3443),
                    onPending = Color(0xFF8FB4EA),
                    sourceWeb = Color(0xFF27354A),
                    onSourceWeb = Color(0xFF8FB4EA),
                    sourceIndex = Color(0xFF242528),
                    onSourceIndex = Color(0xFFA5A8B0),
                    stepDone = Color(0xFF6AA84F),
                    stepCurrent = Color(0xFF9E9EFF),
                    stepCurrentHalo = Color(0x299E9EFF),
                    stepPending = Color(0x2EFFFFFF),
                    chip = Color(0xFF242528),
                    onChip = Color(0xFFA5A8B0),
                    promptWell = Color(0xFF2F3034),
                    accentSoft = Color(0x2E6AA84F),
                    historyActive = Color(0x266AA84F),
                    historyActiveBorder = Color(0xFF6AA84F),
                    sparkle = Color(0xFF6AA84F),
                    upgradeButton = Color(0xFF6AA84F),
                    onUpgradeButton = Color.White,
                    isDark = true,
                )

            ThemeValue.BLACK ->
                Colors(
                    scoreHigh = Color(0xFF203A26),
                    onScoreHigh = Color(0xFF9FD67F),
                    scoreMedium = Color(0xFF3F3212),
                    onScoreMedium = Color(0xFFF0C56B),
                    // DescribePalette.kt: on the OLED black card (#222226), recessed pills stay clearly separated.
                    scoreLow = Color(0xFF303036),
                    onScoreLow = Color(0xFF9B9DA6),
                    pending = Color(0xFF242D3B),
                    onPending = Color(0xFF8FB4EA),
                    sourceWeb = Color(0xFF1F2C40),
                    onSourceWeb = Color(0xFF8FB4EA),
                    sourceIndex = Color(0xFF303036),
                    onSourceIndex = Color(0xFF9B9DA6),
                    stepDone = Color(0xFF6AA84F),
                    stepCurrent = Color(0xFF9E9EFF),
                    stepCurrentHalo = Color(0x2E9E9EFF),
                    stepPending = Color(0x30FFFFFF),
                    chip = Color(0xFF303036),
                    onChip = Color(0xFFB5B8C0),
                    promptWell = Color(0xFF18181B),
                    accentSoft = Color(0x2E6AA84F),
                    historyActive = Color(0x266AA84F),
                    historyActiveBorder = Color(0xFF6AA84F),
                    sparkle = Color(0xFF6AA84F),
                    upgradeButton = Color(0xFF6AA84F),
                    onUpgradeButton = Color.White,
                    isDark = true,
                )

            else ->
                Colors(
                    scoreHigh = Color(0xFFE3F3DB),
                    onScoreHigh = Color(0xFF2F6B17),
                    scoreMedium = Color(0xFFFFF1D6),
                    onScoreMedium = Color(0xFF8A5A00),
                    scoreLow = Color(0xFFECEEE9),
                    onScoreLow = Color(0xFF6F726A),
                    pending = Color(0xFFEEF2F8),
                    onPending = Color(0xFF4B77B8),
                    sourceWeb = Color(0xFFEAF0FB),
                    onSourceWeb = Color(0xFF2F5F9E),
                    sourceIndex = Color(0xFFECEEE9),
                    onSourceIndex = Color(0xFF6F726A),
                    stepDone = Color(0xFF588B43),
                    stepCurrent = Color(0xFF5B5BD6),
                    stepCurrentHalo = Color(0x1C5B5BD6),
                    stepPending = Color(0x2920221C),
                    chip = Color(0xFFECEEE9),
                    onChip = Color(0xFF6F726A),
                    promptWell = Color(0xFFF5F6F2),
                    accentSoft = Color(0x1F588B43),
                    historyActive = Color(0x14588B43),
                    historyActiveBorder = Color(0xFF588B43),
                    sparkle = Color(0xFF588B43),
                    upgradeButton = Color(0xFF588B43),
                    onUpgradeButton = Color.White,
                    isDark = false,
                )
        }
}
