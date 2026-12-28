//
//  DiscoverColors.swift
//  NewsBlur
//
//  Created by Claude on 2026-03-05.
//  Copyright 2026 NewsBlur. All rights reserved.
//

import SwiftUI

// DiscoverColors.swift maps Add + Discover Sites tokens onto WindowLightSheetPalette so Light,
// Sepia, Dark, and Black stay aligned with the shared Window Light dialog language.
@available(iOS 15.0, *)
struct DiscoverColors {
    static var background: Color { WindowLightSheetPalette.background }
    static var cardBackground: Color { WindowLightSheetPalette.surface }
    static var recessed: Color { WindowLightSheetPalette.recessed }
    static var border: Color { WindowLightSheetPalette.border }
    static var borderStrong: Color { WindowLightSheetPalette.borderStrong }
    static var separator: Color { WindowLightSheetPalette.separator }
    static var textPrimary: Color { WindowLightSheetPalette.textPrimary }
    static var textSecondary: Color { WindowLightSheetPalette.textSecondary }
    static var textTertiary: Color { WindowLightSheetPalette.textTertiary }
    static var textFieldBackground: Color { WindowLightSheetPalette.surface }
    static var errorText: Color { WindowLightSheetPalette.errorForeground }
    static var accent: Color { WindowLightSheetPalette.primaryAction }
    static var shadow: Color { WindowLightSheetPalette.shadow }
    static var primaryActionShadow: Color { WindowLightSheetPalette.primaryActionShadow }
    static var disabledActionBackground: Color { WindowLightSheetPalette.disabledActionBackground }
    static var disabledActionForeground: Color { WindowLightSheetPalette.disabledActionForeground }

    // Softly tinted inner prompt well sitting inside a raised Window Light card (Variation C).
    static var promptWellBackground: Color {
        themedColor(light: 0xF5F6F2, sepia: 0xF1E5D3, medium: 0x2F3034, dark: 0x18181B)
    }

    // Solid pre-blended surface colors so drop shadows never bleed through an active history card.
    static var activeHistoryBackground: Color {
        themedColor(light: 0xEFF4EC, sepia: 0xEFEBE0, medium: 0x424D42, dark: 0x2D362D)
    }

    static var accentSoftBackground: Color {
        WindowLightSheetPalette.primaryAction.opacity(WindowLightSheetPalette.isDark ? 0.18 : 0.12)
    }

    static func freshnessDot(_ status: DiscoverFeedFreshness.Status) -> Color {
        switch status {
        case .active: return WindowLightSheetPalette.fresh
        case .stale: return WindowLightSheetPalette.stale
        case .noStories: return colorFromHex(0x90A4AE)
        }
    }

    static func freshnessText(_ status: DiscoverFeedFreshness.Status) -> Color {
        // DiscoverColors.swift follows reader.css and darkmode.css freshness labels in every iOS theme.
        switch status {
        case .active: return WindowLightSheetPalette.fresh
        case .stale: return WindowLightSheetPalette.stale
        case .noStories: return themedColor(light: 0x90A4AE, sepia: 0x90A4AE, medium: 0x78909C, dark: 0x78909C)
        }
    }

    static var tryButtonBackground: Color { WindowLightSheetPalette.recessed }
    static var tryButtonText: Color { WindowLightSheetPalette.textPrimary }

    static var addButtonBackground: Color {
        themedColor(light: 0x6F8299, sepia: 0x6F8299, medium: 0x5A7090, dark: 0x4A6080)
    }

    static var subcategoryBackground: Color { WindowLightSheetPalette.recessed }

    static var bannerBackground: Color {
        themedColor(light: 0xF0F0FA, sepia: 0xF0EAFA, medium: 0x3A3A4A, dark: 0x242430)
    }

    static var bannerBorder: Color {
        themedColor(light: 0xD8D8F0, sepia: 0xD0C8E0, medium: 0x4A4A60, dark: 0x3A3A50)
    }

    static var bannerProgressBackground: Color {
        themedColor(light: 0xE0E0F0, sepia: 0xE0D8EE, medium: 0x404055, dark: 0x303040)
    }

    static var bannerProgressLabel: Color {
        themedColor(light: 0x8B8B8B, sepia: 0x8B7B6B, medium: 0x707070, dark: 0x707070)
    }

    static var linkColor: Color { WindowLightSheetPalette.selectionAccent }

    // DiscoverColors.swift follows the .NB-describe-score pills in reader.css and darkmode.css.
    static func scoreBackground(_ tone: DescribeResult.ScoreTone) -> Color {
        switch tone {
        case .high: return themedColor(light: 0xE3F3DB, sepia: 0xDCEBD0, medium: 0x2B4A31, dark: 0x203A26)
        case .medium: return themedColor(light: 0xFFF1D6, sepia: 0xF6E3B8, medium: 0x4E3F16, dark: 0x3F3212)
        case .low: return WindowLightSheetPalette.recessed
        case .pending: return themedColor(light: 0xEEF2F8, sepia: 0xE8E1D5, medium: 0x2A3443, dark: 0x242D3B)
        }
    }

    static func scoreText(_ tone: DescribeResult.ScoreTone) -> Color {
        switch tone {
        case .high: return themedColor(light: 0x2F6B17, sepia: 0x2E6B2A, medium: 0x9FD67F, dark: 0x9FD67F)
        case .medium: return themedColor(light: 0x8A5A00, sepia: 0x8A5A10, medium: 0xF0C56B, dark: 0xF0C56B)
        case .low: return WindowLightSheetPalette.textSecondary
        case .pending: return themedColor(light: 0x4B77B8, sepia: 0x4B6A9C, medium: 0x8FB4EA, dark: 0x8FB4EA)
        }
    }

    // DiscoverColors.swift follows the .NB-describe-source badges: blue for the web, warm neutral for the index.
    static func sourceBackground(fromWeb: Bool) -> Color {
        fromWeb ? themedColor(light: 0xEAF0FB, sepia: 0xE0E6EE, medium: 0x27354A, dark: 0x1F2C40)
                : WindowLightSheetPalette.recessed
    }

    static func sourceText(fromWeb: Bool) -> Color {
        fromWeb ? themedColor(light: 0x2F5F9E, sepia: 0x3F5E86, medium: 0x8FB4EA, dark: 0x8FB4EA)
                : WindowLightSheetPalette.textSecondary
    }

    // DiscoverColors.swift centralizes semantic icon badge tints for the Describe starter card grid.
    static func topicTint(_ tone: DescribeExamplePrompt.Tint) -> WindowLightTint {
        let isDark = WindowLightSheetPalette.isDark
        switch tone {
        case .blue: return WindowLightSheetPalette.newslettersTint
        case .indigo: return WindowLightSheetPalette.describeTint
        case .purple: return WindowLightSheetPalette.podcastsTint
        case .green: return WindowLightSheetPalette.webFeedTint
        case .teal: return WindowLightSheetPalette.googleNewsTint
        case .amber: return WindowLightTint(lightHex: 0xB45D0E, lightAlpha: 0.12, darkHex: 0xF5A64B, darkAlpha: 0.15, isDark: isDark)
        case .slate: return WindowLightTint(lightHex: 0x4F5D6B, lightAlpha: 0.11, darkHex: 0xB3BECB, darkAlpha: 0.14, isDark: isDark)
        case .red: return WindowLightSheetPalette.youtubeTint
        case .orange: return WindowLightSheetPalette.popularTint
        }
    }

    // DiscoverColors.swift follows the .NB-describe-step states: green once done, indigo/blue while current, hairline ahead.
    static var stepDone: Color { WindowLightSheetPalette.primaryAction }

    static var stepCurrent: Color { WindowLightSheetPalette.describeTint.foreground }

    static var stepCurrentHalo: Color { WindowLightSheetPalette.describeTint.background }

    static var stepUpcoming: Color { WindowLightSheetPalette.borderStrong }

    static func themedColor(light: Int, sepia: Int, medium: Int, dark: Int) -> Color {
        guard let themeManager = ThemeManager.shared else {
            return colorFromHex(light)
        }

        let effectiveTheme = themeManager.effectiveTheme

        let hex: Int
        if effectiveTheme == ThemeStyleMedium || effectiveTheme == "medium" {
            hex = medium
        } else if effectiveTheme == ThemeStyleDark || effectiveTheme == "dark" {
            hex = dark
        } else if effectiveTheme == ThemeStyleSepia || effectiveTheme == "sepia" {
            hex = sepia
        } else {
            hex = light
        }
        return colorFromHex(hex)
    }

    static func colorFromHex(_ hex: Int) -> Color {
        Color(
            red: Double((hex >> 16) & 0xFF) / 255.0,
            green: Double((hex >> 8) & 0xFF) / 255.0,
            blue: Double(hex & 0xFF) / 255.0
        )
    }
}
