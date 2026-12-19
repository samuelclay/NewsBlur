//
//  StoryGridLayout.swift
//  NewsBlur
//
//  Configuration snapshot, column/height resolution, aspect ratio, preview lines, and canvas tokens
//  for all 16 independent Grid (`sg_*`) story title presets (FeedDetailGridCardStyles.swift).
//

import SwiftUI

/// The 15 Grid card styles matching `sg_card` in `ReaderAppearance.swift`.
enum StoryGridCardStyle: String, CaseIterable {
    case standard
    case sidecar
    case framed
    case borderless
    case bento
    case gazette
    case folio
    case ledger
    case terminal
    case tinted
    case poster
    case colorhead
    case cover
    case glass
    case polaroid
}

/// Snapshot of every `sg_*` preference read once per layout pass.
struct StoryGridConfig: Equatable {
    let card: StoryGridCardStyle
    let variant: String
    let columnsPref: String
    let heightPref: String
    let aspect: String
    let preview: String
    let bar: String
    let titleSize: String
    let titleColor: String
    let titleWeight: String
    let showSiteIcon: Bool
    let showSite: Bool
    let showAuthor: Bool
    let showTime: Bool
    let showDot: Bool
    let showTag: Bool
    let metaSize: String
    let metaColor: String
    let previewSize: String
    let previewColor: String
    let readStyle: String
    let spacingPref: String

    static func current() -> StoryGridConfig {
        StoryGridConfig(
            card: StoryGridCardStyle(rawValue: ReaderAppearance.value("sg_card")) ?? .standard,
            variant: ReaderAppearance.value("sg_variant"),
            columnsPref: ReaderAppearance.value("sg_cols"),
            heightPref: ReaderAppearance.value("sg_height"),
            aspect: ReaderAppearance.value("sg_aspect"),
            preview: ReaderAppearance.value("sg_preview"),
            bar: ReaderAppearance.value("sg_bar"),
            titleSize: ReaderAppearance.value("sg_size"),
            titleColor: ReaderAppearance.value("sg_color"),
            titleWeight: ReaderAppearance.value("sg_title"),
            showSiteIcon: ReaderAppearance.isOn("sg_siteicon"),
            showSite: ReaderAppearance.isOn("sg_site"),
            showAuthor: ReaderAppearance.isOn("sg_author"),
            showTime: ReaderAppearance.isOn("sg_time"),
            showDot: ReaderAppearance.isOn("sg_dot"),
            showTag: ReaderAppearance.isOn("sg_tag"),
            metaSize: ReaderAppearance.value("sg_msize"),
            metaColor: ReaderAppearance.value("sg_mcolor"),
            previewSize: ReaderAppearance.value("sg_psize"),
            previewColor: ReaderAppearance.value("sg_pcolor"),
            readStyle: ReaderAppearance.value("sg_read"),
            spacingPref: ReaderAppearance.value("sg_spacing")
        )
    }

    var isCompactSpacing: Bool { spacingPref == "tight" || spacingPref == "compact" }
    var spacingScale: CGFloat { ReaderAppearance.densityScale(for: spacingPref) }

    var showsImages: Bool { aspect != "none" }
    var showsPreview: Bool { preview != "title" }

    var titleScale: CGFloat { StoryCardFonts.scaleFactor(for: titleSize) }
    var metaScale: CGFloat { StoryCardFonts.scaleFactor(for: metaSize) }
    var previewScale: CGFloat { StoryCardFonts.scaleFactor(for: previewSize) }

    /// Image aspect ratio (`width / height`), honoring explicit `sg_aspect` choice over preset defaults.
    func imageAspectRatio(presetDefault: CGFloat) -> CGFloat {
        switch aspect {
        case "16x9":
            return 16.0 / 9.0
        case "16x10":
            return 16.0 / 10.0
        case "4x3":
            return 4.0 / 3.0
        case "square":
            return 1.0
        default:
            return presetDefault
        }
    }

    /// Preview line count adjusted for `sg_preview` and expanded cleanly on text-only cards so there is no hollow void.
    func previewLineLimit(hasImage: Bool, compact: Bool, withImageDefault: Int = 2, noImageDefault: Int = 6) -> Int {
        let medium = hasImage ? withImageDefault : (compact ? max(4, noImageDefault - 1) : noImageDefault)
        switch preview {
        case "title":
            return 0
        case "small":
            return hasImage ? 1 : max(3, noImageDefault - 2)
        case "large":
            let minimum = hasImage ? 3 : (compact ? 6 : 8)
            return max(minimum, medium + 1)
        default:
            return medium
        }
    }

    /// Fixed card height when the user explicitly selects Short/Medium/Tall, or nil for Auto.
    var fixedHeight: CGFloat? {
        StoryGridLayout.fixedHeight(preference: heightPref)
    }
}

/// Pure, unit-testable layout metrics for Grid story titles.
enum StoryGridLayout {
    /// Resolves the number of Grid columns for a viewport width and `sg_cols` preference.
    /// Phone portrait `auto` defaults to **2 columns** so Grid reads as a visual grid on phones.
    static func columnCount(preference: String, width: CGFloat, isPhoneOrCompact: Bool) -> Int {
        let trimmed = preference.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if let explicit = Int(trimmed), explicit >= 1 {
            let maxAllowed = isPhoneOrCompact ? 2 : 4
            return min(explicit, maxAllowed)
        }
        // "auto", "0", or empty
        if isPhoneOrCompact {
            return width >= 300 ? 2 : 1
        }
        if width >= 1360 { return 4 }
        if width >= 840 { return 3 }
        if width >= 320 { return 2 }
        return 1
    }

    /// Returns an explicit height override, or `nil` for `"auto"` so Grid cards fit their content with zero empty void.
    static func fixedHeight(preference: String) -> CGFloat? {
        switch preference.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() {
        case "xs": return 240
        case "short": return 270
        case "medium": return 350
        case "tall": return 440
        case "xl": return 540
        default: return nil
        }
    }

    /// Inter-card gutter spacing (horizontal and vertical), scaled across all 5 densities.
    static func spacing(for config: StoryGridConfig, isPhoneOrCompact: Bool) -> (horizontal: CGFloat, vertical: CGFloat) {
        if config.card == .folio {
            return (0, 0)
        }
        let scale = config.spacingScale
        if isPhoneOrCompact {
            let baseH: CGFloat = (config.card == .borderless || config.card == .gazette) ? 11 : 10
            let baseV: CGFloat = (config.card == .borderless || config.card == .gazette) ? 14 : 10
            return (max(5, (baseH * scale).rounded()), max(5, (baseV * scale).rounded()))
        }
        let base: (CGFloat, CGFloat)
        switch config.card {
        case .borderless: base = (18, 22)
        case .gazette: base = (24, 22)
        case .terminal: base = (12, 12)
        default: base = (16, 16)
        }
        return (max(6, (base.0 * scale).rounded()), max(6, (base.1 * scale).rounded()))
    }

    /// Outer padding around the Grid container.
    static func outerPadding(for config: StoryGridConfig, isPhoneOrCompact: Bool) -> EdgeInsets {
        if config.card == .folio {
            let pad: CGFloat = isPhoneOrCompact ? 0 : 16
            return EdgeInsets(top: pad, leading: pad, bottom: pad + 8, trailing: pad)
        }
        let h: CGFloat = isPhoneOrCompact ? 10 : 18
        let v: CGFloat = isPhoneOrCompact ? 10 : 18
        return EdgeInsets(top: v, leading: h, bottom: v + 6, trailing: h)
    }

    /// Outer canvas background color matching `build_grid_magazine_gallery.py` `wrapClass`.
    static func canvasColor(for style: StoryGridCardStyle, palette: StoryCardPalette) -> Color {
        switch style {
        case .borderless, .gazette, .terminal, .tinted:
            return palette.canvas
        case .folio:
            return palette.card
        default:
            return palette.gridCanvas
        }
    }

    /// Whether cards inside the computed column width should use compact phone typography and padding.
    static func isCompactCard(columnWidth: CGFloat, isPhoneOrCompact: Bool) -> Bool {
        columnWidth < 215 || (isPhoneOrCompact && columnWidth < 280)
    }

    /// Card corner radius used for clipping swipe reveals cleanly.
    static func cornerRadius(for style: StoryGridCardStyle, compact: Bool) -> CGFloat {
        switch style {
        case .standard, .poster: return 12
        case .sidecar: return 11
        case .colorhead: return 13
        case .framed: return compact ? 14 : 16
        case .borderless: return 0
        case .bento, .tinted: return compact ? 12 : 14
        case .gazette, .folio: return 0
        case .ledger: return 10
        case .terminal: return 4
        case .cover: return 15
        case .glass: return 16
        case .polaroid: return 5
        }
    }
}
