//
//  TeamCoverage.swift
//  NewsBlur
//
//  Copyright © 2026 NewsBlur. All rights reserved.
//

import Foundation
import CoreGraphics

/// TeamCoverage.swift: the rules of the team dialog's Coverage tab (TeamCoverageView.swift), from the one answer the
/// server gives it (apps/team/coverage.py team_coverage, GET /team/coverage): which folders are columns and in what
/// order, which are called out and the sentence for each, each cell of the grid, each teammate's row, how much is still
/// to read by the reader's unread view, what the viewer may press, and Coverage after one of their own assignments. The
/// rules are the web's (media/js/newsblur/common/team_coverage.js, node/tests/team_coverage.test.js).

/// Unread counts: Focus, unscored and hidden stories.
struct TeamCoverageCounts: Equatable {
    var ps = 0
    var nt = 0
    var ng = 0

    init(ps: Int = 0, nt: Int = 0, ng: Int = 0) {
        self.ps = ps
        self.nt = nt
        self.ng = ng
    }

    init?(json: Any?) {
        guard let counts = json as? [String: Any] else { return nil }
        ps = TeamReadStatus.intValue(counts["ps"]) ?? 0
        nt = TeamReadStatus.intValue(counts["nt"]) ?? 0
        ng = TeamReadStatus.intValue(counts["ng"]) ?? 0
    }
}

/// One assignee's own backlog in a read receipts folder.
struct TeamCoverageBacklog: Equatable {
    let userId: Int
    let unread: TeamCoverageCounts
    let recountPending: Bool
    let lastRead: Int?
    let caughtUp: Bool
    let stale: Bool

    init?(json: Any?) {
        guard let entry = json as? [String: Any], let userId = TeamReadStatus.intValue(entry["user_id"]) else { return nil }
        self.userId = userId
        self.unread = TeamCoverageCounts(json: entry["unread"]) ?? TeamCoverageCounts()
        self.recountPending = (entry["recount_pending"] as? NSNumber)?.boolValue == true
        self.lastRead = TeamReadStatus.intValue(entry["last_read"])
        self.caughtUp = (entry["caught_up"] as? NSNumber)?.boolValue == true
        self.stale = (entry["stale"] as? NSNumber)?.boolValue == true
    }
}

/// Who last read a folder and when (a Unix time). username is filled in for someone who has left too, and nil for an
/// account since deleted.
struct TeamCoverageLastRead: Equatable {
    let userId: Int?
    let date: Int
    let username: String?
}

/// One folder of Coverage.
struct TeamCoverageFolder: Equatable, Identifiable {
    let folderId: Int?
    let parentId: Int?
    let title: String
    let readMode: String
    let assignees: [Int]
    let unassigned: Bool
    let stale: Bool
    let staleAssignees: [Int]
    /// Whether one count for the team is shown (shared folders, apps/team/coverage.py coverage_shows).
    let showsReading: Bool
    let unread: TeamCoverageCounts?
    let lastRead: TeamCoverageLastRead?
    /// Each assignee's own backlog in a read receipts folder, nil in other modes.
    let backlogs: [TeamCoverageBacklog]?
    /// How many sites sit directly in it, nil when the answer doesn't say.
    let ownSites: Int?
    /// Who gets it, nil for everyone.
    let audience: [Int]?
    /// Coverage and schedules fields (Step 18).
    let onDuty: [Int]?
    let scheduleFallback: Bool
    let nextChange: Int?
    let nextOnDuty: [Int]?
    let gapsHours: Double?
    let firstRead: TeamFirstReadSummary?
    let slow: Bool

    var id: String { folderId.map(String.init) ?? "root" }
    var isRoot: Bool { parentId == nil }

    init?(json: Any?) {
        guard let folder = json as? [String: Any] else { return nil }
        folderId = TeamReadStatus.intValue(folder["id"])
        parentId = TeamReadStatus.intValue(folder["parent_id"])
        title = folder["title"] as? String ?? ""
        readMode = folder["read_mode"] as? String ?? "shared"
        assignees = (folder["assignees"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        unassigned = (folder["unassigned"] as? NSNumber)?.boolValue == true
        stale = (folder["stale"] as? NSNumber)?.boolValue == true
        staleAssignees = (folder["stale_assignees"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        showsReading = (folder["shows_reading"] as? NSNumber)?.boolValue == true
        unread = TeamCoverageCounts(json: folder["unread"])
        if let read = folder["last_read"] as? [String: Any], let date = TeamReadStatus.intValue(read["date"]) {
            lastRead = TeamCoverageLastRead(userId: TeamReadStatus.intValue(read["user_id"]), date: date,
                                            username: read["username"] as? String)
        } else {
            lastRead = nil
        }
        backlogs = (folder["backlogs"] as? [Any]).map { $0.compactMap(TeamCoverageBacklog.init(json:)) }
        ownSites = TeamReadStatus.intValue(folder["own_sites"])
        audience = TeamFolderRules.audience(folder["audience"])
        onDuty = (folder["on_duty"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        scheduleFallback = (folder["schedule_fallback"] as? NSNumber)?.boolValue == true
        nextChange = TeamReadStatus.intValue(folder["next_change"])
        nextOnDuty = (folder["next_on_duty"] as? [Any]).map { $0.compactMap(TeamReadStatus.intValue) }
        gapsHours = (folder["gaps_hours"] as? NSNumber)?.doubleValue
        firstRead = TeamFirstReadSummary(json: folder["first_read"])
        slow = (folder["slow"] as? NSNumber)?.boolValue == true
    }

    /// The same folder with another list of assignees, after an assignment of the viewer's own: it is called out for
    /// having nobody only while it holds sites, and an assignee taken off is no longer called out as behind.
    func assigned(_ list: [Int], holdsSites: Bool) -> TeamCoverageFolder {
        TeamCoverageFolder(copying: self, assignees: list, unassigned: list.isEmpty && holdsSites)
    }

    private init(copying folder: TeamCoverageFolder, assignees: [Int], unassigned: Bool) {
        folderId = folder.folderId
        parentId = folder.parentId
        title = folder.title
        readMode = folder.readMode
        self.assignees = assignees
        self.unassigned = unassigned
        stale = folder.stale
        staleAssignees = folder.backlogs == nil ? folder.staleAssignees : folder.staleAssignees.filter { assignees.contains($0) }
        showsReading = folder.showsReading
        unread = folder.unread
        lastRead = folder.lastRead
        backlogs = folder.backlogs?.filter { assignees.contains($0.userId) }
        ownSites = folder.ownSites
        audience = folder.audience
        onDuty = folder.onDuty
        scheduleFallback = folder.scheduleFallback
        nextChange = folder.nextChange
        nextOnDuty = folder.nextOnDuty
        gapsHours = folder.gapsHours
        firstRead = folder.firstRead
        slow = folder.slow
    }
}

/// One teammate of Coverage.
struct TeamCoveragePerson: Equatable, Identifiable {
    let userId: Int
    let username: String
    let role: String
    let photoURL: String?
    let assigned: [Int]
    let lastRead: Int?
    let onDutyIn: [Int]
    let timeOff: TeamTimeOff?

    var id: Int { userId }

    init?(json: Any?) {
        guard let person = json as? [String: Any], let userId = TeamReadStatus.intValue(person["user_id"]) else { return nil }
        self.userId = userId
        username = person["username"] as? String ?? ""
        role = person["role"] as? String ?? "member"
        photoURL = person["photo_url"] as? String
        assigned = (person["assigned"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        lastRead = TeamReadStatus.intValue(person["last_read"])
        onDutyIn = (person["on_duty_in"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        timeOff = TeamTimeOff(json: person["time_off"])
    }

    init(copying person: TeamCoveragePerson, assigned: [Int]) {
        userId = person.userId
        username = person.username
        role = person.role
        photoURL = person.photoURL
        self.assigned = assigned
        lastRead = person.lastRead
        onDutyIn = person.onDutyIn
        timeOff = person.timeOff
    }
}

/// Coverage as GET /team/coverage answers it.
struct TeamCoverage: Equatable {
    let teamId: Int
    /// The answer's own time, from which every "days ago" is counted.
    let asOf: Int
    let canEdit: Bool
    let staleDays: Int
    let staleDaysEditors: [Int]
    var folders: [TeamCoverageFolder]
    var people: [TeamCoveragePerson]
    var timeOff: [TeamTimeOff]

    init?(json: Any?) {
        guard let coverage = json as? [String: Any], let teamId = TeamReadStatus.intValue(coverage["team_id"]),
              let folders = coverage["folders"] as? [Any] else { return nil }
        self.teamId = teamId
        asOf = TeamReadStatus.intValue(coverage["as_of"]) ?? Int(Date().timeIntervalSince1970)
        canEdit = (coverage["can_edit"] as? NSNumber)?.boolValue == true
        staleDays = TeamReadStatus.intValue(coverage["stale_days"]) ?? 7
        staleDaysEditors = (coverage["stale_days_editors"] as? [Any] ?? []).compactMap(TeamReadStatus.intValue)
        self.folders = folders.compactMap(TeamCoverageFolder.init(json:))
        people = (coverage["people"] as? [Any] ?? []).compactMap(TeamCoveragePerson.init(json:))
        timeOff = (coverage["time_off"] as? [Any] ?? []).compactMap(TeamTimeOff.init(json:))
    }

    func folder(_ folderId: Int?) -> TeamCoverageFolder? { folders.first { $0.folderId == folderId } }
    func person(_ userId: Int) -> TeamCoveragePerson? { people.first { $0.userId == userId } }
}

/// The reader's unread view, which "still to read" counts by (the feed list's Focus, Unread and All).
enum TeamUnreadView: Equatable {
    case positive, neutral, negative

    /// NewsBlurAppDelegate.m selectedIntelligence: 1 (Focus) and 2 (Saved) count Focus stories, -1 (All) every
    /// story, and 0 (Unread) Focus and unscored ones.
    static func of(selectedIntelligence: Int) -> TeamUnreadView {
        selectedIntelligence >= 1 ? .positive : selectedIntelligence < 0 ? .negative : .neutral
    }
}

/// What Coverage shows of one assignee's backlog by the reader's unread view (team_coverage.js backlog_view). A count
/// that waits for their next visit is shown as pending and never as caught up, and caught up is the server's word,
/// which leaves out hidden stories, so in the view that counts those a caught up assignee can still have some.
struct TeamBacklogView: Equatable {
    let userId: Int
    let count: Int
    let caughtUp: Bool
    let pending: Bool
    let lastRead: Int?
    let stale: Bool
}

/// One cell of the grid.
struct TeamCoverageCell: Equatable {
    enum State: Equatable { case assigned, open, none }
    let state: State
    let pressable: Bool
}

/// A folder the callout names, and why.
struct TeamCoverageNeed: Equatable {
    let folder: TeamCoverageFolder
    let unassigned: Bool
    let stale: Bool
    /// In a read receipts folder, each assignee who hasn't read it lately, with days since their own last read.
    let behind: [(userId: Int, days: Int?)]
    let days: Int?

    static func == (lhs: TeamCoverageNeed, rhs: TeamCoverageNeed) -> Bool {
        lhs.folder == rhs.folder && lhs.unassigned == rhs.unassigned && lhs.stale == rhs.stale && lhs.days == rhs.days &&
            lhs.behind.map(\.userId) == rhs.behind.map(\.userId) && lhs.behind.map(\.days) == rhs.behind.map(\.days)
    }
}

/// A teammate's row of the list by person.
struct TeamCoveragePersonRow: Equatable {
    let person: TeamCoveragePerson
    let folders: [TeamCoverageFolder]
    /// The ids of their folders called out for going unread.
    let stale: [Int?]
    let stillToRead: Int?
    let pending: Bool
    let lastRead: Int?
}

enum TeamCoverageRules {
    static let staleChoices = [3, 7, 14, 30]
    private static let daySeconds = 24 * 60 * 60

    // MARK: - Columns and cells

    /// The grid's columns, in the server's order. The team's top level folder mostly holds other folders, so it is a
    /// column only when sites sit directly in it; for an answer that doesn't say, only when it is called out for having
    /// nobody assigned, which the server says only of a folder holding sites of its own.
    static func columns(_ coverage: TeamCoverage) -> [TeamCoverageFolder] {
        coverage.folders.filter { folder in
            guard folder.isRoot else { return true }
            return folder.ownSites.map { $0 > 0 } ?? folder.unassigned
        }
    }

    static func gets(_ coverage: TeamCoverage, _ folderId: Int?, _ userId: Int) -> Bool {
        TeamFolderRules.sees(coverage.folder(folderId)?.audience, userId)
    }

    /// Every teammate sees all of Coverage; only those who may edit the team's folders assign and change the days.
    static func canAssign(_ coverage: TeamCoverage) -> Bool { coverage.canEdit }

    /// One cell: assigned, open (gets the folder, not assigned) or none (doesn't get it). assignees is the folder's
    /// list as shown, which while an assignment is out is the one being sent.
    static func cell(_ coverage: TeamCoverage, person: TeamCoveragePerson, folder: TeamCoverageFolder, assignees: [Int]? = nil) -> TeamCoverageCell {
        let state: TeamCoverageCell.State = (assignees ?? folder.assignees).contains(person.userId) ? .assigned :
            gets(coverage, folder.folderId, person.userId) ? .open : .none
        return TeamCoverageCell(state: state, pressable: canAssign(coverage) && state != .none)
    }

    /// The folder's whole new list of assignees with one teammate assigned or not, as /team/folders/assignees takes it.
    static func assignList(_ assignees: [Int], userId: Int, assign: Bool) -> [Int] {
        var list = assignees.filter { $0 != userId }
        if assign { list.append(userId) }
        return list
    }

    static func daysBetween(_ asOf: Int, _ date: Int) -> Int {
        max(0, (asOf - date) / daySeconds)
    }

    // MARK: - What is called out

    static func backlog(_ folder: TeamCoverageFolder, _ userId: Int) -> TeamCoverageBacklog? {
        folder.backlogs?.first { $0.userId == userId }
    }

    static func backlogView(_ entry: TeamCoverageBacklog, _ view: TeamUnreadView) -> TeamBacklogView {
        TeamBacklogView(userId: entry.userId, count: unreadTotal(entry.unread, view) ?? 0, caughtUp: entry.caughtUp && !entry.recountPending,
                        pending: entry.recountPending, lastRead: entry.lastRead, stale: entry.stale)
    }

    /// Whether a folder is called out: nobody assigned while it holds sites, stories waiting while nobody has read it
    /// for the team's number of days, or in a read receipts folder, an assignee who hasn't.
    static func flagged(_ folder: TeamCoverageFolder) -> Bool {
        folder.unassigned || folder.stale || !folder.staleAssignees.isEmpty
    }

    /// The folders that need someone, in the grid's order, and why, with days from the answer's own time.
    static func needs(_ coverage: TeamCoverage) -> [TeamCoverageNeed] {
        columns(coverage).filter(flagged).map { folder in
            let behind = folder.staleAssignees.filter { coverage.person($0) != nil }.map { userId -> (userId: Int, days: Int?) in
                (userId, backlog(folder, userId)?.lastRead.map { daysBetween(coverage.asOf, $0) })
            }
            let read = folder.stale ? folder.lastRead?.date : nil
            return TeamCoverageNeed(folder: folder, unassigned: folder.unassigned, stale: folder.stale, behind: behind,
                                    days: read.map { daysBetween(coverage.asOf, $0) })
        }
    }

    /// What the callout says of one folder, in the web's words.
    static func needSentences(_ coverage: TeamCoverage, _ need: TeamCoverageNeed) -> [String] {
        let folder = need.folder.title
        if need.unassigned && need.stale {
            guard let days = need.days else {
                return [String(format: NBLocalization.text("%@ has no one assigned, and nobody has read it yet."), folder)]
            }
            return [TeamReadStatus.plural(NBLocalization.text("%2$@ has no one assigned, and nobody has read it in %1$@ days."),
                                          [NSNumber(value: days), folder])]
        }
        if need.unassigned { return [String(format: NBLocalization.text("%@ has no one assigned."), folder)] }
        if !need.behind.isEmpty {
            return need.behind.map { assignee in
                let name = coverage.person(assignee.userId)?.username ?? ""
                guard let days = assignee.days else {
                    return String(format: NBLocalization.text("%1$@ hasn't read %2$@ yet."), name, folder)
                }
                return TeamReadStatus.plural(NBLocalization.text("%2$@ hasn't read %3$@ in %1$@ days."), [NSNumber(value: days), name, folder])
            }
        }
        var sentences = [need.days.map {
            TeamReadStatus.plural(NBLocalization.text("Nobody has read %2$@ in %1$@ days."), [NSNumber(value: $0), folder])
        } ?? String(format: NBLocalization.text("Nobody has read %@ yet."), folder)]
        let assignees = need.folder.assignees
        if !assignees.isEmpty {
            let names = TeamReadStatus.listNames(assignees.compactMap { coverage.person($0)?.username })
            sentences.append(TeamReadStatus.plural(NBLocalization.text("%2$@ are assigned."), [NSNumber(value: assignees.count), names]))
        }
        return sentences
    }

    static func calloutTitle(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ folders need someone"), [NSNumber(value: count)])
    }

    static func allClear(_ coverage: TeamCoverage) -> String {
        TeamReadStatus.plural(NBLocalization.text("Every folder has someone assigned, and none has gone unread for %@ days."),
                              [NSNumber(value: coverage.staleDays)])
    }

    // MARK: - Still to read

    /// Counts summed as the feed list sums a folder: Focus stories alone, those and unscored ones, or every story.
    static func unreadTotal(_ counts: TeamCoverageCounts?, _ view: TeamUnreadView) -> Int? {
        guard let counts else { return nil }
        switch view {
        case .positive: return counts.ps
        case .negative: return counts.ps + counts.nt + counts.ng
        case .neutral: return counts.ps + counts.nt
        }
    }

    /// How much of a folder is still to read for the team, or nil for a folder whose reading isn't shown.
    static func stillToRead(_ folder: TeamCoverageFolder, _ view: TeamUnreadView) -> Int? {
        folder.showsReading ? unreadTotal(folder.unread, view) : nil
    }

    /// A read receipts folder's "1 of 2 caught up", or nil.
    static func caughtUpLine(_ folder: TeamCoverageFolder) -> (count: Int, total: Int)? {
        guard let backlogs = folder.backlogs, !backlogs.isEmpty else { return nil }
        return (backlogs.filter { $0.caughtUp && !$0.recountPending }.count, backlogs.count)
    }

    /// Each teammate's row: their folders in the grid's order, the ones called out for going unread, how much is still
    /// to read in them (a folder inside another of theirs that already counts it isn't counted again), and their last
    /// read, the latest of the team's answer and their own backlogs.
    static func personRows(_ coverage: TeamCoverage, _ view: TeamUnreadView) -> [TeamCoveragePersonRow] {
        let columns = columns(coverage)
        return coverage.people.map { person in
            let folders = columns.filter { $0.folderId.map(person.assigned.contains) ?? false }
            let ids = folders.map(\.folderId)
            var total: Int?
            var pending = false
            var lastRead = person.lastRead
            for folder in folders {
                let own = backlog(folder, person.userId)
                if let read = own?.lastRead, read > (lastRead ?? 0) { lastRead = read }
                if !folder.showsReading && own == nil { continue }
                var parent = folder.parentId
                var counted = false
                while let parentId = parent, let above = coverage.folder(parentId) {
                    if ids.contains(above.folderId) && (backlog(above, person.userId) != nil || (above.showsReading && folder.showsReading)) {
                        counted = true
                        break
                    }
                    parent = above.parentId
                }
                if counted { continue }
                if let own {
                    total = (total ?? 0) + (unreadTotal(own.unread, view) ?? 0)
                    if own.recountPending { pending = true }
                } else {
                    total = (total ?? 0) + (stillToRead(folder, view) ?? 0)
                }
            }
            let stale = folders.filter { $0.stale || $0.staleAssignees.contains(person.userId) }.map(\.folderId)
            return TeamCoveragePersonRow(person: person, folders: folders, stale: stale, stillToRead: total, pending: pending,
                                         lastRead: lastRead)
        }
    }

    // MARK: - Words

    /// Who last read a folder, as the viewer names them.
    static func lastReader(_ folder: TeamCoverageFolder, viewerId: Int?) -> String? {
        guard let read = folder.lastRead else { return nil }
        if let viewerId, read.userId == viewerId { return NBLocalization.text("you") }
        return read.username ?? NBLocalization.text("a former teammate")
    }

    /// How long ago, short enough for a grid column: "just now", "14 min", "3 hours", "9 days".
    static func shortAgo(_ secondsAgo: Int) -> String {
        let seconds = max(0, secondsAgo)
        if seconds < 60 { return NBLocalization.text("just now") }
        if seconds < 60 * 60 { return TeamReadStatus.plural(NBLocalization.text("%@ min"), [NSNumber(value: seconds / 60)]) }
        if seconds < daySeconds { return TeamReadStatus.plural(NBLocalization.text("%@ hours"), [NSNumber(value: seconds / 3600)]) }
        return TeamReadStatus.plural(NBLocalization.text("%@ days"), [NSNumber(value: seconds / daySeconds)])
    }

    /// The numbers of days offered, with the team's own when it isn't among them.
    static func dayChoices(_ current: Int) -> [Int] {
        (staleChoices + (staleChoices.contains(current) ? [] : [current])).sorted()
    }

    /// What a teammate who can't change the days reads: "After 7 days" and who sets it.
    static func staleDaysText(_ coverage: TeamCoverage) -> (value: String, detail: String) {
        let names = TeamReadStatus.listNames(coverage.staleDaysEditors.compactMap { coverage.person($0)?.username })
        return (TeamReadStatus.plural(NBLocalization.text("After %@ days"), [NSNumber(value: coverage.staleDays)]),
                String(format: NBLocalization.text("Set by %@"), names))
    }

    /// Each read mode the drawn folders use, once, in the order they first appear, with what is shown of it: "team" for
    /// one count for the team, "each" for each assignee's own backlog, "assigned" for only who is assigned.
    static func legend(_ columns: [TeamCoverageFolder]) -> [(mode: String, shows: String)] {
        var lines: [(mode: String, shows: String)] = []
        for folder in columns {
            var index = lines.firstIndex { $0.mode == folder.readMode }
            if index == nil {
                lines.append((folder.readMode, "assigned"))
                index = lines.count - 1
            }
            if folder.showsReading {
                lines[index!].shows = "team"
            } else if folder.backlogs != nil, lines[index!].shows != "team" {
                lines[index!].shows = "each"
            }
        }
        return lines
    }

    static func legendText(_ line: (mode: String, shows: String)) -> String {
        switch line.shows {
        case "team": return NBLocalization.text("one unread count for the team, the same for everyone.")
        case "each": return NBLocalization.text("each assignee's own unread count, and when they last read.")
        default:
            return line.mode == "personal" ?
                NBLocalization.text("reading is each teammate's own and isn't shown, only who is assigned.") :
                NBLocalization.text("only who is assigned.")
        }
    }

    static func modeLabel(_ mode: String) -> String {
        switch mode {
        case "receipts": return NBLocalization.text("Read receipts:")
        case "personal": return NBLocalization.text("Personal:")
        default: return NBLocalization.text("Shared:")
        }
    }

    /// Whether any assignee's count drawn in these folders waits for their next visit, which the key then explains.
    static func hasPending(_ columns: [TeamCoverageFolder]) -> Bool {
        columns.contains { ($0.backlogs ?? []).contains { $0.recountPending } }
    }

    static func caughtUpText(_ line: (count: Int, total: Int)) -> String {
        TeamReadStatus.plural(NBLocalization.text("%2$@ of %1$@ caught up"), [NSNumber(value: line.total), NSNumber(value: line.count)])
    }

    static func unreadText(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ unread"), [NSNumber(value: count)])
    }

    static func hiddenText(_ count: Int) -> String {
        TeamReadStatus.plural(NBLocalization.text("%@ hidden stories still unread"), [NSNumber(value: count)])
    }

    /// How far a folder's bar fills against the folder with the most still to read: at least a sliver when it has any.
    static func barFraction(_ count: Int, most: Int) -> CGFloat {
        guard count > 0 else { return 0 }
        return max(0.04, min(1, CGFloat(count) / CGFloat(max(1, most))))
    }

    /// A folder's name in the list by folder, after the folder it is inside when that isn't the top level folder.
    static func titleWithParent(_ coverage: TeamCoverage, _ folder: TeamCoverageFolder) -> String {
        guard let parentId = folder.parentId, let parent = coverage.folder(parentId), !parent.isRoot else { return folder.title }
        return parent.title + " / " + folder.title
    }

    /// A folder's chip in the list by person: its name, with the days since it was last read when it is called out for
    /// this teammate, from their own last read in a read receipts folder and the team's otherwise.
    static func chipText(_ coverage: TeamCoverage, _ folder: TeamCoverageFolder, person: TeamCoveragePerson, stale: Bool) -> String {
        let own = backlog(folder, person.userId)
        let read = own.map(\.lastRead) ?? folder.lastRead?.date
        guard stale, let read else { return folder.title }
        return TeamReadStatus.plural(NBLocalization.text("%2$@, %1$@ days"), [NSNumber(value: daysBetween(coverage.asOf, read)), folder.title])
    }

    /// What a teammate who can't assign reads over Coverage: who can.
    static func onlyEditorsText(_ coverage: TeamCoverage) -> String? {
        guard !coverage.canEdit else { return nil }
        let names = coverage.staleDaysEditors.compactMap { coverage.person($0)?.username }
        guard !names.isEmpty else { return nil }
        return TeamReadStatus.plural(NBLocalization.text("Only %2$@ change who is assigned."),
                                     [NSNumber(value: names.count), TeamReadStatus.listNames(names)])
    }

    static func asOfText(_ coverage: TeamCoverage) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: TeamReadStatus.language)
        formatter.dateStyle = .none
        formatter.timeStyle = .short
        return String(format: NBLocalization.text("As of %@"), formatter.string(from: Date(timeIntervalSince1970: TimeInterval(coverage.asOf))))
    }

    // MARK: - Arrangements

    /// The arrangements offered: the grid only where the sheet is wide enough for its columns.
    static func arrangements(wide: Bool) -> [TeamCoverageArrangement] {
        wide ? [.grid, .folder, .person] : [.folder, .person]
    }

    /// The arrangement shown: the one picked while it is offered, otherwise the grid where wide and the list by folder
    /// on a phone.
    static func arrangement(picked: TeamCoverageArrangement?, wide: Bool) -> TeamCoverageArrangement {
        if let picked, arrangements(wide: wide).contains(picked) { return picked }
        return wide ? .grid : .folder
    }

    static func arrangementTitle(_ arrangement: TeamCoverageArrangement) -> String {
        switch arrangement {
        case .grid: return NBLocalization.text("Grid")
        case .folder: return NBLocalization.text("By folder")
        case .person: return NBLocalization.text("By person")
        }
    }

    // MARK: - After an assignment

    /// Coverage after one of the viewer's own assignments, from the folder listing the assignment answers with, without
    /// asking for Coverage again: only that folder's assignees and called out state, by id, and each teammate's folders.
    /// Assigning moves no count, no last read and no stale flag.
    static func afterAssign(_ coverage: TeamCoverage, listing: TeamFolderListing, folderId: Int?) -> TeamCoverage {
        var result = coverage
        result.folders = coverage.folders.map { folder in
            guard folder.folderId == folderId, let listed = listing.folder(folderId) else { return folder }
            let holds = folder.ownSites.map { $0 > 0 } ?? !listed.sites.isEmpty
            return folder.assigned(listed.assignees, holdsSites: holds)
        }
        result.people = coverage.people.map { person in
            TeamCoveragePerson(copying: person, assigned: result.folders.filter { $0.assignees.contains(person.userId) }.compactMap(\.folderId))
        }
        return result
    }

    // MARK: - What each control sends

    static func coverageRequest(teamId: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/coverage", parameters: ["team_id": String(teamId)])
    }

    static func staleDaysRequest(teamId: Int, days: Int) -> TeamMenuRequest {
        TeamMenuRequest(path: "/team/coverage/stale_days", parameters: ["team_id": String(teamId), "days": String(days)])
    }
}
