//
//  FeedDetailMagazineView.swift
//  NewsBlur
//
//  All 16 independent Magazine (`sm_*`) story title presets matching build_grid_magazine_gallery.py (M1–M16),
//  with centered `sm_width` columns, 6 adaptive wide-screen spreads (`>= 680pt`), clean phone collapse,
//  cluster rows, and inline `StoryView` expansion on iPad/Mac.
//

import SwiftUI
import UIKit

/// Renders the centered Magazine sections (`before`, optional inline `StoryView`, and `after`) inside `FeedDetailGridView`.
struct FeedDetailMagazineContentView<StoryHeader: View, InlineBarHeader: View, NewStoriesHeader: View, LoadingFooter: View>: View {
    let interaction: FeedDetailInteraction
    @ObservedObject var cache: StoryCache
    let config: StoryMagazineConfig
    let palette: StoryCardPalette
    let reader: GeometryProxy
    let storyViewID: String
    @ViewBuilder let makeNewStoriesRow: (Bool) -> NewStoriesHeader
    @ViewBuilder let makeStoryView: () -> StoryHeader
    @ViewBuilder let makeInlineFeedBarHeader: () -> InlineBarHeader
    @ViewBuilder let makeLoadingView: () -> LoadingFooter

    init(
        interaction: FeedDetailInteraction,
        cache: StoryCache,
        config: StoryMagazineConfig,
        palette: StoryCardPalette,
        reader: GeometryProxy,
        storyViewID: String,
        @ViewBuilder makeNewStoriesRow: @escaping (Bool) -> NewStoriesHeader,
        @ViewBuilder makeStoryView: @escaping () -> StoryHeader,
        @ViewBuilder makeInlineFeedBarHeader: @escaping () -> InlineBarHeader,
        @ViewBuilder makeLoadingView: @escaping () -> LoadingFooter
    ) {
        self.interaction = interaction
        self.cache = cache
        self.config = config
        self.palette = palette
        self.reader = reader
        self.storyViewID = storyViewID
        self.makeNewStoriesRow = makeNewStoriesRow
        self.makeStoryView = makeStoryView
        self.makeInlineFeedBarHeader = makeInlineFeedBarHeader
        self.makeLoadingView = makeLoadingView
    }

    private var availableWidth: CGFloat { reader.size.width }
    private var isWide: Bool { availableWidth >= StoryMagazineLayout.wideBreakpoint }
    private var columnWidth: CGFloat {
        StoryMagazineLayout.resolvedColumnWidth(availableWidth: availableWidth, widthPref: config.widthPref)
    }
    private var hPad: CGFloat { StoryMagazineLayout.horizontalPadding(for: availableWidth) }
    private var compactFactor: CGFloat { config.spacingScale }
    private var isSundayVariant: Bool { config.layout == .broadsheet && config.variant == "sunday" }

    private var sectionGap: CGFloat {
        let base: CGFloat
        switch config.layout {
        case .standard: base = config.variant == "top-hero" ? (isWide ? 28 : 18) : 0
        case .index, .swiss: base = 0
        case .lead: base = isWide ? 18 : 12
        case .alternating: base = isWide ? 24 : 16
        case .quiet: base = 6
        case .digest, .tinted, .cover, .mosaic: base = isWide ? 14 : 11
        case .broadsheet: base = isSundayVariant ? (isWide ? 22 : 14) : (isWide ? 22 : 0)
        case .review: base = isWide ? 30 : 20
        case .masthead: base = isWide ? 16 : 12
        case .pullcard: base = isWide ? 15 : 12
        case .overlap: base = isWide ? 24 : 16
        case .lookbook: base = isWide ? 28 : 18
        }
        return (base * compactFactor).rounded()
    }

    var body: some View {
        LazyVStack(spacing: 0, pinnedViews: [.sectionHeaders]) {
            if cache.isPhoneOrCompact {
                let allStories = combinedCompactStories
                let chunks = StoryMagazineLayout.chunks(for: allStories,
                                                        isCluster: \.isClusterStory,
                                                        style: config.layout,
                                                        variant: config.variant,
                                                        isWide: isWide,
                                                        startingOrdinal: 0)
                makeNewStoriesRow(false)
                LazyVStack(alignment: .leading, spacing: sectionGap) {
                    if config.layout == .broadsheet && !isSundayVariant && !isWide && !chunks.isEmpty {
                        broadsheetMastheadRule
                    }
                    ForEach(Array(chunks.enumerated()), id: \.element.id) { idx, chunk in
                        renderChunk(chunk, isFirst: idx == 0, isLast: idx == chunks.count - 1)
                    }
                }
                .frame(width: columnWidth, alignment: .leading)
                .padding(.horizontal, hPad)
                .padding(.vertical, isWide ? 18 : 12)
                .frame(maxWidth: .infinity)
                makeNewStoriesRow(true)
                makeLoadingView()
            } else {
                let beforeChunks = StoryMagazineLayout.chunks(for: cache.before,
                                                              isCluster: \.isClusterStory,
                                                              style: config.layout,
                                                              variant: config.variant,
                                                              isWide: isWide,
                                                              startingOrdinal: 0)
                let beforeMainCount = cache.before.filter { !$0.isClusterStory }.count
                let afterStartOrdinal = beforeMainCount + (cache.selected == nil ? 0 : 1)
                let afterChunks = StoryMagazineLayout.chunks(for: cache.after,
                                                             isCluster: \.isClusterStory,
                                                             style: config.layout,
                                                             variant: config.variant,
                                                             isWide: isWide,
                                                             startingOrdinal: afterStartOrdinal)
                let isStoryVisiblyOpen = cache.selected != nil &&
                    cache.inlineStoryPhase != .collapsed &&
                    cache.inlineStoryPhase != .collapsing

                makeNewStoriesRow(false)

                if !beforeChunks.isEmpty {
                    LazyVStack(alignment: .leading, spacing: sectionGap) {
                        if config.layout == .broadsheet && !isSundayVariant && !isWide {
                            broadsheetMastheadRule
                        }
                        ForEach(Array(beforeChunks.enumerated()), id: \.element.id) { idx, chunk in
                            renderChunk(chunk, isFirst: idx == 0, isLast: idx == beforeChunks.count - 1 && afterChunks.isEmpty)
                        }
                    }
                    .frame(width: columnWidth, alignment: .leading)
                    .padding(.horizontal, hPad)
                    .padding(.top, isWide ? 18 : 12)
                    .padding(.bottom, cache.selected == nil && afterChunks.isEmpty ? (isWide ? 18 : 12) : 12)
                    .frame(maxWidth: .infinity)
                }

                if cache.selected != nil {
                    Section {
                        makeStoryView()
                            .frame(maxWidth: .infinity)
                            .id(storyViewID)
                    } header: {
                        makeInlineFeedBarHeader()
                    }
                }

                if !afterChunks.isEmpty {
                    LazyVStack(alignment: .leading, spacing: sectionGap) {
                        ForEach(Array(afterChunks.enumerated()), id: \.element.id) { idx, chunk in
                            renderChunk(chunk, isFirst: beforeChunks.isEmpty && idx == 0, isLast: idx == afterChunks.count - 1)
                        }
                    }
                    .frame(width: columnWidth, alignment: .leading)
                    .padding(.horizontal, hPad)
                    .padding(.top, isStoryVisiblyOpen ? 14 : 0)
                    .padding(.bottom, isWide ? 18 : 12)
                    .frame(maxWidth: .infinity)
                }

                makeNewStoriesRow(true)
                makeLoadingView()
            }
        }
    }

    private var combinedCompactStories: [Story] {
        if let selected = cache.selected {
            return cache.before + [selected] + cache.after
        }
        return cache.before + cache.after
    }

    private var broadsheetMastheadRule: some View {
        VStack(spacing: 2) {
            palette.text.frame(height: 2)
            palette.text.frame(height: 1)
        }
        .padding(.bottom, 10)
    }

    // MARK: - Chunk rendering

    @ViewBuilder
    private func renderChunk(_ chunk: StoryMagazineChunk<Story>, isFirst: Bool, isLast: Bool) -> some View {
        switch chunk {
        case .cluster(let story):
            shell(for: story, clipRadius: 8, allowSwipe: false) {
                StoryCardClusterRow(story: story, palette: palette, cache: cache,
                                    isCompact: !isWide, readStyle: config.readStyle)
            }
            .padding(.vertical, 3)

        case .single(let entry):
            renderSingle(entry, isFirst: isFirst, isLast: isLast)

        case .hero(let entry):
            renderHero(entry, isLast: isLast)

        case .broadsheet(let lead, let rail, let lower, let showRule):
            renderBroadsheetSpread(lead: lead, rail: rail, lower: lower, showRule: showRule, isLast: isLast)

        case .sundayFeature(let entry, let flipped):
            shell(for: entry.item, clipRadius: 4) {
                MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                      ordinal: entry.ordinal, isWide: isWide, columnWidth: columnWidth,
                                      role: flipped ? .sundayFlipped : .sundayFeature,
                                      isFirst: isFirst, isLast: isLast)
            }

        case .pair(let left, let right):
            renderPair(left: left, right: right, isLast: isLast)

        case .mosaicHero(let entry):
            shell(for: entry.item, clipRadius: 14, shadow: .card) {
                MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                      ordinal: entry.ordinal, isWide: isWide, columnWidth: columnWidth,
                                      role: .mosaicHero, isFirst: isFirst, isLast: isLast)
            }

        case .mosaicPair(let items):
            let gap: CGFloat = isWide ? 14 : 9
            HStack(alignment: .top, spacing: gap) {
                ForEach(items, id: \.item.id) { entry in
                    shell(for: entry.item, clipRadius: isWide ? 14 : 12, shadow: .card, fillHeight: true) {
                        MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                              ordinal: entry.ordinal, isWide: isWide,
                                              columnWidth: (columnWidth - gap) / 2,
                                              role: .mosaicPair, isFirst: false, isLast: false)
                    }
                    .frame(maxWidth: .infinity)
                }
                if items.count == 1 {
                    Color.clear.frame(maxWidth: .infinity)
                }
            }
            .fixedSize(horizontal: false, vertical: true)

        case .mosaicTriple(let items):
            let gap: CGFloat = 14
            HStack(alignment: .top, spacing: gap) {
                ForEach(items, id: \.item.id) { entry in
                    shell(for: entry.item, clipRadius: 14, shadow: .card, fillHeight: true) {
                        MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                              ordinal: entry.ordinal, isWide: true,
                                              columnWidth: (columnWidth - gap * 2) / 3,
                                              role: .mosaicTriple, isFirst: false, isLast: false)
                    }
                    .frame(maxWidth: .infinity)
                }
            }
            .fixedSize(horizontal: false, vertical: true)

        case .mosaicCompactRow(let entry):
            shell(for: entry.item, clipRadius: 12, shadow: .card) {
                MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                      ordinal: entry.ordinal, isWide: false, columnWidth: columnWidth,
                                      role: .mosaicCompactRow, isFirst: false, isLast: isLast)
            }
        }
    }

    @ViewBuilder
    private func renderSingle(_ entry: StoryMagazineChunk<Story>.Entry, isFirst: Bool, isLast: Bool) -> some View {
        let radius = clipRadius(for: config.layout, isWide: isWide)
        let shadow: StoryCardShadowStyle = {
            switch config.layout {
            case .digest: return config.variant == "flat" ? .none : .card
            case .masthead, .pullcard: return .card
            case .cover: return .floating
            default: return .none
            }
        }()
        shell(for: entry.item, clipRadius: radius, shadow: shadow) {
            MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                  ordinal: entry.ordinal, isWide: isWide, columnWidth: columnWidth,
                                  role: .standard, isFirst: isFirst, isLast: isLast)
        }
    }

    @ViewBuilder
    private func renderHero(_ entry: StoryMagazineChunk<Story>.Entry, isLast: Bool) -> some View {
        let radius: CGFloat = {
            switch config.layout {
            case .lead, .tinted: return 16
            case .cover: return isWide ? 18 : 15
            default: return 0
            }
        }()
        let shadow: StoryCardShadowStyle = config.layout == .lead ? .card : (config.layout == .cover ? .floating : .none)
        shell(for: entry.item, clipRadius: radius, shadow: shadow) {
            MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                  ordinal: entry.ordinal, isWide: isWide, columnWidth: columnWidth,
                                  role: .hero, isFirst: true, isLast: isLast)
        }
    }

    @ViewBuilder
    private func renderPair(left: StoryMagazineChunk<Story>.Entry,
                            right: StoryMagazineChunk<Story>.Entry,
                            isLast: Bool) -> some View {
        let gap: CGFloat = config.layout == .swiss ? 0 : (isSundayVariant ? 24 : 14)
        let radius: CGFloat = config.layout == .tinted ? 16 : (config.layout == .cover ? 15 : 0)
        let shadow: StoryCardShadowStyle = config.layout == .cover ? .floating : .none
        let role: MagazineStoryRole = isSundayVariant ? .sundayPair : .pair
        VStack(spacing: 0) {
            HStack(alignment: .top, spacing: gap) {
                shell(for: left.item, clipRadius: radius, shadow: shadow, fillHeight: true) {
                    MagazineStoryRenderer(story: left.item, cache: cache, config: config, palette: palette,
                                          ordinal: left.ordinal, isWide: isWide,
                                          columnWidth: (columnWidth - gap) / 2,
                                          role: role, isFirst: false, isLast: false)
                }
                .frame(maxWidth: .infinity)
                if config.layout == .swiss {
                    palette.text.frame(width: 1.5)
                }
                shell(for: right.item, clipRadius: radius, shadow: shadow, fillHeight: true) {
                    MagazineStoryRenderer(story: right.item, cache: cache, config: config, palette: palette,
                                          ordinal: right.ordinal, isWide: isWide,
                                          columnWidth: (columnWidth - gap) / 2,
                                          role: role, isFirst: false, isLast: false)
                }
                .frame(maxWidth: .infinity)
            }
            .fixedSize(horizontal: false, vertical: true)
            .if(config.layout == .swiss) { view in
                view
                    .overlay(alignment: .leading) { palette.text.frame(width: 1.5) }
                    .overlay(alignment: .trailing) { palette.text.frame(width: 1.5) }
                    .overlay(alignment: .bottom) { palette.text.frame(height: 1.5) }
            }
            if isSundayVariant && !isLast {
                palette.ruleStrong.frame(height: 1).padding(.top, (22 * compactFactor).rounded())
            }
        }
    }

    @ViewBuilder
    private func renderBroadsheetSpread(lead: StoryMagazineChunk<Story>.Entry,
                                        rail: [StoryMagazineChunk<Story>.Entry],
                                        lower: [StoryMagazineChunk<Story>.Entry],
                                        showRule: Bool,
                                        isLast: Bool) -> some View {
        let leadWidth = rail.isEmpty ? columnWidth : (columnWidth * (1.65 / 2.65)).rounded()
        VStack(alignment: .leading, spacing: (18 * compactFactor).rounded()) {
            if showRule {
                VStack(spacing: 2) {
                    palette.text.frame(height: 2)
                    palette.text.frame(height: 1)
                }
                .padding(.bottom, -6)
            } else {
                palette.ruleStrong.frame(height: 1)
            }

            // Upper 1.65fr : 1fr front page band
            HStack(alignment: .top, spacing: 0) {
                shell(for: lead.item, clipRadius: 2, fillHeight: true) {
                    MagazineStoryRenderer(story: lead.item, cache: cache, config: config, palette: palette,
                                          ordinal: lead.ordinal, isWide: true, columnWidth: leadWidth,
                                          role: .broadsheetLead, isFirst: true, isLast: false)
                }
                .frame(width: leadWidth)
                .padding(.trailing, rail.isEmpty ? 0 : 20)

                if !rail.isEmpty {
                    palette.ruleStrong.frame(width: 1)
                    VStack(alignment: .leading, spacing: 0) {
                        ForEach(Array(rail.enumerated()), id: \.element.item.id) { idx, entry in
                            shell(for: entry.item, clipRadius: 2) {
                                MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                                      ordinal: entry.ordinal, isWide: true,
                                                      columnWidth: max(160, columnWidth - leadWidth - 41),
                                                      role: .broadsheetRail, isFirst: idx == 0, isLast: idx == rail.count - 1)
                            }
                            .padding(.top, idx == 0 ? 0 : 12)
                            .padding(.bottom, idx == rail.count - 1 ? 0 : 12)
                            if idx < rail.count - 1 {
                                palette.rule.frame(height: 1)
                            }
                        }
                        Spacer(minLength: 0)
                    }
                    .padding(.leading, 20)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                }
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(.bottom, lower.isEmpty ? 0 : (18 * compactFactor).rounded())
            .overlay(alignment: .bottom) {
                if !lower.isEmpty || !isLast {
                    palette.ruleStrong.frame(height: 1)
                }
            }

            // Lower 3-column ruled strip
            if !lower.isEmpty {
                HStack(alignment: .top, spacing: 0) {
                    ForEach(Array(lower.enumerated()), id: \.element.item.id) { idx, entry in
                        shell(for: entry.item, clipRadius: 2, fillHeight: true) {
                            MagazineStoryRenderer(story: entry.item, cache: cache, config: config, palette: palette,
                                                  ordinal: entry.ordinal, isWide: true,
                                                  columnWidth: columnWidth / CGFloat(max(lower.count, 1)),
                                                  role: .broadsheetLower, isFirst: idx == 0, isLast: idx == lower.count - 1)
                        }
                        .padding(.leading, idx == 0 ? 0 : 16)
                        .padding(.trailing, idx == lower.count - 1 ? 0 : 16)
                        .frame(maxWidth: .infinity)
                        if idx < lower.count - 1 {
                            palette.rule.frame(width: 1)
                        }
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private func clipRadius(for layout: StoryMagazineStyle, isWide: Bool) -> CGFloat {
        switch layout {
        case .digest: return isWide ? 16 : 14
        case .masthead: return 13
        case .tinted: return 16
        case .pullcard: return 14
        case .cover: return 15
        default: return 0
        }
    }

    private func shell<Content: View>(for story: Story,
                                      clipRadius: CGFloat,
                                      shadow: StoryCardShadowStyle = .none,
                                      allowSwipe: Bool = true,
                                      fillHeight: Bool = false,
                                      @ViewBuilder content: @escaping () -> Content) -> some View {
        StoryCardInteractiveShell(story: story,
                                  cache: cache,
                                  interaction: interaction,
                                  reader: reader,
                                  clipRadius: clipRadius,
                                  shadowStyle: shadow,
                                  palette: palette,
                                  readStyle: config.readStyle,
                                  allowSwipe: allowSwipe,
                                  fillHeight: fillHeight,
                                  content: content)
            .id(story.id)
    }
}

private enum MagazineStoryRole {
    case standard
    case hero
    case pair
    case broadsheetLead
    case broadsheetRail
    case broadsheetLower
    case sundayFeature
    case sundayFlipped
    case sundayPair
    case mosaicHero
    case mosaicPair
    case mosaicTriple
    case mosaicCompactRow
}

/// Renders an individual Magazine story slot across all 16 presets (`M1`–`M16`).
private struct MagazineStoryRenderer: View {
    @ObservedObject var story: Story
    let cache: StoryCache
    let config: StoryMagazineConfig
    let palette: StoryCardPalette
    let ordinal: Int
    let isWide: Bool
    let columnWidth: CGFloat
    let role: MagazineStoryRole
    let isFirst: Bool
    let isLast: Bool
    @Environment(\.accessibilityReduceMotion) private var accessibilityReduceMotion

    private var readFadeAnimation: Animation? {
        StoryReadFade.animation(reduceMotion: accessibilityReduceMotion)
    }

    private var colors: (primary: UIColor, secondary: UIColor) { palette.siteColors(for: story) }
    private var ink: Color { text.site(colors.primary) }
    private var isRiver: Bool { story.feed?.isRiverOrSocial == true }
    private var fadeOpacity: Double { palette.readOpacity(style: config.readStyle, isRead: story.isRead) }
    private var effectiveWeight: String {
        StoryCardFonts.effectiveTitleWeight(config.titleWeight, isRead: story.isRead, readStyle: config.readStyle)
    }

    private var text: StoryCardText {
        let surface: UIColor
        switch config.layout {
        case .lead where role == .hero, .alternating where previewImage == nil,
             .digest, .masthead, .pullcard, .mosaic, .overlap:
            surface = palette.cardUI
        case .broadsheet where config.variant == "sunday" && role != .sundayPair && previewImage == nil:
            surface = palette.softUI
        case .tinted:
            surface = palette.siteTintUI(colors.primary)
        default:
            surface = palette.canvasUI
        }
        return StoryCardText(palette: palette, background: surface, opacity: 1.0)
    }

    private var titleColor: Color { text.tone(config.titleColor) }
    private var metaColor: Color { text.tone(config.metaColor) }
    private var previewColor: Color { text.tone(config.previewColor) }
    private var fontOffset: CGFloat { cache.settings.fontSize.offset * 0.8 }
    private var compactFactor: CGFloat { config.spacingScale }
    private var previewText: String {
        let raw = story.longContent.isEmpty ? story.shortContent : story.longContent
        return raw.replacingOccurrences(of: "\n", with: " ").trimmingCharacters(in: .whitespacesAndNewlines)
    }
    private var tagText: String { config.showTag ? story.firstTag : "" }
    private var authorText: String { config.showAuthor ? story.author.trimmingCharacters(in: .whitespacesAndNewlines) : "" }
    private var siteAndTag: String {
        [isRiver && config.showSite ? (story.feed?.name ?? "") : "", tagText]
            .filter { !$0.isEmpty }.joined(separator: " · ")
    }
    private var previewImage: UIImage? {
        guard config.showsImages,
              let image = cache.appDelegate.cachedImage(forStoryHash: story.hash),
              image.isKind(of: UIImage.self) else {
            return nil
        }
        return image
    }

    private func tSize(_ base: CGFloat) -> CGFloat { base * config.titleScale + fontOffset }
    private func pSize(_ base: CGFloat) -> CGFloat { base * config.previewScale + fontOffset * 0.6 }
    private func mSize(_ base: CGFloat) -> CGFloat { StoryCardFonts.bylineSize(base, choice: config.metaSize) }

    /// Preserve the accents drawn inside the copy of these layouts. For other choices
    /// StoryCardPalette.swift adds the requested site bar beside the complete story.
    private var outerBar: String {
        switch config.layout {
        case .standard: return "none"
        case .lead where role == .hero: return "none"
        case .alternating, .masthead: return config.bar == "rule" ? "none" : config.bar
        case .broadsheet where config.variant == "sunday" && isWide && (role == .sundayFeature || role == .sundayFlipped):
            return config.bar == "rule" ? "none" : config.bar
        case .pullcard: return config.bar == "spine" ? "none" : config.bar
        default: return config.bar
        }
    }

    private var selectionRingRadius: CGFloat? {
        switch config.layout {
        case .lead where role == .hero: return 16
        case .digest: return isWide ? 16 : 14
        case .masthead: return 13
        case .tinted: return 16
        case .pullcard: return 14
        case .cover: return role == .hero && isWide ? 18 : 15
        case .mosaic:
            switch role {
            case .mosaicHero, .mosaicTriple: return 14
            case .mosaicPair: return isWide ? 14 : 12
            default: return 12
            }
        case .overlap where previewImage == nil:
            return isWide ? 14 : 12
        default:
            return nil
        }
    }

    @ViewBuilder
    private var storyContent: some View {
        switch config.layout {
        case .standard:
            if config.variant == "top-hero" { m4Showcase } else { m1Standard }
        case .lead: role == .hero ? AnyView(m2Hero) : AnyView(m2Stream)
        case .alternating: m3Alternating
        case .quiet: m5Quiet
        case .digest: m6Digest
        case .broadsheet:
            if config.variant == "sunday" { m9Sunday } else { m7Broadsheet }
        case .review: m8Review
        case .index: m10Index
        case .swiss: mSwiss
        case .masthead: m11Masthead
        case .tinted: role == .hero ? AnyView(m12Hero) : AnyView(m12PairOrSingle)
        case .pullcard: m13PullCard
        case .cover: m14Cover
        case .mosaic: m15Mosaic
        case .overlap: m16Overlap
        case .lookbook: mLookbook
        }
    }

    @ViewBuilder
    private var bottomDivider: some View {
        switch config.layout {
        case .standard:
            if config.variant == "top-hero" {
                if !isLast {
                    palette.rule.frame(height: 1)
                        .padding(.top, ((isWide ? 24 : 16) * compactFactor).rounded())
                }
            } else if !isLast {
                palette.rule.frame(height: 1)
                    .padding(.top, ((isWide ? 20 : 14) * compactFactor).rounded())
            }
        case .lead where role != .hero:
            if !isLast {
                palette.rule.frame(height: 1)
                    .padding(.top, ((isWide ? 14 : 11) * compactFactor).rounded())
            }
        case .alternating:
            if previewImage != nil && !isLast {
                palette.rule.frame(height: 1)
                    .padding(.top, ((isWide ? 22 : 14) * compactFactor).rounded())
            }
        case .broadsheet where config.variant == "sunday":
            let isFeature = role == .sundayFeature || role == .sundayFlipped
            if isFeature && isWide {
                if previewImage != nil && !isLast {
                    palette.ruleStrong.frame(height: 1)
                        .padding(.top, (22 * compactFactor).rounded())
                }
            } else if !isWide && !isLast {
                palette.ruleStrong.frame(height: 1)
                    .padding(.top, (9 * compactFactor).rounded() + 8)
            }
        case .broadsheet:
            let isLead = role == .broadsheetLead || role == .hero
            if !isWide && !isLast {
                (isLead ? palette.ruleStrong : palette.rule).frame(height: 1)
                    .padding(.top, (12 * compactFactor).rounded())
            }
        case .review:
            if !isLast {
                palette.rule.frame(height: 1)
                    .padding(.top, ((isWide ? 26 : 18) * compactFactor).rounded())
            }
        case .index:
            if !isLast {
                palette.ruleStrong.frame(height: 1)
            }
        case .lookbook:
            if config.variant != "dark-mat" && !isLast {
                palette.rule.frame(height: 1)
                    .padding(.top, ((isWide ? 26 : 18) * compactFactor).rounded())
            }
        default:
            EmptyView()
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            storyContent
                .frame(maxWidth: .infinity, alignment: .leading)
                .storySiteBar(outerBar, colors: colors)
                .compositingGroup()
                .opacity(fadeOpacity)
                .animation(readFadeAnimation, value: fadeOpacity)
                .animation(readFadeAnimation, value: story.isRead)
                .if(config.layout == .swiss && role != .pair) { view in
                    // Keep Swiss editorial grid borders crisp outside the faded story.
                    view
                        .overlay(alignment: .top) { if isFirst { palette.text.frame(height: 1.5) } }
                        .overlay(alignment: .leading) { palette.text.frame(width: 1.5) }
                        .overlay(alignment: .trailing) { palette.text.frame(width: 1.5) }
                        .overlay(alignment: .bottom) { palette.text.frame(height: 1.5) }
                }
                .if(selectionRingRadius != nil) { view in
                    view.storySelectionRing(selected: story.isSelected, color: colors.primary,
                                            cornerRadius: selectionRingRadius ?? 0)
                }
                .overlayPreferenceValue(MagazineOverlapSheetBoundsKey.self) { anchor in
                    if story.isSelected, let anchor {
                        GeometryReader { proxy in
                            let rect = proxy[anchor]
                            let sheetRadius: CGFloat = isWide ? 14 : 12
                            RoundedRectangle(cornerRadius: sheetRadius, style: .continuous)
                                .strokeBorder(Color(StoryRowLayout.selectionRing(siteColor: colors.primary)), lineWidth: 2)
                                .frame(width: rect.width, height: rect.height)
                                .offset(x: rect.minX, y: rect.minY)
                        }
                    }
                }
            bottomDivider
        }
    }

    // MARK: - Shared sub-bars & metadata

    private var insetBar: some View {
        Capsule().fill(Color(colors.primary)).frame(width: 3)
    }

    private var spineBar: some View {
        Capsule()
            .fill(LinearGradient(colors: [Color(colors.primary), Color(colors.secondary)],
                                 startPoint: .top, endPoint: .bottom))
            .frame(width: 5)
    }

    private func accentTick(width: CGFloat = 28, height: CGFloat = 3, rounded: Bool = true) -> some View {
        Group {
            if rounded {
                Capsule().fill(Color(colors.primary))
            } else {
                Rectangle().fill(Color(colors.primary))
            }
        }
        .frame(width: width, height: height)
    }

    @ViewBuilder
    private func authorAndTagLine(prefixBy: Bool = false, pillTag: Bool = true) -> some View {
        let author = prefixBy ? StoryCardFonts.byAuthor(authorText) : authorText
        let tag = tagText
        if !author.isEmpty || !tag.isEmpty {
            HStack(spacing: 6) {
                if !author.isEmpty {
                    Text(author)
                        .font(StoryCardFonts.sans(weight: "regular", size: mSize(11.2)))
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .truncationMode(.tail)
                }
                if !author.isEmpty && !tag.isEmpty {
                    Text("·")
                        .font(StoryCardFonts.sans(weight: "regular", size: mSize(11.2)))
                        .foregroundColor(metaColor)
                }
                if !tag.isEmpty {
                    if pillTag {
                        StoryCardTagPill(text: tag, background: palette.pillBg, foreground: text.secondary,
                                         fontSize: mSize(9.5))
                    } else {
                        Text(tag)
                            .font(StoryCardFonts.sans(weight: "medium", size: mSize(11.0)))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                }
            }
        }
    }

    private func resolvedSideIsLeft(defaultLeft: Bool) -> Bool {
        switch config.imagePlacement {
        case "left": return true
        case "right": return false
        case "alt": return ordinal % 2 == 1
        default: return defaultLeft
        }
    }

    // MARK: - M1 Standard (NewsBlur centered editorial rows)

    private var m1Standard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: isWide ? 3 : 2)
        let topImage = !isWide || config.imagePlacement == "top"
        let leftImage = resolvedSideIsLeft(defaultLeft: false)
        let copy = HStack(alignment: .top, spacing: 11) {
            if config.bar == "inset" { insetBar }
            if config.bar == "spine" { spineBar }
            VStack(alignment: .leading, spacing: (7 * compactFactor).rounded()) {
                if config.bar == "rule" { accentTick() }
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: 14, siteFontSize: mSize(11.5),
                                 timeFontSize: mSize(11), timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 20 : 17)))
                    .foregroundColor(titleColor)
                    .lineSpacing(2)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.8 : 12.8)))
                        .foregroundColor(previewColor)
                        .lineSpacing(3)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                authorAndTagLine(pillTag: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .fixedSize(horizontal: false, vertical: true)

        return Group {
            if topImage {
                VStack(alignment: .leading, spacing: 10) {
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: 10,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                    copy
                }
            } else {
                HStack(alignment: .top, spacing: 22) {
                    if leftImage, let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 10,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: min(244, columnWidth * 0.34))
                    }
                    copy
                    if !leftImage, let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 10,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: min(244, columnWidth * 0.34))
                    }
                }
            }
        }
        .padding(.top, isFirst ? 4 : ((isWide ? 20 : 14) * compactFactor).rounded())
        .padding(.bottom, isLast ? 6 : 0)
    }

    // MARK: - M2 Lead + Stream (NewsBlur · adaptive hero + left-thumb stream)

    private var m2Hero: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 3)
        return VStack(alignment: .leading, spacing: 0) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: isWide ? 16.0 / 7.6 : 16.0 / 10.0,
                                    cornerRadius: 0, palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
            }
            HStack(alignment: .top, spacing: 12) {
                if config.bar == "inset" { insetBar }
                if config.bar == "spine" { spineBar }
                VStack(alignment: .leading, spacing: (8 * compactFactor).rounded()) {
                    if config.bar == "rule" { accentTick() }
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: 14, siteFontSize: mSize(11.5),
                                     timeFontSize: mSize(11), timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 25 : 18.5)))
                        .foregroundColor(titleColor)
                        .lineSpacing(2)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 14.5 : 12.5)))
                            .foregroundColor(previewColor)
                            .lineSpacing(3)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    authorAndTagLine(prefixBy: true, pillTag: true)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .fixedSize(horizontal: false, vertical: true)
            .padding(.horizontal, isWide ? 22 : 13)
            .padding(.vertical, isWide ? 19 : 13)
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    private var m2Stream: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 2)
        let leftImage = resolvedSideIsLeft(defaultLeft: true)
        let imgWidth: CGFloat = isWide ? min(204, columnWidth * 0.28) : 104
        let imgRatio: CGFloat = isWide ? 16.0 / 10.0 : 4.0 / 3.0
        let copy = VStack(alignment: .leading, spacing: (isWide ? 6 : 4.5) * compactFactor) {
            StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                             isRiver: isRiver, showSite: config.showSite,
                             showDot: config.showDot, showTime: config.showTime,
                             showSiteIcon: config.showSiteIcon,
                             faviconSize: isWide ? 14 : 12,
                             siteFontSize: mSize(isWide ? 11.5 : 10.2),
                             timeFontSize: mSize(isWide ? 11 : 9.8), timeColor: metaColor)
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 17.5 : 14)))
                .foregroundColor(titleColor)
                .lineSpacing(1.5)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13 : 11.8)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            authorAndTagLine(pillTag: false)
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return HStack(alignment: isWide ? .center : .top, spacing: isWide ? 18 : 11) {
            if leftImage, let img {
                StoryCardImagePlate(image: img, aspectRatio: imgRatio, cornerRadius: 9,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
                    .frame(width: imgWidth)
            }
            copy
            if !leftImage, let img {
                StoryCardImagePlate(image: img, aspectRatio: imgRatio, cornerRadius: 9,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
                    .frame(width: imgWidth)
            }
        }
    }

    // MARK: - M3 Alternating Zigzag (NewsBlur)

    private var m3Alternating: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 3)
        let flip = config.imagePlacement == "right" || (config.imagePlacement == "alt" && ordinal % 2 == 0)
        let copy = VStack(alignment: .leading, spacing: (9 * compactFactor).rounded()) {
            if config.bar == "rule" { accentTick(width: 28, height: 3) }
            StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                             isRiver: isRiver, showSite: config.showSite,
                             showDot: config.showDot, showTime: config.showTime,
                             showSiteIcon: config.showSiteIcon,
                             faviconSize: 14, siteFontSize: mSize(11.5),
                             timeFontSize: mSize(11), timeColor: metaColor)
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 20 : 16.5)))
                .foregroundColor(titleColor)
                .lineSpacing(2)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.5 : 12.5)))
                    .foregroundColor(previewColor)
                    .lineSpacing(3)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            authorAndTagLine(prefixBy: true, pillTag: false)
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return Group {
            if let img {
                if isWide && config.imagePlacement != "top" {
                    HStack(alignment: .center, spacing: 24) {
                        if !flip {
                            StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.5, cornerRadius: 12,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                                .frame(maxWidth: .infinity)
                        }
                        copy.frame(maxWidth: .infinity)
                        if flip {
                            StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.5, cornerRadius: 12,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                                .frame(maxWidth: .infinity)
                        }
                    }
                } else {
                    VStack(alignment: .leading, spacing: 10) {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 12,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                        copy
                    }
                }
            } else {
                copy
                    .padding(.horizontal, isWide ? 22 : 15)
                    .padding(.vertical, isWide ? 18 : 13)
                    .background(palette.card)
                    .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
            }
        }
    }

    // MARK: - M4 Showcase (Plain · full-width 16:9 photo-first stream)

    private var m4Showcase: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 3)
        return VStack(alignment: .leading, spacing: (isWide ? 11 : 8) * compactFactor) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: 13,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
            }
            VStack(alignment: .leading, spacing: (7 * compactFactor).rounded()) {
                if config.bar == "rule" { accentTick() }
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: 13, siteFontSize: mSize(10.5),
                                 siteColor: metaColor, uppercaseSite: true,
                                 timeFontSize: mSize(10.5), timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 22 : 17.5)))
                    .kerning(-0.25)
                    .foregroundColor(titleColor)
                    .lineSpacing(2)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 14.2 : 12.8)))
                        .foregroundColor(previewColor)
                        .lineSpacing(3.2)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                authorAndTagLine(pillTag: false)
            }
        }
    }

    // MARK: - M5 Quiet Essay (Plain · whisper-quiet longform calm)

    @ViewBuilder
    private func quietBylinePair(_ first: String, _ second: String, keepDate: Bool = false) -> some View {
        if !first.isEmpty || !second.isEmpty {
            HStack(spacing: 4) {
                if !first.isEmpty { Text(first) }
                if !first.isEmpty && !second.isEmpty { Text("·") }
                if !second.isEmpty {
                    Text(second).layoutPriority(keepDate ? 1 : 0)
                }
            }
        }
    }

    // FeedDetailMagazineView.swift reserves the date and the initials of each source before
    // assigning space to a long author. A regular HStack can grow past the row at XL type.
    private struct QuietCredits: Layout {
        let sourceMinimum: CGFloat

        func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
            let sizes = subviews.map { $0.sizeThatFits(.unspecified) }
            let width = sizes.reduce(0) { $0 + $1.width }
            return CGSize(width: min(proposal.width ?? width, width), height: sizes.map(\.height).max() ?? 0)
        }

        func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
            let author = subviews[1].sizeThatFits(.unspecified).width
            let natural = subviews[0].sizeThatFits(.unspecified).width
            let source = min(bounds.width, natural, max(sourceMinimum, bounds.width - author))
            let sourceProposal = ProposedViewSize(width: source, height: bounds.height)
            let used = min(bounds.width, subviews[0].sizeThatFits(sourceProposal).width)
            subviews[0].place(at: CGPoint(x: bounds.minX, y: bounds.midY), anchor: .leading,
                              proposal: sourceProposal)
            subviews[1].place(at: CGPoint(x: bounds.minX + used, y: bounds.midY), anchor: .leading,
                              proposal: ProposedViewSize(width: bounds.width - used, height: bounds.height))
        }
    }

    private func quietSources(site: String, minimumSiteWidth: CGFloat?) -> some View {
        HStack(spacing: 0.5) {
            if !site.isEmpty { Text(site).frame(minWidth: minimumSiteWidth, alignment: .leading) }
            if !site.isEmpty && !tagText.isEmpty { Text("·") }
            if !tagText.isEmpty { Text(tagText) }
            Text("·")
        }
    }

    private func quietPhoneByline(site: String, time: String) -> some View {
        let count = [site, tagText].filter { !$0.isEmpty }.count
        return HStack(spacing: 1) {
            if count > 0 && !authorText.isEmpty {
                QuietCredits(sourceMinimum: CGFloat(count) * mSize(11.5) * 2.05) {
                    ViewThatFits(in: .horizontal) {
                        quietSources(site: site, minimumSiteWidth: nil)
                            .fixedSize(horizontal: true, vertical: false)
                        quietSources(site: site, minimumSiteWidth: mSize(11.5) * 1.9)
                    }
                    Text(authorText).padding(.leading, 0.5)
                }
            } else if !authorText.isEmpty {
                Text(authorText)
            } else {
                quietBylinePair(site, tagText)
            }
            if !time.isEmpty {
                if count > 0 || !authorText.isEmpty { Text("·") }
                Text(time).fixedSize()
            }
        }
    }

    private var m5Quiet: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: isWide ? 4 : 3)
        let showIcon = config.showSiteIcon && story.feed != nil
        let site = isRiver && config.showSite ? (story.feed?.name ?? "") : ""
        let time = config.showTime ? story.dateString : ""
        let metaParts = [site, tagText, authorText, time].filter { !$0.isEmpty }
        let quietTitleWeight = story.isRead ? "regular" : effectiveWeight
        let copy = VStack(alignment: .leading, spacing: (8 * compactFactor).rounded()) {
            Text(story.title)
                .font(StoryCardFonts.serif(weight: quietTitleWeight, size: tSize(isWide ? 22 : 18)))
                .foregroundColor(titleColor)
                .lineSpacing(3.0)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if showIcon || !metaParts.isEmpty || story.isSaved || story.isShared || (config.showDot && story.isReadAvailable && !story.isRead) {
                HStack(spacing: 6) {
                    if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6) }
                    if showIcon {
                        StoryCardFavicon(story: story, primaryColor: colors.primary, size: 13)
                    }
                    if !metaParts.isEmpty {
                        ViewThatFits(in: .horizontal) {
                            Text(metaParts.joined(separator: " · "))
                            if cache.isPhone {
                                quietPhoneByline(site: site, time: time)
                            } else {
                                VStack(alignment: .leading, spacing: 2) {
                                    quietBylinePair(site, tagText)
                                    quietBylinePair(authorText, time, keepDate: true)
                                }
                            }
                        }
                        .font(StoryCardFonts.sans(weight: "regular", size: mSize(11.5)))
                        .monospacedDigit()
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .truncationMode(.tail)
                    }
                    StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                }
            }
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.8 : 12.6)))
                    .foregroundColor(previewColor)
                    .lineSpacing(4)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return Group {
            if isWide && config.imagePlacement != "top" {
                let left = resolvedSideIsLeft(defaultLeft: false)
                HStack(alignment: .top, spacing: 26) {
                    if left, let img {
                        StoryCardImagePlate(image: img, aspectRatio: 4.0 / 3.0, cornerRadius: 10,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: 172)
                            .padding(.top, 4)
                    }
                    copy
                    if !left, let img {
                        StoryCardImagePlate(image: img, aspectRatio: 4.0 / 3.0, cornerRadius: 10,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: 172)
                            .padding(.top, 4)
                    }
                }
            } else {
                VStack(alignment: .leading, spacing: 10) {
                    copy
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.5, cornerRadius: 10,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                }
            }
        }
        .padding(.vertical, ((isWide ? 20 : 14) * compactFactor).rounded())
    }

    // MARK: - M6 Digest Stack (Plain · elevated concentric dossier cards)

    private var m6Digest: some View {
        let img = previewImage
        let outerR: CGFloat = isWide ? 16 : 14
        let innerR: CGFloat = isWide ? 10 : 8
        let pLines = config.previewLineLimit(defaultLines: isWide ? 3 : 2)
        let copy = VStack(alignment: .leading, spacing: (7 * compactFactor).rounded()) {
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 18.5 : 15.5)))
                .foregroundColor(titleColor)
                .lineSpacing(1.8)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.4 : 12.2)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.6)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !tagText.isEmpty {
                StoryCardTagPill(text: tagText, background: palette.pillBg, foreground: text.secondary,
                                 fontSize: mSize(9.5))
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        let showDigestIcon = config.showSiteIcon && story.feed != nil
        let showDigestSite = isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty
        let hasDigestDot = config.showDot && story.isReadAvailable && !story.isRead
        let hasDigestHeader = showDigestIcon || showDigestSite || !authorText.isEmpty
            || hasDigestDot || story.isSaved || story.isShared
            || (config.showTime && !story.dateString.isEmpty)

        return VStack(alignment: .leading, spacing: (11 * compactFactor).rounded()) {
            if hasDigestHeader {
                HStack(spacing: 6) {
                    if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 7) }
                    if showDigestIcon {
                        StoryCardFavicon(story: story, primaryColor: colors.primary, size: 14)
                    }
                    if showDigestSite {
                        Text(story.feed?.name ?? "")
                            .font(StoryCardFonts.sans(weight: "semibold", size: mSize(11.5)))
                            .foregroundColor(text.secondary)
                            .lineLimit(1)
                    }
                    if !authorText.isEmpty {
                        Text(showDigestSite ? "· \(authorText)" : authorText)
                            .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    Spacer(minLength: 4)
                    StoryCardSavedBadges(story: story, palette: palette, size: 10)
                    if config.showTime && !story.dateString.isEmpty {
                        Text(story.dateString)
                            .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                            .monospacedDigit()
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .fixedSize(horizontal: true, vertical: false)
                    }
                }
                .padding(.bottom, 8)
                .overlay(alignment: .bottom) { palette.border.frame(height: 1) }
            }

            if isWide && config.imagePlacement != "top" {
                let left = resolvedSideIsLeft(defaultLeft: false)
                HStack(alignment: .top, spacing: 18) {
                    if left, let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.5, cornerRadius: innerR,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: min(200, columnWidth * 0.29))
                    }
                    copy
                    if !left, let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.5, cornerRadius: innerR,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: min(200, columnWidth * 0.29))
                    }
                }
            } else {
                VStack(alignment: .leading, spacing: 9) {
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: innerR,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                    copy
                }
            }
        }
        .padding(.horizontal, isWide ? 16 : 12)
        .padding(.vertical, isWide ? 14 : 11)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: outerR, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: outerR, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - M7 Broadsheet (Print · newspaper front page)

    private var m7Broadsheet: some View {
        let img = previewImage
        let isLead = role == .broadsheetLead || role == .hero
        let isRail = role == .broadsheetRail
        let isLower = role == .broadsheetLower
        let titleBase: CGFloat = isLead ? (isWide ? 27 : 20) : (isRail ? 16 : (isLower ? 15 : 16.5))
        let previewBase: CGFloat = isLead ? 14 : 12
        let ratio: CGFloat = isLead ? 16.0 / 9.2 : (isRail ? 16.0 / 8.0 : 16.0 / 9.5)
        let defaultLines = isLead ? 3 : (isRail ? 2 : (img == nil ? 6 : 3))
        let pLines = config.previewLineLimit(defaultLines: defaultLines)
        let showIcon = config.showSiteIcon && story.feed != nil
        let kickerLeft = siteAndTag
        let hasBroadsheetDot = config.showDot && !isLead && story.isReadAvailable && !story.isRead
        let hasBroadsheetHeader = showIcon || !kickerLeft.isEmpty || hasBroadsheetDot || (config.showTime && !story.dateString.isEmpty)
        return VStack(alignment: .leading, spacing: isLead ? 9 : 6) {
            if hasBroadsheetHeader {
                HStack(spacing: 6) {
                    if showIcon {
                        StoryCardFavicon(story: story, primaryColor: colors.primary, size: 13)
                    }
                    if !kickerLeft.isEmpty {
                        Text(kickerLeft.uppercased())
                            .font(StoryCardFonts.sans(weight: "bold", size: mSize(9.8)))
                            .kerning(0.95)
                            .foregroundColor(ink)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    Spacer(minLength: 4)
                    if config.showDot && !isLead {
                        StoryCardUnreadDot(story: story, palette: palette, size: 6)
                    }
                    if config.showTime && !story.dateString.isEmpty {
                        Text(story.dateString)
                            .font(StoryCardFonts.sans(weight: "semibold", size: mSize(9.5)))
                            .monospacedDigit()
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .fixedSize(horizontal: true, vertical: false)
                    }
                }
            }
            Text(story.title)
                .font(StoryCardFonts.serif(weight: effectiveWeight, size: tSize(titleBase)))
                .foregroundColor(titleColor)
                .lineSpacing(isLead ? 2.0 : 1.5)
                .lineLimit(isLead ? 4 : 3)
                .fixedSize(horizontal: false, vertical: true)
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: ratio, cornerRadius: 2,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
            }
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.serif(weight: "regular", size: pSize(previewBase)))
                    .foregroundColor(previewColor)
                    .lineSpacing(isLead ? 3.0 : 2.2)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if isLower { Spacer(minLength: 0) }
            let byline = StoryCardFonts.byAuthor(authorText)
            if !byline.isEmpty || (isLead && config.showDot) || story.isSaved || story.isShared {
                HStack(spacing: 6) {
                    if !byline.isEmpty {
                        Text(byline)
                            .font(StoryCardFonts.serif(weight: "regular", italic: true, size: mSize(11)))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                    if isLead && config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6.5) }
                    StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                }
                .padding(.top, 1)
            }
        }
        .padding(.top, !isWide && !isFirst ? (12 * compactFactor).rounded() : 0)
        .frame(maxHeight: isLower || isLead ? .infinity : nil, alignment: .topLeading)
    }

    // MARK: - M8 Literary Review (Print · centered italic Chronicle serif + ornament)

    private var m8Review: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 3)
        let showIcon = config.showSiteIcon && story.feed != nil
        let kicker = siteAndTag
        let byParts = [StoryCardFonts.byAuthor(authorText), config.showTime ? story.dateString : ""]
            .filter { !$0.isEmpty }
        return VStack(spacing: 0) {
            VStack(spacing: (10 * compactFactor).rounded()) {
                if showIcon || !kicker.isEmpty {
                    HStack(spacing: 6) {
                        if showIcon {
                            StoryCardFavicon(story: story, primaryColor: colors.primary, size: 13)
                        }
                        if !kicker.isEmpty {
                            Text(kicker.uppercased())
                                .font(StoryCardFonts.sans(weight: "bold", size: mSize(10)))
                                .kerning(1.5)
                                .foregroundColor(ink)
                                .multilineTextAlignment(.center)
                                .lineLimit(1)
                        }
                    }
                }
                Text(story.title)
                    .font(StoryCardFonts.serif(weight: effectiveWeight,
                                               italic: config.variant != "upright", size: tSize(isWide ? 24 : 18.5)))
                    .foregroundColor(titleColor)
                    .multilineTextAlignment(.center)
                    .lineSpacing(2.6)
                    .frame(maxWidth: 520)
                    .fixedSize(horizontal: false, vertical: true)
                palette.ruleStrong.frame(width: 34, height: 1)
                    .padding(.vertical, 2)
                if let img {
                    StoryCardImagePlate(image: img, aspectRatio: 3.0 / 1.85, cornerRadius: 2,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                        .frame(maxWidth: isWide ? columnWidth * 0.88 : .infinity)
                        .padding(.vertical, 3)
                }
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.serif(weight: "regular", size: pSize(isWide ? 13.8 : 12.4)))
                        .foregroundColor(previewColor)
                        .multilineTextAlignment(.center)
                        .lineSpacing(3.6)
                        .lineLimit(pLines)
                        .frame(maxWidth: 520)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !byParts.isEmpty || story.isSaved || (config.showDot && story.isReadAvailable && !story.isRead) {
                    HStack(spacing: 6) {
                        if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6) }
                        if !byParts.isEmpty {
                            Text(byParts.joined(separator: " · ").uppercased())
                                .font(StoryCardFonts.sans(weight: "medium", size: mSize(10.2)))
                                .kerning(0.85)
                                .monospacedDigit()
                                .foregroundColor(metaColor)
                                .lineLimit(1)
                        }
                        StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                    }
                }
            }
            .frame(maxWidth: .infinity)
        }
    }

    // MARK: - M9 Sunday Supplement (Print · adaptive 1-2-1-2 asymmetric serif cadence)

    private var m9Sunday: some View {
        let img = previewImage
        let isFeature = role == .sundayFeature || role == .sundayFlipped
        let isFlipped = role == .sundayFlipped
        if isFeature && isWide {
            let pLines = config.previewLineLimit(defaultLines: 4)
            let copy = VStack(alignment: .leading, spacing: (10 * compactFactor).rounded()) {
                if config.bar == "rule" { accentTick(width: 32, height: 2.5, rounded: false) }
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: 14, siteFontSize: mSize(11.5),
                                 timeFontSize: mSize(11), timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.serif(weight: effectiveWeight, size: tSize(24)))
                    .foregroundColor(titleColor)
                    .lineSpacing(2.2)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.serif(weight: "regular", size: pSize(13.8)))
                        .foregroundColor(previewColor)
                        .lineSpacing(3.2)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                authorAndTagLine(prefixBy: true, pillTag: false)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            return AnyView(Group {
                if let img {
                    let imgW = ((columnWidth - 24) * (1.25 / 2.25)).rounded()
                    HStack(alignment: .center, spacing: 24) {
                        if !isFlipped {
                            StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.5, cornerRadius: 4,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                                .frame(width: imgW)
                        }
                        copy
                        if isFlipped {
                            StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.5, cornerRadius: 4,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                                .frame(width: imgW)
                        }
                    }
                } else {
                    HStack(spacing: 0) {
                        Color(colors.primary).frame(width: 4)
                        copy.padding(.horizontal, 24).padding(.vertical, 20)
                    }
                    .background(palette.soft)
                }
            })
        } else {
            let pLines = config.previewLineLimit(defaultLines: 2)
            return AnyView(VStack(alignment: .leading, spacing: (9 * compactFactor).rounded()) {
                if let img {
                    StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.5, cornerRadius: 4,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                }
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: 13, siteFontSize: mSize(11),
                                 timeFontSize: mSize(10.5), timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.serif(weight: effectiveWeight, size: tSize(isWide ? 18 : 16.5)))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.8)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: pSize(12.8)))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.5)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                authorAndTagLine(prefixBy: true, pillTag: false)
                Spacer(minLength: 0)
            }
            .frame(maxHeight: role == .sundayPair ? .infinity : nil, alignment: .topLeading))
        }
    }

    // MARK: - M10 Editorial Index (Print · margin numerals 01–06 + mono kickers)

    private var m10Index: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 2)
        let gutterW: CGFloat = isWide ? 56 : 32
        let showIndexIcon = config.showSiteIcon && story.feed != nil
        let showIndexSite = isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty
        let copy = VStack(alignment: .leading, spacing: (6 * compactFactor).rounded()) {
            HStack(spacing: 6) {
                if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6.5) }
                if showIndexIcon {
                    StoryCardFavicon(story: story, primaryColor: colors.primary, size: isWide ? 13 : 11)
                }
                if showIndexSite {
                    Text((story.feed?.name ?? "").uppercased())
                        .font(StoryCardFonts.mono(bold: true, size: mSize(isWide ? 10 : 9.2)))
                        .foregroundColor(ink)
                        .lineLimit(1)
                }
                if !tagText.isEmpty {
                    Text((showIndexSite ? "/ " : "") + tagText.uppercased())
                        .font(StoryCardFonts.mono(size: mSize(isWide ? 10 : 9.2)))
                        .foregroundColor(ink)
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
                if config.showTime && !story.clockString.isEmpty {
                    Text(story.clockString)
                        .font(StoryCardFonts.mono(size: mSize(isWide ? 10 : 9.2)))
                        .monospacedDigit()
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 19 : 15.5)))
                .kerning(-0.2)
                .foregroundColor(titleColor)
                .lineSpacing(1.8)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13 : 12.2)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.5)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !authorText.isEmpty || story.isSaved || story.isShared {
                HStack(spacing: 6) {
                    if !authorText.isEmpty {
                        Text(authorText)
                            .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                    StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                }
            }
            if !isWide, let img {
                StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: 4,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
                    .padding(.top, 4)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return HStack(alignment: .top, spacing: isWide ? 18 : 10) {
            Text(String(format: "%02d", ordinal))
                .font(StoryCardFonts.mono(bold: true, size: isWide ? 26 : 16))
                .monospacedDigit()
                .foregroundColor(config.variant == "tinted-idx" ? ink : text.tone("lighter"))
                .frame(width: gutterW, alignment: .leading)
                .padding(.top, 1)
            copy
            if isWide, let img {
                StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 4,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
                    .frame(width: min(210, columnWidth * 0.27))
            }
        }
        .padding(.vertical, ((isWide ? 18 : 13) * compactFactor).rounded())
    }

    // MARK: - M11 Masthead (Site color · pushed full-width saturated colored header band card)

    private var m11Masthead: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: isWide ? 3 : 2)
        let wordmark = (isRiver && config.showSite) ? (story.feed?.name ?? "") : tagText
        let softTint = config.variant != "solid-band"
        let bandInk: Color = softTint ? ink : .white
        let copy = VStack(alignment: .leading, spacing: (8 * compactFactor).rounded()) {
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 20 : 16.5)))
                .foregroundColor(titleColor)
                .lineSpacing(1.8)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.8 : 12.6)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.8)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            authorAndTagLine(pillTag: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 8) {
                HStack(spacing: 7) {
                    if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 7, lightOnColor: !softTint) }
                    if config.showSiteIcon && story.feed != nil {
                        StoryCardFavicon(story: story, primaryColor: colors.primary, size: 16)
                            .padding(1)
                            .background(RoundedRectangle(cornerRadius: 4, style: .continuous).fill(Color.white))
                    }
                    if !wordmark.isEmpty {
                        Text(wordmark.uppercased())
                            .font(StoryCardFonts.sans(weight: "bold", size: mSize(isWide ? 11.5 : 10.5)))
                            .kerning(0.7)
                            .foregroundColor(bandInk)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                }
                Spacer(minLength: 4)
                if config.showTime && !story.dateString.isEmpty {
                    Text(story.dateString)
                        .font(StoryCardFonts.sans(weight: "medium", size: mSize(11)))
                        .monospacedDigit()
                        .foregroundColor(softTint ? metaColor : Color.white.opacity(0.86))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
            .padding(.horizontal, isWide ? 16 : 12)
            .padding(.vertical, 8)
            .background(softTint ? palette.siteTint(colors.primary) : palette.mastheadFill(colors.primary))
            .overlay(alignment: .bottom) {
                if softTint { palette.siteTintBorder(colors.primary).frame(height: 1) }
            }

            Group {
                if isWide && config.imagePlacement != "top" {
                    let left = resolvedSideIsLeft(defaultLeft: false)
                    HStack(alignment: .center, spacing: 18) {
                        if left, let img {
                            StoryCardImagePlate(image: img, aspectRatio: 4.0 / 2.8, cornerRadius: 8,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                                .frame(width: min(210, columnWidth * 0.30))
                        }
                        copy
                        if !left, let img {
                            StoryCardImagePlate(image: img, aspectRatio: 4.0 / 2.8, cornerRadius: 8,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                                .frame(width: min(210, columnWidth * 0.30))
                        }
                    }
                } else {
                    VStack(alignment: .leading, spacing: 10) {
                        if let img {
                            StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: 8,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                        }
                        copy
                    }
                }
            }
            .padding(.horizontal, isWide ? 16 : 12)
            .padding(.vertical, (14 * compactFactor).rounded())
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 13, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 13, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - Swiss Issue (Print · 1.5pt solid editorial grid + inverted high-contrast badge)

    private var mSwiss: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: role == .hero ? 3 : 2)
        let showSwissIcon = config.showSiteIcon && story.feed != nil
        let site = isRiver && config.showSite ? (story.feed?.name ?? "") : ""
        let accentBadge = config.variant == "accent-tag"
        let badgeBg = accentBadge ? Color(ReaderAppearance.overlayBackground(colors.primary)) : palette.text
        let badgeFg: Color = accentBadge ? .white : palette.canvas
        let copy = VStack(alignment: .leading, spacing: (9 * compactFactor).rounded()) {
            HStack(spacing: 6) {
                if showSwissIcon {
                    StoryCardFavicon(story: story, primaryColor: colors.primary, size: 14)
                }
                if !site.isEmpty {
                    Text(site.uppercased())
                        .font(StoryCardFonts.sans(weight: "bold", size: mSize(9.5)))
                        .kerning(0.8)
                        .foregroundColor(badgeFg)
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2.5)
                        .background(Rectangle().fill(badgeBg))
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
                if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6) }
                if config.showTime && !story.dateString.isEmpty {
                    Text(story.dateString)
                        .font(StoryCardFonts.mono(size: mSize(10)))
                        .monospacedDigit()
                        .foregroundColor(metaColor)
                        .lineLimit(1)
                }
            }
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(role == .hero ? (isWide ? 26 : 19) : 18)))
                .kerning(-0.3)
                .foregroundColor(titleColor)
                .lineSpacing(1.6)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(role == .hero ? 13.8 : 12.6)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.6)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            authorAndTagLine(pillTag: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return Group {
            if role == .hero && isWide, let img {
                HStack(alignment: .top, spacing: 22) {
                    copy
                    StoryCardImagePlate(image: img, aspectRatio: 4.0 / 3.0, cornerRadius: 0,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                        .frame(width: (columnWidth * 0.42).rounded())
                }
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    copy
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 0,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                    Spacer(minLength: 0)
                }
            }
        }
        .padding(isWide ? 18 : 13)
        .frame(maxWidth: .infinity, maxHeight: role == .pair ? .infinity : nil, alignment: .topLeading)
        .background(palette.canvas)
    }

    // MARK: - Lookbook (Picture · Kinfolk 60/40 tall portrait editorial spread)

    private var mLookbook: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 3)
        let darkMat = config.variant == "dark-mat"
        let bg = darkMat ? Color(red: 0.09, green: 0.09, blue: 0.10) : Color.clear
        let headInk: Color = darkMat ? .white : titleColor
        let bodyInk: Color = darkMat ? Color.white.opacity(0.76) : previewColor
        let subInk: Color = darkMat ? Color.white.opacity(0.62) : metaColor
        let showLookbookIcon = config.showSiteIcon && story.feed != nil
        let copy = VStack(alignment: .leading, spacing: (10 * compactFactor).rounded()) {
            HStack(spacing: 6) {
                if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6, lightOnColor: darkMat) }
                if showLookbookIcon {
                    StoryCardFavicon(story: story, primaryColor: colors.primary, size: 13)
                }
                if isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty {
                    Text((story.feed?.name ?? "").uppercased())
                        .font(StoryCardFonts.sans(weight: "bold", size: mSize(10)))
                        .kerning(1.2)
                        .foregroundColor(subInk)
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
                if config.showTime && !story.dateString.isEmpty {
                    Text(story.dateString)
                        .font(StoryCardFonts.sans(weight: "regular", size: mSize(10.5)))
                        .foregroundColor(subInk)
                        .lineLimit(1)
                }
            }
            Text(story.title)
                .font(StoryCardFonts.serif(weight: effectiveWeight, size: tSize(isWide ? 26 : 19)))
                .foregroundColor(headInk)
                .lineSpacing(2.6)
                .lineLimit(4)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(13.5)))
                    .foregroundColor(bodyInk)
                    .lineSpacing(3.2)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            authorAndTagLine(pillTag: true)
        }
        .frame(maxWidth: .infinity, alignment: .leading)

        return Group {
            if isWide, let img {
                HStack(alignment: .center, spacing: 28) {
                    copy
                    StoryCardImagePlate(image: img, aspectRatio: 4.0 / 3.4, cornerRadius: 3,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                        .frame(width: (columnWidth * 0.54).rounded())
                }
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 4.0 / 3.2, cornerRadius: 3,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                    copy
                }
            }
        }
        .padding(darkMat ? (isWide ? 24 : 16) : 0)
        .background(bg)
        .clipShape(RoundedRectangle(cornerRadius: darkMat ? 8 : 0, style: .continuous))
    }

    // MARK: - M12 Tinted Spread (Site color · adaptive hero split + 2-up tinted cards)

    private var m12Hero: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 4)
        let copy = VStack(alignment: .leading, spacing: (9 * compactFactor).rounded()) {
            StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                             isRiver: isRiver, showSite: config.showSite,
                             showDot: config.showDot, showTime: config.showTime,
                             showSiteIcon: config.showSiteIcon,
                             faviconSize: 14, siteFontSize: mSize(11.5),
                             siteWeight: "bold", siteColor: ink,
                             timeFontSize: mSize(11), timeColor: metaColor)
            Text(story.title)
                .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 23 : 18)))
                .foregroundColor(titleColor)
                .lineSpacing(2)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.8 : 12.6)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.8)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            authorAndTagLine(pillTag: false)
        }
        .padding(.vertical, isWide ? 8 : 4)
        .padding(.horizontal, isWide ? 8 : 4)
        .frame(maxWidth: .infinity, alignment: .leading)

        return Group {
            if isWide, let img {
                let imgW = ((columnWidth - 38) * (1.25 / 2.25)).rounded()
                HStack(alignment: .center, spacing: 18) {
                    StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 9,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                        .frame(width: imgW)
                    copy
                }
            } else {
                VStack(alignment: .leading, spacing: 10) {
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.5, cornerRadius: 9,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                    copy
                }
            }
        }
        .padding(10)
        .background(palette.siteTint(colors.primary))
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(palette.siteTintBorder(colors.primary), lineWidth: 1))
    }

    private var m12PairOrSingle: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: img == nil ? 7 : 3)
        return VStack(alignment: .leading, spacing: 10) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.2, cornerRadius: 9,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
            }
            VStack(alignment: .leading, spacing: (6 * compactFactor).rounded()) {
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: 13, siteFontSize: mSize(11.2),
                                 siteWeight: "bold", siteColor: ink,
                                 timeFontSize: mSize(10.5), timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 17 : 15.5)))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.8)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: pSize(12.8)))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.4)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                authorAndTagLine(pillTag: false)
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 6)
            .padding(.bottom, 6)
        }
        .padding(10)
        .frame(maxHeight: role == .pair ? .infinity : nil, alignment: .topLeading)
        .background(palette.siteTint(colors.primary))
        .clipShape(RoundedRectangle(cornerRadius: 16, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 16, style: .continuous).strokeBorder(palette.siteTintBorder(colors.primary), lineWidth: 1))
    }

    // MARK: - M13 Color Pull-Card (Site color · flush full-height photo OR site-hue pull-quote panel)

    private var m13PullCard: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: 3)
        let showPullIcon = config.showSiteIcon && story.feed != nil
        let badge = siteAndTag
        let quote = StoryCardFonts.pullQuote(from: previewText)
        let showQuote = img == nil && config.showsImages && pLines > 0 && !quote.isEmpty
        let leftPanel = HStack(alignment: .top, spacing: isWide ? 14 : 10) {
            if config.bar == "spine" { spineBar }
            VStack(alignment: .leading, spacing: (7 * compactFactor).rounded()) {
                if showPullIcon || !badge.isEmpty {
                    HStack(spacing: 6) {
                        if showPullIcon {
                            StoryCardFavicon(story: story, primaryColor: colors.primary, size: 14)
                        }
                        if !badge.isEmpty {
                            Text(badge)
                                .font(StoryCardFonts.sans(weight: "bold", size: mSize(10)))
                                .kerning(0.3)
                                .foregroundColor(.white)
                                .lineLimit(1)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 2.5)
                                .background(RoundedRectangle(cornerRadius: 4, style: .continuous)
                                    .fill(Color(ReaderAppearance.overlayBackground(colors.primary))))
                        }
                    }
                }
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 19 : 16)))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.8)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13 : 12.4)))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.5)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 4)
                HStack(spacing: 5) {
                    if config.showDot { StoryCardUnreadDot(story: story, palette: palette, size: 6.5) }
                    if !authorText.isEmpty {
                        Text(authorText)
                            .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                            .truncationMode(.tail)
                    }
                    if !authorText.isEmpty && config.showTime && !story.dateString.isEmpty {
                        Text("·").foregroundColor(metaColor).font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                    }
                    if config.showTime && !story.dateString.isEmpty {
                        Text(story.dateString)
                            .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                            .monospacedDigit()
                            .foregroundColor(metaColor)
                            .lineLimit(1)
                    }
                    StoryCardSavedBadges(story: story, palette: palette, size: 9.5)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.leading, isWide ? 14 : 10)
        .padding(.trailing, isWide ? 18 : 12)
        .padding(.vertical, isWide ? 17 : 12)

        let quotePanel = VStack(alignment: .leading, spacing: 6) {
            Text("“")
                .font(StoryCardFonts.serif(weight: "bold", size: isWide ? 36 : 28))
                .foregroundColor(Color.white.opacity(0.78))
                .frame(height: isWide ? 22 : 18, alignment: .top)
            Text(quote)
                .font(StoryCardFonts.serif(weight: "regular", italic: true, size: pSize(isWide ? 14.5 : 13)))
                .foregroundColor(.white)
                .lineSpacing(3)
                .lineLimit(pLines)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, isWide ? 22 : 16)
        .padding(.vertical, isWide ? 20 : 14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .background {
            palette.posterGradient(primary: colors.primary, secondary: colors.secondary)
        }

        return Group {
            if isWide {
                let rightW = (columnWidth * (0.95 / 2.1)).rounded()
                let photoLeft = config.variant == "left-photo"
                HStack(alignment: .top, spacing: 0) {
                    if photoLeft {
                        if let img {
                            StoryCardFillImage(image: img, isRead: false, readOpacity: 1.0)
                                .frame(width: rightW)
                                .frame(minHeight: 184, maxHeight: .infinity)
                                .clipped()
                        } else if showQuote {
                            quotePanel.frame(width: rightW)
                        }
                    }
                    leftPanel
                        .frame(maxWidth: .infinity, minHeight: 184, maxHeight: .infinity, alignment: .topLeading)
                    if !photoLeft {
                        if let img {
                            StoryCardFillImage(image: img, isRead: false, readOpacity: 1.0)
                                .frame(width: rightW)
                                .frame(minHeight: 184, maxHeight: .infinity)
                                .clipped()
                        } else if showQuote {
                            quotePanel.frame(width: rightW)
                        }
                    }
                }
                .fixedSize(horizontal: false, vertical: true)
            } else {
                VStack(alignment: .leading, spacing: 0) {
                    if let img {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: 0,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                    }
                    leftPanel
                    if showQuote {
                        quotePanel
                    }
                }
            }
        }
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
    }

    // MARK: - M14 Cover Story (Picture · adaptive full-bleed Apple News+ spread)

    private var m14Cover: some View {
        let img = previewImage
        let isHero = role == .hero
        let ratio: CGFloat = isHero
            ? (isWide ? 16.0 / 7.5 : 4.0 / 3.5)
            : (isWide ? 4.0 / 3.1 : 16.0 / 10.0)
        let radius: CGFloat = isHero && isWide ? 18 : 15
        let padH: CGFloat = isHero && isWide ? 20 : (isWide ? 15 : 13)
        let padV: CGFloat = isHero && isWide ? 16 : (isWide ? 12 : 11)
        let pLines = config.previewLineLimit(defaultLines: 2)
        let metaItems = [authorText, config.showTime ? story.dateString : ""].filter { !$0.isEmpty }
        return StoryCardAspectBox(aspectRatio: ratio) {
            ZStack {
                palette.coverGradient(primary: colors.primary)
                if let img {
                    StoryCardFillImage(image: img, isRead: false, readOpacity: 1.0)
                }
                LinearGradient(
                    stops: [
                        .init(color: Color.black.opacity(0.24), location: 0.0),
                        .init(color: .clear, location: 0.32),
                    ],
                    startPoint: .top,
                    endPoint: .bottom
                )
                VStack(alignment: .leading, spacing: 0) {
                    HStack(spacing: 6) {
                        let showCoverIcon = config.showSiteIcon && story.feed != nil
                        let showCoverName = isRiver && config.showSite && !(story.feed?.name ?? "").isEmpty
                        if showCoverIcon || showCoverName {
                            HStack(spacing: 6) {
                                if showCoverIcon {
                                    StoryCardFavicon(story: story, primaryColor: colors.primary, size: 14)
                                }
                                if showCoverName {
                                    Text(story.feed?.name ?? "")
                                        .font(StoryCardFonts.sans(weight: "semibold", size: mSize(11)))
                                        .foregroundColor(.white)
                                        .lineLimit(1)
                                }
                            }
                            .padding(.leading, showCoverName ? (showCoverIcon ? 5 : 10) : 5)
                            .padding(.trailing, showCoverName ? 10 : 5)
                            .padding(.vertical, showCoverName ? 4 : 5)
                            .background(
                                Capsule()
                                    .fill(Color(StoryCardPalette.rgb(0x0F0F12, alpha: 0.60)))
                                    .background(.ultraThinMaterial, in: Capsule())
                            )
                            .overlay(Capsule().strokeBorder(Color.white.opacity(0.18), lineWidth: 1))
                        }
                        Spacer(minLength: 4)
                        if config.showDot {
                            StoryCardUnreadDot(story: story, palette: palette, size: 7, lightOnColor: true)
                        }
                        StoryCardSavedBadges(story: story, palette: palette, size: 10, lightOnDark: true)
                        // Dark frosted backdrop pill keeps tag contrast crisp over bright image corners.
                        if !tagText.isEmpty {
                            Text(tagText.uppercased())
                                .font(StoryCardFonts.sans(weight: "bold", size: mSize(9.5)))
                                .kerning(0.55)
                                .foregroundColor(.white)
                                .lineLimit(1)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(
                                    RoundedRectangle(cornerRadius: 5, style: .continuous)
                                        .fill(Color(StoryCardPalette.rgb(0x0F0F12, alpha: 0.62)))
                                        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 5, style: .continuous))
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: 5, style: .continuous)
                                        .strokeBorder(Color.white.opacity(0.20), lineWidth: 1)
                                )
                        }
                    }
                    .padding(.horizontal, padH)
                    .padding(.top, padV)

                    Spacer(minLength: 8)

                    VStack(alignment: .leading, spacing: isHero ? 7 : 5) {
                        Text(story.title)
                            .font(StoryCardFonts.sans(weight: effectiveWeight,
                                                      size: tSize(isHero ? (isWide ? 28 : 19) : (isWide ? 18.5 : 16))))
                            .foregroundColor(Color(ReaderAppearance.overlayColor(config.titleColor)))
                            .lineSpacing(isHero ? 1.5 : 1.3)
                            .lineLimit(isHero ? 3 : 3)
                            .shadow(color: Color.black.opacity(0.35), radius: 5, x: 0, y: 1)
                            .fixedSize(horizontal: false, vertical: true)
                        if pLines > 0, !previewText.isEmpty {
                            Text(previewText)
                                .font(StoryCardFonts.sans(weight: "regular",
                                                          size: pSize(isHero ? (isWide ? 14 : 12) : 12.2)))
                                .foregroundColor(Color(ReaderAppearance.overlayColor(config.previewColor)))
                                .lineSpacing(1.8)
                                .lineLimit(pLines)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        if !metaItems.isEmpty {
                            Text(metaItems.joined(separator: " · "))
                                .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                                .monospacedDigit()
                                .foregroundColor(Color(ReaderAppearance.overlayColor(config.metaColor)))
                                .lineLimit(1)
                        }
                    }
                    .frame(maxWidth: 720, alignment: .leading)
                    .padding(.horizontal, padH)
                    .padding(.bottom, padV)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(StoryCardCoverFade())
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: radius, style: .continuous))
        .overlay(RoundedRectangle(cornerRadius: radius, style: .continuous).strokeBorder(Color.white.opacity(0.14), lineWidth: 1))
    }

    // MARK: - M15 Flipboard Mosaic (Picture · adaptive 1-2-3 bento signature)

    @ViewBuilder
    private var m15Mosaic: some View {
        let img = previewImage
        switch role {
        case .mosaicHero:
            let pLines = config.previewLineLimit(defaultLines: 4)
            let copy = VStack(alignment: .leading, spacing: (9 * compactFactor).rounded()) {
                StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                 isRiver: isRiver, showSite: config.showSite,
                                 showDot: config.showDot, showTime: config.showTime,
                                 showSiteIcon: config.showSiteIcon,
                                 faviconSize: 14, siteFontSize: mSize(11.5),
                                 timeFontSize: mSize(11), timeColor: metaColor)
                Text(story.title)
                    .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 23 : 18)))
                    .foregroundColor(titleColor)
                    .lineSpacing(1.8)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
                if pLines > 0, !previewText.isEmpty {
                    Text(previewText)
                        .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.5 : 12.4)))
                        .foregroundColor(previewColor)
                        .lineSpacing(2.6)
                        .lineLimit(pLines)
                        .fixedSize(horizontal: false, vertical: true)
                }
                authorAndTagLine(prefixBy: true, pillTag: true)
            }
            .padding(.horizontal, isWide ? 22 : 14)
            .padding(.vertical, isWide ? 20 : 12)
            .frame(maxWidth: .infinity, alignment: .leading)

            Group {
                if isWide, let img {
                    let imgW = (columnWidth * (1.45 / 2.45)).rounded()
                    HStack(alignment: .center, spacing: 0) {
                        StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 0,
                                            palette: palette, primaryColor: colors.primary,
                                            isRead: false, readOpacity: 1.0)
                            .frame(width: imgW)
                        copy
                    }
                } else {
                    VStack(alignment: .leading, spacing: 0) {
                        if let img {
                            StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.5, cornerRadius: 0,
                                                palette: palette, primaryColor: colors.primary,
                                                isRead: false, readOpacity: 1.0)
                        }
                        copy
                    }
                }
            }
            .background(palette.card)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(palette.border, lineWidth: 1))

        case .mosaicPair:
            let pLines = config.previewLineLimit(defaultLines: 2)
            VStack(alignment: .leading, spacing: 0) {
                if let img {
                    StoryCardImagePlate(image: img, aspectRatio: 16.0 / 9.0, cornerRadius: 0,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                }
                VStack(alignment: .leading, spacing: isWide ? 6 : 4) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: isWide ? 13 : 11,
                                     siteFontSize: mSize(isWide ? 11 : 9.6),
                                     timeFontSize: mSize(isWide ? 10.5 : 9.2), timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(isWide ? 17 : 12.8)))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.5)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: pSize(12.5)))
                            .foregroundColor(previewColor)
                            .lineSpacing(2)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    authorAndTagLine(pillTag: false)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, isWide ? 15 : 9)
                .padding(.vertical, isWide ? 13 : 8)
            }
            .frame(maxHeight: .infinity, alignment: .topLeading)
            .background(palette.card)
            .clipShape(RoundedRectangle(cornerRadius: isWide ? 14 : 12, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: isWide ? 14 : 12, style: .continuous).strokeBorder(palette.border, lineWidth: 1))

        case .mosaicTriple:
            let pLines = config.previewLineLimit(defaultLines: img == nil ? 5 : 2)
            VStack(alignment: .leading, spacing: 0) {
                if let img {
                    StoryCardImagePlate(image: img, aspectRatio: 16.0 / 10.0, cornerRadius: 0,
                                        palette: palette, primaryColor: colors.primary,
                                        isRead: false, readOpacity: 1.0)
                }
                VStack(alignment: .leading, spacing: 5) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: 12, siteFontSize: mSize(10.5),
                                     timeFontSize: mSize(10), timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(14.5)))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.4)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: pSize(11.8)))
                            .foregroundColor(previewColor)
                            .lineSpacing(1.8)
                            .lineLimit(pLines)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    authorAndTagLine(pillTag: false)
                    Spacer(minLength: 0)
                }
                .padding(.horizontal, 13)
                .padding(.vertical, 11)
            }
            .frame(maxHeight: .infinity, alignment: .topLeading)
            .background(palette.card)
            .clipShape(RoundedRectangle(cornerRadius: 14, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).strokeBorder(palette.border, lineWidth: 1))

        default:
            // Phone compact horizontal row for stories 4..6 of each 6-story mosaic cycle
            let pLines = config.previewLineLimit(defaultLines: 1)
            HStack(alignment: .top, spacing: 0) {
                if let img {
                    StoryCardFillImage(image: img, isRead: false, readOpacity: 1.0)
                        .frame(width: 96)
                        .frame(minHeight: 86, maxHeight: .infinity)
                        .clipped()
                }
                VStack(alignment: .leading, spacing: 4) {
                    StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                                     isRiver: isRiver, showSite: config.showSite,
                                     showDot: config.showDot, showTime: config.showTime,
                                     showSiteIcon: config.showSiteIcon,
                                     faviconSize: 11, siteFontSize: mSize(9.8),
                                     timeFontSize: mSize(9.2), timeColor: metaColor)
                    Text(story.title)
                        .font(StoryCardFonts.sans(weight: effectiveWeight, size: tSize(13.2)))
                        .foregroundColor(titleColor)
                        .lineSpacing(1.2)
                        .lineLimit(2)
                        .fixedSize(horizontal: false, vertical: true)
                    if pLines > 0, !previewText.isEmpty {
                        Text(previewText)
                            .font(StoryCardFonts.sans(weight: "regular", size: pSize(11.2)))
                            .foregroundColor(previewColor)
                            .lineLimit(pLines)
                    }
                    authorAndTagLine(pillTag: false)
                }
                .padding(.horizontal, 11)
                .padding(.vertical, 9)
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .fixedSize(horizontal: false, vertical: true)
            .background(palette.card)
            .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
            .overlay(RoundedRectangle(cornerRadius: 12, style: .continuous).strokeBorder(palette.border, lineWidth: 1))
        }
    }

    // MARK: - M16 Overlapping Card (Picture · editorial sheet lifting into photo; flush when no image)

    private var m16Overlap: some View {
        let img = previewImage
        let pLines = config.previewLineLimit(defaultLines: isWide ? 3 : 2)
        let overlapOffset: CGFloat = isWide ? -34 : -24
        let sheetInset: CGFloat = isWide ? 18 : 10
        let sheetRadius: CGFloat = isWide ? 14 : 12
        let pillLabel = config.variant == "no-pill" ? "" : tagText
        let sheet = VStack(alignment: .leading, spacing: (isWide ? 8 : 6) * compactFactor) {
            if img == nil, !pillLabel.isEmpty {
                StoryCardTagPill(text: pillLabel,
                                 background: Color(ReaderAppearance.overlayBackground(colors.primary)),
                                 foreground: .white,
                                 fontSize: mSize(9.5),
                                 cornerRadius: 99,
                                 horizontalPadding: 9,
                                 verticalPadding: 3)
            }
            StoryCardSiteRow(story: story, text: text, primaryColor: colors.primary,
                             isRiver: isRiver, showSite: config.showSite,
                             showDot: config.showDot, showTime: config.showTime,
                             showSiteIcon: config.showSiteIcon,
                             faviconSize: 13, siteFontSize: mSize(11.2),
                             timeFontSize: mSize(10.5), timeColor: metaColor)
                .padding(.top, img != nil && !pillLabel.isEmpty ? 4 : 0)
            Text(story.title)
                .font(StoryCardFonts.serif(weight: effectiveWeight, size: tSize(isWide ? 21 : 16.5)))
                .foregroundColor(titleColor)
                .lineSpacing(2)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)
            if pLines > 0, !previewText.isEmpty {
                Text(previewText)
                    .font(StoryCardFonts.sans(weight: "regular", size: pSize(isWide ? 13.5 : 12.2)))
                    .foregroundColor(previewColor)
                    .lineSpacing(2.8)
                    .lineLimit(pLines)
                    .fixedSize(horizontal: false, vertical: true)
            }
            let byline = StoryCardFonts.byAuthor(authorText)
            if !byline.isEmpty {
                Text(byline)
                    .font(StoryCardFonts.sans(weight: "regular", size: mSize(11)))
                    .foregroundColor(metaColor)
                    .lineLimit(1)
            }
        }
        .padding(.horizontal, isWide ? 20 : 14)
        .padding(.vertical, isWide ? 16 : 13)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(palette.card)
        .clipShape(RoundedRectangle(cornerRadius: sheetRadius, style: .continuous))
        .overlay(alignment: .top) {
            if img == nil {
                Color(colors.primary)
                    .frame(height: 3)
                    .clipShape(RoundedCorner(radius: sheetRadius, corners: [.topLeft, .topRight]))
            }
        }
        .overlay(
            RoundedRectangle(cornerRadius: sheetRadius, style: .continuous)
                .strokeBorder(palette.border, lineWidth: 1)
        )
        .overlay(alignment: .topLeading) {
            if img != nil, !pillLabel.isEmpty {
                StoryCardTagPill(text: pillLabel,
                                 background: Color(ReaderAppearance.overlayBackground(colors.primary)),
                                 foreground: .white,
                                 fontSize: mSize(9.5),
                                 cornerRadius: 99,
                                 horizontalPadding: 9,
                                 verticalPadding: 3)
                    .shadow(color: Color.black.opacity(0.22), radius: 4, x: 0, y: 2)
                    .offset(x: isWide ? 18 : 14, y: -11)
            }
        }
        .storyCardShadow(palette, floating: true)

        return VStack(alignment: .leading, spacing: 0) {
            if let img {
                StoryCardImagePlate(image: img, aspectRatio: isWide ? 16.0 / 8.2 : 16.0 / 9.5,
                                    cornerRadius: isWide ? 16 : 13,
                                    palette: palette, primaryColor: colors.primary,
                                    isRead: false, readOpacity: 1.0)
                sheet
                    .anchorPreference(key: MagazineOverlapSheetBoundsKey.self, value: .bounds) { $0 }
                    .padding(.horizontal, sheetInset)
                    .padding(.top, overlapOffset)
                    .zIndex(2)
            } else {
                // Flush card with 3pt colored top border when no image is available (`margin-top: 0`).
                sheet
            }
        }
    }
}

private struct MagazineOverlapSheetBoundsKey: PreferenceKey {
    static var defaultValue: Anchor<CGRect>? = nil
    static func reduce(value: inout Anchor<CGRect>?, nextValue: () -> Anchor<CGRect>?) {
        value = nextValue() ?? value
    }
}

extension FeedDetailMagazineContentView where InlineBarHeader == EmptyView {
    init(
        interaction: FeedDetailInteraction,
        cache: StoryCache,
        config: StoryMagazineConfig,
        palette: StoryCardPalette,
        reader: GeometryProxy,
        storyViewID: String,
        @ViewBuilder makeNewStoriesRow: @escaping (Bool) -> NewStoriesHeader,
        @ViewBuilder makeStoryView: @escaping () -> StoryHeader,
        @ViewBuilder makeLoadingView: @escaping () -> LoadingFooter
    ) {
        self.init(
            interaction: interaction,
            cache: cache,
            config: config,
            palette: palette,
            reader: reader,
            storyViewID: storyViewID,
            makeNewStoriesRow: makeNewStoriesRow,
            makeStoryView: makeStoryView,
            makeInlineFeedBarHeader: { EmptyView() },
            makeLoadingView: makeLoadingView
        )
    }
}
