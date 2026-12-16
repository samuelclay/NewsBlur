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
    let appDelegate = NewsBlurAppDelegate.shared!
    
    let settings = StorySettings()
    let motionSession = ReaderMotionSession()
    /// NewStoriesPill.swift's plan for the cards the new stories pill slides into the list.
    let newStoryArrivals = NewStoryArrivals()
    
    var isDarkTheme: Bool {
        return ThemeManager.shared.isDarkTheme
    }
    
    /// Using a list-style grid view layout for the story titles and story pages.
    var isList: Bool {
        return appDelegate.detailViewController.layout == .list || isDashboard
    }
    
    /// Using a magazine-style grid view layout for the story titles and story pages.
    var isMagazine: Bool {
        return appDelegate.detailViewController.layout == .magazine && !isDashboard
    }
    
    /// Using a grid-style grid view layout for the story titles and story pages.
    var isGrid: Bool {
        return appDelegate.detailViewController.layout == .grid && !isDashboard
    }
    
    /// Using the list, magazine, or grid layout based on the grid view.
    var isGridView: Bool {
        return appDelegate.detailViewController.storyTitlesInGridView
    }
    
    /// Using the dashboard layout based on the grid view.
    var isDashboard: Bool {
        return appDelegate.detailViewController.storyTitlesInDashboard
    }

    /// Using the experimental replacement for the classic story titles pane.
    var isNonGridStoryTitlesLayout: Bool {
        return !isGridView && !isDashboard
    }
    
    var isPhone: Bool {
        return appDelegate.detailViewController.isPhone
    }
    
    var isCompact: Bool {
        return appDelegate.detailViewController.isCompact
    }
    
    var isPhoneOrCompact: Bool {
        return appDelegate.detailViewController.isPhoneOrCompact
    }
    
    var canPullToRefresh: Bool {
        return appDelegate.feedDetailViewController.canPullToRefresh
    }
    
    @Published var before = [Story]()
    @Published var selected: Story?
    @Published var after = [Story]()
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
        selected = dictionary.map { Story(index: -1, dictionary: $0) }
        currentFeed = selected?.feed
    }
    
    func resetForAccountChange() {
        before.removeAll()
        selected = nil
        after.removeAll()
        openSwipeStoryID = nil
        currentFeed = nil
        Self.folder = nil
        Self.feeds.removeAll()
        Self.cachedDashboard.removeAll()
        dashboardLeft.removeAll()
        dashboardRight.removeAll()
    }

    func reload() {
        guard let storiesCollection = appDelegate.storiesCollection else {
            return
        }

        openSwipeStoryID = nil
        
        let debug = Date()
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
        
        relevanceHeaders = RelevanceList.shared.headerPlan(storiesCollection)
        relevanceIntro = RelevanceList.shared.intro(storiesCollection)

        if isNonGridStoryTitlesLayout {
            before = beforeSelection.flatMap { visibleRows(for: $0, selectedIndex: selectedIndex) }
            selected = selectedIndex >= 0 ? Story(index: selectedIndex) : nil
            after = afterSelection.flatMap { visibleRows(for: $0, selectedIndex: selectedIndex) }

            if let selected {
                after = visibleClusterRows(for: selected.index) + after
            }
        } else {
            before = beforeSelection.map { Story(index: $0) }
            selected = selectedIndex >= 0 ? Story(index: selectedIndex) : nil
            after = afterSelection.map { Story(index: $0) }
        }
        
        // NSLog("🪿🎛️ ...reload: \(before.count) before, \(selected == nil ? "none" : selected!.debugTitle) selected, \(after.count) after, took \(-debug.timeIntervalSinceNow) seconds")
        
        
        //
        //        #warning("hack")
        //
        //        print("🪿 ... count: \(storyCount), index: \(selectedIndex)")
        //        print("🪿 ... before: \(before)")
        //        print("🪿 ... selection: \(selected == nil ? "none" : selected!.debugTitle)")
        //        print("🪿 ... after: \(after)")
        
        
        
    }
    
    func reload(story: Story) {
        guard !story.isClusterStory else {
            reload()
            return
        }

        // StoryCache.swift: a story read or unread changes its group's count.
        if let storiesCollection = appDelegate.storiesCollection {
            let headers = RelevanceList.shared.headerPlan(storiesCollection)
            if headers != relevanceHeaders { relevanceHeaders = headers }
            let intro = RelevanceList.shared.intro(storiesCollection)
            if intro != relevanceIntro { relevanceIntro = intro }
        }
        if story == selected {
            selected = Story(index: story.index)
        } else if let index = before.firstIndex(of: story) {
            before[index] = Story(index: story.index)
        } else if let index = after.firstIndex(of: story) {
            after[index] = Story(index: story.index)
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

    private func visibleRows(for location: Int, selectedIndex: Int) -> [Story] {
        guard let storyDictionary = storyDictionary(at: location) else {
            return []
        }

        var rows = [Story(index: location, dictionary: storyDictionary)]

        if selectedIndex < 0 || location != selectedIndex {
            rows.append(contentsOf: visibleClusterRows(for: location, parentStory: storyDictionary))
        }

        return rows
    }

    private func visibleClusterRows(for location: Int) -> [Story] {
        guard let storyDictionary = storyDictionary(at: location) else {
            return []
        }

        return visibleClusterRows(for: location, parentStory: storyDictionary)
    }

    private func visibleClusterRows(for location: Int, parentStory: AnyDictionary) -> [Story] {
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

            return Story(parentIndex: location, clusterDictionary: clusterDictionary, parentStory: parentStory)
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
