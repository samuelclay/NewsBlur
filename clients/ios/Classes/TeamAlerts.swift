//
//  TeamAlerts.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamAlerts.swift: Alerts and delivery models, pure validation/formatting rules, request builders, and observable
/// state models for iOS and macOS (Step 19 I1–I3), mirroring apps/team/{quiet_hours,broken_feeds,keyword_alerts,
/// channel_providers,notices}.py and apps/team/views.py.

// MARK: - Models

/// Quiet hours window (team-wide or personal): minute of day 0..1439 in an IANA timezone.
struct TeamQuietHoursWindow: Equatable {
    var startMinute: Int
    var endMinute: Int
    var timezone: String

    init(startMinute: Int = 22 * 60, endMinute: Int = 7 * 60, timezone: String = TimeZone.current.identifier) {
        self.startMinute = startMinute
        self.endMinute = endMinute
        self.timezone = timezone
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let startMinute = TeamReadStatus.intValue(dict["start_minute"]),
              let endMinute = TeamReadStatus.intValue(dict["end_minute"]) else { return nil }
        self.startMinute = startMinute
        self.endMinute = endMinute
        self.timezone = (dict["timezone"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "UTC"
    }
}

/// GET /team/quiet_hours and POST /team/quiet_hours/{team,personal} payload.
struct TeamQuietHoursPayload: Equatable {
    var team: TeamQuietHoursWindow?
    var personal: TeamQuietHoursWindow?
    var canEditTeam: Bool

    init(team: TeamQuietHoursWindow? = nil, personal: TeamQuietHoursWindow? = nil, canEditTeam: Bool = true) {
        self.team = team
        self.personal = personal
        self.canEditTeam = canEditTeam
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        if let code = TeamReadStatus.intValue(dict["code"]), code < 0 { return nil }
        self.team = TeamQuietHoursWindow(json: dict["team"])
        self.personal = TeamQuietHoursWindow(json: dict["personal"])
        self.canEditTeam = (dict["can_edit_team"] as? NSNumber)?.boolValue ?? true
    }
}

/// Active-hours schedule on a notification rule or keyword alert (Mon=1..Sun=64 bitmask, 1..127).
struct TeamActiveSchedule: Equatable {
    var days: Int
    var startMinute: Int
    var endMinute: Int
    var timezone: String

    init(days: Int = TeamAlertRules.weekdaysMask,
         startMinute: Int = 9 * 60,
         endMinute: Int = 17 * 60,
         timezone: String = TimeZone.current.identifier) {
        self.days = days
        self.startMinute = startMinute
        self.endMinute = endMinute
        self.timezone = timezone
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let startMinute = TeamReadStatus.intValue(dict["start_minute"]),
              let endMinute = TeamReadStatus.intValue(dict["end_minute"]) else { return nil }
        self.days = TeamReadStatus.intValue(dict["days"]) ?? TeamAlertRules.allDaysMask
        self.startMinute = startMinute
        self.endMinute = endMinute
        self.timezone = (dict["timezone"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "UTC"
    }
}

/// One unresolved broken or silent team feed alert from GET /team/alerts/settings.
struct TeamBrokenFeedItem: Equatable, Identifiable {
    let id: Int
    let feedId: Int
    let feedTitle: String
    /// "exception" or "silent"
    let reason: String
    let hoursFailing: Int?
    let silentDays: Int?
    let exceptionCode: Int?
    let folders: [String]
    let alertedAt: Int?

    init(id: Int, feedId: Int, feedTitle: String, reason: String, hoursFailing: Int? = nil,
         silentDays: Int? = nil, exceptionCode: Int? = nil, folders: [String] = [], alertedAt: Int? = nil) {
        self.id = id
        self.feedId = feedId
        self.feedTitle = feedTitle
        self.reason = reason
        self.hoursFailing = hoursFailing
        self.silentDays = silentDays
        self.exceptionCode = exceptionCode
        self.folders = folders
        self.alertedAt = alertedAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let feedId = TeamReadStatus.intValue(dict["feed_id"]) else { return nil }
        let details = dict["details"] as? [String: Any] ?? [:]
        self.id = id
        self.feedId = feedId
        let rawTitle = (dict["feed_title"] as? String) ?? (details["feed_title"] as? String) ?? ""
        self.feedTitle = rawTitle.isEmpty ? String(format: NBLocalization.text("Feed #%d"), feedId) : rawTitle
        self.reason = dict["reason"] as? String ?? "exception"
        self.hoursFailing = TeamReadStatus.intValue(details["hours_failing"])
        self.silentDays = TeamReadStatus.intValue(details["silent_days"])
        self.exceptionCode = TeamReadStatus.intValue(details["exception_code"])
        self.folders = (details["folders"] as? [Any] ?? []).compactMap { $0 as? String }
        self.alertedAt = TeamReadStatus.intValue(dict["alerted_at"])
    }
}

/// GET/POST /team/alerts/settings payload.
struct TeamAlertSettings: Equatable {
    var dedupAlerts: Bool
    var brokenFeedAlerts: Bool
    var brokenFeedChannelIds: [Int]
    var canEdit: Bool
    var brokenFeeds: [TeamBrokenFeedItem]

    init(dedupAlerts: Bool = true, brokenFeedAlerts: Bool = true, brokenFeedChannelIds: [Int] = [],
         canEdit: Bool = true, brokenFeeds: [TeamBrokenFeedItem] = []) {
        self.dedupAlerts = dedupAlerts
        self.brokenFeedAlerts = brokenFeedAlerts
        self.brokenFeedChannelIds = brokenFeedChannelIds
        self.canEdit = canEdit
        self.brokenFeeds = brokenFeeds
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any] else { return nil }
        if let code = TeamReadStatus.intValue(dict["code"]), code < 0 { return nil }
        self.dedupAlerts = (dict["dedup_alerts"] as? NSNumber)?.boolValue ?? true
        self.brokenFeedAlerts = (dict["broken_feed_alerts"] as? NSNumber)?.boolValue ?? true
        self.brokenFeedChannelIds = (dict["broken_feed_channel_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.canEdit = (dict["can_edit"] as? NSNumber)?.boolValue ?? true
        self.brokenFeeds = (dict["broken_feeds"] as? [Any] ?? []).compactMap(TeamBrokenFeedItem.init(json:))
    }
}

/// A saved TeamKeywordAlert from GET /team/keyword_alerts or POST /team/keyword_alerts/save.
struct TeamKeywordAlert: Equatable, Identifiable {
    let id: Int
    var name: String
    var query: String
    var isRegex: Bool
    var matchFields: [String]
    var folderId: Int?
    var folderTitle: String?
    var enabled: Bool
    var spikeCount: Int?
    var spikeWindowMinutes: Int?
    var spikeCooldownMinutes: Int
    var audience: String
    var userIds: [Int]
    var phone: Bool
    var browser: Bool
    var email: Bool
    var channelIds: [Int]
    var activeSchedule: TeamActiveSchedule?
    var lastTriggeredAt: Int?

    var isSpike: Bool { (spikeCount ?? 0) >= 2 }

    init(id: Int, name: String, query: String, isRegex: Bool = false, matchFields: [String] = ["title", "text"],
         folderId: Int? = nil, folderTitle: String? = nil, enabled: Bool = true, spikeCount: Int? = nil,
         spikeWindowMinutes: Int? = nil, spikeCooldownMinutes: Int = 60, audience: String = "everyone",
         userIds: [Int] = [], phone: Bool = true, browser: Bool = true, email: Bool = false,
         channelIds: [Int] = [], activeSchedule: TeamActiveSchedule? = nil, lastTriggeredAt: Int? = nil) {
        self.id = id
        self.name = name
        self.query = query
        self.isRegex = isRegex
        self.matchFields = matchFields
        self.folderId = folderId
        self.folderTitle = folderTitle
        self.enabled = enabled
        self.spikeCount = spikeCount
        self.spikeWindowMinutes = spikeWindowMinutes
        self.spikeCooldownMinutes = spikeCooldownMinutes
        self.audience = audience
        self.userIds = userIds
        self.phone = phone
        self.browser = browser
        self.email = email
        self.channelIds = channelIds
        self.activeSchedule = activeSchedule
        self.lastTriggeredAt = lastTriggeredAt
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]),
              let name = dict["name"] as? String else { return nil }
        self.id = id
        self.name = name
        self.query = dict["query"] as? String ?? ""
        self.isRegex = (dict["is_regex"] as? NSNumber)?.boolValue == true
        let parsedFields = (dict["match_fields"] as? [Any] ?? []).compactMap { $0 as? String }
            .filter { TeamAlertRules.matchFields.contains($0) }
        self.matchFields = parsedFields.isEmpty ? ["title", "text"] : parsedFields
        self.folderId = TeamReadStatus.intValue(dict["folder_id"])
        self.folderTitle = (dict["folder_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        self.enabled = (dict["enabled"] as? NSNumber)?.boolValue ?? true
        self.spikeCount = TeamReadStatus.intValue(dict["spike_count"])
        self.spikeWindowMinutes = TeamReadStatus.intValue(dict["spike_window_minutes"])
        self.spikeCooldownMinutes = TeamReadStatus.intValue(dict["spike_cooldown_minutes"]) ?? 60
        self.audience = (dict["audience"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "everyone"
        self.userIds = (dict["user_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.phone = (dict["phone"] as? NSNumber)?.boolValue ?? true
        self.browser = (dict["browser"] as? NSNumber)?.boolValue ?? true
        self.email = (dict["email"] as? NSNumber)?.boolValue ?? false
        self.channelIds = (dict["channel_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.activeSchedule = TeamActiveSchedule(json: dict["active_schedule"])
        self.lastTriggeredAt = TeamReadStatus.intValue(dict["last_triggered_at"])
    }
}

/// Editable draft for creating or updating a TeamKeywordAlert.
struct TeamKeywordAlertDraft: Equatable {
    var alertId: Int? = nil
    var name: String = ""
    var query: String = ""
    var isRegex: Bool = false
    var matchFields: [String] = ["title", "text"]
    var folderId: Int? = nil
    var enabled: Bool = true
    var spikeEnabled: Bool = false
    var spikeCount: Int = 5
    var spikeWindowMinutes: Int = 60
    var spikeCooldownMinutes: Int = 60
    var audience: String = "everyone"
    var userIds: [Int] = []
    var phone: Bool = true
    var browser: Bool = true
    var email: Bool = false
    var channelIds: [Int] = []
    var activeScheduleEnabled: Bool = false
    var activeDays: Int = TeamAlertRules.weekdaysMask
    var activeStartMinute: Int = 9 * 60
    var activeEndMinute: Int = 17 * 60
    var activeTimezone: String = TimeZone.current.identifier

    init() {}

    init(alert: TeamKeywordAlert) {
        self.alertId = alert.id
        self.name = alert.name
        self.query = alert.query
        self.isRegex = alert.isRegex
        self.matchFields = alert.matchFields
        self.folderId = alert.folderId
        self.enabled = alert.enabled
        self.spikeEnabled = alert.isSpike
        self.spikeCount = alert.spikeCount ?? 5
        self.spikeWindowMinutes = alert.spikeWindowMinutes ?? 60
        self.spikeCooldownMinutes = alert.spikeCooldownMinutes
        self.audience = alert.audience
        self.userIds = alert.userIds
        self.phone = alert.phone
        self.browser = alert.browser
        self.email = alert.email
        self.channelIds = alert.channelIds
        if let sched = alert.activeSchedule {
            self.activeScheduleEnabled = true
            self.activeDays = sched.days
            self.activeStartMinute = sched.startMinute
            self.activeEndMinute = sched.endMinute
            self.activeTimezone = sched.timezone
        }
    }
}

/// One row from GET /team/channels/deliveries or POST /team/channels/deliveries/replay.
struct TeamChannelDelivery: Equatable, Identifiable {
    let id: Int
    let deliveryId: String
    let event: String
    let outcome: String
    let httpStatus: Int?
    let attempt: Int
    let durationMs: Int?
    let storyHash: String
    let ruleId: Int?
    let summary: String
    let canReplay: Bool
    let at: Int?

    init(id: Int, deliveryId: String, event: String, outcome: String, httpStatus: Int? = nil,
         attempt: Int = 1, durationMs: Int? = nil, storyHash: String = "", ruleId: Int? = nil,
         summary: String = "", canReplay: Bool = false, at: Int? = nil) {
        self.id = id
        self.deliveryId = deliveryId
        self.event = event
        self.outcome = outcome
        self.httpStatus = httpStatus
        self.attempt = attempt
        self.durationMs = durationMs
        self.storyHash = storyHash
        self.ruleId = ruleId
        self.summary = summary
        self.canReplay = canReplay
        self.at = at
    }

    init?(json: Any?) {
        guard let dict = json as? [String: Any],
              let id = TeamReadStatus.intValue(dict["id"]) else { return nil }
        self.id = id
        self.deliveryId = dict["delivery_id"] as? String ?? ""
        self.event = dict["event"] as? String ?? "story"
        self.outcome = dict["outcome"] as? String ?? "failed"
        self.httpStatus = TeamReadStatus.intValue(dict["http_status"])
        self.attempt = TeamReadStatus.intValue(dict["attempt"]) ?? 1
        self.durationMs = TeamReadStatus.intValue(dict["duration_ms"])
        self.storyHash = dict["story_hash"] as? String ?? ""
        self.ruleId = TeamReadStatus.intValue(dict["rule_id"])
        self.summary = dict["summary"] as? String ?? ""
        self.canReplay = (dict["can_replay"] as? NSNumber)?.boolValue == true
        self.at = TeamReadStatus.intValue(dict["at"])
    }
}

/// The six Step 19 channel providers connected via POST /team/channels/provider.
enum TeamAlertProviderKind: String, CaseIterable, Identifiable, Equatable {
    case discord = "discord"
    case telegram = "telegram"
    case googleChat = "google_chat"
    case pagerduty = "pagerduty"
    case opsgenie = "opsgenie"
    case emailList = "email_list"

    var id: String { rawValue }
}

/// Display metadata and capabilities for one provider channel kind.
struct TeamAlertProviderMetadata: Equatable {
    let kind: TeamAlertProviderKind
    let label: String
    let description: String
    let symbol: String
    let isCritical: Bool
    let verificationNote: String?
}

/// Editable draft for connecting one of TeamAlertProviderKind via POST /team/channels/provider.
struct TeamAlertProviderDraft: Equatable {
    var kind: TeamAlertProviderKind
    var name: String = ""
    var address: String = ""
    var botToken: String = ""
    var chatId: String = ""
    var routingKey: String = ""
    var severity: String = "error"
    var apiKey: String = ""
    var region: String = "us"
    var priority: String = "P2"
    var email: String = ""

    init(kind: TeamAlertProviderKind) {
        self.kind = kind
    }
}

/// Display status badge for a channel delivery log row.
struct TeamDeliveryStatusInfo: Equatable {
    let label: String
    let tone: TeamNotifyTone
}

// MARK: - Pure Rules & Request Builders

enum TeamAlertRules {
    static let allDaysMask = 127
    static let weekdaysMask = 31
    static let weekendsMask = 96
    static let minutesPerDay = 24 * 60
    static let maxNameLength = 120
    static let maxQueryLength = 300
    static let maxChannelNameLength = 80

    static let matchFields = ["title", "text", "tags", "author"]
    static let audiences = ["everyone", "assigned", "on_duty", "chosen", "none"]
    static let pagerdutySeverities = ["critical", "error", "warning", "info"]
    static let opsgenieRegions = ["us", "eu"]
    static let opsgeniePriorities = ["P1", "P2", "P3", "P4", "P5"]

    private static let discordHosts: Set<String> = [
        "discord.com",
        "discordapp.com",
        "ptb.discord.com",
        "canary.discord.com",
    ]
    private static let googleChatHosts: Set<String> = ["chat.googleapis.com"]

    static var dayEntries: [(bit: Int, short: String, full: String)] {
        [
            (1, NBLocalization.text("Mon"), NBLocalization.text("Monday")),
            (2, NBLocalization.text("Tue"), NBLocalization.text("Tuesday")),
            (4, NBLocalization.text("Wed"), NBLocalization.text("Wednesday")),
            (8, NBLocalization.text("Thu"), NBLocalization.text("Thursday")),
            (16, NBLocalization.text("Fri"), NBLocalization.text("Friday")),
            (32, NBLocalization.text("Sat"), NBLocalization.text("Saturday")),
            (64, NBLocalization.text("Sun"), NBLocalization.text("Sunday")),
        ]
    }

    static func commonTimezones(including selected: String? = nil) -> [String] {
        var list = [
            TimeZone.current.identifier,
            "UTC",
            "America/New_York",
            "America/Chicago",
            "America/Denver",
            "America/Los_Angeles",
            "America/Toronto",
            "America/Sao_Paulo",
            "Europe/London",
            "Europe/Paris",
            "Europe/Berlin",
            "Europe/Amsterdam",
            "Asia/Tokyo",
            "Asia/Singapore",
            "Asia/Kolkata",
            "Australia/Sydney",
        ]
        if let selected, !selected.isEmpty, !list.contains(selected) {
            list.insert(selected, at: 0)
        }
        var seen: Set<String> = []
        return list.filter { seen.insert($0).inserted }
    }

    // MARK: Time & Schedule Formatting

    /// Format minute-of-day (0..1439) as 24-hour "HH:MM".
    static func formatMinute(_ minute: Int) -> String {
        let clamped = max(0, min(minutesPerDay - 1, minute))
        let hour = clamped / 60
        let mins = clamped % 60
        return String(format: "%02d:%02d", hour, mins)
    }

    /// Parse "HH:MM" or "H:MM" into minute-of-day (0..1439), or nil if invalid.
    static func parseTime(_ text: String) -> Int? {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = trimmed.split(separator: ":", omittingEmptySubsequences: false)
        guard parts.count == 2,
              parts[0].count >= 1, parts[0].count <= 2,
              parts[1].count == 2,
              parts[0].allSatisfy({ $0.isASCII && $0.isNumber }),
              parts[1].allSatisfy({ $0.isASCII && $0.isNumber }),
              let hour = Int(parts[0]),
              let mins = Int(parts[1]),
              (0...23).contains(hour),
              (0...59).contains(mins) else {
            return nil
        }
        return hour * 60 + mins
    }

    /// Convert minute-of-day to a Date on today's local calendar for SwiftUI DatePicker.
    static func minuteToDate(_ minute: Int, calendar: Calendar = .current) -> Date {
        let clamped = max(0, min(minutesPerDay - 1, minute))
        var components = calendar.dateComponents([.year, .month, .day], from: Date())
        components.hour = clamped / 60
        components.minute = clamped % 60
        components.second = 0
        return calendar.date(from: components) ?? Date()
    }

    /// Extract minute-of-day (0..1439) from a SwiftUI DatePicker Date.
    static func dateToMinute(_ date: Date, calendar: Calendar = .current) -> Int {
        let comps = calendar.dateComponents([.hour, .minute], from: date)
        return max(0, min(minutesPerDay - 1, (comps.hour ?? 0) * 60 + (comps.minute ?? 0)))
    }

    /// Human summary of a Mon=1..Sun=64 day bitmask.
    static func daysSummary(_ mask: Int) -> String {
        let clean = mask & allDaysMask
        if clean == allDaysMask { return NBLocalization.text("Every day") }
        if clean == weekdaysMask { return NBLocalization.text("Weekdays") }
        if clean == weekendsMask { return NBLocalization.text("Weekends") }
        let names = dayEntries.compactMap { (clean & $0.bit) != 0 ? $0.short : nil }
        return names.isEmpty ? NBLocalization.text("No days") : names.joined(separator: ", ")
    }

    /// Summary for a quiet hours window, or "Off" when nil.
    static func quietHoursSummary(_ window: TeamQuietHoursWindow?) -> String {
        guard let window else { return NBLocalization.text("Off") }
        return "\(formatMinute(window.startMinute))–\(formatMinute(window.endMinute)) (\(window.timezone))"
    }

    /// Summary for a rule or keyword alert active-hours schedule, or "Always active" when nil.
    static func activeScheduleSummary(_ schedule: TeamActiveSchedule?) -> String {
        guard let schedule else { return NBLocalization.text("Always active") }
        return "\(daysSummary(schedule.days)), \(formatMinute(schedule.startMinute))–\(formatMinute(schedule.endMinute)) (\(schedule.timezone))"
    }

    // MARK: Validation

    /// Validate a quiet hours or active-hours time window and IANA timezone.
    static func validateWindow(startMinute: Int, endMinute: Int, timezone: String) -> String? {
        guard (0..<minutesPerDay).contains(startMinute),
              (0..<minutesPerDay).contains(endMinute),
              startMinute != endMinute else {
            return NBLocalization.text("Choose valid start and end times that differ.")
        }
        let tz = timezone.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !tz.isEmpty, TimeZone(identifier: tz) != nil else {
            return NBLocalization.text("Choose a valid time zone.")
        }
        return nil
    }

    /// Validate an active-hours schedule (days bitmask 1..127 + valid window + timezone).
    static func validateActiveSchedule(days: Int, startMinute: Int, endMinute: Int, timezone: String) -> String? {
        guard (1...allDaysMask).contains(days) else {
            return NBLocalization.text("Pick at least one day of the week.")
        }
        return validateWindow(startMinute: startMinute, endMinute: endMinute, timezone: timezone)
    }

    /// Validate a keyword or spike alert draft before saving.
    static func validateKeywordAlert(draft: TeamKeywordAlertDraft) -> String? {
        let name = draft.name.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty {
            return NBLocalization.text("Give this alert a name.")
        }
        if name.count > maxNameLength {
            return NBLocalization.text("Alert names can be up to 120 characters.")
        }
        let query = draft.query.trimmingCharacters(in: .whitespacesAndNewlines)
        if query.isEmpty {
            return NBLocalization.text("Enter a keyword or phrase to match.")
        }
        if query.count > maxQueryLength {
            return NBLocalization.text("Queries can be up to 300 characters.")
        }
        if draft.isRegex {
            do {
                _ = try NSRegularExpression(pattern: query, options: [.caseInsensitive])
            } catch {
                return NBLocalization.text("That regular expression isn't valid.")
            }
        }
        let validFields = draft.matchFields.filter { matchFields.contains($0) }
        if validFields.isEmpty {
            return NBLocalization.text("Choose at least one story field to match.")
        }
        if !audiences.contains(draft.audience) {
            return NBLocalization.text("Choose who should receive this alert.")
        }
        if draft.audience == "chosen" && draft.userIds.isEmpty {
            return NBLocalization.text("Choose at least one teammate, or pick another audience.")
        }
        if draft.spikeEnabled {
            if !(2...500).contains(draft.spikeCount) {
                return NBLocalization.text("Spike threshold must be between 2 and 500 stories.")
            }
            if !(5...1440).contains(draft.spikeWindowMinutes) {
                return NBLocalization.text("Spike window must be between 5 and 1,440 minutes.")
            }
            if !(5...1440).contains(draft.spikeCooldownMinutes) {
                return NBLocalization.text("Spike cooldown must be between 5 and 1,440 minutes.")
            }
        }
        if draft.activeScheduleEnabled {
            if let err = validateActiveSchedule(days: draft.activeDays, startMinute: draft.activeStartMinute,
                                                endMinute: draft.activeEndMinute, timezone: draft.activeTimezone) {
                return err
            }
        }
        return nil
    }

    /// Validate provider credentials for POST /team/channels/provider before sending.
    static func validateProvider(draft: TeamAlertProviderDraft) -> String? {
        let name = draft.name.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty || name.count > maxChannelNameLength {
            return NBLocalization.text("Give the channel a name of up to 80 characters.")
        }
        switch draft.kind {
        case .discord:
            let addr = draft.address.trimmingCharacters(in: .whitespacesAndNewlines)
            guard let url = URL(string: addr),
                  url.scheme?.lowercased() == "https",
                  let host = url.host?.lowercased(),
                  discordHosts.contains(host),
                  url.path.hasPrefix("/api/webhooks/") else {
                return NBLocalization.text("Enter a valid Discord webhook URL (https://discord.com/api/webhooks/…).")
            }
        case .googleChat:
            let addr = draft.address.trimmingCharacters(in: .whitespacesAndNewlines)
            guard let url = URL(string: addr),
                  url.scheme?.lowercased() == "https",
                  let host = url.host?.lowercased(),
                  googleChatHosts.contains(host),
                  url.path.contains("/spaces/") else {
                return NBLocalization.text("Enter a valid Google Chat webhook URL (https://chat.googleapis.com/v1/spaces/…).")
            }
        case .telegram:
            let token = draft.botToken.trimmingCharacters(in: .whitespacesAndNewlines)
            let chatId = draft.chatId.trimmingCharacters(in: .whitespacesAndNewlines)
            if token.isEmpty || !token.contains(":") || token.count > 200 {
                return NBLocalization.text("Enter a valid Telegram bot token.")
            }
            let chatRegex = try? NSRegularExpression(pattern: "^-?\\d+$|^@[A-Za-z0-9_]{3,64}$")
            let range = NSRange(chatId.startIndex..<chatId.endIndex, in: chatId)
            if chatId.isEmpty || chatId.count > 64 || chatRegex?.firstMatch(in: chatId, range: range) == nil {
                return NBLocalization.text("Enter a numeric chat ID (e.g. -100123456) or @channel_name.")
            }
        case .pagerduty:
            let key = draft.routingKey.trimmingCharacters(in: .whitespacesAndNewlines)
            if key.count < 16 || key.count > 128 {
                return NBLocalization.text("Enter a PagerDuty Events v2 routing key (16–128 characters).")
            }
            if !pagerdutySeverities.contains(draft.severity.lowercased()) {
                return NBLocalization.text("Choose a valid PagerDuty severity.")
            }
        case .opsgenie:
            let key = draft.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
            if key.count < 16 || key.count > 128 {
                return NBLocalization.text("Enter an Opsgenie API key (16–128 characters).")
            }
            if !opsgenieRegions.contains(draft.region.lowercased()) {
                return NBLocalization.text("Choose a valid Opsgenie region.")
            }
            if !opsgeniePriorities.contains(draft.priority.uppercased()) {
                return NBLocalization.text("Choose a valid Opsgenie priority.")
            }
        case .emailList:
            let email = draft.email.trimmingCharacters(in: .whitespacesAndNewlines)
            let emailRegex = try? NSRegularExpression(pattern: "^[^\\s@]+@[^\\s@]+\\.[^\\s@]{2,}$")
            let range = NSRange(email.startIndex..<email.endIndex, in: email)
            if email.isEmpty || email.count > 254 || emailRegex?.firstMatch(in: email, range: range) == nil {
                return NBLocalization.text("Enter a valid email address.")
            }
        }
        return nil
    }

    // MARK: Summaries, Metadata & Delivery Status

    static func matchFieldLabel(_ field: String) -> String {
        switch field {
        case "title": return NBLocalization.text("Title")
        case "text": return NBLocalization.text("Body")
        case "tags": return NBLocalization.text("Tags")
        case "author": return NBLocalization.text("Author")
        default: return field
        }
    }

    static func audienceLabel(_ audience: String) -> String {
        switch audience {
        case "everyone": return NBLocalization.text("Everyone who sees the folder")
        case "assigned": return NBLocalization.text("Assigned teammates")
        case "on_duty": return NBLocalization.text("Whoever is on duty")
        case "chosen": return NBLocalization.text("Chosen teammates")
        case "none": return NBLocalization.text("Channels only (no teammates)")
        default: return audience
        }
    }

    static func severityLabel(_ severity: String) -> String {
        switch severity.lowercased() {
        case "critical": return NBLocalization.text("Critical")
        case "error": return NBLocalization.text("Error")
        case "warning": return NBLocalization.text("Warning")
        case "info": return NBLocalization.text("Info")
        default: return severity
        }
    }

    static func regionLabel(_ region: String) -> String {
        region.lowercased() == "eu" ? NBLocalization.text("EU") : NBLocalization.text("US")
    }

    /// Concise summary of a keyword or spike alert for list rows.
    static func keywordAlertSummary(_ alert: TeamKeywordAlert) -> String {
        var parts: [String] = []
        let fields = alert.matchFields.map(matchFieldLabel).joined(separator: ", ")
        if alert.isRegex {
            parts.append(String(format: NBLocalization.text("Regex in %@"), fields))
        } else {
            parts.append(String(format: NBLocalization.text("Matches in %@"), fields))
        }
        if let count = alert.spikeCount, count >= 2 {
            let mins = alert.spikeWindowMinutes ?? 60
            parts.append(String(format: NBLocalization.text("Spike: %1$d+ stories in %2$d min"), count, mins))
        }
        if let folderTitle = alert.folderTitle, !folderTitle.isEmpty {
            parts.append(folderTitle)
        } else {
            parts.append(NBLocalization.text("All team folders"))
        }
        if let schedule = alert.activeSchedule {
            parts.append(activeScheduleSummary(schedule))
        }
        return parts.joined(separator: " · ")
    }

    /// Summary line for an active broken or silent team feed.
    static func brokenFeedSummary(_ item: TeamBrokenFeedItem) -> String {
        if item.reason == "silent" {
            let days = item.silentDays ?? 7
            return String(format: NBLocalization.text("No new stories for %d days"), days)
        }
        let hours = item.hoursFailing ?? 24
        if let code = item.exceptionCode, code > 0 {
            return String(format: NBLocalization.text("Failing to fetch for %1$dh (HTTP %2$d)"), hours, code)
        }
        return String(format: NBLocalization.text("Failing to fetch for %dh"), hours)
    }

    /// Metadata for each Step 19 channel provider.
    static func providerMetadata(_ kind: TeamAlertProviderKind) -> TeamAlertProviderMetadata {
        switch kind {
        case .discord:
            return TeamAlertProviderMetadata(
                kind: .discord,
                label: NBLocalization.text("Discord"),
                description: NBLocalization.text("Post stories and alerts to a Discord channel with a webhook."),
                symbol: "bubble.left.and.bubble.right.fill",
                isCritical: false,
                verificationNote: nil
            )
        case .telegram:
            return TeamAlertProviderMetadata(
                kind: .telegram,
                label: NBLocalization.text("Telegram"),
                description: NBLocalization.text("Send stories and alerts to a Telegram group or channel via bot."),
                symbol: "paperplane.fill",
                isCritical: false,
                verificationNote: nil
            )
        case .googleChat:
            return TeamAlertProviderMetadata(
                kind: .googleChat,
                label: NBLocalization.text("Google Chat"),
                description: NBLocalization.text("Post stories and alerts to a Google Chat space with a webhook."),
                symbol: "message.fill",
                isCritical: false,
                verificationNote: nil
            )
        case .pagerduty:
            return TeamAlertProviderMetadata(
                kind: .pagerduty,
                label: NBLocalization.text("PagerDuty"),
                description: NBLocalization.text("Trigger PagerDuty Events v2 incidents. Critical alerts bypass quiet hours."),
                symbol: "bell.badge.fill",
                isCritical: true,
                verificationNote: nil
            )
        case .opsgenie:
            return TeamAlertProviderMetadata(
                kind: .opsgenie,
                label: NBLocalization.text("Opsgenie"),
                description: NBLocalization.text("Create Opsgenie alerts (US or EU). Critical alerts bypass quiet hours."),
                symbol: "exclamationmark.shield.fill",
                isCritical: true,
                verificationNote: nil
            )
        case .emailList:
            return TeamAlertProviderMetadata(
                kind: .emailList,
                label: NBLocalization.text("Email list"),
                description: NBLocalization.text("Send stories and alerts to a mailing list or shared inbox."),
                symbol: "envelope.badge.fill",
                isCritical: false,
                verificationNote: NBLocalization.text("NewsBlur sends a verification link to this address before delivering alerts. Every email includes a one-click unsubscribe link.")
            )
        }
    }

    /// Human label for all 8 TeamChannel kinds.
    static func channelKindLabel(_ kind: String) -> String {
        switch kind {
        case "slack": return NBLocalization.text("Slack")
        case "webhook": return NBLocalization.text("Webhook")
        default:
            if let provider = TeamAlertProviderKind(rawValue: kind) {
                return providerMetadata(provider).label
            }
            return NBLocalization.text("Channel")
        }
    }

    /// SF Symbol name for all 8 TeamChannel kinds.
    static func channelKindSymbol(_ kind: String) -> String {
        switch kind {
        case "slack": return "number"
        case "webhook": return "link"
        default:
            if let provider = TeamAlertProviderKind(rawValue: kind) {
                return providerMetadata(provider).symbol
            }
            return "link"
        }
    }

    /// Safe display subtitle for a provider channel's non-secret configuration (e.g. "PagerDuty · critical").
    static func providerConfigSummary(_ channel: TeamChannel) -> String? {
        guard let provider = TeamAlertProviderKind(rawValue: channel.kind) else { return nil }
        var parts = [providerMetadata(provider).label]
        switch provider {
        case .telegram:
            if let chatId = channel.providerChatId, !chatId.isEmpty {
                parts.append(chatId)
            }
        case .pagerduty:
            if let severity = channel.providerSeverity, !severity.isEmpty {
                parts.append(severityLabel(severity))
            }
        case .opsgenie:
            if let region = channel.providerRegion, !region.isEmpty {
                parts.append(regionLabel(region))
            }
            if let priority = channel.providerPriority, !priority.isEmpty {
                parts.append(priority)
            }
        case .discord, .googleChat, .emailList:
            break
        }
        return parts.joined(separator: " · ")
    }

    /// Outcome label and tone for a persisted channel delivery log row.
    static func deliveryStatus(_ delivery: TeamChannelDelivery) -> TeamDeliveryStatusInfo {
        let outcome = delivery.outcome
        if outcome == "accepted" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Delivered"), tone: .good)
        }
        if outcome == "unverified" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Awaiting verification"), tone: .wait)
        }
        if outcome == "rate_limited" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Rate limited"), tone: .wait)
        }
        if outcome == "unreachable" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Unreachable"), tone: .bad)
        }
        if outcome == "gone" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Gone (410)"), tone: .bad)
        }
        if outcome == "redirect" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Redirect blocked"), tone: .bad)
        }
        if outcome == "too_large" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Too large"), tone: .bad)
        }
        if outcome == "unreadable" {
            return TeamDeliveryStatusInfo(label: NBLocalization.text("Credential unreadable"), tone: .bad)
        }
        if outcome.hasPrefix("http_") {
            let code = String(outcome.dropFirst("http_".count))
            return TeamDeliveryStatusInfo(label: String(format: NBLocalization.text("HTTP %@"), code), tone: .bad)
        }
        return TeamDeliveryStatusInfo(label: NBLocalization.text("Failed"), tone: .bad)
    }

    /// Human label for a delivery log row's event type.
    static func deliveryEventLabel(_ event: String) -> String {
        switch event {
        case "story": return NBLocalization.text("Story")
        case "test": return NBLocalization.text("Test")
        case "replay": return NBLocalization.text("Replay")
        case "keyword": return NBLocalization.text("Keyword")
        case "spike": return NBLocalization.text("Spike")
        case "broken_feed": return NBLocalization.text("Broken feed")
        case "connected": return NBLocalization.text("Connected")
        default: return event
        }
    }

    /// Live toast / inbox copy for Step 19 notice kinds (`keyword_alert`, `spike_alert`, `broken_feed`),
    /// matching apps/team/notices.py _schedule_notice_copy.
    static func noticeCopy(kind: String, text: String?, extra: [String: Any], storyTitle: String?, hasStory: Bool) -> TeamScheduleNoticeCopy? {
        let nonEmptyTitle = (storyTitle?.isEmpty == false) ? storyTitle : nil
        let nonEmptyText = (text?.isEmpty == false) ? text : nil
        switch kind {
        case "keyword_alert":
            let alertName = (extra["alert_name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                ?? (extra["query"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                ?? NBLocalization.text("Keyword alert")
            let title = String(format: NBLocalization.text("Keyword alert: %@"), alertName)
            let body = nonEmptyTitle ?? nonEmptyText ?? NBLocalization.text("A story matched your team keyword alert.")
            return TeamScheduleNoticeCopy(
                title: title,
                body: body,
                actionLabel: hasStory ? NBLocalization.text("Open story") : NBLocalization.text("Open folder")
            )
        case "spike_alert":
            let alertName = (extra["alert_name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                ?? (extra["query"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                ?? NBLocalization.text("Keyword spike")
            let count = TeamReadStatus.intValue(extra["count"]) ?? 0
            let windowMin = TeamReadStatus.intValue(extra["window_minutes"]) ?? 60
            let title = String(format: NBLocalization.text("Spike on %1$@ (%2$d stories in %3$d min)"), alertName, count, windowMin)
            let body = nonEmptyTitle ?? nonEmptyText ?? NBLocalization.text("Unusual burst of matching stories.")
            return TeamScheduleNoticeCopy(
                title: title,
                body: body,
                actionLabel: hasStory ? NBLocalization.text("Open story") : NBLocalization.text("Open folder")
            )
        case "broken_feed":
            let feedTitle = (extra["feed_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                ?? NBLocalization.text("A team feed")
            let reason = extra["reason"] as? String
            let title = reason == "silent"
                ? String(format: NBLocalization.text("%@ has gone quiet"), feedTitle)
                : String(format: NBLocalization.text("%@ is failing to fetch"), feedTitle)
            let body = nonEmptyText ?? NBLocalization.text("Check this feed in your team folders.")
            return TeamScheduleNoticeCopy(
                title: title,
                body: body,
                actionLabel: NBLocalization.text("Open folder")
            )
        default:
            return nil
        }
    }

    // MARK: Request Builders

    static func alertSettingsGetRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/alerts/settings", parameters: ["team_id": String(teamId)])
    }

    static func alertSettingsSaveRequest(teamId: Int, dedupAlerts: Bool? = nil, brokenFeedAlerts: Bool? = nil,
                                         brokenFeedChannelIds: [Int]? = nil) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        var lists: [String: [String]] = [:]
        if let dedupAlerts { params["dedup_alerts"] = dedupAlerts ? "1" : "0" }
        if let brokenFeedAlerts { params["broken_feed_alerts"] = brokenFeedAlerts ? "1" : "0" }
        if let channelIds = brokenFeedChannelIds {
            if channelIds.isEmpty {
                params["broken_feed_channel_ids"] = ""
            } else {
                lists["broken_feed_channel_ids"] = channelIds.map(String.init)
            }
        }
        return TeamMenuRequest(path: "/team/alerts/settings", parameters: params, lists: lists)
    }

    static func quietHoursGetRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/quiet_hours", parameters: ["team_id": String(teamId)])
    }

    static func saveTeamQuietHoursRequest(teamId: Int, window: TeamQuietHoursWindow?) -> TeamMenuRequest {
        quietHoursSaveRequest(path: "/team/quiet_hours/team", teamId: teamId, window: window)
    }

    static func savePersonalQuietHoursRequest(teamId: Int, window: TeamQuietHoursWindow?) -> TeamMenuRequest {
        quietHoursSaveRequest(path: "/team/quiet_hours/personal", teamId: teamId, window: window)
    }

    private static func quietHoursSaveRequest(path: String, teamId: Int, window: TeamQuietHoursWindow?) -> TeamMenuRequest {
        var params = ["team_id": String(teamId)]
        if let window {
            params["start_minute"] = String(window.startMinute)
            params["end_minute"] = String(window.endMinute)
            params["timezone"] = window.timezone
        } else {
            params["start_minute"] = ""
            params["end_minute"] = ""
            params["timezone"] = ""
        }
        return TeamMenuRequest(path: path, parameters: params)
    }

    static func keywordAlertsListRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/keyword_alerts", parameters: ["team_id": String(teamId)])
    }

    static func saveKeywordAlertRequest(teamId: Int, draft: TeamKeywordAlertDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "name": draft.name.trimmingCharacters(in: .whitespacesAndNewlines),
            "query": draft.query.trimmingCharacters(in: .whitespacesAndNewlines),
            "is_regex": draft.isRegex ? "1" : "0",
            "folder_id": draft.folderId.map(String.init) ?? "",
            "enabled": draft.enabled ? "1" : "0",
            "spike_count": draft.spikeEnabled ? String(draft.spikeCount) : "",
            "spike_window_minutes": draft.spikeEnabled ? String(draft.spikeWindowMinutes) : "",
            "spike_cooldown_minutes": String(draft.spikeCooldownMinutes),
            "audience": draft.audience,
            "phone": draft.phone ? "1" : "0",
            "browser": draft.browser ? "1" : "0",
            "email": draft.email ? "1" : "0",
            "active_days": draft.activeScheduleEnabled ? String(draft.activeDays) : "",
            "active_start_minute": draft.activeScheduleEnabled ? String(draft.activeStartMinute) : "",
            "active_end_minute": draft.activeScheduleEnabled ? String(draft.activeEndMinute) : "",
            "active_timezone": draft.activeScheduleEnabled ? draft.activeTimezone : "",
        ]
        if let alertId = draft.alertId {
            params["alert_id"] = String(alertId)
        }
        var lists: [String: [String]] = [:]
        let fields = draft.matchFields.filter { matchFields.contains($0) }
        lists["match_fields"] = fields.isEmpty ? ["title", "text"] : fields
        if draft.audience == "chosen" && !draft.userIds.isEmpty {
            lists["user_ids"] = draft.userIds.map(String.init)
        }
        if !draft.channelIds.isEmpty {
            lists["channel_ids"] = draft.channelIds.map(String.init)
        }
        return TeamMenuRequest(path: "/team/keyword_alerts/save", parameters: params, lists: lists)
    }

    static func deleteKeywordAlertRequest(teamId: Int, alertId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/keyword_alerts/delete",
                        parameters: ["team_id": String(teamId), "alert_id": String(alertId)])
    }

    static func connectProviderChannelRequest(teamId: Int, draft: TeamAlertProviderDraft) -> TeamMenuRequest {
        var params: [String: String] = [
            "team_id": String(teamId),
            "kind": draft.kind.rawValue,
            "name": draft.name.trimmingCharacters(in: .whitespacesAndNewlines),
        ]
        switch draft.kind {
        case .discord, .googleChat:
            params["address"] = draft.address.trimmingCharacters(in: .whitespacesAndNewlines)
        case .telegram:
            params["bot_token"] = draft.botToken.trimmingCharacters(in: .whitespacesAndNewlines)
            params["chat_id"] = draft.chatId.trimmingCharacters(in: .whitespacesAndNewlines)
        case .pagerduty:
            params["routing_key"] = draft.routingKey.trimmingCharacters(in: .whitespacesAndNewlines)
            params["severity"] = draft.severity.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        case .opsgenie:
            params["api_key"] = draft.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
            params["region"] = draft.region.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            params["priority"] = draft.priority.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        case .emailList:
            params["email"] = draft.email.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return TeamMenuRequest(path: "/team/channels/provider", parameters: params)
    }

    static func channelDeliveriesRequest(teamId: Int, channelId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/channels/deliveries",
                        parameters: ["team_id": String(teamId), "channel_id": String(channelId)])
    }

    static func replayDeliveryRequest(teamId: Int, channelId: Int, deliveryId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/channels/deliveries/replay",
                        parameters: [
                            "team_id": String(teamId),
                            "channel_id": String(channelId),
                            "delivery_id": String(deliveryId),
                        ])
    }
}

// MARK: - Observable Models

/// State and API actions for quiet hours, alert settings (dedup + broken feeds), and keyword/spike alerts.
@MainActor final class TeamAlertsModel: ObservableObject {
    @Published private(set) var quietHours: TeamQuietHoursPayload?
    @Published private(set) var quietHoursLoading = false
    @Published private(set) var quietHoursSavingTeam = false
    @Published private(set) var quietHoursSavingPersonal = false
    @Published private(set) var quietHoursError: String?

    @Published private(set) var alertSettings: TeamAlertSettings?
    @Published private(set) var alertSettingsLoading = false
    @Published private(set) var alertSettingsSaving = false
    @Published private(set) var alertSettingsError: String?

    @Published private(set) var keywordAlerts: [TeamKeywordAlert] = []
    @Published private(set) var keywordAlertsLoading = false
    @Published private(set) var keywordAlertsError: String?
    @Published private(set) var keywordAlertBusyIds: Set<Int> = []

    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    private(set) var teamId: Int?

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func load(teamId: Int) {
        if self.teamId != teamId {
            self.teamId = teamId
            quietHours = nil
            alertSettings = nil
            keywordAlerts = []
            quietHoursError = nil
            alertSettingsError = nil
            keywordAlertsError = nil
        }
        loadQuietHours(teamId: teamId)
        loadAlertSettings(teamId: teamId)
        loadKeywordAlerts(teamId: teamId)
    }

    func loadQuietHours(teamId: Int) {
        self.teamId = teamId
        quietHoursLoading = true
        quietHoursError = nil
        let req = TeamAlertRules.quietHoursGetRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.quietHoursLoading = false
            if let payload = TeamQuietHoursPayload(json: response) {
                self.quietHours = payload
            } else {
                self.quietHoursError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
            }
        }
    }

    func loadAlertSettings(teamId: Int) {
        self.teamId = teamId
        alertSettingsLoading = true
        alertSettingsError = nil
        let req = TeamAlertRules.alertSettingsGetRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.alertSettingsLoading = false
            if let parsed = TeamAlertSettings(json: response) {
                self.alertSettings = parsed
            } else {
                self.alertSettingsError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
            }
        }
    }

    func loadKeywordAlerts(teamId: Int) {
        self.teamId = teamId
        keywordAlertsLoading = true
        keywordAlertsError = nil
        let req = TeamAlertRules.keywordAlertsListRequest(teamId: teamId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.keywordAlertsLoading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.keywordAlertsError = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.keywordAlerts = (dict["alerts"] as? [Any] ?? []).compactMap(TeamKeywordAlert.init(json:))
        }
    }

    func saveTeamQuietHours(_ window: TeamQuietHoursWindow?, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let window, let err = TeamAlertRules.validateWindow(startMinute: window.startMinute, endMinute: window.endMinute, timezone: window.timezone) {
            quietHoursError = err
            completion?(err)
            return
        }
        quietHoursSavingTeam = true
        quietHoursError = nil
        dialog?.showSaving()
        let req = TeamAlertRules.saveTeamQuietHoursRequest(teamId: teamId, window: window)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.quietHoursSavingTeam = false
            if let payload = TeamQuietHoursPayload(json: response) {
                self.quietHours = payload
                self.dialog?.showStatus(NBLocalization.text("Saved"))
                completion?(nil)
            } else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.quietHoursError = err
                self.dialog?.clearStatus()
                completion?(err)
            }
        }
    }

    func savePersonalQuietHours(_ window: TeamQuietHoursWindow?, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let window, let err = TeamAlertRules.validateWindow(startMinute: window.startMinute, endMinute: window.endMinute, timezone: window.timezone) {
            quietHoursError = err
            completion?(err)
            return
        }
        quietHoursSavingPersonal = true
        quietHoursError = nil
        dialog?.showSaving()
        let req = TeamAlertRules.savePersonalQuietHoursRequest(teamId: teamId, window: window)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.quietHoursSavingPersonal = false
            if let payload = TeamQuietHoursPayload(json: response) {
                self.quietHours = payload
                self.dialog?.showStatus(NBLocalization.text("Saved"))
                completion?(nil)
            } else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.quietHoursError = err
                self.dialog?.clearStatus()
                completion?(err)
            }
        }
    }

    func saveAlertSettings(dedupAlerts: Bool? = nil, brokenFeedAlerts: Bool? = nil,
                           brokenFeedChannelIds: [Int]? = nil, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        alertSettingsSaving = true
        alertSettingsError = nil
        dialog?.showSaving()
        let req = TeamAlertRules.alertSettingsSaveRequest(teamId: teamId, dedupAlerts: dedupAlerts,
                                                          brokenFeedAlerts: brokenFeedAlerts,
                                                          brokenFeedChannelIds: brokenFeedChannelIds)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.alertSettingsSaving = false
            if let parsed = TeamAlertSettings(json: response) {
                self.alertSettings = parsed
                self.dialog?.showStatus(NBLocalization.text("Saved"))
                completion?(nil)
            } else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.alertSettingsError = err
                self.dialog?.clearStatus()
                completion?(err)
            }
        }
    }

    func saveKeywordAlert(_ draft: TeamKeywordAlertDraft, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        if let err = TeamAlertRules.validateKeywordAlert(draft: draft) {
            completion?(err)
            return
        }
        if let alertId = draft.alertId { keywordAlertBusyIds.insert(alertId) }
        keywordAlertsError = nil
        dialog?.showSaving()
        let req = TeamAlertRules.saveKeywordAlertRequest(teamId: teamId, draft: draft)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            if let alertId = draft.alertId { self.keywordAlertBusyIds.remove(alertId) }
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.keywordAlertsError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["alerts"] as? [Any] {
                self.keywordAlerts = list.compactMap(TeamKeywordAlert.init(json:))
            } else if let saved = TeamKeywordAlert(json: dict["alert"]) {
                if let idx = self.keywordAlerts.firstIndex(where: { $0.id == saved.id }) {
                    self.keywordAlerts[idx] = saved
                } else {
                    self.keywordAlerts.append(saved)
                }
            }
            self.dialog?.showStatus(NBLocalization.text("Saved"))
            completion?(nil)
        }
    }

    func toggleKeywordAlert(_ alert: TeamKeywordAlert) {
        var draft = TeamKeywordAlertDraft(alert: alert)
        draft.enabled.toggle()
        saveKeywordAlert(draft)
    }

    func deleteKeywordAlert(alertId: Int, completion: ((String?) -> Void)? = nil) {
        guard let teamId else { return }
        keywordAlertBusyIds.insert(alertId)
        keywordAlertsError = nil
        dialog?.showSaving(NBLocalization.text("Removing..."))
        let req = TeamAlertRules.deleteKeywordAlertRequest(teamId: teamId, alertId: alertId)
        requests.post(req) { [weak self] response in
            guard let self, self.teamId == teamId else { return }
            self.keywordAlertBusyIds.remove(alertId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.keywordAlertsError = err
                self.dialog?.clearStatus()
                completion?(err)
                return
            }
            if let list = dict["alerts"] as? [Any] {
                self.keywordAlerts = list.compactMap(TeamKeywordAlert.init(json:))
            } else {
                self.keywordAlerts.removeAll { $0.id == alertId }
            }
            self.dialog?.showStatus(NBLocalization.text("Removed"))
            completion?(nil)
        }
    }
}

/// Persisted delivery log state and manual Replay actions for one TeamChannel.
@MainActor final class TeamChannelDeliveriesModel: ObservableObject {
    @Published private(set) var deliveries: [TeamChannelDelivery] = []
    @Published private(set) var loading = false
    @Published private(set) var error: String?
    @Published private(set) var replayingIds: Set<Int> = []
    @Published private(set) var replayStatus: String?

    let requests: TeamRequesting

    init(requests: TeamRequesting) {
        self.requests = requests
    }

    func load(teamId: Int, channelId: Int) {
        loading = true
        error = nil
        let req = TeamAlertRules.channelDeliveriesRequest(teamId: teamId, channelId: channelId)
        requests.get(req.path, req.parameters) { [weak self] response in
            guard let self else { return }
            self.loading = false
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                self.error = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                return
            }
            self.deliveries = (dict["deliveries"] as? [Any] ?? []).compactMap(TeamChannelDelivery.init(json:))
        }
    }

    func replay(teamId: Int, channelId: Int, deliveryId: Int, completion: ((String?) -> Void)? = nil) {
        guard !replayingIds.contains(deliveryId) else { return }
        replayingIds.insert(deliveryId)
        error = nil
        replayStatus = nil
        let req = TeamAlertRules.replayDeliveryRequest(teamId: teamId, channelId: channelId, deliveryId: deliveryId)
        requests.post(req) { [weak self] response in
            guard let self else { return }
            self.replayingIds.remove(deliveryId)
            guard let dict = response as? [String: Any], TeamReadStatus.intValue(dict["code"]) == 1 else {
                let err = TeamDialogRules.refusalMessage(response as? [String: Any] ?? [:])
                self.error = err
                completion?(err)
                return
            }
            if let rows = dict["deliveries"] as? [Any] {
                self.deliveries = rows.compactMap(TeamChannelDelivery.init(json:))
            } else if let replayed = TeamChannelDelivery(json: dict["delivery"]) {
                self.deliveries.insert(replayed, at: 0)
            }
            if let replayed = TeamChannelDelivery(json: dict["delivery"]) {
                let status = TeamAlertRules.deliveryStatus(replayed)
                self.replayStatus = String(format: NBLocalization.text("Replayed: %@"), status.label)
            } else {
                self.replayStatus = NBLocalization.text("Delivery replayed.")
            }
            completion?(nil)
        }
    }
}
