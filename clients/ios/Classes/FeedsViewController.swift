//
//  FeedsViewController.swift
//  NewsBlur
//
//  Created by David Sinclair on 2020-08-27.
//  Copyright © 2020 NewsBlur. All rights reserved.
//

import UIKit
import StoreKit

///Sidebar listing all of the feeds.
class FeedsViewController: FeedsObjCViewController {
    override func tableView(_ tableView: UITableView, contextMenuConfigurationForRowAt indexPath: IndexPath, point: CGPoint) -> UIContextMenuConfiguration? {
        guard GesturePreferences.feedLongPressShowsMenu,
              let folders = appDelegate.dictFoldersArray as? [String], folders.indices.contains(indexPath.section),
              let feeds = appDelegate.dictFolders[folders[indexPath.section]] as? [Any], feeds.indices.contains(indexPath.row),
              let cell = tableView.cellForRow(at: indexPath) else { return nil }
        let feedID = String(describing: feeds[indexPath.row])
        // FeedsViewController.swift never applies a subscription action to a saved-search alias.
        guard !appDelegate.isSavedSearch(feedID) else { return nil }
        let groups = feedActions(feedID: feedID, folder: folders[indexPath.section], source: cell)
        guard !groups.isEmpty else { return nil }
        return UIContextMenuConfiguration(identifier: nil, previewProvider: nil) { _ in RowActionMenus.menu(groups) }
    }

    struct Keys {
        static let reviewDate = "datePromptedForReview"
        static let reviewVersion = "versionPromptedForReview"
    }
    
    var appearCount = 0
    
    lazy var appVersion: String = {
        let infoDictionaryKey = kCFBundleVersionKey as String
        
        guard let currentVersion = Bundle.main.object(forInfoDictionaryKey: infoDictionaryKey) as? String else {
            fatalError("Expected to find a bundle version in the info dictionary")
        }
        
        return currentVersion
    }()
    
    var datePromptedForReview: Date {
        get {
            guard let date = UserDefaults.standard.object(forKey: Keys.reviewDate) as? Date else {
                let date = Date()
                UserDefaults.standard.set(date, forKey: Keys.reviewDate)
                return date
            }
            
            return date
        }
        set {
            UserDefaults.standard.set(newValue, forKey: Keys.reviewDate)
        }
    }
    
    var versionPromptedForReview: String {
        get {
            return UserDefaults.standard.string(forKey: Keys.reviewVersion) ?? ""
        }
        set {
            UserDefaults.standard.set(newValue, forKey: Keys.reviewVersion)
        }
    }
    
    @objc func addSubfolderFeeds() {
        for folderName in appDelegate.dictFoldersArray {
            if let folderName = folderName as? String {
                addSubfolderFeeds(for: folderName)
            }
        }
    }
    
    private func addSubfolderFeeds(for folderTitle: String) {
        guard let parentTitle = self.parentTitle(for: folderTitle) else {
            return
        }
        
        guard let childFeeds = appDelegate.dictFolders[folderTitle] as? [AnyHashable],
            let parentFeeds = appDelegate.dictFolders[parentTitle] as? [AnyHashable] else {
            return
        }
        
        let existingSubfolders = appDelegate.dictSubfolders[parentTitle] as? [AnyHashable] ?? []
        
        appDelegate.dictFolders[parentTitle] = unique(parentFeeds + childFeeds)
        appDelegate.dictSubfolders[parentTitle] = unique(existingSubfolders + childFeeds)
        
        addSubfolderFeeds(for: parentTitle)
    }
    
    private func unique(_ array: [AnyHashable]) -> [AnyHashable] {
        var seen: Set<AnyHashable> = []
        
        return array.filter { seen.insert($0).inserted }
    }
    
    @objc(parentTitleForFolderTitle:) func parentTitle(for folderTitle: String) -> String? {
        guard let range = folderTitle.range(of: " ▸ ", options: .backwards) else {
            return nil
        }
        
        return String(folderTitle[..<range.lowerBound])
    }
    
    @objc(parentTitlesForFolderTitle:) func parentTitles(for folderTitle: String) -> [String] {
        var parentTitles = [String]()
        
        guard let parentTitle = parentTitle(for: folderTitle) else {
            return []
        }
        
        parentTitles.append(parentTitle)
        parentTitles += self.parentTitles(for: parentTitle)
        
        return parentTitles
    }
    
    @objc(folderTitleForFullFolderPath:) func folderTitle(for fullFolderPath: String) -> String? {
        return fullFolderPath.components(separatedBy: " ▸ ").last
    }
    
    @objc(fullFolderPathForFolderTitle:) func fullFolderPath(for folderTitle: String) -> String? {
        let path = appDelegate.dictFoldersArray.first { folder in
            guard let folder = folder as? String else {
                return false
            }
            
            return folder.components(separatedBy: " ▸ ").last == folderTitle
        }
        
        return path as? String
    }
    
    // MARK: - Team folders (TeamFeedList.swift)

    /// The feed list's folders by name, as plain feed id strings, before or after subfolder feeds are added.
    private func feedIdLists(_ dictionary: [AnyHashable: Any]?) -> [String: [String]] {
        var lists: [String: [String]] = [:]
        guard let dictionary else { return lists }
        for (key, value) in dictionary {
            guard let name = key as? String, let ids = value as? [Any] else { continue }
            lists[name] = ids.map { "\($0)" }
        }
        return lists
    }

    /// The team folders that hold a site, deepest first, by native name.
    @objc(teamFolderNamesHoldingFeed:) func teamFolderNames(holding feedId: String) -> [String] {
        TeamFeedList.shared.teamFolderNames(holding: feedId, folderFeeds: feedIdLists(appDelegate.dictFolders),
                                            subfolderFeeds: feedIdLists(appDelegate.dictSubfolders))
    }

    /// The sites a folder holds itself, not through one of its folders.
    @objc(ownFeedIdsForFolder:) func ownFeedIds(forFolder folderName: String) -> [String] {
        let all = feedIdLists(appDelegate.dictFolders)[folderName] ?? []
        let inside = Set(feedIdLists(appDelegate.dictSubfolders)[folderName] ?? [])
        return all.filter { !inside.contains($0) }
    }

    /// What VoiceOver adds to a site row about the team: the team badge on a private copy of a team site, and who
    /// muted a team site for the team. nil on no team.
    @objc(teamAccessibilityHintForFeed:inFolder:privateCopy:mutedText:)
    func teamAccessibilityHint(forFeed feedId: String, inFolder folderName: String, privateCopy: Bool, mutedText: String?) -> String? {
        var parts: [String] = []
        if let mutedText { parts.append(mutedText) }
        if privateCopy {
            let titles = teamFolderNames(holding: feedId).compactMap { TeamFeedList.shared.entry(forNativeFolder: $0)?.title }
            if let description = TeamFeedList.shared.privateCopyDescription(feedId: feedId, folderTitles: titles) {
                parts.append(description)
            }
        }
        return parts.isEmpty ? nil : parts.joined(separator: " ")
    }

    /// What VoiceOver adds to a team folder's header: on the top level folder how many teammates, then who is assigned
    /// and a folder's read mode when it isn't shared. nil for a folder of one's own.
    @objc(teamAccessibilityDetailForFolder:) func teamAccessibilityDetail(forFolder folderName: String) -> String? {
        let team = TeamFeedList.shared
        guard let entry = team.entry(forNativeFolder: folderName) else { return nil }
        var parts: [String] = []
        if entry.isRoot, let count = team.memberCountText() { parts.append(count) }
        if let assigned = team.assignedText(forNativeFolder: folderName) { parts.append(assigned) }
        if let mark = team.modeMark(forNativeFolder: folderName, ownFeedIds: ownFeedIds(forFolder: folderName)) {
            parts.append(mark.detail)
        }
        return parts.isEmpty ? nil : parts.joined(separator: " ")
    }

    @objc func selectWidgetSource(_ source: String) -> Bool {
        guard let folders = appDelegate.dictFoldersArray as? [String] else { return false }
        let folder: String
        var site: String?
        if source.hasPrefix("feed:") {
            let id = String(source.dropFirst("feed:".count))
            let path = ClassifierFolderPath.serverPath(forFeed: id, appDelegate: appDelegate)
            folder = folders.first { ClassifierFolderPath.serverPath(fromNative: $0) == path } ?? "everything"
            site = id
        } else if source.hasPrefix("folder:") {
            let path = String(source.dropFirst("folder:".count))
            guard let native = folders.first(where: { ClassifierFolderPath.serverPath(fromNative: $0) == path }) else { return false }
            folder = native
        } else {
            guard ["all", "infrequent", "trending:well_read", "trending:long_reads", "trending:good_reads", "trending:timeless_reads"].contains(source) else { return false }
            folder = source == "all" ? "everything" : source
        }
        guard let section = folders.firstIndex(of: folder) else { return false }
        for ancestor in parentTitles(for: folder).reversed() { expandFolderIfNecessary(ancestor) }
        if let site {
            let ids = ClassifierFolderPath.feedIds(in: appDelegate.dictFolders[folder])
            guard let row = ids.firstIndex(of: site) else { return false }
            let hiddenBySearch = searchFeedIds.map { !$0.contains(site) } ?? false
            let needsReload = hiddenBySearch || !isFeedVisible(site)
            if hiddenBySearch {
                searchFeedIds = nil
                searchField?.text = nil
            }
            // FeedsViewController.swift keeps the selected row visible even when the widget opens its last unread story.
            if stillVisibleFeeds == nil { stillVisibleFeeds = NSMutableDictionary() }
            stillVisibleFeeds[site] = IndexPath(row: row, section: section)
            if needsReload {
                calculateFeedLocations()
                reloadFeedTitlesTable()
            }
            selectFeed(site, inFolder: folder)
        } else {
            didSelectSectionHeader(withTag: section)
            // Infrequent and trending sections in FeedsObjCViewController.m have a header and no feed rows.
            if let table = feedTitlesTable, section < table.numberOfSections {
                let header = table.rectForHeader(inSection: section)
                if !header.isEmpty { table.scrollRectToVisible(header, animated: true) }
            }
        }
        return true
    }

    var dashboardTimer: Timer?
    
    @objc func cancelPendingFeedListWorkForAccountChange() {
        loadWorkItem?.cancel()
        loadWorkItem = nil
        reloadWorkItem?.cancel()
        reloadWorkItem = nil
        dashWorkItem?.cancel()
        dashWorkItem = nil
        clearDashboard()
    }

    @objc func clearDashboard() {
        NSLog("🎛️ clearDashboard")
        
        appDelegate.feedDetailViewController.dashboardIndex = -1
        appDelegate.feedDetailViewController.dashboardSingleMode = false
        appDelegate.detailViewController.storyTitlesInDashboard = false
        
        dashboardTimer?.invalidate()
        dashboardTimer = nil
    }
    
    @objc func reloadDashboard() {
        NSLog("🎛️ feeds reloadDashboard")
        
        appDelegate.feedDetailViewController.dashboardIndex = -1
        appDelegate.feedDetailViewController.dashboardSingleMode = false
        
        immediatelyLoadNextDash(prepare: false, finishingSingleMode: false)
    }
    
    @objc func reloadOneDash(with dashIndex: Int) {
        NSLog("🎛️ feeds reloadOneDash(with: \(dashIndex))")
        
        let previousIndex = appDelegate.feedDetailViewController.dashboardIndex
        
        if previousIndex >= 0, previousIndex < StoryCache.cachedDashboard.count {
            reloadDashboard()
        } else {
            appDelegate.feedDetailViewController.dashboardIndex = dashIndex
            appDelegate.feedDetailViewController.dashboardSingleMode = true
            
            immediatelyLoadNextDash(prepare: false, finishingSingleMode: false)
        }
    }
    
    @objc func loadDashboard() {
        NSLog("🎛️ loadDashboard")
        
        if !appDelegate.detailViewController.storyTitlesInDashboard {
            NSLog("🎛️ ...not showing dashboard")
            return
        } else if appDelegate.feedDetailViewController.dashboardIndex >= 0 {
            NSLog("🎛️ ...deferred loading dashboard")
            
            deferredLoadNextDash()
        } else {
            NSLog("🎛️ ...resetting timer")
            
            let frequency: TimeInterval = 5 * 60
            
            dashboardTimer?.invalidate()
            dashboardTimer = Timer.scheduledTimer(timeInterval: frequency, target: self, selector: #selector(reloadDashboard), userInfo: nil, repeats: true
            )
            
            immediatelyLoadNextDash(prepare: true, finishingSingleMode: false)
        }
    }
    
    var dashWorkItem: DispatchWorkItem?
    
    private func deferredLoadNextDash() {
        NSLog("🎛️ deferredLoadNextDash")
        
        dashWorkItem?.cancel()
        
        let workItem = DispatchWorkItem { [weak self] in
            guard let self, isDashboard else {
                return
            }
            
            immediatelyLoadNextDash(prepare: true,
                                    finishingSingleMode: appDelegate.feedDetailViewController.dashboardSingleMode)
        }
        
        let speed = appDelegate.feedDetailViewController.storyCache.settings.dashboardSpeed
        
        dashWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + .milliseconds(speed), execute: workItem)
    }
    
    private func immediatelyLoadNextDash(prepare: Bool, finishingSingleMode: Bool) {
        NSLog("🎛️ immediatelyLoadNextDash(prepare: \(prepare), finishingSingleMode: \(finishingSingleMode))")
        
        let previousIndex = appDelegate.feedDetailViewController.dashboardIndex
        
        if previousIndex >= 0, previousIndex < StoryCache.cachedDashboard.count {
            if finishingSingleMode || !appDelegate.feedDetailViewController.dashboardSingleMode {
                appDelegate.feedDetailViewController.storyCache.reloadDashboard(for: previousIndex)
                
                let dash = StoryCache.cachedDashboard[previousIndex]
                dash.isFetching = false
            }
            
            if finishingSingleMode {
                NSLog("🎛️ ...finished loading single dash")
                
                appDelegate.feedDetailViewController.dashboardIndex = StoryCache.cachedDashboard.count
                appDelegate.feedDetailViewController.dashboardSingleMode = false
                
                appDelegate.feedDetailViewController.reload()
                return
            }
        } else {
            appDelegate.feedDetailViewController.dashboardSingleMode = false
        }
        
        if !appDelegate.feedDetailViewController.dashboardSingleMode {
            appDelegate.feedDetailViewController.dashboardIndex += 1
        }
        
        let index = appDelegate.feedDetailViewController.dashboardIndex
        
        if index == 0 {
            if prepare {
                appDelegate.feedDetailViewController.storyCache.prepareDashboard()
            }
        } else if index >= StoryCache.cachedDashboard.count {
            // Done.
            
            NSLog("🎛️ ...finished loading dashboard: \(StoryCache.cachedDashboard)")
            
            appDelegate.feedDetailViewController.reload()
            return
        }
        
        let dash = StoryCache.cachedDashboard[index]
        
        NSLog("🎛️ ...starting to fetch dashboard \(index): \(dash)")
        
        dash.isFetching = true
        
        appDelegate.storiesCollection.reset()
        
        if let searchQuery = dash.searchQuery {
            appDelegate.storiesCollection.inSearch = true
            appDelegate.storiesCollection.searchQuery = searchQuery
            appDelegate.storiesCollection.savedSearchQuery = searchQuery
        } else {
            appDelegate.storiesCollection.inSearch = false
            appDelegate.storiesCollection.searchQuery = nil
            appDelegate.storiesCollection.savedSearchQuery = nil
        }
        
        if let feed = dash.feedId {
            NSLog("🎛️ ...loadFolder \(dash.folderId) feedID: \(feed)")
            
            appDelegate.loadFolder(dash.folderId, feedID: feed)
        } else {
            NSLog("🎛️ loadRiverFeedDetailView \(dash.folderId)")
            
            appDelegate.loadRiverFeedDetailView(appDelegate.feedDetailViewController, withFolder: dash.folderId)
        }
    }
    
    var loadWorkItem: DispatchWorkItem?
    
    @objc func loadNotificationStory() {
        loadWorkItem?.cancel()
        
        let workItem = DispatchWorkItem { [weak self] in
            guard let self else {
                return
            }
            
            self.appDelegate.backgroundLoadNotificationStory()
        }
        
        loadWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + (isOffline ? .seconds(1) : .milliseconds(200)), execute: workItem)
    }
    
    var reloadWorkItem: DispatchWorkItem?
    var lastFeedTitlesReloadTime: Date = .distantPast

    private func shouldDeferFeedCountRefresh() -> Bool {
        let titlesTable = appDelegate.feedDetailViewController?.storyTitlesTable
        let titlesOnScreen = titlesTable?.window != nil
        let readerOnScreen = titlesOnScreen || (appDelegate.storyPagesViewController?.viewIfLoaded?.window != nil)
        let hiddenBehindReader = readerOnScreen && feedTitlesTable?.window == nil
        let storyTitlesScrolling = titlesOnScreen && ((titlesTable?.isDragging ?? false) || (titlesTable?.isDecelerating ?? false))
        return hiddenBehindReader || storyTitlesScrolling
    }

    @objc func deferredReloadFeedTitlesTable() {
        reloadWorkItem?.cancel()

        // FeedsViewController.swift skips off-screen (behind pushed reader views) and mid-scroll count repaints
        // until the feed list appears or scrolling stops, while keeping detached unit-test fixtures responsive.
        if shouldDeferFeedCountRefresh() {
            needsDeferredFeedCountRefresh = true
            return
        }

        let throttleInterval: TimeInterval = 0.5
        let timeSinceLastReload = Date().timeIntervalSince(lastFeedTitlesReloadTime)
        let delay: TimeInterval = timeSinceLastReload >= throttleInterval ? 0 : throttleInterval - timeSinceLastReload

        let workItem = DispatchWorkItem { [weak self] in
            guard let self else {
                return
            }

            if self.shouldDeferFeedCountRefresh() {
                self.needsDeferredFeedCountRefresh = true
                return
            }

            self.lastFeedTitlesReloadTime = Date()
            self.needsDeferredFeedCountRefresh = false
            self.refreshFeedCounts()
        }

        reloadWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: workItem)
    }

    @objc func refreshFeedCounts() {
        refreshVisibleFeedCounts()
        refreshFolderCounts()
        refreshHeaderCounts()
    }
    
    override func finishLoadingFeedList(withDict results: [AnyHashable: Any]!, finished: Bool) {
        super.finishLoadingFeedList(withDict: results, finished: finished)

        // FeedsViewController.swift offers the language dialog only after a network feed list, never the offline
        // cache. FeedsObjCViewController.m syncs the account language right after this returns, so the check
        // waits until the reader has rendered and an explicit account language has arrived.
        guard finished, !isOffline else { return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
            LanguageDialog.feedListDidLoad()
        }
    }

    override func viewDidAppear(_ animated: Bool) {
        super.viewDidAppear(animated)
        // FeedsViewController.swift keeps Duo fullscreen sidebar state in sync after interactive back pops.
        appDelegate.detailViewController?.syncDuoFullscreenSidebarTopController()
        
        appearCount += 1
        
        let month: TimeInterval = 60 * 60 * 24 * 30
        let promptedDate = datePromptedForReview
        let currentVersion = appVersion
        let promptedVersion = versionPromptedForReview
        
        // We only get a few prompts per year, so only ask for a review if gone back to the Feeds list several times, it's been at least a month since the last prompt, and it's a different version.
        if appearCount >= 5, -promptedDate.timeIntervalSinceNow > month, currentVersion != promptedVersion, let scene = view.window?.windowScene {
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [navigationController] in
                if navigationController?.topViewController is FeedsViewController {
                    SKStoreReviewController.requestReview(in: scene)
                    self.datePromptedForReview = Date()
                    self.versionPromptedForReview = currentVersion
                }
            }
        }
    }
}
