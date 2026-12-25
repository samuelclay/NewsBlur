//
//  ActivitiesView.swift
//  NewsBlur
//
//  Window Light (Variation C) SwiftUI implementation of the Interactions & Your Activities
//  sheet hosted by ActivitiesViewController.m. Preserves all categories, localization keys,
//  collapse rules, pagination/deduplication, and row tap actions from InteractionsModule.m,
//  ActivityModule.m, InteractionCell.m, and ActivityCell.m.
//

import SwiftUI
import UIKit

// MARK: - Tab

enum ActivitiesTab: Int, CaseIterable, Identifiable {
    case interactions = 0
    case activities = 1

    var id: Int { rawValue }

    var title: String {
        switch self {
        case .interactions:
            return NBLocalization.text("Interactions")
        case .activities:
            return NBLocalization.text("Your Activities")
        }
    }

    var symbolName: String {
        switch self {
        case .interactions:
            return "bubble.left.and.bubble.right"
        case .activities:
            return "clock"
        }
    }

    var emptyMessage: String {
        switch self {
        case .interactions:
            return NBLocalization.text("No interactions yet.")
        case .activities:
            return NBLocalization.text("No activities yet.")
        }
    }

    var accessibilityId: String {
        switch self {
        case .interactions:
            return "activities-tab-interactions"
        case .activities:
            return "activities-tab-activities"
        }
    }

    var responseArrayKey: String {
        switch self {
        case .interactions:
            return "interactions"
        case .activities:
            return "activities"
        }
    }

    var endpointPath: String {
        switch self {
        case .interactions:
            return "/social/interactions"
        case .activities:
            return "/social/activities"
        }
    }

    var categories: [String] {
        switch self {
        case .interactions:
            return ["follow", "comment_reply", "comment_like", "reply_reply", "story_reshare"]
        case .activities:
            return ["signup", "star", "feedsub", "follow", "comment_reply", "comment_like", "sharedstory"]
        }
    }
}

// MARK: - Row Models

private enum ActivitiesTokenStyle {
    case plain
    case username
    case title
}

private struct ActivitiesHeadlineToken {
    let text: String
    let style: ActivitiesTokenStyle
}

/// ActivitiesView.swift formats the complete localized template from InteractionCell.m / ActivityCell.m
/// using private-use markers so inline link/weight styling tracks translated word order and RTL direction.
private struct ActivitiesHeadlineSpec {
    let template: String
    let tokens: [ActivitiesHeadlineToken]
    let includesQuoteSentinel: Bool

    func attributedString() -> AttributedString {
        let quoteMarker = "\u{E00F}"
        var markers: [(marker: String, token: ActivitiesHeadlineToken)] = []
        var formatArgs: [CVarArg] = []

        for (index, token) in tokens.enumerated() {
            let marker = "\u{E010}\(index)\u{E011}"
            markers.append((marker, token))
            formatArgs.append(marker as NSString)
        }
        if includesQuoteSentinel {
            formatArgs.append(quoteMarker as NSString)
        }

        var formatted = formatArgs.isEmpty
            ? template
            : String(format: template, arguments: formatArgs)

        if includesQuoteSentinel {
            if let range = formatted.range(of: "\n \n\(quoteMarker)") {
                formatted.removeSubrange(range)
            } else {
                formatted = formatted.replacingOccurrences(of: quoteMarker, with: "")
            }
            formatted = formatted.trimmingCharacters(in: .whitespacesAndNewlines)
        }

        var attributed = AttributedString(formatted)
        attributed.font = .system(size: 14, weight: .regular)
        attributed.foregroundColor = WindowLightSheetPalette.textPrimary

        for (marker, token) in markers {
            guard let range = attributed.range(of: marker) else { continue }
            var replacement = AttributedString(token.text)
            switch token.style {
            case .plain:
                replacement.font = .system(size: 14, weight: .regular)
                replacement.foregroundColor = WindowLightSheetPalette.textPrimary
            case .username:
                replacement.font = .system(size: 14, weight: .semibold)
                replacement.foregroundColor = WindowLightSheetPalette.link
            case .title:
                replacement.font = .system(size: 14, weight: .medium)
                replacement.foregroundColor = WindowLightSheetPalette.link
            }
            attributed.replaceSubrange(range, with: replacement)
        }

        return attributed
    }
}

private enum ActivitiesFaviconFallback {
    case star
    case feedsub
    case sharedstory

    var symbolName: String {
        switch self {
        case .star:
            return "star.fill"
        case .feedsub:
            return "dot.radiowaves.up.forward"
        case .sharedstory:
            return "arrowshape.turn.up.right.fill"
        }
    }

    var tint: WindowLightTint {
        switch self {
        case .star:
            return WindowLightSheetPalette.popularTint
        case .feedsub:
            return WindowLightSheetPalette.webFeedTint
        case .sharedstory:
            return WindowLightSheetPalette.newslettersTint
        }
    }
}

private enum ActivitiesRowMedia {
    case userAvatar(url: URL?)
    case feedFavicon(feedId: String?, url: URL?, fallback: ActivitiesFaviconFallback)
}

private enum ActivitiesRowAction {
    case none
    case showUserProfile(userId: String, username: String)
    case loadTryFeed(
        feedId: String,
        contentId: String?,
        isSocial: Bool,
        withUser: [String: Any]?,
        showFindingStory: Bool,
        category: String
    )
    case loadStarred(contentId: String, category: String)
}

private struct ActivitiesRowItem: Identifiable {
    let id: String
    let category: String
    let media: ActivitiesRowMedia
    let headline: ActivitiesHeadlineSpec
    let quote: String?
    let timeAgo: String
    let showsDisclosure: Bool
    let action: ActivitiesRowAction

    var isInteractive: Bool {
        if case .none = action {
            return false
        }
        return true
    }
}

private struct ActivitiesFeedState {
    var rawItems: [[String: Any]] = []
    var rows: [ActivitiesRowItem] = []
    var currentPage: Int = 0
    var isLoading: Bool = false
    var hasNextPage: Bool = true
    var hasLoadedOnce: Bool = false
    var errorMessage: String? = nil
    var failedPage: Int? = nil
    var requestID: Int = 0
    var consecutiveEmptyVisiblePages: Int = 0
}

// MARK: - Formatting & Collapse Rules

private enum ActivitiesRowBuilder {
    private static let tagPattern = "</?[A-Za-z][^>]*>"
    private static let blockClosePattern = "(?i)</(?:p|div|blockquote|li|h[1-6])\\s*>"
    private static let lineBreakPattern = "(?i)<br\\s*/?>"
    private static let lineTrimPattern = "[ \\t]*\\n[ \\t]*"
    private static let multiNewlinePattern = "\\n{3,}"
    private static let activityCategoriesRequiringWithUser: Set<String> = [
        "follow",
        "comment_reply",
        "comment_like",
        "signup",
    ]

    /// Matches InteractionCell.m `+shouldCollapseInteraction:` and guards against absent/malformed `with_user`.
    static func shouldCollapseInteraction(_ interaction: [String: Any]) -> Bool {
        guard let withUser = interaction["with_user"] else { return true }
        if withUser is NSNull { return true }
        return !(withUser is [String: Any])
    }

    /// Matches ActivityCell.m `+shouldCollapseActivity:` and skips non-signup user rows missing `with_user`.
    static func shouldCollapseActivity(_ activity: [String: Any]) -> Bool {
        guard let category = stringValue(activity["category"]) else { return true }
        if activity["with_user"] is NSNull && activityCategoriesRequiringWithUser.contains(category) {
            return true
        }
        if category == "follow" || category == "comment_reply" || category == "comment_like" {
            return !(activity["with_user"] is [String: Any])
        }
        return false
    }

    static func stringValue(_ value: Any?) -> String? {
        guard let value, !(value is NSNull) else { return nil }
        if let string = value as? String { return string }
        if let number = value as? NSNumber { return number.stringValue }
        return String(describing: value)
    }

    static func boolValue(_ value: Any?) -> Bool {
        if let bool = value as? Bool { return bool }
        if let number = value as? NSNumber { return number.intValue != 0 }
        if let string = value as? String {
            return (string as NSString).integerValue != 0 || string.lowercased() == "true"
        }
        return false
    }

    static func intValue(_ value: Any?) -> Int? {
        guard let value, !(value is NSNull) else { return nil }
        if let number = value as? NSNumber { return number.intValue }
        if let string = value as? String { return Int(string) }
        return nil
    }

    /// Mirrors InteractionCell.m / ActivityCell.m `-stripFormatting:` while also decoding HTML entities.
    static func stripFormatting(_ raw: Any?) -> String {
        guard let initial = stringValue(raw), !initial.isEmpty else { return "" }
        var text = (initial as NSString).decodingHTMLEntities() ?? initial
        text = text.replacingOccurrences(of: "\r\n", with: " ")
        text = text.replacingOccurrences(of: "\r", with: " ")
        text = text.replacingOccurrences(of: "\n", with: " ")
        while text.contains("  ") {
            text = text.replacingOccurrences(of: "  ", with: " ")
        }
        return text.trimmingCharacters(in: .whitespaces)
    }

    /// Mirrors ActivityCell.m `-plainTextComment:` to keep comment paragraphs without loading web content.
    static func plainTextComment(_ raw: Any?) -> String {
        guard let text = raw as? String, !text.isEmpty else { return "" }
        if text.range(of: tagPattern, options: .regularExpression) == nil {
            let decoded = (text as NSString).decodingHTMLEntities() ?? text
            return decoded.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        var cleaned = text.replacingOccurrences(of: blockClosePattern, with: "\n\n", options: .regularExpression)
        cleaned = cleaned.replacingOccurrences(of: lineBreakPattern, with: "\n", options: .regularExpression)
        cleaned = cleaned.replacingOccurrences(of: tagPattern, with: "", options: .regularExpression)
        cleaned = cleaned.replacingOccurrences(of: lineTrimPattern, with: "\n", options: .regularExpression)
        cleaned = cleaned.replacingOccurrences(of: multiNewlinePattern, with: "\n\n", options: .regularExpression)
        let decoded = (cleaned as NSString).decodingHTMLEntities() ?? cleaned
        return decoded.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func resolvedURL(from raw: String?, baseURL: String?) -> URL? {
        guard let trimmed = raw?.trimmingCharacters(in: .whitespacesAndNewlines), !trimmed.isEmpty else {
            return nil
        }
        if trimmed.hasPrefix("//") {
            return URL(string: "https:\(trimmed)")
        }
        if trimmed.hasPrefix("/"), let baseURL, !baseURL.isEmpty {
            let cleanBase = baseURL.hasSuffix("/") ? String(baseURL.dropLast()) : baseURL
            return URL(string: "\(cleanBase)\(trimmed)")
        }
        return URL(string: trimmed)
    }

    static func formattedTimeAgo(_ raw: Any?) -> String {
        guard let timeSince = stringValue(raw), !timeSince.isEmpty else { return "" }
        return String(format: NBLocalization.text("%@ ago"), timeSince)
    }

    static func buildInteractionRow(
        _ interaction: [String: Any],
        index: Int,
        baseURL: String?
    ) -> ActivitiesRowItem? {
        guard !shouldCollapseInteraction(interaction),
              let withUser = interaction["with_user"] as? [String: Any],
              let category = stringValue(interaction["category"]) else {
            return nil
        }

        let username = stringValue(withUser["username"]) ?? ""
        let usernameStyle: ActivitiesTokenStyle = (username == "You") ? .plain : .username
        let title = stripFormatting(interaction["title"])
        let content = plainTextComment(interaction["content"])
        let timeAgo = formattedTimeAgo(interaction["time_since"])
        let avatarURL = resolvedURL(from: stringValue(withUser["photo_url"]), baseURL: baseURL)
        let dateKey = stringValue(interaction["date"]) ?? ""
        let contentId = stringValue(interaction["content_id"])
        let rowId = "interaction-\(index)-\(dateKey)-\(category)-\(contentId ?? "")"

        let headline: ActivitiesHeadlineSpec
        let quote: String?
        let showsDisclosure: Bool
        let action: ActivitiesRowAction

        switch category {
        case "follow":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%@ is now following you."),
                tokens: [ActivitiesHeadlineToken(text: username, style: usernameStyle)],
                includesQuoteSentinel: false
            )
            quote = nil
            showsDisclosure = false
            if let userId = stringValue(withUser["user_id"]), !userId.isEmpty {
                action = .showUserProfile(userId: userId, username: username)
            } else {
                action = .none
            }

        case "comment_reply":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%1$@ replied to your comment on %2$@:\n \n%3$@"),
                tokens: [
                    ActivitiesHeadlineToken(text: username, style: usernameStyle),
                    ActivitiesHeadlineToken(text: title, style: .title),
                ],
                includesQuoteSentinel: true
            )
            quote = content.isEmpty ? nil : content
            showsDisclosure = true
            if let feedId = stringValue(interaction["feed_id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        case "reply_reply":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%1$@ replied to your reply on %2$@:\n \n%3$@"),
                tokens: [
                    ActivitiesHeadlineToken(text: username, style: usernameStyle),
                    ActivitiesHeadlineToken(text: title, style: .title),
                ],
                includesQuoteSentinel: true
            )
            quote = content.isEmpty ? nil : content
            showsDisclosure = true
            if let feedId = stringValue(interaction["feed_id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        case "story_reshare":
            if content.isEmpty {
                headline = ActivitiesHeadlineSpec(
                    template: NBLocalization.text("%1$@ re-shared %2$@."),
                    tokens: [
                        ActivitiesHeadlineToken(text: username, style: usernameStyle),
                        ActivitiesHeadlineToken(text: title, style: .title),
                    ],
                    includesQuoteSentinel: false
                )
                quote = nil
            } else {
                headline = ActivitiesHeadlineSpec(
                    template: NBLocalization.text("%1$@ re-shared %2$@:\n \n%3$@"),
                    tokens: [
                        ActivitiesHeadlineToken(text: username, style: usernameStyle),
                        ActivitiesHeadlineToken(text: title, style: .title),
                    ],
                    includesQuoteSentinel: true
                )
                quote = content
            }
            showsDisclosure = true
            // InteractionsModule.m:270 uses with_user["id"] (social feed id) for story_reshare.
            if let feedId = stringValue(withUser["id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        case "comment_like":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%1$@ favorited your comments on %2$@."),
                tokens: [
                    ActivitiesHeadlineToken(text: username, style: usernameStyle),
                    ActivitiesHeadlineToken(text: title, style: .title),
                ],
                includesQuoteSentinel: false
            )
            quote = nil
            showsDisclosure = true
            if let feedId = stringValue(interaction["feed_id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        default:
            return nil
        }

        return ActivitiesRowItem(
            id: rowId,
            category: category,
            media: .userAvatar(url: avatarURL),
            headline: headline,
            quote: quote,
            timeAgo: timeAgo,
            showsDisclosure: showsDisclosure,
            action: action
        )
    }

    static func buildActivityRow(
        _ activity: [String: Any],
        index: Int,
        socialProfile: [AnyHashable: Any]?,
        baseURL: String?,
        faviconBaseURL: String
    ) -> ActivitiesRowItem? {
        guard !shouldCollapseActivity(activity),
              let category = stringValue(activity["category"]) else {
            return nil
        }

        let withUser = activity["with_user"] as? [String: Any]
        let withUserUsername = stringValue(withUser?["username"]) ?? ""
        let youLabel = NBLocalization.text("You")
        let title = stripFormatting(activity["title"])
        let content = plainTextComment(activity["content"])
        let timeAgo = formattedTimeAgo(activity["time_since"])
        let dateKey = stringValue(activity["date"]) ?? ""
        let contentId = stringValue(activity["content_id"])
        let rowId = "activity-\(index)-\(dateKey)-\(category)-\(contentId ?? "")"

        let media: ActivitiesRowMedia
        switch category {
        case "follow", "comment_reply", "comment_like", "signup":
            let avatarURL = resolvedURL(from: stringValue(withUser?["photo_url"]), baseURL: baseURL)
            media = .userAvatar(url: avatarURL)

        case "sharedstory", "feedsub", "star":
            let rawFeedId = (category == "feedsub") ? activity["feed_id"] : activity["story_feed_id"]
            let feedIdInt = intValue(rawFeedId)
            let feedIdString = feedIdInt.map(String.init)
            let faviconURL: URL?
            if let feedIdInt, !faviconBaseURL.isEmpty {
                let cleanBase = faviconBaseURL.hasSuffix("/") ? String(faviconBaseURL.dropLast()) : faviconBaseURL
                faviconURL = URL(string: "\(cleanBase)/\(feedIdInt)")
            } else {
                faviconURL = nil
            }
            let fallback: ActivitiesFaviconFallback
            if category == "star" {
                fallback = .star
            } else if category == "feedsub" {
                fallback = .feedsub
            } else {
                fallback = .sharedstory
            }
            media = .feedFavicon(feedId: feedIdString, url: faviconURL, fallback: fallback)

        default:
            return nil
        }

        let headline: ActivitiesHeadlineSpec
        let quote: String?
        let showsDisclosure: Bool
        let action: ActivitiesRowAction

        switch category {
        case "follow":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%1$@ followed %2$@."),
                tokens: [
                    ActivitiesHeadlineToken(text: youLabel, style: .plain),
                    ActivitiesHeadlineToken(text: withUserUsername, style: .username),
                ],
                includesQuoteSentinel: false
            )
            quote = nil
            showsDisclosure = false
            if let userId = stringValue(withUser?["user_id"]), !userId.isEmpty {
                action = .showUserProfile(userId: userId, username: withUserUsername)
            } else {
                action = .none
            }

        case "comment_reply":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%1$@ replied to %2$@: \n \n%3$@"),
                tokens: [
                    ActivitiesHeadlineToken(text: youLabel, style: .plain),
                    ActivitiesHeadlineToken(text: withUserUsername, style: .username),
                ],
                includesQuoteSentinel: true
            )
            quote = content.isEmpty ? nil : content
            showsDisclosure = true
            if let feedId = stringValue(withUser?["id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        case "comment_like":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("%1$@ favorited %2$@'s comment on %3$@:\n \n%4$@"),
                tokens: [
                    ActivitiesHeadlineToken(text: youLabel, style: .plain),
                    ActivitiesHeadlineToken(text: withUserUsername, style: .username),
                    ActivitiesHeadlineToken(text: title, style: .title),
                ],
                includesQuoteSentinel: true
            )
            quote = content.isEmpty ? nil : content
            showsDisclosure = true
            if let feedId = stringValue(withUser?["id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        case "sharedstory":
            if content.isEmpty {
                headline = ActivitiesHeadlineSpec(
                    template: NBLocalization.text("%1$@ shared %2$@."),
                    tokens: [
                        ActivitiesHeadlineToken(text: youLabel, style: .plain),
                        ActivitiesHeadlineToken(text: title, style: .title),
                    ],
                    includesQuoteSentinel: false
                )
                quote = nil
            } else {
                headline = ActivitiesHeadlineSpec(
                    template: NBLocalization.text("%1$@ shared %2$@:\n \n%3$@"),
                    tokens: [
                        ActivitiesHeadlineToken(text: youLabel, style: .plain),
                        ActivitiesHeadlineToken(text: title, style: .title),
                    ],
                    includesQuoteSentinel: true
                )
                quote = content
            }
            showsDisclosure = true
            // ActivityModule.m:275 uses dictSocialProfile["id"] for the user's own shared story feed.
            if let feedId = stringValue(socialProfile?["id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: contentId,
                    isSocial: true,
                    withUser: withUser,
                    showFindingStory: true,
                    category: category
                )
            } else {
                action = .none
            }

        case "star":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("You saved \"%@\"."),
                tokens: [ActivitiesHeadlineToken(text: content, style: .title)],
                includesQuoteSentinel: false
            )
            quote = nil
            showsDisclosure = true
            if let contentId, !contentId.isEmpty {
                action = .loadStarred(contentId: contentId, category: category)
            } else {
                action = .none
            }

        case "feedsub":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("You subscribed to %@."),
                tokens: [ActivitiesHeadlineToken(text: content, style: .title)],
                includesQuoteSentinel: false
            )
            quote = nil
            showsDisclosure = true
            if let feedId = stringValue(activity["feed_id"]), !feedId.isEmpty {
                action = .loadTryFeed(
                    feedId: feedId,
                    contentId: nil,
                    isSocial: false,
                    withUser: withUser,
                    showFindingStory: false,
                    category: category
                )
            } else {
                action = .none
            }

        case "signup":
            headline = ActivitiesHeadlineSpec(
                template: NBLocalization.text("You signed up for NewsBlur."),
                tokens: [],
                includesQuoteSentinel: false
            )
            quote = nil
            showsDisclosure = false
            action = .none

        default:
            return nil
        }

        return ActivitiesRowItem(
            id: rowId,
            category: category,
            media: media,
            headline: headline,
            quote: quote,
            timeAgo: timeAgo,
            showsDisclosure: showsDisclosure,
            action: action
        )
    }
}

// MARK: - In-Memory Image Cache

/// ActivitiesView.swift shares downloaded avatars and feed favicons across scroll reuse and tab switches
/// via DevelopmentServerTrust.session so local HTTPS dev stacks and production hosts both load smoothly.
@MainActor
private final class ActivitiesImageCache {
    static let shared = ActivitiesImageCache()

    private let cache: NSCache<NSURL, UIImage> = {
        let store = NSCache<NSURL, UIImage>()
        store.countLimit = 200
        return store
    }()
    private var inFlight: [URL: Task<UIImage?, Never>] = [:]

    func cachedImage(for url: URL?) -> UIImage? {
        guard let url else { return nil }
        return cache.object(forKey: url as NSURL)
    }

    func loadImage(from url: URL?) async -> UIImage? {
        guard let url else { return nil }
        if let cached = cache.object(forKey: url as NSURL) {
            return cached
        }
        if let existing = inFlight[url] {
            return await existing.value
        }

        let task = Task<UIImage?, Never> {
            do {
                let (data, response) = try await DevelopmentServerTrust.session.data(from: url)
                if let http = response as? HTTPURLResponse, !(200..<300).contains(http.statusCode) {
                    return nil
                }
                return UIImage(data: data)
            } catch {
                return nil
            }
        }
        inFlight[url] = task
        let image = await task.value
        inFlight[url] = nil
        if let image {
            cache.setObject(image, forKey: url as NSURL)
        }
        return image
    }
}

// MARK: - Store

@MainActor
private final class ActivitiesStore: ObservableObject {
    @Published var selectedTab: ActivitiesTab = .interactions
    @Published private(set) var interactions = ActivitiesFeedState()
    @Published private(set) var activities = ActivitiesFeedState()
    @Published private(set) var themeRevision: Int = 0
    @Published private(set) var scrollToTopRevision: Int = 0

    private static let pageLimit = 10
    private static let prefetchThreshold = 3
    private static let maxConsecutiveEmptyVisiblePages = 3
    private static let autoFillVisibleThreshold = 5

    private let faviconBaseURLProvider: () -> String
    private let onShowUserProfile: (String, String) -> Void
    private let onDidNavigate: () -> Void
    private var effectiveTheme: String
    private var observers: [NSObjectProtocol] = []
    private var refreshContinuations: [ActivitiesTab: [CheckedContinuation<Void, Never>]] = [:]

    init(
        faviconBaseURLProvider: @escaping () -> String,
        onShowUserProfile: @escaping (String, String) -> Void,
        onDidNavigate: @escaping () -> Void
    ) {
        self.faviconBaseURLProvider = faviconBaseURLProvider
        self.onShowUserProfile = onShowUserProfile
        self.onDidNavigate = onDidNavigate
        self.effectiveTheme = WindowLightSheetPalette.effectiveTheme

        let center = NotificationCenter.default
        let defaultsObserver = center.addObserver(
            forName: UserDefaults.didChangeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            guard let self else { return }
            MainActor.assumeIsolated {
                self.updateThemeIfChanged()
            }
        }
        let languageObserver = center.addObserver(
            forName: NBLocalization.changed,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            guard let self else { return }
            MainActor.assumeIsolated {
                self.rebuildRows(for: .interactions)
                self.rebuildRows(for: .activities)
                self.themeRevision &+= 1
            }
        }
        observers = [defaultsObserver, languageObserver]
    }

    deinit {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
        refreshContinuations.values.flatMap { $0 }.forEach { $0.resume() }
    }

    func state(for tab: ActivitiesTab) -> ActivitiesFeedState {
        switch tab {
        case .interactions:
            return interactions
        case .activities:
            return activities
        }
    }

    func selectTab(_ tab: ActivitiesTab) {
        selectedTab = tab
        let current = state(for: tab)
        if !current.hasLoadedOnce && !current.isLoading {
            fetch(tab: tab, page: 1, clearExisting: false)
        }
    }

    func refreshTheme() {
        effectiveTheme = WindowLightSheetPalette.effectiveTheme
        themeRevision &+= 1
    }

    private func updateThemeIfChanged() {
        let current = WindowLightSheetPalette.effectiveTheme
        guard current != effectiveTheme else { return }
        effectiveTheme = current
        themeRevision &+= 1
    }

    func refresh(tab: ActivitiesTab, clearExisting: Bool) {
        if clearExisting {
            scrollToTopRevision &+= 1
        }
        fetch(tab: tab, page: 1, clearExisting: clearExisting)
    }

    func pullToRefresh(_ tab: ActivitiesTab) async {
        await withCheckedContinuation { continuation in
            refreshContinuations[tab, default: []].append(continuation)
            fetch(tab: tab, page: 1, clearExisting: false)
        }
    }

    func retry(_ tab: ActivitiesTab) {
        let current = state(for: tab)
        let targetPage = current.failedPage ?? (current.rawItems.isEmpty ? 1 : max(1, current.currentPage + 1))
        fetch(tab: tab, page: targetPage, clearExisting: false)
    }

    func loadNextPageIfNeeded(tab: ActivitiesTab, currentIndex: Int) {
        let current = state(for: tab)
        guard !current.isLoading,
              current.hasNextPage,
              current.errorMessage == nil,
              currentIndex >= current.rows.count - Self.prefetchThreshold else {
            return
        }
        fetch(tab: tab, page: max(1, current.currentPage) + 1, clearExisting: false)
    }

    /// Clears cached rows if NewsBlurAppDelegate.m wiped userInteractionsArray/userActivitiesArray on logout.
    func syncClearedArraysIfNeeded() {
        guard let appDelegate = NewsBlurAppDelegate.shared() else { return }
        if appDelegate.userInteractionsArray == nil && !interactions.isLoading && !interactions.rawItems.isEmpty {
            interactions = ActivitiesFeedState()
        }
        if appDelegate.userActivitiesArray == nil && !activities.isLoading && !activities.rawItems.isEmpty {
            activities = ActivitiesFeedState()
        }
    }

    func handleTap(_ row: ActivitiesRowItem) {
        guard let appDelegate = NewsBlurAppDelegate.shared() else { return }
        switch row.action {
        case .none:
            return
        case .showUserProfile(let userId, let username):
            onShowUserProfile(userId, username)
        case .loadTryFeed(let feedId, let contentId, let isSocial, let withUser, let showFindingStory, let category):
            appDelegate.loadTryFeedDetailView(
                feedId,
                withStory: contentId,
                isSocial: isSocial,
                withUser: withUser,
                showFindingStory: showFindingStory
            )
            appDelegate.tryFeedCategory = category
            onDidNavigate()
        case .loadStarred(let contentId, let category):
            appDelegate.loadStarredDetailView(withStory: contentId, showFindingStory: true)
            appDelegate.tryFeedCategory = category
            onDidNavigate()
        }
    }

    // MARK: - Networking & Pagination

    private func fetch(tab: ActivitiesTab, page: Int, clearExisting: Bool) {
        guard let appDelegate = NewsBlurAppDelegate.shared(),
              let baseURL = appDelegate.url,
              !baseURL.isEmpty else {
            finishRefreshContinuations(for: tab)
            return
        }

        var nextState = state(for: tab)
        if page == 1 {
            nextState.requestID &+= 1
            nextState.hasNextPage = true
            nextState.consecutiveEmptyVisiblePages = 0
            nextState.errorMessage = nil
            nextState.failedPage = nil
            if clearExisting {
                nextState.rawItems = []
                nextState.rows = []
                nextState.hasLoadedOnce = false
                setAppDelegateArray(nil, for: tab, appDelegate: appDelegate)
            }
        } else {
            guard !nextState.isLoading, nextState.hasNextPage else {
                finishRefreshContinuations(for: tab)
                return
            }
            nextState.errorMessage = nil
            nextState.failedPage = nil
        }

        let previousPage = nextState.currentPage
        nextState.currentPage = page
        nextState.isLoading = true
        let requestID = nextState.requestID
        setState(nextState, for: tab)

        let rawUserId = ActivitiesRowBuilder.stringValue(appDelegate.dictSocialProfile?["user_id"]) ?? ""
        let encodedUserId = rawUserId.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? rawUserId
        let categoryQuery = tab.categories.map { "&category=\($0)" }.joined()
        let cleanBase = baseURL.hasSuffix("/") ? String(baseURL.dropLast()) : baseURL
        let urlString = "\(cleanBase)\(tab.endpointPath)?user_id=\(encodedUserId)&page=\(page)&limit=\(Self.pageLimit)\(categoryQuery)"

        appDelegate.get(
            urlString,
            parameters: nil,
            success: { [weak self] _, response in
                let deliver: @MainActor () -> Void = {
                    self?.handleSuccess(response, tab: tab, page: page, requestID: requestID)
                }
                if Thread.isMainThread {
                    MainActor.assumeIsolated { deliver() }
                } else {
                    DispatchQueue.main.async { MainActor.assumeIsolated { deliver() } }
                }
            },
            failure: { [weak self] _, error in
                let deliver: @MainActor () -> Void = {
                    self?.handleFailure(error, tab: tab, attemptedPage: page, previousPage: previousPage, requestID: requestID)
                }
                if Thread.isMainThread {
                    MainActor.assumeIsolated { deliver() }
                } else {
                    DispatchQueue.main.async { MainActor.assumeIsolated { deliver() } }
                }
            }
        )
    }

    private func handleSuccess(_ response: Any?, tab: ActivitiesTab, page: Int, requestID: Int) {
        var current = state(for: tab)
        guard current.requestID == requestID else { return }

        current.isLoading = false
        current.hasLoadedOnce = true
        current.errorMessage = nil

        let results = response as? [String: Any] ?? [:]
        let newItems = (results[tab.responseArrayKey] as? [[String: Any]]) ?? []
        let hasNextPage = ActivitiesRowBuilder.boolValue(results["has_next_page"])
        current.hasNextPage = hasNextPage

        let previousVisibleCount = current.rows.count
        let mergedRaw: [[String: Any]]
        if page == 1 {
            var seenDates = Set<String>()
            mergedRaw = newItems.filter { entry in
                guard let date = ActivitiesRowBuilder.stringValue(entry["date"]) else { return true }
                return seenDates.insert(date).inserted
            }
        } else {
            var seenDates = Set(current.rawItems.compactMap { ActivitiesRowBuilder.stringValue($0["date"]) })
            let deduped = newItems.filter { entry in
                guard let date = ActivitiesRowBuilder.stringValue(entry["date"]) else { return true }
                return seenDates.insert(date).inserted
            }
            mergedRaw = current.rawItems + deduped
        }

        current.rawItems = mergedRaw
        current.rows = buildRows(from: mergedRaw, for: tab)

        let addedVisible = (page == 1) ? current.rows.count : (current.rows.count - previousVisibleCount)
        if addedVisible == 0 {
            current.consecutiveEmptyVisiblePages += 1
        } else {
            current.consecutiveEmptyVisiblePages = 0
        }

        if let appDelegate = NewsBlurAppDelegate.shared() {
            setAppDelegateArray(mergedRaw, for: tab, appDelegate: appDelegate)
        }

        setState(current, for: tab)
        finishRefreshContinuations(for: tab)

        // Mirrors InteractionsModule.m / ActivityModule.m `-checkScroll` when collapsed rows leave the viewport sparse.
        if current.hasNextPage &&
            current.consecutiveEmptyVisiblePages < Self.maxConsecutiveEmptyVisiblePages &&
            (addedVisible == 0 || current.rows.count < Self.autoFillVisibleThreshold) {
            fetch(tab: tab, page: page + 1, clearExisting: false)
        }
    }

    private func handleFailure(_ error: Error?, tab: ActivitiesTab, attemptedPage: Int, previousPage: Int, requestID: Int) {
        var current = state(for: tab)
        guard current.requestID == requestID else { return }

        current.isLoading = false
        current.hasLoadedOnce = true
        current.currentPage = previousPage
        current.failedPage = attemptedPage
        current.errorMessage = NBLocalization.text("Couldn't reach NewsBlur. Check your connection and try again.")
        setState(current, for: tab)
        finishRefreshContinuations(for: tab)
    }

    private func rebuildRows(for tab: ActivitiesTab) {
        var current = state(for: tab)
        current.rows = buildRows(from: current.rawItems, for: tab)
        setState(current, for: tab)
    }

    private func buildRows(from rawItems: [[String: Any]], for tab: ActivitiesTab) -> [ActivitiesRowItem] {
        let appDelegate = NewsBlurAppDelegate.shared()
        let baseURL = appDelegate?.url
        switch tab {
        case .interactions:
            return rawItems.enumerated().compactMap { index, entry in
                ActivitiesRowBuilder.buildInteractionRow(entry, index: index, baseURL: baseURL)
            }
        case .activities:
            let socialProfile = appDelegate?.dictSocialProfile
            let faviconBaseURL = faviconBaseURLProvider()
            return rawItems.enumerated().compactMap { index, entry in
                ActivitiesRowBuilder.buildActivityRow(
                    entry,
                    index: index,
                    socialProfile: socialProfile,
                    baseURL: baseURL,
                    faviconBaseURL: faviconBaseURL
                )
            }
        }
    }

    private func setState(_ newState: ActivitiesFeedState, for tab: ActivitiesTab) {
        switch tab {
        case .interactions:
            interactions = newState
        case .activities:
            activities = newState
        }
    }

    private func setAppDelegateArray(_ items: [[String: Any]]?, for tab: ActivitiesTab, appDelegate: NewsBlurAppDelegate) {
        switch tab {
        case .interactions:
            appDelegate.userInteractionsArray = items
        case .activities:
            appDelegate.userActivitiesArray = items
        }
    }

    private func finishRefreshContinuations(for tab: ActivitiesTab) {
        guard let pending = refreshContinuations.removeValue(forKey: tab), !pending.isEmpty else {
            return
        }
        pending.forEach { $0.resume() }
    }
}

// MARK: - Views

private struct ActivitiesRowButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .background(
                configuration.isPressed
                    ? WindowLightSheetPalette.recessed.opacity(0.75)
                    : WindowLightSheetPalette.surface
            )
            .animation(.easeOut(duration: 0.12), value: configuration.isPressed)
    }
}

private struct ActivitiesAvatarView: View {
    let media: ActivitiesRowMedia
    let defaultAvatar: UIImage?
    let themeRevision: Int

    @State private var loaded: (url: URL, image: UIImage)?

    private let size: CGFloat = 36

    var body: some View {
        let _ = themeRevision
        switch media {
        case .userAvatar(let url):
            let remoteImage = (loaded?.url == url ? loaded?.image : nil)
                ?? ActivitiesImageCache.shared.cachedImage(for: url)
            let displayImage = remoteImage ?? defaultAvatar
            Group {
                if let displayImage {
                    Image(uiImage: displayImage)
                        .resizable()
                        .interpolation(.high)
                        .scaledToFill()
                } else {
                    ZStack {
                        Circle()
                            .fill(WindowLightSheetPalette.recessed)
                        Image(systemName: "person.fill")
                            .font(.system(size: 15, weight: .medium))
                            .foregroundStyle(WindowLightSheetPalette.textTertiary)
                    }
                }
            }
            .frame(width: size, height: size)
            .clipShape(Circle())
            .overlay(
                Circle()
                    .stroke(WindowLightSheetPalette.border, lineWidth: 0.75)
            )
            .accessibilityHidden(true)
            .task(id: url) {
                guard let url else {
                    loaded = nil
                    return
                }
                if let cached = ActivitiesImageCache.shared.cachedImage(for: url) {
                    loaded = (url, cached)
                    return
                }
                if let image = await ActivitiesImageCache.shared.loadImage(from: url) {
                    loaded = (url, image)
                }
            }

        case .feedFavicon(let feedId, let url, let fallback):
            let localFavicon = feedId.flatMap { NewsBlurAppDelegate.shared()?.getFavicon($0, isSocial: true) }
            let remoteFavicon = (loaded?.url == url ? loaded?.image : nil)
                ?? ActivitiesImageCache.shared.cachedImage(for: url)
            let faviconImage = localFavicon ?? remoteFavicon
            let fallbackTint = fallback.tint
            ZStack {
                Circle()
                    .fill(faviconImage != nil ? WindowLightSheetPalette.recessed : fallbackTint.background)
                if let faviconImage {
                    Image(uiImage: faviconImage)
                        .resizable()
                        .interpolation(.high)
                        .scaledToFit()
                        .frame(width: 20, height: 20)
                        .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                } else {
                    Image(systemName: fallback.symbolName)
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(fallbackTint.foreground)
                }
            }
            .frame(width: size, height: size)
            .overlay(
                Circle()
                    .stroke(WindowLightSheetPalette.border, lineWidth: 0.75)
            )
            .animation(.easeOut(duration: 0.16), value: faviconImage != nil)
            .accessibilityHidden(true)
            .task(id: url) {
                guard localFavicon == nil, let url else { return }
                if let cached = ActivitiesImageCache.shared.cachedImage(for: url) {
                    loaded = (url, cached)
                    return
                }
                if let image = await ActivitiesImageCache.shared.loadImage(from: url) {
                    loaded = (url, image)
                }
            }
        }
    }
}

private struct ActivitiesRowView: View {
    let row: ActivitiesRowItem
    let showsDivider: Bool
    let defaultAvatar: UIImage?
    let themeRevision: Int
    let onTap: () -> Void

    var body: some View {
        let _ = themeRevision
        Group {
            if row.isInteractive {
                Button(action: onTap) {
                    rowContent
                }
                .buttonStyle(ActivitiesRowButtonStyle())
            } else {
                rowContent
                    .background(WindowLightSheetPalette.surface)
            }
        }
        .overlay(alignment: .bottom) {
            if showsDivider {
                Rectangle()
                    .fill(WindowLightSheetPalette.separator)
                    .frame(height: 0.75)
                    .padding(.leading, 62)
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityIdentifier("activities-row-\(row.category)")
    }

    private var rowContent: some View {
        HStack(alignment: .top, spacing: 12) {
            ActivitiesAvatarView(
                media: row.media,
                defaultAvatar: defaultAvatar,
                themeRevision: themeRevision
            )

            VStack(alignment: .leading, spacing: 6) {
                Text(row.headline.attributedString())
                    .lineSpacing(2)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)

                if let quote = row.quote, !quote.isEmpty {
                    Text(quote)
                        .font(.system(size: 13.5, weight: .regular))
                        .foregroundStyle(WindowLightSheetPalette.textSecondary)
                        .lineSpacing(2)
                        .multilineTextAlignment(.leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.leading, 11)
                        .padding(.trailing, 10)
                        .padding(.vertical, 7)
                        .background(
                            RoundedRectangle(cornerRadius: 8, style: .continuous)
                                .fill(
                                    WindowLightSheetPalette.recessed.opacity(
                                        WindowLightSheetPalette.isDark ? 0.72 : 0.65
                                    )
                                )
                        )
                        .overlay(alignment: .leading) {
                            RoundedRectangle(cornerRadius: 1.5, style: .continuous)
                                .fill(
                                    WindowLightSheetPalette.selectionAccent.opacity(
                                        WindowLightSheetPalette.isDark ? 0.62 : 0.45
                                    )
                                )
                                .frame(width: 2.5)
                                .padding(.leading, 2)
                                .padding(.vertical, 5)
                        }
                }

                if !row.timeAgo.isEmpty {
                    Text(row.timeAgo)
                        .font(.system(size: 11.5, weight: .medium))
                        .foregroundStyle(WindowLightSheetPalette.textTertiary)
                        .monospacedDigit()
                }
            }

            if row.showsDisclosure {
                Image(systemName: "chevron.right")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(WindowLightSheetPalette.textTertiary)
                    .padding(.top, 11)
                    .flipsForRightToLeftLayoutDirection(true)
                    .accessibilityHidden(true)
            }
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 12)
        .contentShape(Rectangle())
    }
}

private struct ActivitiesView: View {
    @ObservedObject var store: ActivitiesStore
    let onDismiss: () -> Void

    @Namespace private var tabAnimation

    var body: some View {
        let _ = store.themeRevision
        let tab = store.selectedTab
        let feedState = store.state(for: tab)
        let defaultAvatar = NewsBlurAppDelegate.shared()?.defaultUserAvatar()

        VStack(spacing: 0) {
            WindowLightSheetHeader(
                title: tab.title,
                bottomPadding: 8,
                closeAccessibilityId: "activities-close-button",
                onClose: onDismiss
            )

            segmentedTabBar

            ScrollViewReader { proxy in
                ScrollView {
                    VStack(spacing: 12) {
                        Color.clear
                            .frame(height: 0)
                            .id("activities-top-anchor")

                        if feedState.rows.isEmpty {
                            emptyOrLoadingContent(for: tab, state: feedState)
                        } else {
                            if let errorMessage = feedState.errorMessage {
                                errorBanner(message: errorMessage, tab: tab)
                            }

                            LazyVStack(spacing: 0) {
                                ForEach(Array(feedState.rows.enumerated()), id: \.element.id) { index, row in
                                    ActivitiesRowView(
                                        row: row,
                                        showsDivider: index < feedState.rows.count - 1,
                                        defaultAvatar: defaultAvatar,
                                        themeRevision: store.themeRevision,
                                        onTap: { store.handleTap(row) }
                                    )
                                    .onAppear {
                                        store.loadNextPageIfNeeded(tab: tab, currentIndex: index)
                                    }
                                }
                            }
                            .clipShape(
                                RoundedRectangle(
                                    cornerRadius: WindowLightSheetMetrics.cardCornerRadius,
                                    style: .continuous
                                )
                            )
                            .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)

                            listFooter(for: tab, state: feedState)
                        }
                    }
                    .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
                    .padding(.top, 2)
                    .padding(.bottom, 24)
                }
                .refreshable {
                    await store.pullToRefresh(tab)
                }
                .onChange(of: store.scrollToTopRevision) {
                    proxy.scrollTo("activities-top-anchor", anchor: .top)
                }
                .onChange(of: store.selectedTab) {
                    proxy.scrollTo("activities-top-anchor", anchor: .top)
                }
            }
        }
        .background(WindowLightSheetPalette.background.ignoresSafeArea())
        .environment(\.layoutDirection, NBLocalization.isRightToLeft ? .rightToLeft : .leftToRight)
        .preferredColorScheme(WindowLightSheetPalette.isDark ? .dark : .light)
    }

    private var segmentedTabBar: some View {
        HStack(spacing: 3) {
            ForEach(ActivitiesTab.allCases) { tab in
                let isSelected = tab == store.selectedTab
                Button {
                    guard store.selectedTab != tab else { return }
                    withAnimation(.spring(response: 0.24, dampingFraction: 0.86)) {
                        store.selectTab(tab)
                    }
                } label: {
                    HStack(spacing: 6) {
                        Image(systemName: tab.symbolName)
                            .font(.system(size: 12, weight: .semibold))
                        Text(tab.title)
                            .font(.system(size: 13, weight: .semibold))
                            .lineLimit(1)
                            .minimumScaleFactor(0.84)
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 32)
                    .foregroundStyle(
                        isSelected
                            ? WindowLightSheetPalette.textPrimary
                            : WindowLightSheetPalette.textSecondary
                    )
                    .background {
                        if isSelected {
                            RoundedRectangle(cornerRadius: 7.5, style: .continuous)
                                .fill(WindowLightSheetPalette.surface)
                                .shadow(
                                    color: WindowLightSheetPalette.shadow,
                                    radius: WindowLightSheetPalette.isDark ? 2 : 1.5,
                                    x: 0,
                                    y: 1
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: 7.5, style: .continuous)
                                        .stroke(WindowLightSheetPalette.border, lineWidth: 0.5)
                                )
                                .matchedGeometryEffect(id: "activities-active-tab", in: tabAnimation)
                        }
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(isSelected ? .isSelected : [])
                .accessibilityIdentifier(tab.accessibilityId)
            }
        }
        .padding(3)
        .background(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .fill(WindowLightSheetPalette.recessed)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 10, style: .continuous)
                .stroke(WindowLightSheetPalette.border, lineWidth: 0.5)
        )
        .padding(.horizontal, WindowLightSheetMetrics.horizontalPadding)
        .padding(.top, 2)
        .padding(.bottom, 12)
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("activities-segmented-control")
    }

    @ViewBuilder
    private func emptyOrLoadingContent(for tab: ActivitiesTab, state: ActivitiesFeedState) -> some View {
        if state.isLoading || !state.hasLoadedOnce {
            VStack(spacing: 10) {
                ProgressView()
                    .tint(WindowLightSheetPalette.textSecondary)
                Text(NBLocalization.text("Loading..."))
                    .font(.system(size: 13.5, weight: .medium))
                    .foregroundStyle(WindowLightSheetPalette.textSecondary)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 64)
        } else if let errorMessage = state.errorMessage {
            VStack(spacing: 14) {
                ZStack {
                    Circle()
                        .fill(WindowLightSheetPalette.errorBackground)
                        .frame(width: 52, height: 52)
                    Image(systemName: "wifi.exclamationmark")
                        .font(.system(size: 20, weight: .semibold))
                        .foregroundStyle(WindowLightSheetPalette.errorForeground)
                }

                Text(errorMessage)
                    .font(.system(size: 14, weight: .medium))
                    .foregroundStyle(WindowLightSheetPalette.textSecondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 12)

                Button {
                    store.retry(tab)
                } label: {
                    Text(NBLocalization.text("Retry"))
                        .font(.system(size: 13.5, weight: .semibold))
                        .foregroundStyle(.white)
                        .padding(.horizontal, 20)
                        .frame(height: 36)
                        .background(
                            Capsule()
                                .fill(WindowLightSheetPalette.primaryAction)
                        )
                }
                .buttonStyle(WindowLightPressButtonStyle())
                .accessibilityIdentifier("activities-retry-button")
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 44)
            .padding(.horizontal, 20)
            .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
        } else {
            VStack(spacing: 12) {
                ZStack {
                    Circle()
                        .fill(WindowLightSheetPalette.recessed)
                        .frame(width: 52, height: 52)
                    Image(systemName: tab.symbolName)
                        .font(.system(size: 20, weight: .medium))
                        .foregroundStyle(WindowLightSheetPalette.textTertiary)
                }

                Text(tab.emptyMessage)
                    .font(.system(size: 14.5, weight: .medium))
                    .foregroundStyle(WindowLightSheetPalette.textSecondary)
                    .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 56)
            .padding(.horizontal, 20)
            .windowLightCard(cornerRadius: WindowLightSheetMetrics.cardCornerRadius)
            .accessibilityIdentifier("activities-empty-state")
        }
    }

    private func errorBanner(message: String, tab: ActivitiesTab) -> some View {
        HStack(spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 14, weight: .semibold))
                .foregroundStyle(WindowLightSheetPalette.errorForeground)

            Text(message)
                .font(.system(size: 12.5, weight: .medium))
                .foregroundStyle(WindowLightSheetPalette.errorForeground)
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)

            Spacer(minLength: 4)

            Button {
                store.retry(tab)
            } label: {
                Text(NBLocalization.text("Retry"))
                    .font(.system(size: 12.5, weight: .semibold))
                    .foregroundStyle(WindowLightSheetPalette.errorForeground)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 5)
                    .background(
                        Capsule()
                            .stroke(WindowLightSheetPalette.errorForeground.opacity(0.45), lineWidth: 1)
                    )
            }
            .buttonStyle(WindowLightPressButtonStyle())
            .accessibilityIdentifier("activities-banner-retry-button")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .background(
            RoundedRectangle(cornerRadius: WindowLightSheetMetrics.controlCornerRadius, style: .continuous)
                .fill(WindowLightSheetPalette.errorBackground)
        )
    }

    @ViewBuilder
    private func listFooter(for tab: ActivitiesTab, state: ActivitiesFeedState) -> some View {
        if state.isLoading {
            HStack(spacing: 8) {
                ProgressView()
                    .tint(WindowLightSheetPalette.textSecondary)
                Text(NBLocalization.text("Loading..."))
                    .font(.system(size: 12.5, weight: .medium))
                    .foregroundStyle(WindowLightSheetPalette.textSecondary)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 14)
            .accessibilityIdentifier("activities-loading-more")
        } else if !state.hasNextPage {
            Group {
                if let fleuron = UIImage(named: "fleuron.png") {
                    Image(uiImage: fleuron)
                        .renderingMode(.template)
                        .foregroundStyle(WindowLightSheetPalette.textTertiary.opacity(0.6))
                } else {
                    Capsule()
                        .fill(WindowLightSheetPalette.separator)
                        .frame(width: 28, height: 3)
                }
            }
            .frame(maxWidth: .infinity)
            .padding(.top, 10)
            .padding(.bottom, 6)
            .accessibilityHidden(true)
        }
    }
}

// MARK: - Objective-C Bridge

/// ActivitiesView.swift exposes the SwiftUI hosting controller and imperative refresh hooks to
/// ActivitiesViewController.m without changing ActivitiesViewController.h.
@MainActor
@objcMembers
final class ActivitiesSheetBridge: NSObject {
    private let store: ActivitiesStore
    @objc(hostingController) let hostingController: UIViewController

    @objc(initWithFaviconBaseURLProvider:onDismiss:onShowUserProfile:onDidNavigate:)
    init(
        faviconBaseURLProvider: @escaping () -> String,
        onDismiss: @escaping () -> Void,
        onShowUserProfile: @escaping (String, String) -> Void,
        onDidNavigate: @escaping () -> Void
    ) {
        let store = ActivitiesStore(
            faviconBaseURLProvider: faviconBaseURLProvider,
            onShowUserProfile: onShowUserProfile,
            onDidNavigate: onDidNavigate
        )
        self.store = store
        let hosting = UIHostingController(
            rootView: ActivitiesView(store: store, onDismiss: onDismiss)
        )
        hosting.view.backgroundColor = .clear
        self.hostingController = hosting
        super.init()
    }

    @objc(selectedTabIndex)
    var selectedTabIndex: Int {
        store.selectedTab.rawValue
    }

    @objc(selectTabIndex:)
    func selectTabIndex(_ index: Int) {
        guard let tab = ActivitiesTab(rawValue: index) else { return }
        store.selectTab(tab)
    }

    @objc(refreshInteractions)
    func refreshInteractions() {
        store.refresh(tab: .interactions, clearExisting: true)
    }

    @objc(refreshActivities)
    func refreshActivities() {
        store.refresh(tab: .activities, clearExisting: true)
    }

    @objc(updateTheme)
    func updateTheme() {
        store.refreshTheme()
    }

    @objc(syncClearedArraysIfNeeded)
    func syncClearedArraysIfNeeded() {
        store.syncClearedArraysIfNeeded()
    }
}
