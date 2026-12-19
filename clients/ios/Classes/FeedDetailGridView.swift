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

/// A list or grid layout of story cards for the feed detail view.
struct FeedDetailGridView: View {
    var feedDetailInteraction: FeedDetailInteraction
    
    @ObservedObject var cache: StoryCache
    
    @State private var scrollOffset = CGPoint()
    
    let storyViewID = "storyViewID"
    
    var columns: [GridItem] {
        if cache.isGrid {
            return Array(repeating: GridItem(.flexible(), spacing: 20), count: cache.settings.gridColumns)
        } else {
            return [GridItem(.flexible())]
        }
    }
    
    var cardHeight: CGFloat {
        return cache.settings.gridHeight
    }
    
    var body: some View {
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
                    .onChange(of: cache.placedArrival) { _, arrival in
                        // FeedDetailGridView.swift: the first new story placed in its group in a list in relevance
                        // order comes into view, scrolling only as far as it needs (NewStoriesPill.swift).
                        guard let arrival else { return }
                        withAnimation(ReaderMotion.reduceMotion ? nil :
                                        .easeInOut(duration: NewStoriesArrivalTiming.scrollDuration)) {
                            scroller.scrollTo(arrival.hash)
                        }
                    }
                    .onAppear() {
                        if cache.isGridView {
                            scroller.scrollTo(storyViewID, anchor: .top)
                        }
                    }
                    .if(cache.isGrid) { view in
                        view.padding()
                    }
                }
            }
            .accessibilityIdentifier("story-titles-scroll")
            .onScrollPhaseChange { _, phase in
                if phase != .idle { cache.motionSession.stopEntrances() }
            }
            .environment(\.readerMotionViewport, reader.frame(in: .global))
            .accessibilityElement(children: .contain)
            .modify({ view in
#if !targetEnvironment(macCatalyst)
                if #available(iOS 15.0, *) {
                    view.refreshable {
                        if cache.canPullToRefresh {
                            feedDetailInteraction.pullToRefresh()
                        }
                    }
                }
#endif
            })
        }
        .background(Color.themed([0xE0E0E0, 0xF3E2CB, 0x363636, 0x000000]))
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
            LazyVGrid(columns: columns, spacing: 20) {
                makeCardSections(reader: reader)
            }
        } else {
            LazyVStack(spacing: 0) {
                makeCardSections(reader: reader)
            }
        }
    }

    @ViewBuilder
    func makeCardSections(reader: GeometryProxy) -> some View {
        if cache.isGrid, let plan = cache.relevanceHeaders {
            makeRelevanceGridSections(plan: plan, reader: reader)
        } else if cache.isPhoneOrCompact {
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
                EmptyView()
                    .id(storyViewID)
            } else if let story = cache.selected {
                makeCardView(for: story, reader: reader)
                    .id(story.id)
            }

            Section(header: VStack(spacing: 0) {
                        makeOpenStoryRelevanceHeaders()
                        makeStoryView(reader: reader)
                    },
                    footer: VStack(spacing: 0) {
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
    func makeCardView(for story: Story, reader: GeometryProxy) -> some View {
        // FeedDetailGridView.swift: a list in relevance order shows a group's header above its first card in the
        // layouts that stack their cards (RelevanceViews.swift); the grid puts it above the group's row of cards.
        if !cache.isGrid {
            makeRelevanceHeaders(cache.relevanceHeaders?.before[story.hash] ?? [])
        }
        CardView(feedDetailInteraction: feedDetailInteraction, cache: cache, dash: nil, story: story)
            .transformAnchorPreference(key: CardKey.self, value: .bounds) {
                $0.append(CardFrame(id: "\(story.id)", frame: reader[$1]))
            }
            .onPreferenceChange(CardKey.self) {
                // NewStoriesPill.swift slides new cards in from above the top edge, which isn't the reader scrolling.
                if !story.isClusterStory,
                   feedDetailInteraction.isMarkReadOnScroll,
                   StoryScrollReadDecision.shouldMarkRead(storyID: "\(story.id)", frames: $0),
                   cache.newStoryArrivals.marksOnScroll(story.hash) {
                    NSLog("🐓 Scrolled off the top: \(story.debugTitle): \($0)")
                    
//                    withAnimation(Animation.spring().delay(2)) {
                        feedDetailInteraction.read(story: story)
//                    }
                }
            }
            .onAppear {
                if !story.isClusterStory {
                    feedDetailInteraction.visible(story: story)
                }
            }
            .if(cache.isGrid) { view in
                view.frame(height: cardHeight)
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
        if let row = cache.newStoriesRow, row.atBottom == atBottom {
            NewStoriesRowView(row: row, isGrid: cache.isGrid)
        }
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
