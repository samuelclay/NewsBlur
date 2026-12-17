//
//  TeamNotifications.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamNotifications.swift: what the team dialog's Notifications tab reads and what each part of it says, the web's
/// rules (media/js/newsblur/common/team_notifications.js) without any drawing: the team's rules and limits (GET
/// /team/notifications), the checkup of who they reach (GET /team/notifications/checkup), the owner's limits (POST
/// /team/notifications/limits) and test notifications to teammates (POST and GET /team/notifications/test). Every
/// reason, state and outcome the server sends reads as a sentence; one this doesn't know reads as a plain "Not
/// working." The tab is TeamNotificationsView.swift, and TeamNotifyModel below reads and sends for it.

// MARK: - What the server sends

/// A teammate a rule or a test names, {user_id, username}, or nil for an account deleted since.
struct TeamNotifyWho: Equatable {
    let userId: Int?
    let username: String?

    init?(json: Any?) {
        guard let person = json as? [String: Any] else { return nil }
        userId = TeamReadStatus.intValue(person["user_id"])
        username = (person["username"] as? String).flatMap { $0.isEmpty ? nil : $0 }
    }
}

/// How notifications reach a teammate on one channel (contract section 5): ok, warning or problem, with a reason code
/// and the date the state rests on.
struct TeamNotifyHealth: Equatable {
    var state: String?
    var reason: String?
    var asOf: Date?

    init(state: String?, reason: String?, asOf: Date?) {
        self.state = state
        self.reason = reason
        self.asOf = asOf
    }

    init?(json: Any?) {
        guard let health = json as? [String: Any] else { return nil }
        state = health["state"] as? String
        reason = health["reason"] as? String
        asOf = TeamDialogDates.parse(health["as_of"])
    }

    static func map(_ json: Any?) -> [String: TeamNotifyHealth] {
        var result: [String: TeamNotifyHealth] = [:]
        for (key, value) in json as? [String: Any] ?? [:] {
            if let health = TeamNotifyHealth(json: value) { result[key] = health }
        }
        return result
    }
}

/// A rule's place: a team folder by its titles below the team's top level folder, or a team site with the team
/// folders holding it that the viewer sees.
struct TeamNotifyPlace: Equatable {
    let kind: String
    let folderId: Int?
    let folderPath: [String]
    let feedId: Int?
    let feedTitle: String?
    let folderIds: [Int]

    var isSite: Bool { kind == "site" }

    init?(json: Any?) {
        guard let place = json as? [String: Any], let kind = place["kind"] as? String else { return nil }
        self.kind = kind
        folderId = TeamReadStatus.intValue(place["folder_id"])
        folderPath = (place["folder_path"] as? [Any] ?? []).compactMap { $0 as? String }
        feedId = TeamReadStatus.intValue(place["feed_id"])
        feedTitle = (place["feed_title"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        folderIds = (place["folder_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
    }
}

/// One of the team's notification rules, as the listing gives it.
struct TeamNotifyRule: Equatable, Identifiable {
    let ruleId: Int
    let place: TeamNotifyPlace
    let trigger: String
    let audience: String
    let userIds: [Int]
    let phone: Bool
    let browser: Bool
    let email: Bool
    let frequency: String?
    let required: Bool
    let requiredBy: TeamNotifyWho?
    let requiredDate: Date?
    let setBy: TeamNotifyWho?
    let setDate: Date?
    let changedBy: TeamNotifyWho?
    let changedDate: Date?
    /// Whether the viewer turned the rule, or one of its channels, off for themselves (the listing's choice, null once
    /// nothing is off).
    let hasOwnChoice: Bool
    /// The team channels it also posts to (contract section 8, channel_ids), in the order of GET /team/channels, and
    /// each one's name, kind and status (channels), so a rule says where it posts without the channel list. Both are
    /// empty for a rule that posts to none, and on a server older than team channels.
    let channelIds: [Int]
    let channels: [TeamRuleChannel]
    let escalateMinutes: Int?
    let activeSchedule: TeamActiveSchedule?

    var id: Int { ruleId }

    init?(json: Any?) {
        guard let rule = json as? [String: Any], let ruleId = TeamReadStatus.intValue(rule["rule_id"]),
              let place = TeamNotifyPlace(json: rule["place"]) else { return nil }
        func flag(_ key: String) -> Bool { (rule[key] as? NSNumber)?.boolValue == true }
        self.ruleId = ruleId
        self.place = place
        trigger = rule["trigger"] as? String ?? "off"
        audience = rule["audience"] as? String ?? "everyone"
        userIds = (rule["user_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        phone = flag("phone")
        browser = flag("browser")
        email = flag("email")
        frequency = rule["frequency"] as? String
        required = flag("required")
        requiredBy = TeamNotifyWho(json: rule["required_by"])
        requiredDate = TeamDialogDates.parse(rule["required_date"])
        setBy = TeamNotifyWho(json: rule["set_by"])
        setDate = TeamDialogDates.parse(rule["set_date"])
        changedBy = TeamNotifyWho(json: rule["changed_by"])
        changedDate = TeamDialogDates.parse(rule["changed_date"])
        hasOwnChoice = (rule["choice"] as? [String: Any]).map { choice in
            choice.values.contains { ($0 as? NSNumber)?.boolValue == true }
        } ?? false
        channelIds = (rule["channel_ids"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        channels = (rule["channels"] as? [Any] ?? []).compactMap(TeamRuleChannel.init(json:))
        escalateMinutes = TeamReadStatus.intValue(rule["escalate_minutes"])
        activeSchedule = TeamActiveSchedule(json: rule["active_schedule"])
    }

    /// Whether it sends to any teammate: phone, browser or email.
    var sendsToTeammates: Bool { phone || browser || email }

    func sends(_ channel: String) -> Bool {
        switch channel {
        case "phone": return phone
        case "browser": return browser
        case "email": return email
        default: return false
        }
    }
}

/// One of the owner's limits: the value in force, NewsBlur's default, and the least and most it can be set to.
struct TeamNotifyLimit: Equatable {
    let name: String
    let value: Int
    let defaultValue: Int
    let least: Int
    let most: Int

    var atDefault: Bool { value == defaultValue }

    init?(name: String, json: Any?) {
        guard let limit = json as? [String: Any], let value = TeamReadStatus.intValue(limit["value"]),
              let defaultValue = TeamReadStatus.intValue(limit["default"]), let least = TeamReadStatus.intValue(limit["least"]),
              let most = TeamReadStatus.intValue(limit["most"]) else { return nil }
        self.name = name
        self.value = value
        self.defaultValue = defaultValue
        self.least = least
        self.most = most
    }
}

/// GET /team/notifications, and the answer of POST /team/notifications/limits.
struct TeamNotifyListing: Equatable {
    let rules: [TeamNotifyRule]
    let limits: [String: TeamNotifyLimit]
    let limitsChangedBy: TeamNotifyWho?
    let limitsChangedDate: Date?
    let canSetLimits: Bool

    init?(json: Any?) {
        guard let answer = json as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1,
              let rules = answer["rules"] as? [Any] else { return nil }
        self.rules = rules.compactMap(TeamNotifyRule.init(json:))
        var limits: [String: TeamNotifyLimit] = [:]
        for (name, value) in answer["limits"] as? [String: Any] ?? [:] {
            if let limit = TeamNotifyLimit(name: name, json: value) { limits[name] = limit }
        }
        self.limits = limits
        limitsChangedBy = TeamNotifyWho(json: answer["limits_changed_by"])
        limitsChangedDate = TeamDialogDates.parse(answer["limits_changed_date"])
        canSetLimits = (answer["can_set_limits"] as? NSNumber)?.boolValue == true
    }
}

/// A teammate's cell for one rule in the checkup.
struct TeamNotifyCell: Equatable {
    let kind: String?
    let state: String?
    let channels: [String: TeamNotifyHealth]
    let dropped: [String]
    let until: String?

    init?(json: Any?) {
        guard let cell = json as? [String: Any] else { return nil }
        kind = cell["cell"] as? String
        state = cell["state"] as? String
        channels = TeamNotifyHealth.map(cell["channels"])
        dropped = (cell["dropped"] as? [Any] ?? []).compactMap { $0 as? String }
        until = (cell["until"] as? String).flatMap { $0.isEmpty ? nil : $0 }
    }
}

/// A device a teammate reported, as the checkup gives it to the owner and managers, and to each person on their own row.
struct TeamNotifyDevice: Equatable {
    let platform: String?
    let name: String?
    let state: String?
    let reason: String?
    let reportedDate: Date?
    let reachedDate: Date?

    init?(json: Any?) {
        guard let device = json as? [String: Any] else { return nil }
        platform = device["platform"] as? String
        name = (device["name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        state = device["state"] as? String
        reason = device["reason"] as? String
        reportedDate = TeamDialogDates.parse(device["reported_date"])
        reachedDate = TeamDialogDates.parse(device["reached_date"])
    }
}

/// A row of the checkup: a teammate, how each channel reaches them, their cell for each rule, and their devices where
/// the server gave them (nil where the answer has no devices key).
struct TeamNotifyPerson: Equatable, Identifiable {
    let userId: Int
    let username: String
    let role: String?
    let channels: [String: TeamNotifyHealth]
    let cells: [String: TeamNotifyCell]
    let devices: [TeamNotifyDevice]?

    var id: Int { userId }

    init?(json: Any?) {
        guard let person = json as? [String: Any], let userId = TeamReadStatus.intValue(person["user_id"]) else { return nil }
        self.userId = userId
        username = person["username"] as? String ?? ""
        role = person["role"] as? String
        channels = TeamNotifyHealth.map(person["channels"])
        var cells: [String: TeamNotifyCell] = [:]
        for (key, value) in person["cells"] as? [String: Any] ?? [:] {
            if let cell = TeamNotifyCell(json: value) { cells[key] = cell }
        }
        self.cells = cells
        devices = (person["devices"] as? [Any]).map { $0.compactMap(TeamNotifyDevice.init(json:)) }
    }

    func cell(_ rule: TeamNotifyRule) -> TeamNotifyCell? { cells[String(rule.ruleId)] }
}

/// GET /team/notifications/checkup.
struct TeamNotifyCheckup: Equatable {
    var people: [TeamNotifyPerson]

    init?(json: Any?) {
        guard let answer = json as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1,
              let people = answer["people"] as? [Any] else { return nil }
        self.people = people.compactMap(TeamNotifyPerson.init(json:))
    }

    func person(_ userId: Int) -> TeamNotifyPerson? { people.first { $0.userId == userId } }
}

/// A refused test, or a teammate a test skipped: the server's sentence and when to try again.
struct TeamNotifyRefusal: Equatable {
    let message: String
    let retryDate: Date?
}

/// One delivery of a test: a channel's line or a device's.
struct TeamNotifyTestLine: Equatable {
    var outcome: String?
    var sentDate: Date?
    var ackedDate: Date?
    var shown: Bool?

    init(outcome: String? = nil, sentDate: Date? = nil, ackedDate: Date? = nil, shown: Bool? = nil) {
        self.outcome = outcome
        self.sentDate = sentDate
        self.ackedDate = ackedDate
        self.shown = shown
    }

    init(json: Any?) {
        let line = json as? [String: Any] ?? [:]
        outcome = line["outcome"] as? String
        sentDate = TeamDialogDates.parse(line["sent_date"])
        ackedDate = TeamDialogDates.parse(line["acked_date"])
        shown = (line["shown"] as? NSNumber)?.boolValue
    }
}

struct TeamNotifyTestDevice: Equatable {
    let channel: String
    let platform: String?
    let name: String?
    let line: TeamNotifyTestLine
}

struct TeamNotifyTestRecipient: Equatable {
    let userId: Int?
    let username: String?
    /// False until the server has written the recipient's deliveries; nil when the answer doesn't say.
    let started: Bool?
    let channels: [String: TeamNotifyTestLine]
    /// Each push delivery, only for the owner and managers.
    let devices: [TeamNotifyTestDevice]

    init?(json: Any?) {
        guard let recipient = json as? [String: Any] else { return nil }
        userId = TeamReadStatus.intValue(recipient["user_id"])
        username = (recipient["username"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        started = (recipient["started"] as? NSNumber)?.boolValue
        var channels: [String: TeamNotifyTestLine] = [:]
        for (key, value) in recipient["channels"] as? [String: Any] ?? [:] { channels[key] = TeamNotifyTestLine(json: value) }
        self.channels = channels
        devices = (recipient["devices"] as? [Any] ?? []).compactMap { item in
            guard let device = item as? [String: Any] else { return nil }
            return TeamNotifyTestDevice(channel: device["channel"] as? String ?? "phone", platform: device["platform"] as? String,
                                        name: (device["name"] as? String).flatMap { $0.isEmpty ? nil : $0 },
                                        line: TeamNotifyTestLine(json: device))
        }
    }

    init(waiting who: TeamNotifyWho) {
        userId = who.userId
        username = who.username
        started = false
        channels = [:]
        devices = []
    }
}

/// GET /team/notifications/test: what came of a test sent to teammates.
struct TeamNotifyTestResult: Equatable {
    let createdDate: Date?
    let recipients: [TeamNotifyTestRecipient]

    init?(json: Any?) {
        guard let test = json as? [String: Any] else { return nil }
        createdDate = TeamDialogDates.parse(test["created_date"])
        recipients = (test["recipients"] as? [Any] ?? []).compactMap(TeamNotifyTestRecipient.init(json:))
    }
}

/// POST /team/notifications/test's answer: the test's id, who it went to, and who it skipped and until when.
struct TeamNotifyTestAnswer: Equatable {
    let testId: Int
    let sent: [TeamNotifyWho]
    let skipped: [TeamNotifyRefusal]

    init?(json: Any?) {
        guard let answer = json as? [String: Any], let testId = TeamReadStatus.intValue(answer["test_id"]) else { return nil }
        self.testId = testId
        sent = (answer["sent"] as? [Any] ?? []).compactMap(TeamNotifyWho.init(json:))
        skipped = (answer["skipped"] as? [Any] ?? []).compactMap { item in
            guard let person = item as? [String: Any] else { return nil }
            return TeamNotifyRefusal(message: person["message"] as? String ?? TeamDialogRules.failedMessage,
                                     retryDate: TeamDialogDates.parse(person["retry_date"]))
        }
    }
}

// MARK: - Words for days and times

/// Days and times in the tab, in the reader's own zone and language (reader_team.js notify_formats): "November 28",
/// with the year only when it isn't this year's, and "9:14 AM".
struct TeamNotifyFormats {
    var timeZone: TimeZone = .current
    var now: Date = Date()

    private var locale: Locale { Locale(identifier: TeamReadStatus.language + "@numbers=latn") }

    private var calendar: Calendar {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        return calendar
    }

    func day(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = locale
        formatter.timeZone = timeZone
        let thisYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        formatter.setLocalizedDateFormatFromTemplate(thisYear ? "MMMMd" : "yMMMMd")
        return formatter.string(from: date)
    }

    func time(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = locale
        formatter.timeZone = timeZone
        formatter.setLocalizedDateFormatFromTemplate("jmm")
        return formatter.string(from: date)
    }

    /// Whether the date falls on the same day as now, where the reader is.
    func isToday(_ date: Date) -> Bool {
        calendar.isDate(date, inSameDayAs: now)
    }
}

// MARK: - The rules

/// How a cell, a channel, a device or a test line looks: its colour and mark.
enum TeamNotifyTone: String, Equatable {
    case good, wait, bad, off, blank, none, sending
}

/// What a checkup cell by folder shows.
struct TeamNotifyCellView: Equatable {
    let kind: String?
    let tone: TeamNotifyTone
    /// The word under its mark, or nil for a working or quiet cell.
    let word: String?
}

/// One teammate's cell for one channel in the checkup by channel.
struct TeamNotifyChannelCell: Equatable {
    let channel: String
    let health: TeamNotifyHealth?
    let tone: TeamNotifyTone
    let word: String
    /// The rules that send there.
    let sending: [TeamNotifyRule]
    /// The rules that would send there that the teammate dropped it from or turned off.
    let dropped: [TeamNotifyRule]
    /// Whether any rule would send them something there.
    let used: Bool
    let turnedOff: Bool
}

/// A teammate the callout names: the rules that can't reach them and every reason, once each.
struct TeamNotifyProblem: Equatable {
    let person: TeamNotifyPerson
    let rules: [TeamNotifyRule]
    let reasons: [String]
}

/// A channel line of a cell's or a person's details.
struct TeamNotifyDetailLine: Equatable {
    let tone: TeamNotifyTone
    let label: String
    let sentence: String
}

/// A device in a teammate's details.
struct TeamNotifyDeviceView: Equatable {
    let channel: String
    let tone: TeamNotifyTone
    let name: String
    let platform: String
    let reason: String
    let dates: [String]
}

/// A line of a test's results.
struct TeamNotifyTestLineView: Equatable {
    let tone: TeamNotifyTone
    /// Whether it can't change any more without a device answering.
    let settled: Bool
    let words: String
}

/// The checkup's two layouts.
enum TeamNotifyLayout: String {
    case folders, channels
}

enum TeamNotifyRules {
    /// A rule's channels, in the order the checkup draws them.
    static let channels = ["phone", "browser", "email"]
    /// The limits the Limits group draws, in the order of apps/team/notify_rules.py LIMITS: the three of notifications
    /// to teammates, then the two of posts to team channels (contract section 10, "The team's channel limits").
    static let shownLimits = ["notify_hourly_limit", "notify_fetch_limit", "source_hourly_limit", "channel_hourly_limit",
                              "channel_fetch_limit"]
    /// Every limit, in the order Activity lists them (reader_team.js NOTIFICATION_LIMITS).
    static let allLimits = ["notify_hourly_limit", "notify_fetch_limit", "source_hourly_limit", "channel_hourly_limit",
                            "channel_fetch_limit"]
    /// A push with no acknowledgement this long after it was sent is "not received", and so is a delivery still waiting
    /// to go this long after the test was made (contract section 4). The results are asked for again every pollSeconds
    /// until then.
    static let waitSeconds: TimeInterval = 120
    static let pollSeconds: TimeInterval = 5
    /// Refusals that say the device's token or subscription will never work again (contract section 5).
    static let goneRefusals = ["unregistered", "invalid_token", "expired", "410"]
    /// Where the checkup's layout is kept on the device.
    static let layoutKey = "team_notify_checkup"

    // MARK: Layout

    /// The checkup's layout: by folder unless the person chose by channel on this device.
    static func layout(_ defaults: UserDefaults) -> TeamNotifyLayout {
        defaults.string(forKey: layoutKey) == TeamNotifyLayout.channels.rawValue ? .channels : .folders
    }

    static func layoutTitle(_ layout: TeamNotifyLayout) -> String {
        layout == .folders ? NBLocalization.text("By folder") : NBLocalization.text("By channel")
    }

    // MARK: Places

    /// A rule's place in words: a site by its title, a folder by its own title, and the team's top level folder by the
    /// team's name.
    static func placeName(_ place: TeamNotifyPlace, top: String?) -> String {
        if place.isSite { return place.feedTitle ?? NBLocalization.text("A site") }
        return place.folderPath.last ?? top ?? NBLocalization.text("The team's folders")
    }

    /// The checkup's columns and the rules list, in the order of the team's folders: the top level folder first, each
    /// folder before the folders inside it, and a site's own rule right after the rule of a folder holding it. A site
    /// whose folders have no rule comes after every folder.
    static func columns(_ rules: [TeamNotifyRule]) -> [TeamNotifyRule] {
        func comparePaths(_ a: [String], _ b: [String]) -> Int {
            for (left, right) in zip(a, b) {
                let order = left.localizedCompare(right)
                if order != .orderedSame { return order == .orderedAscending ? -1 : 1 }
            }
            return a.count - b.count
        }
        let folders = rules.filter { $0.place.kind == "folder" }.sorted { a, b in
            let order = comparePaths(a.place.folderPath, b.place.folderPath)
            return order != 0 ? order < 0 : a.ruleId < b.ruleId
        }
        let sites = rules.filter(\.place.isSite).sorted { a, b in
            let order = (a.place.feedTitle ?? "").localizedCompare(b.place.feedTitle ?? "")
            return order != .orderedSame ? order == .orderedAscending : a.ruleId < b.ruleId
        }
        var ordered: [TeamNotifyRule] = []
        for folder in folders {
            ordered.append(folder)
            for site in sites where !ordered.contains(site) && folder.place.folderId.map({ site.place.folderIds.contains($0) }) == true {
                ordered.append(site)
            }
        }
        for site in sites where !ordered.contains(site) { ordered.append(site) }
        return ordered
    }

    // MARK: Cells

    /// A state the contract doesn't name reads as not working.
    static func tone(_ state: String?) -> TeamNotifyTone {
        switch state {
        case "ok": return .good
        case "warning": return .wait
        default: return .bad
        }
    }

    static func toneWord(_ tone: TeamNotifyTone) -> String? {
        switch tone {
        case .good: return NBLocalization.text("Working")
        case .wait: return NBLocalization.text("Nothing sent lately")
        case .bad: return NBLocalization.text("Won't arrive")
        case .off: return NBLocalization.text("Turned off by them")
        default: return nil
        }
    }

    /// What a cell of the checkup by folder shows: a reached cell its state's colour, and a person who turned the rule
    /// off, or dropped every channel it names, the grey "Turned off by them", never red. A rule that isn't for them is
    /// a quiet dash. A red cell names its first reason in a few words.
    static func cellView(_ cell: TeamNotifyCell?) -> TeamNotifyCellView {
        let kind = cell?.kind
        var tone = TeamNotifyTone.blank
        if kind == "reached" { tone = cell?.state.map { Self.tone($0) } ?? .off }
        if kind == "turned_off" || kind == "time_off" || kind == "not_scheduled" { tone = .off }
        var word: String?
        if kind == "time_off" {
            word = NBLocalization.text("On Time off")
        } else if kind == "not_scheduled" {
            word = NBLocalization.text("Not on shift")
        } else if tone == .bad {
            word = firstProblem(cell).map { shortReason($0.channel, $0.health) } ?? toneWord(.bad)
        } else if tone == .off {
            word = toneWord(.off)
        }
        return TeamNotifyCellView(kind: kind, tone: tone, word: word)
    }

    /// The first channel of a reached cell that won't arrive, whose reason a red cell names.
    static func firstProblem(_ cell: TeamNotifyCell?) -> (channel: String, health: TeamNotifyHealth)? {
        for channel in channels {
            if let health = cell?.channels[channel], health.state == "problem" { return (channel, health) }
        }
        return nil
    }

    /// One sentence for a teammate's cell, naming them and the rule's place.
    static func cellSentence(_ cell: TeamNotifyCell?, username: String, place: String) -> String {
        let view = cellView(cell)
        let source: String
        switch view.kind {
        case "not_seeing": source = NBLocalization.text("%1$@ doesn't get %2$@.")
        case "not_included": source = NBLocalization.text("The notifications for %2$@ aren't for %1$@.")
        case "not_covered": source = NBLocalization.text("The notifications for %2$@ send %1$@ nothing now: the rule is off, or a rule nearer each site takes over.")
        case "turned_off": source = NBLocalization.text("%1$@ turned off the notifications for %2$@. It's their choice.")
        case "time_off":
            if let until = cell?.until {
                return String(format: NBLocalization.text("%1$@ is on Time off until %2$@, so team notifications are paused for them."), username, until)
            }
            source = NBLocalization.text("%1$@ is on Time off, so team notifications are paused for them.")
        case "not_scheduled":
            source = NBLocalization.text("%1$@ isn't on shift for %2$@ right now.")
        case "reached":
            switch view.tone {
            case .good: source = NBLocalization.text("%1$@ gets the notifications for %2$@.")
            case .wait: source = NBLocalization.text("%1$@ is set up for the notifications for %2$@, but nothing was sent or confirmed in the last 7 days.")
            case .off: source = NBLocalization.text("%1$@ turned off every way the notifications for %2$@ are sent. It's their choice.")
            default: source = NBLocalization.text("%1$@ won't get the notifications for %2$@.")
            }
        default: source = NBLocalization.text("There is nothing to show for %1$@ and %2$@.")
        }
        return String(format: source, username, place)
    }

    /// The channels a rule names, each with the person's state for it or that they dropped it. A rule they turned off
    /// is off on every channel.
    static func cellChannels(_ rule: TeamNotifyRule, _ cell: TeamNotifyCell?) -> [(channel: String, dropped: Bool, health: TeamNotifyHealth?)] {
        channels.filter(rule.sends).map { channel in
            let dropped = cell?.kind == "turned_off" || cell?.dropped.contains(channel) == true
            return (channel, dropped, dropped ? nil : cell?.channels[channel])
        }
    }

    /// The lines of a cell's details: each channel the rule names, its state and reason, or that they dropped it.
    static func cellLines(_ rule: TeamNotifyRule, _ cell: TeamNotifyCell?, username: String, place: String,
                          fmt: TeamNotifyFormats) -> [TeamNotifyDetailLine] {
        cellChannels(rule, cell).map { item in
            item.dropped ?
                TeamNotifyDetailLine(tone: .off, label: channelName(item.channel), sentence: droppedSentence(item.channel, username: username, places: place)) :
                TeamNotifyDetailLine(tone: item.health.map { tone($0.state) } ?? .bad, label: channelName(item.channel),
                                     sentence: reasonSentence(item.channel, item.health, fmt: fmt))
        }
    }

    /// A channel a teammate dropped from some rules, as a sentence naming them and the places it is off for. It is
    /// their choice, never a problem (design 2, 4.3).
    static func droppedSentence(_ channel: String, username: String, places: String) -> String {
        let source: String
        switch channel {
        case "browser": source = NBLocalization.text("Browser is off for %1$@, at %2$@'s choice.")
        case "email": source = NBLocalization.text("Email is off for %1$@, at %2$@'s choice.")
        default: source = NBLocalization.text("Phone is off for %1$@, at %2$@'s choice.")
        }
        return String(format: source, places, username)
    }

    // MARK: Reasons

    static func channelName(_ channel: String) -> String {
        switch channel {
        case "browser": return NBLocalization.text("Browser")
        case "email": return NBLocalization.text("Email")
        default: return NBLocalization.text("Phone")
        }
    }

    /// A sentence for each reason a channel or a device has its state (contract sections 5 and 8), worded for the
    /// channel where that matters. A reason the contract doesn't name reads as a plain "Not working."
    static func reasonSentence(_ channel: String, _ health: TeamNotifyHealth?, fmt: TeamNotifyFormats) -> String {
        let day = health?.asOf.map(fmt.day)
        let browser = channel == "browser"
        switch health?.reason {
        case nil:
            if health?.state != "ok" { return NBLocalization.text("Not working.") }
            if channel == "email" { return NBLocalization.text("Notification emails go out as usual.") }
            return day.map { String(format: NBLocalization.text("The last notification went out, or a test was confirmed, on %@."), $0) } ??
                NBLocalization.text("Working.")
        case "no_device":
            return browser ? NBLocalization.text("No browser has notifications from NewsBlur turned on.") :
                NBLocalization.text("No phone or tablet with the NewsBlur app is set up for notifications.")
        case "permission_denied":
            return browser ? NBLocalization.text("The browser blocks notifications from NewsBlur.") :
                NBLocalization.text("Notifications for NewsBlur are turned off in the device's settings.")
        case "app_off":
            return NBLocalization.text("Notifications are turned off in the NewsBlur app's own settings.")
        case "push_unregistered":
            return browser ? NBLocalization.text("The browser ended its notification subscription. Turning notifications on again in that browser sets it up.") :
                NBLocalization.text("The device stopped taking notifications. Opening the NewsBlur app on it sets them up again.")
        case "push_unavailable":
            return browser ? NBLocalization.text("Notifications aren't turned on in this browser.") :
                NBLocalization.text("This copy of the NewsBlur app can't get notifications.")
        case "permission_not_asked":
            return browser ? NBLocalization.text("This browser hasn't been asked to allow notifications yet.") :
                NBLocalization.text("The NewsBlur app hasn't asked for permission to send notifications yet.")
        case "nothing_delivered_yet":
            return NBLocalization.text("Set up, but nothing was sent or confirmed in the last 7 days.")
        case "not_reported_since":
            return day.map { String(format: NBLocalization.text("The device hasn't checked in since %@."), $0) } ??
                NBLocalization.text("The device hasn't checked in for more than 14 days.")
        case "not_seen_90_days":
            return day.map { String(format: NBLocalization.text("Not on NewsBlur since %@, and NewsBlur stops notifying after 90 days away."), $0) } ??
                NBLocalization.text("Not on NewsBlur in more than 90 days, and NewsBlur stops notifying after 90 days away.")
        case "no_email_address":
            return NBLocalization.text("The account has no email address.")
        case "email_limit_reached":
            return NBLocalization.text("Today's 20 notification emails are used up. More go out tomorrow.")
        default:
            return NBLocalization.text("Not working.")
        }
    }

    /// The same reasons in a few words, for a cell.
    static func shortReason(_ channel: String, _ health: TeamNotifyHealth?) -> String {
        let browser = channel == "browser"
        guard let reason = health?.reason else {
            return health?.state == "ok" ? NBLocalization.text("Working") : NBLocalization.text("Not working")
        }
        switch reason {
        case "no_device": return browser ? NBLocalization.text("No browser") : NBLocalization.text("No phone")
        case "permission_denied": return browser ? NBLocalization.text("Blocked") : NBLocalization.text("Off in settings")
        case "app_off": return NBLocalization.text("Off in the app")
        case "push_unregistered": return NBLocalization.text("Stopped working")
        case "push_unavailable": return browser ? NBLocalization.text("Not turned on") : NBLocalization.text("Can't get them")
        case "permission_not_asked": return NBLocalization.text("Not asked yet")
        case "nothing_delivered_yet": return NBLocalization.text("Nothing sent lately")
        case "not_reported_since": return NBLocalization.text("Not checked in")
        case "not_seen_90_days": return NBLocalization.text("Away 90 days")
        case "no_email_address": return NBLocalization.text("No address")
        case "email_limit_reached": return NBLocalization.text("Today's 20 used")
        default: return NBLocalization.text("Not working")
        }
    }

    // MARK: By channel

    /// One teammate's cell for one channel in the checkup by channel: their state on it, unless every rule that would
    /// send there has it dropped or turned off, which is the grey "Turned off by them", never red (decision 22). A
    /// channel no rule sends them anything on is faded.
    static func channelCell(_ person: TeamNotifyPerson, channel: String, rules: [TeamNotifyRule]) -> TeamNotifyChannelCell {
        let health = person.channels[channel]
        var sending: [TeamNotifyRule] = []
        var dropped: [TeamNotifyRule] = []
        for rule in rules where rule.sends(channel) {
            guard let cell = person.cell(rule) else { continue }
            if cell.kind == "turned_off" || (cell.kind == "reached" && cell.dropped.contains(channel)) {
                dropped.append(rule)
            } else if cell.kind == "reached", cell.channels[channel] != nil {
                sending.append(rule)
            }
        }
        let used = !sending.isEmpty || !dropped.isEmpty
        let turnedOff = used && sending.isEmpty
        let tone: TeamNotifyTone = turnedOff ? .off : health.map { Self.tone($0.state) } ?? .bad
        return TeamNotifyChannelCell(channel: channel, health: health, tone: tone,
                                     word: turnedOff ? toneWord(.off) ?? "" : shortReason(channel, health),
                                     sending: sending, dropped: dropped, used: used, turnedOff: turnedOff)
    }

    /// The rules that reach a teammate, or that they turned off, for the end of their row in the checkup by channel.
    static func reaching(_ person: TeamNotifyPerson, rules: [TeamNotifyRule]) -> [TeamNotifyRule] {
        rules.filter { rule in
            let kind = person.cell(rule)?.kind
            return kind == "reached" || kind == "turned_off"
        }
    }

    // MARK: Callout

    /// The teammates a rule can't reach right now: anyone with a cell whose every channel won't arrive (a reached cell's
    /// state is its least severe channel's, so one working channel is enough). A channel they dropped is their choice
    /// and never counts. Each comes with those rules and the reasons, once each.
    static func callout(_ checkup: TeamNotifyCheckup, rules: [TeamNotifyRule], fmt: TeamNotifyFormats) -> [TeamNotifyProblem] {
        checkup.people.compactMap { person in
            var places: [TeamNotifyRule] = []
            var reasons: [String] = []
            for rule in rules {
                guard let cell = person.cell(rule), cell.kind == "reached", cell.state == "problem" else { continue }
                places.append(rule)
                for channel in channels {
                    guard let health = cell.channels[channel], health.state == "problem" else { continue }
                    let sentence = reasonSentence(channel, health, fmt: fmt)
                    if !reasons.contains(sentence) { reasons.append(sentence) }
                }
            }
            return places.isEmpty ? nil : TeamNotifyProblem(person: person, rules: places, reasons: reasons)
        }
    }

    static func calloutTitle(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ teammates won't get some team notifications"), [NSNumber(value: count)])
    }

    /// A callout line: who won't get which places, the name in bold.
    static func calloutLine(_ problem: TeamNotifyProblem, own: Bool, top: String?) -> TeamSentence {
        let places = TeamSentence.Argument.text(TeamReadStatus.listNames(problem.rules.map { placeName($0.place, top: top) }))
        let sentence = own ? TeamSentence(format: NBLocalization.text("You won't get %@."), arguments: [places]) :
            TeamSentence(format: NBLocalization.text("%1$@ won't get %2$@."), arguments: [.name(problem.person.username), places])
        return TeamSentence(format: sentence.format, arguments: sentence.arguments, following: [problem.reasons.joined(separator: " ")])
    }

    static func testButton(own: Bool, username: String) -> String {
        own ? NBLocalization.text("Send yourself a test") : String(format: NBLocalization.text("Send %@ a test"), username)
    }

    // MARK: Details

    /// A teammate's details: how each channel reaches them.
    static func personLines(_ person: TeamNotifyPerson, fmt: TeamNotifyFormats) -> [TeamNotifyDetailLine] {
        channels.map { channel in
            let health = person.channels[channel]
            return TeamNotifyDetailLine(tone: health.map { tone($0.state) } ?? .bad, label: channelName(channel),
                                        sentence: reasonSentence(channel, health, fmt: fmt))
        }
    }

    static func personTitle(_ person: TeamNotifyPerson, own: Bool) -> String {
        own ? NBLocalization.text("How notifications reach you") :
            String(format: NBLocalization.text("How notifications reach %@"), person.username)
    }

    static func channelTitle(_ channel: String, username: String, own: Bool) -> String {
        switch (channel, own) {
        case ("browser", true): return NBLocalization.text("Your browser")
        case ("email", true): return NBLocalization.text("Your email")
        case (_, true): return NBLocalization.text("Your phone")
        case ("browser", false): return String(format: NBLocalization.text("%@'s browser"), username)
        case ("email", false): return String(format: NBLocalization.text("%@'s email"), username)
        default: return String(format: NBLocalization.text("%@'s phone"), username)
        }
    }

    /// One channel's details in the checkup by channel: its state and reason, the rules that send there, and those
    /// the teammate dropped it from.
    static func channelLines(_ cell: TeamNotifyChannelCell, username: String, top: String?, fmt: TeamNotifyFormats) -> (line: TeamNotifyDetailLine, notes: [String]) {
        func names(_ rules: [TeamNotifyRule]) -> String { TeamReadStatus.listNames(rules.map { placeName($0.place, top: top) }) }
        var notes: [String] = []
        if !cell.sending.isEmpty {
            notes.append(String(format: NBLocalization.text("The notifications for %@ come here."), names(cell.sending)))
        }
        if !cell.dropped.isEmpty {
            notes.append(droppedSentence(cell.channel, username: username, places: names(cell.dropped)))
        }
        let line = TeamNotifyDetailLine(tone: cell.health.map { tone($0.state) } ?? .bad, label: channelName(cell.channel),
                                        sentence: reasonSentence(cell.channel, cell.health, fmt: fmt))
        return (line, notes)
    }

    /// The devices a teammate's details list: only where the server sent them (contract section 8, devices), the owner
    /// and managers every row's and a member their own; for a channel's details, that channel's alone. Nil shows no
    /// devices list at all.
    static func devices(_ person: TeamNotifyPerson, channel: String?) -> [TeamNotifyDevice]? {
        guard let devices = person.devices else { return nil }
        guard let channel else { return devices }
        if channel == "email" { return nil }
        return devices.filter { deviceChannel($0.platform) == channel }
    }

    static func platformName(_ platform: String?) -> String {
        switch platform {
        case "ios": return NBLocalization.text("iPhone or iPad")
        case "mac": return NBLocalization.text("Mac")
        case "android": return NBLocalization.text("Android")
        case "web": return NBLocalization.text("Browser")
        default: return NBLocalization.text("Device")
        }
    }

    /// The channel a device's notifications count toward: phone is the iOS, macOS and Android apps, browser the web.
    static func deviceChannel(_ platform: String?) -> String {
        platform == "web" ? "browser" : "phone"
    }

    /// A device as the details draw it: its state and reason, and when it last checked in and was last reached. Its
    /// state rests on its last reach when it works and on its last report otherwise (contract section 5, as_of).
    static func deviceView(_ device: TeamNotifyDevice, fmt: TeamNotifyFormats) -> TeamNotifyDeviceView {
        let channel = deviceChannel(device.platform)
        let asOf = device.state == "ok" ? device.reachedDate : device.reportedDate
        var dates: [String] = []
        if let reported = device.reportedDate { dates.append(String(format: NBLocalization.text("Last checked in on %@."), fmt.day(reported))) }
        dates.append(device.reachedDate.map { String(format: NBLocalization.text("Last reached on %@."), fmt.day($0)) } ??
            NBLocalization.text("Nothing has reached it yet."))
        return TeamNotifyDeviceView(channel: channel, tone: tone(device.state), name: device.name ?? platformName(device.platform),
                                    platform: platformName(device.platform),
                                    reason: reasonSentence(channel, TeamNotifyHealth(state: device.state, reason: device.reason, asOf: asOf), fmt: fmt),
                                    dates: dates)
    }

    // MARK: The legend

    /// The key under the checkup, each line a whole sentence. A dash is drawn only by folder, where a rule may not be
    /// for someone.
    static func legend(byFolder: Bool) -> [(tone: TeamNotifyTone, text: String)] {
        var items: [(TeamNotifyTone, String)] = [
            (.good, NBLocalization.text("Working: the last one went out, or a test was confirmed.")),
            (.wait, NBLocalization.text("Nothing sent lately: set up, but nothing sent or confirmed in 7 days.")),
            (.bad, NBLocalization.text("Won't arrive: open it to see why.")),
            (.off, NBLocalization.text("Turned off by them: their own choice, never a problem.")),
        ]
        if byFolder { items.append((.blank, NBLocalization.text("A dash: the rule isn't for them."))) }
        return items
    }

    // MARK: The rules list

    /// What a rule sends, as whole sentences: what starts it, where it goes, how often, and who it is for. An off rule
    /// sends nothing, so it is said in one sentence. names words chosen teammates by id.
    static func ruleSentences(_ rule: TeamNotifyRule, names: ([Int]) -> String) -> [String] {
        let site = rule.place.isSite
        if rule.trigger == "off" {
            return [site ? NBLocalization.text("Off for this site, which quiets the rules of its folders here.") :
                NBLocalization.text("Off for this folder and the folders inside it, which quiets the rules of the folders above it here.")]
        }
        var sentences = [rule.trigger == "focus" ? NBLocalization.text("Only Focus stories.") : NBLocalization.text("Every new story.")]
        // TeamNotifications.swift: a rule that sends to no teammate and posts to a team channel is a rule for channels
        // alone (contract section 8), never one sent nowhere, and who it is for says nothing of it.
        let channelsOnly = !rule.sendsToTeammates && !rule.channels.isEmpty
        switch (rule.phone, rule.browser, rule.email) {
        case (true, false, false): sentences.append(NBLocalization.text("Sent to phones."))
        case (false, true, false): sentences.append(NBLocalization.text("Sent to browsers."))
        case (false, false, true): sentences.append(NBLocalization.text("Sent by email."))
        case (true, true, false): sentences.append(NBLocalization.text("Sent to phones and browsers."))
        case (true, false, true): sentences.append(NBLocalization.text("Sent to phones and by email."))
        case (false, true, true): sentences.append(NBLocalization.text("Sent to browsers and by email."))
        case (true, true, true): sentences.append(NBLocalization.text("Sent to phones and browsers, and by email."))
        case (false, false, false):
            sentences.append(channelsOnly ? postedOnlySentence(rule) : NBLocalization.text("Sent nowhere until a way to send it is chosen."))
        }
        if rule.sendsToTeammates, let also = alsoPostedSentence(rule) { sentences.append(also) }
        switch rule.frequency {
        case "min_15": sentences.append(NBLocalization.text("The first story arrives at once, then one summary every 15 minutes."))
        case "hour_1": sentences.append(NBLocalization.text("The first story arrives at once, then one summary an hour."))
        case "hour_6": sentences.append(NBLocalization.text("The first story arrives at once, then one summary every 6 hours."))
        case "hour_12": sentences.append(NBLocalization.text("The first story arrives at once, then one summary every 12 hours."))
        case "hour_24": sentences.append(NBLocalization.text("The first story arrives at once, then one summary a day."))
        default: sentences.append(NBLocalization.text("Each story arrives as it comes."))
        }
        if let schedule = rule.activeSchedule {
            sentences.append(String(format: NBLocalization.text("Active %@."), TeamAlertRules.activeScheduleSummary(schedule)))
        }
        if channelsOnly { return sentences }
        switch rule.audience {
        case "chosen":
            let chosen = names(rule.userIds)
            sentences.append(chosen.isEmpty ? NBLocalization.text("For chosen teammates, none of whom get it now.") :
                String(format: NBLocalization.text("For %@."), chosen))
        case "on_duty":
            sentences.append(NBLocalization.text("For whoever is on duty."))
        case "assigned":
            sentences.append(site ? NBLocalization.text("For the teammates assigned to its folders.") :
                NBLocalization.text("For the teammates assigned to this folder."))
        default:
            sentences.append(site ? NBLocalization.text("For everyone who gets this site.") : NBLocalization.text("For everyone who gets this folder."))
        }
        if let mins = rule.escalateMinutes {
            sentences.append(String(format: NBLocalization.text("If nobody reads it within %d minutes, notify the team."), mins))
        }
        return sentences
    }

    /// "Posted only to the channel Newsroom wall, and sent to no teammate." for a rule for channels alone, by the
    /// names the listing gives its channels (team_notifications.js rule_sentences).
    static func postedOnlySentence(_ rule: TeamNotifyRule) -> String {
        let names = rule.channels.map(\.name)
        return TeamReadStatus.plural(NBLocalization.text("Posted only to the channels %2$@, and sent to no teammate."),
                                     [NSNumber(value: names.count), TeamReadStatus.listNames(names)])
    }

    /// "Also posted to the channels Newsroom wall and #courts-alerts." for a rule that sends to teammates too, or nil
    /// for one that posts to no channel (team_notifications.js channels_sentence).
    static func alsoPostedSentence(_ rule: TeamNotifyRule) -> String? {
        let names = rule.channels.map(\.name)
        guard !names.isEmpty else { return nil }
        return TeamReadStatus.plural(NBLocalization.text("Also posted to the channels %2$@."),
                                     [NSNumber(value: names.count), TeamReadStatus.listNames(names)])
    }

    /// Where a rule's place sits: the folder holding an inner folder, or the team folders holding a site, by the titles
    /// titleOf finds for them.
    static func ruleWhere(_ rule: TeamNotifyRule, titleOf: (Int) -> String?) -> String? {
        if !rule.place.isSite {
            let path = rule.place.folderPath
            return path.count < 2 ? nil : String(format: NBLocalization.text("In %@"), path[path.count - 2])
        }
        let titles = rule.place.folderIds.compactMap(titleOf)
        return titles.isEmpty ? NBLocalization.text("A site") : String(format: NBLocalization.text("A site in %@"), TeamReadStatus.listNames(titles))
    }

    /// Who made the rule, who last changed it and who made it required, each a sentence with the person's name in bold
    /// (design 2, 7.1): "Set by devon on November 28. Changed by priya today at 9:14 AM." An account deleted since is
    /// never named.
    ///
    /// A rule made optional no longer says who had required it (making it optional clears them), so the dialog that
    /// made it optional keeps what the rule said before as note and says it: "Made optional by you just now. devon had
    /// made it required on November 28." That change is the rule's last, so its "Changed by" line is left out while
    /// the note holds (madeOptionalNote). Everyone else reads it in Activity.
    static func provenance(_ rule: TeamNotifyRule, fmt: TeamNotifyFormats, note: TeamMadeOptionalNote? = nil) -> [TeamSentence] {
        let note = madeOptionalNote(rule, note)
        var lines: [TeamSentence] = []
        func add(_ person: TeamNotifyWho?, _ date: Date?, today: String, day: String) {
            guard let date else { return }
            let name = TeamSentence.Argument.name(person?.username ?? NBLocalization.text("a former teammate"))
            lines.append(fmt.isToday(date) ?
                TeamSentence(format: today, arguments: [name, .text(fmt.time(date))]) :
                TeamSentence(format: day, arguments: [name, .text(fmt.day(date))]))
        }
        add(rule.setBy, rule.setDate, today: NBLocalization.text("Set by %1$@ today at %2$@."), day: NBLocalization.text("Set by %1$@ on %2$@."))
        if note == nil {
            add(rule.changedBy, rule.changedDate, today: NBLocalization.text("Changed by %1$@ today at %2$@."),
                day: NBLocalization.text("Changed by %1$@ on %2$@."))
        }
        if rule.required {
            add(rule.requiredBy, rule.requiredDate, today: NBLocalization.text("Required by %1$@ today at %2$@."),
                day: NBLocalization.text("Required by %1$@ on %2$@."))
        } else if let note {
            lines.append(TeamSentence(format: NBLocalization.text("Made optional by you just now."), arguments: []))
            if let date = note.requiredDate {
                let today = fmt.isToday(date)
                let when = TeamSentence.Argument.text(today ? fmt.time(date) : fmt.day(date))
                if let name = note.requiredBy?.username {
                    lines.append(TeamSentence(format: today ? NBLocalization.text("%1$@ had made it required today at %2$@.") :
                        NBLocalization.text("%1$@ had made it required on %2$@."), arguments: [.name(name), when]))
                } else {
                    lines.append(TeamSentence(format: today ? NBLocalization.text("It had been made required today at %@.") :
                        NBLocalization.text("It had been made required on %@."), arguments: [when]))
                }
            }
        }
        return lines
    }

    /// The note a dialog keeps after making a rule optional, or nil once it no longer holds: the rule is required
    /// again, or someone changed it after that change, whose changed date the note keeps.
    static func madeOptionalNote(_ rule: TeamNotifyRule, _ note: TeamMadeOptionalNote?) -> TeamMadeOptionalNote? {
        guard let note, !rule.required else { return nil }
        if let noted = note.changedDate, let changed = rule.changedDate, changed > noted { return nil }
        return note
    }

    // MARK: Limits

    /// The limits drawn, each with its value, NewsBlur's default and its range. A listing from a server that gives a
    /// limit no values leaves that limit out.
    static func limitRows(_ listing: TeamNotifyListing?) -> [TeamNotifyLimit] {
        shownLimits.compactMap { listing?.limits[$0] }
    }

    static func limitsAtDefault(_ rows: [TeamNotifyLimit]) -> Bool { rows.allSatisfy(\.atDefault) }

    static func limitTitle(_ name: String) -> String {
        switch name {
        case "notify_hourly_limit": return NBLocalization.text("Team notifications for each teammate, an hour")
        case "notify_fetch_limit": return NBLocalization.text("Stories from one site each time it's checked, for each teammate")
        case "channel_hourly_limit": return NBLocalization.text("Posts to each channel, an hour")
        case "channel_fetch_limit": return NBLocalization.text("Posts to each channel each time a site is checked")
        default: return NBLocalization.text("Stories an hour from each rule, sent at once")
        }
    }

    /// A limit's hint for the owner: what it bounds where that needs saying, then its range and NewsBlur's default.
    static func limitHint(_ row: TeamNotifyLimit) -> String {
        let range = String(format: NBLocalization.text("From %1$@ to %2$@. NewsBlur's default is %3$@."),
                           String(row.least), String(row.most), String(row.defaultValue))
        switch row.name {
        case "notify_hourly_limit": return NBLocalization.text("On phones and browsers.") + " " + range
        case "source_hourly_limit": return NBLocalization.text("The rest of that hour come in a summary for each site.") + " " + range
        case "channel_hourly_limit":
            return NBLocalization.text("The rest of that hour come in the channel's summary when the hour ends.") + " " + range
        case "channel_fetch_limit": return NBLocalization.text("The rest come in the channel's summary when the hour ends.") + " " + range
        default: return range
        }
    }

    /// Under a changed value, for everyone but the owner.
    static func limitDefaultNote(_ row: TeamNotifyLimit) -> String? {
        row.atDefault ? nil : String(format: NBLocalization.text("NewsBlur's default is %@."), String(row.defaultValue))
    }

    /// What the owner's limits look like to everyone else: NewsBlur's defaults, or who set them and when.
    static func limitsLine(_ listing: TeamNotifyListing, rows: [TeamNotifyLimit], owner: String?, fmt: TeamNotifyFormats) -> TeamSentence {
        if limitsAtDefault(rows) {
            return owner.map { TeamSentence(format: NBLocalization.text("These are NewsBlur's defaults. Only %@, the owner, can change them."), arguments: [.name($0)]) } ??
                TeamSentence(format: NBLocalization.text("These are NewsBlur's defaults. Only the team's owner can change them."), arguments: [])
        }
        guard let date = listing.limitsChangedDate, let by = listing.limitsChangedBy?.username else {
            return TeamSentence(format: NBLocalization.text("Set by the team's owner."), arguments: [])
        }
        return fmt.isToday(date) ?
            TeamSentence(format: NBLocalization.text("Set by %1$@ today at %2$@."), arguments: [.name(by), .text(fmt.time(date))]) :
            TeamSentence(format: NBLocalization.text("Set by %1$@ on %2$@."), arguments: [.name(by), .text(fmt.day(date))])
    }

    static var emailLimitLine: String {
        NBLocalization.text("Notification emails stay at 20 a day for each teammate, counting their own. That limit is NewsBlur's, for every account.")
    }

    // MARK: Test notifications

    /// When a refused test, or a teammate it skipped, can be sent one again, in the reader's own time.
    static func retrySentence(_ date: Date?, fmt: TeamNotifyFormats) -> String? {
        guard let date else { return nil }
        return fmt.isToday(date) ? String(format: NBLocalization.text("Try again at %@."), fmt.time(date)) :
            String(format: NBLocalization.text("Try again on %1$@ at %2$@."), fmt.day(date), fmt.time(date))
    }

    /// A refusal's sentences: the server's message, then when to try again where it says.
    static func refusalSentences(_ refusal: TeamNotifyRefusal, fmt: TeamNotifyFormats) -> String {
        ([refusal.message] + [retrySentence(refusal.retryDate, fmt: fmt)].compactMap { $0 }).joined(separator: " ")
    }

    /// Whether a delivery reads "not received": a push with no acknowledgement two minutes after it was sent, or any
    /// delivery still waiting to go two minutes after the test was made. An email is never "not received" for having
    /// no acknowledgement, since its "I got it" may never be pressed (contract section 4).
    static func notReceived(_ channel: String, _ line: TeamNotifyTestLine, started: Bool?, created: Date?, now: Date) -> Bool {
        let waited = created.map { now.timeIntervalSince($0) >= waitSeconds } ?? false
        let outcome = line.outcome
        if started == false || outcome == "pending" || outcome == "sending" { return waited }
        if channel == "email" || outcome != "accepted" || line.ackedDate != nil { return false }
        return line.sentDate.map { now.timeIntervalSince($0) >= waitSeconds } ?? false
    }

    /// One line of a test's results, for a channel or a device: its colour, whether it can still change on its own,
    /// and its words.
    static func testLine(_ channel: String, _ line: TeamNotifyTestLine, started: Bool?, created: Date?, now: Date,
                         fmt: TeamNotifyFormats) -> TeamNotifyTestLineView {
        let outcome = line.outcome
        let push = channel != "email"
        if notReceived(channel, line, started: started, created: created, now: now) {
            return TeamNotifyTestLineView(tone: .wait, settled: true, words: NBLocalization.text("Not received."))
        }
        if started == false || outcome == "pending" || outcome == "sending" {
            return TeamNotifyTestLineView(tone: .sending, settled: false, words: NBLocalization.text("Sending..."))
        }
        guard let outcome else {
            let words = channel == "phone" ? NBLocalization.text("No phone to send to.") :
                channel == "browser" ? NBLocalization.text("No browser to send to.") : NBLocalization.text("No email to send to.")
            return TeamNotifyTestLineView(tone: .none, settled: true, words: words)
        }
        if outcome == "accepted" {
            if line.ackedDate != nil, line.shown == false {
                return TeamNotifyTestLineView(tone: .bad, settled: true, words: NBLocalization.text("It arrived, but notifications are off there."))
            }
            if let acked = line.ackedDate {
                let source = push ? NBLocalization.text("Shown at %@.") : NBLocalization.text("Confirmed from the email at %@.")
                return TeamNotifyTestLineView(tone: .good, settled: true, words: String(format: source, fmt.time(acked)))
            }
            if !push { return TeamNotifyTestLineView(tone: .good, settled: true, words: NBLocalization.text("Email sent.")) }
            return TeamNotifyTestLineView(tone: .sending, settled: false, words: channel == "browser" ?
                NBLocalization.text("Sent. Waiting for the browser to confirm it.") : NBLocalization.text("Sent. Waiting for the phone to confirm it."))
        }
        if outcome.hasPrefix("refused:") {
            if !push { return TeamNotifyTestLineView(tone: .bad, settled: true, words: NBLocalization.text("The email couldn't be sent.")) }
            let gone = goneRefusals.contains(String(outcome.dropFirst("refused:".count)))
            return TeamNotifyTestLineView(tone: .bad, settled: true, words: gone ?
                NBLocalization.text("This device no longer takes notifications.") : NBLocalization.text("The push service refused it."))
        }
        let skipped: String?
        switch outcome {
        case "skipped:no_push": skipped = NBLocalization.text("This app can't get notifications.")
        case "skipped:push_unavailable": skipped = NBLocalization.text("Notifications for Android aren't available right now.")
        case "skipped:web_push_unavailable": skipped = NBLocalization.text("Browser notifications aren't available right now.")
        case "skipped:no_address": skipped = NBLocalization.text("No email address.")
        case "skipped:limit": skipped = NBLocalization.text("A test email already went to them this hour.")
        default: skipped = nil
        }
        if let skipped { return TeamNotifyTestLineView(tone: .off, settled: true, words: skipped) }
        return TeamNotifyTestLineView(tone: .bad, settled: true, words: NBLocalization.text("Not working."))
    }

    static func recipientLines(_ recipient: TeamNotifyTestRecipient, created: Date?, now: Date,
                               fmt: TeamNotifyFormats) -> [(channel: String, view: TeamNotifyTestLineView)] {
        channels.map { channel in
            (channel, testLine(channel, recipient.channels[channel] ?? TeamNotifyTestLine(), started: recipient.started,
                               created: created, now: now, fmt: fmt))
        }
    }

    /// Whether nothing in a test's results can change any more without a device answering: every delivery tried, and
    /// every push confirmed or past its two minutes. No results yet is never settled.
    static func testSettled(_ test: TeamNotifyTestResult?, now: Date, fmt: TeamNotifyFormats) -> Bool {
        guard let test else { return false }
        return test.recipients.allSatisfy { recipient in
            recipient.devices.allSatisfy { device in
                testLine(device.channel, device.line, started: recipient.started, created: test.createdDate, now: now, fmt: fmt).settled
            } && recipientLines(recipient, created: test.createdDate, now: now, fmt: fmt).allSatisfy { $0.view.settled }
        }
    }

    /// How long until a line of the results turns "not received" by itself, in seconds, or nil when none will.
    static func nextChangeSeconds(_ test: TeamNotifyTestResult?, now: Date) -> TimeInterval? {
        guard let test else { return nil }
        var soonest: TimeInterval?
        func consider(_ from: Date?) {
            guard let from else { return }
            let left = waitSeconds - now.timeIntervalSince(from)
            if left > 0, soonest.map({ left < $0 }) ?? true { soonest = left }
        }
        for recipient in test.recipients {
            let lines = channels.map { ($0, recipient.channels[$0] ?? TeamNotifyTestLine()) } + recipient.devices.map { ($0.channel, $0.line) }
            for (channel, line) in lines {
                if recipient.started == false || line.outcome == "pending" || line.outcome == "sending" {
                    consider(test.createdDate)
                } else if channel != "email", line.outcome == "accepted", line.ackedDate == nil {
                    consider(line.sentDate)
                }
            }
        }
        return soonest
    }

    /// The sentence over a test's results.
    static func testSummary(_ test: TeamNotifyTestResult?, now: Date, viewerId: Int?, fmt: TeamNotifyFormats) -> String {
        guard let test else { return NBLocalization.text("Sending the test...") }
        let count = test.recipients.count
        let settled = testSettled(test, now: now, fmt: fmt)
        let confirmed = test.recipients.filter { recipient in
            ["phone", "browser"].contains { channel in
                guard let line = recipient.channels[channel] else { return false }
                return line.ackedDate != nil && line.shown != false
            }
        }.count
        if count == 1, test.recipients[0].userId == viewerId, viewerId != nil {
            if !settled { return NBLocalization.text("Sent to you. Answers come in as each of your phones and browsers confirms it.") }
            return confirmed > 0 ? NBLocalization.text("Confirmed on your phone or browser.") :
                NBLocalization.text("Not confirmed on any of your phones or browsers.")
        }
        if !settled {
            return TeamReadStatus.plural(NBLocalization.text("Sent to %@ teammates. Answers come in as each phone and browser confirms it."),
                                         [NSNumber(value: count)])
        }
        return TeamReadStatus.plural(NBLocalization.text("Confirmed on a phone or browser by %2$@ of %1$@ teammates."),
                                     [NSNumber(value: count), NSNumber(value: confirmed)])
    }

    static func testNote(toMe: Bool) -> String {
        toMe ? NBLocalization.text("It goes to every phone and browser you have and to your email, whatever the rules say.") :
            NBLocalization.text("It goes to every phone and browser they have and to their email, whatever the rules say.")
    }

    static var testLimitsLine: String {
        NBLocalization.text("One test every 5 minutes from each of you, at most 5 an hour to any teammate, and 20 a day for the team.")
    }

    // MARK: What each control sends

    static func listingRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/notifications", parameters: ["team_id": String(teamId)])
    }

    static func checkupRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/notifications/checkup", parameters: ["team_id": String(teamId)])
    }

    /// One limit as typed, or every limit drawn empty, which the server reads as NewsBlur's defaults.
    static func limitsRequest(teamId: Int, values: [String: String]) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/notifications/limits", parameters: values.merging(["team_id": String(teamId)]) { _, team in team })
    }

    /// A test to everyone, or to the teammates named, sent as repeated user_ids.
    static func testRequest(teamId: Int, everyone: Bool, userIds: [Int]) -> TeamMenuRequest {
        everyone ? TeamMenuRequest(path: "/team/notifications/test", parameters: ["team_id": String(teamId), "everyone": "1"]) :
            TeamMenuRequest(path: "/team/notifications/test", parameters: ["team_id": String(teamId)],
                            lists: ["user_ids": userIds.map(String.init)])
    }

    static func testResultRequest(teamId: Int, testId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/notifications/test", parameters: ["team_id": String(teamId), "test_id": String(testId)])
    }
}
