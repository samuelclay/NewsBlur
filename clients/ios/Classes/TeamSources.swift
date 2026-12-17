//
//  TeamSources.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamSources.swift: Models, pure classification/validation/formatting helpers, request builders, and observable
/// network state for Step 21 ("Sources", Section 15) on iOS and macOS, mirroring
/// apps/team/{library,newsletters,page_watchers,imports,starter_folders,media_sources}.py and apps/team/views.py.

// MARK: - Enums

/// Source kinds classified by apps/team/media_sources.py detect_source_kind.
enum TeamSourceKind: String, CaseIterable, Identifiable, Equatable {
    case rss = "rss"
    case reddit = "reddit"
    case youtube = "youtube"
    case podcast = "podcast"
    case newsletter = "newsletter"
    case webfeed = "webfeed"
    case pageWatcher = "page_watcher"

    var id: String { rawValue }

    init(rawOrDefault raw: String?) {
        let normalized = (raw ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        self = TeamSourceKind(rawValue: normalized) ?? .rss
    }
}

/// Lifecycle state of a flat-team site suggestion (apps/team/models.py TeamSiteSuggestion).
enum TeamSuggestionStatus: String, CaseIterable, Identifiable, Equatable {
    case pending = "pending"
    case approved = "approved"
    case dismissed = "dismissed"

    var id: String { rawValue }
}

/// Decision sent to POST /team/suggestions/resolve.
enum TeamSuggestionDecision: String, Equatable {
    case approve = "approve"
    case dismiss = "dismiss"
}

/// Supported check cadences for TeamPageWatcher (minutes).
enum TeamWatcherInterval: Int, CaseIterable, Identifiable, Equatable {
    case hourly = 60
    case sixHours = 360
    case daily = 1440
    case weekly = 10080

    var id: Int { rawValue }
}

/// Media kinds stored in TeamStoryTranscript (apps/team/models.py TeamStoryTranscript).
enum TeamTranscriptMediaKind: String, CaseIterable, Identifiable, Equatable {
    case podcast = "podcast"
    case video = "video"

    var id: String { rawValue }
}

// MARK: - Models

/// Reference to a team folder attached to a library item or shared web feed.
struct TeamSourceFolderRef: Equatable, Identifiable {
    let folderId: Int?
    let title: String

    var id: String { "\(folderId ?? 0):\(title)" }

    init(folderId: Int?, title: String) {
        self.folderId = folderId
        self.title = title
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        let title = (dict["title"] as? String) ?? ""
        let folderId = TeamReadStatus.intValue(dict["folder_id"])
        guard folderId != nil || !title.isEmpty else { return nil }
        self.folderId = folderId
        self.title = title
    }
}

/// One site in the team's shared library (GET /team/library, POST /team/library/submit).
struct TeamLibraryItem: Equatable, Identifiable {
    let entryId: Int?
    let feedId: Int?
    let feedAddress: String
    let feedLink: String
    let title: String
    let description: String
    let category: String
    let sourceKind: TeamSourceKind
    let inTeamFolders: [TeamSourceFolderRef]
    let submittedBy: String?
    let canRemove: Bool

    var id: String {
        if !feedAddress.isEmpty { return feedAddress }
        if let entryId { return "entry:\(entryId)" }
        return "feed:\(feedId ?? 0):\(title)"
    }

    init(entryId: Int? = nil, feedId: Int? = nil, feedAddress: String, feedLink: String = "",
         title: String, description: String = "", category: String = "",
         sourceKind: TeamSourceKind = .rss, inTeamFolders: [TeamSourceFolderRef] = [],
         submittedBy: String? = nil, canRemove: Bool = false) {
        self.entryId = entryId
        self.feedId = feedId
        self.feedAddress = feedAddress
        self.feedLink = feedLink
        self.title = title
        self.description = description
        self.category = category
        self.sourceKind = sourceKind
        self.inTeamFolders = inTeamFolders
        self.submittedBy = submittedBy
        self.canRemove = canRemove
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        let feedAddress = ((dict["feed_address"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? feedAddress
        guard !feedAddress.isEmpty || !title.isEmpty else { return nil }
        self.entryId = TeamReadStatus.intValue(dict["entry_id"])
        self.feedId = TeamReadStatus.intValue(dict["feed_id"])
        self.feedAddress = feedAddress
        self.feedLink = (dict["feed_link"] as? String) ?? ""
        self.title = title
        self.description = (dict["description"] as? String) ?? ""
        self.category = (dict["category"] as? String) ?? ""
        if let rawKind = dict["source_kind"] as? String, let parsed = TeamSourceKind(rawValue: rawKind.lowercased()) {
            self.sourceKind = parsed
        } else {
            self.sourceKind = TeamSourceRules.detectSourceKind(feedAddress: feedAddress, feedTitle: title)
        }
        self.inTeamFolders = (dict["in_team_folders"] as? [Any] ?? []).compactMap(TeamSourceFolderRef.init(json:))
        self.submittedBy = (dict["submitted_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.canRemove = (dict["can_remove"] as? NSNumber)?.boolValue == true
    }
}

/// Payload inside `library` from GET /team/library.
struct TeamLibraryPayload: Equatable {
    let items: [TeamLibraryItem]
    let categories: [String]
    let canEdit: Bool

    init(items: [TeamLibraryItem] = [], categories: [String] = [], canEdit: Bool = true) {
        self.items = items
        self.categories = categories
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any], dict["items"] is [Any] else { return nil }
        self.items = (dict["items"] as? [Any] ?? []).compactMap(TeamLibraryItem.init(json:))
        self.categories = (dict["categories"] as? [Any] ?? []).compactMap { ($0 as? String).flatMap { $0.isEmpty ? nil : $0 } }
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

/// One flat-team site suggestion (GET /team/suggestions, POST /team/suggestions/create, resolve).
struct TeamSiteSuggestion: Equatable, Identifiable {
    let id: Int
    let url: String
    let title: String
    let note: String
    let status: TeamSuggestionStatus
    let folderId: Int?
    let folderTitle: String?
    let feedId: Int?
    let sourceKind: TeamSourceKind
    let suggestedBy: String?
    let resolvedBy: String?
    let createdAt: Int?
    let resolvedAt: Int?

    var isPending: Bool { status == .pending }

    init(id: Int, url: String, title: String, note: String = "", status: TeamSuggestionStatus = .pending,
         folderId: Int? = nil, folderTitle: String? = nil, feedId: Int? = nil,
         sourceKind: TeamSourceKind = .rss, suggestedBy: String? = nil, resolvedBy: String? = nil,
         createdAt: Int? = nil, resolvedAt: Int? = nil) {
        self.id = id
        self.url = url
        self.title = title
        self.note = note
        self.status = status
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.feedId = feedId
        self.sourceKind = sourceKind
        self.suggestedBy = suggestedBy
        self.resolvedBy = resolvedBy
        self.createdAt = createdAt
        self.resolvedAt = resolvedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let url = dict["url"] as? String, !url.isEmpty else { return nil }
        self.id = id
        self.url = url
        let title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? url
        self.title = title
        self.note = (dict["note"] as? String) ?? ""
        let rawStatus = ((dict["status"] as? String) ?? "pending").lowercased()
        self.status = TeamSuggestionStatus(rawValue: rawStatus) ?? .pending
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.feedId = TeamReadStatus.intValue(dict["feed_id"])
        if let rawKind = dict["source_kind"] as? String, let parsed = TeamSourceKind(rawValue: rawKind.lowercased()) {
            self.sourceKind = parsed
        } else {
            self.sourceKind = TeamSourceRules.detectSourceKind(feedAddress: url, feedTitle: title)
        }
        self.suggestedBy = (dict["suggested_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.resolvedBy = (dict["resolved_by"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
        self.resolvedAt = TeamReadStatus.intValue(dict["resolved_at"])
    }
}

/// Default or per-folder team newsletter email address (GET /team/newsletters, POST /team/newsletters/{save,rotate,delete}).
struct TeamNewsletterAddress: Equatable, Identifiable {
    let id: Int
    let isDefault: Bool
    let folderId: Int?
    let defaultFolderId: Int?
    let targetFolderId: Int?
    let targetFolderTitle: String
    let email: String
    let label: String
    let enabled: Bool
    let receivedCount: Int
    let lastReceivedAt: Int?

    init(id: Int, isDefault: Bool = false, folderId: Int? = nil, defaultFolderId: Int? = nil,
         targetFolderId: Int? = nil, targetFolderTitle: String = "", email: String, label: String = "",
         enabled: Bool = true, receivedCount: Int = 0, lastReceivedAt: Int? = nil) {
        self.id = id
        self.isDefault = isDefault
        self.folderId = folderId
        self.defaultFolderId = defaultFolderId
        self.targetFolderId = targetFolderId
        self.targetFolderTitle = targetFolderTitle
        self.email = email
        self.label = label
        self.enabled = enabled
        self.receivedCount = receivedCount
        self.lastReceivedAt = lastReceivedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let email = dict["email"] as? String, !email.isEmpty else { return nil }
        self.id = id
        self.isDefault = (dict["is_default"] as? NSNumber)?.boolValue == true
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.defaultFolderId = TeamReadStatus.intValue(dict["default_folder_id"])
        self.targetFolderId = TeamReadStatus.intValue(dict["target_folder_id"])
        self.targetFolderTitle = (dict["target_folder_title"] as? String) ?? ""
        self.email = email
        self.label = (dict["label"] as? String) ?? ""
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.receivedCount = max(0, TeamReadStatus.intValue(dict["received_count"]) ?? 0)
        self.lastReceivedAt = TeamReadStatus.intValue(dict["last_received_at"])
    }
}

/// Scheduled page change watcher for a non-feed web page (GET /team/watchers, POST /team/watchers/{save,delete,check}).
struct TeamPageWatcher: Equatable, Identifiable {
    let id: Int
    let name: String
    let url: String
    let cssSelector: String
    let folderId: Int?
    let folderTitle: String?
    let feedId: Int?
    let checkIntervalMinutes: Int
    let minChangeChars: Int
    let enabled: Bool
    let hasBaseline: Bool
    let changeCount: Int
    let lastCheckedAt: Int?
    let lastChangedAt: Int?
    let lastError: String

    init(id: Int, name: String, url: String, cssSelector: String = "", folderId: Int? = nil,
         folderTitle: String? = nil, feedId: Int? = nil, checkIntervalMinutes: Int = 360,
         minChangeChars: Int = 20, enabled: Bool = true, hasBaseline: Bool = false,
         changeCount: Int = 0, lastCheckedAt: Int? = nil, lastChangedAt: Int? = nil, lastError: String = "") {
        self.id = id
        self.name = name
        self.url = url
        self.cssSelector = cssSelector
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.feedId = feedId
        self.checkIntervalMinutes = checkIntervalMinutes
        self.minChangeChars = minChangeChars
        self.enabled = enabled
        self.hasBaseline = hasBaseline
        self.changeCount = changeCount
        self.lastCheckedAt = lastCheckedAt
        self.lastChangedAt = lastChangedAt
        self.lastError = lastError
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = dict["name"] as? String,
              let url = dict["url"] as? String else { return nil }
        self.id = id
        self.name = name
        self.url = url
        self.cssSelector = (dict["css_selector"] as? String) ?? ""
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.feedId = TeamReadStatus.intValue(dict["feed_id"])
        let interval = TeamReadStatus.intValue(dict["check_interval_minutes"]) ?? TeamWatcherInterval.sixHours.rawValue
        self.checkIntervalMinutes = TeamSourceRules.isValidWatcherInterval(interval) ? interval : TeamWatcherInterval.sixHours.rawValue
        self.minChangeChars = max(0, min(TeamSourceRules.maxWatcherMinChangeChars, TeamReadStatus.intValue(dict["min_change_chars"]) ?? 20))
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.hasBaseline = (dict["has_baseline"] as? NSNumber)?.boolValue == true
        self.changeCount = max(0, TeamReadStatus.intValue(dict["change_count"]) ?? 0)
        self.lastCheckedAt = TeamReadStatus.intValue(dict["last_checked_at"])
        self.lastChangedAt = TeamReadStatus.intValue(dict["last_changed_at"])
        self.lastError = (dict["last_error"] as? String) ?? ""
    }
}

/// Editable draft for creating or editing a TeamPageWatcher.
struct TeamPageWatcherDraft: Equatable {
    var watcherId: Int? = nil
    var name: String = ""
    var url: String = ""
    var cssSelector: String = ""
    var folderId: Int? = nil
    var checkIntervalMinutes: Int = TeamWatcherInterval.sixHours.rawValue
    var minChangeChars: Int = 20
    var enabled: Bool = true

    init() {}

    init(watcher: TeamPageWatcher) {
        self.watcherId = watcher.id
        self.name = watcher.name
        self.url = watcher.url
        self.cssSelector = watcher.cssSelector
        self.folderId = watcher.folderId
        self.checkIntervalMinutes = watcher.checkIntervalMinutes
        self.minChangeChars = watcher.minChangeChars
        self.enabled = watcher.enabled
    }
}

/// Outcome returned by POST /team/watchers/check.
struct TeamPageWatcherCheckResult: Equatable {
    let checked: Bool
    let changed: Bool
    let baselineSet: Bool
    let storyHash: String?
    let error: String

    init(checked: Bool, changed: Bool, baselineSet: Bool, storyHash: String? = nil, error: String = "") {
        self.checked = checked
        self.changed = changed
        self.baselineSet = baselineSet
        self.storyHash = storyHash
        self.error = error
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        self.checked = (dict["checked"] as? NSNumber)?.boolValue == true
        self.changed = (dict["changed"] as? NSNumber)?.boolValue == true
        self.baselineSet = (dict["baseline_set"] as? NSNumber)?.boolValue == true
        self.storyHash = (dict["story_hash"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.error = (dict["error"] as? String) ?? ""
    }
}

/// Shared Web Feed inside one or more team folders (GET /team/watchers, GET /team/webfeeds, POST /team/webfeeds/share).
struct TeamWebFeed: Equatable, Identifiable {
    let feedId: Int
    let title: String
    let url: String
    let feedAddress: String
    let markUnreadOnChange: Bool
    let stalenessDays: Int
    let folders: [TeamSourceFolderRef]

    var id: Int { feedId }

    init(feedId: Int, title: String, url: String, feedAddress: String = "",
         markUnreadOnChange: Bool = false, stalenessDays: Int = 30, folders: [TeamSourceFolderRef] = []) {
        self.feedId = feedId
        self.title = title
        self.url = url
        self.feedAddress = feedAddress
        self.markUnreadOnChange = markUnreadOnChange
        self.stalenessDays = stalenessDays
        self.folders = folders
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let feedId = TeamReadStatus.intValue(dict["feed_id"]) else { return nil }
        self.feedId = feedId
        let url = (dict["url"] as? String) ?? ""
        self.url = url
        self.title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? url
        self.feedAddress = (dict["feed_address"] as? String) ?? "webfeed:\(url)"
        self.markUnreadOnChange = (dict["mark_unread_on_change"] as? NSNumber)?.boolValue == true
        self.stalenessDays = max(1, TeamReadStatus.intValue(dict["staleness_days"]) ?? 30)
        self.folders = (dict["folders"] as? [Any] ?? []).compactMap(TeamSourceFolderRef.init(json:))
    }
}

/// One curated site inside a TeamStarterPack.
struct TeamStarterPackSite: Equatable, Identifiable {
    let title: String
    let url: String
    let description: String
    let sourceKind: TeamSourceKind

    var id: String { url }

    init(title: String, url: String, description: String = "", sourceKind: TeamSourceKind = .rss) {
        self.title = title
        self.url = url
        self.description = description
        self.sourceKind = sourceKind
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let url = dict["url"] as? String, !url.isEmpty else { return nil }
        let title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? url
        self.title = title
        self.url = url
        self.description = (dict["description"] as? String) ?? ""
        if let rawKind = dict["source_kind"] as? String, let parsed = TeamSourceKind(rawValue: rawKind.lowercased()) {
            self.sourceKind = parsed
        } else {
            self.sourceKind = TeamSourceRules.detectSourceKind(feedAddress: url, feedTitle: title)
        }
    }
}

/// Curated starter folder pack by field (GET /team/starter_folders).
struct TeamStarterPack: Equatable, Identifiable {
    let slug: String
    let title: String
    let description: String
    let category: String
    let siteCount: Int
    let sites: [TeamStarterPackSite]

    var id: String { slug }

    init(slug: String, title: String, description: String = "", category: String = "",
         siteCount: Int? = nil, sites: [TeamStarterPackSite] = []) {
        self.slug = slug
        self.title = title
        self.description = description
        self.category = category
        self.sites = sites
        self.siteCount = siteCount ?? sites.count
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let slug = dict["slug"] as? String, !slug.isEmpty,
              let title = dict["title"] as? String, !title.isEmpty else { return nil }
        self.slug = slug
        self.title = title
        self.description = (dict["description"] as? String) ?? ""
        self.category = (dict["category"] as? String) ?? ""
        let parsedSites = (dict["sites"] as? [Any] ?? []).compactMap(TeamStarterPackSite.init(json:))
        self.sites = parsedSites
        self.siteCount = TeamReadStatus.intValue(dict["site_count"]) ?? parsedSites.count
    }
}

/// Confirmation payload from POST /team/starter_folders/install.
struct TeamStarterInstallResult: Equatable {
    let packSlug: String
    let folderId: Int?
    let folderTitle: String
    let addedCount: Int

    init(packSlug: String, folderId: Int?, folderTitle: String, addedCount: Int) {
        self.packSlug = packSlug
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.addedCount = addedCount
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let packSlug = dict["pack_slug"] as? String, !packSlug.isEmpty else { return nil }
        self.packSlug = packSlug
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String) ?? packSlug
        self.addedCount = max(0, TeamReadStatus.intValue(dict["added_count"]) ?? 0)
    }
}

/// One Discover-powered site suggestion for a specific team folder (GET /team/folders/suggestions).
struct TeamFolderSuggestion: Equatable, Identifiable {
    let title: String
    let url: String
    let description: String
    let category: String
    let sourceKind: TeamSourceKind
    let reason: String

    var id: String { url }

    init(title: String, url: String, description: String = "", category: String = "",
         sourceKind: TeamSourceKind = .rss, reason: String = "") {
        self.title = title
        self.url = url
        self.description = description
        self.category = category
        self.sourceKind = sourceKind
        self.reason = reason
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let url = dict["url"] as? String, !url.isEmpty else { return nil }
        let title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? url
        self.title = title
        self.url = url
        self.description = (dict["description"] as? String) ?? ""
        self.category = (dict["category"] as? String) ?? ""
        if let rawKind = dict["source_kind"] as? String, let parsed = TeamSourceKind(rawValue: rawKind.lowercased()) {
            self.sourceKind = parsed
        } else {
            self.sourceKind = TeamSourceRules.detectSourceKind(feedAddress: url, feedTitle: title)
        }
        self.reason = (dict["reason"] as? String) ?? ""
    }
}

/// Response wrapper for GET /team/folders/suggestions.
struct TeamFolderSuggestionsResult: Equatable {
    let folderId: Int
    let folderTitle: String
    let suggestions: [TeamFolderSuggestion]

    init(folderId: Int, folderTitle: String, suggestions: [TeamFolderSuggestion] = []) {
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.suggestions = suggestions
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let folderId = TeamReadStatus.intValue(dict["folder_id"]) else { return nil }
        self.folderId = folderId
        self.folderTitle = (dict["folder_title"] as? String) ?? ""
        self.suggestions = (dict["suggestions"] as? [Any] ?? []).compactMap(TeamFolderSuggestion.init(json:))
    }
}

/// One timestamped segment inside a podcast/video transcript.
struct TeamTranscriptSegment: Equatable, Identifiable {
    let start: Double
    let text: String

    var id: String { "\(start):\(text.prefix(24))" }
    var timestampLabel: String { TeamSourceRules.formatTimestamp(start) }

    init(start: Double, text: String) {
        self.start = max(0, start)
        self.text = text
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let text = (dict["text"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
              !text.isEmpty else { return nil }
        self.start = max(0, (dict["start"] as? NSNumber)?.doubleValue ?? 0)
        self.text = text
    }
}

/// One searchable podcast/video transcript match (GET /team/transcripts/search, POST /team/transcripts/transcribe).
struct TeamTranscriptHit: Equatable, Identifiable {
    let id: Int
    let feedId: Int
    let feedTitle: String
    let storyHash: String
    let storyTitle: String
    let storyPermalink: String
    let mediaKind: TeamTranscriptMediaKind
    let mediaUrl: String
    let transcriptText: String
    let segments: [TeamTranscriptSegment]
    let durationSeconds: Int
    let durationLabel: String
    let model: String
    let snippet: String
    let matchedStart: Double?
    let matchedTimestamp: String?
    let createdAt: Int?

    init(id: Int, feedId: Int, feedTitle: String = "", storyHash: String, storyTitle: String,
         storyPermalink: String = "", mediaKind: TeamTranscriptMediaKind = .podcast, mediaUrl: String = "",
         transcriptText: String = "", segments: [TeamTranscriptSegment] = [], durationSeconds: Int = 0,
         durationLabel: String? = nil, model: String = "", snippet: String = "",
         matchedStart: Double? = nil, matchedTimestamp: String? = nil, createdAt: Int? = nil) {
        self.id = id
        self.feedId = feedId
        self.feedTitle = feedTitle
        self.storyHash = storyHash
        self.storyTitle = storyTitle
        self.storyPermalink = storyPermalink
        self.mediaKind = mediaKind
        self.mediaUrl = mediaUrl
        self.transcriptText = transcriptText
        self.segments = segments
        self.durationSeconds = max(0, durationSeconds)
        self.durationLabel = durationLabel ?? TeamSourceRules.formatTimestamp(max(0, durationSeconds))
        self.model = model
        self.snippet = snippet
        self.matchedStart = matchedStart
        self.matchedTimestamp = matchedTimestamp ?? matchedStart.map(TeamSourceRules.formatTimestamp)
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let storyHash = dict["story_hash"] as? String, !storyHash.isEmpty else { return nil }
        self.id = id
        self.feedId = TeamReadStatus.intValue(dict["feed_id"]) ?? 0
        self.feedTitle = (dict["feed_title"] as? String) ?? ""
        self.storyHash = storyHash
        self.storyTitle = (dict["story_title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? storyHash
        self.storyPermalink = (dict["story_permalink"] as? String) ?? ""
        let kindRaw = ((dict["media_kind"] as? String) ?? "podcast").lowercased()
        self.mediaKind = TeamTranscriptMediaKind(rawValue: kindRaw) ?? .podcast
        self.mediaUrl = (dict["media_url"] as? String) ?? ""
        self.transcriptText = (dict["transcript_text"] as? String) ?? ""
        self.segments = (dict["segments"] as? [Any] ?? []).compactMap(TeamTranscriptSegment.init(json:))
        let dur = max(0, TeamReadStatus.intValue(dict["duration_seconds"]) ?? 0)
        self.durationSeconds = dur
        let rawDurLabel = (dict["duration_label"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.durationLabel = rawDurLabel ?? TeamSourceRules.formatTimestamp(dur)
        self.model = (dict["model"] as? String) ?? ""
        self.snippet = (dict["snippet"] as? String) ?? String(self.transcriptText.prefix(220))
        let start = (dict["matched_start"] as? NSNumber)?.doubleValue
        self.matchedStart = start
        let rawTs = (dict["matched_timestamp"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.matchedTimestamp = rawTs ?? start.map(TeamSourceRules.formatTimestamp)
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Result summary for Google Alerts bulk import or Team Folder OPML import.
struct TeamImportSummary: Equatable {
    enum Kind: String, Equatable {
        case googleAlerts = "google_alerts"
        case opml = "opml"
    }

    let kind: Kind
    let folderId: Int?
    let foldersCreated: Int
    let addedCount: Int
    let existingCount: Int
    let invalidCount: Int
    let invalidUrls: [String]

    init(kind: Kind, folderId: Int? = nil, foldersCreated: Int = 0, addedCount: Int = 0,
         existingCount: Int = 0, invalidCount: Int = 0, invalidUrls: [String] = []) {
        self.kind = kind
        self.folderId = folderId
        self.foldersCreated = max(0, foldersCreated)
        self.addedCount = max(0, addedCount)
        self.existingCount = max(0, existingCount)
        self.invalidCount = max(0, invalidCount)
        self.invalidUrls = invalidUrls
    }

    init?(googleAlertsJSON json: Any?) {
        guard let dict = json as? [String: Any],
              dict["added_count"] != nil || dict["existing_count"] != nil else { return nil }
        self.kind = .googleAlerts
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.foldersCreated = 0
        self.addedCount = max(0, TeamReadStatus.intValue(dict["added_count"]) ?? 0)
        self.existingCount = max(0, TeamReadStatus.intValue(dict["existing_count"]) ?? 0)
        self.invalidCount = max(0, TeamReadStatus.intValue(dict["invalid_count"]) ?? 0)
        self.invalidUrls = (dict["invalid"] as? [Any] ?? []).compactMap { $0 as? String }
    }

    init?(opmlJSON json: Any?) {
        guard let dict = json as? [String: Any],
              dict["feeds_added"] != nil || dict["folders_created"] != nil else { return nil }
        self.kind = .opml
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.foldersCreated = max(0, TeamReadStatus.intValue(dict["folders_created"]) ?? 0)
        self.addedCount = max(0, TeamReadStatus.intValue(dict["feeds_added"]) ?? 0)
        self.existingCount = max(0, TeamReadStatus.intValue(dict["feeds_existing"]) ?? 0)
        self.invalidCount = max(0, TeamReadStatus.intValue(dict["errors"]) ?? 0)
        self.invalidUrls = []
    }

    init?(json: Any?, kind: Kind? = nil) {
        if let kind {
            switch kind {
            case .googleAlerts: self.init(googleAlertsJSON: json)
            case .opml: self.init(opmlJSON: json)
            }
            return
        }
        if let parsed = TeamImportSummary(opmlJSON: json) {
            self = parsed
        } else if let parsed = TeamImportSummary(googleAlertsJSON: json) {
            self = parsed
        } else {
            return nil
        }
    }
}

/// Added media source returned by POST /team/sources/add_media.
struct TeamMediaSourceResult: Equatable {
    let feedId: Int
    let feedAddress: String
    let title: String
    let sourceKind: TeamSourceKind
    let folderId: Int?

    init(feedId: Int, feedAddress: String, title: String, sourceKind: TeamSourceKind, folderId: Int? = nil) {
        self.feedId = feedId
        self.feedAddress = feedAddress
        self.title = title
        self.sourceKind = sourceKind
        self.folderId = folderId
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let feedId = TeamReadStatus.intValue(dict["feed_id"]),
              let feedAddress = dict["feed_address"] as? String, !feedAddress.isEmpty else { return nil }
        self.feedId = feedId
        self.feedAddress = feedAddress
        let title = (dict["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? feedAddress
        self.title = title
        if let rawKind = dict["source_kind"] as? String, let parsed = TeamSourceKind(rawValue: rawKind.lowercased()) {
            self.sourceKind = parsed
        } else {
            self.sourceKind = TeamSourceRules.detectSourceKind(feedAddress: feedAddress, feedTitle: title)
        }
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
    }
}

/// Client-side preview produced by TeamSourceRules.classifySourcePreview.
struct TeamClassifiedSource: Equatable {
    let normalizedUrl: String
    let kind: TeamSourceKind
    let defaultTitle: String
}

/// One extracted Google Alerts entry in TeamSourceRules.extractGoogleAlertsPreview.
struct TeamGoogleAlertEntry: Equatable {
    let url: String
    let label: String
}

/// Client-side preview of pasted Google Alerts RSS URLs or OPML XML.
struct TeamGoogleAlertPreview: Equatable {
    let valid: [TeamGoogleAlertEntry]
    let invalid: [String]
}

// MARK: - Pure Rules, Classifiers, Validators, Formatting & Request Builders

enum TeamSourceRules {
    static let allowedWatcherIntervals: [Int] = TeamWatcherInterval.allCases.map(\.rawValue)
    static let maxWatcherNameLength = 160
    static let maxWatcherUrlLength = 764
    static let maxWatcherSelectorLength = 255
    static let maxWatcherMinChangeChars = 5000
    static let maxTitleLength = 200
    static let maxDescriptionLength = 500
    static let maxCategoryLength = 80
    static let maxNoteLength = 1000
    static let maxNewsletterLabelLength = 120

    private static let redditShortRegex = try? NSRegularExpression(
        pattern: "^/?r/([A-Za-z0-9_]{2,40})/?$",
        options: [.caseInsensitive]
    )
    private static let redditUrlRegex = try? NSRegularExpression(
        pattern: "^https?://(?:www\\.|old\\.|new\\.|np\\.)?reddit\\.com/r/([A-Za-z0-9_]{2,40})(?:/(?:hot|new|top|rising))?/?(?:\\.rss)?$",
        options: [.caseInsensitive]
    )
    private static let youtubeChannelRegex = try? NSRegularExpression(
        pattern: "^https?://(?:www\\.|m\\.)?youtube\\.com/channel/(UC[A-Za-z0-9_-]{10,40})",
        options: [.caseInsensitive]
    )
    private static let youtubePlaylistRegex = try? NSRegularExpression(
        pattern: "^https?://(?:www\\.|m\\.)?youtube\\.com/(?:playlist|watch)\\?.*list=([A-Za-z0-9_-]{8,64})",
        options: [.caseInsensitive]
    )
    private static let youtubeHandleRegex = try? NSRegularExpression(
        pattern: "^https?://(?:www\\.|m\\.)?youtube\\.com/@([A-Za-z0-9._-]{2,60})",
        options: [.caseInsensitive]
    )
    private static let applePodcastRegex = try? NSRegularExpression(
        pattern: "^https?://podcasts\\.apple\\.com/.+/id(\\d+)",
        options: [.caseInsensitive]
    )
    private static let googleAlertsHostRegex = try? NSRegularExpression(
        pattern: "^(?:www\\.)?google\\.[a-z.]{2,12}$",
        options: [.caseInsensitive]
    )
    private static let inlineUrlRegex = try? NSRegularExpression(
        pattern: "https?://[^\\s<>\"']+",
        options: [.caseInsensitive]
    )
    private static let outlineTagRegex = try? NSRegularExpression(
        pattern: "<outline\\b([^>]*)/?>",
        options: [.caseInsensitive]
    )
    private static let xmlAttrRegex = try? NSRegularExpression(
        pattern: "([A-Za-z_][A-Za-z0-9_:-]*)\\s*=\\s*\"([^\"]*)\""
    )

    private static let podcastHostTokens = [
        "podcasts.apple.com",
        "feeds.transistor.fm",
        "feeds.simplecast.com",
        "feeds.megaphone.fm",
        "anchor.fm/s/",
        "feeds.buzzsprout.com",
        "feeds.captivate.fm",
        "feeds.libsyn.com",
        "feeds.fireside.fm",
        "feeds.acast.com",
        "feeds.podbean.com",
        "podcast",
    ]

    // MARK: Labels, Icons & Privacy Notes

    static func sourceKindLabel(_ kind: TeamSourceKind) -> String {
        switch kind {
        case .rss: return NBLocalization.text("RSS")
        case .reddit: return NBLocalization.text("Reddit")
        case .youtube: return NBLocalization.text("YouTube")
        case .podcast: return NBLocalization.text("Podcast")
        case .newsletter: return NBLocalization.text("Newsletter")
        case .webfeed: return NBLocalization.text("Web Feed")
        case .pageWatcher: return NBLocalization.text("Page Watcher")
        }
    }

    static func sourceKindSymbol(_ kind: TeamSourceKind) -> String {
        switch kind {
        case .rss: return "dot.radiowaves.up.forward"
        case .reddit: return "bubble.left.and.bubble.right.fill"
        case .youtube: return "play.rectangle.fill"
        case .podcast: return "waveform"
        case .newsletter: return "envelope.fill"
        case .webfeed: return "globe"
        case .pageWatcher: return "eye.fill"
        }
    }

    static func suggestionStatusLabel(_ status: TeamSuggestionStatus) -> String {
        switch status {
        case .pending: return NBLocalization.text("Pending")
        case .approved: return NBLocalization.text("Approved")
        case .dismissed: return NBLocalization.text("Dismissed")
        }
    }

    static func mediaKindLabel(_ kind: TeamTranscriptMediaKind) -> String {
        switch kind {
        case .podcast: return NBLocalization.text("Podcast")
        case .video: return NBLocalization.text("Video")
        }
    }

    static var libraryPrivacyNote: String {
        NBLocalization.text("The team library shows sites in team folders plus sites teammates submit here. Private personal feeds never appear in the library or team OPML exports.")
    }

    static var newsletterPrivacyNote: String {
        NBLocalization.text("Newsletters sent to a team address land directly in the target team folder and never touch personal folders. Rotating an address stops delivery to the old one immediately.")
    }

    static var opmlExportPrivacyNote: String {
        NBLocalization.text("Team OPML exports include only visible team folders and sites. Personal subscriptions are never included.")
    }

    // MARK: Source Classification (Reddit, YouTube, Podcast, RSS)

    /// Mirrors apps/team/media_sources.py detect_source_kind.
    static func detectSourceKind(feedAddress: String, feedTitle: String = "") -> TeamSourceKind {
        let addr = feedAddress.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if addr.hasPrefix("newsletter:") { return .newsletter }
        if addr.hasPrefix("webfeed:") { return .webfeed }
        if addr.hasPrefix("pagewatch:") { return .pageWatcher }
        if addr.contains("reddit.com/r/") || addr.hasPrefix("r/") || addr.hasPrefix("/r/") { return .reddit }
        if addr.contains("youtube.com/") || addr.contains("youtu.be/") { return .youtube }
        if podcastHostTokens.contains(where: { addr.contains($0) }) { return .podcast }
        if feedTitle.lowercased().contains("podcast") { return .podcast }
        return .rss
    }

    /// Mirrors apps/team/media_sources.py classify_and_normalize_source for instant client-side preview.
    static func classifySourcePreview(_ rawUrl: String) -> TeamClassifiedSource? {
        let initial = rawUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !initial.isEmpty else { return nil }

        if let sub = firstCapture(redditShortRegex, in: initial) {
            return TeamClassifiedSource(
                normalizedUrl: "https://www.reddit.com/r/\(sub)/.rss",
                kind: .reddit,
                defaultTitle: "r/\(sub)"
            )
        }

        let lower = initial.lowercased()
        if lower.contains("://") && !lower.hasPrefix("http://") && !lower.hasPrefix("https://") {
            return nil
        }
        if lower.hasPrefix("javascript:") || lower.hasPrefix("data:") || lower.hasPrefix("file:") {
            return nil
        }

        let normalized = (lower.hasPrefix("http://") || lower.hasPrefix("https://")) ? initial : "https://\(initial)"

        if let sub = firstCapture(redditUrlRegex, in: normalized) {
            return TeamClassifiedSource(
                normalizedUrl: "https://www.reddit.com/r/\(sub)/.rss",
                kind: .reddit,
                defaultTitle: "r/\(sub)"
            )
        }
        if let channelId = firstCapture(youtubeChannelRegex, in: normalized) {
            return TeamClassifiedSource(
                normalizedUrl: "https://www.youtube.com/feeds/videos.xml?channel_id=\(channelId)",
                kind: .youtube,
                defaultTitle: "YouTube (\(channelId))"
            )
        }
        if let playlistId = firstCapture(youtubePlaylistRegex, in: normalized) {
            return TeamClassifiedSource(
                normalizedUrl: "https://www.youtube.com/feeds/videos.xml?playlist_id=\(playlistId)",
                kind: .youtube,
                defaultTitle: "YouTube Playlist"
            )
        }
        if let handle = firstCapture(youtubeHandleRegex, in: normalized) {
            return TeamClassifiedSource(
                normalizedUrl: "https://www.youtube.com/@\(handle)",
                kind: .youtube,
                defaultTitle: "@\(handle)"
            )
        }
        if let podcastId = firstCapture(applePodcastRegex, in: normalized) {
            return TeamClassifiedSource(
                normalizedUrl: normalized,
                kind: .podcast,
                defaultTitle: "Podcast #\(podcastId)"
            )
        }

        guard isSafePublicHTTPURL(normalized), let host = URL(string: normalized)?.host else {
            return nil
        }
        let kind = detectSourceKind(feedAddress: normalized)
        let title = host.hasPrefix("www.") ? String(host.dropFirst(4)) : host
        return TeamClassifiedSource(normalizedUrl: normalized, kind: kind, defaultTitle: title)
    }

    /// Client-side public http/https check blocking loopback/link-local/private IPv4 literals.
    static func isSafePublicHTTPURL(_ raw: String) -> Bool {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed),
              let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = url.host?.lowercased(), !host.isEmpty else {
            return false
        }
        if host == "localhost" || host.hasSuffix(".local") || host.hasSuffix(".internal") || host == "::1" {
            return false
        }
        let octets = host.split(separator: ".").compactMap { Int($0) }
        if octets.count == 4, octets.allSatisfy({ (0...255).contains($0) }) {
            let (a, b) = (octets[0], octets[1])
            if a == 0 || a == 10 || a == 127 { return false }
            if a == 169 && b == 254 { return false }
            if a == 172 && (16...31).contains(b) { return false }
            if a == 192 && b == 168 { return false }
        }
        return host.contains(".")
    }

    // MARK: Watcher Intervals & Validation

    static func isValidWatcherInterval(_ minutes: Int) -> Bool {
        allowedWatcherIntervals.contains(minutes)
    }

    static func watcherIntervalLabel(_ minutes: Int) -> String {
        switch minutes {
        case TeamWatcherInterval.hourly.rawValue: return NBLocalization.text("Hourly")
        case TeamWatcherInterval.sixHours.rawValue: return NBLocalization.text("Every 6 hours")
        case TeamWatcherInterval.daily.rawValue: return NBLocalization.text("Daily")
        case TeamWatcherInterval.weekly.rawValue: return NBLocalization.text("Weekly")
        default: return String(format: NBLocalization.text("Every %d minutes"), minutes)
        }
    }

    /// Validate a TeamPageWatcherDraft before POST /team/watchers/save.
    static func validateWatcher(draft: TeamPageWatcherDraft) -> String? {
        let name = draft.name.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty {
            return NBLocalization.text("Give this page watcher a name.")
        }
        if name.count > maxWatcherNameLength {
            return NBLocalization.text("Watcher names can be up to 160 characters.")
        }
        let rawUrl = draft.url.trimmingCharacters(in: .whitespacesAndNewlines)
        if rawUrl.isEmpty {
            return NBLocalization.text("Enter the web page URL to watch.")
        }
        let lower = rawUrl.lowercased()
        let fullUrl = (lower.hasPrefix("http://") || lower.hasPrefix("https://")) ? rawUrl : "https://\(rawUrl)"
        if fullUrl.count > maxWatcherUrlLength || !isSafePublicHTTPURL(fullUrl) {
            return NBLocalization.text("Enter a valid public http or https page URL.")
        }
        let selector = draft.cssSelector.trimmingCharacters(in: .whitespacesAndNewlines)
        if selector.count > maxWatcherSelectorLength {
            return NBLocalization.text("CSS selectors can be up to 255 characters.")
        }
        if !isValidWatcherInterval(draft.checkIntervalMinutes) {
            return NBLocalization.text("Choose Hourly, Every 6 hours, Daily, or Weekly.")
        }
        if !(0...maxWatcherMinChangeChars).contains(draft.minChangeChars) {
            return NBLocalization.text("Minimum change characters must be between 0 and 5,000.")
        }
        return nil
    }

    // MARK: Google Alerts & OPML Helpers

    /// Mirrors apps/team/imports.py _is_google_alerts_url.
    static func isGoogleAlertsURL(_ raw: String) -> Bool {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: trimmed),
              let scheme = url.scheme?.lowercased(),
              scheme == "http" || scheme == "https",
              let host = url.host?.lowercased(), !host.isEmpty,
              let googleAlertsHostRegex else {
            return false
        }
        let range = NSRange(host.startIndex..<host.endIndex, in: host)
        guard googleAlertsHostRegex.firstMatch(in: host, range: range) != nil else { return false }
        return url.path.hasPrefix("/alerts/feeds/")
    }

    /// Mirrors apps/team/imports.py _extract_google_alert_entries for live client preview.
    static func extractGoogleAlertsPreview(_ rawInput: String) -> TeamGoogleAlertPreview {
        let trimmed = rawInput.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return TeamGoogleAlertPreview(valid: [], invalid: []) }

        var rawEntries: [(url: String, label: String)] = []
        if trimmed.hasPrefix("<") && trimmed.lowercased().contains("<opml") {
            let upper = trimmed.uppercased()
            if upper.contains("<!DOCTYPE") || upper.contains("<!ENTITY") {
                return TeamGoogleAlertPreview(valid: [], invalid: [NBLocalization.text("Unsafe XML declaration")])
            }
            if let outlineTagRegex {
                let ns = trimmed as NSString
                let matches = outlineTagRegex.matches(in: trimmed, range: NSRange(location: 0, length: ns.length))
                for match in matches where match.numberOfRanges >= 2 {
                    let attrsText = ns.substring(with: match.range(at: 1))
                    let attrs = parseXMLAttributes(attrsText)
                    let xmlUrl = (attrs["xmlurl"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    let title = (attrs["title"] ?? attrs["text"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                    if !xmlUrl.isEmpty {
                        rawEntries.append((xmlUrl, title))
                    }
                }
            }
        } else {
            let pieces = trimmed.components(separatedBy: CharacterSet(charactersIn: ",\r\n"))
            for piece in pieces {
                let part = piece.trimmingCharacters(in: .whitespacesAndNewlines)
                if part.isEmpty { continue }
                if let inlineUrlRegex,
                   let match = inlineUrlRegex.firstMatch(in: part, range: NSRange(part.startIndex..<part.endIndex, in: part)),
                   let urlRange = Range(match.range, in: part) {
                    let foundUrl = String(part[urlRange]).trimmingCharacters(in: CharacterSet(charactersIn: ").;,"))
                    let label = String(part[..<urlRange.lowerBound]).trimmingCharacters(in: CharacterSet(charactersIn: " -:\t"))
                    rawEntries.append((foundUrl, label))
                } else {
                    rawEntries.append((part, ""))
                }
            }
        }

        var seen: Set<String> = []
        var valid: [TeamGoogleAlertEntry] = []
        var invalid: [String] = []
        for entry in rawEntries {
            guard seen.insert(entry.url).inserted else { continue }
            if isGoogleAlertsURL(entry.url) {
                valid.append(TeamGoogleAlertEntry(url: entry.url, label: entry.label))
            } else {
                invalid.append(entry.url)
            }
        }
        return TeamGoogleAlertPreview(valid: valid, invalid: invalid)
    }

    /// Client-side OPML validation (matches apps/team/imports.py _safe_parse_xml XXE guard).
    static func validateOPML(_ rawXml: String) -> String? {
        let trimmed = rawXml.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            return NBLocalization.text("Paste an OPML 2.0 XML document to import.")
        }
        let upper = trimmed.uppercased()
        if upper.contains("<!DOCTYPE") || upper.contains("<!ENTITY") {
            return NBLocalization.text("That file doesn't look like a valid OPML document.")
        }
        let lower = trimmed.lowercased()
        if !lower.contains("<opml") || !lower.contains("<body") {
            return NBLocalization.text("That file doesn't look like a valid OPML document.")
        }
        return nil
    }

    /// Relative export path for GET /team/opml/export?team_id=<id>[&folder_id=<fid>].
    static func opmlExportPath(teamId: Int, folderId: Int? = nil) -> String {
        if let folderId {
            return "/team/opml/export?team_id=\(teamId)&folder_id=\(folderId)"
        }
        return "/team/opml/export?team_id=\(teamId)"
    }

    /// Absolute OPML export URL given a server base URL.
    static func opmlExportURL(baseURL: String, teamId: Int, folderId: Int? = nil) -> URL? {
        let trimmed = baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let cleanBase = trimmed.hasSuffix("/") ? String(trimmed.dropLast()) : trimmed
        return URL(string: cleanBase + opmlExportPath(teamId: teamId, folderId: folderId))
    }

    /// Concise summary line shown after Google Alerts or OPML import completes.
    static func importSummaryLine(_ summary: TeamImportSummary) -> String {
        switch summary.kind {
        case .googleAlerts:
            return String(
                format: NBLocalization.text("Imported %1$d alerts (%2$d already in folder, %3$d skipped)."),
                summary.addedCount,
                summary.existingCount,
                summary.invalidCount
            )
        case .opml:
            return String(
                format: NBLocalization.text("Imported %1$d sites across %2$d new folders (%3$d already in folder, %4$d errors)."),
                summary.addedCount,
                summary.foldersCreated,
                summary.existingCount,
                summary.invalidCount
            )
        }
    }

    // MARK: Timestamp Formatting

    /// Mirrors apps/team/media_sources.py format_timestamp ("02:14" or "1:05:09").
    static func formatTimestamp(_ seconds: Int) -> String {
        let total = max(0, seconds)
        let hours = total / 3600
        let mins = (total % 3600) / 60
        let secs = total % 60
        if hours > 0 {
            return String(format: "%d:%02d:%02d", hours, mins, secs)
        }
        return String(format: "%02d:%02d", mins, secs)
    }

    static func formatTimestamp(_ seconds: Double) -> String {
        formatTimestamp(Int(max(0, seconds)))
    }

    // MARK: Request Builders (All Step 21 Endpoints)

    static func libraryListRequest(teamId: Int, query: String = "", category: String = "",
                                   status: String = "all") -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        if !q.isEmpty { params["q"] = q }
        let cat = category.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cat.isEmpty { params["category"] = cat }
        let st = status.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !st.isEmpty && st != "all" { params["status"] = st }
        return TeamMenuRequest(path: "/team/library", parameters: params)
    }

    static func librarySubmitRequest(teamId: Int, url: String, title: String = "",
                                     description: String = "", category: String = "") -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/library/submit", parameters: [
            "team_id": String(teamId),
            "url": url.trimmingCharacters(in: .whitespacesAndNewlines),
            "title": title.trimmingCharacters(in: .whitespacesAndNewlines),
            "description": description.trimmingCharacters(in: .whitespacesAndNewlines),
            "category": category.trimmingCharacters(in: .whitespacesAndNewlines),
        ])
    }

    static func libraryRemoveRequest(teamId: Int, entryId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/library/remove", parameters: [
            "team_id": String(teamId),
            "entry_id": String(entryId),
        ])
    }

    static func libraryAddToFolderRequest(teamId: Int, folderId: Int?, entryId: Int? = nil,
                                          feedId: Int? = nil, feedAddress: String = "") -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let folderId { params["folder_id"] = String(folderId) }
        if let entryId { params["entry_id"] = String(entryId) }
        if let feedId { params["feed_id"] = String(feedId) }
        let addr = feedAddress.trimmingCharacters(in: .whitespacesAndNewlines)
        if !addr.isEmpty { params["feed_address"] = addr }
        return TeamMenuRequest(path: "/team/library/add_to_folder", parameters: params)
    }

    static func suggestionsListRequest(teamId: Int, status: String = "all") -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        let st = status.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !st.isEmpty && st != "all" { params["status"] = st }
        return TeamMenuRequest(path: "/team/suggestions", parameters: params)
    }

    static func suggestionCreateRequest(teamId: Int, url: String, folderId: Int? = nil,
                                        title: String = "", note: String = "") -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "url": url.trimmingCharacters(in: .whitespacesAndNewlines),
            "title": title.trimmingCharacters(in: .whitespacesAndNewlines),
            "note": note.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/suggestions/create", parameters: params)
    }

    static func suggestionResolveRequest(teamId: Int, suggestionId: Int, decision: TeamSuggestionDecision,
                                         folderId: Int? = nil) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "suggestion_id": String(suggestionId),
            "decision": decision.rawValue,
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/suggestions/resolve", parameters: params)
    }

    static func newslettersListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/newsletters", parameters: ["team_id": String(teamId)])
    }

    static func newsletterSaveRequest(teamId: Int, folderId: Int? = nil, defaultFolderId: Int? = nil,
                                      label: String? = nil, enabled: Bool = true) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "enabled": enabled ? "1" : "0",
        ]
        if let folderId {
            params["folder_id"] = String(folderId)
        } else if let defaultFolderId {
            params["default_folder_id"] = String(defaultFolderId)
        }
        if let label {
            params["label"] = label.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return TeamMenuRequest(path: "/team/newsletters/save", parameters: params)
    }

    static func newsletterRotateRequest(teamId: Int, addressId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/newsletters/rotate", parameters: [
            "team_id": String(teamId),
            "address_id": String(addressId),
        ])
    }

    static func newsletterDeleteRequest(teamId: Int, addressId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/newsletters/delete", parameters: [
            "team_id": String(teamId),
            "address_id": String(addressId),
        ])
    }

    static func watchersListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/watchers", parameters: ["team_id": String(teamId)])
    }

    static func watcherSaveRequest(teamId: Int, draft: TeamPageWatcherDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": draft.name.trimmingCharacters(in: .whitespacesAndNewlines),
            "url": draft.url.trimmingCharacters(in: .whitespacesAndNewlines),
            "css_selector": draft.cssSelector.trimmingCharacters(in: .whitespacesAndNewlines),
            "folder_id": draft.folderId.map(String.init) ?? "",
            "check_interval_minutes": String(draft.checkIntervalMinutes),
            "min_change_chars": String(max(0, min(maxWatcherMinChangeChars, draft.minChangeChars))),
            "enabled": draft.enabled ? "1" : "0",
        ]
        if let watcherId = draft.watcherId {
            params["watcher_id"] = String(watcherId)
        }
        return TeamMenuRequest(path: "/team/watchers/save", parameters: params)
    }

    static func watcherDeleteRequest(teamId: Int, watcherId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/watchers/delete", parameters: [
            "team_id": String(teamId),
            "watcher_id": String(watcherId),
        ])
    }

    static func watcherCheckRequest(teamId: Int, watcherId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/watchers/check", parameters: [
            "team_id": String(teamId),
            "watcher_id": String(watcherId),
        ])
    }

    static func webfeedsListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/webfeeds", parameters: ["team_id": String(teamId)])
    }

    static func webfeedShareRequest(teamId: Int, feedId: Int, folderId: Int? = nil) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "feed_id": String(feedId),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/webfeeds/share", parameters: params)
    }

    static func googleAlertsImportRequest(teamId: Int, folderId: Int?, urls: String) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "urls": urls.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/imports/google_alerts", parameters: params)
    }

    static func opmlImportRequest(teamId: Int, folderId: Int?, opmlXml: String) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "opml_xml": opmlXml.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/opml/import", parameters: params)
    }

    static func starterFoldersListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/starter_folders", parameters: ["team_id": String(teamId)])
    }

    static func starterFolderInstallRequest(teamId: Int, packSlug: String, parentFolderId: Int? = nil,
                                            folderTitle: String = "", feedUrls: [String]? = nil) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "pack_slug": packSlug.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let parentFolderId { params["parent_folder_id"] = String(parentFolderId) }
        let title = folderTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        if !title.isEmpty { params["folder_title"] = title }
        var lists: [String: [String]] = [:]
        if let feedUrls, !feedUrls.isEmpty {
            lists["feed_urls"] = feedUrls
        }
        return TeamMenuRequest(path: "/team/starter_folders/install", parameters: params, lists: lists)
    }

    static func folderSuggestionsRequest(teamId: Int, folderId: Int, limit: Int = 12) -> TeamMenuRequest {
        let clamped = max(1, min(25, limit))
        return TeamMenuRequest(path: "/team/folders/suggestions", parameters: [
            "team_id": String(teamId),
            "folder_id": String(folderId),
            "limit": String(clamped),
        ])
    }

    static func addMediaSourceRequest(teamId: Int, folderId: Int?, url: String, title: String = "") -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "url": url.trimmingCharacters(in: .whitespacesAndNewlines),
            "title": title.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let folderId { params["folder_id"] = String(folderId) }
        return TeamMenuRequest(path: "/team/sources/add_media", parameters: params)
    }

    static func transcribeStoryRequest(teamId: Int, storyHash: String, feedId: Int? = nil,
                                       storyTitle: String = "", storyPermalink: String = "",
                                       mediaKind: TeamTranscriptMediaKind? = nil, mediaUrl: String = "",
                                       transcriptText: String = "", segmentsJson: String = "",
                                       durationSeconds: Int = 0) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "story_hash": storyHash.trimmingCharacters(in: .whitespacesAndNewlines),
            "story_title": storyTitle.trimmingCharacters(in: .whitespacesAndNewlines),
            "story_permalink": storyPermalink.trimmingCharacters(in: .whitespacesAndNewlines),
            "media_url": mediaUrl.trimmingCharacters(in: .whitespacesAndNewlines),
            "transcript_text": transcriptText.trimmingCharacters(in: .whitespacesAndNewlines),
            "duration_seconds": String(max(0, durationSeconds)),
        ]
        if let feedId { params["feed_id"] = String(feedId) }
        if let mediaKind { params["media_kind"] = mediaKind.rawValue }
        let segs = segmentsJson.trimmingCharacters(in: .whitespacesAndNewlines)
        if !segs.isEmpty { params["segments_json"] = segs }
        return TeamMenuRequest(path: "/team/transcripts/transcribe", parameters: params)
    }

    static func transcriptSearchRequest(teamId: Int, query: String = "", folderId: Int? = nil,
                                        mediaKind: TeamTranscriptMediaKind? = nil, limit: Int = 30) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "limit": String(max(1, min(100, limit))),
        ]
        let q = query.trimmingCharacters(in: .whitespacesAndNewlines)
        if !q.isEmpty { params["q"] = q }
        if let folderId { params["folder_id"] = String(folderId) }
        if let mediaKind { params["media_kind"] = mediaKind.rawValue }
        return TeamMenuRequest(path: "/team/transcripts/search", parameters: params)
    }

    // MARK: Private Regex Helpers

    private static func firstCapture(_ regex: NSRegularExpression?, in text: String) -> String? {
        guard let regex else { return nil }
        let ns = text as NSString
        guard let match = regex.firstMatch(in: text, range: NSRange(location: 0, length: ns.length)),
              match.numberOfRanges >= 2 else { return nil }
        let range = match.range(at: 1)
        guard range.location != NSNotFound else { return nil }
        return ns.substring(with: range)
    }

    private static func parseXMLAttributes(_ fragment: String) -> [String: String] {
        guard let xmlAttrRegex else { return [:] }
        let ns = fragment as NSString
        var out: [String: String] = [:]
        for match in xmlAttrRegex.matches(in: fragment, range: NSRange(location: 0, length: ns.length)) where match.numberOfRanges >= 3 {
            let key = ns.substring(with: match.range(at: 1)).lowercased()
            let val = ns.substring(with: match.range(at: 2))
            out[key] = val
        }
        return out
    }
}

// MARK: - Observable State & Network Client

/// Observable model managing all Step 21 Sources endpoints for one team (matching TeamDigestsModel).
@MainActor final class TeamSourcesModel: ObservableObject {
    // Library & Suggestions
    @Published private(set) var library: TeamLibraryPayload?
    @Published private(set) var suggestions: [TeamSiteSuggestion] = []
    @Published private(set) var libraryLoading = false
    @Published private(set) var libraryError: String?
    @Published private(set) var libraryBusyKeys: Set<String> = []
    @Published private(set) var suggestionBusyIds: Set<Int> = []

    // Team Newsletter Addresses
    @Published private(set) var newsletters: [TeamNewsletterAddress] = []
    @Published private(set) var newslettersLoading = false
    @Published private(set) var newslettersError: String?
    @Published private(set) var newsletterBusyIds: Set<Int> = []
    @Published private(set) var newsletterSaving = false

    // Page Change Watchers & Shared Web Feeds
    @Published private(set) var watchers: [TeamPageWatcher] = []
    @Published private(set) var webfeeds: [TeamWebFeed] = []
    @Published private(set) var watchersLoading = false
    @Published private(set) var watchersError: String?
    @Published private(set) var watcherBusyIds: Set<Int> = []
    @Published private(set) var lastWatcherCheckNotice: String?

    // Starter Folders & Folder Suggestions
    @Published private(set) var starterPacks: [TeamStarterPack] = []
    @Published private(set) var startersLoading = false
    @Published private(set) var startersError: String?
    @Published private(set) var installingPackSlugs: Set<String> = []
    @Published private(set) var folderSuggestions: TeamFolderSuggestionsResult?
    @Published private(set) var folderSuggestionsLoading = false
    @Published private(set) var folderSuggestionsError: String?
    @Published private(set) var addingSuggestionUrls: Set<String> = []

    // Google Alerts & OPML Import
    @Published private(set) var importingGoogleAlerts = false
    @Published private(set) var importingOPML = false
    @Published private(set) var lastImportSummary: TeamImportSummary?
    @Published private(set) var importError: String?

    // Reddit/YouTube/Podcast Adder & Transcript Search
    @Published private(set) var addingMedia = false
    @Published private(set) var mediaError: String?
    @Published private(set) var lastAddedMedia: TeamMediaSourceResult?
    @Published private(set) var transcriptHits: [TeamTranscriptHit] = []
    @Published private(set) var transcriptQuery: String = ""
    @Published private(set) var transcriptLoading = false
    @Published private(set) var transcriptError: String?
    @Published private(set) var transcribing = false

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func load(teamId: Int) {
        if self.teamId != teamId {
            self.teamId = teamId
            library = nil
            suggestions = []
            libraryError = nil
            newsletters = []
            newslettersError = nil
            watchers = []
            webfeeds = []
            watchersError = nil
            lastWatcherCheckNotice = nil
            starterPacks = []
            startersError = nil
            folderSuggestions = nil
            folderSuggestionsError = nil
            lastImportSummary = nil
            importError = nil
            mediaError = nil
            lastAddedMedia = nil
            transcriptHits = []
            transcriptQuery = ""
            transcriptError = nil
        }
        loadLibrary(teamId: teamId)
        loadNewsletters(teamId: teamId)
        loadWatchers(teamId: teamId)
        loadStarterPacks(teamId: teamId)
        searchTranscripts(teamId: teamId, query: transcriptQuery)
    }

    // MARK: Team Library & Flat-Team Suggestions

    func loadLibrary(teamId: Int? = nil, query: String = "", category: String = "", status: String = "all") {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        libraryLoading = true
        libraryError = nil
        let req = TeamSourceRules.libraryListRequest(teamId: targetTeamId, query: query, category: category, status: status)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.libraryLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.libraryError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            if let payload = TeamLibraryPayload(json: dict["library"]) {
                self.library = payload
            }
            if let rawSuggestions = dict["suggestions"] as? [Any] {
                self.suggestions = rawSuggestions.compactMap(TeamSiteSuggestion.init(json:))
            }
        }
    }

    func loadSuggestions(teamId: Int? = nil, status: String = "all") {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        let req = TeamSourceRules.suggestionsListRequest(teamId: targetTeamId, status: status)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.libraryError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.suggestions = (dict["suggestions"] as? [Any] ?? []).compactMap(TeamSiteSuggestion.init(json:))
        }
    }

    func submitToLibrary(url: String, title: String = "", description: String = "", category: String = "",
                         completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if TeamSourceRules.classifySourcePreview(url) == nil {
            let err = NBLocalization.text("Enter a valid public website, RSS feed, Reddit, YouTube, or podcast URL.")
            libraryError = err
            completion?(err)
            return
        }
        libraryError = nil
        dialog?.showSaving()
        let req = TeamSourceRules.librarySubmitRequest(
            teamId: teamId, url: url, title: title, description: description, category: category
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.libraryError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let payload = TeamLibraryPayload(json: dict["library"]) {
                self.library = payload
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Added to library"))
            completion?(nil)
        }
    }

    func removeFromLibrary(entryId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        let busyKey = "entry:\(entryId)"
        libraryBusyKeys.insert(busyKey)
        libraryError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSourceRules.libraryRemoveRequest(teamId: teamId, entryId: entryId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.libraryBusyKeys.remove(busyKey)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.libraryError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let payload = TeamLibraryPayload(json: dict["library"]) {
                self.library = payload
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    func addLibrarySiteToFolder(folderId: Int?, entryId: Int? = nil, feedId: Int? = nil,
                                feedAddress: String = "", busyKey: String? = nil,
                                completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        let key = busyKey ?? feedAddress
        if !key.isEmpty { libraryBusyKeys.insert(key) }
        libraryError = nil
        dialog?.showSaving(NBLocalization.text("Adding..."))
        let req = TeamSourceRules.libraryAddToFolderRequest(
            teamId: teamId, folderId: folderId, entryId: entryId, feedId: feedId, feedAddress: feedAddress
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if !key.isEmpty { self.libraryBusyKeys.remove(key) }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.libraryError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let payload = TeamLibraryPayload(json: dict["library"]) {
                self.library = payload
            }
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.dialog?.showStatus(NBLocalization.text("Added to folder"))
            completion?(nil)
        }
    }

    func suggestSite(url: String, folderId: Int? = nil, title: String = "", note: String = "",
                     completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if TeamSourceRules.classifySourcePreview(url) == nil {
            let err = NBLocalization.text("Enter a valid public website, RSS feed, Reddit, YouTube, or podcast URL.")
            libraryError = err
            completion?(err)
            return
        }
        libraryError = nil
        dialog?.showSaving()
        let req = TeamSourceRules.suggestionCreateRequest(
            teamId: teamId, url: url, folderId: folderId, title: title, note: note
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.libraryError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["suggestions"] as? [Any] {
                self.suggestions = list.compactMap(TeamSiteSuggestion.init(json:))
            } else if let created = TeamSiteSuggestion(json: dict["suggestion"]) {
                self.suggestions.insert(created, at: 0)
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Suggested"))
            completion?(nil)
        }
    }

    func resolveSuggestion(suggestionId: Int, decision: TeamSuggestionDecision, folderId: Int? = nil,
                           completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        suggestionBusyIds.insert(suggestionId)
        libraryError = nil
        dialog?.showSaving()
        let req = TeamSourceRules.suggestionResolveRequest(
            teamId: teamId, suggestionId: suggestionId, decision: decision, folderId: folderId
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.suggestionBusyIds.remove(suggestionId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.libraryError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["suggestions"] as? [Any] {
                self.suggestions = list.compactMap(TeamSiteSuggestion.init(json:))
            }
            if let payload = TeamLibraryPayload(json: dict["library"]) {
                self.library = payload
            }
            self.dialog?.markActivityStale()
            if decision == .approve {
                self.dialog?.folders.loadListing()
                self.dialog?.showStatus(NBLocalization.text("Approved and added"))
            } else {
                self.dialog?.showStatus(NBLocalization.text("Dismissed"))
            }
            completion?(nil)
        }
    }

    // MARK: Team Newsletter Addresses

    func loadNewsletters(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        newslettersLoading = true
        newslettersError = nil
        let req = TeamSourceRules.newslettersListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.newslettersLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.newslettersError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.newsletters = (dict["addresses"] as? [Any] ?? []).compactMap(TeamNewsletterAddress.init(json:))
        }
    }

    func saveNewsletterAddress(folderId: Int? = nil, defaultFolderId: Int? = nil, label: String? = nil,
                               enabled: Bool = true, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        newsletterSaving = true
        newslettersError = nil
        dialog?.showSaving()
        let req = TeamSourceRules.newsletterSaveRequest(
            teamId: teamId, folderId: folderId, defaultFolderId: defaultFolderId, label: label, enabled: enabled
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.newsletterSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.newslettersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["addresses"] as? [Any] {
                self.newsletters = list.compactMap(TeamNewsletterAddress.init(json:))
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    func rotateNewsletterAddress(addressId: Int, completion: ((TeamNewsletterAddress?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        newsletterBusyIds.insert(addressId)
        newslettersError = nil
        dialog?.showSaving(NBLocalization.text("Rotating..."))
        let req = TeamSourceRules.newsletterRotateRequest(teamId: teamId, addressId: addressId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.newsletterBusyIds.remove(addressId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.newslettersError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["addresses"] as? [Any] {
                self.newsletters = list.compactMap(TeamNewsletterAddress.init(json:))
            }
            let updated = TeamNewsletterAddress(json: dict["address"])
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Address rotated"))
            completion?(updated, nil)
        }
    }

    func deleteNewsletterAddress(addressId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        newsletterBusyIds.insert(addressId)
        newslettersError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSourceRules.newsletterDeleteRequest(teamId: teamId, addressId: addressId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.newsletterBusyIds.remove(addressId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.newslettersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["addresses"] as? [Any] {
                self.newsletters = list.compactMap(TeamNewsletterAddress.init(json:))
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    // MARK: Page Change Watchers & Shared Web Feeds

    func loadWatchers(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        watchersLoading = true
        watchersError = nil
        let req = TeamSourceRules.watchersListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.watchersLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.watchersError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.watchers = (dict["watchers"] as? [Any] ?? []).compactMap(TeamPageWatcher.init(json:))
            if let wfs = dict["webfeeds"] as? [Any] {
                self.webfeeds = wfs.compactMap(TeamWebFeed.init(json:))
            }
        }
    }

    func loadWebFeeds(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        let req = TeamSourceRules.webfeedsListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.watchersError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.webfeeds = (dict["webfeeds"] as? [Any] ?? []).compactMap(TeamWebFeed.init(json:))
        }
    }

    func saveWatcher(_ draft: TeamPageWatcherDraft, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSourceRules.validateWatcher(draft: draft) {
            watchersError = err
            completion?(err)
            return
        }
        if let watcherId = draft.watcherId { watcherBusyIds.insert(watcherId) }
        watchersError = nil
        dialog?.showSaving()
        let req = TeamSourceRules.watcherSaveRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if let watcherId = draft.watcherId { self.watcherBusyIds.remove(watcherId) }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.watchersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["watchers"] as? [Any] {
                self.watchers = list.compactMap(TeamPageWatcher.init(json:))
            } else if let saved = TeamPageWatcher(json: dict["watcher"]) {
                if let idx = self.watchers.firstIndex(where: { $0.id == saved.id }) {
                    self.watchers[idx] = saved
                } else {
                    self.watchers.append(saved)
                }
            }
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    func toggleWatcher(_ watcher: TeamPageWatcher) {
        var draft = TeamPageWatcherDraft(watcher: watcher)
        draft.enabled.toggle()
        saveWatcher(draft)
    }

    func deleteWatcher(watcherId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        watcherBusyIds.insert(watcherId)
        watchersError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamSourceRules.watcherDeleteRequest(teamId: teamId, watcherId: watcherId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.watcherBusyIds.remove(watcherId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.watchersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["watchers"] as? [Any] {
                self.watchers = list.compactMap(TeamPageWatcher.init(json:))
            } else {
                self.watchers.removeAll { $0.id == watcherId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    func checkWatcherNow(watcherId: Int, completion: ((TeamPageWatcherCheckResult?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        watcherBusyIds.insert(watcherId)
        watchersError = nil
        lastWatcherCheckNotice = nil
        dialog?.showSaving(NBLocalization.text("Checking..."))
        let req = TeamSourceRules.watcherCheckRequest(teamId: teamId, watcherId: watcherId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.watcherBusyIds.remove(watcherId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.watchersError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["watchers"] as? [Any] {
                self.watchers = list.compactMap(TeamPageWatcher.init(json:))
            }
            let result = TeamPageWatcherCheckResult(json: dict["result"])
            if let result {
                if !result.error.isEmpty {
                    self.lastWatcherCheckNotice = result.error
                } else if result.baselineSet {
                    self.lastWatcherCheckNotice = NBLocalization.text("Baseline snapshot captured.")
                } else if result.changed {
                    self.lastWatcherCheckNotice = NBLocalization.text("Change detected and published to the team folder.")
                } else {
                    self.lastWatcherCheckNotice = NBLocalization.text("No changes detected since the last check.")
                }
            }
            self.dialog?.showStatus(NBLocalization.text("Checked"))
            completion?(result, nil)
        }
    }

    func shareWebFeed(feedId: Int, folderId: Int?, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        watchersError = nil
        dialog?.showSaving()
        let req = TeamSourceRules.webfeedShareRequest(teamId: teamId, feedId: feedId, folderId: folderId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.watchersError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["webfeeds"] as? [Any] {
                self.webfeeds = list.compactMap(TeamWebFeed.init(json:))
            }
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.dialog?.showStatus(NBLocalization.text("Shared"))
            completion?(nil)
        }
    }

    // MARK: Starter Folders & Folder-Based Suggestions

    func loadStarterPacks(teamId: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        startersLoading = true
        startersError = nil
        let req = TeamSourceRules.starterFoldersListRequest(teamId: targetTeamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.startersLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.startersError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.starterPacks = (dict["packs"] as? [Any] ?? []).compactMap(TeamStarterPack.init(json:))
        }
    }

    func installStarterPack(packSlug: String, parentFolderId: Int? = nil, folderTitle: String = "",
                            feedUrls: [String]? = nil,
                            completion: ((TeamStarterInstallResult?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        installingPackSlugs.insert(packSlug)
        startersError = nil
        dialog?.showSaving(NBLocalization.text("Installing..."))
        let req = TeamSourceRules.starterFolderInstallRequest(
            teamId: teamId, packSlug: packSlug, parentFolderId: parentFolderId,
            folderTitle: folderTitle, feedUrls: feedUrls
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.installingPackSlugs.remove(packSlug)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.startersError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let installed = TeamStarterInstallResult(json: dict["installed"])
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.loadLibrary(teamId: teamId)
            self.dialog?.showStatus(NBLocalization.text("Installed"))
            completion?(installed, nil)
        }
    }

    func loadFolderSuggestions(teamId: Int? = nil, folderId: Int, limit: Int = 12) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        folderSuggestionsLoading = true
        folderSuggestionsError = nil
        let req = TeamSourceRules.folderSuggestionsRequest(teamId: targetTeamId, folderId: folderId, limit: limit)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.folderSuggestionsLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamFolderSuggestionsResult(json: dict) else {
                self.folderSuggestionsError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.folderSuggestions = parsed
        }
    }

    func addFolderSuggestion(folderId: Int, suggestion: TeamFolderSuggestion,
                             completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        addingSuggestionUrls.insert(suggestion.url)
        addLibrarySiteToFolder(folderId: folderId, feedAddress: suggestion.url, busyKey: suggestion.url) { [weak self] err in
            guard let self else { return }
            self.addingSuggestionUrls.remove(suggestion.url)
            if err == nil {
                if let current = self.folderSuggestions, current.folderId == folderId {
                    let remaining = current.suggestions.filter { $0.url != suggestion.url }
                    self.folderSuggestions = TeamFolderSuggestionsResult(
                        folderId: current.folderId,
                        folderTitle: current.folderTitle,
                        suggestions: remaining
                    )
                }
                self.loadLibrary(teamId: teamId)
            }
            completion?(err)
        }
    }

    // MARK: Google Alerts & Team Folder OPML Import

    func importGoogleAlerts(folderId: Int?, urls: String,
                            completion: ((TeamImportSummary?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        let preview = TeamSourceRules.extractGoogleAlertsPreview(urls)
        if preview.valid.isEmpty {
            let err = NBLocalization.text("Paste one or more Google Alerts RSS URLs or a Google Alerts OPML export.")
            importError = err
            completion?(nil, err)
            return
        }
        importingGoogleAlerts = true
        importError = nil
        lastImportSummary = nil
        dialog?.showSaving(NBLocalization.text("Importing..."))
        let req = TeamSourceRules.googleAlertsImportRequest(teamId: teamId, folderId: folderId, urls: urls)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.importingGoogleAlerts = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let summary = TeamImportSummary(googleAlertsJSON: dict["result"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.importError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.lastImportSummary = summary
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.loadLibrary(teamId: teamId)
            self.dialog?.showStatus(NBLocalization.text("Imported"))
            completion?(summary, nil)
        }
    }

    func importOPML(folderId: Int?, opmlXml: String,
                    completion: ((TeamImportSummary?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamSourceRules.validateOPML(opmlXml) {
            importError = err
            completion?(nil, err)
            return
        }
        importingOPML = true
        importError = nil
        lastImportSummary = nil
        dialog?.showSaving(NBLocalization.text("Importing..."))
        let req = TeamSourceRules.opmlImportRequest(teamId: teamId, folderId: folderId, opmlXml: opmlXml)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.importingOPML = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let summary = TeamImportSummary(opmlJSON: dict["result"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.importError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.lastImportSummary = summary
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.loadLibrary(teamId: teamId)
            self.dialog?.showStatus(NBLocalization.text("Imported"))
            completion?(summary, nil)
        }
    }

    // MARK: Reddit / YouTube / Podcast Sources & Transcripts

    func addMediaSource(folderId: Int?, url: String, title: String = "",
                        completion: ((TeamMediaSourceResult?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if TeamSourceRules.classifySourcePreview(url) == nil {
            let err = NBLocalization.text("Enter a valid public website, RSS feed, Reddit, YouTube, or podcast URL.")
            mediaError = err
            completion?(nil, err)
            return
        }
        addingMedia = true
        mediaError = nil
        dialog?.showSaving(NBLocalization.text("Adding..."))
        let req = TeamSourceRules.addMediaSourceRequest(teamId: teamId, folderId: folderId, url: url, title: title)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.addingMedia = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.mediaError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let result = TeamMediaSourceResult(json: dict["source"])
            self.lastAddedMedia = result
            self.dialog?.markActivityStale()
            self.dialog?.folders.loadListing()
            self.loadLibrary(teamId: teamId)
            self.dialog?.showStatus(NBLocalization.text("Source added"))
            completion?(result, nil)
        }
    }

    func transcribeStory(storyHash: String, feedId: Int? = nil, storyTitle: String = "",
                         storyPermalink: String = "", mediaKind: TeamTranscriptMediaKind? = nil,
                         mediaUrl: String = "", transcriptText: String = "", segmentsJson: String = "",
                         durationSeconds: Int = 0,
                         completion: ((TeamTranscriptHit?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        if storyHash.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ||
            (transcriptText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
             segmentsJson.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
             mediaUrl.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty) {
            let err = NBLocalization.text("Provide a story with audio/video or transcript text to save.")
            transcriptError = err
            completion?(nil, err)
            return
        }
        transcribing = true
        transcriptError = nil
        dialog?.showSaving(NBLocalization.text("Saving transcript..."))
        let req = TeamSourceRules.transcribeStoryRequest(
            teamId: teamId, storyHash: storyHash, feedId: feedId, storyTitle: storyTitle,
            storyPermalink: storyPermalink, mediaKind: mediaKind, mediaUrl: mediaUrl,
            transcriptText: transcriptText, segmentsJson: segmentsJson, durationSeconds: durationSeconds
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.transcribing = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let hit = TeamTranscriptHit(json: dict["transcript"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.transcriptError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            self.transcriptHits.removeAll { $0.id == hit.id }
            self.transcriptHits.insert(hit, at: 0)
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Transcript saved"))
            completion?(hit, nil)
        }
    }

    func searchTranscripts(teamId: Int? = nil, query: String = "", folderId: Int? = nil,
                           mediaKind: TeamTranscriptMediaKind? = nil, limit: Int = 30) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        transcriptQuery = query
        transcriptLoading = true
        transcriptError = nil
        let req = TeamSourceRules.transcriptSearchRequest(
            teamId: targetTeamId, query: query, folderId: folderId, mediaKind: mediaKind, limit: limit
        )
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.transcriptLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.transcriptError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.transcriptHits = (dict["results"] as? [Any] ?? []).compactMap(TeamTranscriptHit.init(json:))
        }
    }
}
