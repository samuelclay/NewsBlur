//
//  Story.swift
//  NewsBlur
//
//  Created by David Sinclair on 2023-02-01.
//  Copyright © 2023 NewsBlur. All rights reserved.
//

import Foundation
import SwiftUI

// The Folder, Feed, Story, and StoryCache classes could be quite useful going forward; Rather than calling getStory() to get the dictionary, could have a variation that returns a Story instance. Could fetch from the cache if available, or make and cache one from the dictionary. Would need to remove it from the cache when changing anything about a story. Could perhaps make the cache part of StoriesCollection.

/// A story, wrapping the dictionary representation.
///
/// `isRead`, `isSaved`, and `isShared` are `@Published` so SwiftUI views that
/// observe a Story via `@ObservedObject` (see `FeedDetailCardView.swift`)
/// re-render when these flip. Without this, grid-view cards don't re-dim after
/// the auto-mark-read timer fires.
@MainActor class Story: Identifiable, ObservableObject {
    let id: String
    var index: Int

    var dictionary = AnyDictionary()

    var feed: Feed?

    var title = ""
    var shortContent = ""
    var longContent = ""
    var dateString = ""
    var timestamp = 0
    @Published var isRead = false
    var isReadAvailable = true
    @Published var isSaved = false
    @Published var isShared = false
    var score = 0
    var hash = ""
    var author = ""
    var isClusterStory = false
    var clusterTier = ""
    var parentStoryIndex: Int?

    // Story.swift tracks raw fields and cached artwork pointers so StoryCache reloads can update
    // existing instances in place without changing ObjectIdentifier(story) or breaking fade animations.
    private var rawTitle: String?
    private var rawContent: String?
    private var lastRenderedSelection = false
    private weak var lastRenderedImage: UIImage?
    private weak var lastRenderedFavicon: UIImage?
    
    var dateAndAuthor: String {
        return author.isEmpty ? dateString : "\(dateString) · \(author)"
    }

    /// Who on the team has read a team story, by its site's mode (TeamReading.swift), or nil for any other story.
    var teamReadPill: TeamReadPill? {
        isClusterStory ? nil : TeamStoryList.pill(for: dictionary)
    }

    /// The date, who on the team read it, and the author, as the cards draw them: the pill right after the date, in
    /// the team's blue, so a long author is what gives way.
    var dateAndAuthorText: Text {
        guard let pill = teamReadPill else { return Text(dateAndAuthor) }
        let blue = Color(TeamFeedListLook.accentText)
        let glyph = Text(Image(systemName: TeamStoryList.pillSymbolName(isReceipts: pill.isReceipts))).foregroundColor(blue)
        let pillText = Text(verbatim: pill.text).foregroundColor(blue).bold()
        let authorText = Text(verbatim: author.isEmpty ? "" : " · \(author)")
        return Text("\(Text(verbatim: dateString)) · \(glyph) \(pillText)\(authorText)")
    }

    // Story.swift: helpers for Grid and Magazine card chrome (FeedDetailGridCardStyles.swift, FeedDetailMagazineView.swift).
    nonisolated private static let clockFormatterLock = NSLock()
    nonisolated private static let clockFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "HH:mm"
        return formatter
    }()

    /// First non-empty tag on this story, trimmed, or empty string when untagged.
    var firstTag: String {
        Self.extractFirstTag(from: dictionary)
    }

    /// Clean host name without scheme or leading "www.", preferring the feed link and falling back to permalink.
    var domain: String {
        Self.extractDomain(feedDictionary: feed?.dictionary, permalink: permalink)
    }

    /// Tabular 24-hour `HH:mm` clock stamp (falling back to `dateString` when `timestamp <= 0`).
    var clockString: String {
        Self.formatClock(timestamp: timestamp, fallback: dateString)
    }

    /// Single-character uppercased site monogram used when a feed has no cached favicon.
    var siteInitial: String {
        let trimmed = (feed?.name ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard let first = trimmed.first else { return "•" }
        return String(first).uppercased()
    }

    nonisolated static func extractFirstTag(from dictionary: AnyDictionary) -> String {
        guard let rawTags = dictionary["story_tags"] as? [Any] else { return "" }
        for item in rawTags {
            if let text = item as? String {
                let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
                if !trimmed.isEmpty {
                    return trimmed
                }
            }
        }
        return ""
    }

    nonisolated static func extractDomain(feedDictionary: AnyDictionary?, permalink: String) -> String {
        let candidates: [String] = [
            feedDictionary?["feed_link"] as? String ?? "",
            feedDictionary?["feed_address"] as? String ?? "",
            permalink,
        ]
        for raw in candidates {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !trimmed.isEmpty else { continue }
            var host = trimmed
            if let range = host.range(of: "://") {
                host = String(host[range.upperBound...])
            }
            host = host.components(separatedBy: CharacterSet(charactersIn: "/?#:")) .first ?? ""
            if host.lowercased().hasPrefix("www.") {
                host = String(host.dropFirst(4))
            }
            if !host.isEmpty {
                return host.lowercased()
            }
        }
        return ""
    }

    nonisolated static func formatClock(timestamp: Int, fallback: String) -> String {
        guard timestamp > 0 else { return fallback }
        clockFormatterLock.lock()
        defer { clockFormatterLock.unlock() }
        return clockFormatter.string(from: Date(timeIntervalSince1970: TimeInterval(timestamp)))
    }
    
    var titles: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "titles") else {
            return []
        }
        
        let lowercasedTitle = title.lowercased()
        let keys = classifiers.keys.compactMap { $0 as? String }
        let words = keys.filter { lowercasedTitle.contains($0.lowercased()) }
        let sorted = words.sorted()
        
        return sorted.map { training(name: $0, classifierKey: "titles", score: classifiers[$0] as? Int ?? 0) }
    }

    var titleRegexes: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "title_regex") else {
            return []
        }
        
        let keys = classifiers.keys.compactMap { $0 as? String }
        let matches = keys.filter { regexMatches($0, in: title) }
        let sorted = matches.sorted()
        
        return sorted.map { training(name: $0, classifierKey: "title_regex", score: classifiers[$0] as? Int ?? 0) }
    }
    
    var authors: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "authors") else {
            return []
        }

        return [training(name: author, classifierKey: "authors", score: classifiers[author] as? Int ?? 0)]
    }

    var authorRegexes: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "author_regex") else {
            return []
        }

        let keys = classifiers.keys.compactMap { $0 as? String }
        let matches = keys.filter { regexMatches($0, in: author) }
        let sorted = matches.sorted()

        return sorted.map { training(name: $0, classifierKey: "author_regex", score: classifiers[$0] as? Int ?? 0) }
    }
    
    var tags: [Feed.Training] {
        guard let tags = dictionary["story_tags"] as? [String], let classifiers = feed?.classifiers(for: "tags") else {
            return []
        }
        
        return tags.map { training(name: $0, classifierKey: "tags", score: classifiers[$0] as? Int ?? 0) }
    }

    var texts: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "texts") else {
            return []
        }
        
        let content = contentHTML.lowercased()
        let keys = classifiers.keys.compactMap { $0 as? String }
        let matches = keys.filter { content.contains($0.lowercased()) }
        let sorted = matches.sorted()
        
        return sorted.map { training(name: $0, classifierKey: "texts", score: classifiers[$0] as? Int ?? 0) }
    }

    var textRegexes: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "text_regex") else {
            return []
        }
        
        let keys = classifiers.keys.compactMap { $0 as? String }
        let matches = keys.filter { regexMatches($0, in: contentHTML) }
        let sorted = matches.sorted()
        
        return sorted.map { training(name: $0, classifierKey: "text_regex", score: classifiers[$0] as? Int ?? 0) }
    }

    var urls: [Feed.Training] {
        let classifiers = feed?.classifiers(for: "urls")

        guard let url = URL(string: permalink), let host = url.host, !host.isEmpty else {
            // Can't parse URL — fall back to existing classifiers only
            guard let classifiers else { return [] }
            let permalinkLower = permalink.lowercased()
            let keys = classifiers.keys.compactMap { $0 as? String }
            let matches = keys.filter { permalinkLower.contains($0.lowercased()) }
            return matches.sorted().map { training(name: $0, classifierKey: "urls", score: classifiers[$0] as? Int ?? 0) }
        }

        var segments = [String]()
        segments.append(host)
        for component in url.pathComponents where component != "/" {
            segments.append(component)
        }

        // Include any existing classifiers that match but aren't already segments
        if let classifiers {
            for key in classifiers.keys.compactMap({ $0 as? String }) {
                if !segments.contains(key) && permalink.lowercased().contains(key.lowercased()) {
                    segments.append(key)
                }
            }
        }

        return segments.map { segment in
            training(name: segment, classifierKey: "urls", score: classifiers?[segment] as? Int ?? 0)
        }
    }

    var urlRegexes: [Feed.Training] {
        guard let classifiers = feed?.classifiers(for: "url_regex") else {
            return []
        }
        
        let keys = classifiers.keys.compactMap { $0 as? String }
        let matches = keys.filter { regexMatches($0, in: permalink) }
        let sorted = matches.sorted()
        
        return sorted.map { training(name: $0, classifierKey: "url_regex", score: classifiers[$0] as? Int ?? 0) }
    }
    
    var isSelected: Bool {
        guard !isClusterStory,
              let location = NewsBlurAppDelegate.shared?.storiesCollection?.locationOfActiveStory() else {
            return false
        }

        return index == location
    }
    
    var debugTitle: String {
        if title.count > 75 {
            return "#\(index) '\(title.prefix(75))...'"
        } else {
            return "#\(index) '\(title)'"
        }
    }
    
    init(index: Int) {
        self.index = index

        // Extract story_hash for stable SwiftUI identity before calling load()
        if let appDelegate = NewsBlurAppDelegate.shared, let storiesCollection = appDelegate.storiesCollection,
           index < storiesCollection.activeFeedStoryLocations.count,
           let row = storiesCollection.activeFeedStoryLocations[index] as? Int,
           let story = storiesCollection.activeFeedStories[row] as? [String : Any],
           let storyHash = story["story_hash"] as? String, !storyHash.isEmpty {
            self.id = storyHash
        } else {
            self.id = "story-\(index)"
        }

        load()
    }

    init(index: Int,
         dictionary: AnyDictionary,
         storiesCollection: StoriesCollection? = nil,
         appDelegate: NewsBlurAppDelegate? = nil) {
        self.index = index
        self.dictionary = dictionary

        if let storyHash = dictionary["story_hash"] as? String, !storyHash.isEmpty {
            self.id = storyHash
        } else {
            self.id = "story-\(index)"
        }

        loadFromDictionary(storiesCollection: storiesCollection, appDelegate: appDelegate)
    }

    init(parentIndex: Int,
         clusterDictionary: AnyDictionary,
         parentStory: AnyDictionary,
         appDelegate: NewsBlurAppDelegate? = nil) {
        self.index = parentIndex
        self.dictionary = clusterDictionary

        if let storyHash = clusterDictionary["story_hash"] as? String, !storyHash.isEmpty {
            self.id = storyHash
        } else {
            self.id = "cluster-\(parentIndex)"
        }

        let resolvedApp = appDelegate ?? NewsBlurAppDelegate.shared
        loadFromDictionary(storiesCollection: resolvedApp?.storiesCollection, appDelegate: resolvedApp)

        isClusterStory = true
        parentStoryIndex = parentIndex
        clusterTier = StoryClusterDisplayDecision.normalizedClusterTierValue(clusterDictionary["cluster_tier"])
        shortContent = ""
        longContent = ""
        author = ""
        dateString = Utilities.formatClusterDate(fromTimestamp: timestamp) ?? dateString
        isSaved = false
        isShared = false
        isReadAvailable = false
        score = (clusterDictionary["score"] as? NSNumber)?.intValue ?? score

        if let resolvedApp, let storiesCollection = resolvedApp.storiesCollection {
            let parentIsRead = !storiesCollection.isStoryUnread(parentStory)
            let clusterRead = (clusterDictionary["read_status"] as? NSNumber)?.boolValue ?? false
            let clusterMarkReadEnabled = resolvedApp.isPremiumArchive &&
                StoryClusterDisplayDecision.isClusterMarkReadEnabled(userProfile: resolvedApp.dictUserProfile as NSDictionary?)
            isRead = StoryClusterDisplayDecision.effectiveClusterReadStatus(
                isClusterRead: clusterRead,
                parentRead: parentIsRead,
                clusterMarkReadEnabled: clusterMarkReadEnabled,
                isPremiumArchive: resolvedApp.isPremiumArchive
            )
        }
        lastRenderedSelection = false
        lastRenderedImage = resolvedApp?.cachedImage(forStoryHash: hash)
        lastRenderedFavicon = feed.flatMap { resolvedApp?.getFavicon($0.id) }
    }

    /// Updates this Story in place from a refreshed dictionary so SwiftUI cards preserve identity
    /// (`ObjectIdentifier(story)`) and animate `isRead` transitions smoothly instead of snapping.
    func update(index newIndex: Int,
                dictionary newDictionary: AnyDictionary,
                storiesCollection: StoriesCollection? = nil,
                appDelegate: NewsBlurAppDelegate? = nil,
                isSelected newSelected: Bool? = nil) {
        let resolvedApp = appDelegate ?? NewsBlurAppDelegate.shared
        guard let resolvedApp,
              let resolvedCollection = storiesCollection ?? resolvedApp.storiesCollection else {
            return
        }

        let newFeed: Feed?
        if let dictID = newDictionary["story_feed_id"], let feedId = resolvedApp.feedIdWithoutSearchQuery("\(dictID)") {
            if let cachedFeed = StoryCache.feeds[feedId] {
                newFeed = cachedFeed
            } else {
                let created = Feed(id: feedId)
                StoryCache.feeds[feedId] = created
                newFeed = created
            }
        } else {
            newFeed = feed
        }

        let newRawTitle = newDictionary["story_title"] as? String ?? ""
        let newRawContent = newDictionary["story_content"] as? String ?? ""
        let newTitle: String
        if newRawTitle == rawTitle {
            newTitle = title
        } else {
            newTitle = (newRawTitle as NSString).decodingHTMLEntities()
        }
        let newLongContent: String
        let newShortContent: String
        if newRawContent == rawContent {
            newLongContent = longContent
            newShortContent = shortContent
        } else {
            let components = newRawContent.components(separatedBy: .newlines)
            let filteredContent = components.filter { !$0.isEmpty }.joined(separator: "[:*CR*:]")
            newLongContent = String(filteredContent
                .convertHTML()
                .decodingXMLEntities()
                .decodingHTMLEntities()
                .replacingOccurrences(of: "[:*CR*:]", with: "\n")
                .prefix(1500))
            newShortContent = String(newRawContent
                .convertHTML()
                .decodingXMLEntities()
                .decodingHTMLEntities()
                .replacingOccurrences(of: "\n", with: " ")
                .prefix(500))
        }

        let newAuthor = (newDictionary["story_authors"] as? String ?? "").replacingOccurrences(of: "\"", with: "")
        let newTimestamp = Self.intValue(for: "story_timestamp", in: newDictionary)
        let newDateString = newTimestamp == timestamp && !dateString.isEmpty
            ? dateString
            : (Utilities.formatShortDate(fromTimestamp: newTimestamp) ?? "")
        let newHash = newDictionary["story_hash"] as? String ?? ""
        let newScore: Int
        if let intelligence = newDictionary["intelligence"] as? [String : Any] {
            newScore = Int(NewsBlurAppDelegate.computeStoryScore(intelligence))
        } else {
            newScore = score
        }
        let newIsSaved = newDictionary["starred"] as? Bool ?? false
        let newIsShared = newDictionary["shared"] as? Bool ?? false
        let newIsRead = !resolvedCollection.isStoryUnread(newDictionary)
        let newIsReadAvailable = resolvedCollection.canMarkStoriesRead
        let newFirstTag = Self.extractFirstTag(from: newDictionary)
        let resolvedSelected = newSelected ?? (!isClusterStory && newIndex == resolvedCollection.locationOfActiveStory())
        let currentImage = resolvedApp.cachedImage(forStoryHash: newHash)
        let currentFavicon = newFeed.flatMap { resolvedApp.getFavicon($0.id) }

        let nonPublishedChanged =
            newTitle != title ||
            newShortContent != shortContent ||
            newLongContent != longContent ||
            newDateString != dateString ||
            newTimestamp != timestamp ||
            newAuthor != author ||
            newScore != score ||
            newHash != hash ||
            newIsReadAvailable != isReadAvailable ||
            newFeed?.id != feed?.id ||
            newFeed?.name != feed?.name ||
            newFirstTag != firstTag ||
            resolvedSelected != lastRenderedSelection ||
            currentImage !== lastRenderedImage ||
            currentFavicon !== lastRenderedFavicon

        if nonPublishedChanged {
            objectWillChange.send()
        }

        index = newIndex
        dictionary = newDictionary
        feed = newFeed
        rawTitle = newRawTitle
        rawContent = newRawContent
        title = newTitle
        longContent = newLongContent
        shortContent = newShortContent
        author = newAuthor
        timestamp = newTimestamp
        dateString = newDateString
        hash = newHash
        score = newScore
        isReadAvailable = newIsReadAvailable
        lastRenderedSelection = resolvedSelected
        lastRenderedImage = currentImage
        lastRenderedFavicon = currentFavicon

        if isSaved != newIsSaved { isSaved = newIsSaved }
        if isShared != newIsShared { isShared = newIsShared }
        if isRead != newIsRead { isRead = newIsRead }
    }

    /// Updates a cluster child Story in place so `StoryCardClusterRow` and `CardView` keep identity and fade smoothly.
    func updateCluster(parentIndex newParentIndex: Int,
                       clusterDictionary: AnyDictionary,
                       parentStory: AnyDictionary,
                       appDelegate: NewsBlurAppDelegate? = nil) {
        let resolvedApp = appDelegate ?? NewsBlurAppDelegate.shared
        guard let resolvedApp, let storiesCollection = resolvedApp.storiesCollection else {
            return
        }

        let newFeed: Feed?
        if let dictID = clusterDictionary["story_feed_id"], let feedId = resolvedApp.feedIdWithoutSearchQuery("\(dictID)") {
            if let cachedFeed = StoryCache.feeds[feedId] {
                newFeed = cachedFeed
            } else {
                let created = Feed(id: feedId)
                StoryCache.feeds[feedId] = created
                newFeed = created
            }
        } else {
            newFeed = feed
        }

        let newRawTitle = clusterDictionary["story_title"] as? String ?? ""
        let newTitle: String = newRawTitle == rawTitle ? title : ((newRawTitle as NSString).decodingHTMLEntities() ?? newRawTitle)
        let newTimestamp = Self.intValue(for: "story_timestamp", in: clusterDictionary)
        let newDateString = Utilities.formatClusterDate(fromTimestamp: newTimestamp)
            ?? Utilities.formatShortDate(fromTimestamp: newTimestamp) ?? ""
        let newHash = clusterDictionary["story_hash"] as? String ?? ""
        let newClusterTier = StoryClusterDisplayDecision.normalizedClusterTierValue(clusterDictionary["cluster_tier"])
        let newScore: Int
        if let explicitScore = (clusterDictionary["score"] as? NSNumber)?.intValue {
            newScore = explicitScore
        } else if let intelligence = clusterDictionary["intelligence"] as? [String : Any] {
            newScore = Int(NewsBlurAppDelegate.computeStoryScore(intelligence))
        } else {
            newScore = score
        }

        let parentIsRead = !storiesCollection.isStoryUnread(parentStory)
        let clusterRead = (clusterDictionary["read_status"] as? NSNumber)?.boolValue ?? false
        let clusterMarkReadEnabled = resolvedApp.isPremiumArchive &&
            StoryClusterDisplayDecision.isClusterMarkReadEnabled(userProfile: resolvedApp.dictUserProfile as NSDictionary?)
        let newIsRead = StoryClusterDisplayDecision.effectiveClusterReadStatus(
            isClusterRead: clusterRead,
            parentRead: parentIsRead,
            clusterMarkReadEnabled: clusterMarkReadEnabled,
            isPremiumArchive: resolvedApp.isPremiumArchive
        )
        let currentImage = resolvedApp.cachedImage(forStoryHash: newHash)
        let currentFavicon = newFeed.flatMap { resolvedApp.getFavicon($0.id) }

        let nonPublishedChanged =
            newTitle != title ||
            newDateString != dateString ||
            newTimestamp != timestamp ||
            newHash != hash ||
            newClusterTier != clusterTier ||
            newScore != score ||
            newFeed?.id != feed?.id ||
            newFeed?.name != feed?.name ||
            currentImage !== lastRenderedImage ||
            currentFavicon !== lastRenderedFavicon

        if nonPublishedChanged {
            objectWillChange.send()
        }

        index = newParentIndex
        parentStoryIndex = newParentIndex
        dictionary = clusterDictionary
        feed = newFeed
        rawTitle = newRawTitle
        rawContent = nil
        title = newTitle
        timestamp = newTimestamp
        dateString = newDateString
        hash = newHash
        clusterTier = newClusterTier
        score = newScore
        lastRenderedImage = currentImage
        lastRenderedFavicon = currentFavicon

        if isRead != newIsRead { isRead = newIsRead }
    }
    
    private func string(for key: String) -> String {
        return dictionary[key] as? String ?? ""
    }
    
    private func int(for key: String) -> Int {
        return Self.intValue(for: key, in: dictionary)
    }

    private static func intValue(for key: String, in dictionary: AnyDictionary) -> Int {
        if let value = dictionary[key] as? Int {
            return value
        } else if let value = dictionary[key] as? NSNumber {
            return value.intValue
        } else {
            return Int(dictionary[key] as? String ?? "") ?? 0
        }
    }
    
    private func load() {
        guard let appDelegate = NewsBlurAppDelegate.shared, let storiesCollection = appDelegate.storiesCollection,
              index < storiesCollection.activeFeedStoryLocations.count,
              let row = storiesCollection.activeFeedStoryLocations[index] as? Int,
              let story = storiesCollection.activeFeedStories[row] as? [String : Any] else {
            return
        }
        
        dictionary = story
        
        loadFromDictionary(storiesCollection: storiesCollection, appDelegate: appDelegate)
    }
    
    private func loadFromDictionary(storiesCollection: StoriesCollection? = nil,
                                    appDelegate: NewsBlurAppDelegate? = nil) {
        let resolvedApp = appDelegate ?? NewsBlurAppDelegate.shared
        guard let resolvedApp,
              let resolvedCollection = storiesCollection ?? resolvedApp.storiesCollection else {
            return
        }
        
        if let dictID = dictionary["story_feed_id"], let id = resolvedApp.feedIdWithoutSearchQuery("\(dictID)") {
            if let cachedFeed = StoryCache.feeds[id] {
                feed = cachedFeed
            } else {
                feed = Feed(id: id)
                StoryCache.feeds[id] = feed
            }
        }
        
        let tempContent: String = string(for: "story_content")
        let components = tempContent.components(separatedBy: .newlines)
        let filteredContent = components.filter { !$0.isEmpty }.joined(separator: "[:*CR*:]")
        
        rawTitle = string(for: "story_title")
        rawContent = tempContent
        title = ((rawTitle ?? "") as NSString).decodingHTMLEntities()
        longContent = String(filteredContent
            .convertHTML()
            .decodingXMLEntities()
            .decodingHTMLEntities()
            .replacingOccurrences(of: "[:*CR*:]", with: "\n")
            .prefix(1500))
        shortContent = String(tempContent
            .convertHTML()
            .decodingXMLEntities()
            .decodingHTMLEntities()
            .replacingOccurrences(of: "\n", with: " ")
            .prefix(500))
        author = string(for: "story_authors").replacingOccurrences(of: "\"", with: "")
        timestamp = int(for:"story_timestamp")
        dateString = Utilities.formatShortDate(fromTimestamp: timestamp) ?? ""
        isSaved = dictionary["starred"] as? Bool ?? false
        isShared = dictionary["shared"] as? Bool ?? false
        hash = string(for: "story_hash")

        if let intelligence = dictionary["intelligence"] as? [String : Any] {
            score = Int(NewsBlurAppDelegate.computeStoryScore(intelligence))
        }
        
        isRead = !resolvedCollection.isStoryUnread(dictionary)
        isReadAvailable = resolvedCollection.canMarkStoriesRead
        lastRenderedSelection = !isClusterStory && index == resolvedCollection.locationOfActiveStory()
        lastRenderedImage = resolvedApp.cachedImage(forStoryHash: hash)
        lastRenderedFavicon = feed.flatMap { resolvedApp.getFavicon($0.id) }
    }

    var contentHTML: String {
        return string(for: "story_content")
    }

    /// The server took text out of story_content for the reader's Hide Text patterns (apps/analyzer/hidden_text.py).
    var hasHiddenText: Bool {
        return dictionary["has_hidden_text"] as? Bool ?? false
    }

    var permalink: String {
        return string(for: "story_permalink")
    }

    private struct RegexSearch: Hashable {
        let pattern: String
        let text: String
    }

    /// Saved regex searches, kept so redrawing the story trainer doesn't run a slow pattern again.
    private var regexOutcomes: [RegexSearch: TrainerRegexMatcher.Outcome] = [:]

    /// The story trainer lists a saved regex unless it clearly doesn't match. One that runs out of time
    /// in TrainerRegexInput.swift's matcher stays listed, since it may match and the reader may be here to remove it.
    private func regexMatches(_ pattern: String, in text: String) -> Bool {
        let search = RegexSearch(pattern: pattern, text: text)
        if let outcome = regexOutcomes[search] {
            return outcome != .noMatch
        }
        guard let outcome = TrainerRegexMatcher.outcome(of: pattern, in: text, budget: TrainerRegexMatcher.drawingBudget) else {
            return false
        }
        regexOutcomes[search] = outcome
        return outcome != .noMatch
    }

    private func training(name: String, classifierKey: String, score: Int) -> Feed.Training {
        let scopeInfo = ClassifierScopeResolver.resolveInfo(
            from: feed?.classifiers,
            classifierKey: classifierKey,
            name: name
        )
        return Feed.Training(
            name: name,
            count: 0,
            score: Feed.Score(rawValue: score) ?? .none,
            scope: scopeInfo.scope,
            folderName: scopeInfo.folderName
        )
    }
}

extension Story: Equatable {
    nonisolated static func == (lhs: Story, rhs: Story) -> Bool {
        return lhs.id == rhs.id
    }
}

extension Story: @preconcurrency CustomDebugStringConvertible {
    var debugDescription: String {
        return "Story #\(index) \"\(title)\" in \(feed?.name ?? "<none>")"
    }
}
