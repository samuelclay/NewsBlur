//
//  TeamRuleEditor.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// TeamRuleEditor.swift: the team's notification rule editor in a folder's settings and a site's (design 2, 7.1), the
/// web's rules (media/js/newsblur/common/team_notifications.js rule_for_place to banner_line, reader/reader_team.js
/// save_place_rule) without any drawing: which rule a place has or follows, what picking a card does, what a change
/// sends (POST /team/notifications/rule and /rule/delete), who a rule reaches, the estimate's sentences (GET
/// /team/notifications/estimate), what removing says, the Folders list's words, the banner line over a team folder's
/// stories, and how the answer's notifications_by_feed is laid on the app's feeds. TeamRuleEditorModel below saves for
/// the editor (TeamRuleEditorView.swift), and TeamNotifySummary keeps what the story list's banners read.

// MARK: - What the editor works on

/// A place a rule is made for: a team folder, or one of its sites seen from that folder's settings.
struct TeamRulePlace: Equatable {
    /// The folder whose settings are open; for a site, the folder it was opened from.
    let folderId: Int
    let feedId: Int?
    /// The folder's title, or the site's.
    let title: String

    var isSite: Bool { feedId != nil }
    var key: String { feedId.map { "site:\($0)" } ?? "folder:\(folderId)" }
}

/// The fields one change sends, each nil when it isn't changed.
struct TeamRuleFields: Equatable {
    var trigger: String?
    var audience: String?
    var userIds: [Int]?
    var phone: Bool?
    var browser: Bool?
    var email: Bool?
    var required: Bool?
    var frequency: String?
    /// The team channels it posts to, as a whole list (contract section 8, channel_ids).
    var channelIds: [Int]?
    /// Escalation wait minutes (5/15/30/60) or clearEscalate = true to turn escalation off (Step 18, Q4/Q6).
    var escalateMinutes: Int?
    var clearEscalate: Bool = false
    /// Active-hours schedule (Step 19), or clearActiveSchedule = true to clear it.
    var activeSchedule: TeamActiveSchedule?
    var clearActiveSchedule: Bool = false
}

/// A rule as the editor shows it: the saved rule with a change that is out laid over it, or a new rule's defaults.
struct TeamRuleShown: Equatable {
    var trigger = "off"
    var audience = "everyone"
    var userIds: [Int] = []
    var phone = false
    var browser = false
    var email = false
    var required = false
    var frequency = "immediately"
    var channelIds: [Int] = []
    var escalateMinutes: Int? = nil
    var activeSchedule: TeamActiveSchedule? = nil

    init(_ rule: TeamNotifyRule?) {
        guard let rule else { return }
        trigger = rule.trigger
        audience = rule.audience
        userIds = rule.userIds
        phone = rule.phone
        browser = rule.browser
        email = rule.email
        required = rule.required
        frequency = rule.frequency ?? "immediately"
        channelIds = rule.channelIds
        escalateMinutes = rule.escalateMinutes
        activeSchedule = rule.activeSchedule
    }

    func applying(_ fields: TeamRuleFields) -> TeamRuleShown {
        var shown = self
        if let value = fields.trigger { shown.trigger = value }
        if let value = fields.audience { shown.audience = value }
        if let value = fields.userIds { shown.userIds = value }
        if let value = fields.phone { shown.phone = value }
        if let value = fields.browser { shown.browser = value }
        if let value = fields.email { shown.email = value }
        if let value = fields.required { shown.required = value }
        if let value = fields.frequency { shown.frequency = value }
        if let value = fields.channelIds { shown.channelIds = value }
        if fields.clearEscalate { shown.escalateMinutes = nil }
        else if let value = fields.escalateMinutes { shown.escalateMinutes = value }
        if fields.clearActiveSchedule { shown.activeSchedule = nil }
        else if let value = fields.activeSchedule { shown.activeSchedule = value }
        return shown
    }

    var sends: Bool { trigger == "every" || trigger == "focus" }

    func sends(_ channel: String) -> Bool {
        switch channel {
        case "phone": return phone
        case "browser": return browser
        case "email": return email
        default: return false
        }
    }

    /// What an estimate is asked for: the trigger, "how often", and on-duty scope shown.
    var estimateKey: String { trigger + ":" + frequency + (audience == "on_duty" ? ":on_duty" : "") }
}

/// What a dialog keeps after making a rule optional, for its provenance line (TeamNotifyRules.provenance).
struct TeamMadeOptionalNote: Equatable {
    let requiredBy: TeamNotifyWho?
    let requiredDate: Date?
    /// The rule's changed date in the answer to that change, so a later change by anyone ends the note.
    var changedDate: Date?
}

/// What picking a Notify card does.
enum TeamRulePick: Equatable {
    case none
    case save(TeamRuleFields)
    case remove
    case confirm
}

/// Who a rule sends to, from the checkup.
struct TeamNotifyReach: Equatable {
    struct Missed: Equatable {
        let person: TeamNotifyPerson
        let reasons: [String]
    }

    struct Choice: Equatable {
        let person: TeamNotifyPerson
        let off: Bool
        let channels: [String]
    }

    var count = 0
    var reaching = 0
    var failing: [Missed] = []
    var choices: [Choice] = []
}

/// GET /team/notifications/estimate: about how many notifications a day a rule would send each teammate.
struct TeamNotifyEstimate: Equatable {
    struct Limit: Equatable {
        let limit: String
        let value: String
    }

    let perDay: Double
    let days: Int
    let approximate: Bool
    let limitedBy: [Limit]
    let siteCount: Int
    let liked: [String]
    let likedCount: Int
    let sites: [String]
    /// The team's liked rules that put the place's stories in Focus (TeamTraining.swift likedSentences), sent with an
    /// "Only Focus stories" answer only: nil from an older server and for every other trigger.
    let likedRules: [TeamLikedRule]?
    let likedRuleCount: Int
    let onDuty: Bool

    init?(json: Any?) {
        guard let answer = json as? [String: Any], TeamReadStatus.intValue(answer["code"]) == 1,
              let perDay = (answer["per_day"] as? NSNumber)?.doubleValue else { return nil }
        func titles(_ key: String) -> [String] {
            (answer[key] as? [Any] ?? []).compactMap { ($0 as? [String: Any])?["feed_title"] as? String }.filter { !$0.isEmpty }
        }
        self.perDay = perDay
        days = TeamReadStatus.intValue(answer["days"]) ?? 30
        approximate = (answer["approximate"] as? NSNumber)?.boolValue == true
        limitedBy = (answer["limited_by"] as? [Any] ?? []).compactMap { value in
            guard let entry = value as? [String: Any], let limit = entry["limit"] as? String else { return nil }
            let shown = TeamReadStatus.intValue(entry["value"]).map(String.init) ?? entry["value"] as? String ?? ""
            return Limit(limit: limit, value: shown)
        }
        siteCount = TeamReadStatus.intValue(answer["site_count"]) ?? 0
        liked = titles("liked_sites")
        likedCount = TeamReadStatus.intValue(answer["liked_site_count"]) ?? 0
        sites = titles("sites")
        likedRules = (answer["liked"] as? [Any]).map { $0.compactMap(TeamLikedRule.init(json:)) }
        likedRuleCount = TeamReadStatus.intValue(answer["liked_rule_count"]) ?? 0
        onDuty = (answer["on_duty"] as? NSNumber)?.boolValue == true
    }
}

/// The notifications line of a team folder's banner over its stories.
struct TeamNotifyBannerLine: Equatable {
    /// The rule it says, nil with none here or above.
    let ruleId: Int?
    /// Whether the rule sends something, which offers the checkup; otherwise "Set them up".
    let sends: Bool
    let sentences: [String]
    /// "Reaching N of M teammates.", nil without a checkup.
    let reach: String?
    /// Whether someone the rule is for can't get it, which draws the reach as a problem.
    let failing: Bool
    /// Teammates reached and total teammates covered by the rule, when the checkup is loaded.
    var reachingCount: Int? = nil
    var totalCount: Int? = nil

    /// Compact reach badge for the F4 Quiet Status Bar bell button (e.g. "2/2", "On", or nil when off).
    var compactBadgeText: String? {
        guard sends else { return nil }
        if let reachingCount, let totalCount, totalCount > 0 {
            return "\(reachingCount)/\(totalCount)"
        }
        return NBLocalization.text("On")
    }
}

// MARK: - The rules

extension TeamNotifyRules {
    static let feedNotificationFields = ["notification_types", "notification_filter", "notification_frequency",
                                         "team_notifications", "notification_own"]

    // MARK: Which rule

    static func ruleFor(_ rules: [TeamNotifyRule], folderId: Int) -> TeamNotifyRule? {
        rules.first { !$0.place.isSite && $0.place.folderId == folderId }
    }

    static func ruleFor(_ rules: [TeamNotifyRule], feedId: Int) -> TeamNotifyRule? {
        rules.first { $0.place.isSite && $0.place.feedId == feedId }
    }

    /// The rule that covers a place with none of its own: the nearest folder's holding it, an off one too, since the
    /// nearest rule wins. folderIds are the folders holding it, nearest first.
    static func nearestRule(_ rules: [TeamNotifyRule], folderIds: [Int]) -> TeamNotifyRule? {
        for folderId in folderIds {
            if let rule = ruleFor(rules, folderId: folderId) { return rule }
        }
        return nil
    }

    /// A folder and the folders holding it, nearest first, as the team's folders list them.
    static func chain(_ listing: TeamFolderListing, folderId: Int) -> [Int] {
        var ids: [Int] = []
        var current = listing.folders.first { $0.folderId == folderId }
        while let folder = current, let id = folder.folderId, !ids.contains(id) {
            ids.append(id)
            current = folder.isRoot ? nil : listing.folders.first { $0.folderId == folder.parentId }
        }
        return ids
    }

    /// Whether any of the team's folders still holds a site. A site's own rule goes when the site leaves the last team
    /// folder holding it (decision 40), so the editor shows none for a site this dialog took out of them.
    static func sitePlaced(_ feedId: Int, in listing: TeamFolderListing) -> Bool {
        listing.folders.contains { folder in folder.sites.contains { $0.feedId == feedId } }
    }

    /// The Notify cards of a place: a folder nothing above covers has Off, every new story and only Focus stories. A
    /// folder inside a covered one, and a site, start with "Same as", then their own Off.
    static func triggerValues(site: Bool, above: Bool) -> [String] {
        site || above ? ["same", "off", "every", "focus"] : ["off", "every", "focus"]
    }

    /// The card a place shows: its own rule's, else "Same as" where it has one, else Off.
    static func shownTrigger(_ rule: TeamRuleShown?, site: Bool, above: Bool) -> String {
        if let rule { return rule.trigger }
        return site || above ? "same" : "off"
    }

    /// Whether removing a rule loses something teammates would miss: it is required, it names chosen teammates, or
    /// someone made their own choice on it.
    static func ruleHasChoices(_ rule: TeamNotifyRule, checkup: TeamNotifyCheckup?) -> Bool {
        if rule.required || rule.hasOwnChoice { return true }
        if rule.audience == "chosen" && !rule.userIds.isEmpty { return true }
        return (checkup?.people ?? []).contains { person in
            guard let cell = person.cell(rule) else { return false }
            return cell.kind == "turned_off" || (cell.kind == "reached" && !cell.dropped.isEmpty)
        }
    }

    /// What picking a Notify card does. "Same as", and Off where nothing above covers a folder, mean the place keeps no
    /// rule of its own, so they remove the rule it has: at once, or after asking when it has something to lose. Any
    /// other card saves its trigger, which makes the rule when the place has none. The card showing does nothing.
    static func triggerPick(_ rule: TeamNotifyRule?, value: String, site: Bool, above: Bool, checkup: TeamNotifyCheckup?) -> TeamRulePick {
        let removes = value == "same" || (value == "off" && !site && !above)
        if removes {
            guard let rule else { return .none }
            return ruleHasChoices(rule, checkup: checkup) ? .confirm : .remove
        }
        if rule?.trigger == value { return .none }
        return .save(TeamRuleFields(trigger: value))
    }

    // MARK: What each change sends

    /// What a save sends (POST /team/notifications/rule): the place, and only the fields the person changed, so a
    /// teammate's change to another field made meanwhile stays. A place with no rule yet is made, which needs its
    /// trigger, so a change of anything else there sends nothing (nil). Chosen teammates go only with the chosen
    /// audience, and never empty, which the server refuses.
    static func ruleRequest(teamId: Int, place: TeamRulePlace, rule: TeamNotifyRule?, fields: TeamRuleFields) -> TeamMenuRequest? {
        if rule == nil && fields.trigger == nil { return nil }
        var parameters = ["team_id": String(teamId)]
        if let feedId = place.feedId {
            parameters["feed_id"] = String(feedId)
        } else {
            parameters["folder_id"] = String(place.folderId)
        }
        let audience = fields.audience ?? rule?.audience ?? "everyone"
        func flag(_ value: Bool) -> String { value ? "true" : "false" }
        var sent = false
        func put(_ name: String, _ value: String?) {
            guard let value else { return }
            parameters[name] = value
            sent = true
        }
        put("trigger", fields.trigger)
        put("audience", fields.audience)
        put("phone", fields.phone.map(flag))
        put("browser", fields.browser.map(flag))
        put("email", fields.email.map(flag))
        put("required", fields.required.map(flag))
        put("frequency", fields.frequency)
        if fields.clearEscalate {
            put("escalate_minutes", "")
        } else if let mins = fields.escalateMinutes {
            put("escalate_minutes", String(mins))
        }
        if fields.clearActiveSchedule {
            put("active_days", "")
            put("active_start_minute", "")
            put("active_end_minute", "")
            put("active_timezone", "")
        } else if let sched = fields.activeSchedule {
            put("active_days", String(sched.days))
            put("active_start_minute", String(sched.startMinute))
            put("active_end_minute", String(sched.endMinute))
            put("active_timezone", sched.timezone)
        }
        var lists: [String: [String]] = [:]
        // TeamRuleEditor.swift: the rule's team channels go as a whole list, sent only when "Also post to" changed;
        // none goes as one empty value, since an empty list would be left out and the rule would keep its channels.
        if let channelIds = fields.channelIds {
            if channelIds.isEmpty {
                parameters["channel_ids"] = ""
            } else {
                lists["channel_ids"] = channelIds.map(String.init)
            }
            sent = true
        }
        if let userIds = fields.userIds, audience == "chosen" {
            lists["user_ids"] = userIds.map(String.init)
            sent = true
        }
        if audience == "chosen" && (fields.audience == "chosen" || fields.userIds != nil) && (lists["user_ids"] ?? []).isEmpty {
            return nil
        }
        return sent ? TeamMenuRequest(path: "/team/notifications/rule", parameters: parameters, lists: lists) : nil
    }

    static func ruleDeleteRequest(teamId: Int, ruleId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/notifications/rule/delete", parameters: ["team_id": String(teamId), "rule_id": String(ruleId)])
    }

    /// The estimate of the trigger and "how often" shown, saved or not.
    static func estimateRequest(teamId: Int, place: TeamRulePlace, trigger: String, frequency: String, audience: String? = nil) -> TeamMenuRequest {
        var parameters = ["team_id": String(teamId), "trigger": trigger, "frequency": frequency]
        if audience == "on_duty" { parameters["audience"] = "on_duty" }
        if let feedId = place.feedId {
            parameters["feed_id"] = String(feedId)
        } else {
            parameters["folder_id"] = String(place.folderId)
        }
        return TeamMenuRequest(path: "/team/notifications/estimate", parameters: parameters)
    }

    // MARK: Who it reaches

    /// Who a rule sends to, from the checkup, as W1's callout judges a cell. count is the teammates it is for who have
    /// not turned it off, and reaching those of them it reaches: only a reached cell whose every channel won't arrive is
    /// one it fails. A teammate who turned the whole rule off is in neither number, and neither is one who dropped every
    /// channel it names (the checkup gives that cell no state); one who dropped a channel counts by the channels left.
    /// choices are each teammate's own choice, grey and never a problem. nil while the checkup doesn't have the rule.
    static func ruleReach(_ checkup: TeamNotifyCheckup?, rule: TeamNotifyRule, fmt: TeamNotifyFormats) -> TeamNotifyReach? {
        guard let checkup, checkup.people.contains(where: { $0.cell(rule) != nil }) else { return nil }
        var reach = TeamNotifyReach()
        for person in checkup.people {
            guard let cell = person.cell(rule), cell.kind == "reached" || cell.kind == "turned_off" else { continue }
            if cell.kind == "turned_off" {
                reach.choices.append(.init(person: person, off: true, channels: []))
                continue
            }
            if !cell.dropped.isEmpty { reach.choices.append(.init(person: person, off: false, channels: cell.dropped)) }
            guard let state = cell.state else { continue }
            reach.count += 1
            if state != "problem" {
                reach.reaching += 1
                continue
            }
            var reasons: [String] = []
            for channel in channels {
                guard let health = cell.channels[channel], health.state == "problem" else { continue }
                let sentence = reasonSentence(channel, health, fmt: fmt)
                if !reasons.contains(sentence) { reasons.append(sentence) }
            }
            reach.failing.append(.init(person: person, reasons: reasons))
        }
        return reach
    }

    static func reachSentence(_ reach: TeamNotifyReach) -> String {
        guard reach.count > 0 else { return NBLocalization.text("No teammate gets these notifications now.") }
        return counted("Reaching %2$@ of %1$@ teammates.", [NSNumber(value: reach.count), TeamReadStatus.countText(reach.reaching)])
    }

    static func missedSentence(_ missed: TeamNotifyReach.Missed, own: Bool) -> TeamSentence {
        own ? TeamSentence(format: NBLocalization.text("You won't get them."), arguments: []) :
            TeamSentence(format: NBLocalization.text("%@ won't get them."), arguments: [.name(missed.person.username)])
    }

    /// A teammate's own choice on a rule: "noor turned it off." or "priya turned off Phone."
    static func choiceSentence(_ choice: TeamNotifyReach.Choice) -> TeamSentence {
        if choice.off {
            return TeamSentence(format: NBLocalization.text("%@ turned it off."), arguments: [.name(choice.person.username)])
        }
        return TeamSentence(format: NBLocalization.text("%1$@ turned off %2$@."),
                            arguments: [.name(choice.person.username), .text(TeamReadStatus.listNames(choice.channels.map(channelName)))])
    }

    /// A plural sentence in the reader's language, with Latin digits as the rest of the tab has them.
    static func counted(_ key: String, _ arguments: [CVarArg]) -> String {
        String(format: NBLocalization.text(key), locale: Locale(identifier: TeamReadStatus.language + "@numbers=latn"), arguments: arguments)
    }

    // MARK: The estimate

    /// The estimate's sentences: about how many a day for each teammate, where most come from, the sites liked as a
    /// whole that put every story of theirs in Focus, and each limit or "how often" that keeps the number down, in the
    /// order they act. Past an hour limit the rest of that hour come in a summary for each site, so the limit's
    /// sentence says so rather than naming a ceiling.
    static func estimateSentences(_ answer: TeamNotifyEstimate, trigger: String) -> [String] {
        guard answer.siteCount > 0 else { return [NBLocalization.text("No site here would send these notifications now.")] }
        let days = NSNumber(value: answer.days)
        var lines: [String] = []
        if answer.perDay <= 0 {
            lines.append(counted("None of the stories of the last %@ days would have sent a notification.", [days]))
        } else {
            let decimals = answer.perDay < 10 ? 1.0 : 0.0
            let scale = pow(10, decimals)
            let shown = NSNumber(value: (answer.perDay * scale).rounded() / scale)
            lines.append(answer.approximate ?
                (answer.onDuty ?
                    counted("About %1$@ notifications a day while on duty, going by the stories of the last %2$@ days.", [shown, days]) :
                    counted("About %1$@ notifications a day for each teammate, going by the stories of the last %2$@ days.", [shown, days])) :
                (answer.onDuty ?
                    counted("%1$@ notifications a day while on duty, going by the stories of the last %2$@ days.", [shown, days]) :
                    counted("%1$@ notifications a day for each teammate, going by the stories of the last %2$@ days.", [shown, days])))
            if !answer.sites.isEmpty {
                lines.append(String(format: NBLocalization.text("Most come from %@."), TeamReadStatus.listNames(answer.sites)))
            }
        }
        let liked = Array(answer.liked.prefix(3))
        if trigger == "focus" && !liked.isEmpty {
            let more = max(answer.likedCount, liked.count) - liked.count
            if more > 0 {
                lines.append(counted("Every story from %2$@ and %1$@ more sites is in Focus, since the team likes those whole sites.",
                                     [NSNumber(value: more), TeamReadStatus.listNames(liked)]))
            } else if liked.count == 1 {
                lines.append(String(format: NBLocalization.text("Every story from %@ is in Focus, since the team likes the whole site."), liked[0]))
            } else {
                lines.append(String(format: NBLocalization.text("Every story from %@ is in Focus, since the team likes those whole sites."),
                                    TeamReadStatus.listNames(liked)))
            }
        }
        // TeamRuleEditor.swift: what the team's training likes there comes before the limits, as on the web.
        lines += TeamTraining.likedSentences(answer, trigger: trigger)
        lines += answer.limitedBy.compactMap(limitSentence)
        return lines
    }

    static func limitSentence(_ limit: TeamNotifyEstimate.Limit) -> String? {
        let number = Int(limit.value).map { NSNumber(value: $0) }
        switch limit.limit {
        case "notify_fetch_limit":
            return number.map { counted("The team's limit of %@ stories from a site each time it's checked keeps it down.", [$0]) }
        case "frequency":
            switch limit.value {
            case "min_15": return NBLocalization.text("Sending a summary every 15 minutes keeps it down.")
            case "hour_1": return NBLocalization.text("Sending a summary every hour keeps it down.")
            case "hour_6": return NBLocalization.text("Sending a summary every 6 hours keeps it down.")
            case "hour_12": return NBLocalization.text("Sending a summary every 12 hours keeps it down.")
            case "hour_24": return NBLocalization.text("Sending a summary once a day keeps it down.")
            default: return nil
            }
        case "source_hourly_limit":
            return number.map {
                counted("The team's limit of %@ stories an hour sent at once from each rule keeps it down. The rest of each hour come in a summary for each site.", [$0])
            }
        case "notify_hourly_limit":
            return number.map {
                counted("The team's limit of %@ notifications an hour for each teammate keeps it down. The rest of each hour come in a summary for each site.", [$0])
            }
        default:
            return nil
        }
    }

    // MARK: Removing

    /// What removing a rule does, under the question: who stops getting it, or that nothing changes, and that the
    /// rule above covers the place again. reach is nil without a checkup.
    static func removeSentences(_ rule: TeamNotifyRule, reach: TeamNotifyReach?, aboveName: String?) -> [String] {
        let coversAgain = aboveName.map { String(format: NBLocalization.text("The rule of %@ covers it again."), $0) }
        if rule.trigger == "off" {
            return [coversAgain ?? NBLocalization.text("It sends nothing now, so nothing changes for anyone.")]
        }
        var sentences: [String] = []
        if let reach {
            if reach.count > 0 {
                sentences.append(counted("%@ teammates stop getting them. Everyone's own notifications stay as they are.",
                                         [NSNumber(value: reach.count)]))
            } else if aboveName == nil {
                sentences.append(NBLocalization.text("No teammate gets them now, so nothing changes for anyone."))
            }
        } else {
            sentences.append(NBLocalization.text("Everyone it reaches stops getting them. Everyone's own notifications stay as they are."))
        }
        if let coversAgain { sentences.append(coversAgain) }
        return sentences
    }

    // MARK: Words elsewhere

    static func triggerWord(_ trigger: String) -> String {
        switch trigger {
        case "every": return NBLocalization.text("Every new story")
        case "focus": return NBLocalization.text("Only Focus stories")
        default: return NBLocalization.text("Off")
        }
    }

    /// What the Folders list says of a folder's notifications: its rule's trigger, "Same as" the folder above whose
    /// rule covers it, or nothing.
    static func folderListLine(_ rules: [TeamNotifyRule], listing: TeamFolderListing, folder: TeamListedFolder, top: String) -> String? {
        guard let folderId = folder.folderId else { return nil }
        if let own = ruleFor(rules, folderId: folderId) { return triggerWord(own.trigger) }
        guard let above = nearestRule(rules, folderIds: Array(chain(listing, folderId: folderId).dropFirst())) else { return nil }
        return String(format: NBLocalization.text("Same as %@"), placeName(above.place, top: top))
    }

    /// The few words a site row's bell carries when the site has a rule of its own.
    static func siteMark(_ rule: TeamNotifyRule?) -> String? {
        switch rule?.trigger {
        case "every": return NBLocalization.text("Every story")
        case "focus": return NBLocalization.text("Focus only")
        case "off": return NBLocalization.text("Off")
        default: return nil
        }
    }

    /// The note at a site's level when more than one team folder holds it.
    static func siteFoldersNote(site: String, folders: [String]) -> String? {
        guard folders.count > 1 else { return nil }
        if folders.count == 2 {
            return String(format: NBLocalization.text("%1$@ is in %2$@ and %3$@. A rule here replaces both folders' rules for it."),
                          site, folders[0], folders[1])
        }
        return String(format: NBLocalization.text("%1$@ is in %2$@. A rule here replaces the rules of all those folders for it."),
                      site, TeamReadStatus.listNames(folders))
    }

    // MARK: The banner

    /// The notifications line of a team folder's banner, from the listing and the checkup. folderIds are the folder and
    /// the folders holding it, nearest first, so the rule is its own or the nearest above it, an Off one too. title is
    /// the folder's title, top the team's. Who it is for follows the server (apps/team/notify_rules.py reached): an
    /// Everyone rule reaches whoever gets the folder a site is in, so it names the folder being read, while Assigned
    /// teammates are those of the rule's own folder.
    static func bannerLine(_ listing: TeamNotifyListing, checkup: TeamNotifyCheckup?, folderIds: [Int], title: String, top: String,
                           names: ([Int]) -> String, fmt: TeamNotifyFormats) -> TeamNotifyBannerLine {
        guard let rule = nearestRule(listing.rules, folderIds: folderIds) else {
            return TeamNotifyBannerLine(ruleId: nil, sends: false, sentences: [NBLocalization.text("No team notifications.")], reach: nil, failing: false)
        }
        let fromAbove = rule.place.folderId != folderIds.first
        let place = fromAbove ? placeName(rule.place, top: top) : title
        if rule.trigger == "off" {
            let sentence = fromAbove ? String(format: NBLocalization.text("Team notifications are off here, by the rule of %@."), place) :
                String(format: NBLocalization.text("Team notifications are off for %@."), place)
            return TeamNotifyBannerLine(ruleId: rule.ruleId, sends: false, sentences: [sentence], reach: nil, failing: false)
        }
        var sentences = [bannerWhat(trigger: rule.trigger, frequency: rule.frequency)]
        // TeamRuleEditor.swift: a rule for channels alone says where it posts in place of who it is for.
        if !rule.sendsToTeammates && !rule.channels.isEmpty {
            sentences.append(postedOnlySentence(rule))
        } else if rule.audience == "chosen" {
            let chosen = names(rule.userIds)
            sentences.append(chosen.isEmpty ? NBLocalization.text("For chosen teammates, none of whom get it now.") :
                String(format: NBLocalization.text("For %@."), chosen))
        } else if rule.audience == "on_duty" {
            sentences.append(NBLocalization.text("For whoever is on duty."))
        } else if rule.audience == "assigned" {
            sentences.append(String(format: NBLocalization.text("For the teammates assigned to %@."), place))
        } else {
            sentences.append(String(format: NBLocalization.text("For everyone who gets %@."), title))
        }
        if let mins = rule.escalateMinutes {
            sentences.append(String(format: NBLocalization.text("Escalates to the team if unread after %d minutes."), mins))
        }
        if let schedule = rule.activeSchedule {
            sentences.append(String(format: NBLocalization.text("Active %@."), TeamAlertRules.activeScheduleSummary(schedule)))
        }
        if rule.sendsToTeammates, let also = alsoPostedSentence(rule) { sentences.append(also) }
        if fromAbove { sentences.append(String(format: NBLocalization.text("It is the rule of %@."), place)) }
        let reach = ruleReach(checkup, rule: rule, fmt: fmt)
        return TeamNotifyBannerLine(ruleId: rule.ruleId, sends: true, sentences: sentences, reach: reach.map(reachSentence),
                                    failing: !(reach?.failing.isEmpty ?? true),
                                    reachingCount: reach?.reaching, totalCount: reach?.count)
    }

    private static func bannerWhat(trigger: String, frequency: String?) -> String {
        let focus = trigger == "focus"
        switch frequency {
        case "min_15":
            return focus ? NBLocalization.text("Team notifications: only Focus stories, in a summary every 15 minutes.") :
                NBLocalization.text("Team notifications: every new story, in a summary every 15 minutes.")
        case "hour_1":
            return focus ? NBLocalization.text("Team notifications: only Focus stories, in a summary every hour.") :
                NBLocalization.text("Team notifications: every new story, in a summary every hour.")
        case "hour_6":
            return focus ? NBLocalization.text("Team notifications: only Focus stories, in a summary every 6 hours.") :
                NBLocalization.text("Team notifications: every new story, in a summary every 6 hours.")
        case "hour_12":
            return focus ? NBLocalization.text("Team notifications: only Focus stories, in a summary every 12 hours.") :
                NBLocalization.text("Team notifications: every new story, in a summary every 12 hours.")
        case "hour_24":
            return focus ? NBLocalization.text("Team notifications: only Focus stories, in a summary once a day.") :
                NBLocalization.text("Team notifications: every new story, in a summary once a day.")
        default:
            return focus ? NBLocalization.text("Team notifications: only Focus stories, as they come.") :
                NBLocalization.text("Team notifications: every new story, as it comes.")
        }
    }

    // MARK: The feed list

    /// A site's feed list entry with the notification fields of the answer's notifications_by_feed laid on it, or nil
    /// when nothing changes: each field the map holds for the site is set, and each it leaves out is taken away, so a
    /// site the map leaves out loses all five (common/assetmodel.js take_feed_notifications).
    static func laidNotifications(_ feed: [AnyHashable: Any], entry: [String: Any]?) -> [AnyHashable: Any]? {
        var laid = feed
        var changed = false
        for field in feedNotificationFields {
            if let value = entry?[field], !(value is NSNull) {
                if (feed[field] as? NSObject)?.isEqual(value) != true {
                    laid[field] = value
                    changed = true
                }
            } else if feed[field] != nil {
                laid[field] = nil
                changed = true
            }
        }
        return changed ? laid : nil
    }
}

// MARK: - Saving

/// The rule editor's saving (reader_team.js save_place_rule, remove_place_rule, want_rule_estimate). Each change sends
/// the place and only the field changed; the control shows the change while it is out, one change at a time for a
/// place; a refusal puts back what was saved with the server's words under the row that sent it. The answer is the
/// listing, which the Notifications tab's model draws from and reads again for who the rule reaches, and its
/// notifications_by_feed is laid on the app's feeds.
@MainActor final class TeamRuleEditorModel: ObservableObject {
    struct Refusal: Equatable {
        let row: String
        let message: String
    }

    struct Confirming: Equatable {
        let key: String
        /// Asked from the foot's "Remove these team notifications", rather than from a Notify card.
        let fromFoot: Bool
    }

    struct Estimate: Equatable {
        var loading = false
        var asked: String?
        var key: String?
        var trigger: String?
        var answer: TeamNotifyEstimate?
    }

    @Published private(set) var busy: Set<String> = []
    @Published private(set) var pending: [String: TeamRuleFields] = [:]
    @Published private(set) var removing: Set<String> = []
    @Published private(set) var refusals: [String: Refusal] = [:]
    /// Places showing "Chosen teammates" before anyone is chosen, which saves nothing yet.
    @Published private(set) var chosenDrafts: Set<String> = []
    @Published private(set) var confirming: Confirming?
    @Published private(set) var estimates: [String: Estimate] = [:]
    @Published private(set) var notes: [Int: TeamMadeOptionalNote] = [:]

    let notify: TeamNotifyModel
    let requests: TeamRequesting
    weak var dialog: TeamDialogModel?
    weak var folders: TeamFoldersModel?
    /// Lays a change's notifications_by_feed on the app's feeds (TeamDialogPresenter).
    var takeFeedNotifications: (([String: Any]) -> Void)?
    /// A rule changed or went, so what the story list's banners keep of the rules is dropped (TeamNotifySummary).
    var rulesChanged: (() -> Void)?

    init(notify: TeamNotifyModel, requests: TeamRequesting) {
        self.notify = notify
        self.requests = requests
    }

    private var teamId: Int? { dialog?.team?.id }

    // MARK: What a place shows

    /// The place's own rule. A site's shows only while a team folder holds the site.
    func savedRule(_ place: TeamRulePlace) -> TeamNotifyRule? {
        guard let rules = notify.listing?.rules else { return nil }
        if let feedId = place.feedId {
            guard let listing = folders?.listing, TeamNotifyRules.sitePlaced(feedId, in: listing) else { return nil }
            return TeamNotifyRules.ruleFor(rules, feedId: feedId)
        }
        return TeamNotifyRules.ruleFor(rules, folderId: place.folderId)
    }

    /// The rule that covers the place from above: for a site, the nearest of its folder's; for a folder, the nearest
    /// of the folders holding it.
    func ruleAbove(_ place: TeamRulePlace) -> TeamNotifyRule? {
        guard let rules = notify.listing?.rules, let listing = folders?.listing else { return nil }
        let chain = TeamNotifyRules.chain(listing, folderId: place.folderId)
        return TeamNotifyRules.nearestRule(rules, folderIds: place.isSite ? chain : Array(chain.dropFirst()))
    }

    /// The rule as the editor shows it, nil for a place with none (or whose removal is out).
    func shown(_ place: TeamRulePlace) -> TeamRuleShown? {
        guard !removing.contains(place.key) else { return nil }
        let saved = savedRule(place)
        let change = pending[place.key]
        guard saved != nil || change != nil else { return nil }
        var shown = TeamRuleShown(saved).applying(change ?? TeamRuleFields())
        if chosenDrafts.contains(place.key) && shown.audience != "chosen" {
            shown.audience = "chosen"
            shown.userIds = []
        }
        return shown
    }

    func refusal(_ place: TeamRulePlace, row: String) -> String? {
        refusals[place.key].flatMap { $0.row == row ? $0.message : nil }
    }

    // MARK: Picking

    func pickTrigger(_ place: TeamRulePlace, _ value: String) {
        guard !busy.contains(place.key) else { return }
        switch TeamNotifyRules.triggerPick(savedRule(place), value: value, site: place.isSite, above: ruleAbove(place) != nil,
                                           checkup: notify.checkup) {
        case .none:
            return
        case let .save(fields):
            save(place, fields, row: "trigger")
        case .remove:
            remove(place, row: "trigger")
        case .confirm:
            refusals[place.key] = nil
            confirming = Confirming(key: place.key, fromFoot: false)
        }
    }

    /// Everyone and assigned save at once. Chosen waits, its chips showing, until someone is chosen.
    func pickAudience(_ place: TeamRulePlace, _ value: String) {
        guard let rule = savedRule(place), !busy.contains(place.key) else { return }
        refusals[place.key] = nil
        if value == "chosen" {
            if rule.audience != "chosen" { chosenDrafts.insert(place.key) }
            return
        }
        chosenDrafts.remove(place.key)
        guard rule.audience != value else { return }
        save(place, TeamRuleFields(audience: value), row: "audience")
    }

    /// A chip of "Chosen teammates". The first one chosen saves the chosen audience with them; the last one cleared is
    /// refused here, since the server refuses chosen with nobody.
    func togglePerson(_ place: TeamRulePlace, _ userId: Int) {
        guard let saved = savedRule(place), let shown = shown(place), shown.audience == "chosen", !busy.contains(place.key) else { return }
        let current = shown.userIds
        let userIds = current.contains(userId) ? current.filter { $0 != userId } : (current + [userId]).sorted()
        guard !userIds.isEmpty else {
            if saved.audience == "chosen" {
                refusals[place.key] = Refusal(row: "audience",
                                              message: NBLocalization.text("Keep at least one teammate chosen, or pick who gets them another way."))
            }
            return
        }
        save(place, saved.audience == "chosen" ? TeamRuleFields(userIds: userIds) : TeamRuleFields(audience: "chosen", userIds: userIds),
             row: "audience")
    }

    func toggleChannel(_ place: TeamRulePlace, _ channel: String) {
        guard let rule = savedRule(place) else { return }
        var fields = TeamRuleFields()
        switch channel {
        case "phone": fields.phone = !rule.phone
        case "browser": fields.browser = !rule.browser
        case "email": fields.email = !rule.email
        default: return
        }
        save(place, fields, row: "channels")
    }

    /// The chips of the place's "Also post to", each on as the rule shows it, a change that is out included. Empty
    /// while the team has no channel list and the rule names none, when the row isn't drawn.
    func postChips(_ place: TeamRulePlace) -> [TeamChannelChip] {
        guard let shown = shown(place) else { return [] }
        return TeamChannelRules.postChips(channelIds: shown.channelIds, ruleChannels: savedRule(place)?.channels ?? [], list: notify.channels)
    }

    /// A chip of "Also post to" saves the rule's whole channel list with that channel added or taken off, in the order
    /// the chips show (team_channels.js toggled_channel_ids).
    func toggleChannelPost(_ place: TeamRulePlace, _ channelId: Int) {
        guard let rule = savedRule(place), !busy.contains(place.key) else { return }
        let channelIds = TeamChannelRules.toggledChannelIds(rule, list: notify.channels, channelId: channelId)
        save(place, TeamRuleFields(channelIds: channelIds), row: "post")
    }

    func pickRequired(_ place: TeamRulePlace, _ required: Bool) {
        guard let rule = savedRule(place), rule.required != required else { return }
        save(place, TeamRuleFields(required: required), row: "required")
    }

    func pickFrequency(_ place: TeamRulePlace, _ frequency: String) {
        guard let rule = savedRule(place), (rule.frequency ?? "immediately") != frequency else { return }
        save(place, TeamRuleFields(frequency: frequency), row: "frequency")
    }

    func askRemove(_ place: TeamRulePlace) {
        guard savedRule(place) != nil, !busy.contains(place.key) else { return }
        refusals[place.key] = nil
        confirming = Confirming(key: place.key, fromFoot: true)
    }

    func cancelRemove() {
        confirming = nil
    }

    func pickEscalate(_ place: TeamRulePlace, _ minutes: Int?) {
        guard let rule = savedRule(place), rule.escalateMinutes != minutes else { return }
        var fields = TeamRuleFields()
        if let minutes {
            fields.escalateMinutes = minutes
        } else {
            fields.clearEscalate = true
        }
        save(place, fields, row: "escalate")
    }

    func pickActiveSchedule(_ place: TeamRulePlace, _ schedule: TeamActiveSchedule?) {
        guard let rule = savedRule(place), rule.activeSchedule != schedule else { return }
        var fields = TeamRuleFields()
        if let schedule {
            fields.activeSchedule = schedule
        } else {
            fields.clearActiveSchedule = true
        }
        save(place, fields, row: "active_schedule")
    }

    func confirmRemove(_ place: TeamRulePlace) {
        guard let confirming, confirming.key == place.key else { return }
        remove(place, row: confirming.fromFoot ? "remove" : "trigger")
    }

    // MARK: Sending

    func save(_ place: TeamRulePlace, _ fields: TeamRuleFields, row: String) {
        let key = place.key
        guard let teamId, !busy.contains(key) else { return }
        let rule = savedRule(place)
        guard let request = TeamNotifyRules.ruleRequest(teamId: teamId, place: place, rule: rule, fields: fields) else { return }
        // TeamRuleEditor.swift: the answer to making a rule optional no longer says who had made it required, so what
        // it said is kept for this dialog's provenance line.
        let madeOptional = rule.flatMap { rule in
            rule.required && fields.required == false ? TeamMadeOptionalNote(requiredBy: rule.requiredBy, requiredDate: rule.requiredDate) : nil
        }
        if confirming?.key == key { confirming = nil }
        pending[key] = fields
        refusals[key] = nil
        busy.insert(key)
        notify.ruleChangeSent()
        dialog?.showSaving()
        requests.post(request.path, request.parameters, lists: request.lists) { [weak self] response in
            guard let self else { return }
            self.busy.remove(key)
            self.pending[key] = nil
            switch TeamMenus.outcome(response) {
            case let .refused(message, _):
                self.refusals[key] = Refusal(row: row, message: message)
                self.notify.ruleChangeAnswered(nil)
                self.dialog?.clearStatus()
            case .done:
                let ruleId = TeamReadStatus.intValue((response as? [String: Any])?["rule_id"]) ?? rule?.ruleId
                if var note = madeOptional, let ruleId {
                    note.changedDate = TeamNotifyListing(json: response)?.rules.first { $0.ruleId == ruleId }?.changedDate
                    self.notes[ruleId] = note
                }
                if fields.required == true, let ruleId { self.notes[ruleId] = nil }
                if fields.userIds != nil { self.chosenDrafts.remove(key) }
                self.ruleSaved(response)
                self.dialog?.showStatus(NBLocalization.text("Saved"))
            }
        }
    }

    /// Removes a place's rule, with its chosen teammates and everyone's choices on it. Nobody's own notifications change.
    func remove(_ place: TeamRulePlace, row: String) {
        let key = place.key
        guard let teamId, let rule = savedRule(place), !busy.contains(key) else { return }
        removing.insert(key)
        busy.insert(key)
        refusals[key] = nil
        notify.ruleChangeSent()
        dialog?.showSaving()
        let request = TeamNotifyRules.ruleDeleteRequest(teamId: teamId, ruleId: rule.ruleId)
        requests.post(request.path, request.parameters) { [weak self] response in
            guard let self else { return }
            self.busy.remove(key)
            self.removing.remove(key)
            switch TeamMenus.outcome(response) {
            case let .refused(message, _):
                self.refusals[key] = Refusal(row: row, message: message)
                self.notify.ruleChangeAnswered(nil)
                self.dialog?.clearStatus()
            case .done:
                if self.confirming?.key == key { self.confirming = nil }
                self.notes[rule.ruleId] = nil
                self.chosenDrafts.remove(key)
                self.ruleSaved(response)
                self.dialog?.showStatus(NBLocalization.text("Removed"))
            }
        }
    }

    /// A folder deleted, or a site taken out of a folder, in this dialog may have taken rules with it: the rules are
    /// read again, and the banners' summary dropped. A site's own rule leaves the editor at once (savedRule).
    func placesChanged() {
        rulesChanged?()
        if let teamId, notify.listing != nil { notify.load(teamId: teamId) }
    }

    /// The rules, read when a folder's settings open and when the Folders list first needs them.
    func readRules(always: Bool) {
        guard let teamId, always || notify.listing == nil else { return }
        notify.load(teamId: teamId)
    }

    private func ruleSaved(_ response: Any?) {
        notify.ruleChangeAnswered(response)
        if let map = (response as? [String: Any])?["notifications_by_feed"] as? [String: Any] {
            takeFeedNotifications?(map)
        }
        rulesChanged?()
    }

    // MARK: The estimate

    /// Asks for the estimate of the trigger and "how often" the place shows, saved or not: one request at a time for a
    /// place, and none again for what it already asked. An answer for what no longer shows is kept, and what shows
    /// then is asked for. Off and "Same as" send nothing, so they ask nothing.
    func wantEstimate(_ place: TeamRulePlace) {
        guard let teamId, let shown = shown(place), shown.sends else { return }
        let key = place.key
        let wanted = shown.estimateKey
        var estimate = estimates[key] ?? Estimate()
        guard !estimate.loading, estimate.asked != wanted else { return }
        estimate.loading = true
        estimate.asked = wanted
        estimates[key] = estimate
        let request = TeamNotifyRules.estimateRequest(teamId: teamId, place: place, trigger: shown.trigger,
                                                    frequency: shown.frequency, audience: shown.audience)
        requests.get(request.path, request.parameters) { [weak self] response in
            guard let self else { return }
            var answered = self.estimates[key] ?? Estimate()
            answered.loading = false
            answered.key = wanted
            answered.trigger = shown.trigger
            answered.answer = TeamNotifyEstimate(json: response)
            self.estimates[key] = answered
            self.wantEstimate(place)
        }
    }

    /// The estimate's line for what the place shows: its sentences, or that it is counting, and whether it is for what
    /// shows now (a line for something else is drawn dimmed, keeping its height). nil when no line shows: Off, "Same
    /// as", or an answer that never came.
    func estimateLine(_ place: TeamRulePlace) -> (text: String, current: Bool)? {
        guard let shown = shown(place), shown.sends else { return nil }
        let estimate = estimates[place.key]
        let wanted = shown.estimateKey
        if let estimate, !estimate.loading, estimate.key == wanted, estimate.answer == nil { return nil }
        let lines = estimate?.answer.map { TeamNotifyRules.estimateSentences($0, trigger: estimate?.trigger ?? shown.trigger) } ?? []
        let current = estimate?.answer != nil && estimate?.key == wanted && estimate?.loading == false
        return (lines.isEmpty ? NBLocalization.text("Counting the stories of the last 30 days...") : lines.joined(separator: " "), current)
    }
}

// MARK: - The banners' summary

/// What the story list's team folder banners read of the team's rules (views/story_titles_view.js team_notify_slot,
/// common/assetmodel.js team_notify_summary): the listing and the checkup, asked at most once for a team, the first time
/// a team folder's banner draws, and kept ten minutes. A rule saved or removed in the team dialog drops it (forget), and
/// a banner on screen then draws its line again from a fresh answer. A failed listing is kept, as no line, like an
/// answer. An account on no team never gets here (TeamReading.swift bannerForOpenList).
@MainActor final class TeamNotifySummary {
    static let shared = TeamNotifySummary()
    static let keepSeconds: TimeInterval = 600
    /// Posted when an answer came in or the kept answer was dropped, so a banner on screen draws again.
    static let didChange = Notification.Name("TeamNotifySummaryDidChange")

    struct Kept {
        let teamId: Int
        let account: String?
        let listing: TeamNotifyListing?
        let checkup: TeamNotifyCheckup?
        let at: Date
    }

    private(set) var kept: Kept?
    private var asking: (teamId: Int, account: String?)?
    private var stale = false
    var requests: @MainActor () -> TeamRequesting = { TeamBillingFixtures.requests() }
    var clock: () -> Date = Date.init
    var changed: @MainActor () -> Void = { NotificationCenter.default.post(name: TeamNotifySummary.didChange, object: nil) }

    /// What a banner of this team draws now: the kept answer, asked again once it is past ten minutes or dropped, or
    /// nil while the first answer is out.
    func summary(teamId: Int, account: String?) -> Kept? {
        let mine = kept.flatMap { $0.teamId == teamId && $0.account == account ? $0 : nil }
        let fresh = mine.map { !stale && clock().timeIntervalSince($0.at) < Self.keepSeconds } ?? false
        if !fresh { ask(teamId: teamId, account: account) }
        return mine
    }

    /// A rule changed in the team dialog: the next banner, or the one on screen, asks again.
    func forget() {
        guard kept != nil else { return }
        stale = true
        changed()
    }

    private func ask(teamId: Int, account: String?) {
        if let asking, asking.teamId == teamId, asking.account == account { return }
        asking = (teamId, account)
        let connection = requests()
        var answers: [String: Any] = [:]
        var left = 2
        let take: (String) -> (Any?) -> Void = { [weak self] name in
            { response in
                answers[name] = response ?? NSNull()
                left -= 1
                guard left == 0, let self, let asking = self.asking, asking.teamId == teamId, asking.account == account else { return }
                self.asking = nil
                self.stale = false
                self.kept = Kept(teamId: teamId, account: account, listing: TeamNotifyListing(json: answers["listing"]),
                                 checkup: TeamNotifyCheckup(json: answers["checkup"]), at: self.clock())
                self.changed()
            }
        }
        let listing = TeamNotifyRules.listingRequest(teamId: teamId)
        let checkup = TeamNotifyRules.checkupRequest(teamId: teamId)
        connection.get(listing.path, listing.parameters, done: take("listing"))
        connection.get(checkup.path, checkup.parameters, done: take("checkup"))
    }
}
