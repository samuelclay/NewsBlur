//
//  StoryMagazineLayout.swift
//  NewsBlur
//
//  Configuration snapshot, column-width clamping, and pure adaptive spread chunking math for all 16
//  independent Magazine (`sm_*`) story title presets (FeedDetailMagazineView.swift).
//

import SwiftUI

/// The 16 Magazine editorial styles matching `sm_layout` in `ReaderAppearance.swift`.
enum StoryMagazineStyle: String, CaseIterable {
    case standard
    case lead
    case alternating
    case quiet
    case digest
    case broadsheet
    case review
    case index
    case swiss
    case masthead
    case tinted
    case pullcard
    case cover
    case mosaic
    case overlap
    case lookbook

    /// True for styles that arrange stories into multi-story adaptive spreads on wide screens (`>= 680pt`).
    var isAdaptiveSpread: Bool {
        switch self {
        case .lead, .broadsheet, .swiss, .tinted, .cover, .mosaic:
            return true
        default:
            return false
        }
    }
}

/// Snapshot of every `sm_*` preference read once per layout pass.
struct StoryMagazineConfig: Equatable {
    let layout: StoryMagazineStyle
    let variant: String
    let widthPref: String
    let imagePlacement: String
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

    static func current() -> StoryMagazineConfig {
        StoryMagazineConfig(
            layout: StoryMagazineStyle(rawValue: ReaderAppearance.value("sm_layout")) ?? .standard,
            variant: ReaderAppearance.value("sm_variant"),
            widthPref: ReaderAppearance.value("sm_width"),
            imagePlacement: ReaderAppearance.value("sm_image"),
            preview: ReaderAppearance.value("sm_preview"),
            bar: ReaderAppearance.value("sm_bar"),
            titleSize: ReaderAppearance.value("sm_size"),
            titleColor: ReaderAppearance.value("sm_color"),
            titleWeight: ReaderAppearance.value("sm_title"),
            showSiteIcon: ReaderAppearance.isOn("sm_siteicon"),
            showSite: ReaderAppearance.isOn("sm_site"),
            showAuthor: ReaderAppearance.isOn("sm_author"),
            showTime: ReaderAppearance.isOn("sm_time"),
            showDot: ReaderAppearance.isOn("sm_dot"),
            showTag: ReaderAppearance.isOn("sm_tag"),
            metaSize: ReaderAppearance.value("sm_msize"),
            metaColor: ReaderAppearance.value("sm_mcolor"),
            previewSize: ReaderAppearance.value("sm_psize"),
            previewColor: ReaderAppearance.value("sm_pcolor"),
            readStyle: ReaderAppearance.value("sm_read"),
            spacingPref: ReaderAppearance.value("sm_spacing")
        )
    }

    var isCompactSpacing: Bool { spacingPref == "tight" || spacingPref == "compact" }
    var spacingScale: CGFloat { ReaderAppearance.densityScale(for: spacingPref) }

    var showsImages: Bool { imagePlacement != "none" }
    var showsPreview: Bool { preview != "title" }

    var titleScale: CGFloat { StoryCardFonts.scaleFactor(for: titleSize) }
    var previewScale: CGFloat { StoryCardFonts.scaleFactor(for: previewSize) }

    func previewLineLimit(defaultLines: Int) -> Int {
        switch preview {
        case "title": return 0
        case "small": return 1
        case "medium": return 2
        case "large": return max(3, defaultLines)
        default: return defaultLines
        }
    }
}

/// Generic spread chunk referencing caller-supplied story items with 1-based non-cluster ordinals.
/// Kept generic so pure unit tests can verify chunking math without instantiating AppDelegate-backed `Story` objects.
enum StoryMagazineChunk<Item>: Identifiable where Item: Identifiable, Item.ID == String {
    struct Entry {
        let item: Item
        let ordinal: Int
    }

    case cluster(Item)
    case single(Entry)
    case hero(Entry)
    case broadsheet(lead: Entry, rail: [Entry], lower: [Entry], showMastheadRule: Bool)
    case sundayFeature(Entry, flipped: Bool)
    case pair(Entry, Entry)
    case mosaicHero(Entry)
    case mosaicPair([Entry])
    case mosaicTriple([Entry])
    case mosaicCompactRow(Entry)

    var id: String {
        switch self {
        case .cluster(let item): return "cluster-\(item.id)"
        case .single(let e): return "single-\(e.item.id)"
        case .hero(let e): return "hero-\(e.item.id)"
        case .broadsheet(let lead, let rail, let lower, _):
            let ids = ([lead] + rail + lower).map(\.item.id).joined(separator: ",")
            return "bs-\(ids)"
        case .sundayFeature(let e, let flipped): return "sun-\(flipped ? "f" : "n")-\(e.item.id)"
        case .pair(let a, let b): return "pair-\(a.item.id)-\(b.item.id)"
        case .mosaicHero(let e): return "mh-\(e.item.id)"
        case .mosaicPair(let list): return "mp-" + list.map(\.item.id).joined(separator: ",")
        case .mosaicTriple(let list): return "mt-" + list.map(\.item.id).joined(separator: ",")
        case .mosaicCompactRow(let e): return "mc-\(e.item.id)"
        }
    }
}

/// Pure, unit-testable width & adaptive spread chunking rules for Magazine story titles.
enum StoryMagazineLayout {
    /// Wide spread breakpoint (`>= 680pt` on iPad / Mac Catalyst / landscape).
    static let wideBreakpoint: CGFloat = 680

    /// Nominal max column width for `sm_width` (`narrow`: 660, `standard`: 800, `wide`: 960).
    static func maxColumnWidth(for widthPref: String) -> CGFloat {
        switch widthPref {
        case "narrow": return 660
        case "wide": return 960
        default: return 800
        }
    }

    /// Resolved column width clamped cleanly to available viewport width minus horizontal padding.
    static func resolvedColumnWidth(availableWidth: CGFloat, widthPref: String) -> CGFloat {
        let padding = horizontalPadding(for: availableWidth)
        let inner = max(0, availableWidth - padding * 2)
        return min(inner, maxColumnWidth(for: widthPref))
    }

    static func horizontalPadding(for availableWidth: CGFloat) -> CGFloat {
        availableWidth < wideBreakpoint ? 12 : 24
    }

    /// Outer canvas background color matching `story_titles_magazine.css`.
    static func canvasColor(for style: StoryMagazineStyle, palette: StoryCardPalette) -> Color {
        switch style {
        case .digest, .masthead, .pullcard, .mosaic, .overlap:
            return palette.gridCanvas
        default:
            return palette.canvas
        }
    }

    static func chunks<Item: Identifiable>(
        for items: [Item],
        isCluster: (Item) -> Bool,
        style: StoryMagazineStyle,
        variant: String = "default",
        isWide: Bool,
        startingOrdinal: Int = 0
    ) -> [StoryMagazineChunk<Item>] where Item.ID == String {
        typealias Entry = StoryMagazineChunk<Item>.Entry
        typealias Chunk = StoryMagazineChunk<Item>

        var result: [Chunk] = []
        var buffer: [Entry] = []
        var ordinal = startingOrdinal

        func flushBuffer() {
            guard !buffer.isEmpty else { return }
            result.append(contentsOf: chunkMainEntries(buffer, style: style, variant: variant, isWide: isWide, isFirstBlock: startingOrdinal == 0 && result.isEmpty))
            buffer.removeAll(keepingCapacity: true)
        }

        for item in items {
            if isCluster(item) {
                flushBuffer()
                result.append(.cluster(item))
            } else {
                ordinal += 1
                buffer.append(Entry(item: item, ordinal: ordinal))
            }
        }
        flushBuffer()
        return result
    }

    private static func chunkMainEntries<Item: Identifiable>(
        _ entries: [StoryMagazineChunk<Item>.Entry],
        style: StoryMagazineStyle,
        variant: String,
        isWide: Bool,
        isFirstBlock: Bool
    ) -> [StoryMagazineChunk<Item>] where Item.ID == String {
        var out: [StoryMagazineChunk<Item>] = []
        switch style {
        case .lead:
            for (idx, entry) in entries.enumerated() {
                if isFirstBlock && idx == 0 {
                    out.append(.hero(entry))
                } else {
                    out.append(.single(entry))
                }
            }

        case .broadsheet where variant == "sunday":
            if !isWide {
                return entries.map { .single($0) }
            }
            var i = 0
            var step = 0
            while i < entries.count {
                switch step % 4 {
                case 0:
                    out.append(.sundayFeature(entries[i], flipped: false))
                    i += 1
                case 2:
                    out.append(.sundayFeature(entries[i], flipped: true))
                    i += 1
                default:
                    if i + 1 < entries.count {
                        out.append(.pair(entries[i], entries[i + 1]))
                        i += 2
                    } else {
                        out.append(.sundayFeature(entries[i], flipped: step % 4 == 3))
                        i += 1
                    }
                }
                step += 1
            }

        case .broadsheet:
            if !isWide {
                for (idx, entry) in entries.enumerated() {
                    if isFirstBlock && idx == 0 {
                        out.append(.hero(entry))
                    } else {
                        out.append(.single(entry))
                    }
                }
            } else {
                var i = 0
                var spreadIndex = 0
                while i < entries.count {
                    let sliceEnd = min(i + 6, entries.count)
                    let group = Array(entries[i..<sliceEnd])
                    let lead = group[0]
                    let rail = group.count > 1 ? Array(group[1..<min(3, group.count)]) : []
                    let lower = group.count > 3 ? Array(group[3..<group.count]) : []
                    out.append(.broadsheet(lead: lead, rail: rail, lower: lower, showMastheadRule: isFirstBlock && spreadIndex == 0))
                    i = sliceEnd
                    spreadIndex += 1
                }
            }

        case .swiss:
            if !isWide {
                return entries.map { .single($0) }
            }
            var i = 0
            var step = 0
            while i < entries.count {
                if step % 2 == 0 {
                    out.append(.hero(entries[i]))
                    i += 1
                } else if i + 1 < entries.count {
                    out.append(.pair(entries[i], entries[i + 1]))
                    i += 2
                } else {
                    out.append(.hero(entries[i]))
                    i += 1
                }
                step += 1
            }

        case .tinted, .cover:
            let evenPairs = (style == .tinted && variant == "even-2")
            let cinemaStack = (style == .cover && variant == "even-cinema")
            if !isWide || cinemaStack {
                for (idx, entry) in entries.enumerated() {
                    if cinemaStack || (isFirstBlock && idx == 0) {
                        out.append(.hero(entry))
                    } else {
                        out.append(.single(entry))
                    }
                }
            } else {
                var i = 0
                if !evenPairs && isFirstBlock && !entries.isEmpty {
                    out.append(.hero(entries[0]))
                    i = 1
                }
                while i < entries.count {
                    if i + 1 < entries.count {
                        out.append(.pair(entries[i], entries[i + 1]))
                        i += 2
                    } else {
                        out.append(.hero(entries[i]))
                        i += 1
                    }
                }
            }

        case .mosaic:
            var i = 0
            while i < entries.count {
                let sliceEnd = min(i + 6, entries.count)
                let group = Array(entries[i..<sliceEnd])
                out.append(.mosaicHero(group[0]))
                if group.count >= 2 {
                    let pairEnd = min(3, group.count)
                    out.append(.mosaicPair(Array(group[1..<pairEnd])))
                }
                if group.count > 3 {
                    let lower = Array(group[3..<group.count])
                    if isWide {
                        out.append(.mosaicTriple(lower))
                    } else {
                        for item in lower {
                            out.append(.mosaicCompactRow(item))
                        }
                    }
                }
                i = sliceEnd
            }

        default:
            out = entries.map { .single($0) }
        }
        return out
    }
}
