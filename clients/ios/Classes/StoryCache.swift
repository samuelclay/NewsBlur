//
//  StoryCache.swift
//  NewsBlur
//
//  Created by David Sinclair on 2024-04-04.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import Foundation
import SwiftUI

// The Folder, Feed, Story, and StoryCache classes could be quite useful going forward; Rather than calling getStory() to get the dictionary, could have a variation that returns a Story instance. Could fetch from the cache if available, or make and cache one from the dictionary. Would need to remove it from the cache when changing anything about a story. Could perhaps make the cache part of StoriesCollection.

/// A cache of stories for the feed detail grid-based view.
@MainActor class StoryCache: ObservableObject {
    let appDelegate: NewsBlurAppDelegate

    init(appDelegate: NewsBlurAppDelegate? = nil) {
        self.appDelegate = appDelegate ?? NewsBlurAppDelegate.shared!
    }
    
    let settings = StorySettings()
    let motionSession = ReaderMotionSession()
    /// NewStoriesPill.swift's plan for the cards the new stories pill slides into the list.
    let newStoryArrivals = NewStoryArrivals()
    
    var isDarkTheme: Bool {
        return ThemeManager.shared.isDarkTheme
    }
    
    /// Using a list-style grid view layout for the story titles and story pages.
    var isList: Bool {
        return appDelegate.detailViewController?.layout == .list || isDashboard
    }
    
    /// Using a magazine-style grid view layout for the story titles and story pages.
    var isMagazine: Bool {
        return appDelegate.detailViewController?.layout == .magazine && !isDashboard
    }
    
    /// Using a grid-style grid view layout for the story titles and story pages.
    var isGrid: Bool {
        return appDelegate.detailViewController?.layout == .grid && !isDashboard
    }
    
    /// Using the list, magazine, or grid layout based on the grid view.
    var isGridView: Bool {
        return appDelegate.detailViewController?.storyTitlesInGridView ?? false
    }
    
    /// Using the dashboard layout based on the grid view.
    var isDashboard: Bool {
        return appDelegate.detailViewController?.storyTitlesInDashboard ?? false
    }

    /// Using the experimental replacement for the classic story titles pane.
    var isNonGridStoryTitlesLayout: Bool {
        return !isGridView && !isDashboard
    }
    
    var isPhone: Bool {
        return appDelegate.detailViewController?.isPhone ?? false
    }
    
    var isCompact: Bool {
        return appDelegate.detailViewController?.isCompact ?? false
    }
    
    var isPhoneOrCompact: Bool {
        return appDelegate.detailViewController?.isPhoneOrCompact ?? false
    }
    
    var canPullToRefresh: Bool {
        return appDelegate.feedDetailViewController?.canPullToRefresh ?? false
    }
    
    @Published var before = [Story]()
    @Published var selected: Story?
    @Published var after = [Story]()
    /// StoryCache.swift drives the iPad/Mac inline story accordion phase in FeedDetailStoryView.swift.
    @Published var inlineStoryPhase: InlineStoryPresentationPhase = .expanded
    /// Incremented on tap-to-open / tap-to-switch so InlineStoryHeightModel resets to initialHeight instead of holding an old tall story's height.
    @Published var inlineStoryResetHeightToken: UInt64 = 0
    /// StoryCache.swift suppresses the post-collapse scroll-to-card jump in List view so tapping a mid-screen row to close keeps it stationary.
    var suppressNextCloseScroll = false
    /// NewStoriesPill.swift's inline "N new stories" row, standing in for a tucked-away pill.
    @Published var newStoriesRow: NewStoriesRowState?
    /// The team's banner above a team folder's or site's cards (TeamReading.swift), or nil.
    @Published var teamBanner: TeamBanner?
    /// A list in relevance order's group headers, worked out once per reload (RelevanceOrder.swift), or nil.
    @Published var relevanceHeaders: RelevanceHeaderPlan?
    /// The first run card and its line above a list in relevance order's first group (RelevanceViews.swift), or nil.
    @Published var relevanceIntro: RelevanceIntro?
    /// The first new story the pill placed in its group in a list in relevance order, which FeedDetailGridView.swift
    /// scrolls to (NewStoriesPill.swift presentNewStoriesInCards), or nil.
    @Published var placedArrival: PlacedArrival?
    @Published var openSwipeStoryID: String?
    /// StoryCache.swift holds the bottom overlap (floating Liquid Glass toolbar + Listen mini player, or safe area)
    /// so FeedDetailGridView.swift scrolls edge-to-edge behind the bar while clearing the final card and scroll indicator.
    @Published var bottomBarInset: CGFloat = 0

    func updateBottomBarInset(_ newValue: CGFloat) {
        let clamped = max(0, newValue)
        guard abs(clamped - bottomBarInset) > 0.5 else { return }
        bottomBarInset = clamped
    }
    
    static private(set) var cachedDashboard = [DashList]()
    
    @Published var dashboardLeft = [DashList]()
    @Published var dashboardRight = [DashList]()
    
    var dashboardAll: [DashList] {
        return dashboardLeft + dashboardRight
    }
    
    var all: [Story] {
        if let selected {
            return before + [selected] + after
        } else {
            return before + after
        }
    }
    
    func story(with index: Int) -> Story? {
        return all.first(where: { $0.index == index } )
    }
    
    static var folder: Folder?
    
    static var feeds = [String : Feed]()
    
    var currentFeed: Feed?

    func reloadForTraining(story dictionary: AnyDictionary?) {
        // StoryCache.swift keeps a retained reader's trainer independent of the source list being browsed.
        before.removeAll()
        after.removeAll()
        openSwipeStoryID = nil
        suppressNextCloseScroll = false
        if inlineStoryPhase != .expanded {
            inlineStoryPhase = .expanded
        }
        selected = dictionary.map { Story(index: -1, dictionary: $0) }
        currentFeed = selected?.feed
    }
    
    func resetForAccountChange() {
        before.removeAll()
        selected = nil
        after.removeAll()
        openSwipeStoryID = nil
        suppressNextCloseScroll = false
        if inlineStoryPhase != .expanded {
            inlineStoryPhase = .expanded
        }
        currentFeed = nil
        Self.folder = nil
        Self.feeds.removeAll()
        Self.cachedDashboard.removeAll()
        dashboardLeft.removeAll()
        dashboardRight.removeAll()
    }

    private struct StoryIdentityKey: Hashable {
        let id: String
        let isClusterStory: Bool
    }

    private static func storyIdentifier(for dictionary: AnyDictionary?, index: Int) -> String {
        if let storyHash = dictionary?["story_hash"] as? String, !storyHash.isEmpty {
            return storyHash
        }
        return "story-\(index)"
    }

    private static func clusterIdentifier(for clusterDictionary: AnyDictionary, parentIndex: Int) -> String {
        if let storyHash = clusterDictionary["story_hash"] as? String, !storyHash.isEmpty {
            return storyHash
        }
        return "cluster-\(parentIndex)"
    }

    private static func sameStoryIdentities(_ lhs: [Story], _ rhs: [Story]) -> Bool {
        guard lhs.count == rhs.count else { return false }
        for (left, right) in zip(lhs, rhs) where left !== right {
            return false
        }
        return true
    }

    private func buildReusableMap() -> [StoryIdentityKey: [Story]] {
        var reusable = [StoryIdentityKey: [Story]]()
        for existing in all {
            reusable[StoryIdentityKey(id: existing.id, isClusterStory: existing.isClusterStory), default: []].append(existing)
        }
        return reusable
    }

    private func takeReusable(id: String,
                              isClusterStory: Bool,
                              from reusable: inout [StoryIdentityKey: [Story]]) -> Story? {
        let key = StoryIdentityKey(id: id, isClusterStory: isClusterStory)
        guard var bucket = reusable[key], !bucket.isEmpty else {
            return nil
        }
        let match = bucket.removeFirst()
        reusable[key] = bucket.isEmpty ? nil : bucket
        return match
    }

    private func storyModel(forLocation location: Int,
                            selectedIndex: Int,
                            storiesCollection: StoriesCollection,
                            reusable: inout [StoryIdentityKey: [Story]]) -> Story {
        let dictionary = storyDictionary(at: location)
        let id = Self.storyIdentifier(for: dictionary, index: location)
        if let existing = takeReusable(id: id, isClusterStory: false, from: &reusable) {
            if let dictionary {
                existing.update(index: location,
                                dictionary: dictionary,
                                storiesCollection: storiesCollection,
                                appDelegate: appDelegate,
                                isSelected: location == selectedIndex)
            }
            return existing
        }
        if let dictionary {
            return Story(index: location,
                         dictionary: dictionary,
                         storiesCollection: storiesCollection,
                         appDelegate: appDelegate)
        }
        return Story(index: location)
    }

    func reload() {
        guard let storiesCollection = appDelegate.storiesCollection else {
            return
        }

        if openSwipeStoryID != nil {
            openSwipeStoryID = nil
        }
        
        let storyCount = Int(storiesCollection.storyLocationsCount)
        var beforeSelection = [Int]()
        var selectedIndex = -999
        var afterSelection = [Int]()
        
        if storyCount > 0 {
            selectedIndex = storiesCollection.locationOfActiveStory()
            
            if selectedIndex < 0 {
                beforeSelection = Array(0..<storyCount)
            } else {
                beforeSelection = Array(0..<selectedIndex)
                
                if selectedIndex + 1 < storyCount {
                    afterSelection = Array(selectedIndex + 1..<storyCount)
                }
            }
        }
        
        if let folderId = storiesCollection.activeFolder {
            Self.folder = Folder(id: folderId)
        } else {
            Self.folder = nil
        }
        
        Self.feeds.removeAll()
        
        if let dictionary = storiesCollection.activeFeed {
            let feed = Feed(dictionary: dictionary)
            Self.feeds[feed.id] = feed
            currentFeed = feed
        } else {
            currentFeed = nil
        }

        // StoryCache.swift reuses existing Story instances by ID so SwiftUI preserves view identity
        // (`ObjectIdentifier(story)`) across read-state changes and animates opacity fades smoothly.
        var reusable = buildReusableMap()
        let newBefore: [Story]
        let newSelected: Story?
        var newAfter: [Story]
        
        relevanceHeaders = RelevanceList.shared.headerPlan(storiesCollection)
        relevanceIntro = RelevanceList.shared.intro(storiesCollection)

        if isNonGridStoryTitlesLayout {
            newBefore = beforeSelection.flatMap {
                visibleRows(for: $0, selectedIndex: selectedIndex, storiesCollection: storiesCollection, reusable: &reusable)
            }
            newSelected = selectedIndex >= 0
                ? storyModel(forLocation: selectedIndex, selectedIndex: selectedIndex, storiesCollection: storiesCollection, reusable: &reusable)
                : nil
            newAfter = afterSelection.flatMap {
                visibleRows(for: $0, selectedIndex: selectedIndex, storiesCollection: storiesCollection, reusable: &reusable)
            }

            if let newSelected {
                newAfter = visibleClusterRows(for: newSelected.index, reusable: &reusable) + newAfter
            }
        } else {
            newBefore = beforeSelection.map {
                storyModel(forLocation: $0, selectedIndex: selectedIndex, storiesCollection: storiesCollection, reusable: &reusable)
            }
            newSelected = selectedIndex >= 0
                ? storyModel(forLocation: selectedIndex, selectedIndex: selectedIndex, storiesCollection: storiesCollection, reusable: &reusable)
                : nil
            newAfter = afterSelection.map {
                storyModel(forLocation: $0, selectedIndex: selectedIndex, storiesCollection: storiesCollection, reusable: &reusable)
            }
        }

        if !Self.sameStoryIdentities(before, newBefore) {
            before = newBefore
        }
        if selected !== newSelected {
            selected = newSelected
        }
        if !Self.sameStoryIdentities(after, newAfter) {
            after = newAfter
        }
        // StoryCache.swift ensures StoryView never stays stuck collapsed outside inline grid mode or when no story is selected.
        if (!isGridView || isPhoneOrCompact || isDashboard || selected == nil),
           inlineStoryPhase != .expanded {
            inlineStoryPhase = .expanded
        }
    }
    
    func reload(story: Story) {
        guard !story.isClusterStory else {
            reload()
            return
        }

        guard let storiesCollection = appDelegate.storiesCollection else {
            return
        }

        refreshRelevanceHeaders(storiesCollection: storiesCollection)

        let resolvedLocation: Int?
        if let dict = storyDictionary(at: story.index),
           Self.storyIdentifier(for: dict, index: story.index) == story.id {
            resolvedLocation = story.index
        } else {
            let hash = story.hash.isEmpty ? story.id : story.hash
            let found = storiesCollection.location(ofStoryId: hash)
            resolvedLocation = found >= 0 ? found : nil
        }

        guard let location = resolvedLocation, let dict = storyDictionary(at: location) else {
            reload()
            return
        }

        let selectedIndex = storiesCollection.locationOfActiveStory()
        story.update(index: location,
                     dictionary: dict,
                     storiesCollection: storiesCollection,
                     appDelegate: appDelegate,
                     isSelected: location == selectedIndex)
        refreshClusterRowsInPlace(forParentLocation: location, parentStory: dict)
    }

    // StoryCache.swift: a story read or unread changes its relevance group's count.
    private func refreshRelevanceHeaders(storiesCollection: StoriesCollection) {
        let headers = RelevanceList.shared.headerPlan(storiesCollection)
        if headers != relevanceHeaders { relevanceHeaders = headers }
        let intro = RelevanceList.shared.intro(storiesCollection)
        if intro != relevanceIntro { relevanceIntro = intro }
    }

    /// Updates cached SwiftUI `Story` instances (and any attached cluster rows) in place for `locations`
    /// without replacing `Story` identities, letting Grid, Magazine, and CardView fade smoothly.
    @discardableResult
    func refreshReadState(forStoryLocations locations: IndexSet) -> Bool {
        guard !locations.isEmpty, let storiesCollection = appDelegate.storiesCollection else {
            return false
        }
        let selectedIndex = storiesCollection.locationOfActiveStory()
        var updatedAny = false
        for story in all where !story.isClusterStory && locations.contains(story.index) {
            guard let dict = storyDictionary(at: story.index),
                  Self.storyIdentifier(for: dict, index: story.index) == story.id else {
                continue
            }
            story.update(index: story.index,
                         dictionary: dict,
                         storiesCollection: storiesCollection,
                         appDelegate: appDelegate,
                         isSelected: story.index == selectedIndex)
            refreshClusterRowsInPlace(forParentLocation: story.index, parentStory: dict)
            updatedAny = true
        }
        if updatedAny {
            refreshRelevanceHeaders(storiesCollection: storiesCollection)
        }
        return updatedAny
    }

    /// Updates a single cached SwiftUI `Story` (or cluster child) matching `storyHash` in place.
    @discardableResult
    func refreshReadState(forStoryHash storyHash: String) -> Bool {
        guard !storyHash.isEmpty, let storiesCollection = appDelegate.storiesCollection else {
            return false
        }
        let location = storiesCollection.location(ofStoryId: storyHash)
        if location >= 0, let dict = storyDictionary(at: location) {
            if let existing = all.first(where: { !$0.isClusterStory && ($0.hash == storyHash || $0.id == storyHash) }) {
                let selectedIndex = storiesCollection.locationOfActiveStory()
                existing.update(index: location,
                                dictionary: dict,
                                storiesCollection: storiesCollection,
                                appDelegate: appDelegate,
                                isSelected: location == selectedIndex)
                refreshClusterRowsInPlace(forParentLocation: location, parentStory: dict)
                refreshRelevanceHeaders(storiesCollection: storiesCollection)
                return true
            }
        }
        if let clusterStory = all.first(where: { $0.isClusterStory && ($0.hash == storyHash || $0.id == storyHash) }),
           let parentLocation = clusterStory.parentStoryIndex,
           let parentDict = storyDictionary(at: parentLocation),
           let clusterList = parentDict["cluster_stories"] as? [AnyDictionary],
           let matchingCluster = clusterList.first(where: { ($0["story_hash"] as? String) == storyHash }) {
            clusterStory.updateCluster(parentIndex: parentLocation,
                                       clusterDictionary: matchingCluster,
                                       parentStory: parentDict,
                                       appDelegate: appDelegate)
            refreshRelevanceHeaders(storiesCollection: storiesCollection)
            return true
        }
        return false
    }

    private func refreshClusterRowsInPlace(forParentLocation location: Int, parentStory: AnyDictionary) {
        let clusterRows = all.filter { $0.isClusterStory && $0.parentStoryIndex == location }
        guard !clusterRows.isEmpty,
              let rawClusters = parentStory["cluster_stories"] as? [AnyDictionary] else {
            return
        }
        var byHash = [String: AnyDictionary]()
        for item in rawClusters {
            if let hash = item["story_hash"] as? String, !hash.isEmpty {
                byHash[hash] = item
            }
        }
        for clusterRow in clusterRows {
            let clusterDict = byHash[clusterRow.hash] ?? byHash[clusterRow.id] ?? clusterRow.dictionary
            clusterRow.updateCluster(parentIndex: location,
                                     clusterDictionary: clusterDict,
                                     parentStory: parentStory,
                                     appDelegate: appDelegate)
        }
    }
    
    func prepareDashboard() {
        let oldDashes = Self.cachedDashboard
        
        var localDashboard = [DashList]()
        
        dashboardLeft.removeAll()
        dashboardRight.removeAll()
        
        NSLog("🎛️ prepareDashboard")
        
        guard let dashboardArray = appDelegate.dashboardArray as? [[String : Any]] else {
            return
        }
        
        for (index, dashInfo) in dashboardArray.enumerated() {
            guard let riverId = dashInfo["river_id"] as? String,
                  let order = dashInfo["river_order"] as? Int,
                  let sideString = dashInfo["river_side"] as? String, let side = DashList.Side(rawValue: sideString) else {
                continue
            }
            
            let oldDash = index < oldDashes.count ? oldDashes[index] : nil
            let dash = DashList(index: index, side: side, order: order, riverId: riverId, oldDash: oldDash)
            
            localDashboard.append(dash)
            
            if side == .left {
                dashboardLeft.append(dash)
            } else {
                dashboardRight.append(dash)
            }
        }
        
        if localDashboard.count > dashboardArray.count {
            localDashboard.removeLast(localDashboard.count - dashboardArray.count)
        }
        
        dashboardLeft.sort { $0.order < $1.order }
        dashboardRight.sort { $0.order < $1.order }
        
        updateDashIndexesAndOrder()
        
        NSLog("🎛️ ...dashboardLeft: \(dashboardLeft.count), dashboardRight: \(dashboardRight.count)")
    }
    
    func updateDashIndexesAndOrder() {
        var index = 0
        
        dashboardLeft = updateIndexAndOrder(of: dashboardLeft, index: &index)
        dashboardRight = updateIndexAndOrder(of: dashboardRight, index: &index)
        
        Self.cachedDashboard = dashboardLeft + dashboardRight
    }
    
    private func updateIndexAndOrder(of dashSide: [DashList], index: inout Int) -> [DashList] {
        var dashes = [DashList]()
        
        for (order, dash) in dashSide.enumerated() {
            dash.id = UUID()
            dash.index = index
            dash.order = order
            
            dashes.append(dash)
            
            index += 1
        }
        
        return dashes
    }

    private func visibleRows(for location: Int,
                             selectedIndex: Int,
                             storiesCollection: StoriesCollection,
                             reusable: inout [StoryIdentityKey: [Story]]) -> [Story] {
        guard let storyDictionary = storyDictionary(at: location) else {
            return []
        }

        var rows = [storyModel(forLocation: location,
                               selectedIndex: selectedIndex,
                               storiesCollection: storiesCollection,
                               reusable: &reusable)]

        if selectedIndex < 0 || location != selectedIndex {
            rows.append(contentsOf: visibleClusterRows(for: location, parentStory: storyDictionary, reusable: &reusable))
        }

        return rows
    }

    private func visibleClusterRows(for location: Int,
                                    reusable: inout [StoryIdentityKey: [Story]]) -> [Story] {
        guard let storyDictionary = storyDictionary(at: location) else {
            return []
        }

        return visibleClusterRows(for: location, parentStory: storyDictionary, reusable: &reusable)
    }

    private func visibleClusterRows(for location: Int,
                                    parentStory: AnyDictionary,
                                    reusable: inout [StoryIdentityKey: [Story]]) -> [Story] {
        guard isNonGridStoryTitlesLayout else {
            return []
        }

        guard UserDefaults.standard.bool(forKey: "story_clustering") else {
            return []
        }

        guard let clusterStories = parentStory["cluster_stories"] as? [NSDictionary], !clusterStories.isEmpty else {
            return []
        }

        let visibleClusterStories = StoryClusterDisplayDecision.visibleClusterStories(
            clusterStories as NSArray,
            subscribedFeedIds: appDelegate.subscribedFeedIdsForStoryClusters() as NSSet,
            isPremiumArchive: appDelegate.isPremiumArchive
        ) as? [NSDictionary] ?? []

        return visibleClusterStories.compactMap { clusterStory in
            guard let clusterDictionary = clusterStory as? AnyDictionary else {
                return nil
            }

            let id = Self.clusterIdentifier(for: clusterDictionary, parentIndex: location)
            if let existing = takeReusable(id: id, isClusterStory: true, from: &reusable) {
                existing.updateCluster(parentIndex: location,
                                       clusterDictionary: clusterDictionary,
                                       parentStory: parentStory,
                                       appDelegate: appDelegate)
                return existing
            }
            return Story(parentIndex: location,
                         clusterDictionary: clusterDictionary,
                         parentStory: parentStory,
                         appDelegate: appDelegate)
        }
    }

    private func storyDictionary(at location: Int) -> AnyDictionary? {
        guard let storiesCollection = appDelegate.storiesCollection,
              location >= 0,
              location < storiesCollection.activeFeedStoryLocations.count,
              let row = storiesCollection.activeFeedStoryLocations[location] as? Int,
              row >= 0,
              row < storiesCollection.activeFeedStories.count else {
            return nil
        }

        return storiesCollection.activeFeedStories[row] as? AnyDictionary
    }
    
    func change(dash: DashList, to riverId: String) {
        dash.change(riverId: riverId)
        
        saveDashboard()
    }
    
    func addFirst(riverId: String) {
        let newDash = DashList(index: 0, side: .left, order: 0, riverId: riverId, oldDash: nil)
        
        dashboardLeft.append(newDash)
        
        updateDashIndexesAndOrder()
        
        saveDashboard()
    }
    
    func add(riverId: String, before: Bool, dash: DashList) {
        let newOrder = before ? dash.order : dash.order + 1
        let newDash = DashList(index: dash.index, side: dash.side, order: newOrder, riverId: riverId, oldDash: nil)
        
        if newDash.side == .left {
            dashboardLeft.insert(newDash, at: newDash.order)
        } else {
            dashboardRight.insert(newDash, at: newDash.order)
        }
        
        updateDashIndexesAndOrder()
        
        saveDashboard()
    }
    
    private func move(dash: DashList, from dashSide: inout [DashList], to index: Int) {
        dashSide.move(fromOffsets: IndexSet(integer: dash.order), toOffset: index)
    }
    
    func moveEarlier(dash: DashList) {
        if dash.side == .left {
            move(dash: dash, from: &dashboardLeft, to: dash.order - 1)
        } else {
            move(dash: dash, from: &dashboardRight, to: dash.order - 1)
        }
        
        updateDashIndexesAndOrder()
        saveDashboard()
    }
    
    func moveLater(dash: DashList) {
        if dash.side == .left {
            move(dash: dash, from: &dashboardLeft, to: dash.order + 2)
        } else {
            move(dash: dash, from: &dashboardRight, to: dash.order + 2)
        }
        
        updateDashIndexesAndOrder()
        saveDashboard()
    }
    
    func moveBetweenSides(dash: DashList) {
        silentlyRemove(dash: dash)
        
        if dash.side == .left {
            dashboardRight.insert(dash, at: 0)
            dash.side = .right
        } else {
            dashboardLeft.append(dash)
            dash.side = .left
        }
        
        updateDashIndexesAndOrder()
        saveDashboard()
    }
    
    private func remove(dash: DashList, from dashSide: inout [DashList]) {
        dashSide.remove(atOffsets: IndexSet(integer: dash.order))
    }
    
    private func silentlyRemove(dash: DashList) {
        if dash.side == .left {
            remove(dash: dash, from: &dashboardLeft)
        } else {
            remove(dash: dash, from: &dashboardRight)
        }
    }
    
    func remove(dash: DashList) {
        silentlyRemove(dash: dash)
        
        updateDashIndexesAndOrder()
        saveDashboard()
    }
    
    func saveDashboard() {
        // Reset this so any loading underway is ignored, and it starts loading from the top.
        appDelegate.feedDetailViewController.dashboardIndex = -1
        appDelegate.feedDetailViewController.dashboardSingleMode = false
        
        let endpoint = "reader/save_dashboard_rivers"
        let dashes = Self.cachedDashboard.map { $0.asDictionary }
        
        let parameters = ["dashboard_rivers" : dashes]
        
        Request(method: .post, endpoint: endpoint, parameters: parameters) { result in
            switch result {
                case .success(let response):
                    NSLog("🎛️ Successfully saved dashboard")
                    
                    if let response = response as? [String: Any], let dashboard = response["dashboard_rivers"] as? [Any] {
                        self.appDelegate.dashboardArray = dashboard
                        self.appDelegate.feedsViewController.loadDashboard()
                    }
                case .failure(let error):
                    NSLog("🎛️ Error saving dashboard: \(error)")
                    self.appDelegate.feedsViewController.loadDashboard()
            }
        }
    }
    
    func reloadDashboard(for index: Int) {
        NSLog("🎛️ reloadDashboard for \(index)")
        
        guard index >= 0, index < Self.cachedDashboard.count else {
            return
        }
        
        let dash = Self.cachedDashboard[index]
        
        dash.id = UUID()
        dash.folder = Self.folder
        dash.feeds = Array(Self.feeds.values)
        
//        if let feed = currentFeed, !dash.feeds.contains(feed) {
//            dash.feeds.append(feed)
//        }
        
        dash.stories = Array(before.prefix(dash.numberOfStories))
        
        NSLog("🎛️ ...reloaded dashboard for \(index); folder: \(dash.folder?.name ?? "?"); feeds: \(dash.feeds); stories: \(dash.stories ?? [])")
    }
    
    func redrawDashboard() {
        for dash in Self.cachedDashboard {
            dash.id = UUID()
        }
    }

    // MARK: - Regex Input State
    // Stored here so it survives TrainerView reconstruction (TrainerViewController
    // replaces hostingController.rootView on reload/viewWillAppear).
    var titleIsRegex = false
    var titlePattern = ""
    var textIsRegex = false
    var textPattern = ""
    var urlIsRegex = false
    var urlPattern = ""
    var authorIsRegex = false
    var authorPattern = ""
    /// TrainerHiddenTextSection.swift's typed Hide Text pattern.
    var startsWithHiddenText = false
    var hiddenTextIsRegex = false
    var hiddenTextPattern = ""
    /// TrainerHiddenTextSection.swift's copy of the trained story with the text saved patterns removed put back.
    var hiddenTextRevealedStory: (hash: String, html: String)?
}
