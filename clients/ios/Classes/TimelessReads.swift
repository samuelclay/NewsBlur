//
//  TimelessReads.swift
//  NewsBlur
//
//  Timeless Reads state store, SwiftUI story-list filter bar, story detail
//  More/Less like this header HTML, and adaptive dwell/scroll telemetry.
//

import UIKit
import SwiftUI
import WebKit

struct TimelessThemeItem: Identifiable, Hashable {
    let slug: String
    let name: String
    let kind: String // "theme" or "format"
    let count: Int
    let accentHex: Int

    var id: String { slug }
    var feedID: String { "\(TimelessReadsStore.themePrefix)\(slug)" }
}

@objcMembers final class TimelessReadsStore: NSObject, ObservableObject {
    static let shared = TimelessReadsStore()
    static let rootFolderKey = "trending:timeless_reads"
    static let themePrefix = "timeless:"
    static let themesDidUpdateNotification = Notification.Name("TimelessReadsThemesDidUpdate")

    static let defaultThemes: [TimelessThemeItem] = [
        TimelessThemeItem(slug: "ai", name: "AI & Machine Learning", kind: "theme", count: 0, accentHex: 0x6B63B5),
        TimelessThemeItem(slug: "computing", name: "Computing & Software", kind: "theme", count: 0, accentHex: 0x3B7EA1),
        TimelessThemeItem(slug: "internet", name: "Internet & Digital Culture", kind: "theme", count: 0, accentHex: 0x4C75A3),
        TimelessThemeItem(slug: "philosophy", name: "Philosophy & Ideas", kind: "theme", count: 0, accentHex: 0x7E649E),
        TimelessThemeItem(slug: "psychology", name: "Psychology & Mind", kind: "theme", count: 0, accentHex: 0x9A5D8F),
        TimelessThemeItem(slug: "life", name: "Life & Relationships", kind: "theme", count: 0, accentHex: 0xC28538),
        TimelessThemeItem(slug: "religion", name: "Religion & Spirituality", kind: "theme", count: 0, accentHex: 0xA67C46),
        TimelessThemeItem(slug: "society", name: "Society & Institutions", kind: "theme", count: 0, accentHex: 0xB56A46),
        TimelessThemeItem(slug: "politics", name: "Politics & Law", kind: "theme", count: 0, accentHex: 0xB2544E),
        TimelessThemeItem(slug: "economics", name: "Economics & Finance", kind: "theme", count: 0, accentHex: 0x598249),
        TimelessThemeItem(slug: "education", name: "Education & Learning", kind: "theme", count: 0, accentHex: 0x4A8A73),
        TimelessThemeItem(slug: "business", name: "Business & Startups", kind: "theme", count: 0, accentHex: 0x647C45),
        TimelessThemeItem(slug: "math", name: "Math & Physics", kind: "theme", count: 0, accentHex: 0x3E6FA8),
        TimelessThemeItem(slug: "space", name: "Space & Astronomy", kind: "theme", count: 0, accentHex: 0x4D5E9C),
        TimelessThemeItem(slug: "biology", name: "Biology & Nature", kind: "theme", count: 0, accentHex: 0x3F8F6B),
        TimelessThemeItem(slug: "climate", name: "Climate & Energy", kind: "theme", count: 0, accentHex: 0x2F8B78),
        TimelessThemeItem(slug: "health", name: "Health & Medicine", kind: "theme", count: 0, accentHex: 0xC05D6B),
        TimelessThemeItem(slug: "engineering", name: "Engineering & Hardware", kind: "theme", count: 0, accentHex: 0x6B7888),
        TimelessThemeItem(slug: "food", name: "Food & Travel", kind: "theme", count: 0, accentHex: 0xC47542),
        TimelessThemeItem(slug: "cities", name: "Cities & Architecture", kind: "theme", count: 0, accentHex: 0x8C7258),
        TimelessThemeItem(slug: "design", name: "Design & Craft", kind: "theme", count: 0, accentHex: 0x3F878F),
        TimelessThemeItem(slug: "arts", name: "Arts, Film & Music", kind: "theme", count: 0, accentHex: 0xA85678),
        TimelessThemeItem(slug: "games", name: "Games & Sports", kind: "theme", count: 0, accentHex: 0x548562),
        TimelessThemeItem(slug: "writing", name: "Writing & Literature", kind: "theme", count: 0, accentHex: 0x8B6750),
        TimelessThemeItem(slug: "history", name: "History & Biography", kind: "theme", count: 0, accentHex: 0x9A6B42),
    ]

    static let defaultFormats: [TimelessThemeItem] = [
        TimelessThemeItem(slug: "deep-dives", name: "Deep Dives", kind: "format", count: 0, accentHex: 0x7B8473),
        TimelessThemeItem(slug: "personal-essays", name: "Personal Essays", kind: "format", count: 0, accentHex: 0x7B8473),
        TimelessThemeItem(slug: "short-reads", name: "Short Reads", kind: "format", count: 0, accentHex: 0x7B8473),
    ]

    static let defaultStarterPills: [String] = [
        "AI", "AI Safety", "Systems", "Programming", "Math", "Biology",
        "Startups", "Economics", "Design", "Writing", "History", "Philosophy",
        "Psychology", "Cities", "Learning", "Deep Dive", "Personal Essay", "Craft"
    ]

    @Published var themes: [TimelessThemeItem] = TimelessReadsStore.defaultThemes
    @Published var formats: [TimelessThemeItem] = TimelessReadsStore.defaultFormats
    @Published var starterPills: [String] = TimelessReadsStore.defaultStarterPills
    @Published var sortMode: String = "for_you"
    @Published var readingTime: String = "all"
    @Published var searchQuery: String = ""
    @Published var selectedTags: [String] = []
    @Published var boostedThemes: [String] = []
    @Published var mutedThemes: [String] = []
    @Published var customInterests: [String] = []
    @Published var recentSearches: [String] = []
    @Published var isArchive: Bool = false
    @Published var archiveRequired: Bool = false
    @Published var archiveFeature: String? = nil

    private struct CompletedObservation {
        let storyHash: String
        let dwellMs: Int
        let depth: Double
        let completedAt: Date
        var wasSent: Bool
        var saved: Bool
        var shared: Bool
    }

    private static let maxFollowupWindowSeconds: TimeInterval = 15.0

    private var activeReadingHash: String?
    private var activeReadingStart: Date?
    private var activeAccumulatedSeconds: TimeInterval = 0
    private var activeMaxScrollDepth: Double = 0.0
    private var activeStartedSaved: Bool = false
    private var activeStartedShared: Bool = false
    private var activeSaved: Bool = false
    private var activeShared: Bool = false
    private var activeHasExplicitSaved: Bool = false
    private var activeHasExplicitShared: Bool = false
    private var lastCompletedObservation: CompletedObservation?
    private var isReaderVisible: Bool = false

    internal var postTelemetryHandler: ((String, [String: Any]) -> Void)?
    internal var getThemesHandler: ((String, @escaping (NSDictionary?) -> Void, @escaping () -> Void) -> Void)?
    internal var nowProvider: () -> Date = { Date() }

    private override init() {
        super.init()
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleAppWillResignActive),
            name: UIApplication.willResignActiveNotification,
            object: nil
        )
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleAppWillResignActive),
            name: UIApplication.didEnterBackgroundNotification,
            object: nil
        )
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleAppDidBecomeActive),
            name: UIApplication.didBecomeActiveNotification,
            object: nil
        )
    }

    @objc private func handleAppWillResignActive() {
        pauseReadingTimer()
    }

    @objc private func handleAppDidBecomeActive() {
        resumeReadingTimer()
    }

    private func pauseReadingTimer() {
        guard let start = activeReadingStart else { return }
        activeAccumulatedSeconds += max(0, Date().timeIntervalSince(start))
        activeReadingStart = nil
    }

    private func resumeReadingTimer() {
        guard isReaderVisible, activeReadingHash != nil, activeReadingStart == nil else { return }
        if UIApplication.shared.applicationState == .active {
            activeReadingStart = Date()
        }
    }

    // MARK: - ObjC Folder / Sidebar Helpers

    static func isTimelessFolder(_ folder: String?) -> Bool {
        guard let folder else { return false }
        return folder == rootFolderKey || folder.hasPrefix(themePrefix)
    }

    static func isTimelessThemeFeedID(_ feedID: String?) -> Bool {
        guard let feedID else { return false }
        return feedID.hasPrefix(themePrefix)
    }

    static func sidebarThemeIDs() -> [String] {
        (defaultFormats + defaultThemes).map { $0.feedID }
    }

    static func themeSlug(from folderOrFeedID: String?) -> String {
        guard let raw = folderOrFeedID else { return "" }
        if raw.hasPrefix(themePrefix) {
            return String(raw.dropFirst(themePrefix.count))
        }
        return ""
    }

    static func localizedThemeTitle(forSlug slug: String, fallback: String? = nil) -> String {
        switch slug {
        case "ai": return NBLocalization.text("AI & Machine Learning")
        case "computing": return NBLocalization.text("Computing & Software")
        case "internet": return NBLocalization.text("Internet & Digital Culture")
        case "philosophy": return NBLocalization.text("Philosophy & Ideas")
        case "psychology": return NBLocalization.text("Psychology & Mind")
        case "life": return NBLocalization.text("Life & Relationships")
        case "religion": return NBLocalization.text("Religion & Spirituality")
        case "society": return NBLocalization.text("Society & Institutions")
        case "politics": return NBLocalization.text("Politics & Law")
        case "economics": return NBLocalization.text("Economics & Finance")
        case "education": return NBLocalization.text("Education & Learning")
        case "business": return NBLocalization.text("Business & Startups")
        case "math": return NBLocalization.text("Math & Physics")
        case "space": return NBLocalization.text("Space & Astronomy")
        case "biology": return NBLocalization.text("Biology & Nature")
        case "climate": return NBLocalization.text("Climate & Energy")
        case "health": return NBLocalization.text("Health & Medicine")
        case "engineering": return NBLocalization.text("Engineering & Hardware")
        case "food": return NBLocalization.text("Food & Travel")
        case "cities": return NBLocalization.text("Cities & Architecture")
        case "design": return NBLocalization.text("Design & Craft")
        case "arts": return NBLocalization.text("Arts, Film & Music")
        case "games": return NBLocalization.text("Games & Sports")
        case "writing": return NBLocalization.text("Writing & Literature")
        case "history": return NBLocalization.text("History & Biography")
        case "deep-dives": return NBLocalization.text("Deep Dives")
        case "personal-essays": return NBLocalization.text("Personal Essays")
        case "short-reads": return NBLocalization.text("Short Reads")
        default:
            if let fallback, !fallback.isEmpty {
                return fallback
            }
            return slug.replacingOccurrences(of: "-", with: " ").capitalized
        }
    }

    static func themeTitle(for feedID: String?) -> String {
        let slug = themeSlug(from: feedID)
        let all = shared.themes + shared.formats
        let fallback = all.first(where: { $0.slug == slug })?.name
        return localizedThemeTitle(forSlug: slug, fallback: fallback)
    }

    private static let countFormatterLock = NSLock()
    private static let countFormatter: NumberFormatter = {
        let formatter = NumberFormatter()
        formatter.numberStyle = .decimal
        formatter.usesGroupingSeparator = true
        return formatter
    }()

    static func themeCount(for feedID: String?) -> Int {
        let slug = themeSlug(from: feedID)
        guard !slug.isEmpty else { return 0 }
        return shared.themeCount(forSlug: slug)
    }

    static func formattedThemeCount(for feedID: String?) -> String? {
        let count = themeCount(for: feedID)
        guard count > 0 else { return nil }
        countFormatterLock.lock()
        let formatted = countFormatter.string(from: NSNumber(value: count))
        countFormatterLock.unlock()
        return formatted ?? "\(count)"
    }

    static func folderTitle(for folder: String?) -> String {
        guard let folder else { return NBLocalization.text("Timeless Reads") }
        if folder == rootFolderKey {
            return NBLocalization.text("Timeless Reads")
        }
        if folder.hasPrefix(themePrefix) {
            let name = themeTitle(for: folder)
            return "\(NBLocalization.text("Timeless Reads")) · \(name)"
        }
        return folder
    }

    static func compassIcon() -> UIImage? {
        UIImage(systemName: "safari.fill")
    }

    static func folderIcon(for folder: String?) -> UIImage? {
        if isTimelessThemeFeedID(folder) {
            return themeDotIcon(for: folder)
        }
        return compassIcon()
    }

    private static let iconCacheLock = NSLock()
    private static var renderedThemeIconCache: [String: UIImage] = [:]

    static func themeIconStyle(forSlug slug: String) -> (lightHex: Int, darkHex: Int, symbolName: String) {
        switch slug {
        case "deep-dives":      return (0x7B8473, 0x9CA694, "book.fill")
        case "personal-essays": return (0x7B8473, 0x9CA694, "pencil.and.outline")
        case "short-reads":     return (0x7B8473, 0x9CA694, "hourglass")
        case "ai":              return (0x6B63B5, 0x8E86D6, "sparkles")
        case "computing":       return (0x3B7EA1, 0x5EA3C7, "chevron.left.forwardslash.chevron.right")
        case "internet":        return (0x4C75A3, 0x6F99C7, "globe")
        case "philosophy":      return (0x7E649E, 0xA288C2, "lightbulb.fill")
        case "psychology":      return (0x9A5D8F, 0xBF80B3, "brain.head.profile")
        case "life":            return (0xC28538, 0xDCA054, "sun.max.fill")
        case "religion":        return (0xA67C46, 0xC79C64, "flame.fill")
        case "society":         return (0xB56A46, 0xD48964, "building.columns.fill")
        case "politics":        return (0xB2544E, 0xD4746E, "scalemass.fill")
        case "economics":       return (0x598249, 0x7AA668, "chart.line.uptrend.xyaxis")
        case "education":       return (0x4A8A73, 0x6BAD95, "graduationcap.fill")
        case "business":        return (0x647C45, 0x859F63, "briefcase.fill")
        case "math":            return (0x3E6FA8, 0x6294CC, "atom")
        case "space":           return (0x4D5E9C, 0x7283C2, "moon.stars.fill")
        case "biology":         return (0x3F8F6B, 0x5EB38D, "leaf.fill")
        case "climate":         return (0x2F8B78, 0x4FB09C, "wind")
        case "health":          return (0xC05D6B, 0xDE7B89, "heart.fill")
        case "engineering":     return (0x6B7888, 0x8F9DAD, "gearshape.fill")
        case "food":            return (0xC47542, 0xDF915E, "fork.knife")
        case "cities":          return (0x8C7258, 0xB09478, "building.2.fill")
        case "design":          return (0x3F878F, 0x5FAAB2, "paintbrush.pointed.fill")
        case "arts":            return (0xA85678, 0xCA7799, "paintpalette.fill")
        case "games":           return (0x548562, 0x74A883, "gamecontroller.fill")
        case "writing":         return (0x8B6750, 0xAF8970, "books.vertical.fill")
        case "history":         return (0x9A6B42, 0xBC8C62, "scroll.fill")
        default:                return (0x7B8473, 0x9CA694, "safari.fill")
        }
    }

    // TimelessReads.swift: Render Tinted Squircle Pill badges (16x16pt rounded tile with 15%/20%
    // hue wash, 24%/32% hairline edge, and centered SF Symbol glyph in full category hue).
    static func themeDotIcon(for feedID: String?) -> UIImage? {
        let slug = themeSlug(from: feedID)
        let isDark = ThemeManager.shared.isDarkTheme
        let cacheKey = "\(slug)_\(isDark ? "d" : "l")"
        iconCacheLock.lock()
        if let cached = renderedThemeIconCache[cacheKey] {
            iconCacheLock.unlock()
            return cached
        }
        iconCacheLock.unlock()

        let spec = themeIconStyle(forSlug: slug)
        let hex = isDark ? spec.darkHex : spec.lightHex
        let color = UIColor(
            red: CGFloat((hex >> 16) & 0xFF) / 255.0,
            green: CGFloat((hex >> 8) & 0xFF) / 255.0,
            blue: CGFloat(hex & 0xFF) / 255.0,
            alpha: 1.0
        )
        let fillAlpha: CGFloat = isDark ? 0.20 : 0.15
        let borderAlpha: CGFloat = isDark ? 0.32 : 0.24
        let size = CGSize(width: 16, height: 16)
        let renderer = UIGraphicsImageRenderer(size: size)
        let rendered = renderer.image { _ in
            let rect = CGRect(x: 0.5, y: 0.5, width: 15.0, height: 15.0)
            let pillPath = UIBezierPath(roundedRect: rect, cornerRadius: 4.5)
            color.withAlphaComponent(fillAlpha).setFill()
            pillPath.fill()
            color.withAlphaComponent(borderAlpha).setStroke()
            pillPath.lineWidth = 0.85
            pillPath.stroke()

            let symConfig = UIImage.SymbolConfiguration(pointSize: 9.0, weight: .semibold)
            if let symbol = (UIImage(systemName: spec.symbolName, withConfiguration: symConfig)
                ?? UIImage(systemName: "safari.fill", withConfiguration: symConfig))?
                .withTintColor(color, renderingMode: .alwaysOriginal) {
                let maxBox: CGFloat = 10.5
                let sSize = symbol.size
                let scale = min(maxBox / max(sSize.width, 1), maxBox / max(sSize.height, 1))
                let drawW = sSize.width * scale
                let drawH = sSize.height * scale
                let drawRect = CGRect(
                    x: (size.width - drawW) / 2.0,
                    y: (size.height - drawH) / 2.0,
                    width: drawW,
                    height: drawH
                )
                symbol.draw(in: drawRect)
            }
        }.withRenderingMode(.alwaysOriginal)

        iconCacheLock.lock()
        renderedThemeIconCache[cacheKey] = rendered
        iconCacheLock.unlock()
        return rendered
    }

    // MARK: - Request Builder & Response Sync

    private var deliveredStoryHashes: [String] = []
    private var deliveredScopeKey: String = ""
    private var nextScanOffset: Int = 0
    private let accountStateLock = NSLock()
    private var accountGeneration: Int = 0
    private var lastStoriesRequestGeneration: Int = 0
    private var themeCountsBySlug: [String: Int] = [:]
    private var lastThemesFetchDate: Date?
    private var isFetchingThemes: Bool = false
    private var hasLoadedThemeCounts: Bool = false

    private static let themesFetchThrottleSeconds: TimeInterval = 60.0

    var currentScanOffset: Int { nextScanOffset }

    private func currentAccountGeneration() -> Int {
        accountStateLock.lock()
        defer { accountStateLock.unlock() }
        return accountGeneration
    }

    func themeCount(forSlug slug: String) -> Int {
        accountStateLock.lock()
        let count = themeCountsBySlug[slug] ?? 0
        accountStateLock.unlock()
        return count
    }

    // TimelessReads.swift: Clear private per-account search history, interests, and pagination state
    // when signing out or switching accounts, and invalidate any in-flight responses from the old session.
    @objc func resetForAccountChange() {
        accountStateLock.lock()
        accountGeneration += 1
        lastStoriesRequestGeneration = -1
        let hadThemeCounts = !themeCountsBySlug.isEmpty
        themeCountsBySlug.removeAll()
        lastThemesFetchDate = nil
        isFetchingThemes = false
        hasLoadedThemeCounts = false
        accountStateLock.unlock()

        deliveredStoryHashes.removeAll()
        deliveredScopeKey = ""
        nextScanOffset = 0
        isReaderVisible = false
        activeReadingHash = nil
        activeReadingStart = nil
        activeAccumulatedSeconds = 0
        activeMaxScrollDepth = 0.0
        activeStartedSaved = false
        activeStartedShared = false
        activeSaved = false
        activeShared = false
        activeHasExplicitSaved = false
        activeHasExplicitShared = false
        lastCompletedObservation = nil

        let applyReset = {
            self.themes = Self.defaultThemes
            self.formats = Self.defaultFormats
            self.starterPills = Self.defaultStarterPills
            self.sortMode = "for_you"
            self.readingTime = "all"
            self.searchQuery = ""
            self.selectedTags = []
            self.boostedThemes = []
            self.mutedThemes = []
            self.customInterests = []
            self.recentSearches = []
            self.isArchive = false
            self.archiveRequired = false
            self.archiveFeature = nil
            if hadThemeCounts {
                NotificationCenter.default.post(name: Self.themesDidUpdateNotification, object: self)
            }
        }
        if Thread.isMainThread {
            applyReset()
        } else {
            DispatchQueue.main.async(execute: applyReset)
        }
    }

    func nextUnreadContinuationOffset(from response: NSDictionary?, previousOffset: Int) -> Int {
        guard let response else { return 0 }
        let stories = response["stories"] as? [Any] ?? []
        guard stories.isEmpty else { return 0 }
        let hasMore = (response["has_more"] as? Bool) ?? ((response["has_more"] as? NSNumber)?.boolValue ?? false)
        guard hasMore else { return 0 }
        let cursor = (response["next_scan_offset"] as? Int) ?? (response["next_scan_offset"] as? NSNumber)?.intValue ?? 0
        return (cursor > 0 && cursor != previousOffset) ? cursor : 0
    }

    func requestURL(
        baseURL: String,
        folder: String,
        page: Int,
        order: String,
        readFilter: String,
        query: String?
    ) -> String {
        return requestURL(
            baseURL: baseURL,
            folder: folder,
            page: page,
            order: order,
            readFilter: readFilter,
            query: query,
            scanOffsetOverride: 0
        )
    }

    func requestURL(
        baseURL: String,
        folder: String,
        page: Int,
        order: String,
        readFilter: String,
        query: String?,
        scanOffsetOverride: Int
    ) -> String {
        accountStateLock.lock()
        lastStoriesRequestGeneration = accountGeneration
        accountStateLock.unlock()

        let slug = Self.themeSlug(from: folder)
        let effectiveQuery = (query?.isEmpty == false ? query! : searchQuery).trimmingCharacters(in: .whitespacesAndNewlines)
        let scopeKey = "\(slug)|\(sortMode)|\(readingTime)|\(readFilter)|\(effectiveQuery)|\(selectedTags.joined(separator: ","))"
        if scanOffsetOverride <= 0 && (page <= 1 || scopeKey != deliveredScopeKey) {
            deliveredScopeKey = scopeKey
            deliveredStoryHashes.removeAll()
            nextScanOffset = 0
        }
        var components = URLComponents(string: "\(baseURL)/timeless/stories")
        var items: [URLQueryItem] = [
            URLQueryItem(name: "page", value: "\(max(1, page))"),
            URLQueryItem(name: "sort", value: sortMode),
            URLQueryItem(name: "reading_time", value: readingTime),
            URLQueryItem(name: "read_filter", value: readFilter),
        ]
        if !slug.isEmpty {
            items.append(URLQueryItem(name: "theme", value: slug))
        }
        if !effectiveQuery.isEmpty {
            items.append(URLQueryItem(name: "query", value: effectiveQuery))
        }
        for tag in selectedTags {
            items.append(URLQueryItem(name: "tags[]", value: tag))
        }
        if page > 1 {
            for hash in deliveredStoryHashes.suffix(120) {
                items.append(URLQueryItem(name: "exclude_hashes[]", value: hash))
            }
        }
        let effectiveScanOffset = scanOffsetOverride > 0 ? scanOffsetOverride : (page > 1 ? nextScanOffset : 0)
        if effectiveScanOffset > 0 {
            items.append(URLQueryItem(name: "scan_offset", value: "\(effectiveScanOffset)"))
        }
        components?.queryItems = items
        return components?.url?.absoluteString ?? "\(baseURL)/timeless/stories?page=\(max(1, page))"
    }

    func updateFromResponse(_ response: NSDictionary?) {
        accountStateLock.lock()
        let expectedGeneration = lastStoriesRequestGeneration
        let currentGen = accountGeneration
        accountStateLock.unlock()
        // Ignore stale in-flight responses if resetForAccountChange() ran since the request started.
        if expectedGeneration >= 0 && expectedGeneration != currentGen {
            return
        }
        if expectedGeneration == -1 {
            return
        }
        updateFromResponse(response, expectedGeneration: currentGen)
    }

    private func updateFromResponse(_ response: NSDictionary?, expectedGeneration: Int) {
        guard let response else { return }
        guard currentAccountGeneration() == expectedGeneration else { return }
        if let stories = response["stories"] as? [[String: Any]] {
            if let cursor = response["next_scan_offset"] as? Int, cursor > 0 {
                nextScanOffset = cursor
            } else {
                nextScanOffset = 0
            }
            for story in stories {
                if let hash = story["story_hash"] as? String, !hash.isEmpty, !deliveredStoryHashes.contains(hash) {
                    deliveredStoryHashes.append(hash)
                }
            }
            if deliveredStoryHashes.count > 400 {
                deliveredStoryHashes.removeFirst(deliveredStoryHashes.count - 400)
            }
        }
        DispatchQueue.main.async {
            guard self.currentAccountGeneration() == expectedGeneration else { return }
            if let isArch = response["is_archive"] as? Bool {
                self.isArchive = isArch
            }
            if let req = response["archive_required"] as? Bool {
                self.archiveRequired = req
            }
            self.archiveFeature = response["archive_feature"] as? String
            if let starters = response["starter_pills"] as? [String], !starters.isEmpty {
                self.starterPills = starters
            }
            if let profile = response["profile"] as? NSDictionary {
                self.applyProfile(profile)
            }
            if let rawRecent = response["recent_searches"] {
                self.recentSearches = Self.parseRecentSearches(rawRecent)
            }
            if let themesDict = response["themes"] as? NSDictionary {
                self.applyThemesDict(themesDict, expectedGeneration: expectedGeneration)
            } else if response["themes"] is [Any] || response["formats"] is [Any] {
                self.applyThemesDict(response, expectedGeneration: expectedGeneration)
            }
        }
    }

    static func parseRecentSearches(_ raw: Any?) -> [String] {
        guard let list = raw as? [Any] else { return [] }
        var seen = Set<String>()
        var result: [String] = []
        for entry in list {
            let query: String
            if let dict = entry as? NSDictionary, let q = dict["query"] as? String {
                query = q.trimmingCharacters(in: .whitespacesAndNewlines)
            } else if let str = entry as? String {
                query = str.trimmingCharacters(in: .whitespacesAndNewlines)
            } else {
                continue
            }
            let key = query.lowercased()
            if !query.isEmpty && !seen.contains(key) {
                seen.insert(key)
                result.append(query)
            }
        }
        return result
    }

    private func applyProfile(_ profile: NSDictionary) {
        if let boosted = profile["boosted_themes"] as? [String] {
            self.boostedThemes = boosted
        }
        if let muted = profile["muted_themes"] as? [String] {
            self.mutedThemes = muted
        }
        if let custom = profile["custom_interests"] as? [String] {
            self.customInterests = custom
        }
    }

    private static func parseCount(_ raw: Any?) -> Int? {
        if let intVal = raw as? Int {
            return max(0, intVal)
        }
        if let numVal = raw as? NSNumber {
            return max(0, numVal.intValue)
        }
        return nil
    }

    private static func parseCountMap(from rawList: Any?) -> [String: Int]? {
        guard let entries = rawList as? [Any] else { return nil }
        var map: [String: Int] = [:]
        for entry in entries {
            guard let item = entry as? NSDictionary,
                  let slug = item["slug"] as? String,
                  !slug.isEmpty,
                  let count = parseCount(item["count"]) else {
                continue
            }
            map[slug] = count
        }
        return map
    }

    internal func applyThemesDict(_ dict: NSDictionary, expectedGeneration: Int? = nil) {
        let source = (dict["themes"] as? NSDictionary) ?? dict
        let themeMap = Self.parseCountMap(from: source["themes"])
        let formatMap = Self.parseCountMap(from: source["formats"])
        guard themeMap != nil || formatMap != nil else { return }

        accountStateLock.lock()
        if let expectedGeneration, accountGeneration != expectedGeneration {
            accountStateLock.unlock()
            return
        }
        var updatedCounts = themeCountsBySlug
        if let themeMap {
            for def in Self.defaultThemes {
                if let count = themeMap[def.slug] {
                    updatedCounts[def.slug] = count
                }
            }
            for (slug, count) in themeMap {
                updatedCounts[slug] = count
            }
        }
        if let formatMap {
            for def in Self.defaultFormats {
                if let count = formatMap[def.slug] {
                    updatedCounts[def.slug] = count
                }
            }
            for (slug, count) in formatMap {
                updatedCounts[slug] = count
            }
        }
        let changed = updatedCounts != themeCountsBySlug
        themeCountsBySlug = updatedCounts
        hasLoadedThemeCounts = true
        accountStateLock.unlock()

        let applyPublished = {
            if themeMap != nil {
                self.themes = Self.defaultThemes.map { def in
                    let count = updatedCounts[def.slug] ?? def.count
                    return TimelessThemeItem(slug: def.slug, name: def.name, kind: "theme", count: count, accentHex: def.accentHex)
                }
            }
            if formatMap != nil {
                self.formats = Self.defaultFormats.map { def in
                    let count = updatedCounts[def.slug] ?? def.count
                    return TimelessThemeItem(slug: def.slug, name: def.name, kind: "format", count: count, accentHex: def.accentHex)
                }
            }
            if changed {
                NotificationCenter.default.post(name: Self.themesDidUpdateNotification, object: self)
            }
        }
        if Thread.isMainThread {
            applyPublished()
        } else {
            DispatchQueue.main.async(execute: applyPublished)
        }
    }

    // MARK: - Network Actions (Feedback, Interests, Telemetry)

    func fetchThemes(appDelegate: NewsBlurAppDelegate) {
        fetchThemesIfNeeded(appDelegate: appDelegate, force: true)
    }

    // TimelessReads.swift: Fetch sidebar theme/format counts only when Timeless Reads is visible
    // (staff + preference enabled), throttling repeated foreground checks unless forced.
    func fetchThemesIfNeeded(appDelegate: NewsBlurAppDelegate, force: Bool) {
        guard appDelegate.isTimelessReadsVisible() else { return }

        let now = nowProvider()
        accountStateLock.lock()
        let generation = accountGeneration
        if isFetchingThemes {
            accountStateLock.unlock()
            return
        }
        if !force,
           hasLoadedThemeCounts,
           let lastFetch = lastThemesFetchDate,
           now.timeIntervalSince(lastFetch) < Self.themesFetchThrottleSeconds {
            accountStateLock.unlock()
            return
        }
        isFetchingThemes = true
        accountStateLock.unlock()

        let urlString = "\(appDelegate.url ?? "")/timeless/themes"
        let handleSuccess: (NSDictionary?) -> Void = { [weak self] dict in
            guard let self else { return }
            self.accountStateLock.lock()
            let matchesGeneration = (self.accountGeneration == generation)
            if matchesGeneration {
                self.isFetchingThemes = false
                if dict != nil {
                    self.lastThemesFetchDate = self.nowProvider()
                }
            }
            self.accountStateLock.unlock()
            guard matchesGeneration, let dict else { return }
            self.updateFromResponse(dict, expectedGeneration: generation)
        }
        let handleFailure: () -> Void = { [weak self] in
            guard let self else { return }
            self.accountStateLock.lock()
            if self.accountGeneration == generation {
                self.isFetchingThemes = false
            }
            self.accountStateLock.unlock()
        }

        if let handler = getThemesHandler {
            handler(urlString, handleSuccess, handleFailure)
            return
        }
        appDelegate.get(urlString, parameters: nil, success: { _, responseObject in
            handleSuccess(responseObject as? NSDictionary)
        }, failure: { _, _ in
            handleFailure()
        })
    }

    func sendFeedback(storyHash: String, value: Int, appDelegate: NewsBlurAppDelegate, completion: ((Int) -> Void)? = nil) {
        let generation = currentAccountGeneration()
        let urlString = "\(appDelegate.url ?? "")/timeless/feedback"
        let params: [String: Any] = ["story_hash": storyHash, "value": value]
        appDelegate.post(urlString, parameters: params, success: { [weak self] _, responseObject in
            guard let self, self.currentAccountGeneration() == generation else {
                completion?(0)
                return
            }
            if let dict = responseObject as? NSDictionary {
                if let profile = dict["profile"] as? NSDictionary {
                    DispatchQueue.main.async {
                        guard self.currentAccountGeneration() == generation else { return }
                        self.applyProfile(profile)
                    }
                }
                let saved = dict["value"] as? Int ?? value
                completion?(saved)
            } else {
                completion?(value)
            }
        }, failure: { _, _ in
            completion?(0)
        })
    }

    func toggleInterest(label: String, mode: String, action: String = "toggle", appDelegate: NewsBlurAppDelegate, completion: ((Bool) -> Void)? = nil) {
        let generation = currentAccountGeneration()
        let urlString = "\(appDelegate.url ?? "")/timeless/interests"
        let params: [String: Any] = ["label": label, "mode": mode, "action": action]
        appDelegate.post(urlString, parameters: params, success: { [weak self] _, responseObject in
            guard let self, self.currentAccountGeneration() == generation else {
                completion?(false)
                return
            }
            if let dict = responseObject as? NSDictionary {
                if let profile = dict["profile"] as? NSDictionary {
                    DispatchQueue.main.async {
                        guard self.currentAccountGeneration() == generation else { return }
                        self.applyProfile(profile)
                    }
                }
                if let req = dict["archive_required"] as? Bool, req {
                    DispatchQueue.main.async {
                        guard self.currentAccountGeneration() == generation else { return }
                        self.archiveRequired = true
                    }
                    completion?(false)
                    return
                }
                let code = (dict["code"] as? Int) ?? (dict["code"] as? NSNumber)?.intValue ?? 1
                completion?(code == 1)
            } else {
                completion?(false)
            }
        }, failure: { _, _ in
            completion?(false)
        })
    }

    func deleteSearchHistory(
        query: String? = nil,
        clearAll: Bool = false,
        appDelegate: NewsBlurAppDelegate?
    ) {
        let trimmed = query?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        guard clearAll || !trimmed.isEmpty else { return }
        let generation = currentAccountGeneration()
        let previous = recentSearches
        DispatchQueue.main.async {
            guard self.currentAccountGeneration() == generation else { return }
            if clearAll {
                self.recentSearches = []
            } else {
                let lower = trimmed.lowercased()
                self.recentSearches.removeAll { $0.lowercased() == lower }
            }
        }
        guard let appDelegate else { return }
        let urlString = "\(appDelegate.url ?? "")/timeless/search_history/delete"
        var params: [String: Any] = [:]
        if clearAll {
            params["clear_all"] = "true"
        } else {
            params["query"] = trimmed
        }
        appDelegate.post(urlString, parameters: params, success: { [weak self] _, responseObject in
            guard let self, self.currentAccountGeneration() == generation else { return }
            if let dict = responseObject as? NSDictionary,
               let rawRecent = dict["recent_searches"] {
                let parsed = Self.parseRecentSearches(rawRecent)
                DispatchQueue.main.async {
                    guard self.currentAccountGeneration() == generation else { return }
                    self.recentSearches = parsed
                }
            }
        }, failure: { [weak self] _, _ in
            guard let self, self.currentAccountGeneration() == generation else { return }
            DispatchQueue.main.async {
                guard self.currentAccountGeneration() == generation else { return }
                self.recentSearches = previous
            }
        })
    }

    private static func boolFlag(_ value: Any?) -> Bool {
        if let flag = value as? Bool { return flag }
        if let number = value as? NSNumber { return number.boolValue }
        return false
    }

    private static func isStorySaved(_ story: NSDictionary?) -> Bool {
        boolFlag(story?["starred"])
    }

    private static func isStoryShared(_ story: NSDictionary?) -> Bool {
        boolFlag(story?["shared"])
    }

    func startReading(story: NSDictionary?, appDelegate: NewsBlurAppDelegate) {
        let nextHash = (story?["timeless"] != nil) ? (story?["story_hash"] as? String) : nil
        if let nextHash, nextHash == activeReadingHash {
            isReaderVisible = true
            if let story {
                if !activeHasExplicitSaved {
                    activeSaved = activeSaved || Self.isStorySaved(story)
                }
                if !activeHasExplicitShared {
                    activeShared = activeShared || Self.isStoryShared(story)
                }
            }
            resumeReadingTimer()
            return
        }
        flushTelemetry(appDelegate: appDelegate)
        guard let nextHash else { return }
        let startedSaved = Self.isStorySaved(story)
        let startedShared = Self.isStoryShared(story)
        isReaderVisible = true
        activeReadingHash = nextHash
        activeAccumulatedSeconds = 0
        activeMaxScrollDepth = 0.0
        activeStartedSaved = startedSaved
        activeStartedShared = startedShared
        activeSaved = startedSaved
        activeShared = startedShared
        activeHasExplicitSaved = false
        activeHasExplicitShared = false
        activeReadingStart = (UIApplication.shared.applicationState == .active) ? Date() : nil
    }

    // TimelessReads.swift: Pause the active observation without flushing when the reader is
    // temporarily covered by the in-app browser or a modal sheet so returning resumes seamlessly.
    func pauseReading() {
        isReaderVisible = false
        pauseReadingTimer()
    }

    // TimelessReads.swift: Track maximum scroll progress for the active essay only so telemetry
    // submits measured reading depth instead of a hardcoded placeholder.
    func recordScrollDepth(_ depth: Double, forStoryHash storyHash: String?) {
        guard let storyHash, storyHash == activeReadingHash else { return }
        let clamped = min(1.0, max(0.0, depth))
        if clamped > activeMaxScrollDepth {
            activeMaxScrollDepth = clamped
        }
    }

    // TimelessReads.swift: Record save/share state changes on the active Timeless essay (and
    // emit a follow-up telemetry payload if an in-flight share/save finishes right after leaving).
    func recordSaved(_ saved: Bool, forStoryHash storyHash: String?, appDelegate: NewsBlurAppDelegate?) {
        recordAction(storyHash: storyHash, isSavedUpdate: true, value: saved, appDelegate: appDelegate)
    }

    func recordShared(_ shared: Bool, forStoryHash storyHash: String?, appDelegate: NewsBlurAppDelegate?) {
        recordAction(storyHash: storyHash, isSavedUpdate: false, value: shared, appDelegate: appDelegate)
    }

    private func recordAction(
        storyHash: String?,
        isSavedUpdate: Bool,
        value: Bool,
        appDelegate: NewsBlurAppDelegate?
    ) {
        guard let storyHash, !storyHash.isEmpty else { return }
        if storyHash == activeReadingHash {
            if isSavedUpdate {
                activeHasExplicitSaved = true
                activeSaved = value
            } else {
                activeHasExplicitShared = true
                activeShared = value
            }
            return
        }
        guard value, var last = lastCompletedObservation, last.storyHash == storyHash else { return }
        if nowProvider().timeIntervalSince(last.completedAt) > Self.maxFollowupWindowSeconds {
            lastCompletedObservation = nil
            return
        }
        let alreadyRecorded = isSavedUpdate ? last.saved : last.shared
        guard !alreadyRecorded else { return }
        let shouldSendAsFollowup = last.wasSent
        if isSavedUpdate {
            last.saved = true
        } else {
            last.shared = true
        }
        last.wasSent = true
        lastCompletedObservation = last
        submitTelemetry(
            appDelegate: appDelegate,
            storyHash: last.storyHash,
            dwellMs: last.dwellMs,
            depth: last.depth,
            saved: last.saved,
            shared: last.shared,
            followup: shouldSendAsFollowup
        )
    }

    func flushTelemetry(appDelegate: NewsBlurAppDelegate) {
        flushTelemetry(appDelegate: appDelegate, depth: activeMaxScrollDepth)
    }

    func flushTelemetry(appDelegate: NewsBlurAppDelegate, depth: Double) {
        guard let hash = activeReadingHash else { return }
        pauseReadingTimer()
        let totalSeconds = activeAccumulatedSeconds
        let measuredDepth = max(activeMaxScrollDepth, min(1.0, max(0.0, depth)))
        let activeStoryDict = appDelegate.activeStory as NSDictionary?
        let liveStory: NSDictionary? = ((activeStoryDict?["story_hash"] as? String) == hash)
            ? activeStoryDict
            : nil
        let saved = activeHasExplicitSaved ? activeSaved : (activeSaved || Self.isStorySaved(liveStory))
        let shared = activeHasExplicitShared ? activeShared : (activeShared || Self.isStoryShared(liveStory))
        let newlyActed = (saved && !activeStartedSaved) || (shared && !activeStartedShared)
        isReaderVisible = false
        activeReadingHash = nil
        activeReadingStart = nil
        activeAccumulatedSeconds = 0
        activeMaxScrollDepth = 0.0
        activeStartedSaved = false
        activeStartedShared = false
        activeSaved = false
        activeShared = false
        activeHasExplicitSaved = false
        activeHasExplicitShared = false
        let dwellMs = Int(totalSeconds * 1000)
        let shouldSend = dwellMs >= 600 || newlyActed
        lastCompletedObservation = CompletedObservation(
            storyHash: hash,
            dwellMs: dwellMs,
            depth: measuredDepth,
            completedAt: nowProvider(),
            wasSent: shouldSend,
            saved: saved,
            shared: shared
        )
        guard shouldSend else { return }
        submitTelemetry(
            appDelegate: appDelegate,
            storyHash: hash,
            dwellMs: dwellMs,
            depth: measuredDepth,
            saved: saved,
            shared: shared,
            followup: false
        )
    }

    private func submitTelemetry(
        appDelegate: NewsBlurAppDelegate?,
        storyHash: String,
        dwellMs: Int,
        depth: Double,
        saved: Bool,
        shared: Bool,
        followup: Bool
    ) {
        let baseURL = appDelegate?.url ?? ""
        let urlString = "\(baseURL)/timeless/telemetry"
        var params: [String: Any] = [
            "story_hash": storyHash,
            "dwell_ms": dwellMs,
            "read_ms": dwellMs,
            "depth": depth,
            "opened": "true",
            "saved": saved ? "true" : "false",
            "shared": shared ? "true" : "false",
        ]
        if followup {
            params["followup"] = "true"
        }
        if let handler = postTelemetryHandler {
            handler(urlString, params)
            return
        }
        appDelegate?.post(urlString, parameters: params, success: nil, failure: nil)
    }

    internal func resetTelemetryForTesting() {
        isReaderVisible = false
        activeReadingHash = nil
        activeReadingStart = nil
        activeAccumulatedSeconds = 0
        activeMaxScrollDepth = 0.0
        activeStartedSaved = false
        activeStartedShared = false
        activeSaved = false
        activeShared = false
        activeHasExplicitSaved = false
        activeHasExplicitShared = false
        lastCompletedObservation = nil
        postTelemetryHandler = nil
        nowProvider = { Date() }
    }

    internal func advanceActiveSecondsForTesting(_ seconds: TimeInterval) {
        activeAccumulatedSeconds += max(0, seconds)
    }

    // MARK: - Story Detail WebView Header HTML (More/Less like this + Topic Pills)

    static func storyHeaderHTML(for story: NSDictionary?) -> String {
        guard let story, let tl = story["timeless"] as? NSDictionary else { return "" }
        let hook = (tl["hook"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let minutes = (tl["reading_minutes"] as? Int) ?? 0
        let saves = (tl["saves_count"] as? Int) ?? 0
        let themeSlug = (tl["theme"] as? String) ?? ""
        let rawThemeName = (tl["theme_name"] as? String) ?? ""
        let themeName = themeSlug.isEmpty ? rawThemeName : localizedThemeTitle(forSlug: themeSlug, fallback: rawThemeName)
        let vote = (tl["vote"] as? Int) ?? (story["recommendation_feedback"] as? Int) ?? 0
        let subtopics = tl["subtopics"] as? [String] ?? []
        let styleTags = tl["style_tags"] as? [String] ?? []

        // TimelessReads.swift: Full-width seam band with summary, metadata facts, thumbs feedback, and topic pills.
        var facts: [String] = []
        if !themeName.isEmpty { facts.append(themeName) }
        if minutes > 0 { facts.append(NBLocalization.plural("%@ min read", count: NSNumber(value: minutes))) }
        if saves > 0 { facts.append(NBLocalization.plural("%@ saves", groupedCount: saves)) }

        let theme = ThemeManager.shared.effectiveTheme ?? ThemeStyleLight
        let seamBg: String
        let seamBorder: String
        let summaryColor: String
        let mutedColor: String
        let accentColor: String
        let ctrlBg: String
        let ctrlBorder: String
        let ctrlText: String
        let moreColor: String
        let lessColor: String
        let tagNeutralBg: String
        let tagNeutralText: String
        let tagUpBg: String
        let tagDownBg: String

        if theme == ThemeStyleDark {
            seamBg = "#16181b"
            seamBorder = "#25272b"
            summaryColor = "#cfd3cc"
            mutedColor = "#80857d"
            accentColor = "#95be7c"
            ctrlBg = "#1d2024"
            ctrlBorder = "rgba(255,255,255,0.14)"
            ctrlText = "#b7bcb4"
            moreColor = "#b4d29e"
            lessColor = "#ee9298"
            tagNeutralBg = "rgba(255,255,255,0.085)"
            tagNeutralText = "#9fa59b"
            tagUpBg = "#4f753d"
            tagDownBg = "#8c3c41"
        } else if theme == ThemeStyleMedium {
            seamBg = "#2b2e33"
            seamBorder = "#3e4248"
            summaryColor = "#cfd3cb"
            mutedColor = "#8d9289"
            accentColor = "#9dc584"
            ctrlBg = "#34373d"
            ctrlBorder = "rgba(255,255,255,0.14)"
            ctrlText = "#c1c6be"
            moreColor = "#b4d29e"
            lessColor = "#ee9298"
            tagNeutralBg = "rgba(255,255,255,0.085)"
            tagNeutralText = "#a5aaa0"
            tagUpBg = "#5a8146"
            tagDownBg = "#9a454a"
        } else if theme == ThemeStyleSepia {
            seamBg = "#ebdec9"
            seamBorder = "#d8c9b1"
            summaryColor = "#4f4234"
            mutedColor = "#847461"
            accentColor = "#56733d"
            ctrlBg = "#faf5ed"
            ctrlBorder = "rgba(60,45,25,0.16)"
            ctrlText = "#594b3b"
            moreColor = "#436933"
            lessColor = "#ae3d43"
            tagNeutralBg = "rgba(60,45,25,0.10)"
            tagNeutralText = "#746451"
            tagUpBg = "#7ea762"
            tagDownBg = "#c36d6f"
        } else {
            seamBg = "#e7eae2"
            seamBorder = "#d5d9cf"
            summaryColor = "#3d423b"
            mutedColor = "#72776e"
            accentColor = "#55763f"
            ctrlBg = "#ffffff"
            ctrlBorder = "rgba(0,0,0,0.14)"
            ctrlText = "#565c52"
            moreColor = "#456e36"
            lessColor = "#bc4248"
            tagNeutralBg = "rgba(0,0,0,0.085)"
            tagNeutralText = "#656b60"
            tagUpBg = "#8eb96e"
            tagDownBg = "#cf797a"
        }

        let compassSVG = "<svg width=\"13\" height=\"13\" viewBox=\"0 0 24 24\" fill=\"\(accentColor)\" style=\"flex-shrink:0;margin-top:2px;\" aria-hidden=\"true\"><path d=\"M12 22C6.477 22 2 17.523 2 12S6.477 2 12 2s10 4.477 10 10-4.477 10-10 10zm4.5-14.5L10 10l-2.5 6.5L14 14l2.5-6.5zM12 13a1 1 0 110-2 1 1 0 010 2z\"/></svg>"
        func thumbSVG(down: Bool, color: String, opacity: String = "1") -> String {
            let transform = down ? " transform=\"rotate(180 12 12)\"" : ""
            return "<svg width=\"11\" height=\"11\" viewBox=\"0 0 24 24\" fill=\"\(color)\" style=\"flex-shrink:0;opacity:\(opacity);\" aria-hidden=\"true\"><path\(transform) d=\"M2 20h2c.55 0 1-.45 1-1v-9c0-.55-.45-1-1-1H2v11zm19.83-7.12c.11-.25.17-.52.17-.8V11c0-1.1-.9-2-2-2h-5.5l.92-4.65c.05-.22.02-.46-.08-.66-.23-.45-.52-.86-.88-1.22L14 2 7.59 8.41C7.21 8.79 7 9.3 7 9.83v7.84C7 18.95 8.05 20 9.34 20h8.11c.7 0 1.36-.37 1.72-.97l2.66-6.15z\"/></svg>"
        }

        let moreActive = vote == 1
        let lessActive = vote == -1
        let moreStyle = moreActive
            ? "background:\(tagUpBg);color:#ffffff;text-shadow:0 1px 0 rgba(0,0,0,0.22);"
            : "background:transparent;color:\(ctrlText);"
        let lessStyle = lessActive
            ? "background:\(tagDownBg);color:#ffffff;text-shadow:0 1px 0 rgba(0,0,0,0.28);"
            : "background:transparent;color:\(ctrlText);"

        var seenTopics = Set<String>()
        var topics: [String] = []
        for raw in subtopics + styleTags {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            let key = trimmed.lowercased()
            if !trimmed.isEmpty && !seenTopics.contains(key) && topics.count < 5 {
                seenTopics.insert(key)
                topics.append(trimmed)
            }
        }
        let boostedLower = Set((shared.boostedThemes + shared.customInterests).map { $0.lowercased() })
        let mutedLower = Set(shared.mutedThemes.map { $0.lowercased() })

        let topicLinks = topics.map { label -> String in
            // TimelessReads.swift: Pass topic labels in a query item rather than a path segment
            // so labels containing slashes (e.g. "AI/ML", "UI/UX") are never split by pathComponents.
            var topicComps = URLComponents()
            topicComps.scheme = "http"
            topicComps.host = "ios.newsblur.com"
            topicComps.path = "/timeless-topic"
            topicComps.queryItems = [URLQueryItem(name: "label", value: label)]
            let topicURL = escapeHTML(topicComps.url?.absoluteString ?? "http://ios.newsblur.com/timeless-topic")
            let lower = label.lowercased()
            let isBoosted = boostedLower.contains(lower)
            let isMuted = mutedLower.contains(lower)
            let pillStyle: String
            let ico: String
            if isBoosted {
                pillStyle = "background:\(tagUpBg);color:#ffffff;text-shadow:0 1px 0 rgba(0,0,0,0.22);text-decoration:none;"
                ico = thumbSVG(down: false, color: "#ffffff")
            } else if isMuted {
                pillStyle = "background:\(tagDownBg);color:#ffffff;text-shadow:0 1px 0 rgba(0,0,0,0.32);text-decoration:line-through;"
                ico = thumbSVG(down: true, color: "#ffffff")
            } else {
                pillStyle = "background:\(tagNeutralBg);color:\(tagNeutralText);text-decoration:none;"
                ico = thumbSVG(down: false, color: tagNeutralText, opacity: "0.45")
            }
            return "<a href=\"\(topicURL)\" style=\"display:inline-flex;align-items:center;gap:5px;padding:4px 8px;border-radius:4px;font-size:11.5px;font-weight:500;line-height:1.2;\(pillStyle)\"><span>\(escapeHTML(label))</span>\(ico)</a>"
        }.joined()

        let descHTML = hook.isEmpty ? "" : "<div style=\"flex:1 1 260px;display:flex;align-items:flex-start;gap:7px;font-size:13px;line-height:1.45;font-style:normal;font-weight:450;color:\(summaryColor);\">\(compassSVG)<span>\(escapeHTML(hook))</span></div>"
        let factsHTML = facts.isEmpty ? "" : "<div style=\"flex-shrink:0;font-size:11px;font-weight:500;font-variant-numeric:tabular-nums;color:\(mutedColor);\">\(escapeHTML(facts.joined(separator: " · ")))</div>"
        let topRowHTML = (hook.isEmpty && facts.isEmpty) ? "" : "<div style=\"display:flex;align-items:flex-start;justify-content:space-between;gap:10px;flex-wrap:wrap;\">\(descHTML)\(factsHTML)</div>"

        let moreLabel = escapeHTML(NBLocalization.text("More like this"))
        let lessLabel = escapeHTML(NBLocalization.text("Less like this"))

        return """
        <div id="NB-timeless-story-bar" style="display:flex;flex-direction:column;gap:9px;margin:0;padding:11px 16px 12px;background:\(seamBg);border-top:1px solid \(seamBorder);border-bottom:1px solid \(seamBorder);font-family:-apple-system,sans-serif;font-style:normal;">
            \(topRowHTML)
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">
                <div style="display:inline-flex;align-items:center;border-radius:4px;overflow:hidden;background:\(ctrlBg);box-shadow:0 0 0 1px \(ctrlBorder);margin-right:3px;">
                    <a id="NB-tl-more" href="http://ios.newsblur.com/timeless-vote/\(moreActive ? 0 : 1)" style="display:inline-flex;align-items:center;gap:5px;padding:5px 9px;font-size:11.5px;font-weight:600;line-height:1.2;text-decoration:none;\(moreStyle)">\(thumbSVG(down: false, color: moreActive ? "#ffffff" : moreColor))<span>\(moreLabel)</span></a>
                    <a id="NB-tl-less" href="http://ios.newsblur.com/timeless-vote/\(lessActive ? 0 : -1)" style="display:inline-flex;align-items:center;gap:5px;padding:5px 9px;font-size:11.5px;font-weight:600;line-height:1.2;text-decoration:none;border-left:1px solid \(ctrlBorder);\(lessStyle)">\(thumbSVG(down: true, color: lessActive ? "#ffffff" : lessColor))<span>\(lessLabel)</span></a>
                </div>
                \(topicLinks)
            </div>
        </div>
        """
    }

    private static func escapeHTML(_ text: String) -> String {
        text.replacingOccurrences(of: "&", with: "&amp;")
            .replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
            .replacingOccurrences(of: "\"", with: "&quot;")
    }
}

// MARK: - SwiftUI Story-List Filter Bar

struct TimelessFilterBarView: View {
    @ObservedObject var store: TimelessReadsStore
    var onReload: () -> Void
    var onClearSearch: (() -> Void)? = nil

    @State private var showTopics = false
    @FocusState private var searchFocused: Bool

    private var filteredRecentSearches: [String] {
        let needle = store.searchQuery.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if needle.isEmpty {
            return store.recentSearches
        }
        return store.recentSearches.filter { $0.lowercased().contains(needle) }
    }

    private var sortOptions: [(key: String, label: String, archiveOnly: Bool)] {
        [
            ("for_you", NBLocalization.text("For You"), true),
            ("top", NBLocalization.text("Top Saved"), false),
            ("shuffle", NBLocalization.text("Shuffle"), false),
            ("unread", NBLocalization.text("Unread"), false),
        ]
    }

    private var timeOptions: [(key: String, label: String)] {
        [
            ("all", NBLocalization.text("Any")),
            ("short", NBLocalization.text("<5m")),
            ("medium", NBLocalization.text("5–15m")),
            ("long", NBLocalization.text("15m+")),
        ]
    }

    private var visibleTopicPills: [String] {
        var seen = Set<String>()
        var result: [String] = []
        // TimelessReads.swift: Keep starter pills in stable order so rotating neutral -> thumbs up -> thumbs down -> neutral happens in place.
        let combined = store.starterPills + store.customInterests + store.boostedThemes + store.mutedThemes + store.selectedTags
        for raw in combined {
            let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            let key = trimmed.lowercased()
            if !trimmed.isEmpty && !seen.contains(key) {
                seen.insert(key)
                result.append(trimmed)
            }
        }
        return result
    }

    private var tagNeutralBackground: Color {
        Color(ThemeManager.color(fromRGB: [0xE3E4DF, 0xDFD3BF, 0x3F4144, 0x2F3134]))
    }

    private var tagNeutralText: Color {
        Color(ThemeManager.color(fromRGB: [0x656B60, 0x746451, 0xB0B3AE, 0xA5AEA6]))
    }

    private var tagUpBackground: Color {
        Color(ThemeManager.color(fromRGB: [0x8EB96E, 0x7EA762, 0x5A8146, 0x5A8146]))
    }

    private var tagDownBackground: Color {
        Color(ThemeManager.color(fromRGB: [0xCF797A, 0xC36D6F, 0x9A454A, 0x9A454A]))
    }

    private var surfaceColor: Color {
        Color(ThemeManager.color(fromRGB: [0xF6F6F2, 0xF1E9D8, 0x323437, 0x1E2022]))
    }

    private var cardColor: Color {
        Color(ThemeManager.color(fromRGB: [0xFFFFFF, 0xF9F4E8, 0x3D4044, 0x272A2D]))
    }

    private var accentColor: Color {
        ThemeManager.shared.isDarkTheme ? Color(red: 0.56, green: 0.75, blue: 0.45) : Color(red: 0.27, green: 0.43, blue: 0.21)
    }

    static func shouldClearSearchOnSubmit(_ query: String) -> Bool {
        query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private func submitSearch() {
        searchFocused = false
        if Self.shouldClearSearchOnSubmit(store.searchQuery) {
            store.searchQuery = ""
            if let onClearSearch {
                onClearSearch()
                return
            }
        }
        onReload()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Search bar
            HStack(spacing: 6) {
                Image(systemName: "magnifyingglass")
                    .font(.system(size: 13))
                    .foregroundColor(.secondary)
                TextField(
                    store.isArchive ? NBLocalization.text("Search essays by theme, idea...") : NBLocalization.text("Filter by keyword..."),
                    text: $store.searchQuery,
                    onCommit: { submitSearch() }
                )
                .font(.system(size: 13))
                .textFieldStyle(.plain)
                .focused($searchFocused)
                if !store.searchQuery.isEmpty {
                    Button(action: {
                        searchFocused = false
                        store.searchQuery = ""
                        if let onClearSearch {
                            onClearSearch()
                        } else {
                            onReload()
                        }
                    }) {
                        Image(systemName: "xmark.circle.fill")
                            .font(.system(size: 13))
                            .foregroundColor(.secondary)
                    }
                }
                Button(action: { submitSearch() }) {
                    Text(store.isArchive ? NBLocalization.text("Search by description") : NBLocalization.text("Search"))
                        .font(.system(size: 11, weight: .semibold))
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(accentColor)
                        .foregroundColor(.white)
                        .cornerRadius(5)
                }
                .layoutPriority(1)
            }
            .padding(.horizontal, 9)
            .padding(.vertical, 6)
            .background(cardColor)
            .cornerRadius(8)

            if searchFocused && !filteredRecentSearches.isEmpty {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text(NBLocalization.text("Recent searches").uppercased())
                            .font(.system(size: 10, weight: .semibold))
                            .foregroundColor(.secondary)
                        Spacer()
                        Button(action: {
                            searchFocused = false
                            store.deleteSearchHistory(
                                clearAll: true,
                                appDelegate: NewsBlurAppDelegate.shared
                            )
                        }) {
                            Text(NBLocalization.text("Clear"))
                                .font(.system(size: 11, weight: .medium))
                                .foregroundColor(.secondary)
                        }
                        .buttonStyle(.plain)
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)

                    Divider()

                    ForEach(Array(filteredRecentSearches.enumerated()), id: \.element) { idx, query in
                        if idx > 0 {
                            Divider()
                        }
                        HStack(spacing: 6) {
                            Button(action: {
                                store.searchQuery = query
                                searchFocused = false
                                onReload()
                            }) {
                                HStack(spacing: 7) {
                                    Image(systemName: "clock.arrow.circlepath")
                                        .font(.system(size: 11))
                                        .foregroundColor(.secondary)
                                    Text(query)
                                        .font(.system(size: 12.5))
                                        .foregroundColor(.primary)
                                        .lineLimit(1)
                                        .truncationMode(.tail)
                                    Spacer(minLength: 4)
                                }
                                .contentShape(Rectangle())
                            }
                            .buttonStyle(.plain)

                            Button(action: {
                                store.deleteSearchHistory(
                                    query: query,
                                    appDelegate: NewsBlurAppDelegate.shared
                                )
                            }) {
                                Image(systemName: "xmark")
                                    .font(.system(size: 10, weight: .semibold))
                                    .foregroundColor(.secondary)
                                    .padding(5)
                            }
                            .buttonStyle(.plain)
                        }
                        .padding(.leading, 10)
                        .padding(.trailing, 6)
                        .padding(.vertical, 5)
                    }
                }
                .background(cardColor)
                .cornerRadius(8)
                .overlay(
                    RoundedRectangle(cornerRadius: 8)
                        .stroke(Color.primary.opacity(0.1), lineWidth: 1)
                )
            }

            // Sort + Reading time + Topics toggle
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(sortOptions, id: \.key) { opt in
                        let active = store.sortMode == opt.key
                        Button(action: {
                            store.sortMode = opt.key
                            onReload()
                        }) {
                            HStack(spacing: 3) {
                                Text(opt.label)
                                if opt.archiveOnly && !store.isArchive {
                                    Image(systemName: "lock.fill").font(.system(size: 9))
                                }
                            }
                            .font(.system(size: 12, weight: active ? .semibold : .regular))
                            .padding(.horizontal, 9)
                            .padding(.vertical, 5)
                            .background(active ? accentColor.opacity(0.18) : cardColor)
                            .foregroundColor(active ? accentColor : .primary)
                            .cornerRadius(6)
                        }
                    }

                    Divider().frame(height: 16)

                    ForEach(timeOptions, id: \.key) { opt in
                        let active = store.readingTime == opt.key
                        Button(action: {
                            store.readingTime = opt.key
                            onReload()
                        }) {
                            Text(opt.label)
                                .font(.system(size: 12, weight: active ? .semibold : .regular))
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(active ? accentColor.opacity(0.18) : cardColor)
                                .foregroundColor(active ? accentColor : .primary)
                                .cornerRadius(6)
                        }
                    }

                    Button(action: { showTopics.toggle() }) {
                        Text(showTopics ? NBLocalization.text("Hide Tags") : NBLocalization.text("Themes & Tags"))
                            .font(.system(size: 12, weight: .medium))
                            .padding(.horizontal, 9)
                            .padding(.vertical, 5)
                            .background(showTopics ? accentColor.opacity(0.18) : cardColor)
                            .foregroundColor(showTopics ? accentColor : .primary)
                            .cornerRadius(6)
                    }
                }
            }

            if showTopics {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(visibleTopicPills, id: \.self) { pill in
                            let lower = pill.lowercased()
                            let isBoosted = store.boostedThemes.contains(where: { $0.lowercased() == lower }) ||
                                store.customInterests.contains(where: { $0.lowercased() == lower }) ||
                                store.selectedTags.contains(where: { $0.lowercased() == lower })
                            let isMuted = store.mutedThemes.contains(where: { $0.lowercased() == lower })
                            Button(action: {
                                if store.isArchive, let appDelegate = NewsBlurAppDelegate.shared {
                                    let nextMode: String
                                    let nextAction: String
                                    if isMuted {
                                        nextMode = "mute"
                                        nextAction = "remove"
                                    } else if isBoosted {
                                        nextMode = "mute"
                                        nextAction = "toggle"
                                    } else {
                                        nextMode = "boost"
                                        nextAction = "toggle"
                                    }
                                    store.toggleInterest(label: pill, mode: nextMode, action: nextAction, appDelegate: appDelegate) { _ in
                                        onReload()
                                    }
                                } else {
                                    if let idx = store.selectedTags.firstIndex(where: { $0.lowercased() == lower }) {
                                        store.selectedTags.remove(at: idx)
                                    } else {
                                        store.selectedTags.append(pill)
                                    }
                                    onReload()
                                }
                            }) {
                                HStack(spacing: 5) {
                                    Text(pill)
                                        .font(.system(size: 11.5, weight: .medium))
                                        .strikethrough(isMuted)
                                        .lineLimit(1)
                                    Image(systemName: isMuted ? "hand.thumbsdown.fill" : "hand.thumbsup.fill")
                                        .font(.system(size: 10))
                                        .opacity((isBoosted || isMuted) ? 1.0 : 0.42)
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(isBoosted ? tagUpBackground : (isMuted ? tagDownBackground : tagNeutralBackground))
                                .foregroundColor((isBoosted || isMuted) ? .white : tagNeutralText)
                                .cornerRadius(4)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }

            if store.archiveRequired && !store.isArchive {
                HStack(spacing: 8) {
                    Text(NBLocalization.text("Upgrade to Premium Archive for semantic search and adaptive For You ranking."))
                        .font(.system(size: 11))
                        .foregroundColor(.primary)
                    Spacer(minLength: 4)
                    Button(NBLocalization.text("Archive")) {
                        NewsBlurAppDelegate.shared?.showPremiumDialog()
                    }
                    .font(.system(size: 11, weight: .semibold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(accentColor)
                    .foregroundColor(.white)
                    .cornerRadius(5)
                }
                .padding(8)
                .background(accentColor.opacity(0.14))
                .cornerRadius(6)
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .background(surfaceColor)
    }
}
