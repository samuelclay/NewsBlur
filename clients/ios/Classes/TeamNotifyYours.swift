//
//  TeamNotifyYours.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import UIKit
import UserNotifications

/// TeamNotifyYours.swift: what a teammate sees of the team's notification rules in their own Notifications screen
/// (NotificationsViewController.m), the web's rules (media/js/newsblur/common/team_notifications.js block_view,
/// choice_change, entry_sentence, entry_by, result_sentence, rules_reaching_me, and
/// views/team_notify_checkup_view.js) without any drawing: a team site's "Set by your team" entries with their chips
/// and switch, the choices they send (POST /team/notifications/choice), the person's own setting there ("Also notify
/// me", sent with own=1 as every save of a site's notifications now is), the line saying what reaches them from every
/// source, "From your team", and their own row of the team's checkup with this device's line. A site whose feed list
/// entry has no team_notifications, and an account on no team, read as before. TeamNotifyYoursView.swift draws it.

// MARK: - What a team site carries

/// One rule reaching the person on a team site: an entry of the feed list's team_notifications (contract section 3,
/// "On a team site the person sees").
struct TeamNotifyEntry: Equatable {
    let ruleId: Int
    let place: TeamNotifyPlace
    let trigger: String?
    let frequency: String?
    /// The channels the rule names that this app knows, in the order the checkup draws them. One it doesn't know is
    /// left out rather than shown as a word.
    let channels: [String]
    var dropped: [String]
    var off: Bool
    let required: Bool
    let setBy: TeamNotifyWho?
    let changedBy: TeamNotifyWho?
    let requiredBy: TeamNotifyWho?
    let onDuty: Bool
    let escalateMinutes: Int?

    init?(json: Any?) {
        guard let entry = json as? [String: Any], let ruleId = TeamReadStatus.intValue(entry["rule_id"]),
              let place = TeamNotifyPlace(json: entry["place"]) else { return nil }
        func strings(_ key: String) -> [String] { (entry[key] as? [Any] ?? []).compactMap { $0 as? String } }
        self.ruleId = ruleId
        self.place = place
        trigger = entry["trigger"] as? String
        frequency = entry["frequency"] as? String
        let named = strings("channels")
        channels = TeamNotifyRules.channels.filter(named.contains)
        dropped = strings("dropped")
        off = (entry["off"] as? NSNumber)?.boolValue == true
        required = (entry["required"] as? NSNumber)?.boolValue == true
        setBy = TeamNotifyWho(json: entry["set_by"])
        changedBy = TeamNotifyWho(json: entry["changed_by"])
        requiredBy = TeamNotifyWho(json: entry["required_by"])
        onDuty = (entry["on_duty"] as? NSNumber)?.boolValue == true
        escalateMinutes = TeamReadStatus.intValue(entry["escalate_minutes"])
    }
}

/// A chip of a rule's block: a channel the rule names, on or off for the person, locked on a required rule.
struct TeamNotifyChip: Equatable {
    let channel: String
    let on: Bool
    let locked: Bool
}

/// What a rule's block shows: its chips, and its switch, on while the rule sends the person something.
struct TeamNotifyBlock: Equatable {
    let required: Bool
    /// Turned off for the person: by the switch, or by every chip.
    let off: Bool
    let switchOn: Bool
    let chips: [TeamNotifyChip]
}

/// A control of a rule's block.
enum TeamNotifyControl: Equatable {
    case toggle
    case chip(String)
}

/// One rule reaching the person, once, for "From your team", with the sites it reaches them on.
struct TeamNotifyReaching: Equatable {
    let entry: TeamNotifyEntry
    let feedIds: [String]
}

/// One of the person's own channels in "Your checkup": the checkup's cell by channel for their row, its reason as a
/// sentence, and the places they turned it off for by their choice.
struct TeamNotifyOwnCell: Equatable {
    let channel: String
    let tone: TeamNotifyTone
    let word: String
    /// Under the word, unless they turned the channel off for every rule that uses it.
    let reason: String?
    /// "Off for PLACES, by your choice." when they dropped it from a rule or turned a rule using it off.
    let dropped: String?
    /// Whether any rule sends them something there; "No rule sends here." when none does.
    let used: Bool
}

/// What "Your checkup" draws: nothing (an account on no team, an older server, someone no longer on the team), its
/// place held while it loads, a sentence alone (a refusal such as a paused team, or a failed request), or the
/// person's own row.
enum TeamNotifyOwnCheckup: Equatable {
    case hidden
    case loading
    case quiet(String)
    case shown(cells: [TeamNotifyOwnCell], devices: [TeamNotifyDeviceView]?)
}

/// This device's line in "Your checkup", where the web has its browser card: what the system says about notifications
/// from the app here, and the one thing that can be done about it.
struct TeamNotifyDeviceLine: Equatable {
    enum Action: Equatable {
        case none
        /// The permission was never answered: the button asks the system in that tap.
        case ask
        /// The permission was refused: the button opens the app's page in the system's Settings.
        case settings
    }

    let title: String
    let tone: TeamNotifyTone
    let sentence: String
    let action: Action
}

/// What came of a request this file sent: an answer (a refusal included), a 404 from a server without the endpoint,
/// or no answer at all.
enum TeamNotifyYoursAnswer {
    case answered([String: Any])
    case missing
    case failed
}

/// How TeamNotifyYours.swift reaches the server, so NewsBlurTests can answer for it. A 404 is told apart from no
/// answer, so an older server shows nothing rather than a failure.
@MainActor protocol TeamNotifyYoursRequesting: AnyObject {
    func get(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void)
    func post(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void)
}

// MARK: - The rules

enum TeamNotifyYours {
    static let choicePath = "/team/notifications/choice"
    static let ownSavePath = "/notifications/feed/"
    /// The fields a feed list entry carries for a person's notifications on a site (contract section 3).
    static let teamField = "team_notifications"
    static let ownField = "notification_own"

    // MARK: A site

    /// A site whose feed list entry carries team_notifications has team rules for the person, possibly none reaching
    /// them now, and there the controls the app always showed are their own setting alone. Every other site, and every
    /// site of an account on no team, reads as before.
    static func isTeamSite(_ feed: [AnyHashable: Any]?) -> Bool {
        feed?[teamField] is [Any]
    }

    static func entries(_ feed: [AnyHashable: Any]?) -> [TeamNotifyEntry] {
        (feed?[teamField] as? [Any] ?? []).compactMap(TeamNotifyEntry.init(json:))
    }

    /// The setting the site's own controls show and save: on a team site the person's own (notification_own, empty
    /// when they have none), never what the rules send them; elsewhere the site's fields as the feed list gives them.
    static func ownSetting(_ feed: [AnyHashable: Any]?) -> [AnyHashable: Any]? {
        guard let feed, isTeamSite(feed) else { return feed }
        return feed[ownField] as? [AnyHashable: Any] ?? [:]
    }

    /// Whether the site is listed among the person's own sites in the Notifications screen: for a setting of its own.
    /// On a team site notification_types is what reaches them from every source, so only notification_own counts.
    static func listedAmongOwn(_ feed: [AnyHashable: Any]?) -> Bool {
        !((ownSetting(feed)?["notification_types"] as? [Any]) ?? []).isEmpty
    }

    /// Whether the feed list asks the app to ask the system for the notification permission: a site sending to this
    /// app (ios) from any source. On a team site that is notification_types, which holds what the rules send the
    /// person after their choices, so a rule they turned off, or dropped Phone from, asks nothing
    /// (NewsBlurAppDelegate.m checkForFeedNotifications).
    static func wantsPhonePermission(_ feeds: [Any]) -> Bool {
        feeds.contains { feed in
            ((feed as? [AnyHashable: Any])?["notification_types"] as? [Any] ?? []).contains { $0 as? String == "ios" }
        }
    }

    // MARK: Blocks and choices

    /// A rule's block: a chip for each channel the rule names and no other, and a switch for the whole rule. On a
    /// required rule every chip is on and locked, whatever was chosen before it was required (choices don't count
    /// then). The switch is on while the rule sends them something: not turned off, and some channel left.
    static func block(_ entry: TeamNotifyEntry) -> TeamNotifyBlock {
        let required = entry.required
        let off = !required && entry.off
        let chips = entry.channels.map { channel in
            TeamNotifyChip(channel: channel, on: required || (!off && !entry.dropped.contains(channel)), locked: required)
        }
        let sending = chips.contains(where: \.on)
        return TeamNotifyBlock(required: required, off: off || !sending, switchOn: required || sending, chips: chips)
    }

    /// What a press on a block's control sends to POST /team/notifications/choice, or nil when it changes nothing:
    /// every control of a required rule is locked. The last chip on turns the whole rule off instead of dropping its
    /// channel, so the chips stay as they were and turning the rule on again brings them back. Turning on a rule whose
    /// every channel was dropped takes them all back, so something arrives.
    static func choiceChange(_ entry: TeamNotifyEntry, _ control: TeamNotifyControl) -> [String: Bool]? {
        let view = block(entry)
        if view.required { return nil }
        switch control {
        case .toggle:
            if view.switchOn { return ["off": true] }
            var change = ["off": false]
            if !view.chips.contains(where: { !entry.dropped.contains($0.channel) }) {
                for chip in view.chips { change["\(chip.channel)_off"] = false }
            }
            return change
        case let .chip(channel):
            guard let chip = view.chips.first(where: { $0.channel == channel }), !view.off else { return nil }
            if !chip.on { return ["\(channel)_off": false] }
            if !view.chips.contains(where: { $0.on && $0.channel != channel }) { return ["off": true] }
            return ["\(channel)_off": true]
        }
    }

    /// The entry as it reads once a change is sent and before the server answers, so the control shows it at once.
    static func choiceApplied(_ entry: TeamNotifyEntry, _ change: [String: Bool]) -> TeamNotifyEntry {
        var applied = entry
        for (key, value) in change {
            if key == "off" {
                applied.off = value
                continue
            }
            let channel = String(key.dropLast("_off".count))
            applied.dropped.removeAll { $0 == channel }
            if value { applied.dropped.append(channel) }
        }
        return applied
    }

    /// The choice as the server reads it: the rule, and only what changed, each "true" or "false".
    static func choiceRequest(teamId: Int, ruleId: Int, change: [String: Bool]) -> TeamMenuRequest {
        var parameters = ["team_id": String(teamId), "rule_id": String(ruleId)]
        for (key, value) in change { parameters[key] = value ? "true" : "false" }
        return TeamMenuRequest(path: choicePath, parameters: parameters)
    }

    // MARK: Sentences

    /// A rule's place in words: a site by its title in the feed list, or "A site" when the app doesn't have it, and a
    /// folder as the team dialog names it.
    static func placeName(_ place: TeamNotifyPlace, siteTitle: (Int) -> String?, top: String?) -> String {
        if place.isSite { return place.feedId.flatMap(siteTitle) ?? NBLocalization.text("A site") }
        return TeamNotifyRules.placeName(place, top: top)
    }

    /// The rule in one sentence, naming its place: "Every new story in City Hall, every hour." "from" is for a site's
    /// own rule and "in" for a folder's, each a whole sentence. A frequency this app doesn't know is left unsaid rather
    /// than read as one it does, and a trigger it doesn't know says only where the notifications come from.
    static func entrySentence(_ entry: TeamNotifyEntry, place: String) -> TeamSentence {
        let site = entry.place.isSite
        let format: String
        switch (entry.trigger, site) {
        case ("focus", true):
            switch entry.frequency {
            case "immediately": format = NBLocalization.text("Only Focus stories from %@, as they come.")
            case "min_15": format = NBLocalization.text("Only Focus stories from %@, every 15 minutes.")
            case "hour_1": format = NBLocalization.text("Only Focus stories from %@, every hour.")
            case "hour_6": format = NBLocalization.text("Only Focus stories from %@, every 6 hours.")
            case "hour_12": format = NBLocalization.text("Only Focus stories from %@, every 12 hours.")
            case "hour_24": format = NBLocalization.text("Only Focus stories from %@, once a day.")
            default: format = NBLocalization.text("Only Focus stories from %@.")
            }
        case ("every", true):
            switch entry.frequency {
            case "immediately": format = NBLocalization.text("Every new story from %@, as it comes.")
            case "min_15": format = NBLocalization.text("Every new story from %@, every 15 minutes.")
            case "hour_1": format = NBLocalization.text("Every new story from %@, every hour.")
            case "hour_6": format = NBLocalization.text("Every new story from %@, every 6 hours.")
            case "hour_12": format = NBLocalization.text("Every new story from %@, every 12 hours.")
            case "hour_24": format = NBLocalization.text("Every new story from %@, once a day.")
            default: format = NBLocalization.text("Every new story from %@.")
            }
        case ("focus", false):
            switch entry.frequency {
            case "immediately": format = NBLocalization.text("Only Focus stories in %@, as they come.")
            case "min_15": format = NBLocalization.text("Only Focus stories in %@, every 15 minutes.")
            case "hour_1": format = NBLocalization.text("Only Focus stories in %@, every hour.")
            case "hour_6": format = NBLocalization.text("Only Focus stories in %@, every 6 hours.")
            case "hour_12": format = NBLocalization.text("Only Focus stories in %@, every 12 hours.")
            case "hour_24": format = NBLocalization.text("Only Focus stories in %@, once a day.")
            default: format = NBLocalization.text("Only Focus stories in %@.")
            }
        case ("every", false):
            switch entry.frequency {
            case "immediately": format = NBLocalization.text("Every new story in %@, as it comes.")
            case "min_15": format = NBLocalization.text("Every new story in %@, every 15 minutes.")
            case "hour_1": format = NBLocalization.text("Every new story in %@, every hour.")
            case "hour_6": format = NBLocalization.text("Every new story in %@, every 6 hours.")
            case "hour_12": format = NBLocalization.text("Every new story in %@, every 12 hours.")
            case "hour_24": format = NBLocalization.text("Every new story in %@, once a day.")
            default: format = NBLocalization.text("Every new story in %@.")
            }
        case (_, true):
            format = NBLocalization.text("Team notifications from %@.")
        default:
            format = NBLocalization.text("Team notifications in %@.")
        }
        return TeamSentence(format: format, arguments: [.name(place)])
    }

    /// Who set an optional rule; and on a required one, who made it required and where it can be changed (design 2,
    /// 4.2). An account deleted since is never named.
    static func entryBy(_ entry: TeamNotifyEntry, place: String) -> [TeamSentence] {
        if entry.required {
            let required = entry.requiredBy?.username.map {
                TeamSentence(format: NBLocalization.text("Required by %1$@ for %2$@."), arguments: [.name($0), .name(place)])
            } ?? TeamSentence(format: NBLocalization.text("Required for %@."), arguments: [.name(place)])
            return [required, TeamSentence(format: NBLocalization.text("You can change the rule in the settings of %@. Everyone sees who changed it."),
                                           arguments: [.name(place)])]
        }
        guard let setBy = entry.setBy?.username else { return [] }
        return [TeamSentence(format: NBLocalization.text("Set by %@."), arguments: [.name(setBy)])]
    }

    /// The line under a team site's blocks and own setting: what reaches the person there from every source, as the
    /// server joins them into notification_types (design 2, 1.5). A rule's phone is ios and android both, so either
    /// is the phone; a type this app doesn't know is left out.
    static func resultSentence(_ notificationTypes: [Any]?, site: String) -> (reaches: Bool, sentence: TeamSentence) {
        let types = (notificationTypes ?? []).compactMap { $0 as? String }
        let phone = types.contains("ios") || types.contains("android")
        let browser = types.contains("web")
        let email = types.contains("email")
        let format: String
        switch (phone, browser, email) {
        case (true, true, true): format = NBLocalization.text("You get %@ on your phone, in your browser and by email.")
        case (true, true, false): format = NBLocalization.text("You get %@ on your phone and in your browser.")
        case (true, false, true): format = NBLocalization.text("You get %@ on your phone and by email.")
        case (false, true, true): format = NBLocalization.text("You get %@ in your browser and by email.")
        case (true, false, false): format = NBLocalization.text("You get %@ on your phone.")
        case (false, true, false): format = NBLocalization.text("You get %@ in your browser.")
        case (false, false, true): format = NBLocalization.text("You get %@ by email.")
        case (false, false, false): format = NBLocalization.text("No notifications from %@ reach you.")
        }
        return (phone || browser || email, TeamSentence(format: format, arguments: [.name(site)]))
    }

    // MARK: From your team

    /// Every rule reaching the person, once, from the team_notifications of every site the feed list gives. The same
    /// rule on several sites carries the same choice, so the first site's entry stands for it, with the sites it
    /// reaches them on. Folders come in the team's order, as the checkup's columns, and a site's own rule after them.
    static func reachingMe(_ feeds: [String: [AnyHashable: Any]]) -> [TeamNotifyReaching] {
        var byRule: [Int: (entry: TeamNotifyEntry, feedIds: [String])] = [:]
        for feedId in feeds.keys.sorted(by: { (Int($0) ?? 0, $0) < (Int($1) ?? 0, $1) }) {
            for entry in entries(feeds[feedId]) {
                byRule[entry.ruleId, default: (entry, [])].feedIds.append(feedId)
            }
        }
        func comparePaths(_ a: [String], _ b: [String]) -> Int {
            for (left, right) in zip(a, b) {
                let order = left.localizedCompare(right)
                if order != .orderedSame { return order == .orderedAscending ? -1 : 1 }
            }
            return a.count - b.count
        }
        return byRule.values.sorted { a, b in
            let aSite = a.entry.place.isSite, bSite = b.entry.place.isSite
            if aSite != bSite { return bSite }
            if aSite { return a.entry.ruleId < b.entry.ruleId }
            let order = comparePaths(a.entry.place.folderPath, b.entry.place.folderPath)
            return order != 0 ? order < 0 : a.entry.ruleId < b.entry.ruleId
        }.map { TeamNotifyReaching(entry: $0.entry, feedIds: $0.feedIds) }
    }

    // MARK: The person's own setting

    /// Every save of a site's notifications says the channels and filter sent are the person's own setting exactly as
    /// they want it (contract section 3, own), on every site of every account.
    static func ownParameters(_ parameters: [String: Any]) -> [String: Any] {
        parameters.merging(["own": "1"]) { _, own in own }
    }

    /// A team site's entry with the person's own setting as a save sends it, shown at once: notification_own only,
    /// with what reaches them left as the feed list gave it until the answer says. A save with no channel deletes the
    /// setting, so none is left.
    static func withOwn(_ feed: [AnyHashable: Any], saving parameters: [String: Any]) -> [AnyHashable: Any] {
        var laid = feed
        let types = parameters["notification_types"] as? [Any] ?? []
        guard !types.isEmpty else {
            laid[ownField] = NSNull()
            return laid
        }
        let held = feed[ownField] as? [AnyHashable: Any]
        var own: [AnyHashable: Any] = ["notification_types": types]
        own["notification_filter"] = parameters["notification_filter"] ?? held?["notification_filter"]
        own["notification_frequency"] = parameters["notification_frequency"] ?? held?["notification_frequency"]
        laid[ownField] = own
        return laid
    }

    // MARK: Your checkup

    /// The checkup with own=1, for the person's own row alone (contract section 8).
    static func ownCheckupRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/notifications/checkup", parameters: ["team_id": String(teamId), "own": "1"])
    }

    /// What the checkup's answer leaves "Your checkup" to show. A 404 from an older server and not_found for someone
    /// no longer on the team show nothing. Any other refusal, such as notifications_paused, is the server's sentence
    /// alone, and no answer is the connection line. Only the person's own row is ever drawn, whatever else the answer
    /// holds.
    static func ownCheckup(_ answer: TeamNotifyYoursAnswer, viewerId: Int?, top: String?, fmt: TeamNotifyFormats) -> TeamNotifyOwnCheckup {
        switch answer {
        case .missing:
            return .hidden
        case .failed:
            return .quiet(TeamDialogRules.failedMessage)
        case let .answered(json):
            if json["reason"] as? String == "not_found" { return .hidden }
            guard let checkup = TeamNotifyCheckup(json: json), let rules = json["rules"] as? [Any] else {
                return .quiet(TeamDialogRules.refusalMessage(json))
            }
            guard let viewerId, let row = checkup.person(viewerId) else { return .hidden }
            let columns = TeamNotifyRules.columns(rules.compactMap(TeamNotifyRule.init(json:)))
            let cells = TeamNotifyRules.channels.map { ownCell(row, channel: $0, rules: columns, top: top, fmt: fmt) }
            return .shown(cells: cells, devices: TeamNotifyRules.devices(row, channel: nil)?.map { TeamNotifyRules.deviceView($0, fmt: fmt) })
        }
    }

    /// One of the person's channels as the checkup by channel has it, its reason written out, since there is no detail
    /// to open here. A channel they turned off for every rule that uses it is their grey choice, never red.
    static func ownCell(_ person: TeamNotifyPerson, channel: String, rules: [TeamNotifyRule], top: String?,
                        fmt: TeamNotifyFormats) -> TeamNotifyOwnCell {
        let cell = TeamNotifyRules.channelCell(person, channel: channel, rules: rules)
        let places = TeamReadStatus.listNames(cell.dropped.map { TeamNotifyRules.placeName($0.place, top: top) })
        return TeamNotifyOwnCell(
            channel: channel, tone: cell.tone,
            word: cell.turnedOff ? NBLocalization.text("Turned off by you") : cell.word,
            reason: cell.turnedOff ? nil : TeamNotifyRules.reasonSentence(channel, cell.health, fmt: fmt),
            dropped: cell.dropped.isEmpty ? nil : String(format: NBLocalization.text("Off for %@, by your choice."), places),
            used: cell.used)
    }

    /// This device's line: "This iPhone" (or iPad, or Mac) and what the system says about notifications from the app.
    /// A status the system adds later reads as unknown, with nothing to press.
    static func deviceLine(_ status: UNAuthorizationStatus?, idiom: UIUserInterfaceIdiom, mac: Bool) -> TeamNotifyDeviceLine {
        let title = mac ? NBLocalization.text("This Mac") :
            idiom == .pad ? NBLocalization.text("This iPad") : NBLocalization.text("This iPhone")
        switch status {
        case .authorized?, .provisional?, .ephemeral?:
            return TeamNotifyDeviceLine(title: title, tone: .good, sentence: NBLocalization.text("Notifications from NewsBlur are allowed here."),
                                        action: .none)
        case .notDetermined?:
            return TeamNotifyDeviceLine(title: title, tone: .wait,
                                        sentence: NBLocalization.text("NewsBlur hasn't asked to send notifications here yet."), action: .ask)
        case .denied?:
            return TeamNotifyDeviceLine(title: title, tone: .bad,
                                        sentence: NBLocalization.text("Notifications from NewsBlur are turned off in the system's settings."),
                                        action: .settings)
        default:
            return TeamNotifyDeviceLine(title: title, tone: .blank,
                                        sentence: NBLocalization.text("The system didn't say whether notifications from NewsBlur are allowed here."),
                                        action: .none)
        }
    }
}

// MARK: - Reading and sending

/// TeamNotifyYours.swift: the person's own team notifications while their Notifications screen is open: a choice
/// shown at once and sent at once, one at a time (a later answer then always holds the earlier choice), its refusal
/// under its block with the control put back, the answer laid on the app's feeds so every site a folder's rule reaches
/// shows it, the own setting's saves on a team site, and "Your checkup" read once each time the screen opens.
@MainActor final class TeamNotifyYoursModel: ObservableObject {
    static let shared: TeamNotifyYoursModel = {
        let model = TeamNotifyYoursModel()
        #if targetEnvironment(simulator)
        TeamNotifyYoursFixtures.prepare(model)
        #endif
        return model
    }()
    /// How long "Saved" stays beside a block after its choice was taken.
    static let savedSeconds: TimeInterval = 2

    /// Bumped whenever the app's feeds are laid with an answer, so what is drawn from them is drawn again.
    @Published private(set) var version = 0
    /// A choice sent and not yet answered, as it leaves the rule, shown at once on every site the rule reaches.
    @Published private(set) var pending: [Int: TeamNotifyEntry] = [:]
    @Published private(set) var errors: [Int: String] = [:]
    @Published private(set) var saved: Int?
    @Published private(set) var checkup: TeamNotifyOwnCheckup = .hidden
    @Published private(set) var permission: UNAuthorizationStatus?

    var requests: TeamNotifyYoursRequesting
    /// The team the person holds a seat on, or nil for an account on no team, which asks nothing.
    var teamId: () -> Int? = { TeamFeedList.shared.isOnTeam ? TeamFeedList.shared.root?.teamId : nil }
    var viewerId: () -> Int? = { TeamFeedList.shared.viewerId }
    var top: () -> String? = { TeamFeedList.shared.isOnTeam ? TeamFeedList.shared.teamName : nil }
    /// The app's feeds as the feed list and later answers left them.
    var feeds: () -> [String: [AnyHashable: Any]] = { TeamNotifyYoursModel.appFeeds() }
    var setFeed: (String, [AnyHashable: Any]) -> Void = { feedId, feed in
        NewsBlurAppDelegate.shared?.dictFeeds?[feedId] = feed
    }
    /// Lays an answer's notifications_by_feed on the app's feeds (TeamReading.swift takeFeedNotifications).
    var takeFeedNotifications: ([String: Any]) -> Void = { map in
        TeamStoryList.takeFeedNotifications(map)
        TeamNotifySummary.shared.forget()
    }
    var readPermission: (@escaping (UNAuthorizationStatus) -> Void) -> Void = { done in
        UNUserNotificationCenter.current().getNotificationSettings { settings in
            let status = settings.authorizationStatus
            DispatchQueue.main.async { done(status) }
        }
    }
    /// Asks the system in the tap, then reports this device (NotificationDevice.swift askPermission).
    var askPermission: (@escaping () -> Void) -> Void = { done in
        NotificationDevice.shared.askPermission(answered: done)
    }
    var schedule: (TimeInterval, @escaping @MainActor () -> Void) -> Void = { delay, work in
        DispatchQueue.main.asyncAfter(deadline: .now() + delay) { MainActor.assumeIsolated { work() } }
    }
    var clock: () -> Date = Date.init

    private var choiceOut = false
    /// Own setting saves out for each site, so only the answer to the last one is laid.
    private var ownSavesOut: [String: Int] = [:]
    /// Which opening of the screen a checkup answer belongs to, so a late one never draws over a newer one.
    private var opening = 0

    init(requests: TeamNotifyYoursRequesting? = nil) {
        self.requests = requests ?? Self.appRequests()
    }

    static func appRequests() -> TeamNotifyYoursRequesting {
        #if targetEnvironment(simulator)
        if let state = UserDefaults.standard.string(forKey: "team_notify_fixture"), state.hasPrefix("yours") {
            return TeamNotifyYoursFixtureRequests(state: state)
        }
        #endif
        return AppTeamNotifyYoursRequests()
    }

    static func appFeeds() -> [String: [AnyHashable: Any]] {
        var feeds: [String: [AnyHashable: Any]] = [:]
        for case let (key, value as [AnyHashable: Any]) in NewsBlurAppDelegate.shared?.dictFeeds ?? [:] {
            feeds[String(describing: key)] = value
        }
        #if targetEnvironment(simulator)
        return TeamNotifyYoursFixtures.dress(feeds)
        #else
        return feeds
        #endif
    }

    // MARK: The screen

    /// The Notifications screen opened: what a choice said last time is gone, this device's permission is read, and
    /// for someone on a team their own row of the checkup is asked for, once. An account on no team asks nothing.
    func screenOpened() {
        errors = [:]
        saved = nil
        opening += 1
        guard let teamId = teamId() else {
            checkup = .hidden
            return
        }
        let thisOpening = opening
        checkup = .loading
        let request = TeamNotifyYours.ownCheckupRequest(teamId: teamId)
        requests.get(request.path, request.parameters) { [weak self] answer in
            guard let self, thisOpening == self.opening else { return }
            self.checkup = TeamNotifyYours.ownCheckup(answer, viewerId: self.viewerId(), top: self.top(),
                                                      fmt: TeamNotifyFormats(now: self.clock()))
        }
        readPermission { [weak self] status in self?.permission = status }
    }

    /// The device line's button for a permission never answered: the system asks in this tap, and the line reads the
    /// answer.
    func ask() {
        askPermission { [weak self] in
            self?.readPermission { status in self?.permission = status }
        }
    }

    // MARK: Choices

    /// The entry as the person sees it now: the choice they just sent, or the feed list's.
    func shown(_ entry: TeamNotifyEntry) -> TeamNotifyEntry {
        pending[entry.ruleId] ?? entry
    }

    var busy: Bool { choiceOut }

    /// A press on a block's chip or switch: shown at once and sent at once. Nothing is sent for a required rule's
    /// controls, nor while another choice is out.
    func press(_ entry: TeamNotifyEntry, _ control: TeamNotifyControl) {
        guard !choiceOut, let teamId = teamId(), let change = TeamNotifyYours.choiceChange(entry, control) else { return }
        let ruleId = entry.ruleId
        choiceOut = true
        errors[ruleId] = nil
        saved = nil
        pending[ruleId] = TeamNotifyYours.choiceApplied(entry, change)
        let request = TeamNotifyYours.choiceRequest(teamId: teamId, ruleId: ruleId, change: change)
        requests.post(request.path, request.parameters) { [weak self] answer in
            self?.choiceAnswered(ruleId, answer)
        }
    }

    private func choiceAnswered(_ ruleId: Int, _ answer: TeamNotifyYoursAnswer) {
        choiceOut = false
        pending[ruleId] = nil
        guard case let .answered(json) = answer, (TeamReadStatus.intValue(json["code"]) ?? -1) >= 0 else {
            if case let .answered(json) = answer, let message = json["message"] as? String, !message.isEmpty {
                errors[ruleId] = message
            } else {
                errors[ruleId] = NBLocalization.text("That change could not be saved")
            }
            return
        }
        if let map = json["notifications_by_feed"] as? [String: Any] {
            takeFeedNotifications(map)
            version += 1
        }
        saved = ruleId
        schedule(Self.savedSeconds) { [weak self] in
            if self?.saved == ruleId { self?.saved = nil }
        }
    }

    // MARK: The own setting on a team site

    /// Saves the person's own setting on a team site, sent with own=1: it shows at once in their own controls, and
    /// once the last save out for the site is answered, the answer's notifications_by_feed is laid on the app's feeds,
    /// so the line saying what reaches them hears it. A save not taken puts their own setting back as the server holds
    /// it, and failed hears why for the screen's error: a refusal in the server's words, or the connection line for a
    /// save that got no answer.
    func saveOwn(_ parameters: [String: Any], feedId: String, failed: @escaping (String) -> Void = { _ in }) {
        guard let feed = feeds()[feedId] else { return }
        let held = feed[TeamNotifyYours.ownField]
        setFeed(feedId, TeamNotifyYours.withOwn(feed, saving: parameters))
        version += 1
        ownSavesOut[feedId, default: 0] += 1
        requests.post(TeamNotifyYours.ownSavePath, parameters) { [weak self] answer in
            guard let self else { return }
            self.ownSavesOut[feedId, default: 1] -= 1
            let last = self.ownSavesOut[feedId] == 0
            if case let .answered(json) = answer, (TeamReadStatus.intValue(json["code"]) ?? 1) >= 0 {
                if last, let map = json["notifications_by_feed"] as? [String: Any] {
                    self.takeFeedNotifications(map)
                    self.version += 1
                }
                return
            }
            if last, var current = self.feeds()[feedId] {
                current[TeamNotifyYours.ownField] = held ?? NSNull()
                self.setFeed(feedId, current)
                self.version += 1
            }
            if case let .answered(json) = answer {
                failed(TeamDialogRules.refusalMessage(json))
            } else {
                failed(TeamDialogRules.failedMessage)
            }
        }
    }
}

/// The app's own connection, with the signed in account's session. An answer that comes after another account signed
/// in goes nowhere.
@MainActor final class AppTeamNotifyYoursRequests: TeamNotifyYoursRequesting {
    func get(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void) {
        request(path, parameters, post: false, done: done)
    }

    func post(_ path: String, _ parameters: [String: Any], done: @escaping (TeamNotifyYoursAnswer) -> Void) {
        request(path, parameters, post: true, done: done)
    }

    private func request(_ path: String, _ parameters: [String: Any], post: Bool, done: @escaping (TeamNotifyYoursAnswer) -> Void) {
        guard let app = NewsBlurAppDelegate.shared, let host = app.url else { return done(.failed) }
        let account = app.activeUsername
        let success: (URLSessionDataTask?, Any?) -> Void = { _, response in
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done((response as? [String: Any]).map { .answered($0) } ?? .failed)
            }
        }
        let failure: (URLSessionDataTask?, Error?) -> Void = { task, _ in
            let status = (task?.response as? HTTPURLResponse)?.statusCode
            MainActor.assumeIsolated {
                guard app.activeUsername == account else { return }
                done(status == 404 ? .missing : .failed)
            }
        }
        if post {
            app.post("\(host)\(path)", parameters: parameters, success: success, failure: failure)
        } else {
            app.get("\(host)\(path)", parameters: parameters, success: success, failure: failure)
        }
    }
}

// MARK: - For the Objective-C screens

/// TeamNotifyYours.swift's rules where NotificationsViewController.m, NotificationFeedCell.m and NewsBlurAppDelegate.m
/// read and save a site's notifications.
@MainActor @objc final class TeamNotifyOwn: NSObject {
    /// The setting a site's own controls show and save (TeamNotifyYours.ownSetting).
    @objc(ownSettingOf:) static func ownSetting(of feed: NSDictionary?) -> NSDictionary? {
        TeamNotifyYours.ownSetting(feed as? [AnyHashable: Any]).map { $0 as NSDictionary }
    }

    /// Every save of a site's notifications, with own=1.
    @objc(ownParameters:) static func ownParameters(_ parameters: NSDictionary) -> NSDictionary {
        TeamNotifyYours.ownParameters(parameters as? [String: Any] ?? [:]) as NSDictionary
    }

    /// Saves the person's own setting when the site is a team site for them and answers YES; NO leaves the save to
    /// the app as on every other site. failed hears a save refused or not answered, with the sentence to show.
    @objc(saveOnTeamSite:feedId:failed:) static func saveOnTeamSite(_ parameters: NSDictionary, feedId: String,
                                                                     failed: @escaping (String) -> Void) -> Bool {
        guard TeamNotifyYours.isTeamSite(NewsBlurAppDelegate.shared?.dictFeeds?[feedId] as? [AnyHashable: Any]) else { return false }
        TeamNotifyYoursModel.shared.saveOwn(parameters as? [String: Any] ?? [:], feedId: feedId, failed: failed)
        return true
    }

    /// The Notifications screen opened (TeamNotifyYoursModel.screenOpened).
    @objc static func screenOpened() {
        TeamNotifyYoursModel.shared.screenOpened()
    }

    /// Whether the feed list asks the app to ask for the notification permission (TeamNotifyYours.wantsPhonePermission).
    @objc(wantsPhonePermission:) static func wantsPhonePermission(_ feeds: [Any]) -> Bool {
        TeamNotifyYours.wantsPhonePermission(feeds)
    }
}
