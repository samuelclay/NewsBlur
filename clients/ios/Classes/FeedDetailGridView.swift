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
    @State private var pendingScrollTask: Task<Void, Never>?
    @State private var inlineStoryScrollMetrics = InlineStoryFeedBarScrollMetrics.zero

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
                    VStack(spacing: 0) {
                        if TimelessReadsStore.isTimelessFolder(cache.appDelegate.storiesCollection.activeFolder) {
                            TimelessFilterBarView(
                                store: TimelessReadsStore.shared,
                                onReload: {
                                    cache.appDelegate.feedDetailViewController.reloadTimelessStories()
                                },
                                onClearSearch: {
                                    cache.appDelegate.feedDetailViewController.clearTimelessSearchAndReload()
                                }
                            )
                        }
                        makeCardLayout(reader: reader)
                    }
                        .onChange(of: cache.selected) { oldSelected, newSelected in
                            if newSelected == nil && cache.suppressNextCloseScroll {
                                // FeedDetailGridView.swift keeps the collapsed List row stationary where the reader tapped it.
                                cache.suppressNextCloseScroll = false
                                pendingScrollTask?.cancel()
                                pendingScrollTask = nil
                                return
                            }
                            if newSelected != nil && cache.suppressNextCloseScroll {
                                cache.suppressNextCloseScroll = false
                            }

                            let oldCardID = oldSelected.flatMap { cache.story(with: $0.index)?.id ?? $0.id }
                            let target = InlineStoryScrollPlan.target(
                                oldStoryHash: oldSelected?.hash,
                                newStoryHash: newSelected?.hash,
                                oldStoryCardID: oldCardID,
                                newStoryCardID: newSelected?.id,
                                isPhoneOrCompact: cache.isPhoneOrCompact,
                                isGridView: cache.isGridView,
                                inlineStoryPhase: cache.inlineStoryPhase
                            )

                            guard target != .none else {
                                return
                            }

                            NSLog("🪿 Selection: '\(oldSelected?.title ?? "none")' -> '\(newSelected?.title ?? "none")'")

                            // FeedDetailGridView.swift cancels any prior pending scroll. When switching between
                            // already-open inline stories via swipe or Next/Prev, scroll synchronously in the same
                            // frame so the row insertion above StoryView and compensating scroll offset commit together.
                            pendingScrollTask?.cancel()
                            pendingScrollTask = nil

                            if case .inlineStory(let animated, let deferLayout) = target, !deferLayout {
                                if animated {
                                    withAnimation(InlineStoryLayout.expandAnimation) {
                                        scroller.scrollTo(storyViewID, anchor: .top)
                                    }
                                } else {
                                    scroller.scrollTo(storyViewID, anchor: .top)
                                }
                                return
                            }

                            // FeedDetailGridView.swift lets the `.expanding` phase transition drive the animated
                            // scroll once StoryView grows out of its height-0 collapsed frame, so even the final
                            // story in a feed glides smoothly to the top as it unfurls.
                            if case .inlineStory(animated: true, deferLayout: true) = target,
                               cache.inlineStoryPhase == .collapsed {
                                return
                            }

                            pendingScrollTask = Task { @MainActor in
                                await Task.yield()
                                guard !Task.isCancelled else { return }

                                switch target {
                                case .none:
                                    break
                                case .inlineStory(let animated, _):
                                    if animated {
                                        withAnimation(InlineStoryLayout.expandAnimation) {
                                            scroller.scrollTo(storyViewID, anchor: .top)
                                        }
                                    } else {
                                        scroller.scrollTo(storyViewID, anchor: .top)
                                    }
                                case .storyCard(let id, let animated):
                                    if animated {
                                        withAnimation {
                                            scroller.scrollTo(id)
                                        }
                                    } else {
                                        scroller.scrollTo(id, anchor: .top)
                                    }
                                }
                                pendingScrollTask = nil
                            }
                        }
                        .onChange(of: cache.placedArrival) { _, arrival in
                            // FeedDetailGridView.swift: the first new story placed in its group in a list in relevance
                            // order comes into view, scrolling only as far as it needs (NewStoriesPill.swift).
                            guard let arrival else { return }
                            withAnimation(ReaderMotion.reduceMotion ? nil :
                                            .easeInOut(duration: NewStoriesArrivalTiming.scrollDuration)) {
                                scroller.scrollTo(arrival.hash)
                            }
                        }
                        .onChange(of: cache.inlineStoryPhase) { _, newPhase in
                            guard newPhase == .expanding,
                                  cache.isGridView,
                                  !cache.isPhoneOrCompact,
                                  cache.selected != nil else {
                                return
                            }
                            pendingScrollTask?.cancel()
                            pendingScrollTask = Task { @MainActor in
                                await Task.yield()
                                guard !Task.isCancelled else { return }
                                withAnimation(InlineStoryLayout.expandAnimation) {
                                    scroller.scrollTo(storyViewID, anchor: .top)
                                }
                                pendingScrollTask = nil
                            }
                        }
                        .onReceive(NotificationCenter.default.publisher(for: InlineStoryLayout.willAdvanceNotification)) { notification in
                            // FeedDetailGridView.swift glides StoryView back to the top in parallel with an
                            // animated Next/Previous horizontal slide if the reader was scrolled down in a tall story.
                            if let sender = notification.object as? StoryPagesObjCViewController,
                               let pages = cache.appDelegate.storyPagesViewController,
                               sender !== pages {
                                return
                            }
                            guard cache.isGridView, !cache.isPhoneOrCompact, cache.selected != nil else {
                                return
                            }
                            pendingScrollTask?.cancel()
                            pendingScrollTask = nil
                            withAnimation(.easeInOut(duration: 0.24)) {
                                scroller.scrollTo(storyViewID, anchor: .top)
                            }
                        }
                        .onAppear {
                            if cache.isGridView, !cache.isPhoneOrCompact, cache.selected != nil {
                                pendingScrollTask?.cancel()
                                pendingScrollTask = Task { @MainActor in
                                    await Task.yield()
                                    guard !Task.isCancelled else { return }
                                    scroller.scrollTo(storyViewID, anchor: .top)
                                    pendingScrollTask = nil
                                }
                            }
                        }
                        .onDisappear {
                            pendingScrollTask?.cancel()
                            pendingScrollTask = nil
                        }
                }
            }
            // FeedDetailGridView.swift lets stories scroll under the floating Liquid Glass toolbar while keeping the last card and indicator clear.
            .coordinateSpace(name: "feedDetailScroll")
            .onPreferenceChange(InlineStoryFeedBarScrollKey.self) { metrics in
                if abs(metrics.minY - inlineStoryScrollMetrics.minY) > 0.5
                    || abs(metrics.maxY - inlineStoryScrollMetrics.maxY) > 0.5
                    || metrics.storyHash != inlineStoryScrollMetrics.storyHash {
                    inlineStoryScrollMetrics = metrics
                }
            }
            .contentMargins(.bottom, cache.bottomBarInset, for: .scrollContent)
            .contentMargins(.bottom, cache.bottomBarInset, for: .scrollIndicators)
            .accessibilityIdentifier("story-titles-scroll")
            .onScrollPhaseChange { _, phase in
                if phase == .interacting {
                    pendingScrollTask?.cancel()
                    pendingScrollTask = nil
                }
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
        // FeedDetailGridView.swift puts the team's banner above a team folder's or site's cards, scrolling with them,
        // and after it a list in relevance order's first run card (RelevanceViews.swift). Any other list keeps its layout
        // exactly as it was.
        if cache.teamBanner != nil || cache.relevanceIntro != nil {
            VStack(spacing: cache.isGrid ? 16 : 0) {
                if let banner = cache.teamBanner {
                    TeamBannerCard(banner: banner)
                }
                if let intro = cache.relevanceIntro, let controller = NewsBlurAppDelegate.shared?.feedDetailViewController {
                    RelevanceIntroActions.view(intro, controller: controller)
                }
                makeCards(reader: reader)
            }
        } else {
            makeCards(reader: reader)
        }
    }

    @ViewBuilder
    func makeCards(reader: GeometryProxy) -> some View {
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
                makeInlineFeedBarHeader: { makeInlineFeedBarSectionHeader() },
                makeLoadingView: { makeLoadingView() }
            )
        } else {
            LazyVStack(spacing: 0, pinnedViews: [.sectionHeaders]) {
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

        LazyVStack(spacing: 0, pinnedViews: [.sectionHeaders]) {
            if let plan = cache.relevanceHeaders {
                makeNewStoriesRow(atBottom: false)
                if cache.isPhoneOrCompact {
                    let allStories: [Story] = {
                        if let selected = cache.selected {
                            return cache.before + [selected] + cache.after
                        }
                        return cache.before + cache.after
                    }()
                    makeStyledGridGroups(RelevanceCardGroup.groups(allStories, plan: plan),
                                         startingOrdinal: 0, gridItems: gridItems,
                                         rowSpacing: spacing.vertical, padding: padding,
                                         config: config, palette: palette,
                                         isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                                         clipRadius: clipRadius, shadow: shadow, reader: reader)
                } else {
                    let beforeMainCount = cache.before.filter { !$0.isClusterStory }.count
                    let afterStartOrdinal = beforeMainCount + (cache.selected == nil ? 0 : 1)
                    let layout = RelevanceWideLayout<Story>.layout(before: cache.before, selected: cache.selected, after: cache.after, plan: plan)
                    makeStyledGridGroups(layout.before,
                                         startingOrdinal: 0, gridItems: gridItems,
                                         rowSpacing: spacing.vertical, padding: padding,
                                         config: config, palette: palette,
                                         isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                                         clipRadius: clipRadius, shadow: shadow, reader: reader)
                    makeRelevanceHeaders(layout.openStory)
                    if cache.selected != nil {
                        makeStoryView(reader: reader)
                            .frame(maxWidth: .infinity)
                            .id(storyViewID)
                    }
                    makeStyledGridGroups(layout.after,
                                         startingOrdinal: afterStartOrdinal, gridItems: gridItems,
                                         rowSpacing: spacing.vertical, padding: padding,
                                         config: config, palette: palette,
                                         isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                                         clipRadius: clipRadius, shadow: shadow, reader: reader)
                }
                makeNewStoriesRow(atBottom: true)
                makeRelevanceHeaders(plan.trailing)
                makeLoadingView()
            } else if cache.isPhoneOrCompact {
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
                let isStoryVisiblyOpen = cache.selected != nil &&
                    cache.inlineStoryPhase != .collapsed &&
                    cache.inlineStoryPhase != .collapsing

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

                if cache.selected != nil {
                    Section {
                        makeStoryView(reader: reader)
                            .frame(maxWidth: .infinity)
                            .id(storyViewID)
                    } header: {
                        makeInlineFeedBarSectionHeader()
                    }
                }

                if !cache.after.isEmpty {
                    makeGridRuns(stories: cache.after, startingOrdinal: afterStartOrdinal, gridItems: gridItems,
                                 rowSpacing: spacing.vertical, config: config, palette: palette,
                                 isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                                 clipRadius: clipRadius, shadow: shadow, reader: reader)
                        .padding(.top, isStoryVisiblyOpen ? spacing.vertical : 0)
                        .padding(.leading, padding.leading)
                        .padding(.trailing, padding.trailing)
                        .padding(.bottom, padding.bottom)
                }

                makeNewStoriesRow(atBottom: true)
                makeLoadingView()
            }
        }
    }

    @ViewBuilder
    private func makeStyledGridGroups(_ groups: [RelevanceCardGroup<Story>],
                                      startingOrdinal: Int,
                                      gridItems: [GridItem],
                                      rowSpacing: CGFloat,
                                      padding: EdgeInsets,
                                      config: StoryGridConfig,
                                      palette: StoryCardPalette,
                                      isCompactCard: Bool,
                                      fixedHeight: CGFloat?,
                                      clipRadius: CGFloat,
                                      shadow: StoryCardShadowStyle,
                                      reader: GeometryProxy) -> some View {
        let offsets: [Int] = {
            var running = startingOrdinal
            return groups.map { group in
                let start = running
                running += group.stories.filter { !$0.isClusterStory }.count
                return start
            }
        }()
        ForEach(Array(groups.enumerated()), id: \.element.id) { index, group in
            makeRelevanceHeaders(group.headers)
            makeGridRuns(stories: group.stories, startingOrdinal: offsets[index], gridItems: gridItems,
                         rowSpacing: rowSpacing, config: config, palette: palette,
                         isCompactCard: isCompactCard, fixedHeight: fixedHeight,
                         clipRadius: clipRadius, shadow: shadow, reader: reader)
                .padding(padding)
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
                    footer: VStack(spacing: 0) {
                        makeNewStoriesRow(atBottom: true)
                        makeRelevanceHeaders(cache.relevanceHeaders?.trailing ?? [])
                        makeLoadingView()
                    }) {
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
                makeOpenStoryRelevanceHeaders()
                if let story = cache.selected {
                    Section {
                        if cache.isList && !cache.isDashboard {
                            // FeedDetailGridView.swift keeps the selected List story as its exact read-state ListStoryRow
                            // while only StoryPagesView below expands and collapses.
                            VStack(spacing: 0) {
                                makeCardView(for: story, reader: reader, isInlineListHeader: true)
                                makeStoryView(reader: reader, showsHeaderBar: false)
                            }
                            .id(storyViewID)
                        } else {
                            makeStoryView(reader: reader)
                                .id(storyViewID)
                        }
                    } header: {
                        makeInlineFeedBarSectionHeader()
                    }
                }
            } else if let story = cache.selected {
                makeCardView(for: story, reader: reader)
                    .id(story.id)
            }

            Section(footer: VStack(spacing: 0) {
                        makeNewStoriesRow(atBottom: true)
                        makeRelevanceHeaders(cache.relevanceHeaders?.trailing ?? [])
                        makeLoadingView()
                    }) {
                ForEach(cache.after, id: \.id) { story in
                    makeCardView(for: story, reader: reader)
                }
            }
        }
    }

    @ViewBuilder
    func makeCardView(for story: Story, reader: GeometryProxy, isInlineListHeader: Bool = false) -> some View {
        // FeedDetailGridView.swift: a list in relevance order shows a group's header above its first card in the
        // layouts that stack their cards (RelevanceViews.swift); the grid puts it above the group's row of cards.
        if !cache.isGrid && !isInlineListHeader {
            makeRelevanceHeaders(cache.relevanceHeaders?.before[story.hash] ?? [])
        }
        CardView(feedDetailInteraction: feedDetailInteraction, cache: cache, dash: nil, story: story,
                 listWidth: reader.size.width, isInlineListHeader: isInlineListHeader)
            .transformAnchorPreference(key: CardKey.self, value: .bounds) {
                $0.append(CardFrame(id: "\(story.id)", frame: reader[$1]))
            }
            .onPreferenceChange(CardKey.self) {
                // NewStoriesPill.swift slides new cards in from above the top edge, which isn't the reader scrolling.
                if !isInlineListHeader,
                   !story.isClusterStory,
                   feedDetailInteraction.isMarkReadOnScroll,
                   StoryScrollReadDecision.shouldMarkRead(storyID: "\(story.id)", frames: $0),
                   cache.newStoryArrivals.marksOnScroll(story.hash) {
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
    func makeInlineFeedBarSectionHeader() -> some View {
        if cache.isGridView, !cache.isPhoneOrCompact, let story = cache.selected {
            InlineStoryFeedBarView(
                cache: cache,
                story: story,
                scrollMetrics: inlineStoryScrollMetrics,
                isPinnedHeader: true
            )
        }
    }

    @ViewBuilder
    func makeStoryView(reader: GeometryProxy, showsHeaderBar: Bool = true) -> some View {
        if cache.isGridView, !cache.isPhoneOrCompact, let story = cache.selected {
            StoryView(
                cache: cache,
                story: story,
                interaction: feedDetailInteraction,
                showsHeaderBar: showsHeaderBar,
                availableViewportHeight: reader.size.height
            )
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

    /// Group headers of a list in relevance order, from the plan StoryCache.swift works out once per reload.
    @ViewBuilder
    func makeRelevanceHeaders(_ headers: [RelevanceGroupHeader]) -> some View {
        if !headers.isEmpty, let controller = NewsBlurAppDelegate.shared?.feedDetailViewController {
            VStack(spacing: 0) {
                ForEach(headers, id: \.tier) { header in
                    RelevanceGroupHeaderView(header: header,
                                             toggle: { RelevanceGroupActions.toggle(tier: header.tier, controller: controller) },
                                             markRead: { RelevanceGroupActions.markRead(tier: header.tier, controller: controller) })
                }
            }
        }
    }

    /// The grid in relevance order: each group's cards in a section of their own under its header, which spans the
    /// grid's width, and a collapsed group's header where its cards would be.
    @ViewBuilder
    func makeRelevanceGridSections(plan: RelevanceHeaderPlan, reader: GeometryProxy) -> some View {
        Section(header: makeNewStoriesRow(atBottom: false)) { EmptyView() }
        if cache.isPhoneOrCompact {
            makeRelevanceGridGroups(RelevanceCardGroup.groups(cache.before + [cache.selected].compactMap { $0 } + cache.after,
                                                              plan: plan), reader: reader)
        } else {
            let layout = RelevanceWideLayout<Story>.layout(before: cache.before, selected: cache.selected, after: cache.after,
                                                           plan: plan)
            makeRelevanceGridGroups(layout.before, reader: reader)
            if cache.isGridView {
                EmptyView()
                    .id(storyViewID)
            }
            Section(header: VStack(spacing: 0) {
                makeRelevanceHeaders(layout.openStory)
                makeStoryView(reader: reader)
            }) { EmptyView() }
            makeRelevanceGridGroups(layout.after, reader: reader)
        }
        Section(footer: VStack(spacing: 0) {
            makeNewStoriesRow(atBottom: true)
            makeRelevanceHeaders(plan.trailing)
            makeLoadingView()
        }) { EmptyView() }
    }

    /// The headers of the open story's group, above the story view in the wide layouts, which show the open story
    /// there rather than among the cards (RelevanceWideLayout).
    @ViewBuilder
    func makeOpenStoryRelevanceHeaders() -> some View {
        if cache.isGridView, !cache.isPhoneOrCompact, let plan = cache.relevanceHeaders {
            makeRelevanceHeaders(RelevanceWideLayout<Story>.openStoryHeaders(plan, selected: cache.selected))
        }
    }

    @ViewBuilder
    func makeRelevanceGridGroups(_ groups: [RelevanceCardGroup<Story>], reader: GeometryProxy) -> some View {
        ForEach(groups) { group in
            Section(header: makeRelevanceHeaders(group.headers)) {
                ForEach(group.stories, id: \.id) { story in
                    makeCardView(for: story, reader: reader)
                        .id(story.id)
                }
            }
        }
    }

    @ViewBuilder
    func makeLoadingView() -> some View {
        FeedDetailLoadingView(feedDetailInteraction: feedDetailInteraction, cache: cache)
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

/// FeedDetailGridView.swift: what the relevance layouts need of a card: its identity and its story hash, which the
/// header plan is keyed by. Story is one; the layout rules need nothing else of it.
@MainActor protocol RelevanceCard {
    var id: String { get }
    var hash: String { get }
}

extension Story: RelevanceCard {}

/// FeedDetailGridView.swift: the grid's cards in relevance order, cut where a group's headers go.
@MainActor struct RelevanceCardGroup<Card: RelevanceCard>: Identifiable {
    let id: String
    let headers: [RelevanceGroupHeader]
    let stories: [Card]

    static func groups(_ stories: [Card], plan: RelevanceHeaderPlan) -> [RelevanceCardGroup<Card>] {
        var groups: [RelevanceCardGroup<Card>] = []
        var headers: [RelevanceGroupHeader] = []
        var run: [Card] = []
        for story in stories {
            if let above = plan.before[story.hash], !above.isEmpty {
                if let first = run.first { groups.append(RelevanceCardGroup(id: first.id, headers: headers, stories: run)) }
                headers = above
                run = []
            }
            run.append(story)
        }
        if let first = run.first { groups.append(RelevanceCardGroup(id: first.id, headers: headers, stories: run)) }
        return groups
    }
}

/// FeedDetailGridView.swift: the wide layouts in relevance order, where the open story shows in the story view between
/// the cards before it and after it. The headers keyed to the open story go above the story view, so every header of
/// the plan is drawn once wherever the open story sits, also when it is first, or alone, in its group.
@MainActor struct RelevanceWideLayout<Card: RelevanceCard> {
    let before: [RelevanceCardGroup<Card>]
    let openStory: [RelevanceGroupHeader]
    let after: [RelevanceCardGroup<Card>]

    static func openStoryHeaders(_ plan: RelevanceHeaderPlan, selected: Card?) -> [RelevanceGroupHeader] {
        selected.flatMap { plan.before[$0.hash] } ?? []
    }

    static func layout(before: [Card], selected: Card?, after: [Card], plan: RelevanceHeaderPlan) -> RelevanceWideLayout<Card> {
        RelevanceWideLayout(before: RelevanceCardGroup.groups(before, plan: plan),
                            openStory: openStoryHeaders(plan, selected: selected),
                            after: RelevanceCardGroup.groups(after, plan: plan))
    }
}
