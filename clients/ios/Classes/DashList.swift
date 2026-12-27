//
//  DashList.swift
//  NewsBlur
//
//  Created by David Sinclair on 2024-10-29.
//  Copyright © 2024 NewsBlur. All rights reserved.
//

import Foundation

/// A list in the Dashboard.
@MainActor class DashList: ObservableObject, @preconcurrency Identifiable {
    var id = UUID()
    var index: Int
    
    enum Side: String {
        case left
        case right
    }
    
    var side: Side
    var order: Int
    
    var riverId: String {
        didSet {
            feedId = nil
            feedIdWithoutSearch = nil
            folderId = "everything"
            searchQuery = nil
            
            guard let appDelegate = NewsBlurAppDelegate.shared else {
                return
            }
            
            var localRiverId = riverId
            
            if localRiverId.hasPrefix("search:") {
                localRiverId = localRiverId.deletingPrefix("search:")
                searchQuery = localRiverId.components(separatedBy: ":").last
                
                if let searchQuery {
                    localRiverId = localRiverId.deletingSuffix(":\(searchQuery)")
                }
            }
            
            if localRiverId.hasPrefix("feed:") {
                feedId = localRiverId.deletingPrefix("feed:")
            } else if isHighlightsRiverId(localRiverId) {
                feedId = "saved-highlights"
            } else if localRiverId.hasPrefix("starred:") {
                feedId = "saved:" + localRiverId.deletingPrefix("starred:")
            } else if appDelegate.isSocialFeed(localRiverId) || appDelegate.isSavedFeed(localRiverId) {
                feedId = localRiverId
            } else {
                feedId = nil
            }
            
            feedIdWithoutSearch = feedId
            
            if localRiverId == "river:" {
                folderId = "everything"
            } else if localRiverId == "river:global" {
                folderId = "river_global"
            } else if localRiverId == "river:blurblogs" {
                folderId = "river_blurblogs"
            } else if localRiverId == "trending:well_read" {
                folderId = "trending:well_read"
            } else if localRiverId == "trending:long_reads" {
                folderId = "trending:long_reads"
            } else if localRiverId == "trending:good_reads" {
                folderId = "trending:good_reads"
            } else if localRiverId == "trending:timeless_reads" {
                folderId = "trending:timeless_reads"
            } else if localRiverId.hasPrefix("river:") {
                folderId = localRiverId.deletingPrefix("river:")
            } else if localRiverId == "starred-highlights" || localRiverId == "starred" || localRiverId.hasPrefix("starred:") {
                folderId = "saved_stories"
            } else if let parentFolder = appDelegate.parentFolders(forFeed: feedId).first as? String {
                folderId = parentFolder
            } else {
                folderId = "everything"
            }
            
            if !appDelegate.dictFoldersArray.contains(folderId) {
                folderId = appDelegate.feedsViewController.fullFolderPath(for: folderId) ?? "everything"
            }
            
            if let searchQuery {
                if let hasFeedId = feedId {
                    feedId = "\(hasFeedId)?\(searchQuery)"
                } else {
                    folderId = "\(folderId)?\(searchQuery)"
                }
            }
        }
    }
    
    func set(riverId: String) {
        self.riverId = riverId
    }
    
    private(set) var feedId: String?
    private(set) var feedIdWithoutSearch: String?
    private(set) var folderId = "everything"
    private(set) var searchQuery: String?
    
    var key: String {
        if let feedId {
            return feedId
        } else {
            return "folder:\(folderId)"
        }
    }
    
    var folder: Folder?
    var feeds = [Feed]()
    var stories: [Story]?
    
    var isFetching = true
    
    var isFolder: Bool {
        return feedId == nil
    }
    
    var feed: Feed? {
        return feeds.first
    }
    
    var baseName: String {
        if isFolder {
            return folder?.name ?? NBLocalization.text("Loading...")
        } else if feedIdWithoutSearch == "saved-highlights" {
            return NBLocalization.text("Highlights")
        } else {
            return feed?.name ?? NBLocalization.text("Loading...")
        }
    }
    
    private func isHighlightsRiverId(_ id: String) -> Bool {
        if id == "starred-highlights" {
            return true
        }
        return id == "starred:highlights" && NewsBlurAppDelegate.shared?.dictSavedStoryTags?["saved:highlights"] == nil
    }

    var name: String {
        if let searchQuery {
            // DashList.swift words the search and list names as complete translated phrases.
            return String(format: NBLocalization.text("\"%1$@\" in %2$@"), searchQuery, baseName)
        } else if feedIdWithoutSearch == "saved-highlights" {
            return String(format: NBLocalization.text("Saved Stories — %@"), NBLocalization.text("Highlights"))
        } else if let feedId, riverId.hasPrefix("starred:") {
            return String(format: NBLocalization.text("Saved Stories — %@"), feedId.deletingPrefix("saved:"))
        } else if baseName == "global" {
            return NBLocalization.text("Global Shared Stories")
        } else if folderId == "trending:well_read" {
            return NBLocalization.text("Widely Read Stories")
        } else if folderId == "trending:long_reads" {
            return NBLocalization.text("Long Reads")
        } else if folderId == "trending:good_reads" {
            return NBLocalization.text("Good Reads")
        } else if folderId == "trending:timeless_reads" {
            return NBLocalization.text("Timeless Reads")
        } else {
            return baseName
        }
    }
    
    var image: UIImage? {
        if feedIdWithoutSearch == "saved-highlights" {
            return UIImage(named: "highlights")
        } else if riverId.hasPrefix("starred:") {
            return UIImage(named: "tag")
        } else if riverId == "river:global" {
            return UIImage(named: "global-shares")
        } else if folderId == "trending:well_read" {
            return UIImage(named: "trending-well-read")
        } else if folderId == "trending:long_reads" {
            return UIImage(named: "trending-long-reads")
        } else if folderId == "trending:good_reads" {
            return UIImage(systemName: "star.fill")
        } else if TimelessReadsStore.isTimelessFolder(folderId) {
            return TimelessReadsStore.folderIcon(for: folderId)
        } else if isFolder {
            return folder?.image ?? UIImage(named: "folder-open")
        } else {
            return feed?.image
        }
    }
    
//    var riverId: String {
//        var result: String
//        
//        if let feedId {
//            result = "feed:\(feedId)"
//        } else if folderId == "everything" {
//            result = "river:"
//        } else if folderId.contains(":") {
//            result = folderId
//        } else {
//            result = "river:\(folderId)"
//        }
//        
//        if let searchQuery {
//            result = "search:\(result):\(searchQuery)"
//        }
//        
//        return result
//    }
    
    var asDictionary: [String: Any] {
        return ["river_id" : riverId,
                "river_side" : side.rawValue,
                "river_order" : order]
    }
    
    init(index: Int, side: Side, order: Int, riverId: String, oldDash: DashList?) {
        self.index = index
        self.side = side
        self.order = order
        self.riverId = ""
        
        // This strange behavior is to make the riverId.didSet handler trigger.
        set(riverId: riverId)
        
        if let oldDash, index == oldDash.index, side == oldDash.side, order == oldDash.order, riverId == oldDash.riverId {
            folder = oldDash.folder
            feeds = oldDash.feeds
            stories = oldDash.stories
        } else {
            load()
        }
    }
    
    func load() {
        if let feedId = feedIdWithoutSearch ?? feedId {
            feeds = [Feed(id: feedId)]
        } else {
            folder = Folder(id: folderId)
        }
    }
    
    func change(riverId: String) {
        self.riverId = riverId
        
        id = UUID()
        folder = nil
        feeds.removeAll()
        stories = nil
        
        load()
    }
    
    private let defaults = UserDefaults.standard
    
    var numberOfStories: Int {
        get {
            defaults.object(forKey: "dashboard:\(key):count") as? Int ?? 5
        }
        set {
            defaults.set(newValue, forKey: "dashboard:\(key):count")
        }
    }
    
    var activeOrder: String {
        get {
            let order = defaults.object(forKey: "dashboard:\(key):order") as? String ?? "newest"
            
            NSLog("DashList activeOrder dashboard:\(key):order: \(order)")  // log
            
            return order
        }
        set {
            defaults.set(newValue, forKey: "dashboard:\(key):order")
        }
    }
    
    var activeReadFilter: String {
        get {
            defaults.object(forKey: "dashboard:\(key):read_filter") as? String ?? "unread"
        }
        set {
            defaults.set(newValue, forKey: "dashboard:\(key):read_filter")
        }
    }
}

extension DashList: @preconcurrency CustomStringConvertible {
    var description: String {
        let base = "DashList index: \(index), side: \(side), order: \(order), riverId: \(riverId)"
        
        if let stories {
            if let feedId {
                return "\(base), feed: `\(feed?.name ?? "none")` (\(feedId)) in folder: `\(folder?.name ?? "none")` (\(folderId)) contains \(stories.count) stories"
            } else {
                return "\(base), folder: `\(folder?.name ?? "none")` (\(folderId)) contains \(feeds.count) feeds with \(stories.count) stories"
            }
        } else {
            if let feedId {
                return "\(base), feed ID: \(feedId) in folder ID: \(folderId); not loaded"
            } else {
                return "\(base), folder ID: \(folderId); not loaded"
            }
        }
    }
}
