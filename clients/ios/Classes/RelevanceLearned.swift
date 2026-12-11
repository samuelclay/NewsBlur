//
//  RelevanceLearned.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation

/// RelevanceLearned.swift: the rules of "What relevance has learned" (RelevanceLearnedView.swift), the screen where a
/// person reviews what relevance learns from them, as the web's dialog has them
/// (media/js/newsblur/common/relevance_learned.js): the interests (GET /relevance/interests, POST /relevance/interest,
/// apps/relevance/interests.py), every More and Less press (GET /relevance/history), their own contributions (GET
/// /relevance/contributions, POST /relevance/remove_contribution), the site habits (GET /relevance/sites), the
/// header (GET /relevance/profile) and Reset (POST /relevance/reset). A side is the person's own ("personal") or, for
/// someone on a team, the team's ("team"). These rules are kept free of views so NewsBlurTests can check them.

struct RelevancePressRow: Equatable {
    let storyHash: String
    let feedId: String
    let title: String
    let permalink: String
    var date: String?
    let listedDate: String?
    var value: Int
    var lastValue: Int
    var userId: Int?
    var username: String?
    let storyGone: Bool?
}

struct RelevanceContributionRow: Equatable {
    var key: String { storyHash + ":" + kind }
    let storyHash: String
    let feedId: String
    let title: String
    let permalink: String
    let date: String?
    let kind: String
    let seconds: Int?
    var excluded: Bool
}

struct RelevanceSiteRow: Equatable {
    let feedId: String
    let affinity: Double
    let direction: Int
    let facts: [String: Any]

    static func == (lhs: RelevanceSiteRow, rhs: RelevanceSiteRow) -> Bool {
        lhs.feedId == rhs.feedId && lhs.affinity == rhs.affinity && lhs.direction == rhs.direction
    }
}

struct RelevanceEvidence: Equatable {
    let storyHash: String
    let feedId: String
    let title: String
    let permalink: String
    let value: Int
    let supports: Bool
    let userId: Int?
    let username: String?
}

struct RelevanceInterestRow: Equatable {
    let id: String
    var label: String
    var description: String
    var direction: Int
    var strength: Int
    let source: String
    let setByHand: Bool
    var paused: Bool
    var removed: Bool
    let counts: Bool
    let addedBy: Int?
    let addedByUsername: String?
    let editedBy: Int?
    let editedByUsername: String?
    let evidence: [RelevanceEvidence]
}

struct RelevanceLearning: Equatable {
    var available: Bool?
    var learnedDate: String?
    var pressesSince = 0
    var learnsAfter = 0
}

struct RelevanceMatching: Equatable {
    var resting = false
    var reason: String?
    var until: String?
    /// Credits each part of relevance took from the month (matching.used): relevance_matching, in steps of 0.05.
    var used: [String: Double] = [:]
    var available: Bool?
}

/// One edit of a side's interests (apps/relevance/views.py interest).
struct RelevanceInterestEdit: Equatable {
    var action: String
    var interestId: String?
    var text: String?
    var label: String?
    var description: String?
    var direction: Int?
    var strength: Int?
}

/// One list of the screen, for one side: its rows by kind, where paging stands, and what the interests answer adds.
struct RelevanceLearnedList: Equatable {
    var presses: [RelevancePressRow] = []
    var contributions: [RelevanceContributionRow] = []
    var sites: [RelevanceSiteRow] = []
    var interests: [RelevanceInterestRow] = []
    var feeds: [String: String] = [:]
    var cursor: String?
    var hasMore = false
    var loaded = false
    var loading = false
    var more = false
    var error: String?
    var retry = false
    var restarted = false
    var reload = false
    var ownPressCount: Int?
    /// The person's own presses saved since the count came, and how many of them were saved when the page now asked
    /// was asked, which its count holds already (as RelevanceLearnedProfile's pressDelta and deltaAsked).
    var ownDelta = 0
    var deltaAsked = 0
    var sequence = 0
    var revision = 0
    var learning: RelevanceLearning?
    var matching: RelevanceMatching?
    var teamTotals: [String: Int]?
}

/// What the header knows of a side (GET /relevance/profile).
struct RelevanceLearnedProfile: Equatable {
    var answer: [String: Any]?
    var loaded = false
    var loading = false
    var error: String?
    var retry = false
    var sequence = 0
    var pressDelta = 0
    var deltaAsked = 0

    static func == (lhs: RelevanceLearnedProfile, rhs: RelevanceLearnedProfile) -> Bool {
        lhs.loaded == rhs.loaded && lhs.loading == rhs.loading && lhs.error == rhs.error && lhs.sequence == rhs.sequence &&
            lhs.pressDelta == rhs.pressDelta && NSDictionary(dictionary: lhs.answer ?? [:]).isEqual(to: rhs.answer ?? [:])
    }
}

/// What the header card says.
struct RelevanceLearnedHeader: Equatable {
    var learned = false
    var nothing = false
    var title: String?
    var text: String?
    var people: String?
    var meta: [String] = []
    var status: String?
    var statusKind: String?
}

/// What an interest's row says and offers by its state.
struct RelevanceInterestView: Equatable {
    let status: String?
    let counts: Bool
    let note: String?
    let offers: [String]
    let who: [String]
    let evidence: [(title: String, permalink: String, feedId: String, said: String, against: Bool)]

    static func == (lhs: RelevanceInterestView, rhs: RelevanceInterestView) -> Bool {
        lhs.status == rhs.status && lhs.counts == rhs.counts && lhs.note == rhs.note && lhs.offers == rhs.offers &&
            lhs.who == rhs.who && lhs.evidence.map(\.said) == rhs.evidence.map(\.said) &&
            lhs.evidence.map(\.against) == rhs.evidence.map(\.against)
    }
}

/// What an edit's refusal or failure does.
struct RelevanceInterestRefusal: Equatable {
    let text: String
    let takes: Bool
    let reload: Bool
    let action: String?
    let actionTitle: String?
}

enum RelevanceLearnedRules {
    static let personal = "personal"
    static let team = "team"
    static let history = "history"
    /// The person's own presses on the team's side, for What you taught, asked with mine=1.
    static let mine = "own_presses"
    static let contributions = "contributions"
    static let sitesList = "sites"
    static let interestsList = "interests"
    static let interestsTab = "interests"
    static let labelChars = 60
    static let descriptionChars = 200
    static let strengths = [1, 2, 3]
    static let defaultStrength = 2
    static let affinityRange = 0.5
    static let minBar = 2
    /// The word a reset is confirmed with (apps/relevance/reset.py confirmed), kept as it is in every language.
    static let resetWord = "reset"
    static let taughtPressesShown = 3
    static let recentDays = 7.0

    // MARK: - Tabs

    /// The tabs in the web's order, each with the lists it reads. Interests comes first, so the screen opens on it.
    static func tabs() -> [(name: String, title: String)] {
        [("interests", NBLocalization.text("Interests")), ("votes", NBLocalization.text("More and less")),
         ("taught", NBLocalization.text("What you taught")), ("sites", NBLocalization.text("Sites"))]
    }

    static func tabLists(_ name: String, scope: String) -> [String] {
        switch name {
        case "interests": return [interestsList]
        case "votes": return [history]
        case "taught": return [pressList("taught", scope: scope), contributions]
        case "sites": return [sitesList]
        default: return []
        }
    }

    static func pressList(_ tab: String, scope: String) -> String { tab == "taught" && scope == team ? mine : history }

    /// The tab and side the screen opens on: the one asked for, Interests when none is, and the team's only for someone
    /// on a team.
    static func opening(tab: String?, scope: String?, onTeam: Bool) -> (tab: String, scope: String) {
        let names = tabs().map(\.name)
        return (names.contains(tab ?? "") ? tab! : names[0], scope == team && onTeam ? team : personal)
    }

    static func listKey(_ kind: String, _ scope: String) -> String { kind + ":" + scope }

    /// Whose relevance a side is and who teaches it.
    static func sideNote(_ scope: String) -> String {
        scope == team ? NBLocalization.text("Ranks the team's folders, one order for the whole team. Anyone on the team teaches it.") :
            NBLocalization.text("Ranks your own folders, and only you teach it.")
    }

    // MARK: - Pages

    static func pageParameters(_ list: RelevanceLearnedList, scope: String, more: Bool, kind: String) -> [String: String] {
        var parameters = ["scope": scope]
        if kind == mine { parameters["mine"] = "1" }
        if more, let cursor = list.cursor { parameters["cursor"] = cursor }
        return parameters
    }

    static func path(_ kind: String) -> String {
        switch kind {
        case contributions: return "/relevance/contributions"
        case sitesList: return "/relevance/sites"
        case interestsList: return "/relevance/interests"
        default: return "/relevance/history"
        }
    }

    static func pageStarted(_ list: RelevanceLearnedList, more: Bool) -> RelevanceLearnedList {
        var list = list
        list.loading = true
        list.error = nil
        list.retry = false
        list.reload = false
        list.more = more
        list.sequence += 1
        list.deltaAsked = list.ownDelta
        return list
    }

    static func string(_ value: Any?) -> String? { RelevanceWhyRules.string(value) }

    static func pressRow(_ press: [String: Any]) -> RelevancePressRow {
        let value = TeamReadStatus.intValue(press["value"]) ?? 0
        return RelevancePressRow(storyHash: press["story_hash"] as? String ?? "", feedId: string(press["story_feed_id"]) ?? "",
                                 title: press["story_title"] as? String ?? "", permalink: press["story_permalink"] as? String ?? "",
                                 date: press["date"] as? String, listedDate: press["date"] as? String, value: value,
                                 lastValue: value, userId: TeamReadStatus.intValue(press["user_id"]),
                                 username: press["username"] as? String, storyGone: press["story_gone"] as? Bool)
    }

    static func contributionRow(_ item: [String: Any]) -> RelevanceContributionRow {
        RelevanceContributionRow(storyHash: item["story_hash"] as? String ?? "", feedId: string(item["story_feed_id"]) ?? "",
                                 title: item["story_title"] as? String ?? "", permalink: item["story_permalink"] as? String ?? "",
                                 date: item["date"] as? String, kind: item["kind"] as? String ?? "",
                                 seconds: TeamReadStatus.intValue(item["seconds"]), excluded: (item["excluded"] as? Bool) == true)
    }

    static func siteRow(_ site: [String: Any]) -> RelevanceSiteRow {
        let affinity = (site["affinity"] as? NSNumber)?.doubleValue ?? 0
        return RelevanceSiteRow(feedId: string(site["feed_id"]) ?? "", affinity: affinity,
                                direction: TeamReadStatus.intValue(site["direction"]) ?? (affinity > 0 ? 1 : -1), facts: site)
    }

    static func interestRow(_ interest: [String: Any]) -> RelevanceInterestRow {
        let evidence = (interest["evidence"] as? [[String: Any]] ?? []).map { pressed in
            RelevanceEvidence(storyHash: pressed["story_hash"] as? String ?? "", feedId: string(pressed["story_feed_id"]) ?? "",
                              title: pressed["story_title"] as? String ?? "", permalink: pressed["story_permalink"] as? String ?? "",
                              value: TeamReadStatus.intValue(pressed["value"]) ?? 0,
                              supports: (pressed["supports"] as? Bool) != false,
                              userId: TeamReadStatus.intValue(pressed["user_id"]), username: pressed["username"] as? String)
        }
        let strength = TeamReadStatus.intValue(interest["strength"]) ?? defaultStrength
        return RelevanceInterestRow(
            id: string(interest["id"]) ?? "", label: interest["label"] as? String ?? "",
            description: interest["description"] as? String ?? "",
            direction: (TeamReadStatus.intValue(interest["direction"]) ?? 1) < 0 ? -1 : 1,
            strength: strengths.contains(strength) ? strength : defaultStrength, source: interest["source"] as? String ?? "",
            setByHand: (interest["set_by_hand"] as? Bool) == true, paused: (interest["paused"] as? Bool) == true,
            removed: (interest["removed"] as? Bool) == true, counts: (interest["counts"] as? Bool) != false,
            addedBy: TeamReadStatus.intValue(interest["added_by"]), addedByUsername: interest["added_by_username"] as? String,
            editedBy: TeamReadStatus.intValue(interest["edited_by"]), editedByUsername: interest["edited_by_username"] as? String,
            evidence: evidence)
    }

    static func learning(_ value: Any?) -> RelevanceLearning? {
        guard let learning = value as? [String: Any] else { return nil }
        return RelevanceLearning(available: learning["available"] as? Bool, learnedDate: learning["learned_date"] as? String,
                                 pressesSince: TeamReadStatus.intValue(learning["presses_since"]) ?? 0,
                                 learnsAfter: TeamReadStatus.intValue(learning["learns_after"]) ?? 0)
    }

    static func matching(_ value: Any?) -> RelevanceMatching? {
        guard let matching = value as? [String: Any] else { return nil }
        // RelevanceLearned.swift keeps the decimal: matching spends a twentieth of a credit a story.
        var used: [String: Double] = [:]
        for (key, credits) in matching["used"] as? [String: Any] ?? [:] {
            used[key] = AIClassifierValue.double(credits).flatMap { $0.isFinite ? $0 : nil } ?? 0
        }
        return RelevanceMatching(resting: (matching["resting"] as? Bool) == true, reason: matching["reason"] as? String,
                                 until: matching["until"] as? String, used: used, available: matching["available"] as? Bool)
    }

    /// A page arrived. The first replaces the list, a later one goes after it, leaving out any row already listed. The
    /// interests answer (an edit's answer and an interests_changed refusal alike) also says the revision the next edit
    /// names, where learning stands and whether AI matching rests.
    static func pageLoaded(_ list: RelevanceLearnedList, kind: String, answer: [String: Any]) -> RelevanceLearnedList {
        var result = list
        var feeds = list.more ? list.feeds : [:]
        for (id, feed) in answer["feeds"] as? [String: Any] ?? [:] {
            if let title = (feed as? [String: Any])?["feed_title"] as? String { feeds[id] = title }
        }
        result.feeds = feeds
        switch kind {
        case contributions:
            let rows = (answer["contributions"] as? [[String: Any]] ?? []).map(contributionRow)
            let listed = Set(list.more ? list.contributions.map(\.key) : [])
            result.contributions = (list.more ? list.contributions : []) + rows.filter { !listed.contains($0.key) }
            if let totals = answer["team_totals"] as? [String: Any] {
                result.teamTotals = totals.compactMapValues { TeamReadStatus.intValue($0) }
            }
        case sitesList:
            let rows = (answer["sites"] as? [[String: Any]] ?? []).map(siteRow)
            let listed = Set(list.more ? list.sites.map(\.feedId) : [])
            result.sites = (list.more ? list.sites : []) + rows.filter { !listed.contains($0.feedId) }
        case interestsList:
            result.interests = (answer["interests"] as? [[String: Any]] ?? []).map(interestRow)
            result.revision = TeamReadStatus.intValue(answer["revision"]) ?? 0
            result.learning = learning(answer["learning"])
            result.matching = matching(answer["matching"])
        default:
            let rows = (answer["presses"] as? [[String: Any]] ?? []).map(pressRow)
            let listed = Set(list.more ? list.presses.map(\.storyHash) : [])
            result.presses = (list.more ? list.presses : []) + rows.filter { !listed.contains($0.storyHash) }
        }
        result.cursor = answer["next_cursor"] as? String
        result.hasMore = result.cursor != nil
        result.loaded = true
        result.loading = false
        result.error = nil
        result.retry = false
        if list.more { result.restarted = false }
        if let own = answer["own_press_count"], let count = TeamReadStatus.intValue(own) {
            result.ownPressCount = count
            // RelevanceLearned.swift: the count holds the presses saved before the page was asked, not those saved since.
            result.ownDelta = list.ownDelta - list.deltaAsked
        }
        result.deltaAsked = 0
        return result
    }

    /// A page that didn't come. A cursor the server no longer takes starts the list again from the newest, saying so;
    /// a refusal says the server's message and isn't offered again; no answer offers Try again.
    static func pageFailed(_ list: RelevanceLearnedList, response: Any?) -> RelevanceLearnedList {
        let answer = response as? [String: Any]
        if answer?["reason"] as? String == "cursor_expired" {
            var restarted = RelevanceLearnedList()
            restarted.restarted = true
            restarted.reload = true
            restarted.sequence = list.sequence + 1
            return restarted
        }
        var result = list
        result.loading = false
        let refused = (TeamReadStatus.intValue(answer?["code"]) ?? 0) < 0 ? answer?["message"] as? String : nil
        result.error = refused ?? NBLocalization.text("This list didn't load. Check your connection and try again.")
        result.retry = refused == nil
        return result
    }

    static func restartedNotice() -> String {
        NBLocalization.text("The list changed while it was open, so it starts again from the newest.")
    }

    // MARK: - Presses and contributions

    /// Who made a press on the team's side: the viewer is "you", a teammate whose account is gone has no name.
    static func whoPressed(_ row: RelevancePressRow, viewerId: Int?) -> String {
        if row.userId == viewerId { return NBLocalization.text("Pressed by you") }
        guard let name = row.username, !name.isEmpty else { return NBLocalization.text("Pressed by a former teammate") }
        return String(format: NBLocalization.text("Pressed by %@"), name)
    }

    /// What a contribution taught: a story opened for 3 seconds or more is an open, one read for 30 or more a read.
    static func contributionLabel(_ row: RelevanceContributionRow) -> String {
        if row.kind == "save" { return NBLocalization.text("Saved") }
        if row.kind == "share" { return NBLocalization.text("Shared") }
        let read = row.kind == "read"
        guard let seconds = row.seconds else { return read ? NBLocalization.text("Read") : NBLocalization.text("Opened") }
        if seconds < 60 {
            return NBLocalization.plural(read ? "Read for %@ seconds" : "Opened for %@ seconds", groupedCount: seconds)
        }
        let minutes = Int((Double(seconds) / 60).rounded())
        return NBLocalization.plural(read ? "Read for %@ minutes" : "Opened for %@ minutes", groupedCount: minutes)
    }

    /// What you taught lists saves and shares apart from the stories opened, each in the server's order.
    static func taughtGroups(_ rows: [RelevanceContributionRow]) -> (saves: [RelevanceContributionRow], opened: [RelevanceContributionRow]) {
        (rows.filter { $0.kind == "save" || $0.kind == "share" }, rows.filter { $0.kind != "save" && $0.kind != "share" })
    }

    /// The person's own presses for What you taught: every press on their own side, on the team's only theirs. The
    /// first few show; count is how many still stand, from the server's own_press_count with the screen's saved presses
    /// since, or counted from the rows once the whole list is loaded.
    static func taughtPresses(_ list: RelevanceLearnedList, viewerId: Int?, scope: String) -> (rows: [RelevancePressRow], count: Int, complete: Bool) {
        let own = list.presses.filter { scope != team || $0.userId == viewerId }
        let shown = Array(own.prefix(taughtPressesShown))
        if let count = list.ownPressCount { return (shown, max(0, count + list.ownDelta), true) }
        return (shown, own.filter { $0.value != 0 }.count, list.loaded && !list.hasMore)
    }

    static func allPressesLink(count: Int, complete: Bool) -> String? {
        if complete {
            return count <= taughtPressesShown ? nil : NBLocalization.plural("All %@ in More and less", groupedCount: count)
        }
        return NBLocalization.text("See them all in More and less")
    }

    /// What Remove and Undo send for a contribution: the story, its kind and the side, with restore=1 to put it back.
    static func removeRequest(_ row: RelevanceContributionRow, scope: String, restore: Bool) -> [String: String] {
        var request = ["story_hash": row.storyHash, "kind": row.kind, "scope": scope]
        if restore { request["restore"] = "1" }
        return request
    }

    /// A press changed on the screen shows on the loaded copies of its story when the side it changed is the one that
    /// ranks the story's site: the team's for a team site, the person's own for one of theirs.
    static func showsOnLoadedStory(scope: String, isTeamSite: Bool) -> Bool { scope == team ? isTeamSite : !isTeamSite }

    static func parseDate(_ value: String?) -> Date? {
        guard let value, !value.isEmpty else { return nil }
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = formatter.date(from: value) { return date }
        formatter.formatOptions = [.withInternetDateTime]
        return formatter.date(from: value)
    }

    /// A day in the reader's own language, with its year when it isn't this one.
    static func dateLabel(_ date: Date, now: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: TeamReadStatus.language)
        let calendar = Calendar.current
        let sameYear = calendar.component(.year, from: date) == calendar.component(.year, from: now)
        formatter.setLocalizedDateFormatFromTemplate(sameYear ? "MMMMd" : "yMMMMd")
        return formatter.string(from: date)
    }

    /// When a press or contribution was made: today and yesterday with the time, then the date.
    static func whenLabel(_ value: String?, now: Date) -> String {
        guard let date = parseDate(value) else { return "" }
        let time = DateFormatter()
        time.locale = Locale(identifier: TeamReadStatus.language)
        time.setLocalizedDateFormatFromTemplate("jmm")
        let calendar = Calendar.current
        if calendar.isDate(date, inSameDayAs: now) {
            return String(format: NBLocalization.text("Today at %@"), time.string(from: date))
        }
        if let yesterday = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: yesterday) {
            return String(format: NBLocalization.text("Yesterday at %@"), time.string(from: date))
        }
        return dateLabel(date, now: now)
    }

    /// More and less groups presses of the last week apart from earlier ones, keeping the server's order.
    static func pressGroups(_ rows: [RelevancePressRow], now: Date) -> [(title: String, rows: [RelevancePressRow])] {
        var recent: [RelevancePressRow] = []
        var earlier: [RelevancePressRow] = []
        for row in rows {
            if let date = parseDate(row.listedDate ?? row.date), now.timeIntervalSince(date) < recentDays * 86400 {
                recent.append(row)
            } else {
                earlier.append(row)
            }
        }
        var groups: [(String, [RelevancePressRow])] = []
        if !recent.isEmpty { groups.append((NBLocalization.text("This week"), recent)) }
        if !earlier.isEmpty { groups.append((NBLocalization.text("Earlier"), earlier)) }
        return groups
    }

    /// One calm sentence for a tab with nothing in it.
    static func emptyText(_ tab: String, scope: String) -> String {
        let isTeam = scope == team
        switch tab {
        case "sites":
            return isTeam ? NBLocalization.text("No team site ranks up or down yet. Relevance works this out from what the team reads, saves and shares on each site, and from training a site.") :
                NBLocalization.text("No site ranks up or down yet. Relevance works this out from what you read, save and share on each site, and from training a site.")
        case "votes":
            return isTeam ? NBLocalization.text("Nobody has pressed More like this or Less like this on a team story yet. Press either on a story in a team folder and it shows here, with who pressed it.") :
                NBLocalization.text("Press More like this or Less like this on any story in your own folders, from its row, its menu or the open story, and it shows here.")
        default:
            return isTeam ? NBLocalization.text("You haven't taught the team's relevance anything yet. Open, save or share stories in team folders, or press More like this or Less like this on them, and it shows here.") :
                NBLocalization.text("Nothing yet. Open, save or share stories in your own folders, or press More like this or Less like this, and it shows here.")
        }
    }

    static func taughtNote(_ scope: String) -> String {
        scope == team ? NBLocalization.text("Teammates see your presses by name. Your reading counts only in the team's total, and nobody sees it as yours. A save or share you remove here stays saved or shared.") :
            NBLocalization.text("Everything you taught relevance on your own folders. Remove anything and it stops counting. A save or share you remove here stays saved or shared.")
    }

    // MARK: - Sites

    /// How wide a site's bar is, in percent: its affinity's strength out of the most there is.
    static func barWidth(_ affinity: Double) -> Int {
        max(minBar, Int((min(1, abs(affinity) / affinityRange) * 100).rounded()))
    }

    static func siteGroups(_ rows: [RelevanceSiteRow]) -> (up: [RelevanceSiteRow], down: [RelevanceSiteRow]) {
        (rows.filter { $0.direction > 0 }, rows.filter { $0.direction <= 0 })
    }

    static func sitesNote(_ scope: String) -> String {
        scope == team ? NBLocalization.text("Read only. Relevance works these out from the last 30 days of the team's reading, as the team's totals. To change a site for good, train it.") :
            NBLocalization.text("Read only. Relevance works these out from the last 30 days of your reading. To change a site for good, train it.")
    }

    // MARK: - Interests

    static func normalized(_ text: String?) -> String {
        (text ?? "").split(whereSeparator: { $0.isWhitespace }).joined(separator: " ")
    }

    /// What one edit sends: the side, the revision the list was read with, the action, and for it the interest and the
    /// fields it changes. More and Less go as 1 and -1 and a strength as 1 to 3.
    static func interestRequest(_ edit: RelevanceInterestEdit, scope: String, revision: Int) -> [String: String] {
        var request = ["scope": scope, "revision": String(revision), "action": edit.action]
        if let id = edit.interestId { request["interest_id"] = id }
        if edit.action == "add" {
            request["text"] = normalized(edit.text)
            request["direction"] = (edit.direction ?? 1) < 0 ? "-1" : "1"
            request["strength"] = String(strengths.contains(edit.strength ?? 0) ? edit.strength! : defaultStrength)
        } else if edit.action == "edit" {
            if let label = edit.label { request["label"] = normalized(label) }
            if let description = edit.description { request["description"] = normalized(description) }
            if let direction = edit.direction { request["direction"] = direction < 0 ? "-1" : "1" }
            if let strength = edit.strength { request["strength"] = String(strength) }
        }
        return request
    }

    /// The add, from what is typed, or nil while nothing is.
    static func addEdit(text: String, direction: Int, strength: Int) -> RelevanceInterestEdit? {
        guard !normalized(text).isEmpty else { return nil }
        return RelevanceInterestEdit(action: "add", text: text, direction: direction, strength: strength)
    }

    /// The edit Save makes from a label and description changed in place: only the fields that differ from what the
    /// editor opened with, or nil. A field the reader left alone is never sent, so it can't put back an older value.
    static func editorEdit(_ id: String, draft: RelevanceInterestState.Draft) -> RelevanceInterestEdit? {
        var edit = RelevanceInterestEdit(action: "edit", interestId: id)
        if normalized(draft.label) != normalized(draft.openedLabel) { edit.label = draft.label }
        if normalized(draft.description) != normalized(draft.openedDescription) { edit.description = draft.description }
        return edit.label == nil && edit.description == nil ? nil : edit
    }

    /// An open editor when the list takes the interests as they are now (an answer, a refusal's interests, a reload):
    /// a field the reader left alone follows the row, in the field and in what it opened with; a field the reader
    /// changed keeps what was typed.
    static func followed(_ draft: RelevanceInterestState.Draft, row: RelevanceInterestRow) -> RelevanceInterestState.Draft {
        var followed = draft
        if normalized(draft.label) == normalized(draft.openedLabel) {
            followed.label = row.label
            followed.openedLabel = row.label
        }
        if normalized(draft.description) == normalized(draft.openedDescription) {
            followed.description = row.description
            followed.openedDescription = row.description
        }
        return followed
    }

    /// An interest as the tab shows it while an edit of it waits: as the edit leaves it.
    static func interestShown(_ row: RelevanceInterestRow, pending: RelevanceInterestEdit?) -> RelevanceInterestRow {
        guard let edit = pending, edit.interestId == row.id else { return row }
        var shown = row
        switch edit.action {
        case "edit":
            if let direction = edit.direction { shown.direction = direction }
            if let strength = edit.strength { shown.strength = strength }
            if let label = edit.label { shown.label = normalized(label) }
            if let description = edit.description { shown.description = normalized(description) }
        case "pause", "resume": shown.paused = edit.action == "pause"
        case "remove", "restore": shown.removed = edit.action == "remove"
        default: break
        }
        return shown
    }

    static func interestGroups(_ rows: [RelevanceInterestRow], pending: RelevanceInterestEdit?) -> (listed: [RelevanceInterestRow], removed: [RelevanceInterestRow]) {
        let shown = rows.map { interestShown($0, pending: pending) }
        return (shown.filter { !$0.removed }, shown.filter { $0.removed })
    }

    /// Who added or changed an interest: added by someone, or learned from the side's presses, and who changed it last
    /// when that isn't whoever added it. The viewer is "you", a teammate whose account is gone "a former teammate".
    static func interestWho(_ row: RelevanceInterestRow, viewerId: Int?, scope: String) -> [String] {
        func person(_ id: Int?, _ name: String?) -> RelevanceWhyRules.Person {
            if id == viewerId { return .you }
            guard let name, !name.isEmpty else { return .former }
            return .teammate(name)
        }
        var parts: [String] = []
        let added = row.source == "added"
        if added, row.addedBy != nil {
            switch person(row.addedBy, row.addedByUsername) {
            case .you: parts.append(NBLocalization.text("Added by you"))
            case .former: parts.append(NBLocalization.text("Added by a former teammate"))
            case let .teammate(name): parts.append(String(format: NBLocalization.text("Added by %@"), name))
            }
        } else {
            parts.append(scope == team ? NBLocalization.text("Learned from the team's presses") :
                NBLocalization.text("Learned from your presses"))
        }
        if let edited = row.editedBy, !added || edited != row.addedBy {
            switch person(edited, row.editedByUsername) {
            case .you: parts.append(NBLocalization.text("Changed by you"))
            case .former: parts.append(NBLocalization.text("Changed by a former teammate"))
            case let .teammate(name): parts.append(String(format: NBLocalization.text("Changed by %@"), name))
            }
        }
        return parts
    }

    /// What an interest's row says and offers by its state. A removed one offers only Restore; any other offers More or
    /// Less, its strength, Edit, Pause or Resume, and Remove.
    static func interestView(_ row: RelevanceInterestRow, viewerId: Int?, scope: String) -> RelevanceInterestView {
        let status = row.removed ? "removed" : row.paused ? "paused" : row.counts ? nil : "not_counting"
        let note: String?
        switch status {
        case "removed": note = NBLocalization.text("Removed, so it doesn't count. Restore it to count it again.")
        case "paused": note = NBLocalization.text("Paused, so it doesn't count until it's resumed.")
        case "not_counting": note = NBLocalization.text("It doesn't count until it has a description.")
        default: note = nil
        }
        let evidence = row.evidence.map { pressed -> (String, String, String, String, Bool) in
            let more = pressed.value > 0
            let who: RelevanceWhyRules.Person = scope == team ?
                (pressed.userId == viewerId ? .you : (pressed.username ?? "").isEmpty ? .former : .teammate(pressed.username!)) : .you
            let said: String
            switch who {
            case .you: said = more ? NBLocalization.text("You said More like this") : NBLocalization.text("You said Less like this")
            case .former:
                said = more ? NBLocalization.text("A former teammate said More like this") :
                    NBLocalization.text("A former teammate said Less like this")
            case let .teammate(name):
                said = String(format: more ? NBLocalization.text("%@ said More like this") : NBLocalization.text("%@ said Less like this"), name)
            }
            return (pressed.title, pressed.permalink, pressed.feedId, said, !pressed.supports)
        }
        return RelevanceInterestView(status: status, counts: status == nil, note: note,
                                     offers: row.removed ? ["restore"] : ["direction", "strength", "edit", row.paused ? "resume" : "pause", "remove"],
                                     who: interestWho(row, viewerId: viewerId, scope: scope),
                                     evidence: evidence.map { (title: $0.0, permalink: $0.1, feedId: $0.2, said: $0.3, against: $0.4) })
    }

    static func strengthChoices() -> [(value: Int, title: String)] {
        [(1, NBLocalization.text("A little")), (2, NBLocalization.text("Some")), (3, NBLocalization.text("A lot"))]
    }

    static func evidenceToggle(count: Int, open: Bool) -> String {
        open ? NBLocalization.text("Hide stories") : NBLocalization.plural("Show %@ stories", groupedCount: count)
    }

    static func removedToggle(count: Int, open: Bool) -> String {
        open ? NBLocalization.text("Hide removed interests") : NBLocalization.plural("Show %@ removed interests", groupedCount: count)
    }

    static func interestsNote(_ scope: String) -> String {
        scope == team ? NBLocalization.text("Relevance learns the team's interests from everyone's presses on team folders, and AI matching checks new stories against each description. Anyone on the team can change them, and a change stays when relevance learns again.") :
            NBLocalization.text("Relevance learns your interests from your More like this and Less like this presses, and AI matching checks new stories against each description. Change any of them and your change stays when relevance learns again.")
    }

    /// What the tab says with no interest listed, from where learning stands.
    static func interestsEmpty(_ learning: RelevanceLearning?, scope: String) -> String {
        let isTeam = scope == team
        let learning = learning ?? RelevanceLearning()
        if learning.available == false {
            return isTeam ? NBLocalization.text("No interests yet. Relevance isn't learning the team's interests from presses right now, but anyone on the team can add one in their own words.") :
                NBLocalization.text("No interests yet. Relevance isn't learning interests from presses right now, but you can add one in your own words.")
        }
        let needed = learning.learnsAfter
        let made = learning.pressesSince
        if needed > 0 && made >= needed {
            return isTeam ? NBLocalization.text("No interests yet. Relevance learns the team's from its latest presses within a day.") :
                NBLocalization.text("No interests yet. Relevance learns yours from your latest presses within a day.")
        }
        let how = NBLocalization.plural(isTeam ?
            "No interests yet. After %@ presses of More like this or Less like this on team stories, relevance learns what the team's presses have in common." :
            "No interests yet. After %@ presses of More like this or Less like this, relevance learns what your presses have in common.",
            groupedCount: needed)
        if made == 0 { return how }
        let since = learning.learnedDate != nil
        let soFar = NBLocalization.plural(isTeam ? (since ? "The team has made %@ since it last learned." : "The team has made %@ so far.") :
            (since ? "You've made %@ since it last learned." : "You've made %@ so far."), groupedCount: made)
        return how + " " + soFar
    }

    static func addHint(_ learning: RelevanceLearning?) -> String {
        learning?.available == false ? NBLocalization.text("AI matching checks new stories against what you write.") :
            NBLocalization.text("Once it is added, it is rewritten in neutral words for AI matching, and you can edit it.")
    }

    /// What the new interest says once an add is saved: whether its description is the server's neutral rewrite.
    static func addedNote(_ row: RelevanceInterestRow?, typed: String) -> String? {
        guard let row else { return nil }
        return normalized(row.description) != normalized(typed) ?
            NBLocalization.text("Added. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.") :
            NBLocalization.text("Added.")
    }

    /// What an interest says once a description edited in place is saved: nothing when it is as typed.
    static func editedNote(_ row: RelevanceInterestRow?, typed: String) -> String? {
        guard let row, normalized(row.description) != normalized(typed) else { return nil }
        return NBLocalization.text("Saved. Its description above is what you wrote, in neutral words for AI matching. Edit it if it reads wrong.")
    }

    /// The interest an add made: one in the answer not listed before, added by the person.
    static func addedRow(_ rows: [RelevanceInterestRow], before: [String], viewerId: Int?) -> RelevanceInterestRow? {
        rows.first { !before.contains($0.id) && $0.source == "added" && $0.addedBy == viewerId }
    }

    /// What an edit's refusal or failure does: the server's message at the edit; interests_changed carries the
    /// interests as they are now, which the list takes, and offers Save again; a refusal that names no interests, or
    /// not_found, asks for the list again; no answer offers Try again; any other refusal offers nothing.
    static func interestRefusal(_ response: Any?) -> RelevanceInterestRefusal {
        if let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]), code < 0 {
            let reason = answer["reason"] as? String
            let known: [String: String] = [
                "not_allowed": NBLocalization.text("Relevance comes with Premium Archive."),
                "invalid_scope": NBLocalization.text("Choose your own relevance or your team's."),
                "invalid": NBLocalization.text("Give the interest a description of up to 200 characters, More or Less, and a strength from 1 to 3."),
                "not_found": NBLocalization.text("That interest is no longer there."),
                "interests_changed": NBLocalization.text("These interests changed while you were editing. Your edit is still here, so save it again to apply it."),
                "too_many": NBLocalization.text("That's as many interests as relevance keeps. Remove one to add another."),
                "no_team": NBLocalization.text("You aren't on a team.")
            ]
            let changed = reason == "interests_changed"
            let message = (answer["message"] as? String).flatMap { $0.isEmpty ? nil : $0 }
            return RelevanceInterestRefusal(
                text: message ?? reason.flatMap { known[$0] } ?? NBLocalization.text("That change couldn't be saved."),
                takes: changed && answer["interests"] != nil,
                reload: (changed && answer["interests"] == nil) || reason == "not_found",
                action: changed ? "save_again" : nil, actionTitle: changed ? NBLocalization.text("Save again") : nil)
        }
        return RelevanceInterestRefusal(text: NBLocalization.text("Couldn't save. Check your connection and try again."),
                                        takes: false, reload: false, action: "retry", actionTitle: NBLocalization.text("Try again"))
    }

    /// The server's day (YYYY-MM-DD) as that day in the reader's own time zone.
    static func parseDay(_ value: String?) -> Date? {
        guard let value else { return nil }
        let parts = value.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3, value.count == 10 else { return nil }
        return Calendar.current.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2]))
    }

    /// The line that says AI matching rests on the month's credits, until the day the month turns, and that stories are
    /// still ranked from reading and training. Learning interests carries on while matching rests, since it spends no
    /// credits. A plan without credits (reason "plan") and a server without AI matching (available false) say nothing
    /// here.
    static func interestsResting(_ matching: RelevanceMatching?, scope: String, now: Date) -> String? {
        guard let matching, matching.available != false, matching.resting, matching.reason == "credits" else { return nil }
        let isTeam = scope == team
        guard let until = parseDay(matching.until) else {
            return isTeam ? NBLocalization.text("AI matching is paused for the rest of the month. Stories are still ranked from the team's reading and training.") :
                NBLocalization.text("AI matching is paused for the rest of the month. Stories are still ranked from your reading and training.")
        }
        return String(format: isTeam ?
            NBLocalization.text("AI matching is paused until %@. Stories are still ranked from the team's reading and training.") :
            NBLocalization.text("AI matching is paused until %@. Stories are still ranked from your reading and training."),
            dateLabel(until, now: now))
    }

    /// What AI matching stories with interests used this month, in credits (matching.used relevance_matching), the only
    /// part of relevance that spends any: learning interests from presses and rewriting those added by hand spend none.
    /// Matching spends a flat price a story (apps/analyzer/ai_credits.py RELEVANCE_STORIES_PER_CREDIT), so the figure
    /// moves in steps of 0.05, and it reads as the Credits screen reads credits (AIClassifiers.swift
    /// AICreditsFormat.creditsText): whole credits, and "Less than 1 credit" for a fraction under one. A figure the
    /// answer doesn't carry reads 0. On a team they are the team's credits, which the note says. Nothing for a plan
    /// without credits or a server without AI matching.
    static func interestsCredits(_ matching: RelevanceMatching?, onTeam: Bool) -> (title: String, note: String?, rows: [(title: String, amount: String)])? {
        guard let matching, matching.available != false, matching.reason != "plan" else { return nil }
        return (NBLocalization.text("Credits used this month"),
                onTeam ? NBLocalization.text("Everyone on the team uses the team's credits, so these count all of the team's relevance.") : nil,
                [(NBLocalization.text("Matching stories with interests"),
                  AICreditsFormat.creditsText(matching.used["relevance_matching"] ?? 0))])
    }

    // MARK: - The header

    /// Whether a side's interests rank stories: one counts and the server has AI matching. nil until the list is read.
    static func interestsRank(_ list: RelevanceLearnedList?) -> Bool? {
        guard let list, list.loaded else { return nil }
        if list.matching?.available == false { return false }
        return list.interests.contains { $0.counts && !$0.paused && !$0.removed }
    }

    /// "Learned from 412 stories the team read, 38 saves and shares, and 21 presses", each count in its own plural.
    static func learnedFromSentence(read: Int, saves: Int, presses: Int, team isTeam: Bool) -> String {
        let stories = NBLocalization.plural(isTeam ? "%@ stories the team read" : "%@ stories you read", groupedCount: read)
        let saved = NBLocalization.plural("%@ saves and shares", groupedCount: saves)
        let pressed = NBLocalization.plural("%@ presses", groupedCount: presses)
        return String(format: NBLocalization.text("Learned from %1$@, %2$@, and %3$@."), stories, saved, pressed)
    }

    /// What the header says of a side. One that learned nothing has nothing to go on, unless its interests rank stories.
    /// One that learned says what from, and on the team's that these are the team's totals. The day of a reset and a
    /// rebuild's state show on their own.
    static func header(_ profile: RelevanceLearnedProfile, scope: String, now: Date, rankedByInterests: Bool?) -> RelevanceLearnedHeader {
        let answer = profile.answer ?? [:]
        let isTeam = scope == team
        let totals = answer["totals"] as? [String: Any] ?? [:]
        var result = RelevanceLearnedHeader()
        result.learned = (answer["exists"] as? Bool) == true && (answer["learned"] as? Bool) == true
        if result.learned {
            let read = TeamReadStatus.intValue(totals["stories_read"]) ?? 0
            let saves = TeamReadStatus.intValue(totals["saves_and_shares"]) ?? 0
            let presses = max(0, (TeamReadStatus.intValue(totals["presses"]) ?? 0) + profile.pressDelta)
            result.title = read > 0 || saves > 0 || presses > 0 ?
                learnedFromSentence(read: read, saves: saves, presses: presses, team: isTeam) :
                (isTeam ? NBLocalization.text("Learned from the team's training so far.") : NBLocalization.text("Learned from your training so far."))
            if isTeam {
                let people = TeamReadStatus.intValue(totals["people"]) ?? 1
                result.people = people > 1 ?
                    NBLocalization.plural("Totals for all %@ of you, on team folders only. Nobody's private reading is counted.", groupedCount: people) :
                    NBLocalization.text("Totals for you, on team folders only. Nobody's private reading is counted.")
            }
            let examples = TeamReadStatus.intValue((answer["examples"] as? [String: Any])?["total"]) ?? 0
            if examples > 0 { result.meta.append(NBLocalization.plural("%@ stories to compare with", groupedCount: examples)) }
            let sites = TeamReadStatus.intValue(answer["sites"]) ?? 0
            if sites > 0 { result.meta.append(NBLocalization.plural("%@ sites ranked by habit", groupedCount: sites)) }
        } else if rankedByInterests != true {
            result.nothing = true
            result.title = NBLocalization.text("Nothing to go on yet")
            result.text = isTeam ? NBLocalization.text("Every story in team folders is Neutral for now. Press More like this or Less like this on a few team stories and they'll start to sort.") :
                NBLocalization.text("Every story is Neutral for now. Press More like this or Less like this on a few stories and they'll start to sort.")
        }
        if let reset = parseDate(answer["reset_date"] as? String) {
            result.meta.append(String(format: NBLocalization.text("Reset on %@"), dateLabel(reset, now: now)))
        }
        if (answer["rebuilding"] as? Bool) == true {
            result.statusKind = "rebuilding"
            result.status = NBLocalization.text("Learning from the latest presses and reading. This takes a minute or two.")
        } else if answer["state"] as? String == "failed" {
            result.statusKind = "failed"
            result.status = NBLocalization.text("The last update didn't finish. Relevance keeps ranking with what it learned before and tries again later.")
        }
        return result
    }

    static func profileFailed(_ profile: RelevanceLearnedProfile, response: Any?) -> RelevanceLearnedProfile {
        var result = profile
        result.loading = false
        let answer = response as? [String: Any]
        let refused = (TeamReadStatus.intValue(answer?["code"]) ?? 0) < 0 ? answer?["message"] as? String : nil
        result.error = refused ?? NBLocalization.text("What relevance has learned didn't load. Check your connection and try again.")
        result.retry = refused == nil
        return result
    }

    // MARK: - Reset

    /// The word typed matches as the server matches it: trimmed, in any case.
    static func resetMatches(_ typed: String) -> Bool {
        typed.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() == resetWord
    }

    static func resetRequest(scope: String, typed: String) -> [String: String] {
        ["scope": scope, "confirm": typed.trimmingCharacters(in: .whitespacesAndNewlines)]
    }

    static func resetPrompt() -> String { String(format: NBLocalization.text("Type \"%@\" to confirm"), resetWord) }

    static func resetMistyped() -> String { String(format: NBLocalization.text("Type \"%@\" to reset relevance."), resetWord) }

    /// What Reset asks: on whose relevance, what it forgets with how many presses the header counted, what it keeps,
    /// and on the team's that the reset is everyone's and the team's Activity names who did it.
    static func resetQuestion(scope: String, presses: Int?, teamName: String?) -> (question: String, text: String) {
        let isTeam = scope == team
        let forgets: String
        if isTeam {
            forgets = (presses ?? 0) > 0 ?
                NBLocalization.plural("It forgets the team's presses, %@ of them in folders you see, and what it learned from the team's reading, saves and shares.", groupedCount: presses!) :
                NBLocalization.text("It forgets the team's presses and what it learned from the team's reading, saves and shares.")
        } else {
            forgets = (presses ?? 0) > 0 ?
                NBLocalization.plural("It forgets your %@ presses and what it learned from your reading, saves and shares.", groupedCount: presses!) :
                NBLocalization.text("It forgets your presses and what it learned from your reading, saves and shares.")
        }
        let question = isTeam ? String(format: NBLocalization.text("Reset relevance for everyone on %@?"), teamName ?? "") :
            NBLocalization.text("Reset your relevance?")
        let parts = [forgets,
                     isTeam ? NBLocalization.text("The team's interests go too, those added by hand among them.") :
                        NBLocalization.text("Your interests go too, those you added among them."),
                     isTeam ? NBLocalization.text("Training, saved and shared stories, and what everyone has read stay as they are.") :
                        NBLocalization.text("Your training, saved and shared stories, and what you have read stay as they are."),
                     isTeam ? NBLocalization.text("The team's Activity will show that you reset it.") : nil]
        return (question, parts.compactMap { $0 }.joined(separator: " "))
    }

    static func resetDone(_ scope: String) -> String {
        scope == team ? NBLocalization.text("The team's relevance was reset. It learns again from what anyone on the team does from now on.") :
            NBLocalization.text("Your relevance was reset. It learns again from what you do from now on.")
    }

    static func resetFailed(_ response: Any?) -> (text: String, retry: Bool) {
        if let answer = response as? [String: Any], let code = TeamReadStatus.intValue(answer["code"]), code < 0 {
            return ((answer["message"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? resetMistyped(), false)
        }
        return (NBLocalization.text("Couldn't reset. Try again."), true)
    }

    /// The lists a reset of a side empties, every tab's, to be asked again from the top.
    static func resetLists(_ scope: String) -> [String] {
        [interestsList, history, mine, contributions, sitesList].map { listKey($0, scope) }
    }
}
