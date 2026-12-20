//
//  FeedDetailGridView.swift
//  NewsBlur
//
//  Created by David Sinclair on 2023-01-19.
//  Copyright © 2023 NewsBlur. All rights reserved.
//

import SwiftUI

/// A protocol of interaction between a card in the grid, and the enclosing feed detail view controller.
@MainActor protocol FeedDetailInteraction {
    var hasNoMoreStories: Bool { get }
    var isPremiumRestriction: Bool { get }
    var isMarkReadOnScroll: Bool { get }

    func pullToRefresh()
    func tapped(dash: DashList)
    func visible(story: Story)
    func tapped(story: Story, in dash: DashList?)
    func changeDashboard(dash: DashList)
    func addFirstDashboard()
    func addDashboard(before: Bool, dash: DashList)
    func reloadOneDash(with dash: DashList)
    func reading(story: Story)
    func read(story: Story)
    func unread(story: Story)
    func hid(story: Story)
    func scrolled(story: Story, offset: CGFloat?)
    func openPremiumDialog()
}

/// A list, magazine, or grid layout of story cards for the feed detail view.
/// Observes `ReaderAppearance.didChangeNotification` so live changes inside `ReaderAppearanceView.swift`
/// repaint Grid (`sg_*`) and Magazine (`sm_*`) layouts immediately behind the Style sheet.
struct FeedDetailGridView: View {
    var feedDetailInteraction: FeedDetailInteraction

    @ObservedObject var cache: StoryCache

    @State private var scrollOffset = CGPoint()
    @State private var appearanceRevision = 0

    let storyViewID = "storyViewID"

    private var palette: StoryCardPalette {
        _ = appearanceRevision
        return .current
    }

    private var gridConfig: StoryGridConfig {
        _ = appearanceRevision
        return .current()
    }

    private var magazineConfig: StoryMagazineConfig {
        _ = appearanceRevision
        return .current()
    }

    private var canvasBackground: Color {
        if cache.isGrid {
            return StoryGridLayout.canvasColor(for: gridConfig.card, palette: palette)
        } else if cache.isMagazine {
            return StoryMagazineLayout.canvasColor(for: magazineConfig.layout, palette: palette)
        } else {
            return Color.themed([0xE0E0E0, 0xF3E2CB, 0x363636, 0x000000])
        }
    }

    var body: some View {
        let _ = appearanceRevision
        GeometryReader { reader in
            ScrollView {
                ScrollViewReader { scroller in
                    makeCardLayout(reader: reader)
                        .onChange(of: cache.selected) { [oldSelected = cache.selected] newSelected in
                            guard oldSelected?.hash != newSelected?.hash else {
                                return
                            }

                            NSLog("🪿 Selection: '\(oldSelected?.title ?? "none")' -> '\(newSelected?.title ?? "none")'")

                            if newSelected == nil, !cache.isPhoneOrCompact, let oldSelected, let story = cache.story(with: oldSelected.index) {
                                scroller.scrollTo(story.id, anchor: .top)
                            } else if let newSelected, !cache.isGridView {
                                Task {
                                    withAnimation(Animation.spring().delay(0.5)) {
                                        scroller.scrollTo(newSelected.id)
                                    }
                                }
                            } else if !cache.isPhoneOrCompact {
                                if cache.isGrid {
                                    Task {
                                        withAnimation(Animation.spring().delay(0.5)) {
                                            scroller.scrollTo(storyViewID, anchor: .top)
                                        }
                                    }
                                } else {
                                    scroller.scrollTo(storyViewID, anchor: .top)
                                    Task {
                                        scroller.scrollTo(storyViewID, anchor: .top)
                                    }
                                }
                            } else if let newSelected {
                                Task {
                                    scroller.scrollTo(newSelected.id, anchor: .top)
                                }
                            }
                        }
                        .onAppear {
                            if cache.isGridView {
                                scroller.scrollTo(storyViewID, anchor: .top)
                            }
                        }
                }
            }
            // FeedDetailGridView.swift lets stories scroll under the floating Liquid Glass toolbar while keeping the last card and indicator clear.
            .contentMargins(.bottom, cache.bottomBarInset, for: .scrollContent)
            .contentMargins(.bottom, cache.bottomBarInset, for: .scrollIndicators)
            .accessibilityIdentifier("story-titles-scroll")
            .onScrollPhaseChange { _, phase in
                if phase != .idle { cache.motionSession.stopEntrances() }
            }
            .environment(\.readerMotionViewport, reader.frame(in: .global))
            .accessibilityElement(children: .contain)
            .modify { view in
#if !targetEnvironment(macCatalyst)
                if #available(iOS 15.0, *) {
                    view.refreshable {
                        if cache.canPullToRefresh {
                            feedDetailInteraction.pullToRefresh()
                        }
                    }
                }
#endif
            }
        }
        .background(canvasBackground)
        .ignoresSafeArea(.container, edges: .bottom)
        .onReceive(NotificationCenter.default.publisher(for: ReaderAppearance.didChangeNotification)) { _ in
            appearanceRevision &+= 1
        }
        .onReceive(NotificationCenter.default.publisher(for: DetailViewController.layoutDidChangeNotification)) { _ in
            appearanceRevision &+= 1
        }
        .if(cache.isGridView && !cache.isCompact) { view in
            view.lazyPop()
        }
    }

    @ViewBuilder
    func makeCardLayout(reader: GeometryProxy) -> some View {
        if cache.isGrid {
            makeStyledGridLayout(reader: reader, config: gridConfig, palette: palette)
        } else if cache.isMagazine {
            FeedDetailMagazineContentView(
                interaction: feedDetailInteraction,
                cache: cache,
                config: magazineConfig,
                palette: palette,
                reader: reader,
                storyViewID: storyViewID,
                makeNewStoriesRow: { atBottom in makeNewStoriesRow(atBottom: atBottom) },
                makeStoryView: { makeStoryView(reader: reader) },
                makeLoadingView: { makeLoadingView() }
            )
        } else {
            LazyVStack(spacing: 0) {
                makeLegacyCardSections(reader: reader)
            }
        }
    }

    // MARK: - Independent Grid (`sg_*`) layout

    @ViewBuilder
    private func makeStyledGridLayout(reader: GeometryProxy,
                                      config: StoryGridConfig,
                                      palette: StoryCardPalette) -> some View {
        let rawCols = StoryGridLayout.columnCount(preference: config.columnsPref,
                                                  width: reader.size.width,
                                                  isPhoneOrCompact: cache.isPhoneOrCompact)
        let colCount = (config.card == .sidecar && config.variant == "2-col" && config.columnsPref == "auto" && !cache.isPhoneOrCompact)
            ? min(2, rawCols) : rawCols
        let spacing = StoryGridLayout.spacing(for: config, isPhoneOrCompact: cache.isPhoneOrCompact)
        let padding = StoryGridLayout.outerPadding(for: config, isPhoneOrCompact: cache.isPhoneOrCompact)
        let innerWidth = max(120, reader.size.width - padding.leading - padding.trailing)
        let columnWidth = max(100, (innerWidth - spacing.horizontal * CGFloat(max(colCount - 1, 0))) / CGFloat(max(colCount, 1)))
        let isCompactCard = StoryGridLayout.isCompactCard(columnWidth: columnWidth, isPhoneOrCompact: cache.isPhoneOrCompact)
        let gridItems = Array(repeating: GridItem(.flexible(), spacing: spacing.horizontal, alignment: .top), count: colCount)
        let fixedHeight = config.fixedHeight
        let shadow = gridShadowStyle(for: config.card)
        let clipRadius = StoryGridLayout.cornerRadius(for: config.card, compact: isCompactCard)

        VStack(spacing: 0) {
            if cache.isPhoneOrCompact {
                let allStories: [Story] = {
                    if let selected = cache.selected {
                        return cache.before + [selected] + cache.after
                    }
                    return cache.before + cache.after
                }()
                makeNewStoriesRow(atBottom: false)
                makeGridRuns(stories: allStories, startingOrdinal: 0, gridItems: gridItems,
                             rowSpacing: spacing.vertical, config: config, palette: palette,
                             isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                             clipRadius: clipRadius, shadow: shadow, reader: reader)
                    .padding(padding)
                makeNewStoriesRow(atBottom: true)
                makeLoadingView()
            } else {
                let beforeMainCount = cache.before.filter { !$0.isClusterStory }.count
                let afterStartOrdinal = beforeMainCount + (cache.selected == nil ? 0 : 1)

                makeNewStoriesRow(atBottom: false)
                if !cache.before.isEmpty {
                    makeGridRuns(stories: cache.before, startingOrdinal: 0, gridItems: gridItems,
                                 rowSpacing: spacing.vertical, config: config, palette: palette,
                                 isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                                 clipRadius: clipRadius, shadow: shadow, reader: reader)
                        .padding(.top, padding.top)
                        .padding(.leading, padding.leading)
                        .padding(.trailing, padding.trailing)
                        .padding(.bottom, cache.selected == nil && cache.after.isEmpty ? padding.bottom : spacing.vertical)
                }

                EmptyView().id(storyViewID)

                if cache.selected != nil {
                    makeStoryView(reader: reader)
                        .frame(maxWidth: .infinity)
                }

                if !cache.after.isEmpty {
                    makeGridRuns(stories: cache.after, startingOrdinal: afterStartOrdinal, gridItems: gridItems,
                                 rowSpacing: spacing.vertical, config: config, palette: palette,
                                 isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                                 clipRadius: clipRadius, shadow: shadow, reader: reader)
                        .padding(.top, cache.selected == nil ? 0 : spacing.vertical)
                        .padding(.leading, padding.leading)
                        .padding(.trailing, padding.trailing)
                        .padding(.bottom, padding.bottom)
                }

                makeNewStoriesRow(atBottom: true)
                makeLoadingView()
            }
        }
    }

    private enum GridRun: Identifiable {
        case cards([(story: Story, ordinal: Int)])
        case cluster(Story)

        var id: String {
            switch self {
            case .cards(let entries): return "g-" + (entries.first?.story.id ?? "empty")
            case .cluster(let story): return "c-" + story.id
            }
        }
    }

    private func buildGridRuns(stories: [Story], startingOrdinal: Int) -> [GridRun] {
        var runs: [GridRun] = []
        var buffer: [(story: Story, ordinal: Int)] = []
        var ordinal = startingOrdinal
        for story in stories {
            if story.isClusterStory {
                if !buffer.isEmpty {
                    runs.append(.cards(buffer))
                    buffer.removeAll(keepingCapacity: true)
                }
                runs.append(.cluster(story))
            } else {
                ordinal += 1
                buffer.append((story: story, ordinal: ordinal))
            }
        }
        if !buffer.isEmpty {
            runs.append(.cards(buffer))
        }
        return runs
    }

    @ViewBuilder
    private func makeGridRuns(stories: [Story],
                              startingOrdinal: Int,
                              gridItems: [GridItem],
                              rowSpacing: CGFloat,
                              config: StoryGridConfig,
                              palette: StoryCardPalette,
                              isCompactCard: Bool,
                              fixedHeight: CGFloat?,
                              clipRadius: CGFloat,
                              shadow: StoryCardShadowStyle,
                              reader: GeometryProxy) -> some View {
        let runs = buildGridRuns(stories: stories, startingOrdinal: startingOrdinal)
        VStack(spacing: max(rowSpacing, 6)) {
            ForEach(runs) { run in
                switch run {
                case .cluster(let story):
                    StoryCardInteractiveShell(story: story, cache: cache, interaction: feedDetailInteraction,
                                              reader: reader, clipRadius: 8, palette: palette,
                                              readStyle: config.readStyle, allowSwipe: false) {
                        StoryCardClusterRow(story: story, palette: palette, cache: cache,
                                            isCompact: isCompactCard, readStyle: config.readStyle)
                    }
                    .id(story.id)
                case .cards(let entries):
                    LazyVGrid(columns: gridItems, alignment: .leading, spacing: rowSpacing) {
                        ForEach(entries, id: \.story.id) { entry in
                            StoryCardInteractiveShell(story: entry.story,
                                                      cache: cache,
                                                      interaction: feedDetailInteraction,
                                                      reader: reader,
                                                      clipRadius: clipRadius,
                                                      shadowStyle: shadow,
                                                      palette: palette,
                                                      readStyle: config.readStyle,
                                                      fillHeight: fixedHeight == nil) {
                                StyledGridStoryCard(story: entry.story,
                                                    cache: cache,
                                                    config: config,
                                                    palette: palette,
                                                    ordinal: entry.ordinal,
                                                    isCompact: isCompactCard)
                            }
                            .id(entry.story.id)
                            .if(fixedHeight != nil) { view in
                                view.frame(minHeight: fixedHeight)
                            }
                        }
                    }
                    .if(config.card == .folio) { view in
                        view
                            .overlay(alignment: .top) { palette.ruleStrong.frame(height: 1) }
                            .overlay(alignment: .leading) { palette.ruleStrong.frame(width: 1) }
                    }
                }
            }
        }
    }

    private func gridShadowStyle(for style: StoryGridCardStyle) -> StoryCardShadowStyle {
        switch style {
        case .standard, .sidecar, .poster, .colorhead, .polaroid:
            return .card
        case .framed, .cover, .glass:
            return .floating
        default:
            return .none
        }
    }

    // MARK: - Classic List & experimental non-grid rows (untouched CardView path)

    @ViewBuilder
    func makeLegacyCardSections(reader: GeometryProxy) -> some View {
        if cache.isPhoneOrCompact {
            Section(header: makeNewStoriesRow(atBottom: false),
                    footer: VStack(spacing: 0) { makeNewStoriesRow(atBottom: true); makeLoadingView() }) {
                ForEach(cache.before, id: \.id) { story in
                    makeCardView(for: story, reader: reader)
                }

                if let story = cache.selected {
                    makeCardView(for: story, reader: reader)
                        .id(story.id)
                }

                ForEach(cache.after, id: \.id) { story in
                    makeCardView(for: story, reader: reader)
                }
            }
        } else {
            Section(header: makeNewStoriesRow(atBottom: false)) {
                ForEach(cache.before, id: \.id) { story in
                    makeCardView(for: story, reader: reader)
                }
            }

            if cache.isGridView && !cache.isPhoneOrCompact {
                EmptyView()
                    .id(storyViewID)
            } else if let story = cache.selected {
                makeCardView(for: story, reader: reader)
                    .id(story.id)
            }

            Section(header: makeStoryView(reader: reader),
                    footer: VStack(spacing: 0) { makeNewStoriesRow(atBottom: true); makeLoadingView() }) {
                ForEach(cache.after, id: \.id) { story in
                    makeCardView(for: story, reader: reader)
                }
            }
        }
    }

    @ViewBuilder
    func makeCardView(for story: Story, reader: GeometryProxy) -> some View {
        CardView(feedDetailInteraction: feedDetailInteraction, cache: cache, dash: nil, story: story,
                 listWidth: reader.size.width)
            .transformAnchorPreference(key: CardKey.self, value: .bounds) {
                $0.append(CardFrame(id: "\(story.id)", frame: reader[$1]))
            }
            .onPreferenceChange(CardKey.self) {
                // NewStoriesPill.swift slides new cards in from above the top edge, which isn't the reader scrolling.
                if !story.isClusterStory,
                   feedDetailInteraction.isMarkReadOnScroll,
                   !cache.newStoryArrivals.isSettling,
                   StoryScrollReadDecision.shouldMarkRead(storyID: "\(story.id)", frames: $0) {
                    NSLog("🐓 Scrolled off the top: \(story.debugTitle): \($0)")
                    feedDetailInteraction.read(story: story)
                }
            }
            .onAppear {
                if !story.isClusterStory {
                    feedDetailInteraction.visible(story: story)
                }
            }
            .modifier(NewStoryArrivalModifier(arrivals: cache.newStoryArrivals, hash: story.hash))
    }

    @ViewBuilder
    func makeStoryView(reader: GeometryProxy) -> some View {
        if cache.isGridView, !cache.isPhoneOrCompact, let story = cache.selected {
            StoryView(cache: cache, story: story, interaction: feedDetailInteraction)
                .transformAnchorPreference(key: CardKey.self, value: .bounds) {
                    $0.append(CardFrame(id: "\(story.id)", frame: reader[$1]))
                }
                .onPreferenceChange(CardKey.self) {
                    if cache.isMagazine,
                       let value = StoryScrollReadDecision.frame(for: "\(story.id)", in: $0) {
                        NSLog("🐓 Magazine story scrolled: \(story.debugTitle): \($0), minY \(value.minY), maxY: \(value.maxY), height: \(value.size.height)")
                        feedDetailInteraction.scrolled(story: story, offset: value.maxY)
                    }
                }
                .onAppear {
                    feedDetailInteraction.scrolled(story: story, offset: nil)
                }
        }
    }

    /// NewStoriesPill.swift's inline "N new stories" row, a full-width header at the top of a newest-first list or
    /// above the end of an oldest-first one.
    @ViewBuilder
    func makeNewStoriesRow(atBottom: Bool) -> some View {
        NewStoriesRowSlot(row: cache.newStoriesRow, atBottom: atBottom, isGrid: cache.isGrid)
    }

    @ViewBuilder
    func makeLoadingView() -> some View {
        FeedDetailLoadingView(feedDetailInteraction: feedDetailInteraction, cache: cache)
            .id(UUID())
    }
}

typealias CardFrame = StoryCardFrame

struct CardKey : @preconcurrency PreferenceKey {
    typealias Value = [CardFrame]

    @MainActor static var defaultValue: [CardFrame] = []

    static func reduce(value: inout [CardFrame], nextValue: () -> [CardFrame]) {
        value.append(contentsOf: nextValue())
    }
}
