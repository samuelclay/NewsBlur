//
//  TeamDigests.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamDigests.swift: Models, pure validation/formatting helpers, request builders, and observable network state
/// for Step 20 ("Digests and reports", Section 14) on iOS and macOS, mirroring apps/team/{branding,digests,
/// team_briefing,reports,publishing}.py and apps/team/views.py.

// MARK: - Enums

/// The three digest email layouts supported by POST /team/digests/save.
enum TeamDigestLayout: String, CaseIterable, Identifiable, Equatable {
    case magazine = "magazine"
    case compact = "compact"
    case executive = "executive"

    var id: String { rawValue }
}

/// The three delivery cadences supported by POST /team/digests/save.
enum TeamDigestCadence: String, CaseIterable, Identifiable, Equatable {
    case daily = "daily"
    case weekdays = "weekdays"
    case weekly = "weekly"

    var id: String { rawValue }
}

/// Weekly team report download formats supported by GET /team/reports/weekly/export.
enum TeamWeeklyReportFormat: String, CaseIterable, Identifiable, Equatable {
    case pdf = "pdf"
    case xlsx = "xlsx"
    case csv = "csv"

    var id: String { rawValue }
}

/// Theme choices for the embeddable per-folder intranet widget.
enum TeamWidgetTheme: String, CaseIterable, Identifiable, Equatable {
    case auto = "auto"
    case light = "light"
    case dark = "dark"

    var id: String { rawValue }
}

/// Independent per-folder publishing surfaces whose unguessable tokens can be rotated.
enum TeamPublishSurface: String, CaseIterable, Identifiable, Equatable {
    case publicPage = "public_page"
    case feed = "feed"
    case widget = "widget"

    var id: String { rawValue }
}

// MARK: - Models

/// Team branding & Enterprise-only White Label configuration (GET/POST /team/branding).
struct TeamBranding: Equatable {
    let logoUrl: String
    let accentColor: String
    let senderName: String
    let whiteLabel: Bool
    let whiteLabelActive: Bool
    let whiteLabelEligible: Bool
    let canEdit: Bool

    init(logoUrl: String = "", accentColor: String = TeamDigestRules.defaultAccentColor, senderName: String = "",
         whiteLabel: Bool = false, whiteLabelActive: Bool = false, whiteLabelEligible: Bool = false,
         canEdit: Bool = true) {
        self.logoUrl = logoUrl
        self.accentColor = accentColor
        self.senderName = senderName
        self.whiteLabel = whiteLabel
        self.whiteLabelActive = whiteLabelActive
        self.whiteLabelEligible = whiteLabelEligible
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        if let code = TeamReadStatus.intValue(dict["code"]), code < 0 { return nil }
        let hasBrandingKeys = dict["accent_color"] != nil || dict["logo_url"] != nil || dict["white_label"] != nil ||
            dict["white_label_eligible"] != nil || dict["can_edit"] != nil || dict["sender_name"] != nil
        guard hasBrandingKeys else { return nil }
        self.logoUrl = (dict["logo_url"] as? String) ?? ""
        let rawAccent = ((dict["accent_color"] as? String) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        self.accentColor = TeamDigestRules.isValidAccentColor(rawAccent) ? rawAccent.uppercased() : TeamDigestRules.defaultAccentColor
        self.senderName = (dict["sender_name"] as? String) ?? ""
        self.whiteLabel = (dict["white_label"] as? NSNumber)?.boolValue == true
        self.whiteLabelActive = (dict["white_label_active"] as? NSNumber)?.boolValue == true
        self.whiteLabelEligible = (dict["white_label_eligible"] as? NSNumber)?.boolValue == true
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

/// One recipient on a scheduled TeamDigest (also carries opens/clicks when returned by GET /team/digests/stats).
struct TeamDigestRecipient: Equatable, Identifiable {
    let id: Int
    let email: String
    let name: String
    let unsubscribed: Bool
    let opens: Int
    let clicks: Int

    var displayLabel: String {
        name.isEmpty ? email : "\(name) <\(email)>"
    }

    init(id: Int, email: String, name: String = "", unsubscribed: Bool = false, opens: Int = 0, clicks: Int = 0) {
        self.id = id
        self.email = email
        self.name = name
        self.unsubscribed = unsubscribed
        self.opens = opens
        self.clicks = clicks
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let email = dict["email"] as? String, !email.isEmpty else { return nil }
        self.id = id
        self.email = email
        self.name = (dict["name"] as? String) ?? ""
        self.unsubscribed = (dict["unsubscribed"] as? NSNumber)?.boolValue == true
        self.opens = TeamReadStatus.intValue(dict["opens"]) ?? 0
        self.clicks = TeamReadStatus.intValue(dict["clicks"]) ?? 0
    }
}

/// One parsed email/name entry from a comma/newline-separated recipient field.
struct TeamParsedRecipient: Equatable {
    let email: String
    let name: String

    var formatted: String {
        name.isEmpty ? email : "\(name) <\(email)>"
    }
}

/// A scheduled team email digest (GET /team/digests, POST /team/digests/save).
struct TeamDigest: Equatable, Identifiable {
    let id: Int
    let name: String
    let folderId: Int?
    let folderTitle: String?
    let layout: TeamDigestLayout
    let cadence: TeamDigestCadence
    let sendDay: Int
    let sendHour: Int
    let timezone: String
    let maxStories: Int
    let introNote: String
    let includeAiSummary: Bool
    let trackOpensClicks: Bool
    let enabled: Bool
    let recipients: [TeamDigestRecipient]
    let activeRecipientCount: Int
    let lastSentAt: Int?
    let lastSendId: Int?
    let sendCount: Int

    init(id: Int, name: String, folderId: Int? = nil, folderTitle: String? = nil,
         layout: TeamDigestLayout = .magazine, cadence: TeamDigestCadence = .weekly,
         sendDay: Int = 0, sendHour: Int = 8, timezone: String = "UTC", maxStories: Int = 20,
         introNote: String = "", includeAiSummary: Bool = false, trackOpensClicks: Bool = true,
         enabled: Bool = true, recipients: [TeamDigestRecipient] = [], activeRecipientCount: Int? = nil,
         lastSentAt: Int? = nil, lastSendId: Int? = nil, sendCount: Int = 0) {
        self.id = id
        self.name = name
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.layout = layout
        self.cadence = cadence
        self.sendDay = sendDay
        self.sendHour = sendHour
        self.timezone = timezone
        self.maxStories = maxStories
        self.introNote = introNote
        self.includeAiSummary = includeAiSummary
        self.trackOpensClicks = trackOpensClicks
        self.enabled = enabled
        self.recipients = recipients
        self.activeRecipientCount = activeRecipientCount ?? recipients.filter { !$0.unsubscribed }.count
        self.lastSentAt = lastSentAt
        self.lastSendId = lastSendId
        self.sendCount = sendCount
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = dict["name"] as? String else { return nil }
        self.id = id
        self.name = name
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let layoutRaw = ((dict["layout"] as? String) ?? "magazine").lowercased()
        self.layout = TeamDigestLayout(rawValue: layoutRaw) ?? .magazine
        let cadenceRaw = ((dict["cadence"] as? String) ?? "weekly").lowercased()
        self.cadence = TeamDigestCadence(rawValue: cadenceRaw) ?? .weekly
        self.sendDay = max(0, min(6, TeamReadStatus.intValue(dict["send_day"]) ?? 0))
        self.sendHour = max(0, min(23, TeamReadStatus.intValue(dict["send_hour"]) ?? 8))
        self.timezone = (dict["timezone"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "UTC"
        self.maxStories = max(1, min(50, TeamReadStatus.intValue(dict["max_stories"]) ?? 20))
        self.introNote = (dict["intro_note"] as? String) ?? ""
        self.includeAiSummary = (dict["include_ai_summary"] as? NSNumber)?.boolValue == true
        self.trackOpensClicks = (dict["track_opens_clicks"] as? NSNumber)?.boolValue ?? true
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        let parsedRecipients = (dict["recipients"] as? [Any] ?? []).compactMap(TeamDigestRecipient.init(json:))
        self.recipients = parsedRecipients
        self.activeRecipientCount = TeamReadStatus.intValue(dict["active_recipient_count"]) ??
            parsedRecipients.filter { !$0.unsubscribed }.count
        self.lastSentAt = TeamReadStatus.intValue(dict["last_sent_at"])
        self.lastSendId = TeamReadStatus.intValue(dict["last_send_id"])
        self.sendCount = TeamReadStatus.intValue(dict["send_count"]) ?? 0
    }
}

/// Editable draft for creating, updating, or previewing a TeamDigest.
struct TeamDigestDraft: Equatable {
    var digestId: Int? = nil
    var name: String = ""
    var folderId: Int? = nil
    var layout: TeamDigestLayout = .magazine
    var cadence: TeamDigestCadence = .weekly
    var sendDay: Int = 0
    var sendHour: Int = 8
    var timezone: String = TimeZone.current.identifier
    var maxStories: Int = 20
    var introNote: String = ""
    var includeAiSummary: Bool = false
    var trackOpensClicks: Bool = true
    var enabled: Bool = true
    var recipientsText: String = ""

    init() {}

    init(digest: TeamDigest) {
        self.digestId = digest.id
        self.name = digest.name
        self.folderId = digest.folderId
        self.layout = digest.layout
        self.cadence = digest.cadence
        self.sendDay = digest.sendDay
        self.sendHour = digest.sendHour
        self.timezone = digest.timezone
        self.maxStories = digest.maxStories
        self.introNote = digest.introNote
        self.includeAiSummary = digest.includeAiSummary || digest.layout == .executive
        self.trackOpensClicks = digest.trackOpensClicks
        self.enabled = digest.enabled
        self.recipientsText = TeamDigestRules.formatRecipients(digest.recipients)
    }
}

/// Live preview payload from POST /team/digests/preview.
struct TeamDigestPreview: Equatable {
    let html: String
    let plain: String
    let storyCount: Int
    let aiSummary: String

    init(html: String, plain: String, storyCount: Int, aiSummary: String = "") {
        self.html = html
        self.plain = plain
        self.storyCount = storyCount
        self.aiSummary = aiSummary
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        if let code = TeamReadStatus.intValue(dict["code"]), code < 0 { return nil }
        guard let html = dict["html"] as? String else { return nil }
        self.html = html
        self.plain = (dict["plain"] as? String) ?? ""
        self.storyCount = TeamReadStatus.intValue(dict["story_count"]) ?? 0
        self.aiSummary = (dict["ai_summary"] as? String) ?? ""
    }
}

/// One send record from POST /team/digests/send or GET /team/digests/stats.
struct TeamDigestSendRow: Equatable, Identifiable {
    let id: Int
    let subject: String
    let sentAt: Int?
    let storyCount: Int
    let recipientCount: Int
    let opens: Int
    let uniqueOpens: Int
    let openRate: Double
    let clicks: Int
    let uniqueClicks: Int
    let clickRate: Double

    init(id: Int, subject: String, sentAt: Int? = nil, storyCount: Int = 0, recipientCount: Int = 0,
         opens: Int = 0, uniqueOpens: Int = 0, openRate: Double = 0,
         clicks: Int = 0, uniqueClicks: Int = 0, clickRate: Double = 0) {
        self.id = id
        self.subject = subject
        self.sentAt = sentAt
        self.storyCount = storyCount
        self.recipientCount = recipientCount
        self.opens = opens
        self.uniqueOpens = uniqueOpens
        self.openRate = openRate
        self.clicks = clicks
        self.uniqueClicks = uniqueClicks
        self.clickRate = clickRate
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]) else { return nil }
        self.id = id
        self.subject = (dict["subject"] as? String) ?? ""
        self.sentAt = TeamReadStatus.intValue(dict["sent_at"])
        self.storyCount = TeamReadStatus.intValue(dict["story_count"]) ?? 0
        self.recipientCount = TeamReadStatus.intValue(dict["recipient_count"]) ?? 0
        self.opens = TeamReadStatus.intValue(dict["opens"]) ?? 0
        self.uniqueOpens = TeamReadStatus.intValue(dict["unique_opens"]) ?? 0
        self.openRate = (dict["open_rate"] as? NSNumber)?.doubleValue ?? 0
        self.clicks = TeamReadStatus.intValue(dict["clicks"]) ?? 0
        self.uniqueClicks = TeamReadStatus.intValue(dict["unique_clicks"]) ?? 0
        self.clickRate = (dict["click_rate"] as? NSNumber)?.doubleValue ?? 0
    }
}

/// Open/click statistics for one TeamDigest from GET /team/digests/stats.
struct TeamDigestStats: Equatable {
    let digestId: Int
    let name: String
    let trackOpensClicks: Bool
    let sends: [TeamDigestSendRow]
    let recipients: [TeamDigestRecipient]

    init(digestId: Int, name: String, trackOpensClicks: Bool = true,
         sends: [TeamDigestSendRow] = [], recipients: [TeamDigestRecipient] = []) {
        self.digestId = digestId
        self.name = name
        self.trackOpensClicks = trackOpensClicks
        self.sends = sends
        self.recipients = recipients
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let digestId = TeamReadStatus.intValue(dict["digest_id"]) else { return nil }
        self.digestId = digestId
        self.name = (dict["name"] as? String) ?? ""
        self.trackOpensClicks = (dict["track_opens_clicks"] as? NSNumber)?.boolValue ?? true
        self.sends = (dict["sends"] as? [Any] ?? []).compactMap(TeamDigestSendRow.init(json:))
        self.recipients = (dict["recipients"] as? [Any] ?? []).compactMap(TeamDigestRecipient.init(json:))
    }
}

/// Settings for the shared AI daily team briefing (GET /team/briefing, POST /team/briefing/settings).
struct TeamBriefingSettings: Equatable {
    var enabled: Bool
    var folderIds: [Int]
    var hour: Int
    var timezone: String
    var emailTeammates: Bool
    let canEdit: Bool

    init(enabled: Bool = false, folderIds: [Int] = [], hour: Int = 7,
         timezone: String = TimeZone.current.identifier, emailTeammates: Bool = false, canEdit: Bool = true) {
        self.enabled = enabled
        self.folderIds = folderIds
        self.hour = hour
        self.timezone = timezone
        self.emailTeammates = emailTeammates
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        let hasKeys = dict["enabled"] != nil || dict["hour"] != nil || dict["timezone"] != nil ||
            dict["folder_ids"] != nil || dict["email_teammates"] != nil
        guard hasKeys else { return nil }
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue == true
        self.folderIds = (dict["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue).sorted()
        self.hour = max(0, min(23, TeamReadStatus.intValue(dict["hour"]) ?? 7))
        self.timezone = (dict["timezone"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "UTC"
        self.emailTeammates = (dict["email_teammates"] as? NSNumber)?.boolValue == true
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

/// One story referenced inside a daily AI team briefing folder section.
struct TeamBriefingStory: Equatable, Identifiable {
    let id: String
    let feedId: Int?
    let feedTitle: String
    let title: String
    let permalink: String
    let excerpt: String
    let publishedAt: Int?

    init(id: String, feedId: Int? = nil, feedTitle: String, title: String,
         permalink: String = "", excerpt: String = "", publishedAt: Int? = nil) {
        self.id = id
        self.feedId = feedId
        self.feedTitle = feedTitle
        self.title = title
        self.permalink = permalink
        self.excerpt = excerpt
        self.publishedAt = publishedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let title = dict["title"] as? String else { return nil }
        let hash = (dict["story_hash"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.id = hash ?? "\(TeamReadStatus.intValue(dict["feed_id"]) ?? 0):\(title)"
        self.feedId = TeamReadStatus.intValue(dict["feed_id"])
        self.feedTitle = (dict["feed_title"] as? String) ?? ""
        self.title = title
        self.permalink = (dict["permalink"] as? String) ?? ""
        self.excerpt = (dict["excerpt"] as? String) ?? ""
        self.publishedAt = TeamReadStatus.intValue(dict["published_at"])
    }
}

/// One folder section inside a TeamBriefingIssue.
struct TeamBriefingSection: Equatable, Identifiable {
    let folderId: Int
    let folderTitle: String
    let stories: [TeamBriefingStory]

    var id: Int { folderId }

    init(folderId: Int, folderTitle: String, stories: [TeamBriefingStory] = []) {
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.stories = stories
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let folderId = TeamReadStatus.intValue(dict["folder_id"]) else { return nil }
        self.folderId = folderId
        self.folderTitle = (dict["folder_title"] as? String) ?? ""
        self.stories = (dict["stories"] as? [Any] ?? []).compactMap(TeamBriefingStory.init(json:))
    }
}

/// One generated AI daily team briefing issue (GET /team/briefing, POST /team/briefing/generate).
struct TeamBriefingIssue: Equatable, Identifiable {
    let id: Int
    let date: String
    let title: String
    let summaryHtml: String
    let sections: [TeamBriefingSection]
    let storyCount: Int
    let folderIds: [Int]
    let model: String
    let createdAt: Int?

    var plainSummary: String {
        TeamDigestRules.plainTextFromHTML(summaryHtml)
    }

    init(id: Int, date: String, title: String, summaryHtml: String, sections: [TeamBriefingSection] = [],
         storyCount: Int = 0, folderIds: [Int] = [], model: String = "", createdAt: Int? = nil) {
        self.id = id
        self.date = date
        self.title = title
        self.summaryHtml = summaryHtml
        self.sections = sections
        self.storyCount = storyCount
        self.folderIds = folderIds
        self.model = model
        self.createdAt = createdAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let date = dict["date"] as? String else { return nil }
        self.id = id
        self.date = date
        self.title = (dict["title"] as? String) ?? date
        self.summaryHtml = (dict["summary_html"] as? String) ?? ""
        self.sections = (dict["sections"] as? [Any] ?? []).compactMap(TeamBriefingSection.init(json:))
        self.storyCount = TeamReadStatus.intValue(dict["story_count"]) ?? 0
        self.folderIds = (dict["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.model = (dict["model"] as? String) ?? ""
        self.createdAt = TeamReadStatus.intValue(dict["created_at"])
    }
}

/// Weekly team report aggregate (GET /team/reports/weekly).
struct TeamWeeklyReport: Equatable {
    struct BrandingInfo: Equatable {
        let whiteLabel: Bool
        let showNewsBlurBranding: Bool
        let accentColor: String
        let logoUrl: String

        init(whiteLabel: Bool = false, showNewsBlurBranding: Bool = true,
             accentColor: String = TeamDigestRules.defaultAccentColor, logoUrl: String = "") {
            self.whiteLabel = whiteLabel
            self.showNewsBlurBranding = showNewsBlurBranding
            self.accentColor = accentColor
            self.logoUrl = logoUrl
        }

        init(json: Any?) {
            let dict = json as? [String: Any] ?? [:]
            self.whiteLabel = (dict["white_label"] as? NSNumber)?.boolValue == true
            self.showNewsBlurBranding = (dict["show_newsblur_branding"] as? NSNumber)?.boolValue ?? !self.whiteLabel
            let rawAccent = (dict["accent_color"] as? String) ?? TeamDigestRules.defaultAccentColor
            self.accentColor = TeamDigestRules.isValidAccentColor(rawAccent) ? rawAccent.uppercased() : TeamDigestRules.defaultAccentColor
            self.logoUrl = (dict["logo_url"] as? String) ?? ""
        }
    }

    struct Summary: Equatable {
        let folders: Int
        let feeds: Int
        let teammates: Int
        let storiesReceived: Int
        let storiesRead: Int
        let readPct: Double
        let brokenFeedAlerts: Int
        let digestsSent: Int
        let digestOpens: Int
        let digestClicks: Int

        init(folders: Int = 0, feeds: Int = 0, teammates: Int = 0, storiesReceived: Int = 0,
             storiesRead: Int = 0, readPct: Double = 0, brokenFeedAlerts: Int = 0,
             digestsSent: Int = 0, digestOpens: Int = 0, digestClicks: Int = 0) {
            self.folders = folders
            self.feeds = feeds
            self.teammates = teammates
            self.storiesReceived = storiesReceived
            self.storiesRead = storiesRead
            self.readPct = readPct
            self.brokenFeedAlerts = brokenFeedAlerts
            self.digestsSent = digestsSent
            self.digestOpens = digestOpens
            self.digestClicks = digestClicks
        }

        init(json: Any?) {
            let dict = json as? [String: Any] ?? [:]
            self.folders = TeamReadStatus.intValue(dict["folders"]) ?? 0
            self.feeds = TeamReadStatus.intValue(dict["feeds"]) ?? 0
            self.teammates = TeamReadStatus.intValue(dict["teammates"]) ?? 0
            self.storiesReceived = TeamReadStatus.intValue(dict["stories_received"]) ?? 0
            self.storiesRead = TeamReadStatus.intValue(dict["stories_read"]) ?? 0
            self.readPct = (dict["read_pct"] as? NSNumber)?.doubleValue ?? 0
            self.brokenFeedAlerts = TeamReadStatus.intValue(dict["broken_feed_alerts"]) ?? 0
            self.digestsSent = TeamReadStatus.intValue(dict["digests_sent"]) ?? 0
            self.digestOpens = TeamReadStatus.intValue(dict["digest_opens"]) ?? 0
            self.digestClicks = TeamReadStatus.intValue(dict["digest_clicks"]) ?? 0
        }
    }

    struct FolderRow: Equatable, Identifiable {
        let folderId: Int
        let title: String
        let feedCount: Int
        let storiesReceived: Int
        let storiesRead: Int
        let readPct: Double
        let readMode: String

        var id: Int { folderId }

        init(folderId: Int, title: String, feedCount: Int, storiesReceived: Int, storiesRead: Int,
             readPct: Double, readMode: String = "shared") {
            self.folderId = folderId
            self.title = title
            self.feedCount = feedCount
            self.storiesReceived = storiesReceived
            self.storiesRead = storiesRead
            self.readPct = readPct
            self.readMode = readMode
        }

        init?(json: Any?) {
            guard let dict = json as? [String: Any],
                  let folderId = TeamReadStatus.intValue(dict["folder_id"]) else { return nil }
            self.folderId = folderId
            self.title = (dict["title"] as? String) ?? ""
            self.feedCount = TeamReadStatus.intValue(dict["feed_count"]) ?? 0
            self.storiesReceived = TeamReadStatus.intValue(dict["stories_received"]) ?? 0
            self.storiesRead = TeamReadStatus.intValue(dict["stories_read"]) ?? 0
            self.readPct = (dict["read_pct"] as? NSNumber)?.doubleValue ?? 0
            self.readMode = (dict["read_mode"] as? String) ?? "shared"
        }
    }

    struct TopFeedRow: Equatable, Identifiable {
        let feedId: Int
        let title: String
        let stories: Int

        var id: Int { feedId }

        init(feedId: Int, title: String, stories: Int) {
            self.feedId = feedId
            self.title = title
            self.stories = stories
        }

        init?(json: Any?) {
            guard let dict = json as? [String: Any],
                  let feedId = TeamReadStatus.intValue(dict["feed_id"]) else { return nil }
            self.feedId = feedId
            self.title = (dict["title"] as? String) ?? ""
            self.stories = TeamReadStatus.intValue(dict["stories"]) ?? 0
        }
    }

    struct TeammateRow: Equatable, Identifiable {
        let userId: Int
        let username: String
        let actions: Int
        let claims: Int
        let comments: Int
        let saves: Int

        var id: Int { userId }

        init(userId: Int, username: String, actions: Int = 0, claims: Int = 0, comments: Int = 0, saves: Int = 0) {
            self.userId = userId
            self.username = username
            self.actions = actions
            self.claims = claims
            self.comments = comments
            self.saves = saves
        }

        init?(json: Any?) {
            guard let dict = json as? [String: Any],
                  let userId = TeamReadStatus.intValue(dict["user_id"]),
                  let username = dict["username"] as? String else { return nil }
            self.userId = userId
            self.username = username
            self.actions = TeamReadStatus.intValue(dict["actions"]) ?? 0
            self.claims = TeamReadStatus.intValue(dict["claims"]) ?? 0
            self.comments = TeamReadStatus.intValue(dict["comments"]) ?? 0
            self.saves = TeamReadStatus.intValue(dict["saves"]) ?? 0
        }
    }

    let teamName: String
    let periodStart: String
    let periodEnd: String
    let days: Int
    let branding: BrandingInfo
    let summary: Summary
    let folders: [FolderRow]
    let topFeeds: [TopFeedRow]
    let teammates: [TeammateRow]

    init(teamName: String, periodStart: String, periodEnd: String, days: Int,
         branding: BrandingInfo = BrandingInfo(), summary: Summary = Summary(),
         folders: [FolderRow] = [], topFeeds: [TopFeedRow] = [], teammates: [TeammateRow] = []) {
        self.teamName = teamName
        self.periodStart = periodStart
        self.periodEnd = periodEnd
        self.days = days
        self.branding = branding
        self.summary = summary
        self.folders = folders
        self.topFeeds = topFeeds
        self.teammates = teammates
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let teamName = dict["team_name"] as? String else { return nil }
        self.teamName = teamName
        self.periodStart = (dict["period_start"] as? String) ?? ""
        self.periodEnd = (dict["period_end"] as? String) ?? ""
        self.days = max(1, min(90, TeamReadStatus.intValue(dict["days"]) ?? 7))
        self.branding = BrandingInfo(json: dict["branding"])
        self.summary = Summary(json: dict["summary"])
        self.folders = (dict["folders"] as? [Any] ?? []).compactMap(FolderRow.init(json:))
        self.topFeeds = (dict["top_feeds"] as? [Any] ?? []).compactMap(TopFeedRow.init(json:))
        self.teammates = (dict["teammates"] as? [Any] ?? []).compactMap(TeammateRow.init(json:))
    }
}

/// Per-folder external publishing configuration (GET/POST /team/folders/publish, POST /team/folders/publish/rotate).
struct TeamFolderPublish: Equatable, Identifiable {
    let folderId: Int
    let folderTitle: String
    var publicPageEnabled: Bool
    let publicPageUrl: String?
    var publicPageSlug: String
    var publicPageTitle: String
    var publicPageDescription: String
    var feedEnabled: Bool
    let rssUrl: String?
    let jsonUrl: String?
    var widgetEnabled: Bool
    let widgetUrl: String?
    var widgetTheme: TeamWidgetTheme
    var widgetMaxStories: Int
    var widgetShowSummaries: Bool
    let iframeSnippet: String?
    let scriptSnippet: String?
    let canEdit: Bool

    var id: Int { folderId }

    var activeSurfaceCount: Int {
        (publicPageEnabled ? 1 : 0) + (feedEnabled ? 1 : 0) + (widgetEnabled ? 1 : 0)
    }

    init(folderId: Int, folderTitle: String, publicPageEnabled: Bool = false, publicPageUrl: String? = nil,
         publicPageSlug: String = "", publicPageTitle: String = "", publicPageDescription: String = "",
         feedEnabled: Bool = false, rssUrl: String? = nil, jsonUrl: String? = nil,
         widgetEnabled: Bool = false, widgetUrl: String? = nil, widgetTheme: TeamWidgetTheme = .auto,
         widgetMaxStories: Int = 10, widgetShowSummaries: Bool = true,
         iframeSnippet: String? = nil, scriptSnippet: String? = nil, canEdit: Bool = true) {
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.publicPageEnabled = publicPageEnabled
        self.publicPageUrl = publicPageUrl
        self.publicPageSlug = publicPageSlug
        self.publicPageTitle = publicPageTitle
        self.publicPageDescription = publicPageDescription
        self.feedEnabled = feedEnabled
        self.rssUrl = rssUrl
        self.jsonUrl = jsonUrl
        self.widgetEnabled = widgetEnabled
        self.widgetUrl = widgetUrl
        self.widgetTheme = widgetTheme
        self.widgetMaxStories = widgetMaxStories
        self.widgetShowSummaries = widgetShowSummaries
        self.iframeSnippet = iframeSnippet
        self.scriptSnippet = scriptSnippet
        self.canEdit = canEdit
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let folderId = TeamReadStatus.intValue(dict["folder_id"]) else { return nil }
        self.folderId = folderId
        self.folderTitle = (dict["folder_title"] as? String) ?? ""
        self.publicPageEnabled = (dict["public_page_enabled"] as? NSNumber)?.boolValue == true
        self.publicPageUrl = (dict["public_page_url"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.publicPageSlug = (dict["public_page_slug"] as? String) ?? ""
        self.publicPageTitle = (dict["public_page_title"] as? String) ?? ""
        self.publicPageDescription = (dict["public_page_description"] as? String) ?? ""
        self.feedEnabled = (dict["feed_enabled"] as? NSNumber)?.boolValue == true
        self.rssUrl = (dict["rss_url"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.jsonUrl = (dict["json_url"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.widgetEnabled = (dict["widget_enabled"] as? NSNumber)?.boolValue == true
        self.widgetUrl = (dict["widget_url"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        let themeRaw = ((dict["widget_theme"] as? String) ?? "auto").lowercased()
        self.widgetTheme = TeamWidgetTheme(rawValue: themeRaw) ?? .auto
        self.widgetMaxStories = max(1, min(50, TeamReadStatus.intValue(dict["widget_max_stories"]) ?? 10))
        self.widgetShowSummaries = (dict["widget_show_summaries"] as? NSNumber)?.boolValue ?? true
        self.iframeSnippet = (dict["iframe_snippet"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.scriptSnippet = (dict["script_snippet"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
    }
}

// MARK: - Pure Rules, Validation, Formatting & Request Builders

enum TeamDigestRules {
    static let defaultAccentColor = "#3B6B46"
    static let maxNameLength = 120
    static let maxSenderNameLength = 120
    static let maxIntroNoteLength = 2000
    static let maxLogoUrlLength = 1024
    static let maxRecipients = 200
    static let minStories = 1
    static let maxStories = 50
    static let reportDayOptions = [7, 14, 30]
    static let presetAccentColors = ["#3B6B46", "#2F5D8C", "#7A3E65", "#B45309", "#1F2937"]

    private static let hexColorRegex = try? NSRegularExpression(pattern: "^#[0-9A-Fa-f]{6}$")
    private static let emailRegex = try? NSRegularExpression(pattern: "^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$")
    private static let namedEmailRegex = try? NSRegularExpression(pattern: "^(.*)<([^>]+)>$")
    private static let slugRegex = try? NSRegularExpression(pattern: "^[a-z0-9][a-z0-9-]{0,78}[a-z0-9]?$")

    // MARK: Branding & Enterprise White Label

    /// Whether the hex string matches `#RRGGBB`.
    static func isValidAccentColor(_ hex: String) -> Bool {
        let trimmed = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let hexColorRegex else { return false }
        let range = NSRange(trimmed.startIndex..<trimmed.endIndex, in: trimmed)
        return hexColorRegex.firstMatch(in: trimmed, range: range) != nil
    }

    /// Normalize an accent color input: empty string resets to default (`""`), valid `#rrggbb` uppercases, invalid returns nil.
    static func normalizeAccentColor(_ hex: String) -> String? {
        let trimmed = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return "" }
        guard isValidAccentColor(trimmed) else { return nil }
        return trimmed.uppercased()
    }

    /// Parse `#RRGGBB` into normalized 0..1 RGB components for SwiftUI swatches.
    static func parseHexRGB(_ hex: String) -> (red: Double, green: Double, blue: Double)? {
        let trimmed = hex.trimmingCharacters(in: .whitespacesAndNewlines)
        guard isValidAccentColor(trimmed) else { return nil }
        let digits = String(trimmed.dropFirst())
        guard let value = UInt32(digits, radix: 16) else { return nil }
        return (
            red: Double((value >> 16) & 0xFF) / 255.0,
            green: Double((value >> 8) & 0xFF) / 255.0,
            blue: Double(value & 0xFF) / 255.0
        )
    }

    /// Validate a logo URL (empty allowed, https:// with host <= 1024 chars, or base64 data:image/).
    static func validateLogoUrl(_ raw: String) -> String? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return nil }
        if trimmed.hasPrefix("data:image/") {
            let parts = trimmed.split(separator: ",", maxSplits: 1, omittingEmptySubsequences: false)
            if parts.count == 2, parts[0].contains(";base64"), !parts[1].isEmpty {
                return nil
            }
            return NBLocalization.text("Enter an https image URL or upload a PNG, JPEG, WebP, or GIF under 512 KB.")
        }
        guard trimmed.count <= maxLogoUrlLength,
              let url = URL(string: trimmed),
              url.scheme?.lowercased() == "https",
              let host = url.host, !host.isEmpty else {
            return NBLocalization.text("Enter an https image URL (for example https://example.com/logo.png).")
        }
        return nil
    }

    /// Flat-team principle: every active teammate edits branding, but ONLY Premium Team Enterprise enables White Label.
    static func canToggleWhiteLabel(_ branding: TeamBranding) -> Bool {
        branding.canEdit && branding.whiteLabelEligible
    }

    /// Validate branding fields before POST /team/branding.
    static func validateBranding(logoUrl: String, clearLogo: Bool, accentColor: String, senderName: String,
                                 whiteLabel: Bool, whiteLabelEligible: Bool) -> String? {
        if !clearLogo, let logoErr = validateLogoUrl(logoUrl) {
            return logoErr
        }
        if normalizeAccentColor(accentColor) == nil {
            return NBLocalization.text("Choose a valid hex color such as #3B6B46.")
        }
        let cleanSender = senderName.trimmingCharacters(in: .whitespacesAndNewlines)
        if cleanSender.count > maxSenderNameLength {
            return NBLocalization.text("Sender names can be up to 120 characters.")
        }
        if whiteLabel && !whiteLabelEligible {
            return NBLocalization.text("White label branding is available on Premium Team Enterprise.")
        }
        return nil
    }

    // MARK: Recipients & Digest Validation

    /// Parse comma-, semicolon-, or newline-separated recipients (`email@example.com` or `Name <email@example.com>`).
    static func parseRecipients(_ raw: String) -> (recipients: [TeamParsedRecipient], invalid: [String]) {
        let separators = CharacterSet(charactersIn: ",;\r\n")
        let pieces = raw.components(separatedBy: separators)
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
        var seen: Set<String> = []
        var parsed: [TeamParsedRecipient] = []
        var invalid: [String] = []
        for piece in pieces {
            var name = ""
            var email = piece.lowercased()
            if let namedEmailRegex {
                let ns = piece as NSString
                let range = NSRange(location: 0, length: ns.length)
                if let match = namedEmailRegex.firstMatch(in: piece, range: range), match.numberOfRanges == 3 {
                    let rawName = ns.substring(with: match.range(at: 1))
                        .trimmingCharacters(in: .whitespacesAndNewlines)
                        .trimmingCharacters(in: CharacterSet(charactersIn: "\""))
                    let collapsed = rawName.split(whereSeparator: \.isWhitespace).joined(separator: " ")
                    name = String(collapsed.prefix(maxNameLength))
                    email = ns.substring(with: match.range(at: 2)).trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
                }
            }
            guard !email.isEmpty, email.count <= 254, isValidEmail(email) else {
                invalid.append(piece)
                continue
            }
            if seen.insert(email).inserted {
                parsed.append(TeamParsedRecipient(email: email, name: name))
            }
        }
        return (parsed, invalid)
    }

    static func isValidEmail(_ email: String) -> Bool {
        let trimmed = email.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, trimmed.count <= 254, let emailRegex else { return false }
        let range = NSRange(trimmed.startIndex..<trimmed.endIndex, in: trimmed)
        return emailRegex.firstMatch(in: trimmed, range: range) != nil
    }

    static func formatRecipients(_ recipients: [TeamDigestRecipient]) -> String {
        recipients.map(\.displayLabel).joined(separator: "\n")
    }

    /// Validate a digest draft before POST /team/digests/save.
    static func validateDigest(draft: TeamDigestDraft) -> String? {
        let name = draft.name.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty {
            return NBLocalization.text("Give this digest a name.")
        }
        if name.count > maxNameLength {
            return NBLocalization.text("Digest names can be up to 120 characters.")
        }
        if !(0...6).contains(draft.sendDay) {
            return NBLocalization.text("Choose a valid day of the week.")
        }
        if !(0...23).contains(draft.sendHour) {
            return NBLocalization.text("Choose a send hour between 0 and 23.")
        }
        if !(minStories...maxStories).contains(draft.maxStories) {
            return NBLocalization.text("Maximum stories must be between 1 and 50.")
        }
        let tz = draft.timezone.trimmingCharacters(in: .whitespacesAndNewlines)
        if tz.isEmpty || TimeZone(identifier: tz) == nil {
            return NBLocalization.text("Choose a valid time zone.")
        }
        if draft.introNote.count > maxIntroNoteLength {
            return NBLocalization.text("Intro notes can be up to 2,000 characters.")
        }
        let parsed = parseRecipients(draft.recipientsText)
        if !parsed.invalid.isEmpty {
            return String(format: NBLocalization.text("Check these email addresses: %@"), parsed.invalid.joined(separator: ", "))
        }
        if parsed.recipients.count > maxRecipients {
            return NBLocalization.text("A digest can have up to 200 recipients.")
        }
        return nil
    }

    /// Validate daily AI team briefing settings before POST /team/briefing/settings.
    static func validateBriefingSettings(_ settings: TeamBriefingSettings) -> String? {
        if !(0...23).contains(settings.hour) {
            return NBLocalization.text("Choose a valid hour (0–23) for the team briefing.")
        }
        let tz = settings.timezone.trimmingCharacters(in: .whitespacesAndNewlines)
        if tz.isEmpty || TimeZone(identifier: tz) == nil {
            return NBLocalization.text("Choose a valid time zone.")
        }
        return nil
    }

    /// Validate per-folder publishing inputs before POST /team/folders/publish.
    static func validateFolderPublish(widgetMaxStories: Int, publicPageSlug: String = "") -> String? {
        if !(minStories...maxStories).contains(widgetMaxStories) {
            return NBLocalization.text("Widget max stories must be between 1 and 50.")
        }
        let slug = publicPageSlug.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !slug.isEmpty, let slugRegex {
            let range = NSRange(slug.startIndex..<slug.endIndex, in: slug)
            if slugRegex.firstMatch(in: slug, range: range) == nil {
                return NBLocalization.text("Use lowercase letters, numbers, and hyphens for the public page slug.")
            }
        }
        return nil
    }

    // MARK: Labels, Schedule Summaries & Stats Formatting

    static func layoutLabel(_ layout: TeamDigestLayout) -> String {
        switch layout {
        case .magazine: return NBLocalization.text("Magazine")
        case .compact: return NBLocalization.text("Compact")
        case .executive: return NBLocalization.text("Executive")
        }
    }

    static func layoutDescription(_ layout: TeamDigestLayout) -> String {
        switch layout {
        case .magazine: return NBLocalization.text("Story cards with thumbnails and excerpts.")
        case .compact: return NBLocalization.text("Compact list of headlines and sources.")
        case .executive: return NBLocalization.text("AI executive summary lead followed by curated story cards.")
        }
    }

    static func cadenceLabel(_ cadence: TeamDigestCadence) -> String {
        switch cadence {
        case .daily: return NBLocalization.text("Daily")
        case .weekdays: return NBLocalization.text("Weekdays")
        case .weekly: return NBLocalization.text("Weekly")
        }
    }

    /// Weekday name matching Python's `datetime.weekday()` (0 = Monday ... 6 = Sunday).
    static func weekdayLabel(_ day: Int) -> String {
        switch day {
        case 0: return NBLocalization.text("Monday")
        case 1: return NBLocalization.text("Tuesday")
        case 2: return NBLocalization.text("Wednesday")
        case 3: return NBLocalization.text("Thursday")
        case 4: return NBLocalization.text("Friday")
        case 5: return NBLocalization.text("Saturday")
        case 6: return NBLocalization.text("Sunday")
        default: return NBLocalization.text("Monday")
        }
    }

    static func formatHour(_ hour: Int) -> String {
        let clamped = max(0, min(23, hour))
        return String(format: "%02d:00", clamped)
    }

    /// Human-readable schedule summary for a TeamDigest.
    static func scheduleSummary(cadence: TeamDigestCadence, sendDay: Int, sendHour: Int, timezone: String) -> String {
        let hourText = formatHour(sendHour)
        switch cadence {
        case .daily:
            return String(format: NBLocalization.text("Daily at %1$@ (%2$@)"), hourText, timezone)
        case .weekdays:
            return String(format: NBLocalization.text("Weekdays at %1$@ (%2$@)"), hourText, timezone)
        case .weekly:
            return String(format: NBLocalization.text("Weekly on %1$@ at %2$@ (%3$@)"), weekdayLabel(sendDay), hourText, timezone)
        }
    }

    /// Format a percentage rate cleanly ("0%", "66.7%", "100%").
    static func formatRate(_ rate: Double) -> String {
        let clamped = max(0.0, min(100.0, rate))
        let rounded = (clamped * 10.0).rounded() / 10.0
        if rounded == rounded.rounded() {
            return String(format: "%.0f%%", rounded)
        }
        return String(format: "%.1f%%", rounded)
    }

    /// Concise engagement summary for one digest send row.
    static func sendEngagementSummary(_ send: TeamDigestSendRow) -> String {
        String(
            format: NBLocalization.text("%1$d/%2$d opened (%3$@) · %4$d clicked (%5$@)"),
            send.uniqueOpens,
            send.recipientCount,
            formatRate(send.openRate),
            send.uniqueClicks,
            formatRate(send.clickRate)
        )
    }

    static func reportFormatLabel(_ format: TeamWeeklyReportFormat) -> String {
        switch format {
        case .pdf: return NBLocalization.text("PDF")
        case .xlsx: return NBLocalization.text("Excel (.xlsx)")
        case .csv: return NBLocalization.text("CSV")
        }
    }

    static func widgetThemeLabel(_ theme: TeamWidgetTheme) -> String {
        switch theme {
        case .auto: return NBLocalization.text("Auto")
        case .light: return NBLocalization.text("Light")
        case .dark: return NBLocalization.text("Dark")
        }
    }

    static func publishSurfaceLabel(_ surface: TeamPublishSurface) -> String {
        switch surface {
        case .publicPage: return NBLocalization.text("Public page")
        case .feed: return NBLocalization.text("RSS & JSON feeds")
        case .widget: return NBLocalization.text("Embed widget")
        }
    }

    /// Explicit privacy guarantee displayed alongside per-folder publishing controls.
    static var publishingPrivacyNote: String {
        NBLocalization.text("Published pages, RSS/JSON feeds, and embed widgets include only public story titles, links, and summaries. Team comments, saved notes, read status, claims, and teammate names are never published.")
    }

    // MARK: Weekly Report Export URLs

    /// Relative path for GET /team/reports/weekly/export?team_id=<id>&format=<fmt>&days=<days>.
    static func weeklyReportExportPath(teamId: Int, format: TeamWeeklyReportFormat, days: Int) -> String {
        let clampedDays = max(1, min(90, days))
        return "/team/reports/weekly/export?team_id=\(teamId)&format=\(format.rawValue)&days=\(clampedDays)"
    }

    /// Absolute download URL for a weekly report export given the server base URL.
    static func weeklyReportExportURL(baseURL: String, teamId: Int, format: TeamWeeklyReportFormat, days: Int) -> URL? {
        let trimmed = baseURL.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let cleanBase = trimmed.hasSuffix("/") ? String(trimmed.dropLast()) : trimmed
        return URL(string: cleanBase + weeklyReportExportPath(teamId: teamId, format: format, days: days))
    }

    // MARK: HTML to Plain Text (Briefing Reader)

    /// Convert simple briefing HTML (`<p>`, `<h3>`, `<ul>`, `<li>`, `<br>`, `<strong>`, `<a>`) into crisp readable text.
    static func plainTextFromHTML(_ html: String) -> String {
        guard !html.isEmpty else { return "" }
        var text = html
        let replacements: [(String, String)] = [
            ("(?i)<br\\s*/?>", "\n"),
            ("(?i)</p>", "\n\n"),
            ("(?i)</h[1-6]>", "\n"),
            ("(?i)<h[1-6][^>]*>", "\n"),
            ("(?i)<li[^>]*>", "• "),
            ("(?i)</li>", "\n"),
            ("(?i)</ul>", "\n"),
            ("(?i)<[^>]+>", ""),
        ]
        for (pattern, replacement) in replacements {
            if let regex = try? NSRegularExpression(pattern: pattern) {
                let range = NSRange(text.startIndex..<text.endIndex, in: text)
                text = regex.stringByReplacingMatches(in: text, range: range, withTemplate: replacement)
            }
        }
        let entities: [(String, String)] = [
            ("&nbsp;", " "),
            ("&amp;", "&"),
            ("&lt;", "<"),
            ("&gt;", ">"),
            ("&quot;", "\""),
            ("&#39;", "'"),
            ("&apos;", "'"),
            ("&mdash;", "—"),
            ("&ndash;", "–"),
            ("&hellip;", "…"),
        ]
        for (entity, value) in entities {
            text = text.replacingOccurrences(of: entity, with: value)
        }
        let lines = text.components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
        var collapsed: [String] = []
        var prevBlank = true
        for line in lines {
            if line.isEmpty {
                if !prevBlank {
                    collapsed.append("")
                    prevBlank = true
                }
            } else {
                collapsed.append(line)
                prevBlank = false
            }
        }
        while collapsed.last?.isEmpty == true { collapsed.removeLast() }
        return collapsed.joined(separator: "\n")
    }

    // MARK: Request Builders

    static func brandingGetRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/branding", parameters: ["team_id": String(teamId)])
    }

    static func brandingSaveRequest(teamId: Int, logoUrl: String? = nil, clearLogo: Bool = false,
                                    accentColor: String? = nil, senderName: String? = nil,
                                    whiteLabel: Bool? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if clearLogo {
            params["clear_logo"] = "1"
        } else if let logoUrl {
            params["logo_url"] = logoUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let accentColor {
            params["accent_color"] = normalizeAccentColor(accentColor) ?? accentColor.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let senderName {
            params["sender_name"] = senderName.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let whiteLabel {
            params["white_label"] = whiteLabel ? "1" : "0"
        }
        return TeamMenuRequest(path: "/team/branding", parameters: params)
    }

    static func digestsListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/digests", parameters: ["team_id": String(teamId)])
    }

    static func digestSaveRequest(teamId: Int, draft: TeamDigestDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": draft.name.trimmingCharacters(in: .whitespacesAndNewlines),
            "folder_id": draft.folderId.map(String.init) ?? "",
            "layout": draft.layout.rawValue,
            "cadence": draft.cadence.rawValue,
            "send_day": String(draft.sendDay),
            "send_hour": String(draft.sendHour),
            "timezone": draft.timezone.trimmingCharacters(in: .whitespacesAndNewlines),
            "max_stories": String(draft.maxStories),
            "intro_note": draft.introNote.trimmingCharacters(in: .whitespacesAndNewlines),
            "include_ai_summary": (draft.includeAiSummary || draft.layout == .executive) ? "1" : "0",
            "track_opens_clicks": draft.trackOpensClicks ? "1" : "0",
            "enabled": draft.enabled ? "1" : "0",
            "recipients": draft.recipientsText.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        if let digestId = draft.digestId {
            params["digest_id"] = String(digestId)
        }
        return TeamMenuRequest(path: "/team/digests/save", parameters: params)
    }

    static func digestDeleteRequest(teamId: Int, digestId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/digests/delete",
                        parameters: ["team_id": String(teamId), "digest_id": String(digestId)])
    }

    static func digestPreviewRequest(teamId: Int, digestId: Int? = nil, draft: TeamDigestDraft? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let digestId {
            params["digest_id"] = String(digestId)
        } else if let draft {
            params["name"] = draft.name.trimmingCharacters(in: .whitespacesAndNewlines)
            params["folder_id"] = draft.folderId.map(String.init) ?? ""
            params["layout"] = draft.layout.rawValue
            params["cadence"] = draft.cadence.rawValue
            params["max_stories"] = String(draft.maxStories)
            params["intro_note"] = draft.introNote.trimmingCharacters(in: .whitespacesAndNewlines)
            params["include_ai_summary"] = (draft.includeAiSummary || draft.layout == .executive) ? "1" : "0"
        }
        return TeamMenuRequest(path: "/team/digests/preview", parameters: params)
    }

    static func digestSendRequest(teamId: Int, digestId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/digests/send",
                        parameters: ["team_id": String(teamId), "digest_id": String(digestId)])
    }

    static func digestStatsRequest(teamId: Int, digestId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/digests/stats",
                        parameters: ["team_id": String(teamId), "digest_id": String(digestId)])
    }

    static func briefingGetRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/briefing", parameters: ["team_id": String(teamId)])
    }

    static func briefingSettingsSaveRequest(teamId: Int, settings: TeamBriefingSettings) -> TeamMenuRequest {
        let params: [String: String] = [
            "team_id": String(teamId),
            "enabled": settings.enabled ? "1" : "0",
            "hour": String(settings.hour),
            "timezone": settings.timezone.trimmingCharacters(in: .whitespacesAndNewlines),
            "email_teammates": settings.emailTeammates ? "1" : "0",
        ]
        var lists: [String: [String]] = [:]
        if !settings.folderIds.isEmpty {
            lists["folder_ids"] = settings.folderIds.sorted().map(String.init)
        }
        return TeamMenuRequest(path: "/team/briefing/settings", parameters: params, lists: lists)
    }

    static func briefingGenerateRequest(teamId: Int, sendEmail: Bool? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let sendEmail {
            params["send_email"] = sendEmail ? "1" : "0"
        }
        return TeamMenuRequest(path: "/team/briefing/generate", parameters: params)
    }

    static func weeklyReportRequest(teamId: Int, days: Int = 7) -> TeamMenuRequest {
        let clamped = max(1, min(90, days))
        return TeamMenuRequest(path: "/team/reports/weekly",
                               parameters: ["team_id": String(teamId), "days": String(clamped)])
    }

    static func folderPublishesGetRequest(teamId: Int, folderId: Int? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let folderId {
            params["folder_id"] = String(folderId)
        }
        return TeamMenuRequest(path: "/team/folders/publish", parameters: params)
    }

    static func folderPublishSaveRequest(teamId: Int, publish: TeamFolderPublish) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "folder_id": String(publish.folderId),
            "public_page_enabled": publish.publicPageEnabled ? "1" : "0",
            "public_page_title": publish.publicPageTitle.trimmingCharacters(in: .whitespacesAndNewlines),
            "public_page_description": publish.publicPageDescription.trimmingCharacters(in: .whitespacesAndNewlines),
            "feed_enabled": publish.feedEnabled ? "1" : "0",
            "widget_enabled": publish.widgetEnabled ? "1" : "0",
            "widget_theme": publish.widgetTheme.rawValue,
            "widget_max_stories": String(max(minStories, min(maxStories, publish.widgetMaxStories))),
            "widget_show_summaries": publish.widgetShowSummaries ? "1" : "0",
        ]
        if !publish.publicPageSlug.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            params["public_page_slug"] = publish.publicPageSlug.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        }
        return TeamMenuRequest(path: "/team/folders/publish", parameters: params)
    }

    static func folderPublishRotateRequest(teamId: Int, folderId: Int, surface: TeamPublishSurface) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/folders/publish/rotate",
                        parameters: [
                            "team_id": String(teamId),
                            "folder_id": String(folderId),
                            "surface": surface.rawValue,
                        ])
    }
}

// MARK: - Observable State & Network Client

/// Observable model managing branding, scheduled email digests, daily AI team briefing, weekly reports,
/// and per-folder publishing state for one team (matching TeamAlertsModel style).
@MainActor final class TeamDigestsModel: ObservableObject {
    // Branding
    @Published private(set) var branding: TeamBranding?
    @Published private(set) var brandingLoading = false
    @Published private(set) var brandingSaving = false
    @Published private(set) var brandingError: String?

    // Scheduled email digests
    @Published private(set) var digests: [TeamDigest] = []
    @Published private(set) var digestsLoading = false
    @Published private(set) var digestsError: String?
    @Published private(set) var digestBusyIds: Set<Int> = []
    @Published private(set) var lastSendNotice: String?

    @Published private(set) var preview: TeamDigestPreview?
    @Published private(set) var previewLoading = false
    @Published private(set) var previewError: String?

    @Published private(set) var stats: TeamDigestStats?
    @Published private(set) var statsLoading = false
    @Published private(set) var statsError: String?

    // Daily AI team briefing
    @Published private(set) var briefingSettings: TeamBriefingSettings?
    @Published private(set) var briefings: [TeamBriefingIssue] = []
    @Published private(set) var latestBriefing: TeamBriefingIssue?
    @Published private(set) var briefingLoading = false
    @Published private(set) var briefingSaving = false
    @Published private(set) var briefingGenerating = false
    @Published private(set) var briefingError: String?

    // Weekly report
    @Published private(set) var weeklyReport: TeamWeeklyReport?
    @Published private(set) var weeklyReportDays: Int = 7
    @Published private(set) var weeklyReportLoading = false
    @Published private(set) var weeklyReportError: String?

    // Per-folder publishing
    @Published private(set) var folderPublishes: [TeamFolderPublish] = []
    @Published private(set) var publishesLoading = false
    @Published private(set) var publishBusyFolderIds: Set<Int> = []
    @Published private(set) var publishesError: String?

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func load(teamId: Int) {
        if self.teamId != teamId {
            self.teamId = teamId
            branding = nil
            brandingError = nil
            digests = []
            digestsError = nil
            lastSendNotice = nil
            preview = nil
            previewError = nil
            stats = nil
            statsError = nil
            briefingSettings = nil
            briefings = []
            latestBriefing = nil
            briefingError = nil
            weeklyReport = nil
            weeklyReportError = nil
            folderPublishes = []
            publishesError = nil
        }
        loadBranding(teamId: teamId)
        loadDigests(teamId: teamId)
        loadBriefing(teamId: teamId)
        loadWeeklyReport(teamId: teamId, days: weeklyReportDays)
        loadFolderPublishes(teamId: teamId)
    }

    // MARK: Branding

    func loadBranding(teamId: Int) {
        self.teamId = teamId
        brandingLoading = true
        brandingError = nil
        let req = TeamDigestRules.brandingGetRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.brandingLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamBranding(json: dict["branding"]) else {
                self.brandingError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.branding = parsed
        }
    }

    func saveBranding(logoUrl: String? = nil, clearLogo: Bool = false, accentColor: String? = nil,
                      senderName: String? = nil, whiteLabel: Bool? = nil,
                      completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        let eligible = branding?.whiteLabelEligible ?? false
        if let err = TeamDigestRules.validateBranding(
            logoUrl: logoUrl ?? "",
            clearLogo: clearLogo,
            accentColor: accentColor ?? "",
            senderName: senderName ?? "",
            whiteLabel: whiteLabel ?? false,
            whiteLabelEligible: eligible
        ) {
            brandingError = err
            completion?(err)
            return
        }
        brandingSaving = true
        brandingError = nil
        dialog?.showSaving()
        let req = TeamDigestRules.brandingSaveRequest(
            teamId: teamId,
            logoUrl: logoUrl,
            clearLogo: clearLogo,
            accentColor: accentColor,
            senderName: senderName,
            whiteLabel: whiteLabel
        )
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.brandingSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamBranding(json: dict["branding"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.brandingError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            self.branding = parsed
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    // MARK: Digests

    func loadDigests(teamId: Int) {
        self.teamId = teamId
        digestsLoading = true
        digestsError = nil
        let req = TeamDigestRules.digestsListRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.digestsLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.digestsError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.digests = (dict["digests"] as? [Any] ?? []).compactMap(TeamDigest.init(json:))
            if let parsedBranding = TeamBranding(json: dict["branding"]) {
                self.branding = parsedBranding
            }
        }
    }

    func saveDigest(_ draft: TeamDigestDraft, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamDigestRules.validateDigest(draft: draft) {
            completion?(err)
            return
        }
        if let digestId = draft.digestId { digestBusyIds.insert(digestId) }
        digestsError = nil
        dialog?.showSaving()
        let req = TeamDigestRules.digestSaveRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if let digestId = draft.digestId { self.digestBusyIds.remove(digestId) }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.digestsError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["digests"] as? [Any] {
                self.digests = list.compactMap(TeamDigest.init(json:))
            } else if let saved = TeamDigest(json: dict["digest"]) {
                if let idx = self.digests.firstIndex(where: { $0.id == saved.id }) {
                    self.digests[idx] = saved
                } else {
                    self.digests.append(saved)
                }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    func toggleDigest(_ digest: TeamDigest) {
        var draft = TeamDigestDraft(digest: digest)
        draft.enabled.toggle()
        saveDigest(draft)
    }

    func deleteDigest(digestId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        digestBusyIds.insert(digestId)
        digestsError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamDigestRules.digestDeleteRequest(teamId: teamId, digestId: digestId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.digestBusyIds.remove(digestId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.digestsError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["digests"] as? [Any] {
                self.digests = list.compactMap(TeamDigest.init(json:))
            } else {
                self.digests.removeAll { $0.id == digestId }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }

    func previewDigest(digestId: Int? = nil, draft: TeamDigestDraft? = nil,
                       completion: ((TeamDigestPreview?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        previewLoading = true
        previewError = nil
        preview = nil
        let req = TeamDigestRules.digestPreviewRequest(teamId: teamId, digestId: digestId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.previewLoading = false
            guard let parsed = TeamDigestPreview(json: response) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.previewError = err
                completion?(nil, err)
                return
            }
            self.preview = parsed
            completion?(parsed, nil)
        }
    }

    func sendDigest(digestId: Int, completion: ((TeamDigestSendRow?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        digestBusyIds.insert(digestId)
        digestsError = nil
        lastSendNotice = nil
        dialog?.showSaving(NBLocalization.text("Sending..."))
        let req = TeamDigestRules.digestSendRequest(teamId: teamId, digestId: digestId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.digestBusyIds.remove(digestId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.digestsError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            if let list = dict["digests"] as? [Any] {
                self.digests = list.compactMap(TeamDigest.init(json:))
            }
            let send = TeamDigestSendRow(json: dict["send"])
            if let send {
                self.lastSendNotice = String(
                    format: NBLocalization.text("Sent %1$d stories to %2$d recipients."),
                    send.storyCount,
                    send.recipientCount
                )
            } else {
                self.lastSendNotice = NBLocalization.text("Digest sent.")
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Digest sent"))
            completion?(send, nil)
        }
    }

    func loadDigestStats(digestId: Int, completion: ((TeamDigestStats?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        statsLoading = true
        statsError = nil
        stats = nil
        let req = TeamDigestRules.digestStatsRequest(teamId: teamId, digestId: digestId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.statsLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamDigestStats(json: dict["stats"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.statsError = err
                completion?(nil, err)
                return
            }
            self.stats = parsed
            completion?(parsed, nil)
        }
    }

    // MARK: Daily AI Team Briefing

    func loadBriefing(teamId: Int) {
        self.teamId = teamId
        briefingLoading = true
        briefingError = nil
        let req = TeamDigestRules.briefingGetRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.briefingLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.briefingError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            if let settings = TeamBriefingSettings(json: dict["settings"]) {
                self.briefingSettings = settings
            }
            let list = (dict["briefings"] as? [Any] ?? []).compactMap(TeamBriefingIssue.init(json:))
            self.briefings = list
            self.latestBriefing = TeamBriefingIssue(json: dict["latest"]) ?? list.first
        }
    }

    func saveBriefingSettings(_ settings: TeamBriefingSettings, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamDigestRules.validateBriefingSettings(settings) {
            briefingError = err
            completion?(err)
            return
        }
        briefingSaving = true
        briefingError = nil
        dialog?.showSaving()
        let req = TeamDigestRules.briefingSettingsSaveRequest(teamId: teamId, settings: settings)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.briefingSaving = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let saved = TeamBriefingSettings(json: dict["settings"]) else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.briefingError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            self.briefingSettings = saved
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    func generateBriefing(sendEmail: Bool? = nil, completion: ((TeamBriefingIssue?, String?) -> Void)? = nil) {
        guard let teamId else { return }
        briefingGenerating = true
        briefingError = nil
        dialog?.showSaving(NBLocalization.text("Generating..."))
        let req = TeamDigestRules.briefingGenerateRequest(teamId: teamId, sendEmail: sendEmail)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.briefingGenerating = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.briefingError = err
                self.dialog?.clearStatus()
                completion?(nil, err)
                return
            }
            let list = (dict["briefings"] as? [Any] ?? []).compactMap(TeamBriefingIssue.init(json:))
            let issue = TeamBriefingIssue(json: dict["briefing"]) ?? list.first
            if !list.isEmpty {
                self.briefings = list
            } else if let issue {
                self.briefings.removeAll { $0.id == issue.id }
                self.briefings.insert(issue, at: 0)
            }
            if let issue { self.latestBriefing = issue }
            self.dialog?.showStatus(NBLocalization.text("Briefing ready"))
            completion?(issue, nil)
        }
    }

    // MARK: Weekly Report

    func loadWeeklyReport(teamId: Int? = nil, days: Int? = nil) {
        let targetTeamId = teamId ?? self.teamId
        guard let targetTeamId else { return }
        self.teamId = targetTeamId
        let targetDays = max(1, min(90, days ?? weeklyReportDays))
        weeklyReportDays = targetDays
        weeklyReportLoading = true
        weeklyReportError = nil
        let req = TeamDigestRules.weeklyReportRequest(teamId: targetTeamId, days: targetDays)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == targetTeamId else { return }
            self.weeklyReportLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1,
                  let parsed = TeamWeeklyReport(json: dict["report"]) else {
                self.weeklyReportError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.weeklyReport = parsed
        }
    }

    // MARK: Per-Folder Publishing

    func loadFolderPublishes(teamId: Int, folderId: Int? = nil) {
        self.teamId = teamId
        publishesLoading = true
        publishesError = nil
        let req = TeamDigestRules.folderPublishesGetRequest(teamId: teamId, folderId: folderId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.publishesLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.publishesError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            if let list = dict["publishes"] as? [Any] {
                self.folderPublishes = list.compactMap(TeamFolderPublish.init(json:))
            } else if let single = TeamFolderPublish(json: dict["publish"]) {
                if let idx = self.folderPublishes.firstIndex(where: { $0.folderId == single.folderId }) {
                    self.folderPublishes[idx] = single
                } else {
                    self.folderPublishes.append(single)
                }
            }
        }
    }

    func saveFolderPublish(_ publish: TeamFolderPublish, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamDigestRules.validateFolderPublish(widgetMaxStories: publish.widgetMaxStories,
                                                           publicPageSlug: publish.publicPageSlug) {
            publishesError = err
            completion?(err)
            return
        }
        publishBusyFolderIds.insert(publish.folderId)
        publishesError = nil
        dialog?.showSaving()
        let req = TeamDigestRules.folderPublishSaveRequest(teamId: teamId, publish: publish)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.publishBusyFolderIds.remove(publish.folderId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.publishesError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["publishes"] as? [Any] {
                self.folderPublishes = list.compactMap(TeamFolderPublish.init(json:))
            } else if let updated = TeamFolderPublish(json: dict["publish"]) {
                if let idx = self.folderPublishes.firstIndex(where: { $0.folderId == updated.folderId }) {
                    self.folderPublishes[idx] = updated
                } else {
                    self.folderPublishes.append(updated)
                }
            }
            self.dialog?.markActivityStale()
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    func rotateFolderPublish(folderId: Int, surface: TeamPublishSurface, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        publishBusyFolderIds.insert(folderId)
        publishesError = nil
        dialog?.showSaving(NBLocalization.text("Rotating link..."))
        let req = TeamDigestRules.folderPublishRotateRequest(teamId: teamId, folderId: folderId, surface: surface)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.publishBusyFolderIds.remove(folderId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.publishesError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["publishes"] as? [Any] {
                self.folderPublishes = list.compactMap(TeamFolderPublish.init(json:))
            } else if let updated = TeamFolderPublish(json: dict["publish"]) {
                if let idx = self.folderPublishes.firstIndex(where: { $0.folderId == updated.folderId }) {
                    self.folderPublishes[idx] = updated
                }
            }
            self.dialog?.showStatus(NBLocalization.text("New link ready"))
            completion?(nil)
        }
    }
}
